"""P170 (owner, 2 December 2026): the Frappe module switcher becomes one proper 2-level dropdown (a module header
with its screens indented), an accordion (one group open at a time), replacing Frappe's cascading pop-up. A shared
helper draws it so Insights and, later, Builder (P171) can reuse it.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MENU = (ROOT / 'erpnext_drive_integrations/public/two-level-menu-20261202.js').read_text(encoding='utf-8')
HEADER = (ROOT / 'erpnext_drive_integrations/public/module-header-20261115.js').read_text(encoding='utf-8')
HOOKS = (ROOT / 'erpnext_drive_integrations/portal/hooks.py').read_text(encoding='utf-8')


class TwoLevelMenuTests(unittest.TestCase):
    def test_shared_helper_exposed_and_loaded_before_the_header(self):
        self.assertIn('window.ufTwoLevelMenu', MENU)
        self.assertIn('two-level-menu-20261202.js', HOOKS)
        self.assertLess(HOOKS.index('two-level-menu-20261202.js'), HOOKS.index('module-header-20261115.js'))

    def test_one_panel_no_cascade(self):
        # a single panel element, not nested sub-menus
        self.assertIn("panel.className='uf-menu'", MENU)
        self.assertNotIn('submenu', MENU.lower())

    def test_accordion_one_open_at_a_time(self):
        self.assertIn('collapseAll', MENU)
        self.assertIn("aria-expanded", MENU)

    def test_keyboard_and_outside_click(self):
        for token in ("ArrowDown", "ArrowUp", "Escape", "Enter", 'onDown'):
            self.assertIn(token, MENU)

    def test_header_uses_the_helper_with_two_levels(self):
        self.assertIn('window.ufTwoLevelMenu(button', HEADER)
        self.assertIn('function moduleGroups(', HEADER)
        # level 2 is each module's own screens, and the current module opens by default
        self.assertIn('items.push(', HEADER)
        self.assertIn('expanded:key===sidebar.current_module', HEADER)

    def test_module_switcher_no_longer_uses_frappe_dropdown_as_primary(self):
        # the native frappe.ui.Dropdown remains only as a fallback when the helper is absent
        self.assertIn('else new frappe.ui.Dropdown', HEADER)


if __name__ == '__main__':
    unittest.main()
