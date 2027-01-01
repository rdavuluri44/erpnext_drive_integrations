"""The monitor off and the power-off when idle (P251; owner, 14 December 2026): the two signed settings (defaults,
ranges, left out of the signed file at their defaults, ignored by older images), the decision (monitor off in a session
and at the sign-in page, power-off at the sign-in page only, never during an update, the notice in the last minute,
nothing when in doubt), the root service's rounds (sway commands, a recheck before acting, a kiosk restart, live
settings), the notice bar and the unit files. The image's own files are imported for real; sway, systemctl and the
clock are faked. The virtual PC check is in docs/guides/thin-clients.md, section 9. Written with AI assistance
(Claude)."""
import copy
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
import thinclient as tc  # noqa: E402
import tcpower  # noqa: E402
import tcsettings  # noqa: E402

DESK = 'https://desk.example.com/'


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


power_mod = load('thinclient_power', RFS / 'usr/local/sbin/thinclient-power')
bar_mod = load('tcpower_bar', LIB / 'tcpower-bar')
settings_mod = load('thinclient_settings_p251', RFS / 'usr/local/sbin/thinclient-settings')
DEFAULT = {'screen_off_minutes': 10, 'poweroff_minutes': 60}


class Settings(unittest.TestCase):
    def test_defaults_in_one_place_and_ranges(self):
        self.assertEqual(tcsettings.DEFAULTS['power'], DEFAULT)
        self.assertEqual(tc.DEFAULTS['power'], DEFAULT)
        self.assertEqual(tcsettings.check({'desk_url': DESK})['power'], DEFAULT)
        for bad in ({'screen_off_minutes': -1}, {'screen_off_minutes': 121}, {'screen_off_minutes': True},
                    {'screen_off_minutes': 1.5}, {'poweroff_minutes': -1}, {'poweroff_minutes': 1441},
                    {'poweroff_minutes': '60'}, {'sleep_minutes': 5}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'desk_url': DESK, 'power': bad})
        ok = tcsettings.check({'power': {'screen_off_minutes': 0, 'poweroff_minutes': 1440}})
        self.assertEqual(ok['power'], {'screen_off_minutes': 0, 'poweroff_minutes': 1440})
        with self.assertRaises(tc.ProfileError):
            tc.check_profile({'power': {'screen_off_minutes': 121}})
        with self.assertRaises(tc.ProfileError):
            tc.check_profile({'power': {'colour': 1}})

    def test_left_out_of_the_signed_file_at_their_defaults(self):
        self.assertNotIn('power', tc.settings_file(tc.check_profile({}), 3))     # images before P251 still take it
        signed = tc.settings_file(tc.check_profile({'power': {'poweroff_minutes': 0}}), 3)
        self.assertEqual(signed['power'], {'poweroff_minutes': 0})
        self.assertEqual(tcsettings.check(signed)['power'], {'screen_off_minutes': 10, 'poweroff_minutes': 0})

    def test_an_image_without_p251_ignores_the_group(self):
        # P222: a thin client leaves out names it does not know. An image built before P251 knows no "power" group.
        saved_defaults, saved_groups = tcsettings.DEFAULTS, tcsettings.GROUPS
        try:
            tcsettings.DEFAULTS = {k: v for k, v in copy.deepcopy(saved_defaults).items() if k != 'power'}
            tcsettings.GROUPS = tuple(g for g in saved_groups if g != 'power')
            ignored = []
            out = tcsettings.merged({'desk_url': DESK, 'power': {'poweroff_minutes': 30}}, ignored)
            self.assertEqual(ignored, ['power'])
            self.assertNotIn('power', out)
        finally:
            tcsettings.DEFAULTS, tcsettings.GROUPS = saved_defaults, saved_groups
        # and a newer key inside the group is left out, not refused, by this image
        ignored = []
        out = tcsettings.check({'power': {'poweroff_minutes': 30, 'wake_minutes': 5}}, ignored)
        self.assertEqual((ignored, out['power']['poweroff_minutes']), (['power.wake_minutes'], 30))

    def test_its_file_is_applied_live(self):
        s = tcsettings.check({'desk_url': DESK, 'power': {'screen_off_minutes': 5}})
        text, group = tcsettings.files(s)[tcsettings.POWER_FILE.lstrip('/')]
        self.assertEqual((json.loads(text), group), ({'screen_off_minutes': 5, 'poweroff_minutes': 60}, 'power'))
        self.assertEqual(settings_mod.RESTART['power'], [])     # nothing restarts: thinclient-power reads it each round
        with tempfile.TemporaryDirectory() as root:
            self.assertIn('power', tcsettings.apply(s, root))
            path = os.path.join(root, tcsettings.POWER_FILE.lstrip('/'))
            self.assertEqual(tcpower.settings(path), {'screen_off_minutes': 5, 'poweroff_minutes': 60})
            changed = tcsettings.apply(tcsettings.check({'desk_url': DESK, 'power': {'poweroff_minutes': 0}}), root)
            self.assertEqual(changed, {'power'})                 # the kiosk is not restarted
            self.assertEqual(tcpower.settings(path)['poweroff_minutes'], 0)

    def test_the_service_reads_a_bad_file_safely(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'power.json')
            self.assertEqual(tcpower.settings(path), DEFAULT)                    # missing: the defaults
            Path(path).write_text('{"screen_off_minutes": 999, "poweroff_minutes": true}')
            self.assertEqual(tcpower.settings(path), {'screen_off_minutes': 120, 'poweroff_minutes': 60})
            Path(path).write_text('not json')
            self.assertEqual(tcpower.settings(path), DEFAULT)


def presence(idle, signed_in=False):
    return {'signed_in': signed_in, 'idle_seconds': idle}


class Decide(unittest.TestCase):
    def test_monitor_off_in_a_session_and_at_the_sign_in_page(self):
        for signed_in in (True, False):
            self.assertFalse(tcpower.decide(DEFAULT, presence(599, signed_in), False)['screen_off'])
            self.assertTrue(tcpower.decide(DEFAULT, presence(600, signed_in), False)['screen_off'])
        self.assertFalse(tcpower.decide(dict(DEFAULT, screen_off_minutes=0), presence(3000), False)['screen_off'])

    def test_power_off_only_at_the_sign_in_page(self):
        self.assertTrue(tcpower.decide(DEFAULT, presence(3600), False)['poweroff'])
        never = tcpower.decide(DEFAULT, presence(10 ** 6, signed_in=True), False)
        self.assertEqual(never, {'screen_off': True, 'notice_left': None, 'poweroff': False})
        self.assertFalse(tcpower.decide(DEFAULT, presence(10 ** 6), True)['poweroff'])     # an update is written
        self.assertFalse(tcpower.decide(dict(DEFAULT, poweroff_minutes=0), presence(10 ** 6), False)['poweroff'])

    def test_the_notice_in_the_last_minute(self):
        self.assertIsNone(tcpower.decide(DEFAULT, presence(3539), False)['notice_left'])
        d = tcpower.decide(DEFAULT, presence(3540), False)
        self.assertEqual(d, {'screen_off': False, 'notice_left': 60, 'poweroff': False})   # the monitor on for it
        self.assertEqual(tcpower.decide(DEFAULT, presence(3599), False)['notice_left'], 1)
        self.assertIsNone(tcpower.decide(DEFAULT, presence(3590, signed_in=True), False)['notice_left'])
        short = {'screen_off_minutes': 0, 'poweroff_minutes': 1}
        self.assertEqual(tcpower.decide(short, presence(30), False)['notice_left'], 30)
        self.assertEqual(tcpower.notice_text(60), 'This PC turns off in 60 s — move the mouse to keep it on')

    def test_nothing_happens_in_doubt(self):
        nothing = {'screen_off': False, 'notice_left': None, 'poweroff': False}
        for unsure in (None, {}, {'idle_seconds': 10 ** 6}, presence('x'), presence(True),
                       {'signed_in': None, 'idle_seconds': 10 ** 6}):
            d = tcpower.decide(DEFAULT, unsure, False)
            self.assertFalse(d['poweroff'], unsure)
            self.assertIsNone(d['notice_left'], unsure)
        self.assertEqual(tcpower.decide(DEFAULT, None, False), nothing)


class Busy(unittest.TestCase):
    def test_units_and_programs_that_write_an_update(self):
        with tempfile.TemporaryDirectory() as proc:
            def program(pid, *args):
                os.makedirs(os.path.join(proc, pid))
                Path(proc, pid, 'cmdline').write_bytes(b'\0'.join(a.encode() for a in args) + b'\0')
            program('1', '/sbin/init')
            program('2', '/usr/bin/python3', '/usr/local/sbin/thinclient-power', 'serve')
            self.assertFalse(tcpower.busy(lambda units: False, proc))
            seen = []
            self.assertTrue(tcpower.busy(lambda units: seen.append(units) or True, proc))
            self.assertIn('thinclient-stick-update.service', seen[0])
            program('3', '/usr/bin/python3', '/usr/local/sbin/thinclient-stick', 'update')
            self.assertTrue(tcpower.busy(lambda units: False, proc))
        self.assertTrue(tcpower.busy(lambda units: False, os.path.join(proc, 'gone')))    # cannot tell: busy


class FakeSystem:
    def __init__(self):
        self.answer = presence(0)
        self.is_busy = False
        self.commands, self.powered_off = [], 0
        self.generation = 1

    def presence(self):
        return copy.deepcopy(self.answer)

    def busy(self):
        return self.is_busy

    def sway_generation(self):
        return self.generation

    def sway(self, command):
        self.commands.append(command)
        return True

    def poweroff(self):
        self.powered_off += 1


class Clock:
    def __init__(self):
        self.now = 1_800_000_000

    def __call__(self):
        return self.now


class Service(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.notice = os.path.join(self.tmp.name, 'power-notice.json')
        self.settings = dict(DEFAULT)
        self.system, self.clock = FakeSystem(), Clock()
        self.power = power_mod.Power(self.system, settings=lambda: dict(self.settings), clock=self.clock,
                                     notice_path=self.notice)

    def at(self, idle, signed_in=False):
        self.system.answer = presence(idle, signed_in)
        return self.power.round()

    def test_monitor_off_once_and_back_on_after_input(self):
        self.at(599)
        self.assertEqual(self.system.commands, [])
        self.at(600)
        self.at(610)
        self.assertEqual(self.system.commands, ['output * power off'])      # once, not every round
        self.at(0)              # input: swayidle's resume turned it on; the service only notes it
        self.assertEqual(self.system.commands, ['output * power off', 'output * power on'])
        self.assertEqual(self.system.powered_off, 0)

    def test_input_between_the_look_and_the_command_is_not_undone(self):
        looks = []

        def input_after_first_look():
            looks.append(1)
            return presence(600 if len(looks) == 1 else 0)
        self.system.presence = input_after_first_look
        self.power.round()
        self.assertEqual(self.system.commands, [])     # swayidle has turned it on: the service does not turn it off

    def test_in_a_session_the_monitor_goes_off_but_the_pc_stays_on(self):
        self.at(10 ** 6, signed_in=True)
        self.assertEqual((self.system.commands, self.system.powered_off), (['output * power off'], 0))
        self.assertFalse(os.path.exists(self.notice))

    def test_notice_then_power_off_at_the_sign_in_page(self):
        self.at(700)
        self.at(3540)
        self.assertEqual(self.system.commands, ['output * power off', 'output * power on; bar power mode overlay'])
        self.assertEqual(tcpower.read_notice(self.notice), self.clock.now + 60)
        self.at(3600)
        self.assertEqual(self.system.powered_off, 1)
        self.assertFalse(os.path.exists(self.notice))
        self.at(3602)
        self.assertEqual(self.system.powered_off, 1)                      # asked once

    def test_input_during_the_notice_cancels_it(self):
        self.at(3550)
        self.at(0)
        self.assertEqual(self.system.commands, ['output * power on; bar power mode overlay', 'bar power mode invisible'])
        self.assertFalse(os.path.exists(self.notice))
        self.assertEqual(self.system.powered_off, 0)

    def test_an_update_or_a_sign_in_just_before_stops_the_power_off(self):
        self.system.is_busy = True
        self.at(10 ** 6)
        self.assertEqual(self.system.powered_off, 0)
        self.system.is_busy = False
        looks = []

        def signed_in_on_second_look():
            looks.append(1)
            return presence(10 ** 6, signed_in=len(looks) > 1)
        self.system.presence = signed_in_on_second_look
        self.power.round()
        self.assertEqual(self.system.powered_off, 0)

    def test_the_settings_apply_live(self):
        self.at(700)
        self.assertEqual(self.system.commands, ['output * power off'])
        self.settings['screen_off_minutes'] = 0                             # a new signed file: never
        self.at(710)
        self.assertEqual(self.system.commands[-1], 'output * power on')
        self.settings['poweroff_minutes'] = 12
        self.at(720)
        self.assertEqual(self.system.powered_off, 1)

    def test_a_kiosk_restart_turns_the_outputs_on_again(self):
        self.at(700)
        self.system.generation = 2          # sway started again with every output on
        self.at(705)
        self.assertEqual(self.system.commands, ['output * power off', 'output * power off'])

    def test_profile_ctl_not_answering_changes_nothing(self):
        self.system.answer = None
        self.power.round()
        self.assertEqual((self.system.commands, self.system.powered_off), ([], 0))


class RealSystem(unittest.TestCase):
    def test_sway_commands_reach_the_compositor(self):
        # the virtual PC, 14 December 2026: the connection was stored as "sway" and hid the method of that name, so
        # every command failed with a TypeError
        sent = []

        class Fake:
            def command(self, text):
                sent.append(text)

        class Down:
            def command(self, text):
                raise power_mod.tcwindow.IpcError('sway does not answer')
        self.assertTrue(power_mod.System(Fake()).sway('output * power off'))
        self.assertEqual(sent, ['output * power off'])
        self.assertFalse(power_mod.System(Down()).sway('output * power on'))


class NoticeBar(unittest.TestCase):
    def test_blocks(self):
        self.assertEqual(bar_mod.blocks(None, 100), [])
        block = bar_mod.blocks(160, 100)[0]
        self.assertIn('This PC turns off in 60 s', block['full_text'])
        self.assertIn('move the mouse to keep it on', block['full_text'])
        self.assertEqual(bar_mod.blocks(90, 100)[0]['full_text'].strip(), tcpower.notice_text(0))

    def test_reader_gone_ends_quietly(self):
        """A desk VM, 23 December 2026: a traceback at the flush when the kiosk restarted and swaybar went away."""
        class Pipe:
            def __init__(self, lines):
                self.lines, self.text = lines, ''

            def write(self, text):
                self.text += text

            def flush(self):
                if self.text.count('\n') > self.lines:
                    raise BrokenPipeError(32, 'Broken pipe')

        pipe, sleeps = Pipe(4), []
        self.assertEqual(bar_mod.run(pipe, sleep=sleeps.append, clock=lambda: 100, read=lambda: 160), 0)
        self.assertTrue(pipe.text.startswith('{"version": 1}\n[\n[{'))
        self.assertIn('This PC turns off in 60 s', pipe.text)
        self.assertEqual(sleeps, [1, 1])   # two lines went out, the third flush found the pipe closed

    def test_notice_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'sub', 'n.json')
            self.assertIsNone(tcpower.read_notice(path))
            tcpower.write_notice(123, path)
            self.assertEqual(tcpower.read_notice(path), 123)
            tcpower.write_notice(None, path)
            tcpower.write_notice(None, path)
            self.assertIsNone(tcpower.read_notice(path))


class Files(unittest.TestCase):
    def test_unit_and_build(self):
        unit = (RFS / 'etc/systemd/system/thinclient-power.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-power serve', unit)
        self.assertIn('Restart=always', unit)
        self.assertIn('WantedBy=multi-user.target', unit)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('in_root systemctl enable thinclient-power.service', customize)
        self.assertIn('"$root/usr/local/sbin/thinclient-power" "$root/usr/local/lib/thinclient/tcpower-bar"', customize)
        self.assertIn('swayidle', tc.CORE_PACKAGES)
        report = (RFS / 'usr/local/sbin/thinclient-support-report').read_text(encoding='utf-8')
        self.assertIn("'thinclient-power'", report)

    def test_documented(self):
        readme = (MODULE / 'README.md').read_text(encoding='utf-8')
        guide = (ROOT / 'docs/guides/thin-clients.md').read_text(encoding='utf-8')
        decisions = (ROOT / 'docs/decisions.md').read_text(encoding='utf-8')
        for name in ('power.screen_off_minutes', 'power.poweroff_minutes'):
            self.assertIn(f'`{name}`', readme)
            self.assertIn(f'`{name}`', guide)
        self.assertIn('P251 (owner, 14 December 2026)', decisions)


if __name__ == '__main__':
    unittest.main()


# ---------- P198: Switch off in the person's menu (agreed with the Desk's team, 25 December 2026) ----------

import shutil  # noqa: E402
import subprocess  # noqa: E402
from unittest import mock  # noqa: E402

import tcsession  # noqa: E402
import tcupdate  # noqa: E402
import tcweb  # noqa: E402
import tcwindow  # noqa: E402

ctl_mod = load('thinclient_profile_ctl_p198', RFS / 'usr/local/sbin/thinclient-profile-ctl')
consent_mod = load('thinclient_consent_host_p198', RFS / 'usr/local/sbin/thinclient-consent-host')
EXTENSION = RFS / 'usr/share/thinclient/consent-extension'


class Clock:
    def __init__(self, now=1_800_000_000):
        self.now = now

    def __call__(self):
        return self.now


class SwitchOffState(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.s = tcpower.SwitchOff(self.clock)
        self.idle = lambda: False

    def test_off_once_nobody_is_signed_in_for_a_few_seconds(self):
        self.assertEqual(self.s.ask('s1'), {'switch_off': 'after-sign-out'})
        self.assertFalse(self.s.due(True, self.idle, 's1'), 'still signed in: the Desk signs out first')
        self.assertFalse(self.s.due(False, self.idle, None))
        self.clock.now += tcpower.SWITCH_OFF_SIGNOUT_SECONDS - 1
        self.assertFalse(self.s.due(False, self.idle, None))
        self.clock.now += 1
        self.assertTrue(self.s.due(False, self.idle, None))
        self.assertFalse(self.s.due(False, self.idle, None), 'once')

    def test_an_update_written_meanwhile_holds_it(self):
        self.s.ask('s1')
        self.s.due(False, self.idle, None)
        self.clock.now += tcpower.SWITCH_OFF_SIGNOUT_SECONDS
        self.assertFalse(self.s.due(False, lambda: True, None))
        self.assertTrue(self.s.due(False, self.idle, None))

    def test_no_sign_out_in_time_lapses(self):
        self.s.ask('s1')
        self.clock.now += tcpower.SWITCH_OFF_WAIT_SECONDS
        self.assertFalse(self.s.due(False, self.idle, None))
        self.assertFalse(self.s.pending())
        self.clock.now += 60
        self.assertFalse(self.s.due(False, self.idle, None))

    def test_someone_else_signing_in_meanwhile_drops_it(self):
        self.s.ask('s1')
        self.s.due(False, self.idle, None)
        self.assertFalse(self.s.due(True, self.idle, 's2'))
        self.clock.now += 3600
        self.assertFalse(self.s.due(False, self.idle, None))

    def test_busy_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, mark = Path(tmp, 'proc'), Path(tmp, 'buildvm-on')
            (proc / '42').mkdir(parents=True)
            (proc / '42' / 'cmdline').write_bytes(b'/bin/sh\0')
            nothing = lambda units: False  # noqa: E731
            self.assertIsNone(tcpower.busy_reason(nothing, str(proc), str(mark)))
            self.assertEqual(tcpower.busy_reason(lambda u: 'thinclient-stick-update.service' in u, str(proc),
                                                 str(mark)), 'busy')
            self.assertEqual(tcpower.busy_reason(lambda u: tcpower.BUILDVM_UNIT in u, str(proc), str(mark)),
                             'kept-on')
            (proc / '42' / 'cmdline').write_bytes(b'/usr/local/sbin/thinclient-install\0')
            self.assertEqual(tcpower.busy_reason(nothing, str(proc), str(mark)), 'busy')
            mark.write_text('')
            self.assertEqual(tcpower.busy_reason(nothing, str(proc), str(mark)), 'kept-on')
            self.assertEqual(tcpower.busy_reason(nothing, str(Path(tmp, 'none')), str(Path(tmp, 'no'))), 'busy',
                             'cannot tell: the PC stays on')

    def test_desk_number(self):
        self.assertEqual(tcpower.desk_number('boot=live tc_desk=2 tc_desks=2'), 2)
        self.assertEqual(tcpower.desk_number('boot=live'), 0)
        self.assertEqual(tcpower.desk_number('tc_desk=x'), 0)

    def test_the_errors_are_the_same_everywhere(self):
        self.assertEqual(consent_mod.SWITCH_OFF_ERRORS, tcpower.SWITCH_OFF_ERRORS)
        self.assertEqual(set(tcpower.HOST_ANSWERS), set(tcpower.SWITCH_OFF_ERRORS) - {'not-signed-in'} | {'ok'})

    @unittest.skipUnless(hasattr(__import__('socket'), 'AF_UNIX') and os.name == 'posix', 'needs Unix sockets')
    def test_ask_host_through_the_desks_socket(self):
        import socket
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'desk-power.sock')
            self.assertEqual(tcpower.ask_host('ask', path, timeout=1), 'failed', 'nobody listens')
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(path)
            server.listen(1)

            def answer():
                conn, _ = server.accept()
                conn.recv(256)
                conn.sendall(b'{"switch-off": "busy"}\n')
                conn.close()
            threading.Thread(target=answer, daemon=True).start()
            self.assertEqual(tcpower.ask_host('ask', path, timeout=2), 'busy')
            server.close()


class User:
    def __init__(self, uid):
        self.pw_uid, self.pw_gid = uid, uid


class SwitchOffSystem:
    def __init__(self):
        self.personal, self.kiosk = User(1201), User(1000)
        self.calls, self.reason, self.desk_no, self.host = [], None, 0, 'ok'
        self.host_delay, self.clock = 0, None

    def __getattr__(self, name):        # the personal session's actions are not used here
        return lambda *a, **k: self.calls.append((name,) + a) or True

    def busy(self):
        return self.reason is not None

    def switch_off_busy(self):
        return self.reason

    def desk(self):
        return self.desk_no

    def ask_host(self, ask):
        self.calls.append(('host', ask))
        if ask == 'ask' and self.host_delay:
            self.clock.now += self.host_delay      # the host took this long to answer
        return self.host if ask == 'ask' else 'sent'

    def poweroff(self):
        self.calls.append(('poweroff',))

    def restart_kiosk(self, delay=0):
        self.calls.append(('restart-kiosk', delay))


class Window(tcwindow.Compositor):
    name, supports_web = 'fake', True


class SwitchOffProfileCtl(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        self.clock, self.system = Clock(), SwitchOffSystem()
        self.system.clock = self.clock
        notice = tcupdate.Notice(self.clock, str(t / 'update-ready.json'), str(t / 'update-notice.json'),
                                 test_seconds='')
        self.ctl = ctl_mod.Ctl(self.system, Window(), tcsession.Log(str(t / 'sessions'), self.clock), clock=self.clock,
                               post=lambda event: ('ok', {}), offer=lambda: {'personal': False, 'until': None},
                               base=str(t / 'personal'), settings_path=str(t / 'none.json'),
                               company_path=str(t / 'none'), offer_sign=str(t / 'pages' / 'personal-offered.js'),
                               device='thinclient-abcdef', zone='UTC', update=notice)
        self.ctl.spawn = lambda call: None

    def call(self, verb, args=None, uid=1000):
        return self.ctl.dispatch(uid, {'verb': verb, 'args': args or {}})

    def sign_in(self, sid='a' * 32):
        self.call('begin', {'session_id': sid, 'ticket': 'v1.abc.' + 'x' * 40, 'profile': 'work', 'user': 'a@b.c'})
        self.ctl.status(desk=True)

    def poweroffs(self):
        return self.system.calls.count(('poweroff',))

    def refused(self, code):
        with self.assertRaises(tcweb.CtlError) as caught:
            self.call('switch-off')
        self.assertEqual((caught.exception.code, caught.exception.status), (code, 409))
        self.assertFalse(self.ctl.switch.pending())

    def test_ok_then_the_desks_sign_out_then_off(self):
        self.ctl.status(desk=True)
        self.assertEqual(self.call('switch-off'), {'switch_off': 'after-sign-out'})
        self.ctl.switch_off_tick()
        self.assertEqual(self.poweroffs(), 0, 'not before the sign-out')
        self.call('end', {'reason': 'sign-out'})       # the Desk's own sign-out
        self.ctl.switch_off_tick()
        self.assertEqual(self.poweroffs(), 0)
        self.clock.now += tcpower.SWITCH_OFF_SIGNOUT_SECONDS
        self.assertTrue(self.ctl.switch_off_tick())
        self.assertEqual(self.poweroffs(), 1)
        self.assertNotIn(('host', 'go'), self.system.calls, 'one PC: no host')

    def test_refusals(self):
        self.refused('not-signed-in')
        self.ctl.status(desk=True)
        self.system.reason = 'busy'
        self.refused('busy')
        self.system.reason = 'kept-on'
        self.refused('kept-on')
        self.assertEqual(self.poweroffs(), 0)

    def test_two_desks_the_host_decides(self):
        self.system.desk_no = 1
        self.ctl.status(desk=True)
        for code in ('other-desk-signed-in', 'busy', 'failed', 'kept-on'):
            self.system.host = code
            self.refused(code)
        self.system.host = 'something new'
        self.refused('failed')
        self.system.host = 'ok'
        self.assertEqual(self.call('switch-off'), {'switch_off': 'after-sign-out'})
        self.call('end', {'reason': 'sign-out'})
        self.ctl.switch_off_tick()
        self.clock.now += tcpower.SWITCH_OFF_SIGNOUT_SECONDS
        self.assertTrue(self.ctl.switch_off_tick())
        calls = [c for c in self.system.calls if c[0] in ('host', 'poweroff')]
        self.assertEqual(calls[-2:], [('host', 'go'), ('poweroff',)], 'the host is told before the desk shuts down')

    def test_a_slow_host_is_no_yes_and_arms_nothing(self):
        # The Desk's team, 25 December 2026: the Desk gives up at 20 s; a later yes must never switch the PC off at the
        # person's next sign-out.
        self.system.desk_no = 1
        self.ctl.status(desk=True)
        self.system.host_delay = tcpower.SWITCH_OFF_ANSWER_SECONDS
        self.refused('failed')
        self.call('end', {'reason': 'sign-out'})
        self.clock.now += tcpower.SWITCH_OFF_SIGNOUT_SECONDS
        self.ctl.switch_off_tick()
        self.assertEqual(self.poweroffs(), 0)
        self.assertNotIn(('host', 'go'), self.system.calls)
        self.ctl.status(desk=True)
        self.system.host_delay = tcpower.SWITCH_OFF_ANSWER_SECONDS - 1
        self.assertEqual(self.call('switch-off'), {'switch_off': 'after-sign-out'}, 'in time: yes')

    def test_switch_off_cancel_drops_an_armed_request(self):
        self.ctl.status(desk=True)
        self.call('switch-off')
        self.assertEqual(self.call('switch-off-cancel'), {'dropped': True})
        self.call('end', {'reason': 'sign-out'})
        self.clock.now += tcpower.SWITCH_OFF_SIGNOUT_SECONDS
        self.ctl.switch_off_tick()
        self.assertEqual(self.poweroffs(), 0)
        self.assertEqual(self.call('switch-off-cancel'), {'dropped': False})

    def test_a_local_update_refuses_before_the_host_is_asked(self):
        self.system.desk_no = 1
        self.ctl.status(desk=True)
        self.system.reason = 'busy'
        self.refused('busy')
        self.assertNotIn(('host', 'ask'), self.system.calls)

    def test_someone_else_signing_in_after_the_sign_out_keeps_the_pc_on(self):
        self.sign_in('a' * 32)
        self.call('switch-off')
        self.call('end', {'reason': 'sign-out'})
        self.ctl.switch_off_tick()
        self.sign_in('b' * 32)
        self.ctl.switch_off_tick()
        self.call('end', {'reason': 'sign-out'})
        self.clock.now += 3600
        self.ctl.switch_off_tick()
        self.assertEqual(self.poweroffs(), 0)

    def test_an_update_written_after_ok_holds_the_power_off(self):
        self.ctl.status(desk=True)
        self.call('switch-off')
        self.call('end', {'reason': 'sign-out'})
        self.ctl.switch_off_tick()
        self.clock.now += tcpower.SWITCH_OFF_SIGNOUT_SECONDS
        self.system.reason = 'busy'
        self.assertFalse(self.ctl.switch_off_tick())
        self.system.reason = None
        self.assertTrue(self.ctl.switch_off_tick())

    def test_the_real_system_powers_off_and_asks_the_libraries(self):
        system = ctl_mod.System.__new__(ctl_mod.System)
        runs = []
        system.run = lambda command, data=None, ok=(0,): runs.append(command) or True
        with mock.patch.object(ctl_mod.threading, 'Timer', lambda delay, f: mock.Mock(start=f)):
            system.poweroff()
        self.assertEqual(runs, [['systemctl', 'poweroff']])
        with mock.patch.object(ctl_mod.tcpower, 'busy_reason', return_value='kept-on'):
            self.assertEqual(system.switch_off_busy(), 'kept-on')
        with mock.patch.object(ctl_mod.tcpower, 'ask_host', return_value='ok') as asked:
            self.assertEqual(system.ask_host('ask'), 'ok')
        asked.assert_called_once_with('ask')
        source = (RFS / 'usr/local/sbin/thinclient-profile-ctl').read_text(encoding='utf-8')
        self.assertIn('ctl.switch_off_tick()       # P198', source)


class SwitchOffConsentHost(unittest.TestCase):
    def test_the_agreed_messages(self):
        ok = lambda verb, args: {'ok': True, 'switch_off': 'after-sign-out'}  # noqa: E731
        self.assertEqual(consent_mod.switch_off_answer(ok), {'type': 'switch-off', 'ok': True})
        for code in ('other-desk-signed-in', 'busy', 'not-signed-in', 'kept-on', 'failed'):
            def refuse(verb, args, code=code):
                raise tcweb.CtlError(code, 'x', 409)
            self.assertEqual(consent_mod.switch_off_answer(refuse), {'type': 'switch-off', 'ok': False, 'error': code})

    def test_anything_else_is_failed(self):
        def unknown(verb, args):
            raise tcweb.CtlError('unknown', 'an older service', 404)

        def down(verb, args):
            raise OSError('no socket')
        for call in (unknown, down, lambda v, a: {'ok': True}, lambda v, a: None):
            self.assertEqual(consent_mod.switch_off_answer(call), {'type': 'switch-off', 'ok': False,
                                                                    'error': 'failed'})
        asked = []
        consent_mod.switch_off_answer(lambda verb, args: asked.append((verb, args)) or {})
        self.assertEqual(asked, [('switch-off', {})], 'nothing from the page is passed on')

    def test_a_yes_that_comes_too_late_is_failed_and_dropped_again(self):
        now = [0.0]
        asked = []

        def slow(verb, args):
            asked.append(verb)
            if verb == 'switch-off':
                now[0] += consent_mod.SWITCH_OFF_ANSWER_SECONDS
                return {'ok': True, 'switch_off': 'after-sign-out'}
            return {'ok': True, 'dropped': True}
        self.assertEqual(consent_mod.switch_off_answer(slow, clock=lambda: now[0]),
                         {'type': 'switch-off', 'ok': False, 'error': 'failed'})
        self.assertEqual(asked, ['switch-off', 'switch-off-cancel'])
        asked.clear()

        def quick(verb, args):
            asked.append(verb)
            now[0] += consent_mod.SWITCH_OFF_ANSWER_SECONDS - 1
            return {'ok': True, 'switch_off': 'after-sign-out'}
        self.assertEqual(consent_mod.switch_off_answer(quick, clock=lambda: now[0]), {'type': 'switch-off', 'ok': True})
        self.assertEqual(asked, ['switch-off'])
        self.assertEqual(consent_mod.SWITCH_OFF_ANSWER_SECONDS, tcpower.SWITCH_OFF_ANSWER_SECONDS)
        self.assertLess(tcpower.HOST_ANSWER_SECONDS + 3, tcpower.SWITCH_OFF_ANSWER_SECONDS,
                        "a desk's wait for its host ends before the limit")

    def test_tc_info_says_what_this_image_can_do(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(consent_mod.tc_info('boot=live', tmp)['can'], ['lock', 'switch-off', 'keys-1225', 'support', 'keys-1228', 'over-1228', 'offline-1229', 'keys-1229', 'report'])
        source = (RFS / 'usr/local/sbin/thinclient-consent-host').read_text(encoding='utf-8')
        self.assertIn("msg.get('type') == 'switch-off':   # P198", source)
        self.assertIn("msg.get('type') == 'lock':      # P198", source)


def node(code):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, 't.js')
        path.write_text(code, encoding='utf-8')
        done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8')
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout.strip().splitlines()[-1])


@unittest.skipUnless(shutil.which('node'), 'needs node')
class SwitchOffExtension(unittest.TestCase):
    """background.js passes Lock and Switch off for the Desk's own page only; run in node with a fake browser."""

    def ask(self, kind, origin, helper=None, port=True):
        code = r"""
const listeners = [];
const sent = [];
const portObj = {onMessage: {addListener: (f) => portObj.msg = f}, onDisconnect: {addListener: (f) => portObj.gone = f},
                 postMessage: (m) => sent.push(m)};
global.setTimeout = () => 0; global.setInterval = () => 0;
global.fetch = () => Promise.resolve({json: () => ({desk: 'https://desk.example.org/app'})});
const deep = () => new Proxy(function () {}, {get: (t, k) => k === 'then' ? undefined : deep(), apply: () => undefined});
const runtime = {onConnect: {addListener: () => {}},
                 id: 'x', getURL: (p) => p, lastError: undefined, connectNative: () => portObj,
                 onMessage: {addListener: (f) => listeners.push(f)}};
global.chrome = new Proxy({runtime: new Proxy(runtime, {get: (t, k) => k in t ? t[k] : deep()})},
                          {get: (t, k) => k in t ? t[k] : deep()});
require(%s);
if (!%s) portObj.gone();   // the helper went away
const replies = [];
for (const f of listeners) f({type: %s, extra: 'x'}, {tab: {id: 1}, id: 'x', origin: %s}, (r) => replies.push(r));
setImmediate(() => setImmediate(() => {
  const helper = %s;
  if (portObj.msg && helper) portObj.msg(helper);
  console.log(JSON.stringify({replies, sent: sent.filter((m) => m.type === %s)}));
}));
""" % (json.dumps(str(EXTENSION / 'background.js')), 'true' if port else 'false', json.dumps(kind),
       json.dumps(origin), json.dumps(helper), json.dumps(kind))
        return node(code)

    def test_the_desk_page_asks_and_gets_the_helpers_answer(self):
        out = self.ask('switch-off', 'https://desk.example.org', {'type': 'switch-off', 'ok': True})
        self.assertEqual(out, {'replies': [{'ok': True}], 'sent': [{'type': 'switch-off'}]})
        out = self.ask('lock', 'https://desk.example.org', {'type': 'lock', 'ok': False, 'error': 'not-signed-in'})
        self.assertEqual(out['replies'], [{'ok': False, 'error': 'not-signed-in'}])
        out = self.ask('switch-off', 'https://desk.example.org',
                       {'type': 'switch-off', 'ok': False, 'error': 'other-desk-signed-in'})
        self.assertEqual(out['replies'], [{'ok': False, 'error': 'other-desk-signed-in'}])
        out = self.ask('switch-off', 'https://desk.example.org', {'type': 'switch-off', 'ok': False, 'error': 'odd'})
        self.assertEqual(out['replies'], [{'ok': False, 'error': 'failed'}])

    def test_a_page_that_is_not_the_desk_never_reaches_the_helper(self):
        for kind in ('lock', 'switch-off'):
            out = self.ask(kind, 'https://other.example.org', {'type': kind, 'ok': True})
            self.assertEqual(out, {'replies': [None], 'sent': []}, kind)

    def test_no_helper_is_failed(self):
        out = self.ask('lock', 'https://desk.example.org', port=False)
        self.assertEqual(out['replies'], [{'ok': False, 'error': 'failed'}])
        self.assertEqual(out['sent'], [])

    def test_the_page_bridge_and_can(self):
        content = (EXTENSION / 'content.js').read_text(encoding='utf-8')
        self.assertIn("d.type === 'thinclient-lock-ask' ? 'lock' : d.type === 'thinclient-switch-off-ask' ? 'switch-off'",
                      content)
        self.assertIn("if (Array.isArray(reply.can)) info.can = reply.can;", content)
        background = (EXTENSION / 'background.js').read_text(encoding='utf-8')
        self.assertIn("if (Array.isArray(msg.can)) info.can =", background)
