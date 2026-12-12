"""The window side of the Web app (P219), behind one small interface.

The Web app's root service (thinclient-web-ctl) starts and stops the Web browser itself (a systemd unit) and never
talks to the compositor except through this interface:

    show_desk()     bring the Desk to the front (after Close, at the wipe, for a support request)
    show_web()      bring the Web window to the front (the Desk's "Web" button)
    web_running()   whether the Web window exists on the screen
    web_focused()   whether the Web window is the one in front (the idle time counts input there only)
    sandbox_socket(path, gid)   the Web browser's own Wayland socket, with a security context; returns what keeps it
                    accepting (close it at the wipe), or None where the compositor has none
    watch(web_uid, kiosk_uid, stop)   keep every window where it belongs, for as long as the service runs

The compositor in use is named in /etc/thinclient/build.json ("compositor"), written when the image is built:

- sway (owner, 11 December 2026): two workspaces, "desk" (the kiosk's full-screen browser, as before) and "web" (the
  Web browser, with a bar that holds "Desk" and "Close"). It is driven over its IPC socket (the i3 IPC protocol), as
  root, from this module only.
- cage, the kiosk's compositor until P219 (retired 11 December 2026), shows one window only and cannot switch: an image
  that names it reports the Web app as unavailable, and the Desk shows no "Web" button.

Written with AI assistance (Claude).
"""
import glob
import json
import os
import select
import socket
import struct
import time

import tcwayland

SWAYSOCK = os.environ.get('THINCLIENT_SWAYSOCK', '/run/thinclient-sway/ipc.sock')   # thinclient-kiosk.service
DESK, WEB, BAR = 'desk', 'web', 'web'       # the two workspaces, and the Web bar's id (sway config)
IPC_MAGIC = b'i3-ipc'
RUN_COMMAND, GET_WORKSPACES, SUBSCRIBE, GET_TREE = 0, 1, 2, 4
IPC_MAX = 16 * 1024 * 1024


class NotAvailable(RuntimeError):
    """The compositor cannot show a second window."""


class Compositor:
    name = 'none'
    supports_web = False

    def show_desk(self):
        """Bring the Desk to the front. Never fails: at worst the Desk is already the only window."""

    def show_web(self):
        raise NotAvailable(f'{self.name} cannot show the Web window')

    def web_running(self):
        return False

    def web_focused(self):
        return False

    def sandbox_socket(self, path, gid):
        return None

    def watch(self, web_uid, kiosk_uid, stop):
        """Nothing to watch: one window only."""


class Cage(Compositor):
    """cage (P166, retired 11 December 2026): one full-screen window, no way to switch from outside. The Web app stays
    off with it."""
    name = 'cage'


class IpcError(RuntimeError):
    """sway does not answer, or answered something this module cannot read."""


class SwayIPC:
    """One connection to sway's IPC socket (i3 IPC: "i3-ipc", payload length, message type, JSON payload)."""

    def __init__(self, path=None, timeout=5.0):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        try:
            self.sock.connect(path or SWAYSOCK)
        except OSError as exc:
            self.sock.close()
            raise IpcError(f'sway does not answer ({exc.__class__.__name__})') from None

    def _read(self, size):
        data = b''
        while len(data) < size:
            chunk = self.sock.recv(size - len(data))
            if not chunk:
                raise IpcError('sway closed the connection')
            data += chunk
        return data

    def send(self, kind, payload=''):
        body = payload.encode('utf-8')
        self.sock.sendall(IPC_MAGIC + struct.pack('=II', len(body), kind) + body)

    def receive(self):
        """(type, decoded JSON). Events have the high bit of the type set."""
        try:
            head = self._read(len(IPC_MAGIC) + 8)
            if head[:len(IPC_MAGIC)] != IPC_MAGIC:
                raise IpcError('not a sway IPC answer')
            size, kind = struct.unpack('=II', head[len(IPC_MAGIC):])
            if size > IPC_MAX:
                raise IpcError('sway sent an answer too large to read')
            return kind, json.loads(self._read(size).decode('utf-8'))
        except (OSError, ValueError) as exc:
            raise IpcError(f'sway did not answer ({exc.__class__.__name__})') from None

    def request(self, kind, payload=''):
        try:
            self.send(kind, payload)
        except OSError as exc:
            raise IpcError(f'sway did not take the request ({exc.__class__.__name__})') from None
        while True:
            got, answer = self.receive()
            if got == kind:
                return answer

    def wait(self, seconds):
        """Whether something arrived within seconds (an event is then read whole, with the normal time limit)."""
        try:
            return bool(select.select([self.sock], [], [], seconds)[0])
        except (OSError, ValueError):
            raise IpcError('the sway connection is closed') from None

    def close(self):
        self.sock.close()


def owner_uid(pid, proc='/proc'):
    """The user a process runs as (its /proc entry's owner), or None when it is gone."""
    try:
        return os.stat(f'{proc}/{int(pid)}').st_uid
    except (OSError, ValueError, TypeError):
        return None


def wayland_display(runtime):
    """sway's main Wayland socket in the kiosk user's runtime folder (wayland-1 as a rule; sway avoids wayland-0)."""
    for path in sorted(glob.glob(os.path.join(runtime, 'wayland-*'))):
        if not path.endswith('.lock') and os.path.exists(path + '.lock'):
            return path
    return None


class Sway(Compositor):
    """sway (owner, 11 December 2026): the Desk and the Web browser on two workspaces; the Web bar (swaybar, id "web")
    is shown on the Web workspace only. Every call is a short IPC request; when sway is not running (between kiosk
    starts) show_desk does nothing and show_web says the Web app cannot be shown."""
    name = 'sway'
    supports_web = True

    def __init__(self, socket_path=None, connect=None, proc='/proc', runtime=None):
        self.socket_path = socket_path or SWAYSOCK
        self.connect = connect or (lambda: SwayIPC(self.socket_path))
        self.proc = proc
        self.runtime = runtime          # the kiosk user's runtime folder (/run/user/<uid>); found when None

    def command(self, text):
        ipc = self.connect()
        try:
            answer = ipc.request(RUN_COMMAND, text)
        finally:
            ipc.close()
        failed = [a.get('error', 'refused') for a in answer if isinstance(a, dict) and not a.get('success')]
        if failed:
            raise IpcError('sway refused: ' + '; '.join(str(f) for f in failed)[:200])
        return answer

    def _query(self, kind):
        ipc = self.connect()
        try:
            return ipc.request(kind)
        finally:
            ipc.close()

    def show_desk(self):
        try:
            self.command(f'bar {BAR} mode invisible; workspace {DESK}')
        except IpcError:
            pass                        # no sway (the kiosk is starting): the Desk is all there is

    def show_web(self):
        try:
            self.command(f'workspace {WEB}; bar {BAR} mode dock')
        except IpcError as exc:
            raise NotAvailable(str(exc)) from None

    def _focused_workspace(self):
        try:
            for ws in self._query(GET_WORKSPACES):
                if ws.get('focused'):
                    return ws
        except IpcError:
            pass
        return None

    def web_running(self):
        ws = self._web_workspace()
        return bool(ws and (ws.get('nodes') or ws.get('floating_nodes')))

    def _web_workspace(self):
        try:
            tree = self._query(GET_TREE)
        except IpcError:
            return None
        stack = [tree]
        while stack:
            n = stack.pop()
            if n.get('type') == 'workspace' and n.get('name') == WEB:
                return n
            stack.extend(n.get('nodes', []))
        return None

    def web_focused(self):
        ws = self._focused_workspace()
        return bool(ws and ws.get('name') == WEB)

    def sandbox_socket(self, path, gid):
        runtime = self.runtime
        if runtime is None:
            import pwd
            runtime = f'/run/user/{pwd.getpwnam("kiosk").pw_uid}'
        display = wayland_display(runtime)
        if not display:
            raise NotAvailable('sway\'s Wayland socket is not there')
        try:
            return tcwayland.create_listener(display, path, gid, instance_id=str(int(time.time())))
        except tcwayland.WaylandError as exc:
            raise NotAvailable(str(exc)) from None

    def place(self, container, web_uid, kiosk_uid):
        """Where a new window belongs, by the user its program runs as (sway reads the pid from the socket's peer
        credentials, so a program cannot pretend): the Web user's windows go to the Web workspace and are never full
        screen (the bar must stay reachable); the kiosk's stay on the Desk; anything else is closed."""
        cid = container.get('id')
        uid = owner_uid(container.get('pid'), self.proc)
        if not isinstance(cid, int):
            return None
        if uid == web_uid:
            cmd = f'[con_id={cid}] move container to workspace {WEB}'
            if container.get('fullscreen_mode'):
                cmd += f'; [con_id={cid}] fullscreen disable'
        elif uid == kiosk_uid:
            cmd = f'[con_id={cid}] move container to workspace {DESK}'
        else:
            cmd = f'[con_id={cid}] kill'
        try:
            self.command(cmd)
        except IpcError:
            pass
        return cmd

    def watch(self, web_uid, kiosk_uid, stop, retry_seconds=2):
        """Follow sway's window events and place every new window (and any Web window that asks for full screen).
        Reconnects after a kiosk restart; returns when stop is set."""
        while not stop.is_set():
            ipc = None
            try:
                ipc = self.connect()
                if not ipc.request(SUBSCRIBE, json.dumps(['window'])).get('success'):
                    raise IpcError('sway refused the subscription')
                while not stop.is_set():
                    if not ipc.wait(1.0):
                        continue
                    kind, event = ipc.receive()
                    if not kind & 0x80000000 or not isinstance(event, dict):
                        continue
                    con = event.get('container') or {}
                    if event.get('change') == 'new' or (event.get('change') == 'fullscreen_mode' and
                                                        con.get('fullscreen_mode') and
                                                        owner_uid(con.get('pid'), self.proc) == web_uid):
                        self.place(con, web_uid, kiosk_uid)
            except IpcError:
                pass
            finally:
                if ipc is not None:
                    ipc.close()
            stop.wait(retry_seconds)


COMPOSITORS = {'cage': Cage, 'sway': Sway}


def for_build(build):
    """The interface for the compositor this image was built with (build.json); cage (no Web app) when it names none,
    as an image built before P219 does."""
    return COMPOSITORS.get((build or {}).get('compositor') or 'cage', Compositor)()


def from_file(path='/etc/thinclient/build.json'):
    try:
        with open(path, encoding='utf-8') as handle:
            return for_build(json.load(handle))
    except (OSError, ValueError):
        return Cage()
