"""custom-hr: work from home with the leave application (P174, part of P172; owner, 2 December 2026).

- It is asked on Frappe HR's Leave Application, for days within the leave, and decided with it by the person's leave
  approver on record (never the person, never anyone else approving around them); the state is the server's.
- Supervisors never have it: not on the leave application, not through Frappe HR's Attendance Request "Work From
  Home", not at check-in.
- On an approved day the own check-in is taken away from the site: a real location recorded and never fenced, the
  selfie checked against the registered face, the entry marked.
- A supervisor's work on a day of approved leave is flagged and the project manager told, once a day.

The services run for real with Frappe and the records faked (the harness of test_custom_hr_face_rules.py).
"""
import re
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from test_custom_hr_face_rules import Base, Doc, NOW, Row  # noqa: E402


class WFH(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import face_service, wfh_rules, work_from_home
        cls.m.rules, cls.m.wfh, cls.m.face_service = wfh_rules, work_from_home, face_service

    def leave(self, **more):
        values = dict(doctype='Leave Application', name='HR-LAP-1', employee='EMP-1', from_date='2026-12-07',
                      to_date='2026-12-11', status='Open', docstatus=0, leave_approver='pm@x',
                      custom_work_from_home=1)
        values.update(more)
        return Doc(values)

    def people(self, supervisor=False, approvers=('pm@x',), same=()):
        w = self.m.wfh
        self.patch(w, 'employee_is_supervisor', lambda employee: supervisor)
        self.patch(w, 'approvers_on_record', lambda employee: list(approvers))
        self.patch(w, 'same_human', lambda user, employee: user in same)


class Rules(WFH):
    def test_the_days_lie_within_the_leave_and_default_to_all_of_it(self):
        r = self.m.rules
        self.assertEqual(r.wfh_dates('2026-12-07', '2026-12-11', None, ''), (date(2026, 12, 7), date(2026, 12, 11)))
        self.assertEqual(r.wfh_dates('2026-12-07', '2026-12-11', '2026-12-08', '2026-12-09'),
                         (date(2026, 12, 8), date(2026, 12, 9)))
        for first, last in (('2026-12-06', None), (None, '2026-12-12'), ('2026-12-10', '2026-12-08'), ('x', None)):
            self.assertEqual(self.code(lambda: r.wfh_dates('2026-12-07', '2026-12-11', first, last)),
                             'wfh_dates_invalid', (first, last))

    def test_only_the_approver_on_record_and_never_the_person(self):
        r = self.m.rules
        self.assertEqual(self.code(lambda: r.approver_on_record('me@x', ['me@x'], True)), 'wfh_own_request')
        self.assertEqual(self.code(lambda: r.approver_on_record('friend@x', ['pm@x'], False)),
                         'wfh_approver_not_on_record')
        self.assertIsNone(r.approver_on_record('pm@x', ['pm@x'], False))
        self.assertEqual(r.decide('Approved', False, 'pm@x', ['pm@x'], False), r.APPROVED)
        self.assertEqual(r.decide('Approved', True, 'hr@x', ['pm@x'], False), r.REFUSED, 'leave only')
        self.assertEqual(r.decide('Rejected', False, 'pm@x', ['pm@x'], False), r.REFUSED)
        self.assertEqual(self.code(lambda: r.decide('Approved', False, 'hr@x', ['pm@x'], False)), 'wfh_approver_only',
                         'nobody approves it around the approver')
        self.assertEqual(self.code(lambda: r.decide('Approved', False, 'pm@x', ['pm@x'], True)), 'wfh_own_request')

    def test_a_supervisor_is_flagged_only_on_a_full_day_of_leave(self):
        r = self.m.rules
        self.assertTrue(r.leave_day_flag(True, True, False, False))
        self.assertFalse(r.leave_day_flag(True, True, True, False), 'a half day: they work the other half')
        self.assertFalse(r.leave_day_flag(False, True, False, False), 'not a supervisor')
        self.assertFalse(r.leave_day_flag(True, False, False, False), 'not on leave')

    def test_the_location_is_needed_and_never_fenced(self):
        r = self.m.rules
        self.assertEqual(self.code(lambda: r.check_in_location(True, None, None, None, 200, 17, 78, 500)),
                         'location_needed')
        lat, lon, acc, outside = r.check_in_location(False, 18.0, 79.0, 20, 200, 17, 78, 500)
        self.assertTrue(outside, 'far from the site: recorded, not refused')
        self.assertEqual(self.code(lambda: r.check_in_location(False, 18.0, 79.0, 900, 200, 17, 78, 500)),
                         'location_inaccurate')


class LeaveApplication(WFH):
    def test_a_supervisor_cannot_ask_for_it(self):
        self.people(supervisor=True)
        self.assertEqual(self.code(lambda: self.m.wfh.validate_leave(self.leave())), 'wfh_not_for_supervisors')

    def test_the_state_on_a_draft_is_the_servers(self):
        self.people()
        doc = self.leave(custom_wfh_status='Approved', custom_wfh_decided_by='me@x')
        self.m.wfh.validate_leave(doc)
        self.assertEqual((doc.custom_wfh_status, doc.custom_wfh_decided_by), ('Requested', None))
        self.assertEqual((doc.custom_wfh_from_date, doc.custom_wfh_to_date), (date(2026, 12, 7), date(2026, 12, 11)))

    def test_the_approver_must_be_on_record_and_not_the_person(self):
        self.people(approvers=('pm@x',))
        self.assertEqual(self.code(lambda: self.m.wfh.validate_leave(self.leave(leave_approver='friend@x'))),
                         'wfh_approver_not_on_record', 'the applicant chooses a friend')
        self.people(approvers=('pm@x',), same=('me2@x',))
        self.assertEqual(self.code(lambda: self.m.wfh.validate_leave(self.leave(leave_approver='me2@x'))),
                         'wfh_own_request', 'their own second account')

    def test_without_the_tick_nothing_is_kept(self):
        doc = self.leave(custom_work_from_home=0, custom_wfh_status='Approved', custom_wfh_from_date='2026-12-07')
        self.m.wfh.validate_leave(doc)
        self.assertEqual((doc.custom_wfh_status, doc.custom_wfh_from_date), ('', None))

    def test_decided_at_the_submit_by_the_approver(self):
        self.people()
        f = self.frappe
        doc = self.leave(status='Approved', docstatus=1)
        f.session.user = 'pm@x'
        self.m.wfh.before_submit_leave(doc)
        self.assertEqual((doc.custom_wfh_status, doc.custom_wfh_decided_by), ('Approved', 'pm@x'))
        f.session.user = 'hr@x'
        self.assertEqual(self.code(lambda: self.m.wfh.before_submit_leave(self.leave(status='Approved', docstatus=1))),
                         'wfh_approver_only', 'HR approving the leave does not approve work from home')
        doc = self.leave(status='Approved', docstatus=1, custom_wfh_leave_only=1)
        self.m.wfh.before_submit_leave(doc)
        self.assertEqual(doc.custom_wfh_status, 'Refused', 'the leave only')
        self.people(same=('emp@x',), approvers=('pm@x', 'emp@x'))
        f.session.user = 'emp@x'
        self.assertEqual(self.code(lambda: self.m.wfh.before_submit_leave(self.leave(status='Approved', docstatus=1))),
                         'wfh_own_request')
        self.people(supervisor=True)
        f.session.user = 'pm@x'
        self.assertEqual(self.code(lambda: self.m.wfh.before_submit_leave(self.leave(status='Approved', docstatus=1))),
                         'wfh_not_for_supervisors', 'a person who became a supervisor meanwhile')

    def test_an_attendance_request_work_from_home_is_never_for_a_supervisor(self):
        self.people(supervisor=True)
        request = Doc(doctype='Attendance Request', employee='EMP-1', reason='Work From Home')
        self.assertEqual(self.code(lambda: self.m.wfh.validate_attendance_request(request)), 'wfh_not_for_supervisors')
        self.assertIsNone(self.m.wfh.validate_attendance_request(Doc(employee='EMP-1', reason='On Duty')))
        self.people(supervisor=False)
        self.assertIsNone(self.m.wfh.validate_attendance_request(request))

    def test_the_approvers_on_record_are_frappe_hrs_and_never_the_person(self):
        w, f = self.m.wfh, self.frappe
        # emp2@x is the person's second account through HR's record (its login written as their personal mail);
        # copy@x only copied their mobile into its own User, and is not them (#391, after the recheck of 8def14db).
        employees = {'EMP-1': Row(user_id='emp@x', leave_approver=None, department='Ops', cell_number='9876543210',
                                  company_email='emp@x', personal_email='Emp2@x')}
        users = {'emp2@x': Row(email='emp2@x'), 'pm@x': Row(email='pm@x'),
                 'copy@x': Row(email='copy@x', mobile_no='+91 98765 43210')}

        def get_value(doctype, filters, field=None, as_dict=False, **k):
            if doctype == 'Employee' and isinstance(filters, str):
                row = employees.get(filters)
                return row if as_dict or isinstance(field, list) else (row or {}).get(field)
            if doctype == 'User':
                return users.get(filters)
            if doctype == 'Department':
                return departments.get(filters)
            return None
        f.db.get_value = get_value
        import json
        versions = []
        # HRMS's get_approvers (v16.60.1): the department and those above it (lft/rgt), disabled ones left out.
        departments = {'Ops': Row(lft=2, rgt=3, disabled=0), 'All': Row(lft=1, rgt=6, disabled=0),
                       'Old': Row(lft=1, rgt=8, disabled=1), 'Sales': Row(lft=4, rgt=5, disabled=0)}
        rows = [('Ops', 'leave_approvers', 'pm@x'), ('Ops', 'leave_approvers', 'emp2@x'),
                ('Ops', 'leave_approvers', 'emp@x')]
        disabled_users = set()

        def get_all(doctype, filters=None, pluck=None, **k):
            if doctype == 'Department':
                return [n for n, d in departments.items() if d['lft'] <= filters['lft'][1]
                        and d['rgt'] >= filters['rgt'][1] and d['disabled'] == filters.get('disabled', d['disabled'])]
            if doctype == 'Department Approver':
                found = [Row(parent=d, approver=a) for d, t, a in rows
                         if d in filters['parent'][1] and t == filters['parentfield']]
                return [r['approver'] for r in found] if pluck else found
            if doctype == 'User':
                return [u for u in filters['name'][1] if u not in disabled_users]
            if doctype == 'Version':
                field = filters['data'][1].strip('%"')
                return [v for v in versions if f'"{field}"' in v['data']]  # the query asks for the field itself
            return []
        f.get_all = get_all
        writers = set()
        f.has_permission = lambda doctype, ptype, user=None: user in writers
        self.assertTrue(w.same_human('emp2@x', 'EMP-1'))
        self.assertFalse(w.same_human('copy@x', 'EMP-1'), 'a copied mobile on their own User joins nobody')
        self.assertEqual(w.approvers_on_record('EMP-1'), ['pm@x'],
                         'the department\'s approvers, without the person and their second account')
        versions.append(Row(owner='emp@x', data=json.dumps({'changed': [['department', 'Old', 'Ops']]})))
        self.assertEqual(w.approvers_on_record('EMP-1'), [], 'the person moved themselves into that department')
        versions.clear()
        writers.add('emp@x')
        self.assertEqual(w.approvers_on_record('EMP-1'), ['pm@x'],
                         'one who may write Departments (HR) keeps their department\'s approvers (c15f519b review, 6)')
        writers.clear()
        employees['EMP-1']['leave_approver'] = 'boss@x'
        self.assertEqual(w.approvers_on_record('EMP-1'), ['boss@x'], 'the employee\'s own approver first')
        versions.append(Row(owner='emp@x', data=json.dumps({'changed': [['leave_approver', None, 'boss@x']]})))
        versions[0:0] = [Row(owner='hr2@x', data=json.dumps({'changed': [['employee_name', 'A', 'B']]}))] * 60
        self.assertEqual(w.approvers_on_record('EMP-1'), ['pm@x'],
                         'an approver the person set themselves is skipped, after any number of other edits: '
                         'the department\'s count instead')
        versions.insert(0, Row(owner='hr2@x', data=json.dumps({'changed': [['leave_approver', 'boss@x', 'boss@x']]})))
        self.assertEqual(w.approvers_on_record('EMP-1'), ['boss@x'], 'set again by someone else')
        disabled_users.add('boss@x')
        self.assertEqual(w.approvers_on_record('EMP-1'), ['pm@x'], 'a disabled user is no approver (HRMS)')
        disabled_users.clear()

        # #391: Frappe HR's shift request approver, the same way (field, then the department rows of that name).
        versions.clear()
        employees['EMP-1']['leave_approver'] = None
        self.assertEqual(w.approvers_on_record('EMP-1', 'shift_request_approver', 'shift_request_approver'), [],
                         'no shift request approver on record: the leave approvers do not count')
        rows.append(('All', 'shift_request_approver', 'lead@x'))  # a department above Ops
        rows.append(('Old', 'shift_request_approver', 'gone@x'))  # a disabled department above
        rows.append(('Sales', 'shift_request_approver', 'other@x'))  # not above Ops
        self.assertEqual(w.approvers_on_record('EMP-1', 'shift_request_approver', 'shift_request_approver'),
                         ['lead@x'], 'the department rows of that name, from the departments above too')
        employees['EMP-1']['shift_request_approver'] = 'shiftboss@x'
        self.assertEqual(w.approvers_on_record('EMP-1', 'shift_request_approver', 'shift_request_approver'),
                         ['shiftboss@x'], 'the Employee\'s own shift request approver first')
        self.assertEqual(w.approvers_on_record('EMP-1'), ['pm@x'], 'the leave approvers are unchanged by it')
        versions.append(Row(owner='emp@x', data=json.dumps({'changed': [['shift_request_approver', None,
                                                                         'shiftboss@x']]})))
        self.assertEqual(w.approvers_on_record('EMP-1', 'shift_request_approver', 'shift_request_approver'),
                         ['lead@x'], 'a shift request approver the person set themselves is skipped: the department\'s')
        self.assertEqual(w.field_set_by('EMP-1', 'shift_request_approver'), 'emp@x')
        self.assertEqual(w.approvers_on_record('EMP-1'), ['pm@x'], 'that change says nothing of the leave approver')
        # Opus recheck of ec0b6161, 6: a field set when the Employee was made has no change in the log; its maker set it.
        versions.clear()
        employees['EMP-1']['owner'] = 'hr2@x'
        self.assertIsNone(w.field_set_by('EMP-1', 'shift_request_approver'), 'the log alone names nobody')
        self.assertEqual(w.field_set_by('EMP-1', 'shift_request_approver', creator=True), 'hr2@x')
        employees['EMP-1']['shift_request_approver'] = None
        self.assertIsNone(w.field_set_by('EMP-1', 'shift_request_approver', creator=True), 'an empty field: nobody')

    def test_who_shaped_who_approves_is_traced_never_guessed_from_department_write(self):
        """#391, Opus recheck of 11e3552b: only the hands in the version logs count (Department's history is on)."""
        import json
        w, f = self.m.wfh, self.frappe
        employees = {'EMP-1': Row(user_id='emp@x', leave_approver=None, department='Ops', owner='admin@x')}
        departments = {'Ops': Row(lft=2, rgt=3, disabled=0), 'All': Row(lft=1, rgt=6, disabled=0)}
        rows = []  # (department, approver, owner)
        versions = []  # (doctype, name, owner, data)
        disabled = set()

        def get_value(doctype, filters, field=None, as_dict=False, **k):
            row = {'Employee': employees, 'Department': departments}.get(doctype, {}).get(filters)
            return row if as_dict or isinstance(field, list) else (row or {}).get(field)

        def get_all(doctype, filters=None, pluck=None, fields=None, **k):
            if doctype == 'Department':
                return [n for n, d in departments.items() if d['lft'] <= filters['lft'][1] and d['rgt'] >= filters['rgt'][1]
                        and ('disabled' not in filters or d.get('disabled', 0) == filters['disabled'])]
            if doctype == 'Department Approver':
                found = [Row(parent=r[0], approver=r[1], owner=r[2]) for r in rows if r[0] in filters['parent'][1]
                         and filters['parentfield'] == (r[3] if len(r) > 3 else 'leave_approvers')]
                return [r['approver'] for r in found] if pluck else found
            if doctype == 'User':
                return [u for u in filters['name'][1] if u not in disabled]
            if doctype == 'Version':
                want = filters['data'][1].strip('%"')
                return [Row(owner=o, data=d) for t, n, o, d in versions[::-1] if t == filters['ref_doctype']
                        and n == filters['docname'] and f'"{want}"' in d]
            return []
        f.db.get_value, f.get_all = get_value, get_all
        # every HR person may write Departments (ERPNext v16); the person does not (P174's own rule)
        f.has_permission = lambda doctype, ptype, user=None, **k: user != 'emp@x'
        self.patch(w, 'same_human', lambda user, employee: user == 'emp@x')

        def added(department, owner, approver, key='added'):
            versions.append(('Department', department, owner, json.dumps(
                {key: [['leave_approvers', {'approver': approver, 'parentfield': 'leave_approvers'}]]})))

        self.assertEqual((w.approvers_on_record('EMP-1'), w.who_shaped('EMP-1')), ([], set()),
                         'nobody on record and nobody shaped it: HR decides, Department write or not')
        rows.append(('All', 'boss@x', 'admin@x'))
        added('All', 'admin@x', 'boss@x')
        self.assertEqual((w.approvers_on_record('EMP-1'), w.who_shaped('EMP-1')), (['boss@x'], {'admin@x'}),
                         'an HR Manager listed in the rows (a department above) by someone else decides')
        rows.append(('Ops', 'hr2@x', 'admin@x'))
        added('Ops', 'hr2@x', 'hr2@x')
        self.assertIn('hr2@x', w.who_shaped('EMP-1'), 'one who added themselves to the rows')
        added('Ops', 'hr3@x', 'gone@x', 'removed')
        self.assertIn('hr3@x', w.who_shaped('EMP-1'), 'one who removed a row')
        rows.append(('Ops', 'pm@x', 'old@x'))  # made before the history was on
        self.assertIn('old@x', w.who_shaped('EMP-1'), 'a row without history: its creator')
        employees['EMP-1']['leave_approver'] = 'lead@x'
        versions.append(('Employee', 'EMP-1', 'hr4@x', json.dumps({'changed': [['leave_approver', None, 'lead@x']]})))
        self.assertEqual((w.approvers_on_record('EMP-1'), w.who_shaped('EMP-1')), (['lead@x'], {'hr4@x'}),
                         'the Employee\'s own approver: the rows say nothing')
        disabled.add('lead@x')
        versions.append(('User', 'lead@x', 'hr5@x', json.dumps({'changed': [['enabled', 1, 0]]})))
        self.assertEqual(w.approvers_on_record('EMP-1'), ['boss@x', 'hr2@x', 'pm@x'], 'a disabled one: the rows count')
        self.assertTrue({'hr4@x', 'hr5@x', 'hr2@x', 'old@x'} <= w.who_shaped('EMP-1'),
                        'who disabled the approver, and the rows that now supply them')

        # Opus recheck of 128c6612: disabling the person's department, or moving it, shaped who approves too.
        employees['EMP-1']['leave_approver'] = None
        departments['Ops']['disabled'] = 1
        versions.append(('Department', 'Ops', 'hr6@x', json.dumps({'changed': [['disabled', 0, 1]]})))
        self.assertNotIn('Ops', w._department_and_above('Ops'), 'its rows no longer count (HRMS)')
        self.assertIn('hr6@x', w.who_shaped('EMP-1'), 'who disabled the department (its rows stop counting)')
        departments['Ops']['disabled'] = 0
        versions.append(('Department', 'All', 'hr7@x', json.dumps({'changed': [['parent_department', 'X', 'Top']]})))
        self.assertIn('hr7@x', w.who_shaped('EMP-1'), 'who moved a department above under another one')
        employees['EMP-1']['leave_approver'] = 'boss@x'  # the Employee's own approver: the departments say nothing
        self.assertFalse({'hr6@x', 'hr7@x'} & w.who_shaped('EMP-1'))

        # Opus recheck of af305ccb: disabling the only row approver (nobody on record: HR decides) shaped it.
        employees['EMP-1']['leave_approver'] = None
        rows[:] = [('Ops', 'solo@x', 'admin@x')]
        versions[:] = [('Department', 'Ops', 'admin@x', json.dumps(
            {'added': [['leave_approvers', {'approver': 'solo@x', 'parentfield': 'leave_approvers'}]]}))]
        versions.append(('User', 'solo@x', 'hr8@x', json.dumps({'changed': [['enabled', 1, 0]]})))
        self.assertEqual((w.approvers_on_record('EMP-1'), w.who_shaped('EMP-1')), (['solo@x'], {'admin@x'}),
                         'an enabled row approver: nothing more')
        disabled.add('solo@x')  # hr8@x disabled them (or left their Employee record: ERPNext saves the User as them)
        self.assertEqual(w.approvers_on_record('EMP-1'), [])
        self.assertIn('hr8@x', w.who_shaped('EMP-1'), 'who disabled the only row approver')

        # The shift request approver's rows, the same way (owner's agent's review of c15f519b: that path was untested).
        disabled.clear()
        rows.append(('Ops', 'shiftlead@x', 'admin@x', 'shift_request_approver'))
        versions.append(('Department', 'Ops', 'hr9@x', json.dumps(
            {'added': [['shift_request_approver', {'approver': 'shiftlead@x'}]]})))
        both = ('shift_request_approver', 'shift_request_approver')
        self.assertEqual(w.approvers_on_record('EMP-1', *both), ['shiftlead@x'], 'only that table\'s rows')
        self.assertIn('hr9@x', w.who_shaped('EMP-1', *both))
        self.assertNotIn('hr9@x', w.who_shaped('EMP-1'), 'the leave rows say nothing of it')

        # Owner's agent's review of c15f519b, 4: a department set when the Employee was made counts its maker while
        # that department's rows supply the approvers.
        versions[:] = [v for v in versions if v[0] != 'Employee']
        employees['EMP-1'].update(leave_approver=None, owner='hra@x')
        rows[:] = [('Ops', 'hra@x', 'admin@x')]
        versions[:] = [('Department', 'Ops', 'admin@x', json.dumps({'added': [['leave_approvers', {'approver': 'hra@x'}]]}))]
        self.assertEqual(w.approvers_on_record('EMP-1'), ['hra@x'])
        self.assertIn('hra@x', w.who_shaped('EMP-1'), 'HR A made the Employee in the department they approve for')
        rows.clear()
        versions.clear()
        self.assertNotIn('hra@x', w.who_shaped('EMP-1'), 'no rows: HR decides whatever the department')

        # 6: an HR person's own request keeps their department's approvers while they had no hand in them.
        rows[:] = [('Ops', 'pm@x', 'admin@x'), ('Ops', 'friend@x', 'admin@x')]
        clean = [('Department', 'Ops', 'admin@x', json.dumps({'added': [['leave_approvers', {'approver': 'pm@x'}]]}))]
        versions[:] = clean
        self.assertEqual(w.approvers_on_record('EMP-1'), ['friend@x', 'pm@x'])
        # Opus review of 28da603c, 1: any hand of the person on the department path drops the rows (HR decides):
        # a row they added, changed or removed, a department they disabled or moved, a row approver they disabled.
        for key in ('added', 'row_changed', 'removed'):
            versions[:] = clean + [('Department', 'Ops', 'emp@x', json.dumps(
                {key: [['leave_approvers', {'approver': 'friend@x'}]]}))]
            self.assertEqual(w.approvers_on_record('EMP-1'), [], key)
        for department, key in (('Ops', 'disabled'), ('All', 'disabled'), ('Ops', 'parent_department')):
            versions[:] = clean + [('Department', department, 'emp@x', json.dumps({'changed': [[key, 0, 1]]}))]
            self.assertEqual(w.approvers_on_record('EMP-1'), [], (department, key))
        rows.append(('Ops', 'gone@x', 'admin@x'))
        disabled.add('gone@x')
        versions[:] = clean + [('User', 'gone@x', 'emp@x', json.dumps({'changed': [['enabled', 1, 0]]}))]
        self.assertEqual(w.approvers_on_record('EMP-1'), [], 'they disabled a row approver')
        versions[:] = clean + [('User', 'gone@x', 'hr2@x', json.dumps({'changed': [['enabled', 1, 0]]}))]
        self.assertEqual(w.approvers_on_record('EMP-1'), ['friend@x', 'pm@x'], 'someone else did')
        rows.pop()
        disabled.discard('gone@x')
        employees['EMP-1']['leave_approver'] = 'lead@x'  # their field's user, disabled by the person
        disabled.add('lead@x')
        versions[:] = clean + [('User', 'lead@x', 'emp@x', json.dumps({'changed': [['enabled', 1, 0]]}))]
        self.assertEqual(w.approvers_on_record('EMP-1'), [], 'they disabled their own approver')
        employees['EMP-1']['leave_approver'] = None
        disabled.discard('lead@x')

        # 5: Employee, User and Department keep their history, or who approves cannot be told.
        tracked = {'Employee': 1, 'User': 1, 'Department': 1}
        f.get_meta = lambda doctype: Row(track_changes=tracked[doctype])
        self.assertTrue(w.history_on())
        tracked['User'] = 0
        self.assertFalse(w.history_on())

    def test_an_engineer_who_leads_a_team_is_a_supervisor(self):
        w = self.m.wfh
        from erpnext_drive_integrations.custom_hr import teams
        self.patch(teams, 'led_sites', lambda user: {'SITE-1'} if user == 'eng@x' else set())
        self.assertTrue(w.is_supervisor('eng@x'))
        self.assertFalse(w.is_supervisor('emp@x'))


class CheckIn(WFH):
    """An own check-in on an approved work-from-home day, run for real."""

    def check_in(self, leave='HR-LAP-1', supervisor=False, no_location=0, photo='data:image/jpeg;base64,AA',
                 latitude=18.0, outside_zones=None):
        s, f, w = self.m.service, self.frappe, self.m.wfh
        self.patch(s, 'require_user', lambda: 'emp@x')
        f.db.get_value = lambda doctype, filters, field=None, **k: 'EMP-1' if doctype == 'Employee' else None
        f.db.exists = lambda doctype, filters=None, **k: False
        self.patch(s, 'self_sites', lambda user: ['SITE-1'])
        f.get_doc = lambda *a, **k: (Doc(a[0]) if a and isinstance(a[0], dict) else
                                     Row(name='SITE-1', company='C', project='P', latitude=17, longitude=78,
                                         radius_m=500, maximum_accuracy_m=200, self_photo_optional=1,
                                         poor_gps_site=0, outside_zones=outside_zones))
        self.patch(s, 'lock_employee', lambda e: Row(name=e, company='C', employee_name='Emp'))
        self.patch(s, 'moment', lambda data, with_gps=False, made=None, window_s=None: (NOW, NOW) if with_gps else NOW)
        self.patch(s, 'shift_details', lambda site, shift, at=None: {'name': 'Day Shift', 'attendance_date': '2026-12-08'})
        self.patch(s, 'shift_now', lambda site, at=None: 'Day Shift')
        self.patch(s, 'mark_offline', lambda doc, data: None)
        self.saved, self.face_checked, self.told = [], [], []
        self.patch(s, 'save', lambda doc: doc.__setitem__('name', 'FAE-1') or self.saved.append(dict(doc)) or doc)
        self.patch(s, 'has_membership', lambda site, user, role, user_role: False)
        self.patch(s, 'approve_without_review', lambda doc, own=False: False)
        self.patch(s, 'notify_approvers', lambda doc, user, title='': self.told.append(title))
        self.patch(s, 'decode_photo', lambda data: b'')
        self.patch(self.m.face_service, 'check_own_face',
                   lambda employee, jpeg: self.face_checked.append(employee) or 0.8)
        self.patch(w, 'approved_day', lambda employee, day: leave if day == '2026-12-08' else None)
        self.patch(w, 'is_supervisor', lambda user: supervisor)
        import frappe.utils
        file_manager = type(sys)('frappe.utils.file_manager')
        file_manager.save_file = lambda *a, **k: Row(file_url='/private/files/x.jpg')
        sys.modules['frappe.utils.file_manager'] = file_manager
        return s.self_capture(dict(site='SITE-1', request_id='r' * 20, photo=photo, latitude=latitude, longitude=79,
                                   accuracy_m=20, no_location=no_location, gps_captured_at=str(NOW)))

    def test_out_2_from_home_the_capture_time_keeps_its_cue_window(self):
        s = self.m.service
        seen, patch = [], self.patch
        windows = [17]  # the cue is used up by check_in_proof, so a second read would find nothing (S7 review)
        self.patch(s, '_cue_window', lambda data: windows.pop(0) if windows else None)

        def recorded(module, name, value):
            patch(module, name, (lambda data, with_gps=False, made=None, window_s=None:
                                 seen.append((with_gps, window_s)) or ((NOW, NOW) if with_gps else NOW))
                  if name == 'moment' else value)
        self.patch = recorded
        try:
            self.code(lambda: self.check_in())
        finally:
            self.patch = patch
        self.assertIn((True, 17), seen, 'wfh_check_in passes the window')

    def test_from_home_it_needs_the_key_phone_its_signature_and_the_cue(self):
        # The join review (finding 4): run with a person's request, so P172's rules apply: from home only the fence is
        # skipped. A tablet, a laptop or an Apple sign-in is refused, and so is a phone without the key's signature.
        from erpnext_drive_integrations.custom_hr import presence
        self.patch(presence, 'applies', lambda: True)
        for device in ('tablet', 'qr', 'apple', None):
            self.patch(presence, 'request_device', lambda device=device: device)
            self.assertEqual(self.code(lambda: self.check_in()), 'phone_only', device)
        self.patch(presence, 'request_device', lambda: 'phone')
        self.assertEqual(self.code(lambda: self.check_in()), 'signature_needed', 'not signed by the key')
        self.assertEqual((self.saved, self.face_checked), ([], []), 'nothing kept, no face read')

    def test_away_from_the_site_it_is_taken_marked_and_face_checked(self):
        out = self.check_in()
        self.assertTrue(out['work_from_home'])
        self.assertTrue(out['outside_fence'], 'recorded outside the fence, not refused')
        self.assertFalse(out['hr_confirmation_required'])
        entry = self.saved[0]
        self.assertEqual((entry['work_from_home'], entry['leave_application'], entry['face_score']), (1, 'HR-LAP-1', 0.8))
        self.assertEqual((entry['latitude'], entry['location_missing']), (18.0, 0))
        self.assertEqual(self.face_checked, ['EMP-1'])
        self.assertEqual(self.told, ['Work-from-home check-in ready for review'])

    def test_without_a_location_or_a_selfie_it_is_refused_and_nothing_kept(self):
        self.assertEqual(self.code(lambda: self.check_in(no_location=1)), 'location_needed')
        self.assertEqual(self.code(lambda: self.check_in(photo=None)), 'photo_needed')
        self.assertEqual(self.saved, [])

    def test_a_supervisor_is_refused_even_with_an_approved_day(self):
        self.assertEqual(self.code(lambda: self.check_in(supervisor=True)), 'wfh_not_for_supervisors')
        self.assertEqual(self.saved, [])

    def test_the_approval_links_frappe_hrs_leave_day_and_makes_no_second_attendance(self):
        s, f = self.m.service, self.frappe
        self.patch(self.m.wfh, 'approved_day', lambda employee, day: 'HR-LAP-1')
        f.db.get_value = lambda doctype, filters, field=None, **k: 'HR-ATT-LEAVE' if doctype == 'Attendance' else None
        made = []
        f.get_doc = lambda *a, **k: made.append(a) or Row()
        entry = Doc(name='FAE-1', employee='EMP-1', attendance_date='2026-12-08', shift='Day Shift', work_from_home=1)
        s.hr_attendance(entry)
        self.assertEqual((entry.attendance, entry.state, made), ('HR-ATT-LEAVE', 'Approved', []),
                         'Frappe HR refuses a second attendance on a date: the leave day is linked')
        asked = []
        f.db.get_value = lambda doctype, filters, field=None, **k: asked.append(filters) or None
        f.db.exists = lambda doctype, filters=None, **k: 'HR-ATT-ABSENT' if doctype == 'Attendance' else None
        other = Doc(name='FAE-2', employee='EMP-1', attendance_date='2026-12-08', shift='Day Shift', work_from_home=1,
                    leave_application='HR-LAP-1')
        self.assertEqual(self.code(lambda: s.hr_attendance(other)), 'attendance_exists',
                         'only the leave\'s own On Leave record is linked; anything else is refused')
        self.assertEqual((asked[0]['status'], asked[0]['leave_application']), ('On Leave', 'HR-LAP-1'))

    def test_after_an_amended_leave_the_amendment_counts(self):
        s, f = self.m.service, self.frappe
        self.patch(self.m.wfh, 'approved_day', lambda employee, day: 'HR-LAP-1-1')
        asked = []
        f.db.get_value = lambda doctype, filters, field=None, **k: asked.append(filters) or 'HR-ATT-LEAVE-1'
        entry = Doc(name='FAE-1', employee='EMP-1', attendance_date='2026-12-08', shift='Day Shift', work_from_home=1,
                    leave_application='HR-LAP-1')
        s.hr_attendance(entry)
        self.assertEqual((asked[0]['leave_application'], entry.leave_application, entry.attendance),
                         ('HR-LAP-1-1', 'HR-LAP-1-1', 'HR-ATT-LEAVE-1'))

    def test_no_approval_once_the_days_work_from_home_is_no_longer_approved(self):
        s, f = self.m.service, self.frappe
        self.patch(self.m.wfh, 'approved_day', lambda employee, day: None)
        made = []
        f.get_doc = lambda *a, **k: made.append(a) or Row()
        entry = Doc(name='FAE-1', employee='EMP-1', attendance_date='2026-12-08', shift='Day Shift', work_from_home=1,
                    leave_application='HR-LAP-1')
        self.assertEqual(self.code(lambda: s.hr_attendance(entry)), 'wfh_not_approved',
                         'the leave was cancelled while the unfenced entry waited')
        self.assertEqual((made, entry.get('attendance')), ([], None))

    def test_without_an_approved_day_the_fence_holds(self):
        self.assertEqual(self.code(lambda: self.check_in(leave=None)), 'outside_fence')

    def test_without_an_approved_day_a_review_site_keeps_it_for_review(self):
        # P215: a site the admin switched to `review`: kept, marked, sent to the approvers. (A site saved before P215,
        # as above, keeps refusing.)
        out = self.check_in(leave=None, outside_zones='review')
        self.assertTrue(out['outside_zones'] and out['outside_fence'])
        self.assertEqual((self.saved[-1]['outside_zones'], self.saved[-1].get('work_from_home')), (1, None))
        self.assertEqual(self.told, ['Self check-in outside the site’s zones: please review'])

    def check_out(self, wfh=1, no_location=0):
        s, f = self.m.service, self.frappe
        entry = Doc(name='FAE-1', entry_type='Self', captured_by='emp@x', attendance_status='Present',
                    state='Submitted', site='SITE-1', employee='EMP-1', check_in_time=NOW, auto_checkout_at=None,
                    revision=1, work_from_home=wfh)
        self.patch(s, 'require_user', lambda: 'emp@x')
        self.patch(s, 'lock_entry_for_submission', lambda name: entry)
        f.get_doc = lambda *a, **k: Row(name='SITE-1', latitude=17, longitude=78, radius_m=500, maximum_accuracy_m=200,
                                        poor_gps_site=0)
        self.patch(s, 'moment', lambda data, with_gps=False, made=None, window_s=None: (NOW, NOW) if with_gps else NOW)
        self.patch(s, 'has_membership', lambda *a: False)
        self.saved = []
        self.patch(s, 'save', lambda doc: self.saved.append(dict(doc)) or doc)
        self.patch(self.m.domain, 'checkout_time', lambda start, at, auto: at)
        return s.self_checkout(dict(name='FAE-1', latitude=18.0, longitude=79.0, accuracy_m=20,
                                    no_location=no_location))

    def test_a_work_from_home_check_out_is_not_fenced(self):
        out = self.check_out()
        self.assertEqual(out['checkout_method'], 'Self check-out, work from home')
        self.assertTrue(out['outside_fence'])
        self.assertFalse(out['hr_confirmation_required'])
        self.assertEqual(self.code(lambda: self.check_out(no_location=1)), 'location_needed')
        self.assertEqual(self.code(lambda: self.check_out(wfh=0)), 'outside_fence', 'any other day keeps the fence')


class Correction(WFH):
    """A returned work-from-home check-in put right: the same rule as the check-in (review, 2 December 2026)."""

    def correct(self, leave='HR-LAP-1', photo='data:image/jpeg;base64,AA', no_location=0, supervisor=False):
        s, f, w = self.m.service, self.frappe, self.m.wfh
        entry = Doc(name='FAE-1', entry_type='Self', captured_by='emp@x', state='Returned', site='SITE-1',
                    employee='EMP-1', attendance_date='2026-12-08', revision=1, work_from_home=1,
                    leave_application='HR-LAP-1', photo='/private/files/old.jpg', review_remarks='wrong place')
        entry.add_comment = lambda *a, **k: None
        self.entry = entry
        self.patch(s, 'require_user', lambda: 'emp@x')
        self.patch(s, 'lock_entry_for_submission', lambda name: entry)
        self.patch(s, 'check_revision', lambda doc, revision: None)
        f.get_doc = lambda *a, **k: Row(name='SITE-1', latitude=17, longitude=78, radius_m=500, maximum_accuracy_m=200,
                                        poor_gps_site=0)
        self.patch(s, 'moment', lambda data, with_gps=False, made=None, window_s=None: (NOW, NOW) if with_gps else NOW)
        self.patch(s, 'decode_photo', lambda data: b'')
        self.saved, self.told, self.faces = [], [], []
        self.patch(s, 'save', lambda doc: self.saved.append(dict(doc)) or doc)
        self.patch(s, 'notify_approvers', lambda doc, user, title='': self.told.append(title))
        self.patch(self.m.face_service, 'check_own_face', lambda e, jpeg: self.faces.append(e) or 0.7)
        self.patch(w, 'approved_day', lambda employee, day: leave)
        self.patch(w, 'is_supervisor', lambda user: supervisor)
        f.utils = type(sys)('frappe.utils')
        f.utils.escape_html = lambda text: text
        file_manager = type(sys)('frappe.utils.file_manager')
        file_manager.save_file = lambda *a, **k: Row(file_url='/private/files/new.jpg')
        sys.modules['frappe.utils.file_manager'] = file_manager
        return s.self_correct(dict(name='FAE-1', remarks='at home, the right place', photo=photo, latitude=18.0,
                                   longitude=79.0, accuracy_m=20, no_location=no_location))

    def test_it_follows_the_work_from_home_rule_not_the_fence(self):
        out = self.correct()
        self.assertEqual((out['state'], out['work_from_home']), ('Submitted', True))
        self.assertEqual((self.entry.latitude, self.entry.outside_fence, self.entry.face_score), (18.0, 1, 0.7))
        self.assertEqual(self.faces, ['EMP-1'], 'the new selfie is checked against the registered face')
        self.assertEqual(self.told, ['Corrected work-from-home check-in ready for review'])

    def test_it_needs_a_location_and_a_selfie(self):
        self.assertEqual(self.code(lambda: self.correct(no_location=1)), 'location_needed')
        self.assertEqual(self.code(lambda: self.correct(photo=None)), 'photo_needed')
        self.assertEqual(self.saved, [])

    def test_a_supervisor_is_refused(self):
        self.assertEqual(self.code(lambda: self.correct(supervisor=True)), 'wfh_not_for_supervisors')

    def test_without_the_approved_day_the_fence_holds_again(self):
        self.assertEqual(self.code(lambda: self.correct(leave=None)), 'outside_fence')
        self.assertEqual((self.entry.work_from_home, self.entry.leave_application, self.entry.outside_fence),
                         (0, None, 0), 'the away marks go with the day')


class OwnFaceLive(WFH):
    def test_a_missing_live_reading_is_refused_never_passed(self):
        fs = self.m.face_service
        self.patch(fs, 'registered', lambda employee: True)
        self.patch(fs, 'engine', lambda: Row(model_id='m'))
        self.patch(fs, 'rules', lambda: {'match': 0.45, 'live_floor': 0.30, 'live_ok': 0.80})
        self.patch(fs, 'own_face_score', lambda model, jpeg, employee: (0.9, None, [1.0]))
        self.assertEqual(self.code(lambda: fs.check_own_face('EMP-1', b'')), 'not_live')
        self.patch(fs, 'own_face_score', lambda model, jpeg, employee: (0.9, 0.95, [1.0]))
        self.assertEqual(fs.check_own_face('EMP-1', b''), 0.9)


class LeaveApprovedLater(WFH):
    def notes(self):
        f, notes = self.frappe, []
        f.get_doc = lambda data, *a, **k: notes.append(data) or Row(insert=lambda **kw: None)
        return notes

    def test_a_leave_approved_after_the_entries_flags_them_and_tells_once_a_day(self):
        w, f, fs = self.m.wfh, self.frappe, self.m.face_service
        notes = self.notes()
        self.patch(w, 'is_supervisor', lambda user: user == 'sup@x')
        self.patch(w, 'employee_user', lambda employee: 'sup@x')
        self.patch(w, 'approved_day', lambda employee, day: None)
        rows = [Row(name='FAE-1', attendance_date=date(2026, 12, 8), site='SITE-1', leave_day_flagged=0),
                Row(name='FAE-2', attendance_date=date(2026, 12, 8), site='SITE-1', leave_day_flagged=0),
                Row(name='FAE-3', attendance_date=date(2026, 12, 9), site='SITE-1', leave_day_flagged=1),
                Row(name='FAE-4', attendance_date=date(2026, 12, 10), site='SITE-1', leave_day_flagged=0),
                Row(name='FAE-5', attendance_date=date(2026, 12, 9), site='SITE-1', leave_day_flagged=0)]
        asked = []
        f.get_all = lambda doctype, filters=None, **k: asked.append(filters) or rows
        set_values = []
        f.db.set_value = lambda doctype, name, values, *a, **k: set_values.append((name, values))
        told = []
        self.patch(fs, 'site_approvers', lambda site: ['pm@x'])
        self.patch(fs, 'tell', lambda people, title, doctype=None, name=None, skip=None: told.append(name))
        leave = self.leave(status='Approved', docstatus=1, employee='EMP-S', half_day=1, half_day_date=date(2026, 12, 10))
        w.on_submit_leave(leave)
        self.assertEqual(asked[0], {'captured_by': 'sup@x',
                                    'attendance_date': ['between', ['2026-12-07', '2026-12-11']]},
                         'the supervisor\'s own entries of the leave\'s days')
        self.assertEqual([n for n, _ in set_values], ['FAE-1', 'FAE-2', 'FAE-5'],
                         'not the half day, not one already flagged')
        self.assertEqual(set_values[0][1], {'leave_day_flagged': 1, 'leave_application': 'HR-LAP-1'})
        self.assertEqual(told, ['FAE-1'], 'once for the 8th; the 9th was told when its first entry was flagged')
        self.assertEqual([(n['reference_name'], n['comment_type']) for n in notes],
                         [('FAE-1', 'Info'), ('FAE-2', 'Info'), ('FAE-5', 'Info')], 'a note for each change')
        set_values.clear()
        w.on_submit_leave(self.leave(status='Rejected', docstatus=1, employee='EMP-S'))
        self.assertEqual(set_values, [], 'a rejected leave flags nothing')
        self.patch(w, 'approved_day', lambda employee, day: 'HR-LAP-2')
        w.on_submit_leave(leave)
        self.assertEqual(set_values, [], 'a day of approved work from home is not flagged')
        self.patch(w, 'approved_day', lambda employee, day: None)
        self.patch(w, 'is_supervisor', lambda user: False)
        w.on_submit_leave(leave)
        self.assertEqual(set_values, [], 'not a supervisor')

    def test_a_cancelled_leave_takes_its_flags_back(self):
        w, f = self.m.wfh, self.frappe
        f.get_all = lambda doctype, filters=None, pluck=None, **k: (
            ['FAE-1'] if filters == {'leave_application': 'HR-LAP-1', 'leave_day_flagged': 1} else [])
        set_values = []
        f.db.set_value = lambda doctype, name, values, *a, **k: set_values.append((name, values))
        notes = self.notes()
        w.on_cancel_leave(self.leave(custom_work_from_home=0, docstatus=2))
        self.assertEqual(set_values, [('FAE-1', {'leave_day_flagged': 0, 'leave_application': None})])
        self.assertEqual([n['reference_name'] for n in notes], ['FAE-1'])

    def test_a_cancelled_work_from_home_leave_is_cancelled_and_its_flags_taken_back_together(self):
        w, f = self.m.wfh, self.frappe
        f.get_all = lambda doctype, filters=None, pluck=None, **k: (
            ['FAE-9'] if filters == {'leave_application': 'HR-LAP-1', 'leave_day_flagged': 1} else [])
        set_values = []
        f.db.set_value = lambda doctype, name, values, *a, **k: set_values.append((name, values))
        self.notes()
        states = []
        leave = self.leave(docstatus=2, custom_wfh_status='Approved')
        leave.db_set = lambda field, value, **k: states.append((field, value))
        w.on_cancel_leave(leave)
        self.assertEqual(states, [('custom_wfh_status', 'Cancelled')])
        self.assertEqual([n for n, _ in set_values], ['FAE-9'])


class LeaveDay(WFH):
    def test_a_supervisors_entries_on_a_leave_day_are_flagged_and_the_project_manager_told_once(self):
        w, f, fs = self.m.wfh, self.frappe, self.m.face_service
        self.patch(w, 'is_supervisor', lambda user: user == 'sup@x')
        f.db.get_value = lambda doctype, filters, field=None, **k: 'EMP-S' if doctype == 'Employee' else None
        self.patch(w, 'on_leave', lambda employee, day: ('HR-LAP-9', False) if employee == 'EMP-S' else (None, False))
        self.patch(w, 'approved_day', lambda employee, day: None)
        told = []
        self.patch(fs, 'site_approvers', lambda site: ['pm@x', 'sup@x'])
        self.patch(fs, 'tell', lambda people, title, doctype=None, name=None, skip=None: told.append((people, name)))
        entry = Doc(name='FAE-1', captured_by='sup@x', attendance_date='2026-12-08', site='SITE-1')
        w.flag_entry(entry)
        self.assertEqual((entry.leave_day_flagged, entry.leave_application), (1, 'HR-LAP-9'))
        w.tell_project_managers(entry)
        self.assertEqual(told, [(['pm@x'], 'FAE-1')], 'the project manager, not the supervisor')
        f.get_all = lambda *a, **k: ['FAE-0']  # an earlier flagged entry that day
        w.tell_project_managers(Doc(name='FAE-2', captured_by='sup@x', attendance_date='2026-12-08', site='SITE-1',
                                    leave_day_flagged=1))
        self.assertEqual(len(told), 1, 'once a day')
        other = Doc(name='FAE-3', captured_by='emp@x', attendance_date='2026-12-08', site='SITE-1')
        w.flag_entry(other)
        self.assertIsNone(other.get('leave_day_flagged'), 'not a supervisor')
        self.patch(w, 'on_leave', lambda employee, day: ('HR-LAP-9', True))
        half = Doc(name='FAE-4', captured_by='sup@x', attendance_date='2026-12-08', site='SITE-1')
        w.flag_entry(half)
        self.assertIsNone(half.get('leave_day_flagged'), 'a half day of leave')

    def test_the_hooks_are_registered(self):
        hooks = (ROOT / 'erpnext_drive_integrations/custom_hr/hooks.py').read_text(encoding='utf-8')
        for doctype, event, name in (('Leave Application', 'validate', 'validate_leave'),
                                     ('Leave Application', 'before_submit', 'before_submit_leave'),
                                     ('Leave Application', 'on_submit', 'on_submit_leave'),
                                     ('Leave Application', 'on_cancel', 'on_cancel_leave'),
                                     ('Attendance Request', 'validate', 'validate_attendance_request'),
                                     ('Field Attendance Entry', 'before_insert', 'flag_entry'),
                                     ('Field Attendance Entry', 'after_insert', 'tell_project_managers')):
            # One hook or a list of them (Q6 adds its own to the Attendance Request's validate).
            found = re.search(rf'"{re.escape(doctype)}": \{{[^\n]*?"{event}": (\[[^\]]*\]|"[^"]*")', hooks)
            self.assertIn(f'"erpnext_drive_integrations.custom_hr.work_from_home.{name}"', found.group(1) if found else '', name)
        setup = (ROOT / 'erpnext_drive_integrations/custom_hr/setup.py').read_text(encoding='utf-8')
        self.assertIn('work_from_home.install()', setup)
        fields = {f['fieldname']: f for f in self.m.wfh.FIELDS}
        for name in ('custom_wfh_status', 'custom_wfh_decided_by', 'custom_wfh_decided_at'):
            self.assertEqual((fields[name].get('read_only'), fields[name].get('no_copy')), (1, 1), name)


if __name__ == '__main__':
    unittest.main()
