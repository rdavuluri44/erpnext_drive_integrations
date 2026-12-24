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
`receiver_number_invalid`, `receiver_no_phone`, `receiver_not_android`, `receiver_limit`; for the admin's phone calls
`receiver_add` and `receiver_remove` (MD-2) also `phone_only`, `reason_needed`, `not_found` and the approval's
(`no_check_in`, `away_today`, `key_suspended`).

**The receiver's points (RV-S1..6, 10 December 2026):** the receiver's two calls are accepted with the send-only token
(`custom_hr/send_token.py`), so a locked receiver phone still hands messages over and checks in; only a text that
begins with the word, a space and the code is read (`rules.leading_code`, at most 500 characters), and only that code
is looked up; `watch` wakes a receiver that missed a check-in (a high-priority data message, `rules.WAKE`), and the
check-in it answers with counts as one, so a phone that Android holds asleep is not reported silent while it answers;
`received_at` is read as `2026-12-05T06:10:00Z` (UTC, put on the site's time zone) or as the site's own time; an SMS
of ours that reached the other SIM of a dual-SIM receiver phone counts as on that receiver (the proof is still the
sender's number, as signed by the receiver's own device key, so nothing is gained by it). Every hand-over is signed by
the receiver phone's device key (MD, 10 December 2026, option A: `check_signed_receive`, `receiver_key_register`).
"""
import hashlib
import json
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
                   'last_used_at', 'alerted', 'test_seed', 'test_digest', 'device_key_jwk']
KEY_FIELDS = ('device_key_jwk', 'device_key_at', 'device_key_sha256', 'device_key_serials')
SERVICE_FIELDS = ('state', 'confirmed_at', 'last_heard', 'battery_pct', 'charging', 'last_used_at', 'alerted',
                  'test_seed', 'test_digest') + KEY_FIELDS
BEAT_WINDOW_SECONDS = 900   # a signed check-in's `sent_at` may differ from the server clock by this much at most
KEY_CHALLENGE_SECONDS = 600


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
    if not before or not doc.enabled or before.user != doc.user:
        # Option A: only the phone registers a key (receiver_key_register, as the service); a new record, even one
        # re-inserted after a delete, has none, and a key belongs to one person's receiver while it is on.
        for field in KEY_FIELDS:
            doc.set(field, None)
    doc.number = shown(doc.number) or doc.number
    platforms = {str(p or '').lower() for p in frappe.get_all('Mobile Device', filters={'user': doc.user, 'enabled': 1},
                                                            pluck='platform')}
    others = [r for r in receivers() if r['name'] != doc.name]
    limit = signup.settings()['number_check_receivers_max']
    problems = rules.receiver_problems(signup._enabled_user(doc.user), doc.number, platforms,
                                       len(others) if doc.enabled else -1, limit)
    if problems:
        refuse(problems[0][0], problems[0][1], frappe.ValidationError)
    if any(rules.same_number(r['number'], doc.number) for r in frappe.get_all(RECEIVER, fields=['name', 'number'])
           if r['name'] != doc.name):   # on or off; 9000033333 and +919000033333 are one number
        refuse('Another receiver has this number.', 'receiver_number_taken', frappe.ValidationError)
    if (not before or before.user != doc.user or not rules.same_number(before.number, doc.number)
            or not doc.test_digest or getattr(doc.flags, 'receiver_retest', False)):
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
    minutes, now = signup.settings()['number_check_receiver_beat_minutes'], now_datetime()
    items = []
    for row in rows:
        # NP-16 (10 December 2026): the number as its last four digits only; `silent` when it is on and has not
        # checked in within `silent_after_s` (or never), as `watch` tells the admin.
        items.append({'name': row['name'], 'user': row.get('user'), 'full_name': admin_tools.full_name(row.get('user')),
                      'number': rules.mask(row.get('number')), 'enabled': bool(row.get('enabled')),
                      'silent': bool(row.get('enabled')) and rules.receiver_problem(_heard_at(row), now, minutes)
                      is not None,
                      'state': row.get('state'), 'battery_pct': row.get('battery_pct'),
                      'charging': None if row.get('charging') is None else bool(row.get('charging')),
                      'last_heard': admin_tools.text(row.get('last_heard')),
                      'last_used_at': admin_tools.text(row.get('last_used_at'))})
    return {'items': items, 'count': len(items), 'limit': signup.settings()['number_check_receivers_max'],
            'silent_after_s': rules.silent_after(minutes) * 60}


def _admin_change(reason):
    """MD-2: the admin's receiver changes from the phone follow the admin's other changes there (`person_block`,
    `tablet_allow`): an approval under the key-phone rule, the admin on their key phone, with a reason."""
    from erpnext_drive_integrations.custom_hr import admin_tools, presence
    from erpnext_drive_integrations.custom_hr import presence_rules
    presence.guard(presence_rules.APPROVE)
    crash.require_feature()
    actor = crash.require_user()
    if not signup.holds_role(actor, signup.ADMIN_ROLE):
        refuse('Only the admin sets up receivers.', 'not_allowed', frappe.PermissionError)
    admin_tools.require_phone()
    why = str(reason or '').strip()
    if presence_rules.reason_problem(why):
        refuse('Give the reason in 5 to 1,000 characters.', 'reason_needed', frappe.ValidationError)
    return actor, why


def _record(actor, text, why):
    """The Activity Log (subject `number-check-receiver`), as the admin's other phone changes; never stops them."""
    try:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{ALERT}: {text}'[:140], 'content': f'{text}. {why}'[:2000],
                        'operation': '', 'status': 'Success', 'user': actor}).insert(ignore_permissions=True)
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{ALERT} not recorded')


def _answer(code, doc):
    return {'code': code, 'receiver': doc.name, 'number': rules.mask(doc.number), 'enabled': bool(doc.enabled),
            'state': rules.RECEIVER_STATE.get(doc.state, 'testing')}


def receiver_add(user, number, reason):
    """MD-2 (10 December 2026): the admin designates a receiver from the phone, as in the Desk: the person, the
    number of the SIM in their own Android phone. The record's own checks apply (`check_receiver`). A person who has a
    receiver already gets it back on with this number. Either way it waits for its test message again
    (`receiver_test`), since the SIM may have moved meanwhile."""
    actor, why = _admin_change(reason)
    user = str(user or '').strip()
    name = user and frappe.db.get_value(RECEIVER, {'user': user}, 'name')
    try:
        if name:
            doc = frappe.get_doc(RECEIVER, name, for_update=True)
            doc.number, doc.enabled = number, 1
            doc.flags.receiver_retest = True
            doc.save(ignore_permissions=True)
        else:
            doc = frappe.get_doc({'doctype': RECEIVER, 'user': user, 'number': number, 'enabled': 1})
            doc.insert(ignore_permissions=True)
    except (frappe.UniqueValidationError, frappe.DuplicateEntryError):
        # Another change saved this person or this number between the check and the write (the unique indexes).
        # The database's own text, with the number in it, is never shown.
        try:
            refuse('Another change to the receivers was saved just now. Open the list again.',
                   'receiver_changed_meanwhile', frappe.ValidationError)
        except Exception as refusal:  # noqa: BLE001 - the refusal itself, raised again
            raise refusal from None   # the database's own text is not chained either
    _record(actor, f'{doc.name} on for {user}', why)
    return _answer('done', doc)


def receiver_remove(receiver, reason):
    """MD-2: the admin takes a receiver out of use from the phone: it is switched off (the role goes with it, its
    checks keep their link), as the Desk's switch does. One that is off already: `nothing_to_do`."""
    actor, why = _admin_change(reason)
    if not receiver or not frappe.db.exists(RECEIVER, receiver):
        refuse('This receiver was not found.', 'not_found', frappe.DoesNotExistError)
    doc = frappe.get_doc(RECEIVER, receiver, for_update=True)
    if not doc.enabled:
        return _answer('nothing_to_do', doc)
    doc.enabled = 0
    doc.save(ignore_permissions=True)
    _record(actor, f'{doc.name} off', why)
    return _answer('done', doc)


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


def _key_challenge_key(user):
    return 'phone_app:receiver-key-challenge:' + hashlib.sha256(str(user).encode()).hexdigest()


def receiver_key_challenge():
    """Option A (MD, 10 December 2026): a one-time challenge for the receiver phone's device key, valid
    KEY_CHALLENGE_SECONDS, for the receiver's own person on their key phone (a full session: the send-only token does
    not reach it)."""
    from erpnext_drive_integrations.custom_hr import face_crypto
    row = _receiver()
    value = secrets.token_bytes(32)
    frappe.cache.set_value(_key_challenge_key(row['user']), face_crypto.b64(value), expires_in_sec=KEY_CHALLENGE_SECONDS)
    return {'challenge': face_crypto.b64(value), 'expires_in_s': KEY_CHALLENGE_SECONDS}


def _key_chain(chain):
    from erpnext_drive_integrations.custom_hr import face_crypto
    if isinstance(chain, str):
        try:
            chain = json.loads(chain)
        except ValueError:
            chain = None
    if not isinstance(chain, list) or not 1 <= len(chain) <= 10:
        refuse('Send the key’s certificate chain, leaf first.', 'receiver_key_not_attested', frappe.ValidationError)
    out = []
    for item in chain:
        try:
            raw = face_crypto.unb64(item) if isinstance(item, str) else None
        except ValueError:
            raw = None
        if not raw or len(raw) > 16384:
            refuse('A certificate of the chain is not valid.', 'receiver_key_not_attested', frappe.ValidationError)
        out.append(raw)
    return out


def _jwk(public_key_der):
    """The attested key as a JWK; only an EC P-256 key."""
    import base64
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    try:
        key = load_der_public_key(public_key_der)
    except (TypeError, ValueError):
        key = None
    if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != 'secp256r1':
        refuse('The receiver phone’s key must be an EC P-256 key. Update the app.', 'receiver_key_unsupported',
               frappe.ValidationError)
    numbers = key.public_numbers()
    part = lambda n: base64.urlsafe_b64encode(n.to_bytes(32, 'big')).rstrip(b'=').decode()
    return {'kty': 'EC', 'crv': 'P-256', 'x': part(numbers.x), 'y': part(numbers.y)}


def receiver_key_register(chain):
    """Option A: the receiver phone's device key, made in its hardware (no user authentication, so it signs while
    the phone is locked), with its attestation chain. Checked as a face phone's (`attestation.verify`, the same
    configuration, Google's revocation list no older than the setting); kept as a JWK with the time. Registering again
    replaces the key. In the Activity Log, without the number."""
    from erpnext_drive_integrations.custom_hr import attestation, face_crypto, face_phone
    row = _receiver()
    certificates = _key_chain(chain)
    key = _key_challenge_key(row['user'])
    value = frappe.cache.get_value(key)
    frappe.cache.delete_value(key)   # used once, whatever the outcome
    if not value:
        refuse('The check expired. Start the receiver key check again.', 'challenge_expired', frappe.ValidationError)
    config = face_phone._attestation_config()
    revoked = face_phone.current_revocations()
    if revoked is None:
        refuse('Phones cannot be checked now: the list of revoked phone keys is missing or too old. The admin is '
               'told; try again later.', 'attestation_list_stale')
    try:
        verdict = attestation.verify(certificates, challenge=face_crypto.unb64(value), revoked=revoked, **config)
    except ValueError:   # a mistake in the configuration, not a phone to refuse
        frappe.log_error(title='Number check: receiver key attestation configuration refused')
        refuse('Receiver phones cannot be checked: the app’s identity is configured wrongly on this site.',
               'attestation_not_configured')
    if not verdict.ok:
        frappe.local.response['attestation_code'] = verdict.code
        refuse('This phone did not pass the hardware check (a locked, unmodified phone running our app is needed).',
               'receiver_key_not_attested', frappe.ValidationError)
    jwk = _jwk(verdict.public_key_der)
    key_sha256 = hashlib.sha256(verdict.public_key_der).hexdigest()
    frappe.db.set_value(RECEIVER, row['name'], {
        'device_key_jwk': json.dumps(jwk, sort_keys=True), 'device_key_at': now_datetime(),
        'device_key_sha256': key_sha256, 'device_key_serials': json.dumps(face_phone.chain_serials(certificates))},
        update_modified=False)
    _record(row['user'], f'{row["name"]} device key registered', 'The receiver phone registered its device key')
    if frappe.db.get_global(_key_alert(row['name'])):   # the sweep's alert closes by itself
        frappe.db.set_global(_key_alert(row['name']), '')
        _alert(_key_alert(row['name']), 'warning', True, KEY_ALERT_TITLE, 'The receiver phone registered a new key.')
    return {'ok': True, 'receiver': row['name']}


def check_signed_receive(sender, text, received_at, request_id, signature):
    """Option A: every hand-over is signed by the receiver phone's own device key, under the send-only token and
    under a full session: a copied token alone marks nothing. Refused before anything is kept: receiver_key_needed (no
    key registered), receiver_signature_needed, receiver_signature_bad (not this key's, or over other bytes)."""
    from erpnext_drive_integrations.custom_hr import presence_rules, request_log
    row = _receiver()
    if not request_log.clean(request_id):   # the ID is signed with the message: without it a copy could be sent again
        refuse('Missing request identifier. Update the app.', 'request_id_needed', frappe.ValidationError)
    jwk = row.get('device_key_jwk')
    if not jwk:
        refuse('This receiver phone has not registered its key yet. Open the app while signed in.',
               'receiver_key_needed', frappe.PermissionError)
    if not signature:
        refuse('The message must be signed by this phone. Update the app.', 'receiver_signature_needed',
               frappe.PermissionError)
    _verify(jwk, rules.SIGNED_KIND, lambda: rules.signed_receive(sender, text, received_at, request_id), signature)


def _verify(jwk, kind, document, signature):
    from erpnext_drive_integrations.custom_hr import presence_rules
    try:   # the bytes too: a lone surrogate cannot be UTF-8 (UnicodeEncodeError is a ValueError)
        good = presence_rules.verify_signature(json.loads(jwk), kind, document(), signature)
    except (presence_rules.RuleError, TypeError, ValueError):
        good = False
    if not good:
        refuse('The message was not signed by this phone.', 'receiver_signature_bad', frappe.PermissionError)


KEY_ALERT_TITLE = 'A number check receiver phone’s key was revoked'


def _key_alert(name):
    return f'{ALERT}-key-{str(name).lower()}'[:80]


def key_sweep():
    """Daily (option A): a receiver key whose attestation chain Google lists as revoked is removed; the phone must
    register a new one before it hands anything over again. With no current list nothing is removed (the admin is
    alerted by face_phone.current_revocations)."""
    from erpnext_drive_integrations.custom_hr import face_phone
    revoked = face_phone.current_revocations()
    if not revoked:
        return 0
    done = 0
    for row in frappe.get_all(RECEIVER, fields=['name', 'device_key_serials']):
        if set(json.loads(row.get('device_key_serials') or '[]')) & set(revoked):
            frappe.db.set_value(RECEIVER, row['name'], {field: None for field in KEY_FIELDS}, update_modified=False)
            _record('Administrator', f'{row["name"]} device key removed', 'Google revoked the receiver phone’s key')
            frappe.db.set_global(_key_alert(row['name']), '1')
            _alert(_key_alert(row['name']), 'warning', False, KEY_ALERT_TITLE,
                   'Google revoked the key of a receiver phone. It hands nothing over until it registers a new key: '
                   'open the app on that phone while signed in; if it cannot, use another phone. See the SOP '
                   '"The number check\'s receiver phones".')
            done += 1
    return done


def _when(value):
    """`received_at` as the site's own time (RV-S5): `2026-12-05T06:10:00Z` (UTC) is put on the site's time zone; a
    time without a zone is read as written. None for nothing or anything unreadable."""
    from erpnext_drive_integrations.custom_hr import late_save
    from erpnext_drive_integrations.custom_hr.domain import RuleError
    if value in (None, ''):
        return None
    try:
        return late_save.parse(value, late_save._zone())
    except (RuleError, TypeError, ValueError):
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
        _alert(_one(row), 'warning', True, ONE_TITLE, f'The receiver phone {rules.mask(row["number"])} is checking in again.')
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
    message handed over late, after a gap in the phone's connection, counts from when it arrived). A message that
    does not begin with our word, a space and a code is dropped unread (the app should not have sent it), and only
    that code is looked up (RV-S2). The answer is `{ok: true}` for every message, matched or not."""
    row = _receiver()
    heard(row)
    code = rules.leading_code(text)
    if code and not _confirm(row, code):
        receive(sender, code, _when(received_at), receiver=row['name'])
    return dict(RECEIVED)


def beat(battery_pct=None, charging=None, request_id=None, sent_at=None, signature=None):
    """A receiver phone's check-in, with its battery level when the app sends it, signed by the phone's device key
    (option A: a copied token alone cannot keep a dead receiver alive) over `rules.signed_beat`, with its own
    `request_id` and `sent_at` (UTC, within BEAT_WINDOW_SECONDS of the server's clock). A repeat of a request ID
    counts once. Answers how often to check in (`every_s`), after how long a silence the admin is told
    (`silent_after_s`), the word a message must carry to be handed over (`word`), whether this receiver is in use
    yet (`state`: `testing` or `confirmed`) and how long it keeps a message that waits (`keep_s`, P310)."""
    from erpnext_drive_integrations.custom_hr import request_log
    row = _receiver()
    if not request_log.clean(request_id):
        refuse('Missing request identifier. Update the app.', 'request_id_needed', frappe.ValidationError)
    if not row.get('device_key_jwk'):
        refuse('This receiver phone has not registered its key yet. Open the app while signed in.',
               'receiver_key_needed', frappe.PermissionError)
    if not signature:
        refuse('The check-in must be signed by this phone. Update the app.', 'receiver_signature_needed',
               frappe.PermissionError)
    _verify(row['device_key_jwk'], rules.BEAT_KIND, lambda: rules.signed_beat(battery_pct, charging, request_id, sent_at),
            signature)
    at = _when(sent_at)
    if at is None or abs((now_datetime() - at).total_seconds()) > BEAT_WINDOW_SECONDS:
        refuse('The phone’s clock is wrong. Set the phone’s date and time to automatic.', 'receiver_clock_wrong',
               frappe.ValidationError)
    seen = 'phone_app:receiver-beat:' + hashlib.sha256(f'{row["name"]}|{request_id}'.encode()).hexdigest()
    if not frappe.cache.get_value(seen):
        frappe.cache.set_value(seen, 1, expires_in_sec=2 * BEAT_WINDOW_SECONDS)
        heard(row, battery_pct, charging)
    minutes = signup.settings()['number_check_receiver_beat_minutes']
    state = frappe.db.get_value(RECEIVER, row['name'], 'state')
    return {'ok': True, 'every_s': minutes * 60, 'silent_after_s': rules.silent_after(minutes) * 60,
            'word': rules.WORD, 'state': rules.RECEIVER_STATE.get(state, 'testing'),
            'keep_s': signup.settings()['number_check_late_hours'] * 3600}


def wake(users=None):
    """Background job, when a check starts: every receiver that is on gets one silent data message, so its app is
    awake when the SMS lands. It carries nothing about the check. `users` (from `watch`): only these receivers'
    people."""
    notices, _rules = _notices()
    sender = notices and notices._sender()
    users = sorted({row['user'] for row in receivers() if users is None or row['user'] in users})
    if not sender or not users:
        return 0
    return sender.deliver(users, rules.WAKE)


WAKES_UNHEARD = 3
WAKES_KEY = 'number_check_receiver_wakes:'


def _woken(row, now, minutes):
    if _heard_at(row):
        return (now - _heard_at(row)).total_seconds() >= minutes * 60 * 1.5
    count = int(frappe.db.get_global(WAKES_KEY + row['name']) or 0)
    if count >= WAKES_UNHEARD:
        return False
    frappe.db.set_global(WAKES_KEY + row['name'], str(count + 1))
    return True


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
    # RV-S3: a receiver late by half a check-in is woken; the check-in it answers with counts as one (`heard`). One
    # never heard from is woken at most WAKES_UNHEARD times; its first check-in ends that for good.
    quiet = sorted({row['user'] for row in rows if _woken(row, now, minutes)})
    if quiet:
        frappe.enqueue(WAKE_JOB, queue='short', enqueue_after_commit=False, users=quiet)
    for row in rows:
        problem = rules.receiver_problem(_heard_at(row), now, minutes)
        live = live or (not problem and row.get('state') == rules.CONFIRMED)
        if not problem:
            continue
        found[row['name']] = problem
        if not row.get('alerted'):
            frappe.db.set_value(RECEIVER, row['name'], 'alerted', problem, update_modified=False)
            _alert(_one(row), 'warning', False, ONE_TITLE, rules.RECEIVER_PROBLEMS[problem].format(
                number=rules.mask(row['number']), minutes=rules.silent_after(minutes),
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
    """Hourly: a check still `Waiting` `number_check_late_hours` (a day by default, P310) after its code ended becomes
    `Expired`. Until then it stays, so a message the receiver phone hands over late (it had no data) is still matched
    by when it arrived."""
    before = now_datetime() - timedelta(hours=signup.settings()['number_check_late_hours'])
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
