"""The thin client's support report (owner, 10 December 2026: the HP's Wi-Fi start log was on its stick, out of reach).
It goes to the settings server through the sign-in gate only, holds no password and no network name, and is a
setting (support.report_minutes, 0 to 1440, 0 = never)."""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import tcsettings  # noqa: E402
import thinclient as tc  # noqa: E402

HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-support-report'


def load(**env):
    sys.dont_write_bytecode = True
    with mock.patch.dict(os.environ, env):
        loader = importlib.machinery.SourceFileLoader('thinclient_support_report', str(HELPER))
        spec = importlib.util.spec_from_loader('thinclient_support_report', loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    return module


class Report(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.data = self.root / 'data'
        self.data.mkdir()
        (self.data / 'wifi-start.log').write_text('2026-12-10 start: vault open, 1 network put back, online\n',
                                                  encoding='utf-8')
        self.tailnet, self.source, self.support = (self.root / n for n in ('tailnet.json', 'source.json', 'support.json'))
        self.tailnet.write_text(json.dumps({'signin_address': '100.100.0.6'}), encoding='utf-8')
        self.source.write_text(json.dumps({'url': 'https://vpn.example.com/thinclient/settings/settings.json'}),
                               encoding='utf-8')
        self.support.write_text(json.dumps({'report_minutes': 60}), encoding='utf-8')
        self.mod = load(THINCLIENT_DATA=str(self.data), THINCLIENT_TAILNET_CONF=str(self.tailnet),
                        THINCLIENT_SETTINGS_SOURCE=str(self.source), THINCLIENT_SUPPORT_CONF=str(self.support))
        self.mod.run = lambda command: 'journal line\n' if command[0] == 'journalctl' else ''
        self.clock = [0.0]
        self.slept = []
        fake_time = mock.Mock(wraps=self.mod.time)
        fake_time.monotonic = lambda: self.clock[0]
        fake_time.sleep = lambda s: (self.slept.append(s), self.clock.__setitem__(0, self.clock[0] + s))
        self.mod.time = fake_time

    def test_the_report_carries_the_wifi_note_and_our_services_only(self):
        text = self.mod.report('thinclient-66d704').decode('utf-8')
        self.assertIn('node: thinclient-66d704', text)
        self.assertIn('vault open, 1 network put back', text)
        self.assertIn('journal line', text)
        self.assertNotIn('iwd', self.mod.UNITS, "iwd's log names the networks it sees")
        self.assertTrue(all(u.startswith('thinclient-') for u in self.mod.UNITS))

    def test_it_is_sent_through_the_gate_to_the_settings_host(self):
        sent = {}

        class Fake:
            def __init__(self, host, gate):
                sent.update(host=host, gate=gate)

            def request(self, method, path, body, headers):
                sent.update(method=method, path=path, size=len(body))

            def getresponse(self):
                return mock.Mock(status=201, read=lambda: b'')

            def close(self):
                pass
        with mock.patch.object(self.mod, 'GateConnection', Fake), \
                mock.patch.object(self.mod, 'node_name', return_value='thinclient-66d704'):
            self.assertEqual(self.mod.send(), 0)
        self.assertEqual(sent['host'], 'vpn.example.com')
        self.assertEqual(sent['gate'], '100.100.0.6')
        self.assertEqual((sent['method'], sent['path']), ('PUT', '/thinclient/reports/thinclient-66d704/report.txt'))
        self.assertLessEqual(sent['size'], 256 * 1024)

    def test_nothing_is_sent_without_the_gate_a_node_or_when_turned_off(self):
        calls = []
        with mock.patch.object(self.mod, 'GateConnection', side_effect=lambda *a: calls.append(a)):
            with mock.patch.object(self.mod, 'node_name', return_value=''):
                self.assertEqual(self.mod.send(), 0)
            # a node that never joins: waited for, then given up for this run (no error: the timer comes back)
            self.assertEqual(sum(self.slept), self.mod.WAIT_SECONDS - self.mod.WAIT_SECONDS % self.mod.RETRY_SECONDS)
            self.slept.clear()
            with mock.patch.object(self.mod, 'node_name', return_value='thinclient-1'):
                self.tailnet.write_text(json.dumps({}), encoding='utf-8')
                self.assertEqual(self.mod.send(), 0)
                self.tailnet.write_text(json.dumps({'signin_address': '100.100.0.6'}), encoding='utf-8')
                self.support.write_text(json.dumps({'report_minutes': 0}), encoding='utf-8')
                self.assertEqual(self.mod.send(), 0)
        self.assertEqual(calls, [])

    def test_a_node_that_joins_a_little_later_still_sends_in_the_same_run(self):
        # P205: the laptop's first report was due seconds before its node joined; it waited an hour for the next try
        names = iter(['', '', 'thinclient-c00481'])
        sent = []

        class Fake:
            def __init__(self, host, gate):
                pass

            def request(self, method, path, body, headers):
                sent.append(path)

            def getresponse(self):
                return mock.Mock(status=201, read=lambda: b'')

            def close(self):
                pass
        with mock.patch.object(self.mod, 'GateConnection', Fake), \
                mock.patch.object(self.mod, 'node_name', side_effect=lambda: next(names)):
            self.assertEqual(self.mod.send(), 0)
        self.assertEqual(sent, ['/thinclient/reports/thinclient-c00481/report.txt'])
        self.assertEqual(self.slept, [self.mod.RETRY_SECONDS] * 2)

    def test_a_failed_send_is_tried_again_then_reported_as_a_failure(self):
        tries = []

        class Down:
            def __init__(self, host, gate):
                pass

            def request(self, *a, **k):
                tries.append(1)
                raise ConnectionRefusedError()

            def close(self):
                pass
        with mock.patch.object(self.mod, 'GateConnection', Down), \
                mock.patch.object(self.mod, 'node_name', return_value='thinclient-1'):
            self.assertEqual(self.mod.send(), 1)
        self.assertEqual(len(tries), self.mod.WAIT_SECONDS // self.mod.RETRY_SECONDS + 1)   # at 0, 30 ... 600 s
        self.assertLessEqual(sum(self.slept), self.mod.WAIT_SECONDS)

    def test_the_service_gives_the_retries_their_time(self):
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-support-report.service').read_text(encoding='utf-8')
        timeout = int(next(l for l in unit.splitlines() if l.startswith('TimeoutStartSec=')).split('=')[1])
        self.assertGreater(timeout, self.mod.WAIT_SECONDS + 60)

    def test_the_bluetooth_section_says_what_a_support_person_needs_and_masks_addresses(self):
        sys_dir = self.root / 'sys'
        dmi = sys_dir / 'class/dmi/id'
        dmi.mkdir(parents=True)
        for f, v in (('sys_vendor', 'LENOVO'), ('product_name', '82XX'), ('product_version', 'IdeaPad 5'),
                     ('product_serial', 'SERIAL-NOT-SENT')):
            (dmi / f).write_text(v + '\n', encoding='utf-8')
        rf = sys_dir / 'class/rfkill/rfkill1'
        rf.mkdir(parents=True)
        for f, v in (('type', 'bluetooth'), ('name', 'hci0'), ('soft', '1'), ('hard', '0')):
            (rf / f).write_text(v + '\n', encoding='utf-8')
        driver = sys_dir / 'bus/usb/drivers/btusb'
        driver.mkdir(parents=True)
        usb = sys_dir / 'bus/usb/devices'
        (usb / '1-10').mkdir(parents=True)
        for f, v in (('idVendor', '8087'), ('idProduct', '0033'), ('product', '')):
            (usb / '1-10' / f).write_text(v + '\n', encoding='utf-8')
        usb_names = os.name != 'nt'   # sysfs names a USB interface '1-10:1.0'; Windows refuses ':' in a folder name
        if usb_names:
            (usb / '1-10:1.0').mkdir()
            (usb / '1-10:1.0/bInterfaceClass').write_text('e0\n', encoding='utf-8')
        hci = sys_dir / 'class/bluetooth/hci0/device'
        hci.mkdir(parents=True)
        self.mod.SYS = str(sys_dir)
        answers = {'bluetoothctl': 'Controller AA:BB:CC:DD:EE:FF (public)\n\tName: thinclient\n\tPowered: no\n'
                                   '\tPowerState: off-blocked\n',
                   'journalctl': 'kernel: Bluetooth: hci0: Failed to load Intel firmware file intel/ibt-0040-0041.sfi\n'
                                 'bluetoothd: device 11:22:33:44:55:66 seen\n'}
        self.mod.run = lambda command: answers.get(command[0], '')
        text = self.mod.bluetooth()
        self.assertIn('model: LENOVO 82XX IdeaPad 5', text)
        self.assertNotIn('SERIAL-NOT-SENT', text)
        self.assertIn('adapter: hci0', text)
        self.assertIn('radio switch: bluetooth (hci0): soft on, hard off (on = blocked)', text)
        if usb_names:
            self.assertIn('wireless USB device: 8087:0033', text)
        self.assertIn('Powered: no', text)
        self.assertIn('PowerState: off-blocked', text)
        self.assertNotIn('Name: thinclient', text)   # only the lines a support person needs from BlueZ
        self.assertIn('Failed to load Intel firmware', text)
        self.assertNotIn('AA:BB:CC:DD:EE:FF', text)
        self.assertNotIn('11:22:33:44:55:66', text)
        self.assertIn('xx:xx:xx:xx:xx:xx', text)
        self.assertIn('== Bluetooth (for phone sign-in) ==', self.mod.report('thinclient-1').decode('utf-8'))
        self.assertIn('state: blocked by software', text)   # P205: the verdict comes first

    def test_the_verdict_names_what_stops_bluetooth(self):
        v = self.mod.verdict
        self.assertTrue(v(False, [], '').startswith('no adapter'))
        self.assertTrue(v(True, [(True, True)], '').startswith('blocked in hardware'))
        self.assertTrue(v(True, [(False, False), (True, False)], '').startswith('blocked by software'))
        self.assertTrue(v(True, [(False, False)], 'Controller x\n\tPowered: yes\n').startswith('ready'))
        self.assertTrue(v(True, [(False, False)], 'Controller x\n\tPowered: no\n').startswith('not powered'))

    def test_the_report_carries_the_radio_switch_steps_lines(self):
        self.assertIn('thinclient-bluetooth-on@*', self.mod.UNITS)

    def test_without_bluetooth_the_section_says_so(self):
        self.mod.SYS = str(self.root / 'empty-sys')
        text = self.mod.bluetooth()
        self.assertIn('adapter: none', text)
        self.assertIn('model: (not known)', text)

    def test_the_connection_checks_the_certificate_for_the_host_name(self):
        conn = self.mod.GateConnection('vpn.example.com', '100.100.0.6')
        self.assertEqual(conn._context.verify_mode, self.mod.ssl.CERT_REQUIRED)
        self.assertTrue(conn._context.check_hostname)
        self.assertEqual(conn.host, 'vpn.example.com')

    def test_a_long_report_keeps_its_end(self):
        self.mod.run = lambda command: 'x' * (300 * 1024) if command[0] == 'journalctl' else ''
        self.assertEqual(len(self.mod.report('thinclient-1')), self.mod.MAX_BYTES)


class Setting(unittest.TestCase):
    def test_report_minutes_has_a_default_and_a_range(self):
        self.assertEqual(tcsettings.DEFAULTS['support']['report_minutes'], 60)
        for bad in (-1, 1441, 'x', True):
            with self.assertRaises(tcsettings.SettingsError):
                tcsettings.check({'desk_url': 'https://desk.example.com/', 'support': {'report_minutes': bad}})
        s = tcsettings.check({'desk_url': 'https://desk.example.com/', 'support': {'report_minutes': 15}})
        timer = tcsettings.files(s)['etc/systemd/system/thinclient-support-report.timer.d/interval.conf']
        self.assertEqual(timer, ('[Timer]\nOnUnitActiveSec=\nOnUnitActiveSec=15min\n', 'report'))

    def test_the_signed_file_leaves_the_default_out_for_older_images(self):
        profile = json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))
        s = tc.check_profile(profile)
        self.assertNotIn('report_minutes', tc.settings_file(s, 1).get('support', {}))
        s = tc.check_profile(dict(profile, support={'report_minutes': 30}))
        self.assertEqual(tc.settings_file(s, 1)['support']['report_minutes'], 30)

    def test_the_timer_and_service_are_in_the_image_and_enabled(self):
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-support-report.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-support-report send', unit)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('thinclient-support-report.timer', customize)
        self.assertIn('"$root/usr/local/sbin/thinclient-support-report"', customize)
        restart = (MODULE / 'rootfs/usr/local/sbin/thinclient-settings').read_text(encoding='utf-8')
        self.assertIn("'report': [['systemctl', 'daemon-reload']", restart)


if __name__ == '__main__':
    unittest.main()
