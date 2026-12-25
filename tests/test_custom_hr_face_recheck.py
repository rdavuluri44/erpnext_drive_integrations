"""custom-hr: the server's re-check of a synced face capture runs in the background (P158 point 6(b), the developer's
S11 on #225), with the fixes of its two independent reviews.

face_sync checks every rule that needs no photo, stores each capture as `Checking` and answers at once. After the
request commits, one drain job per site is asked for (`drain_site`, the `short` queue; no scheduler needed); a drain
still waiting takes the new captures, and one already running gets a follow-up. The job takes every capture that is
due there, each with its own lock and commit, locks the capture and its worker before reading anything else, reads
the stored photo with the same model and the rules in force when the capture arrived, and decides it once. The try
is counted and committed before the photo is read; any failure, a deadlock included, keeps the try counted and the
lease brings the capture back; after `recheck_tries` it waits for the project manager (`server_check_failed`) and
the admin is alerted. The services run for real with Frappe and the records faked (the harness of
test_custom_hr_face_rules.py). What only the test site can show (two drains at once, a long history, a forced
deadlock) is listed in the promotion plan.
"""
import importlib
import json
import sys
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))  # the bench has a top-level `tests` package of its own, which wins over ours
from test_custom_hr_face_rules import Base, Doc, NOW, Refused, Row, rules, session_log  # noqa: E402

HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
DRAIN = 'erpnext_drive_integrations.custom_hr.face_sync.drain_site'
QUEUE = 'Field Face Capture'
ENROLMENT = 'Field Face Enrolment'
CLAIM = {'employee': 'EMP-1', 'recognised': 'EMP-1', 'how': 'recognised', 'score': 0.9, 'picked_score': None}
AGREES = {'decision': 'match', 'employee': 'EMP-1', 'score': 0.9, 'registration_score': 0.9, 'live': 0.95}


class Overloaded(Refused):
    pass


class Harness(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import face_phone, face_queue, handshake
        cls.m.phone, cls.m.queue, cls.m.handshake = face_phone, face_queue, handshake

    def setUp(self):
        super().setUp()
        f = self.frappe
        f.local.face_recheck_queued = None
        f.flags = Doc()
        f.set_user = lambda user: setattr(f.session, 'user', user)
        f.session.user = 'sup@x'
        f.generate_hash = lambda length=10: 'h' * length
        self.callbacks, self.saved, self.told, self.alerts = [], [], [], []
        f.db.after_commit = types.SimpleNamespace(add=self.callbacks.append)
        self.patch(self.m.fs, 'all_rules', lambda: rules())
        self.patch(self.m.queue, '_save', lambda doc: self.saved.append(dict(doc)) or doc)
        self.patch(self.m.queue, 'tell_approvers', lambda doc, user: self.told.append(user))
        self.patch(self.m.phone, 'alert', lambda key, title, detail, **k: self.alerts.append(key))
        self.patch(self.m.sync, 'add_to_date', lambda d, hours=0, minutes=0, **k: d + timedelta(hours=hours,
                                                                                               minutes=minutes))
        self.status = {}
        self.patch(self.m.sync, '_job_status', lambda job_id: self.status.get(job_id))

    def commit(self):
        """What Frappe runs after the request commits."""
        for callback in list(self.callbacks):
            callback()
        self.callbacks.clear()

    def kept(self, call):
        """The values written with db.set_value (no version row) for the capture, merged."""
        out = {}
        for args in call:
            if args[0] == QUEUE and len(args) > 2 and isinstance(args[2], dict):
                out.update(args[2])
        return out

    def capture(self, **values):
        claim = values.pop('claim', CLAIM)
        base = dict(name='FFC-1', capture_id='c' * 20, state='Checking', captured_by='sup@x', site='SITE-1',
                    captured_at=NOW - timedelta(hours=1), claimed_employee=claim['employee'], reason=None, note='',
                    check_tries=1, face_phone='PHONE-1', taken_long_ago=0, entry=None, employee=None, result=None,
                    phone_claim=json.dumps({'claim': claim, 'app_version': '1.4.0',
                                            'limits': {'match_line': 0.5}}), phone_points=None)
        base.update(values)
        return Doc(base)


# ---------- the sync's part: stored as Checking, one drain asked for per site ----------

class Arrival(Harness):
    def setUp(self):
        super().setUp()
        s, fs, svc = self.m.sync, self.m.fs, self.m.service
        self.patch(s, 'require_site', lambda name: Row(name=name, latitude=1, longitude=2, radius_m=100))
        self.patch(s, 'site_access', lambda site, role, user: True)
        self.patch(s, 'own_worker', lambda *a, **k: True)
        self.patch(fs, 'live_step_passed', lambda site, step: 0)
        self.patch(fs, 'points_for', lambda *a: [[1.0, 2.0]] * 5)
        self.patch(fs, 'registered', lambda e: True)
        self.patch(svc, 'decode_photo', lambda photo: b'jpeg')
        self.patch(svc, 'fail_rule', lambda fn, *a, **k: (1, 2, 5, False) if k else (1, 2, 5))  # P215: team_fenced
        self.patch(svc, 'shift_details', lambda site, shift, at=None: {'name': 'Day Shift',
                                                                       'attendance_date': '2026-12-01'})
        self.patch(self.m.queue, 'keep_photo', lambda doc, photo: doc.__setitem__('photo', '/private/face.jpg'))
        self.log = session_log('sup@x', 'SITE-1', 5, mark_at=NOW - timedelta(hours=1), employee='EMP-1')
        self.patch(self.m.attempts, 'session_rows', lambda ids: [r for r in self.log if r['attempt_id'] in ids])
        self.recorded, self.used, self.reviewed = [], [], []
        self.patch(self.m.attempts, 'record', lambda *a, **k: self.recorded.append((a, k)) or True)
        self.patch(self.m.attempts, 'use_session', lambda ids, employee, key: self.used.append((list(ids), key)))
        self.patch(s, 'hand_review', lambda user, site: self.reviewed.append((user, site)))
        self.frappe.db.exists = lambda doctype, filters=None, **k: doctype == 'Employee'
        names = iter(f'FFC-{i}' for i in range(1, 100))
        self.frappe.get_doc = lambda values, *a: Doc(values, name=next(names))

    def item(self, phone, cid='c', site='SITE-1', session=None):
        taken = NOW - timedelta(hours=1)
        return dict(capture_id=cid * 20, site=site, shift='Day Shift', photo='x', phone=phone,
                    device_captured_at=str(taken), gps_captured_at=str(taken), clock_offset_s=0,
                    session_attempts=session)

    def sync_one(self, item):
        return self.m.sync._guarded(item, 'sup@x', Row(name='PHONE-1', synced_up_to=NOW - timedelta(days=1)),
                                    rules(match_line=0.5), None, set())

    def test_a_hand_mark_is_stored_checking_counted_once_and_its_rules_kept(self):
        ids = [r['attempt_id'] for r in self.log]
        out = self.sync_one(self.item({'by_hand': 'EMP-1'}, session=ids))
        self.assertEqual((out.get('state'), out['result']), ('Checking', None), 'answered at once, decided later')
        self.assertTrue(all(d['state'] == 'Checking' for d in self.saved))
        self.assertEqual(self.saved[0]['next_check_at'], NOW, 'due at once')
        self.assertEqual(self.used, [(ids, self.recorded[0][1]['attempt_id'])], 'the session is used now')
        (args, kw), = self.recorded
        self.assertEqual((args[1], kw['capture'], kw.get('probe'), kw.get('score')), ('hand', 'FFC-1', None, None),
                         'the hand mark counts now; its face numbers follow from the re-check')
        self.assertEqual(self.reviewed, [('sup@x', 'SITE-1')])
        kept = self.kept(self.frappe.set_values)
        claim = json.loads(kept['phone_claim'])
        self.assertEqual((claim['claim']['how'], claim['limits']['match_line']), ('by_hand', 0.5),
                         'G7: the rules in force when it arrived')
        self.assertEqual(json.loads(kept['phone_points']), [[1.0, 2.0]] * 5)
        self.assertTrue(all('phone_claim' not in d for d in self.saved),
                        'never written through the document, so its history keeps no copy')
        self.assertEqual(self.frappe.queued, [], 'nothing is queued before the commit')
        self.commit()
        (method, kw), = self.frappe.queued
        self.assertEqual((method, kw['site_name'], kw['queue'], kw['job_id']),
                         (DRAIN, 'SITE-1', 'short', 'face-recheck-SITE-1-202612010900'))

    def test_twenty_captures_at_one_site_ask_for_one_job(self):
        for cid in 'abcdefghij':
            self.assertEqual(self.sync_one(self.item({'recognised': 'EMP-1', 'score': 0.9}, cid=cid))['state'],
                             'Checking')
        self.sync_one(self.item({'recognised': 'EMP-1', 'score': 0.9}, cid='k', site='SITE-2'))
        self.commit()
        self.assertEqual(sorted(kw['site_name'] for _, kw in self.frappe.queued), ['SITE-1', 'SITE-2'])

    def test_a_full_job_queue_refuses_nothing(self):
        def full(method, **kw):
            raise Overloaded('Too many queued background jobs')
        self.patch(self.frappe, 'enqueue', full)
        self.patch(self.m.sync, 'OVERLOADED', Overloaded)
        out = self.sync_one(self.item({'recognised': 'EMP-1', 'score': 0.9}))
        self.commit()
        self.assertEqual(out['state'], 'Checking', 'left for the sweep, not refused as capture_invalid')

    def test_the_sync_does_not_build_the_face_engine(self):
        s, fs = self.m.sync, self.m.fs
        self.patch(fs, 'engine', lambda: self.fail('built in the request'))
        configured = []
        self.patch(fs, 'engine_configured', lambda: configured.append(1))
        self.patch(s, '_guarded', lambda *a, **k: {'capture_id': 'c' * 20, 'state': 'Checking'})
        self.patch(self.m.phone, 'answer_state', lambda phone, limits: {})
        self.patch(self.m.phone, 'current_version', lambda: 1)
        self.frappe.db.count = lambda *a, **k: 0
        out = s._sync(Row(name='PHONE-1'), 'sup@x', [{'capture_id': 'c' * 20}], [], NOW, False)
        self.assertEqual((out['captures'][0]['state'], configured), ('Checking', [1]))

    def test_the_engine_check_without_building_it(self):
        fs = self.m.fs
        self.patch(fs, 'config', lambda: {})
        self.assertEqual(self.code(fs.engine_configured), 'engine_off')
        self.patch(fs, 'config', lambda: {'engine': 'erpnext_drive_integrations.custom_hr.face_engine.X'})
        self.assertIsNone(self.code(fs.engine_configured))


class AskingForTheJob(Harness):
    def test_a_waiting_drain_takes_the_new_captures_a_running_one_gets_a_follow_up(self):
        sync, f = self.m.sync, self.frappe
        base = 'face-recheck-SITE-1-202612010900'
        self.status[base] = 'queued'
        self.assertEqual(sync._queue_drain('SITE-1'), 'waiting')
        self.assertEqual(f.queued, [])
        self.status[base] = 'started'
        self.assertEqual(sync._queue_drain('SITE-1'), 'queued')
        self.assertEqual(f.queued[-1][1]['job_id'], base + '-next',
                         'a drain may already have looked for due captures: a follow-up under its fixed ID')
        self.status[base + '-next'] = 'queued'
        self.assertEqual(sync._queue_drain('SITE-1'), 'waiting', 'one follow-up, not one per sync')
        self.assertEqual(len(f.queued), 1)
        self.status.pop(base + '-next')
        self.status[base] = 'finished'
        sync._queue_drain('SITE-1')
        self.assertEqual(f.queued[-1][1]['job_id'], base)

    def test_a_failing_status_read_loses_nothing(self):
        sync = self.m.sync
        self.patch(sync, '_job_status', lambda job_id: (_ for _ in ()).throw(ConnectionError('redis gone')))
        self.assertEqual(sync._queue_drain('SITE-1'), 'refused', 'the captures stay Checking for the sweep')

    def test_one_request_asks_once_per_site_after_its_commit(self):
        sync = self.m.sync
        for _ in range(3):
            sync.queue_recheck('SITE-1')
        sync.queue_recheck('SITE-2')
        self.assertEqual(len(self.callbacks), 2)
        self.assertFalse(sync.queue_recheck(None))


# ---------- the job's part ----------

class Job(Harness):
    def reads(self, tries_seen=(0, 1), state='Checking'):
        """db.get_value: the capture's locking reads in turn (with the tries each sees), and every lock taken."""
        f, seen = self.frappe, list(tries_seen)
        self.locks = []

        def get_value(doctype, name, fields=None, **k):
            self.locks.append((doctype, name, k.get('for_update')))
            if doctype == QUEUE and isinstance(fields, list):
                return Row(state=state, captured_by='sup@x', claimed_employee='EMP-1',
                           check_tries=seen.pop(0) if len(seen) > 1 else seen[0])
            return None
        f.db.get_value = get_value

    def test_the_try_is_counted_and_committed_before_the_capture_and_its_worker_are_read(self):
        f, sync = self.frappe, self.m.sync
        self.reads((0, 1))
        order = []
        f.db.commit = lambda: order.append('commit')
        f.db.set_value = lambda *a, **k: order.append(('set', a[2] if len(a) > 2 else None))
        f.get_doc = lambda doctype, name: order.append('read') or self.capture()
        self.patch(sync, '_decide', lambda doc, engine: order.append('decide'))
        self.assertEqual(sync.check_capture('FFC-1'), 'decided')
        counted = order[0][1]
        self.assertEqual((counted['check_tries'], counted['next_check_at']), (1, NOW + timedelta(minutes=5)),
                         'leased for the stale minutes, times the tries')
        self.assertEqual(order[1:], ['commit', 'read', 'decide', 'commit'])
        self.assertEqual([lock for lock in self.locks if lock[2]],
                         [(QUEUE, 'FFC-1', True), (QUEUE, 'FFC-1', True), (ENROLMENT, 'EMP-1', True)],
                         'M4: the capture and then its worker, both locked before the first plain read')

    def test_a_capture_decided_or_taken_by_another_job_is_left_alone(self):
        sync = self.m.sync
        self.patch(sync, '_decide', lambda doc, engine: self.fail('decided twice'))
        self.reads((0,), state='Matched')
        self.assertEqual(sync.check_capture('FFC-1'), 'done')
        self.reads((0, 2))
        self.assertEqual(sync.check_capture('FFC-1'), 'taken', 'another job counted a try since')

    def test_after_the_tries_it_waits_for_the_project_manager_and_the_admin_is_alerted(self):
        f, sync, q = self.frappe, self.m.sync, self.m.queue
        self.reads((3,))
        f.get_doc = lambda doctype, name: self.capture(check_tries=3)
        self.patch(sync, '_decide', lambda doc, engine: self.fail('no fourth try'))
        self.assertEqual(sync.check_capture('FFC-1'), 'to_pm')
        last = self.saved[-1]
        self.assertEqual((last['state'], last['reason'], last['suggested_employee']),
                         ('Needs review', 'server_check_failed', None))
        self.assertIsNone(q.suggestion(Doc(last, source='Phone sync')), 'nothing to approve, only to reject')
        self.assertEqual(self.kept(f.set_values), {'phone_claim': None, 'phone_points': None, 'next_check_at': None})
        self.assertEqual((self.told, self.alerts), (['sup@x'], ['face-recheck-failed']))

    def test_any_failure_a_deadlock_included_is_rolled_back_and_the_try_stays_counted(self):
        f, sync = self.frappe, self.m.sync
        f.get_doc = lambda doctype, name: self.capture()
        rolled, logged = [], []
        f.db.rollback = lambda **k: rolled.append(1)
        f.log_error = lambda **k: logged.append(k)
        deadlock = type('QueryDeadlockError', (Exception,), {})
        self.patch(f, 'QueryDeadlockError', deadlock) if hasattr(f, 'QueryDeadlockError') else setattr(
            f, 'QueryDeadlockError', deadlock)
        for error in (RuntimeError('model crashed'), deadlock('Deadlock found')):
            self.reads((0, 1))
            self.patch(sync, '_decide', lambda doc, engine, e=error: (_ for _ in ()).throw(e))
            self.assertEqual(sync.check_capture('FFC-1'), 'retry', type(error).__name__)
        self.assertEqual((len(rolled), len(logged)), (2, 2))

    def test_a_capture_that_cannot_even_be_counted_is_moved_on(self):
        f, sync = self.frappe, self.m.sync

        def broken(*a, **k):
            raise RuntimeError('lock wait timeout')
        f.db.get_value = broken
        self.assertEqual(sync.check_capture('FFC-1'), 'moved_on')
        self.assertEqual(self.kept(f.set_values), {}, 'set with a field name, not a dict')
        self.assertEqual(f.set_values[-1][:3], (QUEUE, 'FFC-1', 'next_check_at'))

    def test_one_job_drains_the_site_and_always_hands_over(self):
        f, sync = self.frappe, self.m.sync
        due, queries = ['FFC-1', 'FFC-2'], []

        def sql(query, values=None):
            queries.append(query)
            return [[due.pop(0)]] if values and due else []
        f.db.sql = sql
        engines, checked = [], []
        self.patch(sync, 'check_capture', lambda name, engine: checked.append(name) or engines.append(id(engine)))
        commits = []
        f.db.commit = lambda: commits.append(len(queries))
        self.assertEqual(sync.drain_site('SITE-1'), 'drained')
        self.assertEqual(queries[0], 'SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED')
        self.assertEqual(commits[0], 1, 'committed right after the change of isolation')
        self.assertEqual(queries[-1], 'SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ', 'put back at the end')
        self.assertEqual((checked, len(set(engines))), (['FFC-1', 'FFC-2'], 1), 'one engine for the whole job')
        clock = iter([0, 10_000])
        self.patch(sync, 'time', types.SimpleNamespace(monotonic=lambda: next(clock)))
        self.assertEqual(sync.drain_site('SITE-1'), 'more')
        self.assertEqual(len(self.callbacks), 1, 'the next job is asked for')
        self.patch(sync, 'time', types.SimpleNamespace(monotonic=lambda: 0))
        f.db.sql = lambda query, values=None: (_ for _ in ()).throw(RuntimeError('gone')) if values else []
        f.db.rollback = lambda **k: None
        self.assertEqual(sync.drain_site('SITE-1'), 'stopped', 'the due list could not be read')
        self.assertEqual(len(self.callbacks), 1, 'left to the sweep: no loop of jobs')

    def test_a_capture_that_keeps_failing_to_be_counted_stops_the_drain(self):
        f, sync = self.frappe, self.m.sync
        f.db.sql = lambda query, values=None: [['FFC-1']] if values else []
        self.patch(sync, 'check_capture', lambda name, engine: 'moved_on')
        self.assertEqual(sync.drain_site('SITE-1'), 'stopped')
        self.assertEqual(self.callbacks, [])

    def test_moving_on_falls_back_to_the_default_minutes(self):
        f, sync = self.frappe, self.m.sync
        self.patch(self.m.fs, 'all_rules', lambda: (_ for _ in ()).throw(RuntimeError('settings unreadable')))
        self.assertEqual(sync._move_on('FFC-1', 'x'), 'moved_on')
        self.assertEqual(f.set_values[-1], (QUEUE, 'FFC-1', 'next_check_at', NOW + timedelta(minutes=5)))

    def test_the_due_query_skips_captures_another_job_holds(self):
        f, sync = self.frappe, self.m.sync
        seen = []
        f.db.sql = lambda query, values: seen.append((query, values)) or []
        self.assertIsNone(sync._next_due('SITE-1'))
        query, values = seen[0]
        self.assertIn('FOR UPDATE SKIP LOCKED', query)
        self.assertEqual(values, ('SITE-1', 'Checking', NOW))

    def test_the_decision_uses_the_kept_rules_clamped_and_one_engine(self):
        f, sync, fs, q = self.frappe, self.m.sync, self.m.fs, self.m.queue
        self.patch(q, 'photo_content', lambda d: b'jpeg')
        built = []
        self.patch(fs, 'engine', lambda: built.append(1) or 'MODEL')
        views, decided = [], []
        self.patch(sync, '_server_view', lambda photo, model, worker, limits, points: views.append(
            (model, limits['match_line'])) or ({'decision': 'none'}, None))
        self.patch(sync, '_no_longer_marks', lambda doc: False)
        self.patch(sync, '_decide_team', lambda d, claim, server, probe, limits: decided.append(limits) or 'ok')
        engine = {}
        sync._decide(self.capture(), engine)
        self.assertEqual(f.flags.app_version, '1.4.0', 'the entry still says which app made it')
        narrowed = self.capture(phone_claim=json.dumps({'claim': CLAIM, 'limits': {'match_line': 0.1,
                                                                                    'live_ok': 0.8}}))
        sync._decide(narrowed, engine)
        self.assertEqual((views, len(built)), ([('MODEL', 0.5), ('MODEL', 0.38)], 1),
                         'a kept value is clamped to the setting’s allowed range today')
        self.assertEqual(decided[0]['recheck_tries'], 3, 'a setting added since takes its current value')
        self.assertEqual(self.kept(f.set_values), {'phone_claim': None, 'phone_points': None, 'next_check_at': None},
                         'cleared after, and due for nothing')

    def test_kept_thresholds_are_clamped_and_their_pairs_stay_in_order(self):
        sync = self.m.sync
        current = rules()
        limits = sync._kept_limits({'limits': {'match': 0.99, 'margin': -1, 'live_ok': 2.0, 'unknown': 7}})
        self.assertEqual((limits['match'], limits['margin'], limits['live_ok']), (0.70, 0.02, 1.0),
                         'the thresholds named after a setting take its range, the others face.LIMITS')
        self.assertNotIn('unknown', limits, 'a number with no known range is not taken from the capture')
        limits = sync._kept_limits({'limits': {'resembles_floor': 0.40, 'match_line': 0.38}})
        self.assertEqual((limits['resembles_floor'], limits['match_line']),
                         (current['resembles_floor'], current['match_line']), 'the floor stays below the line')
        limits = sync._kept_limits({'limits': {'live_floor': 0.9, 'live_ok': 0.5}})
        self.assertEqual((limits['live_floor'], limits['live_ok']), (current['live_floor'], current['live_ok']))

    def test_without_its_photo_the_capture_fails_and_is_tried_again(self):
        self.patch(self.m.queue, 'photo_content', lambda d: None)
        with self.assertRaises(ValueError):
            self.m.sync._decide(self.capture())

    def decide_team(self, claim, server, record_error=None, **values):
        sync, q, a, fs = self.m.sync, self.m.queue, self.m.attempts, self.m.fs
        self.reads()
        self.records, self.cleared, self.adaptive, self.recorded = [], [], [], []

        def record(doc, employee, **k):
            if record_error:
                raise record_error
            self.records.append((employee, k))
            return 'FAE-1'
        self.patch(q, '_record', record)
        self.patch(q, '_drop_photo', lambda doc: None)
        self.patch(a, 'clear', lambda employee, at: self.cleared.append(employee))
        self.patch(a, 'record', lambda *args, **k: self.recorded.append((args[1], args[3])) or True)
        self.patch(a, 'standing', lambda employee, limits: {'pick_blocked': False, 'employee': employee})
        self.patch(a, 'note_pick_block', lambda employee, standing: None)
        self.patch(sync, 'after_pick', lambda *args: None)
        self.patch(fs, 'add_adaptive', lambda *args: self.adaptive.append(args[0]))
        doc = self.capture(claim=claim, **values)
        return sync._decide_team(doc, claim, server, [0.1] * 4, rules()), doc

    def test_a_recognition_the_server_agrees_with_is_recorded_with_the_real_rules(self):
        out, doc = self.decide_team(CLAIM, AGREES)
        self.assertEqual((out['state'], out['entry'], out['result']), ('Matched', 'FAE-1', 'agrees'))
        self.assertEqual((self.cleared, self.adaptive), (['EMP-1'], ['EMP-1']))
        self.assertTrue(all(d.get('phone_claim') for d in self.saved),
                        'L8: never cleared through the document, so its history keeps no copy')

    def test_a_recognition_whose_recording_is_refused_clears_nothing(self):
        out, doc = self.decide_team(CLAIM, AGREES, record_error=Refused('Another entry exists'))
        self.assertEqual((out['state'], out['reason'], self.cleared, self.adaptive),
                         ('Needs review', 'not_recorded', [], []))

    def test_the_only_suggestion_is_the_servers_own_match(self):
        claim = dict(CLAIM, how='picked', recognised=None, picked_score=0.7)
        out, doc = self.decide_team(claim, dict(AGREES, employee='EMP-2', score=0.2))
        self.assertEqual((out['state'], self.saved[-1]['suggested_employee']), ('Needs review', 'EMP-2'))
        out, doc = self.decide_team(claim, {'decision': 'uncertain', 'employee': 'EMP-2', 'score': 0.2})
        self.assertIsNone(self.saved[-1]['suggested_employee'], 'no match, no suggestion')

    def test_an_older_recognition_waits_for_the_project_manager(self):
        out, doc = self.decide_team(CLAIM, AGREES, taken_long_ago=1)
        self.assertEqual((out['state'], out['reason']), ('Needs review', 'older_than_a_day'))
        self.assertEqual(self.records, [])

    def test_a_picked_name_counts_its_pick_from_the_servers_verdict(self):
        claim = {'employee': 'EMP-1', 'recognised': None, 'how': 'picked', 'score': None, 'picked_score': 0.35}
        out, doc = self.decide_team(claim, {'decision': 'none', 'employee': None, 'score': 0.35,
                                            'registration_score': 0.35, 'live': 0.95})
        self.assertIn(('pick', True), self.recorded, 'a pick that only resembles counts as a failed attempt')
        self.assertEqual(out['state'], 'Matched', 'accepted, as before the move to the background')

    def test_a_hand_mark_waits_for_the_project_manager_and_gets_its_face_numbers(self):
        f = self.frappe
        claim = {'employee': 'EMP-1', 'recognised': None, 'how': 'by_hand', 'score': None, 'picked_score': None}
        probes = []
        self.patch(self.m.attempts, 'keep_probe', lambda attempt_id, probe: probes.append(attempt_id))
        out, doc = self.decide_team(claim, dict(AGREES, score=0.7))
        self.assertEqual((out['state'], out['reason'], out['result']), ('Needs review', 'marked_by_hand', 'by_hand'))
        f.db.get_value = lambda doctype, name, fields=None, **k: ('FFA-1' if isinstance(name, dict) else 'k:hand') \
            if doctype == 'Field Face Attempt' else None
        self.m.sync._complete_hand_row(doc, [0.1], 0.7)
        self.assertEqual(probes, ['k:hand'])

    def test_who_no_longer_marks_here_goes_the_g4_way_and_the_hand_mark_is_withdrawn(self):
        sync, f, a = self.m.sync, self.frappe, self.m.attempts
        withdrawn = []
        self.patch(a, 'withdraw_hand', lambda capture: withdrawn.append(capture))
        state = {'supervises': True, 'pm': False, 'gone': False, 'phone': True}
        self.patch(sync, 'site_access', lambda site, role, user: state['supervises'])
        self.patch(sync, 'supervised_users', lambda site, user: [])
        self.patch(sync, 'project_manager_anywhere', lambda user: state['pm'])
        self.patch(self.m.phone, 'role_withdrawn', lambda phone: state['gone'])
        f.db.exists = lambda doctype, name=None, **k: state['phone']
        f.get_doc = lambda doctype, name: Row(name=name)
        self.assertFalse(sync._no_longer_marks(self.capture()))
        for key, value in (('pm', True), ('gone', True), ('supervises', False)):
            state.update({'supervises': True, 'pm': False, 'gone': False, key: value})
            self.assertTrue(sync._no_longer_marks(self.capture()), key)
        self.assertEqual(withdrawn, ['FFC-1'] * 3, 'marked withdrawn, never deleted')
        state.update(supervises=True, pm=False, gone=True, phone=False)
        self.assertFalse(sync._no_longer_marks(self.capture()), 'a phone record that is gone is no reason')


# ---------- the sweep, the state call, and the counts that see captures still being checked ----------

class Around(Harness):
    def test_the_sweep_asks_for_sites_overdue_by_the_set_minutes_and_never_fails(self):
        f, sync = self.frappe, self.m.sync
        asked = []
        f.get_all = lambda doctype, **k: asked.append(k) or [Row(site='SITE-1'), Row(site='SITE-1'), Row(site='S2')]
        self.assertEqual(sync.sweep_checking('sup@x', 20), 2)
        filters = asked[0]['filters']
        self.assertEqual((filters['state'], filters['captured_by'], filters['next_check_at']),
                         ('Checking', 'sup@x', ['<=', NOW - timedelta(minutes=5)]))
        f.get_all = lambda doctype, **k: (_ for _ in ()).throw(RuntimeError('database gone'))
        self.assertEqual(sync.sweep_checking('sup@x'), 0, 'a sync is never failed by its sweep')

    def test_the_states_answer_only_the_persons_own_and_standing_only_for_their_workers(self):
        f, sync = self.frappe, self.m.sync
        self.patch(sync, 'require_user', lambda: 'sup@x')
        self.patch(sync, 'sweep_checking', lambda user, limit: 0)
        mine = {'flag': True}
        self.patch(sync, 'own_worker', lambda site, user, employee: mine['flag'])
        self.patch(self.m.attempts, 'standing', lambda employee, limits: {'employee': employee})
        asked = []
        f.get_all = lambda doctype, **k: asked.append(k['filters']) or [Row(name='FFC-1', capture_id='a' * 20)]
        f.get_doc = lambda doctype, name: Doc(name='FFC-1', capture_id='a' * 20, state='Matched', site='SITE-1',
                                              claimed_employee='EMP-1', result='agrees', entry='FAE-1')
        out = sync.capture_states(json.dumps(['a' * 20, 'b' * 20]))
        self.assertEqual(asked[0]['captured_by'], 'sup@x')
        self.assertEqual([(c['capture_id'], c['state']) for c in out['captures']],
                         [('a' * 20, 'Matched'), ('b' * 20, 'unknown')])
        self.assertEqual(out['captures'][0]['standing'], {'employee': 'EMP-1'})
        mine['flag'] = False
        self.assertNotIn('standing', sync.capture_states(['a' * 20])['captures'][0], 'moved to another team')
        for bad in ('not json', json.dumps(['x'] * 101), json.dumps([1])):
            with self.assertRaises(Refused):
                sync.capture_states(bad)

    def test_the_state_call_is_post_only(self):
        f = self.frappe
        f.whitelist = lambda methods=None, **k: (lambda fn: setattr(fn, 'methods', methods) or fn)
        limiter = types.ModuleType('frappe.rate_limiter')
        limiter.rate_limit = lambda **k: (lambda fn: fn)
        sys.modules['frappe.rate_limiter'] = limiter
        sys.modules.pop('erpnext_drive_integrations.custom_hr.face_api', None)
        try:
            from erpnext_drive_integrations.custom_hr import face_api
            self.assertEqual(face_api.face_capture_states.methods, ['POST'])
        finally:
            sys.modules.pop('erpnext_drive_integrations.custom_hr.face_api', None)
            sys.modules.pop('frappe.rate_limiter', None)
            del f.whitelist

    def test_a_recognition_still_being_checked_ends_the_run_of_failed_checks(self):
        a = self.m.attempts
        asked = []
        self.patch(a, '_enrolment', lambda employee: Row())
        self.patch(a, '_latest', lambda doctype, filters, field: asked.append((doctype, filters)) or (
            NOW - timedelta(minutes=3) if doctype == QUEUE else None))
        self.assertEqual(a.last_recognition('EMP-1', 'sup@x', 'SITE-1', NOW), NOW - timedelta(minutes=3))
        doctype, filters = next(x for x in asked if x[0] == QUEUE)
        self.assertEqual((filters['captured_by'], filters['site'], filters['state'], filters['phone_how']),
                         ('sup@x', 'SITE-1', 'Checking', 'recognised'))

    def test_the_supervisor_review_counts_captures_still_being_checked_but_not_hand_marks(self):
        f, sync = self.frappe, self.m.sync
        counted = []
        f.db.count = lambda doctype, filters=None: counted.append((doctype, filters)) or (18 if doctype == QUEUE else 2)
        self.patch(self.m.attempts, 'hand_count', lambda user, since: 2)
        due = []
        self.patch(sync, 'supervisor_review_due', lambda *a: due.append(a) or True)
        sync.hand_review('sup@x', 'SITE-1')
        filters = next(fl for doctype, fl in counted if doctype == QUEUE)
        self.assertEqual((filters['state'], filters['phone_how']), ('Checking', ['!=', 'by_hand']))
        self.assertEqual(due[0][3], 20, '2 entries + 18 captures still being checked')
        f.db.count = lambda doctype, filters=None: 0 if doctype == QUEUE else 2
        due.clear()
        sync.hand_review('sup@x', 'SITE-1')
        self.assertEqual(due[0][3], 2, 'without them 2 of 2 would put the supervisor on review')

    def test_a_withdrawn_hand_mark_counts_nowhere(self):
        a, f = self.m.attempts, self.frappe
        counted, marked = [], []
        f.db.count = lambda doctype, filters=None: counted.append(filters) or 0
        a.hand_count('sup@x', NOW)
        self.assertEqual(counted[0]['withdrawn'], 0)
        f.get_all = lambda doctype, **k: [Row(name='FFA-1', attempt_id='k:hand')] if k.get(
            'filters', {}).get('kind') == 'hand' else []
        f.db.set_value = lambda *args, **k: marked.append(args)
        a.withdraw_hand('FFC-1')
        self.assertEqual(marked, [('Field Face Attempt', 'FFA-1', {'withdrawn': 1,
                                                                   'attempt_id': 'k:hand~withdrawn~FFC-1'})],
                         'kept, and its ID moved aside for a new mark of that worker and shift')
        asked = []
        f.db.exists = lambda doctype, filters=None, **k: asked.append(filters) or False
        self.patch(a, 'encrypt', lambda value: value) if hasattr(a, 'encrypt') else None
        f.get_doc = lambda values: Doc(values, insert=lambda **k: None, flags=Row())
        a.record('EMP-1', 'hand', NOW, False, 'Phone sync', 'sup@x', attempt_id='k:hand')
        self.assertEqual(asked[-1], {'attempt_id': 'k:hand', 'withdrawn': 0})
        self.patch(a, '_enrolment', lambda employee: Row())
        rows = [Row(kind='hand', at=NOW - timedelta(hours=1), counts_as_failure=0, withdrawn=1),
                Row(kind='hand', at=NOW - timedelta(hours=2), counts_as_failure=0, withdrawn=0)]
        seen = {}
        self.patch(a, '_latest', lambda doctype, filters, field: seen.setdefault('last', filters) and None)

        def get_all(doctype, **k):
            return rows if 'fields' in k and 'withdrawn' in k['fields'] else []
        f.get_all = get_all
        f.db.exists = lambda *args, **k: False
        standing = a.standing('EMP-1', rules())
        self.assertEqual(standing['hand_marks'], 1, 'only the one not withdrawn')
        self.assertEqual(seen['last']['withdrawn'], 0)

    def test_a_withdrawn_hand_mark_does_not_block_a_new_one(self):
        sync, f = self.m.sync, self.frappe
        asked = []
        f.db.exists = lambda doctype, filters=None, **k: asked.append((doctype, filters)) or False
        self.patch(self.m.fs, 'registered', lambda employee: True)
        self.patch(self.m.fs, 'session_check', lambda *a: ['s1'])
        sync._face_rules({'how': 'by_hand', 'employee': 'EMP-1'}, Row(), NOW, False, rules(), 'k:hand', 'sup@x',
                         'SITE-1', ['s1'])
        self.assertIn(('Field Face Attempt', {'attempt_id': 'k:hand', 'withdrawn': 0}), asked)

    def test_the_two_numbers_are_admin_settings_with_ranges(self):
        s = self.m.settings
        for key, expected in (('recheck_tries', (3, 1, 5)), ('recheck_stale_minutes', (5, 2, 30))):
            setting = s.BY_KEY[key]
            self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only), expected + (False,))
        for stored in ({'recheck_tries': 0}, {'recheck_tries': 6}, {'recheck_stale_minutes': 1},
                       {'recheck_stale_minutes': 31}):
            with self.assertRaises(s.SettingError, msg=stored):
                s.resolve(stored)

    def test_the_app_version_reaches_an_entry_saved_by_the_job(self):
        h, f = self.m.handshake, self.frappe
        f.flags = Doc(app_version='1.4.0')
        f.get_request_header = lambda name: (_ for _ in ()).throw(RuntimeError('no request'))
        try:
            self.assertEqual(h.app_version(), '1.4.0')
        finally:
            del f.get_request_header

    def test_the_due_index_is_made_at_migrate(self):
        f = self.frappe
        made = []
        f.db.add_index = lambda doctype, fields, name: made.append((doctype, fields))
        guards = types.ModuleType('erpnext_drive_integrations.custom_hr.guards')
        guards.ControlledDocument = object
        name = 'erpnext_drive_integrations.custom_hr.doctype.field_face_capture.field_face_capture'
        saved = sys.modules.get('erpnext_drive_integrations.custom_hr.guards')
        sys.modules['erpnext_drive_integrations.custom_hr.guards'] = guards
        try:
            sys.modules.pop(name, None)
            from erpnext_drive_integrations.custom_hr.doctype.field_face_capture import field_face_capture
            field_face_capture.on_doctype_update()
        finally:
            sys.modules.pop(name, None)
            if saved is None:
                sys.modules.pop('erpnext_drive_integrations.custom_hr.guards', None)
            else:
                sys.modules['erpnext_drive_integrations.custom_hr.guards'] = saved
        self.assertEqual(made, [(QUEUE, ['site', 'state', 'next_check_at']), (QUEUE, ['captured_by', 'attendance_date'])])

    def test_a_site_migrated_before_gets_the_new_index_too(self):
        # Frappe 16.60.2 (modules/import_file.py) skips a DocType whose JSON has the stored hash, and with it
        # on_doctype_update; an index added in the .py alone reaches such a site only through a patch of patches.txt.
        made = []
        self.frappe.db.add_index = lambda doctype, fields, name: made.append((doctype, name, fields))
        guards = types.ModuleType('erpnext_drive_integrations.custom_hr.guards')
        guards.ControlledDocument = object
        sync = (ROOT / 'erpnext_drive_integrations/patches.txt').read_text(encoding='utf-8').split('[post_model_sync]')[1]
        path = 'erpnext_drive_integrations.custom_hr.doctype.field_face_capture.field_face_capture'
        with mock.patch.dict(sys.modules, {guards.__name__: guards}):
            sys.modules.pop(path, None)
            for line in sync.split('\n'):
                if line.split('.')[-1] == 'face_capture_day_index':
                    importlib.import_module(line).execute()
        self.assertIn((QUEUE, 'captured_by_date_index', ['captured_by', 'attendance_date']), made)
        steps = json.loads((ROOT / 'deployment' / 'promotion-map.json').read_text(encoding='utf-8'))['rules'][0]['steps']
        self.assertTrue(any('SHOW INDEX' in s and 'captured_by_date_index' in s for s in steps))

    def test_the_record_and_the_promotion_steps(self):
        definition = json.loads((HR / 'doctype' / 'field_face_capture' / 'field_face_capture.json')
                                .read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in definition['fields']}
        self.assertEqual(fields['state']['options'].split('\n')[0], 'Checking')
        for name in ('phone_claim', 'phone_points'):
            self.assertTrue(fields[name]['hidden'] and fields[name]['read_only'], name)
        self.assertEqual(fields['next_check_at']['fieldtype'], 'Datetime')
        steps = json.loads((ROOT / 'deployment' / 'promotion-map.json').read_text(encoding='utf-8'))['rules'][0]
        self.assertIn('bench migrate with the new image', steps['steps'][0])
        for named in ('Field Face Capture', 'Field Face Attempt', 'Field Face Settings'):
            self.assertIn(named, steps['steps'][0])
        self.assertIn('erpnext_drive_integrations/custom_hr/doctype/field_face_attempt/**', steps['paths'])
        self.assertIn('site_state_next_check_index', fields['next_check_at']['description'],
                      'the definition changed, so a site migrated before imports it again and makes the index')
        self.assertIn('two drain jobs of one site at once', steps['steps'][1])


if __name__ == '__main__':
    unittest.main()
