"""The Bluetooth test run's check (integrations/thinclient/testing/bt/btpc.sh check, 31 December 2026): it reads the
adapter's Pairable, Discoverable and Connectable over D-Bus and its paired devices, and prints one CHECK line.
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
v=$(cat "$BT_FAKE/$6" 2>/dev/null) || { echo "Failed to get property $6: Unknown property" >&2; exit 1; }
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

    def check(self, when, pairable='false', discoverable='false', connectable='false', paired=0):
        for name, value in (('Pairable', pairable), ('Discoverable', discoverable), ('Connectable', connectable)):
            if value is None:
                (self.fake / name).unlink(missing_ok=True)
            else:
                (self.fake / name).write_text(value + '\n', encoding='utf-8')
        (self.fake / 'paired').write_text(f'{paired}\n', encoding='utf-8')
        env = dict(os.environ, PATH=f'{self.bin}:{os.environ.get("PATH", "/usr/bin:/bin")}', BT_FAKE=str(self.fake),
                   BT_SYS=str(self.sys), BT_CLOSED_WAIT='0')
        out = subprocess.run(['bash', str(BTPC), 'check', when, 'unit'], env=env, capture_output=True, text=True,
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
