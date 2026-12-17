"""P226 (owner, 12 December 2026: "go for it"): "Make a new stick" from a thin client. A stick or an office desktop
writes a fresh stick onto a second, removable disk from its own good version, laid out as build_stick.sh makes one,
without its identity; the disk it started from, a fixed disk and a disk too small are refused."""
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

    def test_the_stick_fits_an_8_gb_stick_as_build_stick_sh_allows(self):
        self.assertEqual(self.mod.install_mb_for(200 * 1048576), 320)
        self.assertEqual(self.mod.install_mb_for(10), 256)
        self.assertEqual(self.mod.total_mb(self.mod.install_mb_for(700 * 1048576)), 6411, "the stick of 12 December")
        self.assertLessEqual(self.mod.total_mb(self.mod.install_mb_for(1100 * 1048576)), 7300)
        build = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        self.assertIn('slot_mb=2560', build)
        self.assertIn('efi_mb=200 data_mb=64 vault_mb=64', build)
        self.assertEqual((self.mod.EFI_MB, self.mod.SLOT_MB, self.mod.DATA_MB, self.mod.VAULT_MB), (200, 2560, 64, 64))


class TheNewStick(unittest.TestCase):
    def setUp(self):
        self.mod = load('boot=live tc_mode=makestick\n')
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / 'boot.tar').write_bytes(boot_set('v9'))
        self.info = {'version': 'v9', 'boot': self.mod.ts.boot_members(str(self.tmp / 'boot.tar'))}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_its_efi_partition_is_build_stick_sh_s_with_the_new_line(self):
        files = self.mod.efi_files(self.info)
        self.assertEqual(files['EFI/BOOT/BOOTX64.EFI'], b'shim')
        self.assertEqual(files['EFI/BOOT/grubx64.efi'], b'sdboot')
        self.assertEqual(files['EFI/debian/grub.cfg'], b'loader')
        self.assertEqual(files['EFI/thinclient/boot/current/menu.cfg'], b'menu')
        entries = sorted(n for n in files if n.startswith('loader/entries/'))
        self.assertEqual(entries, ['loader/entries/tc-l0-reset.conf', 'loader/entries/tc-m0-makestick.conf', 'loader/entries/tc-m3-erase.conf', 'loader/entries/tc-m4-install.conf', 'loader/entries/tc-m5-check.conf',
                                   'loader/entries/tc-z1-good-A.conf'])
        good = files['loader/entries/tc-z1-good-A.conf'].decode()
        self.assertIn('live-media=/dev/disk/by-label/TC_A tc_slot=A', good)
        self.assertNotIn('toram', good, 'the start\'s own words are not copied into the new menu')
        self.assertEqual(files['loader/loader.conf'], tcsdboot.loader_conf(0).encode())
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


class TheMenus(unittest.TestCase):
    def test_a_stick_and_a_desktop_offer_it_never_as_the_default_and_without_a_slot(self):
        stick = tcsdboot.stick_entries({'slot': 'B'}, {'B': 'boot=live'}, 'Unformat')
        line = stick['tc-m0-makestick'][1]
        self.assertIn('live-media=/dev/disk/by-label/TC_B tc_mode=makestick systemd.unit=thinclient-install.target',
                      line)
        self.assertNotIn('tc_slot=', line)
        desk = tcsdboot.desktop_entries({'slot': 'B', 'trial': 'A'}, {'B': 'boot=live'}, 'Unformat', 'ABCD-1234')
        line = desk['tc-m0-makestick'][1]
        self.assertIn('live-media=/dev/disk/by-uuid/ABCD-1234 live-media-path=/live-b tc_route=desktop '
                      'tc_data=ABCD-1234 tc_mode=makestick', line, 'the good slot, never the trial')
        self.assertNotIn('tc_slot=', line)
        self.assertFalse(re.match(tcsdboot.DEFAULT.replace('*', '.*'), 'tc-m0-makestick'))
        grub = (MODULE / 'templates/desktop-grub.cfg').read_text(encoding='utf-8')
        body = grub.split('menuentry "Make a new stick"')[1].split('\n}')[0]
        self.assertIn('live-media-path=/$tcgood tc_route=desktop tc_data=@DATA_UUID@ tc_mode=makestick', body)
        self.assertNotIn('tc_slot', body)
        self.assertLess(grub.index('menuentry "@NAME@"'), grub.index('menuentry "Make a new stick"'))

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
        'start': 'Make a new thin-client stick. Plug in the USB stick you want to make (at least 8 GB). Everything on it '
                 'will be erased.',
        'none': 'No new USB stick found. Plug one in and press Enter.',
        'small': 'This stick is too small (4 GB). Plug in one with at least 8 GB and press Enter.',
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
