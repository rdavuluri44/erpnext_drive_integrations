"""Thin clients: sway in place of cage (P219; owner, 11 December 2026).

The image runs sway with our configuration only: no key bindings, no console switch, no Xwayland; one workspace where
the Desk fills the screen and the Web window floats under the Desk bar or waits in the scratchpad (P231; owner,
12 December 2026), shown and hidden by thinclient-web-ctl over sway's IPC socket; the Web browser on its own Wayland
socket with a security context; a test-only software renderer for the virtual PC. The IPC and Wayland wire tests run
where there are unix sockets (Linux, the CI); the rest everywhere. Written with AI assistance (Claude).
"""
import importlib.machinery
import importlib.util
import json
import math
import os
import re
import socket
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
import thinclient as tc  # noqa: E402
import tcsettings  # noqa: E402
import tcwayland  # noqa: E402
import tcwindow  # noqa: E402

UNIX = hasattr(socket, 'AF_UNIX') and hasattr(socket, 'send_fds')
CONFIG = RFS / 'usr/share/thinclient/sway/config'
SITES = [{'id': 'tax', 'name': 'Tax portal', 'url': 'https://www.tax.example.org/', 'hosts': ['tax.example.org']}]


def load(name, path):
    os.environ['THINCLIENT_LIB'] = str(LIB)
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def config_lines(top_level=False):
    """The configuration's commands; top_level: outside blocks such as bar { ... }."""
    out, depth = [], 0
    for raw in CONFIG.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if line == '}':
            depth -= 1
            continue
        if not top_level or depth == 0:
            out.append(line)
        if line.endswith('{'):
            depth += 1
    return out


class Config(unittest.TestCase):
    def test_no_key_binding_reload_exit_or_mode(self):
        # P198, 25 December 2026: Alt+F4 and Ctrl+N bound to do nothing (Win+L's lock binding of 22 December 2026 is
        # gone), and the session lock's mode, whose bindings do nothing (tests/test_thinclient_lock.py). Nothing else.
        # 28 December 2026 (tcbox.py): and the mode "thinclient-box", whose bindings do nothing (tests/test_thinclient_box.py)
        # 1 January 2027 (tcfrozen.py): and the mode "thinclient-keys" (tests/test_thinclient_frozen_desk.py)
        lock = ('bindsym --to-code Mod1+F4 nop', 'bindsym --to-code Ctrl+n nop', 'mode "thinclient-lock" {',
                'mode "thinclient-box" {', 'mode "thinclient-keys" {')
        for line in config_lines(top_level=True):
            word = line.split()[0]
            if line in lock:
                continue
            self.assertNotIn(word, ('bindsym', 'bindcode', 'bindswitch', 'bindgesture', 'mode', 'include', 'set'),
                             line)
            self.assertNotRegex(line, r'\breload\b')
        exits = [line for line in config_lines() if 'exit' in line]
        self.assertEqual(exits, ['exec sh -c \'/usr/local/bin/thinclient-browser; echo "thinclient-kiosk-browser: ended $?"; '
                                 'swaymsg exit\''],
                         'sway ends only when the kiosk browser ends')

    def test_locked_down(self):
        lines = config_lines()
        for line in ('xwayland disable', 'swaynag_command -', 'default_border none', 'focus_on_window_activation none',
                     'focus_follows_mouse no', 'floating_modifier none', 'tiling_drag disable',
                     'workspace desk output *', 'input type:keyboard xkb_options srvrkeys:none',
                     'input type:keyboard xkb_numlock enabled'):   # Num Lock on at the start (20 December 2026)
            self.assertIn(line, lines)

    def test_pointer_speed_a_quarter_step_up_for_mice_and_touchpads(self):
        # Owner, 21 December 2026: "increase the mouse speed by lets say 25%", mice and touchpads ("both"); no setting.
        lines = config_lines()
        self.assertIn('input type:pointer pointer_accel 0.25', lines)
        self.assertIn('input type:touchpad pointer_accel 0.25', lines)
        self.assertFalse([c for c in tcsettings.touchpad_commands(tcsettings.check({})) if 'pointer_accel' in c],
                         'tctouchpad never overwrites the speed')

    def test_one_workspace_and_no_bar_of_its_own(self):
        # P231 (owner, 12 December 2026): the Web window opens below the Desk bar, without "← Desk" or "Close". P236
        # adds one bar, the personal profile's, hidden until a personal session shows it.
        lines = config_lines()
        # P251 adds the power-off notice's bar, hidden too until thinclient-power shows it.
        bars = [line for line in lines if line.split()[0] == 'bar' or line.startswith('bar ')]
        # P281 adds the desk label's bar ("Desk 1" in a desk VM), hidden too until thinclient-desk shows it in a desk VM.
        # Table 3 (owner, 22 December 2026) adds the "onedesk" bar, on no monitor until thinclient-host onedesk-watch
        # adds a second monitor to it on a PC that runs one desk directly.
        # Items 177-177c (owner, 28 December 2026): the "personal" bar is gone; End is a program of its own.
        self.assertEqual(bars, ['bar {', 'bar {', 'bar {'], lines)
        blocks = {}
        for start in [i for i, line in enumerate(lines) if line == 'bar {']:
            block = lines[start:]
            blocks[block[1]] = block[:block.index('colors {')]
        self.assertEqual(sorted(blocks), ['id desk', 'id onedesk', 'id power'])
        self.assertIn("exec sh -c 's=$(stat -c %i \"$SWAYSOCK\"); while [ \"$(stat -c %i \"$SWAYSOCK\" 2>/dev/null)\" = "
                      "\"$s\" ]; do [ -e /run/thinclient/locked ] || /usr/local/lib/thinclient/tcpersonal-end; sleep 2; "
                      "done'", lines)
        lock = (RFS / 'usr/local/lib/thinclient/tclock.py').read_text(encoding='utf-8')     # the file the loop reads
        self.assertIn("RUN = os.environ.get('THINCLIENT_RUN', '/run/thinclient')", lock)
        self.assertIn("STATE = os.path.join(RUN, 'locked')", lock)
        self.assertFalse((RFS / 'usr/local/lib/thinclient/tcpersonal-bar').exists())
        for bar, command in (('id onedesk', '/usr/local/sbin/thinclient-host onedesk'),
                             ('id power', '/usr/local/lib/thinclient/tcpower-bar'),
                             ('id desk', '/usr/local/sbin/thinclient-desk label')):
            for line in ('mode invisible', 'hidden_state hide', 'modifier none', 'workspace_buttons no',
                         'status_command ' + command):
                self.assertIn(line, blocks[bar])
        self.assertEqual([line for line in lines if line.startswith('workspace ')], ['workspace desk output *'])
        self.assertIn('default_floating_border none', lines)
        self.assertFalse((RFS / 'usr/local/sbin/thinclient-web-bar').exists())

    def test_idle_hooks_and_the_kiosk_browser(self):
        lines = config_lines()
        idle = [line for line in lines if line.startswith('exec swayidle')]
        self.assertEqual(len(idle), 1)
        self.assertIn("'/usr/local/sbin/thinclient-web-ctl seat idle 30; /usr/local/sbin/thinclient-profile-ctl seat "
                      "idle 30'", idle[0])
        # P251: the first input turns the outputs on before anything else (thinclient-power may have turned them off)
        self.assertIn("resume 'swaymsg \"output * power on\"; /usr/local/sbin/thinclient-web-ctl seat active; "
                      "/usr/local/sbin/thinclient-profile-ctl seat active'", idle[0])


class KioskUnit(unittest.TestCase):
    def test_sway_with_our_config_and_a_fixed_ipc_socket(self):
        unit = (RFS / 'etc/systemd/system/thinclient-kiosk.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/bin/sway --config /usr/share/thinclient/sway/config', unit)
        self.assertIn('Environment=SWAYSOCK=' + tcwindow.SWAYSOCK, unit)
        self.assertIn('RuntimeDirectory=' + os.path.basename(os.path.dirname(tcwindow.SWAYSOCK)), unit)
        self.assertIn('RuntimeDirectoryMode=0700', unit)
        self.assertIn('EnvironmentFile=-/etc/thinclient/kiosk-test.env', unit)
        self.assertIn('User=kiosk', unit)
        self.assertNotIn('/usr/bin/cage', unit)
        web = (RFS / 'etc/systemd/system/thinclient-web.service').read_text(encoding='utf-8')
        self.assertIn('-/run/thinclient-sway', web)             # the Web browser never sees sway's IPC socket

    def test_packages(self):
        self.assertIn('sway', tc.CORE_PACKAGES)
        self.assertIn('swayidle', tc.CORE_PACKAGES)
        for gone in ('cage', 'xwayland'):
            self.assertNotIn(gone, tc.CORE_PACKAGES)
        with self.assertRaises(tc.ProfileError):
            tc.check_profile({'extra_packages': ['xwayland']})
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('xwayland must not be in the image', (MODULE / 'customize-base.sh').read_text(encoding='utf-8'))
        self.assertNotIn('thinclient-web-bar', customize)
        self.assertEqual(tc.COMPOSITOR, 'sway')

    def test_software_rendering_only_in_a_test_image(self):
        files = tc.rootfs_files(tc.check_profile({}))
        self.assertEqual(files['etc/thinclient/kiosk-test.env'], '')
        with self.assertRaises(tc.ProfileError) as caught:
            tc.check_profile({'boot': {'software_render': True}})
        self.assertIn('boot.serial_log', str(caught.exception))
        with self.assertRaises(tc.ProfileError):
            tc.check_profile({'boot': {'software_render': 'yes', 'serial_log': True}})
        test = tc.rootfs_files(tc.check_profile({'boot': {'software_render': True, 'serial_log': True}}))
        self.assertEqual(test['etc/thinclient/kiosk-test.env'], 'WLR_RENDERER=pixman\n')


class Browsers(unittest.TestCase):
    def test_the_kiosk_flags_change_only_with_the_web_app(self):
        plain = tcsettings.chromium_flags(tcsettings.check({'desk_url': 'https://desk.example.com/'}))
        self.assertNotIn('--disable-background-timer-throttling', plain)
        self.assertNotIn('--class=thinclient-desk', plain)
        web = tcsettings.chromium_flags(tcsettings.check({'desk_url': 'https://desk.example.com/',
                                                          'web': {'sites': SITES}}))
        for flag in ('--class=thinclient-desk', '--disable-backgrounding-occluded-windows',
                     '--disable-renderer-backgrounding', '--disable-background-timer-throttling'):
            self.assertIn(flag, web)
        self.assertEqual(web[:len(plain)], plain)

    def test_with_the_web_app_the_desk_is_an_app_window(self):
        # P231: sway never draws a window over a full-screen one, and a kiosk window out of full screen shows
        # Chromium's tabs and address bar; an app window shows neither
        plain = tcsettings.files(tcsettings.check({'desk_url': 'https://desk.example.com/'}))
        self.assertEqual(plain['etc/thinclient/desk-window'], ('', 'kiosk'))
        web = tcsettings.files(tcsettings.check({'desk_url': 'https://desk.example.com/', 'web': {'sites': SITES}}))
        self.assertEqual(web['etc/thinclient/desk-window'], ('app\n', 'kiosk'))
        launcher = (MODULE / 'templates/thinclient-browser.template').read_text(encoding='utf-8')
        self.assertIn('if [ "$(cat /etc/thinclient/desk-window 2>/dev/null || true)" = app ]; then', launcher)
        self.assertIn('--app="$start"', launcher)
        self.assertLess(launcher.index('--app="$start"'), launcher.rindex('  "$start"'))
        self.assertIn('--kiosk', tcsettings.chromium_flags(tcsettings.check({'desk_url': 'https://desk.example.com/',
                                                                             'web': {'sites': SITES}})))

    def test_a_keyboard_window_beside_an_app_window_desk_is_closed(self):
        background = (RFS / 'usr/share/thinclient/consent-extension/background.js').read_text(encoding='utf-8')
        self.assertIn("if (!win || win.type !== 'normal' || all.length < 2) return;", background)
        self.assertIn("if (tabs.some((t) => t.openerTabId !== undefined)) return;", background)

    def test_a_web_page_cannot_go_full_screen(self):
        policy = tcsettings.web_policy(tcsettings.check({'desk_url': 'https://desk.example.com/',
                                                         'web': {'sites': SITES}}))
        self.assertIs(policy['FullscreenAllowed'], False)


class FakeIPC:
    """Stands in for one IPC connection: answers by message type; events come from a list."""

    def __init__(self, sway):
        self.sway, self.sock = sway, None

    def request(self, kind, payload=''):
        self.sway.sent.append((kind, payload))
        if self.sway.down:
            raise tcwindow.IpcError('sway does not answer')
        if kind == tcwindow.RUN_COMMAND:
            return [{'success': not self.sway.refuse}] * len(payload.split(';'))
        if kind == tcwindow.SUBSCRIBE:
            return {'success': True}
        return self.sway.answers[kind]

    def wait(self, _seconds):
        if not self.sway.events:
            self.sway.stop.set()
            return False
        return True

    def receive(self):
        event = self.sway.events.pop(0)
        if isinstance(event, tuple):        # ('tree', tree): sway's tree from here on (a window opened meanwhile)
            self.sway.answers[tcwindow.GET_TREE] = event[1]
            return 0x80000003, None
        return 0x80000003, event

    def close(self):
        pass


DESK_PID, WEB_PID, OTHER_PID = 41, 42, 43
KIOSK_UID, WEB_UID = 1000, 1999
UIDS = {DESK_PID: KIOSK_UID, WEB_PID: WEB_UID, OTHER_PID: 7}


def view(cid, pid, app_id='', focused=False, fullscreen=0, name=''):
    return {'type': 'con', 'id': cid, 'pid': pid, 'app_id': app_id, 'focused': focused, 'fullscreen_mode': fullscreen,
            'name': name, 'nodes': [], 'floating_nodes': []}


def tree(tiled=(), floating=(), scratch=()):
    """sway's tree: the screen with the workspace "desk", and sway's own output with the scratchpad."""
    return {'type': 'root', 'nodes': [
        {'type': 'output', 'name': '__i3', 'nodes': [
            {'type': 'workspace', 'name': tcwindow.SCRATCH, 'nodes': [], 'floating_nodes': list(scratch)}]},
        {'type': 'output', 'name': 'Virtual-1', 'nodes': [
            {'type': 'workspace', 'name': 'desk', 'nodes': list(tiled), 'floating_nodes': list(floating)}]}]}


class FakeSway:
    def __init__(self, width=1280, height=800, scale=1.0):
        self.sent, self.down, self.refuse, self.events = [], False, False, []
        self.stop = threading.Event()
        self.answers = {tcwindow.GET_TREE: tree(),
                        tcwindow.GET_WORKSPACES: [{'name': 'desk', 'focused': True, 'output': 'Virtual-1',
                                                   'rect': {'x': 0, 'y': 0, 'width': width, 'height': height}}],
                        tcwindow.GET_OUTPUTS: [{'name': 'Virtual-1', 'scale': scale}]}

    def commands(self):
        return [p for k, p in self.sent if k == tcwindow.RUN_COMMAND]


class Window(unittest.TestCase):
    """P231 (owner, 12 December 2026): the Web window floats under the Desk bar, or waits in the scratchpad."""

    def setUp(self):
        patcher = mock.patch.object(tcwindow, 'owner_uid', lambda pid, proc='/proc': UIDS.get(pid))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.fake = FakeSway()
        self.sway = tcwindow.Sway(connect=lambda: FakeIPC(self.fake))
        self.sway.users(WEB_UID, KIOSK_UID)

    def screen(self, **kwargs):
        self.fake.answers[tcwindow.GET_TREE] = tree(**kwargs)

    def test_web_shows_its_window_under_the_desk_bar(self):
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')], scratch=[view(7, WEB_PID, 'chrome-web')])
        self.sway.show_web(60)
        self.assertEqual(self.fake.commands(), [
            '[con_id=7] scratchpad show; [con_id=7] floating enable; '
            '[con_id=7] resize set width 1280 px height 740 px; [con_id=7] move position 0 60; [con_id=7] focus'])

    def test_the_bar_height_is_in_screen_pixels_and_kept(self):
        self.fake = FakeSway(width=640, height=400, scale=2.0)          # a screen scaled 2:1 by sway
        self.sway = tcwindow.Sway(connect=lambda: FakeIPC(self.fake))
        self.sway.users(WEB_UID, KIOSK_UID)
        self.screen(floating=[view(7, WEB_PID)])
        self.sway.show_web(89)                                          # 44.5 of sway's pixels: rounded up
        self.assertIn('[con_id=7] resize set width 640 px height 355 px; [con_id=7] move position 0 45',
                      self.fake.commands()[-1])
        self.sway.show_web()                                            # no new height: the last one
        self.assertIn('move position 0 45', self.fake.commands()[-1])
        self.assertNotIn('scratchpad show', self.fake.commands()[-1])   # already on the screen

    def test_a_height_out_of_range_is_clamped_and_a_wrong_one_ignored(self):
        self.screen(floating=[view(7, WEB_PID)])
        for given, kept in ((5, tcwindow.TOP_MIN), (10000, tcwindow.TOP_MAX), (True, tcwindow.TOP_MAX),
                            ('44', tcwindow.TOP_MAX), (44.0, tcwindow.TOP_MAX), (50, 50)):
            self.sway.show_web(given)
            self.assertEqual(self.sway.top, kept, given)
        self.assertEqual(tcwindow.Sway().top, tcwindow.TOP_DEFAULT)

    def test_another_app_hides_the_web_window_with_its_pages(self):
        self.screen(tiled=[view(5, DESK_PID)], floating=[view(7, WEB_PID, focused=True), view(9, WEB_PID)])
        self.sway.show_desk()
        self.assertEqual(self.fake.commands(), ['[con_id=7] move scratchpad; [con_id=9] move scratchpad'])
        self.assertNotIn('kill', self.fake.commands()[0])
        self.screen(tiled=[view(5, DESK_PID, focused=True)], scratch=[view(7, WEB_PID), view(9, WEB_PID)])
        self.sway.show_desk()
        self.assertEqual(len(self.fake.commands()), 1)                  # nothing to hide: no command

    def test_without_sway_the_desk_is_all_there_is(self):
        self.fake.down = True
        self.sway.show_desk()                                 # never fails
        with self.assertRaises(tcwindow.NotAvailable):
            self.sway.show_web()
        self.assertFalse(self.sway.web_focused())
        self.assertFalse(self.sway.web_running())
        self.assertFalse(self.sway.web_shown())
        self.fake.down, self.fake.refuse = False, True
        self.screen(scratch=[view(7, WEB_PID)])
        with self.assertRaises(tcwindow.NotAvailable):
            self.sway.show_web()

    def test_running_shown_and_focused_come_from_sway(self):
        self.screen(tiled=[view(5, DESK_PID)], floating=[view(7, WEB_PID, focused=True)])
        self.assertEqual((self.sway.web_running(), self.sway.web_shown(), self.sway.web_focused()), (True, True, True))
        self.screen(tiled=[view(5, DESK_PID, focused=True)], floating=[view(7, WEB_PID)])
        self.assertEqual((self.sway.web_running(), self.sway.web_shown(), self.sway.web_focused()), (True, True, False))
        self.screen(tiled=[view(5, DESK_PID, focused=True)], scratch=[view(7, WEB_PID)])
        self.assertEqual((self.sway.web_running(), self.sway.web_shown(), self.sway.web_focused()), (True, False, False))
        self.screen(tiled=[view(5, DESK_PID, focused=True)])
        self.assertEqual((self.sway.web_running(), self.sway.web_shown(), self.sway.web_focused()), (False, False, False))
        self.assertEqual(self.sway.desk_window()['id'], 5)

    def test_a_new_web_window_is_placed_as_the_web_app_is(self):
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[view(7, WEB_PID)])
        self.sway.shown = False
        hidden = self.sway.place({'id': 7, 'pid': WEB_PID}, WEB_UID, KIOSK_UID)
        self.assertEqual(hidden, '[con_id=7] floating enable; [con_id=7] resize set width 1280 px height 756 px; '
                                 '[con_id=7] move position 0 44; [con_id=7] move scratchpad')
        self.sway.shown = True
        shown = self.sway.place({'id': 8, 'pid': WEB_PID, 'fullscreen_mode': 1}, WEB_UID, KIOSK_UID)
        self.assertEqual(shown, '[con_id=8] fullscreen disable; [con_id=8] move container to workspace desk; '
                                '[con_id=8] floating enable; [con_id=8] resize set width 1280 px height 756 px; '
                                '[con_id=8] move position 0 44; [con_id=8] focus')

    def test_kiosk_windows_and_strangers(self):
        # the Desk as an app window (the Web app on): out of full screen, filling the workspace
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')])
        self.assertEqual(self.sway.place({'id': 5, 'pid': DESK_PID, 'app_id': 'chrome-desk'}, WEB_UID, KIOSK_UID),
                         '[con_id=5] move container to workspace desk; [con_id=5] floating disable; '
                         '[con_id=5] fullscreen disable')
        # a page the Desk opened in a new (normal) window: under the Desk bar (P276: where it stays when its full screen
        # ends), then full screen, so it shows no browser bars
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk'), view(6, DESK_PID, 'thinclient-desk')])
        self.assertEqual(self.sway.place({'id': 6, 'pid': DESK_PID}, WEB_UID, KIOSK_UID),
                         '[con_id=6] move container to workspace desk; [con_id=6] floating enable; '
                         '[con_id=6] resize set width 1280 px height 756 px; [con_id=6] move position 0 44; '
                         '[con_id=6] fullscreen enable')
        # without the Web app the Desk is a full-screen kiosk window: left as it is
        self.screen(tiled=[view(5, DESK_PID, 'thinclient-desk', fullscreen=1)])
        self.assertEqual(self.sway.place({'id': 5, 'pid': DESK_PID, 'app_id': 'thinclient-desk'}, WEB_UID, KIOSK_UID),
                         '[con_id=5] move container to workspace desk')
        self.screen(tiled=[view(5, DESK_PID, 'thinclient-desk', fullscreen=1), view(6, DESK_PID)])
        self.assertEqual(self.sway.place({'id': 6, 'pid': DESK_PID}, WEB_UID, KIOSK_UID),
                         '[con_id=6] move container to workspace desk')
        self.assertEqual(self.sway.place({'id': 8, 'pid': OTHER_PID}, WEB_UID, KIOSK_UID), '[con_id=8] kill')
        self.assertEqual(self.sway.place({'id': 9, 'pid': 999}, WEB_UID, KIOSK_UID), '[con_id=9] kill')
        self.assertIsNone(self.sway.place({'pid': WEB_PID}, WEB_UID, KIOSK_UID))

    def test_the_watch_places_new_windows_and_refuses_full_screen(self):
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[view(7, WEB_PID)])
        self.sway.shown = True
        later = []
        self.sway.later = lambda seconds, call: later.append((seconds, call))
        self.fake.events = [{'change': 'new', 'container': {'id': 7, 'pid': WEB_PID}},
                            {'change': 'focus', 'container': {'id': 7, 'pid': WEB_PID}},
                            {'change': 'fullscreen_mode', 'container': {'id': 7, 'pid': WEB_PID, 'fullscreen_mode': 1}},
                            {'change': 'fullscreen_mode', 'container': {'id': 5, 'pid': DESK_PID, 'fullscreen_mode': 1}},
                            {'change': 'fullscreen_mode', 'container': {'id': 5, 'pid': DESK_PID, 'fullscreen_mode': 0}}]
        self.sway.watch(WEB_UID, KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertEqual(self.fake.sent[0], (tcwindow.SUBSCRIBE, '["window", "binding"]'))
        commands = self.fake.commands()
        # 28 December 2026 (tcbox.py): first the box's key block is ended (a restart within its second)
        self.assertEqual(commands.pop(0), 'mode default')
        # then the windows already there (sway and the Desk start before the watch connects), oldest first
        self.assertEqual(commands[0], '[con_id=5] move container to workspace desk; [con_id=5] floating disable; '
                                      '[con_id=5] fullscreen disable')
        self.assertTrue(commands[1].startswith('[con_id=7] move container to workspace desk; [con_id=7] floating enable'))
        commands = commands[2:]
        self.assertEqual(len(commands), 3)
        self.assertTrue(commands[0].startswith('[con_id=7] move container to workspace desk; [con_id=7] floating enable'))
        self.assertTrue(commands[1].startswith('[con_id=7] fullscreen disable; '))
        self.assertTrue(commands[1].endswith('[con_id=7] move position 0 44; [con_id=7] focus'))
        self.assertEqual(commands[2], '[con_id=5] fullscreen disable')
        # Chromium sets its own size again after it opens and after leaving full screen: the Web window is placed
        # once more, later (the Desk's window is not)
        self.assertEqual([seconds for seconds, _ in later], [tcwindow.REPLACE_SECONDS] * 2)
        later[1][1]()
        again = self.fake.commands()[-1]
        self.assertTrue(again.startswith('[con_id=7] move container to workspace desk; [con_id=7] floating enable'))
        self.assertTrue(again.endswith('[con_id=7] move position 0 44; [con_id=7] focus'))

    def test_a_full_screen_kiosk_desk_or_another_window_keeps_its_full_screen(self):
        self.screen(tiled=[view(5, DESK_PID, 'thinclient-desk', fullscreen=1)])
        self.assertIsNone(self.sway.refuse_fullscreen({'id': 5, 'pid': DESK_PID, 'fullscreen_mode': 1},
                                                      WEB_UID, KIOSK_UID))
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk'), view(6, DESK_PID, fullscreen=1)])
        self.assertIsNone(self.sway.refuse_fullscreen({'id': 6, 'pid': DESK_PID, 'fullscreen_mode': 1},
                                                      WEB_UID, KIOSK_UID))

    def test_the_web_socket_needs_sways_display(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        sway = tcwindow.Sway(connect=lambda: FakeIPC(self.fake), runtime=tmp.name)
        with self.assertRaises(tcwindow.NotAvailable):
            sway.sandbox_socket(os.path.join(tmp.name, 'w'), 0)
        (Path(tmp.name) / 'wayland-1').write_text('')
        (Path(tmp.name) / 'wayland-1.lock').write_text('')
        self.assertEqual(tcwindow.wayland_display(tmp.name), os.path.join(tmp.name, 'wayland-1'))



# Recorded in the virtual PC on 28 December 2026 (image 20261224-39b87bb, sway 1.10.1, Chromium 156; tcend_pc.py record):
# sway's "new" event for GTK's file chooser, and sway's tree node of that window read at once after the event.
# Guest (the window service stopped, so nothing of ours had touched it): "con" in the event, floating in the tree.
REC_GUEST_NEW = {"id": 10, "type": "con", "pid": 2582, "app_id": "chromium", "name": None, "shell": "xdg_shell",
                 "rect": {"x": 0, "y": 25, "width": 0, "height": -25},
                 "geometry": {"x": 0, "y": 0, "width": 1124, "height": 822}, "fullscreen_mode": 0,
                 "floating": "auto_off", "marks": [], "focused": False, "visible": False}
REC_GUEST_TREE = {"id": 10, "type": "floating_con", "pid": 2582, "app_id": "chromium", "name": "Open File",
                  "shell": "xdg_shell", "rect": {"x": 78, "y": 0, "width": 1124, "height": 822}, "fullscreen_mode": 0,
                  "floating": "user_on", "marks": [], "focused": True, "visible": True,
                  "nodes": [], "floating_nodes": []}
# The Web app (a site's window in front): sway did not float it; tiled beside the Desk in the tree.
REC_WEB_NEW = {"id": 10, "type": "con", "pid": 9263, "app_id": "chromium", "name": None, "shell": "xdg_shell",
               "rect": {"x": 0, "y": 0, "width": 0, "height": 0},
               "geometry": {"x": 0, "y": 0, "width": 1124, "height": 822}, "fullscreen_mode": 0,
               "floating": "auto_off", "marks": [], "focused": False, "visible": True}
REC_WEB_TREE = {"id": 10, "type": "con", "pid": 9263, "app_id": "chromium", "name": "Open File", "shell": "xdg_shell",
                "rect": {"x": 640, "y": 0, "width": 640, "height": 800}, "fullscreen_mode": 0, "floating": "auto_off",
                "marks": [], "focused": True, "visible": True, "nodes": [], "floating_nodes": []}
REC_GUEST_PID, REC_WEB_PID = 2582, 9263


class Dialogs(unittest.TestCase):
    """28 December 2026 (a Guest freeze report: Chromium's "Open File" dialog placed as a sway tab, hidden by one click on
    the browser's tab): every program's dialog floats above its window, centred, inside the screen, with the keyboard,
    in the Desk, the Web app and Guest. sway sends "new" before it floats a dialog (sway 1.10.1, view_map): the event
    says "con", sway's tree read after it says floating."""

    def setUp(self):
        patcher = mock.patch.object(tcwindow, 'owner_uid', lambda pid, proc='/proc': {
            **UIDS, 44: 1201, REC_GUEST_PID: 1201, REC_WEB_PID: WEB_UID}.get(pid))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.fake = FakeSway()
        self.sway = tcwindow.Sway(connect=lambda: FakeIPC(self.fake))
        self.sway.users(WEB_UID, KIOSK_UID)
        self.sway.later = lambda seconds, call: None

    def new(self, cid, pid, width=600, height=400):
        """sway's "new" event for a window: always "con", even for one sway floats a moment later."""
        return {'change': 'new', 'container': {'id': cid, 'pid': pid, 'type': 'con',
                                               'rect': {'width': width, 'height': height}}}

    def test_a_desk_dialog_floats_in_front_and_comes_back_in_front(self):
        desk = view(5, DESK_PID, 'chrome-desk')
        dialog = dict(view(9, DESK_PID), type='floating_con', rect={'width': 600, 'height': 400})
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[desk])
        self.fake.events = [('tree', tree(tiled=[desk], floating=[dialog])),      # sway floated it by itself
                            self.new(9, DESK_PID),
                            {'change': 'focus', 'container': {'id': 5, 'pid': DESK_PID}},   # a click on the Desk
                            {'change': 'focus', 'container': {'id': 9, 'pid': DESK_PID}},
                            {'change': 'close', 'container': {'id': 9, 'pid': DESK_PID}},
                            {'change': 'focus', 'container': {'id': 5, 'pid': DESK_PID}}]
        self.sway.watch(WEB_UID, KIOSK_UID, self.fake.stop, retry_seconds=0)
        commands = self.fake.commands()[1:]         # after the Desk's own window, found at the start (the sweep)
        self.assertIn('[con_id=9] mark --add tc-dialog-9; [con_id=9] move container to workspace desk; '
                      '[con_id=9] floating enable; [con_id=9] move position 340 px 222 px; [con_id=9] focus', commands)
        # centred below the Desk's top row (44 pixels): 44 + (756 - 400) / 2
        self.assertFalse([c for c in commands if '[con_id=9] fullscreen enable' in c or
                          '[con_id=9] floating disable' in c or '[con_id=9] kill' in c])
        self.assertEqual(commands.count('[con_id=9] focus'), 1)     # back in front once; not after it closed
        self.assertFalse(self.sway.is_dialog(9))

    def test_recorded_guest_file_chooser(self):
        self.sway.personal_uid = 1201
        guest = view(7, REC_GUEST_PID, 'thinclient-personal')
        before, after = tree(), tree()
        before['nodes'][1]['nodes'].append({'type': 'workspace', 'name': 'personal', 'nodes': [guest],
                                            'floating_nodes': []})
        after['nodes'][1]['nodes'].append({'type': 'workspace', 'name': 'personal', 'nodes': [guest],
                                           'floating_nodes': [REC_GUEST_TREE]})
        self.fake.answers[tcwindow.GET_TREE] = before
        self.fake.events = [('tree', after),                        # the chooser opened after the watch started
                            {'change': 'new', 'container': REC_GUEST_NEW},
                            {'change': 'focus', 'container': {'id': 7, 'pid': REC_GUEST_PID}}]   # a click behind it
        self.sway.watch(WEB_UID, KIOSK_UID, self.fake.stop, retry_seconds=0)
        commands = self.fake.commands()
        self.assertIn('[con_id=10] mark --add tc-dialog-10; [con_id=10] move container to workspace personal; '
                      '[con_id=10] floating enable; [con_id=10] resize set width 1124 px height 760 px; '
                      '[con_id=10] move position 78 px 40 px; [con_id=10] focus', commands)   # below End, made to fit
        self.assertFalse([c for c in commands if '[con_id=10]' in c and ('layout tabbed' in c or 'floating disable' in c)])
        self.assertEqual(commands[-1], '[con_id=10] focus')       # the click behind it: the chooser keeps the keyboard

    def test_a_guest_dialog_stands_below_end_at_the_browsers_scale(self):
        # Review of a6c7cf359: End (40 px at scale 1, times the browser's scale) at the top right; at 1280 by 800 the
        # chooser reached under it, and a click on the chooser's corner would have ended the session.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        flags = Path(tmp.name) / 'browser-flags'
        for words, top in (('', 40), ("--lang=en '--force-device-scale-factor=1.5'", 60),
                           ('--force-device-scale-factor=1.25', 50), ('--force-device-scale-factor=9', 40)):
            flags.write_text(words, encoding='utf-8')
            with mock.patch.object(tcwindow, 'BROWSER_FLAGS', str(flags)):
                self.assertEqual(tcwindow.browser_scale(), {40: 1.0, 60: 1.5, 50: 1.25}[top])
                self.fake.answers[tcwindow.GET_WORKSPACES] = [
                    {'name': 'personal', 'rect': {'x': 0, 'y': 0, 'width': 1280, 'height': 800}}]
                self.assertEqual(self.sway._box('personal'), (0, top, 1280, 800 - top))
        self.assertEqual(tcwindow.browser_scale(str(Path(tmp.name) / 'none')), 1.0)

    def test_recorded_web_file_chooser(self):
        self.sway.shown = True
        site = view(9, REC_WEB_PID, 'chrome-www.tcsitea.example__p1-Default')
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[site])
        self.fake.events = [('tree', tree(tiled=[view(5, DESK_PID, 'chrome-desk'), REC_WEB_TREE], floating=[site])),
                            {'change': 'new', 'container': REC_WEB_NEW}]
        self.sway.watch(WEB_UID, KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertTrue(self.sway.is_dialog(10))                  # by its name: not Chromium's own
        self.assertIn('[con_id=10] mark --add tc-dialog-10; [con_id=10] move container to workspace desk; '
                      '[con_id=10] floating enable; [con_id=10] resize set width 640 px height 756 px; '
                      '[con_id=10] move position 320 px 44 px; [con_id=10] focus', self.fake.commands())
        self.assertNotIn(10, self.sway.groups)
        # an app window or a window with the browser's --class is never one
        for app_id in ('chrome-www.tcsitea.example__p2-Default', 'thinclient-web'):
            self.assertFalse(self.sway.note_dialog({'id': 11, 'pid': REC_WEB_PID, 'type': 'con', 'app_id': app_id}))

    def test_chromiums_own_windows_are_never_dialogs_even_floating(self):
        # Our own placing can float a site's or Guest's window before its "new" event is read (second review of
        # d9ff97f23): the tree then says floating, and still it is no dialog.
        self.sway.personal_uid = 1201
        for cid, pid, app_id in ((11, REC_WEB_PID, 'chrome-www.tcsitea.example__p2-Default'),
                                 (12, REC_GUEST_PID, 'thinclient-personal'), (13, REC_WEB_PID, 'thinclient-web')):
            floating = {**REC_GUEST_TREE, 'id': cid, 'pid': pid, 'app_id': app_id}
            views = [{'id': cid, 'pid': pid, 'app_id': app_id, 'floating': True, 'uid': None}]
            event = {**REC_GUEST_NEW, 'id': cid, 'pid': pid, 'app_id': app_id}
            self.assertFalse(self.sway.note_dialog(event, views), app_id)
            self.assertFalse(self.sway.note_dialog({**event, 'type': 'floating_con'}, views), app_id)
            self.assertFalse(self.sway.is_dialog(cid))
            self.assertTrue(floating['floating'])

    def test_a_tiled_new_window_is_not_a_dialog_nor_one_placed_before(self):
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk'), view(6, DESK_PID)])
        self.assertFalse(self.sway.note_dialog({'id': 6, 'pid': DESK_PID, 'type': 'con'}))
        # a Web window floated by us, found by the sweep: never taken for a dialog later
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[view(7, WEB_PID)])
        self.sway.sweep(WEB_UID, KIOSK_UID)
        self.assertFalse(self.sway.note_dialog({'id': 7, 'pid': WEB_PID, 'type': 'con'}))
        self.assertTrue(self.sway.note_dialog({'id': 8, 'pid': DESK_PID, 'type': 'con',
                                               'window_properties': {'window_type': 'dialog'}}))
        self.assertFalse(self.sway.note_dialog({'id': 'x', 'type': 'floating_con'}))

    def test_a_dialog_is_never_larger_than_its_workspace_nor_full_screen(self):
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')])
        self.sway.dialogs[9] = DESK_PID
        cmd = self.sway.place({'id': 9, 'pid': DESK_PID, 'rect': {'width': 2000, 'height': 300}, 'fullscreen_mode': 1},
                              WEB_UID, KIOSK_UID)
        self.assertEqual(cmd, '[con_id=9] mark --add tc-dialog-9; [con_id=9] move container to workspace desk; '
                              '[con_id=9] fullscreen disable; [con_id=9] floating enable; '
                              '[con_id=9] resize set width 1280 px height 300 px; '
                              '[con_id=9] move position 0 px 272 px; [con_id=9] focus')
        self.assertTrue(self.sway.refuse_fullscreen({'id': 9, 'pid': DESK_PID, 'fullscreen_mode': 1},
                                                    WEB_UID, KIOSK_UID).startswith('[con_id=9] mark --add'))
        # Guest's workspace's own size counts, less End's 40 pixels at its top
        self.fake.answers[tcwindow.GET_WORKSPACES].append(
            {'name': 'personal', 'output': 'Virtual-1', 'rect': {'x': 0, 'y': 25, 'width': 1280, 'height': 775}})
        self.sway.personal_uid = 1201
        self.sway.dialogs[10] = 44
        self.assertIn('resize set width 600 px height 735 px',
                      self.sway.place({'id': 10, 'pid': 44, 'rect': {'width': 600, 'height': 800}}, WEB_UID, KIOSK_UID))

    def test_a_desk_dialog_never_stands_over_the_desks_top_row(self):
        # Case 7 of the reviewer of a0569f91b (29 December 2026): a Desk dialog left open while the Web app is in
        # front showed a 44-pixel strip over the Desk's top row. Its box starts below that row, at every size and scale.
        for scale, top, expect_top in ((1.0, 44, 44), (1.25, 44, 36), (1.5, 60, 40)):
            fake = FakeSway(scale=scale)
            sway = tcwindow.Sway(connect=lambda f=fake: FakeIPC(f))
            sway.top = top
            screen = sway._screen()
            fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')])
            sway.dialogs[9] = DESK_PID
            cmd = sway.place({'id': 9, 'pid': DESK_PID, 'rect': {'width': 1124, 'height': 822}}, WEB_UID, KIOSK_UID)
            height = screen[1] - expect_top
            self.assertIn(f'resize set width 1124 px height {height} px', cmd)
            self.assertIn(f'move position {(screen[0] - 1124) // 2} px {expect_top} px', cmd)
        # one that grew or was dragged over the row is put back below it
        dialog = dict(view(9, DESK_PID), rect={'x': 320, 'y': 0, 'width': 640, 'height': 800})
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[dialog])
        self.sway.dialogs[9] = DESK_PID
        self.assertEqual(self.sway.keep_inside(9), '[con_id=9] resize set width 640 px height 756 px; '
                                                   '[con_id=9] move position 320 px 44 px')
        dialog['rect'] = {'x': 320, 'y': 44, 'width': 640, 'height': 756}
        self.assertIsNone(self.sway.keep_inside(9))                  # inside its box: left where it is

    def test_showing_the_web_app_puts_an_earlier_desk_dialog_below_the_top_row(self):
        # Review of 108f58bf8: a chooser opened before the Web app's first start was placed for 44 pixels; at 1.5 with
        # a 90-pixel row (60 in sway's pixels) it stood 16 pixels too high until show_web put it back.
        fake = FakeSway(scale=1.5)
        sway = tcwindow.Sway(connect=lambda: FakeIPC(fake))
        dialog = dict(view(9, DESK_PID), rect={'x': 320, 'y': 30, 'width': 640, 'height': 700})
        fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[dialog])
        sway.dialogs[9] = DESK_PID
        sway.show_web(90)
        top = math.ceil(90 / 1.5)
        screen = sway._screen()
        self.assertLessEqual(700, screen[1] - top)                 # it fits: moved below the row, not resized
        self.assertIn(f'[con_id=9] move position 320 px {top + (screen[1] - top - 700) // 2} px', fake.commands())
        self.assertGreaterEqual(top + (screen[1] - top - 700) // 2, top)

    def test_the_newest_dialog_keeps_the_keyboard(self):
        # "Replace the file?" (11) over Save as (9): a click on Save as gives the keyboard back to the question
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')],
                                                    floating=[view(9, DESK_PID), view(11, DESK_PID)])
        self.sway.dialogs.update({9: DESK_PID, 11: DESK_PID})
        self.assertEqual(self.sway.front_dialog({'id': 9, 'pid': DESK_PID}), '[con_id=11] focus')
        self.assertEqual(self.sway.front_dialog({'id': 5, 'pid': DESK_PID}), '[con_id=11] focus')
        self.assertIsNone(self.sway.front_dialog({'id': 11, 'pid': DESK_PID}))
        self.assertIsNone(self.sway.front_dialog({'id': 7, 'pid': WEB_PID}))    # another program: nothing

    def test_after_a_restart_a_marked_dialog_stays_a_dialog(self):
        self.sway.personal_uid = 1201
        guest = view(20, 44)
        dialog = dict(view(21, 44), marks=['tc-dialog-21'])
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')])
        self.fake.answers[tcwindow.GET_TREE]['nodes'][1]['nodes'].append(
            {'type': 'workspace', 'name': 'personal', 'nodes': [guest], 'floating_nodes': [dialog]})
        self.fake.events = []
        self.sway.watch(WEB_UID, KIOSK_UID, self.fake.stop, retry_seconds=0)
        placed = [c for c in self.fake.commands() if '[con_id=21]' in c]
        self.assertEqual(len(placed), 1)
        self.assertIn('[con_id=21] floating enable', placed[0])
        self.assertNotIn('layout tabbed', placed[0])
        self.assertNotIn('floating disable', placed[0])

    def test_a_web_dialog_hides_and_comes_back_with_the_web_app(self):
        site, dialog = view(7, WEB_PID, 'chrome-web'), view(9, WEB_PID)
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[site, dialog])
        self.sway.shown = True
        self.sway.dialogs[9] = WEB_PID
        self.assertEqual(self.sway.place({'id': 9, 'pid': WEB_PID, 'rect': {'width': 600, 'height': 400}},
                                         WEB_UID, KIOSK_UID),
                         '[con_id=9] mark --add tc-dialog-9; [con_id=9] move container to workspace desk; '
                         '[con_id=9] floating enable; [con_id=9] move position center; [con_id=9] focus')
        self.assertNotIn(9, self.sway.groups)                      # never a site's window, never resized as one
        self.sway.show_desk()                                       # Ctrl+`: hidden with the Web window
        self.assertEqual(self.fake.commands()[-1], '[con_id=7] move scratchpad; [con_id=9] move scratchpad')
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')],
                                                    scratch=[site, dialog])
        self.sway.show_web(44)                                      # and back: the dialog last, in front
        self.assertTrue(self.fake.commands()[-1].endswith(
            '[con_id=9] scratchpad show; [con_id=9] floating enable; [con_id=9] move position center; '
            '[con_id=9] focus'))
        self.assertNotIn('[con_id=9] resize', self.fake.commands()[-1])
        # on the screen already (moved by the person): placed again without moving it
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[site, dialog])
        self.sway.relayout()
        self.assertNotIn('[con_id=9]', self.fake.commands()[-1])

    def test_a_guest_dialog_floats_over_the_guest_window(self):
        self.sway.personal_uid = 1201
        self.fake.answers[tcwindow.GET_TREE] = tree(floating=[view(9, 44)])
        self.sway.dialogs[9] = 44
        self.assertEqual(self.sway.place({'id': 9, 'pid': 44, 'rect': {'width': 600, 'height': 400}},
                                         WEB_UID, KIOSK_UID),
                         '[con_id=9] mark --add tc-dialog-9; [con_id=9] move container to workspace personal; '
                         '[con_id=9] floating enable; [con_id=9] move position center; [con_id=9] focus')

    def test_the_desks_popup_never_takes_a_dialog(self):
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')],
                                                    floating=[view(7, WEB_PID)])
        self.sway.shown = True
        self.assertIsNotNone(self.sway.over_begin((10, 10, 300, 200)))
        self.sway.dialogs[9] = DESK_PID
        self.assertFalse(self.sway.over_claim({'id': 9, 'pid': DESK_PID}, KIOSK_UID))


class StartTop(unittest.TestCase):
    """Live dialog case "small" (29 December 2026): before the Desk's first report of its top row the window service
    assumed 44 screen pixels, so at a display scale of 1.25 or 1.5 a Desk dialog covered part of the row. The start
    height is now TOP_DEFAULT at the browsers' display scale (browser_scale, the helper End uses too); the Desk's report
    still replaces it. The Desk's zoom (Ctrl +) is inside its browser: unknown here until the Desk reports."""

    def setUp(self):
        patcher = mock.patch.object(tcwindow, 'owner_uid', lambda pid, proc='/proc': UIDS.get(pid))
        patcher.start()
        self.addCleanup(patcher.stop)
        noted = mock.patch.object(tcwindow, '_scale_noted', [])
        noted.start()
        self.addCleanup(noted.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.flags = os.path.join(self.tmp.name, 'browser-flags')

    def window(self, flags_text=None):
        if flags_text is not None:
            with open(self.flags, 'w', encoding='utf-8') as handle:
                handle.write(flags_text)
        self.logged = []
        with mock.patch.object(tcwindow, 'BROWSER_FLAGS', self.flags), \
                mock.patch.object(tcwindow, 'log', self.logged.append):
            self.fake = FakeSway()
            sway = tcwindow.Sway(connect=lambda: FakeIPC(self.fake))
        sway.users(WEB_UID, KIOSK_UID)
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')])
        return sway

    def placed_y(self, sway):
        sway.dialogs[9] = DESK_PID
        cmd = sway.place({'id': 9, 'pid': DESK_PID, 'rect': {'width': 600, 'height': 400}}, WEB_UID, KIOSK_UID)
        return int(cmd.split('move position ')[1].split(' px ')[1].split(' px')[0])

    def test_the_start_height_follows_the_display_scale_until_the_desk_reports(self):
        for scale, start in ((1.0, 44), (1.25, 55), (1.5, 66)):
            sway = self.window(f"--kiosk '--force-device-scale-factor={scale}' --no-first-run\n")
            self.assertEqual(sway.top, start, scale)
            self.assertEqual(sway.area()[0], start, scale)              # sway's own scale stays 1
            y = self.placed_y(sway)
            self.assertEqual(y, start + (800 - start - 400) // 2, scale)   # centred below the row, never over it
            self.assertGreaterEqual(y, start, scale)
            self.assertEqual(self.logged, [], scale)
            # the Desk's report replaces it, here a Desk zoomed to 110 per cent
            report = math.ceil(44 * 1.1 * scale)
            sway.show_web(report)
            self.assertEqual(sway.top, report, scale)
            self.assertEqual(sway.area()[0], report, scale)
            self.assertGreaterEqual(self.placed_y(sway), report, scale)

    def test_the_start_height_is_rounded_up_as_the_desk_rounds(self):
        for scale, start in ((1.0, 44), (1.1, 49), (1.15, 51), (1.25, 55), (1.5, 66), (2.0, 88)):
            self.assertEqual(tcwindow.start_top(scale), start, scale)
            self.assertEqual(tcwindow.start_top(scale), math.ceil(round(44 * scale, 3)), scale)

    def test_counter_check_the_old_start_height_fails_these_checks(self):
        # The old code (44 at every scale) against the same checks: at 1.25 and 1.5 the start height and the dialog's
        # place are wrong, so the checks above would fail on it.
        with mock.patch.object(tcwindow, 'start_top', lambda scale: tcwindow.TOP_DEFAULT):
            for scale, row in ((1.25, 55), (1.5, 66)):
                sway = self.window(f"--force-device-scale-factor={scale}\n")
                self.assertEqual(sway.top, tcwindow.TOP_DEFAULT, scale)
                self.assertNotEqual(sway.top, row, scale)
                self.assertNotEqual(self.placed_y(sway), row + (800 - row - 400) // 2, scale)
                sway.top = tcwindow.TOP_DEFAULT
                dialog = dict(view(9, DESK_PID), rect={'x': 340, 'y': 44, 'width': 600, 'height': 400})
                self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')],
                                                            floating=[dialog])
                self.assertLess(dialog['rect']['y'], row, scale)        # over the real row, and left there
                self.assertIsNone(sway.keep_inside(9), scale)

    def test_broken_bytes_in_the_flags_are_1_and_the_window_side_still_starts(self):
        with open(self.flags, 'wb') as handle:
            handle.write(b'--force-device-scale-factor=1.5 \xff\xfe\n')
        sway = self.window()
        self.assertEqual(sway.top, tcwindow.TOP_DEFAULT)
        self.assertEqual(len(self.logged), 1)
        self.assertIn('not UTF-8', self.logged[0])

    def test_a_scale_that_cannot_be_read_is_1_and_said_once(self):
        sway = self.window()                                            # no flags file
        self.assertEqual(sway.top, tcwindow.TOP_DEFAULT)
        self.assertEqual(len(self.logged), 1)
        self.assertIn('1.0 assumed', self.logged[0])
        self.assertEqual(tcwindow.browser_scale(self.flags, log=self.logged.append), 1.0)
        self.assertEqual(len(self.logged), 1)                           # once per program
        for text in ('--force-device-scale-factor=big\n', '--force-device-scale-factor=9\n'):
            with open(self.flags, 'w', encoding='utf-8') as handle:
                handle.write(text)
            self.assertEqual(tcwindow.browser_scale(self.flags), 1.0, text)
        with open(self.flags, 'w', encoding='utf-8') as handle:
            handle.write('--kiosk\n')                                   # no scale set: 1.0, nothing to say
        tcwindow._scale_noted.clear()
        noted = []
        self.assertEqual(tcwindow.browser_scale(self.flags, log=noted.append), 1.0)
        self.assertEqual(noted, [])

    def test_a_zoomed_desk_is_known_only_from_its_report(self):
        # The Desk zoomed (Ctrl +): its row is taller than the start height, and nothing outside its browser can know by
        # how much. A dialog opened before a report stands below the unzoomed row; the report (here with "Web") puts
        # every open dialog below the real one (show_web, keep_inside).
        sway = self.window("--force-device-scale-factor=1.25\n")
        self.assertEqual(sway.top, 55)
        zoomed = math.ceil(44 * 1.25 * 1.5)                             # 83: the row at 150 per cent zoom
        dialog = dict(view(9, DESK_PID), rect={'x': 340, 'y': 55, 'width': 600, 'height': 745})
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[dialog])
        sway.dialogs[9] = DESK_PID
        self.assertIsNone(sway.keep_inside(9))                          # inside the box it knows: left where it is
        sway.show_web(zoomed)
        self.assertIn(f'[con_id=9] resize set width 600 px height {800 - zoomed} px; '
                      f'[con_id=9] move position 340 px {zoomed} px', self.fake.commands())


    def test_the_desks_report_without_a_show_places_its_dialogs(self):
        # POST /web/top (29 December 2026): the zoomed Desk reports its row without showing the Web app; an open
        # dialog goes below the row at once, the Web app stays hidden; clamped; not a whole number: ignored
        sway = self.window("--force-device-scale-factor=1.25\n")
        dialog = dict(view(9, DESK_PID), rect={'x': 340, 'y': 55, 'width': 600, 'height': 745})
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[dialog],
                                                    scratch=[view(7, WEB_PID)])
        sway.dialogs[9] = DESK_PID
        self.assertTrue(sway.set_top(83))
        self.assertEqual((sway.top, sway.area()[0], sway.shown), (83, 83, False))
        self.assertEqual(self.fake.commands(), ['[con_id=9] resize set width 600 px height 717 px; '
                                                '[con_id=9] move position 340 px 83 px'])     # the Web window untouched
        self.assertGreaterEqual(self.placed_y(sway), 83)                # a new dialog below the reported row too
        for given, kept in ((10, tcwindow.TOP_MIN), (5000, tcwindow.TOP_MAX), (83, 83)):
            sway.set_top(given)
            self.assertEqual(sway.top, kept, given)
        for wrong in (44.5, '44', True, None):
            self.assertFalse(sway.set_top(wrong))
            self.assertEqual(sway.top, 83, wrong)

    def test_a_refused_web_window_does_not_stop_the_dialogs(self):
        # review of 2cd722055: the Web window gone in a hide race (its placing refused); the open dialog still goes
        # below the reported row
        sway = self.window("--force-device-scale-factor=1.25\n")
        dialog = dict(view(9, DESK_PID), rect={'x': 340, 'y': 55, 'width': 600, 'height': 745})
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[dialog])
        sway.dialogs[9] = DESK_PID
        sway.shown = True
        with mock.patch.object(sway, '_apply', side_effect=tcwindow.IpcError('no such window')):
            self.assertTrue(sway.set_top(83))
        self.assertEqual(sway.top, 83)
        self.assertIn('[con_id=9] resize set width 600 px height 717 px; [con_id=9] move position 340 px 83 px',
                      self.fake.commands())

    def test_a_later_show_wins_and_the_session_end_goes_back_to_the_start_height(self):
        sway = self.window("--force-device-scale-factor=1.5\n")
        self.assertEqual(sway.top, 66)
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')],
                                                    floating=[view(7, WEB_PID)])
        sway.set_top(99)                                                # the Desk at 150 % zoom
        self.assertEqual(sway.top, 99)
        sway.show_web(80)                                               # a later show with its own number wins
        self.assertEqual((sway.top, sway.area()[0]), (80, 80))
        sway.show_web()                                                 # a show without a number keeps it
        self.assertEqual(sway.top, 80)
        sway.set_top(90)                                                # shown: the Web window moves below it
        self.assertIn('move position 0 90', ' '.join(self.fake.commands()))
        with mock.patch.object(tcwindow, 'BROWSER_FLAGS', self.flags):
            sway.reset_top()                                            # the session ended
            self.assertEqual(sway.top, 66)
            with open(self.flags, 'w', encoding='utf-8') as handle:
                handle.write('--force-device-scale-factor=1.25\n')       # the next settings' scale
            sway.reset_top()
            self.assertEqual(sway.top, 55)


class TabStrip(unittest.TestCase):
    """P257 (owner, 15 December 2026): the Web app's tab strip and one window per open site; only the site in front is
    shown under the strip, the others wait in the scratchpad with their pages."""
    STRIP = f'chrome-{tcwindow.STRIP_APP}__tabs.html-Default'
    TAX, GST = 'chrome-www.tax.example.org__login-Default', 'chrome-sales.example.net__-Default'

    def setUp(self):
        patcher = mock.patch.object(tcwindow, 'owner_uid', lambda pid, proc='/proc': UIDS.get(pid))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.fake = FakeSway()
        self.sway = tcwindow.Sway(connect=lambda: FakeIPC(self.fake))
        self.sway.users(WEB_UID, KIOSK_UID)
        self.sway.later = lambda seconds, call: None
        self.opened = []
        self.sway.on_open = self.opened.append

    def screen(self, **kwargs):
        self.fake.answers[tcwindow.GET_TREE] = tree(**kwargs)

    def event(self, change, cid, app_id='', name=''):
        return {'change': change, 'container': {'id': cid, 'pid': WEB_PID, 'app_id': app_id, 'name': name}}

    def run_events(self, *events):
        self.fake.events = list(events)
        self.fake.stop.clear()
        self.sway.watch(WEB_UID, KIOSK_UID, self.fake.stop, retry_seconds=0)

    def test_the_site_in_front_under_the_strip_and_the_others_kept_hidden(self):
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')],
                    floating=[view(7, WEB_PID, self.STRIP, name='tcweb-tabs - 40 -'), view(8, WEB_PID, self.TAX)],
                    scratch=[view(9, WEB_PID, self.GST)])
        self.sway.shown = True
        self.sway.place({'id': 7, 'pid': WEB_PID, 'app_id': self.STRIP, 'name': 'tcweb-tabs - 40 -'}, WEB_UID, KIOSK_UID)
        self.sway.expect('tax')
        self.sway.place({'id': 8, 'pid': WEB_PID, 'app_id': self.TAX}, WEB_UID, KIOSK_UID)
        self.sway.expect('gst')
        self.sway.place({'id': 9, 'pid': WEB_PID, 'app_id': self.GST}, WEB_UID, KIOSK_UID)
        self.assertEqual((self.sway.strip, self.sway.groups), (7, {8: 'tax', 9: 'gst'}))
        self.assertTrue(self.sway.activate('tax'))
        self.assertFalse(self.sway.activate('nope'))
        self.sway.show_web(44)
        cmds = self.fake.commands()[-1].split('; ')
        # the strip: its row only (40 screen pixels), under the Desk bar
        self.assertIn('[con_id=7] resize set width 1280 px height 40 px', cmds)
        self.assertIn('[con_id=7] move position 0 44', cmds)
        # the site in front under the row; the other site stays in the scratchpad, never closed
        self.assertIn('[con_id=8] resize set width 1280 px height 716 px', cmds)
        self.assertIn('[con_id=8] move position 0 84', cmds)
        self.assertNotIn('[con_id=9] scratchpad show', cmds)
        self.assertFalse([c for c in cmds if 'kill' in c])
        self.assertEqual(cmds[-1], '[con_id=8] focus')
        # the other tab: its window out of the scratchpad, the first one into it
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')],
                    floating=[view(7, WEB_PID, self.STRIP), view(8, WEB_PID, self.TAX)],
                    scratch=[view(9, WEB_PID, self.GST)])
        self.sway.activate('gst')
        cmds = self.fake.commands()[-1].split('; ')
        self.assertIn('[con_id=9] scratchpad show', cmds)
        self.assertIn('[con_id=8] move scratchpad', cmds)
        self.assertEqual(cmds[-1], '[con_id=9] focus')

    def test_the_strips_title_switches_tabs_and_asks_for_sites(self):
        self.sway.shown = True
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[view(7, WEB_PID, self.STRIP)])
        self.run_events(self.event('new', 7, self.STRIP, ''),
                        self.event('title', 7, self.STRIP, 'tcweb-tabs tax 40 tax:1'),
                        self.event('title', 7, self.STRIP, 'tcweb-tabs tax 40 tax:1'),   # the same request: once
                        self.event('new', 8, self.TAX, ''))
        self.assertEqual(self.opened, ['tax'])
        self.assertEqual(self.sway.groups, {8: 'tax'})
        self.assertEqual((self.sway.active, self.sway.strip_px), ('tax', 40))
        # "Sites": the strip fills the area (its tiles), every site hidden, the strip has the keyboard
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[view(7, WEB_PID, self.STRIP), view(8, WEB_PID, self.TAX)])
        self.run_events(self.event('title', 7, self.STRIP, 'tcweb-tabs - 40 tax:1'))
        cmds = self.fake.commands()[-1].split('; ')
        self.assertIn('[con_id=7] resize set width 1280 px height 756 px', cmds)
        self.assertIn('[con_id=8] move scratchpad', cmds)
        self.assertEqual(cmds[-1], '[con_id=7] focus')
        # a window the site opens (its own app id) goes with the site; the site's window closed: forgotten
        self.run_events(self.event('title', 7, self.STRIP, 'tcweb-tabs tax 40 tax:1'), self.event('new', 9, self.TAX))
        self.assertEqual(self.sway.groups, {8: 'tax', 9: 'tax'})
        self.run_events({'change': 'close', 'container': {'id': 8, 'pid': WEB_PID}})
        self.assertEqual(self.sway.groups, {9: 'tax'})
        self.assertEqual(self.opened, ['tax'])

    def test_ctrl_tab_in_a_web_window_asks_for_the_desk_once_per_press(self):
        # 20 December 2026: the strip's sixth word counts Ctrl+Tab presses (keys.js; Alt+Tab until 24 December 2026);
        # a new number is handed on once
        switches = []
        self.sway.on_switch = lambda: switches.append(1)
        self.sway.shown = True
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[view(7, WEB_PID, self.STRIP)])
        self.run_events(self.event('new', 7, self.STRIP, ''),
                        self.event('title', 7, self.STRIP, 'tcweb-tabs - 40 - - -'),
                        self.event('title', 7, self.STRIP, 'tcweb-tabs - 40 - - 1'),
                        self.event('title', 7, self.STRIP, 'tcweb-tabs - 40 - - 1'),   # the same press: once
                        self.event('title', 7, self.STRIP, 'tcweb-tabs - 40 - -'),     # an older strip: nothing
                        self.event('title', 7, self.STRIP, 'tcweb-tabs - 40 - - 2'))
        self.assertEqual(len(switches), 2)
        self.assertRegex('tcweb-tabs tax 40 tax:3 4:L2Rlc2s 12', tcwindow.STRIP_TITLE)
        self.assertNotRegex('tcweb-tabs tax 40 tax:3 4:L2Rlc2s x', tcwindow.STRIP_TITLE)

    def test_a_site_cannot_be_the_strip(self):
        # a site's page may set any title; only the strip's own window (its app id) is believed
        self.sway.shown = True
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')], floating=[view(8, WEB_PID, self.TAX)])
        self.run_events(self.event('new', 8, self.TAX), self.event('title', 8, self.TAX, 'tcweb-tabs gst 40 gst:7'))
        self.assertIsNone(self.sway.strip)
        self.assertEqual(self.opened, [])
        self.assertEqual(self.sway.active, '')
        # without a strip: every Web window under the Desk bar, as before P257
        self.sway.show_web()
        self.assertIn('[con_id=8] resize set width 1280 px height 756 px', self.fake.commands()[-1])

    def test_a_click_on_the_strip_leaves_the_keyboard_with_the_site(self):
        self.sway.shown = True
        self.screen(tiled=[view(5, DESK_PID, 'chrome-desk')],
                    floating=[view(7, WEB_PID, self.STRIP), view(8, WEB_PID, self.TAX)])
        self.sway.place({'id': 7, 'pid': WEB_PID, 'app_id': self.STRIP, 'name': 'tcweb-tabs - 40 -'}, WEB_UID, KIOSK_UID)
        self.sway.expect('tax')
        self.sway.place({'id': 8, 'pid': WEB_PID, 'app_id': self.TAX}, WEB_UID, KIOSK_UID)
        self.run_events(self.event('focus', 7, self.STRIP))
        self.assertEqual(self.fake.commands()[-1], '[con_id=8] focus')
        self.run_events(self.event('focus', 8, self.TAX))           # a site's own focus: nothing to do
        self.assertEqual(self.fake.commands().count('[con_id=8] focus'), 1)

    def test_the_strip_closed_or_the_session_wiped(self):
        self.sway.place({'id': 7, 'pid': WEB_PID, 'app_id': self.STRIP, 'name': 'tcweb-tabs tax 40 -'}, WEB_UID, KIOSK_UID)
        self.sway.expect('gst')
        self.assertEqual((self.sway.strip, self.sway.active), (7, 'gst'))
        self.run_events({'change': 'close', 'container': {'id': 7, 'pid': WEB_PID}})
        self.assertEqual((self.sway.strip, self.sway.active), (None, ''))
        self.sway.reset_tabs()
        self.assertEqual((self.sway.groups, self.sway.pending), ({}, {}))
        self.assertFalse(self.sway.is_open('gst'))

    def test_a_row_height_out_of_range_is_clamped(self):
        self.sway.strip_px = 5000
        self.assertEqual(self.sway.strip_height((44, 1280, 756)), tcwindow.STRIP_MAX)
        self.sway.strip_px = 3
        self.assertEqual(self.sway.strip_height((44, 1280, 756)), tcwindow.STRIP_MIN)
        for bad in ('tcweb-tabs Tax 40 -', 'tcweb-tabs tax 40', 'tcweb-tabs tax 99999 -', 'x tcweb-tabs - 1 -'):
            self.assertIsNone(tcwindow.STRIP_TITLE.match(bad), bad)


class Owner(unittest.TestCase):
    def test_owner_uid_reads_the_process_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / '41').mkdir()
            self.assertEqual(tcwindow.owner_uid(41, tmp), os.stat(Path(tmp) / '41').st_uid)
            self.assertIsNone(tcwindow.owner_uid(999, tmp))
            self.assertIsNone(tcwindow.owner_uid(None, tmp))


@unittest.skipUnless(UNIX, 'needs unix sockets')
class IpcWire(unittest.TestCase):
    def test_a_command_over_the_real_protocol(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'ipc.sock')
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(path)
            server.listen(1)
            got = {}

            def serve():
                conn, _ = server.accept()
                head = conn.recv(14)
                size, kind = struct.unpack('=II', head[6:])
                got['magic'], got['kind'], got['payload'] = head[:6], kind, conn.recv(size).decode()
                body = json.dumps([{'success': True}]).encode()
                conn.sendall(b'i3-ipc' + struct.pack('=II', len(body), kind) + body)
                conn.close()
            worker = threading.Thread(target=serve)
            worker.start()
            tcwindow.Sway(socket_path=path).command('[con_id=7] move scratchpad')
            worker.join(5)
            server.close()
        self.assertEqual(got, {'magic': b'i3-ipc', 'kind': tcwindow.RUN_COMMAND,
                               'payload': '[con_id=7] move scratchpad'})


class FakeCompositor(threading.Thread):
    """A Wayland compositor that knows the registry and the security context, and records what it was sent."""

    def __init__(self, conn, offer=True, refuse=False):
        super().__init__(daemon=True)
        self.conn, self.offer, self.refuse = conn, offer, refuse
        self.requests, self.fds = [], []

    def send(self, obj, opcode, payload=b''):
        self.conn.sendall(tcwayland.message(obj, opcode, payload))

    def run(self):
        buffer = b''
        try:
            while True:
                data, fds, _flags, _addr = socket.recv_fds(self.conn, 4096, 4)
                if not data:
                    return
                self.fds += fds
                buffer += data
                while len(buffer) >= 8:
                    obj, word = struct.unpack_from('=II', buffer)
                    size = word >> 16
                    if len(buffer) < size:
                        break
                    payload, buffer = buffer[8:size], buffer[size:]
                    self.requests.append((obj, word & 0xffff, payload))
                    self.answer(obj, word & 0xffff, payload)
        except OSError:
            return

    def answer(self, obj, opcode, payload):
        if obj == 1 and opcode == 1:                 # get_registry
            registry = struct.unpack('=I', payload)[0]
            self.send(registry, 0, struct.pack('=I', 3) + tcwayland._string('wl_compositor') + struct.pack('=I', 6))
            if self.offer:
                self.send(registry, 0, struct.pack('=I', 9) + tcwayland._string(tcwayland.MANAGER) +
                          struct.pack('=I', 1))
        elif obj == 1 and opcode == 0:               # sync
            callback = struct.unpack('=I', payload)[0]
            if self.refuse and len([r for r in self.requests if r[:2] == (1, 0)]) == 2:
                self.send(1, 0, struct.pack('=II', 5, 3) + tcwayland._string('invalid metadata'))
                return
            self.send(callback, 0, struct.pack('=I', 1))


@unittest.skipUnless(UNIX, 'needs unix sockets and fd passing')
class SecurityContext(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.listen_path = os.path.join(self.tmp.name, 'wayland-web')

    def run_with(self, **kw):
        ours, theirs = socket.socketpair()
        conn = tcwayland.Connection.__new__(tcwayland.Connection)
        conn.sock, conn.buffer, conn.next_id = ours, b'', 2
        ours.settimeout(5)
        compositor = FakeCompositor(theirs, **kw)
        self.addCleanup(self.close_fds, compositor)
        compositor.start()
        try:
            return compositor, tcwayland.create_listener(None, self.listen_path, os.getgid(), '7', connection=conn)
        finally:
            compositor.join(5)
            theirs.close()

    @staticmethod
    def close_fds(compositor):
        for fd in compositor.fds:
            try:
                os.close(fd)
            except OSError:
                pass

    def test_the_socket_is_registered_with_its_context(self):
        compositor, keep = self.run_with()
        ops = [(obj, op) for obj, op, _p in compositor.requests]
        # get_registry, sync, bind, create_listener, engine, app id, instance id, commit, destroy x2, sync
        self.assertEqual(ops, [(1, 1), (1, 0), (2, 0), (4, 1), (5, 1), (5, 2), (5, 3), (5, 4), (5, 0), (4, 0), (1, 0)])
        bind = compositor.requests[2][2]
        self.assertEqual(struct.unpack_from('=I', bind)[0], 9)
        self.assertEqual(tcwayland.parse_string(bind, 4)[0], tcwayland.MANAGER)
        strings = [tcwayland.parse_string(compositor.requests[i][2], 0)[0] for i in (4, 5, 6)]
        self.assertEqual(strings, [tcwayland.ENGINE, tcwayland.APP_ID, '7'])
        listen_fd, close_fd = compositor.fds
        listener = socket.socket(fileno=listen_fd)
        compositor.fds = [close_fd]
        self.assertEqual(listener.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN), 1)
        self.assertEqual(os.stat(self.listen_path).st_mode & 0o777, 0o660)
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(self.listen_path)                     # the Web browser's way in
        client.close()
        listener.close()
        os.close(keep)                                       # the wipe: the compositor sees the hang-up
        self.assertEqual(os.read(close_fd, 1), b'')

    def test_no_security_context_no_socket(self):
        with self.assertRaises(tcwayland.WaylandError):
            self.run_with(offer=False)
        self.assertFalse(os.path.exists(self.listen_path))

    def test_a_refusal_is_an_error(self):
        with self.assertRaises(tcwayland.WaylandError) as caught:
            self.run_with(refuse=True)
        self.assertIn('invalid metadata', str(caught.exception))

    def test_no_compositor(self):
        with self.assertRaises(tcwayland.WaylandError):
            tcwayland.Connection(os.path.join(self.tmp.name, 'nothing'))



class BarsNamed(unittest.TestCase):
    """Every sway command in the image that names a bar names one the sway config defines (review of the join,
    31 December 2026)."""

    COMMAND = re.compile(r"\bbar (\{[A-Za-z_.]+\}|[A-Za-z0-9_-]+) (mode|hidden_state|output|height|position)\b")

    def test_no_command_names_a_bar_the_config_lacks(self):
        defined = set(re.findall(r'^\s*id (\S+)\s*$', CONFIG.read_text(encoding='utf-8'), re.M))
        self.assertIn('onedesk', defined)
        tchost = (RFS / 'usr/local/lib/thinclient/tchost.py').read_text(encoding='utf-8')
        known = {'ONEDESK_BAR': re.search(r"^ONEDESK_BAR = '([^']+)'", tchost, re.M).group(1),
                 'tchost.ONEDESK_BAR': re.search(r"^ONEDESK_BAR = '([^']+)'", tchost, re.M).group(1)}
        named = []
        for path in RFS.rglob('*'):
            if not path.is_file() or path == CONFIG:
                continue
            try:
                text = path.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            for bar, _word in self.COMMAND.findall(text):
                bar = known.get(bar.strip('{}'), bar) if bar.startswith('{') else bar
                named.append((path.relative_to(RFS).as_posix(), bar))
        self.assertTrue(named)                                  # the power, desk and onedesk bars are named
        self.assertEqual([n for n in named if n[1] not in defined], [])
        self.assertNotIn('personal', defined)                   # items 177-177c: End only, no Personal bar


if __name__ == '__main__':
    unittest.main()
