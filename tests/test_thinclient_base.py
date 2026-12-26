"""P303: the thin client's cached Debian base (tcbase.py, build.sh's base / assemble / pack, the two stages).

Written with AI assistance (Claude Code).
"""
import importlib.util
import json
import os
import re
import shlex
import tempfile
import time
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / 'integrations' / 'thinclient'
_spec = importlib.util.spec_from_file_location('tcbase', MODULE / 'tcbase.py')
tcbase = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tcbase)

ENV = {
    'TC_VERSION': '20261219-abc1234',
    'TC_SUITE': 'trixie',
    'TC_SOURCES': ('deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20261216T000000Z trixie main\n'
                   'deb [check-valid-until=no] http://snapshot.debian.org/archive/debian-security/20261216T000000Z '
                   'trixie-security main'),
    'TC_PACKAGES': 'linux-image-amd64,live-boot,chromium',
    'TC_DROP_MODULE_DIRS': 'kernel/sound kernel/drivers/net/wireless',
    'TC_DROP_WIFI_FIRMWARE': 'yes',
    'TC_LANGUAGE': 'en-GB',
    'TC_TAILSCALE_URL': 'https://example.invalid/tailscale_1.0_amd64.tgz',
    'TC_TAILSCALE_SHA256': 'a' * 64,
    'TC_OWN_DEBS': 'c' * 64 + '  packages/x/libx_1.0-0ours1_amd64.deb\n' + 'd' * 64 + '  packages/x/liby_1.0-0ours1_amd64.deb',
    'TC_OWN_DEBS_VERSIONS': 'x=1.0-0ours1',
    'TC_TIMEZONE': 'Asia/Kolkata',
    'TC_UPDATE_KEYRING_B64': 'cHVibGlj',
}


def write_env(folder, env=ENV):
    path = Path(folder) / 'build.env'
    path.write_text(''.join(f'{k}={shlex.quote(v)}\n' for k, v in env.items()), encoding='utf-8')
    return path


class KeyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.script = self.dir / 'customize-base.sh'
        self.script.write_text('echo base\n')

    def tearDown(self):
        self.tmp.cleanup()

    def key(self, env=ENV, builder='img@sha256:1', mirror='m', epoch=1):
        return tcbase.key_of(tcbase.key_document(dict(env), self.script, builder, mirror, epoch))

    def test_reads_build_env_with_a_value_over_several_lines(self):
        got = tcbase.read_env(write_env(self.dir))
        self.assertEqual(got['TC_SOURCES'], ENV['TC_SOURCES'])
        self.assertEqual(got['TC_PACKAGES'], ENV['TC_PACKAGES'])

    def test_same_inputs_same_key(self):
        self.assertEqual(self.key(), self.key())

    def test_every_keyed_input_changes_the_key(self):
        base = self.key()
        for name, value in [('TC_SUITE', 'forky'), ('TC_PACKAGES', 'chromium,live-boot,linux-image-amd64'),
                            ('TC_SOURCES', ENV['TC_SOURCES'].replace('20261216', '20261217')),
                            ('TC_DROP_MODULE_DIRS', 'kernel/sound'), ('TC_DROP_WIFI_FIRMWARE', 'no'),
                            ('TC_LANGUAGE', 'hi'), ('TC_TAILSCALE_URL', 'https://example.invalid/x.tgz'),
                            ('TC_TAILSCALE_SHA256', 'b' * 64),
                            ('TC_OWN_DEBS', ENV['TC_OWN_DEBS'].replace('c' * 64, 'e' * 64)),
                            ('TC_OWN_DEBS_VERSIONS', 'x=1.0-0ours2')]:
            env = dict(ENV, **{name: value})
            self.assertNotEqual(self.key(env), base, name)
        self.assertNotEqual(self.key(builder='img@sha256:2'), base)
        self.assertNotEqual(self.key(mirror='other'), base)
        self.script.write_text('echo base changed\n')
        self.assertNotEqual(self.key(), base)

    def test_stage_two_values_do_not_change_the_key(self):
        base = self.key()
        for name, value in [('TC_VERSION', 'other'), ('TC_TIMEZONE', 'UTC'), ('TC_UPDATE_KEYRING_B64', 'b3RoZXI=')]:
            self.assertEqual(self.key(dict(ENV, **{name: value})), base, name)
        # the build's own time does not matter while the sources name a snapshot
        self.assertEqual(self.key(epoch=999), base)

    def test_base_time_is_the_snapshot_time(self):
        doc = tcbase.key_document(ENV, self.script, 'b', 'm', 5)
        self.assertEqual(doc['base_epoch'], 1797379200)   # 2026-12-16T00:00:00Z
        no_snapshot = dict(ENV, TC_SOURCES='deb http://deb.debian.org/debian trixie main')
        self.assertEqual(tcbase.key_document(no_snapshot, self.script, 'b', 'm', 5)['base_epoch'], 5)

    def test_base_env_holds_only_the_keyed_values(self):
        out = self.dir / 'key.json'
        base_env = self.dir / 'base.env'
        tcbase.main(['key', '--env', str(write_env(self.dir)), '--base-script', str(self.script),
                     '--out', str(out), '--base-env', str(base_env)])
        got = tcbase.read_env(base_env)
        self.assertEqual(sorted(got), sorted(tcbase.BASE_ENV_KEYS))
        self.assertNotIn('KEYRING', base_env.read_text())
        self.assertEqual(json.loads(out.read_text())['key'], tcbase.key_of(json.loads(out.read_text())['document']))


class ManifestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'root'
        (self.root / 'etc').mkdir(parents=True)
        (self.root / 'etc' / 'a').write_text('one')
        os.symlink('a', self.root / 'etc' / 'b')

    def tearDown(self):
        self.tmp.cleanup()

    def test_times_are_left_out(self):
        before = tcbase.manifest_hash(tcbase.manifest_lines(self.root))
        os.utime(self.root / 'etc' / 'a', (1, 1))
        self.assertEqual(tcbase.manifest_hash(tcbase.manifest_lines(self.root)), before)

    def test_content_mode_and_link_are_in(self):
        before = tcbase.manifest_lines(self.root)
        (self.root / 'etc' / 'a').write_text('two')
        changed = tcbase.compare(before, tcbase.manifest_lines(self.root))
        self.assertEqual(changed['changed'], [{'path': 'etc/a', 'fields': ['content']}])
        os.chmod(self.root / 'etc' / 'a', 0o600)
        (self.root / 'etc' / 'b').unlink()
        os.symlink('c', self.root / 'etc' / 'b')
        fields = {c['path']: c['fields'] for c in tcbase.compare(before, tcbase.manifest_lines(self.root))['changed']}
        self.assertIn('mode', fields['etc/a'])
        self.assertEqual(fields['etc/b'], ['content'])

    def test_compare_reports_added_removed_and_ignored(self):
        before = tcbase.manifest_lines(self.root)
        (self.root / 'etc' / 'new').write_text('x')
        (self.root / 'etc' / 'a').unlink()
        (self.root / 'etc' / 'shadow').write_text('x')
        got = tcbase.compare(before, tcbase.manifest_lines(self.root), ignore=[r'^etc/shadow$'])
        self.assertEqual(got['only_a'], ['etc/a'])
        self.assertEqual(got['only_b'], ['etc/new'])
        self.assertEqual(got['ignored'], ['etc/shadow'])

    def test_exclude_top_folders(self):
        (self.root / 'proc').mkdir()
        (self.root / 'proc' / 'x').write_text('x')
        paths = [line.split('\t')[0] for line in tcbase.manifest_lines(self.root, exclude=('proc',))]
        self.assertNotIn('proc/x', paths)


class CacheTest(unittest.TestCase):
    """record, verify, same-packages and prune on a fake base."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self.tmp.name) / 'cache'
        self.script = Path(self.tmp.name) / 'customize-base.sh'
        self.script.write_text('x')

    def tearDown(self):
        self.tmp.cleanup()

    def make_base(self, tag='one', built_at=None):
        env = write_env(Path(self.tmp.name), dict(ENV, TC_LANGUAGE=tag))
        key_json = Path(self.tmp.name) / f'key-{tag}.json'
        tcbase.main(['key', '--env', str(env), '--base-script', str(self.script), '--out', str(key_json)])
        key = json.loads(key_json.read_text())['key']
        base = self.cache / 'base' / key
        for p, text in [('var/lib/dpkg/status', 'Package: a\n'), ('usr/lib/modules/6.1/m.ko', 'mod'),
                        ('usr/bin/tool', 'bin')]:
            (base / 'root' / p).parent.mkdir(parents=True, exist_ok=True)
            (base / 'root' / p).write_text(text)
        tcbase.main(['record', '--base', str(base), '--key-json', str(key_json), '--seconds', '9'])
        if built_at is not None:
            rec = json.loads((base / 'base.json').read_text())
            rec['built_at'] = built_at
            (base / 'base.json').write_text(json.dumps(rec))
        return key, base

    def test_a_fresh_base_verifies(self):
        _, base = self.make_base()
        self.assertEqual(tcbase.main(['verify', '--base', str(base)]), 0)

    def test_a_changed_base_is_refused_and_marked_bad(self):
        _, base = self.make_base()
        (base / 'root' / 'usr' / 'bin' / 'tool').write_text('tampered')
        self.assertEqual(tcbase.main(['verify', '--base', str(base)]), 3)
        self.assertTrue((base / 'BAD').exists())

    def test_an_old_base_is_made_again(self):
        _, base = self.make_base(built_at=time.time() - 8 * 86400)
        self.assertEqual(tcbase.main(['verify', '--base', str(base)]), 4)
        self.assertEqual(tcbase.main(['verify', '--base', str(base), '--ignore-age']), 0)

    def test_stage_two_may_not_change_packages(self):
        _, base = self.make_base()
        work = Path(self.tmp.name) / 'work'
        import shutil
        shutil.copytree(base / 'root', work)
        (work / 'etc').mkdir()
        (work / 'etc' / 'ours').write_text('our file')
        self.assertEqual(tcbase.main(['same-packages', '--base', str(base), '--root', str(work)]), 0)
        (work / 'var' / 'lib' / 'dpkg' / 'status').write_text('Package: a\n\nPackage: b\n')
        self.assertEqual(tcbase.main(['same-packages', '--base', str(base), '--root', str(work)]), 5)
        (work / 'var' / 'lib' / 'dpkg' / 'status').write_text('Package: a\n')
        (work / 'usr' / 'lib' / 'modules' / '6.1' / 'extra.ko').write_text('x')
        self.assertEqual(tcbase.main(['same-packages', '--base', str(base), '--root', str(work)]), 5)

    def test_prune_keeps_two_bases_and_the_one_in_use(self):
        keys = [self.make_base(tag, built_at=1000 + i)[0] for i, tag in enumerate(['a', 'b', 'c', 'd'])]
        (self.cache / 'base' / 'half.tmp').mkdir()
        tcbase.main(['prune', '--cache', str(self.cache), '--keep', keys[0]])
        left = sorted(os.listdir(self.cache / 'base'))
        self.assertEqual(left, sorted([keys[0], keys[3]]))


class StagesTest(unittest.TestCase):
    """The split itself: what each stage may do and read."""

    base = (MODULE / 'customize-base.sh').read_text(encoding='utf-8')
    ours = (MODULE / 'customize.sh').read_text(encoding='utf-8')
    build = (MODULE / 'build.sh').read_text(encoding='utf-8')

    def test_stage_one_reads_only_the_keyed_values(self):
        used = set(re.findall(r'\$\{?(TC_[A-Z0-9_]+)', self.base))
        self.assertTrue(used)
        self.assertLessEqual(used, set(tcbase.BASE_ENV_KEYS))
        code = '\n'.join(line for line in self.base.splitlines() if not line.lstrip().startswith('#'))
        self.assertNotIn('render', code)
        self.assertIn('base.env', self.base)
        self.assertNotIn('build.env', self.base.split('\nset -euo')[1])

    def test_stage_two_installs_nothing(self):
        code = '\n'.join(line for line in self.ours.splitlines() if not line.lstrip().startswith('#'))
        for word in ('apt-get', 'apt ', 'dpkg -i', 'dpkg --install', 'mmdebstrap', 'tailscale.tgz', 'depmod'):
            self.assertNotIn(word, code, word)

    def test_package_only_work_moved_whole(self):
        for marker in ('hw-uefi-vars', 'qemu-bridge-helper', 'needed drivers keep every dependency', 'iwlwifi',
                       'en-GB.pak', 'TC_TAILSCALE_SHA256', 'ssh_host_', 'xwayland must not be in the image'):
            self.assertIn(marker, self.base, marker)
            self.assertNotIn(marker, self.ours, marker)
        for marker in ('useradd', 'systemctl enable', 'update-initramfs', 'update-keyring.gpg', 'render/rootfs'):
            self.assertIn(marker, self.ours, marker)
            self.assertNotIn(marker, self.base, marker)

    def test_build_uses_the_shared_options_and_checks(self):
        self.assertIn('tcbase.py" mmopts', self.build)
        self.assertNotIn('--dpkgopt', self.build)
        self.assertIn("--customize-hook=\"'$here/customize-base.sh'", self.build)
        self.assertIn('tcbase.py" verify', self.build)
        self.assertIn('tcbase.py" same-packages', self.build)
        self.assertIn('env -i', self.build)              # stage 1 gets no build.env value
        self.assertIn('mount -t tmpfs', self.build)       # and no view of our files
        self.assertIn('"$here/customize.sh" "$root" "$work"', self.build)
        for opt in ('--dpkgopt=path-exclude=/usr/share/doc/*', '--variant=minbase'):
            self.assertIn(opt, tcbase.MMDEBSTRAP_OPTIONS)

    def test_the_start_up_image_is_made_at_every_build(self):
        # The start-up image (initrd) carries our files (the image check, live-boot steps, the update keyring); it is
        # made in stage 2, after our files, never taken from the base or an earlier build.
        self.assertIn('update-initramfs', self.ours)
        self.assertLess(self.ours.index('render/rootfs'), self.ours.index('update-initramfs'))
        self.assertLess(self.ours.index('update-keyring.gpg'), self.ours.index('update-initramfs'))


class ContainerAndStickTest(unittest.TestCase):
    bic = (MODULE / 'build_in_container.sh').read_text(encoding='utf-8')
    sic = (MODULE / 'stick_in_container.sh').read_text(encoding='utf-8')
    stick = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
    tools = (MODULE / 'tctools.sh').read_text(encoding='utf-8')

    def test_cache_is_passed_and_mounted(self):
        self.assertIn('--cache) cache=$2', self.bic)
        self.assertIn('-v "$cache:/cache"', self.bic)
        self.assertIn('--rebuild-base needs --cache', self.bic)
        self.assertIn('TC_BUILDER_IMAGE="$IMAGE', self.bic)

    def test_tools_come_from_a_local_image_named_by_its_inputs(self):
        for script in (self.bic, self.sic):
            self.assertIn('tc_tools_image', script)
            self.assertNotIn('apt-get', script)
        self.assertIn('sha256sum', self.tools)
        self.assertIn('check-valid-until=no', self.tools)

    def test_bundle_only_and_sparse(self):
        self.assertIn('--bundle-only) rest+=(--bundle-only)', self.sic)
        self.assertIn('--bundle-only) bundle_only=1', self.stick)
        self.assertIn('conv=notrunc,sparse', self.stick)
        self.assertIn('--no-xz) rest+=(--no-xz)', self.sic)
        self.assertIn("[ -z \"$no_xz\" ] || xz=''", self.stick)
        self.assertLess(self.stick.index('&& xz=1'), self.stick.index("[ -z \"$no_xz\" ] || xz=''"))
        cut = self.stick.index('if [ -n "$bundle_only" ]; then\n  echo')
        self.assertLess(self.stick.index('-cf "$src/boot.tar"'), cut)
        self.assertLess(self.stick.index('stick_manifest.py" --out "$out" --version "$version" --check'), cut)
        self.assertLess(cut, self.stick.index('mkfs.vfat -F 32 -n TC_EFI'))


if __name__ == '__main__':
    unittest.main()
