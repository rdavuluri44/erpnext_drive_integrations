"""The name and the time over the Web window (owner, 27 December 2026: "yes, add the name on the screen", recorded as
"name and time faintly over the whole Desk on both clients"; the same evening the owner named the Web window part of
it; the ERP's side: integrations/desktop-client/CONTRACT.md section 16, "Name and time over the outside window").

The Desk draws "Ravi Kumar · 27 Dec 2026 · 14:30" faintly over its own page (www/place_holder.html, NAME-ON-SCREEN).
The Web window lies above the Desk, so the thin client draws the same line over it, in a layer of its own:

- **Where it is drawn:** a wlr-layer-shell surface on sway's overlay layer, above every window, placed exactly over the
  Web window's area (under the Desk bar). Its input region is empty, so every click, scroll and key goes to the window
  under it, and it never takes the keyboard. It is drawn by its own small program (thinclient-web-mark) as the kiosk
  user on sway's main socket. Never inside a page: no outside website's page holds it, so no website can read it; the
  Web browser's own Wayland socket (tcwayland, its security context) has no screen capture and no layer-shell at all.
- **When:** while the Web window is on the screen, someone is signed in to Work, the ERP gave a name, and the screen is
  not locked. A Desk menu or dialog hides the Web window (the Desk then draws its own line), and the mark with it.
- **The data:** web_sites_api.mark_for_pc, asked with the Work session's ticket exactly as tcblocked sends its own, at
  each Work session start and about every minute while the Web browser runs. {ok, name, strength 1..3, now}; name
  null (switched off), any other 403 (an account switched off, a ticket not of ours) or 404 (an ERP without the call):
  nothing is drawn. While the person is still signed in on the PC, the last line is kept and its time goes on when
  the ERP cannot say: 403 `tc_session_ended` (the ERP counts the session as ended, for example after 30 minutes
  without hearing from it during a network cut), 500 `failed`, 429, any 5xx, no network (the ERP side, 27 December
  2026: remove the line only at the sign-out or when the answer is name null). The time is counted on from the
  server's `now` with the monotonic clock: the PC's own clock is never read for it. It is shown in the PC's time zone,
  as the Desk does.
- **The look,** as the Desk's: the line repeated at a slant (-20 degrees) in a tile of (its width + 260) by the larger
  of 360 and (its width x 0.342 + 170) pixels, two lines per tile; 16 px, bold; dark letters with a light edge; strength
  1 faint (opacity 0.07, the starting value), 2 middle (0.13), 3 strong (0.22). Picture B (owner, 28 December 2026,
  "good", then "build all of it, with picture B"): fewer lines than the tile of 27 December 2026 ((width + 60) by 210),
  fainter, and the name without the mail address in brackets (`without_mail`), the same as the Desk and the Windows
  client's outside window. A strength the ERP does not send, or sends out of range, is 1.
- **A narrow window** (28 December 2026, the Desk's and the Windows client's rule; the Desk's nameSize, nameFit,
  nameHalves and nameTile, ported here with the same numbers): one whole name is always to be read; on a usual window
  nothing changes. W and H are the Web window's area. Where a whole name (its slanted box: half width 0.47 x L + 4.8,
  half height 0.171 x L + 13.2, L the line's width at 16 px) stands in the area with the picture at 0,0, nothing
  changes; else the picture is shifted so that its first name lies in the middle. Does the box not fit the area, the
  line stands in two (the name above "date · time": the same line split, no new words), with the same rule again; does
  that not fit either, everything is made smaller by k = 0.98 x the smaller of W / box width and H / box height, at
  least 0.3. Drawn anew whenever the area changes. The font is the image's own DejaVu Sans Bold (fonts-dejavu-core), read here with the
  standard library only (no new package): a small TrueType reader and an anti-aliased fill.
- **Never logged:** the name never goes into a log line, a file or the support report; it lives in two processes'
  memory only.

Written with AI assistance (Claude).
"""
import json
import math
import os
import re
import struct
import threading
import time
import urllib.error
import urllib.request

API = '/api/method/erpnext_drive_integrations.thinclient_sessions.web_sites_api.mark_for_pc'
ASK_SECONDS = 60            # about every minute while the Web browser runs (and at each Work session start)
NAME_MAX = 80               # the ERP sends 60 characters at most; anything longer is cut here
STRENGTH_DEFAULT = 1        # picture B (owner, 28 December 2026): faint, when the ERP sends no strength of its own
OPACITY = {1: 0.07, 2: 0.13, 3: 0.22}       # the Desk's own values (place_holder.html, nameTile)
FONT_PX = 16                # the Desk's 600 16px system-ui, in CSS pixels (times the screen's scale)
# Picture B's tile (owner, 28 December 2026), in CSS pixels: width + TILE_PAD wide, the larger of TILE_HEIGHT_MIN and
# width * TILE_HEIGHT_PER_WIDTH + TILE_HEIGHT_PAD high (each part rounded up as the Desk's Math.ceil). Replaces
# (width + 60) by 210 of 27 December 2026.
TILE_PAD = 260
TILE_HEIGHT_MIN, TILE_HEIGHT_PER_WIDTH, TILE_HEIGHT_PAD = 360, 0.342, 170
# A narrow window (28 December 2026; the Desk's nameSize, nameFit, nameTile): two lines make the tile this much higher,
# their baselines stand this far above and below the name's point; the slanted box of a name; the smallest scale.
TWO_LINES_EXTRA = 20
TWO_LINES_UP, TWO_LINES_DOWN = 5, 15
BOX_PER_LENGTH = (0.47, 0.171)          # the box's half width and half height per pixel of the line
BOX_LINE = {False: 14, True: 20}        # one line, two lines: their height, turned by BOX_TURN
BOX_TURN = (0.342, 0.94)                # sin and cos of the -20 degrees
FIT_SHRINK, FIT_MIN = 0.98, 0.3
ANGLE = -20.0               # degrees, as the Desk's rotate(-20)
EDGE_PX = 1.25              # half the Desk's stroke-width 2.5: the light edge outside the letters
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
FONTS = ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
         '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
         '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
RESPAWN_SECONDS = 10        # a drawing program that ended is started again at most this often
SERVER_TIME_MIN = 1_500_000_000     # a server time before 2017 is no time of ours
# The ERP's refusals after which the last line of the same Work session stays (CONTRACT section 16; the ERP side,
# 27 December 2026): the session ended or not known there while the PC still has it signed in, something broke there.
KEEP_ERRORS = ('tc_session_ended', 'failed', 'ws_unavailable')


def log(text):
    print(text, flush=True)


# ---------- the line ----------

def without_mail(text):
    """The name without a mail address in brackets at its end (picture B, owner, 28 December 2026: the name without the
    bracketed mail address): "Ravi Kumar (ravi@example.com)" -> "Ravi Kumar". Only brackets holding an "@" at the end
    go, and only when a name stays before them; anything else is left as it is."""
    match = re.search(r'\s*\([^()]*@[^()]*\)$', text)
    if match and text[:match.start()].strip():
        return text[:match.start()].rstrip()
    return text


def clean_name(name):
    """The name as it is drawn: control characters as spaces, trimmed, without a mail address in brackets at its end,
    NAME_MAX characters at most; None when empty."""
    if not isinstance(name, str):
        return None
    text = ''.join(' ' if (ord(c) < 32 or 127 <= ord(c) < 160) else c for c in name).strip()
    return without_mail(text)[:NAME_MAX] or None


def line(name, seconds, localtime=time.localtime):
    """"Ravi Kumar · 27 Dec 2026 · 14:30": the server's time `seconds` in the PC's time zone (the Desk's nameText)."""
    t = localtime(int(seconds))
    return f'{name} \u00b7 {t.tm_mday} {MONTHS[t.tm_mon - 1]} {t.tm_year} \u00b7 {t.tm_hour:02d}:{t.tm_min:02d}'


# ---------- the data from the ERP ----------

def error_of(data):
    """The `error` of a refusal (Frappe wraps it in "message"), or ''."""
    message = data.get('message') if isinstance(data, dict) else None
    error = message.get('error') if isinstance(message, dict) else None
    return error if isinstance(error, str) else ''


def read_answer(data):
    """The ERP's answer (Frappe wraps it in "message"): ('on', {name, strength, now}), ('off', None), or ('retry', None)
    for a refusal after which the last line stays (KEEP_ERRORS)."""
    message = data.get('message') if isinstance(data, dict) else None
    if isinstance(message, dict) and message.get('ok') is False and error_of(data) in KEEP_ERRORS:
        return 'retry', None
    if not isinstance(message, dict) or message.get('ok') is not True:
        return 'off', None
    name = clean_name(message.get('name'))
    now = message.get('now')
    if name is None or isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now) or \
            now < SERVER_TIME_MIN:
        return 'off', None          # switched off, or no server time to count on from: nothing is drawn
    strength = message.get('strength')
    if isinstance(strength, bool) or strength not in OPACITY:
        strength = STRENGTH_DEFAULT
    return 'on', {'name': name, 'strength': strength, 'now': float(now)}


def fetch(origin, ticket, timeout=10, opener=None):
    """One question to the ERP, with the Work session's ticket (as tcblocked.post sends its own): ('on', data),
    ('off', None) for "draw nothing" (switched off, a 403 other than `tc_session_ended`, 404, any other refusal), or
    ('retry', None): the last line of the same Work session stays (403 `tc_session_ended`, 500 `failed`, 429, any 5xx,
    no answer)."""
    if not origin or not ticket:
        return 'retry', None
    body = json.dumps({'ticket': ticket}).encode('utf-8')
    request = urllib.request.Request(origin + API, data=body, method='POST',
                                     headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as answer:
            data = json.loads(answer.read(65536).decode('utf-8') or '{}')
    except urllib.error.HTTPError as exc:
        if exc.code == 429 or exc.code >= 500:
            return 'retry', None
        try:
            refusal = json.loads(exc.read(65536).decode('utf-8') or '{}')
        except (OSError, ValueError, AttributeError):
            refusal = {}
        return ('retry', None) if exc.code == 403 and error_of(refusal) in KEEP_ERRORS else ('off', None)
    except (OSError, ValueError):
        return 'retry', None
    return read_answer(data)


class Mark:
    """thinclient-web-ctl's record of the line: asked at each Work session start and about every minute while the Web
    browser runs; forgotten at the sign-out. The server's time is counted on with the monotonic clock."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.session = None         # the Work session the data belongs to
        self.data = None            # {'name', 'strength', 'now', 'at' (monotonic), 'serial'}
        self.asked = None           # when the ERP was last asked (monotonic)
        self.serial = 0
        self.state = None           # 'on', 'off' or None: the last answer, for the log (never the name)

    def forget(self):
        with self.lock:
            self.session = self.data = self.asked = None

    def round(self, work, origin, browser, fetcher=fetch):
        """One round (every few seconds): `work` is thinclient-profile-ctl's "work-ticket" answer ({} when nobody is
        signed in to Work). Returns True when the ERP was asked."""
        work = work if isinstance(work, dict) else {}
        sid, ticket = work.get('session_id'), work.get('ticket')
        with self.lock:
            if not sid or not ticket:
                self.session = self.data = self.asked = None       # signed out: nothing more is asked or drawn
                return False
            if sid != self.session:
                self.session, self.data, self.asked = sid, None, None   # a new Work session: asked at once
            now = self.clock()
            if self.asked is not None and not (browser and now - self.asked >= ASK_SECONDS):
                return False
            self.asked = now
        result, data = fetcher(origin, ticket)
        with self.lock:
            if self.session != sid:
                return True             # signed out or another session meanwhile: this answer is not used
            if result == 'on':
                self.serial += 1
                self.data = dict(data, at=self.clock(), serial=self.serial)
            elif result == 'off':
                self.data = None
            if result != 'retry' and result != self.state:
                log(f"name on the screen: {'on, strength ' + str(data['strength']) if result == 'on' else 'off'}")
            if result != 'retry':
                self.state = result
        return True

    def current(self):
        """{name, strength, now (the server's time now), serial}, or None when nothing is to be drawn."""
        with self.lock:
            if not self.data:
                return None
            d = self.data
            return {'name': d['name'], 'strength': d['strength'], 'now': d['now'] + (self.clock() - d['at']),
                    'serial': d['serial']}


def screen_locked():
    """The session lock is on (thinclient-lock): the line is not drawn over the lock screen."""
    try:
        import tclock
        return tclock.locked_pid() is not None
    except ImportError:
        return False


# ---------- the drawing program, from thinclient-web-ctl ----------

class Overlay:
    """thinclient-web-ctl's side of thinclient-web-mark: started (as the kiosk user) while there is a line and a Web
    browser, told on its standard input what to draw and whether it is shown, stopped when either goes. `spawn()`
    returns a Popen with a text stdin, or None."""

    def __init__(self, spawn, clock=time.monotonic):
        self.spawn, self.clock = spawn, clock
        self.proc = None
        self.sent = None
        self.started = None
        self.lock = threading.Lock()

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def update(self, state):
        """state: None (no drawing program), or {name, strength, now, serial, top, show}."""
        with self.lock:
            if state is None:
                self._stop()
                return
            if self.proc is not None and self.proc.poll() is not None:
                log(f'name on the screen: the drawing program ended (exit {self.proc.returncode})')
                self.proc = None
            if self.proc is None:
                if self.spawn is None or (self.started is not None and
                                          self.clock() - self.started < RESPAWN_SECONDS):
                    return
                self.started = self.clock()
                try:
                    self.proc = self.spawn()
                except (OSError, ValueError) as exc:
                    log(f'name on the screen: the drawing program did not start ({type(exc).__name__})')
                    self.proc = None
                self.sent = None
                if self.proc is None:
                    return
            key = (state['serial'], state['name'], state['strength'], state['top'], bool(state['show']))
            if key == self.sent:
                return
            message = {'name': state['name'], 'strength': state['strength'], 'now': state['now'],
                       'top': state['top'], 'show': bool(state['show'])}
            try:
                self.proc.stdin.write(json.dumps(message) + '\n')
                self.proc.stdin.flush()
                self.sent = key
            except (OSError, ValueError):
                self._stop()

    def _stop(self):
        proc, self.proc, self.sent = self.proc, None, None
        if proc is None:
            return
        for step in (lambda: proc.stdin.close(), proc.terminate):
            try:
                step()
            except (OSError, ValueError):
                pass
        threading.Thread(target=proc.wait, daemon=True).start()    # reaped in the background, never waited for here


# ---------- the font: a small TrueType reader ----------

class FontError(ValueError):
    """Not a TrueType font this reader can use."""


class Font:
    """Just enough of a TrueType font (glyf outlines) to draw a line of text: the character map (formats 4 and 12),
    the advances, and simple and composite glyphs. Kerning and hinting are left out."""

    def __init__(self, data):
        self.data = data
        try:
            count = struct.unpack_from('>H', data, 4)[0]
            self.tables = {}
            for i in range(count):
                tag, _sum, offset, length = struct.unpack_from('>4sIII', data, 12 + 16 * i)
                self.tables[tag.decode('latin-1')] = (offset, length)
            for need in ('head', 'maxp', 'hhea', 'hmtx', 'loca', 'glyf', 'cmap'):
                if need not in self.tables:
                    raise FontError(f'no {need} table')
            head = self.tables['head'][0]
            self.units = struct.unpack_from('>H', data, head + 18)[0] or 2048
            self.long_loca = struct.unpack_from('>h', data, head + 50)[0] == 1
            self.glyphs = struct.unpack_from('>H', data, self.tables['maxp'][0] + 4)[0]
            self.metrics = struct.unpack_from('>H', data, self.tables['hhea'][0] + 34)[0]
            self.cmap = self._cmap()
        except struct.error:
            raise FontError('the font file is cut short') from None
        self.cache = {}

    @classmethod
    def load(cls, paths=FONTS):
        for path in paths:
            try:
                with open(path, 'rb') as handle:
                    return cls(handle.read())
            except (OSError, FontError):
                continue
        raise FontError('no font found')

    def _cmap(self):
        base = self.tables['cmap'][0]
        _version, count = struct.unpack_from('>HH', self.data, base)
        best = {}
        for i in range(count):
            platform, encoding, offset = struct.unpack_from('>HHI', self.data, base + 4 + 8 * i)
            fmt = struct.unpack_from('>H', self.data, base + offset)[0]
            rank = {(3, 10, 12): 0, (0, 4, 12): 1, (3, 1, 4): 2, (0, 3, 4): 3}.get((platform, encoding, fmt))
            if rank is None and platform == 0 and fmt in (4, 12):
                rank = 4
            if rank is not None and rank not in best:
                best[rank] = (fmt, base + offset)
        if not best:
            raise FontError('no Unicode character map')
        return best[min(best)]

    def glyph_index(self, code):
        fmt, at = self.cmap
        d = self.data
        if fmt == 12:
            groups = struct.unpack_from('>I', d, at + 12)[0]
            lo, hi = 0, groups - 1
            while lo <= hi:
                mid = (lo + hi) // 2
                start, end, glyph = struct.unpack_from('>III', d, at + 16 + 12 * mid)
                if code < start:
                    hi = mid - 1
                elif code > end:
                    lo = mid + 1
                else:
                    return glyph + code - start
            return 0
        if code > 0xffff:
            return 0
        segs = struct.unpack_from('>H', d, at + 6)[0] // 2
        ends, starts = at + 14, at + 16 + 2 * segs
        deltas, ranges = starts + 2 * segs, starts + 4 * segs
        for i in range(segs):
            end = struct.unpack_from('>H', d, ends + 2 * i)[0]
            if code > end:
                continue
            start = struct.unpack_from('>H', d, starts + 2 * i)[0]
            if code < start:
                return 0
            delta = struct.unpack_from('>h', d, deltas + 2 * i)[0]
            offset = struct.unpack_from('>H', d, ranges + 2 * i)[0]
            if offset == 0:
                return (code + delta) & 0xffff
            glyph = struct.unpack_from('>H', d, ranges + 2 * i + offset + 2 * (code - start))[0]
            return (glyph + delta) & 0xffff if glyph else 0
        return 0

    def advance(self, glyph):
        at = self.tables['hmtx'][0] + 4 * min(glyph, self.metrics - 1)
        return struct.unpack_from('>H', self.data, at)[0]

    def _glyph_range(self, glyph):
        if not 0 <= glyph < self.glyphs:
            return None
        loca = self.tables['loca'][0]
        if self.long_loca:
            start, end = struct.unpack_from('>II', self.data, loca + 4 * glyph)
        else:
            start, end = (2 * v for v in struct.unpack_from('>HH', self.data, loca + 2 * glyph))
        if end <= start:
            return None
        return self.tables['glyf'][0] + start

    def contours(self, glyph, depth=0):
        """The glyph's outline in font units: a list of contours, each a list of (x, y, on_curve)."""
        if glyph in self.cache:
            return self.cache[glyph]
        at = self._glyph_range(glyph)
        out = []
        if at is not None and depth < 8:
            n = struct.unpack_from('>h', self.data, at)[0]
            out = self._simple(at, n) if n >= 0 else self._composite(at, depth)
        self.cache[glyph] = out
        return out

    def _simple(self, at, n):
        d = self.data
        p = at + 10
        ends = struct.unpack_from(f'>{n}H', d, p)
        p += 2 * n
        p += 2 + struct.unpack_from('>H', d, p)[0]          # the instructions are skipped
        total = ends[-1] + 1 if n else 0
        flags = []
        while len(flags) < total:
            f = d[p]
            p += 1
            flags.append(f)
            if f & 8:
                repeat = d[p]
                p += 1
                flags.extend([f] * repeat)
        flags = flags[:total]

        def coords(short, same):
            nonlocal p
            out, v = [], 0
            for f in flags:
                if f & short:
                    step = d[p]
                    p += 1
                    v += step if f & same else -step
                elif not f & same:
                    v += struct.unpack_from('>h', d, p)[0]
                    p += 2
                out.append(v)
            return out
        xs = coords(2, 16)
        ys = coords(4, 32)
        contours, start = [], 0
        for end in ends:
            contours.append([(xs[i], ys[i], bool(flags[i] & 1)) for i in range(start, end + 1)])
            start = end + 1
        return contours

    def _composite(self, at, depth):
        d = self.data
        p = at + 10
        out = []
        while True:
            flags, glyph = struct.unpack_from('>HH', d, p)
            p += 4
            if flags & 1:
                a, b = struct.unpack_from('>hh', d, p)
                p += 4
            else:
                a, b = struct.unpack_from('>bb', d, p)
                p += 2
            dx, dy = (a, b) if flags & 2 else (0, 0)       # anchor points (not offsets) are not used by our fonts
            xx, xy, yx, yy = 1.0, 0.0, 0.0, 1.0
            if flags & 8:
                xx = yy = struct.unpack_from('>h', d, p)[0] / 16384
                p += 2
            elif flags & 0x40:
                xx, yy = (v / 16384 for v in struct.unpack_from('>hh', d, p))
                p += 4
            elif flags & 0x80:
                xx, xy, yx, yy = (v / 16384 for v in struct.unpack_from('>hhhh', d, p))
                p += 8
            for contour in self.contours(glyph, depth + 1):
                out.append([(x * xx + y * yx + dx, x * xy + y * yy + dy, on) for x, y, on in contour])
            if not flags & 0x20:
                return out

    def layout(self, text):
        """[(glyph, x)] in font units from the line's start, and the line's width."""
        out, x = [], 0
        for ch in text:
            glyph = self.glyph_index(ord(ch))
            out.append((glyph, x))
            x += self.advance(glyph)
        return out, x


# ---------- drawing ----------

def _flatten(contour):
    """A TrueType contour (quadratic curves, implied points between two off-curve points) as a closed polygon."""
    n = len(contour)
    if n < 2:
        return []
    pts = list(contour)
    start = next((i for i, p in enumerate(pts) if p[2]), None)
    if start is None:           # no point on the curve: begin at the middle of the first two
        a, b = pts[0], pts[1]
        pts.insert(0, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, True))
        start = 0
    pts = pts[start:] + pts[:start]
    poly = [(pts[0][0], pts[0][1])]
    prev = pts[0]
    ctrl = None
    for p in pts[1:] + [pts[0]]:
        if p[2]:
            if ctrl is None:
                poly.append((p[0], p[1]))
            else:
                poly.extend(_quad(prev, ctrl, p))
                ctrl = None
            prev = p
        else:
            if ctrl is not None:
                mid = ((ctrl[0] + p[0]) / 2, (ctrl[1] + p[1]) / 2, True)
                poly.extend(_quad(prev, ctrl, mid))
                prev = mid
            ctrl = p
    return poly


def _quad(a, c, b, steps=6):
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        u = 1 - t
        out.append((u * u * a[0] + 2 * u * t * c[0] + t * t * b[0], u * u * a[1] + 2 * u * t * c[1] + t * t * b[1]))
    return out


def text_edges(font, text, size, cx, cy, angle=ANGLE):
    """The edges (x0, y0, x1, y1) of the line drawn `size` pixels high, centred on (cx, cy) on its baseline, turned
    by `angle` degrees (screen y down; the Desk's text-anchor middle and rotate)."""
    glyphs, width = font.layout(text)
    k = size / font.units
    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    left = -width / 2
    edges = []
    for glyph, x0 in glyphs:
        for contour in font.contours(glyph):
            poly = _flatten(contour)
            pts = []
            for x, y in poly:
                px, py = (left + x0 + x) * k, -y * k
                pts.append((cx + px * cos - py * sin, cy + px * sin + py * cos))
            for i in range(len(pts)):
                a, b = pts[i - 1], pts[i]
                if a[1] != b[1]:
                    edges.append((a[0], a[1], b[0], b[1]))
    return edges


def rasterize(edges, width, height, samples=4):
    """Coverage 0..1 of each pixel (rows of floats), non-zero winding, `samples` lines per pixel row with exact
    horizontal coverage. Anything outside the width and height is cut off."""
    cov = [[0.0] * width for _ in range(height)]
    prepared = []
    for x0, y0, x1, y1 in edges:
        if y0 == y1:
            continue                # a level edge crosses no line of samples
        wind = 1
        if y0 > y1:
            x0, y0, x1, y1, wind = x1, y1, x0, y0, -1
        if y1 <= 0 or y0 >= height:
            continue
        prepared.append((y0, y1, x0, (x1 - x0) / (y1 - y0), wind))
    prepared.sort()
    weight = 1.0 / samples
    active, nxt = [], 0
    for row in range(height):
        acc = cov[row]
        for s in range(samples):
            y = row + (s + 0.5) * weight
            while nxt < len(prepared) and prepared[nxt][0] <= y:
                active.append(prepared[nxt])
                nxt += 1
            active = [e for e in active if e[1] > y]
            if not active:
                continue
            xs = sorted((e[2] + (y - e[0]) * e[3], e[4]) for e in active)
            wind = 0
            for k in range(len(xs) - 1):
                wind += xs[k][1]
                if wind:
                    a, b = max(xs[k][0], 0.0), min(xs[k + 1][0], float(width))
                    if b <= a:
                        continue
                    ia, ib = int(a), int(b)
                    if ia == ib:
                        acc[ia] += (b - a) * weight
                        continue
                    acc[ia] += (ia + 1 - a) * weight
                    for px in range(ia + 1, ib):
                        acc[px] += weight
                    if ib < width:
                        acc[ib] += (b - ib) * weight
    for row in cov:
        for i, v in enumerate(row):
            if v > 1.0:
                row[i] = 1.0
    return cov


def _dilate(cov, passes):
    """Each pass: every pixel takes the largest of its 3 by 3 neighbours, wrapping at the tile's sides (the tile
    repeats)."""
    for _ in range(passes):
        cov = [list(map(max, r[-1:] + r[:-1], r, r[1:] + r[:1])) for r in cov]
        cov = [list(map(max, up, r, down)) for up, r, down in zip(cov[-1:] + cov[:-1], cov, cov[1:] + cov[:1])]
    return cov


def name_size(width, two=False):
    """The Desk's nameSize: the tile for a line `width` CSS pixels wide, (w, h) in CSS pixels (w = ceil(width) + 260,
    h = max(360, ceil(width * 0.342) + 170), and 20 more for two lines)."""
    return (int(math.ceil(width)) + TILE_PAD,
            max(TILE_HEIGHT_MIN, int(math.ceil(width * TILE_HEIGHT_PER_WIDTH)) + TILE_HEIGHT_PAD) +
            (TWO_LINES_EXTRA if two else 0))


def tile_size(width):
    """Picture B's tile for one line `width` CSS pixels wide: (w, h) in CSS pixels, the Desk's and the Windows client's
    numbers (w = ceil(width) + 260, h = max(360, ceil(width * 0.342) + 170))."""
    return name_size(width, False)


def _js_round(value):
    """JavaScript's Math.round: halves go up."""
    return int(math.floor(value + 0.5))


def _box(length, two, scale):
    """The Desk's box(): the half width and half height of a name's slanted box."""
    line = BOX_LINE[bool(two)] * scale
    return length * BOX_PER_LENGTH[0] + line * BOX_TURN[0], length * BOX_PER_LENGTH[1] + line * BOX_TURN[1]


def _sees(at, step, reach, size):
    """The Desk's sees(): one of the names at `at`, `at + step`, ... stands whole within 0..size."""
    x = at
    while x <= size - reach:
        if x >= reach:
            return True
        x += step
    return False


def name_fit(one, half, width, height):
    """The Desk's nameFit (28 December 2026): one whole name always to be read on a narrow window. `one`: the whole
    line's width, `half`: the wider of its two halves (the name; the date and time), at 16 px; width, height: the area,
    all in CSS pixels. {two, scale, width (the tile's line width), x, y (the picture's offset)}."""
    def put(length, two, scale):
        w, h = name_size(length, two)
        a, b = _box(length, two, scale)
        if any(_sees(w * q / 4, w, a, width) and _sees(h * q / 4, h, b, height) for q in (1, 3)):
            return {'two': two, 'scale': scale, 'width': length, 'x': 0, 'y': 0}
        if 2 * a <= width and 2 * b <= height:
            return {'two': two, 'scale': scale, 'width': length, 'x': _js_round(width / 2 - w / 4),
                    'y': _js_round(height / 2 - h / 4)}
        return None
    a, b = _box(half, True, 1)
    k = max(FIT_MIN, min(1, width / (2 * a), height / (2 * b)) * FIT_SHRINK)
    return (put(one, False, 1) or put(half, True, 1) or put(half * k, True, k) or
            {'two': True, 'scale': k, 'width': half * k, 'x': 0, 'y': 0})


def halves(text):
    """The Desk's nameHalves: the line in two, the name above "date · time" (a line break in place of the first
    " · " before the date); a line without a date stays as it is."""
    return re.sub(r' \u00b7 (?=\d+ \w{3} \d+ \u00b7 \d\d:\d\d$)', '\n', text, count=1, flags=re.ASCII)


def text_width(font, text):
    """The line's width at 16 px, in CSS pixels."""
    return font.layout(text)[1] * FONT_PX / font.units


def picture(font, text, strength, scale=1, area=None):
    """The tile and its offset in the screen's pixels for the line `text` over an area of `area` (width, height) CSS
    pixels: the Desk's paint() with nameFit. Without an area: one line, at 0,0."""
    if not area:
        return tile(font, text, strength, scale), (0, 0)
    both = halves(text)
    fit = name_fit(text_width(font, text), max(text_width(font, s) for s in both.split('\n')), area[0], area[1])
    return tile(font, both if fit['two'] else text, strength, scale, fit), (fit['x'] * scale, fit['y'] * scale)


def tile(font, text, strength, scale=1, fit=None):
    """One tile of the pattern in the screen's pixels: (width, height, rows), each row width*4 bytes of premultiplied
    ARGB8888 (little-endian B, G, R, A), the line twice, repeated without a seam (the Desk's nameTile). At scale 1
    exactly name_size(); at a larger scale, each part times the scale. `text` may hold a line break (two lines: the
    first 5 px above the name's point, the second 15 px below, turned together); `fit` (name_fit) gives the tile's line
    width and the scale of the letters."""
    k = fit['scale'] if fit else 1

    def px(n):
        return math.floor(n * k * 100 + 0.5) / 100      # the Desk's px(): times the scale, two decimals
    lines = text.split('\n')
    two = len(lines) > 1
    size = px(FONT_PX) * scale
    w0, h0 = name_size(fit['width'] if fit else text_width(font, text), two)
    w, h = w0 * scale, h0 * scale
    turn = math.radians(ANGLE)
    shifts = (-px(TWO_LINES_UP) * scale, px(TWO_LINES_DOWN) * scale) if two else (0,)
    edges = []
    for ox in (-w, 0, w):
        for oy in (-h, 0, h):
            for ax, ay in ((w / 4, h / 4), (w * 3 / 4, h * 3 / 4)):
                for line_text, dy in zip(lines, shifts):
                    # each line's point, turned about the name's point with the group (the Desk's <g transform>)
                    cx, cy = ox + ax - dy * math.sin(turn), oy + ay + dy * math.cos(turn)
                    part = text_edges(font, line_text, size, cx, cy)
                    if not part:
                        continue
                    xs = [v for e in part for v in (e[0], e[2])]
                    ys = [v for e in part for v in (e[1], e[3])]
                    if max(xs) < 0 or min(xs) > w or max(ys) < 0 or min(ys) > h:
                        continue
                    edges += part
    fill = rasterize(edges, w, h)
    edge = _dilate(fill, max(1, int(round(px(EDGE_PX * 2) / 2 * scale))))
    alpha = OPACITY.get(strength, OPACITY[STRENGTH_DEFAULT])
    rows = []
    for frow, erow in zip(fill, edge):
        out = bytearray(4 * w)
        for i, (f, e) in enumerate(zip(frow, erow)):
            if e <= 0.0:
                continue
            light = e * (1.0 - f)           # the light edge shows where the dark letter does not cover it
            a = int(round(255 * alpha * (f + light)))
            c = int(round(255 * alpha * light))
            out[4 * i:4 * i + 4] = bytes((c, c, c, a))
        rows.append(bytes(out))
    return w, h, rows


def fill_screen(pattern, width, height, offset=(0, 0)):
    """The whole surface (width by height pixels) covered with the tile, its top left corner at `offset` (the Desk's
    background-position; 0,0 its top left corner), repeated every way."""
    w, h, rows = pattern
    ox, oy = int(offset[0]) % w, int(offset[1]) % h
    start = (w - ox) % w
    times = (start + width) // w + 2
    wide = [(r * times)[4 * start:4 * (start + width)] for r in rows]
    return b''.join(wide[(y - oy) % h] for y in range(height))
