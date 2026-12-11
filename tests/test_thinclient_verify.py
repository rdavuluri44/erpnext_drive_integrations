"""P221: the start-time image check (tc-verify-slot), the stick's BIOS loader and the signed list kept in a slot."""
import contextlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(ROOT / 'tests'))
import stick_manifest  # noqa: E402
from test_thinclient_stick import load  # noqa: E402

VERIFY = MODULE / 'rootfs/usr/local/lib/thinclient/tc-verify-slot'
LIVE_STEP = MODULE / 'rootfs/usr/lib/live/boot/0031-thinclient-verify'
HOOK = MODULE / 'rootfs/etc/initramfs-tools/hooks/thinclient-verify'
SH = shutil.which('sh')


def fake_gpgv(folder, ok):
    """A stand-in for gpgv: accepts or refuses every signature (the real one is tested on the virtual PC)."""
    path = Path(folder) / ('gpgv-ok' if ok else 'gpgv-bad')
    path.write_text('#!/bin/sh\nexit %d\n' % (0 if ok else 1), encoding='utf-8', newline='\n')
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


@unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
class VerifySlot(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.site = self.root / 'site'
        (self.site / 'v2').mkdir(parents=True)
        for name, data in (('vmlinuz', b'k' * 100), ('initrd.img', b'i' * 200), ('filesystem.squashfs', b's' * 5000)):
            (self.site / 'v2' / name).write_bytes(data)
        (self.site / 'v2' / 'install.tar').write_bytes(b't' * 300)
        info = stick_manifest.manifest(self.site, 'v2')
        # As stick_manifest.py writes it (indent 2), so the start-up image reads the real shape.
        self.list_text = json.dumps(info, indent=2) + '\n'
        self.slot = self.root / 'slot'
        (self.slot / 'live').mkdir(parents=True)
        shutil.copy(self.site / 'v2/vmlinuz', self.slot / 'vmlinuz')
        shutil.copy(self.site / 'v2/initrd.img', self.slot / 'initrd.img')
        shutil.copy(self.site / 'v2/filesystem.squashfs', self.slot / 'live/filesystem.squashfs')
        (self.slot / 'version').write_text('v2\n', encoding='utf-8')
        (self.slot / 'latest.json').write_text(self.list_text, encoding='utf-8')
        (self.slot / 'latest.json.sig').write_bytes(b'sig')
        self.keyring = self.root / 'update-keyring.gpg'
        self.keyring.write_bytes(b'key')

    def check(self, ok=True, keyrings=None):
        env = dict(os.environ, TC_VERIFY_GPGV=fake_gpgv(self.root, ok),
                   TC_VERIFY_KEYRINGS=str(self.keyring) if keyrings is None else keyrings)
        done = subprocess.run([SH, str(VERIFY), 'check', str(self.slot), str(self.slot / 'live/filesystem.squashfs')],
                              capture_output=True, text=True, env=env)
        return done.returncode, done.stdout.strip()

    def test_a_slot_that_matches_its_signed_list_is_verified(self):
        self.assertEqual(self.check(), (0, 'verified v2'))

    def test_a_changed_system_image_is_refused(self):
        (self.slot / 'live/filesystem.squashfs').write_bytes(b'x' * 5000)   # same size, other bytes
        code, out = self.check()
        self.assertEqual(code, 3)
        self.assertIn('filesystem.squashfs does not match', out)

    def test_a_changed_kernel_of_another_size_is_refused(self):
        (self.slot / 'vmlinuz').write_bytes(b'k' * 101)
        code, out = self.check()
        self.assertEqual(code, 3)
        self.assertIn('vmlinuz is 101 bytes', out)

    def test_a_list_not_signed_by_our_key_is_refused(self):
        self.assertEqual(self.check(ok=False)[0], 2)

    def test_a_slot_whose_version_is_not_the_lists_is_refused(self):
        (self.slot / 'version').write_text('v1\n', encoding='utf-8')
        self.assertEqual(self.check()[0], 4)

    def test_no_list_or_no_key_starts_unverified(self):
        (self.slot / 'latest.json.sig').unlink()
        self.assertEqual(self.check(), (10, 'unverified no signed list in this slot'))
        self.assertEqual(self.check(keyrings='')[0], 11)

    def test_the_list_is_read_from_its_real_shape_including_the_install_entry(self):
        info = json.loads(self.list_text)
        self.assertIn('install', info)   # an entry with a sha256 of its own must not be taken for a system file
        (self.slot / 'live/filesystem.squashfs').write_bytes(b't' * 300)
        self.assertEqual(self.check()[0], 3)


class StartUpImage(unittest.TestCase):
    def test_the_live_boot_step_replaces_live_boots_media_check_and_falls_back(self):
        text = LIVE_STEP.read_text(encoding='utf-8')
        self.assertIn('Verify_checksums ()', text)
        self.assertTrue(LIVE_STEP.name > '0030-verify-checksums')   # read after live-boot's own, so it wins
        self.assertIn('tc-verify-slot check', text)
        self.assertIn('trial= tries=0', text)                       # a refused trial gives way at once
        self.assertIn('slot="${_TC_OTHER}"', text)                  # a refused good slot gives way to a checked one
        self.assertIn('poweroff -f', text)                          # neither: no start, no shell
        self.assertNotIn('panic', text)

    def test_the_hook_carries_the_script_gpgv_and_every_update_keyring(self):
        text = HOOK.read_text(encoding='utf-8')
        self.assertIn('copy_exec /usr/bin/gpgv', text)
        self.assertIn('update-keyring*.gpg', text)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('hooks/thinclient-verify', customize)          # made executable in the image


class BiosLoader(unittest.TestCase):
    def test_the_stick_gets_a_bios_loader_in_the_gap_and_keeps_its_partition_numbers(self):
        text = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        self.assertIn('sgdisk -n 7:34:2047 -t 7:ef02 -c 7:TC_BIOS', text)
        self.assertIn('grub-mkimage -O i386-pc', text)
        self.assertIn('$((0x5c))', text)      # the start code learns where core.img starts
        self.assertIn('count=440', text)      # only the start code: the protective MBR's table stays
        self.assertIn('--signed-list', text)
        container = (MODULE / 'stick_in_container.sh').read_text(encoding='utf-8')
        self.assertIn('grub-pc-bin', container)

    def test_the_menu_offers_the_pcs_own_disk_on_bios_only(self):
        text = (MODULE / 'templates/stick-grub.cfg').read_text(encoding='utf-8')
        self.assertIn('if [ "$grub_platform" = pc ]; then', text)
        self.assertIn('drivemap -s (hd0) (hd1)', text)


class KeptList(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        cmd = self.root / 'cmdline'
        cmd.write_text('boot=live tc_slot=A quiet\n', encoding='utf-8')
        self.mod = load(str(cmd))
        self.parts = {name: self.root / name for name in ('TC_EFI', 'TC_A', 'TC_B')}
        for path in self.parts.values():
            path.mkdir()
        (self.parts['TC_EFI'] / 'EFI/debian').mkdir(parents=True)
        self.state = self.parts['TC_EFI'] / 'EFI/debian/grubenv'
        self.mod.write_state(str(self.state), {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v2', 'version_b': ''})

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.parts[label])
        for name, value in (('mounted', mounted), ('MEDIUM', str(self.root / 'no-medium')),
                            ('VERIFY', str(self.root / 'verify'))):
            patch = mock.patch.object(self.mod, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def serve(self, version='v2'):
        site = self.root / 'site'
        (site / version).mkdir(parents=True, exist_ok=True)
        for name, data in (('vmlinuz', b'k' * 100), ('initrd.img', b'i' * 200), ('filesystem.squashfs', b's' * 5000)):
            (site / version / name).write_bytes(data)
        (site / 'latest.json').write_text(json.dumps(stick_manifest.manifest(site, version)), encoding='utf-8')
        (site / 'latest.json.sig').write_bytes(b'sig')
        return {'update_url': site.as_uri(), 'update_max_kbps': 0}

    def fill_slot(self, slot, version, squash=b's' * 5000):
        folder = self.parts[f'TC_{slot}']
        (folder / 'live').mkdir(exist_ok=True)
        (folder / 'vmlinuz').write_bytes(b'k' * 100)
        (folder / 'initrd.img').write_bytes(b'i' * 200)
        (folder / 'live/filesystem.squashfs').write_bytes(squash)
        (folder / 'version').write_text(version + '\n', encoding='utf-8')

    def test_an_update_keeps_its_signed_list_in_the_slot_it_wrote(self):
        conf = self.serve('v3')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 0)
        self.assertEqual((self.parts['TC_B'] / 'latest.json.sig').read_bytes(), b'sig')
        self.assertEqual(json.loads((self.parts['TC_B'] / 'latest.json').read_text(encoding='utf-8'))['version'], 'v3')

    def test_an_unverified_slot_gets_the_published_list_when_it_is_for_its_version_and_matches(self):
        self.fill_slot('A', 'v2')
        (self.root / 'verify').write_text('slot=A\nresult=unverified no signed list in this slot\nseconds=0\n')
        conf = self.serve('v2')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.backfill_list('A', conf), 'kept')
        self.assertTrue((self.parts['TC_A'] / 'latest.json.sig').exists())

    def test_a_changed_slot_or_another_version_gets_no_list(self):
        self.fill_slot('A', 'v2', squash=b'x' * 5000)
        (self.root / 'verify').write_text('result=unverified no signed list in this slot\n')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.backfill_list('A', self.serve('v2')), 'mismatch')
            self.assertEqual(self.mod.backfill_list('A', self.serve('v9')), 'another version')
        self.assertFalse((self.parts['TC_A'] / 'latest.json').exists())

    def test_a_verified_start_or_no_check_does_nothing(self):
        (self.root / 'verify').write_text('result=verified v2\n')
        self.assertEqual(self.mod.backfill_list('A', {'update_url': 'file:///nowhere'}), 'nothing to do')


if __name__ == '__main__':
    unittest.main()
