"""Get help, the thin client's consent extension (owner, 26 December 2026; CONTRACT section 17 of
integrations/desktop-client/CONTRACT.md): the question and the strip are drawn by our own extension with the ERP's helper
name and the owner's texts, never by the Desk's page; only a real click answers or ends; a page's script cannot hide
them; the Desk's page reaches the gate only from the Desk's own address and top frame, in the agreed shapes, and the
gate's answers reach the Desk's page only. The extension's own files run in Node with a fake browser; the native helper
is imported for real from the image. Written with AI assistance (Claude)."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RFS = ROOT / 'integrations/thinclient/rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ.setdefault('THINCLIENT_LIB', str(LIB))
EXTENSION = RFS / 'usr/share/thinclient/consent-extension'
ORIGIN = 'https://desk.example.com'
HELPER = 'Helper Example'

QUESTION = (f'{HELPER} wants to help you and asks to see this window. Nothing is shown unless you allow it. '
            'You can end it at any time.')
WATCHING = f'{HELPER} is seeing this window.'
COVERED = f"{HELPER} can't see this page."


def load_host():
    path = RFS / 'usr/local/sbin/thinclient-consent-host'
    loader = importlib.machinery.SourceFileLoader('thinclient_consent_host_get_help', str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def node(harness, *args):
    out = subprocess.run(['node', '-e', harness, *args], capture_output=True, text=True, check=True, timeout=30)
    return json.loads(out.stdout.strip().splitlines()[-1])


# content.js in a small fake DOM. "steps" is a list of JavaScript snippets run in order, each with show(msg) (a message
# from the background), click(label, trusted), and page (the page's own script: remove, restyle, add). After each step it
# records what the person sees: the texts and the buttons inside our element, whether it is in the page, and whether it
# is the page's last element; and what the script sent the background.
CONTENT_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson] = process.argv.slice(1);
const steps = JSON.parse(stepsJson);
const observers = []; let pending = false; let rounds = 0;
function notify() {
  if (pending) return; pending = true;
  queueMicrotask(() => { pending = false; if (++rounds > 1000) throw new Error('endless observer'); observers.forEach((f) => f([])); });
}
function styleOf(el) {
  const st = {_t: ''};
  return new Proxy(st, {
    get: (o, k) => (k === 'cssText' ? o._t : o[k]),
    set: (o, k, v) => {
      if (k === 'cssText') o._t = String(v).split(';').filter((x) => x.trim()).map((x) => x.replace(':', ': ').trim()).join('; ') + ';';
      else o._t += ` ${k}: ${v};`;
      if (el.inDoc()) notify();
      return true;
    }});
}
class El {
  constructor(tag) { this.tag = tag; this.children = []; this.parentNode = null; this._text = ''; this._cls = ''; this._hidden = false;
                     this.listeners = {}; this.style = styleOf(this); this.shadow = null; }
  inDoc() { let n = this; while (n.parentNode) n = n.parentNode; return n === document.documentElement; }
  get isConnected() { return this.inDoc(); }
  get className() { return this._cls; } set className(v) { this._cls = v; if (this.inDoc()) notify(); }
  get hidden() { return this._hidden; } set hidden(v) { this._hidden = v; if (this.inDoc()) notify(); }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(''); }
  set textContent(v) { this._text = v; this.children = []; }
  get lastElementChild() { return this.children[this.children.length - 1] || null; }
  append(...kids) { kids.forEach((k) => { if (k.parentNode) k.remove(); k.parentNode = this; this.children.push(k); });
                    if (this.inDoc()) notify(); }
  remove() { const p = this.parentNode; if (!p) return; p.children.splice(p.children.indexOf(this), 1); this.parentNode = null;
             if (p.inDoc()) notify(); }
  attachShadow() { this.shadow = new El('#shadow'); return this.shadow; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
}
const document = {createElement: (t) => new El(t), getElementById: () => null};
document.documentElement = new El('html'); document.body = new El('body'); document.documentElement.children.push(document.body);
document.body.parentNode = document.documentElement;
class MutationObserver { constructor(f) { this.f = f; } observe() { observers.push(this.f); } }
const sent = []; const extListeners = [];
const chrome = {runtime: {id: 'x', lastError: undefined,
  sendMessage: (m, cb) => { sent.push(m); },
  onMessage: {addListener: (f) => extListeners.push(f)}}};
const window = {addEventListener: () => {}, postMessage: () => {}};
// colours.js runs before content.js in the same world (the manifest)
vm.runInNewContext(fs.readFileSync(require('path').join(require('path').dirname(script), 'colours.js'), 'utf8') + '\n' +
  fs.readFileSync(script, 'utf8'),
  {window, document, chrome, location: {origin: 'https://desk.example.com'}, MutationObserver, setTimeout: () => 0,
   clearTimeout: () => {}, console});
const host = () => document.body.children.find((c) => c.shadow) || document.documentElement.children.find((c) => c.shadow) || null;
const ours = host();
function all(n, out) { out.push(n); n.children.forEach((c) => all(c, out)); return out; }
function seen() {
  const nodes = all(ours.shadow, []).filter((n) => n.tag !== 'style');
  const buttons = nodes.filter((n) => n.tag === 'button').map((b) => b.textContent);
  const texts = nodes.filter((n) => (n.tag === 'p' || n.tag === 'span') && n.textContent).map((n) => n.textContent);
  return {texts, buttons, inPage: ours.isConnected, last: ours.parentNode && ours.parentNode.lastElementChild === ours,
          style: ours.style.cssText, hidden: ours.hidden};
}
function show(msg) { extListeners.forEach((f) => f(msg, {id: 'x'})); }
function click(label, trusted) {
  const b = all(ours.shadow, []).find((n) => n.tag === 'button' && n.textContent === label);
  if (!b) throw new Error('no button ' + label);
  (b.listeners.click || []).forEach((f) => f({isTrusted: trusted}));
}
const page = {
  remove: () => ours.remove(),
  restyle: (css) => { ours.style.cssText = css; },
  hide: () => { ours.style.display = 'none'; },
  hideAttr: () => { ours.hidden = true; },
  add: () => document.body.append(new El('div')),
};
(async () => {
  const out = [];
  for (const s of steps) {
    vm.runInNewContext(s, {show, click, page});
    await new Promise((r) => setImmediate(r));
    out.push(Object.assign(seen(), {sent: sent.splice(0)}));
  }
  console.log(JSON.stringify(out));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class QuestionAndStrip(unittest.TestCase):
    """content.js: the owner's three texts of 26 December 2026, the buttons, a real click only, nothing hidden."""

    def run_steps(self, *steps):
        return node(CONTENT_HARNESS, str(EXTENSION / 'content.js'), json.dumps(list(steps)))

    REQUEST = f"show({{type: 'request', id: 'r1', who: {json.dumps(HELPER)}, device: 'thinclient-a1b2c3', timeout: 30}})"
    ACTIVE = f"show({{type: 'active', who: {json.dumps(HELPER)}}})"

    def test_the_question_has_the_owners_text_and_allow_decline(self):
        [out] = self.run_steps(self.REQUEST)
        self.assertEqual(out['texts'], [QUESTION])
        self.assertEqual(out['buttons'], ['Allow', 'Decline'])
        self.assertTrue(out['inPage'])

    def test_only_a_real_click_answers(self):
        steps = self.run_steps(self.REQUEST, "click('Allow', false)", "click('Decline', false)", "click('Allow', true)")
        self.assertEqual([s['sent'] for s in steps[1:3]], [[], []], 'a page script cannot press Allow or Decline')
        self.assertEqual(steps[1]['buttons'], ['Allow', 'Decline'])
        self.assertEqual(steps[3]['sent'], [{'type': 'answer', 'id': 'r1', 'answer': 'accept'}])
        self.assertEqual((steps[3]['texts'], steps[3]['buttons']), ([], []), 'the question goes once answered')
        steps = self.run_steps(self.REQUEST, "click('Decline', true)")
        self.assertEqual(steps[1]['sent'], [{'type': 'answer', 'id': 'r1', 'answer': 'decline'}])

    def test_the_strip_while_watching_and_end_now_by_a_real_click_only(self):
        steps = self.run_steps(self.ACTIVE, "click('End now', false)", "click('End now', true)")
        self.assertEqual((steps[0]['texts'], steps[0]['buttons']), ([WATCHING], ['End now']))
        self.assertEqual(steps[1]['sent'], [], 'a page script cannot press End now')
        self.assertEqual(steps[2]['sent'], [{'type': 'end'}])

    def test_the_strip_switches_when_the_page_is_covered_and_shown(self):
        steps = self.run_steps(self.ACTIVE, "show({type: 'strip', covered: true})", "show({type: 'strip', covered: false})",
                               "show({type: 'strip', covered: 'yes'})")
        self.assertEqual([s['texts'] for s in steps], [[WATCHING], [COVERED], [WATCHING], [WATCHING]])
        self.assertTrue(all(s['buttons'] == ['End now'] for s in steps))
        # a page opened while covered: the background's last "active" carries covered
        [out] = self.run_steps(f"show({{type: 'active', who: {json.dumps(HELPER)}, covered: true}})")
        self.assertEqual(out['texts'], [COVERED])

    def test_a_strip_message_without_a_view_shows_nothing(self):
        [out] = self.run_steps("show({type: 'strip', covered: true})")
        self.assertEqual((out['texts'], out['buttons']), ([], []))
        steps = self.run_steps(self.REQUEST, "show({type: 'strip', covered: true})")
        self.assertEqual(steps[1]['texts'], [QUESTION], 'the question is not turned into a strip')

    def test_ended_and_withdrawn_clear_it(self):
        steps = self.run_steps(self.ACTIVE, "show({type: 'ended'})", self.REQUEST, "show({type: 'withdrawn', id: 'r1'})",
                               self.ACTIVE, "show({type: 'ended'})", "show({type: 'strip', covered: true})")
        self.assertEqual([s['texts'] for s in steps], [[WATCHING], [], [QUESTION], [], [WATCHING], [], []])

    def test_the_helpers_name_is_only_text_and_at_most_140_characters(self):
        long_name = '<b>x</b>' + 'y' * 300
        [out] = self.run_steps(f"show({{type: 'active', who: {json.dumps(long_name)}}})")
        self.assertEqual(out['texts'], [long_name[:140] + ' is seeing this window.'])

    def test_a_page_script_cannot_hide_the_question_or_the_strip(self):
        steps = self.run_steps(self.REQUEST, 'page.remove()', "page.restyle('display:none')", 'page.hide()',
                               'page.hideAttr()', 'page.add()')
        first = steps[0]['style']
        for s in steps[1:]:
            self.assertTrue(s['inPage'])
            self.assertTrue(s['last'], 'kept the last element, so nothing the page adds is drawn over it')
            self.assertEqual(s['style'], first)
            self.assertFalse(s['hidden'])
            self.assertEqual(s['texts'], [QUESTION])
        self.assertIn('z-index: 2147483647', first)

    def test_no_other_text_in_the_script(self):
        content = (EXTENSION / 'content.js').read_text(encoding='utf-8')
        for old in ('Support wants to see your screen', 'is seeing your screen', 'asks to see this screen'):
            self.assertNotIn(old, content)
        self.assertIn('wants to help you and asks to see this window. ', content)
        self.assertIn("can't see this page.", content)
        self.assertIn('is seeing this window.', content)


# desk-support.js in a fake Desk page. "steps": JavaScript snippets with post(data, {origin, other}) (a message posted
# to the page's window, from this window unless other), back(msg, {from, origin}) (a message from the background) and
# hide() (the page goes away: pagehide);
# reports what it sent the background and what it posted to the page.
BRIDGE_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson, notTop] = process.argv.slice(1);
const steps = JSON.parse(stepsJson);
const ORIGIN = 'https://desk.example.com';
const sent = [], posted = [], pageListeners = [], extListeners = [], hideListeners = [];
const window = {addEventListener: (t, f) => { if (t === 'message') pageListeners.push(f); if (t === 'pagehide') hideListeners.push(f); },
                postMessage: (data, target) => posted.push([data, target])};
window.top = notTop === '1' ? {} : window;
const chrome = {runtime: {id: 'x', lastError: undefined, sendMessage: (m) => sent.push(m),
                          onMessage: {addListener: (f) => extListeners.push(f)}}};
vm.runInNewContext(fs.readFileSync(script, 'utf8'), {window, chrome, location: {origin: ORIGIN}});
const post = (data, o = {}) => pageListeners.forEach((f) => f({source: o.other ? {} : window, origin: o.origin || ORIGIN, data}));
const back = (message, o = {}) => extListeners.forEach((f) => f({type: 'support-to-desk', origin: o.origin || ORIGIN, message},
                                                                {id: o.from || 'x'}));
const hide = () => hideListeners.forEach((f) => f({persisted: false}));   // the page goes away
for (const s of steps) vm.runInNewContext(s, {post, back, hide, Number});
console.log(JSON.stringify({sent, posted, listeners: pageListeners.length + extListeners.length}));
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class DeskBridge(unittest.TestCase):
    """desk-support.js: the Desk's three messages to the gate and the gate's three back, in their shapes only."""

    def bridge(self, *steps, not_top=False):
        return node(BRIDGE_HARNESS, str(EXTENSION / 'desk-support.js'), json.dumps(list(steps)), '1' if not_top else '0')

    def sent(self, data_js, **opts):
        return self.bridge(f'post({data_js}, {json.dumps(opts)})')['sent']

    def test_support_open_with_the_requests_id(self):
        self.assertEqual(self.sent("{source: 'desk', type: 'support-open', view: '0123456789abcdef0123456789abcdef', extra: 1}"),
                         [{'type': 'support-open', 'view': '0123456789abcdef0123456789abcdef'}])
        for view in ("''", "'a/b'", "'x'.repeat(141)", '7', "' HR-1'", "'HR-1\\n'", "'HR-0001'",
                     "'0123456789ABCDEF0123456789ABCDEF'", "'0123456789abcdef0123456789abcde'",
                     "'0123456789abcdef0123456789abcdef0'", "'0123456789abcdef0123456789abcdef\\n'"):
            with self.subTest(view=view):
                self.assertEqual(self.sent(f"{{source: 'desk', type: 'support-open', view: {view}}}"), [])

    def test_support_close(self):
        self.assertEqual(self.sent("{source: 'desk', type: 'support-close', view: 'x'}"), [{'type': 'support-close'}])

    def test_the_page_going_away_closes_the_view_it_opened(self):
        # Review finding (27 December 2026): a sign-out, reload or crash said nothing, and the next page could be seen.
        opened = "post({source: 'desk', type: 'support-open', view: '0123456789abcdef0123456789abcdef'})"
        self.assertEqual(self.bridge(opened, 'hide()', 'hide()')['sent'][1:], [{'type': 'support-close'}],
                         'once, when the page that handed a view over goes away')
        self.assertEqual(self.bridge('hide()')['sent'], [], 'a page that opened no view sends nothing')
        closed = self.bridge(opened, "post({source: 'desk', type: 'support-close'})", 'hide()')['sent']
        self.assertEqual([m['type'] for m in closed], ['support-open', 'support-close'], 'already closed by the Desk')

    def test_cover_all_and_boxes_rebuilt(self):
        self.assertEqual(self.sent("{source: 'desk', type: 'cover', seq: 4, all: true, boxes: [[1, 2, 3, 4]], x: 1}"),
                         [{'type': 'cover', 'seq': 4, 'all': True, 'boxes': []}])
        self.assertEqual(self.sent("{source: 'desk', type: 'cover', seq: 5, all: false, boxes: [[0, 0, 1920, 40], [10.5, -3, 0, 7]]}"),
                         [{'type': 'cover', 'seq': 5, 'all': False, 'boxes': [[0, 0, 1920, 40], [10.5, -3, 0, 7]]}])
        self.assertEqual(self.sent("{source: 'desk', type: 'cover', seq: 0, all: false, boxes: []}"),
                         [{'type': 'cover', 'seq': 0, 'all': False, 'boxes': []}], 'an empty list shows everything')
        boxes32 = json.dumps([[i, i, 1, 1] for i in range(32)])
        self.assertEqual(len(self.sent(f"{{source: 'desk', type: 'cover', seq: 1, all: false, boxes: {boxes32}}}")[0]['boxes']), 32)

    def test_cover_in_any_other_shape_is_dropped(self):
        boxes33 = json.dumps([[i, i, 1, 1] for i in range(33)])
        bad = [
            f"{{source: 'desk', type: 'cover', seq: 1, all: false, boxes: {boxes33}}}",   # more than 32
            "{source: 'desk', type: 'cover', seq: 1, all: false, boxes: [['1', 2, 3, 4]]}",  # a string
            "{source: 'desk', type: 'cover', seq: 1, all: false, boxes: [[1, 2, 3]]}",       # three numbers
            "{source: 'desk', type: 'cover', seq: 1, all: false, boxes: [[1, 2, 3, 4, 5]]}",
            "{source: 'desk', type: 'cover', seq: 1, all: false, boxes: [[1, 2, -3, 4]]}",   # negative width
            "{source: 'desk', type: 'cover', seq: 1, all: false, boxes: [[NaN, 2, 3, 4]]}",
            "{source: 'desk', type: 'cover', seq: 1, all: false, boxes: [[Infinity, 2, 3, 4]]}",
            "{source: 'desk', type: 'cover', seq: 1, all: false, boxes: [[1e9, 2, 3, 4]]}",
            "{source: 'desk', type: 'cover', seq: 1, all: false, boxes: [[true, 2, 3, 4]]}",
            "{source: 'desk', type: 'cover', seq: 1, all: false, boxes: [{x: 1}]}",
            "{source: 'desk', type: 'cover', seq: 1, all: false, boxes: 'all'}",
            "{source: 'desk', type: 'cover', seq: 1, all: false}",
            "{source: 'desk', type: 'cover', seq: 1, boxes: []}",                             # no all
            "{source: 'desk', type: 'cover', seq: 1, all: 'true', boxes: []}",
            "{source: 'desk', type: 'cover', seq: -1, all: true}",
            "{source: 'desk', type: 'cover', seq: 1.5, all: true}",
            "{source: 'desk', type: 'cover', seq: '1', all: true}",
            "{source: 'desk', type: 'cover', all: true}",
            "{source: 'desk', type: 'cover', seq: Number.MAX_SAFE_INTEGER + 2, all: true}",
        ]
        for data in bad:
            with self.subTest(data=data):
                self.assertEqual(self.sent(data), [])

    def test_only_the_page_itself_on_its_own_address(self):
        msg = "{source: 'desk', type: 'support-close'}"
        self.assertEqual(self.sent(msg, origin='https://other.example'), [], 'another address')
        self.assertEqual(self.sent(msg, other=True), [], 'another window or frame posting into the page')
        self.assertEqual(self.sent("{source: 'page', type: 'support-close'}"), [])
        self.assertEqual(self.sent("{type: 'support-close'}"), [])
        self.assertEqual(self.sent("'support-close'"), [])
        self.assertEqual(self.sent("{source: 'desk', type: 'answer', id: 'r1', answer: 'accept'}"), [],
                         'the page can never answer the question or end the view')
        self.assertEqual(self.sent("{source: 'desk', type: 'end'}"), [])

    def test_nothing_in_a_frame(self):
        out = self.bridge("post({source: 'desk', type: 'support-close'})", "back({type: 'cover-ok', seq: 1})", not_top=True)
        self.assertEqual(out, {'sent': [], 'posted': [], 'listeners': 0})

    def test_the_gates_answers_reach_the_page(self):
        out = self.bridge("back({type: 'cover-ok', seq: 9, extra: 1})",
                          f"back({{type: 'support-state', state: 'allowed', helper: {json.dumps(HELPER)}}})",
                          "back({type: 'support-ended', reason: 'ended_person'})")
        self.assertEqual(out['posted'], [
            [{'source': 'thinclient', 'type': 'cover-ok', 'seq': 9}, ORIGIN],
            [{'source': 'thinclient', 'type': 'support-state', 'state': 'allowed', 'helper': HELPER}, ORIGIN],
            [{'source': 'thinclient', 'type': 'support-ended', 'reason': 'ended_person'}, ORIGIN]])

    def test_the_way_back_only_from_our_background_for_this_address_and_in_shape(self):
        out = self.bridge("back({type: 'cover-ok', seq: 1}, {from: 'another-extension'})",
                          "back({type: 'cover-ok', seq: 1}, {origin: 'https://other.example'})",
                          "back({type: 'cover-ok', seq: -1})", "back({type: 'cover-ok', seq: '1'})",
                          "back({type: 'support-state', state: 'Allowed!'})", "back({type: 'support-ended', reason: 7})",
                          "back({type: 'request', id: 'r1', who: 'x'})", "back({type: 'blocked'})")
        self.assertEqual(out['posted'], [])
        out = self.bridge(f"back({{type: 'support-state', state: 'taken', helper: {json.dumps('z' * 300)}}})",
                          "back({type: 'support-state', state: 'waiting'})")
        self.assertEqual([p[0].get('helper') for p in out['posted']], ['z' * 140, ''])

    def test_registered_in_the_top_frame_of_every_page(self):
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        [entry] = [cs for cs in manifest['content_scripts'] if 'desk-support.js' in cs['js']]
        self.assertEqual(entry, {'matches': ['<all_urls>'], 'js': ['desk-support.js'], 'run_at': 'document_start',
                                 'all_frames': False})


# background.js with a fake chrome API. "steps": JavaScript snippets with gate(msg) (a line from the native helper),
# page(msg, sender) (a content script's message; sender defaults to the Desk's top frame), hello(), commit(tab, frame,
# url) (a new document committed) and closeTab(tab); reports what
# went to the native helper, what went to which tab and frame, and the answers to hello.
BACKGROUND_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson] = process.argv.slice(1);
const steps = JSON.parse(stepsJson);
const DESK = 'https://desk.example.com/app/home';
const native = [], toTabs = [], hellos = [];
let fromNative = null, onMsg = null, onCommit = null, onRemoved = null;
const ev = () => ({addListener: () => {}});
const tabs = [{id: 1, url: 'https://desk.example.com/app/home'}, {id: 2, url: 'https://files.example.com/x'},
              {id: 3, url: 'https://desk.example.com.evil.example/'}];
const chrome = {
  runtime: {connectNative: () => ({onMessage: {addListener: (f) => { fromNative = f; }}, onDisconnect: ev(),
                                   postMessage: (m) => native.push(m)}),
            onMessage: {addListener: (f) => { onMsg = f; }}, onConnect: ev(), getURL: (x) => x, id: 'x',
            lastError: undefined},
  tabs: {query: (q, cb) => cb(tabs), sendMessage: (id, msg, opts, cb) => toTabs.push([id, msg, typeof opts === 'function' ? null : opts]),
         update: () => {}, onCreated: ev(), onUpdated: ev(), onRemoved: {addListener: (f) => { onRemoved = f; }}},
  webNavigation: {onErrorOccurred: ev(), onCommitted: {addListener: (f) => { onCommit = f; }}},
  webRequest: {onCompleted: ev()},
  windows: {onCreated: ev(), getAll: () => {}},
};
const fetch = () => Promise.resolve({json: () => ({desk: DESK})});
vm.runInNewContext(fs.readFileSync(script, 'utf-8'),
  {chrome, fetch, URL, setTimeout: () => 0, setInterval: () => 0, Map, Set, Date, console, Number, Array, JSON, Object, Math});
const gate = (m) => fromNative(m);
const DESK_TOP = {tab: {id: 1}, id: 'x', origin: 'https://desk.example.com', url: DESK, frameId: 0};
const page = (m, s = {}) => onMsg(m, Object.assign({}, DESK_TOP, s), () => {});
const hello = () => onMsg({type: 'hello'}, DESK_TOP, (r) => hellos.push(r));
const commit = (tabId, frameId = 0, url = DESK) => onCommit({tabId, frameId, url});
const closeTab = (tabId) => onRemoved(tabId);
(async () => {
  native.splice(0);   // the update notice's first question
  for (const s of steps) { vm.runInNewContext(s, {gate, page, hello, commit, closeTab}); for (let i = 0; i < 5; i++) await new Promise((r) => setImmediate(r)); }
  // the keys' own start-up messages (every tab's ctrl-words-armed, the Desk's desk-hello-again) are not these routes
  const routed = toTabs.filter(([, m]) => !['ctrl-words-armed', 'desk-hello-again'].includes(m && m.type));
  console.log(JSON.stringify({native: native.filter((m) => m.type !== 'update-status'), toTabs: routed, hellos}));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class BackgroundRoutes(unittest.TestCase):
    """background.js: which gate message goes to which page, and what reaches the gate from which page."""

    def bg(self, *steps):
        return node(BACKGROUND_HARNESS, str(EXTENSION / 'background.js'), json.dumps(list(steps)))

    def test_the_question_and_the_strip_go_to_every_page(self):
        out = self.bg(f"gate({{type: 'request', id: 'r1', who: {json.dumps(HELPER)}, device: 'd', timeout: 30}})", 'hello()')
        self.assertEqual(sorted(t[0] for t in out['toTabs']), [1, 2, 3])
        self.assertEqual(out['hellos'][0]['type'], 'request', 'a page opened meanwhile shows it too')

    def test_strip_switches_the_last_active_for_pages_opened_later(self):
        out = self.bg(f"gate({{type: 'active', who: {json.dumps(HELPER)}}})", "gate({type: 'strip', covered: true})", 'hello()',
                      "gate({type: 'strip', covered: 'no'})", "gate({type: 'strip', covered: false})", 'hello()',
                      "gate({type: 'ended'})", 'hello()')
        self.assertEqual(out['hellos'], [{'type': 'active', 'who': HELPER, 'covered': True},
                                         {'type': 'active', 'who': HELPER, 'covered': False}, None])
        strips = [t[1] for t in out['toTabs'] if t[1]['type'] == 'strip']
        self.assertEqual(strips, [{'type': 'strip', 'covered': True}] * 3 + [{'type': 'strip', 'covered': False}] * 3)

    def test_the_gates_answers_reach_the_desks_top_frame_only(self):
        out = self.bg("gate({type: 'cover-ok', seq: 3})", "gate({type: 'support-state', state: 'allowed', helper: 'h'})",
                      "gate({type: 'support-ended', reason: 'lost'})")
        self.assertEqual(out['toTabs'], [
            [1, {'type': 'support-to-desk', 'origin': ORIGIN, 'message': {'type': 'cover-ok', 'seq': 3}}, {'frameId': 0}],
            [1, {'type': 'support-to-desk', 'origin': ORIGIN,
                 'message': {'type': 'support-state', 'state': 'allowed', 'helper': 'h'}}, {'frameId': 0}],
            [1, {'type': 'support-to-desk', 'origin': ORIGIN, 'message': {'type': 'support-ended', 'reason': 'lost'}},
             {'frameId': 0}]])
        self.assertEqual(out['hellos'], [])

    def test_an_unknown_gate_message_reaches_no_page(self):
        out = self.bg("gate({type: 'something-new', x: 1})", 'hello()')
        self.assertEqual((out['toTabs'], out['hellos']), ([], [None]))

    def test_the_desks_messages_reach_the_gate_from_its_top_frame_only(self):
        out = self.bg("page({type: 'support-open', view: '0123456789abcdef0123456789abcdef', x: 1})",
                      "page({type: 'cover', seq: 2, all: false, boxes: [[0, 0, 10, 10]], x: 1})",
                      "page({type: 'support-close'})")
        self.assertEqual(out['native'], [{'type': 'support-open', 'view': '0123456789abcdef0123456789abcdef'},
                                         {'type': 'cover', 'seq': 2, 'all': False, 'boxes': [[0, 0, 10, 10]]},
                                         {'type': 'support-close'}])
        out = self.bg("page({type: 'support-close'}, {frameId: 3})",
                      "page({type: 'support-close'}, {origin: 'https://files.example.com', url: 'https://files.example.com/'})",
                      "page({type: 'support-close'}, {origin: 'https://desk.example.com.evil.example', url: 'https://desk.example.com.evil.example/'})",
                      "page({type: 'support-close'}, {id: 'another-extension'})",
                      "page({type: 'support-close'}, {tab: undefined})",
                      "page({type: 'cover', seq: 2, all: false, boxes: [[0, 0, 10]]})",
                      "page({type: 'support-open', view: '../x'})",
                      "page({type: 'support-open', view: 'HR-0001'})")
        self.assertEqual(out['native'], [])

    def test_a_new_document_or_a_closed_tab_closes_the_view(self):
        # Review finding (27 December 2026): when the Desk's page goes away, the gate covers everything and ends the view.
        opened = "page({type: 'support-open', view: '0123456789abcdef0123456789abcdef'})"
        closes = lambda out: [m for m in out['native'] if m['type'] == 'support-close']
        self.assertEqual(closes(self.bg(opened, 'commit(1)', 'commit(1)')), [{'type': 'support-close'}],
                         'a load or reload of the Desk tab, once')
        self.assertEqual(closes(self.bg(opened, "commit(1, 0, 'https://www.example.org/signed-out')")),
                         [{'type': 'support-close'}], 'whatever the new address')
        self.assertEqual(closes(self.bg(opened, 'closeTab(1)')), [{'type': 'support-close'}], 'the tab closed')
        self.assertEqual(closes(self.bg(opened, 'commit(1, 4)', 'commit(2)', 'closeTab(2)')), [],
                         'a frame inside the page, or another tab, changes nothing')
        self.assertEqual(closes(self.bg('commit(1)', 'closeTab(1)')), [], 'no view handed over, nothing to close')

    def test_answer_and_end_rebuilt_with_their_own_fields(self):
        out = self.bg("page({type: 'answer', id: 'r1', answer: 'accept', x: 1})", "page({type: 'answer', id: 'r1', answer: 'yes'})",
                      "page({type: 'end', x: 1})")
        self.assertEqual(out['native'], [{'type': 'answer', 'id': 'r1', 'answer': 'accept'}, {'type': 'end'}])


class NativeHelper(unittest.TestCase):
    """thinclient-consent-host: what it passes to the gate's socket, checked again."""

    host = load_host()

    def line(self, msg):
        out = self.host.gate_line(msg)
        return json.loads(out) if out else None

    def test_support_messages_pass_in_their_shape(self):
        self.assertEqual(self.line({'type': 'support-open', 'view': '0123456789abcdef0123456789abcdef', 'x': 1}), {'type': 'support-open', 'view': '0123456789abcdef0123456789abcdef'})
        self.assertEqual(self.line({'type': 'support-close', 'x': 1}), {'type': 'support-close'})
        self.assertEqual(self.line({'type': 'cover', 'seq': 7, 'all': True, 'boxes': [[1, 2, 3, 4]]}),
                         {'type': 'cover', 'seq': 7, 'all': True, 'boxes': []})
        self.assertEqual(self.line({'type': 'cover', 'seq': 8, 'all': False, 'boxes': [[0, 0, 1.5, 2]]}),
                         {'type': 'cover', 'seq': 8, 'all': False, 'boxes': [[0, 0, 1.5, 2]]})
        self.assertEqual(len(self.line({'type': 'cover', 'seq': 8, 'all': False, 'boxes': [[0, 0, 1, 1]] * 32})['boxes']), 32)
        self.assertTrue(self.host.gate_line({'type': 'support-close'}).endswith(b'\n'))

    def test_anything_else_is_dropped(self):
        for msg in ({'type': 'support-open', 'view': 'a/b'}, {'type': 'support-open', 'view': 'HR-1\n'},
                    {'type': 'support-open', 'view': 'HR-0001'}, {'type': 'support-open', 'view': 'A' * 32},
                    {'type': 'support-open', 'view': 'a' * 32 + '\n'}, {'type': 'support-open', 'view': 'a' * 33},
                    {'type': 'support-open'}, {'type': 'cover', 'seq': 1, 'all': False, 'boxes': [[0, 0, 1, 1]] * 33},
                    {'type': 'cover', 'seq': 1, 'all': False, 'boxes': [[0, 0, 1]]},
                    {'type': 'cover', 'seq': 1, 'all': False, 'boxes': [[0, 0, -1, 1]]},
                    {'type': 'cover', 'seq': 1, 'all': False, 'boxes': [[True, 0, 1, 1]]},
                    {'type': 'cover', 'seq': 1, 'all': False, 'boxes': [['1', 0, 1, 1]]},
                    {'type': 'cover', 'seq': 1, 'all': False, 'boxes': [[float('nan'), 0, 1, 1]]},
                    {'type': 'cover', 'seq': 1, 'all': False, 'boxes': [[1e9, 0, 1, 1]]},
                    {'type': 'cover', 'seq': 1, 'all': False}, {'type': 'cover', 'seq': True, 'all': True},
                    {'type': 'cover', 'seq': -1, 'all': True}, {'type': 'cover', 'seq': 1.0, 'all': True},
                    {'type': 'cover', 'seq': 1, 'all': 1}, {'type': 'cover-ok', 'seq': 1}, {'type': 'request'},
                    {'type': 'something'}):
            with self.subTest(msg=msg):
                self.assertIsNone(self.host.gate_line(msg))

    def test_answer_and_end_as_before(self):
        self.assertEqual(self.line({'type': 'answer', 'id': 'r1', 'answer': 'accept', 'x': 1}),
                         {'type': 'answer', 'id': 'r1', 'answer': 'accept'})
        self.assertEqual(self.line({'type': 'end', 'x': 1}), {'type': 'end'})

    def test_tc_info_announces_support(self):
        # the Desk shows "Get help" only on an image that lists "support" (CONTRACT section 17, 26 December 2026)
        self.assertIn('support', self.host.CAN)

    def test_the_main_loop_uses_it(self):
        source = (RFS / 'usr/local/sbin/thinclient-consent-host').read_text(encoding='utf-8')
        self.assertIn('line = gate_line(msg)', source)


if __name__ == '__main__':
    unittest.main()
