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
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from tests import test_thinclient_web_over as base

tcwindow = base.tcwindow
tcsettings = base.tcsettings
import tcbox  # noqa: E402  (the lib folder is on the path through the module above)

EXTENSION = base.EXTENSION
SWAY_CONFIG = base.RFS / 'usr/share/thinclient/sway/config'


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Rules(unittest.TestCase):
    def test_kinds(self):
        for kind in ('alert', 'confirm', 'prompt', 'leave'):
            self.assertEqual(tcbox.kind_of(kind), kind)
        for bad in (None, 'print', 1, 'ALERT'):
            self.assertEqual(tcbox.kind_of(bad), 'other')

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
            self.sway._box_keys_on()                                  # a late timer: the lock's mode is not touched
        self.assertEqual(self.fake.commands(), [])

    def test_the_desk_in_front_is_the_focused_workspace(self):
        self.fake.answers[tcwindow.GET_WORKSPACES] = [{'name': 'desk', 'focused': True}]
        self.assertTrue(self.sway.desk_in_front())
        self.fake.answers[tcwindow.GET_WORKSPACES] = [{'name': 'desk', 'focused': False},
                                                      {'name': tcwindow.PERSONAL, 'focused': True}]
        self.assertFalse(self.sway.desk_in_front())

    def test_the_mode_is_in_the_sway_config_without_other_bindings(self):
        text = SWAY_CONFIG.read_text()
        block = re.search(r'mode "%s" \{(.*?)\n\}' % tcbox.MODE, text, re.S)
        self.assertIsNotNone(block)
        keys = re.findall(r'bindsym (\S+) nop', block.group(1))
        self.assertEqual(set(keys) >= {'Return', 'KP_Enter', 'space', 'Escape', 'Tab'}, True)
        self.assertNotIn('exec', block.group(1))


class BoxWindow(base.FakeWindow):
    def __init__(self):
        super().__init__()
        self.desk_front, self.boxed, self.can_box = True, [], True

    def desk_in_front(self):
        return self.desk_front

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
        self.enterContext(redirect_stdout(io.StringIO()))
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
        self.assertEqual(self.box({'open': True, 'kind': 'Some page text'}), {'raised': True})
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
        self.assertEqual(calls, [('box', {'open': True, 'kind': 'alert', 'support': True}),
                                 ('box', {'open': False})])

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

    def test_only_the_kind_crosses_and_never_by_post_message(self):
        main = (EXTENSION / 'box-main.js').read_text()
        bridge = (EXTENSION / 'box.js').read_text()
        for name in ('alert', 'confirm', 'prompt', 'beforeunload', 'onbeforeunload'):
            self.assertIn(name, main)
        self.assertNotIn('postMessage', main + bridge)
        self.assertIn("stringify({open, kind})", main)                 # the box's text never leaves
        self.assertIn("{type: 'box', open: msg.open, kind: msg.kind}", bridge)

    def test_the_background_passes_on_the_desk_windows_marks_only(self):
        text = (EXTENSION / 'background.js').read_text()
        self.assertIn("msg.type === 'box'", text)
        self.assertIn('top !== deskOrigin', text)
        self.assertIn("last.type === 'request'", text)                 # a support question waits
        self.assertIn('boxGone(e.tabId)', text)
        self.assertIn('boxGone(tabId)', text)


if __name__ == '__main__':
    unittest.main()
