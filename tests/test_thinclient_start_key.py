"""A stick's start screen, "Starting the thin client… Press Space for the start menu" (P313; owner, 20 December 2026:
"go with B, add it to this build"): thinclient-start-key, its unit, and the stick's start lines that carry its wait.

Written with AI assistance (Claude Code).
"""
import importlib.machinery
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
SBIN = MODULE / 'rootfs/usr/local/sbin'
UNIT = MODULE / 'rootfs/etc/systemd/system/thinclient-start-key.service'
EARLY_TOP = MODULE / 'rootfs/etc/initramfs-tools/scripts/init-top/thinclient-start-key'
EARLY_BOTTOM = MODULE / 'rootfs/etc/initramfs-tools/scripts/init-bottom/thinclient-start-key'
EARLY_PANIC = MODULE / 'rootfs/etc/initramfs-tools/scripts/panic/thinclient-start-key'
LIVE_PANIC = MODULE / 'rootfs/usr/lib/live/boot/9991-thinclient-start-key'
LIVE_VERIFY = MODULE / 'rootfs/usr/lib/live/boot/0031-thinclient-verify'
SH = shutil.which('sh')
BUSYBOX = shutil.which('busybox')
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import tcsdboot as SD  # noqa: E402


def load():
    loader = importlib.machinery.SourceFileLoader('thinclient_start_key', str(SBIN / 'thinclient-start-key'))
    spec = importlib.util.spec_from_loader('thinclient_start_key', loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class WhenItShows(unittest.TestCase):
    def setUp(self):
        self.mod = load()

    def test_only_a_sticks_line_with_its_wait(self):
        wait = self.mod.wait_of
        self.assertEqual(wait('boot=live tc_slot=A tc_loader=sdboot tc_keywait=3')[0], 3)
        self.assertEqual(wait('boot=live tc_slot=A tc_keywait=0')[0], 0)
        self.assertEqual(wait('boot=live tc_slot=A tc_keywait=99')[0], 10, 'at most 10 seconds')
        for line, why in (('boot=live tc_slot=A', 'no tc_keywait'),
                          ('boot=live tc_keywait=3', 'not a thin-client start'),
                          ('boot=live tc_slot=A tc_keywait=3 tc_mode=reset', 'tc_mode'),
                          ('boot=live live-media=x tc_mode=makestick tc_keywait=3', 'not a thin-client start'),
                          ('boot=live tc_slot=A tc_keywait=3 tc_menu=1', 'tc_menu'),
                          ('boot=live tc_slot=A tc_keywait=3 tc_desk=2', 'tc_desk'),
                          ('boot=live tc_slot=A tc_keywait=3 tc_route=desktop', "the PC's own disk"),
                          ('boot=live tc_slot=A tc_keywait=x', 'not a number')):
            seconds, reason = wait(line)
            self.assertIsNone(seconds, line)
            self.assertIn(why, reason, line)

    def test_the_agreed_text(self):
        self.assertEqual(self.mod.TEXT, 'Starting the thin client… Press Space for the start menu')
        self.assertIn('Starting the thin client… Press Space for the start menu', self.mod.centred(self.mod.TEXT))

    def run_main(self, line, tty=None, pressed=False, early=False):
        root = Path(tempfile.mkdtemp())
        (root / 'cmdline').write_text(line + '\n', encoding='utf-8')
        if early:
            (root / 'early').write_text('how=key, during the image check\n', encoding='utf-8')
        calls = []
        with mock.patch.object(self.mod, 'CMDLINE', str(root / 'cmdline')), \
                mock.patch.object(self.mod, 'EARLY', str(root / 'early')), \
                mock.patch.object(self.mod, 'MARK', str(root / 'thinclient-menu')), \
                mock.patch.object(self.mod, 'KMSG', str(root / 'kmsg')), \
                mock.patch.object(self.mod, 'TTY', tty or str(root / 'no-such-tty')), \
                mock.patch.object(self.mod, 'space_within', return_value=pressed), \
                mock.patch.object(self.mod.subprocess, 'run', side_effect=lambda c, **k: calls.append(c)):
            code = self.mod.main()
        mark = root / 'thinclient-menu'
        return code, (mark.read_text() if mark.exists() else ''), calls, (root / 'kmsg').read_text(encoding='utf-8')

    def test_no_console_never_waits(self):
        start = time.monotonic()
        code, mark, calls, log = self.run_main('boot=live tc_slot=A tc_keywait=3')
        self.assertEqual((code, mark, calls), (0, '', []))
        self.assertLess(time.monotonic() - start, 1)
        self.assertIn('cannot be opened', log)

    def test_a_tool_start_and_a_wait_of_0_show_nothing(self):
        for line in ('boot=live tc_mode=reset tc_keywait=3', 'boot=live tc_slot=A tc_keywait=0'):
            code, mark, calls, log = self.run_main(line)
            self.assertEqual((code, mark, calls), (0, '', []), line)
            self.assertIn('no start screen', log)

    def test_space_opens_the_menu_in_this_start(self):
        with tempfile.NamedTemporaryFile(delete=False) as tty:
            path = tty.name
        self.addCleanup(os.unlink, path)
        code, mark, calls, log = self.run_main('boot=live tc_slot=A tc_keywait=3', tty=path, pressed=True)
        self.assertEqual((code, mark), (0, 'how=key\n'))
        self.assertEqual(calls, [['systemctl', '--no-block', 'isolate', 'thinclient-install.target']])
        code, mark, calls, log = self.run_main('boot=live tc_slot=A tc_keywait=3', tty=path, pressed=False)
        self.assertEqual((code, mark, calls), (0, '', []))
        self.assertIn('no Space within 3 s', log)

    def test_no_space_leaves_the_agreed_waiting_line_on_the_screen(self):
        # owner, 22 December 2026 (Table 5): "Starting the thin client…" until the next page, not a blank screen
        self.assertEqual(self.mod.WAITING, 'Starting the thin client…')
        with tempfile.NamedTemporaryFile(delete=False) as tty:
            path = tty.name
        self.addCleanup(os.unlink, path)
        self.run_main('boot=live tc_slot=A tc_keywait=3', tty=path, pressed=False)
        shown = Path(path).read_text(encoding='utf-8')
        self.assertTrue(shown.rstrip().endswith('Starting the thin client…\x1b[?25l'), shown[-80:])
        Path(path).write_bytes(b'')
        self.run_main('boot=live tc_slot=A tc_keywait=3', tty=path, pressed=True)
        self.assertTrue(Path(path).read_text(encoding='utf-8').endswith('\x1b[2J\x1b[H\x1b[?25h'))

    def test_a_space_read_during_the_image_check_opens_the_menu_at_once(self):
        start = time.monotonic()
        code, mark, calls, log = self.run_main('boot=live tc_slot=A tc_keywait=3', early=True)
        self.assertEqual((code, mark), (0, 'how=key\n'))
        self.assertEqual(calls, [['systemctl', '--no-block', 'isolate', 'thinclient-install.target']])
        self.assertIn('Space during the image check', log)
        self.assertLess(time.monotonic() - start, 1)
        # a start that shows no screen ignores it (a tool's start)
        code, mark, calls, log = self.run_main('boot=live tc_mode=reset tc_keywait=3', early=True)
        self.assertEqual((code, mark, calls), (0, '', []))


@unittest.skipUnless(hasattr(os, 'openpty'), 'needs a pseudo-terminal')
class TheKeyboard(unittest.TestCase):
    def setUp(self):
        self.mod = load()
        self.main, self.side = os.openpty()
        self.addCleanup(os.close, self.main)
        self.addCleanup(os.close, self.side)

    def test_a_space_held_from_before_counts(self):
        self.mod.raw(self.side)   # as main(): keys one by one (a terminal's line mode would wait for Enter)
        os.write(self.main, b'   ')
        self.assertTrue(self.mod.space_within(self.side, 3))

    def test_another_key_does_not_and_the_wait_ends(self):
        os.write(self.main, b'x\n')
        start = time.monotonic()
        self.assertFalse(self.mod.space_within(self.side, 0.5))
        self.assertLess(time.monotonic() - start, 2)

    def test_raw_mode_reads_one_key(self):
        old = self.mod.raw(self.side)
        self.assertIsNotNone(old)
        os.write(self.main, b' ')
        self.assertTrue(self.mod.space_within(self.side, 2), 'no Enter needed')


@unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
class FromTheFirstSecond(unittest.TestCase):
    """The start-up image's own step (owner, 22 December 2026, Table 5): the line from its first step, a keyboard
    helper through the image check, ended before the running system starts."""

    def start(self, line, keys=None, shell=None):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        (root / 'cmdline').write_text(line + '\n', encoding='utf-8')
        (root / 'uptime').write_text('12.34 50.00\n', encoding='utf-8')
        tty = root / 'tty'
        tty.write_text('', encoding='utf-8')
        (root / 'keys').write_text(keys or '', encoding='utf-8')
        (root / 'run').mkdir()
        env = dict(os.environ, TC_KEY_TTY=str(tty), TC_KEY_IN=str(root / 'keys'), TC_KEY_RUN=str(root / 'run'), TC_KEY_CMDLINE=str(root / 'cmdline'),
                   TC_KEY_UPTIME=str(root / 'uptime'))
        command = [shell, 'sh'] if shell else [SH]
        done = subprocess.run(command + [str(EARLY_TOP)], env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        pid = root / 'run/thinclient-start-key.pid'
        if pid.exists():
            self.addCleanup(self.stop, int(pid.read_text().strip()))
        return root

    @staticmethod
    def stop(pid):
        try:
            os.kill(pid, 15)
        except OSError:
            pass

    def test_a_sticks_line_shows_the_agreed_line_at_once(self):
        root = self.start('boot=live tc_slot=A tc_keywait=3')
        shown = (root / 'tty').read_text(encoding='utf-8')
        self.assertIn('Starting the thin client… Press Space for the start menu', shown)
        self.assertIn('\x1b[12;13H', shown, 'in the middle of an 80 x 25 screen when its size cannot be read')
        self.assertTrue((root / 'run/thinclient-start-key.pid').exists())

    def test_only_where_the_running_system_shows_it(self):
        for line in ('boot=live tc_slot=A', 'boot=live tc_keywait=3', 'boot=live tc_slot=A tc_keywait=0',
                     'boot=live tc_slot=A tc_keywait=x', 'boot=live tc_slot=A tc_keywait=3 tc_mode=reset',
                     'boot=live tc_slot=A tc_keywait=3 tc_menu=1', 'boot=live tc_slot=A tc_keywait=3 tc_desk=2',
                     'boot=live tc_slot=A tc_keywait=3 tc_route=desktop', 'boot=live tc_slot=A tc_keywait=123'):
            with self.subTest(line=line):
                root = self.start(line)
                self.assertEqual((root / 'tty').read_text(encoding='utf-8'), '')
                self.assertFalse((root / 'run/thinclient-start-key.pid').exists())

    @unittest.skipUnless(BUSYBOX, 'needs busybox (the start-up image\'s shell)')
    def test_a_space_is_kept_for_the_running_system(self):
        root = self.start('boot=live tc_slot=A tc_keywait=3', keys=' ', shell=BUSYBOX)
        mark = root / 'run/thinclient-start-key.space'
        end = time.monotonic() + 10
        while not mark.exists() and time.monotonic() < end:
            time.sleep(0.1)
        self.assertTrue(mark.exists())

    def test_init_bottom_ends_the_helper(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        helper = subprocess.Popen(['sleep', '30'])
        self.addCleanup(helper.kill)
        (root / 'thinclient-start-key.pid').write_text(f'{helper.pid}\n', encoding='utf-8')
        env = dict(os.environ, TC_KEY_RUN=str(root), TC_KEY_TTY=str(root / 'tty'))
        subprocess.run([SH, str(EARLY_BOTTOM)], env=env, check=True, timeout=20)
        self.assertIsNotNone(helper.wait(timeout=5))
        self.assertFalse((root / 'thinclient-start-key.pid').exists())

    def alive(self, pid):
        try:
            with open(f'/proc/{pid}/stat', encoding='ascii') as handle:
                return handle.read().split(')')[-1].split()[0] != 'Z'
        except OSError:
            return False

    def wait_gone(self, pid):
        end = time.monotonic() + 5
        while self.alive(pid) and time.monotonic() < end:
            time.sleep(0.05)
        return not self.alive(pid)

    @unittest.skipUnless(BUSYBOX, 'needs busybox (the start-up image\'s shell)')
    def test_a_panic_ends_the_helper_at_once_and_gives_the_console_back(self):
        """initramfs-tools' panic runs scripts/panic before its shell: the helper stops drawing and reading."""
        root = self.start('boot=live tc_slot=A tc_keywait=3', shell=BUSYBOX)
        pid = int((root / 'run/thinclient-start-key.pid').read_text().strip())
        self.assertTrue(self.alive(pid))
        env = dict(os.environ, TC_KEY_RUN=str(root / 'run'), TC_KEY_TTY=str(root / 'tty'))
        subprocess.run([SH, str(EARLY_PANIC)], env=env, check=True, timeout=20)
        self.assertTrue(self.wait_gone(pid), 'the helper ended')
        self.assertFalse((root / 'run/thinclient-start-key.pid').exists())
        size = (root / 'tty').stat().st_size
        time.sleep(1.5)
        self.assertEqual((root / 'tty').stat().st_size, size, 'nothing drawn after the panic')
        self.assertTrue((root / 'tty').read_text(encoding='utf-8').endswith('\x1b[?25h'), 'the cursor back')
        text = EARLY_PANIC.read_text(encoding='utf-8')
        self.assertIn('stty sane 2>/dev/null < "${TC_KEY_TTY}"', text)
        self.assertEqual(subprocess.run([SH, str(EARLY_PANIC), 'prereqs'], capture_output=True, text=True).stdout,
                         '\n')

    def test_live_boots_failure_ends_the_helper_before_its_text(self):
        """live-boot's "BOOT FAILED!" (no medium, panic=10): our panic() runs Tc_screen_free, then live-boot's own."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        out = root / 'out'
        (root / 'live-panic').write_text('panic ()\n{\n\techo "live-boot: $*" >> "%s"\n}\n' % out, encoding='utf-8')
        script = ('Tc_screen_free () { echo freed >> "%s"; }\n. "%s"\n'
                  'panic "Unable to find a medium containing a live file system"\n'
                  'panic "again"\n') % (out, LIVE_PANIC)
        env = dict(os.environ, TC_LIVE_PANIC=str(root / 'live-panic'))
        done = subprocess.run([SH, '-c', script], env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(out.read_text(encoding='utf-8'),
                         'freed\nlive-boot: Unable to find a medium containing a live file system\n'
                         'live-boot: again\n')
        self.assertTrue(LIVE_PANIC.name > '9990-initramfs-tools.sh', 'read after live-boot\'s own panic()')
        quiet = subprocess.run([SH, str(LIVE_PANIC)], capture_output=True, text=True, timeout=20)
        self.assertEqual((quiet.returncode, quiet.stdout, quiet.stderr), (0, '', ''), 'nothing runs when read')
        verify = LIVE_VERIFY.read_text(encoding='utf-8')
        free = verify[verify.index('Tc_screen_free ()'):]
        free = free[:free.index('\n}\n')]
        self.assertIn('stty sane 2>/dev/null < /dev/tty1', free)
        self.assertLess(free.index('kill'), free.index('stty sane'))

    def test_in_the_image_and_executable(self):
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        for path in (EARLY_TOP, EARLY_BOTTOM, EARLY_PANIC):
            self.assertIn('"$root/etc/initramfs-tools/scripts/' + path.parent.name + '/thinclient-start-key"',
                          customize)
            self.assertTrue(os.access(path, os.X_OK), path)


class TheUnitAndTheLines(unittest.TestCase):
    def test_before_anything_of_the_thin_client(self):
        unit = UNIT.read_text(encoding='utf-8')
        for line in ('DefaultDependencies=no', 'Before=basic.target thinclient-install.service',
                     'ConditionKernelCommandLine=tc_keywait', 'ConditionKernelCommandLine=!tc_mode',
                     'ConditionKernelCommandLine=!tc_menu', 'ConditionKernelCommandLine=!tc_desk',
                     'ConditionPathExists=!/run/thinclient-menu', 'IgnoreOnIsolate=yes', 'TimeoutStartSec=20',
                     'WantedBy=basic.target'):
            self.assertIn(line + '\n', unit)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('systemctl enable thinclient-start-key.service', customize)
        self.assertIn('"$root/usr/local/sbin/thinclient-start-key"', customize)

    def test_a_sticks_lines_carry_the_wait_and_its_loader_shows_no_screen(self):
        entries = SD.stick_entries({'slot': 'A', 'trial': 'B'}, {}, 'x', keywait=7)
        for name in ('tc-z1-good-A', 'tc-z2-trial-B'):
            self.assertIn(' tc_keywait=7\n', entries[name][1])
        self.assertIn(' tc_keywait=3\n', SD.stick_entries({'slot': 'A'}, {}, 'x')['tc-z1-good-A'][1])
        self.assertNotIn('tc_keywait', SD.stick_entries({'slot': 'A'}, {}, 'x', case='disk')['tc-z1-good-A'][1],
                         'the PC\'s own disk shows the loader\'s list instead')
        self.assertIn('tc_keywait', SD.OWN_KEYS)
        self.assertIn('\ntimeout menu-disabled\n', SD.loader_conf(0, menu=False))
        self.assertIn('\ntimeout 0\n', SD.loader_conf(0))


if __name__ == '__main__':
    unittest.main()
