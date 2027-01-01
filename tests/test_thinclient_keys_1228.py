"""Thin clients: the keys of 28 December 2026 (P198; the owner's points of 28 December 2026, "build all of it, with
picture B"; the Windows client's CONTRACT lines 1 and 2 of that day).

- Ctrl+Tab in the Web window opens the tabs popup, most recently used first (web-extension keys.js and tabswitch.js);
  a quick press opens the tab used before; arrows, Enter, Esc, a click; named as the strip names the tabs.
- Ctrl let go after Ctrl+` or Ctrl+Tab reaches the Desk once as "ctrl-up", whatever window had the keyboard: the kiosk's
  frames (consent-extension ctrl-words.js, background.js, desk-link.js) and the Web window (keys.js -> the strip's eighth
  title word -> tcwindow -> thinclient-web-ctl "keys" -> thinclient-consent-host -> the consent extension). Ctrl+` in
  the Web window reaches the Desk at once as "app-next".
- Meanwhile the arrows, Enter and Esc with Ctrl held become the words left, right, up, down, enter, cancel, only while
  the Desk says it takes them ("keys-1228" in its hello); the image announces "keys-1228" in tc-info's can.
- Alt+Space and Alt+Home in the Web window reach the Desk as "commands" and "home", only while the Desk takes them
  (desk-over {keys} -> thinclient-web-ctl -> desk.json -> the Web extension), by the strip's ninth title word; for
  "commands" the Web window is hidden first unless the Desk shows its popups over it ("over-1228").
- The letters typed after Alt+Space, before the Desk's box has the keyboard, go to that box once the Web window's page
  loses the keyboard, exactly once for each Alt+Space, also when none were typed (text "") (keys.js "typed" -> the
  strip's tenth title word -> tcwindow -> thinclient-web-ctl "keys" {"type": "typed"} -> thinclient-consent-host
  "desk-typed" -> desk-link.js {type: 'typed', text}); never logged, never carried across a sign-out.
Chromium is not run: the image's own files are run in Node against small fakes. Written with AI assistance (Claude).
"""
import io
import json
import shutil
import subprocess
import sys
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_thinclient_sway as sw  # noqa: E402  (its fake sway)
import test_thinclient_web as web  # noqa: E402  (its fakes and the image's modules)

import tclook  # noqa: E402

RFS = web.RFS
WEBEXT = RFS / 'usr/share/thinclient/web-extension'
CONSENT = RFS / 'usr/share/thinclient/consent-extension'
tcwindow = web.tcwindow
consent_host = web.load('thinclient_consent_host_1228', RFS / 'usr/local/sbin/thinclient-consent-host')


def node(script, *args):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'run.js'
        path.write_text(script, encoding='utf-8')
        done = subprocess.run(['node', str(path), *args], capture_output=True, text=True, encoding='utf-8', timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


# A window with keydown / keyup / blur listeners, a tiny DOM for the popup, and chrome.runtime.
PAGE_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, top, own, height, stepsJson, deskOn] = process.argv.slice(2);
const sent = [], on = {keydown: [], keyup: [], keypress: [], blur: []}, heard = [];
const clock = {now: 1000000};   // Date.now for keys.js; later(ms) moves it on
let doc = null;
class El {
  constructor(tag) { this.tag = tag; this.kids = []; this.attrs = {}; this.props = {}; this.style = {cssText: '',
    setProperty: (k, v) => { this.props[k] = v; }}; this.listeners = {}; this.textContent = ''; this.parent = null; }
  append(...k) { for (const c of k) { c.parent = this; this.kids.push(c); } }
  replaceChildren(...k) { this.kids = []; this.append(...k); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  attachShadow() { this.shadow = new El('#shadow'); return this.shadow; }
  focus() { doc.activeElement = this; }
  remove() { if (this.parent) this.parent.kids = this.parent.kids.filter((x) => x !== this); this.parent = null; }
  get isConnected() { let e = this; while (e.parent) e = e.parent; return e === doc.body; }
}
doc = {body: new El('body'), activeElement: null, inFrame: false, hasFocus() { return this.inFrame; }, createElement: (t) => new El(t), createElementNS: (ns, t) => new El(t)};
doc.documentElement = doc.body;
const before = new El('input'); doc.body.append(before); doc.activeElement = before;
const window = {addEventListener: (t, f) => { if (on[t]) on[t].push(f); }, innerHeight: Number(height || 800)};
if (top === '1') window.top = window;
const chrome = {runtime: {id: 'x', lastError: undefined,
  sendMessage: (m, cb) => { sent.push(m); cb && cb(m.cmd === 'desk-words' ? {on: deskOn === '1'} : undefined); },
  onMessage: {addListener: (f) => heard.push(f)}},
  tabs: {getCurrent: (cb) => cb({id: 5})}};
vm.runInNewContext(fs.readFileSync(script, 'utf8'), {window, chrome, document: doc,
  location: {protocol: own === '1' ? 'chrome-extension:' : 'https:'}, Object, String, Array, Number,
  Date: {now: () => clock.now}});
const key = (type, o) => { const e = Object.assign({isTrusted: true, ctrlKey: false, altKey: false, shiftKey: false,
  metaKey: false, repeat: false, stopped: 0, preventDefault() { this.stopped++; }, stopImmediatePropagation() { this.stopped++; }}, o);
  on[type].forEach((f) => f(e)); return e.stopped; };
const tell = (m, s) => heard.forEach((f) => f(m, Object.assign({id: 'x'}, s || {})));
const host = () => doc.body.kids.find((k) => k.shadow);
const box = () => host() && host().shadow.kids.find((k) => k.attrs.role === 'listbox');
const out = {steps: []};
for (const s of JSON.parse(stepsJson || '[]')) {
  const r = vm.runInNewContext(s, {key, tell, blur: () => on.blur.forEach((f) => f({})), host, box, doc, before,
    later: (ms) => { clock.now += ms; }});
  out.steps.push(r === undefined ? null : r);
}
out.sent = sent.filter((m) => m.cmd !== 'desk-words');
out.asked = sent.length - out.sent.length;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class WebKeys(unittest.TestCase):
    """keys.js in a Web window."""

    def page(self, *steps, top=False, own=False, height=800, desk=False):
        return node(PAGE_HARNESS, str(WEBEXT / 'keys.js'), '1' if top else '0', '1' if own else '0', str(height),
                    json.dumps(list(steps)), '1' if desk else '0')

    ALT_KEYS = ("key('keydown', {altKey: true, key: ' ', code: 'Space'})",
                "key('keydown', {altKey: true, key: ' ', code: 'Space', repeat: true})",   # held: once
                "key('keydown', {altKey: true, key: 'Home', code: 'Home'})",
                "key('keydown', {altKey: true, shiftKey: true, key: 'Home', code: 'Home'})",
                "key('keydown', {altKey: true, ctrlKey: true, key: ' ', code: 'Space'})",
                "key('keydown', {altKey: true, metaKey: true, key: ' ', code: 'Space'})",
                "key('keydown', {key: ' ', code: 'Space'})",
                "key('keydown', {isTrusted: false, altKey: true, key: ' ', code: 'Space'})",
                "key('keydown', {altKey: true, key: 'End', code: 'End'})",
                "key('keydown', {altKey: true, key: '`', code: 'Backquote'})",              # Alt+`: Home too
                "key('keydown', {altKey: true, shiftKey: true, key: '~', code: 'Backquote'})",
                "key('keydown', {altKey: true, ctrlKey: true, key: '`', code: 'Backquote'})")

    def each(self, keys):
        # each key on its own: the page loses the keyboard after it (the Desk's box takes it), so no key holds the next
        return [s for k in keys for s in (k, 'blur()')]

    def test_alt_space_and_alt_home_go_to_a_desk_that_takes_them(self):
        out = self.page(*self.each(self.ALT_KEYS), desk=True)
        self.assertEqual(out['asked'], 1)                   # asked when the page loads (and at every focus)
        out['steps'] = out['steps'][::2]
        self.assertEqual(out['steps'], [2, 2, 2, 0, 0, 0, 0, 0, 0, 2, 0, 0])
        self.assertEqual(out['sent'], [{'cmd': 'desk-word', 'word': 'commands'}, {'cmd': 'typed', 'text': ''},
                                       {'cmd': 'desk-word', 'word': 'home'}, {'cmd': 'desk-word', 'word': 'home'}])

    def test_without_the_desk_taking_them_they_stay_the_pages(self):
        out = self.page(*self.ALT_KEYS)
        self.assertEqual(out['steps'], [0] * 12)
        self.assertEqual(out['sent'], [])

    def test_keys_typed_before_the_box_has_the_keyboard_never_reach_the_site(self):
        # Alt+Space, then "dr" quickly: kept from the page; the Desk's keys still work; after the page lost the
        # keyboard, a key is the page's again (the hold of 4 seconds at most ends at the blur)
        steps = ["key('keydown', {altKey: true, key: ' ', code: 'Space'})",
                 "key('keydown', {key: 'd', code: 'KeyD'})", "key('keypress', {key: 'd', code: 'KeyD'})",
                 "key('keyup', {key: 'd', code: 'KeyD'})", "key('keydown', {key: 'r', code: 'KeyR'})",
                 "key('keydown', {altKey: true, key: 'Home', code: 'Home'})",
                 "blur()", "key('keydown', {key: 'i', code: 'KeyI'})"]
        out = self.page(*steps, desk=True)
        self.assertEqual(out['steps'][:6], [2, 2, 2, 2, 2, 2])
        self.assertEqual(out['steps'][7], 0)
        self.assertEqual(out['sent'], [{'cmd': 'desk-word', 'word': 'commands'}, {'cmd': 'desk-word', 'word': 'home'}])

    ALT_SPACE = "key('keydown', {altKey: true, key: ' ', code: 'Space'})"

    @staticmethod
    def typing(text):
        return [f"key('keydown', {{key: {json.dumps(c)}, code: 'Key'}})" for c in text]

    def test_the_hold_is_4_seconds(self):
        source = (WEBEXT / 'keys.js').read_text(encoding='utf-8')
        self.assertIn('const HOLD_MS = 4000;', source)
        out = self.page(self.ALT_SPACE, 'later(3900)', "key('keydown', {key: 'd', code: 'KeyD'})", 'later(200)',
                        "key('keydown', {key: 'r', code: 'KeyR'})", desk=True)
        self.assertEqual((out['steps'][2], out['steps'][4]), (2, 0))    # held until 4 seconds, then the page's

    def test_letters_after_alt_space_go_to_the_desk_once_in_order_when_the_page_loses_the_keyboard(self):
        steps = [self.ALT_SPACE, *self.typing('dr'),
                 "key('keydown', {shiftKey: true, key: 'I', code: 'KeyI'})",          # Shift: a letter as typed
                 "key('keydown', {key: 'Enter', code: 'Enter'})",                      # named keys: dropped
                 "key('keydown', {key: 'Tab', code: 'Tab'})",
                 "key('keydown', {key: 'Escape', code: 'Escape'})",
                 "key('keydown', {key: 'Shift', code: 'ShiftLeft'})",
                 "key('keydown', {ctrlKey: true, key: 'a', code: 'KeyA'})",             # with Ctrl, Alt or Win: dropped
                 "key('keydown', {altKey: true, key: 'b', code: 'KeyB'})",
                 "key('keydown', {metaKey: true, key: 'c', code: 'KeyC'})",
                 "key('keydown', {isTrusted: false, key: 'x', code: 'KeyX'})",          # not a real key: nothing
                 *self.typing('ve '), 'later(1000)', 'blur()', 'blur()',
                 "key('keydown', {key: 'z', code: 'KeyZ'})", 'blur()']
        out = self.page(*steps, desk=True)
        self.assertEqual(out['steps'][1:12], [2] * 10 + [0])
        self.assertEqual(out['sent'], [{'cmd': 'desk-word', 'word': 'commands'}, {'cmd': 'typed', 'text': 'drIve '}])

    def test_no_letters_after_alt_home_alt_backquote_or_ctrl_backquote(self):
        for first in ("key('keydown', {altKey: true, key: 'Home', code: 'Home'})",
                      "key('keydown', {altKey: true, key: '`', code: 'Backquote'})",
                      "key('keydown', {ctrlKey: true, key: '`', code: 'Backquote'})"):
            out = self.page(first, "key('keyup', {key: 'Control', code: 'ControlLeft'})", *self.typing('drive'),
                            'blur()', desk=True)
            self.assertEqual(out['steps'][2:7], [2] * 5, first)            # still kept from the page
            self.assertFalse([m for m in out['sent'] if m['cmd'] == 'typed'], first)
        # Alt+Space, then Alt+Home before the box: the letters are for the home page's way, not the box: dropped
        out = self.page(self.ALT_SPACE, *self.typing('dr'), "key('keydown', {altKey: true, key: 'Home', code: 'Home'})",
                        *self.typing('iv'), 'blur()', desk=True)
        self.assertFalse([m for m in out['sent'] if m['cmd'] == 'typed'])

    def test_at_most_100_letters(self):
        out = self.page(self.ALT_SPACE, *self.typing('abcdefghij' * 11), 'blur()', desk=True)
        self.assertEqual(out['sent'][-1], {'cmd': 'typed', 'text': 'abcdefghij' * 10})
        self.assertEqual(out['steps'][1:111], [2] * 110)                    # all kept from the page

    def test_letters_are_dropped_when_the_hold_ends_without_the_page_losing_the_keyboard(self):
        out = self.page(self.ALT_SPACE, *self.typing('dr'), 'later(4001)', 'blur()', desk=True)
        self.assertEqual(out['sent'], [{'cmd': 'desk-word', 'word': 'commands'}])
        out = self.page(self.ALT_SPACE, *self.typing('dr'), 'later(4001)', *self.typing('x'), 'blur()', desk=True)
        self.assertEqual(out['sent'], [{'cmd': 'desk-word', 'word': 'commands'}])
        self.assertEqual(out['steps'][4], 0)                                # the page's again
        out = self.page(self.ALT_SPACE, 'later(4001)', 'blur()', desk=True)  # nothing typed, the hold ended: nothing
        self.assertEqual(out['sent'], [{'cmd': 'desk-word', 'word': 'commands'}])

    def test_nothing_typed_still_sends_one_empty_text_on_the_blur(self):
        out = self.page(self.ALT_SPACE, "key('keydown', {key: 'Enter', code: 'Enter'})", 'blur()', 'blur()', desk=True)
        self.assertEqual(out['sent'], [{'cmd': 'desk-word', 'word': 'commands'}, {'cmd': 'typed', 'text': ''}])

    def test_one_typed_for_each_alt_space(self):
        out = self.page(self.ALT_SPACE, *self.typing('a'), 'blur()', 'blur()',
                        self.ALT_SPACE, "key('keydown', {altKey: true, key: ' ', code: 'Space', repeat: true})",
                        'blur()', 'blur()', desk=True)
        self.assertEqual(out['sent'], [{'cmd': 'desk-word', 'word': 'commands'}, {'cmd': 'typed', 'text': 'a'},
                                       {'cmd': 'desk-word', 'word': 'commands'}, {'cmd': 'typed', 'text': ''}])

    def test_a_second_alt_space_before_the_blur_drops_the_first_letters(self):
        out = self.page(self.ALT_SPACE, *self.typing('ab'), self.ALT_SPACE, *self.typing('c'), 'blur()', desk=True)
        self.assertEqual(out['sent'], [{'cmd': 'desk-word', 'word': 'commands'}, {'cmd': 'desk-word', 'word': 'commands'},
                                       {'cmd': 'typed', 'text': 'c'}])

    def test_without_the_desk_taking_alt_space_no_letters_are_taken(self):
        out = self.page(self.ALT_SPACE, *self.typing('dr'), 'blur()')
        self.assertEqual((out['steps'][:3], out['sent']), ([0, 0, 0], []))

    def test_the_keyboard_moving_into_a_frame_of_the_page_sends_nothing_yet(self):
        steps = ["key('keydown', {altKey: true, key: ' ', code: 'Space'})",
                 "key('keydown', {key: 'd', code: 'KeyD'})",
                 "(doc.inFrame = true, blur())",                      # into a frame of this page: the page keeps it
                 "key('keydown', {key: 'r', code: 'KeyR'})",          # still held back
                 "(doc.inFrame = false, blur())"]                     # the page lost the keyboard: one typed
        out = self.page(*steps, desk=True)
        self.assertEqual(out['steps'][3], 2)
        self.assertEqual(out['sent'], [{'cmd': 'desk-word', 'word': 'commands'}, {'cmd': 'typed', 'text': 'dr'}])

    def test_ctrl_backquote_holds_the_keys_too(self):
        out = self.page("key('keydown', {ctrlKey: true, key: '`', code: 'Backquote'})",
                        "key('keydown', {ctrlKey: true, key: 'a', code: 'KeyA'})", desk=True)
        self.assertEqual(out['steps'], [2, 2])
        self.assertEqual(out['sent'], [{'cmd': 'to-desk'}])

    def test_ctrl_tab_opens_the_popup_and_the_release_and_moves_are_told(self):
        out = self.page("key('keydown', {ctrlKey: true, key: 'Tab', code: 'Tab'})",
                        "key('keydown', {ctrlKey: true, key: 'ArrowLeft', code: 'ArrowLeft'})",
                        "key('keydown', {ctrlKey: true, key: 'Enter', code: 'Enter'})",
                        "key('keydown', {ctrlKey: true, key: 'Escape', code: 'Escape'})",
                        "key('keydown', {ctrlKey: true, shiftKey: true, key: 'Tab', code: 'Tab'})",
                        "key('keyup', {ctrlKey: false, key: 'Control', code: 'ControlLeft'})",
                        "key('keydown', {ctrlKey: true, key: 'ArrowLeft', code: 'ArrowLeft'})")   # after: the page's
        self.assertEqual(out['steps'], [2, 2, 2, 2, 2, 0, 0])
        self.assertEqual(out['sent'], [{'cmd': 'tab-key', 'by': 1}, {'cmd': 'tab-move', 'key': 'left'},
                                       {'cmd': 'tab-move', 'key': 'enter'}, {'cmd': 'tab-move', 'key': 'cancel'},
                                       {'cmd': 'tab-key', 'by': -1}, {'cmd': 'tab-up'}])

    def test_the_release_after_ctrl_backquote_is_told_once_and_not_after_the_window_left(self):
        out = self.page("key('keydown', {ctrlKey: true, key: '`', code: 'Backquote'})",
                        "key('keydown', {ctrlKey: true, key: '`', code: 'Backquote', repeat: true})",
                        "key('keyup', {ctrlKey: true, key: '`', code: 'Backquote'})",     # Ctrl still held
                        "key('keyup', {key: 'Control', code: 'ControlLeft'})",
                        "key('keyup', {key: 'Control', code: 'ControlLeft'})",            # once
                        "key('keydown', {ctrlKey: true, key: '`', code: 'Backquote'})",
                        "blur()",                                                       # the window was hidden
                        "key('keyup', {key: 'Control', code: 'ControlLeft'})",
                        "key('keydown', {isTrusted: false, ctrlKey: true, key: '`', code: 'Backquote'})",
                        "key('keyup', {isTrusted: false, key: 'Control', code: 'ControlLeft'})")
        self.assertEqual(out['sent'], [{'cmd': 'to-desk'}, {'cmd': 'ctrl-up'}, {'cmd': 'to-desk'}])

    def test_the_popup_is_drawn_in_the_top_frame_as_text_and_holds_the_keyboard(self):
        items = [{'name': 'Tax portal', 'icon': 'data:image/png;base64,AA=='}, {'name': '<b>x</b>', 'plus': True},
                 {'name': 'Sales tax', 'icon': 'javascript:alert(1)'}]
        out = self.page(
            f"tell({{type: 'tabs-popup', items: {json.dumps(items)}, at: 1, "
            "colours: {'--surface': '#182a32', '--x': 'red;', 'bad name': '#fff'}})",
            "box().kids.map((b) => [b.attrs['aria-selected'], b.kids[1].textContent, "
            "b.kids[0].kids.length ? b.kids[0].kids[0].tag : b.kids[0].textContent])",
            "box().props",
            "doc.activeElement === box()",
            "key('keydown', {key: 'a', code: 'KeyA'})",                     # the page behind gets no key
            "key('keydown', {key: 'ArrowRight', code: 'ArrowRight'})",
            "key('keyup', {key: 'Control', code: 'ControlLeft'})",
            "tell({type: 'tabs-popup', items: null})",
            "[!!host(), doc.activeElement === before]",
            "key('keydown', {key: 'a', code: 'KeyA'})", top=True)
        self.assertEqual(out['steps'][1], [['false', 'Tax portal', 'img'], ['true', '<b>x</b>', 'svg'],
                                           ['false', 'Sales tax', 'S']])
        self.assertEqual(out['steps'][2], {'--surface': '#182a32'})
        self.assertTrue(out['steps'][3])
        self.assertEqual(out['steps'][4:7], [2, 2, 2])
        self.assertEqual(out['steps'][8], [False, True])
        self.assertEqual(out['steps'][9], 0)
        self.assertEqual(out['sent'], [{'cmd': 'tab-move', 'key': 'right'}, {'cmd': 'tab-up'}])

    def test_no_popup_in_a_frame_in_the_strips_row_or_in_another_of_our_pages(self):
        draw = "tell({type: 'tabs-popup', items: [{name: 'A'}], at: 0, tab: 9})"
        self.assertEqual(self.page(draw, '!!host()')['steps'][1], False)                         # a site's frame
        self.assertEqual(self.page(draw, '!!host()', top=True, height=40)['steps'][1], False)    # the row alone
        self.assertEqual(self.page(draw, '!!host()', top=True, own=True)['steps'][1], False)     # another tab's
        self.assertEqual(self.page(draw.replace('tab: 9', 'tab: 5'), '!!host()', top=True, own=True)['steps'][1],
                         True)


TABSWITCH_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, css, stepsJson] = process.argv.slice(2);
const toTabs = [], toPages = [], activated = [], store = {};
const ev = () => { const l = []; return {addListener: (f) => l.push(f), fire: (...a) => l.forEach((f) => f(...a))}; };
const chrome = {runtime: {id: 'x', lastError: undefined, getURL: (p) => 'chrome-extension://x/' + p, onMessage: ev(),
                          sendMessage: (m, cb) => { toPages.push(m); cb && cb(); }},
  tabs: {sendMessage: (id, m, o, cb) => { toTabs.push([id, m, o]); cb && cb(); }},
  storage: {onChanged: ev(), session: {get: (k, cb) => cb({look: {colour: 'ocean', dark: true}}),
                                       set: (o) => Object.assign(store, o)}}};
const ctx = {chrome, fetch: async () => ({text: async () => fs.readFileSync(css, 'utf8')}), setTimeout, clearTimeout,
             Promise, JSON, Object, Array, Number, String, Set, Math, console,
             st: {tabs: [{site: 'tax'}, {site: 'gst'}, {site: '+1', plus: true, host: 'www.example.org'},
                         {site: '+2', plus: true, host: ''}], active: 'tax'},
             cfg: {sites: [{id: 'tax', name: 'Tax portal', icon: 'data:image/png;base64,AA=='}, {id: 'gst', name: 'Sales tax'}]},
             ready: Promise.resolve()};
ctx.activate = (s) => { activated.push(s); ctx.st.active = s; };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(script, 'utf8'), ctx);
const SITE = {id: 'x', tab: {id: 7}, url: 'https://www.tax.example.org/'};
const OWN = {id: 'x', tab: {id: 1}, url: 'chrome-extension://x/tabs.html'};
const say = (m, s) => chrome.runtime.onMessage.fire(m, s || SITE, () => {});
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const use = (site) => chrome.storage.onChanged.fire({st: {newValue: {active: site}}}, 'session');
(async () => {
  await wait(20);
  for (const s of JSON.parse(stepsJson)) {
    await vm.runInNewContext(s, {say, wait, ctx, OWN, use});
    await wait(5);
  }
  console.log(JSON.stringify({activated, toTabs, toPages, used: store.tabsUsed}));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TabsPopup(unittest.TestCase):
    """tabswitch.js: the order, the quick press, the popup's state and what the window is told to draw."""

    def run_steps(self, *steps):
        return node(TABSWITCH_HARNESS, str(WEBEXT / 'tabswitch.js'), str(WEBEXT / 'colours.css'),
                    json.dumps(list(steps)))

    def test_a_quick_press_opens_the_tab_used_before_without_the_popup(self):
        out = self.run_steps("use('gst')", "use('tax')", "say({cmd: 'tab-key', by: 1})", "say({cmd: 'tab-up'})")
        self.assertEqual((out['activated'], out['toTabs']), (['gst'], []))

    def test_held_the_popup_shows_most_recent_first_named_as_the_strip_and_moves(self):
        out = self.run_steps("use('+1')", "use('tax')", "say({cmd: 'tab-key', by: 1})", 'wait(200)',
                             "say({cmd: 'tab-key', by: 1})", "say({cmd: 'tab-move', key: 'left'})",
                             "say({cmd: 'tab-move', key: 'up'})", "say({cmd: 'tab-move', key: 'down'})",
                             "say({cmd: 'tab-up'})")
        draws = [m for _tab, m, _o in out['toTabs']]
        self.assertTrue(all(t == 7 and o == {'frameId': 0} for t, _m, o in out['toTabs']))
        self.assertEqual([i['name'] for i in draws[0]['items']], ['Tax portal', 'www.example.org', 'Sales tax', 'New tab'])
        self.assertEqual(draws[0]['items'][0]['icon'], 'data:image/png;base64,AA==')
        self.assertTrue(draws[0]['items'][1]['plus'])
        self.assertEqual([d['at'] for d in draws[:5]], [1, 2, 1, 0, 1])
        self.assertEqual(draws[-1], {'type': 'tabs-popup', 'items': None})
        self.assertEqual(out['activated'], ['+1'])
        # the person's colours (ocean, dark), as colours.css gives them
        self.assertEqual(draws[0]['colours']['--surface'], '#182a32')
        self.assertEqual(draws[0]['colours']['--button'], '#4c8e9b')

    def test_esc_and_a_click_beside_close_a_click_on_a_tab_opens_it(self):
        out = self.run_steps("say({cmd: 'tab-key', by: -1})", "say({cmd: 'tab-move', key: 'cancel'})",
                             "say({cmd: 'tab-key', by: 1})", "say({cmd: 'tab-cancel'})",
                             "say({cmd: 'tab-key', by: 1})", "say({cmd: 'tab-pick', at: 9})",
                             "say({cmd: 'tab-pick', at: 3})", "say({cmd: 'tab-up'})")
        self.assertEqual(out['activated'], ['+2'])

    def test_shift_marks_the_least_recent_and_our_own_page_is_told_by_its_tab(self):
        out = self.run_steps("say({cmd: 'tab-key', by: -1}, OWN)", 'wait(200)',
                             "say({cmd: 'tab-move', key: 'enter'}, OWN)")
        self.assertEqual(out['toTabs'], [])
        self.assertEqual(out['toPages'][0]['tab'], 1)
        self.assertEqual(out['toPages'][0]['at'], 3)
        self.assertEqual(out['activated'], ['+2'])

    def test_one_tab_in_front_alone_opens_nothing(self):
        out = self.run_steps("ctx.st.tabs = [{site: 'tax'}]", "say({cmd: 'tab-key', by: 1})", 'wait(200)',
                             "say({cmd: 'tab-up'})")
        self.assertEqual((out['activated'], out['toTabs']), ([], []))

    def test_the_background_loads_it_and_counts_the_release_for_the_title(self):
        background = (WEBEXT / 'background.js').read_text(encoding='utf-8')
        self.assertIn("if (typeof importScripts === 'function') importScripts('tabswitch.js');", background)
        self.assertIn("else if (msg.cmd === 'ctrl-up') { st.up = (st.up || 0) + 1; save(); }", background)
        tabs = (WEBEXT / 'tabs.js').read_text(encoding='utf-8')
        self.assertIn("${both ? '-' : addr} ${up} ${word} ${typed}`", tabs)

    def test_the_background_counts_alt_keys_only_while_the_desk_takes_them(self):
        background = (WEBEXT / 'background.js').read_text(encoding='utf-8')
        self.assertIn("if (a && a.type === 'look') deskWords = a.keys === true;", background)
        # Alt+Space and Alt+Home count only while the Desk takes them; Ctrl+Shift+` has its own answer (1 January 2027)
        self.assertIn("else if (msg.cmd === 'desk-word' && (msg.word === 'app-previous' ? deskTaken :", background)
        self.assertIn("deskWords && (msg.word === 'commands' || msg.word === 'home'))) {", background)
        self.assertIn("if (msg.cmd === 'desk-words') {", background)
        self.assertIn("reply(deskTaken ? {on: deskWords, taken: true} : {on: deskWords})", background)   # 1 January 2027

    def test_the_background_keeps_the_letters_after_alt_space_for_a_few_seconds_only_while_the_desk_takes_them(self):
        background = (WEBEXT / 'background.js').read_text(encoding='utf-8')
        self.assertIn("else if (msg.cmd === 'typed' && deskWords && typedOk(msg.text)) deskTyped(msg.text);", background)
        self.assertIn('const TYPED_MAX = 100;', background)
        self.assertIn('const TYPED_KEEP_MS = 5000;', background)
        self.assertIn('if (st.typed && st.typed.seq === seq) { st.typed = null; save(); }', background)
        # a worker that starts again (a lost timer, a new session) never hands on letters typed earlier
        self.assertIn('if (st.typed) { st.typed = null; save(); }', background)
        self.assertIn("return typeof text === 'string' && text.length <= TYPED_MAX &&", background)
        self.assertNotRegex(background, r'console\.[a-z]+\([^)]*typed')
        tabs = (WEBEXT / 'tabs.js').read_text(encoding='utf-8')
        self.assertIn('const TYPED_B64_MAX = 400;', tabs)
        self.assertIn("const typed = letters !== null && letters.length <= TYPED_B64_MAX ? `${st.typed.seq}:${letters}` "
                      ": '-';", tabs)


class StripTitleRelease(unittest.TestCase):
    """tcwindow: the strip's eighth word, handed to thinclient-web-ctl once per release, after the switch."""
    STRIP = sw.TabStrip.STRIP

    def setUp(self):
        patcher = mock.patch.object(tcwindow, 'owner_uid', lambda pid, proc='/proc': sw.UIDS.get(pid))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.fake = sw.FakeSway()
        self.sway = tcwindow.Sway(connect=lambda: sw.FakeIPC(self.fake))
        self.sway.users(sw.WEB_UID, sw.KIOSK_UID)
        self.sway.later = lambda seconds, call: None
        self.calls = []
        self.sway.on_switch = lambda: self.calls.append('switch')
        self.sway.on_ctrl_up = lambda: self.calls.append('up')

    def title(self, text):
        return {'change': 'title', 'container': {'id': 7, 'pid': sw.WEB_PID, 'app_id': self.STRIP, 'name': text}}

    def test_once_per_release_after_the_switch_and_not_for_the_start_value(self):
        self.sway.shown = True
        self.fake.answers[tcwindow.GET_TREE] = sw.tree(tiled=[sw.view(5, sw.DESK_PID, 'chrome-desk')],
                                                       floating=[sw.view(7, sw.WEB_PID, self.STRIP)])
        self.fake.events = [{'change': 'new', 'container': {'id': 7, 'pid': sw.WEB_PID, 'app_id': self.STRIP,
                                                            'name': ''}},
                            self.title('tcweb-tabs - 40 - - 3 - 4'),       # the start values: the switch only
                            self.title('tcweb-tabs - 40 - - 4 - 5'),       # a quick press: switch, then up
                            self.title('tcweb-tabs - 40 - - 4 - 5'),       # the same: nothing
                            self.title('tcweb-tabs - 40 - - 4 -'),          # a new strip
                            self.title('tcweb-tabs - 40 - - 4 - 1')]
        self.sway.watch(sw.WEB_UID, sw.KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertEqual(self.calls, ['switch', 'switch', 'up', 'up'])
        self.assertRegex('tcweb-tabs tax 40 tax:3 - 12 - 9', tcwindow.STRIP_TITLE)
        self.assertNotRegex('tcweb-tabs tax 40 tax:3 - 12 - x', tcwindow.STRIP_TITLE)
        self.sway.reset_tabs()
        self.assertEqual((self.sway.up_seq, self.sway.up_wanted), (None, False))

    def test_the_ninth_word_hands_each_alt_key_once_and_not_the_start_value(self):
        words = []
        self.sway.on_word = words.append
        self.sway.shown = True
        self.fake.answers[tcwindow.GET_TREE] = sw.tree(tiled=[sw.view(5, sw.DESK_PID, 'chrome-desk')],
                                                       floating=[sw.view(7, sw.WEB_PID, self.STRIP)])
        self.fake.events = [{'change': 'new', 'container': {'id': 7, 'pid': sw.WEB_PID, 'app_id': self.STRIP,
                                                            'name': ''}},
                            self.title('tcweb-tabs - 40 - - - - - 2:home'),     # the start value: nothing
                            self.title('tcweb-tabs - 40 - - - - - 3:commands'),
                            self.title('tcweb-tabs - 40 - - - - - 3:commands'),  # the same: nothing
                            self.title('tcweb-tabs - 40 - - - - - 4:home'),
                            self.title('tcweb-tabs - 40 - - - - - 5:paste')]     # not a word: the title is not ours
        self.sway.watch(sw.WEB_UID, sw.KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertEqual(words, ['commands', 'home'])
        self.assertEqual(self.calls, [])
        self.assertRegex('tcweb-tabs tax 40 tax:3 - 12 - 9 7:home', tcwindow.STRIP_TITLE)
        self.assertRegex('tcweb-tabs tax 40 tax:3 - 12 - 9 -', tcwindow.STRIP_TITLE)
        self.assertNotRegex('tcweb-tabs tax 40 tax:3 - 12 - 9 7:home x', tcwindow.STRIP_TITLE)
        self.sway.reset_tabs()
        self.assertEqual((self.sway.word_seq, self.sway.word_wanted), (None, None))

    @staticmethod
    def b64(text):
        import base64
        return base64.urlsafe_b64encode(text.encode('utf-8')).decode('ascii').rstrip('=')

    def test_the_tenth_word_hands_the_letters_once_after_the_word_and_not_the_start_value(self):
        order = []
        self.sway.on_word = lambda w: order.append(('word', w))
        self.sway.on_typed = lambda t: order.append(('typed', t))
        self.sway.shown = True
        self.fake.answers[tcwindow.GET_TREE] = sw.tree(tiled=[sw.view(5, sw.DESK_PID, 'chrome-desk')],
                                                       floating=[sw.view(7, sw.WEB_PID, self.STRIP)])
        b = self.b64
        self.fake.events = [{'change': 'new', 'container': {'id': 7, 'pid': sw.WEB_PID, 'app_id': self.STRIP,
                                                            'name': ''}},
                            self.title(f'tcweb-tabs - 40 - - - - - - 1:{b("old")}'),        # the start value: nothing
                            self.title('tcweb-tabs - 40 - - - - - - -'),                    # cleared
                            self.title(f'tcweb-tabs - 40 - - - - - 3:commands 2:{b("drive")}'),
                            self.title(f'tcweb-tabs - 40 - - - - - 3:commands 2:{b("drive")}'),   # the same: nothing
                            self.title('tcweb-tabs - 40 - - - - - 3:commands -'),
                            self.title(f'tcweb-tabs - 40 - - - - - 3:commands 3:{b("a" * 101)}'),  # too long: nothing
                            self.title(f'tcweb-tabs - 40 - - - - - 3:commands 4:{b("a" + chr(9) + "b")}'),  # a tab
                            self.title(f'tcweb-tabs - 40 - - - - - 3:commands 5:{b("Mähler 2")}'),
                            self.title('tcweb-tabs - 40 - - - - - 4:commands 6:'),            # nothing typed: once
                            self.title('tcweb-tabs - 40 - - - - - 4:commands 6:'),
                            self.title('tcweb-tabs - 40 - - - - - 3:commands 7:!!')]           # not ours: nothing
        self.sway.watch(sw.WEB_UID, sw.KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertEqual(order, [('word', 'commands'), ('typed', 'drive'), ('typed', 'Mähler 2'), ('word', 'commands'),
                                 ('typed', '')])
        self.assertEqual(tcwindow.typed_text(''), '')
        self.assertRegex(f'tcweb-tabs tax 40 tax:3 - 12 - 9 7:home 8:{b("x" * 100)}', tcwindow.STRIP_TITLE)
        self.assertNotRegex(f'tcweb-tabs tax 40 tax:3 - 12 - 9 7:home 8:{"A" * 401}', tcwindow.STRIP_TITLE)
        self.assertNotRegex('tcweb-tabs tax 40 tax:3 - 12 - 9 7:home - x', tcwindow.STRIP_TITLE)
        self.assertEqual(tcwindow.typed_text(b('中' * 100)), '中' * 100)    # 300 bytes: 400 in base64url, the most
        self.assertIsNone(tcwindow.typed_text('%%%'))
        self.sway.reset_tabs()
        self.assertEqual((self.sway.typed_seq, self.sway.typed_wanted), (None, None))

    def test_nothing_typed_is_carried_across_a_sign_out(self):
        got = []
        self.sway.on_typed = got.append
        self.sway.shown = True
        self.fake.answers[tcwindow.GET_TREE] = sw.tree(tiled=[sw.view(5, sw.DESK_PID, 'chrome-desk')],
                                                       floating=[sw.view(7, sw.WEB_PID, self.STRIP)])
        self.fake.events = [{'change': 'new', 'container': {'id': 7, 'pid': sw.WEB_PID, 'app_id': self.STRIP,
                                                            'name': ''}},
                            self.title('tcweb-tabs - 40 - - - - - - -'),
                            self.title(f'tcweb-tabs - 40 - - - - - - 1:{self.b64("first")}')]
        self.sway.watch(sw.WEB_UID, sw.KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertEqual(got, ['first'])
        # the sign-out wipes the session (thinclient-web-ctl wipe -> reset_tabs); a late title of the old strip, with
        # a new number, is only a start value: nothing of the old session is handed on
        self.sway.reset_tabs()
        self.assertIsNone(self.sway._strip_title(f'tcweb-tabs - 40 - - - - - - 2:{self.b64("late")}'))
        self.assertIsNone(self.sway.take_typed())
        self.sway._strip_title(f'tcweb-tabs - 40 - - - - - - 3:{self.b64("next")}')   # the next session's: once
        self.assertEqual(self.sway.take_typed(), 'next')

    def test_the_letters_are_never_logged_by_the_watch(self):
        logged = []
        self.sway.log = logged.append
        self.sway.on_typed = lambda t: (_ for _ in ()).throw(RuntimeError(t))   # fails, with the text in the error
        self.sway.shown = True
        self.fake.answers[tcwindow.GET_TREE] = sw.tree(tiled=[sw.view(5, sw.DESK_PID, 'chrome-desk')],
                                                       floating=[sw.view(7, sw.WEB_PID, self.STRIP)])
        self.fake.events = [{'change': 'new', 'container': {'id': 7, 'pid': sw.WEB_PID, 'app_id': self.STRIP,
                                                            'name': ''}},
                            self.title('tcweb-tabs - 40 - - - - - - -'),
                            self.title(f'tcweb-tabs - 40 - - - - - - 1:{self.b64("secretword")}')]
        self.sway.watch(sw.WEB_UID, sw.KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertIn('keys: the letters typed in the Web window could not be passed on', logged)
        self.assertFalse([x for x in logged if 'secretword' in str(x) or self.b64('secretword') in str(x)])


class FakeSock:
    def __init__(self):
        self.lines = []

    def sendall(self, data):
        self.lines.append(json.loads(data.decode('utf-8')))


class WebCtlKeys(web.CtlCase):
    """thinclient-web-ctl: Ctrl+` and its release from a Web window go to the listeners of "keys"."""

    def test_the_press_and_the_release_reach_the_listener_in_order(self):
        sock, stop = FakeSock(), threading.Event()
        listener = threading.Thread(target=self.ctl.keys.listen, args=(sock, stop))
        listener.start()
        for _ in range(200):
            if self.ctl.keys.listeners:
                break
            threading.Event().wait(0.01)
        self.assertFalse(self.window.on_ctrl_up())          # no Web browser: nothing
        self.kiosk('show')
        self.assertTrue(self.window.on_switch())
        self.assertTrue(self.window.on_ctrl_up())
        self.ctl.keys.tell('something-else')
        for _ in range(200):
            if len(sock.lines) >= 2:
                break
            threading.Event().wait(0.01)
        stop.set()
        listener.join(5)
        self.assertEqual(sock.lines, [{'type': 'key', 'key': 'app-next'}, {'type': 'key', 'key': 'ctrl-up'}])
        self.assertEqual(self.ctl.keys.listeners, [])
        self.assertEqual(self.ctl.status()['switched'], 1)

    def listen(self):
        sock, stop = FakeSock(), threading.Event()
        listener = threading.Thread(target=self.ctl.keys.listen, args=(sock, stop))
        listener.start()
        for _ in range(200):
            if self.ctl.keys.listeners:
                break
            threading.Event().wait(0.01)
        return sock, stop, listener

    def desk_over(self, on, keys):
        self.ctl.dispatch(self.system.kiosk.pw_uid, {'verb': 'desk-over', 'args': {'on': on, 'keys': keys}}, None)

    def test_alt_space_hides_the_web_window_unless_the_desk_shows_its_popups_over_it(self):
        sock, stop, listener = self.listen()
        self.assertFalse(self.window.on_word('commands'))   # no Web browser: nothing
        self.kiosk('show')
        self.assertEqual(self.window.front, 'web')
        self.assertTrue(self.window.on_word('commands'))   # a Desk without "over-1228": the command box shows
        self.assertEqual((self.window.front, self.ctl.status()['switched']), ('desk', 0))   # hidden, switched stays
        self.kiosk('show')
        self.desk_over(True, True)
        self.assertTrue(self.window.on_word('commands'))   # the Desk asks for its popup over the Web window
        self.assertEqual((self.window.front, self.ctl.status()['switched']), ('web', 0))    # not hidden, not raised
        self.assertTrue(self.window.on_word('home'))       # the Desk hides the Web window itself (/web/hide)
        self.assertEqual((self.window.front, self.ctl.status()['switched']), ('web', 0))    # not hidden, not raised
        self.desk_over(False, True)
        self.assertTrue(self.window.on_word('home'))       # also without "over-1228": never hidden here
        self.assertEqual((self.window.front, self.ctl.status()['switched']), ('web', 0))
        self.assertFalse(self.window.on_word('paste'))
        for _ in range(200):
            if len(sock.lines) >= 4:
                break
            threading.Event().wait(0.01)
        stop.set()
        listener.join(5)
        self.assertEqual(sock.lines, [{'type': 'key', 'key': 'commands'}, {'type': 'key', 'key': 'commands'},
                                      {'type': 'key', 'key': 'home'}, {'type': 'key', 'key': 'home'}])
        self.assertEqual(self.ctl.status()['switched'], 0)

    def test_the_letters_after_alt_space_go_to_the_listener_and_are_never_logged(self):
        sock, stop, listener = self.listen()
        logged = []
        try:
            with mock.patch.object(web.ctl_mod, 'log', logged.append):
                self.assertFalse(self.window.on_typed('drive'))     # no Web browser: nothing
                self.kiosk('show')
                self.assertEqual(self.window.front, 'web')
                self.desk_over(True, True)                          # the Desk shows its box over the Web window
                self.assertTrue(self.window.on_word('commands'))
                self.assertTrue(self.window.on_typed('drive'))
                self.assertEqual(self.window.front, 'web')          # nothing hidden or shown for the letters
                self.assertFalse(self.window.on_typed('a' * 101))
                self.assertFalse(self.window.on_typed('a\nb'))
                self.assertFalse(self.window.on_typed(7))
                self.ctl.keys.tell_typed('x' * 101)                 # the stream checks again
                self.assertTrue(self.window.on_typed(''))           # Alt+Space and nothing typed: told as well
                self.ctl.wipe(show_desk=False)                      # a sign-out: nothing of the session after it
                self.assertFalse(self.window.on_typed('late'))
            for _ in range(200):
                if len(sock.lines) >= 3:
                    break
                threading.Event().wait(0.01)
        finally:
            stop.set()
            listener.join(5)
        self.assertEqual(sock.lines, [{'type': 'key', 'key': 'commands'}, {'type': 'typed', 'text': 'drive'},
                                      {'type': 'typed', 'text': ''}])
        self.assertFalse([x for x in logged if 'drive' in str(x) or 'late' in str(x)])
        self.assertIn('keys: typed: 5 characters in the Web window: told to the Desk', logged)

    def test_the_letters_are_never_put_in_a_log_line_or_an_error(self):
        source = (RFS / 'usr/local/sbin/thinclient-web-ctl').read_text(encoding='utf-8')
        parts = [source[source.index(f'    def {name}('):] for name in ('tell_typed', 'listen', 'desk_typed')]
        parts = [p[:p.index('\n    def ', 10)] if '\n    def ' in p[10:] else p for p in parts]
        for part in parts:
            for line in part.splitlines():
                if 'log(' in line or 'raise' in line or 'Error' in line:
                    self.assertNotRegex(line.replace('len(text)', ''), r'\btext\b|key\[1\]', line)
        self.assertIn("log(f'keys: typed: {len(text)} characters in the Web window: told to the Desk')", source)

    def test_the_desk_taking_alt_keys_is_written_for_the_web_window(self):
        run = Path(self.tmp.name) / 'session' / 'run'
        self.desk_over(False, True)                         # before any Web session: kept for the next one
        self.assertTrue(self.ctl.desk_words)
        self.kiosk('show')
        self.assertTrue(tclook.read_desk(str(run)))
        self.desk_over(True, False)
        self.assertFalse(tclook.read_desk(str(run)))
        self.desk_over(True, 'yes')
        self.assertFalse(self.ctl.desk_words)
        self.desk_over(True, True)
        self.ctl.dispatch(0, {'verb': 'kiosk-start', 'args': {}}, None)
        self.assertFalse(self.ctl.desk_words, 'a new Desk page says it again')

    def test_the_socket_holds_a_keys_listener_open(self):
        source = (RFS / 'usr/local/sbin/thinclient-web-ctl').read_text(encoding='utf-8')
        self.assertIn("if header.get('verb') == 'keys':", source)
        self.assertIn('ctl.keys.listen(self.request)', source)


class DeskFile(unittest.TestCase):
    """tclook: desk.json, and the Web window's helper giving it with the look."""

    def test_written_read_and_given_with_the_look(self):
        host = web.load('tc_webbt_keys_1228', RFS / 'usr/local/sbin/thinclient-web-bt-host')
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(tclook.read_desk(folder))
            tclook.write_desk(folder, True)
            self.assertTrue(tclook.read_desk(folder))
            self.assertEqual(host.look(folder), {'type': 'look', 'colour': '', 'dark': False, 'keys': True})
            tclook.write_desk(folder, 'yes')
            self.assertFalse(tclook.read_desk(folder))
            Path(folder, tclook.DESK_FILE).write_text('{"keys": 1}', encoding='utf-8')
            self.assertFalse(tclook.read_desk(folder))
            Path(folder, tclook.DESK_FILE).write_text('x' * 300, encoding='utf-8')
            self.assertFalse(tclook.read_desk(folder))
            self.assertEqual(sorted(os.listdir(folder)), [tclook.DESK_FILE])


class ConsentHostKeys(unittest.TestCase):
    """thinclient-consent-host: the image says "keys-1228" and hands the Web window's keys to the extension."""

    def test_the_image_announces_keys_1228(self):
        self.assertIn('keys-1228', consent_host.tc_info('')['can'])

    def test_only_the_agreed_keys_pass(self):
        lines = [b'{"type": "key", "key": "app-next"}\n', b'{"type": "ping"}\n', b'{"type": "key", "key": "enter"}\n',
                 b'not json\n', b'{"type": "key", "key": "ctrl-up"}\n', b'{"type": "key", "key": "commands"}\n',
                 b'{"type": "key", "key": "home"}\n']
        self.assertEqual([consent_host.desk_key(x) for x in lines],
                         [{'type': 'desk-key', 'key': 'app-next'}, None, None, None,
                          {'type': 'desk-key', 'key': 'ctrl-up'}, {'type': 'desk-key', 'key': 'commands'},
                          {'type': 'desk-key', 'key': 'home'}])

    def test_the_letters_after_alt_space_pass_checked_again(self):
        lines = [b'{"type": "typed", "text": "drive"}\n', b'{"type": "typed", "text": ""}\n',
                 b'{"type": "typed", "text": "a\\u0007b"}\n', b'{"type": "typed", "text": 5}\n',
                 ('{"type": "typed", "text": "%s"}\n' % ('x' * 101)).encode(), b'{"type": "typed"}\n',
                 '{"type": "typed", "text": "M\u00e4hler 2"}\n'.encode('utf-8')]
        self.assertEqual([consent_host.desk_key(x) for x in lines],
                         [{'type': 'desk-typed', 'text': 'drive'}, {'type': 'desk-typed', 'text': ''}, None, None,
                          None, None,
                          {'type': 'desk-typed', 'text': 'Mähler 2'}])

    def test_the_letters_are_never_logged(self):
        source = (RFS / 'usr/local/sbin/thinclient-consent-host').read_text(encoding='utf-8')
        start = source.index('def desk_key(line):')
        end = source.index('\ndef connect():')
        part = source[start:end]
        self.assertNotIn('log', part.replace('logged', ''))
        self.assertNotIn('print(', part)

    def test_the_desk_taking_alt_keys_goes_to_thinclient_web_ctl(self):
        calls = []
        self.assertTrue(consent_host.desk_over({'type': 'desk-over', 'on': False, 'keys': True},
                                               lambda v, a: calls.append((v, a))))
        self.assertTrue(consent_host.desk_over({'type': 'desk-over', 'on': True, 'keys': 'yes'},
                                               lambda v, a: calls.append((v, a))))
        self.assertEqual(calls, [('desk-over', {'on': False, 'keys': True}), ('desk-over', {'on': True, 'keys': False})])

    def test_it_listens_to_thinclient_web_ctl(self):
        sent, got = [], []

        class Conn:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def connect(self, path):
                got.append(path)

            def sendall(self, data):
                sent.append(json.loads(data.decode('utf-8')))

            def makefile(self, mode):
                return io.BytesIO(b'{"ok": true}\n{"type": "key", "key": "app-next"}\n{"type": "ping"}\n'
                                  b'{"type": "key", "key": "ctrl-up"}\n')

        out = []
        with mock.patch.object(consent_host.socket, 'socket', lambda *a: Conn()), \
                mock.patch.object(consent_host.socket, 'AF_UNIX', 1, create=True):
            consent_host.keys_from_web(out.append, path='/x/web-ctl.sock', retry=0, rounds=1)
        self.assertEqual(got, ['/x/web-ctl.sock'])
        self.assertEqual(sent, [{'verb': 'keys', 'args': {}, 'size': 0}])
        self.assertEqual(out, [{'type': 'desk-key', 'key': 'app-next'}, {'type': 'desk-key', 'key': 'ctrl-up'}])


FRAME_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson, helloJson] = process.argv.slice(2);
const sent = [], on = {keydown: [], keyup: []}, heard = [];
const window = {addEventListener: (t, f) => { if (on[t]) on[t].push(f); }};
const hello = helloJson ? JSON.parse(helloJson) : {on: false, words: false};
const chrome = {runtime: {id: 'x', lastError: undefined, onMessage: {addListener: (f) => heard.push(f)},
  sendMessage: (m, cb) => { sent.push(m); if (m.what === 'hello' && cb) cb(hello); else if (cb) cb(); }}};
vm.runInNewContext(fs.readFileSync(script, 'utf8'), {window, chrome, Object});
const key = (type, o) => { const e = Object.assign({isTrusted: true, ctrlKey: false, altKey: false, shiftKey: false,
  metaKey: false, repeat: false, stopped: 0, preventDefault() { this.stopped++; }, stopImmediatePropagation() { this.stopped++; }}, o);
  on[type].forEach((f) => f(e)); return e.stopped; };
const tell = (m) => heard.forEach((f) => f(m, {id: 'x'}));
const out = [];
for (const s of JSON.parse(stepsJson)) { const r = vm.runInNewContext(s, {key, tell}); out.push(r === undefined ? null : r); }
console.log(JSON.stringify({out, sent}));
"""

CONSENT_BG_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson] = process.argv.slice(2);
const toTabs = [];
let fromNative = null, onMsg = null;
const ev = () => ({addListener: () => {}});
const commits = [], closes = [];
const tabs = [{id: 1, url: 'https://desk.example.com/app/home'}, {id: 2, url: 'https://files.example.com/x'}];
const chrome = {
  runtime: {onConnect: {addListener: () => {}},
            connectNative: () => ({onMessage: {addListener: (f) => { fromNative = f; }}, onDisconnect: ev(), postMessage: () => {}}),
            onMessage: {addListener: (f) => { onMsg = f; }}, getURL: (x) => x, id: 'x', lastError: undefined},
  tabs: {query: (q, cb) => cb(tabs), sendMessage: (id, msg, opts, cb) => toTabs.push([id, msg, typeof opts === 'function' ? null : opts]),
         update: () => {}, onCreated: ev(), onUpdated: ev(), onRemoved: {addListener: (f) => closes.push(f)}},
  webNavigation: {onErrorOccurred: ev(), onCommitted: {addListener: (f) => commits.push(f)}}, webRequest: {onCompleted: ev()},
  windows: {onCreated: ev(), getAll: () => {}}};
const fetch = () => Promise.resolve({json: () => ({desk: 'https://desk.example.com/app/home'})});
vm.runInNewContext(fs.readFileSync(script, 'utf-8'), {chrome, fetch, URL, setTimeout: () => 0, clearTimeout: () => {},
  setInterval: () => 0, Map, Set, Date, console, Number, Array, JSON, Object, Math});
const DESK_TOP = {tab: {id: 1}, id: 'x', origin: 'https://desk.example.com', url: 'https://desk.example.com/app/home', frameId: 0};
const OTHER = {tab: {id: 2}, id: 'x', origin: 'https://files.example.com', url: 'https://files.example.com/x', frameId: 3};
const IN_DESK = {tab: {id: 1}, id: 'x', origin: 'https://mail.example.com', url: 'https://mail.example.com/', frameId: 7};
const commit = (tabId, frameId) => commits.forEach((f) => f({tabId, frameId, url: 'https://desk.example.com/x'}));
const close = (tabId) => closes.forEach((f) => f(tabId));
const replies = [];
const page = (m, s) => onMsg(m, s || OTHER, (r) => replies.push(r));
const web = (key) => fromNative({type: 'desk-key', key});
const typed = (text) => fromNative({type: 'desk-typed', text});
(async () => {
  for (const s of JSON.parse(stepsJson)) {
    vm.runInNewContext(s, {page, web, typed, DESK_TOP, OTHER, IN_DESK, commit, close});
    for (let i = 0; i < 5; i++) await new Promise((r) => setImmediate(r));
  }
  const desk = toTabs.filter(([, m]) => m.type === 'desk-key').map(([id, m, o]) => [id, m.key, m.origin, o]);
  const armed = toTabs.filter(([, m]) => m.type === 'ctrl-words-armed').map(([id, m]) => [id, m.on, m.words]);
  const letters = toTabs.filter(([, m]) => m.type === 'desk-typed').map(([id, m, o]) => [id, m.text, m.origin, o]);
  const tabsFlag = toTabs.filter(([, m]) => m.type === 'ctrl-words-armed').map(([id, m]) => [id, m.tabs]);
  const again = toTabs.filter(([, m]) => m.type === 'desk-hello-again').map(([id, m, o]) => [id, m.origin, o]);
  console.log(JSON.stringify({desk, armed, replies, letters, tabsFlag, again}));
})();
"""

LINK_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson] = process.argv.slice(2);
const posted = [], toBg = [], fromBg = [], fromPage = [];
const window = {postMessage: (m) => posted.push(m), addEventListener: (t, f) => { if (t === 'message') fromPage.push(f); }};
const chrome = {runtime: {id: 'x', lastError: undefined, onMessage: {addListener: (f) => fromBg.push(f)},
  sendMessage: (m, cb) => { toBg.push(m); if (cb) cb(m.type === 'is-desk' ? {desk: true, origin: 'https://desk.example.com'} : undefined); }}};
vm.runInNewContext(fs.readFileSync(script, 'utf8'), {window, chrome, location: {origin: 'https://desk.example.com'},
  Object, setTimeout, clearTimeout});
const desk = (d) => fromPage.forEach((f) => f({source: window, origin: 'https://desk.example.com', data: Object.assign({source: 'desk'}, d)}));
const bg = (m) => fromBg.forEach((f) => f(Object.assign({origin: 'https://desk.example.com'}, m), {id: 'x'}, () => {}));
for (const s of JSON.parse(stepsJson)) vm.runInNewContext(s, {desk, bg});
console.log(JSON.stringify({posted: posted.filter((m) => m.type === 'key' || m.type === 'typed'), toBg: toBg.filter((m) => m.type === 'desk-can'),
  over: toBg.filter((m) => m.type === 'desk-over'), hellos: posted.filter((m) => m.type === 'hello').length}));
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class KioskKeys(unittest.TestCase):
    """The consent extension: ctrl-words.js in every frame, its background, and desk-link.js in the Desk's page."""

    def frame(self, *steps, hello=None):
        return node(FRAME_HARNESS, str(CONSENT / 'ctrl-words.js'), json.dumps(list(steps)),
                    *([json.dumps(hello)] if hello is not None else []))

    def bg(self, *steps):
        return node(CONSENT_BG_HARNESS, str(CONSENT / 'background.js'), json.dumps(list(steps)))

    def link(self, *steps):
        return node(LINK_HARNESS, str(CONSENT / 'desk-link.js'), json.dumps(list(steps)))

    def test_a_frame_tells_the_press_and_the_release_and_leaves_the_keys_to_the_page(self):
        out = self.frame("key('keydown', {ctrlKey: true, key: '`', code: 'Backquote'})",
                         "key('keydown', {ctrlKey: true, key: 'ArrowLeft'})",       # the Desk takes no words yet
                         "key('keyup', {key: 'Control'})",
                         "key('keyup', {key: 'Control'})",
                         "key('keydown', {isTrusted: false, ctrlKey: true, key: 'Tab', code: 'Tab'})",
                         "key('keyup', {key: 'Control'})")
        self.assertEqual(out['out'], [0, 0, 0, 0, 0, 0])
        self.assertEqual([m['what'] for m in out['sent']], ['hello', 'press', 'up'])

    def test_with_the_desk_taking_words_the_keys_become_words_until_ctrl_is_up(self):
        out = self.frame("tell({type: 'ctrl-words-armed', on: true, words: true})",   # Ctrl+` in the Web window
                         "key('keydown', {ctrlKey: true, key: 'ArrowRight'})",
                         "key('keydown', {ctrlKey: true, key: 'Enter'})",
                         "key('keydown', {ctrlKey: true, key: 'Escape'})",
                         "key('keydown', {ctrlKey: true, key: 'a'})",
                         "key('keydown', {key: 'ArrowDown'})",                     # without Ctrl: the page's
                         "key('keyup', {key: 'Control'})",
                         "key('keydown', {ctrlKey: true, key: 'ArrowUp'})")         # after the release: the page's
        self.assertEqual(out['out'], [None, 2, 2, 2, 0, 0, 0, 0])
        self.assertEqual([m.get('word') or m['what'] for m in out['sent']], ['hello', 'right', 'enter', 'cancel', 'up'])

    def test_the_background_tells_the_desk_once_and_the_words_only_when_it_takes_them(self):
        out = self.bg("page({type: 'ctrl-words', what: 'press'})",
                      "page({type: 'ctrl-words', what: 'word', word: 'left'})",     # the Desk said nothing yet
                      "page({type: 'ctrl-words', what: 'up'})", "page({type: 'ctrl-words', what: 'up'})",
                      "page({type: 'desk-can', words: true}, OTHER)",              # not the Desk: nothing
                      "page({type: 'desk-can', words: true}, DESK_TOP)",
                      "web('app-next')", "page({type: 'ctrl-words', what: 'word', word: 'down'})",
                      "page({type: 'ctrl-words', what: 'word', word: 'paste'})",
                      "web('ctrl-up')", "page({type: 'ctrl-words', what: 'up'})",
                      "page({type: 'ctrl-words', what: 'word', word: 'left'})",      # not armed: nothing
                      "page({type: 'ctrl-words', what: 'hello'})")
        origin, top = 'https://desk.example.com', {'frameId': 0}
        self.assertEqual(out['desk'], [[1, 'ctrl-up', origin, top], [1, 'app-next', origin, top],
                                       [1, 'down', origin, top], [1, 'ctrl-up', origin, top]])
        self.assertIn([1, True, True], out['armed'])
        self.assertEqual(out['armed'][-1][1:], [False, True])
        self.assertEqual(out['replies'][-1], {'on': False, 'words': True, 'tabs': False})

    def test_desk_link_posts_the_keys_only_to_a_desk_that_takes_them(self):
        before = self.link("bg({type: 'desk-key', key: 'ctrl-up'})", "desk({type: 'hello', can: ['open-link']})",
                           "bg({type: 'desk-key', key: 'ctrl-up'})")
        self.assertEqual(before['posted'], [])
        self.assertEqual(before['toBg'], [{'type': 'desk-can', 'words': False, 'tabs': False}])
        after = self.link("desk({type: 'hello', can: ['keys-1228']})", "bg({type: 'desk-key', key: 'ctrl-up'})",
                          "bg({type: 'desk-key', key: 'left'})", "bg({type: 'desk-key', key: 'paste'})",
                          "bg({type: 'desk-key', key: 'ctrl-up', origin: 'https://evil.example'})")
        self.assertEqual(after['posted'], [{'source': 'thinclient', 'type': 'key', 'key': 'ctrl-up'},
                                           {'source': 'thinclient', 'type': 'key', 'key': 'left'}])
        self.assertEqual(after['toBg'], [{'type': 'desk-can', 'words': True, 'tabs': False}])

    def test_alt_keys_of_the_web_window_reach_a_desk_that_takes_them(self):
        out = self.bg("web('commands')", "web('home')", "page({type: 'ctrl-words', what: 'word', word: 'left'})")
        origin, top = 'https://desk.example.com', {'frameId': 0}
        self.assertEqual(out['desk'], [[1, 'commands', origin, top], [1, 'home', origin, top]])
        self.assertEqual([a for a in out['armed'] if a[1]], [])   # nothing is taken from the pages for them
        before = self.link("desk({type: 'hello', can: ['over-1228']})", "bg({type: 'desk-key', key: 'commands'})")
        self.assertEqual(before['posted'], [])
        self.assertEqual(before['over'], [{'type': 'desk-over', 'on': True, 'keys': False}])
        after = self.link("desk({type: 'hello', can: ['keys-1228']})", "bg({type: 'desk-key', key: 'commands'})",
                          "bg({type: 'desk-key', key: 'home'})")
        self.assertEqual(after['posted'], [{'source': 'thinclient', 'type': 'key', 'key': 'commands'},
                                           {'source': 'thinclient', 'type': 'key', 'key': 'home'}])
        self.assertEqual(after['over'], [{'type': 'desk-over', 'on': False, 'keys': True}])

    def test_the_letters_after_alt_space_reach_a_desk_that_takes_the_keys(self):
        out = self.bg("web('commands')", "typed('drive')", "typed('')", "typed('a\\nb')", "typed(5)",
                      "typed('x'.repeat(101))", "typed('Mähler 2')")
        origin, top = 'https://desk.example.com', {'frameId': 0}
        self.assertEqual(out['letters'], [[1, 'drive', origin, top], [1, '', origin, top], [1, 'Mähler 2', origin, top]])
        self.assertEqual(out['desk'], [[1, 'commands', origin, top]])
        self.assertEqual([a for a in out['armed'] if a[1]], [])
        before = self.link("bg({type: 'desk-typed', text: 'drive'})",
                           "desk({type: 'hello', can: ['over-1228']})", "bg({type: 'desk-typed', text: 'drive'})")
        self.assertEqual(before['posted'], [])
        after = self.link("desk({type: 'hello', can: ['keys-1228']})", "bg({type: 'desk-key', key: 'commands'})",
                          "bg({type: 'desk-typed', text: 'drive'})", "bg({type: 'desk-typed', text: ''})",
                          "bg({type: 'desk-typed', text: 'a\\u0000b'})", "bg({type: 'desk-typed', text: ['x']})",
                          "bg({type: 'desk-typed', text: 'x'.repeat(101)})",
                          "bg({type: 'desk-typed', text: 'drive', origin: 'https://evil.example'})")
        self.assertEqual(after['posted'], [{'source': 'thinclient', 'type': 'key', 'key': 'commands'},
                                           {'source': 'thinclient', 'type': 'typed', 'text': 'drive'},
                                           {'source': 'thinclient', 'type': 'typed', 'text': ''}])

    def test_the_kiosk_extension_never_logs_the_letters(self):
        for name in ('background.js', 'desk-link.js'):
            source = (CONSENT / name).read_text(encoding='utf-8')
            self.assertNotRegex(source, r'console\.[a-z]+\([^)]*text', name)
        source = (WEBEXT / 'keys.js').read_text(encoding='utf-8')
        self.assertNotIn('console.', source)

    def test_the_tab_keys_stay_the_pages_in_every_frame(self):
        # P369 steps 3-5 (the Desk's tabs in Chat, Mail and the ERP, "build the tabs", 28 December 2026): with a Desk
        # whose hello does not name "tab-keys-1228" (or a tab that is not the Desk's), Ctrl+Tab and Ctrl+Shift+Tab stay
        # the page's, which passes them on to the Desk itself (the shared session script, the chat's module, the
        # webmail's guard). The kiosk's script only arms the release, also while the Desk takes the words, and
        # Ctrl+PageUp / Ctrl+PageDown (the editor's own again since 25 December 2026) are never touched.
        out = self.frame("key('keydown', {ctrlKey: true, shiftKey: true, key: 'Tab', code: 'Tab'})",
                         "key('keyup', {key: 'Control', shiftKey: true})",
                         "tell({type: 'ctrl-words-armed', on: true, words: true})",
                         "key('keydown', {ctrlKey: true, key: 'Tab', code: 'Tab'})",
                         "key('keydown', {ctrlKey: true, key: 'Tab', code: 'Tab', repeat: true})",
                         "key('keydown', {ctrlKey: true, shiftKey: true, key: 'Tab', code: 'Tab'})",
                         "key('keydown', {ctrlKey: true, key: 'PageDown', code: 'PageDown'})",
                         "key('keydown', {ctrlKey: true, key: 'PageUp', code: 'PageUp'})",
                         "key('keydown', {ctrlKey: true, key: 'ArrowDown'})",          # the Desk's popup: a word
                         "key('keyup', {key: 'Control'})")
        self.assertEqual(out['out'], [0, 0, None, 0, 0, 0, 0, 0, 2, 0])
        self.assertEqual([m.get('word') or m['what'] for m in out['sent']],
                         ['hello', 'press', 'up', 'press', 'press', 'down', 'up'])

    def test_with_tab_keys_1228_ctrl_tab_is_taken_before_the_page_and_told_once_per_press(self):
        # The Desk's tab (any frame: a mail's text, the editor, another site's frame), the Desk's hello naming
        # "tab-keys-1228": the page never sees Ctrl+Tab, the background hears one "tab" per press (repeats swallowed),
        # Shift says back; then the release and the words as after any press.
        out = self.frame("key('keydown', {ctrlKey: true, key: 'Tab', code: 'Tab'})",
                         "key('keydown', {ctrlKey: true, key: 'Tab', code: 'Tab', repeat: true})",
                         "key('keydown', {ctrlKey: true, shiftKey: true, key: 'Tab', code: 'Tab'})",
                         "key('keydown', {ctrlKey: true, key: 'ArrowLeft'})",
                         "key('keyup', {key: 'Tab', ctrlKey: true})",
                         "key('keyup', {key: 'Control'})",
                         "key('keydown', {key: 'Tab', code: 'Tab'})",                 # plain Tab: the page's
                         "key('keydown', {ctrlKey: true, altKey: true, key: 'Tab'})",  # with Alt: the page's
                         "key('keydown', {isTrusted: false, ctrlKey: true, key: 'Tab'})",
                         "key('keydown', {ctrlKey: true, key: 'PageDown'})",
                         hello={'on': False, 'words': True, 'tabs': True})
        self.assertEqual(out['out'], [2, 2, 2, 2, 0, 0, 0, 0, 0, 0])
        self.assertEqual([(m['what'], m.get('back'), m.get('word')) for m in out['sent']],
                         [('hello', None, None), ('tab', False, None), ('tab', True, None), ('word', None, 'left'),
                          ('up', None, None)])

    def test_the_tab_keys_follow_what_the_background_says_for_this_tab(self):
        out = self.frame("tell({type: 'ctrl-words-armed', on: false, words: true, tabs: true})",
                         "key('keydown', {ctrlKey: true, key: 'Tab', code: 'Tab'})",
                         "key('keyup', {key: 'Control'})",
                         "tell({type: 'ctrl-words-armed', on: false, words: true, tabs: false})",   # the Desk left
                         "key('keydown', {ctrlKey: true, key: 'Tab', code: 'Tab'})")
        self.assertEqual(out['out'], [None, 2, 0, None, 0])
        self.assertEqual([m['what'] for m in out['sent']], ['hello', 'tab', 'up', 'press'])

    def test_the_background_tells_the_desk_tab_next_only_for_its_own_tab_that_takes_them(self):
        origin, top = 'https://desk.example.com', {'frameId': 0}
        out = self.bg("page({type: 'ctrl-words', what: 'tab'}, IN_DESK)",             # nothing said yet: nothing
                      "page({type: 'desk-can', words: true, tabs: true}, OTHER)",     # not the Desk: nothing
                      "page({type: 'ctrl-words', what: 'tab'}, OTHER)",
                      "page({type: 'desk-can', words: true, tabs: true}, DESK_TOP)",
                      "page({type: 'ctrl-words', what: 'hello'}, IN_DESK)",
                      "page({type: 'ctrl-words', what: 'hello'}, OTHER)",
                      "page({type: 'ctrl-words', what: 'tab'}, IN_DESK)",
                      "page({type: 'ctrl-words', what: 'word', word: 'right'}, IN_DESK)",
                      "page({type: 'ctrl-words', what: 'up'}, IN_DESK)",
                      "page({type: 'ctrl-words', what: 'tab', back: true}, DESK_TOP)",
                      "page({type: 'ctrl-words', what: 'tab'}, OTHER)",               # a window the Desk opened
                      "commit(1, 4)",                                                 # a frame loads: still
                      "page({type: 'ctrl-words', what: 'tab', back: 'yes'}, IN_DESK)",
                      "commit(1, 0)",                                                 # the Desk's tab loads a page
                      "page({type: 'ctrl-words', what: 'tab'}, IN_DESK)",
                      "page({type: 'desk-can', words: true, tabs: true}, DESK_TOP)",
                      "page({type: 'desk-can', words: true, tabs: false}, DESK_TOP)", # a Desk page from before
                      "page({type: 'ctrl-words', what: 'tab'}, IN_DESK)",
                      "page({type: 'desk-can', words: true, tabs: true}, DESK_TOP)", "close(1)",
                      "page({type: 'ctrl-words', what: 'tab'}, IN_DESK)")
        self.assertEqual(out['desk'], [[1, 'tab-next', origin, top], [1, 'right', origin, top],
                                       [1, 'ctrl-up', origin, top], [1, 'tab-previous', origin, top],
                                       [1, 'tab-next', origin, top]])
        self.assertEqual(out['replies'][:2], [{'on': False, 'words': True, 'tabs': True},
                                              {'on': False, 'words': True, 'tabs': False}])
        self.assertIn([1, True], out['tabsFlag'])
        self.assertNotIn([2, True], out['tabsFlag'])
        self.assertEqual(out['tabsFlag'][-2:], [[1, False], [2, False]])   # after the close: no tab takes them

    def test_a_background_that_starts_again_frees_the_key_and_asks_the_desk_again(self):
        # Review of 28 December 2026: a worker that starts again knows no Desk tab; the pages must not go on taking
        # Ctrl+Tab. At its start every page hears tabs false, and only the Desk's own top frame is asked for its hello.
        out = self.bg('0')                                      # one step: the desk.json reading settles
        self.assertEqual(out['tabsFlag'], [[1, False], [2, False]])
        self.assertEqual(out['again'], [[1, 'https://desk.example.com', {'frameId': 0}]])
        link = self.link("desk({type: 'hello', can: ['keys-1228', 'tab-keys-1228']})",
                         "bg({type: 'desk-hello-again'})",
                         "bg({type: 'desk-hello-again', origin: 'https://evil.example'})")
        self.assertEqual(link['hellos'], 2)                    # once at the load, once when asked again
        self.assertEqual(link['toBg'], [{'type': 'desk-can', 'words': True, 'tabs': True}])

    def test_desk_link_posts_the_tab_words_only_to_a_desk_that_names_tab_keys_1228(self):
        old = self.link("desk({type: 'hello', can: ['keys-1228']})", "bg({type: 'desk-key', key: 'tab-next'})",
                        "bg({type: 'desk-key', key: 'ctrl-up'})")
        self.assertEqual(old['posted'], [{'source': 'thinclient', 'type': 'key', 'key': 'ctrl-up'}])
        self.assertEqual(old['toBg'], [{'type': 'desk-can', 'words': True, 'tabs': False}])
        new = self.link("desk({type: 'hello', can: ['keys-1228', 'tab-keys-1228']})",
                        "bg({type: 'desk-key', key: 'tab-next'})", "bg({type: 'desk-key', key: 'tab-previous'})",
                        "bg({type: 'desk-key', key: 'tab-next', origin: 'https://evil.example'})",
                        "bg({type: 'desk-key', key: 'ctrl-up'})")
        self.assertEqual(new['posted'], [{'source': 'thinclient', 'type': 'key', 'key': 'tab-next'},
                                         {'source': 'thinclient', 'type': 'key', 'key': 'tab-previous'},
                                         {'source': 'thinclient', 'type': 'key', 'key': 'ctrl-up'}])
        self.assertEqual(new['toBg'], [{'type': 'desk-can', 'words': True, 'tabs': True}])

    def test_the_browser_window_and_the_personal_profile_never_load_the_kiosk_extension(self):
        # Ctrl+Tab there belongs to their own tabs (the Web window's popup, the Personal profile's Chromium tabs).
        s = web.settings()
        self.assertNotIn(web.tcsettings.CONSENT_EXTENSION_DIR, ' '.join(web.tcsettings.web_flags(s)))
        personal = web.load('tcpersonal_1228', RFS / 'usr/local/lib/thinclient/tcpersonal.py')
        flags = personal.flags({'language': 'en-IN', 'display_scale': 1})
        self.assertNotIn(web.tcsettings.CONSENT_EXTENSION_DIR, ' '.join(flags))
        # items 177-177c (end, 29 December 2026): Guest loads its own one-window extension, and only that one
        self.assertEqual([f for f in flags if f.startswith('--load-extension')],
                         ['--load-extension=' + personal.ONE_WINDOW_DIR])
        self.assertIn(web.tcsettings.CONSENT_EXTENSION_DIR, ' '.join(web.tcsettings.chromium_flags(s)))

    def test_no_kiosk_script_takes_a_right_click(self):
        # P369 step 3: a right-click on a link in an ERP page opens the Desk's own menu ("Open in a new tab"); the page
        # must get the event. Nothing of ours in the kiosk listens to it or to the mouse's buttons, and neither the
        # policy nor the flags turn Chromium's context menu off (the page's handler runs first either way).
        for path in sorted(CONSENT.glob('*.js')):
            source = path.read_text(encoding='utf-8')
            for word in ('contextmenu', 'auxclick'):
                self.assertNotIn(word, source, f'{path.name} listens to {word}')
            # the update notice's own buttons keep the focus on a press; nothing listens on the page itself
            self.assertNotRegex(source, r"(window|document|documentElement|body)\s*\.\s*addEventListener\(\s*"
                                        r"['\"](mouse|pointer)(down|up)", path.name)
        for s in (web.tcsettings.check({'desk_url': web.DESK}), web.settings()):   # without and with the Web app
            self.assertNotIn('context', ' '.join(web.tcsettings.chromium_flags(s)).lower())
            self.assertFalse([k for k in web.tcsettings.chromium_policy(s) if 'context' in k.lower()])

    def test_desk_keys_runs_in_every_frame_at_document_start(self):
        manifest = json.loads((CONSENT / 'manifest.json').read_text(encoding='utf-8'))
        entry = [cs for cs in manifest['content_scripts'] if cs['js'] == ['ctrl-words.js']]
        self.assertEqual(len(entry), 1)
        self.assertEqual((entry[0]['run_at'], entry[0]['all_frames'], entry[0]['match_origin_as_fallback']),
                         ('document_start', True, True))


if __name__ == '__main__':
    unittest.main()
