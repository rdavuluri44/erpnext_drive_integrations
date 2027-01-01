"""The thin client's settings from a signed file (P194; owner, 7 December 2026). A bad signature is refused; a missing
file keeps the last good copy; a changed Desk address reaches a running thin client within the set time; an
out-of-range value is refused; an older file never replaces a newer one; the image carries only the address and the
key. tcsettings, thinclient-settings, thinclient.py and sign_settings.py are used for real; the signatures are real
(gpg with a throwaway key); only the network fetch and systemctl are replaced. Written with AI assistance (Claude)."""
import base64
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
import tcsettings  # noqa: E402
import thinclient as tc  # noqa: E402
import sign_settings  # noqa: E402

# The thin client and CI run on Linux; Git for Windows' gpg wants its own path form, so these skip there.
HAVE_GPG = bool(shutil.which('gpg') and shutil.which('gpgv')) and os.name != 'nt'


def load_service(env):
    with mock.patch.dict(os.environ, env):
        loader = importlib.machinery.SourceFileLoader('thinclient_settings',
                                                      str(MODULE / 'rootfs/usr/local/sbin/thinclient-settings'))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    return module


def make_key(home, name):
    os.makedirs(home, mode=0o700, exist_ok=True)
    env = dict(os.environ, GNUPGHOME=home)
    subprocess.run(['gpg', '--batch', '--pinentry-mode', 'loopback', '--passphrase', '', '--quick-gen-key', name, 'ed25519', 'sign', 'never'],
                   env=env, check=True, capture_output=True)
    keyring = os.path.join(home, 'public.gpg')
    subprocess.run(['gpg', '--batch', '--yes', '--export', '--output', keyring, name], env=env, check=True,
                   capture_output=True)
    return keyring


class Checks(unittest.TestCase):
    def test_defaults_pass_and_every_range_is_enforced(self):
        self.assertEqual(tcsettings.check({})['settings_interval_minutes'], 5)
        for bad in ({'settings_interval_minutes': 0}, {'settings_interval_minutes': 61},
                    {'support': {'consent_timeout_seconds': 5}}, {'support': {'max_session_minutes': 1000}},
                    {'display_scale': 9}, {'desk_url': 'http://desk.example.com/'},
                    {'desk_url': 'https://desk.example.com/"; rm -rf /'}, {'tailnet': {'vnc_port': 41641}},
                    {'tailnet': {'login_server': 'https://vpn.example.com/path'}}, {'serial': -1}, {'unknown': 1},
                    {'printers': [{'name': 'P', 'address': 'not a host'}]}, {'update_url': 'ftp://x.example.com/'}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check(bad)

    def test_the_image_carries_only_the_address_and_the_key(self):
        profile = {'desk_url': 'https://desk.example.org/', 'printers': [{'name': 'Office', 'address': '192.0.2.21'}],
                   'tailnet': {'login_server': 'https://vpn.example.org'},
                   'settings': {'url': 'http://192.0.2.10:8090/thinclient/settings/settings.json',
                                'keyring_b64': 'bWFkZSB1cCBrZXlyaW5n'}}
        files = tc.rootfs_files(tc.check_profile(profile))
        for operational in ('etc/thinclient/desk-url', 'etc/thinclient/printers.conf', 'etc/thinclient/tailnet.json',
                            'etc/chromium/policies/managed/thinclient.json', 'etc/thinclient/browser-flags'):
            self.assertNotIn(operational, files)
        everything = ''.join(files.values())
        for value in ('desk.example.org', '192.0.2.21', 'vpn.example.org'):
            self.assertNotIn(value, everything, 'no operational value is written into the image')
        self.assertEqual(json.loads(files['etc/thinclient/settings-source.json']),
                         {'url': 'http://192.0.2.10:8090/thinclient/settings/settings.json'})
        with self.assertRaises(tc.ProfileError):   # an address without the key that signs it
            tc.check_profile({'settings': {'url': 'https://settings.example.com/settings.json'}})

    def test_the_spare_keys_go_into_the_same_keyrings(self):
        # P222, 11 December 2026: a spare public key for the updates and one for the settings; the image's keyring
        # holds both, so a signature by either is accepted.
        main, spare = base64.b64encode(b'key in use').decode(), base64.b64encode(b'spare key').decode()
        s = tc.check_profile({'update_url': 'https://updates.example.com/thinclient/',
                              'update_keyring_b64': main, 'update_spare_keyring_b64': spare,
                              'settings': {'url': 'https://settings.example.com/settings.json',
                                           'keyring_b64': main, 'spare_keyring_b64': spare}})
        # build.env as build.sh reads it (a quoted value may span lines: TC_SOURCES, TC_OWN_DEBS)
        import tcbase
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'build.env'
            path.write_text(tc.build_env(s, '20261211-test'), encoding='utf-8')
            env = tcbase.read_env(path)
        self.assertEqual(base64.b64decode(env['TC_UPDATE_KEYRING_B64']), b'key in usespare key')
        self.assertEqual(base64.b64decode(env['TC_SETTINGS_KEYRING_B64']), b'key in usespare key')
        self.assertEqual(tc.keyring_with_spare(main, ''), main, 'no spare: the keyring is unchanged')
        for bad in ({'update_spare_keyring_b64': spare},
                    {'settings': {'spare_keyring_b64': spare}},
                    {'update_keyring_b64': main, 'update_spare_keyring_b64': 'not base64!'}):
            with self.subTest(bad=bad), self.assertRaises(tc.ProfileError):
                tc.check_profile(bad)

    def test_a_signed_sites_list_allows_its_hosts_over_https_and_wss_only(self):
        # Owner, 19 December 2026 (WhatsApp Web keeps its session over wss://): the Web browser's policy made from the
        # signed settings carries each site host twice, https:// and wss://, and nothing wider.
        s = json.loads(json.dumps(tcsettings.DEFAULTS))
        s['web']['sites'] = [{'id': 'wa', 'name': 'WhatsApp', 'url': 'https://web.whatsapp.com/',
                              'hosts': ['web.whatsapp.com', 'whatsapp.net'], 'icon': ''}]
        allow = tcsettings.web_policy(s)['URLAllowlist']
        self.assertEqual(allow[:4], ['https://web.whatsapp.com', 'https://whatsapp.net', 'wss://web.whatsapp.com',
                                     'wss://whatsapp.net'])
        self.assertFalse([a for a in allow[4:] if a.startswith(('https://', 'wss://', 'ws://', 'http://'))])

    def test_the_image_has_the_signature_checker(self):
        # The first build with a signed settings file had no gpgv (only apt's method of that name): every signature
        # check would have failed. gpgv is a core package now.
        self.assertIn('gpgv', tc.packages(tc.check_profile({})))

    def test_the_settings_file_is_made_from_the_profile(self):
        s = tc.settings_file(tc.check_profile({'desk_url': 'https://desk.example.org/'}), 42)
        self.assertEqual((s['serial'], s['desk_url'], s['allowed_hosts']), (42, 'https://desk.example.org/',
                                                                            ['example.org']))
        self.assertNotIn('settings', s, 'the address and key are not in the file')


class RestartOrder(unittest.TestCase):
    """Desks start faster (owner, 21 December 2026): on a desk's first start its node name waited 1 min 35 s for the
    kiosk's and the printers' restarts, run one after another before the private network's."""

    def setUp(self):
        self.svc = load_service({})

    def test_the_private_network_restarts_first_and_nobody_waits_for_slow_units(self):
        self.assertEqual(self.svc.restart_order({'printers', 'kiosk', 'usb', 'tailnet', 'admin'}),
                         ['tailnet', 'admin', 'kiosk', 'printers', 'usb'])
        self.assertEqual(self.svc.restart_order({'kiosk', 'usb'}), ['kiosk', 'usb'])
        for group, unit in (('printers', 'thinclient-printers.service'), ('tailnet', 'thinclient-tailnet.service')):
            self.assertIn(['systemctl', '--no-block', 'restart', unit], self.svc.RESTART[group], group)
        # The kiosk only while it runs (23 December 2026: a restart under a desk PC's host screen restarted its desks).
        self.assertEqual(self.svc.RESTART['kiosk'], [['systemctl', '--no-block', 'try-restart', 'thinclient-kiosk.service']])
        self.assertIn(['systemctl', '--no-block', 'try-restart', 'thinclient-vnc.service'], self.svc.RESTART['tailnet'])
        # Nothing after the private network waits for a unit ordered after it (the support screen): a join waiting for
        # its approval would hold the rest of the round.
        for group, commands in self.svc.RESTART.items():
            for command in commands:
                if command[0] == 'systemctl' and command[-1] in ('thinclient-vnc.service', 'thinclient-tailnet.service'):
                    self.assertIn('--no-block', command, group)

    def test_the_round_restarts_in_that_order(self):
        calls = []
        with mock.patch.object(self.svc, 'fetch', lambda _u: (b'{}', b'sig')), \
                mock.patch.object(self.svc, 'load', lambda _d, _s: {'serial': 2}), \
                mock.patch.object(self.svc.tcsettings, 'newer', lambda _a, _b: True), \
                mock.patch.object(self.svc, 'keep', lambda *_a: None), \
                mock.patch.object(self.svc, 'install_logo', lambda *_a: False), \
                mock.patch.object(self.svc.tcsettings, 'apply', lambda *_a, **_k: {'printers', 'kiosk', 'tailnet'}), \
                mock.patch.object(self.svc, 'run_command', calls.append):
            self.svc.step({'url': 'x'}, 'folder', None)
        units = [c[-1] for c in calls if c[0] == 'systemctl' and 'daemon-reload' not in c]
        self.assertEqual(units[0], 'thinclient-tailnet.service')
        self.assertLess(units.index('thinclient-tailnet.service'), units.index('thinclient-kiosk.service'))


@unittest.skipUnless(HAVE_GPG, 'needs gpg and gpgv')
class Signed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, 'admin-gnupg')
        self.keyring = make_key(self.home, 'thin client settings (test)')
        self.root = os.path.join(self.tmp, 'root')
        self.data = os.path.join(self.tmp, 'data')
        self.run_dir = os.path.join(self.tmp, 'run')
        os.makedirs(os.path.join(self.root, 'etc/thinclient'))
        Path(self.root, 'etc/thinclient/settings-source.json').write_text(
            json.dumps({'url': 'http://192.0.2.10:8090/thinclient/settings/settings.json'}), encoding='utf-8')
        self.svc = load_service({'THINCLIENT_SETTINGS_SOURCE': os.path.join(self.root, 'etc/thinclient/settings-source.json'),
                                 'THINCLIENT_SETTINGS_KEYRING': self.keyring, 'THINCLIENT_ROOT': self.root,
                                 'THINCLIENT_RUN': self.run_dir, 'THINCLIENT_DATA': self.data,
                                 'THINCLIENT_BUILD_INFO': os.path.join(self.root, 'etc/thinclient/build.json')})
        self.served = {}

    def publish(self, serial, desk='https://desk.example.org/', home=None, **more):
        out = os.path.join(self.tmp, f'pub-{serial}-{len(self.served)}')
        profile = dict({'desk_url': desk}, **more)
        settings = sign_settings.make(profile, serial)
        key = 'thin client settings (test)' if home is None else 'someone else'
        sign_settings.sign(settings, key, out, home or self.home)
        self.served = {'data': Path(out, 'settings.json').read_bytes(), 'sig': Path(out, 'settings.json.sig').read_bytes()}

    def fetch(self, _url):
        return (self.served['data'], self.served['sig']) if self.served else None

    def test_published_files_readable_by_the_web_server(self):
        # The web server reads them under another user: 0644, whatever the umask, for the settings and the signature.
        old = os.umask(0o077)
        try:
            out = os.path.join(self.tmp, 'pub-mode')
            sign_settings.sign(sign_settings.make({'desk_url': 'https://desk.example.org/'}, 1),
                               'thin client settings (test)', out, self.home)
            sign_settings.sign({'format': 1}, 'thin client settings (test)', out, self.home, name='enrol.json')
        finally:
            os.umask(old)
        for name in ('settings.json', 'settings.json.sig', 'enrol.json', 'enrol.json.sig'):
            self.assertEqual(os.stat(os.path.join(out, name)).st_mode & 0o777, 0o644, name)

    def step(self, current):
        with mock.patch.object(self.svc, 'fetch', self.fetch), mock.patch.object(self.svc, 'run_command') as run:
            result = self.svc.step({'url': 'x'}, self.svc.keep_dir(), current)
        return result, [c.args[0] for c in run.call_args_list]

    def desk(self):
        return Path(self.root, 'etc/thinclient/desk-url').read_text(encoding='utf-8').strip()

    def test_a_good_file_is_applied_and_kept(self):
        self.publish(10)
        current, _ = self.step(None)
        self.assertEqual(current['serial'], 10)
        self.assertEqual(self.desk(), 'https://desk.example.org/')
        self.assertTrue(Path(self.data, 'settings', 'settings.json.sig').exists(), 'the last good copy is kept')

    def test_a_bad_signature_is_refused(self):
        other = os.path.join(self.tmp, 'other-gnupg')
        make_key(other, 'someone else')
        self.publish(10, home=other)
        current, restarts = self.step(None)
        self.assertIsNone(current)
        self.assertFalse(Path(self.root, 'etc/thinclient/desk-url').exists())
        self.served = dict(self.served, data=self.served['data'].replace(b'desk.example.org', b'evil.example.net'))
        self.publish(11)
        tampered = dict(self.served, data=self.served['data'].replace(b'desk.example.org', b'evil.example.net'))
        self.served = tampered
        self.assertIsNone(self.step(None)[0], 'a changed file with the old signature is refused')

    def test_a_missing_file_keeps_the_last_good_copy(self):
        self.publish(10)
        current, _ = self.step(None)
        self.served = {}
        still, _ = self.step(current)
        self.assertEqual(still['serial'], 10)
        self.assertEqual(self.svc.last_good(self.svc.keep_dir())['serial'], 10, 'the kept copy is read back at start')
        with mock.patch.object(self.svc, 'fetch', lambda _u: None):
            self.assertEqual(self.svc.main(['thinclient-settings', 'once']), 0)
        self.assertEqual(self.desk(), 'https://desk.example.org/')

    def test_a_changed_desk_address_reaches_a_running_client_within_the_interval(self):
        """The next fetch comes after settings_interval_minutes while no nudge was heard (P374: "Until LS_broadcast
        ships, the fetch stays every 5 minutes"); the PC looks for a nudge every 2 seconds meanwhile."""
        self.publish(10, settings_interval_minutes=5)
        current, _ = self.step(None)
        self.publish(11, desk='https://desk2.example.org/', settings_interval_minutes=5)
        sleeps, clock = [], [0.0]

        def sleep(seconds):
            sleeps.append(seconds)
            clock[0] += seconds
            if sum(sleeps) > 300:
                raise KeyboardInterrupt

        with mock.patch.object(self.svc, 'fetch', self.fetch), mock.patch.object(self.svc, 'run_command') as run, \
                mock.patch.object(self.svc.time, 'sleep', sleep), \
                mock.patch.object(self.svc.time, 'monotonic', lambda: clock[0]), \
                mock.patch.object(self.svc, 'NUDGE', os.path.join(self.tmp, 'no-nudge')), \
                mock.patch.object(self.svc, 'last_good', lambda _f: current):
            with self.assertRaises(KeyboardInterrupt):
                self.svc.main(['thinclient-settings', 'run'])
        self.assertEqual(set(sleeps), {self.svc.NUDGE_LOOK_SECONDS})
        self.assertEqual(sum(sleeps[:-1]), 300, 'the next fetch comes after settings_interval_minutes')
        self.assertEqual(self.desk(), 'https://desk2.example.org/')
        commands = [c.args[0] for c in run.call_args_list]
        self.assertIn(['systemctl', '--no-block', 'try-restart', 'thinclient-kiosk.service'], commands)
        # 23 December 2026: a plain restart started the kiosk under a desk PC's host screen and its desks restarted.
        self.assertFalse([c for c in commands if 'thinclient-kiosk.service' in c and 'try-restart' not in c])
        self.assertFalse([c for c in commands if any('thinclient-desk' in str(a) or 'thinclient-host' == a for a in c)])

    def test_an_out_of_range_value_is_refused_even_when_signed(self):
        self.publish(10)
        good, _ = self.step(None)
        data = json.loads(self.served['data'])
        data['serial'] = 11
        data['support']['consent_timeout_seconds'] = 1
        raw = json.dumps(data).encode()
        src = os.path.join(self.tmp, 'raw.json')
        Path(src).write_bytes(raw)
        subprocess.run(['gpg', '--batch', '--yes', '--local-user', 'thin client settings (test)', '--detach-sign',
                        '--output', src + '.sig', src], env=dict(os.environ, GNUPGHOME=self.home), check=True,
                       capture_output=True)
        self.served = {'data': raw, 'sig': Path(src + '.sig').read_bytes()}
        still, _ = self.step(good)
        self.assertEqual(still['serial'], 10, 'a signed file with a value out of range is not applied')

    def serve_raw(self, settings, key='thin client settings (test)', home=None):
        raw = json.dumps(settings).encode()
        src = os.path.join(self.tmp, f'raw-{len(raw)}-{key[:4]}.json')
        Path(src).write_bytes(raw)
        subprocess.run(['gpg', '--batch', '--yes', '--local-user', key, '--detach-sign', '--output', src + '.sig', src],
                       env=dict(os.environ, GNUPGHOME=home or self.home), check=True, capture_output=True)
        self.served = {'data': raw, 'sig': Path(src + '.sig').read_bytes()}

    def test_a_file_for_a_newer_version_is_applied_without_its_new_parts(self):
        # P222, 11 December 2026: a thin client takes a signed file written for a newer version: the parts it does not
        # know are left out and named in the log (and so in the support report); before, the whole file was refused.
        self.serve_raw({'serial': 7, 'desk_url': 'https://desk.example.org/', 'web2': {'sites': []},
                        'support': {'report_minutes': 30, 'future_switch': True},
                        'printers': [{'name': 'Office', 'address': '192.0.2.9', 'tray': 2}]})
        with mock.patch.object(self.svc, 'log') as log:
            current, _ = self.step(None)
        self.assertEqual(current['serial'], 7)
        self.assertEqual(self.desk(), 'https://desk.example.org/')
        self.assertEqual(current['support']['report_minutes'], 30)
        self.assertNotIn('web2', current)
        self.assertNotIn('future_switch', current['support'])
        self.assertNotIn('tray', current['printers'][0])
        lines = [c.args[0] for c in log.call_args_list]
        self.assertIn('serial 7: left out settings this version does not know: printers[0].tray, support.future_switch, '
                      'web2', lines)

    def test_an_old_style_file_still_applies_and_names_nothing(self):
        self.serve_raw({'serial': 6, 'desk_url': 'https://desk.example.org/', 'boot_server': ''})
        with mock.patch.object(self.svc, 'log') as log:
            current, _ = self.step(None)
        self.assertEqual(current['serial'], 6)
        self.assertFalse([c for c in log.call_args_list if 'left out' in c.args[0]])

    def test_a_known_value_out_of_range_is_still_refused_beside_unknown_parts(self):
        self.serve_raw({'serial': 8, 'desk_url': 'https://desk.example.org/', 'web2': {},
                        'settings_interval_minutes': 0})
        self.assertIsNone(self.step(None)[0])
        self.serve_raw({'serial': 9, 'desk_url': 'https://desk.example.org/', 'support': 'not an object'})
        self.assertIsNone(self.step(None)[0], 'a known group of the wrong type is still refused')

    def test_the_signing_tool_and_the_profile_stay_strict(self):
        with self.assertRaises(tcsettings.SettingsError):
            tcsettings.check({'web2': {}})
        with self.assertRaises(tcsettings.SettingsError):
            tcsettings.check({'support': {'future_switch': True}})

    def test_a_file_signed_with_the_spare_key_is_accepted(self):
        # P222: the image's keyring holds the key in use and a spare (thinclient.keyring_with_spare); either signs.
        spare_home = os.path.join(self.tmp, 'spare-gnupg')
        spare = make_key(spare_home, 'thin client settings (spare)')
        both = os.path.join(self.tmp, 'both.gpg')
        Path(both).write_bytes(base64.b64decode(tc.keyring_with_spare(
            base64.b64encode(Path(self.keyring).read_bytes()).decode(),
            base64.b64encode(Path(spare).read_bytes()).decode())))
        stranger_home = os.path.join(self.tmp, 'stranger-gnupg')
        make_key(stranger_home, 'someone else')
        with mock.patch.object(self.svc, 'KEYRING', both):
            self.serve_raw({'serial': 12, 'desk_url': 'https://desk.example.org/'})
            self.assertEqual(self.step(None)[0]['serial'], 12, 'the key in use still signs')
            self.serve_raw({'serial': 13, 'desk_url': 'https://desk.example.org/'}, 'thin client settings (spare)',
                           spare_home)
            self.assertEqual(self.step(None)[0]['serial'], 13, 'the spare signs too')
            self.serve_raw({'serial': 14, 'desk_url': 'https://desk.example.org/'}, 'someone else', stranger_home)
            self.assertIsNone(self.step(None)[0], 'a key in neither place is refused')

    def test_an_older_file_never_replaces_a_newer_one(self):
        self.publish(20)
        current, _ = self.step(None)
        self.publish(19, desk='https://old.example.org/')
        still, _ = self.step(current)
        self.assertEqual(still['serial'], 20)
        self.assertEqual(self.desk(), 'https://desk.example.org/')


if __name__ == '__main__':
    unittest.main()
