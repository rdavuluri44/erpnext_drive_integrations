"""Reports from phones (P331; owner and the MD, 21 December 2026, and the owner's agent's additions of the same day):
taken on production too, from the phone app's own people only, read only by the one reader account, kept encrypted in
two parts outside every served folder, refused for good (417) or for now (429) as the phone expects, redacted once more,
the screen part switched off by the owner alone, deleted after 14 days even without the scheduler, and every read
logged. Frappe and Redis are faked; the module's code is imported for real."""
import base64
import json
import os
import shutil
import stat
import sys
import tempfile
import types
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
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
fake.RateLimitExceededError = type('RateLimitExceededError', (fake.ValidationError,), {})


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
READER = 'reader@example.com'
ROLES = {'admin@example.com': ['System Manager', 'All', 'Guest'], READER: ['Phone Report Reader', 'All', 'Guest'],
         'other@example.com': ['Phone Report Reader', 'All', 'Guest'],
         'Administrator': ['Administrator', 'Phone Report Reader', 'System Manager']}
TYPES = {READER: 'Website User', 'visitor@example.com': 'Website User', 'other@example.com': 'Website User'}
KEYS = {READER: 'readerkey', 'other@example.com': 'otherkey'}
HEADERS = {}
fake.get_request_header = lambda name: HEADERS.get(name)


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
        if field == 'api_key':
            return KEYS.get(name)
        return TYPES.get(name, 'System User')


fake.db = Db()
fake.get_roles = lambda user: list(ROLES.get(user, ['Field Supervisor', 'All', 'Guest']))


def only_for(role):
    if role not in fake.get_roles(fake.session.user):
        raise fake.PermissionError(role)


fake.only_for = only_for
utils = types.ModuleType('frappe.utils')
utils.now_datetime = lambda: datetime(2026, 12, 21, 12, 0)
utils.add_days = lambda value, days: value + timedelta(days=days)
utils.add_to_date = lambda value, hours=0: value + timedelta(hours=hours)
utils.background_jobs = types.SimpleNamespace()
password = types.ModuleType('frappe.utils.password')
# a stand-in for Fernet: reversible, and never the plain text on disk
password.encrypt = lambda text: 'enc:' + base64.b64encode(text.encode()[::-1]).decode()
password.decrypt = lambda text: base64.b64decode(text[4:]).decode()[::-1]
password.get_encryption_key = lambda: 'site-key'
SECRETS = {'reader@example.com': 'readersecret', 'other@example.com': 'othersecret'}
# Frappe 16.69.1 keeps a hash of a user's secret: reading it back answers nothing, its own check compares
password.get_decrypted_password = lambda doctype, name, field, raise_exception=True: None
password.check_api_secret = lambda user, secret: bool(SECRETS.get(user)) and SECRETS[user] == secret
utils.password = password
limiter = types.ModuleType('frappe.rate_limiter')
limiter.rate_limit = lambda **_: (lambda f: f)
fake.utils = utils
sys.modules.update({'frappe': fake, 'frappe.utils': utils, 'frappe.utils.password': password,
                    'frappe.rate_limiter': limiter})

from erpnext_drive_integrations.custom_hr import app_settings, contract  # noqa: E402
from erpnext_drive_integrations.mobile_push import rules as push_rules, sender  # noqa: E402
from erpnext_drive_integrations.phone_app import api, test_report_reads, test_report_rules as rules, test_reports  # noqa: E402,E501

ROOT = Path(__file__).resolve().parents[1]
JPG = b'\xff\xd8\xff\xe0' + b'\0' * 100
DEFAULTS = {key: app_settings.BY_KEY[key].default for key in test_reports.SETTING_KEYS}
STORE = os.path.join(SITE, *test_reports.FOLDER)


def web(call, path=None):
    """A reader call as Frappe dispatches it: at its own path, or at the `path` given."""
    function = getattr(test_reports, call)

    def run(*args, **kwargs):
        fake.request.path = path or f'/api/method/{test_reports.MODULE}.{call}'
        return function(*args, **kwargs)
    return run


def iso(moment=None):
    return (moment or datetime.now(timezone.utc)).strftime('%Y-%m-%dT%H:%M:%S.123Z')


def body(**changes):
    """A body as the app's field note gives it: every value a string or null."""
    out = {'report_id': str(uuid.uuid4()), 'kind': 'crash', 'occurred_at': iso(), 'taken_at': iso(),
           'app_version': '0.9.0+ab12', 'app_build': '90', 'android_sdk': '35', 'device': 'Maker Model 8',
           'screen': 'MORE.ATTENDANCE', 'screen_captured': '1', 'screen_note': None,
           'screenshot': base64.b64encode(JPG).decode(), 'process_started_ms': None, 'log': 'line one\n',
           'log_cut': '0', 'exits': json.dumps([{'at': iso(), 'reason': 4, 'status': 0, 'importance': 100,
                                                  'pid': 123, 'pss_kb': 1, 'rss_kb': 2, 'description': 'crash'}])}
    out.update(changes)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(SITE, ignore_errors=True)
        os.makedirs(SITE)
        fake.cache.values.clear()
        fake.local.response = {}
        fake.session.user = 'tester@example.com'
        # a production site: no test-tier mark; the one reader and its private range named on the server
        fake.conf = {'phone_report_reader': READER, 'phone_report_reader_networks': ['100.64.0.0/10']}
        fake.request = types.SimpleNamespace(content_length=1000, headers={}, cookies={}, path='/api/method/x')
        fake.local.request_ip = '100.64.0.7'
        fake.session.data = {}
        fake.form_dict = {}
        HEADERS.clear()
        self.values = dict(DEFAULTS, test_reports_per_hour=60, test_reports_per_day=100)
        patch = mock.patch.object(app_settings, 'values', lambda *a, **k: dict(self.values))
        patch.start()
        self.addCleanup(patch.stop)

    def send(self, **changes):
        fake.request.path = '/api/method/' + test_reports.UPLOAD
        return api.upload_test_report(cmd='erpnext_drive_integrations.phone_app.api.upload_test_report', **body(**changes))

    def refused(self, code, call, *args, exc=Exception, **kwargs):
        fake.local.response = {}
        with self.assertRaises(exc):
            call(*args, **kwargs)
        self.assertEqual(fake.local.response.get('code'), code)

    def as_reader(self, user=READER, key='readerkey', secret='readersecret'):
        fake.session.user = user
        HEADERS['Authorization'] = f'token {key}:{secret}'


class WhoSends(Base):
    # plan test 1
    def test_production_takes_a_report_and_only_app_people_send(self):
        with mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': 'production'}):
            self.assertFalse(self.send()['repeated'])
        fake.session.user = 'Guest'
        self.refused('not_signed_in', self.send)
        fake.session.user = 'visitor@example.com'
        self.refused('not_allowed', self.send)
        self.as_reader()
        self.refused('not_allowed', self.send, exc=fake.PermissionError)


class Fields(Base):
    # plan test 2
    def test_the_app_field_list_is_stored_and_each_wrong_field_has_its_code(self):
        answer = self.send(process_started_ms=None, kind='request')
        self.assertEqual((answer['repeated'], answer['screen_kept']), (False, True))
        now = datetime.now(timezone.utc)
        for bad, code in (({'unknown': 'x'}, 'report_field_not_allowed'), ({'app_build': 90}, 'report_invalid'),
                          ({'report_id': 'x'}, 'report_invalid'),
                          ({'report_id': '0b7a4f8e-2c1d-1e5f-9a8b-7c6d5e4f3a2b'}, 'report_invalid'),
                          ({'kind': 'errors'}, 'report_invalid'), ({'occurred_at': 'now'}, 'report_invalid'),
                          ({'taken_at': '2026-12-21T10:00:00'}, 'report_invalid'),
                          ({'taken_at': iso(now + timedelta(hours=1))}, 'report_invalid'),
                          ({'android_sdk': '7'}, 'report_invalid'), ({'log': None}, 'report_invalid'),
                          ({'screen_captured': '0'}, 'report_invalid'),
                          ({'screen_captured': '0', 'screenshot': None, 'screen_note': 'other'}, 'report_invalid'),
                          ({'screenshot': base64.b64encode(b'<svg>').decode()}, 'screen_invalid'),
                          ({'screenshot': 'not base64!'}, 'report_invalid'),
                          ({'screenshot': base64.b64encode(JPG + b'\0' * rules.SCREEN_MAX).decode()},
                           'report_too_large'),
                          ({'log': 'x' * (rules.LOG_MAX + 1)}, 'report_too_large'),
                          ({'exits': json.dumps([{'pid': 1, 'command': 'x'}])}, 'report_field_not_allowed'),
                          ({'exits': json.dumps([{}] * 11)}, 'report_invalid'),
                          ({'exits': json.dumps([{'pid': '1'}])}, 'report_invalid')):
            with self.assertRaises(rules.ReportError, msg=bad) as caught:
                rules.check(body(**bad), now)
            self.assertEqual(caught.exception.code, code, bad)
        # every refusal for good is a 417 (ValidationError, not a 429): the phone deletes it
        self.refused('report_invalid', self.send, kind='shell')
        self.assertNotIsInstance(fake.ValidationError('x'), fake.RateLimitExceededError)
        fake.request.content_length = rules.BODY_MAX + 1
        self.refused('report_too_large', self.send)
        fake.request.content_length = 1000
        no_screen = self.send(screen_captured='0', screenshot=None, screen_note='not_open', exits=None)
        self.assertFalse(no_screen['screen_kept'])


class Limits(Base):
    # plan test 3
    def test_the_rate_limit_and_a_full_store_answer_429(self):
        self.values = dict(DEFAULTS)
        for _ in range(DEFAULTS['test_reports_per_hour']):
            self.send()
        self.refused('report_rate_limited', self.send, exc=fake.RateLimitExceededError)
        fake.cache.values.clear()
        self.values = dict(DEFAULTS, test_report_store_mb=100)
        with mock.patch.object(test_reports, 'store_bytes', lambda: 100 * 1024 * 1024):
            self.refused('report_store_full', self.send, exc=fake.RateLimitExceededError)

    # the owner's agent (21 December 2026, 12:33Z): the cap counts the bytes written (escaped, encrypted), not characters
    def test_the_store_cap_counts_the_bytes_written(self):
        log = 'ünïcödé ✓ ' * 300
        name = self.send(log=log)['name']
        written = sum(os.path.getsize(os.path.join(STORE, name, f)) for f in os.listdir(os.path.join(STORE, name)))
        self.assertGreater(written, len(log) * 2, 'escaped and encrypted: more bytes than characters')
        cap = DEFAULTS['test_report_store_mb'] * 1024 * 1024
        with mock.patch.object(test_reports, 'store_bytes', lambda: cap - written + 1):
            self.refused('report_store_full', self.send, exc=fake.RateLimitExceededError, log=log)
        with mock.patch.object(test_reports, 'store_bytes', lambda: cap - written):
            self.assertFalse(self.send(log=log)['repeated'])

    # plan test 10
    def test_only_the_newest_reports_of_a_phone_are_kept(self):
        names = [self.send()['name'] for _ in range(7)]
        self.assertEqual(sorted(os.listdir(STORE)), sorted(names[-5:]), 'the five newest, even within one second')
        self.as_reader()
        self.assertEqual([r['name'] for r in web('reports')()['reports']], names[:-6:-1], 'newest first')

    # P388 (the owner's review of #562): what a phone sent by itself at an error never costs another report its place
    def test_reports_by_itself_are_kept_apart(self):
        others = [self.send(kind=kind)['name'] for kind in ('crash', 'request', 'anr', 'native')]
        own = [self.send(kind='error')['name'] for _ in range(7)]
        self.assertEqual(sorted(os.listdir(STORE)), sorted(others + own[-5:]), 'five of its own, the crash stays')
        others += [self.send()['name'] for _ in range(3)]
        self.assertEqual(sorted(os.listdir(STORE)), sorted(others[-5:] + own[-5:]), 'the old kinds: five as before')
        many = [{'name': f'{kind}{n}', 'kind': kind, 'received_ns': n} for kind in ('crash', 'error') for n in range(12)]
        self.assertEqual(rules.over_kept(many, 99), ['crash1', 'crash0', 'error1', 'error0'], 'the ceiling, each')

    def test_reports_by_itself_have_their_own_hour_and_day(self):
        hour, day = DEFAULTS['test_reports_per_hour'], DEFAULTS['test_reports_per_day']
        self.values = dict(DEFAULTS)
        for _ in range(hour):
            self.send(kind='error')
        self.refused('report_rate_limited', self.send, exc=fake.RateLimitExceededError, kind='error')
        for kind in ('crash', 'request', 'anr', 'native', 'crash', 'request'):  # one count, as before
            self.send(kind=kind)
        self.refused('report_rate_limited', self.send, exc=fake.RateLimitExceededError)
        fake.cache.values.clear()
        self.values['test_reports_per_hour'] = 60
        for _ in range(day):
            self.send(kind='error')
        self.refused('report_rate_limited', self.send, exc=fake.RateLimitExceededError, kind='error')
        self.assertFalse(self.send()['repeated'])

    def test_reports_by_itself_give_their_place_in_a_full_store(self):
        crash = self.send()['name']
        fake.session.user = 'admin@example.com'
        old, new = (self.send(kind='error')['name'] for _ in range(2))
        cap = DEFAULTS['test_report_store_mb'] * 1024 * 1024
        real, base = test_reports.store_bytes, test_reports.store_bytes()
        spare = [0]
        with mock.patch.object(test_reports, 'store_bytes', lambda: cap - spare[0] + real() - base):
            self.refused('report_store_full', self.send, exc=fake.RateLimitExceededError, kind='error')
            self.refused('report_store_full', self.send, exc=fake.RateLimitExceededError, log='x ' * 50_000)
            self.assertEqual(sorted(os.listdir(STORE)), sorted([crash, old, new]), 'not enough: nothing goes')
            spare[0] = 50  # reports of one content differ by a few bytes
            taken = self.send()['name']
        self.assertEqual(sorted(os.listdir(STORE)), sorted([crash, new, taken]), 'the oldest of its own kind went')

    def test_a_report_gone_meanwhile_counts_nothing(self):
        kept, gone = (self.send(kind='error')['name'] for _ in range(2))
        records = test_reports.all_records()
        test_reports.remove(gone)
        with mock.patch.object(test_reports, 'all_records', lambda *_a: records):
            test_reports.make_room(1)
        self.assertEqual(os.listdir(STORE), [])


class Repeats(Base):
    # plan test 4
    def test_request_id_header_resend_and_mismatch(self):
        sent = body()
        fake.request.path = '/api/method/' + test_reports.UPLOAD
        first = api.upload_test_report(**sent)
        again = api.upload_test_report(**sent)
        self.assertEqual((again['name'], again['repeated']), (first['name'], True))
        self.refused('request_id_mismatch', api.upload_test_report, **dict(sent, log='something else'))
        HEADERS['X-Request-ID'] = str(uuid.uuid4())
        self.refused('request_id_mismatch', self.send)
        same = body()
        HEADERS['X-Request-ID'] = same['report_id'].upper()  # compared without case
        self.assertFalse(api.upload_test_report(**same)['repeated'])


class Storage(Base):
    # plan test 5
    def test_two_encrypted_parts_with_tight_modes_outside_served_folders(self):
        name = self.send(log='the plain log line\n')['name']
        place = os.path.join(STORE, name)
        self.assertEqual(sorted(os.listdir(place)), ['log.enc', 'report.json', 'screen.enc'])
        self.assertNotIn('files', os.path.relpath(place, SITE).split(os.sep))
        for file in ('log.enc', 'screen.enc'):
            raw = Path(place, file).read_bytes()
            self.assertTrue(raw.startswith(b'enc:'))
            self.assertNotIn(b'plain log line', raw)
        meta = json.loads(Path(place, 'report.json').read_text(encoding='utf-8'))
        self.assertNotIn('log', meta)
        self.assertNotIn('screenshot', meta)
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(os.stat(place).st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(place, 'log.enc')).st_mode), 0o600)


class Redaction(Base):
    # plan test 6
    def test_the_log_and_the_exit_descriptions_are_redacted_again(self):
        log = ('GET /api/method/x?sid=abc123secret&x=1\n'
               'Authorization: Bearer abcdefghijklmnop\n'
               'Cookie: sid=abc; system_user=yes\n'
               '{"password": "hunter22"}\n'
               'token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.c2lnbmF0dXJlLXZhbHVl\n'
               'open https://erp.example.com/erp-mobile-invite?itoken=zzz\n'
               'callback?code=4/0AbCdEf&state=1\n'
               'screen team.mark opened\n')
        exits = json.dumps([{'at': iso(), 'reason': 4, 'description': 'died with password=letmein1'}])
        name = self.send(log=log, exits=exits)['name']
        self.as_reader()
        read = web('report_log')(name)
        for secret in ('abc123secret', 'abcdefghijklmnop', 'system_user=yes', 'hunter22', 'eyJhbGciOiJIUzI1NiJ9',
                       'itoken=zzz', '4/0AbCdEf'):
            self.assertNotIn(secret, read['log'])
        self.assertIn('screen team.mark opened', read['log'])
        self.assertNotIn('letmein1', read['exits'][0]['description'])
        self.assertGreater(read['report']['redacted'], 5)


class FakeResponse:
    def __init__(self, content, status=200, mimetype=None):
        self.content, self.status, self.mimetype, self.headers = content, status, mimetype, {}


class Reader(Base):
    # plan test 7
    def test_only_the_reader_account_reads_and_the_list_has_no_content(self):
        name = self.send()['name']
        for who in ('tester@example.com', 'admin@example.com', 'Administrator'):
            fake.session.user = who
            for call, args in ((web('reports'), ()), (web('report_log'), (name,)),
                               (web('report_screen'), (name,)), (web('send_now'), ('tester@example.com',))):
                self.refused('not_allowed', call, *args, exc=fake.PermissionError)
        # the reader account with one more role, or as a desk account, is refused too
        self.as_reader()
        with mock.patch.dict(ROLES, {READER: ['Phone Report Reader', 'HR User', 'All', 'Guest']}):
            self.refused('not_allowed', web('reports'), exc=fake.PermissionError)
        with mock.patch.dict(TYPES, {READER: 'System User'}):
            self.refused('not_allowed', web('reports'), exc=fake.PermissionError)
        [listed] = web('reports')()['reports']
        self.assertEqual((listed['name'], listed['user']), (name, 'tester@example.com'))
        self.assertFalse({'log', 'exits', 'screenshot', 'content_hash'} & set(listed))
        self.assertEqual(web('report_log')(name)['log'], 'line one\n')
        with mock.patch.dict(sys.modules, {'werkzeug.wrappers': types.SimpleNamespace(Response=FakeResponse)}):
            picture = web('report_screen')(name)
        self.assertEqual((picture.mimetype, picture.content), ('image/jpeg', JPG))
        self.assertEqual(picture.headers['X-Content-Type-Options'], 'nosniff')
        self.assertIn('no-store', picture.headers['Cache-Control'])
        self.refused('not_found', web('report_log'), '../../etc', exc=fake.DoesNotExistError)

    # addition 3
    def test_every_read_is_logged_and_the_log_is_read_by_a_bench_command(self):
        name = self.send()['name']
        self.as_reader()
        self.assertEqual(test_reports.read_log(), [])
        web('reports')()
        web('report_log')(name)
        with mock.patch.dict(sys.modules, {'werkzeug.wrappers': types.SimpleNamespace(Response=FakeResponse)}):
            web('report_screen')(name)
        found = test_reports.read_log()
        self.assertEqual(sorted(e['part'] for e in found), ['list', 'log', 'screen'])
        self.assertEqual({e['report'] for e in found}, {name, '-'})
        self.assertEqual({(e['reader'], e['sign_in'], e['address']) for e in found},
                         {(READER, 'api_key', '100.64.0.7')})
        self.assertTrue(all(e['at'].endswith('Z') for e in found))
        # a separate append-only file outside every report folder, with no report content
        reads = os.path.join(SITE, 'private', 'test-phone-report-reads.log')
        self.assertEqual(sorted(os.listdir(os.path.join(STORE, name))), ['log.enc', 'report.json', 'screen.enc'])
        self.assertNotIn('line one', Path(reads).read_text(encoding='utf-8'))
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(os.stat(reads).st_mode), 0o600)
        # kept one year: the daily job prunes older lines, and the log outlives its report
        old = json.dumps({'at': '2025-01-01T00:00:00Z', 'reader': READER, 'report': name, 'part': 'log'})
        with open(reads, 'a', encoding='utf-8') as out:
            out.write(old + '\n')
        test_reports.clean_up()
        self.assertEqual(len(test_reports.read_log()), 3)
        test_reports.remove(name)
        self.assertEqual(len(test_reports.read_log()), 3)
        # no desk screen: no doctype holds the reports or their reads
        self.assertFalse(list(ROOT.glob('erpnext_drive_integrations/**/doctype/*report*read*')))


class ReaderAccount(Base):
    # blocking 1: which account, not what it looks like
    def test_only_the_configured_account_by_its_own_api_key(self):
        self.send()
        self.as_reader('other@example.com', 'otherkey', 'othersecret')
        self.refused('not_allowed', web('reports'), exc=fake.PermissionError)
        self.as_reader()
        self.assertEqual(len(web('reports')()['reports']), 1)
        for change in ({'Authorization': None}, {'Authorization': 'token otherkey:othersecret'},
                       {'Authorization': 'token readerkey:wrong'}, {'Authorization': 'token readerkey:'},
                       {'Authorization': 'Bearer abc'}):
            with mock.patch.dict(HEADERS, change):
                self.refused('not_allowed', web('reports'), exc=fake.PermissionError)
        fake.request.cookies = {'sid': 'a-cookie-session'}
        self.refused('not_allowed', web('reports'), exc=fake.PermissionError)
        fake.request.cookies = {}
        # a session ID in the form or the query string, with the right key and a wrong secret, or even the right one
        fake.form_dict = {'sid': 'a-session'}
        for secret in ('wrong', 'readersecret'):
            HEADERS['Authorization'] = f'token readerkey:{secret}'
            self.refused('not_allowed', web('reports'), exc=fake.PermissionError)
        fake.form_dict = {}
        fake.request.args = {'sid': 'a-session'}
        self.refused('not_allowed', web('reports'), exc=fake.PermissionError)
        fake.request.args = {}
        with mock.patch.dict(SECRETS, {READER: ''}):
            self.refused('not_allowed', web('reports'), exc=fake.PermissionError)
        self.assertEqual(len(web('reports')()['reports']), 1, 'the right key and secret pass')
        fake.session.data = {'impersonated_by': 'Administrator'}
        self.refused('not_allowed', web('reports'), exc=fake.PermissionError)
        fake.session.data = {}
        fake.conf.pop('phone_report_reader')
        self.refused('not_allowed', web('reports'), exc=fake.PermissionError)

    # the owner's agent (21 December 2026, 12:33Z): Frappe runs a method named in the form's `cmd` under any path
    # (`POST /api/method/frappe.ping`, cmd=...test_reports.reports), past the gateway's path-only deny router
    def test_only_at_the_call_s_own_path_never_by_cmd(self):
        self.send()
        self.as_reader()
        own = f'/api/method/{test_reports.MODULE}.reports'
        self.assertEqual(len(web('reports')()['reports']), 1)
        fake.form_dict = {'cmd': f'{test_reports.MODULE}.reports'}
        for path in ('/api/method/frappe.ping', '/api/method/', '/', '/api/v1/method/' + own[12:],
                     '/api/v2/method/' + own[12:], own + '/', own.upper(), f'/api/method/{test_reports.MODULE}.report_log'):
            self.refused('not_allowed', web('reports', path), exc=fake.PermissionError)
        fake.request.path = None
        self.refused('not_allowed', test_reports.reports, exc=fake.PermissionError)
        fake.request.path = own
        for call, args in (('report_log', ('x',)), ('report_screen', ('x',)), ('send_now', ('tester@example.com',))):
            self.refused('not_allowed', getattr(test_reports, call), *args, exc=fake.PermissionError)

    # blocking 2: the private network, in code
    def test_only_from_a_listed_private_range_without_public_sign_in_headers(self):
        self.as_reader()
        self.assertEqual(web('reports')(), {'reports': []})
        for address in ('203.0.113.9', '', 'not an address'):
            fake.local.request_ip = address
            self.refused('not_allowed', web('reports'), exc=fake.PermissionError)
        fake.local.request_ip = '::ffff:100.64.0.7'
        self.assertEqual(web('reports')(), {'reports': []})
        fake.request.headers = {'X-Authentik-Username': 'someone'}
        self.refused('not_allowed', web('reports'), exc=fake.PermissionError)
        fake.request.headers = {}
        for networks in (None, [], 'not a list', ['nonsense']):
            fake.conf['phone_report_reader_networks'] = networks
            self.refused('not_allowed', web('reports'), exc=fake.PermissionError)


class Bench(Base):
    # the owner's agent (21 December 2026): until a private-network way in exists, the reader works with bench
    def test_bench_reads_without_a_web_request_and_every_read_is_logged(self):
        name = self.send()['name']
        fake.session.user = 'Administrator'
        HEADERS.clear()
        fake.local.request = None
        self.addCleanup(lambda: setattr(fake.local, 'request', None))
        self.assertEqual([r['name'] for r in test_reports.bench_reports()['reports']], [name])
        self.assertEqual(test_reports.bench_report_log(name)['log'], 'line one\n')
        before = set(os.listdir(SITE))
        self.assertEqual(base64.b64decode(test_reports.bench_report_screen(name)['jpeg_base64']), JPG)
        self.assertEqual(set(os.listdir(SITE)), before, 'no file is written')
        with mock.patch.object(sender, 'configured', lambda: True), mock.patch.object(sender, 'send') as send:
            test_reports.bench_send_now('tester@example.com')
            send.assert_called_once_with(['tester@example.com'], 'test_report', include_actor=True)
        found = test_reports.read_log()
        self.assertEqual(sorted(e['part'] for e in found), ['ask:tester@example.com', 'list', 'log', 'screen'])
        self.assertEqual({(e['sign_in'], e['address']) for e in found}, {('bench', '')})
        self.assertTrue(all(e['reader'].startswith('bench') for e in found))
        # inside a web request the bench functions refuse
        fake.local.request = types.SimpleNamespace(path='/api/method/x')
        self.refused('not_allowed', test_reports.bench_reports, exc=fake.PermissionError)
        # and they are no web calls at all
        source = (ROOT / 'erpnext_drive_integrations/phone_app/test_reports.py').read_text(encoding='utf-8')
        for call in ('bench_reports', 'bench_report_log', 'bench_report_screen', 'bench_send_now'):
            self.assertNotIn(f'whitelist(methods=[\'GET\'])\ndef {call}', source)
            self.assertNotIn(f"])\ndef {call}(", source)


class ReadLogForAdmin(Base):
    # the owner's agent (21 December 2026, 12:33Z): the agreed read of the read log for the owner's admin
    def test_a_system_manager_reads_the_read_log_and_never_a_report(self):
        name = self.send(log='secret line\n')['name']
        self.as_reader()
        web('report_log')(name)
        HEADERS.clear()
        for user in ('tester@example.com', READER, 'other@example.com', 'Guest'):
            fake.session.user = user
            with self.assertRaises(fake.PermissionError):
                test_report_reads.report_reads()
        fake.session.user = 'admin@example.com'
        [read] = test_report_reads.report_reads()['reads']
        self.assertEqual((read['reader'], read['report'], read['part']), (READER, name, 'log'))
        self.assertNotIn('secret line', json.dumps(test_report_reads.report_reads()))
        # outside the reader calls' prefix (the desk reaches it), and its answers are no-store too
        self.assertFalse(f'{test_report_reads.__name__}.report_reads'.startswith(test_reports.PATHS[0]))
        response = FakeResponse(b'{}')
        test_reports.after_request(response, types.SimpleNamespace(
            path=f'/api/method/{test_report_reads.__name__}.report_reads'))
        self.assertIn('no-store', response.headers['Cache-Control'])


class Row:
    def __init__(self, role):
        self.role = role


class UserDoc:
    def __init__(self, name, roles=(), api_key=None, api_secret=None, before=None):
        self.name, self.before = name, before
        self.values = {'roles': [Row(r) for r in roles], 'api_key': api_key, 'api_secret': api_secret}

    def is_new(self):
        return self.before is None

    def get_doc_before_save(self):
        return self.before

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value):
        self.values[key] = value


class RoleGuard(Base):
    # blocking 1 (c): only an owner gives or takes the role or changes the reader's keys, and the owners hear of it
    def test_only_an_owner_gives_the_role_or_new_keys(self):
        from erpnext_drive_integrations.custom_hr import access
        plain = UserDoc('x@example.com', ['HR User'], before=UserDoc('x@example.com', ['HR User']))
        given = UserDoc('x@example.com', ['Phone Report Reader'], before=UserDoc('x@example.com'))
        new = UserDoc('y@example.com', ['Phone Report Reader'])
        rekeyed = UserDoc(READER, ['Phone Report Reader'], 'readerkey', 'new-secret',
                          before=UserDoc(READER, ['Phone Report Reader'], 'readerkey', '*****'))
        taken = UserDoc(READER, [], 'readerkey', '*****',
                        before=UserDoc(READER, ['Phone Report Reader'], 'readerkey', '*****'))
        passworded = UserDoc(READER, ['Phone Report Reader'], 'readerkey', '*****',
                             before=UserDoc(READER, ['Phone Report Reader'], 'readerkey', '*****'))
        passworded.values['new_password'] = 'a new password'
        docs = (given, new, rekeyed, taken, passworded)
        with mock.patch.object(access, 'is_owner', lambda *a: False), \
                mock.patch.object(app_settings, 'tell_owners') as told:
            test_reports.guard_reader_account(plain)
            for doc in docs:
                self.refused('owner_only', test_reports.guard_reader_account, doc, exc=fake.PermissionError)
            told.assert_not_called()
        with mock.patch.object(access, 'is_owner', lambda *a: True), \
                mock.patch.object(app_settings, 'tell_owners') as told:
            for doc in docs:
                test_reports.guard_reader_account(doc)
            self.assertEqual(told.call_count, 5)
        hooks = (ROOT / 'erpnext_drive_integrations/hooks.py').read_text(encoding='utf-8')
        self.assertIn('phone_app.test_reports.guard_reader_account', hooks)
        self.assertIn('phone_app.test_reports.guard_reader_role_row', hooks)
        self.assertEqual(hooks.count('phone_app.test_reports.refuse_reader_session'), 2, 'at sign-in and at session')

    def test_the_first_administrator_goes_without_the_role(self):
        """P403: Frappe's setup wizard gives every role there is. This one is taken away, never let through: also when it all happens
        again, with the wizard's flag or without."""
        from erpnext_drive_integrations.custom_hr import access, administrators
        everything = ['HR User', 'Phone Report Reader', 'System Manager']

        def made(roles, by='Administrator', there=(), before=None):
            doc = UserDoc('first@example.com', roles, before=before)
            fake.session.user = by
            with mock.patch.object(administrators, 'holders', lambda: list(there)):
                test_reports.guard_reader_account(doc)
            return {row.role for row in doc.get('roles')}
        flags = {}
        with mock.patch.object(access, 'is_owner', lambda *a: False), mock.patch.object(app_settings, 'tell_owners') as told, \
                mock.patch.object(fake, 'flags', flags, create=True):
            for flags['in_setup_wizard'] in (False, True):
                self.assertEqual(made(everything), {'HR User', 'System Manager'})
                for more in ({'there': ['admin@example.com']}, {'by': 'admin@example.com'}, {'by': 'x@example.com'},
                             {'before': UserDoc('first@example.com')}):
                    self.refused('owner_only', made, everything, exc=fake.PermissionError, **more)
                self.refused('owner_only', made, ['Phone Report Reader'], exc=fake.PermissionError)
            told.assert_not_called()

    def test_a_reader_role_row_on_its_own_is_the_owners_too(self):
        from erpnext_drive_integrations.custom_hr import access
        row = types.SimpleNamespace(get={'role': 'Phone Report Reader', 'parent': READER}.get)
        other = types.SimpleNamespace(get={'role': 'HR User', 'parent': READER}.get)
        with mock.patch.object(access, 'is_owner', lambda *a: False), \
                mock.patch.object(app_settings, 'tell_owners') as told:
            test_reports.guard_reader_role_row(other, 'on_trash')
            for event in ('before_insert', 'on_trash'):
                self.refused('owner_only', test_reports.guard_reader_role_row, row, event, exc=fake.PermissionError)
            told.assert_not_called()
        with mock.patch.object(access, 'is_owner', lambda *a: True), \
                mock.patch.object(app_settings, 'tell_owners') as told:
            test_reports.guard_reader_role_row(row, 'on_trash')
            told.assert_called_once()

    def test_the_reader_account_never_gets_a_session(self):
        self.refused('not_allowed', test_reports.refuse_reader_session, types.SimpleNamespace(user=READER),
                     exc=fake.AuthenticationError)
        test_reports.refuse_reader_session(types.SimpleNamespace(user='tester@example.com'))
        fake.conf.pop('phone_report_reader')
        test_reports.refuse_reader_session(types.SimpleNamespace(user=READER))


class UploadLength(Base):
    # also fix 4: the length is checked before the call runs, on the upload's path only
    def test_no_length_or_too_long_is_refused_before_the_call(self):
        for path in ('/api/method/' + test_reports.UPLOAD, '/api/v2/method/' + test_reports.UPLOAD + '/'):
            fake.request = types.SimpleNamespace(path=path, content_length=None)
            self.refused('length_required', test_reports.check_upload_size)
            fake.request.content_length = rules.BODY_MAX + 1
            self.refused('report_too_large', test_reports.check_upload_size)
            fake.request.content_length = 1000
            test_reports.check_upload_size()
        fake.request = types.SimpleNamespace(path='/api/method/frappe.ping', content_length=None)
        test_reports.check_upload_size()


class UploadPathAndBody(Base):
    """The owner's agent (21 December 2026, 19:15Z): the `cmd` form under another path skips the gateway's cap, and a
    missing or wrong length must not skip the server's: the stated length is capped, and a kept body's own bytes too."""
    URL = '/api/method/' + test_reports.UPLOAD

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(test_reports, 'count_phone', lambda *a: None)
        patch.start()
        self.addCleanup(patch.stop)

    def at(self, content_length, data):
        fake.request = types.SimpleNamespace(path=self.URL, content_length=content_length, headers={}, cookies={},
                                             get_data=lambda cache=True: data)

    def test_the_normal_upload_at_its_own_path_is_taken(self):
        self.at(1000, b'{}')
        test_reports.check_upload_size()
        self.assertFalse(api.upload_test_report(**body())['repeated'])

    def test_every_other_path_is_refused(self):
        for path in ('/api/method/frappe.ping', self.URL + '/', self.URL + '/extra',
                     '/api/v1/method/' + test_reports.UPLOAD, '/api/v2/method/' + test_reports.UPLOAD):
            fake.request.path = path
            self.refused('not_allowed', api.upload_test_report, exc=fake.PermissionError, **body())

    def test_no_length_and_an_oversize_body_is_refused(self):
        self.at(None, b'x' * (rules.BODY_MAX + 1))
        self.refused('length_required', test_reports.check_upload_size)
        self.refused('report_too_large', api.upload_test_report, **body())

    def test_a_body_longer_than_its_stated_length_is_refused(self):
        self.at(1000, b'x' * (rules.BODY_MAX + 1))
        self.refused('report_too_large', test_reports.check_upload_size)
        self.refused('report_too_large', api.upload_test_report, **body())

    def test_a_stated_length_over_the_cap_is_refused_without_reading_the_body(self):
        read = mock.Mock(return_value=b'')
        fake.request = types.SimpleNamespace(path=self.URL, content_length=rules.BODY_MAX + 1, headers={},
                                             cookies={}, get_data=read)
        self.refused('report_too_large', test_reports.check_upload_size)
        self.refused('report_too_large', api.upload_test_report, **body())
        read.assert_not_called()

class ScreensOff(Base):
    # plan test 8
    def test_the_log_stays_and_the_screen_goes(self):
        before = self.send()['name']
        self.values['phone_report_screens'] = 'no'
        answer = self.send()
        self.assertEqual((answer['screen_kept'], answer['repeated']), (False, False))
        self.assertEqual(test_reports.read_record(answer['name'])['screen_note'], rules.SERVER_OFF)
        self.assertEqual(sorted(os.listdir(os.path.join(STORE, before))), ['log.enc', 'report.json'],
                         'the stored screen went at the next upload')
        self.as_reader()
        self.refused('screens_off', web('report_screen'), before, exc=fake.PermissionError)
        self.assertEqual(web('report_log')(before)['log'], 'line one\n')


class OwnerSwitch(unittest.TestCase):
    # addition 1
    def test_the_screen_switch_is_the_owners_alone_and_logged(self):
        setting = app_settings.BY_KEY['phone_report_screens']
        self.assertEqual((setting.kind, setting.default, setting.owner_only, setting.phone), ('yes_no', 'yes', True, False))
        self.assertIn('phone_report_screens', app_settings.OWNER_ONLY)
        self.assertEqual(app_settings.validate({'phone_report_screens': 'no'}, owner=True)['phone_report_screens'], 'no')
        for stored, previous in (({'phone_report_screens': 'yes'}, {'phone_report_screens': 'no'}),
                                 ({'phone_report_screens': 'no'}, {'phone_report_screens': 'yes'})):
            with self.assertRaises(app_settings.SettingError) as refused:
                app_settings.validate(stored, previous, owner=False)
            self.assertEqual(refused.exception.code, 'owner_only', 'an admin cannot turn it back on')
        # a value written around the page is held at the newest settings version
        values = {'phone_report_screens': 'yes'}
        self.assertEqual(app_settings.held_back(values, {'phone_report_screens': 'no'}), ['phone_report_screens'])
        self.assertEqual(values['phone_report_screens'], 'no')
        # who, when, old and new value: Frappe's version history on the page, at the owner's field level
        doc = json.loads((ROOT / 'erpnext_drive_integrations/custom_hr/doctype/phone_app_settings/'
                                 'phone_app_settings.json').read_text(encoding='utf-8'))
        [field] = [f for f in doc['fields'] if f['fieldname'] == 'phone_report_screens']
        self.assertEqual((field['default'], field['permlevel']), ('yes', 1))
        self.assertTrue(doc['track_changes'])


class CleanUp(Base):
    def _age(self, name, days):
        path = os.path.join(STORE, name, 'report.json')
        record = json.loads(Path(path).read_text(encoding='utf-8'))
        record['received_at'] = (datetime.now(timezone.utc) - timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%SZ')
        Path(path).write_text(json.dumps(record), encoding='utf-8')

    # plan test 9
    def test_old_reports_and_unfinished_writes_go_even_without_the_scheduler(self):
        old = self.send()['name']
        self._age(old, 15)
        new = self.send()['name']
        self.assertEqual(sorted(os.listdir(STORE)), [new], 'the upload expired the old one itself')
        self._age(new, 15)
        self.as_reader()
        self.assertEqual(web('reports')()['reports'], [], 'a reader call expires too')
        self.refused('not_found', web('report_log'), new, exc=fake.DoesNotExistError)
        fake.session.user = 'tester@example.com'
        kept = self.send()['name']
        self._age(kept, 13)
        unfinished = os.path.join(STORE, '.tmp-tr-' + '1' * 32)
        os.mkdir(unfinished)
        os.utime(unfinished, (0, 0))
        self.assertEqual(test_reports.clean_up(), 1)
        self.assertEqual(os.listdir(STORE), [kept])
        self.assertEqual(rules.KEEP_DAYS, 14)


class SendNow(Base):
    # plan test 11
    def test_one_content_free_normal_message_reader_only_once_a_minute(self):
        self.as_reader()
        with mock.patch.object(sender, 'configured', lambda: True), mock.patch.object(sender, 'send') as send:
            self.assertEqual(web('send_now')('tester@example.com'), {'ok': True, 'phones': 1})
            send.assert_called_once_with(['tester@example.com'], 'test_report', include_actor=True)
            self.refused('too_soon', web('send_now'), 'tester@example.com')
            self.refused('no_phone', web('send_now'), 'admin@example.com')
            self.assertEqual(send.call_count, 1)
        message = push_rules.message('t' * 120, push_rules.TEST_REPORT)['message']
        self.assertEqual(message['data'], {'v': '2', 'kind': 'test_report'})
        self.assertEqual(message['android']['priority'], 'NORMAL')
        self.assertNotIn('collapse_key', message['android'])


class ContractAndSettings(unittest.TestCase):
    # plan test 12
    def test_the_contract_is_renewed_and_every_setting_has_a_default_and_range(self):
        self.assertEqual(contract.compute(), contract.FINGERPRINT)
        self.assertNotIn('phone_app/test_reports.py', contract.MODULES)
        expected = {'test_reports_per_hour': (6, 1, 60), 'test_reports_per_day': (20, 1, 100),
                    'test_reports_kept_per_phone': (5, 1, 10), 'test_report_store_mb': (1024, 100, 4096)}
        for key, (default, low, high) in expected.items():
            setting = app_settings.BY_KEY[key]
            self.assertEqual((setting.default, setting.low, setting.high, setting.phone), (default, low, high, False))
        self.assertEqual(set(expected) | {'phone_report_screens'}, set(test_reports.SETTING_KEYS))
        self.assertLessEqual(app_settings.BY_KEY['test_reports_kept_per_phone'].high, rules.KEPT_CEILING)
        self.assertLessEqual(app_settings.BY_KEY['test_report_store_mb'].high, rules.STORE_CEILING_MB)

    # addition 4 and the owner's agent's deny rule (21 December 2026): the reader calls' paths (/api/method/, v1, v2)
    # are refused on the public ERP host (the `cmd` form is refused in the code: ReaderAccount); the rule opens
    # nothing. The upload goes the bearer route with a body cap at the gateway (owner's agent, 12:33Z).
    def test_the_public_host_denies_the_reader_calls_and_keeps_the_upload(self):
        import re

        import yaml
        found = []
        for path in sorted((ROOT / 'deployment').rglob('*.y*ml')):
            http = (yaml.safe_load(path.read_text(encoding='utf-8')) or {}).get('http') or {}
            for name, router in (http.get('routers') or {}).items():
                if isinstance(router, dict) and 'rule' in router:
                    found.append((path.name, name, router, http.get('middlewares') or {}))
        mine = [(f, n, r, m) for f, n, r, m in found if 'test_reports' in r['rule'] or 'upload_test_report' in r['rule']]
        self.assertEqual([(f, n) for f, n, _, _ in mine],
                         [('cloud-native-clients.yaml', 'cloud-native-phone-report-reader-denied'),
                          ('cloud-native-clients.yaml', 'cloud-native-phone-report-upload')])
        _, _, deny, middlewares = mine[0]
        _, _, upload_route, _ = mine[1]
        self.assertEqual(middlewares['cloud-native-report-upload-size'], {'buffering': {'maxRequestBodyBytes': 3145728}})
        self.assertLess(rules.BODY_MAX, 3145728)
        self.assertEqual(upload_route['middlewares'],
                         ['cloud-native-report-upload-size', 'cloud-native-clean-headers', 'cloud-native-auth'])
        self.assertEqual(re.findall(r'Path\(`([^`]+)`\)', upload_route['rule']),
                         [f'/api/{v}method/{test_reports.UPLOAD}' for v in ('', 'v1/', 'v2/')])
        self.assertIn('HeaderRegexp(`Authorization`, `(?i)^Bearer', upload_route['rule'])
        self.assertEqual(deny['service'], 'noop@internal', 'no backend: nothing is served')
        self.assertEqual(deny['middlewares'], ['cloud-native-refused'])
        self.assertEqual(middlewares['cloud-native-refused'], {'ipAllowList': {'sourceRange': ['127.0.0.1/32']}})
        erp = [r.get('priority', len(r['rule'])) for f, n, r, m in found
               if 'erp.example.com' in r['rule'] and 'https' in (r.get('entryPoints') or []) and r is not deny]
        self.assertGreater(deny['priority'], max(erp), 'decided before any other route of the host (no priority: its length)')
        prefixes = re.findall(r'PathPrefix\(`([^`]+)`\)', deny['rule'])
        self.assertEqual(prefixes, [f'/api/{v}method/erpnext_drive_integrations.phone_app.test_reports.'
                                    for v in ('', 'v1/', 'v2/')])
        self.assertTrue(deny['rule'].startswith('Host(`erp.example.com`) && ('))
        self.assertNotIn('Method(', deny['rule'])
        for call in ('reports', 'report_log', 'report_screen', 'send_now', 'bench_reports'):
            for form in ('/api/method/', '/api/v1/method/', '/api/v2/method/'):
                path = f'{form}erpnext_drive_integrations.phone_app.test_reports.{call}'
                self.assertTrue(any(path.startswith(p) for p in prefixes), path)
        upload = '/api/method/' + test_reports.UPLOAD
        self.assertFalse(any(upload.startswith(p) for p in prefixes), 'the upload is not denied')
        bearer = next(r for f, n, r, m in found if n == 'cloud-native-bearer')
        self.assertIn('PathPrefix(`/api/`)', bearer['rule'])
        self.assertGreater(deny['priority'], bearer['priority'])
        self.assertGreater(upload_route['priority'], bearer['priority'], 'the capped route is taken first')
        self.assertEqual(upload_route['service'], bearer['service'])

    def test_every_answer_of_these_calls_is_no_store_and_nosniff(self):
        for path in ('/api/method/erpnext_drive_integrations.phone_app.api.upload_test_report',
                     '/api/method/erpnext_drive_integrations.phone_app.test_reports.report_log'):
            response = FakeResponse(b'{}')
            test_reports.after_request(response, types.SimpleNamespace(path=path))
            self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
        other = FakeResponse(b'{}')
        test_reports.after_request(other, types.SimpleNamespace(path='/api/method/frappe.auth.get_logged_user'))
        self.assertEqual(other.headers, {})


def tearDownModule():
    shutil.rmtree(SITE, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
