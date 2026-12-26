"""The thin client's speaker, microphone and camera (owner, 22 December 2026: "make sure cam, mic, speaker work. we might
use matrix voice calls and video conference in future"; "give speaker icon to left of time / with dropdown volume ctrl
with zero as mute").

| Situation | What happens |
| The Desk asks for the level | thinclient-consent-host asks thinclient-sound; the speaker shows only when a card answers |
| The person moves the slider | the level is set on the card (the desk's own card in a desk VM) and kept on TC_DATA |
| 0 | the card's playback switch goes off (mute) |
| A start, or a sound card that comes or goes | the stored level again, the other playback controls and the microphone on |
| No sound card, no service (an older image) | {"available": false}: no speaker on the Desk |

The image's own files are imported for real; ALSA is faked. Written with AI assistance.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import tcsettings  # noqa: E402
import tcsound  # noqa: E402
import thinclient as tc  # noqa: E402


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class FakeMixer:
    """A card with the controls given: {name: {'vol': raw, 'on': bool, 'range': (lo, hi), 'cap': bool}}."""
    cards = []

    def __init__(self, controls):
        self.controls = controls
        self.closed = False
        self.opened_up = None

    def close(self):
        self.closed = True

    def main(self):
        for name in tcsound.MAIN:
            if name in self.controls and not self.controls[name].get('cap'):
                return name, name
        return None, None

    def set_level(self, elem, level):
        lo, hi = self.controls[elem]['range']
        self.controls[elem]['vol'] = tcsound.Mixer.raw(lo, hi, level)
        self.controls[elem]['on'] = level > 0

    def get_level(self, elem, near=None):
        c = self.controls[elem]
        lo, hi = c['range']
        if c['on'] and near and c['vol'] == tcsound.Mixer.raw(lo, hi, near):
            return near
        return 0 if not c['on'] else tcsound.clamp((c['vol'] - lo) * 100 / (hi - lo))

    def open_up(self, main_name):
        self.opened_up = main_name


class Levels(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, 'sound.json')
        self.card = {'Master': {'vol': 0, 'on': False, 'range': (0, 87)}, 'PCM': {'vol': 0, 'on': True, 'range': (0, 255)}}
        self.mixers = []

        def opener():
            m = FakeMixer(self.card)
            self.mixers.append(m)
            return m
        self.sound = tcsound.Sound(mixer=opener, path=self.path)

    def test_the_default_until_the_person_sets_one(self):
        self.assertEqual(self.sound.level, tcsound.DEFAULT_LEVEL)
        self.assertTrue(self.sound.apply(fresh=True))
        self.assertEqual(self.mixers[-1].opened_up, 'Master', 'the other controls and the microphone are turned on')
        self.assertEqual(self.sound.get(), {'available': True, 'level': tcsound.DEFAULT_LEVEL},
                         'a card with 87 steps reads back the level set, not 69')
        self.assertTrue(all(m.closed for m in self.mixers))
        self.card['Master']['vol'] = 20
        self.assertEqual(self.sound.get()['level'], 23, 'another program changed it: the level of the card itself')

    def test_set_keeps_it_on_the_pc_and_zero_is_mute(self):
        self.assertEqual(self.sound.answer({'set': 35}), {'ok': True, 'available': True, 'level': 35})
        self.assertEqual(json.load(open(self.path, encoding='utf-8')), {'level': 35})
        self.assertEqual(tcsound.Sound(mixer=lambda: FakeMixer(self.card), path=self.path).level, 35, 'across restarts')
        self.sound.answer({'set': 0})
        self.assertFalse(self.card['Master']['on'], '0 turns the playback switch off')
        self.assertEqual(self.sound.answer({'get': True})['level'], 0)
        self.sound.answer({'set': 100})
        self.assertEqual(self.card['Master'], {'vol': 87, 'on': True, 'range': (0, 87)})

    def test_bad_levels_are_clamped_or_refused(self):
        self.assertEqual(self.sound.answer({'set': 250})['level'], 100)
        self.assertEqual(self.sound.answer({'set': -4})['level'], 0)
        self.assertEqual(self.sound.answer({'set': 'loud'})['error'], 'bad-level')
        self.assertEqual(self.sound.answer({'set': True})['error'], 'bad-level')
        self.assertEqual(self.sound.answer([1])['error'], 'bad-request')

    def test_no_card(self):
        def none():
            raise tcsound.AlsaError('no sound card')
        sound = tcsound.Sound(mixer=none, path=self.path)
        self.assertEqual(sound.get(), {'available': False, 'level': tcsound.DEFAULT_LEVEL})
        self.assertFalse(sound.apply(fresh=True))
        self.assertEqual(sound.answer({'set': 20}), {'ok': True, 'available': False, 'level': 20})

    def test_a_card_that_comes_later_gets_the_level(self):
        seen = iter(['', '', '0 [PCH ]: HDA-Intel', '0 [PCH ]: HDA-Intel', '0 [PCH ]: HDA-Intel\n1 [Headset ]: USB-Audio'])
        calls = []
        self.sound.apply = lambda fresh=False: calls.append(fresh) or True
        tcsound.watch(self.sound, sleep=lambda s: None, cards=lambda: next(seen), rounds=5)
        self.assertEqual(calls, [True, True], 'once when the card came, once when a headset came')

    def test_the_level_file_waits_for_the_data_partition(self):
        self.assertEqual(tcsound.state_path(self.tmp, '/run/thinclient'), os.path.join('/run/thinclient', 'sound.json'))
        self.assertEqual(tcsound.cards_seen(os.path.join(self.tmp, 'none')), '')
        cards = os.path.join(self.tmp, 'cards')
        Path(cards).write_text('--- no soundcards ---\n', encoding='utf-8')
        self.assertEqual(tcsound.cards_seen(cards), '')


class TheConsentHelper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.host = load('thinclient_consent_host_sound', RFS / 'usr/local/sbin/thinclient-consent-host')

    def test_no_service_means_no_speaker(self):
        answer = self.host.volume_answer({'type': 'volume'}, os.path.join(tempfile.mkdtemp(), 'sound.sock'))
        self.assertEqual(answer, {'type': 'volume', 'ok': False, 'available': False, 'level': 0})

    def test_a_bad_level_is_not_sent(self):
        self.assertFalse(self.host.volume_answer({'type': 'volume', 'level': 'x'})['ok'])
        self.assertFalse(self.host.volume_answer({'type': 'volume', 'level': True})['ok'])

    @unittest.skipUnless(hasattr(__import__('socket'), 'AF_UNIX') and os.name == 'posix', 'needs Unix sockets')
    def test_through_the_service(self):
        import socketserver
        import threading
        sound = load('thinclient_sound_srv', RFS / 'usr/local/sbin/thinclient-sound')
        folder = tempfile.mkdtemp()
        card = {'Master': {'vol': 0, 'on': True, 'range': (0, 100)}}
        s = tcsound.Sound(mixer=lambda: FakeMixer(card), path=os.path.join(folder, 'sound.json'))
        sock = os.path.join(folder, 'sound.sock')

        class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
            daemon_threads = True
        server = Server(sock, sound.make_handler(s, {os.getuid()}, threading.Lock()))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            self.assertEqual(self.host.volume_answer({'type': 'volume', 'level': 40}, sock),
                             {'type': 'volume', 'ok': True, 'available': True, 'level': 40})
            self.assertEqual(self.host.volume_answer({'type': 'volume'}, sock)['level'], 40)
        finally:
            server.shutdown()

    def test_the_extension_asks_for_the_desk_only(self):
        ext = RFS / 'usr/share/thinclient/consent-extension'
        background = (ext / 'background.js').read_text(encoding='utf-8')
        content = (ext / 'content.js').read_text(encoding='utf-8')
        self.assertIn("if (!port || !deskOrigin || origin !== deskOrigin || ('level' in msg && level === null)) { reply(null); return; }",
                      background)
        self.assertIn("if (e.source !== window || !d || d.type !== 'thinclient-volume-ask'", content)
        self.assertIn("elif isinstance(msg, dict) and msg.get('type') == 'volume':",
                      (RFS / 'usr/local/sbin/thinclient-consent-host').read_text(encoding='utf-8'))


class TheImage(unittest.TestCase):
    def test_sound_and_webcam_drivers_stay(self):
        drops = tc.check_profile({})['drop_module_dirs']
        self.assertNotIn('kernel/sound', drops)
        self.assertNotIn('kernel/drivers/media/usb', drops)
        self.assertFalse(any(d.startswith('kernel/drivers/media/usb/uvc') or d.endswith('/gspca') for d in drops))

    def test_laptop_microphones_have_their_driver_and_firmware(self):
        # owner, 22 December 2026 ("go as recommended"): the SOF DSP drivers (sound/soc), what they need (sound/hda/ext,
        # the SoundWire bus) and their firmware, so a newer laptop's built-in microphone has a driver
        s = tc.check_profile({})
        for kept in ('kernel/sound/soc', 'kernel/sound/soc/sof', 'kernel/sound/hda/ext', 'kernel/drivers/soundwire'):
            self.assertFalse(any(kept == d or kept.startswith(d + '/') for d in s['drop_module_dirs']), kept)
        self.assertIn('firmware-sof-signed', s['firmware_packages'])
        self.assertIn('firmware-sof-signed', tc.packages(s))
        self.assertEqual(tc.check_profile({'firmware_packages': ['firmware-sof-signed']})['firmware_packages'],
                         ['firmware-sof-signed'])

    def test_the_kiosk_plays_and_records_and_the_service_runs(self):
        text = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('groups=video,render,input,audio\n', text)
        self.assertIn('in_root systemctl enable thinclient-sound.service', text)
        self.assertIn('chmod 755 "$root/usr/local/sbin/thinclient-sound"', text)
        unit = (RFS / 'etc/systemd/system/thinclient-sound.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-sound serve', unit)

    def test_camera_and_microphone_for_our_own_sites_only(self):
        # review, 22 December 2026: the Desk's host and the chat's host, each exactly; no "[*.]", no other allowed host
        s = tcsettings.check({'desk_url': 'https://desk.example.com/', 'allowed_hosts': ['example.com', '*.example.org'],
                              'media': {'hosts': ['chat.example.org']}})
        policy = tcsettings.chromium_policy(s)
        want = ['https://desk.example.com', 'https://chat.example.org']
        self.assertEqual(policy['VideoCaptureAllowedUrls'], want)
        self.assertEqual(policy['AudioCaptureAllowedUrls'], want)
        self.assertFalse(any('[*.]' in u for u in policy['VideoCaptureAllowedUrls'] + policy['AudioCaptureAllowedUrls']))
        only_desk = tcsettings.chromium_policy(tcsettings.check({'desk_url': 'https://desk.example.com/'}))
        self.assertEqual(only_desk['VideoCaptureAllowedUrls'], ['https://desk.example.com'])
        self.assertEqual(tcsettings.chromium_policy(tcsettings.check({}))['AudioCaptureAllowedUrls'], [])
        web = tcsettings.web_policy(s)
        self.assertFalse(web['AudioCaptureAllowed'], 'the Web window (government sites) still has neither')
        self.assertFalse(web['VideoCaptureAllowed'])

    def test_screen_sharing_from_our_own_sites_in_the_desk_window_only(self):
        # P140 (owner, 25 December 2026): screen sharing in the Desk window, from the same sites as the camera; every
        # other page refused without a question; the Web window never.
        s = tcsettings.check({'desk_url': 'https://desk.example.com/', 'allowed_hosts': ['example.com', '*.example.org'],
                              'media': {'hosts': ['chat.example.org']}})
        policy = tcsettings.chromium_policy(s)
        self.assertIs(policy['ScreenCaptureAllowed'], False)
        self.assertEqual(policy['ScreenCaptureAllowedByOrigins'], ['https://desk.example.com', 'https://chat.example.org'])
        self.assertEqual(policy['ScreenCaptureAllowedByOrigins'], policy['VideoCaptureAllowedUrls'])
        for name in ('WindowCaptureAllowedByOrigins', 'TabCaptureAllowedByOrigins', 'SameOriginTabCaptureAllowedByOrigins'):
            self.assertNotIn(name, policy, 'no second list that would widen or bypass the one above')
        self.assertEqual(tcsettings.chromium_policy(tcsettings.check({}))['ScreenCaptureAllowedByOrigins'], [])
        web = tcsettings.web_policy(s)
        self.assertIs(web['ScreenCaptureAllowed'], False)
        self.assertFalse([k for k in web if k.endswith('CaptureAllowedByOrigins')])


    def test_camera_and_microphone_hosts_must_be_ours_and_exact(self):
        base = {'desk_url': 'https://desk.example.com/', 'allowed_hosts': ['example.com']}
        for bad in (['*.example.com'], ['[*.]example.com'], ['chat.example.net'], ['Chat.example.com'], [5],
                    ['https://chat.example.com'], ['x.example.com'] * 11, 'chat.example.com'):
            with self.assertRaises(tcsettings.SettingsError, msg=repr(bad)):
                tcsettings.check(dict(base, media={'hosts': bad}))
        self.assertEqual(tcsettings.check(dict(base, media={'hosts': ['chat.example.com']}))['media'],
                         {'hosts': ['chat.example.com']})
        # without allowed_hosts, the Desk's domain is ours (as check fills it in)
        tcsettings.check({'desk_url': 'https://desk.example.com/', 'media': {'hosts': ['chat.example.com']}})
        with self.assertRaises(tcsettings.SettingsError):
            tcsettings.check({'media': {'hosts': ['chat.example.com']}})        # no Desk: nothing is ours

    def test_left_out_of_the_signed_file_while_empty(self):
        profile = tc.merged({'desk_url': 'https://desk.example.com/'})
        out = tc.leave_out_defaults(tcsettings.check(tc.operational(profile)))
        self.assertNotIn('media', out)
        profile['media']['hosts'] = ['chat.example.com']
        out = tc.leave_out_defaults(tcsettings.check(tc.operational(profile)))
        self.assertEqual(out['media'], {'hosts': ['chat.example.com']})


if __name__ == '__main__':
    unittest.main()
