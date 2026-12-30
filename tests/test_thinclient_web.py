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
import re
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
os.environ.setdefault('TC_WEB_NEVER', str(ROOT / 'tests/fixtures/thinclient_web_never.json'))  # P374: an image needs its never-list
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
        self.assertEqual(s['web']['idle_minutes'], 60)   # 60 since the session lock (owner, 21 December 2026)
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

    def test_the_sites_hosts_are_allowed_over_secure_websockets_too(self):
        # Owner, 19 December 2026: WhatsApp Web went back to its QR code after the scan; it keeps its session over
        # wss://web.whatsapp.com/ws/chat. The same hosts, nothing else: no ws://, no other scheme, no new host.
        policy = tcsettings.web_policy(settings())
        hosts = tcsettings.web_hosts(settings())
        allow = policy['URLAllowlist']
        self.assertEqual([a for a in allow if a.startswith('wss://')], ['wss://' + h for h in hosts])
        self.assertEqual([a for a in allow if a.startswith('https://')], ['https://' + h for h in hosts])
        self.assertFalse([a for a in allow if a.startswith(('ws://', 'http://', 'blob:', '*'))])
        self.assertEqual(len(allow), 2 * len(hosts) + 3, 'the two schemes per host, the tab page, about:blank, ours')
        self.assertIn('*', policy['URLBlocklist'], 'everything else stays refused')
        # no leading dot: like the https entries, each covers its host's subdomains (whatsapp.net: *.whatsapp.net)
        self.assertFalse([a for a in allow if a.startswith(('wss://.', 'https://.'))])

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

    def test_no_flag_or_policy_turns_off_passkeys_by_phone(self):
        # Owner, 20 December 2026: "make sure the user gets passkey prompt on the Bluetooth if the website supports".
        # Chromium 156 on Linux has no switch for the phone (hybrid) passkey prompt: it is on whenever a Bluetooth
        # adapter is found (device/fido/public/features.cc has no hybrid feature; fido_request_handler_base.cc drops
        # hybrid only when no adapter is present). So no window may turn it off by a flag or a policy, and the tunnel
        # the phone and the PC meet through (wss on 443) must stay among the Web app's ports.
        s = settings()
        launches = {'desk': tcsettings.chromium_flags(s), 'desk without consent': tcsettings.chromium_flags(s, False),
                    'web': tcsettings.web_flags(s)}
        for name, flags in launches.items():
            off = [f for f in flags if f.startswith(('--disable-features=', '--disable-blink-features='))]
            for word in ('webauthn', 'webauthentication', 'cable', 'hybrid', 'fido', 'bluetooth', 'passkey'):
                self.assertFalse(any(word in f.lower() for f in off), f'{name}: {off} turns off {word}')
            self.assertFalse(any(f.startswith('--disable-bluetooth') for f in flags), name)
        for name, policy in (('desk', tcsettings.chromium_policy(s)), ('web', tcsettings.web_policy(s))):
            # P310 review (20 December 2026): the Web Bluetooth guard is the one Bluetooth policy allowed; it covers the
            # Web Bluetooth API only (phone passkeys ask the adapter directly, device/fido).
            for key in set(policy) - {'DefaultWebBluetoothGuardSetting'}:
                for word in ('WebAuthn', 'WebAuthentication', 'Bluetooth', 'Passkey', 'SecurityKey'):
                    self.assertNotIn(word, key, f'{name} policy {key}')
        self.assertIn(443, s['web']['ports'])

    def test_the_settings_become_the_web_files(self):
        files = tcsettings.files(settings(memory_max_mb=900))
        web = {rel for rel, (_t, group) in files.items() if group == 'web'}
        self.assertEqual(web, {'etc/thinclient-web/flags', 'etc/thinclient-web/policy/web.json',
                               'etc/thinclient-web/web.json',
                               'etc/systemd/system/thinclient-web.service.d/memory.conf',
                               'usr/share/thinclient/web/config.js', 'usr/share/thinclient/web-extension/sites.json'})
        self.assertEqual(files['etc/systemd/system/thinclient-web.service.d/media.conf'][0], '')   # no tick: no devices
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


class CameraAndMicrophone(unittest.TestCase):
    """Camera and microphone for the sites the admin ticks (owner, 23 and 24 December 2026): those sites and their
    addresses get them with no question; every other site is refused with no question."""

    def test_off_by_default_no_question_for_anyone(self):
        s = settings()
        policy = tcsettings.web_policy(s)
        self.assertEqual(s['web']['media_sites'], [])
        self.assertIs(policy['AudioCaptureAllowed'], False)
        self.assertIs(policy['VideoCaptureAllowed'], False)
        self.assertEqual(policy['AudioCaptureAllowedUrls'], [])
        self.assertEqual(policy['VideoCaptureAllowedUrls'], [])
        self.assertEqual(tcsettings.files(s)['etc/systemd/system/thinclient-web.service.d/media.conf'][0], '')
        self.assertNotIn('media_sites', tc.settings_file(tc.check_profile(
            {'desk_url': DESK, 'web': {'sites': SITES}}), 1).get('web', {}))

    def test_a_ticked_site_and_its_addresses(self):
        s = settings(media_sites=['gst'])
        policy = tcsettings.web_policy(s)
        want = ['https://[*.]sales.example.net', 'https://[*.]pay.example.net']
        self.assertEqual(policy['AudioCaptureAllowedUrls'], want)
        self.assertEqual(policy['VideoCaptureAllowedUrls'], want)
        self.assertIs(policy['AudioCaptureAllowed'], False, 'every other site: refused without a question')
        rel = 'etc/systemd/system/thinclient-web.service.d/media.conf'
        drop, group = tcsettings.files(s)[rel]
        self.assertEqual(group, 'webmedia')
        for line in ('DeviceAllow=char-alsa rw', 'DeviceAllow=char-video4linux rw'):
            self.assertIn(line, drop)
        # an open Web window gets them at once, without a restart, and loses them again when the tick goes
        self.assertEqual(tcsettings.web_media_command(s), [
            'systemctl', 'set-property', '--runtime', 'thinclient-web.service', 'DeviceAllow=',
            'DeviceAllow=char-drm rw', 'DeviceAllow=char-alsa rw', 'DeviceAllow=char-video4linux rw'])
        self.assertEqual(tcsettings.web_media_command(settings())[-2:], ['DeviceAllow=', 'DeviceAllow=char-drm rw'])
        unit = (RFS / 'etc/systemd/system/thinclient-web.service').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'^DeviceAllow=(.+)$', unit, re.M), list(tcsettings.WEB_DEVICES_BASE),
                         "web_media_command puts back exactly the unit's own devices")
        self.assertIn('\nDevicePolicy=closed\n', unit, 'the groups open nothing by themselves')
        self.assertIn('\nSupplementaryGroups=audio video\n', unit)
        self.assertEqual(tcsettings.web_policy(settings())['AudioCaptureAllowedUrls'], [])

    def test_the_ticks_are_checked(self):
        for bad in (['nope'], ['gst', 'gst'], 'gst', [1], ['gst'] * 101, None):
            with self.assertRaises(tcsettings.SettingsError, msg=repr(bad)):
                settings(media_sites=bad)
        self.assertEqual(tcsettings.LIMITS['web.media_sites'], (0, 100))   # P374: 20 before

    def test_the_tick_is_a_key_of_the_group_not_of_each_site(self):
        """An image that does not know a key of a group leaves it out and takes the file (P222); a key it does not
        know inside a site refuses the whole file. So the ticks are web.media_sites, not a key of each site."""
        ignored = []
        tcsettings.merged({'web': {'sites': [], 'media_sites': [], 'newer_key': 1}}, ignored)
        self.assertEqual(ignored, ['web.newer_key'])
        with self.assertRaises(tcsettings.SettingsError):
            settings(sites=[dict(SITES[0], media=True)])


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
        self.front, self.focused, self.tops = 'desk', False, []
        self.sandboxes, self.sandbox_fails = [], False
        self.open_sites, self.pending, self.activated, self.expected, self.resets = set(), set(), [], [], 0
        self.set_tops, self.top_resets = [], 0

    def set_top(self, top):
        self.set_tops.append(top)
        self.top_now = top
        return True

    def reset_top(self):
        self.top_resets += 1

    def activate(self, site):
        if site in self.open_sites:
            self.activated.append(site)
            return True
        return False

    def is_open(self, site):
        return site in self.pending

    def expect(self, site):
        self.expected.append(site)

    def reset_tabs(self):
        self.resets += 1

    def show_desk(self):
        self.front = 'desk'

    def show_web(self, top=None):
        self.front = 'web'
        self.tops.append(top)
        if top is not None:
            self.top_now = top

    def web_running(self):
        return self.front == 'web'

    def web_shown(self):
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
        # The idle tests count with 15 minutes (the default until the session lock made it 60): the logic is the same.
        self.settings_path.write_text(json.dumps(tcsettings.web_settings(settings(idle_minutes=15))))
        owner, group = os.stat(self.tmp.name).st_uid, os.stat(self.tmp.name).st_gid
        self.system, self.window, self.clock = FakeSystem(owner), FakeWindow(), Clock()
        self.ctl = ctl_mod.Ctl(self.system, self.window, session=str(base / 'session'),
                               settings_path=str(self.settings_path), web_uid=owner, web_gid=group, clock=self.clock)
        self.files = base / 'session' / 'files'
        ctl_mod.SETTLE_SECONDS = 0
        self.token = base / 'web-token'
        # A kiosk start writes the Desk's new token: in the test's folder, never /run/thinclient (no right there on CI).
        old_token = tcweb.TOKEN
        tcweb.TOKEN = str(self.token)
        self.addCleanup(setattr, tcweb, 'TOKEN', old_token)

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
        self.assertEqual(env, f'TCWEB_START={tcsettings.WEB_STRIP}\n')       # P257: the tab strip first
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
        self.assertEqual(env, f'TCWEB_START={tcsettings.WEB_STRIP}#open=tax\n')   # P257: the site as the first tab

    def test_a_site_already_open_comes_to_the_front_and_is_not_opened_again(self):
        # P257: the Desk's menu on an open site brings its tab to the front; a new site gets its own window
        self.kiosk('show')
        self.window.open_sites = {'gst'}
        self.kiosk('show', {'site': 'gst'})
        self.assertEqual(self.window.activated, ['gst'])
        self.assertNotIn(('open', 'https://sales.example.net/'), self.system.calls)
        self.kiosk('show', {'site': 'tax'})
        self.assertEqual(self.window.expected, ['tax'])
        self.assertIn(('open', 'https://www.tax.example.org/login'), self.system.calls)
        self.window.pending = {'tax'}                # on its way: not opened twice
        self.kiosk('show', {'site': 'tax'})
        self.assertEqual(self.system.calls.count(('open', 'https://www.tax.example.org/login')), 1)

    def test_the_strip_asks_for_a_site(self):
        self.assertEqual(self.window.on_open, self.ctl.open_from_strip)
        self.ctl.open_from_strip('tax')              # no Web browser yet: nothing
        self.assertNotIn(('open', 'https://www.tax.example.org/login'), self.system.calls)
        self.kiosk('show')
        self.ctl.open_from_strip('tax')
        self.assertIn(('open', 'https://www.tax.example.org/login'), self.system.calls)
        self.ctl.open_from_strip('nope')             # not in the settings: nothing
        self.assertEqual(len([c for c in self.system.calls if c[0] == 'open']), 1)

    def test_the_wipe_forgets_the_tabs(self):
        self.kiosk('show')
        self.kiosk('end')
        self.assertGreaterEqual(self.window.resets, 1)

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

    def test_ctrl_backquote_in_the_web_window_goes_to_the_desk(self):
        # 20 December 2026: tcwindow hands on Ctrl+` (from 25 December 2026; Ctrl+Tab from 24, Alt+Tab from 20 December
        # 2026) from a Web window; the Web window is hidden, "switched" goes up
        self.assertEqual(self.ctl.status()['switched'], 0)
        self.assertFalse(self.window.on_switch())           # no Web browser: nothing to leave
        self.kiosk('show')
        self.assertEqual(self.window.front, 'web')
        self.assertTrue(self.window.on_switch())
        self.assertEqual((self.window.front, self.ctl.status()['switched'], self.ctl.status()['open']), ('desk', 1, True))
        self.kiosk('show')
        self.window.on_switch()
        self.assertEqual(self.ctl.status()['switched'], 2)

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

    def test_the_desk_shows_and_hides_the_web_window_with_its_pages_kept(self):
        # P231 (owner, 12 December 2026): "Web" shows it under the Desk bar; another app hides it; nothing ends
        self.kiosk('show', {'top': 60})
        self.assertEqual((self.window.front, self.window.tops), ('web', [60]))
        self.assertTrue(self.ctl.status()['shown'])
        self.download('a.pdf')
        self.kiosk('desk')
        self.assertEqual(self.window.front, 'desk')
        status = self.ctl.status()
        self.assertEqual((status['open'], status['shown'], status['ending'], len(status['unsaved'])),
                         (True, False, None, 1))
        self.assertTrue(self.system.active)                 # the browser keeps running: its pages stay
        self.kiosk('show')
        self.assertEqual(self.system.calls.count(('start',)), 1)
        self.assertEqual(self.window.tops, [60, None])       # no height given: the last one stays (tcwindow)

    def test_there_is_no_close_any_more(self):
        # the Web bar and its Close are gone: a session ends at sign-out, idle, or when its last window closes
        self.kiosk('show')
        with self.assertRaises(tcweb.CtlError) as caught:
            self.kiosk('close')
        self.assertEqual(caught.exception.status, 404)
        self.assertTrue(self.system.active)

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

    def test_an_idle_seat_does_not_outlive_a_kiosk_restart(self):
        # 28 December 2026: the new swayidle sends nothing in its first 30 s; a stale "idle" must not end the next session
        self.kiosk('seat', {'idle': True, 'seconds': 30})
        old, tcweb.TOKEN = tcweb.TOKEN, str(self.token)
        try:
            self.ctl.dispatch(0, {'verb': 'kiosk-start'}, None)
        finally:
            tcweb.TOKEN = old
        self.kiosk('show')
        self.window.focused = True
        self.clock.now += 20 * 60
        self.ctl.tick()
        self.assertTrue(self.ctl.has_session())               # in use in the Web window all along
        self.kiosk('seat', {'idle': True, 'seconds': 30})
        self.clock.now += 15 * 60
        self.ctl.tick()
        self.assertFalse(self.ctl.has_session())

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
        self.ctl.dispatch(0, {'verb': 'saved', 'args': {'id': self.ctl.status()['unsaved'][0]['id']}}, None)
        self.ctl.tick()
        self.assertFalse(self.ctl.has_session())            # saved: wiped, as Close did before
        self.kiosk('show')
        self.download('a.pdf')
        self.system.active = False
        self.ctl.tick()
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
        self.assertEqual(set(status), {'available', 'open', 'shown', 'sites', 'unsaved', 'ending', 'switched'})
        self.assertEqual(set(status['sites'][0]), {'id', 'name', 'url', 'icon'})
        self.assertEqual(json.loads(self.ask('POST', '/web/show', body=b'{"site": "tax", "top": 66}',
                                             headers={'Content-Type': 'application/json'})[1]), {'open': True})
        self.assertEqual(self.window.tops[-1], 66)
        self.assertTrue(json.loads(self.ask('GET', '/web/status')[1])['shown'])
        self.assertEqual(json.loads(self.ask('POST', '/web/hide')[1]), {'shown': False})
        self.assertEqual(self.window.front, 'desk')
        self.assertFalse(json.loads(self.ask('GET', '/web/status')[1])['shown'])
        self.assertTrue(json.loads(self.ask('GET', '/web/status')[1])['open'])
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
                ('POST', '/web/show', b'{"top": 23}', 400, 'bad-request'),
                ('POST', '/web/show', b'{"top": 401}', 400, 'bad-request'),
                ('POST', '/web/show', b'{"top": 44.5}', 400, 'bad-request'),
                ('POST', '/web/show', b'{"top": "44"}', 400, 'bad-request'),
                ('POST', '/web/show', b'{"top": true}', 400, 'bad-request'),
                ('POST', '/web/close', b'', 404, 'unknown'),
                ('GET', '/nothing', None, 404, 'unknown')):
            got, data, _ = self.ask(method, path, body=body)
            answer = json.loads(data)
            self.assertEqual((got, answer['error']), (status, code), path)
            self.assertTrue(answer['message'])

    def test_the_desk_reports_its_top_row_without_a_show(self):
        # POST /web/top (29 December 2026): the Desk's row height, zoom included, without showing, hiding or starting
        # the Web app; whole numbers only, clamped to 24-400; nothing else in the body; the same proof as /web/show
        json_type = {'Content-Type': 'application/json'}
        for body, kept in ((b'{"top": 83}', 83), (b'{"top": 10}', tcwindow.TOP_MIN), (b'{"top": 4000}', tcwindow.TOP_MAX)):
            code, data, _ = self.ask('POST', '/web/top', body=body, headers=json_type)
            self.assertEqual((code, json.loads(data)), (200, {'ok': True}), body)
            self.assertEqual(self.window.set_tops[-1], kept, body)
        self.assertEqual(self.window.front, 'desk')                     # nothing shown
        self.assertEqual(self.window.tops, [])
        self.assertFalse(json.loads(self.ask('GET', '/web/status')[1])['open'])     # nothing started
        for body in (b'{"top": 44.5}', b'{"top": "44"}', b'{"top": true}', b'{"top": null}', b'{}', b'',
                     b'{"top": 44, "site": "tax"}', b'{"top": 44, "show": true}', b'[44]', b'not json'):
            code, data, _ = self.ask('POST', '/web/top', body=body, headers=json_type)
            self.assertEqual((code, json.loads(data)['error']), (400, 'bad-request'), body)
        for kwargs in ({'origin': 'https://other.example.net'}, {'origin': None}, {'token': None},
                       {'token': 'wrong'}, {'host': 'evil.example.com:%d' % self.port}):
            code, data, _ = self.ask('POST', '/web/top', body=b'{"top": 90}', **kwargs)
            self.assertEqual((code, json.loads(data)['error']), (403, 'not-allowed'), kwargs)
        self.peer = 990                                                 # another user on this machine
        self.assertEqual(self.ask('POST', '/web/top', body=b'{"top": 90}')[0], 403)
        self.assertEqual(len(self.window.set_tops), 3)                  # none of the refused ones reached the window

    def test_a_report_during_a_slow_show_is_the_newer_number(self):
        # review of 2cd722055: the Desk zoomed while the Web app was starting; its report waits for the show, so the
        # click's older number never overwrites it (the Desk does not repeat an unchanged number)
        entered, release = threading.Event(), threading.Event()
        plain = self.window.show_web

        def slow(top=None):
            entered.set()
            release.wait(5)
            plain(top)
        self.window.show_web = slow
        shown = threading.Thread(target=self.ctl.show, args=(None, 60))
        shown.start()
        self.assertTrue(entered.wait(5))
        reported = threading.Thread(target=self.ctl.set_top, args=(83,))
        reported.start()
        reported.join(0.3)
        self.assertTrue(reported.is_alive())                            # waits for the show
        self.assertEqual(self.window.set_tops, [])
        release.set()
        shown.join(5)
        reported.join(5)
        self.assertEqual((self.window.tops, self.window.set_tops, self.window.top_now), ([60], [83], 83))

    def test_the_top_row_goes_back_to_the_start_height_when_the_session_ends(self):
        self.ask('POST', '/web/top', body=b'{"top": 83}')
        self.assertEqual(self.window.top_resets, 0)
        self.assertEqual(json.loads(self.ask('POST', '/web/end', body=b'{}')[1]), {'open': False})
        self.assertEqual(self.window.top_resets, 1)                     # the Desk's sign-out
        self.ctl.dispatch(0, {'verb': 'kiosk-start'}, None)
        self.assertEqual(self.window.top_resets, 2)                     # a new kiosk start
        with self.assertRaises(ctl_mod.CtlError):
            self.ctl.dispatch(self.system.kiosk.pw_uid, {'verb': 'top', 'args': {'top': '44'}}, None)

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
        main_world = [c for c in main_world if 'web-token.js' in c['js']]   # P281's bluetooth-main.js has its own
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

    def test_the_web_browser_finds_the_bluetooth_adapter_for_passkeys_by_phone(self):
        # Owner, 20 December 2026: a site's passkey prompt offers "use a phone or tablet" only when Chromium finds a
        # Bluetooth adapter, through BlueZ on the system bus (Debian's BlueZ answers every user on the bus).
        unit = self.unit('thinclient-web.service')
        hidden = ' '.join(line for line in unit.splitlines() if line.startswith('InaccessiblePaths='))
        self.assertNotIn('/run/dbus', hidden)
        self.assertIn('-/run/user', hidden)                    # the rest stays hidden
        families = [line for line in unit.splitlines() if line.startswith('RestrictAddressFamilies=')]
        self.assertIn('AF_UNIX', families[0])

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
        # P310: native messaging for one helper only (the shared Bluetooth for a site's passkey): the policy allows no
        # other, and the helper's folder holds nothing else.
        self.assertIn('nativeMessaging', manifest['permissions'])
        policy = tcsettings.web_policy(settings())
        self.assertEqual(policy['NativeMessagingAllowlist'], ['in.unformat.thinclient_webbt'])
        self.assertEqual(policy['NativeMessagingBlocklist'], ['*'])
        background = (ext / 'background.js').read_text()
        # the passkey's ask (P310), the counts of refused addresses (P374), "Ask admin to allow" (27 December 2026) and
        # the person's colour (P198, 28 December 2026) and the fault watch's word (P198, 29 December 2026), all to
        # that one helper
        self.assertEqual(background.count('sendNativeMessage('), 5)
        self.assertEqual(background.count("sendNativeMessage('in.unformat.thinclient_webbt'"), 5)
        self.assertNotIn('connectNative', background)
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
const STRIP = 'chrome-extension://x/tabs.html';
const SITES = {hosts: ['tax.example.org', 'pay.example.net', 'sales.example.net'],
  tiles: 'file:///usr/share/thinclient/web/tiles.html', strip: STRIP, desk: 'https://erp.example.com',
  sites: [{id: 'tax', name: 'Tax', url: 'https://www.tax.example.org/login', hosts: ['tax.example.org']},
          {id: 'gst', name: 'GST', url: 'https://sales.example.net/', hosts: ['sales.example.net']}]};

const SITES_NOW = {text: JSON.stringify(SITES)};   // what sites.json holds now (P374: it can change while open)

function world(store, tabs, types) {
  const ev = () => { const l = []; return {addListener: (f) => l.push(f), fire: (...a) => l.forEach((f) => f(...a))}; };
  const T = new Map(), W = new Map();
  const removed = [], closedWins = [], native = [], intervals = [], reloaded = [], wentBack = [], wentForward = [], told = [],
        reloadedWith = [];
  const history = new Set();   // tabs with a page to go back to
  const ahead = new Set();     // tabs with a page to go forward to (28 December 2026)
  const dropWin = (id) => { if (!W.has(id)) return; W.get(id).tabs.forEach((t) => { T.delete(t); removed.push(t); });
    W.delete(id); closedWins.push(id); chrome.windows.onRemoved.fire(id); };
  const chrome = {runtime: {id: 'x', lastError: undefined, getURL: (p) => 'chrome-extension://x/' + p, onMessage: ev()},
    storage: {session: {get: (k, cb) => setImmediate(() => cb(Object.assign({}, JSON.parse(JSON.stringify(store))))),
                        set: (o) => Object.assign(store, JSON.parse(JSON.stringify(o)))}},
    tabs: {onCreated: ev(), onUpdated: ev(),
      remove: (id, cb) => { const t = T.get(id); if (t) { T.delete(id); removed.push(id); const w = W.get(t.windowId);
        w.tabs = w.tabs.filter((x) => x !== id); if (!w.tabs.length) { W.delete(w.id); closedWins.push(w.id);
        chrome.windows.onRemoved.fire(w.id); } }
        cb && cb(); },
      update: (id, o, cb) => { if (T.has(id)) Object.assign(T.get(id), o); cb && cb(); },
      reload: (id, o, cb) => { reloaded.push(id); reloadedWith.push(o === undefined ? null : o); cb && cb(); },
      sendMessage: (id, msg, o, cb) => { told.push([id, msg, o]); cb && cb(); },
      goForward: (id, cb) => { if (ahead.has(id)) { wentForward.push(id); cb && cb(); return; }
        chrome.runtime.lastError = {message: 'no history'}; cb && cb(); chrome.runtime.lastError = undefined; },
      query: (q, cb) => setImmediate(() => cb([...T.values()])),
      goBack: (id, cb) => { if (history.has(id)) { wentBack.push(id); cb && cb(); return; }
        chrome.runtime.lastError = {message: 'no history'}; cb && cb(); chrome.runtime.lastError = undefined; }},
    windows: {WINDOW_ID_NONE: -1, onRemoved: ev(), onFocusChanged: ev(),
      get: (id, o, cb) => setImmediate(() => cb(W.has(id) ? {id, type: W.get(id).type, tabs: W.get(id).tabs.map((x) => T.get(x))} : null)),
      getAll: (o, cb) => setImmediate(() => cb([...W.values()].map((w) => ({id: w.id})))),
      remove: (id, cb) => { dropWin(id); cb && cb(); },
      update: (id, o, cb) => { cb && cb(); },
      create: (o, cb) => { const id = 100 + W.size; const t = T.get(o.tabId); const old = W.get(t.windowId);
        old.tabs = old.tabs.filter((x) => x !== t.id); W.set(id, {id, type: 'popup', tabs: [t.id]}); t.windowId = id; cb && cb({id}); }},
    webNavigation: {onErrorOccurred: ev(), onCommitted: ev(), onHistoryStateUpdated: ev(), onReferenceFragmentUpdated: ev()},
    webRequest: {onErrorOccurred: ev()}, commands: {onCommand: ev()}};
  chrome.runtime.sendNativeMessage = (host, msg, cb) => { native.push([host, msg]); cb && cb({ok: true}); };
  const add = (t, type) => { T.set(t.id, t); if (!W.has(t.windowId)) W.set(t.windowId, {id: t.windowId, type: type || 'normal', tabs: []});
    W.get(t.windowId).tabs.push(t.id); };
  tabs.forEach((t) => add(t, (types || {})[t.windowId]));
  const open = (t, type) => { add(t, type); chrome.tabs.onCreated.fire(Object.assign({}, t, {pendingUrl: t.url})); };
  const say = (msg) => new Promise((r) => chrome.runtime.onMessage.fire(msg, {id: 'x'}, r));
  const setInterval = (fn) => { intervals.push(fn); return intervals.length; };
  const ctx = {chrome, fetch: async () => ({json: async () => JSON.parse(SITES_NOW.text), text: async () => SITES_NOW.text}),
               URL, URLSearchParams, setImmediate, setTimeout, setInterval, Date,
               Map, Set, Promise, JSON, Math, Array};
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  const tick = () => intervals.forEach((f) => f());
  return {chrome, T, W, removed, closedWins, open, store, say, native, tick, reloaded, wentBack, history, wentForward, ahead,
          told, reloadedWith};
}
const settle = () => new Promise((r) => setTimeout(r, 30));
const summary = (st) => ({tabs: st.tabs.map((t) => [t.site, t.win]), active: st.active, second: st.second, open: st.open});

(async () => {
  const out = {};
  const STRIPTAB = {id: 1, windowId: 1, url: STRIP};
  if (scenario === 'awake') {
    const w = world({}, [STRIPTAB], {1: 'app'});
    await settle();
    out.strip = w.store.st && w.store.st.strip;
    w.open({id: 2, windowId: 2, url: 'https://www.tax.example.org/login'}, 'app');   // thinclient-web-ctl opens a site
    await settle();
    out.afterTax = summary(w.store.st);
    w.open({id: 3, windowId: 3, openerTabId: 2, url: 'about:blank'}, 'popup');        // the site's sign-in window
    await settle();
    const t3 = Object.assign(w.T.get(3), {url: 'https://pay.example.net/login'});
    w.chrome.tabs.onUpdated.fire(3, {url: t3.url}, t3);
    await settle();
    out.second = w.store.st.second;
    w.open({id: 4, windowId: 4, url: 'chrome://newtab/'});                             // Ctrl+N
    w.open({id: 5, windowId: 2, url: ''});                                              // Ctrl+T in the site's window
    w.open({id: 6, windowId: 6, openerTabId: 3, url: 'https://pay.example.net/other'}, 'popup');   // a third window
    await settle();
    w.open({id: 7, windowId: 7, url: 'https://sales.example.net/'});                   // a plain tab from outside
    await settle();
    out.request = summary(w.store.st);
    w.open({id: 8, windowId: 8, url: 'https://sales.example.net/'}, 'app');           // its own window arrives
    await settle();
    out.afterGst = summary(w.store.st);
    w.open({id: 9, windowId: 9, url: 'https://sales.example.net/'}, 'app');           // the same site again
    await settle();
    w.chrome.windows.onFocusChanged.fire(2);                                            // tcwindow focused the tax site
    await settle();
    out.focused = w.store.st.active;
    await w.say({cmd: 'open', site: 'tax'});                                           // a tile of an open site
    await w.say({cmd: 'open', site: 'nope'});                                          // not a site: nothing
    out.openAgain = summary(w.store.st);
    await w.say({cmd: 'close', site: 'tax'});                                          // the x on the tax tab
    await settle();
    out.afterClose = summary(w.store.st);
    await w.say({cmd: 'activate', site: ''});
    out.home = w.store.st.active;
    await w.say({cmd: 'activate', site: 'nope'});
    out.homeStill = w.store.st.active;
    out.removed = w.removed; out.windows = [...w.W.keys()];
  } else if (scenario === 'asleep') {
    // The worker was stopped; a Ctrl+N in a site's window wakes it, before the state is read back.
    const st = {strip: {win: 1, tab: 1}, tabs: [{site: 'tax', win: 2, tab: 2}], active: 'tax', second: null, open: null, seq: 0};
    const w = world({st}, [STRIPTAB, {id: 2, windowId: 2, url: 'https://www.tax.example.org/x'}], {1: 'app', 2: 'app'});
    w.open({id: 3, windowId: 3, url: ''});
    await settle();
    out.removed = w.removed; out.windows = [...w.W.keys()]; out.tabs = summary(w.store.st).tabs;
  } else if (scenario === 'p276') {
    const st = {strip: {win: 1, tab: 1}, tabs: [{site: 'tax', win: 2, tab: 2}, {site: 'gst', win: 3, tab: 3}],
                active: 'tax', second: null, open: null, seq: 0};
    const w = world({st}, [STRIPTAB, {id: 2, windowId: 2, url: 'https://www.tax.example.org/x'},
                           {id: 3, windowId: 3, url: 'https://sales.example.net/'}], {1: 'app', 2: 'app', 3: 'app'});
    await settle();
    // Ctrl+Tab / Ctrl+Shift+Tab (keys.js asks for "step"; 25 December 2026, Ctrl+PageDown / Ctrl+PageUp before)
    const key = async (by) => { w.chrome.runtime.onMessage.fire({cmd: 'step', by}, {id: 'x'}, () => {}); await settle();
                                return w.store.st.active; };
    out.keys = [await key(1), await key(1), await key(1), await key(-1), await key(-1)];
    w.chrome.runtime.onMessage.fire({cmd: 'to-desk'}, {id: 'x'}, () => {});   // Ctrl+` (Ctrl+Tab before)
    w.chrome.runtime.onMessage.fire({cmd: 'to-desk'}, {id: 'x'}, () => {});
    await settle();
    out.sw = w.store.st.sw;
    // a site's link to a new window from its app window comes in an ordinary window (tabs, address bar): moved
    w.open({id: 4, windowId: 4, openerTabId: 3, url: 'https://sales.example.net/pay'}, 'normal');
    await settle();
    out.second = w.store.st.second;
    out.secondType = w.W.get(w.store.st.second.win).type;
    // a link to our own ERP in a new window: closed here, handed to the Desk
    w.open({id: 5, windowId: 5, openerTabId: 2, url: 'https://erp.example.com/place_holder#drive:/files/a'}, 'normal');
    await settle();
    out.desk = w.store.st.desk;
    out.closed5 = w.removed.includes(5);
    // a site's page refused because it is the Desk's: handed over once (reported as its address and its error)
    const t2 = w.T.get(2);
    w.chrome.webNavigation.onCommitted.fire({frameId: 0, tabId: 2, url: 'https://www.tax.example.org/x'});   // it showed a page
    await settle();
    w.chrome.tabs.onUpdated.fire(2, {url: 'https://erp.example.com/desk/sales-invoice/X?a=1'}, t2);
    w.chrome.webNavigation.onErrorOccurred.fire({frameId: 0, tabId: 2, url: 'https://erp.example.com/desk/sales-invoice/X?a=1',
                                                 error: 'net::ERR_BLOCKED_BY_ADMINISTRATOR'});
    await settle();
    out.desk2 = w.store.st.desk;
    out.tabsAfter = summary(w.store.st).tabs;
    // another host is not the Desk
    w.chrome.webNavigation.onErrorOccurred.fire({frameId: 0, tabId: 2, url: 'https://erp.example.com.evil.example/x',
                                                 error: 'net::ERR_BLOCKED_BY_ADMINISTRATOR'});
    await settle();
    out.desk3 = w.store.st.desk;
    out.page3 = w.T.get(2).url;
  } else if (scenario === 'p198-blocked') {
    // P198 (owner, 25 December 2026): a refused top-level page closes a tab that never showed an allowed page (a site's
    // tab with its site, and the Desk is told through the strip's title); one that showed a page goes back.
    const st = {strip: {win: 1, tab: 1}, tabs: [{site: 'tax', win: 2, tab: 2}, {site: 'gst', win: 4, tab: 4}],
                active: 'tax', second: {win: 3, tab: 3, site: 'tax'}, open: null, seq: 0};
    const w = world({st}, [STRIPTAB, {id: 2, windowId: 2, url: 'https://www.tax.example.org/x'},
                           {id: 3, windowId: 3, url: 'https://pay.example.net/p'},
                           {id: 4, windowId: 4, url: 'https://sales.example.net/'}], {1: 'app', 2: 'app', 3: 'popup', 4: 'app'});
    await settle();
    const no = 'net::ERR_BLOCKED_BY_ADMINISTRATOR';
    const nav = (d) => w.chrome.webNavigation.onCommitted.fire(Object.assign({frameId: 0}, d));
    const refuse = (d) => w.chrome.webNavigation.onErrorOccurred.fire(Object.assign({frameId: 0, error: no}, d));
    nav({tabId: 2, url: 'https://www.tax.example.org/x'});
    nav({tabId: 3, url: 'https://pay.example.net/p'});
    nav({tabId: 4, url: 'about:blank'});                            // not a page of a site
    nav({tabId: 4, frameId: 2, url: 'https://sales.example.net/f'}); // a frame is not the tab's page
    await settle();
    w.history.add(2); w.history.add(3);
    refuse({tabId: 2, frameId: 5, url: 'https://ads.example/frame'});   // a refused frame inside a page: nothing
    refuse({tabId: 1, url: 'https://x.example/'});                      // the strip: never closed
    await settle();
    out.frame = {removed: w.removed.slice(), back: w.wentBack.slice(), desk: w.store.st.desk || null};
    refuse({tabId: 4, url: 'https://sso.blocked.example/login'});       // the GST tab never showed a page: closed
    await settle();
    out.never = {removed: w.removed.slice(), tabs: summary(w.store.st).tabs, desk: w.store.st.desk};
    refuse({tabId: 2, url: 'https://other.example/'});                  // the tax tab showed a page: back
    refuse({tabId: 3, url: 'https://other.example/'});                  // the second window showed a page: back
    await settle();
    out.shown = {removed: w.removed.slice(), back: w.wentBack.slice(), tabs: summary(w.store.st).tabs,
                 second: w.store.st.second, desk: w.store.st.desk, pages: [w.T.get(2).url, w.T.get(3).url]};
    w.history.delete(3);
    refuse({tabId: 3, url: 'https://other.example/'});                  // nothing to go back to: closed
    await settle();
    out.noHistory = {removed: w.removed.slice(), second: w.store.st.second, desk: w.store.st.desk};
    // a second window that never showed a page: closed, and the Desk is not told (a site opened it, not the Desk)
    w.open({id: 6, windowId: 6, openerTabId: 2, url: 'https://pay.example.net/q'}, 'popup');
    await settle();
    refuse({tabId: 6, url: 'https://other.example/'});
    await settle();
    out.second = {removed: w.removed.slice(), desk: w.store.st.desk};
    // a site's tab that never showed a page, refused because it is the Desk's: the address goes to the Desk, no text
    w.open({id: 7, windowId: 7, url: 'https://sales.example.net/'}, 'app');
    await settle();
    refuse({tabId: 7, url: 'https://erp.example.com/desk/todo'});
    await settle();
    out.deskAddress = {tabs: summary(w.store.st).tabs, desk: w.store.st.desk};
  } else if (scenario === 'blocked') {
    // P374: what a listed site's own page asked for and the policy refused is counted; nothing else.
    const st = {strip: {win: 1, tab: 1}, tabs: [{site: 'tax', win: 2, tab: 2}], active: 'tax',
                second: {win: 3, tab: 3, site: 'tax'}, open: null, seq: 0};
    const w = world({st}, [STRIPTAB, {id: 2, windowId: 2, url: 'https://www.tax.example.org/x'},
                           {id: 3, windowId: 3, url: 'https://pay.example.net/p'}], {1: 'app', 2: 'app', 3: 'popup'});
    await settle();
    const no = 'net::ERR_BLOCKED_BY_ADMINISTRATOR';
    const fire = (d) => w.chrome.webRequest.onErrorOccurred.fire(Object.assign({error: no, frameId: 0}, d));
    fire({tabId: 2, type: 'script', url: 'https://cdn.taxcdn.example/a.js?u=1', initiator: 'https://www.tax.example.org'});
    fire({tabId: 2, type: 'image', url: 'https://cdn.taxcdn.example/b.png', initiator: 'https://www.tax.example.org'});
    fire({tabId: 2, type: 'websocket', url: 'wss://live.taxcdn.example/ws', initiator: 'https://www.tax.example.org'});
    fire({tabId: 2, type: 'main_frame', url: 'https://typed.example/', initiator: 'https://www.tax.example.org'});
    fire({tabId: 2, type: 'script', url: 'https://other.example/x.js', initiator: 'https://ads.example'});
    fire({tabId: 2, type: 'script', url: 'https://other2.example/x.js', initiator: 'https://www.tax.example.org',
          error: 'net::ERR_NAME_NOT_RESOLVED'});
    fire({tabId: 2, type: 'image', url: 'https://10.0.0.1/x.png', initiator: 'https://www.tax.example.org'});
    fire({tabId: 2, type: 'image', url: 'https://erp.example.com/x.png', initiator: 'https://www.tax.example.org'});
    fire({tabId: 9, type: 'image', url: 'https://nosite.example/x.png', initiator: 'https://www.tax.example.org'});
    fire({tabId: 3, type: 'xmlhttprequest', url: 'https://api.pay.example.com/x', initiator: 'https://pay.example.net'});
    await settle();
    w.tick();
    out.native = w.native;
    w.tick();
    out.again = w.native.filter((n) => n[1].type !== 'look').length;   // P198: the colour is read on every tick too
  } else if (scenario === 'sites-change') {
    // P374: sites.json written again while the Web window is open: read within 30 seconds, an old tiles page loaded
    // again, a site's own page never.
    const st = {strip: {win: 1, tab: 1}, tabs: [{site: 'tax', win: 2, tab: 2}], active: 'tax', second: null, open: null, seq: 0};
    const w = world({st}, [STRIPTAB, {id: 2, windowId: 2, url: 'https://www.tax.example.org/x'},
                           {id: 4, windowId: 4, url: 'file:///usr/share/thinclient/web/tiles.html'}], {1: 'app', 2: 'app', 4: 'app'});
    await settle();
    w.tick();
    await settle();
    out.same = w.reloaded.slice();
    const changed = JSON.parse(JSON.stringify(SITES));
    changed.sites[0].hosts.push('taxcdn.example');
    changed.hosts.push('taxcdn.example');
    SITES_NOW.text = JSON.stringify(changed);
    w.tick();
    await settle();
    out.changed = w.reloaded.slice();
    w.tick();
    await settle();
    out.after = w.reloaded.slice();
  } else {
    // Ctrl+W in the strip: every window goes, so the Web browser ends (thinclient-web-ctl wipes the session).
    const st = {strip: {win: 1, tab: 1}, tabs: [{site: 'tax', win: 2, tab: 2}], active: 'tax', second: null, open: null, seq: 0};
    const w = world({st}, [STRIPTAB, {id: 2, windowId: 2, url: 'https://www.tax.example.org/x'}], {1: 'app', 2: 'app'});
    await settle();
    w.chrome.tabs.remove(1);
    await settle();
    out.windows = [...w.W.keys()];
  }
  console.log(JSON.stringify(out));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class WebExtensionWindows(unittest.TestCase):
    """The owner's rules: a new window or tab that no page opened closes at once, from whichever window is in front;
    the windows a site opens itself stay (one second window) (11 December 2026, "block it"); one tab per open site,
    each in a window of its own that thinclient-web-ctl opened, kept loaded while another is in front (P257, 15
    December 2026)."""
    SCRIPT = RFS / 'usr/share/thinclient/web-extension/background.js'

    def run_scenario(self, name):
        with tempfile.TemporaryDirectory() as d:
            harness = Path(d) / 'harness.js'
            harness.write_text(EXTENSION_HARNESS, encoding='utf-8')
            done = subprocess.run(['node', str(harness), str(self.SCRIPT), name], capture_output=True, text=True,
                                  timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:600])
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_p374_sites_changed_while_open_count_within_30_seconds(self):
        out = self.run_scenario('sites-change')
        self.assertEqual(out['same'], [], 'unchanged: nothing is loaded again')
        self.assertEqual(out['changed'], [4], "the old tiles page is loaded again; the site's page never")
        self.assertEqual(out['after'], [4], 'once per change')
        tabs = (RFS / 'usr/share/thinclient/web-extension/tabs.js').read_text(encoding='utf-8')
        self.assertIn("setInterval(() => {\n    fetch(chrome.runtime.getURL('sites.json'), {cache: 'no-store'})", tabs)
        self.assertIn('renderTiles();\n      render();', tabs, 'the strip draws its tiles again, nothing reloaded')

    def test_p374_a_sites_refused_addresses_are_counted_and_nothing_else(self):
        out = self.run_scenario('blocked')
        [[host, msg]] = [n for n in out['native'] if n[1].get('type') != 'look']     # P198: the colour is read too
        looks = [n for n in out['native'] if n[1].get('type') == 'look']
        self.assertTrue(looks and all(n == ['in.unformat.thinclient_webbt', {'type': 'look'}] for n in looks), looks)
        self.assertEqual(host, 'in.unformat.thinclient_webbt')
        self.assertEqual(msg['type'], 'blocked')
        got = {(i['site'], i['host']): i['count'] for i in msg['items']}
        # the site's own page's refused requests, by host name only; the payment window belongs to its site. Never a
        # page the person opened, a request from another host's page, another error, an address, our own Desk, or a
        # tab that is not a site's.
        self.assertEqual(got, {('tax', 'cdn.taxcdn.example'): 2, ('tax', 'live.taxcdn.example'): 1})
        self.assertTrue(all(set(i) == {'site', 'host', 'count', 'last'} for i in msg['items']))
        self.assertEqual(out['again'], 1, 'nothing new: nothing sent')

    def test_one_tab_per_site_and_only_the_windows_a_site_opens_stay(self):
        out = self.run_scenario('awake')
        self.assertEqual(out['strip'], {'win': 1, 'tab': 1})
        self.assertEqual(out['afterTax'], {'tabs': [['tax', 2]], 'active': 'tax', 'second': None, 'open': None})
        self.assertEqual(out['second'], {'win': 3, 'tab': 3, 'site': 'tax'})   # the site's sign-in window is its own
        # a plain tab from outside with a site's address is closed and becomes a request to open the site's window
        self.assertEqual(out['request']['tabs'], [['tax', 2], ['gst', None]])
        self.assertEqual(out['request']['open'], {'site': 'gst', 'seq': 1})
        self.assertEqual(out['request']['active'], 'gst')
        self.assertEqual(out['afterGst']['tabs'], [['tax', 2], ['gst', 8]])
        self.assertEqual(out['focused'], 'tax')                               # the window in front is the tab in front
        self.assertEqual(out['openAgain']['tabs'], [['tax', 2], ['gst', 8]])  # an open site is not opened twice
        self.assertEqual(out['openAgain']['open'], {'site': 'gst', 'seq': 1})
        # the x: the site's window and its second window go; the next tab comes to the front
        self.assertEqual(out['afterClose'], {'tabs': [['gst', 8]], 'active': 'gst', 'second': None,
                                             'open': {'site': 'gst', 'seq': 1}})
        self.assertEqual((out['home'], out['homeStill']), ('', ''))
        self.assertEqual(sorted(out['removed']), [2, 3, 4, 5, 6, 7, 9])      # Ctrl+N, Ctrl+T, a third window, extras
        self.assertEqual(sorted(out['windows']), [1, 8])

    def test_a_new_window_that_wakes_the_worker_is_closed(self):
        # Seen on the virtual PC (11 December 2026): Ctrl+N in the site's window after a quiet minute was taken for the
        # first window and stayed, with tabs and an address bar.
        out = self.run_scenario('asleep')
        self.assertEqual(out['removed'], [3])
        self.assertEqual(sorted(out['windows']), [1, 2])
        self.assertEqual(out['tabs'], [['tax', 2]])

    def test_p276_keys_ordinary_windows_and_links_to_the_desk(self):
        out = self.run_scenario('p276')
        # Alt+PageDown / Alt+PageUp: tiles, tax, gst, round (from tax: gst, tiles, tax; back: tiles, gst)
        self.assertEqual(out['keys'], ['gst', '', 'tax', '', 'gst'])
        self.assertEqual(out['sw'], 2)
        # the site's second window is never an ordinary window with tabs and an address bar
        self.assertEqual(out['second']['site'], 'gst')
        self.assertEqual(out['secondType'], 'popup')
        # our own ERP opens in the Desk, never here
        self.assertEqual(out['desk'], {'seq': 1, 'path': '/place_holder#drive:/files/a'})
        self.assertTrue(out['closed5'])
        self.assertEqual(out['desk2'], {'seq': 2, 'path': '/desk/sales-invoice/X?a=1'})
        self.assertEqual(out['tabsAfter'], [['tax', 2], ['gst', 3]])
        # another host is not the Desk: the tab had shown a page, so it shows our page for the refused address (owner, 27
        # December 2026, "yes, build the + tab and ask admin button"); the Desk is not told (the person asks there)
        self.assertEqual(out['desk3'], out['desk2'])
        self.assertEqual(out['page3'], 'chrome-extension://x/blocked.html#u=https%3A%2F%2Ferp.example.com.evil.example%2Fx'
                                       '&f=https%3A%2F%2Fwww.tax.example.org%2Fx')

    def test_p198_refused_pages_close_or_go_back(self):
        out = self.run_scenario('p198-blocked')
        self.assertEqual(out['frame'], {'removed': [], 'back': [], 'desk': None})
        # never showed an allowed page: the site's tab closes with its site; the Desk is told (the consent extension's
        # mark, through the strip's title; P374: with the refused page's host only, in the mark's fragment)
        told = {'seq': 1, 'path': '/.thinclient/blocked#type=blocked&host=sso.blocked.example'}
        self.assertEqual(out['never']['removed'], [4])
        self.assertEqual(out['never']['tabs'], [['tax', 2]])
        self.assertEqual(out['never']['desk'], told)
        # showed a page (a link inside the site): our page for the refused address in that tab, with the page it came
        # from, in place of Chromium's error page; nothing closed, nothing goes back, the Desk is not told (owner, 27
        # December 2026: "yes, build the + tab and ask admin button"; until then it went back)
        page = 'chrome-extension://x/blocked.html#u=https%3A%2F%2Fother.example%2F&f='
        self.assertEqual(out['shown'], {'removed': [4], 'back': [], 'tabs': [['tax', 2]],
                                        'second': {'win': 3, 'tab': 3, 'site': 'tax'}, 'desk': told,
                                        'pages': [page + 'https%3A%2F%2Fwww.tax.example.org%2Fx',
                                                  page + 'https%3A%2F%2Fpay.example.net%2Fp']})
        # the same with no page to go back to: the second window stays on our page (Cancel closes it)
        self.assertEqual(out['noHistory'], {'removed': [4], 'second': {'win': 3, 'tab': 3, 'site': 'tax'}, 'desk': told})
        self.assertEqual(out['second'], {'removed': [4, 6], 'desk': told})   # one second window at most, as before
        self.assertEqual(out['deskAddress'], {'tabs': [['tax', 2]], 'desk': {'seq': 2, 'path': '/desk/todo'}})
        # the mark is the one the consent extension knows
        consent = (RFS / 'usr/share/thinclient/consent-extension/background.js').read_text(encoding='utf-8')
        self.assertIn("const BLOCKED_PATH = '/.thinclient/blocked';", consent)

    def test_p198_the_web_window_keeps_reload(self):
        # F5 and Ctrl+R keep working in the Web window (other sites); the reload block is the consent extension's only
        manifest = json.loads((RFS / 'usr/share/thinclient/web-extension/manifest.json').read_text(encoding='utf-8'))
        scripts = [js for cs in manifest['content_scripts'] for js in cs['js']]
        self.assertNotIn('no-reload.js', scripts)
        self.assertFalse((RFS / 'usr/share/thinclient/web-extension/no-reload.js').exists())
        keys = (RFS / 'usr/share/thinclient/web-extension/keys.js').read_text(encoding='utf-8')
        self.assertNotIn("'F5'", keys)
        self.assertNotIn('KeyR', keys)

    def test_closing_the_strip_ends_the_web_browser(self):
        self.assertEqual(self.run_scenario('strip-closed')['windows'], [])


KEYS_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const sent = [], listeners = [], blurs = [];
const window = {addEventListener: (type, f, capture) => { if (type === 'keydown' && capture) listeners.push(f);
  if (type === 'blur') blurs.push(f); }};
const chrome = {runtime: {lastError: undefined, sendMessage: (m, cb) => { sent.push(m); cb && cb(); }, onMessage: {addListener: () => {}}}};
vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), {window, chrome});
const press = (o) => { const e = Object.assign({isTrusted: true, ctrlKey: false, altKey: false, shiftKey: false, metaKey: false,
  stopped: 0, preventDefault() { this.stopped++; }, stopImmediatePropagation() { this.stopped++; }}, o);
  listeners.forEach((f) => f(e)); blurs.forEach((f) => f({})); return e.stopped; };   // each key on its own: the page
// loses the keyboard after it (28 December 2026: a Desk key holds the next keys until then, 4 s at most)
const out = {stopped: [
  // tab keys (P198, 25 December 2026): Ctrl+Tab next, Ctrl+Shift+Tab previous, held keys step on
  press({ctrlKey: true, key: 'Tab', code: 'Tab'}), press({ctrlKey: true, shiftKey: true, key: 'Tab', code: 'Tab'}),
  press({ctrlKey: true, key: 'Tab', code: 'Tab', repeat: true}), press({key: 'Tab', code: 'Tab'}),
  press({shiftKey: true, key: 'Tab', code: 'Tab'}), press({isTrusted: false, ctrlKey: true, key: 'Tab', code: 'Tab'}),
  press({altKey: true, key: 'Tab', code: 'Tab'}), press({ctrlKey: true, altKey: true, key: 'Tab', code: 'Tab'}),
  // left to the pages: Ctrl+PageUp / Ctrl+PageDown (the editor's sheets), Alt+PageUp / Alt+PageDown
  press({ctrlKey: true, key: 'PageDown', code: 'PageDown'}), press({ctrlKey: true, key: 'PageUp', code: 'PageUp'}),
  press({altKey: true, key: 'PageDown', code: 'PageDown'}), press({altKey: true, key: 'PageUp', code: 'PageUp'}),
  // Ctrl+` by the key's place: any layout's character there; not Shift, not another key typing a backquote
  press({ctrlKey: true, key: '`', code: 'Backquote'}),
  press({ctrlKey: true, key: '`', code: 'Backquote', repeat: true}),
  press({ctrlKey: true, key: '^', code: 'Backquote'}),
  press({ctrlKey: true, shiftKey: true, key: '~', code: 'Backquote'}),
  press({ctrlKey: true, key: '`', code: 'Equal'}),
  press({isTrusted: false, ctrlKey: true, key: '`', code: 'Backquote'}),
  press({key: '`', code: 'Backquote'}),
  // never taken: reload (other sites), Alt+F4, Ctrl+N
  press({key: 'F5', code: 'F5'}), press({ctrlKey: true, key: 'r', code: 'KeyR'}),
  press({ctrlKey: true, shiftKey: true, key: 'R', code: 'KeyR'}), press({ctrlKey: true, key: 'F5', code: 'F5'}),
  press({altKey: true, key: 'F4', code: 'F4'}), press({ctrlKey: true, key: 'n', code: 'KeyN'})]};
out.sent = sent.filter((m) => m.cmd !== 'desk-words');   // asked when a page loads (28 December 2026)
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class WebKeys(unittest.TestCase):
    """The keys of 25 December 2026 (P198, the agreed list, section 1): Ctrl+Tab / Ctrl+Shift+Tab step the strip,
    Ctrl+` (by its place) asks for the Desk. Replaces the owner's Ctrl+PageUp / Ctrl+PageDown of 20 December 2026 ("keep
    Ctrl+Pg.up/down on image to change between tabs of one app"; P276's Alt+PageUp / Alt+PageDown before) and Ctrl+Tab
    to the Desk of 24 December 2026."""
    EXT = RFS / 'usr/share/thinclient/web-extension'

    def test_ctrl_tab_steps_the_strip_and_ctrl_backquote_asks_for_the_desk(self):
        with tempfile.TemporaryDirectory() as d:
            harness = Path(d) / 'keys.js'
            harness.write_text(KEYS_HARNESS)
            done = subprocess.run(['node', str(harness), str(self.EXT / 'keys.js')], capture_output=True, text=True,
                                  timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertEqual(out['stopped'], [2, 2, 2, 0, 0, 0, 0, 0,
                                          0, 0, 0, 0,
                                          2, 2, 2, 0, 0, 0, 0,
                                          0, 0, 0, 0, 0, 0])
        # 28 December 2026: Ctrl+Tab opens the tabs popup ("tab-key", tabswitch.js; tests/test_thinclient_keys_1228.py)
        self.assertEqual(out['sent'], [{'cmd': 'tab-key', 'by': 1}, {'cmd': 'tab-key', 'by': -1}, {'cmd': 'tab-key', 'by': 1},
                                       {'cmd': 'to-desk'},     # a held Ctrl+` (repeat) asks once
                                       {'cmd': 'to-desk'}])    # the key above Tab on another layout

    def test_every_web_window_has_the_keys(self):
        manifest = json.loads((self.EXT / 'manifest.json').read_text())
        self.assertNotIn('commands', manifest)          # Chromium never gives an extension Ctrl+PageUp as a command
        script = manifest['content_scripts'][0]
        self.assertEqual((script['js'], script['all_frames'], script['matches']), (['keys.js'], True, ['<all_urls>']))
        self.assertIn('<script src="keys.js"></script>', (self.EXT / 'tabs.html').read_text())


class StripPage(unittest.TestCase):
    """P257: the strip's page puts the settings in as text only, and its title is what tcwindow reads."""
    EXT = RFS / 'usr/share/thinclient/web-extension'

    def test_text_only_and_the_title_tcwindow_reads(self):
        page = (self.EXT / 'tabs.js').read_text()
        self.assertNotIn('innerHTML', page)
        self.assertNotIn('insertAdjacentHTML', page)
        self.assertIn("tcweb-tabs ${st.active || '-'} ${h} ${open} ${desk} ${sw} ${both ? '-' : addr}", page)
        html = (self.EXT / 'tabs.html').read_text()
        self.assertIn('<title>tcweb-tabs - 0 - - - -</title>', html)
        self.assertNotIn('<script>', html)                 # no inline script (the extension's page policy)
        self.assertRegex('tcweb-tabs - 0 - - - -', tcwindow.STRIP_TITLE)
        self.assertRegex('tcweb-tabs - 0 - - -', tcwindow.STRIP_TITLE)         # an older strip's title still reads
        self.assertEqual(tcwindow.STRIP_APP, tcsettings.WEB_EXTENSION_ID)
        self.assertEqual(tcsettings.WEB_STRIP, f'chrome-extension://{tcsettings.WEB_EXTENSION_ID}/tabs.html')
        launcher = (RFS / 'usr/local/bin/thinclient-web-browser').read_text()
        self.assertIn(tcsettings.WEB_STRIP, launcher)

    def test_the_tiles_button_is_the_grid_icon_without_a_word(self):
        # P257 follow-up (owner, 15 December 2026): the strip keeps its grid icon but drops the word "Sites"; the name
        # stays for screen readers and as the tooltip.
        html = (self.EXT / 'tabs.html').read_text()
        button = re.search(r'(?s)<button id="home".*?</button>', html).group(0)
        self.assertIn('<svg viewBox="0 0 20 20" aria-hidden="true">', button)
        self.assertIn('aria-label="Sites"', button)
        self.assertEqual(re.sub(r'(?s)<[^>]*>', '', button).strip(), '', 'no visible word on the button')

    def test_the_policy_allows_the_strip_and_the_extension_knows_the_sites(self):
        s = settings()
        self.assertIn('chrome-extension://' + tcsettings.WEB_EXTENSION_ID, tcsettings.web_policy(s)['URLAllowlist'])
        ext = json.loads(tcsettings.files(s)['usr/share/thinclient/web-extension/sites.json'][0])
        self.assertEqual(ext['strip'], tcsettings.WEB_STRIP)
        self.assertEqual([x['id'] for x in ext['sites']], [x['id'] for x in SITES])
        self.assertEqual(sorted(ext['sites'][0]), ['download', 'hosts', 'icon', 'id', 'name', 'upload', 'url'])


if __name__ == '__main__':
    unittest.main()
