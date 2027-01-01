import importlib.util
import json
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
FOOTER = ('System Settings', 'disable_standard_email_footer', 1)


class FrappeMcpStaysOff(unittest.TestCase):
    """P187: install and migrate switch Frappe's MCP endpoint off, with or without the portal."""

    def configure(self, features):
        saved, self.defaults = [], []
        frappe = types.ModuleType('frappe')
        frappe.conf = {'cloud_features': features}
        frappe.db = types.SimpleNamespace(set_single_value=lambda *a: saved.append(a),
                                         set_default=lambda *a: self.defaults.append(a))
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

    def boot(self, value):
        frappe = types.ModuleType('frappe')
        frappe.conf = {'cloud_features': {'custom_hr': False, 'onboarding': False}}
        frappe.db = types.SimpleNamespace(get_single_value=lambda *a: value if a == ('System Settings', 'enable_mcp') else self.fail(a))
        hooks = types.ModuleType('erpnext_drive_integrations.hooks')
        hooks._feature_enabled = lambda name, features: features.get(name, True)
        spec = importlib.util.spec_from_file_location('bootstrap_p187_boot', ROOT / 'erpnext_drive_integrations/bootstrap.py')
        module, info = importlib.util.module_from_spec(spec), {}
        with mock.patch.dict(sys.modules, {'frappe': frappe, 'erpnext_drive_integrations.hooks': hooks}):
            spec.loader.exec_module(module)
            module.boot_session(info)
        return info

    def test_the_page_is_told_whether_the_door_is_open(self):
        for value, told in ((0, 0), (None, 0), ('0', 0), (1, 1)):
            self.assertEqual(self.boot(value)['ai_door'], told, value)

    def test_the_script_is_loaded_whatever_features_are_off(self):
        text = (ROOT / 'erpnext_drive_integrations/hooks.py').read_text(encoding='utf-8')
        self.assertRegex(text, r'(?m)^app_include_js\.append\("/assets/erpnext_drive_integrations/ai-door\.js\?v=')

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_my_settings_has_no_connect_ai_while_the_door_is_shut(self):
        """Frappe 16.69.1 makes the tab without asking the switch (user_settings_dialog.js, `_connect_ai_tab`)."""
        run = """
const source = require('fs').readFileSync(process.argv[1], 'utf8');
function shown(door, tabs) {
  const ui = { SettingsDialog: class { constructor(opts) { this.opts = opts; } show() { return 'shown'; } } };
  const frappe = { ui, boot: door === undefined ? {} : { ai_door: door } };
  for (let i = 0; i < 2; i++) new Function('window', 'frappe', source)({ frappe }, frappe);
  const d = new ui.SettingsDialog({ title: 'My Settings', default_tab: 'profile', tabs });
  return [d.opts.title, d.opts.default_tab, d.show(), d.opts.tabs && d.opts.tabs.map(g => [g.group, (g.items || []).map(i => i.id)])];
}
const tabs = () => [{ group: 'My Settings', items: [{ id: 'profile' }, { id: 'connect-ai' }, { id: 'keyboard-shortcuts' }] }];
const given = tabs(); shown(0, given);
new Function('window', 'frappe', source)({}, undefined);
console.log(JSON.stringify({ shut: shown(0, tabs()), open: shown(1, tabs()), unknown: shown(undefined, tabs()), none: shown(0, undefined), given: given[0].items.length }));
"""
        done = subprocess.run(['node', '-e', run, str(ROOT / 'erpnext_drive_integrations/public/ai-door.js')], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        got, all_three = json.loads(done.stdout), ['profile', 'connect-ai', 'keyboard-shortcuts']
        self.assertEqual(got['shut'], ['My Settings', 'profile', 'shown', [['My Settings', ['profile', 'keyboard-shortcuts']]]])
        self.assertEqual(got['open'][3], [['My Settings', all_three]])
        self.assertEqual(got['unknown'][3], [['My Settings', all_three]])
        self.assertEqual(got['none'][2], 'shown')
        self.assertEqual(got['given'], 3, "Frappe's own list is left as it is")

    def test_off_with_the_portal(self):
        self.assertIn(('System Settings', 'enable_mcp', 0), self.configure({}))

    def test_off_without_the_portal(self):
        self.assertEqual(self.configure({'portal': False}), [('System Settings', 'enable_mcp', 0), FOOTER])

    def test_no_mail_ends_with_the_advertisement(self):
        """The form's field alone does nothing: Frappe asks the defaults when it writes a mail."""
        for features in ({}, {'portal': False}):
            self.assertIn(FOOTER, self.configure(features))
            self.assertEqual(self.defaults, [('disable_standard_email_footer', 1)])


if __name__ == '__main__':
    unittest.main()
