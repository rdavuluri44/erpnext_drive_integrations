"""The thin client's picture for "Report error" (P107; tccapture, docs/guides/thin-clients.md, "Report error").

tccapture is imported for real and talks to a fake compositor on a socket pair: the wire protocol as sway speaks it
(the registry, wl_output's name, wl_shm with the buffer's fd passed over the socket, zwlr_screencopy_manager_v1 and
its frame's buffer, flags, ready and failed events). The fake writes a known pattern into the client's memory buffer,
so each pixel can be checked. Linux only (memfd, fd passing). Written with AI assistance (Claude)."""
import mmap
import os
import socket
import struct
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'integrations' / 'thinclient' / 'rootfs' / 'usr/local/lib/thinclient'
sys.path.insert(0, str(LIB))

import tccapture  # noqa: E402
import tcreport  # noqa: E402
import tcwayland  # noqa: E402

CAN = hasattr(os, 'memfd_create') and hasattr(socket, 'send_fds') and hasattr(socket, 'AF_UNIX')
WL_OUTPUT_NAME = 4


def event(obj, opcode, payload=b''):
    return struct.pack('=II', obj, ((8 + len(payload)) << 16) | opcode) + payload


def pixel_bgrx(x, y, screen):
    return bytes((x % 256, y % 256, 40 + screen, 255))


class Compositor(threading.Thread):
    """sway, faked: as many monitors as `names`, frames of `form`, `width` x `height`, `stride` bytes a row."""

    def __init__(self, sock, names=('HDMI-A-1', 'HDMI-A-2'), form=tccapture.XRGB8888, width=8, height=4,
                 stride=None, y_invert=False, fail=False, silent=False, screencopy=True):
        super().__init__(daemon=True)
        self.sock, self.names, self.form = sock, names, form
        self.width, self.height, self.stride = width, height, stride or width * 4
        self.y_invert, self.fail, self.silent, self.screencopy = y_invert, fail, silent, screencopy
        self.objects = {1: 'wl_display'}
        self.globals = {1: 'wl_shm'}
        for i, _ in enumerate(names):
            self.globals[10 + i] = 'wl_output'
        if screencopy:
            self.globals[30] = tccapture.SCREENCOPY
        self.output_of = {}           # wl_output object -> its screen number
        self.fds = []
        self.pool = None
        self.captured = None
        self.requests = []

    def send(self, data):
        self.sock.sendall(data)

    def run(self):
        buffer = b''
        try:
            while True:
                data, fds, _flags, _addr = socket.recv_fds(self.sock, 65536, 4)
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
                    self.request(obj, word & 0xffff, payload)
        except OSError:
            return

    def request(self, obj, opcode, payload):
        kind = self.objects.get(obj)
        self.requests.append((kind, opcode))
        if kind == 'wl_display' and opcode == 0:                    # sync
            (callback,) = struct.unpack_from('=I', payload)
            self.send(event(callback, 0, struct.pack('=I', 1)))
        elif kind == 'wl_display' and opcode == 1:                  # get_registry
            (registry,) = struct.unpack_from('=I', payload)
            self.objects[registry] = 'wl_registry'
            for name, interface in self.globals.items():
                self.send(event(registry, 0, struct.pack('=I', name) + tcwayland._string(interface) +
                                struct.pack('=I', 4 if interface == 'wl_output' else 1)))
        elif kind == 'wl_registry' and opcode == 0:                 # bind
            (name,) = struct.unpack_from('=I', payload)
            interface, offset = tcwayland.parse_string(payload, 4)
            version, new = struct.unpack_from('=II', payload, offset)
            self.objects[new] = interface
            if interface == 'wl_output':
                screen = name - 10
                self.output_of[new] = screen
                if version >= 4:
                    self.send(event(new, WL_OUTPUT_NAME, tcwayland._string(self.names[screen])))
        elif kind == tccapture.SCREENCOPY and opcode == 0:          # capture_output(frame, cursor, output)
            frame, _cursor, output = struct.unpack_from('=IiI', payload)
            self.objects[frame] = 'frame'
            self.captured = self.output_of[output]
            if self.fail:
                self.send(event(frame, 3))
            else:
                self.send(event(frame, 0, struct.pack('=IIII', self.form, self.width, self.height, self.stride)))
        elif kind == 'wl_shm' and opcode == 0:                      # create_pool(pool, fd, size)
            pool, size = struct.unpack_from('=Ii', payload)
            self.objects[pool] = 'pool'
            self.pool = (self.fds.pop(0), size)
            import fcntl
            self.seals = fcntl.fcntl(self.pool[0], getattr(fcntl, 'F_GET_SEALS', 1034))
        elif kind == 'pool' and opcode == 0:                        # create_buffer
            (buffer,) = struct.unpack_from('=I', payload)
            self.objects[buffer] = 'wl_buffer'
        elif kind == 'frame' and opcode == 0:                       # copy(buffer)
            if self.silent:
                return
            fd, size = self.pool
            with mmap.mmap(fd, size) as view:
                for y in range(self.height):
                    row = y if not self.y_invert else self.height - 1 - y      # bottom first when inverted
                    line = b''.join(pixel_bgrx(x, row, self.captured) for x in range(self.width))
                    view[y * self.stride:y * self.stride + len(line)] = line
            os.close(fd)
            self.send(event(obj, 1, struct.pack('=I', tccapture.Y_INVERT if self.y_invert else 0)))
            self.send(event(obj, 2, struct.pack('=III', 0, 1, 0)))


@unittest.skipUnless(CAN, 'memfd and fd passing: Linux only')
class Capture(unittest.TestCase):
    def take(self, want='HDMI-A-2', seconds=1.5, **fake):
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(theirs.close)
        self.fake = Compositor(theirs, **fake)
        self.fake.start()
        conn = tcwayland.Connection.__new__(tcwayland.Connection)
        conn.sock, conn.buffer, conn.next_id = ours, b'', 2
        return tccapture.capture(want=want, seconds=seconds, connection=conn)

    def check(self, got, width, height, screen):
        self.assertIsNotNone(got)
        w, h, rgb = got
        self.assertEqual((w, h, len(rgb)), (width, height, width * height * 3))
        for y in range(height):
            for x in range(width):
                b, g, r, _ = pixel_bgrx(x, y, screen)
                self.assertEqual(tuple(rgb[(y * width + x) * 3:(y * width + x) * 3 + 3]), (r, g, b), (x, y))

    def test_the_focused_monitor_in_xrgb(self):
        self.check(self.take(), 8, 4, screen=1)
        self.assertEqual(self.fake.captured, 1)
        self.assertTrue(self.fake.seals & tccapture.F_SEAL_SHRINK, 'the buffer can not be made smaller under us')

    def test_more_rows_than_one_strip(self):
        self.check(self.take(width=3, height=tccapture.STRIP * 2 + 5, stride=16, y_invert=True), 3,
                   tccapture.STRIP * 2 + 5, screen=1)

    def test_argb_with_padded_rows_bottom_first(self):
        self.check(self.take(form=tccapture.ARGB8888, width=5, height=3, stride=32, y_invert=True), 5, 3, screen=1)

    def test_no_name_that_matches_the_first_monitor(self):
        self.check(self.take(want='DP-9'), 8, 4, screen=0)
        self.check(self.take(want=None), 8, 4, screen=0)

    def test_another_format_no_picture(self):
        self.assertIsNone(self.take(form=0x30335258))      # XRGB2101010: not read here
        self.assertNotIn(('frame', 0), self.fake.requests, 'nothing copied')

    def test_a_failed_frame_or_no_screencopy_no_picture(self):
        self.assertIsNone(self.take(fail=True))
        self.assertIsNone(self.take(screencopy=False))

    def test_a_frame_of_no_screen_size_no_picture(self):
        self.assertIsNone(self.take(width=0))
        self.assertIsNone(self.take(width=tccapture.SIDE_MOST + 1, height=1))
        self.assertIsNone(self.take(stride=4))

    def test_no_answer_in_time_no_picture(self):
        started = time.monotonic()
        self.assertIsNone(self.take(silent=True, seconds=0.3))
        self.assertLess(time.monotonic() - started, 1.5, 'report-taken can still go within 2 seconds')

    def test_no_compositor_no_picture(self):
        self.assertIsNone(tccapture.capture(display=str(ROOT / 'no-such-socket'), want='x', seconds=0.2))


class DeskAlone(unittest.TestCase):
    """Get help's rule, asked of sway at each look around the frame (tccover.desk_alone)."""
    UIDS = {100: 1000, 200: 2000, 300: 1000}

    def alone(self, tree, locked=None, raises=False):
        def tree_fn():
            if raises:
                raise OSError('no sway')
            return tree
        return tccapture.desk_alone(tree_fn, lambda: locked, 1000, self.UIDS.get)

    @staticmethod
    def tree(*extra):
        desk = {'id': 5, 'pid': 100, 'visible': True, 'focused': True}
        return {'nodes': [{'nodes': [desk, *extra]}]}

    def test_the_desk_alone(self):
        self.assertTrue(self.alone(self.tree()))

    def test_a_second_window_on_the_screen(self):
        self.assertFalse(self.alone(self.tree({'id': 6, 'pid': 200, 'visible': True})), 'a website beside it')
        self.assertFalse(self.alone(self.tree({'id': 7, 'pid': 300, 'visible': True})), 'a window the Desk opened')
        self.assertTrue(self.alone(self.tree({'id': 6, 'pid': 200, 'visible': False})), 'one put away is not seen')

    def test_the_lock(self):
        self.assertFalse(self.alone(self.tree(), locked=4242))

    def test_no_time_left_is_no(self):
        asked = []
        self.assertFalse(tccapture.desk_alone(lambda: asked.append(1) or self.tree(), lambda: None, 1000,
                                              self.UIDS.get, seconds=0))
        self.assertEqual(asked, [], 'sway is not asked once the deadline has passed')
        self.assertTrue(tccapture.desk_alone(lambda: self.tree(), lambda: None, 1000, self.UIDS.get, seconds=0.1))

    def test_no_answer_from_sway(self):
        self.assertFalse(self.alone(None))
        self.assertFalse(self.alone(self.tree(), raises=True))
        self.assertFalse(self.alone({'nodes': 'x'}))


class Rgb(unittest.TestCase):
    def test_blue_green_red_x_becomes_red_green_blue(self):
        raw = bytes((1, 2, 3, 255, 4, 5, 6, 0))
        self.assertEqual(tccapture.to_rgb(raw, 2, 1, 8), bytearray((3, 2, 1, 6, 5, 4)))
        self.assertEqual(tccapture.to_rgb(raw + bytes(8), 1, 2, 8, y_invert=True), bytearray((0, 0, 0, 3, 2, 1)))

    def test_in_strips_the_same_as_whole(self):
        width, height, stride = 3, 7, 16
        raw = bytes((x * 7 + y * 3 + k) % 256 for y in range(height) for x in range(stride // 4) for k in range(4))
        for y_invert in (False, True):
            whole = tccapture.to_rgb(raw, width, height, stride, y_invert, strip=height)
            for strip in (1, 2, 3, 64):
                self.assertEqual(tccapture.to_rgb(raw, width, height, stride, y_invert, strip=strip), whole, strip)

    def test_a_frame_too_big_for_the_service_is_refused(self):
        self.assertLessEqual(tccapture.RAW_MOST, 64 * 1024 * 1024)
        self.assertGreaterEqual(tccapture.RAW_MOST, 5120 * 2880 * 4, 'a 5K monitor still fits')


class Rules(unittest.TestCase):
    """Read from the files: what the picture must never do."""

    def test_memory_only_no_vnc_no_listener(self):
        text = (LIB / 'tccapture.py').read_text(encoding='utf-8')
        self.assertIn('os.memfd_create', text)
        for never in ('wayvnc', '.listen(', 'sock.bind(', ' open(', 'subprocess', 'tempfile'):
            self.assertNotIn(never, text, never)

    def test_the_report_draws_a_grey_one_and_takes_nothing_of_the_screen(self):
        # the server side's contract, section 24, 1 January 2027 (as the Windows client): for now no picture of the
        # screen is taken; the capture stays here, unused by the report, for a page that needs more one day
        self.assertIn('tccapture.capture()', (LIB / 'tcreport.py').read_text(encoding='utf-8'))
        faults = (ROOT / 'integrations/thinclient/rootfs/usr/local/sbin/thinclient-faults').read_text(encoding='utf-8')
        body = faults[faults.index('    def report(self, conn, msg'):faults.index('    def report_word(self, conn, raw):')]
        taken = body.index('taken = tcreport.grey_frame()')
        self.assertGreater(body.find("conn.sendall(b'{\"taken\": true}\\n')", taken), taken, 'drawn, then taken')
        self.assertLess(body.index('covered_picture('), body.index('self.reports.take('), 'the words before it is kept')
        self.assertNotIn('looked_frame(', body)
        self.assertNotIn('capture(', body)
        self.assertLessEqual(tccapture.SECONDS, 1.8)

    def test_the_report_gives_none_when_capture_fails(self):
        real = tccapture.capture
        try:
            tccapture.capture = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('x'))
            self.assertIsNone(tcreport.capture())
            self.assertIsNone(tcreport.capture(0.5))
        finally:
            tccapture.capture = real

    def test_the_report_gives_the_frame_no_more_than_the_time_left(self):
        real, asked = tccapture.capture, []
        try:
            tccapture.capture = lambda **k: asked.append(k.get('seconds'))
            tcreport.capture(0.4)
            tcreport.capture(5)
            self.assertIsNone(tcreport.capture(0))
        finally:
            tccapture.capture = real
        self.assertEqual(asked, [0.4, tccapture.SECONDS], 'none asked once no time is left')


if __name__ == '__main__':
    unittest.main()
