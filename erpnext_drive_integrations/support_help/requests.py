"""The record of a help request, and every step it can take (P198, P347; CONTRACT.md, section 17).

`waiting` -> `taken` -> `allowed` -> `ended` with a reason; `taken` -> `waiting` when the helper drops it. Every step locks the
row first (`locked`), so of two helpers taking at the same moment one gets it. What only the time decides (nobody answered, a
device that fell silent, a sign-in that ended, a helper who may not help any more) is worked out at every reading (`now_of`), and
written by the next call that may write, at the latest by the job every 5 minutes (`sweep`).

The one-time secret for the relay is made when a helper takes the request; the row keeps its SHA-256 only, for the device. The
secret itself waits in the cache and leaves it once (`relay_api.redeem`). No picture, page or route is ever kept.
The request's row says how it is now; every time somebody took it has a line of its own, `Help Attempt`, that nothing overwrites.
Written with AI assistance (Claude).
"""
import datetime
import hashlib
import secrets

import frappe

from erpnext_drive_integrations.support_help import people

DOCTYPE, ATTEMPT = 'Help Request', 'Help Attempt'
WAITING, TAKEN, ALLOWED, ENDED = 'waiting', 'taken', 'allowed', 'ended'
OPEN = (WAITING, TAKEN, ALLOWED)
REASONS = ('cancelled', 'declined', 'no_answer', 'ended_person', 'ended_helper', 'lost', 'time_limit', 'not_allowed', 'cover_failed',
           'signed_out')
FIELDS = ['name', 'kind', 'person', 'state', 'reason', 'helper', 'helper_session', 'device', 'machine_key', 'session', 'asked_at',
          'waiting_since', 'taken_at', 'attempt', 'allowed_at', 'until', 'ended_at', 'device_seen', 'secret_sha256', 'redeemed']
SECRETS = 'support-help:secret:'
SECRET_SECONDS = 900          # longer than any question may stay open
SILENT_SECONDS = 75           # a device in a view asks every 20 seconds and gives up by itself after 50
GRACE_SECONDS = 60            # for the way of a taken request to the device and back
WAIT_HOURS = 12               # a request nobody answered ends with the working day
AGAIN_MINUTES = 10            # so long the same helper may ask again, after no answer or a lost connection


def now():
    from frappe.utils import now_datetime
    return now_datetime()


def setting(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return int(app_settings.value(key))


def _time(value):
    return value if value is None or isinstance(value, datetime.datetime) else datetime.datetime.fromisoformat(str(value))


def older(value, **span):
    at = _time(value)
    return at is None or now() - at > datetime.timedelta(**span)


def ended(reason, at=None):
    return {'state': ENDED, 'reason': reason, 'ended_at': at or now(), 'secret_sha256': None}


def back(why, at=None):
    """To the others again. why, at: for the line of the attempt that is over."""
    return {'state': WAITING, 'reason': None, 'helper': None, 'helper_session': None, 'secret_sha256': None, 'waiting_since': now(),
            'why': why, 'at': at or now()}


def _plus(value, **span):
    return _time(value) + datetime.timedelta(**span)


def _changes(row):
    """What the time or other records have done to this request since it was written."""
    if row['state'] not in OPEN:
        return {}
    from erpnext_drive_integrations.portal import sso
    if not sso.computer_session_live(row['session'], row['person']) or not people.account(row['person']):
        return ended('signed_out')
    if row['state'] == WAITING:
        return ended('no_answer') if older(row['waiting_since'], hours=WAIT_HOURS) else {}
    helps = people.may_help(row['helper'], row['person'], row['kind']) and sso.computer_session_live(row['helper_session'], row['helper'])
    if row['state'] == TAKEN:
        if not helps:
            return back('not_allowed')
        wait = setting('support_help_answer_seconds') + GRACE_SECONDS
        if older(row['taken_at'], minutes=AGAIN_MINUTES):
            return back('no_answer', _plus(row['taken_at'], seconds=wait))
        if row['reason'] != 'no_answer' and older(row['taken_at'], seconds=wait):
            return {'reason': 'no_answer', 'secret_sha256': None, 'at': _plus(row['taken_at'], seconds=wait)}
        return {}
    if not helps:
        return ended('not_allowed')
    if _time(row['until']) is None or now() >= _time(row['until']):
        return ended('time_limit', _time(row['until']))
    # The device ends the view by itself before this moment, whenever somebody looks here.
    return ended('lost', _plus(row['device_seen'] or row['allowed_at'], seconds=SILENT_SECONDS)) if older(row['device_seen'], seconds=SILENT_SECONDS) else {}


def now_of(row):
    """The request as it is at this moment; nothing is written (a GET must not)."""
    return dict(row, **_changes(row)) if row else None


def _line(row, values, why, at):
    """The attempt's own line (Help Attempt): when the person allowed it, when it was over and why. What it says once stays."""
    name = f"{row['name']}-{int(row['attempt'] or 0)}"
    over = values.get('state') in (WAITING, ENDED) or values.get('reason') == 'no_answer'
    if not row['attempt'] or not (over or values.get('state') == ALLOWED):
        return
    line = frappe.db.get_value(ATTEMPT, name, ['allowed_at', 'ended_at'], as_dict=True, for_update=True)
    if not line or line['ended_at']:
        return
    frappe.db.set_value(ATTEMPT, name, {'ended_at': at or values.get('ended_at') or now(), 'reason': why or values.get('reason')} if over
                        else {'allowed_at': values['allowed_at']}, update_modified=False)


def write(row, values):
    values = dict(values)
    _line(row, values, values.pop('why', None), values.pop('at', None))
    frappe.db.set_value(DOCTYPE, row['name'], values, update_modified=False)
    if values.get('state') in (WAITING, ENDED):
        frappe.cache.delete_value(SECRETS + row['name'])
    row.update(values)
    return row


def readable(name):
    return isinstance(name, str) and len(name) == 32 and all(ch in '0123456789abcdef' for ch in name)


def locked(name):
    """The request, its row locked until this call ends, with what the time did to it written down; None when there is none."""
    row = frappe.db.get_value(DOCTYPE, name, FIELDS, as_dict=True, for_update=True) if readable(name) else None
    if row:
        row = dict(row)
        changes = _changes(row)
        if changes:
            write(row, changes)
    return row


def rows(filters, order_by='asked_at desc', limit=0):
    return [dict(row) for row in frappe.get_all(DOCTYPE, filters=filters, fields=FIELDS, order_by=order_by, limit_page_length=limit)]


def current(filters):
    """The names of the requests as they are now, locked: an ordinary read shows the database as it was when this call first
    read anything, so what another call wrote a moment ago would be missing."""
    return frappe.db.get_values(DOCTYPE, filters, 'name', for_update=True, pluck=True)


def create(kind, person, session, device):
    name = secrets.token_hex(16)
    at = now()
    frappe.get_doc({'doctype': DOCTYPE, 'name': name, 'kind': kind, 'person': person, 'person_name': people.full_name(person)[:140],
                    'state': WAITING, 'device': device['device'], 'machine_key': device['machine_key'], 'session': session,
                    'asked_at': at, 'waiting_since': at, 'attempt': 0, 'redeemed': 0}).insert(ignore_permissions=True)
    return name


def take(row, helper, session):
    """Taken by this helper, or asked once more by the same one: a new secret, and the person is asked anew. session: the
    helper's sign-in; with it ends the view."""
    secret = secrets.token_hex(32)
    at, attempt = now(), int(row['attempt'] or 0) + 1
    write(row, {'state': TAKEN, 'reason': None, 'helper': helper, 'helper_session': session, 'taken_at': at, 'attempt': attempt,
                'allowed_at': None, 'until': None, 'ended_at': None, 'device_seen': None, 'redeemed': 0,
                'secret_sha256': hashlib.sha256(secret.encode('ascii')).hexdigest()})
    frappe.get_doc({'doctype': ATTEMPT, 'name': f"{row['name']}-{attempt}", 'request': row['name'], 'attempt': attempt, 'person': row['person'],
                    'helper': helper, 'taken_at': at}).insert(ignore_permissions=True)
    frappe.cache.set_value(SECRETS + row['name'], secret, expires_in_sec=SECRET_SECONDS)


def allow(row):
    at = now()
    write(row, {'state': ALLOWED, 'reason': None, 'allowed_at': at, 'device_seen': at,
                'until': at + datetime.timedelta(minutes=setting('support_help_minutes'))})


def secret_of(row):
    """The one-time secret, given out once: whoever asks second gets None."""
    if row['state'] != ALLOWED or row['redeemed']:
        return None
    secret = frappe.cache.get_value(SECRETS + row['name'])
    frappe.cache.delete_value(SECRETS + row['name'])
    write(row, {'redeemed': 1})
    if not isinstance(secret, str) or hashlib.sha256(secret.encode('ascii')).hexdigest() != row['secret_sha256']:
        return None
    return secret


def seconds_left(row):
    return max(0, int((_time(row['until']) - now()).total_seconds())) if row['state'] == ALLOWED else 0


def sweep():
    """Every 5 minutes: requests that the time ended are written as ended, so the record is right without anybody looking."""
    for each in rows({'state': ['in', list(OPEN)]}):
        try:
            locked(each['name'])
            frappe.db.commit()
        except Exception:  # noqa: BLE001 - one that cannot be read does not stop the others
            frappe.db.rollback()
            frappe.log_error(title='Help requests: one could not be looked through')


def purge():
    """Daily: requests older than `support_help_keep_days` are deleted."""
    before = now() - datetime.timedelta(days=setting('support_help_keep_days'))
    frappe.local.flags.support_help_purge = True      # the doctype's guard lets only these deletes through
    try:
        for name in frappe.get_all(DOCTYPE, filters={'asked_at': ['<', before], 'state': ENDED}, pluck='name'):
            for line in frappe.get_all(ATTEMPT, filters={'request': name}, pluck='name'):
                frappe.delete_doc(ATTEMPT, line, ignore_permissions=True, force=True)
            frappe.delete_doc(DOCTYPE, name, ignore_permissions=True, force=True)
    finally:
        frappe.local.flags.support_help_purge = False
