"""Touchpads as on Windows (P247; owner, 14 December 2026): tap to click and "natural" two-finger scrolling from the
signed settings (touchpad.tap, touchpad.scroll), the touchpad ignored while typing, mice never touched. Set in sway by
tctouchpad at every sway start and again, without a restart, when a new signed file changes them. tcsettings,
thinclient.py, sign_settings.py, thinclient-settings and tctouchpad are used for real; only swaymsg, the network fetch
and systemctl are replaced (the signed round trip uses real gpg signatures where gpg is installed).
Written with AI assistance (Claude)."""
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
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
import tcsettings  # noqa: E402
import thinclient as tc  # noqa: E402
import sign_settings  # noqa: E402

CONFIG = RFS / 'usr/share/thinclient/sway/config'
TOOL = '/usr/local/lib/thinclient/tctouchpad'
SOCK = '/run/thinclient-sway/ipc.sock'
HAVE_GPG = bool(shutil.which('gpg') and shutil.which('gpgv')) and os.name != 'nt'
DEFAULT_COMMANDS = ['input type:touchpad tap enabled', 'input type:touchpad tap_button_map lrm',
                    'input type:touchpad natural_scroll enabled', 'input type:touchpad dwt enabled']


def load(name, path, env=None):
    with mock.patch.dict(os.environ, dict(env or {}, THINCLIENT_LIB=str(LIB))):
        loader = importlib.machinery.SourceFileLoader(name, str(path))
        spec = importlib.util.spec_from_loader(name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    return module


def config_lines():
    return [line.strip() for line in CONFIG.read_text(encoding='utf-8').splitlines()
            if line.strip() and not line.strip().startswith('#')]


class Settings(unittest.TestCase):
    def test_defaults_in_one_place(self):
        self.assertEqual(tcsettings.DEFAULTS['touchpad'], {'tap': True, 'scroll': 'natural'})
        self.assertEqual(tcsettings.check({})['touchpad'], {'tap': True, 'scroll': 'natural'})
        self.assertEqual(tc.DEFAULTS['touchpad'], tcsettings.DEFAULTS['touchpad'], 'the profile takes tcsettings\'')
        self.assertEqual(tc.check_profile({})['touchpad'], {'tap': True, 'scroll': 'natural'})

    def test_ranges_are_checked_on_save(self):
        for bad in ({'tap': 'yes'}, {'tap': 1}, {'tap': None}, {'scroll': 'reverse'}, {'scroll': ''},
                    {'scroll': True}, {'speed': 3}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'touchpad': bad})
            with self.assertRaises(tc.ProfileError, msg=bad):
                tc.check_profile({'touchpad': bad})
            with self.assertRaises(tc.ProfileError, msg=bad):   # the signing tool refuses it too
                sign_settings.make({'touchpad': bad}, 1)
        with self.assertRaises(tcsettings.SettingsError):
            tcsettings.check({'touchpad': 'natural'})
        ok = tcsettings.check({'touchpad': {'tap': False, 'scroll': 'traditional'}})
        self.assertEqual(ok['touchpad'], {'tap': False, 'scroll': 'traditional'})
        self.assertEqual(tcsettings.check({'touchpad': {'tap': False}})['touchpad']['scroll'], 'natural')

    def test_the_signed_file_leaves_them_out_at_their_defaults(self):
        self.assertNotIn('touchpad', tc.settings_file(tc.check_profile({}), 3))
        self.assertNotIn('touchpad', sign_settings.make({'touchpad': {'tap': True, 'scroll': 'natural'}}, 3))
        self.assertEqual(sign_settings.make({'touchpad': {'tap': False}}, 3)['touchpad'], {'tap': False})
        self.assertEqual(sign_settings.make({'touchpad': {'scroll': 'traditional'}}, 3)['touchpad'],
                         {'scroll': 'traditional'})

    def test_an_image_without_p247_leaves_the_group_out(self):
        """P222: a thin client that does not know a group leaves it out and applies the rest of the file."""
        older = {k: v for k, v in tcsettings.DEFAULTS.items() if k != 'touchpad'}
        groups = tuple(g for g in tcsettings.GROUPS if g != 'touchpad')
        signed = sign_settings.make({'desk_url': 'https://desk.example.org/', 'touchpad': {'tap': False}}, 9)
        with mock.patch.object(tcsettings, 'DEFAULTS', older), mock.patch.object(tcsettings, 'GROUPS', groups):
            ignored = []
            s = tcsettings.merged(signed, ignored)
            self.assertEqual(ignored, ['touchpad'])
            self.assertEqual((s['serial'], s['desk_url']), (9, 'https://desk.example.org/'))
            with self.assertRaises(tcsettings.SettingsError):   # the signing tool and the profile stay strict
                tcsettings.merged(signed)

    def test_a_newer_touchpad_setting_is_left_out_not_refused(self):
        ignored = []
        s = tcsettings.check({'touchpad': {'tap': False, 'pressure': 3}}, ignored)
        self.assertEqual(ignored, ['touchpad.pressure'])
        self.assertFalse(s['touchpad']['tap'])


class Commands(unittest.TestCase):
    def test_the_defaults_are_windows_behaviour(self):
        self.assertEqual(tcsettings.touchpad_commands(tcsettings.check({})), DEFAULT_COMMANDS)

    def test_the_settings_turn_tap_and_natural_scrolling_off(self):
        lines = tcsettings.touchpad_commands(tcsettings.check({'touchpad': {'tap': False, 'scroll': 'traditional'}}))
        self.assertIn('input type:touchpad tap disabled', lines)
        self.assertIn('input type:touchpad natural_scroll disabled', lines)
        self.assertIn('input type:touchpad dwt enabled', lines, 'always ignored while typing')

    def test_touchpads_only_never_mice(self):
        for touchpad in ({}, {'tap': False, 'scroll': 'traditional'}):
            for line in tcsettings.touchpad_commands(tcsettings.check({'touchpad': touchpad})):
                self.assertTrue(line.startswith('input type:touchpad '), line)
                self.assertNotIn('pointer', line)

    def test_the_file_the_settings_become(self):
        files = tcsettings.files(tcsettings.check({'touchpad': {'scroll': 'traditional'}}))
        text, group = files['etc/thinclient/touchpad.json']
        self.assertEqual(group, 'touchpad')
        self.assertEqual(json.loads(text), {'tap': True, 'scroll': 'traditional'})


class SwayConfig(unittest.TestCase):
    def test_sway_runs_tctouchpad_at_every_start(self):
        lines = config_lines()
        self.assertIn('exec ' + TOOL, lines)
        self.assertTrue((LIB / 'tctouchpad').is_file())
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('chmod 755 "$root' + TOOL + '"', customize)

    def test_no_pointer_or_touchpad_values_are_fixed_in_the_config(self):
        # The touchpad's tap and scroll come from the signed settings (tctouchpad). The one fixed value is the pointer
        # speed (owner, 21 December 2026: "increase the mouse speed by lets say 25%", mice and touchpads, no setting).
        speed = ('input type:pointer pointer_accel 0.25', 'input type:touchpad pointer_accel 0.25')
        for line in config_lines():
            if line.startswith('input ') and line not in speed:
                self.assertTrue(line.startswith('input type:keyboard '), line)


class Tool(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.path = os.path.join(self.tmp, 'touchpad.json')
        self.tool = load('tctouchpad', LIB / 'tctouchpad', {'THINCLIENT_TOUCHPAD': self.path, 'SWAYSOCK': ''})

    def sent(self, returncode=0):
        calls = []

        def run(command, **_kw):
            calls.append(command)
            return subprocess.CompletedProcess(command, returncode, '', '')

        with mock.patch('sys.stderr'):
            self.assertEqual(self.tool.main(run), 0)
        return calls

    def test_without_the_file_the_defaults_apply(self):
        self.assertEqual(self.sent(), [['swaymsg', '-s', SOCK, '--', line] for line in DEFAULT_COMMANDS])

    def test_the_signed_values_are_sent_to_sway(self):
        Path(self.path).write_text(json.dumps({'tap': False, 'scroll': 'traditional'}), encoding='utf-8')
        lines = [c[-1] for c in self.sent()]
        self.assertIn('input type:touchpad tap disabled', lines)
        self.assertIn('input type:touchpad natural_scroll disabled', lines)

    def test_a_bad_file_falls_back_to_the_defaults(self):
        for text in ('not json', json.dumps({'tap': 'maybe'}), json.dumps(['x'])):
            Path(self.path).write_text(text, encoding='utf-8')
            self.assertEqual([c[-1] for c in self.sent()], DEFAULT_COMMANDS, text)

    def test_sway_not_running_is_not_an_error(self):
        self.assertEqual(len(self.sent(returncode=1)), len(DEFAULT_COMMANDS))

    def test_sways_own_socket_when_sway_runs_it(self):
        tool = load('tctouchpad_in_sway', LIB / 'tctouchpad', {'SWAYSOCK': '/run/other/ipc.sock'})
        self.assertEqual(tool.commands(tcsettings.check({}))[0][:3], ['swaymsg', '-s', '/run/other/ipc.sock'])


class LiveApply(unittest.TestCase):
    """A new signed file that changes only the touchpad runs tctouchpad and restarts nothing."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, 'root')
        os.makedirs(os.path.join(self.root, 'etc/thinclient'))
        self.svc = load('thinclient_settings_p247', RFS / 'usr/local/sbin/thinclient-settings',
                        {'THINCLIENT_ROOT': self.root, 'THINCLIENT_RUN': os.path.join(self.tmp, 'run'),
                         'THINCLIENT_DATA': os.path.join(self.tmp, 'data'),
                         'THINCLIENT_BUILD_INFO': os.path.join(self.root, 'etc/thinclient/build.json')})

    def step(self, candidate, current):
        with mock.patch.object(self.svc, 'fetch', lambda _u: (b'', b'')), \
                mock.patch.object(self.svc, 'load', lambda _d, _s: candidate), \
                mock.patch.object(self.svc, 'keep', lambda *_a: None), \
                mock.patch.object(self.svc, 'install_logo', lambda *_a, **_k: False), \
                mock.patch.object(self.svc, 'run_command') as run, mock.patch('builtins.print'):
            self.svc.step({'url': 'x'}, self.tmp, current)
        return [c.args[0] for c in run.call_args_list]

    def test_the_restart_table_names_the_tool(self):
        self.assertEqual(self.svc.RESTART['touchpad'], [[TOOL]])

    def test_a_touchpad_change_is_applied_at_once_without_a_kiosk_restart(self):
        desk = {'desk_url': 'https://desk.example.org/'}
        first = tcsettings.check(dict(desk, serial=1))
        self.step(first, None)
        self.assertEqual(json.loads(Path(self.root, 'etc/thinclient/touchpad.json').read_text(encoding='utf-8')),
                         {'tap': True, 'scroll': 'natural'})
        second = tcsettings.check(dict(desk, serial=2, touchpad={'tap': False}))
        commands = self.step(second, first)
        self.assertEqual(commands, [[TOOL]])
        self.assertFalse(json.loads(Path(self.root, 'etc/thinclient/touchpad.json').read_text(encoding='utf-8'))['tap'])
        self.assertEqual(self.step(tcsettings.check(dict(desk, serial=3, touchpad={'tap': False})), second), [],
                         'nothing changed: nothing sent')


@unittest.skipUnless(HAVE_GPG, 'needs gpg and gpgv')
class Signed(unittest.TestCase):
    """The whole way: the signing tool, a real signature, thinclient-settings, the live apply."""

    def test_a_signed_touchpad_change_reaches_a_running_client(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        home = os.path.join(tmp, 'gnupg')
        os.makedirs(home, mode=0o700)
        env = dict(os.environ, GNUPGHOME=home)
        subprocess.run(['gpg', '--batch', '--pinentry-mode', 'loopback', '--passphrase', '', '--quick-gen-key',
                        'touchpad test', 'ed25519', 'sign', 'never'], env=env, check=True, capture_output=True)
        keyring = os.path.join(home, 'public.gpg')
        subprocess.run(['gpg', '--batch', '--yes', '--export', '--output', keyring, 'touchpad test'], env=env,
                       check=True, capture_output=True)
        root = os.path.join(tmp, 'root')
        os.makedirs(os.path.join(root, 'etc/thinclient'))
        svc = load('thinclient_settings_p247_signed', RFS / 'usr/local/sbin/thinclient-settings',
                   {'THINCLIENT_SETTINGS_KEYRING': keyring, 'THINCLIENT_ROOT': root,
                    'THINCLIENT_RUN': os.path.join(tmp, 'run'), 'THINCLIENT_DATA': os.path.join(tmp, 'data'),
                    'THINCLIENT_BUILD_INFO': os.path.join(root, 'etc/thinclient/build.json')})
        served = {}

        def publish(serial, **more):
            out = os.path.join(tmp, f'pub-{serial}')
            sign_settings.sign(sign_settings.make(dict({'desk_url': 'https://desk.example.org/'}, **more), serial),
                               'touchpad test', out, home)
            served['pair'] = (Path(out, 'settings.json').read_bytes(), Path(out, 'settings.json.sig').read_bytes())

        def step(current):
            with mock.patch.object(svc, 'fetch', lambda _u: served['pair']), \
                    mock.patch.object(svc, 'run_command') as run, mock.patch('builtins.print'):
                result = svc.step({'url': 'x'}, svc.keep_dir(), current)
            return result, [c.args[0] for c in run.call_args_list]

        publish(10)
        current, _ = step(None)
        publish(11, touchpad={'scroll': 'traditional'})
        current, commands = step(current)
        self.assertEqual(current['touchpad'], {'tap': True, 'scroll': 'traditional'})
        self.assertEqual(commands, [[TOOL]])


if __name__ == '__main__':
    unittest.main()
