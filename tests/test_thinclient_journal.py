"""P296 (owner, 18 December 2026: "agreed, add it to next update"): the thin client's log is kept across restarts in a
small file on this device's TC_DATA (at most 50 MB), where there is room; without room it stays in memory."""
import importlib.machinery
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
SBIN = MODULE / 'rootfs/usr/local/sbin'
LIB = MODULE / 'rootfs/usr/local/lib/thinclient'
UNITS = MODULE / 'rootfs/etc/systemd/system'


def load():
    sys.dont_write_bytecode = True
    os.environ['THINCLIENT_LIB'] = str(LIB)
    loader = importlib.machinery.SourceFileLoader('thinclient_journal', str(SBIN / 'thinclient-journal'))
    spec = importlib.util.spec_from_loader('thinclient_journal', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Size(unittest.TestCase):
    def setUp(self):
        self.mod = load()

    def test_never_more_than_50_mb(self):
        self.assertLessEqual(self.mod.DESKTOP_MB, 50)
        self.assertLessEqual(self.mod.STICK_MB, 50)
        self.assertEqual(self.mod.size_mb('desktop', 100000, 1500, 1500), 48)

    def test_a_stick_keeps_room_beside_it(self):
        self.assertEqual(self.mod.size_mb('stick', 58), 32)
        self.assertEqual(self.mod.size_mb('stick', 40), 24)
        self.assertEqual(self.mod.size_mb('stick', 27), 0, 'under the minimum: the log stays in memory')

    def test_an_office_desktop_keeps_room_for_one_more_version(self):
        # TC_DATA with two versions of 1500 MB and 200 MB free: an update replaces the idle one, so the room is
        # 200 + 1500 - 1500 - 256 < 12
        self.assertEqual(self.mod.size_mb('desktop', 200, 1500, 1500), 0)
        # one version, the idle folder empty, 1800 MB free: 1800 - 1500 - 256 = 44
        self.assertEqual(self.mod.size_mb('desktop', 1800, 1500, 0), 44)
        self.assertEqual(self.mod.size_mb('desktop', 260, 0, 0), 0, 'the margin stays free')


class Trim(unittest.TestCase):
    def setUp(self):
        self.mod = load()
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.this = 'a' * 32
        for number, machine in enumerate(('b' * 32, 'c' * 32, self.this)):
            os.makedirs(os.path.join(self.folder, machine))
            for part in range(2):
                path = os.path.join(self.folder, machine, f'system@{part}.journal')
                with open(path, 'wb') as handle:
                    handle.write(b'x' * 10)
                os.utime(path, (1000 + number * 10 + part, 1000 + number * 10 + part))
        os.makedirs(os.path.join(self.folder, 'not-a-machine'))

    def test_earlier_starts_go_oldest_first_until_this_start_has_room(self):
        left = [2]

        def counting_free():   # 10 "MB" free; each removed file frees 5: two files give the 18 needed
            return 20 - left[0] * 5
        removed = []
        original = os.remove

        def remove(path):
            removed.append(path)
            left[0] -= 1
            original(path)
        os.remove, saved = remove, os.remove
        try:
            self.mod.trim(self.folder, self.this, need_mb=18, free=counting_free)
        finally:
            os.remove = saved
        self.assertEqual([os.path.relpath(p, self.folder).replace(os.sep, '/') for p in removed],
                         ['b' * 32 + '/system@0.journal', 'b' * 32 + '/system@1.journal'])
        self.assertFalse(os.path.isdir(os.path.join(self.folder, 'b' * 32)), 'an emptied folder goes')
        self.assertTrue(os.path.isdir(os.path.join(self.folder, 'c' * 32)))

    def test_this_start_s_own_files_and_other_folders_are_never_removed(self):
        self.mod.trim(self.folder, self.this, need_mb=10 ** 6, free=lambda: 0)
        self.assertEqual(sorted(os.listdir(self.folder)), sorted([self.this, 'not-a-machine']))
        self.assertEqual(len(os.listdir(os.path.join(self.folder, self.this))), 2)


class Wiring(unittest.TestCase):
    def test_runs_at_a_normal_start_and_in_the_tool_modes_and_never_stops_the_start(self):
        unit = (UNITS / 'thinclient-journal.service').read_text(encoding='utf-8')
        self.assertIn('WantedBy=multi-user.target thinclient-install.target', unit)
        self.assertIn('ExecStop=/usr/local/sbin/thinclient-journal stop', unit)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('systemctl enable thinclient-journal.service', customize)
        self.assertIn('rm -rf "$root/var/log/journal"', customize)

    def test_journald_keeps_it_only_where_the_file_is_mounted_and_caps_this_start(self):
        conf = (MODULE / 'rootfs/etc/systemd/journald.conf.d/thinclient.conf').read_text(encoding='utf-8')
        self.assertIn('Storage=auto', conf)
        self.assertNotIn('Storage=volatile', conf)
        self.assertIn('SystemMaxUse=16M', conf)
        self.assertIn('RuntimeMaxUse=32M', conf)
        mod = load()
        self.assertGreaterEqual(mod.THIS_START_MB, 16 + 1)

    def test_a_failure_leaves_the_log_in_memory_and_the_start_goes_on(self):
        mod = load()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        mod.JOURNAL = os.path.join(folder, 'journal')

        def broken():
            raise OSError(5, 'Input/output error')
        mod.start = broken
        self.assertEqual(mod.main(['thinclient-journal', 'start']), 0)


class NoSecretsInTheLog(unittest.TestCase):
    """P296 (owner, 18 December 2026): the log is now kept across restarts on TC_DATA, which is not encrypted, so no
    thin-client unit or script may write a secret into it: keys, tokens, Wi-Fi passwords, approval or join codes.
    The review of 18 December 2026 found none; this keeps it so. A line that prints a value whose name says it is
    secret fails; passing a secret to a program on its command line (where a failure message would show it) fails."""
    SECRET = re.compile(r'(password|passphrase|psk|auth_?key|authkey|join_?key|token|secret|private_?key|'
                        r'single_?use|vault_?key)', re.I)
    LOGS = re.compile(r'\b(log|print|say|logger|echo|sys\.stderr\.write)\b')

    def sources(self):
        roots = [MODULE / 'rootfs/usr/local/sbin', MODULE / 'rootfs/usr/local/lib/thinclient',
                 MODULE / 'rootfs/usr/local/bin', MODULE / 'rootfs/usr/lib/systemd/system-generators',
                 MODULE / 'rootfs/etc/systemd/system', MODULE / 'rootfs/usr/lib/live/boot']
        for root in roots:
            for path in sorted(root.rglob('*')):
                if path.is_file() and '__pycache__' not in path.parts and path.suffix not in ('.pyc', '.png', '.svg'):
                    yield path, path.read_text(encoding='utf-8', errors='replace')

    def test_no_line_logs_a_secret_value(self):
        found = []
        for path, text in self.sources():
            for number, line in enumerate(text.splitlines(), 1):
                code = line.split('#', 1)[0] if path.suffix != '.py' else line
                if not self.LOGS.search(code):
                    continue
                for value in re.findall(r'\{([^{}]+)\}|\$\{?([A-Za-z_][A-Za-z0-9_]*)', code):
                    name = value[0] or value[1]
                    if self.SECRET.search(name):
                        found.append(f'{path.name}:{number}: {line.strip()[:120]}')
        self.assertEqual(found, [])

    def test_secrets_go_to_programs_through_files_not_command_lines(self):
        tailnet = (MODULE / 'rootfs/usr/local/sbin/thinclient-tailnet').read_text(encoding='utf-8')
        self.assertIn("f'--auth-key=file:{key}'", tailnet)
        wifi = (MODULE / 'rootfs/usr/local/sbin/thinclient-wifi').read_text(encoding='utf-8')
        self.assertIn('never logged or put on a command line', wifi)
        buildvm = (MODULE / 'rootfs/usr/local/lib/thinclient/tcbuildvm.py').read_text(encoding='utf-8')
        self.assertIn("f'name={FW_CFG_JOIN},file={join}'", buildvm)


if __name__ == '__main__':
    unittest.main()
