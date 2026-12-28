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
Chromium is not run: the image's own files are run in Node against small fakes. Written with AI assistance (Claude).
"""
import io
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_thinclient_sway as sw  # noqa: E402  (its fake sway)
import test_thinclient_web as web  # noqa: E402  (its fakes and the image's modules)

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
const [script, top, own, height, stepsJson] = process.argv.slice(2);
const sent = [], on = {keydown: [], keyup: [], blur: []}, heard = [];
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
doc = {body: new El('body'), activeElement: null, createElement: (t) => new El(t), createElementNS: (ns, t) => new El(t)};
doc.documentElement = doc.body;
const before = new El('input'); doc.body.append(before); doc.activeElement = before;
const window = {addEventListener: (t, f) => { if (on[t]) on[t].push(f); }, innerHeight: Number(height || 800)};
if (top === '1') window.top = window;
const chrome = {runtime: {id: 'x', lastError: undefined, sendMessage: (m, cb) => { sent.push(m); cb && cb(); },
  onMessage: {addListener: (f) => heard.push(f)}},
  tabs: {getCurrent: (cb) => cb({id: 5})}};
vm.runInNewContext(fs.readFileSync(script, 'utf8'), {window, chrome, document: doc,
  location: {protocol: own === '1' ? 'chrome-extension:' : 'https:'}, Object, String, Array, Number});
const key = (type, o) => { const e = Object.assign({isTrusted: true, ctrlKey: false, altKey: false, shiftKey: false,
  metaKey: false, repeat: false, stopped: 0, preventDefault() { this.stopped++; }, stopImmediatePropagation() { this.stopped++; }}, o);
  on[type].forEach((f) => f(e)); return e.stopped; };
const tell = (m, s) => heard.forEach((f) => f(m, Object.assign({id: 'x'}, s || {})));
const host = () => doc.body.kids.find((k) => k.shadow);
const box = () => host() && host().shadow.kids.find((k) => k.attrs.role === 'listbox');
const out = {steps: []};
for (const s of JSON.parse(stepsJson || '[]')) {
  const r = vm.runInNewContext(s, {key, tell, blur: () => on.blur.forEach((f) => f({})), host, box, doc, before});
  out.steps.push(r === undefined ? null : r);
}
out.sent = sent;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class WebKeys(unittest.TestCase):
    """keys.js in a Web window."""

    def page(self, *steps, top=False, own=False, height=800):
        return node(PAGE_HARNESS, str(WEBEXT / 'keys.js'), '1' if top else '0', '1' if own else '0', str(height),
                    json.dumps(list(steps)))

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
        self.assertIn("${both ? '-' : addr} ${up}`", tabs)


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

    def test_the_socket_holds_a_keys_listener_open(self):
        source = (RFS / 'usr/local/sbin/thinclient-web-ctl').read_text(encoding='utf-8')
        self.assertIn("if header.get('verb') == 'keys':", source)
        self.assertIn('ctl.keys.listen(self.request)', source)


class ConsentHostKeys(unittest.TestCase):
    """thinclient-consent-host: the image says "keys-1228" and hands the Web window's keys to the extension."""

    def test_the_image_announces_keys_1228(self):
        self.assertIn('keys-1228', consent_host.tc_info('')['can'])

    def test_only_the_agreed_keys_pass(self):
        lines = [b'{"type": "key", "key": "app-next"}\n', b'{"type": "ping"}\n', b'{"type": "key", "key": "enter"}\n',
                 b'not json\n', b'{"type": "key", "key": "ctrl-up"}\n']
        self.assertEqual([consent_host.desk_key(x) for x in lines],
                         [{'type': 'desk-key', 'key': 'app-next'}, None, None, None,
                          {'type': 'desk-key', 'key': 'ctrl-up'}])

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
const [script, stepsJson] = process.argv.slice(2);
const sent = [], on = {keydown: [], keyup: []}, heard = [];
const window = {addEventListener: (t, f) => { if (on[t]) on[t].push(f); }};
const chrome = {runtime: {id: 'x', lastError: undefined, onMessage: {addListener: (f) => heard.push(f)},
  sendMessage: (m, cb) => { sent.push(m); if (m.what === 'hello' && cb) cb({on: false, words: false}); else if (cb) cb(); }}};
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
const tabs = [{id: 1, url: 'https://desk.example.com/app/home'}, {id: 2, url: 'https://files.example.com/x'}];
const chrome = {
  runtime: {connectNative: () => ({onMessage: {addListener: (f) => { fromNative = f; }}, onDisconnect: ev(), postMessage: () => {}}),
            onMessage: {addListener: (f) => { onMsg = f; }}, getURL: (x) => x, id: 'x', lastError: undefined},
  tabs: {query: (q, cb) => cb(tabs), sendMessage: (id, msg, opts, cb) => toTabs.push([id, msg, typeof opts === 'function' ? null : opts]),
         update: () => {}, onCreated: ev(), onUpdated: ev(), onRemoved: ev()},
  webNavigation: {onErrorOccurred: ev(), onCommitted: ev()}, webRequest: {onCompleted: ev()},
  windows: {onCreated: ev(), getAll: () => {}}};
const fetch = () => Promise.resolve({json: () => ({desk: 'https://desk.example.com/app/home'})});
vm.runInNewContext(fs.readFileSync(script, 'utf-8'), {chrome, fetch, URL, setTimeout: () => 0, clearTimeout: () => {},
  setInterval: () => 0, Map, Set, Date, console, Number, Array, JSON, Object, Math});
const DESK_TOP = {tab: {id: 1}, id: 'x', origin: 'https://desk.example.com', url: 'https://desk.example.com/app/home', frameId: 0};
const OTHER = {tab: {id: 2}, id: 'x', origin: 'https://files.example.com', url: 'https://files.example.com/x', frameId: 3};
const replies = [];
const page = (m, s) => onMsg(m, s || OTHER, (r) => replies.push(r));
const web = (key) => fromNative({type: 'desk-key', key});
(async () => {
  for (const s of JSON.parse(stepsJson)) {
    vm.runInNewContext(s, {page, web, DESK_TOP, OTHER});
    for (let i = 0; i < 5; i++) await new Promise((r) => setImmediate(r));
  }
  const desk = toTabs.filter(([, m]) => m.type === 'desk-key').map(([id, m, o]) => [id, m.key, m.origin, o]);
  const armed = toTabs.filter(([, m]) => m.type === 'ctrl-words-armed').map(([id, m]) => [id, m.on, m.words]);
  console.log(JSON.stringify({desk, armed, replies}));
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
console.log(JSON.stringify({posted: posted.filter((m) => m.type === 'key'), toBg: toBg.filter((m) => m.type === 'desk-can')}));
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class KioskKeys(unittest.TestCase):
    """The consent extension: ctrl-words.js in every frame, its background, and desk-link.js in the Desk's page."""

    def frame(self, *steps):
        return node(FRAME_HARNESS, str(CONSENT / 'ctrl-words.js'), json.dumps(list(steps)))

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
        self.assertEqual(out['replies'][-1], {'on': False, 'words': True})

    def test_desk_link_posts_the_keys_only_to_a_desk_that_takes_them(self):
        before = self.link("bg({type: 'desk-key', key: 'ctrl-up'})", "desk({type: 'hello', can: ['open-link']})",
                           "bg({type: 'desk-key', key: 'ctrl-up'})")
        self.assertEqual(before['posted'], [])
        self.assertEqual(before['toBg'], [{'type': 'desk-can', 'words': False}])
        after = self.link("desk({type: 'hello', can: ['keys-1228']})", "bg({type: 'desk-key', key: 'ctrl-up'})",
                          "bg({type: 'desk-key', key: 'left'})", "bg({type: 'desk-key', key: 'paste'})",
                          "bg({type: 'desk-key', key: 'ctrl-up', origin: 'https://evil.example'})")
        self.assertEqual(after['posted'], [{'source': 'thinclient', 'type': 'key', 'key': 'ctrl-up'},
                                           {'source': 'thinclient', 'type': 'key', 'key': 'left'}])
        self.assertEqual(after['toBg'], [{'type': 'desk-can', 'words': True}])

    def test_desk_keys_runs_in_every_frame_at_document_start(self):
        manifest = json.loads((CONSENT / 'manifest.json').read_text(encoding='utf-8'))
        entry = [cs for cs in manifest['content_scripts'] if cs['js'] == ['ctrl-words.js']]
        self.assertEqual(len(entry), 1)
        self.assertEqual((entry[0]['run_at'], entry[0]['all_frames'], entry[0]['match_origin_as_fallback']),
                         ('document_start', True, True))


if __name__ == '__main__':
    unittest.main()
