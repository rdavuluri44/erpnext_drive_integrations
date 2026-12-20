"""P268 (work in progress, moved off P277's branch on 20 December 2026): "Recent" in Drive's left pane. Written with AI
assistance."""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RecentInDrive(unittest.TestCase):
    """P268 (owner, 20 December 2026: "need this, add now"): "Recent" in Drive's left pane, on a PC and a thin client."""

    DRIVE = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')

    def test_the_agreed_texts(self):
        for text in ("h.textContent='Recent';", "'Recent files could not be loaded.'", "'No recent files yet.'"):
            self.assertIn(text, self.DRIVE)

    def test_same_source_as_p275s_files_changed_recently(self):
        # one search for both: the dialog's list and the left pane
        self.assertEqual(self.DRIVE.count('async function changed('), 1)
        self.assertIn('changed(true).then(', self.DRIVE)
        self.assertIn('changed().then(files=>{list=files;place();})', self.DRIVE)
        self.assertIn("<oc:pattern>mtime:\"'+w+'\"</oc:pattern>", self.DRIVE)

    def test_ten_newest_first_with_name_and_time_and_opened_as_drives_own_link(self):
        self.assertIn('MAX=10', self.DRIVE)
        self.assertIn('.sort((a,b)=>b.when-a.when).slice(0,MAX)', self.DRIVE)
        self.assertIn("n.textContent=f.name;t.textContent=when(f.when);", self.DRIVE)
        self.assertIn("window.open(location.origin+'/f/'+encodeURIComponent(f.id),'_blank');", self.DRIVE)
        self.assertIn("const pane=document.getElementById('web-nav-sidebar'),nav=pane?.querySelector('.oc-sidebar-nav');", self.DRIVE)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_drive_script_parses(self):
        done = subprocess.run(['node', '--check', str(ROOT / 'integrations/drive/workspace.js')], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[:500])


if __name__ == '__main__':
    unittest.main()
