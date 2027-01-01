"""custom-hr face attendance: what each person may learn (P95; owner and MD, 29 November 2026; the second review).

The search covers the whole project, so the answers must not: name workers the caller does not record, list the
project's people to a supervisor, say whose face a refused enrolment matched, or show the live-face score outside a
trial site. HR's trial path is identification only. These run against the real module with a stand-in for Frappe.
"""
import ast
import json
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
    if not hasattr(utils, 'nowdate'):
        utils.nowdate = lambda: '2026-12-01'
    password = sys.modules.setdefault('frappe.utils.password', types.ModuleType('frappe.utils.password'))
    for name in ('encrypt', 'decrypt'):
        if not hasattr(password, name):
            setattr(password, name, lambda value: value)
    return frappe


FRAPPE = _stand_in_frappe()
from erpnext_drive_integrations.custom_hr import face, face_service  # noqa: E402

NAMES = {'EMP-MINE': 'Worker Mine', 'EMP-OTHER': 'Worker Other', 'EMP-MINE-2': 'Worker Mine Two'}


class Base(unittest.TestCase):
    patched = ('require_user', 'require_face_taker', 'engine', 'rules', 'recognise', 'recordable',
               'config', 'is_hr', 'is_manager', 'roster_for', 'site_access', 'supervised_users',
               'live_step_required', 'worker_site', 'enrolled_templates', 'require_registrar', 'end_consent', 'save_doc',
               'read', 'now_datetime', 'notify_confirmers', 'deleted_before', 'blocked_faces', 'changed', 'clear_count',
               'is_hr_head', 'staff_of', 'may_register_person')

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
        face_service.require_user = lambda: self.user
        face_service.require_face_taker = lambda site, user: None
        face_service.engine = lambda: types.SimpleNamespace(model_id='m')
        self.cleared = []
        face_service.clear_count = self.cleared.append  # P135: a recognition clears the failed attempts
        face_service.rules = lambda: {}
        face_service.config = lambda: self.conf
        face_service.is_hr = lambda user: user == 'hr'
        face_service.is_manager = lambda user: user == 'manager'
        # P159: `hr` is the HR Head; HR's registrars are the HR Exec of the site, the HR Head and the admin.
        face_service.is_hr_head = lambda user: user == 'hr'
        face_service.staff_of = lambda site: []  # P285: no staff members unless a test adds them
        from erpnext_drive_integrations.custom_hr import teams
        self.saved_teams = {n: getattr(teams, n) for n in ('is_hr_exec', 'may_register_at')}
        teams.is_hr_exec = lambda site, user: False
        from erpnext_drive_integrations.custom_hr import access
        # Owner, 27 December 2026: an administrator (`manager` here) learns no names; the owner does, while an administrator.
        seen = mock.patch.object(access, 'sees_people', lambda user=None: user == 'owner')
        seen.start()
        self.addCleanup(seen.stop)
        teams.may_register_at = lambda site, user: user in ('hr', 'manager')
        face_service.recordable = lambda site, user, employees, shift=None: {'EMP-MINE', 'EMP-MINE-2'} & set(employees)
        self.required = False
        face_service.live_step_required = lambda site: self.required

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(face_service, n, v)
        from erpnext_drive_integrations.custom_hr import teams
        for n, v in self.saved_teams.items():
            setattr(teams, n, v)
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
        for user in ('sup', 'eng', 'pm', 'manager'):
            message = face_service.duplicate_message(user, 'EMP-OTHER')
            self.assertNotIn('EMP-OTHER', message, user)
            self.assertNotIn('Worker Other', message, user)
        for user in ('hr', 'owner'):
            self.assertIn('Worker Other (EMP-OTHER)', face_service.duplicate_message(user, 'EMP-OTHER'))


class People(Base):
    def setUp(self):
        super().setUp()
        face_service.roster_for = lambda site: ['EMP-MINE', 'EMP-OTHER']
        face_service.site_access = lambda site, role, user: (role in (None, 'Supervisor') and user == 'sup') or (
            role in (None, 'Approver') and user == 'pm-other')
        face_service.supervised_users = lambda site, user: []
        rows = {'Field Face Enrolment': [], 'Field Face Change': [], 'Field Worker Assignment': [
            types.SimpleNamespace(employee='EMP-MINE', site='site-1', supervisor='sup'),
            types.SimpleNamespace(employee='EMP-OTHER', site='site-2', supervisor='sup-2')],
            'Employee': [types.SimpleNamespace(name=e, employee_name=NAMES[e], designation='Mason')
                         for e in ('EMP-MINE', 'EMP-OTHER')]}
        FRAPPE.get_all = lambda doctype, **kw: rows[doctype]
        FRAPPE.db = types.SimpleNamespace(get_value=lambda *a, **k: None)  # a site with no project: itself
        self.rows = rows
        from datetime import datetime
        face_service.now_datetime = lambda: datetime(2026, 12, 1, 9)

    def test_a_supervisor_sees_only_whom_they_may_enrol(self):
        self.assertEqual([w['employee'] for w in face_service.people('site-1')['workers']], ['EMP-MINE'])

    def test_hr_sees_the_whole_project(self):
        self.user = 'hr'
        self.assertEqual([w['employee'] for w in face_service.people('site-1')['workers']], ['EMP-MINE', 'EMP-OTHER'])

    def test_a_removed_or_replaced_face_is_shown_with_its_date(self):
        # P159 (the developer's 5.4): a face removed when the worker left, or replaced by a confirmed
        # re-registration, is shown with the date and a code only, to whom may see the worker.
        self.rows['Field Face Enrolment'] = [types.SimpleNamespace(
            employee='EMP-MINE', model_id='m', angle_count=1, awaiting_confirmation=0,
            face_replaced_at='2026-11-30 10:00:00', get=lambda k: '2026-11-30 10:00:00' if k == 'face_replaced_at' else None)]
        self.rows['Field Worker Assignment'].append(types.SimpleNamespace(employee='EMP-LEFT', site='site-1', supervisor='sup'))
        self.rows['Field Face Change'] = [types.SimpleNamespace(employee='EMP-LEFT', changed_at='2026-11-29 08:00:00')]
        employees = self.rows['Employee']
        FRAPPE.get_all = lambda doctype, **kw: ([types.SimpleNamespace(name='EMP-LEFT', employee_name='Worker Left')]
                                                if doctype == 'Employee' and kw.get('filters', {}).get('status')
                                                else employees if doctype == 'Employee' else self.rows[doctype])
        answer = face_service.people('site-1')
        mine = answer['workers'][0]
        self.assertEqual((mine['face_event'], mine['face_event_at']), ('replaced', '2026-11-30 10:00:00'))
        self.assertEqual(answer['removed'], [{'employee': 'EMP-LEFT', 'employee_name': 'Worker Left', 'site': 'site-1',
                                              'face_state': 'none', 'face_event': 'removed',
                                              'code': 'employment_ended', 'face_event_at': '2026-11-29 08:00:00'}])

    def with_staff(self):
        # P285: the site's supervisor (EMP-SUP) and its HR Exec (EMP-HRX) are staff members, not deployed workers.
        face_service.staff_of = lambda site: ['EMP-HRX', 'EMP-SUP']
        face_service.worker_site = lambda employee: 'site-1'
        face_service.may_register_person = lambda user, person, site: person == 'sup' and user in ('hr', 'hrx')
        staff = [types.SimpleNamespace(name='EMP-SUP', employee_name='Supervisor', designation='Site Supervisor',
                                       user_id='sup'),
                 types.SimpleNamespace(name='EMP-HRX', employee_name='HR Exec', designation='HR Officer', user_id='hrx')]
        self.rows['Employee'] = self.rows['Employee'] + staff

    def test_a_registrar_sees_the_staff_members_too(self):
        self.with_staff()
        self.user = 'hr'
        workers = {w['employee']: w for w in face_service.people('site-1')['workers']}
        self.assertEqual(sorted(workers), ['EMP-HRX', 'EMP-MINE', 'EMP-OTHER', 'EMP-SUP'])
        self.assertEqual((workers['EMP-SUP']['staff'], workers['EMP-SUP']['may_enrol'], workers['EMP-SUP']['site']),
                         (True, True, 'site-1'))
        self.assertEqual(workers['EMP-SUP']['face_state'], 'none')
        self.assertFalse(workers['EMP-HRX']['may_enrol'])  # an HR person's face: the HR Head or the admin only
        self.assertNotIn('staff', workers['EMP-MINE'])

    def test_the_caller_never_sees_their_own_face(self):
        self.with_staff()
        self.user = 'hrx'
        face_service.is_manager = lambda user: user in ('manager', 'hrx')  # the HR Exec registers at this site
        employees = [w['employee'] for w in face_service.people('site-1')['workers']]
        self.assertIn('EMP-SUP', employees)
        self.assertNotIn('EMP-HRX', employees)

    def test_a_supervisor_sees_no_staff(self):
        self.with_staff()
        self.assertEqual([w['employee'] for w in face_service.people('site-1')['workers']], ['EMP-MINE'])

    def test_a_staff_member_who_is_also_a_worker_is_listed_once(self):
        self.with_staff()
        face_service.staff_of = lambda site: ['EMP-MINE', 'EMP-SUP']
        self.user = 'hr'
        employees = [w['employee'] for w in face_service.people('site-1')['workers']]
        self.assertEqual(employees.count('EMP-MINE'), 1)
        self.assertNotIn('staff', next(w for w in face_service.people('site-1')['workers'] if w['employee'] == 'EMP-MINE'))

    def test_a_site_with_staff_and_no_workers_lists_the_staff(self):
        self.with_staff()
        face_service.roster_for = lambda site: []
        self.rows['Employee'] = [r for r in self.rows['Employee'] if r.name in ('EMP-HRX', 'EMP-SUP')]
        self.user = 'hr'
        self.assertEqual(sorted(w['employee'] for w in face_service.people('site-1')['workers']), ['EMP-HRX', 'EMP-SUP'])

    def test_someone_without_the_site_is_refused(self):
        self.user = 'stranger'
        with self.assertRaises(Refused):
            face_service.people('site-1')


class StaffRules(Base):
    """P285: a staff member's face site is where they serve; the people list's `may_enrol` follows the registrar rule."""

    def setUp(self):
        super().setUp()
        from erpnext_drive_integrations.custom_hr import access, teams
        self.saved_more = {'setup_site': teams.setup_site, 'pm': access.project_manager_anywhere,
                           'get_roles': getattr(FRAPPE, 'get_roles', None)}
        teams.setup_site = lambda employee: None
        access.project_manager_anywhere = lambda user: user == 'pm'
        FRAPPE.get_roles = lambda user: ['HR User'] if user == 'hrx' else ['Employee']
        memberships = {'sup': [types.SimpleNamespace(employee='EMP-SUP', site='site-a'),
                               types.SimpleNamespace(employee='EMP-SUP', site='site-b')]}
        users = {'EMP-SUP': 'sup', 'EMP-W': 'w'}
        FRAPPE.db = types.SimpleNamespace(
            get_value=lambda doctype, filters, field=None, **kw: (None if doctype == 'Field Worker Assignment'
                                                                  else users.get(filters)),
            sql=lambda query, values, as_dict=False: memberships.get(values.get('user'), []))

    def tearDown(self):
        from erpnext_drive_integrations.custom_hr import access, teams
        teams.setup_site = self.saved_more['setup_site']
        access.project_manager_anywhere = self.saved_more['pm']
        if self.saved_more['get_roles'] is None:
            if hasattr(FRAPPE, 'get_roles'):
                del FRAPPE.get_roles
        else:
            FRAPPE.get_roles = self.saved_more['get_roles']
        super().tearDown()

    def test_a_staff_members_face_site_is_their_first_site(self):
        self.assertEqual(self.saved['worker_site']('EMP-SUP'), 'site-a')

    def test_someone_neither_worker_nor_staff_has_no_site(self):
        self.assertIsNone(self.saved['worker_site']('EMP-W'))

    def test_may_register_person_follows_the_registrar_rule(self):
        may = self.saved['may_register_person']
        self.assertTrue(may('hr', 'sup', 'site-a'))       # the HR Head
        self.assertFalse(may('sup', 'sup', 'site-a'))     # nobody registers their own face
        self.assertFalse(may('pm', 'sup', 'site-a'))      # a project manager registers no face
        self.assertFalse(may('stranger', 'sup', 'site-a'))
        from erpnext_drive_integrations.custom_hr import teams
        teams.may_register_at = lambda site, user: user == 'hrx2' and site == 'site-a'
        self.assertTrue(may('hrx2', 'sup', 'site-a'))     # the site's HR Exec
        self.assertFalse(may('hrx2', 'sup', 'site-b'))    # not another site's
        self.assertFalse(may('hrx2', 'hrx', 'site-a'))    # an HR person: the HR Head or the admin only
        self.assertTrue(may('hr', 'hrx', 'site-a'))


PASSED = {'challenge': ['blink', 'turn_left'], 'passed': True}
CONSENT = {'accepted': True, 'agreement_version': '2026-12-5', 'language': 'English', 'identity_checked': True}
TWIN_REASON = 'Identical twin; both identity documents checked.'


class LiveStep(Base):
    """P125: the live-person step the app runs before sending a face; required per site, off by default."""

    def test_identification_without_the_step_works_where_the_site_does_not_require_it(self):
        self.assertEqual(self.identify_with({'decision': 'none', 'employee': None, 'candidates': []})['decision'], 'none')

    def test_a_site_that_requires_it_refuses_a_face_without_a_passed_step(self):
        self.required = True
        face_service.recognise = lambda *a: self.fail('the face must not be read before the step is checked')
        for step in (None, {'challenge': ['blink'], 'passed': False}):
            with self.assertRaises(Exception) as refused:
                face_service.identify('site-1', 'photo', live_step=step)
            self.assertIn('live-person step', str(refused.exception))

    def test_a_passed_step_is_accepted_where_required(self):
        self.required = True
        FRAPPE.get_all = self.names
        face_service.recognise = lambda *a: {'decision': 'none', 'employee': None, 'candidates': [], 'deployed': 1,
                                             'not_enrolled': 0, 'needs_re_enrolment': 0}
        self.assertEqual(face_service.identify('site-1', 'photo', live_step=json.dumps(PASSED))['decision'], 'none')

    def test_the_queue_checks_the_step_before_the_photograph_and_records_it(self):
        source = (HR / 'face_queue.py').read_text(encoding='utf-8')
        add = source.split('def add(')[1].split('\ndef ')[0]
        self.assertLess(add.index("live_step_passed(site.name, payload.get('live_step'))"), add.index('decode_photo'))
        self.assertIn('live_step_passed=passed', add)


class LookAlike(Base):
    """P125: HR or the manager may enrol a genuine look-alike (a twin) with a reason; everyone else is refused
    without a name."""

    def setUp(self):
        super().setUp()
        self.saved_doc = {n: getattr(FRAPPE, n, None) for n in ('get_doc', 'new_doc', 'db')}
        face_service.now_datetime = lambda: 'NOW'

        def get_value(doctype, name, fields=None, as_dict=False):
            if fields == 'date_of_birth':
                return '1990-01-02'
            if doctype == 'Employee' and as_dict:
                return types.SimpleNamespace(name='EMP-NEW', employee_name='New', status='Active')
            return 'Twin Other'
        FRAPPE.db = types.SimpleNamespace(get_value=get_value, exists=lambda *a: False)
        self.records = []

        class Doc(dict):
            name = 'CONSENT-1'
        FRAPPE.get_doc = lambda values: (self.records.append(values), Doc(values))[1]
        self.enrolment = Doc()
        FRAPPE.new_doc = lambda doctype: self.enrolment
        face_service.require_registrar = lambda employee, user: None
        face_service.worker_site = lambda employee: 'site-1'
        face_service.end_consent = lambda *a: None
        face_service.save_doc = lambda doc: doc
        face_service.read = lambda model, photo: ([1.0, 0.0], 0.99)
        face_service.rules = lambda: face.settings({'minimum_angles': 1})
        face_service.enrolled_templates = lambda model_id, exclude=None: {'EMP-TWIN': [[1.0, 0.0]]}
        self.told = []
        face_service.notify_confirmers = lambda employee, user, kind=None: self.told.append((employee, user))
        # P135: no earlier deletion, no blocked face, and the version log of the phones' download.
        face_service.deleted_before = lambda employee: None
        face_service.blocked_faces = lambda model_id: {}
        self.changes = []
        face_service.changed = lambda employee, action='Changed': self.changes.append((employee, action))

    def tearDown(self):
        for n, v in self.saved_doc.items():
            if v is not None:
                setattr(FRAPPE, n, v)
            elif hasattr(FRAPPE, n):
                delattr(FRAPPE, n)
        super().tearDown()

    def enrol(self, user, reason=None, step=None):
        self.user = user
        return face_service.enrol('EMP-NEW', ['p'], CONSENT, live_step=step, override_reason=reason)

    def test_without_a_reason_the_twin_is_refused_as_before(self):
        with self.assertRaises(Exception) as refused:
            self.enrol('hr')
        self.assertIn('already enrolled as Twin Other (EMP-TWIN)', str(refused.exception))
        self.assertEqual(self.records, [])

    def test_hr_and_the_owner_enrol_a_twin_with_a_reason_and_it_is_recorded(self):
        for user in ('hr', 'owner'):
            self.records.clear()
            answer = self.enrol(user, TWIN_REASON, PASSED)
            self.assertTrue(answer['look_alike_override'])
            self.assertEqual(answer['live_step_passed'], 1)
            consent = self.records[0]
            self.assertEqual((consent['look_alike_of'], consent['look_alike_override_by'],
                              consent['look_alike_override_at'], consent['look_alike_reason']),
                             ('EMP-TWIN', user, 'NOW', TWIN_REASON))
            self.assertEqual(consent['live_step_passed'], 1)

    def test_a_twin_waits_for_confirmation_and_nothing_of_it_is_matched(self):
        # Owner, 30 November 2026: a second registration is confirmed before it is used.
        answer = self.enrol('hr', TWIN_REASON, PASSED)
        self.assertTrue(answer['awaiting_confirmation'])
        self.assertEqual((self.enrolment['awaiting_confirmation'], self.enrolment['templates'],
                          self.enrolment['angle_count'], self.enrolment['pending_angle_count']), (1, '', 0, 1))
        self.assertTrue(self.enrolment['pending_templates'])
        self.assertEqual(self.told, [('EMP-NEW', 'hr')], 'the project managers are told')

    def test_a_first_enrolment_waits_for_the_project_manager_and_nothing_of_it_is_matched(self):
        # Owner, 1 December 2026: until now a first registration was used at once; now it waits like a second one.
        face_service.enrolled_templates = lambda model_id, exclude=None: {}
        answer = self.enrol('sup')
        self.assertTrue(answer['awaiting_confirmation'])
        self.assertEqual(answer['kind'], 'first')
        self.assertEqual((self.enrolment['awaiting_confirmation'], self.enrolment['pending_kind'],
                          self.enrolment['templates'], self.enrolment['angle_count']), (1, 'first', '', 0))
        self.assertTrue(self.enrolment['pending_templates'])
        self.assertEqual(self.told, [('EMP-NEW', 'sup')], 'the project managers are told')
        self.assertEqual(self.changes, [], 'nothing new for the phones to download until it is confirmed')

    def test_anyone_else_gets_the_nameless_refusal_even_with_a_reason(self):
        with self.assertRaises(Exception) as refused:
            self.enrol('sup', TWIN_REASON)
        self.assertIn('another employee', str(refused.exception))
        self.assertNotIn('EMP-TWIN', str(refused.exception))
        self.assertEqual(self.records, [])

    def test_the_reason_must_be_10_to_300_characters(self):
        for reason in ('twin', 'x' * 301):
            with self.assertRaises(Exception) as refused:
                self.enrol('hr', reason)
            self.assertIn('10 to 300', str(refused.exception))

    def test_no_override_is_recorded_without_a_look_alike(self):
        face_service.enrolled_templates = lambda model_id, exclude=None: {}
        answer = self.enrol('hr', TWIN_REASON)
        self.assertFalse(answer['look_alike_override'])
        self.assertNotIn('look_alike_reason', self.records[0])
        self.assertEqual(self.records[0]['live_step_passed'], 0)

    def test_a_site_that_requires_the_step_refuses_enrolment_without_it(self):
        self.required = True
        with self.assertRaises(Exception) as refused:
            self.enrol('hr', TWIN_REASON)
        self.assertIn('live-person step', str(refused.exception))
        self.assertEqual(self.records, [])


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
