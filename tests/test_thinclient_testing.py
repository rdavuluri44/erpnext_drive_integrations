"""The thin-client test harness (P303): the tier table, firmware variables, GRUB's environment block, console markers,
the lock pool and the memory holder, the resource check ("not run"), the results lines, the screen-reading judgement,
and that the harness's texts come from the module's own files and its example settings hold no private values.

Written with AI assistance (Claude Code)."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
TESTING = MODULE / 'testing'
sys.path.insert(0, str(TESTING))
import tclib  # noqa: E402
import tiers  # noqa: E402

try:
    import fcntl  # noqa: F401
    HAVE_FCNTL = True
except ImportError:   # the harness runs on Linux only
    HAVE_FCNTL = False
if HAVE_FCNTL:
    import tccases  # noqa: E402


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class TiersTest(unittest.TestCase):
    def setUp(self):
        self.table = tiers.load()

    def test_every_module_file_has_its_own_row(self):
        listed = subprocess.run(['git', 'ls-files', 'integrations/thinclient/'], cwd=ROOT, capture_output=True,
                                text=True)
        if listed.returncode == 0:
            files = listed.stdout.split()
        else:   # an exported tree (no git): every file in the folder
            top = ROOT / 'integrations' / 'thinclient'
            files = [p.relative_to(ROOT).as_posix() for p in top.rglob('*')
                     if p.is_file() and '__pycache__' not in p.parts]
        self.assertGreater(len(files), 100)
        self.assertEqual(tiers.unmatched(files, self.table), [],
                         'a new file under integrations/thinclient/ needs a row in testing/tiers.json')

    def test_a_new_unlisted_file_takes_the_full_round(self):
        new = 'integrations/thinclient/rootfs/opt/something-new'
        self.assertEqual(tiers.unmatched([new], self.table), [new])
        self.assertEqual(tiers.decide([new], self.table)['tier'], 'full')

    def test_rows(self):
        d = lambda *f: tiers.decide(list(f), self.table)  # noqa: E731
        self.assertEqual(d('integrations/thinclient/README.md')['tier'], 'unit')
        self.assertEqual(d('tests/test_thinclient_menu.py')['cases'], [])
        self.assertEqual(d('README.md')['tier'], 'none')
        menu = d('integrations/thinclient/rootfs/usr/local/sbin/thinclient-menu')
        self.assertEqual(menu['tier'], 'quick')
        self.assertEqual(menu['cases'], ['q1-stick-start', 'q2-menu-uefi', 'q3-nokey-disk', 'menu', 'grub'])
        self.assertIn('windows', d('integrations/thinclient/windows/install-thinclient.ps1')['cases'])
        self.assertIn('installfull', d('integrations/thinclient/linux/install-thinclient.sh')['cases'])
        self.assertEqual(d('integrations/thinclient/rootfs/usr/local/sbin/thinclient-journal')['cases'][-1],
                         'journal')
        self.assertEqual(d('integrations/thinclient/rootfs/usr/local/sbin/thinclient-printers')['cases'],
                         ['q1-stick-start', 'q2-menu-uefi', 'q3-nokey-disk'])
        self.assertEqual(d('integrations/thinclient/rootfs/usr/local/lib/thinclient/tc-verify-slot')['tier'],
                         'full+release')
        self.assertEqual(d('integrations/thinclient/rootfs/usr/lib/live/boot/0031-thinclient-verify')['tier'],
                         'full+release')
        self.assertEqual(d('integrations/thinclient/customize.sh')['tier'], 'base+full')
        self.assertEqual(d('integrations/thinclient/customize-base.sh')['cases'], ['full'])
        # the file's first row wins: thinclient-stick is the update path, not "the rest of the running system"
        self.assertEqual(d('integrations/thinclient/rootfs/usr/local/sbin/thinclient-stick')['rows'],
                         ['security and start-up path'])
        # the most any file asks
        self.assertEqual(d('integrations/thinclient/README.md', 'integrations/thinclient/build.sh')['tier'],
                         'base+full')

    def test_big_changes_take_the_full_round(self):
        many = [f'integrations/thinclient/rootfs/usr/share/thinclient/pages/f{i}.js' for i in range(11)]
        self.assertEqual(tiers.decide(many, self.table)['tier'], 'full')
        four_rows = ['integrations/thinclient/windows/a', 'integrations/thinclient/linux/a',
                     'integrations/thinclient/rootfs/usr/local/sbin/thinclient-journal',
                     'integrations/thinclient/rootfs/usr/local/sbin/thinclient-host']
        self.assertEqual(tiers.decide(four_rows, self.table)['tier'], 'full')
        self.assertEqual(tiers.decide(four_rows[:3], self.table)['tier'], 'quick')

    def test_patterns(self):
        rx = tiers.pattern_rx
        self.assertTrue(rx('a/**/README.md').match('a/README.md'))
        self.assertTrue(rx('a/**/README.md').match('a/b/c/README.md'))
        self.assertFalse(rx('a/*').match('a/b/c'))
        self.assertTrue(rx('a/**').match('a/b/c'))

    def test_cli_prints_json(self):
        out = subprocess.run([sys.executable, str(TESTING / 'tiers.py'), '--files',
                              'integrations/thinclient/rootfs/usr/local/sbin/thinclient-desk'],
                             capture_output=True, text=True, check=True).stdout
        d = json.loads(out)
        self.assertEqual(set(d), {'tier', 'cases', 'rows', 'files'})
        self.assertEqual(d['cases'][-3:], ['desk', 'deskwin', 'hpc'])

    @unittest.skipUnless(HAVE_FCNTL, 'Linux only')
    def test_every_case_the_table_names_exists(self):
        for row in self.table['rows']:
            tccases.expand(row['cases'])
        tccases.expand(self.table['quick_cases'])


class FirmwareTest(unittest.TestCase):
    def test_strings(self):
        self.assertEqual(tclib.efi_string('5'), b'5\x00\x00\x00')
        self.assertEqual(tclib.efivarfs_bytes(tclib.efi_string('1')), b'\x07\x00\x00\x001\x00\x00\x00')

    def test_virt_fw_vars_json(self):
        j = json.loads(tclib.fw_vars_json({'LoaderTimeMenuUSec': '1000000'}))
        self.assertEqual(j['version'], 2)
        v = j['variables'][0]
        self.assertEqual((v['name'], v['guid'], v['attr']),
                         ('LoaderTimeMenuUSec', '4a67b082-0a4c-41cf-b6c7-440b29bb8c4f', 7))
        self.assertEqual(bytes.fromhex(v['data']).decode('utf-16-le'), '1000000\x00')

    def test_the_guid_is_the_generators(self):
        gen = (MODULE / 'rootfs/usr/lib/systemd/system-generators/thinclient-menu-generator').read_text()
        self.assertIn(f'GUID={tclib.SDBOOT_GUID}', gen)
        self.assertIn('LoaderTimeMenuUSec', gen)

    def test_menu_vars(self):
        self.assertEqual(tclib.menu_vars(0), {'LoaderTimeMenuUSec': '1000000'})
        self.assertEqual(tclib.menu_vars(3)['LoaderConfigTimeoutOneShot'], '3')
        self.assertEqual(set(tclib.menu_vars(3)), set(tclib.MENU_VARS_OFF))

    def test_grubenv(self):
        b = tclib.grubenv_block({'slot': 'A', 'menu_wait': '30'})
        self.assertEqual(len(b), 1024)
        self.assertTrue(b.startswith(b'# GRUB Environment Block\nslot=A\nmenu_wait=30\n#'))
        self.assertEqual(tclib.grubenv_parse(b), {'slot': 'A', 'menu_wait': '30'})
        c = tclib.grubenv_set(b, {'menu_wait': None, 'menu_default': 'other'})
        self.assertEqual(tclib.grubenv_parse(c), {'slot': 'A', 'menu_default': 'other'})
        with self.assertRaises(ValueError):
            tclib.grubenv_block({'x': 'y' * 1100})
        with self.assertRaises(ValueError):
            tclib.grubenv_parse(b'nothing')

    def test_grubenv_cli(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, 'grubenv')
            self.assertEqual(tclib.main(['grubenv', f, 'slot=B', 'menu_once=1']), 0)
            self.assertEqual(tclib.grubenv_parse(Path(f).read_bytes()), {'slot': 'B', 'menu_once': '1'})


class ConsoleTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        self.log = os.path.join(self.d, 'serial.log')
        self.clock = FakeClock()
        self.con = tclib.Console(self.log, self.clock, self.clock.sleep)

    def write(self, text):
        with open(self.log, 'ab') as f:
            f.write(text.encode())

    def test_waits_for_a_line_written_later(self):
        self.write('BdsDxe: starting Boot0001\n')
        lines = iter(['', 'Image check, slot A: \x1b[1mverified 20261219-abc\x1b[0m (18 s)\r\n'])

        def sleep(s):
            self.clock.t += s
            self.write(next(lines, ''))
        self.con.sleep = sleep
        got = self.con.wait(r'verified 20261219-abc', 30)
        self.assertIn('verified 20261219-abc (18 s)', got)

    def test_deadline(self):
        self.write('nothing\n')
        self.assertIsNone(self.con.wait('verified', 10))
        self.assertGreaterEqual(self.clock.t, 10)

    def test_only_after_the_mark(self):
        self.write('Started singletest-shell\n')
        mark = self.con.mark()
        self.assertIsNone(self.con.wait('Started singletest-shell', 5, since=mark))
        self.write('BdsDxe: starting\nStarted singletest-shell\n')
        self.assertTrue(self.con.wait('Started singletest-shell', 5, since=mark))

    def test_count_and_fail(self):
        self.write('a x\na x\nKernel panic - not syncing\n')
        self.assertIsNotNone(self.con.find('x', count=2))
        self.assertIsNone(self.con.find('x', count=3))
        self.assertEqual(self.con.wait('never', 60, fail='Kernel panic')[0], 'fail')

    def test_shell_ready_only_after_the_last_firmware_start(self):
        self.write('BdsDxe: starting\nStarted singletest-shell\n')
        self.assertTrue(self.con.shell_ready())
        self.write('reboot: Restarting system\nBdsDxe: starting\n')
        self.assertFalse(self.con.shell_ready())


@unittest.skipUnless(HAVE_FCNTL, 'Linux only')
class LocksTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)

    def test_two_places(self):
        pool = tclib.LockPool(self.d, 2)
        a = pool.acquire(0)
        b = pool.acquire(0)
        self.assertEqual({a[0], b[0]}, {1, 2})
        with self.assertRaises(tclib.NotRun):
            pool.acquire(0)
        self.assertEqual(len(pool.busy()), 2)
        pool.release(a[1])
        c = pool.acquire(0)
        self.assertEqual(c[0], a[0])
        pool.release(b[1])
        pool.release(c[1])
        self.assertEqual(pool.busy(), [])

    def test_build_lock_seen_as_the_host_asks(self):
        lock = os.path.join(self.d, 'build.lock')
        self.assertFalse(tclib.is_held(lock))
        fd = tclib.try_lock(lock)
        self.assertTrue(tclib.is_held(lock))
        self.assertIsNone(tclib.try_lock(lock))
        os.close(fd)
        self.assertFalse(tclib.is_held(lock))

    def test_memory_holder_holds_the_build_lock_while_a_place_is_busy(self):
        lock = os.path.join(self.d, 'build.lock')
        pool = tclib.LockPool(self.d, 2)
        self.assertEqual(tclib.memhold(lock, self.d, 2, sleep=lambda s: None, log=lambda m: None), 'no place busy')
        _, fd = pool.acquire(0)
        seen = []

        def sleep(s):
            seen.append(tclib.is_held(lock))
            if len(seen) == 3:
                pool.release(fd)
        self.assertEqual(tclib.memhold(lock, self.d, 2, sleep=sleep, log=lambda m: None), 'no place busy')
        self.assertEqual(seen, [True, True, True])
        self.assertFalse(tclib.is_held(lock))   # given back

    def test_memory_holder_waits_for_a_running_build(self):
        lock = os.path.join(self.d, 'build.lock')
        pool = tclib.LockPool(self.d, 2)
        _, place = pool.acquire(0)
        build = tclib.try_lock(lock)          # a build holds it: the memory is grown already
        steps = []

        def sleep(s):
            steps.append(s)
            if len(steps) == 2:
                os.close(build)                # the build ends: the holder takes the lock at once
            if len(steps) == 4:
                self.assertTrue(tclib.is_held(lock))
                pool.release(place)
        tclib.memhold(lock, self.d, 2, sleep=sleep, log=lambda m: None)
        self.assertFalse(tclib.is_held(lock))

    def test_one_holder_at_a_time(self):
        holder = tclib.try_lock(os.path.join(self.d, 'memhold.lock'))
        self.assertEqual(tclib.memhold(os.path.join(self.d, 'b.lock'), self.d, 2), 'another holder runs')
        os.close(holder)


class ResourcesAndResultsTest(unittest.TestCase):
    def test_resource_problems(self):
        self.assertEqual(tclib.resource_problems(2560, mem=4000, disk=60, exists=lambda p: True), [])
        p = tclib.resource_problems(2560, mem=1000, disk=85, disk_limit=85, exists=lambda p: False)
        self.assertEqual(len(p), 3)
        self.assertIn('/dev/kvm is missing', p)

    def test_mem_available(self):
        with tempfile.NamedTemporaryFile('w', delete=False) as f:
            f.write('MemTotal: 3786752 kB\nMemFree: 1 kB\nMemAvailable:    2509824 kB\n')
        self.addCleanup(os.unlink, f.name)
        self.assertEqual(tclib.mem_available_mb(f.name), 2451)

    def test_results_line(self):
        line = tclib.results_line('menu stick-blank', tclib.LOOK, 'console ok;\tscreen\nreads', '2026-12-19T14:00:00Z')
        self.assertEqual(line, '2026-12-19T14:00:00Z\tmenu stick-blank\tneeds a look\tconsole ok; screen reads\n')
        self.assertEqual(tclib.parse_results_line(line)['status'], 'needs a look')
        with self.assertRaises(ValueError):
            tclib.results_line('x', 'OK')
        self.assertIsNone(tclib.parse_results_line('\t\t\tdetail of an older round\n'))

    @unittest.skipUnless(HAVE_FCNTL, 'Linux only')
    def test_summary_does_not_count_not_run_as_pass_or_fail(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, 'r', 'v.txt')
            tclib.append_result(f, 'a', tclib.PASS)
            tclib.append_result(f, 'b', tclib.NOT_RUN, '/dev/kvm is missing')
            c = tclib.summarise(Path(f).read_text().splitlines(True))
        self.assertEqual((c['PASS'], c['FAIL'], c['not run']), (1, 0, 1))

    def test_judge(self):
        self.assertEqual(tclib.judge(True, True), tclib.PASS)
        self.assertEqual(tclib.judge(True, False), tclib.LOOK)
        self.assertEqual(tclib.judge(False, True), tclib.FAIL)

    def test_ocr_match(self):
        ok, rep = tclib.ocr_match('Started from: USB stick\nThin cIient (from this stick)\nMake a new stick',
                                  ['Started from: USB stick', 'Thin client (from this stick)'], ['Windows'])
        self.assertTrue(ok, rep)
        ok, rep = tclib.ocr_match('Started from: USB stick\nWindows', [], ['Windows'])
        self.assertFalse(ok)

    def test_settings_file(self):
        cfg = tclib.parse_env('# c\nTC_WORK=/w\nTC_RESULTS=$TC_WORK/r\nexport TC_GPG_KEY="a key (x)"\nTC_EMPTY=\n')
        self.assertEqual(cfg['TC_RESULTS'], '/w/r')
        self.assertEqual(cfg['TC_GPG_KEY'], 'a key (x)')
        self.assertEqual(cfg['TC_EMPTY'], '')
        with self.assertRaises(ValueError):
            tclib.parse_env('rm -rf /\n')

    def test_example_settings_are_neutral_and_load(self):
        text = (TESTING / 'thinclient-testing.env.example').read_text()
        cfg = tclib.load_config(str(TESTING / 'thinclient-testing.env.example'), environ={})
        self.assertEqual(cfg['TC_PLACES'], '2')
        for key, value in cfg.items():
            if key.startswith('TC_') and key != 'TC_CONFIG' and value.startswith('/srv/'):   # TC_CONFIG: the file itself
                self.assertTrue(value.startswith('/srv/example/') or key in ('TC_BUILD_LOCK',), (key, value))
        self.assertNotRegex(text, r'\d+\.\d+\.\d+\.\d+')

    def test_no_private_names_in_the_harness(self):
        bad = re.compile(r'/srv/erp|c296|u1218|p303c|p221/gnupg|deskcase-2026|vpn-test|ssh buildvm|192\.168\.', re.I)
        for f in TESTING.rglob('*'):
            if f.is_file() and '__pycache__' not in f.parts:
                self.assertIsNone(bad.search(f.read_text(errors='replace')), f)


@unittest.skipUnless(HAVE_FCNTL, 'Linux only')
class CasesTest(unittest.TestCase):
    def test_markers_are_the_codes_own_lines(self):
        for name, (_, path, text) in tccases.MARKERS.items():
            if path:
                src = (MODULE / path).read_text()
                self.assertIn(text, src, f'{name}: {path} no longer writes {text!r}')
        for name, (text, path) in tccases.SCREEN.items():
            src = (MODULE / path).read_text()
            self.assertTrue(text in src or text.replace("'", "\\'") in src, f'{name}: {text!r} not in {path}')

    def test_menu_texts_from_the_module(self):
        t = tccases.menu_texts()
        self.assertEqual(t['HEAD_STICK'], 'Started from: USB stick')
        self.assertTrue(t['PLUGGED'].startswith('A thin-client stick is plugged in'))
        for c in tccases.MENU_CASES:
            fw, boot, disk, extra, plus, minus = tccases.menu_case(c, t)
            self.assertIn(t['ERASE'], plus + minus)
            self.assertFalse(set(plus) & set(minus), c)

    def test_line_number(self):
        t = tccases.menu_texts()
        known = [t[k] for k in tccases.MENU_LINE_KEYS]
        text = ('Started from: USB stick\nKk)\n\nThin client (fron this si\nCheck this PC\n\n'
                'Install the thin client on this PC\nMake a new stick\n\nStarted from: USB stick\n\n'
                'Thin client (from this stick)\n\nCheck this PC\nInstall the thin client on this PC\nMake a new stick\n')
        self.assertEqual(tccases.line_number(text, t['INSTALL_LINE'], known), 3)
        self.assertEqual(tccases.line_number(text, t['MAKESTICK'], known), 4)
        self.assertIsNone(tccases.line_number(text, 'Windows', known))

    def test_groups(self):
        self.assertEqual(tccases.expand(['quick']), ['q1-stick-start', 'q2-menu-uefi', 'q3-nokey-disk'])
        self.assertEqual(len(tccases.expand(tccases.FULL_ORDER)), len(set(tccases.expand(tccases.FULL_ORDER))))
        with self.assertRaises(SystemExit):
            tccases.expand(['nonsense'])
        self.assertEqual(tccases.quick_cases(extra=['journal'])[-2:], ['journal-disk', 'journal-stick'])

    def run_with(self, problems=None, mem=None):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        vd = os.path.join(d, '20261219-abc')
        os.makedirs(vd)
        open(os.path.join(vd, 'stick.img'), 'w').close()
        cfg = dict(tclib.DEFAULTS, TC_WORK=os.path.join(d, 'w'), TC_RESULTS=os.path.join(d, 'r'),
                   TC_LOCK_DIR=os.path.join(d, 'locks'), TC_QEMU_IMAGE='x', TC_MEM_WAIT='0')
        run = tccases.Run(cfg, vd)
        return run

    def test_a_case_that_cannot_start_is_not_run(self):
        run = self.run_with()
        with mock.patch.object(tclib, 'resource_problems', return_value=['/dev/kvm is missing']):
            run.run_case('q1-stick-start')
        lines = Path(run.results).read_text().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].split('\t')[1:], ['q1-stick-start', 'not run', '/dev/kvm is missing'])

    def test_short_memory_is_not_run(self):
        run = self.run_with()
        run.cfg['TC_MEMORY_HOLD'] = 'never'
        with mock.patch.object(tclib, 'resource_problems', return_value=[]), \
                mock.patch.object(tclib, 'mem_available_mb', return_value=100):
            run.run_case('q2-menu-uefi')
        line = Path(run.results).read_text()
        self.assertIn('\tnot run\tmemory: 100 MB available', line)

    def test_external_case_without_its_command_is_not_run(self):
        run = self.run_with()
        run.run_case('windows')
        self.assertIn('\twindows\tnot run\tTC_WINDOWS_CMD is not set', Path(run.results).read_text())

    def test_harness_error_needs_a_look_not_fail(self):
        run = self.run_with()
        with mock.patch.object(tclib, 'resource_problems', return_value=[]), \
                mock.patch.object(tclib, 'mem_available_mb', return_value=99999), \
                mock.patch.object(tccases, '_pc', side_effect=RuntimeError('docker not reachable')):
            run.run_case('q3-nokey-disk')
        self.assertIn('\tneeds a look\tharness error: docker not reachable', Path(run.results).read_text())
        self.assertEqual(run.pool.busy(), [])   # the place was given back

    def test_addon_off_is_in_the_full_round_and_needs_the_addon(self):
        self.assertIn('addon-off', tccases.expand(tccases.FULL_ORDER))
        self.assertNotIn('addon-off', tccases.GROUPS['quick'])
        run = self.run_with()
        self.assertFalse(run.addon)
        with mock.patch.object(tclib, 'resource_problems', return_value=[]), \
                mock.patch.object(tclib, 'mem_available_mb', return_value=99999):
            run.run_case('addon-off')
        self.assertIn('\taddon-off\tnot run\tno test add-on', Path(run.results).read_text())

    def test_release_unchanged(self):
        sys.path.insert(0, str(MODULE))
        import release_scan
        run = self.run_with()
        self.assertIsNone(run.release_unchanged())           # a folder made before build once: no check
        rel = os.path.join(os.path.dirname(run.version_dir), 'release')
        os.makedirs(rel)
        for n in release_scan.SIX:
            Path(rel, n).write_bytes(n.encode())
        Path(run.version_dir, 'release-dir').write_text(rel + '\n')
        Path(run.version_dir, 'tested.sha256').write_text(release_scan.sums(rel))
        Path(run.version_dir, tccases.tcpc.ADDON_FILE).write_bytes(b'x')
        self.assertTrue(tccases.Run(run.cfg, run.version_dir).addon)
        self.assertTrue(run.release_unchanged())
        Path(rel, 'initrd.img').write_bytes(b'changed')
        self.assertFalse(run.release_unchanged())
        lines = [ln.split('\t')[1:3] for ln in Path(run.results).read_text().splitlines()]
        self.assertEqual(lines, [['release-unchanged', 'PASS'], ['release-unchanged', 'FAIL']])


class ScriptsTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which('bash') and os.name != 'nt', 'bash')
    def test_shell_syntax(self):
        for f in ('tc-round.sh', 'tc-nightly.sh', 'tcdisk.sh'):
            subprocess.run(['bash', '-n', str(TESTING / f)], check=True)

    def test_the_timer_is_not_enabled_by_install(self):
        script = (TESTING / 'tc-round.sh').read_text()
        block = script.split('  install-timer)', 1)[1].split(';;', 1)[0]
        self.assertIn('daemon-reload', block)
        self.assertIsNone(re.search(r'^\s*systemctl enable', block, re.M))

    def test_no_test_addition_any_more(self):
        """Build once: nothing is laid into the image; the test shell comes only from the test add-on."""
        script = (TESTING / 'tc-round.sh').read_text()
        self.assertNotIn('singletest-shell.service', script)
        self.assertNotIn('mksquashfs', script)
        self.assertIsNone(re.search(r'^test_addition\(\)', script, re.M))
        for f in TESTING.rglob('*'):
            if f.is_file() and '__pycache__' not in f.parts and f.suffix in ('.py', '.sh'):
                self.assertNotIn('[Service]', f.read_text(), f)   # no unit of the test shell's own in the harness

    def test_build_once_steps(self):
        build = (TESTING / 'tc-round.sh').read_text().split('build(){', 1)[1].split('\n}\n', 1)[0]
        order = ['build_in_container.sh', 'release_scan.py" sums', 'release_scan.py" scan', 'stick_manifest.py" --out "$T"',
                 '--signed-list', 'test_addon.py" build', 'addon apply', 'release_scan.py" compare']
        pos = [build.find(s) for s in order]
        self.assertNotIn(-1, pos, dict(zip(order, pos)))
        self.assertEqual(pos, sorted(pos))
        self.assertIn('T=$TC_WORK/test', build)
        # the stick step writes install.tar and boot.tar again: they are copied, never linked into the test folder
        link = re.search(r'^\s*(.*)\) ln ', build, re.M).group(1)
        self.assertNotIn('install.tar', link)
        self.assertNotIn('boot.tar', link)


class AddonWiringTest(unittest.TestCase):
    """The harness lays the test add-on on before every power-on (tcpc.inner_start), on each disk that has
    thin-client boot lines; the office desktop through GRUB gets it next to its slots."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(MODULE))
        import tcpc
        import test_addon
        cls.tcpc, cls.ta = tcpc, test_addon

    def test_names_are_the_addons(self):
        self.assertEqual(self.tcpc.ADDON_FILE, self.ta.ADDON_NAME)
        self.assertEqual(self.tcpc.SHELL_MARK, 'Started ' + self.ta.SHELL_UNIT.rsplit('.', 1)[0])

    def test_the_module_is_mounted(self):
        box = self.tcpc.Box('n', 'img', '/w0', '/v0')
        self.assertIn((str(MODULE), '/m', 'ro'), [(os.path.normpath(a), b, c) for a, b, c in box.mounts])
        self.assertIn(('/v0', '/new', 'ro'), box.mounts)

    def test_every_power_on_lays_it_on(self):
        src = (TESTING / 'tcpc.py').read_text()
        start = src.split('def inner_start(spec):', 1)[1]
        self.assertLess(start.index('inner_addon(spec, drives)'), start.index("subprocess.run(args, check=True)"))
        self.assertIn("'addon': self.addon", src)

    def test_desktop_menu(self):
        text = (MODULE / 'templates' / 'desktop-grub.cfg').read_text()
        n = len(re.findall(r'initrd /\$tc\w+/initrd\.img', text))
        self.assertGreater(n, 0)
        on = self.tcpc.desktop_with_addon(text)
        self.assertEqual(on.count('/initrd.img /tc-test-addon.img'), n)
        self.assertEqual(self.tcpc.desktop_with_addon(on), on)          # once only
        self.assertEqual(self.tcpc.desktop_without_addon(on), text)

    def fake_ta(self, parts, entries=(), menus=()):
        calls = []

        class Esp:
            def __init__(self, disk, run=None):
                self.image = disk

            def read(self, path):
                return b'menu' if path in menus else None

        ta = mock.Mock()
        ta.gpt_partitions.side_effect = parts if callable(parts) else (lambda raw: parts)
        ta.Esp = Esp
        ta.GRUB_MENUS = self.ta.GRUB_MENUS
        ta._entries.return_value = list(entries)
        ta.apply.side_effect = lambda raw, addon: calls.append(('apply', raw, addon)) or 1
        ta.remove.side_effect = lambda raw: calls.append(('remove', raw)) or 1
        ta.status.side_effect = lambda raw: (calls[-1][0] == 'apply', 2 if calls[-1][0] == 'apply' else 0)
        return ta, calls

    def test_disks_without_boot_lines_are_left_alone(self):
        def nogpt(raw):
            raise ValueError('no GPT')
        ta, calls = self.fake_ta(nogpt)
        self.assertEqual(self.tcpc.addon_disk('/w/disks/a.img', 'on', b'x', ta), 'no GPT, left alone')
        ta, calls = self.fake_ta({'TC_EFI': (1048576, 1)})   # an old stick not yet written: nothing on TC_EFI
        self.assertEqual(self.tcpc.addon_disk('/w/disks/a.img', 'on', b'x', ta), 'no boot lines, left alone')
        ta, calls = self.fake_ta({'Basic data partition': (1, 1)})   # Windows
        self.assertEqual(self.tcpc.addon_disk('/w/disks/a.img', 'on', b'x', ta), 'no boot lines, left alone')
        self.assertEqual(calls, [])

    def test_on_and_off(self):
        ta, calls = self.fake_ta({'TC_EFI': (1048576, 1)}, entries=['tc-a.conf'])
        self.assertEqual(self.tcpc.addon_disk('/w/disks/a.img', 'on', b'x', ta), 'on (2 boot lines load it)')
        self.assertEqual(calls, [('apply', '/w/disks/a.img', b'x')])
        ta, calls = self.fake_ta({'TC_EFI': (1048576, 1)}, menus=[self.ta.GRUB_MENUS[0]])
        self.assertEqual(self.tcpc.addon_disk('/w/disks/a.img', 'off', b'x', ta), 'off')
        self.assertEqual(calls, [('remove', '/w/disks/a.img')])

    def disk_with_entries(self, name, typ, entry):
        """A 64 MB GPT disk with one FAT partition NAME holding loader/entries/a.conf."""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        img = os.path.join(d, 'disk.img')
        subprocess.run(['truncate', '-s', '64M', img], check=True)
        subprocess.run(['sgdisk', '-o', '-n', '1:1M:+40M', '-t', f'1:{typ}', '-c', f'1:{name}', img], check=True,
                       capture_output=True)
        part = os.path.join(d, 'p1.img')
        subprocess.run(['truncate', '-s', '40M', part], check=True)
        subprocess.run(['mkfs.vfat', part], check=True, capture_output=True)
        env = dict(os.environ, MTOOLS_SKIP_CHECK='1')
        for a in (['mmd', '-i', part, '::loader'], ['mmd', '-i', part, '::loader/entries']):
            subprocess.run(a, check=True, env=env)
        conf = os.path.join(d, 'a.conf')
        Path(conf).write_text(entry)
        subprocess.run(['mcopy', '-i', part, conf, '::loader/entries/a.conf'], check=True, env=env)
        subprocess.run(['dd', f'if={part}', f'of={img}', 'bs=1M', 'seek=1', 'conv=notrunc', 'status=none'], check=True)
        return img

    @unittest.skipUnless(shutil.which('mcopy') and shutil.which('mkfs.vfat') and shutil.which('sgdisk'), 'mtools')
    def test_on_a_real_stick_layout(self):
        img = self.disk_with_entries('TC_EFI', 'ef00', '# thinclient-sdboot\ntitle x\nlinux /vmlinuz\ninitrd /initrd.img\n')
        self.assertEqual(self.tcpc.addon_disk(img, 'on', b'ADDON', self.ta), 'on (1 boot lines load it)')
        self.assertEqual(self.tcpc.addon_disk(img, 'on', b'ADDON', self.ta), 'on (1 boot lines load it)')
        self.assertEqual(self.tcpc.addon_disk(img, 'off', b'ADDON', self.ta), 'off')

    @unittest.skipUnless(shutil.which('mcopy') and shutil.which('mkfs.vfat') and shutil.which('sgdisk'), 'mtools')
    def test_next_to_windows_xbootldr(self):
        """The thin client next to Windows: its systemd-boot entries and slots on TC_DATA (XBOOTLDR): the add-on goes
        there, on the entry's own partition."""
        entry = ('# thinclient-sdboot\ntitle Started from: this PC\nlinux /live/vmlinuz\ninitrd /live/initrd.img\n'
                 'options tc_route=desktop tc_loader=sdboot\n')
        img = self.disk_with_entries('TC_DATA', 'bc13c2ff-59e6-4262-a352-b275fd6f7172', entry)
        self.assertEqual(self.tcpc.addon_disk(img, 'on', b'ADDON', self.ta),
                         'on (next to another system: 1 systemd-boot lines on TC_DATA load it)')
        data = self.tcpc._part(self.ta, img, 1048576)
        self.assertEqual(data.read(self.ta.ESP_PATH), b'ADDON')
        self.assertIn(f'initrd /live/initrd.img\ninitrd /{self.ta.ESP_PATH}\n',
                      data.read('loader/entries/a.conf').decode())
        self.assertEqual(self.tcpc.addon_disk(img, 'off', b'ADDON', self.ta),
                         'off (next to another system: 0 systemd-boot lines on TC_DATA still load it)')
        self.assertEqual(data.read('loader/entries/a.conf').decode(), entry)
        self.assertIsNone(data.read(self.ta.ESP_PATH))

    def test_a_version_without_the_addon(self):
        out = io.StringIO()
        with mock.patch('os.path.exists', return_value=False), redirect_stdout(out):
            self.tcpc.inner_addon({'addon': 'on'}, [('stick', '/w/disks/s.qcow2')])
        self.assertIn('none in this version folder', out.getvalue())


if __name__ == '__main__':
    unittest.main()
