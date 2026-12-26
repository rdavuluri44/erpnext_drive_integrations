"""The Universal Client's enrolment (P235; owner, 13 December 2026). A typed code with a mistake is refused before
anything is fetched; a code of another company is refused; a tampered bundle is refused; settings signed by another
company's key are refused once a device is enrolled; a device updated from a company-built system takes its company
from that system (migration) and is never asked; the image carries no company. tcenrol, thinclient-enrol,
thinclient-settings, thinclient.py and sign_settings.py are used for real; the signatures are real (gpg with throwaway
keys); only the network, mount, the vault's own step and systemctl are replaced. Written with AI assistance (Claude)."""
import base64
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import tcenrol  # noqa: E402
import tcsettings  # noqa: E402
import thinclient as tc  # noqa: E402
os.environ.setdefault('TC_WEB_NEVER', str(ROOT / 'tests/fixtures/thinclient_web_never.json'))  # P374: an image needs its never-list
import sign_settings  # noqa: E402

HAVE_GPG = bool(shutil.which('gpg') and shutil.which('gpgv')) and os.name != 'nt'
SBIN = MODULE / 'rootfs/usr/local/sbin'


def load_script(name, env):
    with mock.patch.dict(os.environ, env):
        loader = importlib.machinery.SourceFileLoader(name.replace('-', '_'), str(SBIN / name))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    return module


def make_key(home, name):
    os.makedirs(home, mode=0o700, exist_ok=True)
    env = dict(os.environ, GNUPGHOME=home)
    subprocess.run(['gpg', '--batch', '--pinentry-mode', 'loopback', '--passphrase', '', '--quick-gen-key', name,
                    'ed25519', 'sign', 'never'], env=env, check=True, capture_output=True)
    done = subprocess.run(['gpg', '--batch', '--export', name], env=env, check=True, capture_output=True)
    return done.stdout


def gpg_sign(home, name, data):
    with tempfile.NamedTemporaryFile(delete=False) as handle:
        handle.write(data)
    try:
        done = subprocess.run(['gpg', '--batch', '--yes', '--local-user', name, '--detach-sign', '--output', '-',
                               handle.name], env=dict(os.environ, GNUPGHOME=home), check=True, capture_output=True)
        return done.stdout
    finally:
        os.unlink(handle.name)


KEYRING = b'a made-up public keyring, long enough to pass the size check'


class Code(unittest.TestCase):
    def test_the_code_is_the_keyrings_fingerprint_in_six_groups(self):
        code = tcenrol.code_for(KEYRING)
        self.assertRegex(code, r'^([0-9A-HJKMNP-TV-Z]{4}-){5}[0-9A-HJKMNP-TV-Z]{4}$')
        self.assertTrue(tcenrol.code_matches(KEYRING, code))
        self.assertFalse(tcenrol.code_matches(KEYRING + b'.', code), 'another keyring, another code')
        self.assertEqual(tcenrol.code_for(KEYRING), code, 'the same keyring always gives the same code')

    def test_a_typing_mistake_is_caught_before_anything_is_fetched(self):
        code = tcenrol.code_for(KEYRING).replace('-', '')
        for i in range(len(code)):
            for other in '0123456789ABCDEFGHJKMNPQRSTVWXYZ':
                if other == code[i]:
                    continue
                typo = code[:i] + other + code[i + 1:]
                with self.assertRaises(tcenrol.EnrolError) as caught:
                    tcenrol.normalise_code(typo)
                self.assertEqual(caught.exception.code, 'code-typo', typo)

    def test_spaces_small_letters_and_look_alike_letters_are_read(self):
        code = tcenrol.code_for(KEYRING)
        typed = code.lower().replace('-', ' ').replace('0', 'o').replace('1', 'l')
        self.assertEqual(tcenrol.normalise_code(typed), code.replace('-', ''))
        for bad in ('', 'ABCD', code + 'A', code.replace(code[0], 'U', 1), None):
            with self.assertRaises(tcenrol.EnrolError, msg=bad) as caught:
                tcenrol.normalise_code(bad)
            self.assertIn(caught.exception.code, ('code-format', 'code-typo'))

    def test_the_server_address_people_type(self):
        for typed, want in (('vpn.example.com', 'vpn.example.com'), ('https://VPN.example.com/', 'vpn.example.com'),
                            ('vpn.example.com:8443', 'vpn.example.com:8443'), ('10.0.2.100', '10.0.2.100'),
                            ('vpn.example.com:443', 'vpn.example.com')):
            self.assertEqual(tcenrol.normalise_server(typed), want)
        for bad in ('', 'http://vpn.example.com', 'vpn.example.com/path', 'user@vpn.example.com', 'a b',
                    'vpn.example.com?x=1', '"vpn"', 'https://vpn.example.com:99999'):
            with self.assertRaises(tcenrol.EnrolError, msg=bad):
                tcenrol.normalise_server(bad)
        self.assertEqual(tcenrol.bundle_url('vpn.example.com'), 'https://vpn.example.com/thinclient/settings/enrol.json')

    def test_the_qr_code_holds_the_server_and_the_code(self):
        code = tcenrol.code_for(KEYRING)
        text = tcenrol.qr_text('vpn.example.com', code)
        self.assertEqual(tcenrol.parse_qr(text), ('vpn.example.com', code))
        for bad in ('https://example.com/', 'universal-client:enrol?server=vpn.example.com&code=ABCD',
                    'universal-client:other?server=x&code=y'):
            with self.assertRaises(tcenrol.EnrolError, msg=bad):
                tcenrol.parse_qr(bad)


class Bundle(unittest.TestCase):
    def test_a_bundle_is_checked_field_by_field(self):
        good = tcenrol.make_bundle('https://vpn.example.com/thinclient/settings/settings.json', KEYRING,
                                   login_server='https://vpn.example.com', update_url='https://vpn.example.com/u/',
                                   name='Example Co', logo='logo.svg', logo_sha256='0' * 64)
        self.assertEqual(tcenrol.keyring_of(good), KEYRING)
        for change in ({'format': 2}, {'extra': 1}, {'settings_url': 'ftp://x.example.com/s.json'},
                       {'settings_keyring_b64': 'not base64!'}, {'login_server': 'https://vpn.example.com/path'},
                       {'update_url': 'http://vpn.example.com/'}, {'name': '<script>'}, {'logo': 'logo.gif'},
                       {'logo_sha256': ''}, {'settings_keyring_b64': base64.b64encode(b'short').decode()}):
            with self.assertRaises(tcenrol.EnrolError, msg=change) as caught:
                tcenrol.check_bundle(dict(good, **change))
            self.assertEqual(caught.exception.code, 'bad-bundle')

    def test_the_bundle_values_stand_in_only_for_empty_settings(self):
        s = tcsettings.check({})
        tcenrol.fill_settings(s, {'login_server': 'https://vpn.example.com', 'update_url': 'https://u.example.com/'})
        self.assertEqual((s['tailnet']['login_server'], s['update_url']),
                         ('https://vpn.example.com', 'https://u.example.com/'))
        s = tcsettings.check({'tailnet': {'login_server': 'https://other.example.com'}})
        tcenrol.fill_settings(s, {'login_server': 'https://vpn.example.com'})
        self.assertEqual(s['tailnet']['login_server'], 'https://other.example.com', 'the signed settings win')

    def test_the_kiosk_may_open_the_first_start_page_and_no_page_gets_the_camera(self):
        # P235 follow-up (one code, 15 December 2026): no QR code, so the page has no camera either
        policy = tcsettings.chromium_policy(tcsettings.check({}))
        self.assertIn('http://127.0.0.1:8769', policy['URLAllowlist'])
        self.assertEqual(policy['VideoCaptureAllowedUrls'], [])

    def test_the_enrolment_page_has_its_own_port(self):
        # Found when P235 and P236 were merged into the single update (13 December 2026): the page was on 8768, the
        # Web app helper's port (P219, always running): the two raced for it, and allowing the page's origin opened
        # the helper's whole origin and the camera to it, which P236 keeps to /choose only.
        import re
        import tcweb
        text = (SBIN / 'thinclient-enrol').read_text(encoding='utf-8')
        enrol = int(re.search(r"THINCLIENT_ENROL_PORT', '(\d+)'", text).group(1))
        wifi = int(re.search(r"THINCLIENT_WIFI_PORT', '(\d+)'", (SBIN / 'thinclient-wifi').read_text(encoding='utf-8')).group(1))
        approval = int(re.search(r'APPROVAL_PORT = (\d+)', (SBIN / 'thinclient-tailnet').read_text(encoding='utf-8')).group(1))
        ports = {'enrol': enrol, 'web helper': tcweb.PORT, 'wifi': wifi, 'approval': approval}
        self.assertEqual(len(set(ports.values())), len(ports), ports)
        page = f'http://127.0.0.1:{enrol}'
        self.assertEqual(tcsettings.ENROL_PAGE, page)
        start = (MODULE / 'rootfs/usr/share/thinclient/pages/start.html').read_text(encoding='utf-8')
        self.assertIn(f"const ENROL_PAGE = '{page}/';", start)
        self.assertIn(f"return '{page}/'", (SBIN / 'thinclient-wifi').read_text(encoding='utf-8'))
        policy = tcsettings.chromium_policy(tcsettings.check({}))
        self.assertNotIn(f'http://127.0.0.1:{tcweb.PORT}', policy['URLAllowlist'])
        self.assertNotIn(f'http://127.0.0.1:{tcweb.PORT}', policy['VideoCaptureAllowedUrls'])


class Image(unittest.TestCase):
    def test_a_universal_image_carries_no_company(self):
        s = tc.check_profile({'universal': True, 'stick': True, 'update_keyring_b64': 'b3VyIGtleQ=='})
        self.assertEqual(s['brand_name'], 'Universal Client')
        with tempfile.TemporaryDirectory() as out:
            tc.render(s, out, 'test')
            root = Path(out) / 'rootfs'
            self.assertFalse((root / 'etc/thinclient/settings-source.json').exists())
            self.assertFalse((root / 'etc/thinclient/settings-keyring.gpg').exists())
            self.assertFalse(any((root / tcsettings.PAGES_DIR.lstrip('/')).glob('builtin-logo.*')))
            self.assertEqual((root / 'etc/thinclient/desk-url').read_text(), '')
            self.assertTrue(json.loads((root / 'etc/thinclient/build.json').read_text())['universal'])
            self.assertEqual(json.loads((root / 'etc/thinclient/tailnet.json').read_text())['login_server'], '')
            policy = json.loads((root / 'etc/chromium/policies/managed/thinclient.json').read_text())
            self.assertIn('*', policy['URLBlocklist'], 'the browser is locked down before enrolment')
            self.assertNotIn('HomepageLocation', policy)
            self.assertEqual((Path(out) / 'boot-name.txt').read_text().strip(), 'Thin Client', 'never the brand')
            everything = ''.join(p.read_text(errors='replace') for p in root.rglob('*') if p.is_file()
                                 and p.suffix in ('.json', '.js', '.conf', '.env', ''))
            self.assertNotIn('desk.example.com', everything)
        self.assertIn('zxing-cpp-tools', tc.packages(s))

    def test_a_universal_profile_refuses_company_values(self):
        for company in ({'settings': {'url': 'https://vpn.example.com/s.json', 'keyring_b64': 'a2V5'}},
                        {'tailnet': {'login_server': 'https://vpn.example.com'}}, {'desk_url': 'https://d.example.com/'},
                        {'update_url': 'https://u.example.com/'}, {'start_screen': {'logo_file': 'logo.svg'}},
                        {'printers': []}):
            with self.assertRaises(tc.ProfileError, msg=company):
                tc.check_profile(dict({'universal': True}, **company))
        self.assertFalse(tc.check_profile({})['universal'], 'an image for one company is still possible')

    def test_the_start_page_and_the_wifi_page_lead_to_the_enrolment(self):
        start = (MODULE / 'rootfs/usr/share/thinclient/pages/start.html').read_text(encoding='utf-8')
        self.assertIn("sign('enrol-needed.js')", start)
        units = MODULE / 'rootfs/etc/systemd/system'
        enrol = (units / 'thinclient-enrol.service').read_text(encoding='utf-8')
        self.assertIn('Before=thinclient-settings.service', enrol)
        for mode in ('install', 'remove', 'makestick', 'erase'):
            self.assertIn(f'ConditionKernelCommandLine=!tc_mode={mode}', enrol)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('thinclient-enrol.service thinclient-enrol-page.service', customize)
        with tempfile.TemporaryDirectory() as run:
            wifi = load_script('thinclient-wifi', {'THINCLIENT_RUN': run})
            open(os.path.join(run, 'enrol-needed'), 'w').close()
            self.assertEqual(wifi.desk_url(), 'http://127.0.0.1:8769/')

    def test_the_settings_service_waits_quietly_for_the_enrolment(self):
        # Before: with no settings address it stopped and systemd started it again every 30 seconds.
        with tempfile.TemporaryDirectory() as run:
            flag = os.path.join(run, 'enrol-needed')
            open(flag, 'w').close()
            settings = load_script('thinclient-settings', {'THINCLIENT_RUN': run,
                                                           'THINCLIENT_SETTINGS_SOURCE': os.path.join(run, 'none.json')})
            naps = []

            def nap(seconds):
                naps.append(seconds)
                os.remove(flag)   # enrolled meanwhile
            with mock.patch.object(settings.time, 'sleep', nap), mock.patch.object(settings, 'log'):
                self.assertEqual(settings.main(['thinclient-settings', 'run']), 0)
            self.assertEqual(naps, [10])


class Device(unittest.TestCase):
    """thinclient-enrol on a device: the vault is a folder (its own step, thinclient-tailnet prepare, is replaced)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root, self.run, self.vault = (os.path.join(self.tmp, d) for d in ('root', 'run', 'vault'))
        for d in (self.root, self.run, self.vault):
            os.makedirs(d)
        build = os.path.join(self.root, 'build.json')
        with open(build, 'w') as handle:
            json.dump({'universal': True}, handle)
        self.pages = os.path.join(self.root, 'pages')
        self.svc = load_script('thinclient-enrol', {
            'THINCLIENT_ROOT': self.root, 'THINCLIENT_RUN': self.run, 'THINCLIENT_VAULT': self.vault,
            'THINCLIENT_DATA': os.path.join(self.tmp, 'data'), 'THINCLIENT_BUILD_INFO': build,
            'THINCLIENT_PAGES': self.pages, 'THINCLIENT_CMDLINE': os.path.join(self.tmp, 'cmdline'),
            'THINCLIENT_TAILNET_CONF': os.path.join(self.root, 'tailnet.json')})
        with open(os.path.join(self.run, 'vault-status'), 'w') as handle:
            handle.write('open\n')
        patches = [mock.patch.object(self.svc, 'mounted', lambda folder: folder == self.vault),
                   mock.patch.object(self.svc, 'open_vault', lambda: None),
                   mock.patch.object(self.svc, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, b'', b'')),
                   mock.patch.object(self.svc, 'has_network', lambda: True)]   # P248: the PC has a network
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_an_image_for_one_company_never_enrols(self):
        with open(os.path.join(self.root, 'build.json'), 'w') as handle:
            json.dump({'universal': False}, handle)
        self.assertEqual(self.svc.cmd_start(), 0)
        self.assertFalse(os.path.exists(os.path.join(self.run, 'enrol-needed')))

    def test_a_new_device_shows_the_enrolment_page(self):
        with mock.patch.object(self.svc, 'migrate', return_value=False):
            self.svc.cmd_start()
        self.assertTrue(os.path.exists(os.path.join(self.run, 'enrol-needed')))
        self.assertFalse(os.path.exists(os.path.join(self.root, tcenrol.SOURCE_FILE)))

    def test_an_address_that_is_not_plain_is_refused_without_a_fetch(self):
        for bad in ('http://vpn.example.com', 'vpn.example.com/path', 'user@vpn.example.com', ''):
            with mock.patch.object(self.svc, 'fetch') as fetch, self.assertRaises(tcenrol.EnrolError) as caught:
                self.svc.begin(bad)
            self.assertEqual(caught.exception.code, 'server', bad)
            fetch.assert_not_called()

    def test_the_page_asks_for_the_server_address_only(self):
        # P235 follow-up (owner, 15 December 2026: "ONE code"): no enrolment code, no QR code, no list of companies
        page = self.svc.PAGE
        self.assertIn('Company server address', page)
        for gone in ('Enrolment code', 'enrolment code', 'getUserMedia', 'QR', '/scan', 'XXXX-XXXX'):
            self.assertNotIn(gone, page)
        self.assertIn('JSON.stringify({server})', page)
        self.assertFalse(hasattr(self.svc, 'scan'))

    def test_the_field_shows_the_organizations_address_or_nothing(self):
        # Round finding on 20261220-ff8daed (owner, 20 December 2026: "go, 1 & 3 as proposed"): no sample address
        self.assertNotIn('vpn.example.com', self.svc.PAGE)
        self.assertIn('placeholder=""', self.svc.PAGE)
        data = os.path.join(self.tmp, 'data')
        self.assertEqual(self.svc.known_address(), '', 'a new Universal Client knows no address: an empty field')
        self.assertEqual(self.svc.page_html({'waiting': '', 'address': ''}), self.svc.PAGE)
        # the image's own private-network settings (the profile)
        with open(os.path.join(self.root, 'tailnet.json'), 'w') as handle:
            json.dump({'login_server': 'https://hs.example.org:8443', 'hostname_prefix': 'thinclient'}, handle)
        self.assertEqual(self.svc.known_address(), 'hs.example.org:8443')
        # the signed settings this PC kept come first (read only when TC_DATA is mounted)
        os.makedirs(os.path.join(data, 'settings'))
        with open(os.path.join(data, 'settings', 'settings.json'), 'w') as handle:
            json.dump({'serial': 3, 'tailnet': {'login_server': 'https://VPN.Example.net/'}}, handle)
        self.assertEqual(self.svc.known_address(), 'hs.example.org:8443', 'TC_DATA not mounted: not read')
        with mock.patch.object(self.svc, 'mounted', lambda folder: folder in (self.vault, data)):
            self.assertEqual(self.svc.known_address(), 'vpn.example.net')
            self.assertEqual(self.svc.page_status()['address'], 'vpn.example.net')
        page = self.svc.page_html({'waiting': '', 'address': 'vpn.example.net'})
        self.assertIn('<input id=s autofocus autocomplete=off spellcheck=false placeholder="vpn.example.net">', page)
        self.assertEqual(page.count('placeholder='), 1)
        waiting = self.svc.page_html({'waiting': 'vpn.example.net', 'address': 'vpn.example.net'})
        self.assertIn('placeholder="vpn.example.net"', waiting)
        self.assertIn('<form id=f hidden>', waiting)
        # an address that is not plain is never shown
        with open(os.path.join(self.root, 'tailnet.json'), 'w') as handle:
            json.dump({'login_server': 'https://x.example.org/"><script>'}, handle)
        self.assertEqual(self.svc.known_address(), '')
        self.assertIn('placeholder="&quot;&gt;"', self.svc.page_html({'address': '">'}))

    def test_a_known_address_shows_only_the_asking_line_and_another_address(self):
        # P235 follow-up (owner, 17 December 2026: "yes add it to next update")
        sentence = "Type your company's server address, as your administrator gave it."
        known = self.svc.page_html({'waiting': 'vpn.example.com'})
        self.assertIn(f'<p id=intro hidden>{sentence}</p>', known)
        self.assertIn('<form id=f hidden>', known)
        self.assertIn('<a id=again href="#">Type another address</a>', known)
        self.assertIn("function waiting(server){$('f').hidden=true;$('intro').hidden=true;", known)
        self.assertIn("'Asking '+server+' for this PC", known)
        unknown = self.svc.page_html({'waiting': ''})
        self.assertEqual(unknown, self.svc.PAGE, 'no address known: the page as before')
        self.assertIn(f'<p id=intro>{sentence}</p>', unknown)
        self.assertIn('<form id=f>', unknown)
        self.assertIn('<a id=again href="#" hidden>', unknown)
        # typing another address, or a refused one, brings the sentence back with the form
        self.assertIn("typing=true;$('f').hidden=false;$('intro').hidden=false;", unknown)
        self.assertIn("told=d.error;$('f').hidden=false;$('intro').hidden=false;", unknown)

    def test_migration_writes_the_bundle_from_the_earlier_system(self):
        old = os.path.join(self.tmp, 'old-system')
        os.makedirs(os.path.join(old, 'etc/thinclient'))
        os.makedirs(os.path.join(old, 'usr/share/thinclient/pages'))
        with open(os.path.join(old, tcenrol.SOURCE_FILE), 'w') as handle:
            json.dump({'url': 'https://vpn.example.com/thinclient/settings/settings.json'}, handle)
        with open(os.path.join(old, tcenrol.KEYRING_FILE), 'wb') as handle:
            handle.write(KEYRING)
        with open(os.path.join(old, 'usr/share/thinclient/pages/builtin-logo.svg'), 'wb') as handle:
            handle.write(b'<svg xmlns="http://www.w3.org/2000/svg"/>')

        @contextlib.contextmanager
        def slot():
            yield os.path.join(self.tmp, 'slot'), os.path.join(self.tmp, 'slot/live/filesystem.squashfs')

        @contextlib.contextmanager
        def mount(device, options=''):
            yield old

        verified = subprocess.CompletedProcess([], 0, b'verified 20261212-test\n', b'')
        with mock.patch.object(self.svc, 'other_slot', slot), mock.patch.object(self.svc, 'mount', mount), \
                mock.patch.object(self.svc, 'run', return_value=verified):
            self.svc.cmd_start()
        self.assertFalse(os.path.exists(os.path.join(self.run, 'enrol-needed')), 'never asked to enrol')
        kept = os.path.join(self.vault, 'enrolment')
        self.assertTrue(os.path.isfile(os.path.join(kept, 'enrol.json')), 'the bundle is kept in the vault')
        info = json.loads(Path(kept, 'enrolment.json').read_text())
        self.assertEqual((info['source'], info['code']), ('migrated', tcenrol.code_for(KEYRING)))
        self.assertEqual(json.loads(Path(self.root, tcenrol.SOURCE_FILE).read_text())['url'],
                         'https://vpn.example.com/thinclient/settings/settings.json')
        self.assertEqual(Path(self.root, tcenrol.KEYRING_FILE).read_bytes(), KEYRING)
        self.assertTrue(Path(self.root, 'usr/share/thinclient/pages/builtin-logo.svg').is_file(), "the company's logo")
        # the next start reads it from the vault, without the earlier system
        for rel in (tcenrol.SOURCE_FILE, tcenrol.KEYRING_FILE):
            os.unlink(os.path.join(self.root, rel))
        with mock.patch.object(self.svc, 'migrate', side_effect=AssertionError('not needed again')):
            self.svc.cmd_start()
        self.assertTrue(os.path.isfile(os.path.join(self.root, tcenrol.KEYRING_FILE)))

    def test_an_earlier_system_that_fails_our_check_is_not_taken(self):
        old = os.path.join(self.tmp, 'old')
        os.makedirs(os.path.join(old, 'etc/thinclient'))
        Path(old, tcenrol.SOURCE_FILE).write_text('{"url": "https://evil.example.com/s.json"}')
        Path(old, tcenrol.KEYRING_FILE).write_bytes(KEYRING)

        @contextlib.contextmanager
        def slot():
            yield '/slot', '/slot/live/filesystem.squashfs'

        @contextlib.contextmanager
        def mount(device, options=''):
            yield old

        refused = subprocess.CompletedProcess([], 3, b'refused filesystem.squashfs does not match\n', b'')
        with mock.patch.object(self.svc, 'other_slot', slot), mock.patch.object(self.svc, 'mount', mount), \
                mock.patch.object(self.svc, 'run', return_value=refused):
            self.assertFalse(self.svc.migrate(self.vault))
        self.assertFalse(os.path.exists(os.path.join(self.vault, 'enrolment')))

    def test_a_universal_system_in_the_other_slot_is_no_company(self):
        empty = os.path.join(self.tmp, 'universal')
        os.makedirs(empty)

        @contextlib.contextmanager
        def slot():
            yield '/slot', '/slot/live/filesystem.squashfs'

        @contextlib.contextmanager
        def mount(device, options=''):
            yield empty

        with mock.patch.object(self.svc, 'other_slot', slot), mock.patch.object(self.svc, 'mount', mount), \
                mock.patch.object(self.svc, 'run', side_effect=AssertionError('no slot check needed')):
            self.assertFalse(self.svc.migrate(self.vault))

    # ---- P235 fix (14 December 2026): a slot without a signed list, a desktop, the enrolment page's address ----

    def old_system(self, url='https://vpn.example.com/thinclient/settings/settings.json'):
        old = os.path.join(self.tmp, 'old-system')
        os.makedirs(os.path.join(old, 'etc/thinclient'), exist_ok=True)
        Path(old, tcenrol.SOURCE_FILE).write_text(json.dumps({'url': url}))
        Path(old, tcenrol.KEYRING_FILE).write_bytes(KEYRING)

        @contextlib.contextmanager
        def mount(device, options=''):
            yield old
        return mount

    def image_check(self, release):
        with open(os.path.join(self.run, 'thinclient-verify'), 'w') as handle:
            handle.write(f'slot=B\nresult=verified 20261214-new\nseconds=4\nrelease={1 if release else 0}\n')
        self.svc.VERIFY_RESULT = os.path.join(self.run, 'thinclient-verify')

    def unverified_slot(self):
        """A slot as a stick written without a signed list keeps it (the 12 December single-shot stick): its files
        and version, no latest.json."""
        folder = os.path.join(self.tmp, 'slot-a')
        os.makedirs(os.path.join(folder, 'live'))
        for name in ('vmlinuz', 'initrd.img', 'version'):
            Path(folder, name).write_text('x\n')
        image = os.path.join(folder, 'live', 'filesystem.squashfs')
        Path(image).write_bytes(b's' * 100)

        @contextlib.contextmanager
        def slot():
            yield folder, image
        return slot

    @unittest.skipUnless(shutil.which('sh') and os.name != 'nt', 'needs a POSIX sh for tc-verify-slot')
    def test_an_unverified_earlier_system_is_taken_where_this_device_starts_unverified_slots(self):
        """The owner's stick and desktop of 14 December 2026: the earlier system has no signed list. The real
        tc-verify-slot answers "unverified" (10), which this device's own start accepts, so the company is taken."""
        self.image_check(release=False)
        keyring = Path(self.tmp, 'update-keyring.gpg')
        keyring.write_bytes(b'key')
        self.svc.VERIFY_SLOT = str(MODULE / 'rootfs/usr/local/lib/thinclient/tc-verify-slot')
        real_run = lambda args, **kw: subprocess.run(args, capture_output=True, **kw)  # noqa: E731
        with mock.patch.dict(os.environ, {'TC_VERIFY_KEYRINGS': str(keyring)}), \
                mock.patch.object(self.svc, 'other_slot', self.unverified_slot()), \
                mock.patch.object(self.svc, 'mount', self.old_system()), mock.patch.object(self.svc, 'run', real_run):
            self.svc.cmd_start()
        self.assertFalse(os.path.exists(os.path.join(self.run, 'enrol-needed')), 'never asked to enrol')
        info = json.loads(Path(self.vault, 'enrolment', 'enrolment.json').read_text())
        self.assertEqual(info['source'], 'migrated')
        self.assertEqual(info['checked'], 'unverified no signed list in this slot', 'kept for the support report')
        self.assertEqual(Path(self.root, tcenrol.KEYRING_FILE).read_bytes(), KEYRING)
        with mock.patch('builtins.print') as shown:
            self.svc.cmd_status()
        self.assertIn('earlier system unverified no signed list', shown.call_args[0][0])

    def test_a_release_device_takes_only_a_verified_earlier_system(self):
        self.image_check(release=True)
        asked = []

        def run(args, **kw):
            asked.append(args)
            return subprocess.CompletedProcess(args, 5, b'refused no signed list in this slot, and this stick needs one\n',
                                               b'')
        with mock.patch.object(self.svc, 'other_slot', self.unverified_slot()), \
                mock.patch.object(self.svc, 'mount', self.old_system()), mock.patch.object(self.svc, 'run', run):
            self.svc.cmd_start()
        self.assertEqual(asked[0][-1], 'release', 'checked as its own start checks a slot on a release stick')
        self.assertTrue(os.path.exists(os.path.join(self.run, 'enrol-needed')))
        self.assertFalse(os.path.exists(os.path.join(self.vault, 'enrolment')))
        self.assertEqual(self.svc.hint(), 'vpn.example.com', "the page fills in the earlier system's settings server")
        self.assertTrue(os.path.exists(os.path.join(self.run, 'earlier-company-not-taken')),
                        'the sign that holds a trial back from the good mark (thinclient-stick good)')

    def test_enrolling_asks_for_the_good_mark_again(self):
        asked = []
        with mock.patch.object(self.svc, 'run', lambda args, **kw: asked.append(args)):
            self.svc.after_enrolment()
        self.assertIn(['systemctl', 'start', '--no-block', 'thinclient-stick-good.service'], asked)

    def test_every_refusal_stays_refused_on_any_device(self):
        for release in (False, True):
            self.image_check(release)
            for code in (2, 3, 4, 5, 6):
                refused = subprocess.CompletedProcess([], code, b'refused something\n', b'')
                with mock.patch.object(self.svc, 'other_slot', self.unverified_slot()), \
                        mock.patch.object(self.svc, 'mount', self.old_system()), \
                        mock.patch.object(self.svc, 'run', return_value=refused):
                    self.assertFalse(self.svc.migrate(self.vault), (release, code))
                shutil.rmtree(os.path.join(self.tmp, 'slot-a'))
        self.assertFalse(os.path.exists(os.path.join(self.vault, 'enrolment')))

    def test_without_the_start_checks_note_the_device_is_not_a_release_stick(self):
        self.svc.VERIFY_RESULT = os.path.join(self.run, 'missing')
        self.assertFalse(self.svc.release_device())
        self.image_check(release=True)
        self.assertTrue(self.svc.release_device())

    def test_a_desktop_reads_the_other_slot_folder_on_its_own_data_partition(self):
        data = os.path.join(self.tmp, 'data')
        os.makedirs(os.path.join(data, 'live'))
        Path(data, 'live', 'filesystem.squashfs').write_bytes(b's')
        Path(self.tmp, 'cmdline').write_text('boot=live toram tc_route=desktop tc_slot=B tc_data=ABCD-1234\n')
        with mock.patch.object(self.svc, 'mounted', lambda folder: folder in (self.vault, data)):
            with self.svc.other_slot() as (folder, image):
                self.assertEqual((folder, image), (os.path.join(data, 'live'),
                                                   os.path.join(data, 'live', 'filesystem.squashfs')))
            Path(self.tmp, 'cmdline').write_text('boot=live tc_route=desktop tc_slot=A tc_data=ABCD-1234\n')
            with self.svc.other_slot() as (folder, image):
                self.assertEqual((folder, image), (None, None), 'slot B (live-b) holds nothing yet')

    def test_an_address_that_sends_the_pc_elsewhere_is_not_the_settings_server(self):
        """The ERP's address answers enrol.json with a redirect to its sign-in page (14 December 2026)."""
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import threading

        class Gate(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(302)
                self.send_header('Location', '/sign-in?next=' + self.path)
                self.send_header('Content-Length', '0')
                self.end_headers()

        server = HTTPServer(('127.0.0.1', 0), Gate)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with self.assertRaises(tcenrol.EnrolError) as caught:
            self.svc.fetch(f'http://127.0.0.1:{server.server_port}/thinclient/settings/enrol.json', 1024)
        self.assertEqual(caught.exception.code, 'not-settings-server')
        self.assertIn('settings server', str(caught.exception))

    def test_a_page_in_place_of_the_enrolment_is_not_the_settings_server(self):
        code = tcenrol.code_for(KEYRING)
        with mock.patch.object(self.svc, 'fetch', return_value=b'<!doctype html><title>Sign in</title>') as fetch, \
                self.assertRaises(tcenrol.EnrolError) as caught:
            self.svc.begin('erp.example.com')
        self.assertEqual(caught.exception.code, 'not-settings-server')
        self.assertEqual(fetch.call_count, 1, 'nothing more is fetched')


@unittest.skipUnless(HAVE_GPG, 'needs gpg and gpgv')
class Signed(unittest.TestCase):
    """Real signatures: company A and company B, each with its own key."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.home_a, cls.home_b = os.path.join(cls.tmp, 'a'), os.path.join(cls.tmp, 'b')
        cls.key_a = make_key(cls.home_a, 'company A settings (test)')
        cls.key_b = make_key(cls.home_b, 'company B settings (test)')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def bundle(self, keyring, home, name, **extra):
        b = tcenrol.make_bundle('https://vpn.example.com/thinclient/settings/settings.json', keyring,
                                login_server='https://vpn.example.com', name='Company', **extra)
        data = (json.dumps(b, indent=2) + '\n').encode()
        return data, gpg_sign(home, name, data)

    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work, True)

    def test_a_good_bundle_is_accepted(self):
        data, sig = self.bundle(self.key_a, self.home_a, 'company A settings (test)')
        got = tcenrol.verify(data, sig, tcenrol.code_for(self.key_a), self.work)
        self.assertEqual(tcenrol.keyring_of(got), self.key_a)

    def test_a_code_of_another_company_is_refused(self):
        data, sig = self.bundle(self.key_a, self.home_a, 'company A settings (test)')
        with self.assertRaises(tcenrol.EnrolError) as caught:
            tcenrol.verify(data, sig, tcenrol.code_for(self.key_b), self.work)
        self.assertEqual(caught.exception.code, 'code-mismatch')

    def test_a_tampered_bundle_is_refused(self):
        data, sig = self.bundle(self.key_a, self.home_a, 'company A settings (test)')
        tampered = data.replace(b'https://vpn.example.com/thinclient', b'https://vpn.example.net/thinclient')
        with self.assertRaises(tcenrol.EnrolError) as caught:
            tcenrol.verify(tampered, sig, tcenrol.code_for(self.key_a), self.work)
        self.assertEqual(caught.exception.code, 'bad-signature')
        # A's keyring with a signature by B's key (someone who has A's code but not A's key) is refused too
        forged = gpg_sign(self.home_b, 'company B settings (test)', data)
        with self.assertRaises(tcenrol.EnrolError) as caught:
            tcenrol.verify(data, forged, tcenrol.code_for(self.key_a), self.work)
        self.assertEqual(caught.exception.code, 'bad-signature')
        with self.assertRaises(tcenrol.EnrolError):
            tcenrol.verify(data, b'', tcenrol.code_for(self.key_a), self.work)

    def test_a_bundle_changed_where_it_is_kept_is_not_used(self):
        data, sig = self.bundle(self.key_a, self.home_a, 'company A settings (test)')
        base = os.path.join(self.work, 'vault')
        tcenrol.store(base, data, sig, tcenrol.code_for(self.key_a), 'vpn.example.com', 'enrolled')
        self.assertIsNotNone(tcenrol.load(base, self.work))
        path = os.path.join(base, 'enrolment', 'enrol.json')
        Path(path).write_bytes(data.replace(b'"Company"', b'"Changed"'))
        self.assertIsNone(tcenrol.load(base, self.work))

    def enrolled_device(self):
        """A device enrolled with company A over a (replaced) network fetch, through thinclient-enrol itself."""
        root, run, vault = (os.path.join(self.work, d) for d in ('root', 'run', 'vault'))
        for d in (root, run, vault):
            os.makedirs(d)
        Path(root, 'build.json').write_text('{"universal": true}')
        Path(run, 'vault-status').write_text('open\n')
        svc = load_script('thinclient-enrol', {'THINCLIENT_ROOT': root, 'THINCLIENT_RUN': run,
                                               'THINCLIENT_VAULT': vault, 'THINCLIENT_DATA': os.path.join(self.work, 'd'),
                                               'THINCLIENT_BUILD_INFO': os.path.join(root, 'build.json'),
                                               'THINCLIENT_TAILNET_CONF': os.path.join(root, 'tailnet.json')})
        data, sig = self.bundle(self.key_a, self.home_a, 'company A settings (test)')
        served = {'https://vpn.example.com/thinclient/settings/enrol.json': data,
                  'https://vpn.example.com/thinclient/settings/enrol.json.sig': sig}
        with self.one_code(svc, vault, served, joined=True):
            svc.begin('vpn.example.com')
            self.assertEqual(svc.cmd_complete(), 0)
            with self.assertRaises(tcenrol.EnrolError) as caught:   # one company per device
                svc.begin('vpn.example.com')
            self.assertEqual(caught.exception.code, 'enrolled')
        return root, run

    @contextlib.contextmanager
    def one_code(self, svc, vault, served, joined):
        """The network, the vault's own step, systemctl and the private network's answer replaced."""
        def fetch(url, limit):
            if url not in served:
                raise tcenrol.EnrolError('not-found', '404')
            return served[url]
        with mock.patch.object(svc, 'mounted', lambda folder: folder == vault), \
                mock.patch.object(svc, 'open_vault', lambda: None), \
                mock.patch.object(svc, 'has_network', lambda: True), \
                mock.patch.object(svc, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, b'', b'')), \
                mock.patch.object(svc, 'joined', lambda login: joined), \
                mock.patch.object(svc, 'fetch', fetch):
            yield

    def test_settings_signed_by_another_companys_key_are_refused(self):
        root, run = self.enrolled_device()
        keyring = os.path.join(root, tcenrol.KEYRING_FILE)
        self.assertEqual(Path(keyring).read_bytes(), self.key_a)
        settings = (json.dumps({'serial': 5, 'desk_url': 'https://desk.example.com/'}) + '\n').encode()
        good = tcsettings.load_signed(settings, gpg_sign(self.home_a, 'company A settings (test)', settings), keyring,
                                      run)
        self.assertEqual(good['desk_url'], 'https://desk.example.com/')
        with self.assertRaises(tcsettings.SettingsError):
            tcsettings.load_signed(settings, gpg_sign(self.home_b, 'company B settings (test)', settings), keyring, run)

    def test_the_settings_service_takes_the_enrolments_server(self):
        root, run = self.enrolled_device()
        loader = importlib.machinery.SourceFileLoader('thinclient_settings_p235', str(SBIN / 'thinclient-settings'))
        with mock.patch.dict(os.environ, {'THINCLIENT_ROOT': root, 'THINCLIENT_RUN': run,
                                          'THINCLIENT_SETTINGS_KEYRING': os.path.join(root, tcenrol.KEYRING_FILE)}):
            spec = importlib.util.spec_from_loader(loader.name, loader)
            settings_svc = importlib.util.module_from_spec(spec)
            loader.exec_module(settings_svc)
        data = (json.dumps({'serial': 1, 'desk_url': 'https://desk.example.com/'}) + '\n').encode()
        s = settings_svc.load(data, gpg_sign(self.home_a, 'company A settings (test)', data))
        self.assertEqual(s['tailnet']['login_server'], 'https://vpn.example.com')

    def test_the_signing_tool_writes_the_bundle_and_prints_the_code(self):
        profile = {'settings': {'url': 'https://vpn.example.com/thinclient/settings/settings.json',
                                'keyring_b64': base64.b64encode(self.key_a).decode()},
                   'tailnet': {'login_server': 'https://vpn.example.com'}, 'brand_name': 'Example Co'}
        path = os.path.join(self.work, 'profile.json')
        Path(path).write_text(json.dumps(profile))
        out = os.path.join(self.work, 'out')
        with mock.patch.dict(os.environ, {'GNUPGHOME': self.home_a}), \
                mock.patch('sys.stdout', new_callable=lambda: __import__('io').StringIO()) as printed:
            self.assertEqual(sign_settings.main(['--profile', path, '--key', 'company A settings (test)',
                                                 '--out', out]), 0)
        code = tcenrol.code_for(self.key_a)
        self.assertIn(code, printed.getvalue())
        data, sig = Path(out, 'enrol.json').read_bytes(), Path(out, 'enrol.json.sig').read_bytes()
        bundle = tcenrol.verify(data, sig, code, self.work)
        self.assertEqual((bundle['name'], bundle['login_server']), ('Example Co', 'https://vpn.example.com'))
        self.assertIn(tcenrol.qr_text('vpn.example.com', code), Path(out, 'enrolment.txt').read_text())
        # a signing key that is not the profile's settings key: every device would refuse it, so nothing is published
        out_b = os.path.join(self.work, 'out-b')
        with mock.patch.dict(os.environ, {'GNUPGHOME': self.home_b}), mock.patch('sys.stdout'), \
                mock.patch('sys.stderr'):
            self.assertEqual(sign_settings.main(['--profile', path, '--key', 'company B settings (test)',
                                                 '--out', out_b]), 3)
        self.assertFalse(Path(out_b, 'enrol.json').exists())


class NoNetwork(unittest.TestCase):
    """P248 (owner, 14 December 2026): an old PC whose USB Wi-Fi had no driver showed "The server could not be reached.
    Check the network and the address. (URLError)". The page now checks for a network before it asks the server, says
    "No network" plainly, offers the Wi-Fi page when there is a card to use, and names an adapter without a driver."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.build = os.path.join(self.tmp, 'build.json')
        Path(self.build).write_text('{"universal": true, "wifi": true}', encoding='utf-8')
        os.makedirs(os.path.join(self.tmp, 'run'))
        self.svc = load_script('thinclient-enrol', {
            'THINCLIENT_ROOT': self.tmp, 'THINCLIENT_RUN': os.path.join(self.tmp, 'run'),
            'THINCLIENT_VAULT': os.path.join(self.tmp, 'vault'), 'THINCLIENT_DATA': os.path.join(self.tmp, 'data'),
            'THINCLIENT_BUILD_INFO': self.build, 'THINCLIENT_TAILNET_CONF': os.path.join(self.tmp, 'tailnet.json')})
        self.net = self.svc.tcnet

    def state(self, online=False, wifi=(), usb=(), pci=False):
        with mock.patch.object(self.net, 'default_route', return_value=online), \
                mock.patch.object(self.net, 'wifi_devices', return_value=list(wifi)), \
                mock.patch.object(self.net, 'usb_wifi_without_driver', return_value=list(usb)), \
                mock.patch.object(self.net, 'pci_wifi_without_driver', return_value=pci):
            return self.svc.network()

    def test_online_says_nothing(self):
        self.assertEqual(self.state(online=True), {'online': True, 'state': 'online', 'text': '', 'wifi_page': ''})

    def test_a_wifi_card_gets_the_wifi_page(self):
        got = self.state(wifi=['wlan0'])
        self.assertEqual(got['text'], 'No network. Connect a network cable, or choose a Wi-Fi network.')
        self.assertEqual(got['wifi_page'], 'http://127.0.0.1:8766/')

    def test_an_image_without_wifi_offers_no_wifi_page(self):
        Path(self.build).write_text('{"universal": true, "wifi": false}', encoding='utf-8')
        got = self.state(wifi=['wlan0'])
        self.assertEqual((got['state'], got['wifi_page']), ('wifi-off', ''))
        self.assertIn('built without Wi-Fi', got['text'])

    def test_an_adapter_without_a_driver_is_named_with_its_usb_id(self):
        got = self.state(usb=[('0bda:1a2b', 'driver-cd')])
        self.assertEqual(got['wifi_page'], '')
        self.assertIn('No network. Connect a network cable.', got['text'])
        self.assertIn('A USB Wi-Fi adapter was found but has no working driver: 0bda:1a2b', got['text'])
        self.assertIn('no driver in this system', self.state(pci=True)['text'])

    def test_no_wifi_card_says_so(self):
        got = self.state()
        self.assertEqual(got['text'], 'No network. Connect a network cable. This PC has no Wi-Fi card.')
        self.assertEqual(got['wifi_page'], '')

    def test_the_server_is_not_asked_without_a_network(self):
        code = tcenrol.code_for(KEYRING)
        with mock.patch.object(self.svc, 'has_network', return_value=False), \
                mock.patch.object(self.svc, 'mounted', return_value=False), \
                mock.patch.object(self.svc, 'fetch') as fetch, self.assertRaises(tcenrol.EnrolError) as caught:
            self.svc.begin('vpn.example.com')
        self.assertEqual(caught.exception.code, 'no-network')
        self.assertNotIn('could not be reached', str(caught.exception))
        fetch.assert_not_called()

    def test_with_a_network_a_server_that_does_not_answer_is_still_unreachable(self):
        import urllib.error
        code = tcenrol.code_for(KEYRING)
        with mock.patch.object(self.svc, 'has_network', return_value=True), \
                mock.patch.object(self.svc, 'mounted', return_value=False), \
                mock.patch('urllib.request.OpenerDirector.open', side_effect=urllib.error.URLError('down')), \
                self.assertRaises(tcenrol.EnrolError) as caught:
            self.svc.begin('vpn.example.com')
        self.assertEqual(caught.exception.code, 'unreachable')
        self.assertIn('URLError', str(caught.exception))

    def test_the_page_asks_for_the_network_and_shows_the_wifi_button(self):
        self.assertIn("fetch('/network')", self.svc.PAGE)
        self.assertIn('Choose a Wi-Fi network', self.svc.PAGE)
        self.assertIn("if(!(await net())){say('');return}", self.svc.PAGE)
        # the virtual PC (14 December 2026) showed the button without a Wi-Fi card: a display rule on the button beat
        # its hidden attribute; the rule now applies only while it is not hidden
        self.assertIn('#net a:not([hidden]){display:inline-block', self.svc.PAGE)
        self.assertNotIn('#net a{display', self.svc.PAGE)

    def test_the_page_answers_no_network_with_what_to_do(self):
        import http.client
        import threading
        server = self.svc.ThreadingHTTPServer(('127.0.0.1', 0), self.svc.Page)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        own = f'127.0.0.1:{port}'

        def ask(method, path, body=None):
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
            conn.request(method, path, body, {'Host': own, 'Content-Type': 'application/json'})
            answer = conn.getresponse()
            data = json.loads(answer.read() or b'{}')
            conn.close()
            return answer.status, data
        body = json.dumps({'server': 'vpn.example.com'}).encode()
        with mock.patch.object(self.svc, 'PORT', port), \
                mock.patch.object(self.svc, 'has_network', return_value=False), \
                mock.patch.object(self.svc, 'mounted', return_value=False), \
                mock.patch.object(self.net, 'wifi_devices', return_value=['wlan0']), \
                mock.patch.object(self.svc, 'fetch') as fetch:
            status, data = ask('GET', '/network')
            self.assertEqual((status, data['online'], data['wifi_page']), (200, False, 'http://127.0.0.1:8766/'))
            status, data = ask('POST', '/enrol', body)
        self.assertEqual((status, data['refusal']), (400, 'no-network'))
        self.assertEqual(data['error'], 'No network. Connect a network cable, or choose a Wi-Fi network.')
        self.assertEqual(data['network']['wifi_page'], 'http://127.0.0.1:8766/')
        self.assertNotIn('URLError', json.dumps(data))
        fetch.assert_not_called()


class OneCode(unittest.TestCase):
    """P235 follow-up (owner, 15 December 2026: "ONE code"): the first-start page asks for the server address only;
    the PC trusts the company's key only after the company's administrator approved it on that same server."""

    def bundle(self, login_server='https://vpn.example.com'):
        return tcenrol.make_bundle('https://vpn.example.com/thinclient/settings/settings.json', KEYRING,
                                   login_server=login_server, name='Example Co')

    def test_the_pc_joins_the_server_typed_and_no_other(self):
        self.assertEqual(tcenrol.login_server_for('vpn.example.com', self.bundle()), 'https://vpn.example.com')
        self.assertEqual(tcenrol.login_server_for('https://VPN.example.com/', self.bundle('https://vpn.example.com/')),
                         'https://vpn.example.com')
        self.assertEqual(tcenrol.login_server_for('vpn.example.com', self.bundle('')), 'https://vpn.example.com',
                         'a bundle that names none: the address typed')
        for other in ('https://vpn.example.net', 'https://vpn.example.com:8443', 'https://evil.example.com'):
            with self.assertRaises(tcenrol.EnrolError, msg=other) as caught:
                tcenrol.login_server_for('vpn.example.com', self.bundle(other))
            self.assertEqual(caught.exception.code, 'other-login-server')

    def test_what_waits_in_memory_holds_the_keys_fingerprint_not_the_key(self):
        pending = tcenrol.pending_record('vpn.example.com', self.bundle(), 'https://vpn.example.com', when='t')
        self.assertEqual(pending['keyring_sha256'], hashlib.sha256(KEYRING).hexdigest())
        self.assertNotIn(base64.b64encode(KEYRING).decode(), json.dumps(pending))
        self.assertEqual((pending['server'], pending['login_server']), ('vpn.example.com', 'https://vpn.example.com'))

    def test_every_new_refusal_is_in_the_guide(self):
        guide = (ROOT / 'docs/guides/thin-clients.md').read_text(encoding='utf-8')
        for code in tcenrol.REFUSALS:
            self.assertIn(f'`{code}`', guide, code)

    def test_no_sample_address_on_the_page(self):
        # 20 December 2026 (texts decided for the owner): the first-start page's errors show no sample address
        for code, text in tcenrol.REFUSALS.items():
            self.assertNotIn('example', text, code)
        self.assertEqual(tcenrol.REFUSALS['server'], 'The server address is not a plain address.')
        self.assertTrue(tcenrol.REFUSALS['not-settings-server'].endswith(
            "(often the private-network server), or hold the sheet's QR code in front of the camera."))
        self.assertTrue(tcenrol.REFUSALS['other-login-server'].endswith(
            "Type the address of your organization's private-network server."))


class FirstStart(unittest.TestCase):
    """thinclient-enrol's first start with one code: the vault is a folder, the network, the vault's own step and
    systemctl are replaced. The bundle's signature check is replaced here; Signed checks it for real."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root, self.run, self.vault, self.data = (os.path.join(self.tmp, d) for d in ('root', 'run', 'vault', 'data'))
        for d in (self.root, self.run, self.vault, self.data):
            os.makedirs(d)
        Path(self.root, 'build.json').write_text('{"universal": true}')
        Path(self.run, 'vault-status').write_text('open\n')
        self.conf = os.path.join(self.root, 'tailnet.json')
        Path(self.conf).write_text(json.dumps({'login_server': '', 'hostname_prefix': 'thinclient', 'vnc_port': 5900}))
        self.svc = load_script('thinclient-enrol', {
            'THINCLIENT_ROOT': self.root, 'THINCLIENT_RUN': self.run, 'THINCLIENT_VAULT': self.vault,
            'THINCLIENT_DATA': self.data, 'THINCLIENT_BUILD_INFO': os.path.join(self.root, 'build.json'),
            'THINCLIENT_PAGES': os.path.join(self.root, 'pages'), 'THINCLIENT_TAILNET_CONF': self.conf,
            'THINCLIENT_CMDLINE': os.path.join(self.tmp, 'cmdline')})
        self.ran = []
        self.bundle = tcenrol.make_bundle('https://vpn.example.com/thinclient/settings/settings.json', KEYRING,
                                          login_server='https://vpn.example.com', name='Example Co')
        patches = [mock.patch.object(self.svc, 'mounted', lambda folder: folder in (self.vault, self.data)),
                   mock.patch.object(self.svc, 'open_vault', lambda: None),
                   mock.patch.object(self.svc, 'run', lambda args, **k: self.ran.append(args) or
                                     subprocess.CompletedProcess(args, 0, b'', b'')),
                   mock.patch.object(self.svc, 'has_network', lambda: True),
                   mock.patch.object(self.svc, 'fetch_bundle', lambda server: (b'{}', b'sig')),
                   mock.patch.object(self.svc, 'provisional_desk', lambda bundle: 'https://desk.example.com/'),
                   mock.patch.object(tcenrol, 'verify_signed', lambda data, sig, work: self.bundle)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_the_address_typed_keeps_nothing_and_asks_that_server_to_join(self):
        pending = self.svc.begin('https://VPN.example.com/')
        self.assertEqual(pending['server'], 'vpn.example.com')
        kept = json.loads(Path(self.run, tcenrol.PENDING_NAME).read_text())
        self.assertEqual((kept['login_server'], kept['desk']), ('https://vpn.example.com', 'https://desk.example.com/'))
        conf = json.loads(Path(self.conf).read_text())
        self.assertEqual(conf, {'login_server': 'https://vpn.example.com', 'hostname_prefix': 'thinclient',
                                'vnc_port': 5900}, 'only the server to join changes')
        self.assertFalse(os.path.exists(os.path.join(self.vault, tcenrol.FOLDER)), 'nothing kept before the approval')
        self.assertFalse(os.path.exists(os.path.join(self.root, tcenrol.KEYRING_FILE)), 'no key used before it')
        self.assertFalse(os.path.exists(os.path.join(self.root, tcenrol.SOURCE_FILE)), 'no settings before it')
        self.assertIn(['systemctl', '--no-block', 'start', 'thinclient-tailscaled.service',
                       'thinclient-tailnet.service'], self.ran)
        self.assertEqual(self.svc.page_status()['waiting'], 'vpn.example.com')

    def test_a_server_that_sends_its_pcs_elsewhere_is_refused_before_anything(self):
        self.bundle = tcenrol.make_bundle('https://vpn.example.com/thinclient/settings/settings.json', KEYRING,
                                          login_server='https://evil.example.net', name='Example Co')
        with self.assertRaises(tcenrol.EnrolError) as caught:
            self.svc.begin('vpn.example.com')
        self.assertEqual(caught.exception.code, 'other-login-server')
        self.assertFalse(os.path.exists(os.path.join(self.run, tcenrol.PENDING_NAME)))
        self.assertEqual(json.loads(Path(self.conf).read_text())['login_server'], '')
        self.assertEqual(self.ran, [], 'the private network is not started')

    def test_another_address_typed_drops_the_node_of_the_first(self):
        node = Path(self.vault, 'tailscale')
        node.mkdir()
        (node / 'tailscaled.state').write_text('{}')
        Path(self.vault, tcenrol.NODE_NAME).write_text(json.dumps({'login_server': 'https://wrong.example.org'}))
        self.svc.begin('vpn.example.com')
        self.assertFalse(node.exists())
        self.assertEqual(json.loads(Path(self.vault, tcenrol.NODE_NAME).read_text())['login_server'],
                         'https://vpn.example.com')

    def test_the_same_address_again_keeps_the_node_and_its_approval(self):
        node = Path(self.vault, 'tailscale')
        node.mkdir()
        (node / 'tailscaled.state').write_text('{}')
        Path(self.vault, tcenrol.NODE_NAME).write_text(json.dumps({'login_server': 'https://vpn.example.com'}))
        self.svc.begin('vpn.example.com')
        self.assertTrue((node / 'tailscaled.state').exists())

    def test_nothing_is_kept_until_the_pc_has_joined_that_server(self):
        self.svc.begin('vpn.example.com')
        with mock.patch.object(self.svc, 'joined', return_value=False), \
                mock.patch.object(self.svc, 'finish', side_effect=AssertionError('not before the approval')):
            self.assertEqual(self.svc.cmd_complete(), 0)
        self.assertTrue(os.path.exists(os.path.join(self.run, tcenrol.PENDING_NAME)), 'still waiting')
        self.assertFalse(os.path.exists(os.path.join(self.vault, tcenrol.FOLDER)))

    def test_without_a_first_approval_waiting_the_join_changes_nothing(self):
        with mock.patch.object(self.svc, 'joined', side_effect=AssertionError('not asked')):
            self.assertEqual(self.svc.cmd_complete(), 0)

    def test_a_server_that_cannot_be_reached_after_the_approval_is_tried_again_later(self):
        self.svc.begin('vpn.example.com')
        with mock.patch.object(self.svc, 'joined', return_value=True), mock.patch.object(self.svc.time, 'sleep'), \
                mock.patch.object(self.svc, 'finish', side_effect=tcenrol.EnrolError('unreachable')) as finish:
            self.assertEqual(self.svc.cmd_complete(), 1, 'the join fails, so systemd tries again')
        self.assertEqual(finish.call_count, self.svc.COMPLETE_TRIES)
        self.assertTrue(os.path.exists(os.path.join(self.run, tcenrol.PENDING_NAME)))

    def test_the_join_service_keeps_the_company_after_each_join(self):
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-tailnet.service').read_text(encoding='utf-8')
        self.assertIn('ExecStartPost=/usr/local/sbin/thinclient-enrol complete', unit)
        self.assertIn('Restart=on-failure', unit)

    def test_the_approval_page_names_the_company_server_typed(self):
        tailnet = load_script('thinclient-tailnet', {'THINCLIENT_RUN': self.run})
        self.svc.begin('vpn.example.com')
        self.assertEqual(tailnet.first_approval()['server'], 'vpn.example.com')
        page = tailnet.approval_page('ABCD EFGH', '', 'vpn.example.com')
        self.assertIn("your company administrator's approval", page)
        self.assertIn('<b>vpn.example.com</b>', page)
        self.assertIn('ABCD EFGH', page)
        self.assertIn('<b>&lt;x&gt;</b>', tailnet.approval_page('A', '', '<x>'))
        self.assertIn('This stick needs', tailnet.approval_page('A'), 'any other approval reads as before')


class Reset(unittest.TestCase):
    """The start menu's "Reset this thin client" (P235 follow-up, owner, 15 December 2026): the company goes, nothing
    else does."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root, self.run, self.vault, self.data = (os.path.join(self.tmp, d) for d in ('root', 'run', 'vault', 'data'))
        for d in (self.root, self.run, self.vault, self.data):
            os.makedirs(d)
        Path(self.root, 'build.json').write_text('{"universal": true}')
        Path(self.run, 'vault-status').write_text('open\n')
        self.svc = load_script('thinclient-enrol', {
            'THINCLIENT_ROOT': self.root, 'THINCLIENT_RUN': self.run, 'THINCLIENT_VAULT': self.vault,
            'THINCLIENT_DATA': self.data, 'THINCLIENT_BUILD_INFO': os.path.join(self.root, 'build.json'),
            'THINCLIENT_PAGES': os.path.join(self.root, 'pages'),
            'THINCLIENT_TAILNET_CONF': os.path.join(self.root, 'tailnet.json'),
            'THINCLIENT_CMDLINE': os.path.join(self.tmp, 'cmdline')})
        for p in (mock.patch.object(self.svc, 'mounted', lambda folder: folder in (self.vault, self.data)),
                  mock.patch.object(self.svc, 'open_vault', lambda: None)):
            p.start()
            self.addCleanup(p.stop)
        # a device of a company: its enrolment, node, Wi-Fi and the rest
        tcenrol.store(self.vault, json.dumps(tcenrol.make_bundle(
            'https://vpn.example.com/thinclient/settings/settings.json', KEYRING)).encode(), None,
            tcenrol.code_for(KEYRING), '', 'migrated')
        for rel in ('tailscale/tailscaled.state', 'wifi/networks.json', tcenrol.NODE_NAME):
            Path(self.vault, rel).parent.mkdir(parents=True, exist_ok=True)
            Path(self.vault, rel).write_text('x')
        for rel in ('settings/settings.json', 'settings/logo.svg', 'enrol-hint.json', 'tailnet-authkey',
                    'tailscale/tailscaled.state', 'live/filesystem.squashfs', 'live-b/filesystem.squashfs', 'grubenv',
                    'vault.img', 'vault-salt', 'support-log.jsonl', 'wifi-name'):
            Path(self.data, rel).parent.mkdir(parents=True, exist_ok=True)
            Path(self.data, rel).write_text('x')

    def ask_reset(self):
        Path(self.data, self.svc.RESET_MARK).write_text('{}')

    def test_without_the_mark_nothing_is_reset(self):
        with mock.patch.object(self.svc, 'migrate', return_value=False):
            self.svc.cmd_start()
        self.assertTrue(Path(self.vault, tcenrol.FOLDER).exists())
        self.assertFalse(os.path.exists(os.path.join(self.run, 'enrol-needed')))

    def test_the_company_goes_and_nothing_else(self):
        self.ask_reset()
        with mock.patch.object(self.svc, 'migrate', return_value=False):
            self.svc.cmd_start()
        for rel in (tcenrol.FOLDER, 'tailscale', tcenrol.NODE_NAME):
            self.assertFalse(Path(self.vault, rel).exists(), rel)
        for rel in ('settings', 'enrol-hint.json', 'tailnet-authkey', 'tailscale', self.svc.RESET_MARK):
            self.assertFalse(Path(self.data, rel).exists(), rel)
        self.assertTrue(Path(self.vault, 'wifi/networks.json').exists(), 'saved Wi-Fi networks stay')
        for rel in ('live/filesystem.squashfs', 'live-b/filesystem.squashfs', 'grubenv', 'vault.img', 'vault-salt',
                    'support-log.jsonl', 'wifi-name'):
            self.assertTrue(Path(self.data, rel).exists(), rel)
        self.assertTrue(Path(self.data, self.svc.RESET_DONE).exists())
        self.assertTrue(os.path.exists(os.path.join(self.run, 'enrol-needed')), 'the first-start page follows')
        self.assertFalse(os.path.exists(os.path.join(self.root, tcenrol.KEYRING_FILE)), 'no company key in use')

    def test_after_a_reset_the_earlier_system_is_never_taken_again(self):
        self.ask_reset()
        with mock.patch.object(self.svc, 'other_slot', side_effect=AssertionError('the other slot is not read')):
            self.svc.cmd_start()
            self.assertFalse(self.svc.migrate(self.vault))
        self.assertTrue(os.path.exists(os.path.join(self.run, 'enrol-needed')))

    def test_a_vault_that_did_not_open_keeps_the_mark_for_the_next_start(self):
        self.ask_reset()
        Path(self.run, 'vault-status').write_text('locked\n')
        self.assertTrue(self.svc.reset_if_asked())
        self.assertTrue(Path(self.data, self.svc.RESET_MARK).exists())
        self.assertFalse(Path(self.data, 'settings').exists())

    def test_the_menu_line_on_every_start_menu(self):
        # P296 (owner, 18 December 2026): a line of our own start menu (thinclient-menu), run in the same start with
        # tc_mode=reset; from a stick it resets the thin client installed on the PC (its TC_DATA named by tc_data=)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_thinclient_menu as menu_tests
        menu = menu_tests.load_menu()
        disk = menu.lines(menu_tests.found('disk'))
        self.assertIn(('Reset this thin client', ('tool', 'reset')), disk)
        here = menu.lines(menu_tests.found(installed=menu_tests.SETUP))
        self.assertIn(('Reset the installed thin client', ('tool', 'reset-installed')), here)
        self.assertNotIn('Reset', ' '.join(t for t, _ in menu.lines(menu_tests.found())), 'nothing installed')
        with mock.patch.object(menu, 'cmdline', return_value='boot=live tc_slot=B tc_menu=1'):
            self.assertEqual(menu.tool_cmdline('reset'),
                             'boot=live tc_slot=B tc_mode=reset systemd.unit=thinclient-install.target')
        import tcsdboot
        stick = tcsdboot.stick_entries({'slot': 'B'}, {'B': 'boot=live'}, 'Universal Client')
        self.assertNotIn('tc_mode=reset', ''.join(t for _, t in stick.values()), 'no longer a systemd-boot line')
        # P296: no longer a desktop GRUB line; P313: the stick layout on an old BIOS PC's own disk lists it again, and
        # so does the desktop's GRUB screen shown for a wait (21 December 2026)
        self.assertEqual((MODULE / 'templates' / 'desktop-grub.cfg').read_text(encoding='utf-8').count('tc_mode=reset'),
                         1)
        self.assertEqual((MODULE / 'templates' / 'stick-grub.cfg').read_text(encoding='utf-8').count('tc_mode=reset'), 1)

    def test_the_install_mode_hands_it_to_its_own_program(self):
        install = (SBIN / 'thinclient-install').read_text(encoding='utf-8')
        self.assertIn("if which == 'reset':", install)
        self.assertIn('subprocess.run([RESET])', install)
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-install.service').read_text(encoding='utf-8')
        self.assertIn('ConditionKernelCommandLine=|tc_mode=reset', unit)
        for path in (MODULE / 'rootfs/etc/systemd/system').iterdir():
            if path.is_file() and 'ConditionKernelCommandLine=!tc_mode=install' in path.read_text(encoding='utf-8'):
                self.assertIn('ConditionKernelCommandLine=!tc_mode=reset', path.read_text(encoding='utf-8'), path.name)
        self.assertIn('"$root/usr/local/sbin/thinclient-reset"', (MODULE / 'customize.sh').read_text(encoding='utf-8'))

    def program(self, cmdline):
        Path(self.tmp, 'cmdline').write_text(cmdline)
        return load_script('thinclient-reset', {'THINCLIENT_CMDLINE': os.path.join(self.tmp, 'cmdline')})

    def test_the_program_asks_for_reset_typed_and_leaves_only_the_mark(self):
        mod = self.program('boot=live tc_mode=reset systemd.unit=thinclient-install.target\n')
        self.assertEqual(mod.data_partition(), '/dev/disk/by-label/TC_DATA')
        target = os.path.join(self.tmp, 'mounted')
        os.makedirs(target)
        ran = []
        with mock.patch.object(mod.os.path, 'exists', return_value=True), mock.patch.object(mod, 'say'), \
                mock.patch.object(mod.tempfile, 'mkdtemp', return_value=target), \
                mock.patch.object(mod.shutil, 'rmtree'), \
                mock.patch.object(mod, 'run', lambda args, check=True: ran.append(args)):
            for word in ('reset', '', 'yes', 'Reset'):
                with mock.patch.object(mod, 'ask', return_value=word):
                    self.assertEqual(mod.main(), 1, word)
            self.assertEqual(ran, [], 'nothing mounted without RESET typed')
            with mock.patch.object(mod, 'ask', return_value='RESET'):
                self.assertEqual(mod.main(), 0)
        self.assertEqual(os.listdir(target), [mod.MARK])
        self.assertEqual(ran[0], ['mount', '-o', 'rw,nosuid,nodev,noexec', '/dev/disk/by-label/TC_DATA', target])
        self.assertEqual(ran[1], ['umount', target])

    def test_a_desktop_marks_its_own_data_partition_never_a_sticks(self):
        mod = self.program('boot=live tc_route=desktop tc_data=1A2B-3C4D tc_mode=reset\n')
        self.assertEqual(mod.data_partition(), '/dev/disk/by-uuid/1A2B-3C4D')
        self.assertEqual(mod.MARK, self.svc.RESET_MARK)

    def from_stick(self, way, code=0):
        """thinclient-reset under "Reset the installed thin client" (from a stick), with thinclient-menu
        update-for-reset answering way (exit code)."""
        mod = self.program('boot=live tc_data=1A2B-3C4D tc_mode=reset\n')
        target = os.path.join(self.tmp, 'mounted-' + (way or 'none') + str(code))
        os.makedirs(target)
        said, called = [], []

        def run(args, check=True):
            called.append(args)
            if args[0] == mod.MENU:
                return subprocess.CompletedProcess(args, code, way + '\n', '')
            return subprocess.CompletedProcess(args, 0, '', '')
        with mock.patch.dict(os.environ, {'THINCLIENT_SCREEN_TITLE': 'Reset the installed thin client'}), \
                mock.patch.object(mod.os.path, 'exists', return_value=True), \
                mock.patch.object(mod, 'say', lambda text='': said.append(text)), \
                mock.patch.object(mod, 'ask', return_value='RESET'), \
                mock.patch.object(mod.tempfile, 'mkdtemp', return_value=target), \
                mock.patch.object(mod.shutil, 'rmtree'), \
                mock.patch.object(mod, 'run', run), \
                mock.patch.object(mod.subprocess, 'run', run):
            result = mod.main()
        return mod, result, said, os.listdir(target), called

    def test_from_a_stick_an_older_installed_version_gets_this_version_to_do_the_reset(self):
        # Owner, 20 December 2026 ("go"): 20261214 does not know the mark; the stick's version goes in and does it
        mod, result, said, left, called = self.from_stick('sealed')
        self.assertEqual(result, 0)
        self.assertEqual(left, [mod.MARK], 'the mark stays for the new version')
        self.assertIn([mod.MENU, 'update-for-reset'], called)
        self.assertEqual(said[-2:], [mod.UPDATING, mod.DONE_TWICE])
        mod, result, said, left, _ = self.from_stick('trial')
        self.assertEqual((result, said[-1]), (0, 'Done. The PC restarts now; the company is removed at this start, and '
                                                 'the first-start page follows.'))
        mod, result, said, left, _ = self.from_stick('not needed')
        self.assertEqual((result, left), (0, [mod.MARK]), 'a version that knows the mark does it itself')

    def test_from_a_stick_a_reset_that_cannot_be_done_takes_its_mark_away(self):
        mod, result, said, left, _ = self.from_stick('', code=1)
        self.assertEqual(result, 1)
        self.assertEqual(left, [], 'nothing changed: the mark is taken away again')
        self.assertEqual(said[-1], mod.NOT_DONE)
        source = (SBIN / 'thinclient-reset').read_text(encoding='utf-8')
        for name in ('DONE_TWICE =', 'NOT_DONE ='):
            block = source[source.index(name):]
            self.assertIn('# agreed, 20 December 2026', block[:block.index('\n\n') if '\n\n' in block else 400][:400],
                          name)
        menu = load_script('thinclient-menu', {'THINCLIENT_LIB': str(MODULE / 'rootfs/usr/local/lib/thinclient')})
        self.assertEqual(mod.UPDATING, menu.UPDATING, 'the agreed text, the same words')

    def test_on_the_pc_itself_nothing_is_written_but_the_mark(self):
        mod = self.program('boot=live tc_mode=reset\n')
        called = []
        with mock.patch.object(mod, 'installed_takes_it', lambda: called.append('menu')):
            target = os.path.join(self.tmp, 'own')
            os.makedirs(target)
            with mock.patch.object(mod.os.path, 'exists', return_value=True), mock.patch.object(mod, 'say'), \
                    mock.patch.object(mod, 'ask', return_value='RESET'), \
                    mock.patch.object(mod.tempfile, 'mkdtemp', return_value=target), \
                    mock.patch.object(mod.shutil, 'rmtree'), \
                    mock.patch.object(mod, 'run', lambda args, check=True: None):
                self.assertEqual(mod.main(), 0)
        self.assertEqual(called, [], 'no update from a start of the PC itself')


@unittest.skipUnless(HAVE_GPG, 'needs gpg and gpgv')
class OneCodeSigned(unittest.TestCase):
    """The one-code flow with real signatures: company A and company B, each with its own key."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.home_a, cls.home_b = os.path.join(cls.tmp, 'a'), os.path.join(cls.tmp, 'b')
        cls.key_a = make_key(cls.home_a, 'company A settings (test)')
        cls.key_b = make_key(cls.home_b, 'company B settings (test)')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work, True)
        self.root, self.run, self.vault = (os.path.join(self.work, d) for d in ('root', 'run', 'vault'))
        for d in (self.root, self.run, self.vault):
            os.makedirs(d)
        Path(self.root, 'build.json').write_text('{"universal": true}')
        Path(self.run, 'vault-status').write_text('open\n')
        self.svc = load_script('thinclient-enrol', {
            'THINCLIENT_ROOT': self.root, 'THINCLIENT_RUN': self.run, 'THINCLIENT_VAULT': self.vault,
            'THINCLIENT_DATA': os.path.join(self.work, 'd'), 'THINCLIENT_BUILD_INFO': os.path.join(self.root, 'build.json'),
            'THINCLIENT_TAILNET_CONF': os.path.join(self.root, 'tailnet.json'),
            'THINCLIENT_PAGES': os.path.join(self.root, 'pages')})

    def signed(self, keyring, home, name, login_server='https://vpn.example.com'):
        b = tcenrol.make_bundle('https://vpn.example.com/thinclient/settings/settings.json', keyring,
                                login_server=login_server, name='Company')
        data = (json.dumps(b, indent=2) + '\n').encode()
        return {'https://vpn.example.com/thinclient/settings/enrol.json': data,
                'https://vpn.example.com/thinclient/settings/enrol.json.sig': gpg_sign(home, name, data)}

    @contextlib.contextmanager
    def device(self, served, joined=True):
        def fetch(url, limit):
            if url not in served:
                raise tcenrol.EnrolError('not-found', '404')
            return served[url]
        with mock.patch.object(self.svc, 'mounted', lambda folder: folder == self.vault), \
                mock.patch.object(self.svc, 'open_vault', lambda: None), \
                mock.patch.object(self.svc, 'has_network', lambda: True), \
                mock.patch.object(self.svc, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, b'', b'')), \
                mock.patch.object(self.svc, 'joined', lambda login: joined), \
                mock.patch.object(self.svc, 'fetch', fetch):
            yield

    def test_the_key_is_pinned_after_the_approval(self):
        served = self.signed(self.key_a, self.home_a, 'company A settings (test)')
        with self.device(served):
            self.svc.begin('vpn.example.com')
            self.assertFalse(os.path.exists(os.path.join(self.root, tcenrol.KEYRING_FILE)), 'not before the approval')
            self.assertEqual(self.svc.cmd_complete(), 0)
        self.assertEqual(Path(self.root, tcenrol.KEYRING_FILE).read_bytes(), self.key_a)
        bundle, info, _logo = tcenrol.load(self.vault, self.work)
        self.assertEqual((info['source'], info['server'], info['code']),
                         ('approved', 'vpn.example.com', tcenrol.code_for(self.key_a)))
        self.assertFalse(os.path.exists(os.path.join(self.run, tcenrol.PENDING_NAME)))
        self.assertFalse(os.path.exists(os.path.join(self.run, 'enrol-needed')))

    def test_a_key_changed_while_the_pc_waited_is_not_kept(self):
        with self.device(self.signed(self.key_a, self.home_a, 'company A settings (test)')):
            self.svc.begin('vpn.example.com')
        with self.device(self.signed(self.key_b, self.home_b, 'company B settings (test)')):
            self.assertEqual(self.svc.cmd_complete(), 0)
        self.assertIsNone(tcenrol.load(self.vault, self.work))
        self.assertFalse(os.path.exists(os.path.join(self.root, tcenrol.KEYRING_FILE)))
        self.assertEqual(self.svc.page_status()['error'], tcenrol.REFUSALS['key-changed'])
        self.assertEqual(json.loads(Path(self.root, 'tailnet.json').read_text())['login_server'], '',
                         'the PC leaves that private network')

    def test_a_bundle_not_signed_by_its_own_key_is_refused_at_once(self):
        served = self.signed(self.key_a, self.home_a, 'company A settings (test)')
        served['https://vpn.example.com/thinclient/settings/enrol.json.sig'] = gpg_sign(
            self.home_b, 'company B settings (test)', served['https://vpn.example.com/thinclient/settings/enrol.json'])
        with self.device(served), self.assertRaises(tcenrol.EnrolError) as caught:
            self.svc.begin('vpn.example.com')
        self.assertEqual(caught.exception.code, 'bad-signature')
        self.assertFalse(os.path.exists(os.path.join(self.run, tcenrol.PENDING_NAME)))

    def test_a_pc_enrolled_with_a_code_keeps_its_company(self):
        served = self.signed(self.key_a, self.home_a, 'company A settings (test)')
        data = served['https://vpn.example.com/thinclient/settings/enrol.json']
        sig = served['https://vpn.example.com/thinclient/settings/enrol.json.sig']
        tcenrol.store(self.vault, data, sig, tcenrol.code_for(self.key_a), 'vpn.example.com', 'enrolled')
        with self.device({}), mock.patch.object(self.svc, 'migrate', side_effect=AssertionError('not asked')):
            self.svc.cmd_start()
            self.assertEqual(self.svc.cmd_complete(), 0)
        self.assertEqual(Path(self.root, tcenrol.KEYRING_FILE).read_bytes(), self.key_a)
        self.assertFalse(os.path.exists(os.path.join(self.run, 'enrol-needed')), 'no first-start page, no new code')
        self.assertEqual(tcenrol.runtime_info(self.root)['source'], 'enrolled')


if __name__ == '__main__':
    unittest.main()
