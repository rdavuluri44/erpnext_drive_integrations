import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
CL = ROOT / 'erpnext_drive_integrations/cloud_integrations/doctype'


def load(rows, roles):
    frappe = types.ModuleType('frappe')
    frappe.session = types.SimpleNamespace(user='someone@example.com')
    frappe.get_all = lambda *a, **k: [types.SimpleNamespace(app=app, role=role) for app, role in rows]
    frappe.get_roles = lambda user=None: roles
    spec = importlib.util.spec_from_file_location('app_access_p189', ROOT / 'erpnext_drive_integrations/portal/app_access.py')
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {'frappe': frappe}):
        spec.loader.exec_module(module)
    return module, frappe


APPS = [{'id': i} for i in ('erpnext', 'drive', 'mail', 'chat', 'dms')]


class WhoSeesWhat(unittest.TestCase):
    """P189: the admin names the roles that see an application; no row means everyone."""

    def ids(self, rows, roles, user=None):
        module, frappe = load(rows, roles)
        if user:
            frappe.session.user = user
        return [a['id'] for a in module.visible(APPS)]

    def test_no_rows_shows_everything(self):
        self.assertEqual(self.ids([], ['Desk User']), ['erpnext', 'drive', 'mail', 'chat', 'dms'])

    def test_an_application_with_a_row_is_only_for_that_role(self):
        rows = [('Mail', 'Mail User')]
        self.assertEqual(self.ids(rows, ['Desk User']), ['erpnext', 'drive', 'chat', 'dms'])
        self.assertEqual(self.ids(rows, ['Desk User', 'Mail User']), ['erpnext', 'drive', 'mail', 'chat', 'dms'])

    def test_any_one_of_several_roles_is_enough(self):
        rows = [('Mail', 'Mail User'), ('Mail', 'Accounts User')]
        self.assertIn('mail', self.ids(rows, ['Accounts User']))

    def test_the_admin_can_never_be_locked_out(self):
        rows = [('Mail', 'Mail User'), ('Drive', 'Drive User')]
        self.assertEqual(self.ids(rows, ['System Manager']), ['erpnext', 'drive', 'mail', 'chat', 'dms'])
        self.assertEqual(self.ids(rows, [], user='Administrator'), ['erpnext', 'drive', 'mail', 'chat', 'dms'])

    def test_other_applications_are_not_touched(self):
        self.assertEqual(self.ids([('Chat', 'Chat User')], ['Desk User']), ['erpnext', 'drive', 'mail', 'dms'])


class Screens(unittest.TestCase):
    def test_the_screen_and_its_table_exist_and_are_for_the_admin(self):
        screen = json.loads((CL / 'desk_app_access/desk_app_access.json').read_text())
        rule = json.loads((CL / 'desk_app_access_rule/desk_app_access_rule.json').read_text())
        self.assertEqual(screen['issingle'], 1)
        self.assertEqual([p['role'] for p in screen['permissions']], ['System Manager'])
        self.assertEqual(rule['istable'], 1)
        self.assertEqual({f['fieldname'] for f in rule['fields']}, {'app', 'role'})
        options = [f for f in rule['fields'] if f['fieldname'] == 'app'][0]['options'].split(chr(10))
        self.assertEqual(options, ['Mail', 'Chat', 'Drive', 'DMS', 'Cameras', 'Web'])

    def test_the_desk_uses_it(self):
        page = (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text()
        self.assertIn('app_access.visible(apps)', page)


if __name__ == '__main__':
    unittest.main()
