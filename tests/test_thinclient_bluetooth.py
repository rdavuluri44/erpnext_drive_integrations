"""Bluetooth switched on at start (P205, owner, 10 December 2026): the Lenovo laptop kept the radio switch state its
Windows left, both Bluetooth switches were soft-blocked, and phone sign-in found Bluetooth it could not turn on.
And again when it is switched off during use (owner, 1 January 2027: "yes, turn Bluetooth back on by itself"), with
no fight: a switch blocked again right after a lift is left blocked and said once."""
import importlib.machinery
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations/thinclient'
HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-bluetooth-on'
RULE = MODULE / 'rootfs/etc/udev/rules.d/71-thinclient-bluetooth-on.rules'
UNIT = MODULE / 'rootfs/etc/systemd/system/thinclient-bluetooth-on@.service'
PAIRABLE_UNIT = MODULE / 'rootfs/etc/systemd/system/thinclient-bluetooth-pairable.service'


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
        self.mod.STATE = str(self.sys / 'state')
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

    def test_the_power_step_stops_at_its_total_limit_inside_its_unit_timeout(self):
        now = {'t': 0.0}
        timeouts = []

        def run(*command, timeout=10):              # every call hangs until its own timeout, systemctl's too
            timeouts.append(timeout)
            now['t'] += timeout
            return (0, '') if command[0] == self.mod.SYSTEMCTL else (1, '')
        self.mod.run = run

        def sleep(seconds):
            now['t'] += seconds
        self.assertEqual(self.mod.power_on(sleep=sleep, clock=lambda: now['t']), 'BlueZ did not power the adapter on')
        total = self.mod.POWER_LIMIT + 1 + self.mod.LAST_LOOK   # the limit from the first call, then one more look
        self.assertLessEqual(now['t'], total)
        self.assertEqual(timeouts[-1], self.mod.LAST_LOOK)
        self.assertTrue(all(t <= 10 for t in timeouts))
        unit = UNIT.read_text(encoding='utf-8')
        self.assertLess(total + 2, int(re.search(r'(?m)^TimeoutStartSec=(\d+)$', unit).group(1)))

    def test_one_more_look_before_saying_it_did_not_power_on(self):
        looks = {'n': 0}

        def run(*command, timeout=10):
            if command[0] == self.mod.SYSTEMCTL:
                return 0, ''
            if command[-1] == 'show':
                looks['n'] += 1
                return 0, 'Controller x\n\tPowered: ' + ('yes' if looks['n'] > self.mod.POWER_TRIES else 'no') + '\n'
            return 0, ''
        self.mod.run = run
        self.assertEqual(self.mod.power_on(sleep=lambda s: None), 'adapter powered on')

    def test_leaves_power_to_bluez_when_it_has_not_started(self):
        self.bluez(active=False)
        self.assertIn('BlueZ not running yet', self.mod.power_on(sleep=lambda s: None))
        self.assertFalse(any(c[-2:] == ('power', 'on') for c in self.calls))

    def soft(self, base, value=None):
        if value is not None:
            (base / 'soft').write_text(value + '\n', encoding='utf-8')
        return (base / 'soft').read_text().strip()

    def test_switched_off_during_use_is_lifted_again(self):
        a = self.switch(0, 'bluetooth', 'hci0', '0')
        self.assertEqual(self.mod.unblock('rfkill0', now=lambda: 100.0), ['rfkill0 (hci0): no software block'])
        self.soft(a, '1')                                    # a flight-mode key, later
        self.assertEqual(self.mod.unblock('rfkill0', now=lambda: 500.0), ['rfkill0 (hci0): software block lifted'])
        self.assertEqual(self.soft(a), '0')

    def test_the_change_our_own_lift_makes_does_nothing(self):
        self.switch(0, 'bluetooth', 'hci0', '1')
        self.bluez(active=True, powered_after=0)
        self.assertEqual(self.mod.unblock('rfkill0', now=lambda: 100.0), ['rfkill0 (hci0): software block lifted'])
        self.assertEqual(self.mod.unblock('rfkill0', now=lambda: 101.0), [])
        self.calls.clear()
        self.assertEqual(self.mod.main(['x', 'rfkill0']), 0)
        self.assertEqual(self.calls, [])                     # no power step for a change that needs nothing

    def test_blocked_again_at_once_is_left_and_said_once(self):
        a = self.switch(0, 'bluetooth', 'hci0', '1')
        self.mod.unblock('rfkill0', now=lambda: 100.0)
        self.soft(a, '1')
        self.assertEqual(self.mod.unblock('rfkill0', now=lambda: 103.0),
                         [f'rfkill0 (hci0): blocked again within {self.mod.AGAIN_SECONDS} s of lifting it; '
                          'left blocked'])
        self.assertEqual(self.soft(a), '1')                  # not fought
        self.assertEqual(self.mod.unblock('rfkill0', now=lambda: 104.0), [])
        self.assertEqual(self.soft(a), '1')
        self.assertEqual(self.mod.unblock('rfkill0', now=lambda: 100.0 + self.mod.AGAIN_SECONDS + 1),
                         ['rfkill0 (hci0): software block lifted'])   # the next block after the window is lifted
        self.assertEqual(self.soft(a), '0')

    def test_blocked_again_while_the_power_step_runs_is_said_once(self):
        a = self.switch(0, 'bluetooth', 'hci0', '1')
        state = {'on': 0}

        def run(*command, timeout=10):
            self.calls.append(command)
            if command[0] == self.mod.SYSTEMCTL:
                return 0, ''
            if command[-2:] == ('power', 'on'):
                state['on'] += 1
                self.soft(a, '1')                            # blocked again at once, as a firmware might
                return 0, ''
            if command[-1] == 'show':
                return 0, 'Controller x\n\tPowered: ' + ('yes' if state['on'] else 'no') + '\n'
            return 1, ''
        self.mod.run = run
        self.mod.POWER_WAIT = 0
        from io import StringIO
        from contextlib import redirect_stdout
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(self.mod.main(['x', 'rfkill0']), 0)
        self.assertIn('rfkill0 (hci0): blocked again right after lifting it; left blocked', out.getvalue())
        self.assertEqual(self.soft(a), '1')
        self.assertEqual(self.mod.unblock('rfkill0'), [])    # its own change, right after: said already, left

    def test_a_lift_that_does_not_hold_is_not_tried_again_at_once(self):
        a = self.switch(0, 'bluetooth', 'hci0', '1')
        real_open = open

        def sticky_open(path, mode='r', *args, **kwargs):
            if str(path).endswith('soft') and 'w' in mode:
                # the write goes nowhere: still blocked. The real file is not opened for writing at all: mode 'w'
                # would empty it, and the read-back would then see no block
                return real_open(os.devnull, mode, *args, **kwargs)
            return real_open(path, mode, *args, **kwargs)
        self.mod.open = sticky_open
        try:
            self.assertEqual(self.mod.unblock('rfkill0', now=lambda: 100.0),
                             ['rfkill0 (hci0): software block still on after lifting it'])
            self.assertEqual(self.mod.unblock('rfkill0', now=lambda: 101.0), [])
        finally:
            del self.mod.open
        self.assertEqual(self.soft(a), '1')

    def test_a_hard_block_is_said_once_per_block(self):
        a = self.switch(0, 'bluetooth', 'hci0', '0', hard='1')
        hard = 'rfkill0 (hci0): blocked in hardware (a key, a switch or the firmware setup); software cannot lift it'
        self.assertIn(hard, self.mod.unblock('rfkill0'))
        self.assertEqual(self.mod.unblock('rfkill0'), [])
        (a / 'hard').write_text('0\n', encoding='utf-8')
        self.assertEqual(self.mod.unblock('rfkill0'), ['rfkill0 (hci0): hardware block gone'])
        (a / 'hard').write_text('1\n', encoding='utf-8')
        self.assertEqual(self.mod.unblock('rfkill0'), [hard])

    def test_the_power_step_runs_when_a_hardware_block_has_gone(self):
        a = self.switch(0, 'bluetooth', 'hci0', '0', hard='1')
        self.bluez(active=True, powered_after=0)
        self.mod.unblock('rfkill0')
        (a / 'hard').write_text('0\n', encoding='utf-8')
        self.calls.clear()
        self.assertEqual(self.mod.main(['x', 'rfkill0']), 0)
        self.assertTrue(any(c[-1] == 'show' for c in self.calls))

    def adapters(self, *names):
        for n in names:
            (self.sys / 'class/bluetooth' / n).mkdir(parents=True)

    def busctl(self, values, set_ok=True):
        """A fake busctl: get-property answers values[adapter] (None: BlueZ does not show it yet); set-property
        records and answers set_ok."""
        def run(*command, timeout=10):
            self.calls.append(command)
            adapter = command[4].rsplit('/', 1)[1]
            if command[2] == 'get-property':
                value = values.get(adapter)
                return (0, f'b {value}\n') if value is not None else (1, '')
            values[adapter] = command[-1]
            return (0 if set_ok else 1), ''
        self.mod.run = run

    def test_pairing_left_on_is_turned_off_after_bluez_starts(self):
        self.adapters('hci0', 'hci1', 'hci0:256')
        values = {'hci0': 'true', 'hci1': 'false'}
        self.busctl(values)
        self.assertEqual(self.mod.pairable_off(sleep=lambda s: None),
                         ['hci0: pairable after BlueZ started; turned off', 'hci1: not pairable'])
        self.assertEqual(values['hci0'], 'false')
        sets = [c for c in self.calls if c[2] == 'set-property']
        self.assertEqual(sets, [(self.mod.BUSCTL, '--system', 'set-property', 'org.bluez', '/org/bluez/hci0',
                                 'org.bluez.Adapter1', 'Pairable', 'b', 'false')])

    def test_pairing_off_waits_for_bluez_to_show_the_adapter_then_gives_up(self):
        self.adapters('hci0')
        now = {'t': 0.0}
        self.busctl({})

        def sleep(seconds):
            now['t'] += seconds
        lines = self.mod.pairable_off(sleep=sleep, clock=lambda: now['t'])
        self.assertEqual(lines, [f'hci0: not shown by BlueZ within {self.mod.PAIRABLE_OFF_LIMIT} s; left as it is'])
        self.assertGreaterEqual(now['t'], self.mod.PAIRABLE_OFF_LIMIT)

    def test_pairing_off_says_when_it_cannot_and_ends_with_an_error(self):
        self.adapters('hci0')
        self.busctl({'hci0': 'true'}, set_ok=False)
        self.assertEqual(self.mod.pairable_off(sleep=lambda s: None),
                         ['hci0: pairable after BlueZ started; could not turn it off'])
        self.busctl({'hci0': 'true'}, set_ok=False)
        self.assertEqual(self.mod.main(['x', 'pairable-off']), 1)

    def test_pairing_off_not_shown_is_no_error(self):
        self.adapters('hci0')
        self.busctl({})
        self.mod.PAIRABLE_OFF_LIMIT = 0
        self.assertEqual(self.mod.main(['x', 'pairable-off']), 0)

    def test_pairing_off_looks_again_for_an_adapter_that_comes_later(self):
        now = {'t': 0.0}
        self.busctl({'hci0': 'true'})

        def sleep(seconds):
            now['t'] += seconds
            if now['t'] >= 2 and not (self.sys / 'class/bluetooth/hci0').exists():
                self.adapters('hci0')
        self.assertEqual(self.mod.pairable_off(sleep=sleep, clock=lambda: now['t']),
                         ['hci0: pairable after BlueZ started; turned off'])
        self.assertLess(now['t'], self.mod.PAIRABLE_OFF_LIMIT)

    def test_pairing_off_without_an_adapter(self):
        now = {'t': 0.0}

        def sleep(seconds):
            now['t'] += seconds
        self.assertEqual(self.mod.pairable_off(sleep=sleep, clock=lambda: now['t']), ['no Bluetooth adapter'])
        self.assertGreaterEqual(now['t'], self.mod.PAIRABLE_OFF_LIMIT)
        self.mod.PAIRABLE_OFF_LIMIT = 0
        self.assertEqual(self.mod.main(['x', 'pairable-off']), 0)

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
        self.assertNotRegex(unit, r'(?m)^RemainAfterExit=')   # each change can start it again

    def test_udev_starts_it_again_at_every_change_of_a_bluetooth_switch(self):
        rules = [l for l in RULE.read_text(encoding='utf-8').splitlines() if l and not l.startswith('#')]
        change = [l for l in rules if 'ACTION=="change"' in l]
        self.assertEqual(len(change), 1, rules)
        self.assertIn('SUBSYSTEM=="rfkill"', change[0])
        self.assertIn('ATTR{type}=="bluetooth"', change[0])
        self.assertIn('RUN+="/usr/bin/systemctl --no-block start thinclient-bluetooth-on@%k.service"', change[0])
        self.assertFalse(any('wlan' in l for l in rules))   # Wi-Fi during use: not decided

    def test_the_image_keeps_it_only_with_bluetooth_on_and_makes_it_runnable(self):
        script = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('"$root/usr/local/sbin/thinclient-bluetooth-on"', script.split('echo "== the kiosk user')[0])
        branch = re.search(r'if \[ "\$TC_BLUETOOTH" = yes \]; then\n  in_root systemctl enable bluetooth.service\n'
                           r'else\n(.*?)\nfi\n', script, re.S)
        self.assertIsNotNone(branch)
        for name in ('71-thinclient-bluetooth-on.rules', 'thinclient-bluetooth-on@.service', 'sbin/thinclient-bluetooth-on'):
            self.assertIn(name, branch.group(1))


DEBIAN_LIKE = """[General]

# How long to stay in pairable mode before going back to non-pairable
#PairableTimeout = 0

[Policy]
#AutoEnable=true
"""


class PairingWindow(unittest.TestCase):
    """The pairing window closes by itself (owner, 1 January 2027: "a"): the image adds PairableTimeout = 1 under
    [General] of BlueZ's own main.conf, only in images with Bluetooth on; the build stops when it is not set once."""

    def block(self):
        script = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        start = script.index('  conf="$root/etc/bluetooth/main.conf"')
        head = script[:start].rsplit('\nif ', 1)[1]
        self.assertTrue(head.startswith('[ "$TC_BLUETOOTH" = yes ]; then\n'), head)
        return script[start:script.index('\nfi\n', start)]

    def apply(self, text):
        root = Path(tempfile.mkdtemp())
        (root / 'etc/bluetooth').mkdir(parents=True)
        conf = root / 'etc/bluetooth/main.conf'
        conf.write_text(text, encoding='utf-8')
        out = subprocess.run(['bash', '-c', 'set -euo pipefail; root=$1; in_root() { :; }\n' + self.block(),
                              'customize', str(root)],
                             capture_output=True, text=True, timeout=30)
        return out.returncode, conf.read_text(encoding='utf-8')

    def test_only_in_images_with_bluetooth_on(self):
        self.assertIn('in_root systemctl enable thinclient-bluetooth-pairable.service', self.block())
        script = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        branch = re.search(r'if \[ "\$TC_BLUETOOTH" = yes \]; then\n  in_root systemctl enable bluetooth.service\n'
                           r'else\n(.*?)\nfi\n', script, re.S)
        self.assertIn('thinclient-bluetooth-pairable.service', branch.group(1))   # removed without Bluetooth

    def test_pairing_off_after_every_start_of_bluez(self):
        unit = PAIRABLE_UNIT.read_text(encoding='utf-8')
        for line in ('After=bluetooth.service', 'PartOf=bluetooth.service', 'WantedBy=bluetooth.service',
                     'Type=oneshot', 'ExecStart=/usr/local/sbin/thinclient-bluetooth-on pairable-off'):
            self.assertRegex(unit, r'(?m)^' + re.escape(line) + '$')
        # it ends after each run, so every start of BlueZ (after a crash too) pulls it in and runs it again
        self.assertNotRegex(unit, r'(?m)^RemainAfterExit=')

    @unittest.skipUnless(shutil.which('bash') and os.name == 'posix', 'needs bash and GNU sed on Linux')
    def test_one_line_under_general_and_the_rest_as_debian_ships_it(self):
        code, text = self.apply(DEBIAN_LIKE)
        self.assertEqual(code, 0)
        self.assertEqual(text, DEBIAN_LIKE.replace('[General]\n', '[General]\nPairableTimeout = 1\n', 1))

    @unittest.skipUnless(shutil.which('bash') and os.name == 'posix', 'needs bash and GNU sed on Linux')
    def test_a_set_pairable_timeout_is_replaced(self):
        code, text = self.apply('[General]\nPairableTimeout = 0\n[Policy]\n')
        self.assertEqual(code, 0)
        self.assertEqual(text, '[General]\nPairableTimeout = 1\n[Policy]\n')

    @unittest.skipUnless(shutil.which('bash') and os.name == 'posix', 'needs bash and GNU sed on Linux')
    def test_the_build_stops_without_a_general_section_or_with_two(self):
        self.assertEqual(self.apply('[Policy]\n')[0], 1)
        self.assertEqual(self.apply('[General]\n[General]\n')[0], 1)


if __name__ == '__main__':
    unittest.main()
