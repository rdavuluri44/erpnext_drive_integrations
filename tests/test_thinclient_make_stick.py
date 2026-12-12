"""P226 (owner, 12 December 2026: "go for it"): "Make a new stick" from a thin client. A stick or an office desktop
writes a fresh stick onto a second, removable disk from its own good version, laid out as build_stick.sh makes one,
without its identity; the disk it started from, a fixed disk and a disk too small are refused."""
import hashlib
import importlib.machinery
import importlib.util
import io
import os
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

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

    def test_a_thin_client_stick_in_at_the_start_must_be_plugged_in_again(self):
        old = disk('/dev/sdb', children=['TC_EFI', 'TC_A', 'TC_B'])
        self.assertIn('plug it in again', self.why(old, at_start={'/dev/sdb'}))
        self.assertEqual(self.why(old, at_start=set()), '', 'plugged in after the screen started: may be rewritten')
        self.assertEqual(self.why(disk('/dev/sdb'), at_start={'/dev/sdb'}), '', 'a plain stick may be in from the start')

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
        self.assertEqual(entries, ['loader/entries/tc-m0-makestick.conf', 'loader/entries/tc-m1-remove.conf',
                                   'loader/entries/tc-m2-install.conf', 'loader/entries/tc-z1-good-A.conf'])
        good = files['loader/entries/tc-z1-good-A.conf'].decode()
        self.assertIn('live-media=/dev/disk/by-label/TC_A tc_slot=A', good)
        self.assertNotIn('toram', good, 'the start\'s own words are not copied into the new menu')
        self.assertEqual(files['loader/loader.conf'], tcsdboot.loader_conf(0).encode())
        modules = sorted(n for n in files if n.startswith('EFI/debian/i386-pc/'))
        self.assertEqual(modules, ['EFI/debian/i386-pc/command.lst', 'EFI/debian/i386-pc/part_gpt.mod'],
                         'core.img goes into the gap, boot.img into the MBR')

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
        self.assertIn('tc_mode=(install|remove|makestick)', text)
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


if __name__ == '__main__':
    unittest.main()
