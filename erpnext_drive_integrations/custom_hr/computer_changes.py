"""Admin work on a computer (P364; owner, 22 December 2026): read the admin lists there, change a setting only with the
key phone.

* The admin's own signed-in computer **reads** (`lists`) and **starts** a change (`start`): the setting, the new value
  and the reason are checked and kept as one waiting Computer Change Request. No setting is saved. The answer holds a QR
  code with a random one-time ID and nothing else.
* The admin scans it with the app on their key phone. The phone fetches the change with its own sign-in (`show`), shows
  now, after, the reason and where it was started, takes the fingerprint and sends the signed call every settings change
  of the phone uses (`admin_setting_set`) with the ID beside it (`computer_request`), which comes here (`confirm`).
* `confirm` saves only that change, once, before `expires_at`, in one transaction and always in this order: the request
  ID (`request_log.once`), the guard of every approval (key phone, check-in, signature), this row locked and compared,
  the setting locked and compared (`admin_phone.change_setting`), the row closed. Any refusal undoes all of it.
* "Not me" on the phone (`stop`) closes the change and tells the admins and the owners (no values, no names).

The same person must be signed in on the computer and on the phone, the owner too. Nothing an ID opens is a right: it
only names a row, and the row changes nothing by itself. Owner-only settings are never started here, by anyone.

A saved change is written in the Activity Log (`admin-phone: setting ...`: who, what, when, from which computer sign-in,
on which phone sign-in) and stays as a row here; one nobody confirmed is deleted after the setting
`computer_change_keep_days`.

**Refusal codes:** `computer_only` (not a computer sign-in this page takes), `sign_in_again` (signed in too long ago),
`not_allowed`, `list_unknown`, `page_unknown`, `setting_unknown`, `owner_only`, `setting_invalid`, `reason_needed`,
`nothing_to_change`, `text_not_allowed`, `qr_unavailable`, `change_unknown` (the computer asks about a change that is
not this sign-in's); on the phone `change_gone` (used, cancelled, too old or unknown: one answer for all),
`change_not_yours`, `change_mismatch`, `computer_signed_out`, `signature_needed`, `stale_decision`, `not_saved` and
those of every approval.

Guide: docs/guides/device-and-presence.md (P364); SOP docs/sop/admin-on-a-computer.md.
"""
import datetime
import functools
import secrets
import unicodedata
from zoneinfo import ZoneInfo

import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import admin_phone, presence, request_log
from erpnext_drive_integrations.custom_hr import presence_rules as rules

DOCTYPE = 'Computer Change Request'
RECORD = 'computer-change'
WAITING, DONE, CANCELLED = 'Waiting', 'Done', 'Cancelled'
SAVED, BY_COMPUTER, REPLACED, NOT_ME = 'saved', 'cancelled', 'replaced', 'not_me'
CODE = 'ERP-CHANGE:1:'   # what the QR code starts with; not a web address, so only the app's own scanner opens it
VALUE_MAX = 4000
TRIED_EVERY_S = 3600     # a refused try is written down once per person and change in this time
JOINERS = '\u200c\u200d'   # zero width non-joiner and joiner
VIRAMA = 9               # the combining class of the sign that joins two consonants in Indian scripts
FILLERS = '\u115f\u1160\u3164\uffa0\u2800'  # Hangul fillers, the empty Braille pattern: letters that show nothing

# The lists the computer may read. The owner's answer to question 2 of the design changes this one line: `face_phones`
# and `blocked_tablets` below are ready.
LISTS_ALLOWED = ('settings', 'people')
UPDATES = 'desktop_updates'   # P198: no settings page; an update of the Windows client, `desktop_updates.service`

# The device marks (the sign-in service's `unformat_device`) that count as the admin's computer: only a computer signed
# in by the key phone. FAIL CLOSED: which mark a browser sign-in with the passkey gets is not known yet (question 6). To
# be read on the test site: `device` and `amr` of one such sign-in in the sign-in registry (`sessions`), and `amr` in the
# sign-in service's own event. If it has no mark, None is added here, once both agents and the owner agree.
COMPUTER_DEVICES = (rules.QR,)

ROW = ['name', 'user', 'state', 'setting_page', 'setting_key', 'before_value', 'new_value', 'reason', 'expires_at',
       'creation', 'computer_session', 'computer_mark', 'computer_signed_in_at', 'closed_because', 'public_id']


def _refuse(message, code, exc=None):
    presence.refuse(message, code, exc or frappe.ValidationError)


def limited(per_hour, method):
    """Frappe's rate limit per person and hour, with the code `limit_reached` as on the face calls. The numbers are a
    floor against guessing and flooding, fixed in code."""
    def decorate(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            from frappe.rate_limiter import rate_limit
            try:
                return rate_limit(limit=per_hour, seconds=3600, methods=[method], ip_based=False,
                                  user_based=True)(fn)(*args, **kwargs)
            except frappe.RateLimitExceededError:
                frappe.local.response['code'] = 'limit_reached'
                raise
        return wrapper
    return decorate


# ---------- the two sign-ins ----------

def _site_time(seconds):
    """A registry time (seconds since 1970) in the site's own time, as every other time here."""
    from erpnext_drive_integrations.custom_hr import late_save
    zone = late_save._zone()
    return datetime.datetime.fromtimestamp(int(seconds), ZoneInfo(str(zone or 'UTC'))).replace(tzinfo=None)


def _signed_in(record):
    """When a computer session was signed in: the passkey sign-in itself, else the session's start."""
    return int(record['auth_time'] if 'auth_time' in record.keys() and record['auth_time'] else record['created'])


def _too_long_ago(record):
    import time
    return bool(rules.session_problem(_signed_in(record), None, int(time.time()), 0,
                                      presence.setting('second_device_max_hours')))


def require_admin_computer():
    """The admin on their own signed-in computer: (user, the sign-in's registry row). A browser session made by a
    verified sign-in of this very person, on a device of COMPUTER_DEVICES, not older than `second_device_max_hours`;
    never an app token, an API key, a password session or the built-in Administrator."""
    from erpnext_drive_integrations.portal import mobile, sso
    user = frappe.session.user
    if user in admin_phone.PROTECTED_USERS or not set(admin_phone.MAY) & set(frappe.get_roles(user)):
        _refuse(_('Only the admin can do this.'), 'not_allowed', frappe.PermissionError)
    token = mobile.token_binding_now() is not None or frappe.get_request_header('Authorization')
    record = None if token or not sso.session_subject() else sso.current_record()
    if record is None or record['device'] not in COMPUTER_DEVICES:
        _refuse(_('This works only on a computer where you signed in with your key phone.'), 'computer_only',
                frappe.PermissionError)
    if _too_long_ago(record):
        _refuse(_('You signed in a long time ago. Sign in again to go on.'), 'sign_in_again', frappe.PermissionError)
    return user, record


def _computer_live(row):
    """The computer sign-in that started this change still counts: not signed out, ended or blocked, not too old."""
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        record = db.execute('SELECT s.*, b.revoked FROM sessions s JOIN browsers b ON b.id=s.browser WHERE s.site=? '
                            'AND s.hash=?', (frappe.local.site, row.computer_session)).fetchone()
    return bool(record and not sso.revoked(record) and record['user'] == row.user
                and record['device'] in COMPUTER_DEVICES and not _too_long_ago(record))


def _require_app():
    """The admin in the app itself on the key phone: (user, the app's sign-in). A web page on the phone cannot sign."""
    from erpnext_drive_integrations.portal import mobile
    user = admin_phone.require_admin()
    binding = mobile.token_binding_now()
    if binding is None:
        _refuse(_('Do this in the app on your key phone.'), rules.PHONE_ONLY, frappe.PermissionError)
    return user, binding


# ---------- the computer ----------

def lists(name, page=None, search=None):
    """One admin list, read only (LISTS_ALLOWED)."""
    from erpnext_drive_integrations.custom_hr import admin_tools
    user, _record = require_admin_computer()
    if name not in LISTS_ALLOWED:
        _refuse(_('This list cannot be read on the computer.'), 'list_unknown')
    if name == 'settings':
        from erpnext_drive_integrations.admin_board import console_history  # it imports this module
        found, people = admin_phone.read_settings(page)['pages'], None
        for each in found:
            for item in each['items']:
                item['may_change'] = not item['owner_only']
                if item['owner_only'] and console_history._holds_people(each['page'], item['key']):
                    people = people or console_history._Reader()  # accounts by name: nobody starts a change from them
                    item['value'] = people.text(each['page'], item['key'], item['value'])
        return {'pages': found}
    if name == 'people':
        found = admin_phone.read_users(user, search)
        for each in found['items']:
            del each['user']  # the sign-in name (a mail address): no computer page shows it or needs it
            if '@' in (each['full_name'] or ''):  # an account whose name is its address
                each['full_name'] = None
        return found
    return {'face_phones': admin_tools.read_face_phones, 'blocked_tablets': admin_tools.read_blocked_tablets}[name]()


def _stored(doctype, key):
    return admin_phone.as_text((frappe.db.get_singles_dict(doctype, cast=False) or {}).get(key))


def _same(default, one, other):
    """Two texts of one setting are the same value: a number may be stored as 5.0 and shown as 5."""
    if isinstance(default, (int, float)):
        try:
            return float(one) == float(other)
        except ValueError:
            return False
    return one == other


def _visible(text, value=False):
    """Refuse what a person cannot see on the phone: control and format characters (marks that turn the writing
    direction, for one) and letters drawn as nothing (`FILLERS`). A `value` may have lines (a list setting has one item
    per line); a reason may have a joiner directly after a virama, where Indian scripts need it to write a word."""
    text = str(text or '')
    for before, char in zip(' ' + text, text):
        if (char == '\n') if value else (char in JOINERS and unicodedata.combining(before) == VIRAMA):
            continue
        if char in FILLERS or unicodedata.category(char) in ('Cc', 'Cf', 'Cs', 'Co', 'Zl', 'Zp'):
            _refuse(_('This text has hidden characters or a line break. Type it again.'), 'text_not_allowed')


def _checked(page, doctype, key, value):
    """The value as the settings page's own checks leave it (an empty one is its default), tried on a copy that is
    never saved. Every page writes what it checked back, so this is what a save stores; `confirm` looks again."""
    value = admin_phone.sent_value(value)
    if len(str(value or '')) > VALUE_MAX:
        _refuse(_('This value is too long.'), 'setting_invalid')
    _visible(value, value=True)
    doc = frappe.get_single(doctype)
    admin_phone.nothing_held(page, key, doc)
    doc.set(key, value)
    try:
        doc.validate()
    except frappe.PermissionError as error:
        _refuse(str(error) or _('Not allowed.'), 'not_allowed', frappe.PermissionError)
    except frappe.ValidationError as error:
        _refuse(str(error), 'setting_invalid')
    return admin_phone.as_text(doc.get(key))


def _signatures_on():
    """The owner's switch for signatures is off: nothing would prove what was confirmed, so this way is closed, at the
    start on the computer and at the confirmation (owner, 22 December 2026). Reading the lists stays open."""
    if not presence.signed_decisions_on():
        _refuse(_('This needs your phone key\'s signature, which is switched off now. Make the change on your key '
                  'phone.'), 'signature_needed')


def _owner_only():
    """For everyone, the owner too: a security setting is only read on the computer."""
    _refuse(_('Security settings cannot be changed from a computer. Change it on your key phone.'), 'owner_only',
            frappe.PermissionError)


def start(page, key, value, reason):
    """Keep one waiting change of this person and answer its QR code (`keep`). No setting is saved."""
    user, record = require_admin_computer()
    _signatures_on()
    reason = _visible_reason(reason)
    doctype, _label, default, _span, owner_only = admin_phone.known_setting(page, key)
    if owner_only:
        _owner_only()
    before, after = _stored(doctype, key), _checked(page, doctype, key, value)
    if _same(default, before, after):
        _refuse(_('This is the value now. Change it first.'), 'nothing_to_change')
    return keep(user, record, page, key, before, after, reason)


def _visible_reason(reason):
    reason = admin_phone._reason(reason)
    _visible(reason)
    return reason


def keep(user, record, page, key, before, after, reason, also=None):
    """One waiting change of this person and its QR code; an older one that waits is cancelled (`replaced`). Called by
    `start`, and by `desktop_updates.service` (P198), whose changes are no settings: `about` and `confirm` know its page.
    `also` is told the new change's ID and writes what belongs to it in the same transaction."""
    from erpnext_drive_integrations.custom_hr import app_release
    _signatures_on()
    reason = _visible_reason(reason)
    _visible(after, value=True)
    if len(after) > VALUE_MAX:
        _refuse(_('This value is too long.'), 'setting_invalid')
    change = secrets.token_urlsafe(16)  # 128 random bits
    qr = app_release.qr_svg(CODE + change, title=_('Code for your key phone'))
    if not qr:
        _refuse(_('The code could not be drawn. Make this change on your key phone.'), 'qr_unavailable')
    now, minutes = frappe.utils.now_datetime(), int(presence.setting('computer_change_minutes'))
    try:
        for name in frappe.get_all(DOCTYPE, filters={'user': user, 'state': WAITING}, pluck='name'):
            older = _locked({'name': name})
            if older and older.state == WAITING:
                _close(older, CANCELLED, REPLACED)
        doc = frappe.get_doc(dict(
            doctype=DOCTYPE, user=user, state=WAITING, setting_page=page, setting_key=key, before_value=before,
            new_value=after, reason=reason, expires_at=now + datetime.timedelta(minutes=minutes), public_id=change,
            open_key=user, computer_session=record['hash'], computer_mark=record['hash'][:12],
            computer_signed_in_at=_site_time(_signed_in(record))))
        doc.flags.field_service = True
        doc.insert(ignore_permissions=True)
        if also:
            also(change)
    except (frappe.UniqueValidationError, *request_log._busy()):
        request_log.in_progress()  # two starts at the same moment: the other one stands
    # As stored, which is what the phone shows: Frappe cleans markup out of a text when it saves it.
    row = _read({'name': doc.name})
    return dict(_state(row), change=change, qr=qr, reason=row.reason)


def _mine(change, lock=False):
    """This computer sign-in's own change, or refused (one answer, whatever the reason)."""
    user, record = require_admin_computer()
    row = (_locked if lock else _read)({'public_id': str(change or '')})
    if not row or row.user != user or row.computer_session != record['hash']:
        _refuse(_('This change was not started here. Start again.'), 'change_unknown')
    return row


def _state(row):
    late = row.state == WAITING and _expired(row)
    return {'state': 'expired' if late else row.state.lower(), 'because': row.closed_because or None,
            'expires_in_s': 0 if late or row.state != WAITING else _seconds_left(row), 'page': row.setting_page,
            'key': row.setting_key, 'value': row.new_value or '', 'before': row.before_value or ''}


def status(change):
    """For the computer that started it: waiting, done, cancelled or expired. Changes nothing."""
    return _state(_mine(change))


def cancel(change):
    """Cancel on the computer. One already closed stays as it is; the answer says how it ended."""
    row = _mine(change, lock=True)
    if row.state == WAITING:
        _close(row, CANCELLED, BY_COMPUTER)
    return status(change)


# ---------- the key phone ----------

def show(change):
    """What the phone shows before the fingerprint. Read with the phone's own sign-in; changes nothing."""
    user, _binding = _require_app()
    row = _open(_read({'public_id': str(change or '')}), user)
    if row.setting_page == UPDATES:
        from erpnext_drive_integrations.desktop_updates import service
        label, default, span = service.about(row)
    else:
        doctype, label, default, span, _owner_only = admin_phone.known_setting(row.setting_page, row.setting_key)
        if _stored(doctype, row.setting_key) != (row.before_value or ''):
            admin_phone.refuse_changed()
    return {'change': change, 'page': row.setting_page, 'key': row.setting_key, 'label': label,
            'default': admin_phone._plain(default), 'range': span, 'before': row.before_value or '',
            'value': row.new_value or '', 'reason': row.reason, 'started_at': _text(row.creation),
            'computer_signed_in_at': _text(row.computer_signed_in_at), 'expires_in_s': _seconds_left(row)}


def confirm(change, page, key, value, reason, before):
    """`admin_setting_set` with a computer's change: save exactly that change, once. See the module text for the order;
    the caller has written down the request ID (`request_log.once`)."""
    presence.guard('approve')
    user, binding = _require_app()
    _signatures_on()
    row = _open(_locked({'public_id': str(change or '')}), user)
    sent = (page, key, admin_phone.as_text(admin_phone.sent_value(value)), str(reason or '').strip(),
            None if before is None else str(before).strip())
    if sent != (row.setting_page, row.setting_key, row.new_value or '', row.reason, row.before_value or ''):
        _tried(row, 'change_mismatch')
        _refuse(_('What was sent is not the change you were shown. Nothing was changed. Scan the code again.'),
                'change_mismatch')
    if page != UPDATES:
        doctype, _label, default, _span, owner_only = admin_phone.known_setting(page, key)
        if owner_only:
            _owner_only()
    from erpnext_drive_integrations.portal import mobile
    phone, phone_at = binding['browser'][:12], _site_time(mobile.signed_in_at(binding))
    note = (f'Started on the computer signed in at {_text(row.computer_signed_in_at)} (sign-in {row.computer_mark}), '
            f'confirmed on the key phone signed in at {_text(phone_at)} (sign-in {phone}). ')
    if page == UPDATES:
        from erpnext_drive_integrations.desktop_updates import service
        answer = service.approve(row, user, note)
    else:
        answer = admin_phone.change_setting(page, key, row.new_value or '', row.reason, row.before_value or '', note)
    # The last look, after the save and its Activity Log row: what is stored is what the phone showed. A page that
    # stored something else is undone, and nothing is called done that was undone before this line.
    if page != UPDATES and not _same(default, _stored(doctype, key), row.new_value or ''):
        _refuse(_('The setting was not saved the way you saw it, so nothing was changed. Scan the code again.'),
                'not_saved')
    _close(row, DONE, SAVED, phone_mark=phone, phone_signed_in_at=phone_at, saved_request_id=request_log.given(
        (getattr(frappe.local, 'form_dict', None) or {}).get('request_id')))
    return answer


def stop(change):
    """ "Not me" on the phone: this person did not start it. Closed if it still waits, written down, and the admins and
    the owners are told. It only takes something away, so it needs no fingerprint and no check-in."""
    user, _binding = _require_app()
    row = _locked({'public_id': str(change or '')})
    if row and row.user != user:
        _not_yours(row)
    if not row or row.state == DONE:
        _gone()
    if row.closed_because != NOT_ME:
        _close(row, CANCELLED, NOT_ME)
        _log(user, 'stopped with "Not me"', f'Started on the computer signed in at {_text(row.computer_signed_in_at)} '
             f'(sign-in {row.computer_mark}). Nothing was changed.')
        _tell(row.name)
        if _read({'name': row.name}).closed_because != NOT_ME:
            request_log.in_progress()  # a database lock error while telling undid the stop: the app sends it again
    return {'code': 'done'}


# ---------- one row ----------

def _read(filters):
    return frappe.db.get_value(DOCTYPE, filters, ROW, as_dict=True)


def _locked(filters):
    """The row, locked until this request ends. A row that changed after this request's first read, or a wait that ran
    out, is `in_progress`: nothing was done, and the same request sent again sees the row as it is then."""
    try:
        return frappe.db.get_value(DOCTYPE, filters, ROW, as_dict=True, for_update=True)
    except request_log._busy():
        request_log.in_progress()


def _expired(row):
    return frappe.utils.now_datetime() >= frappe.utils.get_datetime(row.expires_at)


def _seconds_left(row):
    return int((frappe.utils.get_datetime(row.expires_at) - frappe.utils.now_datetime()).total_seconds())


def _open(row, user):
    """The row, when this person may confirm it now."""
    if row and row.user != user:
        _not_yours(row)
    if not row or row.state != WAITING or _expired(row):
        _gone()
    if not _computer_live(row):
        _refuse(_('The computer was signed out, so nothing was changed. Sign in there and start again.'),
                'computer_signed_out')
    return row


def _gone():
    _refuse(_('This code does not work any more. Nothing new was changed. Show a new code on the computer.'),
            'change_gone')


def _not_yours(row):
    _tried(row, 'change_not_yours')
    _refuse(_('Another person\'s account started this change. You cannot confirm it. Nothing was changed.'),
            'change_not_yours', frappe.PermissionError)


def _close(row, state, because, **more):
    try:
        frappe.db.set_value(DOCTYPE, row.name, dict(more, state=state, closed_because=because, open_key=None,
                                                    closed_at=frappe.utils.now_datetime()), update_modified=True)
    except request_log._busy():
        request_log.in_progress()


def _text(moment):
    return str(moment)[:19] if moment else None


# ---------- the record ----------

def _log(user, what, detail):
    """An Activity Log row (`computer-change: ...`); never stops the work."""
    try:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{RECORD}: {what}'[:140], 'content': detail[:2000],
                        'operation': '', 'status': 'Success', 'user': user}).insert(ignore_permissions=True)
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{RECORD} not recorded')


def _tried(row, what):
    """A refusal that may mean someone tries it on is written down although the request itself is undone: by a
    background job queued now, never by a commit in a request that keeps its ID (as face_phone.record_refused). Once
    per person and change in TRIED_EVERY_S, so repeating it cannot fill the log."""
    try:
        key = frappe.cache.make_key(f'p364:tried:{row.name}:{frappe.session.user}')
        if not frappe.cache.set(key, 1, ex=TRIED_EVERY_S, nx=True):
            return
    except Exception:  # noqa: BLE001 - no cache: rather a row too many than none
        pass
    frappe.enqueue('erpnext_drive_integrations.custom_hr.computer_changes.record_tried', queue='short',
                   enqueue_after_commit=False, user=frappe.session.user, what=what, detail=(
                       f'The change was started by {row.user} on the computer signed in at '
                       f'{_text(row.computer_signed_in_at)} (sign-in {row.computer_mark}). Nothing was changed.'))


def record_tried(user, what, detail):
    """Background job (`_tried`)."""
    _log(user, what, detail)


STOPPED_TITLE = 'A settings change from a computer was stopped with "Not me"'
STOPPED_DETAIL = ('An admin was asked on the key phone to confirm a settings change started on a computer with the same '
                  'account, and said it was not them. Nothing was changed. Someone may be using that computer sign-in: '
                  'end the person\'s other sign-ins. Who and when is in the Activity Log (subject "' + RECORD + '").')


def _tell(name):
    """The admins (critical: by mail too) and every owner. No values and no names. Neither stops the stop."""
    from erpnext_drive_integrations.custom_hr import app_settings
    told = 0
    try:
        told = app_settings.tell_owners(STOPPED_TITLE, STOPPED_DETAIL)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='The owners could not be told of a stopped change')
    try:
        app_settings.alert(f'{RECORD}-stopped-{str(name).lower()}'[:80], STOPPED_TITLE, STOPPED_DETAIL + (
            '' if told else ' No owner could be told: tell the owner yourself.'), severity='critical')
    except Exception:  # noqa: BLE001
        frappe.log_error(title='The admins could not be told of a stopped change')


def purge():
    """Daily: a change nobody confirmed goes after `computer_change_keep_days`. Saved and stopped ones stay as the record."""
    limit = frappe.utils.now_datetime() - datetime.timedelta(days=int(presence.setting('computer_change_keep_days')))
    for filters in ({'state': WAITING}, {'state': CANCELLED, 'closed_because': ['in', [BY_COMPUTER, REPLACED]]}):
        frappe.db.delete(DOCTYPE, dict(filters, creation=['<', limit]))
