"""The name of an account (P198; owner, 28 December 2026): HR's name for an employee, the mail address for everybody else.

These checks fail if somebody types a name into an account; if an account without a staff record shows anything but its mail address; if a
correction by HR does not reach the account; or if an ordinary save of an account is refused.
"""
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class Refused(Exception):
    pass


class User(dict):
    __getattr__ = dict.get

    def get_doc_before_save(self):
        return self.get('_before')


class Names(unittest.TestCase):
    def setUp(self):
        self.staff = [{'user_id': 'asha@x', 'employee_name': 'Asha  Devi Rao', 'status': 'Active'}, {'user_id': 'asha@x', 'employee_name': 'Old', 'status': 'Left'},
                      {'user_id': 'gone@x', 'employee_name': 'Ravi', 'status': 'Left'}]
        self.users = {user: 'typed' for user in ('asha@x', 'gone@x', 'out@x', 'Administrator')}
        self.wrote = {}
        frappe = types.ModuleType('frappe')
        frappe.PermissionError, frappe.local = Refused, types.SimpleNamespace(response={})

        def throw(text, error):
            raise error(text)

        def get_all(kind, filters=None, fields=None, pluck=None):
            if kind == 'Employee':
                return [row for row in self.staff if row['user_id'] == filters['user_id']]
            return [user for user in self.users if user not in filters['name'][1]]

        def write(kind, user, values, **_):
            self.wrote[user] = values
            self.users[user] = values['full_name']
        frappe.throw, frappe.get_all, frappe.clear_cache = throw, get_all, lambda **_: None
        frappe.db = types.SimpleNamespace(exists=lambda kind, user: user in self.users, get_value=lambda kind, user, field: self.users[user], set_value=write)
        patch = mock.patch.dict(sys.modules, {'frappe': frappe})
        patch.start()
        self.addCleanup(patch.stop)
        sys.modules.pop('erpnext_drive_integrations.custom_hr.account_names', None)
        self.names = importlib.import_module('erpnext_drive_integrations.custom_hr.account_names')
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.custom_hr.account_names', None)
        self.frappe = frappe

    def employee(self, before=None, **values):
        doc = User(values)
        doc['_before'] = before
        self.names.follow(doc)

    def save(self, user, first, last=None, before='same'):
        doc = User(name=user, first_name=first, last_name=last, full_name=' '.join(filter(None, (first, last))))
        doc['_before'] = None if before is None else User(first_name=first, last_name=last) if before == 'same' else User(first_name=before)
        self.names.guard(doc)
        return doc.full_name

    def test_nobody_types_a_name(self):
        for user, was in (('asha@x', 'Asha Devi Rao'), ('out@x', 'out@x'), ('gone@x', 'Ravi')):
            for typed in ('.', 'Ravi Kumar', 'Asha'):
                with self.assertRaises(Refused):
                    self.save(user, typed, before=was)
                self.assertEqual(self.frappe.local.response['code'], 'name_fixed')

    def test_what_a_save_leaves(self):
        self.assertEqual(self.save('out@x', 'Ravi', 'Kumar', None), 'out@x', 'a new account without a staff record')
        self.assertEqual(self.save('asha@x', 'Ravi', 'Kumar', None), 'Asha Devi Rao')
        for user in ('out@x', 'asha@x', 'service@x'):
            self.assertEqual(self.save(user, 'Ravi', 'Kumar'), 'Ravi Kumar', 'the stored name of an account that exists stays')
        self.assertEqual(self.save('out@x', 'out@x', before='Ravi'), 'out@x', 'the address itself may be written')
        self.assertEqual(self.save('asha@x', 'Asha', 'Devi Rao', before='asha@x'), 'Asha Devi Rao', 'the name in the staff record may be written')
        self.assertEqual(self.save('Administrator', 'Anything', before='x'), 'Anything')

    def test_the_account_follows_hr(self):
        self.staff[0]['employee_name'] = 'Asha Naidu'
        self.employee({'user_id': 'asha@x', 'employee_name': 'Old'}, user_id='asha@x', employee_name='Asha Naidu')
        self.assertEqual(self.wrote['asha@x'], {'first_name': 'Asha', 'middle_name': None, 'last_name': 'Naidu', 'full_name': 'Asha Naidu'})
        self.employee(None, user_id=None)
        self.employee(None, user_id='nobody@x')
        self.users['asha@x'] = 'typed'
        self.employee({'user_id': 'asha@x', 'employee_name': 'Asha Naidu'}, user_id='asha@x', employee_name='Asha Naidu', status='Left')
        self.assertEqual(self.users['asha@x'], 'typed', 'another change of the staff record writes nothing into the account')
        self.employee({'user_id': None, 'employee_name': 'Asha Naidu'}, user_id='asha@x', employee_name='Asha Naidu')
        self.assertEqual(self.users['asha@x'], 'Asha Naidu', 'HR linked the account')
        self.assertEqual(list(self.wrote), ['asha@x'])

    def test_what_a_list_shows(self):
        self.assertEqual([self.names.shown(user) for user in ('asha@x', 'gone@x', 'out@x', 'Administrator')], ['Asha Devi Rao', 'Ravi', 'out@x', 'Administrator'])
        self.staff.append({'user_id': None, 'employee_name': 'Stranger', 'status': 'Active'})
        self.staff.append({'user_id': '', 'employee_name': 'Stranger', 'status': 'Active'})
        self.assertEqual([self.names.shown(nobody) for nobody in (None, '')], [None, ''], 'not somebody whose record names no account')

    def test_no_update_writes_a_name(self):
        hooks = (ROOT / 'erpnext_drive_integrations/hooks.py').read_text(encoding='utf-8')
        self.assertEqual([line for line in hooks.splitlines() if '_names +' in line],
                         ['doc_events["User"]["validate"].append(_names + "guard")', 'doc_events.setdefault("Employee", {}).setdefault("on_update", []).append(_names + "follow")'])

    def test_how_many_have_no_staff_record(self):
        staff = [{'user_id': 'Asha@x', 'status': 'Active'}, {'user_id': None, 'status': 'Active', 'company_email': 'Lost@x'}, {'user_id': '', 'status': 'Left'}]
        users = [{'name': name, 'enabled': 1, 'user_type': 'System User', **more} for name, more in (
            ('asha@x', {}), ('lost@x', {}), ('boss@x', {}), ('md@x', {}), ('program@x', {'api_key': 'k'}), ('buyer@x', {'user_type': 'Website User'}), ('old@x', {'enabled': 0}),
            ('audit@x', {'user_type': 'Website User'}), ('who@x', {}))]
        self.frappe.get_all = lambda kind, **_: staff if kind == 'Employee' else users
        parts = {'custom_hr': {'administrators': types.SimpleNamespace(holders=lambda: ['md@x', 'boss@x']), 'ownership': types.SimpleNamespace(users=lambda: ['boss@x'])}}
        made = {}
        for package, inside in parts.items():
            made[f'erpnext_drive_integrations.{package}'] = module = types.ModuleType(package)
            module.__dict__.update(inside)
            made.update({f'erpnext_drive_integrations.{package}.{name}': one for name, one in inside.items()})
        with mock.patch.dict(sys.modules, made):
            found = self.names.without_record({'audit@x'})
        self.assertEqual(found, {'link_missing': 1, 'outside': 1, 'administrator': 1, 'owner': 1, 'off': 1, 'service': 1, 'website': 1, 'desk': 1, 'staff_without_account': 1})


if __name__ == '__main__':
    unittest.main()
