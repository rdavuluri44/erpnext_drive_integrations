"""P303 part B, build once (owner, 19 December 2026: "go, all six as recommended", decision 2): one image built with the
production keys; the test parts only in a test add-on (a second start-up image) that test sticks load; the release
files are compared with the tested set and scanned for test parts before signing."""
import base64
import gzip
import hashlib
import io
import json
import re
import os
import shutil
import struct
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
sys.dont_write_bytecode = True
import release_scan  # noqa: E402
import test_addon  # noqa: E402

sys.path.insert(0, str(MODULE / 'rootfs' / 'usr' / 'local' / 'lib' / 'thinclient'))
import tcsdboot as sdboot  # noqa: E402
import tcseal  # noqa: E402

PUBLIC = bytes([0x99, 0x00, 0x33]) + b'\x04' + bytes(50)     # an old-format public-key packet (tag 6), shape only
SECRET = bytes([0x95, 0x00, 0x10]) + bytes(16)                # tag 5: a secret key
SECRET_NEW = bytes([0xC5, 0x10]) + bytes(16)                  # new format, tag 5


class AddonImageTest(unittest.TestCase):
    def test_carries_the_test_key_and_the_step_only(self):
        files = test_addon.read_cpio(test_addon.build_addon(PUBLIC))
        self.assertEqual(files[test_addon.TEST_KEYRING][1], PUBLIC)
        self.assertEqual(sorted(p for p, (m, d) in files.items() if m & 0o100000),
                         sorted([test_addon.TEST_KEYRING, test_addon.ORDER, test_addon.STEP]))
        self.assertEqual(files[test_addon.STEP][0] & 0o777, 0o755)
        # folders the release start-up image already has keep their mode (Linux sets it again on unpacking)
        for folder in ('etc', 'etc/thinclient', 'scripts'):
            self.assertEqual(files[folder][0], 0o040755)
        # nothing under lib (a link to usr/lib in the release image: a folder there would replace it)
        self.assertFalse(any(p == 'lib' or p.startswith('lib/') for p in files))

    def test_same_bytes_every_build_and_padded(self):
        a, b = test_addon.build_addon(PUBLIC), test_addon.build_addon(PUBLIC)
        self.assertEqual(a, b)
        self.assertEqual(len(a) % 512, 0)

    def test_refuses_a_secret_or_armoured_key(self):
        for blob in (SECRET, SECRET_NEW, b'-----BEGIN PGP PRIVATE KEY BLOCK-----', b'-----BEGIN PGP PUBLIC KEY', b''):
            with self.assertRaises(ValueError):
                test_addon.build_addon(blob)

    def test_step_writes_memory_only(self):
        step = test_addon.step_text(True)
        self.assertIn('ttyS1', step)
        self.assertIn('WLR_RENDERER=pixman', step)
        self.assertIn('update-keyring.gpg', step)
        self.assertIn(test_addon.MARK_RUN, step)
        self.assertFalse(re.search(r'^\s*u?mount\b', step, re.M))   # no slot, stick or partition is touched
        self.assertNotIn('WLR_RENDERER', test_addon.step_text(False))
        for line in step.splitlines():
            if line.startswith('ExecStart='):   # a unit's command, written by the step, run later (checked below)
                continue
            if '>' in line and not line.strip().startswith('#'):
                target = line.split('>')[-1].strip().strip('"')
                self.assertTrue(target.startswith(('$R/', '/dev/console', test_addon.MARK_RUN)), line)

    def test_monitors_unit_only_switches_virtual_ports(self):
        """The virtual PC's further outputs: the unit writes nothing but "on" to virtio-gpu ports' status files, only
        when there is more than one such port, before thinclient-host decides."""
        unit = test_addon.MONITORS_UNIT_TEXT
        step = test_addon.step_text(True)
        self.assertIn(f'cat > "$R/etc/systemd/system/{test_addon.MONITORS_UNIT}"', step)
        self.assertIn('Before=thinclient-host-mode.service', unit)
        command = [ln for ln in unit.splitlines() if ln.startswith('ExecStart=')][0]
        self.assertNotIn('$', command.replace('$$', ''))   # every shell "$" escaped from systemd
        targets = re.findall(r'(?<![0-9])>\s*([^\s;]+)', command)   # not 2>&1
        self.assertEqual(sorted(set(targets)), ['$$s', '/dev/null'])
        self.assertIn('for s in /sys/class/drm/card*-Virtual-*/status', command)
        self.assertIn('[ "$$n" -gt 1 ] || exit 0', command)
        for path in (f'etc/systemd/system/{test_addon.MONITORS_UNIT}',
                     f'etc/systemd/system/multi-user.target.wants/{test_addon.MONITORS_UNIT}'):
            self.assertIn(path, test_addon.RUNNING_PATHS)

    def test_order_runs_the_step(self):
        self.assertIn('/scripts/live-bottom/thinclient-test-addon', test_addon.ORDER_TEXT)


class BootLinesTest(unittest.TestCase):
    def entries(self):
        return sdboot.stick_entries({'slot': 'A', 'trial': 'B', 'boot_trial': ''}, {'A': 'quiet', 'B': 'quiet'},
                                    'Thin Client', versions={'A': '1', 'B': '2'})

    def test_systemd_boot_lines_get_the_addon_once_and_first(self):
        for _, (_, text) in self.entries().items():
            once = test_addon.sd_with_addon(text)
            self.assertEqual(once.count(f'initrd /{test_addon.ESP_PATH}'), 1)
            # 23 December 2026: the add-on is the first initrd line, before the release start-up image
            initrds = [line for line in once.splitlines() if line.startswith('initrd ')]
            self.assertEqual(initrds[0], f'initrd /{test_addon.ESP_PATH}')
            self.assertTrue(initrds[-1].startswith('initrd /EFI/thinclient/slots/'), initrds)
            self.assertEqual(len(initrds), 2)
            self.assertEqual(test_addon.sd_with_addon(once), once)
            self.assertEqual(test_addon.sd_without_addon(once), text)

    def test_seal_prediction_matches_systemd_boot_with_the_addon_first(self):
        """systemd-boot joins several initrds padding every one but the last to 4 bytes; the seal's PCR 9 prediction
        (thinclient-stick seal_starts) joins tcseal.entry's initrd files without padding. With the add-on (a multiple
        of 512 bytes) first, both are the same bytes, also for a release initrd.img that is not a multiple of 4."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        addon = test_addon.build_addon(PUBLIC)
        self.assertEqual(len(addon) % 4, 0)
        (root / test_addon.ESP_DIR).mkdir(parents=True)
        (root / test_addon.ESP_PATH).write_bytes(addon)
        slot = root / 'EFI' / 'thinclient' / 'slots' / 'A'
        slot.mkdir(parents=True)
        (slot / 'vmlinuz').write_bytes(b'k')
        (slot / 'initrd.img').write_bytes(b'\x28\xb5\x2f\xfd' + b'i' * 1000 + b'xy')   # 4n + 2 bytes, as b91c841's
        self.assertEqual((slot / 'initrd.img').stat().st_size % 4, 2)
        good = self.entries()['tc-z1-good-A'][1]

        def joins(text):
            conf = root / 'x.conf'
            conf.write_text(text)
            _, files, cmdline = tcseal.entry(str(root), str(conf))
            blobs = [Path(f).read_bytes() for f in files]
            predicted = b''.join(blobs)
            sdboot_join = b''.join(b + b'\0' * (-len(b) % 4) for b in blobs[:-1]) + blobs[-1]
            return predicted, sdboot_join, cmdline

        predicted, joined, cmdline = joins(test_addon.sd_with_addon(good))
        self.assertEqual(predicted, joined)
        self.assertTrue(cmdline.startswith('initrd=\\EFI\\thinclient\\test\\tc-test-addon.img initrd=\\EFI\\'), cmdline)
        # the order used before 23 December (the add-on after initrd.img) is where the two parted
        lines = good.splitlines(keepends=True)
        last = max(i for i, line in enumerate(lines) if line.startswith('initrd '))
        lines.insert(last + 1, f'initrd /{test_addon.ESP_PATH}\n')
        predicted, joined, _ = joins(''.join(lines))
        self.assertNotEqual(predicted, joined)

    def test_other_lines_untouched(self):
        windows = sdboot.windows_entry()
        self.assertEqual(test_addon.sd_with_addon(windows), windows)
        self.assertEqual(test_addon.sd_with_addon('title x\nlinux /a\ninitrd /b\n'), 'title x\nlinux /a\ninitrd /b\n')

    def test_grub_menu(self):
        menu = (MODULE / 'templates' / 'stick-grub.cfg').read_text()
        once = test_addon.grub_with_addon(menu)
        self.assertEqual(once.count('initrd /initrd.img $tcaddon'), menu.count('initrd /initrd.img'))
        self.assertEqual(once.count(test_addon.GRUB_SET), 1)
        self.assertEqual(test_addon.grub_with_addon(once), once)
        self.assertEqual(test_addon.grub_without_addon(once), menu)

    def test_serial_console_on_test_lines_only_once_and_last(self):
        """28 December 2026: the release profile has serial_log off; the applier adds the serial console to a test
        stick's lines, so /dev/console is the virtual PC's first serial port as before (the last console= wins)."""
        for _, (_, text) in self.entries().items():
            self.assertNotIn('console=ttyS0', text)
            once = test_addon.sd_with_serial(test_addon.sd_with_addon(text))
            options = [line for line in once.splitlines() if line.startswith('options ')]
            self.assertEqual(len(options), 1)
            self.assertTrue(options[0].endswith(' ' + test_addon.TEST_SERIAL), options[0])
            self.assertEqual(options[0].count('console=ttyS0'), 1)
            self.assertEqual(test_addon.sd_with_serial(once), once)
            self.assertEqual(test_addon.sd_without_addon(once), text)
        built_on = 'options boot=live console=tty0 console=ttyS0,115200n8 panic=10'   # an image with serial_log on
        entry = f'{test_addon.SD_MARK}\ntitle x\nlinux /a\ninitrd /b\n{built_on}\n'
        self.assertEqual(test_addon.sd_with_serial(entry), entry)
        self.assertEqual(test_addon.sd_without_addon(entry), entry)
        windows = sdboot.windows_entry()
        self.assertEqual(test_addon.sd_with_serial(windows), windows)

    def test_grub_menu_serial_console(self):
        menu = (MODULE / 'templates' / 'stick-grub.cfg').read_text()
        once = test_addon.grub_with_serial(test_addon.grub_with_addon(menu))
        self.assertEqual(once.count(f'linux /vmlinuz {test_addon.TEST_SERIAL} '), menu.count('linux /vmlinuz '))
        self.assertEqual(test_addon.grub_with_serial(once), once)
        self.assertEqual(test_addon.grub_without_addon(once), menu)
        built_on = menu.replace('@CMDLINE@', 'boot=live console=tty0 console=ttyS0,115200n8')
        self.assertEqual(test_addon.grub_with_serial(built_on), built_on)
        desktop = (MODULE / 'templates' / 'desktop-grub.cfg').read_text()
        once = test_addon.grub_with_serial(desktop)
        self.assertEqual(once.count(test_addon.TEST_SERIAL), desktop.count('/vmlinuz @CMDLINE@'))
        self.assertGreater(once.count(test_addon.TEST_SERIAL), 0)
        self.assertEqual(test_addon.grub_without_serial(once), desktop)


def gpt_disk(path, parts):
    """A small disk image with a GPT naming [(name, first lba, last lba)]."""
    with open(path, 'wb') as f:
        f.truncate(4 << 20)
        f.seek(512)
        f.write(b'EFI PART' + bytes(64) + struct.pack('<QII', 2, 128, 128))
        for i, (name, first, last) in enumerate(parts):
            f.seek(1024 + 128 * i)
            f.write(os.urandom(16) + os.urandom(16) + struct.pack('<QQQ', first, last, 0)
                    + name.encode('utf-16-le').ljust(72, b'\0'))


class FakeMtools:
    """mtype, mcopy, mmd, mdel, mrd and mdir over a dict, for one image@@offset."""

    def __init__(self, files=None):
        self.files = dict(files or {})
        self.dirs = set()
        self.images = set()

    def __call__(self, args, input=None, capture_output=True, env=None, check=False):
        tool, image, rest = args[0], None, []
        it = iter(args[1:])
        for a in it:
            if a == '-i':
                image = next(it)
            elif a not in ('-o', '-b'):
                rest.append(a)
        self.images.add(image)
        rc, out = 0, b''
        if tool == 'mtype':
            path = rest[0][2:]
            rc, out = (0, self.files[path]) if path in self.files else (1, b'')
        elif tool == 'mcopy':
            self.files[rest[1][2:]] = Path(rest[0]).read_bytes()
        elif tool == 'mmd':
            self.dirs.add(rest[0][2:])
        elif tool == 'mdel':
            rc = 0 if self.files.pop(rest[0][2:], None) is not None else 1
        elif tool == 'mrd':
            self.dirs.discard(rest[0][2:])
        elif tool == 'mdir':
            folder = rest[0][2:].rstrip('/') + '/'
            out = ''.join(f'::/{p}\n' for p in self.files if p.startswith(folder)).encode()
        r = mock.Mock(returncode=rc, stdout=out, stderr=b'')
        if check and rc:
            raise test_addon.subprocess.CalledProcessError(rc, args)
        return r


class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.disk = self.dir / 'stick.img'
        gpt_disk(self.disk, [('TC_EFI', 2048, 4095), ('TC_A', 4096, 8000)])
        entries = sdboot.stick_entries({'slot': 'A'}, {'A': 'quiet'}, 'Thin Client', versions={'A': '1'})
        files = {f'loader/entries/{k}.conf': v[1].encode() for k, v in entries.items()}
        files['loader/loader.conf'] = sdboot.loader_conf().encode()
        files['EFI/thinclient/boot/current/menu.cfg'] = (MODULE / 'templates' / 'stick-grub.cfg').read_bytes()
        self.fake = FakeMtools(files)
        self.before = dict(files)

    def test_partition_found_by_name(self):
        self.assertEqual(test_addon.gpt_partitions(self.disk)['TC_EFI'], (2048 * 512, 2048 * 512))

    def test_apply_status_remove(self):
        n = test_addon.apply(str(self.disk), b'ADDON', run=self.fake)
        self.assertEqual(n, 2)                           # the good slot's line and the GRUB menu
        self.assertEqual(self.fake.files[test_addon.ESP_PATH], b'ADDON')
        self.assertEqual(self.fake.images, {f'{self.disk}@@{2048 * 512}'})
        # the good slot's line, and GRUB's four kernel lines (P313: the PC's own disk's Reset and Make a new stick too)
        self.assertEqual(test_addon.status(str(self.disk), run=self.fake), (True, 5))
        for name, blob in self.fake.files.items():
            if name.startswith('loader/entries/') and b'initrd ' in blob:
                self.assertIn(test_addon.TEST_SERIAL.encode(), blob)
        self.assertEqual(test_addon.apply(str(self.disk), b'ADDON', run=self.fake), 0)   # again: nothing new
        test_addon.remove(str(self.disk), run=self.fake)
        self.assertEqual(self.fake.files, self.before)   # the stick is as it was made
        self.assertEqual(test_addon.status(str(self.disk), run=self.fake), (False, 0))

    def test_not_a_stick(self):
        other = self.dir / 'other.img'
        gpt_disk(other, [('EFI system partition', 2048, 4095)])
        with self.assertRaises(ValueError):
            test_addon.apply(str(other), b'x', run=self.fake)


class ProductionCodeTest(unittest.TestCase):
    def test_no_switch_for_the_addon_in_what_ships(self):
        # the image, the stick and the update carry nothing that loads an add-on (P303: test sticks only)
        shipped = [MODULE / n for n in ('build.sh', 'customize.sh', 'build_stick.sh', 'build_desktop.sh',
                                        'stick_manifest.py', 'thinclient.py')]
        shipped += [p for p in (MODULE / 'rootfs').rglob('*') if p.is_file()]
        shipped += list((MODULE / 'templates').glob('*'))
        for path in shipped:
            text = path.read_bytes()
            for word in (b'tc-test-addon', b'test_addon', b'tcaddon', b'live-bottom'):
                self.assertNotIn(word, text, f'{path.relative_to(ROOT)} names {word!r}')

    def test_image_check_still_refuses_extra_layers(self):
        text = (MODULE / 'rootfs' / 'usr' / 'local' / 'lib' / 'thinclient' / 'tc-verify-slot').read_text()
        self.assertIn('return 6', text)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class TestedSetTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        for name in release_scan.SIX:
            (self.dir / name).write_bytes(name.encode() * 3)
        self.tested = release_scan.sums(self.dir)

    def test_sums_fixed_order(self):
        self.assertEqual([line.split()[1] for line in self.tested.splitlines()], list(release_scan.SIX))
        self.assertEqual(release_scan.read_sums(self.tested)['vmlinuz'], sha(b'vmlinuz' * 3))

    def test_same(self):
        self.assertEqual(release_scan.compare(self.dir, self.tested), [])

    def test_a_changed_file_is_refused(self):
        (self.dir / 'initrd.img').write_bytes(b'rebuilt')
        found = release_scan.compare(self.dir, self.tested)
        self.assertEqual(found, ['initrd.img: SHA-256 differs from the tested set (not the tested file)'])
        with redirect_stdout(io.StringIO()) as out:
            (self.dir.parent / 't.sha256').write_text(self.tested)
            rc = release_scan.main(['compare', str(self.dir), str(self.dir.parent / 't.sha256')])
        self.assertEqual(rc, 1)
        self.assertIn('tested set: DIFFERENT', out.getvalue())
        os.unlink(self.dir.parent / 't.sha256')

    def test_set_must_name_the_six(self):
        short = ''.join(line + '\n' for line in self.tested.splitlines()[:5])
        self.assertTrue(any('not the six' in f for f in release_scan.compare(self.dir, short)))
        self.assertTrue(release_scan.compare(self.dir, 'garbage'))
        self.assertTrue(release_scan.compare(self.dir, self.tested + self.tested))

    def test_missing_file(self):
        os.unlink(self.dir / 'boot.tar')
        self.assertIn('boot.tar: missing', release_scan.compare(self.dir, self.tested))

    def test_record(self):
        rec = release_scan.record(self.dir, [])
        self.assertEqual(release_scan.verify_record(rec, self.tested), [])
        (self.dir / 'vmlinuz').write_bytes(b'other')
        self.assertTrue(release_scan.verify_record(release_scan.record(self.dir, []), self.tested))
        self.assertTrue(release_scan.verify_record(json.dumps({'result': 'refused', 'sha256': {}}), self.tested))


PROD = b'prod-keyring'
TEST = b'test-keyring'
FPR = {PROD: {'P' * 40}, TEST: {'T' * 40}, PUBLIC: {'T' * 40}, PROD + TEST: {'P' * 40, 'T' * 40}, b'': set()}


class ScanTest(unittest.TestCase):
    """The cleanliness scan with the image readers faked: a clean folder passes; each planted test part stops it."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        for name in ('vmlinuz', 'filesystem.squashfs', 'filesystem.squashfs.chunks'):
            (self.dir / name).write_bytes(b'x')
        for name in ('install.tar', 'boot.tar'):
            self.tar(name, ['SHA256SUMS', 'version'])
        self.paths = {'etc', 'etc/thinclient', 'etc/thinclient/update-keyring.gpg', release_scan.KIOSK_TEST_ENV,
                      'usr/bin/bash'}
        self.contents = {'etc/thinclient/update-keyring.gpg': PROD, release_scan.KIOSK_TEST_ENV: b''}
        self.initrd({'etc/thinclient/update-keyring.gpg': PROD, 'init': b'#!/bin/sh\n'})

    def tar(self, name, members):
        with tarfile.open(self.dir / name, 'w') as t:
            for m in members:
                info = tarfile.TarInfo(m)
                info.size = 1
                t.addfile(info, io.BytesIO(b'x'))

    def initrd(self, files, addon=b''):
        main = test_addon.cpio([(p, 0o644, d) for p, d in files.items()])
        (self.dir / 'initrd.img').write_bytes(gzip.compress(main) + addon if not addon else main + addon)

    def run_scan(self):
        with mock.patch.object(release_scan, 'squashfs_paths', lambda image, run=None: set(self.paths)), \
                mock.patch.object(release_scan, 'squashfs_files',
                                  lambda image, wanted, run=None: {w: self.contents[w] for w in wanted
                                                                   if w in self.contents}), \
                mock.patch.object(release_scan, 'fingerprints', lambda blob, run=None: FPR[blob]):
            return release_scan.scan(str(self.dir), PROD)

    def test_clean(self):
        lines, found = self.run_scan()
        self.assertEqual(found, [])
        self.assertIn('system image: etc/thinclient/update-keyring.gpg: production keys: same', lines)
        self.assertIn('start-up image: etc/thinclient/update-keyring.gpg: production keys: same', lines)
        self.assertIn('system image: kiosk-test.env empty', lines)

    def test_the_ssl_cert_placeholder_key_is_refused(self):
        # Owner, 20 December 2026 ("go, all six as recommended"): no private key shared by every PC of a build
        self.assertIn('system image: shared placeholder keys: none', self.run_scan()[0])
        self.paths |= {'etc/ssl/private/ssl-cert-snakeoil.key', 'etc/ssl/certs/ssl-cert-snakeoil.pem'}
        lines, found = self.run_scan()
        self.assertEqual(len([f for f in found if 'snakeoil' in f]), 2)
        self.assertIn('system image: shared placeholder keys: 2', lines)

    def test_the_base_stage_removes_the_placeholder_key(self):
        script = (Path(__file__).resolve().parent.parent / 'integrations/thinclient/customize-base.sh').read_text(
            encoding='utf-8')
        self.assertIn('rm -f "$root/etc/ssl/private/ssl-cert-snakeoil.key" "$root/etc/ssl/certs/ssl-cert-snakeoil.pem"',
                      script)
        self.assertIn('the ssl-cert placeholder key is still in the image', script)

    def test_planted_test_shell(self):
        self.paths |= {'etc/systemd/system/singletest-shell.service',
                       'etc/systemd/system/multi-user.target.wants/singletest-shell.service'}
        _, found = self.run_scan()
        self.assertEqual(len([f for f in found if 'singletest-shell' in f]), 2)

    def test_planted_test_key_in_the_system(self):
        self.contents['etc/thinclient/update-keyring.gpg'] = PROD + TEST
        _, found = self.run_scan()
        self.assertEqual(found, ['system image: etc/thinclient/update-keyring.gpg does not hold exactly the '
                                 'production keys'])

    def test_planted_second_keyring_file(self):
        self.paths.add('etc/thinclient/update-keyring-test.gpg')
        self.contents['etc/thinclient/update-keyring-test.gpg'] = TEST
        _, found = self.run_scan()
        self.assertIn('system image: etc/thinclient/update-keyring-test.gpg (a test part)', found)
        self.assertTrue(any('update-keyring-test.gpg does not hold' in f for f in found))

    def test_test_key_in_the_startup_image(self):
        self.initrd({'etc/thinclient/update-keyring.gpg': TEST})
        _, found = self.run_scan()
        self.assertEqual(found, ['start-up image: etc/thinclient/update-keyring.gpg does not hold exactly the '
                                 'production keys'])

    def test_addon_appended_to_the_startup_image(self):
        self.initrd({'etc/thinclient/update-keyring.gpg': PROD}, addon=test_addon.build_addon(PUBLIC))
        _, found = self.run_scan()
        self.assertIn('start-up image: etc/thinclient/update-keyring-test.gpg (a test part)', found)
        self.assertIn('start-up image: scripts/live-bottom/thinclient-test-addon (a test part)', found)

    def test_kiosk_test_env_not_empty(self):
        self.contents[release_scan.KIOSK_TEST_ENV] = b'WLR_RENDERER=pixman\n'
        _, found = self.run_scan()
        self.assertEqual(found, ['system image: etc/thinclient/kiosk-test.env is not empty (a test setting)'])

    def test_extra_file_in_the_folder(self):
        (self.dir / 'tc-test-addon.img').write_bytes(b'x')
        _, found = self.run_scan()
        self.assertEqual(found, ['not a release file: tc-test-addon.img'])

    def test_addon_in_a_tar(self):
        self.tar('boot.tar', ['SHA256SUMS', 'tc-test-addon.img'])
        _, found = self.run_scan()
        self.assertEqual(found, ['boot.tar: tc-test-addon.img (a test part)'])

    def test_no_production_key(self):
        with mock.patch.object(release_scan, 'fingerprints', lambda blob, run=None: set()):
            _, found = release_scan.scan(str(self.dir), b'')
        self.assertTrue(found)

    def test_profile_keys(self):
        p = self.dir.parent / 'profile-p303-test.json'
        p.write_text(json.dumps({'update_keyring_b64': base64.b64encode(b'a').decode(),
                                 'update_spare_keyring_b64': base64.b64encode(b'b').decode()}))
        self.addCleanup(os.unlink, p)
        self.assertEqual(release_scan.profile_keyring(str(p)), b'ab')


class InitrdTest(unittest.TestCase):
    def test_uncompressed_then_compressed(self):
        early = test_addon.cpio([('kernel/x86/microcode/a.bin', 0o644, b'm')])
        main = gzip.compress(test_addon.cpio([('etc/thinclient/update-keyring.gpg', 0o644, b'k')]))
        files = release_scan.initrd_files(early + main)
        self.assertEqual(sorted(files), ['etc/thinclient/update-keyring.gpg', 'kernel/x86/microcode/a.bin'])

    def test_compressed_then_appended_addon(self):
        main = gzip.compress(test_addon.cpio([('etc/thinclient/update-keyring.gpg', 0o644, b'k')]))
        main += b'\0' * (-len(main) % 4)
        files = release_scan.initrd_files(main + test_addon.build_addon(PUBLIC))
        self.assertIn('etc/thinclient/update-keyring.gpg', files)
        self.assertIn(test_addon.TEST_KEYRING, files)
        self.assertIn(test_addon.STEP, files)

    def test_unknown_part(self):
        with self.assertRaises(ValueError):
            release_scan.initrd_files(b'\x42junk')


if __name__ == '__main__':
    unittest.main()
