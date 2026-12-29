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
        self.assertEqual(menu['cases'],
                         ['q1-stick-start', 'q2-menu-uefi', 'q3-nokey-disk', 'untouched', 'later', 'later-addon', 'menu',
                          'grub'])
        self.assertIn('windows', d('integrations/thinclient/windows/install-thinclient.ps1')['cases'])
        self.assertIn('installfull', d('integrations/thinclient/linux/install-thinclient.sh')['cases'])
        self.assertEqual(d('integrations/thinclient/rootfs/usr/local/sbin/thinclient-journal')['cases'][-1],
                         'journal')
        self.assertEqual(d('integrations/thinclient/rootfs/usr/local/sbin/thinclient-printers')['cases'],
                         ['q1-stick-start', 'q2-menu-uefi', 'q3-nokey-disk', 'untouched', 'later',
                          'later-addon'])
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

    def test_a_pc_killed_ends_the_wait_as_gone(self):
        """Round 20261220-5fa348b: the host killed the PC for want of memory and the case waited 15 min for a line."""
        self.write('BdsDxe: starting\n[  159.3] Stopped thinclient-journal.service\n')
        got = self.con.wait('reboot: Restarting system', 900, gone=lambda: True)
        self.assertEqual(got, ('gone', '[  159.3] Stopped thinclient-journal.service'))
        self.assertLess(self.clock.t, 60)

    def test_a_pc_that_turned_itself_off_is_not_gone(self):
        self.write('BdsDxe: starting\n[   40.1] reboot: Power down\n')
        self.assertIsNone(self.con.wait('never', 900, gone=lambda: True))
        self.assertLess(self.clock.t, 60)

    def test_a_running_pc_waits_to_the_deadline(self):
        self.write('BdsDxe: starting\n')
        self.assertIsNone(self.con.wait('never', 100, gone=lambda: False))
        self.assertGreaterEqual(self.clock.t, 100)

    def test_the_last_lines_count_before_gone(self):
        self.write('BdsDxe: starting\nreboot: Restarting system\n')
        self.assertIn('Restarting', self.con.wait('reboot: Restarting system', 900, gone=lambda: True))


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

    def test_running_pcs_count_what_they_will_still_take(self):
        """Round 20261220-5fa348b: a second PC started while the first was still small; both grew; one was killed."""
        with tempfile.TemporaryDirectory() as proc:
            def pid(n, argv, rss_kb):
                os.mkdir(os.path.join(proc, str(n)))
                Path(proc, str(n), 'cmdline').write_bytes(b'\0'.join(a.encode() for a in argv) + b'\0')
                Path(proc, str(n), 'status').write_text(f'Name:\tx\nVmRSS:\t {rss_kb} kB\n')
            pid(10, ['qemu-system-x86_64', '-enable-kvm', '-m', '2048', '-name', 'a'], 512 * 1024)   # 1536 to come
            pid(11, ['/usr/bin/qemu-system-x86_64', '-m', '4G'], 5000 * 1024)                       # over its size
            pid(12, ['qemu-system-x86_64', '-m', 'size=1024M,slots=2'], 0)                          # 1024 to come
            pid(13, ['python3', '-m', '2048'], 0)                                                   # not a PC
            os.mkdir(os.path.join(proc, 'self'))
            self.assertEqual(tclib.qemu_unused_mb(proc), 1536 + 1024)
        with mock.patch.object(tclib, 'mem_available_mb', return_value=6000), \
                mock.patch.object(tclib, 'qemu_unused_mb', return_value=2560):
            self.assertEqual(tclib.mem_for_pcs_mb(), 3440)
            self.assertEqual(tclib.resource_problems(4000, disk=10, exists=lambda p: True),
                             ['memory: 3440 MB available, 4000 MB needed'])

    def test_host_oom_kills(self):
        out = ('2026-12-20T17:12:01+00:00 buildvm kernel: bash invoked oom-killer: gfp_mask=0x440dc0\n'
               '2026-12-20T17:12:06+00:00 buildvm kernel: Out of memory: Killed process 2567773 (qemu-system-x86) '
               'total-vm:5436016kB\n')
        run = mock.Mock(return_value=subprocess.CompletedProcess([], 0, out, ''))
        self.assertEqual(tclib.host_oom_kills(1000, run=run), ['17:12:06 qemu-system-x86'])
        self.assertIn('@1000', run.call_args[0][0])
        self.assertEqual(tclib.host_oom_kills(1000, run=mock.Mock(side_effect=OSError)), [])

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
                self.assertTrue(value.startswith('/srv/example/') or value == '/srv/example'
                                or key in ('TC_BUILD_LOCK',), (key, value))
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
        # a first copy that dropped the top line: the fuller copy counts (the update case picked "Check this PC")
        text = ('Started from: USB stick\n\nThin client Cinstalled on this PC)\nCheck this PC\n\n'
                f'{t["UPDATE"]}\n{t["RESET_INSTALLED"]}\n\nStarted from: USB stick\n\nThin client (from this stick)\n\n'
                f'Thin client (installed on this PC)\n\nCheck this PC\n\n{t["UPDATE"]}\n{t["RESET_INSTALLED"]}\n')
        self.assertEqual(tccases.line_number(text, t['UPDATE'], known), 4)

    def test_groups(self):
        self.assertEqual(tccases.expand(['quick']), ['q1-stick-start', 'q2-menu-uefi', 'q3-nokey-disk', 'untouched', 'later',
                          'later-addon'])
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
                   TC_LOCK_DIR=os.path.join(d, 'locks'), TC_QEMU_IMAGE='x', TC_MEM_WAIT='0', TC_DISK_WAIT='0',
                   TC_BUILD_LOCK=os.path.join(d, 'build.lock'))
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
                mock.patch.object(tclib, 'mem_available_mb', return_value=100), \
                mock.patch.object(tclib, 'qemu_unused_mb', return_value=0):   # not the build machine's own PCs
            run.run_case('q2-menu-uefi')
        line = Path(run.results).read_text()
        self.assertIn('\tnot run\tmemory: 100 MB available', line)

    def test_external_case_without_its_command_fails_naming_it(self):
        """P306: no silent skips. A missing setting is a FAIL that names it (20 December 2026: three groups were "not
        run" for want of a setting and looked like passes in the totals)."""
        run = self.run_with()
        with mock.patch.object(tclib, 'resource_problems', return_value=[]):
            for case in ('windows', 'desk-cases', 'update', 'update-old', 'reset-old', 'menu-stick-tc-newer'):
                run.run_case(case)
        text = Path(run.results).read_text()
        self.assertIn('\twindows\tFAIL\tmissing: TC_WINDOWS_CMD is not set', text)
        self.assertIn('\tupdate-old\tFAIL\tmissing: TC_OLD_P296_VERSION_DIR', text)
        # the multi-desk PC has a built-in case when TC_HPC_CMD is not given, so nothing is missing for it
        self.assertIsNone(run.missing('hpc'))
        self.assertIn('\tdesk-cases\tFAIL\tmissing: TC_DESKCASE is not set', text)
        self.assertIn('\tupdate\tFAIL\tmissing: TC_OLD_P296_VERSION_DIR is not set', text)
        self.assertIn('\treset-old\tFAIL\tmissing: TC_OLD_P296_VERSION_DIR', text)
        self.assertIn('\tmenu-stick-tc-newer\tFAIL\tmissing: TC_OLD_VERSION_DIR', text)
        self.assertNotIn('\tnot run\t', text)
        self.assertEqual(run.pool.busy(), [])
        # a folder named that has no stick.img is missing too
        run.cfg['TC_OLD_VERSION_DIR'] = os.path.dirname(run.version_dir)
        self.assertIn('no stick.img', run.missing('menu-stick-tc-newer'))

    def test_only_an_opt_out_by_name_is_not_run(self):
        run = self.run_with()
        run.cfg['TC_OPT_OUT'] = 'windows, desk'          # a case and a group, by name
        with mock.patch.object(tclib, 'resource_problems', return_value=[]):
            for case in ('windows', 'desk-cases', 'update-old'):   # update-old needs TC_OLD_P296_VERSION_DIR, unset here
                run.run_case(case)
        rows = [ln.split('\t')[1:3] for ln in Path(run.results).read_text().splitlines()]
        self.assertEqual(rows, [['windows', 'not run'], ['desk-cases', 'not run'], ['update-old', 'FAIL']])
        self.assertIn('opted out by name in TC_OPT_OUT', Path(run.results).read_text())

    def test_the_disk_layer_reports_a_missing_older_version_as_missing(self):
        sys.path.insert(0, str(MODULE))
        import tcpc
        box = tcpc.Box('n', 'img', '/w0', '/v0')
        done = subprocess.CompletedProcess([], 4, 'MISSING: TC_OLD_VERSION_DIR (no older version)\n', '')
        with mock.patch.object(box, 'run', return_value=done):
            with self.assertRaises(tclib.Missing) as cm:
                box.disk('x', 'tc-old')
        self.assertEqual(str(cm.exception), 'TC_OLD_VERSION_DIR (no older version)')
        self.assertIn('MISSING: TC_OLD_VERSION_DIR', (TESTING / 'tcdisk.sh').read_text())

    @unittest.skipUnless(shutil.which('bash'), 'bash')
    def test_outside_cases_never_take_the_build_lock(self):
        """P306: two rounds at once waited on the build lock (builds only). The Windows case holds the one Windows
        PC's lock; the build lock may be held by a build meanwhile."""
        run = self.run_with()
        run.cfg['TC_WINDOWS_CMD'] = 'exit 0'
        build = tclib.try_lock(run.cfg['TC_BUILD_LOCK'])   # a build is running
        self.addCleanup(os.close, build)
        with mock.patch.object(tclib, 'resource_problems', return_value=[]):
            run.run_case('windows')
        self.assertIn('\twindows\tPASS\texit 0', Path(run.results).read_text())
        self.assertEqual(tccases.EXTERNAL_LOCKS['windows'], 'windows-pc')
        held = tclib.try_lock(os.path.join(run.cfg['TC_LOCK_DIR'], 'windows-pc.lock'))
        self.assertIsNotNone(held)                          # given back at the end
        os.close(held)
        src = (TESTING / 'tccases.py').read_text()
        self.assertEqual(src.count("cfg['TC_BUILD_LOCK']"), 1, 'only the memory holder may name the build lock')

    def test_harness_error_needs_a_look_not_fail(self):
        run = self.run_with()
        with mock.patch.object(tclib, 'resource_problems', return_value=[]), \
                mock.patch.object(tclib, 'mem_available_mb', return_value=99999), \
                mock.patch.object(tccases, '_pc', side_effect=RuntimeError('docker not reachable')):
            run.run_case('q3-nokey-disk')
        self.assertIn('\tneeds a look\tharness error: docker not reachable', Path(run.results).read_text())
        self.assertEqual(run.pool.busy(), [])   # the place was given back

    def test_grub_space_is_on_the_hidden_screen(self):
        """Space opens our menu only from GRUB's hidden screen; since P313 the desktop's default wait is 5 s, so the
        case asks for the hidden one (failed on 20 December 2026 on the 5-second screen, where Space starts the thin
        client as agreed)."""
        self.assertIn('menu_wait=0', tccases.GRUBENVS['grub-space'].split())
        cfg = (TESTING.parent / 'templates' / 'desktop-grub.cfg').read_text()
        self.assertIn('if [ -n "$menu_wait" ]; then set timeout=$menu_wait', cfg)
        self.assertIn('if [ "$timeout" = 0 ]; then set tchidden=1; set timeout_style=hidden', cfg)
        self.assertRegex((TESTING.parent / 'build_desktop.sh').read_text(), r"seconds=5 ")

    def test_the_grub_and_bootscreen_cases_read_the_agreed_list(self):
        """P313 (owner, 20 December 2026): Thin client (v1.N), Windows, Reset this thin client, Make a new stick."""
        t = tccases.menu_texts()
        self.assertEqual(tccases.GRUB_LIST(t), ['Thin client', 'Windows', 'Reset this thin client', 'Make a new stick'])
        src = (TESTING / 'tccases.py').read_text()
        for case in ('def grub(', 'def bootscreen_windows('):
            body = src.split(case)[1].split('\ndef ')[0]
            self.assertIn('GRUB_LIST(', body, case)
        self.assertNotIn("[thin, win], [run.texts['HEAD_DISK'], run.texts['RESET_HERE']]", src)

    def test_the_boot_screens_are_read_once_drawn_whole(self):
        """Rounds 20261221-bdadd81 and -1354dea: a shot taken as soon as "Windows" was drawn held two lines (systemd-boot
        and GRUB draw line by line), read as "Reset this thin client" and "Make a new stick" missing."""
        src = (TESTING / 'tccases.py').read_text()
        boot = src.split('def bootscreen_windows(')[1].split('\ndef ')[0]
        for label in ("'first'", "'screen'"):
            check = boot.index(f"p.screen_check({label}")
            self.assertIn("p.wait(re.escape(run.texts['MAKESTICK']), 5)", boot[check - 400:check], label)
        grub = src.split('def grub(')[1].split('\ndef ')[0]
        self.assertIn("re.search(r'automatically', txt)", grub)

    def test_the_third_level_try_finds_the_desks_kernel_on_a_pc_of_its_own(self):
        """Round 20261221-1354dea, hpc: the try looked only for the copy next to Windows, never ran, and the desks'
        result was FAIL; a desks PC on its own disk starts the desks from the running slot (thinclient-host)."""
        for text in (tccases.DESKWIN_SYSTEM, tccases.DESKWIN_PROBE.format(accel='kvm')):
            self.assertIn('k=/run/thinclient/host/system/vmlinuz; [ -e $k ] || k=/run/live/medium/vmlinuz;', text)
        self.assertIn('-kernel $k ', tccases.DESKWIN_PROBE)

    def test_untouched_starts_are_in_every_round(self):
        # 28 December 2026: a stick started with no key hung on a laptop while every round passed
        self.assertIn('untouched', tccases.expand(['quick']))
        self.assertEqual(tiers.load()['quick_cases'], tccases.GROUPS['quick'])
        full = tccases.expand(tccases.FULL_ORDER)
        for case in ('untouched-many', 'untouched-release', 'untouched-gpu'):
            self.assertIn(case, full)
        self.assertEqual(tccases.UNTOUCHED_STARTS['untouched'], 3)
        self.assertEqual(tccases.UNTOUCHED_STARTS['untouched-many'], 10)
        for case in tccases.UNTOUCHED_STARTS:
            self.assertIs(tccases.CASES[case][0], tccases.untouched)
            self.assertIn(case, tccases.DEFAULT_SECS)
        # the quick check never adds a quick case twice when the tier table also names it
        self.assertEqual(tccases.quick_cases(extra=['untouched']).count('untouched'), 1)

    def test_untouched_plan_cuts_the_power_once(self):
        self.assertEqual(tccases.untouched_plan(1), ['key'])
        self.assertEqual(tccases.untouched_plan(2), ['key', 'key'])
        self.assertEqual(tccases.untouched_plan(3), ['key', 'cut', 'key'])
        plan = tccases.untouched_plan(10)
        self.assertEqual((plan.count('cut'), plan[1], plan[-1]), (1, 'cut', 'key'))

    def test_untouched_verdict(self):
        self.assertEqual(tccases.untouched_verdict([(1, 52, ''), (2, 48, '')]),
                         (tccases.PASS, 'start 1: page in 52 s; start 2: page in 48 s'))
        status, detail = tccases.untouched_verdict([(1, 52, ''), (2, None, 'the start screen still shown')])
        self.assertEqual(status, tccases.FAIL)
        self.assertIn('start 2: NO PAGE (the start screen still shown)', detail)
        self.assertEqual(tccases.untouched_verdict([])[0], tccases.FAIL)

    def test_untouched_texts_are_the_codes_own(self):
        self.assertEqual(tccases.SCREEN['start_line'][0], 'Starting the thin client')
        self.assertEqual(tccases.SCREEN['first_start'][0], 'Set up this Universal Client')

    def test_untouched_release_on_a_test_stick_is_not_run(self):
        run = self.run_with()
        run.addon = True
        with self.assertRaises(tclib.NotRun):
            tccases.untouched(run, 'untouched-release')

    def test_untouched_gpu_without_its_addon_is_not_run(self):
        run = self.run_with()
        with self.assertRaises(tclib.NotRun):
            tccases.untouched(run, 'untouched-gpu')

    def test_settings_reach_an_untouched_pc(self):
        run = self.run_with()
        p = run.pc('untouched', 'untouched', 'uefi', 'stick', '-')
        p.profile, p.addon_file = 'hp', 'tc-test-addon-gpu.img'
        self.assertEqual((p.pc.profile, p.pc.addon_file), ('hp', 'tc-test-addon-gpu.img'))

    def test_later_starts_are_in_every_round(self):
        # 28 December 2026: a test stick's later starts ran without its add-on and were refused unseen; the rounds
        # laid the add-on on again before every power-on, so they never started a stick as a person has it
        quick = tccases.expand(['quick'])
        self.assertIn('later', quick)
        self.assertIn('later-addon', quick)
        full = tccases.expand(tccases.FULL_ORDER)   # the full round too, as the README says
        for case in ('later', 'later-addon', 'untouched'):
            self.assertIn(case, full)
        for case in ('later', 'later-addon'):
            self.assertIs(tccases.CASES[case][0], tccases.later)
        self.assertEqual(tccases.later_plan(0), ['key'])
        self.assertEqual(tccases.later_plan(5), ['key', 'key', 'cut', 'key', 'cut', 'key'])
        self.assertGreaterEqual(tccases.LATER_STARTS, 5)

    def test_the_refusal_text_is_the_codes_own(self):
        text, source = tccases.SCREEN['refused']
        path = Path(tccases.__file__).resolve().parents[1] / source
        self.assertIn(text, path.read_text(encoding='utf-8'))

    def test_later_without_the_nolist_stick_or_the_addon_is_not_run(self):
        run = self.run_with()
        with self.assertRaises(tclib.NotRun):
            tccases.later(run, 'later')
        run.addon = False
        with self.assertRaises(tclib.NotRun):
            tccases.later(run, 'later-addon')

    def test_the_stick_choice_and_keep_reach_the_pc(self):
        run = self.run_with()
        p = run.pc('later', 'later', 'uefi', 'stick', '-')
        p.stick_file, p.addon = tccases.tcpc.NOLIST_STICK, 'keep'
        self.assertEqual((p.pc.stick_file, p.pc.addon), ('stick-nolist.img', 'keep'))

    def test_hp_boot_lines_are_the_release_options(self):
        """28 December 2026: an hp case's slot lines carry the release's own options (stick-cmdline.txt), never the
        test's serial console; the add-on line is checked when asked."""
        if str(MODULE) not in sys.path:
            sys.path.insert(0, str(MODULE))
        import test_addon
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        own = 'boot=live components live-media-path=/live sysrq_always_enabled=0 nosplash quiet loglevel=3 ' \
              'vt.global_cursor_default=0'
        (d / 'stick-cmdline.txt').write_text(own + '\n')
        run = mock.Mock(version_dir=str(d))
        sd = tccases._sdboot()
        entries = sd.stick_entries({'slot': 'A'}, {'A': sd.base_cmdline(own)}, 'Thin Client', versions={'A': '1'})
        lines = {'entries': {f'{k}.conf': v[1] for k, v in entries.items()}}
        self.assertEqual(tccases.line_problems(run, lines, addon=False), [])
        self.assertTrue(tccases.slot_lines(lines))
        on = {'entries': {k: test_addon.sd_with_addon(v) for k, v in lines['entries'].items()}}
        self.assertEqual(tccases.line_problems(run, on, addon=True), [])
        self.assertIn('the add-on line still there', ' '.join(tccases.line_problems(run, on, addon=False)))
        serial = {'entries': {k: test_addon.sd_with_serial(v) for k, v in on['entries'].items()}}
        self.assertIn('more: console=tty0 console=ttyS0,115200n8', ' '.join(tccases.line_problems(run, serial)))
        self.assertEqual(tccases.line_problems(run, {'entries': {}}), ['no slot line on the stick'])
        # GRUB's menu: every word of the release options on each kernel line, no serial console
        menu = (MODULE / 'templates' / 'stick-grub.cfg').read_text().replace('@CMDLINE@', own)
        self.assertEqual(tccases.line_problems(run, dict(lines, grub={'menu.cfg': menu})), [])
        self.assertIn('menu.cfg: a kernel line with a serial console', tccases.line_problems(
            run, dict(lines, grub={'menu.cfg': test_addon.grub_with_serial(menu)})))
        self.assertIn('menu.cfg: a kernel line without the release options quiet', tccases.line_problems(
            run, dict(lines, grub={'menu.cfg': menu.replace(' quiet ', ' ')})))
        # absolute (review of a35f32e3f): a profile with serial_log on fails even when its stick-cmdline.txt matches
        built_on = own + ' console=tty0 console=ttyS0,115200n8 systemd.journald.forward_to_console=1'
        (d / 'stick-cmdline.txt').write_text(built_on + '\n')
        same = sd.stick_entries({'slot': 'A'}, {'A': sd.base_cmdline(built_on)}, 'Thin Client', versions={'A': '1'})
        problems = tccases.line_problems(run, {'entries': {f'{k}.conf': v[1] for k, v in same.items()}})
        self.assertIn('stick-cmdline.txt names a serial console (a profile with boot.serial_log on)', problems)
        self.assertTrue(any('a serial console on the line' in b for b in problems), problems)

    def test_later_needs_own_partition_ids_not_rewritten_entries(self):
        """Round of 28 December 2026: on the stick with no signed list the first good start gave the stick its own
        partition IDs and kept its entries (tcsdboot.plan keeps an entry whose text is the same). That is right; the
        IDs must change."""
        built = {'entries': {}, 'part_ids': ['a', 'b'], 'dates': ['x']}
        p = mock.Mock()
        with mock.patch.object(tccases, 'line_problems', return_value=[]):
            p.boot_lines.return_value = dict(built, part_ids=['c', 'd'])
            self.assertEqual(tccases.later_rewritten(mock.Mock(), p, built), [])
            p.boot_lines.return_value = dict(built)
            self.assertEqual(tccases.later_rewritten(mock.Mock(), p, built),
                             ['after start 1: the first good start did not give the stick its own partition IDs'])

    def test_the_boot_lines_are_read_before_the_first_start(self):
        """Review of a35f32e3f: "later" reads the stick's boot lines before its first power-on, when the stick's copy
        (a qcow2 over the version folder's stick) did not exist yet. The read makes it, as a start would, from the
        case's own stick file."""
        made = []

        def fake_run(args, check=False, **kw):
            made.append(args)
            return mock.Mock(returncode=0, stdout=b'', stderr=b'')

        def exists(path):
            return path.startswith('/new/') or path in [a[-1] for a in made]

        with mock.patch.object(tccases.tcpc.subprocess, 'run', side_effect=fake_run), \
                mock.patch.object(tccases.tcpc.os.path, 'exists', side_effect=exists):
            self.assertEqual(tccases.tcpc.stick_overlay('later', 'stick-nolist.img'), '/w/disks/stick-later.qcow2')
            self.assertEqual(made, [['qemu-img', 'create', '-q', '-f', 'qcow2', '-b', '/new/stick-nolist.img', '-F',
                                     'raw', '/w/disks/stick-later.qcow2']])
            tccases.tcpc.stick_overlay('later', 'stick-nolist.img')   # made once only
            self.assertEqual(len(made), 1)
        src = Path(tccases.tcpc.__file__).read_text(encoding='utf-8')
        read = src[src.index('def inner_bootlines'):]
        read = read[:read.index('\ndef ')]
        self.assertLess(read.index('stick_overlay(run, stick_file)'), read.index('raw_view('))
        run = self.run_with()
        p = run.pc('later', 'later', 'uefi', 'stick', '-')
        p.stick_file = tccases.tcpc.NOLIST_STICK
        with mock.patch.object(p.pc.box, 'inner', return_value=mock.Mock(stdout='{"entries": {}}')) as inner, \
                mock.patch.object(p.pc, 'alive', return_value=False):
            p.boot_lines()
        self.assertEqual(inner.call_args.args, ('bootlines', p.pc.name, 'stick-nolist.img'))

    def test_addon_off_is_in_the_full_round_and_needs_the_addon(self):
        self.assertIn('addon-off', tccases.expand(tccases.FULL_ORDER))
        self.assertNotIn('addon-off', tccases.GROUPS['quick'])
        run = self.run_with()
        self.assertFalse(run.addon)
        with mock.patch.object(tclib, 'resource_problems', return_value=[]), \
                mock.patch.object(tclib, 'mem_available_mb', return_value=99999):
            run.run_case('addon-off')
        self.assertIn('\taddon-off\tFAIL\tmissing: the test add-on', Path(run.results).read_text())

    # ---------------------------------------------------------------- P306: runners, the split, the disk guard
    def test_split_is_even_by_recorded_time(self):
        secs = {'a': 600, 'b': 500, 'c': 300, 'd': 200, 'e': 100}
        plan = tccases.split_units([['e'], ['a'], ['b'], ['c', 'd']], 2, secs)
        loads = [sum(tccases.unit_secs(u, secs) for u in share) for share in plan]
        self.assertEqual(sorted(loads), [700, 1000])     # the best split of these: a+e, b+(c, d)
        self.assertEqual(plan[0][0], ['a'])                  # the longest first
        self.assertEqual(sorted(c for share in plan for u in share for c in u), ['a', 'b', 'c', 'd', 'e'])
        self.assertEqual(tccases.split_units([['a']], 2, secs), [[['a']], []])
        # the whole full round on two runners: within 10 % of half, by the default times; a group stays together
        units = tccases.full_units()
        plan = tccases.split_units(units, 2, tccases.DEFAULT_SECS)
        loads = [sum(tccases.unit_secs(u, tccases.DEFAULT_SECS) for u in share) for share in plan]
        self.assertLess(max(loads) - min(loads), 0.1 * sum(loads))
        self.assertIn(tccases.GROUPS['menu'], [u for share in plan for u in share])

    def test_recorded_times_win_over_the_defaults(self):
        run = self.run_with()
        os.makedirs(run.cfg['TC_WORK'], exist_ok=True)
        tccases.save_secs(run.cfg, [('grub-enter', 70, 'done'), ('hpc', 0, 'not run'), ('windows', 5, 'not run')])
        secs = tccases.recorded_secs(run.cfg)
        self.assertEqual(secs['grub-enter'], 70)
        self.assertEqual(secs['windows'], tccases.DEFAULT_SECS['windows'])

    def test_runners_have_their_own_work_folders_and_containers(self):
        run = self.run_with()
        seen = []

        def serial(self, names):
            seen.append((self.index, self.work, self.box.name, self.box.work, tuple(names)))
        with mock.patch.object(tccases.Run, 'run_serial', serial), \
                mock.patch.object(tccases.Run, 'release_unchanged', lambda self: None):
            run.run_units([['q1-stick-start'], ['q2-menu-uefi'], ['q3-nokey-disk']])
        self.assertEqual(len(seen), 2)                       # TC_RUNNERS default 2
        self.assertEqual(sorted(s[0] for s in seen), [1, 2])
        self.assertEqual(len({s[1] for s in seen}), 2)
        self.assertEqual(len({s[2] for s in seen}), 2)
        for i, work, _, boxwork, _ in seen:
            self.assertEqual(work, os.path.join(run.work, f'r{i}'))
            self.assertEqual(boxwork, work)
        self.assertEqual(sorted(c for s in seen for c in s[4]), ['q1-stick-start', 'q2-menu-uefi', 'q3-nokey-disk'])
        seen.clear()
        with mock.patch.object(tccases.Run, 'run_serial', serial), \
                mock.patch.object(tccases.Run, 'release_unchanged', lambda self: None):
            run.run_units([['q1-stick-start'], ['q2-menu-uefi']], runners=1)
        self.assertEqual([s[4] for s in seen], [('q1-stick-start', 'q2-menu-uefi')])

    def test_runner_results_reach_the_one_file_and_this_runs_counts(self):
        run = self.run_with()
        child = tccases.Run(run.cfg, None, parent=run, index=2)
        child.result('x', tclib.PASS, 'ok')
        run.result('y', tclib.FAIL, 'no')
        self.assertEqual(run.statuses, [('x', tclib.PASS), ('y', tclib.FAIL)])
        self.assertEqual(child.results, run.results)
        self.assertIn('r2 x: PASS', Path(run.log).read_text())

    def test_disk_guard_waits_for_space(self):
        run = self.run_with()
        run.cfg['TC_DISK_WAIT'] = '60'
        values = iter([90, 90, 80, 80])
        with mock.patch.object(tclib, 'disk_percent', side_effect=lambda p: next(values)), \
                mock.patch.object(tclib, 'wait_for', side_effect=lambda check, d, every: check() or check()):
            self.assertEqual(run.wait_for_disk('c'), 80)
        self.assertIn('disk at 90% (limit 85%): waiting up to 60 s', Path(run.log).read_text())

    # ---------------------------------------------------------------- P306: the end of a full round
    def test_round_verdict(self):
        ok = [('a', tclib.PASS), ('b', tclib.PASS)]
        lines = tccases.round_verdict(ok, 49 * 60 + 5, 50)
        self.assertEqual(lines[0], 'full round: 49 min 5 s (target 50 min)')
        self.assertEqual(lines[-1], 'Target met: P306 step 3 is due (working-agreements rule).')
        self.assertTrue(tccases.round_verdict(ok, 50 * 60, 50)[-1].startswith('Target met'))
        self.assertIn('over the target by 77.0 min', tccases.round_verdict(ok, 127 * 60, 50)[-1])
        lines = tccases.round_verdict(ok + [('hpc', tclib.FAIL)], 40 * 60, 50)
        self.assertIn('FAIL: hpc', lines)
        self.assertTrue(lines[-1].startswith('Target not met: a FAIL'))
        lines = tccases.round_verdict(ok + [('windows', tclib.NOT_RUN)], 40 * 60, 50)
        self.assertIn('not run: windows', lines)
        self.assertNotIn(tccases.TARGET_MET, lines)

    def test_summary_counts_this_run_only(self):
        run = self.run_with()
        tclib.append_result(run.results, 'old', tclib.FAIL, 'an earlier run')
        run.result('a', tclib.PASS)
        run.cfg['TC_TARGET_MIN'] = '30'
        lines = tccases.summary_lines(run, 29 * 60, full=True)
        self.assertTrue(lines[0].startswith('this run: PASS 1, FAIL 0, needs a look 0, not run 0'))
        self.assertEqual(lines[-1], tccases.TARGET_MET)
        self.assertNotIn(tccases.TARGET_MET, tccases.summary_lines(run, 31 * 60, full=True))
        self.assertNotIn(tccases.TARGET_MET, tccases.summary_lines(run, 60, full=False))

    def test_started_then_ends_when_no_start_begins(self):
        class P:
            factor = 1.0

            def __init__(self, answers):
                self.answers, self.asked, self.said = list(answers), [], []

            def wait(self, pattern, deadline):
                self.asked.append((pattern, deadline))
                return self.answers.pop(0)

            def say(self, msg):
                self.said.append(msg)
        p = P([None])
        self.assertIsNone(tccases.started_then(p, 'kiosk', 300))
        self.assertEqual(len(p.asked), 1)                  # not the full 300 s
        p = P(['Image check, slot A: verified v', 'Started thinclient-kiosk'])
        self.assertEqual(tccases.started_then(p, 'kiosk', 300), 'Started thinclient-kiosk')
        self.assertGreater(p.asked[1][1], 290)

    def test_settings_on_a_case_pc_reach_the_pc(self):
        run = self.run_with()
        p = run.pc('addon-off', 'addon-off', 'uefi', 'stick', '-')
        p.addon, p.heads, p.kind = 'off', 2, 'blank'
        self.assertEqual((p.pc.addon, p.pc.heads), ('off', 2))
        self.assertFalse(hasattr(p.pc, 'kind'))

    def test_take_the_stick_out_says_done_or_not(self):
        class P:
            def __init__(self, text):
                self.text = text

            def read_screen(self, label):
                return self.text

            def say(self, msg):
                pass

            def type(self, word):
                pass
        done = 'Done.\nDone. Take the stick out and restart the PC\nTake the stick out, then press Enter to restart'
        notdone = 'Not done (see above).\nTake the stick out, then press Enter to restart the PC.'
        self.assertEqual(tccases.answer_prompts(P(done), 's', 5, every=0), 'done')
        self.assertEqual(tccases.answer_prompts(P(notdone), 's', 5, every=0), 'notdone')

    def test_a_cases_disks_go_when_it_ends(self):
        run = self.run_with()
        disks = os.path.join(run.work, 'disks')
        os.makedirs(disks)
        names = ['base-tc-new.qcow2', 'early-stick-uefi-disk.img', 'early-stick-uefi-extra.img',
                 'stick-early-stick-uefi.qcow2', 'early-stick-bios-extra.img', 'q3-nokey-disk-disk.qcow2']
        for n in names:
            Path(disks, n).write_bytes(b'x')
        self.assertEqual(run.drop_disks('early-stick-uefi'), ['early-stick-uefi-disk.img', 'early-stick-uefi-extra.img',
                                                              'stick-early-stick-uefi.qcow2'])
        self.assertEqual(run.drop_disks('nokey-disk'), [])
        self.assertEqual(sorted(os.listdir(disks)), ['base-tc-new.qcow2', 'early-stick-bios-extra.img',
                                                     'q3-nokey-disk-disk.qcow2'])
        run.cfg['TC_KEEP_DISKS'] = '1'
        self.assertEqual(run.drop_disks('early-stick-bios'), [])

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


@unittest.skipUnless(HAVE_FCNTL, 'Linux only')
class ProfileTest(unittest.TestCase):
    """The virtual PC's shape (tcpc.profile_args): the usual PC and the hp profile (28 December 2026)."""

    def setUp(self):
        import tcpc
        self.tcpc = tcpc

    def test_usual_pc(self):
        args, zone = self.tcpc.profile_args({'run': 'r1'}, '/w/logs/r1.log')
        self.assertEqual(zone, '')
        self.assertEqual(args[:2], ['-vga', 'std'])
        self.assertIn('file:/w/logs/r1.log', args)
        self.assertIn('unix:/w/run/r1.sh,server=on,wait=off', args)
        self.assertNotIn('-rtc', args)

    def test_hp_profile(self):
        args, zone = self.tcpc.profile_args({'run': 'r1', 'profile': 'hp'}, '/w/logs/r1.log')
        joined = ' '.join(args)
        self.assertEqual(zone, 'IST-5:30')                        # Windows' local time, no zone files needed
        self.assertIn('-serial none', joined)                       # no port at ttyS0, as on the laptop
        self.assertIn('isa-serial,chardev=tcshell,index=1', joined)  # the test shell stays at ttyS1
        self.assertIn('-rtc base=localtime,clock=host', joined)
        self.assertIn('VGA,id=video0,edid=on,xres=1920,yres=1080', joined)
        self.assertNotIn('/w/logs/r1.log', joined)                  # no serial log to wait on

    def test_two_monitors_keep_their_card(self):
        args, _ = self.tcpc.profile_args({'run': 'r1', 'profile': 'hp', 'heads': 2}, '/l')
        self.assertIn('virtio-vga,id=video0,max_outputs=2', ' '.join(args))

    def test_profiles(self):
        self.assertEqual(self.tcpc.PROFILES, ('', 'hp'))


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
        # 28 December 2026: the profile's SHA-256 goes into build-info.json before the tested set is summed
        order = ['build_in_container.sh', 'sha256sum "$TC_PROFILE"', "info['profile']", 'release_scan.py" sums', 'release_scan.py" scan', 'stick_manifest.py" --out "$T"',
                 '--signed-list', 'test_addon.py" build', 'addon apply', 'release_scan.py" compare']
        pos = [build.find(s) for s in order]
        self.assertNotIn(-1, pos, dict(zip(order, pos)))
        self.assertEqual(pos, sorted(pos))
        self.assertIn('T=$TC_WORK/test', build)
        # the stick step writes install.tar and boot.tar again: they are copied, never linked into the test folder
        link = re.search(r'^\s*(.*)\) ln ', build, re.M).group(1)
        self.assertNotIn('install.tar', link)
        self.assertNotIn('boot.tar', link)


@unittest.skipUnless(HAVE_FCNTL, 'Linux only')
class DeleteCheckTest(unittest.TestCase):
    """tc-delete-check (P306): before a folder is deleted, what still depends on it; read-only."""

    @classmethod
    def setUpClass(cls):
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader('tcdeletecheck', str(TESTING / 'tc-delete-check'))
        spec = importlib.util.spec_from_loader('tcdeletecheck', loader)
        cls.dc = importlib.util.module_from_spec(spec)
        loader.exec_module(cls.dc)

    def tree(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        gone = os.path.join(d, 'old-round')
        os.makedirs(os.path.join(gone, 'repo', 'objects'))
        os.makedirs(os.path.join(gone, 'test', 'v1'))
        os.makedirs(os.path.join(d, 'old-round2'))            # a longer name: must not count
        return d, gone

    def test_finds_alternates_settings_and_links(self):
        d, gone = self.tree()
        info = os.path.join(d, 'next', 'repo', '.git', 'objects', 'info')
        os.makedirs(info)
        Path(info, 'alternates').write_text(os.path.join(gone, 'repo', 'objects') + '\n')
        Path(d, 'tc.conf').write_text(f'TC_WORK={d}/w\nTC_OLD_VERSION_DIR={gone}/test/v1\nTC_X={d}/old-round2\n')
        os.symlink(os.path.join(gone, 'test', 'v1'), os.path.join(d, 'latest'))
        os.makedirs(os.path.join(d, 'w', 'test', 'v2'))
        Path(d, 'w', 'test', 'v2', 'release-dir').write_text(gone + '\n')
        Path(d, 'w', 'big.img').write_bytes(gone.encode())    # not a record: not read
        found = self.dc.check([gone], [d], harness=[os.path.join(d, 'w')], proc=os.path.join(d, 'noproc'))
        self.assertEqual(sorted(k for k, _ in found), ['git alternates', 'harness record', 'names it', 'symlink'],
                         found)
        text = ' '.join(w for _, w in found)
        self.assertIn('tc.conf:2 (TC_OLD_VERSION_DIR=...)', text)
        self.assertNotIn('TC_X', text)

    def test_nothing_depends_and_it_never_deletes(self):
        d, gone = self.tree()
        Path(d, 'tc.conf').write_text(f'TC_WORK={d}/w\n')
        before = sorted(str(p) for p in Path(d).rglob('*'))
        self.assertEqual(self.dc.check([gone], [d], proc=os.path.join(d, 'noproc')), [])
        args = ['--config', os.path.join(d, 'none.env'), '--root', d, gone]
        with mock.patch.object(self.dc, 'processes', return_value=[]):
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(self.dc.main(args), 0, out.getvalue())
            Path(d, 'tc.conf').write_text(f'TC_OLD_VERSION_DIR={gone}\n')
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(self.dc.main(args), 1)
        self.assertIn('do not delete it yet', out.getvalue())
        self.assertEqual(sorted(str(p) for p in Path(d).rglob('*')), before)

    def test_a_process_or_mount_inside_it_counts(self):
        d, gone = self.tree()
        proc = os.path.join(d, 'proc')
        os.makedirs(os.path.join(proc, '42', 'fd'))
        os.makedirs(os.path.join(proc, 'self'))
        Path(proc, '42', 'comm').write_text('qemu\n')
        os.symlink(os.path.join(gone, 'test', 'v1', 'stick.img'), os.path.join(proc, '42', 'fd', '7'))
        os.symlink('/', os.path.join(proc, '42', 'root'))
        Path(proc, 'self', 'mounts').write_text(f'tmpfs {gone}/test/v1 tmpfs rw 0 0\n')
        found = self.dc.processes([gone], proc)
        self.assertEqual([k for k, _ in found], ['process', 'mount'])
        self.assertIn('pid 42 (qemu): open file', found[0][1])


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

    def test_highlight_bands(self):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            self.skipTest('Pillow')
        im = Image.new('L', (400, 120), 0)
        ImageDraw.Draw(im).rectangle((40, 50, 360, 68), fill=170)     # GRUB's light bar, 19 rows
        ImageDraw.Draw(im).rectangle((40, 90, 60, 100), fill=200)     # a small light spot: not a line
        self.assertEqual(self.tcpc.highlight_bands(im), [(50, 69)])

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
        ta.apply.side_effect = lambda raw, addon, serial=True: calls.append(('apply', raw, addon, serial)) or 1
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
        self.assertEqual(calls, [('apply', '/w/disks/a.img', b'x', True)])
        ta, calls = self.fake_ta({'TC_EFI': (1048576, 1)}, entries=['tc-a.conf'])
        self.tcpc.addon_disk('/w/disks/a.img', 'on', b'x', ta, serial=False)
        self.assertEqual(calls, [('apply', '/w/disks/a.img', b'x', False)])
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
    def test_serial_console_only_where_the_addon_goes_and_never_for_hp(self):
        """28 December 2026: the release options have no serial console; the add-on brings it to the lines it goes
        into, for the cases that read the serial log; an hp case keeps the release's own options."""
        entry = '# thinclient-sdboot\ntitle x\nlinux /vmlinuz\ninitrd /initrd.img\noptions boot=live quiet\n'
        img = self.disk_with_entries('TC_EFI', 'ef00', entry)
        esp = self.ta.Esp(img)
        self.tcpc.addon_disk(img, 'on', b'ADDON', self.ta)
        self.assertIn(f'options boot=live quiet {self.ta.TEST_SERIAL}\n', esp.read('loader/entries/a.conf').decode())
        self.tcpc.addon_disk(img, 'off', b'ADDON', self.ta)
        self.assertEqual(esp.read('loader/entries/a.conf').decode(), entry)
        self.tcpc.addon_disk(img, 'on', b'ADDON', self.ta)            # as tc-round.sh build leaves the test stick
        self.tcpc.addon_disk(img, 'on', b'ADDON', self.ta, serial=False)   # then an hp case: the serial console goes
        text = esp.read('loader/entries/a.conf').decode()
        self.assertIn(f'initrd /{self.ta.ESP_PATH}', text)
        self.assertIn('options boot=live quiet\n', text)
        self.assertNotIn('console=', text)
        out = io.StringIO()
        with mock.patch.object(self.tcpc, 'addon_disk', return_value='on') as disk, \
                mock.patch('os.path.exists', return_value=True), \
                mock.patch('builtins.open', mock.mock_open(read_data=b'ADDON')), redirect_stdout(out):
            self.tcpc.inner_addon({'addon': 'on', 'profile': 'hp'}, [('stick', '/w/disks/s.qcow2')])
            self.tcpc.inner_addon({'addon': 'on', 'profile': ''}, [('stick', '/w/disks/s.qcow2')])
        self.assertEqual([c.kwargs['serial'] for c in disk.call_args_list], [False, True])
        self.assertIn('no serial console', out.getvalue())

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
        # the add-on first (23 December 2026, the seal's PCR 9), the serial console on the options (28 December 2026)
        self.assertIn(f'initrd /{self.ta.ESP_PATH}\ninitrd /live/initrd.img\noptions tc_route=desktop tc_loader=sdboot '
                      f'{self.ta.TEST_SERIAL}\n', data.read('loader/entries/a.conf').decode())
        self.assertEqual(self.tcpc.addon_disk(img, 'off', b'ADDON', self.ta),
                         'off (next to another system: 0 systemd-boot lines on TC_DATA still load it)')
        self.assertEqual(data.read('loader/entries/a.conf').decode(), entry)
        self.assertIsNone(data.read(self.ta.ESP_PATH))

    def test_a_version_without_the_addon(self):
        out = io.StringIO()
        with mock.patch('os.path.exists', return_value=False), redirect_stdout(out):
            self.tcpc.inner_addon({'addon': 'on'}, [('stick', '/w/disks/s.qcow2')])
        self.assertIn('none in this version folder', out.getvalue())



@unittest.skipUnless(HAVE_FCNTL, 'the harness runs on Linux')
class OffByItselfTest(unittest.TestCase):
    """29 December 2026 (NEG1, then the review): a PC that switches itself off (the image check's refusal ends in a
    power-off) ends a screen wait; how it ended is QEMU's own SHUTDOWN event, never only a missing process."""

    def pc(self, tmp, alive=False, events=None):
        pc = object.__new__(tccases.tcpc.PC)
        pc.name, pc.factor, pc.gone, pc.last_screen = 'p', 1.0, False, 'The system in slot A was not started'
        pc.work = tmp
        os.makedirs(os.path.join(tmp, 'run'), exist_ok=True)
        os.makedirs(os.path.join(tmp, 'shots'), exist_ok=True)
        if events is not None:
            with open(os.path.join(tmp, 'run', 'p.events'), 'w', encoding='utf-8') as handle:
                handle.write(events)
        pc.path = lambda *parts: os.path.join(tmp, *parts)
        pc.hmp = mock.Mock(side_effect=FileNotFoundError(2, 'No such file or directory'))
        pc.note = mock.Mock()
        pc.alive = mock.Mock(return_value=alive)
        return pc

    GUEST = '{"event": "SHUTDOWN", "data": {"guest": true, "reason": "guest-shutdown"}}\n'

    def test_a_screen_wait_ends_when_the_pc_switched_itself_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            pc = self.pc(tmp, events=self.GUEST)
            self.assertIsNone(pc.wait_screen_any(['Set up this'], 600, 'start2', every=0.01))
            self.assertTrue(pc.gone)
            self.assertTrue(pc.switched_off())
            self.assertEqual(pc.last_screen, 'The system in slot A was not started')   # the last reading is kept
            self.assertFalse(pc.wait_screen('Set up this', 600, 'start2', every=0.01))
            self.assertEqual(pc.hmp.call_count, 2)   # one try each: no waiting to the deadline
            self.assertIn('switched itself off', pc.note.call_args_list[0][0][0])
            self.assertEqual(pc.note.call_count, 1)   # said once

    def test_ended_without_its_shutdown_event_is_not_switched_off(self):
        for events in (None, '{"event": "SHUTDOWN", "data": {"guest": false, "reason": "host-qmp-quit"}}\n'):
            with self.subTest(events=events), tempfile.TemporaryDirectory() as tmp:
                pc = self.pc(tmp, events=events)
                self.assertIsNone(pc.wait_screen_any(['Set up this'], 600, 's', every=0.01))
                self.assertTrue(pc.gone)
                self.assertFalse(pc.switched_off())
                self.assertIn('ended without switching off', pc.note.call_args_list[0][0][0])

    def test_another_error_while_qemu_runs_is_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            pc = self.pc(tmp, alive=True)
            pc.hmp = mock.Mock(side_effect=TimeoutError('timed out'))   # a loaded machine
            with self.assertRaises(OSError):
                pc.wait_screen_any(['Set up this'], 600, 's', every=0.01)
            self.assertFalse(pc.gone)

    def test_a_screen_check_without_a_picture_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            pc = self.pc(tmp, events=self.GUEST)
            ok, report = pc.screen_check('started', [], ['Started from: USB stick'])   # texts that must not show
            self.assertFalse(ok)
            self.assertIn('no picture', report)

    def later_result(self, events):
        """The case "later" itself, with a PC that refuses from start 2 on and then ends as events say."""
        with tempfile.TemporaryDirectory() as tmp:
            open(os.path.join(tmp, tccases.tcpc.NOLIST_STICK), 'w').close()
            run = mock.Mock(version_dir=tmp, addon=False)
            pc = self.pc(tmp, events=events)
            state = {'n': 0}

            def start():
                state['n'] += 1
                pc.gone = False

            def wait_any(texts, deadline, label, every=3.0):
                if state['n'] == 1:
                    return texts[0]
                pc.gone = True
                return None
            pc.start, pc.wait_screen_any = start, wait_any
            pc.say, pc.off, pc.power_key = mock.Mock(), mock.Mock(), mock.Mock(return_value=True)
            pc.boot_lines = mock.Mock(return_value={})
            with mock.patch.object(tccases, '_pc', return_value=pc), \
                    mock.patch.object(tccases, 'line_problems', return_value=[]), \
                    mock.patch.object(tccases, 'later_rewritten', return_value=[]), \
                    mock.patch.object(tccases, 'LATER_GOOD_WAIT', 0):
                tccases.later(run, 'later')
            return run.result.call_args[0]

    def test_the_later_case_reports_how_and_what_it_last_read(self):
        case, status, detail = self.later_result(self.GUEST)
        self.assertEqual((case, status), ('later', tclib.FAIL))
        self.assertIn('start 2: no "Set up this Universal Client": the PC switched itself off (last screen read: '
                      'The system in slot A was not started)', detail)
        case, status, detail = self.later_result(None)
        self.assertIn('the PC ended without switching off (no SHUTDOWN event)', detail)

    def off_case(self, case, events):
        """addon-off or later-addon itself, with a PC that shows what is waited for and is gone afterwards."""
        with tempfile.TemporaryDirectory() as tmp:
            run = mock.Mock(version_dir=tmp, addon=True)
            pc = self.pc(tmp, events=events)
            pc.addon_report = 'test add-on: off'
            pc.start, pc.say, pc.off, pc.power_key = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock(return_value=True)
            pc.wait_screen_any = lambda texts, deadline, label, every=3.0: texts[0]
            pc.boot_lines = mock.Mock(return_value={})
            with mock.patch.object(tccases, '_pc', return_value=pc), \
                    mock.patch.object(tccases, 'line_problems', return_value=[]), \
                    mock.patch.object(tccases, 'later_rewritten', return_value=[]), \
                    mock.patch.object(tccases, 'LATER_GOOD_WAIT', 0), \
                    mock.patch.object(tccases.tcpc, 'END_EVENT_WAIT', 0.2):
                (tccases.addon_off if case == 'addon-off' else tccases.later)(run, case)
            return run.result.call_args[0]

    def test_the_off_cases_pass_only_with_the_shutdown_event(self):
        _, status, detail = self.off_case('addon-off', self.GUEST)
        self.assertEqual(status, tclib.PASS, detail)
        self.assertIn('off by itself after', detail)
        _, status, detail = self.off_case('addon-off', None)
        self.assertEqual(status, tclib.FAIL)
        self.assertIn('the PC ended without switching off (no SHUTDOWN event)', detail)
        _, status, detail = self.off_case('later-addon', self.GUEST)
        self.assertEqual(status, tclib.PASS, detail)
        self.assertIn('start 2: ', detail)
        self.assertIn(', off by itself after', detail)
        _, status, detail = self.off_case('later-addon', '{"event": "SHUTDOWN", "data": {"guest": false, '
                                                         '"reason": "host-signal"}}\n')
        self.assertEqual(status, tclib.FAIL)
        self.assertIn('start 2: the PC ended without switching off (host-signal)', detail)

    def test_the_off_cases_need_the_shutdown_event(self):
        tcpc_src = (TESTING / 'tcpc.py').read_text(encoding='utf-8')
        self.assertIn("'-qmp', f'unix:/w/run/{run}.qmpev,server=on,wait=off'", tcpc_src)
        self.assertIn("'inner', 'qmplog', run]", tcpc_src)

    def test_the_event_logger_writes_qemus_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'run'))
            sock_path = os.path.join(tmp, 'run', 'x.qmpev')
            server = __import__('socket').socket(__import__('socket').AF_UNIX)
            server.bind(sock_path)
            server.listen(1)

            def qemu():
                conn, _ = server.accept()
                conn.sendall(b'{"QMP": {"version": {}}}\n')
                conn.recv(1024)   # qmp_capabilities
                conn.sendall(b'{"return": {}}\n' + self.GUEST.encode())
                conn.close()
            t = threading.Thread(target=qemu)
            t.start()
            tccases.tcpc.inner_qmplog('x', folder=os.path.join(tmp, 'run'))
            t.join(5)
            server.close()
            with open(os.path.join(tmp, 'run', 'x.events'), encoding='utf-8') as handle:
                self.assertEqual(handle.read(), self.GUEST)

if __name__ == '__main__':
    unittest.main()
