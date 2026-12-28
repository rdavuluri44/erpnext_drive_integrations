"""The thin client's Web app as the owner's "Browser" (owner, 28 December 2026: "lets call this browser app, not web
app"; "remove 'Web' above the tiles"; then "build all of it, with picture B"). Its name where a person reads it, and no
heading above the tiles. The image's own files are read for real; Chromium and the Desk are not run.
Written with AI assistance (Claude)."""
import io
import json
import math
import re
import shutil
import subprocess
import sys
import tokenize
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RFS = ROOT / 'integrations' / 'thinclient' / 'rootfs'
EXT = RFS / 'usr/share/thinclient/web-extension'
SBIN = RFS / 'usr/local/sbin'
LIB = RFS / 'usr/local/lib/thinclient'
WEB_WORD = re.compile(r'\bWeb\b')
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
import tcmark  # noqa: E402


def strings(path):
    """Every string literal of a Python file, with its line, docstrings left out (they are for the code's readers)."""
    out, prev = [], None
    for tok in tokenize.generate_tokens(io.StringIO(path.read_text(encoding='utf-8')).readline):
        if tok.type == tokenize.STRING:
            doc = prev is None or prev.type in (tokenize.INDENT, tokenize.DEDENT, tokenize.NEWLINE)
            if not doc:
                out.append((tok.start[0], tok.string))
        if tok.type not in (tokenize.COMMENT, tokenize.NL):
            prev = tok
    return out


class TheName(unittest.TestCase):
    """What a person reads says "Browser"; code names, files, settings keys and log lines keep "web"."""

    # the helper's messages: the Desk shows them after its own words ("The web browser did not open: ...")
    MESSAGE_FILES = (SBIN / 'thinclient-web-ctl', SBIN / 'thinclient-web-helper', LIB / 'tcweb.py')

    def messages(self, path):
        text = path.read_text(encoding='utf-8')
        found = re.findall(r"CtlError\(\s*'[a-z-]+',\s*'([^']*)'", text)
        found += re.findall(r"'message':\s*'([^']*)'", text)
        return found

    def test_the_messages_the_desk_shows_say_browser(self):
        seen = []
        for path in self.MESSAGE_FILES:
            for message in self.messages(path):
                self.assertNotRegex(message, WEB_WORD, f'{path.name}: {message}')
                seen.append(message)
        for wanted in ('the Browser is not available on this thin client', 'the Browser did not start',
                       'files over 100 MB cannot be handed to the Browser', 'not a file name the Browser accepts',
                       'the Browser could not do this', 'the Browser is not running on this thin client',
                       'the Browser did not answer', 'the Browser could not prepare its folder',
                       'the Browser window could not be prepared'):
            self.assertIn(wanted, seen)

    def test_log_lines_and_code_names_keep_web(self):
        ctl = (SBIN / 'thinclient-web-ctl').read_text(encoding='utf-8')
        self.assertIn("log('the Web app is ready'", ctl)              # a log line: a word for the logs, unchanged
        self.assertIn("'X-Thinclient-Web-Token'", (SBIN / 'thinclient-web-helper').read_text(encoding='utf-8'))
        self.assertTrue((EXT / 'tabs.js').is_file() and (SBIN / 'thinclient-web-ctl').is_file())

    def test_the_extensions_name(self):
        manifest = json.loads((EXT / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['name'], 'Thin client Browser')

    def test_no_web_in_the_texts_of_our_pages(self):
        for path in sorted(EXT.glob('*.js')) + sorted(EXT.glob('*.html')):
            for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                code = line.strip()
                if code.startswith(('//', '/*', '*', '<!--')):
                    continue
                code = re.sub(r'\s//\s.*$', '', code)       # a comment at the end of a line
                for literal in re.findall(r"'([^'\\]*)'|\"([^\"\\]*)\"|`([^`\\]*)`", code):
                    text = ''.join(literal)
                    self.assertNotRegex(text, WEB_WORD, f'{path.name}:{n}: {text}')

    def test_no_heading_above_the_tiles(self):
        tabs = (EXT / 'tabs.js').read_text(encoding='utf-8')
        body = tabs[tabs.index('function renderTiles'):tabs.index('strip.addEventListener')]
        self.assertNotIn("createElement('h1')", body)
        self.assertNotIn('#tiles h1', (EXT / 'tabs.css').read_text(encoding='utf-8'))

    def test_the_thin_clients_python_texts_for_people(self):
        # the update notice and the lock screen have no word "Web" for a person (checked once, kept so)
        for path in (LIB / 'tcupdate.py', SBIN / 'thinclient-lock'):
            for n, text in strings(path):
                if text.lstrip('rbfuRBFU').startswith(("'''", '"""')):
                    continue
                self.assertNotRegex(text, WEB_WORD, f'{path.name}:{n}')

    def test_the_guides_say_so(self):
        guide = (ROOT / 'docs/guides/thin-clients.md').read_text(encoding='utf-8')
        web = (ROOT / 'docs/guides/thin-client-web.md').read_text(encoding='utf-8')
        self.assertIn('lets call this browser app, not web app', guide)
        self.assertIn('lets call this browser app, not web app', web)


def picture_b(width):
    """Picture B's tile (owner, 28 December 2026), written out here as the agreed numbers say it."""
    return math.ceil(width) + 260, max(360, math.ceil(width * .342) + 170)


SIZE_JS = r"""
const fs = require('fs');
const [file, kind] = process.argv.slice(-2);
const page = fs.readFileSync(file, 'utf8');
let code, name;
if (kind === 'desk') {
  const a = page.indexOf('/* NAME-ON-SCREEN-BEGIN */'), b = page.indexOf('/* NAME-ON-SCREEN-END */');
  if (a < 0 || b < 0) { console.log('none'); process.exit(0); }
  code = page.slice(a, b);
  name = 'nameTile';
} else {
  const a = page.indexOf('function tile('), b = page.indexOf('const pen', a);
  if (a < 0 || b < 0) { console.log('none'); process.exit(0); }
  code = page.slice(a, b);
  name = 'tile';
}
const fn = new Function(code + '; return typeof ' + name + " === 'function' ? " + name + ' : null;')();
if (!fn) { console.log('none'); process.exit(0); }
const out = [];
for (const width of [0, 48, 300.4, 430.2, 512, 600.5, 1000]) {
  const svg = fn('Ravi Kumar', 1, width);
  out.push([Number(/width="([0-9.]+)"/.exec(svg)[1]), Number(/height="([0-9.]+)"/.exec(svg)[1])]);
}
console.log(JSON.stringify(out));
"""


class PictureB(unittest.TestCase):
    """The name over the Browser as picture B: fewer lines, fainter, the name without the bracketed mail address; the
    same numbers as the Desk and the Windows client's outside window (owner, 28 December 2026: "build all of it, with
    picture B")."""

    WIDTHS = (0, 48, 300.4, 430.2, 512, 600.5, 1000)

    def test_the_tile_has_picture_bs_numbers(self):
        for width in self.WIDTHS:
            self.assertEqual(tcmark.tile_size(width), picture_b(width), width)
        self.assertEqual(tcmark.tile_size(600.5), (861, 376))      # wide enough to be higher than 360

    def test_the_drawn_tile_at_scale_one_is_that_size(self):
        font = tcmark.Font.load() if any(Path(f).is_file() for f in tcmark.FONTS) else None
        if font is None:
            self.skipTest('no image font on this computer (the tile itself is tested in test_thinclient_web_mark)')
        _glyphs, units = font.layout('Ravi Kumar')
        self.assertEqual(tcmark.tile(font, 'Ravi Kumar', 1)[:2], picture_b(units * 16 / font.units))

    def test_faint_unless_the_erp_sends_a_strength(self):
        now = 1798362600
        for sent, drawn in ((None, 1), (0, 1), (9, 1), ('3', 1), (1, 1), (2, 2), (3, 3)):
            state, data = tcmark.read_answer({'message': {'ok': True, 'name': 'Ravi Kumar', 'strength': sent, 'now': now}})
            self.assertEqual((state, data['strength']), ('on', drawn), sent)
        self.assertEqual(tcmark.OPACITY[1], 0.07)

    def test_the_name_without_the_bracketed_mail_address(self):
        cases = {
            'Ravi Kumar (ravi.kumar@example.com)': 'Ravi Kumar',
            'Ravi Kumar  (r@example.org) ': 'Ravi Kumar',
            'Ravi Kumar (Site 2)': 'Ravi Kumar (Site 2)',          # brackets without a mail address stay
            '(ravi@example.com)': '(ravi@example.com)',            # nothing before it: kept, never an empty line
            'ravi@example.com': 'ravi@example.com',                # an address alone, without brackets: kept
            'Ravi (a@b.example) Kumar': 'Ravi (a@b.example) Kumar',  # only at the end
        }
        for given, drawn in cases.items():
            self.assertEqual(tcmark.clean_name(given), drawn, given)
        state, data = tcmark.read_answer({'message': {'ok': True, 'name': 'Ravi Kumar (ravi@example.com)',
                                                      'now': 1798362600}})
        self.assertEqual((state, data['name'], data['strength']), ('on', 'Ravi Kumar', 1))

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_same_numbers_as_the_desk_and_the_windows_client_where_they_are_in_this_tree(self):
        # The Desk's tile (place_holder.html, NAME-ON-SCREEN) and the Windows client's (pages/mark.js) are run as they
        # are; a file not in this tree, or one without its tile yet, is not compared here.
        found = 0
        for path, kind in ((ROOT / 'erpnext_drive_integrations/www/place_holder.html', 'desk'),
                           (ROOT / 'integrations/desktop-client/app/pages/mark.js', 'client')):
            if not path.is_file():
                continue
            done = subprocess.run(['node', '-e', SIZE_JS, str(path), kind], capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr[:500])
            if done.stdout.strip() == 'none':
                continue
            found += 1
            self.assertEqual([tuple(x) for x in json.loads(done.stdout)], [picture_b(w) for w in self.WIDTHS], path.name)
        if not found:
            self.skipTest('neither the Desk nor the Windows client has its tile in this tree')

    def test_the_guide_says_picture_b(self):
        web = (ROOT / 'docs/guides/thin-client-web.md').read_text(encoding='utf-8')
        self.assertIn('max(360, ceil(width x 0.342) + 170)', web)
        self.assertIn('without the mail address in brackets', web)


if __name__ == '__main__':
    unittest.main()
