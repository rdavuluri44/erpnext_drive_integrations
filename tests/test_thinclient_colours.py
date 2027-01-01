"""The Desk's colour themes on the thin client (P198; owner, 27 December 2026: six colour themes, chosen by each person;
28 December 2026: "i asked other session to give coloured themes to wc. i need the same look in both places. so get it
here on tc").

The values: the thin client's two copies (web-extension/colours.css, consent-extension/colours.js) are the Desk's list,
written in the same form as tools/desk_colours.py writes the Windows client's, and checked here against a copy of the
list and its worked-out values (tests/fixtures/thinclient_desk_colours.json) until that tool writes them too. Readable
in all twelve combinations. Only a name and light or dark travel; a name that is not in the list gives the default; the
default before the sign-in and after the sign-out. Chromium is not run; the image's own files are run for real (node
for the scripts). Written with AI assistance (Claude)."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_thinclient_web as web  # noqa: E402  (its fakes, the Web extension harness and the image's modules)

import tclook  # noqa: E402

ROOT = web.ROOT
RFS = web.RFS
SHARE = RFS / 'usr/share/thinclient'
CSS = SHARE / 'web-extension/colours.css'
JS = SHARE / 'consent-extension/colours.js'
FIXTURE = json.loads((ROOT / 'tests/fixtures/thinclient_desk_colours.json').read_text(encoding='utf-8'))
TABLE = FIXTURE['table']
DEFAULT = FIXTURE['list']['default']
ODD = ['', 'Ocean', 'pink', '__proto__', 'constructor', 'toString', '#ff0000', 'ocean;}body{display:none', 'a' * 21]


# ---------- the generator's two forms (tools/desk_colours.py on the ERP branch, block() and sheet()) ----------

def block():
    out = ['/* DESK-COLOURS-BEGIN: written by tools/desk_colours.py from portal/colours.json; do not edit here */',
           'const DESK_COLOURS={']
    for key, modes in TABLE.items():
        out.append('%s:%s,' % (key, json.dumps(modes, separators=(',', ':'))))
    out.append('};')
    out.append("const DESK_DEFAULT='%s';" % DEFAULT)
    out.append("function deskColours(name,dark){const t=typeof name==='string'&&Object.prototype.hasOwnProperty.call(DESK_COLOURS,name)"
               '?DESK_COLOURS[name]:DESK_COLOURS[DESK_DEFAULT];return dark===true?t.dark:t.light;}')
    out.append('/* One style sheet for the screen only, so a printout stays as it was. */')
    out.append('let deskSheet=null;')
    out.append("function deskPaint(css){try{if(!deskSheet){deskSheet=new CSSStyleSheet({media:'screen'});"
               'document.adoptedStyleSheets=[...document.adoptedStyleSheets,deskSheet];}deskSheet.replaceSync(css);}catch(_){}}')
    out.append('/* DESK-COLOURS-END */')
    return '\n'.join(out)


def sheet():
    out = ['/* DESK-COLOURS: the whole file is written by tools/desk_colours.py from portal/colours.json; do not edit here */']
    for key, modes in TABLE.items():
        for mode, values in modes.items():
            also = {'light': ':root,', 'dark': ':root[data-theme=dark],'}[mode] if key == DEFAULT else ''
            out.append('%s:root[data-colour=%s][data-theme=%s]{color-scheme:%s;%s}' % (
                also, key, mode, mode, ';'.join('--%s:%s' % one for one in values.items())))
    return '\n'.join(out) + '\n'


def contrast(one, other):
    def lum(h):
        rgb = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    a, b = sorted((lum(one), lum(other)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def resolve(colour, theme):
    """What colours.css gives <html> with these attributes (None: no attribute), as a browser picks the rule: every
    selector of the rule must match; the one with more attribute conditions wins, a later one on a tie."""
    best, values = -1, {}
    for selectors, body in re.findall(r'([^{}]+)\{([^{}]*)\}', CSS.read_text(encoding='utf-8').split('*/', 1)[1]):
        for sel in selectors.split(','):
            sel = sel.strip()
            want = dict(re.findall(r'\[data-(colour|theme)=([a-z]+)\]', sel))
            assert sel.startswith(':root') and re.sub(r'\[data-(colour|theme)=[a-z]+\]', '', sel) == ':root', sel
            have = {'colour': colour, 'theme': theme}
            if all(have[k] == v for k, v in want.items()) and len(want) >= best:
                best, values = len(want), dict(p.split(':', 1) for p in body.split(';'))
    return values


def node(script, *args):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'run.js'
        path.write_text(script, encoding='utf-8')
        done = subprocess.run(['node', str(path), *args], capture_output=True, text=True, encoding='utf-8', timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


class OneList(unittest.TestCase):
    def test_the_web_windows_values_are_the_generators(self):
        self.assertEqual(CSS.read_text(encoding='utf-8'), sheet())

    def test_the_kiosks_values_are_the_generators(self):
        found = re.findall(r'/\* DESK-COLOURS-BEGIN.*?DESK-COLOURS-END \*/', JS.read_text(encoding='utf-8'), re.S)
        self.assertEqual(found, [block()])

    def test_the_values_follow_the_list(self):
        listed = FIXTURE['list']['colours']
        self.assertEqual([c['id'] for c in listed], list(TABLE))
        self.assertEqual([c['name'] for c in listed], ['Unformat', 'Ocean', 'Forest', 'Plum', 'Brick', 'Graphite'])
        for c in listed:
            self.assertEqual((TABLE[c['id']]['light']['bar'], TABLE[c['id']]['light']['link'], TABLE[c['id']]['dark']['link']),
                             (c['base'], c['link_light'], c['link_dark']), c['id'])
        self.assertEqual(DEFAULT, 'unformat')

    def test_the_contrast_is_counted_right(self):
        self.assertAlmostEqual(contrast('#ffffff', '#000000'), 21)
        self.assertAlmostEqual(contrast('#777777', '#ffffff'), 4.48, 2)

    def test_readable_in_all_twelve(self):
        """The owner's condition (27 December 2026): text 4.5, controls 3; and the pairs the thin client's own parts use."""
        grounds = ('surface', 'canvas', 'side', 'hover')
        text = [(t, g) for t in ('text', 'muted', 'link') for g in grounds]
        text += [('barText', 'bar'), ('on', 'button'), ('on', 'link'), ('text', 'line')]
        controls = [('edge', g) for g in grounds] + [('button', g) for g in grounds] + [('surface', 'muted')]
        self.assertEqual(sum(len(m) for m in TABLE.values()), 12)
        for name, modes in TABLE.items():
            for mode, c in modes.items():
                for pairs, least in ((text, 4.5), (controls, 3)):
                    for one, other in pairs:
                        self.assertGreaterEqual(contrast(c[one], c[other]), least, (name, mode, one, other))

    def test_red_green_and_amber_stay(self):
        content = (SHARE / 'consent-extension/content.js').read_text(encoding='utf-8')
        self.assertIn('.yes{background:#1a7f37;color:#fff}', content)
        self.assertIn('.stop{background:#cf222e;color:#fff}', content)
        self.assertIn('background:#cf222e;color:#fff;padding:8px 16px', content)
        self.assertIn('.now{background:#e8731a;color:#fff}', (SHARE / 'consent-extension/update-notice.js').read_text(encoding='utf-8'))


class NameOnly(unittest.TestCase):
    def test_a_name_that_is_not_in_the_list_gives_the_default(self):
        for theme in ('light', 'dark'):
            self.assertEqual(resolve(None, theme), resolve(DEFAULT, theme))
            for name in ('pink', 'ocean2', 'x'):
                self.assertEqual(resolve(name, theme), resolve(DEFAULT, theme), (name, theme))
        self.assertEqual(resolve(None, None)['--canvas'], TABLE[DEFAULT]['light']['canvas'], 'no attribute: the default, light')

    def test_every_name_and_mode_gives_its_values(self):
        for name, modes in TABLE.items():
            for mode, c in modes.items():
                got = resolve(name, mode)
                self.assertEqual({k: got['--' + k] for k in c}, c, (name, mode))
                self.assertEqual(got['color-scheme'], mode)

    def test_the_pages_use_only_the_lists_values(self):
        """Our own parts of the Web window take their colours from colours.css (a site's own icon keeps its white)."""
        for name in ('tabs.css', 'blocked.css'):
            text = (SHARE / 'web-extension' / name).read_text(encoding='utf-8')
            self.assertEqual(re.findall(r'#[0-9a-fA-F]{3,6}\b', text.replace('img{width:100%;height:100%;object-fit:contain;background:#fff}', '')), [], name)
        for page in ('tabs.html', 'blocked.html'):
            text = (SHARE / 'web-extension' / page).read_text(encoding='utf-8')
            self.assertLess(text.index('href="colours.css"'), text.index('href="blocked.css"'), page)
            self.assertIn('<script src="look.js"></script>', text)

    def test_the_tools_shape_and_file(self):
        self.assertEqual(tclook.clean('ocean', True), {'colour': 'ocean', 'dark': True})
        for colour in ODD[:1] + ODD[2:] + [None, 5, {}]:
            if colour in ('pink', 'constructor'):
                continue        # a word's shape: the pages' own list decides it is not ours
            self.assertIsNone(tclook.clean(colour, False), colour)
        self.assertIsNone(tclook.clean('ocean', 'yes'))
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(tclook.read(folder))
            tclook.write(folder, {'colour': 'plum', 'dark': False})
            self.assertEqual(tclook.read(folder), {'colour': 'plum', 'dark': False})
            Path(folder, tclook.LOOK_FILE).write_text('{"colour": "x;}", "dark": true}')
            self.assertIsNone(tclook.read(folder))
            tclook.write(folder, None)
            self.assertFalse(Path(folder, tclook.LOOK_FILE).exists())
            tclook.write(folder, None)      # nothing there: nothing happens


class WebCtl(web.CtlCase):
    """thinclient-web-ctl keeps the look in memory, writes it for the Web browser, forgets it at the sign-out."""

    def setUp(self):
        super().setUp()
        self.sid, self.person = 'work-1', 'A@Example.com'   # the open Work session and its person (thinclient-profile-ctl)
        self.ctl.work_session = lambda: (self.sid, self.person if self.sid else '')

    def run_folder(self):
        return Path(self.tmp.name) / 'session' / 'run'

    def test_the_look_reaches_the_web_browsers_folder(self):
        self.assertEqual(self.kiosk('look', {'colour': 'forest', 'dark': True, 'user': 'a@example.com'})[0], {'kept': True})
        self.assertFalse(self.run_folder().exists(), 'no Web session yet: nothing written')
        self.kiosk('show')
        self.assertEqual(tclook.read(str(self.run_folder())), {'colour': 'forest', 'dark': True})
        self.kiosk('look', {'colour': 'brick', 'dark': False, 'user': 'a@example.com'})
        self.assertEqual(tclook.read(str(self.run_folder())), {'colour': 'brick', 'dark': False})

    def test_only_a_name_and_light_or_dark(self):
        for args in ({'colour': 'ocean;}body{', 'dark': True}, {'colour': 'ocean', 'dark': 'true'}, {}, {'colour': 7}):
            with self.assertRaises(web.tcweb.CtlError):
                self.kiosk('look', args)
        self.assertIsNone(self.ctl.look)

    def test_the_sign_out_and_a_kiosk_start_forget_it(self):
        self.kiosk('look', {'colour': 'plum', 'dark': True, 'user': 'a@example.com'})
        self.kiosk('show')
        self.kiosk('end')
        self.assertIsNone(self.ctl.look)
        self.kiosk('show')
        self.assertIsNone(tclook.read(str(self.run_folder())), 'the next person gets the default')
        self.kiosk('look', {'colour': 'plum', 'dark': True, 'user': 'a@example.com'})
        self.ctl.dispatch(0, {'verb': 'kiosk-start', 'args': {}}, None)
        self.assertIsNone(self.ctl.look)
        self.kiosk('look', {'colour': 'plum', 'dark': True, 'user': 'a@example.com'})
        self.ctl.dispatch(0, {'verb': 'wipe', 'args': {}}, None)
        self.assertIsNone(self.ctl.look)

    def test_without_a_work_session_nothing_is_kept(self):
        self.sid = ''
        self.assertEqual(self.kiosk('look', {'colour': 'plum', 'dark': True, 'user': 'a@example.com'})[0], {'kept': False})
        self.kiosk('show')
        self.assertIsNone(self.ctl.look)
        self.assertIsNone(tclook.read(str(self.run_folder())))

    def test_a_late_look_from_the_old_page_never_reaches_the_next_person(self):
        """Review of 28 December 2026: a look that arrives after the sign-out, while the old Work session is still
        listed for a moment, is dropped when the next person's Web session is made."""
        self.kiosk('look', {'colour': 'plum', 'dark': True, 'user': 'a@example.com'})
        self.kiosk('show')
        self.kiosk('end')
        self.kiosk('look', {'colour': 'plum', 'dark': True, 'user': 'a@example.com'})      # late, the old session still listed
        self.assertEqual(self.ctl.look, {'colour': 'plum', 'dark': True})
        self.sid = 'work-2'                                           # the next person signed in
        self.kiosk('show')
        self.assertIsNone(self.ctl.look)
        self.assertIsNone(tclook.read(str(self.run_folder())))

    def test_a_look_on_its_way_at_the_sign_out_is_dropped(self):
        def meanwhile():
            self.ctl.forget_look()           # the sign-out came while thinclient-profile-ctl was being asked
            return 'work-1', 'a@example.com'
        self.ctl.work_session = meanwhile
        self.assertEqual(self.kiosk('look', {'colour': 'brick', 'dark': False, 'user': 'a@example.com'})[0], {'kept': False})
        self.assertIsNone(self.ctl.look)

    def test_only_the_open_sessions_person(self):
        """Recheck of 28 December 2026: a window of the last person, still open after a plain sign-out, speaks again after
        the next person signed in: its look is dropped. The user is compared without regard to capitals, kept nowhere."""
        self.person = 'b@example.com'                     # B signed in; the look comes from A's page
        self.assertEqual(self.kiosk('look', {'colour': 'plum', 'dark': True, 'user': 'a@example.com'})[0], {'kept': False})
        self.assertIsNone(self.ctl.look)
        self.assertEqual(self.kiosk('look', {'colour': 'plum', 'dark': True, 'user': ' B@example.com '})[0], {'kept': True})
        self.assertNotIn('example.com', json.dumps([self.ctl.look, self.ctl.look_session]))
        self.kiosk('show')
        self.assertEqual(json.loads((self.run_folder() / tclook.LOOK_FILE).read_text()), {'colour': 'plum', 'dark': True})
        for args in ({'colour': 'plum', 'dark': True}, {'colour': 'plum', 'dark': True, 'user': ''},
                     {'colour': 'plum', 'dark': True, 'user': 'x' * 255}, {'colour': 'plum', 'dark': True, 'user': 5}):
            with self.assertRaises(web.tcweb.CtlError):
                self.kiosk('look', args)

    def test_the_web_windows_own_idle_end_keeps_it(self):
        self.kiosk('look', {'colour': 'graphite', 'dark': False, 'user': 'a@example.com'})
        self.kiosk('show')
        self.ctl.wipe(show_desk=False)          # as the idle end of the Web window does; the person is still signed in
        self.kiosk('show')
        self.assertEqual(tclook.read(str(self.run_folder())), {'colour': 'graphite', 'dark': False})


class Helpers(unittest.TestCase):
    def test_the_web_helper_reads_the_look(self):
        host = web.load('tc_webbt_look', RFS / 'usr/local/sbin/thinclient-web-bt-host')
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(host.look(folder), {'type': 'look', 'colour': '', 'dark': False, 'keys': False})
            tclook.write(folder, {'colour': 'ocean', 'dark': True})
            self.assertEqual(host.look(folder), {'type': 'look', 'colour': 'ocean', 'dark': True, 'keys': False})

    def test_the_consent_helper_hands_it_to_the_web_app(self):
        host = web.load('tc_consent_look', RFS / 'usr/local/sbin/thinclient-consent-host')
        calls = []
        self.assertTrue(host.web_look({'type': 'tc-look', 'colour': 'plum', 'dark': False, 'user': 'a@example.com'}, lambda v, a: calls.append((v, a))))
        self.assertEqual(calls, [('look', {'colour': 'plum', 'dark': False, 'user': 'a@example.com'})])
        self.assertFalse(host.web_look({'type': 'tc-look', 'colour': '#5b2a57', 'dark': False, 'user': 'a@example.com'}, lambda v, a: calls.append(1)))
        self.assertFalse(host.web_look({'type': 'tc-look', 'colour': 'plum'}, lambda v, a: calls.append(1)))
        for user in (None, '', '  ', 'x' * 255, 7):
            self.assertFalse(host.web_look({'type': 'tc-look', 'colour': 'plum', 'dark': True, 'user': user},
                                           lambda v, a: calls.append(1)), user)
        self.assertEqual(len(calls), 1)

        def gone(verb, args):
            raise web.tcweb.CtlError('not-running', '', 503)
        self.assertFalse(host.web_look({'type': 'tc-look', 'colour': 'plum', 'dark': True, 'user': 'a@example.com'}, gone))

        def died(verb, args):
            raise ConnectionResetError('the service ended mid-call')
        self.assertFalse(host.web_look({'type': 'tc-look', 'colour': 'plum', 'dark': True, 'user': 'a@example.com'}, died))


# desk-look.js after colours.js in a fake page. Each case: is the page the Desk, its <html> attributes, the browser's
# dark, and steps: ['post', data, fromSelf, origin] (a message on the window), ['attr', name, value], ['scheme', dark].
DESK_LOOK_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [colours, script, caseJson] = process.argv.slice(2);
const c = JSON.parse(caseJson);
const ORIGIN = 'https://desk.example.com';
const attrs = Object.assign({}, c.attrs), listeners = [], sent = [], observers = [], schemes = [];
let dark = !!c.dark;
const shows = [];
const tcData = {textContent: JSON.stringify(c.user === undefined ? {user: 'a@example.com'} : {user: c.user})};
const document = {documentElement: {getAttribute: (n) => (n in attrs ? attrs[n] : null),
                                    classList: {contains: (k) => k === 'ph-own' && !!c.own}},
                  getElementById: (id) => (id === 'ph-tc-data' ? tcData : null), visibilityState: 'visible',
                  addEventListener: (e, f) => { if (e === 'visibilitychange') shows.push(f); }};
class MutationObserver { constructor(f) { this.f = f; } observe() { observers.push(this.f); } }
const matchMedia = () => ({get matches() { return dark; }, addEventListener: (e, f) => schemes.push(f)});
const window = {addEventListener: (e, f) => { if (e === 'message') listeners.push(f); }};
window.top = window;
window.opener = c.opener ? {} : null;
const chrome = {runtime: {lastError: undefined, sendMessage: (m, cb) => {
  if (m.type === 'is-desk') { setImmediate(() => cb(c.desk ? {desk: true, origin: ORIGIN} : null)); return; }
  sent.push(m); cb && cb(); }}};
const ctx = {window, document, chrome, location: {origin: ORIGIN}, MutationObserver, matchMedia, setImmediate, JSON, Object};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(colours, 'utf8') + '\n;globalThis.tcLook = tcLook;', ctx);
vm.runInContext(fs.readFileSync(script, 'utf8'), ctx);
const settle = () => new Promise((r) => setImmediate(r));
(async () => {
  await settle(); await settle();
  for (const s of c.steps || []) {
    if (s[0] === 'post') listeners.forEach((f) => f({data: s[1], source: s[2] === false ? {} : window, origin: s[3] || ORIGIN}));
    if (s[0] === 'attr') { attrs[s[1]] = s[2]; observers.forEach((f) => f([])); }
    if (s[0] === 'scheme') { dark = s[1]; schemes.forEach((f) => f()); }
    if (s[0] === 'shown') shows.forEach((f) => f());
    await settle();
  }
  console.log(JSON.stringify({sent, look: ctx.tcLook.get(), bar: ctx.tcLook.values().bar}));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class DeskLook(unittest.TestCase):
    """desk-look.js: the Desk's own page only, a name and light or dark, an unknown name the default."""

    def run_case(self, **case):
        return node(DESK_LOOK_HARNESS, str(JS), str(SHARE / 'consent-extension/desk-look.js'), json.dumps(case))

    def test_another_page_sends_nothing_and_keeps_the_default(self):
        out = self.run_case(desk=False, attrs={'data-colour': 'plum', 'data-theme': 'dark'},
                            steps=[['post', {'source': 'desk', 'type': 'look', 'colour': 'brick', 'dark': True}]])
        self.assertEqual(out['sent'], [])
        self.assertEqual(out['look'], {'colour': 'unformat', 'dark': False}, 'before the sign-in: the default')

    def test_the_desks_page_from_load_on(self):
        out = self.run_case(desk=True, attrs={'data-colour': 'plum', 'data-theme': 'dark'})
        self.assertEqual(out['sent'], [{'type': 'tc-look', 'colour': 'plum', 'dark': True, 'user': 'a@example.com'}])
        self.assertEqual(out['bar'], TABLE['plum']['dark']['bar'])
        out = self.run_case(desk=True, attrs={'data-colour': 'ocean', 'data-theme': 'auto'}, dark=True,
                            steps=[['scheme', False], ['attr', 'data-theme', 'dark']])
        self.assertEqual(out['sent'], [{'type': 'tc-look', 'colour': 'ocean', 'dark': True, 'user': 'a@example.com'},
                                       {'type': 'tc-look', 'colour': 'ocean', 'dark': False, 'user': 'a@example.com'},
                                       {'type': 'tc-look', 'colour': 'ocean', 'dark': True, 'user': 'a@example.com'}])

    def test_the_desks_message_counts_and_nothing_else(self):
        out = self.run_case(desk=True, attrs={'data-colour': 'plum', 'data-theme': 'light'}, steps=[
            ['post', {'source': 'desk', 'type': 'look', 'colour': 'brick', 'dark': True}],
            ['post', {'source': 'desk', 'type': 'look', 'colour': 'forest', 'dark': False}, False],          # not this window
            ['post', {'source': 'desk', 'type': 'look', 'colour': 'forest', 'dark': False}, True, 'https://evil.example'],
            ['post', {'source': 'desk', 'type': 'look', 'colour': {'x': 1}, 'dark': False}],
            ['post', {'source': 'desk', 'type': 'look', 'colour': 'forest', 'dark': 'no'}],
            ['post', {'source': 'page', 'type': 'look', 'colour': 'forest', 'dark': False}],
            ['attr', 'data-colour', 'graphite']])     # after the Desk's own message, the message counts
        self.assertEqual(out['sent'], [{'type': 'tc-look', 'colour': 'plum', 'dark': False, 'user': 'a@example.com'},
                                       {'type': 'tc-look', 'colour': 'brick', 'dark': True, 'user': 'a@example.com'}])

    def test_a_name_that_is_not_ours_gives_the_default(self):
        for name in [n for n in ODD[1:] if len(n) <= 20]:
            out = self.run_case(desk=True, attrs={'data-theme': 'dark'},
                                steps=[['post', {'source': 'desk', 'type': 'look', 'colour': 'ocean', 'dark': True}],
                                       ['post', {'source': 'desk', 'type': 'look', 'colour': name, 'dark': True}]])
            self.assertEqual(out['look'], {'colour': 'unformat', 'dark': True}, name)
            self.assertEqual(out['sent'][-1], {'type': 'tc-look', 'colour': 'unformat', 'dark': True, 'user': 'a@example.com'}, name)
        for name in [n for n in ODD if len(n) > 20]:      # longer than any name: the message is dropped
            out = self.run_case(desk=True, attrs={'data-colour': 'ocean'},
                                steps=[['post', {'source': 'desk', 'type': 'look', 'colour': name, 'dark': True}]])
            self.assertEqual(out['sent'], [{'type': 'tc-look', 'colour': 'ocean', 'dark': False, 'user': 'a@example.com'}], name)
    def test_a_page_without_a_known_colour_says_nothing(self):
        """Review of 28 December 2026: a print view or a page of the business system in its own window has the Desk's
        address but no colour; it must not put the Desk's colour back to the default."""
        for attrs in ({}, {'data-theme': 'dark'}, {'data-colour': 'pink', 'data-theme': 'dark'}, {'data-colour': ''}):
            out = self.run_case(desk=True, attrs=attrs, steps=[['shown'], ['scheme', True]])
            self.assertEqual(out['sent'], [], attrs)
            self.assertEqual(out['look'], {'colour': 'unformat', 'dark': False}, attrs)

    def test_shown_again_it_says_its_look_again_only_after_the_desks_message(self):
        """Recheck of 28 December 2026: the page's attribute may be old; only the Desk's own message is said again."""
        out = self.run_case(desk=True, attrs={'data-colour': 'forest', 'data-theme': 'light'}, steps=[['shown'], ['shown']])
        self.assertEqual(out['sent'], [{'type': 'tc-look', 'colour': 'forest', 'dark': False, 'user': 'a@example.com'}])
        out = self.run_case(desk=True, attrs={'data-colour': 'forest', 'data-theme': 'light'}, steps=[
            ['post', {'source': 'desk', 'type': 'look', 'colour': 'brick', 'dark': True}], ['shown'], ['shown']])
        forest = {'type': 'tc-look', 'colour': 'forest', 'dark': False, 'user': 'a@example.com'}
        brick = {'type': 'tc-look', 'colour': 'brick', 'dark': True, 'user': 'a@example.com'}
        self.assertEqual(out['sent'], [forest, brick, brick, brick])

    def test_a_window_of_its_own_or_one_another_page_opened_never_speaks(self):
        for case in ({'own': True}, {'opener': True}):
            out = self.run_case(desk=True, attrs={'data-colour': 'plum', 'data-theme': 'dark'}, steps=[
                ['post', {'source': 'desk', 'type': 'look', 'colour': 'brick', 'dark': True}], ['shown']], **case)
            self.assertEqual(out['sent'], [], case)

    def test_the_pages_user_goes_with_it_and_without_one_nothing(self):
        for user in ('', '   ', 'x' * 255):
            out = self.run_case(desk=True, attrs={'data-colour': 'plum'}, user=user)
            self.assertEqual(out['sent'], [], user)
        out = self.run_case(desk=True, attrs={'data-colour': 'plum'}, user='  b@example.com ')
        self.assertEqual(out['sent'], [{'type': 'tc-look', 'colour': 'plum', 'dark': False, 'user': 'b@example.com'}])

    def test_the_manifest_runs_it_after_the_values_in_the_top_frame(self):
        manifest = json.loads((SHARE / 'consent-extension/manifest.json').read_text(encoding='utf-8'))
        [entry] = [cs for cs in manifest['content_scripts'] if 'desk-look.js' in cs['js']]
        self.assertEqual(entry['js'], ['colours.js', 'content.js', 'update-notice.js', 'desk-look.js'])
        self.assertFalse(entry['all_frames'])
        self.assertNotIn('world', entry, "our own world: the page's script cannot change tcLook")


@unittest.skipUnless(shutil.which('node'), 'needs node')
class ConsentBackground(unittest.TestCase):
    """background.js passes the look on from the Desk's top frame only, in its shape only."""

    def test_only_the_desks_top_frame(self):
        import test_thinclient_get_help_extension as helpext
        out = node(helpext.BACKGROUND_HARNESS.replace('process.argv.slice(1)', 'process.argv.slice(2)'),
                   str(SHARE / 'consent-extension/background.js'), json.dumps([
                       "page({type: 'tc-look', colour: 'ocean', dark: true, user: 'a@example.com'})",
                       "page({type: 'tc-look', colour: 'forest', dark: true, user: 'a@example.com'}, {frameId: 3})",
                       "page({type: 'tc-look', colour: 'forest', dark: true, user: 'a@example.com'}, {origin: 'https://files.example.com', url: 'https://files.example.com/'})",
                       "page({type: 'tc-look', colour: 'Forest', dark: true, user: 'a@example.com'})",
                       "page({type: 'tc-look', colour: 'forest', dark: 1, user: 'a@example.com'})",
                       "page({type: 'tc-look', colour: 'forest', dark: false})",
                       "page({type: 'tc-look', colour: 'forest', dark: false, user: ''})",
                       "page({type: 'tc-look', colour: 'forest', dark: false, user: 5})",
                       "page({type: 'tc-look', colour: 'forest', dark: false, extra: 'x', user: 'a@example.com'})"]))
        self.assertEqual([m for m in out['native'] if m['type'] == 'tc-look'],
                         [{'type': 'tc-look', 'colour': 'ocean', 'dark': True, 'user': 'a@example.com'}, {'type': 'tc-look', 'colour': 'forest', 'dark': False, 'user': 'a@example.com'}])

    def reconnecting(self, *steps):
        """The harness of test_thinclient_get_help_extension with the helper's port that can drop and come back."""
        import test_thinclient_get_help_extension as helpext
        harness = helpext.BACKGROUND_HARNESS.replace('process.argv.slice(1)', 'process.argv.slice(2)')
        for old, new in (("let fromNative = null,", "let drop = null; const later = []; let fromNative = null,"),
                         ("onDisconnect: ev(),", "onDisconnect: {addListener: (f) => { drop = f; }},"),
                         ("setTimeout: () => 0,", "setTimeout: (f, ms) => { if (ms === 5000) later.push(f); return 0; },"),
                         ("{gate, page, hello, commit, closeTab}", "{gate, page, hello, commit, closeTab, drop: () => drop(), back: () => later.splice(0).forEach((f) => f())}")):
            self.assertEqual(harness.count(old), 1, old)
            harness = harness.replace(old, new)
        out = node(harness, str(SHARE / 'consent-extension/background.js'), json.dumps(list(steps)))
        return [m for m in out['native'] if m['type'] == 'tc-look']

    def test_a_look_sent_while_the_helper_is_away_is_sent_when_it_is_back(self):
        """Review of 28 December 2026: the last look is kept for its tab and sent again on reconnect."""
        ocean = {'type': 'tc-look', 'colour': 'ocean', 'dark': True, 'user': 'a@example.com'}
        brick = {'type': 'tc-look', 'colour': 'brick', 'dark': False, 'user': 'a@example.com'}
        self.assertEqual(self.reconnecting("page({type: 'tc-look', colour: 'ocean', dark: true, user: 'a@example.com'})", 'drop()',
                                           "page({type: 'tc-look', colour: 'brick', dark: false, user: 'a@example.com'})", 'back()'), [ocean, brick])
        self.assertEqual(self.reconnecting("page({type: 'tc-look', colour: 'ocean', dark: true, user: 'a@example.com'})", 'drop()', 'back()'),
                         [ocean, ocean], 'sent again after a reconnect')

    def test_a_new_page_in_the_desks_tab_or_its_closing_forgets_it(self):
        ocean = {'type': 'tc-look', 'colour': 'ocean', 'dark': True, 'user': 'a@example.com'}
        for gone in ('commit(1)', 'closeTab(1)'):
            self.assertEqual(self.reconnecting("page({type: 'tc-look', colour: 'ocean', dark: true, user: 'a@example.com'})", gone, 'drop()', 'back()'),
                             [ocean], gone)
        self.assertEqual(self.reconnecting("page({type: 'tc-look', colour: 'ocean', dark: true, user: 'a@example.com'})", 'commit(1, 4)', 'drop()', 'back()'),
                         [ocean, ocean], 'a frame inside the page changes nothing')


# The Web extension's background (test_thinclient_web's harness): the look from the native helper into session storage.
WEB_LOOK_SCENARIO = r"""
(async () => {
  const w = world({}, [{id: 1, windowId: 1, url: STRIP}], {1: 'app'});
  await settle();
  const answers = [{type: 'look', colour: 'ocean', dark: true}, {ok: true}, {type: 'look', colour: 'x;}', dark: true},
                   {type: 'look', colour: 'plum', dark: 'yes'}, undefined, {type: 'look', colour: '', dark: false}];
  const seen = [];
  let asked = 0;
  const shapes = [];
  w.chrome.runtime.sendNativeMessage = (host, msg, cb) => { asked += msg.type === 'look' ? 1 : 0; shapes.push([host, msg]); cb(answers.shift()); };
  for (let i = 0; i < 6; i++) { w.tick(); await settle(); seen.push(w.store.look === undefined ? null : w.store.look); }
  const front = async (url) => { const before = asked; answers.push({type: 'look', colour: '', dark: false});
    w.chrome.runtime.onMessage.fire({cmd: 'look'}, {id: 'x', url}, () => {}); await settle(); return asked - before; };
  const onFront = await front('chrome-extension://x/tabs.html'), fromSite = await front('https://www.tax.example.org/login');
  console.log(JSON.stringify({seen, onFront, fromSite, shapes: shapes.filter((x) => x[1].type === 'look'), all: shapes.length}));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class WebExtension(unittest.TestCase):
    def test_the_look_comes_from_the_native_helper(self):
        harness = web.EXTENSION_HARNESS
        harness = harness[:harness.index('(async () => {\n  const out = {};')] + WEB_LOOK_SCENARIO
        harness = harness.replace('const [script, scenario] = process.argv.slice(2);', 'const [script] = process.argv.slice(2);')
        out = node(harness, str(SHARE / 'web-extension/background.js'))
        ocean = {'colour': 'ocean', 'dark': True}
        self.assertEqual(out['seen'], [ocean, ocean, ocean, ocean, ocean, {'colour': '', 'dark': False}],
                         'only an answer of the agreed shape changes it; the default again when the session forgot it')
        self.assertEqual(out['onFront'], 1, 'read again when our page comes to the front')
        self.assertEqual(out['fromSite'], 0, "a site's page cannot ask")
        self.assertEqual(out['shapes'], [['in.unformat.thinclient_webbt', {'type': 'look'}]] * len(out['shapes']))
        self.assertEqual(len(out['shapes']), out['all'], 'nothing else asked of the helper meanwhile')

    def test_the_helper_is_started_at_most_once_a_minute_by_itself(self):
        background = (SHARE / 'web-extension/background.js').read_text(encoding='utf-8')
        self.assertIn('const LOOK_SECONDS = 60;', background)
        self.assertEqual(background.count('setInterval(readLook'), 1)
        look = (SHARE / 'web-extension/look.js').read_text(encoding='utf-8')
        self.assertIn("window.addEventListener('focus', ask);", look)
        self.assertIn("if (document.visibilityState === 'visible') ask();", look)

    def test_the_pages_put_only_a_name_in_html(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
const out = [];
for (const look of JSON.parse(process.argv[3])) {
  const attrs = {}, store = {look};
  const root = {setAttribute: (k, v) => { attrs[k] = v; }, removeAttribute: (k) => { delete attrs[k]; }};
  const chrome = {runtime: {lastError: undefined, sendMessage: () => {}}, storage: {
    session: {get: (k, cb) => cb(store)}, onChanged: {addListener: () => {}}}};
  vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), {chrome, document: {documentElement: root,
    addEventListener: () => {}, visibilityState: 'visible'}, window: {addEventListener: () => {}}});
  out.push(attrs);
}
console.log(JSON.stringify(out));
"""
        looks = [None, {'colour': 'ocean', 'dark': True}, {'colour': '', 'dark': False}, {'colour': 'ocean;}body{', 'dark': True},
                 {'colour': 'Ocean', 'dark': 'yes'}]
        out = node(script, str(SHARE / 'web-extension/look.js'), json.dumps(looks))
        self.assertEqual(out, [{'data-theme': 'light'}, {'data-colour': 'ocean', 'data-theme': 'dark'}, {'data-theme': 'light'},
                               {'data-theme': 'dark'}, {'data-theme': 'light'}])


class Records(unittest.TestCase):
    def test_the_guide_and_the_decision(self):
        guide = (ROOT / 'docs/guides/thin-clients.md').read_text(encoding='utf-8')
        self.assertIn('## Colour themes', guide)
        self.assertIn('desk-portal.md', guide[guide.index('## Colour themes'):])
        self.assertIn('i need the same look in both places', (ROOT / 'docs/decisions.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
