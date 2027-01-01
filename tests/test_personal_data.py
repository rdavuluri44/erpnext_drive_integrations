"""No administrator sees personal data (owner, 27 December 2026; it replaces decisions 13 and 26 of 1 December): the roles
that open personal data are the owner's to give, nobody acts as somebody else, and an administrator's role opens none.

What only a real site shows (Frappe applying the rights to lists, forms, reports and files) is in the SOP
docs/sop/personal-data.md, "Checks on the test site".
"""
import datetime
import importlib
import json
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from owner_site import (A, B, C, OWNER, PERSON, Account, OwnerSite, Row, administrators, fake, owner_rules,  # noqa: E402
                        ownership)
from erpnext_drive_integrations.notifications import service as notifications  # noqa: E402
from erpnext_drive_integrations.custom_hr import (access, permissions, personal_data, personal_hooks,  # noqa: E402
                                                   personal_insights, personal_roles, personal_rules, presence)
from erpnext_drive_integrations.custom_hr import personal_rules as rules  # noqa: E402
from erpnext_drive_integrations.custom_hr import computer_changes, personal_told, presence, request_log  # noqa: E402
from erpnext_drive_integrations.custom_hr import personal_window as window  # noqa: E402
from erpnext_drive_integrations.admin_record import rules as record_rules  # noqa: E402
from owner_site import gates  # noqa: E402

HEAD, EXEC = 'HR Manager', 'HR User'
HR = 'hema@x'


ASKED = 'Anna asks to read one personal record. Open the request to see which one and why.'


REAL_CHECK = computer_changes.require_admin_computer     # the tests of one record put another in its place


class Roles(OwnerSite):
    def setUp(self):
        super().setUp()
        self.make_owner()

    def account(self, name=PERSON, **changes):
        doc = Account(self.world, name)
        for field, value in changes.items():
            doc.set(field, value)
        return doc

    def roles_of(self, name, *more):
        return [Row(role=r) for r in [*self.world.committed['User'][name]['roles'], *more]]

    def test_no_administrator_gives_a_role_that_opens_personal_data(self):
        for user in (A, OWNER, 'Administrator'):
            for role in (HEAD, EXEC, 'Interviewer'):
                self.act(user, 'qr')
                self.assertEqual(self.code(self.account(roles=self.roles_of(PERSON, role)).save), 'owner_phone_only', (user, role))
                self.act(user, 'qr')
                self.assertEqual(self.code(Account(self.world, 'second@x', {'enabled': 1, 'roles': [role]}).save), 'owner_phone_only',
                                 'a second account of their own')
                self.act(user, 'qr')
                self.assertEqual(self.code(self.world.event, 'Has Role', 'before_insert',
                                           Row(role=role, parenttype='User', parent=PERSON)), 'owner_phone_only')

    def test_nor_through_a_role_profile(self):
        self.world.profiles['HR'] = ['Employee', EXEC]
        self.act(A, 'qr')
        self.assertEqual(self.code(self.account(role_profiles=[Row(role_profile='HR')]).save), 'owner_phone_only')
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'User Role Profile', 'validate',
                                   Row(role_profile='HR', parent=PERSON, parenttype='User')), 'owner_phone_only')
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'Role Profile', 'validate', Row(
            name='Clerk', roles=[Row(role=HEAD)], is_new=lambda: True)), 'owner_phone_only')

    def test_an_administrator_gives_himself_no_role_that_opens_records(self):
        for role in (HEAD, EXEC, 'Field Attendance Approver', 'Field Supervisor'):
            self.act(A, 'qr')
            self.assertEqual(self.code(self.account(A, roles=self.roles_of(A, role)).save), 'owner_phone_only', role)
        self.act(A, 'qr')
        self.account(PERSON, roles=self.roles_of(PERSON, 'Field Supervisor')).save()   # daily work for others goes on

    def test_the_owner_gives_it_on_the_phone_and_it_counts(self):
        self.done(OWNER, personal_roles.set_role, PERSON, HEAD, 'add')
        self.assertIn(HEAD, self.roles(PERSON))
        self.act(OWNER)
        self.assertEqual(self.code(personal_roles.set_role, A, HEAD, 'add'), 'two_roles')   # an administrator is never the HR Head (27 December 2026)
        self.done(OWNER, personal_roles.set_role, A, EXEC, 'add')
        self.assertIn(EXEC, self.roles(A))
        self.assertEqual(self.state()['given'][A], [EXEC])
        self.act(A, 'qr')
        self.account(A, full_name='Anna New').save()
        self.world.commit()
        self.assertIn(EXEC, self.roles(A), 'given by the owner, so it stays')
        self.act(A)
        self.assertEqual(self.code(personal_roles.set_role, PERSON, EXEC, 'add'), 'owner_only')
        self.done(OWNER, personal_roles.set_role, A, EXEC, 'remove')
        self.assertNotIn(EXEC, self.roles(A))
        self.assertNotIn(A, self.state()['given'])

    def test_the_owner_gives_only_these_roles_here(self):
        self.act(OWNER)
        self.assertEqual(self.code(personal_roles.set_role, PERSON, 'System Manager', 'add'), 'role_not_allowed')
        self.act(OWNER)
        self.assertEqual(self.code(personal_roles.set_role, PERSON, personal_rules.OWNER_ROLE, 'add'), 'role_not_allowed')

    def test_an_administrator_takes_no_hr_head_away(self):
        self.done(OWNER, personal_roles.set_role, PERSON, HEAD, 'add')
        self.act(A, 'qr')
        self.assertEqual(self.code(self.account(roles=[Row(role='Employee')]).save), 'owner_phone_only')

    def test_an_old_holder_who_is_an_administrator_waits_for_the_owner(self):
        self.world.committed['User'][A]['roles'].append(HEAD)
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        with self.on_server():
            self.world.rollback()
            self.assertEqual(personal_roles.affected(), {A: [HEAD]})
            self.assertEqual(personal_roles.settle(), {A: [HEAD]})
            self.world.commit()
        self.assertNotIn(HEAD, self.roles(A))
        self.assertIn(HEAD, self.roles(PERSON), 'an HR Head who is no administrator is left alone')
        self.assertEqual(self.state()['waiting'], {}, 'nobody gives it back: an administrator is not the HR Head')
        with self.on_server():
            self.world.rollback()
            self.assertEqual(personal_roles.settle(), {}, 'once')
        self.act(OWNER)
        self.assertEqual(self.code(personal_roles.set_role, A, HEAD, 'add'), 'two_roles', 'an administrator is never the HR Head (27 December 2026)')
        with self.on_server():
            self.world.rollback()
            self.assertEqual(personal_roles.settle(), {}, 'and the next migrate leaves it')
        self.assertNotIn(HEAD, self.roles(A))

    def test_a_migrate_takes_a_role_and_nobody_is_told_of_an_attack(self):
        from erpnext_drive_integrations.custom_hr import owner_hooks
        self.world.committed['User'][A]['roles'] += [HEAD, EXEC]
        ours = [path.rpartition('.') for path in owner_hooks.after_migrate if path.rpartition('.')[2] in ('setup', 'settle', 'check')]
        self.assertEqual([each[2] for each in ours], ['setup', 'settle', 'check'])
        with self.on_server(), mock.patch.object(ownership, 'tampering') as alarm:
            self.world.rollback()
            for module, _, name in ours:
                getattr(importlib.import_module(module), name)()
            self.world.commit()
        alarm.assert_not_called()
        self.assertNotIn('notice_tampering', [n[1] for n in self.world.notices])
        self.assertEqual((set(self.roles(A)) & {HEAD, EXEC}, self.state()['waiting']), (set(), {A: [EXEC]}))

    def test_nothing_is_taken_from_the_owner(self):
        self.done(OWNER, administrators.add, OWNER)
        self.world.committed['User'][OWNER]['roles'].append(HEAD)
        with self.on_server():
            self.world.rollback()
            self.assertEqual(personal_roles.settle(), {})
            self.world.commit()
        self.assertIn(HEAD, self.roles(OWNER))
        self.assertEqual(self.state()['given'], {OWNER: [HEAD]})

    def test_a_profile_never_gives_it_back_to_an_administrator(self):
        self.world.profiles['Old'] = ['System Manager', HEAD]
        self.world.committed['User'][A]['role_profiles'] = ['Old']
        self.act(A, 'qr')
        self.account(A, full_name='Anna New').save()
        self.world.commit()
        self.assertNotIn(HEAD, self.roles(A))

    def test_an_hr_head_made_administrator_keeps_only_what_the_owner_gave(self):
        self.world.committed['User'][PERSON]['roles'].append(EXEC)
        self.done(OWNER, administrators.add, PERSON)
        self.assertNotIn(EXEC, self.roles(PERSON), 'given by nobody known: it waits')
        self.assertEqual(self.state()['waiting'], {PERSON: [EXEC]})
        self.done(OWNER, administrators.remove, PERSON)
        self.done(OWNER, personal_roles.set_role, PERSON, EXEC, 'add')
        self.done(OWNER, administrators.add, PERSON)
        self.assertIn(EXEC, self.roles(PERSON))

    def test_the_first_administrator_of_a_new_site_opens_nothing(self):
        for each in (A, B, C, OWNER):
            self.world.committed['User'][each]['roles'] = ['Employee']
        with self.on_server():
            self.world.rollback()
            self.world.committed['Owner Record'].clear()
            ownership._drop_mirror()
            ownership.setup()
            self.world.commit()
        self.act('Administrator', 'qr')
        Account(self.world, 'first@x', {'enabled': 1, 'roles': ['System Manager', HEAD, EXEC, 'Sales User']}).save()
        self.world.commit()
        self.assertEqual(sorted(self.roles('first@x')), ['Sales User', 'System Manager'])

    def test_a_restored_copy_starts_with_nothing_confirmed(self):
        self.world.committed['User'][A]['roles'].append(HEAD)
        fake.conf['cloud_test_copy'] = True
        self.addCleanup(fake.conf.pop, 'cloud_test_copy', None)
        with self.on_server():
            self.world.rollback()
            ownership.after_test_refresh()
            self.world.commit()
        self.assertNotIn(HEAD, self.roles(A))

    def test_the_hourly_look_sees_a_role_written_past_the_guards(self):
        self.world.committed['User'][A]['roles'].append(HEAD)
        with self.on_server():
            self.world.rollback()
            self.assertEqual(administrators.check(), [A])

    def test_every_role_that_reads_a_listed_type_is_found(self):
        self.world.rollback()
        found = personal_roles.opening_roles()
        self.assertLessEqual({HEAD, EXEC, 'Interviewer', 'Made Up'}, found)
        self.assertFalse(found & {'Employee', 'Leave Approver', 'System Manager', 'Stock Manager', 'All'})


class NobodyActsAsAnother(OwnerSite):
    def setUp(self):
        super().setUp()
        self.make_owner()

    def test_no_signed_in_person_takes_on_any_account(self):
        for user in (A, 'Administrator'):
            for whom in (PERSON, B, OWNER):
                self.act(user, 'qr')
                self.assertIn(self.code(administrators.refuse_login, types.SimpleNamespace(user=whom)),
                              ('owner_only', 'administrator_protected'), (user, whom))

    def test_no_key_password_or_sign_in_is_put_on_another_persons_account(self):
        for change in ({'api_key': 'x'}, {'api_secret': 'x'}, {'new_password': 'x'}, {'reset_password_key': 'x'},
                       {'social_logins': [Row(provider='authentik', userid='x')]}):
            self.act(A, 'qr')
            doc = Account(self.world, PERSON)
            for field, value in change.items():
                doc.set(field, value)
            self.assertEqual(self.code(doc.save), 'owner_only', change)
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'User Social Login', 'validate', Row(parent=PERSON, parenttype='User')), 'owner_only')
        self.act(A, 'qr')
        doc = Account(self.world, PERSON)
        doc.set('enabled', 0)
        doc.set('full_name', 'New Name')
        doc.save()   # the administrators' daily work stays
        self.act(PERSON, 'qr')
        doc = Account(self.world, PERSON)
        doc.set('full_name', 'My Name')
        doc.save()

    def test_an_hr_heads_account_is_the_owners(self):
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        for change in ({'email': 'x@x'}, {'username': 'x'}, {'user_type': 'Website User'}):
            self.act(A, 'qr')
            doc = Account(self.world, PERSON)
            for field, value in change.items():
                doc.set(field, value)
            self.assertEqual(self.code(doc.save), 'owner_only', change)
        self.act(A, 'qr')
        doc = Account(self.world, PERSON)
        doc.set('enabled', 0)
        doc.save()   # one who left is switched off at once
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'User Permission', 'validate', Row(user=PERSON, allow='Branch')), 'owner_only')


def readable_types(test):
    """Every record type can be read and has no fields: one that cannot be read is refused (`administrators._feeds`)."""
    patch = mock.patch.object(fake, 'get_meta', lambda *a, **k: types.SimpleNamespace(fields=[], get_field=lambda field: None), create=True)
    patch.start()
    test.addCleanup(patch.stop)


class RightsAndLevels(OwnerSite):
    def setUp(self):
        super().setUp()
        readable_types(self)
        self.make_owner()

    def refused(self, doctype, event, doc, **more):
        for user in (A, OWNER):
            self.act(user, 'qr')
            self.assertEqual(self.code(self.world.event, doctype, event, doc, **more), 'server_only', (doctype, event))

    def test_the_rights_on_personal_records_are_not_changed_from_a_screen(self):
        for doctype in ('Salary Slip', 'Employee', 'Employee Grievance', 'Leave Application', 'Field Face Enrolment'):
            self.refused('Custom DocPerm', 'validate', Row(parent=doctype, role='Sales User'))
            self.refused('Custom DocPerm', 'on_trash', Row(parent=doctype, role='Sales User'))
            self.refused('DocType', 'validate', Row(name=doctype))
        self.act(A, 'qr')
        self.world.event('Custom DocPerm', 'validate', Row(parent='Project', role='Sales User'))

    def test_no_field_is_taken_off_its_level(self):
        self.refused('Property Setter', 'validate', Row(doc_type='Employee', field_name='passport_number', property='permlevel', value='0'))
        self.refused('Property Setter', 'on_trash', Row(doc_type='Employee', field_name='bank_ac_no', property='permlevel', value='1'))
        self.refused('Property Setter', 'validate', Row(doc_type='Employee', field_name='department', property='fetch_from'))
        self.refused('Custom Field', 'validate', Row(dt='Employee', fieldname='x', fetch_from='employee.ctc'))
        self.refused('Custom Field', 'on_trash', Row(dt='Employee', fieldname='pan_number'))
        self.refused('Custom Role', 'validate', Row(report='Salary Register', ref_doctype='Salary Slip'))
        self.act(A, 'qr')
        self.world.event('Property Setter', 'validate', Row(doc_type='Employee', field_name='department', property='label'))
        self.world.event('Property Setter', 'validate', Row(doc_type='Task', field_name='subject', property='permlevel'))
        self.world.event('Custom Field', 'validate', Row(dt='Employee', fieldname='shirt_size'))

    def test_the_console_reads_nothing(self):
        for asked in ({'type': 'SQL', 'console': 'select 1'}, {'type': 'Python', 'console': 'x'}, {}):
            self.act(A, 'qr')
            fake.parse_json = json.loads
            self.assertEqual(self.code(administrators.console_execute, json.dumps(asked)), 'server_only')


# Record types of the business modules, as World.get_all answers them (it does not look at the module).
OPEN_TYPES = {each: {} for each in ('Project', 'Sales Invoice', 'Customer', 'Department', 'Employee Group', 'GL Entry', 'Activity Cost')}


class Rights:
    """Rows of rights and property setters, as Frappe's own functions change them."""

    def __init__(self):
        self.rows, self.number = {'DocPerm': {}, 'Custom DocPerm': {}, 'Property Setter': {}, 'Role': {}}, 0
        for role in (HEAD, 'HR User', 'System Manager'):
            self.rows['Role'][role] = {}

    def add(self, kind, **values):
        self.number += 1
        self.rows[kind][f'R{self.number}'] = dict(values)

    def get_all(self, kind, filters=None, fields=None, pluck=None, **_):
        found = [dict(row, name=name) for name, row in self.rows.get(kind, {}).items() if all(row.get(k) == v for k, v in (filters or {}).items())]
        return [row[pluck] for row in found] if pluck else found

    def exists(self, kind, where=None):
        if kind == 'DocType':
            return True
        if isinstance(where, str):
            return where in self.rows.get(kind, {})
        return bool(self.get_all(kind, where))

    def get_value(self, kind, where, field):
        return self.get_all(kind, where)[0][field]

    def set_value(self, kind, name, field, value=None, **_):
        self.rows[kind][name].update(field if isinstance(field, dict) else {field: value})

    def delete_doc(self, kind, name, **_):
        del self.rows[kind][name]

    def setup_custom_perms(self, doctype):
        if not self.get_all('Custom DocPerm', {'parent': doctype}):
            for row in self.get_all('DocPerm', {'parent': doctype}):
                self.add('Custom DocPerm', **{k: v for k, v in row.items() if k != 'name'})

    def add_permission(self, doctype, role, permlevel=0, ptype=None):
        self.setup_custom_perms(doctype)
        where = dict(parent=doctype, role=role, permlevel=permlevel, if_owner=0)
        if not self.get_all('Custom DocPerm', where):
            self.add('Custom DocPerm', **where, read=1)

    def update_permission_property(self, doctype, role, level, right, value=1, **_):
        for row in self.get_all('Custom DocPerm', dict(parent=doctype, role=role, permlevel=level, if_owner=0)):
            self.rows['Custom DocPerm'][row['name']][right] = value

    def effective(self):
        out = {}
        for doctype in {row['parent'] for kind in ('DocPerm', 'Custom DocPerm') for row in self.rows[kind].values()}:
            rows = self.get_all('Custom DocPerm', {'parent': doctype}) or self.get_all('DocPerm', {'parent': doctype})
            out[doctype] = sorted((row['role'], row['permlevel'], tuple(sorted(k for k, v in row.items() if v == 1 and k not in ('permlevel', 'if_owner'))))
                                  for row in rows)
        return out


class TheWayBack(OwnerSite):
    def test_an_older_release_finds_what_it_had(self):
        site = Rights()
        for doctype in (*personal_rules.TYPES, *personal_rules.WORK, 'Employee', 'User', 'Email Queue'):
            site.add('DocPerm', parent=doctype, role='System Manager', permlevel=0, if_owner=0, read=1, write=1, create=1, export=1)
            if doctype not in ('User', 'Email Queue'):
                site.add('DocPerm', parent=doctype, role=HEAD, permlevel=0, if_owner=0, read=1, write=1)
        site.add('DocPerm', parent='Employee', role='System Manager', permlevel=1, if_owner=0, read=1, write=1)
        site.add('DocPerm', parent='Employee', role=HEAD, permlevel=1, if_owner=0, read=1, write=1)
        before = site.effective()
        meta = types.SimpleNamespace(has_field=lambda f: True, is_submittable=1, allow_import=1, get_field=lambda f: types.SimpleNamespace(permlevel=0))
        setter = types.ModuleType('property_setter')
        setter.make_property_setter = lambda doctype, field, prop, value, *a, **k: site.add('Property Setter', doc_type=doctype, field_name=field, property=prop, value=value)
        names = {name: types.ModuleType(name) for name in ('frappe.custom', 'frappe.custom.doctype', 'frappe.custom.doctype.property_setter')}
        names['frappe.custom.doctype.property_setter.property_setter'] = setter

        def get_doc(values):
            return types.SimpleNamespace(insert=lambda **k: site.rows['Role'].update({values['role_name']: {}}))
        with mock.patch.dict(sys.modules, {**names, 'frappe.permissions': site}), mock.patch.object(personal_data, 'sync_owner', lambda: None), \
                mock.patch.multiple(fake, get_all=site.get_all, delete_doc=site.delete_doc, get_meta=lambda d: meta, clear_cache=lambda **k: None,
                                    get_doc=get_doc, db=site, create=True), \
                mock.patch.object(ownership, 'read', lambda: {'waiting': {A: [HEAD]}, 'open': {}}):
            with mock.patch.object(personal_data, '_show_nowhere', create=True):
                personal_data.setup()
            window.setup()
            self.assertNotIn(('System Manager', 0, ('create', 'export', 'read', 'write')), site.effective()['Salary Slip'])
            self.assertIn(('System Manager', 0, ('read',)), site.effective()['Employee'])
            self.assertNotEqual(site.effective(), before)
            self.act(A, 'qr')
            self.assertEqual(self.code(personal_data.way_back), 'server_only')
            with self.on_server():
                self.assertEqual(personal_data.way_back(), {A: [HEAD]})
        self.assertEqual(site.effective(), before)
        self.assertEqual({row['field_name'] for row in site.rows['Property Setter'].values()} & set(personal_rules.EMPLOYEE_PERSONAL_FIELDS), set())

    def test_nobody_else_keeps_a_right_on_the_pay_level(self):
        """Yearly pay and bank details: the HR Head, the owner's role and the window for pay, whatever was there before."""
        site, window_role = Rights(), window.ROLES['pay']
        for role in (HEAD, personal_rules.OWNER_ROLE, window_role, EXEC, 'Employee', 'A role of a later version'):
            site.add('Custom DocPerm', parent='Employee', role=role, permlevel=personal_rules.PAY_LEVEL, if_owner=0, read=1, write=1)
        for role, level in ((EXEC, 0), ('Employee', 0), (EXEC, personal_rules.PERSONAL_LEVEL)):
            site.add('Custom DocPerm', parent='Employee', role=role, permlevel=level, if_owner=0, read=1)
        site.add('Custom DocPerm', parent='Task', role='Employee', permlevel=1, if_owner=0, read=1)
        with mock.patch.multiple(fake, get_all=site.get_all, delete_doc=site.delete_doc, create=True):
            personal_data._pay_level_closed()
        left = site.effective()['Employee']
        self.assertEqual({role for role, level, _ in left if level == personal_rules.PAY_LEVEL}, {HEAD, personal_rules.OWNER_ROLE, window_role})
        self.assertEqual(len(left), 6)
        self.assertEqual(len(site.effective()['Task']), 1)

    def test_the_role_all_reads_the_leave_ledger(self):
        site = Rights()
        for role in ('All', EXEC):
            site.add('Custom DocPerm', parent='Leave Ledger Entry', role=role, permlevel=0, if_owner=1, read=1, report=1, write=1, create=1, submit=1, delete=1,
                     **{'cancel': 1, 'amend': 1, 'import': 1})
        with mock.patch.multiple(fake, get_all=site.get_all, clear_cache=lambda **k: None, create=True), mock.patch.object(fake.db, 'set_value', site.set_value):
            personal_data._reads_only('Leave Ledger Entry', 'All')
        self.assertEqual(site.effective()['Leave Ledger Entry'],
                         [('All', 0, ('read', 'report')), (EXEC, 0, ('amend', 'cancel', 'create', 'delete', 'import', 'read', 'report', 'submit', 'write'))])

    def test_before_a_migrate_the_pay_level_stands_and_frappe_hrs_own_step_is_noted(self):
        import types
        step, done, steps = personal_data.OUR_OWN_STEP, [], []
        lines = ['hrms.patches.v16_0.another', step, step + ' #01-01-2027', step + '_more']

        def note(values):
            return types.SimpleNamespace(insert=lambda ignore_permissions: done.append(values))

        def exists(doctype, filters=None):
            return doctype == 'DocType' or any(row['patch'] == filters['patch'] for row in done)
        handler = types.ModuleType('frappe.modules.patch_handler')
        handler.get_patches_from_app = lambda app: {'hrms': lines}[app]
        installed = ['frappe', 'erpnext']
        with mock.patch.dict(sys.modules, {'frappe.modules': types.ModuleType('frappe.modules'), 'frappe.modules.patch_handler': handler}), \
                mock.patch.multiple(fake, get_installed_apps=lambda: installed, get_doc=note, clear_cache=lambda **k: None, create=True), \
                mock.patch.object(fake.db, 'exists', exists), \
                mock.patch.object(personal_data, '_levels', lambda *a: steps.append(a)), \
                mock.patch.object(personal_data, '_pay_level_closed', lambda: steps.append('closed')):
            personal_data.pay_level_first()
            self.assertEqual((steps, done), ([], []), 'nothing to do without Frappe HR')
            installed.append('hrms')
            personal_data.pay_level_first()
            personal_data.pay_level_first()
        self.assertEqual(steps, [('Employee', {'ctc': personal_rules.PAY_LEVEL}), 'closed'] * 2)
        self.assertEqual(done, [{'doctype': 'Patch Log', 'patch': line} for line in lines[1:3]], 'the whole line, each once')
        from erpnext_drive_integrations.custom_hr import personal_hooks
        for when in (personal_hooks.before_migrate, personal_hooks.after_install):
            self.assertEqual(when, 'erpnext_drive_integrations.custom_hr.personal_data.pay_level_first')

    def test_not_while_a_window_is_open(self):
        with self.on_server(), mock.patch.object(ownership, 'read', lambda: {'open': {'C': {'user': A}}}):
            self.assertEqual(self.code(personal_data.way_back), 'window_open_already')


class TheFirstDay(OwnerSite):
    def test_the_owner_may_link_where_erpnext_gives_an_administrator_no_right(self):
        """ERPNext's Employee has no row of System Manager: only what `setup` gives counts."""
        given = []
        with mock.patch.multiple(personal_data, _role=lambda: None, _levels=lambda *a: None, _to_the_owner=lambda *a: None, sync_owner=lambda: None,
                                 _right=lambda *a: given.append(a)), \
                mock.patch.object(fake, 'clear_cache', lambda **k: None, create=True):
            with mock.patch.object(personal_data, '_show_nowhere', create=True):
                personal_data.setup()
        self.assertIn(('Employee', personal_rules.OWNER_ROLE, 0, ('read', 'write')), given)
        self.assertIn(('Employee', 'System Manager', 0, ('read',)), given)

    def test_the_owners_link_counts(self):
        from erpnext_drive_integrations.custom_hr import hr_writes, presence
        self.make_owner()
        stored = {'user_id': '', hr_writes.STAMP: None, hr_writes.STAMPED_BY: None}

        def link(actor, user):
            self.act(actor, 'qr')
            doc = Row(stored, name='EMP-H', user_id=user, is_new=lambda: False, get_doc_before_save=lambda: Row(stored))
            doc.set = lambda key, value: doc.__setitem__(key, value)
            administrators.guard_employee(doc)
            hr_writes.stamp_link(doc)
            return doc
        real = fake.db.get_value
        with mock.patch.object(presence, 'setting', lambda key: []):
            for administrator in (False, True):
                self.world.committed['User'][OWNER]['roles'] = ['System Manager'] if administrator else ['HR User']
                self.world.rollback()
                doc = link(OWNER, PERSON)
                with mock.patch.object(fake.db, 'get_value', lambda kind, *a, **k: doc if kind == 'Employee' else real(kind, *a, **k)):
                    self.assertTrue(hr_writes.link_counts('EMP-H', PERSON), administrator)
                    self.assertFalse(hr_writes.link_counts('EMP-H', OWNER), 'nobody links themselves')
            self.assertFalse(hr_writes.trusted_linker(A), 'no administrator')
            self.assertEqual(self.code(link, A, PERSON), 'owner_only')
            with self.on_server():
                self.assertEqual(link('Administrator', PERSON)[hr_writes.STAMPED_BY], 'Administrator')
            with mock.patch.object(ownership, 'read', lambda: ownership.UNREADABLE):
                self.assertFalse(hr_writes.trusted_linker(OWNER), 'who the owner is, is not known')


class Insights(OwnerSite):
    """The queries Insights sends itself, past the rights on records."""
    PERSONAL = ('SELECT `t0`.`net_pay` FROM `tabSalary Slip` AS `t0`', 'select date_of_birth from tabEmployee e',
                'select e.* from `tabEmployee` e', 'handler tabEmployee read first', 'select * from `TABLEAVE APPLICATION`',
                'select face_score from `tabField Attendance Entry`', 'select data from tabVersion',
                "prepare s from concat('select * from tab', 'Salary Slip')", 'execute s')
    OPEN = ('select count(*) from `tabEmployee`', 'SELECT `t0`.`department` FROM `tabEmployee` AS `t0`', 'select * from `tabProject`',
            'select grand_total * 2 from `tabSales Invoice`')

    def setUp(self):
        super().setUp()
        self.make_owner()
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        self.world.committed['DocType'] = OPEN_TYPES
        self.world.rollback()
        self.sent = sent = []

        class Connection:
            def query(self, text):
                sent.append(text)

        class Source:
            name, is_site_db = 'Site DB', 1

            def _get_ibis_backend(self):
                return self.made

        class Extended(administrators.InsightsSource, Source):
            made = types.SimpleNamespace(con=Connection(), db_identity='db')
        self.source = Extended

    def tearDown(self):
        for name in ('personal_caller', 'insights_permission_user', 'job'):
            if hasattr(fake.local, name):
                delattr(fake.local, name)
        super().tearDown()

    def ask(self, query):
        return self.source()._get_ibis_backend().con.query(query)

    def test_what_counts_as_personal(self):
        for text in self.PERSONAL:
            self.assertTrue(personal_rules.reads_personal(text), text)
        for text in self.OPEN:
            self.assertFalse(personal_rules.reads_personal(text), text)

    def test_no_administrator_queries_a_personal_table(self):
        for user in (A, 'Administrator'):
            for query in self.PERSONAL:
                self.act(user, 'qr', app=False)
                self.assertEqual(self.code(self.ask, query), 'server_only', (user, query))
        self.assertEqual(self.sent, [])
        self.act(A, 'qr', app=False)
        for query in self.OPEN:
            self.ask(query)
        self.assertEqual(len(self.sent), len(self.OPEN))

    def test_only_the_tables_on_the_list(self):
        for query in ('select amount from `tabSalary Detail`', 'select * from `tabPayroll Employee Detail`', 'select iban from `tabBank Account`',
                      'select debit from `tabGL Entry`', 'select birth_date from tabUser', 'select content from tabCommunication',
                      'select file_url from tabFile', 'select costing_rate from `tabActivity Cost`', 'select value from tabSingles',
                      'select content from __global_search', 'select x from "tabNew Type Of An Upgrade"', 'select User from mysql.user',
                      'select 1 from `tabProject` p join `tabLeave Adjustment` l', 'select bio from tabEmployee e, `tabProject`'):
            self.act(A, 'qr', app=False)
            self.assertEqual(self.code(self.ask, query), 'server_only', query)
        for query in ('select * from tabUser', 'select pas\u017fport_number from tabEmployee', 'select x from `tab\u017falary Slip`', 'select u.* from `tabUser` u', 'select name from `tabEmployee Group`'):
            self.act(A, 'qr', app=False)
            self.assertEqual(self.code(self.ask, query), 'server_only', query)
        self.act(A, 'qr', app=False)
        self.ask('select tabular, table_no as tablet from tabProject where x = "a"')
        self.ask('select count(*) from tabUser')
        self.world.committed['User'][C]['roles'] = ['Accounts User']
        self.act(C, 'qr', app=False)
        self.ask('select debit from `tabGL Entry`')
        self.assertEqual(self.code(self.ask, 'select amount from `tabSalary Detail`'), 'server_only')

    def test_the_hr_heads_own_reports_go_on(self):
        self.act(PERSON, 'qr', app=False)
        for query in self.PERSONAL:
            self.ask(query)
        self.assertEqual(len(self.sent), len(self.PERSONAL))

    def test_not_as_the_owner_of_a_chart_and_not_in_a_job(self):
        self.act(A, 'qr', app=False)
        personal_insights.remember_caller()
        fake.local.insights_permission_user = PERSON
        self.assertEqual(self.code(self.ask, self.PERSONAL[0]), 'server_only')
        fake.session.user = PERSON      # Insights runs a script as the chart's owner
        self.assertEqual(self.code(self.ask, self.PERSONAL[0]), 'server_only')
        fake.local.insights_permission_user = None
        self.act(PERSON, 'qr', app=False)
        personal_insights.remember_caller()
        fake.local.job = object()       # an alert by mail, an import into the data store
        self.assertEqual(self.code(self.ask, self.PERSONAL[0]), 'server_only')

    def test_a_kept_answer_of_the_hr_head_is_nobody_elses(self):
        names = []
        for user in (PERSON, A):
            self.source.made = types.SimpleNamespace(con=types.SimpleNamespace(query=lambda text: None), db_identity='db')
            self.act(user, 'qr', app=False)
            names.append(self.source()._get_ibis_backend().db_identity)
        self.assertEqual(len(set(names)), 2)

    def test_copies_in_the_data_store_are_found(self):
        for name in ('tabsalary_slip', 'public.tabSalary Slip', 'tabemployee', 'tabversion', 'tabsalary_detail', 'tabbank_account',
                     'tabgl_entry', 'tabfile'):
            self.assertTrue(personal_rules.is_personal_table(name), name)
        for name in ('tabproject', 'tabemployee_group', 'tabsales_invoice'):
            self.assertFalse(personal_rules.is_personal_table(name), name)

    def test_the_copies_are_deleted_and_not_made_again(self):
        dropped, sql = [], types.SimpleNamespace(fetchall=lambda: [('site', 'tabsalary_slip'), ('site', 'tabproject'),
                                                                   ('site', 'ibis_duckdb_table_x'), ('site', 'ibis_duckdb_table_y')])
        db = types.SimpleNamespace(raw_sql=lambda text: sql, drop_table=lambda table, **where: dropped.append(table))

        class Open:
            def __enter__(self):
                return db

            def __exit__(self, *_):
                return False
        package = types.ModuleType('insights')
        package.warehouse = types.SimpleNamespace(get_write_connection=Open)
        store = types.SimpleNamespace(get_column_names=lambda db, schema, table: {'name', 'employee'} if table.endswith('x') else {'name'})
        inner = types.ModuleType('insights.insights.doctype.insights_data_source_v3')
        inner.data_warehouse = store
        kept = mock.Mock()
        with mock.patch.dict(sys.modules, {'insights': package, 'insights.insights': types.ModuleType('i'),
                                           'insights.insights.doctype': types.ModuleType('d'),
                                           'insights.insights.doctype.insights_data_source_v3': inner}), \
                mock.patch.object(fake, 'get_installed_apps', lambda: ['insights'], create=True), \
                mock.patch.object(fake, 'cache', kept, create=True), \
                mock.patch.object(fake, 'get_all', lambda *_, **__: [('T1', 'tabSalary Slip'), ('T2', 'tabProject')]), \
                mock.patch.object(fake.db, 'set_value', kept.set_value, create=True):
            personal_insights.clear_copies()
        self.assertEqual(dropped, ['ibis_duckdb_table_x', 'tabsalary_slip'])
        kept.delete_keys.assert_called_once_with('insights:query_results')
        kept.set_value.assert_called_once_with('Insights Table v3', 'T1', 'stored', 0, update_modified=False)

    def test_a_query_report_reads_no_personal_table(self):
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'Report', 'validate', Row(query=self.PERSONAL[0])), 'server_only')


class Records(OwnerSite):
    """Who sees the records themselves, their copies and their papers."""
    def setUp(self):
        super().setUp()
        self.make_owner()
        self.done(OWNER, administrators.add, OWNER)
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        self.world.rollback()
        self.own = {A: ['EMP-A']}
        patch = mock.patch.object(personal_data, 'own_employees', lambda user: self.own.get(user, []))
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_owner_keeps_what_they_saw_and_no_administrator_does(self):
        self.assertTrue(access.sees_people(OWNER))
        self.assertFalse(access.sees_people(A))
        self.assertTrue(personal_data.sees_all(PERSON))
        self.assertFalse(personal_data.sees_all(A))
        self.assertTrue(personal_data.may_see('EMP-A', A), 'their own')
        self.assertFalse(personal_data.may_see('EMP-1', A))

    def test_an_owner_who_is_no_administrator_saw_nothing_before_either(self):
        self.done(OWNER, administrators.remove, OWNER)
        self.assertFalse(access.sees_people(OWNER))

    def test_copies_of_personal_records(self):
        for doctype, field in personal_data.KEPT.items():
            if not field:
                continue
            for about, seen in (('Salary Slip', False), ('Employee', False), ('Biometric Consent', False), ('Project', True)):
                self.assertIs(bool(personal_data.kept_permission(Row({'doctype': doctype, field: about}), 'read', A)), seen, (doctype, about))
                self.assertIs(bool(personal_data.kept_permission(Row({'doctype': doctype, field: about}), 'read', PERSON)),
                              doctype != 'Email Queue' or not seen, 'the HR Head; in the mail queue only what is personal')
            self.assertIn("'Salary Slip'", personal_data.kept_query(A, doctype))
            self.assertEqual(personal_data.kept_query(PERSON, doctype) == '', doctype != 'Email Queue')
        self.assertIn('ref_doctype', personal_data.kept_query(A, 'Prepared Report'))
        self.assertTrue(personal_data.kept_permission(Row(doctype='Comment', reference_doctype='Leave Application', owner='x@x'), 'read', 'worker@x'),
                        'whoever may open the record goes by Frappe\'s own rule')

    def test_the_papers_of_an_employee(self):
        paper = Row(doctype='File', attached_to_doctype='Employee', attached_to_name='EMP-1', owner='hr@x', file_url='/private/files/id.pdf')
        with mock.patch.object(fake.db, 'get_value', lambda *a, **k: '/files/photo.jpg', create=True):
            self.assertFalse(personal_data.may_open_file(paper, A))
            self.assertFalse(personal_data.may_open_file(Row(paper, owner=A), A), 'nor one an administrator put there')
            self.assertTrue(personal_data.may_open_file(Row(paper, attached_to_name='EMP-A'), A))
            self.assertTrue(personal_data.may_open_file(paper, PERSON))
            self.assertTrue(personal_data.may_open_file(Row(paper, file_url='/files/photo.jpg'), A), 'the photo stands on the record')
            self.assertTrue(personal_data.may_open_file(Row(paper, attached_to_doctype='Project'), A))

            class Theirs:
                def is_downloadable(self):
                    return True
            file = type('File', (personal_data.FileGuard, Theirs), dict(get=lambda s, k: paper.get(k)))()
            self.act(A)
            self.assertFalse(file.is_downloadable())
        self.assertIn("'Employee'", personal_data.file_query(A))

    def test_nothing_sends_personal_records_out(self):
        for kind, field in personal_data.SENDS.items():
            self.act(A, 'qr')
            self.assertEqual(self.code(personal_data.guard_about, Row({'doctype': kind, field: 'Salary Slip'})), 'server_only', kind)
            self.act(A, 'qr')
            personal_data.guard_about(Row({'doctype': kind, field: 'Project'}))
        self.act(A, 'qr')
        self.assertEqual(self.code(personal_data.guard_script, Row(doctype='Client Script', dt='Task')), 'server_only')

    def test_faces_pictures_and_places(self):
        entry = Row(doctype='Field Attendance Entry', name='E', site='S', state='Submitted', captured_by='x@x', responsible_supervisor='x@x')
        with mock.patch.object(access, 'member_site_ids', lambda user, role=None: []), \
                mock.patch.object(access, 'supervised_users', lambda site, user: []):
            self.assertFalse(access.entry_access(entry, A))
            self.assertTrue(access.entry_access(entry, OWNER))
        self.assertEqual(permissions.record_query(A), '1=0')
        self.assertEqual(permissions.record_query(OWNER), '')
        self.assertFalse(permissions.record_permission(Row(), 'read', A))
        self.assertTrue(permissions.record_permission(Row(), 'read', PERSON))

    def test_away_day_incidents_and_requests_to_register_a_face_again(self):
        for doctype in ('Presence Incident', 'Field Face Reregistration'):
            self.assertEqual(personal_hooks.joined_query_conditions[doctype], personal_hooks.P + 'record_query', doctype)
            self.assertEqual(personal_hooks.joined_has_permission[doctype], personal_hooks.P + 'record_permission', doctype)
            self.assertIn(doctype, personal_rules.RIGHTS, 'and no administrator gives himself the right')
        kept = json.loads((Path(personal_hooks.__file__).parent / 'doctype/presence_incident/presence_incident.json').read_text(encoding='utf-8'))
        self.assertEqual([row['role'] for row in kept['permissions']], ['HR Manager', 'HR User'])

    def test_the_lists_agree(self):
        self.assertEqual(set(personal_hooks.KEPT), set(personal_data.KEPT))
        self.assertLessEqual(set(personal_hooks.FACES), set(personal_rules.FACE_TYPES))
        from erpnext_drive_integrations.custom_hr import pay_privacy
        self.assertEqual(personal_rules.PAY_OF_A_PERSON, pay_privacy.PAY_DOCTYPES)
        self.assertLessEqual(set(pay_privacy.EMPLOYEE_PAY_FIELDS), set(personal_rules.EMPLOYEE_PAY_FIELDS))


class AStoredChoice(unittest.TestCase):
    def test_the_administrators_role_leaves_the_face_reports_setting(self):
        from erpnext_drive_integrations.custom_hr import app_settings
        from erpnext_drive_integrations.custom_hr.patches import face_reports_without_administrators as patch
        for stored, wanted in (('HR Manager\nSystem Manager', ['HR Manager']), ('System Manager', ['HR Manager']), ('HR Manager', []), (None, [])):
            saved = []
            with mock.patch.object(app_settings, '_stored', lambda stored=stored: ({'face_report_roles': stored}, None)), \
                    mock.patch.object(fake.db, 'set_single_value', lambda *a: saved.append(a[2]), create=True):
                patch.execute()
            self.assertEqual(saved, wanted, stored)


class TheBuiltInAccount(OwnerSite):
    """Once an owner exists, nobody uses the built-in Administrator over the web (owner, 25 and 27 December 2026)."""
    def setUp(self):
        super().setUp()
        self.jobs, kept = [], set()

        def once(key, value, ex=None, nx=None):
            return not (key in kept or kept.add(key))
        cache = types.SimpleNamespace(set=once, make_key=lambda key: key, get_value=lambda *a, **k: None, set_value=lambda *a, **k: None,
                                      delete_value=lambda *a, **k: None, hget=lambda *a, **k: None, hdel=lambda *a, **k: None)
        self.headers = {}
        for patch in (mock.patch.object(fake, 'cache', cache, create=True),
                      mock.patch.object(fake, 'enqueue', lambda method, **values: self.jobs.append((method, values)), create=True),
                      mock.patch.object(fake, 'get_request_header', lambda key, default=None: self.headers.get(key, default), create=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, user):
        self.act(user, 'qr', app=False)

    def log_in(self, user='Administrator', before='Guest'):
        """Frappe runs on_login for a password, a reset link, a mailed link, another sign-in service and "Impersonate"."""
        self.ask(before)
        return self.code(administrators.refuse_login, types.SimpleNamespace(user=user))

    def test_no_sign_in(self):
        self.make_owner()
        for before in ('Guest', 'Administrator', PERSON, A, OWNER):
            for name in ('Administrator', 'administrator'):
                self.assertEqual(self.log_in(name, before), 'server_only', (name, before))

    def test_not_even_with_the_sign_in_services_own_proof(self):
        self.make_owner()
        fake.flags['cloud_oidc_claims'] = {'sub': 'x'}
        self.addCleanup(fake.flags.pop, 'cloud_oidc_claims', None)
        self.assertEqual(self.log_in(), 'server_only')

    def test_no_request_with_a_key_a_token_or_an_old_session(self):
        self.make_owner()
        for headers in ({}, {'Authorization': 'token a:b'}, {'Authorization': 'Basic YTpi'}, {'Authorization': 'Bearer x'}):
            self.headers = headers
            self.ask('Administrator')
            self.assertEqual(self.code(administrators.check_request), 'server_only', headers)

    def test_the_browser_is_signed_out(self):
        """Frappe clears the cookies for exactly this class, so the person can sign in as themselves."""
        self.make_owner()
        self.ask('Administrator')
        with self.assertRaises(fake.AuthenticationError) as caught:
            administrators.check_request()
        self.assertIs(type(caught.exception), fake.AuthenticationError)

    def test_the_wizard_works_until_there_is_an_owner(self):
        self.ask('Administrator')
        administrators.check_request()
        administrators.refuse_login(types.SimpleNamespace(user='Administrator'))
        self.make_owner()
        self.ask('Administrator')
        self.assertEqual(self.code(administrators.check_request), 'server_only')

    def test_a_record_that_cannot_be_read_opens_nothing(self):
        with mock.patch.object(ownership, 'read', lambda: ownership.UNREADABLE):
            self.ask('Administrator')
            self.assertEqual(self.code(administrators.check_request), 'server_only')
            self.assertEqual(self.log_in(), 'server_only')

    def test_an_owner_of_the_site_config_counts_and_the_account_is_never_the_owner(self):
        with mock.patch.dict(fake.conf, {access.OWNERS_KEY: [{'user': 'Administrator', 'sub': 's'}]}):
            self.assertFalse(ownership.is_owner_account('Administrator'))
            self.assertEqual(ownership.users(), [])
        with mock.patch.dict(fake.conf, {access.OWNERS_KEY: [{'user': OWNER, 'sub': 's'}]}):
            self.ask('Administrator')
            self.assertEqual(self.code(administrators.check_request), 'server_only')

    def test_the_server_and_its_jobs_go_on(self):
        self.make_owner()
        with self.on_server():
            fake.session.user = 'Administrator'
            administrators.check_request()
            fake.local.job = {'method': 'a nightly job'}
            administrators.check_request()
            administrators.refuse_login(types.SimpleNamespace(user='Administrator'))
            fake.local.job = None

    def test_the_owner_hears_at_once_and_is_not_flooded(self):
        self.make_owner()
        for _ in range(5):
            self.ask('Administrator')
            self.code(administrators.check_request)
        self.log_in()
        self.assertEqual([values['way'] for _method, values in self.jobs], ['an open session', 'a sign-in'])
        self.assertIs(self.jobs[0][1]['enqueue_after_commit'], False, 'the refusal undoes the request')
        told = []
        with mock.patch.object(ownership, 'tell', lambda people, code, **_: told.append((people, code))):
            administrators.tell_built_in('a sign-in', '203.0.113.7')
        self.assertEqual(told, [([OWNER], 'notice_tampering')])
        self.assertIn('203.0.113.7', self.world.alerts[-1][3])

    def test_every_attempt_goes_to_the_record(self):
        self.make_owner()
        lines, record = [], types.ModuleType('erpnext_drive_integrations.admin_record')
        record.service = types.SimpleNamespace(note=lambda *a, **k: lines.append((a, k)))
        with mock.patch.dict(sys.modules, {record.__name__: record}):
            for _ in range(2):
                self.ask('Administrator')
                self.code(administrators.check_request)
        self.assertEqual(len(lines), 2)
        self.assertEqual((lines[0][0][0], lines[0][1]['user']), ('refused', 'Administrator'))

    def test_a_queue_that_is_down_opens_nothing(self):
        self.make_owner()
        with mock.patch.object(fake, 'enqueue', side_effect=OSError()), \
                mock.patch.object(fake, 'logger', lambda *_: types.SimpleNamespace(error=lambda *_: None), create=True):
            self.ask('Administrator')
            self.assertEqual(self.code(administrators.check_request), 'server_only')


CHECK = 'The window for Anna is closed. Please open ten people and check what came in.'


class Windows(OwnerSite):
    """A single case and the window (owner, 27 December 2026; personal_window.py)."""
    WHY = 'Payslip shows the wrong bank'

    def setUp(self):
        super().setUp()
        self.numbers = {'personal_case_minutes': 60, 'personal_window_days': 7, 'personal_window_most_days': 14, 'mailbox_hold_days': 14}
        before = presence.setting
        self.pushed = []
        for patch in (mock.patch.object(presence, 'setting', side_effect=lambda key: self.numbers[key] if key in self.numbers else before(key)),
                      mock.patch.object(window, '_note', side_effect=lambda *a, **k: self.pushed.append((a, k))),
                      mock.patch.object(computer_changes, 'require_admin_computer', lambda **_: (fake.session.user, {})),
                      mock.patch.object(fake, 'get_meta', self.meta, create=True), *self.phones()):
            patch.start()
            self.addCleanup(patch.stop)
        self.world.committed['Salary Slip'] = {'SLIP-1': {'employee': 'EMP-1', 'employee_name': 'Some One', 'net_pay': 5, 'secret': 'x'},
                                               'SLIP-2': {'employee': 'EMP-2', 'net_pay': 6},
                                               'SLIP-H': {'employee': f'EMP-{HR}', 'net_pay': 7}}
        self.make_head(HR)
        self.signin_people()
        fake.conf[window.ANSWERED] = 1
        self.addCleanup(fake.conf.pop, window.ANSWERED, None)
        self.world.committed['Personal Data Case'] = {}
        self.make_owner()

    def handed_over(self, days):
        """The set-up ended that many days ago."""
        with ownership.change() as state:
            state['handed'] = state['owner']['since'] = (ownership.now() - datetime.timedelta(days=days)).isoformat()
        self.world.commit()

    def phones(self):
        """The notification service: `ringing` is {case: the people whose phone shows its alert}, `rang` every call of it."""
        self.ringing, self.rang = {}, []

        def notify(users, kind, doctype, name, **more):
            new = {u for u in users if u != fake.session.user} - self.ringing.setdefault(name, set())
            self.ringing[name] |= new
            self.rang += [(user, kind, doctype, name, more) for user in sorted(new)]

        def close_others(doctype, name, keep):
            self.ringing[name] = self.ringing.get(name, set()) & set(keep)
        return [mock.patch.object(notifications, 'notify', notify), mock.patch.object(notifications, 'close_others', close_others),
                mock.patch.object(notifications, 'resolve', lambda doctype, name: self.ringing.pop(name, None))]

    HIRING = {'Job Applicant': [('email_id', 'Data', 'Email'), ('phone_number', 'Data', 'Phone')],
              'Employee Referral': [('email', 'Data', 'Email'), ('referrer', 'Link', 'Employee')],
              'Job Offer': [('job_applicant', 'Link', 'Job Applicant'), ('applicant_email', 'Data', 'Email'), ('reports_to', 'Link', 'Employee')],
              'Interview': [('job_applicant', 'Link', 'Job Applicant')],
              'Interview Feedback': [('interview', 'Link', 'Interview'), ('interviewer', 'Link', 'User')]}

    def meta(self, doctype):
        if doctype in self.HIRING:
            return types.SimpleNamespace(fields=[Row(fieldname=n, label=n, fieldtype=t, options=o) for n, t, o in self.HIRING[doctype]],
                                         has_field=lambda name: name in {f[0] for f in self.HIRING[doctype]})
        if doctype == 'Employee':
            return types.SimpleNamespace(fields=[], has_field=lambda name: name == 'job_applicant')
        fields = [Row(fieldname='employee', label='Employee', fieldtype='Link', options='Employee'),
                  Row(fieldname='employees', label='Employees', fieldtype='Table', options='Payroll Employee Detail'),
                  Row(fieldname='party_type', label='Party type', fieldtype='Link', options='DocType'),
                  Row(fieldname='party', label='Party', fieldtype='Dynamic Link', options='party_type'),
                  Row(fieldname='employee_name', label='Name', fieldtype='Data'), Row(fieldname='net_pay', label='Net pay', fieldtype='Currency'),
                  Row(fieldname='secret', label='Secret', fieldtype='Password')]
        return types.SimpleNamespace(fields=fields, has_field=lambda name: name in {f.fieldname for f in fields})

    def asked(self, by=A, kind='Salary Slip', name='SLIP-1'):
        # Some tests open several cases of one record at a time, in place of several records: what is open refuses no question here.
        with mock.patch.object(window, '_entries', lambda *a, **k: {}):
            return self.done(by, window.ask, kind, name, self.WHY)['case']

    def later(self, **time):
        patch = mock.patch.object(gates, 'NOW', [gates.NOW[0] + datetime.timedelta(**time)])
        patch.start()
        self.addCleanup(patch.stop)

    def roles(self, user=A):
        return set(self.world.committed['User'][user]['roles'])

    def opened(self, kinds='pay', days=None, user=A):
        return self.done(OWNER, window.open_window, user, kinds, days, 'We move the old data in')['case']

    # ---------- the single case ----------
    def test_one_record_for_one_hour_for_one_person(self):
        case = self.asked()
        self.act(A)
        self.assertEqual(self.code(window.read, case), 'case_closed', 'not before the HR Head said yes')
        self.done(HR, window.decide, case, True)
        self.act(A, 'qr')
        found = window.read(case)
        self.assertEqual((found['record_name'], [f['value'] for f in found['fields']]), ('SLIP-1', ['EMP-1', 'Some One', '5']), 'never a password')
        self.assertEqual(self.pushed[-1][0][:4], ('open', 'Salary Slip', 'SLIP-1', case))
        self.assertFalse(window.live(A), 'a case opens nothing else')
        self.assertEqual(self.roles(), {'System Manager'})
        self.act(B, 'qr')
        self.assertEqual(self.code(window.read, case), 'case_closed', 'nobody else')
        self.later(minutes=61)
        self.act(A, 'qr')
        self.assertEqual(self.code(window.read, case), 'case_closed', 'an hour later')

    def test_only_the_hr_head_with_a_signature_answers(self):
        case = self.asked()
        self.assertEqual([n for n in self.world.notices if n[1] == ASKED or n[1].startswith('notice_case')], [(HR, ASKED)], 'the owner is not asked')
        for user in (A, B, PERSON, OWNER):
            self.act(user)
            self.assertEqual(self.code(window.decide, case, True), 'hr_head_only', user)
        self.act(HR, 'qr', app=False)
        self.assertEqual(self.code(window.decide, case, True), 'phone_only')
        before = len(self.signatures)
        self.done(HR, window.decide, case, False)
        self.assertEqual(self.signatures[before:], [HR])
        self.act(HR)
        self.assertEqual(self.code(window.decide, case, True), 'case_closed', 'answered once')

    def test_an_opened_record_is_told_to_who_asked_and_not_to_the_owner(self):
        case = self.asked()
        self.world.notices.clear()
        self.done(HR, window.decide, case, True)
        self.assertEqual(self.world.notices, [(A, 'You can read the record now, for 60 minutes.')])

    def test_the_owner_answers_for_a_record_of_an_hr_head(self):
        other = self.make_head('hana@x')
        self.world.committed['Payroll Entry'] = {'PAY-1': {'employees': [Row(doctype='Payroll Employee Detail', employee='EMP-1'),
                                                                        Row(doctype='Payroll Employee Detail', employee=f'EMP-{HR}')]}}
        self.world.committed['Expense Claim'] = {'EXP-1': {'party_type': 'Employee', 'party': f'EMP-{HR}'},
                                                 'EXP-2': {'party_type': 'Supplier', 'party': f'EMP-{HR}'}}
        for about in (('Salary Slip', 'SLIP-H'), ('Employee', f'EMP-{HR}'), ('Payroll Entry', 'PAY-1'), ('Expense Claim', 'EXP-1')):
            self.world.notices.clear()
            case = self.done(A, window.ask, *about, self.WHY)['case']
            self.assertEqual(self.world.notices, [(OWNER, ASKED)], about)
            for user in (HR, other, B):
                self.act(user)
                self.assertEqual(self.code(window.decide, case, True), 'owner_only', (about, user))
            self.done(OWNER, window.decide, case, True)
        self.act(A)
        self.assertFalse(window._is_the_owners(fake.get_doc('Expense Claim', 'EXP-2')))
        self.world.committed['Employee']['EMP-1'] = {'user_id': PERSON, 'reports_to': f'EMP-{HR}'}
        self.act(A)
        self.assertFalse(window._is_the_owners(fake.get_doc('Employee', 'EMP-1')), 'reporting to the HR Head makes it no record of theirs')

    def test_the_owner_answers_for_their_own_record(self):
        self.world.committed['Salary Slip']['SLIP-O'] = {'employee': f'EMP-{OWNER}'}
        for about in (('Salary Slip', 'SLIP-O'), ('Employee', f'EMP-{OWNER}')):
            self.world.notices.clear()
            case = self.done(A, window.ask, *about, self.WHY)['case']
            self.assertEqual(self.world.notices, [(OWNER, ASKED)], about)
            self.act(HR)
            self.assertEqual(self.code(window.decide, case, True), 'owner_only', about)
            self.done(OWNER, window.decide, case, True)
            self.act(A, 'qr')
            self.assertEqual(window.read(case)['record_name'], about[1])

    def test_an_owner_who_asks_for_what_only_the_owner_answers_gets_nothing(self):
        self.world.committed['Employee'][f'EMP-{A}']['company_email'] = OWNER   # the administrator is the owner's second account
        for about in (('Salary Slip', 'SLIP-H'), ('Employee', f'EMP-{OWNER}'), ('Employee', f'EMP-{A}')):
            self.act(A)
            self.assertEqual(self.code(window.ask, *about, self.WHY), 'own_request', about)
        case = self.asked()
        self.act(OWNER)
        self.assertEqual(self.code(window.decide, case, True), 'hr_head_only')
        self.done(HR, window.decide, case, True)

    def test_a_record_that_becomes_the_owners_after_the_yes_closes(self):
        row = lambda employee: Row(doctype='Payroll Employee Detail', employee=employee)
        self.world.committed['Payroll Entry'] = {'PAY-1': {'employees': [row('EMP-1')]}}
        case = self.done(A, window.ask, 'Payroll Entry', 'PAY-1', self.WHY)['case']
        self.done(HR, window.decide, case, True)
        self.act(A, 'qr')
        window.read(case)
        self.world.committed['Payroll Entry']['PAY-1']['employees'].append(row(f'EMP-{HR}'))
        self.act(A, 'qr')
        self.assertEqual(self.code(window.read, case), 'case_closed')
        self.world.committed['Payroll Entry']['PAY-1']['employees'].pop()
        self.act(A, 'qr')
        self.assertEqual(self.code(window.read, case), 'case_closed', 'closed for good, not only while the row stands')
        self.assertEqual(self.world.committed['Personal Data Case'][case]['state'], 'Ended')
        case = self.done(A, window.ask, 'Salary Slip', 'SLIP-H', self.WHY)['case']
        self.done(OWNER, window.decide, case, True)
        self.act(A, 'qr')
        self.assertEqual(window.read(case)['record_name'], 'SLIP-H', "the owner's own yes stays")

    def test_hiring_papers_of_an_hr_head_or_the_owner_are_the_owners(self):
        w = self.world.committed
        w['Employee'][f'EMP-{HR}'].update(personal_email='Hema@Home.example', cell_number='+91 98765 43210')
        w['Employee'][f'EMP-{OWNER}']['job_applicant'] = 'APP-O'
        w['Job Applicant'] = {'APP-M': {'email_id': 'hema@home.EXAMPLE'}, 'APP-P': {'email_id': 'old@x.example', 'phone_number': '098765-43210'},
                              'APP-O': {'email_id': 'other@x.example'}, 'APP-1': {'email_id': 'new@x.example', 'phone_number': '+91 90000 00001'}}
        w['Job Offer'] = {'OFF-M': {'job_applicant': 'APP-M'}, 'OFF-O': {'job_applicant': 'APP-O'}, 'OFF-T': {'applicant_email': HR},
                          'OFF-1': {'job_applicant': 'APP-1', 'reports_to': f'EMP-{HR}'}}
        w['Interview'] = {'INT-P': {'job_applicant': 'APP-P'}, 'INT-1': {'job_applicant': 'APP-1'}}
        w['Interview Feedback'] = {'FB-P': {'interview': 'INT-P', 'interviewer': PERSON}, 'FB-H': {'interview': 'INT-1', 'interviewer': HR},
                                   'FB-1': {'interview': 'INT-1', 'interviewer': PERSON}}
        w['Employee Referral'] = {'REF-1': {'email': 'new@x.example', 'referrer': f'EMP-{HR}'}, 'REF-M': {'email': 'hema@home.example', 'referrer': 'EMP-1'}}
        for doctype, theirs in (('Employee Referral', 'REF-'), ('Job Applicant', 'APP-'), ('Job Offer', 'OFF-'), ('Interview', 'INT-'), ('Interview Feedback', 'FB-')):
            for name in w[doctype]:
                self.act(A)
                self.assertEqual(window._is_the_owners(fake.get_doc(doctype, name)), name != theirs + '1', name)
        case = self.done(A, window.ask, 'Interview', 'INT-P', self.WHY)['case']
        self.act(HR)
        self.assertEqual(self.code(window.decide, case, True), 'owner_only')

    def test_an_administrator_of_the_sign_in_service_only_answers_nothing(self):
        case = self.asked()
        for there in ({'username': HR, 'email': 'x@x', 'groups': ['*']}, {'username': 'other', 'email': HR.upper(), 'groups': ['*']},
                      {'username': A, 'email': HR, 'groups': []}):   # the last: one person there, an administrator here by the other account
            self.there = {'u1': there}
            self.act(HR)
            self.assertEqual(self.code(window.decide, case, True), 'administrator_no_approval', there)
            self.act(A)
            self.assertEqual(self.code(window.ask, 'Salary Slip', 'SLIP-2', self.WHY), 'no_hr_head', there)
        self.there = None
        self.act(HR)
        self.assertEqual(self.code(window.decide, case, True), 'signin_service_error', 'not known is not "no administrator"')
        self.there = {'u1': {'username': HR, 'email': HR, 'groups': []}, 'u2': {'username': A, 'email': A, 'groups': ['*']}}
        self.done(HR, window.decide, case, True)

    def test_who_was_an_administrator_there_when_the_owner_looked_still_counts(self):
        from erpnext_drive_integrations.custom_hr import content_guard
        case = self.asked()
        self.there = {'u1': {'username': HR, 'email': HR, 'groups': []}}
        was = {'people': {'u1': {'username': HR, 'email': HR, 'groups': ['*']}}, 'had': {}, 'v': 1}
        for approved, code in ((was, 'administrator_no_approval'), (ownership.UNREADABLE, 'server_only')):
            with mock.patch.object(content_guard, 'read', lambda approved=approved: approved):
                self.act(HR)
                self.assertEqual(self.code(window.decide, case, True), code)

    def test_the_agreed_texts_and_the_codes_that_wait(self):
        from erpnext_drive_integrations.custom_hr import personal_texts
        self.assertEqual({code: personal_texts.text(
                code, name='Ravi', record='salary slip', moment='Tuesday at 11:05', by='Priya', reason='wrong amount', day='3 January', kinds='Pay', most=14, roles='HR User, Accounts Manager',
            minutes=60, whose='Anil') for code in personal_texts.TEXTS}, {
            'roles_to_go': 'When you confirm, these roles are taken off, because administrators do not hold them: Ravi: HR User, Accounts Manager.',
            'no_hr_head_then': 'After this, nobody is HR Head. Choose one right after you confirm.',
            'notice_roles_taken': 'You are an administrator, so these roles were taken off your account: HR User, Accounts Manager. Ask the owner if you still need them.',
            'notice_hr_head_taken': 'You are an administrator, so you are no longer HR Head. One person cannot be both.',
            'notice_owner_confirm': 'You are named as the owner of the system but have not confirmed yet. Open the app on your phone and confirm.',
            'alert_no_owner': 'Nobody has confirmed as owner yet.',
            'alert_no_owner_detail': 'Set-up ends only when the owner confirms on the phone.',
            'heading_window_open': 'Open this window?',
            'line_window_open': 'Ravi may work with personal records until 3 January: Pay.',
            'notice_window_opened': 'The window is open for you until 3 January: Pay.',
            'notice_window_ended': 'Your window is closed.',
            'notice_window_check': 'The window for Ravi is closed. Please open ten people and check what came in.',
            'days_not_allowed': 'At most 14 days are allowed. Nothing was changed.',
            'kinds_needed': 'Choose at least one kind of records. Nothing was changed.',
            'administrator_unknown': 'Ravi is not an active administrator any more. Nothing was changed.',
            'window_open_already': 'Ravi already has an open window. Nothing was changed.',
            'notice_record_read': 'Ravi read your salary slip on Tuesday at 11:05. Priya approved it. Reason: wrong amount. Questions? Ask HR.',
            'notice_case_asked': 'Ravi asks to read one personal record. Open the request to see which one and why.',
            'notice_case_opened': 'You can read the record now, for 60 minutes.',
            'notice_case_refused': 'Your request to read one record was refused.',
            'heading_case_read': 'Read one personal record',
            'notice_record_hold_asked': 'Priya asks not to tell Anil yet that their record was read. Do you agree?',
            'notice_record_hold_again': 'Anil still does not know that their record was read. Hold the message back longer?',
            'hr_head_only': 'Only the HR Head can answer this. Nothing was changed.',
            'own_request': 'You cannot answer your own request. Nothing was changed.',
            'no_hr_head': 'There is no HR Head who can answer. Ask the owner to name one. Nothing was changed.'})
        for code in ('administrator_no_approval', 'case_closed'):
            self.assertEqual(personal_texts.text(code), code, 'not agreed: the code')
        self.world.committed['User'][A]['full_name'] = 'Anna <b>'
        case = self.asked()
        self.assertEqual(window.heading(types.SimpleNamespace(setting_key=case)), 'Read one personal record')
        self.assertNotIn('<', self.world.notices[-1][1])

    # ---------- the person is told (personal_told.py) ----------

    def slip(self, employee=f'EMP-{PERSON}', by=HR, hold_back=None, kind='Salary Slip', **values):
        """An approved case about this employee: its ID. What was told before is forgotten."""
        self.world.committed.setdefault(kind, {})['TOLD'] = {'employee': employee, **values}
        case = self.asked(kind=kind, name='TOLD')
        self.done(by, window.decide, case, True, hold_back)
        self.world.notices.clear()
        return case

    def looks(self, case):
        self.done(A, window.read, case)
        return self.told()

    def told(self):
        return [n for n in self.world.notices if ' read your ' in n[1]]

    def ticks(self, **time):
        self.later(**time)
        with self.on_server():
            self.world.rollback()
            window.tick()
            self.world.commit()
        return self.told()

    def test_the_person_is_told_once_at_the_first_reading(self):
        case = self.slip()
        self.assertEqual(self.told(), [], 'approved, not read')
        found = self.looks(case)
        self.assertEqual([n[0] for n in found], [PERSON])
        self.assertRegex(found[0][1], r'^Anna read your salary slip on \w+day at \d\d:\d\d\. .+ approved it\. Reason: Payslip shows the wrong bank\. '
                                      r'Questions\? Ask HR\.$')
        self.assertEqual(self.looks(case), found, 'not at every look')
        self.assertEqual(self.ticks(hours=2), found, 'nor when the case is over')
        self.assertEqual(self.state()['tell'], {})
        self.assertEqual(self.world.mails, [], 'no mail: its subject would stand on the locked screen')
        self.assertIn('told', [k.get('code') for _a, k in self.pushed], 'and that is written down')

    def test_who_is_not_told(self):
        self.world.committed['Employee'][f'EMP-{PERSON}']['status'] = 'Left'
        self.assertEqual(self.looks(self.slip()), [], 'has left')
        self.world.committed['Employee'][f'EMP-{PERSON}']['status'] = 'Active'
        self.assertEqual(self.looks(self.slip('EMP-NOBODY')), [], 'nobody known')
        self.assertEqual(self.looks(self.slip(f'EMP-{A}')), [], 'their own record')
        rows = [Row(doctype='Payroll Employee Detail', employee=each) for each in (f'EMP-{PERSON}', f'EMP-{B}')]
        self.assertEqual(self.looks(self.slip(None, kind='Payroll Entry', employees=rows)), [], 'about several people')
        self.assertEqual([n[0] for n in self.looks(self.slip(None, kind='Payroll Entry', employees=rows[:1]))], [PERSON], 'a run for one')
        self.assertEqual(self.state()['tell'], {})

    def lines(self, **ago):
        until = ownership.now() + datetime.timedelta(minutes=1)
        with mock.patch.dict(record_rules.SAID, {each: ('Normal', '{whose} {name}') for each in (personal_told.UNTOLD, personal_told.NO_ACCOUNT, 'line_record_changed', 'line_record_had_left',
                                                                                                    'line_record_is_reader', 'line_record_new_account')}):
            return personal_told.report_lines(until - datetime.timedelta(**ago or {'days': 7}), until)

    def test_an_account_that_is_off_at_the_reading_only_delays_the_message(self):
        """An administrator can switch an account off, or take it off the staff record, just before they read."""
        staff, account = self.world.committed['Employee'][f'EMP-{PERSON}'], self.world.committed['User'][PERSON]
        for off, on in ((lambda: account.update(enabled=0), lambda: account.update(enabled=1)),
                        (lambda: staff.update(user_id=None), lambda: staff.update(user_id=PERSON))):
            off()
            case = self.slip()
            self.assertEqual(self.looks(case), [])
            self.assertEqual(self.ticks(days=3), [])
            self.assertIn(case, self.state()['tell'], 'it waits')
            on()
            self.assertEqual([n[0] for n in self.ticks(minutes=10)], [PERSON], 'and is told as soon as the account is there')
            self.world.notices.clear()
            self.assertEqual((self.state()['tell'], self.ticks(minutes=10)), ({}, []), 'once')

    def codes(self, **ago):
        return [each[1] for each in self.lines(**ago)]

    def test_what_changes_after_the_yes_takes_no_message_away(self):
        """Left and back, the reader's own mail address on the staff record, the record linked to the reader, or linked to nobody."""
        staff = self.world.committed['Employee'][f'EMP-{PERSON}']
        before = dict(staff)
        for change in ({'status': 'Left'}, {'personal_email': A}, {'user_id': A}, {'user_id': None}):
            with self.subTest(change):
                case = self.slip()
                staff.update(change)
                self.assertEqual([n[0] for n in self.looks(case)], [PERSON], 'the account they had at the yes')
                self.assertEqual(self.codes(minutes=5), ['line_record_changed'])
                self.world.notices.clear()
                staff.clear()
                staff.update(before)
                self.assertEqual((self.ticks(days=1), self.codes(minutes=5)), ([], []), 'once')

    def test_a_change_with_the_account_off_is_one_line_and_the_message_waits(self):
        staff, account = self.world.committed['Employee'][f'EMP-{PERSON}'], self.world.committed['User'][PERSON]
        before = dict(staff)
        for change in ({'status': 'Left'}, {'user_id': A}, {'personal_email': A}):
            with self.subTest(change):
                case = self.slip()
                staff.update(change)
                account['enabled'] = 0
                self.assertEqual(self.looks(case), [], 'nor does the reader get it')
                self.assertEqual(self.codes(minutes=5), [personal_told.UNTOLD])
                staff.clear()
                staff.update(before)
                account['enabled'] = 1
                self.assertEqual([n[0] for n in self.ticks(minutes=10)], [PERSON], 'back: told')
                self.assertEqual((self.codes(minutes=5), self.state()['tell']), ([], {}), 'and no second line')
                self.world.notices.clear()

    def test_leaving_later_takes_no_line_away_and_the_wait_has_an_end(self):
        self.world.committed['User'][PERSON]['enabled'] = 0
        self.looks(self.slip())
        self.assertEqual(self.codes(), [personal_told.UNTOLD])
        self.world.committed['Employee'][f'EMP-{PERSON}']['status'] = 'Left'
        self.ticks(minutes=10)
        self.assertEqual(self.codes(), [personal_told.UNTOLD], 'the report has not collected it yet')
        self.ticks(days=20)
        self.assertEqual(self.codes(), [], 'not every week for who has left')
        self.assertTrue(self.state()['tell'])
        self.ticks(days=80)
        self.assertEqual(self.state()['tell'], {})
        self.assertEqual(self.codes(days=101), [personal_told.UNTOLD])

    def test_who_had_left_at_the_yes_stays_untold_whatever_changes(self):
        staff = self.world.committed['Employee'][f'EMP-{PERSON}']
        staff['status'] = 'Left'
        case = self.slip()
        staff['status'] = 'Active'
        self.assertEqual((self.looks(case), self.codes(), self.state()['tell']), ([], ['line_record_had_left'], {}))

    def test_what_was_arranged_before_the_yes_and_put_back_is_a_line(self):
        staff = self.world.committed['Employee'][f'EMP-{PERSON}']
        before = dict(staff)
        for change, says, code in (({'status': 'Left'}, 'left', 'line_record_had_left'), ({'personal_email': A}, 'asker', 'line_record_is_reader'),
                                   ({'user_id': A}, 'asker', 'line_record_is_reader'),
                                   ({'status': 'Left', 'personal_email': A}, 'asker', 'line_record_is_reader')):
            with self.subTest(change):
                staff.update(change)
                self.world.committed['Salary Slip']['TOLD'] = {'employee': f'EMP-{PERSON}'}
                case = self.done(A, window.ask, 'Salary Slip', 'TOLD', self.WHY)['case']
                self.act(HR)
                self.assertEqual({each['name']: each['person_is'] for each in window.waiting()['waiting']}, {case: says}, 'before the yes')
                self.world.rollback()
                self.done(HR, window.decide, case, True)
                self.world.notices.clear()
                staff.clear()
                staff.update(before)
                self.assertEqual((self.looks(case), self.codes(minutes=5)), ([], [code]))
                self.done(A, window.read, case)
                self.ticks(days=1)
                self.assertEqual(self.codes(days=2), [code], 'once')
                self.ticks(days=2)

    def test_the_list_says_nothing_of_a_person_who_will_be_told_or_of_several(self):
        rows = [Row(doctype='Payroll Employee Detail', employee=each) for each in (f'EMP-{PERSON}', f'EMP-{B}')]
        self.world.committed['Employee'][f'EMP-{B}']['status'] = 'Left'
        self.world.committed['Salary Slip'].update(ONE={'employee': f'EMP-{PERSON}'}, MANY={'employees': rows})
        for record in ('ONE', 'MANY'):
            self.done(A, window.ask, 'Salary Slip', record, self.WHY)
        self.act(HR)
        self.assertEqual([each['person_is'] for each in window.waiting()['waiting']], [None, None])

    def test_an_account_linked_in_the_90_days_before_the_yes_is_a_line(self):
        self.handed_over(100)
        staff = self.world.committed['Employee'][f'EMP-{PERSON}']
        second = {'second@x': {'enabled': 1, 'roles': [], 'full_name': 'Second'}}
        change = lambda **ago: {'V-1': {'ref_doctype': 'Employee', 'docname': f'EMP-{PERSON}', 'owner': A, 'creation': gates.NOW[0] - datetime.timedelta(**ago),
                                        'data': '{"changed": [["user_id", "pm@x", "second@x"]]}'}}
        for ago, back, code in (({'days': 89}, False, ['line_record_new_account']), ({'days': 6}, True, ['line_record_changed']), ({'days': 91}, False, [])):
            with self.subTest(ago=ago, back=back), mock.patch.dict(self.world.committed, Version=change(**ago), User=dict(self.world.committed['User'], **second)):
                staff['user_id'] = 'second@x'
                case = self.slip()
                if back:
                    staff['user_id'] = PERSON
                self.assertEqual(sorted(n[0] for n in self.looks(case)), [PERSON, 'second@x'] if code else ['second@x'], 'the one before too')
                self.assertEqual(self.codes(minutes=5), code)
                staff['user_id'] = PERSON
                self.world.notices.clear()
                self.ticks(days=1)

    def test_which_of_the_accounts_before_are_told(self):
        """Two hops too. Not one that is off, the reader's own, or on somebody else's staff record; and the person's own message still waits."""
        self.handed_over(100)
        staff = self.world.committed['Employee'][f'EMP-{PERSON}']
        hop = lambda n, old, new: {f'V-{n}': {'ref_doctype': 'Employee', 'docname': f'EMP-{PERSON}', 'owner': A, 'creation': gates.NOW[0] - datetime.timedelta(days=n),
                                              'data': json.dumps({'changed': [['user_id', old, new]]})}}
        account = lambda on=1: {'enabled': on, 'roles': [], 'full_name': 'Some'}
        hops = {**hop(9, PERSON, 'off@x'), **hop(8, 'off@x', A), **hop(7, A, B), **hop(6, B, 'third@x'), **hop(5, 'third@x', 'second@x')}
        users = dict(self.world.committed['User'], **{'second@x': account(), 'third@x': account(), 'off@x': account(0)})
        self.world.committed['Employee'][f'EMP-{B}']['user_id'] = B
        with mock.patch.dict(self.world.committed, Version=hops, User=users):
            staff['user_id'] = 'second@x'
            self.assertEqual(sorted(n[0] for n in self.looks(self.slip())), [PERSON, 'second@x', 'third@x'])
            users['second@x']['enabled'] = 0
            case = self.slip()
            self.world.committed['User']['second@x']['enabled'] = 0
            self.assertEqual(sorted(n[0] for n in self.looks(case)), [PERSON, 'third@x'])
            self.assertEqual(self.codes(minutes=5)[-1:], [personal_told.UNTOLD], 'their account now is off')
            self.world.notices.clear()
            self.assertEqual(self.ticks(minutes=10), [], 'the others only once')
            self.world.committed['User']['second@x']['enabled'] = 1
            self.assertEqual([n[0] for n in self.ticks(minutes=10)], ['second@x'])
            self.assertEqual(self.state()['tell'], {})

    def test_a_staff_record_made_in_the_week_before_the_yes_is_a_line(self):
        self.world.committed['Employee'][f'EMP-{PERSON}']['creation'] = gates.NOW[0] - datetime.timedelta(days=2)
        self.handed_over(9)
        self.assertEqual([n[0] for n in self.looks(self.slip())], [PERSON])
        self.assertEqual(self.codes(), ['line_record_new_account'])

    def test_set_up_writes_no_line_either(self):
        self.world.committed['Employee'][f'EMP-{PERSON}']['status'] = 'Left'
        case = self.slip()
        with mock.patch.object(window, 'set_up', lambda: True):
            self.assertEqual((self.looks(case), self.lines()), ([], []))

    def test_the_owner_reads_every_week_who_could_not_be_told(self):
        self.world.committed['User'][PERSON]['enabled'] = 0
        self.world.committed['Employee'][f'EMP-{PERSON}']['employee_name'] = 'Meena'
        case = self.slip()
        self.assertEqual(self.lines(), [], 'not read yet')
        self.looks(case)
        found, = self.lines()
        self.assertEqual((found[1], found[2]), (personal_told.UNTOLD, {'whose': 'Meena', 'name': ownership.full_name(A)}))
        self.ticks(days=1)
        self.assertEqual(self.lines(), [found], 'one event, however often it is tried')
        self.ticks(days=6, minutes=10)
        self.assertEqual(len(self.lines(days=1)), 1, 'it still lasts: anew')
        self.assertNotEqual(self.lines(days=1)[0][3], found[3])
        until = ownership.now()
        self.assertEqual(personal_told.report_lines(until - datetime.timedelta(days=9), until + datetime.timedelta(days=1)), [],
                         'the sentence is not agreed: no line, and the page stays complete')
        self.world.committed['User'][PERSON]['enabled'] = 1
        self.ticks(minutes=10)
        self.assertEqual(len(self.lines(days=1)), 1, 'told now; what was written down stays for the report')
        with mock.patch.object(ownership, 'read', lambda: ownership.UNREADABLE):
            self.assertRaises(ValueError, personal_told.report_lines, until, until)

    def weekly(self):
        """The codes of the Monday lines in the week of the reading and in the two after it."""
        found = [each[1] for each in self.lines(days=1)]
        for _ in range(2):
            self.ticks(days=7, minutes=10)
            found.append([each[1] for each in self.lines(days=1)])
        return found

    def test_somebody_who_never_had_an_account_is_one_line_once(self):
        self.world.committed['Employee']['EMP-NO'] = {'status': 'Active', 'employee_name': 'Meena', 'company_email': 'meena@x'}
        case = self.slip('EMP-NO')
        self.assertEqual(self.looks(case), [])
        self.assertEqual(self.weekly(), [personal_told.NO_ACCOUNT, [], []])
        self.assertIn(case, self.state()['tell'], 'the message still waits for an account')
        self.world.committed['User']['meena@x'] = {'enabled': 1, 'roles': [], 'full_name': 'Meena'}
        self.world.committed['Employee']['EMP-NO']['user_id'] = 'meena@x'
        self.assertEqual([n[0] for n in self.ticks(minutes=10)], ['meena@x'])

    def test_an_account_that_was_there_once_is_named_every_week(self):
        """However an administrator took it away: before the question, or between the yes and the reading."""
        history = {'V-1': {'ref_doctype': 'Employee', 'docname': 'EMP-NO-1', 'owner': A, 'data': '{"changed": [["user_id", "meena@x", null]]}'}}
        every = [personal_told.UNTOLD] * 3
        for number, (name, before) in enumerate((('the history of the staff record', {'Version': history}),
                             ('an account with their address', {'User': dict(self.world.committed['User'], **{'meena@x': {'enabled': 0, 'roles': []}})}),
                             ('a deleted one', {'Deleted Document': {'D-1': {'deleted_doctype': 'User', 'deleted_name': 'meena@x'}}})), 1):
            with self.subTest(name), mock.patch.dict(self.world.committed, before):
                employee = f'EMP-NO-{number}'   # one each: a case that still waits speaks again
                self.world.committed['Employee'][employee] = {'status': 'Active', 'company_email': 'Meena@x'}
                self.looks(self.slip(employee))
                first, second, third = self.weekly()
                self.assertEqual([first, *second, *third], every)
                self.world.committed['Employee'][employee]['status'] = 'Left'
                self.ticks(days=2)
        case = self.slip()
        self.world.committed['Employee'][f'EMP-{PERSON}']['user_id'] = None   # between the yes and the reading, without a trace
        self.world.committed['User'].pop(PERSON)
        self.looks(case)
        first, second, third = self.weekly()
        self.assertEqual([first, *second, *third], every)

    def test_until_the_app_can_answer_there_is_no_question_and_a_window_still_opens(self):
        fake.conf.pop(window.ANSWERED)
        self.world.notices.clear()
        for about in ('SLIP-1', 'SLIP-H'):
            self.act(A)
            self.assertEqual(self.code(window.ask, 'Salary Slip', about, self.WHY), 'answers_not_ready')
        self.assertEqual((self.world.committed['Personal Data Case'], self.world.notices), ({}, []), 'nothing waits, nobody is told')
        self.opened()
        self.assertTrue(window.live(A, 'pay'))

    def test_no_open_window_silences_a_record_that_was_approved(self):
        case = self.slip()
        self.opened('leave')
        self.done(OWNER, administrators.add, OWNER)   # an owner who is an administrator with a window of their own
        self.opened('leave', user=OWNER)
        self.world.notices.clear()
        self.act(A)
        self.assertTrue(window.quiet(A), 'the reader is inside a window')
        self.assertEqual([n[0] for n in self.looks(case)], [PERSON])
        self.assertEqual([n[0] for n in self.looks(self.slip(f'EMP-{HR}', by=OWNER))], [HR], 'approved by an owner inside a window')

    def test_during_set_up_nobody_is_told_and_not_later_either(self):
        with ownership.change() as state:   # before the first owner confirmed
            owner = state['owner']
            state.update(owner=None, handed=None)
        with ownership.change() as state:
            state['handed'] = None
        self.world.commit()
        case = self.slip()
        self.act(A)
        self.assertTrue(window.set_up())
        self.assertEqual(self.looks(case), [])
        with ownership.change() as state:
            state['owner'] = owner
        self.world.commit()
        self.assertEqual(self.looks(case), [], 'read again after the handover')
        self.assertEqual(self.ticks(hours=2), [])
        self.assertIn('open', {a[0] for a, _k in self.pushed}, 'the reading is written down')

    def test_the_owner_is_told_as_everybody_is(self):
        self.assertEqual([n[0] for n in self.looks(self.slip(f'EMP-{HR}', by=OWNER))], [HR])

    def test_a_message_that_was_not_written_is_tried_again(self):
        case = self.slip()
        with mock.patch.object(ownership, 'tell', return_value=0):
            self.assertEqual(self.looks(case), [])
        self.assertEqual([n[0] for n in self.ticks(minutes=10)], [PERSON])
        self.assertEqual(len(self.ticks(minutes=10)), 1)

    def notes(self, words):
        return [(n[0], n[1]) for n in self.world.notices if words in n[1]]

    def test_who_asked_hears_once_that_it_was_opened_or_refused(self):
        opened, refused = 'You can read the record now, for 45 minutes.', 'Your request to read one record was refused.'
        self.numbers['personal_case_minutes'] = 45
        self.opened(user=A, kinds='employees')   # a window for data moving silences neither
        for yes, said, other in ((True, opened, refused), (False, refused, opened)):
            case = self.asked()
            self.world.notices.clear()
            self.done(HR, window.decide, case, yes)
            self.act(HR)
            self.assertEqual(self.code(window.decide, case, yes), 'case_closed')
            self.ticks(minutes=10)
            self.assertEqual(self.notes(said), [(A, said)])
            self.assertEqual(self.notes(other), [])
        for yes in (True, False):
            case = self.asked()
            self.world.notices.clear()
            with mock.patch.object(window, 'set_up', return_value=True):
                self.done(HR, window.decide, case, yes, 'An investigation' if yes else None)
            self.assertEqual(self.world.notices, [], 'never during set-up')

    def test_the_owners_question_names_both_and_the_days_are_the_owners_setting(self):
        from erpnext_drive_integrations.custom_hr import personal_told
        self.numbers['mailbox_hold_days'] = 3
        self.world.committed.setdefault('Salary Slip', {})['TOLD'] = {'employee': f'EMP-{PERSON}'}
        case = self.done(A, window.ask, 'Salary Slip', 'TOLD', self.WHY)['case']
        self.world.notices.clear()
        self.done(HR, window.decide, case, True, 'An investigation')
        whose, by = self.state()['tell'][case]['whose'], ownership.full_name(HR)
        self.assertEqual(self.notes('asks not to tell'), [(OWNER, f'{by} asks not to tell {whose} yet that their record was read. Do you agree?')])
        self.looks(case)
        self.done(OWNER, personal_told.decide, case, True)
        self.ticks(days=2)
        self.assertEqual(self.notes('still does not know'), [])
        self.ticks(days=1, minutes=1)
        self.assertEqual(self.notes('still does not know'), [(OWNER, f'{whose} still does not know that their record was read. Hold the message back longer?')])
        self.done(OWNER, personal_told.decide, case, True)
        self.ticks(days=2)
        self.assertEqual(len(self.notes('still does not know')), 1, 'three more days')

    def test_the_owners_question_is_on_their_phone_with_its_sentence_until_it_is_answered(self):
        from erpnext_drive_integrations.custom_hr import personal_told
        from erpnext_drive_integrations.notifications import service
        for by_request in (True, False):   # with the approval, or on its own before the first reading
            case = self.slip(hold_back='An investigation' if by_request else None)
            if not by_request:
                self.assertEqual(self.ringing, {})
                self.done(HR, personal_told.ask, case, 'An investigation')
            self.assertEqual(self.ringing, {case: {OWNER}})
            self.assertEqual(self.rang[-1], (OWNER, 'decide', 'Personal Data Case', case, {'reason': 'approval', 'state': 'Hold'}))
            self.assertEqual(service.state_now('Personal Data Case', case), 'Hold', 'the hourly check leaves the alert')
            self.act(OWNER)
            row = window.waiting()['messages'][0]
            self.assertEqual((row['question'], row['line']), ('hold', f"{row['hold_by']} asks not to tell {row['whose']} yet that their record was read. Do you agree?"))
            self.act(HR)
            self.assertEqual([(m['question'], m['line']) for m in window.waiting()['messages']], [(None, None)], 'the owner alone')
            self.done(OWNER, personal_told.decide, case, by_request)
            self.assertEqual(self.ringing, {})
            self.act(OWNER)
            self.assertEqual([m['question'] for m in window.waiting()['messages']], [None])
            self.done(OWNER, personal_told.decide, case, False)
            self.done(HR, window.finish, case)

    def test_without_the_owners_answer_the_person_is_told_after_seven_days(self):
        from erpnext_drive_integrations.custom_hr import personal_told
        case = self.slip(hold_back='An investigation')
        self.looks(case)
        self.done(OWNER, personal_told.decide, case, True)
        self.act(HR)   # in the test the server keeps the last person's name, and nobody rings themselves
        self.assertEqual(self.ticks(days=14, minutes=1), [])
        self.assertEqual(self.ringing.get(case), {OWNER})
        self.act(OWNER)
        row = window.waiting()['messages'][0]
        self.assertEqual((row['question'], row['line']), ('longer', f"{row['whose']} still does not know that their record was read. Hold the message back longer?"))
        for _day in range(6):
            self.assertEqual(self.ticks(days=1), [])
        self.assertEqual(len(self.notes('still does not know')), 7, 'every day')
        self.assertEqual([n[0] for n in self.ticks(days=1)], [PERSON])
        self.assertEqual((self.state()['tell'], self.ringing.get(case)), ({}, None))
        self.assertEqual(len(self.ticks(days=1)), 1, 'once')

    def test_a_broken_case_stops_no_other_and_not_the_reminder(self):
        good = self.slip()
        with mock.patch.object(ownership, 'tell', return_value=0):
            self.looks(good)
        one, logged, reminded = self.state()['tell'][good], [], []
        broken = {'AAA-1': {}, 'AAA-2': dict(one, read='no time', hold='asked', until='no time'), 'AAA-3': dict(one, read='no time')}
        with ownership.change() as state:
            state['tell'] = {**broken, good: one}
        self.world.committed['Personal Data Case']['AAA-3'] = dict(self.world.committed['Personal Data Case'][good])
        self.world.commit()
        with mock.patch.object(fake, 'log_error', lambda title=None, message=None, **_: logged.append((title, message))), \
                mock.patch.object(window, '_remind_to_confirm', lambda: reminded.append(1) or 1 / 0):
            found = self.ticks(minutes=10)
        self.assertEqual([n[0] for n in found], [PERSON])
        self.assertEqual(sorted(self.state()['tell']), sorted(broken), 'they wait for a repair')
        self.assertEqual([message.split(': ')[0] for _title, message in logged], [*(f'the message about case {each}' for each in broken),
                                                                              'the reminder to confirm as the owner'])
        self.assertNotIn(one['whose'], str(logged))
        self.assertEqual(reminded, [1])

    def fails_for(self, name, broken, error=ValueError):
        """`window.<name>` fails for this account or case, inside the step and after what the step wrote before it."""
        was, logged, self.lines = getattr(window, name), [], []

        def call(*args, **more):
            if broken in (args[0], args[1] if len(args) > 1 else None, getattr(args[1] if len(args) > 1 else None, 'name', None)):
                raise error('a name')
            return was(*args, **more)
        patches = [mock.patch.object(window, name, call), mock.patch.object(fake, 'log_error', lambda title=None, message=None, **_: (logged.append(message), self.lines.append((title, message))))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.put_right = patches[0].stop
        return logged

    def test_a_window_that_cannot_be_closed_stops_no_other_and_is_closed_later(self):
        first, second = self.opened(user=A), self.opened(user=B)
        logged = self.fails_for('_put_roles', A)
        self.ticks(days=8)
        cases = self.world.committed['Personal Data Case']
        self.assertEqual((cases[first]['state'], cases[second]['state']), ('Open', 'Ended'))
        self.assertEqual(list(self.state()['open']), [first], 'nothing half done')
        self.assertEqual(self.roles(B), {'System Manager'})
        self.assertEqual([to for to, _ in self.notes('Your window is closed.')], [B])
        self.assertEqual(logged, [f'the end of case {first}: ValueError', 'the window roles of one account: ValueError'])
        self.put_right()
        self.ticks(minutes=10)
        self.assertEqual((self.state()['open'], self.world.committed['Personal Data Case'][first]['state']), ({}, 'Ended'))

    def test_roles_that_cannot_be_put_right_stop_no_other(self):
        for user in (A, B):
            self.world.committed['User'][user]['roles'].append('Records Window Pay')
        logged = self.fails_for('_put_roles', A)
        self.ticks(minutes=10)
        self.assertEqual([self.roles(user) for user in (A, B)], [{'System Manager', 'Records Window Pay'}, {'System Manager'}])
        self.assertEqual(logged, ['the window roles of one account: ValueError'])

    def test_a_question_that_cannot_be_ended_stops_no_other(self):
        first, second = self.asked(A), self.asked(B)
        logged = self.fails_for('_step', first)
        self.ticks(days=8)
        cases = self.world.committed['Personal Data Case']
        self.assertEqual((cases[first]['state'], cases[second]['state']), ('Waiting', 'Ended'), 'what the failed one wrote is undone')
        self.assertEqual(logged, [f'the question of case {first}: ValueError'])

    def hours(self):
        return [message for title, message in self.lines if title.endswith('has failed for an hour')]

    def test_a_step_that_fails_for_an_hour_is_one_more_line_and_no_alert_yet(self):
        self.world.committed['User'][A]['roles'].append('Records Window Pay')
        self.fails_for('_put_roles', A)
        alerts = len(self.world.alerts)
        for _ in range(6):
            self.ticks(minutes=10)
        self.assertEqual(self.hours(), [], '50 minutes')
        since = (gates.NOW[0] - datetime.timedelta(minutes=50)).isoformat()
        for _ in range(3):
            self.ticks(minutes=10)
        self.assertEqual(self.hours(), [f'the window roles of one account: at every run since {since}'], 'once')
        self.assertEqual(self.world.alerts[alerts:], [], 'its words are not agreed')

    def test_a_run_that_worked_starts_the_hour_again(self):
        for _ in range(3):
            self.world.committed['User'][A]['roles'].append('Records Window Pay')
            self.fails_for('_put_roles', A)
            for _ in range(4):
                self.ticks(minutes=10)
            self.assertEqual(self.hours(), [])
            self.put_right()
            self.ticks(minutes=10)

    def commits_inside(self, then, forced=True):
        """Saving A's account ends sessions, and Frappe commits there (`frappe.sessions.delete_session`): once, as the user type changes once."""
        was, done = window._put_roles, []

        def call(user, roles):
            was(user, roles)
            if user == A and not done:
                done.append(user)
                held = fake.db._disable_transaction_control
                if forced:   # as if Frappe had no such switch any more
                    fake.db._disable_transaction_control = 0
                self.world.commit()
                fake.db._disable_transaction_control = held
                then()
        return mock.patch.object(window, '_put_roles', call)

    def test_a_step_that_lost_its_savepoint_ends_alone(self):
        first, second = self.opened(user=A), self.opened(user=B)

        def fails():
            raise ValueError('a name')
        logged = []
        with self.commits_inside(fails), mock.patch.object(fake, 'log_error', lambda title=None, message=None, **_: logged.append(message)):
            self.ticks(days=8)
        cases = self.world.committed['Personal Data Case']
        self.assertEqual((cases[first]['state'], cases[second]['state']), ('Open', 'Ended'))
        self.assertEqual(logged, [f'the end of case {first}: ValueError'])
        self.assertEqual(list(self.state()['open']), [first])
        self.assertEqual(ownership._mirror(), self.state())
        self.ticks(minutes=10)
        self.assertEqual((self.state()['open'], self.world.committed['Personal Data Case'][first]['state']), ({}, 'Ended'))
        self.assertEqual(ownership._mirror(), self.state())

    def another_call(self):
        """Somebody else's request changes the record and commits, in a thread of its own."""
        def run():
            fake.local.request, fake.local.response = None, {}
            with ownership.change() as state:
                state['marker'] = 'kept'
            self.world.commit()
        thread = threading.Thread(target=run)
        thread.start()
        thread.join(20)
        self.assertEqual(self.sealed()['marker'], 'kept')

    def sealed(self):
        return ownership.unseal(self.world.committed['Owner Record'][ownership.ROW]['sealed'])

    def test_a_change_that_lost_its_lock_writes_over_nobody(self):
        case = self.opened(user=A)
        self.act(OWNER)
        with self.commits_inside(self.another_call):
            self.assertEqual(self.code(window.finish, case), 'in_progress', 'as when the row is held by somebody else: the call is sent again')
        self.assertEqual((self.sealed()['marker'], list(self.state()['open'])), ('kept', [case]))
        self.assertEqual(ownership._mirror(), self.sealed())
        self.assertEqual(self.done(OWNER, window.finish, case)['state'], 'Ended')
        self.assertEqual((self.sealed()['marker'], self.state()['open']), ('kept', {}))
        self.assertEqual(ownership._mirror(), self.sealed())

    def test_nothing_commits_inside_a_change(self):
        """Frappe's commit where it ends sessions waits for the end of the call: all of a change is stored, or nothing."""
        case = self.opened(user=A)

        def fails():
            raise ValueError
        self.act(OWNER)
        with self.commits_inside(fails, forced=False):
            self.assertRaises(ValueError, window.finish, case)
        self.assertEqual(fake.db._disable_transaction_control, 0)
        self.world.rollback()
        self.assertIn(window.ROLES['pay'], self.roles())
        self.assertEqual(list(self.state()['open']), [case])
        with self.commits_inside(lambda: None, forced=False):
            self.assertEqual(self.done(OWNER, window.finish, case)['state'], 'Ended')
        self.assertEqual((self.state()['open'], self.roles()), ({}, {'System Manager'}))

    def test_a_call_that_lost_its_lock_is_sent_again_with_the_same_id_and_the_same_signature(self):
        """What the commit kept of it goes: its row in the log of calls, and that its signature was used."""
        from erpnext_drive_integrations.custom_hr import owner_api, presence, request_log
        rid, put, lost = '4f1c1a52-6f0e-4a63-9d5c-0c3b7f4f2a11', administrators._set_role, []

        def puts(user, give):
            put(user, give)
            if not lost:
                lost.append(user)
                held, fake.db._disable_transaction_control = fake.db._disable_transaction_control, 0
                self.world.commit()
                fake.db._disable_transaction_control = held
                self.another_call()
        signs = mock.patch.object(presence, 'require_signed_decision', side_effect=lambda *a: presence.once_only('signed', OWNER, rid, 120))
        self.act(OWNER)
        with mock.patch.object(administrators, '_set_role', puts), signs:
            self.assertEqual(self.code(owner_api.administrator_add, PERSON, request_id=rid), 'in_progress')
            self.assertEqual(self.world.committed.get('App Request') or {}, {})
            alerts = len(self.world.alerts)
            self.assertEqual(self.done(OWNER, owner_api.administrator_add, PERSON, request_id=rid)['code'], 'done')
            again = self.done(OWNER, owner_api.administrator_add, PERSON, request_id=rid)
        self.assertEqual((again['code'], again.get('repeated')), ('done', True))
        self.assertIn(PERSON, self.state()['admins'])
        self.assertEqual(self.sealed()['marker'], 'kept')
        self.act(PERSON)
        administrators.check_request()
        with self.on_server():
            administrators.check()
        self.assertEqual(self.world.alerts[alerts:], [], 'nobody is told of tampering')
        self.assertEqual(request_log.LOG, 'App Request')

    def test_a_session_that_ended_is_out_of_the_cache_after_the_commit_too(self):
        case, out = self.opened(user=A), []
        with mock.patch.object(self.world, 'sessions', {'one': A, 'two': B}), \
                mock.patch.object(fake.cache, 'hdel', lambda *a: out.append(a), create=True):
            self.act(OWNER)
            window.finish(case)
            self.assertEqual(out, [])
            self.world.commit()
        self.assertEqual(out, [('session', 'one')])

    def test_a_record_that_changed_after_this_calls_first_look_is_asked_again(self):
        """The copy is newer than what this call sees, and the database refuses the locking read of a row that changed since (error 1020)."""
        class Busy(Exception):
            pass
        newer, sql = dict(self.state(), v=self.state()['v'] + 1), fake.db.sql

        def refuses(query, *args, **more):
            if 'SHARE MODE' in query:
                raise Busy
            return sql(query, *args, **more)
        self.act(OWNER)
        ownership.forget()
        alerts = len(self.world.alerts)
        with mock.patch.object(fake, 'QueryDeadlockError', Busy, create=True), mock.patch.object(fake.db, 'sql', refuses), \
                mock.patch.object(ownership, '_mirror', lambda: newer):
            self.assertEqual(self.code(ownership.current), 'in_progress')
        self.assertEqual(len(self.world.alerts), alerts, 'nobody tampered')

    def test_at_the_start_of_a_request_a_record_that_just_changed_is_read_again_under_a_lock(self):
        class Busy(Exception):
            pass
        kept, sql, asked = self.state(), fake.db.sql, []
        newer = [dict(kept, v=kept['v'] + 1), kept]

        def refuses(query, *args, **more):
            if 'SHARE MODE' in query:
                asked.append(query.split(' FROM')[0])
                if len(asked) == 1:
                    raise Busy
            return sql(query, *args, **more)
        for check in (administrators.check_request, window.before_work):
            asked.clear()
            looks = iter(newer)
            self.act(A)
            ownership.forget()
            with mock.patch.object(fake, 'QueryDeadlockError', Busy, create=True), mock.patch.object(fake.db, 'sql', refuses), \
                    mock.patch.object(fake, 'clear_messages', lambda: None, create=True), \
                    mock.patch.object(ownership, '_mirror', lambda: next(looks, kept)):
                check()
            self.assertEqual(asked, ['SELECT `sealed`', 'SELECT name'], check.__name__)
            self.assertNotIn('code', fake.local.response)

    def test_a_click_while_somebody_else_ends_the_window_looks_again(self):
        """Refused by the database, or the account was saved in between: the click goes on, and the person sees nothing of it."""
        class Meanwhile(Exception):
            pass
        for name in ('QueryDeadlockError', 'TimestampMismatchError'):
            for times in (1, 2, 3):
                with self.subTest(name, times=times):
                    self.opened(user=A)
                    self.later(days=8)
                    put, failed = window._put_roles, []

                    def puts(*args):
                        if len(failed) < times:
                            failed.append(1)
                            raise Meanwhile
                        return put(*args)
                    self.act(A)
                    with mock.patch.object(fake, name, Meanwhile, create=True), mock.patch.object(window, '_put_roles', puts), \
                            mock.patch.object(fake, 'clear_messages', lambda: None, create=True):
                        if times == 3:
                            self.assertRaises(Meanwhile, window.before_work)
                            self.world.rollback()
                            ownership.forget()
                        else:
                            window.before_work()
                            self.assertNotIn('code', fake.local.response)
                    if times == 3:
                        self.done(A, window.before_work)
                    self.assertEqual((self.state()['open'], self.roles()), ({}, {'System Manager'}))

    def test_everybody_locks_the_case_then_the_record_then_the_account(self):
        """`finish`, the next click and the ten-minute job in one order, or two of them wait for each other."""
        ways = {'finish': lambda case: self.done(OWNER, window.finish, case), 'click': lambda case: self.done(A, window.before_work),
                'job': lambda case: self.ticks(minutes=10)}
        for name, way in ways.items():
            with self.subTest(name):
                case, order, put = self.opened(user=A), [], window._put_roles
                if name != 'finish':
                    self.later(days=8)
                read, sql = fake.db.get_value, fake.db.sql

                def reads(doctype, filters, *args, **more):
                    if doctype == window.DOCTYPE and more.get('for_update'):
                        order.append('case')
                    return read(doctype, filters, *args, **more)

                def asks(query, *args, **more):
                    if 'FOR UPDATE' in query:
                        order.append('record')
                    return sql(query, *args, **more)
                with mock.patch.object(fake.db, 'get_value', reads), mock.patch.object(fake.db, 'sql', asks), \
                        mock.patch.object(window, '_put_roles', lambda *a: (order.append('account'), put(*a))):
                    way(case)
                self.assertEqual(list(dict.fromkeys(order)), ['case', 'record', 'account'])
                self.assertEqual(self.state()['open'], {})

    def test_a_commit_inside_a_change_that_nobody_used_is_no_reason_to_refuse(self):
        case = self.opened(user=A)
        with self.commits_inside(lambda: None):
            self.assertEqual(self.done(OWNER, window.finish, case)['state'], 'Ended')
        self.assertEqual((self.state()['open'], self.roles()), ({}, {'System Manager'}))
        self.assertEqual(ownership._mirror(), self.sealed())

    def test_a_change_that_was_undone_leaves_no_copy(self):
        """Two changes in one step: the first is written, the second fails, the step is undone."""
        first, second = self.opened(user=A), self.opened(user=B)
        put, end = window._put_roles, window._end

        def puts(user, roles):
            put(user, roles)
            if user == A:
                with ownership.change() as state:
                    state['marker'] = 'undone'

        def ends(case, because):
            if case == first:
                raise ValueError('a name')
            end(case, because)
        kept = ownership._mirror()
        with mock.patch.object(window, '_put_roles', puts), mock.patch.object(window, '_end', ends), mock.patch.object(fake, 'log_error'):
            self.later(days=8)
            with self.on_server():
                self.world.rollback()
                window._alone('one', lambda: window._end_when_over(first))
                self.world.commit()
                self.assertEqual(ownership._mirror(), kept, 'the copy of what was undone is not written')
                self.assertNotIn('marker', self.sealed())
                window._alone('two', lambda: window._end_when_over(second))
                self.world.commit()
        self.assertEqual(list(self.state()['open']), [first])
        self.assertEqual(ownership._mirror(), self.sealed())

    def test_the_roles_come_off_before_the_record_at_the_next_click_too(self):
        self.opened(user=A)
        self.later(days=8)
        with self.commits_inside(self.another_call):
            self.act(A)
            window.before_work()
        self.assertEqual((self.state()['open'], self.sealed()['marker'], self.roles()), ({}, 'kept', {'System Manager'}))
        self.assertEqual(ownership._mirror(), self.sealed())

    def test_two_changes_in_one_request_are_one_after_the_other(self):
        self.act(OWNER)
        for value in ('one', 'two'):
            with ownership.change() as state:
                state['marker'] = value
        self.world.commit()
        self.assertEqual(self.sealed()['marker'], 'two')

    def test_a_commit_while_a_window_ends_loses_nobody_elses_change(self):
        self.opened(user=A)

        with self.commits_inside(self.another_call):
            self.ticks(days=8)
        self.assertEqual((self.state()['open'], self.state().get('marker')), ({}, 'kept'))
        self.assertEqual(ownership._mirror(), self.state())

    def test_an_answer_at_the_moment_a_question_runs_out_stands(self):
        case, was = self.asked(A), window._rows

        def rows(filters):
            found = was(filters)
            if filters == {'state': 'Waiting'}:
                self.world.committed['Personal Data Case'][case]['state'] = 'Open'   # another call was first
            return found
        with mock.patch.object(window, '_rows', rows):
            self.ticks(days=8)
        self.assertEqual(self.world.committed['Personal Data Case'][case]['state'], 'Open')

    def test_a_deadlock_ends_its_own_step_only(self):
        """The database gives up one transaction, and each step has its own: the others stand, and the next run does this one again."""
        class Busy(Exception):
            pass
        first, second = self.opened(user=A), self.opened(user=B)
        with mock.patch.object(fake, 'QueryDeadlockError', Busy, create=True):
            logged = self.fails_for('_put_roles', A, Busy)
            self.ticks(days=8)
        self.assertEqual(logged, [f'the end of case {first}: Busy', 'the window roles of one account: Busy'])
        self.assertEqual(list(self.state()['open']), [first])
        self.assertEqual(self.world.committed['Personal Data Case'][second]['state'], 'Ended')
        self.put_right()
        self.ticks(minutes=10)
        self.assertEqual(self.state()['open'], {})

    def test_the_job_gives_its_locks_back_before_it_waits_for_the_next_case(self):
        """Else it holds the record while it waits for a case, and whoever ends that case holds the case and waits for the record."""
        cases, order = [self.opened(user=A), self.opened(user=B)], []
        read, sql, commit = fake.db.get_value, fake.db.sql, self.world.commit

        def reads(doctype, filters, *args, **more):
            if doctype == window.DOCTYPE and more.get('for_update'):
                self.assertFalse(self.world.tx().holds, 'the record is held while a case is asked for')
                self.assertEqual(order[-1:], ['commit'], 'the lock is the first of its transaction')
                order.append(filters)
            return read(doctype, filters, *args, **more)

        def asks(query, *args, **more):
            order.append('record')
            return sql(query, *args, **more)

        def commits():
            commit()
            if not fake.db._disable_transaction_control:
                order.append('commit')
        with mock.patch.object(fake.db, 'get_value', reads), mock.patch.object(fake.db, 'sql', asks), mock.patch.object(fake.db, 'commit', commits):
            self.ticks(days=8)
        self.assertEqual([each for each in order if each in cases], sorted(cases))
        self.assertEqual(self.state()['open'], {})

    def test_a_read_that_ends_its_case_locks_the_case_first(self):
        import inspect
        text = inspect.getsource(window.read)
        self.assertLess(text.index('_hold(case)'), text.index('_end(case'))

    def old_cache(self, user, *roles):
        """The cached roles as a request from before the change writes them again right after every clearing."""
        kept = {user: list(roles)}
        for patch in (mock.patch.object(fake, 'get_roles', lambda who=None: list(kept.get(who or fake.session.user, []))),
                      mock.patch.object(fake.cache, 'hset', lambda name, key, value: kept.update({key: value}), create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        return kept

    def test_a_role_that_is_only_left_in_the_cache_gives_nothing(self):
        case = self.opened(user=A)
        self.done(OWNER, window.finish, case)
        kept = self.old_cache(A, 'System Manager', 'Employee', window.ROLES['pay'])
        self.act(A)
        window.before_work()
        self.assertEqual(kept[A], ['System Manager', 'Employee'])

    def test_an_administrators_role_that_is_only_left_in_the_cache_is_no_tampering(self):
        self.done(OWNER, administrators.remove, A)
        kept, alerts = self.old_cache(A, 'System Manager', 'Employee'), len(self.world.alerts)
        self.act(A)
        administrators.check_request()
        self.assertEqual((kept[A], self.world.alerts[alerts:]), (['Employee'], []))
        self.world.committed['User'][A]['roles'].append('System Manager')   # really there: refused as always
        kept[A].append('System Manager')
        self.act(A)
        self.assertEqual(self.code(administrators.check_request), 'admin_not_confirmed')

    def test_the_cached_roles_are_forgotten_after_the_commit_too(self):
        case, cleared = self.opened(user=A), []
        with mock.patch.object(fake, 'clear_cache', lambda user=None, **_: cleared.append(user)):
            self.act(OWNER)
            window.finish(case)
            self.assertEqual(cleared, [])
            self.world.commit()
            self.assertEqual(set(cleared), {A})
            self.done(OWNER, administrators.remove, B)
            self.act(OWNER)
            with administrators.owner_changes(C, False):
                pass
            self.world.commit()
        self.assertEqual(set(cleared), {A, B, C}, 'also when the owner changes a role on the phone')

    def test_a_session_whose_row_is_gone_is_over_whatever_the_cache_says(self):
        import types
        out, rows = [], {'hash of one'}
        sessions = types.ModuleType('frappe.sessions')
        sessions.hash_sid = lambda sid: f'hash of {sid}'
        self.act(A)
        with mock.patch.dict(sys.modules, {'frappe.sessions': sessions}),                 mock.patch.object(window, '_session_row', lambda kept: [[A]] if kept in rows else []),                 mock.patch.object(fake.cache, 'hdel', lambda *a: out.append(a), create=True):
            fake.session.sid, fake.local.session_obj = 'one', types.SimpleNamespace(sid='one')
            window._session_stands()
            rows.clear()
            with self.assertRaises(fake.AuthenticationError):
                window.before_work()
            self.assertEqual((out, fake.local.response.get('session_expired')), ([('session', 'hash of one')], 1))
            for sid, session in ((A, types.SimpleNamespace(sid='one')), ('Guest', types.SimpleNamespace(sid='Guest')), ('one', None)):
                fake.session.sid, fake.local.session_obj = sid, session   # a token, nobody, a job
                window._session_stands()

    def test_a_lift_unlocks_the_key_once_it_is_stored(self):
        from erpnext_drive_integrations.custom_hr import owner_api, signin_service
        self.done(C, administrators.pause, B, 'taken over by somebody')
        rid, lifts = '4f1c1a52-6f0e-4a63-9d5c-0c3b7f4f2a12', []

        def lifted(user, why):
            lifts.append(bool(self.sealed()['paused'][B].get('lifted')))
            if len(lifts) == 1:
                raise signin_service.Unavailable('away')
        with mock.patch.object(signin_service, 'lift_suspension', lifted):
            self.act(OWNER)
            self.assertEqual(self.code(owner_api.administrator_lift, B, request_id=rid), 'signin_service_error')
            self.assertIn('lifted', self.state()['paused'][B], 'nobody knows whether the key works: the job goes on until it is known')
            self.assertEqual(self.world.committed.get('App Request') or {}, {})
            self.assertEqual(self.done(OWNER, owner_api.administrator_lift, B, request_id=rid)['code'], 'done')
            self.assertEqual(self.state()['paused'], {})
            self.assertTrue(self.done(OWNER, owner_api.administrator_lift, B, request_id=rid)['repeated'])
        self.assertEqual(lifts, [True, True])

    def test_a_lift_whose_answer_was_lost_leaves_no_paused_person_with_a_working_key(self):
        from erpnext_drive_integrations.custom_hr import signin_service
        for known in (True, False):
            with self.subTest(known=known):
                self.done(C, administrators.pause, B, 'taken over by somebody')
                there = [mock.Mock(return_value=None) if known else mock.Mock(side_effect=signin_service.Unavailable('away'))]
                with mock.patch.object(signin_service, 'lift_suspension', side_effect=signin_service.Unavailable('no answer')), \
                        mock.patch.object(signin_service, 'suspension', there[0]):
                    if known:   # the service says that the key is unlocked: done
                        self.assertEqual(self.done(OWNER, administrators.lift, B)['code'], 'done')
                    else:
                        self.act(OWNER)
                        administrators.lift(B)
                        self.world.commit()
                        self.assertEqual(self.code(request_log.then), 'signin_service_error')
                        self.later(minutes=6)
                        with self.on_server():
                            administrators.finish_lifts()
                        self.assertIn('lifted', self.state()['paused'][B], 'and again in five minutes')
                if not known:
                    with self.on_server():
                        administrators.finish_lifts()   # the service is back
                self.assertEqual(self.state()['paused'], {})

    def test_a_record_that_could_not_be_changed_after_the_unlock_is_changed_by_the_job(self):
        self.done(C, administrators.pause, B, 'taken over by somebody')
        self.act(OWNER)
        administrators.lift(B)
        self.world.commit()
        with mock.patch.object(ownership, 'change', side_effect=ValueError):
            self.assertRaises(ValueError, request_log.then)
        self.assertIn('lifted', self.state()['paused'][B])
        self.later(minutes=6)
        with self.on_server():
            administrators.finish_lifts()
        self.assertEqual(self.state()['paused'], {})

    def test_a_new_pause_ends_a_lift_that_still_waits_and_its_key_is_locked_for_sure(self):
        from erpnext_drive_integrations.custom_hr import signin_service
        self.done(C, administrators.pause, B, 'taken over by somebody')
        with mock.patch.object(signin_service, 'lift_suspension', side_effect=signin_service.Unavailable('away')):
            self.act(OWNER)
            administrators.lift(B)
            self.world.commit()
            self.assertEqual(self.code(request_log.then), 'signin_service_error')
        with mock.patch.object(signin_service, 'suspend_key', side_effect=signin_service.Unavailable('away')):
            self.assertEqual(self.done(A, administrators.pause, B, 'seen again by somebody')['code'], 'partly')
        pause = self.state()['paused'][B]
        self.assertEqual((pause['by'], pause.get('lifted')), (A, None))
        self.calls.append(('lift', B))   # the unlocking whose answer was lost is carried out only now
        tries = []

        def suspends(user, why):
            tries.append(user)
            if len(tries) == 1:
                raise signin_service.Unavailable('away')
            self.calls.append(('suspend', user))
        with self.on_server(), mock.patch.object(signin_service, 'lift_suspension') as lifts, \
                mock.patch.object(signin_service, 'suspend_key', side_effect=suspends) as locks:
            for _ in range(3):
                administrators.finish_lifts()
        self.assertEqual((lifts.call_count, locks.call_count), (0, 2), 'until it is known, and not after')
        self.assertEqual(set(self.state()['paused'][B]), {'by', 'at', 'reason'})

    def incident(self, state, user=B):
        self.world.committed.setdefault('Presence Incident', {})['INC-1'] = {'user': user, 'state': state}

    def keys(self, user=B):
        """The locks and unlocks of this person's key, oldest first."""
        return [what for what, who, *_ in [c for c in self.calls if len(c) > 1] if who == user and what in ('suspend', 'lift')]

    def test_a_lift_leaves_the_key_locked_while_hrs_incident_stands(self):
        self.done(C, administrators.pause, B, 'taken over by somebody')
        self.incident('Suspended')
        self.assertEqual(self.done(OWNER, administrators.lift, B)['code'], 'done')
        self.assertEqual((self.state()['paused'], self.keys()), ({}, ['suspend']), 'the pause goes, the key stays locked')

    def test_an_incident_that_is_over_or_of_another_person_holds_no_key(self):
        for state, user in (('Lifted', B), ('Cleared', B), ('Open', B), ('Suspended', C)):
            with self.subTest(state=state, user=user):
                self.done(C if user == B else A, administrators.pause, B, 'taken over by somebody')
                self.incident(state, user)
                self.done(OWNER, administrators.lift, B)
                self.assertEqual((self.state()['paused'], self.keys()[-1]), ({}, 'lift'))

    def test_a_key_that_hr_suspends_while_it_is_unlocked_is_locked_again(self):
        from erpnext_drive_integrations.custom_hr import signin_service
        self.done(C, administrators.pause, B, 'taken over by somebody')

        def lifted(user, why):
            self.calls.append(('lift', user))
            self.incident('Suspended')
        with mock.patch.object(signin_service, 'lift_suspension', lifted):
            self.assertEqual(self.done(OWNER, administrators.lift, B)['code'], 'done')
        self.assertEqual((self.state()['paused'], self.keys()), ({}, ['suspend', 'lift', 'suspend']))

    def test_the_pause_stays_until_the_key_of_an_incident_is_known_to_be_locked(self):
        from erpnext_drive_integrations.custom_hr import signin_service
        away = signin_service.Unavailable('away')
        with mock.patch.object(signin_service, 'suspend_key', side_effect=away):
            self.done(C, administrators.pause, B, 'taken over by somebody')
            self.incident('Suspended')
            self.act(OWNER)
            administrators.lift(B)
            self.world.commit()
            self.assertEqual(self.code(request_log.then), 'signin_service_error')
        self.assertIn('lifted', self.state()['paused'][B])
        self.later(minutes=6)
        with self.on_server():
            administrators.finish_lifts()
        self.assertEqual((self.state()['paused'], self.keys()), ({}, ['suspend']))

    def test_the_job_locks_the_key_of_every_standing_pause_that_is_not_locked(self):
        from erpnext_drive_integrations.custom_hr import signin_service
        with mock.patch.object(signin_service, 'suspend_key', side_effect=signin_service.Unavailable('away')):
            self.assertEqual(self.done(C, administrators.pause, B, 'taken over by somebody')['code'], 'partly')
            with self.on_server():
                administrators.finish_lifts()
        self.assertEqual(self.keys(), [])
        with self.on_server():
            administrators.finish_lifts()
            administrators.finish_lifts()
        self.assertEqual((self.keys(), list(self.state()['paused'])), (['suspend'], [B]), 'once, and the pause stands')

    def test_a_person_without_an_account_there_is_not_reported_for_ever(self):
        from erpnext_drive_integrations.custom_hr import signin_service
        self.done(C, administrators.pause, B, 'taken over by somebody')
        logged = []
        with mock.patch.object(fake, 'log_error', lambda title=None, **_: logged.append(title)), self.on_server():
            none, found = signin_service.NoAccount('x'), {'return_value': 5}
            for error, others, lines in ((none, found, 0), (none, {'side_effect': none}, 1), (signin_service.Unavailable('away'), found, 1)):
                fake.cache.delete_value('p398:logged:' + B + ':The key of a paused administrator is not known to be locked')
                logged.clear()
                with mock.patch.object(signin_service, 'suspension', side_effect=error), mock.patch.object(signin_service, 'person_pk', **others):
                    administrators.finish_lifts()
                    administrators.finish_lifts()
                self.assertEqual(len(logged), lines, 'once an hour; nobody at all is seen there when our account may see nobody')

    def test_one_person_who_is_not_known_there_does_not_end_the_look_for_others(self):
        from erpnext_drive_integrations.custom_hr import signin_service
        unsure, none, away = signin_service.NotKnown('x'), signin_service.NoAccount('x'), signin_service.Unavailable('away')
        self.assertIsInstance(unsure, signin_service.Unavailable)
        for answers, seen, asked in (([unsure, 5], True, 2), ([none, 5], True, 2), ([away, 5], False, 1), ([unsure] * 9, False, None)):
            with mock.patch.object(signin_service, 'person_pk', side_effect=answers) as asks:
                self.assertIs(administrators._sees_somebody(B), seen)
            self.assertEqual(asks.call_count, asked or len({*ownership.users(), *self.state()['admins']} - {B}))

    def test_a_line_that_was_rolled_back_is_written_again(self):
        from erpnext_drive_integrations.custom_hr import signin_service
        logged = []
        with mock.patch.object(fake, 'log_error', lambda title=None, **_: logged.append(title)), self.on_server():
            for end in (fake.db.rollback, fake.db.commit, fake.db.commit):
                signin_service.log_hourly(B, 'a line of the test')
                end()
        self.assertEqual(len(logged), 2)

    def test_a_person_without_an_account_there_can_be_lifted(self):
        from erpnext_drive_integrations.custom_hr import signin_service
        gone = signin_service.NoAccount('x')
        self.done(C, administrators.pause, B, 'taken over by somebody')
        with mock.patch.object(signin_service, 'suspension', side_effect=gone), mock.patch.object(signin_service, 'lift_suspension', side_effect=gone):
            self.assertEqual(self.done(OWNER, administrators.lift, B)['code'], 'done')
        self.assertEqual(self.state()['paused'], {})

    def test_the_second_question_about_incidents_is_the_first_of_its_transaction(self):
        order, commit = [], fake.db.commit
        self.done(C, administrators.pause, B, 'taken over by somebody')
        self.act(OWNER)
        with mock.patch.object(fake.db, 'commit', lambda: (order.append('commit'), commit())), \
                mock.patch.object(presence, 'held_by_incident', lambda user: order.append('asks')):
            administrators._open_key(B)
        self.assertEqual(order.count('asks'), 2)
        self.assertEqual([order[n - 1] for n, each in enumerate(order) if each == 'asks'], ['commit'] * 2)

    def test_a_key_locked_by_the_job_while_the_pause_was_lifted_is_unlocked_again(self):
        from erpnext_drive_integrations.custom_hr import signin_service
        for incident, last in (('Lifted', 'lift'), ('Suspended', 'suspend')):
            with self.subTest(incident=incident):
                with mock.patch.object(signin_service, 'suspend_key', side_effect=signin_service.Unavailable('away')):
                    self.done(C, administrators.pause, B, 'taken over by somebody')

                def locks(user, why):
                    self.calls.append(('suspend', user))
                    if self.state()['paused']:   # the owner's lift is carried out in the middle of it
                        self.incident(incident)
                        with ownership.change() as state:
                            state['paused'].pop(B)
                        self.world.commit()
                with mock.patch.object(signin_service, 'suspend_key', locks), self.on_server():
                    administrators.finish_lifts()
                self.assertEqual((self.state()['paused'], self.keys()[-1]), ({}, last))

    def test_a_person_whose_lift_waits_may_be_paused_in_the_list_too(self):
        def may():
            self.act(A)
            return next(each['may_pause'] for each in administrators.people()['items'] if each['user'] == B)
        self.assertIs(may(), True)
        self.done(C, administrators.pause, B, 'taken over by somebody')
        self.assertIs(may(), False)
        self.act(OWNER)
        administrators.lift(B)
        self.world.commit()
        self.assertIs(may(), True)

    def test_a_step_that_failed_after_the_commit_lets_the_same_signature_pass_again(self):
        rid = '4f1c1a52-6f0e-4a63-9d5c-0c3b7f4f2a15'
        self.act(OWNER)
        presence.once_only('signed', OWNER, rid, 60)
        self.world.commit()   # and with it Frappe forgets what waited for a rollback
        fake.local.response = {}
        self.assertEqual(self.code(presence.once_only, 'signed', OWNER, rid, 60, 0, True), 'signature_used')
        presence.once_only('another', OWNER, rid, 60)
        request_log.after_stored(mock.Mock(side_effect=ValueError))
        self.assertRaises(ValueError, request_log.then)
        presence.once_only('another', OWNER, rid, 60, 0, True)

    def test_an_undone_call_is_never_gone_on_with(self):
        class Busy(Exception):
            pass
        from erpnext_drive_integrations.custom_hr import access, app_settings
        with mock.patch.object(fake, 'QueryDeadlockError', Busy, create=True):
            for error in (Busy, ValueError):
                self.act(OWNER)
                raises = mock.Mock(side_effect=error)
                with mock.patch.object(access, 'works_here', raises), mock.patch.object(fake, 'get_doc', raises), \
                        mock.patch.object(app_settings, 'alert', raises), mock.patch.object(window.personal_texts, 'agreed', return_value=True), \
                        mock.patch.object(window.personal_texts, 'text', return_value='x'):
                    for call in (lambda: window._works_here(A), lambda: window._tell([A], 'x'), lambda: ownership.tampering('x')):
                        if error is Busy:
                            self.assertRaises(Busy, call)
                        else:
                            call()   # its own fault stops nothing

    def test_a_record_type_that_cannot_be_read_is_taken_for_one_that_copies(self):
        with mock.patch.object(fake, 'get_meta', side_effect=ValueError, create=True):
            self.assertTrue(administrators._feeds('Some Type', 'employee', options='Employee'))
            self.act(A)
            self.assertEqual(self.code(administrators.guard_property, fake._dict(
                doc_type='Some Type', field_name='employee', property='options', value='Employee')), 'server_only')

    def test_a_lift_that_was_cut_short_is_finished(self):
        from erpnext_drive_integrations.custom_hr import signin_service
        self.done(C, administrators.pause, B, 'taken over by somebody')
        self.act(OWNER)
        administrators.lift(B)
        self.world.commit()   # and the server restarts here
        self.act(B)
        self.assertEqual(self.code(administrators.check_request), 'admin_paused', 'not half lifted')
        with self.on_server(), mock.patch.object(signin_service, 'lift_suspension') as lifts:
            administrators.finish_lifts()
            self.assertEqual(lifts.call_count, 0, 'its call may still be under way')
            self.later(minutes=5)
            administrators.finish_lifts()
            self.assertEqual(lifts.call_count, 1)
            administrators.finish_lifts()
        self.assertEqual((lifts.call_count, self.state()['paused']), (1, {}))

    def test_leaving_is_finished_with_the_same_id_after_a_commit_that_got_through(self):
        from erpnext_drive_integrations.custom_hr import owner_api
        rid, put, lost = '4f1c1a52-6f0e-4a63-9d5c-0c3b7f4f2a13', administrators._set_role, []

        def puts(user, give):
            put(user, give)
            if not lost:
                lost.append(user)
                held, fake.db._disable_transaction_control = fake.db._disable_transaction_control, 0
                self.world.commit()
                fake.db._disable_transaction_control = held
                self.another_call()
        alerts = len(self.world.alerts)
        self.act(A)
        with mock.patch.object(administrators, '_set_role', puts):
            self.assertEqual(self.code(owner_api.administrator_leave, request_id=rid), 'in_progress')
            self.assertEqual((self.roles(), A in self.state()['admins']), (set(), True), 'the role is off, the record not yet changed')
            self.act(A)
            administrators.check_request()
            self.assertEqual(self.done(A, owner_api.administrator_leave, request_id=rid)['code'], 'done')
            self.assertTrue(self.done(A, owner_api.administrator_leave, request_id=rid)['repeated'])
        self.assertEqual((A in self.state()['admins'], self.sealed()['marker'], self.world.alerts[alerts:]), (False, 'kept', []))

    def test_nobody_is_asked_to_hold_back_a_message_that_nobody_gets(self):
        self.slip(hold_back='An investigation')
        for employee in (f'EMP-{A}', None):
            self.world.committed['Salary Slip']['TOLD'] = {'employee': employee}
            case = self.asked(name='TOLD')
            self.world.notices.clear()
            self.done(HR, window.decide, case, True, 'An investigation')
            self.assertEqual(self.notes('asks not to tell'), [], employee)

    def test_only_the_owner_holds_it_back(self):
        from erpnext_drive_integrations.custom_hr import personal_told
        case = self.slip(hold_back='An investigation')
        self.assertEqual(self.looks(case), [], 'the owner is asked first')
        for user, code in ((HR, 'owner_only'), (A, 'owner_only'), (PERSON, 'owner_only')):
            self.act(user)
            self.assertEqual(self.code(personal_told.decide, case, True), code, user)
        for user in (A, PERSON):
            self.act(user)
            self.assertEqual(self.code(personal_told.ask, case, 'An investigation'), 'hr_head_only', user)
        self.act(OWNER)
        self.assertEqual([(m['case'], m['hold'], m['hold_reason']) for m in window.waiting()['messages']], [(case, 'asked', 'An investigation')])
        self.done(OWNER, personal_told.decide, case, True)
        self.assertEqual(self.ticks(days=13), [])
        self.world.notices.clear()
        self.ticks(days=2)
        again = [n for n in self.world.notices if 'still does not know' in n[1]]
        self.assertEqual([n[0] for n in again], [OWNER], 'asked again after 14 days')
        self.ticks(hours=1)
        self.assertEqual(len([n for n in self.world.notices if 'still does not know' in n[1]]), 1, 'once a day')
        self.done(OWNER, personal_told.decide, case, False)
        found = self.told()
        self.assertEqual([n[0] for n in found], [PERSON])
        self.assertRegex(found[0][1], r' on \d+ \w+ at \d\d:\d\d\. ', 'the date: that weekday is long ago')
        steps = [k.get('code') for a, k in self.pushed if a[0] == 'case']
        self.assertEqual([s for s in steps if s in ('hold_asked', 'held', 'released', 'told')], ['hold_asked', 'held', 'released', 'told'])

    def test_a_question_nobody_answers_holds_it_no_longer_than_the_case_is_open(self):
        case = self.slip(hold_back='An investigation')
        self.looks(case)
        self.assertEqual(self.ticks(minutes=30), [])
        self.assertEqual([n[0] for n in self.ticks(minutes=31)], [PERSON])

    def test_the_owners_own_yes_holds_it_at_once_and_an_unread_case_leaves_nothing(self):
        case = self.slip(f'EMP-{HR}', by=OWNER, hold_back='An investigation')
        self.assertEqual(self.state()['tell'][case]['hold'], 'held')
        self.ticks(hours=2)
        self.assertEqual(self.state()['tell'], {}, 'nobody read it')

    def test_the_app_shows_the_entry_to_who_may_answer_and_the_start_asks_no_other_service(self):
        from erpnext_drive_integrations.custom_hr import content_guard
        self.there = None   # the sign-in service does not answer
        for user, may in ((HR, True), (OWNER, True), (A, False), (PERSON, False)):
            self.assertIs(window.may_answer(user), may, user)
        with mock.patch.object(content_guard, 'read', lambda: {'people': {'u1': {'username': HR, 'email': HR, 'groups': ['*']}}, 'had': {}, 'v': 1}):
            self.assertIs(window.may_answer(HR), False, 'an administrator of the sign-in service')
        with mock.patch.object(content_guard, 'read', lambda: ownership.UNREADABLE), mock.patch.object(ownership, 'refuse', side_effect=AssertionError):
            self.assertIs(window.may_answer(HR), False, 'not known, and no refusal in the answer')
        self.world.committed['Employee'][f'EMP-{A}']['company_email'] = HR
        self.act(HR)
        self.assertIs(window.may_answer(HR), False, 'the second account of an administrator')

    def test_an_hr_heads_second_record_is_the_owners_too(self):
        self.world.committed['Employee'][f'EMP-{HR}']['cell_number'] = '+91 98765 43210'
        self.world.committed['Employee']['EMP-1'] = {'user_id': None, 'cell_number': '09876543210'}
        case = self.asked()
        self.act(HR)
        self.assertEqual(self.code(window.decide, case, True), 'owner_only')

    def test_nobody_answers_their_own_question(self):
        second = self.make_head('second@x')
        self.world.committed['Employee'][f'EMP-{A}']['company_email'] = second
        case = self.asked()
        self.assertNotIn((second, ASKED), self.world.notices)
        self.act(second)
        self.assertEqual(self.code(window.decide, case, True), 'own_request', 'a second account of who asked')
        self.world.committed['User'][A]['roles'].append(HEAD)
        self.act(A)
        self.assertEqual(self.code(window.decide, case, True), 'own_request')

    def test_the_owner_does_not_answer_their_own_question_either(self):
        case = self.done(A, window.ask, 'Salary Slip', 'SLIP-H', self.WHY)['case']
        self.world.committed['Employee'][f'EMP-{A}']['company_email'] = OWNER   # one person, as is seen only now
        self.act(OWNER)
        self.assertEqual(self.code(window.decide, case, True), 'own_request')

    def test_an_administrator_with_the_role_hr_head_is_refused_and_told(self):
        self.world.committed['User'][B]['roles'].append(HEAD)
        case = self.asked()
        self.assertNotIn((B, ASKED), self.world.notices)
        self.act(B)
        self.assertEqual(self.code(window.decide, case, True), 'administrator_no_approval')
        self.act(B)
        self.assertEqual(self.code(window.waiting), 'administrator_no_approval')
        self.world.committed['Employee'][f'EMP-{HR}']['company_email'] = B
        self.world.committed['Employee'][f'EMP-{B}']['company_email'] = 'other@x'
        self.act(HR)
        self.assertEqual(self.code(window.decide, case, True), 'administrator_no_approval', 'an administrator through another account')

    def test_without_an_hr_head_nobody_answers(self):
        waits = self.asked()
        self.world.committed['User'][HR]['enabled'] = 0
        self.world.committed['User'][B]['roles'].append(HEAD)
        self.act(A)
        self.assertEqual(self.code(window.ask, 'Salary Slip', 'SLIP-2', self.WHY), 'no_hr_head')
        self.world.committed['User'][HR]['roles'].remove(HEAD)
        for user, code in ((OWNER, 'hr_head_only'), (A, 'hr_head_only'), (HR, 'hr_head_only'), (B, 'administrator_no_approval')):
            self.act(user)
            self.assertEqual(self.code(window.decide, waits, True), code, user)

    def test_an_hr_head_whose_last_day_is_over_answers_nothing(self):
        waits = self.asked()
        self.world.committed['Employee'][f'EMP-{HR}']['relieving_date'] = '2020-01-31'
        self.act(HR)
        self.assertFalse(window.may_answer(HR))
        self.assertEqual(self.code(window.decide, waits, True), 'hr_head_only')
        self.act(A)
        self.assertEqual(self.code(window.ask, 'Salary Slip', 'SLIP-2', self.WHY), 'no_hr_head')

    def test_who_answers_is_asked_again_when_they_answer(self):
        case = self.asked()
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        self.world.committed['Employee']['EMP-1'] = {'user_id': PERSON}
        self.act(HR)
        self.assertEqual(self.code(window.decide, case, True), 'owner_only', 'the person became an HR Head meanwhile')

    def test_an_answer_never_opens_a_window(self):
        case = self.asked()
        self.world.committed['Personal Data Case'][case].update(kind='window', data_kinds='pay', days=7)
        for user in (HR, OWNER):
            self.act(user)
            self.assertEqual(self.code(window.decide, case, True), 'case_closed', user)

    def test_each_sees_what_they_answer(self):
        theirs, owners = self.asked(), self.done(A, window.ask, 'Salary Slip', 'SLIP-H', self.WHY)['case']
        pay = self.opened(user=B)
        self.act(HR)
        found = window.waiting()
        self.assertEqual(([each['name'] for each in found['waiting']], found['open'], found['roles'], found['kinds']), ([theirs], [], {}, []))
        self.assertNotIn('code', fake.local.response or {}, 'a look is no refusal')
        self.act(HR)
        self.assertEqual(self.code(window.finish, pay), 'case_unknown', 'a window is the owner\'s')
        self.act(OWNER)
        found = window.waiting()
        self.assertEqual(([each['name'] for each in found['waiting']], [each['name'] for each in found['open']]), ([owners], [pay]))
        self.act(PERSON)
        self.assertEqual(self.code(window.waiting), 'owner_only')
        self.done(HR, window.decide, theirs, True)
        self.done(HR, window.finish, theirs)
        self.act(A, 'qr')
        self.assertEqual(self.code(window.read, theirs), 'case_closed', 'the HR Head ended it')

    def test_whose_record_it_is_stands_only_where_one_answers(self):
        self.world.committed['Employee'].update({'EMP-1': {'employee_name': 'Some One'}, f'EMP-{HR}': dict(self.world.committed['Employee'][f'EMP-{HR}'], employee_name='The Head')})
        self.world.committed['Salary Slip']['SLIP-9'] = {'employees': [Row(doctype='Payroll Employee Detail', employee=e) for e in ('EMP-1', 'EMP-2')]}
        theirs, owners = self.asked(), self.done(A, window.ask, 'Salary Slip', 'SLIP-H', self.WHY)['case']
        several = self.done(A, window.ask, 'Salary Slip', 'SLIP-9', self.WHY)['case']
        self.opened(user=B)
        rows = lambda key: {each['record_name']: each['whose'] for each in window.waiting()[key]}
        self.act(HR)
        self.assertEqual(rows('waiting'), {'SLIP-1': 'Some One', 'SLIP-9': None}, 'none for several people')
        self.act(OWNER)
        self.assertEqual((rows('waiting'), rows('open')), ({'SLIP-H': 'The Head'}, {None: None}))
        self.done(HR, window.decide, theirs, True)
        self.done(HR, window.decide, several, True)
        self.done(OWNER, window.decide, owners, True)
        self.act(HR)
        self.assertEqual(rows('open'), {'SLIP-1': 'Some One', 'SLIP-9': None, 'SLIP-H': None}, "the HR Head's own: the owner answers it")
        self.act(OWNER)
        self.assertEqual(rows('open'), {'SLIP-1': None, 'SLIP-9': None, 'SLIP-H': 'The Head', None: None})
        self.act(A)
        self.assertNotIn('whose', str(window.mine()))

    def test_the_list_and_the_call_agree_on_who_may_end_it(self):
        self.world.committed['Salary Slip']['SLIP-9'] = {'employees': [Row(doctype='Payroll Employee Detail', employee=e) for e in ('EMP-1', 'EMP-2')]}
        said = {}
        for user in (HR, OWNER):
            theirs, several = self.asked(), self.done(A, window.ask, 'Salary Slip', 'SLIP-9', self.WHY)['case']
            owners, pay = self.done(A, window.ask, 'Salary Slip', 'SLIP-H', self.WHY)['case'], self.opened(user=B)
            for case, by in ((theirs, HR), (several, HR), (owners, OWNER)):
                self.done(by, window.decide, case, True)
            self.act(user)
            found = {each['name']: each for each in window.waiting()['open']}
            self.assertEqual(found[several]['whose'], None)
            said[user] = [found[case]['may_end'] if case in found else None for case in (theirs, several, owners, pay)]
            for case, each in found.items():
                self.act(user)
                with self.subTest(user=user, record=each['record_name']):
                    if each['may_end']:
                        self.assertEqual(window.finish(case)['state'], 'Ended')
                    else:
                        self.assertEqual(self.code(window.finish, case), 'case_unknown')
                self.world.rollback()
            for case in (theirs, several, owners, pay):
                self.done(OWNER, window.finish, case)
            self.act(HR)
            self.assertNotIn('may_end', str(window.waiting()['waiting']))
        self.assertEqual(said, {HR: [True, True, False, None], OWNER: [True] * 4})

    def test_what_is_over_is_not_in_the_list_and_the_list_closes_nothing(self):
        case, pay = self.asked(), self.opened(days=1, user=B)
        self.done(HR, window.decide, case, True)
        names = lambda: {each['name'] for each in window.waiting()['open']}
        self.act(OWNER)
        self.assertEqual(names(), {case, pay})
        self.later(minutes=61)
        for user, left in ((HR, set()), (OWNER, {pay})):
            self.act(user)
            self.assertEqual(names(), left, user)
        self.world.commit()
        self.assertEqual(self.world.committed['Personal Data Case'][case]['state'], 'Open', 'the ten-minute run closes it')
        self.assertIn(case, self.state()['open'])
        self.ticks(minutes=1)
        self.assertEqual(self.world.committed['Personal Data Case'][case]['state'], 'Ended')

    def test_the_list_says_how_long_a_record_opens(self):
        for setting, minutes in ((60, 60), (15, 15), (600, 60)):
            self.numbers['personal_case_minutes'] = setting
            self.act(HR)
            self.assertEqual(window.waiting()['minutes'], minutes)

    # ---------- the alert on the phone ----------
    def test_a_question_rings_on_the_phone_of_who_answers_and_names_nobody(self):
        case, owners = self.asked(), self.done(A, window.ask, 'Salary Slip', 'SLIP-H', self.WHY)['case']
        self.assertEqual(self.rang, [(HR, 'decide', 'Personal Data Case', case, {'reason': 'approval', 'state': 'Waiting'}),
                                     (OWNER, 'decide', 'Personal Data Case', owners, {'reason': 'approval', 'state': 'Waiting'})])
        self.opened(user=B)
        self.assertEqual(len(self.rang), 2, 'a window asks nobody')

    def test_the_alert_goes_with_the_question(self):
        for answer in (lambda case: self.done(HR, window.decide, case, True), lambda case: self.done(HR, window.decide, case, False),
                       lambda case: self.done(A, window.finish, case)):
            case = self.asked()
            self.assertEqual(self.ringing, {case: {HR}})
            answer(case)
            self.assertEqual(self.ringing, {})
            self.done(HR, window.finish, case)
        self.asked()
        self.later(days=8)
        with self.on_server():
            self.world.rollback()
            window.tick()
        self.assertEqual(self.ringing, {}, 'nobody answered it')

    def test_the_alert_follows_who_may_answer(self):
        case = self.asked()
        self.make_head('hari@x')
        with self.on_server():
            self.world.rollback()
            window.tick()
            window.tick()
        self.assertEqual((self.ringing, [each[0] for each in self.rang]), ({case: {HR, 'hari@x'}}, [HR, 'hari@x']), 'each once')
        self.world.committed['User'][HR]['roles'].remove(HEAD)
        with self.on_server():
            self.world.rollback()
            window.tick()
        self.assertEqual(self.ringing, {case: {'hari@x'}})

    def test_phones_that_cannot_be_told_stop_no_question(self):
        with mock.patch.object(notifications, 'notify', side_effect=RuntimeError), mock.patch.object(notifications, 'resolve', side_effect=RuntimeError):
            case = self.asked()
            self.done(HR, window.decide, case, True)
        self.assertEqual(self.world.committed['Personal Data Case'][case]['state'], 'Open')

    def test_what_can_be_asked(self):
        self.act(PERSON)
        self.assertEqual(self.code(window.ask, 'Salary Slip', 'SLIP-1', self.WHY), 'administrator_unknown')
        for args, code in ((('Salary Slip', 'SLIP-1', ' '), 'reason_needed'), (('User', A, self.WHY), 'record_type_not_personal'),
                           (('Salary Slip', 'SLIP-9', self.WHY), 'record_not_found')):
            self.act(A)
            self.assertEqual(self.code(window.ask, *args), code)
        self.asked()
        self.act(A)
        self.assertEqual(self.code(window.ask, 'Salary Slip', 'SLIP-1', self.WHY), 'case_waits_already')

    def test_a_record_that_is_open_already_is_not_asked_for_again(self):
        case = self.asked()
        self.done(HR, window.decide, case, True)
        rang = len(self.rang)
        self.act(A)
        self.assertEqual(self.code(window.ask, 'Salary Slip', 'SLIP-1', self.WHY), 'case_waits_already')
        self.assertEqual(len(self.rang), rang, 'nobody is asked twice')
        self.done(A, window.ask, 'Salary Slip', 'SLIP-2', self.WHY)      # another record
        self.done(B, window.ask, 'Salary Slip', 'SLIP-1', self.WHY)      # another administrator
        self.done(A, window.finish, case)
        again = self.done(A, window.ask, 'Salary Slip', 'SLIP-1', self.WHY)['case']      # over: asked anew
        self.done(HR, window.decide, again, True)
        self.later(minutes=61)
        self.done(A, window.ask, 'Salary Slip', 'SLIP-1', self.WHY)

    def test_a_try_with_a_number_that_does_not_exist_is_written_down(self):
        self.act(A)
        self.pushed.clear()
        self.assertEqual(self.code(window.ask, 'Salary Slip', 'SLIP-77', self.WHY), 'record_not_found')
        self.assertEqual(self.pushed, [(('refused', 'Salary Slip', 'SLIP-77', None), {'code': 'record_not_found'})])

    def test_asking_and_reading_need_the_own_computer_signed_in_with_the_key_phone(self):
        case = self.asked()
        self.done(HR, window.decide, case, True)
        calls = ((window.ask, 'Salary Slip', 'SLIP-2', self.WHY), (window.mine,), (window.read, case))

        def refused(code):
            def check(**_):
                fake.local.response['code'] = code
                raise fake.PermissionError(code)
            return mock.patch.object(computer_changes, 'require_admin_computer', check)
        read = len(self.pushed)
        for code in ('computer_only', 'sign_in_again'):
            with refused(code):
                for call in calls:
                    self.act(A)
                    self.assertEqual(self.code(*call), code, call[0].__name__)
                self.act(PERSON)
                self.assertEqual(self.code(window.mine), 'administrator_unknown', 'who is no administrator reads that')
        self.assertEqual(len(self.pushed), read, 'nothing was opened and nobody asked')
        with refused('computer_only'):
            self.done(A, window.finish, case)     # it only takes away: from anywhere
        self.assertEqual(self.world.committed['Personal Data Case'][case]['state'], 'Ended')

    def test_the_real_check_of_the_computer_stands_behind_it(self):
        from erpnext_drive_integrations.portal import mobile, sso
        case = self.asked()
        self.done(HR, window.decide, case, True)
        real = REAL_CHECK
        day = {'device': 'qr', 'created': 1}
        for name, token, record, late, code in (('the app', object(), day, False, 'computer_only'), ('no sign-in with the key phone', None, None, False, 'computer_only'),
                                                ("a phone's browser", None, {'device': 'phone'}, False, 'computer_only'), ('too long ago', None, day, True, 'sign_in_again'),
                                                ('the own computer', None, day, False, None)):
            with self.subTest(name), mock.patch.object(computer_changes, 'require_admin_computer', real), mock.patch.object(mobile, 'token_binding_now', lambda: token), \
                    mock.patch.object(fake, 'get_request_header', lambda *a: None, create=True), mock.patch.object(sso, 'session_subject', lambda: record and 'sub'), \
                    mock.patch.object(sso, 'current_record', lambda: record), mock.patch.object(computer_changes, '_too_long_ago', lambda row: late):
                self.act(A, 'qr')
                if code:
                    self.assertEqual(self.code(window.read, case), code)
                else:
                    self.assertEqual(window.read(case)['record_name'], 'SLIP-1')

    def test_what_waits_is_read_at_the_own_computer_too(self):
        from erpnext_drive_integrations.custom_hr import personal_api
        case = self.asked()
        for user in (HR, OWNER):
            self.act(user)
            with mock.patch.object(computer_changes, 'require_admin_computer', side_effect=fake.PermissionError('computer_only')) as check, \
                    self.assertRaises(fake.PermissionError):
                personal_api.waiting()
            check.assert_called_once_with(heads=True, owner=True)
        self.act(HR)
        with mock.patch.object(computer_changes, 'require_admin_computer', return_value=(HR, {})):
            self.assertEqual([row['name'] for row in personal_api.waiting()['waiting']], [case])

    def test_the_end_has_its_zone_and_the_seconds_left_and_the_record_its_person(self):
        self.world.committed['Employee']['EMP-1'] = {'employee_name': 'Some One'}
        case = self.asked()
        self.done(HR, window.decide, case, True)
        self.later(minutes=20)
        self.act(A)
        found, (row,) = window.read(case), window.mine()['cases']
        end = ownership.when(ownership.readable()['open'][case]['until'])
        for each in (found, row):
            until = datetime.datetime.fromisoformat(each['until'])
            self.assertIsNotNone(until.tzinfo)
            self.assertEqual((until, each['left_s']), (end.replace(microsecond=0), 40 * 60))
        self.assertEqual(found['whose'], 'Some One')
        self.world.committed['Salary Slip']['SLIP-9'] = {'employees': [Row(doctype='Payroll Employee Detail', employee=e) for e in ('EMP-1', 'EMP-2')]}
        several = self.done(A, window.ask, 'Salary Slip', 'SLIP-9', self.WHY)['case']
        self.done(HR, window.decide, several, True)
        self.act(A)
        self.assertIsNone(window.read(several)['whose'], 'about several people')
        self.assertNotIn('whose', str(window.mine()), 'the list names nobody')

    def test_the_list_says_who_closed_it(self):
        def said(case):
            self.act(A)
            row = next(row for row in window.mine()['cases'] if row['name'] == case)
            return row['state'], row['closed_by'], row['closed_by_name'], row['until'], row['left_s']
        head = ownership.full_name(HR)
        case = self.asked()
        self.assertEqual(said(case), ('Waiting', None, None, None, None))
        self.done(A, window.finish, case)
        self.assertEqual(said(case), ('Ended', 'you', None, None, None))
        case = self.asked()
        self.done(HR, window.decide, case, False)
        self.assertEqual(said(case), ('Refused', 'other', head, None, None))
        case = self.asked()
        self.done(HR, window.decide, case, True)
        self.done(HR, window.finish, case)
        self.assertEqual(said(case), ('Ended', 'other', head, None, None))
        case = self.asked()
        self.done(HR, window.decide, case, True)
        self.later(minutes=61)
        self.done(A, window._end_what_is_over, A)     # their own request came upon it: not their act
        self.assertEqual(said(case), ('Ended', 'system', None, None, None))

    def test_a_changed_row_opens_nothing(self):
        case = self.asked()
        self.world.committed['Personal Data Case'][case].update(state='Open')
        self.act(A, 'qr')
        self.assertEqual(self.code(window.read, case), 'case_closed')

    # ---------- the window ----------
    def test_the_owner_opens_it_for_the_kinds_named_and_seven_days(self):
        case = self.opened()
        self.assertEqual(self.roles(), {'System Manager', window.ROLES['pay']})
        self.act(A, 'qr')
        self.assertEqual((window.live(A, 'pay'), window.live(A, 'leave'), window.live(B)), (True, False, False))
        self.assertEqual(window.window_of(A), case)
        self.later(days=6, hours=23)
        self.act(A, 'qr')
        self.assertTrue(window.live(A, 'pay'))
        self.later(hours=2)
        self.act(A, 'qr')
        self.assertFalse(window.live(A, 'pay'), 'over by itself, before any job ran')

    def test_nobody_else_opens_one_and_no_limit_is_passed(self):
        for user in (A, B, PERSON):
            self.act(user)
            self.assertEqual(self.code(window.open_window, A, 'pay', 7, self.WHY), 'owner_only', user)
        self.numbers['personal_window_most_days'] = 90
        for args, code in (((A, 'pay', 15, self.WHY), 'days_not_allowed'), ((A, 'pay', 0, self.WHY), 'days_not_allowed'),
                           ((A, 'pay', '1e1', self.WHY), 'days_not_allowed'), ((A, '', 7, self.WHY), 'kinds_needed'),
                           ((A, 'pay,mail', 7, self.WHY), 'kinds_needed'), ((PERSON, 'pay', 7, self.WHY), 'administrator_unknown'),
                           ((A, 'pay', 7, ''), 'reason_needed')):
            self.act(OWNER)
            self.assertEqual(self.code(window.open_window, *args), code, args)

    def test_it_is_never_made_longer(self):
        self.opened()
        self.act(OWNER)
        self.assertEqual(self.code(window.open_window, A, 'leave', 7, self.WHY), 'window_open_already')

    def test_the_end_takes_the_role_and_asks_the_hr_head(self):
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        case = self.opened()
        self.act(B, 'qr')
        self.assertEqual(self.code(window.finish, case), 'case_unknown', 'another administrator')
        self.act(A, 'qr')
        window.finish(case)
        self.world.commit()
        self.assertEqual(self.roles(), {'System Manager'})
        told = [each for each in self.world.notices if 'window' in each[1]]
        self.assertEqual([told[0][0], *told[1:]], [A, (A, 'Your window is closed.'), *((head, CHECK) for head in sorted((HR, PERSON)))], 'the owner gets none')
        self.assertRegex(told[0][1], r'^The window is open for you until \d+ \w+: Pay\.$')
        self.assertEqual(self.world.committed['Personal Data Case'][case]['state'], 'Ended')
        self.act(A, 'qr')
        self.assertFalse(window.live(A))

    def test_each_message_about_a_window_goes_once_and_to_no_head_who_left(self):
        for user, staff in (('gone@x', {'status': 'Left'}), ('off@x', {'status': 'Active', 'relieving_date': '2020-01-31'})):
            self.make_head(user)
            self.world.committed['Employee'][f'EMP-{user}'] = {'name': f'EMP-{user}', 'user_id': user, **staff}
        case = self.opened()
        self.act(OWNER)
        self.assertEqual(self.code(window.open_window, A, 'pay', 7, self.WHY), 'window_open_already')
        self.world.rollback()
        for time in ({'days': 8}, {}, {'minutes': 10}):   # the job, again at once, and the next one
            self.ticks(**time)
        self.act(A, 'qr')
        window.before_work()
        self.done(OWNER, window.finish, case)
        self.assertEqual([each for each in self.world.notices if 'closed' in each[1]], [(A, 'Your window is closed.'), (HR, CHECK)])
        self.assertEqual(len([each for each in self.world.notices if 'is open' in each[1]]), 1)
        self.world.notices.clear()
        with mock.patch.object(access, 'works_here', lambda user: user == 'gone@x'):   # the one rule for everybody
            self.assertEqual(window._heads(), ['gone@x'])
        with mock.patch.object(access, 'works_here', side_effect=ValueError):
            self.assertEqual(sorted(window._heads()), sorted((HR, 'gone@x', 'off@x')), 'a fault does not stop the end, and nobody is missed')

    def test_the_first_request_after_the_end_takes_the_role_before_anything_runs(self):
        self.opened()
        self.later(days=8)
        self.act(A, 'qr')
        window.before_work()
        self.assertEqual(self.roles(), {'System Manager'})

    def test_the_ten_minute_job_ends_it_and_takes_a_role_nothing_explains(self):
        self.opened()
        self.world.committed['User'][B]['roles'].append(window.ROLES['leave'])
        self.later(days=8)
        with self.on_server():
            fake.session.user = 'Administrator'
            window.tick()
            self.world.commit()
        self.assertEqual((self.roles(A), self.roles(B)), ({'System Manager'}, {'System Manager'}))

    def test_a_paused_or_removed_administrator_has_nothing_open(self):
        self.opened()
        self.done(OWNER, administrators.remove, A)
        self.act(A, 'qr')
        self.assertFalse(window.live(A))
        self.assertTrue(window.over(A))

    def test_nobody_gives_the_role_and_saving_the_account_keeps_an_open_one(self):
        self.act(A, 'qr')
        doc = fake.get_doc('User', A)
        doc.append('roles', {'role': window.ROLES['pay']})
        self.assertIn(self.code(doc.save), ('owner_phone_only', 'administrator_protected'))
        self.act(OWNER)
        self.assertEqual(self.code(personal_roles.set_role, A, window.ROLES['pay'], 'add'), 'role_not_allowed')
        self.opened()
        self.act(A, 'qr')
        fake.get_doc('User', A).save()
        self.world.commit()
        self.assertIn(window.ROLES['pay'], self.roles())

    def test_a_running_import_stops_at_the_end(self):
        self.opened()
        fake.flags['in_import'] = True
        self.addCleanup(fake.flags.pop, 'in_import', None)
        self.act(A, 'qr')
        window.guard_import(Row(doctype='Salary Slip'))
        self.assertEqual(self.code(window.guard_import, Row(doctype='Leave Application')), 'window_closed', 'a kind not opened')
        self.later(days=8)
        self.act(A, 'qr')
        self.assertEqual(self.code(window.guard_import, Row(doctype='Salary Slip')), 'window_closed')

    def test_pay_and_import_files_follow_the_window(self):
        from erpnext_drive_integrations.custom_hr import pay_privacy
        slip, own = Row(doctype='Salary Slip', employee='EMP-1'), Row(doctype='Data Import', reference_doctype='Salary Slip', owner=A)
        self.act(A, 'qr')
        with mock.patch.object(personal_data, 'own_employees', lambda user: []), mock.patch.object(pay_privacy, 'own_employees', lambda user: []):
            self.assertEqual((pay_privacy.query(A, 'Salary Slip'), bool(pay_privacy.has_permission(slip, 'read', A)),
                              bool(personal_data.kept_permission(own, 'read', A))), ('1=0', False, False))
            self.opened()
            self.act(A, 'qr')
            self.assertEqual((pay_privacy.query(A, 'Salary Slip'), bool(pay_privacy.has_permission(slip, 'read', A)),
                              bool(personal_data.kept_permission(own, 'read', A))), ('', True, True))
            self.assertFalse(personal_data.kept_permission(Row(own, reference_doctype='Leave Application'), 'read', A))
            self.assertFalse(personal_data.kept_permission(Row(own, owner=B), 'read', A), "another's file")
            self.assertFalse(personal_data.sees_all(A), 'copies, faces and everything else stay closed')

    def test_the_hr_head_answers_from_a_computer_too(self):
        from erpnext_drive_integrations.custom_hr import computer_changes
        case, owners, kept = self.asked(), self.done(A, window.ask, 'Salary Slip', 'SLIP-H', self.WHY)['case'], []
        with mock.patch.object(computer_changes, 'require_admin_computer', lambda **_: (fake.session.user, {})), \
                mock.patch.object(computer_changes, 'keep', lambda *a: kept.append(a) or {'change': 'x'}):
            for user, which, code in ((A, case, 'hr_head_only'), (OWNER, case, 'hr_head_only'), (HR, owners, 'owner_only')):
                self.act(user, 'qr')
                self.assertEqual(self.code(window.question, which), code, user)
            self.act(HR, 'qr')
            self.assertEqual(self.code(window.question, None, A, 'pay', 7, self.WHY), 'owner_only', 'no window')
            self.done(HR, window.question, case)
        change = Row(setting_page=kept[0][2], setting_key=case, new_value=kept[0][5])
        self.act(A)
        self.assertEqual(self.code(window.approve, change, A, ''), 'hr_head_only')
        self.done(HR, window.approve, change, HR, '')
        self.act(A, 'qr')
        self.assertEqual(window.read(case)['record_name'], 'SLIP-1')

    def test_the_question_on_the_owners_computer_is_what_the_phone_signs(self):
        kept, computer = [], {'hash': 'h' * 64}
        from erpnext_drive_integrations.custom_hr import computer_changes
        with mock.patch.object(computer_changes, 'require_admin_computer', lambda **_: (fake.session.user, computer)), \
                mock.patch.object(computer_changes, 'keep', lambda *a: kept.append(a) or {'change': 'x'}):
            self.act(A, 'qr')
            self.assertEqual(self.code(window.question, None, A, 'pay', 7, self.WHY), 'owner_only')
            self.act(OWNER, 'qr')
            window.question(None, A, 'pay', 3, self.WHY)
            self.world.commit()
        _user, _record, page, key, before, value, reason = kept[0]
        self.assertEqual((page, before, reason), ('personal_data', '', self.WHY))
        self.assertIn('3 days', value)
        self.assertEqual(self.roles(), {'System Manager'}, 'the question opens nothing')
        change = Row(setting_page=page, setting_key=key, new_value=value)
        self.world.committed['Personal Data Case'][key]['days'] = 14
        self.act(OWNER)
        with mock.patch.dict(sys.modules):
            from erpnext_drive_integrations.custom_hr import admin_phone
            with mock.patch.object(admin_phone, 'refuse_changed', side_effect=fake.ValidationError('changed')):
                self.assertRaises(fake.ValidationError, window.approve, change, OWNER, '')
        self.world.rollback()
        self.world.committed['Personal Data Case'][key]['days'] = 3
        self.act(A)
        self.assertEqual(self.code(window.approve, change, A, ''), 'owner_only')
        self.done(OWNER, window.approve, change, OWNER, '')
        self.assertIn(window.ROLES['pay'], self.roles())

    def test_every_refusal_of_these_calls_is_a_sentence(self):
        """Every code that personal_window.py and personal_told.py refuse with, by name in the source."""
        import re
        from erpnext_drive_integrations.custom_hr import personal_texts, personal_window
        folder, seen = Path(personal_window.__file__).parent, set()
        for name in ('personal_window.py', 'personal_told.py', 'personal_data.py', 'personal_who.py'):
            source = (folder / name).read_text(encoding='utf-8')
            for whose, code in re.findall(r"(\w+(?:\(\))?\.)?refuse\('(\w+)'", source):
                theirs = whose in ('ownership.', 'administrators.')
                said = owner_rules.text(code) if theirs else personal_texts.refusal(code, name='Ravi', most=14)
                self.assertRegex(said, r'^[A-Z].* .*\.$', (name, code))
                seen.add(code)
        self.assertLessEqual({'administrator_unknown', 'days_not_allowed', 'window_open_already', 'kinds_needed', 'case_closed', 'owner_only', 'server_only'}, seen)
        for code in re.findall(r"return '(\w+)'", (folder / 'personal_window.py').read_text(encoding='utf-8').split('def _why_not')[1].split('def _may_answer')[0]):
            self.assertIn(' ', personal_texts.refusal(code) if code != 'owner_only' else owner_rules.text(code), code)

    def test_what_the_owner_and_the_administrator_read_when_it_is_refused(self):
        said = []
        with mock.patch.object(presence, 'refuse', side_effect=lambda text, code, exc=None: said.append((code, text)) or (_ for _ in ()).throw(fake.PermissionError(code))):
            self.opened()
            self.act(OWNER)
            for args in ((A, ['pay'], 7), (PERSON, ['pay'], 7), (B, ['pay'], 99)):
                self.assertRaises(fake.PermissionError, window._window, *args)
                self.world.rollback()
            self.act(PERSON)
            self.assertRaises(fake.PermissionError, window.mine)
        self.assertEqual(said, [('window_open_already', 'Anna already has an open window. Nothing was changed.'), ('administrator_unknown', f"{self.world.committed['User'][PERSON].get('full_name') or PERSON} is not an active administrator any more. Nothing was changed."),
                                ('days_not_allowed', 'At most 14 days are allowed. Nothing was changed.'), ('administrator_unknown', 'Only the admin can do this.')])
        self.assertNotIn('notice_', str(self.world.notices))

    def test_the_phone_shows_exactly_the_kinds_that_are_opened(self):
        from erpnext_drive_integrations.custom_hr import computer_changes
        kept = []
        with mock.patch.object(computer_changes, 'require_admin_computer', lambda **_: (fake.session.user, {})), \
                mock.patch.object(computer_changes, 'keep', lambda *a: kept.append(a) or {'change': 'x'}):
            self.done(OWNER, window.question, None, A, 'employees', 7, self.WHY)
        case, shown = kept[0][3], kept[0][5]
        row = self.world.committed['Personal Data Case'][case]
        for written, names in (('leave,pay', 'Leave and attendance, Pay'), (' pay ,leave', 'Leave and attendance, Pay'), ('leave;pay', None),
                               ('leave,pay,all', None), ('leave,,pay', None), ('', None), (None, None)):
            with self.subTest(written):   # straight into the database, in both rows
                row['data_kinds'] = written
                change = Row(setting_page='personal_data', setting_key=case, new_value=shown.replace('Employees', names or ''))
                self.act(OWNER)
                if names:
                    self.assertEqual(window.about(change)[0], 'Open a window for data moving')
                    self.assertEqual(window._window(A, written, 7)[1], ['leave', 'pay'])
                else:
                    self.assertEqual(self.code(window.about, change), 'kinds_needed')
                    self.assertEqual(self.code(window.approve, change, OWNER, ''), 'kinds_needed')

    def test_only_a_linking_that_was_part_of_moving_in_gives_no_line(self):
        staff, now = self.world.committed['Employee'][f'EMP-{PERSON}'], gates.NOW[0]
        days = lambda n: now - datetime.timedelta(days=n)
        change = lambda n, old, new, by=HR: {f'V-{n}': {'ref_doctype': 'Employee', 'docname': f'EMP-{PERSON}', 'owner': by, 'creation': days(n),
                                                        'data': json.dumps({'changed': [['user_id', old, new]]})}}
        opened = {'W': {'name': 'W', 'kind': 'window', 'state': 'Ended', 'administrator': A, 'data_kinds': 'employees, pay', 'opened_at': days(21), 'closed_at': days(19),
                        'ends_at': days(14)}}
        no_window = {'W': dict(opened['W'], data_kinds='pay')}
        new = ['line_record_new_account']
        self.handed_over(40)
        in_window = change(20, None, PERSON, A)
        for name, made, by, windows, versions, lines in (
                ('made in set-up, first linked 2 days ago', 50, HR, {}, change(2, None, PERSON), new),
                ('all in set-up', 50, HR, {}, change(45, None, PERSON), []), ('set-up, made with the account', 50, HR, {}, {}, []),
                ('put right in set-up', 50, HR, {}, {**change(48, None, 'x@x'), **change(45, 'x@x', PERSON)}, []),
                ('made in set-up, first linked by an administrator without a window', 50, HR, {}, change(2, None, PERSON, A), new),
                ('all in a window', 20, A, opened, in_window, []), ('linked in a window', 300, HR, opened, in_window, []),
                ('made in a window, first linked after it', 20, A, opened, change(18, None, PERSON, A), new),
                ('made in a window, first linked by somebody else', 20, A, opened, change(20, None, PERSON), new),
                ('changed in a window', 50, HR, opened, {**change(45, None, 'x@x'), **change(20, 'x@x', PERSON, A)}, new),
                ('taken off and linked again in a window', 50, HR, opened, {**change(45, None, PERSON), **change(21, PERSON, None, A), **in_window}, new),
                ('a window for pay', 300, HR, no_window, in_window, new), ('changed after the first', 50, HR, {}, {**change(45, None, 'x@x'), **change(10, 'x@x', PERSON)}, new),
                ('the first long ago', 300, HR, {}, {**change(200, None, 'x@x'), **change(10, 'x@x', PERSON)}, new),
                ('made after set-up', 30, HR, {}, {}, new)):
            with self.subTest(name):
                staff.update(creation=days(made), owner=by)
                self.world.committed['Version'] = versions
                self.world.committed['Personal Data Case'].update(windows)
                case = self.slip()
                self.assertEqual([n[0] for n in self.looks(case)], [PERSON])
                self.assertEqual(self.codes(minutes=5), lines)
                self.world.committed['Personal Data Case'].pop('W', None)
                with ownership.change() as state:
                    state['tell_lines'] = []
                self.world.commit()

    def test_the_end_of_set_up_of_a_rebuilt_record_counts_for_nothing(self):
        staff, now = self.world.committed['Employee'][f'EMP-{PERSON}'], gates.NOW[0]
        days = lambda n: now - datetime.timedelta(days=n)
        staff.update(creation=days(50), owner=HR)
        self.world.committed['Version'] = {'V': {'ref_doctype': 'Employee', 'docname': f'EMP-{PERSON}', 'owner': HR, 'creation': days(10),
                                                 'data': json.dumps({'changed': [['user_id', None, PERSON]]})}}
        self.handed_over(5)   # the day of the rebuilding: set-up may have ended long before the linking
        for rebuilt, lines in ((False, []), (True, ['line_record_new_account'])):
            with ownership.change() as state:
                state.update(rebuilt=rebuilt, tell_lines=[])
            self.world.commit()
            self.looks(self.slip())
            self.assertEqual(self.codes(minutes=5), lines, rebuilt)

    def test_no_internal_name_reaches_the_phone(self):
        from erpnext_drive_integrations.custom_hr import computer_changes, personal_texts
        kept, case = [], self.asked()
        with mock.patch.object(computer_changes, 'require_admin_computer', lambda **_: (fake.session.user, {})), \
                mock.patch.object(computer_changes, 'keep', lambda *a: kept.append(a) or {'change': 'x'}):
            self.done(HR, window.question, case)
            self.done(OWNER, window.question, None, A, 'pay,leave', 1, self.WHY)
        record, opening = (Row(setting_page=each[2], setting_key=each[3], new_value=each[5]) for each in kept)
        self.assertEqual(window.about(record)[0], 'Anna asks to read one personal record.')
        self.assertEqual(window.about(opening), ('Open a window for data moving', '', None))
        self.assertEqual(opening.new_value, f'Anna ({A})\nLeave and attendance, Pay\n1 day')
        until = gates.NOW[0] + datetime.timedelta(days=1)
        self.assertEqual((window.heading(opening), window.line(opening), window.heading(record), window.line(record)),
                         ('Open this window?', f'Anna may work with personal records until {until.day} {until:%B}: Leave and attendance, Pay.', 'Read one personal record', None))

    def test_what_the_owner_can_choose_on_the_page(self):
        from erpnext_drive_integrations.custom_hr import computer_changes
        case = self.opened(user=B)
        with mock.patch.object(computer_changes, 'require_admin_computer', lambda **_: (fake.session.user, {})):
            for user in (A, HR):
                self.act(user, 'qr')
                self.assertEqual(self.code(window.choices), 'owner_only')
            self.act(OWNER, 'qr')
            found = window.choices()
            self.assertEqual((found['kinds'], found['days'], found['most_days']), (['employees', 'leave', 'pay'], 7, 14))
            self.assertEqual({A, B} - {each['user'] for each in found['administrators']}, set())
            self.assertEqual([(each['case'], each['user']) for each in found['open']], [(case, B)])
            self.world.committed['User'][A]['enabled'] = 0
            self.world.rollback()
            self.later(days=8)
            self.act(OWNER, 'qr')
            found = window.choices()
            self.assertNotIn(A, [each['user'] for each in found['administrators']])
            self.assertEqual(found['open'], [], 'over')

    def test_the_template_with_records_needs_the_right_to_export(self):
        with mock.patch.object(fake, 'has_permission', lambda doctype, right, **_: right != 'export', create=True), \
                mock.patch.dict(sys.modules, {'frappe.core': types.ModuleType('frappe.core'), **{
                    'frappe.core.doctype' + rest: types.ModuleType('frappe.core.doctype' + rest) for rest in ('', '.data_import')},
                    'frappe.core.doctype.data_import.data_import': types.SimpleNamespace(download_template=lambda *a: 'file')}):
            self.act(A, 'qr')
            self.assertEqual(self.code(window.download_template, 'Employee', None, 'all'), 'export_not_allowed')
            self.assertEqual(window.download_template('Employee', None, 'blank_template'), 'file')
            self.assertEqual(window.download_template('Item', None, 'all'), 'file')

    def test_the_hooks_name_every_personal_type(self):
        self.assertEqual(set(personal_hooks.TYPES), {*rules.TYPES, 'Employee'})


class ANewSite(OwnerSite):
    """Until there is an owner, no administrator brings personal records in (owner, 27 December 2026)."""
    def test_administrators_wait_for_the_owner_and_the_hr_head_does_not(self):
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        new, load = Row(doctype='Employee'), Row(doctype='Data Import', reference_doctype='Salary Slip')
        for user in (A, 'Administrator'):
            for doc in (new, load):
                self.act(user, 'qr', app=False)
                self.assertEqual(self.code(window.guard_new_site, doc), 'owner_needed', (user, doc))
        self.act(A, 'qr')
        window.guard_new_site(Row(doctype='Data Import', reference_doctype='Item'))
        self.act(PERSON, 'qr')
        window.guard_new_site(new)
        self.world.committed['User'][A]['roles'].append(HEAD)   # does HR's work on a site that runs already
        self.act(A, 'qr')
        window.guard_new_site(new)
        self.world.committed['User'][A]['roles'].remove(HEAD)
        with self.on_server():
            fake.session.user = 'Administrator'
            window.guard_new_site(new)
        self.make_owner()
        self.act(A, 'qr')
        window.guard_new_site(new)


class TheOtherApps(OwnerSite):
    """P403: India Payroll's tax papers and fields, and the text of reports Frappe keeps in its Access Log."""
    PAPERS = ('Form 16', 'TDS Return', 'TDS Challan')

    def setUp(self):
        super().setUp()
        readable_types(self)
        self.make_owner()

    def test_the_tax_papers_are_pay(self):
        from erpnext_drive_integrations.custom_hr import personal_people
        for paper in self.PAPERS:
            self.assertEqual(rules.KIND_OF.get(paper), 'pay', paper)
            self.assertIn(paper, personal_hooks.BY_PERSON)
            self.assertTrue(rules.reads_personal(f'select 1 from `tab{paper}`'))
            with mock.patch.object(personal_people, '_wide', lambda *a: False):
                self.assertEqual(personal_people.query(A, paper), "(`tabForm 16`.`employee` IN ('EMP-anna@x'))" if paper == 'Form 16' else '1=0', 'their own at most')
                self.assertFalse(personal_people.has_permission(Row(doctype=paper, employee='EMP-1', owner=A, creation='x'), 'read', A))
        self.assertTrue(rules.reads_personal('select pan from `tabTDS Return Deductee`'))

    def test_only_the_owner_gives_the_role_that_reads_them(self):
        """So the wizard's first administrator, who gets every role, does not keep it."""
        rows = [Row(parent='Form 16', role='Payroll Manager', permlevel=0, read=1)]
        real = fake.get_all

        def get_all(kind, *args, filters=None, **more):
            if kind == 'Custom DocPerm':
                return [row for row in rows if row.parent in filters['parent'][1]] if isinstance(filters.get('parent'), list) else []
            return real(kind, *args, filters=filters, **more)
        with mock.patch.object(fake, 'get_all', get_all):
            self.act(A, 'qr')
            self.assertIn('Payroll Manager', personal_roles.opening_roles())
            doc = Account(self.world, 'new@x', {'enabled': 1, 'roles': ['System Manager', 'Payroll Manager', 'Stock User']})
            personal_roles.strip(doc)
            self.assertEqual({row.get('role') for row in doc.get('roles')}, {'System Manager', 'Stock User'})
            self.act(A, 'qr')
            self.world.committed['User'][A]['roles'].append('Payroll Manager')   # held since before this release
            self.world.rollback()
            self.assertEqual(personal_roles.affected(), {A: ['Payroll Manager']})

    def test_a_new_administrator_keeps_no_role_that_opens_payments_or_people(self):
        """The wizard hands out every role there is, those of the payment apps too."""
        off = ['Online Payments Authorizer', 'Bank Account Manager', 'Bank Account User', 'RazorpayX Integration Manager', 'Accounts User',
               'Field Supervisor', 'Field Attendance Approver', 'Field Attendance Verifier', 'Leave Approver', 'Expense Approver']
        self.act(A, 'qr')
        doc = Account(self.world, 'new@x', {'enabled': 1, 'roles': ['System Manager', 'Employee', 'Stock User', *off]})
        personal_roles.strip(doc)
        self.assertEqual({row.get('role') for row in doc.get('roles')}, {'System Manager', 'Employee', 'Stock User'})
        for role in off[:4]:
            self.act(A, 'qr')
            self.assertEqual(self.code(self.account_of(A, role).save), 'owner_phone_only', role)
            self.act(A, 'qr')
            self.account_of(PERSON, role).save()   # who pays people gets it as before

    def account_of(self, name, role):
        doc = Account(self.world, name)
        doc.set('roles', [Row(role=r) for r in [*self.world.committed['User'][name]['roles'], role]])
        return doc

    def test_the_fields_of_india_payroll_have_the_level_of_pay(self):
        for field in ('uan_number', 'pf_name', 'esic_card_no', 'payment_mode', 'account_type'):
            self.assertEqual(rules.EMPLOYEE_LEVELS.get(field), rules.PAY_LEVEL, field)
            self.assertTrue(rules.hidden_field('Employee', field))

    def test_a_personal_field_made_later_has_its_level_at_once(self):
        """Frappe HR makes these fields with the first company in India: in the wizard, or over the web on a site that began elsewhere."""
        for field, level in (('pan_number', 1), ('health_insurance_no', 2)):
            for given in (None, 0, 5):
                doc = self.field(fieldname=field, permlevel=given)
                self.act(A, 'qr')
                self.world.event('Custom Field', 'before_validate', doc)
                self.assertEqual(doc['permlevel'], level)
                self.world.event('Custom Field', 'validate', doc)
            self.act(A, 'qr')
            self.assertEqual(self.code(self.world.event, 'Custom Field', 'validate', Row(dt='Employee', fieldname=field, permlevel=0)), 'server_only')
            self.act(A, 'qr')
            self.assertEqual(self.code(self.world.event, 'Custom Field', 'on_trash', Row(dt='Employee', fieldname=field, permlevel=level)), 'server_only')

    def field(self, before=None, **values):
        """A Custom Field as Frappe hands it to the hooks: `before` is what is stored, None for a new one."""
        class Field(Row):
            set = Row.__setitem__

            def is_new(self):
                return before is None

            def get_doc_before_save(self):
                return before
        return Field({'dt': 'Employee', 'fieldname': 'pan_number', 'fieldtype': 'Data', 'label': 'PAN Number', 'permlevel': 1} | values)

    def test_a_personal_field_is_never_changed_and_a_new_one_shows_itself_nowhere(self):
        stored = self.field()
        for tick in ('in_global_search', 'in_preview', 'in_list_view', 'in_standard_filter', 'fetch_from'):
            for before in (None, stored):
                self.act(A, 'qr')
                self.assertEqual(self.code(self.world.event, 'Custom Field', 'validate', self.field(before, **{tick: 'user.x' if tick == 'fetch_from' else 1})), 'server_only', tick)
        for changed in ({'label': 'x'}, {'unique': 1}, {'fieldtype': 'Small Text'}, {'hidden': 1}):
            self.act(A, 'qr')
            self.assertEqual(self.code(self.world.event, 'Custom Field', 'validate', self.field(stored, **changed)), 'server_only', changed)
        self.act(A, 'qr')
        self.world.event('Custom Field', 'validate', self.field())
        self.world.event('Custom Field', 'validate', self.field(self.field(permlevel=0, hidden=None), hidden=0))   # a second company in India: nothing changes

    def test_customize_form_asks_too(self):
        """Frappe writes a custom field from there with `db_update`, past every hook."""
        stored, wrote = self.field(name='Employee-pan_number'), []

        class Form:
            doc_type = 'Employee'

            def update_in_custom_field(self, df, i):
                wrote.append(df['fieldname'])

        class Extended(administrators.CustomizeGuard, Form):
            pass
        module = types.SimpleNamespace(docfield_properties={'label': 'Data', 'in_global_search': 'Check', 'fetch_from': 'Small Text', 'permlevel': 'Int'})
        with mock.patch.dict('sys.modules', {'frappe.custom.doctype.customize_form.customize_form': module}), \
                mock.patch.object(fake.db, 'exists', lambda kind, name=None: 'Employee-pan_number'), \
                mock.patch.object(fake, 'get_meta', lambda *a, **k: types.SimpleNamespace(fields=[], get_field=lambda field: self.field()), create=True), \
                mock.patch.object(fake, 'get_doc', lambda *a, **k: self.field(stored, name='Employee-pan_number', permlevel=0)):
            for df in ({'in_global_search': 1}, {'permlevel': 0}, {'fetch_from': 'user.birth_date'}):
                self.act(A, 'qr')
                self.assertEqual(self.code(Extended().update_in_custom_field, Row({'fieldname': 'pan_number', 'label': 'PAN Number', 'permlevel': 1} | df), 1), 'server_only', df)
            self.assertEqual(wrote, [])
            self.act(A, 'qr')
            Extended().update_in_custom_field(Row(fieldname='pan_number', label='PAN Number', permlevel=1), 1)
            self.assertEqual(wrote, ['pan_number'], 'the rest of the form can still be changed')
        self.assertIn('CustomizeGuard', __import__('erpnext_drive_integrations.custom_hr.owner_hooks', fromlist=['x']).extend_doctype_class['Customize Form'])

    def test_no_computed_field_reads_the_hidden_ones(self):
        """Frappe computes a virtual field from its options with the whole record in hand."""
        for about in ('Employee', 'User', 'Access Log', 'Bank Account', 'Salary Slip'):
            self.act(A, 'qr')
            self.assertEqual(self.code(self.world.event, 'Custom Field', 'validate', self.field(dt=about, fieldname='x', permlevel=0, is_virtual=1, options='doc.pan_number')), 'server_only')
            self.act(A, 'qr')
            self.assertEqual(self.code(self.world.event, 'Property Setter', 'validate', Row(doc_type=about, field_name='x', property='is_virtual', value='1')), 'server_only')
        self.act(A, 'qr')
        self.world.event('Custom Field', 'validate', self.field(dt='Task', fieldname='x', permlevel=0, is_virtual=1, options='doc.subject'))

    def test_no_tick_by_property_setter_either(self):
        for about, field, what, value in (('Employee', 'pan_number', 'in_global_search', '1'), ('User', 'birth_date', 'in_global_search', '1'),
                                          ('Access Log', 'page', 'in_global_search', '1'), ('User', None, 'search_fields', 'full_name, birth_date'),
                                          ('Access Log', None, 'title_field', 'page'), ('Employee', 'personal_email', 'in_global_search', '0')):
            for event in ('validate', 'on_trash'):
                self.act(A, 'qr')
                self.assertEqual(self.code(self.world.event, 'Property Setter', event, Row(doc_type=about, field_name=field, property=what, value=value)), 'server_only', (about, what))
        self.act(A, 'qr')
        self.world.event('Property Setter', 'validate', Row(doc_type='User', property='search_fields', value='full_name'))

    def test_a_migrate_takes_every_tick_away_and_builds_the_index_again(self):
        setters = [Row(name='PS-1', doc_type='Employee', field_name='uan_number', property='in_global_search', value='1'),
                   Row(name='PS-2', doc_type='Employee', field_name='personal_email', property='in_global_search', value='0')]
        customs = [Row(name='Employee-pan_number', dt='Employee', fieldname='pan_number', in_global_search=1, in_preview=1, fetch_from=None),
                   Row(name='Payment Schedule-bank_account_iban', dt='Payment Schedule', fieldname='bank_account_iban', fetch_from='bank_account.iban')]
        shipped, wrote, gone, made, built = Row(in_global_search=1), [], [], [], []

        def get_all(kind, filters=None, **_more):
            if kind == 'Property Setter':
                return [r for r in setters if r.doc_type == filters['doc_type']]
            return [r for r in customs if r.dt == filters['dt']]

        class Meta:
            get_field = staticmethod(lambda field: shipped if field == 'personal_email' else None)
        search = types.SimpleNamespace(sync_global_search=lambda: built.append('waiting ones'), rebuild_for_doctype=built.append,
                                       delete_global_search_records_for_doctype=lambda doctype: None)
        with mock.patch.object(fake, 'get_all', get_all), mock.patch.object(fake, 'get_meta', lambda *a, **k: Meta, create=True), \
                mock.patch.object(fake.db, 'set_value', lambda kind, name, values, **k: wrote.append((name, values))), \
                mock.patch.object(fake, 'delete_doc', lambda kind, name, **k: gone.append(name), create=True), \
                mock.patch.object(personal_data, '_set_property', lambda *a: made.append(a)), \
                mock.patch.object(fake, 'clear_cache', lambda **k: None, create=True), \
                mock.patch.object(sys.modules['frappe.utils'], 'global_search', search, create=True):
            personal_data._show_nowhere()
        self.assertEqual(gone, ['PS-1'])
        self.assertEqual(made, [('Employee', 'personal_email', 'in_global_search', 0, 'Check')], 'ERPNext ships this one ticked')
        self.assertEqual(wrote, [('Employee-pan_number', {'in_global_search': 0, 'in_preview': 0}),
                                 ('Payment Schedule-bank_account_iban', {'fetch_from': None, 'read_only': 0})])
        self.assertEqual(built, ['waiting ones', 'Employee'])

    def test_the_fields_of_italy_are_made_without_copying_an_account_number(self):
        for field, path in (('bank_account_no', 'bank_account.bank_account_no'), ('bank_account_iban', 'bank_account.iban')):
            doc = Row(dt='Payment Schedule', fieldname=field, fieldtype='Data', fetch_from=path, read_only=1)
            doc.set = doc.__setitem__
            self.act(A, 'qr')
            self.world.event('Custom Field', 'before_validate', doc)
            self.assertEqual((doc['fetch_from'], doc['read_only']), (None, 0))
            self.world.event('Custom Field', 'validate', doc)
            self.act(A, 'qr')
            other = Row(dt='Sales Invoice', fieldname=field, fieldtype='Data', fetch_from=path)
            self.assertEqual(self.code(self.world.event, 'Custom Field', 'validate', other), 'server_only')

    def test_a_kept_report_text_keeps_its_level(self):
        for user in (A, OWNER):
            self.act(user, 'qr')
            self.assertEqual(self.code(self.world.event, 'Property Setter', 'validate',
                                       Row(doc_type='Access Log', field_name='page', property='permlevel', value='0')), 'server_only')
            self.act(user, 'qr')
            self.assertEqual(self.code(self.world.event, 'Custom DocPerm', 'validate',
                                       Row(parent='Access Log', role='System Manager', permlevel=2, read=1)), 'server_only')

    def test_the_setup_closes_it_and_the_hr_head_reads_the_papers(self):
        levels, given = [], []
        with mock.patch.multiple(personal_data, _role=lambda: None, _levels=lambda *a: levels.append(a), _to_the_owner=lambda *a: None, sync_owner=lambda: None,
                                 _rows_of=lambda doctype, role: [Row()] if doctype == 'TDS Challan' else [], _right=lambda *a: given.append(a)), \
                mock.patch.object(fake, 'clear_cache', lambda **k: None, create=True):
            with mock.patch.object(personal_data, '_show_nowhere', create=True):
                personal_data.setup()
        self.assertIn(('Access Log', {'page': 2}), levels)
        for paper in self.PAPERS[:2]:
            self.assertIn((paper, HEAD, 0, ('read', 'report', 'export', 'print')), given)
        self.assertNotIn('TDS Challan', [each[0] for each in given], 'rights the HR Head has already stay as they are')


if __name__ == '__main__':
    unittest.main()
