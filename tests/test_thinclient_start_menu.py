"""The start menu by how the PC started (P265) and the thin client next to another system (P266; owner, 15 December
2026: "ok, agreed. add it to next update"): a quiet menu named "Thin Client", the Shift menu as agreed, and "Remove
Windows from this PC" with two warnings and ERASE typed twice."""
import contextlib
import importlib.machinery
import importlib.util
import os
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
SBIN = MODULE / 'rootfs/usr/local/sbin'
LIB = MODULE / 'rootfs/usr/local/lib/thinclient'
sys.path.insert(0, str(LIB))
import tcothers  # noqa: E402
import tcsdboot as SD  # noqa: E402

REAL_FIND = tcothers.find
WIN = 'aaaaaaaa-1111-2222-3333-444444444444'
WIN2 = 'bbbbbbbb-1111-2222-3333-444444444444'
LNX = 'cccccccc-1111-2222-3333-444444444444'


def load(name, cmdline_text):
    sys.dont_write_bytecode = True   # never a compiled copy in the folder that is copied into the image
    folder = Path(tempfile.mkdtemp())
    cmd = folder / 'cmdline'
    cmd.write_text(cmdline_text, encoding='utf-8')
    os.environ['THINCLIENT_CMDLINE'] = str(cmd)
    os.environ['THINCLIENT_LIB'] = str(LIB)
    module_name = name.replace('-', '_') + '_menu_test'
    loader = importlib.machinery.SourceFileLoader(module_name, str(SBIN / name))
    spec = importlib.util.spec_from_loader(module_name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def kernel(major, minor, build):
    """A stand-in ntoskrnl.exe: its version resource's fixed part."""
    return b'MZ' + b'\0' * 100 + tcothers.VS_FIXED + struct.pack('<IIII', 0x10000, (major << 16) | minor,
                                                                 (build << 16) | 1, 0) + b'\0' * 40


def part(path, **kw):
    out = {'path': path, 'type': 'part', 'label': '', 'partlabel': '', 'parttype': '', 'fstype': '', 'partuuid': '',
           'uuid': '', 'mountpoints': [None]}
    out.update(kw)
    return out


def pc(*children, path='/dev/nvme0n1', rm=False, tran='nvme', pttype='gpt'):
    return {'path': path, 'type': 'disk', 'rm': rm, 'tran': tran, 'pttype': pttype, 'children': list(children)}


def windows_pc():
    """A PC with Windows and the thin client next to it, as install.cmd leaves it."""
    return pc(part('/dev/nvme0n1p1', parttype=tcothers.ESP_TYPE, fstype='vfat', partuuid='e' * 8 + WIN[8:]),
              part('/dev/nvme0n1p2', parttype=tcothers.MSR_TYPE, partuuid='f' * 8 + WIN[8:]),
              part('/dev/nvme0n1p3', fstype='ntfs', partuuid=WIN),
              part('/dev/nvme0n1p4', parttype=tcothers.WINRE_TYPE, fstype='ntfs', partuuid='d' * 8 + WIN[8:]),
              part('/dev/nvme0n1p5', fstype='vfat', label='TC_DATA', partuuid='1' * 8 + WIN[8:]))


def looks(mapping):
    return lambda p: mapping.get(p['path'], {})


WINDOWS = {'kind': 'windows', 'detail': 'Windows 11', 'id': '', 'fstab': ''}


class Detection(unittest.TestCase):
    def test_windows_versions_from_the_kernel_file(self):
        self.assertEqual(tcothers.windows_version(kernel(10, 0, 22631)), 'Windows 11')
        self.assertEqual(tcothers.windows_version(kernel(10, 0, 19045)), 'Windows 10')
        self.assertEqual(tcothers.windows_version(kernel(6, 1, 7601)), 'Windows 7')
        self.assertEqual(tcothers.windows_version(b'nothing here'), '')

    def test_what_a_partition_holds(self):
        with tempfile.TemporaryDirectory() as folder:
            os.makedirs(os.path.join(folder, 'Windows', 'System32'))
            Path(folder, 'Windows', 'System32', 'ntoskrnl.exe').write_bytes(kernel(10, 0, 26100))
            self.assertEqual(tcothers.found_in(folder)['detail'], 'Windows 11')
        with tempfile.TemporaryDirectory() as folder:
            os.makedirs(os.path.join(folder, 'etc'))
            Path(folder, 'etc', 'os-release').write_text('NAME="Ubuntu"\nID=ubuntu\nPRETTY_NAME="Ubuntu 24.04 LTS"\n')
            got = tcothers.found_in(folder)
            self.assertEqual((got['kind'], got['detail'], got['id']), ('linux', 'Ubuntu 24.04 LTS', 'ubuntu'))
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(tcothers.found_in(folder), {})

    def test_one_windows_is_called_windows_and_ours_and_the_efi_partition_are_never_looked_at(self):
        opened = []

        def look(p):
            opened.append(p['path'])
            return WINDOWS if p['path'] == '/dev/nvme0n1p3' else {}
        found = tcothers.find([windows_pc()], run=None, look=look)
        self.assertEqual([(s['name'], s['key']) for s in found], [('Windows', WIN)])
        self.assertNotIn('/dev/nvme0n1p5', opened)
        self.assertNotIn('/dev/nvme0n1p1', opened)

    def test_two_windows_get_their_versions_and_a_stick_is_never_looked_at(self):
        disk = windows_pc()
        disk['children'].append(part('/dev/nvme0n1p6', fstype='ntfs', partuuid=WIN2))
        stick = pc(part('/dev/sda3', fstype='ntfs', partuuid='9' * 8 + WIN[8:]), path='/dev/sda', rm=True, tran='usb')
        found = tcothers.find([disk, stick], run=None, look=looks({
            '/dev/nvme0n1p3': WINDOWS, '/dev/nvme0n1p6': dict(WINDOWS, detail='Windows 10'),
            '/dev/sda3': WINDOWS}))
        self.assertEqual([s['name'] for s in found], ['Windows 11', 'Windows 10'])

    def test_bitlocker_counts_as_windows_without_being_opened(self):
        disk = windows_pc()
        disk['children'][2]['fstype'] = 'BitLocker'
        found = tcothers.find([disk], run=None,
                              look=lambda p: self.fail('never opened') if p['path'] == '/dev/nvme0n1p3' else {})
        self.assertEqual([s['name'] for s in found], ['Windows'])

    def test_windows_and_linux_are_named_each(self):
        disk = windows_pc()
        disk['children'].append(part('/dev/nvme0n1p6', fstype='ext4', partuuid=LNX))
        found = tcothers.find([disk], run=None, look=looks({
            '/dev/nvme0n1p3': WINDOWS,
            '/dev/nvme0n1p6': {'kind': 'linux', 'detail': 'Ubuntu 24.04 LTS', 'id': 'ubuntu', 'fstab': ''}}))
        self.assertEqual([tcothers.line_title(s['name']) for s in found],
                         ['Remove Windows from this PC', 'Remove Linux from this PC'])


class Plan(unittest.TestCase):
    def test_the_only_windows_takes_its_reserved_and_recovery_partitions_and_boot_files(self):
        found = tcothers.find([windows_pc()], run=None, look=looks({'/dev/nvme0n1p3': WINDOWS}))
        what = tcothers.plan(found[0], found)
        self.assertEqual([p['path'] for p in what['parts']], ['/dev/nvme0n1p3', '/dev/nvme0n1p2', '/dev/nvme0n1p4'])
        self.assertEqual(what['efi'], ['Microsoft'])
        self.assertTrue(what['entries']('\\EFI\\Microsoft\\Boot\\bootmgfw.efi'))
        self.assertFalse(what['entries']('\\EFI\\thinclient\\shimx64.efi'))

    def test_one_of_two_windows_takes_only_its_own_partition(self):
        disk = windows_pc()
        disk['children'].append(part('/dev/nvme0n1p6', fstype='ntfs', partuuid=WIN2))
        found = tcothers.find([disk], run=None, look=looks({'/dev/nvme0n1p3': WINDOWS, '/dev/nvme0n1p6': WINDOWS}))
        what = tcothers.plan(found[1], found)
        self.assertEqual([p['path'] for p in what['parts']], ['/dev/nvme0n1p6'])
        self.assertEqual(what['efi'], [])
        self.assertFalse(what['entries']('\\EFI\\Microsoft\\Boot\\bootmgfw.efi'), 'it starts the other one too')

    def test_linux_takes_its_own_partitions_from_fstab_never_shared_or_ours(self):
        disk = windows_pc()
        disk['children'] += [part('/dev/nvme0n1p6', fstype='ext4', partuuid=LNX, uuid='r00t'),
                             part('/dev/nvme0n1p7', fstype='swap', uuid='5wap'),
                             part('/dev/nvme0n1p8', fstype='ext4', uuid='h0me'),
                             part('/dev/nvme0n1p9', fstype='ext4', uuid='data')]
        fstab = ('UUID=r00t / ext4 defaults 0 1\nUUID=5wap none swap sw 0 0\nUUID=h0me /home ext4 defaults 0 2\n'
                 'UUID=data /mnt/data ext4 defaults 0 2\n/dev/disk/by-uuid/' + 'x' + ' /x ext4 defaults 0 0\n'
                 'PARTUUID=' + WIN + ' /media/c ntfs3 ro 0 0\n'
                 f"UUID={'e' * 4} /boot/efi vfat umask=0077 0 1\n")
        found = tcothers.find([disk], run=None, look=looks({
            '/dev/nvme0n1p3': WINDOWS,
            '/dev/nvme0n1p6': {'kind': 'linux', 'detail': 'Ubuntu', 'id': 'ubuntu', 'fstab': fstab}}))
        linux = next(s for s in found if s['kind'] == 'linux')
        what = tcothers.plan(linux, found)
        self.assertEqual([p['path'] for p in what['parts']], ['/dev/nvme0n1p6', '/dev/nvme0n1p7', '/dev/nvme0n1p8'])
        self.assertEqual(what['efi'], ['ubuntu'])
        self.assertTrue(what['entries']('\\EFI\\ubuntu\\shimx64.efi'))
        self.assertFalse(what['entries']('\\EFI\\Microsoft\\Boot\\bootmgfw.efi'))

    def test_a_debian_never_takes_our_efi_folder(self):
        system = {'kind': 'linux', 'id': 'debian', 'parts': [], 'disk': pc()}
        self.assertEqual(tcothers.plan(system, [system])['efi'], [])


class SystemdBootMenu(unittest.TestCase):
    def titles(self, entries):
        """The lines as systemd-boot shows them: sorted by name, highest first."""
        return [re.search(r'^title (.*)$', entries[n][1], re.M).group(1) for n in sorted(entries, reverse=True)]

    # P296 (owner, 18 December 2026: "agreed, add both to next update"): systemd-boot's screen holds ONE line, saying
    # where the PC started from; the tools and the other systems are our own menu's (thinclient-menu, its tests in
    # test_thinclient_menu.py). This replaces the P265, P266 and P274-update lists tested here before.
    def test_a_stick_shows_one_line_saying_where_it_started(self):
        others = [('Windows', WIN), ('Linux', LNX)]
        for kwargs in ({}, {'installed_here': True, 'others': others}, {'installed_here': False}):
            entries = SD.stick_entries({'slot': 'A'}, {}, SD.BOOT_NAME, {'A': 'v1'}, **kwargs)
            self.assertEqual(self.titles(entries), ['Started from: USB stick'], kwargs)
            self.assertEqual(sorted(entries), ['tc-z1-good-A'])

    def test_the_pcs_own_disk_shows_the_whole_list(self):
        # P313 (owner, 20 December 2026: "go, add it to this build"); replaces P296's one line for the PC's own disk.
        # The other systems' lines come from other_entries (the EFI partition), between these.
        entries = SD.stick_entries({'slot': 'A'}, {}, SD.BOOT_NAME, case='disk', shorts={'A': 'v1.13'})
        self.assertEqual(self.titles(entries), ['Thin client (v1.13)', 'Reset this thin client', 'Make a new stick'])
        desk = SD.desktop_entries({'slot': 'A'}, {}, SD.BOOT_NAME, 'ABCD-1234', None, [('Windows', WIN)])
        self.assertEqual(self.titles(desk), ['Thin client', 'Reset this thin client', 'Make a new stick'])

    def test_while_a_version_is_on_trial_its_way_back_shows_with_the_same_words(self):
        entries = SD.stick_entries({'slot': 'A', 'trial': 'B'}, {}, SD.BOOT_NAME, {'A': 'v1', 'B': 'v2'},
                                   grub_fallback=True)
        for name in ('tc-z1-good-A', 'tc-z2-trial-B', 'tc-z0-grub'):
            self.assertIn('\ntitle Started from: USB stick\n', entries[name][1], name)
        self.assertIn('version v2', entries['tc-z2-trial-B'][1], 'systemd-boot tells the two apart by version')
        boot = SD.desktop_entries({'slot': 'A', 'boot_trial': '1'}, {}, SD.BOOT_NAME, 'ABCD-1234', {'A': 'v1'})
        self.assertIn('\ntitle Thin client\n', boot['tc-z3-boot-A'][1], 'P313: the list\'s words')
        self.assertNotIn('version v1', boot['tc-z3-boot-A'][1], 'the good line beside it shows its version')

    def test_no_tool_line_and_no_old_words_are_left(self):
        text = ''.join(t for _, t in SD.stick_entries({'slot': 'A', 'trial': 'B', 'boot_trial': '1'}, {}, 'x').values())
        for old in ('Erase this PC', 'Install on this PC', 'Make a new stick', 'Reset this', 'Remove', 'Check PC',
                    'tc_mode='):
            self.assertNotIn(old, text)
        # P313: the PC's own disk has "Reset this thin client" and "Make a new stick" again, nothing else of the old
        text = ''.join(t for _, t in SD.desktop_entries({'slot': 'A'}, {}, 'x', 'ABCD-1234').values())
        text += ''.join(t for _, t in SD.stick_entries({'slot': 'A'}, {}, 'x', case='disk').values())
        for old in ('Erase this PC', 'Install on this PC', 'Remove', 'Check PC', 'Thin client menu', 'tc_menu=',
                    'tc_mode=install', 'tc_mode=erase', 'tc_mode=remove', 'tc_mode=check'):
            self.assertNotIn(old, text)
        for gone in ('stick_tools', 'desktop_tools', 'once_entry', 'efi_once', 'ONCE_ID'):
            self.assertFalse(hasattr(SD, gone), gone)

    def test_a_desktops_wait_goes_on_its_line(self):
        # thinclient-menu-generator: a screen that only timed out (the admin's wait) does not open our menu
        self.assertIn(' tc_wait=5', SD.desktop_entries({'slot': 'A'}, {}, 'x', 'ABCD-1234', wait=5)['tc-z1-good-A'][1])
        self.assertNotIn('tc_wait', SD.desktop_entries({'slot': 'A'}, {}, 'x', 'ABCD-1234')['tc-z1-good-A'][1])
        self.assertIn('tc_wait', SD.OWN_KEYS)
        self.assertIn('tc_menu', SD.OWN_KEYS)

    def test_other_systems_are_still_found_for_the_admins_other_default(self):
        with tempfile.TemporaryDirectory() as esp:
            os.makedirs(os.path.join(esp, 'EFI', 'Microsoft', 'Boot'))
            Path(esp, 'EFI', 'Microsoft', 'Boot', 'bootmgfw.efi').write_bytes(b'w')
            os.makedirs(os.path.join(esp, 'EFI', 'ubuntu'))
            Path(esp, 'EFI', 'ubuntu', 'shimx64.efi').write_bytes(b's')
            titles = [t for _, t in SD.other_entries(esp).values()]
        self.assertEqual(sorted(re.search(r'title (.*)', t).group(1) for t in titles), ['Linux', 'Windows'])

    def test_several_linux_loaders_are_told_apart(self):
        with tempfile.TemporaryDirectory() as esp:
            for name in ('ubuntu', 'fedora'):
                os.makedirs(os.path.join(esp, 'EFI', name))
                Path(esp, 'EFI', name, 'grubx64.efi').write_bytes(b'g')
            titles = sorted(re.search(r'title (.*)', t).group(1) for _, t in SD.other_entries(esp).values())
        self.assertEqual(titles, ['Linux (fedora)', 'Linux (ubuntu)'])


class RunningSystem(unittest.TestCase):
    """thinclient-stick writes the menu for the case the PC is in, at every good start (an update included)."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def stick(self, cmdline='boot=live tc_slot=A\n'):
        mod = load('thinclient-stick', cmdline)
        efi = self.root / 'TC_EFI'
        (efi / 'EFI/debian').mkdir(parents=True, exist_ok=True)
        mod.write_state(str(efi / 'EFI/debian/grubenv'), {'slot': 'A'})

        @contextlib.contextmanager
        def mounted(label, rw=True):
            folder = self.root / label
            folder.mkdir(exist_ok=True)
            yield str(folder)
        patch = mock.patch.object(mod, 'mounted', mounted)
        patch.start()
        self.addCleanup(patch.stop)
        return mod

    def test_a_disk_written_by_erase_and_install_gets_the_thin_client_only_menu(self):
        mod = self.stick()
        with mock.patch.object(mod, 'running_disk', return_value='/dev/sda'), \
                mock.patch.object(mod, 'fixed_disk', return_value=True):
            self.assertEqual(mod.boot_case(), 'disk')
            mod.grub_menu_files()
            state = mod.read_state(str(self.root / 'TC_EFI/EFI/debian/grubenv'))
            self.assertEqual(state.get('tc_case'), 'disk')
            _slots, entries, _ = mod.sd_wanted(state, 'stick', wait=5)
            conf = mod.sd_conf(state, 'stick', {})
        # P313: the PC's own disk with the thin client only shows the whole list for the admin's wait
        self.assertEqual(sorted(entries), ['tc-m0-makestick', 'tc-m1-reset', 'tc-z1-good-A'])
        self.assertIn('\ntitle Thin client', entries['tc-z1-good-A'][1])
        self.assertIn(' tc_list=1 tc_wait=5', entries['tc-z1-good-A'][1])
        self.assertIn('\ntimeout 5\ndefault tc-z*\n', conf)

    def lsblk(self, tran):
        def run(cmd, check=True):
            out = tran + '\n' if cmd[:3] == ['lsblk', '-ndo', 'TRAN'] else 'sda\n'
            return mock.Mock(returncode=0, stdout=out, stderr='')
        return run

    def test_the_reports_system_line_says_where_the_pc_really_started_from(self):
        # owner, 19 December 2026 ("go, add it to this update"): an old PC whose thin client is on its own SATA disk
        # was reported as "running stick slot B"; the same check as the start menu's "Started from:" line now
        mod = self.stick('boot=live tc_slot=B\n')
        with mock.patch.object(mod, 'running_disk', return_value='/dev/sda'), \
                mock.patch.object(mod, 'fixed_disk', return_value=True), \
                mock.patch.object(mod, 'run', side_effect=self.lsblk('sata')):
            self.assertEqual(mod.running_line('B'), "running: installed on this PC's disk (SATA), slot B")
        mod = self.stick('boot=live tc_slot=A\n')
        with mock.patch.object(mod, 'running_disk', return_value='/dev/nvme0n1'), \
                mock.patch.object(mod, 'fixed_disk', return_value=True), \
                mock.patch.object(mod, 'run', side_effect=self.lsblk('nvme')):
            self.assertEqual(mod.running_line('A'), "running: installed on this PC's disk (NVMe), slot A")
        mod = self.stick('boot=live tc_slot=A\n')
        with mock.patch.object(mod, 'running_disk', return_value='/dev/sdb'), \
                mock.patch.object(mod, 'fixed_disk', return_value=False):
            self.assertEqual(mod.running_line('A'), 'running: USB stick, slot A')
        mod = self.stick('boot=live tc_slot=A\n')
        with mock.patch.object(mod, 'running_disk', return_value='/dev/vda'), \
                mock.patch.object(mod, 'fixed_disk', return_value=True), \
                mock.patch.object(mod, 'run', side_effect=self.lsblk('')):
            self.assertEqual(mod.running_line('A'), "running: installed on this PC's disk, slot A")
        mod = self.stick('boot=live tc_slot=B tc_route=desktop\n')
        with mock.patch.object(mod, 'data_device', return_value='/dev/sda4'), \
                mock.patch.object(mod, 'run', side_effect=self.lsblk('sata')):
            self.assertEqual(mod.running_line('B'), "running: installed on this PC's disk (SATA), slot B",
                             'a desktop next to another system: the same two forms only (owner, 19 December 2026)')

    def test_the_status_keeps_each_slots_version(self):
        mod = self.stick('boot=live tc_slot=B\n')
        mod.write_state(str(self.root / 'TC_EFI/EFI/debian/grubenv'),
                        {'slot': 'B', 'version_a': '20261218-01d5e0b', 'version_b': '20261219-635a278'})
        printed = []
        line = "running: installed on this PC's disk (SATA), slot B"
        with mock.patch.object(mod, 'running_line', return_value=line), \
                mock.patch.object(mod, 'state_label', return_value='TC_EFI'), \
                mock.patch.object(mod, 'state_path', side_effect=lambda f: os.path.join(f, 'EFI/debian/grubenv')), \
                mock.patch.object(mod, 'loader_running', return_value='grub'), \
                mock.patch.object(mod, 'verify_result', return_value={}), \
                mock.patch.object(mod, 'fetched_line', return_value='-'), \
                mock.patch('builtins.print', lambda *a, **k: printed.append(' '.join(map(str, a)))):
            mod.status()
        self.assertEqual(printed[0], "running: installed on this PC's disk (SATA), slot B")
        self.assertIn('20261218-01d5e0b', printed[1])
        self.assertIn('20261219-635a278', printed[1])

    def test_a_desktop_moving_from_grub_calls_its_way_back_by_where_it_started(self):
        # P266: every line that starts the thin client had one name; P296: it says where the PC started from, the
        # desktop's GRUB way back too.
        mod = self.stick()
        with mock.patch.object(mod, 'slot_info', return_value=('v1', 'boot=live', SD.BOOT_NAME)), \
                mock.patch.object(mod, 'other_systems', return_value=[]):
            _slots, _entries, esp = mod.sd_wanted({'slot': 'A', 'sdboot': 'trial'}, 'desktop', 'ABCD-1234')
        self.assertIn('\ntitle Started from: this PC (installed thin client)\n', esp['tc-z0-grub'][1])
        self.assertNotIn('(GRUB)', esp['tc-z0-grub'][1])

    def test_a_stick_keeps_its_menu_and_no_case_key(self):
        mod = self.stick()
        with mock.patch.object(mod, 'running_disk', return_value='/dev/sdb'), \
                mock.patch.object(mod, 'fixed_disk', return_value=False), \
                mock.patch.object(mod, 'installed_here', return_value=False):
            mod.grub_menu_files()
            state = mod.read_state(str(self.root / 'TC_EFI/EFI/debian/grubenv'))
            self.assertNotIn('tc_case', state)
            _slots, entries, _ = mod.sd_wanted(state, 'stick')
        self.assertEqual(sorted(entries), ['tc-z1-good-A'], 'P296: the tools are our menu\'s')
        self.assertIn('\ntitle Started from: USB stick\n', entries['tc-z1-good-A'][1])

    def test_installed_here_reads_the_firmware_entries(self):
        mod = self.stick()
        listing = ('BootOrder: 0003,0000\nBoot0000* Windows Boot Manager\tHD(1,GPT,' + WIN + ',0x800,0x32000)/'
                   'File(\\EFI\\Microsoft\\Boot\\bootmgfw.efi)\nBoot0003* Thin Client\tHD(1,GPT,' + WIN2 +
                   ',0x800,0x32000)/File(\\EFI\\thinclient\\shimx64.efi)\n')
        mod.EFIVARS = str(self.root)
        with mock.patch.object(mod, 'efibootmgr', return_value=listing), \
                mock.patch.object(mod, 'partuuid_disk', return_value='/dev/nvme0n1'), \
                mock.patch.object(mod, 'fixed_disk', return_value=True):
            self.assertTrue(mod.installed_here())
        mod._found.clear()
        with mock.patch.object(mod, 'efibootmgr', return_value=listing.replace('thinclient', 'ubuntu')):
            self.assertFalse(mod.installed_here())

    def test_a_desktops_grub_lines_follow_the_systems_found(self):
        mod = self.stick('boot=live tc_slot=A tc_route=desktop tc_data=ABCD-1234\n')
        systems = [{'name': 'Windows', 'key': WIN}, {'name': 'Linux', 'key': LNX}]
        with mock.patch.object(mod, 'other_systems', return_value=systems):
            mod.grub_menu_files()
        text = (self.root / 'TC_DATA' / mod.MENU_EXTRA).read_text(encoding='utf-8')
        calls = [line for line in text.splitlines() if not line.startswith('#')]
        self.assertEqual(calls, [], 'the P274 update: the "Remove" lines are the stick\'s')
        with mock.patch.object(mod, 'other_systems', return_value=[]):
            mod.grub_menu_files()
        text = (self.root / 'TC_DATA' / mod.MENU_EXTRA).read_text(encoding='utf-8')
        self.assertEqual([line for line in text.splitlines() if not line.startswith('#')], [], 'thin client only')

    def test_the_good_mark_writes_the_menu_files_and_never_stops_on_them(self):
        text = (SBIN / 'thinclient-stick').read_text(encoding='utf-8')
        good = text.split('\ndef good():')[1].split('\ndef ')[0]
        self.assertIn('grub_menu_files()', good)
        self.assertIn("print(f'start menu files not written: {exc}'", good)


class DesktopGrubMenu(unittest.TestCase):
    def setUp(self):
        self.cfg = (MODULE / 'templates/desktop-grub.cfg').read_text(encoding='utf-8')

    def test_the_shift_menu_order(self):
        others = self.cfg.split('function tc_others {')[1].split('\nfunction tc_tools {')[0]
        positions = [others.index(s) for s in ('menuentry "Windows"', 'menuentry "$tctitle"',
                                               'source ($tcroot)/menu-extra.cfg')]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn('menuentry "Make a new stick"', others, 'P296: our own menu\'s line')
        self.assertNotIn('menuentry "Reset this thin client"', others, 'P296: our own menu\'s line')

    def test_the_screen_shown_for_a_wait_lists_the_agreed_lines(self):
        """P313 (owner, 20 December 2026): "Thin client (v1.N)" (the default), Windows (or the other system), "Reset this
        thin client", "Make a new stick"; the same words as systemd-boot's list; no hotkey; the hidden screen as before."""
        code = '\n'.join(line for line in self.cfg.splitlines() if not line.lstrip().startswith('#'))
        hidden, shown = code.split('if [ -n "$tchidden" ]; then\nsubmenu ')[1].split('\nelse\n')
        self.assertIn('"$tcstarted" --hotkey " " --id thinclient {', hidden, 'wait 0: Space opens our menu, unchanged')
        self.assertIn('    set tcmenu=tc_menu=1', hidden)
        self.assertNotIn('tc_tools', hidden)
        self.assertEqual(shown.strip(), 'set tcmenu=tc_list=1\ntc_thinclient\ntc_others\ntc_tools\nfi')
        self.assertIn('if [ -z "$tchidden" ]; then\n  if [ -n "$tcshort" ]; then set tcstarted="Thin client ($tcshort)"; '
                      'else set tcstarted="Thin client"; fi\nfi', code)
        self.assertNotIn('--hotkey', code.replace('submenu "$tcstarted" --hotkey " "', ''), 'only the hidden submenu')
        self.assertIn('set default=0', code)
        tools = code.split('function tc_tools {')[1].split('\n}\n')[0]
        titles = re.findall(r'menuentry "([^"]+)"', tools)
        self.assertEqual(titles, [SD.TITLE_RESET, SD.TITLE_MAKESTICK], 'the words of systemd-boot\'s list')
        self.assertEqual(SD.shown_title(''), 'Thin client')
        self.assertEqual(SD.shown_title('v1.13'), 'Thin client (v1.13)')
        for mode in ('reset', 'makestick'):
            line = next(l for l in tools.splitlines() if f'tc_mode={mode} ' in l)
            self.assertIn('linux /$tcgood/vmlinuz @CMDLINE@ toram live-media=/dev/disk/by-uuid/@DATA_UUID@ '
                          'live-media-path=/$tcgood tc_route=desktop tc_data=@DATA_UUID@ '
                          f'tc_mode={mode} tc_check=$tccheck systemd.unit=thinclient-install.target '
                          'vt.global_cursor_default=1; then', line)
            self.assertNotIn('tc_slot', line)
        # the same arguments as systemd-boot's tool lines on a desktop (tcsdboot.desktop_entries)
        sd = SD.desktop_entries({'slot': 'A'}, {'A': 'boot=live'}, 'x', 'ABCD-1234')[SD.RESET_ID][1]
        self.assertIn('toram live-media=/dev/disk/by-uuid/ABCD-1234 live-media-path=/live tc_route=desktop '
                      'tc_data=ABCD-1234 tc_mode=reset tc_check=A systemd.unit=thinclient-install.target '
                      'vt.global_cursor_default=1', sd)

    def test_the_remove_lines_start_the_good_slot_in_remove_mode(self):
        self.assertIn('menuentry "Remove the thin client from this PC" --id tc-removetc', self.cfg)
        body = self.cfg.split('function tc_remove_os {')[1].split('\n}\n')[0]
        self.assertIn('tc_mode=remove tc_os=$2 tc_check=$tccheck systemd.unit=thinclient-install.target', body)
        self.assertIn('live-media-path=/$tcgood', body, 'from the good slot, never a trial')
        self.assertNotIn('tc_slot', body)

    def test_a_failed_removal_shows_the_menu_once(self):
        self.assertIn('if [ -n "$menu_once" ]; then\n  set timeout=30', self.cfg)
        self.assertIn('save_env -f ($tcroot)/grubenv menu_once', self.cfg)


class RemoveSystem(unittest.TestCase):
    """thinclient-remove-system: the agreed screens, ERASE twice, only that system's parts."""

    def setUp(self):
        self.mod = load('thinclient-remove-system', f'boot=live tc_route=desktop tc_mode=remove tc_os={WIN}\n')
        self.disk = windows_pc()
        self.calls = []
        self.said = []

        class Done:
            def __init__(self, out=''):
                self.stdout, self.returncode = out, 0

        def run(command, check=True):
            self.calls.append(command)
            if command[:2] == ['lsblk', '-ndo']:
                return Done('nvme0n1\n')
            return Done('')
        patches = [mock.patch.object(self.mod, 'run', run),
                   mock.patch.object(self.mod, 'devices', return_value=[self.disk]),
                   mock.patch.object(self.mod.tcothers, 'find',
                                     side_effect=lambda devs, run, look=None: REAL_FIND(
                                         devs, run, looks({'/dev/nvme0n1p3': WINDOWS}))),
                   mock.patch.object(self.mod, 'say', lambda text='': self.said.append(text))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.mod.EFIVARS = str(Path(tempfile.mkdtemp()) / 'none')

    def answers(self, *replies):
        prompts = []
        replies = list(replies)

        def ask(prompt):
            prompts.append(prompt)
            return replies.pop(0) if replies else ''
        return prompts, mock.patch.object(self.mod, 'ask', ask)

    def changed(self):
        return [c for c in self.calls if c[0] in ('wipefs', 'sgdisk', 'efibootmgr', 'partx')]

    def test_any_other_answer_than_erase_changes_nothing(self):
        for replies in (('',), ('erase',), ('ERASE', ''), ('ERASE', 'yes')):
            self.calls.clear()
            _prompts, patch = self.answers(*replies)
            with patch:
                self.assertEqual(self.mod.main(), self.mod.STOPPED, replies)
            self.assertEqual(self.changed(), [], replies)

    def test_the_agreed_texts_and_erase_twice(self):
        prompts, patch = self.answers('ERASE', 'ERASE', '')
        with patch:
            self.assertEqual(self.mod.main(), 0)
        plain = [re.sub(r'\033\[[0-9;]*[A-Za-z]', '', t) for t in self.said]
        self.assertIn('Remove Windows from this PC.', plain)
        self.assertIn('WARNING: this erases Windows and everything stored in it: programs, files, documents. '
                      'This cannot be undone.', plain)
        self.assertIn('The thin client stays and keeps working.', plain)
        self.assertIn('Last check. Windows and all its files will be erased now. This cannot be undone.', plain)
        self.assertIn('Make sure nothing on Windows is still needed.', plain)
        self.assertIn('Removing Windows… about 1 minute. Don\'t switch off the PC.', plain)
        self.assertIn('Done. Windows is removed. Press Enter to restart the PC.', plain)
        self.assertEqual(prompts[:2], ['type ERASE: next · Enter: stop  ',
                                       'type ERASE again: go ahead · Enter: stop  '])
        wiped = [c[-1] for c in self.calls if c[0] == 'wipefs']
        self.assertEqual(wiped, ['/dev/nvme0n1p3', '/dev/nvme0n1p2', '/dev/nvme0n1p4'])
        deleted = [c[2] for c in self.calls if c[0] == 'sgdisk']
        self.assertEqual(deleted, ['3', '2', '4'], 'never the EFI partition (1) or TC_DATA (5)')
        self.assertFalse(any('/dev/' not in ' '.join(map(str, c)) and c[0] == 'sgdisk' for c in self.calls))
        self.assertFalse(any('nvme0n1p' in t for t in plain), 'device names stay off the screen')

    def test_a_system_not_found_fails_with_the_agreed_text_and_changes_nothing(self):
        self.mod = load('thinclient-remove-system', 'boot=live tc_mode=remove tc_os=' + WIN2 + '\n')
        with mock.patch.object(self.mod, 'run', lambda c, check=True: self.fail('nothing run')), \
                mock.patch.object(self.mod, 'devices', return_value=[self.disk]), \
                mock.patch.object(self.mod.tcothers, 'find', return_value=[]), \
                mock.patch.object(self.mod, 'say', lambda text='': self.said.append(text)), \
                mock.patch.object(self.mod, 'ask', return_value=''):
            self.assertEqual(self.mod.main(), self.mod.FAILED)
        self.assertIn('The other system on this PC could not be removed. The thin client still works.', self.said)
        self.assertEqual(self.mod.MENU_ONCE, [1], 'back to the menu at the next start')

    def test_a_partition_that_changed_since_it_was_found_stops_before_anything(self):
        changed = windows_pc()
        changed['children'][2]['partuuid'] = WIN2
        prompts, patch = self.answers('ERASE', 'ERASE', '')
        with patch, mock.patch.object(self.mod, 'devices', side_effect=[[self.disk], [changed]]):
            self.assertEqual(self.mod.main(), self.mod.FAILED)
        self.assertEqual(self.changed(), [])
        self.assertIn('Windows could not be removed. The thin client still works.', self.said)

    def test_a_mounted_partition_is_never_removed(self):
        self.disk['children'][3]['mountpoints'] = ['/somewhere']
        found = REAL_FIND([self.disk], run=None, look=looks({'/dev/nvme0n1p3': WINDOWS}))
        self.assertNotIn('/dev/nvme0n1p4', [p['path'] for p in tcothers.plan(found[0], found)['parts']])


class InstallHandsOver(unittest.TestCase):
    def test_remove_with_a_system_goes_to_its_own_program_and_back_to_the_menu_when_it_failed(self):
        mod = load('thinclient-install', f'boot=live tc_mode=remove tc_route=desktop tc_os={WIN}\n')
        restarts = []

        class Done:
            returncode = 3
        with mock.patch.object(mod.subprocess, 'run', return_value=Done()) as ran, \
                mock.patch.object(mod, 'restart_after', lambda medium, menu=False: restarts.append(menu)):
            self.assertEqual(mod.main(), 3)
        self.assertEqual(ran.call_args[0][0], [mod.REMOVE_SYSTEM])
        self.assertEqual(restarts, [True])

    def test_a_desktop_removes_only_itself_and_only_with_another_system_left(self):
        mod = load('thinclient-install', 'boot=live tc_mode=remove tc_route=desktop tc_data=ABCD-1234\n')
        setup = {'record': {'data_uuid': 'abcd-1234'}, 'bitlocker': False, 'part': {}, 'disk': {}}
        other = {'record': {'data_uuid': 'ffff-0000'}}
        with mock.patch.object(mod, 'find_setups', return_value=[other, setup]) as setups, \
                mock.patch.object(mod, 'other_devices', return_value=[]), \
                mock.patch.object(mod.tcothers, 'find', return_value=[]), \
                mock.patch.object(mod, 'remove_setup', side_effect=AssertionError('not removed')):
            self.assertEqual(mod.do_remove_self([], '/b'), 1)
        self.assertEqual(setups.call_args[0][1], '', 'the started-from disk is looked at here')
        with mock.patch.object(mod, 'find_setups', return_value=[other, setup]), \
                mock.patch.object(mod, 'other_devices', return_value=[]), \
                mock.patch.object(mod.tcothers, 'find', return_value=[{'name': 'Windows'}]), \
                mock.patch.object(mod, 'remove_setup', return_value=0) as removed:
            self.assertEqual(mod.do_remove_self([], '/b'), 0)
        self.assertIs(removed.call_args[0][0], setup)

    def test_a_desktop_looks_for_the_other_system_with_the_columns_tcothers_needs(self):
        """16 December 2026, virtual PC: thinclient-install's own lsblk columns have no PARTUUID, so tcothers.find()
        skipped every partition and the desktop next to Windows said "This PC has no other system to start"."""
        mod = load('thinclient-install', 'boot=live tc_mode=remove tc_route=desktop tc_data=ABCD-1234\n')
        setup = {'record': {'data_uuid': 'abcd-1234'}, 'bitlocker': False, 'part': {}, 'disk': {}}
        asked = []

        class Out:
            stdout = '{"blockdevices": [{"path": "/dev/nvme0n1"}]}'

        def run(command, check=True):
            asked.append(command)
            return Out()

        def find(devices, run_):
            self.assertEqual(devices, [{'path': '/dev/nvme0n1'}])
            return [{'name': 'Windows'}]
        with mock.patch.object(mod, 'run', run), mock.patch.object(mod, 'find_setups', return_value=[setup]), \
                mock.patch.object(mod.tcothers, 'find', find), \
                mock.patch.object(mod, 'remove_setup', return_value=0) as removed:
            self.assertEqual(mod.do_remove_self([{'path': '/dev/nvme0n1', 'children': []}], '/b'), 0)
        self.assertEqual(asked, [tcothers.LSBLK])
        for column in ('PARTUUID', 'RM', 'MOUNTPOINTS'):
            self.assertIn(column, tcothers.LSBLK[-1])
        self.assertIs(removed.call_args[0][0], setup)

    def test_install_and_remove_never_offer_the_disk_the_pc_started_from(self):
        mod = load('thinclient-install', 'boot=live tc_mode=install\n')
        disks = [{'path': '/dev/sda', 'type': 'disk', 'children': []},
                 {'path': '/dev/nvme0n1', 'type': 'disk', 'children': []}]
        self.assertEqual([d['path'] for d in mod.candidates(disks, '/dev/nvme0n1')], ['/dev/sda'])

    def test_the_image_carries_the_uninstaller_for_a_desktops_own_removal(self):
        sys.path.insert(0, str(MODULE))
        import thinclient
        self.assertEqual(thinclient.SELF_UNINSTALL, 'usr/local/share/thinclient/linux/uninstall-thinclient.sh')
        mod = load('thinclient-install', 'boot=live tc_mode=remove\n')
        self.assertEqual(mod.SELF_BUNDLE + '/linux/uninstall-thinclient.sh', '/' + thinclient.SELF_UNINSTALL)
        self.assertIn('thinclient-remove-system', (MODULE / 'customize.sh').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
