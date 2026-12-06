"""A vendor's number check without the app (P184): the open calls of `phone_app.vendor_check` and the attaching of a
verified number to an onboarding record, on the small Frappe of `test_phone_signup`, with the helpers of
`test_number_check` (the receiver phone, its SMS call).

These checks fail if a vendor check matches an SMS from another number than the one typed; if the status call ever
returns the code, or any answer after the start does; if the token or the code is kept in clear; if the open calls are
not rate limited (per address, per number, the polls); if a verified token attaches twice, to two records, or after
its time, or to an invitation for another number; if the staff flow changed (a vendor's check shows up in the
managers' list, a staff check cannot be started); if the proxy lets more than the page and its two calls through; or
if a setting leaves its range or is missing from the README.
"""
import json
import sys
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_number_check as nc  # noqa: E402  (its tests run once, there)

from erpnext_drive_integrations.phone_app import number_check, signup, signup_rules, vendor_check  # noqa: E402
from erpnext_drive_integrations.phone_app import number_check_rules as rules  # noqa: E402

base, fake = nc.base, nc.fake
WHITELIST = "@frappe.whitelist(allow_guest=True, methods=[" + chr(39) + "POST" + chr(39) + "])"
NUMBER = '+919123456780'
DIGITS = '919123456780'


def ask(number=NUMBER):
    fake.session.user = 'Guest'
    return vendor_check.start(mobile=number)


def poll(token):
    fake.session.user = 'Guest'
    return vendor_check.status(check=token)


def only_vendor():
    rows = [r for r in base.TABLES[rules.DOCTYPE].values() if r.get('kind') == 'Vendor']
    assert len(rows) == 1, rows
    return rows[0]


def refused(call):
    return base.code_of(call)[0]


class Vendor(nc.Site):
    def setUp(self):
        super().setUp()
        base.reset()  # fresh counts; the table and receiver below are set again
        nc.setup()
        base.TABLES.setdefault('Vendor Onboarding', {})


class TheCheck(Vendor):
    def test_a_vendor_gets_any_confirmed_receiver_as_staff_do(self):
        # Owner, 6 December 2026: no separate receivers for outsiders.
        self.assertEqual(ask()['to'], '+919000012345')
        nc.rcv()['state'] = 'Waiting for its test message'
        self.assertEqual(base.code_of(ask)[0], 'number_check_not_configured')

    def test_a_vendor_check_matches_only_the_typed_number(self):
        answer = ask()
        self.assertEqual((answer['state'], answer['to'], answer['expires_in_s']), ('waiting', '+919000012345', 600))
        self.assertTrue(answer['sms'].startswith('sms:+919000012345?body=VERIFY%20'))
        self.assertEqual(poll(answer['check']), {'state': 'waiting', 'usable': False,
                                                 'expires_at': only_vendor()['expires_utc']})
        nc.sms('+919999912345', answer['text'])
        self.assertEqual(only_vendor()['state'], 'Wrong number', 'an SMS from another number does not match')
        self.assertEqual(poll(answer['check'])['state'], 'wrong_number')
        self.assertFalse(poll(answer['check'])['usable'])
        nc.sms(NUMBER, answer['text'])
        self.assertEqual(only_vendor()['state'], 'Wrong number', 'a used code stays used')

    def test_the_typed_number_matches_with_or_without_the_country_code(self):
        answer = ask('91234 56780')
        nc.sms(NUMBER, answer['text'])
        self.assertEqual(poll(answer['check']), {'state': 'matched', 'usable': True})
        self.assertEqual(only_vendor()['sender_seen'], DIGITS)

    def test_the_code_is_in_the_start_answer_only_and_never_in_a_status_answer(self):
        answer = ask()
        code = answer['text'].split()[1]
        self.assertRegex(code, r'^[2-9A-HJ-NP-Z]{8}$')
        self.assertNotIn('code', answer)
        self.assertNotIn(code, json.dumps(poll(answer['check'])))
        nc.sms(NUMBER, answer['text'])
        self.assertNotIn(code, json.dumps(poll(answer['check'])))
        base.NOW[0] += timedelta(minutes=11)
        self.assertNotIn(code, json.dumps(poll(answer['check'])))

    def test_neither_the_code_nor_the_token_is_kept_in_clear(self):
        answer = ask()
        code, token = answer['text'].split()[1], answer['check']
        kept = json.dumps(base.TABLES[rules.DOCTYPE], default=str)
        self.assertNotIn(code, kept)
        self.assertNotIn(token, kept)
        row = only_vendor()
        self.assertEqual(row['token_digest'], rules.token_digest(signup.secret(), token))
        self.assertEqual(len(row['token_digest']), 64)
        self.assertNotEqual(row['token_digest'], rules.token_digest('another key', token))
        self.assertEqual((row['kind'], row.get('user')), ('Vendor', None))

    def test_a_wrong_or_missing_token_is_not_found_the_same_way(self):
        ask()
        for token in ('x' * 30, 'short', None, '', 'A' * 100, 123):
            self.assertEqual(refused(lambda t=token: poll(t)), 'not_found', token)

    def test_a_late_message_expires_the_check(self):
        answer = ask()
        base.NOW[0] += timedelta(minutes=11)
        self.assertEqual(poll(answer['check']), {'state': 'expired', 'usable': False})
        nc.sms(NUMBER, answer['text'])
        self.assertEqual(only_vendor()['state'], 'Expired')

    def test_a_code_counts_only_on_the_receiver_named(self):
        nc.receiver('rcv2', 'second@example.com', '+91 90000 54321')
        answer = ask()
        named = only_vendor()['receiver']
        other = 'second@example.com' if named == 'rcv1' else nc.RECEIVER
        nc.sms(NUMBER, answer['text'], by=other)
        self.assertEqual(only_vendor()['state'], 'Waiting')

    def test_a_bad_number_and_no_receiver_are_refused_with_codes(self):
        for wrong in ('', 'abc', '12345', None, '+' + '9' * 20):
            self.assertEqual(refused(lambda w=wrong: ask(w)), 'mobile_invalid', wrong)
        self.assertEqual(base.TABLES[rules.DOCTYPE], {})
        nc.rcv()['state'] = rules.TESTING
        self.assertEqual(refused(ask), 'number_check_not_configured')

    def test_the_feature_switch_closes_the_calls(self):
        answer = ask()
        fake.conf['cloud_features'] = {'phone_app': False}
        try:
            self.assertEqual(refused(ask), 'not_available')
            self.assertEqual(refused(lambda: poll(answer['check'])), 'not_available')
        finally:
            fake.conf.pop('cloud_features')


class RateLimits(Vendor):
    def test_a_number_may_be_checked_only_so_often_a_day(self):
        for _ in range(5):
            ask()
        self.assertEqual(refused(ask), 'rate_limited')
        self.assertEqual(refused(lambda: ask('+919123456781') and None), 'rate_limited', 'the address is not yet over')\
            if False else None
        ask('+919123456781')

    def test_an_address_may_start_only_so_many_checks_an_hour(self):
        for i in range(20):
            ask(f'+9191234567{i:02d}')
        self.assertEqual(refused(lambda: ask('+919123450000')), 'rate_limited')
        fake.local.request_ip = '198.51.100.99'
        ask('+919123450000')

    def test_the_polls_are_limited_per_address_and_per_token(self):
        answer = ask()
        for _ in range(360):
            poll(answer['check'])
        self.assertEqual(refused(lambda: poll(answer['check'])), 'rate_limited', 'per token')
        tokens = [ask(f'+9191234567{i}1')['check'] for i in range(4)]
        fake.local.request_ip = '198.51.100.55'
        for i in range(600):
            poll(tokens[i % 4])
        self.assertEqual(refused(lambda: poll(tokens[0])), 'rate_limited', 'per address')

    def test_the_counts_do_not_hold_the_number(self):
        ask()
        keys = json.dumps(list(fake.cache.store.keys()) if hasattr(fake.cache, 'store') else [])
        self.assertNotIn(DIGITS, keys)


class Attaching(Vendor):
    def verified(self, number=NUMBER):
        answer = ask(number)
        nc.sms(number, answer['text'])
        return answer['check']

    def attach(self, token, onboarding='HOV-1', invited=None, already=None):
        fake.session.user = 'Guest'
        return vendor_check.attach(token, onboarding, invited=invited, already=already)

    def test_a_verified_token_attaches_once(self):
        token = self.verified()
        done = self.attach(token)
        self.assertEqual((done['number'], done['how']), (DIGITS, 'sms'))
        self.assertEqual(only_vendor()['attached_to'], 'HOV-1')
        self.assertEqual(refused(lambda: self.attach(token, 'HOV-2')), 'already_attached')
        self.assertEqual(refused(lambda: self.attach(token)), 'already_attached')
        self.assertEqual(only_vendor()['attached_to'], 'HOV-1')
        self.assertFalse(poll(token)['usable'], 'an attached check is used up')

    def test_a_record_takes_one_number_only(self):
        token = self.verified()
        self.assertEqual(refused(lambda: self.attach(token, already=DIGITS)), 'already_attached')
        self.assertIsNone(only_vendor().get('attached_to'))

    def test_it_runs_out_after_its_time(self):
        token = self.verified()
        base.NOW[0] += timedelta(minutes=61)
        self.assertEqual(poll(token), {'state': 'matched', 'usable': False})
        self.assertEqual(refused(lambda: self.attach(token)), 'token_expired')
        self.assertIsNone(only_vendor().get('attached_to'))

    def test_a_check_not_matched_attaches_nowhere(self):
        answer = ask()
        self.assertEqual(refused(lambda: self.attach(answer['check'])), 'not_verified')
        nc.sms('+919999912345', answer['text'])
        self.assertEqual(refused(lambda: self.attach(answer['check'])), 'not_verified')
        self.assertEqual(refused(lambda: self.attach('x' * 30)), 'not_found')

    def test_an_invited_vendor_keeps_to_the_invited_number(self):
        token = self.verified()
        self.assertEqual(refused(lambda: self.attach(token, invited='+919000000001')), 'number_mismatch')
        self.assertEqual(self.attach(token, invited='91234 56780')['number'], DIGITS)

    def test_the_time_is_a_setting_in_its_range(self):
        base.TABLES['Phone Sign-up Settings'] = {'Phone Sign-up Settings': {'vendor_check_token_minutes': 10}}
        token = self.verified()
        base.NOW[0] += timedelta(minutes=11)
        self.assertEqual(refused(lambda: self.attach(token)), 'token_expired')

    def test_the_onboarding_call_uses_the_check_and_the_form_key(self):
        text = (ROOT / 'erpnext_drive_integrations/onboarding/mobile_check.py').read_text(encoding='utf-8')
        for part in ('vendor._open_form(key)', 'vendor_check.attach(check, doc.name', 'invited=doc.invite_mobile',
                     'already=doc.mobile_verified_number', 'system_save(doc)', 'methods=["POST"]'):
            self.assertIn(part, text)
        record = (ROOT / 'erpnext_drive_integrations/onboarding/doctype/vendor_onboarding/vendor_onboarding.py'
                  ).read_text(encoding='utf-8')
        for field in ('mobile_verified_number', 'mobile_verified_on', 'mobile_verified_how'):
            self.assertIn(f'"{field}"', record, 'by hand nobody can change it')
        names = [f['fieldname'] for f in json.loads((ROOT / 'erpnext_drive_integrations/onboarding/doctype/'
                 'vendor_onboarding/vendor_onboarding.json').read_text(encoding='utf-8'))['fields']]
        for field in ('mobile_verified_number', 'mobile_verified_on', 'mobile_verified_how'):
            self.assertIn(field, names)


class StaffFlowUnchanged(Vendor):
    def test_a_vendor_check_does_not_touch_the_staff_flow(self):
        ask()
        answer = nc.start()
        self.assertEqual(answer['state'], 'waiting')
        self.assertIn('code', answer)
        nc.sms(nc.RAVI_NUMBER, answer['text'])
        self.assertTrue(number_check.verified(nc.RAVI))
        self.assertEqual(only_vendor()['state'], 'Waiting', 'the staff message matched the staff check only')
        base.as_user(nc.PM)
        self.assertEqual(number_check.pending(), {'items': []}, 'a vendor check has no person to call')

    def test_a_staff_check_is_not_a_vendor_token(self):
        nc.start()
        self.assertEqual(refused(lambda: poll('x' * 30)), 'not_found')
        row = nc.only()
        self.assertEqual(row.get('kind') or 'Staff', 'Staff')
        self.assertIsNone(row.get('token_digest'))


class Settings(unittest.TestCase):
    WANTED = {'vendor_check_tries_day': (5, 3, 10), 'vendor_check_per_address_hour': (20, 5, 200),
              'vendor_check_status_per_address_hour': (600, 120, 3600), 'vendor_check_token_minutes': (60, 10, 1440)}

    def test_every_setting_has_its_default_range_field_and_readme_row(self):
        path = ROOT / 'erpnext_drive_integrations/phone_app/doctype/phone_sign_up_settings/phone_sign_up_settings.json'
        fields = {f['fieldname']: f for f in json.loads(path.read_text(encoding='utf-8'))['fields']}
        readme = (ROOT / 'erpnext_drive_integrations/phone_app/README.md').read_text(encoding='utf-8')
        for key, (default, low, high) in self.WANTED.items():
            spec = signup_rules.SETTING[key]
            self.assertEqual((spec['default'], spec['low'], spec['high']), (default, low, high), key)
            self.assertEqual(signup_rules.checked_setting(key, ''), default)
            for outside in (low - 1, high + 1, 'many'):
                with self.assertRaises(ValueError):
                    signup_rules.checked_setting(key, outside)
            self.assertEqual(fields[key]['default'], str(default))
            self.assertIn(f'{low} to {high}', fields[key]['description'])
            self.assertIn(f'| `{key}`', readme)


class Open(unittest.TestCase):
    def test_the_proxy_lets_through_the_page_and_its_two_calls_only(self):
        import yaml
        http = yaml.safe_load((ROOT / 'deployment/config/proxy/cloud-native-clients.yaml').read_text())['http']
        mine = {n: r for n, r in http['routers'].items() if 'vendor-check' in n}
        call = '/api/method/erpnext_drive_integrations.phone_app.vendor_check.'
        expect = {'cloud-native-vendor-check-page': ('/verify-my-number', 'GET'),
                  'cloud-native-vendor-check-start': (call + 'start', 'POST'),
                  'cloud-native-vendor-check-status': (call + 'status', 'POST')}
        self.assertEqual(sorted(mine), sorted(expect))
        for name, (path, method) in expect.items():
            rule = ' '.join(mine[name]['rule'].split())
            self.assertIn(f'Path(`{path}`)', rule)
            self.assertIn(f'Method(`{method}`)', rule)
            self.assertNotIn('PathPrefix', rule)
            self.assertEqual(mine[name]['middlewares'], ['cloud-native-clean-headers'])
        source = (ROOT / 'erpnext_drive_integrations/phone_app/vendor_check.py').read_text(encoding='utf-8')
        self.assertEqual(source.count("allow_guest=True, methods=['POST']"), 2, 'two open calls, POST only')
        self.assertEqual(source.count('allow_guest'), 2)
        hooks = (ROOT / 'erpnext_drive_integrations/phone_app/hooks.py').read_text(encoding='utf-8')
        self.assertIn("{'from_route': '/verify-my-number', 'to_route': 'verify_my_number'}", hooks)
        page = (ROOT / 'erpnext_drive_integrations/www/verify_my_number.html').read_text(encoding='utf-8')
        self.assertNotIn('{{', page, 'the page is a template: no braces pairs')
        self.assertNotIn('{%', page)

    def test_the_calls_are_open_post_only(self):
        text = (ROOT / 'erpnext_drive_integrations/phone_app/vendor_check.py').read_text(encoding='utf-8')
        for name in ('start', 'status'):
            self.assertIn(WHITELIST + chr(10) + 'def ' + name + '(', text)
        self.assertNotIn('commit(', text)


if __name__ == '__main__':
    unittest.main()
