"""P170 (owner, 2 December 2026): a shared 2-level accordion dropdown helper (a header with its items indented, one
group open at a time). The Desk's module header first used it; after the owner's review the same day the header
became a flat module list (see test_desk_top_bar.ModuleHeaderRework), and the helper is kept for Insights and
Builder (P171).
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

    def test_the_header_no_longer_uses_the_helper(self):
        # P170 rework (owner, 2 December 2026): the module dropdown is a flat list of modules; the helper stays
        # loaded and kept for Insights and Builder (P171), not for the Desk's module header.
        self.assertNotIn('ufTwoLevelMenu', HEADER)
        self.assertNotIn("name:'module-'+g.key", HEADER)
        self.assertIn("menuEl.className='uf-module-menu'", HEADER)


if __name__ == '__main__':
    unittest.main()
