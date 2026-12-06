"""The mobile number check by reverse SMS on the site (P184; owner, 4 December 2026). The rules are in
`number_check_rules.py`; the phone app's calls are in `phone_app/api.py`.

The flow:
1. The signed-in person's app asks (`start`): the server makes a one-time code for the number on the person's record
   and answers the company's receiving number, the code and the SMS text. The app opens the phone's SMS app with
   both filled in; the person presses Send. The app never sends an SMS itself.
2. The receivers (owner, 5 December 2026): the admin designates a few receiving numbers in the admin panel (the
   record Number Check Receiver), each the SIM in a person's own Android key phone. There is one app for everyone:
   the receiver module shows where the admin designated it. A receiver is used only after its phone handed over a
   test message (`receiver_test` shows the admin the text to send). When a check starts, the server picks the best
   receiver (`rules.choose`: checking in, in good shape, taking turns), tells the person that number, and wakes the
   receivers with a silent data message, so the person sends one SMS only.
   The receiver's app hands over each SMS that carries our fixed word (`receive_from_phone`, the app's call
   `number_check_receive`): the sender and the text, nothing decided on the phone and no code kept there. The code
   is looked up by its keyed hash; a message from the number on record makes the check `Matched`, one from another
   number `Wrong number`, one after the code's time `Expired`. The answer to the phone is always the same. A code
   counts only when it arrives on the receiver the server named for that check.
   Each receiver checks in (`beat`, the app's call `number_check_receiver_beat`, with its battery level) every
   `number_check_receiver_beat_minutes`; after three missed check-ins the admin is told about that receiver, and
   alerted as critical when no confirmed receiver is left checking in (`watch`, every five minutes). The alerts
   close at the next check-in.
3. The app polls `status`.
4. After `number_check_tries_day` checks in a day without a match, no new code is given: the person's project
   manager is told (Inbox), calls the number in person and sees that phone ring, and records it
   (`verify_in_person`, a verify: on the key phone, P172).

**No site config:** the receiving numbers are the admin's, in the admin panel. Without a confirmed receiver a
check cannot start (`number_check_not_configured`).

**Refusal codes:** `not_available`, `not_signed_in`, `number_check_not_configured`, `no_number_on_record`,
`number_check_tries_exceeded`, `rate_limited`; for the in-person check also `not_found`, `own_request`,
`not_allowed`, `reason_needed`, `already_verified` and P172's (`phone_only`, `no_check_in`, `away_today`,
`key_suspended`); for the receiver's two calls `not_allowed` (not a designated receiver, or not its key phone); for the admin's
`receiver_test` `not_allowed`, `not_found`, `receiver_confirmed`; when a receiver is saved `receiver_user_invalid`,
`receiver_number_invalid`, `receiver_no_phone`, `receiver_not_android`, `receiver_limit`.
"""
import secrets
import time
from datetime import datetime, timedelta, timezone

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.phone_app import crash, signup
from erpnext_drive_integrations.phone_app import number_check_rules as rules

DOCTYPE = rules.DOCTYPE
DAY = 86400
JOB = 'erpnext_drive_integrations.phone_app.number_check.tell_managers'
RECEIVED = {'ok': True}   # the one answer the receiver phone ever gets for a message
RECEIVER_ROLE = rules.RECEIVER_ROLE
RECEIVER = rules.RECEIVER
ALERT_KEY = 'number_check_receiver_alert'   # set while the admin's alert "no receiver is checking in" is open
ALERT = 'number-check-receiver'
WAKE_JOB = 'erpnext_drive_integrations.phone_app.number_check.wake'
RECEIVER_FIELDS = ['name', 'user', 'number', 'enabled', 'state', 'last_heard', 'battery_pct', 'charging',
                   'last_used_at', 'alerted', 'test_seed', 'test_digest']
SERVICE_FIELDS = ('state', 'confirmed_at', 'last_heard', 'battery_pct', 'charging', 'last_used_at', 'alerted',
                  'test_seed', 'test_digest')


def refuse(message, code, exc=None):
    crash.refuse(message, code, exc)


def refuse_error(error, exc=None):
    refuse(str(error), error.code, exc)


def shown(number):
    """A number as the app shows it: `+` and digits."""
    text = str(number or '').strip()
    digits = rules.number(text)
    return ('+' if text.startswith('+') else '') + digits if digits else ''


def receivers(**more):
    return frappe.get_all(RECEIVER, filters=dict({'enabled': 1}, **more), fields=RECEIVER_FIELDS)


def _heard_at(row):
    return get_datetime(row['last_heard']) if row.get('last_heard') else None


def choose_receiver(user):
    """The receiver a new check of this person is sent to, or a refusal when no number is confirmed yet. Not the
    one their last check went to, when another is as good. A vendor on the public page gets a receiver the same
    way (owner, 6 December 2026: we do not show numbers to outsiders, they only verify; that they see the number
    they send the text to cannot be helped), so there is no separate set of receivers for outsiders."""
    rows = receivers(state=rules.CONFIRMED)
    if not rows:
        refuse('The number check is not set up on this site. Tell the admin.', 'number_check_not_configured')
    last = latest(user) if user else None   # a vendor's check has no person: nothing to avoid
    now = now_datetime()
    options = [dict(row, last_heard=_heard_at(row),
                    last_used_at=get_datetime(row['last_used_at']) if row.get('last_used_at') else None)
               for row in rows]
    return rules.choose(options, now, signup.settings()['number_check_receiver_beat_minutes'],
                        avoid=last and last.get('receiver'))


def person(user):
    """The person's employee record and the mobile number on record: the employee's, else the user's own."""
    employee = frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'name')
    number = employee and frappe.db.get_value('Employee', employee, 'cell_number')
    if not rules.number(number):
        number = frappe.db.get_value('User', user, 'mobile_no')
    return employee or None, rules.number(number)


def _epoch_text(epoch):
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _rows(user, **more):
    rows = frappe.get_all(DOCTYPE, filters=dict({'user': user}, **more),
                          fields=['name', 'state', 'number', 'requested_at', 'expires_at', 'expires_utc',
                                  'matched_at', 'receiver'])
    return sorted(rows, key=lambda row: (get_datetime(row['requested_at']), row['name']), reverse=True)


def latest(user):
    rows = _rows(user)
    return rows[0] if rows else None


def verified(user, number=None):
    """Whether the number on the person's record now is verified: their newest verified check is for that number.
    A changed number on record needs a new check."""
    if number is None:
        _, number = person(user)
    for row in _rows(user):
        if row['state'] in rules.VERIFIED:
            return bool(number) and rules.same_number(row['number'], number)
    return False


def _day_key(user):
    return rules.count_key(signup.secret(), 'start', user, str(int(time.time()) // DAY))


def tries_used(user):
    return crash.read_count(_day_key(user))


def needs_in_person(user, number=None):
    """The fallback applies: today's tries are used up, the number on record is not verified, and no code of the
    person is still waiting within its time."""
    if tries_used(user) < signup.settings()['number_check_tries_day'] or verified(user, number):
        return False
    now = now_datetime()
    return not any(row.get('expires_at') and now <= get_datetime(row['expires_at'])
                   for row in _rows(user, state=rules.WAITING))


def _save(doc):
    doc.flags.number_check_service = True
    doc.save(ignore_permissions=True)


def _insert(doc):
    doc.flags.number_check_service = True
    return doc.insert(ignore_permissions=True)


def _lock(name):
    return frappe.get_doc(DOCTYPE, name, for_update=True)


# ---------- the person's own calls ----------

def start(request_id=None):
    """A new check for the signed-in person: the answer names the check (`check`), the receiving number (`to`) and
    when the code ends (`expires_at`, `expires_in_s`). The code is not in this answer, so no log of answers ever
    holds it: `with_code` adds it for the person while the check waits."""
    crash.require_feature()
    user = crash.require_user()
    to = choose_receiver(user)
    employee, number = person(user)
    if not number:
        refuse('There is no mobile number on your record. Ask HR to add it, then verify it here.',
               'no_number_on_record')
    values = signup.settings()
    if signup.bump(_day_key(user), DAY) > values['number_check_tries_day']:
        # Queued now, whatever this refused call does: the project manager is told once that they are needed.
        frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, user=user)
        refuse('You have used today\'s tries. Your manager will call you to verify your number.',
               'number_check_tries_exceeded')
    now = now_datetime()
    # One waiting check per person: an earlier one ends when a new code is made.
    for row in _rows(user, state=rules.WAITING):
        earlier = _lock(row['name'])
        if earlier.state == rules.WAITING:
            earlier.state = rules.EXPIRED
            _save(earlier)
    seed = secrets.token_urlsafe(18)
    minutes = values['number_check_code_minutes']
    doc = _insert(frappe.get_doc({
        'doctype': DOCTYPE, 'user': user, 'employee': employee, 'number': number, 'state': rules.WAITING,
        'receiver': to['name'], 'sent_to': shown(to['number']),
        'requested_at': now, 'expires_at': now + timedelta(minutes=minutes),
        'expires_utc': _epoch_text(time.time() + minutes * 60), 'request_id': request_id,
        'code_seed': seed, 'code_digest': rules.code_digest(signup.secret(), rules.code(signup.secret(), seed))}))
    frappe.db.set_value(RECEIVER, to['name'], 'last_used_at', now, update_modified=False)
    # The receivers are woken now, so the chosen one is awake when the SMS lands (queued whatever this call does).
    frappe.enqueue(WAKE_JOB, queue='short', enqueue_after_commit=False)
    return {'check': doc.name, 'state': rules.APP_STATE[rules.WAITING], 'to': shown(to['number']),
            'expires_at': doc.expires_utc, 'expires_in_s': minutes * 60}


def with_code(answer):
    """The start's answer with the code and the SMS text, for the person whose check it is and only while it waits
    (a repeat of the call after the code's time gets the answer without them)."""
    out = dict(answer or {})
    row = out.get('check') and frappe.db.get_value(DOCTYPE, {'name': out['check'], 'user': frappe.session.user},
                                                   ['state', 'expires_at', 'code_seed'], as_dict=True)
    if row and row.get('state') == rules.WAITING and now_datetime() <= get_datetime(row.get('expires_at')):
        code = rules.code(signup.secret(), row.get('code_seed'))
        out.update(code=code, text=rules.message(code))
    return out


def status():
    """The person's newest check as the app shows it. `in_person` says "Your manager will call you"."""
    crash.require_feature()
    user = crash.require_user()
    signup.limited('number-status', user, 3600, signup.settings()['status_per_install_hour'])
    _, number = person(user)
    row = latest(user)
    done = verified(user, number)
    limit = signup.settings()['number_check_tries_day']
    out = {'state': rules.NONE, 'number_verified': done, 'how': None, 'expires_at': None,
           'tries_left': rules.tries_left(tries_used(user), limit),
           'in_person': needs_in_person(user, number)}
    if row:
        ends = row.get('expires_at')
        out['state'] = rules.shown_state(row['state'], get_datetime(ends) if ends else None, now_datetime())
        out['how'] = {rules.MATCHED: rules.SMS, rules.IN_PERSON: rules.PERSON}.get(row['state'])
        if out['state'] == rules.APP_STATE[rules.WAITING]:
            out['expires_at'] = row.get('expires_utc')
    return out


# ---------- the receivers ----------

def ensure_role():
    """The role the server gives a designated receiver exists (after every migrate). It gives nothing in the Desk."""
    if not frappe.db.exists('Role', RECEIVER_ROLE):
        frappe.get_doc({'doctype': 'Role', 'role_name': RECEIVER_ROLE, 'desk_access': 0}).insert(
            ignore_permissions=True)


def sync_role(user):
    """The role follows the admin's list: held while the person has a receiver that is on, taken away otherwise.
    Nobody gives it by hand."""
    if not user or not frappe.db.exists('User', user):
        return
    wanted = bool(frappe.db.exists(RECEIVER, {'user': user, 'enabled': 1}))
    held = RECEIVER_ROLE in set(frappe.get_roles(user))
    if wanted and not held:
        ensure_role()
        frappe.get_doc('User', user).add_roles(RECEIVER_ROLE)
    elif held and not wanted:
        frappe.get_doc('User', user).remove_roles(RECEIVER_ROLE)


def _new_test(doc):
    seed = secrets.token_urlsafe(18)
    doc.state, doc.confirmed_at, doc.test_seed = rules.TESTING, None, seed
    doc.test_digest = rules.code_digest(signup.secret(), rules.code(signup.secret(), seed))


def check_receiver(doc):
    """When the admin saves a receiver (the record's `validate`): an enabled person with an Android phone
    registered for alerts, a real number, within the limit. What the service writes cannot be changed by hand. A
    new receiver, or one whose person or number changed, waits for its test message again."""
    if doc.flags.get('number_check_service') or frappe.flags.in_install or frappe.flags.in_migrate:
        return
    before = None if doc.is_new() else doc.get_doc_before_save()
    if before:
        for field in SERVICE_FIELDS:
            doc.set(field, before.get(field))
    doc.number = shown(doc.number) or doc.number
    platforms = {str(p or '').lower() for p in frappe.get_all('Mobile Device', filters={'user': doc.user, 'enabled': 1},
                                                            pluck='platform')}
    others = [r for r in receivers() if r['name'] != doc.name]
    limit = signup.settings()['number_check_receivers_max']
    problems = rules.receiver_problems(signup._enabled_user(doc.user), doc.number, platforms,
                                       len(others) if doc.enabled else -1, limit)
    if problems:
        refuse(problems[0][0], problems[0][1], frappe.ValidationError)
    if not before or before.user != doc.user or not rules.same_number(before.number, doc.number) or not doc.test_digest:
        _new_test(doc)


def receiver_test(receiver):
    """For the admin: the SMS to send, from any phone, to a receiver that is not confirmed yet. When that
    receiver's phone hands it over, the receiver is confirmed. Asking again gives the same text."""
    crash.require_feature()
    actor = crash.require_user()
    if not signup.holds_role(actor, signup.ADMIN_ROLE):
        refuse('Only the admin sets up receivers.', 'not_allowed', frappe.PermissionError)
    row = frappe.db.get_value(RECEIVER, receiver, ['number', 'state', 'test_seed', 'enabled'], as_dict=True)
    if not row or not row.get('enabled'):
        refuse('This receiver was not found, or is switched off.', 'not_found', frappe.DoesNotExistError)
    if row.get('state') == rules.CONFIRMED:
        refuse('This receiver is confirmed already.', 'receiver_confirmed')
    return {'to': shown(row.get('number')), 'text': rules.message(rules.code(signup.secret(), row.get('test_seed')))}


def receiver_listing():
    """For the admin's phone (6 December 2026), read only: every Number Check Receiver record (on or off) with its
    state and last signs of life, and the limit of receivers that may be on at once. Admin only, key phone only.
    Refusals: not_available, not_signed_in, not_allowed, phone_only."""
    from erpnext_drive_integrations.custom_hr import admin_tools
    crash.require_feature()
    actor = crash.require_user()
    if not signup.holds_role(actor, signup.ADMIN_ROLE):
        refuse('Only the admin sees the receivers.', 'not_allowed', frappe.PermissionError)
    admin_tools.require_phone()
    rows = frappe.get_all(RECEIVER, fields=RECEIVER_FIELDS, order_by='creation asc', limit=admin_tools.LIST_CAP)
    items = []
    for row in rows:
        items.append({'name': row['name'], 'user': row.get('user'), 'full_name': admin_tools.full_name(row.get('user')),
                      'number': shown(row.get('number')), 'enabled': bool(row.get('enabled')),
                      'state': row.get('state'), 'battery_pct': row.get('battery_pct'),
                      'charging': None if row.get('charging') is None else bool(row.get('charging')),
                      'last_heard': admin_tools.text(row.get('last_heard')),
                      'last_used_at': admin_tools.text(row.get('last_used_at'))})
    return {'items': items, 'count': len(items), 'limit': signup.settings()['number_check_receivers_max']}


def _receiver():
    """The signed-in person's own receiver: the admin designated them (a receiver that is on), they hold the role
    the server gave with it, and the call comes from our app on their key phone (P172's device, from the checked
    token). Anything else is refused the same way."""
    from erpnext_drive_integrations.custom_hr import presence
    from erpnext_drive_integrations.custom_hr import presence_rules
    crash.require_feature()
    user = crash.require_user()
    if not signup.holds_role(user, RECEIVER_ROLE) or presence.request_device() != presence_rules.PHONE:
        refuse('Not allowed.', 'not_allowed', frappe.PermissionError)
    rows = receivers(user=user)
    if not rows:
        refuse('Not allowed.', 'not_allowed', frappe.PermissionError)
    return rows[0]


def _when(value):
    try:
        return get_datetime(value) if value not in (None, '') else None
    except (TypeError, ValueError):
        return None


def _alert(key, severity, resolved, title, detail):
    alerts = crash._alerts()
    if not alerts:
        return
    try:
        alerts.upsert(crash.SOURCE, alerts.validate({
            'key': key, 'severity': severity, 'state': 'resolved' if resolved else 'open', 'title': title,
            'detail': detail, 'link': '/desk/number-check-receiver'}))
    except Exception:  # noqa: BLE001 - the inbox is the admin's; it never fails the receiver's call or the watch
        frappe.log_error(title='Number check: receiver alert not raised')


def _one(row):
    return f'{ALERT}-{str(row["name"]).lower()}'[:80]


ONE_TITLE = 'A number check receiver phone is not checking in'
ALL_TITLE = 'No number check receiver phone is checking in'


def heard(row, battery_pct=None, charging=None):
    """This receiver was heard now (a check-in or a message). Its open alert closes, and so does "no receiver is
    checking in" when this one is confirmed."""
    values = {'last_heard': now_datetime()}
    level, plugged = rules.battery(battery_pct), rules.flag(charging)
    if level is not None:
        values['battery_pct'] = level
    if plugged is not None:
        values['charging'] = 1 if plugged else 0
    if row.get('alerted'):
        values['alerted'] = ''
        _alert(_one(row), 'warning', True, ONE_TITLE, f'The receiver phone {shown(row["number"])} is checking in again.')
    frappe.db.set_value(RECEIVER, row['name'], values, update_modified=False)
    if row.get('state') == rules.CONFIRMED and frappe.db.get_global(ALERT_KEY):
        frappe.db.set_global(ALERT_KEY, '')
        _alert(ALERT, 'critical', True, ALL_TITLE, 'A receiver phone is checking in again.')


def _confirm(row, text):
    """A receiver that waits for its test message is confirmed when its own phone hands that message over."""
    if row.get('state') != rules.TESTING or not row.get('test_digest'):
        return False
    for code in rules.codes_in(text):
        if rules.code_digest(signup.secret(), code) == row['test_digest']:
            frappe.db.set_value(RECEIVER, row['name'], {'state': rules.CONFIRMED, 'confirmed_at': now_datetime()},
                                update_modified=False)
            return True
    return False


def receive_from_phone(sender, text, received_at=None):
    """One SMS a receiver's phone got: the sender and the text as they arrived, and when (`received_at`, so a
    message handed over late, after a gap in the phone's connection, counts from when it arrived). A message
    without our fixed word is dropped unread (the app should not have sent it). The answer is `{ok: true}` for
    every message, matched or not."""
    row = _receiver()
    heard(row)
    if rules.has_word(text) and not _confirm(row, text):
        receive(sender, text, _when(received_at), receiver=row['name'])
    return dict(RECEIVED)


def beat(battery_pct=None, charging=None):
    """A receiver phone's check-in, with its battery level when the app sends it. Answers how often to check in
    (`every_s`), after how long a silence the admin is told (`silent_after_s`), the word a message must carry to
    be handed over (`word`), and whether this receiver is in use yet (`state`: `testing` or `confirmed`)."""
    row = _receiver()
    heard(row, battery_pct, charging)
    minutes = signup.settings()['number_check_receiver_beat_minutes']
    state = frappe.db.get_value(RECEIVER, row['name'], 'state')
    return {'ok': True, 'every_s': minutes * 60, 'silent_after_s': rules.silent_after(minutes) * 60,
            'word': rules.WORD, 'state': rules.RECEIVER_STATE.get(state, 'testing')}


def wake():
    """Background job, when a check starts: every receiver that is on gets one silent data message, so its app is
    awake when the SMS lands. It carries nothing about the check."""
    notices, _rules = _notices()
    sender = notices and notices._sender()
    users = sorted({row['user'] for row in receivers()})
    if not sender or not users:
        return 0
    return sender.deliver(users, rules.WAKE)


def watch():
    """Every five minutes: a receiver that missed three check-ins (or never checked in) is told to the admin once,
    with what its battery last said; when no confirmed receiver is checking in the admin is alerted as critical,
    once. `heard` closes both. Nothing is watched where no receiver is on."""
    if not crash.feature_on():
        return None
    rows = receivers()
    if not rows:
        return None
    minutes = signup.settings()['number_check_receiver_beat_minutes']
    now, found, live = now_datetime(), {}, False
    for row in rows:
        problem = rules.receiver_problem(_heard_at(row), now, minutes)
        live = live or (not problem and row.get('state') == rules.CONFIRMED)
        if not problem:
            continue
        found[row['name']] = problem
        if not row.get('alerted'):
            frappe.db.set_value(RECEIVER, row['name'], 'alerted', problem, update_modified=False)
            _alert(_one(row), 'warning', False, ONE_TITLE, rules.RECEIVER_PROBLEMS[problem].format(
                number=shown(row['number']), minutes=rules.silent_after(minutes),
                battery=rules.battery_text(rules.battery(row.get('battery_pct')), row.get('charging'))))
    if not live:
        found[ALERT] = rules.NONE_ALIVE
        if not frappe.db.get_global(ALERT_KEY):
            frappe.db.set_global(ALERT_KEY, rules.NONE_ALIVE)
            _alert(ALERT, 'critical', False, ALL_TITLE, rules.RECEIVER_PROBLEMS[rules.NONE_ALIVE])
    return found or None


def receive(sender, text, received_at=None, receiver=None):
    """Match one message. Nothing is raised and nothing is answered about it; what happened is on the check. A
    code counts only on the receiver the server named for its check."""
    values = signup.settings()
    digits = rules.number(sender) or str(sender or '')[:40]
    if not signup.count('inbound', digits, 3600, values['number_check_inbound_per_sender_hour']):
        return None   # too many from this sender this hour: dropped unread
    for code in rules.codes_in(text):
        name = frappe.db.get_value(DOCTYPE, {'code_digest': rules.code_digest(signup.secret(), code),
                                             'state': rules.WAITING}, 'name')
        if not name:
            continue
        doc = _lock(name)
        if doc.receiver and doc.receiver != receiver:
            continue   # it did not arrive on the number this person was told
        now = now_datetime()
        at = rules.received_time(received_at, get_datetime(doc.requested_at), now)
        outcome = rules.inbound_outcome(doc.state, get_datetime(doc.expires_at), at, sender, doc.number)
        if not outcome:
            continue
        doc.state, doc.received_at = outcome, at
        if outcome == rules.MATCHED:
            doc.matched_at, doc.sender_seen = now, rules.number(sender)
        elif outcome == rules.WRONG_NUMBER:
            doc.sender_seen = rules.mask(sender)
        _save(doc)
        if outcome == rules.MATCHED and doc.user:   # a vendor's check has no person and no Inbox item
            settle(doc.user)
        return outcome
    return None


def sweep():
    """Hourly: a check still `Waiting` a day after its code ended becomes `Expired`. Until then it stays, so a
    message the receiver phone hands over late (it had no data) is still matched by when it arrived."""
    before = now_datetime() - timedelta(hours=rules.LATE_HOURS)
    done = 0
    for row in frappe.get_all(DOCTYPE, filters={'state': rules.WAITING}, fields=['name', 'expires_at']):
        if not row.get('expires_at') or get_datetime(row['expires_at']) >= before:
            continue
        doc = _lock(row['name'])
        if doc.state == rules.WAITING:
            doc.state = rules.EXPIRED
            _save(doc)
            done += 1
    return done


# ---------- the project manager's in-person check ----------

def _notices():
    return signup._notices()


def tell_managers(user):
    """Background job: the person's project manager gets one Inbox item (a decision waits: `decide`, reason
    `verify`) on the person's newest check, when today's tries are used up and the number is not verified."""
    notices, notice_rules = _notices()
    row = latest(user)
    if not notices or not row or verified(user):
        return []
    employee, _ = person(user)
    people, _role = signup.checkers(user, employee)
    theirs = signup.user_marks(user)
    people = [u for u in people if not (signup.user_marks(u) & theirs)]
    return notices.notify(people, notice_rules.DECIDE, DOCTYPE, row['name'], reason='verify', state=row['state'])


def settle(user):
    """The number is verified: the Inbox items about this person's checks close."""
    notices, _ = _notices()
    if notices:
        for row in _rows(user):
            notices.resolve(DOCTYPE, row['name'], None)


def pending():
    """The in-person checks waiting for the signed-in person: people whose tries are used up today, whose project
    manager (or admin) this is. Each with the number on record, which is the number to call."""
    crash.require_feature()
    actor = crash.require_user()
    is_admin = signup.holds_role(actor, signup.ADMIN_ROLE)
    mine, items, seen = signup.user_marks(actor), [], set()
    since = now_datetime() - timedelta(days=2)
    for row in frappe.get_all(DOCTYPE, filters={'state': ['in', [rules.EXPIRED, rules.WRONG_NUMBER, rules.WAITING]],
                                                'requested_at': ['>=', since]},
                              fields=['name', 'user', 'requested_at']):
        user = row.get('user')
        if not user or user in seen:   # a vendor's check has no person to call
            continue
        seen.add(user)
        employee, number = person(user)
        if not number or not needs_in_person(user, number) or (signup.user_marks(user) & mine):
            continue
        if not is_admin and actor not in signup.checkers(user, employee)[0]:
            continue
        items.append({'user': user, 'employee': employee, 'number': number,
                      'person_name': (employee and frappe.db.get_value('Employee', employee, 'employee_name'))
                      or frappe.db.get_value('User', user, 'full_name') or user,
                      'check': latest(user)['name']})
    return {'items': sorted(items, key=lambda item: item['person_name'])}


def verify_in_person(user, reason):
    """The project manager (or the admin) called the number on the person's record, in person or on a video call,
    and saw that phone ring: recorded as "Verified in person" with the reason. A verify: on the key phone (P172)."""
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('verify')
    crash.require_feature()
    actor = crash.require_user()
    if not user or not frappe.db.exists('User', {'name': user, 'enabled': 1}):
        refuse('This person was not found.', 'not_found', frappe.DoesNotExistError)
    employee, number = person(user)
    people, role = signup.checkers(user, employee)
    is_admin = signup.holds_role(actor, signup.ADMIN_ROLE)
    problem = rules.may_verify_in_person(actor, is_admin, people,
                                         actor == user or bool(signup.user_marks(actor) & signup.user_marks(user)))
    if problem:
        refuse(problem[0], problem[1], frappe.PermissionError)
    if not number:
        refuse('There is no mobile number on this person\'s record. HR adds it first.', 'no_number_on_record')
    if verified(user, number):
        refuse('This number is already verified.', 'already_verified')
    try:
        why = rules.reason(reason)
    except rules.NumberCheckError as error:
        refuse_error(error)
    now = now_datetime()
    for row in _rows(user, state=rules.WAITING):
        earlier = _lock(row['name'])
        if earlier.state == rules.WAITING:
            earlier.state = rules.EXPIRED
            _save(earlier)
    doc = _insert(frappe.get_doc({
        'doctype': DOCTYPE, 'user': user, 'employee': employee, 'number': number, 'state': rules.IN_PERSON,
        'requested_at': now, 'matched_at': now, 'verified_in_person_by': actor,
        'in_person_role': 'admin' if actor not in people else role, 'in_person_reason': why}))
    settle(user)
    return {'code': 'done', 'check': doc.name, 'user': user, 'state': rules.APP_STATE[rules.IN_PERSON],
            'how': rules.PERSON}
