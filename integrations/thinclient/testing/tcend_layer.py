#!/usr/bin/python3
"""TEST ONLY (owner's items 177-177c, step 1: a try in the virtual PC, not the product): a prototype of the red "End"
button of Personal, drawn as our own wlr-layer-shell surface by its own program (never inside the personal browser),
as the kiosk user on sway's main socket. It reuses thinclient-web-mark's wire code (Wire, Layer's set-up).

    tcend_layer.py WIDTH HEIGHT [LABEL] [--layer overlay|top] [--margin-top N] [--margin-right N]

One surface anchored to the top right corner of the screen, WIDTH x HEIGHT (sway's pixels), on the overlay layer by
default (above every window, full-screen ones too), no exclusive zone, never the keyboard, every pointer event on it
taken (the default input region: the whole surface). It prints one line per pointer event on it ("enter", "press",
"click X Y") with the monotonic time, so a try can prove that a click reached it while the browser is stopped.
Written with AI assistance (Claude Code).
"""
import importlib.machinery
import importlib.util
import os
import select
import struct
import sys
import time

LIB = os.environ.get('THINCLIENT_LIB', '/usr/local/lib/thinclient')
sys.path.insert(0, LIB)
sys.dont_write_bytecode = True
import tcmark  # noqa: E402
from tcwayland import _string, message  # noqa: E402

_loader = importlib.machinery.SourceFileLoader('webmark', os.environ.get('TC_WEB_MARK',
                                                                         '/usr/local/sbin/thinclient-web-mark'))
_spec = importlib.util.spec_from_loader('webmark', _loader)
webmark = importlib.util.module_from_spec(_spec)
_loader.exec_module(webmark)

TOP_RIGHT = 1 | 8           # zwlr_layer_surface_v1.anchor: top 1, bottom 2, left 4, right 8
LAYERS = {'top': 2, 'overlay': 3}
RED = (0xc6, 0x28, 0x28)    # the bar's "End Personal" red of today (#c62828)
POINTER_SHAPE = 4           # wp_cursor_shape_device_v1.shape: pointer (a hand)


def say(text):
    print(f'{time.monotonic():.3f} {text}', flush=True)


class Button(webmark.Layer):
    def __init__(self, wire, width, height, label, layer, margins):
        super().__init__(wire)
        self.want = (width, height)
        self.label, self.layer_no, self.margins = label, layer, margins
        self.seat = self.pointer = self.shape_manager = self.shape_device = None
        self.inside = False

    def ready(self):
        if not super().ready():
            return False
        if 'wl_seat' in self.globals:
            self.seat, _ = self.bind('wl_seat', 1)
        if 'wp_cursor_shape_manager_v1' in self.globals:
            self.shape_manager, _ = self.bind('wp_cursor_shape_manager_v1', 1)
        return True

    def map(self):
        self.surface = self.wire.new_id()
        self.wire.send(message(self.compositor, 0, struct.pack('=I', self.surface)))
        self.layer = self.wire.new_id()
        self.wire.send(message(self.shell, 0, struct.pack('=III', self.layer, self.surface, 0) +
                               struct.pack('=I', self.layer_no) + _string('thinclient-end-try')))
        self.wire.send(message(self.layer, 0, struct.pack('=II', *self.want)))            # set_size
        self.wire.send(message(self.layer, 1, struct.pack('=I', TOP_RIGHT)))              # set_anchor
        self.wire.send(message(self.layer, 2, struct.pack('=i', 0)))                      # exclusive zone: none
        self.wire.send(message(self.layer, 3, struct.pack('=iiii', self.margins[0], self.margins[1], 0, 0)))
        self.wire.send(message(self.layer, 4, struct.pack('=I', 0)))                      # keyboard: none
        self.wire.send(message(self.surface, 6))

    def picture(self, scale):
        w, h = self.size[0] * scale, self.size[1] * scale
        font = tcmark.Font.load()
        size = 15 * scale
        edges = tcmark.text_edges(font, self.label, size, w / 2, h / 2 + size * 0.36, angle=0)
        cov = tcmark.rasterize(edges, w, h)
        rows = []
        for crow in cov:
            out = bytearray(4 * w)
            for i, c in enumerate(crow):
                r, g, b = (int(round(v * (1 - c) + 255 * c)) for v in RED)
                out[4 * i:4 * i + 4] = bytes((b, g, r, 255))
            rows.append(bytes(out))
        return w, h, rows

    def draw_button(self):
        scale = self.scale()
        self.draw(self.picture(scale))

    def event(self, obj, opcode, payload):
        if self.seat is not None and obj == self.seat and opcode == 0:          # wl_seat.capabilities
            (caps,) = struct.unpack_from('=I', payload)
            if caps & 1 and self.pointer is None:
                self.pointer = self.wire.new_id()
                self.wire.send(message(self.seat, 0, struct.pack('=I', self.pointer)))   # get_pointer
                if self.shape_manager is not None:
                    self.shape_device = self.wire.new_id()
                    self.wire.send(message(self.shape_manager, 1, struct.pack('=II', self.shape_device,
                                                                               self.pointer)))
            return None
        if self.pointer is not None and obj == self.pointer:
            if opcode == 0:                                                      # enter
                serial, surface, fx, fy = struct.unpack_from('=IIii', payload)
                self.inside = surface == self.surface
                say(f'enter {fx / 256:.0f} {fy / 256:.0f}')
                if self.shape_device is not None:
                    self.wire.send(message(self.shape_device, 1, struct.pack('=II', serial, POINTER_SHAPE)))
            elif opcode == 1:
                self.inside = False
                say('leave')
            elif opcode == 3:                                                    # button
                _serial, _time, button, state = struct.unpack_from('=IIII', payload)
                say(('press' if state else 'click') + f' button {button:#x}')
            return None
        return super().event(obj, opcode, payload)


def main(argv):
    args = list(argv[1:])
    opts = {'--layer': 'overlay', '--margin-top': '0', '--margin-right': '0'}
    for k in list(opts):
        if k in args:
            i = args.index(k)
            opts[k] = args[i + 1]
            del args[i:i + 2]
    width, height = int(args[0]), int(args[1])
    label = args[2] if len(args) > 2 else 'End'
    display = os.environ.get('WAYLAND_DISPLAY', 'wayland-1')
    path = display if display.startswith('/') else os.path.join(os.environ.get('XDG_RUNTIME_DIR', ''), display)
    wire = webmark.Wire.connect(path)
    b = Button(wire, width, height, label, LAYERS[opts['--layer']],
               (int(opts['--margin-top']), int(opts['--margin-right'])))
    b.start()
    while not b.synced:
        for ev in wire.read():
            b.event(*ev)
    if not b.ready():
        return 2
    b.sync()
    b.map()
    say(f'mapped {width}x{height} {opts["--layer"]} seat={b.seat is not None} shape={b.shape_manager is not None}')
    while True:
        readable, _, _ = select.select([wire], [], [], 30)
        if wire in readable:
            for ev in wire.read():
                what = b.event(*ev)
                if what == 'configure':
                    say(f'configure {b.size[0]}x{b.size[1]} scale {b.scale()}')
                    b.draw_button()
                elif what == 'closed':
                    say('closed')
                    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
