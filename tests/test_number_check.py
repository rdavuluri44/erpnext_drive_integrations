"""The mobile number check by reverse SMS (P184): the rules, and the real `phone_app.number_check` and
`phone_app.api` on the small Frappe of `test_phone_signup` (an in-memory table store; the notification service and
the request log are stood in for).

These checks fail if the code is kept anywhere (the record, the kept answer of the request log); if a code sent
from another number than the one on record verifies; if a late, repeated or unknown code changes anything or the
receiver phone is told which; if anyone but a designated receiver on their key phone can hand a message over; if
a receiver is used before its test message, or a code counts on another receiver than the one the person was told;
if the best receiver is not the one chosen; if an iPhone or a sixth number can be designated; if a silent receiver
is not reported to the admin, or reported twice; if a person gets more codes than the
day's tries; if anyone but the person's project manager or the admin records the in-person check, or the person
does it themself; if a number changed on record still counts as verified; or if a setting leaves its range.
"""
import json
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_phone_signup as base  # noqa: E402  (the small Frappe; imported as a module, so its tests run once, there)

from erpnext_drive_integrations.custom_hr import request_log  # noqa: E402
from erpnext_drive_integrations.phone_app import api, number_check, signup, signup_rules  # noqa: E402
from erpnext_drive_integrations.phone_app import number_check_rules as rules  # noqa: E402

fake = base.fake
RECEIVER = 'sms-receiver@example.com'
TO = '+91 90000 12345'
RAVI, PM, ADMIN = 'ravi@example.com', 'pm@example.com', 'admin@example.com'
RAVI_NUMBER = '+919876543210'

# The small Frappe names every record PSU-...; a number check is saved by its own service only.
_save, _insert = base.Doc.save, base.Doc.insert


def _checked(original):
    def run(self, ignore_permissions=False):
        if self.doctype == rules.DOCTYPE:
            assert getattr(self.flags, 'number_check_service', False), 'changed around the service'
            self.flags.signup_service = True
        return original(self, ignore_permissions)
    return run


base.Doc.save, base.Doc.insert = _checked(_save), _checked(_insert)
JOBS, NOTICES, RESOLVED, KEPT, ALERTS, WOKEN = [], [], [], [], [], []
GLOBALS, DEVICE = {}, ['phone']
fake.db.set_global = lambda key, value: GLOBALS.__setitem__(key, value)
fake.db.get_global = lambda key: GLOBALS.get(key)
alerts = types.SimpleNamespace(validate=lambda body: body,
                               upsert=lambda source, alert: ALERTS.append((source, alert['key'], alert['state'],
                                                                           alert['severity'], alert['detail'])))
push = types.SimpleNamespace(deliver=lambda users, kind, *more: WOKEN.append((list(users), kind, more)) or len(users))


def enqueue(method, queue=None, enqueue_after_commit=True, **kwargs):
    assert enqueue_after_commit is False, 'queued whatever the refused call does'
    JOBS.append(method.rsplit('.', 1)[1])
    return getattr(sys.modules[method.rsplit('.', 1)[0]], method.rsplit('.', 1)[1])(**kwargs)


fake.enqueue = enqueue
notices = types.SimpleNamespace(
    notify=lambda users, kind, doctype, name, reason=None, state=None: NOTICES.append((sorted(users), doctype, name))
    or [name], resolve=lambda doctype, name, state=None: RESOLVED.append(name), _sender=lambda: push)
notice_rules = types.SimpleNamespace(DECIDE='decide')


def once(method, request_id, action, reference=None, reference_doctype=None, content=None, **_):
    """The request log, stood in for: the first answer is kept as JSON (as the real one keeps it) and given again."""
    for kept_id, kept in KEPT:
        if kept_id == (method, request_id):
            return dict(json.loads(kept), request_id=request_id, repeated=True)
    result = action()
    KEPT.append(((method, request_id), json.dumps(result, default=str)))
    return dict(result, request_id=request_id)


def setup():
    base.reset()
    JOBS.clear(), NOTICES.clear(), RESOLVED.clear(), KEPT.clear(), ALERTS.clear(), GLOBALS.clear(), WOKEN.clear()
    DEVICE[0] = 'phone'
    base.TABLES[rules.DOCTYPE] = {}
    base.TABLES[rules.RECEIVER] = {}
    base.TABLES['Mobile Device'] = {}
    receiver('rcv1', RECEIVER, TO)


def receiver(name, user, number, state=rules.CONFIRMED, heard='now', platform='Android', **more):
    """A receiving number as the admin designated it; by default confirmed and checking in."""
    give_role(user, rules.RECEIVER_ROLE)
    base.TABLES['Mobile Device'][f'dev-{name}'] = {'name': f'dev-{name}', 'user': user, 'enabled': 1,
                                                    'platform': platform}
    row = dict({'name': name, 'user': user, 'number': number, 'enabled': 1, 'state': state,
                'last_heard': base.NOW[0] if heard == 'now' else heard, 'battery_pct': None, 'charging': None,
                'last_used_at': None, 'alerted': None, 'test_seed': 'seed-' + name,
                'test_digest': rules.code_digest(signup.secret(), rules.code(signup.secret(), 'seed-' + name))},
               **more)
    base.TABLES[rules.RECEIVER][name] = row
    return row


def give_role(name, role):
    base.TABLES['User'][name] = {'name': name, 'email': name, 'enabled': 1, 'user_type': 'System User',
                                 'mobile_no': None}
    base.ROLES[name] = [role]
    base.TABLES['Has Role'][f'{name}-{role}'] = {'name': f'{name}-{role}', 'parent': name, 'role': role,
                                                 'parenttype': 'User'}


def start(user=RAVI, request_id=None):
    base.as_user(user)
    return api.number_check_start(request_id=request_id or f'req-{len(KEPT):04d}-' + 'x' * 16)


def status(user=RAVI):
    base.as_user(user)
    return api.number_check_status()


def sms(sender, text, received_at=None, by=RECEIVER):
    base.as_user(by)
    return api.number_check_receive(sender=sender, text=text, received_at=received_at)


def beat(by=RECEIVER, **more):
    base.as_user(by)
    return api.number_check_receiver_beat(**more)


def rcv(name='rcv1'):
    return base.TABLES[rules.RECEIVER][name]


def only():
    rows = list(base.TABLES[rules.DOCTYPE].values())
    assert len(rows) == 1, rows
    return rows[0]


class Site(unittest.TestCase):
    def setUp(self):
        setup()
        from erpnext_drive_integrations.custom_hr import presence
        from erpnext_drive_integrations.phone_app import crash
        patches = [mock.patch.object(signup, '_notices', lambda: (notices, notice_rules)),
                   mock.patch.object(request_log, 'once', once),
                   mock.patch.object(presence, 'request_device', lambda: DEVICE[0]),
                   mock.patch.object(crash, '_alerts', lambda: alerts)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)


class Rules(unittest.TestCase):
    def test_the_code_is_eight_unambiguous_characters_and_the_same_for_the_same_seed(self):
        code = rules.code('secret', 'seed-1')
        self.assertRegex(code, r'^[2-9A-HJ-NP-Z]{8}$')
        self.assertEqual(code, rules.code('secret', 'seed-1'))
        self.assertNotEqual(code, rules.code('secret', 'seed-2'))
        self.assertNotEqual(code, rules.code('other-secret', 'seed-1'))
        self.assertEqual(len({rules.code('secret', f'seed-{i}') for i in range(500)}), 500)
        for wrong in ((None, 'seed'), ('secret', '')):
            with self.assertRaises(rules.NumberCheckError):
                rules.code(*wrong)

    def test_the_kept_hash_is_keyed_and_is_not_the_code(self):
        code = rules.code('secret', 'seed-1')
        digest = rules.code_digest('secret', code)
        self.assertEqual(len(digest), 64)
        self.assertNotIn(code, digest)
        self.assertNotEqual(digest, rules.code_digest('other-secret', code))

    def test_codes_found_in_a_message(self):
        code = rules.code('secret', 'seed-1')
        self.assertEqual(rules.codes_in(rules.message(code)), [code])
        self.assertEqual(rules.codes_in(f'  {code.lower()}\n'), [code], 'typed in small letters')
        self.assertEqual(rules.codes_in(f'{code} {code}'), [code])
        self.assertEqual(rules.codes_in('hello there, call me back'), [])
        self.assertEqual(rules.codes_in('ABCDEFG1 ABCDEFGO'), [], '0, 1, I and O are not in a code')
        self.assertEqual(rules.codes_in(code[:7]), [])
        self.assertEqual(rules.codes_in('x' * 501), [])
        self.assertEqual(rules.codes_in(None), [])
        many = ' '.join(rules.code('s', str(i)) for i in range(20))
        self.assertEqual(len(rules.codes_in(many)), rules.CANDIDATES_MAX, 'a message cannot try many codes')

    def test_numbers(self):
        self.assertEqual(rules.number('+91 98765-43210'), '919876543210')
        self.assertIsNone(rules.number('AD-BANKXY'))
        self.assertIsNone(rules.number('56767'))
        self.assertTrue(rules.same_number('+919876543210', '98765 43210'))
        self.assertFalse(rules.same_number('+919876543211', '9876543210'))
        self.assertEqual(rules.mask('+919876543211'), 'xxxxxxxx3211')
        self.assertEqual(rules.mask(None), '')

    def test_what_a_message_does_to_a_check(self):
        t = datetime(2026, 12, 5, 10, 0)
        ends = t + timedelta(minutes=10)
        args = (ends, t + timedelta(minutes=1), '+919876543210', '9876543210')
        self.assertEqual(rules.inbound_outcome(rules.WAITING, *args), rules.MATCHED)
        self.assertEqual(rules.inbound_outcome(rules.WAITING, ends, t, '+919999999999', '9876543210'),
                         rules.WRONG_NUMBER)
        self.assertEqual(rules.inbound_outcome(rules.WAITING, ends, t, 'AD-SENDER', '9876543210'), rules.WRONG_NUMBER)
        self.assertEqual(rules.inbound_outcome(rules.WAITING, ends, ends + timedelta(seconds=1), '+919876543210',
                                               '9876543210'), rules.EXPIRED)
        for state in (rules.MATCHED, rules.EXPIRED, rules.WRONG_NUMBER, rules.IN_PERSON):
            self.assertIsNone(rules.inbound_outcome(state, *args), state)

    def test_the_state_the_app_is_told_and_the_time_a_message_counts_from(self):
        t = datetime(2026, 12, 5, 10, 0)
        self.assertEqual(rules.shown_state(rules.WAITING, t, t), 'waiting')
        self.assertEqual(rules.shown_state(rules.WAITING, t, t + timedelta(seconds=1)), 'expired')
        self.assertEqual(rules.shown_state(rules.IN_PERSON, None, t), 'matched')
        self.assertEqual(rules.shown_state(None, None, t), 'none')
        now = t + timedelta(minutes=12)
        self.assertEqual(rules.received_time(t + timedelta(minutes=3), t, now), t + timedelta(minutes=3))
        self.assertEqual(rules.received_time(t - timedelta(minutes=1), t, now), now, 'before the code existed')
        self.assertEqual(rules.received_time(now + timedelta(minutes=1), t, now), now, 'a time in the future')
        self.assertEqual(rules.received_time(None, t, now), now)

    def test_the_reason_and_who_may_verify_in_person(self):
        self.assertEqual(rules.reason('  Called on a  video call '), 'Called on a video call')
        for wrong in ('', 'ok', '\u200b' * 8, '.....', 'x' * 281):
            with self.assertRaises(rules.NumberCheckError):
                rules.reason(wrong)
        self.assertIsNone(rules.may_verify_in_person('pm', False, ['pm'], False))
        self.assertIsNone(rules.may_verify_in_person('admin', True, ['pm'], False))
        self.assertEqual(rules.may_verify_in_person('sup', False, ['pm'], False)[1], 'not_allowed')
        self.assertEqual(rules.may_verify_in_person('pm', False, ['pm'], True)[1], 'own_request')
        self.assertEqual(rules.may_verify_in_person('admin', True, [], True)[1], 'own_request')

    def test_every_setting_has_its_default_and_range_and_a_field(self):
        wanted = {'number_check_code_minutes': (10, 5, 30, False), 'number_check_tries_day': (5, 3, 10, True),
                  'number_check_inbound_per_sender_hour': (10, 3, 60, False),
                  'number_check_receiver_beat_minutes': (5, 1, 30, False),
                  'number_check_receivers_max': (5, 1, 10, False)}
        path = (ROOT / 'erpnext_drive_integrations' / 'phone_app' / 'doctype' / 'phone_sign_up_settings' /
                'phone_sign_up_settings.json')
        fields = {f['fieldname']: f for f in json.loads(path.read_text(encoding='utf-8'))['fields']}
        for key, (default, low, high, owner_only) in wanted.items():
            spec = signup_rules.SETTING[key]
            self.assertEqual((spec['default'], spec['low'], spec['high'], bool(spec.get('owner_only'))),
                             (default, low, high, owner_only), key)
            self.assertEqual(signup_rules.checked_setting(key, ''), default)
            for outside in (low - 1, high + 1, 'many'):
                with self.assertRaises(ValueError):
                    signup_rules.checked_setting(key, outside)
            self.assertEqual(fields[key]['default'], str(default))
            self.assertIn(f'{low} to {high}', fields[key]['description'])


class TheSms(Site):
    def test_a_code_from_the_number_on_record_verifies(self):
        answer = start()
        self.assertEqual((answer['state'], answer['to'], answer['expires_in_s']), ('waiting', '+919000012345', 600))
        self.assertRegex(answer['code'], r'^[2-9A-HJ-NP-Z]{8}$')
        self.assertIn(answer['code'], answer['text'])
        self.assertRegex(answer['expires_at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
        self.assertEqual(status()['state'], 'waiting')
        self.assertEqual(sms(RAVI_NUMBER, answer['text']), {'ok': True})
        row = only()
        self.assertEqual((row['state'], row['sender_seen'], row['number']), ('Matched', '919876543210', '9876543210'))
        now = status()
        self.assertEqual((now['state'], now['number_verified'], now['how'], now['in_person']),
                         ('matched', True, 'sms', False))
        self.assertTrue(number_check.verified(RAVI))

    def test_the_code_is_kept_nowhere(self):
        answer = start(request_id='req-keep-' + 'a' * 16)
        code = answer['code']
        self.assertNotIn(code, json.dumps(base.TABLES[rules.DOCTYPE], default=str))
        self.assertNotIn(code, json.dumps(KEPT), 'the request log keeps the answer without the code')
        again = start(request_id='req-keep-' + 'a' * 16)
        self.assertEqual((again['code'], again['check'], again.get('repeated')), (code, answer['check'], True))
        self.assertEqual(len(base.TABLES[rules.DOCTYPE]), 1, 'a resend makes no second check')
        self.assertEqual(status()['tries_left'], 4, 'and uses no second try')
        base.NOW[0] += timedelta(minutes=11)
        late = start(request_id='req-keep-' + 'a' * 16)
        self.assertNotIn('code', late, 'a resend after the code\'s time shows no code')

    def test_another_persons_answer_shows_no_code(self):
        answer = start()
        base.as_user(PM)
        self.assertNotIn('code', number_check.with_code({'check': answer['check']}))

    def test_a_code_from_another_number_is_a_wrong_number_and_a_later_right_one_does_not_verify(self):
        answer = start()
        self.assertEqual(sms('+919999912345', answer['text']), {'ok': True})
        row = only()
        self.assertEqual((row['state'], row['sender_seen']), ('Wrong number', 'xxxxxxxx2345'))
        self.assertEqual(status()['state'], 'wrong_number')
        sms(RAVI_NUMBER, answer['text'])
        self.assertEqual(only()['state'], 'Wrong number', 'a used code stays used')
        self.assertFalse(number_check.verified(RAVI))

    def test_a_late_code_expires_the_check_but_the_time_at_the_receiving_device_counts(self):
        answer = start()
        base.NOW[0] += timedelta(minutes=11)
        self.assertEqual(status()['state'], 'expired')
        sms(RAVI_NUMBER, answer['text'])
        self.assertEqual(only()['state'], 'Expired')
        setup()
        answer = start()
        sent = base.NOW[0] + timedelta(minutes=2)
        base.NOW[0] += timedelta(minutes=14)
        sms(RAVI_NUMBER, answer['text'], received_at=str(sent))
        self.assertEqual(only()['state'], 'Matched', 'received in time; handed over late')
        setup()
        answer = start()
        base.NOW[0] += timedelta(minutes=14)
        sms(RAVI_NUMBER, answer['text'], received_at=str(base.NOW[0] - timedelta(hours=1)))
        self.assertEqual(only()['state'], 'Expired', 'a time before the code existed is not believed')

    def test_the_receiver_phone_learns_nothing(self):
        start()
        self.assertEqual(sms(RAVI_NUMBER, 'VERIFY ABCDEFGH nothing'), {'ok': True})
        self.assertEqual(sms(RAVI_NUMBER, ''), {'ok': True})
        self.assertEqual(sms('AD-BANKXY', 'your OTP is 123456'), {'ok': True})
        self.assertEqual(only()['state'], 'Waiting')

    def test_only_the_receiver_account_on_its_key_phone_hands_messages_over(self):
        answer = start()
        heard = rcv()['last_heard']
        for by in ('Guest', RAVI, PM, ADMIN):
            code = base.code_of(lambda: sms(RAVI_NUMBER, answer['text'], by=by))[0]
            self.assertEqual(code, 'not_signed_in' if by == 'Guest' else 'not_allowed', by)
            self.assertIn(base.code_of(lambda: beat(by=by))[0], ('not_signed_in', 'not_allowed'), by)
        for device in ('tablet', 'qr', 'apple', None):
            DEVICE[0] = device
            self.assertEqual(base.code_of(lambda: sms(RAVI_NUMBER, answer['text']))[0], 'not_allowed', device)
            self.assertEqual(base.code_of(beat)[0], 'not_allowed', device)
        self.assertEqual(only()['state'], 'Waiting')
        self.assertEqual(rcv()['last_heard'], heard, 'a refused call is not a check-in')
        DEVICE[0] = 'phone'
        base.TABLES['User'][RECEIVER]['enabled'] = 0
        base.ROLES[RECEIVER] = []
        self.assertEqual(base.code_of(lambda: sms(RAVI_NUMBER, answer['text']))[0], 'not_allowed',
                         'the role taken away')
        base.ROLES[RECEIVER] = [rules.RECEIVER_ROLE]
        fake.conf['cloud_features'] = {'phone_app': False}
        try:
            self.assertEqual(base.code_of(beat)[0], 'not_available')
        finally:
            fake.conf.pop('cloud_features')

    def test_a_message_handed_over_twice_counts_once(self):
        answer = start()
        sms(RAVI_NUMBER, answer['text'])
        self.assertEqual(sms(RAVI_NUMBER, answer['text']), {'ok': True})
        self.assertEqual(only()['state'], 'Matched')

    def test_one_sender_cannot_try_codes_without_end(self):
        answer = start()
        for _ in range(10):
            sms('+919999912345', 'VERIFY ABCDEFGH')
        self.assertEqual(sms('+919999912345', answer['text']), {'ok': True})
        self.assertEqual(only()['state'], 'Waiting', 'the eleventh message of the hour is dropped unread')
        sms(RAVI_NUMBER, answer['text'])
        self.assertEqual(only()['state'], 'Matched', 'another sender is not held back by it')

    def test_a_new_code_ends_the_one_before(self):
        first = start()
        second = start()
        self.assertNotEqual(first['code'], second['code'])
        sms(RAVI_NUMBER, first['text'])
        states = sorted(row['state'] for row in base.TABLES[rules.DOCTYPE].values())
        self.assertEqual(states, ['Expired', 'Waiting'])
        sms(RAVI_NUMBER, second['text'])
        self.assertTrue(number_check.verified(RAVI))

    def test_a_number_changed_on_record_needs_a_new_check(self):
        sms(RAVI_NUMBER, start()['text'])
        self.assertTrue(status()['number_verified'])
        base.TABLES['Employee']['EMP-1']['cell_number'] = '9123456780'
        self.assertFalse(status()['number_verified'])
        answer = start()
        sms(RAVI_NUMBER, answer['text'])
        self.assertEqual(status()['state'], 'wrong_number', 'the old number no longer verifies')

    def test_what_is_needed_to_start(self):
        base.as_user('Guest')
        self.assertEqual(base.code_of(lambda: api.number_check_start(request_id='r' * 20))[0], 'not_signed_in')
        rcv()['state'] = rules.TESTING
        self.assertEqual(base.code_of(start)[0], 'number_check_not_configured', 'a receiver not confirmed is not used')
        rcv()['state'], rcv()['enabled'] = rules.CONFIRMED, 0
        self.assertEqual(base.code_of(start)[0], 'number_check_not_configured', 'a receiver switched off is not used')
        rcv()['enabled'] = 1
        self.assertEqual(base.code_of(lambda: start(user='sup@example.com'))[0], 'no_number_on_record')
        fake.conf['cloud_features'] = {'phone_app': False}
        self.assertEqual(base.code_of(start)[0], 'not_available')
        self.assertEqual(base.code_of(status)[0], 'not_available')
        self.assertEqual(base.code_of(lambda: sms(RAVI_NUMBER, 'x'))[0], 'not_available')
        self.assertEqual(base.TABLES[rules.DOCTYPE], {})

    def test_the_status_of_a_person_without_a_check(self):
        self.assertEqual(status(), {'state': 'none', 'number_verified': False, 'how': None, 'expires_at': None,
                                    'tries_left': 5, 'in_person': False})


class TheReceivers(Site):
    def watch(self):
        base.as_user('Administrator')
        return number_check.watch()

    # ---------- the check-in ----------
    def test_the_check_in_says_how_often_which_word_and_takes_the_battery(self):
        self.assertEqual(beat(battery_pct='41', charging='false'),
                         {'ok': True, 'every_s': 300, 'silent_after_s': 900, 'word': 'VERIFY', 'state': 'confirmed'})
        self.assertEqual((rcv()['last_heard'], rcv()['battery_pct'], rcv()['charging']), (base.NOW[0], 41, 0))
        beat(battery_pct=250, charging='perhaps')
        self.assertEqual((rcv()['battery_pct'], rcv()['charging']), (41, 0), 'nonsense is not kept')
        rcv()['state'] = rules.TESTING
        self.assertEqual(beat()['state'], 'testing')

    def test_only_messages_with_our_word_are_read(self):
        answer = start()
        code = answer['code']
        sms(RAVI_NUMBER, f'my code is {code}')
        self.assertEqual(only()['state'], 'Waiting', 'the app should not have handed it over; it is dropped')
        sms(RAVI_NUMBER, f'verify {code.lower()}')
        self.assertEqual(only()['state'], 'Matched')
        self.assertTrue(rules.has_word('Verify ABC') and not rules.has_word('your OTP is 123456')
                        and not rules.has_word(None))

    # ---------- the admin's list ----------
    def test_a_receiver_is_used_only_after_its_own_phone_hands_over_the_test_message(self):
        receiver('rcv2', 'asha@example.com', '+91 90000 22222', state=rules.TESTING, heard=None)
        base.as_user(ADMIN)
        test = api.number_check_receiver_test(receiver='rcv2')
        self.assertEqual(test['to'], '+919000022222')
        self.assertIn('VERIFY ', test['text'])
        self.assertEqual(api.number_check_receiver_test(receiver='rcv2'), test, 'asking again gives the same text')
        sms('+919811111111', test['text'])   # handed over by rcv1's phone: the SIM is not in the named phone
        self.assertEqual(rcv('rcv2')['state'], rules.TESTING)
        sms('+919811111111', test['text'], by='asha@example.com')
        self.assertEqual(rcv('rcv2')['state'], rules.CONFIRMED)
        self.assertEqual(rcv('rcv2')['confirmed_at'], base.NOW[0])
        base.as_user(ADMIN)
        self.assertEqual(base.code_of(lambda: api.number_check_receiver_test(receiver='rcv2'))[0],
                         'receiver_confirmed')
        self.assertEqual(base.TABLES[rules.DOCTYPE], {}, 'a test message is no number check')

    def test_only_the_admin_sees_the_test_message(self):
        rcv()['state'] = rules.TESTING
        for by in (RAVI, PM, RECEIVER):
            base.as_user(by)
            self.assertEqual(base.code_of(lambda: api.number_check_receiver_test(receiver='rcv1'))[0], 'not_allowed')
        base.as_user(ADMIN)
        self.assertEqual(base.code_of(lambda: api.number_check_receiver_test(receiver='nobody'))[0], 'not_found')
        rcv()['enabled'] = 0
        self.assertEqual(base.code_of(lambda: api.number_check_receiver_test(receiver='rcv1'))[0], 'not_found')

    def saved(self, before=None, **values):
        """A receiver as the admin's form saves it."""
        doc = base.Doc(dict({'doctype': rules.RECEIVER, 'name': 'new', 'enabled': 1}, **values))
        object.__setattr__(doc, 'is_new', lambda: before is None)
        object.__setattr__(doc, 'get_doc_before_save', lambda: before and base.Doc(before))
        number_check.check_receiver(doc)
        return doc

    def test_what_the_admin_may_designate(self):
        base.TABLES['Mobile Device']['dev-pm'] = {'name': 'dev-pm', 'user': PM, 'enabled': 1, 'platform': 'Android'}
        doc = self.saved(user=PM, number='+91 90000 33333')
        self.assertEqual((doc.number, doc.state), ('+919000033333', rules.TESTING))
        self.assertTrue(doc.test_seed and doc.test_digest and not doc.confirmed_at)
        code = lambda **values: base.code_of(lambda: self.saved(**values))[0]
        self.assertEqual(code(user='nobody@example.com', number='+919000033333'), 'receiver_user_invalid')
        self.assertEqual(code(user=PM, number='12'), 'receiver_number_invalid')
        self.assertEqual(code(user=ADMIN, number='+919000033333'), 'receiver_no_phone')
        base.TABLES['Mobile Device']['dev-pm']['platform'] = 'iOS'
        self.assertEqual(code(user=PM, number='+919000033333'), 'receiver_not_android',
                         'an iPhone cannot read an incoming SMS')
        base.TABLES['Mobile Device']['dev-pm']['platform'] = 'android'
        for n in range(2, 6):
            receiver(f'rcv{n}', f'r{n}@example.com', f'+91900004444{n}')
        self.assertEqual(code(user=PM, number='+919000033333'), 'receiver_limit', 'five are on already')
        self.assertEqual(self.saved(user=PM, number='+919000033333', enabled=0).state, rules.TESTING,
                         'one that is off does not count')

    def test_what_the_service_wrote_cannot_be_changed_by_hand_and_a_new_number_is_tested_again(self):
        base.TABLES['Mobile Device']['dev-pm'] = {'name': 'dev-pm', 'user': PM, 'enabled': 1, 'platform': 'Android'}
        before = dict(receiver('rcvp', PM, '+919000033333'), doctype=rules.RECEIVER)
        doc = self.saved(before=before, **dict(before, state=rules.TESTING, last_heard=None, alerted='x'))
        self.assertEqual((doc.state, doc.last_heard, doc.alerted), (rules.CONFIRMED, before['last_heard'], None))
        doc = self.saved(before=before, **dict(before, number='+919000055555'))
        self.assertEqual(doc.state, rules.TESTING)
        self.assertNotEqual(doc.test_digest, before['test_digest'])

    def test_the_role_follows_the_list(self):
        changed = []
        user = types.SimpleNamespace(add_roles=lambda role: changed.append(('add', role)),
                                     remove_roles=lambda role: changed.append(('remove', role)))
        base.TABLES.setdefault('Role', {})['SMS Receiver'] = {'name': 'SMS Receiver'}
        with mock.patch.object(fake, 'get_doc', lambda *a, **k: user):
            base.ROLES[RECEIVER] = []
            number_check.sync_role(RECEIVER)
            base.ROLES[RECEIVER] = [rules.RECEIVER_ROLE]
            number_check.sync_role(RECEIVER)
            rcv()['enabled'] = 0
            number_check.sync_role(RECEIVER)
            number_check.sync_role('nobody@example.com')
        self.assertEqual(changed, [('add', 'SMS Receiver'), ('remove', 'SMS Receiver')])

    # ---------- which receiver a check goes to ----------
    def test_the_best_receiver_is_chosen_and_they_take_turns(self):
        receiver('rcv2', 'asha@example.com', '+919000022222')
        receiver('rcv3', 'r3@example.com', '+919000033333', heard=base.NOW[0] - timedelta(minutes=40))
        first = start()
        base.NOW[0] += timedelta(seconds=30)
        second = start(user='asha@example.com') if False else None
        self.assertEqual(first['to'], '+919000012345')
        self.assertEqual(only()['receiver'], 'rcv1')
        self.assertEqual(rcv('rcv1')['last_used_at'], base.NOW[0] - timedelta(seconds=30))
        base.TABLES['User'][PM]['mobile_no'] = '+919000077777'
        self.assertEqual(start(user=PM)['to'], '+919000022222', 'the one used longest ago; the silent one is skipped')
        self.assertEqual(start()['to'], '+919000022222', "a person's next try goes to another receiver")
        self.assertEqual(second, None)

    def test_a_low_battery_or_a_silent_receiver_is_passed_over_but_never_leaves_nobody(self):
        now = base.NOW[0]
        row = lambda name, **more: dict({'name': name, 'last_heard': now, 'battery_pct': None, 'charging': None,
                                         'last_used_at': None}, **more)
        pick = lambda rows, avoid=None: rules.choose(rows, now, 5, avoid=avoid)['name']
        self.assertEqual(pick([row('a', battery_pct=9, charging=False), row('b', battery_pct=60)]), 'b')
        self.assertEqual(pick([row('a', battery_pct=9, charging=True, last_used_at=now - timedelta(hours=1)),
                               row('b', last_used_at=now)]), 'a', 'charging counts as fine')
        self.assertEqual(pick([row('a'), row('b')], avoid='a'), 'b')
        self.assertEqual(pick([row('a')], avoid='a'), 'a', 'the only one is still used')
        old = now - timedelta(hours=3)
        self.assertEqual(pick([row('a', last_heard=old), row('b', last_heard=old + timedelta(hours=1))]), 'b',
                         'none checks in: the one heard last')
        self.assertEqual(pick([row('a', last_heard=None), row('b', last_heard=None)]), 'a')
        self.assertIsNone(rules.choose([], now, 5))
        self.assertEqual((rules.battery('7'), rules.battery(101), rules.battery(True), rules.battery(None)),
                         (7, None, None, None))

    def test_starting_a_check_wakes_the_receivers_and_says_nothing_about_it(self):
        receiver('rcv2', 'asha@example.com', '+919000022222')
        rcv('rcv2')['enabled'] = 0
        start()
        self.assertEqual(WOKEN, [([RECEIVER], 'receiver_wake', ())])
        from erpnext_drive_integrations.mobile_push import rules as push_rules
        data = push_rules.message('t' * 120, 'receiver_wake')['message']['data']
        self.assertEqual(set(data) - {'v'}, {'kind'})

    def test_a_code_counts_only_on_the_receiver_the_person_was_told(self):
        receiver('rcv2', 'asha@example.com', '+919000022222', last_used_at=base.NOW[0])
        answer = start()
        self.assertEqual(only()['receiver'], 'rcv1')
        sms(RAVI_NUMBER, answer['text'], by='asha@example.com')
        self.assertEqual(only()['state'], 'Waiting', 'it did not arrive on the number the person was told')
        sms(RAVI_NUMBER, answer['text'])
        self.assertEqual(only()['state'], 'Matched')

    # ---------- the alerts ----------
    def test_a_silent_receiver_is_told_once_and_others_stand_in(self):
        receiver('rcv2', 'asha@example.com', '+919000022222')
        beat(battery_pct=4, charging=False)
        base.NOW[0] += timedelta(minutes=16)
        beat(by='asha@example.com')
        self.assertEqual(self.watch(), {'rcv1': 'silent'})
        self.assertEqual(self.watch(), {'rcv1': 'silent'})
        self.assertEqual([(a[1], a[2], a[3]) for a in ALERTS], [('number-check-receiver-rcv1', 'open', 'warning')])
        self.assertIn('+919000012345', ALERTS[0][4])
        self.assertIn('battery was at 4 percent, not charging', ALERTS[0][4])
        self.assertEqual(start()['to'], '+919000022222')
        beat()
        self.assertEqual([(a[1], a[2]) for a in ALERTS][1:], [('number-check-receiver-rcv1', 'resolved')])
        self.assertIsNone(self.watch())
        beat()
        self.assertEqual(len(ALERTS), 2, 'a check-in with no alert open tells the inbox nothing')

    def test_no_receiver_checking_in_is_critical_once_and_closes_at_the_next_check_in(self):
        receiver('rcv2', 'asha@example.com', '+919000022222', state=rules.TESTING)
        base.NOW[0] += timedelta(minutes=16)
        beat(by='asha@example.com')   # only the one not confirmed checks in
        found = self.watch()
        self.assertEqual(found, {'rcv1': 'silent', 'number-check-receiver': 'none_alive'})
        self.watch()
        self.assertEqual(sorted((a[1], a[2], a[3]) for a in ALERTS),
                         [('number-check-receiver', 'open', 'critical'),
                          ('number-check-receiver-rcv1', 'open', 'warning')])
        self.assertEqual(start()['to'], '+919000012345', 'the best-known number is still given')
        beat()
        self.assertEqual(sorted((a[1], a[2]) for a in ALERTS)[1::2] and [a[2] for a in ALERTS].count('resolved'), 2)
        self.assertIsNone(self.watch())

    def test_a_receiver_never_heard_is_told_too_and_a_message_counts_as_a_check_in(self):
        rcv()['last_heard'] = None
        self.assertEqual(self.watch(), {'rcv1': 'never_heard', 'number-check-receiver': 'none_alive'})
        sms('AD-BANKXY', 'anything')
        self.assertEqual(rcv()['last_heard'], base.NOW[0])
        self.assertIsNone(self.watch())

    def test_nothing_is_watched_where_no_receiver_is_on(self):
        rcv()['enabled'], rcv()['last_heard'] = 0, None
        self.assertIsNone(self.watch())
        rcv()['enabled'] = 1
        fake.conf['cloud_features'] = {'phone_app': False}
        try:
            self.assertIsNone(self.watch())
        finally:
            fake.conf.pop('cloud_features')
        self.assertEqual(ALERTS, [])

    def test_a_broken_inbox_never_fails_the_phone(self):
        from erpnext_drive_integrations.phone_app import crash
        rcv()['alerted'] = 'silent'
        broken = types.SimpleNamespace(validate=lambda body: body, upsert=mock.Mock(side_effect=RuntimeError('x')))
        with mock.patch.object(crash, '_alerts', lambda: broken), mock.patch.object(fake, 'log_error', create=True):
            self.assertTrue(beat()['ok'])

    def test_a_waiting_check_is_closed_a_day_after_its_time_and_not_before(self):
        answer = start()
        base.NOW[0] += timedelta(hours=24)
        self.assertEqual(number_check.sweep(), 0, 'a late hand-over may still come')
        self.assertEqual(only()['state'], 'Waiting')
        base.NOW[0] += timedelta(minutes=11)
        self.assertEqual(number_check.sweep(), 1)
        self.assertEqual(only()['state'], 'Expired')
        self.assertEqual(number_check.sweep(), 0)
        sms(RAVI_NUMBER, answer['text'], received_at=str(base.NOW[0] - timedelta(hours=24, minutes=5)))
        self.assertEqual(only()['state'], 'Expired', 'a closed check stays closed')

    def test_the_rule(self):
        now = datetime(2026, 12, 5, 12, 0, 0)
        self.assertEqual(rules.silent_after(5), 15)
        self.assertEqual(rules.receiver_problem(None, now, 5), 'never_heard')
        self.assertIsNone(rules.receiver_problem(now - timedelta(minutes=15), now, 5))
        self.assertEqual(rules.receiver_problem(now - timedelta(minutes=15, seconds=1), now, 5), 'silent')
        self.assertIsNone(rules.receiver_problem(now - timedelta(minutes=89), now, 30))
        self.assertEqual(rules.battery_text(None, None), '')


class TheFallback(Site):
    def use_up(self):
        for _ in range(5):
            start()
        return base.code_of(start)[0]

    def verify(self, actor=PM, user=RAVI, reason='Called the number, the phone rang in front of me'):
        base.as_user(actor)
        return api.number_check_in_person(user=user, reason=reason, request_id=f'req-ip-{len(KEPT):04d}-' + 'y' * 12)

    def test_after_the_days_tries_the_project_manager_is_told_once_and_the_app_says_so(self):
        self.assertEqual(self.use_up(), 'number_check_tries_exceeded')
        self.assertEqual(len(base.TABLES[rules.DOCTYPE]), 5, 'no sixth code')
        self.assertEqual([job for job in JOBS if job != 'wake'], ['tell_managers'])
        self.assertEqual([users for users, _, _ in NOTICES], [[PM]])
        now = status()
        self.assertEqual((now['in_person'], now['tries_left'], now['state']), (False, 0, 'waiting'),
                         'the last code may still arrive')
        base.NOW[0] += timedelta(minutes=11)
        now = status()
        self.assertEqual((now['in_person'], now['tries_left'], now['number_verified']), (True, 0, False))
        base.as_user(PM)
        items = api.number_checks_pending()['items']
        self.assertEqual([(i['user'], i['number'], i['person_name']) for i in items],
                         [(RAVI, '9876543210', 'Ravi')])
        base.as_user(ADMIN)
        self.assertEqual(len(api.number_checks_pending()['items']), 1)
        for other in ('sup@example.com', RAVI):
            base.as_user(other)
            self.assertEqual(api.number_checks_pending()['items'], [], other)

    def test_a_code_that_arrives_after_the_last_try_still_verifies(self):
        last = None
        for _ in range(5):
            last = start()
        self.assertEqual(base.code_of(start)[0], 'number_check_tries_exceeded')
        sms(RAVI_NUMBER, last['text'])
        now = status()
        self.assertEqual((now['state'], now['in_person']), ('matched', False))
        self.assertTrue(RESOLVED, 'the project manager\'s Inbox item closes')

    def test_the_project_manager_records_it_and_it_counts_as_verified(self):
        self.use_up()
        answer = self.verify()
        self.assertEqual((answer['code'], answer['state'], answer['how'], answer['user']),
                         ('done', 'matched', 'in_person', RAVI))
        row = base.TABLES[rules.DOCTYPE][answer['check']]
        self.assertEqual((row['state'], row['verified_in_person_by'], row['in_person_role'], row['number']),
                         ('Verified in person', PM, 'project_manager', '9876543210'))
        self.assertIn('phone rang', row['in_person_reason'])
        now = status()
        self.assertEqual((now['state'], now['how'], now['number_verified'], now['in_person']),
                         ('matched', 'in_person', True, False))
        self.assertTrue(RESOLVED)
        self.assertNotIn('Waiting', [r['state'] for r in base.TABLES[rules.DOCTYPE].values()])
        self.assertEqual(base.code_of(self.verify)[0], 'already_verified')

    def test_the_admin_may_and_nobody_else_and_never_the_person(self):
        self.assertEqual(base.code_of(lambda: self.verify(actor='sup@example.com'))[0], 'not_allowed')
        self.assertEqual(base.code_of(lambda: self.verify(actor=RAVI))[0], 'own_request')
        base.ROLES[RAVI] = ['System Manager']
        self.assertEqual(base.code_of(lambda: self.verify(actor=RAVI))[0], 'own_request', 'an admin, for themself')
        # The person's second account (the same mobile number on record) is still the person.
        base.TABLES['User']['ravi-two@example.com'] = {'name': 'ravi-two@example.com', 'enabled': 1,
                                                       'email': 'ravi-two@example.com', 'user_type': 'System User',
                                                       'mobile_no': '9876543210'}
        base.ROLES['ravi-two@example.com'] = ['System Manager']
        self.assertEqual(base.code_of(lambda: self.verify(actor='ravi-two@example.com'))[0], 'own_request')
        base.as_user('Guest')
        self.assertEqual(base.code_of(lambda: self.verify(actor='Guest'))[0], 'not_signed_in')
        self.assertEqual(base.TABLES[rules.DOCTYPE], {})
        answer = self.verify(actor=ADMIN)
        self.assertEqual(base.TABLES[rules.DOCTYPE][answer['check']]['in_person_role'], 'admin')

    def test_what_the_in_person_check_needs(self):
        self.assertEqual(base.code_of(lambda: self.verify(reason='ok'))[0], 'reason_needed')
        self.assertEqual(base.code_of(lambda: self.verify(reason='\u200b' * 6))[0], 'reason_needed')
        self.assertEqual(base.code_of(lambda: self.verify(user='nobody@example.com'))[0], 'not_found')
        self.assertEqual(base.code_of(lambda: self.verify(actor=ADMIN, user='sup@example.com'))[0],
                         'no_number_on_record')
        self.assertEqual(base.TABLES[rules.DOCTYPE], {})

    def test_it_is_a_verify_under_the_key_phone_rule(self):
        from erpnext_drive_integrations.custom_hr import presence
        seen = []
        with mock.patch.object(presence, 'guard', side_effect=seen.append):
            self.verify()
        self.assertEqual(seen, ['verify'])

    def test_a_repeat_with_the_same_request_id_records_once(self):
        base.as_user(PM)
        args = dict(user=RAVI, reason='Called the number on a video call', request_id='req-once-' + 'z' * 16)
        first = api.number_check_in_person(**args)
        again = api.number_check_in_person(**args)
        self.assertEqual((again['check'], again.get('repeated')), (first['check'], True))
        self.assertEqual(len(base.TABLES[rules.DOCTYPE]), 1)


class TheAdminsPhone(Site):
    """Owner, 6 December 2026: the admin's phone lists the receivers and sees whether a sign-up's number is verified."""

    def listing(self, actor=ADMIN, device='phone'):
        base.as_user(actor)
        DEVICE[0] = device
        return api.admin_number_check_receivers()

    def test_the_admin_on_the_key_phone_sees_every_receiver_and_the_limit(self):
        receiver('rcv2', 'second@example.com', '+91 90000 22222', state=rules.TESTING, enabled=0,
                 battery_pct=40, charging=1, last_used_at=base.NOW[0])
        base.ROLES[ADMIN] = ['System Manager']
        answer = self.listing()
        self.assertEqual((answer['count'], answer['limit']), (2, signup.settings()['number_check_receivers_max']))
        first, second = answer['items']
        self.assertEqual((first['name'], first['user'], first['enabled'], first['state']),
                         ('rcv1', RECEIVER, True, rules.CONFIRMED))
        self.assertEqual(sorted(first), sorted(['name', 'user', 'full_name', 'number', 'enabled', 'state', 'battery_pct',
                                                'charging', 'last_heard', 'last_used_at']))
        self.assertEqual((second['enabled'], second['battery_pct'], second['charging'], second['state']),
                         (False, 40, True, rules.TESTING))
        self.assertTrue(second['last_used_at'])
        self.assertNotIn('test_seed', str(answer))
        self.assertNotIn('test_digest', str(answer))

    def test_not_for_anyone_but_the_admin_and_not_from_anything_but_the_key_phone(self):
        base.ROLES[ADMIN] = ['System Manager']
        for actor in (PM, RAVI, RECEIVER):
            self.assertEqual(base.code_of(lambda: self.listing(actor))[0], 'not_allowed', actor)
        for device in ('qr', 'tablet', 'apple', None):
            self.assertEqual(base.code_of(lambda: self.listing(device=device))[0], 'phone_only', device)

    def test_a_signup_request_says_whether_its_number_was_verified(self):
        base.reset()
        base.TABLES[rules.DOCTYPE] = {}
        base.ask()
        base.as_user(ADMIN)
        base.ROLES[ADMIN] = ['System Manager']
        items = signup.pending()['items']
        self.assertEqual(len(items), 1)
        self.assertIs(items[0]['number_verified'], False)
        check = {'name': 'PNC-1', 'user': RAVI, 'state': rules.IN_PERSON, 'number': '9876543210',
                 'requested_at': base.NOW[0], 'receiver': None}
        base.TABLES[rules.DOCTYPE]['PNC-1'] = check
        self.assertIs(signup.pending()['items'][0]['number_verified'], True)
        check['number'] = '9123456789'   # a check for another number does not count
        self.assertIs(signup.pending()['items'][0]['number_verified'], False)
        check['number'], check['state'] = '9876543210', rules.EXPIRED
        self.assertIs(signup.pending()['items'][0]['number_verified'], False)

    def test_the_request_page_says_it_too(self):
        base.reset()
        base.TABLES[rules.DOCTYPE] = {}
        base.ask()
        base.as_user(ADMIN)
        base.ROLES[ADMIN] = ['System Manager']
        name = signup.pending()['items'][0]['name']
        self.assertIs(signup.detail(name)['number_verified'], False)
        base.TABLES[rules.DOCTYPE]['PNC-1'] = {'name': 'PNC-1', 'user': RAVI, 'state': rules.IN_PERSON,
                                                'number': '9876543210', 'requested_at': base.NOW[0], 'receiver': None}
        self.assertIs(signup.detail(name)['number_verified'], True)


class TheSource(unittest.TestCase):
    APP = ROOT / 'erpnext_drive_integrations' / 'phone_app'

    def test_there_is_one_way_in_and_it_checks_the_receiver_first(self):
        import ast
        text = (self.APP / 'number_check.py').read_text(encoding='utf-8')
        self.assertNotIn('whitelist', text, 'every call is in phone_app/api.py')
        for gone in ('allow_guest', 'inbound_key', 'X-Number-Check-Key', 'number_check_inbound('):
            self.assertNotIn(gone, text, 'the shared-key route is removed')
        api_text = (self.APP / 'api.py').read_text(encoding='utf-8')
        self.assertNotIn('allow_guest', api_text, 'the app\'s calls are for signed-in people')
        functions = {n.name: ast.get_source_segment(text, n) for n in ast.parse(text).body
                     if isinstance(n, ast.FunctionDef)}
        for name, then in (('receive_from_phone', 'receive('), ('beat', 'signup.settings')):
            body = functions[name]
            self.assertLess(body.index('_receiver()'), body.index(then), name)
        self.assertIn('presence.request_device() != presence_rules.PHONE', functions['_receiver'])
        self.assertIn('receivers(user=user)', functions['_receiver'], 'the admin designated this person')
        self.assertNotIn('cloud_number_check', text, 'the receiving numbers are the admin\'s, not site config')
        record = json.loads((self.APP / 'doctype' / 'number_check_receiver' / 'number_check_receiver.json').read_text(
            encoding='utf-8'))
        by_hand = [f['fieldname'] for f in record['fields']
                   if not f.get('read_only') and f['fieldtype'] not in ('Section Break', 'Column Break')]
        self.assertEqual(by_hand, ['user', 'number', 'enabled'], 'everything else is the service\'s')
        self.assertEqual([p['role'] for p in record['permissions']], ['System Manager'])
        hooks = (self.APP / 'hooks.py').read_text(encoding='utf-8')
        self.assertIn('number_check.watch', hooks)
        self.assertIn('number_check.ensure_role', hooks)
        self.assertIn('number_check.sweep', hooks)

    def test_the_record_is_changed_only_by_its_service_and_holds_no_code_field(self):
        folder = self.APP / 'doctype' / 'phone_number_check'
        record = json.loads((folder / 'phone_number_check.json').read_text(encoding='utf-8'))
        names = [f['fieldname'] for f in record['fields']]
        self.assertNotIn('code', names)
        self.assertIn('code_digest', names)
        for field in record['fields']:
            if field['fieldtype'] not in ('Section Break', 'Column Break'):
                self.assertEqual(field.get('read_only'), 1, field['fieldname'])
        self.assertEqual(record['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1}])
        self.assertIn('number_check_service', (folder / 'phone_number_check.py').read_text(encoding='utf-8'))

    def test_the_proxy_opens_no_route_for_it(self):
        route = ROOT / 'deployment' / 'config' / 'proxy' / 'cloud-native-clients.yaml'
        self.assertNotIn('number_check', route.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
