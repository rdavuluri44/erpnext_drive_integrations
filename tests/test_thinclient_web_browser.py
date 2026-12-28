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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_thinclient_web as web  # noqa: E402  (the extension harness)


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
    """The name over the Browser as picture B: fewer lines, fainter, the name as the ERP sends it (bracket kept); the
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

    def test_the_name_as_the_erp_sends_it_with_the_bracketed_mail_address(self):
        # owner, 28 December 2026: "email is real. why not keep that way?"
        self.assertFalse(hasattr(tcmark, 'without_mail'))
        cases = {
            'Ravi Kumar (ravi.kumar@example.com)': 'Ravi Kumar (ravi.kumar@example.com)',
            'Ravi Kumar  (r@example.org) ': 'Ravi Kumar  (r@example.org)',
            'Ravi Kumar (Site 2)': 'Ravi Kumar (Site 2)',          # brackets without a mail address stay
            '(ravi@example.com)': '(ravi@example.com)',            # nothing before it: kept, never an empty line
            'ravi@example.com': 'ravi@example.com',                # an address alone, without brackets: kept
            'Ravi (a@b.example) Kumar': 'Ravi (a@b.example) Kumar',
        }
        for given, drawn in cases.items():
            self.assertEqual(tcmark.clean_name(given), drawn, given)
        state, data = tcmark.read_answer({'message': {'ok': True, 'name': 'Ravi Kumar (ravi@example.com)',
                                                      'now': 1798362600}})
        self.assertEqual((state, data['name'], data['strength']), ('on', 'Ravi Kumar (ravi@example.com)', 1))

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
        self.assertIn('email is real. why not keep that way?', web)
        self.assertNotIn('without_mail', web)



FIT_JS = r"""
const fs = require('fs');
const [file, casesJson] = process.argv.slice(-2);
const page = fs.readFileSync(file, 'utf8');
const a = page.indexOf('/* NAME-ON-SCREEN-BEGIN */'), b = page.indexOf('/* NAME-ON-SCREEN-END */');
if (a < 0 || b < 0) { console.log('none'); process.exit(0); }
const got = new Function(page.slice(a, b) + "; return {fit: typeof nameFit === 'function' ? nameFit : null," +
  " halves: typeof nameHalves === 'function' ? nameHalves : null, size: typeof nameSize === 'function' ? nameSize : null};")();
if (!got.fit || !got.halves || !got.size) { console.log('none'); process.exit(0); }
const c = JSON.parse(casesJson);
console.log(JSON.stringify({fits: c.fits.map((x) => got.fit(...x)), halves: c.texts.map(got.halves),
                            sizes: c.sizes.map((x) => got.size(...x))}));
"""

# (one, half, W, H): wide, usual, narrow, short, tiny
FIT_CASES = [(300, 170, 1920, 1000), (300, 170, 1366, 700), (300, 170, 260, 900), (300, 170, 120, 90),
             (600, 330, 500, 300), (300, 170, 400, 150), (450, 250, 700, 240), (250, 140, 60, 40), (300, 170, 330, 380)]
FIT_TEXTS = ['Ravi Kumar \u00b7 27 Dec 2026 \u00b7 09:10', 'A \u00b7 B \u00b7 1 Jan 2027 \u00b7 23:59', 'no date here']


class ANarrowWindow(unittest.TestCase):
    """One whole name always to be read on a narrow window; nothing changes on a usual one (28 December 2026, the
    Desk's and the Windows client's rule: nameSize, nameFit, nameHalves and nameTile, ported to tcmark)."""

    def test_a_usual_window_changes_nothing(self):
        for area in ((1920, 1000), (1366, 700), (1024, 600)):
            self.assertEqual(tcmark.name_fit(300, 170, *area), {'two': False, 'scale': 1, 'width': 300, 'x': 0, 'y': 0})

    def test_narrow_shifted_then_two_lines_then_smaller(self):
        self.assertEqual(tcmark.name_fit(300, 170, 330, 380), {'two': False, 'scale': 1, 'width': 300, 'x': 25, 'y': 100})
        self.assertEqual(tcmark.name_fit(300, 170, 260, 900)['two'], True)
        tiny = tcmark.name_fit(300, 170, 120, 90)
        a, b = 170 * .47 + 20 * .342, 170 * .171 + 20 * .94
        self.assertAlmostEqual(tiny['scale'], max(.3, min(1, 120 / (2 * a), 90 / (2 * b)) * .98))
        self.assertAlmostEqual(tiny['width'], 170 * tiny['scale'])
        self.assertEqual(tcmark.name_fit(300, 170, 10, 10)['scale'], .3)             # never smaller than 0.3

    def test_the_line_in_two_without_new_words(self):
        self.assertEqual(tcmark.halves(FIT_TEXTS[0]), 'Ravi Kumar\n27 Dec 2026 \u00b7 09:10')
        self.assertEqual(tcmark.halves(FIT_TEXTS[1]), 'A \u00b7 B\n1 Jan 2027 \u00b7 23:59')
        self.assertEqual(tcmark.halves(FIT_TEXTS[2]), 'no date here')
        self.assertEqual(tcmark.name_size(100, True), (360, 380))

    def test_two_lines_and_the_offset_are_drawn(self):
        import test_thinclient_web_mark as mark_tests      # its tiny font, made in the test
        font = mark_tests.FONT
        fit = {'two': True, 'scale': .5, 'width': 100, 'x': 0, 'y': 0}
        w, h, rows = tcmark.tile(font, 'AB\nC', 1, fit=fit)
        self.assertEqual((w, h), tcmark.name_size(100, True))
        self.assertTrue(any(any(r[3::4]) for r in rows))
        pattern = (2, 2, [bytes([1] * 4 + [2] * 4), bytes([3] * 4 + [4] * 4)])
        moved = tcmark.fill_screen(pattern, 3, 2, (1, 1))
        self.assertEqual([moved[i * 4] for i in range(6)], [4, 3, 4, 2, 1, 2])   # the tile's corner at 1,1
        self.assertEqual(tcmark.picture(font, 'AB', 1, 1, (1920, 1000))[1], (0, 0))
        self.assertEqual(tcmark.picture(font, 'AB', 1, 2, None)[1], (0, 0))

    def test_drawn_anew_when_the_area_changes(self):
        program = (SBIN / 'thinclient-web-mark').read_text(encoding='utf-8')
        self.assertIn('key = (text, self.strength, self.layer.scale(), self.layer.size)', program)
        self.assertIn('tcmark.picture(self.font, text, self.strength, self.layer.scale(),', program)
        self.assertIn('self.layer.draw(self.pattern, self.offset)', program)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_same_as_the_desks_functions_where_they_are_in_this_tree(self):
        page = ROOT / 'erpnext_drive_integrations/www/place_holder.html'
        if not page.is_file():
            self.skipTest('no Desk page in this tree')
        sizes = [(170, True), (300, False), (600.5, True)]
        done = subprocess.run(['node', '-e', FIT_JS, str(page), json.dumps({'fits': FIT_CASES, 'texts': FIT_TEXTS,
                              'sizes': sizes})], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:500])
        if done.stdout.strip() == 'none':
            self.skipTest("the Desk page in this tree has no nameFit yet")
        desk = json.loads(done.stdout)
        for case, theirs in zip(FIT_CASES, desk['fits']):
            ours = tcmark.name_fit(*case)
            self.assertEqual({k: ours[k] for k in ('two', 'x', 'y')}, {k: theirs[k] for k in ('two', 'x', 'y')}, case)
            self.assertAlmostEqual(ours['scale'], theirs['scale'], places=9, msg=case)
            self.assertAlmostEqual(ours['width'], theirs['width'], places=9, msg=case)
        self.assertEqual([tcmark.halves(x) for x in FIT_TEXTS], desk['halves'])
        self.assertEqual([list(tcmark.name_size(*x)) for x in sizes], desk['sizes'])

    def test_the_guide_says_so(self):
        web = (ROOT / 'docs/guides/thin-client-web.md').read_text(encoding='utf-8')
        self.assertIn('one whole name is always to be read', web)


# ---------- Back, Forward and Reload in each tab (owner, 28 December 2026) ----------

NAV_SCENARIO = r"""
(async () => {
  const out = {};
  const st = {strip: {win: 1, tab: 1}, tabs: [{site: 'tax', win: 2, tab: 2}, {site: 'gst', win: 3, tab: 3}],
              active: 'gst', second: null, open: null, seq: 0};
  const w = world({st}, [{id: 1, windowId: 1, url: STRIP}, {id: 2, windowId: 2, url: 'https://www.tax.example.org/login'},
                         {id: 3, windowId: 3, url: 'https://sales.example.net/'}], {1: 'app', 2: 'app', 3: 'app'});
  await settle();
  const nav = (d, kind) => w.chrome.webNavigation[kind || 'onCommitted'].fire(Object.assign({frameId: 0,
    transitionType: 'link', transitionQualifiers: []}, d));
  const hist = (id) => JSON.parse(JSON.stringify((w.store.st.hist || {})[id] || null));
  const A = 'https://www.tax.example.org/login', B = 'https://www.tax.example.org/home',
        C = 'https://www.tax.example.org/forms', C2 = 'https://www.tax.example.org/forms2',
        O = 'https://www.tax.example.org/other';
  nav({tabId: 2, url: A, transitionType: 'auto_toplevel'});
  nav({tabId: 2, url: B, transitionType: 'form_submit', transitionQualifiers: ['server_redirect']});
  nav({tabId: 2, url: C});
  nav({tabId: 2, url: 'https://ads.example/f', frameId: 4});       // a frame inside the page: nothing
  nav({tabId: 2, url: 'about:blank'});                             // not counted
  nav({tabId: 1, url: STRIP});                                     // the strip itself: nothing
  await settle();
  out.three = hist(2);
  out.strip = hist(1);
  nav({tabId: 2, url: C, transitionType: 'reload'});
  nav({tabId: 2, url: C2, transitionQualifiers: ['client_redirect']});
  await settle();
  out.inPlace = hist(2);
  w.history.add(2);
  await w.say({cmd: 'nav', site: 'tax', act: 'back'});
  out.active = w.store.st.active;
  out.wentBack = w.wentBack.slice();
  nav({tabId: 2, url: B, transitionQualifiers: ['forward_back']});
  await settle();
  out.afterBack = hist(2);
  w.ahead.add(2);
  await w.say({cmd: 'nav', site: 'tax', act: 'forward'});
  nav({tabId: 2, url: C2, transitionQualifiers: ['forward_back']});
  await settle();
  out.afterForward = hist(2);
  out.wentForward = w.wentForward.slice();
  await w.say({cmd: 'nav', site: 'tax', act: 'forward'});          // nothing ahead: nothing asked
  out.forwardNothing = w.wentForward.length;
  nav({tabId: 2, url: B, transitionQualifiers: ['forward_back']}); // Alt+Left in the page: found by its address
  await settle();
  out.altLeft = hist(2).at;
  nav({tabId: 2, url: O});                                         // a new page drops what was ahead
  await settle();
  out.dropped = hist(2);
  nav({tabId: 2, url: O + '?p=2'}, 'onHistoryStateUpdated');
  nav({tabId: 2, url: O + '?p=2'}, 'onHistoryStateUpdated');
  nav({tabId: 2, url: O + '?p=2#top'}, 'onReferenceFragmentUpdated');
  await settle();
  out.within = hist(2);
  await w.say({cmd: 'nav', site: 'tax', act: 'reload'});
  out.reloaded = w.reloaded.slice();
  out.reloadedWith = w.reloadedWith.slice();
  w.chrome.tabs.onUpdated.fire(2, {status: 'loading'}, w.T.get(2));
  await settle();
  out.loading = w.store.st.load;
  await w.say({cmd: 'nav', site: 'tax', act: 'stop'});
  out.told = w.told.slice();
  w.chrome.tabs.onUpdated.fire(2, {status: 'complete'}, w.T.get(2));
  await settle();
  out.loaded = w.store.st.load;
  w.history.delete(2);
  await w.say({cmd: 'nav', site: 'tax', act: 'back'});             // Chromium finds nothing behind: put right
  await settle();
  out.fixed = hist(2);
  out.fromSite = await new Promise((r) => w.chrome.runtime.onMessage.fire({cmd: 'nav', site: 'tax', act: 'reload'},
    {id: 'x', url: 'https://www.tax.example.org/x', tab: {id: 2}}, r));
  await w.say({cmd: 'nav', site: 'tax', act: 'delete'});
  await w.say({cmd: 'nav', site: 'nope', act: 'reload'});
  out.reloadsAfter = w.reloaded.length;
  // the GST site's second window (a payment page) is the one the buttons act on while it is open
  w.open({id: 4, windowId: 4, openerTabId: 3, url: 'about:blank'}, 'popup');
  await settle();
  const t4 = Object.assign(w.T.get(4), {url: 'https://pay.example.net/login'});
  w.chrome.tabs.onUpdated.fire(4, {url: t4.url}, t4);
  await settle();
  nav({tabId: 4, url: 'https://pay.example.net/login'});
  nav({tabId: 4, url: 'https://pay.example.net/card'});
  nav({tabId: 3, url: 'https://sales.example.net/'});
  nav({tabId: 3, url: 'https://sales.example.net/a'});
  await settle();
  w.history.add(3); w.history.add(4);
  await w.say({cmd: 'nav', site: 'gst', act: 'back'});
  out.second = w.store.st.second && w.store.st.second.tab;
  out.secondBack = w.wentBack.slice(-1);
  // a page that replaced its address (history.replaceState) is counted as a new one; Back then shows where it went
  nav({tabId: 4, url: 'https://pay.example.net/login', transitionQualifiers: ['forward_back']});
  nav({tabId: 4, url: 'https://pay.example.net/card'});
  nav({tabId: 4, url: 'https://pay.example.net/card?step=2'}, 'onHistoryStateUpdated');
  await settle();
  await w.say({cmd: 'nav', site: 'gst', act: 'back'});
  nav({tabId: 4, url: 'https://pay.example.net/login', transitionQualifiers: ['forward_back']});
  await settle();
  out.putRight = hist(4);
  // our page for a refused address in the tax tab: Back is its own Back, to the website before
  nav({tabId: 2, url: 'chrome-extension://x/blocked.html#u=https%3A%2F%2Ftender.example.org%2F'});
  await settle();
  const backs = w.wentBack.length;
  await w.say({cmd: 'nav', site: 'tax', act: 'back'});
  out.blockedBack = {page: w.T.get(2).url, goBack: w.wentBack.length - backs};
  // closing the site forgets its picture
  await w.say({cmd: 'close', site: 'tax'});
  await settle();
  out.closed = hist(2);
  console.log(JSON.stringify(out));
})();
"""


def nav_harness(scenario):
    text = web.EXTENSION_HARNESS
    head = text[:text.index('(async () => {')]
    head = head.replace("{id: 'x'}", "{id: 'x', url: 'chrome-extension://x/tabs.html'}")   # our own page asks
    return head + scenario


STRIP_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stJson] = process.argv.slice(-2);
class El {
  constructor(tag) { this.tagName = tag; this.children = []; this.attrs = {}; this.dataset = {}; this.className = '';
    this.title = ''; this.textContent = ''; this.hidden = false; this.listeners = {}; this.parent = null; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  append(...c) { for (const x of c) if (typeof x === 'object') { x.parent = this; this.children.push(x); } }
  replaceChildren(...c) { this.children = []; this.append(...c); }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  getBoundingClientRect() { return {height: 40}; }
  closest(sel) {
    const key = /^\[data-([a-z]+)\]$/.exec(sel)[1];
    for (let e = this; e; e = e.parent) if (e.dataset[key] !== undefined) return e;
    return null;
  }
}
const ids = {row: new El('nav'), tabs: new El('div'), home: new El('button'), tiles: new El('main'), page: new El('main'),
             'page-box': new El('div')};
const sent = [];
let changed = null;
const st = JSON.parse(stJson);
const chrome = {runtime: {id: 'x', lastError: undefined, getURL: (p) => 'chrome-extension://x/' + p,
                          sendMessage: (m, cb) => { sent.push(m); cb && cb({ok: true}); }},
                storage: {session: {get: (k, cb) => cb({st})}, onChanged: {addListener: (f) => { changed = f; }}}};
const SITES = {sites: [{id: 'tax', name: 'Tax', url: 'https://www.tax.example.org/login'},
                       {id: 'gst', name: 'GST', url: 'https://sales.example.net/'}]};
const document = {title: '', getElementById: (id) => ids[id], createElement: (t) => new El(t),
                  createElementNS: (n, t) => new El(t)};
const ctx = {chrome, document, window: {addEventListener() {}, devicePixelRatio: 1}, location: {hash: '', pathname: '/tabs.html'},
             history: {replaceState() {}}, fetch: async () => ({text: async () => JSON.stringify(SITES)}),
             setInterval: () => 0, TextEncoder, btoa: (s) => Buffer.from(s, 'binary').toString('base64'), tcBlocked: {},
             JSON, Object, Array, Promise, String, Number, Math};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(script, 'utf8'), ctx);
const settle = () => new Promise((r) => setTimeout(r, 30));
const tabsNow = () => ids.tabs.children.filter((b) => b.dataset.site).map((b) => {
  const nav = b.children.find((c) => c.className === 'nav');
  return {site: b.dataset.site, has: b.className.split(' ').includes('has-nav'), first: b.children[0].className,
          last: b.children[b.children.length - 1].className,
          nav: nav ? nav.children.map((n) => ({title: n.title, label: n.getAttribute('aria-label'), act: n.dataset.nav,
            cls: n.className,
            off: n.getAttribute('aria-disabled') === 'true', role: n.getAttribute('role'),
            icon: n.children[0].children[0].getAttribute('d')})) : null};
});
const click = (el) => ids.tabs.listeners.click.forEach((f) => f({target: el, stopPropagation() {}}));
const button = (site, i) => ids.tabs.children.find((b) => b.dataset.site === site).children[0].children[i];
(async () => {
  await settle();
  const out = {tabs: tabsNow()};
  click(button('tax', 0).children[0]);          // on Back's picture
  click(button('tax', 1));                      // Forward, greyed out: the tab itself
  out.sent = sent.splice(0);
  const busy = JSON.parse(JSON.stringify(st));
  busy.load = {2: true};
  changed({st: {newValue: busy}}, 'session');
  out.loading = tabsNow();
  click(button('tax', 2));
  out.sentLoading = sent.splice(0);
  console.log(JSON.stringify(out));
})();
"""

A = 'https://www.tax.example.org/login'
B = 'https://www.tax.example.org/home'
STRIP_STATE = {
    'tabs': [{'site': 'tax', 'win': 2, 'tab': 2}, {'site': 'gst', 'win': 3, 'tab': 3},
             {'site': '+1', 'win': None, 'tab': None, 'plus': True, 'view': 'box', 'text': '', 'url': '', 'host': ''}],
    'active': 'tax', 'second': None, 'pages': {},
    'hist': {'2': {'list': [A, B], 'at': 1}, '3': {'list': ['https://sales.example.net/'], 'at': 0}},
    'load': {},
}


def node(code, *args):
    done = subprocess.run(['node', '-e', code, *args], capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise AssertionError(done.stderr[:1200])
    return json.loads(done.stdout.strip().splitlines()[-1])


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheButtonsInTheWorker(unittest.TestCase):
    """background.js keeps what is behind and ahead of each tab and does what the strip's buttons ask."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'nav.js'
            path.write_text(nav_harness(NAV_SCENARIO), encoding='utf-8')
            done = subprocess.run(['node', str(path), str(EXT / 'background.js'), 'nav'], capture_output=True,
                                  text=True, timeout=60)
        if done.returncode != 0:
            raise AssertionError(done.stderr[:1200])
        cls.out = json.loads(done.stdout.strip().splitlines()[-1])

    def test_new_pages_reloads_and_redirects(self):
        o = self.out
        a, b, c, c2 = (f'https://www.tax.example.org/{p}' for p in ('login', 'home', 'forms', 'forms2'))
        self.assertEqual(o['three'], {'list': [a, b, c], 'at': 2})
        self.assertIsNone(o['strip'])
        self.assertEqual(o['inPlace'], {'list': [a, b, c2], 'at': 2})      # a reload and a client redirect: in place

    def test_back_and_forward(self):
        o = self.out
        self.assertEqual((o['active'], o['wentBack']), ('tax', [2]))        # the tab comes to the front
        self.assertEqual(o['afterBack']['at'], 1)
        self.assertEqual((o['afterForward']['at'], o['wentForward']), (2, [2]))
        self.assertEqual(o['forwardNothing'], 1)                           # greyed out: nothing asked
        self.assertEqual(o['altLeft'], 1)                                  # the page's own Alt+Left is followed too
        other = 'https://www.tax.example.org/other'
        self.assertEqual(o['dropped']['list'][-1], other)
        self.assertEqual(len(o['dropped']['list']), 3)                     # what was ahead is gone
        self.assertEqual(o['within']['list'][-2:], [other + '?p=2', other + '?p=2#top'])
        self.assertEqual(o['within']['at'], 4)
        self.assertEqual(o['fixed'], {'list': [other + '?p=2#top'], 'at': 0})   # nothing behind after all

    def test_reload_never_forces_a_form_again_and_stop(self):
        o = self.out
        self.assertEqual(o['reloaded'], [2])
        self.assertEqual(o['reloadedWith'], [{'bypassCache': False}])      # the normal reload: Chromium asks first
        self.assertEqual(o['loading'], {'2': True})
        self.assertEqual(o['told'], [[2, {'cmd': 'stop'}, {'frameId': 0}]])
        self.assertEqual(o['loaded'], {})
        background = (EXT / 'background.js').read_text(encoding='utf-8')
        self.assertNotIn('bypassCache: true', background)
        keys = (EXT / 'keys.js').read_text(encoding='utf-8')
        self.assertIn("msg.cmd === 'stop' && sender && sender.id === chrome.runtime.id && !sender.tab) window.stop()", keys)

    def test_only_our_own_page_asks_and_only_the_four(self):
        o = self.out
        self.assertEqual(o['fromSite'], {'ok': False})
        self.assertEqual(o['reloadsAfter'], 1)

    def test_the_second_window_and_our_page(self):
        o = self.out
        self.assertEqual((o['second'], o['secondBack']), (4, [4]))
        self.assertEqual(o['putRight']['at'], 0)        # the address Chromium shows decides, not the step asked for
        self.assertEqual(o['blockedBack'], {'page': 'https://www.tax.example.org/other', 'goBack': 0})
        self.assertIsNone(o['closed'])


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheButtonsInTheStrip(unittest.TestCase):
    """tabs.js draws Back, Forward and Reload on the left of each tab, from the worker's state."""

    def run_strip(self, state):
        return node(STRIP_HARNESS, str(EXT / 'tabs.js'), json.dumps(state))

    def test_the_three_left_the_x_right_with_the_agreed_names(self):
        out = self.run_strip(STRIP_STATE)
        tabs = {t['site']: t for t in out['tabs']}
        for t in tabs.values():
            self.assertTrue(t['has'])
            self.assertEqual((t['first'], t['last']), ('nav', 'close'))
            self.assertEqual([n['title'] for n in t['nav']], ['Back', 'Forward', 'Reload'])
            self.assertEqual([n['label'] for n in t['nav']], ['Back', 'Forward', 'Reload'])
            self.assertEqual({n['role'] for n in t['nav']}, {'button'})
        self.assertEqual([n['icon'] for n in tabs['tax']['nav']],      # the Windows client's own paths
                         ['M12 4 6 10l6 6', 'm8 4 6 6-6 6', 'M4 10a6 6 0 0 1 10.6-3.9L16 8M16 3.5V8h-4.5'])
        self.assertEqual([n['off'] for n in tabs['tax']['nav']], [False, True, False])
        self.assertEqual([n['off'] for n in tabs['gst']['nav']], [True, True, False])
        self.assertEqual([n['off'] for n in tabs['+1']['nav']], [True, True, True])   # no window of its own yet

    def test_a_click_asks_the_worker_a_greyed_one_is_the_tab(self):
        out = self.run_strip(STRIP_STATE)
        self.assertEqual(out['sent'], [{'cmd': 'nav', 'site': 'tax', 'act': 'back'}, {'cmd': 'activate', 'site': 'tax'}])

    def test_while_loading_reload_stops_and_keeps_its_name(self):
        out = self.run_strip(STRIP_STATE)
        tax = next(t for t in out['loading'] if t['site'] == 'tax')
        self.assertEqual((tax['nav'][2]['title'], tax['nav'][2]['act']), ('Reload', 'stop'))
        idle = next(t for t in out['tabs'] if t['site'] == 'tax')['nav'][2]
        self.assertEqual(tax['nav'][2]['icon'], idle['icon'])           # no cross: the same picture, turning
        self.assertIn('busy', tax['nav'][2]['cls'].split())
        self.assertNotIn('busy', idle['cls'].split())
        self.assertEqual(out['sentLoading'], [{'cmd': 'nav', 'site': 'tax', 'act': 'stop'}])

    def test_the_second_window_while_it_is_open(self):
        state = json.loads(json.dumps(STRIP_STATE))
        state['second'] = {'win': 4, 'tab': 4, 'site': 'gst'}
        state['hist']['4'] = {'list': ['https://pay.example.net/a', 'https://pay.example.net/b'], 'at': 1}
        gst = next(t for t in self.run_strip(state)['tabs'] if t['site'] == 'gst')
        self.assertEqual([n['off'] for n in gst['nav']], [False, True, False])

    def test_our_page_for_a_refused_address(self):
        state = json.loads(json.dumps(STRIP_STATE))
        state['hist']['2'] = {'list': [A, 'chrome-extension://x/blocked.html#u=x'], 'at': 1}
        tax = next(t for t in self.run_strip(state)['tabs'] if t['site'] == 'tax')
        self.assertTrue(tax['nav'][0]['off'])                      # no website before it: nothing to go back to
        state['pages'] = {'2': A}
        tax = next(t for t in self.run_strip(state)['tabs'] if t['site'] == 'tax')
        self.assertFalse(tax['nav'][0]['off'])

    def test_narrow_tabs_and_the_themes(self):
        css = (EXT / 'tabs.css').read_text(encoding='utf-8')
        rules = css[css.index('.tab.has-nav{'):css.index('#tiles{')]
        self.assertIn('@container (max-width:179px){\n  .tab:not([aria-selected=true]) .nav{display:none}', rules)
        self.assertIn('container-type:inline-size', rules)
        self.assertNotRegex(rules, r'#[0-9a-fA-F]{3,6}\b')       # the theme's own colours only (colours.css)
        for var in ('var(--muted)', 'var(--line)', 'var(--text)'):
            self.assertIn(var, rules)
        # the Windows client's sizes: 24 by 24 buttons, rounded 6, 16 by 16 pictures, lines 1.8 with round ends, no fill
        self.assertIn('.tab .navb{width:24px;height:24px;display:grid;place-items:center;border-radius:6px;'
                      'color:var(--muted)}', rules)
        self.assertIn('.tab .navb svg{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.8;'
                      'stroke-linecap:round;stroke-linejoin:round}', rules)
        self.assertIn('.tab .navb.off{opacity:.35;', rules)
        self.assertIn('.tab .navb.busy svg{animation:tcb-turn 1s linear infinite}', rules)
        self.assertIn('@keyframes tcb-turn{to{transform:rotate(360deg)}}', rules)
        self.assertIn('@media (prefers-reduced-motion:reduce){.tab .navb.busy svg{animation:none}}', rules)
        self.assertNotIn('M5.5 5.5l9 9', (EXT / 'tabs.js').read_text(encoding='utf-8'))   # no cross

    def test_the_guides_say_so(self):
        for name in ('thin-clients.md', 'thin-client-web.md'):
            guide = (ROOT / 'docs/guides' / name).read_text(encoding='utf-8')
            self.assertIn('"Back", "Forward", "Reload"', guide, name)


if __name__ == '__main__':
    unittest.main()
