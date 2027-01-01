"""A Desk that does not answer Ctrl+` (owner, 1 January 2027: "yes, show the frozen-Desk box after 6 seconds"; the
Windows client's CONTRACT section 9, "A Desk that does not answer", the same for both clients).

Today's list of 25 December 2026 said Ctrl+` is only the Desk's: the Desk's page read it. On a page that stood still
(a long loop, a crash), Ctrl+` then reached nobody, and the person could not get away from it. Now, for this case only:

- **Who takes the key.** While the Desk's page names "key-taken" in its hello (desk-link.js tells the extension, which
  tells thinclient-web-ctl as "desk-keys" {taken}), sway takes Ctrl+` and Ctrl+Shift+` before any window sees them
  (its mode KEYS_MODE, set only while the Desk's window has the keyboard: the Browser keeps its own keys.js), and
  thinclient-web-ctl hands the key to the Desk's page as "app-next" / "app-previous" with an id (new_id) and where it
  was pressed (front "desk"). Ctrl+` in the Browser goes as before through keys.js, now with an id and front
  "browser". The words keep the order of the keys (one line each, in order, on the "keys" stream); "ctrl-up" follows
  once when Ctrl is let go, always after its press (the extension, ctrl-words.js and background.js).
  A Desk without "key-taken" gets everything as before: sway's default mode, no id, never a box. The word is
  forgotten at each new document of the Desk's tab (the extension tells "desk-keys" {taken: false}).
- **The answer.** The Desk's own page posts {source: "desk", type: "key-taken", id} once for every id; desk-link.js
  takes it only from its own window, top frame, the Desk's origin, and only an id it sent; the extension and the
  consent helper hand it to thinclient-web-ctl ("key-taken" {id}) at once, never behind a slower request.
- **The box** (Wait below): ANSWER_SECONDS (the signed setting desk_answer_seconds, default 6) after the first
  "app-next" that has no answer, also when it was pressed only once. More presses meanwhile neither start the wait anew
  nor bring a second box. An answer to that press, or to any press or repeat after it, ends the wait, or takes the box
  away (CONTRACT section 9, 1 January 2027: a key held down sends many ids, and the extension keeps only the newest).
  After "Wait" it comes only after another press and the time again. Time in which the PC slept (time.monotonic stands still then) or a message box of
  the Desk held the page (tcbox's marks) does not count.
- **No box** at the sign-in (the Desk's hello is not counted there), while the screen is locked, over a support question
  or view, when neither the Desk nor the Browser is in front (Guest), or after the page has gone (a new document: the
  wait is dropped).
- **The box is the thin client's own:** thinclient-desk-box, as the kiosk user, a layer surface on sway's "top" layer
  (above the Desk and the Browser, below the lock window), drawn and clicked while the Desk's page stands still. On the
  thin client only, the Browser comes forward with the box on top, when it is open. "Wait" has the keyboard; Esc is the
  same; Tab moves between the two buttons; Enter or Space presses the one marked. Keys count only 1 second after the
  box came up, Esc too (it can come up while the person types or clicks); "Load again" takes a click or touch only when
  it went down after that second, "Wait" at once. The lock ends the program
  (thinclient-lock, as it ends Personal's End), and it takes its surface away itself while the screen is locked.
- **"Load again"** sends the Desk's own tab to a small page of the extension (another page process), without asking
  the page, and loads the Desk's start address there once that page has come (the extension, background.js). No tab
  is opened or closed. The Browser, its websites and the windows the Desk opened stay open. Nothing loads again by
  itself. While the consent helper is away (up to a few seconds), the ask waits for it (RELOAD_KEEP_SECONDS). When it
  does not work, the extension says so ("desk-reload-failed"): a journal line, and the box comes again.

This module holds the rules (the ids, the wait) and thinclient-web-ctl's side of the box program; thinclient-web-ctl
decides, tcwindow moves the windows and sets sway's mode. Nothing of a page, an address or a title is read or kept.
Written with AI assistance (Claude).
"""
import re
import threading
import time

ANSWER_SECONDS = 6              # tcsettings.DEFAULTS['desk_answer_seconds']: the signed setting wins
ANSWER_RANGE = (3, 30)          # tcsettings.LIMITS['desk_answer_seconds']
KEYS_MODE = 'thinclient-keys'   # sway's mode while the Desk takes the key (sway config): Ctrl+` and Ctrl+Shift+` are sway's
BIND_NEXT = 'nop thinclient-app-next'         # the bindings' commands there, as sway reports them (the watch)
BIND_PREVIOUS = 'nop thinclient-app-previous'
CAPABILITY = 'key-taken'        # the word in the Desk's hello (CONTRACT section 9)
KEY_WORDS = ('app-next', 'app-previous')
FRONTS = ('desk', 'browser')
ID = re.compile(r'^[A-Za-z0-9-]{1,64}$')
SENT_MAX = 64                   # ids waited for at most (the oldest forgotten first)
SINCE_MAX = 4096                # ids kept since the first unanswered press (about two minutes of a key held down)
RELOAD_KEEP_SECONDS = 10        # "Load again" waits this long for the consent helper to come back
RESPAWN_SECONDS = 10            # the box program started again at most this often
PROGRAM = '/usr/local/sbin/thinclient-desk-box'


def answer_seconds(value):
    """The setting as read (web.json): a whole number within ANSWER_RANGE, else the default."""
    if isinstance(value, int) and not isinstance(value, bool) and ANSWER_RANGE[0] <= value <= ANSWER_RANGE[1]:
        return value
    return ANSWER_SECONDS


def id_ok(value):
    return isinstance(value, str) and bool(ID.match(value))


class Ids:
    """A new id for each press and each repeat: a short word for this start of the service and a counter."""

    def __init__(self, start=None):
        import secrets
        self.start = start if start is not None else secrets.token_hex(4)
        self.n = 0
        self.lock = threading.Lock()

    def new(self):
        with self.lock:
            self.n += 1
            return f'k{self.start}-{self.n}'


class Wait:
    """The wait for the Desk's answer (pure; `clock` is a steady clock that stands still while the PC sleeps).

    press(id, key): a key was handed to the Desk. The first "app-next" with no wait running starts one; every id is
    remembered until answered (at most SENT_MAX). answered(id): True when it was the first press's id or that of any
    press or repeat after it (the newest SINCE_MAX) (the wait ends; the box, if shown, goes). hold(on): a message box of
    the Desk holds the page (the time does not count). due(): seconds until the box, None without a wait or while held.
    drop(): the wait ends without a box (Wait pressed, the page gone, the lock); ids already sent are still taken, and
    forgotten; drop(forget=True) (a new page) forgets them and the hold too."""

    def __init__(self, clock=time.monotonic, seconds=ANSWER_SECONDS):
        self.clock, self.seconds = clock, seconds
        self.sent = []              # ids handed over and not answered, oldest first
        self.first = None           # the id the wait is for
        self.left = None            # seconds left when held, else None
        self.since = None           # when the running part began
        self.held = False
        self.after = []             # the ids since the first (the first among them), oldest first
        self.after_set = set()

    def press(self, kid, key):
        self.sent.append(kid)
        del self.sent[:-SENT_MAX]
        if key == 'app-next' and self.first is None:
            self.first, self.left, self.since = kid, float(self.seconds), self.clock()
            self._after(kid)
            return True
        if self.first is not None:
            self._after(kid)
        return False

    def _after(self, kid):
        self.after.append(kid)
        self.after_set.add(kid)
        if len(self.after) > SINCE_MAX:
            self.after_set.discard(self.after.pop(0))

    def waiting(self):
        return self.first is not None

    def answered(self, kid):
        if kid in self.sent:
            self.sent.remove(kid)
        if kid is not None and self.first is not None and (kid == self.first or kid in self.after_set):
            self._clear()
            return True
        return False

    def known(self, kid):
        return kid in self.sent or kid == self.first or kid in self.after_set

    def hold(self, on):
        if self.first is None or bool(on) == self.held:
            self.held = bool(on)
            return
        now = self.clock()
        if on:
            self.left = max(0.0, self.left - (now - self.since))
        else:
            self.since = now
        self.held = bool(on)

    def due(self):
        """Seconds until the box (0 when it is time), or None (no wait, or the page held by a box)."""
        if self.first is None or self.held:
            return None
        return max(0.0, self.left - (self.clock() - self.since))

    def drop(self, forget=False):
        self._clear()
        if forget:
            self.sent = []
            self.held = False

    def _clear(self):
        self.first, self.left, self.since = None, None, None
        self.after, self.after_set = [], set()


class Box:
    """thinclient-web-ctl's side of thinclient-desk-box. `spawn()` returns a Popen with text stdin and stdout, or None.
    The program reads {"show": true} / {"show": false}, one JSON object per line, and writes "wait" or "reload" when
    the person answers (and hides itself then). on_answer(word) is called from the reader's thread."""

    def __init__(self, spawn, on_answer=None, clock=time.monotonic, log=print):
        self.spawn, self.on_answer, self.clock, self.log = spawn, on_answer, clock, log
        self.proc = None
        self.started = None
        self.shown = False          # asked to be on the screen
        self.lock = threading.Lock()

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def _ensure(self):
        if self.proc is not None and self.proc.poll() is not None:
            self.log(f'frozen: the box program ended (exit {self.proc.returncode})')
            self.proc = None
        if self.proc is not None:
            return True
        if self.spawn is None or (self.started is not None and self.clock() - self.started < RESPAWN_SECONDS):
            return False
        self.started = self.clock()
        try:
            self.proc = self.spawn()
        except (OSError, ValueError) as exc:
            self.log(f'frozen: the box program did not start ({type(exc).__name__})')
            self.proc = None
        if self.proc is None:
            return False
        out = getattr(self.proc, 'stdout', None)
        if out is not None:
            threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        return True

    def _send(self, message):
        import json
        try:
            self.proc.stdin.write(json.dumps(message) + '\n')
            self.proc.stdin.flush()
            return True
        except (OSError, ValueError, AttributeError):
            self._stop()
            return False

    def show(self, scale=1.0):
        """On the screen, drawn at the browsers' display scale (tcwindow.browser_scale)."""
        with self.lock:
            if not self._ensure() or not self._send({'show': True, 'scale': scale}):
                return False
            self.shown = True
            return True

    def hide(self):
        with self.lock:
            was, self.shown = self.shown, False
            if self.running():
                self._send({'show': False})
            return was

    def stop(self):
        with self.lock:
            self.shown = False
            self._stop()

    def _stop(self):
        proc, self.proc = self.proc, None
        if proc is None:
            return
        for step in (lambda: proc.stdin.close(), proc.terminate):
            try:
                step()
            except (OSError, ValueError, AttributeError):
                pass
        threading.Thread(target=proc.wait, daemon=True).start()

    def take(self, line, proc=None):
        """One line from the program: "wait" or "reload" (the person's answer; the program hid itself)."""
        word = (line or '').strip()
        if word not in ('wait', 'reload'):
            return
        with self.lock:
            if proc is not None and proc is not self.proc:
                return
            self.shown = False
        if self.on_answer is not None:
            try:
                self.on_answer(word)
            except Exception as exc:   # noqa: BLE001 - the reader goes on
                self.log(f'frozen: the answer was not handled ({type(exc).__name__})')

    def _read(self, proc):
        try:
            for line in proc.stdout:
                self.take(line, proc)
        except (OSError, ValueError):
            pass
