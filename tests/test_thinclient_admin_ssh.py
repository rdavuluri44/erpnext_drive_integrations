"""P287 (owner, 17 December 2026: "you should be able to probe and see inside without waiting forever"; then "dont limit
yourself. those are company owned computers and we can do whatever is needed. internal policy is what should be the
limit"): the admins' SSH into a thin client, on the private-network address only, by key only, root only, every session
logged; and tc-diag, the whole diagnostic bundle in one command, read-only."""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import thinclient as tc  # noqa: E402
import tcsettings  # noqa: E402

DIAG = MODULE / 'rootfs/usr/local/sbin/tc-diag'
SSH = MODULE / 'rootfs/usr/local/sbin/thinclient-ssh'
UNITS = MODULE / 'rootfs/etc/systemd/system'
KEY = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8g admin@laptop'


def load(path, name):
    sys.dont_write_bytecode = True
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Settings(unittest.TestCase):
    def test_no_key_by_default_and_left_out_of_the_signed_file(self):
        s = tcsettings.check({})
        self.assertEqual(s['admin'], {'ssh_keys': []})
        self.assertNotIn('admin', tc.leave_out_defaults(s), 'images before P287 still take the file')
        with_key = tcsettings.check({'admin': {'ssh_keys': [KEY]}})
        self.assertEqual(tc.leave_out_defaults(with_key)['admin'], {'ssh_keys': [KEY]})
        text, group = tcsettings.files(with_key)['etc/thinclient/admin_authorized_keys']
        self.assertEqual((text, group), (KEY + '\n', 'admin'))
        self.assertEqual(tcsettings.files(s)['etc/thinclient/admin_authorized_keys'][0], '')

    def test_public_key_lines_only_each_once(self):
        for bad in (['-----BEGIN OPENSSH ' + 'PRIVATE KEY-----'], ['from="1.2.3.4" ' + KEY], [KEY, KEY],
                    [KEY + ' two words'], 'x', [KEY] * 11, ['ssh-dss AAAAB3NzaC1kc3MAAACBAJ' + 'A' * 60]):
            with self.assertRaises(tcsettings.SettingsError, msg=repr(bad)[:60]):
                tcsettings.check({'admin': {'ssh_keys': bad}})
        tcsettings.check({'admin': {'ssh_keys': [KEY.rsplit(' ', 1)[0]]}})   # no comment is fine
        tcsettings.check({'admin': {'ssh_keys': ['ecdsa-sha2-nistp256 ' + 'A' * 140 + '= ops@desk']}})

    def test_a_profile_carries_the_keys_into_the_signed_settings(self):
        s = tc.merged({'admin': {'ssh_keys': [KEY]}})
        self.assertEqual(tc.operational(s)['admin'], {'ssh_keys': [KEY]})

    def test_a_settings_change_restarts_the_ssh_service(self):
        text = (MODULE / 'rootfs/usr/local/sbin/thinclient-settings').read_text(encoding='utf-8')
        # the admin group's restarts start with thinclient-ssh (P279 adds the build VM's check after it)
        self.assertIn("'admin': [['systemctl', '--no-block', 'restart', 'thinclient-ssh.service']", text)


class Image(unittest.TestCase):
    def test_sshd_is_key_only_root_only_and_logs_every_session(self):
        conf = (MODULE / 'rootfs/etc/ssh/sshd_config.d/thinclient.conf').read_text(encoding='utf-8')
        for line in ('PasswordAuthentication no', 'KbdInteractiveAuthentication no', 'PermitEmptyPasswords no',
                     'PermitRootLogin prohibit-password', 'AllowUsers root', 'LogLevel VERBOSE',
                     'AuthorizedKeysFile /etc/thinclient/admin_authorized_keys', 'GSSAPIAuthentication no',
                     'Compression no', 'DisableForwarding yes', 'PermitTunnel no'):
            self.assertIn(line + '\n', conf)

    def test_only_our_service_runs_sshd_and_no_host_key_is_shipped(self):
        custom = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        # P303: the package's host keys are removed in the base (stage 1), before stage 2 enables our service
        self.assertIn('rm -f "$root"/etc/ssh/ssh_host_*', (MODULE / 'customize-base.sh').read_text(encoding='utf-8'))
        for line in ('in_root usermod --lock --shell /bin/bash root', 'in_root systemctl mask ssh.service ssh.socket',
                     'in_root systemctl enable thinclient-ssh.service',
                     'chmod 755 "$root/usr/local/sbin/thinclient-ssh" "$root/usr/local/sbin/tc-diag"'):
            self.assertIn(line, custom)
        for pkg in ('openssh-server', 'pciutils', 'dmidecode'):
            self.assertIn(pkg, tc.CORE_PACKAGES)
        unit = (UNITS / 'thinclient-ssh.service').read_text(encoding='utf-8')
        for line in ('ExecStart=/usr/local/sbin/thinclient-ssh serve',
                     'ExecCondition=/usr/local/sbin/thinclient-tailnet enabled'):
            self.assertIn(line, unit)
        for mode in ('install', 'remove', 'makestick', 'erase', 'reset'):
            self.assertIn(f'ConditionKernelCommandLine=!tc_mode={mode}', unit)
        tailnet = (UNITS / 'thinclient-tailnet.service').read_text(encoding='utf-8')
        self.assertIn('try-restart thinclient-ssh.service', tailnet)

    def test_the_policy_template_names_the_rule(self):
        policy = (ROOT / 'integrations/headscale/policy.hujson').read_text(encoding='utf-8')
        self.assertIn('{"action": "accept", "src": ["tag:admin"], "dst": ["tag:thinclient:22"]}', policy)

    def test_the_support_report_carries_the_sessions(self):
        report = (MODULE / 'rootfs/usr/local/sbin/thinclient-support-report').read_text(encoding='utf-8')
        self.assertIn("'thinclient-ssh'", report)


class Server(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        os.environ.update(THINCLIENT_RUN=str(self.root / 'run'), THINCLIENT_VAULT=str(self.root / 'vault'),
                          THINCLIENT_ADMIN_KEYS=str(self.root / 'keys'))
        (self.root / 'run').mkdir()
        self.mod = load(SSH, 'thinclient_ssh')

    def test_without_a_key_nothing_listens(self):
        (self.root / 'keys').write_text('', encoding='utf-8')
        with mock.patch.object(self.mod, 'firewall') as firewall, mock.patch.object(self.mod.os, 'execv') as execv:
            self.assertEqual(self.mod.serve(), 0)
        firewall.assert_not_called()
        execv.assert_not_called()

    def test_with_a_key_sshd_listens_on_the_private_network_address_only_with_this_pcs_keys(self):
        (self.root / 'keys').write_text(KEY + '\n', encoding='utf-8')
        (self.root / 'run' / 'tailnet-ip').write_text('100.100.0.19\n', encoding='utf-8')
        made = []
        with mock.patch.object(self.mod, 'firewall') as firewall, \
                mock.patch.object(self.mod, 'host_keys', side_effect=lambda d: made.append(d) or [d + '/k']), \
                mock.patch.object(self.mod.os, 'makedirs'), \
                mock.patch.object(self.mod.os, 'execv') as execv:
            self.mod.serve()
        firewall.assert_called_once()
        args = execv.call_args[0][1]
        self.assertIn('ListenAddress=100.100.0.19:22', args)
        self.assertNotIn('ListenAddress=0.0.0.0', ' '.join(args))
        self.assertEqual(made, [str(self.root / 'run' / 'ssh')], 'no vault open: made for this start')
        with mock.patch.object(self.mod, 'mounted', return_value=True):
            self.assertEqual(self.mod.host_key_dir()[0], str(self.root / 'vault' / 'ssh'), 'kept in the vault')

    def test_an_address_off_the_private_network_is_never_used(self):
        (self.root / 'run' / 'tailnet-ip').write_text('192.168.1.10\n', encoding='utf-8')
        with mock.patch.object(self.mod, 'WAIT_SECONDS', 0):
            self.assertEqual(self.mod.address(), '')

    def test_the_firewall_drops_port_22_off_the_private_network(self):
        with mock.patch.object(self.mod.subprocess, 'run') as run:
            self.mod.firewall()
        self.assertIn(b'tcp dport 22 iifname != "tailscale0" drop', run.call_args[1]['input'])


class Bundle(unittest.TestCase):
    def setUp(self):
        self.mod = load(DIAG, 'tc_diag')

    def test_the_storage_mode_says_whether_the_disks_are_seen(self):
        lines = '\n'.join(self.mod.storage_mode([
            ('0000:00:0e.0', '8086', '9a0b', '010400', 'vmd'),
            ('0000:00:0e.1', '8086', 'a77f', '010400', ''),
            ('0000:00:17.0', '8086', '282a', '010400', 'ahci'),
            ('0000:00:17.1', '8086', 'a352', '010601', 'ahci'),
            ('0000:01:00.0', '144d', 'a808', '010802', 'nvme'),
            ('0000:02:00.0', '10de', '1234', '030000', 'nouveau')]))
        self.assertIn('Intel VMD (RST with VMD): the vmd driver holds it', lines)
        self.assertIn('Intel VMD (RST with VMD) WITHOUT A DRIVER', lines)
        self.assertIn('NVMe disks remapped behind it are hidden', lines)
        self.assertIn('AHCI (SATA): seen', lines)
        self.assertIn('NVMe, direct: seen', lines)
        self.assertNotIn('10de', lines, 'only disk controllers')

    def test_the_windows_files_are_read_whatever_their_case_and_encoding(self):
        with tempfile.TemporaryDirectory() as c:
            state = Path(c, 'ProgramData', 'ThinClient')
            state.mkdir(parents=True)
            (state / 'install.json').write_bytes('{"stage": "done"}'.encode('utf-16'))
            (state / 'install-log.txt').write_text('storage: RAID\n', encoding='utf-8-sig')
            text = self.mod.read_windows(c)
            self.assertIn('"stage": "done"', text)
            self.assertIn('storage: RAID', text)
            self.assertNotIn('install-errors.log ---', text)
        with tempfile.TemporaryDirectory() as c:
            self.assertIn('never ran here', self.mod.read_windows(c))

    def test_a_partitions_disk_is_found_in_lsblks_flat_list(self):
        flat = {'blockdevices': [
            {'path': '/dev/sda', 'pkname': None, 'type': 'disk', 'tran': 'sata', 'rm': False},
            {'path': '/dev/sda1', 'pkname': '/dev/sda', 'type': 'part', 'tran': None, 'rm': False, 'fstype': 'vfat'},
            {'path': '/dev/sdb', 'pkname': None, 'type': 'disk', 'tran': 'usb', 'rm': False},
            {'path': '/dev/sdb1', 'pkname': '/dev/sdb', 'type': 'part', 'tran': None, 'rm': False, 'fstype': 'vfat'}]}
        with mock.patch.object(self.mod, 'run', return_value=json.dumps(flat)):
            parts = {p['path']: p['_disk'].get('tran') for p in self.mod.blockdevs()}
        self.assertEqual(parts, {'/dev/sda1': 'sata', '/dev/sdb1': 'usb'})

    def test_windows_partitions_are_mounted_read_only_and_never_the_stick(self):
        parts = [{'path': '/dev/nvme0n1p1', 'parttype': self.mod.ESP_TYPE, 'fstype': 'vfat', '_disk': {'tran': 'nvme'}},
                 {'path': '/dev/nvme0n1p3', 'parttype': 'ebd0a0a2-b9e5-4433-87c0-68b6b72699c7', 'fstype': 'ntfs',
                  'label': 'Windows', '_disk': {'tran': 'nvme'}},
                 {'path': '/dev/nvme0n1p4', 'fstype': 'BitLocker', '_disk': {'tran': 'nvme'}},
                 {'path': '/dev/sda5', 'fstype': 'ntfs', '_disk': {'tran': 'usb', 'rm': True}}]
        mounts = []

        def fake_run(command, **kw):
            mounts.append(command)
            return subprocess.CompletedProcess(command, 0, '', '')
        with mock.patch.object(self.mod, 'blockdevs', return_value=parts), \
                mock.patch.object(self.mod.subprocess, 'run', side_effect=fake_run), \
                mock.patch.object(self.mod, 'read_windows', return_value='WINDOWS FILES'), \
                mock.patch.object(self.mod, 'read_esp', return_value='ESP FILES'):
            text = self.mod.section_windows()
        mount_lines = [m for m in mounts if m[0] == 'mount']
        self.assertEqual([m[-2] for m in mount_lines], ['/dev/nvme0n1p1', '/dev/nvme0n1p3'])
        self.assertTrue(all(m[m.index('-o') + 1].startswith('ro,') for m in mount_lines))
        self.assertEqual(len([m for m in mounts if m[0] == 'umount']), 2, 'unmounted at once')
        self.assertIn('WINDOWS FILES', text)
        self.assertIn('BitLocker: not readable', text)
        self.assertNotIn('sda5', text)


    def test_the_hardware_section_names_the_model_and_firmware_never_a_serial(self):
        with tempfile.TemporaryDirectory() as root:
            dmi = Path(root, 'class/dmi/id')
            dmi.mkdir(parents=True)
            for name, value in (('sys_vendor', 'LENOVO'), ('product_name', '82XX'), ('product_version', 'IdeaPad 5'),
                                ('bios_version', 'LZCN30WW'), ('bios_date', '05/06/2025'), ('product_serial', 'PF4SECRET'),
                                ('board_serial', 'BOARDSECRET'), ('product_uuid', '4c4c4544-0042-3510-8051-b4c04f4d3132')):
                (dmi / name).write_text(value + '\n', encoding='utf-8')
            self.mod.SYS = root
            dmidecode = 'System Information\n\tManufacturer: LENOVO\n\tSerial Number: PF4SECRET\n\tUUID: 4c4c4544\n'
            with mock.patch.object(self.mod, 'run', side_effect=lambda c, t=60: dmidecode if c[0] == 'dmidecode' else 'A'):
                text = self.mod.section_hardware()
        for want in ('sys_vendor: LENOVO', 'product_name: 82XX', 'product_version: IdeaPad 5',
                     'bios_version: LZCN30WW', 'bios_date: 05/06/2025', 'start: BIOS', 'TPM: none seen',
                     'Manufacturer: LENOVO'):
            self.assertIn(want, text)
        for secret in ('PF4SECRET', 'BOARDSECRET', '4c4c4544'):
            self.assertNotIn(secret, text)

    def test_only_the_storage_controllers_of_lspci(self):
        lspci = ('00:02.0 VGA compatible controller [0300]: Intel x [8086:9a49]\n\tKernel driver in use: i915\n'
                 '00:0e.0 RAID bus controller [0104]: Intel Volume Management Device NVMe RAID Controller [8086:9a0b]\n'
                 '\tKernel driver in use: vmd\n')
        with mock.patch.object(self.mod, 'run', side_effect=lambda c, t=60: lspci if c[0] == 'lspci' else ''), \
                mock.patch.object(self.mod, 'pci_devices', return_value=[]):
            text = self.mod.section_storage()
        self.assertIn('[8086:9a0b]', text)
        self.assertIn('Kernel driver in use: vmd', text)
        self.assertNotIn('i915', text)

    def test_the_whole_bundle_runs_every_section_with_its_title(self):
        """23 December 2026, v1.13 and v1.14: tc-diag without sections stopped at "usb" (KeyError: no title)."""
        fake = {name: (lambda n=name: f'BODY-{n}') for name in self.mod.SECTIONS}
        patches = [mock.patch.object(self.mod, f'section_{name}', fake[name]) for name in self.mod.SECTIONS
                   if name != 'journal']
        patches.append(mock.patch.object(self.mod, 'section_journal', lambda lines: 'BODY-journal'))
        patches.append(mock.patch.object(self.mod, 'node_name', return_value='tc-test'))
        for p in patches:
            p.start()
        try:
            text = self.mod.collect(list(self.mod.SECTIONS)).decode('utf-8')
        finally:
            for p in patches:
                p.stop()
        for name in self.mod.SECTIONS:
            self.assertIn(f'BODY-{name}', text)
        self.assertIn('===== USB devices and the USB block =====', text)
        self.assertIn('===== sound and camera devices =====', text)
        self.assertNotIn('===== usb =====', text, 'every section has a written title')
        with mock.patch.object(self.mod, 'private_mounts', return_value=None), \
                mock.patch.object(self.mod, 'collect', return_value=b'ALL') as collect, \
                mock.patch.object(self.mod.sys, 'stdout') as out:
            self.assertEqual(self.mod.main(['tc-diag']), 0)
        self.assertEqual(collect.call_args[0][0], list(self.mod.SECTIONS))
        out.write.assert_called_once_with('ALL')

    @unittest.skipIf(os.name == 'nt', 'sysfs names hold colons: Linux only (CI)')
    def test_the_media_section_names_each_device_and_its_driver(self):
        with tempfile.TemporaryDirectory() as root:
            card = Path(root, 'bus/pci/devices/0000:00:1f.3')
            card.mkdir(parents=True)
            for name, value in (('class', '0x040300'), ('vendor', '0x8086'), ('device', '0x51c8')):
                (card / name).write_text(value + '\n', encoding='utf-8')
            self.mod.SYS = root
            with mock.patch.object(self.mod, 'run', return_value='kernel: sof firmware missing'):
                text = self.mod.section_media()
        self.assertIn('pci 0000:00:1f.3 8086:51c8: sound, driver (none)', text)
        self.assertIn('1 WITHOUT A DRIVER', text)
        self.assertIn('kernel: sof firmware missing', text)

    def test_unknown_sections_are_refused(self):
        self.assertEqual(self.mod.main(['tc-diag', 'shell']), 2)


if __name__ == '__main__':
    unittest.main()
