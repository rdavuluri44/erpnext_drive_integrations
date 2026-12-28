"""P226 (owner, 12 December 2026: "go for it"): "Make a new stick" from a thin client. A stick or an office desktop
writes a fresh stick onto a second, removable disk from its own good version, laid out as build_stick.sh makes one,
without its identity; the disk it started from, a fixed disk and a disk too small are refused."""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import os
import re
import json
import shutil
import stat
import sys
import tarfile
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


def load(cmdline_text, **env):
    sys.dont_write_bytecode = True   # never a compiled copy in the folder that is copied into the image
    folder = Path(tempfile.mkdtemp())
    cmd = folder / 'cmdline'
    cmd.write_text(cmdline_text, encoding='utf-8')
    os.environ['THINCLIENT_CMDLINE'] = str(cmd)
    os.environ['THINCLIENT_SBIN'] = str(SBIN)
    os.environ['THINCLIENT_LIB'] = str(LIB)
    os.environ.update(env)
    loader = importlib.machinery.SourceFileLoader('thinclient_make_stick', str(SBIN / 'thinclient-make-stick'))
    spec = importlib.util.spec_from_loader('thinclient_make_stick', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def boot_img():
    code = bytearray(512)
    code[0x5c:0x64] = (34).to_bytes(8, 'little')
    code[0x64] = 0xff
    code[510:512] = b'\x55\xaa'
    return bytes(code)


def boot_set(version, extra=None, drop=()):
    files = {'shimx64.efi': b'shim', 'mmx64.efi': b'mm', 'grubx64.efi': b'sdboot', 'menu.cfg': b'menu',
             'loader.cfg': b'loader', 'desktop-loader.cfg': b'dl', 'desktop-menu.cfg': b'dm',
             'version': (version + '\n').encode(), 'cmdline': b'boot=live quiet tc_slot=A toram\n',
             'name': b'Unformat\n', 'i386-pc/core.img': b'C' * 4096, 'i386-pc/boot.img': boot_img(),
             'i386-pc/part_gpt.mod': b'mod', 'i386-pc/command.lst': b'lst'}
    files.update(extra or {})
    for name in drop:
        files.pop(name)
    sums = ''.join(f'{hashlib.sha256(b).hexdigest()}  {n}\n' for n, b in sorted(files.items()))
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w', format=tarfile.USTAR_FORMAT) as archive:
        for name, blob in [('SHA256SUMS', sums.encode())] + sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.size = len(blob)
            archive.addfile(info, io.BytesIO(blob))
    return out.getvalue()


def disk(path, size=16 * GB, rm=True, tran='usb', ro=False, children=(), mounts=(), log_sec=512):
    return {'path': path, 'type': 'disk', 'size': size, 'rm': rm, 'tran': tran, 'ro': ro, 'log-sec': log_sec,
            'model': 'Test Stick', 'serial': 'S1', 'mountpoints': list(mounts),
            'children': [{'path': f'{path}{i + 1}', 'label': label, 'mountpoints': []} for i, label in
                         enumerate(children)]}


class Targets(unittest.TestCase):
    def setUp(self):
        self.mod = load('boot=live tc_mode=makestick systemd.unit=thinclient-install.target\n')
        self.need = self.mod.total_mb(512) * self.mod.MIB

    def why(self, dev, sources=('/dev/sda',), at_start=()):
        return self.mod.refusal(dev, set(sources), set(at_start), self.need)

    def test_an_empty_usb_stick_large_enough_may_be_written(self):
        self.assertEqual(self.why(disk('/dev/sdb')), '')
        self.assertEqual(self.why(disk('/dev/sdb', rm=False, tran='usb')), '', 'a USB disk the kernel calls fixed')

    def test_the_disk_it_started_from_is_never_written(self):
        self.assertIn('started from', self.why(disk('/dev/sda', children=['TC_EFI', 'TC_A'])))

    def test_a_disk_that_is_not_removable_is_never_written(self):
        for dev in (disk('/dev/nvme0n1', rm=False, tran='nvme'), disk('/dev/sdc', rm=False, tran='sata'),
                    disk('/dev/sdd', rm=False, tran=None)):
            self.assertIn('not a removable', self.why(dev), dev['path'])

    def test_too_small_read_only_mounted_and_odd_sectors_are_refused(self):
        self.assertIn('too small', self.why(disk('/dev/sdb', size=4 * GB)))
        self.assertIn('read-only', self.why(disk('/dev/sdb', ro=True)))
        mounted = disk('/dev/sdb', children=['DATA'])
        mounted['children'][0]['mountpoints'] = ['/media/x']
        self.assertIn('in use', self.why(mounted))
        self.assertIn('4096 bytes', self.why(disk('/dev/sdb', log_sec=4096)))

    def test_a_thin_client_stick_in_at_the_start_is_not_shown_on_a_stick_start_only(self):
        old = disk('/dev/sdb', children=['TC_EFI', 'TC_A', 'TC_B'])
        self.assertIn('in at the start', self.why(old, at_start={'/dev/sdb'}))
        self.assertEqual(self.why(old, at_start=set()), '', 'plugged in after the screen started: may be rewritten')
        self.assertEqual(self.why(disk('/dev/sdb'), at_start={'/dev/sdb'}), '', 'a plain stick may be in from the start')
        self.assertEqual(self.mod.refusal(old, {'/dev/sda'}, {'/dev/sdb'}, self.need, stick_start=False), '',
                         'a PC started from its own disk: a thin-client stick in from the start may be rewritten')

    def test_the_stick_it_started_from_is_known_again_after_it_is_plugged_back_in(self):
        # P264, the HP of 15 December 2026: the stick the PC started from was taken out, came back as /dev/sdc and was
        # offered as choice 1.
        first = disk('/dev/sdb', children=['TC_EFI', 'TC_A'])
        started = self.mod.started_from([first, disk('/dev/sdc')], {'/dev/sdb'})
        back = dict(first, path='/dev/sdd')
        self.assertIn('started from', self.mod.refusal(back, {'/dev/sdb'}, set(), self.need, started))
        no_serial = dict(first, serial='', ptuuid='AB-CD')
        started = self.mod.started_from([no_serial], {'/dev/sdb'})
        self.assertIn('started from', self.mod.refusal(dict(no_serial, path='/dev/sde'), set(), set(), self.need,
                                                       started))
        self.assertEqual(self.mod.refusal(dict(no_serial, path='/dev/sde', size=32 * GB), set(), set(), self.need,
                                          started), '', 'another size: another stick')
        self.assertEqual(self.mod.refusal(disk('/dev/sdf'), set(), set(), self.need, {('serial', 'OTHER', 16 * GB)}),
                         '')

    def test_the_floppy_and_cd_drives_are_never_candidates(self):
        for path in ('/dev/fd0', '/dev/sr0', '/dev/loop0', '/dev/zram0'):
            self.assertIn('never shown', self.why(disk(path)), path)
        self.assertIn('never shown', self.why(dict(disk('/dev/sdb'), type='rom')))

    def test_sizes_are_shown_rounded_down_and_names_have_no_path_or_serial(self):
        self.assertEqual(self.mod.gb(16 * GB), '16 GB')
        self.assertEqual(self.mod.gb(7_990_000_000), '7.9 GB', 'never "8 GB" for a stick just short of it')
        self.assertEqual(self.mod.gb(15_518_924_800), '15.5 GB')
        dev = dict(disk('/dev/sdb'), vendor='SanDisk ', model='Cruzer Blade')
        self.assertEqual(self.mod.name_of(dev), 'SanDisk Cruzer Blade, 16 GB')
        self.assertEqual(self.mod.name_of(dict(dev, vendor='Kingston', model='Kingston DataTraveler')),
                         'Kingston DataTraveler, 16 GB')
        self.assertEqual(self.mod.name_of(dict(dev, vendor='', model='')), 'USB stick, 16 GB')
        self.assertNotIn('/dev/', self.mod.name_of(dev))
        self.assertNotIn('S1', self.mod.name_of(dev))

    def test_the_new_layout_needs_a_16_gb_stick_and_leaves_it_an_open_room(self):
        # item 203 (29 December 2026): slots of 3 GB, TC_DATA 512 MB, TC_EFI and TC_INSTALL about 2 GB together
        self.assertEqual(self.mod.install_mb_for(200 * 1048576), 1792)
        self.assertEqual(self.mod.install_mb_for(10), 1792)
        self.assertEqual(self.mod.install_mb_for(1600 * 1048576), 2112)
        self.assertEqual(self.mod.total_mb(1792), 8715)
        self.assertEqual(self.mod.need_bytes(1792), self.mod.MIN_STICK_BYTES, 'a stick: 16 GB or more')
        self.assertEqual(self.mod.need_bytes(1792, 'disk'), (8715 + 2 * 1024) * self.mod.MIB, 'a disk: 4 GB slots')
        # a stick sold as 16 GB (at least 14,000,000,000 bytes) keeps at least 1 GB for the open room
        self.assertGreaterEqual(14000000000 // self.mod.MIB - self.mod.total_mb(1792), 1024)
        build = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        self.assertIn('slot_mb=3072', build)
        self.assertIn('efi_mb=200 data_mb=512 vault_mb=64', build)
        self.assertIn('[ "$total" -le 12327 ]', build)
        self.assertEqual((self.mod.EFI_MB, self.mod.SLOT_MB, self.mod.DATA_MB, self.mod.VAULT_MB), (200, 3072, 512, 64))
        self.assertEqual(self.mod.DISK_SLOT_MB, 4096)


class TheNewStick(unittest.TestCase):
    def setUp(self):
        self.mod = load('boot=live tc_mode=makestick\n')
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / 'boot.tar').write_bytes(boot_set('v9'))
        self.info = {'version': 'v9', 'boot': self.mod.ts.boot_members(str(self.tmp / 'boot.tar'))}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_pcs_own_disk_gets_the_pc_disk_boot_screen_from_its_first_start(self):
        # P296 (the virtual PC, 19 December 2026): erase-install's disk showed "Started from: USB stick" at its first
        # start; the PC-disk heading and GRUB's tc_case are written with the disk now
        # P313 (owner, 20 December 2026): the PC's own disk shows the whole list for the admin's wait from that start
        files = self.mod.efi_files(self.info, 'disk')
        disk = files['loader/entries/tc-z1-good-A.conf'].decode()
        self.assertIn('\ntitle Thin client\n', disk)
        self.assertIn(' tc_list=1', disk)
        self.assertEqual(sorted(n for n in files if n.startswith('loader/entries/')),
                         ['loader/entries/tc-m0-makestick.conf', 'loader/entries/tc-m1-reset.conf',
                          'loader/entries/tc-z1-good-A.conf'])
        with mock.patch.object(self.mod.ts, 'MENU_CONF', '/nonexistent/boot-menu.json'):
            self.assertIn(b'\ntimeout 5\n', self.mod.efi_files(self.info, 'disk')['loader/loader.conf'])
        stick = self.mod.efi_files(self.info)['loader/entries/tc-z1-good-A.conf'].decode()
        self.assertIn('\ntitle Started from: USB stick\n', stick)
        self.assertEqual(self.mod.fresh_state('v9', 'disk')['tc_case'], 'disk')
        self.assertNotIn('tc_case', self.mod.fresh_state('v9'))
        with mock.patch.object(self.mod, 'block_devices', return_value=[{'rm': False, 'tran': 'nvme'}]):
            self.assertEqual(self.mod.target_case('/dev/nvme0n1'), 'disk')
        with mock.patch.object(self.mod, 'block_devices', return_value=[{'rm': True, 'tran': 'usb'}]):
            self.assertEqual(self.mod.target_case('/dev/sdb'), 'stick')
        with mock.patch.object(self.mod, 'block_devices', side_effect=OSError):
            self.assertEqual(self.mod.target_case('/dev/sdb'), 'stick')
        with mock.patch.object(self.mod, 'block_devices', side_effect=self.mod.Refused('lsblk -J failed')):
            self.assertEqual(self.mod.target_case('/dev/sdb'), 'stick')
        text = (SBIN / 'thinclient-make-stick').read_text(encoding='utf-8')
        self.assertIn("for rel, blob in efi_files(info, case).items():", text)
        self.assertIn("fresh_state(info['version'], case, info.get('short', ''))", text)
        erase = (SBIN / 'thinclient-erase-install').read_text(encoding='utf-8')
        self.assertIn("ms.write_stick(dev['path'], info, src, code, case='disk')", erase)

    def test_a_pcs_own_disk_shows_its_short_number_from_its_first_start(self):
        # P313 (owner, 20 December 2026: every start of an installed PC shows "Thin client (v1.N)"): the virtual-PC
        # round of 20 December 2026 showed "Thin client" alone at the first start after "Erase this PC"
        info = dict(self.info, short='v1.13 test')
        disk = self.mod.efi_files(info, 'disk')['loader/entries/tc-z1-good-A.conf'].decode()
        self.assertIn('\ntitle Thin client (v1.13 test)\n', disk)
        stick = self.mod.efi_files(info)['loader/entries/tc-z1-good-A.conf'].decode()
        self.assertIn('\ntitle Started from: USB stick\n', stick)
        self.assertEqual(self.mod.fresh_state('v9', 'disk', 'v1.13')['short_a'], 'v1.13')   # GRUB's list (BIOS)
        self.assertNotIn('short_a', self.mod.fresh_state('v9', 'stick', 'v1.13'))
        self.assertNotIn('short_a', self.mod.fresh_state('v9', 'disk', ''))
        folder = self.tmp / 'slot'
        folder.mkdir()
        (folder / 'short-version').write_text('v1.12\n', encoding='utf-8')
        with mock.patch.object(self.mod.ts.tcshort, 'load', return_value=[]):
            self.assertEqual(self.mod.short_of(str(folder), 'v9'), 'v1.12')
        with mock.patch.object(self.mod.ts.tcshort, 'load', side_effect=OSError):
            self.assertEqual(self.mod.short_of(str(folder), 'v9'), '')

    def test_its_efi_partition_is_build_stick_sh_s_with_the_new_line(self):
        files = self.mod.efi_files(self.info)
        self.assertEqual(files['EFI/BOOT/BOOTX64.EFI'], b'shim')
        self.assertEqual(files['EFI/BOOT/grubx64.efi'], b'sdboot')
        self.assertEqual(files['EFI/debian/grub.cfg'], b'loader')
        self.assertEqual(files['EFI/thinclient/boot/current/menu.cfg'], b'menu')
        entries = sorted(n for n in files if n.startswith('loader/entries/'))
        self.assertEqual(entries, ['loader/entries/tc-z1-good-A.conf'], 'P296: the tools are our own menu\'s')
        good = files['loader/entries/tc-z1-good-A.conf'].decode()
        self.assertIn('live-media=/dev/disk/by-label/TC_A tc_slot=A', good)
        self.assertNotIn('toram', good, 'the start\'s own words are not copied into the new menu')
        self.assertEqual(files['loader/loader.conf'], tcsdboot.loader_conf(0, menu=False).encode(), 'P313: no screen')
        self.assertIn(' tc_keywait=3\n', good, 'P313: the thin client\'s own start screen, 3 s')
        modules = sorted(n for n in files if n.startswith('EFI/debian/i386-pc/'))
        self.assertEqual(modules, ['EFI/debian/i386-pc/command.lst', 'EFI/debian/i386-pc/part_gpt.mod'],
                         'core.img goes into the gap, boot.img into the MBR')
        self.assertNotIn('EFI/thinclient/release-stick', files)
        release = self.mod.efi_files(dict(self.info, release=True))
        self.assertIn(b'release stick', release['EFI/thinclient/release-stick'], 'as build_stick.sh --signed-list')

    def test_a_release_copy_marks_all_three_places_and_the_install_drive(self):
        text = (SBIN / 'thinclient-make-stick').read_text(encoding='utf-8')
        body = text[text.index('def write_stick'):text.index('# ---------- the note')]
        self.assertIn("write_blob(os.path.join(slot, ts.RELEASE_MARK), mark)", body)
        self.assertIn("with mounted_dev(parts[3], rw=True) as slot_b:", body)
        self.assertIn("write_blob(os.path.join(drive, 'live', ts.RELEASE_MARK), mark)", body)

    def test_the_new_slot_gets_the_short_number_its_install_drive_lists(self):
        # 20 December 2026: the bundle's SHA256SUMS names live/short-version; the new stick's slot A carries it, as
        # build_stick.sh's does, so its own TC_INSTALL refresh finds it (fill_install copies it from the slot)
        text = (SBIN / 'thinclient-make-stick').read_text(encoding='utf-8')
        body = text[text.index('def write_stick'):text.index('# ---------- the note')]
        self.assertIn("short_file = os.path.join(src['dir'], ts.tcshort.FILE)", body)
        self.assertIn("copy(short_file, os.path.join(slot, ts.tcshort.FILE))", body)
        self.assertLess(body.index('copy(short_file'), body.index('ts.fill_install('))
        self.assertIn('"$work/a/short-version"', (MODULE / 'build_stick.sh').read_text(encoding='utf-8'))

    def test_its_state_is_a_fresh_stick_s(self):
        self.assertEqual(self.mod.fresh_state('v9'),
                         {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v9', 'version_b': '',
                          'boot_trial': '', 'boot_tries': '0', 'sdboot': 'on'})
        build = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        self.assertIn('set slot=A trial= tries=0 version_a="$version" version_b= boot_trial= boot_tries=0 sdboot=on',
                      build)

    def test_the_mbr_start_code_comes_from_the_boot_set_and_is_checked(self):
        code = self.mod.start_code(self.info, {'kind': 'desktop', 'disk': ''})
        self.assertEqual(code, boot_img()[:440])
        bad = dict(self.info, boot=dict(self.info['boot'], **{'i386-pc/boot.img': b'\0' * 512}))
        self.assertIsNone(self.mod.start_code(bad, {'kind': 'desktop', 'disk': ''}), 'UEFI only then')
        stick = self.tmp / 'stick.img'
        stick.write_bytes(boot_img() + b'\0' * 512)
        self.assertEqual(self.mod.start_code(bad, {'kind': 'stick', 'disk': str(stick)}), boot_img()[:440],
                         'else the stick it runs from: the same sector on every stick')

    def test_the_build_puts_the_start_code_into_the_boot_set(self):
        build = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        self.assertIn('cp "$work/boot.img" "$work/boot/i386-pc/boot.img"', build)
        self.assertLess(build.index('le "$core_start" 8 | at "$work/boot.img" $((0x5c))'),
                        build.index('mkdir -p "$work/boot/i386-pc"'), 'patched before the set is made')
        self.assertTrue(self.mod.ts.BIOS_NAME.match('i386-pc/boot.img'), 'sticks in use accept it in an update')


@unittest.skipUnless(os.name != 'nt' and shutil.which('sh'), 'needs a POSIX sh')
class TheSource(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.verify = self.tmp / 'verify'
        self.mod = load('boot=live tc_mode=makestick\n', THINCLIENT_VERIFY_SLOT=str(self.verify))
        self.slot = self.tmp / 'slot'
        (self.slot / 'live').mkdir(parents=True)
        for name in ('vmlinuz', 'initrd.img'):
            (self.slot / name).write_bytes(name.encode())
        (self.slot / 'live/filesystem.squashfs').write_bytes(b'sq' * 100)
        (self.slot / 'version').write_text('v9\n', encoding='utf-8')
        (self.slot / 'boot.tar').write_bytes(boot_set('v9'))
        self.src = {'kind': 'stick', 'slot': 'A', 'dir': str(self.slot), 'disk': '', 'data': ''}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def check(self, code, line):
        self.verify.write_text(f'#!/bin/sh\necho "{line}"\nexit {code}\n', encoding='utf-8')
        self.verify.chmod(self.verify.stat().st_mode | stat.S_IEXEC)
        return self.mod.check_source(self.src)

    def test_a_verified_slot_is_copied_with_its_list(self):
        (self.slot / 'latest.json').write_text('{"version": "v9", "boot": {"sha256": "%s"}}' %
                                               hashlib.sha256(boot_set('v9')).hexdigest(), encoding='utf-8')
        (self.slot / 'latest.json.sig').write_bytes(b'sig')
        info = self.check(0, 'verified v9')
        self.assertTrue(info['verified'])
        self.assertTrue(info['list'])
        self.assertIsNone(info['install'], 'a slot without install.tar: TC_INSTALL stays empty until an update')

    def test_a_slot_without_a_list_is_copied_unverified(self):
        info = self.check(10, 'unverified no signed list in this slot')
        self.assertFalse(info['verified'])
        self.assertFalse(info['release'])

    def test_a_release_stick_makes_a_release_stick(self):
        """P221 with P226 (single update, 13 December 2026): a stick made from a release stick carries the marks."""
        (self.slot / 'latest.json').write_text('{"version": "v9"}', encoding='utf-8')
        (self.slot / 'latest.json.sig').write_bytes(b'sig')
        self.assertFalse(self.check(0, 'verified v9')['release'], 'a test stick makes a test stick')
        (self.slot / 'release-stick').write_text('release stick\n', encoding='utf-8')
        info = self.check(0, 'verified v9')
        self.assertTrue(info['release'])
        self.assertIn(b'release stick', self.mod.release_mark(info))
        self.assertFalse(self.check(10, 'unverified no signed list in this slot')['release'],
                         'never without the checked list')
        verify = self.tmp / 'thinclient-verify'
        verify.write_text('slot=A\nresult=verified v9\nseconds=3\nrelease=1\n', encoding='utf-8')
        (self.slot / 'release-stick').unlink()
        self.mod = load('boot=live tc_mode=makestick\n', THINCLIENT_VERIFY_SLOT=str(self.verify),
                        THINCLIENT_VERIFY=str(verify))
        try:
            self.assertTrue(self.check(0, 'verified v9')['release'], 'the start-up check found a mark elsewhere')
        finally:
            os.environ.pop('THINCLIENT_VERIFY', None)

    def test_a_refused_slot_or_a_boot_set_the_list_does_not_name_is_refused(self):
        with self.assertRaisesRegex(self.mod.Refused, 'image check refused'):
            self.check(3, 'refused filesystem.squashfs does not match its signed checksum')
        (self.slot / 'latest.json').write_text('{"version": "v9", "boot": {"sha256": "%s"}}' % ('0' * 64),
                                               encoding='utf-8')
        (self.slot / 'latest.json.sig').write_bytes(b'sig')
        with self.assertRaisesRegex(self.mod.Refused, 'boot.tar is not the file the signed list names'):
            self.check(0, 'verified v9')

    def test_boot_files_of_another_version_or_without_the_bios_loader_are_refused(self):
        (self.slot / 'boot.tar').write_bytes(boot_set('v8'))
        with self.assertRaisesRegex(self.mod.Refused, 'another version'):
            self.check(10, 'unverified')
        (self.slot / 'boot.tar').write_bytes(boot_set('v9', drop=('i386-pc/core.img',)))
        with self.assertRaisesRegex(self.mod.Refused, 'core.img'):
            self.check(10, 'unverified')
        (self.slot / 'boot.tar').unlink()
        with self.assertRaisesRegex(self.mod.Refused, 'no set of boot files'):
            self.check(10, 'unverified')


    def updated_slot(self):
        """The slot as an online update leaves it (20 December 2026): the system, boot.tar, install.tar and the signed
        list with "short"; no short-version file. The bundle's SHA256SUMS never lists live/short-version."""
        live = {'vmlinuz': b'vmlinuz', 'initrd.img': b'initrd.img', 'filesystem.squashfs': b'sq' * 100}
        sums = ''.join(f'{hashlib.sha256(d).hexdigest()}  live/{n}\n' for n, d in sorted(live.items()))
        members = {'SHA256SUMS': sums.encode(), 'install.cmd': b'@echo off\r\n', 'version': b'v9\n',
                   'linux/install-thinclient.sh': b'#!/bin/bash\n'}
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode='w') as archive:
            for name, blob in members.items():
                entry = tarfile.TarInfo(name)
                entry.size = len(blob)
                archive.addfile(entry, io.BytesIO(blob))
        (self.slot / 'install.tar').write_bytes(buf.getvalue())
        (self.slot / 'latest.json').write_text(json.dumps({'version': 'v9', 'short': 'v1.13', 'boot': {
            'sha256': hashlib.sha256(boot_set('v9')).hexdigest()}}), encoding='utf-8')
        (self.slot / 'latest.json.sig').write_bytes(b'sig')
        self.assertFalse((self.slot / 'short-version').exists())

    def write(self, info):
        """write_stick onto folders standing in for the new stick's partitions (no disk, no mount)."""
        parts = {}
        for number in range(1, 8):
            path = self.tmp / f'part{number}'
            if number in (5, 7):
                path.write_bytes(b'\0' * (65536 if number == 7 else 0))
            else:
                path.mkdir()
            parts[number] = str(path)

        @contextlib.contextmanager
        def mounted_dev(device, rw=False):
            yield device

        done = mock.Mock(returncode=0, stdout='verified v9\n', stderr='')
        with mock.patch.object(self.mod, 'release'), mock.patch.object(self.mod, 'step'), \
                mock.patch.object(self.mod, 'block_devices', return_value=[{'children': []}]), \
                mock.patch.object(self.mod, 'run'), mock.patch.object(self.mod, 'reread', return_value=parts), \
                mock.patch.object(self.mod, 'wait_nodes'), mock.patch.object(self.mod, 'mounted_dev', mounted_dev), \
                mock.patch.object(self.mod.subprocess, 'run', return_value=done):
            line = self.mod.write_stick('/dev/sdb', info, self.src, None, case='disk')
        return line, Path(parts[2]), Path(parts[6])

    def test_a_slot_an_online_update_wrote_makes_a_stick_and_shows_the_signed_short(self):
        # 20 December 2026: an online update brings no short-version file; Make a new stick and Erase (write_stick)
        # and the install drive (fill_install) never require it, and the titles read the signed list's "short"
        self.updated_slot()
        info = self.check(0, 'verified v9')
        self.assertEqual(info['short'], 'v1.13', 'from the signed list')
        files = self.mod.efi_files(info, 'disk')
        good = next(v for k, v in files.items() if k.startswith(f'{tcsdboot.ENTRIES}/tc-z1-good-A'))
        self.assertIn(b'\ntitle Thin client (v1.13)\n', good)
        self.assertIn('short_a=v1.13', ''.join(f'{k}={v}' for k, v in self.mod.fresh_state('v9', 'disk', 'v1.13')
                                                 .items()))
        line, slot, drive = self.write(info)
        self.assertEqual(line, 'verified v9')
        self.assertFalse((slot / 'short-version').exists())
        self.assertFalse((drive / 'live' / 'short-version').exists())
        self.assertTrue((drive / 'install.cmd').exists(), 'the install drive is whole')
        self.assertEqual((drive / 'live' / 'vmlinuz').read_bytes(), b'vmlinuz')

    def test_a_slot_with_the_short_number_file_passes_it_on(self):
        self.updated_slot()
        (self.slot / 'short-version').write_text('v1.13 test\n', encoding='utf-8')
        info = self.check(0, 'verified v9')
        self.assertEqual(info['short'], 'v1.13', 'the signed list comes first')
        line, slot, drive = self.write(info)
        self.assertEqual((slot / 'short-version').read_text(encoding='utf-8'), 'v1.13 test\n')
        self.assertEqual((drive / 'live' / 'short-version').read_text(encoding='utf-8'), 'v1.13 test\n')
        self.assertTrue((drive / 'install.cmd').exists())


class TheMenus(unittest.TestCase):
    def test_a_stick_and_a_desktop_offer_it_never_as_the_default_and_without_a_slot(self):
        # P296 (owner, 18 December 2026): the last line of our own start menu in every case, run in that same start
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_thinclient_menu as menu_tests
        menu = menu_tests.load_menu()
        for facts in (menu_tests.found(), menu_tests.found('disk'), menu_tests.found(installed=menu_tests.SETUP)):
            self.assertEqual(menu.lines(facts)[-1], ('Make a new stick', ('tool', 'makestick')))
        with mock.patch.object(menu, 'cmdline', return_value='boot=live tc_slot=A tc_menu=1'):
            self.assertIn('tc_mode=makestick systemd.unit=thinclient-install.target', menu.tool_cmdline('makestick'))
        stick = tcsdboot.stick_entries({'slot': 'B'}, {'B': 'boot=live'}, 'Unformat')
        self.assertNotIn('tc_mode=makestick', ''.join(t for _, t in stick.values()))
        # P296: no longer GRUB lines on a desktop; P313: the stick layout on an old BIOS PC's own disk lists it again,
        # and so does the desktop's GRUB screen shown for a wait (21 December 2026)
        self.assertEqual(
            (MODULE / 'templates' / 'desktop-grub.cfg').read_text(encoding='utf-8').count('tc_mode=makestick'), 1)
        self.assertEqual((MODULE / 'templates' / 'stick-grub.cfg').read_text(encoding='utf-8').count('tc_mode=makestick'),
                         1)

    def test_the_install_program_hands_the_mode_over(self):
        text = (SBIN / 'thinclient-install').read_text(encoding='utf-8')
        self.assertIn('tc_mode=(install|remove|makestick|erase|reset|check)', text)
        self.assertIn("if which == 'makestick':", text)
        self.assertIn("'/usr/local/sbin/thinclient-make-stick'", text)

    def test_the_vault_and_the_private_network_never_start_while_a_stick_is_made(self):
        for path in sorted(UNITS.glob('thinclient-*')):
            if path.is_file() and 'ConditionKernelCommandLine=!tc_mode=install' in path.read_text(encoding='utf-8'):
                self.assertIn('ConditionKernelCommandLine=!tc_mode=makestick', path.read_text(encoding='utf-8'),
                              path.name)

    def test_the_support_report_carries_the_note(self):
        text = (SBIN / 'thinclient-support-report').read_text(encoding='utf-8')
        self.assertIn("MAKE_STICK_NOTE = 'make-stick.log'", text)
        mod = load('boot=live tc_mode=makestick\n')
        self.assertEqual(mod.LOG, 'make-stick.log')


def load_install(cmdline_text):
    sys.dont_write_bytecode = True
    folder = Path(tempfile.mkdtemp())
    (folder / 'cmdline').write_text(cmdline_text, encoding='utf-8')
    os.environ['THINCLIENT_CMDLINE'] = str(folder / 'cmdline')
    loader = importlib.machinery.SourceFileLoader('thinclient_install_restart', str(SBIN / 'thinclient-install'))
    spec = importlib.util.spec_from_loader('thinclient_install_restart', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class TheRestart(unittest.TestCase):
    """The restart after "Make a new stick" (fixed 13 December 2026): P233 found on a virtual PC that, once the stick a
    PC started from is taken out, "systemctl reboot" hangs (its units are on the stick's system image). The person is
    asked to take that stick out here too, so the kernel restarts the PC, as in P233."""

    def setUp(self):
        self.mod = load_install('boot=live tc_mode=makestick systemd.unit=thinclient-install.target\n')
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.medium = self.folder / 'sdb'
        self.medium.write_bytes(b'')
        self.calls = []
        self.keys = []

    def fake_run(self, rc_reboot=0, rc_other=0):
        def run(command, **kwargs):
            self.calls.append(list(command))
            if list(command) == [self.mod.MAKE_STICK] and self.take_out and self.medium.exists():
                self.medium.unlink()   # taken out while the screen ran (the HP of 15 December 2026)
            return mock.Mock(returncode=rc_reboot if command[:2] == ['systemctl', 'reboot'] else rc_other)
        return run

    def main(self, take_out, rc_reboot=0, rc_other=0):
        self.take_out = take_out
        self.asked = []

        def ask(prompt):
            self.asked.append(prompt)
            if take_out and self.medium.exists():
                self.medium.unlink()
            return ''
        sysrq = self.folder / 'sysrq-trigger'

        def sleep(_):
            if sysrq.exists():
                self.keys.append(sysrq.read_text(encoding='ascii'))
        with mock.patch.object(self.mod, 'medium_disk', return_value=str(self.medium)), \
                mock.patch.object(self.mod.subprocess, 'run', self.fake_run(rc_reboot, rc_other)), \
                mock.patch.object(self.mod, 'ask', ask), mock.patch.object(self.mod, 'say'), \
                mock.patch.object(self.mod, 'SYSRQ', str(sysrq)), mock.patch.object(self.mod.time, 'sleep', sleep):
            return self.mod.main()

    def test_with_the_stick_out_the_kernel_restarts_the_pc_not_systemd(self):
        self.assertEqual(self.main(take_out=True), 0)
        self.assertEqual(self.asked, [], 'P264: nothing asks for the stick it started from to be taken out')
        self.assertEqual(self.calls, [[self.mod.MAKE_STICK]], 'systemctl is never asked once the stick is gone')
        self.assertEqual(self.keys, ['s', 'u', 'b'])
        self.assertEqual((self.folder / 'sysrq-trigger').read_text(encoding='ascii'), 'b')

    def test_with_the_medium_still_there_systemd_restarts_it_and_the_kernel_only_if_it_stalls(self):
        self.assertEqual(self.main(take_out=False), 0)
        self.assertEqual(self.calls, [[self.mod.MAKE_STICK], ['systemctl', 'reboot']])
        self.assertEqual((self.folder / 'sysrq-trigger').read_text(encoding='ascii'), 'b',
                         'still running after REBOOT_WAIT: the kernel restarts the PC')

    def test_systemd_refusing_falls_back_to_the_kernel(self):
        self.main(take_out=False, rc_reboot=1)
        self.assertEqual(self.calls[-1], ['systemctl', 'reboot'])
        self.assertEqual((self.folder / 'sysrq-trigger').read_text(encoding='ascii'), 'b')

    def test_the_make_stick_path_no_longer_calls_systemctl_reboot_itself(self):
        text = (SBIN / 'thinclient-install').read_text(encoding='utf-8')
        branch = text[text.index("if which == 'makestick':"):text.index("if which == 'erase':")]
        self.assertNotIn("'systemctl', 'reboot'", branch)
        self.assertIn('medium = medium_disk()', branch)
        self.assertLess(branch.index('medium = medium_disk()'), branch.index('[MAKE_STICK]'),
                        'the medium is found before the stick is taken out')
        self.assertIn('restart_after(medium)', branch)

    def test_install_remove_and_a_stopped_erase_restart_the_same_way(self):
        # The same request to take the stick out ends the install, remove and (when it stops) erase paths, so they
        # restart through the same helper (found in the single update's test, 13 December 2026).
        text = (SBIN / 'thinclient-install').read_text(encoding='utf-8')
        main = text[text.index('def main():'):]
        self.assertEqual(main.count("'systemctl', 'reboot'"), 0, 'only restart_after asks systemd')
        for mode in ('install', 'remove', 'erase'):
            with self.subTest(mode=mode):
                self.mod = load_install(f'boot=live tc_mode={mode} systemd.unit=thinclient-install.target\n')
                self.medium.write_bytes(b'')
                self.calls, self.keys = [], []
                with mock.patch.object(self.mod, 'block_devices', return_value=[]), \
                        mock.patch.object(self.mod, 'install_drive', return_value=None):
                    self.main(take_out=True, rc_other=1 if mode == 'erase' else 0)   # erase: it stopped
                self.assertNotIn(['systemctl', 'reboot'], self.calls)
                self.assertEqual(self.keys, ['s', 'u', 'b'])


if __name__ == '__main__':
    unittest.main()


class WhatComesNext(unittest.TestCase):
    """The screens say what the new stick or disk shows at its first start (single update, 13 December 2026): nothing
    of this machine's enrolment is written, so a Universal Client asks for the company's server address first (P235
    follow-up: no enrolment code), then shows its approval code; an image built for one company shows its approval
    code."""

    def test_the_text_follows_the_kind_of_image(self):
        mod = load('boot=live tc_mode=makestick systemd.unit=thinclient-install.target\n')
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        build = folder / 'build.json'
        for body, want in (({'universal': True}, True), ({'version': 'v1'}, False), (None, False)):
            if body is None:
                build.unlink(missing_ok=True)
            else:
                build.write_text(json.dumps(body), encoding='utf-8')
            self.assertEqual(mod.universal(str(build)), want)
        build.write_text('not json', encoding='utf-8')
        self.assertFalse(mod.universal(str(build)))
        text = mod.first_start_text('the PC', True)
        # P235 follow-up (15 December 2026, one code): the first-start page asks for the server address only
        self.assertIn("asks only for the company's server address", text)
        self.assertNotIn('enrolment code', text)
        self.assertLess(text.index('server address'), text.index('approval code'))
        self.assertEqual(mod.first_start_text('it', False), 'At its first start it shows its own approval code.')

    def test_the_erase_and_make_stick_screens_use_it(self):
        # P264: the make-stick screen shows only the agreed texts; the function stays for "Erase this PC"
        for name, uses in (('thinclient-erase-install', 2), ('thinclient-make-stick', 1)):
            text = (SBIN / name).read_text(encoding='utf-8')
            self.assertEqual(text.count('first_start_text('), uses, name)
            self.assertNotIn("asks for its own approval code at its first start.')", text)
            self.assertNotIn("say('At its first start it shows its own approval code.')", text)


class TheAgreedScreens(unittest.TestCase):
    """P264 (owner, 15 December 2026: "ok, agreed. add it to next update"): only the agreed texts, one per situation;
    the stick the PC started from is never listed, counted, written or asked to be taken out; the PC's own disks and
    the floppy are never shown; any failure ends on "Failed", never a traceback; paths and serials only in the report."""

    AGREED = {
        # item 203: the agreed texts of 28 December 2026 ("Plug in a USB stick of at least 16 GB.", "This stick is too
        # small. Use 16 GB or more.")
        'start': 'Make a new thin-client stick. Plug in a USB stick of at least 16 GB. Everything on it will be erased.',
        'none': 'No new USB stick found. Plug one in and press Enter.',
        'small': 'This stick is too small. Use 16 GB or more.',
        'one': 'Found: SanDisk Cruzer, 16 GB. Make the new stick on it? Everything on it will be erased.',
        'several': 'Which stick should become the new one?',
        'writing': "Making the new stick… about 5 minutes. Don't remove any stick.",
        'done': 'Done. Remove the new stick and press Enter to restart the PC.',
        'failed': 'The new stick could not be made. Nothing on this PC was changed. Try another stick.',
    }

    def setUp(self):
        self.mod = load('boot=live tc_mode=makestick systemd.unit=thinclient-install.target\n')
        self.mod.ECHO_STEPS = False
        self.started_stick = dict(disk('/dev/sda', children=['TC_EFI', 'TC_A', 'TC_B']), serial='BOOT')
        self.own = disk('/dev/nvme0n1', rm=False, tran='nvme', size=512 * GB)
        self.floppy = dict(disk('/dev/fd0', size=1474560, tran=None), model='', serial='')
        self.new = dict(disk('/dev/sdb'), vendor='SanDisk', model='Cruzer', serial='NEW1')
        self.src = {'kind': 'stick', 'slot': 'A', 'dir': '/run/live/medium', 'disk': '/dev/sda', 'data': '/dev/sda4'}
        self.info = {'version': 'v9', 'install_mb': 512, 'boot': {}, 'verified': True}
        self.notes, self.out, self.written, self.ran = [], [], [], []

    def screens(self, answers, devices, write=None, check=None, stick_start=True):
        answers = list(answers)
        devices = list(devices)

        def ask(prompt):
            self.out.append(('ask', prompt))
            return answers.pop(0) if answers else 'q'

        def block_devices(path=None):
            return devices[0] if len(devices) == 1 else devices.pop(0)

        def write_stick(path, info, src, code):
            self.written.append(path)
            if write:
                write()
            return 'verified'
        started = self.mod.started_from([self.started_stick], {'/dev/sda'})
        with mock.patch.object(self.mod, 'ask', ask), \
                mock.patch.object(self.mod, 'say', lambda text='': self.out.append(('say', text))), \
                mock.patch.object(self.mod, 'block_devices', block_devices), \
                mock.patch.object(self.mod, 'check_source', check or (lambda src: self.info)), \
                mock.patch.object(self.mod, 'start_code', return_value=b'x'), \
                mock.patch.object(self.mod, 'write_stick', write_stick), \
                mock.patch.object(self.mod, 'run', lambda command, check=True: self.ran.append(command)), \
                mock.patch.object(self.mod, 'note', lambda src, text: self.notes.append(text)):
            return self.mod.make(self.src, {'/dev/sda'}, started, {'/dev/sda', '/dev/sdb'}, stick_start)

    def shown(self):
        plain = re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', '\n'.join(t for k, t in self.out if k == 'say'))
        return plain

    def test_every_text_is_the_agreed_one(self):
        for name, text in self.AGREED.items():
            template, _ = self.mod.TEXTS[name]
            got = re.sub(r'\x1b\[[0-9;]*m', '', template).format(name='SanDisk Cruzer, 16 GB', size='4 GB')
            self.assertEqual(got, text, name)
        self.assertEqual([self.mod.TEXTS[n][1] for n in ('start', 'none', 'small', 'one', 'several', 'done', 'failed')],
                         ['Enter: look for it · Q: back', 'Enter: look again · Q: back', 'Enter: look again · Q: back',
                          'YES: go ahead · Enter: stop', 'number · Q: back', 'Enter: restart',
                          'Enter: back to the start'])

    def test_one_stick_found_written_after_yes_and_done_in_two_lines(self):
        everything = [self.started_stick, self.own, self.floppy, self.new]
        new_out = [self.started_stick, self.own, self.floppy]
        self.assertEqual(self.screens(['', 'YES', ''], [everything, everything, new_out]), 0)
        self.assertEqual(self.written, ['/dev/sdb'])
        shown = self.shown()
        for name in ('start', 'one', 'writing', 'done'):
            self.assertIn(self.AGREED[name], shown, name)
        for never in ('/dev/', 'nvme', 'fd0', 'BOOT', 'NEW1', 'serial', 'take out', 'Take out', 'Traceback'):
            self.assertNotIn(never, shown, never)
        self.assertTrue(shown.rstrip().endswith(self.AGREED['done']), 'Done is the last text')
        self.assertIn('/dev/sdb', self.notes[-1], 'the device goes to the support report')
        self.assertIn('NEW1', self.notes[-1])
        self.assertEqual(self.ran, [], 'nothing wiped after a stick that was made')

    def test_done_waits_until_the_new_stick_is_out(self):
        """16 December 2026, virtual PC: the new stick left in at the restart, the PC found two sticks with the same
        partition names, started from a mix of the two and wrote its boot state on the new one. Enter with the new
        stick still in shows the same Done screen again; the PC restarts once it is out."""
        everything = [self.started_stick, self.new]
        self.assertEqual(self.screens(['', 'YES', '', '', ''], [everything, everything, everything, everything,
                                                                [self.started_stick]]), 0)
        shown = self.shown()
        self.assertEqual(shown.count(self.AGREED['done']), 3, 'Done again for each Enter while the stick is in')
        self.assertTrue(shown.rstrip().endswith(self.AGREED['done']))
        self.assertEqual([t for k, t in self.out if k == 'ask'][-1].strip(), 'Enter: restart')

    def test_only_the_started_from_stick_and_own_disks_in_means_no_stick_found(self):
        self.assertEqual(self.screens(['', '', 'q', 'q'], [[self.started_stick, self.own, self.floppy]]), 1)
        self.assertIn(self.AGREED['none'], self.shown())
        self.assertEqual(self.written, [])

    def test_the_started_from_stick_plugged_back_in_is_never_offered(self):
        back = dict(self.started_stick, path='/dev/sdc')
        self.assertEqual(self.screens(['', 'q', 'q'], [[back, self.own]]), 1)
        self.assertIn(self.AGREED['none'], self.shown())
        self.assertNotIn('Found:', self.shown())

    def test_a_stick_plugged_in_before_the_screen_is_offered_when_the_start_is_known(self):
        """P293 (owner, 17 December 2026, the old PC): a stick plugged in before "Make a new stick" asked for it was
        not found, and "Enter: look again" only repeated. With the start device known (P274: result=own), such a
        stick is offered like one plugged in later; the stick the PC started from still never is."""
        early = dict(disk('/dev/sdb', children=['TC_EFI', 'TC_A', 'TC_B']), vendor='SanDisk', model='Cruzer',
                     serial='OLD1')
        everything = [self.started_stick, self.own, early]
        started = self.mod.started_from([self.started_stick], {'/dev/sda'})
        # unknown start (a menu before P274): still left out, as before
        self.assertIn('in at the start', self.mod.refusal(early, {'/dev/sda'}, {'/dev/sda', '/dev/sdb'}, 8 * GB,
                                                          started, True))
        # known start: offered, written after YES
        self.assertEqual(self.mod.refusal(early, {'/dev/sda'}, {'/dev/sda', '/dev/sdb'}, 8 * GB, started, False), '')
        self.assertNotEqual(self.mod.refusal(self.started_stick, {'/dev/sda'}, {'/dev/sda', '/dev/sdb'}, 8 * GB,
                                             started, False), '', 'never the stick this runs from')
        answers = ['', 'YES', '']
        devices = [everything, everything, [self.started_stick, self.own]]
        out = self.screens(answers, devices, stick_start=False)
        self.assertEqual(out, 0)
        self.assertEqual(self.written, ['/dev/sdb'])
        self.assertIn('Found: SanDisk Cruzer, 16 GB.', self.shown())
        self.assertNotIn(self.AGREED['none'], self.shown())

    def test_the_start_is_known_only_from_p274_s_note_for_this_stick(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        path = os.path.join(folder, 'thinclient-own-device')
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write('result=own\ndisk=sda\nslot=/dev/sda2\nesp=0000\nloader=grub\n')
        note = self.mod.own_device(path)
        self.assertEqual(note['result'], 'own')
        self.assertTrue(self.mod.start_known(self.src, note))
        self.assertFalse(self.mod.start_known(dict(self.src, disk='/dev/sdc'), note), 'another disk than the slot\'s')
        self.assertFalse(self.mod.start_known(dict(self.src, kind='desktop'), note))
        self.assertFalse(self.mod.start_known(self.src, {'result': 'by-name', 'reason': 'the loader named no partition'}))
        self.assertFalse(self.mod.start_known(self.src, self.mod.own_device(os.path.join(folder, 'missing'))))

    def test_each_look_logs_every_disk_and_why_it_was_not_offered(self):
        """P296 (18 December 2026, the old PC): a stick plugged in before the menu choice was never offered and the log
        could not say why. Each look now logs every disk, how it is connected and why it was or was not offered; an
        Enter with nothing changed adds no lines. Nothing of it reaches the screen."""
        early = dict(disk('/dev/sdb', children=['TC_EFI', 'TC_A', 'TC_B']), vendor='SanDisk', model='Cruzer',
                     serial='OLD1')
        self.assertEqual(self.screens(['', '', '', 'q', 'q'], [[self.started_stick, self.own, early]]), 1)
        looks = [n for n in self.notes if n.startswith('look:')]
        self.assertEqual(len(looks), 1, 'the same look twice is logged once')
        text = looks[0]
        self.assertIn('0 offered, 0 too small, 3 not shown', text)
        self.assertIn('/dev/sdb', text)
        self.assertIn('[usb, removable, thin-client stick]: a thin-client stick that was in at the start', text)
        self.assertIn('/dev/sda', text)
        self.assertIn('never written', text)
        self.assertIn('[nvme, fixed]: not a removable (USB) disk', text)
        self.assertNotIn('in at the start', self.shown())
        self.assertNotIn('/dev/', self.shown())

    def test_a_changed_look_is_logged_again(self):
        self.screens(['', '', '', 'q', 'q'], [[self.started_stick], [self.started_stick],
                                              [self.started_stick, self.new], [self.started_stick, self.new]])
        looks = [n for n in self.notes if n.startswith('look:')]
        self.assertEqual(len(looks), 2)
        self.assertIn('1 offered', looks[1])
        self.assertIn('/dev/sdb', looks[1])

    def test_the_start_facts_say_which_disk_the_system_runs_from_and_how_it_is_connected(self):
        """A BIOS that starts a USB stick plugged in at power-on instead of the PC's own disk shows in the log: the
        system then runs from a removable USB disk."""
        line = 'boot=live tc_mode=makestick tc_loader=grub-pc tc_esp=0000aaaa-0000-0000-0000-000000000001'
        note = {'result': 'own', 'disk': 'sdb', 'loader': 'grub'}
        usb = dict(disk('/dev/sdb', children=['TC_EFI', 'TC_A', 'TC_B']), serial='STK')
        src = dict(self.src, disk='/dev/sdb')
        text = self.mod.start_facts(src, {'/dev/sdb'}, {'/dev/sda', '/dev/sdb'}, note=note, line=line,
                                    devices=[self.own, usb])
        self.assertIn('loader=grub-pc tc_esp given', text)
        self.assertIn('own-device: disk=sdb loader=grub result=own', text)
        self.assertIn('runs from: /dev/sdb', text)
        self.assertIn('[usb, removable, thin-client stick]', text)
        self.assertIn('in at the start: /dev/sda, /dev/sdb', text)
        none = self.mod.start_facts(self.src, set(), set(), note={}, line='boot=live', devices=[])
        self.assertIn('own-device: no note', none)
        self.assertIn('no tc_esp', none)

    def test_too_small(self):
        small = dict(self.new, size=4 * GB + 10)
        self.assertEqual(self.screens(['', 'q', 'q'], [[self.started_stick, small]]), 1)
        self.assertIn(self.AGREED['small'], self.shown())

    def test_several_found_by_number_then_confirmed(self):
        other = dict(disk('/dev/sdc', size=32 * GB), vendor='Kingston', model='DT', serial='NEW2')
        both = [self.started_stick, self.new, other]
        self.assertEqual(self.screens(['', '2', 'YES', ''], [both, both, [self.started_stick, self.new]]), 0)
        shown = self.shown()
        self.assertIn(self.AGREED['several'], shown)
        self.assertIn('1. SanDisk Cruzer, 16 GB', shown)
        self.assertIn('2. Kingston DT, 32 GB', shown)
        self.assertIn('Found: Kingston DT, 32 GB.', shown)
        self.assertEqual(self.written, ['/dev/sdc'])

    def test_enter_at_found_stops_with_nothing_written(self):
        self.assertEqual(self.screens(['', '', 'q'], [[self.started_stick, self.new]]), 1)
        self.assertEqual(self.written, [])

    def test_a_write_failure_ends_on_failed_and_back_to_the_start(self):
        def broken():
            raise OSError(5, 'Input/output error')
        self.assertEqual(self.screens(['', 'YES', '', 'q'], [[self.started_stick, self.new]], write=broken), 1)
        shown = self.shown()
        self.assertIn(self.AGREED['failed'], shown)
        self.assertGreater(shown.rindex(self.AGREED['start']), shown.index(self.AGREED['failed']), 'back to the start')
        self.assertNotIn('Input/output', shown)
        self.assertNotIn('Traceback', shown)
        self.assertIn('Input/output error', self.notes[-1])
        self.assertIn('/dev/sdb', self.notes[-1])
        # the unfinished stick, still in, loses what was written (no second set of TC_* names at the next start)
        self.assertIn(['wipefs', '-a', '/dev/sdb'], self.ran)
        self.assertIn(['sgdisk', '--zap-all', '/dev/sdb'], self.ran)
        self.assertFalse([c for c in self.ran if '/dev/sda' in ' '.join(c)], 'never the started-from stick')

    def test_a_failed_stick_that_was_pulled_is_not_looked_for(self):
        def broken():
            raise OSError(5, 'Input/output error')
        self.screens(['', 'YES', '', 'q'], [[self.started_stick, self.new], [self.started_stick, self.new],
                                             [self.started_stick]], write=broken)
        self.assertIn(self.AGREED['failed'], self.shown())
        self.assertEqual(self.ran, [])

    def test_any_error_ends_on_failed_even_one_never_expected(self):
        def broken():
            raise LookupError('unknown encoding: ascii')
        self.screens(['', 'YES', '', 'q'], [[self.started_stick, self.new]], write=broken)
        self.assertIn(self.AGREED['failed'], self.shown())
        self.assertIn('LookupError', self.notes[-1])

    def test_a_source_that_cannot_be_copied_ends_on_failed(self):
        def refused(src):
            raise self.mod.Refused('the running slot has no version file')
        self.assertEqual(self.screens(['', '', 'q'], [[self.started_stick, self.new]], check=refused), 1)
        self.assertIn(self.AGREED['failed'], self.shown())
        self.assertNotIn('version file', self.shown())
        self.assertEqual(self.written, [])

    def test_the_stick_swapped_after_it_was_chosen_is_not_written(self):
        swapped = dict(self.new, serial='OTHER')
        self.screens(['', 'YES', '', 'q'], [[self.started_stick, self.new], [self.started_stick, swapped],
                                             [self.started_stick]])
        self.assertEqual(self.written, [])
        self.assertIn(self.AGREED['failed'], self.shown())
        self.assertEqual(self.ran, [], 'a stick swapped in is never wiped')

    def test_writing_fails_when_the_started_from_stick_was_taken_out(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        src = dict(self.src, disk=str(folder / 'gone'))
        with self.assertRaisesRegex(self.mod.Refused, 'taken out'):
            self.mod.write_stick('/dev/sdb', self.info, src, None)


class TheKernelRestartNeedsNoCodec(unittest.TestCase):
    """P264: the HP of 15 December 2026 crashed in kernel_restart with "LookupError: unknown encoding: ascii" once the
    stick the system runs from was taken out (no codec could be loaded from it). It now writes bytes with os.write."""

    def test_no_text_file_is_opened(self):
        mod = load_install('boot=live tc_mode=makestick systemd.unit=thinclient-install.target\n')
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        sysrq = folder / 'sysrq-trigger'
        keys = []

        def no_codec(*args, **kwargs):
            raise LookupError('unknown encoding: ascii')

        def sleep(_):
            keys.append(sysrq.read_bytes())
        with mock.patch('builtins.open', no_codec), mock.patch.object(mod, 'SYSRQ', str(sysrq)), \
                mock.patch.object(mod.time, 'sleep', sleep):
            mod.kernel_restart()
        self.assertEqual(keys, [b's', b'u', b'b'])

    def test_a_key_that_fails_is_skipped_and_the_reset_still_tried(self):
        mod = load_install('boot=live tc_mode=makestick systemd.unit=thinclient-install.target\n')
        tried = []

        def fake_open(path, flags, mode=0o777):
            tried.append(path)
            raise OSError(5, 'Input/output error')
        with mock.patch.object(mod.os, 'open', fake_open), mock.patch.object(mod.time, 'sleep'):
            mod.kernel_restart()
        self.assertEqual(len(tried), 3)


class TheNodesComeBack(unittest.TestCase):
    """P296 (19 December 2026): "Erase this PC and install the thin client only" on a virtual PC's NVMe disk stopped with
    "/dev/nvme0n1p2 could not be mounted: ... Can't lookup blockdev": writing the start code into the disk's first
    sector makes udev re-read it, and the partitions' nodes go away for a moment. The write waits for them after every
    change, and a mount that finds no node waits and tries again."""

    def setUp(self):
        self.mod = load('boot=live tc_mode=makestick\n')
        self.calls = []

        def fake_run(command, *args, **kwargs):
            self.calls.append(list(command))
            return mock.Mock(returncode=0, stdout='', stderr='')
        patch = mock.patch.object(self.mod.subprocess, 'run', fake_run)
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(self.mod.time, 'sleep', lambda s: None)
        patch.start()
        self.addCleanup(patch.stop)

    def test_it_waits_for_every_node_and_settles_udev(self):
        answers = iter([False, False, True, True, True])   # p2 away twice, then both there
        with mock.patch.object(self.mod, 'is_block', lambda d: next(answers)):
            self.assertTrue(self.mod.wait_nodes(['/dev/nvme0n1p1', '/dev/nvme0n1p2']))
        self.assertGreaterEqual(self.calls.count(['udevadm', 'settle']), 2)

    def test_it_gives_up_after_a_bounded_wait(self):
        with mock.patch.object(self.mod, 'is_block', lambda d: d != '/dev/nvme0n1p2'):
            with self.assertRaises(self.mod.Refused) as caught:
                self.mod.wait_nodes(['/dev/nvme0n1p1', '/dev/nvme0n1p2'], tries=3)
        self.assertIn('/dev/nvme0n1p2', str(caught.exception))
        self.assertEqual(self.calls.count(['udevadm', 'settle']), 3)

    def test_a_mount_that_found_no_node_is_tried_again(self):
        results = iter([mock.Mock(returncode=32, stdout='', stderr="mount: fsconfig() failed: /dev/nvme0n1p2: Can't lookup blockdev."),
                        mock.Mock(returncode=0, stdout='', stderr='')])
        mounts = []

        def fake_run(command, *args, **kwargs):
            if command[0] == 'mount':
                mounts.append(command)
                return next(results)
            return mock.Mock(returncode=0, stdout='', stderr='')
        waited = []
        with mock.patch.object(self.mod.subprocess, 'run', fake_run), \
                mock.patch.object(self.mod, 'is_block', lambda d: True), \
                mock.patch.object(self.mod, 'wait_nodes', lambda devices: waited.append(list(devices))):
            with self.mod.mounted_dev('/dev/nvme0n1p2', rw=True):
                pass
        self.assertEqual(len(mounts), 2)
        self.assertEqual(waited, [['/dev/nvme0n1p2']])

    def test_another_mount_error_is_not_retried(self):
        mounts = []

        def fake_run(command, *args, **kwargs):
            if command[0] == 'mount':
                mounts.append(command)
                return mock.Mock(returncode=32, stdout='', stderr='mount: wrong fs type, bad option, bad superblock')
            return mock.Mock(returncode=0, stdout='', stderr='')
        with mock.patch.object(self.mod.subprocess, 'run', fake_run), mock.patch.object(self.mod, 'is_block', lambda d: True):
            with self.assertRaises(self.mod.Refused):
                with self.mod.mounted_dev('/dev/sdb2'):
                    pass
        self.assertEqual(len(mounts), 1)

    def test_the_write_waits_after_each_change_and_releases_the_disk_first(self):
        text = (SBIN / 'thinclient-make-stick').read_text(encoding='utf-8')
        write = text[text.index('def write_stick('):text.index('# ---------- the note for the support report')]
        self.assertLess(write.index('release(disk)'), write.index("run(['wipefs', '-a', child['path']]"))
        self.assertLess(write.index('os.pwrite(fd, code, 0)'), write.index('wait_nodes(parts.values())'))
        self.assertLess(write.index('wait_nodes(parts.values())'), write.index("step('Writing the system (a few minutes)...')"))
        self.assertGreater(write.rindex('wait_nodes(parts.values())'), write.index("run(['sgdisk', '-A', '6:set:60', disk])"))
        reread = text[text.index('def reread('):text.index('def release(')]
        self.assertIn('is_block(p)', reread, 'the nodes are block devices, not only names')

    def test_release_unmounts_and_switches_swap_off(self):
        dev = {'path': '/dev/nvme0n1', 'children': [
            {'path': '/dev/nvme0n1p1', 'fstype': 'vfat', 'mountpoints': ['/boot/efi']},
            {'path': '/dev/nvme0n1p2', 'fstype': 'swap', 'mountpoints': ['[SWAP]']},
            {'path': '/dev/nvme0n1p3', 'fstype': 'ntfs', 'mountpoints': [None]}]}
        ran = []
        with mock.patch.object(self.mod, 'block_devices', lambda disk: [dev]), \
                mock.patch.object(self.mod, 'run', lambda command, check=True: ran.append(command)):
            self.mod.release('/dev/nvme0n1')
        self.assertIn(['umount', '/boot/efi'], ran)
        self.assertIn(['swapoff', '/dev/nvme0n1p2'], ran)
        self.assertNotIn(['umount', '[SWAP]'], ran)

    def test_partitions_are_named_by_the_kernel_never_by_adding_a_number(self):
        text = (SBIN / 'thinclient-make-stick').read_text(encoding='utf-8')
        self.assertNotRegex(text, r"f'\{disk\}p?\{")   # nvme0n1p2, mmcblk0p2: sysfs names them (partitions())
