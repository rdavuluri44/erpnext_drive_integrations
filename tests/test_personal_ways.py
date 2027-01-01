"""The ways round the rule "no administrator sees personal data" that the review of 27 December 2026 found."""
import datetime
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from owner_site import (A, B, C, OWNER, PERSON, PASSWORD, Account, OwnerSite, Row, administrators, fake, gates,  # noqa: E402
                        ownership)
from erpnext_drive_integrations.custom_hr import app_settings, personal_texts  # noqa: E402
from erpnext_drive_integrations.custom_hr import (access, approver_role, personal_data, personal_hooks,  # noqa: E402
                                                   personal_people as people, personal_roles, personal_rules as rules,
                                                   personal_window as window)

HEAD, EXEC, LEAVER = 'HR Manager', 'HR User', 'worker@x'


def field(**values):
    return Row({'fieldtype': 'Data', 'options': None, 'fetch_from': None, **values})


class Ways(OwnerSite):
    def setUp(self):
        super().setUp()
        self.make_owner()
        self.metas = {}
        patch = mock.patch.object(fake, 'get_meta', lambda doctype: self.meta(doctype), create=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.world.committed['User'][LEAVER] = dict(self.world.committed['User'][PERSON], email=LEAVER, roles=[])
        self.world.committed['Employee']['EMP-' + LEAVER] = {'user_id': LEAVER, 'status': 'Active'}
        self.world.rollback()

    def meta(self, doctype):
        fields = self.metas.get(doctype, [])
        return types.SimpleNamespace(fields=fields, get_field=lambda name: next((f for f in fields if f.fieldname == name), None))

    def server_only(self, call, *args, **more):
        self.act(A, 'qr')
        self.assertEqual(self.code(call, *args, **more), 'server_only', args)


class Merged(Ways):
    """Frappe writes the other name into every record by a query, and asks no rule of those records."""

    def merge(self, doctype, old, new, merge=True):
        self.world.event(doctype, 'before_rename', Row(doctype=doctype, name=old), old=old, new=new, merge=merge)

    def test_two_records_of_people_become_one_only_by_the_hr_head(self):
        self.world.committed['User'][C]['roles'] = [EXEC]
        self.world.committed['Bank Account'] = {'THEIRS': {'party_type': 'Employee'}, 'OURS': {'party_type': 'Supplier'}, 'MORE': {}}
        self.world.committed['Employee'] = {'E1': {'status': 'Active'}, 'E2': {'status': 'Active'}}
        self.world.committed['User'].update({each: dict(self.world.committed['User'][LEAVER], email=each) for each in ('one@x', 'two@x')})
        self.world.rollback()
        pairs = [('Employee', 'E1', 'E2'), ('User', 'one@x', 'two@x'), ('Department', 'D1', 'D2'), ('Job Applicant', 'J1', 'J2'),
                 ('Bank Details Change Request', 'B1', 'B2'), ('Driver', 'D1', 'D2'), ('Activity Cost', 'A1', 'A2'),
                 ('Bank Account', 'THEIRS', 'OURS'), ('Bank Account', 'OURS', 'THEIRS')]
        for user in (A, C, PERSON):
            for pair in pairs:
                self.act(user, 'qr')
                self.assertEqual(self.code(self.merge, *pair), 'owner_only', (user, pair))
        for user, more in ((A, ()), (OWNER, pairs[:1])):
            self.act(user, 'qr')
            for pair in (('Bank Account', 'OURS', 'MORE'), ('Supplier', 'S1', 'S2'), ('Item', 'I1', 'I2'), *more):
                self.merge(*pair)
            self.merge('Department', 'D1', 'D2', merge=False)
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        self.act(PERSON, 'qr')
        self.merge('Employee', 'E1', 'E2')
        with self.on_server():
            for pair in pairs:
                self.merge(*pair)


class OrdinaryWork(Ways):
    """What an HR Exec does every week goes on, though the account of a person is linked by the HR Head."""

    def setUp(self):
        super().setUp()
        self.world.committed['User'][C]['roles'] = [EXEC]
        self.world.committed['User'][B]['roles'] = [HEAD]
        self.world.rollback()

    def record(self, **values):
        doc = Row(values, is_new=lambda: True, get_doc_before_save=lambda: None, has_value_changed=lambda field: True)
        doc.setdefault('name', 'NEW')
        doc.set = lambda key, value: doc.__setitem__(key, value)
        return doc

    def test_a_transfer_to_another_company_takes_the_account_along(self):
        from erpnext_drive_integrations.custom_hr import hr_writes, presence
        stop = mock.patch.object(hr_writes, 'stop', lambda error, exc=None: presence.refuse(str(error), error.code, fake.PermissionError))
        stop.start()
        self.addCleanup(stop.stop)
        old = {'user_id': LEAVER, 'status': 'Active', 'cell_number': '9000000001', 'personal_email': 'w@home.in', hr_writes.STAMP: LEAVER, hr_writes.STAMPED_BY: OWNER}
        self.world.committed['Employee'] = {'OLD': old, 'OTHER': dict(old, user_id=None, cell_number='9000000002', personal_email='o@home.in')}
        self.world.rollback()
        made = []

        def insert(**values):
            doc = self.record(**{'cell_number': old['cell_number'], 'personal_email': old['personal_email'], 'status': 'Active', **values})
            administrators.guard_employee(doc)
            hr_writes.one_number_one_person(doc)
            hr_writes.stamp_link(doc)
            made.append(doc)

        class Transfer:   # as Frappe HR: the account leaves the old record before the new one is made
            employee, new = 'OLD', {}

            def get(self, field):
                return 1 if field == 'create_new_employee_id' else None

            def on_submit(self):
                fake.db.set_value('Employee', 'OLD', 'user_id', '')
                insert(**{'user_id': LEAVER, **self.new})

        class Guarded(administrators.TransferKeepsAccount, Transfer):
            pass
        self.act(C, 'qr')
        Guarded().on_submit()
        self.assertEqual((made[0]['user_id'], made[0][hr_writes.STAMPED_BY]), (LEAVER, OWNER))
        self.act(C, 'qr')
        self.assertEqual(self.code(insert, user_id=LEAVER), 'owner_only', 'outside a transfer')
        for more, code in (({'user_id': PERSON}, 'owner_only'), ({'cell_number': '9000000002'}, 'mobile_taken'), ({'personal_email': 'o@home.in'}, 'mail_taken')):
            transfer = Guarded()
            transfer.new = more
            self.act(C, 'qr')
            self.assertEqual(self.code(transfer.on_submit), code)
            self.assertIsNone(fake.local.personal_transfer)
        self.assertEqual(len(made), 1)

    def test_an_office_worker_waits_for_the_hr_head(self):
        self.act(C, 'qr')
        administrators.guard_employee(self.record(status='Inactive', company_email='new@x'))
        self.assertEqual(self.code(administrators.guard_employee, self.record(status='Inactive', user_id='new@x')), 'owner_only')
        waiting = {'status': 'Inactive', 'user_id': None}
        doc = self.record(status='Active', user_id='new@x')
        doc.is_new, doc.get_doc_before_save = (lambda: False), (lambda: Row(waiting))
        self.assertEqual(self.code(administrators.guard_employee, doc), 'owner_only')
        self.act(B, 'qr')
        administrators.guard_employee(doc)


class Copies(Ways):
    def test_nothing_is_fetched_from_a_personal_record(self):
        self.metas['Task'] = [field(fieldname='slip', fieldtype='Link', options='Salary Slip'), field(fieldname='person', fieldtype='Link', options='Employee'),
                              field(fieldname='kind', fieldtype='Link', options='DocType'), field(fieldname='any', fieldtype='Dynamic Link', options='kind'),
                              field(fieldname='user', fieldtype='Link', options='User')]
        for path in ('slip.net_pay', 'person.date_of_birth', 'person.education', 'any.subject', 'user.birth_date', 'gone.subject'):
            self.server_only(self.world.event, 'Custom Field', 'validate', Row(dt='Task', fieldname='x', fetch_from=path))
            self.server_only(self.world.event, 'Property Setter', 'validate', Row(doc_type='Task', field_name='x', property='fetch_from', value=path))
        self.act(A, 'qr')
        for path in ('person.employee_name', 'user.full_name', None):
            self.world.event('Custom Field', 'validate', Row(dt='Task', fieldname='x', fetch_from=path))

    def test_nor_by_turning_the_link_afterwards(self):
        self.metas['Task'] = [field(fieldname='link', fieldtype='Link', options='Project'), field(fieldname='x', fetch_from='link.net_pay')]
        self.server_only(self.world.event, 'Property Setter', 'validate', Row(doc_type='Task', field_name='link', property='options', value='Salary Slip'))
        self.metas['Task'].pop(0)
        self.server_only(self.world.event, 'Custom Field', 'validate', Row(dt='Task', fieldname='link', fieldtype='Link', options='Salary Slip'))

    def test_nor_in_a_record_type_of_ones_own(self):
        fields = [field(fieldname='slip', fieldtype='Link', options='Salary Slip'), field(fieldname='x', fetch_from='slip.net_pay')]
        self.server_only(self.world.event, 'DocType', 'validate', Row(name='Mine', fields=fields))
        fields[1].fetch_from = None
        self.act(A, 'qr')
        self.world.event('DocType', 'validate', Row(name='Mine', fields=fields))

    def test_nothing_is_sent_out_alone(self):
        for kind, about in (('Notification', 'Communication'), ('Notification', 'User'), ('Webhook', 'Bank Account'), ('Webhook', 'File'),
                            ('Auto Repeat', 'Salary Slip'), ('Web Form', 'Job Applicant'), ('Assignment Rule', 'Leave Application'),
                            ('Milestone Tracker', 'Employee Grievance')):
            self.assertIn(kind, personal_hooks.doc_events)
            self.server_only(personal_data.guard_about, Row({'doctype': kind, personal_data.SENDS[kind]: about}))
        for kind in ('Automation Flow', 'Flow Agent', 'Flow Provider', 'Flow Tool'):
            self.server_only(self.world.event, kind, 'validate', Row(name='x'))


class Accounts(Ways):
    def test_an_account_keeps_its_person(self):
        self.act(A, 'qr')
        for old, new in ((LEAVER, 'second@x'), ('second@x', LEAVER)):
            self.act(A, 'qr')
            doc = Account(self.world, old, self.world.rows('User').get(old) or {'roles': []})
            self.assertEqual(self.code(administrators.guard_user, doc, 'before_rename', old, new, True), 'owner_only')
        self.act(A, 'qr')
        self.assertEqual(self.code(Account(self.world, LEAVER).delete), 'owner_only')

    def employee(self, before, **changes):
        stored = Row({'name': 'EMP-1', 'user_id': None, **before})
        return Row(dict(stored, **changes), is_new=lambda: False, get_doc_before_save=lambda: stored)

    def test_no_administrator_links_an_account_to_an_employee(self):
        self.world.committed['User'][A]['roles'].append(EXEC)   # also with HR User from the owner
        self.world.committed['User']['second@x'] = {'enabled': 1, 'roles': []}
        for doc in (self.employee({}, user_id='second@x'), self.employee({'user_id': LEAVER}, user_id=None),
                    self.employee({'user_id': LEAVER}, user_id=A), Row(name='NEW', user_id='second@x', is_new=lambda: True),
                    self.employee({}, leave_approver=A), self.employee({}, expense_approver='second@x'),
                    self.employee({}, reports_to=f'EMP-{A}')):
            self.act(A, 'qr')
            self.assertEqual(self.code(administrators.guard_employee, doc), 'owner_only', dict(doc))
        self.act(A, 'qr')
        administrators.guard_employee(self.employee({'user_id': LEAVER}, cell_number='1'))
        administrators.guard_employee(self.employee({}, leave_approver=PERSON, reports_to=f'EMP-{PERSON}'))
        self.act(A, 'qr')
        self.assertEqual(self.code(administrators.guard_department, Row(name='D', is_new=lambda: True, leave_approvers=[Row(approver=A)])), 'owner_only')
        self.world.committed['User'][C]['roles'] = [EXEC]
        for doc in (self.employee({'user_id': LEAVER}, user_id=C), Row(name='NEW', user_id=C, is_new=lambda: True),
                    Row(name='NEW', create_user_automatically=1, is_new=lambda: True)):
            self.act(C, 'qr')
            self.assertEqual(self.code(administrators.guard_employee, doc), 'owner_only', 'nor the HR Exec')
        self.act(C, 'qr')
        administrators.guard_employee(self.employee({'user_id': LEAVER}, cell_number='2', leave_approver=C))
        original = types.SimpleNamespace(create_user=lambda *a: 'made')
        with mock.patch.dict(sys.modules, {name: original if name.endswith('.employee') else types.ModuleType(name) for name in (
                'erpnext', 'erpnext.setup', 'erpnext.setup.doctype', 'erpnext.setup.doctype.employee')}):
            sys.modules['erpnext.setup.doctype.employee'].employee = original
            for user, answer in ((A, 'owner_only'), (C, 'owner_only')):
                self.act(user, 'qr')
                self.assertEqual(self.code(administrators.create_user, 'EMP-1', 'second@x'), answer)
            self.world.committed['User'][PERSON]['roles'].append(HEAD)
            self.act(PERSON, 'qr')
            self.assertEqual(administrators.create_user('EMP-1', 'new@x'), 'made')
        administrators.guard_employee(self.employee({}, user_id='second@x'))

    def test_no_role_comes_through_a_profile(self):
        self.world.committed['User']['second@x'] = dict(self.world.committed['User'][PERSON], email='second@x', roles=[])
        self.world.committed['User']['second@x']['role_profiles'] = self.world.committed['User'][LEAVER]['role_profiles'] = ['Empty']
        self.world.profiles.update(Empty=[], Staff=['Accounts User'])

        def profile(*roles):
            return Row(name='Empty', roles=[Row(role=role) for role in roles], is_new=lambda: False)
        for role in ('Accounts User', 'Field Supervisor'):
            self.act(A, 'qr')
            self.assertEqual(self.code(self.world.event, 'Role Profile', 'validate', profile(role)), 'owner_phone_only', role)
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'Role Profile', 'before_rename', profile(), old='Empty', new='Staff', merge=True), 'owner_phone_only')
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'User Role Profile', 'validate', Row(role_profile='Staff', parent='second@x')), 'owner_phone_only')
        self.world.committed['User']['second@x']['role_profiles'] = []
        self.act(A, 'qr')
        self.world.event('User Role Profile', 'validate', Row(role_profile='Staff', parent=LEAVER))
        self.world.event('Role Profile', 'validate', profile('Accounts User'))

    def test_the_owner_lets_an_outside_accountant_in(self):
        self.world.committed['User']['auditor@x'] = dict(self.world.committed['User'][PERSON], email='auditor@x', roles=[])
        self.done(OWNER, personal_roles.set_role, 'auditor@x', 'Auditor', 'add')
        self.assertIn('Auditor', self.roles('auditor@x'))

    def test_roles_that_read_people_or_accounts(self):
        def gives(user, role, by=A):
            self.act(by, 'qr')
            doc = Account(self.world, user)
            doc.append('roles', {'role': role})
            return self.code(doc.save)
        self.world.committed['User']['second@x'] = dict(self.world.committed['User'][PERSON], email='second@x', roles=[])
        for user, role in ((A, 'Leave Approver'), (A, 'Expense Approver'), (A, 'Request Approver'), (B, 'Leave Approver'), (A, 'Accounts Manager'),
                           ('second@x', 'Accounts User'), ('second@x', 'Field Supervisor')):
            self.assertEqual(gives(user, role), 'owner_phone_only', (user, role))
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'Has Role', 'before_insert', Row(parenttype='User', parent=A, role='Accounts Manager')), 'owner_phone_only')
        self.act(A, 'qr')
        doc = Account(self.world, LEAVER)
        doc.append('roles', {'role': 'Accounts User'})
        doc.save()
        self.done(OWNER, personal_roles.set_role, A, 'Accounts User', 'add')
        self.assertIn('Accounts User', self.roles(A))

    def test_own_user_permissions_stay(self):
        row = Row(user=A, allow='Employee', for_value='EMP-A')
        for event in ('validate', 'on_trash'):
            self.act(A, 'qr')
            self.assertEqual(self.code(self.world.event, 'User Permission', event, row), 'owner_only')
        self.act(A, 'qr')
        self.world.event('User Permission', 'validate', Row(row, flags=Row(ignore_permissions=True)))
        self.world.event('User Permission', 'validate', Row(row, user=PERSON))
        fake.parse_json = lambda text: text
        self.act(A, 'qr')
        self.assertEqual(self.code(administrators.add_user_permissions, {'user': A, 'doctype': 'Employee', 'docname': 'E'}), 'owner_only')
        self.world.committed['User Permission'] = {'UP': dict(row)}
        self.act(A, 'qr')
        with mock.patch.object(fake, 'only_for', lambda role: None, create=True), \
                mock.patch.object(fake, 'delete_doc', lambda kind, name: self.world.event(kind, 'on_trash', row), create=True):
            self.assertEqual(self.code(administrators.clear_user_permissions, A, 'Employee'), 'owner_only')


class ByPerson(Ways):
    def setUp(self):
        super().setUp()
        for user in (A, PERSON):
            self.world.committed['User'][user]['roles'] += ['Employee', 'Leave Approver']
        patch = mock.patch.object(personal_data, 'own_employees', lambda user: [f'EMP-{user}'])
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(people, '_below', lambda user, own: set() if access.is_manager(user) else {'BELOW'})
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(approver_role, '_people', lambda user, doctype: {'NAMED'})
        patch.start()
        self.addCleanup(patch.stop)
        self.world.rollback()

    def sees(self, user, doctype, **values):
        return bool(people.has_permission(Row({'doctype': doctype, 'creation': 'x', 'owner': 'hr@x', **values}), 'read', user))

    def test_the_role_employee_opens_ones_own(self):
        for doctype in ('Attendance', 'Employee Checkin', 'Appraisal', 'Leave Application', 'Shift Assignment', 'Expense Claim', 'Employee Onboarding'):
            self.assertTrue(self.sees(A, doctype, employee=f'EMP-{A}'), doctype)
            self.assertFalse(self.sees(A, doctype, employee='EMP-1'), doctype)
            self.assertFalse(self.sees(A, doctype, employee='BELOW'), 'an administrator is named where they decide')
            self.assertFalse(self.sees(A, doctype, employee='EMP-1', owner=A), 'nor what they brought in during a window')
            query = people.query(A, doctype)
            self.assertIn(f"'EMP-{A}'", query)
            self.assertNotIn('owner', query)
        self.assertTrue(self.sees(PERSON, 'Attendance', employee='BELOW'))
        self.assertFalse(self.sees(PERSON, 'Employee Performance Feedback', employee='BELOW'), 'not what a colleague wrote about them')

    def test_who_is_named_decides(self):
        self.assertTrue(self.sees(A, 'Leave Application', employee='EMP-1', leave_approver=A))
        self.assertIn(f"`leave_approver` IN ('{A}')", people.query(A, 'Leave Application'))
        self.assertTrue(self.sees(A, 'Attendance Request', employee='NAMED'))
        self.assertTrue(self.sees(A, 'Employee Grievance', raised_by=f'EMP-{A}'))
        self.assertFalse(self.sees(PERSON, 'Employee Grievance', raised_by='BELOW'))
        self.assertEqual(people.query(A, 'Job Applicant'), '1=0')

    def test_roles_of_hr_read_as_before_and_new_forms_open(self):
        self.world.committed['User'][C]['roles'] = ['Made Up', 'Interviewer']
        self.world.rollback()
        self.assertEqual(people.query(C, 'Appraisal'), '')
        self.assertTrue(self.sees(C, 'Interview'))
        self.assertTrue(people.has_permission(Row(doctype='Leave Application'), 'create', PERSON))
        self.assertFalse(people.has_permission(Row(doctype='Leave Application', employee='EMP-1'), 'create', A))
        self.assertEqual(people.query('Administrator', 'Appraisal'), '')

    def test_bank_accounts_of_employees(self):
        for doctype, name in rules.OF_A_PARTY.items():
            row = Row({'doctype': doctype, 'party_type': 'Employee', name: 'EMP-1'})
            self.assertFalse(people.party_permission(row, 'read', A), doctype)
            self.assertTrue(people.party_permission(Row(row, party_type='Supplier'), 'read', A))
            self.assertIn("!= 'Employee'", people.party_query(A, doctype))
            self.world.committed['User'][C]['roles'] = ['Accounts User']
            self.world.rollback()
            self.assertTrue(people.party_permission(row, 'read', C))
            self.assertEqual(people.party_query(C, doctype), '')

    def test_drivers_and_the_cost_of_an_hour(self):
        self.world.committed['User'][A]['roles'] += ['Fleet Manager', 'Projects User']
        self.world.committed['User'][C]['roles'] = ['Fleet Manager']
        self.world.rollback()
        for doctype in rules.WORK:
            self.assertFalse(self.sees(A, doctype, employee='EMP-1'), doctype)
            self.assertFalse(self.sees(A, doctype, employee='EMP-1', owner=A), doctype)
            self.assertTrue(self.sees(A, doctype, employee=f'EMP-{A}'))
            self.assertIn(f"'EMP-{A}'", people.query(A, doctype))
            self.assertTrue(self.sees(C, doctype, employee='EMP-1'), 'who works with them keeps them')
            self.assertEqual(people.query(C, doctype), '')
            self.assertIn(doctype, rules.RIGHTS)
            self.assertIn(people.__name__ + '.query', personal_hooks.joined_query_conditions[doctype])
            for user, hidden in ((A, True), (C, False)):
                self.assertIs(f"'{doctype}'" in personal_data.kept_query(user, 'Comment'), hidden)
                self.assertIs(f"'{doctype}'" in personal_data.file_query(user), hidden)
        self.assertTrue(people.has_permission(Row(doctype='Driver', creation='x', user=A), 'read', A))
        self.act(A, 'qr')
        self.assertFalse(people.may_run({'name': 'Employee Hours Utilization Based On Timesheet', 'ref_doctype': 'Timesheet'}, A))
        self.assertTrue(people.may_run({'name': 'x', 'ref_doctype': 'Timesheet'}, C))
        self.assertNotIn('Fleet Manager', personal_roles.opening_roles(), 'an administrator still gives it')

    def test_reports_that_read_past_the_rights(self):
        class Report:
            def __init__(self, name, about):
                self.row = {'name': name, 'ref_doctype': about}

            def get(self, key):
                return self.row.get(key)

            def execute_script_report(self, filters):
                return 'rows'
            execute_query_report = execute_script_report

        class Guarded(people.ReportGuard, Report):
            pass
        self.world.committed['User'][C]['roles'] = [EXEC]
        self.world.committed['DocType'] = {'Sales Invoice': {}}
        self.world.rollback()
        for user, name, about, runs in (
                (A, 'Employee Birthday', 'Employee', False), (A, 'Shift Attendance', 'Attendance', False), (A, 'Salary Register', 'Salary Slip', False),
                (A, 'Audit Trail', 'Version', False), (A, 'Sales Register', 'Sales Invoice', True), (C, 'Salary Register', 'Salary Slip', False),
                (PERSON, 'Employee CTC Break-up', 'Salary Slip', True), (PERSON, 'Employee Birthday', 'Employee', True),
                (PERSON, 'Income Tax Computation', 'Salary Slip', False)):
            for call in ('execute_script_report', 'execute_query_report'):
                self.act(user, 'qr')
                run = getattr(Guarded(name, about), call)
                self.assertEqual(run({}) if runs else self.code(run, {}), 'rows' if runs else 'server_only', (user, name))
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        self.act(PERSON, 'qr')
        self.assertEqual(Guarded('Salary Register', 'Salary Slip').execute_script_report({}), 'rows')

    def test_what_is_owed_to_employees_is_not_listed(self):
        """ERPNext opens "Accounts Payable" to Purchase User, and without a party type it lists employees too."""
        class Report:
            def __init__(self, name):
                self.row = {'name': name, 'ref_doctype': 'Purchase Invoice', 'is_standard': 'Yes'}

            def get(self, key):
                return self.row.get(key)

            def execute_script_report(self, filters=None):
                return filters

        class Guarded(people.ReportGuard, Report):
            pass
        self.world.committed['DocType'] = {'Purchase Invoice': {}}
        self.world.rollback()
        payable = Guarded('Accounts Payable').execute_script_report
        for user in (A, PERSON):
            self.act(user, 'qr')
            self.assertEqual(payable({'company': 'C'}), {'company': 'C', 'party_type': 'Supplier'}, user)
            self.assertEqual(payable()['party_type'], 'Supplier')
            self.assertEqual(payable({'party_type': 'Customer'})['party_type'], 'Customer')
            self.assertEqual(Guarded('Consolidated Accounts Receivable').execute_script_report({})['party_type'], 'Customer')
            for asked in ('Employee', 'employee', ['Employee'], 'Shareholder'):
                self.assertEqual(self.code(payable, {'party_type': asked}), 'server_only', (user, asked))
            self.assertEqual(Guarded('Purchase Register').execute_script_report({'a': 1}), {'a': 1})
        self.world.committed['User'][PERSON]['roles'].append('Accounts User')
        self.act(PERSON, 'qr')
        self.assertEqual(payable({'party_type': 'Employee'}), {'party_type': 'Employee'})
        self.assertEqual(payable({}), {})

    def test_reports_about_a_type_that_is_not_on_the_list(self):
        self.world.committed['DocType'] = {'Sales Invoice': {}}
        self.world.rollback()
        for about, query, runs in (('Phone Sign-up Request', None, False), ('Of The Next Version', None, False), ('Sales Invoice', None, True), ('Address', None, True),
                                   ('Sales Invoice', 'select 1 from `tabPresence Incident`', False), ('Sales Invoice', 'select 1 from `tabSales Invoice`', True)):
            self.assertIs(people.may_run({'name': 'x', 'ref_doctype': about, 'query': query}, A), runs, (about, query))
        self.act(A, 'qr')
        self.assertEqual(self.code(administrators.guard_report, Row(query='select 1 from `tabSMS Log`')), 'server_only')

    def test_papers_of_every_personal_record(self):
        paper = Row(doctype='File', attached_to_doctype='Leave Application', attached_to_name='L', owner='hr@x', file_url='/private/files/x')
        for allowed in (True, False):
            with mock.patch.object(fake, 'has_permission', lambda *a, **k: allowed, create=True):
                self.assertIs(personal_data.may_open_file(paper, A), allowed)
        for user in (A, PERSON):
            for doctype in ('Leave Application', 'Salary Slip', 'Job Applicant', 'Data Import'):
                self.assertIn(f"'{doctype}'", personal_data.file_query(user))
        self.assertNotIn('`owner`', personal_data.file_query(A))
        self.assertNotIn('is_private', personal_data.file_query(A), 'a public one is not listed either')

        class Theirs:
            def before_insert(self):
                self.kept = self.is_private
        file = type('File', (personal_data.FileGuard, Theirs), dict(is_private=0, get=lambda s, k: {'attached_to_doctype': 'Job Applicant'}.get(k)))()
        file.before_insert()
        self.assertEqual(file.kept, 1, 'before Frappe writes it to the disk')

    def test_ones_own_birth_date_and_address_stay(self):
        class Theirs(dict):
            __getattr__ = dict.get
            __setattr__ = dict.__setitem__

            def apply_fieldlevel_read_permissions(self):
                for name in ('date_of_birth', 'current_address', 'birth_date'):
                    self.pop(name, None)

            def get_permlevel_access(self, permission_type='write'):
                return [0]
        kind = type('Employee', (personal_data.OwnRecord, Theirs), {})
        for user, mine in ((PERSON, [0, 2]), (A, [0]), ('Guest', [0]), ('Administrator', [0])):   # the page with the profile
            self.act(user, 'qr')
            row, account = kind(doctype='Employee', user_id=PERSON), kind(doctype='User', name=PERSON)
            self.assertEqual((row.get_permlevel_access('read'), row.get_permlevel_access()), ([0], [0]), 'no such call runs')
            with mock.patch.object(fake, 'flags', {'own_details': True}, create=True):
                self.assertEqual((row.get_permlevel_access('read'), row.get_permlevel_access(), account.get_permlevel_access('read')), (mine, [0], [0]), user)
        for user, stays in ((PERSON, True), (A, False), ('Guest', False)):
            self.act(user, 'qr')
            row = kind(doctype='Employee', user_id=PERSON, date_of_birth='1990-01-01', current_address='Street 1')
            account = kind(doctype='User', name=PERSON, birth_date='1990-01-01')
            row.apply_fieldlevel_read_permissions()
            account.apply_fieldlevel_read_permissions()
            self.assertEqual((row.get('date_of_birth'), row.get('current_address'), account.get('birth_date')),
                             ('1990-01-01', 'Street 1', '1990-01-01') if stays else (None, None, None))
        self.assertIn('OwnRecord', personal_hooks.extend_doctype_class['Employee'])

    def test_hr_user_sees_mails_about_leave_and_not_about_pay(self):
        self.world.committed['User'][C]['roles'] = ['Made Up']   # reads Appraisal
        self.world.rollback()
        with mock.patch.object(fake, 'has_permission', lambda *a, **k: True, create=True):
            for doctype in ('Comment', 'Communication'):
                self.assertNotIn("'Appraisal'", personal_data.kept_query(C, doctype))
                self.assertIn("'Salary Slip'", personal_data.kept_query(C, doctype))
        self.assertIn("'Appraisal'", personal_data.kept_query(C, 'Deleted Document'))

    def test_the_hr_head_looks_after_payslips_that_were_not_sent(self):
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        self.world.rollback()
        self.assertIn("IN (", personal_data.kept_query(PERSON, 'Email Queue'))
        self.assertTrue(personal_data.kept_permission(Row(doctype='Email Queue', reference_doctype='Salary Slip'), 'read', PERSON))
        self.assertFalse(personal_data.kept_permission(Row(doctype='Email Queue', reference_doctype='User'), 'read', PERSON))
        self.assertFalse(personal_data.kept_permission(Row(doctype='Email Queue', reference_doctype='Salary Slip'), 'read', A))


class BeforeAndAfterAnOwner(OwnerSite):
    def test_nothing_is_taken_before_somebody_can_give_it_back(self):
        self.world.committed['User'][A]['roles'] += [HEAD]
        said = []
        with self.on_server(), mock.patch('builtins.print', said.append):
            self.world.rollback()
            self.assertEqual(personal_roles.settle(), {})
            self.world.commit()
        self.assertIn(HEAD, self.roles(A))
        self.assertEqual(said, [personal_roles.NO_OWNER])
        self.act(A, 'qr')
        Account(self.world, A, dict(self.world.rows('User')[A], full_name='New')).save()
        self.world.commit()
        self.assertIn(HEAD, self.roles(A), 'nor by saving the account')
        self.make_owner()
        self.assertNotIn(HEAD, self.roles(A))
        self.assertEqual(self.state()['waiting'], {}, 'nobody can give it back to an administrator: installed.separate (27 December 2026)')

    def quiet(self, actor=None):
        self.act(actor or PERSON)
        return window.quiet(actor)

    def test_set_up_is_quiet_until_the_first_owner_confirmed_and_never_again(self):
        self.assertEqual([self.quiet(each) for each in (A, PERSON, OWNER, None)], [True] * 4)
        with mock.patch.object(ownership, '_config', lambda: [{'user': OWNER, 'sub': 'x'}]):
            self.assertTrue(self.quiet(A), 'an owner in the site config only has not confirmed')
        self.done(A, ownership.name_owner, OWNER)
        self.assertTrue(self.quiet(A), 'named, not confirmed')
        self.done(OWNER, ownership.confirm, PASSWORD)
        self.assertEqual([self.quiet(each) for each in (A, PERSON, OWNER, None)], [False] * 4)
        with self.on_server():
            self.world.rollback()
            ownership.setup()
            self.assertFalse(window.quiet(A), 'an update is no set-up')
            with mock.patch.object(ownership, '_config', lambda: [{'user': PERSON, 'sub': 'x'}]):
                ownership.take_from_server()
        self.assertIsNone(self.state()['owner'])
        self.assertFalse(self.quiet(A), 'nor is a repair on the server')

    def test_an_owner_from_before_this_rule_counts(self):
        self.make_owner()
        with ownership.change() as state:
            state.pop('handed')
        self.world.commit()
        self.assertFalse(self.quiet(A))
        self.assertTrue(self.state()['handed'], 'and the mark is there from the next change on')

    def test_a_record_that_cannot_be_read_is_not_quiet(self):
        for answer in (None, ownership.UNREADABLE):
            self.act(A)
            with mock.patch.object(ownership, 'read', lambda answer=answer: answer):
                self.assertFalse(window.quiet(A))

    def test_a_window_is_quiet_for_its_own_administrator_while_it_is_open(self):
        self.make_owner()
        entry = lambda user, until, kind='window': {'user': user, 'kind': kind, 'kinds': ['pay'], 'type': 'Salary Slip', 'name': 'S', 'until': until}
        ahead, over = '2999-01-01T00:00:00+00:00', '2020-01-01T00:00:00+00:00'
        for opened, quiet in (({}, []), ({'C1': entry(A, ahead)}, [A]), ({'C1': entry(A, over)}, []), ({'C1': entry(A, over), 'C2': entry(B, ahead)}, [B]),
                              ({'C1': entry(A, ahead, 'record')}, []), ({'C1': entry(PERSON, ahead)}, [])):
            with ownership.change() as state:
                state['open'] = opened
            self.world.commit()
            self.assertEqual([each for each in (A, B, C, PERSON, OWNER) if self.quiet(each)], quiet, opened)
        with ownership.change() as state:
            state['open'], state['paused'] = {'C1': entry(A, ahead)}, {A: {'by': OWNER, 'at': '2026-01-01T00:00:00+00:00'}}
        self.world.commit()
        self.assertFalse(self.quiet(A), 'a paused administrator')

    def test_an_owner_only_in_the_site_config_takes_no_role(self):
        held = {HEAD, 'HR User', 'Accounts Manager'}
        self.world.committed['User'][A]['roles'] += sorted(held)
        with self.on_server(), mock.patch.object(ownership, '_config', lambda: [{'user': OWNER, 'sub': 'x'}]):
            self.world.rollback()
            self.assertEqual(personal_roles.settle(), {})
            self.assertEqual(administrators.check(), [], 'and it is no attack')
            self.assertEqual({A: sorted(held)}, personal_roles.affected(unconfirmed=True), 'what the confirmation would take')
            Account(self.world, A, dict(self.world.rows('User')[A], full_name='New')).save()
            self.world.commit()
        self.assertLessEqual(held, set(self.roles(A)), 'neither a migrate nor saving the account takes one')
        self.assertEqual(self.state()['waiting'], {})
        with self.on_server():
            self.world.rollback()
            self.assertEqual(administrators.check(), [], 'nor is it an attack every hour while there is no owner at all')
        self.make_owner()
        self.assertFalse(held & set(self.roles(A)))
        self.assertEqual(self.state()['waiting'], {A: ['Accounts Manager', 'HR User']})

    # ---------- before and at the confirmation ----------
    def agree(self, **texts):
        patch = mock.patch.dict(personal_texts.TEXTS, texts)
        patch.start()
        self.addCleanup(patch.stop)

    def told(self):
        return [n for n in self.world.notices if n[1].startswith(('T: ', 'You are an administrator, so', 'You are named as the owner of the system'))]

    def test_the_owner_sees_before_confirming_who_loses_what_and_that_no_hr_head_stays(self):
        self.world.committed['User'][A]['roles'] += [HEAD, 'HR User']
        self.world.committed['User'][OWNER]['roles'] += [HEAD]
        self.world.committed['User'][OWNER]['enabled'] = 1
        self.done(A, ownership.name_owner, OWNER)
        self.act(OWNER)
        seen = ownership.view()
        self.assertEqual((seen['roles_to_go'], seen['no_hr_head_then']),
                         ([{'user': A, 'full_name': ownership.full_name(A), 'roles': [HEAD, 'HR User'], 'line': 'When you confirm, these roles are taken off, because '
                            'administrators do not hold them: Anna: HR Manager, HR User.'}], False), 'their own account keeps what it holds')
        self.assertIn(HEAD, self.roles(A), 'a look takes nothing')
        self.world.committed['User'][OWNER]['roles'].remove(HEAD)
        self.act(OWNER)
        self.assertTrue(ownership.view()['no_hr_head_then'])
        self.assertEqual(ownership.view()['no_hr_head_line'], 'After this, nobody is HR Head. Choose one right after you confirm.')
        self.make_head('hari@x')
        self.act(OWNER)
        self.assertFalse(ownership.view()['no_hr_head_then'])
        self.assertIsNone(ownership.view()['no_hr_head_line'])
        self.world.committed['User']['hari@x']['enabled'] = 0
        self.act(OWNER)
        self.assertTrue(ownership.view()['no_hr_head_then'], 'an account that is off is no HR Head')
        for each in (A, B, PERSON):
            self.act(each)
            self.assertNotIn('roles_to_go', ownership.view(), each)
        self.done(OWNER, ownership.confirm, PASSWORD)
        self.act(OWNER)
        self.assertNotIn('roles_to_go', ownership.view(), 'it is done')

    def shown_and_taken(self, user):
        """The list `user` reads, and what the confirmation then really takes off the accounts, both {account: {roles}}."""
        self.act(user)
        listed = ownership.view()['roles_to_go']
        had = {each: set(row['roles']) for each, row in self.world.rows('User').items()}
        self.done(user, ownership.confirm, PASSWORD)
        has = {each: set(row['roles']) for each, row in self.world.rows('User').items()}
        return {each['user']: set(each['roles']) for each in listed}, {each: had[each] - has[each] for each in had if had[each] - has[each]}

    def test_in_a_record_that_was_rebuilt_the_list_says_exactly_what_the_confirmation_takes(self):
        self.world.committed['User'][B]['roles'] += [HEAD, 'HR User']
        self.make_owner()
        self.done(OWNER, personal_roles.set_role, C, 'HR User', 'add')       # the owner gave it; the rebuilt record does not know that
        self.world.rollback()
        self.world.committed['Owner Record']['owner']['sealed'] = 'broken'
        with ownership._registry() as db:
            db.execute("UPDATE owner_record SET sealed='broken'")
        with self.on_server():
            ownership.accept_on_server()
            self.world.commit()
        self.assertTrue(self.state()['handed'] and not self.state()['owner'])
        self.done(A, ownership.name_owner, PERSON)
        for changed, expected in ((None, {C: {'HR User'}}), ('nothing to take', {})):
            if changed:
                self.world.committed['User'][C]['roles'].remove('HR User')
            self.act(PERSON)
            self.assertEqual({each['user']: set(each['roles']) for each in ownership.view()['roles_to_go']}, expected)
        self.world.committed['User'][C]['roles'] += ['HR User']
        self.world.committed['User'][A]['roles'] += [HEAD]
        listed, taken = self.shown_and_taken(PERSON)
        self.assertEqual((listed, taken), ({A: {HEAD}, C: {'HR User'}},) * 2)
        self.act(PERSON)
        self.assertNotIn('roles_to_go', ownership.view())

    def test_the_list_has_no_role_that_stays_and_misses_none_that_goes(self):
        self.world.profiles['Office'] = ['System Manager', 'HR User']
        self.world.committed['User'][A]['roles'] += [HEAD, 'Accounts Manager']
        self.world.committed['User'][B].update(role_profiles=['Office'], roles=['System Manager', 'HR User'])
        self.world.committed['User'][C]['roles'] += [HEAD, 'HR User']
        with self.on_server():
            self.world.rollback()
            with ownership.change() as state:
                state['given'] = {C: [HEAD, 'HR User']}
            self.world.commit()
        self.done(B, ownership.name_owner, A)
        listed, taken = self.shown_and_taken(A)
        self.assertEqual((listed, taken), ({A: {HEAD}, C: {HEAD}},) * 2, 'a profile puts it back; what was given stays, but not both roles in one person')

    def test_an_owner_who_is_an_administrator_sees_that_they_lose_the_hr_heads_role(self):
        self.world.committed['User'][A]['roles'] += [HEAD, 'HR User']
        self.done(B, ownership.name_owner, A)
        self.act(A)
        seen = ownership.view()
        self.assertEqual(([(each['user'], each['roles']) for each in seen['roles_to_go']], seen['no_hr_head_then']), ([(A, [HEAD])], True))
        self.done(A, ownership.confirm, PASSWORD)
        self.assertEqual((HEAD in self.roles(A), 'HR User' in self.roles(A)), (False, True), 'and so it is')

    def test_an_owner_of_the_site_config_sees_it_too(self):
        self.world.committed['User'][A]['roles'] += [HEAD]
        with mock.patch.object(ownership, '_config', lambda: [{'user': OWNER, 'sub': 'x'}]), \
                mock.patch.object(access, 'is_owner', lambda user=None: (user or fake.session.user) == OWNER):
            self.act(OWNER)
            self.assertEqual([each['user'] for each in ownership.view()['roles_to_go']], [A])

    def test_who_loses_a_role_is_told_and_the_owner_that_no_hr_head_is_left(self):
        roles = 'You are an administrator, so these roles were taken off your account: {}. Ask the owner if you still need them.'
        head = 'You are an administrator, so you are no longer HR Head. One person cannot be both.'
        self.world.committed['User'][A]['roles'] += [HEAD, 'HR User', 'Accounts Manager']
        self.world.committed['User'][B]['roles'] += [HEAD]
        self.make_owner()
        self.assertEqual(sorted(self.told()), sorted([(A, roles.format('Accounts Manager, HR User')), (A, head), (B, head)]))
        self.assertIn((OWNER, 'There is no HR Head. Choose one.'), self.world.notices)
        self.world.notices.clear()
        with self.on_server():
            self.world.rollback()
            ownership.setup()
            personal_roles.settle()
            self.world.commit()
        self.assertEqual(self.told(), [], 'a migrate after that takes nothing and says nothing')

    def test_an_hr_head_who_stays_is_no_reason_for_a_warning(self):
        self.make_head('hari@x')
        self.make_owner()
        self.assertNotIn('no HR Head', str(self.world.notices))

    def test_a_role_that_a_role_profile_puts_back_is_not_called_taken_at_every_update(self):
        self.make_owner()
        self.world.notices.clear()
        with mock.patch.object(personal_roles, 'affected', lambda *a, **k: {A: ['HR User']}), mock.patch.object(personal_roles, 'take', lambda *a: None):
            self.world.committed['User'][A]['roles'] += ['HR User']
            for _update in range(2):
                with self.on_server():
                    self.world.rollback()
                    personal_roles.settle()
                    self.world.commit()
        self.assertEqual(self.told(), [])

    def test_before_the_handover_nobody_hears_of_roles(self):
        self.world.committed['User'][A]['roles'] += [HEAD, 'HR User']
        with self.on_server():
            self.world.rollback()
            personal_roles.settle()
            self.world.commit()
        self.assertEqual(self.world.notices, [])

    def weeks(self, days):
        """`tick` after so many days: (who was told, the alerts for the operator)."""
        self.world.notices.clear()
        patch = mock.patch.object(gates, 'NOW', [gates.NOW[0] + datetime.timedelta(days=days)])
        patch.start()
        self.addCleanup(patch.stop)
        alerts = []
        with self.on_server(), mock.patch.object(app_settings, 'alert', lambda key, *a, state='open', **k: alerts.append((key, state))):
            self.world.rollback()
            window.tick()
            self.world.commit()
        return [n[0] for n in self.told()], alerts

    def test_every_week_until_the_owner_confirms(self):
        opened, shut = [(window.NO_OWNER_ALERT, 'open')], [(window.NO_OWNER_ALERT, 'resolved')]
        self.assertEqual(self.weeks(0), ([], []))
        first = self.weeks(8)
        if not first[1]:   # a record without the day it was made counts from now
            first = self.weeks(7)
        self.assertEqual(first, ([], opened), 'nobody is named: the operator alone')
        self.assertEqual(self.weeks(6), ([], []))
        self.done(A, ownership.name_owner, OWNER)
        self.assertEqual(self.weeks(1), ([OWNER], opened))
        self.assertEqual(self.weeks(0), ([], []), 'the job again: nothing')
        stale = json.loads(json.dumps(ownership.readable()))
        stale['reminded'] = '2020-01-01T00:00:00+00:00'
        with mock.patch.object(ownership, 'readable', lambda: stale):
            self.assertEqual(self.weeks(0), ([], []), 'two at the same moment: the second finds it done')
        with mock.patch.object(ownership, '_config', lambda: [{'user': OWNER, 'sub': 'x'}]):
            self.assertEqual(self.weeks(7.1), ([OWNER], opened), 'one of the site config')
        self.make_owner()
        self.assertEqual(self.weeks(0), ([], shut))
        self.assertEqual(self.weeks(30), ([], []))

    def test_a_record_nobody_can_read_leaves_no_window_role(self):
        self.make_owner()
        role = window.ROLES['pay']
        self.world.committed['User'][A]['roles'].append(role)
        self.act(A, 'qr')
        with mock.patch.object(ownership, 'read', lambda: ownership.UNREADABLE):
            window.before_work()
        self.world.rollback()
        self.assertNotIn(role, self.roles(A))

    def test_a_new_owner_sees_an_open_window_without_a_message_and_can_end_it(self):
        from erpnext_drive_integrations.custom_hr import presence
        self.make_owner()
        before, days = presence.setting, {'personal_window_days': 7, 'personal_window_most_days': 14, 'personal_case_minutes': 60}
        patch = mock.patch.object(presence, 'setting', side_effect=lambda key: days[key] if key in days else before(key))
        patch.start()
        self.addCleanup(patch.stop)
        case = self.done(OWNER, window.open_window, A, 'pay', 7, 'We move the old data in')['case']
        self.done(OWNER, ownership.pass_on, PERSON)
        self.world.notices.clear()
        self.done(PERSON, ownership.confirm, PASSWORD)
        self.assertNotIn('window', str([each for each in self.world.notices if each[0] == PERSON]))
        self.act(PERSON)
        self.assertEqual([(row['name'], row['may_end']) for row in window.waiting()['open']], [(case, True)])
        window.finish(case)
        self.world.commit()
        self.assertFalse(window.live(A))


class Lists(unittest.TestCase):
    def test_every_type_has_its_rule(self):
        self.assertEqual(set(personal_hooks.TYPES), {*rules.TYPES, 'Employee'})
        self.assertEqual(set(personal_hooks.BY_PERSON), {*people.TYPES, *rules.WORK})
        self.assertEqual(personal_hooks.WORK, rules.WORK)
        self.assertEqual(set(personal_hooks.PARTIES), set(rules.OF_A_PARTY))
        self.assertLessEqual({'date_of_retirement', 'education', 'bio'}, set(rules.EMPLOYEE_LEVELS))
        self.assertLessEqual({'Employee Onboarding', 'Leave Policy Assignment', 'Expense Claim', 'Shift Assignment', 'Training Feedback'}, set(rules.TYPES))
        self.assertNotIn('Job Requisition', rules.TYPES, 'about a post, not a person')


if __name__ == '__main__':
    unittest.main()
