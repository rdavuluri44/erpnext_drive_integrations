"""One picture of the screen for "Report error" (P107; docs/guides/thin-clients.md, "Report error").

A small Wayland client written against the wire protocol with the standard library only, as tcwayland.py (no new
package in the image, no listener, no VNC server run): it connects to sway's main socket in the kiosk user's runtime
folder, binds wl_shm, the monitors (wl_output) and zwlr_screencopy_manager_v1 (wlr-screencopy, version 1), asks for
one frame of the monitor that has the focus, and has it copied into a shared-memory buffer of its own (memfd: memory
only, never a file on a disk). sway gives screen capture to programs on its main socket; the Web browser's own
sandboxed socket is refused it (tcwayland). "Get help"'s rule is not touched: its VNC server still runs only after the
person's Allow.

The frame is read as RGB and handed back in memory; nothing of it is written anywhere here. The caller covers it
(tcreport.covered_picture) before anything is kept or sent. Only the formats sway offers on a usual PC are read,
XRGB8888 and ARGB8888 (wl_shm 1 and 0); any other, a failed frame, a size of no screen, or no answer within the time
given: None, and the report goes without a picture.

Written with AI assistance (Claude).
"""
import glob
import json
import mmap
import os
import pwd
import socket
import struct
import time

import tcwayland

try:
    import fcntl
except ImportError:     # not Linux: no capture (memfd_create is missing there too)
    fcntl = None

SCREENCOPY = 'zwlr_screencopy_manager_v1'
ARGB8888, XRGB8888 = 0, 1           # wl_shm formats: 32 bits, in memory blue, green, red, then alpha or nothing
FORMATS = (ARGB8888, XRGB8888)
Y_INVERT = 1                        # zwlr_screencopy_frame_v1.flags: the rows come bottom first
SECONDS = 1.5                       # the frame in memory within this, or no picture (report-taken: 2 s at most)
SIDE_MOST = 8192                    # pixels a side (the contract's limit for a picture)
RAW_MOST = 64 * 1024 * 1024         # bytes of one frame at most: a 5K monitor (5120 x 2880) fits; the service may use
                                    # 150 MB, and the frame, its RGB copy and the Python around them must fit in it
STRIP = 64                          # rows converted at a time, so no second whole copy of the frame is made
MFD_ALLOW_SEALING = getattr(os, 'MFD_ALLOW_SEALING', 2)
F_ADD_SEALS = getattr(fcntl, 'F_ADD_SEALS', 1033)
F_SEAL_SHRINK = getattr(fcntl, 'F_SEAL_SHRINK', 2)
KIOSK_USER = 'kiosk'
SWAYSOCK = os.environ.get('THINCLIENT_SWAYSOCK', '/run/thinclient-sway/ipc.sock')
IPC_MAGIC, GET_OUTPUTS, GET_TREE = b'i3-ipc', 3, 4


class CaptureError(RuntimeError):
    """The compositor could not give a frame of a form this client reads."""


def kiosk_display(runtime=None):
    """sway's main Wayland socket in the kiosk user's runtime folder, or None (as tcwindow.wayland_display)."""
    if runtime is None:
        try:
            runtime = f'/run/user/{pwd.getpwnam(KIOSK_USER).pw_uid}'
        except KeyError:
            return None
    for path in sorted(glob.glob(os.path.join(runtime, 'wayland-*'))):
        if not path.endswith('.lock') and os.path.exists(path + '.lock'):
            return path
    return None


def sway(kind, path=None, seconds=0.3):
    """One question to sway's IPC (GET_OUTPUTS, GET_TREE), its answer as JSON; None when it can't say."""
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    conn.settimeout(seconds)
    try:
        conn.connect(path or SWAYSOCK)
        conn.sendall(IPC_MAGIC + struct.pack('=II', 0, kind))
        data = b''
        while len(data) < 14 or len(data) < 14 + struct.unpack_from('=I', data, 6)[0]:
            chunk = conn.recv(65536)
            if not chunk:
                return None
            data += chunk
            if len(data) > 8 << 20:
                return None
        return json.loads(data[14:14 + struct.unpack_from('=I', data, 6)[0]].decode('utf-8'))
    except (OSError, ValueError, UnicodeDecodeError, struct.error):
        return None
    finally:
        conn.close()


def focused_output(path=None, seconds=0.3):
    """The name of the monitor that has the focus, as sway's IPC says it; None when it can't say."""
    outputs = sway(GET_OUTPUTS, path, seconds)
    if not isinstance(outputs, list):
        return None
    name = next((o.get('name') for o in outputs if isinstance(o, dict) and o.get('focused')), None)
    return name if isinstance(name, str) else None


def focused_size(path=None, seconds=0.3, outputs=None):
    """(width, height) in pixels of the monitor that has the focus, as sway's IPC says it (its place's size times its
    scale, so a turned monitor counts as it is turned): only sway's numbers, nothing of the screen. None when it can't
    say, or a side is over SIDE_MOST. "Report error" draws its grey picture at this size (contract section 24,
    1 January 2027: no picture of the screen is taken for now)."""
    outputs = sway(GET_OUTPUTS, path, seconds) if outputs is None else outputs
    if not isinstance(outputs, list):
        return None
    focused = next((o for o in outputs if isinstance(o, dict) and o.get('focused')), None)
    rect = focused.get('rect') if isinstance(focused, dict) else None
    scale = focused.get('scale', 1) if isinstance(focused, dict) else None
    if not isinstance(rect, dict) or type(scale) not in (int, float) or not 0 < scale <= 8:
        return None
    width, height = rect.get('width'), rect.get('height')
    if type(width) is not int or type(height) is not int:
        return None
    width, height = round(width * scale), round(height * scale)
    return (width, height) if 0 < width <= SIDE_MOST and 0 < height <= SIDE_MOST else None


def desk_alone(tree_fn=None, locked_fn=None, kiosk_uid=None, uid_fn=None, seconds=0.3):
    """Whether the Desk's own window is the only window on the screen, has the keyboard, and the screen is not locked:
    "Get help"'s rule (tccover.desk_alone), asked of sway now, within `seconds` (0.3 at most). The Desk's boxes know
    only its own page: anything else on the screen (a website beside or over it, a window it opened, the lock screen
    with the person's first name) is seen only here. False whenever it can't be told, or no time is left."""
    try:
        if seconds <= 0:
            return False
        import tccover
        import tclock
        tree = (tree_fn or (lambda: sway(GET_TREE, None, min(0.3, seconds))))()
        locked = (locked_fn or tclock.locked_pid)()
        if kiosk_uid is None:
            kiosk_uid = pwd.getpwnam(KIOSK_USER).pw_uid
        if uid_fn is None:
            return tccover.desk_alone(tree, kiosk_uid, locked) is True
        return tccover.desk_alone(tree, kiosk_uid, locked, uid_fn) is True
    except Exception:   # noqa: BLE001 what can't be told is covered
        return False


def to_rgb(raw, width, height, stride, y_invert=False, strip=STRIP):
    """A frame of XRGB8888 or ARGB8888 (bytes blue, green, red, x per pixel, `stride` bytes a row; `raw` bytes or the
    mapped buffer itself) as RGB, a bytearray of width * height * 3, the top row first. `strip` rows at a time, with
    slices only: no loop over the pixels, and no second whole copy of the frame."""
    row, out = width * 4, width * 3
    rgb = bytearray(width * height * 3)
    for first in range(0, height, strip):
        n = min(strip, height - first)
        if stride == row:
            block = raw[first * stride:(first + n) * stride]
        else:
            block = b''.join(raw[(first + i) * stride:(first + i) * stride + row] for i in range(n))
        part = bytearray(n * out)
        part[0::3], part[1::3], part[2::3] = block[2::4], block[1::4], block[0::4]
        if not y_invert:
            rgb[first * out:(first + n) * out] = part
        else:
            for i in range(n):
                to = height - 1 - (first + i)
                rgb[to * out:(to + 1) * out] = part[i * out:(i + 1) * out]
    return rgb


class _Client:
    def __init__(self, conn, deadline, clock):
        self.conn, self.deadline, self.clock = conn, deadline, clock

    def _left(self):
        left = self.deadline - self.clock()
        if left <= 0:
            raise CaptureError('no frame in time')
        return left

    def until(self, handle):
        """Read the compositor's events until handle(obj, opcode, payload) gives something but None; a protocol
        error or the end of the time raises."""
        while True:
            self.conn.sock.settimeout(self._left())
            obj, opcode, payload = self.conn.events()
            if obj == 1 and opcode == 0:                # wl_display.error
                raise CaptureError('the compositor refused a request')
            got = handle(obj, opcode, payload)
            if got is not None:
                return got

    def roundtrip(self, on_event):
        callback = self.conn.new_id()
        self.conn.send(tcwayland.message(1, 0, struct.pack('=I', callback)))       # wl_display.sync

        def handle(obj, opcode, payload):
            if obj == callback and opcode == 0:
                return True
            on_event(obj, opcode, payload)
        self.until(handle)

    def bind(self, registry, name, interface, version):
        oid = self.conn.new_id()
        self.conn.send(tcwayland.message(registry, 0, struct.pack('=I', name) + tcwayland._string(interface) +
                                         struct.pack('=II', version, oid)))             # wl_registry.bind
        return oid


def capture(display=None, want=None, seconds=SECONDS, clock=time.monotonic, connection=None):
    """(width, height, RGB bytearray) of the monitor named `want` (the focused one when None; the first one when no
    name matches), or None. Within `seconds` in all."""
    deadline = clock() + seconds
    conn = connection
    fd = None
    try:
        if conn is None:
            display = display or kiosk_display()
            if not display:
                return None
            if want is None:
                want = focused_output(seconds=min(0.3, max(0.01, deadline - clock())))
            conn = tcwayland.Connection(display, timeout=max(0.05, deadline - clock()))
        c = _Client(conn, deadline, clock)
        registry = conn.new_id()
        conn.send(tcwayland.message(1, 1, struct.pack('=I', registry)))      # wl_display.get_registry
        found = {'outputs': []}

        def on_global(obj, opcode, payload):
            if obj == registry and opcode == 0:                              # wl_registry.global
                (name,) = struct.unpack_from('=I', payload)
                interface, offset = tcwayland.parse_string(payload, 4)
                (version,) = struct.unpack_from('=I', payload, offset)
                if interface == 'wl_output':
                    found['outputs'].append((name, version))
                elif interface in ('wl_shm', SCREENCOPY):
                    found[interface] = name
        c.roundtrip(on_global)
        if 'wl_shm' not in found or SCREENCOPY not in found or not found['outputs']:
            return None
        outputs = {c.bind(registry, name, 'wl_output', min(version, 4)): None for name, version in found['outputs']}

        def on_output(obj, opcode, payload):
            if obj in outputs and opcode == 4:                               # wl_output.name (version 4)
                outputs[obj], _ = tcwayland.parse_string(payload, 0)
        c.roundtrip(on_output)
        output = next((o for o, name in outputs.items() if want and name == want), next(iter(outputs)))
        shm = c.bind(registry, found['wl_shm'], 'wl_shm', 1)
        manager = c.bind(registry, found[SCREENCOPY], SCREENCOPY, 1)
        frame = conn.new_id()
        conn.send(tcwayland.message(manager, 0, struct.pack('=IiI', frame, 0, output)))   # capture_output, no cursor

        def on_buffer(obj, opcode, payload):
            if obj == frame and opcode == 0:                                 # buffer(format, width, height, stride)
                return struct.unpack_from('=IIII', payload)
            if obj == frame and opcode == 3:                                 # failed
                raise CaptureError('the compositor could not take the frame')
        form, width, height, stride = c.until(on_buffer)
        if form not in FORMATS:
            raise CaptureError(f'a pixel format this client does not read ({form:#x})')
        if not (0 < width <= SIDE_MOST and 0 < height <= SIDE_MOST and stride >= width * 4
                and stride * height <= RAW_MOST):
            raise CaptureError('a frame of no screen size')
        size = stride * height
        fd = os.memfd_create('thinclient-report', getattr(os, 'MFD_CLOEXEC', 1) | MFD_ALLOW_SEALING)
        os.ftruncate(fd, size)
        # the compositor can't make it smaller under our reading (that would end this service with SIGBUS)
        fcntl.fcntl(fd, F_ADD_SEALS, F_SEAL_SHRINK)
        pool, buffer = conn.new_id(), conn.new_id()
        conn.send(tcwayland.message(shm, 0, struct.pack('=Ii', pool, size)), fds=[fd])      # wl_shm.create_pool
        conn.send(tcwayland.message(pool, 0, struct.pack('=IiiiiI', buffer, 0, width, height, stride, form)))
        conn.send(tcwayland.message(frame, 0, struct.pack('=I', buffer)))                   # copy
        flags = {'y_invert': False}

        def on_copy(obj, opcode, payload):
            if obj == frame and opcode == 1:                                 # flags
                flags['y_invert'] = bool(struct.unpack_from('=I', payload)[0] & Y_INVERT)
            elif obj == frame and opcode == 2:                               # ready
                return True
            elif obj == frame and opcode == 3:
                raise CaptureError('the compositor could not copy the frame')
        c.until(on_copy)
        with mmap.mmap(fd, size, mmap.MAP_SHARED, mmap.PROT_READ) as view:
            return width, height, to_rgb(view, width, height, stride, flags['y_invert'])
    except (CaptureError, tcwayland.WaylandError, OSError, ValueError, struct.error):
        return None
    finally:
        if fd is not None:
            os.close(fd)
        if conn is not None:
            conn.close()
