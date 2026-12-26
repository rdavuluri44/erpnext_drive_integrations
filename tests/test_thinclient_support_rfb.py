""""Get help": the picture between wayvnc and the relay (P198, P347; owner, 26 December 2026; CONTRACT.md section 17).
Fake RFB streams on socket pairs: the opening, SetEncodings rewritten to Raw, grey painted into Raw rectangles in every
pixel format, input and clipboard dropped, an unknown message ending the view, `cover-ok` only once no picture without
the boxes can leave, reading the Desk's covers (rounded outwards), and sway's focus (another window, the locked screen,
a window put away count as all). tcrfb and tccover are imported for real from the image's own files.
Written with AI assistance (Claude)."""
import socket
import struct
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'integrations/thinclient/rootfs/usr/local/lib/thinclient'))
import tccover  # noqa: E402
import tcrfb  # noqa: E402

FMT32 = struct.pack('>BBBBHHHBBB3x', 32, 24, 0, 1, 255, 255, 255, 16, 8, 0)
FMT16BE = struct.pack('>BBBBHHHBBB3x', 16, 16, 1, 1, 31, 63, 31, 11, 5, 0)
W, H = 4, 3


def recv_exact(sock, size, seconds=3):
    sock.settimeout(seconds)
    data = b''
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise EOFError(f'closed after {len(data)} of {size} bytes')
        data += chunk
    return data


def closed(sock, seconds=3):
    sock.settimeout(seconds)
    try:
        return sock.recv(1) == b''
    except (ConnectionError, OSError):
        return True


class Pair(unittest.TestCase):
    """A proxy between a fake wayvnc (self.server) and a fake viewer (self.viewer)."""

    def setUp(self):
        self.server, server_proxy = socket.socketpair()
        self.viewer, viewer_proxy = socket.socketpair()
        for s in (self.server, self.viewer, server_proxy, viewer_proxy):
            self.addCleanup(s.close)
        self.cover = tccover.Cover()
        self.proxy = tcrfb.Proxy(viewer_proxy, server_proxy, self.cover, open_seconds=2)
        self.result = {}
        self.notices = []
        self.thread = threading.Thread(target=lambda: self.result.update(reason=self.proxy.run()), daemon=True)
        self.thread.start()

    def tearDown(self):
        self.proxy.stop()
        self.thread.join(3)

    def open(self, fmt=FMT32):
        self.server.sendall(b'RFB 003.008\n')
        self.assertEqual(recv_exact(self.viewer, 12), b'RFB 003.008\n')
        self.viewer.sendall(b'RFB 003.008\n')
        self.assertEqual(recv_exact(self.server, 12), b'RFB 003.008\n')
        self.server.sendall(b'\x02\x13\x01')         # VeNCrypt and None offered
        self.assertEqual(recv_exact(self.viewer, 2), b'\x01\x01', 'only None is offered to the viewer')
        self.viewer.sendall(b'\x01')
        self.assertEqual(recv_exact(self.server, 1), b'\x01')
        self.server.sendall(b'\0\0\0\0')
        self.assertEqual(recv_exact(self.viewer, 4), b'\0\0\0\0')
        self.viewer.sendall(b'\x01')
        self.assertEqual(recv_exact(self.server, 1), b'\x01')
        init = struct.pack('>HH', W, H) + fmt + struct.pack('>I', 6) + b'WayVNC'
        self.server.sendall(init)
        self.assertEqual(recv_exact(self.viewer, len(init)), init)

    def ended(self, why):
        self.thread.join(3)
        self.assertFalse(self.thread.is_alive())
        self.assertEqual(self.result['reason'], why)

    def update(self, pixels, x=0, y=0, w=W, h=H, encoding=0):
        """The screen sends one rectangle; returns what the viewer gets of its pixels."""
        self.server.sendall(struct.pack('>BxH', 0, 1) + struct.pack('>HHHHi', x, y, w, h, encoding) + pixels)
        head = self.notices_then(4 + 12)
        self.assertEqual(head[4:], struct.pack('>HHHHi', x, y, w, h, encoding))
        return recv_exact(self.viewer, len(pixels))

    def notices_then(self, size):
        """The covered notices (ServerCutText) the viewer gets first, kept in self.notices; then `size` bytes."""
        first = recv_exact(self.viewer, 1)
        while first == b'\x03':
            length = struct.unpack('>3xI', recv_exact(self.viewer, 7))[0]
            self.notices.append(recv_exact(self.viewer, length).decode('ascii'))
            first = recv_exact(self.viewer, 1)
        return first + recv_exact(self.viewer, size - 1)


class Opening(Pair):
    def test_the_opening_passes_with_only_none_offered(self):
        self.open()
        self.assertTrue(self.thread.is_alive())

    def test_another_version_ends_the_view(self):
        self.server.sendall(b'RFB 003.003\n')
        self.ended('the screen does not speak RFB 3.8')

    def test_the_viewer_choosing_another_security_type_ends_it(self):
        self.server.sendall(b'RFB 003.008\n')
        recv_exact(self.viewer, 12)
        self.viewer.sendall(b'RFB 003.008\n')
        recv_exact(self.server, 12)
        self.server.sendall(b'\x01\x01')
        recv_exact(self.viewer, 2)
        self.viewer.sendall(b'\x02')
        self.ended('the viewer chose another security type')

    def test_a_colour_map_screen_ends_it(self):
        fmt = struct.pack('>BBBBHHHBBB3x', 8, 8, 0, 0, 0, 0, 0, 0, 0, 0)
        self.server.sendall(b'RFB 003.008\n')
        recv_exact(self.viewer, 12)
        self.viewer.sendall(b'RFB 003.008\n')
        recv_exact(self.server, 12)
        self.server.sendall(b'\x01\x01')
        recv_exact(self.viewer, 2)
        self.viewer.sendall(b'\x01')
        recv_exact(self.server, 1)
        self.server.sendall(b'\0\0\0\0')
        recv_exact(self.viewer, 4)
        self.viewer.sendall(b'\x01')
        recv_exact(self.server, 1)
        self.server.sendall(struct.pack('>HH', W, H) + fmt + struct.pack('>I', 0))
        self.ended('a pixel format this gate cannot paint')


class FromTheViewer(Pair):
    def test_set_encodings_is_rewritten_to_raw_only(self):
        self.open()
        encodings = [16, 7, 1, -223, -239, -308, 0]
        self.viewer.sendall(struct.pack('>BxH', 2, len(encodings)) + struct.pack(f'>{len(encodings)}i', *encodings))
        self.assertEqual(recv_exact(self.server, 8), struct.pack('>BxHi', 2, 1, 0))

    def test_input_and_clipboard_are_dropped_and_the_rest_passes(self):
        self.open()
        self.viewer.sendall(struct.pack('>BBxxI', 4, 1, 0x61))           # KeyEvent "a"
        self.viewer.sendall(struct.pack('>BBHH', 5, 1, 10, 10))          # PointerEvent, a click
        self.viewer.sendall(struct.pack('>BxxxI', 6, 5) + b'rm -r')      # ClientCutText
        self.viewer.sendall(struct.pack('>BxxxI', 6, 0xFFFFFFFC) + b'abcd')  # extended form (negative length)
        request = struct.pack('>BBHHHH', 3, 1, 0, 0, W, H)
        self.viewer.sendall(request)
        self.assertEqual(recv_exact(self.server, 10), request, 'only the update request reached the screen')
        self.server.settimeout(0.3)
        with self.assertRaises(socket.timeout):
            self.server.recv(1)

    def test_set_pixel_format_passes_before_the_first_request_only(self):
        self.open()
        message = b'\x00\0\0\0' + FMT16BE
        self.viewer.sendall(message)
        self.assertEqual(recv_exact(self.server, 20), message)
        self.assertEqual(self.proxy.fmt['bpp'], 16)
        self.viewer.sendall(struct.pack('>BBHHHH', 3, 0, 0, 0, W, H))
        recv_exact(self.server, 10)
        self.viewer.sendall(message)
        self.ended('a pixel format after the picture began')

    def test_a_colour_map_format_from_the_viewer_ends_it(self):
        self.open()
        self.viewer.sendall(b'\x00\0\0\0' + struct.pack('>BBBBHHHBBB3x', 8, 8, 0, 0, 0, 0, 0, 0, 0, 0))
        self.ended('a pixel format this gate cannot paint')

    def test_an_unknown_message_ends_the_view(self):
        self.open()
        self.viewer.sendall(b'\xfc\x00\x00\x00')     # e.g. an extension message: its length is not known here
        self.ended('an unknown message from the viewer')
        self.assertTrue(closed(self.viewer), 'both connections are closed')
        self.assertTrue(closed(self.server))


class FromTheScreen(Pair):
    def white(self, w=W, h=H, size=4):
        return b'\xff' * (w * h * size)

    def test_a_view_starts_all_grey(self):
        self.open()
        got = self.update(self.white())
        grey = tcrfb.grey_pixel(tcrfb.pixel_format(FMT32))
        self.assertEqual(grey, bytes((0x80, 0x80, 0x80, 0)))
        self.assertEqual(got, grey * (W * H))
        self.assertEqual(self.notices, ['support-covered-v1 all'], 'the relay is told before the first picture')
        self.update(self.white())
        self.assertEqual(self.notices, ['support-covered-v1 all'], 'told again only when it changes')

    def test_boxes_are_painted_and_the_rest_is_shown(self):
        self.open()
        self.cover.set(1, False, ((1, 1, 3, 2),))     # x 1..2 on line 1
        got = self.update(self.white())
        grey = tcrfb.grey_pixel(tcrfb.pixel_format(FMT32))
        white = b'\xff' * 4
        rows = [got[i * W * 4:(i + 1) * W * 4] for i in range(H)]
        self.assertEqual(rows[0], white * 4)
        self.assertEqual(rows[1], white + grey * 2 + white)
        self.assertEqual(rows[2], white * 4)
        self.assertEqual(self.notices, ['support-covered-v1 part'])

    def test_boxes_follow_the_rectangles_place(self):
        self.open()
        self.cover.set(1, False, ((0, 0, 2, 3),))
        got = self.update(self.white(w=2, h=1), x=1, y=2, w=2, h=1)
        grey = tcrfb.grey_pixel(tcrfb.pixel_format(FMT32))
        self.assertEqual(got, grey + b'\xff' * 4, 'only screen column 1 is in the box')

    def test_an_empty_list_shows_everything(self):
        self.open()
        self.cover.set(1, False, ())
        self.assertEqual(self.update(self.white()), self.white())
        self.assertEqual(self.notices, ['support-covered-v1 none'])

    def test_the_screens_focus_covers_all_whatever_the_desk_said(self):
        self.open()
        self.cover.set(1, False, ())
        self.cover.force(True)
        grey = tcrfb.grey_pixel(tcrfb.pixel_format(FMT32))
        self.assertEqual(self.update(self.white()), grey * (W * H))
        self.cover.force(False)
        self.assertEqual(self.update(self.white()), self.white())
        self.assertEqual(self.notices, ['support-covered-v1 all', 'support-covered-v1 none'])

    def test_grey_in_a_16_bit_big_endian_format(self):
        self.open()
        self.viewer.sendall(b'\x00\0\0\0' + FMT16BE)
        recv_exact(self.server, 20)
        time.sleep(0.1)
        got = self.update(b'\xff' * (W * H * 2))
        value = (16 << 11) | (32 << 5) | 16
        self.assertEqual(got, value.to_bytes(2, 'big') * (W * H))

    def test_a_compressed_rectangle_ends_the_view(self):
        self.open()
        self.server.sendall(struct.pack('>BxH', 0, 1) + struct.pack('>HHHHi', 0, 0, W, H, 16))   # ZRLE
        self.ended('a picture that is not uncompressed')

    def test_the_persons_clipboard_is_dropped_and_a_bell_passes(self):
        self.open()
        self.server.sendall(struct.pack('>BxxxI', 3, 6) + b'abcdef')
        self.server.sendall(b'\x02')
        self.assertEqual(recv_exact(self.viewer, 1), b'\x02', 'the clipboard never reached the viewer')

    def test_an_unknown_message_from_the_screen_ends_the_view(self):
        self.open()
        self.server.sendall(b'\x96')
        self.ended('an unknown message from the screen')


class CoverOrder(Pair):
    def test_cover_ok_waits_for_the_row_being_sent_and_every_later_row_has_the_boxes(self):
        """A rectangle arrives in two parts; a cover set between them applies to the second part, and set() returns
        (the ok may go) only once the painter can no longer send a row without it."""
        self.open()
        self.cover.set(1, False, ())
        self.server.sendall(struct.pack('>BxH', 0, 1) + struct.pack('>HHHHi', 0, 0, W, H, 0) + b'\xff' * (W * 4))
        first = self.notices_then(16 + W * 4)
        self.assertEqual(self.notices, ['support-covered-v1 none'])
        self.assertEqual(first[16:], b'\xff' * (W * 4), 'the first row went out before the cover')
        done = threading.Event()
        threading.Thread(target=lambda: (self.cover.set(2, True, ()), done.set()), daemon=True).start()
        self.assertTrue(done.wait(2), 'the ok is fast while the painter waits for the screen')
        self.server.sendall(b'\xff' * (W * 4 * 2))
        rest = recv_exact(self.viewer, W * 4 * 2)
        grey = tcrfb.grey_pixel(tcrfb.pixel_format(FMT32))
        self.assertEqual(rest, grey * (W * 2), 'every row after the ok carries the new cover')

    def test_a_cover_lifted_mid_update_keeps_the_old_boxes_until_the_next_notice(self):
        self.open()
        self.server.sendall(struct.pack('>BxH', 0, 1) + struct.pack('>HHHHi', 0, 0, W, H, 0) + b'\xff' * (W * 4))
        grey = tcrfb.grey_pixel(tcrfb.pixel_format(FMT32))
        self.assertEqual(self.notices_then(16 + W * 4)[16:], grey * W)
        self.assertEqual(self.notices, ['support-covered-v1 all'])
        self.assertTrue(self.cover.set(1, False, ()))
        self.server.sendall(b'\xff' * (W * 4 * 2))
        self.assertEqual(recv_exact(self.viewer, W * 4 * 2), grey * (W * 2), 'the relay was told "all" for this update')
        self.assertEqual(self.update(b'\xff' * (W * H * 4)), b'\xff' * (W * H * 4))
        self.assertEqual(self.notices, ['support-covered-v1 all', 'support-covered-v1 none'])

    def test_the_notice_is_exactly_the_contracts_text(self):
        for state in ('all', 'part', 'none'):
            text = ('support-covered-v1 ' + state).encode()
            self.assertEqual(tcrfb.covered_message(state), struct.pack('>BxxxI', 3, len(text)) + text)

    def test_set_waits_while_a_row_is_being_painted(self):
        self.cover.set(1, False, ())
        order = []
        with self.cover.lock:            # the painter holds the lock for one row
            t = threading.Thread(target=lambda: (self.cover.set(2, True, ()), order.append('ok')), daemon=True)
            t.start()
            time.sleep(0.1)
            order.append('row sent')
        t.join(2)
        self.assertEqual(order, ['row sent', 'ok'])
        self.assertFalse(self.cover.set(2, False, ()), 'an old seq is not applied')


class ReadingCovers(unittest.TestCase):
    def test_rounded_outwards_and_checked(self):
        self.assertEqual(tccover.read_cover({'seq': 3, 'all': False, 'boxes': [[1.5, 2.2, 3.1, 0.5]]}),
                         (3, False, ((1, 2, 5, 3),)))
        self.assertEqual(tccover.read_cover({'seq': 4, 'all': True, 'boxes': [[0, 0, 1, 1]]}), (4, True, ()))
        self.assertEqual(tccover.read_cover({'seq': 5, 'boxes': []}), (5, False, ()))
        self.assertEqual(tccover.read_cover({'seq': 6, 'boxes': [[0, 0, 0, 5]]}), (6, False, ()), 'an empty box')
        for bad in ({'all': True}, {'seq': -1, 'all': True}, {'seq': True, 'all': True}, {'seq': 1, 'all': 'yes'},
                    {'seq': 1, 'boxes': [[0, 0, 1]]}, {'seq': 1, 'boxes': [[0, 0, -1, 1]]},
                    {'seq': 1, 'boxes': [[0, 0, float('nan'), 1]]}, {'seq': 1, 'boxes': [[0, 0, 1, 1]] * 33},
                    {'seq': 1, 'boxes': [['0', 0, 1, 1]]}, {'seq': 1, 'boxes': {}}, 'x'):
            self.assertIsNone(tccover.read_cover(bad), bad)
        self.assertEqual(len(tccover.read_cover({'seq': 1, 'boxes': [[0, 0, 1, 1]] * 32})[2]), 32)

    def test_the_state_and_its_changes(self):
        seen = []
        cover = tccover.Cover(seen.append)
        self.assertEqual(cover.state(), 'all')
        cover.set(1, False, ((0, 0, 1, 1),))
        cover.set(2, False, ())
        cover.force(True)
        cover.force(False)
        cover.cover_all()
        self.assertEqual(seen, ['part', 'none', 'all', 'none', 'all'])


def tree(*views):
    return {'id': 1, 'type': 'root', 'nodes': [{'id': 2, 'type': 'output', 'nodes': [
        {'id': 3, 'type': 'workspace', 'name': 'desk', 'nodes': [v for v in views if not v.get('_float')],
         'floating_nodes': [v for v in views if v.get('_float')]}]}]}


def view(cid, pid, visible=True, focused=False, floating=False):
    return {'id': cid, 'pid': pid, 'visible': visible, 'focused': focused, '_float': floating, 'nodes': []}


UIDS = {100: 1000, 101: 1000, 200: 2000, 300: 3000}


class Focus(unittest.TestCase):
    def alone(self, t, locked=None):
        return tccover.desk_alone(t, 1000, locked, uid_fn=UIDS.get)

    def test_the_desk_alone_with_the_keyboard_shows_the_desks_boxes(self):
        self.assertTrue(self.alone(tree(view(10, 100, focused=True))))

    def test_another_window_the_lock_or_a_window_put_away_count_as_all(self):
        self.assertFalse(self.alone(tree(view(10, 100), view(11, 200, focused=True, floating=True))), 'the Web window')
        self.assertFalse(self.alone(tree(view(10, 100, focused=True), view(11, 200, floating=True))),
                         'another window shown over the Desk, even without the keyboard')
        self.assertFalse(self.alone(tree(view(10, 100, focused=True), view(11, 101))), 'a page the Desk opened')
        self.assertFalse(self.alone(tree(view(10, 100, focused=True)), locked=0), 'the locked screen')
        self.assertFalse(self.alone(tree(view(10, 100, visible=False))), 'the Desk put away')
        self.assertFalse(self.alone(tree(view(10, 100, focused=False))), 'nothing has the keyboard')
        self.assertFalse(self.alone(tree(view(11, 300, focused=True))), 'no Desk window')
        self.assertFalse(self.alone(None))
        self.assertFalse(self.alone({'nodes': 'x'}))
        self.assertTrue(self.alone(tree(view(10, 100, focused=True), view(11, 200, visible=False))),
                        'a Web window hidden in the scratchpad is not on the screen')

    def test_the_watch_follows_the_screen_and_covers_all_when_sway_does_not_answer(self):
        cover = tccover.Cover()
        cover.set(1, False, ())

        class Ipc:
            def __init__(self, t):
                self.t = t

            def request(self, kind, payload=''):
                return self.t if kind == 4 else {'success': True}

            def wait(self, seconds):
                time.sleep(seconds)
                return False

            def receive(self):
                return 0, {}

            def close(self):
                pass

        screen = {'tree': tree(view(10, 100, focused=True))}
        watch = tccover.FocusWatch(cover, 1000, lambda: Ipc(screen['tree']), lambda: None, uid_fn=UIDS.get, poll=0.05)
        self.assertEqual(cover.state(), 'none')
        watch.start()
        self.addCleanup(watch.stop)
        for _ in range(60):
            if watch.looks:
                break
            time.sleep(0.02)
        time.sleep(0.1)
        self.assertEqual(cover.state(), 'none', 'the Desk alone: its own boxes count')
        screen['tree'] = tree(view(10, 100), view(11, 200, focused=True, floating=True))
        time.sleep(0.3)
        self.assertEqual(cover.state(), 'all', 'another window: all')

        def broken():
            raise OSError('no sway')
        watch2 = tccover.FocusWatch(tccover.Cover(), 1000, broken, lambda: None, uid_fn=UIDS.get, poll=0.05)
        watch2.cover.set(1, False, ())
        self.assertFalse(watch2.look())
        self.assertEqual(watch2.cover.state(), 'all', 'sway does not answer: all')


class PaintRow(unittest.TestCase):
    def test_paint_row(self):
        g = b'G'
        self.assertEqual(tcrfb.paint_row(b'abcd', 10, 5, 4, g, False, ((11, 5, 13, 6),)), b'aGGd')
        self.assertEqual(tcrfb.paint_row(b'abcd', 10, 5, 4, g, False, ((11, 6, 13, 7),)), b'abcd', 'another line')
        self.assertEqual(tcrfb.paint_row(b'abcd', 10, 5, 4, g, False, ((0, 0, 100, 100),)), b'GGGG')
        self.assertEqual(tcrfb.paint_row(b'abcd', 10, 5, 4, g, True, ()), b'GGGG')
        self.assertEqual(tcrfb.paint_row(b'abcd', 10, 5, 4, g, False, ((-5, 0, 11, 9), (13, 0, 99, 9))), b'GbcG')


if __name__ == '__main__':
    unittest.main()
