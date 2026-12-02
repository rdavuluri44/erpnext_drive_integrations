"""P31 (owner, 2 December 2026): the custom "Command" field is removed; the Desk keeps its own search, and "/"
focuses it. This checks the helper is wired, is guarded, and that the old Command field is gone.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / 'erpnext_drive_integrations/public/slash-search-20261202.js').read_text(encoding='utf-8')
HOOKS = (ROOT / 'erpnext_drive_integrations/portal/hooks.py').read_text(encoding='utf-8')


class SlashSearchTests(unittest.TestCase):
    def test_the_command_field_is_removed(self):
        self.assertFalse((ROOT / 'erpnext_drive_integrations/public/keyword-search-20261201.js').exists())
        self.assertFalse((ROOT / 'erpnext_drive_integrations/portal/keyword_search.py').exists())
        self.assertNotIn('keyword-search', HOOKS)

    def test_slash_helper_is_included(self):
        self.assertIn('slash-search-20261202.js', HOOKS)

    def test_slash_focuses_the_native_search(self):
        self.assertIn("e.key!=='/'", JS)
        self.assertIn('input.focus()', JS)

    def test_slash_does_nothing_while_typing_or_with_a_modifier(self):
        # a modifier held, or focus in a field, or a dialog/menu open: leave "/" alone
        self.assertIn('e.ctrlKey||e.metaKey||e.altKey', JS)
        self.assertIn('typingContext', JS)
        self.assertIn('openOverlay', JS)

    def test_idempotent(self):
        self.assertIn('if(window.__ufSlashSearch)return', JS)


if __name__ == '__main__':
    unittest.main()
