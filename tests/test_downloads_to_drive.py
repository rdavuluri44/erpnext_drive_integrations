import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESK = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
DRIVE = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
BLOCK = DESK[DESK.index('/* P190: downloads on a thin client.'):]
BLOCK = BLOCK[:BLOCK.index(')();{% endraw %}</script>')]
# P190's block ends where the archive's notes begin (26 December 2026; before, the Desk bar's tray, 22 December 2026); the tray draws its icons with the SVG namespace
# address, which is not a call to another machine.
BLOCK = BLOCK[:BLOCK.index('/* P198-ARCHIVE-BEGIN */')]


class DeskHandsFilesToDrive(unittest.TestCase):
    """P190: a thin client's downloads are saved into the person's own Drive folder, by the person's own sign-in."""

    def test_the_desk_talks_to_this_machine_only_and_only_with_the_marker(self):
        self.assertIn("HELPER='http://127.0.0.1:8765'", BLOCK)
        self.assertIn("'X-Thinclient':'1'", BLOCK)
        self.assertNotIn('http://', BLOCK.replace("http://127.0.0.1:8765", ''))

    def test_nothing_runs_where_the_helper_does_not_answer(self):
        # the sweep is started only after /ping answered
        self.assertIn("ask('/ping').then(r=>{if(!r.ok)return;", BLOCK)
        self.assertEqual(BLOCK.count('setInterval('), 1)

    def test_the_file_goes_to_the_drive_page_only_and_the_answer_is_checked(self):
        self.assertIn("DRIVE='https://drive.example.com'", BLOCK)
        self.assertIn('},DRIVE,[buffer])', BLOCK)
        self.assertIn("e.origin!==DRIVE", BLOCK)
        self.assertIn("[...frames.values()].some(f=>f.contentWindow===e.source)", BLOCK)

    def test_a_file_is_removed_from_the_machine_only_after_drive_says_it_is_saved(self):
        saved = BLOCK.index('if(e.data.ok){')
        self.assertLess(saved, BLOCK.index("method:'DELETE'"))
        self.assertEqual(BLOCK.count("method:'DELETE'"), 1)

    def test_drive_side_uses_the_persons_own_token_and_never_overwrites(self):
        part = DRIVE[DRIVE.index('async function saveDownload'):]
        part = part[:part.index("addEventListener('message'")]
        self.assertIn('const t=token();if(!t)return done(false,{reason:\'signed-out\'})', part)
        self.assertIn("method:'HEAD'", part)
        self.assertLess(part.index("method:'HEAD'"), part.index("method:'PUT'"))
        self.assertIn("/graph/v1.0/me/drive", part)
        self.assertIn("/Downloads", part)
        self.assertIn("e.origin!==DESK||e.source!==window.parent", DRIVE.split("if(d.type==='save-download')")[0][-400:])

    def test_a_file_name_cannot_leave_the_folder(self):
        part = DRIVE[DRIVE.index('async function saveDownload'):]
        self.assertIn(r".replace(/^\.+/,'')", part)
        self.assertRegex(part, r"replace\(/\[\\/\u0000-\u001f\]/g,'_'\)")


class WholeDeskScript(unittest.TestCase):
    """The block must sit inside the Desk script's function (it uses frameFor, manifest and frames): the whole script
    has to parse. An earlier version put the block after the function's closing brace and the page script did not run."""

    def script(self):
        match = re.search(r'<script>\{% raw %\}(.*?)\{% endraw %\}</script>', DESK, re.S)
        self.assertIsNotNone(match)
        return match.group(1)

    def test_the_block_is_inside_the_function_that_ends_the_script(self):
        script = self.script()
        self.assertTrue(script.rstrip().endswith('})();'))
        self.assertLess(script.index('/* P190: downloads on a thin client.'), script.rindex('})();'))
        self.assertNotIn('}/* P190:', script)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_whole_script_parses(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'desk.js'
            path.write_text(self.script(), encoding='utf-8')
            done = subprocess.run(['node', '--check', str(path)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[:400])


if __name__ == '__main__':
    unittest.main()
