"""Thin clients: sway in place of cage (P219; owner, 11 December 2026).

The image runs sway with our configuration only: no key bindings, no console switch, no Xwayland; the Desk and the
Web app on two workspaces, switched by thinclient-web-ctl over sway's IPC socket; the Web browser on its own Wayland
socket with a security context; a test-only software renderer for the virtual PC. The IPC and Wayland wire tests run
where there are unix sockets (Linux, the CI); the rest everywhere. Written with AI assistance (Claude).
"""
import importlib.machinery
import importlib.util
import json
import os
import socket
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path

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
        for line in config_lines(top_level=True):
            word = line.split()[0]
            self.assertNotIn(word, ('bindsym', 'bindcode', 'bindswitch', 'bindgesture', 'mode', 'include', 'set'),
                             line)
            self.assertNotRegex(line, r'\breload\b')
        exits = [line for line in config_lines() if 'exit' in line]
        self.assertEqual(exits, ["exec sh -c '/usr/local/bin/thinclient-browser; swaymsg exit'"],
                         'sway ends only when the kiosk browser ends')

    def test_locked_down(self):
        lines = config_lines()
        for line in ('xwayland disable', 'swaynag_command -', 'default_border none', 'focus_on_window_activation none',
                     'focus_follows_mouse no', 'floating_modifier none', 'tiling_drag disable',
                     'workspace desk output *', 'input type:keyboard xkb_options srvrkeys:none'):
            self.assertIn(line, lines)

    def test_the_bar_is_invisible_until_the_web_workspace(self):
        text = CONFIG.read_text(encoding='utf-8')
        bar = text[text.index('bar {'):text.index('\n}', text.index('bar {'))]
        for line in ('id ' + tcwindow.BAR, 'mode invisible', 'modifier none', 'workspace_buttons no',
                     'tray_output none', 'status_command /usr/local/sbin/thinclient-web-bar'):
            self.assertIn(line, bar)
        self.assertTrue((RFS / 'usr/local/sbin/thinclient-web-bar').is_file())

    def test_idle_hooks_and_the_kiosk_browser(self):
        lines = config_lines()
        idle = [line for line in lines if line.startswith('exec swayidle')]
        self.assertEqual(len(idle), 1)
        self.assertIn("'/usr/local/sbin/thinclient-web-ctl seat idle 30'", idle[0])
        self.assertIn("resume '/usr/local/sbin/thinclient-web-ctl seat active'", idle[0])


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
        self.assertIn('xwayland must not be in the image', customize)
        self.assertIn('"$root/usr/local/sbin/thinclient-web-bar"', customize)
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
        return 0x80000003, self.sway.events.pop(0)

    def close(self):
        pass


class FakeSway:
    def __init__(self):
        self.sent, self.down, self.refuse, self.events, self.answers = [], False, False, [], {}
        self.stop = threading.Event()

    def commands(self):
        return [p for k, p in self.sent if k == tcwindow.RUN_COMMAND]


class Window(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.proc = Path(self.tmp.name) / 'proc'
        (self.proc / '41').mkdir(parents=True)
        self.uid = os.stat(self.proc / '41').st_uid          # the test's own user plays the window's owner
        self.fake = FakeSway()
        self.sway = tcwindow.Sway(connect=lambda: FakeIPC(self.fake), proc=str(self.proc))

    def test_switching_shows_the_bar_on_the_web_workspace_only(self):
        self.sway.show_web()
        self.sway.show_desk()
        self.assertEqual(self.fake.commands(), ['workspace web; bar web mode dock',
                                                'bar web mode invisible; workspace desk'])

    def test_without_sway_the_desk_is_all_there_is(self):
        self.fake.down = True
        self.sway.show_desk()                                 # never fails
        with self.assertRaises(tcwindow.NotAvailable):
            self.sway.show_web()
        self.assertFalse(self.sway.web_focused())
        self.assertFalse(self.sway.web_running())
        self.fake.down, self.fake.refuse = False, True
        with self.assertRaises(tcwindow.NotAvailable):
            self.sway.show_web()

    def test_focus_and_running_come_from_sway(self):
        self.fake.answers[tcwindow.GET_WORKSPACES] = [{'name': 'desk', 'focused': False},
                                                       {'name': 'web', 'focused': True}]
        self.fake.answers[tcwindow.GET_TREE] = {'type': 'root', 'nodes': [{'type': 'output', 'nodes': [
            {'type': 'workspace', 'name': 'desk', 'nodes': [{'type': 'con', 'pid': 7}]},
            {'type': 'workspace', 'name': 'web', 'nodes': [{'type': 'con', 'pid': 9}]}]}]}
        self.assertTrue(self.sway.web_focused())
        self.assertTrue(self.sway.web_running())
        self.fake.answers[tcwindow.GET_WORKSPACES] = [{'name': 'desk', 'focused': True}]
        self.fake.answers[tcwindow.GET_TREE] = {'type': 'root', 'nodes': []}
        self.assertFalse(self.sway.web_focused())
        self.assertFalse(self.sway.web_running())

    def test_windows_are_placed_by_the_user_their_program_runs_as(self):
        web = self.sway.place({'id': 5, 'pid': 41, 'fullscreen_mode': 1}, self.uid, -1)
        self.assertEqual(web, '[con_id=5] move container to workspace web; [con_id=5] fullscreen disable')
        desk = self.sway.place({'id': 6, 'pid': 41}, -1, self.uid)
        self.assertEqual(desk, '[con_id=6] move container to workspace desk')
        other = self.sway.place({'id': 8, 'pid': 41}, -1, -2)
        self.assertEqual(other, '[con_id=8] kill')
        gone = self.sway.place({'id': 9, 'pid': 999}, self.uid, self.uid)
        self.assertEqual(gone, '[con_id=9] kill')              # no such process: not ours
        self.assertIsNone(self.sway.place({'pid': 41}, self.uid, -1))

    def test_the_watch_places_new_windows_and_refuses_full_screen(self):
        self.fake.events = [{'change': 'new', 'container': {'id': 5, 'pid': 41}},
                            {'change': 'focus', 'container': {'id': 5, 'pid': 41}},
                            {'change': 'fullscreen_mode', 'container': {'id': 5, 'pid': 41, 'fullscreen_mode': 1}}]
        self.sway.watch(self.uid, -1, self.fake.stop, retry_seconds=0)
        self.assertEqual(self.fake.sent[0], (tcwindow.SUBSCRIBE, '["window"]'))
        self.assertEqual(self.fake.commands(), [
            '[con_id=5] move container to workspace web',
            '[con_id=5] move container to workspace web; [con_id=5] fullscreen disable'])

    def test_the_web_socket_needs_sways_display(self):
        sway = tcwindow.Sway(connect=lambda: FakeIPC(self.fake), runtime=self.tmp.name)
        with self.assertRaises(tcwindow.NotAvailable):
            sway.sandbox_socket(os.path.join(self.tmp.name, 'w'), 0)
        (Path(self.tmp.name) / 'wayland-1').write_text('')
        (Path(self.tmp.name) / 'wayland-1.lock').write_text('')
        self.assertEqual(tcwindow.wayland_display(self.tmp.name), os.path.join(self.tmp.name, 'wayland-1'))


class Bar(unittest.TestCase):
    def setUp(self):
        self.bar = load('thinclient_web_bar', RFS / 'usr/local/sbin/thinclient-web-bar')

    def test_two_buttons_with_click_events(self):
        head, opening, blocks = self.bar.header().splitlines()[:3]
        self.assertEqual(json.loads(head), {'version': 1, 'click_events': True})
        self.assertEqual(opening, '[')
        self.assertEqual([b['name'] for b in json.loads(blocks.rstrip(','))], ['desk', 'close'])

    def test_a_click_is_passed_on(self):
        sent = []
        call = sent.append
        self.assertIsNone(self.bar.click('[\n', call))
        self.assertEqual(self.bar.click('{"name": "desk", "button": 1}\n', call), 'desk')
        self.assertEqual(self.bar.click(',{"name": "close", "button": 1, "x": 3}\n', call), 'close')
        self.assertIsNone(self.bar.click(',{"name": "close", "button": 3}\n', call))   # right button
        self.assertIsNone(self.bar.click(',{"name": "other", "button": 1}\n', call))
        self.assertIsNone(self.bar.click(',not json\n', call))
        self.assertEqual(sent, ['desk', 'close'])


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
            tcwindow.Sway(socket_path=path).show_desk()
            worker.join(5)
            server.close()
        self.assertEqual(got, {'magic': b'i3-ipc', 'kind': tcwindow.RUN_COMMAND,
                               'payload': 'bar web mode invisible; workspace desk'})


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


if __name__ == '__main__':
    unittest.main()
