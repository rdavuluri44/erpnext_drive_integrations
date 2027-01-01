"""Uploads and downloads in the thin client's Web window, per site (P374, P219; owner, 26 December 2026; CONTRACT
section 16): the settings web.upload_sites and web.download_sites (absent: every listed site keeps both on; a list, []
included: only the sites in it), the larger limits and the 2 MB settings file, the never-allowed hosts the image
carries, the Web browser's policy, the Web extension (background and files.js), the root service's backstop, and the
messages to the Desk on the existing blocked-message path (the consent extension). The image's own files are imported
or run for real; Chromium, the compositor and root's actions are faked. What needs the virtual PC (a real file chooser,
a real drag from another window, "save page") is listed in the thin-client guide. Written with AI assistance (Claude).
"""
import io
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
import test_thinclient_web as web  # noqa: E402  (its stand-ins; imported as a module, so its tests run once, there)

tc, tcsettings, ctl_mod = web.tc, web.tcsettings, web.ctl_mod
RFS = web.RFS
EXT = RFS / 'usr/share/thinclient/web-extension'
CONSENT = RFS / 'usr/share/thinclient/consent-extension'
SITES = web.SITES
DESK = web.DESK


def settings(**w):
    return web.settings(**w)


def flags(s, never=()):
    return {x['id']: (x['upload'], x['download']) for x in tcsettings.web_open_sites(s, list(never))}


class NeverFile:
    """A web_never.json for tcsettings (THINCLIENT_WEB_NEVER's module value), removed afterwards."""

    def __init__(self, case, hosts):
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'web-never.json'
        path.write_text(json.dumps({'version': 1, 'hosts': hosts}), encoding='utf-8')
        old = tcsettings.WEB_NEVER_FILE
        tcsettings.WEB_NEVER_FILE = str(path)
        case.addCleanup(setattr, tcsettings, 'WEB_NEVER_FILE', old)
        self.path = path


class UploadDownloadSettings(unittest.TestCase):
    def test_absent_keys_keep_both_on_for_every_listed_site(self):
        # Owner, 26 December 2026: "sites already on the list keep upload and download on". A settings file from the
        # current ERP does not know the keys.
        s = settings()
        self.assertIsNone(s['web']['upload_sites'])
        self.assertIsNone(s['web']['download_sites'])
        self.assertEqual(flags(s), {'tax': (True, True), 'gst': (True, True)})

    def test_an_empty_list_means_none_never_absent(self):
        s = settings(upload_sites=[], download_sites=[])
        self.assertEqual(flags(s), {'tax': (False, False), 'gst': (False, False)})
        # one key present, the other absent: each by itself
        self.assertEqual(flags(settings(upload_sites=[])), {'tax': (False, True), 'gst': (False, True)})
        self.assertEqual(flags(settings(download_sites=[])), {'tax': (True, False), 'gst': (True, False)})

    def test_a_list_names_the_sites_that_may(self):
        s = settings(upload_sites=['gst'], download_sites=['tax'])
        self.assertEqual(flags(s), {'tax': (False, True), 'gst': (True, False)})

    def test_the_lists_are_checked(self):
        for key in ('upload_sites', 'download_sites'):
            for bad in (['nope'], ['gst', 'gst'], 'gst', [1], {}, ['gst'] * 101):
                with self.subTest(key=key, bad=bad), self.assertRaises(tcsettings.SettingsError):
                    settings(**{key: bad})
            self.assertEqual(tcsettings.LIMITS['web.' + key], (0, 100))

    def test_the_signed_file_keeps_absent_absent_and_an_empty_list(self):
        profile = {'desk_url': DESK, 'web': {'sites': SITES}}
        signed = tc.settings_file(tc.check_profile(profile), 1)['web']
        self.assertNotIn('upload_sites', signed)          # absent: older images and the "both on" meaning
        self.assertNotIn('download_sites', signed)
        profile['web'].update(upload_sites=[], download_sites=['tax'])
        signed = tc.settings_file(tc.check_profile(profile), 1)['web']
        self.assertEqual((signed['upload_sites'], signed['download_sites']), ([], ['tax']))   # [] is "none", kept

    def test_an_older_image_leaves_the_keys_out(self):
        # P222: an image that does not know a key of the group leaves it out and takes the file; that is why the ticks
        # are keys of the group, not of each site (a key inside a site refuses the whole file).
        ignored = []
        tcsettings.merged({'web': {'sites': [], 'newer_ticks': []}}, ignored)
        self.assertEqual(ignored, ['web.newer_ticks'])
        with self.assertRaises(tcsettings.SettingsError):
            settings(sites=[dict(SITES[0], upload=True)])

    def test_the_root_service_and_the_extension_get_the_flags(self):
        files = tcsettings.files(settings(upload_sites=['tax'], download_sites=[]))
        ctl = json.loads(files['etc/thinclient-web/web.json'][0])
        self.assertEqual([(x['id'], x['upload'], x['download']) for x in ctl['sites']],
                         [('tax', True, False), ('gst', False, False)])
        ext = json.loads(files['usr/share/thinclient/web-extension/sites.json'][0])
        self.assertEqual([(x['id'], x['upload'], x['download']) for x in ext['sites']],
                         [('tax', True, False), ('gst', False, False)])
        self.assertIn('never', ext)


class Limits(unittest.TestCase):
    """P374 (owner, 26 December 2026): 100 sites, 400 hosts, 100 ids per list, 20 hosts per site; a 2 MB file."""

    def many(self, n, hosts_each=1):
        return [{'id': f's{i}', 'name': f'Site {i}', 'url': f'https://h0.site{i}.example.org/',
                 'hosts': [f'h{j}.site{i}.example.org' for j in range(hosts_each)]} for i in range(n)]

    def test_the_new_limits(self):
        self.assertEqual([tcsettings.LIMITS[k] for k in ('web.sites', 'web.hosts_total', 'web.site_hosts')],
                         [(0, 100), (0, 400), (1, 20)])
        s = settings(sites=self.many(100, 4), media_sites=[f's{i}' for i in range(100)],
                     upload_sites=[f's{i}' for i in range(100)], download_sites=[f's{i}' for i in range(100)])
        self.assertEqual(len(tcsettings.web_hosts(s, [])), 400)
        with self.assertRaises(tcsettings.SettingsError) as caught:
            settings(sites=self.many(101))
        self.assertIn('at most 100 sites', str(caught.exception))
        with self.assertRaises(tcsettings.SettingsError) as caught:
            settings(sites=self.many(80, 5) + [self.many(81, 1)[80]])     # 401 hosts
        self.assertIn('at most 400 host names together', str(caught.exception))
        with self.assertRaises(tcsettings.SettingsError):
            settings(sites=self.many(1, 21))

    def test_the_settings_fetch_takes_up_to_2_mb(self):
        self.assertEqual(tcsettings.SETTINGS_MAX_BYTES, 2 * 1024 * 1024)
        mod = web.load('thinclient_settings_for_files', RFS / 'usr/local/sbin/thinclient-settings')
        sizes = {}

        class Answer(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(address, timeout=None):
            return Answer(b'x' * sizes['sig' if address.endswith('.sig') else 'file'])

        old = mod.urllib.request.urlopen
        mod.urllib.request.urlopen = urlopen
        self.addCleanup(setattr, mod.urllib.request, 'urlopen', old)
        sizes.update(file=2 * 1024 * 1024, sig=500)
        self.assertIsNotNone(mod.fetch('https://settings.example/s.json'))
        sizes.update(file=2 * 1024 * 1024 + 1)
        self.assertIsNone(mod.fetch('https://settings.example/s.json'))
        sizes.update(file=300 * 1024)                     # over the former 256 KB
        self.assertIsNotNone(mod.fetch('https://settings.example/s.json'))
        enrol = (RFS / 'usr/local/sbin/thinclient-enrol').read_text(encoding='utf-8')
        self.assertIn("fetch(bundle['settings_url'], tcsettings.SETTINGS_MAX_BYTES)", enrol)


class NeverAllowed(unittest.TestCase):
    """CONTRACT section 16: an entry covers the host and everything below it and wins over every listed site."""

    def test_an_entry_covers_the_host_and_below(self):
        self.assertTrue(tcsettings.never_covers('mail.example.org', ['mail.example.org']))
        self.assertTrue(tcsettings.never_covers('a.mail.example.org', ['mail.example.org']))
        self.assertFalse(tcsettings.never_covers('example.org', ['mail.example.org']))
        self.assertFalse(tcsettings.never_covers('xmail.example.org', ['mail.example.org']))

    def test_it_wins_over_every_listed_site(self):
        NeverFile(self, {'mail': ['pay.example.net'], 'transfer': [], 'storage': ['tax.example.org'], 'social': []})
        self.assertEqual(tcsettings.web_never(), ['pay.example.net', 'tax.example.org'])
        s = settings()
        sites = tcsettings.web_open_sites(s)
        self.assertEqual([x['id'] for x in sites], ['gst'], "a site whose own address is never allowed is not opened")
        self.assertEqual(sites[0]['hosts'], ['sales.example.net'], 'a never-allowed host leaves every site')
        policy = tcsettings.web_policy(s)
        for h in ('pay.example.net', 'tax.example.org'):
            self.assertIn(h, policy['URLBlocklist'])
            self.assertNotIn('https://' + h, policy['URLAllowlist'])
        files = tcsettings.files(s)
        self.assertEqual(json.loads(files['usr/share/thinclient/web-extension/sites.json'][0])['never'],
                         ['pay.example.net', 'tax.example.org'])
        self.assertEqual([x['id'] for x in json.loads(files['etc/thinclient-web/web.json'][0])['sites']], ['gst'])
        self.assertNotIn('Tax portal', files['usr/share/thinclient/web/config.js'][0])

    def test_a_host_below_an_allowed_domain_is_refused(self):
        NeverFile(self, {'mail': ['mail.sales.example.net'], 'transfer': [], 'storage': [], 'social': []})
        policy = tcsettings.web_policy(settings())
        self.assertIn('https://sales.example.net', policy['URLAllowlist'])
        self.assertIn('mail.sales.example.net', policy['URLBlocklist'])   # more specific: Chromium's filter refuses it

    def test_a_missing_or_broken_file_gives_no_entries(self):
        NeverFile(self, {})
        tcsettings.WEB_NEVER_FILE = str(Path(tempfile.gettempdir()) / 'no-such-web-never.json')
        self.assertEqual(tcsettings.web_never(), [])
        self.assertEqual(tcsettings.never_hosts({'version': 2, 'hosts': {'mail': ['a.example']}}), [])
        self.assertEqual(tcsettings.never_hosts({'version': 1, 'hosts': {'mail': ['192.0.2.1', 'nodot', 'A.Example']}}),
                         ['a.example'])

    def allow_empty(self, value):
        old = os.environ.get(tc.WEB_NEVER_ALLOW_EMPTY)
        if value is None:
            os.environ.pop(tc.WEB_NEVER_ALLOW_EMPTY, None)
        else:
            os.environ[tc.WEB_NEVER_ALLOW_EMPTY] = value
        self.addCleanup(lambda: os.environ.__setitem__(tc.WEB_NEVER_ALLOW_EMPTY, old) if old is not None
                        else os.environ.pop(tc.WEB_NEVER_ALLOW_EMPTY, None))

    def test_a_missing_or_empty_list_stops_the_build(self):
        # The coordinator, 26 December 2026: no image goes out without the list.
        self.allow_empty(None)
        empty = {'version': 1, 'hosts': {'mail': [], 'transfer': [], 'storage': [], 'social': []}}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'web_never.json'
            with self.assertRaises(tc.ProfileError) as caught:
                tc.web_never_text(path)
            self.assertIn('TC_WEB_NEVER_ALLOW_EMPTY=1', str(caught.exception))
            for doc in (empty, {'version': 1, 'hosts': {}}):
                path.write_text(json.dumps(doc))
                with self.subTest(doc=doc), self.assertRaises(tc.ProfileError) as caught:
                    tc.web_never_text(path)
                self.assertIn('all four lists are empty', str(caught.exception))
            # the render stops before it writes anything
            old = os.environ.get('TC_WEB_NEVER')
            os.environ['TC_WEB_NEVER'] = str(path)
            self.addCleanup(lambda: os.environ.__setitem__('TC_WEB_NEVER', old) if old is not None
                            else os.environ.pop('TC_WEB_NEVER', None))
            with self.assertRaises(tc.ProfileError):
                tc.render(tc.check_profile({}), Path(d) / 'render', 'v1')
            self.assertFalse((Path(d) / 'render').exists())
            self.assertEqual(tc.main(['render', '--profile', str(web.MODULE / 'profile.example.json'),
                                      '--out', str(Path(d) / 'render2')]), 2)

    def test_a_test_build_may_go_on_with_a_loud_warning_and_says_so_in_its_build_info(self):
        self.allow_empty('1')
        empty = {'version': 1, 'hosts': {'mail': [], 'transfer': [], 'storage': [], 'social': []}}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'web_never.json'
            text, warning = tc.web_never_text(path)
            self.assertEqual(json.loads(text), empty)
            self.assertIn('TEST BUILD', warning)
            self.assertIn('missing', warning)
            path.write_text(json.dumps(empty))
            self.assertIn('empty', tc.web_never_text(path)[1])
            old = os.environ.get('TC_WEB_NEVER')
            os.environ['TC_WEB_NEVER'] = str(path)
            self.addCleanup(lambda: os.environ.__setitem__('TC_WEB_NEVER', old) if old is not None
                            else os.environ.pop('TC_WEB_NEVER', None))
            err = io.StringIO()
            real, sys.stderr = sys.stderr, err
            try:
                tc.render(tc.check_profile({}), Path(d) / 'render', 'v1')
            finally:
                sys.stderr = real
            self.assertIn('!' * 78, err.getvalue())
            self.assertIn('Never roll it out', err.getvalue())
            info = json.loads((Path(d) / 'render/rootfs/etc/thinclient/build.json').read_text(encoding='utf-8'))
            self.assertIs(info['web_never_empty'], True)
            self.assertEqual(info['compositor'], 'sway')          # the rest of the build info as before
        script = (web.MODULE / 'build_in_container.sh').read_text(encoding='utf-8')
        self.assertIn('die "web_never.json was not found', script)
        self.assertIn('never_mount+=(-e TC_WEB_NEVER_ALLOW_EMPTY=1)', script)

    def test_the_image_build_copies_the_file(self):
        self.allow_empty(None)
        with tempfile.TemporaryDirectory() as d:
            missing = Path(d) / 'web_never.json'
            missing.write_text(json.dumps({'version': 1, 'hosts': {'mail': ['Mail.Example.org', 'a.example'],
                                                                    'social': ['b.example']}}))
            text, warning = tc.web_never_text(missing)
            self.assertIsNone(warning)
            self.assertEqual(json.loads(text)['hosts'], {'mail': ['a.example', 'mail.example.org'], 'transfer': [],
                                                         'storage': [], 'social': ['b.example']})
            for bad in ({'version': 2, 'hosts': {}}, {'version': 1, 'hosts': {'other': []}},
                        {'version': 1, 'hosts': {'mail': 'a.example'}}, {'version': 1, 'hosts': {'mail': ['10.0.0.1']}}):
                missing.write_text(json.dumps(bad))
                with self.subTest(bad=bad), self.assertRaises(tc.ProfileError):
                    tc.web_never_text(missing)
            # the render puts it where the image reads it
            missing.write_text(json.dumps({'version': 1, 'hosts': {'storage': ['c.example']}}))
            old = os.environ.get('TC_WEB_NEVER')
            os.environ['TC_WEB_NEVER'] = str(missing)
            try:
                out = Path(d) / 'render'
                tc.render(tc.check_profile({}), out, 'v1')
            finally:
                if old is None:
                    del os.environ['TC_WEB_NEVER']
                else:
                    os.environ['TC_WEB_NEVER'] = old
            got = json.loads((out / 'rootfs' / tcsettings.WEB_NEVER_IMAGE.lstrip('/')).read_text(encoding='utf-8'))
            self.assertEqual(got['hosts']['storage'], ['c.example'])
            info = json.loads((out / 'rootfs/etc/thinclient/build.json').read_text(encoding='utf-8'))
            self.assertNotIn('web_never_empty', info, 'a real list: nothing said')
        self.assertEqual(tc.WEB_NEVER_SOURCE.parts[-3:], ('erpnext_drive_integrations', 'thinclient_sessions',
                                                          'web_never.json'))
        script = (web.MODULE / 'build_in_container.sh').read_text(encoding='utf-8')
        self.assertIn('-e TC_WEB_NEVER=/p/web_never.json', script)
        self.assertIn('"${never_mount[@]}"', script)


class Policy(unittest.TestCase):
    def test_no_download_at_all_while_no_site_may(self):
        self.assertEqual(tcsettings.web_policy(settings())['DownloadRestrictions'], 1)
        self.assertEqual(tcsettings.web_policy(settings(download_sites=['tax']))['DownloadRestrictions'], 1)
        self.assertEqual(tcsettings.web_policy(settings(download_sites=[]))['DownloadRestrictions'], 3)
        self.assertFalse(tcsettings.web_policy(settings())['PrintingEnabled'], 'no print to PDF on any site')

    def test_per_site_pickers_and_clipboard(self):
        p = tcsettings.web_policy(settings())
        self.assertEqual((p['FileSystemReadBlockedForUrls'], p['ClipboardBlockedForUrls'],
                          p['FileSystemWriteBlockedForUrls']), ([], [], []))
        p = tcsettings.web_policy(settings(upload_sites=['tax'], download_sites=[]))
        gst = ['https://[*.]sales.example.net', 'https://[*.]pay.example.net']
        self.assertEqual(p['FileSystemReadBlockedForUrls'], gst)
        self.assertEqual(p['ClipboardBlockedForUrls'], gst)
        self.assertEqual(p['FileSystemWriteBlockedForUrls'], ['https://[*.]tax.example.org'] + gst)

    def test_a_host_shared_with_a_site_that_may_is_left_to_the_extension(self):
        shared = [dict(SITES[0]), dict(SITES[1], hosts=['sales.example.net', 'tax.example.org'],
                                       url='https://sales.example.net/')]
        p = tcsettings.web_policy(settings(sites=shared, upload_sites=['tax']))
        self.assertEqual(p['FileSystemReadBlockedForUrls'], ['https://[*.]sales.example.net'])


class RootBackstop(web.CtlCase):
    def write(self, **w):
        self.settings_path.write_text(json.dumps(tcsettings.web_settings(settings(**w))))

    def test_a_download_is_deleted_while_no_site_may_download(self):
        self.write(download_sites=[])
        self.ctl.ensure_session()
        path = self.download('a.pdf')
        self.assertEqual(self.ctl.downloads(), [])
        self.assertFalse(path.exists(), 'never offered to the Desk, never left in the folder')
        self.assertFalse(self.ctl.downloads_allowed())

    def test_one_site_that_may_keeps_downloads(self):
        for w in ({}, {'download_sites': ['gst']}):
            with self.subTest(w=w):
                self.write(**w)
                self.ctl.ensure_session()
                self.download('b.pdf')
                self.assertEqual([d['name'] for d in self.ctl.downloads()], ['b.pdf'])
                self.ctl.wipe(show_desk=False)

    def test_a_file_from_drive_stays(self):
        self.write(download_sites=[])
        got = self.ctl.handover('from-drive.pdf', io.BytesIO(b'abc'), 3)
        self.assertEqual(got['name'], 'from-drive.pdf')
        self.ctl.downloads()
        self.assertTrue((self.files / 'from-drive.pdf').exists(), 'a file handed in for an upload is not a download')


BG_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, caseJson] = process.argv.slice(1);
const c = JSON.parse(caseJson);
const ev = () => { const l = []; return {addListener: (f) => l.push(f), fire: (...a) => l.map((f) => f(...a))}; };
const store = {st: c.st};
const cancelled = [], erased = [], removed = [];
const timers = [];
const chrome = {runtime: {id: 'x', lastError: undefined, getURL: (p) => 'chrome-extension://x/' + p, onMessage: ev(),
                          sendNativeMessage: () => {}},
  storage: {session: {get: (k, cb) => setImmediate(() => cb(JSON.parse(JSON.stringify(store)))),
                      set: (o) => Object.assign(store, JSON.parse(JSON.stringify(o)))}},
  tabs: {onCreated: ev(), onUpdated: ev(), remove: (id, cb) => { removed.push(id); cb && cb(); }, update: () => {},
         reload: () => {}, query: (q, cb) => setImmediate(() => cb(c.tabs || [])), goBack: (id, cb) => cb && cb()},
  windows: {WINDOW_ID_NONE: -1, onRemoved: ev(), onFocusChanged: ev(),
            get: (id, o, cb) => setImmediate(() => cb({id, type: 'popup', tabs: [{id}]})),
            getAll: (o, cb) => cb([]), remove: () => {}, create: (o, cb) => cb && cb({id: 99})},
  webNavigation: {onErrorOccurred: ev(), onCommitted: ev(), onHistoryStateUpdated: ev(), onReferenceFragmentUpdated: ev()},
  webRequest: {onErrorOccurred: ev()},
  downloads: {onDeterminingFilename: ev(), onCreated: ev(), onChanged: ev(),
              search: (q, cb) => setImmediate(() => cb((c.items || []).filter((i) => i.id === q.id))),
              cancel: (id, cb) => { cancelled.push(id); cb && cb(); }, erase: (q, cb) => { erased.push(q.id); cb && cb(); }}};
let now = 1000000;
const FakeDate = {now: () => now};
const later = (fn, ms) => { timers.push({at: now + (ms || 0), fn}); };
const run = (ms) => { now += ms; for (const t of timers.splice(0)) { if (t.at <= now) t.fn(); else timers.push(t); } };
const text = JSON.stringify(c.sites);
const ctx = {chrome, fetch: async () => ({text: async () => text, json: async () => JSON.parse(text)}), URL,
             URLSearchParams, setImmediate, setTimeout: later, setInterval: () => 0, Date: FakeDate, Map, Set, Promise,
             JSON, Math, Array, Number, String};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(script, 'utf8'), ctx);
const settle = () => new Promise((r) => setImmediate(() => setImmediate(() => setImmediate(r))));
const desks = [];
const look = () => { const d = store.st && store.st.desk; if (d && !desks.some((x) => x.seq === d.seq)) desks.push(d); };
(async () => {
  await settle(); await settle();
  const out = {answers: [], suggested: 0};
  for (const s of c.steps) {
    if (s.msg) chrome.runtime.onMessage.fire(s.msg, Object.assign({id: 'x'}, s.sender), (r) => out.answers.push(r));
    if (s.download) {
      chrome.downloads.onCreated.fire(s.download);
      chrome.downloads.onDeterminingFilename.fire(s.download, () => { out.suggested += 1; });
    }
    if (s.finish !== undefined) chrome.downloads.onChanged.fire({id: s.finish, state: {previous: 'in_progress', current: s.state || 'complete'}});
    if (s.open) chrome.tabs.onCreated.fire(Object.assign({pendingUrl: s.open.url}, s.open));
    if (s.refuse) chrome.webNavigation.onErrorOccurred.fire(Object.assign({frameId: 0, error: 'net::ERR_BLOCKED_BY_ADMINISTRATOR'}, s.refuse));
    await settle(); await settle();
    look();
    if (s.wait) { run(s.wait); await settle(); look(); }
  }
  for (let i = 0; i < 30; i++) { run(1500); await settle(); look(); }
  out.desk = desks.map((d) => d.path); out.cancelled = cancelled; out.erased = erased; out.removed = removed;
  console.log(JSON.stringify(out));
})();
"""

EXT_SITES = {'hosts': ['tax.example.org', 'sales.example.net'], 'tiles': '', 'strip': 'chrome-extension://x/tabs.html',
             'desk': 'https://erp.example.com', 'never': ['mail.sales.example.net'],
             'sites': [{'id': 'tax', 'name': 'Tax', 'url': 'https://www.tax.example.org/', 'hosts': ['tax.example.org'],
                        'upload': True, 'download': False},
                       {'id': 'gst', 'name': 'GST', 'url': 'https://sales.example.net/', 'hosts': ['sales.example.net'],
                        'upload': False, 'download': True}]}
EXT_ST = {'strip': {'win': 1, 'tab': 1}, 'tabs': [{'site': 'tax', 'win': 2, 'tab': 2}, {'site': 'gst', 'win': 3, 'tab': 3}],
          'active': 'tax', 'second': None, 'open': None, 'seq': 0}
TAX = {'tab': {'id': 2, 'url': 'https://www.tax.example.org/a'}, 'url': 'https://www.tax.example.org/a'}
GST = {'tab': {'id': 3, 'url': 'https://sales.example.net/b'}, 'url': 'https://sales.example.net/b'}
MARK = '/.thinclient/blocked#'


def node(harness, *args):
    done = subprocess.run(['node', '-e', harness, *args], capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-1500:])
    return json.loads(done.stdout.strip().splitlines()[-1])


@unittest.skipUnless(shutil.which('node'), 'needs node')
class WebExtensionFiles(unittest.TestCase):
    def run_bg(self, steps, sites=None, st=None, items=None):
        case = {'sites': sites or EXT_SITES, 'st': st or EXT_ST, 'steps': steps, 'items': items or []}
        return node(BG_HARNESS, str(EXT / 'background.js'), json.dumps(case))

    def test_each_page_learns_what_its_site_may(self):
        out = self.run_bg([{'msg': {'cmd': 'files'}, 'sender': TAX}, {'msg': {'cmd': 'files'}, 'sender': GST},
                           # a frame of another host inside the tax window: the window's site counts
                           {'msg': {'cmd': 'files'}, 'sender': {'tab': TAX['tab'], 'url': 'https://pay.other.example/f'}},
                           # a tab that is no site's: nothing
                           {'msg': {'cmd': 'files'}, 'sender': {'tab': {'id': 9, 'url': 'https://x.example/'}}}])
        self.assertEqual(out['answers'], [{'site': 'tax', 'upload': True, 'download': False},
                                          {'site': 'gst', 'upload': False, 'download': True},
                                          {'site': 'tax', 'upload': True, 'download': False},
                                          {'site': '', 'upload': False, 'download': False}])

    def test_missing_flags_count_as_off(self):
        sites = json.loads(json.dumps(EXT_SITES))
        for s in sites['sites']:
            del s['upload'], s['download']
        out = self.run_bg([{'msg': {'cmd': 'files'}, 'sender': TAX}], sites=sites)
        self.assertEqual(out['answers'], [{'site': 'tax', 'upload': False, 'download': False}])

    def test_the_desk_is_told_with_the_site_and_only_the_name_and_size(self):
        out = self.run_bg([
            {'msg': {'cmd': 'upload-off'}, 'sender': GST},
            {'msg': {'cmd': 'upload-off'}, 'sender': TAX},           # tax may upload: nothing to tell
            {'msg': {'cmd': 'download-off'}, 'sender': TAX},
            {'msg': {'cmd': 'uploaded', 'files': [{'name': 'C:\\fake\\path/Plan 2026.pdf', 'size': 1234},
                                                  {'name': 'bad', 'size': -1}, {'name': '', 'size': 3}]}, 'sender': TAX},
            {'msg': {'cmd': 'uploaded', 'files': [{'name': 'x.pdf', 'size': 1}]}, 'sender': GST},   # gst may not
            {'msg': {'cmd': 'upload-off'}, 'sender': GST},           # the same again within 10 s: once
        ])
        self.assertEqual(out['desk'], [MARK + 'type=upload-off&site=gst', MARK + 'type=download-off&site=tax',
                                       MARK + 'type=uploaded&site=tax&name=Plan+2026.pdf&size=1234'])

    def test_downloads_are_cancelled_where_the_site_may_not(self):
        out = self.run_bg([
            {'download': {'id': 1, 'url': 'https://www.tax.example.org/f.pdf', 'referrer': 'https://www.tax.example.org/a'}},
            {'download': {'id': 2, 'url': 'https://cdn.other.example/f.pdf', 'referrer': 'https://sales.example.net/b'}},
            {'download': {'id': 3, 'url': 'blob:https://www.tax.example.org/5f0c', 'referrer': ''}},
            {'download': {'id': 4, 'url': 'data:application/pdf;base64,AAAA', 'referrer': ''}},   # the site in front: tax
            {'download': {'id': 5, 'url': 'https://sales.example.net/page.html', 'referrer': ''}},   # save page on gst
        ])
        self.assertEqual(out['cancelled'], [1, 3, 4])
        self.assertEqual(out['erased'], [1, 3, 4])
        self.assertEqual(out['suggested'], 5, 'every download gets its answer, so none waits')
        self.assertEqual(out['desk'], [MARK + 'type=download-off&site=tax'])   # once within 10 s

    def test_a_finished_download_a_site_may_make_is_told_with_its_name_and_size(self):
        # CONTRACT section 16: the Desk records a download; the file's name only, never a path; one per finished file
        items = [{'id': 11, 'url': 'https://cdn.other.example/r.pdf', 'referrer': 'https://sales.example.net/b',
                  'filename': '/home/web/Downloads/Return 2026.pdf', 'fileSize': 2048, 'totalBytes': 2048},
                 {'id': 12, 'url': 'https://www.tax.example.org/f.pdf', 'referrer': 'https://www.tax.example.org/a',
                  'filename': '/home/web/Downloads/f.pdf', 'fileSize': 10, 'totalBytes': 10},
                 {'id': 13, 'url': 'https://sales.example.net/c.pdf', 'referrer': 'https://sales.example.net/b',
                  'filename': '/home/web/Downloads/c.pdf', 'fileSize': 5}]
        out = self.run_bg([
            {'download': items[0]}, {'finish': 11},
            {'download': items[0]}, {'finish': 11},          # the same message again within 10 s: once
            # tax may not download: refused, cancelled, never told as a download (also if Chromium said complete)
            {'download': items[1]}, {'finish': 12},
            {'download': items[2]}, {'finish': 13, 'state': 'interrupted'},   # did not finish: nothing
        ], items=items)
        self.assertEqual(out['cancelled'], [12])
        self.assertEqual(out['desk'], [MARK + 'type=download&site=gst&name=Return+2026.pdf&size=2048',
                                       MARK + 'type=download-off&site=tax'])
        self.assertNotIn('home', ' '.join(out['desk']))

    def test_a_page_that_is_not_allowed_is_told_with_its_host_only(self):
        out = self.run_bg([
            # a site's link to a new window on an unlisted host: that window shows our page for the address, where the
            # person may ask (owner, 27 December 2026); it is the site's second window; the Desk is not told
            {'open': {'id': 7, 'windowId': 7, 'openerTabId': 2, 'url': 'https://unlisted.example/path?secret=1'}},
            # a never-allowed host under a listed domain is not allowed either (a second window is open: closed)
            {'open': {'id': 8, 'windowId': 8, 'openerTabId': 3, 'url': 'https://mail.sales.example.net/inbox'}},
            # the site's own page refused (its tab showed no page): with the host
            {'refuse': {'tabId': 3, 'url': 'https://other.example/x/y'}},
            # an address is never told, nor the Desk's own
            {'refuse': {'tabId': 2, 'url': 'https://10.1.2.3/x'}},
            {'refuse': {'tabId': 2, 'url': 'https://erp.example.com/desk'}},
        ])
        self.assertEqual(out['removed'][:1], [8])
        self.assertNotIn(7, out['removed'])
        # a page's new window that closes and the like are cases today's Desk was never told of: marked extra
        # (desk-link.js passes them on only to a Desk that announced the new types); a site's tab that closed is told as
        # before
        self.assertEqual([p for p in out['desk'] if p.startswith(MARK)],
                         [MARK + 'type=blocked&host=mail.sales.example.net&extra=1',
                          MARK + 'type=blocked&host=other.example'])
        self.assertFalse([p for p in out['desk'] if 'secret' in p or '/x/y' in p or '10.1.2.3' in p])
        self.assertIn('/desk', out['desk'])          # P276: the Desk's own address goes to the Desk, as before

    def test_the_message_fits_what_tcwindow_takes(self):
        # tcwindow takes at most 2000 bytes of path (DESK_PATH_MAX) with no space or control character
        out = self.run_bg([{'msg': {'cmd': 'uploaded', 'files': [{'name': '\u0905' * 300 + '.pdf', 'size': 10 ** 12}]},
                            'sender': TAX}])
        [path] = out['desk']
        self.assertLessEqual(len(path.encode('utf-8')), web.tcwindow.DESK_PATH_MAX)
        import base64
        encoded = base64.urlsafe_b64encode(path.encode('utf-8')).decode().rstrip('=')
        self.assertEqual(web.tcwindow.desk_path(encoded), path)

    def test_the_manifest_loads_files_js_in_every_frame_and_may_cancel_downloads(self):
        manifest = json.loads((EXT / 'manifest.json').read_text(encoding='utf-8'))
        self.assertIn('downloads', manifest['permissions'])
        [entry] = [cs for cs in manifest['content_scripts'] if 'files.js' in cs['js']]
        self.assertEqual(entry, {'matches': ['<all_urls>'], 'js': ['files.js'], 'run_at': 'document_start',
                                 'all_frames': True, 'match_origin_as_fallback': True})
        self.assertNotIn('world', entry, "the extension's own world: the page cannot reach its listeners")


FILES_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, caseJson] = process.argv.slice(1);
const c = JSON.parse(caseJson);
const listeners = {};
const sent = [];
const window = {addEventListener: (type, f, capture) => { if (capture) (listeners[type] = listeners[type] || []).push(f); }};
const later = [];
const chrome = {runtime: {lastError: undefined, sendMessage: (m, cb) => {
  sent.push(m);
  if (m.cmd === 'files' && c.may) setImmediate(() => cb && cb(c.may)); else if (cb) cb({});
}}};
vm.runInNewContext(fs.readFileSync(script, 'utf8'), {window, chrome, setTimeout: (f) => later.push(f),
                                                     setInterval: () => 0, setImmediate, Array, Number, String});
const fileBox = (files) => ({tagName: 'INPUT', type: 'file', files: files || [], value: files ? 'C:\\fakepath\\a' : ''});
const event = (type, o) => Object.assign({type, isTrusted: true, defaultPrevented: false, stopped: 0, prevented: 0,
  preventDefault() { this.prevented += 1; this.defaultPrevented = true; }, stopImmediatePropagation() { this.stopped += 1; }}, o);
const fire = (e) => { (listeners[e.type] || []).forEach((f) => f(e)); return e; };
const files = [{name: 'a.pdf', size: 3}, {name: 'b.png', size: 5}];
const dt = (withFiles) => ({types: withFiles ? ['Files'] : ['text/plain'], files: withFiles ? files : [], items: []});
(async () => {
  await new Promise((r) => setImmediate(r));
  const out = {};
  const box = fileBox();
  const click = fire(event('click', {target: box, composedPath: () => [box]}));
  out.click = [click.prevented, click.stopped];
  const other = fire(event('click', {target: {tagName: 'BUTTON'}}));
  out.otherClick = other.prevented;
  const full = fileBox(files);
  const input = fire(event('input', {target: full, composedPath: () => [full]}));
  out.input = [input.stopped, full.value];
  const full2 = fileBox(files);
  fire(event('change', {target: full2, composedPath: () => [full2]}));
  for (const type of ['dragenter', 'dragover']) out[type] = fire(event(type, {dataTransfer: dt(true)})).stopped;
  out.dragText = fire(event('dragover', {dataTransfer: dt(false)})).stopped;
  const drop = fire(event('drop', {target: {tagName: 'DIV'}, dataTransfer: dt(true)}));
  out.drop = [drop.prevented, drop.stopped];
  // the page takes the drop (it cancels it) after our listener: told as uploaded when the upload is on
  const taken = fire(event('drop', {target: {tagName: 'DIV'}, dataTransfer: dt(true)}));
  if (!c.may || !c.may.upload) {} else taken.preventDefault();
  const paste = fire(event('paste', {clipboardData: {files: [], items: [{kind: 'file', getAsFile: () => files[0]}], types: ['Files']}}));
  out.paste = [paste.prevented, paste.stopped];
  out.pasteText = fire(event('paste', {clipboardData: {files: [], items: [{kind: 'string'}], types: ['text/plain']}})).stopped;
  const save = fire(event('keydown', {ctrlKey: true, code: 'KeyS', key: 's'}));
  out.save = [save.prevented, save.stopped];
  out.saveAll = fire(event('keydown', {ctrlKey: true, shiftKey: true, code: 'KeyS', key: 'S'})).prevented;
  out.typing = fire(event('keydown', {code: 'KeyS', key: 's'})).prevented;
  out.fake = fire(event('keydown', {isTrusted: false, ctrlKey: true, code: 'KeyS', key: 's'})).prevented;
  later.splice(0).forEach((f) => f());
  out.sent = sent.filter((m) => m.cmd !== 'files');
  console.log(JSON.stringify(out));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class FilesScript(unittest.TestCase):
    """files.js: the file chooser, a dropped file, a pasted file and Ctrl+S, per what the window's site may do."""

    def run_files(self, may):
        return node(FILES_HARNESS, str(EXT / 'files.js'), json.dumps({'may': may}))

    def test_everything_is_stopped_while_the_site_may_not(self):
        out = self.run_files({'site': 'gst', 'upload': False, 'download': False})
        self.assertEqual(out['click'], [1, 1], 'the chooser does not open')
        self.assertEqual(out['otherClick'], 0)
        self.assertEqual(out['input'], [1, ''], 'a file picked anyway is taken out before the page hears of it')
        self.assertEqual((out['dragenter'], out['dragover'], out['dragText']), (1, 1, 0))
        self.assertEqual(out['drop'], [1, 1])
        self.assertEqual(out['paste'], [1, 1])
        self.assertEqual(out['pasteText'], 0, 'text is pasted as before')
        self.assertEqual(out['save'], [1, 1])
        self.assertEqual((out['saveAll'], out['typing'], out['fake']), (1, 0, 0))
        # the click, the box's input and change, two drops, the paste; Ctrl+S and Ctrl+Shift+S
        self.assertEqual(out['sent'], [{'cmd': 'upload-off'}] * 6 + [{'cmd': 'download-off'}] * 2)

    def test_nothing_is_stopped_where_the_site_may_and_uploads_are_told(self):
        out = self.run_files({'site': 'tax', 'upload': True, 'download': True})
        self.assertEqual((out['click'], out['input'][0], out['dragover'], out['drop'], out['paste'], out['save']),
                         ([0, 0], 0, 0, [0, 0], [0, 0], [0, 0]))
        files = [{'name': 'a.pdf', 'size': 3}, {'name': 'b.png', 'size': 5}]
        # the box's change, then the drop the page took (one it did not take is not told); the paste nobody took
        self.assertEqual(out['sent'], [{'cmd': 'uploaded', 'files': files}, {'cmd': 'uploaded', 'files': files}])

    def test_off_until_the_background_answers(self):
        out = self.run_files(None)
        self.assertEqual(out['click'], [1, 1])
        self.assertEqual(out['save'], [1, 1])


CONSENT_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, urlsJson] = process.argv.slice(1);
const text = fs.readFileSync(script, 'utf8');
const start = text.indexOf("const BLOCKED_PATH = '/.thinclient/blocked';");
const end = text.indexOf('const moving = new Set();');
const ctx = {URLSearchParams, deskOrigin: 'https://erp.example.com', Number};
vm.createContext(ctx);
vm.runInContext('var deskOrigin = "https://erp.example.com";' + text.slice(start, end) +
                ';this.blockedMark = blockedMark; this.blockedInfo = blockedInfo;', ctx);
const out = JSON.parse(urlsJson).map((u) => [ctx.blockedMark(u), ctx.blockedMark(u) ? ctx.blockedInfo(u) : null]);
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class DeskMessages(unittest.TestCase):
    """The consent extension reads the Web window's message from the mark's fragment; desk-link.js posts it to the Desk
    only when the Desk announced its type (CONTRACT section 16)."""

    def test_the_mark_and_its_fragment(self):
        base = 'https://erp.example.com/.thinclient/blocked'
        urls = [base, base + '#type=blocked&host=unlisted.example', base + '#type=upload-off&site=gst',
                base + '#type=download-off&site=tax', base + '#type=uploaded&site=tax&name=Plan+2026.pdf&size=1234',
                base + '#type=download&site=gst&name=Return+2026.pdf&size=2048',
                base + '#type=download&site=gst&name=%2Fhome%2Fx.pdf&size=1',
                base + '#type=blocked&host=a/b', base + '#type=blocked&host=unlisted.example&extra=1', base + '#type=uploaded&site=tax&name=..%2Fx&size=1',
                base + '#type=other&site=tax', base + '?type=blocked', 'https://evil.example/.thinclient/blocked']
        out = node(CONSENT_HARNESS, str(CONSENT / 'background.js'), json.dumps(urls))
        self.assertEqual(out, [
            [True, None], [True, {'type': 'blocked', 'host': 'unlisted.example'}],
            [True, {'type': 'upload-off', 'site': 'gst'}], [True, {'type': 'download-off', 'site': 'tax'}],
            [True, {'type': 'uploaded', 'site': 'tax', 'name': 'Plan 2026.pdf', 'size': 1234}],
            [True, {'type': 'download', 'site': 'gst', 'name': 'Return 2026.pdf', 'size': 2048}], [True, None],
            [True, None], [True, {'type': 'blocked', 'host': 'unlisted.example', 'extra': True}],
            [True, None], [True, None], [False, None], [False, None]])
        script = (CONSENT / 'background.js').read_text(encoding='utf-8')
        self.assertIn('handedBlocked(tab, blockedInfo(url))', script)
        self.assertIn("askDesk(deskTab.id, info ? {type: 'desk-blocked', info} : {type: 'desk-blocked'}", script)

    def run_link(self, can, info):
        steps = [{'page': {'source': 'desk', 'type': 'hello', 'can': can}},
                 {'ask': dict({'type': 'desk-blocked', 'origin': 'https://desk.example.com'}, **({'info': info} if info else {}))}]
        return web_consent_node(steps)

    def test_posted_only_when_the_desk_announced_the_type(self):
        blocked = {'type': 'blocked', 'host': 'unlisted.example'}
        out = self.run_link(['open-link', 'blocked'], blocked)
        self.assertEqual(out['posted'][1:], [[{'source': 'thinclient', 'type': 'blocked', 'host': 'unlisted.example'},
                                              'https://desk.example.com']])
        up = {'type': 'uploaded', 'site': 'tax', 'name': 'a.pdf', 'size': 3, 'extra': 'dropped'}
        out = self.run_link(['blocked'], up)
        self.assertEqual((out['posted'][1:], out['replies']), ([], [{'told': False}]), 'today\'s Desk: not announced')
        out = self.run_link(['blocked', 'uploaded', 'upload-off'], up)
        self.assertEqual(out['posted'][1:], [[{'source': 'thinclient', 'type': 'uploaded', 'site': 'tax', 'name': 'a.pdf',
                                               'size': 3}, 'https://desk.example.com']])
        # today's Desk (it announces open-link and blocked): a site's tab that closed is told as before, the extra
        # cases are not (the coordinator, 26 December 2026: what staff see does not change before the ERP release)
        extra = {'type': 'blocked', 'host': 'unlisted.example', 'extra': True}
        out = self.run_link(['open-link', 'blocked'], extra)
        self.assertEqual((out['posted'][1:], out['replies']), ([], [{'told': False}]))
        # a Desk that announced the new types gets them too, without the mark
        out = self.run_link(['open-link', 'blocked', 'upload-off', 'download-off', 'uploaded'], extra)
        self.assertEqual(out['posted'][1:], [[{'source': 'thinclient', 'type': 'blocked', 'host': 'unlisted.example'},
                                              'https://desk.example.com']])
        # a finished download: only to a Desk whose can has "download" (it records it), without anything else
        down = {'type': 'download', 'site': 'gst', 'name': 'Return 2026.pdf', 'size': 2048, 'path': 'dropped'}
        out = self.run_link(['open-link', 'blocked', 'upload-off', 'download-off', 'uploaded'], down)
        self.assertEqual((out['posted'][1:], out['replies']), ([], [{'told': False}]), 'a Desk without download')
        out = self.run_link(['open-link', 'blocked', 'download'], down)
        self.assertEqual(out['posted'][1:], [[{'source': 'thinclient', 'type': 'download', 'site': 'gst',
                                               'name': 'Return 2026.pdf', 'size': 2048}, 'https://desk.example.com']])
        out = self.run_link(['blocked'], None)          # the plain mark, as before
        self.assertEqual(out['posted'][1:], [[{'source': 'thinclient', 'type': 'blocked'}, 'https://desk.example.com']])


def web_consent_node(steps):
    import test_thinclient_consent as consent      # its harness for desk-link.js (its tests run there)
    done = subprocess.run(['node', '-e', consent.DESK_LINK_HARNESS, str(CONSENT / 'desk-link.js'),
                           json.dumps({'steps': steps, 'isDesk': True})], capture_output=True, text=True, check=True,
                          timeout=30)
    return json.loads(done.stdout.strip().splitlines()[-1])


class Documented(unittest.TestCase):
    def test_the_guide_and_the_readme_name_the_settings(self):
        guide = (web.ROOT / 'docs/guides/thin-clients.md').read_text(encoding='utf-8')
        readme = (web.MODULE / 'README.md').read_text(encoding='utf-8')
        for key in ('web.upload_sites', 'web.download_sites', 'web_never.json'):
            self.assertIn(key, guide)
            self.assertIn(key, readme)
        self.assertRegex(guide, r'absent[^.]*every listed site keeps (both|upload and download) on')
        modules = json.loads((web.ROOT / 'modules.json').read_text(encoding='utf-8'))
        mods = modules['modules'] if isinstance(modules, dict) else modules
        [mod] = [m for m in mods if m['id'] == 'thinclient']
        self.assertIn('tests/test_thinclient_web_files.py', mod['tests'])
        self.assertIn('tests/test_thinclient_web_files.py', mod['paths'])


if __name__ == '__main__':
    unittest.main()
