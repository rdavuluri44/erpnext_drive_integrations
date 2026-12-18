"""The build VM's own system image (P279): the signed list of its files (shape, check against a build), the lock of
what it is built from (https addresses, sizes, SHA-256, the Android SDK left out), the VM's files (SSH by key for the
build user only, the data disk made on the first start, the admins' keys and the name from fw_cfg, the first join to
the private network without ever showing the key), the Android SDK installer and the build scripts. The image's own
scripts are imported for real; the VM is faked with folders. Written with AI assistance (Claude Code)."""
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BUILDVM = ROOT / 'integrations' / 'thinclient' / 'buildvm'
RFS = BUILDVM / 'rootfs'
sys.path.insert(0, str(BUILDVM))
sys.dont_write_bytecode = True
import builder_manifest  # noqa: E402
import fetch_pinned  # noqa: E402

KEY = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGnBxkKyb1vQ4vVLC8Uqf3HGt7dVyV9k6bYb5JZYvF2k admin@builder'
JOIN_KEY = 'hskey-auth-TESTONLYnotarealkey0123456789'
PRIVATE_HEAD = '-----BEGIN ' + 'OPENSSH PRIVATE ' + 'KEY-----'   # built here: the repository check refuses it
SHA = re.compile(r'^[0-9a-f]{64}$')


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def text(rel):
    return (RFS / rel).read_text(encoding='utf-8')


class Scripts(unittest.TestCase):
    def test_every_shell_script_parses(self):
        """bash -n (sh -n for /bin/sh scripts) on every script of the build VM's image: a quote left open in a message
        stopped the first real build (18 December 2026)."""
        import shutil
        shells = {'bash': shutil.which('bash'), 'sh': shutil.which('sh')}
        if not shells['bash']:
            self.skipTest('no bash here')
        found = 0
        for path in sorted(BUILDVM.rglob('*')):
            if not path.is_file():
                continue
            head = path.read_bytes()[:40]
            for shell in ('bash', 'sh'):
                if head.startswith(f'#!/bin/{shell}'.encode()) or head.startswith(f'#!/usr/bin/env {shell}'.encode()):
                    found += 1
                    done = subprocess.run([shells[shell] or shells['bash'], '-n', str(path)], capture_output=True,
                                          text=True)
                    self.assertEqual(done.returncode, 0, f'{path.name}: {done.stderr.strip()}')
        self.assertGreater(found, 3)

    def test_our_files_never_carry_the_source_modes(self):
        """cp -a put a tarball's group-writable folder modes on /etc/ssh, and sshd refused every key (18 December 2026)."""
        text = (BUILDVM / 'customize_builder.sh').read_text(encoding='utf-8')
        self.assertNotIn('cp -a "$here/rootfs', text)
        self.assertIn('--no-preserve=mode,ownership', text)
        self.assertIn('chmod 755 "$root/etc" "$root/etc/ssh"', text)


class Manifest(unittest.TestCase):
    def build(self, folder, version='20261218-abc1234'):
        base = Path(folder) / version
        base.mkdir(parents=True)
        for name, blob in (('vmlinuz', b'kernel'), ('initrd.img', b'initrd'), ('system.qcow2', b'QFI\xfb' + b'0' * 64)):
            (base / name).write_bytes(blob)
        return version

    def test_list_names_the_three_files_with_size_and_sha256(self):
        with tempfile.TemporaryDirectory() as folder:
            version = self.build(folder)
            out = builder_manifest.manifest(folder, version)
            self.assertEqual(out['version'], version)
            self.assertEqual(set(out['files']), {'vmlinuz', 'initrd.img', 'system.qcow2'})
            self.assertEqual(out['files']['vmlinuz']['size'], 6)
            for entry in out['files'].values():
                self.assertRegex(entry['sha256'], SHA)

    def test_bad_version_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            self.build(folder, 'v1')
            with self.assertRaises(ValueError):
                builder_manifest.manifest(folder, '../v1')

    def test_main_writes_list_and_check_matches(self):
        with tempfile.TemporaryDirectory() as folder:
            version = self.build(folder)
            self.assertEqual(builder_manifest.main(['--out', folder, '--version', version]), 0)
            listed = json.loads((Path(folder) / 'latest.json').read_text(encoding='utf-8'))
            self.assertEqual(listed['version'], version)
            self.assertEqual(builder_manifest.main(['--out', folder, '--version', version, '--check', folder]), 0)

    def test_check_finds_a_changed_file_and_a_wrong_version(self):
        with tempfile.TemporaryDirectory() as folder:
            version = self.build(folder)
            listed = builder_manifest.manifest(folder, version)
            (Path(folder) / version / 'system.qcow2').write_bytes(b'other')
            problems = builder_manifest.differences(listed, folder, version)
            self.assertEqual(problems, ['system.qcow2 is not the file the list names'])
            self.assertTrue(builder_manifest.differences(listed, folder, 'other'))

    def test_check_refuses_a_list_with_other_files(self):
        with tempfile.TemporaryDirectory() as folder:
            version = self.build(folder)
            listed = builder_manifest.manifest(folder, version)
            listed['files']['extra'] = {'size': 1, 'sha256': '0' * 64}
            self.assertTrue(builder_manifest.differences(listed, folder, version))


class Lock(unittest.TestCase):
    def setUp(self):
        self.lock = json.loads((BUILDVM / 'builder-lock.json').read_text(encoding='utf-8'))

    def test_every_download_is_pinned_over_https(self):
        for key, item in self.lock['downloads'].items():
            with self.subTest(key=key):
                self.assertTrue(item['url'].startswith('https://'))
                self.assertIsInstance(item['size'], int)
                self.assertGreater(item['size'], 0)
                self.assertRegex(item['sha256'], SHA)
                self.assertTrue(item['licence'])
                self.assertTrue(item['dest'].startswith('/'))
                self.assertEqual(fetch_pinned.entry(self.lock, key), item)

    def test_both_jdks_gradle_and_the_network_client(self):
        self.assertEqual(set(self.lock['downloads']), {'jdk17', 'jdk21', 'gradle', 'tailscale'})
        self.assertIn('17.', self.lock['downloads']['jdk17']['name'])
        self.assertIn('21.', self.lock['downloads']['jdk21']['name'])
        version = re.search(r'gradle-(\d+)\.(\d+)\.(\d+)-bin', self.lock['downloads']['gradle']['url']).groups()
        self.assertGreaterEqual(tuple(map(int, version)), (9, 9, 4))   # 9.9.2 and 9.9.3 have GHSA-586q-8676-p43g

    def test_network_client_is_the_thin_clients_own_pin(self):
        sys.path.insert(0, str(ROOT / 'integrations' / 'thinclient'))
        import thinclient as tc
        item = self.lock['downloads']['tailscale']
        self.assertEqual(item['sha256'], tc.TAILSCALE['sha256'])
        self.assertIn(f"tailscale_{tc.TAILSCALE['version']}_amd64.tgz", item['url'])

    def test_debian_snapshot_and_no_sudo(self):
        self.assertRegex(self.lock['debian']['snapshot'], r'^\d{8}T\d{6}Z$')
        self.assertTrue(self.lock['debian']['mirror_base'].startswith('https://'))
        self.assertNotIn('sudo', self.lock['packages'])
        for name in ('openssh-server', 'git', 'podman', 'uidmap', 'passt', 'systemd-resolved', 'e2fsprogs'):
            self.assertIn(name, self.lock['packages'])

    def test_android_sdk_is_fetched_inside_never_built_in(self):
        android = self.lock['android']
        self.assertTrue(android['cmdline_tools']['url'].startswith('https://dl.google.com/'))
        self.assertRegex(android['cmdline_tools']['sha256'], SHA)
        self.assertIn('platforms;android-37.0', android['packages'])
        self.assertNotIn('android', self.lock['downloads'])
        self.assertNotIn('cmdline', (BUILDVM / 'customize_builder.sh').read_text(encoding='utf-8').replace(
            'cmdline_tools', ''))

    def test_entry_refuses_plain_http_and_missing_sha(self):
        bad = {'downloads': {'x': {'url': 'http://example.org/x', 'size': 1, 'sha256': '0' * 64}}}
        with self.assertRaises(ValueError):
            fetch_pinned.entry(bad, 'x')
        bad['downloads']['x'].update(url='https://example.org/x', sha256='abc')
        with self.assertRaises(ValueError):
            fetch_pinned.entry(bad, 'x')
        with self.assertRaises(ValueError):
            fetch_pinned.entry(bad, 'missing')

    def test_matches_checks_size_and_sha256(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'f')
            Path(path).write_bytes(b'abc')
            good = 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'
            self.assertTrue(fetch_pinned.matches(path, 3, good))
            self.assertFalse(fetch_pinned.matches(path, 4, good))
            self.assertFalse(fetch_pinned.matches(path, 3, '0' * 64))


class VmFiles(unittest.TestCase):
    def test_sshd_keys_only_build_user_only(self):
        conf = text('etc/ssh/sshd_config.d/builder.conf')
        for line in ('PasswordAuthentication no', 'KbdInteractiveAuthentication no', 'PermitRootLogin no',
                     'AllowUsers build', 'AuthorizedKeysFile /etc/ssh/authorized_keys/%u',
                     'HostKey /data/ssh/ssh_host_ed25519_key', 'X11Forwarding no', 'PermitTunnel no'):
            self.assertIn(line + '\n', conf)

    def test_fstab_makes_and_mounts_the_data_disk(self):
        fstab = [line.split() for line in text('etc/fstab').splitlines() if line and not line.startswith('#')]
        data = [f for f in fstab if f[1] == '/data'][0]
        self.assertEqual(data[0], '/dev/vdb')
        self.assertIn('x-systemd.makefs', data[3])
        self.assertIn('x-systemd.growfs', data[3])
        self.assertIn('nosuid', data[3])
        self.assertEqual([f for f in fstab if f[1] == '/'][0][0], '/dev/vda')

    def test_data_folders_kept_across_updates(self):
        script = text('usr/local/sbin/builder-data')
        for path in ('/data/home/build', '/data/ssh', '/data/tailscale', '/data/android-sdk'):
            self.assertIn(path, script)
        self.assertIn('bind /data/home/build /home/build', script)
        self.assertIn('bind /data/tailscale /var/lib/tailscale', script)

    def test_ssh_waits_for_data_and_keys(self):
        dropin = text('etc/systemd/system/ssh.service.d/builder.conf')
        self.assertIn('Requires=builder-data.service builder-keys.service', dropin)
        self.assertIn('After=builder-data.service builder-keys.service', dropin)

    def test_fw_cfg_module_and_environment(self):
        self.assertEqual(text('etc/modules-load.d/builder.conf').strip(), 'qemu_fw_cfg')
        env = text('etc/environment')
        self.assertIn('JAVA_HOME=/opt/jdk-17', env)
        self.assertIn('ANDROID_HOME=/data/android-sdk', env)
        props = text('opt/gradle-props/gradle.properties')
        self.assertIn('org.gradle.java.installations.paths=/opt/jdk-17,/opt/jdk-21', props)
        self.assertIn('auto-download=false', props)


class Keys(unittest.TestCase):
    def setUp(self):
        self.mod = load_script('builder_keys', RFS / 'usr/local/sbin/builder-keys')

    def test_only_plain_key_lines_each_once(self):
        got = self.mod.keys('\n'.join([KEY, KEY, 'from="1.2.3.4" ' + KEY, PRIVATE_HEAD, 'garbage', '']))
        self.assertEqual(got, [KEY])

    def test_at_most_ten(self):
        many = [f'ssh-ed25519 {"A" * 60}{i:02d} k{i}' for i in range(15)]
        self.assertEqual(len(self.mod.keys('\n'.join(many))), 10)

    def test_written_root_owned_outside_home(self):
        with tempfile.TemporaryDirectory() as folder:
            fw = Path(folder) / 'fw'
            (fw / 'authorized_keys').mkdir(parents=True)
            (fw / 'authorized_keys' / 'raw').write_text(KEY + '\n', encoding='utf-8')
            keys_dir = Path(folder) / 'keys'
            with mock.patch.object(self.mod, 'FW_CFG', str(fw)), mock.patch.object(self.mod, 'KEYS_DIR',
                                                                                   str(keys_dir)):
                self.assertEqual(self.mod.main(), 0)
            self.assertEqual((keys_dir / 'build').read_text(encoding='utf-8'), KEY + '\n')

    def test_no_keys_means_nobody(self):
        with tempfile.TemporaryDirectory() as folder:
            keys_dir = Path(folder) / 'keys'
            with mock.patch.object(self.mod, 'FW_CFG', str(Path(folder) / 'none')), \
                    mock.patch.object(self.mod, 'KEYS_DIR', str(keys_dir)):
                self.mod.main()
            self.assertEqual((keys_dir / 'build').read_text(encoding='utf-8'), '')


class Join(unittest.TestCase):
    def setUp(self):
        self.mod = load_script('builder_join', RFS / 'usr/local/sbin/builder-join')

    def test_parse_takes_https_server_and_plain_key_only(self):
        good = json.dumps({'login_server': 'https://hs.example.org/', 'key': JOIN_KEY})
        self.assertEqual(self.mod.parse(good), ('https://hs.example.org', JOIN_KEY))
        for bad in ({'login_server': 'http://hs.example.org', 'key': JOIN_KEY},
                    {'login_server': 'https://hs.example.org', 'key': 'a b'},
                    {'login_server': 'https://hs.example.org/x?y', 'key': JOIN_KEY}, ['x'], 'x'):
            self.assertIsNone(self.mod.parse(json.dumps(bad)))
        self.assertIsNone(self.mod.parse('not json'))

    def test_key_goes_by_file_never_on_the_command_line(self):
        command = self.mod.command('https://hs.example.org', '/run/x/join.1', 'builder-1a2b3c')
        self.assertIn('--auth-key=file:/run/x/join.1', command)
        self.assertIn('--hostname=builder-1a2b3c', command)
        self.assertIn('--ssh=false', command)
        self.assertIn('--accept-routes=false', command)
        self.assertNotIn(JOIN_KEY, ' '.join(command))

    def test_already_a_node_does_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / 'tailscaled.state'
            state.write_text('{}', encoding='utf-8')
            with mock.patch.object(self.mod, 'STATE', str(state)), \
                    mock.patch.object(self.mod.subprocess, 'run') as run:
                self.assertEqual(self.mod.main(), 0)
            run.assert_not_called()

    def test_join_never_prints_the_key_and_removes_its_file(self):
        with tempfile.TemporaryDirectory() as folder:
            fw = Path(folder) / 'fw'
            (fw / 'join').mkdir(parents=True)
            (fw / 'join' / 'raw').write_text(json.dumps({'login_server': 'https://hs.example.org',
                                                          'key': JOIN_KEY}), encoding='utf-8')
            runtime = Path(folder) / 'run'
            runtime.mkdir()
            seen = {}

            def fake_run(command, **kw):
                key_file = [a for a in command if a.startswith('--auth-key=file:')][0].split(':', 1)[1]
                seen['key'] = Path(key_file).read_text(encoding='ascii')
                seen['mode'] = os.stat(key_file).st_mode & 0o777
                seen['kw'] = kw
                return subprocess.CompletedProcess(command, 0)

            out = []
            with mock.patch.object(self.mod, 'FW_CFG', str(fw)), \
                    mock.patch.object(self.mod, 'STATE', str(Path(folder) / 'none')), \
                    mock.patch.object(self.mod.subprocess, 'run', side_effect=fake_run), \
                    mock.patch.dict(os.environ, {'RUNTIME_DIRECTORY': str(runtime)}), \
                    mock.patch('builtins.open', side_effect=self._open_hostname()), \
                    mock.patch('builtins.print', side_effect=lambda *a, **k: out.append(' '.join(map(str, a)))):
                self.assertEqual(self.mod.main(), 0)
            self.assertEqual(seen['key'], JOIN_KEY)
            if os.name == 'posix':
                self.assertEqual(seen['mode'], 0o600)
            self.assertEqual(seen['kw']['stdout'], subprocess.DEVNULL)
            self.assertEqual(seen['kw']['stderr'], subprocess.DEVNULL)
            self.assertEqual(list(runtime.iterdir()), [])
            self.assertNotIn(JOIN_KEY, '\n'.join(out))
            self.assertIn('joined the private network as builder-1a2b3c', '\n'.join(out))

    def test_script_never_prints_the_key_variable(self):
        source = (RFS / 'usr/local/sbin/builder-join').read_text(encoding='utf-8')
        for line in source.splitlines():
            if 'print(' in line:
                self.assertNotRegex(line, r'\{key\b|\bkey\)')

    @staticmethod
    def _open_hostname():
        real = open

        def opener(path, *a, **k):
            if path == '/etc/hostname':
                from io import StringIO
                return StringIO('builder-1a2b3c\n')
            return real(path, *a, **k)
        return opener


class AndroidSdk(unittest.TestCase):
    def test_refuses_root_and_unknown_arguments(self):
        mod = load_script('builder_android_sdk', RFS / 'usr/local/bin/builder-android-sdk')
        self.assertEqual(mod.main(['x', '--yes']), 2)
        if hasattr(os, 'geteuid'):
            with mock.patch.object(mod.os, 'geteuid', return_value=0):
                self.assertEqual(mod.main(['x']), 2)

    def test_licences_accepted_only_when_asked(self):
        source = (RFS / 'usr/local/bin/builder-android-sdk').read_text(encoding='utf-8')
        self.assertIn("input=('y\\n' * 50) if accept else None", source)
        self.assertIn("'--accept-licences' in argv[1:]", source)
        self.assertIn("item['sha256']", source)


class BuildScripts(unittest.TestCase):
    def test_build_uses_the_thin_clients_pinned_container(self):
        script = (BUILDVM / 'build_builder.sh').read_text(encoding='utf-8')
        self.assertIn('build_in_container.sh', script)
        self.assertIn('--privileged', script)
        pin = (BUILDVM.parent / 'build_in_container.sh').read_text(encoding='utf-8')
        self.assertRegex(pin, r"(?m)^IMAGE='[^']+@sha256:[0-9a-f]{64}'$")

    def test_inside_makes_ext4_without_loop_devices_and_compressed_qcow2(self):
        script = (BUILDVM / 'build_builder_inside.sh').read_text(encoding='utf-8')
        self.assertIn('mkfs.ext4 -q -L builder-system -m 0 -E root_owner=0:0 -d', script)
        self.assertIn('qemu-img convert -c -O qcow2', script)
        self.assertNotIn('losetup', script)
        self.assertNotIn('eval(', script)

    def test_customize_removes_host_keys_and_refuses_sudo(self):
        script = (BUILDVM / 'customize_builder.sh').read_text(encoding='utf-8')
        self.assertIn("-name 'ssh_host_*' -delete", script)
        self.assertIn(': > "$root/etc/machine-id"', script)
        self.assertIn('sudo must not be in the build VM', script)
        self.assertIn('passwd -l build', script)
        self.assertIn('qemu_fw_cfg', script)
        for unit in ('builder-data', 'builder-keys', 'tailscaled', 'builder-join', 'ssh'):
            self.assertIn(unit, script)

    def test_hello_project_uses_jdk17_toolchain(self):
        build = (BUILDVM / 'test/hello/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn('JavaLanguageVersion.of(17)', build)
        self.assertTrue((BUILDVM / 'test/hello/src/main/java/hello/Hello.java').is_file())


if __name__ == '__main__':
    unittest.main()
