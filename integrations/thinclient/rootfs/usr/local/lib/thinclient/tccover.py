"""What of the person's screen a helper may see during "Get help" (P198, P347; owner, 26 December 2026;
integrations/desktop-client/CONTRACT.md, section 17, "Covering").

A view **starts covered**. The Desk sends `cover {seq, all, boxes}` with a rising `seq`: `all: true`, or `boxes`, a list
of at most 32 `[x, y, w, h]` in pixels of the picture (on a thin client the whole screen), rounded outwards here. An
empty `boxes` shows everything. The gate answers `cover-ok {seq}` once no picture without these boxes can leave any
more: the RFB proxy (tcrfb) paints each row of a picture while holding `Cover.lock`, and `Cover.set` takes the same
lock, so the `ok` waits at most for the one row being sent, and every row after it carries the new boxes.

Another window of any program, the locked screen and a window put away count as `all` (FocusWatch): the Desk's own
window must be the only window on the screen and have the keyboard, and the screen must not be locked. Anything that
cannot be told (sway does not answer, the Desk's window is not found) counts as `all` too.

A cover that cannot be read covers everything and gets no `ok` (the Desk then ends the view, `cover_failed`).
Written with AI assistance (Claude).
"""
import math
import os
import threading

BOXES_MAX = 32
SEQ_MAX = 2 ** 53
COORD_MAX = 1 << 20      # a box beyond a million pixels is no box of any screen


def read_cover(msg):
    """(seq, all, boxes) of a `cover` message, boxes as (x0, y0, x1, y1) rounded outwards; None when it cannot be
    read."""
    if not isinstance(msg, dict):
        return None
    seq, everything, boxes = msg.get('seq'), msg.get('all', False), msg.get('boxes', [])
    if not isinstance(seq, int) or isinstance(seq, bool) or not 0 <= seq <= SEQ_MAX:
        return None
    if not isinstance(everything, bool):
        return None
    if everything:
        return seq, True, ()
    if not isinstance(boxes, list) or len(boxes) > BOXES_MAX:
        return None
    out = []
    for box in boxes:
        if not isinstance(box, list) or len(box) != 4:
            return None
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in box):
            return None
        x, y, w, h = box
        if w < 0 or h < 0 or any(abs(v) > COORD_MAX for v in box):
            return None
        x0, y0, x1, y1 = math.floor(x), math.floor(y), math.ceil(x + w), math.ceil(y + h)
        if x1 > x0 and y1 > y0:
            out.append((x0, y0, x1, y1))
    return seq, False, tuple(out)


class Cover:
    """The covering of one view. `lock` is held by the painter for each row it sends; `current()` is read under it.
    `on_change(state)` is called (outside the lock) when the state ('all', 'part', 'none') changes."""

    def __init__(self, on_change=None):
        self.lock = threading.RLock()
        self.desk_all = True          # a view starts covered
        self.boxes = ()
        self.forced = False           # another window, the locked screen, a window put away
        self.seq = -1
        self.on_change = on_change
        self._state = 'all'

    def current(self):
        """(all, boxes) for the next row; call with `lock` held."""
        return self.desk_all or self.forced, self.boxes

    def state(self):
        with self.lock:
            everything, boxes = self.current()
        return 'all' if everything else ('part' if boxes else 'none')

    def _changed(self):
        state = self.state()
        if state != self._state:
            self._state = state
            if self.on_change is not None:
                self.on_change(state)

    def set(self, seq, everything, boxes):
        """Apply a Desk's cover; True when it is applied (its `ok` may be sent), False for an old `seq`."""
        with self.lock:
            if seq <= self.seq:
                return False
            self.seq, self.desk_all, self.boxes = seq, bool(everything), tuple(boxes)
        self._changed()
        return True

    def cover_all(self):
        """Everything grey until a good cover comes: one that could not be read, the Desk gone, or support-close."""
        with self.lock:
            self.desk_all, self.boxes = True, ()
        self._changed()

    def force(self, on):
        with self.lock:
            if self.forced == bool(on):
                return
            self.forced = bool(on)
        self._changed()


# ---------- what is on the screen (sway) ----------

def owner_uid(pid, proc='/proc'):
    try:
        return os.stat(f'{proc}/{int(pid)}').st_uid
    except (OSError, ValueError, TypeError):
        return None


def desk_alone(tree, kiosk_uid, locked, uid_fn=owner_uid):
    """True only when the screen is not locked, and the Desk's own window (the kiosk user's oldest window, as tcwindow
    tells it) is the only window on the screen and has the keyboard. Everything else, also a tree that cannot be
    read, is False (covered)."""
    if locked is not None or kiosk_uid is None or not isinstance(tree, dict):
        return False
    views, stack = [], [tree]
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            return False
        if node.get('pid') and isinstance(node.get('id'), int):
            views.append(node)
        for key in ('nodes', 'floating_nodes'):
            children = node.get(key, [])
            if not isinstance(children, list):
                return False
            stack.extend(children)
    kiosk = sorted((v for v in views if uid_fn(v.get('pid')) == kiosk_uid), key=lambda v: v['id'])
    if not kiosk:
        return False
    desk = kiosk[0]
    if not desk.get('visible') or not desk.get('focused'):
        return False
    return not any(v is not desk and v.get('visible') for v in views)


class FocusWatch:
    """Watches sway (window and workspace events over its IPC socket, and a look every `poll` seconds for the lock)
    and forces `all` on the cover whenever the Desk is not alone on the screen. Until the first look, and whenever
    sway cannot be asked, everything is covered."""

    def __init__(self, cover, kiosk_uid, connect, locked_fn, uid_fn=owner_uid, poll=0.5):
        self.cover, self.kiosk_uid, self.connect, self.locked_fn = cover, kiosk_uid, connect, locked_fn
        self.uid_fn, self.poll = uid_fn, poll
        self.stopped = threading.Event()
        self.thread = None
        self.looks = 0

    def look(self):
        """One look at the screen; returns whether the Desk is alone (and sets the cover)."""
        alone = False
        try:
            ipc = self.connect()
            try:
                tree = ipc.request(4)          # GET_TREE
            finally:
                ipc.close()
            alone = desk_alone(tree, self.kiosk_uid, self.locked_fn(), self.uid_fn)
        except Exception:   # noqa: BLE001 anything that cannot be told covers everything
            alone = False
        self.cover.force(not alone)
        self.looks += 1
        return alone

    def run(self):
        self.cover.force(True)
        while not self.stopped.is_set():
            events = None
            try:
                events = self.connect()
                events.request(2, '["window","workspace"]')    # SUBSCRIBE
            except Exception:   # noqa: BLE001
                if events is not None:
                    events.close()
                events = None
            while not self.stopped.is_set():
                self.look()
                if events is None:
                    self.stopped.wait(self.poll)
                    break
                try:
                    if events.wait(self.poll):
                        events.receive()
                except Exception:   # noqa: BLE001 the subscription broke: covered, then connect again
                    self.cover.force(True)
                    break
            if events is not None:
                events.close()

    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stopped.set()
