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

    def test_sound_starts_by_itself_on_our_own_pages_only(self):
        # owner, 1 January 2027: a call rings before the first click, on our own Desk and chat pages only
        s = tcsettings.check({'desk_url': 'https://desk.example.com/', 'allowed_hosts': ['example.com', '*.example.org'],
                              'media': {'hosts': ['chat.example.org']}})
        policy = tcsettings.chromium_policy(s)
        self.assertEqual(policy['AutoplayAllowlist'], ['https://desk.example.com', 'https://chat.example.org'])
        self.assertEqual(policy['AutoplayAllowlist'], policy['AudioCaptureAllowedUrls'])
        self.assertNotIn('AutoplayAllowed', policy, 'no general switch: every other page waits for a click')
        self.assertFalse(any('[*.]' in u or u == '*' for u in policy['AutoplayAllowlist']))
        self.assertEqual(tcsettings.chromium_policy(tcsettings.check({}))['AutoplayAllowlist'], [])
        web = tcsettings.web_policy(s)
        self.assertNotIn('AutoplayAllowlist', web)
        self.assertNotIn('AutoplayAllowed', web)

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


class FakeJacks:
    plugged = set()
    opened = 0

    def __init__(self):
        FakeJacks.opened += 1

    def on(self, name):
        return name in FakeJacks.plugged

    def close(self):
        pass


def card_folder(root, devices):
    """/proc/asound/card0 with the recording devices given: {number: id}."""
    for number, ident in devices.items():
        d = Path(root) / 'card0' / f'pcm{number}c'
        d.mkdir(parents=True)
        (d / 'info').write_text(f'card: 0\ndevice: {number}\nsubdevice: 0\nstream: CAPTURE\nid: {ident}\n'
                                f'name: \n', encoding='utf-8')
    (Path(root) / 'card0' / 'pcm0p').mkdir(parents=True, exist_ok=True)


class SharedSound(unittest.TestCase):
    """28 December 2026: one sound card for every program at once. The fault: on the owner's laptop the Desk's
    browser logged "PcmOpen: default, Device or resource busy"; ALSA has no definition for the SOF card
    (sof-hda-dsp), so "default" was the bare device, one stream at a time.

    | Situation | "default" plays to | records from |
    | Any card | dmix on card 0, device 0 (shared by the group audio) | dsnoop on device 0, a memory per user |
    | SOF laptop, nothing in the jack | the same | the built-in digital microphones (DMIC, device 6) |
    | SOF laptop, a headset plugged in | the same | device 0 (the headset), for streams opened from then on |
    | Personal (Guest) | no sound, as before (the owner's choice open; B: silent) | never |
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        FakeJacks.plugged = set()

    def test_playing_is_shared_by_the_audio_group_recording_per_user(self):
        conf = (RFS / 'etc/alsa/conf.d/60-thinclient-shared.conf').read_text(encoding='utf-8')
        self.assertIn('pcm.!default {\n\ttype asym\n\tplayback.pcm "thinclient_out"\n\tcapture.pcm "thinclient_in"', conf)
        speaker = conf.split('pcm.thinclient_speaker {', 1)[1].split('\n}\n', 1)[0]
        mic = conf.split('pcm.thinclient_mic {', 1)[1].split('\n}\n', 1)[0]
        self.assertIn('type dmix', speaker)
        self.assertIn('type dsnoop', mic)
        for part in (speaker, mic):
            self.assertIn('card 0\n', part)
            self.assertIn('device 0\n', part)
        self.assertIn('ipc_gid audio', speaker)
        self.assertIn('ipc_perm 0660', speaker)
        # review of 78004d75c: each user has a microphone memory of their own (no group, mode 0600)
        self.assertNotIn('ipc_gid', mic)
        self.assertIn('ipc_key_add_uid yes', mic)
        self.assertIn('ipc_perm 0600', mic)
        self.assertIn('ipc_key 5678293', speaker)
        self.assertIn(f'ipc_key {tcsound.MIC_IPC_KEY}', mic)
        text = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('ln -sfn /run/thinclient-sound/asound.conf "$root/etc/asound.conf"', text)
        self.assertEqual(tcsound.SOUND_RUN, '/run/thinclient-sound')

    def test_every_sandbox_sees_the_microphone_file(self):
        # the Web window hides /run/thinclient; the file lives in a folder of its own
        text = (RFS / 'etc/systemd/system/thinclient-web.service').read_text(encoding='utf-8')
        hidden = ' '.join(line for line in text.splitlines() if line.startswith('InaccessiblePaths='))
        self.assertNotIn('/run/thinclient-sound', hidden)
        self.assertIn('SupplementaryGroups=audio', text)
        service = (RFS / 'etc/systemd/system/thinclient-sound.service').read_text(encoding='utf-8')
        self.assertIn('RuntimeDirectory=thinclient-sound\n', service)
        self.assertIn('RuntimeDirectoryMode=0755\n', service)
        self.assertIn('RuntimeDirectoryPreserve=yes\n', service)

    def test_the_built_in_microphones_of_an_sof_laptop(self):
        card_folder(self.tmp, {0: 'HDA Analog (*)', 6: 'DMIC Raw (*)', 7: 'DMIC16kHz (*)'})
        self.assertEqual(tcsound.dmic_device(proc=self.tmp), 6)
        self.assertEqual(tcsound.mic_device(6, plugged=False), 6)
        self.assertEqual(tcsound.mic_device(6, plugged=True), 0)
        self.assertEqual(tcsound.mic_device(None, plugged=False), 0)
        other = tempfile.mkdtemp()
        card_folder(other, {0: 'ALC892 Analog'})
        self.assertIsNone(tcsound.dmic_device(proc=other))
        self.assertIsNone(tcsound.dmic_device(proc=os.path.join(self.tmp, 'none')))

    def test_the_file_replaces_the_microphone_only_for_another_device(self):
        zero = tcsound.asound_conf(0)
        self.assertNotIn('pcm.', zero)
        six = tcsound.asound_conf(6)
        self.assertIn('pcm.!thinclient_mic {\n\ttype dsnoop\n', six)
        self.assertIn(f'ipc_key {tcsound.MIC_IPC_KEY + 6}\n', six)
        self.assertIn('\t\t\tcard 0\n\t\t\tdevice 6\n', six)
        self.assertIn('ipc_key_add_uid yes\n\tipc_perm 0600\n', six)
        self.assertNotIn('ipc_gid', six)
        folder = os.path.join(self.tmp, 'run')
        self.assertTrue(tcsound.write_asound(six, folder))
        self.assertFalse(tcsound.write_asound(six, folder))        # unchanged: not written again
        self.assertEqual(Path(folder, 'asound.conf').read_text(encoding='utf-8'), six)

    def test_personal_gets_no_sound_device(self):
        # coordinator's review, 28 December 2026 (choice B, the owner's question open): Guest stays silent as today
        unit = (RFS / 'etc/systemd/system/thinclient-personal.service').read_text(encoding='utf-8')
        self.assertIn('DevicePolicy=closed\n', unit)
        self.assertEqual([line for line in unit.splitlines() if line.startswith('DeviceAllow=')],
                         ['DeviceAllow=char-drm rw'])
        self.assertFalse([line for line in unit.splitlines() if line.startswith('SupplementaryGroups=')])
        self.assertIn('\nPrivateIPC=yes\n', unit)        # its own System V memory: never the others' shared sound
        self.assertNotIn('char-alsa', unit)
        self.assertNotIn('/dev/snd', unit)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        line = next(x for x in customize.splitlines() if x.lstrip().startswith('--groups') and 'tcpersonal' in x)
        self.assertNotIn('audio', line)
        # nothing in the sound service sets the personal profile's devices
        code = (LIB / 'tcsound.py').read_text(encoding='utf-8') + \
            (RFS / 'usr/local/sbin/thinclient-sound').read_text(encoding='utf-8')
        self.assertNotIn('set-property', code)
        self.assertNotIn('thinclient-personal', code)

    def test_share_writes_only_what_changed(self):
        card_folder(self.tmp, {0: 'HDA Analog (*)', 6: 'DMIC Raw (*)'})
        logs = []
        folder = os.path.join(self.tmp, 'run')
        share = tcsound.Share(folder=folder, proc=self.tmp, jacks=FakeJacks, log=logs.append)
        share()
        path = Path(folder, 'asound.conf')
        self.assertIn('device 6', path.read_text(encoding='utf-8'))
        first = path.stat().st_mtime_ns
        share()
        self.assertEqual(path.stat().st_mtime_ns, first)            # nothing changed: not written again
        self.assertEqual(len(logs), 1)
        FakeJacks.plugged = {'Headset Mic Jack'}                    # a headset comes in
        share()
        self.assertNotIn('pcm.', path.read_text(encoding='utf-8'))
        FakeJacks.plugged = set()                                   # and goes again
        share()
        self.assertIn('device 6', path.read_text(encoding='utf-8'))
        self.assertTrue(any('microphone: device 6' in line for line in logs))

    def test_no_card_no_jack_reading(self):
        FakeJacks.opened = 0
        share = tcsound.Share(folder=os.path.join(self.tmp, 'run'), proc=self.tmp, jacks=FakeJacks)
        share()
        self.assertEqual(FakeJacks.opened, 0)                       # no DMIC: the jacks are not read
        self.assertIn('Device 0', Path(self.tmp, 'run', 'asound.conf').read_text(encoding='utf-8'))

    def test_share_survives_any_error(self):
        # review of bd3df34d4: its thread also sets the level again when a card comes, so no error may end it
        card_folder(self.tmp, {0: 'HDA Analog (*)', 6: 'DMIC Raw (*)'})

        class Broken:
            def __init__(self):
                raise ValueError('odd card')
        logs = []
        share = tcsound.Share(folder=os.path.join(self.tmp, 'run'), proc=self.tmp, jacks=Broken, log=logs.append)
        share()
        share()
        self.assertEqual(logs, ['microphone file: ValueError'])     # a lasting error: logged once, not every 5 s
        Broken.__init__ = lambda self: (_ for _ in ()).throw(OSError('gone'))
        share()
        self.assertEqual(logs, ['microphone file: ValueError', 'microphone file: OSError'])   # a new one is logged
        share.jacks = FakeJacks                                     # it works again
        share()
        self.assertTrue(logs[-1].startswith('microphone: device 6'))
        share.jacks = Broken
        share()
        self.assertEqual(logs[-1], 'microphone file: OSError')     # after a good round, the same error is new again

    def test_the_library_is_loaded_once(self):
        loads = []

        class Lib:
            def __getattr__(self, name):
                fn = lambda *a: 0               # noqa: E731
                setattr(self, name, fn)
                return fn
        real_cdll, real_cache = tcsound.ctypes.CDLL, list(tcsound._CTL_LIB)
        tcsound._CTL_LIB.clear()
        tcsound.ctypes.CDLL = lambda name: loads.append(name) or Lib()
        try:
            first = tcsound.ctl_lib()
            self.assertIs(tcsound.ctl_lib(), first)
            self.assertEqual(len(loads), 1)
        finally:
            tcsound.ctypes.CDLL = real_cdll
            tcsound._CTL_LIB[:] = real_cache

    def test_unused_shared_sound_memory_goes_at_the_kiosk_start(self):
        # review of 29 December 2026: an orphan key is removed, an attached one is kept; other programs' keys stay
        proc = os.path.join(self.tmp, 'sysvipc')
        os.makedirs(proc)
        head = '       key      shmid perms                  size  cpid  lpid nattch   uid   gid  cuid  cgid      atime\n'
        Path(proc, 'shm').write_text(head +
                                     '   5678293      10   660   4096 1 1 2 987 29 987 29 0\n'      # in use: kept
                                     '   5679302      11   600   4096 1 1 0 1000 1000 1000 1000 0\n'  # orphan: goes
                                     '   5679289      12   600   4096 1 1 1 987 987 987 987 0\n'   # in use: kept
                                     '    555555      13   600   4096 1 1 0 1000 1000 1000 1000 0\n',  # not ours
                                     encoding='ascii')
        Path(proc, 'sem').write_text('       key      semid perms      nsems   uid   gid  cuid  cgid      otime\n'
                                     '   5678293      20   660 1 987 29 987 29 0\n'        # its memory in use: kept
                                     '   5679302      21   600 1 1000 1000 1000 1000 0\n'  # its memory unused: goes
                                     '   5678300      22   600 1 1000 1000 1000 1000 0\n',  # no memory at all: goes
                                     encoding='ascii')
        self.assertEqual(tcsound.ipc_orphans(proc), [('shm', 11, 5679302), ('sem', 21, 5679302), ('sem', 22, 5678300)])
        removed, logs = [], []

        def remove(kind, ident):
            if ident == 22:
                raise OSError(1, 'Operation not permitted')
            removed.append((kind, ident))
        self.assertEqual(tcsound.clear_ipc_orphans(proc, remove=remove, log=logs.append), 2)
        self.assertEqual(removed, [('shm', 11), ('sem', 21)])
        self.assertIn('the unused shared sound sem 5678300 stays: Operation not permitted', logs)
        self.assertEqual(tcsound.ipc_orphans(os.path.join(self.tmp, 'none')), [])
        kiosk = (RFS / 'etc/systemd/system/thinclient-kiosk.service').read_text(encoding='utf-8')
        self.assertIn('\nExecStartPre=-+/usr/local/sbin/thinclient-sound clear\n', kiosk)
        self.assertLess(kiosk.index('thinclient-sound clear'), kiosk.index('ExecStart=/usr/bin/sway'))
        web = (RFS / 'etc/systemd/system/thinclient-web.service').read_text(encoding='utf-8')
        self.assertNotIn('RemoveIPC=', web)       # the Web window shares the sound: never its own removal
        self.assertIn("'clear'", (RFS / 'usr/local/sbin/thinclient-sound').read_text(encoding='utf-8'))

    def test_the_watch_runs_share_every_round(self):
        calls = []

        class S:
            def apply(self, fresh=False):
                return True
        tcsound.watch(S(), sleep=lambda s: None, cards=lambda: 'card', rounds=3, share=lambda: calls.append(1))
        self.assertEqual(len(calls), 3)

    def test_the_built_in_microphones_are_switched_on(self):
        self.assertIn('Dmic0', tcsound.CAPTURE)


if __name__ == '__main__':
    unittest.main()
