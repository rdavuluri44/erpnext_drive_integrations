"""Speed records from phones (P336, step 1; owner and the MD, 22 December 2026): one batch a day through the reports'
upload, times, sizes, counts and fixed code words only (each row kind by its own whitelist), never unpacked past the cap,
with their own daily limit and store so a report is never pushed out, joined with the server's trace by request ID,
read only by the reader account, deleted after 14 days and refused while the owner has them off. The fakes are
`test_phone_test_reports.py`'s."""
import base64
import gzip
import json
import os
import re
import sys
import types
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_phone_test_reports as base  # noqa: E402

from erpnext_drive_integrations.custom_hr import app_settings, contract, late_save  # noqa: E402
from erpnext_drive_integrations.phone_app import api, speed_rules, test_report_rules, test_reports  # noqa: E402

fake, ROOT, READER = base.fake, base.ROOT, base.READER
SPEED_STORE = os.path.join(base.STORE, 'speed')
MARK = 'custom_hr.api.mark'
CALL_NAME = 'erpnext_drive_integrations.' + MARK
NOW = int(datetime.now(timezone.utc).timestamp() * 1000)


def call(**changes):
    out = {'k': 'call', 'call': CALL_NAME, 'id': str(uuid.uuid4()), 'at': NOW, 'ms': 900, 'turn': 40, 'connect': 100, 'out': 200,
           'first': 850, 'up': 1200, 'down': 340, 'sent': 1, 'status': 200, 'net': 'mobile', 'metered': 1,
           'band': '1_to_5', 'private': 0, 'open': 1}
    out.update(changes)
    return {k: v for k, v in out.items() if v is not None}


def wait(**changes):
    out = {'k': 'wait', 'call': CALL_NAME, 'id': str(uuid.uuid4()), 'at': NOW, 'waited': 7_200_000, 'end': 'done',
           'offline': 1, 'open': 0}
    out.update(changes)
    return {k: v for k, v in out.items() if v is not None}


def zipped(rows):
    lines = b''.join((r if isinstance(r, bytes) else json.dumps(r).encode()) + b'\n' for r in rows)
    return base64.b64encode(gzip.compress(lines)).decode()


def batch(rows=None, **changes):
    out = {'report_id': str(uuid.uuid4()), 'kind': 'speed', 'occurred_at': base.iso(), 'taken_at': base.iso(),
           'app_version': '0.9.0+ab12', 'app_build': '90', 'android_sdk': '35', 'device': 'Maker Model 8',
           'clock_offset_s': '2', 'rows_dropped': '0', 'speed': zipped(rows or [call(), wait()])}
    out.update(changes)
    return out


class Base(base.Base):
    def setUp(self):
        super().setUp()
        self.values.update(speed_record='yes', speed_record_people_off=[])
        self.traces, self.asked = [], []

        def get_all(doctype, filters=None, **_):
            self.asked.append((doctype, filters))
            return [t for t in self.traces if t['user'] == filters['user'] and t['request_id'] in filters['request_id'][1]]
        for target, name, value in ((fake, 'get_all', get_all), (late_save, '_zone', lambda *a: 'Asia/Kolkata')):
            patch = mock.patch.object(target, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)

    def send_speed(self, rows=None, **changes):
        fake.request.path = '/api/method/' + test_reports.UPLOAD
        return api.upload_test_report(cmd=test_reports.UPLOAD, **batch(rows, **changes))

    def trace(self, row, server_ms=300, after_ms=0, user='tester@example.com'):
        """The trace row of that call, ended on the server `after_ms` after it began, as Frappe keeps it (site time)."""
        at = datetime.fromtimestamp((row['at'] + 2000 + after_ms) / 1000, timezone(timedelta(hours=5, minutes=30)))
        self.traces.append({'user': user, 'request_id': row['id'], 'method': row['call'], 'server_ms': server_ms,
                            'creation': at.replace(tzinfo=None)})

    def read(self, name):
        self.as_reader()
        return base.web('speed_batches')(name=name)


class Taken(Base):
    def test_a_day_is_kept_encrypted_apart_from_the_reports_with_its_counts(self):
        report = self.send()['name']
        answer = self.send_speed([call(), call(), wait()], rows_dropped='4')
        self.assertRegex(answer['name'], r'^sp-[0-9a-f]{32}$')
        self.assertEqual((answer['ok'], answer['repeated'], answer['screen_kept']), (True, False, False))
        place = os.path.join(SPEED_STORE, answer['name'])
        self.assertEqual(sorted(os.listdir(place)), ['report.json', 'rows.enc'])
        self.assertTrue(Path(place, 'rows.enc').read_bytes().startswith(b'enc:'))
        meta = json.loads(Path(place, 'report.json').read_text(encoding='utf-8'))
        self.assertEqual((meta['calls'], meta['waits'], meta['rows_bad'], meta['rows_dropped'], meta['clock_offset_s']),
                         (2, 1, 0, 4, 2))
        self.assertNotIn('speed', meta)
        self.as_reader()
        self.assertEqual([r['name'] for r in base.web('reports')()['reports']], [report], 'never among the reports')

    def test_the_same_batch_again_is_a_repeat_and_another_under_its_id_is_refused(self):
        sent = batch()
        fake.request.path = '/api/method/' + test_reports.UPLOAD
        first = api.upload_test_report(**sent)
        again = api.upload_test_report(**sent)
        self.assertEqual((again['name'], again['repeated']), (first['name'], True))
        self.refused('request_id_mismatch', api.upload_test_report, **dict(sent, rows_dropped='1'))
        base.HEADERS['X-Request-ID'] = str(uuid.uuid4())
        self.refused('request_id_mismatch', self.send_speed)

    def test_each_wrong_batch_has_its_code(self):
        good = [call() for _ in range(100)]
        for bad, code in (({'log': 'x'}, 'report_field_not_allowed'), ({'screen': 'HOME'}, 'report_field_not_allowed'),
                          ({'speed': None}, 'report_invalid'), ({'speed': 'not base64!'}, 'report_invalid'),
                          ({'speed': base64.b64encode(b'plain').decode()}, 'report_invalid'),
                          ({'speed': zipped(good)[:400]}, 'report_invalid'),
                          ({'speed': zipped([b'{"k":'])}, 'report_invalid'),
                          ({'speed': zipped(good + [b'x', b'y'])}, 'report_invalid'),
                          ({'rows_dropped': 'many'}, 'report_invalid'), ({'clock_offset_s': '1.5'}, 'report_invalid'),
                          ({'taken_at': base.iso(datetime.now(timezone.utc) + timedelta(hours=1))}, 'report_invalid'),
                          ({'report_id': 'x'}, 'report_invalid'),
                          ({'speed': 'A' * 1_400_000}, 'report_too_large'),
                          ({'speed': zipped([b'{}'] * (speed_rules.ROWS_MOST + 1))}, 'report_too_large')):
            fake.cache.values.clear()
            self.refused(code, self.send_speed, **bad)
        self.assertFalse(os.path.isdir(SPEED_STORE))
        fake.cache.values.clear()
        name = self.send_speed(good + [b'x'])['name']
        self.assertEqual(self.read(name)['batch']['rows_bad'], 1, 'one in a hundred is dropped and counted')

    def test_a_zip_bomb_is_never_unpacked_past_the_cap(self):
        bomb = base64.b64encode(gzip.compress(b'0' * (200 * 1024 * 1024), 9)).decode()
        self.assertLess(len(bomb), 400_000, 'small enough to pass the size check')
        import tracemalloc
        tracemalloc.start()
        self.refused('report_too_large', self.send_speed, speed=bomb)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        self.assertLess(peak, 100 * 1024 * 1024)


class OnlyListedWords(Base):
    """Every field of every row kind is on a list with its own check: nothing free can get in."""
    SECRET = ('Ramesh K', 'HR-ATT-2026-00012', '1,50,000.00', 'https://x.example.com/a', 'Site Wi-Fi', '10.1.2.3',
              'someone@example.com', '17.3850,78.4867', 'signin:9876543210', 'frappe.ping?user=x', 'frappe.Ramesh')

    def test_each_row_kind_refuses_every_free_text_in_every_field(self):
        for made in (call(end='no_answer', err='IOException', signal=3), wait()):
            self.assertTrue(speed_rules.row_ok(made))
            needed, more = speed_rules.ROWS[made['k']]
            self.assertEqual(set(made) - {'k'}, set(needed) | set(more), 'the test covers every field of the kind')
            for key in made:
                for secret in self.SECRET + ({'a': 1}, [1], None, 1.5, -1, True):
                    self.assertFalse(speed_rules.row_ok(dict(made, **{key: secret})), (made['k'], key, secret))
            for name in ('path', 'user', 'value', 'error_text', 'ssid'):
                self.assertFalse(speed_rules.row_ok(dict(made, **{name: 'x'})), name)
            for name in needed:
                self.assertFalse(speed_rules.row_ok({k: v for k, v in made.items() if k != name}), name)
        self.assertFalse(speed_rules.row_ok(call(status=None)), 'neither an answer nor an end')
        for not_a_row in (None, [], 'x', {}, {'k': 'tap'}, {'k': ['call']}):
            self.assertFalse(speed_rules.row_ok(not_a_row))

    def test_the_phone_builds_its_rows_from_the_same_lists(self):
        kotlin = (ROOT / 'mobile-native/core/src/main/kotlin/com/example/erp/core/SpeedRecord.kt').read_text(encoding='utf-8')
        words = dict(re.findall(r'const val (\w+) = "([^"]+)"', kotlin))

        def listed(name):
            inside = re.search(r'val ' + name + r' = listOf\((.*?)\)\n', kotlin, re.S).group(1)
            return [w[1:-1] if w[0] == '"' else words[w] for w in re.findall(r'"[^"]+"|\b[A-Z_]+\b', inside)]
        for name in ('FIXED_CALLS', 'CALL_ENDS', 'WAIT_ENDS', 'NETS', 'BANDS', 'ERRORS'):
            self.assertEqual(tuple(listed(name)), getattr(speed_rules, name), name)
        for name in ('METHOD', 'REQUEST_ID'):
            pattern = re.search(name + r' = Regex\("(.*)"\)', kotlin).group(1).replace('\\\\', '\\')
            self.assertEqual(pattern, getattr(speed_rules, name).pattern, name)
        # Every field of a row, in both kinds, and the batch's own fields.
        call_row = kotlin.split('"k" to "call"')[1].split('        ))')[0]
        wait_row = kotlin.split('"k" to "wait"')[1].split('        ))')[0]
        for kind, row in (('call', call_row), ('wait', wait_row)):
            needed, more = speed_rules.ROWS[kind]
            self.assertEqual(set(re.findall(r'"(\w+)" to', row)), set(needed) | set(more), kind)
        app = (ROOT / 'mobile-native/app/src/main/kotlin/com/example/erp/app/Speed.kt').read_text(encoding='utf-8')
        made = app.split('val fields = JSONObject()')[1].split('val made =')[0]
        self.assertEqual(set(re.findall(r'\.put\("(\w+)"', made)), set(speed_rules.FIELDS))
        self.assertIn('const val ROWS_MOST = 30_000', app)
        self.assertEqual(speed_rules.ROWS_MOST, 30_000)

    def test_what_is_dropped_is_not_stored(self):
        name = self.send_speed([call() for _ in range(100)] + [call(err='Ramesh K')])['name']
        found = self.read(name)
        self.assertEqual(len(found['rows']), 100)
        self.assertNotIn('Ramesh', json.dumps(found))


class OwnRoom(Base):
    def test_its_own_daily_limit_neither_eats_nor_is_eaten_by_the_reports(self):
        self.values.update(test_reports_per_hour=2, test_reports_per_day=2)
        self.send(), self.send()
        self.refused('report_rate_limited', self.send, exc=fake.RateLimitExceededError)
        for _ in range(speed_rules.PER_DAY):
            self.send_speed()
        self.refused('report_rate_limited', self.send_speed, exc=fake.RateLimitExceededError)
        fake.cache.values = {k: v for k, v in fake.cache.values.items() if 'speed' in k}
        self.send()

    def test_a_full_speed_store_refuses_speed_only_and_no_report_is_pushed_out(self):
        reports = [self.send()['name'] for _ in range(5)]
        self.send_speed()
        self.assertEqual(sorted(n for n in os.listdir(base.STORE) if n != 'speed'), sorted(reports))
        sizes = test_reports.store_bytes(), test_reports.store_bytes(speed=True)
        self.assertTrue(all(sizes))
        self.send_speed()
        self.assertEqual(test_reports.store_bytes(), sizes[0], 'the reports\' own cap does not count speed')
        with mock.patch.object(speed_rules, 'STORE_MB', 0):
            self.refused('report_store_full', self.send_speed, exc=fake.RateLimitExceededError)
            self.send()

    def test_batches_go_after_14_days_like_the_reports(self):
        old, new = self.send_speed()['name'], self.send_speed()['name']
        meta = Path(SPEED_STORE, old, 'report.json')
        record = json.loads(meta.read_text(encoding='utf-8'))
        past = datetime.now(timezone.utc) - timedelta(days=test_report_rules.KEEP_DAYS, hours=1)
        meta.write_text(json.dumps(dict(record, received_at=past.strftime('%Y-%m-%dT%H:%M:%SZ'))), encoding='utf-8')
        test_reports.clean_up()
        self.assertEqual(os.listdir(SPEED_STORE), [new])


class Joined(Base):
    def test_the_server_time_goes_to_its_own_row_by_request_id(self):
        plain, slow = call(), call(net='wifi', ms=9000, signal=1)
        lost, never = call(status=None, end='no_answer'), call(status=None, end='no_answer')
        held = call(status=503, sent=0, end='held')
        waited, mail = wait(), call(call='mail', id=None)
        queued = call(net='wifi', ms=9000, turn=8500)  # slow on the phone itself, waiting for its turn
        gateway, unlisted = call(status=502), call()  # stopped in front of the server; answered but not traced
        for row in (plain, slow, lost, waited, queued):
            self.trace(row)
        self.trace(never, user='other@example.com')  # another person's trace row is not this phone's
        name = self.send_speed([plain, slow, lost, never, held, waited, mail, gateway, unlisted, queued])['name']
        found = self.read(name)
        times = {r['id']: r.get('server_ms', 'none') for r in found['rows'] if 'id' in r}
        self.assertEqual(times, {plain['id']: 300, slow['id']: 300, lost['id']: 300, waited['id']: 300, queued['id']: 300,
                                 never['id']: 'none', held['id']: 'none', gateway['id']: 'none',
                                 unlisted['id']: 'none'})
        self.assertEqual({k: found['batch'][k] for k in ('matched', 'answer_lost', 'not_arrived', 'slow_outside')},
                         {'matched': 4, 'answer_lost': 1, 'not_arrived': 2, 'slow_outside': 1})
        self.assertTrue(all(q[0] == 'App Request Trace' and q[1]['user'] == 'tester@example.com' for q in self.asked))

    def test_a_resend_with_the_same_id_is_matched_try_by_try(self):
        same = str(uuid.uuid4())
        tries = [call(id=same, at=NOW + n * 60_000, status=None, end='no_answer') for n in range(3)]
        self.trace(tries[0], server_ms=11)
        self.trace(tries[2], server_ms=33)  # the second try never came through
        found = self.read(self.send_speed(tries)['name'])
        self.assertEqual([r.get('server_ms') for r in found['rows']], [11, None, 33])
        self.assertEqual((found['batch']['matched'], found['batch']['not_arrived']), (2, 1))

    def test_a_trace_row_far_away_in_time_is_not_this_call(self):
        row = call()
        self.trace(row, after_ms=3 * 3600 * 1000)
        self.assertEqual(self.read(self.send_speed([row])['name'])['batch']['matched'], 0)


class ReadByTheReader(Base):
    def test_only_the_reader_and_every_read_is_logged(self):
        report, name = self.send()['name'], self.send_speed()['name']
        for who in ('tester@example.com', 'admin@example.com', 'Administrator'):
            fake.session.user = who
            self.refused('not_allowed', base.web('speed_batches'), exc=fake.PermissionError)
        self.as_reader()
        [listed] = base.web('speed_batches')()['batches']
        self.assertEqual((listed['name'], listed['user'], listed['calls']), (name, 'tester@example.com', 1))
        self.assertNotIn('content_hash', listed)
        self.assertEqual(base.web('speed_batches')(user='nobody@example.com')['batches'], [])
        self.assertEqual(len(base.web('speed_batches')(name=name)['rows']), 2)
        for wrong in (report, '../../etc', name + '/..'):
            self.refused('not_found', base.web('speed_batches'), name=wrong, exc=fake.DoesNotExistError)
        self.refused('not_found', base.web('report_log'), name, exc=fake.DoesNotExistError)
        self.assertEqual([e['part'] for e in test_reports.read_log()],
                         ['speed list', 'speed list:nobody@example.com', 'speed'])
        fake.local.request = types.SimpleNamespace(path='/api/method/x')
        self.addCleanup(lambda: setattr(fake.local, 'request', None))
        self.refused('not_allowed', test_reports.bench_speed_batches, exc=fake.PermissionError)
        fake.local.request = None
        self.assertEqual(len(test_reports.bench_speed_batches()['batches']), 1)


class OwnerSwitch(Base):
    def test_off_for_all_or_for_one_person_takes_nothing_and_tells_the_phone_no(self):
        for change, word in (({}, 'yes'), ({'speed_record': 'no'}, 'no'),
                             ({'speed_record_people_off': ['Tester@Example.com']}, 'no'),
                             ({'speed_record_people_off': ['other@example.com']}, 'yes')):
            found = dict(self.values, **change)
            self.assertEqual(app_settings.speed_record_for(found, 'tester@example.com'), word, change)
        for change in ({'speed_record': 'no'}, {'speed_record_people_off': ['tester@example.com']}):
            before, self.values = self.values, dict(self.values, **change)
            self.refused('speed_off', self.send_speed)
            self.assertFalse(self.send()['repeated'], 'a report is not touched by this switch')
            self.values = before
        self.assertFalse(os.path.isdir(SPEED_STORE))

    def test_both_settings_are_the_owners_with_the_agreed_defaults(self):
        switch, off = app_settings.BY_KEY['speed_record'], app_settings.BY_KEY['speed_record_people_off']
        self.assertEqual((switch.default, switch.owner_only, switch.phone), ('yes', True, True))
        self.assertEqual((off.default, off.owner_only, off.phone), ([], True, False))
        with self.assertRaises(ValueError) as caught:
            app_settings.trusted_users_problem(['gone@example.com'], [], set(), 'speed_record_people_off')
        self.assertIn(off.label, str(caught.exception))
        app_settings.trusted_users_problem(['gone@example.com'], ['gone@example.com'], set(), 'speed_record_people_off')

    def test_the_contract_with_older_phones_is_unchanged(self):
        self.assertEqual(contract.compute(), contract.FINGERPRINT)


tearDownModule = base.tearDownModule

if __name__ == '__main__':
    unittest.main()
