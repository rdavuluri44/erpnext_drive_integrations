"""The Bluetooth test run's check (integrations/thinclient/testing/bt/btpc.sh check, 31 December 2026): it reads the
adapter's Pairable, Discoverable and Connectable over D-Bus and its paired devices, and prints one CHECK line. And the
pairing window's check (btpc.sh pairtimeout, 1 January 2027): Pairable turned on must read off again within a limit;
the check that Bluetooth switched off during use comes back (btpc.sh relift) needs a real switch: only its NOT RUN here.
Here busctl and bluetoothctl are small stand-ins on PATH and the adapter list is a temporary folder (BT_SYS)."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BTPC = ROOT / 'integrations/thinclient/testing/bt/btpc.sh'

BUSCTL = '''#!/bin/bash
# busctl get-property org.bluez /org/bluez/hci0 org.bluez.Adapter1 NAME
# busctl set-property org.bluez /org/bluez/hci0 org.bluez.Adapter1 NAME b VALUE: refused when BT_FAKE/set-fails is
# there; a Pairable set true reads false again after BT_FAKE/off-after readings (the stand-in for BlueZ's timer)
if [ "$1" = set-property ]; then
  [ -e "$BT_FAKE/set-fails" ] && exit 1
  echo "$7" > "$BT_FAKE/$5"
  [ "$5" = Pairable ] && [ "$7" = true ] && [ -e "$BT_FAKE/off-after" ] && cp "$BT_FAKE/off-after" "$BT_FAKE/left"
  exit 0
fi
if [ "$5" = Pairable ] && [ -e "$BT_FAKE/left" ]; then
  n=$(cat "$BT_FAKE/left")
  if [ "$n" -le 0 ]; then echo false > "$BT_FAKE/Pairable"; rm -f "$BT_FAKE/left"; else echo $((n - 1)) > "$BT_FAKE/left"; fi
fi
v=$(cat "$BT_FAKE/$5" 2>/dev/null) || { echo "Failed to get property $5: Unknown property" >&2; exit 1; }
echo "b $v"
'''
BLUETOOTHCTL = '''#!/bin/bash
n=$(cat "$BT_FAKE/paired")
for i in $(seq 1 "$n"); do echo "Device 00:11:22:33:44:0$i phone$i"; done
'''


@unittest.skipUnless(shutil.which('bash') and os.name == 'posix', 'needs bash on Linux')
class BtCheck(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.bin, self.fake, self.sys = self.dir / 'bin', self.dir / 'fake', self.dir / 'sys'
        for d in (self.bin, self.fake, self.sys):
            d.mkdir()
        for name, body in (('busctl', BUSCTL), ('bluetoothctl', BLUETOOTHCTL)):
            (self.bin / name).write_text(body, encoding='utf-8')
            (self.bin / name).chmod(0o755)
        (self.sys / 'hci0').mkdir()

    def env(self, **extra):
        return dict(os.environ, PATH=f'{self.bin}:{os.environ.get("PATH", "/usr/bin:/bin")}', BT_FAKE=str(self.fake),
                    BT_SYS=str(self.sys), BT_CLOSED_WAIT='0', **extra)

    def pairtimeout(self, off_after=None, set_fails=False, conf=None, wait='3'):
        (self.fake / 'Pairable').write_text('false\n', encoding='utf-8')
        if off_after is not None:
            (self.fake / 'off-after').write_text(f'{off_after}\n', encoding='utf-8')
        if set_fails:
            (self.fake / 'set-fails').write_text('', encoding='utf-8')
        path = self.dir / 'main.conf'
        path.write_text(conf if conf is not None else '[General]\n', encoding='utf-8')
        out = subprocess.run(['bash', str(BTPC), 'pairtimeout', 'unit'], capture_output=True, text=True, timeout=30,
                             env=self.env(BT_CONF=str(path), BT_PAIR_WAIT=wait))
        self.assertEqual(out.returncode, 0, out.stderr)
        lines = [l for l in out.stdout.splitlines() if l.startswith('CHECK ')]
        self.assertEqual(len(lines), 1, out.stdout)
        return lines[0]

    def test_pairing_window_that_closes_by_itself_passes(self):
        line = self.pairtimeout(off_after=2, conf='[General]\nPairableTimeout = 1\n#PairableTimeout = 0\n')
        self.assertTrue(line.startswith('CHECK pairtimeout unit: settings file: PairableTimeout=1;'), line)
        self.assertIn('read on: yes', line)
        self.assertIn('pairable=false', line)
        self.assertTrue(line.endswith(': PASS'), line)

    def test_pairing_window_that_stays_open_fails_and_is_closed_by_hand(self):
        line = self.pairtimeout(off_after=None, conf='[General]\n', wait='1')
        self.assertIn('settings file: no PairableTimeout line', line)
        self.assertIn('pairable=true', line)
        self.assertTrue(line.endswith(': FAIL'), line)
        self.assertEqual((self.fake / 'Pairable').read_text().strip(), 'false')

    def test_pairing_that_cannot_be_turned_on_fails(self):
        line = self.pairtimeout(set_fails=True)
        self.assertIn('Pairable could not be turned on', line)
        self.assertTrue(line.endswith(': FAIL'), line)

    def test_pairing_window_without_an_adapter_is_not_run(self):
        (self.sys / 'hci0').rmdir()
        self.assertEqual(self.pairtimeout(off_after=0), 'CHECK pairtimeout unit: no adapter: NOT RUN')

    def test_relift_without_a_bluetooth_switch_is_not_run(self):
        rfkill = self.dir / 'rfkill'
        (rfkill / 'rfkill0').mkdir(parents=True)
        (rfkill / 'rfkill0' / 'type').write_text('wlan\n', encoding='utf-8')   # Wi-Fi only: not this check's
        out = subprocess.run(['bash', str(BTPC), 'relift', 'unit'], env=self.env(BT_RFKILL=str(rfkill)),
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), 'CHECK relift unit: no Bluetooth radio switch: NOT RUN')

    def test_restart_needs_all_three_false(self):
        self.assertTrue(self.check('restart').endswith(': PASS'))
        self.assertTrue(self.check('restart', pairable='true').endswith(': FAIL'))
        self.assertTrue(self.check('restart', discoverable='true').endswith(': FAIL'))
        self.assertTrue(self.check('restart', connectable='true').endswith(': FAIL'))

    def check(self, when, pairable='false', discoverable='false', connectable='false', paired=0):
        for name, value in (('Pairable', pairable), ('Discoverable', discoverable), ('Connectable', connectable)):
            if value is None:
                (self.fake / name).unlink(missing_ok=True)
            else:
                (self.fake / name).write_text(value + '\n', encoding='utf-8')
        (self.fake / 'paired').write_text(f'{paired}\n', encoding='utf-8')
        out = subprocess.run(['bash', str(BTPC), 'check', when, 'unit'], env=self.env(), capture_output=True, text=True,
                             timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        lines = [l for l in out.stdout.splitlines() if l.startswith('CHECK ')]
        self.assertEqual(len(lines), 1, out.stdout)
        return lines[0]

    def test_all_false_passes_at_every_point(self):
        for when in ('idle', 'prompt', 'closed'):
            line = self.check(when)
            self.assertIn('connectable=false', line)
            self.assertTrue(line.endswith(': PASS') or line.endswith(': PASS (Pairable recorded: false)'), line)

    def test_connectable_true_fails_at_every_point(self):
        for when in ('idle', 'prompt', 'closed'):
            line = self.check(when, connectable='true')
            self.assertIn('connectable=true', line)
            self.assertTrue(line.endswith(': FAIL'), line)

    def test_connectable_unreadable_fails(self):
        line = self.check('idle', connectable=None)
        self.assertIn('connectable=unreadable', line)
        self.assertTrue(line.endswith(': FAIL'), line)

    def test_line_names_all_readings(self):
        line = self.check('idle')
        self.assertEqual(line, 'CHECK idle unit: pairable=false discoverable=false connectable=false paired=0 '
                               '(baseline): PASS')

    def test_prompt_records_pairable(self):
        self.assertTrue(self.check('prompt', pairable='true').endswith(': PASS (Pairable recorded: true)'))
        self.assertTrue(self.check('prompt', discoverable='true').endswith(': FAIL'))

    def test_idle_and_closed_rules(self):
        self.assertTrue(self.check('idle', pairable='true').endswith(': FAIL'))
        self.assertTrue(self.check('idle', discoverable='true').endswith(': FAIL'))
        self.assertTrue(self.check('idle', paired=1).endswith(': FAIL'))
        self.assertTrue(self.check('closed', pairable='true').endswith(': FAIL'))
        self.assertTrue(self.check('closed', discoverable='true', paired=1).endswith(': PASS'))

    def test_no_adapter_is_not_run(self):
        (self.sys / 'hci0').rmdir()
        self.assertEqual(self.check('idle'), 'CHECK idle unit: no adapter: NOT RUN')


if __name__ == '__main__':
    unittest.main()
