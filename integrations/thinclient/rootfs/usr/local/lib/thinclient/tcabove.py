"""The Desk's popups over the Web window without the screen flipping to the Desk (owner, 28 December 2026: "whatever
we agree here also goes to tc"; "build all of it, with picture B"; the Windows client's interface line 3).

On the Windows client the Desk's view is laid over the website with a transparent ground. On the thin client the Desk
and the Web browser are two Chromium windows under sway, and Chromium on Wayland gives no see-through window (a page's
transparent background is drawn on the window's own white), so the Desk's whole window cannot lie over the Web window.
Instead:

- **The popup in a small window of its own.** The Desk asks first (consent extension: "thinclient-over-ask" with the
  popup's box), then opens one same-origin window (window.open('', name, 'popup,width=..,height=..'), about:blank) and
  draws only the popup into it. tcwindow knows it as the first new kiosk window within OVER_WAIT_SECONDS of the
  ask, floats it at the box above the Web window (sway draws a focused floating window above the other floating
  windows) and gives it the keyboard. The Web window stays where it is, drawn, and has no keyboard meanwhile.
- **No click reaches the website.** A layer of our own (thinclient-web-over, as the kiosk user, on sway's main socket)
  lies on sway's "top" layer over the Web window's area: it draws nothing (every pixel see-through) and its input
  region is that area less the popup's box. A click or a touch on it is not passed on; it ends the popup. Inside the
  box, clicks fall through to the popup's window below it.
- **Back by itself:** the popup's window closed (the Desk closed it: Esc, a choice), the Desk's "off", a click or touch
  outside, another window taking the keyboard (the Desk bar clicked, the lock), the Web window hidden or ended, the
  Desk's page loading again (the consent extension), or no window within OVER_WAIT_SECONDS. The thin client then closes
  the popup's window (the Desk sees it close and cancels) and takes the layer away.

This module: the capability's name, the box's check, and thinclient-web-ctl's side of the layer's program (started
while the Web window is in front, told on its standard input, read on its standard output). The window logic is in
tcwindow (over_begin, over_end). Nothing is drawn, logged or kept of any page. Written with AI assistance (Claude).
"""
import json
import threading
import time

CAPABILITY = 'over-1228'          # in the consent host's "can" (tc-info), for the Desk page
BOX_MAX = 16384                    # screen pixels: a box beyond this is no box of ours
READY_SECONDS = 1.0                # how long an ask waits for the layer to be on the screen
RESPAWN_SECONDS = 10               # a layer program that ended is started again at most this often


def log(text):
    print(text, flush=True)


def clean_box(box):
    """The popup's box from the Desk, [x, y, width, height] in the screen's pixels relative to the Desk's page, as
    whole numbers; None when it is not one (a width or height under 1, a number out of range, anything else)."""
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    if any(not isinstance(v, int) or isinstance(v, bool) for v in box):
        return None
    x, y, width, height = box
    if not (-BOX_MAX <= x <= BOX_MAX and -BOX_MAX <= y <= BOX_MAX and 1 <= width <= BOX_MAX and 1 <= height <= BOX_MAX):
        return None
    return x, y, width, height


class Catcher:
    """thinclient-web-ctl's side of thinclient-web-over. `spawn()` returns a Popen with text stdin and stdout, or None.
    `on_outside` is called (from the reader's thread) for a click or touch outside the popup."""

    def __init__(self, spawn, on_outside=None, clock=time.monotonic, ready_seconds=READY_SECONDS):
        self.spawn, self.on_outside, self.clock, self.ready_seconds = spawn, on_outside, clock, ready_seconds
        self.wait_clock = time.monotonic    # the wait for the layer (the respawn limit counts with `clock`)
        self.proc = None
        self.started = None
        self.serial = 0
        self.shown = None           # the last serial the program said is on the screen
        self.lock = threading.Lock()
        self.ready = threading.Condition(self.lock)

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def _ensure(self):
        """The program, started when it is not running (at most every RESPAWN_SECONDS). Holds the lock."""
        if self.proc is not None and self.proc.poll() is not None:
            log(f'over: the layer program ended (exit {self.proc.returncode})')
            self.proc = None
        if self.proc is not None:
            return True
        if self.spawn is None or (self.started is not None and self.clock() - self.started < RESPAWN_SECONDS):
            return False
        self.started = self.clock()
        try:
            self.proc = self.spawn()
        except (OSError, ValueError) as exc:
            log(f'over: the layer program did not start ({type(exc).__name__})')
            self.proc = None
        if self.proc is None:
            return False
        self.shown = None
        out = getattr(self.proc, 'stdout', None)
        if out is not None:
            threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        return True

    def start(self):
        """Started ahead (the Web window came to the front), so an ask does not wait for a program to start."""
        with self.lock:
            self._ensure()

    def _send(self, message):
        try:
            self.proc.stdin.write(json.dumps(message) + '\n')
            self.proc.stdin.flush()
            return True
        except (OSError, ValueError, AttributeError):
            self._stop()
            return False

    def show(self, top, box):
        """The layer over the Web window's area (from `top` down, sway's pixels) with a hole at `box` (x, y, width,
        height in sway's pixels, relative to the workspace). True once the program said it is on the screen, within
        ready_seconds."""
        with self.lock:
            if not self._ensure():
                return False
            self.serial += 1
            serial = self.serial
            x, y, width, height = box
            if not self._send({'serial': serial, 'top': int(top), 'hole': [x, y - int(top), width, height],
                               'show': True}):
                return False
            deadline = self.wait_clock() + self.ready_seconds
            while self.shown != serial:
                left = deadline - self.wait_clock()
                if left <= 0 or self.proc is None:
                    log('over: the layer was not on the screen in time')
                    if self.proc is not None:
                        self._send({'serial': serial, 'show': False})
                    return False
                self.ready.wait(left)
            return True

    def hide(self):
        with self.lock:
            if self.running():
                self.serial += 1
                self._send({'serial': self.serial, 'show': False})

    def stop(self):
        with self.lock:
            self._stop()

    def _stop(self):
        proc, self.proc, self.shown = self.proc, None, None
        if proc is None:
            return
        for step in (lambda: proc.stdin.close(), proc.terminate):
            try:
                step()
            except (OSError, ValueError, AttributeError):
                pass
        threading.Thread(target=proc.wait, daemon=True).start()    # reaped in the background, never waited for here
        self.ready.notify_all()

    def take(self, line, proc=None):
        """One line from the program: "shown SERIAL" or "outside"."""
        words = (line or '').split()
        if not words:
            return
        if words[0] == 'shown' and len(words) == 2 and words[1].isdigit():
            with self.lock:
                if proc is None or proc is self.proc:
                    self.shown = int(words[1])
                    self.ready.notify_all()
        elif words[0] == 'outside' and self.on_outside is not None:
            try:
                self.on_outside()
            except Exception as exc:   # noqa: BLE001 - the reader goes on
                log(f'over: the click outside was not handled ({type(exc).__name__})')

    def _read(self, proc):
        try:
            for line in proc.stdout:
                self.take(line, proc)
        except (OSError, ValueError):
            pass
        with self.lock:
            if proc is self.proc:
                self.ready.notify_all()
