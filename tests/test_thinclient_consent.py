"""The support screen's consent gate (P194; owner, 7 December 2026): no screen is shared without the person's
consent. Accept, decline, no answer, "End now", nobody at the screen, a second request while one runs, and the log
entry. The gate and its parts are imported for real from the image's own file; only the network and wayvnc are faked
(socket pairs). Written with AI assistance (Claude)."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'integrations/thinclient/rootfs/usr/local/lib/thinclient'))   # the gate's tcsupport
GATE = ROOT / 'integrations/thinclient/rootfs/usr/local/sbin/thinclient-vnc-gate'
EXTENSION = ROOT / 'integrations/thinclient/rootfs/usr/share/thinclient/consent-extension'


def load_gate():
    loader = importlib.machinery.SourceFileLoader('thinclient_vnc_gate', str(GATE))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


gate_module = load_gate()


class FakeShare:
    def __init__(self):
        self.terminated = False

    def terminate(self):
        self.terminated = True


class Person(threading.Thread):
    """The browser side: reads the gate's messages and answers like the person would."""

    def __init__(self, conn, answer=None, end_after=None):
        super().__init__(daemon=True)
        self.conn, self.answer, self.end_after = conn, answer, end_after
        self.seen = []

    def run(self):
        buffer = b''
        try:
            while True:
                chunk = self.conn.recv(4096)
                if not chunk:
                    return
                buffer += chunk
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    msg = json.loads(line)
                    self.seen.append(msg)
                    if msg['type'] == 'request' and self.answer:
                        self.conn.sendall((json.dumps({'type': 'answer', 'id': msg['id'], 'answer': self.answer}) + '\n').encode())
                    if msg['type'] == 'active' and self.end_after is not None:
                        time.sleep(self.end_after)
                        self.conn.sendall(b'{"type": "end"}\n')
        except OSError:
            return


class Consent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, 'support-log.jsonl')
        self.screen = gate_module.Screen()
        self.shares = []
        self.desks = []

    def person(self, **kw):
        ours, theirs = socket.socketpair()
        self.screen.add(ours)
        p = Person(theirs, **kw)
        p.start()
        time.sleep(0.05)
        return p

    def gate(self, timeout=2, wayvnc_side=None):
        def share(_path):
            proc = FakeShare()
            self.shares.append(proc)
            return proc
        return gate_module.Gate(
            self.screen, {'consent_timeout_seconds': timeout, 'max_session_minutes': 5}, 'thinclient-a1b2c3',
            whois_fn=lambda ip: {'node': 'admin-laptop', 'user': 'admin@example.com', 'address': ip, 'tags': []},
            share_fn=share, record_fn=lambda e: gate_module.record(e, self.log),
            connect_fn=lambda _path: wayvnc_side, desk_fn=lambda: self.desks.append('desk'),
            ask_fn=lambda _viewer: 'allowed')   # P198: on the owner's list (tests/test_thinclient_support_viewers.py)

    def entries(self):
        with open(self.log, encoding='utf-8') as handle:
            return [json.loads(line) for line in handle]

    def test_accept_shares_the_screen_until_end_now(self):
        person = self.person(answer='accept', end_after=0.3)
        admin, admin_gate_end = socket.socketpair()
        wayvnc, wayvnc_gate_end = socket.socketpair()
        result = {}
        worker = threading.Thread(target=lambda: result.update(self.gate(wayvnc_side=wayvnc_gate_end)
                                                               .handle(admin_gate_end, '100.100.0.9')))
        worker.start()
        admin.sendall(b'RFB 003.008\n')
        wayvnc.settimeout(2)
        self.assertEqual(wayvnc.recv(100), b'RFB 003.008\n', 'bytes reach the screen share only after consent')
        worker.join(5)
        self.assertEqual(result['answer'], 'session over (ended)')
        self.assertTrue(self.shares[0].terminated, 'the share stops when the session ends')
        for _ in range(40):   # the person's side reads the last message on its own thread
            if 'ended' in [m['type'] for m in person.seen]:
                break
            time.sleep(0.05)
        types = [m['type'] for m in person.seen]
        self.assertEqual(types[:2], ['request', 'active'])
        self.assertIn('ended', types)
        request = person.seen[0]
        self.assertIn('admin-laptop', request['who'])
        self.assertEqual(request['device'], 'thinclient-a1b2c3')
        self.assertEqual([e['answer'] for e in self.entries()], ['accept', 'session over (ended)'])

    def test_decline_refuses_and_never_starts_the_share(self):
        self.person(answer='decline')
        admin, admin_gate_end = socket.socketpair()
        entry = self.gate().handle(admin_gate_end, '100.100.0.9')
        self.assertEqual(entry['answer'], 'decline')
        self.assertEqual(self.shares, [])
        self.assertEqual(self.desks, ['desk'], 'P219: the Desk comes to the front before the prompt')
        admin.settimeout(2)
        self.assertEqual(admin.recv(10), b'', 'the connection is closed')

    def test_no_answer_within_the_timeout_is_refused(self):
        person = self.person(answer=None)
        _admin, admin_gate_end = socket.socketpair()
        entry = self.gate(timeout=0.3).handle(admin_gate_end, '100.100.0.9')
        self.assertEqual(entry['answer'], 'timeout')
        self.assertEqual(self.shares, [])
        time.sleep(0.1)
        self.assertIn('withdrawn', [m['type'] for m in person.seen], 'the prompt is taken away again')

    def test_nobody_at_the_screen_is_refused(self):
        _admin, admin_gate_end = socket.socketpair()
        entry = self.gate().handle(admin_gate_end, '100.100.0.9')
        self.assertEqual(entry['answer'], 'nobody')
        self.assertEqual(self.shares, [])
        self.assertEqual(self.desks, [], 'nobody to show the Desk to')

    def test_a_second_request_while_one_runs_is_refused(self):
        self.person(answer=None)
        g = self.gate(timeout=1)
        _a, first = socket.socketpair()
        worker = threading.Thread(target=g.handle, args=(first, '100.100.0.9'))
        worker.start()
        time.sleep(0.1)
        _b, second = socket.socketpair()
        self.assertEqual(g.handle(second, '100.100.0.10')['answer'], 'refused: busy')
        worker.join(3)

    def test_every_request_and_answer_is_logged(self):
        self.person(answer='decline')
        _admin, admin_gate_end = socket.socketpair()
        self.gate().handle(admin_gate_end, '100.100.0.9')
        entry = self.entries()[0]
        self.assertEqual({k: entry[k] for k in ('node', 'user', 'address', 'device', 'answer')},
                         {'node': 'admin-laptop', 'user': 'admin@example.com', 'address': '100.100.0.9',
                          'device': 'thinclient-a1b2c3', 'answer': 'decline'})
        self.assertRegex(entry['time'], r'^\d{4}-\d{2}-\d{2}T')

    def test_the_timeout_setting_stays_within_its_range(self):
        path = os.path.join(self.tmp.name, 'support.json')
        for value, expected in ((45, 45), (5, 30), (500, 30), (True, 30), ('x', 30)):
            Path(path).write_text(json.dumps({'consent_timeout_seconds': value}), encoding='utf-8')
            self.assertEqual(gate_module.support_settings(path)['consent_timeout_seconds'], expected, value)

    def test_only_a_real_click_answers_and_only_our_extension_reaches_the_gate(self):
        content = (EXTENSION / 'content.js').read_text(encoding='utf-8')
        self.assertIn("button('yes', 'Allow', () => answer('accept')), button('no', 'Decline',", content)   # owner, 24 December 2026
        self.assertIn('Nothing is shown unless you allow it. You can end it at any time.', content)   # owner, 25 December 2026
        self.assertNotIn('unless you accept', content)
        self.assertIn('e.isTrusted', content)
        self.assertIn("attachShadow({mode: 'closed'})", content)
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        self.assertIn('key', manifest)
        host = json.loads((EXTENSION.parent / 'in.unformat.thinclient_consent.json').read_text(encoding='utf-8'))
        import base64
        import hashlib
        der = base64.b64decode(manifest['key'])
        ident = ''.join(chr(ord('a') + int(c, 16)) for c in hashlib.sha256(der).hexdigest()[:32])
        self.assertEqual(host['allowed_origins'], [f'chrome-extension://{ident}/'])


# Runs the consent extension's background.js with a fake chrome API: one window event, the windows Chromium lists
# then, and which windows the script removes. The window shapes are those Chromium 156 reported on the test VM.
WINDOW_HARNESS = r"""
const fs = require('fs'); const vm = require('vm');
const [script, caseJson] = process.argv.slice(1);
const c = JSON.parse(caseJson);
const removed = []; let created = null; let calls = 0;
const ev = () => ({addListener: () => {}});
const chrome = {
  runtime: {connectNative: () => ({onMessage: ev(), onDisconnect: ev(), postMessage: () => {}}), onMessage: ev(),
            getURL: (x) => x, id: 'x', lastError: undefined},
  tabs: {query: () => {}, sendMessage: () => {}, update: () => {}, onCreated: ev(), onUpdated: ev(), onRemoved: ev()},
  webNavigation: {onErrorOccurred: ev(), onCommitted: ev()},
  webRequest: {onCompleted: ev()},
  windows: {onCreated: {addListener: (f) => { created = f; }},
            getAll: (opts, cb) => { calls += 1; cb(calls === 1 && c.first ? c.first : c.all); },
            remove: (id, cb) => { removed.push(id); if (cb) cb(); }},
};
const sandbox = {chrome, fetch: () => Promise.reject(new Error('no')), setTimeout: (f) => f(), setInterval: () => 0, Map, Date, console};
vm.runInNewContext(fs.readFileSync(script, 'utf-8'), sandbox);
created(c.event);
setImmediate(() => process.stdout.write(JSON.stringify({removed, listed: calls})));
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class KeyboardWindows(unittest.TestCase):
    """P194 (owner, 11 December 2026: "block it"): a second ordinary window opened from the keyboard (Ctrl+N) is
    closed; the Desk's own windows (window.open popups, links) and the kiosk's first window stay."""

    KIOSK = {'id': 1, 'type': 'normal', 'tabs': [{'id': 10}]}

    def run_case(self, **case):
        out = subprocess.run(['node', '-e', WINDOW_HARNESS, str(EXTENSION / 'background.js'), json.dumps(case)],
                             capture_output=True, text=True, check=True, timeout=30).stdout
        return json.loads(out)

    def test_ctrl_n_window_is_closed(self):
        new = {'id': 2, 'type': 'normal', 'tabs': [{'id': 20, 'pendingUrl': 'chrome://newtab/'}]}
        self.assertEqual(self.run_case(event=new, all=[self.KIOSK, new])['removed'], [2])

    def test_the_desks_popup_and_sign_in_windows_stay(self):
        popup = {'id': 3, 'type': 'popup', 'tabs': [{'id': 30, 'openerTabId': 10}]}
        self.assertEqual(self.run_case(event=popup, all=[self.KIOSK, popup])['removed'], [])

    def test_a_normal_window_a_page_opened_stays(self):
        opened = {'id': 4, 'type': 'normal', 'tabs': [{'id': 40, 'openerTabId': 10}]}
        self.assertEqual(self.run_case(event=opened, all=[self.KIOSK, opened])['removed'], [])

    def test_the_kiosks_own_first_window_stays(self):
        self.assertEqual(self.run_case(event=self.KIOSK, all=[self.KIOSK])['removed'], [])

    def test_a_window_whose_tabs_are_not_listed_yet_is_looked_at_again(self):
        early = {'id': 5, 'type': 'normal', 'tabs': []}
        later = {'id': 5, 'type': 'normal', 'tabs': [{'id': 50}]}
        result = self.run_case(event=early, first=[self.KIOSK, early], all=[self.KIOSK, later])
        self.assertEqual(result['removed'], [5])
        self.assertEqual(result['listed'], 2)
        popup_later = {'id': 6, 'type': 'normal', 'tabs': [{'id': 60, 'openerTabId': 10}]}
        self.assertEqual(self.run_case(event={'id': 6, 'type': 'normal', 'tabs': []},
                                       first=[self.KIOSK, {'id': 6, 'type': 'normal', 'tabs': []}],
                                       all=[self.KIOSK, popup_later])['removed'], [])

    def test_the_hidden_window_sway_shows_for_ctrl_n_is_closed(self):
        # Under sway (Chromium 156, test container, 11 December 2026) Ctrl+N made a second Chromium view of 0x0 that is
        # not visible, behind the Desk; Chromium reported it as a "normal" window whose tab was not listed yet. The rule
        # looks again and closes it, whatever its size or state.
        hidden = {'id': 7, 'type': 'normal', 'state': 'normal', 'width': 0, 'height': 0, 'tabs': []}
        listed = dict(hidden, tabs=[{'id': 70, 'pendingUrl': 'chrome://newtab/'}])
        result = self.run_case(event=hidden, first=[self.KIOSK, hidden], all=[self.KIOSK, listed])
        self.assertEqual(result['removed'], [7])
        minimized = {'id': 8, 'type': 'normal', 'state': 'minimized', 'tabs': [{'id': 80}]}
        self.assertEqual(self.run_case(event=minimized, all=[self.KIOSK, minimized])['removed'], [8])

    def test_only_the_permissions_we_use(self):
        # P252 added webRequest, to see the sign-in gateway's 400; it may watch that one address only.
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(sorted(manifest['permissions']), ['nativeMessaging', 'tabs', 'webNavigation', 'webRequest'])
        self.assertEqual(manifest['host_permissions'], ['https://*/outpost.goauthentik.io/callback*'])


# Runs background.js with a fake chrome API whose desk.json names the Desk, feeds it webRequest completions, and
# reports which tabs were sent where (P252).
CALLBACK_HARNESS = r"""
const fs = require('fs'); const vm = require('vm');
const [script, caseJson] = process.argv.slice(1);
const c = JSON.parse(caseJson);
const updates = []; let completed = null; let filter = null; let clock = 0;
const ev = () => ({addListener: () => {}});
const chrome = {
  runtime: {connectNative: () => ({onMessage: ev(), onDisconnect: ev(), postMessage: () => {}}), onMessage: ev(),
            getURL: (x) => x, id: 'x', lastError: undefined},
  tabs: {query: () => {}, sendMessage: () => {}, update: (id, props, cb) => { updates.push([id, props.url]); if (cb) cb(); },
         onCreated: ev(), onUpdated: ev(), onRemoved: ev()},
  webNavigation: {onErrorOccurred: ev(), onCommitted: ev()},
  webRequest: {onCompleted: {addListener: (f, flt) => { completed = f; filter = flt; }}},
  windows: {onCreated: ev(), getAll: () => {}, remove: () => {}},
};
const desk = c.desk === null ? Promise.reject(new Error('none')) : Promise.resolve({json: () => ({desk: c.desk})});
const FakeDate = {now: () => clock};
const sandbox = {chrome, fetch: () => desk, setTimeout: (f) => f(), setInterval: () => 0, Map, Date: FakeDate, URL, console};
vm.runInNewContext(fs.readFileSync(script, 'utf-8'), sandbox);
(async () => {
  for (const e of c.events) { clock = e.at || 0; completed(e); await new Promise((r) => setImmediate(r)); }
  process.stdout.write(JSON.stringify({updates, filter}));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class SignInCallback(unittest.TestCase):
    """P252 (owner, 14 December 2026): a top-level load of the sign-in gateway's return address that ends in 400 (the
    sign-in waited longer than the gateway's cookie lives) sends the tab to the Desk, at most three times a minute."""

    DESK = 'https://desk.example.com/app?thinclient=1'
    CALLBACK = 'https://desk.example.com/outpost.goauthentik.io/callback?X-authentik-auth-callback=true&code=c&state=s'

    def run_case(self, events, desk=DESK):
        out = subprocess.run(['node', '-e', CALLBACK_HARNESS, str(EXTENSION / 'background.js'),
                              json.dumps({'events': events, 'desk': desk})],
                             capture_output=True, text=True, check=True, timeout=30).stdout
        return json.loads(out)

    def event(self, **kw):
        e = {'tabId': 7, 'frameId': 0, 'type': 'main_frame', 'statusCode': 400, 'url': self.CALLBACK, 'at': 0}
        e.update(kw)
        return e

    def test_a_400_on_the_callback_goes_to_the_desk(self):
        out = self.run_case([self.event()])
        self.assertEqual(out['updates'], [[7, self.DESK]])
        self.assertEqual(out['filter'], {'urls': ['https://*/outpost.goauthentik.io/callback*'], 'types': ['main_frame']})

    def test_anything_else_is_left_alone(self):
        events = [self.event(statusCode=200), self.event(statusCode=302), self.event(statusCode=500),
                  self.event(frameId=3), self.event(type='sub_frame'), self.event(tabId=-1),
                  self.event(url='https://desk.example.com/outpost.goauthentik.io/start?rd=/app'),
                  self.event(url='https://desk.example.com/outpost.goauthentik.io/callbackx'),
                  self.event(url='http://desk.example.com/outpost.goauthentik.io/callback'),
                  self.event(url='not a url')]
        self.assertEqual(self.run_case(events)['updates'], [])

    def test_three_a_minute_per_tab_then_the_page_stays(self):
        events = [self.event(at=t) for t in (0, 1000, 2000, 3000)] + [self.event(tabId=8, at=3500),
                                                                       self.event(at=61500)]
        self.assertEqual(self.run_case(events)['updates'], [[7, self.DESK]] * 3 + [[8, self.DESK], [7, self.DESK]])

    def test_without_a_desk_nothing_happens(self):
        self.assertEqual(self.run_case([self.event()], desk=None)['updates'], [])



# Runs signin-reload.js in a fake page: its path, how it was opened (navigate or reload), its session storage kept
# between loads, and the events that happen on it; reports how many times it reloaded and, per load, the text and the
# button the page showed (none: null). "press": the shown button is pressed after the load's events.
RELOAD_HARNESS = r"""
const fs = require('fs'); const vm = require('vm');
const [script, caseJson] = process.argv.slice(1);
const c = JSON.parse(caseJson);
const store = new Map(); let reloads = 0; const shown = [];
const sessionStorage = {getItem: (k) => store.has(k) ? store.get(k) : null, setItem: (k, v) => store.set(k, String(v)),
                        removeItem: (k) => store.delete(k)};
const element = (tag) => {
  const el = {tagName: tag.toUpperCase(), style: {}, children: [], listeners: {}, attrs: {}, textContent: '',
              setAttribute: (k, v) => { el.attrs[k] = v; }, appendChild: (x) => { el.children.push(x); return x; },
              addEventListener: (t, f) => { el.listeners[t] = f; }, focus: () => {}};
  return el;
};
for (const load of c.loads) {
  const listeners = {};
  const window = {addEventListener: (t, f) => { (listeners[t] = listeners[t] || []).push(f); }};
  const location = {pathname: load.path, origin: 'https://sso.example.com', href: 'https://sso.example.com' + load.path,
                    reload: () => { reloads += 1; }};
  const performance = {getEntriesByType: () => [{type: load.how}]};
  const body = element('body');
  const document = {body, documentElement: element('html'), readyState: 'complete',
                    createElement: element, addEventListener: () => {}};
  vm.runInNewContext(fs.readFileSync(script, 'utf-8'), {window, location, performance, sessionStorage, document, URL,
                                                       String, Date});
  for (const e of load.events) {
    const event = e.kind === 'rejection' ? {reason: {message: e.text}}
      : e.kind === 'element' ? {target: {tagName: e.tag, src: e.url, href: e.url, rel: e.rel || ''}}
      : {target: window, message: e.text, error: null};
    (listeners[e.kind === 'rejection' ? 'unhandledrejection' : 'error'] || []).forEach((f) => f(event));
  }
  const boxes = body.children.filter((x) => x.id === 'thinclient-signin-failed');
  if (boxes.length) {
    const [line, button] = boxes[0].children;
    shown.push({count: boxes.length, text: line.textContent, button: button.textContent});
    if (load.press) button.listeners.click();
  } else {
    shown.push(null);
  }
}
process.stdout.write(JSON.stringify({reloads, shown}));
"""
FAILED_CHUNK = ('Failed to fetch dynamically imported module: '
                'https://sso.example.com/static/dist/flow/stages/identification/chunks/T5XTAIMO.js')


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class SignInReload(unittest.TestCase):
    """Owner, 21 December 2026: the sign-in page reloads itself once when a part fails to load, silently; owner,
    22 December 2026 (Table 8): when it fails again, the agreed text and a "Try again" button."""
    SCRIPT = EXTENSION / 'signin-reload.js'
    FLOW = '/if/flow/default-authentication-flow/'

    NOT_LOADED = {'count': 1, 'text': 'The sign-in page did not load. Check the network, then press Try again.',
                  'button': 'Try again'}

    def run_loads(self, loads):
        out = subprocess.run(['node', '-e', RELOAD_HARNESS, str(self.SCRIPT), json.dumps({'loads': loads})],
                             capture_output=True, text=True, check=True, timeout=30).stdout
        return json.loads(out)

    def reloads(self, loads):
        return self.run_loads(loads)['reloads']

    def load(self, how='navigate', path=FLOW, events=(), press=False):
        return {'path': path, 'how': how, 'events': list(events), 'press': press}

    def test_a_part_that_fails_reloads_the_page_once(self):
        fail = {'kind': 'rejection', 'text': FAILED_CHUNK}
        self.assertEqual(self.reloads([self.load(events=[fail])]), 1)
        # the reload fails again: no second silent reload
        self.assertEqual(self.reloads([self.load(events=[fail]), self.load('reload', events=[fail])]), 1)
        # a new sign-in later (opened afresh) has its own one reload
        self.assertEqual(self.reloads([self.load(events=[fail]), self.load('reload', events=[fail]),
                                       self.load(events=[fail])]), 2)

    def test_the_first_failure_shows_nothing_the_second_shows_the_agreed_text(self):
        fail = {'kind': 'rejection', 'text': FAILED_CHUNK}
        out = self.run_loads([self.load(events=[fail]), self.load('reload', events=[fail, fail])])
        self.assertEqual(out['shown'], [None, self.NOT_LOADED], 'silent first; the text once, however many failures')
        self.assertEqual(out['reloads'], 1)

    def test_try_again_loads_the_page_again_and_a_new_failure_shows_the_text_again(self):
        fail = {'kind': 'rejection', 'text': FAILED_CHUNK}
        out = self.run_loads([self.load(events=[fail]), self.load('reload', events=[fail], press=True),
                              self.load('reload', events=[fail], press=True), self.load('reload')])
        self.assertEqual(out['reloads'], 3, 'the silent reload, then one per press of Try again')
        self.assertEqual(out['shown'], [None, self.NOT_LOADED, self.NOT_LOADED, None], 'a page that loads shows nothing')

    def test_a_page_that_loads_shows_nothing(self):
        self.assertEqual(self.run_loads([self.load(), self.load('reload')])['shown'], [None, None])

    def test_a_script_or_style_of_the_page_that_fails_counts_too(self):
        script = {'kind': 'element', 'tag': 'SCRIPT', 'url': 'https://sso.example.com/static/dist/flow/FlowInterface.js'}
        style = {'kind': 'element', 'tag': 'LINK', 'rel': 'stylesheet', 'url': '/static/dist/custom.css'}
        uncaught = {'kind': 'error', 'text': 'Uncaught TypeError: ' + FAILED_CHUNK}
        for event in (script, style, uncaught):
            self.assertEqual(self.reloads([self.load(events=[event])]), 1, event)

    def test_anything_else_is_left_alone(self):
        other_site = {'kind': 'element', 'tag': 'SCRIPT', 'url': 'https://cdn.example.org/x.js'}
        image = {'kind': 'element', 'tag': 'IMG', 'url': 'https://sso.example.com/logo.png'}
        other_error = {'kind': 'rejection', 'text': 'TypeError: x is undefined'}
        self.assertEqual(self.reloads([self.load(events=[other_site, image, other_error])]), 0)
        self.assertEqual(self.reloads([self.load(path='/app/home', events=[{'kind': 'rejection', 'text': FAILED_CHUNK}])]),
                         0, 'only the sign-in service\'s flow pages')

    def test_registered_in_the_top_frame_in_the_pages_world(self):
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        entry = [c for c in manifest['content_scripts'] if 'signin-reload.js' in c['js']]
        self.assertEqual(entry, [{'matches': ['<all_urls>'], 'js': ['signin-reload.js'], 'run_at': 'document_start',
                                  'all_frames': False, 'world': 'MAIN'}])

# P198: no-reload.js in a fake frame: which key presses it cancels (capture phase only).
NO_RELOAD_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const listeners = [];
const window = {addEventListener: (type, f, capture) => { if (type === 'keydown') listeners.push([f, capture]); }};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), {window});
const press = (o) => { const e = Object.assign({ctrlKey: false, altKey: false, shiftKey: false, metaKey: false, code: '',
  cancelled: false, preventDefault() { this.cancelled = true; }}, o); listeners.forEach(([f]) => f(e)); return e.cancelled; };
const keys = JSON.parse(process.argv[2]);
console.log(JSON.stringify({capture: listeners.map(([, c]) => c), cancelled: keys.map(press)}));
"""

# P198: desk-link.js in a fake Desk page. "steps": what happens, in order; reports what the script posted to the page
# and what it answered the background.
DESK_LINK_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, caseJson] = process.argv.slice(1);
const c = JSON.parse(caseJson);
const ORIGIN = 'https://desk.example.com';
const posted = [], replies = [], pageListeners = [], extListeners = [];
const window = {addEventListener: (t, f) => { if (t === 'message') pageListeners.push(f); },
                postMessage: (data, target) => posted.push([data, target])};
const chrome = {runtime: {id: 'x', lastError: undefined,
  sendMessage: (m, cb) => { if (m.type === 'is-desk') setImmediate(() => cb(c.isDesk ? {desk: true, origin: ORIGIN} : null)); },
  onMessage: {addListener: (f) => extListeners.push(f)}}};
vm.runInNewContext(fs.readFileSync(script, 'utf8'), {window, chrome, location: {origin: ORIGIN}, setTimeout, clearTimeout});
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  await wait(5);
  for (const s of c.steps) {
    if (s.page) pageListeners.forEach((f) => f({source: s.other ? {} : window, origin: s.origin || ORIGIN, data: s.page}));
    if (s.ask) extListeners.forEach((f) => f(s.ask, {id: s.from || 'x'}, (r) => replies.push(r)));
    await wait(s.wait || 5);
  }
  console.log(JSON.stringify({posted, replies}));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class DeskWindowScripts(unittest.TestCase):
    """P198 (owner, 25 December 2026): F5, Ctrl+R, Ctrl+F5 and Ctrl+Shift+R do nothing in every frame of the Desk window;
    links to our own pages open in the running Desk; the Desk is told when a page was not allowed."""

    def node(self, harness, *args):
        out = subprocess.run(['node', '-e', harness, *args], capture_output=True, text=True, check=True, timeout=30)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_the_reload_keys_do_nothing_and_every_other_key_is_left_alone(self):
        keys = [{'key': 'F5', 'code': 'F5'}, {'key': 'r', 'code': 'KeyR', 'ctrlKey': True},
                {'key': 'F5', 'code': 'F5', 'ctrlKey': True}, {'key': 'R', 'code': 'KeyR', 'ctrlKey': True, 'shiftKey': True},
                {'key': 'F5', 'code': 'F5', 'shiftKey': True}, {'key': 'R', 'code': 'KeyR', 'ctrlKey': True},
                # left alone: typing r, Alt+R, Escape (print preview's Cancel key), Ctrl+P, Ctrl+T, F4, Ctrl+Alt+R
                {'key': 'r', 'code': 'KeyR'}, {'key': 'r', 'code': 'KeyR', 'altKey': True},
                {'key': 'Escape', 'code': 'Escape'}, {'key': 'p', 'code': 'KeyP', 'ctrlKey': True},
                {'key': 't', 'code': 'KeyT', 'ctrlKey': True}, {'key': 'F4', 'code': 'F4'},
                {'key': 'r', 'code': 'KeyR', 'ctrlKey': True, 'altKey': True}]
        out = self.node(NO_RELOAD_HARNESS, str(EXTENSION / 'no-reload.js'), json.dumps(keys))
        self.assertEqual(out['capture'], [True])
        self.assertEqual(out['cancelled'], [True] * 6 + [False] * 7)

    def test_registered_in_every_frame_of_the_kiosk_browser_only(self):
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        [entry] = [cs for cs in manifest['content_scripts'] if 'no-reload.js' in cs['js']]
        self.assertEqual(entry, {'matches': ['<all_urls>'], 'js': ['no-reload.js'], 'run_at': 'document_start',
                                 'all_frames': True, 'match_origin_as_fallback': True})
        [entry] = [cs for cs in manifest['content_scripts'] if 'desk-link.js' in cs['js']]
        self.assertEqual(entry, {'matches': ['<all_urls>'], 'js': ['desk-link.js'], 'run_at': 'document_start',
                                 'all_frames': False})

    def run_link(self, steps, is_desk=True):
        return self.node(DESK_LINK_HARNESS, str(EXTENSION / 'desk-link.js'),
                         json.dumps({'steps': steps, 'isDesk': is_desk}))

    HELLO = {'page': {'source': 'desk', 'type': 'hello', 'can': ['open-link', 'blocked']}}
    ORIGIN = 'https://desk.example.com'

    def ask(self, kind, **kw):
        return {'ask': dict({'type': kind, 'origin': self.ORIGIN}, **kw)}

    def test_hello_both_ways_only_in_the_desk(self):
        out = self.run_link([])
        self.assertEqual(out['posted'], [[{'source': 'thinclient', 'type': 'hello'}, self.ORIGIN]])
        self.assertEqual(self.run_link([], is_desk=False)['posted'], [])

    def test_open_link_when_the_desk_can_and_its_answer(self):
        path = '/desk/sales-invoice/X?a=1'
        out = self.run_link([self.HELLO, self.ask('desk-open-link', path=path),
                             {'page': {'source': 'desk', 'type': 'open-link', 'ok': True}}])
        self.assertEqual(out['posted'][1:], [[{'source': 'thinclient', 'type': 'open-link', 'path': path}, self.ORIGIN]])
        self.assertEqual(out['replies'], [{'ok': True, 'answered': True}])
        out = self.run_link([self.HELLO, self.ask('desk-open-link', path=path),
                             {'page': {'source': 'desk', 'type': 'open-link', 'ok': False}}])
        self.assertEqual(out['replies'], [{'ok': False, 'answered': True}])
        # no answer within the wait: not opened (the background loads it the old way)
        out = self.run_link([self.HELLO, dict(self.ask('desk-open-link', path=path), wait=2300)])
        self.assertEqual(out['replies'], [{'ok': False, 'answered': False}])

    def test_open_link_to_another_of_our_sites_passes_site_on(self):
        # CONTRACT section 10
        out = self.run_link([self.HELLO, self.ask('desk-open-link', site='https://files.example.com', path='/f/123'),
                             {'page': {'source': 'desk', 'type': 'open-link', 'ok': False}}])
        self.assertEqual(out['posted'][1:], [[{'source': 'thinclient', 'type': 'open-link', 'site': 'https://files.example.com',
                                               'path': '/f/123'}, self.ORIGIN]])
        self.assertEqual(out['replies'], [{'ok': False, 'answered': True}])
        for site, path in (('https://files.example.com/x', '/f'), ('http://files.example.com', '/f'),
                           ('https://files.example.com', '//evil.example/f'), (7, '/f')):
            with self.subTest(site=site, path=path):
                out = self.run_link([self.HELLO, self.ask('desk-open-link', site=site, path=path)])
                self.assertEqual((out['posted'][1:], out['replies']), ([], [{'ok': False, 'answered': False}]))

    def test_without_open_link_in_can_nothing_is_posted(self):
        for hello in ([], [{'page': {'source': 'desk', 'type': 'hello', 'can': ['blocked']}}],
                      [dict(self.HELLO, origin='https://evil.example')], [dict(self.HELLO, other=True)],
                      [{'page': {'source': 'page', 'type': 'hello', 'can': ['open-link']}}]):
            with self.subTest(hello=hello):
                out = self.run_link(hello + [self.ask('desk-open-link', path='/desk/x')])
                self.assertEqual(out['posted'][1:], [])
                self.assertEqual(out['replies'], [{'ok': False, 'answered': False}])

    def test_blocked_only_when_the_desk_announced_it_and_without_an_address(self):
        out = self.run_link([self.HELLO, self.ask('desk-blocked')])
        self.assertEqual(out['posted'][1:], [[{'source': 'thinclient', 'type': 'blocked'}, self.ORIGIN]])
        self.assertEqual(out['replies'], [{'told': True}])
        out = self.run_link([{'page': {'source': 'desk', 'type': 'hello', 'can': ['open-link']}}, self.ask('desk-blocked')])
        self.assertEqual((out['posted'][1:], out['replies']), ([], [{'told': False}]))

    def test_only_our_background_and_only_for_the_desks_origin(self):
        out = self.run_link([self.HELLO, {'ask': {'type': 'desk-blocked', 'origin': 'https://other.example'}},
                             dict(self.ask('desk-blocked'), **{'from': 'another-extension'})])
        self.assertEqual((out['posted'][1:], out['replies']), ([], []))


class ViewOnly(unittest.TestCase):
    """Owner, 21 December 2026: "only the screen is shared. remote admin can't operate or execute any commands in the
    remote session. thats the baseline". The share is started with wayvnc's input disabled, on the thin client itself,
    so it does not depend on the viewer. (A real session where the viewer types and clicks is the image test.)"""

    def test_wayvnc_is_started_with_input_disabled(self):
        script = (ROOT / 'integrations/thinclient/rootfs/usr/local/sbin/thinclient-vnc').read_text(encoding='utf-8')
        starts = [line.strip() for line in script.splitlines() if 'wayvnc' in line and not line.lstrip().startswith('#')
                  and 'echo' not in line]
        self.assertEqual(starts, ['exec /usr/bin/wayvnc --disable-input --unix-socket "$sock_path"'])

if __name__ == '__main__':
    unittest.main()
