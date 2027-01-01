"""Nobody under 18 (P421; owner, 31 December 2026). The rule on plain dates, and every place that asks it: the employee record, the
face, the team, the member list of a site, the daily list. The services run for real on the fakes of test_custom_hr_face_rules.py;
the phone sign-up is in test_phone_signup.py, the real Frappe in tools/new_site/ages.py."""
import ast
import sys
import types
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from test_custom_hr_face_rules import NOW, Base, Row  # noqa: E402

HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
TODAY = NOW.date()
EIGHTEEN, ALMOST = str(TODAY.replace(year=TODAY.year - 18)), str(TODAY.replace(year=TODAY.year - 18, day=TODAY.day + 1))


class Rule(Base):
    def test_the_day_of_the_18th_birthday_counts(self):
        ok = self.m.age.old_enough
        self.assertEqual([ok('2009-03-10', day) for day in ('2027-03-09', '2027-03-10', '2027-03-11')], [False, True, True])

    def test_born_on_29_february_is_18_on_1_march(self):
        ok = self.m.age.old_enough
        self.assertEqual([ok('2008-02-29', day) for day in ('2026-02-28', '2026-03-01')], [False, True])

    def test_what_a_record_may_hold(self):
        ok = self.m.age.old_enough
        self.assertEqual([ok(born, '2027-01-01') for born in (None, '', 'soon', date(1990, 1, 2), datetime(1990, 1, 2, 3), '1990-01-02 00:00:00')],
                         [None, None, None, True, True, True])

    def test_the_day_is_the_servers_in_its_time_zone(self):
        """Frappe's nowdate is the day in the site's time zone; nothing the caller sends is read."""
        source = (HR / 'age_rules.py').read_text(encoding='utf-8')
        self.assertIn('from frappe.utils import nowdate\n    return nowdate()', source)
        self.assertNotIn('form_dict', source)

    def test_no_setting_lowers_it(self):
        self.assertEqual(self.m.age.ADULT, 18)
        self.assertNotIn('ADULT', (HR / 'app_settings.py').read_text(encoding='utf-8'))


class Places(Base):
    def setUp(self):
        real = self.m.age.problem
        super().setUp()
        self.m.age.problem = real   # here the dates count
        self.born, self.before = ALMOST, None

        def get_value(doctype, filters=None, fields=None, **kw):
            if doctype != 'Employee':
                return None
            if fields == 'date_of_birth':
                return self.born
            if fields == ['date_of_birth', 'status']:
                return self.before
            if fields == 'name':
                return None if filters['user_id'] == 'outside@x' else 'EMP-' + filters['user_id']
            return Row(name='EMP-1', employee_name='One', status='Active')
        self.frappe.db.get_value = get_value

    # ---------- the record ----------

    def save(self, new=False, **values):
        doc = Row({'name': 'EMP-1', 'is_new': lambda: new, 'status': 'Active', 'date_of_birth': ALMOST, **values})
        return self.code(lambda: self.m.age.check_record(doc))

    def test_a_new_record(self):
        self.assertEqual(self.save(new=True), 'under_18')
        self.assertEqual(self.save(new=True, status='Inactive'), 'under_18', 'an office worker whose account is not linked yet')
        self.assertEqual(self.save(new=True, date_of_birth=None), 'birth_date_missing')
        self.assertIsNone(self.save(new=True, date_of_birth=EIGHTEEN))
        self.assertEqual(self.save(new=True, date_of_joining='2030-01-01'), 'under_18', 'a later joining date does not help')

    def test_a_changed_date_of_birth(self):
        self.before = Row(date_of_birth=date(1990, 1, 2), status='Active')
        self.assertEqual(self.save(), 'under_18')
        self.assertEqual(self.save(date_of_birth=None), 'birth_date_missing')
        self.assertIsNone(self.save(date_of_birth='1991-01-02'))

    def test_back_to_active(self):
        for status in ('Left', 'Inactive', 'Suspended'):
            self.before = Row(date_of_birth=date.fromisoformat(ALMOST), status=status)
            self.assertEqual(self.save(), 'under_18', status)
            self.assertIsNone(self.save(status=status), 'the record as it was')
        self.before = Row(date_of_birth=None, status='Left')
        self.assertEqual(self.save(date_of_birth=None), 'birth_date_missing')

    def test_people_on_record_can_still_be_saved_and_set_to_left(self):
        for born in (date.fromisoformat(ALMOST), None):
            self.before = Row(date_of_birth=born, status='Active')
            for status in ('Active', 'Inactive', 'Left'):
                self.assertIsNone(self.save(date_of_birth=born and str(born), status=status), (born, status))

    def test_every_save_of_a_record_asks(self):
        guards = (HR / 'guards.py').read_text(encoding='utf-8')
        body = guards.split('def validate_employee(')[1].split('\ndef ')[0]
        self.assertLess(body.index('age_rules.check_record(doc)'), body.index('return'), 'before anything returns')
        self.assertIn('"Employee": {"validate": ["erpnext_drive_integrations.custom_hr.guards.validate_employee"', (HR / 'hooks.py').read_text(encoding='utf-8'))

    # ---------- the face ----------

    def test_no_face_is_added_nor_added_again(self):
        fs = self.m.fs
        self.patch(fs, 'require_user', lambda: 'hr@x')
        self.patch(fs, 'require_registrar', lambda employee, user: None)
        for born, code in ((ALMOST, 'under_18'), (None, 'birth_date_missing')):
            self.born = born
            self.assertEqual(self.code(lambda: fs.enrol('EMP-1', ['p'], {})), code)
        self.born = EIGHTEEN
        self.assertNotIn(self.code(lambda: fs.enrol('EMP-1', ['p'], {})), (None, *self.m.age.CODES), 'on to the next rule')

    def test_who_may_not_add_a_face_learns_nothing_about_the_age(self):
        fs = self.m.fs
        self.patch(fs, 'require_user', lambda: 'sup@x')
        self.patch(fs, 'require_registrar', lambda employee, user: fs.refuse('no', 'not_allowed', PermissionError))
        self.assertEqual(self.code(lambda: fs.enrol('EMP-1', ['p'], {})), 'not_allowed')

    def test_a_waiting_face_is_not_confirmed_but_can_be_rejected(self):
        fs, f = self.m.fs, self.frappe
        from erpnext_drive_integrations.custom_hr import presence
        doc = Row(name='EMP-1', awaiting_confirmation=1, pending_kind='first', pending_enrolled_by='hr@x', pending_templates='t', templates='')
        f.db.exists, f.get_doc = (lambda *a, **k: True), (lambda *a, **k: doc)
        for name, value in (('require_user', lambda: 'pm@x'), ('may_confirm', lambda *a, **k: True), ('worker_site', lambda e: 'S1'), ('check_in_needed', lambda e: False),
                            ('delete_templates', lambda e: True), ('end_consent', lambda *a, **k: None), ('resolve_alert', lambda e: None)):
            self.patch(fs, name, value)
        self.patch(presence, 'decides', lambda *a, **k: None)
        self.patch(presence, 'guard', lambda *a, **k: None)
        self.patch(self.m.service, 'notify', lambda *a, **k: None)
        self.assertEqual(self.code(lambda: fs.confirm_registration('EMP-1', 'Confirm', 'seen in person')), 'under_18')
        self.assertEqual((doc['awaiting_confirmation'], doc['templates']), (1, ''), 'nothing is in use')
        self.assertTrue(fs.confirm_registration('EMP-1', 'Reject', 'not old enough yet')['record_removed'])

    def test_asking_for_a_new_face(self):
        sync = self.m.sync
        for name, value in (('require_user', lambda: 'sup@x'), ('refuse_project_manager', lambda user: None), ('may_request', lambda *a: (None, False))):
            self.patch(sync, name, value)
        self.patch(self.m.fs, 'worker_site', lambda e: 'S1')
        self.patch(self.m.fs, 'worker_supervisor', lambda e: 'sup@x')
        self.assertEqual(self.code(lambda: sync._request('EMP-1', 'the face no longer matches')), 'under_18')

    # ---------- the team and the site ----------

    def test_the_first_team_is_refused_at_the_decision_whoever_asked(self):
        s = self.m.service
        self.patch(s, 'lock_employee', lambda employee: Row(name='EMP-1', company='C'))
        self.patch(s, 'lock_doc', lambda *a: self.fail('nothing is assigned'))
        self.assertEqual(self.code(lambda: s.enroll_employee('EMP-1', 'S1', 'sup@x', initial=True)), 'under_18')

    def test_only_an_app_that_knows_the_codes_is_refused_when_it_asks(self):
        from erpnext_drive_integrations.custom_hr import handshake
        for version, first, expected in ((None, None, True), ('1.2.0', None, False), ('1.2.0', 'x', False), ('1.2.0', '1.2.0', True), ('1.1.9', '1.2.0', False),
                                         ('1.10.0-test.4', '1.2.0', True), ('odd', '1.2.0', False)):
            self.patch(handshake, 'app_version', lambda version=version: version)
            self.frappe.conf.clear()
            self.frappe.conf.update({'mobile_age_codes_from_version': first} if first else {})
            self.assertEqual(self.m.age.app_knows(), expected, (version, first))

    def test_a_team_request(self):
        from erpnext_drive_integrations.custom_hr import teams
        self.patch(teams, 'pending_for', lambda e: None)
        self.patch(teams, 'may_request', lambda *a: True)
        self.patch(teams, 'eligible_supervisor', lambda *a: False)
        self.patch(self.m.service, 'lock_employee', lambda e: Row(name=e, company='C', employee_name='Name of ' + e))
        self.patch(self.m.service, 'lock_doc', lambda *a: Row(name='S1', company='C', enabled=1))
        self.frappe.db.exists = lambda doctype, *a, **k: doctype == 'Field Site'
        self.frappe.db.sql = lambda *a, **k: []

        def ask():
            return self.code(lambda: teams.request(['EMP-1', 'EMP-2'], 'S1', 'sup@x', actor='hr@x'))
        self.frappe.has_permission = lambda doctype, ptype, doc, user: doc == 'EMP-2'
        self.patch(self.m.age, 'app_knows', lambda: True)
        self.assertEqual(ask(), 'under_18')
        with self.assertRaisesRegex(Exception, "^Name of EMP-2, 1 more person: Under 18: can't be approved.$"):
            teams.request(['EMP-1', 'EMP-2'], 'S1', 'sup@x', actor='hr@x')   # only who may be seen is named
        self.frappe.has_permission = lambda *a, **k: False
        with self.assertRaisesRegex(Exception, "^2 people: Under 18: can't be approved.$"):
            teams.request(['EMP-1', 'EMP-2'], 'S1', 'sup@x', actor='hr@x')
        self.patch(self.m.age, 'app_knows', lambda: False)
        self.assertEqual(ask(), 'supervisor_needed', 'taken; the decision refuses it')

    def test_joining_a_site(self):
        def row(user, enabled=1):
            return Row(user=user, enabled=enabled)

        def join(before, after):
            return self.code(lambda: self.m.age.check_members(before, after))
        self.assertEqual(join([], [row('new@x')]), 'under_18')
        self.assertEqual(join([row('new@x', 0)], [row('new@x')]), 'under_18', 'switched on again')
        self.assertIsNone(join([row('old@x')], [row('old@x'), row('old@x')]), 'who is on the list stays')
        self.assertIsNone(join([], [row('new@x', 0), row('outside@x')]), 'not enabled; no employee record')
        self.assertIn('age_rules.check_members(before.members if before else [],self.members)', (HR / 'guards.py').read_text(encoding='utf-8'))

    # ---------- the list, and what stays free ----------

    def test_the_list_names_the_reason_and_no_date(self):
        from erpnext_drive_integrations.custom_hr import access, age_list, teams
        rows = [Row(name='E1', employee_name='One', date_of_birth=date.fromisoformat(ALMOST)), Row(name='E2', employee_name='Two', date_of_birth=None),
                Row(name='E3', employee_name='Three', date_of_birth=date.fromisoformat(EIGHTEEN))]
        asked = []
        self.frappe.get_all = lambda doctype, **kw: asked.append(kw['filters']) or rows
        expected = {'day': str(TODAY), 'count': 2, 'people': [{'employee': 'E1', 'employee_name': 'One', 'reason': 'under_18'},
                                                  {'employee': 'E2', 'employee_name': 'Two', 'reason': 'birth_date_missing'}]}
        self.frappe.roles = {'head@x': {'HR Manager'}, 'admin@x': {'System Manager'}, 'hr@x': {'HR User'}}
        self.patch(access, 'require_user', lambda: self.frappe.session.user)
        heads = ['head@x']
        self.patch(teams, 'hr_heads', lambda: heads)
        self.frappe.session.user = 'head@x'
        self.assertEqual(age_list.people(), expected)
        self.assertEqual(age_list.people(), expected)
        self.assertEqual(asked, [{'status': ['!=', 'Left']}], 'made once a day')
        for user in ('admin@x', 'hr@x'):
            self.frappe.session.user = user
            with self.assertRaises(PermissionError):
                age_list.people()
        heads.clear()
        with self.assertRaises(PermissionError):
            age_list.people()
        self.frappe.session.user = 'admin@x'
        self.assertEqual(age_list.people(), {'day': str(TODAY), 'count': 2}, 'without an HR Head: the number, no name')

    def test_neither_code_reaches_a_check_in_a_check_out_or_a_mark(self):
        """Only these places ask; none of them is on the way of a mark. An app that does not know a code would send it again and again."""
        asking, written = {}, set()
        for path in HR.parent.rglob('*.py'):
            if 'test' in path.name:
                continue
            text = path.read_text(encoding='utf-8')
            if "'under_18'" in text or "'birth_date_missing'" in text:
                written.add(path.name)
            if 'age_rules' not in text or path.name in ('age_rules.py', 'age_list.py'):
                continue
            for node in ast.walk(ast.parse(text)):
                if isinstance(node, ast.FunctionDef):
                    calls = {n.func.attr for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                             and isinstance(n.func.value, ast.Name) and n.func.value.id == 'age_rules'}
                    if calls:
                        asking[f'{path.stem}.{node.name}'] = calls
        self.assertEqual(asking, {
            'guards.validate': {'check_members'}, 'guards.validate_employee': {'check_record'}, 'service.enroll_employee': {'check'},
            'teams.request': {'app_knows', 'check_selection'}, 'face_service.enrol': {'check'}, 'face_service.confirm_registration': {'check'},
            'face_sync._request': {'check'}, 'signup.of_age': {'check'}})
        self.assertEqual(written, {'age_rules.py', 'trace.py'})

    def test_the_trace_of_the_phone_keeps_no_such_code(self):
        with mock.patch.dict(sys.modules):
            sys.modules.pop('erpnext_drive_integrations.portal.trace', None)
            from erpnext_drive_integrations.portal import trace
            for code, status, expected in (('under_18', 417, 'http_417'), ('birth_date_missing', 417, 'http_417'), ('not_allowed', 403, 'not_allowed')):
                self.frappe.local.response['code'] = code
                self.assertEqual(trace.outcome(types.SimpleNamespace(), status), expected)


if __name__ == '__main__':
    unittest.main()
