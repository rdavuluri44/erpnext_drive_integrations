"""P422 (owner, 1 January 2027): the sign-in page's part of signing in with the two characters the company phone app
shows, in the kiosk's consent extension (phone-signin-main.js in the page's world, phone-signin.js in the extension's,
and the background's relay to the thin client's helper).

Pinned here: today's page stays the page; the passkey step is held only on our own sign-in host's flow pages and only
while the helper says the way is on and this PC's Bluetooth listens, waiting at most 3 seconds for that answer (off,
no radio, unknown or no answer: exactly today's page, the QR starting by itself); a radio that goes lets a held step
go on at once, and one that comes back brings the line back; "Show QR" lets today's step go on, and a question held
longer than five minutes loads the page anew instead, with no hold on that load; the field shows only while a start
was heard, takes only the code's 31 characters and no keys after its seconds; the flow's GET comes only after both
characters; N comes with the note from the helper; N and the note go only in a request's body, never in an address,
the history, a log or the console; no field while the QR shows. The helper pushes nothing: the page asks
"phone-window" once a second while its line stands, and "phone-result" after a "wait". After a time-out or an
unreadable answer to the flow's last step, the page asks who is signed in in this browser (it asked just before that
step too, 5 s at most each time): nobody before and somebody after, on to the Desk; anything else, the sign-in
service's own end of a session (its invalidation flow) in this browser, then "Not
signed in". The line "Initiate login on your phone" is plain text, and a real button (same words) only while the PC
keeps quiet; a press ends the quiet (phone-wake). The JS is read from the image's files and run in Node with a small
fake page (as test_thinclient_bt_share.py does). Written with AI assistance (Claude).
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / 'integrations/thinclient/rootfs/usr/share/thinclient/consent-extension'
MAIN = (EXTENSION / 'phone-signin-main.js').read_text(encoding='utf-8')
OWN = (EXTENSION / 'phone-signin.js').read_text(encoding='utf-8')
BACKGROUND = (EXTENSION / 'background.js').read_text(encoding='utf-8')
MANIFEST = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
N = '00112233aabbccdd'
NOTE = 'NOTE-1'


class Manifest(unittest.TestCase):
    def test_both_parts_run_before_the_page_in_its_top_frame(self):
        scripts = MANIFEST['content_scripts']
        names = [s['js'] for s in scripts]
        main = scripts[names.index(['phone-signin-main.js'])]
        own = scripts[names.index(['phone-signin.js'])]
        self.assertEqual((main.get('world'), main['run_at'], main['all_frames']), ('MAIN', 'document_start', False))
        self.assertEqual((own.get('world'), own['run_at'], own['all_frames']), (None, 'document_start', False))
        # after bluetooth-main.js, so it wraps that wrapper: the Bluetooth is borrowed only when the QR step starts
        self.assertGreater(names.index(['phone-signin-main.js']), names.index(['bluetooth-main.js']))


class Static(unittest.TestCase):
    def test_the_texts(self):
        for text in ('Initiate login on your phone', 'Show QR', 'Wrong code. Start again on your phone.',
                     'Not signed in. Start again on your phone.'):
            self.assertIn(f"'{text}'", OWN)
        self.assertIn("const ALPHABET = '23456789ABCDEFGHJKMNPQRSTUVWXYZ';", OWN)
        self.assertIn("const PHONE_CODE = /^[2-9A-HJKMNP-Z]{2}$/;", BACKGROUND)
        alphabet = ''.join(c for c in map(chr, range(48, 91)) if re.fullmatch(r'[2-9A-HJKMNP-Z]', c))
        self.assertEqual(alphabet, '23456789ABCDEFGHJKMNPQRSTUVWXYZ')

    def test_the_times(self):
        self.assertIn('const OFFERED_MS = 3000;', OWN)
        self.assertIn('const OFFERED_EVERY_MS = 5000;', OWN)
        self.assertIn('const HOLD_MOST_MS = 5 * 60 * 1000;', OWN)
        self.assertIn('const ME_MS = 5000;', OWN)
        self.assertIn('const ASK_MS = 3500;', MAIN)

    def test_on_needs_the_server_and_the_radio(self):
        self.assertIn('offered = !!(a && a.sign_in === true && a.listening === true);', OWN)
        self.assertIn('listening: msg.listening === true', BACKGROUND)

    def test_the_field_is_asked_never_pushed(self):
        # part A's phone-window, once a second while the line stands (the helper is local); nothing is pushed
        self.assertIn('const WINDOW_EVERY_MS = 1000;', OWN)
        self.assertIn('const RESULT_EVERY_MS = 1000;', OWN)
        self.assertNotIn('onMessage', OWN)
        self.assertNotIn('phone-field', OWN + BACKGROUND)
        self.assertIn("chrome.runtime.sendMessage({type: 'phone-window'}", OWN)
        self.assertIn("toHost({type: 'phone-result'}", OWN)
        # the background keeps only each answer's own fields, and the field only for place "out"
        self.assertIn("msg.show === true && msg.place === 'out'", BACKGROUND)
        self.assertIn("phoneAnswer(msg.state === 'waiting' ? 'wait' : msg.state, msg)", BACKGROUND)
        self.assertIn("port.postMessage({type: 'phone-offered', wait: msg.wait === true});", BACKGROUND)

    def test_no_cookies_permission_the_page_ends_its_own_login(self):
        # review of 1 January 2027: no cookies permission; the page's own invalidation GET instead
        self.assertNotIn('cookies', MANIFEST['permissions'])
        self.assertNotIn('phone-forget', OWN + BACKGROUND)
        self.assertNotIn('chrome.cookies', OWN + BACKGROUND)
        self.assertIn("const END_PATH = '/api/v3/flows/executor/default-invalidation-flow/';", OWN)
        self.assertIn('await fetch(location.origin + END_PATH, init);', OWN)
        unclear = OWN[OWN.index('    if (unclear) {'):OWN.index("chrome.runtime.sendMessage({type: 'phone-end'")]
        self.assertIn('else await endHere();', unclear)

    def test_the_line_is_plain_text_and_a_button_only_while_quiet(self):
        self.assertIn("const line = document.createElement('p');", OWN)
        self.assertNotIn('line.tabIndex', OWN)
        self.assertNotIn("line.setAttribute('role'", OWN)
        self.assertIn("const wake = document.createElement('button');", OWN)
        self.assertIn("wake.type = 'button';", OWN)
        self.assertIn('wake.textContent = TEXTS.line;', OWN)      # the same words
        self.assertIn('wake.hidden = true;', OWN)                  # hidden: not focusable
        self.assertIn("setQuiet(!!a && a.quiet === true);", OWN)
        self.assertIn("quiet: !show && msg.quiet === true", BACKGROUND)
        self.assertIn("port.postMessage({type: 'phone-wake'});", BACKGROUND)

    def test_only_on_flow_pages_in_the_top_frame_and_only_real_calls(self):
        for script in (MAIN, OWN):
            self.assertIn("if (window !== window.top || !/^\\/if\\/flow\\//.test(location.pathname)) return;", script)
        self.assertIn("options.mediation !== 'conditional' && key.challenge", MAIN)
        self.assertNotIn("creds.create =", MAIN)

    def test_the_background_answers_our_own_sign_in_host_only(self):
        body = BACKGROUND[BACKGROUND.index('function phonePage('):BACKGROUND.index("// The helper's answer")]
        self.assertIn('sender.frameId !== 0', body)
        self.assertIn("u.protocol === 'https:' && signinHosts.includes(u.hostname.toLowerCase())", body)
        self.assertIn("if (!phonePage(sender)) { reply(null); return; }", BACKGROUND)
        self.assertIn("signinHosts = (d && Array.isArray(d.signin_hosts)", BACKGROUND)

    def test_n_and_the_note_never_in_an_address_a_log_or_the_console(self):
        for script in (MAIN, OWN):
            self.assertNotIn('console.', script)
        phone = BACKGROUND[BACKGROUND.index('// P422: whether a sender'):BACKGROUND.index('const BLOCKED =')]
        self.assertNotIn('console.', phone)
        self.assertNotIn('faultTell', phone)
        self.assertIn("const EXECUTOR = '/api/v3/flows/executor/computer-signin/';", OWN)
        self.assertIn('fetch(location.origin + EXECUTOR, init)', OWN)
        self.assertIn("const ME_PATH = '/api/v3/core/users/me/';", OWN)
        self.assertIn('fetch(location.origin + ME_PATH, {method: \'GET\'', OWN)
        self.assertEqual(OWN.count('fetch('), 3)
        self.assertIn('init.body = JSON.stringify(body);', OWN)
        for line in OWN.splitlines():
            if 'location.' in line and ('.note' in line or '.number' in line):
                self.fail(line)
            if 'sessionStorage.setItem' in line:
                self.assertNotIn('note', line.split('setItem', 1)[1])

    def test_n_comes_with_the_note_not_with_the_field(self):
        self.assertIn("step({component: 'ak-stage-prompt', browser, note: a.note, number: a.number}, POST_MS)", OWN)
        field = OWN[OWN.index("function askWindow"):OWN.index('function openField')]
        self.assertNotIn('number', field)

    def test_the_get_comes_only_after_both_characters(self):
        self.assertEqual(OWN.count('await step(null)'), 1)
        sign_in = OWN[OWN.index('async function signIn('):]
        self.assertIn('await step(null)', sign_in)
        typed = OWN[OWN.index('function typedIn('):OWN.index('// ---- the computer sign-in')]
        self.assertIn('typed.length !== 2', typed)
        self.assertIn('performance.now() >= until', typed)     # no keys after the seconds


PAGE = r"""
const fs = require('fs'); const vm = require('vm');
const [mainScript, ownScript, how] = process.argv.slice(1);
const out = {asked: [], calls: [], fetched: [], reloads: 0, assigned: [], qr: [], console: false};
class Target { constructor() { this.handlers = {}; }
  addEventListener(t, f) { (this.handlers[t] = this.handlers[t] || []).push(f); }
  removeEventListener(t, f) { const a = this.handlers[t] || []; const i = a.indexOf(f); if (i >= 0) a.splice(i, 1); }
  dispatchEvent(e) { (this.handlers[e.type] || []).slice().forEach((f) => f(e)); return true; } }
class Custom { constructor(type, init) { this.type = type; this.d = init && init.detail; } get detail() { return this.d; } }
let root = null;
class El extends Target {
  constructor(tag) { super(); this.tag = tag; this.localName = tag; this.children = []; this.parent = null;
    this.style = {}; this.textContent = ''; this.className = ''; this.hidden = false; this.value = ''; this.disabled = false; }
  setAttribute() {}
  append(...c) { c.forEach((x) => { x.remove(); x.parent = this; this.children.push(x); }); }
  remove() { if (this.parent) { this.parent.children = this.parent.children.filter((x) => x !== this); this.parent = null; } }
  get isConnected() { let n = this; while (n.parent) n = n.parent; return n === root; }
  attachShadow() { const r = new El('#shadow'); this.shadow = r; return r; }
  focus() { out.focused = true; } }
root = new El('html');
const body = new El('body');
root.append(body);
const document = {documentElement: root, body, createElement: (t) => new El(t), cookie: 'authentik_csrf=c1; other=x'};
const window = {};
window.top = window;
let now = 1000, perf = 0;
const store = {};
if (how === 'qr-now') store['thinclient-phone-qr-now'] = '1';
if (how === 'said') store['thinclient-phone-said'] = 'wrong';
const sessionStorage = {getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); },
  removeItem: (k) => { delete store[k]; }};
const location = {pathname: how === 'not-flow' ? '/' : '/if/flow/login/', origin: 'https://sso.example.org',
  search: '?next=%2Fapplication%2Fo%2Fauthorize%2F%3Fa%3D1', reload: () => { out.reloads += 1; },
  assign: (u) => { out.assigned.push(u); }};
const navigator = {credentials: {get: (o) => { out.calls.push(o.mediation || 'modal'); return Promise.resolve('cred'); }}};
let toPage = null;
let windowAnswer = {show: false, seconds_left: 0};
const openWindow = () => { windowAnswer = {show: true, seconds_left: 14}; return wait(40); };
let offered = {sign_in: true, listening: true, desk: 'https://erp.example.org/app'};
if (how === 'off') offered = {sign_in: false, listening: true};
if (how === 'no-radio') offered = {sign_in: true, listening: false};
if (how === 'unknown') offered = undefined;
const chrome = {runtime: {lastError: undefined, onMessage: {addListener: (f) => { toPage = f; }},
  sendMessage: (m, cb) => {
    out.asked.push(m.type);
    if (m.type === 'phone-typed') out.typed = m;
    if (m.type === 'phone-end') out.end = m.end;
    if (m.type === 'phone-qr') out.qr.push(m.on);
    if (m.type === 'phone-offered') { out.offeredWait = out.offeredWait || []; out.offeredWait.push(m.wait);
      const a = offered; if (a !== undefined) setImmediate(() => cb(a)); return; }
    if (m.type === 'phone-window') { const a = windowAnswer; setImmediate(() => cb(a)); return; }
    if (m.type === 'phone-typed') {
      setImmediate(() => cb(how === 'wrong' ? {code: 'wrong_code'} : how === 'wait' ? {wait: true}
                            : {note: 'NOTE-1', number: '00112233aabbccdd'}));
      return;
    }
    if (m.type === 'phone-result') {
      out.results = (out.results || 0) + 1;
      setImmediate(() => cb(out.results < 2 ? {wait: true} : {note: 'NOTE-1', number: '00112233aabbccdd'}));
      return;
    }
    if (cb) setImmediate(() => cb(null)); }}};
const fetch = (url, init) => {
  out.fetched.push({url, method: init.method, body: init.body || null, csrf: (init.headers || {})['X-authentik-CSRF'] || ''});
  if (url.endsWith('/api/v3/flows/executor/default-invalidation-flow/')) {   // the page's own end of a session
    out.ended = (out.ended || 0) + 1;
    return Promise.resolve({status: 200, json: () => Promise.resolve({component: 'xak-flow-redirect', to: '/'})});
  }
  if (url.endsWith('/api/v3/core/users/me/')) {     // who is signed in, before the last step and after an unclear one
    const someone = {status: 200, json: () => Promise.resolve({user: {pk: 7}})};
    const nobody = {status: 403, json: () => Promise.resolve({})};
    if (how === 'post-timeout-someone') return Promise.resolve(out.posted ? someone : nobody);
    if (how === 'someone-before') return Promise.resolve(someone);
    if (how === 'post-unreadable-nobody') return Promise.resolve({status: 403, json: () => Promise.resolve({})});
    if (how === 'me-hangs') return new Promise(() => {});    // never answers: the page's own time limit ends it
    return Promise.reject(new Error('gone'));
  }
  if (init.method === 'POST') out.posted = true;
  if (init.method === 'POST' && (how === 'post-timeout-someone' || how === 'someone-before')) {
    return Promise.reject(new Abort('aborted', 'AbortError'));
  }
  if (init.method === 'POST' && (how === 'post-unreadable-nobody' || how === 'me-hangs')) {
    return Promise.resolve({status: 200, json: () => Promise.reject(new SyntaxError('not JSON'))});
  }
  if (init.method === 'POST' && how === 'post-500-unknown') return Promise.resolve({status: 500, json: () => Promise.resolve({})});
  const answer = init.method === 'GET'
    ? {component: 'ak-stage-prompt', fields: [{field_key: 'browser', initial_value: '0123456789abcdef0123456789abcdef'}]}
    : {component: how === 'refused' ? 'ak-stage-access-denied' : 'xak-flow-redirect', to: '/elsewhere'};
  return Promise.resolve({status: 200, json: () => Promise.resolve(answer)}); };
class Abort extends Error { constructor(m, n) { super(m); this.name = n; } }
const intervals = [];
const ctx = {window, document, navigator, chrome, EventTarget: Target, CustomEvent: Custom, DOMException: Abort,
  location, sessionStorage, performance: {now: () => perf}, Date: {now: () => now}, JSON, Promise, URLSearchParams,
  requestAnimationFrame: () => 0, fetch, clearTimeout, clearInterval, setImmediate, Math, Number, Object, Array,
  String, Set, AbortController, SyntaxError, Error,
  decodeURIComponent, console: {log: () => { out.console = true; }, error: () => { out.console = true; },
                                warn: () => { out.console = true; }, info: () => { out.console = true; }}};
ctx.setTimeout = (f, ms) => setTimeout(f, Math.min(ms, 30));     // 3 s become 30 ms; every answer here is quicker
ctx.setInterval = (f, ms) => { const h = setInterval(f, Math.min(ms, 20)); intervals.push(h); return h; };
vm.runInNewContext(fs.readFileSync(mainScript, 'utf-8'), ctx);
vm.runInNewContext(fs.readFileSync(ownScript, 'utf-8'), ctx);
const wait = (ms) => new Promise((res) => setTimeout(res, ms));
const I = {line: 0, wake: 1, field: 2, bar: 3, busy: 4, note: 5, qr: 6};   // the card's children
const card = () => { const host = body.children.find((c) => c.shadow); return host ? host.shadow.children[1] : null; };
const click = (el) => el.dispatchEvent({type: 'click', isTrusted: true});
const type = (text) => { const f = card().children[I.field]; f.value = text; f.dispatchEvent({type: 'input', target: f}); };
(async () => {
  let settled = false;
  navigator.credentials.get({publicKey: {challenge: 1}}).then(() => { settled = true; });
  await wait(10);
  out.settledAt10 = settled;
  await wait(60);
  const c = card();
  out.card = !!c;
  out.settled = settled;
  if (c) {
    out.line = c.children[I.line].textContent;
    out.lineAtRest = !c.children[I.line].hidden;
    out.wakeAtRest = !c.children[I.wake].hidden;
    out.button = c.children[I.qr].textContent;
    out.fieldAtRest = !c.children[I.field].hidden;
    out.said = c.children[I.note].hidden ? '' : c.children[I.note].textContent;
  }
  if (how === 'on' || how === 'field-then-qr') {
    if (how === 'field-then-qr') { await openWindow(); out.fieldOpen = !card().children[I.field].hidden; }
    click(card().children[I.qr]);
    await wait(20);
    out.cardAfterQr = !!card();
    await openWindow();
    out.cardAfterField = !!card();
    out.settledAfterQr = settled;
  }
  if (how === 'radio-goes') {
    offered = {sign_in: true, listening: false};
    await wait(80);
    out.cardAfterRadio = !!card();
    out.settledAfterRadio = settled;
  }
  if (how === 'no-radio' || how === 'radio-back') {
    // the QR started by itself; the radio comes back while it runs: nothing is taken away. The next passkey call
    // (the page's own "try again") shows the line.
    offered = {sign_in: true, listening: true};
    await wait(80);
    out.cardWhileQr = !!card();
    let second = false;
    navigator.credentials.get({publicKey: {challenge: 2}}).then(() => { second = true; });
    await wait(80);
    out.cardNext = !!card();
    out.secondSettled = second;
  }
  if (how === 'stale') { now += 5 * 60 * 1000 + 1; click(card().children[I.qr]); await wait(20); out.store = store; }
  if (how === 'quiet') {
    windowAnswer = {show: false, seconds_left: 0, quiet: true};
    await wait(40);
    const w = card().children[I.wake];
    out.quietLine = !card().children[I.line].hidden;
    out.quietWake = !w.hidden;
    out.wake = {tag: w.tag, type: w.type, text: w.textContent};
    w.dispatchEvent({type: 'click', isTrusted: false});      // not a person's press: nothing
    out.wakesUntrusted = out.asked.filter((t) => t === 'phone-wake').length;
    windowAnswer = {show: false, seconds_left: 0, quiet: false};   // the helper ends the quiet at the press
    click(w);
    out.wakeAfter = !w.hidden;
    out.lineAfter = !card().children[I.line].hidden;
    await wait(40);
    out.wakes = out.asked.filter((t) => t === 'phone-wake').length;
    out.wakeLater = !card().children[I.wake].hidden;
  }
  if (how === 'quiet-then-field') {
    windowAnswer = {show: false, seconds_left: 0, quiet: true};
    await wait(40);
    await openWindow();                                        // a field: never a button beside it
    out.wakeWithField = !card().children[I.wake].hidden;
    out.fieldShown = !card().children[I.field].hidden;
  }
  if (how === 'window-closed') {
    await openWindow();
    out.fieldOpen = !card().children[I.field].hidden;
    windowAnswer = {show: false, seconds_left: 0};
    await wait(40);
    out.fieldAfter = !card().children[I.field].hidden;
  }
  if (['typed', 'refused', 'wrong', 'late', 'wait', 'post-timeout-someone', 'post-unreadable-nobody',
       'post-500-unknown', 'me-hangs', 'someone-before'].includes(how)) {
    await openWindow();
    out.fieldShown = !card().children[I.field].hidden;
    out.fetchedBeforeTyping = out.fetched.length;
    type('k');
    out.fetchedAfterOne = out.fetched.length;
    if (how === 'late') perf = 15000;
    type('k7');
    await wait(150);
    out.store = store;
  }
  intervals.forEach(clearInterval);
  process.stdout.write(JSON.stringify(out));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class Page(unittest.TestCase):
    def run_page(self, how):
        done = subprocess.run(['node', '-e', PAGE, str(EXTENSION / 'phone-signin-main.js'),
                               str(EXTENSION / 'phone-signin.js'), how], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertFalse(out['console'])
        return out

    def test_off_is_exactly_todays_page(self):
        out = self.run_page('off')
        self.assertFalse(out['card'])
        self.assertTrue(out['settled'])
        self.assertEqual(out['calls'], ['modal'])

    def test_no_radio_is_todays_page_and_a_radio_back_never_takes_the_qr_away(self):
        out = self.run_page('no-radio')
        self.assertFalse(out['card'])
        self.assertTrue(out['settled'])
        self.assertFalse(out['cardWhileQr'])
        self.assertTrue(out['cardNext'])             # the next passkey call is held again: the line is back
        self.assertFalse(out['secondSettled'])
        self.assertEqual(out['calls'], ['modal'])

    def test_a_radio_that_goes_lets_the_held_step_go_on(self):
        out = self.run_page('radio-goes')
        self.assertTrue(out['card'])
        self.assertFalse(out['cardAfterRadio'])
        self.assertTrue(out['settledAfterRadio'])
        self.assertEqual(out['calls'], ['modal'])

    def test_no_answer_within_three_seconds_is_todays_page(self):
        out = self.run_page('unknown')
        self.assertFalse(out['settledAt10'])         # waited for the answer first
        self.assertTrue(out['settled'])
        self.assertFalse(out['card'])
        self.assertEqual(out['calls'], ['modal'])

    def test_not_a_flow_page_is_never_held(self):
        out = self.run_page('not-flow')
        self.assertEqual(out['asked'], [])
        self.assertEqual(out['calls'], ['modal'])

    def test_on_the_step_waits_behind_show_qr(self):
        out = self.run_page('on')
        self.assertTrue(out['card'])
        self.assertFalse(out['settled'])
        self.assertEqual((out['line'], out['button']), ('Initiate login on your phone', 'Show QR'))
        self.assertFalse(out['fieldAtRest'])         # the field only while a start was heard
        self.assertFalse(out['cardAfterQr'])
        self.assertTrue(out['settledAfterQr'])
        self.assertEqual(out['calls'], ['modal'])    # today's step, unchanged, once Show QR was pressed
        self.assertEqual(out['qr'], [True, False])

    def test_show_qr_closes_the_field_and_no_field_opens_while_the_qr_shows(self):
        out = self.run_page('field-then-qr')
        self.assertTrue(out['fieldOpen'])
        self.assertFalse(out['cardAfterQr'])
        self.assertFalse(out['cardAfterField'])

    def test_a_question_held_too_long_loads_the_page_anew(self):
        out = self.run_page('stale')
        self.assertEqual(out['reloads'], 1)
        self.assertEqual(out['store'], {'thinclient-phone-qr-now': '1'})
        self.assertEqual(out['calls'], [])           # the old question is not let go

    def test_after_that_reload_the_step_starts_at_once(self):
        out = self.run_page('qr-now')
        self.assertFalse(out['card'])
        self.assertTrue(out['settled'])
        self.assertEqual(out['calls'], ['modal'])
        self.assertEqual(out['qr'], [True, False])

    def test_the_field_follows_the_helpers_window(self):
        out = self.run_page('window-closed')
        self.assertTrue(out['fieldOpen'])
        self.assertFalse(out['fieldAfter'])          # typed elsewhere or the time is over: at rest again
        self.assertEqual(out['offeredWait'][0], True)   # only the load's ask may wait for the server
        self.assertFalse(any(out['offeredWait'][1:]))

    def test_the_note_after_wait_comes_from_the_result(self):
        out = self.run_page('wait')
        self.assertEqual(out['results'], 2)
        post = [f for f in out['fetched'] if f['method'] == 'POST']
        self.assertEqual(json.loads(post[0]['body'])['note'], NOTE)
        self.assertEqual(out['end'], 'signed_in')

    def test_an_unclear_last_step_with_somebody_signed_in_goes_on(self):
        out = self.run_page('post-timeout-someone')
        self.assertEqual([f['url'].rsplit('/api/v3/', 1)[1] for f in out['fetched']],
                         ['flows/executor/computer-signin/', 'core/users/me/', 'flows/executor/computer-signin/',
                          'core/users/me/'])                 # nobody before the last step, somebody after it
        self.assertEqual(out['end'], 'signed_in')
        self.assertEqual(out['assigned'], ['/application/o/authorize/?a=1'])
        self.assertEqual(out['reloads'], 0)
        self.assertNotIn('ended', out)              # a login that stands is never ended

    def test_an_unclear_last_step_with_nobody_ends_the_login_here_and_fails(self):
        out = self.run_page('post-unreadable-nobody')
        self.assertEqual([f['url'].rsplit('/api/v3/', 1)[1] for f in out['fetched']][-2:],
                         ['core/users/me/', 'flows/executor/default-invalidation-flow/'])
        self.assertEqual(out['fetched'][-1]['method'], 'GET')
        self.assertEqual(out['ended'], 1)
        self.assertEqual(out['end'], 'failed')
        self.assertEqual(out['store'], {'thinclient-phone-said': 'failed'})
        self.assertEqual(out['reloads'], 1)                  # today's sign-in page anew
        self.assertEqual(out['assigned'], [])

    def test_an_unclear_last_step_that_cannot_be_told_ends_the_login_here_and_fails(self):
        out = self.run_page('post-500-unknown')
        self.assertEqual(out['ended'], 1)
        self.assertEqual(out['end'], 'failed')
        self.assertEqual(out['reloads'], 1)

    def test_somebody_signed_in_before_the_last_step_is_no_proof_after_an_unclear_one(self):
        out = self.run_page('someone-before')
        self.assertEqual([f['url'].rsplit('/api/v3/', 1)[1] for f in out['fetched']],
                         ['flows/executor/computer-signin/', 'core/users/me/', 'flows/executor/computer-signin/',
                          'flows/executor/default-invalidation-flow/'])
        self.assertEqual(out['ended'], 1)                    # no half login stays behind
        self.assertEqual(out['end'], 'failed')
        self.assertEqual(out['store'], {'thinclient-phone-said': 'failed'})
        self.assertEqual(out['reloads'], 1)
        self.assertEqual(out['assigned'], [])

    def test_who_is_in_that_never_answers_counts_as_not_known(self):
        out = self.run_page('me-hangs')
        self.assertIn('core/users/me/', [f['url'].rsplit('/api/v3/', 1)[1] for f in out['fetched']])
        self.assertEqual(out['ended'], 1)                    # stopped after its time: the login here is ended
        self.assertEqual(out['end'], 'failed')
        self.assertEqual(out['reloads'], 1)

    def test_a_clear_refusal_asks_who_is_in_only_before_the_last_step(self):
        out = self.run_page('refused')
        self.assertNotIn('ended', out)
        self.assertEqual([f['url'].rsplit('/api/v3/', 1)[1] for f in out['fetched']],
                         ['flows/executor/computer-signin/', 'core/users/me/', 'flows/executor/computer-signin/'])

    def test_at_rest_the_line_is_plain_text(self):
        out = self.run_page('on')
        self.assertTrue(out['lineAtRest'])
        self.assertFalse(out['wakeAtRest'])                  # no button, nothing to focus
        self.assertNotIn('phone-wake', out['asked'])

    def test_while_quiet_the_line_is_a_button_and_a_press_ends_the_quiet(self):
        out = self.run_page('quiet')
        self.assertFalse(out['quietLine'])
        self.assertTrue(out['quietWake'])
        self.assertEqual(out['wake'], {'tag': 'button', 'type': 'button', 'text': 'Initiate login on your phone'})
        self.assertEqual(out['wakesUntrusted'], 0)
        self.assertFalse(out['wakeAfter'])                   # plain text again at once
        self.assertTrue(out['lineAfter'])
        self.assertEqual(out['wakes'], 1)
        self.assertFalse(out['wakeLater'])

    def test_a_field_never_stands_beside_the_button(self):
        out = self.run_page('quiet-then-field')
        self.assertTrue(out['fieldShown'])
        self.assertFalse(out['wakeWithField'])

    def test_the_right_code_signs_this_browser_in(self):
        out = self.run_page('typed')
        self.assertTrue(out['fieldShown'])
        self.assertEqual((out['fetchedBeforeTyping'], out['fetchedAfterOne']), (0, 0))   # the GET after both only
        get, me, post = out['fetched']
        executor = 'https://sso.example.org/api/v3/flows/executor/computer-signin/'
        self.assertEqual((get['method'], get['url'], get['body']), ('GET', executor, None))
        self.assertEqual((me['method'], me['url'], me['body']),
                         ('GET', 'https://sso.example.org/api/v3/core/users/me/', None))   # before the POST
        self.assertEqual((post['method'], post['url'], post['csrf']), ('POST', executor, 'c1'))
        self.assertEqual(json.loads(post['body']), {'component': 'ak-stage-prompt',
                                                    'browser': '0123456789abcdef0123456789abcdef',
                                                    'note': NOTE, 'number': N})
        self.assertEqual(out['typed'], {'type': 'phone-typed', 'characters': 'K7',
                                        'browser': '0123456789abcdef0123456789abcdef'})
        self.assertEqual(out['end'], 'signed_in')
        self.assertEqual(out['assigned'], ['/application/o/authorize/?a=1'])   # on to the Desk's ordinary sign-in
        self.assertEqual(out['reloads'], 0)
        for place in [f['url'] for f in out['fetched']] + out['assigned'] + [json.dumps(out['store'])]:
            self.assertNotIn(N, place)
            self.assertNotIn(NOTE, place)

    def test_refused_loads_todays_page_anew_with_the_text(self):
        out = self.run_page('refused')
        self.assertEqual(out['reloads'], 1)
        self.assertEqual(out['store'], {'thinclient-phone-said': 'failed'})
        self.assertEqual(out['end'], 'failed')
        self.assertEqual(out['assigned'], [])

    def test_a_wrong_code(self):
        out = self.run_page('wrong')
        self.assertEqual([f['method'] for f in out['fetched']], ['GET'])       # no POST without a note
        self.assertEqual(out['store'], {'thinclient-phone-said': 'wrong'})
        self.assertEqual(out['reloads'], 1)

    def test_the_text_at_rest_after_the_reload(self):
        out = self.run_page('said')
        self.assertEqual(out['said'], 'Wrong code. Start again on your phone.')

    def test_no_keys_after_the_seconds(self):
        out = self.run_page('late')
        self.assertEqual(out['fetched'], [])
        self.assertEqual(out['asked'].count('phone-typed'), 0)


if __name__ == '__main__':
    unittest.main()
