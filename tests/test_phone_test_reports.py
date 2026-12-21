"""Test reports from test phones (P331; owner and the MD, 21 December 2026): only the marked test site takes them (both
locks), only signed-in app accounts send, only the admin reads, the caps and the per-phone limits hold, the log is
redacted once more, a report lives outside every served folder, "send now" queues one content-free `test_report`
message at normal priority, and the clean-up deletes old reports. Frappe and Redis are faked; the module's code is
imported for real."""
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='tester@example.com')
fake.local = types.SimpleNamespace(response={})
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
for _name in ('ValidationError', 'AuthenticationError', 'PermissionError', 'DoesNotExistError',
              'DuplicateEntryError', 'UniqueValidationError'):
    setattr(fake, _name, type(_name, (Exception,), {}))


def throw(message, exc=None):
    raise (exc or fake.ValidationError)(message)


fake.throw = throw
fake.log_error = lambda *a, **k: None
SITE = tempfile.mkdtemp(prefix='p331-site-')
fake.get_site_path = lambda *parts: os.path.join(SITE, *parts)


class Cache:
    def __init__(self):
        self.values = {}

    def make_key(self, key):
        return 'site|' + key

    def pipeline(self):
        cache, steps = self, []

        class Pipe:
            def incrby(self, name, amount):
                steps.append(name)

            def expire(self, name, seconds):
                pass

            def execute(self):
                name = steps[0]
                cache.values[name] = cache.values.get(name, 0) + 1
                return [cache.values[name]]
        return Pipe()

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.values:
            return False
        self.values[key] = value
        return True


fake.cache = Cache()


class Db:
    devices = {'tester@example.com': 1}
    users = {'tester@example.com', 'admin@example.com'}

    def exists(self, doctype, filters=None):
        if doctype == 'User':
            return filters['name'] in self.users
        return False

    def count(self, doctype, filters):
        return self.devices.get(filters['user'], 0)

    def get_value(self, doctype, name, field):
        return 'System User'


fake.db = Db()
fake.get_roles = lambda user: {'admin@example.com': ['System Manager']}.get(user, ['Field Supervisor'])
utils = types.ModuleType('frappe.utils')
utils.now_datetime = lambda: datetime(2026, 12, 21, 12, 0)
utils.add_days = lambda value, days: value + timedelta(days=days)
utils.add_to_date = lambda value, hours=0: value + timedelta(hours=hours)
utils.background_jobs = types.SimpleNamespace()
limiter = types.ModuleType('frappe.rate_limiter')
limiter.rate_limit = lambda **_: (lambda f: f)
fake.utils = utils
sys.modules.update({'frappe': fake, 'frappe.utils': utils, 'frappe.rate_limiter': limiter})

from erpnext_drive_integrations.custom_hr import app_settings, contract  # noqa: E402
from erpnext_drive_integrations.mobile_push import rules as push_rules, sender  # noqa: E402
from erpnext_drive_integrations.phone_app import test_report_rules as rules, test_reports  # noqa: E402

PNG = b'\x89PNG\r\n\x1a\n' + b'\0' * 100
JPG = b'\xff\xd8\xff\xe0' + b'\0' * 100
DEFAULTS = {key: app_settings.BY_KEY[key].default for key in test_reports.SETTING_KEYS}


def meta(**changes):
    out = {'report_id': '0b7a4f8e-2c1d-4e5f-9a8b-7c6d5e4f3a2b', 'reason': 'error', 'app_version': '0.9.0+ab12',
           'app_build': 90, 'android_sdk': 34, 'device': 'Pixel 8', 'screen': 'team.mark',
           'device_time': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    out.update(changes)
    return out


class Part:
    def __init__(self, raw):
        self.stream = io.BytesIO(raw)


class Files:
    def __init__(self, logs, screens):
        self.parts = {'log': [Part(r) for r in logs], 'screen': [Part(r) for r in screens]}

    def getlist(self, key):
        return self.parts.get(key, [])


class Base(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(SITE, ignore_errors=True)
        os.makedirs(SITE)
        fake.cache.values.clear()
        fake.local.response = {}
        fake.session.user = 'tester@example.com'
        fake.conf = {'cloud_test_copy': True}
        # roomy per-phone counts here; the cap's own test uses the defaults
        self.values = dict(DEFAULTS, test_reports_per_hour=60, test_reports_per_day=500)
        patches = [mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': 'test'}),
                   mock.patch.object(app_settings, 'values', lambda *a, **k: dict(self.values))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def send(self, logs=(b'line one\n',), screens=(), **changes):
        fake.request = types.SimpleNamespace(files=Files(list(logs), list(screens)))
        return test_reports.upload(json.dumps(meta(**changes)))

    def refused(self, code, call, *args, **kwargs):
        fake.local.response = {}
        with self.assertRaises(Exception):
            call(*args, **kwargs)
        self.assertEqual(fake.local.response.get('code'), code)


class TierLocks(Base):
    def test_production_refuses_every_call_before_looking_at_the_caller(self):
        for env, conf in (({'CLOUD_DEPLOYMENT_TIER': 'production'}, {'cloud_test_copy': True}),
                          ({'CLOUD_DEPLOYMENT_TIER': 'test'}, {}),
                          ({'CLOUD_DEPLOYMENT_TIER': 'test'}, {'cloud_test_copy': 'yes'}),
                          ({}, {'cloud_test_copy': True})):
            with mock.patch.dict(os.environ, env, clear=True):
                fake.conf = conf
                fake.session.user = 'Guest'
                self.refused('test_site_only', self.send)
                fake.session.user = 'admin@example.com'
                self.refused('test_site_only', test_reports.reports)
                self.refused('test_site_only', test_reports.report, 'tr-' + '0' * 32)
                self.refused('test_site_only', test_reports.report_file, 'tr-' + '0' * 32, 'log.txt')
                self.refused('test_site_only', test_reports.send_now, 'tester@example.com')
        self.assertFalse(os.path.exists(os.path.join(SITE, *test_reports.FOLDER)), 'nothing was written')

    def test_a_guest_and_a_website_account_are_refused(self):
        fake.session.user = 'Guest'
        self.refused('not_signed_in', self.send)
        fake.session.user = 'visitor@example.com'
        with mock.patch.object(fake.db, 'get_value', lambda *a: 'Website User'):
            self.refused('not_allowed', self.send)


class Upload(Base):
    def test_a_report_is_kept_outside_every_served_folder_and_only_the_admin_reads_it(self):
        answer = self.send(screens=[PNG, JPG], screen_state='captured')
        self.assertFalse(answer['repeated'])
        name = answer['name']
        place = os.path.join(SITE, 'private', 'test-phone-report', name)
        self.assertTrue(os.path.isdir(place))
        self.assertEqual(sorted(os.listdir(place)), ['log.txt', 'report.json', 'screen-1.png', 'screen-2.jpg'])
        self.assertNotIn('files', os.path.relpath(place, SITE).split(os.sep))
        # the tester (not an admin) reads nothing
        for call, args in ((test_reports.reports, ()), (test_reports.report, (name,)),
                           (test_reports.report_file, (name, 'log.txt')), (test_reports.send_now,
                                                                            ('tester@example.com',))):
            self.refused('not_allowed', call, *args)
        fake.session.user = 'admin@example.com'
        listed = test_reports.reports()['reports']
        self.assertEqual([r['name'] for r in listed], [name])
        self.assertEqual(listed[0]['user'], 'tester@example.com')
        self.assertEqual(listed[0]['screens'], ['screen-1.png', 'screen-2.jpg'])
        self.assertNotIn('log', listed[0])
        full = test_reports.report(name)
        self.assertEqual(full['log'], 'line one\n')
        self.assertEqual(full['report']['reason'], 'error')
        self.assertNotIn('content_hash', full['report'])
        with mock.patch.dict(sys.modules, {'werkzeug.wrappers': types.SimpleNamespace(Response=FakeResponse)}):
            picture = test_reports.report_file(name, 'screen-1.png')
        self.assertEqual(picture.mimetype, 'image/png')
        self.assertEqual(picture.headers['X-Content-Type-Options'], 'nosniff')
        self.assertIn('no-store', picture.headers['Cache-Control'])
        for bad in ('../report.json', 'report.json', 'screen-3.png', None):
            self.refused('not_found', test_reports.report_file, name, bad)
        self.refused('not_found', test_reports.report_file, '../../etc', 'log.txt')

    def test_a_resend_is_answered_once_and_another_content_under_the_same_id_is_refused(self):
        first = self.send()
        again = self.send()
        self.assertEqual((again['name'], again['repeated']), (first['name'], True))
        self.refused('request_id_mismatch', self.send, logs=[b'something else'])

    def test_only_the_newest_reports_of_a_phone_are_kept(self):
        names = []
        for number in range(7):
            names.append(self.send(report_id=f'0b7a4f8e-2c1d-4e5f-9a8b-7c6d5e4f3a{number:02d}')['name'])
        kept = sorted(n for n in os.listdir(os.path.join(SITE, *test_reports.FOLDER)))
        self.assertEqual(kept, sorted(names[-5:]), 'the five newest, even within one second')
        fake.session.user = 'admin@example.com'
        self.assertEqual([r['name'] for r in test_reports.reports()['reports']], names[:-6:-1], 'newest first')
        self.assertEqual(DEFAULTS['test_reports_kept_per_phone'], 5)

    def test_the_hourly_cap_stops_a_crash_loop(self):
        self.values = dict(DEFAULTS)
        for number in range(DEFAULTS['test_reports_per_hour']):
            self.send(report_id=f'0b7a4f8e-2c1d-4e5f-9a8b-7c6d5e4f3a{number:02d}')
        self.refused('report_rate_limited', self.send, report_id='0b7a4f8e-2c1d-4e5f-9a8b-7c6d5e4f3aff')

    def test_size_caps(self):
        self.refused('report_too_large', self.send, logs=[b'x' * (2048 * 1024 + 1)])
        self.refused('report_too_large', self.send, screens=[PNG + b'\0' * (1024 * 1024)])
        self.refused('report_too_large', self.send, screens=[PNG] * 6)
        self.refused('screen_invalid', self.send, screens=[b'<svg onload=alert(1)>'])
        self.refused('report_invalid', self.send, logs=[])
        self.refused('report_invalid', self.send, logs=[b'a', b'b'])
        self.values.update(test_report_total_kb=512, test_report_screen_kb=4096)
        self.refused('report_too_large', self.send, screens=[PNG + b'\0' * (300 * 1024)] * 2)

    def test_a_screen_not_captured_here_is_accepted_without_pictures(self):
        name = self.send(screen_state='not_captured')['name']
        self.assertEqual(test_reports.read_record(name)['screen_state'], 'not_captured')
        self.refused('report_invalid', self.send, screens=[PNG], screen_state='not_captured',
                     report_id='0b7a4f8e-2c1d-4e5f-9a8b-7c6d5e4f3a99')

    def test_the_log_is_redacted_again_on_the_server(self):
        log = ('GET /api/method/x?sid=abc123secret&x=1\n'
               'Authorization: Bearer abcdefghijklmnop\n'
               'Cookie: sid=abc; system_user=yes\n'
               '{"password": "hunter22"}\n'
               'token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.c2lnbmF0dXJlLXZhbHVl\n'
               'open https://erp.example.com/erp-mobile-invite?itoken=zzz\n'
               'callback?code=4/0AbCdEf&state=1\n'
               'screen team.mark opened\n').encode()
        name = self.send(logs=[log])['name']
        fake.session.user = 'admin@example.com'
        kept = test_reports.report(name)['log']
        for secret in ('abc123secret', 'abcdefghijklmnop', 'system_user=yes', 'hunter22', 'eyJhbGciOiJIUzI1NiJ9',
                       'itoken=zzz', '4/0AbCdEf'):
            self.assertNotIn(secret, kept)
        self.assertIn('screen team.mark opened', kept)
        self.assertGreater(test_reports.read_record(name)['redacted'], 5)

    def test_meta_fields_are_checked(self):
        now = datetime.now(timezone.utc)
        for bad in ({'reason': 'shell'}, {'report_id': 'x'}, {'app_version': 'a b'}, {'device_time': 'now'},
                    {'device_time': '2026-12-21T10:00:00'}, {'android_sdk': '34'}, {'screen_state': 'all'}):
            with self.assertRaises(rules.ReportError) as caught:
                rules.check_meta(meta(**bad), now)
            self.assertEqual(caught.exception.code, 'report_invalid', bad)
        with self.assertRaises(rules.ReportError) as caught:
            rules.check_meta(meta(command='settings'), now)
        self.assertEqual(caught.exception.code, 'report_field_not_allowed')


class FakeResponse:
    def __init__(self, content, status=200, mimetype=None):
        self.content, self.status, self.mimetype, self.headers = content, status, mimetype, {}


class SendNow(Base):
    def setUp(self):
        super().setUp()
        fake.session.user = 'admin@example.com'

    def test_it_queues_one_content_free_message_of_its_own_kind(self):
        with mock.patch.object(sender, 'configured', lambda: True), mock.patch.object(sender, 'send') as send:
            self.assertEqual(test_reports.send_now('tester@example.com'), {'ok': True, 'phones': 1})
            send.assert_called_once_with(['tester@example.com'], 'test_report', include_actor=True)
            self.refused('too_soon', test_reports.send_now, 'tester@example.com')
            self.assertEqual(send.call_count, 1)
        message = push_rules.message('t' * 120, push_rules.TEST_REPORT)['message']
        self.assertEqual(message['data'], {'v': '2', 'kind': 'test_report'})
        self.assertEqual(message['android']['priority'], 'NORMAL')

    def test_it_refuses_without_a_phone_a_person_or_push(self):
        with mock.patch.object(sender, 'configured', lambda: True), mock.patch.object(sender, 'send') as send:
            self.refused('no_phone', test_reports.send_now, 'admin@example.com')
            self.refused('not_found', test_reports.send_now, 'nobody@example.com')
            fake.conf['cloud_features'] = {'mobile_push': False}
            self.refused('push_off', test_reports.send_now, 'tester@example.com')
            send.assert_not_called()
        fake.conf.pop('cloud_features')
        with mock.patch.object(sender, 'configured', lambda: False):
            self.refused('push_off', test_reports.send_now, 'tester@example.com')

    def test_the_contract_is_unchanged(self):
        # Test-only calls stay outside the app contract (custom_hr/contract.py); the new kind is a value, not code.
        self.assertEqual(contract.compute(), contract.FINGERPRINT)
        self.assertNotIn('phone_app/test_reports.py', contract.MODULES)


class Headers(unittest.TestCase):
    def test_every_answer_of_these_calls_is_no_store_and_nosniff(self):
        response = FakeResponse(b'{}')
        test_reports.after_request(response, types.SimpleNamespace(
            path='/api/method/erpnext_drive_integrations.phone_app.test_reports.upload'))
        self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
        self.assertIn('no-store', response.headers['Cache-Control'])
        other = FakeResponse(b'{}')
        test_reports.after_request(other, types.SimpleNamespace(path='/api/method/frappe.auth.get_logged_user'))
        self.assertEqual(other.headers, {})


class CleanUp(Base):
    def test_old_reports_and_unfinished_writes_go_and_a_production_site_keeps_none(self):
        old = self.send()['name']
        path = os.path.join(SITE, *test_reports.FOLDER, old, 'report.json')
        with open(path, encoding='utf-8') as stored:
            record = json.load(stored)
        record['received_at'] = (datetime.now(timezone.utc) - timedelta(days=15)).strftime('%Y-%m-%dT%H:%M:%SZ')
        with open(path, 'w', encoding='utf-8') as out:
            json.dump(record, out)
        new = self.send(report_id='0b7a4f8e-2c1d-4e5f-9a8b-7c6d5e4f3a11')['name']
        unfinished = os.path.join(SITE, *test_reports.FOLDER, '.tmp-tr-' + '1' * 32)
        os.mkdir(unfinished)
        os.utime(unfinished, (0, 0))
        self.assertEqual(test_reports.clean_up(), 2)
        self.assertEqual(os.listdir(os.path.join(SITE, *test_reports.FOLDER)), [new])
        with mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': 'production'}):
            self.assertEqual(test_reports.clean_up(), 1)
        self.assertEqual(os.listdir(os.path.join(SITE, *test_reports.FOLDER)), [])


class Settings(unittest.TestCase):
    def test_every_setting_has_a_default_and_a_range_and_stays_on_the_server(self):
        expected = {'test_report_keep_days': (14, 1, 30), 'test_reports_kept_per_phone': (5, 1, 20),
                    'test_report_log_kb': (2048, 64, 2048), 'test_report_screen_kb': (1024, 64, 4096),
                    'test_report_screens_max': (5, 0, 10), 'test_report_total_kb': (8192, 512, 16384),
                    'test_reports_per_hour': (6, 1, 60), 'test_reports_per_day': (30, 1, 500)}
        for key, (default, low, high) in expected.items():
            setting = app_settings.BY_KEY[key]
            self.assertEqual((setting.default, setting.low, setting.high, setting.phone), (default, low, high, False))
        self.assertEqual(set(expected), set(test_reports.SETTING_KEYS))
        self.assertLessEqual(app_settings.BY_KEY['test_report_log_kb'].high, rules.LOG_CEILING_KB)
        self.assertLessEqual(app_settings.BY_KEY['test_report_keep_days'].high, rules.KEEP_CEILING_DAYS)


def tearDownModule():
    shutil.rmtree(SITE, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
