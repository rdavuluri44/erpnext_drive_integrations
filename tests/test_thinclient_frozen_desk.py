"""A Desk that does not answer Ctrl+` (owner, 1 January 2027: "yes, show the frozen-Desk box after 6 seconds", then
"build numbers 16 to 20 into the current build"; CONTRACT section 9, "A Desk that does not answer").

tcfrozen (the wait, the ids, web-ctl's side of the box program), the box program (thinclient-desk-box: its texts and
keys, faked at the wire), sway's mode thinclient-keys and tcwindow's side of it, thinclient-web-ctl's requests
"desk-keys" and "key-taken" and its timer, the consent host, the lock, the setting and the consent extension
(desk-link.js, background.js, ctrl-words.js) are imported or run for real; only sway, the child process, /proc and
Chromium are faked. What needs a real screen is in the thin-client guide (section 7, "A Desk that does not answer
Ctrl+`"). Written with AI assistance (Claude)."""
import io
import json
import os
import re
import shutil
import struct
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

RFS, MODULE, EXTENSION = base.RFS, base.MODULE, base.EXTENSION
SWAY_CONFIG = RFS / 'usr/share/thinclient/sway/config'
ctl_mod, host_mod = base.ctl_mod, base.host_mod
box_prog = base.load('thinclient_desk_box', RFS / 'usr/local/sbin/thinclient-desk-box')
lockd = base.load('thinclient_lock_frozen', RFS / 'usr/local/sbin/thinclient-lock')

TITLE = "The Desk isn't answering."
NOTE = "What isn't saved will be lost."


class Clock:
    def __init__(self):
        self.now = 500.0

    def __call__(self):
        return self.now


# ---------- the rules (tcfrozen) ----------

class Rules(unittest.TestCase):
    def test_the_time_and_its_limits(self):
        self.assertEqual(tcfrozen.ANSWER_SECONDS, 6)
        self.assertEqual(tcfrozen.ANSWER_RANGE, (3, 30))
        for good in (3, 6, 30):
            self.assertEqual(tcfrozen.answer_seconds(good), good)
        for bad in (2, 31, True, 6.5, '6', None):
            self.assertEqual(tcfrozen.answer_seconds(bad), 6, repr(bad))

    def test_ids(self):
        ids = tcfrozen.Ids(start='ab12')
        one, two = ids.new(), ids.new()
        self.assertNotEqual(one, two)
        for kid in (one, two, tcfrozen.Ids().new()):
            self.assertTrue(tcfrozen.id_ok(kid), kid)
        for bad in ('', 'x' * 65, 'a b', 'a_b', 5, None, 'é'):
            self.assertFalse(tcfrozen.id_ok(bad), repr(bad))
        self.assertTrue(tcfrozen.id_ok('A-9' * 21 + 'z'))   # 64

    def test_six_seconds_after_the_first_press_also_a_single_one(self):
        clock = Clock()
        wait = tcfrozen.Wait(clock=clock)
        self.assertIsNone(wait.due())
        self.assertTrue(wait.press('k-1', 'app-next'))
        self.assertEqual(wait.due(), 6)
        clock.now += 5.9
        self.assertAlmostEqual(wait.due(), 0.1)
        clock.now += 0.1
        self.assertAlmostEqual(wait.due(), 0)

    def test_more_presses_neither_start_it_anew_nor_a_second_wait(self):
        clock = Clock()
        wait = tcfrozen.Wait(clock=clock)
        self.assertTrue(wait.press('k-1', 'app-next'))
        clock.now += 4
        self.assertFalse(wait.press('k-2', 'app-next'))
        self.assertFalse(wait.press('k-3', 'app-previous'))
        self.assertEqual(wait.due(), 2)
        self.assertTrue(wait.answered('k-2'), 'an answer to a later press ends the wait too (CONTRACT, 1 January 2027)')
        self.assertIsNone(wait.due())
        self.assertFalse(wait.waiting())
        self.assertFalse(wait.answered('k-1'), 'the wait is over: a late answer changes nothing')

    def test_an_answer_to_any_press_from_the_first_on_ends_the_wait_not_one_from_before(self):
        clock = Clock()
        wait = tcfrozen.Wait(clock=clock)
        self.assertFalse(wait.press('k-0', 'app-previous'))          # before the wait: not one of its presses
        self.assertTrue(wait.press('k-1', 'app-next'))
        for n in range(2, 202):                                      # a key held down: 200 repeats
            wait.press(f'k-{n}', 'app-next')
        self.assertFalse(wait.answered('k-0'))
        self.assertTrue(wait.waiting())
        self.assertTrue(wait.answered('k-201'), 'the newest repeat')
        self.assertFalse(wait.waiting())
        wait.press('k-300', 'app-next')
        for n in range(301, 301 + tcfrozen.SINCE_MAX + 5):
            wait.press(f'k-{n}', 'app-next')
        self.assertTrue(wait.known('k-300'), 'the first stays')
        self.assertLessEqual(len(wait.after), tcfrozen.SINCE_MAX)
        self.assertTrue(wait.answered('k-300'))

    def test_a_new_page_forgets_the_hold_too(self):
        clock = Clock()
        wait = tcfrozen.Wait(clock=clock)
        wait.press('k-1', 'app-next')
        wait.hold(True)
        wait.drop()
        self.assertTrue(wait.held, 'Wait or the lock: a box of the Desk still holds the page')
        wait.drop(forget=True)
        self.assertFalse(wait.held, 'a new page: no box of the old one holds it')
        wait.press('k-2', 'app-next')
        self.assertEqual(wait.due(), 6)

    def test_app_previous_alone_starts_no_wait(self):
        wait = tcfrozen.Wait(clock=Clock())
        self.assertFalse(wait.press('k-1', 'app-previous'))
        self.assertFalse(wait.waiting())
        self.assertTrue(wait.known('k-1'))

    def test_a_box_of_the_desk_holds_the_time(self):
        clock = Clock()
        wait = tcfrozen.Wait(clock=clock)
        wait.press('k-1', 'app-next')
        clock.now += 2
        wait.hold(True)
        self.assertIsNone(wait.due())
        clock.now += 100
        wait.hold(False)
        self.assertEqual(wait.due(), 4, 'the time held does not count')

    def test_after_wait_only_a_new_press_and_six_seconds(self):
        clock = Clock()
        wait = tcfrozen.Wait(clock=clock)
        wait.press('k-1', 'app-next')
        clock.now += 6
        wait.drop()
        self.assertIsNone(wait.due())
        clock.now += 60
        self.assertIsNone(wait.due())
        self.assertTrue(wait.press('k-2', 'app-next'))
        self.assertEqual(wait.due(), 6)

    def test_the_ids_waited_for_are_few(self):
        wait = tcfrozen.Wait(clock=Clock())
        for n in range(tcfrozen.SENT_MAX + 10):
            wait.press(f'k-{n}', 'app-previous')
        self.assertEqual(len(wait.sent), tcfrozen.SENT_MAX)
        self.assertFalse(wait.known('k-0'))
        wait.drop(forget=True)
        self.assertEqual(wait.sent, [])


class BoxSide(unittest.TestCase):
    def test_show_hide_and_the_answer(self):
        procs, answers = [], []

        def spawn():
            procs.append(base.FakeProc(True))
            return procs[-1]
        box = tcfrozen.Box(spawn, on_answer=answers.append, log=lambda *_: None)
        self.assertTrue(box.show(1.25))
        self.assertEqual(procs[0].lines, [{'show': True, 'scale': 1.25}])
        self.assertTrue(box.shown)
        box.take('wait\n', procs[0])
        self.assertEqual((answers, box.shown), (['wait'], False))
        box.take('anything\n', procs[0])
        box.take('reload\n', base.FakeProc(True))          # not the running program: nothing
        self.assertEqual(answers, ['wait'])
        self.assertTrue(box.show())
        self.assertTrue(box.hide())
        self.assertFalse(box.hide(), 'already hidden')
        self.assertEqual(procs[0].lines[-1], {'show': False})
        box.stop()
        self.assertEqual(procs[0].returncode, -15)

    def test_no_program_no_box(self):
        box = tcfrozen.Box(None, log=lambda *_: None)
        self.assertFalse(box.show())
        self.assertFalse(box.shown)


# ---------- the box program ----------

class BoxProgram(unittest.TestCase):
    def test_the_words_exactly(self):
        self.assertEqual(box_prog.TITLE, TITLE)
        self.assertEqual(box_prog.NOTE, NOTE)
        self.assertEqual(box_prog.BUTTONS, (('wait', 'Wait'), ('reload', 'Load again')))
        self.assertTrue((RFS / 'usr/local/sbin/thinclient-desk-box').read_text(encoding='utf-8')
                        .startswith('#!/usr/bin/python3\n'))
        self.assertIn('chmod 755 "$root/usr/local/sbin/thinclient-desk-box"',
                      (MODULE / 'customize.sh').read_text(encoding='utf-8'))
        self.assertEqual(tcfrozen.PROGRAM, '/usr/local/sbin/thinclient-desk-box')

    def test_the_keys(self):
        k = box_prog
        self.assertEqual(k.key_action(k.KEY_ESC, False, 'reload'), ('answer', 'wait'), 'Esc is Wait')
        self.assertEqual(k.key_action(k.KEY_ENTER, False, 'wait'), ('answer', 'wait'))
        self.assertEqual(k.key_action(k.KEY_SPACE, False, 'reload'), ('answer', 'reload'))
        self.assertEqual(k.key_action(k.KEY_KPENTER, False, 'reload'), ('answer', 'reload'))
        self.assertEqual(k.key_action(k.KEY_TAB, False, 'wait'), ('mark', 'reload'))
        self.assertEqual(k.key_action(k.KEY_TAB, True, 'wait'), ('mark', 'reload'))
        self.assertEqual(k.key_action(k.KEY_TAB, False, 'reload'), ('mark', 'wait'))
        self.assertEqual(k.key_action(k.KEY_RIGHT, False, 'wait'), ('mark', 'reload'))
        self.assertEqual(k.key_action(k.KEY_LEFT, False, 'reload'), ('mark', 'wait'))
        self.assertIsNone(k.key_action(30, False, 'wait'), 'a letter does nothing')

    def test_wait_has_the_keyboard_first_and_only_presses_while_shown_count(self):
        s = box_prog.Surface(sock=None)
        s.keyboard, s.layer = 5, 9
        press = lambda code, state=1: s.event(5, 3, struct.pack('=IIII', 1, 2, code, state))   # noqa: E731
        self.assertEqual(s.marked, 'wait')
        self.assertIsNone(press(box_prog.KEY_ENTER, state=0), 'a release does nothing')
        self.assertEqual(press(box_prog.KEY_TAB), 'redraw')
        self.assertEqual(s.marked, 'reload')
        self.assertEqual(press(box_prog.KEY_ENTER), ('answer', 'reload'))
        s.layer = None                                      # hidden: a key does nothing
        self.assertIsNone(press(box_prog.KEY_ESC))

    def test_keys_count_only_after_a_second_the_mouse_at_once_for_wait_only(self):
        clock = Clock()
        s = box_prog.Surface(sock=None)
        s.clock = clock
        s.send = lambda data, fds=(): None
        s.compositor, s.shell, s.keyboard, s.pointer = 3, 4, 5, 6
        s.show(1.0)
        press = lambda code: s.event(5, 3, struct.pack('=IIII', 1, 2, code, 1))   # noqa: E731
        self.assertIsNone(press(box_prog.KEY_ESC), 'Esc too waits its second')
        self.assertIsNone(press(box_prog.KEY_ENTER))
        self.assertIsNone(press(box_prog.KEY_TAB))
        self.assertEqual(s.marked, 'wait')
        x, y, w, h = box_prog.button_boxes(1.0)['reload']
        s.at = (x + 1, y + 1)
        self.assertIsNone(s.event(6, 3, struct.pack('=IIII', 1, 2, box_prog.LEFT_BUTTON, 1)),
                          'Load again: no click in the first second')
        clock.now += 0.9
        self.assertIsNone(press(box_prog.KEY_ESC))
        clock.now += 0.1
        self.assertEqual(press(box_prog.KEY_ESC), ('answer', 'wait'))
        self.assertEqual(box_prog.KEYS_AFTER_SECONDS, 1.0)
        s.show(2.0)                                                 # a new scale: the same box, no new second
        self.assertEqual(press(box_prog.KEY_ENTER), ('answer', 'wait'))
        s.hide()
        s.show(1.0)                                                 # a new box: a new second
        self.assertIsNone(press(box_prog.KEY_ENTER))

    def shown_box(self):
        clock = Clock()
        s = box_prog.Surface(sock=None)
        s.clock = clock
        s.send = lambda data, fds=(): None
        s.compositor, s.shell, s.keyboard, s.pointer, s.touch = 3, 4, 5, 6, 7
        s.show(1.0)
        return s, clock

    def click(self, s, name, state=1):
        x, y, w, h = box_prog.button_boxes(1.0)[name]
        s.at = (x + 1, y + 1)
        return s.event(6, 3, struct.pack('=IIII', 1, 2, box_prog.LEFT_BUTTON, state))

    def touch(self, s, name, down=True):
        x, y, w, h = box_prog.button_boxes(1.0)[name]
        if not down:
            return s.event(7, 1, struct.pack('=III', 1, 2, 0))          # up
        return s.event(7, 0, struct.pack('=IIIiii', 1, 2, s.surface, 0, int((x + 1) * 256), int((y + 1) * 256)))

    @unittest.skipUnless(hasattr(os, 'memfd_create'), 'memfd_create (Linux)')
    def test_the_second_starts_when_the_first_drawing_is_done(self):
        s, clock = self.shown_box()
        s.shm = 8
        s.configured = box_prog.size(1.0)
        slow = lambda font, marked, width, height: (   # noqa: E731  a drawing of 0.6 s
            setattr(clock, 'now', clock.now + 0.6), [b'\0' * width * 4] * height)[1]
        press = lambda code: s.event(5, 3, struct.pack('=IIII', 1, 2, code, 1))   # noqa: E731
        shown = s.shown_at
        with mock.patch.object(box_prog, 'picture', slow):
            self.assertTrue(s.draw(None))
        drawn = s.shown_at
        self.assertAlmostEqual(drawn - shown, 0.6)
        clock.now = shown + 0.9                                     # 0.3 s after the drawing
        self.assertIsNone(press(box_prog.KEY_ESC))
        self.assertIsNone(self.click(s, 'reload'))
        clock.now = drawn + 1.1
        with mock.patch.object(box_prog, 'picture', slow):
            self.assertTrue(s.draw(None))                           # a redraw (the mark moved): the time stays
        self.assertEqual(s.shown_at, drawn)
        self.assertEqual(self.click(s, 'reload'), ('answer', 'reload'))
        self.assertEqual(press(box_prog.KEY_ESC), ('answer', 'wait'))

    def test_before_the_first_drawing_the_time_it_was_asked_for_holds(self):
        s, clock = self.shown_box()
        self.assertIsNotNone(s.shown_at, 'never no time: that would let everything through')
        self.assertFalse(s.drawn)
        clock.now += 0.5
        self.assertIsNone(self.click(s, 'reload'))
        clock.now += 0.5
        self.assertEqual(self.click(s, 'reload'), ('answer', 'reload'))

    def test_load_again_takes_a_click_only_after_the_first_second_wait_at_once(self):
        s, clock = self.shown_box()
        clock.now += 0.5
        self.assertIsNone(self.click(s, 'reload'), 'at 0.5 s: nothing')
        self.assertIsNone(self.click(s, 'reload', state=0))
        clock.now += 0.7                                            # 1.2 s
        self.assertEqual(self.click(s, 'reload'), ('answer', 'reload'), 'at 1.2 s: once')
        self.assertIsNone(self.click(s, 'reload', state=0), 'the release: nothing more')
        s, clock = self.shown_box()
        clock.now += 0.2
        self.assertEqual(self.click(s, 'wait'), ('answer', 'wait'), 'Wait at 0.2 s')
        s, clock = self.shown_box()
        clock.now += 0.2
        self.assertEqual(self.touch(s, 'wait'), ('answer', 'wait'), 'Wait by touch at 0.2 s')

    def test_a_button_down_before_the_second_counts_not_when_it_goes_up_after(self):
        s, clock = self.shown_box()
        clock.now += 0.9
        self.assertIsNone(self.click(s, 'reload'), 'down at 0.9 s')
        clock.now += 0.2
        self.assertIsNone(self.click(s, 'reload', state=0), 'up at 1.1 s: nothing')
        s, clock = self.shown_box()
        clock.now += 0.9
        self.assertIsNone(self.touch(s, 'reload'), 'touch down at 0.9 s')
        clock.now += 0.2
        self.assertIsNone(self.touch(s, 'reload', down=False), 'touch up at 1.1 s: nothing')
        clock.now += 0.1
        self.assertEqual(self.touch(s, 'reload'), ('answer', 'reload'), 'a new touch after the second')
        self.assertTrue(box_prog.click_counts('wait', 0.0, 0.0))
        self.assertFalse(box_prog.click_counts('reload', 0.0, 0.99))
        self.assertTrue(box_prog.click_counts('reload', 0.0, 1.0))

    def test_a_click_on_a_button(self):
        boxes = box_prog.button_boxes(1.0)
        x, y, w, h = boxes['reload']
        self.assertEqual(box_prog.hit(x + 1, y + 1, 1.0), 'reload')
        x, y, w, h = boxes['wait']
        self.assertEqual(box_prog.hit(x + w - 1, y + h - 1, 1.0), 'wait')
        self.assertIsNone(box_prog.hit(1, 1, 1.0))
        self.assertEqual(box_prog.hit(x * 2 + 2, y * 2 + 2, 2.0), 'wait')

    def test_the_input(self):
        self.assertEqual(box_prog.read_line('{"show": true, "scale": 1.5}'), (True, 1.5))
        self.assertEqual(box_prog.read_line('{"show": false}'), (False, 1.0))
        self.assertEqual(box_prog.read_line('{"show": true, "scale": 9}'), (True, 1.0))
        for bad in ('', 'x', '[]', '{"show": 1}', '{"show": true}' + ' ' * 5000):
            self.assertIsNone(box_prog.read_line(bad), repr(bad[:20]))

    def test_the_top_layer_never_the_overlay(self):
        self.assertEqual(box_prog.TOP_LAYER, 2, 'below the lock window (full screen), above the Desk and the Browser')
        self.assertEqual(box_prog.KEYBOARD_EXCLUSIVE, 1)


# ---------- sway ----------

def mode_block(text, name):
    found = re.search(r'\nmode "%s" \{\n(.*?)\n\}' % re.escape(name), text, re.S)
    return [line.strip() for line in found.group(1).splitlines() if line.strip()] if found else None


class SwayConfig(unittest.TestCase):
    def test_the_keys_mode_takes_only_the_two_keys(self):
        text = SWAY_CONFIG.read_text()
        self.assertEqual(mode_block(text, tcfrozen.KEYS_MODE),
                         ['bindsym --to-code Ctrl+grave ' + tcfrozen.BIND_NEXT,
                          'bindsym --to-code Ctrl+Shift+grave ' + tcfrozen.BIND_PREVIOUS,
                          'bindsym --to-code Mod1+F4 nop', 'bindsym --to-code Ctrl+n nop'])

    def test_the_lock_and_the_box_modes_never_take_ctrl_backtick(self):
        text = SWAY_CONFIG.read_text()
        for mode in ('thinclient-lock', tcbox.MODE):
            block = mode_block(text, mode)
            self.assertIsNotNone(block, mode)
            self.assertFalse([line for line in block if 'grave' in line], mode)

    def test_the_default_mode_never_takes_it(self):
        text = SWAY_CONFIG.read_text()
        top = [line for line in base_lines(text) if line.startswith('bindsym')]
        self.assertEqual(top, ['bindsym --to-code Mod1+F4 nop', 'bindsym --to-code Ctrl+n nop'])


def base_lines(text):
    """The config's lines outside every mode block, without comments."""
    out, depth = [], 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if line == '}':
            depth -= 1
            continue
        if line.endswith('{'):
            depth += 1
            continue
        if depth == 0:
            out.append(line)
    return out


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

    def test_keys_on_and_off(self):
        self.assertTrue(self.sway.keys(True))
        self.assertEqual(self.fake.commands()[-1], 'mode ' + tcfrozen.KEYS_MODE)
        self.assertFalse(self.sway.keys(True), 'no change: nothing sent')
        self.assertTrue(self.sway.keys(False))
        self.assertEqual(self.fake.commands()[-1], 'mode default')

    def test_the_deaf_mode_wins_and_its_end_goes_back_to_the_keys_mode(self):
        self.sway.keys(True)
        self.assertTrue(self.sway.deaf(True))
        self.assertEqual(self.fake.commands()[-1], 'mode ' + tcbox.DEAF_MODE)
        self.assertFalse(self.sway.keys(True), 'still deaf')
        self.assertTrue(self.sway.deaf(False))
        self.assertEqual(self.fake.commands()[-1], 'mode ' + tcfrozen.KEYS_MODE)

    def test_a_box_of_the_desk_comes_back_to_the_keys_mode(self):
        self.fake.answers[tcwindow.GET_TREE] = base.tree(tiled=[base.view(5, base.DESK_PID, 'chrome-desk')],
                                                         floating=[base.view(7, base.WEB_PID, focused=True)])
        self.sway.shown = True
        self.sway.keys(True)
        self.sway.box_front(tcbox.KEYS_OFF_SECONDS)
        self.assertIn('mode ' + tcbox.MODE, self.fake.commands())
        n = len(self.fake.commands())
        self.sway.keys(True)
        self.assertEqual(len(self.fake.commands()), n, 'the keys are off: only noted')
        self.later[0][1]()
        self.assertEqual(self.fake.commands()[-1], 'mode ' + tcfrozen.KEYS_MODE)

    def test_nothing_while_locked(self):
        with mock.patch.object(self.sway, 'locked', lambda: 123):
            self.assertFalse(self.sway.keys(True))
        self.assertEqual(self.fake.commands(), [])

    def test_the_bindings_reach_web_ctl_in_order(self):
        heard = []
        self.sway.on_app_key = heard.append

        class Events(base.FakeIPC):
            def receive(self):
                return self.sway.events.pop(0)
        self.sway.connect = lambda: Events(self.fake)
        run = lambda command: (tcwindow.BINDING_EVENT, {'change': 'run', 'binding': {'command': command}})   # noqa: E731
        self.fake.events = [run(tcfrozen.BIND_NEXT), run(tcfrozen.BIND_NEXT), run('nop'), run(tcfrozen.BIND_PREVIOUS)]
        self.sway.watch(base.WEB_UID, base.KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertEqual(heard, [False, False, True], 'a repeat is a press; Shift is back')


# ---------- thinclient-web-ctl ----------

class KeysWindow(base.FakeWindow):
    def __init__(self):
        super().__init__()
        self.modes, self.focused, self.in_front = [], False, True

    def keys(self, on):
        self.modes.append(on)
        return True

    def web_focused(self):
        return self.focused

    def desk_in_front(self):
        return self.in_front


class WebCtlFrozen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        settings_path = root / 'web.json'
        sites = [{'id': 'tax', 'name': 'Tax', 'url': 'https://www.tax.example.org/', 'hosts': ['tax.example.org']}]
        settings_path.write_text(json.dumps(tcsettings.web_settings(tcsettings.check(
            {'desk_url': 'https://desk.example.com/', 'web': {'sites': sites}}))))
        owner, group = os.stat(self.tmp.name).st_uid, os.stat(self.tmp.name).st_gid
        self.system, self.window = base.FakeSystem(owner), KeysWindow()
        self.boxes = []

        def spawn_frozen():
            self.boxes.append(base.FakeProc(True))
            return self.boxes[-1]
        self.system.spawn_frozen = spawn_frozen
        self.out = io.StringIO()
        self.enterContext(redirect_stdout(self.out))
        self.ctl = ctl_mod.Ctl(self.system, self.window, session=str(root / 'session'),
                               settings_path=str(settings_path), web_uid=owner, web_gid=group)
        self.ctl.over_layer.spawn = None
        tcweb = host_mod.tcweb
        old_token = tcweb.TOKEN
        tcweb.TOKEN = str(root / 'web-token')
        self.addCleanup(setattr, tcweb, 'TOKEN', old_token)
        self.locked = False
        self.ctl.mark_locked = lambda: self.locked
        self.clock = Clock()
        self.ctl.monotonic = self.clock
        self.laters = []
        self.ctl.later = lambda seconds, call: self.laters.append((seconds, call))
        self.told, self.reloads = [], []
        self.ctl.keys.tell = lambda *a: self.told.append(a)
        self.ctl.keys.tell_reload = lambda: self.reloads.append(1)

    def kiosk(self, verb, args):
        return self.ctl.dispatch(self.system.kiosk.pw_uid, {'verb': verb, 'args': args}, None)[0]

    def taken(self, on=True, support=False):
        return self.kiosk('desk-keys', {'taken': on, 'support': support})

    def press(self, back=False):
        self.assertTrue(self.ctl.app_key(back))
        return self.told[-1][1]

    def time_up(self):
        self.clock.now += 6
        return self.ctl.wait_check()

    def test_an_older_desk_keeps_the_key_no_id_no_mode_no_box(self):
        self.ctl.tick()
        self.assertFalse(self.window.modes[-1], 'sway keeps its default mode')
        self.assertFalse(self.ctl.app_key(False))
        self.ctl.show()
        self.assertTrue(self.ctl.switch_to_desk())
        self.assertEqual(self.told, [('app-next',)], 'as before')
        self.assertEqual(self.laters, [])
        self.assertEqual(self.boxes, [])

    def test_the_desk_answering_in_time_brings_no_box(self):
        self.taken()
        self.assertTrue(self.window.modes[-1], 'sway takes the key in the Desk')
        kid = self.press()
        self.assertEqual(self.told[-1], ('app-next', kid, 'desk'))
        self.assertEqual([s for s, _ in self.laters], [6 + 0.05])
        self.clock.now += 5
        self.assertEqual(self.kiosk('key-taken', {'id': kid}), {'known': True})
        self.clock.now += 1
        self.assertFalse(self.laters[0][1]())
        self.assertEqual(self.boxes, [])

    def test_no_answer_the_box_after_six_seconds_then_gone_when_the_desk_answers(self):
        self.taken()
        kid = self.press()
        self.clock.now += 5
        self.assertFalse(self.ctl.wait_check(), 'not yet')
        self.assertEqual(self.boxes, [])
        self.clock.now += 1
        self.assertTrue(self.ctl.wait_check())
        self.assertEqual(self.boxes[0].lines, [{'show': True, 'scale': 1.0}])
        self.assertTrue(self.ctl.status()['frozen']['shown'])
        self.kiosk('key-taken', {'id': kid})
        self.assertEqual(self.boxes[0].lines[-1], {'show': False})
        self.assertFalse(self.ctl.status()['frozen']['shown'])
        self.assertEqual(self.reloads, [], 'nothing loads again by itself')

    def test_more_presses_one_box_and_no_new_count(self):
        self.taken()
        first = self.press()
        self.clock.now += 3
        second = self.press()
        third = self.press(back=True)
        self.assertEqual(len({first, second, third}), 3, 'a new id for each press and repeat')
        self.assertEqual(self.told[-1], ('app-previous', third, 'desk'))
        self.assertEqual(len(self.laters), 1)
        self.clock.now += 3
        self.assertTrue(self.ctl.wait_check(), 'one box for all the presses')
        self.press()
        self.assertFalse(self.ctl.wait_check(), 'no second box')
        self.assertEqual(len(self.boxes), 1)
        self.assertEqual(sum(1 for line in self.boxes[0].lines if line.get('show')), 1)
        self.kiosk('key-taken', {'id': second})                     # CONTRACT section 9, 1 January 2027
        self.assertFalse(self.ctl.status()['frozen']['shown'], 'an answer to a later press takes the box away')

    def test_the_browser_comes_forward_with_the_box(self):
        self.ctl.show()
        self.kiosk('desk', {})
        self.assertEqual(self.window.front, 'desk')
        self.taken()
        self.press()
        self.assertTrue(self.time_up())
        self.assertEqual(self.window.front, 'web', 'on the thin client only: the Browser forward, the box on top')

    def test_wait_then_only_a_new_press_and_six_seconds(self):
        self.taken()
        self.press()
        self.time_up()
        self.ctl.frozen_box.take('wait\n', self.boxes[0])
        self.assertEqual(self.reloads, [])
        self.assertFalse(self.ctl.status()['frozen']['waiting'])
        self.clock.now += 60
        self.assertFalse(self.ctl.wait_check(), 'not again by itself')
        self.press()
        self.assertFalse(self.ctl.wait_check())
        self.assertTrue(self.time_up())

    def test_load_again_reloads_only_the_desk(self):
        self.ctl.show()
        self.taken()
        self.press()
        self.time_up()
        self.ctl.frozen_box.take('reload\n', self.boxes[0])
        self.assertEqual(self.reloads, [1])
        self.assertTrue(self.ctl.browser, 'the Browser stays open')
        self.assertFalse(self.ctl.status()['frozen']['waiting'])

    def test_the_keys_stream_carries_the_id_and_the_reload(self):
        keys, sent = ctl_mod.DeskKeys(), []
        import threading
        stop = threading.Event()
        with mock.patch.object(ctl_mod.tcweb, 'send_header', lambda sock, msg: (sent.append(msg), stop.set())):
            keys_thread = threading.Thread(target=keys.listen, args=(None, stop))
            keys_thread.start()
            while not keys.listeners:
                pass
            keys.tell('app-next', 'k1-1', 'desk')
            keys_thread.join(5)
        self.assertEqual(sent, [{'type': 'key', 'key': 'app-next', 'id': 'k1-1', 'front': 'desk'}])
        sent.clear()
        stop.clear()
        with mock.patch.object(ctl_mod.tcweb, 'send_header', lambda sock, msg: (sent.append(msg), stop.set())):
            keys_thread = threading.Thread(target=keys.listen, args=(None, stop))
            keys_thread.start()
            while not keys.listeners:
                pass
            keys.tell_reload()
            keys_thread.join(5)
        self.assertEqual(sent, [{'type': 'desk-reload'}])
        self.assertIn('app-previous', ctl_mod.CTRL_WORDS)

    def test_never_while_locked(self):
        self.taken()
        self.locked = True
        self.assertFalse(self.ctl.app_key(False))
        self.assertFalse(self.window.modes[-1], 'the lock owns the keys')
        self.locked = False
        self.window.modes.clear()
        self.ctl.keys_sync()
        self.assertTrue(self.window.modes[-1])
        self.press()
        self.locked = True                          # locked during the wait
        self.assertFalse(self.time_up())
        self.assertEqual(self.boxes, [])
        self.locked = False
        self.press()
        self.assertTrue(self.time_up())
        self.locked = True                          # locked while the box is shown: it goes at once, its program too
        self.ctl.frozen_round()
        self.assertEqual(self.boxes[0].returncode, -15)
        self.assertFalse(self.ctl.status()['frozen']['shown'])
        self.locked = False
        self.ctl.frozen_round()
        self.assertEqual(len(self.boxes), 1, 'not back by itself after the unlock')

    def test_no_box_under_guest_a_support_question_or_after_the_page_went(self):
        self.taken()
        self.press()
        self.window.in_front = False                # Guest in front
        self.assertFalse(self.time_up())
        self.window.in_front = True
        self.taken(support=True)
        self.assertFalse(self.ctl.app_key(False) and self.time_up())
        self.taken()
        kid = self.press()
        self.taken(False)                           # a new document in the Desk's tab
        self.assertFalse(self.time_up())
        self.assertFalse(self.window.modes[-1])
        self.assertEqual(self.kiosk('key-taken', {'id': kid}), {'known': False})
        self.assertEqual(self.boxes, [])

    def test_the_page_going_takes_a_shown_box_away(self):
        self.taken()
        self.press()
        self.time_up()
        self.taken(False)
        self.assertEqual(self.boxes[0].lines[-1], {'show': False})

    def test_a_message_box_of_the_desk_holds_the_time(self):
        self.taken()
        self.press()
        self.clock.now += 2
        self.kiosk('box', {'open': True, 'kind': 'alert'})
        self.clock.now += 100
        self.assertFalse(self.ctl.wait_check())
        n = len(self.laters)
        self.kiosk('box', {'open': False})
        self.assertEqual(len(self.laters), n + 1, 'the rest of the time is timed again')
        self.clock.now += 3
        self.assertFalse(self.ctl.wait_check())
        self.clock.now += 1
        self.assertTrue(self.ctl.wait_check())

    def test_a_key_held_down_then_all_answers_at_once_no_box(self):
        self.taken()
        kids = [self.press() for _ in range(201)]                   # the press and 200 repeats
        self.assertEqual(len(self.laters), 1, 'one wait')
        for kid in kids[-tcfrozen.SENT_MAX:]:                       # the extension keeps only the newest 64
            self.kiosk('key-taken', {'id': kid})
        self.assertFalse(self.time_up())
        self.assertEqual(self.boxes, [])
        self.assertFalse(self.ctl.status()['frozen']['waiting'])

    def test_desk_json_follows_the_desks_key_taken(self):
        import tclook
        run = str(Path(self.tmp.name) / 'session' / 'run')
        self.ctl.show()
        self.assertFalse(tclook.read_desk_taken(run))
        self.taken()
        self.assertTrue(tclook.read_desk_taken(run), 'the Browser learns it')
        self.taken(False)                                           # a new document, the sign-in
        self.assertFalse(tclook.read_desk_taken(run))

    def test_ctrl_shift_backtick_in_the_browser_goes_as_app_previous(self):
        self.ctl.show()
        self.window.focused = True
        switched = self.ctl.switched
        self.assertFalse(self.ctl.desk_word('app-previous'), 'a Desk without key-taken: nothing')
        self.assertEqual(self.told, [])
        self.taken()
        self.assertTrue(self.ctl.desk_word('app-previous'))
        key, kid, front = self.told[-1]
        self.assertEqual((key, front), ('app-previous', 'browser'))
        self.assertTrue(tcfrozen.id_ok(kid))
        self.assertEqual(self.ctl.switched, switched, '"switched" rises only for app-next')
        self.assertEqual(self.laters, [], 'app-previous alone starts no wait')
        self.assertEqual(tcwindow.STRIP_TITLE.match('tcweb-tabs tax 40 tax:3 - 12 - 9 7:app-previous').group(17),
                         'app-previous')
        self.assertNotRegex('tcweb-tabs tax 40 tax:3 - 12 - 9 7:app-next 8:', tcwindow.STRIP_TITLE,
                            'app-next is no ninth word')
        alone = tcwindow.STRIP_TITLE.match('tcweb-tabs tax 40 tax:3 - 12 - 9 7:app-next')
        self.assertIsNone(alone.group(17), 'alone it reads as the tenth word (letters), never as a key')

    def test_load_again_that_did_not_work_brings_the_box_again(self):
        self.ctl.show()
        self.taken()
        self.press()
        self.time_up()
        self.ctl.frozen_box.take('reload\n', self.boxes[0])
        self.assertFalse(self.ctl.frozen_box.shown)
        self.taken(False)                                           # the Desk's tab left its page
        self.assertEqual(self.kiosk('desk-reload-failed', {}), {'shown': True})
        self.assertTrue(self.ctl.frozen_box.shown)
        self.assertIn('frozen: Load again did not work: the box is shown again', self.out.getvalue())
        self.taken()                                                # a new page that answers: it works
        self.assertFalse(self.ctl.frozen_box.shown)
        self.locked = True
        self.assertEqual(self.kiosk('desk-reload-failed', {}), {'shown': False})
        self.assertFalse(self.ctl.frozen_box.shown, 'never while locked')

    def test_load_again_is_kept_while_the_helper_is_away(self):
        clock = Clock()
        keys, sent = ctl_mod.DeskKeys(clock=clock), []
        self.assertFalse(keys.tell_reload(), 'no helper listens')
        import threading
        stop = threading.Event()
        with mock.patch.object(ctl_mod.tcweb, 'send_header', lambda sock, msg: (sent.append(msg), stop.set())):
            clock.now += tcfrozen.RELOAD_KEEP_SECONDS - 1
            t = threading.Thread(target=keys.listen, args=(None, stop))
            t.start()
            t.join(5)
        self.assertEqual(sent, [{'type': 'desk-reload'}], 'the helper back: the Desk loads again')
        self.assertIsNone(keys.reload_at)
        keys.tell_reload()
        clock.now += tcfrozen.RELOAD_KEEP_SECONDS + 1
        sent.clear()
        stop.clear()
        with mock.patch.object(ctl_mod.tcweb, 'send_header', lambda sock, msg: sent.append(msg)):
            t = threading.Thread(target=keys.listen, args=(None, stop))
            t.start()
            while not keys.listeners:
                pass
            stop.set()
            t.join(5)
        self.assertEqual(sent, [], 'too late: not any more')
        keys.tell_reload()
        keys.forget_reload()
        self.assertIsNone(keys.reload_at, 'a new Desk page forgets it')

    def test_the_browsers_ctrl_backtick_goes_with_an_id(self):
        self.ctl.show()
        self.taken()
        self.window.focused = True
        self.ctl.keys_sync()
        self.assertFalse(self.window.modes[-1], 'the Browser keeps its own Ctrl+` (keys.js)')
        self.assertTrue(self.ctl.switch_to_desk())
        key, kid, front = self.told[-1]
        self.assertEqual((key, front), ('app-next', 'browser'))
        self.assertTrue(tcfrozen.id_ok(kid))
        self.assertEqual(len(self.laters), 1)

    def test_a_wrong_answer_is_refused_and_a_new_kiosk_start_forgets(self):
        with self.assertRaises(ctl_mod.CtlError):
            self.kiosk('key-taken', {'id': 'a b'})
        self.taken()
        self.press()
        self.ctl.dispatch(0, {'verb': 'kiosk-start', 'args': {}}, None)
        self.assertFalse(self.ctl.desk_taken)
        self.assertFalse(self.ctl.status()['frozen']['waiting'])

    def test_the_setting_reaches_the_timer(self):
        path = Path(self.tmp.name) / 'web.json'
        data = json.loads(path.read_text())
        self.assertEqual(data['desk_answer_seconds'], 6)
        data['desk_answer_seconds'] = 10
        path.write_text(json.dumps(data))
        self.taken()
        self.press()
        self.assertEqual([s for s, _ in self.laters], [10 + 0.05])


# ---------- the setting ----------

class Setting(unittest.TestCase):
    def test_default_range_and_the_file(self):
        self.assertEqual(tcsettings.DEFAULTS['desk_answer_seconds'], tcfrozen.ANSWER_SECONDS)
        self.assertEqual(tuple(tcsettings.LIMITS['desk_answer_seconds']), tcfrozen.ANSWER_RANGE)
        for good in (3, 6, 30):
            self.assertEqual(tcsettings.check({'desk_answer_seconds': good})['desk_answer_seconds'], good)
        for bad in (2, 31, True, 6.5, '6', None):
            with self.assertRaises(Exception, msg=repr(bad)):
                tcsettings.check({'desk_answer_seconds': bad})
        self.assertEqual(tcsettings.web_settings(tcsettings.check({'desk_answer_seconds': 9}))['desk_answer_seconds'], 9)

    def test_left_out_at_its_default_and_in_the_readme(self):
        import sys
        sys.path.insert(0, str(MODULE))
        import thinclient as tc
        self.assertNotIn('desk_answer_seconds', tc.leave_out_defaults(tcsettings.check({})))
        self.assertEqual(tc.leave_out_defaults(tcsettings.check({'desk_answer_seconds': 8}))['desk_answer_seconds'], 8)
        readme = (MODULE / 'README.md').read_text(encoding='utf-8')
        self.assertRegex(readme, r'\| `desk_answer_seconds` \| `6` \| 3 to 30')


# ---------- the consent host ----------

class Host(unittest.TestCase):
    def test_the_keys_go_on_with_id_and_front(self):
        line = lambda m: json.dumps(m).encode()   # noqa: E731
        self.assertEqual(host_mod.desk_key(line({'type': 'key', 'key': 'app-next', 'id': 'k1-1', 'front': 'desk'})),
                         {'type': 'desk-key', 'key': 'app-next', 'id': 'k1-1', 'front': 'desk'})
        self.assertEqual(host_mod.desk_key(line({'type': 'key', 'key': 'app-previous', 'id': 'k1-2', 'front': 'browser'})),
                         {'type': 'desk-key', 'key': 'app-previous', 'id': 'k1-2', 'front': 'browser'})
        self.assertEqual(host_mod.desk_key(line({'type': 'key', 'key': 'app-next', 'id': 'a b', 'front': 'desk'})),
                         {'type': 'desk-key', 'key': 'app-next'}, 'a bad id: the word alone, as before')
        self.assertIsNone(host_mod.desk_key(line({'type': 'key', 'key': 'app-previous'})))
        self.assertEqual(host_mod.desk_key(line({'type': 'key', 'key': 'app-next'})), {'type': 'desk-key', 'key': 'app-next'})
        self.assertEqual(host_mod.desk_key(line({'type': 'desk-reload'})), {'type': 'desk-reload'})

    def test_the_answers_go_to_web_ctl(self):
        calls = []
        call = lambda verb, args: calls.append((verb, args))   # noqa: E731
        self.assertTrue(host_mod.frozen_tell({'type': 'key-taken', 'id': 'k1-1'}, call))
        self.assertFalse(host_mod.frozen_tell({'type': 'key-taken', 'id': '../x'}, call))
        self.assertTrue(host_mod.frozen_tell({'type': 'desk-keys', 'taken': True, 'support': 'yes'}, call))
        self.assertFalse(host_mod.frozen_tell({'type': 'other'}, call))
        self.assertTrue(host_mod.frozen_tell({'type': 'desk-reload-failed'}, call))
        self.assertEqual(calls, [('key-taken', {'id': 'k1-1'}), ('desk-keys', {'taken': True, 'support': False}),
                                 ('desk-reload-failed', {})])
        self.assertIn('desk-reload-failed', host_mod.FROZEN_TYPES)

        def down(verb, args):
            raise host_mod.tcweb.CtlError('not-running', 'no service', 503)
        self.assertFalse(host_mod.frozen_tell({'type': 'key-taken', 'id': 'k1-1'}, down))

    def test_load_again_goes_to_the_extension_and_nothing_is_ended_here(self):
        self.assertFalse(hasattr(host_mod, 'end_desk_pages'), 'no process of the browser is ended by the helper')
        self.assertEqual(host_mod.desk_key(json.dumps({'type': 'desk-reload'}).encode()), {'type': 'desk-reload'})

    def test_the_desks_word_goes_again_when_keys_comes_back(self):
        joined, out = [], []

        class Conn:
            def __init__(self, *a):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def connect(self, path):
                pass

            def sendall(self, data):
                pass

            def makefile(self, mode):
                return io.BytesIO(b'{"ok": true}\n{"type": "desk-reload"}\n')

        with mock.patch.object(host_mod.socket, 'socket', Conn), \
                mock.patch.object(host_mod.socket, 'AF_UNIX', 1, create=True):
            host_mod.keys_from_web(out.append, path='/x/web-ctl.sock', retry=0, rounds=2,
                                   joined=lambda: joined.append(1))
        self.assertEqual(joined, [1, 1], 'each time web-ctl took the request')
        self.assertEqual(out, [{'type': 'desk-reload'}] * 2)


# ---------- the lock ----------

class Lock(unittest.TestCase):
    def test_the_lock_ends_the_box_program_too(self):
        self.assertEqual(lockd.FROZEN_PROGRAM, tcfrozen.PROGRAM)
        with tempfile.TemporaryDirectory() as root:
            me = os.stat(root).st_uid
            for pid, argv in ((101, ['/usr/bin/python3', lockd.FROZEN_PROGRAM]),
                              (102, ['/usr/bin/python3', lockd.END_PROGRAM]),
                              (103, ['/usr/bin/python3', '/usr/local/sbin/thinclient-web-over'])):
                d = os.path.join(root, str(pid))
                os.makedirs(d)
                Path(d, 'cmdline').write_bytes(b'\0'.join(a.encode() for a in argv) + b'\0')
                Path(d, 'stat').write_bytes(f'{pid} (python3) S 1 1'.encode())
            system = lockd.System.__new__(lockd.System)
            system.kiosk = mock.Mock(pw_uid=me)
            self.assertEqual(sorted(system.end_programs(root)), [101, 102])


# ---------- the consent extension ----------

BG_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson, startAt] = process.argv.slice(1);
const connects = [];
const DESK = 'https://desk.example.com/app/home';
const toTabs = [], native = [], reloads = [], timers = [], created = [], removed = [], updated = [];
let allWin = false, winType = 'normal', updateFails = false;
const clock = {now: 1000000};
class FakeDate extends Date { static now() { return clock.now; } }
let fromNative = null, onMsg = null;
const ev = () => ({addListener: () => {}});
const commits = [], closes = [];
let deskUrl = startAt || DESK;
const tabs = () => [{id: 1, windowId: 10, url: deskUrl}];
const chrome = {
  runtime: {onConnect: {addListener: (f) => connects.push(f)},
            connectNative: () => ({onMessage: {addListener: (f) => { fromNative = f; }}, onDisconnect: ev(),
                                   postMessage: (m) => native.push(m)}),
            onMessage: {addListener: (f) => { onMsg = f; }}, getURL: (x) => x, id: 'x', lastError: undefined},
  tabs: {query: (q, cb) => cb(tabs()), get: (id, cb) => cb(tabs().find((t) => t.id === id)),
         sendMessage: (id, msg, opts, cb) => toTabs.push([id, msg, typeof opts === 'function' ? null : opts]),
         reload: (id, o, cb) => reloads.push(id),
         create: (o, cb) => { created.push(o); if (cb) cb({id: 2, windowId: o.windowId, url: o.url}); },
         remove: (id, cb) => { removed.push(id); if (cb) cb(); },
         update: (id, o, cb) => { updated.push([id, o.url]);
           if (updateFails) chrome.runtime.lastError = {message: 'refused'};
           if (cb) cb(); chrome.runtime.lastError = undefined; },
         onCreated: ev(), onUpdated: ev(), onRemoved: {addListener: (f) => closes.push(f)}},
  webNavigation: {onErrorOccurred: ev(), onCommitted: {addListener: (f) => commits.push(f)}}, webRequest: {onCompleted: ev()},
  windows: {onCreated: ev(), getAll: (o, cb) => { if (!o || !o.populate || allWin) cb([{id: 10, type: winType, tabs: tabs()}]); }}};
const fetch = () => Promise.resolve({json: () => ({desk: DESK})});
vm.runInNewContext(fs.readFileSync(script, 'utf-8'), {chrome, fetch, URL,
  setTimeout: (f) => { timers.push(f); return timers.length; }, clearTimeout: () => {},
  setInterval: () => 0, Map, Set, Date: FakeDate, console, Number, Array, JSON, Object, Math});
const DESK_TOP = {tab: {id: 1}, id: 'x', origin: 'https://desk.example.com', url: DESK, frameId: 0};
const page = (m, s) => onMsg(m, Object.assign({}, DESK_TOP, s || {}), () => {});
const gate = (m) => fromNative(m);
const commit = (tabId) => commits.forEach((f) => f({tabId, frameId: 0, url: DESK}));
const commitAt = (tabId, url) => commits.forEach((f) => f({tabId, frameId: 0, url}));
const appWindow = () => { winType = 'app'; };
const failUpdates = () => { updateFails = true; };
const leaveBox = () => {   // box-main.js's mark of "Leave site?" in the Desk's tab (box.js's line)
  const heard = [];
  const line = {name: 'thinclient-box', sender: {id: 'x', tab: {id: 1, url: deskUrl}, url: deskUrl, frameId: 0},
                onMessage: {addListener: (f) => heard.push(f)}, onDisconnect: {addListener: () => {}}};
  connects.forEach((f) => f(line));
  heard.forEach((f) => f({open: true, kind: 'leave'}));
};
const signIn = () => { deskUrl = 'https://desk.example.com/login'; };
const runTimers = () => timers.splice(0).forEach((f) => { try { f(); } catch (e) { /* not this test's */ } });
const allWindows = () => { allWin = true; };
const gone = (tabId) => closes.forEach((f) => f(tabId));
const later = (ms) => { clock.now += ms; };
(async () => {
  await new Promise((r) => setImmediate(r));
  const start = native.filter((m) => m.type === 'desk-keys');
  native.splice(0);
  for (const s of JSON.parse(stepsJson)) {
    vm.runInNewContext(s, {page, gate, commit, commitAt, signIn, runTimers, allWindows, gone, later, appWindow,
                           failUpdates, leaveBox});
    for (let i = 0; i < 6; i++) await new Promise((r) => setImmediate(r));
  }
  const desk = toTabs.filter(([, m]) => m.type === 'desk-key').map(([id, m]) => [id, m.key, m.id || null, m.front || null]);
  const taken = toTabs.filter(([, m]) => m.type === 'ctrl-words-armed' && m.taken).length;
  console.log(JSON.stringify({desk, reloads, taken, start, created, removed, updated,
    native: native.filter((m) => m.type === 'desk-keys' || m.type === 'key-taken' || m.type === 'desk-reload-failed')}));
})();
"""

LINK_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson] = process.argv.slice(1);
const posted = [], toBg = [], fromBg = [], fromPage = [];
const window = {postMessage: (m) => posted.push(m), addEventListener: (t, f) => { if (t === 'message') fromPage.push(f); }};
const chrome = {runtime: {id: 'x', lastError: undefined, onMessage: {addListener: (f) => fromBg.push(f)},
  sendMessage: (m, cb) => { toBg.push(m); if (cb) cb(m.type === 'is-desk' ? {desk: true, origin: 'https://desk.example.com'} : undefined); }}};
vm.runInNewContext(fs.readFileSync(script, 'utf8'), {window, chrome, location: {origin: 'https://desk.example.com'},
  Object, setTimeout, clearTimeout});
const desk = (d, source) => fromPage.forEach((f) => f({source: source || window, origin: 'https://desk.example.com',
  data: Object.assign({source: 'desk'}, d)}));
const bg = (m) => fromBg.forEach((f) => f(Object.assign({origin: 'https://desk.example.com'}, m), {id: 'x'}, () => {}));
for (const s of JSON.parse(stepsJson)) vm.runInNewContext(s, {desk, bg});
console.log(JSON.stringify({posted: posted.filter((m) => m.type === 'key'),
  toBg: toBg.filter((m) => m.type === 'desk-taken' || m.type === 'key-taken')}));
"""

FRAME_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson] = process.argv.slice(1);
const sent = [], on = {keydown: [], keyup: []}, heard = [];
const window = {addEventListener: (t, f) => { if (on[t]) on[t].push(f); }};
const chrome = {runtime: {id: 'x', lastError: undefined, onMessage: {addListener: (f) => heard.push(f)},
  sendMessage: (m, cb) => { sent.push(m); if (cb) cb(m.what === 'hello' ? {on: false, words: false} : undefined); }}};
vm.runInNewContext(fs.readFileSync(script, 'utf8'), {window, chrome, Object});
const key = (type, o) => { const e = Object.assign({isTrusted: true, ctrlKey: false, altKey: false, shiftKey: false,
  metaKey: false, repeat: false, preventDefault() {}, stopImmediatePropagation() {}}, o); on[type].forEach((f) => f(e)); };
const tell = (m) => heard.forEach((f) => f(m, {id: 'x'}));
for (const s of JSON.parse(stepsJson)) vm.runInNewContext(s, {key, tell});
console.log(JSON.stringify({sent: sent.filter((m) => m.what !== 'hello')}));
"""


WEB_KEYS_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, deskWords] = process.argv.slice(1);
const sent = [], on = {keydown: [], keyup: [], keypress: [], blur: [], focus: []};
const window = {addEventListener: (t, f) => { if (on[t]) on[t].push(f); }};
window.top = window;
const chrome = {runtime: {id: 'x', lastError: undefined, onMessage: {addListener: () => {}},
  sendMessage: (m, cb) => { sent.push(m); if (cb) cb(m.cmd === 'desk-words' ? Object.assign({on: deskWords !== 'off'},
    deskWords === 'taken' ? {taken: true} : {}) : undefined); }}};
vm.runInNewContext(fs.readFileSync(script, 'utf8'), {window, chrome, Date, document: undefined,
  location: {protocol: 'https:'}});
let stopped = 0;
const key = (type, o) => { const e = Object.assign({isTrusted: true, ctrlKey: false, altKey: false, shiftKey: false,
  metaKey: false, repeat: false, preventDefault() { if (type === 'keydown') stopped++; }, stopImmediatePropagation() {}}, o);
  on[type].forEach((f) => f(e)); };
key('keydown', {ctrlKey: true, shiftKey: true, key: '~', code: 'Backquote'});
key('keydown', {ctrlKey: true, shiftKey: true, key: '~', code: 'Backquote', repeat: true});
key('keyup', {ctrlKey: false, shiftKey: true, key: 'Control', code: 'ControlLeft'});
key('keyup', {ctrlKey: false, key: 'c', code: 'KeyC'});
console.log(JSON.stringify({stopped, sent: sent.filter((m) => m.cmd !== 'desk-words')}));
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class BrowserKeys(unittest.TestCase):
    """CONTRACT section 9 (1 January 2027): Ctrl+` with and without Shift in every frame of the Browser."""

    def keys(self, desk_words):
        return base.node(WEB_KEYS_HARNESS, str(RFS / 'usr/share/thinclient/web-extension/keys.js'), desk_words)

    def test_ctrl_shift_backtick_goes_to_the_desk_as_app_previous_once_then_ctrl_up_once(self):
        out = self.keys('taken')
        self.assertEqual(out['sent'], [{'cmd': 'desk-word', 'word': 'app-previous'}, {'cmd': 'ctrl-up'}])
        self.assertEqual(out['stopped'], 2, 'kept from the site, the repeat too')

    def test_without_key_taken_it_stays_the_sites_never_swallowed(self):
        for words in ('off', 'words'):         # no keys of 28 December; those keys but no key-taken
            out = self.keys(words)
            self.assertEqual(out['sent'], [], words)
            self.assertEqual(out['stopped'], 0, words)

    def test_the_worker_and_the_strip_carry_the_word_only_while_taken(self):
        ext = RFS / 'usr/share/thinclient/web-extension'
        worker = (ext / 'background.js').read_text(encoding='utf-8')
        self.assertIn("msg.word === 'app-previous' ? deskTaken", worker)
        self.assertIn("deskTaken = a.taken === true", worker)
        self.assertIn('if (Date.now() - lookAt > DESK_FRESH_MS) {', worker, 'read anew when keys.js asks')
        self.assertIn("st.word.word === 'app-previous'", (ext / 'tabs.js').read_text(encoding='utf-8'))

    def test_our_loading_page_is_allowed_and_no_leaving(self):
        s = tcsettings.check({'desk_url': 'https://desk.example.com/'})
        page = 'chrome-extension://' + tcsettings.CONSENT_EXTENSION_ID + '/loading.html'
        self.assertEqual(tcsettings.RELOAD_PAGE, page)
        self.assertIn(page, tcsettings.chromium_policy(s)['URLAllowlist'])
        self.assertNotIn(page, tcsettings.chromium_policy(s, consent=False)['URLAllowlist'])
        self.assertTrue((EXTENSION / 'loading.html').is_file())
        self.assertIn("url.startsWith(chrome.runtime.getURL('loading.html'))",
                      (EXTENSION / 'offline.js').read_text(encoding='utf-8'), 'the offline copy stays')
        worker = (EXTENSION / 'background.js').read_text(encoding='utf-8')
        self.assertNotIn('chrome.tabs.create(', worker[worker.index('function deskReload()'):
                                                       worker.index('function deskReloadAsked(')])

    def test_desk_json_says_taken_and_the_helper_gives_it(self):
        import tclook
        host = base.load('tc_webbt_frozen', RFS / 'usr/local/sbin/thinclient-web-bt-host')
        with tempfile.TemporaryDirectory() as folder:
            tclook.write_desk(folder, True)
            self.assertFalse(tclook.read_desk_taken(folder))
            self.assertNotIn('taken', host.look(folder), 'left out when false')
            tclook.write_desk(folder, True, taken=True)
            self.assertTrue(tclook.read_desk_taken(folder))
            self.assertTrue(tclook.read_desk(folder))
            self.assertIs(host.look(folder)['taken'], True)
            tclook.write_desk(folder, False, taken='yes')
            self.assertFalse(tclook.read_desk_taken(folder))


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class Extension(unittest.TestCase):
    def bg(self, *steps, start=''):
        return base.node(BG_HARNESS, str(EXTENSION / 'background.js'), json.dumps(list(steps)), start)

    def link(self, *steps):
        return base.node(LINK_HARNESS, str(EXTENSION / 'desk-link.js'), json.dumps(list(steps)))

    def frame(self, *steps):
        return base.node(FRAME_HARNESS, str(EXTENSION / 'ctrl-words.js'), json.dumps(list(steps)))

    def test_the_desks_hello_tells_web_ctl_and_a_new_document_forgets(self):
        out = self.bg("page({type: 'desk-taken', taken: true}, {frameId: 2})",
                      "page({type: 'desk-taken', taken: true}, {origin: 'https://files.example.com', url: 'https://files.example.com/'})",
                      "page({type: 'desk-taken', taken: true})",
                      "page({type: 'desk-taken', taken: true})",
                      'commit(2)', 'commit(1)')
        self.assertEqual(out['native'], [{'type': 'desk-keys', 'taken': True, 'support': False},
                                         {'type': 'desk-keys', 'taken': False, 'support': False}])
        self.assertGreater(out['taken'], 0, "the Desk's frames are told to report Ctrl")

    def test_an_older_desk_and_the_sign_in_tell_nothing(self):
        out = self.bg("page({type: 'desk-taken', taken: false})", "gate({type: 'desk-key', key: 'app-next'})")
        self.assertEqual(out['native'], [])
        self.assertEqual(out['desk'], [[1, 'app-next', None, None]], 'as before')
        out = self.bg('signIn()', "page({type: 'desk-taken', taken: true}, {url: 'https://desk.example.com/login'})")
        self.assertEqual(out['native'], [])
        out = self.bg('signIn()', "page({type: 'desk-taken', taken: true})")   # a hello just before the move there
        self.assertEqual(out['native'], [], "the tab's present address counts too")

    def test_the_helper_is_told_at_each_connect_also_not_taken(self):
        out = self.bg()
        self.assertEqual(out['start'], [{'type': 'desk-keys', 'taken': False, 'support': False}])

    def test_the_key_goes_with_its_id_and_the_answer_comes_back(self):
        out = self.bg("page({type: 'desk-taken', taken: true})",
                      "gate({type: 'desk-key', key: 'app-next', id: 'k1-1', front: 'desk'})",
                      "gate({type: 'desk-key', key: 'app-previous', id: 'k1-2', front: 'browser'})",
                      "gate({type: 'desk-key', key: 'app-previous', id: 'bad id', front: 'desk'})",
                      "page({type: 'key-taken', id: 'k1-1'})",
                      "page({type: 'key-taken', id: 'k1-1'}, {frameId: 3})",
                      "page({type: 'key-taken', id: 'not ok'})")
        self.assertEqual(out['desk'][:2], [[1, 'app-next', 'k1-1', 'desk'], [1, 'app-previous', 'k1-2', 'browser']])
        self.assertNotIn([1, 'app-previous', None, None], out['desk'])
        self.assertEqual([m for m in out['native'] if m['type'] == 'key-taken'], [{'type': 'key-taken', 'id': 'k1-1'}])

    def test_ctrl_up_once_after_the_press_also_when_let_go_before_it_came_round(self):
        out = self.bg("page({type: 'desk-taken', taken: true})",
                      "page({type: 'ctrl-words', what: 'ctrl', down: true})",
                      "page({type: 'ctrl-words', what: 'ctrl', down: false})",      # let go before the press came
                      "gate({type: 'desk-key', key: 'app-next', id: 'k1-1', front: 'desk'})")
        self.assertEqual([d[1] for d in out['desk']], ['app-next', 'ctrl-up'])
        out = self.bg("page({type: 'desk-taken', taken: true})",
                      "page({type: 'ctrl-words', what: 'ctrl', down: true})",
                      "gate({type: 'desk-key', key: 'app-next', id: 'k1-1', front: 'desk'})",
                      "gate({type: 'desk-key', key: 'app-next', id: 'k1-2', front: 'desk'})",   # a repeat
                      "page({type: 'ctrl-words', what: 'ctrl', down: false})",
                      "page({type: 'ctrl-words', what: 'ctrl', down: false})")
        self.assertEqual([d[1:3] for d in out['desk']], [['app-next', 'k1-1'], ['app-next', 'k1-2'], ['ctrl-up', None]])

    def test_an_early_release_counts_once_and_not_an_old_one(self):
        out = self.bg("page({type: 'desk-taken', taken: true})",
                      "page({type: 'ctrl-words', what: 'ctrl', down: true})",
                      "page({type: 'ctrl-words', what: 'ctrl', down: false})",      # Ctrl+C, say
                      'later(5000)',
                      "gate({type: 'desk-key', key: 'app-next', id: 'k1-1', front: 'desk'})",
                      "gate({type: 'desk-key', key: 'app-next', id: 'k1-2', front: 'desk'})")
        self.assertEqual([d[1] for d in out['desk']], ['app-next', 'app-next'], 'no ctrl-up for an old release')
        out = self.bg("page({type: 'desk-taken', taken: true})",
                      "page({type: 'ctrl-words', what: 'ctrl', down: true})",
                      "page({type: 'ctrl-words', what: 'ctrl', down: false})",      # before the press came round
                      "gate({type: 'desk-key', key: 'app-next', id: 'k1-1', front: 'desk'})",
                      "gate({type: 'desk-key', key: 'app-next', id: 'k1-2', front: 'desk'})")
        self.assertEqual([d[1] for d in out['desk']], ['app-next', 'ctrl-up', 'app-next'], 'once')

    def test_load_again_loads_the_desk_in_its_own_tab_through_our_page(self):
        desk = "page({type: 'desk-taken', taken: true})"
        for win in ('', 'appWindow()'):                     # an app window takes no second tab: none is opened
            steps = [desk, 'allWindows()'] + ([win] if win else []) + ["gate({type: 'desk-reload'})"]
            out = self.bg(*steps)
            self.assertEqual(out['updated'], [[1, 'loading.html']], win or 'normal')
            self.assertEqual((out['created'], out['removed']), ([], []), 'no tab opened or closed')
            out = self.bg(*steps, "commitAt(1, 'loading.html')", 'runTimers()')
            self.assertEqual(out['updated'], [[1, 'loading.html'], [1, 'https://desk.example.com/app/home']])
            self.assertEqual((out['created'], out['removed']), ([], []))
            self.assertNotIn({'type': 'desk-reload-failed'}, out['native'])
        out = self.bg(desk, 'allWindows()', "gate({type: 'desk-reload'})", "gate({type: 'desk-reload'})")
        self.assertEqual(out['updated'], [[1, 'loading.html']], 'once')
        out = self.bg(desk, 'allWindows()', "gate({type: 'desk-reload'})", "commitAt(1, 'https://other.example.com/')")
        self.assertEqual(out['updated'], [[1, 'loading.html']], 'only after our own page came')

    def test_our_page_always_goes_on_to_the_desk(self):
        desk = "page({type: 'desk-taken', taken: true})"
        there = [1, 'https://desk.example.com/app/home']
        for asked in ([], ['leaveBox()']):                  # late: after the time, with and without "Leave site?"
            out = self.bg(desk, 'allWindows()', "gate({type: 'desk-reload'})", *asked, 'runTimers()',
                          "commitAt(1, 'loading.html')")
            self.assertEqual(out['updated'], [[1, 'loading.html'], there], asked)
            self.assertEqual(out['native'].count({'type': 'desk-reload-failed'}), 0 if asked else 1, asked)
        out = self.bg("commitAt(1, 'loading.html')")       # no press remembered (back in the history)
        self.assertEqual(out['updated'], [there])
        out = self.bg(start='loading.html')                 # a new worker finds a tab there
        self.assertEqual(out['updated'], [there])
        out = self.bg()
        self.assertEqual(out['updated'], [], 'a tab on the Desk is left alone')

    def test_load_again_that_does_not_work_says_so(self):
        desk = "page({type: 'desk-taken', taken: true})"
        failed = {'type': 'desk-reload-failed'}
        out = self.bg(desk, 'allWindows()', "gate({type: 'desk-reload'})", 'runTimers()')
        self.assertIn(failed, out['native'], 'our page never came')
        out = self.bg(desk, 'allWindows()', 'failUpdates()', "gate({type: 'desk-reload'})")
        self.assertIn(failed, out['native'], 'our page refused')
        out = self.bg(desk, "gate({type: 'desk-reload'})", 'runTimers()')
        self.assertEqual(out['updated'], [])

    def test_desk_link_sends_ids_only_to_a_desk_that_answers(self):
        out = self.link("desk({type: 'hello', can: ['keys-1228', 'key-taken']})",
                        "bg({type: 'desk-key', key: 'app-next', id: 'k1-1', front: 'desk'})",
                        "bg({type: 'desk-key', key: 'app-previous', id: 'k1-2'})",
                        "bg({type: 'desk-key', key: 'app-previous'})",
                        "desk({type: 'key-taken', id: 'k1-1'})",
                        "desk({type: 'key-taken', id: 'k1-1'})",          # once only
                        "desk({type: 'key-taken', id: 'k9-9'})",          # never sent
                        "desk({type: 'key-taken', id: 'k1-2'}, {})")      # not this window
        self.assertEqual(out['posted'], [
            {'source': 'thinclient', 'type': 'key', 'key': 'app-next', 'id': 'k1-1', 'front': 'desk'},
            {'source': 'thinclient', 'type': 'key', 'key': 'app-previous', 'id': 'k1-2', 'front': 'browser'}])
        self.assertEqual(out['toBg'], [{'type': 'desk-taken', 'taken': True}, {'type': 'key-taken', 'id': 'k1-1'}])
        old = self.link("desk({type: 'hello', can: ['keys-1228']})",
                        "bg({type: 'desk-key', key: 'app-next', id: 'k1-1', front: 'desk'})",
                        "bg({type: 'desk-key', key: 'app-previous', id: 'k1-2', front: 'desk'})")
        self.assertEqual(old['posted'], [{'source': 'thinclient', 'type': 'key', 'key': 'app-next'}],
                         'an older Desk: no id, no app-previous')
        self.assertEqual(old['toBg'], [{'type': 'desk-taken', 'taken': False}])

    def test_ctrl_words_reports_ctrl_only_in_the_desks_tab_while_taken(self):
        out = self.frame("key('keydown', {key: 'Control', ctrlKey: true})", "key('keyup', {key: 'Control'})")
        self.assertEqual(out['sent'], [])
        out = self.frame("tell({type: 'ctrl-words-armed', on: false, words: true, taken: true})",
                         "key('keydown', {key: 'Control', ctrlKey: true})",
                         "key('keydown', {key: 'Control', ctrlKey: true, repeat: true})",
                         "key('keyup', {key: 'Control'})")
        self.assertEqual(out['sent'], [{'type': 'ctrl-words', 'what': 'ctrl', 'down': True},
                                       {'type': 'ctrl-words', 'what': 'ctrl', 'down': False}])


# ---------- the guide and the texts ----------

class Guide(unittest.TestCase):
    def test_the_guide_names_the_box_and_its_words(self):
        text = (base.ROOT / 'docs/guides/thin-clients.md').read_text(encoding='utf-8')
        self.assertIn('### A Desk that does not answer Ctrl+\\` (1 January 2027)', text)
        for words in (TITLE, NOTE, '**Wait**', '**Load again**', 'desk_answer_seconds', tcfrozen.KEYS_MODE):
            self.assertIn(words, text)


if __name__ == '__main__':
    unittest.main()
