"""P194: every thin-client image carries the private-network client and a VNC server, with no switch; the node
joins only with a login server and a key or saved state, spends its single-use key, and VNC never answers off the
private network."""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
import thinclient as tc  # noqa: E402

HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-tailnet'
UNITS = MODULE / 'rootfs/etc/systemd/system'


def load(conf, data, run):
    sys.dont_write_bytecode = True   # a compiled copy must never land in the folder that is copied into the image
    os.environ.update(THINCLIENT_TAILNET_CONF=str(conf), THINCLIENT_DATA=str(data), THINCLIENT_RUN=str(run))
    loader = importlib.machinery.SourceFileLoader('thinclient_tailnet', str(HELPER))
    spec = importlib.util.spec_from_loader('thinclient_tailnet', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Settings(unittest.TestCase):
    def test_defaults_never_join(self):
        s = tc.check_profile({})
        self.assertEqual(s['tailnet'], {'login_server': '', 'hostname_prefix': 'thinclient', 'vnc_port': 5900,
                                        'signin_address': '', 'signin_hosts': []})

    def test_ranges(self):
        for bad in ({'login_server': 'http://vpn.example.com'}, {'login_server': 'https://vpn.example.com/x'},
                    {'login_server': 'https://user:pw@vpn.example.com'}, {'vnc_port': 41641}, {'vnc_port': 80},
                    {'vnc_port': True}, {'hostname_prefix': 'Thin'}, {'hostname_prefix': ''}, {'unknown': 1}):
            with self.assertRaises(tc.ProfileError, msg=bad):
                tc.check_profile({'tailnet': bad})
        ok = tc.check_profile({'tailnet': {'login_server': 'https://vpn.example.com', 'vnc_port': 5901}})
        self.assertEqual(ok['tailnet']['vnc_port'], 5901)

    def test_built_in_for_every_image_with_no_switch(self):
        for profile in ({}, {'stick': True}, {'bluetooth': False, 'wifi': True}):
            s = tc.check_profile(profile)
            self.assertIn('wayvnc', tc.packages(s))
            self.assertIn('nftables', tc.packages(s))
            env = tc.build_env(s, 'v1')
            self.assertIn(f"TC_TAILSCALE_SHA256={tc.TAILSCALE['sha256']}", env)
            self.assertIn(f"tailscale_{tc.TAILSCALE['version']}_amd64.tgz", env)
            self.assertIn('etc/thinclient/tailnet.json', tc.rootfs_files(s))
        self.assertRegex(tc.TAILSCALE['sha256'], r'^[0-9a-f]{64}$')
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('thinclient-tailscaled.service thinclient-tailnet.service thinclient-vnc.service', customize)
        self.assertIn('is not the pinned', customize, 'the download is checked against the pinned SHA-256')

    def test_the_login_server_reaches_the_image(self):
        s = tc.check_profile({'tailnet': {'login_server': 'https://vpn.example.com'}})
        conf = json.loads(tc.rootfs_files(s)['etc/thinclient/tailnet.json'])
        self.assertEqual(conf['login_server'], 'https://vpn.example.com')


class Units(unittest.TestCase):
    def test_every_service_needs_a_login_server(self):
        for name in ('thinclient-tailscaled.service', 'thinclient-tailnet.service', 'thinclient-vnc.service'):
            text = (UNITS / name).read_text(encoding='utf-8')
            self.assertIn('ExecCondition=/usr/local/sbin/thinclient-tailnet enabled', text, name)

    def test_vnc_is_shared_only_through_the_consent_gate(self):
        # P194 (owner, 7 December 2026): the gate holds the private-network port; wayvnc runs as the kiosk user on a
        # private socket, started only after the person accepted.
        unit = (UNITS / 'thinclient-vnc.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-vnc-gate', unit)
        gate = (MODULE / 'rootfs/usr/local/sbin/thinclient-vnc-gate').read_text(encoding='utf-8')
        self.assertIn("os.path.join(RUN, 'tailnet-ip')", gate)
        self.assertIn("'runuser', '-u', 'kiosk'", gate)
        self.assertNotIn('0.0.0.0', gate)
        script = (MODULE / 'rootfs/usr/local/sbin/thinclient-vnc').read_text(encoding='utf-8')
        self.assertIn('exec /usr/bin/wayvnc --unix-socket "$sock_path"', script)
        self.assertNotIn('0.0.0.0', script)


class Helper(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.conf = self.root / 'tailnet.json'
        self.data, self.run = self.root / 'data', self.root / 'run'
        self.data.mkdir()
        self.run.mkdir()
        self.conf.write_text(json.dumps({'login_server': 'https://vpn.example.com', 'hostname_prefix': 'tc',
                                         'vnc_port': 5900}), encoding='utf-8')
        self.mod = load(self.conf, self.data, self.run)
        self.label = self.root / 'TC_DATA'          # the stick's data partition, as udev names it
        self.label.write_bytes(b'')
        self.mod.DATA_LABEL = str(self.label)
        self.mod.VAULT_PART = str(self.root / 'no-vault-part')

    def test_a_desktop_never_uses_a_plugged_in_sticks_vault(self):
        # Owner, 10 December 2026: a stick plugged into a desktop has its own TC_VAULT and TC_DATA.
        part = self.root / 'TC_VAULT'
        part.write_bytes(b'')
        self.mod.VAULT_PART = str(part)
        cmd = self.root / 'cmdline'
        cmd.write_text('boot=live tc_slot=A quiet\n', encoding='utf-8')
        with mock.patch.dict(os.environ, {'THINCLIENT_CMDLINE': str(cmd)}):
            self.assertEqual(self.mod.vault_part(), str(part))
            self.assertEqual(self.mod.data_device(), '/dev/disk/by-label/TC_DATA')
            cmd.write_text('boot=live tc_route=desktop tc_slot=A tc_data=1A2B-3C4D\n', encoding='utf-8')
            self.assertEqual(self.mod.vault_part(), '')
            self.assertEqual(self.mod.data_device(), '/dev/disk/by-uuid/1A2B-3C4D')
            cmd.write_text('boot=live tc_route=desktop tc_data=../../x\n', encoding='utf-8')
            self.assertEqual(self.mod.data_device(), '/dev/disk/by-label/TC_DATA', 'only a well-formed ID is used')

    def test_enabled_follows_the_login_server(self):
        self.assertEqual(self.mod.cmd_enabled(), 0)
        self.conf.write_text(json.dumps({'login_server': ''}), encoding='utf-8')
        self.assertEqual(self.mod.cmd_enabled(), 1)

    def test_network_boot_has_no_node_and_no_support_screen(self):
        # acts-76's review, 7 December 2026: no stick, no TC_VAULT, no vault file, no TC_DATA: the node's state cannot
        # survive a restart, so it would ask for an approval at every start. The services do not start at all.
        self.label.unlink()
        with mock.patch.object(self.mod, 'data_mounted', return_value=False):
            self.assertEqual(self.mod.cmd_enabled(), 1)
        vault = self.root / 'vault-part'
        vault.write_bytes(b'')
        self.mod.VAULT_PART = str(vault)
        with mock.patch.object(self.mod, 'data_mounted', return_value=False):
            self.assertEqual(self.mod.cmd_enabled(), 0, 'a stick with its vault partition still joins')
        for name in ('thinclient-tailscaled.service', 'thinclient-tailnet.service', 'thinclient-vnc.service'):
            self.assertIn('ExecCondition=/usr/local/sbin/thinclient-tailnet enabled',
                          (UNITS / name).read_text(encoding='utf-8'), name)

    def test_a_join_that_hangs_is_stopped_not_raised(self):
        proc = mock.Mock()
        proc.poll.return_value = 0
        proc.wait.side_effect = [self.mod.subprocess.TimeoutExpired('tailscale', 60), 0]
        with mock.patch.object(self.mod.subprocess, 'Popen', return_value=proc),                 mock.patch.object(self.mod, 'serve_approval'),                 mock.patch.object(self.mod, 'status', return_value={'BackendState': 'NeedsLogin'}):
            self.assertFalse(self.mod.wait_for_approval(['tailscale', 'up']))
        self.assertTrue(proc.kill.called)

    def test_firewall_drops_vnc_off_the_private_network(self):
        with mock.patch.object(self.mod.subprocess, 'run') as run:
            self.mod.firewall(5900)
        rules = run.call_args.kwargs['input'].decode()
        self.assertIn('tcp dport 5900 iifname != "tailscale0" drop', rules)
        self.assertIn('hook input', rules)

    def test_the_key_is_used_once_and_removed(self):
        key = self.data / 'tailnet-authkey'
        key.write_text('k' * 40, encoding='utf-8')
        calls = []

        def fake_run(args, **kwargs):
            calls.append(args)
            out = b''
            if 'status' in args:
                out = json.dumps({'BackendState': 'NeedsLogin'}).encode()
            elif args[-2:] == ['ip', '-4']:
                out = b'100.100.0.9\n'
            return mock.Mock(returncode=0, stdout=out, stderr=b'')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=fake_run):
            self.assertEqual(self.mod.cmd_up(), 0)
        up = [c for c in calls if 'up' in c][0]
        self.assertIn(f'--auth-key=file:{key}', up)
        self.assertIn('--accept-dns=false', up)
        self.assertFalse(key.exists(), 'the spent key is removed')
        self.assertEqual((self.run / 'tailnet-ip').read_text(encoding='utf-8').strip(), '100.100.0.9')
        self.assertFalse(any('k' * 40 in ' '.join(c) for c in calls), 'the key is passed by file, never inline')

    def test_no_key_and_no_state_waits_for_an_administrator(self):
        # owner, 7 December 2026: a moved or expired stick is released by an administrator's command, no fresh key
        def fake_run(args, **kwargs):
            out = json.dumps({'BackendState': 'NeedsLogin'}).encode() if 'status' in args else b''
            return mock.Mock(returncode=0, stdout=out, stderr=b'')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=fake_run) as run, \
                mock.patch.object(self.mod, 'wait_for_approval', return_value=False) as wait:
            self.assertEqual(self.mod.cmd_up(), 1)
        self.assertTrue(wait.called)
        self.assertFalse(any(a.startswith('--auth-key') for c in run.call_args_list for a in c.args[0]))
        self.assertFalse((self.run / 'tailnet-ip').exists())

    def test_the_approval_code_is_the_part_an_administrator_types(self):
        url = 'https://vpn.example.com/register/hskey-authreq-L0UDCCUTyW71Tak7QcHw44TZ'
        self.assertEqual(self.mod.approval_code(url), 'L0UD CCUT yW71 Tak7 QcHw 44TZ')
        self.assertEqual(self.mod.approval_code(''), '')
        page = self.mod.approval_page('ABCD EFGH')
        self.assertIn("administrator's approval", page)
        self.assertIn('ABCD EFGH', page)

    def test_the_kiosk_shows_the_approval_page(self):
        launcher = tc.rootfs_files(tc.check_profile({'stick': True}))['usr/local/bin/thinclient-browser']
        self.assertIn('/run/thinclient/approval-needed', launcher)
        self.assertIn('127.0.0.1:8767', launcher)

    def test_saved_state_rejoins_without_a_key(self):
        def fake_run(args, **kwargs):
            out = b''
            if 'status' in args:
                out = json.dumps({'BackendState': 'Stopped'}).encode()
            elif args[-2:] == ['ip', '-4']:
                out = b'100.100.0.9\n'
            return mock.Mock(returncode=0, stdout=out, stderr=b'')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=fake_run) as run:
            self.assertEqual(self.mod.cmd_up(), 0)
        up = [c.args[0] for c in run.call_args_list if 'up' in c.args[0]][0]
        self.assertFalse(any(a.startswith('--auth-key') for a in up))


class Vault(unittest.TestCase):
    """The stick's node state is in a LUKS2 vault sealed to the PC's TPM 2.0 (owner, 7 December 2026)."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        conf = self.root / 'tailnet.json'
        self.data, self.run = self.root / 'data', self.root / 'run'
        self.data.mkdir()
        self.run.mkdir()
        conf.write_text(json.dumps({'login_server': 'https://vpn.example.com'}), encoding='utf-8')
        self.mod = load(conf, self.data, self.run)
        self.part, self.tpm = self.root / 'vault-part', self.root / 'tpmrm0'
        self.part.write_bytes(b'')
        self.tpm.write_bytes(b'')
        self.mod.VAULT_PART, self.mod.TPM_DEVICE = str(self.part), str(self.tpm)
        self.mod.VAULT = str(self.root / 'vault')
        self.mod.UNLOCK_WAIT = 0

    def fake(self, is_luks, opens=True):
        calls = []

        def run(args, **kwargs):
            calls.append(list(args))
            code = 0
            if args[1:2] == ['isLuks']:
                code = 0 if is_luks else 1
            elif args[1:3] == ['open', '--token-only']:
                code = 0 if opens else 1
            return mock.Mock(returncode=code, stdout=b'', stderr=b'')
        return calls, run

    def test_first_start_makes_the_vault_and_seals_it_to_the_tpm(self):
        calls, run = self.fake(is_luks=False)
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run):
            self.assertEqual(self.mod.open_vault(), 'open')
        names = [' '.join(c[:2]) for c in calls]
        fmt = [c for c in calls if 'luksFormat' in c][0]
        self.assertIn('luks2', fmt)
        enroll = [c for c in calls if c[0].endswith('systemd-cryptenroll')][0]
        self.assertIn('--tpm2-device=auto', enroll)
        self.assertIn('--tpm2-pcrs=7', enroll)
        self.assertIn('--wipe-slot=password', enroll, 'the random key is removed: only the TPM opens it')
        self.assertLess(names.index(' '.join(fmt[:2])), names.index(' '.join(enroll[:2])))
        self.assertTrue(any(c[1:3] == ['open', '--token-only'] for c in calls))
        self.assertFalse((self.run / '.vault-key').exists(), 'the random key never stays on disk')

    def test_another_pc_gets_a_new_vault_sealed_to_its_own_tpm(self):
        # owner, 7 December 2026: the old state is useless there; the stick then waits for an administrator
        state = {'luks': True}

        def run(args, **kwargs):
            code = 0
            if args[1:2] == ['isLuks']:
                code = 0 if state['luks'] else 1
            elif args[1:3] == ['open', '--token-only']:
                code = 1 if state['luks'] is True else 0
            elif args[0] == 'wipefs':
                state['luks'] = False
            elif 'luksFormat' in args:
                state['luks'] = 'new'
            return mock.Mock(returncode=code, stdout=b'', stderr=b'')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run) as sub:
            self.assertEqual(self.mod.open_vault(), 'open')
        seq = [c.args[0] for c in sub.call_args_list]
        self.assertEqual(seq[1][1:3], ['open', '--token-only'])
        self.assertTrue(any(c[0] == 'wipefs' for c in seq))
        self.assertTrue(any('luksFormat' in c for c in seq))
        self.assertTrue(any('--tpm2-pcrs=7' in c for c in seq))

    def test_no_tpm_binds_the_vault_to_the_hardware_fingerprint(self):
        # owner, 7 December 2026: PCs without a TPM 2.0 bind to their hardware, not "approve at every start"
        self.tpm.unlink()
        calls, run = self.fake(is_luks=False)
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run), \
                mock.patch.object(self.mod, 'data_mounted', return_value=True), \
                mock.patch.object(self.mod, 'fingerprint', return_value=(b'x' * 32, ['cpu', 'disk_serial', 'nic_mac'])):
            self.assertEqual(self.mod.open_vault(), 'open')
        self.assertFalse(any(c[0].endswith('systemd-cryptenroll') for c in calls), 'no TPM step without a TPM')
        fmt = [c for c in calls if 'luksFormat' in c][0]
        self.assertIn('--key-file', fmt)
        self.assertTrue(any(c[1:3] == ['open', '--key-file'] for c in calls))
        self.assertEqual(len((self.data / 'vault-salt').read_bytes()), 32, 'the random salt is kept on the stick')
        self.assertFalse((self.run / '.vault-key').exists(), 'the derived key never stays on disk')

    def test_a_tpm_that_refuses_the_seal_falls_back_to_the_fingerprint(self):
        # P195: on an office desktop Windows may own the TPM
        calls = []

        def run(args, **kwargs):
            calls.append(list(args))
            code = 1 if args[0].endswith('systemd-cryptenroll') or args[1:2] == ['isLuks'] else 0
            return mock.Mock(returncode=code, stdout=b'', stderr=b'refused')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run),                 mock.patch.object(self.mod, 'data_mounted', return_value=True),                 mock.patch.object(self.mod, 'fingerprint', return_value=(b'x' * 32, ['disk_serial', 'nic_mac'])):
            self.assertEqual(self.mod.open_vault(), 'open')
        self.assertTrue(any(c[1:3] == ['open', '--key-file'] for c in calls), 'opened with the fingerprint key')
        self.assertTrue((self.data / 'vault-salt').exists())

    def test_a_vault_that_does_not_open_at_once_is_tried_again_before_it_is_wiped(self):
        # acts-76's review, 7 December 2026: a busy TPM must not cost a new approval
        tries = {'n': 0}

        def run(args, **kwargs):
            code = 0
            if args[1:3] == ['open', '--token-only']:
                tries['n'] += 1
                code = 1 if tries['n'] < 3 else 0
            return mock.Mock(returncode=code, stdout=b'', stderr=b'')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run) as sub:
            self.assertEqual(self.mod.open_vault(), 'open')
        self.assertEqual(tries['n'], 3)
        self.assertFalse(any(c.args[0][0] == 'wipefs' for c in sub.call_args_list), 'opened on the third try: no wipe')

    def test_the_fingerprint_vault_uses_argon2id(self):
        self.tpm.unlink()
        calls, run = self.fake(is_luks=False)
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run),                 mock.patch.object(self.mod, 'data_mounted', return_value=True),                 mock.patch.object(self.mod, 'fingerprint', return_value=(b'x' * 32, ['disk_serial', 'nic_mac'])):
            self.mod.open_vault()
        fmt = [c for c in calls if 'luksFormat' in c][0]
        self.assertEqual(fmt[fmt.index('--pbkdf') + 1], 'argon2id')
        self.assertNotIn('--pbkdf-force-iterations', fmt)
        self.assertEqual(fmt[fmt.index('--pbkdf-memory') + 1], '262144', 'opens in a PC with little memory')

    def test_another_pc_without_a_tpm_gets_a_new_vault(self):
        self.tpm.unlink()
        (self.data / 'vault-salt').write_bytes(b's' * 32)
        state = {'luks': True}

        def run(args, **kwargs):
            code = 0
            if args[1:2] == ['isLuks']:
                code = 0 if state['luks'] else 1
            elif args[1:3] == ['open', '--key-file']:
                code = 1 if state['luks'] is True else 0
            elif args[0] == 'wipefs':
                state['luks'] = False
            elif 'luksFormat' in args:
                state['luks'] = 'new'
            return mock.Mock(returncode=code, stdout=b'', stderr=b'')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run) as sub, \
                mock.patch.object(self.mod, 'data_mounted', return_value=True), \
                mock.patch.object(self.mod, 'fingerprint', return_value=(b'y' * 32, ['product_uuid', 'nic_mac'])):
            self.assertEqual(self.mod.open_vault(), 'open')
        self.assertTrue(any(c.args[0][0] == 'wipefs' for c in sub.call_args_list))
        self.assertNotEqual((self.data / 'vault-salt').read_bytes(), b's' * 32, 'a new salt for the new PC')

    def test_a_weak_pc_keeps_no_vault_and_waits_for_approval(self):
        # P227 (owner, 12 December 2026): fewer than two IDs that tell the PC apart: no vault, approval at every start
        self.tpm.unlink()
        calls, run = self.fake(is_luks=False)
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run), \
                mock.patch.object(self.mod, 'data_mounted', return_value=True), \
                mock.patch.object(self.mod, 'fingerprint', return_value=(b'w' * 32, ['cpu', 'nic_mac'])):
            self.assertEqual(self.mod.open_vault(), 'weak')
        self.assertFalse(any('luksFormat' in c for c in calls), 'no vault is made on a weak PC')
        self.assertFalse((self.data / 'vault-salt').exists())
        self.assertTrue((self.run / 'weak-pc').exists(), 'the node name carries -weak')
        self.assertEqual((self.run / 'vault-lock').read_text(encoding='utf-8').strip(), 'weak')
        self.mod.set_vault_status('weak')
        self.assertIsNone(self.mod.state_dir(), 'the node state stays in memory')

    def test_a_weak_pc_wipes_the_vault_it_already_had(self):
        # P227: a vault bound to one or two IDs would open wherever those IDs are copied, so it is wiped
        self.tpm.unlink()
        (self.data / 'vault-salt').write_bytes(b's' * 32)
        calls, run = self.fake(is_luks=True)
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run), \
                mock.patch.object(self.mod, 'data_mounted', return_value=True), \
                mock.patch.object(self.mod, 'fingerprint', return_value=(b'w' * 32, ['product_uuid', 'cpu'])):
            self.assertEqual(self.mod.open_vault(), 'weak')
        self.assertTrue(any(c[0] == 'wipefs' for c in calls))
        self.assertFalse(any(c[1:3] == ['open', '--key-file'] for c in calls), 'the weak vault is never opened')
        self.assertFalse(any('luksFormat' in c for c in calls), 'and no new one is made')
        self.assertFalse((self.data / 'vault-salt').exists())

    def test_a_weak_pc_with_a_tpm_still_seals_to_the_tpm(self):
        # P227 concerns the fingerprint only: a TPM 2.0 seal does not depend on the PC's IDs
        calls, run = self.fake(is_luks=False)
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run), \
                mock.patch.object(self.mod, 'fingerprint', return_value=(b'w' * 32, ['cpu'])):
            self.assertEqual(self.mod.open_vault(), 'open')
        self.assertTrue(any(c[0].endswith('systemd-cryptenroll') for c in calls))

    def test_a_weak_pc_whose_tpm_refuses_the_seal_keeps_no_vault(self):
        calls = []

        def run(args, **kwargs):
            calls.append(list(args))
            code = 1 if args[0].endswith('systemd-cryptenroll') or args[1:2] == ['isLuks'] else 0
            return mock.Mock(returncode=code, stdout=b'', stderr=b'refused')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run), \
                mock.patch.object(self.mod, 'data_mounted', return_value=True), \
                mock.patch.object(self.mod, 'fingerprint', return_value=(b'w' * 32, ['nic_mac'])):
            self.assertEqual(self.mod.open_vault(), 'weak')
        self.assertFalse((self.data / 'vault-salt').exists())

    def test_a_weak_pc_joins_only_after_an_approval(self):
        self.mod.set_vault_status('weak')

        def fake_run(args, **kwargs):
            out = json.dumps({'BackendState': 'NeedsLogin'}).encode() if 'status' in args else b''
            return mock.Mock(returncode=0, stdout=out, stderr=b'')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=fake_run), \
                mock.patch.object(self.mod, 'firewall'), \
                mock.patch.object(self.mod, 'key_file', return_value=''), \
                mock.patch.object(self.mod, 'wait_for_approval', return_value=False) as wait:
            self.assertEqual(self.mod.cmd_up(), 1)
        self.assertTrue(wait.called)

    def test_a_locked_vault_does_not_join(self):
        self.mod.set_vault_status('locked')
        with mock.patch.object(self.mod.subprocess, 'run') as sub:
            self.assertEqual(self.mod.cmd_up(), 0)
        self.assertFalse(any('up' in c.args[0] for c in sub.call_args_list))

    def test_open_vault_holds_the_state(self):
        self.mod.set_vault_status('open')
        with mock.patch.object(self.mod, 'mounted', return_value=True):
            self.assertEqual(self.mod.state_dir(), os.path.join(self.mod.VAULT, 'tailscale'))

    def test_the_stick_has_a_vault_partition(self):
        text = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        self.assertIn('-c 5:TC_VAULT', text)
        for pkg in ('cryptsetup-bin', 'systemd-cryptsetup', 'libtss2-tcti-device0t64'):
            self.assertIn(pkg, tc.packages(tc.check_profile({'stick': True})))


class Fingerprint(unittest.TestCase):
    """The hardware fingerprint for PCs without a TPM 2.0 (owner, 7 December 2026)."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        conf = self.root / 'tailnet.json'
        (self.root / 'data').mkdir()
        (self.root / 'run').mkdir()
        conf.write_text('{}', encoding='utf-8')
        self.mod = load(conf, self.root / 'data', self.root / 'run')
        self.sys = self.root / 'sysroot'
        self.mod.SYSROOT = str(self.sys)
        self.mod.VAULT_PART = str(self.root / 'no-such-part')

    def put(self, rel, text):
        path = self.sys / rel.lstrip('/')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def pc(self, uuid='4c4c4544-0042-3510-8051-b4c04f4d3132', board='CN7016345B00K1', mac='00:1a:2b:3c:4d:5e',
           disk='S4EWNX0R123456'):
        self.put('/sys/class/dmi/id/product_uuid', uuid + '\n')
        self.put('/sys/class/dmi/id/board_serial', board + '\n')
        self.put('/proc/cpuinfo', 'processor\t: 0\nvendor_id\t: GenuineIntel\ncpu family\t: 6\nmodel\t\t: 158\n'
                 'stepping\t: 10\nmodel name\t: x\n\nprocessor\t: 1\n')
        self.put('/sys/block/sda/removable', '0\n')
        self.put('/sys/block/sda/device/serial', disk + '\n')
        self.put('/sys/block/sdb/removable', '1\n')
        self.put('/sys/block/sdb/device/serial', 'STICK\n')
        (self.sys / 'sys/devices/pci0000:00/0000:00:1f.6').mkdir(parents=True, exist_ok=True)
        (self.sys / 'sys/class/net/eno1').mkdir(parents=True, exist_ok=True)
        os.symlink(self.sys / 'sys/devices/pci0000:00/0000:00:1f.6', self.sys / 'sys/class/net/eno1/device',
                   target_is_directory=True)
        self.put('/sys/class/net/eno1/address', mac + '\n')

    def test_normalise_and_weak_values(self):
        self.assertEqual(self.mod.normalise('  ABC  Def\n'), 'abc def')
        for bad in ('', '   ', '00000000-0000-0000-0000-000000000000', 'FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF',
                    'To be filled by O.E.M.', 'Default string', '03000200-0400-0500-0006-000700080009',
                    'Not Specified', '0', 'ff:ff:ff:ff:ff:ff'):
            self.assertTrue(self.mod.weak(bad), bad)
        for good in ('4c4c4544-0042-3510-8051-b4c04f4d3132', 'CN7016345B00K1', '00:1a:2b:3c:4d:5e'):
            self.assertFalse(self.mod.weak(good), good)

    def test_hkdf_matches_rfc_5869(self):
        ikm = bytes.fromhex('0b' * 22)
        salt = bytes.fromhex('000102030405060708090a0b0c')
        info = bytes.fromhex('f0f1f2f3f4f5f6f7f8f9')
        self.assertEqual(self.mod.hkdf(ikm, salt, info, 42).hex(),
                         '3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865')

    def test_fingerprint_uses_strong_ids_in_a_fixed_order_and_never_ram(self):
        if not hasattr(os, 'symlink'):
            self.skipTest('no symlinks')
        try:
            self.pc()
        except OSError:
            self.skipTest('symlinks not allowed here')
        digest, strong = self.mod.fingerprint()
        self.assertEqual(strong, ['product_uuid', 'board_serial', 'cpu', 'disk_serial', 'nic_mac'])
        self.assertEqual(len(digest), 32)
        self.assertNotIn('ram', ' '.join(self.mod.FINGERPRINT_ORDER).lower())
        again, _ = self.mod.fingerprint()
        self.assertEqual(digest, again, 'the same PC gives the same fingerprint')
        self.put('/sys/class/dmi/id/product_uuid', '4c4c4544-0042-3510-8051-b4c04f4d9999\n')
        self.assertNotEqual(self.mod.fingerprint()[0], digest, 'another PC gives another fingerprint')
        self.put('/sys/class/dmi/id/product_uuid', 'To be filled by O.E.M.\n')
        self.put('/sys/class/dmi/id/board_serial', 'Default string\n')
        _, strong = self.mod.fingerprint()
        self.assertEqual(strong, ['cpu', 'disk_serial', 'nic_mac'], 'placeholder IDs are left out')
        self.assertNotIn('STICK', str(self.mod.disk_serial()), 'the stick is never the PC disk')

    def test_fewer_than_two_strong_ids_is_a_weak_pc(self):
        (self.root / 'data' / 'vault-salt').write_bytes(b's' * 32)
        with mock.patch.object(self.mod, 'fingerprint', return_value=(b'z' * 32, ['cpu'])):
            self.assertTrue(self.mod.weak_pc())
        # P227: the CPU's identifier is shared by every PC of a model, so it does not count
        with mock.patch.object(self.mod, 'fingerprint', return_value=(b'z' * 32, ['cpu', 'nic_mac'])):
            self.assertTrue(self.mod.weak_pc())
        with mock.patch.object(self.mod, 'fingerprint', return_value=(b'z' * 32, ['cpu', 'disk_serial', 'nic_mac'])):
            self.assertFalse(self.mod.weak_pc())
        with mock.patch.object(self.mod, 'fingerprint', return_value=(b'z' * 32, ['product_uuid', 'board_serial'])):
            self.assertFalse(self.mod.weak_ids())
        (self.root / 'run' / 'weak-pc').write_text('', encoding='utf-8')
        self.assertTrue(self.mod.weak_suffix() == '-weak')

    def test_the_key_depends_on_the_pc_and_the_salt(self):
        with mock.patch.object(self.mod, 'fingerprint', return_value=(b'a' * 32, ['cpu', 'nic_mac'])):
            k1, _ = self.mod.fingerprint_key(b'1' * 32)
            k2, _ = self.mod.fingerprint_key(b'2' * 32)
        with mock.patch.object(self.mod, 'fingerprint', return_value=(b'b' * 32, ['cpu', 'nic_mac'])):
            k3, _ = self.mod.fingerprint_key(b'1' * 32)
        self.assertEqual(len(k1), 32)
        self.assertEqual(len({k1, k2, k3}), 3)


BASE = '127.0.0.1 localhost' + chr(10) + '::1 localhost' + chr(10)


class SigninGate(unittest.TestCase):
    """P193 (owner, 9 December 2026): the "thin client only" group signs in only through our thin clients. Once the
    node has joined, the sign-in host names go to the sign-in gate's private address; before that, never."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.hosts = self.dir / 'hosts'
        self.hosts.write_text(BASE, encoding='utf-8')
        os.environ['THINCLIENT_HOSTS'] = str(self.hosts)
        self.mod = load(self.dir / 'tailnet.json', self.dir / 'data', self.dir / 'run')
        self.mod.log = lambda text: None
        self.conf = {'signin_address': '100.100.0.9', 'signin_hosts': ['sso.example.com']}

    def tearDown(self):
        os.environ.pop('THINCLIENT_HOSTS', None)

    def test_joined_sends_the_sign_in_host_to_the_gate_and_keeps_the_rest(self):
        self.mod.signin_route(self.conf, joined=True)
        text = self.hosts.read_text(encoding='utf-8')
        self.assertIn('100.100.0.9 sso.example.com', text)
        self.assertTrue(text.startswith(BASE))
        self.mod.signin_route(self.conf, joined=True)   # again: one block, not two
        self.assertEqual(self.hosts.read_text(encoding='utf-8').count('sso.example.com'), 1)

    def test_not_joined_or_not_set_removes_only_our_block(self):
        self.mod.signin_route(self.conf, joined=True)
        self.mod.signin_route(self.conf, joined=False)
        self.assertEqual(self.hosts.read_text(encoding='utf-8'), BASE)
        self.mod.signin_route({}, joined=True)
        self.assertNotIn('thinclient-signin', self.hosts.read_text(encoding='utf-8'))

    def test_the_settings_check_the_address_and_names(self):
        import tcsettings
        ok = {'signin_address': '100.100.0.9', 'signin_hosts': ['sso.example.com']}
        self.assertEqual(tcsettings.signin_errors(ok), [])
        self.assertEqual(tcsettings.signin_errors({}), [])
        for bad in ({'signin_address': '10.0.0.5', 'signin_hosts': ['sso.example.com']},
                    {'signin_address': '100.100.0.9', 'signin_hosts': []},
                    {'signin_address': '', 'signin_hosts': ['sso.example.com']},
                    {'signin_address': '100.100.0.9', 'signin_hosts': ['100.100.0.9']},
                    {'signin_address': '100.100.0.9', 'signin_hosts': ['bad name']},
                    {'signin_address': '100.100.0.9', 'signin_hosts': ['h%d.example.com' % i for i in range(11)]}):
            self.assertTrue(tcsettings.signin_errors(bad), bad)
        with self.assertRaises(tc.ProfileError):
            tc.check_profile({'tailnet': {'signin_address': '10.0.0.5', 'signin_hosts': ['sso.example.com']}})

    def test_the_signed_file_carries_the_keys_only_when_set(self):
        """Images built before P193 refuse a file with keys they do not know."""
        plain = tc.settings_file(tc.check_profile({}), 1)
        self.assertNotIn('signin_address', plain['tailnet'])
        gate = tc.settings_file(tc.check_profile({'tailnet': self.conf}), 1)
        self.assertEqual(gate['tailnet']['signin_hosts'], ['sso.example.com'])
        files = __import__('tcsettings').files(__import__('tcsettings').check(gate))
        self.assertEqual(json.loads(files['etc/thinclient/tailnet.json'][0])['signin_address'], '100.100.0.9')


if __name__ == '__main__':
    unittest.main()
