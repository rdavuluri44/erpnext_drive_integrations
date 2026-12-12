"""The thin client's "Web" app (P219; owner, 10 December 2026): its signed settings, the second browser's policy and
flags, the sandbox and firewall definitions, the root service that owns the session and its files, the helper the Desk
calls on 127.0.0.1:8768, the token the kiosk's extension gives the Desk, and the thinclient=1 mark on the Desk's start
address. The image's own files are imported for real; only root's actions (mount, nft, systemctl), the compositor
and the clock are faked. What needs the virtual PC (windows, the sandbox, the firewall, Chromium itself) is listed in
the thin-client guide. Written with AI assistance (Claude)."""
import base64
import hashlib
import http.client
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
import thinclient as tc  # noqa: E402
import tcsettings  # noqa: E402
import tcweb  # noqa: E402
import tcwindow  # noqa: E402

DESK = 'https://desk.example.com/'
ORIGIN = 'https://desk.example.com'
SITES = [
    {'id': 'tax', 'name': 'Tax portal', 'url': 'https://www.tax.example.org/login', 'hosts': ['tax.example.org']},
    {'id': 'gst', 'name': 'Sales tax', 'url': 'https://sales.example.net/', 'hosts': ['sales.example.net',
                                                                                     'pay.example.net']},
]
LINUX = sys.platform.startswith('linux')


def load(name, path):
    os.environ['THINCLIENT_LIB'] = str(LIB)
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


ctl_mod = load('thinclient_web_ctl', RFS / 'usr/local/sbin/thinclient-web-ctl')
helper_mod = load('thinclient_web_helper', RFS / 'usr/local/sbin/thinclient-web-helper')


def settings(**web):
    return tcsettings.check({'desk_url': DESK, 'web': dict({'sites': SITES}, **web)})


class Settings(unittest.TestCase):
    def test_off_by_default_and_left_out_of_the_signed_file(self):
        s = tcsettings.check({'desk_url': DESK})
        self.assertEqual(s['web']['sites'], [])
        self.assertEqual(s['web']['idle_minutes'], 15)
        signed = tc.settings_file(tc.check_profile({}), 7)
        self.assertNotIn('web', signed)          # images built before P219 still take the file
        signed = tc.settings_file(tc.check_profile({'web': {'sites': SITES}}), 7)
        self.assertEqual(set(signed['web']), {'sites'})   # only what is not at its default

    def test_ranges_are_enforced(self):
        for bad in ({'idle_minutes': 4}, {'idle_minutes': 241}, {'save_seconds': 9}, {'handover_mb': 2000},
                    {'memory_max_mb': 100}, {'ports': []}, {'ports': [443, 443]}, {'ports': [0]},
                    {'pdf_download': 'yes'}, {'sites': [dict(SITES[0])] * 2}, {'colour': 'red'}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                settings(**bad)
        s = settings(idle_minutes=5, save_seconds=300, handover_mb=1024, memory_max_mb=3000, ports=[443])
        self.assertEqual(s['web']['ports'], [443])

    def test_hosts_are_outside_names_never_the_desk(self):
        def bad_site(**change):
            with self.assertRaises(tcsettings.SettingsError, msg=change):
                settings(sites=[dict(SITES[0], **change)])
        bad_site(hosts=['192.0.2.10'])                       # an address
        bad_site(hosts=['printer.local'])                    # a private name
        bad_site(hosts=['example.com'])                      # the Desk's own domain
        bad_site(hosts=['desk.example.com'])
        bad_site(hosts=['other.example.org'], url='https://www.tax.example.org/')   # url not under its hosts
        bad_site(url='http://www.tax.example.org/')          # not https
        bad_site(id='Tax!')
        bad_site(icon='https://www.tax.example.org/logo.png')    # the Desk shows inline icons only
        ok = settings(sites=[dict(SITES[0], icon='data:image/png;base64,iVBORw0KGgo=')])
        self.assertTrue(ok['web']['sites'][0]['icon'].startswith('data:image/png'))
        # hosts default to the address's host
        one = settings(sites=[{'id': 'x', 'name': 'X', 'url': 'https://portal.example.org/a'}])
        self.assertEqual(one['web']['sites'][0]['hosts'], ['portal.example.org'])

    def test_the_web_policy_allows_only_the_sites(self):
        policy = tcsettings.web_policy(settings())
        self.assertEqual(policy['URLAllowlist'][:3], ['https://tax.example.org', 'https://sales.example.net',
                                                      'https://pay.example.net'])
        self.assertIn('file://' + tcsettings.WEB_PAGES_DIR, policy['URLAllowlist'])
        for blocked in ('*', 'chrome://*', 'file://*', 'devtools://*'):
            self.assertIn(blocked, policy['URLBlocklist'])
        self.assertNotIn(ORIGIN, json.dumps(policy))          # never the Desk
        self.assertEqual(policy['DownloadDirectory'], '/home/tcweb/Files')
        self.assertFalse(policy['PromptForDownloadLocation'])
        self.assertTrue(policy['AlwaysOpenPdfExternally'])
        self.assertFalse(tcsettings.web_policy(settings(pdf_download=False))['AlwaysOpenPdfExternally'])
        self.assertFalse(policy['PrintingEnabled'])
        self.assertTrue(policy['ForceEphemeralProfiles'])
        self.assertEqual(policy['ExtensionInstallAllowlist'], [tcsettings.WEB_EXTENSION_ID])
        # Owner, 11 December 2026: no "*" extension blocklist, or Chromium refuses our own unpacked extension (seen
        # on the virtual PC); nothing from outside the image, and the extensions page stays behind the URL filter.
        self.assertNotIn('ExtensionInstallBlocklist', policy)
        self.assertTrue(policy['BlockExternalExtensions'])
        self.assertIn('chrome://*', policy['URLBlocklist'])
        self.assertEqual(policy['LoopbackNetworkBlockedForUrls'], ['*'])
        self.assertEqual(policy['DeveloperToolsAvailability'], 2)

    def test_the_kiosk_policy_does_not_change_for_the_web_app(self):
        s = settings()
        kiosk = tcsettings.chromium_policy(s)
        self.assertNotIn(tcsettings.WEB_EXTENSION_ID, json.dumps(kiosk))
        self.assertNotIn('tax.example.org', json.dumps(kiosk))

    def test_the_flags_give_one_window_with_our_extension(self):
        flags = tcsettings.web_flags(settings())
        self.assertIn('--class=thinclient-web', flags)
        self.assertIn('--load-extension=' + tcsettings.WEB_EXTENSION_DIR, flags)
        self.assertNotIn('--kiosk', flags)
        self.assertFalse(any(' ' in f for f in flags))

    def test_the_settings_become_the_web_files(self):
        files = tcsettings.files(settings(memory_max_mb=900))
        web = {rel for rel, (_t, group) in files.items() if group == 'web'}
        self.assertEqual(web, {'etc/thinclient-web/flags', 'etc/thinclient-web/policy/web.json',
                               'etc/thinclient-web/web.json',
                               'etc/systemd/system/thinclient-web.service.d/memory.conf',
                               'usr/share/thinclient/web/config.js', 'usr/share/thinclient/web-extension/sites.json'})
        self.assertIn('MemoryMax=900M', files['etc/systemd/system/thinclient-web.service.d/memory.conf'][0])
        ctl_settings = json.loads(files['etc/thinclient-web/web.json'][0])
        self.assertEqual([s['id'] for s in ctl_settings['sites']], ['tax', 'gst'])
        ext = json.loads(files['usr/share/thinclient/web-extension/sites.json'][0])
        self.assertEqual(ext['hosts'], ['tax.example.org', 'sales.example.net', 'pay.example.net'])
        self.assertIn('settings', tcsettings.__doc__)
        restart = load('thinclient_settings_for_web', RFS / 'usr/local/sbin/thinclient-settings').RESTART
        self.assertEqual(restart['web'], [['systemctl', 'daemon-reload']])   # an open Web window is not restarted

    def test_the_image_names_its_compositor(self):
        files = tc.rootfs_files(tc.check_profile({}))
        self.assertEqual(json.loads(files['etc/thinclient/build.json'])['compositor'], 'sway')
        self.assertTrue(tcwindow.for_build({'compositor': 'sway'}).supports_web)
        self.assertFalse(tcwindow.for_build({'compositor': 'cage'}).supports_web)
        self.assertFalse(tcwindow.for_build({}).supports_web)      # an image from before P219


class DeskMark(unittest.TestCase):
    """P219: the kiosk opens the Desk's start address with thinclient=1 (and only the Desk's address)."""

    def test_the_mark_keeps_query_and_fragment(self):
        cases = {'https://d.example.com/': 'https://d.example.com/?thinclient=1',
                 'https://d.example.com/app?x=1': 'https://d.example.com/app?x=1&thinclient=1',
                 'https://d.example.com/app?x=1#top': 'https://d.example.com/app?x=1&thinclient=1#top',
                 'https://d.example.com/#a': 'https://d.example.com/?thinclient=1#a',
                 'https://d.example.com/?': 'https://d.example.com/?thinclient=1'}
        for given, want in cases.items():
            self.assertEqual(tcsettings.desk_start_url(given), want)

    @unittest.skipUnless(shutil.which('sh'), 'needs a POSIX shell')
    def test_the_launcher_marks_the_desk_only(self):
        launcher = tc.kiosk_launcher(tc.check_profile({}))
        start = launcher.index('url=$(cat /etc/thinclient/desk-url')
        end = launcher.index('# P194: a stick that waits')
        snippet = launcher[launcher.index('\n', start) + 1:end].replace('{{wifi_check}}', '')
        snippet = snippet.split('if [ -e /run/thinclient/wifi-needed ]')[0]
        for given, want in (('https://d.example.com/', 'https://d.example.com/?thinclient=1'),
                            ('https://d.example.com/a?b=1#c', 'https://d.example.com/a?b=1&thinclient=1#c'),
                            ('', '')):
            script = f'url={given!r}\n' + snippet + 'printf %s "$url"\n'
            out = subprocess.run(['sh', '-c', script], capture_output=True, text=True).stdout
            self.assertEqual(out, want)
        self.assertLess(launcher.index('thinclient=1'), launcher.index('http://127.0.0.1:8767/'))


class Firewall(unittest.TestCase):
    def test_the_rule_lets_the_web_user_reach_the_outside_only(self):
        rules = tcweb.firewall_rules(990, [443, 80])
        self.assertIn('meta skuid != 990 accept', rules)
        self.assertIn('ip daddr 127.0.0.53 udp dport 53 accept', rules)
        self.assertIn('tcp dport { 80, 443 } accept', rules)
        self.assertTrue(rules.rstrip().endswith('}'))
        self.assertLess(rules.index('@no_v4 reject'), rules.index('tcp dport { 80, 443 }'))
        for address in ('127.0.0.1', '10.1.2.3', '192.168.1.20', '172.20.0.1', '100.100.1.1', '169.254.1.1',
                        '::1', 'fd7a:115c:a1e0::1', 'fe80::1', '224.0.0.1'):
            self.assertTrue(tcweb.blocked_address(address), address)
        for address in ('203.0.113.9', '2001:db8::1'):
            self.assertFalse(tcweb.blocked_address(address), address)


class PeerCheck(unittest.TestCase):
    TABLE = ('  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n'
             '   0: 0100007F:2240 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 1 1\n'
             '   1: 0100007F:D431 0100007F:2240 01 00000000:00000000 00:00000000 00000000  1000        0 2 1\n'
             '   2: 0100007F:D432 0100007F:2240 01 00000000:00000000 00:00000000 00000000   990        0 3 1\n'
             '   3: 0100007F:D433 0100007F:2240 06 00000000:00000000 00:00000000 00000000     0        0 0 1\n')

    def test_the_caller_is_found_by_its_port(self):
        self.assertEqual(tcweb.tcp_peer_uid(self.TABLE, ('127.0.0.1', 0xD431), 0x2240), 1000)
        self.assertEqual(tcweb.tcp_peer_uid(self.TABLE, ('127.0.0.1', 0xD432), 0x2240), 990)
        self.assertIsNone(tcweb.tcp_peer_uid(self.TABLE, ('127.0.0.1', 0xD433), 0x2240))   # not established
        self.assertIsNone(tcweb.tcp_peer_uid(self.TABLE, ('127.0.0.1', 0xD431), 8765))

    @unittest.skipUnless(LINUX, 'reads the real /proc/net/tcp')
    def test_the_real_table_names_our_own_socket(self):
        import socket
        server = socket.socket()
        server.bind(('127.0.0.1', 0))
        server.listen(1)
        client = socket.create_connection(server.getsockname())
        conn, addr = server.accept()
        with open('/proc/net/tcp') as handle:
            self.assertEqual(tcweb.tcp_peer_uid(handle.read(), addr, server.getsockname()[1]), os.getuid())
        for s in (client, conn, server):
            s.close()


class Names(unittest.TestCase):
    def test_names(self):
        for bad in ('', '.hidden', '../x', 'a/b', 'a\\b', 'a\x00b', 'x.crdownload', 'é' * 200):
            self.assertIsNone(tcweb.safe_name(bad), bad)
        self.assertEqual(tcweb.safe_name('GST return.pdf'), 'GST return.pdf')
        self.assertEqual(tcweb.unique_name('a.pdf', {'a.pdf', 'a (2).pdf'}), 'a (3).pdf')
        self.assertEqual(tcweb.unique_name('notes', {'notes'}), 'notes (2)')


# ---------- the root service, with root's actions faked ----------

class User:
    def __init__(self, uid, gid):
        self.pw_uid, self.pw_gid = uid, gid


class FakeSystem:
    def __init__(self, uid):
        self.web, self.kiosk = User(uid, 0), User(uid + 1, 0)
        self.active, self.calls, self.firewall_ok = False, [], True

    def mount_tmpfs(self, path, size_mb, uid=0, gid=0, mode='0755'):
        self.calls.append(('mount', os.path.basename(path), size_mb))
        os.makedirs(path, exist_ok=True)
        return True

    def umount(self, path):
        self.calls.append(('umount', os.path.basename(path)))

    def start_unit(self):
        self.calls.append(('start',))
        self.active = True
        return True

    def stop_unit(self):
        self.calls.append(('stop',))
        self.active = False

    def unit_active(self):
        return self.active

    def kill_web_user(self):
        self.calls.append(('kill',))

    def firewall(self, ports):
        self.calls.append(('firewall', tuple(ports)))
        return self.firewall_ok

    def open_url(self, url):
        self.calls.append(('open', url))
        return True


class FakeWindow(tcwindow.Compositor):
    name, supports_web = 'fake', True

    def __init__(self):
        self.front, self.focused = 'desk', False
        self.sandboxes, self.sandbox_fails = [], False

    def show_desk(self):
        self.front = 'desk'

    def show_web(self):
        self.front = 'web'

    def web_running(self):
        return self.front == 'web'

    def web_focused(self):
        return self.focused

    def sandbox_socket(self, path, gid):
        if self.sandbox_fails:
            raise tcwindow.NotAvailable('no security context')
        read_end, write_end = os.pipe()
        self.sandboxes.append((path, read_end, write_end))
        return write_end


class Clock:
    def __init__(self):
        self.now = time.time()

    def __call__(self):
        return self.now


class CtlCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.settings_path = base / 'web.json'
        self.settings_path.write_text(json.dumps(tcsettings.web_settings(settings())))
        owner, group = os.stat(self.tmp.name).st_uid, os.stat(self.tmp.name).st_gid
        self.system, self.window, self.clock = FakeSystem(owner), FakeWindow(), Clock()
        self.ctl = ctl_mod.Ctl(self.system, self.window, session=str(base / 'session'),
                               settings_path=str(self.settings_path), web_uid=owner, web_gid=group, clock=self.clock)
        self.files = base / 'session' / 'files'
        ctl_mod.SETTLE_SECONDS = 0
        self.token = base / 'web-token'

    def download(self, name, data=b'data', age=10):
        """A file the Web browser finished downloading."""
        path = self.files / name
        path.write_bytes(data)
        old = time.time() - age
        os.utime(path, (old, old))
        return path

    def kiosk(self, verb, args=None, body=None, size=0):
        return self.ctl.dispatch(self.system.kiosk.pw_uid, {'verb': verb, 'args': args or {}, 'size': size}, body)


class RootService(CtlCase):
    def test_not_available_with_cage_or_without_sites(self):
        cage = ctl_mod.Ctl(self.system, tcwindow.Cage(), session=str(Path(self.tmp.name) / 's2'),
                           settings_path=str(self.settings_path), web_uid=0, web_gid=0)
        self.assertFalse(cage.status()['available'])
        with self.assertRaises(tcweb.CtlError) as caught:
            cage.show()
        self.assertEqual(caught.exception.code, 'not-available')
        self.settings_path.write_text(json.dumps({'sites': []}))
        self.assertFalse(self.ctl.status()['available'])

    def test_show_starts_the_browser_then_opens_a_site_in_it(self):
        status = self.ctl.status()
        self.assertTrue(status['available'])
        self.assertEqual([s['id'] for s in status['sites']], ['tax', 'gst'])
        self.assertIsNone(status['sites'][0]['icon'])
        self.kiosk('show')
        env = (Path(self.tmp.name) / 'session' / 'env').read_text()
        self.assertEqual(env, f'TCWEB_START={tcsettings.WEB_TILES}\n')
        self.assertIn(('firewall', (80, 443)), self.system.calls)
        self.assertLess(self.system.calls.index(('firewall', (80, 443))), self.system.calls.index(('start',)))
        self.assertEqual(self.window.front, 'web')
        self.assertTrue(self.ctl.status()['open'])
        self.kiosk('show', {'site': 'gst'})
        self.assertIn(('open', 'https://sales.example.net/'), self.system.calls)
        self.assertEqual(self.system.calls.count(('start',)), 1)
        with self.assertRaises(tcweb.CtlError):
            self.kiosk('show', {'site': 'nope'})

    def test_a_site_from_the_start(self):
        self.kiosk('show', {'site': 'tax'})
        env = (Path(self.tmp.name) / 'session' / 'env').read_text()
        self.assertEqual(env, 'TCWEB_START=https://www.tax.example.org/login\n')

    def test_no_browser_without_its_firewall_rule(self):
        self.system.firewall_ok = False
        with self.assertRaises(tcweb.CtlError):
            self.kiosk('show')
        self.assertNotIn(('start',), self.system.calls)
        self.assertFalse(self.ctl.has_session())

    def test_a_file_from_drive_goes_in_and_is_not_a_download(self):
        answer, _ = self.kiosk('handover', {'name': 'reply.pdf'}, io.BytesIO(b'%PDF-1'), 6)
        self.assertEqual(answer['name'], 'reply.pdf')
        again, _ = self.kiosk('handover', {'name': 'reply.pdf'}, io.BytesIO(b'%PDF-2'), 6)
        self.assertEqual(again['name'], 'reply (2).pdf')         # never over a file already there
        self.assertEqual((self.files / 'reply.pdf').read_bytes(), b'%PDF-1')
        self.assertEqual(self.kiosk('downloads')[0]['downloads'], [])
        for name, size, code in (('../x', 1, 'bad-name'), ('.x', 1, 'bad-name'),
                                 ('big.zip', tcweb.HANDOVER_MAX + 1, 'too-large')):
            with self.assertRaises(tcweb.CtlError) as caught:
                self.kiosk('handover', {'name': name}, io.BytesIO(b'x'), size)
            self.assertEqual(caught.exception.code, code)
        with self.assertRaises(tcweb.CtlError):                  # fewer bytes than announced
            self.kiosk('handover', {'name': 'short.txt'}, io.BytesIO(b'ab'), 5)
        self.assertFalse((self.files / 'short.txt').exists())

    def test_downloads_are_listed_read_saved_and_deleted(self):
        self.kiosk('show')
        self.download('challan.pdf', b'PDF')
        (self.files / 'big.zip.crdownload').write_bytes(b'partial')
        listed = self.kiosk('downloads')[0]['downloads']
        self.assertEqual([(d['name'], d['size'], d['saved']) for d in listed], [('challan.pdf', 3, False)])
        fid = listed[0]['id']
        answer, stream = self.kiosk('download', {'id': fid})
        with stream:
            self.assertEqual(stream.read(), b'PDF')
        self.assertEqual(answer['size'], 3)
        self.assertEqual(self.ctl.status()['unsaved'], [{'id': fid, 'name': 'challan.pdf', 'size': 3}])
        self.kiosk('saved', {'id': fid})
        self.assertEqual(self.ctl.status()['unsaved'], [])          # unsaved = the downloads not saved
        self.assertTrue(self.kiosk('downloads')[0]['downloads'][0]['saved'])
        self.assertTrue((self.files / 'challan.pdf').exists())       # saved files stay until Close or the wipe
        self.download('ack.pdf')
        self.assertEqual(self.kiosk('delete-unsaved')[0]['deleted'], 1)
        self.assertFalse((self.files / 'ack.pdf').exists())
        self.assertTrue((self.files / 'challan.pdf').exists())
        with self.assertRaises(tcweb.CtlError):
            self.kiosk('download', {'id': 'h1'})

    def test_a_replaced_file_is_refused(self):
        self.kiosk('show')
        self.download('a.pdf', b'one')
        fid = self.kiosk('downloads')[0]['downloads'][0]['id']
        os.unlink(self.files / 'a.pdf')
        self.download('a.pdf', b'two', age=20)   # another file under the same name (even the same inode): a new id
        with self.assertRaises(tcweb.CtlError):
            self.kiosk('download', {'id': fid})

    @unittest.skipUnless(LINUX, 'links and folder descriptors')
    def test_a_link_is_never_followed(self):
        self.kiosk('show')
        secret = Path(self.tmp.name) / 'secret'
        secret.write_bytes(b'not for the Desk')
        os.symlink(secret, self.files / 'link.pdf')
        self.assertEqual(self.kiosk('downloads')[0]['downloads'], [])
        self.download('real.pdf')
        fid = self.kiosk('downloads')[0]['downloads'][0]['id']
        os.unlink(self.files / 'real.pdf')
        os.symlink(secret, self.files / 'real.pdf')
        with self.assertRaises(tcweb.CtlError):
            self.kiosk('download', {'id': fid})

    def test_close_waits_for_the_desk_to_save_then_wipes(self):
        self.kiosk('show')
        self.download('a.pdf')
        self.kiosk('close')
        self.assertEqual(self.window.front, 'desk')
        self.assertFalse(self.system.active)
        status = self.ctl.status()
        self.assertEqual((status['open'], status['ending'], len(status['unsaved'])), (False, 'close', 1))
        self.ctl.tick()
        self.assertTrue(self.ctl.has_session())             # the download waits for the Desk
        fid = status['unsaved'][0]['id']
        self.kiosk('saved', {'id': fid})
        self.ctl.tick()
        self.assertFalse(self.ctl.has_session())            # saved: the session is wiped
        self.assertIn(('kill',), self.system.calls)

    def test_close_with_nothing_unsaved_wipes_at_once(self):
        self.kiosk('show')
        self.kiosk('close')
        self.assertFalse(self.ctl.has_session())

    def test_idle_asks_the_desk_to_save_then_wipes(self):
        self.kiosk('show')
        self.window.focused = True
        self.download('a.pdf')
        self.clock.now += 14 * 60
        self.ctl.tick()                                      # input in the Web window keeps it alive
        self.window.focused = False                          # the person went back to the Desk
        self.clock.now += 14 * 60
        self.ctl.tick()
        self.assertIsNone(self.ctl.status()['ending'])
        self.clock.now += 61
        self.ctl.tick()
        self.assertEqual(self.ctl.status()['ending'], 'idle')
        self.assertFalse(self.system.active)                 # the browser stops at once
        self.assertEqual(self.window.front, 'desk')
        self.clock.now += 30
        self.ctl.tick()
        self.assertTrue(self.ctl.has_session())             # the Desk still has time to save
        self.clock.now += 31
        self.ctl.tick()
        self.assertFalse(self.ctl.has_session())            # unsaved downloads are deleted with the session

    def test_seat_idle_does_not_count_as_input(self):
        self.kiosk('show')
        self.window.focused = True
        self.kiosk('seat', {'idle': True})
        self.clock.now += 16 * 60
        self.ctl.tick()
        self.assertFalse(self.ctl.has_session())             # idle, nothing unsaved: wiped at once

    def test_the_seat_stays_idle_across_sessions(self):
        # swayidle reports the seat idle once; a session that starts (or ends) while nobody touches the seat must still
        # end by idle (the virtual PC, 11 December 2026).
        self.kiosk('seat', {'idle': True, 'seconds': 30})
        self.kiosk('show')
        self.window.focused = True
        self.clock.now += 15 * 60
        self.ctl.tick()
        self.assertFalse(self.ctl.has_session())
        self.kiosk('show')                                    # the seat is still idle: no hook in between
        self.clock.now += 15 * 60
        self.ctl.tick()
        self.assertFalse(self.ctl.has_session())
        self.kiosk('seat', {'idle': False})                   # someone is back: the Web window is in use again
        self.kiosk('show')
        self.clock.now += 15 * 60
        self.ctl.tick()
        self.assertTrue(self.ctl.has_session())

    def test_idle_counts_from_the_last_input_not_from_the_hook(self):
        start = self.clock.now
        self.kiosk('show')
        self.window.focused = True
        self.clock.now = start + 95
        self.ctl.tick()                                      # still in use: the last input is "now"
        self.clock.now = start + 100
        self.kiosk('seat', {'idle': True, 'seconds': 30})     # swayidle: nothing for 30 seconds
        self.clock.now = start + 70 + 15 * 60 - 1
        self.ctl.tick()
        self.assertTrue(self.ctl.has_session())
        self.clock.now = start + 70 + 15 * 60
        self.ctl.tick()
        self.assertFalse(self.ctl.has_session())             # 15 minutes after the last input, not after the hook
        self.kiosk('seat', {'idle': True, 'seconds': 'x'})   # a bad value counts as 0
        self.kiosk('seat', {'idle': False})

    def test_the_web_browser_gets_its_own_sandboxed_socket(self):
        self.kiosk('show')
        (path, read_end, write_end), = self.window.sandboxes
        self.assertEqual(path, os.path.join(self.ctl.session, 'wayland', 'wayland-web'))
        self.kiosk('show')                                    # one socket for the whole session
        self.assertEqual(len(self.window.sandboxes), 1)
        self.kiosk('end')
        with self.assertRaises(OSError):
            os.fstat(write_end)                               # closed at the wipe: sway stops accepting
        self.assertEqual(os.read(read_end, 1), b'')
        os.close(read_end)

    def test_the_socket_closes_before_the_session_folder_is_unmounted(self):
        # A listening socket on the session's folder keeps it busy (seen in the virtual PC, 11 December 2026).
        self.kiosk('show')
        (_, read_end, write_end), = self.window.sandboxes
        open_at_umount = []
        umount = self.system.umount

        def check(path):
            try:
                os.fstat(write_end)
                open_at_umount.append(path)
            except OSError:
                pass
            umount(path)
        self.system.umount = check
        self.kiosk('end')
        self.assertEqual(open_at_umount, [])
        os.close(read_end)

    def test_no_web_browser_without_its_sandboxed_socket(self):
        self.window.sandbox_fails = True
        with self.assertRaises(tcweb.CtlError) as caught:
            self.kiosk('show')
        self.assertEqual(caught.exception.code, 'failed')
        self.assertFalse(self.ctl.has_session())
        self.assertNotIn(('start',), self.system.calls)

    def test_a_browser_that_ends_by_itself_counts_as_close(self):
        self.kiosk('show')
        self.download('a.pdf')
        self.system.active = False
        self.ctl.tick()
        self.assertEqual(self.ctl.status()['ending'], 'close')
        self.assertEqual(self.window.front, 'desk')
        self.kiosk('show')                                    # the person opens it again: the files are still there
        self.assertIsNone(self.ctl.status()['ending'])
        self.assertEqual(len(self.ctl.status()['unsaved']), 1)

    def test_end_wipes_everything(self):
        self.kiosk('show')
        self.download('a.pdf')
        self.kiosk('end')
        self.assertFalse(self.ctl.has_session())
        self.assertEqual(self.ctl.status()['unsaved'], [])
        self.assertIn(('umount', 'files'), self.system.calls)
        self.assertIn(('umount', 'session'), self.system.calls)

    def test_kiosk_start_is_for_root_and_gives_a_new_token(self):
        with self.assertRaises(tcweb.CtlError) as caught:
            self.kiosk('kiosk-start')
        self.assertEqual(caught.exception.status, 403)
        old = tcweb.TOKEN
        tcweb.TOKEN = str(self.token)
        try:
            self.kiosk('show')
            self.ctl.dispatch(0, {'verb': 'kiosk-start'}, None)
            first = self.token.read_text()
            self.ctl.dispatch(0, {'verb': 'kiosk-start'}, None)
            self.assertNotEqual(first, self.token.read_text())
            self.assertGreaterEqual(len(first.strip()), 40)
        finally:
            tcweb.TOKEN = old
        self.assertFalse(self.ctl.has_session())


class RootActions(unittest.TestCase):
    """The real System's command handling (subprocess faked): pkill finding no process is not a failure."""

    def system(self, codes, logged):
        system = ctl_mod.System.__new__(ctl_mod.System)    # without the image's users
        system.web = User(990, 990)
        calls = iter(codes)

        def fake_run(command, **kwargs):
            return subprocess.CompletedProcess(command, next(calls), '', 'pkill: some error')
        self.addCleanup(setattr, ctl_mod.subprocess, 'run', ctl_mod.subprocess.run)
        self.addCleanup(setattr, ctl_mod, 'log', ctl_mod.log)
        ctl_mod.subprocess.run = fake_run
        ctl_mod.log = logged.append
        return system

    def test_no_process_to_stop_is_quiet(self):
        logged = []
        system = self.system([1, 0], logged)
        self.assertTrue(system.kill_web_user())     # exit 1: no process matched
        self.assertTrue(system.kill_web_user())     # exit 0: processes stopped
        self.assertEqual(logged, [])

    def test_a_real_failure_is_logged(self):
        for code in (2, 3):
            logged = []
            system = self.system([code], logged)
            self.assertFalse(system.kill_web_user())
            self.assertEqual(len(logged), 1)
            self.assertIn(f'exit {code}', logged[0])
        logged = []
        self.assertFalse(self.system([1], logged).firewall([443]))   # other commands: only 0 is success
        self.assertEqual(len(logged), 1)


# ---------- the helper the Desk calls ----------

class LocalClient:
    """The control socket, in-process: the helper's requests go to the real root service object."""

    def __init__(self, ctl, uid):
        self.ctl, self.uid = ctl, uid

    def call(self, verb, args=None, body=None, size=0):
        answer, stream = self.ctl.dispatch(self.uid, {'verb': verb, 'args': args or {}, 'size': size}, body)
        return answer, stream


class Helper(CtlCase):
    def setUp(self):
        super().setUp()
        origin_file = Path(self.tmp.name) / 'desk-origin'
        origin_file.write_text(ORIGIN + '\n')
        helper_mod.ORIGIN_FILE = str(origin_file)
        self.token.write_text('secret-token-123\n')
        self.peer = helper_mod.own_uid()

        class Handler(helper_mod.Handler):
            pass
        Handler.ctl = LocalClient(self.ctl, self.system.kiosk.pw_uid)
        Handler.token_path = str(self.token)
        Handler.peer_uid = staticmethod(lambda client, port: self.peer)
        self.server = helper_mod.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, body=None, origin=ORIGIN, token='secret-token-123', host=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        h = dict(headers or {})
        if origin:
            h['Origin'] = origin
        if token:
            h['X-Thinclient-Web-Token'] = token
        if host:
            conn.putrequest(method, path, skip_host=True)
            conn.putheader('Host', host)
            for k, v in h.items():
                conn.putheader(k, v)
            conn.putheader('Content-Length', '0')
            conn.endheaders()
        else:
            conn.request(method, path, body=body, headers=h)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data, dict(response.getheaders())

    def test_only_the_desk_from_the_kiosk_user_with_the_token(self):
        self.assertEqual(self.ask('GET', '/web/status')[0], 200)
        for kwargs in ({'origin': 'https://other.example.net'}, {'origin': None}, {'token': None},
                       {'token': 'wrong'}, {'host': 'localhost:%d' % self.port},
                       {'host': 'evil.example.com:%d' % self.port}):
            status, body, _ = self.ask('GET', '/web/status', **kwargs)
            self.assertEqual(status, 403, kwargs)
            self.assertEqual(json.loads(body)['error'], 'not-allowed')
        self.peer = 990                                       # another user on this machine
        self.assertEqual(self.ask('GET', '/web/status')[0], 403)

    def test_the_preflight_allows_the_desk_and_its_headers(self):
        status, _, headers = self.ask('OPTIONS', '/web/handover', token=None,
                                      headers={'Access-Control-Request-Method': 'POST'})
        self.assertEqual(status, 204)
        self.assertEqual(headers['Access-Control-Allow-Origin'], ORIGIN)
        self.assertIn('X-Thinclient-Web-Token', headers['Access-Control-Allow-Headers'])
        self.assertIn('Content-Type', headers['Access-Control-Allow-Headers'])
        self.assertIn('POST', headers['Access-Control-Allow-Methods'])
        self.assertEqual(headers['Access-Control-Allow-Private-Network'], 'true')
        self.assertEqual(self.ask('OPTIONS', '/web/status', origin='https://other.example.net', token=None)[0], 403)

    def test_the_whole_contract(self):
        status = json.loads(self.ask('GET', '/web/status')[1])
        self.assertEqual(set(status), {'available', 'open', 'sites', 'unsaved', 'ending'})
        self.assertEqual(set(status['sites'][0]), {'id', 'name', 'url', 'icon'})
        self.assertEqual(json.loads(self.ask('POST', '/web/show', body=b'{"site": "tax"}',
                                             headers={'Content-Type': 'application/json'})[1]), {'open': True})
        code, body, _ = self.ask('POST', '/web/handover?name=reply%20letter.pdf', body=b'%PDF',
                                 headers={'Content-Type': 'application/octet-stream'})
        self.assertEqual((code, json.loads(body)['name'], json.loads(body)['size']), (200, 'reply letter.pdf', 4))
        self.download('challan.pdf', b'CHALLAN')
        downloads = json.loads(self.ask('GET', '/web/downloads')[1])
        self.assertEqual([(d['name'], d['saved']) for d in downloads], [('challan.pdf', False)])
        self.assertEqual(set(downloads[0]), {'id', 'name', 'size', 'saved', 'time'})
        fid = downloads[0]['id']
        code, body, headers = self.ask('GET', f'/web/downloads/{fid}')
        self.assertEqual((code, body, headers['Content-Type']), (200, b'CHALLAN', 'application/octet-stream'))
        self.assertEqual(json.loads(self.ask('GET', '/web/status')[1])['unsaved'][0]['id'], fid)
        self.assertEqual(json.loads(self.ask('POST', f'/web/downloads/{fid}/saved')[1]), {'id': fid, 'saved': True})
        self.assertEqual(json.loads(self.ask('GET', '/web/status')[1])['unsaved'], [])
        self.assertEqual(json.loads(self.ask('POST', '/web/delete-unsaved')[1]), {'deleted': 0})
        self.assertEqual(json.loads(self.ask('POST', '/web/end', body=b'{}')[1]), {'open': False})
        self.assertFalse(self.ctl.has_session())

    def test_errors_carry_a_code_and_a_message(self):
        for method, path, body, status, code in (
                ('GET', '/web/downloads/d99', None, 404, 'no-such-file'),
                ('POST', '/web/handover?name=..%2Fx', b'x', 400, 'bad-name'),
                ('POST', '/web/show', b'not json', 400, 'bad-request'),
                ('POST', '/web/show', b'{"site": "nope"}', 404, 'unknown-site'),
                ('GET', '/nothing', None, 404, 'unknown')):
            got, data, _ = self.ask(method, path, body=body)
            answer = json.loads(data)
            self.assertEqual((got, answer['error']), (status, code), path)
            self.assertTrue(answer['message'])

    def test_a_file_over_100_mb_is_refused_before_it_is_read(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        conn.putrequest('POST', '/web/handover?name=big.zip')
        for k, v in (('Origin', ORIGIN), ('X-Thinclient-Web-Token', 'secret-token-123'),
                     ('Content-Length', str(tcweb.HANDOVER_MAX + 1))):
            conn.putheader(k, v)
        conn.endheaders()
        response = conn.getresponse()
        self.assertEqual((response.status, json.loads(response.read())['error']), (413, 'too-large'))
        conn.close()


# ---------- the token, through the kiosk's own extension ----------

class Token(unittest.TestCase):
    EXT = RFS / 'usr/share/thinclient/consent-extension'

    def test_the_extension_gives_the_token_to_the_desk_page_only(self):
        manifest = json.loads((self.EXT / 'manifest.json').read_text())
        main_world = [c for c in manifest['content_scripts'] if c.get('world') == 'MAIN']
        self.assertEqual([c['js'] for c in main_world], [['web-token.js']])
        self.assertEqual(main_world[0]['run_at'], 'document_start')
        background = (self.EXT / 'background.js').read_text()
        self.assertIn('origin !== deskOrigin', background)
        page = (self.EXT / 'web-token.js').read_text()
        self.assertIn('window.thinclientWebToken', page)
        self.assertIn('e.source !== window', page)
        # the extension's identity did not change (the kiosk policy allows it by its id)
        key = base64.b64decode(manifest['key'])
        eid = ''.join(chr(97 + int(c, 16)) for c in hashlib.sha256(key).hexdigest()[:32])
        self.assertEqual(eid, tcsettings.CONSENT_EXTENSION_ID)

    def test_the_native_helper_answers_with_the_token(self):
        with tempfile.TemporaryDirectory() as d:
            token = Path(d) / 'web-token'
            token.write_text('abc123\n')
            env = dict(os.environ, THINCLIENT_WEB_TOKEN=str(token), THINCLIENT_CONSENT_SOCK=str(Path(d) / 'none'))
            msg = json.dumps({'type': 'web-token'}).encode()
            done = subprocess.run([sys.executable, str(RFS / 'usr/local/sbin/thinclient-consent-host')],
                                  input=struct.pack('=I', len(msg)) + msg, capture_output=True, env=env, timeout=20)
            size = struct.unpack('=I', done.stdout[:4])[0]
            self.assertEqual(json.loads(done.stdout[4:4 + size]), {'type': 'web-token', 'token': 'abc123'})


# ---------- the definitions that only the virtual PC can run ----------

class Definitions(unittest.TestCase):
    def unit(self, name):
        return (RFS / 'etc/systemd/system' / name).read_text()

    def test_the_web_browser_runs_in_its_sandbox(self):
        unit = self.unit('thinclient-web.service')
        for line in ('User=tcweb', 'ProtectHome=tmpfs', 'ProtectSystem=strict', 'NoNewPrivileges=yes',
                     'DevicePolicy=closed', 'KillMode=control-group',
                     'BindReadOnlyPaths=/etc/thinclient-web/policy:/etc/chromium/policies/managed',
                     'BindReadOnlyPaths=/etc/thinclient-web/hosts:/etc/hosts',
                     'BindPaths=/run/thinclient-web/session/files:/home/tcweb/Files'):
            self.assertIn(line, unit)
        for hidden in ('/run/thinclient ', '/run/user', '/run/cups', '/etc/thinclient ', '/media'):
            self.assertIn('-' + hidden.strip(), unit)
        settings_lines = [line.split('=')[0] for line in unit.splitlines() if not line.startswith('#')]
        self.assertNotIn('RestrictNamespaces', settings_lines)   # Chromium's own sandbox needs user namespaces
        self.assertNotIn('PrivateUsers', settings_lines)
        self.assertNotIn('[Install]', unit)                   # started by the root service only
        self.assertIn('localhost', (RFS / 'etc/thinclient-web/hosts').read_text())
        # Chromium's own folders in the profile: the home folder is not writable, and without them Chromium stops at
        # start (crashpad: "--database is required"; the virtual PC, 11 December 2026). The second process that hands a
        # site to the running browser uses the same ones.
        for key, value in ctl_mod.web_xdg().items():
            self.assertIn(f'{key}={value}', unit)
            self.assertTrue(value.startswith('/home/tcweb/.profile-web/'))
        launcher = (RFS / 'usr/local/bin/thinclient-web-browser').read_text()
        self.assertIn('--app="$start"', launcher)
        self.assertIn('/etc/thinclient-web/flags', launcher)

    def test_the_root_service_shares_its_mounts(self):
        unit = self.unit('thinclient-web-ctl.service')
        for namespace in ('ProtectSystem', 'PrivateTmp', 'ProtectHome', 'PrivateMounts'):
            self.assertNotIn(namespace + '=', unit)
        helper = self.unit('thinclient-web-helper.service')
        self.assertIn('User=kiosk', helper)

    def test_every_kiosk_start_wipes_the_web_session(self):
        self.assertIn('ExecStartPre=-+/usr/local/sbin/thinclient-web-ctl kiosk-start',
                      self.unit('thinclient-kiosk.service'))

    def test_the_build_makes_the_user_and_enables_the_services(self):
        script = (MODULE / 'customize.sh').read_text()
        self.assertIn('--no-create-home --home-dir /home/tcweb --shell /usr/sbin/nologin', script)
        self.assertIn('systemctl enable thinclient-web-ctl.service thinclient-web-helper.service', script)
        self.assertNotIn('thinclient-web.service', script.replace('thinclient-web.service.d', ''))

    def test_the_web_extension_is_the_one_the_policy_allows(self):
        ext = RFS / 'usr/share/thinclient/web-extension'
        manifest = json.loads((ext / 'manifest.json').read_text())
        key = base64.b64decode(manifest['key'])
        eid = ''.join(chr(97 + int(c, 16)) for c in hashlib.sha256(key).hexdigest()[:32])
        self.assertEqual(eid, tcsettings.WEB_EXTENSION_ID)
        self.assertNotIn('nativeMessaging', manifest['permissions'])
        self.assertFalse((ext / 'sites.json').exists())        # written from the signed settings only

    def test_the_rendered_image_has_the_web_files(self):
        with tempfile.TemporaryDirectory() as d:
            tc.render(tc.check_profile({'web': {'sites': SITES}}), d, 'dev')
            root = Path(d) / 'rootfs'
            for rel in ('usr/local/sbin/thinclient-web-ctl', 'usr/local/sbin/thinclient-web-helper',
                        'usr/local/lib/thinclient/tcweb.py', 'usr/local/lib/thinclient/tcwindow.py',
                        'etc/thinclient-web/policy/web.json', 'usr/share/thinclient/web/tiles.html'):
                self.assertTrue((root / rel).is_file(), rel)
            config = (root / 'usr/share/thinclient/web/config.js').read_text()
            self.assertIn('"tax"', config)
            self.assertFalse(list(root.rglob('__pycache__')))


# ---------- the Web extension's window rules, run in Node against a fake browser ----------

EXTENSION_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, scenario] = process.argv.slice(2);
const code = fs.readFileSync(script, 'utf8');
const SITES = {hosts: ['tax.example.org', 'pay.example.net'], tiles: 'file:///usr/share/thinclient/web/tiles.html'};

function world(store, tabs) {
  const ev = () => { const l = []; return {addListener: (f) => l.push(f), fire: (...a) => l.forEach((f) => f(...a))}; };
  const T = new Map(), W = new Map();
  const removed = [];
  const chrome = {runtime: {lastError: undefined, getURL: (p) => 'chrome-extension://x/' + p},
    storage: {session: {get: (k, cb) => setImmediate(() => cb(Object.assign({}, store))), set: (o) => Object.assign(store, o)}},
    tabs: {onCreated: ev(), onUpdated: ev(),
      remove: (id, cb) => { const t = T.get(id); if (t) { T.delete(id); removed.push(id); const w = W.get(t.windowId);
        w.tabs = w.tabs.filter((x) => x !== id); if (!w.tabs.length) { W.delete(w.id); chrome.windows.onRemoved.fire(w.id); } }
        cb && cb(); },
      update: (id, o, cb) => { if (T.has(id)) Object.assign(T.get(id), o); cb && cb(); },
      query: (q, cb) => setImmediate(() => cb([...T.values()])),
      goBack: (id, cb) => { chrome.runtime.lastError = {message: 'no history'}; cb && cb(); chrome.runtime.lastError = undefined; }},
    windows: {onRemoved: ev(),
      get: (id, o, cb) => setImmediate(() => cb(W.has(id) ? {id, tabs: W.get(id).tabs.map((x) => T.get(x))} : null)),
      update: (id, o, cb) => { cb && cb(); },
      create: (o, cb) => { const id = 100 + W.size; const t = T.get(o.tabId); const old = W.get(t.windowId);
        old.tabs = old.tabs.filter((x) => x !== t.id); W.set(id, {id, tabs: [t.id]}); t.windowId = id; cb && cb({id}); }},
    webNavigation: {onErrorOccurred: ev()}};
  const add = (t) => { T.set(t.id, t); if (!W.has(t.windowId)) W.set(t.windowId, {id: t.windowId, tabs: []});
    W.get(t.windowId).tabs.push(t.id); };
  tabs.forEach(add);
  const open = (t) => { add(t); chrome.tabs.onCreated.fire(Object.assign({}, t, {pendingUrl: t.url})); };
  const ctx = {chrome, fetch: async () => ({json: async () => SITES}), URL, setImmediate, Date, Map, Set, Promise};
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  return {chrome, T, W, removed, open, store};
}
const settle = () => new Promise((r) => setTimeout(r, 30));

(async () => {
  const out = {};
  const MAIN = {id: 1, windowId: 1, url: SITES.tiles};
  if (scenario === 'awake') {
    const w = world({}, [MAIN]);
    await settle();
    w.open({id: 2, windowId: 2, openerTabId: 1, url: 'about:blank'});          // a site opens its sign-in window
    await settle();
    const t2 = Object.assign(w.T.get(2), {url: 'https://pay.example.net/login'});
    w.chrome.tabs.onUpdated.fire(2, {url: t2.url}, t2);
    await settle();
    out.second = w.store.second;
    w.open({id: 3, windowId: 3, url: 'chrome://newtab/'});                     // Ctrl+N in the sign-in window
    w.open({id: 4, windowId: 2, url: ''});                                      // Ctrl+T in the sign-in window
    w.open({id: 5, windowId: 1, url: ''});                                      // Ctrl+T in the first window
    w.open({id: 6, windowId: 6, openerTabId: 2, url: 'https://pay.example.net/other'});   // a third site window
    await settle();
    w.open({id: 7, windowId: 7, url: 'https://www.tax.example.org/'});         // the Desk asks for a site
    await settle();
    out.removed = w.removed; out.windows = [...w.W.keys()]; out.main = w.store.main; out.mainUrl = w.T.get(1).url;
  } else {
    // The worker was stopped; the Ctrl+N in the site's window wakes it, before the state is read back.
    const w = world({main: {win: 1, tab: 1}, second: {win: 2, tab: 2}},
                    [MAIN, {id: 2, windowId: 2, openerTabId: 1, url: 'https://pay.example.net/login'}]);
    w.open({id: 3, windowId: 3, url: ''});
    await settle();
    out.removed = w.removed; out.windows = [...w.W.keys()]; out.main = w.store.main; out.second = w.store.second;
  }
  console.log(JSON.stringify(out));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class WebExtensionWindows(unittest.TestCase):
    """The owner's rule (11 December 2026, "block it"): a new window or tab that no page opened closes at once, from
    whichever window is in front; the windows a site opens itself stay (one second window)."""
    SCRIPT = RFS / 'usr/share/thinclient/web-extension/background.js'

    def run_scenario(self, name):
        with tempfile.TemporaryDirectory() as d:
            harness = Path(d) / 'harness.js'
            harness.write_text(EXTENSION_HARNESS, encoding='utf-8')
            done = subprocess.run(['node', str(harness), str(self.SCRIPT), name], capture_output=True, text=True,
                                  timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:600])
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_only_the_windows_a_site_opens_stay(self):
        out = self.run_scenario('awake')
        self.assertEqual(out['second'], {'win': 2, 'tab': 2})                 # the site's sign-in window stays
        self.assertEqual(sorted(out['removed']), [3, 4, 5, 6, 7])             # Ctrl+N, Ctrl+T, a third window
        self.assertEqual(sorted(out['windows']), [1, 2])
        self.assertEqual(out['main'], {'win': 1, 'tab': 1})
        self.assertEqual(out['mainUrl'], 'https://www.tax.example.org/')     # the Desk's request, in the first window

    def test_a_new_window_that_wakes_the_worker_is_closed(self):
        # Seen on the virtual PC (11 December 2026): Ctrl+N in the site's window after a quiet minute was taken for the
        # first window and stayed, with tabs and an address bar.
        out = self.run_scenario('asleep')
        self.assertEqual(out['removed'], [3])
        self.assertEqual(sorted(out['windows']), [1, 2])
        self.assertEqual(out['main'], {'win': 1, 'tab': 1})
        self.assertEqual(out['second'], {'win': 2, 'tab': 2})

if __name__ == '__main__':
    unittest.main()
