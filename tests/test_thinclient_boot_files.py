"""P222 (owner, 11 December 2026: "do you think this could be our last build"): updates also bring the stick's and the
office desktop's boot files (shim, grub, the menu), and new sticks have 2.5 GiB slots."""
import contextlib
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import stick_manifest  # noqa: E402
from test_thinclient_stick import load  # noqa: E402


def pe(sbat=b''):
    """A small but well-formed EFI program (PE32+) with a .sbat section and a .text section."""
    sections = [(b'.text', b'\x90' * 64)] + ([(b'.sbat', sbat)] if sbat else [])
    header = 0x200
    blob = bytearray(header)
    blob[:2] = b'MZ'
    struct.pack_into('<I', blob, 0x3c, 0x80)
    blob[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<HH', blob, 0x84, 0x8664, len(sections))
    struct.pack_into('<H', blob, 0x94, 240)        # size of the optional header (PE32+)
    struct.pack_into('<H', blob, 0x98, 0x20b)      # PE32+
    struct.pack_into('<I', blob, 0x98 + 60, header)   # SizeOfHeaders
    table = 0x98 + 240
    offset = header
    data = b''
    for i, (name, body) in enumerate(sections):
        entry = table + 40 * i
        blob[entry:entry + 8] = name.ljust(8, b'\0')
        struct.pack_into('<IIII', blob, entry + 8, len(body), 0x1000 * (i + 1), len(body), offset)
        data += body
        offset += len(body)
    return bytes(blob) + data


def boot_set(version, menu=b'menu v', grub=None, shim=None, mm=None, extra=None):
    files = {
        'shimx64.efi': shim if shim is not None else pe(b'sbat,1,x\nshim,4,UEFI shim,shim,1,x\n'),
        'mmx64.efi': mm if mm is not None else pe(b'sbat,1,x\nshim,4,UEFI shim,shim,1,x\n'),
        'grubx64.efi': grub if grub is not None else pe(b'sbat,1,x\ngrub,5,Free,grub,2.12,x\n'),
        'menu.cfg': menu + version.encode() + b'\n',
        'loader.cfg': (MODULE / 'templates/stick-loader.cfg').read_bytes(),
        'desktop-loader.cfg': (MODULE / 'templates/desktop-loader.cfg').read_bytes(),
        'desktop-menu.cfg': b'# thinclient-desktop: menu ' + version.encode() + b' @DATA_UUID@\n',
        'version': version.encode() + b'\n',
    }
    files.update(extra or {})
    files['SHA256SUMS'] = ''.join(f'{hashlib.sha256(b).hexdigest()}  {n}\n' for n, b in files.items()).encode()
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w', format=tarfile.USTAR_FORMAT) as archive:
        for name, blob in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(blob)
            archive.addfile(info, io.BytesIO(blob))
    return out.getvalue(), files


class StickBootFiles(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.cmd = self.root / 'cmdline'
        self.cmd.write_text('boot=live tc_slot=A tc_boot=current quiet\n', encoding='utf-8')
        self.efivars = self.root / 'efivars'
        self.efivars.mkdir()
        os.environ['THINCLIENT_EFIVARS'] = str(self.efivars)
        self.addCleanup(os.environ.pop, 'THINCLIENT_EFIVARS', None)
        self.mod = load(str(self.cmd))
        self.parts = {name: self.root / name for name in ('TC_EFI', 'TC_A', 'TC_B')}
        for path in self.parts.values():
            path.mkdir()
        efi = self.parts['TC_EFI']
        (efi / 'EFI/debian').mkdir(parents=True)
        (efi / 'EFI/BOOT').mkdir(parents=True)
        self.old_menu = b'# The stick\'s boot menu (P166) before P222\nmenuentry "x" {}\n'
        (efi / 'EFI/debian/grub.cfg').write_bytes(self.old_menu)
        (efi / 'EFI/BOOT/grub.cfg').write_bytes(self.old_menu)
        _, old = boot_set('v1')
        (efi / 'EFI/BOOT/BOOTX64.EFI').write_bytes(old['shimx64.efi'])
        (efi / 'EFI/BOOT/mmx64.efi').write_bytes(old['mmx64.efi'])
        (efi / 'EFI/BOOT/grubx64.efi').write_bytes(old['grubx64.efi'])
        self.state = efi / 'EFI/debian/grubenv'
        self.mod.write_state(str(self.state), {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v2'})

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.parts[label])

        @contextlib.contextmanager
        def boot_esp():
            yield str(efi), 'stick'
        # Debian's grub and MokManager are signed by the key shim carries; the small fake programs stand in for that
        # (tests that need a refusal patch signed_by themselves).
        for name, fake in (('vendor_cert', lambda shim: b'debian key'), ('signed_by', lambda blob, keys: True)):
            patch = mock.patch.object(self.mod, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        for name, fake in (('mounted', mounted), ('boot_esp', boot_esp)):
            patch = mock.patch.object(self.mod, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        self.efi = efi

    def put(self, version='v2', **kw):
        blob, files = boot_set(version, **kw)
        (self.parts['TC_A'] / 'boot.tar').write_bytes(blob)
        return files

    def env(self):
        return self.mod.read_state(str(self.state))

    def start(self, boot):
        """The loader's job at a start: count down a trial, as stick-loader.cfg does; returns the set it picks."""
        state = self.env()
        if state.get('boot_trial'):
            tries = {'2': '1', '1': '0'}.get(state.get('boot_tries'))
            if tries is None:
                state.update(boot_trial='', boot_tries='0')
            else:
                state['boot_tries'] = tries
            self.mod.write_state(str(self.state), state)
        self.cmd.write_text(f'boot=live tc_slot=A tc_boot={boot} quiet\n', encoding='utf-8')

    def test_a_stick_from_before_moves_its_menu_to_current_and_gets_the_loader(self):
        files = self.put(grub=pe(b'sbat,1,x\ngrub,6,Free,grub,2.13,x\n'))
        self.assertEqual(self.mod.boot(), 0)
        self.assertEqual((self.efi / 'EFI/thinclient/boot/current/menu.cfg').read_bytes(), self.old_menu)
        for rel in ('EFI/debian/grub.cfg', 'EFI/BOOT/grub.cfg'):
            self.assertTrue((self.efi / rel).read_bytes().startswith(b'# thinclient-stick-loader'), rel)
        nxt = self.efi / 'EFI/thinclient/boot/next'
        self.assertEqual((nxt / 'menu.cfg').read_bytes(), files['menu.cfg'])
        self.assertEqual((nxt / 'grubx64.efi').read_bytes(), files['grubx64.efi'], 'Secure Boot off: taken')
        self.assertEqual(self.env()['boot_trial'], 'v2')
        self.assertEqual(self.env()['boot_tries'], '2')
        self.assertNotEqual((self.efi / 'EFI/BOOT/grubx64.efi').read_bytes(), files['grubx64.efi'],
                            'nothing in use changes before the new set has started')

    def test_a_start_from_next_that_works_makes_it_current_and_keeps_the_set_before(self):
        old_grub = (self.efi / 'EFI/BOOT/grubx64.efi').read_bytes()
        files = self.put(grub=pe(b'sbat,1,x\ngrub,6,Free,grub,2.13,x\n'))
        self.mod.boot()
        self.start('next')
        self.assertEqual(self.mod.good(), 0)
        sets = self.efi / 'EFI/thinclient/boot'
        self.assertEqual((sets / 'current/menu.cfg').read_bytes(), files['menu.cfg'])
        self.assertEqual((sets / 'prev/menu.cfg').read_bytes(), self.old_menu)
        self.assertEqual((sets / 'prev/grubx64.efi').read_bytes(), old_grub, 'the grub before is kept')
        self.assertEqual((self.efi / 'EFI/BOOT/grubx64.efi').read_bytes(), files['grubx64.efi'])
        self.assertFalse((sets / 'next').exists())
        self.assertFalse(list(self.efi.rglob('*.new')), 'no half-written file left')
        self.assertEqual(self.env().get('boot_trial'), '')
        self.assertEqual(self.mod.boot(), 0)
        self.assertFalse((sets / 'next').exists(), 'the same version is not tried again')

    def test_boot_files_that_never_get_the_good_mark_fall_back_and_are_not_tried_again(self):
        self.put()
        self.mod.boot()
        for _ in range(3):   # three starts, none of them marked good: the loader drops the trial
            self.start('next')
        self.assertEqual(self.env().get('boot_trial'), '')
        self.start('current')
        self.mod.good()
        self.assertEqual(self.mod.boot(), 0)
        self.assertEqual(self.env()['boot_failed'], 'v2')
        self.assertFalse((self.efi / 'EFI/thinclient/boot/next').exists())
        self.assertEqual((self.efi / 'EFI/thinclient/boot/current/menu.cfg').read_bytes(), self.old_menu)
        self.mod.boot()
        self.assertFalse((self.efi / 'EFI/thinclient/boot/next').exists(), 'a failed version is not tried again')
        self.put('v3')
        self.mod.boot()
        self.assertEqual(self.env()['boot_trial'], 'v3', 'a newer version is')

    def test_a_grub_revoked_on_this_pc_is_not_taken_and_the_menu_still_moves_on(self):
        level = b'sbat,1,2024010900\nshim,4\ngrub,6\n'
        (self.efivars / f'SbatLevelRT-{self.mod.SHIM_LOCK}').write_bytes(b'\x06\0\0\0' + level)
        self.put(grub=pe(b'sbat,1,x\ngrub,5,Free,grub,2.12.1,x\n'))   # a different grub, still generation 5
        self.mod.boot()
        nxt = self.efi / 'EFI/thinclient/boot/next'
        self.assertTrue((nxt / 'menu.cfg').exists())
        self.assertFalse((nxt / 'grubx64.efi').exists())
        self.start('next')
        before = (self.efi / 'EFI/BOOT/grubx64.efi').read_bytes()
        self.mod.good()
        self.assertEqual((self.efi / 'EFI/BOOT/grubx64.efi').read_bytes(), before)

    def test_with_secure_boot_on_unchecked_binaries_are_kept(self):
        (self.efivars / f'SecureBoot-{self.mod.GLOBAL}').write_bytes(b'\x06\0\0\0\x01')
        self.put(shim=pe(b'sbat,1,x\nshim,5,UEFI shim,shim,1,x\n'))
        with mock.patch.object(self.mod, 'signed_by', return_value=False):
            self.mod.boot()
        self.assertFalse((self.efi / 'EFI/thinclient/boot/next/shimx64.efi').exists())
        self.assertTrue((self.efi / 'EFI/thinclient/boot/next/menu.cfg').exists())

    def test_with_secure_boot_on_a_shim_the_firmware_trusts_is_taken(self):
        (self.efivars / f'SecureBoot-{self.mod.GLOBAL}').write_bytes(b'\x06\0\0\0\x01')
        files = self.put(shim=pe(b'sbat,1,x\nshim,5,UEFI shim,shim,1,x\n'))
        with mock.patch.object(self.mod, 'signed_by', return_value=True):
            self.mod.boot()
        self.assertEqual((self.efi / 'EFI/thinclient/boot/next/shimx64.efi').read_bytes(), files['shimx64.efi'])
        self.start('next')
        self.mod.good()
        self.assertEqual((self.efi / 'EFI/BOOT/BOOTX64.EFI').read_bytes(), files['shimx64.efi'])

    def test_a_revoked_shim_hash_is_refused(self):
        (self.efivars / f'SecureBoot-{self.mod.GLOBAL}').write_bytes(b'\x06\0\0\0\x01')
        shim = pe(b'sbat,1,x\nshim,5,UEFI shim,shim,1,x\n')
        digest = self.mod.authenticode_sha256(shim)
        owner = b'\x11' * 16
        entry = owner + digest
        esl = self.mod.CERT_SHA256 + struct.pack('<III', 28 + len(entry), 0, len(entry)) + entry
        (self.efivars / f'dbx-{self.mod.IMAGE_DB}').write_bytes(b'\x27\0\0\0' + esl)
        self.put(shim=shim)
        with mock.patch.object(self.mod, 'signed_by', return_value=True):
            self.mod.boot()
        self.assertFalse((self.efi / 'EFI/thinclient/boot/next/shimx64.efi').exists())

    def test_the_authenticode_hash_leaves_out_the_certificate_table_entry(self):
        # The firmware's and dbx's hash skips the checksum, the certificate table entry (data directory 4) and the
        # certificates. Before 12 December 2026 the entry was read 32 bytes too far (P224 found it: the hashes never
        # matched the TPM's PCR 4 events or pesign), so a revoked file could not be matched in dbx.
        def signed(cert):
            head = bytearray(0x400)
            head[:2] = b'MZ'
            struct.pack_into('<I', head, 0x3c, 0x80)
            head[0x80:0x84] = b'PE\0\0'
            struct.pack_into('<HH', head, 0x84, 0x8664, 1)
            struct.pack_into('<H', head, 0x80 + 20, 240)
            opt = 0x80 + 24
            struct.pack_into('<H', head, opt, 0x20b)
            struct.pack_into('<I', head, opt + 60, 0x400)
            struct.pack_into('<I', head, opt + 108, 16)
            head[opt + 240:opt + 248] = b'.text\0\0\0'
            struct.pack_into('<II', head, opt + 240 + 16, 0x200, 0x400)
            body = b'code'.ljust(0x200, b'\0')
            if cert:
                struct.pack_into('<II', head, opt + 112 + 8 * 4, 0x600, len(cert))
            return bytes(head) + body + cert
        self.assertEqual(self.mod.authenticode_sha256(signed(b'')), self.mod.authenticode_sha256(signed(b'C' * 64)))

    def test_a_tampered_boot_set_is_refused(self):
        blob, files = boot_set('v2')
        tampered = blob.replace(files['menu.cfg'], files['menu.cfg'][:-2] + b'X\n')
        (self.parts['TC_A'] / 'boot.tar').write_bytes(tampered)
        with self.assertRaises(ValueError):
            self.mod.boot()
        self.assertFalse((self.efi / 'EFI/thinclient/boot/next').exists())

    def test_nothing_from_a_trial_slot(self):
        self.mod.write_state(str(self.state), {'slot': 'B', 'trial': 'A', 'tries': '1'})
        self.put()
        self.assertEqual(self.mod.boot(), 0)
        self.assertFalse((self.efi / 'EFI/thinclient').exists())

    def test_no_system_update_while_new_boot_files_are_tried(self):
        self.mod.write_state(str(self.state), {'slot': 'A', 'boot_trial': 'v2', 'boot_tries': '1'})
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            site = self.root / 'site'
            (site / 'v3').mkdir(parents=True)
            for name in self.mod.FILES:
                (site / 'v3' / name).write_bytes(b'x' * 10)
            (site / 'latest.json').write_text(json.dumps(stick_manifest.manifest(site, 'v3')), encoding='utf-8')
            (site / 'latest.json.sig').write_bytes(b'sig')
            self.assertEqual(self.mod.update({'update_url': site.as_uri(), 'update_max_kbps': 0}), 0)
        self.assertFalse((self.parts['TC_B'] / 'vmlinuz').exists())

    def test_an_update_brings_the_boot_set_into_the_slot(self):
        site = self.root / 'site'
        (site / 'v3').mkdir(parents=True)
        for name in self.mod.FILES:
            (site / 'v3' / name).write_bytes(b'x' * 10)
        blob, _ = boot_set('v3')
        (site / 'v3' / 'boot.tar').write_bytes(blob)
        info = stick_manifest.manifest(site, 'v3')
        self.assertEqual(info['boot']['name'], 'boot.tar')
        (site / 'latest.json').write_text(json.dumps(info), encoding='utf-8')
        (site / 'latest.json.sig').write_bytes(b'sig')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update({'update_url': site.as_uri(), 'update_max_kbps': 0}), 0)
        self.assertEqual((self.parts['TC_B'] / 'boot.tar').read_bytes(), blob)
        info['boot']['name'] = '../boot.tar'
        self.assertFalse(self.mod.boot_entry_ok(info['boot']))

    def test_with_secure_boot_off_a_grub_not_signed_by_the_shims_key_is_still_refused(self):
        """P221: a BIOS start (or Secure Boot off) checks no db, but grub must still be signed by the new shim's key,
        since the same stick may start a UEFI PC later."""
        self.put(grub=pe(b'sbat,1,x\ngrub,6,Free,grub,2.13,x\n'))
        with mock.patch.object(self.mod, 'signed_by', return_value=False):
            self.mod.boot()
        self.assertFalse((self.efi / 'EFI/thinclient/boot/next/grubx64.efi').exists())
        self.assertTrue((self.efi / 'EFI/thinclient/boot/next/menu.cfg').exists(), 'the menu still moves on')

    def test_the_bios_loader_and_its_modules_are_refreshed_where_core_img_looks(self):
        """P221 in P222's sets: core.img into the BIOS boot partition, the modules into EFI/debian/i386-pc (core.img's
        prefix), at the promotion of a set that worked."""
        core = b'\x52' * 512 + b'core v2' * 100
        self.put(extra={'i386-pc/core.img': core, 'i386-pc/regexp.mod': b'mod v2', 'i386-pc/moddep.lst': b'lst v2'})
        modules = self.efi / 'EFI/debian/i386-pc'
        modules.mkdir(parents=True)
        (modules / 'regexp.mod').write_bytes(b'mod v1')
        (modules / 'old.mod').write_bytes(b'gone')
        device = self.root / 'bios-partition'
        device.write_bytes(b'\0' * (2014 * 512))
        child = {'path': str(device), 'parttype': self.mod.BIOS_BOOT_TYPE.upper(), 'size': 2014 * 512}
        with mock.patch.object(self.mod, 'stick_disk', return_value='/dev/sdz'), \
                mock.patch.object(self.mod, 'lsblk', return_value={'children': [child]}):
            self.mod.boot()
            self.assertTrue((self.efi / 'EFI/thinclient/boot/next/i386-pc/core.img').exists())
            self.assertEqual(device.read_bytes()[:len(core)], b'\0' * len(core), 'nothing written before it worked')
            self.start('next')
            self.assertEqual(self.mod.good(), 0)
        self.assertEqual(device.read_bytes()[:len(core)], core)
        self.assertEqual(len(device.read_bytes()), 2014 * 512, 'the partition is not grown or cut')
        self.assertEqual((modules / 'regexp.mod').read_bytes(), b'mod v2')
        self.assertEqual((modules / 'moddep.lst').read_bytes(), b'lst v2')
        self.assertFalse((modules / 'old.mod').exists(), 'the modules are one set, from the same GRUB as core.img')
        self.assertFalse((modules / 'core.img').exists())
        self.assertFalse((self.efi / 'boot').exists(), 'nothing under the old place')

    def test_a_bios_loader_too_large_for_its_partition_is_not_written(self):
        core = b'\x52' * 4096
        self.put(extra={'i386-pc/core.img': core})
        device = self.root / 'bios-partition'
        device.write_bytes(b'\0' * 1024)
        child = {'path': str(device), 'parttype': self.mod.BIOS_BOOT_TYPE, 'size': 1024}
        with mock.patch.object(self.mod, 'stick_disk', return_value='/dev/sdz'), \
                mock.patch.object(self.mod, 'lsblk', return_value={'children': [child]}):
            self.mod.boot()
            self.start('next')
            self.mod.good()
        self.assertEqual(device.read_bytes(), b'\0' * 1024)


class EfiPrograms(unittest.TestCase):
    def test_long_section_names_are_read_from_the_string_table(self):
        # Debian's shim names its .vendor_cert section through the COFF string table ("/4"): seen in the virtual PC,
        # 11 December 2026, where the first version read no Debian key and kept every new grub.
        mod = load(str(Path(tempfile.mkdtemp()) / 'none'))
        blob = bytearray(pe(b'sbat,1,x\n'))
        names = b'\0\0\0\0.vendor_cert\0'
        strings = len(blob)
        blob += struct.pack('<I', 4 + len(names)) + names[4:]
        struct.pack_into('<II', blob, 0x80 + 12, strings, 0)   # the string table right after the data, no symbols
        table = 0x98 + 240
        blob[table:table + 8] = b'/4'.ljust(8, b'\0')
        self.assertIn('.vendor_cert', mod.pe_sections(bytes(blob)))


class DesktopBootFiles(unittest.TestCase):
    UUID = '0123abcd-0000-4000-8000-00000000abcd'

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        cmd = self.root / 'cmdline'
        cmd.write_text(f'boot=live tc_route=desktop tc_slot=A tc_data={self.UUID} tc_boot=current\n', encoding='utf-8')
        self.cmd = cmd
        os.environ['THINCLIENT_EFIVARS'] = str(self.root / 'none')
        self.addCleanup(os.environ.pop, 'THINCLIENT_EFIVARS', None)
        self.mod = load(str(cmd))
        self.data = self.root / 'data'
        (self.data / 'live').mkdir(parents=True)
        self.esp = self.root / 'esp'
        (self.esp / 'EFI/debian').mkdir(parents=True)
        (self.esp / 'EFI/thinclient').mkdir(parents=True)
        (self.esp / 'EFI/Microsoft/Boot').mkdir(parents=True)
        (self.esp / 'EFI/Microsoft/Boot/bootmgfw.efi').write_bytes(b'windows')
        self.menu = b'# thinclient-desktop: the office desktop\'s boot menu\n'
        (self.esp / 'EFI/debian/grub.cfg').write_bytes(self.menu)
        _, old = boot_set('v1')
        for name in ('shimx64.efi', 'mmx64.efi', 'grubx64.efi'):
            (self.esp / 'EFI/thinclient' / name).write_bytes(old[name])
        self.state = self.data / 'grubenv'
        self.mod.write_state(str(self.state), {'slot': 'A', 'trial': '', 'tries': '0'})

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.data)

        @contextlib.contextmanager
        def boot_esp():
            yield str(self.esp), 'desktop'
        for name, fake in (('vendor_cert', lambda shim: b'debian key'), ('signed_by', lambda blob, keys: True)):
            patch = mock.patch.object(self.mod, name, fake)   # Debian's grub is signed by shim's key (see above)
            patch.start()
            self.addCleanup(patch.stop)
        for name, fake in (('mounted', mounted), ('boot_esp', boot_esp)):
            patch = mock.patch.object(self.mod, name, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_desktop_takes_the_set_with_its_own_id_and_never_touches_windows(self):
        blob, files = boot_set('v2', grub=pe(b'sbat,1,x\ngrub,6,Free,grub,2.13,x\n'))
        (self.data / 'live' / 'boot.tar').write_bytes(blob)
        self.assertEqual(self.mod.boot(), 0)
        loader = (self.esp / 'EFI/debian/grub.cfg').read_bytes()
        self.assertTrue(loader.startswith(b'# thinclient-desktop loader'), 'the installers still see our mark')
        self.assertIn(self.UUID.encode(), loader)
        self.assertNotIn(b'@DATA_UUID@', loader)
        self.assertEqual((self.esp / 'EFI/thinclient/boot/current/menu.cfg').read_bytes(), self.menu)
        self.assertIn(self.UUID.encode(), (self.esp / 'EFI/thinclient/boot/next/menu.cfg').read_bytes())
        self.cmd.write_text(f'boot=live tc_route=desktop tc_slot=A tc_data={self.UUID} tc_boot=next\n', encoding='utf-8')
        self.mod.good()
        self.assertEqual((self.esp / 'EFI/thinclient/grubx64.efi').read_bytes(), files['grubx64.efi'])
        self.assertEqual((self.esp / 'EFI/Microsoft/Boot/bootmgfw.efi').read_bytes(), b'windows')
        self.assertFalse((self.esp / 'EFI/BOOT').exists(), 'the firmware\'s fallback folder is never ours on a desktop')

    def test_a_debian_menu_that_is_not_ours_is_not_touched(self):
        (self.esp / 'EFI/debian/grub.cfg').write_bytes(b'# a real Debian install\n')
        blob, _ = boot_set('v2')
        (self.data / 'live' / 'boot.tar').write_bytes(blob)
        with self.assertRaises(RuntimeError):
            self.mod.boot()
        self.assertEqual((self.esp / 'EFI/debian/grub.cfg').read_bytes(), b'# a real Debian install\n')


class LoaderAndBuild(unittest.TestCase):
    def test_the_loaders_try_a_new_menu_twice_and_fall_back(self):
        for name, env in (('stick-loader.cfg', '$tcesp/EFI/debian/grubenv'), ('desktop-loader.cfg', '($tcdata)/grubenv')):
            cfg = (MODULE / 'templates' / name).read_text(encoding='utf-8')
            self.assertIn(f'set tcenv={env}', cfg)
            self.assertIn('if [ "$boot_tries" = 2 ]; then set boot_tries=1\n  elif [ "$boot_tries" = 1 ]; then '
                          'set boot_tries=0\n  else set boot_trial=""; set boot_tries=0; fi', cfg)
            self.assertIn('save_env -f $tcenv boot_trial boot_tries', cfg)
            self.assertIn('if [ -n "$boot_trial" -a -f $tcesp/EFI/thinclient/boot/next/menu.cfg ]; then set '
                          'tc_bootset=next; fi', cfg)
            self.assertIn('then set tc_bootset=prev; fi', cfg, 'a missing current menu falls back to the set before')
            self.assertTrue(cfg.rstrip().endswith('source $tcesp/EFI/thinclient/boot/$tc_bootset/menu.cfg'))
        stick = (MODULE / 'templates/stick-loader.cfg').read_text(encoding='utf-8')
        # P221: GRUB's BIOS loader sets $cmdpath to the whole disk; the partition comes from $prefix, then $root
        self.assertIn('then regexp --set=1:tcesp', stick)
        self.assertIn('"$prefix"; fi', stick)
        self.assertIn('if [ -z "$tcesp" -o ! -f "$tcesp/EFI/debian/grubenv" ]; then set tcesp=($root); fi', stick)
        desktop = (MODULE / 'templates/desktop-loader.cfg').read_text(encoding='utf-8')
        self.assertTrue(desktop.startswith('# thinclient-desktop loader'), 'the installers\' mark on the first line')
        self.assertTrue((MODULE / 'templates/stick-loader.cfg').read_text(encoding='utf-8')
                        .startswith('# thinclient-stick-loader'))

    def test_the_menus_say_which_boot_set_started(self):
        self.assertIn('tc_slot=$pick tc_boot=$tc_bootset tc_loader=grub-$grub_platform tc_esp=$tcespid $tcmenu $tckeywait; then',
                      (MODULE / 'templates/stick-grub.cfg').read_text(encoding='utf-8'))
        self.assertIn('tc_data=@DATA_UUID@ tc_boot=$tc_bootset tc_loader=grub-efi $tcmenu; then',
                      (MODULE / 'templates/desktop-grub.cfg').read_text(encoding='utf-8'))

    def test_the_stick_build_has_larger_slots_fits_8_gb_and_ships_the_boot_set(self):
        text = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        self.assertIn("slot_mb=3072", text)   # item 203: 3 GB slots, for sticks of 16 GB or more
        self.assertIn('[ "$total" -le 12327 ]', text)
        self.assertIn('-cf "$src/boot.tar" SHA256SUMS $boot_files', text)
        self.assertIn('cp "$src/boot.tar" "$work/a/boot.tar"', text)
        self.assertIn('mcopy -i "$work/p1.img" "$work/boot/loader.cfg" ::EFI/debian/grub.cfg', text)
        self.assertIn('"::EFI/thinclient/boot/current/$f"', text)
        self.assertIn('boot_trial= boot_tries=0', text)
        # P221: the BIOS loader, already patched, and its modules ride in the set; core.img is made before the set
        self.assertIn('cp "$work/core.img" "$work/boot/i386-pc/core.img"', text)
        self.assertIn('cp "$pcgrub"/*.mod "$pcgrub"/*.lst "$work/boot/i386-pc/"', text)
        self.assertLess(text.index('le 0 12 | at "$work/core.img"'),
                        text.index('cp "$work/core.img" "$work/boot/i386-pc'))
        installs = re.search(r'install_mb=\$\(\( \(bundle_mb \* 5 / 4 \+ 64 \+ 63\) / 64 \* 64 \)\)', text)
        self.assertTrue(installs)
        # item 203: the image with 3 GiB slots leaves a 16 GB stick (13351 MiB at the least) 1 GB or more of open room
        self.assertLessEqual(1 + 200 + 2 * 3072 + 512 + 64 + 1792 + 2, 12327)
        if subprocess.run(['bash', '-n', str(MODULE / 'build_stick.sh')], capture_output=True).returncode:
            self.fail('build_stick.sh does not parse')

    def test_the_timer_is_enabled_and_runs_after_the_install_drive(self):
        custom = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('in_root systemctl enable thinclient-stick-boot.timer', custom)
        units = MODULE / 'rootfs/etc/systemd/system'
        service = (units / 'thinclient-stick-boot.service').read_text(encoding='utf-8')
        self.assertIn('After=thinclient-stick-good.service thinclient-stick-install.service', service)
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-stick boot', service)
        self.assertNotIn('!tc_route=desktop', service, 'desktops too')
        self.assertIn('OnBootSec=7min', (units / 'thinclient-stick-boot.timer').read_text(encoding='utf-8'))

    def test_the_boot_files_follow_the_good_mark_at_once(self):
        # 19 December 2026, an old BIOS PC with the thin client on its own disk: the new version's boot files (the new
        # start menu) were written only by the timer, seven minutes into its first good start, so a restart before
        # then kept the old menu. The good mark now starts the boot-files step itself; the timer stays as a second try.
        units = MODULE / 'rootfs/etc/systemd/system'
        good = (units / 'thinclient-stick-good.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-stick good\n'
                      'ExecStartPost=-/usr/bin/systemctl --no-block start thinclient-stick-boot.service', good)
        # a failed good mark runs no ExecStartPost: no boot files from a start that was not marked good
        self.assertNotIn('ExecStopPost', good)
        timer = (units / 'thinclient-stick-boot.timer').read_text(encoding='utf-8')
        self.assertIn('ConditionPathExists=!/run/thinclient-menu', timer)
        self.assertIn('ConditionPathExists=!/run/thinclient-menu',
                      (units / 'thinclient-stick-good.timer').read_text(encoding='utf-8'),
                      'the start menu\'s start marks nothing good, so it writes no boot files either')

    def test_the_bios_loader_reads_the_menu_once(self):
        # 19 December 2026: core.img's own config ran "configfile $prefix/grub.cfg", so the menu Shift or Esc showed
        # was a menu inside a menu; Esc left it, GRUB's normal mode read the menu again, hidden, and the thin client
        # started a second later. Normal mode reads $prefix/grub.cfg by itself: the early config only finds TC_EFI.
        text = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        early = text[text.index('cat > "$work/early.cfg" <<\'EARLY\'\n'):]
        early = early[early.index('\n') + 1:early.index('\nEARLY\n')]
        lines = [line.strip() for line in early.splitlines()]
        self.assertFalse([line for line in lines if line.split()[:1] in (['configfile'], ['source'], ['normal'])],
                         'the menu is read once, by normal mode')
        self.assertEqual(lines[-2:], ['set prefix=($root)/EFI/debian', 'clear'])
        self.assertIn('-p /EFI/debian', text)

    def test_the_image_has_the_signature_checker(self):
        import thinclient as tc
        self.assertIn('sbsigntool', tc.CORE_PACKAGES)


if __name__ == '__main__':
    unittest.main()
