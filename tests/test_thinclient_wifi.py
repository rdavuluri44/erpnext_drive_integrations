import http.client
import io
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import thinclient as tc  # noqa: E402
import tcnet  # noqa: E402

HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-wifi'


def profile(**extra):
    return tc.check_profile(json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8')) | extra)


def load(folder):
    sys.dont_write_bytecode = True   # a compiled copy must never land in the folder that is copied into the image
    os.environ['THINCLIENT_IWD_DIR'] = folder
    os.environ['THINCLIENT_WIFI_PORT'] = '0'
    loader = importlib.machinery.SourceFileLoader('thinclient_wifi', str(HELPER))
    spec = importlib.util.spec_from_loader('thinclient_wifi', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class WifiSettings(unittest.TestCase):
    def test_on_by_default(self):
        """A stick built without Wi-Fi showed a blank screen on a PC without a cable (owner, 7 December 2026)."""
        self.assertTrue(profile()['wifi'])
        self.assertIn('iwd', tc.packages(profile()))

    def test_off_when_asked_and_the_image_stays_as_before(self):
        s = profile(wifi=False)
        self.assertFalse(s['wifi'])
        self.assertNotIn('iwd', tc.packages(s))
        self.assertIn('kernel/drivers/net/wireless', s['drop_module_dirs'])
        self.assertNotIn('thinclient-wifi', tc.kiosk_launcher(s))
        self.assertNotIn('127.0.0.1:8766', tc.chromium_policy(s)['URLAllowlist'])

    def test_on_keeps_the_drivers_and_adds_the_page(self):
        s = profile(wifi=True)
        self.assertIn('iwd', tc.packages(s))
        self.assertIn('wireless-regdb', tc.packages(s))
        self.assertNotIn('kernel/drivers/net/wireless', s['drop_module_dirs'])
        self.assertEqual(tc.build_env(s, 'v').count("TC_DROP_WIFI_FIRMWARE=no"), 1)
        self.assertIn('/run/thinclient/wifi-needed', tc.kiosk_launcher(s))
        self.assertIn('http://127.0.0.1:8766', tc.chromium_policy(s)['URLAllowlist'])

    def test_a_wrong_value_is_refused(self):
        with self.assertRaises(tc.ProfileError):
            profile(wifi='yes')

    def test_the_stick_reads_its_system_as_it_runs_and_the_desktop_holds_it_in_memory(self):
        """Copying the whole system into memory first made the stick slow to start (owner, 7 December 2026). The
        desktop keeps toram: its system is on TC_DATA, which must be free for the vault file."""
        args = tc.kernel_args(profile(), 'v', stick=True)
        self.assertNotIn('toram', args)
        self.assertNotIn('fetch=', args)
        self.assertIn('@CMDLINE@ toram', (MODULE / 'templates/desktop-grub.cfg').read_text(encoding='utf-8'))

    def test_the_page_starts_where_debian_13_keeps_iwd(self):
        """The old /usr/sbin/iwd path left the page off on a Wi-Fi PC (owner, 7 December 2026)."""
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-wifi.service').read_text(encoding='utf-8')
        self.assertIn('ConditionPathExists=/usr/libexec/iwd', unit)
        self.assertNotIn('/usr/sbin/iwd', unit)

    def test_the_kiosk_starts_without_waiting_for_the_network_or_the_wifi_check(self):
        """The logo shows as early as possible (owner, 7 December 2026); the start page waits for the Desk."""
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-kiosk.service').read_text(encoding='utf-8')
        after = [line for line in unit.splitlines() if line.startswith(('After=', 'Wants='))]
        self.assertFalse([line for line in after if 'network-online' in line or 'time-sync' in line], after)
        self.assertNotIn('thinclient-wifi needed', tc.kiosk_launcher(profile()))
        settings = (MODULE / 'rootfs/etc/systemd/system/thinclient-settings.service').read_text(encoding='utf-8')
        self.assertNotIn('network-online', settings)


class WifiHelper(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.vault = tempfile.mkdtemp()
        self.run = tempfile.mkdtemp()
        self.mod = load(self.folder)
        self.mod.VAULT, self.mod.RUN = self.vault, self.run
        self.pages, self.data = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.mod.PAGES, self.mod.DATA = self.pages, self.data
        self.ready = {'ok': True, 'reason': '', 'text': '', 'station': '/net/connman/iwd/0/3'}

    def open_vault(self):
        Path(self.run, 'vault-status').write_text('open\n', encoding='utf-8')
        return mock.patch.object(self.mod.os.path, 'ismount', side_effect=lambda p: p == self.vault)

    def connect(self, ssid, password, security='psk', bus=(True, None)):
        with mock.patch.object(self.mod, 'card', return_value=self.ready), \
                mock.patch.object(self.mod, 'network_path', return_value='/net/connman/iwd/0/3/x_psk'), \
                mock.patch.object(self.mod, 'bus', return_value=bus) as call:
            return self.mod.connect(ssid, password, security), call

    def test_a_password_is_written_in_memory_only_and_never_logged(self):
        (error, saved), call = self.connect('Office_Net', 'correct horse')
        self.assertEqual((error, saved), ('', False))   # no vault: memory only
        path = Path(self.folder) / 'Office_Net.psk'
        if os.name == 'posix':   # file modes mean nothing on a Windows checkout
            self.assertEqual(oct(path.stat().st_mode & 0o777), '0o600')
        self.assertIn('Passphrase=correct horse', path.read_text(encoding='utf-8'))
        self.assertNotIn('correct horse', ' '.join(map(str, call.call_args[0])))

    def test_names_with_spaces_and_dots_get_iwds_own_file_name(self):
        """iwd reads a plain file name only for letters, digits, '-' and '_' (owner, 8 December 2026: a laptop did
        not connect; a name with a space was written under the wrong file name)."""
        self.assertEqual(self.mod.iwd_file('Office_Net-2', 'psk'), 'Office_Net-2.psk')
        self.assertEqual(self.mod.iwd_file('Office Net', 'psk'), '=' + 'Office Net'.encode().hex() + '.psk')
        self.assertEqual(self.mod.iwd_file('café.wifi', 'open'), '=' + 'café.wifi'.encode().hex() + '.open')
        (error, _), _ = self.connect('Office Net 5G', 'longenough')
        self.assertEqual(error, '')
        self.assertTrue((Path(self.folder) / self.mod.iwd_file('Office Net 5G', 'psk')).exists())

    def test_bad_names_and_passwords_are_refused(self):
        for ssid in ('', 'x' * 33, 'name\nx', 'tab\tx'):
            self.assertTrue(self.connect(ssid, 'longenough')[0][0], ssid)
        for password in ('', 'short', 'x' * 64, 'p' * 64 + 'q', 'tab\tinside1'):
            self.assertTrue(self.connect('Net', password)[0][0], password)
        self.assertIn('802.1X', self.connect('Corp', 'longenough', '8021x')[0][0])
        self.assertEqual(os.listdir(self.folder), [])

    def test_an_open_network_needs_no_password(self):
        (error, _), _ = self.connect('Guest', '', 'open')
        self.assertEqual(error, '')
        self.assertTrue((Path(self.folder) / 'Guest.open').exists())

    def test_a_refused_password_is_not_kept_and_the_reason_is_shown(self):
        with self.open_vault():
            (error, saved), _ = self.connect('Office', 'wrongpassword', bus=(False, 'net.connman.iwd.Failed'))
        self.assertIn('Check the password', error)
        self.assertFalse(saved)
        self.assertEqual(os.listdir(self.folder), [])
        self.assertFalse(Path(self.vault, 'wifi').exists())

    def test_a_second_connect_while_one_runs_is_answered_and_changes_nothing(self):
        """A double click on "Connect" (1 January 2027, found in the code): the second connect ran beside the first,
        and when iwd refused it, it deleted the network's file while the first was still joining."""
        started, release, first = threading.Event(), threading.Event(), {}

        def slow_bus(*args, **kwargs):
            if 'Connect' in args:
                started.set()
                release.wait(5)
            return True, None

        with self.open_vault(), mock.patch.object(self.mod, 'card', return_value=self.ready), \
                mock.patch.object(self.mod, 'network_path', return_value='/net/connman/iwd/0/3/x_psk'), \
                mock.patch.object(self.mod, 'bus', side_effect=slow_bus) as call:
            worker = threading.Thread(target=lambda: first.update(answer=self.mod.connect('Office', 'correct horse')))
            worker.start()
            self.assertTrue(started.wait(5))
            self.assertEqual(self.mod.connect('Office', 'correct horse'),
                             (self.mod.ERRORS['net.connman.iwd.InProgress'], False))
            self.assertEqual(self.mod.connect('Other', 'longenough'),
                             (self.mod.ERRORS['net.connman.iwd.InProgress'], False), 'another network waits too')
            self.assertEqual(os.listdir(self.folder), ['Office.psk'], 'the first one\'s file is untouched')
            release.set()
            worker.join(5)
            self.assertEqual(sum('Connect' in c.args for c in call.call_args_list), 1, 'iwd was asked once')
            self.assertEqual(first['answer'], ('', True), 'the first connect finishes and keeps the network')
            self.assertEqual(self.mod.connect('Other', 'longenough')[0], '', 'the next press works again')
        self.assertTrue(Path(self.vault, 'wifi', 'Office.psk').exists())

    def test_a_connect_that_breaks_does_not_block_the_next_one(self):
        with mock.patch.object(self.mod, 'connect_once', side_effect=OSError('disk')):
            with self.assertRaises(OSError):
                self.mod.connect('Office', 'longenough')
        self.assertEqual(self.connect('Office', 'longenough')[0][0], '')

    def test_the_page_takes_one_press_until_the_answer_comes(self):
        page = self.mod.PAGE
        self.assertIn('let pick=null,gen=0,busy=false;', page)
        start = "if(!pick||busy)return;busy=true;say('Connecting...');"
        self.assertIn(start, page)
        self.assertLess(page.index(start), page.index("fetch('/connect'"), 'taken before anything is sent')
        self.assertIn("if(!r.ok){busy=false;return say(d.error||'Not accepted',true)}", page, 'a refusal frees it')
        self.assertIn('catch(err){busy=false;throw err}', page, 'a broken answer frees it')
        self.assertIn("busy=false;\n say('Connected to the network, but it gives no way out.", page)
        self.assertEqual(page.count('busy=false'), 4,
                         'the start value and those three only: after "Connected" it stays taken')
        self.assertIn("try{d=await (await fetch('/status')).json()}catch(e){}if(d&&d.online)return go(d);", page)

    def test_an_accepted_network_is_kept_in_the_vault_and_put_back_at_the_next_start(self):
        with self.open_vault():
            (error, saved), _ = self.connect('Office Net', 'correct horse')
            self.assertEqual((error, saved), ('', True))
            name = self.mod.iwd_file('Office Net', 'psk')
            kept = Path(self.vault, 'wifi', name)
            self.assertIn('Passphrase=correct horse', kept.read_text(encoding='utf-8'))
            if os.name == 'posix':
                self.assertEqual(oct(kept.stat().st_mode & 0o777), '0o600')
            os.remove(Path(self.folder, name))           # a new start: memory is empty
            self.assertEqual(self.mod.restore(), 1)
            self.assertTrue(Path(self.folder, name).exists())
            self.assertEqual(self.mod.preferred(), 'Office Net')

    def test_without_an_open_vault_nothing_is_kept_on_the_stick(self):
        Path(self.run, 'vault-status').write_text('locked\n', encoding='utf-8')
        (error, saved), _ = self.connect('Office', 'longenough')
        self.assertEqual((error, saved), ('', False))
        self.assertEqual(os.listdir(self.vault), [])
        self.assertEqual(self.mod.restore(), 0)

    def test_only_the_newest_networks_are_kept(self):
        with self.open_vault():
            for n in range(self.mod.SAVED_MAX + 2):
                self.connect(f'Net{n}', 'longenough')
                os.utime(Path(self.vault, 'wifi', f'Net{n}.psk'), (1000 + n, 1000 + n))
            self.connect('Net99', 'longenough')
        self.assertEqual(len(os.listdir(Path(self.vault, 'wifi'))), self.mod.SAVED_MAX)
        self.assertNotIn('Net0.psk', os.listdir(Path(self.vault, 'wifi')))

    def test_a_card_that_cannot_be_used_is_named_not_an_empty_list(self):
        """Owner, 8 December 2026: the card must be in a working state before networks are shown."""
        with mock.patch.object(self.mod, 'unblock', return_value=False), \
                mock.patch.object(self.mod, 'wifi_devices', return_value=[]), \
                mock.patch.object(self.mod, 'card_without_driver', return_value=True):
            state, found = self.mod.networks()
        self.assertEqual((state['reason'], found), ('no-driver', []))
        with mock.patch.object(self.mod, 'unblock', return_value=True), \
                mock.patch.object(self.mod, 'wifi_devices', return_value=['wlan0']):
            self.assertEqual(self.mod.card()['reason'], 'switched-off')
        with mock.patch.object(self.mod, 'unblock', return_value=False), \
                mock.patch.object(self.mod, 'wifi_devices', return_value=[]), \
                mock.patch.object(self.mod, 'card_without_driver', return_value=False):
            self.assertEqual(self.mod.card()['reason'], 'no-card')
            self.assertTrue(self.mod.connect('Net', 'longenough', 'psk')[0])

    def test_the_card_is_switched_on_before_it_scans(self):
        objs = {'/net/connman/iwd/0': {'net.connman.iwd.Adapter': {'Powered': False}},
                '/net/connman/iwd/0/3': {'net.connman.iwd.Device': {'Powered': False}, 'net.connman.iwd.Station': {}}}
        with mock.patch.object(self.mod, 'unblock', return_value=False), \
                mock.patch.object(self.mod, 'wifi_devices', return_value=['wlan0']), \
                mock.patch.object(self.mod, 'objects', return_value=objs), \
                mock.patch.object(self.mod, 'bus', return_value=(True, None)) as call:
            state = self.mod.card()
        self.assertTrue(state['ok'])
        powered = [c[0] for c in call.call_args_list if 'set-property' in c[0]]
        self.assertEqual({c[3] for c in powered}, {'net.connman.iwd.Adapter', 'net.connman.iwd.Device'})

    def test_the_list_is_strongest_first_without_repeats(self):
        objs = {'/n/a': {'net.connman.iwd.Network': {'Name': 'Office', 'Type': 'psk'}},
                '/n/b': {'net.connman.iwd.Network': {'Name': 'Guest', 'Type': 'open'}},
                '/n/c': {'net.connman.iwd.Network': {'Name': 'Office', 'Type': 'psk'}},
                '/n/d': {'net.connman.iwd.Network': {'Name': 'Corp', 'Type': 'wep'}}}
        ordered = {'type': 'a(on)', 'data': [[['/n/a', -4500], ['/n/c', -5000], ['/n/b', -8000], ['/n/d', -6000]]]}

        def bus(*args, timeout=15):
            if 'GetOrderedNetworks' in args:
                return True, ordered
            if 'Scanning' in args:
                return True, {'type': 'b', 'data': False}
            return True, None
        with mock.patch.object(self.mod, 'card', return_value=self.ready), \
                mock.patch.object(self.mod, 'objects', return_value=objs), mock.patch.object(self.mod, 'bus', bus):
            _, found = self.mod.networks()
        self.assertEqual([(n['name'], n['security']) for n in found], [('Office', 'psk'), ('Guest', 'open')])
        self.assertGreater(found[0]['signal'], found[1]['signal'])

    def test_the_page_answers_only_the_page_itself(self):
        server = self.mod.ThreadingHTTPServer(('127.0.0.1', 0), self.mod.Handler)
        port = server.server_address[1]
        self.mod.PORT = port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            def ask(method, path, headers, body=None):
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
                conn.request(method, path, body, headers)
                r = conn.getresponse()
                r.read()
                return r.status
            own = f'127.0.0.1:{port}'
            self.assertEqual(ask('GET', '/', {'Host': own}), 200)
            self.assertEqual(ask('GET', '/', {'Host': 'evil.example'}), 403)
            self.assertEqual(ask('GET', '/networks', {'Host': 'evil.example'}), 403)
            self.assertEqual(ask('POST', '/connect', {'Host': own, 'Origin': 'https://evil.example'}, b'{}'), 403)
            self.assertEqual(ask('POST', '/connect', {'Host': own, 'Origin': f'http://{own}'}, b'{}'), 400)
        finally:
            server.shutdown()

    def test_saved_networks_go_back_before_iwd_starts(self):
        """Owner's HP, 9 December 2026: the network saved at the first start was put back only after iwd started, and
        the page asked for the password again at every later start."""
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-wifi-restore.service').read_text(encoding='utf-8')
        self.assertIn('After=local-fs.target thinclient-vault.service', unit)
        self.assertIn('Before=iwd.service thinclient-wifi.service', unit)
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-wifi restore', unit)
        self.assertIn('thinclient-wifi-restore.service', (MODULE / 'customize.sh').read_text(encoding='utf-8'))
        with self.open_vault():
            self.connect('Office Net', 'correct horse')
            name = self.mod.iwd_file('Office Net', 'psk')
            os.remove(Path(self.folder, name))
            self.assertEqual(self.mod.main(['thinclient-wifi', 'restore']), 0)
            self.assertTrue(Path(self.folder, name).exists())

    def test_a_stick_with_a_saved_network_waits_longer_before_the_page(self):
        self.assertEqual(self.mod.wait_seconds(), self.mod.WAIT_SECONDS)
        with self.open_vault():
            self.connect('Office', 'longenough')
            self.assertEqual(self.mod.wait_seconds(), self.mod.SAVED_WAIT_SECONDS)
        self.assertGreater(self.mod.SAVED_WAIT_SECONDS, self.mod.WAIT_SECONDS)

    def test_the_start_page_names_the_saved_network_it_connects_to(self):
        with self.open_vault():
            self.connect('Office Net', 'correct horse')
            self.mod.restore()
        hint = Path(self.pages, 'wifi.js').read_text(encoding='utf-8')
        self.assertEqual(hint, 'window.TC_WIFI = {"saved": "Office Net"};\n')
        self.assertNotIn('correct horse', hint)
        page = (MODULE / 'rootfs/usr/share/thinclient/pages/start.html').read_text(encoding='utf-8')
        self.assertIn('<script src="wifi.js"></script>', page)
        self.assertIn("'Connecting to ' + savedWifi", page)
        shipped = (MODULE / 'rootfs/usr/share/thinclient/pages/wifi.js').read_text(encoding='utf-8')
        self.assertEqual(shipped, 'window.TC_WIFI = {"saved": ""};\n')

    def test_a_saved_network_is_on_the_stick_at_once(self):
        with self.open_vault(), mock.patch.object(self.mod.os, 'fsync', wraps=self.mod.os.fsync) as fsync:
            (_, saved), _ = self.connect('Office', 'longenough')
        self.assertTrue(saved)
        # the file, and on Linux (the stick) its folder too; Windows cannot open a folder to sync it
        self.assertGreaterEqual(fsync.call_count, 2 if os.name == 'posix' else 1)
        self.assertEqual(os.listdir(Path(self.vault, 'wifi')), ['Office.psk'])   # no .new left behind

    def test_each_start_leaves_a_note_without_the_password(self):
        mounts = lambda p: p in (self.vault, self.data)
        Path(self.run, 'vault-status').write_text('open\n', encoding='utf-8')
        with mock.patch.object(self.mod.os.path, 'ismount', side_effect=mounts):
            self.connect('Office', 'correct horse')
            self.mod.main(['thinclient-wifi', 'restore'])
        note = Path(self.data, self.mod.NOTE).read_text(encoding='utf-8')
        self.assertIn('saved a network in the vault', note)
        self.assertIn('vault open, 1 saved network(s) put back', note)
        self.assertNotIn('correct horse', note)

    def test_the_page_moves_on_by_itself_once_a_network_is_up(self):
        self.assertIn("setInterval(async()=>{try{const d=await (await fetch('/status')).json();if(d.online)go(d)}",
                      self.mod.PAGE)

    def test_an_empty_list_is_scanned_again_before_no_networks_found(self):
        """P248 follow-up (owner's real-dongle test, 14 December 2026): iwd's first scan was not finished and the page
        said "No networks found" until "Look again" was pressed."""
        page = self.mod.PAGE
        self.assertEqual((self.mod.SCAN_RETRIES, self.mod.SCAN_RETRY_SECONDS), (4, 3))
        self.assertIn(f'const RETRIES={self.mod.SCAN_RETRIES},GAP={self.mod.SCAN_RETRY_SECONDS}*1000,'
                      f'WAIT={self.mod.ADAPTER_WAIT_SECONDS}*1000;', page)
        self.assertNotIn('@', page.split('<script>')[1].split('const LOCK')[0], 'every constant is filled in')
        self.assertIn("if(empty<RETRIES){say('Looking for Wi-Fi networks\\u2026');return again(empty+1)}", page)
        retry = page.index('if(empty<RETRIES)')
        self.assertLess(retry, page.index("No networks found."), '"No networks found" only after the retries')
        self.assertIn("const again=n=>setTimeout(()=>{if(g===gen)scan(g,n,since)},GAP);", page)
        self.assertIn("$('again').onclick=look;", page)
        self.assertIn('function look(){const g=++gen;', page, '"Look again" starts a fresh round, the old one stops')

    def test_a_card_coming_up_is_waited_for_and_a_lasting_reason_is_shown_at_once(self):
        page = self.mod.PAGE
        self.assertIn("if(d.card.wait&&Date.now()-since<WAIT){say('Waiting for the Wi-Fi adapter to get ready", page)
        with mock.patch.object(self.mod, 'unblock', return_value=False), \
                mock.patch.object(self.mod, 'wifi_devices', return_value=['wlan0']), \
                mock.patch.object(self.mod, 'objects', return_value={}):
            self.assertEqual((self.mod.card()['reason'], self.mod.card()['wait']), ('not-ready', True))
        with mock.patch.object(self.mod, 'unblock', return_value=True), \
                mock.patch.object(self.mod, 'wifi_devices', return_value=['wlan0']):
            self.assertEqual((self.mod.card()['reason'], self.mod.card()['wait']), ('switched-off', False))
        with mock.patch.object(self.mod, 'unblock', return_value=False), \
                mock.patch.object(self.mod, 'wifi_devices', return_value=[]), \
                mock.patch.object(self.mod, 'usb_without_driver', return_value=[]), \
                mock.patch.object(self.mod, 'card_without_driver', return_value=True):
            self.assertEqual((self.mod.card()['reason'], self.mod.card()['wait']), ('no-driver', False))

    def test_the_page_tells_whether_to_wait(self):
        with mock.patch.object(self.mod, 'networks', return_value=(
                {'ok': False, 'reason': 'not-ready', 'text': 'x', 'station': '', 'wait': True}, [])), \
                mock.patch.object(self.mod, 'preferred', return_value=''):
            handler = mock.Mock(path='/networks', headers={'Host': f'127.0.0.1:{self.mod.PORT}'})
            self.mod.Handler.do_GET(handler)
        body = json.loads(handler._send.call_args[0][1])
        self.assertEqual(body['card'], {'ok': False, 'reason': 'not-ready', 'text': 'x', 'wait': True})

    def test_the_padlock_is_drawn_not_a_character_the_fonts_lack(self):
        """The padlock showed as an empty box: the image's fonts (DejaVu, Liberation) have no U+1F512."""
        page = self.mod.PAGE
        self.assertNotIn('uD83D', page)
        self.assertNotIn('\U0001f512', page)
        self.assertIn("const LOCK='<svg class=lock role=img aria-label=password", page)
        self.assertIn("li.querySelector('.lock').outerHTML=n.security==='open'?'':LOCK;", page)
        self.assertIn('fonts-dejavu-core', tc.packages(profile()))
        self.assertFalse(any('emoji' in p for p in tc.packages(profile())))

    def test_the_page_never_logs(self):
        self.assertIsNone(self.mod.Handler.log_message(None))

    def test_the_vault_opens_before_the_wifi_page_and_waits_for_the_tpm(self):
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-vault.service').read_text(encoding='utf-8')
        self.assertIn('Before=thinclient-wifi-restore.service thinclient-wifi.service thinclient-tailscaled.service', unit)
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-tailnet prepare', unit)
        wifi = (MODULE / 'rootfs/etc/systemd/system/thinclient-wifi.service').read_text(encoding='utf-8')
        self.assertIn('thinclient-vault.service', wifi)
        self.assertIn('thinclient-vault.service', (MODULE / 'customize.sh').read_text(encoding='utf-8'))
        tailnet = (MODULE / 'rootfs/usr/local/sbin/thinclient-tailnet').read_text(encoding='utf-8')
        self.assertIn('def wait_for_tpm', tailnet)

    def test_the_vault_waits_for_the_settings_that_its_condition_reads(self):
        # P203: with a settings address, tailnet.json is written at start by thinclient-settings; checked before it,
        # the condition failed, the vault stayed shut and a saved network was put back too late.
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-vault.service').read_text(encoding='utf-8')
        self.assertIn('ConditionPathExists=/etc/thinclient/tailnet.json', unit)
        after = next(line for line in unit.splitlines() if line.startswith('After='))
        self.assertIn('thinclient-settings.service', after.split('=', 1)[1].split())
        settings = (MODULE / 'rootfs/etc/systemd/system/thinclient-settings.service').read_text(encoding='utf-8')
        # no loop: the settings service is not ordered after the vault, the Wi-Fi or the network
        self.assertNotIn('thinclient-vault', settings)
        self.assertNotRegex(settings, r'(?m)^After=.*(iwd|network|wifi)')
        # and it is that service which writes the file
        self.assertIn("'etc/thinclient/tailnet.json'",
                      (MODULE / 'rootfs/usr/local/lib/thinclient/tcsettings.py').read_text(encoding='utf-8'))


def fake_usb(sys_dir, name, usb_id, interfaces=()):
    """A USB device in a fake /sys: its IDs and its interfaces (modalias, has a driver). sysfs names an interface
    '1-2:1.0'; tcnet does not read the name (Windows refuses ':' in a folder name)."""
    device = Path(sys_dir, 'bus/usb/devices', name)
    device.mkdir(parents=True)
    vendor, product = usb_id.split(':')
    (device / 'idVendor').write_text(vendor + '\n', encoding='utf-8')
    (device / 'idProduct').write_text(product + '\n', encoding='utf-8')
    for number, (alias, bound) in enumerate(interfaces):
        folder = device / f'{name}_1.{number}'
        folder.mkdir()
        (folder / 'bInterfaceClass').write_text('ff\n', encoding='utf-8')
        (folder / 'modalias').write_text(alias + '\n', encoding='utf-8')
        if bound:
            (folder / 'driver').mkdir()


class UsbWifi(unittest.TestCase):
    """P248 (owner, 14 December 2026): a TP-Link USB Wi-Fi dongle (Realtek 8821CU) on an old PC showed no Wi-Fi page,
    and the enrolment page said the server could not be reached. On Linux it stays in its "driver CD" mode (0bda:1a2b)
    unless usb_modeswitch switches it; the kernel's usb-storage ignores that mode on purpose."""

    C820 = 'usb:v0BDApC820d0200dcEFdsc02dp01icFFiscFFipFFin02'

    def setUp(self):
        self.sys = tempfile.mkdtemp()
        self.modules = tempfile.mkdtemp()
        kernel = Path(self.modules, '6.12.0-test')
        kernel.mkdir()
        (kernel / 'modules.dep').write_text(
            'kernel/drivers/net/wireless/realtek/rtw88/rtw88_8821cu.ko.xz: kernel/drivers/net/wireless/realtek/'
            'rtw88/rtw88_usb.ko.xz\nkernel/drivers/usb/storage/usb-storage.ko.xz:\n'
            'kernel/drivers/bluetooth/btusb.ko.xz:\n', encoding='utf-8')
        # the lines the published image's kernel has (20261214-701852f), and a Bluetooth one that must not count
        (kernel / 'modules.alias').write_text(
            'alias usb:v0BDApC820d*dc*dsc*dp*icFFiscFFipFFin* rtw88_8821cu\n'
            'alias usb:v0BDAp1A2Bd*dc*dsc*dp*ic*isc*ip*in* usb_storage\n'
            'alias usb:v*p*d*dcE0dsc01dp01ic*isc*ip*in* btusb\n', encoding='utf-8')
        patches = [mock.patch.object(tcnet, 'SYS', self.sys), mock.patch.object(tcnet, 'MODULES', self.modules),
                   mock.patch.object(tcnet.platform, 'release', return_value='6.12.0-test'),
                   mock.patch.object(tcnet, 'ROUTES', os.path.join(self.sys, 'route'))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_image_has_usb_modeswitch_with_wifi_and_not_without(self):
        self.assertIn('usb-modeswitch', tc.packages(profile()))
        self.assertIn('usb-modeswitch-data', tc.packages(profile()))
        self.assertNotIn('usb-modeswitch', tc.packages(profile(wifi=False)))
        self.assertNotIn('usb-modeswitch-data', tc.packages(profile(wifi=False)))

    def test_an_adapter_in_its_driver_cd_mode_is_found(self):
        fake_usb(self.sys, '1-2', '0bda:1a2b', [('usb:v0BDAp1A2Bd0200dc00dsc00dp00ic08isc06ip50in00', False)])
        self.assertEqual(tcnet.usb_wifi_without_driver(), [('0bda:1a2b', 'driver-cd')])
        self.assertEqual(tcnet.usb_text(tcnet.usb_wifi_without_driver()), '0bda:1a2b (still in its driver CD mode)')
        self.assertEqual(tcnet.wifi_state(), 'wifi-no-driver')
        self.assertIn('0bda:1a2b, still in its driver CD mode', tcnet.adapters_text())

    def test_an_adapter_whose_wifi_driver_did_not_take_it_is_found(self):
        fake_usb(self.sys, '1-3', '0bda:c820', [('usb:v0BDApC820d0200dcEFdsc02dp01icE0isc01ip01in00', True),
                                                (self.C820, False)])
        self.assertEqual(tcnet.usb_wifi_without_driver(), [('0bda:c820', 'no-driver')])

    def test_a_working_adapter_a_mouse_and_a_bluetooth_dongle_are_not_named(self):
        fake_usb(self.sys, '1-3', '0bda:c820', [(self.C820, True)])
        fake_usb(self.sys, '1-4', '046d:c077', [('usb:v046DpC077d7200dc00dsc00dp00ic03isc01ip02in00', True)])
        fake_usb(self.sys, '1-5', '0a12:0001', [('usb:v0A12p0001d8891dcE0dsc01dp01icE0isc01ip01in00', False)])
        fake_usb(self.sys, '1-6', '1234:5678', [('usb:v1234p5678d0100dc00dsc00dp00icFFiscFFipFFin00', False)])
        self.assertEqual(tcnet.usb_wifi_without_driver(), [])
        self.assertEqual(tcnet.wifi_state(), 'no-wifi')

    def test_online_and_a_card_come_first(self):
        Path(self.sys, 'route').write_text('Iface\tDestination\tGateway\neth0\t00000000\t0102A8C0\n', encoding='utf-8')
        self.assertTrue(tcnet.default_route())
        self.assertEqual(tcnet.wifi_state(), 'online')
        os.remove(Path(self.sys, 'route'))
        Path(self.sys, 'class/net/wlan0/wireless').mkdir(parents=True)
        self.assertEqual(tcnet.wifi_devices(), ['wlan0'])
        self.assertEqual(tcnet.wifi_state(), 'wifi')
        self.assertIn('Wi-Fi interface: wlan0', tcnet.adapters_text())
        self.assertIn('no way out', tcnet.adapters_text())

    def test_the_wifi_page_names_the_adapter_by_its_usb_id(self):
        fake_usb(self.sys, '1-2', '0bda:1a2b')
        mod = load(tempfile.mkdtemp())
        with mock.patch.object(mod, 'unblock', return_value=False):
            state = mod.card()
            self.assertEqual(state['reason'], 'usb-no-driver')
            self.assertIn('A USB Wi-Fi adapter was found but has no working driver: 0bda:1a2b', state['text'])
            with mock.patch.object(mod, 'WAIT_SECONDS', 0):
                self.assertEqual(mod.needed(), 0, 'the page shows, so the person reads why')

    def test_the_support_lines_come_from_the_wifi_program_too(self):
        fake_usb(self.sys, '1-2', '0bda:1a2b')
        mod = load(tempfile.mkdtemp())
        with mock.patch('sys.stdout', new_callable=io.StringIO) as out:
            self.assertEqual(mod.main(['thinclient-wifi', 'adapters']), 0)
        self.assertIn('USB Wi-Fi adapter without a working driver: 0bda:1a2b', out.getvalue())

    def test_an_adapter_in_its_driver_cd_mode_gets_the_page_and_the_page_waits_for_it(self):
        """P248 follow-up (owner's real-dongle test, 14 December 2026): at the end of the start wait an adapter still
        in its driver CD mode counts as Wi-Fi, and the page waits for it to come up instead of naming it at once."""
        fake_usb(self.sys, '1-2', '0bda:1a2b', [('usb:v0BDAp1A2Bd0200dc00dsc00dp00ic08isc06ip50in00', False)])
        mod = load(tempfile.mkdtemp())
        with mock.patch.object(mod, 'unblock', return_value=False), mock.patch.object(mod, 'WAIT_SECONDS', 0), \
                mock.patch.object(mod.time, 'sleep'):
            self.assertEqual(mod.needed(), 0, 'a switching adapter is not "no Wi-Fi card"')
            state = mod.card()
        self.assertEqual((state['ok'], state['reason'], state['wait']), (False, 'usb-no-driver', True))

    def test_an_adapter_that_comes_back_after_its_switch_is_not_missed(self):
        """usb_modeswitch makes the adapter leave the bus for a moment; the end of the wait must not fall in that gap."""
        mod = load(tempfile.mkdtemp())
        looks = iter([False, False, True])
        with mock.patch.object(mod, 'WAIT_SECONDS', 0), mock.patch.object(mod.time, 'sleep') as sleep, \
                mock.patch.object(mod, 'adapter_present', side_effect=lambda: next(looks)):
            self.assertEqual(mod.needed(), 0)
        self.assertEqual(sleep.call_count, 2)
        with mock.patch.object(mod, 'WAIT_SECONDS', 0), mock.patch.object(mod.time, 'sleep') as sleep, \
                mock.patch.object(mod, 'adapter_present', return_value=False):
            self.assertEqual(mod.needed(), 1, 'no adapter at all: no page')
        self.assertEqual(sleep.call_count, mod.SWITCH_GAP_SECONDS + 1)

    def test_the_driver_cd_list_is_debians_wifi_rules(self):
        # Debian 13's usb-modeswitch-data 20191128-7 switches 0bda:1a2b with StandardEject (read 14 December 2026)
        self.assertIn('0bda:1a2b', tcnet.DRIVER_CD)
        self.assertTrue(all(len(k) == 9 and k == k.lower() for k in tcnet.DRIVER_CD))


if __name__ == '__main__':
    unittest.main()
