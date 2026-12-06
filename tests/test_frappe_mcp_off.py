import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


class FrappeMcpStaysOff(unittest.TestCase):
    """P187: install and migrate switch Frappe's MCP endpoint off, with or without the portal."""

    def configure(self, features):
        saved = []
        frappe = types.ModuleType('frappe')
        frappe.conf = {'cloud_features': features}
        frappe.db = types.SimpleNamespace(set_single_value=lambda *a: saved.append(a))
        spec = importlib.util.spec_from_file_location('bootstrap_p187', ROOT / 'erpnext_drive_integrations/bootstrap.py')
        module = importlib.util.module_from_spec(spec)
        made = []
        field_module = types.ModuleType('frappe.custom.doctype.custom_field.custom_field')
        field_module.create_custom_fields = lambda fields: made.append(fields)
        stubs = {'frappe': frappe, 'frappe.custom': types.ModuleType('frappe.custom'),
                 'frappe.custom.doctype': types.ModuleType('frappe.custom.doctype'),
                 'frappe.custom.doctype.custom_field': types.ModuleType('frappe.custom.doctype.custom_field'),
                 'frappe.custom.doctype.custom_field.custom_field': field_module}
        self.made = made
        with mock.patch.dict(sys.modules, stubs):
            spec.loader.exec_module(module)
            module.configure()
        return saved

    def test_off_with_the_portal(self):
        self.assertIn(('System Settings', 'enable_mcp', 0), self.configure({}))

    def test_off_without_the_portal(self):
        self.assertEqual(self.configure({'portal': False}), [('System Settings', 'enable_mcp', 0)])


if __name__ == '__main__':
    unittest.main()
