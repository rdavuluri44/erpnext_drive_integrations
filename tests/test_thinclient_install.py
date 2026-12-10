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

    def test_hidden_with_the_thin_client_first_and_two_more_lines(self):
        self.assertIn('set timeout_style=hidden', self.cfg)
        self.assertIn('set default=0', self.cfg)
        names = re.findall(r'^menuentry "([^"]+)"', self.cfg, re.M)
        self.assertEqual(names, ['@NAME@', 'Install on this PC', 'Remove from this PC'], 'install is never the default')

    def test_the_install_lines_start_the_good_slot_in_install_mode_without_a_slot_of_their_own(self):
        for mode in ('install', 'remove'):
            body = self.cfg.split(f'tc_mode={mode}')[0].rsplit('menuentry', 1)[1] + self.cfg.split(f'tc_mode={mode}')[1].split('}')[0]
            self.assertIn('TC_$slot', body, 'the good slot, never a trial')
            self.assertNotIn('tc_slot=', body, 'the slot helpers stay off')
            self.assertIn('systemd.unit=thinclient-install.target', body)
            self.assertNotIn('reboot', body)


class InstallMode(unittest.TestCase):
    def test_only_the_install_program_runs(self):
        target = (UNITS / 'thinclient-install.target').read_text(encoding='utf-8')
        self.assertIn('Requires=basic.target', target)
        self.assertIn('Wants=thinclient-install.service', target)
        self.assertNotIn('multi-user', code(target))
        service = (UNITS / 'thinclient-install.service').read_text(encoding='utf-8')
        self.assertIn('ConditionKernelCommandLine=|tc_mode=install', service)
        self.assertIn('ConditionKernelCommandLine=|tc_mode=remove', service)
        self.assertIn('TTYPath=/dev/tty1', service)

    def test_the_vault_and_the_private_network_never_start_in_install_mode(self):
        for unit in ('thinclient-vault.service', 'thinclient-tailscaled.service', 'thinclient-tailnet.service',
                     'thinclient-support-report.service', 'thinclient-vnc.service'):
            text = (UNITS / unit).read_text(encoding='utf-8')
            self.assertIn('ConditionKernelCommandLine=!tc_mode=install', text, unit)
            self.assertIn('ConditionKernelCommandLine=!tc_mode=remove', text, unit)

    def test_the_image_carries_the_program_and_its_tools(self):
        custom = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('"$root/usr/local/sbin/thinclient-install"', custom)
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
        def nothing(*_args):
            yield

        @contextlib.contextmanager
        def drive(_device):
            yield str(self.drive)
        for name, value in (('mounted', mounted), ('drive_writable', nothing), ('mounted_device', drive),
                            ('stick_disk', lambda slot: '/dev/sdb'),
                            ('find_install', lambda disk: ('/dev/sdb6', 6, 'vfat'))):
            patch = mock.patch.object(self.mod, name, value)
            patch.start()
            self.addCleanup(patch.stop)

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

        def fake_run(command, check=True):
            self.calls.append(command)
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
            self.assertEqual(self.mod.add_install('/dev/sdb', 900, 700), ('/dev/sdb6', 6, ''))
        sg = [c for c in self.calls if c[0] == 'sgdisk']
        self.assertEqual(sg[0], ['sgdisk', '-e', '/dev/sdb'], 'the backup header moves to the end first')
        start = -(-3_600_000 // mib) * mib
        self.assertEqual(sg[1], ['sgdisk', '-n', f'6:{start}:+900M', '-t', '6:0700', '-c', '6:TC_INSTALL',
                                 '-A', '6:set:60', '/dev/sdb'])
        for command in sg:
            self.assertFalse(any(re.match(r'^-[dmxZzo]$|^--(delete|zap)', a) for a in command), command)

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
        with self.conf({'seconds': 12, 'default': 'other'}):
            self.mod.menu()
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['menu_seconds'], state['menu_default'], state['version_a']), ('12', 'other', 'v1'))
        self.assertEqual(self.state.stat().st_size, 1024)

    def test_bad_or_missing_values_give_the_defaults(self):
        with self.conf({'seconds': 99, 'default': 'reboot'}):
            self.mod.menu()
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['menu_seconds'], state['menu_default']), ('5', 'thinclient'))

    def test_a_stick_has_no_such_menu(self):
        stick = load('thinclient-stick', 'boot=live tc_slot=A\n')
        with mock.patch.object(stick, 'mounted', side_effect=AssertionError('nothing is mounted')):
            self.assertEqual(stick.menu(), 0)


class BootMenuSetting(unittest.TestCase):
    def test_default_range_and_file(self):
        self.assertEqual(tcsettings.DEFAULTS['boot_menu'], {'seconds': 5, 'default': 'thinclient'})
        self.assertEqual(tc.DEFAULTS['boot_menu'], tcsettings.DEFAULTS['boot_menu'])
        s = tcsettings.check({'boot_menu': {'seconds': 30, 'default': 'other'}})
        self.assertEqual(json.loads(tcsettings.files(s)['etc/thinclient/boot-menu.json'][0]),
                         {'seconds': 30, 'default': 'other'})
        for bad in ({'seconds': 0}, {'seconds': 31}, {'seconds': True}, {'default': 'windows'}, {'wait': 3}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'boot_menu': bad})

    def test_a_change_writes_the_menu_at_once(self):
        text = (SBIN / 'thinclient-settings').read_text(encoding='utf-8')
        self.assertIn("'bootmenu': [['/usr/local/sbin/thinclient-stick', 'menu']]", text)

    def test_left_out_of_the_signed_file_at_its_default_so_older_images_take_it(self):
        out = tc.leave_out_defaults(tcsettings.check({}))
        self.assertNotIn('boot_menu', out)
        out = tc.leave_out_defaults(tcsettings.check({'boot_menu': {'seconds': 8}}))
        self.assertEqual(out['boot_menu'], {'seconds': 8, 'default': 'thinclient'})
        example = json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))
        s = tc.check_profile(example | {'boot_menu': {'default': 'other'}})
        self.assertEqual(tc.operational(s)['boot_menu'], {'seconds': 5, 'default': 'other'})
        with self.assertRaises(tc.ProfileError):
            tc.check_profile(example | {'boot_menu': {'seconds': 45}})


if __name__ == '__main__':
    unittest.main()
