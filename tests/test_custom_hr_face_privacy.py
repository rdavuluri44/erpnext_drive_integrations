"""custom-hr face attendance: what each person may learn (P95; owner and MD, 29 November 2026; the second review).

The search covers the whole project, so the answers must not: name workers the caller does not record, list the
project's people to a supervisor, say whose face a refused enrolment matched, or show the live-face score outside a
trial site. HR's trial path is identification only. These run against the real module with a stand-in for Frappe.
"""
import ast
import os
import sys
from unittest import mock
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'


class Refused(Exception):
    pass


def _stand_in_frappe():
    frappe = sys.modules.setdefault('frappe', types.ModuleType('frappe'))
    if not hasattr(frappe, 'conf'):
        frappe.conf = {}
    for name, value in (('_', lambda text: text), ('ValidationError', Exception)):
        if not hasattr(frappe, name):
            setattr(frappe, name, value)
    utils = sys.modules.setdefault('frappe.utils', types.ModuleType('frappe.utils'))
    if not hasattr(utils, 'now_datetime'):
        utils.now_datetime = lambda: None
    password = sys.modules.setdefault('frappe.utils.password', types.ModuleType('frappe.utils.password'))
    for name in ('encrypt', 'decrypt'):
        if not hasattr(password, name):
            setattr(password, name, lambda value: value)
    return frappe


FRAPPE = _stand_in_frappe()
from erpnext_drive_integrations.custom_hr import face_service  # noqa: E402

NAMES = {'EMP-MINE': 'Worker Mine', 'EMP-OTHER': 'Worker Other', 'EMP-MINE-2': 'Worker Mine Two'}


class Base(unittest.TestCase):
    patched = ('require_enabled', 'require_user', 'require_face_taker', 'engine', 'rules', 'recognise', 'recordable',
               'config', 'is_hr', 'is_manager', 'roster_for', 'site_access', 'supervised_users')

    def setUp(self):
        self.saved = {n: getattr(face_service, n) for n in self.patched}
        self.saved_frappe = {n: getattr(FRAPPE, n, None) for n in ('throw', 'get_all', 'PermissionError', 'db',
                                                                     'log_error', 'ValidationError')}
        FRAPPE.ValidationError = type('ValidationError', (Exception,), {})  # as in Frappe: not every error
        self.saved_service = sys.modules.get('erpnext_drive_integrations.custom_hr.service')
        stand_in = types.ModuleType('erpnext_drive_integrations.custom_hr.service')
        stand_in.decode_photo = lambda photo: b'jpeg'
        sys.modules['erpnext_drive_integrations.custom_hr.service'] = stand_in
        FRAPPE.PermissionError = Refused

        def throw(message, exc=Exception):
            raise exc(message)
        FRAPPE.throw = throw
        FRAPPE.log_error = lambda **kw: None
        self.user = 'sup'
        self.conf = {}
        face_service.require_enabled = lambda: None
        face_service.require_user = lambda: self.user
        face_service.require_face_taker = lambda site, user: None
        face_service.engine = lambda: types.SimpleNamespace(model_id='m')
        face_service.rules = lambda: {}
        face_service.config = lambda: self.conf
        face_service.is_hr = lambda user: user == 'hr'
        face_service.is_manager = lambda user: user == 'manager'
        face_service.recordable = lambda site, user, employees, shift=None: {'EMP-MINE', 'EMP-MINE-2'} & set(employees)

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(face_service, n, v)
        for n, v in self.saved_frappe.items():
            if v is None:
                if hasattr(FRAPPE, n):
                    delattr(FRAPPE, n)
            else:
                setattr(FRAPPE, n, v)
        if self.saved_service is None:
            sys.modules.pop('erpnext_drive_integrations.custom_hr.service', None)
        else:
            sys.modules['erpnext_drive_integrations.custom_hr.service'] = self.saved_service

    def names(self, doctype, filters=None, fields=None, as_list=False, **kw):
        wanted = filters['name'][1]
        return [(e, NAMES[e]) for e in wanted if e in NAMES]

    def identify_with(self, result):
        FRAPPE.get_all = self.names
        face_service.recognise = lambda site, photo, model, limits: dict(
            {'deployed': 3, 'not_enrolled': 0, 'needs_re_enrolment': 0, 'live': 0.97}, **result)
        return face_service.identify('site-1', 'photo')


class Identify(Base):
    def test_a_supervisor_sees_only_workers_they_record(self):
        answer = self.identify_with({'decision': 'match', 'employee': 'EMP-MINE',
                                     'candidates': [('EMP-MINE', 0.8), ('EMP-OTHER', 0.3)]})
        self.assertEqual(answer['decision'], 'match')
        self.assertEqual([c['employee'] for c in answer['candidates']], ['EMP-MINE'])

    def test_another_teams_worker_is_neither_named_nor_matched(self):
        answer = self.identify_with({'decision': 'match', 'employee': 'EMP-OTHER',
                                     'candidates': [('EMP-OTHER', 0.8), ('EMP-MINE', 0.2)]})
        self.assertEqual((answer['decision'], answer['employee']), ('uncertain', None))
        self.assertEqual(answer['note'], face_service.OTHER_TEAM)
        self.assertEqual(answer['candidates'], [], 'nobody offered: the face clearly matched someone else')
        self.assertNotIn('EMP-OTHER', str(answer))
        self.assertNotIn('Worker Other', str(answer))

    def test_the_live_score_only_on_a_trial_site(self):
        result = {'decision': 'match', 'employee': 'EMP-MINE', 'candidates': [('EMP-MINE', 0.8)]}
        self.assertNotIn('live', self.identify_with(result))
        self.conf = {'test_crowd': True}
        with mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': 'test'}):
            self.assertEqual(self.identify_with(result)['live'], 0.97)
        with mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': 'production'}):
            self.assertNotIn('live', self.identify_with(result), 'production shows no live score, whatever its config')

    def test_hr_on_a_trial_site_sees_everyone_and_records_nothing(self):
        self.user, self.conf = 'hr', {'hr_may_capture': True}
        with mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': 'test'}):
            answer = self.identify_with({'decision': 'match', 'employee': 'EMP-OTHER', 'candidates': [('EMP-OTHER', 0.8)]})
        self.assertEqual(answer['employee'], 'EMP-OTHER')

    def test_hr_may_capture_does_nothing_on_production(self):
        # P95 follow-up: on production the setting would be a company-wide face search for HR
        self.conf = {'hr_may_capture': True}
        with mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': 'production'}):
            self.assertFalse(face_service.hr_may_capture())
        with mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': 'test'}):
            self.assertTrue(face_service.hr_may_capture())

    def test_an_engine_failure_is_a_plain_message(self):
        FRAPPE.get_all = self.names

        def broken(*a):
            raise RuntimeError('model file missing')
        face_service.recognise = broken
        with self.assertRaises(Exception) as raised:
            face_service.identify('site-1', 'photo')
        self.assertIn('could not read this photograph', str(raised.exception))


class Recordable(Base):
    """`recordable` follows the team screen's own marks, so a worker moved for one shift is offered to the
    supervisor who has them tonight, not to the one who has them on paper."""

    def setUp(self):
        super().setUp()
        face_service.recordable = self.saved['recordable']
        self.saved_api = sys.modules.get('erpnext_drive_integrations.custom_hr.api')
        api = types.ModuleType('erpnext_drive_integrations.custom_hr.api')
        marks = {'Day': [('EMP-MINE', True), ('EMP-OTHER', False)], 'Night': [('EMP-OTHER', True)]}
        api.team = lambda site, shift: {'workers': [types.SimpleNamespace(employee=e, get=lambda k, c=c: c)
                                                    for e, c in marks[shift]]}
        sys.modules['erpnext_drive_integrations.custom_hr.api'] = api
        FRAPPE.db = types.SimpleNamespace(get_value=lambda *a, **k: ('Day', 'Night'))

    def tearDown(self):
        if self.saved_api is None:
            sys.modules.pop('erpnext_drive_integrations.custom_hr.api', None)
        else:
            sys.modules['erpnext_drive_integrations.custom_hr.api'] = self.saved_api
        super().tearDown()

    def test_the_named_shift_decides(self):
        self.assertEqual(face_service.recordable('site-1', 'sup', ['EMP-MINE', 'EMP-OTHER'], 'Day'), {'EMP-MINE'})
        self.assertEqual(face_service.recordable('site-1', 'sup', ['EMP-MINE', 'EMP-OTHER'], 'Night'), {'EMP-OTHER'})

    def test_without_a_shift_both_shifts_count_and_nobody_else(self):
        self.assertEqual(face_service.recordable('site-1', 'sup', ['EMP-MINE', 'EMP-OTHER', 'EMP-X']),
                         {'EMP-MINE', 'EMP-OTHER'})
        self.assertEqual(face_service.recordable('site-1', 'sup', []), set())


class DuplicateMessage(Base):
    def test_only_hr_and_the_manager_learn_whose_face_it_is(self):
        FRAPPE.db = types.SimpleNamespace(get_value=lambda *a, **k: 'Worker Other')
        for user in ('sup', 'eng', 'pm'):
            message = face_service.duplicate_message(user, 'EMP-OTHER')
            self.assertNotIn('EMP-OTHER', message, user)
            self.assertNotIn('Worker Other', message, user)
        for user in ('hr', 'manager'):
            self.assertIn('Worker Other (EMP-OTHER)', face_service.duplicate_message(user, 'EMP-OTHER'))


class People(Base):
    def setUp(self):
        super().setUp()
        face_service.roster_for = lambda site: ['EMP-MINE', 'EMP-OTHER']
        face_service.site_access = lambda site, role, user: (role in (None, 'Supervisor') and user == 'sup') or (
            role in (None, 'Approver') and user == 'pm-other')
        face_service.supervised_users = lambda site, user: []
        rows = {'Field Face Enrolment': [], 'Field Worker Assignment': [
            types.SimpleNamespace(employee='EMP-MINE', site='site-1', supervisor='sup'),
            types.SimpleNamespace(employee='EMP-OTHER', site='site-2', supervisor='sup-2')],
            'Employee': [types.SimpleNamespace(name=e, employee_name=NAMES[e], designation='Mason')
                         for e in ('EMP-MINE', 'EMP-OTHER')]}
        FRAPPE.get_all = lambda doctype, **kw: rows[doctype]

    def test_a_supervisor_sees_only_whom_they_may_enrol(self):
        self.assertEqual([w['employee'] for w in face_service.people('site-1')['workers']], ['EMP-MINE'])

    def test_hr_sees_the_whole_project(self):
        self.user = 'hr'
        self.assertEqual([w['employee'] for w in face_service.people('site-1')['workers']], ['EMP-MINE', 'EMP-OTHER'])

    def test_someone_without_the_site_is_refused(self):
        self.user = 'stranger'
        with self.assertRaises(Refused):
            face_service.people('site-1')


class Sources(unittest.TestCase):
    def body(self, path, name):
        source = path.read_text(encoding='utf-8')
        node = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef) and n.name == name)
        return ast.get_source_segment(source, node)

    def test_team_captures_stay_with_supervisors_and_engineers(self):
        add = self.body(HR / 'face_queue.py', 'add')
        self.assertIn("site_access(site.name, 'Supervisor', user) or supervised_users(site.name, user)", add)
        self.assertNotIn('require_face_taker', add, 'HR is not in the capture rules: an approver could never record it')

    def test_the_supervisors_own_list_carries_no_candidates(self):
        self.assertIn('row.candidates = []', self.body(HR / 'face_queue.py', 'mine'))

    def test_a_note_never_names_the_recognised_worker(self):
        self.assertNotIn('Recognised as {matched}', (HR / 'face_queue.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
