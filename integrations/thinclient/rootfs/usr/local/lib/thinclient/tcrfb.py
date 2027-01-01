"""The picture's protocol between wayvnc and the relay during "Get help": view only, and grey boxes painted in
(P198, P347; owner, 26 December 2026; integrations/desktop-client/CONTRACT.md, section 17).

The gate puts this proxy between wayvnc (on its private unix socket, the server) and the relay's connection (the
viewer). It reads RFB 3.8 (RFC 6143) both ways and lets through only what a view needs:

- the opening: both sides must speak `RFB 003.008`; only the security type None is offered and taken (the relay asks
  for no password: the relay's tag and the ERP's attempt before the protocol are the lock); ServerInit's pixel format
  must be true colour, 8, 16 or 32 bits per pixel;
- from the viewer: `SetPixelFormat` (true colour, 8, 16 or 32 bits, and only before the first picture is asked for,
  so that no picture in another format is on its way), `SetEncodings` rewritten to Raw (uncompressed) only, so that the
  grey can be painted into every picture, and `FramebufferUpdateRequest`. `KeyEvent`, `PointerEvent` and
  `ClientCutText` are read and dropped. Any other message ends the view, because its length is not known;
- from wayvnc: `FramebufferUpdate` with Raw rectangles only (any other encoding ends the view), each row painted with
  the cover's boxes (or all grey) while holding `Cover.lock`; `Bell` passes; `ServerCutText` (the person's clipboard)
  is read and dropped; anything else ends the view.
- to the relay, what is covered (section 17, "Exact forms"): an RFB `ServerCutText` with exactly
  `support-covered-v1 all`, `support-covered-v1 part` or `support-covered-v1 none`, sent before the first picture it is
  about: at the start of a `FramebufferUpdate` whose state differs from the last one told (and before the first). Every
  row of that update is painted with the boxes it started with as well as the current ones, so nothing the notice says
  is covered is shown before the next notice; a cover that arrives mid-update still applies to the next row (cover-ok).
  The relay takes these out and passes no `ServerCutText` on.

wayvnc itself runs with `--disable-input`, so even a key that got through would reach nothing (the baseline, owner,
21 December 2026). Nothing of the picture is kept or logged. Written with AI assistance (Claude).
"""
import select
import socket
import struct
import threading

VERSION = b'RFB 003.008\n'
SECURITY_NONE = 1
RAW = 0
OPEN_SECONDS = 10        # each step of the opening waits at most this long
SEND_SECONDS = 30        # a send that cannot go on for this long ends the view (a stalled relay)
NAME_MAX = 4096
ENCODINGS_MAX = 1024
CUT_MAX = 1 << 20        # the longest clipboard text read (and dropped)
SIDE_MAX = 16384         # the largest rectangle side taken
GREY = (0x80, 0x80, 0x80)
COVERED = b'support-covered-v1 '


class Ended(Exception):
    """The view ends; the text says why, for the log (never shown to anyone)."""


def pixel_format(data):
    """The 16 bytes of an RFB pixel format as a dict; Ended when this proxy cannot paint into it."""
    bpp, depth, big, true_colour, rmax, gmax, bmax, rs, gs, bs = struct.unpack('>BBBBHHHBBB3x', data)
    if bpp not in (8, 16, 32) or not true_colour:
        raise Ended('a pixel format this gate cannot paint')
    if any(shift >= bpp for shift in (rs, gs, bs)):
        raise Ended('a pixel format this gate cannot paint')
    return {'bpp': bpp, 'depth': depth, 'big': bool(big), 'max': (rmax, gmax, bmax), 'shift': (rs, gs, bs)}


def grey_pixel(fmt):
    """The flat grey of the boxes in this pixel format."""
    value = 0
    for level, top, shift in zip(GREY, fmt['max'], fmt['shift']):
        value |= ((level * top + 127) // 255) << shift
    size = fmt['bpp'] // 8
    return (value & ((1 << fmt['bpp']) - 1)).to_bytes(size, 'big' if fmt['big'] else 'little')


def covered_message(state):
    """The RFB ServerCutText that tells the relay what is covered ('all', 'part' or 'none')."""
    text = COVERED + state.encode('ascii')
    return struct.pack('>BxxxI', 3, len(text)) + text


def paint_row(row, x, y, width, grey, everything, boxes):
    """One row of a Raw rectangle (it starts at x, on line y, `width` pixels), with the boxes grey."""
    if everything:
        return grey * width
    size = len(grey)
    out = None
    for x0, y0, x1, y1 in boxes:
        if not y0 <= y < y1:
            continue
        a, b = max(x0, x), min(x1, x + width)
        if a >= b:
            continue
        if out is None:
            out = bytearray(row)
        out[(a - x) * size:(b - x) * size] = grey * (b - a)
    return bytes(out) if out is not None else row


class Proxy:
    """One view's picture: `run()` returns why it ended ('closed' when a side closed the connection, else the reason
    the view had to end). `stop()` ends it from another thread."""

    def __init__(self, viewer, screen, cover, open_seconds=OPEN_SECONDS, send_seconds=SEND_SECONDS):
        self.viewer, self.screen, self.cover = viewer, screen, cover
        self.open_seconds = open_seconds
        self.stopped = threading.Event()
        self.reason = ''
        self.fmt = None
        self.asked = False          # a FramebufferUpdateRequest went through
        self.told = ''              # the covered state last told to the relay
        self.started = (True, ())   # the cover an update started with
        self.lock = threading.Lock()
        for sock in (viewer, screen):
            sock.settimeout(send_seconds)

    # ---------- reading and writing ----------

    def _read(self, sock, size, seconds=None):
        """Exactly `size` bytes; Ended when the side closes, the view is stopped or `seconds` pass."""
        data = bytearray()
        waited = 0.0
        while len(data) < size:
            if self.stopped.is_set():
                raise Ended('stopped')
            try:
                ready = select.select([sock], [], [], 0.25)[0]
            except (OSError, ValueError):
                raise Ended('closed') from None
            if not ready:
                waited += 0.25
                if seconds is not None and waited >= seconds:
                    raise Ended('no answer in the opening')
                continue
            try:
                chunk = sock.recv(min(size - len(data), 262144))
            except OSError:
                raise Ended('closed') from None
            if not chunk:
                raise Ended('closed')
            data += chunk
        return bytes(data)

    def _skip(self, sock, size):
        while size > 0:
            size -= len(self._read(sock, min(size, 65536)))

    @staticmethod
    def _send(sock, data):
        try:
            sock.sendall(data)
        except OSError:
            raise Ended('closed') from None

    # ---------- the opening ----------

    def opening(self):
        s, v, t = self.screen, self.viewer, self.open_seconds
        if self._read(s, 12, t) != VERSION:
            raise Ended('the screen does not speak RFB 3.8')
        self._send(v, VERSION)
        if self._read(v, 12, t) != VERSION:
            raise Ended('the viewer does not speak RFB 3.8')
        self._send(s, VERSION)
        count = self._read(s, 1, t)[0]
        if count == 0:
            raise Ended('the screen refused the connection')
        types = self._read(s, count, t)
        if SECURITY_NONE not in types:
            raise Ended('the screen offers no plain connection')
        self._send(v, bytes((1, SECURITY_NONE)))
        if self._read(v, 1, t)[0] != SECURITY_NONE:
            raise Ended('the viewer chose another security type')
        self._send(s, bytes((SECURITY_NONE,)))
        result = self._read(s, 4, t)
        if result != b'\0\0\0\0':
            raise Ended('the screen refused the connection')
        self._send(v, result)
        self._send(s, self._read(v, 1, t))           # ClientInit (shared flag)
        head = self._read(s, 24, t)                   # ServerInit
        self.fmt = pixel_format(head[4:20])
        size = struct.unpack('>I', head[20:24])[0]
        if size > NAME_MAX:
            raise Ended('the screen sent a name too long')
        self._send(v, head + self._read(s, size, t))

    # ---------- the viewer's messages ----------

    def from_viewer(self):
        v, s = self.viewer, self.screen
        while True:
            kind = self._read(v, 1)[0]
            if kind == 0:      # SetPixelFormat
                rest = self._read(v, 19)
                if self.asked:
                    raise Ended('a pixel format after the picture began')
                fmt = pixel_format(rest[3:19])
                with self.lock:
                    self.fmt = fmt
                self._send(s, bytes((0,)) + rest)
            elif kind == 2:    # SetEncodings: Raw only
                count = struct.unpack('>xH', self._read(v, 3))[0]
                if count > ENCODINGS_MAX:
                    raise Ended('too many encodings')
                self._skip(v, 4 * count)
                self._send(s, struct.pack('>BxHi', 2, 1, RAW))
            elif kind == 3:    # FramebufferUpdateRequest
                rest = self._read(v, 9)
                self.asked = True
                self._send(s, bytes((3,)) + rest)
            elif kind == 4:    # KeyEvent: dropped
                self._read(v, 7)
            elif kind == 5:    # PointerEvent: dropped
                self._read(v, 5)
            elif kind == 6:    # ClientCutText: dropped
                size = abs(struct.unpack('>3xi', self._read(v, 7))[0])
                if size > CUT_MAX:
                    raise Ended('a clipboard text too long')
                self._skip(v, size)
            else:
                raise Ended('an unknown message from the viewer')

    # ---------- the screen's messages ----------

    def from_screen(self):
        s, v = self.screen, self.viewer
        while True:
            kind = self._read(s, 1)[0]
            if kind == 0:      # FramebufferUpdate
                count = struct.unpack('>xH', self._read(s, 3))[0]
                with self.cover.lock:
                    everything, boxes = self.cover.current()
                    self.started = (everything, boxes)
                    state = 'all' if everything else ('part' if boxes else 'none')
                    if state != self.told:
                        self._send(v, covered_message(state))
                        self.told = state
                    self._send(v, struct.pack('>BxH', 0, count))
                for _ in range(count):
                    self._rectangle()
            elif kind == 2:    # Bell
                self._send(v, bytes((2,)))
            elif kind == 3:    # ServerCutText: the person's clipboard, dropped
                size = abs(struct.unpack('>3xi', self._read(s, 7))[0])
                if size > CUT_MAX:
                    raise Ended('a clipboard text too long')
                self._skip(s, size)
            else:
                raise Ended('an unknown message from the screen')

    def _rectangle(self):
        s, v = self.screen, self.viewer
        head = self._read(s, 12)
        x, y, w, h, encoding = struct.unpack('>HHHHi', head)
        if encoding != RAW:
            raise Ended('a picture that is not uncompressed')
        if w > SIDE_MAX or h > SIDE_MAX:
            raise Ended('a picture too large')
        with self.lock:
            fmt = self.fmt
        grey = grey_pixel(fmt)
        row_bytes = w * len(grey)
        with self.cover.lock:
            self._send(v, head)
        for line in range(h):
            row = self._read(s, row_bytes) if row_bytes else b''
            with self.cover.lock:
                everything, boxes = self.cover.current()
                was_all, was_boxes = self.started
                self._send(v, paint_row(row, x, y + line, w, grey, everything or was_all, boxes + was_boxes))

    # ---------- the whole view ----------

    def _side(self, fn):
        try:
            fn()
        except Ended as why:
            self._end(str(why))
        except Exception:   # noqa: BLE001 anything unexpected ends the view
            self._end('an error in the gate')

    def _end(self, why):
        with self.lock:
            if not self.reason:
                self.reason = why
        self.stopped.set()

    def run(self):
        try:
            self.opening()
        except Ended as why:
            self._end(str(why))
            return self.reason
        except Exception:   # noqa: BLE001
            self._end('an error in the gate')
            return self.reason
        threads = [threading.Thread(target=self._side, args=(fn,), daemon=True)
                   for fn in (self.from_viewer, self.from_screen)]
        for thread in threads:
            thread.start()
        self.stopped.wait()
        for sock in (self.viewer, self.screen):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for thread in threads:
            thread.join(2)
        return self.reason

    def stop(self, why='stopped'):
        self._end(why)
        for sock in (self.viewer, self.screen):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
