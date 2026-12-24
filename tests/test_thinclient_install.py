"""P218 (owner, 10 December 2026): one download, the stick. The stick carries the install bundle on a TC_INSTALL drive
that Windows and Linux see; an update refreshes that drive; the stick's own menu installs the thin client on a PC or
removes it; the installed PC's menu lists every system the PC has."""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
SBIN = MODULE / 'rootfs/usr/local/sbin'
UNITS = MODULE / 'rootfs/etc/systemd/system'
sys.path.insert(0, str(MODULE))
import stick_manifest  # noqa: E402
import thinclient as tc  # noqa: E402

sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import tcsettings  # noqa: E402


def load(name, cmdline_text):
    sys.dont_write_bytecode = True   # never a compiled copy in the folder that is copied into the image
    folder = Path(tempfile.mkdtemp())
    cmd = folder / 'cmdline'
    cmd.write_text(cmdline_text, encoding='utf-8')
    os.environ['THINCLIENT_CMDLINE'] = str(cmd)
    loader = importlib.machinery.SourceFileLoader(name.replace('-', '_'), str(SBIN / name))
    spec = importlib.util.spec_from_loader(name.replace('-', '_'), loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def code(text):
    return '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('#'))


def make_tar(members, extra=None):
    blob = io.BytesIO()
    with tarfile.open(fileobj=blob, mode='w', format=tarfile.USTAR_FORMAT) as archive:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        if extra:
            archive.addfile(extra)
    return blob.getvalue()


class TheStickImage(unittest.TestCase):
    def setUp(self):
        self.stick = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')

    def test_partition_6_is_the_install_drive_read_only_for_windows(self):
        self.assertIn('-n "6:0:+${install_mb}M" -t 6:0700 -c 6:TC_INSTALL -A 6:set:60', self.stick)
        self.assertIn('mkfs.vfat -F 32 -n TC_INSTALL "$work/p6.img"', self.stick)
        self.assertIn('mcopy -s -i "$work/p6.img" "$work/install/"* ::/', self.stick)
        self.assertIn('put 6', self.stick)
        # after the vault: the five partitions before it keep their places
        self.assertLess(self.stick.index('-c 5:TC_VAULT'), self.stick.index('-c 6:TC_INSTALL'))

    def test_the_bundle_is_built_inside_the_stick_build_and_sized_from_it(self):
        self.assertIn('"$here/build_desktop.sh" --out "$out" --version "$version" --menu-seconds "$seconds" '
                      '--dest "$work/install"', self.stick)
        self.assertIn('bundle_mb=$(du -sm "$work/install" | cut -f1)', self.stick)
        self.assertIn('install_mb=$(( (bundle_mb * 5 / 4 + 64 + 63) / 64 * 64 ))', self.stick)
        self.assertIn('--install-mb: 256 to 4096', self.stick)
        self.assertIn('total=$((1 + efi_mb + 2 * slot_mb + data_mb + vault_mb + install_mb + 2))', self.stick)

    def test_install_tar_is_the_bundle_without_its_system_files_and_the_same_at_every_build(self):
        self.assertIn('find . -path ./live -prune -o -type f -print', self.stick)
        self.assertIn('tar --format=ustar --owner=0 --group=0 --numeric-owner --mtime=@315532800', self.stick)
        self.assertIn('cp "$src/install.tar" "$work/a/install.tar"', self.stick, 'slot A carries its own install files')

    def test_nothing_of_the_sticks_identity_goes_on_the_install_drive(self):
        part6 = self.stick[self.stick.index('# 6: the install drive'):]
        for word in ('authkey', 'wifi', '"$work/d"', 'TC_VAULT'):
            self.assertNotIn(word, part6)
        bundle = (MODULE / 'build_desktop.sh').read_text(encoding='utf-8')
        self.assertNotIn('authkey', bundle)

    def test_the_container_passes_the_new_options_and_the_separate_download_is_gone(self):
        text = (MODULE / 'stick_in_container.sh').read_text(encoding='utf-8')
        self.assertIn('--slot-mb|--wifi-name|--menu-seconds|--install-mb) rest+=("$1" "$2")', text)
        self.assertFalse((MODULE / 'desktop_in_container.sh').exists())
        desktop = (MODULE / 'build_desktop.sh').read_text(encoding='utf-8')
        self.assertIn('--dest) dest=$2', desktop)
        self.assertIn('dest=${dest:-$src/desktop}', desktop)

    def test_the_update_list_names_the_install_bundle_apart_from_the_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'v2'
            folder.mkdir()
            for name in stick_manifest.FILES:
                (folder / name).write_bytes(b'x' * 10)
            self.assertNotIn('install', stick_manifest.manifest(tmp, 'v2'), 'an older build has no bundle')
            (folder / 'install.tar').write_bytes(b't' * 30)
            info = stick_manifest.manifest(tmp, 'v2')
        self.assertEqual(set(info['files']), set(stick_manifest.FILES), 'images before P218 still accept the list')
        self.assertEqual(info['install'], {'name': 'install.tar', 'size': 30,
                                           'sha256': hashlib.sha256(b't' * 30).hexdigest()})


class TheStickMenu(unittest.TestCase):
    def setUp(self):
        self.cfg = (MODULE / 'templates/stick-grub.cfg').read_text(encoding='utf-8')

    # P313 (owner, 20 December 2026): a stick's GRUB shows no screen (the thin client's own "Press Space for the start
    # menu"); the PC's own disk on an old BIOS PC shows the whole list. Replaces P296's one line and Space submenu.
    def stick_part(self):
        return self.code()[self.code().index('if [ "$tc_case" != disk ]; then\n  set timeout=0'):
                           self.code().index('\nelse\n  if [ -n "$menu_wait" ]')]

    def disk_part(self):
        return self.code()[self.code().index('\nelse\n  if [ -n "$menu_wait" ]'):]

    def code(self):
        return '\n'.join(line for line in self.cfg.splitlines() if not line.lstrip().startswith('#'))

    def test_a_stick_starts_at_once_with_its_wait_on_the_line(self):
        self.assertIn('set default=0', self.cfg)
        self.assertEqual(self.stick_part(), 'if [ "$tc_case" != disk ]; then\n  set timeout=0\n  tc_thinclient')
        self.assertIn('if [ -n "$stick_wait" ]; then set tckeywait="tc_keywait=$stick_wait"; '
                      'else set tckeywait="tc_keywait=3"; fi', self.code())
        self.assertNotIn('submenu', self.code())

    def test_the_pcs_own_disk_shows_the_whole_list(self):
        disk = self.disk_part()
        self.assertEqual(re.findall(r'^ *menuentry "([^"]+)"', disk, re.M),
                         ['$tcback', 'Windows', 'Reset this thin client', 'Make a new stick'])
        self.assertIn('  tc_thinclient\n', disk, 'the thin client first: the default line')
        self.assertIn('if [ -n "$menu_wait" ]; then set timeout=$menu_wait; else set timeout=5; fi\n'
                      '  if [ "$timeout" = 0 ]; then set timeout_style=hidden; else set timeout_style=menu; fi', disk)
        self.assertIn('if [ -n "$tcshort" ]; then set tctitle="Thin client ($tcshort)"; else set tctitle="Thin client"; '
                      'fi', disk)
        self.assertIn('set tckeywait=tc_list=1', disk)
        self.assertIn("regexp --set=1:tcwin '^(hd1),' \"$tcwinpart\"", disk, 'Windows only when found')
        for mode in ('reset', 'makestick'):
            self.assertIn(f'tc_mode={mode} tc_check=$slot systemd.unit=thinclient-install.target vt.global_cursor_default=1; then', disk)
        for tool in disk.split('menuentry "Reset this thin client"')[1:]:
            self.assertNotIn('tc_slot=', tool)
        self.assertNotIn('tc_menu=1', disk)

    def test_no_install_or_remove_line(self):
        code = self.cfg.split('\nset timeout_style')[1]
        for old in ('tc_mode=install', 'tc_mode=remove', 'tc_mode=erase', 'tc_mode=check',
                    'Remove the thin client from this PC', 'tcinst', "This PC's own system"):
            self.assertNotIn(old, code)


class InstallMode(unittest.TestCase):
    def test_only_the_install_program_runs(self):
        target = (UNITS / 'thinclient-install.target').read_text(encoding='utf-8')
        self.assertIn('Requires=basic.target', target)
        self.assertIn('Wants=thinclient-install.service', target)
        self.assertNotIn('multi-user', code(target))
        service = (UNITS / 'thinclient-install.service').read_text(encoding='utf-8')
        self.assertIn('ConditionKernelCommandLine=|tc_mode=install', service)
        self.assertIn('ConditionKernelCommandLine=|tc_mode=remove', service)
        self.assertIn('ConditionKernelCommandLine=|tc_mode=makestick', service)
        self.assertIn('TTYPath=/dev/tty1', service)

    def test_the_vault_and_the_private_network_never_start_in_install_mode(self):
        for unit in ('thinclient-vault.service', 'thinclient-tailscaled.service', 'thinclient-tailnet.service',
                     'thinclient-support-report.service', 'thinclient-vnc.service'):
            text = (UNITS / unit).read_text(encoding='utf-8')
            self.assertIn('ConditionKernelCommandLine=!tc_mode=install', text, unit)
            self.assertIn('ConditionKernelCommandLine=!tc_mode=remove', text, unit)
            self.assertIn('ConditionKernelCommandLine=!tc_mode=makestick', text, unit)

    def test_no_timer_of_ours_runs_in_install_mode(self):
        """timers.target comes with basic.target, so a timer starts in install mode unless it says otherwise; the
        printers' timer brought the network up there (virtual PC, 11 December 2026)."""
        timers = sorted(UNITS.glob('thinclient-*.timer'))
        self.assertGreater(len(timers), 3)
        for path in timers:
            text = path.read_text(encoding='utf-8')
            skipped = ('ConditionKernelCommandLine=!tc_mode=install' in text
                       and 'ConditionKernelCommandLine=!tc_mode=remove' in text
                       and 'ConditionKernelCommandLine=!tc_mode=makestick' in text) or \
                'ConditionKernelCommandLine=tc_slot' in text   # the install mode starts without tc_slot
            self.assertTrue(skipped, path.name)

    def test_the_image_carries_the_program_and_its_tools(self):
        custom = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('"$root/usr/local/sbin/thinclient-install" "$root/usr/local/sbin/thinclient-make-stick"', custom)
        self.assertIn('in_root systemctl enable thinclient-stick-install.timer', custom)
        for package in ('gdisk', 'efibootmgr', 'dosfstools'):
            self.assertIn(package, tc.CORE_PACKAGES)

    def setUp(self):
        self.mod = load('thinclient-install', 'boot=live quiet tc_mode=install systemd.unit=thinclient-install.target\n')

    @staticmethod
    def disk(path='/dev/sda', size=256 * 10 ** 9, pttype='gpt', parts=(), fstype=None, model='SSD'):
        return {'path': path, 'type': 'disk', 'size': size, 'pttype': pttype, 'fstype': fstype, 'model': model,
                'ro': False, 'children': [dict(p) for p in parts]}

    ESP = {'path': '/dev/sda1', 'parttype': 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b', 'fstype': 'vfat'}
    NTFS = {'path': '/dev/sda3', 'parttype': 'ebd0a0a2-b9e5-4433-87c0-68b6b72699c7', 'fstype': 'ntfs'}

    def test_the_mode_comes_from_the_kernel_command_line(self):
        self.assertEqual(self.mod.mode(), 'install')
        other = load('thinclient-install', 'boot=live tc_slot=A quiet\n')
        self.assertEqual(other.mode(), '')

    def test_a_blank_disk_gets_the_whole_layout(self):
        kind, words = self.mod.classify(self.disk(pttype=None), 0, False)
        self.assertEqual(kind, 'blank')
        self.assertIn('a new GPT, an EFI partition', words)
        self.assertEqual(self.mod.classify(self.disk(pttype=None, size=2 * 10 ** 9), 0, False)[0], 'small')

    def test_unallocated_space_next_to_an_efi_partition_is_used(self):
        disk = self.disk(parts=[self.ESP, self.NTFS])
        self.assertEqual(self.mod.classify(disk, 4000, False)[0], 'free')
        kind, words = self.mod.classify(disk, 100, False)
        self.assertEqual(kind, 'no-room')
        self.assertIn('install.cmd', words, 'told to run the installer inside its own system')
        self.assertIn('nothing is shrunk', words)

    # P296 (owner, 19 December 2026): the disk by its model and size, what it holds in a bracket, the agreed plan line;
    # no device path or partition label on the screen (they go to the log).
    def test_the_disk_line_says_model_size_and_what_it_holds(self):
        nvme = self.disk(path='/dev/nvme0n1', size=43 * 10 ** 9, model='QEMU NVMe Ctrl',
                         parts=[dict(self.ESP, path='/dev/nvme0n1p1'), dict(self.NTFS, path='/dev/nvme0n1p3')])
        self.assertEqual(self.mod.describe(nvme), 'QEMU NVMe Ctrl, 43 GB')
        win = {'kind': 'windows', 'disk': {'path': '/dev/nvme0n1'}}
        lin = {'kind': 'linux', 'disk': {'path': '/dev/nvme0n1'}}
        other_disk = {'kind': 'linux', 'disk': {'path': '/dev/sdb'}}
        self.assertEqual(self.mod.holds(nvme, [win, other_disk], 'free'), ' (has Windows)')
        self.assertEqual(self.mod.holds(nvme, [lin], 'free'), ' (has Linux)')
        self.assertEqual(self.mod.holds(nvme, [win, lin], 'free'), ' (has Windows and Linux)')
        self.assertEqual(self.mod.holds(self.disk(pttype=None), [], 'blank'), ' (blank)')
        self.assertEqual(self.mod.holds(nvme, [other_disk], 'free'), '', 'data, neither recognised: not agreed yet')
        kind, words = self.mod.classify(nvme, 5000, False)
        self.assertEqual(words, "adds the thin client's data (4096 MB) in the free space and uses the PC's start-up "
                                'partition; nothing else on the disk changes')
        kind, words = self.mod.classify(self.disk(pttype=None), 0, False)
        self.assertNotIn('TC_DATA', words)

    def test_the_install_screen_shows_no_device_path_or_partition_label(self):
        nvme = self.disk(path='/dev/nvme0n1', size=43 * 10 ** 9, model='QEMU NVMe Ctrl',
                         parts=[dict(self.ESP, path='/dev/nvme0n1p1', label='SYSTEM'),
                                dict(self.NTFS, path='/dev/nvme0n1p3', label='Windows')])
        found = [{'kind': 'windows', 'disk': {'path': '/dev/nvme0n1'}}]
        out, logged = io.StringIO(), []
        with mock.patch.object(self.mod, 'find_setups', return_value=[]), \
                mock.patch.object(self.mod, 'candidates', return_value=[nvme]), \
                mock.patch.object(self.mod, 'free_mb', return_value=5000), \
                mock.patch.object(self.mod, 'stick_version', return_value='v2'), \
                mock.patch.object(self.mod, 'other_devices', return_value=[]), \
                mock.patch.object(self.mod.tcothers, 'find', return_value=found), \
                mock.patch.object(self.mod, 'log', logged.append), \
                mock.patch('builtins.input', side_effect=['1', '']), contextlib.redirect_stdout(out):
            self.assertEqual(self.mod.do_install([], '/dev/sdb', '/b'), 1)
        screen = out.getvalue()
        self.assertIn('  1. QEMU NVMe Ctrl, 43 GB (has Windows)', screen)
        self.assertIn("adds the thin client's data (4096 MB) in the free space and uses the PC's start-up partition", screen)
        self.assertIn('On QEMU NVMe Ctrl, 43 GB:', screen)
        for never in ('/dev/', 'nvme0n1', 'SYSTEM', 'TC_DATA', 'ntfs', 'vfat'):
            self.assertNotIn(never, screen)
        self.assertTrue(any('/dev/nvme0n1p1' in line for line in logged), 'the paths go to the log')

    def test_bitlocker_anywhere_sends_the_person_to_windows(self):
        kind, words = self.mod.classify(self.disk(parts=[self.ESP]), 9000, True)
        self.assertEqual(kind, 'bitlocker')
        self.assertIn('inside Windows', words)
        devices = [self.disk(parts=[self.ESP, dict(self.NTFS, fstype='BitLocker')])]
        self.assertTrue(self.mod.bitlocker(devices))

    def test_other_layouts_are_refused(self):
        self.assertEqual(self.mod.classify(self.disk(pttype='dos', parts=[self.NTFS]), 9000, False)[0], 'not-gpt')
        self.assertEqual(self.mod.classify(self.disk(parts=[self.NTFS]), 9000, False)[0], 'no-esp')
        tc_data = {'path': '/dev/sda5', 'label': 'TC_DATA', 'fstype': 'ext4'}
        self.assertEqual(self.mod.classify(self.disk(parts=[self.ESP, tc_data]), 9000, False)[0], 'installed')
        self.assertEqual(self.mod.classify(dict(self.disk(), ro=True), 9000, False)[0], 'skip')

    def test_never_the_stick_it_runs_from_or_another_thin_client_stick(self):
        mine = self.disk('/dev/sdb', parts=[{'path': '/dev/sdb1', 'partlabel': 'TC_EFI'}])
        other = self.disk('/dev/sdc', parts=[{'path': '/dev/sdc6', 'label': 'TC_INSTALL'}])
        pc = self.disk('/dev/nvme0n1', parts=[self.ESP])
        loop = dict(self.disk('/dev/loop0'), type='loop')
        self.assertEqual(self.mod.candidates([mine, other, pc, loop], '/dev/sdb'), [pc])
        self.assertEqual(self.mod.install_drive([dict(mine, children=[{'path': '/dev/sdb6', 'partlabel': 'TC_INSTALL'}])],
                                                '/dev/sdb'), '/dev/sdb6')

    def test_the_work_is_done_by_the_bundles_own_scripts(self):
        cmd = self.mod.install_command('/b', '/dev/nvme0n1')
        self.assertEqual(cmd[:2], ['bash', os.path.join('/b', 'linux', 'install-thinclient.sh')])
        self.assertIn('--from-stick', cmd)
        self.assertEqual(cmd[cmd.index('--disk') + 1], '/dev/nvme0n1')
        self.assertEqual(self.mod.uninstall_command('/b', '/r.json')[1:],
                         [os.path.join('/b', 'linux', 'uninstall-thinclient.sh'), '--record', '/r.json'])

    def test_a_blank_disk_is_checked_again_before_its_table_is_made(self):
        calls = []

        def fake_run(command, check=True):
            calls.append(command)
            return mock.Mock(stdout='', returncode=0)
        with mock.patch.object(self.mod, 'run', fake_run), \
                mock.patch.object(self.mod, 'block_devices', return_value=[self.disk(parts=[self.NTFS])]):
            with self.assertRaises(RuntimeError):
                self.mod.make_blank_disk_ready('/dev/sda')
        self.assertFalse([c for c in calls if c[0] == 'sgdisk'], 'a disk that is no longer blank is never touched')

    def test_a_confirmation_is_a_typed_word(self):
        with mock.patch('builtins.input', return_value='yes'):
            self.assertFalse(self.mod.confirm('INSTALL'))
        with mock.patch('builtins.input', return_value='INSTALL'):
            self.assertTrue(self.mod.confirm('INSTALL'))

    def test_the_program_never_opens_the_vault_or_the_sticks_data(self):
        text = code((SBIN / 'thinclient-install').read_text(encoding='utf-8'))
        for word in ('cryptsetup', 'by-label/TC_VAULT', 'tailnet', 'wifi-name', 'by-label/TC_DATA', 'vault.img'):
            self.assertNotIn(word, text)


def bash_with_dd():
    """A bash with GNU dd and shred (seek_bytes, count_bytes), as on the thin client; None when this machine has none."""
    import shutil
    import subprocess
    bash = shutil.which('bash')
    if not bash:
        return None
    probe = subprocess.run([bash, '-c', 'dd --version && shred --version'], capture_output=True, text=True)
    return bash if probe.returncode == 0 and 'coreutils' in probe.stdout else None


class RemoveWipesTcData(unittest.TestCase):
    """Remove wipes TC_DATA before deleting it (P218, 11 December 2026: nothing of the thin client stays in the freed
    space). Linux: all of it with zeros up to 8 GB, else each file overwritten and deleted and its first and last 64 MB.
    Windows: inside the volume only, each file overwritten and deleted, then cipher /w over its free space."""

    def setUp(self):
        self.linux = (MODULE / 'linux/uninstall-thinclient.sh').read_text(encoding='utf-8')
        self.windows = (MODULE / 'windows/uninstall-thinclient.ps1').read_text(encoding='utf-8')

    def functions(self):
        start = self.linux.index('# ---- wipe: begin')
        return self.linux[start:self.linux.index('# ---- wipe: end')]

    def run_wipe(self, sectors, first, last, all_mb, edge_mb, files=None):
        import subprocess
        bash = bash_with_dd()
        if not bash:
            self.skipTest('no bash with GNU dd and shred here')
        folder = Path(tempfile.mkdtemp())
        disk = folder / 'disk.img'
        disk.write_bytes(b'\xaa' * sectors * 512)
        mounted = ''
        if files:
            data = folder / 'mounted'
            (data / 'live').mkdir(parents=True)
            for name, content in files.items():
                (data / name).write_bytes(content)
            mounted = data.as_posix()
        script = ("say() { printf '[thin client] %s\\n' \"$*\"; }\nrun() { \"$@\"; }\ndry=0\n" + self.functions()
                  + f'\nwipe_all_mb={all_mb}\nwipe_edge_mb={edge_mb}\n'
                  + f'wipe_partition "$1" {first} {last} 512 "$2"\n')
        done = subprocess.run([bash, '-c', script, 'wipe', disk.as_posix(), mounted], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return disk.read_bytes(), done.stdout, folder

    def test_a_partition_up_to_the_limit_is_zeroed_whole_and_nothing_else(self):
        # A 10 MB disk image, the partition from sector 2048 (1 MB) to the end of MB 7; the limit 8 MB.
        image, out, _ = self.run_wipe(20480, 2048, 16383, all_mb=8, edge_mb=1)
        self.assertEqual(image[:2048 * 512], b'\xaa' * 2048 * 512)
        self.assertEqual(image[2048 * 512:16384 * 512], bytes(14336 * 512))
        self.assertEqual(image[16384 * 512:], b'\xaa' * (20480 - 16384) * 512)
        self.assertIn("Wiped 7 MB of the thin client's data (all of it)", out)

    def test_a_larger_partition_loses_its_files_and_its_first_and_last_part(self):
        # The limit 4 MB, the partition 7 MB: its first and last 1 MB zeroed, the middle left, its files overwritten
        # and deleted.
        image, out, folder = self.run_wipe(20480, 2048, 16383, all_mb=4, edge_mb=1,
                                           files={'vault.img': b'secret' * 1000, 'live/vmlinuz': b'kernel' * 100,
                                                  'wifi-name': b'office'})
        mb = 1048576
        self.assertEqual(image[1 * mb:2 * mb], bytes(mb))
        self.assertEqual(image[7 * mb:8 * mb], bytes(mb))
        self.assertEqual(image[2 * mb:7 * mb], b'\xaa' * 5 * mb)
        self.assertEqual(image[:mb], b'\xaa' * mb)
        self.assertEqual(image[8 * mb:], b'\xaa' * (len(image) - 8 * mb))
        self.assertEqual([p for p in (folder / 'mounted').rglob('*') if p.is_file()], [])
        self.assertIn("Wiped 3 files and 2 MB of the thin client's data (7 MB)", out)

    def test_the_uninstaller_wipes_before_it_deletes_and_at_the_partitions_own_place(self):
        body = self.linux[self.linux.index('# ---- the TC_DATA partition'):]
        self.assertLess(body.index('wipe_partition "$disk" "$first" "$last" "$sector"'), body.index('run sgdisk -d'))
        self.assertIn("s/^Last sector: *", body)
        self.assertIn('has no readable end: not wiped, not removed', body)
        self.assertIn('wipe_all_mb=8192', self.linux)
        self.assertIn('wipe_edge_mb=64', self.linux)
        self.assertIn('shred --iterations=0 --zero --remove=unlink', self.linux)

    def test_windows_wipes_inside_the_volume_only_before_deleting_it(self):
        """Owner's coordinator, 11 December 2026: no raw writes on the disk that holds C:; inside TC_DATA only, in the
        order letter, files, cipher /w, letter removed, delete, C: grown back; a failure stops before the delete."""
        w = self.windows
        for never in ('PhysicalDrive', 'Add-Type', 'CreateFile', 'DllImport', 'SafeFileHandle'):
            self.assertNotIn(never, w)
        steps = [w.index('Add-PartPath $s.disk $at'),
                 w.index('$files = Wipe-Files "$($letter):\\"'),
                 w.index('& cipher.exe "/w:$($letter):\\"'),
                 w.index('Remove-PartPath $s.disk $at'),
                 w.index('Remove-Part $s.disk'),
                 w.index("Say 'Growing C: back'")]
        self.assertEqual(steps, sorted(steps))
        self.assertIn('throw "cipher /w ended with code $($code)', w)
        self.assertIn('Say "Wiped $files files and all the free space of the thin client\'s data ($mb MB in all)"', w)
        # P296 (19 December 2026): a wipe that cannot be done is logged and TC_DATA deleted as it is; only a partition
        # that is not TC_DATA stops the removal before the delete.
        call = w.index('try { Wipe-TcData $part }')
        self.assertLess(w.index("if (\"$_\" -like 'LAYOUT:*') { throw \"$_ TC_DATA is not deleted", call), w.index('Remove-Part $s.disk'))
        self.assertIn("the wipe of TC_DATA did not finish", w)
        # The letter is removed and the partition hidden again even when a step fails.
        finally_block = w[w.index('  } finally {', w.index('function Wipe-TcData')):]
        self.assertLess(finally_block.index('Remove-PartPath'), finally_block.index('\n}\n'))
        self.assertIn('Set-Part $s.disk $at @{ IsHidden = $true }', finally_block[:finally_block.index('\n}\n')])


class LinuxScriptFromTheStick(unittest.TestCase):
    def setUp(self):
        self.install = (MODULE / 'linux/install-thinclient.sh').read_text(encoding='utf-8')
        self.uninstall = (MODULE / 'linux/uninstall-thinclient.sh').read_text(encoding='utf-8')

    def test_from_stick_needs_a_disk_that_is_not_the_stick(self):
        self.assertIn('--from-stick) from_stick=1', self.install)
        self.assertIn("--from-stick needs --disk", self.install)
        self.assertIn('is the stick this runs from', self.install)
        self.assertIn('state_dir=/run/thinclient-install', self.install)

    def test_the_record_is_kept_on_the_pcs_efi_partition_too(self):
        self.assertIn('esp_record_dir=EFI/thinclient-record', self.install)
        self.assertIn('"$esp_mnt/$esp_record_dir/install.json"', self.install)
        self.assertIn('"record_on_esp": "%s"', self.install)

    def test_no_boot_order_service_and_only_the_target_disk_checked_for_tc_data(self):
        self.assertIn('if [ "$from_stick" = 0 ] && command -v systemctl', self.install)
        self.assertIn('lsblk -nro LABEL "$disk"', self.install)

    def test_the_menu_is_the_bundles_and_finds_the_other_systems_itself(self):
        self.assertNotIn('menuentry "Windows"', code(self.install))
        self.assertNotIn("This PC's system (", self.install)
        self.assertIn('cat "$bundle/efi/grub.cfg" > "$menu"', self.install)

    def test_a_failed_setup_from_the_stick_is_undone_with_its_own_record(self):
        self.assertIn('bash "$here/uninstall-thinclient.sh" --record "$state"', self.install)
        self.assertIn('--record) ', self.uninstall)
        tail = self.uninstall[self.uninstall.index('# ---- the copy of the record on the EFI partition'):]
        self.assertIn('run rm -rf "${esp_mnt:?}/$esp_record_dir"', tail)
        self.assertGreater(self.uninstall.index('# ---- the copy of the record on the EFI partition'),
                           self.uninstall.index('run sgdisk -d'), 'the record goes last')

    def test_the_boot_state_is_padded_with_hash_signs(self):
        # The padding once held a NUL byte in the script, so tr did nothing and grub's state was padded with zeros,
        # which leaves save_env no room until the first update rewrote the file.
        raw = (MODULE / 'linux/install-thinclient.sh').read_bytes()
        self.assertNotIn(b'\x00', raw)
        self.assertIn(b"tr '\\0' '#'", raw)


class AlreadyOnThePC(unittest.TestCase):
    """P218 (owner, 11 December 2026): "if i boot pc with this key and if that pc happens to have thinclient already, it
    can compare the two and give a choice if the use wants to upgrade or remove the installed image and bring the
    bootloader back to bootable state" and "when usb.key is run within windows or linux, it gives the same
    functionality". One screen, Installed vs this stick: 1 Upgrade, 2 Remove, 3 Cancel, in all three places."""

    def setUp(self):
        self.mod = load('thinclient-install', 'boot=live quiet tc_mode=remove systemd.unit=thinclient-install.target\n')
        self.linux = (MODULE / 'linux/install-thinclient.sh').read_text(encoding='utf-8')
        self.linux_un = (MODULE / 'linux/uninstall-thinclient.sh').read_text(encoding='utf-8')
        self.win = (MODULE / 'windows/install-thinclient.ps1').read_text(encoding='utf-8')
        self.win_un = (MODULE / 'windows/uninstall-thinclient.ps1').read_text(encoding='utf-8')

    ESP = {'path': '/dev/sda1', 'parttype': 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b', 'fstype': 'vfat'}

    def test_the_same_three_choices_everywhere(self):
        stick = (SBIN / 'thinclient-install').read_text(encoding='utf-8')
        for text in (stick, self.linux, self.win):
            self.assertIn('Upgrade (keeps the PC', text)
            self.assertIn('2. Remove (the PC starts', text)
            self.assertIn('3. Cancel', text)
            self.assertIn('Installed: ', text)
        self.assertIn("This stick: {mine}", stick)
        self.assertIn('This bundle: $version', self.linux)
        self.assertIn('This bundle: $bundleVersion', self.win)
        self.assertIn("-cne 'REMOVE'", self.win, 'Remove is a typed word in Windows too')
        self.assertIn('[ "$word" = REMOVE ]', self.linux, 'and in Linux')

    def test_menu_uuid_reads_only_our_menu(self):
        ours = '# thinclient-desktop menu\nsearch --no-floppy --fs-uuid --set=tcroot 1A2B-3C4D\n'
        self.assertEqual(self.mod.menu_uuid(ours), '1A2B-3C4D')
        self.assertEqual(self.mod.menu_uuid('set default=0\nsearch --fs-uuid --set=tcroot 1A2B-3C4D\n'), '')
        self.assertEqual(self.mod.grubenv('# GRUB Environment Block\nslot=B\nversion_b=v2\n####'),
                         {'slot': 'B', 'version_b': 'v2'})

    def setup_of(self, parts, base, uuid='', on_esp=True, sysfs=None, ntfs=None, tc_text=''):
        sysfs = sysfs or {}

        class Look:
            def __init__(self, path, fstype=None):
                self.path = path

            def __enter__(self):
                return '/look' + self.path

            def __exit__(self, *exc):
                return False

        def read_text(path):
            return tc_text if path.endswith('grubenv') else ''

        def read_json(path):
            if not ntfs or 'ProgramData' not in path:
                return {}
            return next((dict(v) for k, v in ntfs.items() if '/' + k in path.replace('\\', '/')), {})
        disk = {'path': '/dev/sda', 'type': 'disk', 'pttype': 'gpt', 'children': parts}
        with mock.patch.object(self.mod, 'Mounted', Look), mock.patch.object(self.mod, 'read_text', read_text), \
                mock.patch.object(self.mod, 'read_json', read_json), \
                mock.patch.object(self.mod, 'sysfs', lambda p, n: sysfs.get((os.path.basename(p), n))), \
                mock.patch.object(self.mod, 'run', return_value=mock.Mock(stdout='512\n', returncode=0)):
            return self.mod.describe_setup(disk, self.ESP, parts, base, uuid, on_esp)

    def test_a_windows_setup_without_a_copy_is_found_by_its_menu_and_windows_record(self):
        tc_data = {'path': '/dev/sda5', 'label': 'TC_DATA', 'fstype': 'vfat', 'uuid': '1A2B-3C4D', 'size': 2 ** 31}
        ntfs = {'path': '/dev/sda3', 'fstype': 'ntfs'}
        found = self.setup_of([self.ESP, ntfs, tc_data], {}, uuid='1A2B-3C4D', on_esp=False,
                              sysfs={('sda5', 'start'): 4096, ('sda5', 'partition'): 5},
                              ntfs={'sda3': {'version': '20261210-9fc05e7', 'disk': 0, 'entry': '{guid}',
                                             'partition_offset': 2097152, 'c_size_before': 9}},
                              tc_text='# GRUB Environment Block\nslot=B\nversion_a=old\nversion_b=20261211-ff38dbf\n')
        rec = found['record']
        self.assertEqual(found['origin'], 'windows')
        self.assertEqual(found['version'], '20261211-ff38dbf', "the version TC_DATA's boot state runs")
        self.assertEqual((rec['partition_number'], rec['partition_start'], rec['disk']), ('5', '4096', '/dev/sda'))
        self.assertEqual(rec['entry'], '', "Windows' entry names are not firmware numbers: found by the loader")
        self.assertEqual(rec['windows_ntfs'], '/dev/sda3')
        self.assertEqual(rec['record_on_esp'], '')
        self.assertTrue(all(isinstance(v, str) for v in rec.values()), 'the scripts read text values only')

    def test_a_stick_setup_keeps_its_firmware_entry_and_the_disk_is_the_one_seen_now(self):
        tc_data = {'path': '/dev/nvme0n1p4', 'label': 'TC_DATA', 'fstype': 'ext4', 'uuid': 'u-1', 'size': 2 ** 32}
        found = self.setup_of([self.ESP, tc_data], {'origin': 'stick', 'disk': '/dev/sdz', 'entry': '0003',
                                                    'boot_order_before': '0001', 'data_uuid': 'U-1', 'version': 'v1'},
                              sysfs={('nvme0n1p4', 'start'): 8192, ('nvme0n1p4', 'partition'): 4})
        rec = found['record']
        self.assertEqual((rec['disk'], rec['entry'], rec['boot_order_before']), ('/dev/sda', '0003', '0001'))
        self.assertEqual(rec['record_on_esp'], 'yes')
        self.assertEqual(found['version'], 'v1')

    def test_a_record_from_before_origins_on_the_efi_partition_is_the_sticks(self):
        # Found in the virtual PC, 11 December 2026: a setup made by an earlier stick showed as "set up inside Linux".
        tc_data = {'path': '/dev/sda2', 'label': 'TC_DATA', 'fstype': 'ext4', 'uuid': 'u-2', 'size': 2 ** 31}
        found = self.setup_of([self.ESP, tc_data], {'stage': 'done', 'disk': '/dev/sda', 'partition_number': '2',
                                                    'partition_start': '1050624', 'entry': '0004',
                                                    'record_on_esp': 'yes', 'version': 'v0'},
                              sysfs={('sda2', 'start'): 1050624, ('sda2', 'partition'): 2})
        self.assertEqual(found['origin'], 'stick')
        self.assertEqual(found['record']['entry'], '0004')

    def test_bitlocker_or_no_tc_data_changes_nothing_from_the_stick(self):
        for found in ({'disk': {'path': '/dev/sda'}, 'version': 'v1', 'origin': 'windows', 'bitlocker': True,
                       'part': {}, 'record': {'stage': 'done'}},
                      {'disk': {'path': '/dev/sda'}, 'version': 'v1', 'origin': 'linux', 'bitlocker': False,
                       'part': None, 'record': {'stage': 'done'}}):
            with mock.patch.object(self.mod, 'stick_version', return_value='v2'), \
                    mock.patch.object(self.mod, 'describe', return_value='disk'), \
                    mock.patch('builtins.input', return_value='1'), mock.patch.object(self.mod.subprocess, 'run') as ran:
                self.assertEqual(self.mod.choose(found, '/b'), 1)
            ran.assert_not_called()

    def choose(self, answers, version='v1', stage='done'):
        found = {'disk': {'path': '/dev/sda'}, 'version': version, 'origin': 'stick', 'bitlocker': False,
                 'part': {'path': '/dev/sda4'}, 'record': {'stage': stage, 'disk': '/dev/sda', 'version': version}}
        run_dir = tempfile.mkdtemp()
        with mock.patch.object(self.mod, 'stick_version', return_value='v2'), \
                mock.patch.object(self.mod, 'describe', return_value='disk'), \
                mock.patch.object(self.mod, 'RUN', run_dir), \
                mock.patch('builtins.input', side_effect=answers), \
                mock.patch.object(self.mod.subprocess, 'run', return_value=mock.Mock(returncode=0)) as ran:
            code_ = self.mod.choose(found, '/b')
        return code_, ran, run_dir

    def test_upgrade_runs_the_bundles_script_with_the_record_it_found(self):
        code_, ran, run_dir = self.choose(['1'])
        self.assertEqual(code_, 0)
        command = ran.call_args[0][0]
        self.assertEqual(command, ['bash', os.path.join('/b', 'linux', 'install-thinclient.sh'), '--from-stick',
                                   '--disk', '/dev/sda', '--upgrade', '--record', os.path.join(run_dir, 'install.json')])
        saved = Path(run_dir, 'install.json').read_text(encoding='utf-8')
        self.assertIn('"stage": "done"', saved, 'one "key": "value" per line, as the scripts read it')

    def test_remove_asks_for_the_typed_word(self):
        code_, ran, _ = self.choose(['2', 'yes'])
        self.assertEqual(code_, 1)
        ran.assert_not_called()
        code_, ran, run_dir = self.choose(['2', 'REMOVE'])
        self.assertEqual(ran.call_args[0][0][1:], [os.path.join('/b', 'linux', 'uninstall-thinclient.sh'), '--record',
                                                  os.path.join(run_dir, 'install.json')])

    def test_cancel_or_same_version_changes_nothing(self):
        for answers, kwargs in ((['3'], {}), ([''], {}), (['1'], {'version': 'v2'}), (['2'], {'stage': 'efi'}),
                                ([''], {'stage': 'partition'}), (['3'], {'stage': 'started'})):
            code_, ran, _ = self.choose(answers, **kwargs)
            self.assertEqual(code_, 1, answers)
            ran.assert_not_called()

    def test_a_part_way_setup_offers_only_remove_or_cancel(self):
        # P296 (owner, 18 December 2026): the agreed text, 1 Remove or 2 Cancel, never Upgrade; Remove runs the
        # uninstaller at once with the record it found.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code_, ran, run_dir = self.choose(['1'], stage='partition')
        self.assertEqual(code_, 0)
        self.assertEqual(ran.call_args[0][0][1:], [os.path.join('/b', 'linux', 'uninstall-thinclient.sh'), '--record',
                                                  os.path.join(run_dir, 'install.json')])
        self.assertIn('"stage": "partition"', Path(run_dir, 'install.json').read_text(encoding='utf-8'))
        lines = [line for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(lines, ["The thin client's setup on this PC stopped part-way. It has to be removed before it "
                                 "can be set up again.",
                                 '  1. Remove (the PC starts its own system as before)',
                                 '  2. Cancel'])
        self.assertNotIn('Upgrade', out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code_, ran, _ = self.choose(['2'], stage='efi')
        self.assertEqual(code_, 1)
        ran.assert_not_called()
        self.assertTrue(out.getvalue().rstrip().endswith('Stopped. Nothing was changed.'))

    def test_both_menu_lines_offer_a_found_setup(self):
        found = {'disk': {'path': '/dev/sda'}, 'version': 'v1', 'origin': 'stick', 'bitlocker': False,
                 'part': {'path': '/dev/sda4'}, 'record': {'stage': 'done'}}
        with mock.patch.object(self.mod, 'find_setups', return_value=[found]), \
                mock.patch.object(self.mod, 'stick_version', return_value='v2'), \
                mock.patch.object(self.mod, 'describe', return_value='disk'), \
                mock.patch.object(self.mod, 'candidates', return_value=[found['disk']]), \
                mock.patch('builtins.input', return_value='1'), \
                mock.patch.object(self.mod, 'choose', return_value=0) as chosen, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.do_install([], '/dev/sdb', '/b'), 0)
        self.assertEqual(chosen.call_count, 1)

    def run_remove(self, setups, others, answers=('REMOVE',)):
        """The stick's "Remove the thin client from this PC" (the P274 update): (exit, what was shown, uninstaller run)."""
        out = io.StringIO()
        answers = list(answers)
        with mock.patch.object(self.mod, 'find_setups', return_value=setups), \
                mock.patch.object(self.mod, 'other_devices', return_value=[]), \
                mock.patch.object(self.mod.tcothers, 'find', return_value=others), \
                mock.patch.object(self.mod, 'stick_version', return_value='v2'), \
                mock.patch('builtins.input', side_effect=lambda prompt='': answers.pop(0) if answers else ''), \
                mock.patch.object(self.mod.subprocess, 'run', return_value=mock.Mock(returncode=0)) as ran, \
                mock.patch.object(self.mod, 'RUN', tempfile.mkdtemp()), \
                contextlib.redirect_stdout(out):
            code_ = self.mod.do_remove([], '/dev/sdb', '/b')
        return code_, out.getvalue(), ran

    def test_the_sticks_remove_shows_the_desktops_remove_screen(self):
        # Owner, 16 December 2026: from the stick, the agreed desktop-remove texts, acting on the PC's disk; no
        # upgrade choice (Install on this PC still offers it).
        found = {'disk': {'path': '/dev/sda'}, 'version': 'v1', 'origin': 'windows', 'bitlocker': False,
                 'part': {'path': '/dev/sda4'}, 'record': {'stage': 'done'}}
        code_, shown, ran = self.run_remove([found], [{'name': 'Windows'}])
        self.assertEqual(code_, 0)
        self.assertIn("This removes the thin client's boot entry", shown)
        self.assertNotIn('1. Upgrade', shown)
        self.assertIn('uninstall-thinclient.sh', ran.call_args[0][0][1])
        code_, shown, ran = self.run_remove([found], [{'name': 'Windows'}], answers=('no',))
        self.assertEqual(code_, 1)
        self.assertIn('Stopped. Nothing was changed.', shown)
        ran.assert_not_called()

    def test_the_sticks_remove_refuses_a_pc_with_nothing_else_to_start(self):
        found = {'disk': {'path': '/dev/sda'}, 'version': 'v1', 'origin': 'stick', 'bitlocker': False,
                 'part': {'path': '/dev/sda4'}, 'record': {'stage': 'done'}}
        code_, shown, ran = self.run_remove([found], [])
        self.assertEqual(code_, 1)
        self.assertIn('This PC has no other system to start: the thin client stays. Nothing was changed.', shown)
        ran.assert_not_called()
        code_, shown, ran = self.run_remove([], [{'name': 'Windows'}])
        self.assertEqual(code_, 1)
        self.assertIn('The thin client was not found on this PC. Nothing was changed.', shown)

    def test_a_new_setup_gets_4096_mb_or_2048_when_that_is_the_room(self):
        self.assertEqual(self.mod.PARTITION_MB, 4096)
        self.assertEqual(self.mod.data_mb(5000), 4096)
        self.assertEqual(self.mod.data_mb(3000), 2048)
        self.assertEqual(self.mod.install_command('/b', '/dev/sda', 2048)[-2:], ['--partition-mb', '2048'])
        self.assertIn('partition_default=4096', self.linux)
        self.assertIn('partition_floor=2048', self.linux)
        self.assertIn('[ "$partition_given" = 0 ]', self.linux, 'a size given by hand is kept as given')
        self.assertIn('[int]$PartitionMB = 4096', self.win)
        self.assertIn('-not $partitionGiven', self.win)

    def test_every_installer_keeps_a_copy_of_its_record_on_the_efi_partition(self):
        self.assertIn('rec_esp=yes origin=linux', self.linux)
        self.assertIn('if [ "$rec_esp" = yes ]; then', self.linux)
        self.assertIn('"origin": "%s"', self.linux)
        self.assertIn("function Save-EspRecord($esp, $r)", self.win)
        self.assertIn("origin = 'windows'", self.win)
        self.assertEqual(self.win.count('Save-EspRecord $'), 2, 'at the setup and at every upgrade')
        self.assertIn('EFI\\thinclient-record', self.win_un, 'and Windows removes it with the boot files')

    def test_linux_upgrade_writes_the_idle_slot_and_the_trial_last(self):
        up = re.search(r'(?ms)^upgrade_setup\(\) \{.*?^\}$', self.linux).group(0)
        self.assertIn('idle=A; [ "$good" = B ] || idle=B', up)
        self.assertIn('dir=live; [ "$idle" = A ] || dir=live-b', up)
        self.assertNotIn('vault.img', up, 'the vault, so the approval, is kept')
        self.assertLess(up.index('sha256sum "$tc_mnt/$dir/$f"'), up.index('Replacing the boot files'))
        self.assertGreater(up.index('genv_set "$tc_mnt/grubenv" trial "$idle" tries 2'), up.index('grub.cfg.new'),
                           'the trial is written last: until then the PC starts the version it had')
        self.assertIn('--upgrade) action=upgrade', self.linux)
        self.assertIn('--remove) action=remove', self.linux)

    def test_windows_upgrade_grows_tc_data_by_copying_through_c_with_stages(self):
        grow = re.search(r'(?ms)^function Grow-TcData\(\$r\) \{.*?^\}$', self.win).group(0)
        stages = ['regrow-copied', 'regrow-deleted', 'regrow-made']
        for stage in stages:
            self.assertIn(f"Add-Member -Force stage '{stage}'; Save-Upgrade $r", grow)
        self.assertLess(grow.index("Copy-Tree $d $copy"), grow.index('Remove-Part '),
                        'TC_DATA is deleted only after its files are on C: and checked')
        copy_tree = re.search(r'(?ms)^function Copy-Tree\(.*?^\}$', self.win).group(0)
        self.assertIn('Get-FileHash -LiteralPath $dest', copy_tree, 'each copy checked by its hash (P305: Copy-Tree)')
        self.assertIn('New-TcData $r.disk $newOffset', grow, 'P305: the larger TC_DATA is XBOOTLDR from the start')
        self.assertIn('$cEnd -ne $part.Offset', grow, 'only a TC_DATA right after C:')
        self.assertIn('SizeMin', grow, 'only when C: can give the room')
        self.assertIn('Write-Menu "$esp\\EFI\\debian\\grub.cfg" $uuid', grow, 'the menu names the new partition at once')
        self.assertIn("if ($stage -like 'regrow-*') { $stage = 'done' }", self.win_un)
        self.assertIn('Wipe-Files $regrowCopy', self.win_un, "a copy left on C: is wiped by the uninstaller")

    def test_a_windows_setup_removed_from_the_stick_is_finished_in_windows(self):
        self.assertIn('mv "$rec_win" "$rec_win.removed-from-stick"', self.linux_un)
        self.assertIn('mount -t ntfs3 "$win_ntfs"', self.linux_un, "ntfs3 refuses a hibernated volume: nothing written then")
        self.assertIn('Extend Volume', self.linux_un)
        self.assertIn('"$state.removed-from-stick"', self.win_un)
        self.assertIn("if ((Reached 'efi') -and -not $fromStick)", self.win_un)
        self.assertIn('if ($s.partition_offset -and -not $fromStick)', self.win_un)
        self.assertIn('Test-Path "$state.removed-from-stick"', self.win, 'install.cmd finishes it first too')


class RecordHelpers(unittest.TestCase):
    """The Linux script's record and grub-state helpers, run for real."""

    def run_helpers(self, script):
        import subprocess
        bash = bash_with_dd()
        if not bash:
            self.skipTest('no bash with GNU tools here')
        text = (MODULE / 'linux/install-thinclient.sh').read_text(encoding='utf-8')
        helpers = text[text.index('# ---- record and boot state helpers: begin'):
                       text.index('# ---- record and boot state helpers: end')]
        folder = Path(tempfile.mkdtemp())
        done = subprocess.run([bash, '-c', "fail() { echo \"FAIL $*\"; exit 1; }\n" + helpers + script, 'x',
                               folder.as_posix()], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return folder, done.stdout

    def test_rset_keeps_every_other_key_and_stays_json(self):
        folder, out = self.run_helpers(
            'f="$1/r.json"; printf \'{\\n  "stage": "done",\\n  "version": "v1"\\n}\\n\' > "$f"\n'
            'rset "$f" version v2; rset "$f" upgraded_from v1; rget "$f" version; rget "$f" stage\n')
        data = json.loads((folder / 'r.json').read_text(encoding='utf-8'))
        self.assertEqual(data, {'stage': 'done', 'version': 'v2', 'upgraded_from': 'v1'})
        self.assertEqual(out.split(), ['v2', 'done'])

    def test_genv_set_keeps_the_menu_keys_and_1024_bytes(self):
        folder, out = self.run_helpers(
            'f="$1/grubenv"; { printf \'# GRUB Environment Block\\nslot=A\\nmenu_seconds=5\\nversion_a=v1\\n\'; '
            "head -c 1024 /dev/zero | tr '\\0' '#'; } | head -c 1024 > \"$f\"\n"
            'genv_set "$f" trial B tries 2 version_b v2; genv_get "$f" menu_seconds\n')
        raw = (folder / 'grubenv').read_bytes()
        self.assertEqual(len(raw), 1024)
        self.assertTrue(raw.startswith(b'# GRUB Environment Block\nslot=A\nmenu_seconds=5\nversion_a=v1\ntrial=B\n'
                                       b'tries=2\nversion_b=v2\n#'))
        self.assertEqual(out.strip(), '5')


class Refresh(unittest.TestCase):
    """thinclient-stick install: TC_INSTALL follows the good slot."""

    def setUp(self):
        self.mod = load('thinclient-stick', 'boot=live tc_slot=A quiet\n')
        self.root = Path(tempfile.mkdtemp())
        self.slot = self.root / 'TC_A'
        (self.slot / 'live').mkdir(parents=True)
        self.system = {'vmlinuz': b'k' * 50, 'initrd.img': b'i' * 70, 'filesystem.squashfs': b's' * 300}
        for name, data in self.system.items():
            Path(self.mod.file_path(str(self.slot), name)).write_bytes(data)
        sums = ''.join(f'{hashlib.sha256(d).hexdigest()}  live/{n}\n' for n, d in sorted(self.system.items()))
        sums += f'{hashlib.sha256(b"v2\n").hexdigest()}  version\n'
        self.members = {'SHA256SUMS': sums.encode(), 'install.cmd': b'@echo off\r\n', 'version': b'v2\n',
                        'linux/install-thinclient.sh': b'#!/bin/bash\n', 'efi/grub.cfg': b'# thinclient-desktop\n'}
        (self.slot / 'install.tar').write_bytes(make_tar(self.members))
        (self.slot / 'version').write_text('v2\n', encoding='utf-8')
        self.efi = self.root / 'TC_EFI'
        (self.efi / 'EFI/debian').mkdir(parents=True)
        self.mod.write_state(str(self.efi / 'EFI/debian/grubenv'), {'slot': 'A', 'trial': '', 'tries': '0'})
        self.drive = self.root / 'TC_INSTALL'
        self.drive.mkdir()

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.root / label)

        @contextlib.contextmanager
        def drive(_device):
            yield str(self.drive)
        self.calls = []

        def fake_run(command, check=True):
            self.calls.append(command)
            return mock.Mock(stdout='', returncode=0)
        for name, value in (('mounted', mounted), ('mounted_device', drive), ('run', fake_run),
                            ('stick_disk', lambda slot: '/dev/sdb'),
                            ('find_install', lambda disk: ('/dev/sdb6', 6, 'vfat'))):
            patch = mock.patch.object(self.mod, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_partition_table_is_never_written_at_a_start(self):
        # P221 fix (12 December 2026): sgdisk -A at every start rewrote the protective MBR of a stick larger than its
        # image, and an old BIOS PC refused the stick from then on. Linux ignores attribute 60: the drive is written
        # with it set.
        self.assertEqual(self.mod.install(), 0)
        self.assertTrue((self.drive / 'install.cmd').exists())
        self.assertEqual(self.mod.install(), 0)
        self.assertEqual([c for c in self.calls if c and c[0] in ('sgdisk', 'sfdisk', 'parted', 'partx', 'gdisk')], [])

    def test_the_drive_gets_the_bundle_and_the_slots_system(self):
        self.assertEqual(self.mod.install(), 0)
        self.assertEqual((self.drive / 'live/filesystem.squashfs').read_bytes(), self.system['filesystem.squashfs'])
        self.assertEqual((self.drive / 'install.cmd').read_bytes(), b'@echo off\r\n')
        self.assertEqual((self.drive / 'SHA256SUMS').read_bytes(), self.members['SHA256SUMS'])
        self.assertTrue((self.drive / 'linux/install-thinclient.sh').exists())

    def test_nothing_is_written_when_it_is_up_to_date(self):
        self.mod.install()
        (self.drive / 'marker').write_text('x', encoding='utf-8')
        self.assertEqual(self.mod.install(), 0)
        self.assertTrue((self.drive / 'marker').exists())

    def test_never_from_a_trial_or_on_a_desktop(self):
        self.mod.write_state(str(self.efi / 'EFI/debian/grubenv'), {'slot': 'B', 'trial': 'A', 'tries': '1'})
        self.assertEqual(self.mod.install(), 0)
        self.assertEqual(list(self.drive.iterdir()), [])
        desk = load('thinclient-stick', 'boot=live tc_route=desktop tc_slot=A tc_data=1A2B-3C4D\n')
        self.assertEqual(desk.install(), 0)

    def test_a_file_that_does_not_match_leaves_the_drive_without_its_last_two_files(self):
        self.members['SHA256SUMS'] = self.members['SHA256SUMS'].replace(
            hashlib.sha256(self.system['vmlinuz']).hexdigest().encode(), b'0' * 64)
        (self.slot / 'install.tar').write_bytes(make_tar(self.members))
        (self.drive / 'install.cmd').write_bytes(b'old')
        self.assertEqual(self.mod.install(), 3)
        self.assertFalse((self.drive / 'install.cmd').exists(), 'the installers refuse an incomplete drive')
        self.assertFalse((self.drive / 'SHA256SUMS').exists())

    def test_a_bundle_with_anything_but_plain_files_is_refused(self):
        link = tarfile.TarInfo('efi/link')
        link.type = tarfile.SYMTYPE
        link.linkname = '/etc/shadow'
        for bad in (make_tar(self.members, link), make_tar(dict(self.members, **{'../x': b'1'})),
                    make_tar(dict(self.members, **{'live/vmlinuz': b'1'}))):
            path = self.root / 'bad.tar'
            path.write_bytes(bad)
            with self.assertRaises(ValueError):
                self.mod.tar_members(str(path))

    def with_short(self, in_slot=True):
        """A bundle built on 20 December 2026 before the fix: its SHA256SUMS names live/short-version."""
        short = b'v1.13\n'
        if in_slot:
            (self.slot / 'short-version').write_bytes(short)
        self.members['SHA256SUMS'] += f'{hashlib.sha256(short).hexdigest()}  live/short-version\n'.encode()
        (self.slot / 'install.tar').write_bytes(make_tar(self.members))
        return short

    def test_the_short_number_the_bundle_lists_comes_from_the_slot(self):
        # 20 December 2026: a kept test disk's "Make a new stick" stopped at the install drive ("live/short-version
        # does not match the bundle's SHA256SUMS"): the slot's file was never copied
        short = self.with_short()
        self.assertEqual(self.mod.install(), 0)
        self.assertEqual((self.drive / 'live/short-version').read_bytes(), short)
        self.assertTrue((self.drive / 'install.cmd').exists())

    def test_a_listed_file_the_slot_lacks_is_still_refused(self):
        self.with_short(in_slot=False)
        self.assertEqual(self.mod.install(), 3)
        self.assertFalse((self.drive / 'install.cmd').exists(), 'the installers refuse an incomplete drive')

    def test_a_slot_an_online_update_wrote_refreshes_the_drive_without_the_short_number_file(self):
        # 20 December 2026: an online update keeps the signed list in the slot and brings no short-version file; the
        # bundle's SHA256SUMS does not list it, so the refresh needs none; a file the slot has is passed on
        (self.slot / 'latest.json').write_text('{"version": "v2", "short": "v1.13"}', encoding='utf-8')
        self.assertEqual(self.mod.install(), 0)
        self.assertTrue((self.drive / 'install.cmd').exists())
        self.assertFalse((self.drive / 'live/short-version').exists())
        self.assertEqual((self.drive / 'live/latest.json').read_text(encoding='utf-8'),
                         '{"version": "v2", "short": "v1.13"}')
        self.assertEqual(self.mod.slot_short('A'), 'v1.13', 'the list titles read the signed short')
        (self.slot / 'short-version').write_text('v1.13 test\n', encoding='utf-8')
        (self.drive / 'install.cmd').unlink()
        self.assertEqual(self.mod.install(), 0)
        self.assertEqual((self.drive / 'live/short-version').read_text(encoding='utf-8'), 'v1.13 test\n')
        self.assertEqual(self.mod.slot_short('A'), 'v1.13', 'the signed list comes first')

    @unittest.skipUnless(shutil.which('sh') and shutil.which('sha256sum') and os.name != 'nt', 'needs sh and sha256sum')
    def test_the_bundles_list_never_names_the_short_number_file(self):
        # build_desktop.sh's own SHA256SUMS line, run on a bundle folder laid out as it makes one
        build = (MODULE / 'build_desktop.sh').read_text(encoding='utf-8')
        line = next(l for l in build.splitlines() if '> SHA256SUMS' in l and l.startswith('( cd "$dest"'))
        dest = self.root / 'bundle'
        for rel in ('efi/grub.cfg', 'live/vmlinuz', 'live/initrd.img', 'live/filesystem.squashfs', 'live/short-version',
                    'version', 'boot-name'):
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            (dest / rel).write_text(rel, encoding='utf-8')
        subprocess.run(['sh', '-c', line], check=True, env=dict(PATH=os.environ['PATH'], dest=str(dest)))
        listed = [l.split(None, 1)[1].lstrip('*') for l in (dest / 'SHA256SUMS').read_text().splitlines()]
        self.assertEqual(listed, ['boot-name', 'efi/grub.cfg', 'live/filesystem.squashfs', 'live/initrd.img',
                                  'live/vmlinuz', 'version'])
        self.assertNotIn('short-version', (dest / 'SHA256SUMS').read_text())

    def test_a_slot_without_a_bundle_is_left_alone(self):
        (self.slot / 'install.tar').unlink()
        self.assertEqual(self.mod.install(), 0)
        self.assertEqual(list(self.drive.iterdir()), [])


class AddThePartition(unittest.TestCase):
    """A stick made before P218: partition 6 in the room after the last partition, or nothing."""

    def setUp(self):
        self.mod = load('thinclient-stick', 'boot=live tc_slot=A quiet\n')
        self.calls = []
        tree = {'pttype': 'gpt', 'children': [{'path': f'/dev/sdb{n}'} for n in range(1, 6)]}
        # The stick's first sector as written: GRUB's start code, the protective MBR's entry marked active, 55 aa.
        self.first = bytes(range(256)) * 2
        self.first = self.first[:440] + bytes(6) + b'\x80\x00\x02\x00\xee\x49\xd8\x31\x01\x00\x00\x00\xff\x57\xc8\x00' \
            + bytes(48) + b'\x55\xaa'
        self.disk = Path(tempfile.mkdtemp()) / 'sdb'
        self.disk.write_bytes(self.first + bytes(512 * 33))

        def fake_run(command, check=True):
            self.calls.append(command)
            if command[0] == 'sgdisk':   # as sgdisk does on a disk larger than its GPT: a new protective MBR
                with open(self.disk, 'r+b') as handle:
                    handle.seek(446)
                    handle.write(b'\x00\x00\x02\x00\xee\xff\xff\xff\x01\x00\x00\x00\xff\xff\x9c\x03')
            return mock.Mock(stdout='', returncode=0)
        for name, value in (('run', fake_run), ('lsblk', lambda disk: tree),
                            ('part_number', lambda path: int(path[-1])),
                            ('find_install', lambda disk: ('/dev/sdb6', 6, ''))):
            patch = mock.patch.object(self.mod, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_room_after_the_last_partition_gets_tc_install(self):
        mib = 2048
        with mock.patch.object(self.mod, 'sector_numbers', return_value=(512, 16_000_000, 3_600_000)):
            self.assertEqual(self.mod.add_install(str(self.disk), 900, 700), ('/dev/sdb6', 6, ''))
        sg = [c for c in self.calls if c[0] == 'sgdisk']
        self.assertEqual(sg[0], ['sgdisk', '-e', str(self.disk)], 'the backup header moves to the end first')
        start = -(-3_600_000 // mib) * mib
        self.assertEqual(sg[1], ['sgdisk', '-n', f'6:{start}:+900M', '-t', '6:0700', '-c', '6:TC_INSTALL',
                                 '-A', '6:set:60', str(self.disk)])
        for command in sg:
            self.assertFalse(any(re.match(r'^-[dmxZzo]$|^--(delete|zap)', a) for a in command), command)

    def test_the_first_sector_is_put_back_as_the_stick_was_written(self):
        # P221 fix: the start code, the protective MBR's size and CHS values and its boot flag stay as written.
        with mock.patch.object(self.mod, 'sector_numbers', return_value=(512, 16_000_000, 3_600_000)):
            self.mod.add_install(str(self.disk), 900, 700)
        self.assertTrue([c for c in self.calls if c[0] == 'sgdisk'])
        self.assertEqual(self.disk.read_bytes()[:512], self.first)

    def test_no_room_is_logged_and_nothing_changes(self):
        with mock.patch.object(self.mod, 'sector_numbers', return_value=(512, 3_700_000, 3_600_000)):
            self.assertIsNone(self.mod.add_install('/dev/sdb', 900, 700))
        self.assertEqual(self.calls, [])


class UpdateCarriesTheBundle(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('stick_tests', Path(__file__).with_name('test_thinclient_stick.py'))
        stick_tests = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(stick_tests)
        self.case = stick_tests.Stick('test_the_state_file_is_exactly_1024_bytes_and_round_trips')
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.mod = self.case.mod

    def serve(self, entry=None):
        if not hasattr(self, 'conf'):
            self.conf = self.case.serve()
        conf = self.conf
        site = Path(conf['update_url'][len('file:///'):] if os.name == 'nt' else conf['update_url'][len('file://'):])
        (site / 'v2' / 'install.tar').write_bytes(b'bundle')
        info = stick_manifest.manifest(site, 'v2')
        if entry is not None:
            info['install'] = entry
        (site / 'latest.json').write_text(json.dumps(info), encoding='utf-8')
        return conf

    def test_a_stick_keeps_the_bundle_in_the_slot_it_writes(self):
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(self.serve()), 0)
        self.assertEqual((self.case.parts['TC_B'] / 'install.tar').read_bytes(), b'bundle')

    def test_a_bad_bundle_entry_or_checksum_refuses_the_update(self):
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(self.serve({'name': '../x', 'size': 6, 'sha256': '0' * 64})), 3)
            self.assertEqual(self.mod.update(self.serve({'name': 'install.tar', 'size': 6, 'sha256': '0' * 64})), 3)
        self.assertEqual(list(self.case.parts['TC_B'].iterdir()), [])


class DesktopMenuVariables(unittest.TestCase):
    """grub has one set of variables: the search for other systems must not overwrite the thin client's own (seen in
    the virtual PC on 11 December 2026: a loop over \\EFI\\* reused tcdir and the thin client looked for its kernel in the
    last \\EFI folder, then restarted for ever)."""

    def test_the_search_never_sets_a_variable_the_thin_client_line_reads(self):
        text = (Path(__file__).resolve().parents[1] / 'integrations/thinclient/templates/desktop-grub.cfg').read_text(
            encoding='utf-8')
        entry = text[text.index('menuentry "$tcstarted"'):]
        entry = entry[:entry.index('\n}\n')]
        reads = set(re.findall(r'\$\{?([A-Za-z_]+)', entry))
        search = text[text.index('for tcdev in (*)'):]
        search = search[:search.index('\nsubmenu ')]   # P296: the line's own submenu, after the search, sets tcmenu
        sets = set(re.findall(r'\b(?:set|for)\s+([A-Za-z_]+)(?:=|\s+in\b)', search))
        sets |= set(re.findall(r'--set=(?:1:)?([A-Za-z_]+)', search))
        self.assertIn('tcdir', reads)
        self.assertTrue(sets)
        self.assertEqual(sorted(sets & reads), [], 'the search overwrites what the thin client line reads')


class DesktopMenuSettings(unittest.TestCase):
    def setUp(self):
        self.mod = load('thinclient-stick', 'boot=live tc_route=desktop tc_slot=A tc_data=1A2B-3C4D\n')
        self.data = Path(tempfile.mkdtemp())
        self.state = self.data / 'grubenv'
        self.mod.write_state(str(self.state), {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v1'})

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.data)
        patch = mock.patch.object(self.mod, 'mounted', mounted)
        patch.start()
        self.addCleanup(patch.stop)

    def conf(self, value):
        path = self.data / 'boot-menu.json'
        path.write_text(json.dumps(value), encoding='utf-8')
        return mock.patch.object(self.mod, 'MENU_CONF', str(path))

    def test_the_signed_values_go_into_the_menus_state_file(self):
        with self.conf({'seconds': 12, 'default': 'other'}), mock.patch.object(self.mod, 'others_found', lambda: True), \
                mock.patch.object(self.mod, 'windows_found', lambda: True):
            self.mod.menu()
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['menu_wait'], state['menu_seconds'], state['menu_default'], state['version_a']),
                         ('12', '12', 'other', 'v1'))
        self.assertEqual(self.state.stat().st_size, 1024)

    def test_other_with_linux_but_not_windows_keeps_the_thin_client_first(self):
        with self.conf({'seconds': 12, 'default': 'other'}), mock.patch.object(self.mod, 'others_found', lambda: True), \
                mock.patch.object(self.mod, 'windows_found', lambda: False):
            self.mod.menu()
        self.assertEqual(self.mod.read_state(str(self.state))['menu_default'], 'thinclient')

    def test_bad_or_missing_values_give_the_defaults(self):
        for bad in ({'seconds': 99, 'default': 'reboot'}, {'seconds': -1}, {'seconds': True}, ['x']):
            with self.conf(bad):
                self.mod.menu()
            state = self.mod.read_state(str(self.state))
            self.assertEqual((state['menu_wait'], state['menu_seconds'], state['menu_default']), ('0', '1', 'thinclient'))

    def test_hidden_menu_and_a_menu_from_before_p249(self):
        # P249: 0 keeps the menu hidden (menu_wait). A menu from before P249 reads only menu_seconds and would start at
        # once at 0 with no key that shows it: it gets 1 second.
        with self.conf({'seconds': 0, 'default': 'thinclient'}):
            self.mod.menu()
            self.assertEqual(self.mod.menu_settings(), {'seconds': 0, 'default': 'thinclient', 'stick_seconds': 3})
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['menu_wait'], state['menu_seconds']), ('0', '1'))

    def test_the_start_list_waits_on_every_pcs_own_disk(self):
        # P313 (owner, 20 December 2026: "go, add it to this build"): systemd-boot's list on the PC's own disk shows for
        # the admin's wait (5 by default) with or without another system (replaces "only where another system is
        # found" of the same day); a stick stays hidden. GRUB's menu_wait keeps the 20 December rule.
        with self.conf({'default': 'thinclient'}):
            self.assertEqual(self.mod.menu_settings()['seconds'], 5)
            self.assertEqual(self.mod.list_wait(), 5)
            self.assertIn('\ntimeout 5\n', self.mod.sd_conf({'slot': 'A'}, 'desktop', {'tc-ow-windows': (0, '')}))
            self.assertIn('\ntimeout 5\n', self.mod.sd_conf({'slot': 'A'}, 'desktop', {}))
            with mock.patch.object(self.mod, 'boot_case', return_value='stick'):   # P313: no screen at all
                self.assertIn('\ntimeout menu-disabled\n', self.mod.sd_conf({'slot': 'A'}, 'stick'))
            with mock.patch.object(self.mod, 'boot_case', return_value='disk'):
                self.assertIn('\ntimeout 5\n', self.mod.sd_conf({'slot': 'A'}, 'stick'))
            with mock.patch.object(self.mod, 'others_found', lambda: True):
                self.mod.menu()
            self.assertEqual(self.mod.read_state(str(self.state))['menu_wait'], '5')
        with self.conf({'seconds': 9, 'default': 'thinclient'}):
            self.assertIn('\ntimeout 9\n', self.mod.sd_conf({'slot': 'A'}, 'desktop', {'tc-ow-windows': (0, '')}))
        with self.conf({'seconds': 0, 'default': 'thinclient'}):
            self.assertIn('\ntimeout 0\n', self.mod.sd_conf({'slot': 'A'}, 'desktop', {'tc-ow-windows': (0, '')}))
            self.assertEqual(self.mod.list_wait(), 0, 'the admin\'s 0: hidden until Space, which shows the same list')
        # the lines: "Thin client" with tc_list=1 and tc_wait= (never our menu), "Windows" beside it
        sd = self.mod.tcsdboot
        shown = sd.desktop_entries({'slot': 'A'}, {'A': 'boot=live'}, '', 'ABCD-1234', {'A': 'v1'}, wait=5)
        text = shown['tc-z1-good-A'][1]
        self.assertIn('\ntitle Thin client\n', text)
        self.assertIn(' tc_list=1 tc_wait=5', text)
        self.assertIn('\ntitle Windows\n', sd.windows_entry())
        hidden = sd.desktop_entries({'slot': 'A'}, {'A': 'boot=live'}, '', 'ABCD-1234', {'A': 'v1'}, wait=0)
        self.assertIn('\ntitle Thin client\n', hidden['tc-z1-good-A'][1], 'P313: the same list with a wait of 0')
        self.assertIn(' tc_list=1', hidden['tc-z1-good-A'][1])
        self.assertNotIn('tc_wait', hidden['tc-z1-good-A'][1])
        # systemd-boot lists lines without a sort key by name, highest first: the thin client first, then Windows
        self.assertEqual(sorted(['tc-ow-windows', 'tc-z1-good-A'], reverse=True)[0], 'tc-z1-good-A')
        source = (SBIN / 'thinclient-stick').read_text(encoding='utf-8')
        self.assertIn('        on_esp.update(others)\n', source, 'P313: the other systems always listed')
        grub = (MODULE / 'templates/desktop-grub.cfg').read_text(encoding='utf-8')
        self.assertIn('if [ -z "$tchidden" ]; then\n  if [ -n "$tcshort" ]; then set tcstarted="Thin client ($tcshort)"; '
                      'else set tcstarted="Thin client"; fi\nfi', grub, 'P296 follow-up: "Thin client (v1.11)"')
        self.assertIn('if [ "$pick" = B ]; then set tcshort="$short_b"; else set tcshort="$short_a"; fi', grub)
        self.assertLess(grub.index('set tchidden=1'), grub.index('set tcstarted="Thin client"'))
        # Enter on "Thin client" on the shown screen starts the thin client; our menu only from the hidden one
        self.assertIn('if [ "$timeout" != 0 -a -n "$tchidden" ]; then\n    set tcmenu=tc_menu=1', grub)
        self.assertIn(' tcmenu tchidden\n', grub, 'a submenu sees exported variables only')

    def test_systemd_boots_default_for_the_other_system_is_our_own_line(self):
        with self.conf({'seconds': 0, 'default': 'other'}):
            conf = self.mod.sd_conf({'slot': 'A'}, 'desktop', {'tc-ow-windows': (0, '')})
            self.assertIn('\ndefault tc-o*\n', conf)
            self.assertIn('\ntimeout 0\n', conf)
            self.assertIn('\ndefault tc-z*\n', self.mod.sd_conf({'slot': 'A', 'trial': 'B'}, 'desktop'))
            self.assertIn('\ndefault tc-z*\n', self.mod.sd_conf({'slot': 'A'}, 'desktop', {}), 'no other system there')
            self.assertIn('\ndefault tc-z*\n', self.mod.sd_conf({'slot': 'A'}, 'desktop', {'tc-o-debian': (0, '')}),
                          'Linux but not Windows: the thin client stays first')
        self.assertIn('\nauto-entries no\n', self.mod.sd_conf({'slot': 'A'}, 'stick'))

    def test_a_stick_has_no_such_menu(self):
        stick = load('thinclient-stick', 'boot=live tc_slot=A\n')
        # P313: a stick has no desktop menu (grubenv's menu keys), but its start line carries the stick's wait
        with mock.patch.object(stick, 'boot_case', return_value='stick'), \
                mock.patch.object(stick, 'menu_state', side_effect=AssertionError('no desktop menu')), \
                mock.patch.object(stick, 'stick_wait_state') as wait, mock.patch.object(stick, 'sd_sync') as sync:
            self.assertEqual(stick.menu(), 0)
        wait.assert_called_once_with('stick')
        sync.assert_called_once_with()

    def test_a_sticks_wait_goes_into_its_grubenv_only_away_from_the_default(self):
        # P313: stick_wait for GRUB's line (stick-grub.cfg adds tc_keywait=3 without it)
        stick = load('thinclient-stick', 'boot=live tc_slot=A\n')
        state = self.data / 'stick-grubenv'
        stick.write_state(str(state), {'slot': 'A'})
        with mock.patch.object(stick, 'mounted', self.mod.mounted), \
                mock.patch.object(stick, 'state_label', return_value='TC_EFI'), \
                mock.patch.object(stick, 'state_path', return_value=str(state)):
            with self.conf({'stick_seconds': 7}), mock.patch.object(stick, 'MENU_CONF', self.mod.MENU_CONF):
                stick.stick_wait_state()
            self.assertEqual(stick.read_state(str(state)).get('stick_wait'), '7')
            with self.conf({'stick_seconds': 3}), mock.patch.object(stick, 'MENU_CONF', self.mod.MENU_CONF):
                stick.stick_wait_state()
            self.assertNotIn('stick_wait', stick.read_state(str(state)))
            with self.conf({'stick_seconds': 11}), mock.patch.object(stick, 'MENU_CONF', self.mod.MENU_CONF):
                self.assertEqual(stick.menu_settings()['stick_seconds'], 3, 'out of range: the default')
            # the stick's layout on an old BIOS PC's own disk: menu_wait, the wait of GRUB's whole list
            with self.conf({'seconds': 8, 'stick_seconds': 7}), mock.patch.object(stick, 'MENU_CONF', self.mod.MENU_CONF):
                stick.stick_wait_state('disk')
            written = stick.read_state(str(state))
            self.assertEqual((written.get('menu_wait'), written.get('stick_wait')), ('8', None))
        source = (SBIN / 'thinclient-stick').read_text(encoding='utf-8')
        self.assertIn("    if not desktop() and boot_case() != 'disk':\n        return 0", source,
                      'short_a and short_b for GRUB\'s "Thin client (v1.N)" on the PC\'s own disk too')


class BootMenuSetting(unittest.TestCase):
    def test_default_range_and_file(self):
        # 20 December 2026: 5 (the start screen next to another system; a PC with the thin client only shows none)
        self.assertEqual(tcsettings.DEFAULTS['boot_menu'], {'seconds': 5, 'default': 'thinclient', 'stick_seconds': 3})
        self.assertEqual(tcsettings.LIMITS['stick_seconds'], (0, 10))   # P313
        self.assertEqual(tcsettings.check({'boot_menu': {'stick_seconds': 0}})['boot_menu']['stick_seconds'], 0)
        for bad in ({'stick_seconds': 11}, {'stick_seconds': -1}, {'stick_seconds': False}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'boot_menu': bad})
        self.assertEqual(tc.DEFAULTS['boot_menu'], tcsettings.DEFAULTS['boot_menu'])
        stick = load('thinclient-stick', 'boot=live tc_slot=A\n')
        self.assertEqual(stick.MENU_DEFAULTS, tcsettings.DEFAULTS['boot_menu'])
        self.assertEqual(stick.MENU_SECONDS, tcsettings.LIMITS['menu_seconds'])
        s = tcsettings.check({'boot_menu': {'seconds': 30, 'default': 'other'}})
        self.assertEqual(json.loads(tcsettings.files(s)['etc/thinclient/boot-menu.json'][0]),
                         {'seconds': 30, 'default': 'other', 'stick_seconds': 3})
        self.assertEqual(tcsettings.check({'boot_menu': {'seconds': 0}})['boot_menu']['seconds'], 0)
        for bad in ({'seconds': -1}, {'seconds': 31}, {'seconds': True}, {'default': 'windows'}, {'wait': 3}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'boot_menu': bad})

    def test_a_change_writes_the_menu_at_once(self):
        text = (SBIN / 'thinclient-settings').read_text(encoding='utf-8')
        self.assertIn("'bootmenu': [['/usr/local/sbin/thinclient-stick', 'menu']]", text)

    def test_left_out_of_the_signed_file_at_its_default_so_older_images_take_it(self):
        out = tc.leave_out_defaults(tcsettings.check({}))
        self.assertNotIn('boot_menu', out)
        out = tc.leave_out_defaults(tcsettings.check({'boot_menu': {'seconds': 8}}))
        self.assertEqual(out['boot_menu'], {'seconds': 8})
        example = json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))
        s = tc.check_profile(example | {'boot_menu': {'default': 'other'}})
        self.assertEqual(tc.operational(s)['boot_menu'], {'seconds': 5, 'default': 'other', 'stick_seconds': 3})
        with self.assertRaises(tc.ProfileError):
            tc.check_profile(example | {'boot_menu': {'seconds': 45}})

    def test_a_wait_of_0_set_by_the_admin_goes_into_the_file(self):
        # 20 December 2026: the default is 5, so an admin's 0 (hidden) is no longer left out of the signed file. Images
        # from 20261214 on (P249) take 0 to 30; an image from before P249 (1 to 30) would refuse the whole file.
        out = tc.leave_out_defaults(tcsettings.check({'boot_menu': {'seconds': 0, 'default': 'other'}}))
        self.assertEqual(out['boot_menu'], {'seconds': 0, 'default': 'other'})
        self.assertNotIn('boot_menu', tc.leave_out_defaults(tcsettings.check({'boot_menu': {'seconds': 5}})))
        self.assertEqual(tcsettings.LIMITS['menu_seconds'], (0, 30))


if __name__ == '__main__':
    unittest.main()


class WindowsParametersAreNotReused(unittest.TestCase):
    """PowerShell names are case-insensitive, and a parameter's validation
    attribute stays on the variable for the whole script. So a later
    `$action = New-ScheduledTaskAction ...` checked the task object against
    the -Action parameter's ValidateSet and stopped the install on a real
    Windows PC (owner's report, 12 December 2026)."""

    def test_no_script_assigns_a_validated_parameter_unless_listed(self):
        allowed = {('install-thinclient.ps1', 'partitionmb')}  # set to $floorMB (2048), inside its range
        for path in sorted((MODULE / 'windows').glob('*.ps1')):
            text = path.read_text(encoding='utf-8')
            m = re.search(r'(?is)^\s*param\s*\((.*?)\)\s*$', text, re.M)
            if not m:
                continue
            validated = set()
            for attrs, name in re.findall(r'((?:\[\w+\(.*?\)\]\s*)+)(?:\[\w+\]\s*)?\$(\w+)', m.group(1)):
                if re.search(r'\[Validate', attrs, re.I):
                    validated.add(name.lower())
            body = text[m.end():]
            assigned = set(n.lower() for n in re.findall(r'^\s*\$(\w+)\s*=', body, re.M))
            for name in sorted(validated & assigned):
                self.assertIn((path.name, name), allowed,
                              f'{path.name} assigns ${name}, a validated parameter; use another name')


class LinuxInstallerIgnoresTheSticksOwnTcData(unittest.TestCase):
    """Run inside a PC's own Linux from the stick's TC_INSTALL drive, the installer found the stick's TC_DATA and
    refused as if the thin client were already set up (owner's report, 12 December 2026)."""

    def setUp(self):
        self.bash = shutil.which('bash')
        if not self.bash:
            self.skipTest('bash not found')
        text = (MODULE / 'linux/install-thinclient.sh').read_text(encoding='utf-8')
        m = re.search(r'^pc_tc_data\(\) \{\n.*?^\}\n', text, re.S | re.M)
        self.assertIsNotNone(m, 'pc_tc_data() not found')
        self.fn = m.group(0)

    def run_with(self, parts):
        # parts: {partition: (disk, [labels on that disk])}
        tc = ' '.join(p for p, (d, labels) in parts.items() if 'TC_DATA' in labels and p.endswith('4'))
        disks = {d: labels for d, labels in parts.values()}
        lines = ['blkid() { echo "%s" | tr " " "\\n"; }' % tc,
                 'lsblk() { case "$*" in',
                 *['  *"-ndo PKNAME %s"*) echo %s ;;' % (p, d) for p, (d, _l) in parts.items()],
                 *['  *"-nro LABEL /dev/%s"*) printf "%%s\\n" %s ;;' % (d, ' '.join(labels)) for d, labels in disks.items()],
                 'esac; }', self.fn, 'pc_tc_data; echo "rc=$?"']
        out = subprocess.run([self.bash, '-c', '\n'.join(lines)], capture_output=True, text=True)
        return out.stdout.strip()

    def test_the_sticks_own_tc_data_is_not_this_pcs(self):
        self.assertEqual(self.run_with({'/dev/sdb4': ('sdb', ['TC_EFI', 'TC_DATA', 'TC_INSTALL'])}), 'rc=1')

    def test_a_tc_data_on_the_pcs_disk_is_found(self):
        out = self.run_with({'/dev/sdb4': ('sdb', ['TC_EFI', 'TC_DATA', 'TC_INSTALL']),
                             '/dev/sda4': ('sda', ['EFI', 'TC_DATA'])})
        self.assertEqual(out.splitlines(), ['/dev/sda4', 'rc=0'])


class DesktopMenuHidden(unittest.TestCase):
    """P249 (owner, 14 December 2026: yes): the installed menu is hidden at a wait of 0 (the default); Space, Shift or
    Esc show it. Hidden, GRUB's first line is a submenu on Space holding the whole menu; shown, the menu is as before."""

    def setUp(self):
        self.cfg = (MODULE / 'templates/desktop-grub.cfg').read_text(encoding='utf-8')

    def test_hidden_at_0_with_a_submenu_on_space(self):
        # P296 (owner, 18 December 2026): the thin client's line is a submenu on Space at every wait: started by the
        # wait (a wait of 0) the thin client starts as before; opened by a key it starts with tc_menu=1 (our menu).
        self.assertIn('if [ "$timeout" = 0 ]; then set tchidden=1; set timeout_style=hidden; set timeout=1; fi', self.cfg)
        tail = self.cfg[self.cfg.rindex('\nsubmenu "$tcstarted"'):]
        sub = tail[:tail.index('\n}\n')]
        self.assertIn('submenu "$tcstarted" --hotkey " " --id thinclient {', sub)
        self.assertEqual(re.findall(r'^  (\S+)', sub, re.M), ['#', 'set', 'if', 'fi', '#', '#', 'if', 'tc_thinclient'])
        # Enter on the shown "Thin client" line (20 December 2026): GRUB drops the wait at a key press; the hidden
        # submenu then starts at once instead of waiting for a key
        self.assertIn('  if [ -z "$tchidden" ]; then set timeout=0; fi\n  tc_thinclient', sub)
        self.assertIn('if [ "$timeout" != 0 -a -n "$tchidden" ]; then\n    set tcmenu=tc_menu=1\n    export tcmenu\n    set timeout=0\n  fi',
                      sub)
        # P313 follow-up (76d003ab6): the hidden screen (a wait of 0) is unchanged, the submenu and then the other
        # systems; the screen shown for a wait follows in its own branch (the four lines, no submenu, no hotkey)
        before = self.cfg[:self.cfg.rindex('\nsubmenu "$tcstarted"')]
        self.assertEqual(before[before.rindex('\nif '):].split('\n')[1], 'if [ -n "$tchidden" ]; then')
        hidden, shown = tail.split('\n}\ntc_others\nelse\n')
        self.assertIn('set tcmenu=tc_menu=1', hidden, 'Space on the hidden screen: our menu')
        code = '\n'.join(line for line in shown.splitlines() if not line.startswith('#'))
        self.assertEqual(code, 'set tcmenu=tc_list=1\ntc_thinclient\ntc_others\ntc_tools\nfi', 'the four lines when shown')
        self.assertIn('export tcroot tcdir pick tcgood tccheck tc_bootset trial menu_default tcstarted tcmenu', self.cfg,
                      'a submenu sees only exported variables')
        self.assertLess(self.cfg.index('export tcroot'), self.cfg.index('function tc_thinclient'))

    def test_the_other_system_stays_the_default_when_chosen(self):
        others = self.cfg[self.cfg.index('function tc_others {'):]
        self.assertIn('if [ -n "$tcother" -a -z "$trial" ]; then set default=tc-other; fi', others)


class StatusNeverStops(unittest.TestCase):
    """P250: "thinclient-stick status" stopped with a traceback when TC_EFI could not be mounted read-only (it is
    mounted already while an update or a menu refresh writes to it; the kernel refuses a second, read-only mount)."""

    def setUp(self):
        self.mod = load('thinclient-stick', 'boot=live tc_slot=A tc_loader=sdboot\n')
        self.efi = Path(tempfile.mkdtemp())
        (self.efi / 'EFI' / 'debian').mkdir(parents=True)
        self.mod.write_state(str(self.efi / 'EFI' / 'debian' / 'grubenv'), {'slot': 'A', 'trial': '', 'sdboot': 'on'})
        self.dev = self.efi / 'dev-tc-efi'
        self.dev.write_bytes(b'')
        label = mock.patch.object(self.mod.os.path, 'exists', lambda p: True if p.startswith('/dev/disk/by-label/')
                                  else os.path.lexists(p))
        label.start()
        self.addCleanup(label.stop)
        for name, value in (('verify_result', lambda: {}), ('fetched_line', lambda slot: 'no note')):
            patch = mock.patch.object(self.mod, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def status(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.mod.status()
        return code, out.getvalue()

    def test_a_failed_read_only_mount_is_reported_not_raised(self):
        refused = subprocess.CalledProcessError(32, ['mount'], b'', b'mount: /tmp/x: /dev/sdb1 already mounted or busy.\n')
        with mock.patch.object(self.mod, 'mount_point', return_value=''), \
                mock.patch.object(self.mod.subprocess, 'run', side_effect=refused):
            code, text = self.status()
        self.assertEqual(code, 0)
        self.assertIn('boot state: not read (TC_EFI: mount: /tmp/x: /dev/sdb1 already mounted or busy.)', text)
        self.assertIn('started by sdboot', text, 'the rest is still printed')

    def test_a_partition_mounted_already_is_read_where_it_is(self):
        with mock.patch.object(self.mod, 'mount_point', return_value=str(self.efi)), \
                mock.patch.object(self.mod.subprocess, 'run', side_effect=AssertionError('no second mount')):
            code, text = self.status()
        self.assertEqual(code, 0)
        self.assertIn("'sdboot': 'on'", text)

    def test_the_mount_table_is_read_by_device(self):
        table = self.efi / 'mounts'
        table.write_text('proc /proc proc rw 0 0\n/dev/sdz1 /run/x\\040y vfat rw 0 0\n', encoding='utf-8')
        self.assertEqual(self.mod.mount_point('/dev/sdz1', str(table)), '/run/x y')
        self.assertEqual(self.mod.mount_point('/dev/sdz2', str(table)), '')
        self.assertEqual(self.mod.mount_point('/dev/sdz1', str(self.efi / 'none')), '')

    def test_a_writable_mount_is_never_borrowed(self):
        with mock.patch.object(self.mod, 'mount_point', side_effect=AssertionError('only for a read-only look')), \
                mock.patch.object(self.mod.subprocess, 'run') as run:
            with self.mod.mounted('TC_EFI') as folder:
                self.assertTrue(folder)
        self.assertIn('rw,nosuid,nodev,noexec', run.call_args_list[0].args[0])


class StickMatchesItsSignedList(unittest.TestCase):
    """P250: build_stick.sh --signed-list stops when the install.tar or boot.tar it has just written (or a system file)
    is not the file the update's signed list names (the 14 December 2026 release checked this with its own script)."""

    def setUp(self):
        self.out = Path(tempfile.mkdtemp())
        self.version = 'v7'
        folder = self.out / self.version
        folder.mkdir()
        for name in stick_manifest.FILES + ('install.tar', 'boot.tar'):
            (folder / name).write_bytes(name.encode() * 3)
        self.lists = self.out / 'list'
        self.lists.mkdir()
        self.listed = stick_manifest.manifest(self.out, self.version)
        self.write_list()

    def write_list(self):
        (self.lists / 'latest.json').write_text(json.dumps(self.listed), encoding='utf-8')

    def check(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = stick_manifest.main(['--out', str(self.out), '--version', self.version, '--check', str(self.lists)])
        return code, err.getvalue()

    def test_the_same_files_pass(self):
        self.assertEqual(self.check(), (0, ''))
        self.assertFalse((self.out / 'latest.json').exists(), 'a check writes nothing')

    def test_another_install_bundle_stops_the_build(self):
        (self.out / self.version / 'install.tar').write_bytes(b'rewritten with other bytes')
        code, err = self.check()
        self.assertEqual(code, 1)
        self.assertIn('SIGNED LIST MISMATCH: install.tar is not the file the list names', err)

    def test_a_list_without_the_install_bundle_or_the_boot_set_stops_the_build(self):
        for key in ('install', 'boot'):
            self.listed = stick_manifest.manifest(self.out, self.version)
            del self.listed[key]
            self.write_list()
            code, err = self.check()
            self.assertEqual(code, 1, key)
            self.assertIn(f'(under "{key}")', err)

    def test_a_list_for_another_version_or_another_system_file_stops_the_build(self):
        self.listed['version'] = 'v6'
        self.listed['files']['vmlinuz']['sha256'] = '0' * 64
        self.write_list()
        code, err = self.check()
        self.assertEqual(code, 1)
        self.assertIn("the list is for 'v6', not 'v7'", err)
        self.assertIn('vmlinuz is not the file the list names', err)

    def test_build_stick_runs_the_check_after_writing_both_tars(self):
        text = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        call = 'python3 "$here/stick_manifest.py" --out "$out" --version "$version" --check "$signed_list" ||'
        self.assertIn(call, text)
        self.assertLess(text.index('-cf "$src/install.tar"'), text.index(call))
        self.assertLess(text.index('-cf "$src/boot.tar"'), text.index(call))
        self.assertLess(text.index(call), text.index('mkslot 2 TC_A'), 'before anything is written to the stick')


class LinuxPartWayAndFailures(unittest.TestCase):
    """P296 (owner, 18 December 2026), the Linux side: a setup that stopped part-way gets only "it has to be removed",
    1 Remove (the PC starts its own system as before) or 2 Cancel, never Upgrade; a failure shows one agreed text and
    puts the details in install-errors.log beside the record."""

    PART_WAY = ["[thin client] The thin client's setup on this PC stopped part-way. It has to be removed before it can "
                "be set up again.",
                '[thin client]   1. Remove (the PC starts its own system as before)',
                '[thin client]   2. Cancel']

    def setUp(self):
        import shutil
        self.bash = shutil.which('bash')
        if not self.bash:
            self.skipTest('no bash here')
        self.install = (MODULE / 'linux/install-thinclient.sh').read_text(encoding='utf-8')
        self.uninstall = (MODULE / 'linux/uninstall-thinclient.sh').read_text(encoding='utf-8')
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def function(self, text, name):
        return re.search(r'(?ms)^' + re.escape(name) + r'\(\) \{.*?^\}$', text).group(0)

    def bash_run(self, script, *args, env=None):
        import subprocess
        path = self.tmp / 'run.sh'
        path.write_text(script, encoding='utf-8', newline='\n')
        return subprocess.run([self.bash, path.as_posix(), *args], capture_output=True, text=True, encoding='utf-8',
                              env=env, timeout=60)

    def record(self, **fields):
        path = self.tmp / 'state' / 'install.json'
        path.parent.mkdir(exist_ok=True)
        path.write_text('{\n' + ',\n'.join(f'  "{k}": "{v}"' for k, v in fields.items()) + '\n}\n', encoding='utf-8')
        return path

    def existing(self, stage, action='', dry=0):
        (self.tmp / 'uninstall-thinclient.sh').write_text('echo "UNINSTALL $*"\n', encoding='utf-8')
        rec = self.record(stage=stage, version='v1', disk='/dev/sda')
        script = ('set -euo pipefail\n'
                  + "say() { printf '[thin client] %s\\n' \"$*\"; }\n"
                  + re.search(r'(?m)^rget\(\) .*$', self.install).group(0) + '\n'
                  + 'fail() { echo "FAIL: $*"; exit 1; }\ncleanup() { :; }\nupgrade_setup() { echo "UPGRADE $1"; }\n'
                  + f'here={self.tmp.as_posix()}\nversion=v2\ndry={dry}\naction={action}\nphase=check\n'
                  + self.function(self.install, 'existing_setup') + '\nexisting_setup "$1"\n')
        return self.bash_run(script, rec.as_posix())

    def test_a_part_way_setup_is_only_removed_never_upgraded(self):
        done = self.existing('partition', dry=1)
        self.assertEqual([line for line in done.stdout.splitlines() if line.strip()],
                         self.PART_WAY + ['[thin client] Stopped. Nothing was changed.'])
        done = self.existing('efi', action='remove')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('UNINSTALL --record', done.stdout)
        self.assertNotIn('Installed:', done.stdout)
        done = self.existing('entry', action='upgrade')
        self.assertEqual(done.returncode, 1)
        self.assertIn('FAIL: --upgrade', done.stdout)
        self.assertNotIn('UPGRADE', done.stdout)
        done = self.existing('done', action='upgrade')
        self.assertIn('[thin client]   Installed: v1 · This bundle: v2', done.stdout)
        self.assertIn('UPGRADE', done.stdout)
        self.assertNotIn('Upgrade (keeps', self.function(self.install, 'existing_setup').split('echo\n  say \'The thin')[0])

    def fail_with(self, phase, changing=0, undo_ok=True):
        (self.tmp / 'uninstall-thinclient.sh').write_text('echo "undo line"\nexit ' + ('0' if undo_ok else '1') + '\n',
                                                         encoding='utf-8')
        block = self.install[self.install.index('phase=check\n'):self.install.index('tc_mnt=\'\' esp_tmp=\'\' menu=\'\'')]
        script = ("say() { printf '[thin client] %s\\n' \"$*\"; }\n"
                  + f'dry=0\nstate_dir={(self.tmp / "state").as_posix()}\nstate=$state_dir/install.json\n'
                  + f'here={self.tmp.as_posix()}\nchanging={changing}\nstage=partition\n'
                  + block.replace('phase=check\n', f'phase={phase}\n')
                  + 'cleanup() { :; }\n' + self.function(self.install, 'fail') + '\n'
                  + "fail 'The partition at the recorded place is not TC_DATA: not touched.'\n")
        done = self.bash_run(script)
        log_path = self.tmp / 'state' / 'install-errors.log'
        return done, log_path.read_text(encoding='utf-8') if log_path.exists() else ''

    def test_a_failure_shows_the_agreed_text_and_logs_the_details(self):
        for phase, changing, undo_ok, text in (
                ('check', 0, True, 'It did not work. Nothing was changed.'),
                ('setup', 1, True, 'It did not work. Nothing was changed.'),
                ('setup', 1, False, 'The removal did not finish. Run it again to complete it.'),
                ('upgrade', 0, True, 'The update did not finish. The thin client still starts its previous version.')):
            done, log = self.fail_with(phase, changing, undo_ok)
            self.assertEqual(done.returncode, 1)
            expected = ['[thin client] ' + text]
            if not text.startswith('The removal'):
                expected.append('[thin client] Run the installer again, or tell IT.')   # owner, 18 December 2026
            self.assertEqual(done.stdout.splitlines(), expected, (phase, changing, undo_ok))
            self.assertIn('not TC_DATA: not touched', log, 'the details go to the log')
            if changing:
                self.assertIn('undo line', log, "the undo's lines go to the log")
            (self.tmp / 'state' / 'install-errors.log').unlink()

    def fake_tools(self, efibootmgr_fails=False, first_sector=2048):
        bin_ = self.tmp / 'bin'
        bin_.mkdir(exist_ok=True)
        tools = {
            'id': 'echo 0',
            'efibootmgr': ('case "$*" in\n'
                           "  -v) printf 'BootOrder: 0003,0001\\nBoot0001* Windows\\tFile(\\\\EFI\\\\Microsoft\\\\Boot\\\\bootmgfw.efi)\\n"
                           "Boot0003* Thin Client\\tFile(\\\\EFI\\\\thinclient\\\\shimx64.efi)\\n' ;;\n"
                           "  '') printf 'BootOrder: 0003,0001\\nBoot0001* Windows\\nBoot0003* Thin Client\\n' ;;\n"
                           f"  *-B*) exit {1 if efibootmgr_fails else 0} ;;\n"
                           '  *) exit 0 ;;\nesac'),
            'findmnt': 'exit 1',
            'lsblk': 'exit 1',
            'sgdisk': f"echo 'First sector: {first_sector} (at 1.0 MiB)'; echo 'Last sector: 8390655 (at 4.0 GiB)'",
            'sync': 'exit 0',
        }
        for name, body in tools.items():
            (bin_ / name).write_text('#!/bin/sh\n' + body + '\n', encoding='utf-8', newline='\n')
            (bin_ / name).chmod(0o755)
        env = dict(os.environ)
        env['PATH'] = bin_.as_posix() + os.pathsep + env.get('PATH', '')
        return env

    def uninstall_run(self, env, **fields):
        rec = self.record(**fields)
        script = (MODULE / 'linux/uninstall-thinclient.sh').as_posix()
        import subprocess
        done = subprocess.run([self.bash, script, '--record', rec.as_posix()], capture_output=True, text=True, env=env,
                              timeout=60)
        log_path = rec.parent / 'install-errors.log'
        return done, rec, log_path.read_text(encoding='utf-8') if log_path.exists() else ''

    def test_the_linux_uninstaller_says_what_is_true(self):
        if sys.platform == 'win32':
            self.skipTest('the uninstaller is run on Linux (buildvm); Git Bash cannot stand in for its tools')
        env = self.fake_tools(first_sector=4096)
        # Stopped before any change: the partition is not at the recorded place.
        done, rec, log = self.uninstall_run(env, stage='partition', disk='/dev/fakedisk', partition_number='4',
                                            partition_start='2048', origin='linux')
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout.splitlines()[-2:], ['[thin client] It did not work. Nothing was changed.',
                                                         '[thin client] Run the installer again, or tell IT.'])
        self.assertIn('starts at sector 4096', log)
        self.assertNotIn('/dev/', done.stdout, 'no device on the screen')
        self.assertTrue(rec.exists())
        # The boot entry is removed, then the EFI partition cannot be found: the removal did not finish.
        done, rec, log = self.uninstall_run(env, stage='efi', entry='0003', esp='/dev/nonexistent-esp', origin='linux')
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertEqual(done.stdout.splitlines()[-1], '[thin client] The removal did not finish. Run it again to '
                                                       'complete it.')
        self.assertIn('EFI partition (/dev/nonexistent-esp) was not found', log)
        # A tool that fails (set -e) after a change: the same text, its own output in the log.
        env = self.fake_tools(efibootmgr_fails=True)
        done, rec, log = self.uninstall_run(env, stage='entry', entry='0003', origin='linux')
        self.assertEqual(done.stdout.splitlines()[-1], '[thin client] The removal did not finish. Run it again to '
                                                       'complete it.')
        self.assertIn('a command failed', log)
        # Nothing was made yet: undone at once.
        env = self.fake_tools()
        done, rec, log = self.uninstall_run(env, stage='started')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(done.stdout.splitlines()[-1], '[thin client] Done. The part-way setup is undone; the PC is as '
                                                       'it was.')
        self.assertFalse(rec.exists())

    def test_the_tools_own_output_goes_to_the_log_not_the_screen(self):
        # Owner, 19 December 2026: the stick's install screen showed the partition tool's own lines.
        (self.tmp / 'state').mkdir()
        chatter = ('Warning: The kernel is still using the old partition table.\\n'
                   'The operation has completed successfully.\\n')
        script = (f'dry=$1\nerrlog={(self.tmp / "state" / "install-errors.log").as_posix()}\n'
                  f"sgdisk() {{ printf '{chatter}'; }}\n"
                  + self.function(self.install, 'run') + '\n'
                  'run sgdisk -n 4:2048:4095 /dev/fakedisk\n'
                  'run sgdisk -t 4:ea00 /dev/fakedisk >/dev/null\n')
        done = self.bash_run(script, '0')
        self.assertEqual((done.returncode, done.stdout), (0, ''), done.stderr)
        log = (self.tmp / 'state' / 'install-errors.log').read_text(encoding='utf-8')
        self.assertEqual(log.count('The operation has completed successfully.'), 2)
        self.assertIn('The kernel is still using the old partition table', log)
        done = self.bash_run(script, '1')   # a dry run shows what it would run, and runs nothing
        self.assertEqual(done.stdout.splitlines(), ['[dry-run] would run: sgdisk -n 4:2048:4095 /dev/fakedisk'])
        # every change of the installer goes through run; none writes the partition table beside it
        for line in self.install.splitlines():
            if re.search(r'(?<!\()\bsgdisk -[ndt] ', line) and not line.lstrip().startswith('#'):
                self.assertRegex(line, r'^\s*run sgdisk\b', line)
        self.assertRegex(self.install, r'(?m)^run mkfs\.vfat ')

    def test_the_fingerprint_line_is_not_on_the_sticks_own_install_screen(self):
        # Owner, 19 December 2026: from the stick it goes to the log; the Linux installer in the PC's own system and
        # a dry run keep it.
        block = self.install[self.install.index('if [ -n "$sums_expected" ]; then\n  [ "$sums" ='):
                             self.install.index("say 'Checking the bundle against SHA256SUMS'")]
        log_fn = self.function(self.install, 'log')
        line = ('[thin client] SHA-256 of SHA256SUMS: abc123. Compare it with the release record, or run again with '
                '--sums-sha256 <fingerprint>.')
        for from_stick, dry, shown in ((1, 0, False), (0, 0, True), (1, 1, True)):
            state = self.tmp / f'state-{from_stick}{dry}'
            script = ("say() { printf '[thin client] %s\\n' \"$*\"; }\n"
                      f'dry={dry}\nfrom_stick={from_stick}\nsums=abc123\nsums_expected=\n'
                      f'state_dir={state.as_posix()}\nerrlog=$state_dir/install-errors.log\n' + log_fn + '\n' + block)
            done = self.bash_run(script)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.splitlines(), [line] if shown else [], (from_stick, dry))
            if not shown:
                self.assertIn('SHA-256 of SHA256SUMS: abc123', (state / 'install-errors.log').read_text(encoding='utf-8'))
        stick = (SBIN / 'thinclient-install').read_text(encoding='utf-8')
        self.assertIn("'--from-stick'", stick[stick.index('def install_command('):stick.index('def uninstall_command(')])
        self.assertNotIn('SHA-256', stick)

    def test_no_device_folder_tc_data_or_tc_install_on_the_screen(self):
        # Owner, 18 December 2026: every on-screen TC_DATA is "the thin client's data", TC_INSTALL "the installer
        # stick", the dry-run lines too; the logs keep the technical names (a dry run's log lines are translated).
        stick = (SBIN / 'thinclient-install').read_text(encoding='utf-8')
        choose = stick[stick.index('def choose(found, bundle):'):stick.index('def remove_setup(found, bundle):')]
        self.assertNotRegex(choose, r'say\([^)]*TC_(DATA|INSTALL)')
        install = stick[stick.index('def do_install('):stick.index('def do_remove(')]
        self.assertNotRegex(install, r"say\(f?'[^']*TC_DATA", 'the install summary says the thin client\'s data')
        self.assertIn("and the thin client\\'s data ({size} MB)')", install)
        # Owner, 19 December 2026: the plan's lines name no folder, loader or partition type.
        self.assertIn("say(f'  - the thin client\\'s data ({size} MB) in the free space; the PC\\'s start-up partition is "
                      "used as it is')", install)
        self.assertIn("say('  - the start-up files on the PC\\'s start-up partition')", install)
        for gone in ('unallocated space', 'systemd-boot', 'loader.conf', '\\\\EFI', 'signed boot files'):
            self.assertNotIn(gone, '\n'.join(l for l in install.splitlines() if 'say(' in l), gone)
        for name, text in (('install', self.install), ('uninstall', self.uninstall)):
            self.assertIn("${*//TC_DATA/the thin client\\'s data}", text, name)
            self.assertIn('${m//TC_INSTALL/the installer stick}', text, name)
            for line in text.splitlines():
                said = re.search(r"\bsay ([\"'])(.*)\1", line)
                if not said or '${m//' in line:
                    continue
                self.assertNotRegex(said.group(2), 'TC_DATA|TC_INSTALL', (name, line))
                if '[dry-run]' not in line:
                    self.assertNotRegex(said.group(2), r'\$esp_mnt|\$disk\b|\$part\b|\(\$esp|/dev/', (name, line))
