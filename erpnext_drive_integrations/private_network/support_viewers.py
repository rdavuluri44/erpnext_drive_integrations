"""Who may view a screen for support (P198): the owner's list in the ERP, and the question a Windows client or a thin client
asks about it.

The list is the setting `support_viewers` (Phone App Settings, "Who may view screens for support"): persons, nobody by
default, changed by the owner only. Being on it is not enough: `may_view_now` reads the person anew at every question, so
one who is switched off, left, is no longer an administrator or is paused is off the list by itself.

* `may_view` (guest, POST): a PC's own program asks whether one person of the private network may view its screen, before
  it asks the person sitting there and every 20 seconds while a view runs. It gets yes or no for the one name it sent,
  never the list. The question is signed with the key the client got approved with (`Windows Client.renew_key`); a thin client signs with the key it proved or was approved
  with (`Thin Client Key`, P394; integrations/desktop-client/CONTRACT.md, section 14), under a first line of its own, so what
  it signs for a session is never a question here, nor the other way round. The text
  holds no time, because it only reads, and because a PC with a wrong clock is one that needs support.
* The PC asks the ERP and not the approval service: that one holds the control server's API key and answers the ERP only.

**Answer codes** (`{"ok": false, "code": ...}`): `bad_request` (a field that cannot be read), `not_known` (no approved
client of this key and name, or no signing key kept for it, or a thin client's that ran out), `bad_proof`, `too_many` (more than ASKS_PER_HOUR from
one PC), `not_available` (this site has no address of its own in its configuration, or the list cannot be read). Every
answer but `allowed: true` is a no.

Written with AI assistance (Claude).
"""
import functools
import importlib.util
import re
import unicodedata

import frappe

from erpnext_drive_integrations.private_network import client_renewal
from erpnext_drive_integrations.private_network import thinclient_approval as rules

SETTING = 'support_viewers'
PURPOSE, THIN_CLIENT = 'wc-support-v1', 'tc-support-v1'
VIEWER_MAX = 140
MACHINE_KEY = re.compile(r'[0-9a-f]{32}')
COUNTS = 'p198:support-asks:'
ASKS_PER_HOUR = 600            # one PC: a running view asks 180 times an hour
ASKS_PER_ADDRESS = 20000       # many PCs may share one address behind the proxy
ADMINISTRATORS = 'erpnext_drive_integrations.custom_hr.administrators'
SUSPENDED = {'state': 'Suspended'}


def _limited(fn):
    """Per address and hour. Without Frappe's rate limiter every question is refused and the reason logged (as
    `waiting.announce`): the call is open to anyone who reaches the site."""
    try:
        from frappe.rate_limiter import rate_limit
    except ImportError:
        @functools.wraps(fn)
        def refused(*args, **kwargs):
            frappe.log_error(title='Support viewers: Frappe\'s rate limiter is missing')
            return _no('not_available')
        return refused
    return rate_limit(limit=ASKS_PER_ADDRESS, seconds=3600, methods=['POST'], ip_based=True, user_based=False)(fn)


def _no(code):
    return {'ok': False, 'code': code}


def message(origin, machine_key, name, viewer):
    return '\n'.join((PURPOSE if rules.is_desktop(name) else THIN_CLIENT, origin, machine_key, name, viewer)).encode('utf-8')


def _administrators():
    """The rules on administrators (P398: the sealed record and the emergency pause), or None on a build without them.
    Rules that are there and do not load raise: no answer, never a yes."""
    if importlib.util.find_spec(ADMINISTRATORS) is None:
        return None
    return importlib.import_module(ADMINISTRATORS)


def paused(user):
    """Whether this person's rights rest for now: another administrator paused them (P398), or their sign-in key is
    suspended. Read from the record itself, because `presence.suspended` remembers its answer for minutes."""
    from erpnext_drive_integrations.custom_hr import presence
    administrators = _administrators()
    return bool(administrators and administrators.paused(user)) or bool(
        frappe.db.exists(presence.INCIDENT, dict(SUSPENDED, user=user)))


def left(user):
    """Whether the person's staff record says they do not work here now. Someone without a staff record has not left."""
    states = frappe.get_all('Employee', filters={'user_id': user}, pluck='status')
    return bool(states) and 'Active' not in states


def administrator_now(user):
    """An administrator by role, whose account is on. Never the built-in Administrator: it names no person."""
    from erpnext_drive_integrations.custom_hr import access
    found = frappe.db.get_value('User', user, ['name', 'enabled'], as_dict=True) if user else None
    # The database finds names in any case and without accents: only the very account counts.
    if not (found and found['enabled'] and found['name'].lower() == user.lower()
            and access.holds_role(found['name'], access.ADMIN_ROLE)):
        return False
    administrators = _administrators()
    return administrators is None or bool(administrators.is_admin(found['name']))


def may_view_now(viewer):
    """Whether this sign-in name of the private network is a person who may view a screen at this moment. The control
    server names a person by their mail address when the sign-in service confirms it, else by their sign-in username, which
    is the same address (P82, `signup.username`). Someone whose username is another word cannot view. The username the ERP
    keeps (P284) is not used on purpose: an administrator can write it, and so could put their own name on a listed
    person's account."""
    from erpnext_drive_integrations.custom_hr import app_settings
    # The newest settings version, which only the owner's own save makes: a value written around the page counts for nobody.
    listed = app_settings.version_values('app').get(SETTING) or []
    user = next((name for name in listed if name.lower() == viewer.lower()), None)
    return bool(user) and administrator_now(user) and not left(user) and not paused(user)


def _readable(machine_key, name, viewer):
    return (isinstance(machine_key, str) and MACHINE_KEY.fullmatch(machine_key)
            and isinstance(name, str) and (rules.is_desktop(name) or rules.NAME.fullmatch(rules.pc_of(name)[0]))
            and isinstance(viewer, str) and 0 < len(viewer) <= VIEWER_MAX
            and not any(unicodedata.category(ch) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp') for ch in viewer))


def _key(machine_key, name):
    """The public half of this approved client's signing key, or None."""
    if rules.is_desktop(name):
        row = frappe.db.get_value(client_renewal.RECORD, machine_key, ['node_name', 'renew_key'], as_dict=True)
        return row['renew_key'] if row and row['node_name'] == name else None
    from erpnext_drive_integrations.private_network import thinclient_keys
    rows = frappe.get_all(thinclient_keys.RECORD, filters={'machine_key': machine_key, 'node_name': name,
                                                           'valid_until': ['>', client_renewal._now()]}, pluck='public_key')
    return rows[0] if len(rows) == 1 else None


def _within(machine_key):
    key = frappe.cache.make_key(f'{COUNTS}{machine_key}:{client_renewal._now():%Y%m%d%H}')
    count = frappe.cache.incr(key)
    if count == 1:
        frappe.cache.expire(key, 3700)
    return count <= ASKS_PER_HOUR


@frappe.whitelist(allow_guest=True, methods=['POST'])
@_limited
def may_view(machine_key=None, name=None, viewer=None, signature=None):
    """{"ok": true, "allowed": true or false} for one person, asked by an approved Windows client or thin client."""
    if not _readable(machine_key, name, viewer):
        return _no('bad_request')
    origin = client_renewal.site_origin()
    if not origin:
        return _no('not_available')
    key = _key(machine_key, name)
    if not key:
        return _no('not_known')
    if not client_renewal.signed(key, signature, message(origin, machine_key, name, viewer)):
        return _no('bad_proof')
    if not _within(machine_key):
        return _no('too_many')
    try:
        return {'ok': True, 'allowed': may_view_now(viewer)}
    except Exception:  # noqa: BLE001 - a list that cannot be read allows nobody
        frappe.log_error(title='Support viewers: the list could not be read')
        return _no('not_available')
