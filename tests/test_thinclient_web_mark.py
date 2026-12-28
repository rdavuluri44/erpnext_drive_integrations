"""The name and the time over the thin client's Web window (owner, 27 December 2026: "yes, add the name on the screen";
the Web window is part of it). tcmark (the ERP's answer, the line, the font, the drawing), thinclient-web-mark (the
layer of our own: its Wayland requests, faked at the wire) and thinclient-web-ctl's side (when it is drawn) are
imported for real; only the ERP, sway and the child process are faked. The look on a real thin client is not checked
here. Written with AI assistance (Claude)."""
import importlib.machinery
import importlib.util
import io
import json
import os
import struct
import sys
import tempfile
import time
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ.setdefault('TC_WEB_NEVER', str(ROOT / 'tests/fixtures/thinclient_web_never.json'))
import tcblocked  # noqa: E402
import tcmark  # noqa: E402
import tcsession  # noqa: E402
import tcsettings  # noqa: E402
import tcwindow  # noqa: E402

NAME = 'Ravi Kumar'
NOW = 1798362600.0          # 27 December 2026, 09:10 UTC


def load(name, path):
    os.environ['THINCLIENT_LIB'] = str(LIB)
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


mark_prog = load('thinclient_web_mark', RFS / 'usr/local/sbin/thinclient-web-mark')
ctl_mod = load('thinclient_web_ctl_mark', RFS / 'usr/local/sbin/thinclient-web-ctl')


# ---------- a tiny TrueType font, made here ----------

def tiny_font():
    """Four glyphs in 1000 units: 0 empty, 1 a square ('A'), 2 the square moved 200 to the right (a composite, 'B'),
    3 a round shape of four off-curve points only ('C')."""
    def simple(points, flags):
        xs, ys, px, py = b'', b'', 0, 0
        for x, y in points:
            xs += struct.pack('>h', x - px)
            ys += struct.pack('>h', y - py)
            px, py = x, y
        return (struct.pack('>hhhhh', 1, 0, 0, 1000, 1000) + struct.pack('>H', len(points) - 1) + struct.pack('>H', 0)
                + bytes(flags) + xs + ys)
    square = simple([(0, 0), (1000, 0), (1000, 1000), (0, 1000)], [1, 1, 1, 1])
    round_ = simple([(500, 0), (1000, 500), (500, 1000), (0, 500)], [0, 0, 0, 0])
    composite = struct.pack('>hhhhh', -1, 200, 0, 1200, 1000) + struct.pack('>HHhh', 3, 1, 200, 0)
    glyphs = [b'', square, composite, round_]
    glyf, loca = b'', [0]
    for g in glyphs:
        g += b'\0' * (-len(g) % 4)
        glyf += g
        loca.append(len(glyf))
    head = struct.pack('>IIIIHH', 0x10000, 0, 0, 0x5F0F3CF5, 0, 1000) + b'\0' * 16 + \
        struct.pack('>hhhhHHhhh', 0, 0, 1200, 1000, 0, 8, 2, 1, 0)
    maxp = struct.pack('>IH', 0x5000, 4)
    hhea = struct.pack('>I', 0x10000) + b'\0' * 30 + struct.pack('>H', 4)
    hmtx = b''.join(struct.pack('>Hh', 1000, 0) for _ in glyphs)
    segs = 2
    sub = struct.pack('>HHHHHHH', 4, 16 + 8 * segs, 0, 2 * segs, 2, 0, 0)
    sub += struct.pack('>HH', 67, 0xFFFF) + b'\0\0' + struct.pack('>HH', 65, 0xFFFF) + \
        struct.pack('>hh', 1 - 65, 1) + struct.pack('>HH', 0, 0)
    cmap = struct.pack('>HH', 0, 1) + struct.pack('>HHI', 3, 1, 12) + sub
    tables = {'cmap': cmap, 'glyf': glyf, 'head': head, 'hhea': hhea, 'hmtx': hmtx,
              'loca': b''.join(struct.pack('>I', v) for v in loca), 'maxp': maxp}
    out = struct.pack('>IHHHH', 0x10000, len(tables), 0, 0, 0)
    offset = 12 + 16 * len(tables)
    body = b''
    for tag, data in sorted(tables.items()):
        out += struct.pack('>4sIII', tag.encode(), 0, offset + len(body), len(data))
        body += data + b'\0' * (-len(data) % 4)
    return tcmark.Font(out + body)


FONT = tiny_font()


# ---------- the line and the ERP ----------

class Line(unittest.TestCase):
    def test_the_desks_format_in_the_pcs_time_zone(self):
        self.assertEqual(tcmark.line(NAME, NOW, time.gmtime), 'Ravi Kumar \u00b7 27 Dec 2026 \u00b7 09:10')
        self.assertEqual(tcmark.line(NAME, NOW + 4 * 3600 + 59, time.gmtime)[-5:], '13:10')

    def test_names_are_cleaned_and_cut(self):
        self.assertEqual(tcmark.clean_name(' Ravi\nKumar\x07 '), 'Ravi Kumar')
        self.assertEqual(len(tcmark.clean_name('x' * 300)), tcmark.NAME_MAX)
        for bad in (None, '', '   ', 5, ['a']):
            self.assertIsNone(tcmark.clean_name(bad))


class Answer:
    def __init__(self, data):
        self.data = json.dumps(data).encode()

    def read(self, _n):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def refused(code, error):
    """An ERP refusal as Frappe sends it: the status, and {"message": {ok: false, error}} in the body."""
    body = json.dumps({'message': {'ok': False, 'error': error, 'message': 'x'}}).encode()
    return urllib.error.HTTPError('u', code, 'x', {}, io.BytesIO(body))


class Fetch(unittest.TestCase):
    def ask(self, answer):
        seen = []

        def opener(request, timeout):
            seen.append(request)
            if isinstance(answer, Exception):
                raise answer
            return Answer(answer)
        return tcmark.fetch('https://desk.example.com', 'T1', opener=opener), seen

    def test_the_ticket_is_sent_as_the_blocked_report_sends_it(self):
        (result, data), seen = self.ask({'message': {'ok': True, 'name': NAME, 'strength': 3, 'now': NOW}})
        self.assertEqual((result, data), ('on', {'name': NAME, 'strength': 3, 'now': NOW}))
        self.assertEqual(seen[0].full_url, 'https://desk.example.com/api/method/erpnext_drive_integrations.'
                                           'thinclient_sessions.web_sites_api.mark_for_pc')
        self.assertEqual(seen[0].get_method(), 'POST')
        self.assertEqual(json.loads(seen[0].data), {'ticket': 'T1'})
        self.assertEqual(seen[0].get_header('Content-type'), 'application/json')

    def test_nothing_is_drawn_when_the_erp_says_so(self):
        for answer in ({'message': {'ok': True, 'name': None}}, {'message': {'ok': False}}, {'message': 'x'}, {},
                       {'message': {'ok': True, 'name': NAME}},                    # no server time: never the PC's
                       {'message': {'ok': True, 'name': NAME, 'now': 'soon'}},
                       {'message': {'ok': True, 'name': NAME, 'now': 1000}}):
            self.assertEqual(self.ask(answer)[0], ('off', None), answer)
        for code in (400, 401, 403, 404, 410):
            error = urllib.error.HTTPError('u', code, 'x', {}, None)
            self.assertEqual(self.ask(error)[0], ('off', None), code)
        for refusal in ('tc_bad_ticket', 'tc_old_ticket', 'ws_not_work'):     # an account switched off and the like
            self.assertEqual(self.ask(refused(403, refusal))[0], ('off', None), refusal)
        self.assertEqual(self.ask(refused(404, 'tc_session_ended'))[0], ('off', None))

    def test_no_answer_waits_for_the_next_round(self):
        for error in (urllib.error.HTTPError('u', 429, 'x', {}, None), urllib.error.HTTPError('u', 502, 'x', {}, None),
                      urllib.error.URLError('down'), OSError('reset'),
                      refused(403, 'tc_session_ended'),        # the ERP counts the session as ended (30 minutes unheard)
                      refused(500, 'failed'), refused(503, 'ws_unavailable')):
            self.assertEqual(self.ask(error)[0], ('retry', None), error)
        for error in ('tc_session_ended', 'failed'):            # the same refusals in a plain answer
            self.assertEqual(self.ask({'message': {'ok': False, 'error': error}})[0], ('retry', None), error)
        self.assertEqual(tcmark.fetch('', 'T1'), ('retry', None))
        self.assertEqual(tcmark.fetch('https://desk.example.com', ''), ('retry', None))

    def test_a_strength_out_of_range_is_faint(self):
        # picture B (owner, 28 December 2026): a strength nobody chose is 1, faint; one the ERP sends stays
        for strength in (0, 4, '2', True, None):
            (_r, data), _ = self.ask({'message': {'ok': True, 'name': NAME, 'strength': strength, 'now': NOW}})
            self.assertEqual(data['strength'], 1)
        for strength in (1, 2, 3):
            (_r, data), _ = self.ask({'message': {'ok': True, 'name': NAME, 'strength': strength, 'now': NOW}})
            self.assertEqual(data['strength'], strength)


class Clock:
    def __init__(self, now=100.0):
        self.now = now

    def __call__(self):
        return self.now


class MarkRounds(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.mark = tcmark.Mark(self.clock)
        self.asked = []
        self.answer = ('on', {'name': NAME, 'strength': 2, 'now': NOW})

    def fetcher(self, origin, ticket):
        self.asked.append(ticket)
        return self.answer

    def round(self, work, browser=True):
        with redirect_stdout(io.StringIO()) as out:
            asked = self.mark.round(work, 'https://desk.example.com', browser, self.fetcher)
        self.assertNotIn(NAME, out.getvalue())          # the name is never in a log line
        return asked

    def test_asked_at_the_session_start_then_about_every_minute_while_the_browser_runs(self):
        work = {'session_id': 's1', 'ticket': 'T1'}
        self.assertTrue(self.round(work, browser=False))            # at the Work session's start
        self.assertFalse(self.round(work, browser=False))
        self.clock.now += 300
        self.assertFalse(self.round(work, browser=False))           # no Web browser: not asked again
        self.assertTrue(self.round(work))                            # the Web browser runs: asked again
        self.clock.now += 59
        self.assertFalse(self.round(work))
        self.clock.now += 1
        self.assertTrue(self.round(work))
        self.assertEqual(self.asked, ['T1'] * 3)
        self.assertTrue(self.round({'session_id': 's2', 'ticket': 'T2'}))     # a new session: at once
        self.assertEqual(self.asked[-1], 'T2')

    def test_the_time_counts_on_from_the_servers_now(self):
        self.round({'session_id': 's1', 'ticket': 'T1'})
        self.clock.now += 125
        current = self.mark.current()
        self.assertEqual((current['name'], current['strength'], current['now']), (NAME, 2, NOW + 125))

    def test_sign_out_and_off_forget_the_name(self):
        work = {'session_id': 's1', 'ticket': 'T1'}
        self.round(work)
        self.round({})                                               # signed out
        self.assertIsNone(self.mark.current())
        self.round(work)
        self.assertIsNotNone(self.mark.current())
        self.answer = ('off', None)
        self.clock.now += 60
        self.round(work)
        self.assertIsNone(self.mark.current())
        self.mark.forget()
        self.assertIsNone(self.mark.session)

    def test_no_answer_keeps_the_last_line_of_the_same_session(self):
        work = {'session_id': 's1', 'ticket': 'T1'}
        self.round(work)
        self.answer = ('retry', None)          # 403 tc_session_ended, 500 failed, 429, 5xx, no network
        for _ in range(40):                    # for as long as the PC keeps the person signed in (a network cut)
            self.clock.now += 60
            self.round(work)
        current = self.mark.current()
        self.assertEqual((current['name'], current['now']), (NAME, NOW + 40 * 60))   # the time still going on
        self.round({'session_id': 's2', 'ticket': 'T2'})             # another session: the old name never stays
        self.assertIsNone(self.mark.current())


# ---------- the font and the drawing ----------

class Drawing(unittest.TestCase):
    def test_the_font_reader(self):
        self.assertEqual([FONT.glyph_index(ord(c)) for c in 'ABCD'], [1, 2, 3, 0])
        self.assertEqual(FONT.advance(1), 1000)
        self.assertEqual(FONT.contours(1), [[(0, 0, True), (1000, 0, True), (1000, 1000, True), (0, 1000, True)]])
        self.assertEqual(FONT.contours(2)[0][0][:2], (200, 0))       # the composite, moved
        self.assertEqual(len(tcmark._flatten(FONT.contours(3)[0])), 1 + 4 * 6)    # off-curve points only
        glyphs, width = FONT.layout('AB')
        self.assertEqual((glyphs, width), ([(1, 0), (2, 1000)], 2000))
        with self.assertRaises(tcmark.FontError):
            tcmark.Font(b'\0' * 12)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(tcmark.FontError):
                tcmark.Font.load([os.path.join(tmp, 'none.ttf')])

    def test_the_fill_is_exact_and_smooth(self):
        edges = [(2.5, 1, 7.5, 1), (7.5, 1, 7.5, 5), (7.5, 5, 2.5, 5), (2.5, 5, 2.5, 1)]
        cov = tcmark.rasterize(edges, 10, 6)
        self.assertAlmostEqual(cov[2][4], 1.0)
        self.assertAlmostEqual(cov[2][2], 0.5)       # half the pixel
        self.assertAlmostEqual(cov[2][7], 0.5)
        self.assertEqual(cov[0][4], 0.0)
        self.assertEqual(cov[2][0], 0.0)
        self.assertEqual(tcmark.rasterize(edges + [(20, 1, 30, 9)], 10, 6), cov)   # outside: cut off

    def test_a_letter_turned_as_the_desks(self):
        edges = tcmark.text_edges(FONT, 'A', 10, 50, 50, angle=0)
        xs, ys = [e[0] for e in edges], [e[1] for e in edges]
        self.assertEqual((min(xs), max(xs), min(ys), max(ys)), (45, 55, 40, 50))   # centred, on the baseline
        turned = tcmark.text_edges(FONT, 'A', 10, 50, 50)
        self.assertLess(min(e[1] for e in turned), 40)                             # -20 degrees: the right side up

    def test_the_tile_repeats_and_is_faint(self):
        alphas = {}
        for strength in (1, 2, 3):
            w, h, rows = tcmark.tile(FONT, 'ABC', strength)
            self.assertEqual((w, h), (16 * 3 + 260, 360))          # picture B (28 December 2026)
            self.assertEqual({len(r) for r in rows}, {4 * w})
            pixels = [rows[y][x:x + 4] for y in range(h) for x in range(0, 4 * w, 4)]
            self.assertTrue(all(p[0] == p[1] == p[2] and p[0] <= p[3] for p in pixels))   # grey, premultiplied
            alphas[strength] = max(p[3] for p in pixels)
            self.assertLessEqual(alphas[strength], round(255 * tcmark.OPACITY[strength]))
            self.assertTrue(any(p[3] and p[0] for p in pixels))       # the light edge
            self.assertTrue(any(p[3] and not p[0] for p in pixels))   # the dark letter
        self.assertLess(alphas[1], alphas[2])
        self.assertLess(alphas[2], alphas[3])
        self.assertEqual(tcmark.tile(FONT, 'ABC', 2, scale=2)[:2], (2 * (16 * 3 + 260), 720))

    def test_the_whole_screen_from_the_tile(self):
        pattern = (2, 2, [bytes([1, 1, 1, 1, 2, 2, 2, 2]), bytes([3, 3, 3, 3, 4, 4, 4, 4])])
        screen = tcmark.fill_screen(pattern, 3, 3)
        self.assertEqual(len(screen), 3 * 3 * 4)
        self.assertEqual(screen[:12], bytes([1] * 4 + [2] * 4 + [1] * 4))
        self.assertEqual(screen[24:28], bytes([1] * 4))


# ---------- the drawing program and its layer ----------

def decode(data):
    """The requests in a sent chunk: [(object, opcode, payload)]."""
    out = []
    while data:
        obj, word = struct.unpack_from('=II', data)
        size = word >> 16
        out.append((obj, word & 0xffff, data[8:size]))
        data = data[size:]
    return out


def event(obj, opcode, payload=b''):
    return obj, opcode, payload


def global_event(registry, name, interface, version):
    return event(registry, 0, struct.pack('=I', name) + mark_prog._string(interface) + struct.pack('=I', version))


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


class LayerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wire = FakeWire()
        self.files = []

        def make_file(size):
            fd = os.open(os.path.join(self.tmp.name, f'f{len(self.files)}'), os.O_RDWR | os.O_CREAT)
            mem = Memory(size)
            self.files.append(mem)
            return fd, mem
        self.layer = mark_prog.Layer(self.wire, make_file)
        self.layer.start()
        reg = self.layer.registry
        for i, (iface, version) in enumerate((('wl_compositor', 6), ('wl_shm', 2), ('zwlr_layer_shell_v1', 4),
                                              ('wl_output', 4), ('wp_security_context_manager_v1', 1))):
            self.layer.event(*global_event(reg, i + 1, iface, version))
        self.assertEqual(self.layer.event(self.layer.pending_sync, 0, b""), 'synced')
        self.assertTrue(self.layer.ready())
        self.output = next(iter(self.layer.outputs))

    def test_a_layer_above_the_windows_that_takes_no_input(self):
        self.layer.show(44)
        surface, layer = self.layer.surface, self.layer.layer
        reqs = self.wire.requests()
        region = [struct.unpack('=I', p)[0] for o, op, p in reqs if o == self.layer.compositor and op == 1][0]
        self.assertEqual([op for o, op, _p in reqs if o == region], [0])       # never added to: empty, then gone
        self.assertIn((surface, 5, struct.pack('=I', region)), reqs)           # set_input_region (empty)
        get = [p for o, op, p in reqs if o == self.layer.shell and op == 0][0]
        self.assertEqual(struct.unpack_from('=IIII', get), (layer, surface, 0, mark_prog.OVERLAY))
        self.assertIn(b'thinclient-mark', get)
        mine = {op: p for o, op, p in reqs if o == layer}
        self.assertEqual(struct.unpack('=I', mine[1])[0], 15)                    # every side
        self.assertEqual(struct.unpack('=i', mine[2])[0], -1)
        self.assertEqual(struct.unpack('=iiii', mine[3]), (44, 0, 0, 0))        # under the Desk bar
        self.assertEqual(struct.unpack('=I', mine[4])[0], 0)                     # never the keyboard
        self.assertNotIn(4, [op for o, op, _p in reqs if o == surface])          # no opaque region
        # only what it needs is bound: never the security context, never a window of its own (xdg_wm_base)
        binds = b''.join(p for o, op, p in reqs if o == self.layer.registry and op == 0)
        for interface in (b'wl_compositor', b'wl_shm', b'zwlr_layer_shell_v1', b'wl_output'):
            self.assertIn(interface, binds)
        self.assertNotIn(b'wp_security_context', binds)
        self.assertNotIn(b'xdg_wm_base', binds)

    def test_drawn_at_the_screens_scale_after_its_size_is_known(self):
        self.layer.event(self.output, 3, struct.pack('=i', 2))
        self.layer.show(44)
        self.assertFalse(self.layer.draw((1, 1, [b'\0\0\0\0'])))                  # no size yet
        what = self.layer.event(self.layer.layer, 0, struct.pack('=III', 7, 100, 50))
        self.assertEqual(what, 'configure')
        self.assertIn((self.layer.layer, 6, struct.pack('=I', 7)), self.wire.requests())   # ack_configure
        self.assertTrue(self.layer.draw((1, 1, [bytes([9, 9, 9, 20])])))
        pool = [p for o, op, p in self.wire.requests(self.layer.shm) if op == 0][0]
        self.assertEqual(struct.unpack('=Ii', pool)[1], 200 * 100 * 4)
        self.assertEqual(len(self.wire.fds), 1)
        self.assertEqual(self.files[0][:4], bytes([9, 9, 9, 20]))
        first = self.layer.buffer
        self.layer.draw((1, 1, [bytes([9, 9, 9, 20])]))
        self.assertIn((first, 0, b''), self.wire.requests())                      # the picture before goes
        self.layer.hide()
        self.assertFalse(self.layer.mapped())

    def test_no_layer_shell_draws_nothing(self):
        layer = mark_prog.Layer(FakeWire())
        layer.start()
        layer.event(*global_event(layer.registry, 1, 'wl_compositor', 6))
        with redirect_stderr(io.StringIO()):
            self.assertFalse(layer.ready())

    def test_a_protocol_error_stops_the_program(self):
        payload = struct.pack('=II', 5, 1) + mark_prog._string('bad')
        with self.assertRaises(mark_prog.WireError):
            self.layer.event(1, 0, payload)


class FakeSock:
    def __init__(self, chunks):
        self.chunks = list(chunks)

    def recv(self, _n):
        return self.chunks.pop(0) if self.chunks else b''


class WireTests(unittest.TestCase):
    def test_events_split_across_reads(self):
        one = struct.pack('=II', 7, (12 << 16) | 0) + struct.pack('=I', 5)
        two = struct.pack('=II', 9, (8 << 16) | 1)
        wire = mark_prog.Wire(FakeSock([one[:5], one[5:] + two, b'']))
        self.assertEqual(wire.read(), [])
        self.assertEqual(wire.read(), [(7, 0, struct.pack('=I', 5)), (9, 1, b'')])
        with self.assertRaises(mark_prog.WireError):
            wire.read()                                      # sway went away


class ProgramTests(LayerTests):
    def program(self):
        self.clock = Clock(1000.0)
        return mark_prog.Program(self.layer, FONT, monotonic=self.clock, localtime=time.gmtime)

    def configure(self, w=200, h=100):
        layer_id = self.layer.layer
        return self.layer.event(layer_id, 0, struct.pack('=III', 1, w, h))

    def test_shown_hidden_and_a_new_minute(self):
        program = self.program()
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            program.take(json.dumps({'name': NAME, 'strength': 2, 'now': NOW, 'top': 44, 'show': False}))
            self.assertFalse(self.layer.mapped())
            program.take(json.dumps({'name': NAME, 'strength': 2, 'now': NOW, 'top': 44, 'show': True}))
            self.assertTrue(self.layer.mapped())
            program.on_event(self.configure())
            self.assertEqual(len(self.files), 1)
            self.assertEqual(program.pattern_key[0], 'Ravi Kumar \u00b7 27 Dec 2026 \u00b7 09:10')
            self.assertAlmostEqual(program.seconds_to_minute(), 60.05)
            self.clock.now += 61
            program.apply()
            self.assertEqual(program.pattern_key[0][-5:], '09:11')
            self.assertEqual(len(self.files), 2)
            program.apply()
            self.assertEqual(len(self.files), 2)                  # the same minute: not drawn again
            program.take(json.dumps({'name': NAME, 'strength': 2, 'now': NOW, 'top': 44, 'show': False}))
            self.assertFalse(self.layer.mapped())
            self.assertIsNone(program.seconds_to_minute())
        self.assertNotIn(NAME, out.getvalue())

    def test_without_a_server_time_or_a_name_nothing_is_drawn(self):
        program = self.program()
        for msg in ({'name': NAME, 'strength': 2, 'top': 44, 'show': True},
                    {'name': None, 'now': NOW, 'top': 44, 'show': True}, 'not json', [1]):
            program.take(json.dumps(msg) if not isinstance(msg, str) else msg)
            self.assertFalse(self.layer.mapped(), msg)

    def test_the_desk_bar_moves(self):
        program = self.program()
        program.take(json.dumps({'name': NAME, 'now': NOW, 'top': 44, 'show': True}))
        program.take(json.dumps({'name': NAME, 'now': NOW, 'top': 60, 'show': True}))
        margins = [struct.unpack('=iiii', p)[0] for o, op, p in self.wire.requests(self.layer.layer) if op == 3]
        self.assertEqual(margins, [44, 60])
        program.take(json.dumps({'name': NAME, 'now': NOW, 'top': 9999, 'show': True}))
        self.assertEqual(self.layer.top, mark_prog.TOP_MAX)


# ---------- thinclient-web-ctl: when it is drawn ----------

class FakeProc:
    def __init__(self):
        self.stdin = io.StringIO()
        self.lines, self.returncode, self.terminated = [], None, False
        self.stdin.close = lambda: None

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def wait(self):
        return self.returncode

    def messages(self):
        return [json.loads(l) for l in self.stdin.getvalue().splitlines()]


class User:
    def __init__(self, uid):
        self.pw_uid, self.pw_gid, self.pw_dir = uid, 0, '/home/kiosk'


class FakeSystem:
    def __init__(self, uid):
        self.web, self.kiosk = User(uid), User(uid + 1)
        self.active, self.procs = False, []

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

    def spawn_mark(self):
        proc = FakeProc()
        self.procs.append(proc)
        return proc


class FakeWindow(tcwindow.Compositor):
    name, supports_web = 'fake', True

    def __init__(self):
        self.front = 'desk'

    def show_desk(self):
        self.front = 'desk'

    def show_web(self, top=None):
        self.front = 'web'

    def web_shown(self):
        return self.front == 'web'

    def area(self):
        return (52, 1280, 700)

    def sandbox_socket(self, path, gid):
        read_end, write_end = os.pipe()
        os.close(read_end)
        return write_end


class WebCtl(unittest.TestCase):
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
        self.ctl = ctl_mod.Ctl(self.system, self.window, session=str(base / 'session'),
                               settings_path=str(settings_path), web_uid=owner, web_gid=group)
        self.locked = False
        self.ctl.mark_locked = lambda: self.locked
        self.out = io.StringIO()
        self.enterContext(redirect_stdout(self.out))
        self.ctl.mark.round({'session_id': 's1', 'ticket': 'T1'}, 'https://desk.example.com', False,
                            lambda o, t: ('on', {'name': NAME, 'strength': 2, 'now': NOW}))

    def tearDown(self):
        self.assertNotIn(NAME, self.out.getvalue())        # never in thinclient-web-ctl's log

    def test_drawn_only_while_the_web_window_is_on_the_screen(self):
        self.ctl.mark_sync()
        self.assertEqual(self.system.procs, [])             # no Web browser: no drawing program
        self.ctl.show()
        proc = self.system.procs[0]
        last = proc.messages()[-1]
        self.assertEqual((last['name'], last['strength'], last['top'], last['show']), (NAME, 2, 52, True))
        self.assertAlmostEqual(last['now'], NOW, delta=5)
        self.ctl.dispatch(self.system.kiosk.pw_uid, {'verb': 'desk', 'args': {}}, None)   # another app, a Desk menu
        self.ctl.mark_sync()
        self.assertFalse(proc.messages()[-1]['show'])
        self.assertFalse(proc.terminated)                   # kept, so it comes back at once
        self.ctl.show()
        self.assertTrue(proc.messages()[-1]['show'])
        self.locked = True
        self.ctl.mark_sync()
        self.assertFalse(proc.messages()[-1]['show'])       # never over the lock screen
        self.assertEqual(len(self.system.procs), 1)

    def test_the_sign_out_ends_it_and_forgets_the_name(self):
        self.ctl.show()
        proc = self.system.procs[0]
        self.ctl.dispatch(self.system.kiosk.pw_uid, {'verb': 'end', 'args': {}}, None)
        self.assertTrue(proc.terminated)
        self.assertIsNone(self.ctl.mark.current())
        self.ctl.show()
        self.assertEqual(len(self.system.procs), 1)         # nothing more after the sign-out

    def test_switched_off_by_the_erp(self):
        clock = Clock(0.0)
        self.ctl.mark = tcmark.Mark(clock)
        work = {'session_id': 's1', 'ticket': 'T1'}
        self.ctl.mark.round(work, 'https://desk.example.com', False,
                            lambda o, t: ('on', {'name': NAME, 'strength': 3, 'now': NOW}))
        self.ctl.show()
        proc = self.system.procs[0]
        self.assertEqual(proc.messages()[-1]['strength'], 3)
        clock.now += tcmark.ASK_SECONDS
        self.ctl.mark.round(work, 'https://desk.example.com', True, lambda o, t: ('off', None))
        self.ctl.mark_sync()
        self.assertTrue(proc.terminated)

    def test_a_round_with_nobody_signed_in(self):
        self.ctl.show()
        proc = self.system.procs[0]
        self.ctl.mark_round({}, 'https://desk.example.com')
        self.assertTrue(proc.terminated)

    def test_a_program_that_ended_is_started_again_but_not_in_a_loop(self):
        clock = Clock(0.0)
        self.ctl.mark_overlay.clock = clock
        self.ctl.show()
        self.system.procs[0].returncode = 3
        self.ctl.mark_sync()
        self.assertEqual(len(self.system.procs), 1)
        clock.now += tcmark.RESPAWN_SECONDS
        self.ctl.mark_sync()
        self.assertEqual(len(self.system.procs), 2)


class BlockedCountsAfterAnEndedSession(unittest.TestCase):
    """The ERP side, 27 December 2026: a PC without network for over 30 minutes finds its session closed there; the next
    beat with the session's own ticket reopens it. The refused-address counts are kept meanwhile, for a limited time."""
    ITEM = {'site': 'zoom', 'host': 'zoomcdn.com', 'count': 2, 'last': 5}

    def test_the_answers(self):
        def ask(error=None, reply=None):
            def opener(request, timeout):
                if error:
                    raise error
                return Answer(reply)
            return tcblocked.post('https://desk.example.com', 'T1', [self.ITEM], opener=opener)
        self.assertEqual(ask(refused(403, 'tc_session_ended')), 'ended')
        self.assertEqual(ask(reply={'message': {'ok': False, 'error': 'tc_session_ended'}}), 'ended')
        for error in ('tc_bad_ticket', 'tc_old_ticket', 'ws_not_work'):
            self.assertEqual(ask(refused(403, error)), 'drop', error)            # other 403s: as before
        self.assertEqual(ask(urllib.error.HTTPError('u', 403, 'x', {}, None)), 'drop')
        self.assertEqual(ask(refused(500, 'failed')), 'retry')
        self.assertEqual(ask(reply={'message': {'ok': True, 'new': 0}}), 'ok')

    def test_kept_until_after_the_next_beat_for_at_most_two_hours(self):
        clock = Clock(0.0)
        reporter = tcblocked.Reporter(__import__('threading').Lock(), clock)
        tcblocked.merge(reporter.pending, [self.ITEM])
        sent = []

        def ended(o, t, items):
            sent.append(len(items))
            return 'ended'
        self.assertEqual(reporter.send('T1', 'https://desk.example.com', ended), 'ended')
        self.assertEqual(len(reporter.pending), 1, 'kept')
        clock.now += tcblocked.ENDED_WAIT_SECONDS - 1
        self.assertEqual(reporter.send('T1', 'https://desk.example.com', ended), 'held')   # waits for the beat
        self.assertEqual(sent, [1])
        clock.now += 1
        self.assertEqual(reporter.send('T1', 'https://desk.example.com', lambda o, t, i: 'ok'), 'ok')
        self.assertEqual(reporter.pending, {})
        # refused for longer than the limit: dropped
        tcblocked.merge(reporter.pending, [self.ITEM])
        while clock.now < tcblocked.ENDED_KEEP_SECONDS + 3600:
            clock.now += tcblocked.ENDED_WAIT_SECONDS
            reporter.send('T1', 'https://desk.example.com', ended)
        self.assertEqual(reporter.pending, {})
        self.assertEqual(reporter.hold_until, 0)
        # the size limit stays
        for i in range(tcblocked.ITEMS_MAX + 50):
            tcblocked.merge(reporter.pending, [dict(self.ITEM, host=f'h{i}.example.com')])
        self.assertEqual(len(reporter.pending), tcblocked.ITEMS_MAX)

    def test_other_refusals_still_drop(self):
        reporter = tcblocked.Reporter(__import__('threading').Lock(), Clock(0.0))
        tcblocked.merge(reporter.pending, [self.ITEM])
        self.assertEqual(reporter.send('T1', 'https://desk.example.com', lambda o, t, i: 'drop'), 'drop')
        self.assertEqual(reporter.pending, {})


class TheBeat(unittest.TestCase):
    """Found 27 December 2026: the Work session's beat (thinclient-profile-ctl's tick, every tcsession.BEAT_SECONDS for
    every open session) depends on no answer of the ERP. A refused beat (403 of any kind, an answer it does not know)
    is dropped from the queue, the session stays open, and the next beat comes as usual; nothing of the ask, the name
    or the blocked counts touches it."""

    def test_a_refused_or_unknown_beat_ends_nothing_and_the_next_beat_comes(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = Clock(1000.0)
            log = tcsession.Log(tmp, clock)
            sid = 'a' * 32
            log.begin(sid, 'v1.t.' + 'x' * 30, 'work', 'ravi')
            log.send(lambda e: ('ok', {}))
            for answer in (('drop', None), ('retry', None)):
                clock.now += tcsession.BEAT_SECONDS
                log.beat(sid)
                log.send(lambda e: answer)
                self.assertIn(sid, log.open, answer)              # still open: nothing ended it
            clock.now += tcsession.BEAT_SECONDS
            log.beat(sid)
            self.assertEqual([e['kind'] for e in log.queue], ['beat'], 'one beat waiting, the newest')
            self.assertEqual(log.queue[0]['at'], int(clock.now))

    def test_the_answers_of_a_beat(self):
        event = {'ticket': 'v1.t.s', 'kind': 'beat', 'at': 1, 'reason': None}

        def post(error=None, reply=None):
            def opener(request, timeout):
                if error:
                    raise error
                return Answer(reply)
            return tcsession.post_event('https://desk.example.com', event, opener=opener)
        self.assertEqual(post(refused(403, 'tc_session_ended')), ('drop', None))   # the event only; not an end
        self.assertEqual(post(reply={'message': {'ok': True, 'reopened': True}}), ('ok', {}))  # a new field: fine
        self.assertEqual(post(reply={'message': {'state': 'something new'}}), ('drop', None))
        self.assertEqual(post(urllib.error.URLError('down')), ('retry', None))

    def test_the_tick_beats_every_open_session_unconditionally(self):
        ctl = (RFS / 'usr/local/sbin/thinclient-profile-ctl').read_text(encoding='utf-8')
        self.assertIn("""            for sid, entry in list(self.log_.open.items()):
                if now - entry.get('beat', 0) >= tcsession.BEAT_SECONDS:
                    self.log_.beat(sid)""", ctl)
        # a session leaves the open list only by an end the thin client itself writes (never by an ERP answer)
        session = (LIB / 'tcsession.py').read_text(encoding='utf-8')
        send = session[session.index('    def send(self, post):'):session.index('def post_event')]
        self.assertNotIn('self.open', send)


class Definitions(unittest.TestCase):
    def test_drawn_as_the_kiosk_user_never_inside_a_page(self):
        ctl = (RFS / 'usr/local/sbin/thinclient-web-ctl').read_text(encoding='utf-8')
        self.assertIn('user=self.kiosk.pw_uid', ctl[ctl.index('def spawn_mark'):ctl.index('def desk_origin')])
        # The Web window's own pages and extension never get the name or the call (no content script draws it)
        web = RFS / 'usr/share/thinclient'
        for path in [p for p in web.rglob('*') if p.is_file() and p.suffix in ('.js', '.json', '.html')]:
            text = path.read_text(encoding='utf-8', errors='replace')
            self.assertNotIn('mark_for_pc', text, path)
        program = (RFS / 'usr/local/sbin/thinclient-web-mark').read_text(encoding='utf-8')
        self.assertNotIn('xdg_wm_base', program)              # a layer, never a window a page could sit beside
        self.assertIn('"$root/usr/local/sbin/thinclient-web-mark"',
                      (MODULE / 'customize.sh').read_text(encoding='utf-8'))

    def test_the_settings_match_the_desks(self):
        page_values = {1: 0.07, 2: 0.13, 3: 0.22}
        self.assertEqual(tcmark.OPACITY, page_values)
        self.assertEqual((tcmark.FONT_PX, tcmark.TILE_PAD, tcmark.ANGLE), (16, 260, -20.0))
        self.assertEqual((tcmark.TILE_HEIGHT_MIN, tcmark.TILE_HEIGHT_PER_WIDTH, tcmark.TILE_HEIGHT_PAD), (360, 0.342, 170))
        self.assertEqual(tcmark.STRENGTH_DEFAULT, 1)


if __name__ == '__main__':
    unittest.main()
