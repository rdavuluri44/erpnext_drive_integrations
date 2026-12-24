"""The phone app's home in one answer (P297; the "front counter" inside the business system, 19 December 2026).

`app_home` (phone_app/api.py) answers, for the signed-in person, what the phone otherwise asks in several calls when
it opens: Cockpit's cards with their counts, the Inbox (`notifications.api.waiting`) and the number of unread notices
in the bell. Every part comes from the call the phone already uses, run as the person, so the business system's
permissions apply unchanged and nothing is shown that those calls do not already show to that person. Only a
count (a card whose function is Count) carries a figure here; any other card (a sum, an amount) is read by the
phone itself, as before, so no amount is kept in the cache.

Each part carries a `version` (a digest of the part as answered). The phone sends the versions it holds; a part that
has not changed comes back as {unchanged: true, version}, a changed one in full.

The person's own parts (the Inbox and the bell) are kept per person in the system's own cache for at most `TTL`
seconds and dropped at once by the changes that feed them (`changed`): the notification service's records for the
people they belong to (and, on a decision, its requester), a bell notice for its person, notices marked read. The key
carries the person's generation, which `changed` renews now and again after the commit; an answer is stored only if
the generation read after computing it is the one read before, so an answer computed before a change is never kept
under the generation that follows it. What remains: under REPEATABLE READ the request's snapshot may begin a few
milliseconds before the first generation read (the sign-in's own queries), so a change committed in that window can
be kept; it is bounded by `TTL`. A cache miss computes fresh.

Cockpit's counts are kept per person for `COCKPIT_TTL` seconds only and are not dropped by changes: who sees which
count depends on each person's permissions, and dropping every home at every check-in would recompute every home in
the morning rush. The counts are at most `COCKPIT_TTL` seconds old.

When a change drops a person's home, their phone gets a data message `home_changed` with nothing else in it (no
mark, no content; normal priority, as it shows nothing), at most one every `TICKLE_S` seconds; a change inside that
window is remembered and one more message goes out at the next minute's run (`sweep`), so the last change always
reaches the phone.
"""
import hashlib
import json
import secrets

import frappe

from erpnext_drive_integrations.mobile_push.rules import HOME_CHANGED
from erpnext_drive_integrations.phone_app import cockpit, cockpit_rules

TTL = 60
COCKPIT_TTL = 10
TICKLE_S = 10
KIND = HOME_CHANGED
PARTS = ('cockpit', 'inbox', 'alerts')
FORMAT = 'v1'          # in every cache key: a later change of the answer's shape never reads an older one
VERSIONS_MAX = 2048    # characters of `versions` read at most
PENDING = 'app_home_pending'
BELL = 'Notification Log'


def _raw(key):
    return frappe.cache.make_key(f'app_home:{FORMAT}:{key}')


def _generation(user):
    """Read from the cache itself each time (not the request's own copy), so the second read sees a change."""
    value = frappe.cache.get(_raw(f'gen:{user}'))
    return value.decode() if isinstance(value, bytes) else str(value or '0')


def _version(part):
    return hashlib.sha256(json.dumps(part, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _versioned(part):
    return dict(part, version=_version(part))


def _cockpit(user):
    listing = cockpit.cards(user)
    for card in listing['cards']:
        if card['call'] == cockpit_rules.GET_RESULT and card['function'] == 'Count':
            card['value'] = _figure(card)
    return listing


def _figure(card):
    """The card's count from the same call the phone makes, as the person; None when it cannot be read (the phone
    shows that card as unreadable, never 0). A refusal is the person's permissions, not a fault: not logged. Any other
    failure is logged at most once an hour per card."""
    try:
        return frappe.get_attr(cockpit_rules.GET_RESULT)(doc=json.dumps(card['args']['doc']),
                                                         filters=json.dumps(card['args']['filters']))
    except frappe.PermissionError:
        return None
    except Exception:
        if frappe.cache.set(_raw(f"card_error:{card['name']}"), 1, ex=3600, nx=True):
            frappe.log_error(title=f"App home: card not counted: {card['name']}")
        return None


def _own(user):
    from erpnext_drive_integrations.notifications import api as notifications
    return {'inbox': _versioned(notifications.waiting()),
            'alerts': _versioned({'unread': frappe.db.count(BELL, {'for_user': user, 'read': 0})})}


def _seen(versions):
    """The versions the phone holds: only the known parts, each a text. Anything else counts as none."""
    if isinstance(versions, str):
        if len(versions) > VERSIONS_MAX:
            return {}
        try:
            versions = json.loads(versions)
        except (ValueError, RecursionError):
            return {}
    if not isinstance(versions, dict):
        return {}
    return {part: value for part, value in versions.items() if part in PARTS and isinstance(value, str)}


def answer(user, versions=None):
    """The person's home; parts whose version the phone holds already come back as {unchanged: true, version}."""
    full = frappe.cache.get_value(f'app_home:{FORMAT}:cockpit:{user}')
    if full is None:
        full = {'cockpit': _versioned(_cockpit(user))}
        frappe.cache.set_value(f'app_home:{FORMAT}:cockpit:{user}', full, expires_in_sec=COCKPIT_TTL)
    before = _generation(user)
    key = f'app_home:{FORMAT}:own:{user}:{before}'
    own = frappe.cache.get_value(key)
    if own is None:
        own = _own(user)
        if _generation(user) == before:
            frappe.cache.set_value(key, own, expires_in_sec=TTL)
    full = dict(full, **own)
    seen = _seen(versions)
    out = {name: ({'unchanged': True, 'version': full[name]['version']} if seen.get(name) == full[name]['version']
                  else full[name]) for name in PARTS}
    out['ttl_s'] = TTL
    return out


def changed(users):
    """Drop these people's own parts, now and again after the commit, and tickle their phones."""
    names = sorted({u for u in users if u})
    if not names:
        return

    def drop():
        token = secrets.token_hex(5)
        for name in names:
            frappe.cache.set(_raw(f'gen:{name}'), token, ex=2 * TTL)
    drop()
    after_commit = getattr(frappe.db, 'after_commit', None)
    if after_commit is not None and hasattr(after_commit, 'add'):
        after_commit.add(drop)
    _tickle(names)


def _tickle(users):
    from erpnext_drive_integrations.notifications import service
    if service._sender():
        frappe.enqueue(__name__ + '.tickle', queue='short', enqueue_after_commit=True, users=users)


def _deliver(users):
    from erpnext_drive_integrations.mobile_push import sender
    sender.deliver(users, KIND)


def tickle(users):
    """Background job: `home_changed`, data only, to each person's phone, at most once every TICKLE_S seconds. A
    person messaged within the window is marked pending; `sweep` sends them one more."""
    from erpnext_drive_integrations.mobile_push import rules
    due = []
    for user in rules.recipients(users, None):
        if frappe.cache.set(_raw(f'tickle:{user}'), 1, ex=TICKLE_S, nx=True):
            due.append(user)
        else:
            frappe.cache.hset(PENDING, user, 1)
    if due:
        _deliver(due)


def sweep():
    """Every minute: one more `home_changed` to each person a change was held back for in the window."""
    # Frappe's hgetall returns bytes keys (as private_network/waiting.py also decodes).
    pending = sorted(k.decode() if isinstance(k, bytes) else k for k in (frappe.cache.hgetall(PENDING) or {}))
    for user in pending:
        frappe.cache.hdel(PENDING, user)
    if pending:
        for user in pending:
            frappe.cache.set(_raw(f'tickle:{user}'), 1, ex=TICKLE_S)
        _deliver(pending)


def requesters(doctype, name):
    """Who asked for a decided document: its maker, and the person of its `employee` (leave entered by HR for an
    employee) when the document type has that field. Gone document types and documents give nobody."""
    if not frappe.db.exists('DocType', doctype):
        return []
    people = [frappe.db.get_value(doctype, name, 'owner')]
    if frappe.get_meta(doctype).has_field('employee'):
        employee = frappe.db.get_value(doctype, name, 'employee')
        if employee:
            people.append(frappe.db.get_value('Employee', employee, 'user_id'))
    return [person for person in people if person]


# doc_events (phone_app/hooks.py)
def on_bell(doc, method=None):
    changed([doc.get('for_user')])
