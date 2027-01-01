"""Taking a report of "Report error" (docs/guides/report-error.md): who, what, once or twice, how many, and the picture and the log.

The real calls, rules, service and files in a folder of their own; the store of the cases, not decided yet, is one in memory.
Written with AI assistance (Claude).
"""
import base64
import contextlib
import datetime
import hashlib
import importlib
import json
import os
import re
import struct
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
APP = 'erpnext_drive_integrations'
NOW = datetime.datetime(2027, 1, 1, 10, 15)
FIRST, SECOND = 'first@example.com', 'second@example.com'
SETTINGS = {'error_reports_per_hour': 6, 'error_reports_per_day': 20, 'error_report_parts_days': 14, 'error_report_store_mb': 1024}
REPORT = {'v': 1, 'client': 'windows', 'name': 'wc-1', 'version': '0.10.0', 'kind': 'page_not_open', 'page': 'desk.mail', 'code': 'NO_ANSWER',
          'message': 'Mail did not open.', 'ago_s': 60}


def png(width=40, height=30):
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', width, height) + b'\x08\x02\x00\x00\x00' + b'x' * 50


class Memory:
    """What a store of the cases has to do, in memory."""
    ready = True

    def __init__(self):
        self.cases, self.reports = [], {}

    def of_report(self, report_id):
        found = self.reports.get(report_id)
        return {**found[0], 'came_at': found[1], 'joined': found[2]} if found else None

    def joinable(self, person, page, code, since):
        return next((c for c in self.cases if (c['person'], c['page'], c['code'], c['state']) == (person, page, code, 'open') and c['opened_at'] >= since), None)

    def open(self, report, person, now):
        case = {'case': f"{report['letter']}-{1041 + len(self.cases)}", 'state': 'open', 'person': person, 'page': report['page'], 'code': report['code'], 'opened_at': now}
        self.cases.append(case)
        self.reports[report['id']] = (case, now, False)
        return case

    def join(self, case, report, now):
        self.reports[report['id']] = (case, now, True)
        return case


class Base(unittest.TestCase):
    def setUp(self):
        self.at, self.counts, self.settings, self.ids = NOW, {}, dict(SETTINGS), 0
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.place = place.name
        names = ('frappe', 'frappe.utils', 'frappe.rate_limiter', 'frappe.utils.password', 'frappe.utils.synchronization', 'frappe.utils.file_lock')
        f, utils, limiter, password, synchronization, file_lock = modules = [types.ModuleType(n) for n in names]
        f.conf, f.local, f.session = {}, types.SimpleNamespace(response={}), types.SimpleNamespace(user=FIRST)
        f.commits = []
        f.db = types.SimpleNamespace(commit=lambda: f.commits.append(len(self.held)))
        f.whitelist = lambda **kw: lambda fn: setattr(fn, 'how', kw) or fn
        f.get_site_path = lambda *parts: os.path.join(self.place, *parts)
        f.cache = types.SimpleNamespace(make_key=lambda k: k, expire=lambda *_: None, incr=lambda k: self.counts.__setitem__(k, self.counts.get(k, 0) + 1) or self.counts[k])
        f.utils = utils
        utils.now_datetime, utils.get_fullname = lambda: self.at, lambda user: {FIRST: 'First Person', SECOND: 'Second Person'}[user]
        limiter.rate_limit = lambda **kw: lambda fn: setattr(fn, 'most', kw) or fn
        password.encrypt, password.decrypt = lambda t: 'sealed:' + t[::-1], lambda t: t.removeprefix('sealed:')[::-1]
        file_lock.LockTimeoutError = type('LockTimeoutError', (Exception,), {})
        self.held, self.locks = [], {}

        @contextlib.contextmanager
        def filelock(name, timeout):
            lock = self.locks.setdefault(name, threading.Lock())
            if not lock.acquire(timeout=self.wait if hasattr(self, 'wait') else timeout):
                raise file_lock.LockTimeoutError
            self.held.append(name)
            try:
                yield
            finally:
                self.held.remove(name)
                lock.release()
        synchronization.filelock = filelock
        settings = types.ModuleType('app_settings')
        settings.value = lambda key: self.settings[key]
        patch = mock.patch.dict(sys.modules, {**dict(zip(names, modules)), f'{APP}.custom_hr.app_settings': settings})
        patch.start()
        self.addCleanup(patch.stop)
        for name in [n for n in sys.modules if n.startswith((f'{APP}.error_reports', f'{APP}.fault_logs'))]:
            del sys.modules[name]
        import erpnext_drive_integrations.custom_hr as custom_hr
        other = mock.patch.object(custom_hr, 'app_settings', settings, create=True)
        other.start()
        self.addCleanup(other.stop)
        load = lambda name: importlib.import_module(f'{APP}.{name}')
        self.frappe, self.rules, self.cases, self.files, self.service, self.api = f, *(load(f'error_reports.{n}') for n in ('rules', 'cases', 'files', 'service', 'api'))
        self.store = Memory()
        self.cases.store = lambda: self.store
        # The ticket's own check is tried in test_fault_logs; here: this ticket is Dev's, on this thin client.
        load('fault_logs.service')._by_ticket = lambda found, ticket: (('thinclient-1', SECOND) if (found.get('client'), found.get('name'), ticket) == ('thin', 'thinclient-1', 'good') else (None, None))

    def call(self, name, user=FIRST, /, **body):
        raw = json.dumps(body).encode()
        self.frappe.session.user = user
        self.frappe.request = types.SimpleNamespace(content_length=len(raw), get_data=lambda: raw)
        self.frappe.local.response = {}
        said = getattr(self.api, name)()
        self.status = self.frappe.local.response.get('http_status_code', 200)
        return said

    def text(self, **changes):
        self.ids += 1
        return json.dumps({k: v for k, v in {**REPORT, 'id': f'{self.ids:032x}', **changes}.items() if v is not None})

    def send(self, user=FIRST, ticket=None, **changes):
        return self.call('open', user, report=self.text(**changes), **({'ticket': ticket} if ticket is not None else {}))

    def refused(self, said, code, status):
        self.assertEqual((said['ok'], said['code'], self.status), (False, code, status))

    def part(self, raw, kind='picture', report_id=f'{1:032x}', user=FIRST, **more):
        return self.call('attach', user, **{'id': report_id, 'part': kind, 'sha256': hashlib.sha256(raw).hexdigest(), 'data': base64.b64encode(raw).decode(), **more})


class Switch(Base):
    def test_without_a_store_nothing_is_offered_and_nothing_taken(self):
        self.store = self.cases.Cases()
        self.assertEqual(self.call('offer', 'Guest'), {'ok': True, 'on': False, 'sms': False})
        self.refused(self.send(), 'off', 404)
        self.refused(self.part(png()), 'off', 404)

    def test_switched_off(self):
        self.assertTrue(self.call('offer', 'Guest')['on'])
        self.frappe.conf = {'cloud_features': {'error_reports': False}}
        self.assertFalse(self.call('offer', 'Guest')['on'])
        self.refused(self.send(), 'off', 404)


class Who(Base):
    def test_the_person_of_the_session_and_the_letter_of_the_client(self):
        self.assertEqual(self.send(), {'ok': True, 'case': 'W-1041', 'state': 'open', 'joined': False})
        self.assertEqual(self.store.cases[0]['person'], FIRST)
        self.assertEqual(self.send(client='desk', name=None, page='desk.chat')['case'], 'D-1042')

    def test_nobody_signed_in(self):
        self.refused(self.send('Guest'), 'not_known', 403)
        self.assertEqual(self.store.cases, [])

    def test_a_thin_client_by_its_ticket_only(self):
        self.assertEqual(self.send('Guest', 'good', client='thin', name='thinclient-1')['case'], 'T-1041')
        self.assertEqual(self.store.cases[0]['person'], SECOND)
        for user, ticket, name in (('Guest', 'bad', 'thinclient-1'), ('Guest', 'good', 'thinclient-2'), (FIRST, 'bad', 'thinclient-1'), (FIRST, None, 'thinclient-1'), (FIRST, 7, 'thinclient-1')):
            self.refused(self.send(user, ticket, client='thin', name=name), 'not_known', 403)
        self.assertEqual(len(self.store.cases), 1)


class Form(Base):
    def test_the_sentence_is_covered_once_more(self):
        said = []
        real = self.store.open
        self.store.open = lambda report, *a: said.append(report['message']) or real(report, *a)
        self.send(message='First Person has no place, password=hunter22.')
        self.assertEqual(said, ['▇▇▇ has no place, password=[removed]'])

    def test_every_field_has_its_form(self):
        wrong = [{'v': 2}, {'v': True}, {'id': 'A' * 32}, {'id': None}, {'client': 'phone'}, {'client': ['thin']}, {'name': None}, {'name': 'a b'}, {'client': 'desk'}, {'version': ''},
                 {'kind': 'slow'}, {'page': 'Mail'}, {'page': '/desk/employee/First Person'}, {'page': None}, {'code': 'no'}, {'code': 'a_b_c'}, {'message': ''}, {'message': 'x' * 301},
                 {'message': 'a\nb'}, {'ago_s': -1}, {'ago_s': 604801}, {'ago_s': 1.5}, {'ago_s': True}, {'fault': 'x'}, {'person': SECOND}]
        for change in wrong:
            with self.subTest(change):
                self.refused(self.send(**change), 'bad_request', 400)
        self.assertEqual((self.store.cases, self.counts), ([], {}))
        self.assertTrue(self.send(code=None, message=None)['ok'])

    def test_the_body(self):
        self.refused(self.call('open', report=self.text(), person=SECOND), 'bad_request', 400)
        self.refused(self.call('open', report='{'), 'bad_request', 400)
        self.refused(self.call('open', report='[' * 5000), 'bad_request', 400)
        self.refused(self.call('open', report={'v': 1}), 'bad_request', 400)
        self.refused(self.call('open', report='x' * 8193), 'too_big', 413)
        self.refused(self.call('open', report='x' * (3 * 1024 * 1024)), 'too_big', 413)


class OnceOrTwice(Base):
    def test_the_same_report_again_is_the_same_case_and_costs_nothing(self):
        text = self.text()
        first = self.call('open', report=text)
        before = dict(self.counts)
        for _ in range(30):
            self.assertEqual(self.call('open', report=text.replace('"ago_s": 60', '"ago_s": 900')), first)
        self.assertEqual((len(self.store.cases), self.counts), (1, before))

    def test_somebody_elses_id(self):
        text = self.text()
        self.call('open', report=text)
        self.refused(self.call('open', SECOND, report=text), 'id_taken', 409)

    def test_two_tries_at_the_same_moment_make_one_case(self):
        kept, real = self.rules.check(json.loads(self.text())), self.store.open

        def slow(*a):
            threading.Event().wait(0.2)
            return real(*a)
        self.store.open = slow
        said = []
        both = [threading.Thread(target=lambda: said.append(self.service.receive(json.dumps({**REPORT, 'id': kept['id']})))) for _ in range(2)]
        [t.start() for t in both], [t.join() for t in both]
        self.assertEqual((len(self.store.cases), said[0]), (1, said[1]))

    def test_what_the_other_one_wrote_is_read_anew(self):
        self.send()
        self.assertEqual(self.frappe.commits, [1, 1])        # both inside the lock: before the store is asked, and after it was written

    def test_a_lock_that_does_not_come_free(self):
        self.wait = 0.01
        number = int(hashlib.sha256(FIRST.encode()).hexdigest()[:32], 16) % 256
        self.locks[f'error-report-person-{number}'] = lock = threading.Lock()
        lock.acquire()
        self.refused(self.send(), 'not_available', 503)

    def test_the_same_page_and_code_within_a_day_join(self):
        first = self.send()
        self.at += datetime.timedelta(hours=23)
        self.assertEqual(self.send(), {**first, 'joined': True})
        self.assertFalse(self.send(code='OTHER_CODE')['joined'])
        self.assertFalse(self.send(page='desk.chat')['joined'])
        self.assertFalse(self.send(SECOND)['joined'])
        self.at += datetime.timedelta(hours=2)
        self.assertFalse(self.send()['joined'])

    def test_a_solved_case_takes_no_more(self):
        self.send()
        self.store.cases[0]['state'] = 'solved'
        self.assertFalse(self.send()['joined'])


class HowMany(Base):
    def test_an_hour_and_a_day(self):
        for n in range(6):
            self.assertTrue(self.send(page=f'p{n}')['ok'])
        said = self.send()
        self.refused(said, 'too_many', 429)
        self.assertEqual(said['wait_s'], 45 * 60)
        self.assertTrue(self.send(SECOND)['ok'])           # each person for themselves
        self.settings['error_reports_per_hour'] = 60
        for n in range(14):
            self.at += datetime.timedelta(hours=1) if n == 7 else datetime.timedelta()
            self.send(page=f'q{n}')
        self.at += datetime.timedelta(hours=1)
        said = self.send()
        self.refused(said, 'too_many', 429)
        self.assertEqual(said['wait_s'], 86400 - 12 * 3600 - 15 * 60)

    def test_a_person_is_counted_by_a_number(self):
        self.send()
        self.assertNotIn('first', str(self.counts))

    def test_every_call_is_limited_by_address(self):
        for name in ('offer', 'open', 'attach'):
            self.assertEqual(getattr(self.api, name).most, {'limit': 120, 'seconds': 60})


class Parts(Base):
    def setUp(self):
        super().setUp()
        self.send()

    def test_a_picture_is_kept_sealed_and_comes_back(self):
        raw = png()
        self.assertEqual(self.part(raw), {'ok': True})
        self.assertEqual(self.files.get(f'{1:032x}', 'picture'), raw)
        stored, = Path(self.place).rglob('*.enc')
        self.assertTrue(stored.read_text().startswith('sealed:'))
        self.assertEqual(stored.parts[-4:-2], ('private', 'error-reports'))
        if os.name != 'nt':
            self.assertEqual((stored.stat().st_mode & 0o777, stored.parent.stat().st_mode & 0o777), (0o600, 0o700))

    def test_again_is_ok_and_another_one_is_not(self):
        self.part(png())
        self.assertEqual(self.part(png()), {'ok': True})
        self.refused(self.part(png(41)), 'bad_request', 400)
        self.assertEqual(len(list(Path(self.place).rglob('*.enc'))), 1)

    def test_only_who_sent_the_report(self):
        self.refused(self.part(png(), user=SECOND), 'not_known', 403)
        self.refused(self.part(png(), user='Guest'), 'not_known', 403)
        self.refused(self.part(png(), report_id='f' * 32), 'not_known', 403)
        self.refused(self.part(png(), report_id='../../x'), 'bad_request', 400)
        self.assertEqual(list(Path(self.place).rglob('*.enc')), [])

    def test_a_thin_client_sends_them_with_its_ticket(self):
        text = self.text(client='thin', name='thinclient-1')
        self.call('open', 'Guest', report=text, ticket='good')
        more = {'report_id': json.loads(text)['id'], 'user': 'Guest', 'client': 'thin', 'name': 'thinclient-1'}
        self.assertEqual(self.part(png(), ticket='good', **more), {'ok': True})
        self.refused(self.part(png(), 'log', ticket='bad', **more), 'not_known', 403)

    def test_what_a_picture_is(self):
        jpeg = b'\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x11\x08' + struct.pack('>HH', 30, 40) + b'x' * 20
        webp = b'RIFF\x00\x00\x00\x00WEBPVP8X\x0a\x00\x00\x00\x00\x00\x00\x00' + (39).to_bytes(3, 'little') + (29).to_bytes(3, 'little')
        for raw in (png(), jpeg, webp):
            self.assertEqual(self.rules.size(raw), (40, 30))
        for raw in (b'GIF89a' + b'x' * 50, b'<svg/>', png(0), png(8193), png()[:20], b'\xff\xd8\xff', b'\xff\xd8\xff\xe0\x00\x00' * 20, b'x'):
            self.refused(self.part(raw), 'bad_request', 400)
        self.refused(self.part(png() + b'x' * self.rules.PARTS['picture']), 'too_big', 413)
        self.refused(self.part(png(), sha256='0' * 64), 'bad_request', 400)
        self.refused(self.part(png(), data='no base64!'), 'bad_request', 400)
        self.refused(self.part(png(), 'file'), 'bad_request', 400)

    def test_the_log_is_cleaned_once_more(self):
        raw = '2027-01-01 10:14:00 token=abcdef12345 for First Person: "Second Person" refused\n2027-01-01 10:14:01 page: start'.encode()
        self.assertEqual(self.part(raw, 'log'), {'ok': True})
        kept = self.files.get(f'{1:032x}', 'log').decode()
        self.assertEqual(kept, '2027-01-01 10:14:00 token=[removed] for ▇▇▇: ▇▇▇ refused\n2027-01-01 10:14:01 page: start')
        self.assertEqual(self.part(raw, 'log'), {'ok': True})       # the same one again, although what is kept differs
        self.refused(self.part(b'\xff\xfe', 'log', report_id=f'{1:032x}'), 'bad_request', 400)

    def test_a_log_that_is_no_text(self):
        for raw in (b'\xff\xfe', b'a\x00b'):
            self.refused(self.part(raw, 'log'), 'bad_request', 400)
        self.refused(self.part(b'x' * (256 * 1024 + 1), 'log'), 'too_big', 413)

    def test_not_after_a_day_and_not_when_the_store_is_full(self):
        self.settings['error_report_store_mb'] = 0
        self.refused(self.part(png()), 'not_available', 503)
        self.settings['error_report_store_mb'] = 1024
        self.at += datetime.timedelta(hours=25)
        self.refused(self.part(png()), 'bad_request', 400)

    def test_a_report_that_waited_on_the_device_still_brings_its_parts(self):
        text = self.text(ago_s=6 * 86400, page='desk.chat')
        self.call('open', report=text)
        self.assertEqual(self.part(png(), report_id=json.loads(text)['id']), {'ok': True})

    def test_each_goes_after_its_days_also_while_switched_off(self):
        self.part(png()), self.part(b'x', 'log')
        folder = Path(self.place, 'private/error-reports', f'{1:032x}')
        old = datetime.datetime.now().timestamp() - 14 * 86400 - 60
        picture, = folder.glob('picture.*')
        os.utime(picture, (old, old))
        (folder / '.new-1').write_text('x')
        os.utime(folder / '.new-1', (old, old))
        self.frappe.conf = {'cloud_features': {'error_reports': False}}
        self.service.clean_up()
        self.assertEqual([p.name[:4] for p in folder.iterdir()], ['log.'])
        self.assertIsNone(self.files.get(f'{1:032x}', 'picture'))
        for path in folder.iterdir():
            os.utime(path, (old, old))
        os.utime(folder, (old, old))
        self.service.clean_up()
        self.service.clean_up()


class Wiring(unittest.TestCase):
    def test_the_proxy_passes_these_three_calls(self):
        text = (ROOT / 'deployment/config/proxy/cloud-native-clients.yaml').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'Path\(`/api/method/erpnext_drive_integrations\.error_reports\.api\.(\w+)`\) && Method\(`(\w+)`\)', text), [('offer', 'GET'), ('open', 'POST'), ('attach', 'POST')])
        self.assertEqual(text.count('      - cloud-native-error-report-size\n      - cloud-native-clean-headers\n'), 3)
        self.assertIn('cloud-native-error-report-size:\n      buffering:\n        maxRequestBodyBytes: 3145728\n', text)

    def test_the_settings_and_the_guide_agree(self):
        guide = (ROOT / 'docs/guides/report-error.md').read_text(encoding='utf-8')
        fields = {f['fieldname']: f for f in json.loads((ROOT / APP / 'custom_hr/doctype/phone_app_settings/phone_app_settings.json').read_text(encoding='utf-8'))['fields']}
        for key, low, high in (('error_reports_per_hour', 1, 60), ('error_reports_per_day', 1, 200), ('error_report_parts_days', 1, 30), ('error_report_store_mb', 128, 10240)):
            self.assertIn(f'| `{key}` | {SETTINGS[key]} | {low} to {high} |', guide)
            self.assertEqual(fields[key]['default'], str(SETTINGS[key]))
        for word in ('bad_request', 'too_big', 'not_known', 'id_taken', 'off', 'too_many', 'not_available', 'page_not_open', 'sign_in_failed', 'start_failed', 'other'):
            self.assertIn(f'`{word}`', guide)

    def test_the_daily_deletion_is_outside_the_switch(self):
        self.assertIn('scheduler_events["daily"].append("erpnext_drive_integrations.error_reports.service.clean_up")', (ROOT / APP / 'hooks.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
