"""P172, DA-1 on #225: a disabled user's 401 carries the code `account_disabled`; a user who is not signed in gets a
401 without a code; an enabled user passes. The module runs for real on a fake Frappe."""
import importlib
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class AuthenticationError(Exception):
    pass


class Throw(Exception):
    def __init__(self, message, exc):
        super().__init__(message)
        self.exc = exc


def load(user, enabled):
    frappe = types.ModuleType('frappe')
    frappe.AuthenticationError = AuthenticationError
    frappe.PermissionError = type('PermissionError', (Exception,), {})
    frappe.session = types.SimpleNamespace(user=user)
    frappe.local = types.SimpleNamespace(response={})
    frappe.db = types.SimpleNamespace(get_value=lambda doctype, name, field: enabled.get(name))

    def throw(message, exc=Exception):
        raise exc(message)
    frappe.throw = throw
    frappe._ = lambda text: text
    frappe.whitelist = lambda *a, **k: (lambda f: f)
    saved = {k: sys.modules.get(k) for k in ('frappe', 'erpnext_drive_integrations.custom_hr.access')}
    sys.modules['frappe'] = frappe
    sys.modules.pop('erpnext_drive_integrations.custom_hr.access', None)
    access = importlib.import_module('erpnext_drive_integrations.custom_hr.access')
    return access, frappe, saved


def restore(saved):
    for key, value in saved.items():
        if value is None:
            sys.modules.pop(key, None)
        else:
            sys.modules[key] = value


class AccountDisabled(unittest.TestCase):
    def run_with(self, user, enabled):
        access, frappe, saved = load(user, enabled)
        self.addCleanup(restore, saved)
        return access, frappe

    def test_a_disabled_user_gets_401_with_the_code(self):
        access, frappe = self.run_with('gone@x', {'gone@x': 0})
        with self.assertRaises(AuthenticationError) as caught:
            access.require_user()
        self.assertEqual(str(caught.exception), 'Please sign in again.')
        self.assertEqual(frappe.local.response.get('code'), 'account_disabled')

    def test_not_signed_in_is_a_401_without_the_code(self):
        access, frappe = self.run_with('Guest', {})
        with self.assertRaises(AuthenticationError):
            access.require_user()
        self.assertNotIn('code', frappe.local.response)

    def test_an_unknown_user_counts_as_disabled(self):
        access, frappe = self.run_with('nobody@x', {})
        with self.assertRaises(AuthenticationError):
            access.require_user()
        self.assertEqual(frappe.local.response.get('code'), 'account_disabled')

    def test_an_enabled_user_passes_and_no_code_is_set(self):
        access, frappe = self.run_with('ok@x', {'ok@x': 1})
        self.assertEqual(access.require_user(), 'ok@x')
        self.assertNotIn('code', frappe.local.response)

    def test_the_api_note_lists_the_code(self):
        text = (ROOT / 'erpnext_drive_integrations/custom_hr/API.md').read_text(encoding='utf-8')
        self.assertIn('`account_disabled`', text)


if __name__ == '__main__':
    unittest.main()
