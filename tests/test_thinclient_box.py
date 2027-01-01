"""A message box of the Desk is never left behind the Browser window (28 December 2026, tcbox.py).

tcbox (the kinds, the count of raises), tcwindow's side (sway's key mode, the Web windows to the scratchpad, never while
locked), thinclient-web-ctl's request "box" (when the Desk comes forward and when the Web window comes back), the
consent host and the consent extension's files are imported or read for real; sway and Chromium are faked (the fakes
of tests/test_thinclient_web_over.py). What needs a real screen (the box drawn, Enter taken at once, a key held down,
boxes from frames) is in the thin-client guide and was run in a virtual PC. Written with AI assistance (Claude)."""
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from tests import test_thinclient_web_over as base

tcwindow = base.tcwindow
tcsettings = base.tcsettings
import tcbox  # noqa: E402  (the lib folder is on the path through the module above)
import tcfrozen  # noqa: E402

EXTENSION = base.EXTENSION
SWAY_CONFIG = base.RFS / 'usr/share/thinclient/sway/config'
DEAF_SNIPPET = base.RFS / 'usr/share/thinclient/sway/deaf-mode.conf'
DEAF_INCLUDE = 'include /usr/share/thinclient/sway/deaf-mode.conf'
KIOSK_EXEC = ("exec sh -c '/usr/local/bin/thinclient-browser; echo \"thinclient-kiosk-browser: ended $?\"; "
              "swaymsg exit'")


def config_with_yes():
    """The sway config as it will be on the owner's yes: the one include line added before the kiosk browser's exec,
    and the snippet read in its place, as sway does."""
    text = SWAY_CONFIG.read_text()
    assert DEAF_INCLUDE not in text and text.count(KIOSK_EXEC) == 1
    return text.replace(KIOSK_EXEC, DEAF_SNIPPET.read_text() + '\n' + KIOSK_EXEC)


def modes_of(text):
    """{mode or None (the default mode): {(command word, flags, key): what it does}}."""
    out, mode = {None: {}}, None
    for line in text.splitlines():
        words = line.split()
        if not words or words[0].startswith('#'):
            continue
        if words[0] == 'mode' and line.rstrip().endswith('{'):
            mode = re.match(r'mode "([^"]+)"', line.strip()).group(1)
            out[mode] = {}
            continue
        if mode and line.strip() == '}':
            mode = None
            continue
        if words[0] in ('bindsym', 'bindcode', 'bindswitch', 'bindgesture'):
            flags = [w for w in words[1:] if w.startswith('--')]
            rest = [w for w in words[1:] if not w.startswith('--')]
            out[mode][(words[0], ' '.join(flags), rest[0])] = ' '.join(rest[1:])
    return out


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Rules(unittest.TestCase):
    def test_kinds(self):
        for kind in ('alert', 'confirm', 'prompt', 'leave'):
            self.assertEqual(tcbox.kind_of(kind), kind)
        self.assertEqual(tcbox.keys_off_seconds('other'), tcbox.LEAVE_KEYS_OFF_SECONDS, 'the net: a box not known')
        self.assertEqual(tcbox.keys_off_seconds('alert'), tcbox.KEYS_OFF_SECONDS)
        for bad in (None, 'print', 1, 'ALERT'):
            self.assertEqual(tcbox.kind_of(bad), 'other')

    def test_the_raise_for_a_desk_that_does_not_answer_is_off_until_the_owner_says_yes(self):
        self.assertIs(tcbox.NET_RAISE, False)

    def test_box_after_box_is_let_be_for_a_while(self):
        clock = Clock()
        raises = tcbox.Raises(clock)
        for _ in range(tcbox.RAISES_MAX):
            self.assertTrue(raises.may_raise())
            raises.raised()
            clock.now += 5
        self.assertFalse(raises.may_raise())                 # the fourth within a minute: noted only
        clock.now += tcbox.QUIET_SECONDS - 1
        self.assertFalse(raises.may_raise())
        clock.now += 1
        self.assertTrue(raises.may_raise())                  # quiet time over

    def test_raises_far_apart_never_stop(self):
        clock = Clock()
        raises = tcbox.Raises(clock)
        for _ in range(10):
            self.assertTrue(raises.may_raise())
            raises.raised()
            clock.now += tcbox.RAISES_WINDOW_SECONDS


class SwaySide(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(tcwindow, 'owner_uid', lambda pid, proc='/proc': base.UIDS.get(pid))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fake = base.FakeSway()
        self.sway = tcwindow.Sway(connect=lambda: base.FakeIPC(self.fake))
        self.sway.lock_state = os.path.join(self.tmp.name, 'locked')
        self.sway.users(base.WEB_UID, base.KIOSK_UID)
        self.later = []
        self.sway.later = lambda seconds, call: self.later.append((seconds, call))
        self.fake.answers[tcwindow.GET_TREE] = base.tree(tiled=[base.view(5, base.DESK_PID, 'chrome-desk')],
                                                         floating=[base.view(7, base.WEB_PID, focused=True)])
        self.sway.shown = True

    def test_keys_off_then_the_desk_in_front_then_keys_on(self):
        self.assertTrue(self.sway.box_front(tcbox.KEYS_OFF_SECONDS))
        cmds = self.fake.commands()
        self.assertEqual(cmds[0], 'mode ' + tcbox.MODE)               # before the Desk gets the keyboard
        self.assertIn('[con_id=7] move scratchpad', cmds[1])
        self.assertFalse(self.sway.shown)
        self.assertEqual([s for s, _ in self.later], [tcbox.KEYS_OFF_SECONDS])
        self.later[0][1]()
        self.assertEqual(self.fake.commands()[-1], 'mode default')

    def test_never_while_locked(self):
        Path(self.sway.lock_state).write_text('123\n')
        with mock.patch.object(tcwindow.tclock, 'locked_pid', lambda path: 123):
            self.assertFalse(self.sway.box_front(tcbox.KEYS_OFF_SECONDS))
            self.assertEqual(self.fake.commands(), [])
            self.sway._box_keys_on(self.sway.box_serial)              # a late timer: the lock's mode is not touched
        self.assertEqual(self.fake.commands(), [])

    def test_the_timer_is_set_before_the_desk_gets_the_keyboard(self):
        order = []
        self.sway.later = lambda seconds, call: order.append(('timer', seconds))
        real = self.sway.show_desk
        self.sway.show_desk = lambda: (order.append(('desk',)), real())
        self.sway.box_front(tcbox.KEYS_OFF_SECONDS)
        self.assertEqual(order, [('timer', tcbox.KEYS_OFF_SECONDS), ('desk',)])

    def test_a_second_box_within_the_second_keeps_its_own_timer(self):
        self.sway.box_front(tcbox.KEYS_OFF_SECONDS)
        self.sway.box_front(tcbox.KEYS_OFF_SECONDS)
        before = len(self.fake.commands())
        self.later[0][1]()                                            # the first box's timer: too old, nothing
        self.assertEqual(len(self.fake.commands()), before)
        self.later[1][1]()
        self.assertEqual(self.fake.commands()[-1], 'mode default')

    def test_mode_default_is_tried_again_when_sway_refuses(self):
        self.sway.box_front(tcbox.KEYS_OFF_SECONDS)
        real = self.fake.answers
        calls = []

        def refuse(text):
            calls.append(text)
            raise tcwindow.IpcError('sway refused: x')
        with mock.patch.object(self.sway, 'command', refuse):
            self.later[0][1]()
        self.assertEqual(calls, ['mode default'])
        self.assertEqual([s for s, _ in self.later[1:]], [tcwindow.BOX_KEYS_RETRY_SECONDS])
        self.later[1][1]()
        self.assertEqual(self.fake.commands()[-1], 'mode default')
        self.assertIs(real, self.fake.answers)

    def test_the_watch_connecting_ends_the_mode(self):
        self.sway.box_front(tcbox.KEYS_OFF_SECONDS)
        self.sway.box_keys_reset()
        self.assertEqual(self.fake.commands()[-1], 'mode default')
        n = len(self.fake.commands())
        self.later[0][1]()                                            # the old timer changes nothing more
        self.assertEqual(len(self.fake.commands()), n)
        self.fake.events = []
        self.sway.watch(base.WEB_UID, base.KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertIn('mode default', self.fake.commands())

    def test_a_lock_between_the_check_and_the_command_gets_its_mode_back(self):
        states = iter([None, None, 123])        # box_front's check, command()'s check, then locked
        with mock.patch.object(self.sway, 'locked', lambda: next(states, 123)):
            self.sway.box_front(tcbox.KEYS_OFF_SECONDS)
        cmds = self.fake.commands()
        self.assertEqual(cmds[0], 'mode ' + tcbox.MODE)
        self.assertEqual(cmds[1], 'mode ' + tcwindow.tclock.MODE)

    def test_the_desk_in_front_is_the_focused_workspace(self):
        self.fake.answers[tcwindow.GET_WORKSPACES] = [{'name': 'desk', 'focused': True}]
        self.assertTrue(self.sway.desk_in_front())
        self.fake.answers[tcwindow.GET_WORKSPACES] = [{'name': 'desk', 'focused': False},
                                                      {'name': tcwindow.PERSONAL, 'focused': True}]
        self.assertFalse(self.sway.desk_in_front())

    def test_deaf_only_noted_while_the_keys_are_off_then_set_by_the_timer(self):
        self.sway.box_front(tcbox.LEAVE_KEYS_OFF_SECONDS)
        n = len(self.fake.commands())
        self.assertTrue(self.sway.deaf(True))
        self.assertEqual(len(self.fake.commands()), n, 'the keys are still off: only noted')
        self.later[0][1]()
        self.assertEqual(self.fake.commands()[-1], 'mode ' + tcbox.DEAF_MODE)
        self.assertFalse(self.sway.deaf(True), 'no change: nothing sent')
        self.assertTrue(self.sway.deaf(False))
        self.assertEqual(self.fake.commands()[-1], 'mode default')
        self.sway.deaf(True)
        self.sway.box_keys_reset()                                    # a new watch: the default mode, noted so
        self.assertEqual(self.fake.commands()[-1], 'mode default')
        self.assertTrue(self.sway.deaf(True))

    def test_an_off_that_sway_refused_is_put_right_at_the_next_round(self):
        self.assertTrue(self.sway.deaf(True))

        def refuse(text):
            raise tcwindow.IpcError('sway refused: x')
        with mock.patch.object(self.sway, 'command', refuse):
            self.assertFalse(self.sway.deaf(False))
        self.assertIsNone(self.sway.box_mode_now, 'not known: never noted as done')
        self.fake.answers[tcwindow.GET_BINDING_STATE] = {'name': tcbox.DEAF_MODE}    # sway is still deaf
        self.assertTrue(self.sway.deaf(False))                        # the next round of tick
        self.assertEqual(self.fake.commands()[-1], 'mode default')

    def test_the_keys_count_as_on_after_the_last_try_failed(self):
        self.sway.box_front(tcbox.KEYS_OFF_SECONDS)

        def refuse(text):
            raise tcwindow.IpcError('sway refused: x')
        with mock.patch.object(self.sway, 'command', refuse):
            self.sway._box_keys_on(self.sway.box_serial, tries=1)
        self.assertFalse(self.sway.box_keys_off)
        self.assertTrue(self.sway.deaf(True), 'sent now, not only noted')
        self.assertEqual(self.fake.commands()[-1], 'mode ' + tcbox.DEAF_MODE)

    @mock.patch.object(tcbox, 'NET_RAISE', False)
    def test_with_the_switch_off_one_round_ends_a_box_mode_sway_kept_after_every_try(self):
        # review of 29 December 2026: all four tries to leave the box's mode fail; sway comes back still in it; the
        # next round of web-ctl's tick puts the default mode back, so Enter, Space, Esc and Tab work in the Desk again
        self.sway.box_front(tcbox.KEYS_OFF_SECONDS)

        def refuse(text):
            raise tcwindow.IpcError('sway refused: x')
        with mock.patch.object(self.sway, 'command', refuse):
            self.later.pop(0)[1]()
            while self.later:
                self.later.pop(0)[1]()
        self.assertEqual(self.fake.commands().count('mode default'), 0, 'no try was accepted')
        self.assertIsNone(self.sway.box_mode_now)
        self.assertFalse(self.sway.box_keys_off)
        self.fake.answers[tcwindow.GET_BINDING_STATE] = {'name': tcbox.MODE}     # sway back, still in the box's mode
        tick = base.ctl_mod.Ctl._deaf_sync
        tick(mock.Mock(window=self.sway))                                         # one round
        self.assertEqual(self.fake.commands()[-1], 'mode default')
        self.assertEqual(self.sway.box_mode_now, 'default')
        n = len(self.fake.commands())
        tick(mock.Mock(window=self.sway))
        self.assertEqual(len(self.fake.commands()), n, 'once put right, nothing more is sent')

    def test_closed_while_the_timer_sends_the_deaf_mode(self):
        import threading
        self.sway.box_front(tcbox.LEAVE_KEYS_OFF_SECONDS)
        self.sway.deaf(True)                                          # noted: the keys are off
        real, other = self.sway.command, []

        def command(text):
            if text == 'mode ' + tcbox.DEAF_MODE and not other:
                other.append(threading.Thread(target=lambda: self.sway.deaf(False)))
                other[0].start()                                      # "closed" while the timer sends
            return real(text)
        self.fake.answers[tcwindow.GET_BINDING_STATE] = {'name': tcbox.DEAF_MODE}
        with mock.patch.object(self.sway, 'command', command):
            self.later[0][1]()
            other[0].join(5)
        self.assertEqual(self.fake.commands()[-2:], ['mode ' + tcbox.DEAF_MODE, 'mode default'])
        self.assertEqual(self.sway.box_mode_now, 'default')

    def test_a_short_lock_between_two_rounds_is_put_right(self):
        self.sway.deaf(True)
        self.fake.answers[tcwindow.GET_BINDING_STATE] = {'name': 'default'}     # the unlock's "mode default"
        self.assertTrue(self.sway.deaf(True))
        self.assertEqual(self.fake.commands()[-1], 'mode ' + tcbox.DEAF_MODE)
        with mock.patch.object(self.sway, 'locked', lambda: 123):
            n = len(self.fake.commands())
            self.assertFalse(self.sway.deaf(True), 'locked: the lock owns the mode')
            self.assertEqual(len(self.fake.commands()), n)
        self.assertIsNone(self.sway.box_mode_now)

    def test_ctrl_backtick_in_the_deaf_mode_reaches_web_ctl(self):
        heard = []
        self.sway.on_web_back = lambda: heard.append(1)

        class Events(base.FakeIPC):
            def receive(self):
                return self.sway.events.pop(0)
        self.sway.connect = lambda: Events(self.fake)
        self.fake.events = [(tcwindow.BINDING_EVENT, {'change': 'run', 'binding': {'command': 'nop'}}),
                            (tcwindow.BINDING_EVENT, {'change': 'run', 'binding': {'command': tcbox.DEAF_BINDING}})]
        self.sway.watch(base.WEB_UID, base.KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertEqual(heard, [1])
        self.assertIn((tcwindow.SUBSCRIBE, '["window", "binding"]'), self.fake.sent)

    # 29 December 2026 (review): the keys of sway's default mode that need the Desk's page, and so are left out of
    # tcbox.DEAF_MODE (a Desk that does not answer). Empty today: every binding of the default mode is sway's own.
    # A key added to the default mode later must be either in the deaf mode with the same command, or named here.
    NEEDS_DESK_PAGE = frozenset()

    def test_the_deaf_mode_keeps_every_key_of_the_default_mode(self):
        modes = modes_of(config_with_yes())
        default, deaf = modes[None], dict(modes[tcbox.DEAF_MODE])
        back = ('bindsym', '--to-code', 'Ctrl+grave')
        self.assertEqual(deaf.pop(back), tcbox.DEAF_BINDING)
        self.assertNotIn(back, default, 'Ctrl+` is never sway\'s outside the deaf mode')
        for key, command in default.items():
            if key[2] in self.NEEDS_DESK_PAGE:
                self.assertNotIn(key, deaf)
            else:
                self.assertEqual(deaf.get(key), command, f'{key[2]} must work while the Desk does not answer')
        self.assertEqual(set(deaf), set(default) - {k for k in default if k[2] in self.NEEDS_DESK_PAGE},
                         'nothing more in the deaf mode than Ctrl+`')
        self.assertTrue(default, 'the default mode was read')

    def test_the_shipped_config_has_no_ctrl_backtick_while_the_switch_is_off(self):
        text = SWAY_CONFIG.read_text()
        if tcbox.NET_RAISE:
            self.assertIn(DEAF_INCLUDE, text, 'the switch and the include go together')
            return
        code = '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('#'))
        # 1 January 2027 (tcfrozen.py): Ctrl+` is sway's only in the mode "thinclient-keys", never as sway's way back
        keys = re.search(r'mode "%s" \{(.*?)\n\}' % tcfrozen.KEYS_MODE, code, re.S)
        self.assertIsNotNone(keys)
        code = code.replace(keys.group(0), '')
        self.assertNotIn('grave', code)
        self.assertNotIn(tcbox.DEAF_MODE, code)
        self.assertNotIn('deaf-mode.conf', code)
        snippet = DEAF_SNIPPET.read_text()
        self.assertIn('#   ' + DEAF_INCLUDE, snippet, 'the snippet names the one line to add')

    def test_the_mode_is_in_the_sway_config_without_other_bindings(self):
        text = SWAY_CONFIG.read_text()
        block = re.search(r'mode "%s" \{(.*?)\n\}' % tcbox.MODE, text, re.S)
        self.assertIsNotNone(block)
        keys = re.findall(r'bindsym (?:--to-code )?(\S+) nop', block.group(1))
        self.assertTrue(set(keys) >= {'Return', 'KP_Enter', 'space', 'Escape', 'Tab', 'Mod1+F4', 'Ctrl+n',
                                      'Shift+space', 'Ctrl+space', 'Mod1+Return'})
        self.assertNotIn('exec', block.group(1))


class BoxWindow(base.FakeWindow):
    def __init__(self):
        super().__init__()
        self.desk_front, self.boxed, self.can_box, self.deafs = True, [], True, []

    def desk_in_front(self):
        return self.desk_front

    def deaf(self, on):
        self.deafs.append(on)
        return True

    def box_front(self, keys_off_seconds):
        if not self.can_box:
            return False
        self.boxed.append(keys_off_seconds)
        self.show_desk()
        return True


class WebCtlBox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        settings_path = root / 'web.json'
        sites = [{'id': 'tax', 'name': 'Tax', 'url': 'https://www.tax.example.org/', 'hosts': ['tax.example.org']}]
        settings_path.write_text(json.dumps(tcsettings.web_settings(tcsettings.check(
            {'desk_url': 'https://desk.example.com/', 'web': {'sites': sites}}))))
        owner, group = os.stat(self.tmp.name).st_uid, os.stat(self.tmp.name).st_gid
        self.system, self.window = base.FakeSystem(owner), BoxWindow()
        self.out = io.StringIO()
        self.enterContext(redirect_stdout(self.out))
        self.clock = Clock()
        self.ctl = base.ctl_mod.Ctl(self.system, self.window, session=str(root / 'session'),
                                    settings_path=str(settings_path), web_uid=owner, web_gid=group, clock=self.clock)
        self.ctl.over_layer.ready_seconds = 0.05

        def spawn():
            proc = self.system.spawn_over()
            proc.catcher = self.ctl.over_layer
            return proc
        self.ctl.over_layer.spawn = spawn
        self.locked = False
        self.ctl.mark_locked = lambda: self.locked

    def box(self, args):
        return self.ctl.dispatch(self.system.kiosk.pw_uid, {'verb': 'box', 'args': args}, None)[0]

    def test_the_desk_comes_forward_and_the_web_window_comes_back(self):
        self.ctl.show()
        self.assertEqual(self.window.front, 'web')
        self.assertEqual(self.box({'open': True, 'kind': 'alert'}), {'raised': True})
        self.assertEqual(self.window.front, 'desk')
        self.assertEqual(self.window.boxed, [tcbox.KEYS_OFF_SECONDS])
        self.assertEqual(self.ctl.status()['box']['kind'], 'alert')
        self.assertEqual(self.box({'open': False}), {'back': True})
        self.assertEqual(self.window.front, 'web')                     # the window in front before
        self.assertIsNone(self.ctl.status()['box'])

    def test_with_the_desk_in_front_nothing_moves(self):
        self.assertEqual(self.box({'open': True, 'kind': 'confirm'}), {'raised': False})
        self.assertEqual(self.box({'open': False}), {'back': False})
        self.assertEqual(self.window.boxed, [])

    def test_never_over_the_lock_guest_or_a_support_question(self):
        self.ctl.show()
        self.locked = True
        self.assertEqual(self.box({'open': True, 'kind': 'alert'}), {'raised': False})
        self.locked = False
        self.window.desk_front = False                                  # Guest's workspace in front
        self.assertEqual(self.box({'open': True, 'kind': 'alert'}), {'raised': False})
        self.window.desk_front = True
        self.assertEqual(self.box({'open': True, 'kind': 'alert', 'support': True}), {'raised': False})
        self.assertEqual(self.window.boxed, [])
        self.assertEqual(self.window.front, 'web')
        self.assertEqual(self.box({'open': False}), {'back': False})    # nothing was moved: nothing comes back

    def test_a_box_that_waited_comes_forward_after_the_unlock(self):
        self.ctl.show()
        self.locked = True
        self.box({'open': True, 'kind': 'alert'})
        self.ctl.tick()
        self.assertEqual(self.window.boxed, [])
        self.locked = False
        self.ctl.tick()                                                 # the next round
        self.assertEqual(self.window.boxed, [tcbox.KEYS_OFF_SECONDS])
        self.assertEqual(self.box({'open': False}), {'back': True})

    def test_a_box_that_waited_for_support_comes_forward_when_told_again(self):
        self.ctl.show()
        self.assertEqual(self.box({'open': True, 'kind': 'confirm', 'support': True}), {'raised': False})
        self.ctl.tick()
        self.assertEqual(self.window.boxed, [])
        # the extension tells the box again when the question or view ended
        self.assertEqual(self.box({'open': True, 'kind': 'confirm', 'support': False}), {'raised': True})

    def test_the_box_after_the_quiet_time(self):
        self.ctl.show()
        for _ in range(tcbox.RAISES_MAX):
            self.box({'open': True, 'kind': 'alert'})
            self.box({'open': False})
        self.assertEqual(self.box({'open': True, 'kind': 'alert'}), {'raised': False})
        self.clock.now += tcbox.QUIET_SECONDS
        self.ctl.tick()
        self.assertEqual(self.window.front, 'desk')

    def test_a_box_that_stays_open_comes_forward_in_the_quiet_time(self):
        self.ctl.show()
        for _ in range(tcbox.RAISES_MAX):
            self.box({'open': True, 'kind': 'leave'})
            self.box({'open': False})
        self.assertEqual(self.box({'open': True, 'kind': 'leave'}), {'raised': False})   # noted only, at first
        self.clock.now += tcbox.STAYS_SECONDS - 1
        self.ctl.tick()
        self.assertEqual(self.window.front, 'web')
        self.clock.now += 1
        self.ctl.tick()                                                 # still open: it comes forward
        self.assertEqual(self.window.front, 'desk')

    @mock.patch.object(tcbox, 'NET_RAISE', True)
    def test_a_desk_that_does_not_answer_comes_forward_once_and_ctrl_backtick_brings_the_web_back(self):
        self.ctl.show()
        self.assertEqual(self.box({'open': True, 'kind': 'other', 'place': 'desk'}), {'raised': True})
        self.assertEqual(self.window.front, 'desk')
        self.assertEqual(self.window.boxed, [tcbox.LEAVE_KEYS_OFF_SECONDS])
        self.assertEqual(self.window.deafs[-1], True, 'sway takes Ctrl+`')
        self.assertTrue(self.ctl.web_back())
        self.assertEqual(self.window.front, 'web')
        self.assertEqual(self.window.deafs[-1], False)
        for _ in range(4):                                              # never again from tick, also after STAYS
            self.clock.now += tcbox.STAYS_SECONDS
            self.ctl.tick()
        self.box({'open': True, 'kind': 'other', 'place': 'desk'})      # told again (the helper reconnected)
        self.assertEqual(self.window.front, 'web')
        self.assertEqual(self.window.boxed, [tcbox.LEAVE_KEYS_OFF_SECONDS])
        self.assertTrue(self.ctl.switch_to_desk())                      # the person goes to the Desk again
        self.assertEqual((self.window.front, self.window.deafs[-1]), ('desk', True))
        self.assertTrue(self.ctl.web_back())
        self.assertEqual(self.box({'open': False}), {'back': False})
        self.assertEqual(self.window.deafs[-1], False)
        self.assertEqual(self.box({'open': True, 'kind': 'other'}), {'raised': True}, 'a new silent spell: once again')
        self.assertIn('brought forward once already', self.out.getvalue())

    @mock.patch.object(tcbox, 'NET_RAISE', True)
    def test_ctrl_backtick_by_sway_only_for_a_desk_that_does_not_answer(self):
        self.ctl.show()
        self.box({'open': True, 'kind': 'alert'})
        self.assertFalse(self.ctl.web_back())
        self.assertEqual(self.window.front, 'desk')
        self.assertNotIn(True, self.window.deafs)
        self.box({'open': False})
        self.box({'open': True, 'kind': 'other'})                       # raised: the Desk in front
        self.locked = True
        self.assertFalse(self.ctl.web_back(), 'never over the lock')

    @mock.patch.object(tcbox, 'NET_RAISE', True)
    def test_ctrl_backtick_by_sway_never_brings_the_browser_over_guest(self):
        self.ctl.show()
        self.box({'open': True, 'kind': 'other'})
        self.window.desk_front = False                                  # Guest came to the front meanwhile
        self.assertFalse(self.ctl.web_back())
        self.assertEqual(self.window.front, 'desk')

    @mock.patch.object(tcbox, 'NET_RAISE', True)
    def test_tick_wipe_and_show_put_the_mode_right(self):
        self.ctl.show()
        n = len(self.window.deafs)
        self.ctl.tick()
        self.assertEqual(len(self.window.deafs), n + 1, 'every round, also with no box open')
        self.ctl.show()
        self.assertEqual(self.window.deafs[-1], False)
        self.box({'open': True, 'kind': 'other'})
        self.assertEqual(self.window.deafs[-1], True)
        self.ctl.wipe()
        self.assertEqual(self.window.deafs[-1], False, 'no Web window: no way back to it')

    def test_the_owners_yes_is_the_switch_and_the_include_together(self):
        # what the yes will change: NET_RAISE True and the one include line; with both, the deaf mode web-ctl asks
        # for exists in sway's config with the binding the watch listens for, and the raise, the mode and the way back
        # work as built
        modes = modes_of(config_with_yes())
        self.assertIn(tcbox.DEAF_MODE, modes)
        self.assertIn(tcbox.DEAF_BINDING, modes[tcbox.DEAF_MODE].values())
        with mock.patch.object(tcbox, 'NET_RAISE', True):
            self.ctl.show()
            self.assertEqual(self.box({'open': True, 'kind': 'other'}), {'raised': True})
            self.assertEqual((self.window.front, self.window.deafs[-1]), ('desk', True))
            self.clock.now += 2 * tcbox.STAYS_SECONDS
            self.assertTrue(self.ctl.web_back())
            self.ctl.tick()
            self.assertEqual((self.window.front, self.window.deafs[-1]), ('web', False), 'not raised again')
            self.assertEqual(self.box({'open': False}), {'back': False})

    @mock.patch.object(tcbox, 'NET_RAISE', False)
    def test_while_the_owner_has_not_said_yes_a_desk_that_does_not_answer_is_only_logged(self):
        self.ctl.show()
        self.assertEqual(self.box({'open': True, 'kind': 'other'}), {'raised': False})
        self.ctl.tick()
        self.assertEqual(self.window.front, 'web', 'the Browser stays in front')
        self.assertEqual((self.window.boxed, self.window.deafs), ([], []), 'no raise, no deaf mode')
        self.assertFalse(self.ctl.web_back())
        self.assertIn('the Desk does not answer: only noted (not brought forward)', self.out.getvalue())
        self.box({'open': False})
        self.box({'open': True, 'kind': 'alert'})                       # a box the marks see: as before
        self.assertEqual(self.window.front, 'desk')

    @mock.patch.object(tcbox, 'NET_RAISE', False)
    def test_with_the_switch_off_the_tick_asks_for_the_default_mode_only_when_sway_took_no_change(self):
        self.ctl.show()
        self.window.box_mode_now = 'default'
        self.ctl.tick()
        self.assertEqual(self.window.deafs, [], 'the mode is known: nothing sent')
        self.window.box_mode_now = None                                  # the last try to leave a box's mode failed
        self.ctl.tick()
        self.assertEqual(self.window.deafs, [False])

    def test_every_box_told_says_whether_the_browser_was_in_front(self):
        self.box({'open': True, 'kind': 'alert', 'place': 'local'})
        self.box({'open': False})
        self.ctl.show()
        self.box({'open': True, 'kind': 'confirm', 'place': 'embedded'})
        out = self.out.getvalue()
        self.assertIn('box: alert box told (local page); the Browser in front: no', out)
        self.assertIn('box: confirm box told (embedded page); the Browser in front: yes', out)

    def test_leave_keeps_the_keys_off_longer(self):
        self.ctl.show()
        self.box({'open': True, 'kind': 'leave'})
        self.assertEqual(self.window.boxed, [tcbox.LEAVE_KEYS_OFF_SECONDS])
        self.assertGreater(tcbox.LEAVE_KEYS_OFF_SECONDS, tcbox.KEYS_OFF_SECONDS)
        self.assertEqual(tcbox.keys_off_seconds('alert'), tcbox.KEYS_OFF_SECONDS)

    def test_ctrl_backtick_and_alt_space_always_hide_the_web_window_while_a_box_is_open(self):
        self.ctl.show()
        self.ctl.desk_over = True                                       # the Desk does its popups over the Web window
        for _ in range(tcbox.RAISES_MAX):
            self.box({'open': True, 'kind': 'alert'})
            self.box({'open': False})
        self.box({'open': True, 'kind': 'alert'})                       # the fourth: noted only
        self.assertEqual(self.window.front, 'web')
        self.assertTrue(self.ctl.switch_to_desk())
        self.assertEqual(self.window.front, 'desk')
        self.box({'open': False})
        self.assertEqual(self.window.front, 'desk', 'the person went to the Desk: the Web window stays hidden')
        self.ctl.show()
        self.box({'open': True, 'kind': 'prompt', 'support': True})     # waits (a support question)
        self.assertTrue(self.ctl.desk_word('home'))
        self.assertEqual(self.window.front, 'desk')
        self.ctl.show()
        self.assertTrue(self.ctl.desk_word('commands'))
        self.assertEqual(self.window.front, 'desk')
        self.box({'open': False})
        self.ctl.show()
        self.assertTrue(self.ctl.switch_to_desk())                      # no box: the Desk decides, as before
        self.assertEqual(self.window.front, 'web')

    def test_a_raise_is_over_when_the_web_window_is_chosen_again(self):
        self.ctl.show()
        self.box({'open': True, 'kind': 'alert'})
        self.ctl.show()                                                 # the Web button while the box is open
        self.box({'open': True, 'kind': 'alert'})                       # another frame's box: forward again
        self.assertEqual(len(self.window.boxed), 2)

    def test_the_web_window_does_not_come_back_over_the_lock(self):
        self.ctl.show()
        self.box({'open': True, 'kind': 'prompt'})
        self.locked = True
        self.assertEqual(self.box({'open': False}), {'back': False})
        self.assertEqual(self.window.front, 'desk')

    def test_box_after_box_does_not_take_the_web_window_away_for_good(self):
        self.ctl.show()
        for _ in range(tcbox.RAISES_MAX):
            self.assertEqual(self.box({'open': True, 'kind': 'alert'}), {'raised': True})
            self.box({'open': False})
            self.clock.now += 2
        self.assertEqual(self.window.front, 'web')
        self.assertEqual(self.box({'open': True, 'kind': 'alert'}), {'raised': False})
        self.assertEqual(self.window.front, 'web')

    def test_an_unknown_kind_and_a_bad_request(self):
        self.ctl.show()
        # "other" is the net's kind (box.js sends only the four kinds): raised only with tcbox.NET_RAISE on
        self.assertEqual(self.box({'open': True, 'kind': 'Some page text'}), {'raised': tcbox.NET_RAISE})
        self.assertEqual(self.ctl.status()['box']['kind'], 'other')
        with self.assertRaises(base.ctl_mod.CtlError):
            self.box({'open': 'yes'})

    def test_a_kiosk_start_forgets_the_box(self):
        self.ctl.show()
        self.box({'open': True, 'kind': 'alert'})
        old, base.ctl_mod.tcweb.TOKEN = base.ctl_mod.tcweb.TOKEN, os.path.join(self.tmp.name, 'token')
        try:
            self.ctl.dispatch(0, {'verb': 'kiosk-start'}, None)
        finally:
            base.ctl_mod.tcweb.TOKEN = old
        self.assertIsNone(self.ctl.status()['box'])

    def test_the_place_is_logged_as_a_word(self):
        out = io.StringIO()
        with mock.patch.object(base.ctl_mod, 'log', lambda text: out.write(text + '\n')):
            self.ctl.show()
            self.assertEqual(self.box({'open': True, 'kind': 'prompt', 'place': 'local'}), {'raised': True})
            self.box({'open': False})
            self.ctl.show()
            self.box({'open': True, 'kind': 'alert', 'place': 'https://secret.example/'})
        self.assertIn('prompt box in the Desk (local page): the Desk is in front', out.getvalue())
        self.assertIn('alert box in the Desk (Desk)', out.getvalue())
        self.assertNotIn('secret', out.getvalue())

    def test_nothing_of_the_page_is_logged(self):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(base.ctl_mod, 'log', lambda text: out.write(text + '\n')):
            self.ctl.show()
            self.box({'open': True, 'kind': 'Secret page text'})
        self.assertNotIn('Secret', out.getvalue())


class Host(unittest.TestCase):
    def test_the_mark_goes_on_with_its_kind_only(self):
        calls = []
        self.assertTrue(base.host_mod.box_tell({'type': 'box', 'open': True, 'kind': 'alert', 'support': True,
                                                'text': 'x'}, lambda v, a: calls.append((v, a))))
        self.assertTrue(base.host_mod.box_tell({'type': 'box', 'open': False}, lambda v, a: calls.append((v, a))))
        self.assertFalse(base.host_mod.box_tell({'type': 'box', 'open': 'yes'}, lambda v, a: calls.append((v, a))))
        self.assertEqual(calls, [('box', {'open': True, 'kind': 'alert', 'support': True, 'place': 'desk'}),
                                 ('box', {'open': False})])
        calls.clear()
        for place, told in (('local', 'local'), ('embedded', 'embedded'), ('https://a.example/x', 'desk')):
            base.host_mod.box_tell({'open': True, 'kind': 'alert', 'place': place}, lambda v, a: calls.append(a))
            self.assertEqual(calls.pop()['place'], told)       # a word, never an address

        def down(verb, args):
            raise base.host_mod.tcweb.CtlError('not-running', 'no service', 503)
        self.assertFalse(base.host_mod.box_tell({'open': True, 'kind': 'alert'}, down))


class Extension(unittest.TestCase):
    def test_both_scripts_run_in_every_frame_before_the_page(self):
        manifest = json.loads((EXTENSION / 'manifest.json').read_text())
        entries = {tuple(e['js']): e for e in manifest['content_scripts']}
        main, bridge = entries[('box-main.js',)], entries[('box.js',)]
        for entry in (main, bridge):
            self.assertEqual((entry['run_at'], entry['all_frames'], entry['match_origin_as_fallback']),
                             ('document_start', True, True))
        self.assertEqual(main.get('world'), 'MAIN')
        self.assertNotIn('world', bridge)
        alive = entries[('alive.js',)]
        self.assertEqual((alive['run_at'], alive['all_frames'], alive['match_origin_as_fallback']),
                         ('document_start', True, True))
        self.assertNotIn('world', alive, "the extension's world: a page cannot answer for itself")

    def test_only_the_kind_crosses_and_never_by_post_message(self):
        main = (EXTENSION / 'box-main.js').read_text()
        bridge = (EXTENSION / 'box.js').read_text()
        for name in ('alert', 'confirm', 'prompt', 'beforeunload', 'onbeforeunload'):
            self.assertIn(name, main)
        self.assertNotIn('postMessage(', main)
        self.assertIn("stringify({open, kind})", main)                 # the box's text never leaves
        self.assertIn("line.postMessage({open: msg.open, kind: msg.kind})", bridge)

    def test_the_page_never_reaches_the_link(self):
        main = (EXTENSION / 'box-main.js').read_text()
        code = '\n'.join(line for line in main.splitlines() if not line.lstrip().startswith('//'))
        self.assertNotRegex(code, r'\.call\(|\.apply\(|\.bind\(', 'only the kept Reflect.apply')
        self.assertIn('apply(dispatch, link, [', code)
        self.assertIn('const apply = Reflect.apply;', code)

    def test_leave_site_follows_the_browser(self):
        main = (EXTENSION / 'box-main.js').read_text()
        self.assertIn('if (!trusted(e)) return;', main)                 # a made-up "beforeunload" marks nothing
        self.assertIn('result !== null && result !== undefined', main)  # the handler's answer, as the browser
        self.assertIn('hasBeenActive', main)                            # only in a frame the person touched
        self.assertNotIn("'addEventListener', {", main)                 # the page's own listeners are left as they are

    def test_the_background_keeps_one_entry_per_frame(self):
        text = (EXTENSION / 'background.js').read_text()
        self.assertIn("line.name !== 'thinclient-box'", text)
        self.assertNotIn('top !== deskOrigin', text)                    # every page of the kiosk window counts
        self.assertIn("return deskOrigin && top === deskOrigin ? 'desk' : 'local';", text)
        self.assertIn("if (sender.frameId && originOf(sender.url) !== top) return 'embedded';", text)
        self.assertIn('place: mark.place', text)
        self.assertIn("last.type === 'request' || last.type === 'active'", text)   # a question or a view: it waits
        self.assertIn('line.onDisconnect.addListener', text)            # the frame went: its box is forgotten
        self.assertIn('boxAgain();', text)                              # told again after the helper came back
        self.assertNotIn('boxTabs', text)

# A browser made in node for box-main.js (29 December 2026): Event's isTrusted is "unforgeable" as in Chromium, on
# each event itself with a getter that refuses anything but a real event; a frame the person touched or not; the
# marks are read on the element box-main.js shares with box.js.
BROWSER = r'''
const vm = require('vm');
const fs = require('fs');
const real = new WeakSet(), byBrowser = new WeakSet();
const IS_TRUSTED = Object.getOwnPropertyDescriptor({get isTrusted() {
  if (!real.has(this)) throw new TypeError('Illegal invocation');
  return byBrowser.has(this);
}}, 'isTrusted').get;
function realm() {                                     // each page its own classes, as each frame in a browser
  class EventTarget {                                    // at the target: capture listeners first, each in its order
    addEventListener(type, fn, capture) {
      if (!this.l) this.l = {};
      (this.l[type] = this.l[type] || []).push({fn, capture: capture === true || !!(capture && capture.capture)});
    }
    dispatchEvent(e) {
      const all = ((this.l || {})[e.type] || []).slice();
      e.ph = 2;                                          // AT_TARGET while being sent, NONE (0) after
      try {
        for (const one of all.filter((x) => x.capture).concat(all.filter((x) => !x.capture))) {
          if (e.stopped) break;
          one.fn.call(this, e);
        }
      } finally { e.ph = 0; }
      return !e.defaultPrevented;
    }
  }
  class Event {
    constructor(type, init) {
      this.t = type; this.cancelable = !!(init && init.cancelable); this.dp = false; real.add(this);
      Object.defineProperty(this, 'isTrusted', {get: IS_TRUSTED, enumerable: true, configurable: false});
    }
    get type() { return this.t; }
    get eventPhase() { return this.ph || 0; }
    preventDefault() { if (this.cancelable) this.dp = true; }
    stopImmediatePropagation() { this.stopped = true; }
    get defaultPrevented() { return this.dp; }
  }
  class CustomEvent extends Event {
    constructor(type, init) { super(type, init); this.d = init && init.detail; }
    get detail() { return this.d; }
  }
  class BeforeUnloadEvent extends Event {
    get returnValue() { return this.rv || ''; }
    set returnValue(v) { this.rv = String(v); }
  }
  return {EventTarget, Event, CustomEvent, BeforeUnloadEvent};
}
class UserActivation { constructor(on) { this.on = on; } get hasBeenActive() { return this.on; } }
function page(source, touched) {
  const R = realm();
  const {EventTarget, Event, CustomEvent, BeforeUnloadEvent} = R;
  const window = new EventTarget();
  let handler = null;
  Object.defineProperty(window, 'onbeforeunload', {configurable: true, get: () => handler, set: (v) => { handler = v; }});
  window.alert = () => undefined;
  const root = {children: [], append(c) { this.children.push(c); c.parent = this; }};
  const document = {documentElement: root, createElement(tag) {
    const el = new EventTarget(); el.localName = tag; el.parent = null;
    Object.defineProperty(el, 'isConnected', {get: () => el.parent !== null});
    el.remove = () => { if (el.parent) { el.parent.children.splice(el.parent.children.indexOf(el), 1); el.parent = null; } };
    return el;
  }};
  const warned = [];
  vm.runInContext(source, vm.createContext({window, document, navigator: {userActivation: new UserActivation(touched)},
    Event, CustomEvent, EventTarget, BeforeUnloadEvent, setTimeout, console: {warn: (...a) => warned.push(a.join(' '))}}));
  const marks = [];
  const link = root.children[0];
  link.addEventListener('thinclient-box', (e) => marks.push(JSON.parse(e.detail)));
  link.remove();                                       // box.js took it
  return {window, marks, warned, R};
}
function leaving(p) {                                  // the browser's own "beforeunload", the page's form unsaved
  const e = new p.R.BeforeUnloadEvent('beforeunload', {cancelable: true});
  byBrowser.add(e);
  p.window.dispatchEvent(e);
  return e;
}
const source = fs.readFileSync(process.argv[2], 'utf8');
const GETTER = /const trustedGet = \(\(\) => \{[\s\S]*?\n  \}\)\(\);/;
const FALLBACK = /if \(!trustedGet\) \{[\s\S]*?return true;\n    \}/;
// the code of 28 December 2026: the getter looked for on Event.prototype only, and nothing counted without it
const prototypeOnly = source.replace(GETTER,
  "const trustedGet = (Object.getOwnPropertyDescriptor(Event.prototype, 'isTrusted') || {}).get || null;")
  .replace(FALLBACK, 'if (!trustedGet) return false;');
const noGetter = source.replace(GETTER, 'const trustedGet = null;');
const out = {replaced: GETTER.test(source) && FALLBACK.test(source)};
const unsaved = (p) => p.window.addEventListener('beforeunload', (e) => e.preventDefault());

const first = page(source, true); unsaved(first); leaving(first); out.leave = first.marks.slice();
first.window.alert('x'); out.alert = first.marks.slice(out.leave.length);
let p;
p = page(source, false); unsaved(p); leaving(p); out.untouched = p.marks;
p = page(prototypeOnly, true); unsaved(p); leaving(p); out.prototypeOnly = p.marks;
p = page(source, true); unsaved(p);
p.window.dispatchEvent(new p.R.Event('beforeunload', {cancelable: true}));
p.window.dispatchEvent(new p.R.CustomEvent('beforeunload', {cancelable: true}));
out.madeByPage = p.marks;
const ours = p.window.l.beforeunload[0].fn;            // box-main.js's listener, the first of all
out.oursCaptures = p.window.l.beforeunload[0].capture;
const sample = new p.R.BeforeUnloadEvent('beforeunload', {cancelable: true}); byBrowser.add(sample); sample.dp = true;   // prevented without the page's call
const custom = new p.R.CustomEvent('beforeunload', {cancelable: true}); custom.preventDefault();
const proto = Object.create(p.R.Event.prototype); proto.dp = true;
out.forged = {};
for (const [name, thing] of [['plain', {type: 'beforeunload', isTrusted: true, defaultPrevented: true, dp: true}],
                             ['prototype', proto],
                             ['proxy', new Proxy(sample, {})],
                             ['custom', custom]]) {          // each one cancelled: a 0 means the trust was refused
  try { ours(thing); out.forged[name] = p.marks.length; } catch (err) { out.forged[name] = 'threw ' + err.message; }
}
sample.preventDefault(); out.forged.keptAndCancelledLater = p.marks.length;   // real, but no longer being sent
const forgedPage = p;
p = page(source, true); p.window.l.beforeunload = [];   // document.open(): the window's listeners are erased
unsaved(p); leaving(p); out.afterOpen = p.marks.slice();
p = page(source, true);                                // the page's own capture listener stops the others
p.window.addEventListener('beforeunload', (e) => { e.stopImmediatePropagation(); e.preventDefault(); }, true);
leaving(p); out.stopped = p.marks.slice();
const lost = page(noGetter, true); unsaved(lost); leaving(lost);
lost.window.dispatchEvent(new lost.R.Event('beforeunload', {cancelable: true}));
out.noGetter = lost.marks.slice(); out.noGetterWarned = lost.warned.length;
setTimeout(() => { out.leaveLater = first.marks.slice(0, 1).concat(first.marks.slice(3)); out.forgedLater = forgedPage.marks.length;
  console.log(JSON.stringify(out)); }, 20);
'''


@unittest.skipUnless(shutil.which('node'), 'needs node')
class LeaveInBrowser(unittest.TestCase):
    """box-main.js run in a made-up browser whose isTrusted sits on each event, as in Chromium."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder:
            probe = Path(folder) / 'probe.js'
            probe.write_bytes(BROWSER.encode('utf-8'))
            done = subprocess.run(['node', str(probe), str(EXTENSION / 'box-main.js')], capture_output=True,
                                  text=True, encoding='utf-8')
        if done.returncode:
            raise AssertionError(done.stderr[:1500])
        cls.out = json.loads(done.stdout)

    def test_an_unsaved_form_is_marked(self):
        self.assertEqual(self.out['leave'], [{'open': True, 'kind': 'leave'}])

    def test_the_mark_ends_once_the_question_is_answered(self):
        self.assertEqual(self.out['leaveLater'], [{'open': True, 'kind': 'leave'}, {'open': False, 'kind': 'leave'}])

    def test_alert_still_marked(self):
        self.assertEqual(self.out['alert'], [{'open': True, 'kind': 'alert'}, {'open': False, 'kind': 'alert'}])

    def test_only_in_a_touched_frame(self):
        self.assertEqual(self.out['untouched'], [])

    def test_a_prototype_lookup_misses_it(self):
        self.assertTrue(self.out['replaced'])
        self.assertEqual(self.out['prototypeOnly'], [])     # the mistake of 28 December 2026, caught by this browser

    def test_without_the_getter_every_beforeunload_counts_and_it_is_said_once(self):
        self.assertEqual(self.out['noGetter'], [{'open': True, 'kind': 'leave'}, {'open': True, 'kind': 'leave'}])
        self.assertEqual(self.out['noGetterWarned'], 1)

    def test_the_event_itself_is_seen_after_document_open(self):
        self.assertEqual(self.out['afterOpen'], [{'open': True, 'kind': 'leave'}])

    def test_a_capture_listener_of_the_page_does_not_silence_it(self):
        self.assertTrue(self.out['oursCaptures'])
        self.assertEqual(self.out['stopped'], [{'open': True, 'kind': 'leave'}])

    def test_an_event_made_by_the_page_marks_nothing(self):
        self.assertEqual(self.out['madeByPage'], [])

    def test_a_forged_event_marks_nothing_and_breaks_nothing(self):
        self.assertEqual(self.out['forged'], {'plain': 0, 'prototype': 0, 'proxy': 0, 'custom': 0,
                                              'keptAndCancelledLater': 0})
        self.assertEqual(self.out['forgedLater'], 0)


# background.js's net (review of 29 December 2026): its frames asked by document, a frame silent after an answer told
# as a box of no known kind once, "closed" when it answers again or goes. The clock and the rounds are driven by the steps.
NET = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson] = process.argv.slice(2);
const steps = JSON.parse(stepsJson);
const native = [], asked = [];
let now = 0, round = null, frames = {1: []}, gone_ = null;
const reconnects = [];
const waiting = new Map(), answering = new Set(), gone = new Set();
const ev = () => ({addListener: () => {}});
const chrome = {
  runtime: {connectNative: () => ({onMessage: ev(), onDisconnect: {addListener: (f) => { gone_ = f; }},
                                   postMessage: (m) => native.push(m)}),
            onMessage: ev(), onConnect: ev(), getURL: (x) => x, id: 'x', lastError: undefined},
  tabs: {query: (q, cb) => { const all = Object.keys(frames).map((id) => ({id: Number(id), url: 'https://desk.example.com/'}));
                             return cb ? cb(all) : Promise.resolve(all); },
         sendMessage: (tabId, msg, opts) => {
           asked.push(opts && opts.documentId);
           const id = opts && opts.documentId;
           if (gone.has(id)) return Promise.reject(new Error('gone'));
           if (answering.has(id)) return Promise.resolve({alive: true});
           return new Promise((ok, no) => waiting.set(id, {ok, no}));
         },
         update: () => {}, onCreated: ev(), onUpdated: ev(), onRemoved: ev()},
  webNavigation: {onErrorOccurred: ev(), onCommitted: ev(), onBeforeNavigate: ev(),
                  getAllFrames: ({tabId}) => Promise.resolve(frames[tabId] || [])},
  webRequest: {onCompleted: ev()},
  windows: {onCreated: ev(), getAll: () => {}},
};
const fetch = () => Promise.resolve({json: () => ({desk: 'https://desk.example.com/'})});
const performance = {now: () => now};
vm.runInNewContext(fs.readFileSync(script, 'utf-8'),
  {chrome, fetch, URL, performance, setTimeout: (f, ms) => { if (ms === 5000) reconnects.push(f); return 0; }, setInterval: (f, ms) => { if (ms === 2000) round = f; return 0; },
   Map, Set, Date, console, Number, Array, JSON, Object, Math, Promise});
const flush = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)); };
const show = (list) => { frames = {1: list.map(([documentId, frameId, url]) => ({documentId, frameId, url}))}; };
const live = (id) => { answering.add(id); const w = waiting.get(id); if (w) { waiting.delete(id); w.ok({alive: true}); } };
const deaf = (id) => { answering.delete(id); };
const drop = () => gone_();                  // the helper went away
const again = () => reconnects.shift()();   // and came back
const leave = (id) => { gone.add(id); const w = waiting.get(id); if (w) { waiting.delete(id); w.no(new Error('gone')); } };
(async () => {
  await flush();
  native.splice(0);                          // the helper's first line at the start ("closed": nothing open)
  const out = [];
  for (const s of steps) {
    if (s.startsWith('at ')) { now = Number(s.slice(3)); round(); await flush(); out.push(native.filter((m) => m.type === 'box').length); continue; }
    vm.runInNewContext(s, {show, live, deaf, leave, drop, again});
    await flush();
  }
  console.log(JSON.stringify({box: native.filter((m) => m.type === 'box'), asked, counts: out,
                              notes: native.filter((m) => m.type === 'box-note')}));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class Net(unittest.TestCase):
    """background.js asks every frame of the Desk's window whether it answers; a silent one is told as a box."""

    def run_net(self, *steps):
        with tempfile.TemporaryDirectory() as folder:
            probe = Path(folder) / 'net.js'
            probe.write_bytes(NET.encode('utf-8'))
            done = subprocess.run(['node', str(probe), str(EXTENSION / 'background.js'), json.dumps(list(steps))],
                                  capture_output=True, text=True, encoding='utf-8', timeout=30)
        if done.returncode:
            raise AssertionError(done.stderr[:1500])
        return json.loads(done.stdout.strip().splitlines()[-1])

    FRAMES = "show([['top', 0, 'https://desk.example.com/'], ['f1', 1, 'https://desk.example.com/a'], " \
             "['f2', 2, 'https://files.example.com/x'], ['f3', 3, 'https://desk.example.com/b'], " \
             "['f4', 4, 'https://desk.example.com/c'], ['f5', 5, 'https://mail.example.com/']])"

    def test_a_silent_frame_is_told_once_and_closed_when_it_answers(self):
        out = self.run_net(self.FRAMES, "['top','f1','f2','f3','f4','f5'].forEach(live)", 'at 0', "deaf('f5')",
                           'at 2000', 'at 4000', 'at 6000', 'at 8000', 'at 10000', 'at 12000', "live('f5')", 'at 14000')
        self.assertEqual(out['box'], [{'type': 'box', 'open': True, 'kind': 'other', 'place': 'embedded',
                                       'support': False}, {'type': 'box', 'open': False}])
        self.assertEqual(out['counts'], [0, 0, 0, 0, 1, 1, 1, 2], 'told after 6 s, once for the spell')
        self.assertIn('f5', out['asked'], 'every frame, also the sixth')

    def test_one_question_at_a_time_for_a_silent_frame(self):
        out = self.run_net(self.FRAMES, "['top','f1','f2','f3','f4'].forEach(live)", "live('f5')", 'at 0', "deaf('f5')",
                           'at 2000', 'at 4000', 'at 6000', 'at 8000')
        self.assertEqual(out['asked'].count('f5'), 2, 'the question still out is not asked again')

    def test_a_frame_that_never_answered_is_not_counted(self):
        out = self.run_net(self.FRAMES, "['top','f1','f2','f3','f4'].forEach(live)", 'at 0', 'at 2000', 'at 4000',
                           'at 6000', 'at 8000', 'at 10000')
        self.assertEqual(out['box'], [], 'f5 never answered: a page without alive.js, or one still loading')

    def test_a_late_round_counts_the_silence_from_then_on(self):
        out = self.run_net(self.FRAMES, "['top','f1','f2','f3','f4','f5'].forEach(live)", 'at 0', "deaf('f5')",
                           'at 2000', 'at 20000', 'at 22000', 'at 24000', 'at 26000')
        self.assertEqual(out['counts'], [0, 0, 0, 0, 0, 1])

    def test_with_two_silent_frames_closed_only_when_none_is_left(self):
        out = self.run_net(self.FRAMES, "['top','f1','f2','f3','f4','f5'].forEach(live)", 'at 0', "deaf('f4')",
                           "deaf('f5')", 'at 2000', 'at 4000', 'at 6000', 'at 8000', "live('f4')", 'at 10000',
                           "live('f5')", 'at 12000')
        self.assertEqual(out['counts'], [0, 0, 0, 0, 1, 1, 2], 'no "closed" while f5 is still silent')

    def test_a_top_frame_without_our_scripts_is_said_once(self):
        out = self.run_net(self.FRAMES, "['f1','f2','f3','f4','f5'].forEach(live)", "leave('top')", 'at 0', 'at 2000',
                           'at 4000', 'at 6000', 'at 8000')
        self.assertEqual(out['notes'], [{'type': 'box-note', 'note': 'no-script'}])
        self.assertEqual(out['box'], [])

    def test_a_closed_lost_without_the_helper_is_told_when_it_is_back(self):
        out = self.run_net(self.FRAMES, "['top','f1','f2','f3','f4','f5'].forEach(live)", 'at 0', "deaf('f5')",
                           'at 2000', 'at 8000', 'drop()', "live('f5')", 'at 10000', 'again()')
        self.assertEqual([b['open'] for b in out['box']], [True, False], '"closed" told again once the helper is back')

    def test_a_frame_that_went_is_no_box(self):
        out = self.run_net(self.FRAMES, "['top','f1','f2','f3','f4','f5'].forEach(live)", 'at 0', "deaf('top')",
                           'at 2000', 'at 8000', "leave('top')",
                           "show([['f1', 1, 'https://desk.example.com/a']])", 'at 10000')
        self.assertEqual([b['open'] for b in out['box']], [True, False])
        self.assertEqual(out['box'][0]['place'], 'desk')


class LocalPages(unittest.TestCase):
    """The second line behind the raise for every page of the kiosk window (review of 28 December 2026): no page of
    ours calls alert, confirm or prompt, so no box of ours waits anywhere."""
    CALL = re.compile(r'(?<![\w.$])(?:window\.)?(?:alert|confirm|prompt)\s*\(')

    def test_no_page_of_ours_opens_a_box(self):
        root = base.RFS
        files = [f for d in ('usr/share/thinclient/pages', 'usr/share/thinclient/web',
                             'usr/share/thinclient/web-extension', 'usr/share/thinclient/consent-extension')
                 for f in sorted((root / d).rglob('*')) if f.suffix in ('.html', '.js') and f.name != 'box-main.js']
        files += [root / 'usr/local/sbin' / n for n in ('thinclient-wifi', 'thinclient-enrol', 'thinclient-tailnet',
                                                         'thinclient-profile-ctl')]
        files.append(root / 'usr/local/lib/thinclient/tclook.py')
        self.assertGreater(len(files), 10)
        for path in files:
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                if line.lstrip().startswith(('//', '#', '*')):
                    continue
                self.assertIsNone(self.CALL.search(line), f'{path.name}:{number}')


if __name__ == '__main__':
    unittest.main()
