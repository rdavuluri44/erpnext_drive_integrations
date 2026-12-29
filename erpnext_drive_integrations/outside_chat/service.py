"""Outside communication through the company's Telegram bot, on the site (P178). The rules are in `rules.py`, the
calls to Telegram in `telegram.py`, the outside rooms of the chat server in `rooms.py`.

What happens to one update from Telegram (`receive`, called by the bot's address in `api.py`):
1. It is saved in the log (Outside Chat Message) in the same request, whatever it is. One update is saved once.
2. Until the sender has shared their own number, nothing is passed on: the bot asks for the number.
3. A shared contact counts only when it is the sender's own. The number is then compared with the suppliers and
   customers (`match_number`, the one place that does it).
4. A message of a verified outsider lands where `rules.landing` says, in that outsider's one thread of that
   department (Outside Chat Thread).
5. Nothing is sent from the request itself. A background job (`flush`) passes waiting messages on: an outsider's
   message into the thread in the outside room, the bot's own words to Telegram. A run every minute (`heal`)
   repeats what failed, a limited number of times; then the message is marked and the admin is told. One run at
   a time passes messages on, on the whole site; who asks meanwhile is served by the run that is under way.

The log is written by this file only, and even this file cannot change what a saved message says
(`check_message`): an outsider's edit is a new row that names the row it replaces.

The second part (5 December 2026), all through the same log and the same background job:
* `notify_outsider`: a message about one record from any module of the business system. Through the bot when
  one verified Telegram account is known for the supplier or customer; otherwise, and when Telegram does not
  deliver it, by mail (`_mail_fallback`). A text with a word of the admin's sensitive list is refused: only a
  link is sent. The department's room is told what was sent, for whom, and whether it arrived (`_tell_room`).
* `ask_consent` and a press on one of its buttons (`_consent_press`): the answer, the time, the verified account
  and the exact wording are kept in Outside Chat Consent. One answer only. A record of consent, not a signature.
  `expire_consents` (every minute) ends what was not answered in time.
* `move_thread`: a member moves a thread to another department's room (asked for in the chat room with
  `!move`, read by `rooms.pull`); from the front desk this assigns a department.
* `edit_for_outsider`, `delete_for_outsider`: a member's edit or deletion inside the window, as new rows.
* `check_waiting` (every minute): the admin's alert when a message waits at the front desk.
* `review_reminder` (daily): the admin's monthly reminder to review the member lists.

**Site config** (names only; values are private): `cloud_outside_chat` with `bot_token_file` or `bot_token`,
`webhook_secret_file` or `webhook_secret`, and `test_recipients` on a test site; `cloud_features.outside_chat`
must be `true`. The chat server is reached through the chat rooms module's `chat_rooms` setting.

**Refusal codes:** the bot's address answers `not_available`, `not_permitted`, `too_large`, `rate_limited`,
`failed`; saving the admin's records `room_label_needed`, `room_department_needed`, `department_taken`,
`front_desk_exists`, `member_user_invalid`, `project_staff`, `member_duplicate`, `route_invalid`,
`route_duplicate`, `setting_out_of_range`; the kept records `service_only`, `log_unchangeable`, `kept_record`; a
member's message that is not sent `text_empty`, `text_too_long`, `file_attach_again`, `file_not_sent`, `file_person_unsure`,
`file_role`, `file_limit`; a press on a file's button `file_gone`, `file_ended`, `file_used_up`, `rate_limited`; a message not
passed on keeps one of `file_withdrawn`,
`telegram_blocked`, `telegram_unreachable`, `telegram_failed`, `not_configured`, `not_test_recipient`,
`chat_not_configured`, `room_not_made`, `room_not_ours`, `chat_failed`, `no_front_desk`, `not_started`,
`several_accounts`; a message from a record `room_unknown`, `record_needed`, `party_unknown`, `sensitive_text`,
`link_invalid`, `not_a_member`, `record_not_permitted`, `rate_limited`; a consent `consent_options_invalid`,
`outsider_not_verified`, `consent_closed`, and for a press `consent_not_yours`, `consent_not_verified`,
`consent_answered`, `consent_expired`; a move `move_not_member`, `move_thread_closed`, `move_unknown_room`,
`move_same_room`, `move_not_allowed`, `move_count_invalid`; a member's edit or deletion `edit_nothing`,
`edit_not_writer`, `edit_already_deleted`, `edit_window_passed`.
"""
import json
import time
from datetime import timedelta

import frappe
from frappe.utils import escape_html, get_datetime, now_datetime

from erpnext_drive_integrations import cache_hash
from erpnext_drive_integrations.outside_chat import rules, telegram
from erpnext_drive_integrations.phone_app import crash

FEATURE = 'outside_chat'
SOURCE = 'outside-chat'   # the admin inbox's source for these alerts
FLAG = 'outside_chat_service'
FLUSH_JOB = 'erpnext_drive_integrations.outside_chat.service.flush'
SYNC_JOB = 'erpnext_drive_integrations.outside_chat.rooms.sync'
WEBHOOK = '/api/method/erpnext_drive_integrations.outside_chat.api.telegram'
REFUSED_WINDOW = 600
CHAT_NAME_FIELD = 'custom_chat_name'
ROOM_FIELDS = ['name', 'label', 'department', 'front_desk', 'enabled', 'matrix_room_id', 'pull_position']
ROOM_SERVICE_FIELDS = ('matrix_room_id', 'pull_position')
MEMBER_SERVICE_FIELDS = ('department_when_added', 'removed_reason', 'removed_at')
REVIEW_FIELD = 'review_reminded_for'   # the month the admin was last reminded for; written by the service


def feature_on():
    """The feature switch `outside_chat` in cloud_features: off unless it is set to true."""
    return (frappe.conf.get('cloud_features') or {}).get(FEATURE) is True


def refuse(message, code, exc=None):
    crash.refuse(message, code, exc)


def settings():
    values = {}
    if frappe.db.exists('DocType', rules.SETTINGS_DOCTYPE):
        # The stored rows: get_single_value answers 0 for a number that was never stored, and 0 is a value of its own here.
        values = frappe.db.get_singles_dict(rules.SETTINGS_DOCTYPE, cast=False)
    return rules.settings_from(values)


def alert(key, severity, title, detail, link='/desk/outside-chat-room', resolved=False):
    """One alert in the admin inbox. It never fails what raised it, and its text holds no message and no secret."""
    alerts = crash._alerts()
    if not alerts:
        return
    try:
        alerts.upsert(SOURCE, alerts.validate({
            'key': str(key).lower()[:80], 'severity': severity, 'state': 'resolved' if resolved else 'open',
            'title': title, 'detail': detail, 'link': link}))
    except telegram.too_long():
        raise
    except Exception:  # noqa: BLE001 - the inbox is the admin's; it never fails the bot
        frappe.log_error(title='Outside chat: an alert was not raised')


def _cache_key(key):
    cache = frappe.cache
    return cache.make_key(key) if hasattr(cache, 'make_key') else key


def mark(key, value, seconds):
    """A mark for the next run, in the cache; without it the next run only begins at the start."""
    frappe.cache.set(_cache_key(key), value, ex=int(seconds))


def marked(key):
    value = frappe.cache.get(_cache_key(key))
    return value.decode() if isinstance(value, bytes) else value


def _bump(key, seconds):
    """Add one to a count in the cache that lasts `seconds`; answers the new count (INCR and EXPIRE together)."""
    pipe = frappe.cache.pipeline()
    name = _cache_key(key)
    pipe.incrby(name, 1)
    pipe.expire(name, seconds)
    return int(pipe.execute()[0])


def _once(key, seconds):
    """True the first time within `seconds` (one atomic SET NX EX, shared by all workers)."""
    return bool(frappe.cache.set(_cache_key('outside-chat:once:' + key), 1, ex=int(seconds), nx=True))


def refused_call():
    """A call without the secret or with a wrong one: counted; the admin is told when they keep coming, at most
    once an hour."""
    count = _bump('outside-chat:refused:%d' % (int(time.time()) // REFUSED_WINDOW), REFUSED_WINDOW + 60)
    if count >= settings()['refused_calls_before_alert'] and _once('refused-told', 3600):
        alert('webhook-refused', 'warning', 'Outside chat: calls to the bot\'s address with a wrong secret',
              f'{count} or more in {REFUSED_WINDOW // 60} minutes. Someone is calling the address, or the secret '
              'given to Telegram differs from the site\'s. See the SOP "Communicating with outsiders through the '
              'company bot".')


# ---------- records: read ----------

def rooms_list():
    rows = frappe.get_all(rules.ROOM, fields=ROOM_FIELDS)
    return [dict(row, enabled=bool(row.get('enabled')), front_desk=bool(row.get('front_desk'))) for row in rows]


def routes():
    return frappe.get_all(rules.ROUTE, fields=['contact_type', 'room'])


def _room(name, rooms=None):
    return next((room for room in (rooms if rooms is not None else rooms_list()) if room['name'] == name), None)


def match_number(number, contact=None):
    """The one place an outsider's number is compared with the business system: (state, parties).

    ERPNext keeps a party's numbers in three places, all read here: the rows of a Contact (`Contact Phone`),
    the Contact's own `mobile_no` and `phone`, and the `mobile_no` copied onto the Supplier or Customer. A Contact
    belongs to a party through its `Dynamic Link` rows. Disabled parties do not count. Numbers are compared as
    full international numbers (`rules.full_number`), never by their ending."""
    code = settings()['default_country_code']
    same = lambda value: bool(value) and rules.full_number(value, code) == number  # noqa: E731
    contacts = {row['parent'] for row in frappe.get_all('Contact Phone', filters={'parenttype': 'Contact'},
                                                        fields=['parent', 'phone']) if same(row.get('phone'))}
    contacts |= {row['name'] for row in frappe.get_all('Contact', fields=['name', 'mobile_no', 'phone'])
                 if same(row.get('mobile_no')) or same(row.get('phone'))}
    parties = set()
    if contacts:
        for link in frappe.get_all('Dynamic Link', filters={'parenttype': 'Contact', 'parent': ['in', sorted(contacts)]},
                                   fields=['link_doctype', 'link_name']):
            if link.get('link_doctype') in rules.CONTACT_TYPES and link.get('link_name'):
                parties.add((link['link_doctype'], link['link_name']))
    for kind in rules.CONTACT_TYPES:
        rows = {row['name']: row for row in frappe.get_all(kind, fields=['name', 'mobile_no', 'disabled'])}
        parties |= {(kind, name) for name, row in rows.items() if same(row.get('mobile_no'))}
        parties = {(k, n) for k, n in parties if k != kind or (n in rows and not rows[n].get('disabled'))}
    others = frappe.get_all(rules.CONTACT, filters={'number': number, 'state': rules.VERIFIED}, pluck='name')
    return rules.match_state(parties, other_account=any(name != contact for name in others))


def project_staff(user, employee=None):
    """Whether this person works on a project: an enabled member of an enabled field site, or a worker of a team.
    Project staff do not communicate with outsiders."""
    if not frappe.db.exists('DocType', 'Field Site'):
        return False
    for site in frappe.get_all('Field Site Member', filters={'parenttype': 'Field Site', 'user': user, 'enabled': 1},
                               pluck='parent'):
        if frappe.db.get_value('Field Site', site, 'enabled'):
            return True
    return bool(employee and frappe.get_all('Field Worker Assignment', filters={'employee': employee}, pluck='name'))


def person(user):
    """What the member rules need to know about one person."""
    row = frappe.db.get_value('User', user, ['enabled', 'user_type', CHAT_NAME_FIELD], as_dict=True)
    employee = frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, ['name', 'department'],
                                   as_dict=True)
    from erpnext_drive_integrations.chat_rooms import rules as chat_rules
    name = row.get(CHAT_NAME_FIELD) if row else None
    return {'enabled': bool(row and row.get('enabled') and row.get('user_type') == 'System User'
                            and user not in ('Administrator', 'Guest')),
            'chat_name': name if chat_rules.valid_chat_name(name) else None,
            'project_staff': project_staff(user, employee and employee.get('name')),
            'department': (employee and employee.get('department')) or None}


# ---------- records: what the admin saves (the records' `validate`) ----------

def _by_hand(doc):
    flags = frappe.flags
    return not (doc.flags.get(FLAG) or flags.in_install or flags.in_migrate or flags.in_patch)


def _keep(doc, fields):
    """What the service writes cannot be changed by hand."""
    before = None if doc.is_new() else doc.get_doc_before_save()
    for field in fields:
        doc.set(field, before.get(field) if before else None)
    return before


def _changed():
    """The admin changed a room or its list: the rooms follow at once (after the save), where the feature is on."""
    if feature_on():
        frappe.enqueue(SYNC_JOB, queue='short', enqueue_after_commit=True)


def check_room(doc):
    if not _by_hand(doc):
        return
    _keep(doc, ROOM_SERVICE_FIELDS)
    try:
        doc.label = rules.label(doc.label)
    except rules.OutsideChatError as error:
        refuse(str(error), error.code)
    others = [room for room in rooms_list() if room['name'] != doc.name]
    if doc.front_desk:
        doc.department = None
        if any(room['front_desk'] for room in others):
            refuse('There is one front desk room. Change the existing one.', 'front_desk_exists')
    elif not doc.department:
        refuse('Choose the department this outside room belongs to.', 'room_department_needed')
    elif any(room.get('department') == doc.department for room in others):
        refuse('This department already has an outside room.', 'department_taken')


def check_member(doc):
    if not _by_hand(doc):
        return
    before = _keep(doc, MEMBER_SERVICE_FIELDS)
    if not doc.enabled:
        return
    who = person(doc.user) if doc.user else {}
    duplicate = any(name != doc.name for name in frappe.get_all(
        rules.MEMBER, filters={'room': doc.room, 'user': doc.user}, pluck='name'))
    problem = rules.member_problem(bool(who.get('enabled')) and bool(frappe.db.exists(rules.ROOM, doc.room)),
                                   who.get('project_staff'), duplicate)
    if problem:
        refuse(problem[0], problem[1], frappe.ValidationError)
    if not before or not before.get('enabled') or before.get('user') != doc.user:
        # Put on the list (again) by the admin: the department they are in now is the one that is watched.
        doc.department_when_added, doc.removed_reason, doc.removed_at = who.get('department'), None, None


def check_route(doc):
    if not _by_hand(doc):
        return
    room = _room(doc.room)
    if doc.contact_type not in rules.CONTACT_TYPES or not room or room['front_desk']:
        refuse('A route names a kind of contact and a department\'s outside room. The front desk is where '
               'everything else goes; it needs no route.', 'route_invalid')
    if any(name != doc.name for name in frappe.get_all(
            rules.ROUTE, filters={'contact_type': doc.contact_type, 'room': doc.room}, pluck='name')):
        refuse('This route is already on the list.', 'route_duplicate')


def check_settings(doc):
    if _by_hand(doc):
        _keep(doc, (REVIEW_FIELD,))
    for spec in rules.SETTINGS:
        try:
            doc.set(spec['key'], rules.checked_setting(spec['key'], doc.get(spec['key'])))
        except ValueError as error:
            refuse(str(error), 'setting_out_of_range')
    for spec in rules.TEXT_SETTINGS:
        try:
            doc.set(spec['key'], rules.TEXT_CHECKS[spec['key']](doc.get(spec['key'])))
        except ValueError as error:
            refuse(str(error), 'setting_out_of_range')
    if doc.working_end_hour <= doc.working_start_hour:
        refuse('Working hours end after they start.', 'setting_out_of_range')


def service_only(doc):
    """An outsider's record or a thread is written by the service, never by a form, an import or a direct save."""
    if _by_hand(doc):
        refuse('This record is written only by the outside chat service.', 'service_only', frappe.PermissionError)


def check_message(doc):
    """The log: written by the service only, and what a saved message says is fixed for good, for the service
    too. Only the delivery marks change; the room, the thread and the two message ids are written once."""
    service_only(doc)
    if doc.is_new() or not doc.flags.get(FLAG):
        return
    before = doc.get_doc_before_save()
    for field in rules.MESSAGE_FIXED_FIELDS + rules.MESSAGE_ONCE_FIELDS:
        was, now = before.get(field), doc.get(field)
        if (was or None) == (now or None) or (field in rules.MESSAGE_ONCE_FIELDS and not was):
            continue
        refuse('A saved message is never changed: a correction is a new message.', 'log_unchangeable',
               frappe.PermissionError)


def check_consent(doc):
    """A consent: written by the service only. What was asked is fixed for good; the answer and how it ended
    are written once; after it is answered or has ended nothing changes any more, for the service too."""
    service_only(doc)
    if doc.is_new():
        return
    before = doc.get_doc_before_save()
    closed = before.get('state') != rules.ASKED
    for field in rules.CONSENT_FIXED_FIELDS + rules.CONSENT_ONCE_FIELDS + ('state',):
        was, now = before.get(field), doc.get(field)
        if (was or None) == (now or None):
            continue
        if not closed and (field == 'state' or (field in rules.CONSENT_ONCE_FIELDS and not was)):
            continue
        refuse('A consent is never changed: what was asked and what was answered stay as they are.',
               'consent_closed', frappe.PermissionError)


def kept(doc):
    """The records of outside communication are never deleted."""
    flags = frappe.flags
    if not (flags.in_install or flags.in_migrate or flags.in_patch):
        refuse('This is kept as the record of what was said to and by an outsider.', 'kept_record',
               frappe.PermissionError)


# ---------- records: what the service writes ----------

def _insert(values):
    doc = frappe.get_doc(values)
    doc.flags.outside_chat_service = True
    return doc.insert(ignore_permissions=True)


def _save(doc):
    doc.flags.outside_chat_service = True
    doc.save(ignore_permissions=True)


def _contact(update):
    """The outsider's record, made at their first update. Telegram's name for them is kept as it is now."""
    key = str(update['user_id'])
    name = frappe.db.get_value(rules.CONTACT, {'telegram_user_id': key}, 'name')
    if not name:
        return _insert({'doctype': rules.CONTACT, 'telegram_user_id': key, 'shown_name': update['name'],
                        'username': update['username'], 'state': rules.UNKNOWN, 'first_seen_at': now_datetime()})
    doc = frappe.get_doc(rules.CONTACT, name, for_update=True)
    if (doc.shown_name or '') != update['name'] or (doc.username or '') != update['username']:
        doc.shown_name, doc.username = update['name'], update['username']
        _save(doc)
    return doc


def _thread(contact, room):
    """The outsider's one thread in this department, made the first time it is needed."""
    name = frappe.db.get_value(rules.THREAD, {'outsider': contact.name, 'room': room}, 'name')
    if name:
        doc = frappe.get_doc(rules.THREAD, name, for_update=True)
        if doc.state == rules.MOVED:
            # The person is back in this department (moved back, or the rules send them here again): the one
            # thread they have here is used again. When it was moved away, and by whom, stays on it.
            doc.state, doc.moved_to = rules.OPEN, None
            _save(doc)
        return doc
    return _insert({'doctype': rules.THREAD, 'outsider': contact.name, 'room': room, 'state': 'Open',
                    'opened_at': now_datetime()})


def _in(contact, update, delivery, room=None, thread=None, kind=rules.KIND_MESSAGE, text=None, version=1,
        replaces=None, failure=None, reference_doctype=None, reference_name=None):
    now = now_datetime()
    return _insert({
        'doctype': rules.MESSAGE, 'direction': rules.IN, 'kind': kind, 'outsider': contact.name, 'room': room,
        'thread': thread, 'text': update['text'] if text is None else text, 'at': now,
        'reference_doctype': reference_doctype, 'reference_name': reference_name,
        'telegram_chat_id': str(update['chat_id']), 'telegram_message_id': str(update['message_id']),
        'telegram_update_id': str(update['update_id']), 'telegram_date': str(update['date'] or ''),
        'reply_to': str(update['reply_to'] or '') or None, 'version': version, 'replaces': replaces,
        'edited_at': now if version > 1 else None, 'delivery': delivery, 'failure': failure, 'tries': 0})


def send_text(contact, text, room=None, thread=None, kind=rules.KIND_BOT, written_by=None, markup=None,
              callback_id=None, matrix_event_id=None, reference_doctype=None, reference_name=None,
              triggered_by=None, version=1, replaces=None, mail_to=None, room_copy=None, file_link=None):
    """Save one message to an outsider in the log; the background job sends it. Every message to an outsider,
    whoever starts it, goes through here, so nothing is sent that is not in the log first.

    `version` above 1 with `replaces` changes a message already sent (Telegram shows it as edited) instead of
    sending a new one; the kind "Deleted for the outsider" removes it. `mail_to` is where the text goes by mail
    when Telegram does not deliver it; `room_copy` asks for the department's room to be told what was sent."""
    now = now_datetime()
    return _insert({
        'doctype': rules.MESSAGE, 'direction': rules.OUT, 'kind': kind, 'outsider': contact.name, 'room': room,
        'thread': thread, 'text': rules.clean_text(text), 'at': now, 'written_by': written_by,
        'telegram_chat_id': str(contact.telegram_user_id), 'matrix_event_id': matrix_event_id,
        'markup': json.dumps(markup, separators=(',', ':')) if markup else None, 'callback_id': callback_id,
        'reference_doctype': reference_doctype, 'reference_name': reference_name, 'triggered_by': triggered_by,
        'version': version, 'replaces': replaces, 'edited_at': now if version > 1 else None, 'mail_to': mail_to,
        'room_copy': room_copy, 'file_link': file_link, 'delivery': rules.WAITING, 'tries': 0})


# ---------- an update from Telegram ----------

def receive(update):
    """One update that passed the secret check (see the top of this file). Runs inside the request: it only reads
    and writes records and queues the job; nothing is sent from here."""
    if frappe.db.exists(rules.MESSAGE, {'telegram_update_id': str(update['update_id'])}):
        return {'ok': True, 'repeated': True}
    values = settings()
    minute = int(time.time()) // 60
    count = _bump('outside-chat:in:%s:%d' % (update['user_id'], minute), 120)
    if count > values['inbound_per_sender_minute']:
        if count == values['inbound_per_sender_minute'] + 1:
            name = frappe.db.get_value(rules.CONTACT, {'telegram_user_id': str(update['user_id'])}, 'name')
            if name:
                send_text(frappe.get_doc(rules.CONTACT, name), rules.TOO_MANY)
                _queue(name)
            if _once('flood-told', 3600):
                alert('inbound-flood', 'warning', 'Outside chat: one sender is writing too fast',
                      'Messages above the limit for one sender in a minute are dropped unread and not saved. '
                      'The limit is a setting (Outside Chat Settings).', '/desk/outside-chat-settings')
        return {'ok': True, 'ignored': True}
    contact = _contact(update)
    if update['kind'] == 'choice' and rules.consent_press(update['data']):
        _consent_press(contact, update, rules.consent_press(update['data']))
    elif update['kind'] == 'choice' and rules.file_press(update['data']):
        from erpnext_drive_integrations.outside_chat import files
        files.press(contact, update, rules.file_press(update['data']))
    elif update['kind'] == 'choice':
        _choice(contact, update, values)
    elif update['kind'] == 'edit':
        _edit(contact, update, values)
    else:
        share = rules.contact_share(update)
        if share:
            _share(contact, update, share)
        elif contact.state != rules.VERIFIED:
            _in(contact, update, rules.KEPT)
            send_text(contact, rules.ASK_NUMBER, markup=rules.share_keyboard())
        elif rules.command(update['text']):
            _in(contact, update, rules.KEPT)
            _rematch(contact)
            _where(contact, ask=rules.command(update['text']) == 'department')
        else:
            _message(contact, update, values)
            if update['content'] in rules.FILES and _once('file-told-' + contact.name, rules.FILE_TOLD_SECONDS):
                send_text(contact, rules.FILE_NOT_TAKEN)
    _queue(contact.name)
    return {'ok': True}


def _queue(contact):
    frappe.enqueue(FLUSH_JOB, queue='short', enqueue_after_commit=True, contact=contact)


def _allowed(contact, rooms):
    kinds = {kind for kind, _ in rules.parties_from(contact.parties)}
    return rules.allowed_rooms(kinds, routes(), rooms)


def _land(contact, reply_room=None, ask=False):
    rooms = rooms_list()
    allowed = _allowed(contact, rooms)
    chosen = None
    if not ask and contact.current_room and contact.current_until \
            and now_datetime() <= get_datetime(contact.current_until):
        chosen = contact.current_room
    moved_to = contact.assigned_room and _room(contact.assigned_room, rooms)
    assigned = contact.assigned_room if moved_to and moved_to['enabled'] else None
    how, room = rules.landing(reply_room, contact.match_state, allowed, chosen, rules.front_desk(rooms), assigned)
    return how, room, allowed, rooms


def _reply_room(contact, reply_to):
    """The department that sent the message this one answers (an alert about a record, a member's answer)."""
    if not reply_to:
        return None
    room = frappe.db.get_value(rules.MESSAGE, {'outsider': contact.name, 'direction': rules.OUT,
                                               'telegram_message_id': str(reply_to)}, 'room')
    found = room and _room(room)
    if not found or not found['enabled']:
        return None
    # A thread that was moved away is closed in that room: the answer goes where the person was moved to.
    state = frappe.db.get_value(rules.THREAD, {'outsider': contact.name, 'room': room}, 'state')
    return None if state == rules.MOVED else room


def _no_front_desk():
    alert('no-front-desk', 'critical', 'Outside chat: there is no front desk room',
          'An outsider wrote and there is no enabled front desk room to take the message. It is saved in the log '
          'but nobody was shown it. Make one room the front desk (Outside Chat Room) and give it members.')


def _rematch(contact):
    """Compare the verified number with the business system again: a doubtful contact is looked up at every
    message, so a number the admin has since put on the right supplier or customer lands there by itself."""
    state, parties = match_number(contact.number, contact.name)
    text = rules.parties_text(parties)
    if (state, text) != (contact.match_state, contact.parties):
        # What the business system knows has changed: its records decide again, not an earlier move.
        contact.match_state, contact.parties, contact.assigned_room = state, text, None
        _save(contact)


def _message(contact, update, values):
    if contact.match_state != rules.MATCHED:
        _rematch(contact)
    how, room, allowed, _ = _land(contact, _reply_room(contact, update['reply_to']))
    if how == rules.LAND_MENU:
        _in(contact, update, rules.HELD)
        send_text(contact, rules.MENU, markup=rules.menu_keyboard(allowed))
        return
    if how == rules.LAND_NOWHERE:
        _in(contact, update, rules.KEPT, failure='no_front_desk')
        send_text(contact, rules.UNAVAILABLE)
        _no_front_desk()
        return
    thread = _thread(contact, room)
    _in(contact, update, rules.WAITING, room=room, thread=thread.name)
    now = now_datetime()
    thread.last_in_at = now
    thread.waiting_since = thread.waiting_since or now   # since when this thread waits for an answer from inside
    _save(thread)
    if how == rules.LAND_CHOSEN:
        contact.current_until = now + timedelta(hours=values['menu_choice_hours'])
        _save(contact)


def _where(contact, ask=False):
    """Tell a verified outsider where they are writing to, or show the menu."""
    how, room, allowed, rooms = _land(contact, ask=ask)
    if how == rules.LAND_MENU:
        send_text(contact, rules.MENU, markup=rules.menu_keyboard(allowed))
    elif how == rules.LAND_NOWHERE:
        send_text(contact, rules.UNAVAILABLE)
        _no_front_desk()
    else:
        _thread(contact, room)
        desk = _room(room, rooms)['front_desk']
        words = rules.FRONT_DESK if how == rules.LAND_FRONT or desk else rules.CONNECTED
        send_text(contact, words.format(label=_room(room, rooms)['label']), room=room)


def _share(contact, update, share):
    """A shared contact. Only the sender's own number is kept; anyone else's is refused and not written down."""
    how, number = share
    if how != 'own':
        _in(contact, update, rules.KEPT, kind=rules.KIND_SHARE, text=rules.SHARE_NOT_KEPT)
        send_text(contact, rules.SHARE_REFUSED, markup=rules.share_keyboard())
        return
    _in(contact, update, rules.KEPT, kind=rules.KIND_SHARE, text=rules.SHARE_KEPT.format(
        number=rules.shown_number(number)))
    if contact.state == rules.VERIFIED:
        if contact.number == number:
            send_text(contact, rules.SHARE_AGAIN)
            return
        # A person decides about a changed number (the SOP): nothing is joined or replaced by itself.
        send_text(contact, rules.NUMBER_ON_RECORD)
        alert('number-change-' + contact.name, 'warning', 'Outside chat: an outsider shared another number',
              'A verified outsider shared a number that differs from the one on their record. The record was not '
              'changed. Check who is writing before anything is joined (the SOP "Communicating with outsiders '
              'through the company bot").', '/desk/outside-chat-contact/' + contact.name)
        return
    state, parties = match_number(number, contact.name)
    contact.state, contact.number, contact.number_verified_at = rules.VERIFIED, number, now_datetime()
    contact.match_state, contact.parties = state, rules.parties_text(parties)
    _save(contact)
    _where(contact)


def _choice(contact, update, values):
    """A menu button. The room it names counts only when it is one this contact may reach now."""
    room = rules.choice(update['data'])
    rooms = rooms_list()
    allowed = _allowed(contact, rooms) if contact.state == rules.VERIFIED and contact.match_state == rules.MATCHED else []
    if room not in {r['name'] for r in allowed}:
        _in(contact, update, rules.KEPT, kind=rules.KIND_CHOICE, text='[menu choice refused]')
        send_text(contact, rules.CHOICE_REFUSED, callback_id=update['callback_id'],
                  markup=rules.menu_keyboard(allowed) if len(allowed) > 1 else None)
        return
    label = _room(room, rooms)['label']
    thread = _thread(contact, room)
    _in(contact, update, rules.KEPT, kind=rules.KIND_CHOICE, text=rules.CHOSE.format(label=label), room=room,
        thread=thread.name)
    contact.current_room, contact.assigned_room = room, None   # the person's own choice replaces an earlier move
    contact.current_until = now_datetime() + timedelta(hours=values['menu_choice_hours'])
    _save(contact)
    held = frappe.get_all(rules.MESSAGE, filters={'outsider': contact.name, 'delivery': rules.HELD},
                          fields=['name', 'creation'])
    for row in sorted(held, key=lambda r: (r.get('creation'), r['name'])):
        doc = frappe.get_doc(rules.MESSAGE, row['name'], for_update=True)
        doc.room, doc.thread, doc.delivery = room, thread.name, rules.WAITING
        _save(doc)
    if held:
        now = now_datetime()
        thread.last_in_at, thread.waiting_since = now, thread.waiting_since or now
        _save(thread)
    send_text(contact, rules.CONNECTED.format(label=label), room=room, callback_id=update['callback_id'])


def _edit(contact, update, values):
    """An outsider changed a message: the earlier version stays, the new one is a new row that names it."""
    rows = frappe.get_all(rules.MESSAGE, filters={'outsider': contact.name, 'direction': rules.IN,
                                                  'telegram_message_id': str(update['message_id'])},
                          fields=['name', 'version', 'room', 'thread', 'delivery', 'kind'])
    if not rows:
        if contact.state == rules.VERIFIED:
            _message(contact, update, values)
        else:
            _in(contact, update, rules.KEPT)
        return
    last = max(rows, key=lambda row: int(row.get('version') or 1))
    delivery = rules.HELD if last['delivery'] == rules.HELD else (rules.WAITING if last.get('thread') else rules.KEPT)
    _in(contact, update, delivery, room=last.get('room'), thread=last.get('thread'), kind=last.get('kind'),
        version=int(last.get('version') or 1) + 1, replaces=last['name'])


# ---------- passing messages on (background jobs) ----------

CHAT, TELEGRAM = 'chat', 'telegram'
NOT_ASKED = 0           # as an answer's status: we did not ask, so it says nothing about the service
SILENT_AFTER = 2        # so many different rooms, or people on Telegram, without an answer: the whole service is silent
AFTER, SILENT = 'outside-chat:after:', 'outside-chat:silent:'     # the marks of `Silence` for the next runs
TRY_SECONDS = 50        # two jobs a minute and one at each message pass on what waits; within this time they are one try


class Silence:
    """Who gave no answer at all in this run. A room or person that did not is not asked again in it, and neither is anybody
    else of a service that is silent: each would wait as long. The next run begins after those, and within the same minute a
    silent service is not asked by another job. Not asked counts as a minute, but no message fails for it."""

    def __init__(self, contact=None):
        self.began, self.everybody = time.monotonic(), contact is None
        self.who, self.last = set(), {}
        self.taken = None       # the last message Telegram took in this run
        self.row = {service: SILENT_AFTER if marked(SILENT + service) else 0 for service in (CHAT, TELEGRAM)}
        self.after = {service: marked(AFTER + service) if self.everybody else None for service in (CHAT, TELEGRAM)}

    def turn(self, service, who):
        """Where this room or person comes in the run: by name, round from the one the last silence ended at."""
        after = self.after[service]
        return (0, '') if after is None else (int(str(who) <= after), str(who))

    def skips(self, service, who):
        return (service, who) in self.who or self.row[service] >= SILENT_AFTER

    def note(self, service, who, answered):
        if answered:
            self.row[service] = 0
        elif (service, who) not in self.who:
            self.who.add((service, who))
            self.last[service] = str(who)
            self.row[service] += 1

    def remember(self):
        left = int(TRY_SECONDS - (time.monotonic() - self.began))
        for service, who in self.last.items():
            if self.everybody:
                mark(AFTER + service, who, 600)
            if self.row[service] >= SILENT_AFTER and left > 0:
                mark(SILENT + service, 1, left)


ASKED = 'outside-chat:asked'    # who asked for a run: outsiders by name, or EVERYBODY
EVERYBODY = '*'
RUN_LOCK = "concat(database(), ':outside-chat-run')"    # the database server's locks are shared by all its databases
RAN, STUCK = 'run-began', 'run-stuck'     # marks: a run began a short while ago; the admin was told that none does
BUSY_MINUTES = 10       # a message kept back by a busy database for longer than this is reported after all


def flush(contact=None):
    """Pass on what waits: an outsider's messages into their thread, messages to an outsider to Telegram. Oldest
    first; each one is settled and saved by itself, so a failure never repeats one that went through. A run that took too
    long stops: that is no message's error.

    One run at a time on the site (6 December 2026): two runs over the same messages locked each other out in the database.
    Whoever asks says so first and then tries the lock, without waiting. If another run has it, that run has not looked
    for the last time who asked, so it passes the messages on: nothing waits for the next minute, no worker stands idle."""
    if not feature_on():
        return 0
    frappe.cache.sadd(ASKED, contact or EVERYBODY)
    done = 0
    while _asked() and _lock_run():
        try:
            done += _run()
        finally:
            _unlock_run()
    return done


def _asked():
    """Who asked for a run and was not served yet."""
    return cache_hash.members(ASKED)


def _lock_run():
    """The database's named lock. It stays through saves, and goes with its connection, so a run that dies frees it."""
    held = frappe.db.sql(f'select get_lock({RUN_LOCK}, 0)')
    return bool(held and held[0][0] == 1)


def _unlock_run():
    frappe.db.sql(f'select release_lock({RUN_LOCK})')


def _run():
    """Serve one of those who asked; only the run that holds the lock takes a name off the list."""
    asked = _asked()
    if not asked:
        return 0
    mark(RAN, 1, BUSY_MINUTES * 60)
    first = EVERYBODY if EVERYBODY in asked else asked[0]
    frappe.cache.srem(ASKED, first)
    frappe.db.commit()      # what was saved before they asked is seen from here on
    contact = None if first == EVERYBODY else first
    silence = Silence(contact)
    try:
        return _flush(contact, silence)
    finally:
        silence.remember()


def _waiting(contact, silence):
    filters = {'delivery': rules.WAITING}
    if contact:
        filters['outsider'] = contact
    rows = frappe.get_all(rules.MESSAGE, filters=filters, fields=['name', 'creation', 'direction', 'room', 'telegram_chat_id'])
    return sorted(rows, key=lambda r: (*silence.turn(*_goes_to(r)), r.get('creation'), r['name']))


def _asked_meanwhile(queue, tried, silence):
    """The queue with the messages of the outsiders who asked since the last look in front, as if each had an own run."""
    for contact in _asked():
        if contact != EVERYBODY:
            frappe.cache.srem(ASKED, contact)
            frappe.db.commit()      # else this run still sees the database as it was before they asked
            first = [row for row in _waiting(contact, silence) if row['name'] not in tried]
            names = {row['name'] for row in first}
            queue = first + [row for row in queue if row['name'] not in names]
    return queue


def _flush(contact, silence):
    queue, tried, done = _waiting(contact, silence), set(), 0
    while queue := _asked_meanwhile(queue, tried, silence):
        row = queue.pop(0)
        tried.add(row['name'])
        try:
            done += 1 if _deliver(row['name'], silence) else 0
        except telegram.too_long():
            frappe.db.rollback()
            raise
        except Exception as error:  # noqa: BLE001 - one message never stops the others; no message text is logged
            frappe.db.rollback()
            _log_fault('Outside chat: a message was not passed on', error, row, silence.taken == row['name'])
        frappe.db.commit()
    _tell_rooms(silence)
    return done


def _log_fault(title, error, row, taken=False):
    """A busy database (a deadlock, a wait for a row that ran out) is no fault: the next run tries again. Only when it
    keeps a message back for long is it logged like any other error. `taken`: Telegram had the message already, so the next
    run sends it a second time: that is always logged."""
    busy = tuple(kind for kind in (getattr(frappe, 'QueryDeadlockError', None), getattr(frappe, 'QueryTimeoutError', None)) if kind)
    if taken:
        title = 'Outside chat: Telegram took a message, but that was not saved; it goes out again'
    elif isinstance(error, busy) and now_datetime() < get_datetime(row['creation']) + timedelta(minutes=BUSY_MINUTES):
        return
    frappe.log_error(title=title, message=type(error).__name__)


def heal():
    """Every minute: try again what is still waiting (the chat server or Telegram was away)."""
    done = flush()
    if feature_on():
        _check_runs()
    return done


def _check_runs():
    """The admin is told when no run could begin for `BUSY_MINUTES` while a message waits that long, and when it is over."""
    if marked(RAN):
        if marked(STUCK):
            _runs_alert(resolved=True)
            mark(STUCK, '', 1)
    elif not marked(STUCK) and frappe.db.exists(rules.MESSAGE, {'delivery': rules.WAITING, 'creation': [
            '<', now_datetime() - timedelta(minutes=BUSY_MINUTES)]}):
        _runs_alert()
        mark(STUCK, 1, 86400)


def _runs_alert(resolved=False):
    alert('no-run', 'critical', 'Outside chat: messages are not passed on',
          'Messages are passed on again.' if resolved else
          f'Messages have waited for more than {BUSY_MINUTES} minutes and no run could begin: another one holds the lock. '
          'Restart the background workers.', '/desk/outside-chat-message', resolved=resolved)


def _goes_to(row):
    """The service and the room or person a waiting message goes to."""
    return (CHAT, row.get('room')) if row.get('direction') == rules.IN else (TELEGRAM, row.get('telegram_chat_id'))


def _deliver(name, silence):
    from erpnext_drive_integrations.chat_rooms.matrix import ChatError
    from erpnext_drive_integrations.outside_chat import files, rooms
    doc = frappe.get_doc(rules.MESSAGE, name, for_update=True)
    if doc.delivery != rules.WAITING:
        return False
    failure, permanent, asked, where = None, False, True, _goes_to(doc)
    try:
        if silence.skips(*where):
            failure, asked = 'chat_failed' if doc.direction == rules.IN else telegram.UNREACHABLE, where in silence.who
        elif doc.direction == rules.IN:
            doc.matrix_event_id = rooms.post_inbound(doc)
        else:
            if doc.callback_id:
                telegram.answer_callback(doc.callback_id)
            chat, markup = int(doc.telegram_chat_id), json.loads(doc.markup) if doc.markup else None
            if doc.kind == rules.KIND_DELETED or int(doc.version or 1) > 1:
                # A change to a message already sent: found by the first version's Telegram id.
                first = _first_version(doc)
                if first.get('delivery') != rules.DELIVERED or not first.get('telegram_message_id'):
                    waits = first.get('delivery') == rules.WAITING
                    raise telegram.TelegramError(telegram.UNREACHABLE if waits else telegram.FAILED, NOT_ASKED)
                if doc.kind == rules.KIND_DELETED:
                    telegram.delete_message(chat, int(first['telegram_message_id']))
                else:
                    telegram.edit_message(chat, int(first['telegram_message_id']), doc.text, markup)
                doc.telegram_message_id = first['telegram_message_id']
            else:
                doc.telegram_message_id = str(telegram.send_message(chat, files.filled(doc), markup, protect=bool(doc.get('file_link'))))
                silence.taken = doc.name
    except telegram.TelegramError as error:
        failure, permanent = error.code, error.code in telegram.PERMANENT
        if error.code == telegram.UNREACHABLE:
            asked = error.status != NOT_ASKED
            if asked:
                silence.note(*where, answered=error.status is not None)
    except rules.OutsideChatError as error:
        failure = error.code
    except ChatError as error:
        failure = 'chat_failed'
        silence.note(*where, answered=error.status is not None)
    except telegram.too_long():
        silence.note(*where, answered=False)
        raise
    if not failure:
        silence.note(*where, answered=True)
    elif not permanent and not _once('try-' + doc.name, TRY_SECONDS):
        if asked and not doc.failure:
            doc.failure = failure
            _save(doc)
        return False    # tried a moment ago already: the same minute's try, which is counted
    doc.tries = int(doc.tries or 0) + 1
    if not failure:
        doc.delivery, doc.delivered_at, doc.failure = rules.DELIVERED, now_datetime(), None
    else:
        # `failure` is written by a real try only, so without one the message goes on waiting whatever the count says.
        doc.failure = failure if asked else doc.failure
        if permanent or doc.failure and doc.tries >= settings()['delivery_tries']:
            doc.delivery = rules.FAILED
    _save(doc)
    if doc.delivery == rules.FAILED:
        _not_delivered(doc, silence)
    elif doc.delivery == rules.DELIVERED and doc.kind == rules.KIND_DELETED:
        _notice(silence, doc)
    return doc.delivery == rules.DELIVERED


def _word(doc):
    """What the members are told about how their own message (or the bot's) ended, and the key it is said once under."""
    if doc.delivery == rules.DELIVERED:
        return rules.DELETED_DONE, 'oc-d-' + doc.name
    words = (rules.DELETE_FAILED if doc.kind == rules.KIND_DELETED
             else rules.NOT_DELIVERED if int(doc.version or 1) == 1 else rules.EDIT_FAILED)
    return words.format(reason=rules.REASONS.get(doc.failure, 'Telegram refused it')), 'oc-f-' + doc.name


def _notice(silence, doc):
    """Say it now, or let `_tell_rooms` say it later: the chat server is silent in this run, or did not take it. The chat
    server keeps one message per key, so it stands there once."""
    from erpnext_drive_integrations.outside_chat import rooms
    said = None
    if not silence.skips(CHAT, doc.room):
        said = rooms.notice(doc.room, *_word(doc), doc.thread)
        silence.note(CHAT, doc.room, answered=said is not False)
    if not said:
        doc.room_copy = rules.COPY_WAITING
        _save(doc)


def _not_delivered(doc, silence):
    """A message that could not be passed on: the members see it in the thread (a message to an outsider), the
    admin in the inbox (a message from an outsider that reached no room)."""
    if doc.direction == rules.OUT:
        first = int(doc.version or 1) == 1
        if first and doc.kind in (rules.KIND_ALERT, rules.KIND_CONSENT_ASKED):
            # A message of the business system: mail stands in, and a consent that never arrived is closed.
            doc.fallback = _mail_fallback(doc)
            _save(doc)
            if doc.kind == rules.KIND_CONSENT_ASKED:
                _consent_undelivered(doc.name)
        if first and doc.kind == rules.KIND_FILE:
            from erpnext_drive_integrations.outside_chat import files
            files.undelivered(doc)
        closing = doc.kind in (rules.KIND_CONSENT_ASKED, rules.KIND_FILE) and not first   # the buttons stayed; nothing was lost
        if doc.thread and doc.room_copy != rules.COPY_WAITING and not closing:   # (a room copy says it by itself)
            _notice(silence, doc)
        return
    alert('not-shown-' + str(doc.room or 'none'), 'critical', 'Outside chat: an outsider\'s message reached no room',
          f'A message is saved in the log but could not be put into its outside room ({doc.failure}). Open the log '
          '(Outside Chat Message, "Not delivered") and answer the outsider. Check the chat server and the room.',
          '/desk/outside-chat-message?delivery=Not%20delivered')


# ---------- the second part: what both the jobs and the calls below use ----------

def person_name(user):
    """A person of the company as the members see them in the room. The outsider never does."""
    return (user and frappe.db.get_value('User', user, 'full_name')) or user or None


def _first_version(doc):
    """The message as it was first sent, for a row that changes or deletes it."""
    row, seen = {'name': doc.name, 'replaces': doc.replaces}, set()
    while row.get('replaces') and row['replaces'] not in seen:
        seen.add(row['replaces'])
        row = frappe.db.get_value(rules.MESSAGE, row['replaces'],
                                  ['name', 'replaces', 'delivery', 'telegram_message_id'], as_dict=True) or {}
    return row


def last_version(name):
    """The newest row of a message that was edited or deleted (itself when it never was)."""
    seen = {name}
    while True:
        after = frappe.db.get_value(rules.MESSAGE, {'replaces': name}, 'name')
        if not after or after in seen:
            return frappe.db.get_value(rules.MESSAGE, name, ['name', 'kind', 'version', 'outsider', 'room', 'thread',
                                                             'telegram_chat_id'], as_dict=True)
        seen.add(after)
        name = after


def member_of(user, room):
    """Whether this person is on the room's list now and may write to outsiders (not project staff, enabled)."""
    if not user or not frappe.get_all(rules.MEMBER, filters={'room': room, 'user': user, 'enabled': 1}, pluck='name'):
        return False
    who = person(user)
    return bool(who['enabled'] and not who['project_staff'])


def _mail_fallback(doc):
    """Mail in place of a message Telegram did not deliver; answers what happened to it. The mail carries the
    text that was to be sent (for a sensitive one that is only the link) and the bot's link. Nothing of it is
    logged."""
    if doc.fallback:
        return doc.fallback
    if not doc.mail_to:
        return rules.MAIL_NONE
    label = (_room(doc.room) or {}).get('label') or ''
    lines = rules.mail_body(doc.text, telegram.bot_link(), doc.kind == rules.KIND_CONSENT_ASKED)
    try:
        frappe.sendmail(recipients=[doc.mail_to], subject=rules.MAIL_SUBJECT.format(label=label),
                        message=''.join('<p>%s</p>' % escape_html(line).replace('\n', '<br>') for line in lines))
    except telegram.too_long():
        raise
    except Exception as error:  # noqa: BLE001 - the mail system's error may hold the address or the text
        frappe.log_error(title='Outside chat: a fallback mail was not sent', message=type(error).__name__)
        return rules.MAIL_FAILED
    return rules.MAIL_SENT


def _tell_rooms(silence):
    """Tell the departments' rooms about the messages the business system sent by itself, once each has arrived
    or failed, and what `_notice` could not say. Tried again every minute while the chat server is away; given up after a day,
    asked or not, and the admin told. The day begins when the word began to wait: how the message ended was the last thing saved."""
    rows = frappe.get_all(rules.MESSAGE, filters={'room_copy': rules.COPY_WAITING}, fields=['name', 'creation',
                                                                                             'delivery', 'room'])
    for row in sorted(rows, key=lambda r: (*silence.turn(CHAT, r.get('room')), r.get('creation'), r['name'])):
        if row.get('delivery') not in (rules.DELIVERED, rules.FAILED):
            continue
        try:
            _tell_room(row['name'], silence)
        except telegram.too_long():
            frappe.db.rollback()
            raise
        except Exception as error:  # noqa: BLE001 - one room never stops the others; no message text is logged
            frappe.db.rollback()
            _log_fault('Outside chat: a room was not told', error, row)
        frappe.db.commit()
        if _asked():
            return      # somebody's message comes first; the round for them goes on with the rest here


def _tell_room(name, silence):
    from erpnext_drive_integrations.chat_rooms.matrix import ChatError
    from erpnext_drive_integrations.outside_chat import rooms
    doc = frappe.get_doc(rules.MESSAGE, name, for_update=True)
    if doc.room_copy != rules.COPY_WAITING or doc.delivery not in (rules.DELIVERED, rules.FAILED):
        return
    if doc.kind in (rules.KIND_ALERT, rules.KIND_CONSENT_ASKED, rules.KIND_MOVED):
        by = person_name(doc.written_by if doc.kind == rules.KIND_MOVED else doc.triggered_by)
        text, key = rules.room_copy_text(doc.kind, doc.version, doc.text, by,
                                         rules.about(doc.reference_doctype, doc.reference_name),
                                         doc.delivery == rules.DELIVERED, doc.failure, doc.fallback), 'oc-c-' + doc.name
    elif doc.kind == rules.KIND_FILE:
        from erpnext_drive_integrations.outside_chat import files
        text, key = files.told(doc), 'oc-c-' + doc.name
    else:
        text, key = _word(doc)
    try:
        if silence.skips(CHAT, doc.room):
            raise rules.OutsideChatError('The chat server gives no answer.', 'chat_failed')
        rooms.tell(doc.room, text, key, doc.thread)
        doc.room_copy = rules.COPY_POSTED
        silence.note(CHAT, doc.room, answered=True)
    except (ChatError, rules.OutsideChatError) as error:
        if isinstance(error, ChatError):
            silence.note(CHAT, doc.room, answered=error.status is not None)
        if now_datetime() < get_datetime(doc.modified) + timedelta(hours=rules.COPY_GIVE_UP_HOURS):
            return
        doc.room_copy = rules.COPY_GIVEN_UP
        alert('not-told-' + str(doc.room or 'none'), 'warning',
              'Outside chat: a room was not told about a message the bot sent',
              'A message the business system sent to an outsider could not be shown in its outside room for a '
              'day. It is in the log (Outside Chat Message, "Not posted"). Check the chat server and the room.',
              '/desk/outside-chat-message?room_copy=Not%20posted')
    _save(doc)


# ---------- a message about a record, from any module of the business system ----------

def _department_room(room=None, department=None):
    """The enabled outside room of a department, named by its record name or by the department."""
    found = [r for r in rooms_list() if r['enabled'] and not r['front_desk']
             and ((room and r['name'] == room) or (not room and department and r.get('department') == department))]
    if len(found) != 1:
        refuse('Name the department\'s outside room: it must exist and be switched on.', 'room_unknown')
    return found[0]


def _record(reference_doctype, reference_name):
    if not reference_doctype or not reference_name or not frappe.db.exists(reference_doctype, reference_name):
        refuse('A message to an outsider is about one record of the business system.', 'record_needed')


def _outsider_of(party_type, party, number=None):
    """The one verified Telegram account of a supplier or customer, as (contact, None), or (None, why not):
    nobody verified a number of theirs, or several accounts did and the caller named no number."""
    row = party_type in rules.CONTACT_TYPES and party and frappe.db.get_value(party_type, party, ['name', 'disabled'],
                                                                              as_dict=True)
    if not row or row.get('disabled'):
        refuse('Choose an enabled supplier or customer.', 'party_unknown')
    found = [c for c in frappe.get_all(rules.CONTACT, filters={'state': rules.VERIFIED, 'match_state': rules.MATCHED},
                                       fields=['name', 'number', 'parties'])
             if (party_type, party) in rules.parties_from(c.get('parties'))]
    if number:
        wanted = rules.full_number(number, settings()['default_country_code'])
        found = [c for c in found if c.get('number') == wanted]
    if len(found) == 1:
        return frappe.get_doc(rules.CONTACT, found[0]['name']), None
    return None, rules.SEVERAL_ACCOUNTS if found else rules.NOT_STARTED


def _mail_to(party_type, party, email=None):
    """Where the fallback mail goes: the address the caller gave, else the one on the supplier or customer."""
    return rules.mail_address(email) or rules.mail_address(frappe.db.get_value(party_type, party, 'email_id'))


def _safe_text(label, text, link, values):
    """The text as it may be sent, and whether it was replaced: a text with a word of the admin's sensitive list
    is never sent; with a link to a secure page only that link is."""
    if link and not rules.web_link(link):
        refuse('A link starts with https:// and has no spaces.', 'link_invalid')
    word = rules.sensitive_word(text, rules.sensitive_words(values['sensitive_words']))
    if word and not link:
        refuse(rules.SENSITIVE_REFUSED.format(word=word), 'sensitive_text')
    body = rules.LINK_ONLY.format(link=link) if word else (str(text or '') + ('\n' + link if link else ''))
    try:
        return rules.outgoing(label, body, values['text_max_chars']), bool(word)
    except rules.OutsideChatError as error:
        refuse(str(error), error.code)


def _by(triggered_by):
    user = triggered_by or getattr(frappe.session, 'user', None)
    return user if user and user != 'Guest' else None


def notify_outsider(reference_doctype, reference_name, party_type, party, text, room=None, department=None,
                    triggered_by=None, link=None, email=None, number=None):
    """Send one short message about a record to a supplier or customer. Any module of the business system may
    call it; it only writes records and queues the job, so it is safe inside a request or a document event.

    * The department is named by `room` (an Outside Chat Room) or `department`; its name is what the outsider
      sees, and an answer with "reply" comes back to that room.
    * Through the bot when exactly one Telegram account verified a number of that party (`number` picks one of
      several). Otherwise the message is kept as not delivered on Telegram and goes by mail to `email` or the
      party's address, with the bot's link. When Telegram does not deliver it (blocked, unreachable, not set up),
      the same mail is sent then.
    * A text with a word of the admin's sensitive list is refused (`sensitive_text`); with `link` (a secure
      page) only the link is sent, by the bot and by mail alike. The text itself is then not kept.
    * The department's room is told what was sent, whose action sent it (`triggered_by`, else the signed-in
      person) and whether it arrived.

    Answers `{ok, message, channel}`: `telegram` (queued), `mail`, or `none` (no account and no mail address)."""
    if not feature_on():
        refuse('Outside chat is switched off on this site.', 'not_available')
    values = settings()
    target = _department_room(room, department)
    _record(reference_doctype, reference_name)
    contact, reason = _outsider_of(party_type, party, number)
    body, replaced = _safe_text(target['label'], text, link, values)
    mail_to, by = _mail_to(party_type, party, email), _by(triggered_by)
    if contact:
        thread = _thread(contact, target['name'])
        row = send_text(contact, body, room=target['name'], thread=thread.name, kind=rules.KIND_ALERT,
                        reference_doctype=reference_doctype, reference_name=reference_name, triggered_by=by,
                        mail_to=mail_to, room_copy=rules.COPY_WAITING)
        _queue(contact.name)
        return {'ok': True, 'message': row.name, 'channel': 'telegram', 'link_only': replaced}
    # Nobody to write to on Telegram: kept as not delivered there, and sent by mail now.
    row = frappe.get_doc({
        'doctype': rules.MESSAGE, 'direction': rules.OUT, 'kind': rules.KIND_ALERT, 'room': target['name'],
        'text': rules.clean_text(body), 'at': now_datetime(), 'reference_doctype': reference_doctype,
        'reference_name': reference_name, 'triggered_by': by, 'version': 1, 'mail_to': mail_to,
        'room_copy': rules.COPY_WAITING, 'delivery': rules.FAILED, 'failure': reason, 'tries': 0})
    row.fallback = _mail_fallback(row)
    row.flags.outside_chat_service = True
    row.insert(ignore_permissions=True)
    _queue(None)
    return {'ok': True, 'message': row.name, 'channel': 'mail' if row.fallback == rules.MAIL_SENT else 'none',
            'reason': reason, 'link_only': replaced}


def send_from_record(reference_doctype, reference_name, party_type, party, text, room, link=None, number=None):
    """A listed member of a department's outside room sends one message about a record they may read, from the
    Desk (`api.send_from_record`). Counted per person and hour."""
    if not feature_on():
        refuse('Outside chat is switched off on this site.', 'not_available')
    user = frappe.session.user
    if not member_of(user, room):
        refuse('Only a member of the department\'s outside room may write to an outsider.', 'not_a_member',
               frappe.PermissionError)
    _record(reference_doctype, reference_name)
    if not frappe.has_permission(reference_doctype, 'read', doc=reference_name):
        refuse('You may not read this record.', 'record_not_permitted', frappe.PermissionError)
    hour = int(time.time()) // 3600
    if _bump('outside-chat:member-sends:%s:%d' % (user, hour), 7200) > settings()['member_sends_per_hour']:
        refuse('Too many messages in an hour. Try again later.', 'rate_limited')
    return notify_outsider(reference_doctype, reference_name, party_type, party, text, room=room, triggered_by=user,
                           link=link, number=number)


# ---------- consent by button ----------

def ask_consent(reference_doctype, reference_name, party_type, party, question, options=None, room=None,
                department=None, triggered_by=None, number=None, email=None):
    """Ask a supplier or customer one question about a record, to be answered with a button (`options`: two to
    four fixed answers; Yes and No when none are given). Any module of the business system may call it.

    The exact wording sent, the answer, its time and the verified account are kept in Outside Chat Consent,
    against the record. It is a record of consent, not a signature, and the wording says so. One answer only;
    it can be given until the setting's time ends. Only a verified account can be asked (`outsider_not_verified`
    otherwise: send a message with `notify_outsider`, which mails the bot's link). A question with a word of the
    sensitive list is refused. Answers `{ok, consent}`; read the answer from the consent record."""
    if not feature_on():
        refuse('Outside chat is switched off on this site.', 'not_available')
    values = settings()
    target = _department_room(room, department)
    _record(reference_doctype, reference_name)
    word = rules.sensitive_word(question, rules.sensitive_words(values['sensitive_words']))
    if word:
        refuse(rules.SENSITIVE_REFUSED.format(word=word), 'sensitive_text')
    try:
        labels = rules.consent_options(options or rules.YES_NO)
        wording = rules.consent_wording(target['label'], question, values['text_max_chars'])
    except rules.OutsideChatError as error:
        refuse(str(error), error.code)
    contact, _ = _outsider_of(party_type, party, number)
    if not contact:
        refuse('A consent can be asked only of one Telegram account that verified a number of this supplier or '
               'customer.', 'outsider_not_verified')
    now, by = now_datetime(), _by(triggered_by)
    thread = _thread(contact, target['name'])
    consent = _insert({
        'doctype': rules.CONSENT, 'state': rules.ASKED, 'outsider': contact.name, 'room': target['name'],
        'thread': thread.name, 'reference_doctype': reference_doctype, 'reference_name': reference_name,
        'wording': wording, 'options': json.dumps(labels, separators=(',', ':')), 'asked_at': now, 'asked_by': by,
        'expires_at': now + timedelta(hours=values['consent_expiry_hours'])})
    row = send_text(contact, wording, room=target['name'], thread=thread.name, kind=rules.KIND_CONSENT_ASKED,
                    markup=rules.consent_keyboard(consent.name, labels), reference_doctype=reference_doctype,
                    reference_name=reference_name, triggered_by=by, mail_to=_mail_to(party_type, party, email),
                    room_copy=rules.COPY_WAITING)
    consent.request_message = row.name
    _save(consent)
    _queue(contact.name)
    return {'ok': True, 'consent': consent.name}


def _close_message(consent, contact, shown, callback_id=None, room_copy=None):
    """Change the bot's consent message so the buttons are gone and how it ended is shown. Only when the
    message reached the person."""
    request = consent.request_message and frappe.db.get_value(
        rules.MESSAGE, consent.request_message, ['name', 'delivery'], as_dict=True)
    if not request or request.get('delivery') != rules.DELIVERED:
        return None
    return send_text(contact, consent.wording + '\n\n' + shown, room=consent.room, thread=consent.thread,
                     kind=rules.KIND_CONSENT_ASKED, markup=rules.NO_BUTTONS, callback_id=callback_id,
                     reference_doctype=consent.reference_doctype, reference_name=consent.reference_name,
                     version=2, replaces=request['name'], room_copy=room_copy)


def _end_consent(consent, state):
    """A consent that was not answered ends: its time ran out, or it never arrived."""
    consent.state, consent.closed_at = state, now_datetime()
    _save(consent)
    if state == rules.EXPIRED:
        _close_message(consent, frappe.get_doc(rules.CONTACT, consent.outsider), rules.CONSENT_EXPIRED_SHOWN,
                       room_copy=rules.COPY_WAITING)


def _consent_undelivered(message):
    name = frappe.db.get_value(rules.CONSENT, {'request_message': message}, 'name')
    consent = name and frappe.get_doc(rules.CONSENT, name, for_update=True)
    if consent and consent.state == rules.ASKED:
        _end_consent(consent, rules.UNDELIVERED)


def _consent_press(contact, update, found):
    """A press on a consent button, inside the request. It records an answer only when `rules.press_problem`
    finds nothing against it; the consent is read with a lock, so two presses at once give one answer."""
    name, place = found
    consent = frappe.get_doc(rules.CONSENT, name, for_update=True) if frappe.db.exists(rules.CONSENT, name) else None
    labels, sent_as, now = [], None, now_datetime()
    if consent:
        labels = json.loads(consent.options or '[]')
        sent_as = frappe.db.get_value(rules.MESSAGE, consent.request_message, 'telegram_message_id')
    code = rules.press_problem(
        found=bool(consent), own=bool(consent) and consent.outsider == contact.name,
        same_message=bool(sent_as) and str(sent_as) == str(update['message_id']), place_ok=place < len(labels),
        verified=contact.state == rules.VERIFIED, state=consent and consent.state,
        late=bool(consent) and now > get_datetime(consent.expires_at))
    if code:
        _in(contact, update, rules.KEPT, kind=rules.KIND_CHOICE, text='[consent button refused: %s]' % code)
        if code == 'consent_expired' and consent.state == rules.ASKED:
            _end_consent(consent, rules.EXPIRED)
        markup = rules.share_keyboard() if code == 'consent_not_verified' else None
        send_text(contact, rules.PRESS_REFUSED[code], callback_id=update['callback_id'], markup=markup)
        return
    answer = labels[place]
    row = _in(contact, update, rules.WAITING, room=consent.room, thread=consent.thread,
              kind=rules.KIND_CONSENT_ANSWER, reference_doctype=consent.reference_doctype,
              reference_name=consent.reference_name, text=rules.CONSENT_ANSWERED.format(
                  answer=answer, about=rules.about(consent.reference_doctype, consent.reference_name)))
    consent.state, consent.answer, consent.answered_at, consent.closed_at = rules.ANSWERED, answer, now, now
    consent.answered_account, consent.answered_number = str(contact.telegram_user_id), contact.number
    consent.answer_message = row.name
    _save(consent)
    _close_message(consent, contact, rules.CONSENT_SHOWN.format(answer=answer), callback_id=update['callback_id'])
    thread = frappe.get_doc(rules.THREAD, consent.thread, for_update=True)
    thread.last_in_at = now
    _save(thread)


def expire_consents():
    """Every minute: a consent that was not answered within its time is marked expired; the bot's message loses
    its buttons and says so, and the department's room is told."""
    if not feature_on():
        return None
    now, done = now_datetime(), 0
    for row in frappe.get_all(rules.CONSENT, filters={'state': rules.ASKED}, fields=['name', 'expires_at']):
        if now <= get_datetime(row['expires_at']):
            continue
        consent = frappe.get_doc(rules.CONSENT, row['name'], for_update=True)   # as it is now, not as listed
        if consent.state == rules.ASKED:
            _end_consent(consent, rules.EXPIRED)
            done += 1
    if done:
        _queue(None)
    return done


# ---------- moving a thread; the front desk assigning a department ----------

def move_thread(thread, target, moved_by, take=0, event_id=None):
    """Move an outsider's thread to another department's outside room (`target`: the name the outsider sees, or
    the room's record name). Refused with an `OutsideChatError` whose sentence is for the room.

    The thread is closed in the old room (state "Moved", where to, who, when); the outsider is told, with the
    departments' names only; their next message goes to the new room. Only the outsider's last `take` messages
    go along, as copies in the new thread: none unless the mover asks for some. From the front desk this is how
    a person is given a department."""
    values, rooms = settings(), rooms_list()
    old = frappe.get_doc(rules.THREAD, thread, for_update=True)
    contact = frappe.get_doc(rules.CONTACT, old.outsider, for_update=True)
    source, to = _room(old.room, rooms), rules.find_room(target, rooms)
    kinds = {kind for kind, _ in rules.parties_from(contact.parties)}
    allowed = [room['name'] for room in rules.allowed_rooms(kinds, routes(), rooms)]
    code = rules.move_problem(member_of(moved_by, old.room), old.state, old.room, to, kinds, allowed, int(take or 0),
                              values['move_messages_max'])
    if code:
        names = allowed + [r['name'] for r in rooms if r['front_desk'] and r['enabled']] if code == 'move_not_allowed' \
            else [r['name'] for r in rooms if r['enabled']]
        shown = ', '.join(sorted(_room(name, rooms)['label'] for name in names if name != old.room)) or 'none'
        raise rules.OutsideChatError(rules.MOVE_REFUSED[code].format(rooms=shown, limit=values['move_messages_max']),
                                     code)
    now = now_datetime()
    new = _thread(contact, to['name'])
    along = []
    if take:
        said = frappe.get_all(rules.MESSAGE, filters={'thread': old.name, 'direction': rules.IN,
                                                      'kind': rules.KIND_MESSAGE}, fields=['name', 'creation', 'text'])
        along = sorted(said, key=lambda r: (r.get('creation'), r['name']))[-int(take):]
    for row in along:
        # A copy for the new room; the first row stays where it was said. It names the row it copies.
        _insert({'doctype': rules.MESSAGE, 'direction': rules.IN, 'kind': rules.KIND_MOVED, 'outsider': contact.name,
                 'room': to['name'], 'thread': new.name, 'at': now, 'version': 1, 'replaces': row['name'],
                 'written_by': moved_by, 'text': rules.MOVED_ALONG.format(old=source['label'], text=row['text']),
                 'delivery': rules.WAITING, 'tries': 0})
    told = send_text(contact, rules.MOVED_TOLD.format(old=source['label'], new=to['label']), room=to['name'],
                     thread=new.name, kind=rules.KIND_MOVED, written_by=moved_by, matrix_event_id=event_id,
                     room_copy=rules.COPY_WAITING)
    if old.waiting_since:
        new.waiting_since = new.waiting_since or old.waiting_since   # the person still waits, now for the new room
        new.last_in_at = new.last_in_at or old.last_in_at
        _save(new)
    old.state, old.moved_to, old.moved_at, old.moved_by, old.waiting_since = rules.MOVED, new.name, now, moved_by, None
    _save(old)
    contact.assigned_room, contact.assigned_at = to['name'], now
    _save(contact)
    _queue(contact.name)
    return {'ok': True, 'thread': new.name, 'room': to['name'], 'label': to['label'], 'along': len(along),
            'message': told.name}


# ---------- a member's edit or deletion inside the window ----------

def edit_for_outsider(last, text, user, event_id):
    """A member's edit of their own message, inside the window: a new row that names the one it replaces. The
    job changes the message on Telegram, where it shows as edited. Both versions stay in the log."""
    return _insert({
        'doctype': rules.MESSAGE, 'direction': rules.OUT, 'kind': rules.KIND_MESSAGE, 'outsider': last['outsider'],
        'room': last['room'], 'thread': last['thread'], 'text': rules.clean_text(text), 'at': now_datetime(),
        'written_by': user, 'telegram_chat_id': last['telegram_chat_id'], 'matrix_event_id': event_id,
        'version': int(last.get('version') or 1) + 1, 'replaces': last['name'], 'edited_at': now_datetime(),
        'delivery': rules.WAITING, 'tries': 0})


def delete_for_outsider(last, user, event_id):
    """A member's deletion of their own message, inside the window: a row of its own with who deleted and when.
    The job removes the message on Telegram; every version of it stays in the log."""
    return _insert({
        'doctype': rules.MESSAGE, 'direction': rules.OUT, 'kind': rules.KIND_DELETED, 'outsider': last['outsider'],
        'room': last['room'], 'thread': last['thread'], 'text': rules.DELETED_TEXT, 'at': now_datetime(),
        'written_by': user, 'telegram_chat_id': last['telegram_chat_id'], 'matrix_event_id': event_id,
        'version': int(last.get('version') or 1) + 1, 'replaces': last['name'], 'edited_at': now_datetime(),
        'delivery': rules.WAITING, 'tries': 0})


# ---------- the front desk's waiting alert; the monthly review (scheduled) ----------

def check_waiting():
    """Every minute: the admin is alerted once for each thread that has waited at the front desk for more than
    the setting's working minutes; the alert closes when a member answers or the thread is moved."""
    if not feature_on():
        return None
    done = {'raised': 0, 'closed': 0}
    desk = rules.front_desk(rooms_list())
    if not desk:
        return done
    values, now = settings(), now_datetime()
    days = rules.working_days(values['working_days'])
    link = '/desk/outside-chat-thread/'
    for name in frappe.get_all(rules.THREAD, filters={'room': desk['name'], 'waiting_alerted_at': ['is', 'set']},
                               pluck='name'):
        thread = frappe.get_doc(rules.THREAD, name, for_update=True)   # as it is now
        since, told = thread.waiting_since, thread.waiting_alerted_at
        if told and (not since or get_datetime(since) > get_datetime(told)):
            alert('desk-waiting-' + name, 'warning', 'Outside chat: a message waited at the front desk',
                  'A member has answered, or the thread was moved to a department.', link + name, resolved=True)
            thread.waiting_alerted_at = None
            _save(thread)
            done['closed'] += 1
    for name in frappe.get_all(rules.THREAD, filters={'room': desk['name'], 'waiting_since': ['is', 'set']},
                               pluck='name'):
        thread = frappe.get_doc(rules.THREAD, name, for_update=True)
        if thread.state != rules.OPEN or not thread.waiting_since or thread.waiting_alerted_at:
            continue
        waited = rules.working_minutes(get_datetime(thread.waiting_since), now, values['working_start_hour'],
                                       values['working_end_hour'], days)
        if waited < values['front_desk_wait_minutes']:
            continue
        alert('desk-waiting-' + name, 'warning', 'Outside chat: a message is waiting at the front desk',
              f'An outsider\'s message has waited at the front desk for more than '
              f'{values["front_desk_wait_minutes"]} working minutes. Answer in the thread in the front desk room, '
              'or move it to a department (type "!move <department>" in the thread). See the SOP "Communicating '
              'with outsiders through the company bot".', link + name)
        thread.waiting_alerted_at = now
        _save(thread)
        done['raised'] += 1
    return done


def review_reminder():
    """Daily: on the setting's day of the month (or the first run after it), one item in the admin inbox to
    review the member lists of the outside rooms. Once a month; the admin closes it in the inbox."""
    if not feature_on():
        return None
    now = now_datetime()
    month = now.strftime('%Y-%m')
    if now.day < settings()['review_day_of_month'] \
            or frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, REVIEW_FIELD) == month:
        return False
    rooms = [room for room in rooms_list() if room['enabled']]
    members = frappe.get_all(rules.MEMBER, filters={'enabled': 1}, pluck='name')
    alert('member-review-' + month, 'info', 'Outside chat: review the member lists of the outside rooms',
          f'The monthly review is due: {len(rooms)} outside room(s), {len(members)} listed member(s). Check that '
          'every member still belongs, that every room has at least two members and the front desk two or three, '
          'then mark this done. See the SOP "Communicating with outsiders through the company bot", "Review the '
          'lists monthly".', '/desk/outside-chat-member')
    frappe.db.set_single_value(rules.SETTINGS_DOCTYPE, REVIEW_FIELD, month)
    return True


def connect():
    """The operator's one-time step (`bench execute`), after the token and the secret are in the site config:
    give Telegram this site's address and the secret. Prints nothing private."""
    if not feature_on():
        refuse('Outside chat is switched off on this site.', 'not_available')
    from frappe.utils import get_url
    try:
        return telegram.set_webhook(get_url(WEBHOOK))
    except telegram.TelegramError as error:
        refuse(str(error), error.code)
