"""Thin clients: no window splits the screen beside the Desk (P276; owner, 16 December 2026, "agreed, go").

The owner's photos (a thin client on 20261215-a20c893): the Desk bar on the left half of the screen, and an ordinary
browser window (tabs, address bar) with the Desk's Drive tiled on the right. Agreed: the Desk bar always keeps its full
width; any window the Web browser opens stays under the Desk bar in our tab strip, never tiled beside the Desk, and the
kiosk's own windows do not tile either; links to our own ERP open in the Desk, never in the Web browser; Alt+PageUp /
Alt+PageDown move between the Web browser's tabs; the support report has the window and link log. Written with AI
assistance (Claude).
"""
import base64
import importlib.machinery
import importlib.util
import json
import os
import shutil
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
import tcsettings  # noqa: E402
import tcwindow  # noqa: E402


def load(name, path):
    os.environ['THINCLIENT_LIB'] = str(LIB)
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


# the fakes of sway (tests/test_thinclient_sway.py) and of the Web app's root service (tests/test_thinclient_web.py)
sw = load('p276_sway_fakes', ROOT / 'tests' / 'test_thinclient_sway.py')
wb = load('p276_web_fakes', ROOT / 'tests' / 'test_thinclient_web.py')
ctl_mod = wb.ctl_mod
consent_host = load('p276_consent_host', RFS / 'usr/local/sbin/thinclient-consent-host')
DESK_PID, WEB_PID, OTHER_PID, KIOSK_UID, WEB_UID = sw.DESK_PID, sw.WEB_PID, sw.OTHER_PID, sw.KIOSK_UID, sw.WEB_UID
view, tree = sw.view, sw.tree


def b64(text):
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip('=')


class SwayCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(tcwindow, 'owner_uid', lambda pid, proc='/proc': sw.UIDS.get(pid))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.fake = sw.FakeSway()
        self.sway = tcwindow.Sway(connect=lambda: sw.FakeIPC(self.fake))
        self.sway.users(WEB_UID, KIOSK_UID)
        self.sway.later = lambda seconds, call: None
        self.logged = []
        self.sway.log = self.logged.append

    def screen(self, **kwargs):
        self.fake.answers[tcwindow.GET_TREE] = tree(**kwargs)


class DeskKeepsItsWidth(SwayCase):
    def test_a_window_tiled_beside_the_desk_is_placed_again(self):
        # what the photos showed: the Desk (an app window) and an ordinary window of the kiosk side by side
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk'), view(6, DESK_PID, 'thinclient-desk')])
        sent = self.sway.keep_desk_alone(WEB_UID, KIOSK_UID)
        self.assertEqual(sent, ['[con_id=6] floating enable; [con_id=6] resize set width 1280 px height 756 px; '
                                '[con_id=6] move position 0 44'])
        self.assertEqual(self.logged, ['window: tiled beside the Desk, placed again: desk browser window'])
        # a Web window found tiled there is placed as the Web app is (here: hidden, the Web app is not in front)
        self.logged.clear()
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk'), view(7, WEB_PID, 'chromium')])
        sent = self.sway.keep_desk_alone(WEB_UID, KIOSK_UID)
        self.assertEqual(len(sent), 1)
        self.assertIn('[con_id=7] floating enable', sent[0])
        self.assertTrue(sent[0].endswith('[con_id=7] move scratchpad'))
        # anything else is closed
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk'), view(8, OTHER_PID)])
        self.assertEqual(self.sway.keep_desk_alone(WEB_UID, KIOSK_UID), ['[con_id=8] kill'])

    def test_floating_full_screen_and_hidden_windows_are_left_alone(self):
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk'), view(6, DESK_PID, fullscreen=1)],
                    floating=[view(7, WEB_PID), view(9, DESK_PID)], scratch=[view(8, WEB_PID)])
        self.assertEqual(self.sway.keep_desk_alone(WEB_UID, KIOSK_UID), [])
        self.assertEqual(self.fake.commands(), [])

    def test_a_full_screen_kiosk_desk_is_left_as_it_is(self):
        # without the Web app the Desk is a full-screen kiosk window (not an app window): nothing changes there
        self.screen(tiled=[view(5, DESK_PID, 'thinclient-desk', fullscreen=1), view(6, DESK_PID)])
        self.assertEqual(self.sway.keep_desk_alone(WEB_UID, KIOSK_UID), [])

    def test_a_kiosk_window_that_leaves_full_screen_stays_under_the_bar(self):
        # sway ends a full screen when another window gets the keyboard (the Web window shown): the page the Desk opened
        # goes back under the Desk bar, not beside the Desk
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk'), view(6, DESK_PID)])
        cmd = self.sway.refuse_fullscreen({'id': 6, 'pid': DESK_PID, 'fullscreen_mode': 0}, WEB_UID, KIOSK_UID)
        self.assertEqual(cmd, '[con_id=6] floating enable; [con_id=6] resize set width 1280 px height 756 px; '
                              '[con_id=6] move position 0 44')
        # the Desk itself leaving full screen: nothing to do
        self.assertIsNone(self.sway.refuse_fullscreen({'id': 5, 'pid': DESK_PID, 'fullscreen_mode': 0},
                                                      WEB_UID, KIOSK_UID))

    def test_the_watch_keeps_the_desk_alone_and_logs_who_opened_what(self):
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk'), view(6, DESK_PID, 'thinclient-desk')])
        self.fake.events = [{'change': 'new', 'container': {'id': 6, 'pid': DESK_PID, 'app_id': 'thinclient-desk'}},
                            {'change': 'fullscreen_mode', 'container': {'id': 6, 'pid': DESK_PID, 'fullscreen_mode': 0}},
                            {'change': 'close', 'container': {'id': 6, 'pid': DESK_PID}}]
        self.sway.watch(WEB_UID, KIOSK_UID, self.fake.stop, retry_seconds=0)
        cmds = self.fake.commands()
        self.assertTrue(any(c.endswith('[con_id=6] fullscreen enable') and '[con_id=6] floating enable' in c
                            for c in cmds))
        self.assertIn('window: new desk browser window', self.logged)
        self.assertIn('window: tiled beside the Desk, placed again: desk browser window', self.logged)
        self.assertEqual(self.logged[-1], 'window: closed desk browser window')

    def test_the_log_names_hosts_never_paths_or_titles(self):
        self.assertEqual(tcwindow.app_host('chrome-www.tax.example.org__login_secret-Default'), 'www.tax.example.org')
        self.assertEqual(tcwindow.app_host('chromium'), '')
        self.assertEqual(tcwindow.app_host('chrome-bad host__x'), '')
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')])
        self.sway._log_new({'id': 9, 'pid': WEB_PID, 'app_id': 'chrome-www.tax.example.org__login_secret-Default',
                            'name': 'My private page title'}, WEB_UID, KIOSK_UID)
        self.assertEqual(self.logged, ['window: new web app window of site - (www.tax.example.org)'])
        self.assertNotIn('secret', ' '.join(self.logged))
        self.assertNotIn('title', ' '.join(self.logged))


class DeskLinkFromTheWebBrowser(SwayCase):
    STRIP = f'chrome-{tcwindow.STRIP_APP}__tabs.html-Default'

    def test_the_strips_title_hands_a_desk_address_over_once(self):
        got = []
        self.sway.on_desk = got.append
        self.sway.shown = True
        title = 'tcweb-tabs tax 40 - 3:' + b64('/place_holder#drive:/files/a')
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[view(7, WEB_PID, self.STRIP, name=title)])
        ev = {'change': 'title', 'container': {'id': 7, 'pid': WEB_PID, 'app_id': self.STRIP, 'name': title}}
        self.sway.place(ev['container'], WEB_UID, KIOSK_UID)       # the strip, with the request already in its title
        self.fake.events = [dict(ev), dict(ev)]
        self.sway.watch(WEB_UID, KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertEqual(got, ['/place_holder#drive:/files/a'])    # once, though the title came three times
        title2 = 'tcweb-tabs tax 40 - 4:' + b64('/desk/sales-invoice/X?a=1')
        ev2 = {'change': 'title', 'container': {'id': 7, 'pid': WEB_PID, 'app_id': self.STRIP, 'name': title2}}
        self.fake.events = [ev2, dict(ev2)]
        self.fake.stop.clear()
        self.sway.watch(WEB_UID, KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertEqual(got, ['/place_holder#drive:/files/a', '/desk/sales-invoice/X?a=1'])

    def test_only_paths_on_the_desks_own_site(self):
        self.assertEqual(tcwindow.desk_path(b64('/place_holder#drive:/files/a b')), None)    # no spaces
        self.assertEqual(tcwindow.desk_path(b64('//evil.example/x')), None)
        self.assertEqual(tcwindow.desk_path(b64('https://evil.example/x')), None)
        self.assertEqual(tcwindow.desk_path(b64('/x\\y')), None)
        self.assertEqual(tcwindow.desk_path(b64('/' + 'a' * 2000)), None)
        self.assertEqual(tcwindow.desk_path('!!'), None)
        self.assertEqual(tcwindow.desk_path(b64('/place_holder?thinclient=1#open:/desk/x')),
                         '/place_holder?thinclient=1#open:/desk/x')
        # the title without the fifth word (a strip from before P276) still reads
        self.assertRegex('tcweb-tabs - 40 tax:1', tcwindow.STRIP_TITLE)
        self.assertRegex('tcweb-tabs - 40 - -', tcwindow.STRIP_TITLE)
        self.assertNotRegex('tcweb-tabs - 40 - 1:a+b', tcwindow.STRIP_TITLE)


class WebCtlOpensItInTheDesk(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        settings_path = base / 'web.json'
        settings_path.write_text(json.dumps(tcsettings.web_settings(wb.settings())))
        owner, group = os.stat(self.tmp.name).st_uid, os.stat(self.tmp.name).st_gid
        self.system, self.window = wb.FakeSystem(owner), wb.FakeWindow()
        self.system.open_in_desk = lambda url: self.system.calls.append(('desk', url))
        self.ctl = ctl_mod.Ctl(self.system, self.window, session=str(base / 'session'),
                               settings_path=str(settings_path), web_uid=owner, web_gid=group)
        self.origin = base / 'desk-origin'
        self.ctl.desk_origin = lambda: ctl_mod.desk_origin(str(self.origin))

    def test_the_web_window_hides_and_the_desk_gets_the_address(self):
        self.assertEqual(self.window.on_desk, self.ctl.open_in_desk)
        self.origin.write_text('https://desk.example.com\n')
        self.window.front = 'web'
        with mock.patch('threading.Thread') as thread:
            thread.side_effect = lambda target, args, daemon: mock.Mock(start=lambda: target(*args))
            self.assertTrue(self.ctl.open_in_desk('/place_holder#drive:/files/a'))
        self.assertEqual(self.window.front, 'desk')
        self.assertEqual(self.system.calls, [('desk', 'https://desk.example.com/place_holder#drive:/files/a')])

    def test_refused_without_a_desk_or_for_another_site(self):
        self.assertFalse(self.ctl.open_in_desk('/x'))                       # no desk-origin file
        self.origin.write_text('https://desk.example.com/path\n')         # not an origin
        self.assertFalse(self.ctl.open_in_desk('/x'))
        self.origin.write_text('https://desk.example.com\n')
        self.assertFalse(self.ctl.open_in_desk('//evil.example/x'))
        self.assertFalse(self.ctl.open_in_desk('x'))
        self.assertEqual(self.system.calls, [])

    def test_the_kiosk_browser_is_run_as_the_kiosk_user_without_kiosk_mode(self):
        source = (RFS / 'usr/local/sbin/thinclient-web-ctl').read_text(encoding='utf-8')
        self.assertIn("user=self.kiosk.pw_uid, group=self.kiosk.pw_gid, extra_groups=[]", source)
        self.assertIn("if f != '--kiosk'", source)
        self.assertIn("'--user-data-dir=' + home + '/.browser'", source)


class Policy(unittest.TestCase):
    def test_the_web_browser_never_opens_our_erp(self):
        s = wb.settings()
        policy = tcsettings.web_policy(s)
        self.assertIn('desk.example.com', policy['URLBlocklist'])
        ext = json.loads(tcsettings.files(s)['usr/share/thinclient/web-extension/sites.json'][0])
        self.assertEqual(ext['desk'], 'https://desk.example.com')
        # no Desk: nothing extra
        none = tcsettings.check({'web': {'sites': wb.SITES}})
        self.assertEqual(tcsettings.desk_host(none), '')
        self.assertNotIn('', tcsettings.web_policy(none)['URLBlocklist'])

    def test_ctrl_tab_is_the_web_browsers_tab_key(self):
        # owner, 20 December 2026: Ctrl+PageUp / Ctrl+PageDown (P276's Alt keys replaced), read by keys.js; replaced on
        # 25 December 2026 (P198, the agreed list): Ctrl+Tab / Ctrl+Shift+Tab, PageUp / PageDown left to the pages
        ext = RFS / 'usr/share/thinclient/web-extension'
        manifest = json.loads((ext / 'manifest.json').read_text(encoding='utf-8'))
        self.assertNotIn('commands', manifest)
        keys = (ext / 'keys.js').read_text(encoding='utf-8')
        self.assertIn("e.key !== 'Tab'", keys)
        self.assertIn('!e.ctrlKey', keys)
        self.assertNotIn("'PageUp'", keys)

    def test_sway_still_has_no_key_binding(self):
        # Since 25 December 2026 (P198) the only bindings do nothing: Alt+F4 and Ctrl+N (Win+L's lock binding of
        # 22 December 2026 is gone), and the lock's mode holds Win+L and the window-closing keys doing nothing
        # (tests/test_thinclient_lock.py); the Web browser's tab keys are never sway's.
        config = (RFS / 'usr/share/thinclient/sway/config').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'(?m)^\s*bind(?:sym|code).*$', config),
                         ['bindsym --to-code Mod1+F4 nop', 'bindsym --to-code Ctrl+n nop'] +
                         ['  bindsym --to-code ' + key + ' nop' for key in
                          ('Mod4+l', 'Ctrl+w', 'Ctrl+Shift+w', 'Ctrl+F4', 'Ctrl+q', 'Ctrl+Shift+q', 'Mod1+F4')])


class LinkLog(unittest.TestCase):
    def test_the_consent_host_writes_only_known_events_and_a_host(self):
        self.assertEqual(consent_host.link_line({'type': 'log', 'event': 'desk-link-moved-into-the-desk',
                                                 'host': 'desk.example.com'}),
                         'link: an address of the Desk opened in a new window was loaded in the Desk '
                         '(desk.example.com)')
        self.assertEqual(consent_host.link_line({'event': 'desk-link-moved-into-the-desk', 'host': 'a/b?token=x'}),
                         'link: an address of the Desk opened in a new window was loaded in the Desk')
        self.assertIsNone(consent_host.link_line({'event': 'anything else', 'host': 'x'}))

    def test_the_support_report_has_the_window_and_link_log(self):
        report = load('p276_report', RFS / 'usr/local/sbin/thinclient-support-report')
        calls = []
        window_lines = ''.join(f'2026-12-16T12:{i:02d} window: new desk browser window {i}\n' for i in range(160))
        report.run = lambda command: (calls.append(command),
                                      window_lines if 'thinclient-web-ctl.service' in command else 'line\n')[1]
        text = report.report('thinclient-1').decode('utf-8')
        self.assertIn("== The Web app's windows and links (P276) ==", text)
        self.assertIn(['journalctl', '-b', '--no-pager', '-o', 'short-iso', '-u', 'thinclient-web-ctl.service',
                       '--grep', '^(window|link): '], calls)
        # the last 150, oldest first
        section = text.split("== The Web app's windows and links (P276) ==", 1)[1]
        self.assertNotIn('window 9\n', section)
        self.assertLess(section.index('window 10\n'), section.index('window 159\n'))
        self.assertIn(['journalctl', '-b', '--no-pager', '-o', 'short-iso', '-n', '50', '-t', 'thinclient-links'],
                      calls)


KIOSK_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script] = process.argv.slice(2);
const ev = () => { const l = []; return {addListener: (f) => l.push(f), fire: (...a) => l.forEach((f) => f(...a))}; };
const W = new Map(), updates = [], removedWins = [], removedTabs = [], posted = [];
const chrome = {
  runtime: {connectNative: () => ({onMessage: ev(), onDisconnect: ev(), postMessage: (m) => posted.push(m)}),
            onMessage: ev(), getURL: (x) => x, id: 'x', lastError: undefined},
  tabs: {query: () => {}, sendMessage: () => {}, onCreated: ev(), onUpdated: ev(),
         update: (id, o, cb) => { updates.push([id, o.url]); cb && cb(); },
         remove: (id, cb) => { removedTabs.push(id); cb && cb(); }},
  webNavigation: {onErrorOccurred: ev()}, webRequest: {onCompleted: ev()},
  windows: {onCreated: ev(), getAll: (o, cb) => setImmediate(() => cb([...W.values()])),
            remove: (id, cb) => { removedWins.push(id); W.delete(id); cb && cb(); }},
};
const sandbox = {chrome, fetch: () => Promise.resolve({json: () => ({desk: 'https://desk.example.com/place_holder?thinclient=1'})}),
                 setTimeout: (f, ms) => (ms && ms > 1000 ? 0 : setTimeout(f, ms)), setInterval: () => 0, Map, Set, Date, URL, URLSearchParams, console};
vm.runInNewContext(fs.readFileSync(script, 'utf-8'), sandbox);
const settle = () => new Promise((r) => setTimeout(r, 30));
const desk = {id: 1, type: 'app', tabs: [{id: 10, windowId: 1, url: 'https://desk.example.com/place_holder#drive'}]};
(async () => {
  await settle();
  W.set(1, desk);
  const out = {};
  const open = async (win, tab) => { W.set(win.id, Object.assign(win, {tabs: [tab]}));
    chrome.windows.onCreated.fire({id: win.id, type: win.type}); chrome.tabs.onCreated.fire(tab); await settle(); };
  // Drive's "open in new tab": an ordinary window that the proxy sends to the Desk's address
  const t = {id: 20, windowId: 2, openerTabId: 10, url: '', pendingUrl: 'https://drive.example.com/files/a'};
  await open({id: 2, type: 'normal'}, t);
  t.url = 'https://desk.example.com/place_holder#drive:/files/a';
  chrome.tabs.onUpdated.fire(20, {url: t.url}, t);
  await settle();
  out.drive = {updates: updates.splice(0), wins: removedWins.splice(0)};
  // a page of the business system in a new window
  await open({id: 3, type: 'normal'}, {id: 30, windowId: 3, openerTabId: 10, url: 'https://desk.example.com/desk/sales-invoice/X?a=1', pendingUrl: 'https://desk.example.com/desk/sales-invoice/X?a=1'});
  out.page = {updates: updates.splice(0), wins: removedWins.splice(0)};
  // the address the Web app handed over (no page opened it): to the Desk, not closed as Ctrl+N
  await open({id: 4, type: 'normal'}, {id: 40, windowId: 4, url: 'https://desk.example.com/place_holder#mail', pendingUrl: 'https://desk.example.com/place_holder#mail'});
  out.handed = {updates: updates.splice(0), wins: removedWins.splice(0)};
  // a print view pop-up, another page of the ERP, another site: their own windows
  await open({id: 5, type: 'popup'}, {id: 50, windowId: 5, openerTabId: 10, url: 'https://desk.example.com/place_holder#x', pendingUrl: 'https://desk.example.com/place_holder#x'});
  await open({id: 6, type: 'normal'}, {id: 60, windowId: 6, openerTabId: 10, url: 'https://desk.example.com/printview?doc=1', pendingUrl: 'https://desk.example.com/printview?doc=1'});
  await open({id: 7, type: 'normal'}, {id: 70, windowId: 7, openerTabId: 10, url: 'https://other.example.org/', pendingUrl: 'https://other.example.org/'});
  out.others = {updates: updates.splice(0), wins: removedWins.splice(0)};
  // the Desk navigating in its own window: nothing
  chrome.tabs.onUpdated.fire(10, {url: 'https://desk.example.com/place_holder#drive:/x'}, desk.tabs[0]);
  await settle();
  out.self = {updates: updates.splice(0), wins: removedWins.splice(0)};
  out.posted = posted.filter((m) => m.type === 'log');
  console.log(JSON.stringify(out));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class KioskLinksIntoTheDesk(unittest.TestCase):
    def test_links_to_our_erp_open_in_the_desk(self):
        script = RFS / 'usr/share/thinclient/consent-extension/background.js'
        with tempfile.TemporaryDirectory() as d:
            harness = Path(d) / 'harness.js'
            harness.write_text(KIOSK_HARNESS, encoding='utf-8')
            done = subprocess.run(['node', str(harness), str(script)], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:800])
        out = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(out['drive'], {'updates': [[10, 'https://desk.example.com/place_holder?thinclient=1'
                                                         '#drive:/files/a']], 'wins': [2]})
        self.assertEqual(out['page'], {'updates': [[10, 'https://desk.example.com/place_holder?thinclient=1'
                                                        '#open:/desk/sales-invoice/X?a=1']], 'wins': [3]})
        self.assertEqual(out['handed'], {'updates': [[10, 'https://desk.example.com/place_holder?thinclient=1#mail']],
                                         'wins': [4]})
        # the pop-up, the print view and the other site keep their windows (Ctrl+N's rule still closes a window no
        # page opened; these were opened by the Desk)
        self.assertEqual(out['others'], {'updates': [], 'wins': []})
        self.assertEqual(out['self'], {'updates': [], 'wins': []})
        self.assertEqual(out['posted'], [{'type': 'log', 'event': 'desk-link-moved-into-the-desk',
                                          'host': 'desk.example.com'}] * 3)


if __name__ == '__main__':
    unittest.main()
