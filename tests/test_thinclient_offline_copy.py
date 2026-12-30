"""The last copy without a connection on the thin client (P198; owner, 29 December 2026: "whatever is done at one place,
also changes in the other. make it this way always"): the Windows client's "last copy" (its CONTRACT section 5) with the
same texts, limits and clearing. The consent host's clock and its "can" word, the setting, the policy and the files are
run for real; the extension's scripts run in node (on GitHub; skipped where node is missing) with Chromium's API faked
and a clock the test moves. Written with AI assistance (Claude)."""
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations/thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
EXTENSION = RFS / 'usr/share/thinclient/consent-extension'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
os.environ.setdefault('TC_WEB_NEVER', str(ROOT / 'tests/fixtures/thinclient_web_never.json'))
import tcsettings  # noqa: E402
import thinclient as tc  # noqa: E402

# The Windows client's agreed texts (its pages/offline.html; screen table agreed 24 December 2026), word for word.
TEXTS = {'none': 'No connection. Trying again by itself.',
         'inbox': 'No connection. This is the last copy. Deciding needs a connection.',
         'tasks': 'No connection. This is the last copy. Changing a task needs a connection.'}
HOUR = 3600000


def load_host():
    path = RFS / 'usr/local/sbin/thinclient-consent-host'
    loader = importlib.machinery.SourceFileLoader('thinclient_consent_host_offline', str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Host(unittest.TestCase):
    host = load_host()

    def test_uptime_is_the_clock_since_the_start_with_sleep(self):
        self.assertEqual(self.host.uptime_answer(lambda: 1234.5678), {'type': 'uptime', 'ms': 1234567})
        for bad in (lambda: -1, lambda: True, lambda: 'x', lambda: float('nan'), lambda: 2 ** 41):
            self.assertEqual(self.host.uptime_answer(bad), {'type': 'uptime', 'ms': None})

        def fails():
            raise OSError('no such clock')
        self.assertEqual(self.host.uptime_answer(fails), {'type': 'uptime', 'ms': None})
        if hasattr(__import__('time'), 'CLOCK_BOOTTIME'):
            ms = self.host.uptime_answer()['ms']
            self.assertIsInstance(ms, int)
            self.assertGreaterEqual(ms, 0)
        source = (RFS / 'usr/local/sbin/thinclient-consent-host').read_text(encoding='utf-8')
        self.assertIn('time.CLOCK_BOOTTIME', source, 'never the wall clock, which can be set')
        self.assertRegex(source, r"msg\.get\('type'\) == 'uptime':.*\n\s+write_native\(out, uptime_answer\(\), lock\)")

    def test_the_desk_is_told_it_may_hand_over_the_copy(self):
        can = self.host.tc_info('boot=live')['can']
        self.assertIn('offline-1229', can)
        self.assertLessEqual(len(can), 16, 'the extension passes at most 16 words')
        self.assertTrue(all(re.fullmatch(r'[a-z0-9-]{1,32}', c) for c in can))

    def test_each_clearing_has_a_log_line_without_a_host(self):
        source = (EXTENSION / 'offline.js').read_text(encoding='utf-8')
        whys = ('left', 'other-person', 'nobody', 'support', 'old', 'no-clock')
        for why in whys:
            self.assertIn(f"'{why}'", source)
            line = self.host.link_line({'type': 'log', 'event': 'offline-copy-cleared-' + why, 'host': ''})
            self.assertTrue(line and line.startswith('link: the last copy was cleared: '), why)


class Settings(unittest.TestCase):
    def test_offline_hours_default_and_range(self):
        self.assertEqual(tcsettings.DEFAULTS['offline_hours'], 12)
        for good in (0, 1, 12):
            self.assertEqual(tcsettings.check({'offline_hours': good})['offline_hours'], good)
        for bad in (-1, 13, True, 1.5, '12', None):
            with self.assertRaises(Exception, msg=repr(bad)):
                tcsettings.check({'offline_hours': bad})

    def test_desk_json_carries_the_hours(self):
        s = tcsettings.check({'desk_url': 'https://desk.example.com/', 'offline_hours': 3})
        desk = json.loads(tcsettings.files(s)['usr/share/thinclient/consent-extension/desk.json'][0])
        self.assertEqual(desk['offline_hours'], 3)
        desk = json.loads(tcsettings.files(tcsettings.check({}))['usr/share/thinclient/consent-extension/desk.json'][0])
        self.assertEqual(desk, {'desk': '', 'own_hosts': [], 'offline_hours': 12, 'signin_hosts': []})

    def test_our_page_is_allowed_in_the_desk_window_only_with_the_extension(self):
        s = tcsettings.check({'desk_url': 'https://desk.example.com/'})
        page = 'chrome-extension://' + tcsettings.CONSENT_EXTENSION_ID + '/offline.html'
        self.assertEqual(tcsettings.OFFLINE_PAGE, page)
        self.assertIn(page, tcsettings.chromium_policy(s)['URLAllowlist'])
        self.assertNotIn(page, tcsettings.chromium_policy(s, consent=False)['URLAllowlist'])
        self.assertNotIn('chrome-extension://' + tcsettings.CONSENT_EXTENSION_ID,
                         tcsettings.chromium_policy(s)['URLAllowlist'], 'only that one page, not the whole extension')

    def test_a_sign_in_host_must_open_in_the_desk_window(self):
        # review of c75a75446: a step of the sign-out there must not be refused (ERR_BLOCKED_BY_ADMINISTRATOR); review
        # of eb20f82a6: the render and the signed file refuse it, a PC never does
        tn = {'signin_address': '100.64.0.5', 'signin_hosts': ['id.example.org']}
        bad = tcsettings.check({'desk_url': 'https://desk.example.com/', 'allowed_hosts': ['example.com'], 'tailnet': tn})
        self.assertEqual(tcsettings.signin_allowed_errors(bad),
                         ["tailnet.signin_hosts: 'id.example.org' does not open in the Desk window (not under the Desk's "
                          "host or allowed_hosts)"])
        for allowed in (['example.com', 'id.example.org'], ['example.com', '*.example.org']):
            ok = tcsettings.check({'desk_url': 'https://desk.example.com/', 'allowed_hosts': allowed, 'tailnet': tn})
            self.assertEqual(tcsettings.signin_allowed_errors(ok), [], allowed)
        # without allowed_hosts the Desk's domain counts, as check fills it in
        self.assertEqual(tcsettings.signin_allowed_errors(tcsettings.check({'desk_url': 'https://desk.example.org/',
                                                                          'tailnet': tn})), [])
        self.assertTrue(tcsettings.signin_allowed_errors(tcsettings.check({'desk_url': 'https://desk.example.com/',
                                                                         'tailnet': tn})))
        good = tcsettings.check({'desk_url': 'https://desk.example.com/', 'allowed_hosts': ['example.com', 'id.example.org'],
                                 'tailnet': tn})
        self.assertIn('id.example.org', tcsettings.chromium_policy(good)['URLAllowlist'])
        # the signed file is never made with it
        profile = {'desk_url': 'https://desk.example.com/', 'allowed_hosts': ['example.com'],
                   'tailnet': {'login_server': 'https://vpn.example.net', **tn}}
        with self.assertRaises(tc.ProfileError) as err:
            tc.settings_file(tc.merged(profile), 1)
        self.assertIn('does not open in the Desk window', str(err.exception))

    def test_a_pc_logs_it_and_applies_the_file(self):
        # review of eb20f82a6: thinclient-settings' load (also of the kept last good copy) never refuses for it
        loader = importlib.machinery.SourceFileLoader('thinclient_settings_offline',
                                                      str(RFS / 'usr/local/sbin/thinclient-settings'))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        service = importlib.util.module_from_spec(spec)
        loader.exec_module(service)
        s = tcsettings.check({'desk_url': 'https://desk.example.com/', 'allowed_hosts': ['example.com'],
                              'tailnet': {'signin_address': '100.64.0.5', 'signin_hosts': ['id.example.org']}})
        said = []
        with mock.patch.object(service.tcsettings, 'load_signed', return_value=s), \
                mock.patch.object(service.tcenrol, 'fill_settings'), mock.patch.object(service.tcenrol, 'runtime_info'), \
                mock.patch.object(service, 'log', side_effect=said.append):
            self.assertIs(service.load(b'{}', b'sig'), s)
        self.assertEqual(len(said), 1)
        self.assertIn("'id.example.org' does not open in the Desk window", said[0])
        self.assertIn('applied anyway', said[0])

    def test_left_out_of_the_signed_file_at_its_default(self):
        self.assertNotIn('offline_hours', tc.leave_out_defaults(tcsettings.check({})))
        self.assertEqual(tc.leave_out_defaults(tcsettings.check({'offline_hours': 6}))['offline_hours'], 6)

    def test_the_readme_lists_the_setting(self):
        readme = (MODULE / 'README.md').read_text(encoding='utf-8')
        self.assertRegex(readme, r'\| `offline_hours` \| `12` \| 0 to 12')


class Files(unittest.TestCase):
    def test_the_agreed_texts_word_for_word(self):
        view = (EXTENSION / 'offline-view.js').read_text(encoding='utf-8')
        for key, words in TEXTS.items():
            self.assertIn(f"{key}: '{words}'", view)
        # No screen text anywhere else in our new files: the page's title is the Windows client's page's
        for name in ('offline.js', 'desk-offline.js', 'offline-page.js'):
            source = (EXTENSION / name).read_text(encoding='utf-8')
            for words in TEXTS.values():
                self.assertNotIn(words, source, name)
        self.assertIn('<title>No connection</title>', (EXTENSION / 'offline.html').read_text(encoding='utf-8'))

    def test_memory_only(self):
        for path in EXTENSION.glob('*.js'):
            source = '\n'.join(line for line in path.read_text(encoding='utf-8').splitlines()
                                if not line.strip().startswith('//'))
            for word in ('storage.local', 'storage.sync', 'indexedDB', 'localStorage', 'caches.open'):
                self.assertNotIn(word, source, f'{path.name}: {word}')
        self.assertIn('chrome.storage.session', (EXTENSION / 'offline.js').read_text(encoding='utf-8'))

    def test_the_manifest_and_the_background(self):
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        self.assertIn('storage', manifest['permissions'])
        self.assertNotIn('unlimitedStorage', manifest['permissions'])
        entry = [c for c in manifest['content_scripts'] if 'desk-offline.js' in c['js']]
        self.assertEqual(len(entry), 1)
        self.assertEqual(entry[0]['js'], ['offline-view.js', 'desk-offline.js'])
        self.assertFalse(entry[0]['all_frames'])
        self.assertNotIn('web_accessible_resources', manifest, 'our page is opened by the extension, never by a site')
        background = (EXTENSION / 'background.js').read_text(encoding='utf-8')
        self.assertTrue(background.rstrip().endswith("if (typeof importScripts === 'function') importScripts('offline.js');"))
        self.assertIn("if (msg && typeof tcOffline === 'object' && tcOffline.fromHost(msg)) return;", background)
        page = (EXTENSION / 'offline.html').read_text(encoding='utf-8')
        self.assertIn('<script src="offline-view.js"></script>\n<script src="offline-page.js"></script>', page)

    def test_the_guide_and_the_decision_log(self):
        guide = (ROOT / 'docs/guides/thin-clients.md').read_text(encoding='utf-8')
        self.assertIn('## The last copy without a connection (P198; owner, 29 December 2026)', guide)
        for words in TEXTS.values():
            self.assertIn(f'"{words}"', guide)
        self.assertIn('### Thin clients: the last copy without a connection, as in the Windows client',
                      (ROOT / 'docs/decisions.md').read_text(encoding='utf-8'))


# ---------- the extension's scripts, in node ----------

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson, deskJson, storedJson, tabsJson] = process.argv.slice(2);
const DESK = 'https://desk.example.com/?thinclient=1', ORIGIN = 'https://desk.example.com';
const PAGE = 'chrome-extension://ext/offline.html';
const S = Object.assign({T: 1000, BOOT: 50000000, NET: true, CLOCK: true, SLOW: false, PAGE: null},
                       JSON.parse(process.env.TC_START || '{}'));   // as the worker starts
const timers = []; let tid = 0;
const listeners = {commit: [], error: [], removed: [], msg: []};
const out = {native: [], covers: [], runtime: [], updates: [], probes: [], pageProbes: [], notes: {}, storage: []};
const stored = JSON.parse(storedJson);
// The browser's tabs as the worker finds them when it starts (a worker that started again finds the Desk open).
const tabs = JSON.parse(tabsJson);
const settle = async () => { for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r)); };
const ctx = {
  console, URL, Promise, JSON, Object, Array, Number, Set, Map, Math, Error, TypeError, AbortController,
  performance: {now: () => S.T},
  setTimeout: (fn, ms) => { timers.push({at: S.T + ms, fn, every: 0, id: ++tid}); return tid; },
  setInterval: (fn, ms) => { timers.push({at: S.T + ms, fn, every: ms, id: ++tid}); return tid; },
  clearTimeout: (id) => { const i = timers.findIndex((t) => t.id === id); if (i >= 0) timers.splice(i, 1); },
  clearInterval: (id) => { const i = timers.findIndex((t) => t.id === id); if (i >= 0) timers.splice(i, 1); },
  fetch: (url, opts) => {
    if (url === 'chrome-extension://ext/desk.json') return Promise.resolve({json: () => Promise.resolve(JSON.parse(deskJson))});
    out.probes.push([url, opts.method, opts.mode, opts.credentials, opts.cache]);
    return S.NET ? Promise.resolve({type: 'opaque'}) : Promise.reject(new TypeError('Failed to fetch'));
  },
  desk: DESK, deskOrigin: ORIGIN, deskReady: Promise.resolve(), last: null,
  port: {postMessage: (m) => { out.native.push(m.type === 'log' ? m.event : m.type);
    const answer = () => ctx.__off.fromHost({type: 'uptime', ms: S.BOOT});
    if (m.type === 'uptime' && S.CLOCK) { if (S.SLOW) ctx.setTimeout(answer, 1000); else Promise.resolve().then(answer); } }},
  chrome: {
    runtime: {id: 'ext', lastError: undefined, getURL: (x) => 'chrome-extension://ext/' + x,
              onMessage: {addListener: (f) => listeners.msg.push(f)},
              sendMessage: (m, cb) => { out.runtime.push(m); if (cb) cb(); }},
    storage: {session: {
      set: (o) => { out.storage.push('set'); Object.assign(stored, JSON.parse(JSON.stringify(o))); return Promise.resolve(); },
      remove: (k) => { out.storage.push('remove'); delete stored[k]; return Promise.resolve(); },
      get: (k) => Promise.resolve(Object.fromEntries((Array.isArray(k) ? k : [k]).filter((x) => x in stored).map((x) => [x, stored[x]])))},
      get local() { throw new Error('storage.local used'); }},
    tabs: {get: (id, cb) => cb(tabs[id]),
           update: (id, p, cb) => { out.updates.push([id, p.url]); if (tabs[id]) tabs[id].url = p.url; if (cb) cb(); },
           sendMessage: (id, m, o, cb) => {
             if (m.type === 'offline-probe') { out.pageProbes.push([id, m.origin]); if (cb) cb(S.PAGE === null ? undefined : {up: S.PAGE}); return; }
             out.covers.push([id, m]); if (cb) cb(); },
           query: (q, cb) => cb(Object.values(tabs)), onRemoved: {addListener: (f) => listeners.removed.push(f)}},
    webNavigation: {onCommitted: {addListener: (f) => listeners.commit.push(f)},
                    onErrorOccurred: {addListener: (f) => listeners.error.push(f)}},
  },
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(script, 'utf-8') + '\n;globalThis.__off = tcOffline;', ctx);
const off = ctx.__off;
async function advance(ms) {
  const end = S.T + ms;
  for (;;) {
    timers.sort((a, b) => a.at - b.at);
    const t = timers[0];
    if (!t || t.at > end) break;
    S.T = t.at;
    if (t.every) t.at += t.every; else timers.shift();
    t.fn();
    await settle();
  }
  S.T = end;
  await settle();
}
const SENDER = {id: 'ext', tab: {id: 1}, origin: ORIGIN, url: DESK, frameId: 0};
async function page(m, s = {}) {
  const replies = [];
  for (const f of listeners.msg) f(m, Object.assign({}, SENDER, s), (r) => replies.push(r));
  await settle();
  return replies[0];
}
const commit = async (tabId, url) => {
  tabs[tabId] = Object.assign(tabs[tabId] || {id: tabId}, {url});
  listeners.commit.forEach((f) => f({tabId, frameId: 0, url}));
  await settle();
};
const fail = async (tabId, url, error) => { listeners.error.forEach((f) => f({tabId, frameId: 0, url, error})); await settle(); };
const keep = (inbox, tasks, user = 'a@example.com', s = {}) => page({type: 'offline-keep', inbox, tasks, user}, s);
const copy = () => stored['tc-offline-copy'] || null;
const hello = (s = {}) => page({type: 'offline-hello'}, s);
const cover = (tab = 1) => { const c = out.covers.filter((x) => x[0] === tab && x[1].type === 'offline-cover').pop(); return c ? c[1] : null; };
const setLast = (v) => { ctx.last = v; };
const session = () => stored;
const note = (k, v) => { out.notes[k] = JSON.parse(JSON.stringify(v === undefined ? null : v)); };
const close = (tab) => { delete tabs[String(tab)]; for (const f of listeners.removed) f(tab); };
const H = {S, out, session, off, advance, page, commit, fail, keep, copy, hello, cover, note, settle, setLast, close, DESK, ORIGIN, PAGE,
           HOUR: 3600000};
(async () => {
  await settle();
  for (const s of JSON.parse(stepsJson)) {
    await new (Object.getPrototypeOf(async () => {}).constructor)(...Object.keys(H), s)(...Object.values(H));
    await settle();
  }
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""

LINE = "[{title: 'Leave request', detail: 'Two days'}]"
# A blank tab the Desk opens in, and a print view the Desk opened (it has an opener: never the Desk).
TABS = {'1': {'id': 1, 'url': 'about:blank'},
        '5': {'id': 5, 'url': 'https://desk.example.com/printview', 'openerTabId': 1}}
SIGN_OUT = 'https://desk.example.com/api/method/erpnext_drive_integrations.portal.sso.finish_logout'
DESK_URL = 'https://desk.example.com/?thinclient=1'
SIGNIN = {'desk': '', 'offline_hours': 12, 'signin_hosts': ['signin.example.com']}
LOST = ["await commit(1, DESK)", f"await keep({LINE}, [])", 'S.NET = false', "await page({type: 'offline-hint'})",
        'await advance(5200)']
TASK = "[{title: 'Check the drawings'}]"


@unittest.skipUnless(shutil.which('node'), 'needs node')
class Background(unittest.TestCase):
    def run_steps(self, *steps, desk=None, stored=None, tabs=None, start=None):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'run.js'
            path.write_text(HARNESS, encoding='utf-8')
            done = subprocess.run(['node', str(path), str(EXTENSION / 'offline.js'), json.dumps(list(steps)),
                                   json.dumps(desk if desk is not None else {'desk': '', 'offline_hours': 12}),
                                   json.dumps(stored or {}), json.dumps(tabs if tabs is not None else TABS)],
                                  env=dict(os.environ, TC_START=json.dumps(start or {})), capture_output=True, text=True,
                                  encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout.strip().splitlines()[-1])

    def notes(self, *steps, **kw):
        return self.run_steps(*steps, **kw)['notes']

    def test_kept_with_the_person_and_the_clock_since_the_start(self):
        n = self.notes('await commit(1, DESK)', f'await keep({LINE}, {TASK})', "note('copy', copy())")
        self.assertEqual(n['copy'], {'inbox': [{'title': 'Leave request', 'detail': 'Two days'}],
                                     'tasks': [{'title': 'Check the drawings', 'detail': ''}],
                                     'user': 'a@example.com', 'at': 50000000})

    def test_only_the_desks_top_frame_and_only_good_lines(self):
        refused = [f"await keep({LINE}, [], 'a@example.com', {{frameId: 2}})",
                   f"await keep({LINE}, [], 'a@example.com', {{origin: 'https://files.example.com', url: 'https://files.example.com/'}})",
                   f"await keep({LINE}, [], 'a@example.com', {{origin: 'https://desk.example.com.evil.example', url: 'https://desk.example.com.evil.example/'}})",
                   f"await keep({LINE}, [], 'a@example.com', {{id: 'another'}})",
                   "await keep(Array.from({length: 51}, () => ({title: 'a'})), [])",
                   "await keep([{title: 'x'.repeat(201)}], [])",
                   "await keep([{title: 'a', detail: 'x'.repeat(201)}], [])",
                   "await keep([{detail: 'no title'}], [])",
                   "await keep([{title: 'a', detail: 5}], [])",
                   "await keep('nonsense', [])",
                   "await keep([null], [])"]
        for step in refused:
            self.assertIsNone(self.notes('await commit(1, DESK)', step, "note('copy', copy())")['copy'], step)
        n = self.notes('await commit(1, DESK)', "await keep(Array.from({length: 50}, () => ({title: '\u20ac'.repeat(200)})), [])",
                       "note('n', copy().inbox.length)")
        self.assertEqual(n['n'], 50)

    def test_two_empty_lists_and_nobody_keep_nothing(self):
        for step in ('await keep([], [])', f"await keep({LINE}, [], '')", f"await keep({LINE}, [], 'Guest')",
                     f"await keep({LINE}, [], 5)"):
            n = self.notes('await commit(1, DESK)', f'await keep({LINE}, [])', step, "note('copy', copy())")
            self.assertIsNone(n['copy'], step)

    def test_twelve_hours_with_sleep_and_a_clock_nobody_sets(self):
        kept = ['await commit(1, DESK)', f'await keep({LINE}, [])']
        self.assertIsNotNone(self.notes(*kept, 'S.BOOT += 12 * HOUR - 1', 'await advance(65000)', "note('c', copy())")['c'])
        self.assertIsNone(self.notes(*kept, 'S.BOOT += 12 * HOUR', 'await advance(65000)', "note('c', copy())")['c'])
        self.assertIsNone(self.notes(*kept, 'S.BOOT -= 1', 'await advance(65000)', "note('c', copy())")['c'], 'went back')
        self.assertIsNone(self.notes(*kept, 'S.CLOCK = false', 'await advance(65000)', "note('c', copy())")['c'],
                          'no clock: cleared')
        self.assertIsNone(self.notes('await commit(1, DESK)', 'S.CLOCK = false', f'await keep({LINE}, [])',
                                     'await advance(4000)', "note('c', copy())")['c'], 'no clock: nothing kept')
        out = self.run_steps(*kept, 'S.BOOT += 3 * HOUR', 'await advance(65000)', "note('c', copy())",
                             desk={'desk': '', 'offline_hours': 3})
        self.assertIsNone(out['notes']['c'])
        self.assertIn('offline-copy-cleared-old', out['native'])
        for hours in (0, 13, 'x'):
            self.assertIsNone(self.notes(*kept, "note('c', copy())", desk={'desk': '', 'offline_hours': hours})['c'], hours)
        self.assertIsNotNone(self.notes(*kept, "note('c', copy())", desk={'desk': ''})['c'], 'an older desk.json: 12')

    def test_cleared_at_the_sign_out_and_when_the_server_ends_the_session(self):
        kept = ['await commit(1, DESK)', f'await keep({LINE}, [])']
        for url in ('https://signin.example.com/if/flow/x/', 'https://desk.example.com/login', 'https://desk.example.com/login/x',
                    'https://www.example.org/'):
            self.assertIsNone(self.notes(*kept, f'await commit(1, {json.dumps(url)})', "note('c', copy())")['c'], url)
        for url in ('https://desk.example.com/?thinclient=1#open:/desk/todo', 'chrome-extension://ext/offline.html',
                    'chrome-error://chromewebdata/'):
            self.assertIsNotNone(self.notes(*kept, f'await commit(1, {json.dumps(url)})', "note('c', copy())")['c'], url)
        n = self.notes(*kept, "await commit(5, 'https://desk.example.com/printview')", "await commit(5, 'https://www.example.org/')",
                       "note('c', copy())")
        self.assertIsNotNone(n['c'], 'a window the Desk opened is not the Desk')

    def test_cleared_for_another_person_nobody_and_get_help(self):
        kept = ['await commit(1, DESK)', f'await keep({LINE}, [])']
        self.assertIsNotNone(self.notes(*kept, "await page({type: 'offline-user', user: 'a@example.com'})",
                                        "note('c', copy())")['c'])
        for user in ('b@example.com', '', 'Guest'):
            self.assertIsNone(self.notes(*kept, f"await page({{type: 'offline-user', user: {json.dumps(user)}}})",
                                         "note('c', copy())")['c'], user)
        n = self.notes(*kept, "note('mine', off.fromHost({type: 'active', who: 'h'}))", "note('c', copy())",
                       "note('uptime', off.fromHost({type: 'uptime', ms: 5}))")
        self.assertEqual((n['mine'], n['c'], n['uptime']), (False, None, True), 'the strip still shows; the copy goes')

    def test_the_cover_five_seconds_after_the_desk_stopped_answering(self):
        out = self.run_steps('await commit(1, DESK)', f'await keep({LINE}, {TASK})', 'S.NET = false',
                             "await page({type: 'offline-hint'})", 'await advance(4000)', "note('at4', cover() && cover().on)",
                             'await advance(1200)', "note('at5', cover())", 'S.NET = true', 'await advance(2000)',
                             "note('back', cover().on)", "note('hello', await hello())")
        n = out['notes']
        self.assertFalse(n['at4'])
        self.assertEqual(n['at5'], {'type': 'offline-cover', 'origin': 'https://desk.example.com', 'on': True,
                                    'items': {'inbox': [{'title': 'Leave request', 'detail': 'Two days'}],
                                              'tasks': [{'title': 'Check the drawings', 'detail': ''}]}})
        self.assertFalse(n['back'])
        self.assertEqual(n['hello']['on'], False)
        self.assertEqual(out['probes'][0], ['https://desk.example.com/api/method/ping', 'HEAD', 'no-cors', 'omit', 'no-store'])
        self.assertEqual({c[0] for c in out['covers'] if c[1]['on']}, {1}, "the Desk's own tab only")

    def test_the_steady_test_finds_it_without_a_hint(self):
        out = self.run_steps('await commit(1, DESK)', 'S.NET = false', 'await advance(15000)', "note('first', cover())",
                             'await advance(5100)', "note('on', cover())")
        self.assertIsNone(out['notes']['first'])
        self.assertEqual(out['notes']['on'], {'type': 'offline-cover', 'origin': 'https://desk.example.com', 'on': True,
                                              'items': {'inbox': [], 'tasks': []}})
        quiet = self.run_steps('S.NET = false', 'await advance(60000)', "note('c', cover())")
        self.assertEqual((quiet['probes'], quiet['notes']['c']), ([], None), 'no Desk was open: nothing tested or shown')

    def test_a_failed_load_of_the_desk_shows_our_page_and_goes_back(self):
        out = self.run_steps('await commit(1, DESK)', f'await keep({LINE}, [])', 'S.NET = false',
                             "await fail(1, DESK, 'net::ERR_INTERNET_DISCONNECTED')",
                             "note('page', await page({type: 'offline-page-hello'}, {url: PAGE, origin: 'chrome-extension://ext'}))",
                             "note('desk asks', await page({type: 'offline-page-hello'}))",
                             'S.NET = true', 'await advance(2000)')
        self.assertEqual(out['updates'], [[1, 'chrome-extension://ext/offline.html'], [1, 'https://desk.example.com/?thinclient=1']])
        self.assertEqual(out['notes']['page'], {'items': {'inbox': [{'title': 'Leave request', 'detail': 'Two days'}], 'tasks': []}})
        self.assertIsNone(out['notes']['desk asks'])
        for step in ("await fail(1, DESK, 'net::ERR_BLOCKED_BY_ADMINISTRATOR')", "await fail(1, DESK, 'net::ERR_CERT_DATE_INVALID')",
                     "await fail(7, DESK, 'net::ERR_INTERNET_DISCONNECTED')",
                     "await fail(1, 'chrome://settings/', 'net::ERR_INTERNET_DISCONNECTED')"):
            self.assertEqual(self.run_steps('await commit(1, DESK)', step)['updates'], [], step)

    def test_a_sign_out_without_a_connection_never_signs_the_same_person_back_in(self):
        # review of 29 December 2026, MUST 1: the sign-out, the sign-in page or another address that failed: the copy
        # goes first, and the tab goes back to that same address, never to the Desk
        for url in (SIGN_OUT, 'https://desk.example.com/api/method/logout', 'https://desk.example.com/login?redirect-to=%2Fdesk',
                    'https://signin.example.com/if/flow/logout/', 'https://desk.example.com/outpost.goauthentik.io/sign_out',
                    'https://signin.example.com/application/o/erp/end-session/', 'https://other-signin.example.net/end-session/'):
            out = self.run_steps('await commit(1, DESK)', f'await keep({LINE}, [])', 'S.NET = false',
                                 f"await fail(1, {json.dumps(url)}, 'net::ERR_INTERNET_DISCONNECTED')", "note('c', copy())",
                                 'await advance(4000)', "note('page', await page({type: 'offline-page-hello'}, {url: PAGE}))",
                                 'S.NET = true', 'await advance(2000)', desk=SIGNIN)
            self.assertIsNone(out['notes']['c'], url)
            self.assertIn('offline-copy-cleared-left', out['native'], url)
            self.assertEqual(out['notes']['page'], {'items': {'inbox': [], 'tasks': []}}, url)
            self.assertEqual(out['updates'], [[1, 'chrome-extension://ext/offline.html'], [1, url]], url)
        # any other address: the copy goes, the tab goes to the Desk (review of f0c7f28e4, LOW)
        other = self.run_steps('await commit(1, DESK)', f'await keep({LINE}, [])',
                               "await fail(1, 'https://files.example.com/x', 'net::ERR_INTERNET_DISCONNECTED')",
                               "note('c', copy())", 'await advance(2100)', desk=SIGNIN)
        self.assertIsNone(other['notes']['c'])
        self.assertEqual(other['updates'][-1], [1, 'https://desk.example.com/?thinclient=1'])
        # review of a6062137f: without signin_hosts (the default) any address outside the Desk goes back to itself
        for url in ('https://files.example.com/x', 'https://signin.example.com/application/o/erp/end-session/'):
            empty = self.run_steps('await commit(1, DESK)', f'await keep({LINE}, [])',
                                   f"await fail(1, {json.dumps(url)}, 'net::ERR_INTERNET_DISCONNECTED')",
                                   "note('c', copy())", 'await advance(2100)')
            self.assertIsNone(empty['notes']['c'], url)
            self.assertEqual(empty['updates'][-1], [1, url], url)
        # any failure of a step of the sign-out is tried again (the Windows client: until it is answered); a stopped load
        # or a refusal of ours is not; a page of the Desk only for want of a connection (review of 07f580eb5)
        for error, parks in (('net::ERR_SSL_PROTOCOL_ERROR', True), ('net::ERR_HTTP2_PROTOCOL_ERROR', True),
                             ('net::ERR_ABORTED', False), ('net::ERR_BLOCKED_BY_ADMINISTRATOR', False)):
            got = self.run_steps('await commit(1, DESK)', f"await fail(1, {json.dumps(SIGN_OUT)}, {json.dumps(error)})")
            self.assertEqual(bool(got['updates']), parks, error)
        self.assertEqual(self.run_steps('await commit(1, DESK)', "await fail(1, DESK, 'net::ERR_SSL_PROTOCOL_ERROR')")['updates'], [])
        # Chromium's error page is not a loaded page: after a failed retry the tab is still the Desk's and parks again
        again = self.run_steps('await commit(1, DESK)', f"await fail(1, {json.dumps(SIGN_OUT)}, 'net::ERR_CONNECTION_RESET')",
                               'await advance(2100)', "await commit(1, 'chrome-error://chromewebdata/')",
                               f"await fail(1, {json.dumps(SIGN_OUT)}, 'net::ERR_CONNECTION_RESET')", 'await advance(2100)')
        self.assertEqual(again['updates'], [[1, 'chrome-extension://ext/offline.html'], [1, SIGN_OUT],
                                            [1, 'chrome-extension://ext/offline.html'], [1, SIGN_OUT]])
        # the sign-out answered with a page (the server's 500): the copy goes, no endless loop, the tab stays the Desk's,
        # so a later step that fails is tried again; no cover over it (review of c75a75446)
        five = self.run_steps(*LOST, f'await commit(1, {json.dumps(SIGN_OUT)})', "note('c', copy())", "note('cover', cover())",
                              'S.NET = true', 'await advance(30000)', "note('moves', out.updates.length)",
                              "await fail(1, 'https://desk.example.com/outpost.goauthentik.io/sign_out', 'net::ERR_CONNECTION_RESET')",
                              'await advance(2100)')
        self.assertIsNone(five['notes']['c'])
        self.assertFalse(five['notes']['cover']['on'])
        self.assertEqual(five['notes']['moves'], 0, 'an answered page is not tried again')
        self.assertEqual(five['updates'][-1], [1, 'https://desk.example.com/outpost.goauthentik.io/sign_out'])
        # the gate's sign_out on the Desk's address is a step of the sign-out, not a page of the Desk
        gate = self.run_steps('await commit(1, DESK)', f'await keep({LINE}, [])',
                              "await fail(1, 'https://desk.example.com/outpost.goauthentik.io/sign_out', 'net::ERR_CONNECTION_RESET')",
                              "note('c', copy())", 'await advance(2100)')
        self.assertIsNone(gate['notes']['c'])
        self.assertEqual(gate['updates'][-1], [1, 'https://desk.example.com/outpost.goauthentik.io/sign_out'])
        # where a parked tab goes is kept for a new worker (review of f0c7f28e4, SHOULD 1)
        n = self.notes('await commit(1, DESK)', f"await fail(1, {json.dumps(SIGN_OUT)}, 'net::ERR_INTERNET_DISCONNECTED')",
                       "note('p', session()['tc-offline-parked'])", 'await advance(2100)',
                       "note('after', session()['tc-offline-parked'])")
        self.assertEqual((n['p'], n['after']), ({'1': SIGN_OUT}, None))
        kept = self.run_steps('await commit(1, DESK)', f'await keep({LINE}, [])',
                              "await fail(1, 'https://desk.example.com/app/todo', 'net::ERR_INTERNET_DISCONNECTED')",
                              "note('c', copy())", 'await advance(2100)')
        self.assertIsNotNone(kept['notes']['c'], 'a page of the Desk keeps it')
        self.assertEqual(kept['updates'][-1], [1, 'https://desk.example.com/?thinclient=1'])

    def test_at_least_two_seconds_before_a_parked_tab_tries_again(self):
        out = self.run_steps('await commit(1, DESK)', "await fail(1, DESK, 'net::ERR_CONNECTION_RESET')",
                             "await page({type: 'offline-hint'})", 'await advance(1000)', "note('early', out.updates.length)",
                             'await advance(1100)', "note('late', out.updates.length)")
        self.assertEqual((out['notes']['early'], out['notes']['late']), (1, 2))

    def test_our_page_gets_get_help_too(self):
        # review of f0c7f28e4, LOW: offline.html carries content.js; Get help's lines reach it while a tab is parked
        out = self.run_steps('await commit(1, DESK)', "await fail(1, DESK, 'net::ERR_INTERNET_DISCONNECTED')",
                             "off.fromHost({type: 'active', who: 'Helper'})", "off.fromHost({type: 'cover-ok', seq: 1})")
        self.assertIn({'type': 'active', 'who': 'Helper'}, out['runtime'])
        self.assertNotIn({'type': 'cover-ok', 'seq': 1}, out['runtime'])
        quiet = self.run_steps('await commit(1, DESK)', "off.fromHost({type: 'active', who: 'Helper'})")
        self.assertNotIn({'type': 'active', 'who': 'Helper'}, quiet['runtime'], 'nothing parked: content.js has it')
        page = (EXTENSION / 'offline.html').read_text(encoding='utf-8')
        self.assertLess(page.index('colours.js'), page.index('content.js'))

    def test_no_cover_over_get_help(self):
        # review of 29 December 2026, MUST 2: the question, the strip and "End now" stay reachable
        n = self.notes(*LOST, "note('before', cover().on)",
                       "setLast({type: 'request'})", "off.fromHost({type: 'request'})", 'await advance(10)',
                       "note('question', cover().on)", "note('hello', (await hello()).on)",
                       "setLast(null)", "off.fromHost({type: 'withdrawn'})", 'await advance(10)', "note('withdrawn', cover())",
                       "setLast({type: 'active'})", "off.fromHost({type: 'active'})", 'await advance(4000)',
                       "note('view', cover().on)", "note('copy', copy())",
                       "setLast(null)", "off.fromHost({type: 'ended'})", 'await advance(10)', "note('ended', cover())")
        self.assertEqual((n['before'], n['question'], n['hello']), (True, False, False))
        self.assertEqual(n['withdrawn']['on'], True)
        self.assertEqual(n['withdrawn']['items']['inbox'][0]['title'], 'Leave request')
        self.assertEqual((n['view'], n['copy']), (False, None))
        self.assertEqual(n['ended'], {'type': 'offline-cover', 'origin': 'https://desk.example.com', 'on': True,
                                      'items': {'inbox': [], 'tasks': []}})

    def test_the_cover_never_stays_on_the_sign_in_page_or_after_a_worker_start(self):
        # review of 29 December 2026, MUST 3: on only in a tab that shows the Desk; "off" to every tab on its address
        n = self.notes(*LOST, "await commit(1, 'https://desk.example.com/login')", "note('tab', cover())",
                       "note('hello', await hello({url: 'https://desk.example.com/login'}))",
                       "note('login', await page({type: 'offline-hello'}, {url: 'https://desk.example.com/login'}))",
                       "note('print', cover(5))")
        self.assertEqual((n['tab']['on'], n['login']['on']), (False, False))
        self.assertEqual(n['print']['on'], False)
        # a worker that started again: the Desk's tab is found again; the page's ask is answered "off" until 5 s have gone
        restarted = self.run_steps("note('h', await hello())", 'S.NET = false', 'await advance(15000)', "note('first', cover())",
                                   'await advance(5100)', "note('on', cover())",
                                   tabs={'1': {'id': 1, 'url': 'https://desk.example.com/app/todo'}})
        self.assertFalse(restarted['notes']['h']['on'])
        self.assertTrue(restarted['notes']['on']['on'])
        # the cover was up when the worker ended: up at once in the new one, and gone at the first answer
        up = self.run_steps("note('h', await hello({url: 'https://desk.example.com/app/todo'}))",
                            'S.NET = true', 'await advance(2100)', "note('after', cover())", "note('s', copy())",
                            tabs={'1': {'id': 1, 'url': 'https://desk.example.com/app/todo'}}, stored={'tc-offline-shown': True},
                            start={'NET': False})
        self.assertTrue(up['notes']['h']['on'])
        self.assertFalse(up['notes']['after']['on'])
        self.assertIn('remove', up['storage'])
        # a parked tab a new worker finds: to the address kept for it; without one, to the sign-out (never the Desk)
        page = {'1': {'id': 1, 'url': 'chrome-extension://ext/offline.html'}}
        for saved, goes in (({'1': SIGN_OUT}, SIGN_OUT), ({'1': 'https://desk.example.com/?thinclient=1'},
                            'https://desk.example.com/?thinclient=1'), (None, SIGN_OUT), ({'1': 'javascript:x'}, SIGN_OUT)):
            parked = self.run_steps('await advance(2100)', tabs=page,
                                    stored={'tc-offline-parked': saved} if saved else {})
            self.assertEqual(parked['updates'], [[1, goes]], saved)
        out = self.run_steps('await advance(2100)', tabs=page, stored={'tc-offline-copy': {
            'inbox': [{'title': 'a', 'detail': ''}], 'tasks': [], 'user': 'a@example.com', 'at': 49000000}})
        self.assertIn('offline-copy-cleared-left', out['native'], 'not placed: the copy goes too')

    def test_a_clearing_while_the_clock_is_asked_wins(self):
        # review of 29 December 2026, SHOULD: keep() waits for the clock; a clearing meanwhile is not undone
        steps = ["await commit(1, DESK)", 'S.SLOW = true', f'await keep({LINE}, [])']
        self.assertIsNotNone(self.notes(*steps, 'await advance(1500)', "note('c', copy())")['c'])
        self.assertIsNone(self.notes(*steps, "await commit(1, 'https://desk.example.com/login')", 'await advance(1500)',
                                     "note('c', copy())")['c'])
        self.assertIsNone(self.notes(*steps, "off.fromHost({type: 'active'})", 'await advance(1500)', "note('c', copy())")['c'])

    def test_the_desk_page_tests_too_for_a_private_address(self):
        # review of 29 December 2026, SHOULD (Local Network Access): the page's own request counts; cover only if both fail
        out = self.run_steps("await commit(1, DESK)", 'S.NET = false', 'S.PAGE = true', "await page({type: 'offline-hint'})",
                             'await advance(20000)', "note('c', cover())")
        self.assertTrue(out['pageProbes'])
        self.assertEqual(out['pageProbes'][0], [1, 'https://desk.example.com'])
        self.assertIsNone(out['notes']['c'])
        both = self.run_steps("await commit(1, DESK)", 'S.NET = false', 'S.PAGE = false', "await page({type: 'offline-hint'})",
                              'await advance(5200)', "note('c', cover())")
        self.assertTrue(both['notes']['c']['on'])

    def test_the_copy_outlives_the_worker_in_session_memory_only(self):
        copy = {'inbox': [{'title': 'a', 'detail': ''}], 'tasks': [], 'user': 'a@example.com', 'at': 49000000}
        n = self.notes("note('h', await hello())", stored={'tc-offline-copy': copy})
        self.assertEqual(n['h'], {'on': False, 'items': {'inbox': [{'title': 'a', 'detail': ''}], 'tasks': []}})
        # our page's first ask after the worker woke gets the copy read back, not empty lists (review of a6062137f)
        first = self.run_steps("note('p', await page({type: 'offline-page-hello'}, {url: PAGE}))",
                               stored={'tc-offline-copy': copy, 'tc-offline-parked': {'1': 'https://desk.example.com/?thinclient=1'}},
                               tabs={'1': {'id': 1, 'url': 'chrome-extension://ext/offline.html'}})
        self.assertEqual(first['notes']['p'], {'items': {'inbox': [{'title': 'a', 'detail': ''}], 'tasks': []}})
        for bad in ({**copy, 'user': ''}, {**copy, 'at': 'x'}, {**copy, 'inbox': 'x'}, 'x'):
            self.assertEqual(self.notes("note('h', await hello())", stored={'tc-offline-copy': bad})['h']['items'],
                             {'inbox': [], 'tasks': []}, bad)
        self.assertIsNone(self.notes("await commit(1, DESK)", "note('h', await hello())",
                                     "note('o', await page({type: 'offline-hello'}, {frameId: 1}))")['o'])

    def test_a_failed_first_load_goes_back_to_the_start_page(self):
        # the start page's test passed, then the network went: its own text and retry, 2 s later, handed only the
        # Desk's start address or its sign-in page (review of 2a14da9e8)
        start = 'file:///usr/share/thinclient/pages/start.html#next='
        desk = start + 'https%3A%2F%2Fdesk.example.com%2F%3Fthinclient%3D1'
        d = {'desk': 'https://desk.example.com/?thinclient=1', 'offline_hours': 12}
        n = self.run_steps("await fail(1, 'https://desk.example.com/?thinclient=1', 'net::ERR_INTERNET_DISCONNECTED')",
                           "note('now', out.updates.length)", 'await advance(2100)', desk=d)
        self.assertEqual((n['notes']['now'], n['updates']), (0, [[1, desk]]), 'not at once: 2 s later')
        login = self.run_steps("await fail(1, 'https://desk.example.com/login?redirect-to=x', 'net::ERR_NAME_NOT_RESOLVED')",
                               'await advance(2100)', desk=d)
        self.assertEqual(login['updates'], [[1, start + 'https%3A%2F%2Fdesk.example.com%2Flogin']])
        callback = self.run_steps("await fail(1, 'https://desk.example.com/api/method/x.callback?code=abc', 'net::ERR_TIMED_OUT')",
                                  'await advance(2100)', desk=d)
        self.assertEqual(callback['updates'], [[1, desk]], 'never the address that failed')
        # a step of the sign-out goes on with the sign-out, never to the Desk (review of 93e596614)
        leave = self.run_steps(f"await fail(1, '{SIGN_OUT}', 'net::ERR_INTERNET_DISCONNECTED')", 'await advance(2100)', desk=d)
        self.assertEqual(leave['updates'], [[1, start + 'https%3A%2F%2Fdesk.example.com' + '%2Fapi%2Fmethod%2F'
                                             'erpnext_drive_integrations.portal.sso.finish_logout']])
        # another page meanwhile: it stays (no flicker)
        stays = self.run_steps("await fail(1, 'https://desk.example.com/?thinclient=1', 'net::ERR_INTERNET_DISCONNECTED')",
                               'await advance(1000)', "await commit(1, 'https://desk.example.com/login')",
                               'await advance(2100)', desk=d)
        self.assertEqual(stays['updates'], [])
        # the next person after a sign-out (the tab left the Desk): the same
        after = self.run_steps('await commit(1, DESK)', "await commit(1, 'https://desk.example.com/login')",
                               "await fail(1, DESK, 'net::ERR_CONNECTION_REFUSED')", 'await advance(2100)', desk=d)
        self.assertEqual(after['updates'], [[1, desk]])
        # the sign-in service from the Desk's own tab (from its sign-in page)
        signin = dict(d, signin_hosts=['signin.example.com'])
        to = self.run_steps("await commit(1, 'https://desk.example.com/login')",
                            "await fail(1, 'https://signin.example.com/if/flow/x', 'net::ERR_CONNECTION_RESET')",
                            'await advance(2100)', desk=signin)
        self.assertEqual(to['updates'], [[1, desk]])
        # without signin_hosts: any address outside the Desk, but only in the Desk's own tab
        own = self.run_steps("await commit(1, 'https://desk.example.com/login')",
                             "await fail(1, 'https://id.example.org/flow', 'net::ERR_NAME_NOT_RESOLVED')",
                             'await advance(2100)', desk=d)
        self.assertEqual(own['updates'], [[1, desk]])
        for steps, dj in ((["await fail(1, 'https://id.example.org/flow', 'net::ERR_NAME_NOT_RESOLVED')"], d),
                          (["await commit(1, 'https://desk.example.com/login')",
                            "await fail(1, 'https://files.example.com/', 'net::ERR_NAME_NOT_RESOLVED')"], signin)):
            self.assertEqual(self.run_steps(*steps, 'await advance(2100)', desk=dj)['updates'], [], steps)
        # the start page opens only the Desk's address or this computer's own pages, else the Desk
        page = (RFS / 'usr/share/thinclient/pages/start.html').read_text(encoding='utf-8')
        self.assertIn("new URL(asked).origin === new URL(cfg.desk).origin ? asked : cfg.desk", page)
        # a sign-out handed over opens once the Desk answers, before Work or Personal is offered (review of 1821257c4)
        self.assertIn("new URL(next).pathname === '/api/method/erpnext_drive_integrations.portal.sso.finish_logout'", page)
        branch = page[page.index('if (next && await reachable(next)) {'):]
        self.assertLess(branch.index("if (leaving) { location.replace(next); return; }"), branch.index('await offerAnswer()'))
        self.assertLess(branch.index('await offerAnswer()'), branch.index("if (await sign('personal-offered.js')) { choose(); return; }"))

    def test_an_answered_error_page_or_another_window_is_left_alone(self):
        for steps in (["await fail(1, DESK, 'net::ERR_HTTP_RESPONSE_CODE_FAILURE')"],       # an answer: the Desk's own
                      ["await fail(1, DESK, 'net::ERR_ABORTED')"],
                      ["await fail(5, DESK, 'net::ERR_INTERNET_DISCONNECTED')"],             # a window with an opener
                      ["await fail(1, 'https://files.example.com/', 'net::ERR_INTERNET_DISCONNECTED')"],
                      ["await commit(1, 'https://desk.example.com/api/method/x')"]):          # a 500 page commits
            self.assertEqual(self.run_steps('S.NET = false', *steps, 'await advance(2100)')['updates'], [], steps)

    STUCK = "note('n', out.native.filter((m) => m === 'signout-stuck').length)"

    def stuck(self, *steps, **kw):
        return self.notes('await commit(1, DESK)', *steps, self.STUCK, **kw)['n']

    def test_an_answered_sign_out_without_the_sign_in_page_restarts_the_kiosk_once(self):
        # review of eb20f82a6 (design, 29 December 2026): a 500 answer, no sign-in page within 15 s
        answered = f'await commit(1, {json.dumps(SIGN_OUT)})'
        self.assertEqual(self.stuck(answered, 'await advance(14900)'), 0)
        self.assertEqual(self.stuck(answered, 'await advance(15100)'), 1)
        self.assertEqual(self.stuck(answered, 'await advance(15100)', 'await advance(60000)'), 1, 'once')
        # each answered step starts it anew: a slow sign-out that works is not cut
        gate = json.dumps('https://desk.example.com/outpost.goauthentik.io/sign_out')
        self.assertEqual(self.stuck(answered, 'await advance(10000)', f'await commit(1, {gate})', 'await advance(10000)'), 0)
        self.assertEqual(self.stuck(answered, 'await advance(10000)', f'await commit(1, {gate})', 'await advance(5200)',
                                    'await advance(10000)'), 1)

    def test_a_new_worker_keeps_the_fifteen_seconds(self):
        # review of ac1b3d2ee: the answered step's time is kept in storage.session on the PC's clock (S.BOOT)
        kept = self.run_steps('await commit(1, DESK)', f'await commit(1, {json.dumps(SIGN_OUT)})', 'await advance(10)',
                              "note('s', session()['tc-offline-stuck'])")
        self.assertEqual(kept['notes']['s'], {'1': 50000000})
        tab = {'1': {'id': 1, 'url': SIGN_OUT}}
        # a new worker 10 s after the answer: 5 s left
        # (the worker reads the clock as it starts, so the clock is 10 s on from the start)
        late = self.notes('await advance(4800)', self.STUCK, desk=None, start={'BOOT': 50010000},
                          stored={'tc-offline-stuck': {'1': 50000000}}, tabs=tab)
        self.assertEqual(late['n'], 0)
        late = self.notes('await advance(5300)', self.STUCK, start={'BOOT': 50010000},
                          stored={'tc-offline-stuck': {'1': 50000000}}, tabs=tab)
        self.assertEqual(late['n'], 1)
        # the sign-in page came meanwhile: nothing, and the mark is dropped (review of 2a14da9e8, MUST); then the next
        # person signs in in the same tab, and a third worker starts: still nothing
        gone = self.notes('await advance(30000)', self.STUCK, "note('s', session()['tc-offline-stuck'] || null)",
                          stored={'tc-offline-stuck': {'1': 50000000}},
                          tabs={'1': {'id': 1, 'url': 'https://desk.example.com/login'}})
        self.assertEqual((gone['n'], gone['s']), (0, None))
        for tabs in ({'1': {'id': 1, 'url': 'https://desk.example.com/login'}}, {'1': {'id': 1, 'url': DESK_URL}}):
            third = self.run_steps("await commit(1, 'https://desk.example.com/app/todo')", 'await advance(30000)',
                                   "note('s', session()['tc-offline-stuck'] || null)", self.STUCK, stored={}, tabs=tabs)
            self.assertEqual((third['notes']['n'], third['notes']['s']), (0, None))
        # the tab moved on while the clock's answer came (review of 93e596614): its address now counts
        moved = self.notes('await advance(300)', "await commit(1, 'https://desk.example.com/login')",
                           "await commit(1, 'https://desk.example.com/app/todo')", 'await advance(30000)', self.STUCK,
                           "note('s', session()['tc-offline-stuck'] || null)", start={'SLOW': True},
                           stored={'tc-offline-stuck': {'1': 50000000}}, tabs={'1': {'id': 1, 'url': SIGN_OUT}})
        self.assertEqual((moved['n'], moved['s']), (0, None))
        # a worker on the Desk's own page with an old mark (not a step of the sign-out): nothing, dropped
        old = self.notes('await advance(30000)', self.STUCK, "note('s', session()['tc-offline-stuck'] || null)",
                         stored={'tc-offline-stuck': {'1': 50000000}}, tabs={'1': {'id': 1, 'url': DESK_URL}})
        self.assertEqual((old['n'], old['s']), (0, None))
        # the sign-in page clears what was kept
        cleared = self.run_steps('await commit(1, DESK)', f'await commit(1, {json.dumps(SIGN_OUT)})', 'await advance(10)',
                                 "await commit(1, 'https://desk.example.com/login')", "note('s', session()['tc-offline-stuck'] || null)")
        self.assertIsNone(cleared['notes']['s'])

    def test_the_sign_in_page_a_failed_load_or_a_closed_tab_stops_it(self):
        answered = f'await commit(1, {json.dumps(SIGN_OUT)})'
        self.assertEqual(self.stuck(answered, 'await advance(5000)', "await commit(1, 'https://desk.example.com/login')",
                                    'await advance(30000)'), 0, 'the Desk\'s sign-in page')
        self.assertEqual(self.stuck(answered, 'await advance(5000)', "await commit(1, 'https://signin.example.com/if/flow/x')",
                                    'await advance(30000)', desk=SIGNIN), 0, 'the sign-in service')
        self.assertEqual(self.stuck(answered, 'await advance(5000)', "await commit(1, 'https://files.example.com/x')",
                                    'await advance(30000)', desk=SIGNIN), 1, 'another address is no sign-in page')
        # a failed load is tried again until it is answered; no restart meanwhile
        self.assertEqual(self.stuck(answered, 'S.NET = false', 'await advance(5000)',
                                    f"await fail(1, {json.dumps(SIGN_OUT)}, 'net::ERR_INTERNET_DISCONNECTED')",
                                    'await advance(30000)'), 0)
        self.assertEqual(self.stuck(answered, 'close(1)', 'await advance(30000)'), 0, 'closed')
        # a page of the Desk's own is no step of the sign-out
        self.assertEqual(self.stuck("await commit(1, 'https://desk.example.com/app/todo')", 'await advance(30000)'), 0)


class StuckSystem:
    """thinclient-profile-ctl's system: only the kiosk restart is looked at."""
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *a, **k: self.calls.append((name,) + a) or True

    def restart_kiosk(self, delay=0):
        self.calls.append(('restart-kiosk', delay))


class StuckSignOut(unittest.TestCase):
    """Review of eb20f82a6 (design, 29 December 2026): thinclient-profile-ctl's "signout-stuck" and its relay."""

    def setUp(self):
        import tcsession, tcupdate, tcwindow  # noqa: E401
        os.environ.setdefault('THINCLIENT_LIB', str(LIB))
        loader = importlib.machinery.SourceFileLoader('thinclient_profile_ctl_offline',
                                                      str(RFS / 'usr/local/sbin/thinclient-profile-ctl'))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        self.mod = importlib.util.module_from_spec(spec)
        loader.exec_module(self.mod)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        self.now, self.mono = [1_800_000_000], [5000.0]
        clock = lambda: self.now[0]  # noqa: E731
        self.system = StuckSystem()

        class Window(tcwindow.Compositor):
            name, supports_web = 'fake', True

        self.ctl = self.mod.Ctl(self.system, Window(), tcsession.Log(str(t / 'sessions'), clock), clock=clock,
                                post=lambda event: ('ok', {}), offer=lambda: {'personal': False, 'until': None},
                                base=str(t / 'personal'), settings_path=str(t / 'none.json'),
                                company_path=str(t / 'none'), offer_sign=str(t / 'pages' / 'personal-offered.js'),
                                device='thinclient-abcdef', zone='UTC',
                                update=tcupdate.Notice(clock, str(t / 'u.json'), str(t / 'n.json'), test_seconds=''),
                                steady=lambda: self.mono[0])
        self.ctl.spawn = lambda call: None
        self.said = []
        patcher = mock.patch.object(self.mod, 'log', side_effect=self.said.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, verb, args=None, uid=1000):
        return self.ctl.dispatch(uid, {'verb': verb, 'args': args or {}})

    def sign_in(self, sid='a' * 32):
        self.call('begin', {'session_id': sid, 'ticket': 'v1.abc.' + 'x' * 40, 'profile': 'work', 'user': 'a@b.c'})

    def restarts(self):
        return self.system.calls.count(('restart-kiosk', 0))

    def later(self, seconds):
        self.now[0] += seconds
        self.mono[0] += seconds

    def test_it_ends_the_work_session_and_restarts_the_kiosk(self):
        self.sign_in()
        self.later(120)
        # whatever comes with it is never read: it can only sign out
        self.assertEqual(self.call('signout-stuck', {'url': 'https://elsewhere.example', 'reason': 'idle'}),
                         {'restarted': True})
        self.assertEqual(self.restarts(), 1)
        self.assertIsNone(self.ctl.log_.current('work')[0])
        self.assertIn('the kiosk restarts', self.said[-1])
        self.assertEqual(self.call('signout-stuck'), {'restarted': False}, 'at most once a minute')
        self.now[0] += 3600             # the wall clock set forward: still within the minute
        self.assertEqual(self.call('signout-stuck'), {'restarted': False}, 'the steady clock counts')
        self.later(61)
        self.assertEqual(self.call('signout-stuck'), {'restarted': True})
        self.assertEqual(self.restarts(), 2)

    def test_it_also_ends_a_guest_start_still_waiting(self):
        # review of the join (31 December 2026): as the Desk's sign-out (end) does
        self.sign_in()
        guest = 'b' * 32
        self.ctl.log_.begin(guest, 'v1.abc.' + 'x' * 40, 'personal', 'a@b.c')   # logged, its browser not open yet
        self.later(120)
        ends = self.ctl.ends
        self.assertEqual(self.call('signout-stuck'), {'restarted': True})
        self.assertEqual(self.ctl.ends, ends + 1)
        self.assertIsNone(self.ctl.log_.current('personal')[0])
        self.assertIn('a personal session ended while it was starting (sign-out)', self.said)

    def test_a_late_one_after_a_new_work_session_does_nothing(self):
        self.sign_in()
        self.later(120)
        self.sign_in('b' * 32)          # a new person signed in after that step
        self.later(5)
        self.now[0] += 3600             # a wall-clock correction does not make the new session look old
        self.assertEqual(self.call('signout-stuck'), {'restarted': False})
        self.assertEqual(self.restarts(), 0)
        self.assertEqual(self.ctl.log_.current('work')[0], 'b' * 32)
        self.assertIn('a Work session began since', self.said[-1])

    def test_personal_open_only_logs_and_ending_personal_restarts_the_kiosk_anyway(self):
        self.ctl.personal = {'sid': 'c' * 32, 'sandbox': None}
        self.assertEqual(self.call('signout-stuck'), {'restarted': False})
        self.assertEqual(self.restarts(), 0)
        self.assertIn('Personal is open, nothing done', self.said[-1])
        # ending Personal wipes it and restarts the kiosk anyway, so the former person's Desk cannot come up after it
        self.assertEqual(self.call('personal-end'), {'ended': True})
        self.assertEqual(self.restarts(), 1)
        self.assertIn(('stop', self.mod.UNIT), self.system.calls)

    def test_the_relay_sends_the_verb_alone(self):
        host = load_host()
        asked = []
        host.signout_stuck(lambda verb, args: asked.append((verb, args)))
        self.assertEqual(asked, [('signout-stuck', {})])

        def refuse(verb, args):
            raise host.tcweb.CtlError('failed', 'no', 502)
        host.signout_stuck(refuse)      # nothing to answer, nothing raised
        source = (RFS / 'usr/local/sbin/thinclient-consent-host').read_text(encoding='utf-8')
        self.assertIn("msg.get('type') == 'signout-stuck':", source)
        self.assertNotIn('signout-stuck', self.mod.ROOT_ONLY)


DOM = r"""
const fs = require('fs'), vm = require('vm');
const [script, itemsJson] = process.argv.slice(2);
class El {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.textContent = ''; }
  append(...c) { this.children.push(...c); }
  replaceChildren(...c) { this.children = [...c]; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
}
const dump = (e) => ({tag: e.tag, text: e.textContent, attrs: e.attrs, children: e.children.map(dump)});
const ctx = {document: {createElement: (t) => new El(t)}, Object, Array, JSON};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(script, 'utf-8') + '\n;globalThis.__v = tcOfflineView;', ctx);
const root = new El('main');
ctx.__v.fill(root, JSON.parse(itemsJson));
console.log(JSON.stringify(dump(root)));
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class View(unittest.TestCase):
    def fill(self, items):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'run.js'
            path.write_text(DOM, encoding='utf-8')
            done = subprocess.run(['node', str(path), str(EXTENSION / 'offline-view.js'), json.dumps(items)],
                                  capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def texts(self, node):
        return [node['text']] if node['tag'] == 'p' else [t for c in node['children'] for t in self.texts(c)]

    def test_no_copy_one_text(self):
        for items in ({'inbox': [], 'tasks': []}, None, {'inbox': [{'title': ''}]}, 'x'):
            root = self.fill(items)
            self.assertEqual(self.texts(root), [TEXTS['none']])
            self.assertEqual(root['children'][0]['attrs'], {'role': 'status'})

    def test_each_list_under_its_own_text(self):
        both = self.fill({'inbox': [{'title': 'Leave', 'detail': 'Two days'}], 'tasks': [{'title': 'Drawings', 'detail': ''}]})
        self.assertEqual(self.texts(both), [TEXTS['inbox'], TEXTS['tasks']])
        self.assertEqual(self.texts(self.fill({'inbox': [], 'tasks': [{'title': 'Drawings'}]})), [TEXTS['tasks']])
        line = both['children'][0]['children'][1]['children'][0]
        self.assertEqual([c['text'] for c in line['children']], ['Leave', 'Two days'])
        self.assertEqual(len(both['children'][1]['children'][1]['children'][0]['children']), 1, 'no empty detail')

    def test_lines_are_cleaned_and_cut(self):
        root = self.fill({'inbox': [{'title': 'a\u202eb\nc' + 'x' * 300, 'detail': '\u0007d'}], 'tasks': []})
        line = root['children'][0]['children'][1]['children'][0]
        self.assertEqual(line['children'][0]['text'], ('a b c' + 'x' * 300)[:200])
        self.assertEqual(line['children'][1]['text'], 'd')


if __name__ == '__main__':
    unittest.main()
