"""P224: the vault's TPM seal to what started (tcseal), and its use by thinclient-stick and thinclient-tailnet."""
import hashlib
import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'integrations/thinclient/rootfs/usr/local/lib/thinclient'))
import tcseal  # noqa: E402

# The command line systemd-boot 257 gave Debian's 6.12 kernel in the virtual PC (12 December 2026), and the digest its
# EFI stub measured into PCR 9 (and systemd-boot into PCR 12): UTF-16 with the closing NUL.
MEASURED_CMDLINE = ('initrd=\\EFI\\thinclient\\slots\\A\\initrd.img boot=live components live-media-path=/live '
                    'sysrq_always_enabled=0 nosplash quiet loglevel=3 vt.global_cursor_default=0 console=tty0 '
                    'console=ttyS0,115200n8 systemd.journald.forward_to_console=1 panic=10 '
                    'live-media=/dev/disk/by-label/TC_A tc_slot=A tc_boot=current tc_loader=sdboot')
MEASURED_DIGEST = '64190aa14c536a5c911ddf702e0be0fe5395a6bdbd8e1a1b7129c70d96bf402d'


def h(text):
    return hashlib.sha256(text.encode()).digest()


def event(pcr, kind, digest, data=b''):
    return struct.pack('<III', pcr, kind, 1) + struct.pack('<H', 0x000b) + digest + struct.pack('<I', len(data)) + data


def tag(name):
    return b'\x01\x02\x03\x04' + struct.pack('<I', len(name) + 1) + name + b'\0'


def make_log(shim, loader, kernel, cmdline, initrd, sb=b'sb-on', extra_nine=False):
    """A crypto-agile TCG event log with the events of a systemd-boot start (as in the virtual PC)."""
    spec = b'Spec ID Event03\0' + b'\0' * 8 + struct.pack('<I', 1) + struct.pack('<HH', 0x000b, 32) + b'\0'
    blob = struct.pack('<II', 0, 3) + b'\0' * 20 + struct.pack('<I', len(spec)) + spec
    events = [(4, 0x80000007, h('Calling EFI Application from Boot Option')), (4, 0x4, h('separator')),
              (7, 0x80000001, h(sb.decode())), (7, 0x4, h('separator')), (7, 0x800000e0, h('db entry')),
              (4, tcseal.APPLICATION, shim), (4, tcseal.APPLICATION, loader), (4, tcseal.APPLICATION, kernel)]
    for pcr, kind, digest in events:
        blob += event(pcr, kind, digest)
    blob += event(9, tcseal.EV_EVENT_TAG, cmdline, tag(b'LOADED_IMAGE::LoadOptions'))
    blob += event(9, tcseal.EV_EVENT_TAG, initrd, tag(b'Linux initrd'))
    if extra_nine:
        blob += event(9, tcseal.EV_EVENT_TAG, h('more'), tag(b'something else'))
    blob += event(5, 0x80000007, h('Exit Boot Services Invocation'))
    return blob + b'\0' * 16


def pe(payload, cert=b''):
    """A small PE32+ file: headers, one section, and an optional certificate table."""
    head = bytearray(0x400)
    head[:2] = b'MZ'
    struct.pack_into('<I', head, 0x3c, 0x80)
    head[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<HH', head, 0x84, 0x8664, 1)
    struct.pack_into('<H', head, 0x80 + 20, 240)
    opt = 0x80 + 24
    struct.pack_into('<H', head, opt, 0x20b)
    struct.pack_into('<I', head, opt + 60, 0x400)            # SizeOfHeaders
    struct.pack_into('<I', head, opt + 108, 16)              # NumberOfRvaAndSizes
    section = opt + 240
    head[section:section + 8] = b'.text\0\0\0'
    body = payload.ljust(0x200, b'\0')
    struct.pack_into('<II', head, section + 16, len(body), 0x400)
    blob = bytes(head) + body
    if cert:
        struct.pack_into('<II', head, opt + 112 + 8 * 4, len(blob), len(cert))
        blob = bytes(head) + body + cert
    return blob


class EventLog(unittest.TestCase):
    def test_parse_and_replay(self):
        events = tcseal.parse_log(make_log(h('s'), h('l'), h('k'), h('c'), h('i')))
        self.assertEqual([e[0] for e in events], [4, 4, 7, 7, 7, 4, 4, 4, 9, 9, 5])
        value = b'\0' * 32
        for digest in (h('c'), h('i')):
            value = hashlib.sha256(value + digest).digest()
        self.assertEqual(tcseal.replay(events, 9), value)

    def test_not_crypto_agile_is_refused(self):
        with self.assertRaises(tcseal.SealError):
            tcseal.parse_log(b'\0' * 64)

    def test_check_wants_the_log_to_add_up_and_pcr_9_to_be_the_stub_alone(self):
        events = tcseal.parse_log(make_log(h('s'), h('l'), h('k'), h('c'), h('i')))
        now = {p: tcseal.replay(events, p) for p in tcseal.STRONG}
        tcseal.check(events, now)
        with self.assertRaises(tcseal.SealError):
            tcseal.check(events, {**now, 4: b'\1' * 32})
        extra = tcseal.parse_log(make_log(h('s'), h('l'), h('k'), h('c'), h('i'), extra_nine=True))
        with self.assertRaises(tcseal.SealError):
            tcseal.check(extra, {p: tcseal.replay(extra, p) for p in tcseal.STRONG})


class Prediction(unittest.TestCase):
    def setUp(self):
        self.events = tcseal.parse_log(make_log(h('shim'), h('sdboot'), h('kernel-1'), h('cmd-A'), h('initrd-1')))

    def test_the_same_files_predict_this_start(self):
        got = tcseal.predict(self.events, h('shim'), h('sdboot'), h('kernel-1'), h('initrd-1'), h('cmd-A'))
        self.assertEqual(got, {p: tcseal.replay(self.events, p) for p in tcseal.STRONG})

    def test_a_new_kernel_and_initrd_change_pcrs_4_and_9_only(self):
        got = tcseal.predict(self.events, h('shim'), h('sdboot'), h('kernel-2'), h('initrd-2'), h('cmd-B'))
        later = tcseal.parse_log(make_log(h('shim'), h('sdboot'), h('kernel-2'), h('cmd-B'), h('initrd-2')))
        self.assertEqual(got[4], tcseal.replay(later, 4))
        self.assertEqual(got[9], tcseal.replay(later, 9))
        self.assertEqual(got[7], tcseal.replay(self.events, 7))
        self.assertNotEqual(got[4], tcseal.replay(self.events, 4))

    def test_a_new_shim_leaves_pcr_7_out(self):
        got = tcseal.predict(self.events, h('shim-2'), h('sdboot'), h('kernel-1'), h('initrd-1'), h('cmd-A'))
        self.assertIsNone(got[7])
        self.assertIsNotNone(got[4])

    def test_the_command_line_digest_is_utf16_with_its_nul_as_measured(self):
        self.assertEqual(tcseal.cmdline_digest(MEASURED_CMDLINE).hex(), MEASURED_DIGEST)

    def test_an_entry_gives_the_command_line_systemd_boot_passes(self):
        with tempfile.TemporaryDirectory() as root:
            conf = Path(root) / 'loader/entries/tc-z1-good-A.conf'
            conf.parent.mkdir(parents=True)
            options = MEASURED_CMDLINE.split(' ', 1)[1]
            conf.write_text('title Thin client (A)\nlinux /EFI/thinclient/slots/A/vmlinuz\n'
                            'initrd /EFI/thinclient/slots/A/initrd.img\noptions ' + options + '\n', encoding='utf-8')
            kernel, initrds, cmdline = tcseal.entry(root, str(conf))
        self.assertEqual(cmdline, MEASURED_CMDLINE)
        self.assertEqual(kernel, os.path.join(root, 'EFI/thinclient/slots/A/vmlinuz'))
        self.assertEqual(initrds, [os.path.join(root, 'EFI/thinclient/slots/A/initrd.img')])


class Authenticode(unittest.TestCase):
    def test_the_certificates_and_their_entry_are_left_out(self):
        self.assertEqual(tcseal.authenticode(pe(b'code')), tcseal.authenticode(pe(b'code', cert=b'C' * 64)))

    def test_the_code_counts(self):
        self.assertNotEqual(tcseal.authenticode(pe(b'code')), tcseal.authenticode(pe(b'other')))

    def test_thinclient_stick_hashes_the_same_way(self):
        # P224 found P222's copy 32 bytes off (the certificate table entry); both must agree with the firmware
        import importlib.machinery
        import importlib.util
        path = ROOT / 'integrations/thinclient/rootfs/usr/local/sbin/thinclient-stick'
        loader = importlib.machinery.SourceFileLoader('thinclient_stick_p224', str(path))
        spec = importlib.util.spec_from_loader('thinclient_stick_p224', loader)
        stick = importlib.util.module_from_spec(spec)
        loader.exec_module(stick)
        for blob in (pe(b'code'), pe(b'code', cert=b'C' * 64)):
            self.assertEqual(stick.authenticode_sha256(blob), tcseal.authenticode(blob))


class Tokens(unittest.TestCase):
    """refresh() against a stand-in LUKS2 header (systemd-cryptenroll adds and wipes, luksDump lists)."""

    def setUp(self):
        self.data = Path(tempfile.mkdtemp())
        self.tokens = {'1': [7]}          # a vault sealed before P224 (PCR 7 only)
        self.opens = True
        self.calls = []
        self.events = tcseal.parse_log(make_log(h('shim'), h('sdboot'), h('kernel-1'), h('cmd-A'), h('initrd-1')))
        self.now = {p: tcseal.replay(self.events, p) for p in tcseal.STRONG}

    def run_fake(self, args, **kwargs):
        self.calls.append(list(args))
        name = os.path.basename(args[0])
        if name == 'systemd-cryptenroll':
            pcrs = [a for a in args if a.startswith('--tpm2-pcrs=')]
            wipe = [a for a in args if a.startswith('--wipe-slot=')]
            if pcrs:
                slot = str(max([int(s) for s in self.tokens] + [0]) + 1)
                self.tokens[slot] = [int(p.split(':')[0]) for p in pcrs[0].split('=', 1)[1].split('+')]
            elif wipe:
                for s in wipe[0].split('=', 1)[1].split(','):
                    self.tokens.pop(s)
            return mock.Mock(returncode=0, stdout=b'', stderr=b'')
        if 'luksDump' in args:
            body = {'tokens': {str(i): {'type': 'systemd-tpm2', 'keyslots': [s], 'tpm2-pcrs': p}
                               for i, (s, p) in enumerate(sorted(self.tokens.items()))}}
            return mock.Mock(returncode=0, stdout=json.dumps(body).encode(), stderr=b'')
        if '--test-passphrase' in args:
            return mock.Mock(returncode=0 if self.opens else 1, stdout=b'', stderr=b'')
        return mock.Mock(returncode=0, stdout=b'', stderr=b'')

    def refresh(self, starts):
        with mock.patch.object(tcseal, 'mode', return_value=('strong', self.events)), \
                mock.patch.object(tcseal, 'measured', return_value=self.now), \
                mock.patch.object(tcseal.subprocess, 'run', side_effect=self.run_fake):
            return tcseal.refresh('/dev/vault', str(self.data), starts, lambda text: None)

    def trial(self):
        return ('tc-z2-trial-B+2-0', h('shim'), h('sdboot'), h('kernel-2'), h('initrd-2'), 'tc_slot=B')

    def test_a_good_start_seals_to_itself_and_the_coming_trial_and_drops_the_pcr_7_seal(self):
        self.refresh([self.trial()])
        self.assertEqual(sorted(self.tokens.values()), [[4, 7, 9], [4, 7, 9]])
        records = json.loads((self.data / 'seal.json').read_text())
        self.assertEqual(sorted(t['start'] for t in records['tokens'].values()), ['tc-z2-trial-B+2-0', 'this start'])
        enrolls = [c for c in self.calls if any(a.startswith('--tpm2-pcrs=') for a in c)]
        self.assertTrue(all(any(a.startswith('--tpm2-pcrs=4:sha256=') for a in c) for c in enrolls),
                        'each seal names its expected values')

    def test_it_is_idempotent_and_drops_a_start_that_can_no_longer_come(self):
        self.refresh([self.trial()])
        self.refresh([self.trial()])
        self.assertEqual(len(self.tokens), 2)
        self.refresh([])
        self.assertEqual(list(self.tokens.values()), [[4, 7, 9]])

    def test_new_boot_programs_are_sealed_without_pcr_7(self):
        self.refresh([('tc-z1-good-A with new boot programs', h('shim-2'), h('sdboot-2'), h('kernel-1'),
                       h('initrd-1'), 'tc_slot=A')])
        self.assertIn([4, 9], list(self.tokens.values()))

    def test_nothing_is_removed_when_the_new_seal_for_this_start_does_not_open(self):
        self.opens = False
        with self.assertRaises(tcseal.SealError):
            self.refresh([self.trial()])
        self.assertIn('1', self.tokens, 'the PCR 7 seal stays')

    def test_too_many_coming_starts_are_refused(self):
        starts = [(f's{i}', h('shim'), h('sdboot'), h(f'k{i}'), h('i'), 'x') for i in range(tcseal.MAX_TOKENS + 1)]
        with self.assertRaises(tcseal.SealError):
            self.refresh(starts)

    def test_a_pc_not_started_by_systemd_boot_keeps_its_seal(self):
        with mock.patch.object(tcseal, 'mode', return_value=('secure-boot', 'not started by systemd-boot')), \
                mock.patch.object(tcseal.subprocess, 'run', side_effect=self.run_fake):
            text = tcseal.refresh('/dev/vault', str(self.data), [self.trial()], lambda text: None)
        self.assertIn('PCR 7', text)
        self.assertEqual(self.tokens, {'1': [7]})

    def test_the_reason_names_what_changed(self):
        self.refresh([])
        changed = {**self.now, 9: b'\2' * 32}
        with mock.patch.object(tcseal, 'measured', return_value=changed):
            self.assertEqual(tcseal.changed_pcrs(str(self.data)), [9])
        self.assertIn('start-up files', tcseal.reason_text([9]))


class StickGlue(unittest.TestCase):
    """thinclient-stick's seal_refresh(): nothing to do without an opened vault; the entries it seals."""

    def setUp(self):
        import importlib.machinery
        import importlib.util
        path = ROOT / 'integrations/thinclient/rootfs/usr/local/sbin/thinclient-stick'
        loader = importlib.machinery.SourceFileLoader('thinclient_stick_glue', str(path))
        spec = importlib.util.spec_from_loader('thinclient_stick_glue', loader)
        self.stick = importlib.util.module_from_spec(spec)
        loader.exec_module(self.stick)

    def test_no_vault_opened_means_nothing_to_seal(self):
        with tempfile.TemporaryDirectory() as run:
            with mock.patch.object(self.stick, 'VAULT_OPEN', os.path.join(run, 'vault-lock')), \
                    mock.patch.object(self.stick, 'my_slot', return_value='A'):
                self.assertEqual(self.stick.seal_refresh(), 'no vault')

    def giveup(self, state, cmdline_boot=''):
        import contextlib
        saved = {}

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield '/nowhere'
        with mock.patch.multiple(self.stick, my_slot=mock.Mock(return_value='B'), mounted=mounted,
                                 read_state=mock.Mock(return_value=dict(state)),
                                 write_state=mock.Mock(side_effect=lambda path, new: saved.update(new)),
                                 sd_sync=mock.Mock(return_value=0),
                                 cmdline_value=mock.Mock(return_value=cmdline_boot)), \
                mock.patch.object(self.stick.subprocess, 'run') as run:
            code = self.stick.giveup()
        return code, saved, run

    def test_a_slot_trial_gives_way_and_restarts(self):
        code, saved, run = self.giveup({'slot': 'A', 'trial': 'B', 'tries': '1', 'version_b': 'v2'})
        self.assertEqual(code, 0)
        self.assertEqual((saved['trial'], saved['tries'], saved['version_b']), ('', '0', 'v2'),
                         'the version stays recorded, so the same update is not tried again')
        self.assertEqual(run.call_args.args[0], ['systemctl', '--no-block', 'reboot'])

    def test_a_boot_file_trial_gives_way(self):
        code, saved, _ = self.giveup({'slot': 'B', 'boot_trial': '20261213-x', 'boot_tries': '1'}, 'next')
        self.assertEqual((code, saved['boot_trial']), (0, ''))

    def test_a_good_start_is_not_a_trial(self):
        code, saved, run = self.giveup({'slot': 'B', 'trial': ''})
        self.assertEqual((code, saved), (1, {}))
        run.assert_not_called()

    def test_every_tc_z_entry_is_sealed_but_not_the_way_back_to_grub(self):
        with tempfile.TemporaryDirectory() as esp:
            root = Path(esp)
            for rel in ('EFI/BOOT/BOOTX64.EFI', 'EFI/BOOT/grubx64.efi'):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_bytes(pe(rel.encode()))
            for slot in 'AB':
                folder = root / f'EFI/thinclient/slots/{slot}'
                folder.mkdir(parents=True)
                (folder / 'vmlinuz').write_bytes(pe(b'kernel ' + slot.encode()))
                (folder / 'initrd.img').write_bytes(b'initrd ' + slot.encode())
            entries = root / 'loader/entries'
            entries.mkdir(parents=True)
            for name, slot in (('tc-z1-good-A.conf', 'A'), ('tc-z2-trial-B+2-0.conf', 'B'), ('tc-z0-grub.conf', 'A'),
                               ('tc-m2-install.conf', 'A')):
                (entries / name).write_text(f'# thinclient-sdboot\ntitle x\nlinux /EFI/thinclient/slots/{slot}/vmlinuz\n'
                                            f'initrd /EFI/thinclient/slots/{slot}/initrd.img\noptions tc_slot={slot}\n',
                                            encoding='utf-8')
            starts = self.stick.seal_starts(esp, 'stick')
        self.assertEqual([s[0] for s in starts], ['tc-z1-good-A', 'tc-z2-trial-B+2-0'])
        self.assertEqual(starts[1][4], hashlib.sha256(b'initrd B').digest())
        self.assertEqual(starts[1][5], 'initrd=\\EFI\\thinclient\\slots\\B\\initrd.img tc_slot=B')


class Mode(unittest.TestCase):
    def test_grub_or_no_loader_info_keeps_pcr_7(self):
        with tempfile.TemporaryDirectory() as efivars, mock.patch.object(tcseal, 'EFIVARS', efivars):
            self.assertEqual(tcseal.mode()[0], 'secure-boot')
            Path(efivars, f'LoaderInfo-{tcseal.LOADER_GUID}').write_bytes(b'\x06\0\0\0' + 'GRUB'.encode('utf-16-le'))
            self.assertEqual(tcseal.mode()[0], 'secure-boot')

    def test_systemd_boot_with_a_log_that_adds_up_is_strong(self):
        blob = make_log(h('s'), h('l'), h('k'), h('c'), h('i'))
        events = tcseal.parse_log(blob)
        with tempfile.TemporaryDirectory() as d:
            Path(d, f'LoaderInfo-{tcseal.LOADER_GUID}').write_bytes(
                b'\x06\0\0\0' + 'systemd-boot 257.13-1~deb13u1\0'.encode('utf-16-le'))
            Path(d, 'log').write_bytes(blob)
            pcrs = Path(d, 'pcrs')
            pcrs.mkdir()
            for p in tcseal.STRONG:
                (pcrs / str(p)).write_text(tcseal.replay(events, p).hex().upper() + '\n')
            with mock.patch.multiple(tcseal, EFIVARS=d, EVENT_LOG=str(Path(d, 'log')), PCR_DIR=str(pcrs)):
                self.assertEqual(tcseal.mode()[0], 'strong')
                (pcrs / '9').write_text('00' * 32)
                self.assertEqual(tcseal.mode()[0], 'secure-boot')


if __name__ == '__main__':
    unittest.main()
