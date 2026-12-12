"""Bluetooth switched on at start (P205, owner, 10 December 2026): the Lenovo laptop kept the radio switch state its
Windows left, both Bluetooth switches were soft-blocked, and phone sign-in found Bluetooth it could not turn on."""
import importlib.machinery
import importlib.util
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations/thinclient'
HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-bluetooth-on'
RULE = MODULE / 'rootfs/etc/udev/rules.d/71-thinclient-bluetooth-on.rules'
UNIT = MODULE / 'rootfs/etc/systemd/system/thinclient-bluetooth-on@.service'


def load():
    sys.dont_write_bytecode = True
    loader = importlib.machinery.SourceFileLoader('thinclient_bluetooth_on', str(HELPER))
    spec = importlib.util.spec_from_loader('thinclient_bluetooth_on', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class BluetoothOn(unittest.TestCase):
    def setUp(self):
        self.mod = load()
        self.sys = Path(tempfile.mkdtemp())
        self.mod.SYS = str(self.sys)
        self.calls = []

    def switch(self, number, kind, name, soft, hard='0'):
        base = self.sys / 'class/rfkill' / f'rfkill{number}'
        base.mkdir(parents=True)
        for f, v in (('type', kind), ('name', name), ('soft', soft), ('hard', hard)):
            (base / f).write_text(v + '\n', encoding='utf-8')
        return base

    def bluez(self, active=True, powered_after=1):
        """A fake systemctl and bluetoothctl: BlueZ reports Powered: yes after `powered_after` 'power on' calls."""
        state = {'on': 0}

        def run(*command, timeout=10):
            self.calls.append(command)
            if command[0] == self.mod.SYSTEMCTL:
                return (0 if active else 3), ''
            if command[-2:] == ('power', 'on'):
                state['on'] += 1
                return 0, ''
            if command[-1] == 'show':
                return 0, 'Controller x\n\tPowered: ' + ('yes' if state['on'] >= powered_after else 'no') + '\n'
            return 1, ''
        self.mod.run = run

    def test_lifts_the_software_block_on_every_bluetooth_switch_like_the_lenovo(self):
        a = self.switch(0, 'bluetooth', 'ideapad_bluetooth', '1')
        b = self.switch(1, 'wlan', 'ideapad_wlan', '1')
        c = self.switch(2, 'bluetooth', 'hci0', '1')
        lines = self.mod.unblock()
        self.assertEqual((a / 'soft').read_text().strip(), '0')
        self.assertEqual((c / 'soft').read_text().strip(), '0')
        self.assertEqual((b / 'soft').read_text().strip(), '1')   # Wi-Fi is thinclient-wifi's job
        self.assertEqual(lines, ['rfkill0 (ideapad_bluetooth): software block lifted', 'rfkill2 (hci0): software block lifted'])

    def test_only_the_named_switch_when_udev_names_one(self):
        a = self.switch(0, 'bluetooth', 'ideapad_bluetooth', '1')
        c = self.switch(2, 'bluetooth', 'hci0', '1')
        self.mod.unblock('rfkill2')
        self.assertEqual((a / 'soft').read_text().strip(), '1')
        self.assertEqual((c / 'soft').read_text().strip(), '0')

    def test_a_hard_block_is_said_and_left_alone(self):
        self.switch(0, 'bluetooth', 'hci0', '0', hard='1')
        self.assertIn('rfkill0 (hci0): blocked in hardware (a key, a switch or the firmware setup); software cannot lift it',
                      self.mod.unblock())

    def test_powers_the_adapter_on_when_bluez_runs(self):
        self.switch(0, 'bluetooth', 'hci0', '1')
        self.bluez(active=True, powered_after=1)
        self.mod.sleep = None
        self.assertEqual(self.mod.main(['x', 'rfkill0']), 0)
        self.assertTrue(any(c[-2:] == ('power', 'on') for c in self.calls))

    def test_power_on_gives_up_after_its_tries(self):
        self.bluez(active=True, powered_after=99)
        slept = []
        self.assertEqual(self.mod.power_on(sleep=slept.append), 'BlueZ did not power the adapter on')
        self.assertEqual(len(slept), self.mod.POWER_TRIES)

    def test_leaves_power_to_bluez_when_it_has_not_started(self):
        self.bluez(active=False)
        self.assertIn('BlueZ not running yet', self.mod.power_on(sleep=lambda s: None))
        self.assertFalse(any(c[-2:] == ('power', 'on') for c in self.calls))

    def test_refuses_a_name_that_is_not_a_radio_switch(self):
        self.assertEqual(self.mod.main(['x', '../../etc']), 2)

    def test_no_switch_no_change(self):
        self.assertEqual(self.mod.main(['x']), 0)

    def test_udev_starts_it_for_each_bluetooth_switch_as_it_appears(self):
        rule = RULE.read_text(encoding='utf-8')
        line = next(l for l in rule.splitlines() if l and not l.startswith('#'))
        self.assertIn('ACTION=="add"', line)
        self.assertIn('SUBSYSTEM=="rfkill"', line)
        self.assertIn('ATTR{type}=="bluetooth"', line)
        self.assertIn('thinclient-bluetooth-on@%k.service', line)
        unit = UNIT.read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-bluetooth-on %i', unit)
        self.assertRegex(unit, r'(?m)^Type=oneshot$')

    def test_the_image_keeps_it_only_with_bluetooth_on_and_makes_it_runnable(self):
        script = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('"$root/usr/local/sbin/thinclient-bluetooth-on"', script.split('echo "== the kiosk user')[0])
        branch = re.search(r'if \[ "\$TC_BLUETOOTH" = yes \]; then\n  in_root systemctl enable bluetooth.service\n'
                           r'else\n(.*?)\nfi\n', script, re.S)
        self.assertIsNotNone(branch)
        for name in ('71-thinclient-bluetooth-on.rules', 'thinclient-bluetooth-on@.service', 'sbin/thinclient-bluetooth-on'):
            self.assertIn(name, branch.group(1))


if __name__ == '__main__':
    unittest.main()
