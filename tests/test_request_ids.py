"""Request IDs on the app's saves, and decisions made on the revision the person saw (P103).

The request log runs for real against a small fake frappe: these checks fail if a save sent twice with one ID
could be carried out twice, if an ID could show one person what another did, or if a refused save could use its ID
up. The rules inside the attendance service are read from the source, as the other custom-hr tests do; they run
for real in `custom_hr/integration_tests.py` on the test site.
"""
import json
import sys
from datetime import datetime
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'


class Row(dict):
    __getattr__ = dict.get


class Refused(Exception):
    pass


class Duplicate(Exception):
    pass


class InProgress(Exception):
    """Stands for Frappe's DuplicateEntryError, whose status is 409."""
    http_status_code = 409


class LockWaitTimeout(Exception):
    pass


class Deadlock(Exception):
    pass


frappe =sys.modules.setdefault('frappe', types.ModuleType('frappe'))
if not hasattr(frappe, 'conf'):
    frappe.conf = {}
from erpnext_drive_integrations.custom_hr import request_log  # noqa: E402

RID = 'r' * 20
OTHER = 's' * 20


def block_alert(tell):
    """`admin_tools.tell_unfinished`, which `once` calls for an undone block, without the rest of that module."""
    name = 'erpnext_drive_integrations.custom_hr.admin_tools'
    return mock.patch.dict(sys.modules, {name: types.SimpleNamespace(tell_unfinished=tell)})


class Site:
    """Just enough frappe for the log: its table with a unique request ID, attendance entries, and who is signed in.

    Like InnoDB at REPEATABLE READ (P157): a plain read sees `log`, the rows there when this call's snapshot was
    taken, and its own; `later` holds rows another call wrote after that, which only the unique index and a locking
    read (`LOCK IN SHARE MODE`) see."""

    def __init__(self, user='pm@x'):
        self.log, self.later, self.entries, self.notices, self.cleared, self.locked = {}, {}, {}, {}, 0, 0
        frappe.session = types.SimpleNamespace(user=user)
        frappe.local = types.SimpleNamespace(response={})
        frappe.UniqueValidationError = Duplicate
        frappe.DuplicateEntryError = InProgress
        frappe.QueryTimeoutError, frappe.QueryDeadlockError = LockWaitTimeout, Deadlock
        frappe.throw = self.throw
        frappe.clear_messages = self.clear
        frappe.get_doc = self.get_doc
        frappe.db = types.SimpleNamespace(get_value=self.get_value, set_value=self.set_value, count=self.count,
                                          sql=self.sql, delete=self.delete, rollback=self.rollback)
        frappe.get_request_header = lambda key, default=None: self.headers.get(key, default)
        self.logged = []
        frappe.logger = lambda: types.SimpleNamespace(error=self.logged.append)
        self.headers = {}
        self.racing = self.insert_fails = self.locked_read_fails = None

    def throw(self, message, exc=None):
        raise (exc or Refused)(message)

    def sql(self, query, values=(), as_dict=False):
        assert query.startswith('SELECT `name`, `creation`, `user`, `method`, `outcome`, `content_digest` FROM '
                                f'`tab{request_log.LOG}` WHERE `request_id` = %s'), query
        assert query.endswith('LOCK IN SHARE MODE') and as_dict, 'a shared locking read'
        self.locked += 1
        if self.locked_read_fails:
            raise self.locked_read_fails()
        return [r for r in list(self.later.values()) + list(self.log.values()) if r.request_id == values[0]]

    def clear(self):
        self.cleared += 1

    def get_doc(self, values):
        site = self

        class Doc:
            flags = types.SimpleNamespace()

            def insert(self, ignore_permissions=False):
                assert self.flags.field_service is True, 'only the service writes the log'
                if site.insert_fails:  # the wait for the first call's lock ran out, or a lock cycle was broken
                    raise site.insert_fails()
                if site.racing:  # another call with the same ID finished while this one was on its way
                    site.later['R0'] = Row(site.racing, name='R0')
                    site.racing = None
                if any(r.request_id == values['request_id']
                       for r in list(site.log.values()) + list(site.later.values())):
                    raise Duplicate()
                self.name = f'R{len(site.log) + 1}'
                site.log[self.name] = Row(values, name=self.name, outcome=None, creation='2026-11-28 10:00:00')
                return self
        return Doc()

    def get_value(self, doctype, filters, fields, as_dict=False):
        if doctype == request_log.LOG:
            rows = [r for r in self.log.values() if all(r.get(k) == v for k, v in filters.items())]
            return rows[0] if rows else None
        if isinstance(filters, dict):
            rows = [e for e in self.entries.values() if all(e.get(k) == v for k, v in filters.items())]
            return rows[0] if rows else None
        entry = self.entries.get(filters)
        return entry and entry.get(fields)

    def set_value(self, doctype, name, values, update_modified=True):
        if name in self.log:  # an update of a row that is gone changes nothing, as in the database
            self.log[name].update(values)

    def delete(self, doctype, filters):
        for table in (self.log, self.later):
            for name in [n for n, r in table.items() if all(r.get(k) == v for k, v in filters.items())]:
                del table[name]

    def rollback(self):
        self.log.clear()  # nothing was committed in these tests
        self.rolled_back = True

    def count(self, doctype, filters):
        return self.notices.get(filters['document_name'], 0)


class Once(unittest.TestCase):
    def test_a_save_sent_twice_is_carried_out_once_and_answers_the_same(self):
        site, done = Site(), []
        action = lambda: done.append(1) or {'name': 'FAE-1', 'state': 'Approved'}  # noqa: E731
        first = request_log.once('review', RID, action, 'FAE-1')
        self.assertEqual(first, {'name': 'FAE-1', 'state': 'Approved', 'request_id': RID})
        again = request_log.once('review', RID, action, 'FAE-1')
        self.assertEqual(again, {'name': 'FAE-1', 'state': 'Approved', 'request_id': RID, 'repeated': True})
        self.assertEqual(len(done), 1, 'the second call changes nothing')
        row = list(site.log.values())[0]
        self.assertEqual((row.user, row.method, row.reference_doctype, row.reference_name),
                         ('pm@x', 'review', 'Field Attendance Entry', 'FAE-1'))

    def test_a_list_answer_is_wrapped_so_the_id_has_a_place(self):
        Site()
        results = [{'name': 'FAE-1', 'ok': True}, {'name': 'FAE-2', 'ok': False, 'code': 'changed'}]
        self.assertEqual(request_log.once('review_many', RID, lambda: results),
                         {'results': results, 'request_id': RID})
        self.assertEqual(request_log.once('review_many', RID, lambda: self.fail('carried out twice')),
                         {'results': results, 'request_id': RID, 'repeated': True})

    def test_without_an_id_the_call_runs_as_before(self):
        site = Site()
        for none in (None, ''):
            self.assertEqual(request_log.once('submit', none, lambda: {'name': 'FAE-1'}), {'name': 'FAE-1'})
        self.assertEqual(site.log, {}, 'nothing is written down, and the answer is unchanged')

    def test_without_a_request_the_id_argument_still_works(self):
        # A background job or `bench execute`: Frappe's request is not bound, so reading a header raises.
        Site()

        def unbound(key, default=None):
            raise RuntimeError('object is not bound')
        frappe.get_request_header = unbound
        self.assertEqual(request_log.once('review', RID, lambda: {'name': 'FAE-1'}, 'FAE-1'),
                         {'name': 'FAE-1', 'request_id': RID})

    def test_something_that_is_not_an_id_is_refused_before_anything_runs(self):
        Site()
        for bad in ('short', 'x' * 81, 'has space ' * 3, 'semi;colon' * 3, 12345678901234567890, ['r' * 20]):
            with self.assertRaises(Refused, msg=repr(bad)[:30]):
                request_log.once('submit', bad, lambda: self.fail('ran'))
            self.assertEqual(frappe.local.response.get('code'), 'request_id_invalid', 'with its code (P158)')

    def test_the_app_version_that_sent_it_is_kept(self):
        # P158: the X-App-Version header on the log row; none without one.
        site = Site()
        frappe.get_request_header = lambda key, default=None: '1.4.0' if key == 'X-App-Version' else default
        self.addCleanup(delattr, frappe, 'get_request_header')
        request_log.once('submit', RID, lambda: {'name': 'FAE-1'})
        self.assertEqual(list(site.log.values())[0].app_version, '1.4.0')
        frappe.get_request_header = lambda key, default=None: 'not a version!'
        request_log.once('submit', OTHER, lambda: {'name': 'FAE-2'})
        self.assertIsNone(list(site.log.values())[1].app_version)
        definition = json.loads((HR / 'doctype/app_request/app_request.json').read_text(encoding='utf-8'))
        field = next(f for f in definition['fields'] if f['fieldname'] == 'app_version')
        self.assertEqual((field['fieldtype'], field['read_only']), ('Data', 1))
        self.assertIn('app_version', definition['field_order'])

    def test_an_id_belongs_to_the_person_and_the_call_that_used_it_first(self):
        Site()
        request_log.once('review', RID, lambda: {'name': 'FAE-1', 'state': 'Approved'})
        with self.assertRaises(Refused):
            request_log.once('verify', RID, lambda: self.fail('another call under the same ID'))
        frappe.session.user = 'other@x'
        with self.assertRaises(Refused) as refused:
            request_log.once('review', RID, lambda: self.fail('someone else under the same ID'))
        self.assertEqual(str(refused.exception), request_log.USED)
        self.assertNotIn('FAE-1', str(refused.exception), 'the refusal says nothing about what the ID did')
        self.assertEqual(frappe.local.response.get('code'), 'request_id_used', 'the refusal carries its code (P157)')

    def test_a_refused_save_does_not_use_its_id_up(self):
        source = (HR / 'request_log.py').read_text(encoding='utf-8')
        body = source.split('def once(')[1].split('\ndef ')[0]
        self.assertLess(body.index('row.insert('), body.index('result = action()'),
                        'the ID is written first, in the same transaction: a refusal rolls it back with the rest')
        self.assertNotIn('commit', body)
        self.assertNotIn('except Exception', body)

    def test_two_calls_at_the_same_moment_the_later_one_gets_the_first_answer(self):
        site = Site()
        site.racing = dict(request_id=RID, user='pm@x', method='review', creation='2026-11-28 10:00:00',
                           outcome=json.dumps({'name': 'FAE-1', 'state': 'Approved'}))
        answer = request_log.once('review', RID, lambda: self.fail('carried out twice'))
        self.assertEqual(answer, {'name': 'FAE-1', 'state': 'Approved', 'request_id': RID, 'repeated': True})
        self.assertEqual(site.cleared, 1, "the database's own duplicate message is not shown to the person")
        self.assertEqual(site.locked, 1, 'the first row is seen only by a locking read: the snapshot is older (P157)')
        self.assertNotIn('code', frappe.local.response)

    def test_someone_else_racing_with_the_same_id_is_refused_with_its_code(self):
        site = Site()
        site.racing = dict(request_id=RID, user='other@x', method='review', outcome=json.dumps({'name': 'FAE-1'}))
        with self.assertRaises(Refused) as refused:
            request_log.once('review', RID, lambda: self.fail('carried out under the ID of someone else'))
        self.assertEqual(str(refused.exception), request_log.USED)
        self.assertEqual(frappe.local.response.get('code'), 'request_id_used')


class InProgressAnswers(unittest.TestCase):
    """P157: a resend that arrives while the first call still runs is never carried out; when the first has not
    finished, the app is told to wait (409, `in_progress`) and the resend keeps nothing."""

    def refused(self, site):
        with self.assertRaises(InProgress) as raised:
            request_log.once('review', RID, lambda: self.fail('carried out while the first still runs'))
        self.assertEqual(str(raised.exception), request_log.IN_PROGRESS)
        self.assertEqual(raised.exception.http_status_code, 409)
        self.assertEqual(frappe.local.response.get('code'), 'in_progress')
        self.assertEqual(site.log, {}, 'the resend keeps nothing')

    def test_the_wait_for_the_first_call_ran_out(self):
        for error in (LockWaitTimeout, Deadlock):
            site = Site()
            site.insert_fails = error
            self.refused(site)

    def test_the_first_call_is_written_down_but_has_no_answer_yet(self):
        site = Site()
        site.racing = dict(request_id=RID, user='pm@x', method='review', outcome=None)
        self.refused(site)
        self.assertEqual(site.locked, 1)

    def test_the_locking_read_waited_too_long_or_met_a_row_newer_than_its_snapshot(self):
        # MariaDB 11.6+ (innodb_snapshot_isolation on): "Record has changed since last read", which Frappe raises as
        # QueryDeadlockError. The app's next resend, with a fresh snapshot, gets the first answer.
        for error in (LockWaitTimeout, Deadlock):
            site = Site()
            site.racing = dict(request_id=RID, user='pm@x', method='review', outcome=json.dumps({'name': 'FAE-1'}))
            site.locked_read_fails = error
            self.refused(site)
            site.log.update(site.later)
            site.later, site.locked_read_fails = {}, None
            self.assertEqual(request_log.once('review', RID, lambda: self.fail('carried out twice')),
                             {'name': 'FAE-1', 'request_id': RID, 'repeated': True})

    def test_a_row_seen_without_its_answer_is_read_again_with_a_lock(self):
        # The plain read sees the row but not its answer; the locking read waits for the first call and finds it.
        site = Site()
        site.log['R0'] = Row(request_id=RID, user='pm@x', method='review', outcome=None, name='R0')
        site.later['R0'] = Row(site.log['R0'], outcome=json.dumps({'name': 'FAE-1', 'state': 'Approved'}))
        self.assertEqual(request_log.once('review', RID, lambda: self.fail('carried out twice')),
                         {'name': 'FAE-1', 'state': 'Approved', 'request_id': RID, 'repeated': True})
        self.assertEqual(site.locked, 1)

    def test_without_an_id_nothing_is_read_or_locked(self):
        site = Site()
        site.insert_fails = LockWaitTimeout
        self.assertEqual(request_log.once('review', None, lambda: {'name': 'FAE-1'}), {'name': 'FAE-1'})
        self.assertEqual(site.locked, 0)
        self.assertEqual(frappe.local.response, {})


class TheDatabaseUndidTheCall(unittest.TestCase):
    """A deadlock (or "Record has changed since last read") undoes the whole transaction, the request ID's row with it.
    A step that logs its own error and goes on hides that from the call, whose answer would then be untrue."""

    def test_an_undone_call_is_never_answered_as_done_and_its_resend_is_carried_out(self):
        site, tries = Site(), []
        frappe.db.commit = lambda: None

        def action():
            tries.append(1)
            if len(tries) == 1:
                try:
                    site.log.clear()  # what the database does before it raises
                    raise Deadlock()
                except Exception:  # noqa: BLE001 - as the steps that never stop the call
                    site.log['LATER'] = Row(name='LATER', request_id=OTHER)  # written in the new transaction
            return {'code': 'done'}
        with self.assertRaises(InProgress) as raised:
            with block_alert(lambda person: None):
                request_log.once('person_block', RID, action)
        self.assertEqual(raised.exception.http_status_code, 409)
        self.assertEqual(frappe.local.response.get('code'), 'in_progress')
        self.assertTrue(site.rolled_back)
        self.assertEqual(site.log, {}, 'no answer is kept, and nothing the call wrote after it was undone')
        self.assertEqual(site.logged, [f'person_block: the database undid request {RID}; answered in_progress'],
                         'the log file names the call and its ID, and nobody')
        self.assertEqual(request_log.status(RID)['state'], 'not_received', 'the app sends it again')
        self.assertEqual(request_log.once('person_block', RID, action), {'code': 'done', 'request_id': RID})
        self.assertEqual(request_log.once('person_block', RID, action), {'code': 'done', 'request_id': RID, 'repeated': True})
        self.assertEqual(len(tries), 2)

    def test_a_one_use_value_comes_back_only_when_the_call_was_undone(self):
        for ended, code, back in (('rolled back', None, ['back']), ('rolled back', 'cue_expired', []), ('committed', None, [])):
            with self.subTest(ended=ended, code=code):
                Site()
                callbacks, given = [], []
                frappe.db.after_rollback = types.SimpleNamespace(add=callbacks.append)
                request_log.give_back(lambda: given.append('back'))
                if code:
                    frappe.local.response['code'] = code  # a refusal
                for callback in callbacks if ended == 'rolled back' else []:  # a commit empties them
                    callback()
                self.assertEqual(given, back)

    def test_an_undone_call_gives_its_one_use_value_back_before_it_is_answered(self):
        # The order inside `once`: the rollback, which runs the callbacks, comes before `in_progress` sets its code.
        site, value, callbacks = Site(), ['cue'], []
        frappe.db.after_rollback = types.SimpleNamespace(add=callbacks.append)

        def rollback():
            site.rollback()
            while callbacks:
                callbacks.pop(0)()
        frappe.db.rollback = rollback

        def action():
            taken = value.pop()
            request_log.give_back(lambda: value.append(taken))
            site.log.clear()  # the database undid the call
            return {'code': 'done'}
        with self.assertRaises(InProgress):
            request_log.once('self_check_in', RID, action)
        self.assertEqual((value, frappe.local.response.get('code')), (['cue'], 'in_progress'))

    def test_the_alert_of_an_undone_block_is_written_after_the_rollback_and_kept(self):
        for fails in ('', 'alert', 'rollback too'):
            with self.subTest(fails=fails):
                site, seen = Site(), []
                rollback = frappe.db.rollback

                def roll():
                    seen.append('rollback')
                    if fails == 'rollback too' and seen.count('rollback') == 2:
                        raise RuntimeError('the connection is gone')
                    rollback()
                frappe.db.rollback = roll
                frappe.db.commit = lambda: seen.append('commit')

                def alert(person):
                    seen.append((person, frappe.local.response.get('code')))
                    if fails:
                        raise RuntimeError('the alert inbox is off')

                def action():
                    site.log.clear()  # the database undid the call
                    return {'code': 'done'}
                with self.assertRaises(InProgress), block_alert(alert):
                    request_log.once('person_block', RID, action, 'worker@x')
                self.assertEqual(seen, ['rollback', ('worker@x', None), 'rollback' if fails else 'commit'])
                self.assertEqual(frappe.local.response.get('code'), 'in_progress', 'the refusal stands either way')

    def test_no_other_call_leaves_that_alert_or_commits(self):
        site, told = Site(), []
        frappe.db.commit = lambda: told.append('commit')

        def refused():
            raise Refused('no')

        def undone():
            site.log.clear()
            return {'code': 'done'}
        with block_alert(told.append):
            request_log.once('person_block', RID, lambda: {'code': 'done'})
            self.assertTrue(request_log.once('person_block', RID, dict)['repeated'])
            with self.assertRaises(Refused):
                request_log.once('person_block', RID + 'x', refused)
            with self.assertRaises(InProgress):
                request_log.once('check_in', RID + 'y', undone)
        self.assertEqual(told, [])

    def test_a_resend_that_got_in_between_does_not_vouch_for_the_undone_call(self):
        # The database undid this call; its resend, which waited for the ID, wrote its own row. Not this call's row.
        site, resend = Site(), Row(name='R9', request_id=RID, user='pm@x', method='person_block', outcome=None)

        def action():
            site.log.clear()
            site.log['R9'] = resend
            return {'code': 'done'}
        with self.assertRaises(InProgress):
            request_log.once('person_block', RID, action)
        self.assertIsNone(resend.outcome)


class Status(unittest.TestCase):
    def test_my_own_id_answers_the_call_the_record_and_the_notices(self):
        site = Site(user='sup@x')
        site.entries['FAE-1'] = Row(name='FAE-1', request_id=OTHER, captured_by='sup@x', state='Returned', revision=3,
                                    creation='2026-11-28 09:00:00')
        site.notices['FAE-1'] = 2
        request_log.once('submit', RID, lambda: {'name': 'FAE-1', 'state': 'Submitted'}, 'FAE-1')
        known = {'received': True, 'state': 'done', 'keep_days': 90}
        self.assertEqual(request_log.status(RID), dict(known, request_id=RID, found=[
            {'what': 'call', 'method': 'submit', 'at': '2026-11-28 10:00:00', 'entry': 'FAE-1',
             'answer': {'name': 'FAE-1', 'state': 'Submitted'}, 'state_now': 'Returned'}]))
        self.assertEqual(request_log.status(OTHER), dict(known, request_id=OTHER, found=[
            {'what': 'record', 'entry': 'FAE-1', 'at': '2026-11-28 09:00:00', 'state_now': 'Returned', 'revision': 3,
             'notices': 2}]))

    def test_a_capture_is_found_by_its_attempt_id_too(self):
        # P157: save_capture keeps its call under the attempt's capture_id; the entry is found by either ID.
        site = Site(user='sup@x')
        site.entries['FAE-1'] = Row(name='FAE-1', request_id=OTHER, last_capture_id=RID, captured_by='sup@x',
                                    state='Draft', revision=2, creation='2026-11-28 09:00:00')
        found = request_log.status(RID)['found']
        self.assertEqual([f['what'] for f in found], ['record'])
        self.assertEqual(found[0]['entry'], 'FAE-1')

    def test_someone_else_s_id_and_an_unknown_id_look_the_same(self):
        site = Site(user='sup@x')
        site.entries['FAE-1'] = Row(name='FAE-1', request_id=OTHER, captured_by='sup@x', state='Draft', revision=1)
        request_log.once('submit', RID, lambda: {'name': 'FAE-1', 'state': 'Submitted'}, 'FAE-1')
        frappe.session.user = 'curious@x'
        for request_id in (RID, OTHER, 'u' * 20):
            # P157 (point 6.2): a defined answer for an ID the server does not have; the app sends the call again
            # with the same ID.
            self.assertEqual(request_log.status(request_id), {'request_id': request_id, 'received': False,
                                                              'state': 'not_received', 'keep_days': 90, 'found': []})
        for bad in (None, '', 'short'):
            with self.assertRaises(Refused):
                request_log.status(bad)


class Abandoned(unittest.TestCase):
    """RS-1 (10 December 2026): a row written down whose answer never came answers `in_progress` only while its call
    may still run (ABANDONED_AFTER, 10 minutes); after that `not_received`, and the app's resend with the same ID
    removes the row and is carried out once. `status` itself (a GET) writes nothing."""

    def setUp(self):
        self.site = Site(user='sup@x')
        frappe.utils = types.SimpleNamespace(get_datetime=lambda v: datetime.fromisoformat(str(v)),
                                             now_datetime=lambda: datetime(2026, 12, 1, 12, 0, 0))
        self.addCleanup(delattr, frappe, 'utils')

    def left(self, minutes_ago, user='sup@x'):
        self.site.log['R0'] = Row(request_id=RID, user=user, method='self_check_in', outcome=None, name='R0',
                                  creation=f'2026-12-01 11:{60 - minutes_ago:02d}:00')

    def test_nine_minutes_is_still_running(self):
        self.left(9)
        answer = request_log.status(RID)
        self.assertEqual((answer['state'], answer['received']), ('in_progress', True))
        self.assertIn('R0', self.site.log, 'a call that may still run keeps its row')

    def test_eleven_minutes_is_not_received_and_the_resend_removes_the_row_and_runs_once(self):
        self.left(11)
        self.assertEqual(request_log.status(RID), {'request_id': RID, 'received': False, 'state': 'not_received',
                                                   'keep_days': 90, 'found': []})
        self.assertIn('R0', self.site.log, 'status writes nothing')
        carried = []
        out = request_log.once('self_check_in', RID, lambda: carried.append(1) or {'name': 'FAE-1'})
        self.assertNotIn('R0', self.site.log, 'the resend removed the abandoned row')
        self.assertEqual((out, carried), ({'name': 'FAE-1', 'request_id': RID}, [1]), 'the resend runs once')
        again = request_log.once('self_check_in', RID, lambda: self.fail('carried out twice'))
        self.assertTrue(again['repeated'])
        self.assertEqual(request_log.status(RID)['state'], 'done')

    def test_someone_else_s_abandoned_id_still_answers_not_received_and_is_left_alone(self):
        self.left(11, user='other@x')
        self.assertEqual(request_log.status(RID)['state'], 'not_received')
        self.assertIn('R0', self.site.log, 'nobody removes another person\'s row')

    def test_a_record_made_by_the_call_still_answers_done(self):
        self.left(11)
        self.site.entries['FAE-1'] = Row(name='FAE-1', request_id=RID, captured_by='sup@x', state='Draft', revision=1,
                                         creation='2026-12-01 11:49:00')
        self.assertEqual(request_log.status(RID)['state'], 'done')


class Surface(unittest.TestCase):
    API = (HR / 'api.py').read_text(encoding='utf-8')
    SERVICE = (HR / 'service.py').read_text(encoding='utf-8')

    def body(self, source, name):
        return source.split(f'def {name}(')[1].split('\ndef ')[0]

    def test_every_save_that_only_changes_a_record_goes_through_the_log(self):
        for name in ('verify', 'submit', 'review', 'review_many', 'self_check_out'):
            self.assertRegex(self.API, r"@frappe\.whitelist\(methods=\['POST'\]\)\s*def " + name + r'\(', name)
            self.assertIn(f"request_log.once('{name}', ", self.body(self.API, name), name)
        for name, key in (('save_capture', "request_log.once('save_capture', capture_id"),
                          ('self_check_in', "request_log.once('self_check_in', request_id")):
            self.assertIn(key, self.body(self.API, name), 'the calls that make an entry are kept once too (P157)')
        self.assertRegex(self.API, r"@frappe\.whitelist\(methods=\['GET'\]\)\s*def request_status\(request_id\)")
        self.assertNotIn('user', self.body(self.API, 'request_status').replace('require_user()', ''),
                         'nobody asks about someone else')

    def test_a_decision_is_made_on_the_revision_the_person_saw(self):
        check = self.body(self.SERVICE, 'check_revision')
        self.assertIn('cint(revision) != doc.revision', check)
        self.assertIn('frappe.TimestampMismatchError', check)
        self.assertIn("if revision is None or revision == '':\n        return", check, 'older apps send none')
        self.assertIn('A different approver must review', self.body(self.SERVICE, 'may_review'))  # P332: review_entry's check
        for name, allowed in (('review_entry', 'may_review(doc,user)'), ('verify_entry', 'Only the assigned engineer')):
            body = self.body(self.SERVICE, name)
            self.assertIn('check_revision(doc, revision)', body, name)
            self.assertLess(body.index(allowed), body.index('check_revision(doc, revision)'),
                            'who may decide comes first: a person who may not gets "not allowed", not the state')
            first_answer = body.index('return {')
            self.assertLess(body.index('check_revision(doc, revision)'), first_answer,
                            'also before "already decided": someone else may have decided it')
            self.assertLess(body.index('lock_'), body.index('check_revision(doc, revision)'), 'on the locked record')

    def test_the_lists_give_the_revision_to_send_back(self):
        self.assertIn("'verification_method', 'revision',", self.body(self.API, 'approvals'))
        self.assertIn("'captured_by', 'revision']", self.body(self.API, 'verifications'))

    def test_several_entries_each_say_what_happened_in_a_code(self):
        many = self.body(self.SERVICE, 'review_many')
        self.assertIn("ok=True,code='done'", many)
        self.assertIn('**refusal(name,exc)', many)
        self.assertIn("frappe.db.rollback(save_point='review_many')", many, 'one refusal does not undo the others')
        refusal = self.body(self.SERVICE, 'refusal')
        for code in ("'not_allowed'", "'refused'", "'changed'"):
            self.assertIn(code, refusal)
        self.assertLess(refusal.index('frappe.PermissionError'), refusal.index("frappe.db.get_value"),
                        'a person who may not decide is told nothing about the record')

    def test_the_log_is_read_only_kept_ninety_days_and_holds_no_text_of_its_own(self):
        doc = json.loads((HR / 'doctype/app_request/app_request.json').read_text(encoding='utf-8'))
        self.assertEqual([(p['role'], p['write'], p['create'], p['delete']) for p in doc['permissions']],
                         [('System Manager', 0, 0, 0)])
        fields = {f['fieldname']: f for f in doc['fields']}
        self.assertEqual(fields['request_id'].get('unique'), 1, 'the database itself refuses a second one')
        self.assertTrue(all(f.get('read_only') for f in fields.values()))
        self.assertEqual(doc['module'], 'Custom HR')
        self.assertIn('ControlledDocument', (HR / 'doctype/app_request/app_request.py').read_text(encoding='utf-8'))
        self.assertEqual(request_log.KEEP_DAYS, 90)
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        self.assertIn('erpnext_drive_integrations.custom_hr.request_log.purge', hooks.split('"daily"')[1])




class EveryWrite(unittest.TestCase):
    """P157 (owner, 1 December 2026; the developer's S-I1 to S-I9): a fingerprint of what was sent, the header as the
    ID, the keep time as a setting, and every write the app makes through the log."""

    def test_the_same_id_with_other_content_is_refused_with_its_own_code(self):
        site = Site()
        first = request_log.once('review', RID, lambda: {'name': 'FAE-1', 'state': 'Approved'},
                                 content={'name': 'FAE-1', 'decision': 'Approve'})
        self.assertEqual(first['state'], 'Approved')
        self.assertEqual(list(site.log.values())[0].content_digest,
                         request_log.fingerprint({'name': 'FAE-1', 'decision': 'Approve'}), 'only the hash is kept')
        self.assertEqual(request_log.once('review', RID, lambda: self.fail('twice'),
                                          content={'decision': 'Approve', 'name': 'FAE-1'})['repeated'], True,
                         'the same content in another order is the same request')
        with self.assertRaises(Refused) as refused:
            request_log.once('review', RID, lambda: self.fail('carried out for other content'),
                             content={'name': 'FAE-1', 'decision': 'Reject'})
        self.assertEqual(str(refused.exception), request_log.MISMATCH)
        self.assertEqual(frappe.local.response.get('code'), 'request_id_mismatch')

    def test_review_many_with_a_site_is_the_same_request_only_for_that_site(self):
        # P315 (review): `site` is in the content when sent; the same ID for another site is refused, never carried out.
        site = Site()
        names = [{'name': 'FAE-1', 'revision': 2, 'decision': 'Reject'}]
        sent = lambda where: dict(names=names, decision=None, remarks='', site=where)
        self.assertEqual(request_log.once('review_many', RID, lambda: [{'name': 'FAE-1', 'ok': True}], content=sent('SITE-1'))['request_id'], RID)
        self.assertTrue(request_log.once('review_many', RID, lambda: self.fail('twice'), content=sent('SITE-1'))['repeated'])
        with self.assertRaises(Refused):
            request_log.once('review_many', RID, lambda: self.fail('carried out for another site'), content=sent('SITE-2'))
        self.assertEqual(frappe.local.response.get('code'), 'request_id_mismatch')
        api = (HR / 'api.py').read_text(encoding='utf-8')
        body = api.split('def review_many(')[1].split('\n\n\n')[0]
        self.assertIn("content['site'] = site", body)
        self.assertIn('service.review_many(data(names), decision, remarks, cause=cause, site=site)', body)
        self.assertIn("content['cause'] = cause", body)  # P316: only when given

    def test_rows_kept_before_have_no_fingerprint_and_tasks_rows_keep_theirs_in_the_name(self):
        site = Site()
        site.log['R0'] = Row(request_id=RID, user='pm@x', method='review', name='R0', outcome=json.dumps({'ok': 1}))
        self.assertTrue(request_log.once('review', RID, lambda: self.fail('twice'), content={'any': 1})['repeated'])
        values = {'title': 'Fix the gate'}
        short = request_log.fingerprint(values)[:20]
        site.log['R1'] = Row(request_id=OTHER, user='pm@x', method='team_tasks.add:' + short, name='R1',
                             outcome=json.dumps({'ok': True, 'name': 'T-1'}))
        self.assertEqual(request_log.once('team_tasks.add', OTHER, lambda: self.fail('twice'), content=values)['name'],
                         'T-1')
        with self.assertRaises(Refused):
            request_log.once('team_tasks.add', OTHER, lambda: self.fail('other content'), content={'title': 'Other'})
        self.assertEqual(frappe.local.response.get('code'), 'request_id_mismatch')

    def test_without_the_argument_the_header_is_the_id(self):
        site = Site()
        frappe.get_request_header = lambda key, default=None: RID if key == 'X-Request-ID' else default
        self.addCleanup(delattr, frappe, 'get_request_header')
        request_log.once('submit', None, lambda: {'name': 'FAE-1'})
        self.assertEqual(list(site.log.values())[0].request_id, RID)
        self.assertEqual(request_log.once('submit', None, lambda: self.fail('twice'))['repeated'], True)
        self.assertEqual(request_log.once('submit', RID, lambda: self.fail('twice'))['repeated'], True,
                         'the argument and the header may both be sent, when they agree')
        with self.assertRaises(Refused):  # P157 review (M2): two different IDs for one call
            request_log.once('submit', OTHER, lambda: self.fail('carried out under two IDs'))
        self.assertEqual(frappe.local.response.get('code'), 'request_id_mismatch')
        self.assertEqual(request_log.once('save_capture', OTHER, lambda: {'name': 'FAE-2'}, header=False)['request_id'],
                         OTHER, 'a call kept under another ID (capture_id) does not compare it with the header')
        frappe.get_request_header = lambda key, default=None: 'not an id' if key == 'X-Request-ID' else default
        self.assertEqual(request_log.once('submit', None, lambda: {'name': 'FAE-3'}), {'name': 'FAE-3'},
                         'a header that is not an ID is ignored, never refused')

    def test_the_keep_time_is_a_setting_never_under_ninety_days(self):
        from erpnext_drive_integrations.custom_hr import face_settings
        setting = face_settings.BY_KEY['request_keep_days']
        self.assertEqual((setting.default, setting.low, setting.high), (90, 90, 365))
        self.assertEqual(request_log.keep_days(), 90)
        # P157 review (L6): the admin's value is used; only settings that do not exist yet give the default.
        frappe.db.get_singles_dict = lambda doctype, cast=False: {'request_keep_days': 120}
        self.addCleanup(delattr, frappe.db, 'get_singles_dict')
        self.assertEqual(request_log.keep_days(), 120)
        with self.assertRaises(face_settings.SettingError):
            face_settings.resolve({'request_keep_days': 30})
        definition = json.loads((HR / 'doctype/field_face_settings/field_face_settings.json').read_text(encoding='utf-8'))
        self.assertIn('request_keep_days', definition['field_order'])
        self.assertIn('keep_days()', (HR / 'request_log.py').read_text(encoding='utf-8').split('def purge(')[1])

    def test_every_write_the_app_makes_goes_through_the_log(self):
        root = ROOT / 'erpnext_drive_integrations'
        calls = {
            'custom_hr/api.py': ('verify', 'save_capture', 'submit', 'review', 'hr_confirm', 'review_many',
                                 'attendance_exception_review', 'attendance_exception_record_day', 'attendance_day_cancel',
                                 'attendance_closing_enter', 'attendance_closing_late_seen', 'self_check_in', 'self_correct', 'self_check_out',
                                 'face_enrol', 'face_registration_decide', 'face_capture', 'face_queue_resolve',
                                 'face_queue_reject'),
            'custom_hr/face_api.py': ('face_phone_register', 'face_phone_revoke', 'face_phone_lift', 'face_unblock'),
            'custom_hr/face_sync.py': ('sync', 'request_reregistration'),
            'team_tasks/inbox.py': ('read',),
            'mobile_push/api.py': ('register_device', 'unregister_device'),
            'drive_store/api.py': ('upload_photo',),
            'notifications/approvals.py': ('amend_once',),   # approval_amend (P238)
        }
        for path, names in calls.items():
            source = (root / path).read_text(encoding='utf-8')
            for name in names:
                body = source.split(f'def {name}(')[1].split('\ndef ')[0]
                self.assertIn('request_log.once(', body, f'{path} {name}')
                self.assertIn('content=', body, f'{path} {name}: with the fingerprint of what was sent')
        tasks = (root / 'team_tasks/api.py').read_text(encoding='utf-8').split('def _once(')[1].split('\ndef ')[0]
        self.assertIn('request_log.given(request_id)', tasks, 'Tasks take the header too')
        self.assertIn('content=values', tasks)

    def test_the_app_request_keeps_a_fingerprint_field(self):
        definition = json.loads((HR / 'doctype/app_request/app_request.json').read_text(encoding='utf-8'))
        field = next(f for f in definition['fields'] if f['fieldname'] == 'content_digest')
        self.assertEqual((field['fieldtype'], field['read_only'], field['length']), ('Data', 1, 64))
        self.assertIn('content_digest', definition['field_order'])

    def test_the_calls_that_make_an_entry_answer_a_resend_in_full(self):
        service = (HR / 'service.py').read_text(encoding='utf-8')
        own = service.split('def self_capture(')[1].split('\ndef ')[0]
        self.assertIn("self_answer(frappe.get_doc('Field Attendance Entry',existing.name),repeated=True)", own)
        self.assertIn("'request_id_mismatch'", service.split('def capture(')[1].split('\ndef ')[0])
        self.assertNotIn("frappe.throw('This request identifier is already used.')", service,
                         '"already used" always carries its code (S-I6)')


class Review(unittest.TestCase):
    """The independent review of P157 (60a28c1): an answer that never came, the app's ID required, two IDs, the
    answer's fields that describe now, rate limits, a payload that is no object."""

    def test_a_row_left_without_its_answer_long_ago_is_removed_and_the_call_carried_out(self):
        # H2: a call that committed its ID row and then failed would otherwise answer in_progress for 90 days.
        site = Site()
        frappe.utils = types.SimpleNamespace(get_datetime=lambda v: datetime.fromisoformat(str(v)),
                                             now_datetime=lambda: datetime(2026, 12, 1, 12, 0, 0))
        self.addCleanup(delattr, frappe, 'utils')
        site.log['R0'] = Row(request_id=RID, user='pm@x', method='review', outcome=None, name='R0',
                             creation='2026-12-01 11:00:00')
        # RS-1 (10 December 2026): an hour without its answer is abandoned: `status` says so and writes nothing.
        self.assertEqual(request_log.status(RID)['state'], 'not_received', 'L1: no answer yet is not "done"')
        self.assertIn('R0', site.log, 'a GET removes nothing; the resend does')
        self.assertEqual(request_log.once('review', RID, lambda: {'name': 'FAE-1', 'state': 'Approved'}),
                         {'name': 'FAE-1', 'state': 'Approved', 'request_id': RID})
        self.assertNotIn('R0', site.log, 'the abandoned row is gone')
        # A row from a call that may still be running (within ten minutes) is waited for, as before.
        site = Site()
        site.log['R0'] = Row(request_id=RID, user='pm@x', method='review', outcome=None, name='R0',
                             creation='2026-12-01 11:55:00')
        with self.assertRaises(InProgress):
            request_log.once('review', RID, lambda: self.fail('carried out while the first may still run'))

    def test_no_commit_inside_a_call_that_keeps_its_id(self):
        # H2 at the source: the refused phone's record is written by a background job, never by a commit here.
        phone = (HR / 'face_phone.py').read_text(encoding='utf-8')
        register = phone.split('def register(')[1].split('\ndef ')[0]
        self.assertNotIn('commit()', register)
        self.assertIn("face_phone.record_refused'", register)
        self.assertIn('enqueue_after_commit=False', register)
        # N5 (re-review): every module whose calls the log wraps, and what they call.
        package = ROOT / 'erpnext_drive_integrations'
        files = [package / 'drive_store' / 'api.py', package / 'drive_store' / 'drive.py',
                 package / 'mobile_push' / 'api.py', package / 'mobile_push' / 'rules.py']
        files += sorted((package / 'team_tasks').glob('*.py'))
        # The real-database check is run through Bench on a marked test site, never in a request: it commits made-up
        # rows, so that two connections meet at them, and deletes them.
        files += [f for f in sorted(HR.glob('*.py')) if f.name != 'real_database_integration_tests.py']
        files += sorted((HR / 'doctype').rglob('*.py'))
        # P158 6(b) (joined on #218): the background re-check job commits per capture by design. It runs outside any
        # request, never inside a call the log keeps; only these three job functions of face_sync may commit.
        jobs = {('face_sync.py', 'drain_site'), ('face_sync.py', 'check_capture'), ('face_sync.py', '_move_on')}
        # P144 (joined on #218): load_test is a bench-only tool for made-up accounts, never whitelisted, never a request.
        jobs |= {('load_test.py', name) for name in ('make_accounts', '_make', 'remove_keys')}
        # P172: the presence rules' background jobs, queued with enqueue_after_commit=False, never run in a request.
        jobs |= {('presence.py', name) for name in ('end_sessions_job', 'record_incident_job')}
        # P217 (S10): the live check of commit and rollback callbacks, `bench execute` on a test site, never a request.
        jobs |= {('signed_decision_integration_tests.py', 'run')}
        # P332 follow-up (agreed by the owner's agent, 22 December 2026): the minute scheduler's automatic check-out
        # commits per entry so it holds one employee's locks at a time; never whitelisted, never a request.
        jobs |= {('checkout.py', 'close_due_entries')}
        # P319 (agreed by the owner, 22 December 2026): the alert of a call the database undid, right after its rollback.
        jobs |= {('request_log.py', '_tell_undone')}
        # P398: a call whose lock was lost to a commit inside it: after its rollback, only its own row goes, right before its refusal.
        jobs |= {('request_log.py', 'lost')}
        # P360: the minute scheduler's look at app passwords: each part is kept by itself, so one that fails takes no alert with it; never whitelisted.
        jobs |= {('app_passwords.py', '_keep')}
        # P416: the fifteen-minute job of the daily closing keeps each site and day by itself (`run`, and `look_at`, queued after the commit of
        # the cancel it follows); never whitelisted, never a request.
        jobs |= {('attendance_closing.py', '_saved')}
        # P411: after the rollback of an unblock nothing of it is left; what is written then (an alert, whom it is about) is its own. And the
        # five-minute job for the keys of blocked people.
        jobs |= {('admin_tools.py', '_close_again'), ('admin_tools.py', 'close_blocked_keys')}
        # 27 December 2026: a window that is over ends in the auth hook, before the call and its request ID are looked at.
        jobs |= {('personal_window.py', 'before_work')}
        # 27 December 2026: a read that is refused because the record became the owner's keeps the end of its case. The call
        # (`personal_api`, the administrator's read) takes no request_id, and nothing else was written in that request.
        jobs |= {('personal_window.py', 'read')}
        # P398: a wrong try at getting ownership back is counted before its refusal (open calls without a request_id, so
        # there is no request row to keep), and the two repair steps that only run by bench.
        jobs |= {('owner_recovery.py', '_counted'), ('ownership.py', 'take_from_server'), ('ownership.py', 'accept_on_server')}
        # P398: a step of the ten-minute job, the jobs for the mails to the owner's recovery address and for a lift that was cut short, and what is
        # carried out after `once` has ended and its answer is kept (`request_log.then`, and `_unlock` with its `_lock_again` and `_open_key`, which only it and that job call).
        jobs |= {('personal_window.py', '_alone'), ('owner_recovery.py', 'send_mails'), ('owner_recovery.py', '_next_mail'),
                 ('administrators.py', 'finish_lifts'), ('administrators.py', '_open_key'), ('administrators.py', '_lock_again'), ('request_log.py', 'then')}
        # P398: the owner's stop takes its locks as the first statements of a transaction, before its ID is looked at.
        jobs |= {('owner_recovery.py', 'hold_for_stop')}
        import ast
        for path in files:
            if path.exists():
                text = path.read_text(encoding='utf-8')
                for node in ast.parse(text).body:
                    if not isinstance(node, ast.FunctionDef) or (path.name, node.name) in jobs:
                        continue
                    body = ast.get_source_segment(text, node) or ''
                    self.assertNotIn('db.commit(', body, f'{path}:{node.name}')
                outside = '\n'.join(ast.get_source_segment(text, n) or '' for n in ast.parse(text).body
                                    if not isinstance(n, ast.FunctionDef))
                self.assertNotIn('db.commit(', outside, str(path))

    def test_every_live_check_refuses_a_site_that_is_not_a_test_copy(self):
        import ast
        files = sorted((ROOT / 'erpnext_drive_integrations').rglob('*integration_tests.py'))
        self.assertGreaterEqual(len(files), 4)
        for path in files:
            text = path.read_text(encoding='utf-8')
            calls = {node.name: [ast.unparse(line) for line in node.body] for node in ast.parse(text).body
                     if isinstance(node, ast.FunctionDef)}
            first = [line for line in calls['run'] if not line.startswith(("'", '"'))][0]
            guard = first.split('(')[0]
            self.assertIn('app_settings.require_test_tier()', calls.get(guard, [first]), f'{path.name}: {first}')
            if 'clean' in calls:  # it deletes: it goes through the journal's lock, and that asks first
                self.assertTrue(calls['clean'][-1].startswith('with only_run()'), path.name)
                before = [line for line in calls['only_run'] if not line.startswith('with ')]
                self.assertIn('app_settings.require_test_tier()', before, path.name)

    def test_the_phone_app_must_send_an_id_the_web_pages_need_not(self):
        # M3 (decided: there is no older phone app): X-App-Version sent and no ID: refused.
        site = Site()
        site.headers['X-App-Version'] = '1.0.0'
        with self.assertRaises(Refused) as refused:
            request_log.once('submit', None, lambda: self.fail('carried out without an ID'))
        self.assertEqual((str(refused.exception), frappe.local.response.get('code')),
                         (request_log.NEEDED, 'request_id_needed'))
        self.assertEqual(request_log.once('face_identify', None, lambda: {'decision': 'none'}, required=False),
                         {'decision': 'none'}, 'a check that writes nothing without its attempt needs none')
        del site.headers['X-App-Version']
        self.assertEqual(request_log.once('submit', None, lambda: {'name': 'FAE-1'}), {'name': 'FAE-1'},
                         'the web page sends no app version and works as before')

    def test_a_repeat_reads_the_fields_that_describe_now_again(self):
        # M5: the clock, the phone's state and the limits of a repeated answer are today's, not the first answer's.
        Site()
        now = {'phone_state': {'state': 'keep'}, 'server_now_utc': '2026-12-01T10:00:00+00:00'}
        request_log.once('face_sync', RID, lambda: dict(now, captures=[]), refresh=lambda: {})
        later = {'phone_state': {'state': 'wipe'}, 'server_now_utc': '2026-12-03T10:00:00+00:00'}
        again = request_log.once('face_sync', RID, lambda: self.fail('twice'), refresh=lambda: later)
        self.assertEqual((again['phone_state'], again['server_now_utc'], again['captures'], again['repeated']),
                         (later['phone_state'], later['server_now_utc'], [], True))
        api = (HR / 'face_api.py').read_text(encoding='utf-8').split('def face_phone_register(')[1].split('\ndef ')[0]
        self.assertIn('refresh=lambda: face_phone.fresh_state(device_id)', api)
        sync = (HR / 'face_sync.py').read_text(encoding='utf-8').split('def sync(')[1].split('\ndef ')[0]
        self.assertIn('refresh=lambda: face_phone.fresh_state(device_id)', sync)

    def test_a_resend_with_a_kept_answer_is_not_counted_by_the_rate_limits(self):
        # L4.
        Site()
        self.assertFalse(request_log.is_repeat('face_enrol', RID))
        request_log.once('face_enrol', RID, lambda: {'ok': True})
        self.assertTrue(request_log.is_repeat('face_enrol', RID))
        self.assertFalse(request_log.is_repeat('face_sync', RID), 'only the same call')
        self.assertFalse(request_log.is_repeat('face_enrol', 'short'), 'never refuses: the call itself does')
        counted = []
        limited = lambda fn: (lambda *a, **k: counted.append(1) or fn(*a, **k))  # noqa: E731
        call = request_log.repeats_unlimited('face_enrol', lambda kwargs: kwargs.get('request_id'), limited)(
            lambda request_id=None: 'answered')
        self.assertEqual((call(request_id=RID), counted), ('answered', []))
        self.assertEqual((call(request_id=OTHER), counted), ('answered', [1]))
        settings = (HR / 'face_settings.py').read_text(encoding='utf-8').split('def limited(')[1].split('\ndef ')[0]
        self.assertIn('request_log.is_repeat(method, id_of(kwargs), header)', settings)
        api = (HR / 'api.py').read_text(encoding='utf-8')
        for line in ("@face_settings.limited('enrol_per_hour', 'face_enrol'",
                     "@face_settings.limited('identify_per_hour', 'face_identify'",
                     "@face_settings.limited('capture_per_hour', 'face_capture'"):
            self.assertIn(line, api)

    def test_a_payload_that_is_no_object_is_refused_plainly(self):
        # L7.
        Site()
        self.assertEqual(request_log.payload('{"a": 1}'), {'a': 1})
        for bad in ('[1]', '"text"', 'not json', None, 7, ['x']):
            with self.assertRaises(Refused, msg=repr(bad)):
                request_log.payload(bad)
            self.assertEqual(frappe.local.response.get('code'), 'payload_invalid')

    def test_a_pick_is_kept_once_by_its_attempt_and_needs_one(self):
        # M1: a resent pick counts once towards the picks and hand-mark limits; the project manager is told once.
        body = (HR / 'api.py').read_text(encoding='utf-8').split('def face_identify(')[1].split('\ndef ')[0]
        self.assertIn("request_log.once('face_identify', attempt_id", body)
        self.assertIn("'attempt_id_needed'", body)
        self.assertLess(body.index("'attempt_id_needed'"), body.index('request_log.once('))
        self.assertIn('header=False', body)


class ReReview(unittest.TestCase):
    """The re-review of 22d316f: the refused phone's record, save_capture's header, a pick's own key."""

    def setUp(self):
        # The job's own code, run on its own: face_phone needs the face engine's libraries, which this light test has
        # not; the function is taken from the module's source as it is.
        import ast
        self.site = Site()
        self.saved, self.records = [], {}
        source = (HR / 'face_phone.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        wanted = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name == 'record_refused')
                  or (isinstance(n, ast.Assign) and any(getattr(t, 'id', '') == 'NO_RECORD' for t in n.targets))]
        self.assertEqual(len(wanted), 2)
        names = dict(frappe=types.SimpleNamespace(get_doc=lambda values: Doc(values)), PHONE='Field Face Phone',
                     _phone=lambda user, device_id: self.records.get((user, device_id)),
                     _save=lambda doc: self.saved.append(dict(doc)))
        exec(compile(ast.Module(body=wanted, type_ignores=[]), 'face_phone.py', 'exec'), names)
        self.phone = types.SimpleNamespace(record_refused=names['record_refused'])

    def test_the_refused_record_is_written_only_when_the_record_is_as_the_call_saw_it(self):
        # N1: a registration, a revocation or a lift since the refused call wins.
        values = {'attestation_code': 'not_attested'}
        self.phone.record_refused('sup@x', 'dev-1', '2026-12-01 10:00:00', values, seen='none')
        self.assertEqual(self.saved[-1]['state'], 'Refused', 'no record then, none now: written')
        self.records[('sup@x', 'dev-1')] = Doc(dict(state='Active', modified='2026-12-01 10:00:05'))
        self.phone.record_refused('sup@x', 'dev-1', '2026-12-01 10:00:00', values, seen='none')
        self.assertEqual(len(self.saved), 1, 'a record made since (a registration that succeeded) wins')
        self.phone.record_refused('sup@x', 'dev-1', '2026-12-01 10:00:00', values, seen='2026-12-01 09:00:00')
        self.assertEqual(len(self.saved), 1, 'changed since the call read it: left alone')
        self.phone.record_refused('sup@x', 'dev-1', '2026-12-01 10:00:00', values, seen='2026-12-01 10:00:05')
        self.assertEqual(self.saved[-1]['state'], 'Refused', 'unchanged: written')
        self.records[('sup@x', 'dev-1')] = Doc(dict(state='Revoked', modified='2026-12-01 11:00:00'))
        self.phone.record_refused('sup@x', 'dev-1', '2026-12-01 10:00:00', values, seen='2026-12-01 11:00:00')
        self.assertEqual(len(self.saved), 2, 'a revoked record is never touched')
        register = (HR / 'face_phone.py').read_text(encoding='utf-8').split('def register(')[1].split('\ndef ')[0]
        self.assertIn('seen=NO_RECORD if doc.is_new() else str(doc.modified)', register)

    def test_one_record_per_person_and_phone(self):
        # N1: the unique index, added only when no duplicates exist (reported by a patch first, never failing).
        controller = (HR / 'doctype/field_face_phone/field_face_phone.py').read_text(encoding='utf-8')
        self.assertIn("frappe.db.add_unique(DOCTYPE, ['user', 'device_id'], UNIQUE)", controller)
        self.assertLess(controller.index('if duplicates():'), controller.index('add_unique('))
        patches = (ROOT / 'erpnext_drive_integrations/patches.txt').read_text(encoding='utf-8')
        pre = patches.split('[post_model_sync]')[0]
        self.assertIn('erpnext_drive_integrations.custom_hr.patches.face_phone_duplicates', pre,
                      'reported before the model sync adds the index')
        patch = (HR / 'patches/face_phone_duplicates.py').read_text(encoding='utf-8')
        self.assertIn("frappe.db.table_exists('Field Face Phone')", patch)
        self.assertNotIn('throw', patch)

    def test_save_capture_neither_reads_nor_compares_the_header(self):
        # N2: the payload's request_id names the entry; the call's key is the capture_id.
        self.site.headers['X-Request-ID'] = OTHER
        self.assertEqual(request_log.given(RID, header=False), RID)
        body = (HR / 'api.py').read_text(encoding='utf-8').split('def save_capture(')[1].split('\ndef ')[0]
        self.assertIn('with_payload_id(payload, header=False)', body)
        self.assertIn('header=False', body.split('request_log.once(')[1])

    def test_a_pick_is_kept_under_its_own_part_of_the_attempt_id(self):
        # N3: the face check and the pick after it may share one attempt ID.
        request_log.once('face_identify', RID, lambda: {'decision': 'none'}, required=False, header=False)
        picked = request_log.once('face_identify', RID, lambda: {'decision': 'match', 'pick': {}}, required=False,
                                  header=False, part='pick', content={'employee': 'EMP-1'})
        self.assertEqual(picked['request_id'], RID + ':pick')
        self.assertTrue(request_log.is_repeat('face_identify', RID + ':pick', header=False))
        self.assertEqual(request_log.status(RID + ':pick')['state'], 'done')
        with self.assertRaises(Refused):
            request_log.status(RID + ':other!')
        body = (HR / 'api.py').read_text(encoding='utf-8').split('def face_identify(')[1].split('\ndef ')[0]
        self.assertIn("part='pick' if employee else None", body)


class Doc(dict):
    """Just enough of a Frappe document for the refused phone's record."""
    __getattr__ = dict.get

    def update(self, values):
        dict.update(self, values)


if __name__ == '__main__':
    unittest.main()
