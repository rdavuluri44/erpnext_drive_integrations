"""The approved browser extensions on the thin client (P306; owner, 20 December 2026: "Browser Extensions also added as
per approved list. Lets start with Bitwarden"): the kept copies' lock, the build step that checks and unpacks them, the
signed setting (its default, its range and its refusals), and what it becomes in the Desk and Web windows' flags and
policies. The image's own files are imported for real; the downloads are local files. What needs Chromium itself is
in the thin-client guide. Written with AI assistance (Claude)."""
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
LIB = MODULE / 'rootfs/usr/local/lib/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
import thinclient as tc  # noqa: E402
import tcsettings  # noqa: E402


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


ext = load('extensions_tool', MODULE / 'extensions.py')
DESK = 'https://desk.example.com/'
BITWARDEN = tcsettings.EXTENSIONS_DIR + '/bitwarden'
# Seen on Chromium (Debian trixie's package) on the build VM, 20 December 2026: the folder's identity as Chromium named
# it when it loaded the extension from this folder.
BITWARDEN_ID = 'mbdnkmclgcofbejcabcckcbidanlkgpp'


def settings(**extensions):
    return tcsettings.check({'desk_url': DESK, 'extensions': extensions} if extensions else {'desk_url': DESK})


class Lock(unittest.TestCase):
    def test_the_lock_and_the_image_name_the_same_extensions(self):
        lock = ext.load_lock()
        self.assertEqual(set(lock['extensions']), set(tcsettings.EXTENSIONS))
        ext.check(lock)

    def test_bitwarden_is_the_open_source_build_pinned_by_its_published_digest(self):
        b = ext.load_lock()['extensions']['bitwarden']
        self.assertEqual(b['licence'], 'GPL-3.0')
        # the "oss" build: Bitwarden's "bit" builds also carry code under the Bitwarden License, which is not open source
        self.assertIn('/oss-dist-chrome-', b['package']['url'])
        self.assertNotIn('/bit-', json.dumps(b))
        self.assertIn('/oss-browser-source-', b['source']['url'])
        self.assertIn(b['tag'], b['package']['url'])
        self.assertIn(b['version'], b['package']['url'])
        for f in b['licence_files']:
            self.assertIn(b['commit'], f['url'], 'the licence texts of the release commit itself')
        self.assertEqual({f['name'] for f in b['licence_files']}, {'LICENSE.txt', 'LICENSE_GPL.txt'})

    def test_a_licence_we_do_not_accept_refuses_the_lock(self):
        lock = json.loads(ext.LOCK.read_text(encoding='utf-8'))
        lock['extensions']['bitwarden']['licence'] = 'LicenseRef-Bitwarden-1.0'
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / 'lock.json'
            path.write_text(json.dumps(lock), encoding='utf-8')
            with self.assertRaises(SystemExit):
                ext.load_lock(path)


def package(files, version='1.0'):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('manifest.json', json.dumps({'manifest_version': 3, 'version': version}))
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = Path(self.tmp.name) / 'downloads'
        self.src.mkdir()

    def lock(self, pkg, licence=b'GPL text'):
        (self.src / 'pkg.zip').write_bytes(pkg)
        (self.src / 'LICENSE.txt').write_bytes(licence)
        return {'extensions': {'bitwarden': {
            'name': 'Test', 'version': '1.0', 'repository': 'https://github.com/example/clients', 'tag': 'v1.0',
            'commit': 'c' * 40, 'licence': 'GPL-3.0',
            'package': {'url': 'https://example.org/pkg.zip', 'size': len(pkg), 'sha256': hashlib.sha256(pkg).hexdigest()},
            'source': {'url': 'https://example.org/src.zip', 'sha256': '0' * 64},
            'licence_files': [{'name': 'LICENSE.txt', 'url': 'https://example.org/LICENSE.txt',
                               'sha256': hashlib.sha256(licence).hexdigest()}]}}}

    def test_a_checked_package_is_unpacked_with_its_licence_and_a_notice(self):
        lock = self.lock(package({'popup/index.html': '<p>'}))
        dest = Path(self.tmp.name) / 'out'
        ext.build(dest, lock, self.src)
        self.assertTrue((dest / 'bitwarden/manifest.json').is_file())
        self.assertTrue((dest / 'bitwarden/popup/index.html').is_file())
        self.assertEqual((dest / 'bitwarden/LICENSE.txt').read_bytes(), b'GPL text')
        self.assertIn('GPL-3.0', (dest / 'bitwarden/THINCLIENT-NOTICE.txt').read_text(encoding='utf-8'))

    def test_a_changed_package_or_licence_refuses_the_build(self):
        lock = self.lock(package({}))
        (self.src / 'pkg.zip').write_bytes(package({'x.js': 'changed'}))
        with self.assertRaises(SystemExit):
            ext.build(Path(self.tmp.name) / 'out', lock, self.src)
        lock = self.lock(package({}))
        (self.src / 'LICENSE.txt').write_bytes(b'other')
        with self.assertRaises(SystemExit):
            ext.build(Path(self.tmp.name) / 'out2', lock, self.src)

    def test_a_name_leaving_the_folder_another_version_or_an_update_address_is_refused(self):
        for pkg in (package({'../evil.js': 'x'}), package({}, version='2.0')):
            with self.assertRaises(SystemExit):
                ext.unpack(pkg, Path(self.tmp.name) / 'u', '1.0')
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as z:
            z.writestr('manifest.json', json.dumps({'version': '1.0', 'update_url': 'https://example.org/u'}))
        with self.assertRaises(SystemExit):
            ext.unpack(out.getvalue(), Path(self.tmp.name) / 'u2', '1.0')

    def test_the_build_runs_it_and_customize_checks_it(self):
        self.assertIn('extensions.py" build --dest "$work/render/rootfs/usr/share/thinclient/extensions"',
                      (MODULE / 'build.sh').read_text(encoding='utf-8'))
        self.assertIn('/usr/share/thinclient/extensions/bitwarden/manifest.json',
                      (MODULE / 'customize.sh').read_text(encoding='utf-8'))


class Setting(unittest.TestCase):
    def test_bitwarden_is_approved_by_default_and_left_out_of_the_signed_file(self):
        s = settings()
        self.assertEqual(s['extensions'], {'approved': ['bitwarden'], 'bitwarden_server': ''})
        self.assertNotIn('extensions', tc.settings_file(tc.check_profile({}), 7))   # images before P306 take it
        signed = tc.settings_file(tc.check_profile({'extensions': {'approved': []}}), 7)
        self.assertEqual(signed['extensions'], {'approved': []})

    def test_only_extensions_the_image_carries_can_be_approved(self):
        for bad in (['ublock'], ['bitwarden', 'bitwarden'], 'bitwarden', [1], ['bitwarden'] * 11):
            with self.assertRaises(tcsettings.SettingsError):
                settings(approved=bad)
        with self.assertRaises(tc.ProfileError):
            tc.check_profile({'extensions': {'approved': ['ublock']}})   # refused when signed, too
        for bad in ('http://vault.example.org', 'https://user:pw@vault.example.org', 'vault.example.org',
                    'https://vault.example.org/?x=1', 'https://vault.example.org/"'):
            with self.assertRaises(tcsettings.SettingsError):
                settings(bitwarden_server=bad)
        self.assertEqual(settings(bitwarden_server='https://vault.example.org')['extensions']['bitwarden_server'],
                         'https://vault.example.org')

    def test_a_newer_file_naming_an_unknown_extension_key_is_left_out_on_an_older_image(self):
        ignored = []
        s = tcsettings.check({'desk_url': DESK, 'extensions': {'approved': ['bitwarden'], 'later': 1}}, ignored)
        self.assertEqual(ignored, ['extensions.later'])
        self.assertEqual(s['extensions']['approved'], ['bitwarden'])


class Windows(unittest.TestCase):
    def test_the_identity_is_chromiums_for_the_folder(self):
        self.assertEqual(tcsettings.extension_id(BITWARDEN), BITWARDEN_ID)

    def test_the_desk_and_web_windows_load_it_beside_ours(self):
        kiosk = tcsettings.chromium_flags(settings())
        self.assertIn('--load-extension=' + tcsettings.CONSENT_EXTENSION_DIR + ',' + BITWARDEN, kiosk)
        self.assertEqual(len([f for f in kiosk if f.startswith('--load-extension=')]), 1)
        web = tcsettings.web_flags(settings())
        self.assertIn('--load-extension=' + tcsettings.WEB_EXTENSION_DIR + ',' + BITWARDEN, web)
        self.assertFalse(any(' ' in f for f in kiosk + web))

    def test_without_approval_the_windows_are_as_before(self):
        s = settings(approved=[])
        self.assertIn('--load-extension=' + tcsettings.CONSENT_EXTENSION_DIR, tcsettings.chromium_flags(s))
        self.assertIn('--load-extension=' + tcsettings.WEB_EXTENSION_DIR, tcsettings.web_flags(s))
        kiosk, web = tcsettings.chromium_policy(s), tcsettings.web_policy(s)
        self.assertEqual(kiosk['ExtensionInstallAllowlist'], [tcsettings.CONSENT_EXTENSION_ID])
        self.assertEqual(web['ExtensionInstallAllowlist'], [tcsettings.WEB_EXTENSION_ID])
        self.assertNotIn(BITWARDEN_ID, json.dumps([kiosk, web]))

    def test_every_other_extension_stays_blocked(self):
        for policy in (tcsettings.chromium_policy(settings()), tcsettings.web_policy(settings())):
            self.assertIs(policy['BlockExternalExtensions'], True)
            self.assertNotIn('ExtensionInstallBlocklist', policy)   # it would refuse our unpacked ones (11 December)
            self.assertIn(BITWARDEN_ID, policy['ExtensionInstallAllowlist'])
            self.assertIn('chrome-extension://' + BITWARDEN_ID, policy['URLAllowlist'])
            self.assertEqual([u for u in policy['URLAllowlist'] if u.startswith('chrome-extension://')
                              and BITWARDEN_ID not in u and tcsettings.WEB_EXTENSION_ID not in u
                              and 'mhjfbmdgcfjbbpaeojofohoefgiehjai' not in u], [])
            self.assertIn('chrome://*', policy['URLBlocklist'])        # the extensions page stays behind the filter
            self.assertIn('*', policy['URLBlocklist'])
            self.assertNotIn('3rdparty', policy)

    def test_the_company_server_is_set_in_bitwarden_only_when_given(self):
        s = settings(bitwarden_server='https://vault.example.org')
        want = {'extensions': {BITWARDEN_ID: {'environment': {'base': 'https://vault.example.org'}}}}
        self.assertEqual(tcsettings.chromium_policy(s)['3rdparty'], want)
        self.assertEqual(tcsettings.web_policy(s)['3rdparty'], want)
        off = settings(approved=[], bitwarden_server='https://vault.example.org')
        self.assertNotIn('3rdparty', tcsettings.chromium_policy(off))

    def test_the_personal_profile_is_not_touched(self):
        # The personal session keeps the ERP's own allow and block lists (P236); nothing of P306 reaches it.
        self.assertNotIn('extensions', tcsettings.personal_settings(settings()))


if __name__ == '__main__':
    unittest.main()
