"""P233 (owner, 13 December 2026: "yes build it"): "Erase this PC and install the thin client only". The stick's hidden
menu erases one internal disk and writes a fresh, unapproved thin client onto it with the stick's own layout (P226's
writer). The stick and every removable or USB disk are never listed; disks too small are refused; only ERASE goes
ahead; quick and full erase; a firmware boot entry first on UEFI PCs."""
import contextlib
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
SBIN = MODULE / 'rootfs/usr/local/sbin'
LIB = MODULE / 'rootfs/usr/local/lib/thinclient'
UNITS = MODULE / 'rootfs/etc/systemd/system'
sys.path.insert(0, str(LIB))
import tcsdboot  # noqa: E402

GB = 1000 ** 3
MIB = 1048576


def load(cmdline_text='boot=live tc_mode=erase systemd.unit=thinclient-install.target\n', name='thinclient-erase-install',
         **env):
    sys.dont_write_bytecode = True   # never a compiled copy in the folder that is copied into the image
    folder = Path(tempfile.mkdtemp())
    cmd = folder / 'cmdline'
    cmd.write_text(cmdline_text, encoding='utf-8')
    os.environ['THINCLIENT_CMDLINE'] = str(cmd)
    os.environ['THINCLIENT_SBIN'] = str(SBIN)
    os.environ['THINCLIENT_LIB'] = str(LIB)
    os.environ.update(env)
    loader = importlib.machinery.SourceFileLoader(name.replace('-', '_'), str(SBIN / name))
    spec = importlib.util.spec_from_loader(name.replace('-', '_'), loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def disk(path, size=250 * GB, rm=False, tran='sata', ro=False, parts=(), log_sec=512, pttype='dos', model='WDC WD2500'):
    """parts: (label, fstype, size) per partition."""
    return {'path': path, 'type': 'disk', 'size': size, 'rm': rm, 'tran': tran, 'ro': ro, 'log-sec': log_sec,
            'model': model, 'serial': 'WD-1', 'pttype': pttype, 'mountpoints': [None],
            'children': [{'path': f'{path}{i + 1}', 'type': 'part', 'label': label, 'fstype': fstype, 'size': psize,
                          'partuuid': f'0000000{i + 1}-aaaa-bbbb-cccc-00000000000{i + 1}', 'mountpoints': [None]}
                         for i, (label, fstype, psize) in enumerate(parts)]}


WINDOWS7 = disk('/dev/sda', parts=[('System Reserved', 'ntfs', 100 * 10 ** 6), ('', 'ntfs', 249 * GB)])
STICK = disk('/dev/sdb', size=32 * GB, rm=True, tran='usb', pttype='gpt', model='USB Stick',
             parts=[('TC_EFI', 'vfat', 200 * MIB), ('TC_A', 'ext4', 2560 * MIB), ('TC_B', 'ext4', 2560 * MIB)])


class Listing(unittest.TestCase):
    def setUp(self):
        self.mod = load()
        self.need = self.mod.ms.total_mb(1024) * MIB
        self.sources = {'/dev/sdb'}

    def test_the_stick_it_started_from_is_never_listed(self):
        self.assertFalse(self.mod.listed(STICK, self.sources))
        fixed_twin = dict(STICK, rm=False, tran='sata')   # even when the kernel calls it fixed
        self.assertFalse(self.mod.listed(fixed_twin, self.sources))

    def test_removable_and_usb_disks_are_never_listed(self):
        self.assertFalse(self.mod.listed(disk('/dev/sdc', rm=True, tran='sata'), self.sources))
        self.assertFalse(self.mod.listed(disk('/dev/sdc', rm=False, tran='usb'), self.sources), 'a USB disk called fixed')
        self.assertFalse(self.mod.listed(disk('/dev/sdc', rm='1', tran=None), self.sources))

    def test_internal_disks_are_listed(self):
        for dev in (WINDOWS7, disk('/dev/nvme0n1', tran='nvme'), disk('/dev/sdc', tran='ata'), disk('/dev/vda', tran=None)):
            self.assertTrue(self.mod.listed(dev, self.sources), dev['path'])

    def test_what_is_not_a_disk_is_never_listed(self):
        for path in ('/dev/loop0', '/dev/zram0', '/dev/sr0', '/dev/mmcblk0boot0', '/dev/mmcblk0rpmb'):
            self.assertFalse(self.mod.listed(disk(path), self.sources), path)
        self.assertFalse(self.mod.listed(dict(WINDOWS7, type='part'), self.sources))

    def test_too_small_read_only_in_use_and_odd_sectors_are_refused(self):
        self.assertEqual(self.mod.refusal(WINDOWS7, self.need), '')
        self.assertIn('too small', self.mod.refusal(disk('/dev/sda', size=4 * GB), self.need))
        self.assertIn('read-only', self.mod.refusal(disk('/dev/sda', ro=True), self.need))
        mounted = disk('/dev/sda', parts=[('', 'swap', GB)])
        mounted['children'][0]['mountpoints'] = ['[SWAP]']
        self.assertIn('in use', self.mod.refusal(mounted, self.need))
        self.assertIn('4096 bytes', self.mod.refusal(disk('/dev/sda', log_sec=4096), self.need))

    def test_a_disk_held_by_a_volume_manager_is_refused(self):
        sysfs = Path(tempfile.mkdtemp())
        (sysfs / 'sda/holders').mkdir(parents=True)
        (sysfs / 'sda1/holders/dm-0').mkdir(parents=True)
        with mock.patch.object(self.mod, 'SYSFS', str(sysfs)):
            self.assertIn('volume manager', self.mod.refusal(WINDOWS7, self.need))
            (sysfs / 'sda1/holders/dm-0').rmdir()
            self.assertEqual(self.mod.refusal(WINDOWS7, self.need), '')

    def test_the_screen_lists_internal_disks_with_what_is_on_them_and_never_the_stick(self):
        small = disk('/dev/sdc', size=4 * GB, model='Tiny')
        usb = disk('/dev/sdd', rm=False, tran='usb', model='USB Disk')
        out = []
        looks = {'/dev/sda1': '', '/dev/sda2': 'Windows'}
        with mock.patch.object(self.mod, 'say', lambda text='': out.append(text)), \
                mock.patch.object(self.mod, 'ask', return_value='1'):
            chosen = self.mod.choose_disk([STICK, WINDOWS7, small, usb], self.sources, self.need,
                                          look=lambda part: looks.get(part['path'], ''))
        screen = '\n'.join(out)
        self.assertIs(chosen, WINDOWS7)
        self.assertNotIn('/dev/sdb', screen, 'the stick is not in the list')
        self.assertNotIn('USB Disk', screen)
        # P296 (owner, 19 December 2026): the disk by its model and size; no device path or partition label on the
        # screen (they go to the log).
        self.assertIn('1.  WDC WD2500, 250.0 GB', screen)
        self.assertIn('partition table: MBR (old BIOS layout)', screen)
        self.assertIn('systems: Windows', screen)
        for never in ('/dev/', 'sda1', 'System Reserved', 'serial'):
            self.assertNotIn(never, screen)
        self.assertIn('-  Tiny, 4.0 GB: too small', screen, 'a small disk is shown with its reason, not offered')
        self.assertEqual(WINDOWS7['found'], ['Windows'])

    def test_a_refused_disk_cannot_be_chosen_by_its_number(self):
        small = disk('/dev/sdc', size=4 * GB)
        with mock.patch.object(self.mod, 'say'), mock.patch.object(self.mod, 'ask', return_value='1'):
            self.assertIsNone(self.mod.choose_disk([STICK, small], self.sources, self.need, look=lambda p: ''))
        with mock.patch.object(self.mod, 'say'), mock.patch.object(self.mod, 'ask', return_value='2'):
            self.assertIsNone(self.mod.choose_disk([WINDOWS7], self.sources, self.need, look=lambda p: ''))


class Systems(unittest.TestCase):
    def setUp(self):
        self.mod = load()

    def test_systems_from_types_and_a_look_inside(self):
        self.assertEqual(self.mod.systems(WINDOWS7, look=lambda p: ''), ['Windows or Windows files (NTFS)'])
        looks = {'/dev/sda1': '', '/dev/sda2': 'Windows'}
        self.assertEqual(self.mod.systems(WINDOWS7, look=lambda p: looks[p['path']]), ['Windows'])
        both = disk('/dev/sda', parts=[('', 'ntfs', GB), ('', 'ext4', GB)])
        self.assertEqual(self.mod.systems(both, look=lambda p: 'Windows' if p['fstype'] == 'ntfs' else ''),
                         ['Windows', 'Linux (ext4)'])
        cachy = disk('/dev/nvme0n1', pttype='gpt', parts=[('', 'vfat', 2 * GB), ('', 'btrfs', 498 * GB)])
        looks = {'/dev/nvme0n11': '', '/dev/nvme0n12': 'CachyOS'}
        self.assertEqual(self.mod.systems(cachy, look=lambda p: looks[p['path']]), ['CachyOS'])
        self.assertEqual(self.mod.systems(cachy, look=lambda p: ''), ['Linux (btrfs)'])
        locked = disk('/dev/sda', pttype='gpt', parts=[('', 'BitLocker', 200 * GB)])
        self.assertEqual(self.mod.systems(locked, look=lambda p: self.fail('never opened')), ['Windows (BitLocker)'])
        self.assertEqual(self.mod.systems(STICK, look=lambda p: self.fail('ours: not opened')), ['the thin client'])
        self.assertEqual(self.mod.systems(disk('/dev/sda', pttype=None)), [])

    def test_found_in_reads_windows_and_os_release(self):
        win = Path(tempfile.mkdtemp())
        (win / 'Windows/System32').mkdir(parents=True)
        self.assertEqual(self.mod.found_in(str(win)), 'Windows')
        btrfs = Path(tempfile.mkdtemp())   # CachyOS: the system in subvolume @
        (btrfs / '@/etc').mkdir(parents=True)
        (btrfs / '@/etc/os-release').write_text('NAME="CachyOS Linux"\nPRETTY_NAME="CachyOS"\n', encoding='utf-8')
        self.assertEqual(self.mod.found_in(str(btrfs)), 'CachyOS')
        esp = Path(tempfile.mkdtemp())
        (esp / 'EFI/Microsoft').mkdir(parents=True)
        self.assertEqual(self.mod.found_in(str(esp)), 'Windows boot files')
        self.assertEqual(self.mod.found_in(str(Path(tempfile.mkdtemp()))), '')

    def test_the_look_inside_is_read_only_and_replays_no_journal(self):
        calls = []

        def fake_run(command, check=True):
            calls.append(command)
            return mock.Mock(stdout='0\n' if command[:2] == ['blockdev', '--getro'] else '', returncode=0)
        with mock.patch.object(self.mod, 'run', fake_run):
            for fstype, option, kind in (('ext4', 'noload', 'ext4'), ('btrfs', 'rescue=nologreplay', 'btrfs'),
                                         ('xfs', 'norecovery', 'xfs'), ('ntfs', None, 'ntfs3')):
                calls.clear()
                self.mod.look_inside({'path': '/dev/sda2', 'fstype': fstype})
                names = [c[:2] for c in calls]
                self.assertEqual(names[1], ['blockdev', '--setro'], 'the kernel refuses writes before the mount')
                mount = next(c for c in calls if c[0] == 'mount')
                options = mount[mount.index('-o') + 1].split(',')
                self.assertIn('ro', options)
                self.assertEqual(mount[mount.index('-t') + 1], kind)
                if option:
                    self.assertIn(option, options)
                self.assertEqual(names[-1], ['blockdev', '--setrw'], 'put back as it was')
            calls.clear()
            for fstype in ('swap', 'BitLocker', 'crypto_LUKS', ''):
                self.assertEqual(self.mod.look_inside({'path': '/dev/sda3', 'fstype': fstype}), '')
            self.assertEqual(calls, [], 'encrypted and swap partitions are never opened')

    def test_a_partition_already_read_only_stays_read_only(self):
        calls = []

        def fake_run(command, check=True):
            calls.append(command)
            return mock.Mock(stdout='1\n', returncode=0 if command[0] != 'mount' else 32)
        with mock.patch.object(self.mod, 'run', fake_run):
            self.assertEqual(self.mod.look_inside({'path': '/dev/sda1', 'fstype': 'ntfs'}), '')
        self.assertNotIn(['blockdev', '--setrw', '/dev/sda1'], calls)


class TheWord(unittest.TestCase):
    def setUp(self):
        self.mod = load()

    def test_only_erase_in_capitals_goes_ahead(self):
        for answer, ok in (('ERASE', True), ('erase', False), ('Erase', False), ('', False), ('yes', False),
                           ('ERASE!', False), ('ERASED', False), ('1', False)):
            with mock.patch.object(self.mod, 'ask', return_value=answer):
                self.assertEqual(self.mod.confirmed(), ok, answer)

    def test_the_kind_of_erase(self):
        for answer, kind in (('', 'quick'), ('1', 'quick'), ('2', 'full'), ('3', None), ('full', None)):
            with mock.patch.object(self.mod, 'ask', return_value=answer), mock.patch.object(self.mod, 'say'):
                self.assertEqual(self.mod.choose_kind(), kind, answer)


class Run(unittest.TestCase):
    """The whole screen with every disk action stubbed: a wrong word changes nothing; ERASE erases, writes, adds the
    boot entry and notes the run, in that order."""

    def setUp(self):
        self.mod = load()
        self.done = []
        info = {'version': 'v9', 'verified': True, 'verify': 'verified', 'install_mb': 512,
                'boot': {'name': b'Unformat\n'}}

        @contextlib.contextmanager
        def source():
            yield {'kind': 'stick', 'slot': 'A', 'dir': '/run/live/medium', 'disk': '/dev/sdb', 'data': '/dev/sdb4'}
        ms = self.mod.ms
        for target, name, value in (
                (ms, 'source', source), (ms, 'check_source', lambda src: info),
                (ms, 'started_from_disk', lambda: ''), (ms, 'start_code', lambda info, src: b'C' * 440),
                (ms, 'write_stick', lambda d, i, s, c, case='stick': self.done.append(('write', d, case)) and False or 'verified'),
                (ms, 'note', lambda src, text: self.done.append(('note', text))),
                (self.mod, 'block_devices', lambda: [STICK, dict(WINDOWS7)]),
                (self.mod, 'look_inside', lambda part: ''),
                (self.mod, 'quick_erase', lambda d, dev: self.done.append(('quick', d))),
                (self.mod, 'full_erase', lambda d, dev: self.done.append(('full', d))),
                (self.mod, 'firmware_entry', lambda d, n, u: self.done.append(('entry', d, n, sorted(u))) or 'entry'),
                (self.mod, 'wait_for_stick_out', lambda d: self.done.append(('out', d)) or True),
                (self.mod, 'restart_now', lambda: self.done.append(('restart',))),
                (self.mod, 'say', lambda text='': None), (self.mod.subprocess, 'run', mock.Mock())):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def answers(self, *values):
        return mock.patch.object(self.mod, 'ask', side_effect=list(values))

    def test_a_wrong_word_changes_nothing(self):
        for word in ('erase', '', 'no'):
            self.done.clear()
            with self.answers('1', '', word):
                self.assertEqual(self.mod.main(), 1)
            self.assertEqual(self.done, [], word)
            # P296 (owner, 19 December 2026): ERASE twice, as Remove Windows (P266); a wrong second word stops too.
            self.done.clear()
            with self.answers('1', '', 'ERASE', word):
                self.assertEqual(self.mod.main(), 1)
            self.assertEqual(self.done, [], word)

    def test_the_second_erase_is_p266s_last_check_word_for_word(self):
        out, prompts = [], []
        def ask(prompt):
            prompts.append(prompt)
            return ['1', '', 'ERASE', ''][len(prompts) - 1]
        with mock.patch.object(self.mod, 'ask', ask), mock.patch.object(self.mod, 'say', lambda text='': out.append(text)):
            self.assertEqual(self.mod.main(), 1)
        screen = '\n'.join(out)
        rs = self.mod.rs
        self.assertIn(f'{rs.BOLD}Last check.{rs.PLAIN} WDC WD2500, 250.0 GB and all its files will be erased now. '
                      f'{rs.BOLD}This cannot be undone.{rs.PLAIN}', screen)
        self.assertIn('Make sure nothing on WDC WD2500, 250.0 GB is still needed.', screen)
        self.assertEqual(prompts[-1], 'type ERASE again: go ahead · Enter: stop  ')
        self.assertIn('EVERYTHING ON THIS DISK IS ERASED, FOR GOOD.', screen)
        self.assertLess(screen.index('EVERYTHING ON THIS DISK'), screen.index('Last check.'))
        self.assertTrue(screen.rstrip().endswith('Stopped. Nothing was changed.'))
        self.assertEqual(self.done, [])

    def test_stopping_at_the_disk_or_the_kind_changes_nothing(self):
        for answers in (('',), ('9',), ('1', '7')):
            with self.answers(*answers):
                self.assertEqual(self.mod.main(), 1)
        self.assertEqual(self.done, [])

    def test_erase_writes_the_layout_and_the_boot_entry(self):
        with self.answers('1', '', 'ERASE', 'ERASE'):
            self.assertEqual(self.mod.main(), 0)
        kinds = [d[0] for d in self.done]
        self.assertEqual(kinds, ['quick', 'write', 'entry', 'note', 'out', 'restart'])
        self.assertEqual(self.done[1], ('write', '/dev/sda', 'disk'), 'P296: the PC-disk boot screen')
        self.assertEqual(self.done[2][2], 'Thin Client')
        self.assertEqual(len(self.done[2][3]), 2, 'the erased partitions, so their boot entries go')
        self.assertIn('erase and install (quick): version v9 -> WDC WD2500 250.0 GB serial WD-1: written', self.done[3][1])
        self.assertEqual(self.done[4], ('out', '/dev/sdb'))

    def test_full_erase_when_chosen(self):
        with self.answers('1', '2', 'ERASE', 'ERASE'):
            self.assertEqual(self.mod.main(), 0)
        self.assertEqual(self.done[0], ('full', '/dev/sda'))

    def test_a_disk_that_changed_after_it_was_chosen_is_not_touched(self):
        calls = iter([[STICK, dict(WINDOWS7)]] * 2 + [[STICK, dict(WINDOWS7, serial='OTHER')]])
        with mock.patch.object(self.mod, 'block_devices', lambda: next(calls)), self.answers('1', '', 'ERASE', 'ERASE'):
            self.assertEqual(self.mod.main(), 1)
        self.assertEqual(self.done, [])

    def test_a_failure_is_noted(self):
        def broken(d, i, s, c, case='stick'):
            raise self.mod.Refused('the BIOS loader does not fit its partition')
        with mock.patch.object(self.mod.ms, 'write_stick', broken), self.answers('1', '', 'ERASE', 'ERASE'):
            self.assertEqual(self.mod.main(), 1)
        self.assertIn('failed: the BIOS loader does not fit', self.done[-1][1])

    # P296 (19 December 2026): a failure shows no device path or tool error; before anything was written the agreed
    # text, after the erase its own (owner, 19 December 2026, word for word), the details in the journal.
    def test_a_failure_after_the_erase_shows_its_own_text_and_no_device_path(self):
        out, logged = [], []
        def broken(d, i, s, c, case='stick'):
            raise self.mod.Refused("/dev/nvme0n1p2 could not be mounted: mount: fsconfig() failed: Can't lookup blockdev.")
        with mock.patch.object(self.mod.ms, 'write_stick', broken), self.answers('1', '', 'ERASE', 'ERASE'), \
                mock.patch.object(self.mod, 'say', lambda text='': out.append(text)), \
                mock.patch.object(self.mod, 'log', logged.append):
            self.assertEqual(self.mod.main(), 1)
        self.assertEqual(out[-1], self.mod.FAILED_AFTER_ERASE)
        self.assertEqual(out[-1], 'It did not work. The disk has already been erased. Start the PC from the stick again '
                                  'and choose the same line once more.')
        self.assertNotIn('/dev/', '\n'.join(out))
        self.assertIn("Can't lookup blockdev", '\n'.join(logged))

    def test_the_end_says_the_pc_starts_the_thin_client_first_and_no_entry_number(self):
        # Owner, 19 December 2026: the boot entry's number and name go to the log only.
        out = []
        with mock.patch.object(self.mod, 'firmware_entry', lambda d, n, u: self.mod.STARTS_FIRST), \
                self.answers('1', '', 'ERASE', 'ERASE'), \
                mock.patch.object(self.mod, 'say', lambda text='': out.append(text)):
            self.assertEqual(self.mod.main(), 0)
        self.assertIn('The PC now starts the thin client first.', out)
        screen = '\n'.join(out)
        self.assertNotRegex(screen, r'Boot[0-9A-Fa-f]{4}')
        self.assertNotIn('firmware boot entry', screen)
        self.assertNotIn('Boot:', screen)
        self.assertNotIn('/dev/', screen)

    def test_an_entry_the_firmware_does_not_keep_first_shows_the_failure_text_and_no_number(self):
        out, logged = [], []
        def not_first(d, n, u):
            raise self.mod.Refused('the firmware did not keep the thin client first in the boot order')
        with mock.patch.object(self.mod, 'firmware_entry', not_first), self.answers('1', '', 'ERASE', 'ERASE'), \
                mock.patch.object(self.mod, 'say', lambda text='': out.append(text)), \
                mock.patch.object(self.mod, 'log', logged.append):
            self.assertEqual(self.mod.main(), 1)
        self.assertEqual(out[-1], self.mod.FAILED_AFTER_ERASE)
        self.assertNotRegex('\n'.join(out), r'Boot[0-9A-Fa-f]{4}')
        self.assertIn('did not keep the thin client first', '\n'.join(logged))

    def test_a_failure_before_anything_was_written_says_nothing_was_changed(self):
        out = []
        def broken(src):
            raise self.mod.Refused('the slot partition /dev/sdb2 could not be read')
        with mock.patch.object(self.mod.ms, 'check_source', broken), self.answers(), \
                mock.patch.object(self.mod, 'say', lambda text='': out.append(text)), \
                mock.patch.object(self.mod, 'log', lambda text: None):
            self.assertEqual(self.mod.main(), 1)
        self.assertEqual(out[-1], 'It did not work. Nothing was changed.')
        self.assertEqual(self.done, [])

    def test_only_from_a_stick(self):
        @contextlib.contextmanager
        def desktop():
            yield {'kind': 'desktop', 'slot': 'A', 'dir': '/x', 'disk': '/dev/sda', 'data': ''}
        with mock.patch.object(self.mod.ms, 'source', desktop), self.answers():
            self.assertEqual(self.mod.main(), 1)
        self.assertEqual(self.done, [])


@unittest.skipUnless(hasattr(os, 'pwrite'), 'os.pwrite: Linux only (the image runs Linux)')
class Erase(unittest.TestCase):
    def setUp(self):
        self.mod = load()
        self.disk = Path(tempfile.mkdtemp()) / 'sda'
        self.disk.write_bytes(b'\xaa' * (8 * MIB))
        self.calls = []

        def fake_run(command, check=True):
            self.calls.append(command)
            if command[:2] == ['blockdev', '--getsize64']:
                return mock.Mock(stdout=f'{8 * MIB}\n', returncode=0)
            if command[:2] == ['blkdiscard', '--secure']:
                return mock.Mock(stdout='', returncode=self.secure)
            return mock.Mock(stdout='', returncode=0)
        self.secure = 1
        self.sysfs = Path(tempfile.mkdtemp())
        for target, name, value in ((self.mod, 'run', fake_run), (self.mod, 'say', lambda text='': None),
                                    (self.mod.ms, 'reread', lambda disk, want=7: {}),
                                    (self.mod, 'SYSFS', str(self.sysfs))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def discard(self, max_bytes):
        (self.sysfs / 'sda/queue').mkdir(parents=True, exist_ok=True)
        (self.sysfs / 'sda/queue/discard_max_bytes').write_text(f'{max_bytes}\n', encoding='ascii')

    def test_quick_erase_removes_signatures_the_first_and_last_mib_and_the_table(self):
        self.discard(0)
        self.mod.quick_erase(str(self.disk), WINDOWS7)
        data = self.disk.read_bytes()
        self.assertEqual(data[:MIB], bytes(MIB))
        self.assertEqual(data[-MIB:], bytes(MIB))
        self.assertEqual(data[MIB:-MIB], b'\xaa' * (6 * MIB), 'the rest stays: a quick erase')
        wipes = [c for c in self.calls if c[0] == 'wipefs']
        self.assertEqual([c[-1] for c in wipes], ['/dev/sda1', '/dev/sda2', str(self.disk)])
        self.assertTrue(all('-a' in c for c in wipes))
        self.assertNotIn('blkdiscard', [c[0] for c in self.calls], 'no discard where the disk has none')
        self.assertIn(['sgdisk', '-o', str(self.disk)], self.calls)

    def test_quick_erase_discards_where_the_disk_supports_it(self):
        self.discard(2147450880)
        self.mod.quick_erase(str(self.disk), WINDOWS7)
        self.assertIn(['blkdiscard', '-f', str(self.disk)], self.calls)

    def test_full_erase_writes_zeros_over_every_block(self):
        self.mod.full_erase(str(self.disk), WINDOWS7)
        self.assertEqual(self.disk.read_bytes(), bytes(8 * MIB))
        self.assertIn(['blkdiscard', '--secure', '-f', str(self.disk)], self.calls)
        self.assertIn(['sgdisk', '-o', str(self.disk)], self.calls)

    def test_full_erase_uses_the_disks_own_secure_discard_where_it_has_one(self):
        self.secure = 0
        self.mod.full_erase(str(self.disk), WINDOWS7)
        self.assertEqual(self.disk.read_bytes(), b'\xaa' * (8 * MIB), 'the disk erased itself; nothing written')

    def test_progress_and_estimate(self):
        lines = []
        ticks = iter(range(0, 1000, 3))
        self.mod.overwrite(str(self.disk), 8 * MIB, clock=lambda: next(ticks), report=lines.append)
        self.assertTrue(lines)
        self.assertIn('0.0 of 0.0 GB (100%)', lines[-1])
        self.assertIn('MB/s, about', lines[-1])
        self.assertEqual(self.mod.progress_line(100 * GB, 400 * GB, 1000), '  100.0 of 400.0 GB (25%), 100 MB/s, about '
                         '50 min left')
        self.assertEqual(self.mod.duration(7300), '2 h 1 min')


class FirmwareEntry(unittest.TestCase):
    BEFORE = ('BootCurrent: 0004\nBootOrder: 0000,0003,0004\n'
              'Boot0000* Windows Boot Manager\tHD(2,GPT,00000002-aaaa-bbbb-cccc-000000000002,0x800,0x32000)/'
              'File(\\EFI\\Microsoft\\Boot\\bootmgfw.efi)\n'
              'Boot0003* UEFI QEMU HARDDISK\tPciRoot(0x0)/Pci(0x1f,0x2)\n'
              'Boot0004* USB stick\tPciRoot(0x0)/Pci(0x14,0x0)/USB(0,0)\n')

    def setUp(self):
        self.mod = load()
        self.calls = []
        self.state = {'removed': set(), 'made': False, 'order': None}

        def fake_run(command, check=True):
            self.calls.append(command)
            if command[0] == 'efibootmgr' and '-B' in command:
                self.state['removed'].add(command[command.index('-b') + 1])
            elif command[0] == 'efibootmgr' and '-c' in command:
                self.state['made'] = True
            elif command[0] == 'efibootmgr' and '-o' in command:
                self.state['order'] = command[command.index('-o') + 1]
            return mock.Mock(stdout=self.text(), returncode=0)
        self.efivars = Path(tempfile.mkdtemp())
        for name, value in (('run', fake_run), ('EFIVARS', str(self.efivars))):
            patch = mock.patch.object(self.mod, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def text(self):
        lines = [l for l in self.BEFORE.splitlines()[2:] if l[4:8] not in self.state['removed']]
        if self.state['made']:
            lines.append('Boot0001* Unformat\tHD(1,GPT,1234abcd-0000-0000-0000-000000000000,0x800,0x64000)/'
                         'File(\\EFI\\BOOT\\BOOTX64.EFI)')
        order = self.state['order'] or ','.join(['0001'] * self.state['made'] + ['0000', '0003', '0004'])
        return f'BootCurrent: 0004\nBootOrder: {order}\n' + '\n'.join(lines) + '\n'

    def test_bios_start_needs_no_entry(self):
        with mock.patch.object(self.mod, 'EFIVARS', str(self.efivars / 'none')):
            self.assertEqual(self.mod.firmware_entry('/dev/sda', 'Unformat', set()), self.mod.BIOS_START)
        self.assertEqual(self.mod.BIOS_START, "Done. If the PC doesn't start the thin client, choose its disk in the "
                                              'BIOS start order.')   # owner, 19 December 2026
        self.assertEqual(self.calls, [])

    def test_the_new_entry_is_first_and_the_erased_systems_entries_go(self):
        logged = []
        with mock.patch.object(self.mod, 'log', logged.append):
            words = self.mod.firmware_entry('/dev/sda', 'Unformat', {'00000002-aaaa-bbbb-cccc-000000000002'})
        self.assertIn(['efibootmgr', '-q', '-b', '0000', '-B'], self.calls, 'Windows Boot Manager pointed at sda2')
        self.assertIn(['efibootmgr', '-q', '-c', '-d', '/dev/sda', '-p', '1', '-L', 'Unformat', '-l',
                       '\\EFI\\BOOT\\BOOTX64.EFI'], self.calls)
        self.assertEqual(self.state['order'], '0001,0003,0004')
        # Owner, 19 December 2026: the screen's line has no number and no name; both are in the log.
        self.assertEqual(words, 'The PC now starts the thin client first.')
        self.assertIn('Boot0001 "Unformat", first in the boot order; 1 entry of the erased systems removed', logged[-1])

    def test_an_entry_that_is_not_first_afterwards_is_refused(self):
        real = self.mod.run
        def fake(command, check=True):
            if command[0] == 'efibootmgr' and '-o' in command:
                self.state['order'] = '0000,0001,0003,0004'   # the firmware puts its own entry first again
                return mock.Mock(stdout=self.text(), returncode=0)
            return real(command, check)
        with mock.patch.object(self.mod, 'run', fake), mock.patch.object(self.mod, 'log', lambda text: None):
            with self.assertRaises(self.mod.Refused) as caught:
                self.mod.firmware_entry('/dev/sda', 'Unformat', set())
        self.assertNotRegex(str(caught.exception), r'Boot[0-9A-Fa-f]{4}')

    def test_other_entries_stay(self):
        self.mod.firmware_entry('/dev/sda', 'Unformat', set())
        self.assertFalse([c for c in self.calls if '-B' in c])
        self.assertEqual(self.state['order'], '0001,0000,0003,0004')


class StickOut(unittest.TestCase):
    def test_the_restart_goes_through_the_kernel_not_systemd(self):
        # Found on a virtual PC (13 December 2026): with the stick out, systemctl reboot failed with I/O errors (its
        # units are on the stick's system image) and the PC hung.
        mod = load()
        keys = []
        with mock.patch.object(mod, 'sysrq', keys.append), mock.patch.object(mod.time, 'sleep'):
            mod.restart_now()
        self.assertEqual(keys, ['s', 'u', 'b'])
        path = Path(tempfile.mkdtemp()) / 'sysrq-trigger'
        with mock.patch.object(mod, 'SYSRQ', str(path)):
            mod.sysrq('s')
        self.assertEqual(path.read_text(encoding='ascii'), 's')
        text = (SBIN / 'thinclient-erase-install').read_text(encoding='utf-8')
        self.assertNotIn("'systemctl', 'reboot'", text)

    def test_the_restart_waits_until_the_stick_is_out(self):
        mod = load()
        stick = Path(tempfile.mkdtemp()) / 'sdb'
        stick.write_bytes(b'')
        presses = []

        def ask(prompt):
            presses.append(prompt)
            if len(presses) == 2:
                stick.unlink()
            return ''
        with mock.patch.object(mod, 'ask', ask), mock.patch.object(mod, 'say'):
            self.assertTrue(mod.wait_for_stick_out(str(stick)))
        self.assertEqual(len(presses), 2)


class Wiring(unittest.TestCase):
    def test_the_line_is_on_the_sticks_menus_only(self):
        # P296 (owner, 18 December 2026): back on the stick's start menus (our own menu, thinclient-menu), after
        # "Install the thin client on this PC", or with the Remove lines when the thin client is installed; never on a
        # blank PC (the install takes the whole disk) and never on a start from the PC's own disk
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_thinclient_menu as menu_tests
        menu = menu_tests.load_menu()
        line = ('Erase this PC and install the thin client only', ('tool', 'erase'))
        for facts in (menu_tests.found(), menu_tests.found(uefi=False)):
            self.assertIn(line, menu.lines(facts))
        # Owner, 20 December 2026 ("just remove 2nd lane from bottom"): not with a thin client installed
        for facts in (menu_tests.found('disk'), menu_tests.found(installed=menu_tests.SETUP),
                      menu_tests.found(used=False, blank=True),
                      menu_tests.found(uefi=False, used=False, blank=True)):
            self.assertNotIn(line, menu.lines(facts))
        texts = [t for t, _ in menu.lines(menu_tests.found())]
        self.assertEqual(texts.index(line[0]), texts.index('Install the thin client on this PC') + 1)
        self.assertEqual(texts[-1], 'Make a new stick')
        entries = tcsdboot.stick_entries({'slot': 'B', 'trial': 'A'}, {'A': 'boot=live', 'B': 'boot=live'}, 'Unformat')
        self.assertNotIn('tc_mode=erase', ''.join(t for _, t in entries.values()), 'not a systemd-boot line')
        self.assertNotIn('tc_mode=erase', (MODULE / 'templates/stick-grub.cfg').read_text(encoding='utf-8'))

    def test_the_install_program_hands_it_over(self):
        text = (SBIN / 'thinclient-install').read_text(encoding='utf-8')
        self.assertIn('tc_mode=(install|remove|makestick|erase|reset|check)', text)
        self.assertIn("if which == 'erase':", text)
        self.assertIn("'/usr/local/sbin/thinclient-erase-install'", text)
        mod = load('boot=live tc_mode=erase systemd.unit=thinclient-install.target\n', 'thinclient-install')
        self.assertEqual(mod.mode(), 'erase')
        ran = []
        # The restart goes through restart_after (P226's fix, single update 13 December 2026): systemd while the stick
        # is there, the kernel when it is gone or systemd stalls; neither really happens here.
        sysrq = tempfile.NamedTemporaryFile(delete=False)
        sysrq.close()
        self.addCleanup(os.unlink, sysrq.name)
        with mock.patch.object(mod.subprocess, 'run', lambda cmd, **kw: ran.append(cmd) or mock.Mock(returncode=0)), \
                mock.patch.object(mod, 'medium_disk', return_value='/dev/sdz'), \
                mock.patch.object(mod.os.path, 'exists', return_value=True), \
                mock.patch.object(mod, 'SYSRQ', sysrq.name), mock.patch.object(mod.time, 'sleep'), \
                mock.patch.object(mod, 'say'), mock.patch.object(mod, 'ask', side_effect=AssertionError('no ask')):
            self.assertEqual(mod.main(), 0)
        self.assertEqual(ran, [[mod.ERASE_INSTALL], ['systemctl', 'reboot']])

    def test_nothing_else_of_the_thin_client_runs_in_this_mode(self):
        service = (UNITS / 'thinclient-install.service').read_text(encoding='utf-8')
        self.assertIn('ConditionKernelCommandLine=|tc_mode=erase', service)
        for path in UNITS.iterdir():
            if path.is_file() and 'ConditionKernelCommandLine=!tc_mode=install' in path.read_text(encoding='utf-8'):
                self.assertIn('ConditionKernelCommandLine=!tc_mode=erase', path.read_text(encoding='utf-8'), path.name)

    def test_the_image_makes_it_executable(self):
        custom = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('"$root/usr/local/sbin/thinclient-erase-install"', custom)
        self.assertTrue((SBIN / 'thinclient-erase-install').read_text(encoding='utf-8').startswith('#!/usr/bin/python3'))

    def test_it_reuses_the_make_stick_writer(self):
        text = (SBIN / 'thinclient-erase-install').read_text(encoding='utf-8')
        self.assertIn('ms.write_stick(', text)
        self.assertNotIn("'mkfs.", text, 'no second writer')


class InstalledDiskStarts(unittest.TestCase):
    def test_the_start_up_image_drives_an_old_pcs_own_disk(self):
        # Found on a virtual PC (13 December 2026): an erased PC's IDE disk was not seen by live-boot ("Unable to find a
        # medium containing a live file system"): the start-up image had only the stick's drivers (USB, ahci, nvme).
        sys.path.insert(0, str(MODULE))
        import thinclient
        for name in ('ata_piix', 'ata_generic', 'ahci', 'nvme', 'mmc_block', 'sdhci_pci', 'usb_storage', 'ext4'):
            self.assertIn(name, thinclient.STICK_MODULES, name)


class InstalledDiskAtAStart(unittest.TestCase):
    """thinclient-stick on a PC's own disk: the partition table is never changed at a start (P221 fix, #347)."""

    def test_no_partition_is_added_to_a_fixed_disk(self):
        mod = load('boot=live tc_slot=A quiet\n', 'thinclient-stick')
        calls = []

        def fake_run(command, check=True):
            calls.append(command)
            return mock.Mock(stdout='0 sata\n' if command[0] == 'lsblk' else '', returncode=0)
        tree = {'pttype': 'gpt', 'children': [{'path': f'/dev/sda{n}'} for n in range(1, 6)]}
        with mock.patch.object(mod, 'run', fake_run), mock.patch.object(mod, 'lsblk', lambda d: tree), \
                mock.patch.object(mod, 'part_number', lambda p: int(p[-1])), \
                mock.patch.object(mod, 'sector_numbers', return_value=(512, 500_000_000, 15_000_000)), \
                mock.patch('sys.stderr'):
            self.assertIsNone(mod.add_install('/dev/sda', 900, 700))
        self.assertEqual([c for c in calls if c[0] != 'lsblk'], [])

    def test_fixed_disk(self):
        mod = load('boot=live tc_slot=A quiet\n', 'thinclient-stick')
        for out, fixed in (('0 sata\n', True), ('0 nvme\n', True), ('0\n', True), ('1 usb\n', False), ('0 usb\n', False),
                           ('1 sata\n', False), ('', False)):
            with mock.patch.object(mod, 'run', return_value=mock.Mock(stdout=out, returncode=0)):
                self.assertEqual(mod.fixed_disk('/dev/sda'), fixed, out)


if __name__ == '__main__':
    unittest.main()
