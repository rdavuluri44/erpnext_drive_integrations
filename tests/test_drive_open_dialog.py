"""P275 (owner, 16 December 2026): the Open dialog over the editor.

Drive's "Open" in the file menu shows Drive's file list over the editor (`.open-with-app-modal`). Our script makes
it cover about 75% of the screen, lets Esc close it as Cancel does, and lists the person's files changed recently in
its left pane. Static checks of the block in integrations/drive/workspace.js; the behaviour is checked on the test
site (docs/guides/office-editor.md).
"""
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
BLOCK = SCRIPT[SCRIPT.index('/* P275 (owner'):]


class OpenDialogTest(unittest.TestCase):
    def test_block_is_last_and_guarded(self):
        self.assertTrue(BLOCK.rstrip().endswith('})();'))
        self.assertIn('window.__ufOpenDialog', BLOCK)

    def test_size_about_three_quarters(self):
        for rule in ('width:87vw', 'max-width:87vw', 'height:87vh', 'max-height:87vh'):
            self.assertIn(rule, BLOCK)
        self.assertIn('.oc-modal.open-with-app-modal', BLOCK)

    def test_escape_presses_cancel(self):
        # Drive's own Cancel button in the dialog's bar, from inside the list and from the page around it
        self.assertIn(".files-embed-actions [data-testid=\"button-cancel\"]", BLOCK)
        self.assertEqual(BLOCK.count("e.key!=='Escape'"), 2)
        # Drive's own menus and windows inside the list close first
        self.assertIn('.oc-modal,.tippy-box,.oc-drop', BLOCK)

    def test_recent_files_list(self):
        self.assertIn("MAX=10", BLOCK)
        self.assertIn("'Files changed recently'", BLOCK)
        # newest first, files only, the editor's own kinds, never the file already open
        self.assertIn('sort((a,b)=>b.when-a.when).slice(0,MAX)', BLOCK)
        self.assertIn("getElementsByTagNameNS('DAV:','collection')", BLOCK)
        self.assertIn("q.get('embed-file-types')", BLOCK)
        self.assertIn('id!==openId', BLOCK)
        # hidden when there are none
        self.assertIn('if(!list||!list.length', BLOCK)
        # Drive's own search, widened step by step
        self.assertIn("WINDOWS=['last 7 days','last 30 days','this year','last year']", BLOCK)
        self.assertIn('mtime:"', BLOCK)
        # opened as Drive's own link in a new tab, the dialog closed
        self.assertIn("'/f/'+encodeURIComponent(f.id),'_blank'", BLOCK)

    def test_names_are_text_not_markup(self):
        # file names are the person's data: set as text, never as HTML
        recent = BLOCK[BLOCK.index('const place='):]
        self.assertNotIn('innerHTML', recent)
        self.assertIn('b.textContent=f.name', recent)

    def test_only_in_the_file_picker(self):
        self.assertIn("q.get('embed')==='true'&&q.get('embed-target')==='file'", BLOCK)

    def test_no_new_screen_text(self):
        # the agreed heading is the only text this block shows (owner, 16 December 2026)
        shown = set(re.findall(r"\b[a-z]\.textContent='([^']*)'", BLOCK))
        self.assertEqual(shown, {'Files changed recently'})

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_script_parses(self):
        done = subprocess.run(['node', '--check', str(ROOT / 'integrations/drive/workspace.js')],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == '__main__':
    unittest.main()
