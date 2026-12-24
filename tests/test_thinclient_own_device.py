"""P274 (owner, 16 December 2026: "Into this update"): every start uses only the partitions of the device it started
from. Thin-client sticks and erase-installed PC disks share partition names; the loaders now say which EFI partition
they started from, the start-up image takes the slot of that disk, and the running system finds every other partition
on the disk of the slot it runs from (tcown.py). Sticks written from the image get partition IDs of their own once.

Written with AI assistance (Claude Code).
"""
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations/thinclient'
LIB = MODULE / 'rootfs/usr/local/lib/thinclient'
SBIN = MODULE / 'rootfs/usr/local/sbin'
LIVE_STEP = MODULE / 'rootfs/usr/lib/live/boot/0032-thinclient-own-device'
VERIFY_STEP = MODULE / 'rootfs/usr/lib/live/boot/0031-thinclient-verify'
sys.path.insert(0, str(LIB))
import tcown  # noqa: E402
import tcsdboot  # noqa: E402

ESP = '11111111-2222-3333-4444-555555555555'
NAMES = ['TC_EFI', 'TC_A', 'TC_B', 'TC_DATA', 'TC_VAULT', 'TC_INSTALL']


def can_link():
    with tempfile.TemporaryDirectory() as folder:
        try:
            os.symlink(folder, os.path.join(folder, 'x'))
            return True
        except (OSError, NotImplementedError):
            return False


def fake_sys(base, disks):
    """A /sys/class/block of its own: disks = {'sdb': ['TC_EFI', 'TC_A', ...]} -> partitions sdb1, sdb2..."""
    sys_block = os.path.join(base, 'sys')
    devices = os.path.join(base, 'devices')
    os.makedirs(sys_block)
    for disk, names in disks.items():
        os.makedirs(os.path.join(devices, disk))
        os.symlink(os.path.join(devices, disk), os.path.join(sys_block, disk))
        for number, name in enumerate(names, 1):
            part = f'{disk}p{number}' if disk[-1].isdigit() else f'{disk}{number}'
            folder = os.path.join(devices, disk, part)
            os.makedirs(folder)
            Path(folder, 'partition').write_text(f'{number}\n', encoding='ascii')
            Path(folder, 'uevent').write_text(f'MAJOR=8\nMINOR={number}\nDEVNAME={part}\nDEVTYPE=partition\n'
                                              f'PARTN={number}\nPARTNAME={name}\n', encoding='ascii')
            os.symlink(folder, os.path.join(sys_block, part))
    return sys_block


@unittest.skipUnless(can_link(), 'needs symbolic links')
class RunningSystem(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # The stick (sdc) and the PC's erase-installed disk (sda) carry the same names.
        self.sys = fake_sys(self.tmp, {'sda': NAMES, 'sdc': NAMES, 'nvme0n1': ['EFI system partition', 'Windows']})
        self.mounts = os.path.join(self.tmp, 'mounts')

    def mounted(self, device):
        Path(self.mounts).write_text(f'/dev/sda4 /run/thinclient-data ext4 rw 0 0\n{device} /run/live/medium ext4 ro 0 0\n',
                                     encoding='ascii')

    def own(self, label):
        return tcown.own_partition(label, '/run/live/medium', self.mounts, self.sys)

    def test_every_partition_comes_from_the_disk_the_slot_is_on(self):
        self.mounted('/dev/sdc3')   # started from the stick's slot B
        self.assertEqual(tcown.own_disk('/run/live/medium', self.mounts, self.sys), '/dev/sdc')
        for number, name in enumerate(NAMES, 1):
            self.assertEqual(self.own(name), f'/dev/sdc{number}', name)
        self.mounted('/dev/sda2')   # the erase-installed disk, the stick left in
        self.assertEqual(self.own('TC_DATA'), '/dev/sda4')
        self.assertEqual(self.own('TC_VAULT'), '/dev/sda5')

    def test_a_name_this_disk_lacks_is_never_taken_from_another(self):
        self.mounted('/dev/nvme0n1p2')
        self.assertEqual(self.own('TC_DATA'), '')
        self.assertEqual(tcown.partitions('nvme0n1', self.sys), {'EFI system partition': '/dev/nvme0n1p1',
                                                                 'Windows': '/dev/nvme0n1p2'})

    def test_without_a_known_start_disk_the_name_as_before(self):
        Path(self.mounts).write_text('tmpfs /run tmpfs rw 0 0\n', encoding='ascii')
        self.assertEqual(self.own('TC_DATA'), '/dev/disk/by-label/TC_DATA')
        self.assertEqual(self.own('TC_VAULT'), '/dev/disk/by-partlabel/TC_VAULT', 'raw: by its partition name')
        self.assertEqual(tcown.own_disk('/run/live/medium', self.mounts, self.sys), '')
        self.mounted('/dev/loop0')   # not a partition (an office desktop copied into memory)
        self.assertEqual(self.own('TC_EFI'), '/dev/disk/by-label/TC_EFI')


def gpt_image(path, names, sector=512, sectors=4096, entries=128):
    """A small disk image with a protective MBR (with start code), a GPT and its backup, as sgdisk writes them."""
    entry_size = 128
    table_sectors = entries * entry_size // sector
    last = sectors - 1
    table = bytearray(entries * entry_size)
    start = 2048 // (sector // 512)
    for i, name in enumerate(names):
        at = i * entry_size
        table[at:at + 16] = uuid.UUID('0fc63daf-8483-4772-8e79-3d69d8477de4').bytes_le
        table[at + 16:at + 32] = uuid.uuid4().bytes_le
        struct.pack_into('<QQQ', table, at + 32, start + i * 100, start + i * 100 + 99, 1 << 60 if i == 5 else 0)
        table[at + 56:at + 56 + 72] = name.encode('utf-16-le').ljust(72, b'\0')
    table = bytes(table)
    disk = uuid.uuid4().bytes_le

    def header(current, backup, entries_lba):
        blob = bytearray(92)
        blob[:8] = b'EFI PART'
        struct.pack_into('<IIII', blob, 8, 0x00010000, 92, 0, 0)
        struct.pack_into('<QQQQ', blob, 24, current, backup, 2 + table_sectors, last - 1 - table_sectors)
        blob[56:72] = disk
        struct.pack_into('<QIII', blob, 72, entries_lba, entries, entry_size, zlib.crc32(table) & 0xffffffff)
        struct.pack_into('<I', blob, 16, zlib.crc32(bytes(blob)) & 0xffffffff)
        return bytes(blob).ljust(sector, b'\0')

    with open(path, 'wb') as handle:
        handle.truncate(sectors * sector)
        mbr = bytearray(sector)
        mbr[:440] = b'\xeb\x63' + b'G' * 438   # GRUB's start code stands in
        mbr[446:462] = bytes([0x80, 0, 2, 0, 0xee, 0xff, 0xff, 0xff]) + struct.pack('<II', 1, sectors - 1)
        mbr[510:512] = b'\x55\xaa'
        handle.write(mbr)
        handle.seek(sector)
        handle.write(header(1, last, 2))
        handle.seek(2 * sector)
        handle.write(table)
        handle.seek((last - table_sectors) * sector)
        handle.write(table)
        handle.seek(last * sector)
        handle.write(header(last, 1, last - table_sectors))


class NewIds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.image = os.path.join(self.tmp, 'stick.img')
        gpt_image(self.image, NAMES)

    def check_whole(self, sector=512):
        with open(self.image, 'rb') as handle:
            blob = handle.read()
        primary = tcown._header(blob[sector:2 * sector])
        backup = tcown._header(blob[primary['backup'] * sector:(primary['backup'] + 1) * sector])
        self.assertTrue(primary and backup, 'both headers whole, with their checksums')
        length = primary['count'] * primary['entry_size']
        first = blob[primary['entries'] * sector:primary['entries'] * sector + length]
        second = blob[backup['entries'] * sector:backup['entries'] * sector + length]
        self.assertEqual(first, second)
        self.assertEqual(zlib.crc32(first) & 0xffffffff, primary['entries_crc'])
        self.assertEqual(blob[sector + 56:sector + 72], blob[primary['backup'] * sector + 56:primary['backup'] * sector + 72])
        return blob, first

    def test_new_guids_everything_else_as_it_was(self):
        before_blob, before_table = self.check_whole()
        old, new = tcown.new_ids(self.image)
        self.assertEqual(len(old[1]), 6)
        self.assertEqual(len(new[1]), 6)
        self.assertNotEqual(old[0], new[0], 'the disk ID')
        self.assertFalse(set(old[1]) & set(new[1]), 'every partition ID')
        self.assertEqual(len(set(new[1])), 6)
        after_blob, after_table = self.check_whole()
        self.assertEqual(after_blob[:512], before_blob[:512], 'the protective MBR and its start code')
        for i in range(6):
            at = i * 128
            self.assertEqual(after_table[at:at + 16], before_table[at:at + 16], 'type')
            self.assertEqual(after_table[at + 32:at + 128], before_table[at + 32:at + 128], 'place, attributes, name')
        self.assertEqual(after_table[6 * 128:], before_table[6 * 128:], 'unused entries stay empty')

    def test_two_copies_of_one_image_differ_afterwards(self):
        copy = os.path.join(self.tmp, 'second.img')
        shutil.copy(self.image, copy)
        self.assertEqual(tcown.read_ids(self.image), tcown.read_ids(copy))
        tcown.new_ids(self.image)
        tcown.new_ids(copy)
        self.assertFalse(set(tcown.read_ids(self.image)[1]) & set(tcown.read_ids(copy)[1]))

    def test_a_damaged_table_is_left_alone(self):
        with open(self.image, 'r+b') as handle:
            handle.seek(4095 * 512 + 40)
            handle.write(b'\xff')   # the backup header's checksum no longer matches
        with open(self.image, 'rb') as handle:
            before = handle.read()
        with self.assertRaises(ValueError):
            tcown.new_ids(self.image)
        with open(self.image, 'rb') as handle:
            self.assertEqual(handle.read(), before)
        with open(self.image, 'r+b') as handle:
            handle.seek(512)
            handle.write(b'NOT GPT!')
        self.assertIsNone(tcown.read_ids(self.image))


def sh():
    return shutil.which('sh') or shutil.which('dash') or shutil.which('bash')


@unittest.skipUnless(sh() and can_link() and os.name != 'nt', 'needs a POSIX shell and symbolic links')
class StartUpImage(unittest.TestCase):
    """0032-thinclient-own-device under a POSIX shell, with its own fake kernel lists."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sys = fake_sys(self.tmp, {'sda': NAMES, 'sdb': NAMES})
        self.byid = os.path.join(self.tmp, 'by-partuuid')
        os.makedirs(self.byid)
        os.makedirs(os.path.join(self.tmp, 'dev'))
        for part in ('sda1', 'sdb1'):
            Path(self.tmp, 'dev', part).write_text('', encoding='ascii')
        self.efi = os.path.join(self.tmp, 'efi')
        os.makedirs(os.path.join(self.efi, 'efivars'))
        self.run_dir = os.path.join(self.tmp, 'run')

    def link(self, part):
        os.symlink(os.path.join(self.tmp, 'dev', part), os.path.join(self.byid, ESP))

    def start(self, cmdline, media='/dev/disk/by-label/TC_A'):
        env = dict(os.environ, TC_OWN_SYS=self.sys, TC_OWN_BYID=self.byid, TC_OWN_EFI=self.efi,
                   TC_OWN_RUN=self.run_dir, TC_OWN_WAIT='1')
        script = (f'LIVE_BOOT_CMDLINE="{cmdline}"; LIVE_MEDIA="{media}"; . "{LIVE_STEP}"; Debug; '
                  'echo "media=$LIVE_MEDIA"; echo "disk=$TC_OWN_DISK"; Tc_own_or_label TC_EFI')
        out = subprocess.run([sh(), '-c', script], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        record = Path(self.run_dir, 'thinclient-own-device')
        return out.stdout.split(), record.read_text(encoding='ascii') if record.exists() else ''

    def test_grub_names_its_efi_partition(self):
        self.link('sdb1')
        out, record = self.start(f'boot=live live-media=/dev/disk/by-label/TC_B tc_slot=B tc_esp={ESP.upper()}',
                                 '/dev/disk/by-label/TC_B')
        self.assertEqual(out, ['media=/dev/sdb3', 'disk=sdb', '/dev/sdb1'])
        self.assertIn('result=own\ndisk=sdb\nslot=/dev/sdb3\n', record)
        self.assertIn('loader=grub', record)

    def test_systemd_boot_says_it_in_its_variable(self):
        self.link('sda1')
        Path(self.efi, 'efivars', 'LoaderDevicePartUUID-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f').write_bytes(
            b'\x06\0\0\0' + ESP.upper().encode('utf-16-le') + b'\0\0')
        out, record = self.start('boot=live live-media=/dev/disk/by-label/TC_A tc_mode=erase tc_esp=')
        self.assertEqual(out, ['media=/dev/sda2', 'disk=sda', '/dev/sda1'])
        self.assertIn('loader=sdboot', record)

    def test_by_name_as_before_when_the_loader_says_nothing_or_the_disk_is_not_there(self):
        out, record = self.start('boot=live tc_slot=A')
        self.assertEqual(out, ['media=/dev/disk/by-label/TC_A', 'disk=', '/dev/disk/by-label/TC_EFI'])
        self.assertIn('result=by-name', record)
        out, record = self.start(f'boot=live tc_slot=A tc_esp={ESP}')
        self.assertEqual(out[0], 'media=/dev/disk/by-label/TC_A')
        self.assertIn('not found', record)

    def test_an_office_desktop_and_other_media_are_left_alone(self):
        self.link('sda1')
        out, _ = self.start(f'boot=live tc_route=desktop tc_esp={ESP}', '/dev/disk/by-uuid/ABCD-1234')
        self.assertEqual(out[0], 'media=/dev/disk/by-uuid/ABCD-1234')
        out, _ = self.start(f'boot=live tc_route=desktop tc_esp={ESP}')
        self.assertEqual(out[0], 'media=/dev/disk/by-label/TC_A')

    def test_debug_still_does_what_live_boots_did(self):
        self.link('sda1')
        env = dict(os.environ, TC_OWN_SYS=self.sys, TC_OWN_BYID=self.byid, TC_OWN_EFI=self.efi,
                   TC_OWN_RUN=self.run_dir, TC_OWN_WAIT='1')
        out = subprocess.run([sh(), '-c', f'LIVE_BOOT_CMDLINE="boot=live debug"; . "{LIVE_STEP}"; Debug; echo done'],
                             capture_output=True, text=True, env=env, timeout=30)
        self.assertIn('+ echo done', out.stderr, 'debug on the line still traces')


class Wiring(unittest.TestCase):
    def test_the_step_is_read_after_live_boots_debug_and_the_hook_brings_efivarfs(self):
        self.assertGreater(LIVE_STEP.name, '0010-debug')
        self.assertLess(LIVE_STEP.name, '9990-main.sh')
        hook = (MODULE / 'rootfs/etc/initramfs-tools/hooks/thinclient-verify').read_text(encoding='utf-8')
        self.assertIn('manual_add_modules efivarfs', hook)

    def test_the_image_check_never_mounts_a_namesake(self):
        text = VERIFY_STEP.read_text(encoding='utf-8')
        code = '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('#'))
        self.assertNotIn('/dev/disk/by-label/', code)
        self.assertEqual(code.count('Tc_own_or_label'), 4)

    def test_grub_takes_the_slot_of_its_own_disk_and_says_which(self):
        cfg = (MODULE / 'templates/stick-grub.cfg').read_text(encoding='utf-8')
        kernels = [line for line in cfg.splitlines() if line.strip().startswith('if linux ')]
        # P296: the thin client and its way back while a version is on trial; P313: the PC's own disk's tool lines
        self.assertEqual(len(kernels), 4)
        for line in kernels:
            self.assertIn(' tc_esp=$tcespid', line)
        self.assertIn("regexp --set=1:tcdisk '^\\(([^,)]*),' \"$tcesp\"", cfg)
        self.assertIn('probe --set=tcespid --part-uuid $tcesp', cfg)
        roots = [line.strip() for line in cfg.splitlines() if 'search --no-floppy --label --set=root' in line]
        self.assertTrue(roots)
        for line in roots:
            self.assertTrue(line.startswith('if [ -n "$tcroot_'), line)
        self.assertIn('export slot pick tc_bootset tc_case tcown tcroot_pick tcroot_slot tcespid tctitle tcmenu', cfg)

    def test_the_bios_loader_reads_the_menu_of_the_disk_it_started(self):
        text = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        early = text.split("<<'EARLY'\n")[1].split('\nEARLY\n')[0]
        self.assertIn('-f ($tcboot,gpt1)/EFI/debian/grub.cfg', early)
        self.assertLess(early.index('$tcboot,gpt1'), early.index('search --no-floppy --label'))
        self.assertIn('keystatus regexp probe', text)

    def test_tc_esp_never_reaches_another_menu(self):
        self.assertIn('tc_esp', tcsdboot.OWN_KEYS)
        self.assertEqual(tcsdboot.base_cmdline(f'boot=live quiet tc_esp={ESP} tc_slot=A'), 'boot=live quiet')

    def test_the_running_system_finds_its_partitions_on_its_own_disk(self):
        for name in ('thinclient-stick', 'thinclient-tailnet', 'thinclient-wifi', 'thinclient-settings',
                     'thinclient-reset', 'thinclient-enrol'):
            text = (SBIN / name).read_text(encoding='utf-8')
            code = '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('#'))
            self.assertIn('tcown.own_partition(', code, name)
            self.assertNotIn("'/dev/disk/by-label/TC_DATA'", code, name)
            self.assertNotIn("f'/dev/disk/by-label/TC_{other}'", code, name)


def load_stick():
    import importlib.machinery
    import importlib.util
    os.environ['THINCLIENT_LIB'] = str(LIB)
    loader = importlib.machinery.SourceFileLoader('thinclient_stick_p274', str(SBIN / 'thinclient-stick'))
    spec = importlib.util.spec_from_loader('thinclient_stick_p274', loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class OwnIds(unittest.TestCase):
    def setUp(self):
        self.mod = load_stick()
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / 'EFI/debian').mkdir(parents=True)
        self.env = self.tmp / 'EFI/debian/grubenv'
        self.mod.write_state(str(self.env), {'slot': 'A'})
        self.cmdline = self.tmp / 'cmdline'
        self.cmdline.write_text('boot=live tc_slot=A\n', encoding='utf-8')
        self.mod.CMDLINE = str(self.cmdline)

    def run_it(self, removable=True, disk='/dev/sdc'):
        import contextlib

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.tmp)
        calls = []
        with mock.patch.object(self.mod, 'mounted', mounted), \
                mock.patch.object(self.mod.tcown, 'own_disk', return_value=disk), \
                mock.patch.object(self.mod, 'removable_disk', return_value=removable), \
                mock.patch.object(self.mod.tcown, 'sector_size', return_value=512), \
                mock.patch.object(self.mod.tcown, 'new_ids', side_effect=lambda d, s: calls.append(d) or
                                  (('d0', ['p0']), ('d1', ['p1']))), \
                mock.patch.object(self.mod, 'run', return_value=mock.Mock(stdout='', returncode=0)):
            self.mod.own_ids()
        return calls

    def test_a_stick_gets_its_own_ids_once(self):
        self.assertEqual(self.run_it(), ['/dev/sdc'])
        self.assertEqual(self.mod.read_state(str(self.env)).get('tc_ids'), 'own')
        self.assertEqual(self.run_it(), [], 'once')

    def test_a_pcs_own_disk_a_desktop_and_an_unknown_disk_keep_theirs(self):
        self.assertEqual(self.run_it(removable=False), [])
        self.assertEqual(self.run_it(disk=''), [])
        self.cmdline.write_text('boot=live tc_slot=A tc_route=desktop tc_data=ABCD-1234\n', encoding='utf-8')
        self.assertEqual(self.run_it(), [])
        self.assertNotIn('tc_ids', self.mod.read_state(str(self.env)))

    def test_the_good_mark_does_it_and_never_stops_on_it(self):
        text = (SBIN / 'thinclient-stick').read_text(encoding='utf-8')
        good = text.split('\ndef good():')[1].split('\ndef ')[0]
        self.assertIn('own_ids()', good)
        self.assertLess(good.index('seal_refresh()'), good.index('own_ids()'))


if __name__ == '__main__':
    unittest.main()
