"""The Desk's popups over the thin client's Web window without the screen flipping to the Desk (owner, 28 December 2026:
"whatever we agree here also goes to tc"; "build all of it, with picture B"; the Windows client's interface line 3).

tcwindow (the popup's window floated at its box above the Web window, with the keyboard, and every way it ends),
tcabove (the box, thinclient-web-ctl's side of the layer), thinclient-web-over (the see-through layer that keeps clicks
off the website: its Wayland requests and events, faked at the wire), thinclient-web-ctl's request "over", the consent
host and the consent extension's messages are imported or run for real; only sway, the child process and Chromium are
faked. What needs a real screen is in the thin-client guide (section 7, "A Desk popup over the Web window"). Written
with AI assistance (Claude)."""
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
EXTENSION = RFS / 'usr/share/thinclient/consent-extension'
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ.setdefault('TC_WEB_NEVER', str(ROOT / 'tests/fixtures/thinclient_web_never.json'))
import tcabove  # noqa: E402
import tcsettings  # noqa: E402
import tcwindow  # noqa: E402


def load(name, path):
    os.environ['THINCLIENT_LIB'] = str(LIB)
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


over_prog = load('thinclient_web_over', RFS / 'usr/local/sbin/thinclient-web-over')
ctl_mod = load('thinclient_web_ctl_over', RFS / 'usr/local/sbin/thinclient-web-ctl')
host_mod = load('thinclient_consent_host_over', RFS / 'usr/local/sbin/thinclient-consent-host')


# ---------- sway, faked at its IPC (as tests/test_thinclient_sway.py) ----------

class FakeIPC:
    def __init__(self, sway):
        self.sway = sway

    def request(self, kind, payload=''):
        self.sway.sent.append((kind, payload))
        if kind == tcwindow.RUN_COMMAND:
            ok = not (self.sway.gone and payload.endswith(' kill'))
            return [{'success': ok}] * len(payload.split(';'))
        if kind == tcwindow.SUBSCRIBE:
            return {'success': True}
        return self.sway.answers[kind]

    def wait(self, _seconds):
        if not self.sway.events:
            self.sway.stop.set()
            return False
        return True

    def receive(self):
        return 0x80000003, self.sway.events.pop(0)

    def close(self):
        pass


DESK_PID, WEB_PID = 41, 42
KIOSK_UID, WEB_UID = 1000, 1999
UIDS = {DESK_PID: KIOSK_UID, WEB_PID: WEB_UID}


def view(cid, pid, app_id='', focused=False, fullscreen=0):
    return {'type': 'con', 'id': cid, 'pid': pid, 'app_id': app_id, 'focused': focused, 'fullscreen_mode': fullscreen,
            'name': '', 'nodes': [], 'floating_nodes': []}


def tree(tiled=(), floating=(), scratch=()):
    return {'type': 'root', 'nodes': [
        {'type': 'output', 'name': '__i3', 'nodes': [
            {'type': 'workspace', 'name': tcwindow.SCRATCH, 'nodes': [], 'floating_nodes': list(scratch)}]},
        {'type': 'output', 'name': 'Virtual-1', 'nodes': [
            {'type': 'workspace', 'name': 'desk', 'nodes': list(tiled), 'floating_nodes': list(floating)}]}]}


class FakeSway:
    def __init__(self, width=1280, height=800, scale=1.0):
        self.sent, self.events, self.gone = [], [], False
        self.stop = threading.Event()
        self.answers = {tcwindow.GET_TREE: tree(),
                        tcwindow.GET_WORKSPACES: [{'name': 'desk', 'output': 'Virtual-1',
                                                   'rect': {'x': 0, 'y': 0, 'width': width, 'height': height}}],
                        tcwindow.GET_OUTPUTS: [{'name': 'Virtual-1', 'scale': scale}]}

    def commands(self):
        return [p for k, p in self.sent if k == tcwindow.RUN_COMMAND]


class OverWindow(unittest.TestCase):
    """tcwindow: the Desk's next window floats at the popup's box above the Web window and has the keyboard; the Web
    window is never moved, hidden or focused meanwhile; every way back."""

    def setUp(self):
        patcher = mock.patch.object(tcwindow, 'owner_uid', lambda pid, proc='/proc': UIDS.get(pid))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.make()

    def make(self, **kwargs):
        self.fake = FakeSway(**kwargs)
        self.sway = tcwindow.Sway(connect=lambda: FakeIPC(self.fake))
        self.sway.lock_state = os.path.join(self.tmp.name, 'locked')     # not locked
        self.sway.users(WEB_UID, KIOSK_UID)
        self.sway.log = lambda text: self.logged.append(text)
        self.logged, self.later, self.ended = [], [], []
        self.sway.later = lambda seconds, call: self.later.append((seconds, call))
        self.sway.on_over_end = self.ended.append
        # the Desk (tiled, the whole workspace) and the Web window shown under the Desk bar
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')],
                                                    floating=[view(7, WEB_PID, focused=True)])
        self.sway.shown = True

    def new_popup(self, cid=9, fullscreen=0):
        con = {'id': cid, 'pid': DESK_PID, 'app_id': 'chrome-desk', 'fullscreen_mode': fullscreen}
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID, 'chrome-desk')],
                                                    floating=[view(7, WEB_PID), view(cid, DESK_PID, 'chrome-desk')])
        return con

    def test_the_popups_window_floats_at_its_box_with_the_keyboard(self):
        self.assertEqual(self.sway.over_begin((400, 120, 480, 300)), (400, 120, 480, 300))
        self.assertEqual(self.fake.commands(), [], 'nothing changes on the screen before the window comes')
        self.assertEqual([s for s, _ in self.later], [tcwindow.OVER_WAIT_SECONDS])
        con = self.new_popup()
        self.assertTrue(self.sway.over_claim(con, KIOSK_UID))
        cmd = self.sway.place(con, WEB_UID, KIOSK_UID)
        self.assertEqual(cmd, '[con_id=9] move container to workspace desk; [con_id=9] floating enable; '
                              '[con_id=9] resize set width 480 px height 300 px; [con_id=9] move position 400 120; '
                              '[con_id=9] focus')
        self.assertNotIn('fullscreen enable', cmd)
        self.assertNotIn('con_id=7', ' '.join(self.fake.commands()), 'the Web window stays where it is')
        self.assertTrue(self.sway.is_over_window(9))
        # its full screen is refused and it is placed again at its box
        again = self.sway.refuse_fullscreen(dict(con, fullscreen_mode=1), WEB_UID, KIOSK_UID)
        self.assertTrue(again.startswith('[con_id=9] move container to workspace desk; [con_id=9] fullscreen disable'))
        self.assertIsNone(self.sway.refuse_fullscreen(dict(con, fullscreen_mode=0), WEB_UID, KIOSK_UID))
        # never "placed again" as a window tiled beside the Desk
        self.assertEqual(self.sway.keep_desk_alone(WEB_UID, KIOSK_UID), [])

    def test_the_box_is_turned_into_sways_pixels_and_kept_on_the_screen(self):
        self.make(width=640, height=400, scale=2.0)
        self.assertEqual(self.sway.over_begin((801, 301, 961, 600)), (159, 100, 481, 300))   # moved up to stay inside 640 by 400
        self.assertEqual(self.sway.over_begin((-50, -50, 100, 100)), (0, 0, 50, 50))
        self.assertIsNone(self.sway.over_begin((0, 0, 30, 30)), 'smaller than OVER_MIN: not shown over the Web window')

    def test_only_the_first_new_kiosk_window_within_the_wait(self):
        self.sway.over_begin((10, 60, 300, 200))
        self.assertFalse(self.sway.over_claim({'id': 5, 'pid': DESK_PID}, KIOSK_UID), 'never the Desk itself')
        self.assertFalse(self.sway.over_claim({'id': 8, 'pid': WEB_PID}, KIOSK_UID), 'never a Web window')
        self.assertTrue(self.sway.over_claim(self.new_popup(9), KIOSK_UID))
        self.assertFalse(self.sway.over_claim(self.new_popup(10), KIOSK_UID), 'a second window is an ordinary one')
        self.assertTrue(self.sway.place(self.new_popup(10), WEB_UID, KIOSK_UID).endswith('fullscreen enable'))

    def test_no_window_within_the_wait_ends_it(self):
        self.sway.over_begin((10, 60, 300, 200))
        self.later[0][1]()
        self.assertEqual(self.ended, ['no window'])
        self.assertIsNone(self.sway.over)
        self.assertFalse(self.sway.over_claim(self.new_popup(), KIOSK_UID))
        # a wait of an earlier ask does not end a later one
        self.sway.over_begin((10, 60, 300, 200))
        self.sway.over_begin((10, 60, 300, 200))
        self.ended.clear()
        self.later[1][1]()
        self.assertEqual(self.ended, [])
        self.assertIsNotNone(self.sway.over)

    def test_its_window_closing_ends_it_and_the_site_gets_the_keyboard_back(self):
        self.sway.over_begin((10, 60, 300, 200))
        self.sway.over_claim(self.new_popup(), KIOSK_UID)
        self.fake.gone = True                       # the Desk closed it itself
        self.assertEqual(self.sway.over_event('close', {'id': 9}), 'closed')
        self.assertEqual(self.ended, ['closed'])
        self.assertIn('[con_id=7] focus', self.fake.commands()[-1])
        self.assertIn('over: the popup over the Web window ended (closed)', self.logged)

    def test_another_window_taking_the_keyboard_ends_it_without_taking_the_keyboard_back(self):
        self.sway.over_begin((10, 60, 300, 200))
        self.sway.over_claim(self.new_popup(), KIOSK_UID)
        self.assertIsNone(self.sway.over_event('focus', {'id': 9}), 'its own focus changes nothing')
        before = len(self.fake.commands())
        self.assertEqual(self.sway.over_event('focus', {'id': 5}), 'focus')      # the Desk bar clicked, the lock
        self.assertEqual(self.ended, ['focus'])
        self.assertEqual(self.fake.commands()[before:], ['[con_id=9] kill'])      # closed; the Desk keeps the keyboard

    def test_the_desks_off_and_the_web_window_hidden(self):
        self.sway.over_begin((10, 60, 300, 200))
        self.sway.over_claim(self.new_popup(), KIOSK_UID)
        self.assertTrue(self.sway.over_end('asked'))
        self.assertIn('[con_id=9] kill', self.fake.commands())
        self.assertFalse(self.sway.over_end('asked'), 'once')
        self.sway.over_begin((10, 60, 300, 200))
        self.sway.over_claim(self.new_popup(), KIOSK_UID)
        self.sway.show_desk()
        self.assertEqual(self.ended, ['asked', 'desk'])
        self.assertTrue(any(c.endswith('[con_id=9] kill') for c in self.fake.commands()))

    def test_not_now_without_a_web_window_on_the_screen_or_while_locked(self):
        self.sway.shown = False
        self.assertIsNone(self.sway.over_begin((10, 60, 300, 200)))
        self.sway.shown = True
        self.fake.answers[tcwindow.GET_TREE] = tree(tiled=[view(5, DESK_PID)], scratch=[view(7, WEB_PID)])
        self.assertIsNone(self.sway.over_begin((10, 60, 300, 200)))
        self.make()
        Path(self.sway.lock_state).write_text('0')
        self.assertIsNone(self.sway.over_begin((10, 60, 300, 200)))
        self.assertIsNone(tcwindow.Compositor().over_begin((10, 60, 300, 200)), 'cage: never')

    def test_the_watch_claims_places_settles_and_follows_it(self):
        self.sway.over_begin((10, 60, 300, 200))
        self.new_popup()
        self.fake.events = [{'change': 'new', 'container': {'id': 9, 'pid': DESK_PID, 'app_id': 'chrome-desk'}},
                            {'change': 'focus', 'container': {'id': 9, 'pid': DESK_PID}},
                            {'change': 'close', 'container': {'id': 9, 'pid': DESK_PID}}]
        with redirect_stdout(io.StringIO()):
            self.sway.watch(WEB_UID, KIOSK_UID, self.fake.stop, retry_seconds=0)
        self.assertTrue(any(c.endswith('[con_id=9] move position 10 60; [con_id=9] focus')
                            for c in self.fake.commands()))
        self.assertIn(tcwindow.REPLACE_SECONDS, [s for s, _ in self.later], 'placed once more, after Chromium')
        self.assertEqual(self.ended, ['closed'])

    def test_a_window_found_at_a_reconnect_is_never_taken(self):
        self.sway.over_begin((10, 60, 300, 200))
        self.new_popup()
        with redirect_stdout(io.StringIO()):
            self.sway.sweep(WEB_UID, KIOSK_UID)
        self.assertFalse(self.sway.is_over_window(9))


# ---------- thinclient-web-ctl's side of the layer ----------

class FakeProc:
    def __init__(self, answer=True):
        self.lines, self.returncode, self.answer, self.catcher = [], None, answer, None
        self.stdout = None
        outer = self

        class In:
            def write(self, text):
                outer.lines.append(json.loads(text))
                msg = outer.lines[-1]
                if msg.get('show') and outer.answer and outer.catcher:
                    outer.catcher.shown = msg['serial']   # as the reader thread would on "shown N"

            def flush(self):
                pass

            def close(self):
                pass
        self.stdin = In()

    def poll(self):
        return self.returncode

    def terminate(self):
        self.returncode = -15

    def wait(self):
        return self.returncode


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class CatcherSide(unittest.TestCase):
    def setUp(self):
        self.procs, self.outside = [], []
        self.clock = Clock()

        def spawn():
            proc = FakeProc(self.answer)
            proc.catcher = self.catcher
            self.procs.append(proc)
            return proc
        self.answer = True
        self.catcher = tcabove.Catcher(spawn, on_outside=lambda: self.outside.append(1), clock=self.clock,
                                       ready_seconds=0.05)
        self.out = io.StringIO()
        self.enterContext(redirect_stdout(self.out))

    def test_the_box_check(self):
        self.assertEqual(tcabove.clean_box([1, 2, 3, 4]), (1, 2, 3, 4))
        for bad in (None, [1, 2, 3], [1, 2, 0, 4], [1, 2, 3, -1], [1.5, 2, 3, 4], [True, 2, 3, 4], '1,2,3,4',
                    [1, 2, 3, tcabove.BOX_MAX + 1], [-tcabove.BOX_MAX - 1, 2, 3, 4]):
            self.assertIsNone(tcabove.clean_box(bad), bad)

    def test_shown_with_a_hole_at_the_box_relative_to_the_layer(self):
        self.catcher.start()
        self.assertEqual(len(self.procs), 1, 'started ahead')
        self.assertTrue(self.catcher.show(52, (400, 120, 480, 300)))
        self.assertEqual(self.procs[0].lines[-1], {'serial': 1, 'top': 52, 'hole': [400, 68, 480, 300], 'show': True})
        self.catcher.hide()
        self.assertEqual(self.procs[0].lines[-1], {'serial': 2, 'show': False})
        self.assertEqual(len(self.procs), 1)

    def test_not_on_the_screen_in_time_is_no(self):
        self.answer = False
        self.clock.now = 1000.0
        self.assertFalse(self.catcher.show(52, (0, 60, 100, 100)))
        self.assertEqual(self.procs[0].lines[-1], {'serial': 1, 'show': False}, 'taken away again')

    def test_lines_from_the_program(self):
        self.catcher.take('outside\n')
        self.assertEqual(self.outside, [1])
        self.catcher.take('shown x')
        self.catcher.take('')
        self.catcher.take('something else')
        self.assertIsNone(self.catcher.shown)

    def test_no_program_no_popup_and_no_restart_loop(self):
        catcher = tcabove.Catcher(None)
        self.assertFalse(catcher.show(52, (0, 60, 100, 100)))
        self.catcher.start()
        self.procs[0].returncode = 1           # it ended
        self.assertFalse(self.catcher.show(52, (0, 60, 100, 100)), 'not again within RESPAWN_SECONDS')
        self.clock.now += tcabove.RESPAWN_SECONDS
        self.assertTrue(self.catcher.show(52, (0, 60, 100, 100)))
        self.assertEqual(len(self.procs), 2)


# ---------- thinclient-web-over: the layer, faked at the wire ----------

def decode(data):
    out = []
    while data:
        obj, word = struct.unpack_from('=II', data)
        size = word >> 16
        out.append((obj, word & 0xffff, data[8:size]))
        data = data[size:]
    return out


class FakeWire:
    def __init__(self):
        self.sent, self.fds, self.next_id = [], [], 2

    def new_id(self):
        oid = self.next_id
        self.next_id += 1
        return oid

    def send(self, data, fds=()):
        self.sent += decode(data)
        self.fds += list(fds)

    def requests(self, obj=None):
        return [(o, op, p) for o, op, p in self.sent if obj is None or o == obj]


class Memory(bytearray):
    def close(self):
        pass


def global_event(registry, name, interface, version):
    return registry, 0, struct.pack('=I', name) + over_prog._string(interface) + struct.pack('=I', version)


class Layer(unittest.TestCase):
    def setUp(self, cursor=True):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wire = FakeWire()
        self.files = []

        def make_file(size):
            fd = os.open(os.path.join(self.tmp.name, f'f{len(self.files)}'), os.O_RDWR | os.O_CREAT)
            mem = Memory(size)
            self.files.append(mem)
            return fd, mem
        self.c = over_prog.Catcher(self.wire, make_file)
        self.c.start()
        offered = [('wl_compositor', 6), ('wl_shm', 2), ('zwlr_layer_shell_v1', 4), ('wl_output', 4), ('wl_seat', 9),
                   ('wp_security_context_manager_v1', 1), ('zwlr_screencopy_manager_v1', 3)]
        if cursor:
            offered.append(('wp_cursor_shape_manager_v1', 1))
        for i, (iface, version) in enumerate(offered):
            self.c.event(*global_event(self.c.registry, i + 1, iface, version))
        self.assertEqual(self.c.event(self.c.pending_sync, 0, b''), 'synced')
        self.assertTrue(self.c.ready())
        self.c.event(self.c.seat, 0, struct.pack('=I', 1 | 2 | 4))          # pointer, keyboard, touch

    def put_up(self, serial=1, top=52, hole=(400, 68, 480, 300), size=(1280, 748)):
        self.c.show(serial, top, hole)
        self.assertIsNone(self.c.event(self.c.layer, 0, struct.pack('=III', 3, *size)))   # configure
        callback = [p for o, op, p in self.wire.requests(1) if op == 0][-1]
        return self.c.event(struct.unpack('=I', callback)[0], 0, b'')

    def test_a_see_through_layer_over_the_web_window_with_a_hole_at_the_popup(self):
        self.assertEqual(self.put_up(), 'shown 1')
        reqs = self.wire.requests()
        get = [p for o, op, p in reqs if o == self.c.shell and op == 0][0]
        self.assertEqual(struct.unpack_from('=IIII', get), (self.c.layer, self.c.surface, 0, over_prog.TOP_LAYER))
        self.assertIn(b'thinclient-over', get)
        mine = {op: p for o, op, p in reqs if o == self.c.layer}
        self.assertEqual(struct.unpack('=I', mine[1])[0], 15)
        self.assertEqual(struct.unpack('=iiii', mine[3]), (52, 0, 0, 0))          # under the Desk bar
        self.assertEqual(struct.unpack('=I', mine[4])[0], 0)                       # never the keyboard
        region = [struct.unpack('=I', p)[0] for o, op, p in reqs if o == self.c.compositor and op == 1][-1]
        ops = [(op, struct.unpack('=iiii', p) if len(p) == 16 else p) for o, op, p in reqs if o == region]
        self.assertEqual(ops, [(1, (0, 0, 0x7fffffff, 0x7fffffff)), (2, (400, 68, 480, 300)), (0, b'')])
        self.assertIn((self.c.surface, 5, struct.pack('=I', region)), reqs)        # set_input_region
        self.assertNotIn(4, [op for o, op, _p in reqs if o == self.c.surface])     # no opaque region
        self.assertEqual(self.files[0], bytes(1280 * 748 * 4), 'every pixel see-through')
        binds = b''.join(p for o, op, p in reqs if o == self.c.registry and op == 0)
        for never in (b'wp_security_context', b'zwlr_screencopy', b'xdg_wm_base'):
            self.assertNotIn(never, binds, 'no picture of the screen is ever taken, no window of its own')

    def test_a_click_or_touch_on_it_is_outside_the_popup(self):
        self.put_up()
        pointer, touch, surface = self.c.pointer, self.c.touch, self.c.surface
        press = struct.pack('=IIII', 5, 0, 0x110, 1)
        self.assertIsNone(self.c.event(pointer, 3, press), 'the pointer is not over it')
        self.c.event(pointer, 0, struct.pack('=IIii', 4, surface, 0, 0))           # enter
        cursor = [p for o, op, p in self.wire.requests(self.c.cursor) if op == 1]
        self.assertEqual(struct.unpack('=II', cursor[-1]), (4, over_prog.CURSOR_DEFAULT), 'the ordinary arrow')
        self.assertIsNone(self.c.event(pointer, 3, struct.pack('=IIII', 5, 0, 0x110, 0)), 'a release is nothing')
        self.assertEqual(self.c.event(pointer, 3, press), 'outside')
        self.c.event(pointer, 1, struct.pack('=II', 6, surface))                    # leave (into the hole)
        self.assertIsNone(self.c.event(pointer, 3, press))
        self.assertEqual(self.c.event(touch, 0, struct.pack('=IIIiii', 7, 0, surface, 0, 0, 0)), 'outside')
        self.assertIsNone(self.c.event(touch, 0, struct.pack('=IIIiii', 7, 0, surface + 50, 0, 0, 0)))

    def test_a_new_hole_on_the_same_layer_and_taken_away(self):
        self.put_up()
        self.c.show(2, 52, (10, 10, 100, 100))
        callback = [p for o, op, p in self.wire.requests(1) if op == 0][-1]
        self.assertEqual(self.c.event(struct.unpack('=I', callback)[0], 0, b''), 'shown 2')
        program = over_prog.Program(self.c)
        program.take(json.dumps({'serial': 3, 'show': False}))
        self.assertFalse(self.c.mapped())
        self.put_up(4)
        for bad in ('not json', '{"serial": 5, "top": 52, "hole": [1, 2, 3], "show": true}', '[]',
                    '{"serial": "5", "top": 52, "hole": [1, 2, 3, 4], "show": true}'):
            self.put_up(9)
            program.take(bad)
            self.assertFalse(self.c.mapped(), bad)

    def test_a_late_round_trip_of_an_earlier_line_is_not_reported(self):
        self.c.show(1, 52, (1, 1, 50, 50))
        self.c.event(self.c.layer, 0, struct.pack('=III', 3, 100, 100))
        first = struct.unpack('=I', [p for o, op, p in self.wire.requests(1) if op == 0][-1])[0]
        self.c.show(2, 52, (1, 1, 60, 60))
        self.assertIsNone(self.c.event(first, 0, b''))

    def test_no_seat_or_no_layer_shell_puts_up_nothing(self):
        for missing in ('wl_seat', 'zwlr_layer_shell_v1'):
            c = over_prog.Catcher(FakeWire())
            c.start()
            for i, iface in enumerate(('wl_compositor', 'wl_shm', 'zwlr_layer_shell_v1', 'wl_seat')):
                if iface != missing:
                    c.event(*global_event(c.registry, i + 1, iface, 1))
            with redirect_stderr(io.StringIO()):
                self.assertFalse(c.ready(), missing)

    def test_without_cursor_shapes_it_still_works(self):
        self.setUp(cursor=False)
        self.put_up()
        self.assertIsNone(self.c.cursor)
        self.c.event(self.c.pointer, 0, struct.pack('=IIii', 4, self.c.surface, 0, 0))
        self.assertEqual(self.c.event(self.c.pointer, 3, struct.pack('=IIII', 5, 0, 0x110, 1)), 'outside')

    def test_it_uses_the_marks_connection(self):
        mark = load('thinclient_web_mark_over_check', RFS / 'usr/local/sbin/thinclient-web-mark')
        self.assertEqual(over_prog.Wire.__name__, mark.Wire.__name__)
        self.assertEqual(over_prog.Wire.__module__, 'thinclient_web_mark_for_over')


# ---------- thinclient-web-ctl's request "over" ----------

class User:
    def __init__(self, uid):
        self.pw_uid, self.pw_gid, self.pw_dir = uid, 0, '/home/kiosk'


class FakeSystem:
    def __init__(self, uid):
        self.web, self.kiosk = User(uid), User(uid + 1)
        self.active, self.overs = False, []

    def mount_tmpfs(self, path, *_a, **_k):
        os.makedirs(path, exist_ok=True)
        return True

    def umount(self, path):
        pass

    def start_unit(self):
        self.active = True
        return True

    def stop_unit(self):
        self.active = False

    def unit_active(self):
        return self.active

    def kill_web_user(self):
        pass

    def firewall(self, ports):
        return True

    def open_url(self, url):
        return True

    def spawn_over(self):
        proc = FakeProc(True)
        self.overs.append(proc)
        return proc


class FakeWindow(tcwindow.Compositor):
    name, supports_web = 'fake', True

    def __init__(self):
        self.front, self.begun, self.ends, self.over = 'desk', [], [], None

    def show_desk(self):
        self.front = 'desk'
        self.over_end('desk', refocus=False)

    def show_web(self, top=None):
        self.front = 'web'

    def web_shown(self):
        return self.front == 'web'

    def area(self):
        return (52, 1280, 748)

    def sandbox_socket(self, path, gid):
        read_end, write_end = os.pipe()
        os.close(read_end)
        return write_end

    def over_begin(self, box):
        self.begun.append(box)
        if self.front != 'web':
            return None
        self.over = box
        return box

    def over_end(self, reason='asked', refocus=True):
        was, self.over = self.over, None
        if was is None:
            return False
        self.ends.append(reason)
        if self.on_over_end:
            self.on_over_end(reason)
        return True


class WebCtlOver(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        settings_path = base / 'web.json'
        sites = [{'id': 'tax', 'name': 'Tax', 'url': 'https://www.tax.example.org/', 'hosts': ['tax.example.org']}]
        settings_path.write_text(json.dumps(tcsettings.web_settings(tcsettings.check(
            {'desk_url': 'https://desk.example.com/', 'web': {'sites': sites}}))))
        owner, group = os.stat(self.tmp.name).st_uid, os.stat(self.tmp.name).st_gid
        self.system, self.window = FakeSystem(owner), FakeWindow()
        self.out = io.StringIO()
        self.enterContext(redirect_stdout(self.out))
        self.ctl = ctl_mod.Ctl(self.system, self.window, session=str(base / 'session'),
                               settings_path=str(settings_path), web_uid=owner, web_gid=group)
        self.ctl.over_layer.ready_seconds = 0.05
        self.ctl.over_layer.spawn = self.spawn
        # A kiosk start writes the Desk's new token: in the test's folder, never /run/thinclient (no right there on CI).
        tcweb = host_mod.tcweb
        old_token = tcweb.TOKEN
        tcweb.TOKEN = str(base / 'web-token')
        self.addCleanup(setattr, tcweb, 'TOKEN', old_token)
        self.locked = False
        self.ctl.mark_locked = lambda: self.locked

    def spawn(self):
        proc = self.system.spawn_over()
        proc.catcher = self.ctl.over_layer
        return proc

    def kiosk(self, args):
        return self.ctl.dispatch(self.system.kiosk.pw_uid, {'verb': 'over', 'args': args}, None)[0]

    def test_not_now_without_the_web_window_in_front_or_while_locked(self):
        self.assertEqual(self.kiosk({'on': True, 'box': [400, 120, 480, 300]}), {'over': False})
        self.ctl.show()
        self.locked = True
        self.assertEqual(self.kiosk({'on': True, 'box': [400, 120, 480, 300]}), {'over': False})
        self.assertEqual(self.window.begun, [], 'the window side is not even asked')

    def test_over_and_back(self):
        self.ctl.show()
        self.assertEqual(len(self.system.overs), 1, 'the layer started ahead with the Web window')
        self.assertEqual(self.kiosk({'on': True, 'box': [400, 120, 480, 300]}), {'over': True})
        self.assertEqual(self.window.begun, [(400, 120, 480, 300)])
        layer = self.system.overs[0]
        self.assertEqual(layer.lines[-1], {'serial': 1, 'top': 52, 'hole': [400, 68, 480, 300], 'show': True})
        self.assertEqual(self.window.front, 'web', 'no flip')
        self.assertEqual(self.kiosk({'on': False}), {'over': False})
        self.assertEqual(self.window.ends, ['asked'])
        self.assertEqual(layer.lines[-1], {'serial': 2, 'show': False}, 'the layer goes with it')

    def test_a_click_outside_ends_it(self):
        self.ctl.show()
        self.kiosk({'on': True, 'box': [400, 120, 480, 300]})
        self.ctl.over_layer.take('outside')
        self.assertEqual(self.window.ends, ['outside'])
        self.assertFalse(self.system.overs[0].lines[-1]['show'])

    def test_no_layer_is_not_now_and_nothing_stays(self):
        self.ctl.over_layer.spawn = None
        self.ctl.show()
        self.assertEqual(self.kiosk({'on': True, 'box': [400, 120, 480, 300]}), {'over': False})
        self.assertEqual(self.window.ends, ['no layer'])

    def test_the_web_window_hidden_or_wiped_ends_it(self):
        self.ctl.show()
        self.kiosk({'on': True, 'box': [400, 120, 480, 300]})
        self.ctl.dispatch(self.system.kiosk.pw_uid, {'verb': 'desk', 'args': {}}, None)
        self.assertEqual(self.window.ends, ['desk'])
        self.ctl.show()
        self.kiosk({'on': True, 'box': [400, 120, 480, 300]})
        self.window.front = 'desk'                  # hidden some other way: the next tick ends it
        self.ctl.tick()
        self.assertEqual(self.window.ends, ['desk', 'no web window'])
        self.ctl.show()
        self.kiosk({'on': True, 'box': [400, 120, 480, 300]})
        self.ctl.wipe(show_desk=False)
        self.assertEqual(self.window.ends[-1], 'wipe')
        self.assertEqual(self.system.overs[0].returncode, -15, 'the layer program ends with the Web browser')

    def test_ctrl_backtick_leaves_the_web_window_when_the_desk_does_popups_over_it(self):
        told = []
        self.ctl.keys.tell = told.append
        self.ctl.show()
        self.assertTrue(self.ctl.switch_to_desk())
        self.assertEqual((self.window.front, told, self.ctl.switched), ('desk', ['app-next'], 1), 'an older Desk: as before')
        self.ctl.show()
        self.ctl.dispatch(self.system.kiosk.pw_uid, {'verb': 'desk-over', 'args': {'on': True}}, None)
        self.assertTrue(self.ctl.switch_to_desk())
        self.assertEqual((self.window.front, told, self.ctl.switched), ('web', ['app-next'] * 2, 1), 'the Desk decides')
        self.ctl.dispatch(0, {'verb': 'kiosk-start', 'args': {}}, None)
        self.assertFalse(self.ctl.desk_over, 'a new Desk page says it again')
        self.ctl.dispatch(self.system.kiosk.pw_uid, {'verb': 'desk-over', 'args': {'on': 'yes'}}, None)
        self.assertFalse(self.ctl.desk_over)

    def test_a_wrong_request_is_refused(self):
        self.ctl.show()
        for args in ({'on': 'yes'}, {'on': True}, {'on': True, 'box': [1, 2, 3]}, {'on': True, 'box': [0, 0, 0, 9]}):
            with self.assertRaises(ctl_mod.CtlError):
                self.kiosk(args)


# ---------- the consent host, the policy, the image ----------

class Host(unittest.TestCase):
    def test_the_capability_is_announced(self):
        self.assertIn('over-1228', host_mod.CAN)
        self.assertEqual(tcabove.CAPABILITY, 'over-1228')
        self.assertIn('over-1228', host_mod.tc_info(line='20261228-0000000', medium='stick')['can'])

    def test_over_is_passed_on_and_answered(self):
        calls = []

        def call(verb, args):
            calls.append((verb, args))
            return {'over': True}
        self.assertEqual(host_mod.over_answer({'type': 'over', 'on': True, 'box': [1, 2, 300, 200]}, call),
                         {'type': 'over', 'ok': True})
        self.assertEqual(host_mod.over_answer({'type': 'over', 'on': False, 'box': 'x'}, call),
                         {'type': 'over', 'ok': True})
        self.assertEqual(calls, [('over', {'on': True, 'box': [1, 2, 300, 200]}), ('over', {'on': False})])
        not_now = {'type': 'over', 'ok': False, 'code': 'not_now'}
        self.assertEqual(host_mod.over_answer({'on': True, 'box': [1, 2, 300, 200]}, lambda v, a: {'over': False}),
                         not_now)
        for bad in ({'on': True, 'box': [1, 2, 3]}, {'on': 'yes'}, {}):
            self.assertEqual(host_mod.over_answer(bad, call), not_now)

        def down(verb, args):
            raise host_mod.tcweb.CtlError('not-running', 'no service', 503)
        self.assertEqual(host_mod.over_answer({'on': True, 'box': [1, 2, 300, 200]}, down), not_now)


    def test_the_desks_hello_goes_on(self):
        calls = []
        self.assertTrue(host_mod.desk_over({'type': 'desk-over', 'on': True}, lambda v, a: calls.append((v, a))))
        self.assertFalse(host_mod.desk_over({'type': 'desk-over', 'on': 1}, lambda v, a: calls.append((v, a))))
        self.assertEqual(calls, [('desk-over', {'on': True, 'keys': False})])


class Policy(unittest.TestCase):
    def test_the_desk_may_open_its_popups_window_only_with_the_web_app(self):
        sites = [{'id': 'tax', 'name': 'Tax', 'url': 'https://www.tax.example.org/', 'hosts': ['tax.example.org']}]
        s = tcsettings.check({'desk_url': 'https://desk.example.com/app/home', 'web': {'sites': sites}})
        self.assertEqual(tcsettings.chromium_policy(s)['PopupsAllowedForUrls'], ['https://desk.example.com'])
        self.assertNotIn('DefaultPopupsSetting', tcsettings.chromium_policy(s), 'every other page keeps the blocker')
        s = tcsettings.check({'desk_url': 'https://desk.example.com/app/home'})
        self.assertNotIn('PopupsAllowedForUrls', tcsettings.chromium_policy(s))


class Image(unittest.TestCase):
    def test_the_program_is_executable_in_the_image(self):
        self.assertIn('chmod 755 "$root/usr/local/sbin/thinclient-web-over"',
                      (MODULE / 'customize.sh').read_text(encoding='utf-8'))
        text = (RFS / 'usr/local/sbin/thinclient-web-over').read_text(encoding='utf-8')
        self.assertTrue(text.startswith('#!/usr/bin/python3\n'))

    def test_no_text_a_person_reads(self):
        # the layer draws nothing and the extension's part only passes messages: no new words on the screen
        content = (EXTENSION / 'content.js').read_text(encoding='utf-8')
        block = content[content.index("d.type !== 'thinclient-over-ask'") - 200:]
        block = block[:block.index('\n});\n')]
        self.assertNotIn('textContent', block)
        self.assertNotIn('innerHTML', block)


# ---------- the consent extension's messages ----------

def node(harness, *args):
    out = subprocess.run(['node', '-e', harness, *args], capture_output=True, text=True, check=True, timeout=30)
    return json.loads(out.stdout.strip().splitlines()[-1])


# content.js's "over" bridge (its own block, cut from the real file) with a fake window and chrome API: the page posts
# asks; reports what went to the background and what the page got back.
CONTENT_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson] = process.argv.slice(1);
const steps = JSON.parse(stepsJson);
const sent = [], posted = [];
let listener = null;
const window = {devicePixelRatio: 1.5, addEventListener: (k, f) => { if (k === 'message') listener = f; },
                postMessage: (m, o) => posted.push([m, o])};
const chrome = {runtime: {lastError: undefined, sendMessage: (m, cb) => { sent.push(m); cb(REPLY); }}};
let REPLY = {ok: true};
const ctx = {window, chrome, location: {origin: 'https://desk.example.com'}, Number, Math};
vm.runInNewContext(fs.readFileSync(script, 'utf-8'), ctx);
const ask = (d, source = window) => listener({source, data: d});
for (const s of steps) vm.runInNewContext(s, {ask, window, setReply: (r) => { REPLY = r; }});
console.log(JSON.stringify({sent, posted}));
"""


def over_block():
    text = (EXTENSION / 'content.js').read_text(encoding='utf-8')
    start = text.index('// 28 December 2026 (the Windows client\'s interface line 3')
    end = text.index('\n});\n', start) + 5
    return text[start:end]


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class ContentBridge(unittest.TestCase):
    def run_steps(self, *steps):
        with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8') as f:
            f.write(over_block())
        self.addCleanup(os.unlink, f.name)
        return node(CONTENT_HARNESS, f.name, json.dumps(list(steps)))

    def test_the_box_goes_on_in_screen_pixels_and_the_answer_comes_back(self):
        out = self.run_steps("ask({type: 'thinclient-over-ask', id: 'a1', on: true, box: {x: 100, y: 40.2, width: 320, height: 200}})",
                             "setReply({ok: false, code: 'not_now'})",
                             "ask({type: 'thinclient-over-ask', id: 'a2', on: true, box: {x: 1, y: 1, width: 10, height: 10}})",
                             "setReply({ok: true})",
                             "ask({type: 'thinclient-over-ask', id: 'a3', on: false})")
        self.assertEqual(out['sent'], [{'type': 'over', 'on': True, 'box': [150, 60, 480, 300]},
                                       {'type': 'over', 'on': True, 'box': [2, 2, 15, 15]},
                                       {'type': 'over', 'on': False}])
        origin = 'https://desk.example.com'
        self.assertEqual(out['posted'], [[{'type': 'thinclient-over', 'id': 'a1', 'ok': True}, origin],
                                         [{'type': 'thinclient-over', 'id': 'a2', 'ok': False, 'code': 'not_now'}, origin],
                                         [{'type': 'thinclient-over', 'id': 'a3', 'ok': True}, origin]])

    def test_wrong_asks(self):
        out = self.run_steps("ask({type: 'thinclient-over-ask', id: 'a1', on: true, box: {x: 1, y: 1, width: 0, height: 9}})",
                             "ask({type: 'thinclient-over-ask', id: 'a2', on: true})",
                             "ask({type: 'thinclient-over-ask', id: 'a3', on: 'yes'})",
                             "ask({type: 'thinclient-over-ask', on: true, box: {x: 1, y: 1, width: 9, height: 9}})",
                             "ask({type: 'thinclient-over-ask', id: 'a4', on: false}, {})",
                             "setReply(null)",
                             "ask({type: 'thinclient-over-ask', id: 'a5', on: false})")
        self.assertEqual(out['sent'], [{'type': 'over', 'on': False}], 'only the last one reached the background')
        self.assertEqual([p[0]['id'] for p in out['posted']], ['a1', 'a2'], 'a bad box is not now; no answer elsewhere')
        self.assertTrue(all(p[0]['ok'] is False for p in out['posted']))


# background.js with a fake chrome API (as tests/test_thinclient_get_help_extension.py), with the pages' answers kept.
BACKGROUND_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [script, stepsJson] = process.argv.slice(1);
const steps = JSON.parse(stepsJson);
const DESK = 'https://desk.example.com/app/home';
const native = [], replies = [];
let fromNative = null, onMsg = null;
const commits = [], removals = [];
const ev = () => ({addListener: () => {}});
const chrome = {
  runtime: {onConnect: {addListener: () => {}},
            connectNative: () => ({onMessage: {addListener: (f) => { fromNative = f; }}, onDisconnect: ev(),
                                   postMessage: (m) => native.push(m)}),
            onMessage: {addListener: (f) => { onMsg = f; }}, getURL: (x) => x, id: 'x', lastError: undefined},
  tabs: {query: (q, cb) => cb([]), sendMessage: () => {}, update: () => {}, onCreated: ev(), onUpdated: ev(),
         onRemoved: {addListener: (f) => removals.push(f)}},
  webNavigation: {onErrorOccurred: ev(), onCommitted: {addListener: (f) => commits.push(f)}},
  webRequest: {onCompleted: ev()},
  windows: {onCreated: ev(), getAll: () => {}},
};
const fetch = () => Promise.resolve({json: () => ({desk: DESK})});
vm.runInNewContext(fs.readFileSync(script, 'utf-8'),
  {chrome, fetch, URL, setTimeout: () => 0, setInterval: () => 0, Map, Set, Date, console, Number, Array, JSON, Object, Math});
const gate = (m) => fromNative(m);
const DESK_TOP = {tab: {id: 1}, id: 'x', origin: 'https://desk.example.com', url: DESK, frameId: 0};
const page = (m, s = {}) => onMsg(m, Object.assign({}, DESK_TOP, s), (r) => replies.push(r === undefined ? 'none' : r));
const commit = (tabId, frameId = 0, url = DESK) => commits.forEach((f) => f({tabId, frameId, url}));
const closeTab = (tabId) => removals.forEach((f) => f(tabId));
(async () => {
  native.splice(0);
  for (const s of steps) { vm.runInNewContext(s, {gate, page, commit, closeTab}); for (let i = 0; i < 5; i++) await new Promise((r) => setImmediate(r)); }
  console.log(JSON.stringify({native: native.filter((m) => m.type !== 'update-status'), replies}));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class BackgroundRoute(unittest.TestCase):
    def bg(self, *steps):
        return node(BACKGROUND_HARNESS, str(EXTENSION / 'background.js'), json.dumps(list(steps)))

    def test_from_the_desks_top_frame_to_the_helper_and_back(self):
        out = self.bg("page({type: 'over', on: true, box: [150, 60, 480, 300], x: 1})",
                      "gate({type: 'over', ok: true})",
                      "page({type: 'over', on: false})",
                      "gate({type: 'over', ok: false, code: 'whatever'})")
        self.assertEqual(out['native'], [{'type': 'over', 'on': True, 'box': [150, 60, 480, 300]},
                                         {'type': 'over', 'on': False}])
        self.assertEqual(out['replies'], [{'ok': True}, {'ok': False, 'code': 'not_now'}])

    def test_no_other_page_or_frame_and_no_bad_box(self):
        out = self.bg("page({type: 'over', on: true, box: [1, 2, 3, 4]}, {frameId: 2})",
                      "page({type: 'over', on: true, box: [1, 2, 3, 4]}, {origin: 'https://files.example.com', url: 'https://files.example.com/'})",
                      "page({type: 'over', on: 'yes'})",
                      "page({type: 'over', on: true, box: [1, 2, 3]})")
        self.assertEqual(out['native'], [])
        self.assertEqual(out['replies'], [None, None, None, {'ok': False, 'code': 'not_now'}])

    def test_the_desks_hello_from_its_top_frame_only(self):
        out = self.bg("page({type: 'desk-over', on: true})", "page({type: 'desk-over', on: true}, {frameId: 1})",
                      "page({type: 'desk-over', on: 'yes'})",
                      "page({type: 'desk-over', on: true}, {origin: 'https://files.example.com', url: 'https://files.example.com/'})",
                      "page({type: 'desk-over', on: false})")
        self.assertEqual(out['native'], [{'type': 'desk-over', 'on': True, 'keys': False},
                                         {'type': 'desk-over', 'on': False, 'keys': False}])

    def test_the_desks_page_loading_again_or_closing_ends_it(self):
        out = self.bg("page({type: 'over', on: true, box: [1, 2, 300, 200]})", "gate({type: 'over', ok: true})",
                      'commit(1, 3)', 'commit(2)', 'commit(1)', 'commit(1)')
        self.assertEqual(out['native'][1:], [{'type': 'over', 'on': False}], 'once, for the top frame of its tab')
        out = self.bg("page({type: 'over', on: true, box: [1, 2, 300, 200]})", "gate({type: 'over', ok: true})",
                      'closeTab(1)', "gate({type: 'over', ok: true})")
        self.assertEqual(out['native'][1:], [{'type': 'over', 'on': False}])
        self.assertEqual(out['replies'], [{'ok': True}], 'the end has no page waiting for it')


if __name__ == '__main__':
    unittest.main()
