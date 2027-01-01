"""custom-hr: field attendance fully by face; marking by hand only as a small, watched allowance (P155; owner,
1 December 2026: "my objective is to fully automate field attendance so manual errors or lapses can be minimized. at
the same time a small allowance is given to supervisor to avoid workers suffering from a genuine issues").

The rules run on plain values (face_settings.py, face_offline.py); the services run for real here (service,
face_service, face_sync, face_attempts) with only Frappe and the records faked, as in test_custom_hr_face_review.py.
Each test fails without the code it names. The live part runs on the test site.
"""
import ast
import json
import re
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
NOW = datetime(2026, 12, 1, 9)


class Refused(Exception):
    pass


class Row(dict):
    __getattr__ = dict.get

    def get(self, key, default=None):
        return dict.get(self, key, default)


class Doc(Row):
    __setattr__ = dict.__setitem__


def parse(value=None, *rest):
    if value is None:
        return NOW
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def fake_frappe():
    frappe = types.ModuleType('frappe')
    frappe.conf, frappe._ = {}, (lambda text: text)
    frappe.whitelist = lambda **kw: (lambda function: function)  # P177's site_boundary_service is imported by the services
    frappe.local = types.SimpleNamespace(response={})
    frappe.session = types.SimpleNamespace(user='sup@x')
    frappe.PermissionError, frappe.ValidationError, frappe.DoesNotExistError = PermissionError, Refused, LookupError
    frappe.TimestampMismatchError = Refused
    frappe.queued, frappe.cached, frappe.set_values, frappe.commits = [], {}, [], []

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    frappe.enqueue = lambda method, **kw: frappe.queued.append((method, kw))
    frappe.cache = types.SimpleNamespace(get_value=lambda k: frappe.cached.get(k),
                                         set_value=lambda k, v, **kw: frappe.cached.__setitem__(k, v),
                                         delete_value=lambda k: frappe.cached.pop(k, None))
    frappe.clear_messages = lambda: None
    frappe.log_error = lambda **kw: None
    frappe._dict = Row
    frappe.roles = {}
    frappe.get_roles = lambda user=None: frappe.roles.get(user, set())
    utils = types.ModuleType('frappe.utils')
    utils.get_datetime = parse
    utils.now_datetime = lambda: NOW
    utils.getdate = lambda value=None: (value.date() if isinstance(value, datetime) else value) if value else NOW.date()
    utils.nowdate = lambda: str(NOW.date())
    utils.add_days = lambda d, n: d + timedelta(days=n)
    utils.add_to_date = lambda d, hours=0, **kw: d + timedelta(hours=hours)
    utils.cint = lambda v: int(v or 0)
    password = types.ModuleType('frappe.utils.password')
    password.encrypt = password.decrypt = lambda value: value
    frappe.utils = utils
    sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.password': password})
    return frappe


def rules(**overrides):
    from erpnext_drive_integrations.custom_hr import face_settings
    values = dict(face_settings.DEFAULTS, live_ok=0.80, live_floor=0.30, match=0.45, margin=0.05)
    values.update(overrides)
    return values


def at(minutes):
    return NOW - timedelta(minutes=minutes)


def session_log(user, site, count, start=0, mark_at=NOW, employee=None):
    """`count` failed face checks of one capture session, a minute apart, ending a minute before the mark."""
    return [{'attempt_id': f'session-check-{i:04d}', 'kind': 'failed_check', 'recorded_by': user, 'site': site,
             'employee': employee, 'used_for': None, 'at': mark_at - timedelta(minutes=count - i)}
            for i in range(start, count)]


class Base(unittest.TestCase):
    MODULES = ('frappe', 'frappe.utils', 'frappe.utils.password')

    @classmethod
    def setUpClass(cls):
        cls.saved = {k: sys.modules.get(k) for k in cls.MODULES}
        cls.frappe = fake_frappe()
        for name in [m for m in sys.modules if m.startswith('erpnext_drive_integrations.custom_hr')]:
            del sys.modules[name]
        from erpnext_drive_integrations.custom_hr import (age_rules, domain, face_attempts, face_offline, face_service,
                                                          face_settings, face_sync, service)
        cls.m = types.SimpleNamespace(age=age_rules, domain=domain, attempts=face_attempts, offline=face_offline, fs=face_service,
                                      settings=face_settings, sync=face_sync, service=service)

    @classmethod
    def tearDownClass(cls):
        for key, module in cls.saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module
        for name in [m for m in sys.modules if m.startswith('erpnext_drive_integrations.custom_hr')]:
            del sys.modules[name]

    def setUp(self):
        f = self.frappe
        for store in (f.queued, f.cached, f.set_values, f.commits):
            store.clear()
        f.local.response.clear()
        f.conf.clear()
        f.roles = {}
        self.patched = []
        self.patch(self.m.age, 'problem', lambda date_of_birth: None)  # the people of these tests are adults (P421)
        f.db = types.SimpleNamespace(get_value=lambda *a, **k: None, exists=lambda *a, **k: False,
                                     set_value=lambda *a, **k: f.set_values.append(a), savepoint=lambda name: None,
                                     rollback=lambda **k: None, commit=lambda: f.commits.append(1),
                                     count=lambda *a, **k: 0)
        f.get_all = lambda *a, **k: []

    def tearDown(self):
        for module, name, value in reversed(self.patched):
            setattr(module, name, value)

    def patch(self, module, name, value):
        self.patched.append((module, name, getattr(module, name)))
        setattr(module, name, value)

    def code(self, call):
        self.frappe.local.response.clear()
        try:
            call()
        except (Refused, PermissionError, self.m.domain.RuleError) as error:
            return getattr(error, 'code', None) or self.frappe.local.response.get('code')
        return None

    def face_on(self):
        pass  # face attendance is always on (owner, 1 December 2026, after the legal opinion): nothing to switch


# ---------- 1. the settings ----------

class Settings(Base):
    def test_the_owners_numbers_and_ranges(self):
        s = self.m.settings.BY_KEY
        for key, expected in (('days_without_sync_stop', (2, 1, 3, True)),
                              ('failed_checks_mark_by_hand', (5, 1, 5, False)),
                              ('hand_marks_before_reregistration', (3, 3, 5, False)),
                              ('hand_mark_review_percent', (10, 5, 15, False))):
            self.assertEqual((s[key].default, s[key].low, s[key].high, s[key].owner_only), expected, key)
        self.assertNotIn('failed_checks_minutes', s, 'the minutes window is removed')

    def test_out_of_range_is_refused(self):
        resolve, error = self.m.settings.resolve, self.m.settings.SettingError
        for stored in ({'days_without_sync_stop': 0}, {'days_without_sync_stop': 4},
                       {'failed_checks_mark_by_hand': 0}, {'failed_checks_mark_by_hand': 6},
                       {'hand_marks_before_reregistration': 2}, {'hand_marks_before_reregistration': 6},
                       {'hand_mark_review_percent': 4}, {'hand_mark_review_percent': 16}):
            with self.assertRaises(error, msg=stored):
                resolve(stored)
        self.assertEqual(resolve({'days_without_sync_stop': 3, 'hand_mark_review_percent': 15})
                         ['hand_mark_review_percent'], 15)

    def test_only_the_owner_changes_the_days_without_a_sync(self):
        validate, error = self.m.settings.validate, self.m.settings.SettingError
        previous = dict(self.m.settings.DEFAULTS)
        with self.assertRaisesRegex(error, 'only the owner'):
            validate(dict(previous, days_without_sync_stop=1), previous, owner=False)
        self.assertEqual(validate(dict(previous, days_without_sync_stop=1), previous, owner=True)
                         ['days_without_sync_stop'], 1)
        changed = validate(dict(previous, hand_marks_before_reregistration=4, hand_mark_review_percent=12,
                                failed_checks_mark_by_hand=3), previous, owner=False)
        self.assertEqual((changed['hand_marks_before_reregistration'], changed['hand_mark_review_percent'],
                          changed['failed_checks_mark_by_hand']), (4, 12, 3), 'HR may change these')

    def test_the_wipe_still_comes_after_the_stop(self):
        with self.assertRaisesRegex(self.m.settings.SettingError, 'stop face marking before it wipes'):
            self.m.settings.resolve({'days_without_sync_stop': 3, 'days_without_contact_wipe': 2})

    def test_the_phone_is_told_the_new_numbers(self):
        limits = self.m.offline.phone_limits(rules())
        self.assertEqual((limits['failed_checks_mark_by_hand'], limits['hand_marks_before_reregistration'],
                          limits['days_without_sync_stop']), (5, 3, 2))
        self.assertNotIn('failed_checks_minutes', limits)


# ---------- 1. where a worker stands ----------

class Standing(Base):
    def standing(self, checks=(), **kw):
        return self.m.offline.standing(NOW, [], [], [at(m) for m in checks], rules(), **kw)

    def test_failed_checks_count_in_a_row_since_the_last_hand_mark_recognition_or_registration(self):
        checks = (600, 500, 400, 300, 200)
        self.assertTrue(self.standing(checks)['mark_by_hand'])
        for floor in ('last_hand_at', 'recognised_at', 'cleared_at', 'reset_at'):
            s = self.standing(checks, **{floor: at(250)})
            self.assertEqual((s['failed_checks_recent'], s['mark_by_hand']), (1, False), floor)
        self.assertFalse(self.standing(checks, hand_marks=[at(250)])['mark_by_hand'], 'the latest hand mark given')
        s = self.standing(checks, last_hand_at=NOW + timedelta(hours=1))
        self.assertTrue(s['mark_by_hand'], 'a hand mark after this moment does not count yet')

    def test_hand_marks_within_the_days_open_re_registration(self):
        day = 24 * 60
        s = self.standing(hand_marks=[at(3 * day), at(2 * day), at(day)])
        self.assertEqual((s['hand_marks'], s['hand_marks_limit'], s['reregistration_open'],
                          s['reregistration_by_hand_marks']), (3, 3, True, True))
        self.assertFalse(self.standing(hand_marks=[at(2 * day), at(day)])['reregistration_open'])
        self.assertFalse(self.standing(hand_marks=[at(8 * day), at(2 * day), at(day)])['reregistration_open'],
                         'older than the re-registration days')
        self.assertFalse(self.standing(hand_marks=[at(3 * day), at(2 * day), at(day)],
                                       reset_at=at(2 * day + 1))['reregistration_open'],
                         'a confirmed registration starts afresh')
        s = self.m.offline.standing(NOW, [], [], [], rules(hand_marks_before_reregistration=4),
                                    hand_marks=[at(3 * day), at(2 * day), at(day)])
        self.assertFalse(s['reregistration_open'], 'the number is the setting')

    def test_the_log_gives_the_hand_marks_and_the_checks_after_the_last_one(self):
        f, a = self.frappe, self.m.attempts
        hand, checks = at(250), [at(600), at(500), at(400), at(300), at(200)]

        def get_all(doctype, filters=None, fields=None, pluck=None, order_by=None, limit=None, **kw):
            filters = filters or {}
            if doctype == 'Field Attendance Entry':
                return []
            if filters.get('kind') == 'hand':
                return [hand]
            if filters.get('kind') == 'failed_check':
                floor = filters.get('at', [None, None])[1]
                return [t for t in checks if floor is None or t > floor]
            if fields == ['kind', 'at', 'counts_as_failure', 'withdrawn']:  # P158: a withdrawn hand mark counts nowhere
                return [Row(kind='hand', at=hand, counts_as_failure=0, withdrawn=0)]
            return []
        f.get_all = get_all
        f.db.get_value = lambda *a, **k: Row()
        s = a.standing('EMP-1', rules())
        self.assertEqual((s['failed_checks_recent'], s['mark_by_hand'], s['hand_marks']), (1, False, 1))


# ---------- 3. the team-mark rules ----------

class TeamMark(Base):
    def test_the_rule(self):
        mark = self.m.offline.team_mark
        self.assertEqual(self.code(lambda: mark('by_hand', False, True, True, 5)), 'face_not_registered')
        self.assertEqual(self.code(lambda: mark('matched', False, True, True, 5)), 'face_not_registered')
        self.assertEqual(self.code(lambda: mark(None, True, True, True, 5)), 'face_needed')
        self.assertEqual(self.code(lambda: mark('by_hand', True, False, True, 5)), 'mark_by_hand_not_open')
        self.assertEqual(self.code(lambda: mark('picked', True, False, True, 5)), 'mark_by_hand_not_open')
        self.assertEqual(self.code(lambda: mark('by_hand', True, True, False, 5)), 'photo_needed')
        self.assertIs(mark('by_hand', True, True, True, 5), True)
        self.assertIs(mark('picked', True, True, True, 5), True)
        self.assertIs(mark('matched', True, False, False, 5), False)
        self.assertIs(mark('picked', True, False, True, 5, picks_too=False), False)

    def test_online_the_session_decides_and_a_correction_of_the_same_mark_is_not_refused(self):
        s, f = self.m.service, self.frappe
        used = set()
        self.patch(self.m.fs, 'registered', lambda e: e == 'EMP-1')
        self.patch(self.m.fs, 'all_rules', lambda: rules())
        log = session_log('sup@x', 'SITE-1', 3)
        self.patch(self.m.attempts, 'session_rows', lambda ids: [r for r in log if r['attempt_id'] in ids])
        f.db.exists = lambda doctype, filters=None, **k: bool(filters and filters.get('attempt_id') in used)

        def rule(employee, chosen, photo=True, ids=None):
            return s.team_mark_rules(employee, chosen, photo, 'k:hand', user='sup@x', site='SITE-1',
                                     session=ids if ids is not None else [r['attempt_id'] for r in log], at=NOW)
        self.assertEqual(self.code(lambda: rule('EMP-2', 'matched')), 'face_not_registered')
        self.assertEqual(self.code(lambda: rule('EMP-1', None)), 'face_needed')
        self.assertEqual(self.code(lambda: rule('EMP-1', 'by_hand')), 'mark_by_hand_not_open', 'three of five')
        self.assertEqual(self.frappe.local.response['session_failed_checks'], 3)
        self.assertEqual(self.code(lambda: rule('EMP-1', 'picked')), 'mark_by_hand_not_open')
        self.assertEqual(self.code(lambda: rule('EMP-1', 'matched')), 'match_not_confirmed', 'the app’s word alone')
        log.extend(session_log('sup@x', 'SITE-1', 5, start=3))
        allowance, counted = rule('EMP-1', 'by_hand')
        self.assertEqual((allowance, len(counted)), (True, 5))
        self.assertEqual(rule('EMP-1', 'picked', photo=False)[0], True, 'a picked name needs no photo of its own')
        self.assertEqual(self.code(lambda: rule('EMP-1', 'by_hand', photo=False)), 'photo_needed')
        used.add('k:hand')
        self.assertEqual(rule('EMP-1', 'by_hand', ids=[]), (True, []), 'the same worker and shift, corrected')

    def test_registered_means_a_confirmed_registration(self):
        seen = []
        self.frappe.db.exists = lambda doctype, filters=None, **k: seen.append((doctype, filters)) or False
        self.assertFalse(self.m.fs.registered('EMP-1'))
        self.assertEqual(seen, [('Field Face Enrolment', {'employee': 'EMP-1', 'templates': ['is', 'set']})],
                         'the templates in use, never the pending ones of a registration still waiting')

    def test_online_matched_is_backed_by_the_servers_own_recognition(self):
        s, f = self.m.service, self.frappe
        self.patch(self.m.fs, 'registered', lambda e: True)
        self.patch(self.m.fs, 'all_rules', lambda: rules())
        rows = {'m' * 20: {'attempt_id': 'm' * 20, 'kind': 'match', 'employee': 'EMP-1', 'recorded_by': 'sup@x',
                           'site': 'SITE-1', 'at': at(3), 'used_for': None}}
        self.patch(self.m.attempts, 'session_rows', lambda ids: [rows[i] for i in ids if i in rows])
        used = set()
        f.db.exists = lambda doctype, filters=None, **k: bool(filters and filters.get('used_for') in used)

        def mark(match='m' * 20, employee='EMP-1', user='sup@x', site='SITE-1', mark_at=NOW):
            return s.team_mark_rules(employee, 'matched', True, 'k:hand', user=user, site=site, at=mark_at,
                                     match=match, match_key='k:match')
        self.assertEqual(mark(), (False, ['m' * 20]))
        for kwargs, why in (({'match': None}, 'no match named'), ({'match': 'x' * 20}, 'unknown'),
                            ({'employee': 'EMP-2'}, 'another worker'), ({'user': 'eng@x'}, 'another person'),
                            ({'site': 'SITE-2'}, 'another site'), ({'mark_at': at(3) + timedelta(minutes=11)},
                                                                  'too long before the mark'),
                            ({'mark_at': at(10)}, 'after the mark')):
            self.assertEqual(self.code(lambda: mark(**kwargs)), 'match_not_confirmed', why)
        rows['m' * 20]['used_for'] = 'other:match'
        self.assertEqual(self.code(mark), 'match_not_confirmed', 'used by another mark')
        rows['m' * 20]['used_for'] = 'k:match'
        self.assertEqual(mark(mark_at=NOW + timedelta(hours=2)), (False, ['m' * 20]), 'the same mark sent again')
        used.add('k:match')
        self.assertEqual(mark(match=None), (False, []), 'a correction of the same matched mark')
        rows['m' * 20].update(used_for=None, kind='failed_check')
        used.clear()
        self.assertEqual(self.code(mark), 'match_not_confirmed', 'not a match')

    def test_capture_marks_the_match_used(self):
        capture = (HR / 'service.py').read_text(encoding='utf-8').split('def capture(')[1].split('\ndef ')[0]
        self.assertIn("match=data.get('attempt_id'),match_key=f'{doc.attendance_key}:match'", capture)
        self.assertIn("face_attempts.use_session(session,employee,f'{doc.attendance_key}:match')", capture)
        self.assertLess(capture.rindex('save(doc)'), capture.index('face_attempts.use_session(session,employee,'))

    def test_the_face_queue_needs_the_registered_face_only(self):
        s = self.m.service
        self.patch(self.m.fs, 'registered', lambda e: e == 'EMP-1')
        self.patch(self.m.fs, 'session_check', lambda *a, **k: self.fail('the queue is not held to a session'))
        self.assertEqual(self.code(lambda: s.team_mark_rules('EMP-2', 'by_hand', True, 'k', queue=True)),
                         'face_not_registered')
        self.assertEqual(s.team_mark_rules('EMP-1', 'by_hand', True, 'k', queue=True), (True, []))
        self.assertEqual(s.team_mark_rules('EMP-1', 'matched', True, 'k', queue=True), (False, []))

    def test_capture_applies_the_rules_before_saving_and_counts_the_mark_after(self):
        source = (HR / 'service.py').read_text(encoding='utf-8')
        capture = source.split('def capture(')[1].split('\ndef ')[0]
        self.assertIn("if status=='Present':", capture)  # always on: no server-wide switch
        self.assertIn("session=data.get('session_attempts')", capture)
        self.assertLess(capture.index('team_mark_rules('), capture.index('save(doc)'))
        self.assertLess(capture.rindex('save(doc)'), capture.index('if allowance:hand_marked('))

    def test_a_hand_mark_is_one_row_of_the_log_uses_its_session_is_reviewed_and_its_photo_checked(self):
        s, f = self.m.service, self.frappe
        recorded, reviewed, used = [], [], []
        self.patch(self.m.attempts, 'record', lambda *a, **k: recorded.append((a, k)) or True)
        self.patch(self.m.attempts, 'use_session', lambda ids, employee, key: used.append((list(ids), employee, key)))
        self.patch(self.m.sync, 'hand_review', lambda user, site: reviewed.append((user, site)))
        doc = Row(name='FAE-1', employee='EMP-1', captured_at=NOW, photo='/private/files/x.jpg')
        s.hand_marked(doc, 'sup@x', 'SITE-1', 'by_hand', None, 'k:hand', session=['a' * 20])
        (args, kw), = recorded
        self.assertEqual((args[0], args[1], args[3], kw['attempt_id'], kw['outcome']),
                         ('EMP-1', 'hand', False, 'k:hand', 'by_hand'))
        self.assertEqual(used, [(['a' * 20], 'EMP-1', 'k:hand')], 'the checks now name the worker, for this mark only')
        self.assertEqual(reviewed, [('sup@x', 'SITE-1')])
        (method, kw), = f.queued
        self.assertEqual(method, 'erpnext_drive_integrations.custom_hr.face_service.check_hand_photo')
        self.assertEqual((kw['entry'], kw['enqueue_after_commit']), ('FAE-1', True))
        recorded.clear()
        f.queued.clear()
        s.hand_marked(doc, 'sup@x', 'SITE-1', 'picked', 0.4, 'k:hand', queue=True)
        self.assertEqual(recorded, [], "the face queue's own decision is not the supervisor's hand mark")
        self.assertEqual(len(f.queued), 1, 'its photo is still checked')


class Session(Base):
    """The developer's review, settled by the coordinator (1 December 2026): "in a row" is per capture session."""

    def counted(self, rows, user='sup@x', site='SITE-1', employee='EMP-1', mark_at=NOW, key='k:hand'):
        return self.m.offline.session_counted(rows, user, site, employee, mark_at, 10, key)

    def test_a_recognition_ends_the_run(self):
        rows = session_log('sup@x', 'SITE-1', 5)
        offline = self.m.offline
        self.assertEqual(len(offline.session_counted(rows, 'sup@x', 'SITE-1', 'EMP-1', NOW, 10, 'k', at(3))), 2)
        f, a = self.frappe, self.m.attempts
        f.db.get_value = lambda *args, **kw: Row(attempts_cleared_at=at(4))
        latest = {'employee': at(30), 'captured_by': at(2)}
        f.get_all = lambda doctype, filters=None, **kw: [latest['employee' if 'employee' in filters else 'captured_by']]
        self.assertEqual(a.last_recognition('EMP-1', 'sup@x', 'SITE-1', NOW), at(2),
                         'the supervisor moved on to another person, recognised')
        latest['captured_by'] = at(40)
        self.assertEqual(a.last_recognition('EMP-1', 'sup@x', 'SITE-1', NOW), at(4), "the worker's own recognition")

    def test_a_recognition_does_not_clear_the_pick_block_nor_the_weekly_hand_marks(self):
        day = 24 * 60
        s = self.m.offline.standing(NOW, [], [at(m) for m in (900, 800, 700, 600, 500)], [], rules(),
                                    cleared_at=at(10), recognised_at=at(10),
                                    hand_marks=[at(3 * day), at(2 * day), at(day)])
        self.assertEqual((s['pick_blocked'], s['hand_marks'], s['reregistration_by_hand_marks']), (True, 3, True))

    def test_only_the_sessions_own_checks_count(self):
        rows = session_log('sup@x', 'SITE-1', 5)
        self.assertEqual(len(self.counted(rows)), 5)
        for change, why in (({'recorded_by': 'other@x'}, 'another supervisor'), ({'site': 'SITE-2'}, 'another site'),
                            ({'employee': 'EMP-2'}, 'another worker'), ({'used_for': 'other:hand'}, 'another mark'),
                            ({'kind': 'pick'}, 'not a failed check'), ({'at': NOW + timedelta(minutes=5)}, 'after it'),
                            ({'at': NOW - timedelta(minutes=11)}, 'outside the session')):
            changed = [dict(rows[0], **change)] + rows[1:]
            self.assertEqual(len(self.counted(changed)), 4, why)
        self.assertEqual(len(self.counted([dict(r, employee='EMP-1', used_for='k:hand') for r in rows])), 5,
                         'the same mark sent again')
        self.assertTrue(self.m.offline.session_open(self.counted(rows), 5))
        self.assertFalse(self.m.offline.session_open(self.counted(rows[:4]), 5))

    def test_the_ids_sent(self):
        ids = self.m.offline.session_ids
        self.assertEqual(ids(None), [])
        self.assertEqual(ids(['a' * 20, 'a' * 20, 'b' * 20]), ['a' * 20, 'b' * 20], 'each check once')
        self.assertEqual(ids(json.dumps(['a' * 20])), ['a' * 20])
        for bad in ('x', ['short'], [7], ['c' * 20 + '!'], [f'{i:020d}' for i in range(51)]):
            self.assertEqual(self.code(lambda: ids(bad)), 'capture_invalid', bad)

    def test_a_server_match_is_kept_by_its_id(self):
        recorded = []
        self.patch(self.m.attempts, 'record', lambda *a, **k: recorded.append((a, k)) or True)
        self.m.fs.server_match('SITE-1', 'sup@x', 'a' * 20, 'EMP-1', 0.61)
        (args, kw), = recorded
        self.assertEqual((args[0], args[1], args[3], args[5], kw['site'], kw['attempt_id']),
                         ('EMP-1', 'match', False, 'sup@x', 'SITE-1', 'a' * 20))

    def test_an_online_check_that_recognised_nobody_is_a_failed_check_of_the_session(self):
        recorded = []
        self.patch(self.m.attempts, 'record', lambda *a, **k: recorded.append((a, k)) or True)
        self.m.fs.session_failed_check('SITE-1', 'sup@x', 'a' * 20, [1.0, 0.0])
        (args, kw), = recorded
        self.assertEqual((args[0], args[1], args[3], args[5], kw['site'], kw['attempt_id'], kw['probe']),
                         (None, 'failed_check', False, 'sup@x', 'SITE-1', 'a' * 20, [1.0, 0.0]))

    def test_the_session_names_the_worker_once_used(self):
        f, a = self.frappe, self.m.attempts
        f.get_all = lambda doctype, filters=None, pluck=None, **k: ['ROW-1', 'ROW-2'] if pluck == 'name' else []
        a.use_session(['a' * 20, 'b' * 20], 'EMP-1', 'k:hand')
        self.assertEqual(f.set_values, [(a.LOG, 'ROW-1', {'employee': 'EMP-1', 'used_for': 'k:hand'}),
                                        (a.LOG, 'ROW-2', {'employee': 'EMP-1', 'used_for': 'k:hand'})])
        attempt = json.loads((HR / 'doctype/field_face_attempt/field_face_attempt.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in attempt['fields']}
        self.assertIn('used_for', fields)
        self.assertFalse(fields['employee'].get('reqd'), 'an online session check names no worker yet')


# ---------- 2. no face switch: always on, at every site (owner, 1 December 2026) ----------

class SiteSwitch(Base):
    def test_the_rules_apply_at_every_site_with_no_switch(self):
        # The owner, 1 December 2026: "go with what my colleague wanted": team (field) attendance is by face at every
        # site from day one; and, after the legal opinion, there is no server-wide switch either. The own check-in
        # setting stays per site.
        fs, s = self.m.fs, self.m.service
        self.assertFalse(hasattr(fs, 'site_face_on'), 'no per-site face switch')
        self.assertFalse(hasattr(fs, 'enabled'), 'no server-wide face switch')
        self.assertFalse(hasattr(s, 'face_rules_on'))
        # P172 (owner, 2 December 2026): the own check-in's site switch is gone too: every own check-in is checked.
        self.assertFalse(hasattr(fs, 'own_face_required'), 'no own check-in face switch')

    def test_the_site_switch_and_its_owner_only_guard_are_gone(self):
        self.assertFalse(hasattr(self.m.offline, 'site_face_switch'))
        self.assertNotIn('face_switch_owner_only', self.m.offline.CODES)
        guards = (HR / 'guards.py').read_text(encoding='utf-8')
        self.assertNotIn('check_face_switch', guards)
        self.assertNotIn('face_attendance', guards)
        api = (HR / 'API.md').read_text(encoding='utf-8')
        self.assertNotIn('face_switch_owner_only', api)
        for module in ('face_service', 'face_sync', 'service', 'api', 'face_offline'):
            text = (HR / f'{module}.py').read_text(encoding='utf-8')
            self.assertNotIn('site_face_on', text, module)
            self.assertNotIn("'face_attendance'", text, module)

    def test_the_site_fields(self):
        site = json.loads((HR / 'doctype/field_site/field_site.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in site['fields']}
        self.assertNotIn('face_attendance', fields, 'no per-site face switch')
        self.assertNotIn('face_attendance', site['field_order'])
        for gone in ('own_checkin_face', 'self_photo_optional'):  # P172: photo self check-in everywhere
            self.assertNotIn(gone, fields)
            self.assertNotIn(gone, site['field_order'])

    def test_bootstrap_gives_face_on_always_true(self):
        api = (HR / 'api.py').read_text(encoding='utf-8')
        boot = api.split('def bootstrap(')[1].split('\ndef ')[0]
        self.assertIn('face_on=True', boot)
        self.assertIn('face_on=face_on,', boot)
        self.assertIn('self_photo_required=True,own_face_required=True', boot)  # P172: always, same shape


# ---------- 3. the phone's synced captures ----------

class Synced(Base):
    def setUp(self):
        super().setUp()
        s, fs = self.m.sync, self.m.fs
        self.face_on()
        self.patch(s, 'require_site', lambda name: Row(name='SITE-1', latitude=1, longitude=2, radius_m=100))
        self.patch(s, 'site_access', lambda site, role, user: True)
        self.patch(s, 'own_worker', lambda *a, **k: True)
        self.patch(fs, 'live_step_passed', lambda site, step: 0)
        self.patch(self.m.service, 'decode_photo', lambda photo: b'jpeg')
        self.patch(self.m.service, 'fail_rule', lambda fn, *a, **k: (1, 2, 5, False) if k else (1, 2, 5))  # P215: team_fenced
        self.patch(self.m.service, 'shift_details', lambda site, shift, at=None: {'name': 'Day Shift',
                                                                                  'attendance_date': '2026-12-01'})
        self.patch(self.m.sync.face_queue, '_save', lambda doc: self.fail('nothing is stored'))
        self.registered = {'EMP-1'}
        self.patch(fs, 'registered', lambda e: e in self.registered)
        self.log = []
        self.patch(self.m.attempts, 'session_rows', lambda ids: [r for r in self.log if r['attempt_id'] in ids])
        self.frappe.db.exists = lambda doctype, filters=None, **k: doctype == 'Employee'

    def item(self, phone, taken=NOW - timedelta(hours=1), session=None):
        return dict(capture_id='c' * 20, site='SITE-1', shift='Day Shift', photo='x', phone=phone,
                    device_captured_at=str(taken), gps_captured_at=str(taken), clock_offset_s=0,
                    session_attempts=session)

    def result(self, item, phone=None):
        return self.m.sync._guarded(item, 'sup@x', phone or Row(name='PHONE-1', synced_up_to=NOW - timedelta(days=1)),
                                    rules(), None, set())

    def test_a_phone_that_had_not_synced_for_the_days_marks_nobody(self):
        out = self.result(self.item({'recognised': 'EMP-1'}), Row(name='PHONE-1', synced_up_to=NOW - timedelta(days=3)))
        self.assertEqual((out['result'], out['code']), ('refused', 'phone_sync_too_old'))
        check = self.m.offline.sync_fresh
        self.assertEqual(self.code(lambda: check(NOW, NOW - timedelta(days=2, minutes=1), 2)), 'phone_sync_too_old')
        self.assertIsNone(self.code(lambda: check(NOW, NOW - timedelta(days=2), 2)))
        self.assertIsNone(self.code(lambda: check(NOW, None, 2)), 'nothing to measure from')

    def test_no_mark_for_a_worker_without_a_registered_face(self):
        self.registered.clear()
        self.assertEqual(self.result(self.item({'recognised': 'EMP-1'}))['code'], 'face_not_registered')

    def test_by_hand_and_a_picked_name_only_with_their_sessions_failed_checks(self):
        taken = NOW - timedelta(hours=1)
        self.log = session_log('sup@x', 'SITE-1', 4, mark_at=taken, employee='EMP-1')
        ids = [r['attempt_id'] for r in self.log]
        self.assertEqual(self.result(self.item({'by_hand': 'EMP-1'}, session=ids))['code'], 'mark_by_hand_not_open')
        self.assertEqual(self.result(self.item({'picked': 'EMP-1', 'picked_score': 0.5}))['code'],
                         'mark_by_hand_not_open', 'no session sent')
        self.log = session_log('sup@x', 'SITE-1', 5, mark_at=taken, employee='EMP-1')
        ids = [r['attempt_id'] for r in self.log]
        rule = self.m.sync._face_rules
        claim = {'how': 'by_hand', 'employee': 'EMP-1'}
        allowance, counted = rule(claim, Row(synced_up_to=NOW), taken, True, rules(), 'k:hand', 'sup@x', 'SITE-1', ids)
        self.assertEqual((allowance, len(counted)), (True, 5))
        self.assertEqual(self.code(lambda: rule(claim, Row(), taken, True, rules(), 'k:hand', 'eng@x', 'SITE-1', ids)),
                         'mark_by_hand_not_open', "another person's checks")
        self.assertEqual(rule(dict(claim, how='recognised'), Row(), taken, True, rules(), 'k:hand', 'sup@x', 'SITE-1'),
                         (False, []))

    def test_the_session_is_measured_to_the_captures_time(self):
        self.log = session_log('sup@x', 'SITE-1', 5, mark_at=at(90), employee='EMP-1')
        ids = [r['attempt_id'] for r in self.log]
        rule = self.m.sync._face_rules
        claim = {'how': 'picked', 'employee': 'EMP-1'}
        self.assertTrue(rule(claim, Row(), at(90), True, rules(), 'k:hand', 'sup@x', 'SITE-1', ids)[0])
        self.assertEqual(self.code(lambda: rule(claim, Row(), NOW, True, rules(), 'k:hand', 'sup@x', 'SITE-1', ids)),
                         'mark_by_hand_not_open', 'the checks were long before this capture')

    def test_an_offline_attempt_keeps_the_site_it_was_made_at(self):
        s = self.m.sync
        recorded = []
        self.patch(self.m.attempts, 'record', lambda *a, **k: recorded.append(k) or True)
        self.patch(s, '_mark_by_hand_notice', lambda *a: None)
        self.patch(self.m.fs, 'worker_site', lambda e: 'SITE-HOME')
        out = s._attempt({'attempt_id': 'a' * 20, 'employee': 'EMP-1', 'device_at': str(at(30)), 'site': 'SITE-1'},
                         'sup@x', rules(), set())
        self.assertEqual((out['result'], recorded[0]['site']), ('counted', 'SITE-1'))

    def test_every_site_follows_the_rules_whatever_an_old_site_value_says(self):
        # The owner, 1 December 2026: no per-site switch. A value the removed field left in the database is never read.
        self.patch(self.m.sync, 'require_site', lambda name: Row(name='SITE-1', latitude=1, longitude=2,
                                                                 radius_m=100, face_attendance=0))
        self.registered.clear()
        self.assertEqual(self.result(self.item({'by_hand': 'EMP-1'}))['code'], 'face_not_registered')
        self.registered.add('EMP-1')
        self.assertEqual(self.result(self.item({'by_hand': 'EMP-1'}), Row(name='PHONE-1',
                         synced_up_to=NOW - timedelta(days=3)))['code'], 'phone_sync_too_old')

    def test_a_hand_mark_or_pick_synced_is_counted_as_one(self):
        capture = ast.get_source_segment(*self.source('face_sync', '_capture'))
        self.assertIn("allowance, session = _face_rules(", capture)
        self.assertIn("face_attempts.use_session(session, claim['employee'], hand_key)", capture)
        self.assertLess(capture.index('_face_rules('), capture.index('face_queue._save(doc)'))
        self.assertIn('face_offline.HAND, captured_at, False, \'Phone sync\'', capture)
        self.assertIn('attempt_id=hand_key', capture)
        self.assertIn('hand_review(user, site.name)', capture)

    def source(self, module, name):
        text = (HR / f'{module}.py').read_text(encoding='utf-8')
        node = next(n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef) and n.name == name)
        return text, node


# ---------- the online pick (owner, 1 December 2026: picking a name is part of the allowance) ----------

class OnlinePick(Base):
    def setUp(self):
        super().setUp()
        fs = self.m.fs
        for name, value in (('require_user', lambda: 'sup@x'),
                            ('require_face_taker', lambda site, user: None), ('live_step_passed', lambda s, l: 0),
                            ('engine', lambda: Row(model_id='m')), ('rules', lambda: rules()),
                            ('all_rules', lambda: rules()),
                            ('recordable', lambda site, user, employees, shift=None: set(employees))):
            self.patch(fs, name, value)
        self.patch(self.m.service, 'decode_photo', lambda photo: b'jpeg')
        self.result = {'decision': 'none', 'employee': None, 'candidates': [], 'deployed': 3, 'not_enrolled': 0,
                       'needs_re_enrolment': 0, 'picked_score': 0.2, 'probe': [1.0, 0.0]}
        self.patch(fs, 'recognise', lambda *a, **k: dict(self.result))
        self.recorded, self.picks = [], []
        self.patch(self.m.attempts, 'record', lambda *a, **k: self.recorded.append((a, k)) or True)
        self.patch(fs, 'pick_check', lambda *a, **k: self.picks.append(a) or {'outcome': 'no_match', 'standing': {}})
        self.standing = {'mark_by_hand': False, 'pick_blocked': False, 'failed_checks_recent': 2,
                         'failed_checks_limit': 5}
        self.patch(self.m.attempts, 'standing', lambda e, r, now=None: self.standing)

    def identify(self, employee='EMP-1', session=None):
        return self.m.fs.identify('SITE-1', 'photo', employee=employee, attempt_id='a' * 20, session_attempts=session)

    def test_a_pick_without_its_sessions_failed_checks_is_refused(self):
        self.patch(self.m.attempts, 'session_rows', lambda ids: session_log('sup@x', 'SITE-1', 4))
        self.assertEqual(self.code(lambda: self.identify(session=['b' * 20])), 'mark_by_hand_not_open')
        self.assertEqual((self.recorded, self.picks), ([], []), 'no pick')

    def test_once_the_session_opens_it_the_pick_goes_on_and_the_pick_block_still_applies(self):
        self.patch(self.m.attempts, 'session_rows', lambda ids: session_log('sup@x', 'SITE-1', 5))
        self.assertIn('pick', self.identify(session=['b' * 20]))
        self.assertEqual(len(self.picks), 1)
        self.standing['pick_blocked'] = True
        self.assertEqual(self.code(lambda: self.identify(session=['b' * 20])), 'pick_blocked')

    def test_a_check_that_recognises_nobody_is_kept_as_a_failed_check_of_the_session(self):
        failed = []
        self.patch(self.m.fs, 'session_failed_check', lambda site, user, attempt_id, probe=None, *rest:
                   failed.append((site, user, attempt_id, probe)))
        self.identify(employee=None)
        self.assertEqual(failed, [('SITE-1', 'sup@x', 'a' * 20, [1.0, 0.0])])
        failed.clear()
        matched = []
        self.patch(self.m.fs, 'server_match', lambda site, user, attempt_id, employee, score=None:
                   matched.append((site, user, attempt_id, employee)))
        self.result.update(decision='match', employee='EMP-1', candidates=[('EMP-1', 0.6)])
        self.identify(employee=None)
        self.assertEqual(failed, [], 'a recognition is no failed check')
        self.assertEqual(matched, [('SITE-1', 'sup@x', 'a' * 20, 'EMP-1')], 'it is kept to back the mark')
        matched.clear()
        self.patch(self.m.fs, 'recordable', lambda site, user, employees, shift=None: set())
        self.identify(employee=None)
        self.assertEqual(matched, [], "another team's worker backs nothing")
        self.assertEqual(len(failed), 1)

    # ---------- P354: the attempt rows keep the score and why a check failed, on the server only ----------

    def kept(self):
        (args, kw), = self.recorded
        self.recorded.clear()
        return args[1], kw['outcome'], kw['score']

    def test_a_match_row_keeps_the_winning_score(self):
        self.result.update(decision='match', employee='EMP-1', candidates=[('EMP-1', 0.61), ('EMP-2', 0.3)])
        self.identify(employee=None)
        self.assertEqual(self.kept(), ('match', 'match', 0.61))

    def test_each_failed_check_keeps_its_reason_and_the_best_score(self):
        face = self.m.fs.face
        for change, expected in (
                (dict(decision='none', note=face.PHOTO_OF_A_PHOTO, live=0.1), 'photo_of_photo'),
                (dict(decision='uncertain', note=face.NOT_SURE_LIVE, candidates=[('EMP-1', 0.66)]), 'not_live'),
                (dict(decision='uncertain', candidates=[('EMP-2', 0.42), ('EMP-1', 0.4)]), 'uncertain'),
                (dict(decision='none'), 'none')):
            base = {k: v for k, v in self.result.items() if k not in ('note', 'live')}
            self.result = {**base, 'candidates': [], **change}
            self.identify(employee=None)
            best = change.get('candidates', [(None, None)])[0][1]
            self.assertEqual(self.kept(), ('failed_check', expected, best), expected)
        self.patch(self.m.fs, 'recordable', lambda site, user, employees, shift=None: {'EMP-1'})
        self.result = dict(self.result, decision='match', employee='EMP-9', candidates=[('EMP-9', 0.62), ('EMP-1', 0.3)])
        answer = self.identify(employee=None)
        self.assertEqual(self.kept(), ('failed_check', 'other_team', 0.62), "the engine's best, before the team filter")
        self.assertEqual((answer['candidates'], answer['employee']), ([], None))
        self.assertNotIn('0.62', json.dumps(answer), 'the score stays on the server')
        self.result = dict(self.result, decision='uncertain', employee=None, candidates=[('EMP-9', 0.44), ('EMP-1', 0.41)])
        answer = self.identify(employee=None)
        self.assertEqual(self.kept(), ('failed_check', 'uncertain', 0.44), 'a nearer face outside the list counts')
        self.assertEqual([c['employee'] for c in answer['candidates']], ['EMP-1'])

    def test_every_engine_note_has_its_own_reason(self):
        # A new note in face.py must get its own reason here, never fall back silently to uncertain / none.
        face = self.m.fs.face
        named = re.findall(r"'note':\s*([^,}]+)", (HR / 'face.py').read_text(encoding='utf-8'))
        self.assertTrue(named and all(n.strip().isidentifier() for n in named), f'every note is a constant: {named}')
        notes = {getattr(face, n.strip()) for n in named}
        self.assertEqual(notes, {face.PHOTO_OF_A_PHOTO, face.NOT_SURE_LIVE})
        self.assertEqual(set(self.m.fs.FAILED_REASONS), notes | {self.m.fs.OTHER_TEAM})
        self.assertEqual(sorted(self.m.fs.FAILED_REASONS.values()), ['not_live', 'other_team', 'photo_of_photo'])

    def test_the_phone_answer_carries_no_reason_or_score_and_production_no_live_score(self):
        self.result.update(decision='uncertain', note=self.m.fs.face.NOT_SURE_LIVE, live=0.4,
                           candidates=[('EMP-1', 0.66)])
        for trial in (False, True):
            self.patch(self.m.fs, 'trial_site', lambda trial=trial: trial)
            answer = self.identify(employee=None)
            self.assertEqual(self.kept()[1], 'not_live', 'the row keeps the reason')
            self.assertEqual(set(answer) - {'live'}, {'decision', 'employee', 'candidates', 'deployed', 'not_enrolled',
                                                       'needs_re_enrolment', 'note'})
            self.assertEqual('live' in answer, trial, 'the live score only on the trial site')
            self.assertNotIn('outcome', answer)
            self.assertNotIn('score', answer)

    def test_a_pick_always_needs_its_session_no_site_decides_otherwise(self):
        # The owner, 1 December 2026: identification runs only where face attendance is on, and there the rules
        # always apply; the old "picking as today" path (refused with mark_by_hand) is gone.
        self.patch(self.m.attempts, 'session_rows', lambda ids: [])
        self.standing['mark_by_hand'] = True
        self.assertEqual(self.code(self.identify), 'mark_by_hand_not_open')
        identify = ast.get_source_segment(*Synced.source(self, 'face_service', 'identify'))
        self.assertNotIn("'mark_by_hand')", identify)
        self.assertNotIn('face_rules', identify)

    def test_the_hourly_limit_never_opens_marking_by_hand(self):
        for module in ('face_service', 'face_sync', 'service', 'face_offline'):
            text = (HR / f'{module}.py').read_text(encoding='utf-8')
            for line in text.splitlines():
                if 'limit_reached' in line:
                    self.assertNotIn('by_hand', line, module)
        self.assertNotIn('limit_reached', ast.get_source_segment(
            (HR / 'face_offline.py').read_text(encoding='utf-8'),
            next(n for n in ast.walk(ast.parse((HR / 'face_offline.py').read_text(encoding='utf-8')))
                 if isinstance(n, ast.FunctionDef) and n.name == 'team_mark')))


# ---------- 4(a). the hand-mark photo, compared afterwards ----------

class HandPhoto(Base):
    def setUp(self):
        super().setUp()
        fs, f = self.m.fs, self.frappe
        f.db.get_value = lambda *a, **k: Row(employee='EMP-1', site='SITE-1', photo='/private/files/x.jpg',
                                             face_chosen_by='by_hand', attendance_key='k' * 64)
        f.get_all = lambda *a, **k: ['FILE-1']
        f.get_doc = lambda doctype, name: types.SimpleNamespace(get_content=lambda: b'jpeg')
        self.told, self.kept = [], []
        self.patch(fs, 'load', lambda conf: Row(model_id='m'))
        self.patch(fs, 'rules', lambda: rules())
        self.patch(fs, 'site_approvers', lambda site: ['pm@x'])
        self.patch(fs, 'tell', lambda people, title, *a, **k: self.told.append((people, title, a)))
        self.patch(self.m.attempts, 'keep_probe', lambda key, probe: self.kept.append(key))

    def written(self):
        return [a[2] for a in self.frappe.set_values if a[0] == 'Field Attendance Entry']

    def test_a_photo_below_the_line_marks_the_entry_and_tells_the_project_manager(self):
        self.patch(self.m.fs, 'own_face_score', lambda model, jpeg, employee: (0.21, 0.9, [1.0]))
        self.assertEqual(self.m.fs.check_hand_photo('FAE-1'), 'Does not match')
        self.assertEqual(self.written(), [{'hand_photo_check': 'Does not match', 'hand_photo_mismatch': 1}])
        (people, title, link), = self.told
        self.assertEqual((people, link), (['pm@x'], ('Field Attendance Entry', 'FAE-1')))
        self.assertEqual(title, 'A hand-marked photo does not look like the worker’s registered face')
        for word in ('0.21', 'score', 'template'):
            self.assertNotIn(word, title)
        self.assertEqual(self.kept, ['k' * 64 + ':hand'], 'its face numbers for a re-registration')

    def test_a_matching_photo_is_recorded_and_nobody_is_told(self):
        self.patch(self.m.fs, 'own_face_score', lambda model, jpeg, employee: (0.62, 0.9, [1.0]))
        self.assertEqual(self.m.fs.check_hand_photo('FAE-1'), 'Matches')
        self.assertEqual(self.written(), [{'hand_photo_check': 'Matches', 'hand_photo_mismatch': 0}])
        self.assertEqual(self.told, [])

    def test_no_engine_is_not_checked_and_never_fails_the_mark(self):
        fs = self.m.fs

        def missing(conf):
            raise fs.EngineMissing('off')
        self.patch(fs, 'load', missing)
        self.assertEqual(fs.check_hand_photo('FAE-1'), 'Not checked')
        self.assertEqual(self.written(), [{'hand_photo_check': 'Not checked', 'hand_photo_mismatch': 0}])
        self.assertEqual(self.told, [])

    def test_no_clear_face_is_flagged(self):
        def unclear(model, jpeg, employee):
            raise ValueError('no face')
        self.patch(self.m.fs, 'own_face_score', unclear)
        self.assertEqual(self.m.fs.check_hand_photo('FAE-1'), 'No clear face')
        self.assertEqual(self.written()[0]['hand_photo_mismatch'], 1)

    def test_the_entry_fields(self):
        entry = json.loads((HR / 'doctype/field_attendance_entry/field_attendance_entry.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in entry['fields']}
        self.assertEqual((fields['hand_photo_mismatch']['fieldtype'], fields['hand_photo_mismatch']['read_only']),
                         ('Check', 1))
        self.assertEqual(fields['hand_photo_check']['options'], '\nMatches\nDoes not match\nNo clear face\nNot checked')
        for name in ('hand_photo_check', 'hand_photo_mismatch'):
            self.assertIn(name, entry['field_order'])
        api = (HR / 'api.py').read_text(encoding='utf-8')
        for endpoint in ('def entry(', 'def approvals('):
            self.assertIn("'hand_photo_mismatch'", api.split(endpoint)[1].split('\ndef ')[0], endpoint)
        attempt = json.loads((HR / 'doctype/field_face_attempt/field_face_attempt.json').read_text(encoding='utf-8'))
        kind = next(f for f in attempt['fields'] if f['fieldname'] == 'kind')
        self.assertIn('hand', kind['options'].split('\n'))


# ---------- 4(b). always the project manager's approval ----------

class Approval(Base):
    def setUp(self):
        super().setUp()
        s = self.m.service
        self.approved = []
        self.frappe.db.get_value = lambda *a, **k: 0  # a site that approves automatically
        self.patch(s, 'existing_attendance', lambda doc: False)
        self.patch(s, 'lock_employee', lambda e: None)
        self.patch(s, 'hr_attendance', lambda doc: self.approved.append(doc.name))
        self.patch(s, 'save', lambda doc: None)

    def entry(self, chosen):
        return Doc(name='FAE-1', site='SITE-1', employee='EMP-1', captured_offline=0, face_chosen_by=chosen,
                   revision=1)

    def test_a_hand_mark_waits_at_every_site(self):
        s = self.m.service
        self.assertFalse(s.approve_without_review(self.entry('by_hand')))
        self.assertEqual(self.approved, [])

    def test_a_picked_name_waits_at_every_site(self):
        s = self.m.service
        self.assertFalse(s.approve_without_review(self.entry('picked')))
        self.assertTrue(s.approve_without_review(self.entry('matched')))
        self.assertEqual(len(self.approved), 1)


# ---------- the supervisor review ----------

class Review(Base):
    def setUp(self):
        super().setUp()
        fs = self.m.fs
        self.told, self.raised = [], []
        self.patch(fs, 'all_rules', lambda: rules())
        self.patch(fs, 'hr_managers', lambda: ['hr@x'])
        self.patch(fs, 'site_approvers', lambda site: ['pm@x'])
        self.patch(fs, 'tell', lambda people, title, *a, **k: self.told.append((sorted(people), title)))
        self.hands = 2
        self.patch(self.m.attempts, 'hand_count', lambda user, since: self.hands)
        self.frappe.db.count = lambda doctype, filters=None: 20 if doctype == 'Field Attendance Entry' else 0
        alerts = types.ModuleType('erpnext_drive_integrations.admin_alerts.api')
        alerts.enabled = lambda: True
        alerts.validate = lambda value: value
        alerts.upsert = lambda module, value: self.raised.append(value)
        self.saved_alerts = sys.modules.get(alerts.__name__)
        sys.modules[alerts.__name__] = alerts

    def tearDown(self):
        super().tearDown()
        if self.saved_alerts is None:
            sys.modules.pop('erpnext_drive_integrations.admin_alerts.api', None)
        else:
            sys.modules['erpnext_drive_integrations.admin_alerts.api'] = self.saved_alerts

    def test_at_the_percent_the_review_opens_an_exception(self):
        # P156 merged: the exception (attendance_exception.open_supervisor_review) tells HR and the admin and keeps
        # it to one per supervisor in a rolling 7 days; its own tests cover that.
        from erpnext_drive_integrations.custom_hr import attendance_exception
        opened = []
        self.patch(attendance_exception, 'open_supervisor_review', lambda *a: opened.append(a) or 'EXC-1')
        self.assertEqual(self.m.sync.hand_review('sup@x', 'SITE-1'), 'EXC-1', '2 of 20 is 10 %')
        self.assertEqual(opened, [('sup@x', 'SITE-1', 2, 20, 10.0, NOW - timedelta(days=7), NOW)])

    def test_below_the_percent_nothing(self):
        self.hands = 1
        self.assertFalse(self.m.sync.hand_review('sup@x', 'SITE-1'))
        self.assertEqual(self.told, [])
        self.assertFalse(self.m.offline.review_reached(1, 20, 10))
        self.assertTrue(self.m.offline.review_reached(2, 20, 10))
        self.assertTrue(self.m.offline.review_reached(3, 0, 10), 'offline hand marks not yet in an entry')
        self.assertFalse(self.m.offline.review_reached(0, 0, 10))

    def test_a_due_review_opens_one_supervisor_review_exception(self):
        # P156 merged (owner, 1 December 2026): one review, and it is an exception for HR and the admin. The review
        # line (10) decides when; the exception records the supervisor's own share (2 of 20 = 10.0 %).
        from erpnext_drive_integrations.custom_hr import attendance_exception
        opened = []
        self.patch(attendance_exception, 'open_supervisor_review', lambda *a: opened.append(a) or 'EXC-1')
        self.assertEqual(self.m.sync.supervisor_review_due('sup@x', 'SITE-1', 2, 20, 10, NOW - timedelta(days=7), NOW),
                         'EXC-1')
        self.assertEqual(opened, [('sup@x', 'SITE-1', 2, 20, 10.0, NOW - timedelta(days=7), NOW)])
        self.m.sync.supervisor_review_due('sup@x', 'SITE-1', 3, 0, 10, NOW - timedelta(days=7), NOW)
        self.assertEqual(opened[-1][4], 100.0, 'hand marks not yet in an entry count as all of them')

    def test_the_review_acts_in_one_function_with_the_agreed_arguments(self):
        # The coordinator, 1 December 2026: after the merge with P156 this opens a "Supervisor review" exception.
        import inspect
        self.assertEqual(list(inspect.signature(self.m.sync.supervisor_review_due).parameters),
                         ['supervisor', 'site', 'hand_marks', 'team_marks', 'percent', 'window_from', 'window_to'])
        seen = []
        self.patch(self.m.sync, 'supervisor_review_due', lambda *a: seen.append(a) or True)
        self.assertTrue(self.m.sync.hand_review('sup@x', 'SITE-1'))
        self.assertEqual(seen, [('sup@x', 'SITE-1', 2, 20, 10, NOW - timedelta(days=7), NOW)], 'a rolling 7 days')

    def test_the_older_picks_watch_is_gone(self):
        self.assertNotIn('supervisor_watch_percent', self.m.settings.BY_KEY)
        self.assertFalse(hasattr(self.m.sync, 'watch'))
        definition = json.loads((HR / 'doctype/field_face_settings/field_face_settings.json').read_text(encoding='utf-8'))
        self.assertNotIn('supervisor_watch_percent', definition['field_order'])


# ---------- 6. the own check-in face ----------

class OwnFace(Base):
    def setUp(self):
        super().setUp()
        fs = self.m.fs
        self.patch(fs, 'engine', lambda: Row(model_id='m'))
        self.patch(fs, 'rules', lambda: rules())
        self.registered = True
        self.patch(fs, 'registered', lambda e: self.registered)
        self.score = (0.62, 0.95, [1.0])
        self.patch(fs, 'own_face_score', lambda model, jpeg, employee: self.score)

    def check(self):
        return self.m.fs.check_own_face('EMP-1', b'jpeg')

    def test_the_selfie_must_match_the_persons_own_registered_face(self):
        self.assertEqual(self.check(), 0.62)
        self.score = (0.30, 0.95, [1.0])
        self.assertEqual(self.code(self.check), 'own_face_not_matched')
        self.score = (0.62, 0.10, [1.0])
        self.assertEqual(self.code(self.check), 'not_live')
        self.score = None
        self.assertEqual(self.code(self.check), 'face_not_registered', 'registered with an older model')
        self.registered = False
        self.assertEqual(self.code(self.check), 'face_not_registered')

    def test_self_capture_checks_it_at_every_site(self):
        source = (HR / 'service.py').read_text(encoding='utf-8')
        own = source.split('def self_capture(')[1].split('\ndef ')[0]
        self.assertIn('photo,proof,own_score=own_photo_proof(data,employee)', own)
        self.assertLess(own.index('own_photo_proof('), own.index('save(doc)'))
        own = source.split('def own_photo_proof(')[1].split('\ndef ')[0]  # the selfie and the face, shared
        self.assertIn("fail_rule(domain.own_photo_needed,False,bool(data.get('photo')))", own, 'a selfie, always')
        self.assertIn('own_score=face_service.check_own_face(employee,photo)', own)
        self.assertNotIn('self_photo_optional', own)


# ---------- 7. the codes and the papers ----------

class Codes(Base):
    def test_every_new_code_is_listed_and_documented(self):
        api = (HR / 'API.md').read_text(encoding='utf-8')
        for code in ('face_not_registered', 'face_needed', 'mark_by_hand_not_open', 'phone_sync_too_old',
                     'own_face_not_matched', 'worker_has_no_site'):
            self.assertIn(code, self.m.offline.CODES)
            self.assertIn(f'`{code}`', api, code)
        decisions = (ROOT / 'docs/decisions.md').read_text(encoding='utf-8')
        entry = decisions.split('## 2026-12-01')[1].split('\n## ')[0]
        self.assertIn('(P155)', entry)
        self.assertIn('my objective is to fully automate field attendance', entry)


if __name__ == '__main__':
    unittest.main()
