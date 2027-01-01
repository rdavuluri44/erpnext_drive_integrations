"""The window side of the Web app (P219, P231), behind one small interface.

The Web app's root service (thinclient-web-ctl) starts and stops the Web browser itself (a systemd unit) and never
talks to the compositor except through this interface:

    show_desk()     hide the Web window (its pages stay) and give the Desk the keyboard (another app on the Desk bar,
                    a Desk menu, the wipe, a support request)
    show_web(top)   show the Web window under the Desk bar (the Desk's "Web" button); top: the bar's height in the
                    screen's pixels, as the Desk measured it
    web_running()   whether a Web window exists, shown or hidden
    web_shown()     whether a Web window is on the screen
    web_focused()   whether a Web window has the keyboard (the idle time counts input there only)
    users(web_uid, kiosk_uid)   whose windows are whose (the root service tells it once, at its start)
    sandbox_socket(path, gid)   the Web browser's own Wayland socket, with a security context; returns what keeps it
                    accepting (close it at the wipe), or None where the compositor has none
    watch(web_uid, kiosk_uid, stop)   keep every window where it belongs, for as long as the service runs
    show_personal() / end_personal()  P236: the personal profile's workspace, shown at its start and taken away at its
                    end (thinclient-profile-ctl); its End is a program of its own (tcpersonal-end, items 177-177c)
    note_dialog(con) / front_dialog(con)  28 December 2026: a program's dialog window (the file chooser, save, print)
                    floats above its window, centred, inside the screen, with the keyboard; it comes back in front
                    whenever another window of the same program gets the keyboard
    over_begin(box) / over_end(reason)  28 December 2026 (tcabove.py): a Desk popup over the Web window without the
                    flip: the next new kiosk window floats at the box above the Web window with the keyboard; ended by
                    the Desk, by the window closing or by another window taking the keyboard (on_over_end is told)

The compositor in use is named in /etc/thinclient/build.json ("compositor"), written when the image is built:

- sway (owner, 11 December 2026; P231, owner, 12 December 2026): one workspace, "desk". The Desk's window fills the
  screen; the Web window floats above it, under the Desk bar (x 0, y the bar's height, the screen's width, the rest
  of its height), and is hidden in sway's scratchpad while another app is in front, so its pages stay. sway never
  draws a floating window over a full-screen one, so with the Web app the Desk runs as an app window (the kiosk
  launcher's --app; a full-screen kiosk window that leaves full screen shows Chromium's tabs and address bar) and is
  kept out of full screen; any other kiosk window (a page the Desk opened in a new window) is made full screen, so it
  shows no browser bars either, as a new tab of the full-screen kiosk did before. Driven over sway's IPC socket (the
  i3 IPC protocol), as root, from this module only.
- P276 (owner, 16 December 2026): the Desk is the only window ever tiled on its workspace, so the Desk bar always keeps
  the screen's full width. sway tiles every new window beside the one there until it is placed, and ends a full screen
  when another window gets the keyboard: a page the Desk had opened in a new (ordinary) window was made full screen,
  lost it when the Web window was shown, and was tiled beside the Desk (the owner's photos, 16 December 2026: the Desk
  bar on the left half, an ordinary browser window with the Desk's Drive on the right). Now such a window floats under
  the Desk bar before it is made full screen (where it goes back to when it leaves full screen), and after every window
  event any window tiled beside the Desk is placed again: a Web window as the Web app is, a kiosk window under the
  Desk bar. Every new and closed window, and every such correction, is logged ("window: ...", for the support report)
  with who opened it and the host only: never a title, a path or a page's contents.
- The session lock (22 December 2026): while /run/thinclient/locked exists (thinclient-lock, root), every command sent
  here leaves out focus, full screen and workspace switches (tclock.while_locked), and the lock browser's windows (its
  pid, in that file) are never placed, closed or refused: thinclient-lock places them itself.
- cage, the kiosk's compositor until P219 (retired 11 December 2026), shows one window only and cannot switch: an image
  that names it reports the Web app as unavailable, and the Desk shows no "Web" button.

Written with AI assistance (Claude).
"""
import glob
import json
import math
import os
import re
import select
import socket
import struct
import threading
import time

import tcbox
import tcfrozen
import tclock
import tcwayland

SWAYSOCK = os.environ.get('THINCLIENT_SWAYSOCK', '/run/thinclient-sway/ipc.sock')   # thinclient-kiosk.service
DESK = 'desk'               # the Desk's workspace (sway config)
PERSONAL = 'personal'       # P236: the personal profile's own workspace (items 177-177c: End over its tab row)
PERSONAL_USER = 'tcpersonal'
# End over the personal browser's tab row (tcpersonal-end's HEIGHT at display scale 1, times the browser's scale): a
# Guest dialog stands below it, so a click on the dialog's corner never lands on End (review of a6c7cf359, 29 December
# 2026: at 1280 by 800 GTK's file chooser reached under End and its close button would have ended the session).
END_HEIGHT = 40
BROWSER_FLAGS = os.environ.get('THINCLIENT_BROWSER_FLAGS', '/etc/thinclient/browser-flags')
DIALOG_TYPES = ('dialog', 'utility', 'toolbar', 'splash')     # X11 window types sway floats too
OWN_APP_IDS = ('chrome-', 'thinclient-')    # the names Chromium gives its own windows: an app window, its --class
DIALOG_MARK = 'tc-dialog-'  # sway's mark on a dialog window (with its id: a mark names one window only), so a
                            # restarted window service knows it again
SCRATCH = '__i3_scratch'    # sway's scratchpad, where a hidden Web window waits
IPC_MAGIC = b'i3-ipc'
RUN_COMMAND, GET_WORKSPACES, SUBSCRIBE, GET_OUTPUTS, GET_TREE = 0, 1, 2, 3, 4
GET_BINDING_STATE = 12          # i3 IPC: sway's key mode now ({"name": ...})
BINDING_EVENT = 0x80000005     # i3 IPC: a key binding ran (sway reports "nop" ones too)
BOX_KEYS_TRIES, BOX_KEYS_RETRY_SECONDS = 4, 0.5     # 28 December 2026 (tcbox.py): ending the box's key mode
# The Desk bar's height in the screen's pixels (CSS pixels times the page's devicePixelRatio), as the Desk reports it
# with "Web". Until it does: the Desk bar's 44 CSS pixels times the browsers' display scale (start_top; at 1.25 and 1.5
# a Desk dialog opened before the first report covered part of the top row, live dialog case "small", 29 December
# 2026). The Desk's own zoom (Ctrl +) is inside its browser: known here from its report, with "Web" or without a show
# (POST /web/top, set_top), sent once the row is drawn after the sign-in and whenever it changes. A report with "Web"
# outside the range is refused by the helper; one without a show is clamped there; both are clamped here.
TOP_DEFAULT, TOP_MIN, TOP_MAX = 44, 24, 400
REPLACE_SECONDS = 0.5     # how long after a refused full screen the Web window is placed once more
# 28 December 2026 (tcabove.py): the Desk's popup window over the Web window is the first new kiosk window within this
# many seconds of the Desk's ask; none by then: the ask ends by itself
OVER_WAIT_SECONDS = 3
OVER_MIN = 20             # the smallest popup window, in sway's pixels (sway's own floating minimum is 75 by 20)
# P257: the Web app's tab strip (the Web extension's page tabs.html). Its window is known by its app id, which Chromium
# makes from the address it was opened with (the extension's id; a site's window can never have it), and it says what
# to show in its title: "tcweb-tabs ACTIVE HEIGHT OPEN" (tabs.js).
STRIP_APP = 'lhoaaknafkhmaobgejemdbnnmagkahfd'      # tcsettings.WEB_EXTENSION_ID
# P276: a fifth word, "SEQ:PATH" (PATH in base64url), asks for an address of the Desk that a Web page tried to open: it
# opens in the Desk (thinclient-web-ctl), never in the Web browser. "-" or no fifth word: nothing asked.
# 20 December 2026: a sixth word, "SEQ", counts the presses in the Web windows that ask for the Desk (Ctrl+` since
# 25 December 2026; Ctrl+Tab, Alt+Tab before): a new number hides the Web window (thinclient-web-ctl), so the Desk
# page's own switching between apps takes over. "-": none yet.
# 27 December 2026 (owner: "yes, build the + tab and ask admin button"): a tab the person opened with the + is "+N" (never
# a site's id, which starts with a letter); ACTIVE may be one. A seventh word, "SEQ:+N:URL" (URL in base64url), asks for
# an address the person typed there and the Web extension found allowed: thinclient-web-ctl opens it as its own window
# (once per SEQ), which belongs to that tab. "-" or no seventh word: nothing asked.
# 28 December 2026 (P198, the owner's points of 28 December 2026): an eighth word, "SEQ", counts the times Ctrl was let go
# in a Web window after Ctrl+` (a quick press, before the Web window was hidden): a new number tells thinclient-web-ctl,
# which tells the Desk ("ctrl-up"). "-" or no eighth word: none yet.
# A ninth word, "SEQ:WORD" (WORD "commands" for Alt+Space or "home" for Alt+Home, pressed in a Web window while the
# Desk takes them): thinclient-web-ctl tells the Desk the word once per new SEQ. "-" or no ninth word: none yet.
# 1 January 2027 (tcfrozen.py; CONTRACT section 9): WORD "app-previous" for Ctrl+Shift+` there; thinclient-web-ctl hands
# it to a Desk that answers key-taken.
# A tenth word, "SEQ:TEXT" (TEXT in base64url): the letters typed in a Web window after Alt+Space before the Desk's box
# had the keyboard (keys.js; CONTRACT section 9, "Between the key and the box"), 0 to TYPED_MAX printable characters
# ("SEQ:" when none: one for each Alt+Space): thinclient-web-ctl hands them to the Desk's command box once per new SEQ,
# also when empty (the first value seen is only the start, also after a session was wiped).
# "-" or no tenth word: none. The text is never written to the journal.
STRIP_TITLE = re.compile(r'^tcweb-tabs (-|[a-z][a-z0-9-]{0,31}|\+[0-9]{1,6}) ([0-9]{1,4}) '
                         r'(-|([a-z][a-z0-9-]{0,31}):([0-9]{1,9}))'
                         r'(?: (-|([0-9]{1,9}):([A-Za-z0-9_-]{1,2800})))?(?: (-|[0-9]{1,9}))?'
                         r'(?: (-|([0-9]{1,9}):(\+[0-9]{1,6}):([A-Za-z0-9_-]{1,2800})))?(?: (-|[0-9]{1,9}))?'
                         r'(?: (-|([0-9]{1,9}):(commands|home|app-previous)))?'
                         r'(?: (-|([0-9]{1,9}):([A-Za-z0-9_-]{0,400})))?$')
TYPED_MAX = 100           # the most letters typed after Alt+Space handed to the Desk's box (keys.js TYPED_MAX)
ADDRESS_MAX = 2000        # the longest typed address handed over from the strip (CONTRACT section 16)
DESK_PATH_MAX = 2000      # the longest Desk address (path, query and fragment) handed over from the Web browser
STRIP_MIN, STRIP_MAX = 24, 200      # the row's height in screen pixels (out of range: clamped)
PENDING_SECONDS = 60      # a site's window that thinclient-web-ctl opened is expected for this long
IPC_MAX = 16 * 1024 * 1024


def log(text):
    print(text, flush=True)


def app_host(app_id):
    """The host in a Chromium app window's app id ("chrome-HOST__PATH-Profile"), for the log: never the path."""
    app_id = str(app_id or '')
    if not app_id.startswith('chrome-'):
        return ''
    host = app_id[len('chrome-'):].split('__', 1)[0]
    return host if re.fullmatch(r'[A-Za-z0-9.-]{1,253}', host) else ''


def typed_address(encoded):
    """27 December 2026: the address typed in a + tab (base64url in the strip's title): an http or https address of at
    most ADDRESS_MAX characters without spaces or control characters, or None."""
    import base64
    try:
        url = base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)).decode('utf-8')
    except (ValueError, UnicodeDecodeError):
        return None
    if len(url) > ADDRESS_MAX or not re.match(r'^https?://[^/?#\s]', url) or \
            any(ord(c) < 33 or ord(c) == 127 for c in url):
        return None
    return url


def address_host(url):
    """The host of a typed address (lower case), to know its window by its app id; '' when there is none."""
    m = re.match(r'^https?://(?:[^/?#@]*@)?([^/?#:]+)', url or '')
    return m.group(1).lower() if m else ''


def desk_path(encoded):
    """P276: the Desk address a Web page asked for (base64url in the strip's title): a path on the Desk's own site
    ("/..."), or None when it is not one."""
    import base64
    try:
        path = base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)).decode('utf-8')
    except (ValueError, UnicodeDecodeError):
        return None
    if not path.startswith('/') or path.startswith('//') or len(path) > DESK_PATH_MAX or \
            any(c in path for c in '\\ \t\r\n') or any(ord(c) < 32 or ord(c) == 127 for c in path):
        return None
    return path


def typed_text(encoded):
    """28 December 2026: the letters typed after Alt+Space (base64url in the strip's title): 0 to TYPED_MAX printable
    characters ('' when none were typed), or None."""
    import base64
    if not isinstance(encoded, str) or not re.fullmatch(r'[A-Za-z0-9_-]{0,400}', encoded):
        return None
    try:
        text = base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)).decode('utf-8')
    except (ValueError, UnicodeDecodeError):
        return None
    return text if typed_ok(text) else None


def typed_ok(text):
    """28 December 2026: whether a text may go to the Desk's command box: 0 to TYPED_MAX printable characters."""
    return isinstance(text, str) and len(text) <= TYPED_MAX and text.isprintable()


class NotAvailable(RuntimeError):
    """The compositor cannot show a second window."""


class Compositor:
    name = 'none'
    supports_web = False

    def show_desk(self):
        """Bring the Desk to the front. Never fails: at worst the Desk is already the only window."""

    def show_web(self):
        raise NotAvailable(f'{self.name} cannot show the Web window')

    def web_running(self):
        return False

    def web_shown(self):
        return False

    def web_focused(self):
        return False

    def users(self, web_uid, kiosk_uid):
        """Nothing to tell: one window only."""

    # P257: the Web app's tabs (sway only; elsewhere a site has no window of its own to bring to the front)
    on_open = None
    on_desk = None      # P276: an address of the Desk a Web page asked for (thinclient-web-ctl opens it in the Desk)
    on_switch = None    # 20 December 2026: Ctrl+` in a Web window (thinclient-web-ctl hides the Web window)
    on_address = None   # 27 December 2026: an address typed in a + tab (thinclient-web-ctl opens its window)
    on_ctrl_up = None   # 28 December 2026: Ctrl let go in a Web window after Ctrl+` (thinclient-web-ctl tells the Desk)
    on_word = None      # 28 December 2026: Alt+Space or Alt+Home in a Web window, as its word (told to the Desk)
    on_typed = None     # 28 December 2026: the letters typed after Alt+Space there (to the Desk's command box)
    on_web_back = None  # 29 December 2026: Ctrl+` while a Desk that does not answer is in front (tcbox.DEAF_MODE)
    on_app_key = None   # 1 January 2027 (tcfrozen.py): Ctrl+` (back False) or Ctrl+Shift+` (True) taken by sway
    on_focus = None     # 1 January 2027: another window has the keyboard (thinclient-web-ctl puts sway's mode right)

    def activate(self, site):
        return False

    def is_open(self, site):
        return False

    def expect(self, site):
        """Nothing to expect."""

    def reset_tabs(self):
        """Nothing to forget."""

    def set_top(self, top):
        """The Desk's top row, reported without a show (POST /web/top): nothing to place here."""
        return False

    def reset_top(self):
        """Nothing to forget."""

    def sandbox_socket(self, path, gid):
        return None

    def watch(self, web_uid, kiosk_uid, stop):
        """Nothing to watch: one window only."""

    def show_personal(self):
        raise NotAvailable(f'{self.name} cannot show the personal profile')

    on_over_end = None      # 28 December 2026: the Desk's popup over the Web window ended (thinclient-web-ctl)

    def over_begin(self, box):
        """No popup over the Web window: there is no Web window."""
        return None

    def over_end(self, reason='asked', refocus=True):
        return False

    def end_personal(self):
        """Nothing to take away."""

    def desk_in_front(self):
        """28 December 2026 (tcbox.py): the Desk's workspace is the one on the screen (not Guest's, not the lock's)."""
        return True

    def box_front(self, keys_off_seconds):
        """28 December 2026 (tcbox.py): the Desk to the front for a message box. False: nothing to move."""
        return False

    def deaf(self, on):
        """29 December 2026 (tcbox.py): sway's way back to the Browser while the Desk does not answer. Nothing here."""
        return False

    def keys(self, on):
        """1 January 2027 (tcfrozen.py): sway takes Ctrl+` for the Desk that answers key-taken. Nothing here."""
        return False


class Cage(Compositor):
    """cage (P166, retired 11 December 2026): one full-screen window, no way to switch from outside. The Web app stays
    off with it."""
    name = 'cage'


class IpcError(RuntimeError):
    """sway does not answer, or answered something this module cannot read."""


class SwayIPC:
    """One connection to sway's IPC socket (i3 IPC: "i3-ipc", payload length, message type, JSON payload)."""

    def __init__(self, path=None, timeout=5.0):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        try:
            self.sock.connect(path or SWAYSOCK)
        except OSError as exc:
            self.sock.close()
            raise IpcError(f'sway does not answer ({exc.__class__.__name__})') from None

    def _read(self, size):
        data = b''
        while len(data) < size:
            chunk = self.sock.recv(size - len(data))
            if not chunk:
                raise IpcError('sway closed the connection')
            data += chunk
        return data

    def send(self, kind, payload=''):
        body = payload.encode('utf-8')
        self.sock.sendall(IPC_MAGIC + struct.pack('=II', len(body), kind) + body)

    def receive(self):
        """(type, decoded JSON). Events have the high bit of the type set."""
        try:
            head = self._read(len(IPC_MAGIC) + 8)
            if head[:len(IPC_MAGIC)] != IPC_MAGIC:
                raise IpcError('not a sway IPC answer')
            size, kind = struct.unpack('=II', head[len(IPC_MAGIC):])
            if size > IPC_MAX:
                raise IpcError('sway sent an answer too large to read')
            return kind, json.loads(self._read(size).decode('utf-8'))
        except (OSError, ValueError) as exc:
            raise IpcError(f'sway did not answer ({exc.__class__.__name__})') from None

    def request(self, kind, payload=''):
        try:
            self.send(kind, payload)
        except OSError as exc:
            raise IpcError(f'sway did not take the request ({exc.__class__.__name__})') from None
        while True:
            got, answer = self.receive()
            if got == kind:
                return answer

    def wait(self, seconds):
        """Whether something arrived within seconds (an event is then read whole, with the normal time limit)."""
        try:
            return bool(select.select([self.sock], [], [], seconds)[0])
        except (OSError, ValueError):
            raise IpcError('the sway connection is closed') from None

    def close(self):
        self.sock.close()


def owner_uid(pid, proc='/proc'):
    """The user a process runs as (its /proc entry's owner), or None when it is gone."""
    try:
        return os.stat(f'{proc}/{int(pid)}').st_uid
    except (OSError, ValueError, TypeError):
        return None


def wayland_display(runtime):
    """sway's main Wayland socket in the kiosk user's runtime folder (wayland-1 as a rule; sway avoids wayland-0)."""
    for path in sorted(glob.glob(os.path.join(runtime, 'wayland-*'))):
        if not path.endswith('.lock') and os.path.exists(path + '.lock'):
            return path
    return None


_scale_noted = []      # browser_scale's note, once per program


def browser_scale(path=None, log=None):
    """The browsers' display scale (--force-device-scale-factor in the kiosk's flags, which the personal browser uses
    too); 1.0 when there is none. A flags file that cannot be read, or a value it cannot use, is 1.0 too, said once
    through log when one is given."""
    def unusable(why):
        if log is not None and not _scale_noted:
            _scale_noted.append(why)
            log(f'the display scale could not be read ({why}): 1.0 assumed')
        return 1.0
    try:
        with open(path or BROWSER_FLAGS, encoding='utf-8') as handle:
            words = handle.read().split()
    except OSError as exc:
        return unusable(f'{path or BROWSER_FLAGS}: {exc.strerror or exc}')
    except UnicodeError:            # broken bytes: the window service, the lock and the power service still start
        return unusable(f'{path or BROWSER_FLAGS}: not UTF-8')
    for w in words:
        w = w.strip("'")
        if w.startswith('--force-device-scale-factor='):
            try:
                scale = float(w.split('=', 1)[1])
            except ValueError:
                return unusable(w)
            return scale if 0.5 <= scale <= 3.0 else unusable(w)
    return 1.0


def start_top(scale):
    """The Desk bar's height in the screen's pixels before the Desk's first report: TOP_DEFAULT at that display scale,
    rounded up (as the Desk rounds its report; 1.1 gives 49, never 48 against 48.4), past float noise (1.15 x 44)."""
    return clamp_top(math.ceil(round(TOP_DEFAULT * scale, 3))) or TOP_DEFAULT


def user_uid(name):
    """A user's id, or None when the image has no such user."""
    try:
        import pwd
        return pwd.getpwnam(name).pw_uid
    except (ImportError, KeyError):
        return None


def clamp_top(top):
    """The Desk bar's height as given (an integer number of screen pixels), within TOP_MIN to TOP_MAX."""
    if not isinstance(top, int) or isinstance(top, bool):
        return None
    return max(TOP_MIN, min(TOP_MAX, top))


class Sway(Compositor):
    """sway (owner, 11 December 2026; P231, owner, 12 December 2026): the Desk's window fills the one workspace; the
    Web browser's windows float above it under the Desk bar, or wait in the scratchpad. Every call is a short IPC
    request; when sway is not running (between kiosk starts) show_desk does nothing and show_web says the Web app
    cannot be shown. Which window is whose comes from the user its program runs as (sway reads the process from the
    socket, so a program cannot pretend), never from its title or app id."""
    name = 'sway'
    supports_web = True

    def __init__(self, socket_path=None, connect=None, proc='/proc', runtime=None):
        self.socket_path = socket_path or SWAYSOCK
        self.connect = connect or (lambda: SwayIPC(self.socket_path))
        # 29 December 2026: the question asked at every round under the lock waits 1 s at most (a hanging sway)
        self.connect_quick = connect or (lambda: SwayIPC(self.socket_path, timeout=1.0))
        self.proc = proc
        self.runtime = runtime          # the kiosk user's runtime folder (/run/user/<uid>); found when None
        self.web_uid = self.kiosk_uid = None
        # P236: the personal profile's windows, by its user (both services' watches must know it, or a personal window
        # would be closed as a stranger's)
        self.personal_uid = user_uid(PERSONAL_USER)
        # the Desk bar's height, in screen pixels: the Desk's last report; before it, TOP_DEFAULT at the display scale
        self.top = start_top(browser_scale(log=log))
        self.shown = False              # whether the Web window belongs on the screen (a new one is placed so)
        # runs a call a moment later, off the event loop (tests run it at once)
        self.later = lambda seconds, call: threading.Timer(seconds, call).start()
        self.box_serial = 0             # 28 December 2026 (tcbox.py): the latest box's key timer
        self.box_keys_off = False       # its keys are off now (sway in tcbox.MODE)
        self.box_then = 'default'       # 29 December 2026: the mode after it (tcbox.DEAF_MODE while the Desk is deaf)
        self.box_mode_now = 'default'   # the mode sway last accepted from here (None: not known)
        self.on_web_back = None         # Ctrl+` in that mode (thinclient-web-ctl shows the Web window)
        # 1 January 2027 (tcfrozen.py): sway's mode when no box holds the keys: tcfrozen.KEYS_MODE while the Desk takes
        # Ctrl+` (sway hands it to on_app_key), else 'default'; deaf_on: tcbox.DEAF_MODE asked (it wins)
        self.rest_mode = 'default'
        self.deaf_on = False
        self.on_app_key = None
        self.on_focus = None            # another window has the keyboard
        # P257: the tab strip and the site each Web window belongs to. Until a strip window is there, every Web window
        # is placed as one (P231's behaviour).
        self.lock = threading.RLock()
        self.strip = None               # the strip's window (con id)
        self.groups = {}                # con id -> site id (None: not known) of every other Web window
        self.app_ids = {}               # con id -> app id (a site's second window has its first window's app id)
        self.pending = {}               # site id -> when thinclient-web-ctl opened its window
        self.active = ''                # the site in front ('': the strip's tiles)
        self.strip_px = 0               # the strip's row, in screen pixels (from its title)
        self.open_seq = None            # the last request to open a site that was handed on
        self.on_open = None             # thinclient-web-ctl: open a site's window (called with the site id)
        self.clock = time.time
        # P276: an address of the Desk a Web page asked for (the strip's title), handed to thinclient-web-ctl once
        self.desk_seq = None
        self.desk_link = None
        self.on_desk = None
        # 20 December 2026: Ctrl+` in a Web window asked for the Desk (the strip's title), handed on once
        self.switch_seq = None
        self.switch_wanted = False
        self.on_switch = None
        # 27 December 2026: an address typed in a + tab (the strip's title), handed to thinclient-web-ctl once; its window,
        # expected by its host, belongs to that tab
        self.address_seq = None
        self.address_wanted = None      # (tab, url)
        self.pending_address = {}       # tab "+N" -> (when, host)
        self.on_address = None
        # 28 December 2026: Ctrl let go in a Web window after Ctrl+` (the strip's title), handed on once
        self.up_seq = None
        self.up_wanted = False
        self.on_ctrl_up = None
        # 28 December 2026: Alt+Space or Alt+Home in a Web window (the strip's ninth word), handed on once
        self.word_seq = None
        self.word_wanted = None
        self.on_word = None
        # 28 December 2026: the letters typed after Alt+Space in a Web window (the strip's tenth word), handed on once
        self.typed_seq = None
        self.typed_wanted = None
        self.on_typed = None
        self.log = log
        self.labels = {}                # con id -> what the window is, for the log ("desk", "web site tax", ...)
        self.lock_state = tclock.STATE  # the session lock's state file (thinclient-lock, root)
        # 28 December 2026 (tcabove.py): the Desk's popup over the Web window: None, or {'box': (x, y, width, height)
        # in sway's pixels, 'window': its con id once it is there, 'token'}
        self.over = None
        self.dialogs = {}               # con id -> pid: a program's dialog window (file chooser, save, print), above its own
        self.seen = set()               # con ids placed already (the sweep): a "new" event never names one of them
        self.on_over_end = None

    def users(self, web_uid, kiosk_uid):
        self.web_uid, self.kiosk_uid = web_uid, kiosk_uid

    def locked(self):
        """The session lock: None when the screen is not locked, else the lock browser's pid (0 before it runs)."""
        return tclock.locked_pid(self.lock_state)

    def is_lock_window(self, pid):
        """A window of the lock browser (thinclient-lock places it itself; nothing here touches it)."""
        locked = self.locked()
        return bool(locked) and pid == locked

    def command(self, text):
        if self.locked() is not None:
            # The screen is locked: nothing is brought forward, given the keyboard, made full screen or switched to.
            text = tclock.while_locked(text)
            if not text:
                return []
        ipc = self.connect()
        try:
            answer = ipc.request(RUN_COMMAND, text)
        finally:
            ipc.close()
        failed = [a.get('error', 'refused') for a in answer if isinstance(a, dict) and not a.get('success')]
        if failed:
            raise IpcError('sway refused: ' + '; '.join(str(f) for f in failed)[:200])
        return answer

    def _query(self, kind):
        ipc = self.connect()
        try:
            return ipc.request(kind)
        finally:
            ipc.close()

    # ---------- what is on the screen ----------

    def views(self):
        """Every window: {'id', 'pid', 'uid', 'app_id', 'workspace', 'focused', 'fullscreen', 'app'}, oldest first;
        app: Chromium's app windows (app id "chrome-..."), the Desk's own window when the Web app is on."""
        try:
            tree = self._query(GET_TREE)
        except IpcError:
            return []
        out, stack = [], [(tree, None, False)]
        while stack:
            node, ws, floating = stack.pop()
            if node.get('type') == 'workspace':
                ws = node.get('name')
            floating = floating or node.get('type') == 'floating_con'
            if node.get('pid') and isinstance(node.get('id'), int):
                out.append({'id': node['id'], 'pid': node.get('pid'), 'uid': owner_uid(node.get('pid'), self.proc),
                            'app_id': str(node.get('app_id') or ''), 'workspace': ws,
                            'focused': bool(node.get('focused')), 'fullscreen': bool(node.get('fullscreen_mode')),
                            'app': str(node.get('app_id') or '').startswith('chrome-'),
                            'title': str(node.get('name') or ''), 'floating': floating,
                            'marks': [m for m in node.get('marks') or [] if isinstance(m, str)],
                            'rect': node.get('rect') or {}})
            for child in reversed(node.get('floating_nodes', [])):
                stack.append((child, ws, True))
            for child in reversed(node.get('nodes', [])):
                stack.append((child, ws, floating))
        return sorted(out, key=lambda v: v['id'])

    def _web(self, views=None):
        return [v for v in (self.views() if views is None else views)
                if self.web_uid is not None and v['uid'] == self.web_uid]

    def desk_window(self, views=None):
        """The Desk's own window: the kiosk user's oldest (the kiosk browser's first window, made at sway's start)."""
        kiosk = [v for v in (self.views() if views is None else views)
                 if self.kiosk_uid is not None and v['uid'] == self.kiosk_uid]
        return kiosk[0] if kiosk else None

    def web_running(self):
        return bool(self._web())

    def web_shown(self):
        return any(v['workspace'] != SCRATCH for v in self._web())

    def web_focused(self):
        return any(v['focused'] for v in self._web())

    def _screen(self):
        """The Desk's workspace (width, height) in sway's pixels and the screen's scale, or None."""
        width = height = None
        output, scale = None, 1.0
        try:
            for ws in self._query(GET_WORKSPACES):
                if ws.get('name') == DESK:
                    rect = ws.get('rect') or {}
                    width, height, output = rect.get('width'), rect.get('height'), ws.get('output')
            for out in self._query(GET_OUTPUTS):
                if out.get('name') == output and isinstance(out.get('scale'), (int, float)) and out['scale'] > 0:
                    scale = float(out['scale'])
        except IpcError:
            pass
        if not isinstance(width, int) or not isinstance(height, int) or width <= 0 or height <= 0:
            return None
        return width, height, scale

    def area(self):
        """Where the Web window goes, relative to the Desk's workspace: (y, width, height) in sway's pixels. The Desk
        bar's height is in the screen's pixels; sway's are those divided by the screen's scale."""
        screen = self._screen()
        if screen is None:
            return None
        width, height, scale = screen
        top = min(math.ceil(self.top / scale), height - 1)
        return top, width, height - top

    def strip_height(self, area):
        """P257: the strip's row in sway's pixels (its title gives it in screen pixels), never all of the area."""
        screen = self._screen()
        if area is None or screen is None or not self.strip_px:
            return 0
        px = max(STRIP_MIN, min(STRIP_MAX, self.strip_px))
        return min(math.ceil(px / screen[2]), area[2] - 1)

    def _web_commands(self, view, show, area):
        """The commands that put one Web window where it belongs: floating, never full screen, under the Desk bar;
        shown (with the keyboard) or in the scratchpad."""
        c = f"[con_id={view['id']}]"
        cmds = []
        if view['fullscreen']:
            cmds.append(f'{c} fullscreen disable')
        if show and view['workspace'] == SCRATCH:
            cmds.append(f'{c} scratchpad show')
        elif show and view['workspace'] != DESK:
            cmds.append(f'{c} move container to workspace {DESK}')
        cmds.append(f'{c} floating enable')
        if area:
            top, width, height = area
            cmds += [f'{c} resize set width {width} px height {height} px', f'{c} move position 0 {top}']
        if not show and view['workspace'] != SCRATCH:
            cmds.append(f'{c} move scratchpad')
        return cmds

    # ---------- P257: the tab strip ----------

    def _is_strip(self, app_id):
        return STRIP_APP in str(app_id or '')

    def _assign(self, cid, app_id, title=''):
        """A new Web window: the strip (by its app id), or a site's. A site's window is the one thinclient-web-ctl
        opened for it (expected), or another window of the same app (a site's second window), or else it belongs to
        the site in front (a window a site opened)."""
        if cid == self.strip or cid in self.groups:
            return
        if self._is_strip(app_id):
            if self.strip is None:
                self.strip, self.open_seq = cid, None
                self._strip_title(title)
                return
        app_id = str(app_id or '')
        self.app_ids[cid] = app_id
        same = [self.groups[c] for c, a in self.app_ids.items() if c != cid and a and a == app_id and c in self.groups]
        now = self.clock()
        for site in [s for s, t in self.pending.items() if now - t > PENDING_SECONDS]:
            del self.pending[site]
        for tab in [t for t, (w, _h) in self.pending_address.items() if now - w > PENDING_SECONDS]:
            del self.pending_address[tab]
        typed = [t for t, (_w, h) in self.pending_address.items() if h and h == app_host(app_id).lower()]
        if typed:
            # a typed address's window, known by its host (before "same": it may be a listed site's address too)
            del self.pending_address[typed[0]]
            self.groups[cid] = typed[0]
        elif same:
            self.groups[cid] = same[0]
        elif self.pending:
            site = min(self.pending, key=self.pending.get)
            del self.pending[site]
            self.groups[cid] = site
        else:
            self.groups[cid] = self.active or None

    def take_switch(self):
        """20 December 2026: True once after Ctrl+` in a Web window asked for the Desk."""
        with self.lock:
            wanted, self.switch_wanted = self.switch_wanted, False
            return wanted

    def take_ctrl_up(self):
        """28 December 2026: True once after Ctrl was let go in a Web window after Ctrl+`."""
        with self.lock:
            wanted, self.up_wanted = self.up_wanted, False
            return wanted

    def take_word(self):
        """28 December 2026: "commands" or "home" once after Alt+Space or Alt+Home in a Web window, else None; 1 January
        2027: "app-previous" after Ctrl+Shift+` there."""
        with self.lock:
            wanted, self.word_wanted = self.word_wanted, None
            return wanted

    def take_typed(self):
        """28 December 2026: the letters typed after Alt+Space in a Web window, once ('' when none), else None."""
        with self.lock:
            wanted, self.typed_wanted = self.typed_wanted, None
            return wanted

    def take_address(self):
        """27 December 2026: the (tab, address) typed in a + tab since the last call, or None."""
        with self.lock:
            wanted, self.address_wanted = self.address_wanted, None
            return wanted

    def take_desk_link(self):
        """P276: the Desk address a Web page asked for since the last call, or None."""
        with self.lock:
            link, self.desk_link = self.desk_link, None
            return link

    def _forget(self, cid):
        if cid == self.strip:
            self.strip, self.active, self.strip_px, self.open_seq = None, '', 0, None
        self.groups.pop(cid, None)
        self.app_ids.pop(cid, None)

    def _strip_title(self, title):
        """The strip's title: the site in front, the row's height, and a request to open a site. Returns the site to
        open (once per request), or None."""
        m = STRIP_TITLE.match(title or '')
        if not m:
            return None
        self.active = '' if m.group(1) == '-' else m.group(1)
        self.strip_px = int(m.group(2))
        if m.group(9) and m.group(9) != '-' and m.group(9) != self.switch_seq:
            self.switch_seq = m.group(9)         # Ctrl+` in a Web window: to the Desk (once per press)
            self.switch_wanted = True
        if m.group(14) and m.group(14) != self.up_seq:
            # Ctrl let go after Ctrl+` (once per release); the first title seen only gives the start value
            if self.up_seq is not None and m.group(14) != '-':
                self.up_wanted = True
            self.up_seq = m.group(14)
        if m.group(15) and m.group(15) != self.word_seq:
            # Alt+Space or Alt+Home (once per press); the first title seen only gives the start value
            if self.word_seq is not None and m.group(15) != '-':
                self.word_wanted = m.group(17)
            self.word_seq = m.group(15)
        if m.group(18) and m.group(18) != self.typed_seq:
            # the letters typed after Alt+Space (once per SEQ); the first title seen only gives the start value
            if self.typed_seq is not None and m.group(18) != '-':
                self.typed_wanted = typed_text(m.group(20))
            self.typed_seq = m.group(18)
        if m.group(7) and m.group(7) != self.desk_seq:
            # P276: a Web page tried to open an address of the Desk: it goes to the Desk (once per request)
            self.desk_seq = m.group(7)
            self.desk_link = desk_path(m.group(8))
        if m.group(11) and m.group(11) != self.address_seq:
            # 27 December 2026: an address typed in a + tab: its window (once per request)
            self.address_seq = m.group(11)
            url = typed_address(m.group(13))
            if url:
                self.pending_address[m.group(12)] = (self.clock(), address_host(url))
                self.address_wanted = (m.group(12), url)
        if m.group(4) and m.group(5) != self.open_seq:
            self.open_seq = m.group(5)
            site = m.group(4)
            if site not in self.groups.values() and site not in self.pending:
                self.pending[site] = self.clock()
                return site
        return None

    def expect(self, site):
        """thinclient-web-ctl is opening this site's window: the next new Web window of a new app is it, and it is the
        one in front."""
        with self.lock:
            self.pending[site] = self.clock()
            self.active = site

    def reset_tabs(self):
        """The Web session was wiped: no strip, no sites, nothing expected."""
        with self.lock:
            self.strip, self.active, self.strip_px, self.open_seq = None, '', 0, None
            self.desk_seq = self.desk_link = None
            self.switch_seq, self.switch_wanted = None, False
            self.up_seq, self.up_wanted = None, False
            self.word_seq, self.word_wanted = None, None
            self.typed_seq, self.typed_wanted = None, None
            self.address_seq = self.address_wanted = None
            self.pending_address.clear()
            self.groups.clear()
            self.app_ids.clear()
            self.pending.clear()

    def is_open(self, site):
        with self.lock:
            return site in self.groups.values() or site in self.pending

    def activate(self, site):
        """The Desk's menu asked for a site that is open: it comes to the front (the strip follows, through Chromium's
        focus). False when it has no window."""
        with self.lock:
            if self.strip is None or site not in self.groups.values():
                return False
            self.active = site
            if self.shown:
                self._apply()
            return True

    def _layout(self, views=None, focus=True):
        """Every Web window where it belongs. With the strip: the strip under the Desk bar (all of the area on the tiles,
        its row only while a site is in front), the site in front under the row, every other site in the scratchpad
        with its pages. Without it: every Web window under the Desk bar, as before P257."""
        everything = self._web(views)
        with self.lock:
            dialogs = [v for v in everything if v['id'] in self.dialogs]
        web = [v for v in everything if v not in dialogs]
        return self._layout_sites(web, focus) + self._layout_dialogs(dialogs, focus)

    def _layout_dialogs(self, dialogs, focus):
        """28 December 2026: the Web app's dialogs, after its windows: hidden with them, or shown over them, centred,
        the newest with the keyboard."""
        cmds = []
        for view in dialogs:
            c = f"[con_id={view['id']}]"
            if not self.shown:
                if view['workspace'] != SCRATCH:
                    cmds.append(f'{c} move scratchpad')
                continue
            if view['workspace'] == SCRATCH:
                cmds += [f'{c} scratchpad show', f'{c} floating enable'] + self._fit(c, view['rect'], DESK)
        if self.shown and dialogs and focus:
            cmds.append(f"[con_id={dialogs[-1]['id']}] focus")
        return cmds

    def _layout_sites(self, web, focus):
        area = self.area()
        cmds = []
        strip = [v for v in web if v['id'] == self.strip]
        if not strip:
            for view in web:
                cmds += self._web_commands(view, self.shown, area)
            if self.shown and web and focus:
                cmds.append(f"[con_id={web[-1]['id']}] focus")      # the newest: a site's second window, if open
            return cmds
        row = self.strip_height(area)
        front = [v for v in web if v['id'] != self.strip and self.active and self.groups.get(v['id']) == self.active]
        strip_area = area
        if area and front and row:
            strip_area = (area[0], area[1], row)
        if self.shown or strip[0]['workspace'] != SCRATCH:
            cmds += self._web_commands(strip[0], self.shown, strip_area)
        site_area = (area[0] + row, area[1], area[2] - row) if area else None
        for view in web:
            if view['id'] == self.strip:
                continue
            show = self.shown and view in front
            if not show and view['workspace'] == SCRATCH:
                continue        # already waiting (sway refuses any change to a hidden scratchpad window)
            cmds += self._web_commands(view, show, site_area)
        if self.shown and focus:
            target = front[-1] if front else strip[0]
            cmds.append(f"[con_id={target['id']}] focus")
        return cmds

    def _apply(self, views=None, focus=True):
        cmds = self._layout(views, focus)
        if cmds:
            self.command('; '.join(cmds))
        return cmds

    def relayout(self):
        """Place every Web window again (a moment after a window opened: Chromium sets its own size)."""
        try:
            with self.lock:
                if self.shown:
                    self._apply(focus=False)
        except (IpcError, OSError):
            pass

    def on_event(self, change, con):
        """P257: a Web window's title changed (the strip's), it got the keyboard, or it closed. Returns the site to
        open, if the strip asked for one (the caller hands it to thinclient-web-ctl outside the lock)."""
        cid = con.get('id')
        if not isinstance(cid, int):
            return None
        with self.lock:
            if change == 'close':
                was = cid == self.strip or cid in self.groups
                self._forget(cid)
                if was and self.shown:
                    self._apply(focus=False)
                return None
            if self.web_uid is None or owner_uid(con.get('pid'), self.proc) != self.web_uid:
                return None
            if change == 'title':
                if cid != self.strip and self.strip is None and self._is_strip(con.get('app_id')):
                    self._forget(cid)
                    self._assign(cid, con.get('app_id'), str(con.get('name') or ''))
                    if self.shown:
                        self._apply()
                    return None
                if cid != self.strip:
                    return None
                before = self.active
                site = self._strip_title(str(con.get('name') or ''))
                if self.shown:
                    try:
                        self._apply(focus=self.active != before or site is not None)
                    except IpcError:
                        pass            # the site to open is handed on all the same
                return site
            if change == 'focus' and cid == self.strip and self.active and self.shown:
                # the person clicked the strip while a site is in front: the site keeps the keyboard and stays on top
                front = [v for v in self._web() if v['id'] != self.strip and self.groups.get(v['id']) == self.active
                         and v['workspace'] != SCRATCH]
                if front:
                    self.command(f"[con_id={front[-1]['id']}] focus")
        return None

    # ---------- the interface ----------

    def show_desk(self):
        """The Web windows go to the scratchpad; sway then gives the keyboard to the window under them (the Desk).
        Nothing else is focused here: focusing past a full-screen kiosk window would end its full screen."""
        self.shown = False
        self.over_end('desk', refocus=False)    # 28 December 2026: a popup over the Web window goes with it
        try:
            cmds = [f"[con_id={v['id']}] move scratchpad" for v in self._web() if v['workspace'] != SCRATCH]
            if cmds:
                self.command('; '.join(cmds))
        except IpcError:
            pass                        # no sway (the kiosk is starting): the Desk is all there is

    def desk_in_front(self):
        """28 December 2026 (tcbox.py): the Desk's workspace is the focused one (not Guest's, not the lock's)."""
        try:
            return any(ws.get('focused') and ws.get('name') == DESK for ws in self._query(GET_WORKSPACES))
        except IpcError:
            return False

    def box_front(self, keys_off_seconds):
        """28 December 2026 (tcbox.py): a message box of the Desk is open while the Web window is in front. sway first
        goes into the mode in which the keys that answer a box do nothing, the timer that ends it is set, and then the
        Web windows go to the scratchpad (the Desk gets the keyboard); after keys_off_seconds sway is back in its default
        mode (tried again if sway does not answer; a newer box's timer replaces an older one's). The mode also ends
        when the watch (re)connects, so a restart of thinclient-web-ctl within that second never leaves it on. Never
        while the screen is locked (command() leaves "mode" out then; a lock that comes in between gets its mode
        back)."""
        if self.locked() is not None:
            return False
        with self.lock:
            self.box_serial = self.box_serial + 1
            serial = self.box_serial
            self.box_keys_off = True
            try:
                self._box_mode(tcbox.MODE)
            except (IpcError, OSError):
                self.box_keys_off = False
                self.box_mode_now = None
                return False
            self.box_mode_now = tcbox.MODE
        self.later(keys_off_seconds, lambda: self._box_keys_on(serial))
        self.show_desk()
        return True

    def _box_mode(self, mode):
        if self.command('mode ' + mode) and self.locked() is not None:
            # the lock came between the check and the command: its own mode back (straight to sway: command() would
            # leave it out)
            ipc = self.connect()
            try:
                ipc.request(RUN_COMMAND, 'mode ' + tclock.MODE)
            finally:
                ipc.close()

    def _box_keys_on(self, serial, tries=BOX_KEYS_TRIES):
        # under the lock, so a deaf() at the same moment sees either the keys still off (it only notes) or the mode
        # sway accepted here (review of 29 December 2026)
        with self.lock:
            if serial != self.box_serial:
                return                      # a newer box: its own timer ends the mode
            try:
                self._box_mode(self.box_then)
            except (IpcError, OSError):
                self.box_mode_now = None
                if tries > 1:               # sway did not answer: again shortly (no sway at all: the kiosk is starting)
                    self.later(BOX_KEYS_RETRY_SECONDS, lambda: self._box_keys_on(serial, tries - 1))
                else:
                    # the last try: the keys count as on again, so the next deaf() or box sets sway's mode and
                    # Enter, Space, Esc and Tab never stay dead once sway is back (review of 29 December 2026)
                    self.box_keys_off = False
                return
            self.box_mode_now = self.box_then
            self.box_keys_off = False

    def box_keys_reset(self):
        """The watch (re)connected: the keys that answer a box work (sway's default mode), unless the screen is locked
        (command() leaves "mode" out then)."""
        with self.lock:
            self.box_serial = self.box_serial + 1     # a timer still waiting changes nothing more
            self.box_keys_off = False
            self.box_then = 'default'
            self.rest_mode, self.deaf_on = 'default', False     # web-ctl's next round sets them again
            try:
                self._box_mode('default')
            except (IpcError, OSError):
                self.box_mode_now = None
                return
            self.box_mode_now = 'default'

    def _sway_mode(self):
        """sway's key mode now, as it says, or the one it last accepted from here (None: not known)."""
        try:
            ipc = self.connect_quick()
            try:
                name = ipc.request(GET_BINDING_STATE).get('name')
            finally:
                ipc.close()
        except (IpcError, OSError, LookupError, TypeError, ValueError, AttributeError):
            return self.box_mode_now
        return name if isinstance(name, str) else self.box_mode_now

    def deaf(self, on):
        """29 December 2026 (tcbox.py): while a Desk that does not answer is in front, sway takes Ctrl+` (its mode
        tcbox.DEAF_MODE; the watch hears it and calls on_web_back), so the way back to the Browser never runs through
        the Desk's page. Off: the default mode. Called at every round of thinclient-web-ctl's tick, so a failed change is
        tried again. While the keys are off for a box, the mode is only noted (the timer sets it, under the same lock);
        while locked nothing is sent (the lock owns sway's mode) and the mode is not known afterwards; otherwise sway's
        own mode is compared, so a lock that came and went between two rounds, or an "off" sway refused, is put right.
        Only a change is sent. 1 January 2027: "off" is the resting mode (keys(), tcfrozen.KEYS_MODE or 'default')."""
        with self.lock:
            self.deaf_on = bool(on)
            return self._settle(tcbox.DEAF_MODE if on else self.rest_mode)

    def keys(self, on):
        """1 January 2027 (tcfrozen.py): sway takes Ctrl+` and Ctrl+Shift+` (tcfrozen.KEYS_MODE; the watch hears them and
        calls on_app_key) while the Desk's page answers key-taken and its window has the keyboard; else sway's default
        mode, and the key is the page's as before. The deaf mode, when asked, wins. As deaf(): only noted while a box's
        keys are off (the timer sets it), nothing sent while locked, only a change sent."""
        with self.lock:
            self.rest_mode = tcfrozen.KEYS_MODE if on else 'default'
            return self._settle(tcbox.DEAF_MODE if self.deaf_on else self.rest_mode)

    def _settle(self, mode):
        """sway's mode to `mode` when no box holds the keys and the screen is not locked (self.lock held)."""
        self.box_then = mode
        if self.box_keys_off:
            return True
        if self.locked() is not None:
            self.box_mode_now = None
            return False
        if self._sway_mode() == mode:
            self.box_mode_now = mode
            return False
        try:
            self._box_mode(mode)
        except (IpcError, OSError):
            self.box_mode_now = None
            return False
        self.box_mode_now = mode
        return True

    def set_top(self, top):
        """The Desk's report of its top row's height without a show (POST /web/top, 29 December 2026: once when the row
        is drawn after the sign-in and whenever it changes, by zoom, window size or a second line): kept as show_web
        keeps its number; a later show_web with its own number wins. The Web window, when it is on the screen, and every
        open dialog are put below the row again. Returns False for a value that is not a whole number."""
        top = clamp_top(top)
        if top is None:
            return False
        changed = top != self.top
        self.top = top
        if changed:
            self._place_again()
        return True

    def reset_top(self):
        """The session ended (the Desk's sign-out, a kiosk start): the next Desk's row is not known yet, so the start
        height again (the display scale may have changed with the new settings)."""
        self.top = start_top(browser_scale(log=log))

    def _place_again(self):
        """The Web window and each open dialog, each on its own: one refused (a window gone in a hide race, no sway while
        the kiosk starts) never leaves the others where they were (review of 2cd722055). The number is kept for the next
        placing in any case."""
        try:
            with self.lock:
                if self.shown:
                    self._apply(focus=False)
        except (IpcError, OSError):
            pass
        with self.lock:
            dialogs = list(self.dialogs)
        for cid in dialogs:
            try:
                self.keep_inside(cid)
            except (IpcError, OSError):
                pass

    def show_web(self, top=None):
        top = clamp_top(top)
        if top is not None:
            self.top = top
        self.shown = True
        try:
            self._query(GET_WORKSPACES)             # sway is there (the browser may still be starting)
            with self.lock:
                self._apply()
                dialogs = list(self.dialogs)
        except IpcError as exc:
            raise NotAvailable(str(exc)) from None
        # A dialog placed before the Desk said its top row's height (start_top until then: the display scale is known,
        # the Desk's zoom is not) may stand too high: every open dialog is put inside its box again (review of
        # 108f58bf8, 29 December 2026).
        for cid in dialogs:
            self.keep_inside(cid)

    def sandbox_socket(self, path, gid):
        runtime = self.runtime
        if runtime is None:
            import pwd
            runtime = f'/run/user/{pwd.getpwnam("kiosk").pw_uid}'
        display = wayland_display(runtime)
        if not display:
            raise NotAvailable('sway\'s Wayland socket is not there')
        try:
            return tcwayland.create_listener(display, path, gid, instance_id=str(int(time.time())))
        except tcwayland.WaylandError as exc:
            raise NotAvailable(str(exc)) from None

    def place(self, container, web_uid, kiosk_uid):
        """Where a new window belongs, by the user its program runs as: the Web user's float under the Desk bar, shown
        or hidden as the Web app is, and never full screen (the Desk bar must stay reachable); the kiosk's Desk
        window fills the workspace (out of full screen when it is an app window, so the Web window can float above
        it); any other kiosk window beside an app-window Desk is made full screen (no browser bars); anything else is
        closed."""
        cid = container.get('id')
        uid = owner_uid(container.get('pid'), self.proc)
        if not isinstance(cid, int) or self.is_lock_window(container.get('pid')):
            return None
        c = f'[con_id={cid}]'
        if self.personal_uid is not None and uid == self.personal_uid and not self.is_dialog(cid):
            cmd = '; '.join(self._personal_commands(cid))
        elif uid == web_uid and not self.is_dialog(cid):
            with self.lock:
                self._assign(cid, container.get('app_id'), str(container.get('name') or ''))
                if self.strip is None:
                    view = {'id': cid, 'workspace': None, 'fullscreen': bool(container.get('fullscreen_mode'))}
                    cmds = self._web_commands(view, self.shown, self.area())
                    if self.shown:
                        cmds.append(f'{c} focus')
                    cmd = '; '.join(cmds)
                else:
                    # P257: every Web window again (the strip, the site in front, the others hidden); the new window
                    # gets the keyboard only when it is the strip or belongs to the site in front
                    front = cid == self.strip or (self.active and self.groups.get(cid) == self.active)
                    try:
                        cmd = '; '.join(self._layout(focus=bool(front)))
                    except IpcError:
                        cmd = ''
        elif uid == kiosk_uid and self.is_over_window(cid):
            cmd = self._over_commands(cid, container)       # 28 December 2026: the Desk's popup over the Web window
        elif self.is_dialog(cid) and uid is not None and uid in (web_uid, kiosk_uid, self.personal_uid):
            cmd = '; '.join(self._dialog_commands(cid, uid, container, web_uid))
        elif uid == kiosk_uid:
            cmd = f'{c} move container to workspace {DESK}'
            desk = self.desk_window()
            if desk is None or desk['id'] == cid:           # the Desk's own window
                if str(container.get('app_id') or '').startswith('chrome-'):
                    cmd += f'; {c} floating disable; {c} fullscreen disable'
            elif desk['app']:
                # a page the Desk opened in a new window: under the Desk bar first (P276: where it stays when sway ends
                # its full screen), then full screen, so it shows no browser bars
                cmd += '; ' + '; '.join(self._under_bar(cid)) + f'; {c} fullscreen enable'
        else:
            cmd = f'{c} kill'
        try:
            self.command(cmd)
        except IpcError:
            pass
        return cmd

    # ---------- 28 December 2026: dialog windows ----------

    def note_dialog(self, con, views=None):
        """A new window (sway's "new" event only) is a program's dialog when sway floats it by itself, or by the second
        sign (_gtk_window). sway sends "new" before it floats the window (sway 1.10.1, view_map; the event says "con"),
        so the floating comes from sway's tree, read here, after that: GTK's dialogs name their parent window
        (xdg-foreign, which this sway offers) or ask for a fixed size, and sway floats exactly those (seen in the
        virtual PC, 28 December 2026: Guest's and the Desk's file chooser). A window placed before (self.seen) never
        counts, nor one Chromium names as its own (OWN_APP_IDS: a site's or Guest's window), asked before the tree: our
        own placing (_apply, keep_desk_alone) can float such a window before its "new" event is read. True when it is
        one."""
        cid = con.get('id')
        if not isinstance(cid, int) or self.is_lock_window(con.get('pid')) or cid in self.seen or \
                str(con.get('app_id') or '').startswith(OWN_APP_IDS):
            return False
        props = con.get('window_properties') or {}
        floating = con.get('type') == 'floating_con' or props.get('window_type') in DIALOG_TYPES or \
            bool(props.get('transient_for'))
        views = self.views() if views is None else views
        if not floating:
            here = [v for v in views if v['id'] == cid]
            floating = bool(here and here[0]['floating'])
        if not floating and not self._gtk_window(cid, con, views):
            return False
        with self.lock:
            self.dialogs[cid] = con.get('pid')
        return True

    def _gtk_window(self, cid, con, views):
        """The second sign: sway did not float the Web app's file chooser (seen in the virtual PC, 28 December 2026: tiled
        at its "new" event). Likely timing (from reading, not proven): Chromium shows the dialog without waiting for its
        parent's handle, and sway decides once; so any of the three (Desk, Web, Guest) can come tiled, and both signs
        hold for all. Chromium names its own windows: its --class
        ("thinclient-...") or "chrome-..." for an app window; GTK's dialogs inside it carry another name ("chromium").
        So a window of one of our browsers whose name is neither, while the same program already has a window with
        another name, is a dialog."""
        app_id = str(con.get('app_id') or '')
        uid = owner_uid(con.get('pid'), self.proc)
        if not app_id or app_id.startswith(OWN_APP_IDS) or uid is None or \
                uid not in (self.web_uid, self.kiosk_uid, self.personal_uid):
            return False
        return any(v['pid'] == con.get('pid') and v['id'] != cid and v['app_id'] and v['app_id'] != app_id
                   for v in views)

    def known_dialogs(self, views=None):
        """After a restart of the window service: the dialogs it marked before (sway keeps a window's marks), so a
        dialog open then stays a dialog."""
        found = []
        for v in (self.views() if views is None else views):
            if any(m.startswith(DIALOG_MARK) for m in v.get('marks', ())):
                with self.lock:
                    self.dialogs[v['id']] = v['pid']
                found.append(v['id'])
        return found

    def is_dialog(self, cid):
        with self.lock:
            return cid in self.dialogs

    def forget_dialog(self, cid):
        with self.lock:
            self.seen.discard(cid)
            return self.dialogs.pop(cid, None) is not None

    def _dialog_commands(self, cid, uid, container, web_uid):
        """A dialog: on its program's workspace, never full screen, floating, inside its box (_box: on the Desk's
        workspace below the Desk's top row), centred there, with
        the keyboard (sway raises a focused floating window above every other window of the workspace). A Web dialog
        while the Web app is hidden waits in the scratchpad with the Web windows."""
        c = f'[con_id={cid}]'
        if uid == web_uid and not self.shown:
            return [f'{c} move scratchpad']
        space = PERSONAL if uid == self.personal_uid else DESK
        cmds = [f'{c} mark --add {DIALOG_MARK}{cid}', f'{c} move container to workspace {space}']
        if container.get('fullscreen_mode'):
            cmds.append(f'{c} fullscreen disable')
        cmds.append(f'{c} floating enable')
        # its size from sway's tree: the "new" event's own rect is not yet the window's (seen in the virtual PC,
        # 28 December 2026: width 0, height -25 for GTK's file chooser, then 1124 by 822 on an 800-pixel screen)
        here = [v for v in self.views() if v['id'] == cid]
        rect = here[0]['rect'] if here else (container.get('rect') or {})
        cmds += self._fit(c, rect, space)
        with self.lock:
            newest = max([d for d, p in self.dialogs.items() if p == self.dialogs.get(cid)] or [cid])
        return cmds + ([f'{c} focus'] if newest == cid else [])

    def _box(self, name):
        """Where a dialog of that workspace may stand, relative to the workspace: (x, y, width, height) in sway's pixels,
        or None. On the Desk's workspace (the Desk's and the Web app's dialogs) below the Desk's top row, as the Web
        window is (area): a Desk dialog left open while the Web app is in front never shows a strip over the top row
        (the reviewer of a0569f91b, case 7, 29 December 2026). On Guest's workspace below End (END_HEIGHT at the
        browser's display scale), across the whole width."""
        room = self._room(name)
        if room is None:
            return None
        width, height = room
        if name == PERSONAL:
            top = min(round(END_HEIGHT * browser_scale(log=self.log)), height - 1)
            return 0, top, width, height - top
        area = self.area() if name == DESK else None
        if area is not None:
            top = min(area[0], height - 1)
            return 0, top, width, height - top
        return 0, 0, width, height

    def _fit(self, c, rect, space):
        """The commands that make a dialog fit its box (_box) and centre it there."""
        box = self._box(space)
        if box is None or not isinstance(rect.get('width'), int) or not isinstance(rect.get('height'), int):
            return [f'{c} move position center']
        x, y, width, height = box
        w, h = min(rect['width'], width), min(rect['height'], height)
        cmds = [f'{c} resize set width {w} px height {h} px'] if (w, h) != (rect['width'], rect['height']) else []
        return cmds + [f'{c} move position {x + (width - w) // 2} px {y + (height - h) // 2} px']

    def _room(self, name):
        """A workspace's own size in sway's pixels, or None."""
        try:
            for ws in self._query(GET_WORKSPACES):
                rect = ws.get('rect') or {}
                if ws.get('name') == name and isinstance(rect.get('width'), int) and rect['width'] > 0 and \
                        isinstance(rect.get('height'), int) and rect['height'] > 0:
                    return rect['width'], rect['height']
        except IpcError:
            pass
        screen = self._screen()
        return (screen[0], screen[1]) if screen else None

    def front_dialog(self, con):
        """Another window of a program with an open dialog got the keyboard (a click on the window behind it or on an
        older dialog, the lock's end, Ctrl+` back): its newest dialog gets it back and comes in front. Returns the
        command, or None."""
        cid, pid = con.get('id'), con.get('pid')
        if not isinstance(cid, int) or not pid:
            return None
        with self.lock:
            mine = [d for d, p in self.dialogs.items() if p == pid]
        if not mine:
            return None
        here = {v['id']: v for v in self.views()}
        mine = [d for d in mine if d in here and here[d]['workspace'] != SCRATCH]
        if not mine:
            return None
        newest = max(mine)
        self.later(REPLACE_SECONDS, lambda: self.keep_inside(newest))
        if cid == newest:
            return None
        # the newest: a question over a dialog ("Replace the file?" over Save as) waits for nothing, the older one does
        cmd = f'[con_id={newest}] focus'
        try:
            self.command(cmd)
        except IpcError:
            return None
        return cmd

    def keep_inside(self, cid):
        """A dialog that grew past its box (_box) or out of it (GTK's file chooser asks for 822 pixels again when it gets
        the keyboard back, on an 800-pixel screen; seen in the virtual PC, 28 December 2026) is made to fit and centred
        again. Returns the command, or None when it fits."""
        here = [v for v in self.views() if v['id'] == cid and v['workspace'] != SCRATCH]
        if not here or not self.is_dialog(cid):
            return None
        space = here[0]['workspace']
        rect, box = here[0]['rect'], self._box(space)
        if box is None or not all(isinstance(rect.get(k), int) for k in ('x', 'y', 'width', 'height')):
            return None
        ws = [w for w in self._workspaces() if w.get('name') == space]
        left, top = ((ws[0].get('rect') or {}).get('x', 0), (ws[0].get('rect') or {}).get('y', 0)) if ws else (0, 0)
        left, top = left + box[0], top + box[1]
        width, height = box[2], box[3]
        if rect['width'] <= width and rect['height'] <= height and rect['x'] >= left and rect['y'] >= top and \
                rect['x'] + rect['width'] <= left + width and rect['y'] + rect['height'] <= top + height:
            return None
        c = f'[con_id={cid}]'
        cmd = '; '.join(self._fit(c, rect, space))
        try:
            self.command(cmd)
        except IpcError:
            return None
        return cmd

    def _workspaces(self):
        try:
            return self._query(GET_WORKSPACES)
        except IpcError:
            return []

    def _personal_commands(self, cid):
        """P236, items 177-177c (owner, 28 December 2026: "lets just keep End only"): a personal window goes to its own
        workspace, never full screen (its tab row and End over it stay). The first fills the workspace without sway's
        title row (no tabbed layout, replacing P236's "layout tabbed" of 13 December 2026): the person sees the
        browser's own tab row only. Our extension makes every further window a tab of the first; a window it cannot
        (a page's popup-type window) floats over the first, the screen's whole size, so End lies over its window
        buttons too, and closing it shows the first again. A dialog is not one of these (see note_dialog)."""
        c = f'[con_id={cid}]'
        cmds = [f'{c} move container to workspace {PERSONAL}', f'{c} fullscreen disable']
        others = [v for v in self.views() if v['uid'] == self.personal_uid and v['id'] != cid and
                  not self.is_dialog(v['id'])]
        screen = self._screen() if others else None
        if screen is None:
            cmds.append(f'{c} floating disable')
        else:
            width, height, _scale = screen
            cmds += [f'{c} floating enable', f'{c} resize set width {width} px height {height} px',
                     f'{c} move position 0 0']
        return cmds + [f'{c} focus']

    def _under_bar(self, cid):
        """P276: a kiosk window other than the Desk floats under the Desk bar, the screen's full width (as the Web
        window), never tiled beside the Desk."""
        c = f'[con_id={cid}]'
        cmds = [f'{c} floating enable']
        area = self.area()
        if area:
            top, width, height = area
            cmds += [f'{c} resize set width {width} px height {height} px', f'{c} move position 0 {top}']
        return cmds

    def label(self, view, web_uid, kiosk_uid):
        """What a window is, for the log: never its title or path."""
        uid, cid = view.get('uid'), view.get('id')
        if uid == web_uid and web_uid is not None:
            if cid == self.strip:
                return 'web tab strip'
            site = self.groups.get(cid)
            host = app_host(view.get('app_id'))
            kind = 'app window' if host or str(view.get('app_id') or '').startswith('chrome-') else 'browser window'
            return f"web {kind} of site {site or '-'}" + (f' ({host})' if host else '')
        if uid == kiosk_uid and kiosk_uid is not None:
            desk = self.desk_window()
            if desk is None or desk['id'] == cid:
                return 'desk'
            host = app_host(view.get('app_id'))
            return 'desk ' + ('app window' + (f' ({host})' if host else '') if view.get('app')
                              else 'browser window')
        if self.personal_uid is not None and uid == self.personal_uid:
            return 'personal'
        return 'stranger'

    def keep_desk_alone(self, web_uid, kiosk_uid, views=None):
        """P276: the Desk is the only window tiled on its workspace, so the Desk bar keeps the screen's full width.
        A Web window found tiled there is placed as the Web app is; a kiosk window floats under the Desk bar; anything
        else is closed. Only while the Desk is an app window (with the Web app): a full-screen kiosk Desk covers its
        workspace anyway. Returns the commands sent."""
        views = self.views() if views is None else views
        desk = self.desk_window(views)
        if desk is None or not desk['app']:
            return []
        sent = []
        for v in views:
            if v['workspace'] != DESK or v['floating'] or v['fullscreen'] or v['id'] == desk['id'] or \
                    self.is_lock_window(v['pid']) or self.is_over_window(v['id']):
                continue
            what = self.labels.get(v['id']) or self.label(v, web_uid, kiosk_uid)
            self.log(f'window: tiled beside the Desk, placed again: {what}')
            if v['uid'] == web_uid:
                sent.append(self.place({'id': v['id'], 'pid': v['pid'], 'app_id': v['app_id']}, web_uid, kiosk_uid))
                continue
            cmd = '; '.join(self._under_bar(v['id'])) if v['uid'] == kiosk_uid else f"[con_id={v['id']}] kill"
            try:
                self.command(cmd)
            except IpcError:
                pass
            sent.append(cmd)
        return sent

    def refuse_fullscreen(self, container, web_uid, kiosk_uid):
        """A window asked for full screen: a Web window never gets it (it is placed again under the Desk bar); the
        Desk's app window neither (the Web window could not float above it). Returns the command, or None."""
        cid = container.get('id')
        if not isinstance(cid, int) or self.is_lock_window(container.get('pid')):
            return None
        uid = owner_uid(container.get('pid'), self.proc)
        if self.is_dialog(cid):
            return self.place(container, web_uid, kiosk_uid) if container.get('fullscreen_mode') else None
        if uid == kiosk_uid and kiosk_uid is not None and self.is_over_window(cid):
            # 28 December 2026: the Desk's popup over the Web window stays a small floating window at its box
            return self.place(container, web_uid, kiosk_uid) if container.get('fullscreen_mode') else None
        if not container.get('fullscreen_mode'):
            # P276: a page the Desk opened in a new window left its full screen (sway ends it when another window
            # gets the keyboard): it stays under the Desk bar, never tiled beside the Desk
            desk = self.desk_window() if uid == kiosk_uid and kiosk_uid is not None else None
            if desk and desk['id'] != cid and desk['app']:
                cmd = '; '.join(self._under_bar(cid))
                try:
                    self.command(cmd)
                except IpcError:
                    pass
                return cmd
            return None
        if self.personal_uid is not None and uid == self.personal_uid:
            cmd = f'[con_id={cid}] fullscreen disable'
            try:
                self.command(cmd)
            except IpcError:
                pass
            return cmd
        if uid == web_uid:
            self.settle(container, web_uid, kiosk_uid)
            return self.place(container, web_uid, kiosk_uid)
        if uid == kiosk_uid:
            desk = self.desk_window()
            if desk and desk['id'] == cid and desk['app']:
                cmd = f'[con_id={cid}] fullscreen disable'
                try:
                    self.command(cmd)
                except IpcError:
                    pass
                return cmd
        return None

    def settle(self, container, web_uid, kiosk_uid):
        """A Web window (and a dialog: GTK's file chooser grew to 1124 by 822 on an 800-pixel screen after it opened,
        seen in the virtual PC, 28 December 2026) is placed once more a moment later: Chromium sets its own size again just after it opens and
        after it leaves full screen, and sway keeps what a floating window's program asks for (seen in the virtual PC,
        12 December 2026: a new Web window 640 by 800, and as high as the screen after a refused full screen)."""
        again = {'id': container.get('id'), 'pid': container.get('pid')}
        self.later(REPLACE_SECONDS, lambda: self._place_quietly(again, web_uid, kiosk_uid))

    def _place_quietly(self, container, web_uid, kiosk_uid):
        try:
            self.place(container, web_uid, kiosk_uid)
        except (IpcError, OSError):
            pass

    # ---------- 28 December 2026: the Desk's popup over the Web window (tcabove.py) ----------

    def over_begin(self, box):
        """The Desk asks to show a popup over the Web window: box (x, y, width, height) in the screen's pixels relative
        to the Desk's page (the Desk's window fills the workspace). Returns the box in sway's pixels, kept within the
        workspace, or None when it cannot be now (no Web window on the screen, the screen locked, no sway, a box too
        small). The next new kiosk window within OVER_WAIT_SECONDS is the popup's window; a popup asked before goes."""
        if self.locked() is not None or not self.shown:
            return None
        screen = self._screen()
        if screen is None or not any(v['workspace'] != SCRATCH for v in self._web()):
            return None
        width, height, scale = screen
        x, y = math.floor(box[0] / scale), math.floor(box[1] / scale)
        w, h = min(math.ceil(box[2] / scale), width), min(math.ceil(box[3] / scale), height)
        if w < OVER_MIN or h < OVER_MIN:
            return None
        x, y = max(0, min(x, width - w)), max(0, min(y, height - h))
        self.over_end('replaced', refocus=False)
        token = object()
        with self.lock:
            self.over = {'box': (x, y, w, h), 'window': None, 'token': token}
        self.later(OVER_WAIT_SECONDS, lambda: self._over_expire(token))
        return x, y, w, h

    def _over_expire(self, token):
        with self.lock:
            waiting = self.over is not None and self.over['token'] is token and self.over['window'] is None
        if waiting:
            self.over_end('no window')

    def over_claim(self, con, kiosk_uid):
        """A new window (sway's "new" event only, never a window found at a reconnect): while a popup is asked for and
        has no window yet, the first new kiosk window other than the Desk's own is its window. True when taken."""
        cid = con.get('id')
        if kiosk_uid is None or not isinstance(cid, int) or owner_uid(con.get('pid'), self.proc) != kiosk_uid or \
                self.is_lock_window(con.get('pid')):
            return False
        with self.lock:
            if self.over is None or self.over['window'] is not None or cid in self.dialogs:
                return False
            desk = self.desk_window()
            if desk is None or desk['id'] == cid:
                return False
            self.over['window'] = cid
            return True

    def is_over_window(self, cid):
        with self.lock:
            return self.over is not None and self.over['window'] is not None and self.over['window'] == cid

    def _over_commands(self, cid, container):
        """The popup's window: on the Desk's workspace, never full screen, floating at its box, with the keyboard (sway
        raises a focused floating window above the Web window)."""
        with self.lock:
            x, y, w, h = self.over['box']
        c = f'[con_id={cid}]'
        cmds = [f'{c} move container to workspace {DESK}']
        if container.get('fullscreen_mode'):
            cmds.append(f'{c} fullscreen disable')
        cmds += [f'{c} floating enable', f'{c} resize set width {w} px height {h} px', f'{c} move position {x} {y}',
                 f'{c} focus']
        return '; '.join(cmds)

    def over_event(self, change, con):
        """A window event while a popup is over the Web window: its window closed (the Desk closed it), or another
        window got the keyboard (the Desk bar clicked, the lock): the popup ends."""
        cid = con.get('id')
        with self.lock:
            window = self.over['window'] if self.over is not None else None
        if window is None or not isinstance(cid, int):
            return None
        if change == 'close' and cid == window:
            self.over_end('closed')
            return 'closed'
        if change == 'focus' and cid != window:
            self.over_end('focus', refocus=False)
            return 'focus'
        return None

    def over_end(self, reason='asked', refocus=True):
        """The popup over the Web window ends: its window is closed (the Desk sees it close and cancels) and, when
        refocus and the Web window is on the screen, the site in front gets the keyboard back. on_over_end is told.
        False when there was none."""
        with self.lock:
            over, self.over = self.over, None
        if over is None:
            return False
        if over['window'] is not None:
            try:
                self.command(f"[con_id={over['window']}] kill")
            except IpcError:
                pass                    # already closed (the Desk closed it itself)
        if refocus and self.shown:
            try:
                with self.lock:
                    self._apply()
            except IpcError:
                pass
        self.log(f'over: the popup over the Web window ended ({reason})')
        if self.on_over_end:
            try:
                self.on_over_end(reason)
            except Exception:           # noqa: BLE001 - the window logic goes on
                self.log('over: the end was not handed on')
        return True

    def show_personal(self):
        """P236: the personal workspace in front (the Desk's workspace stays behind it, signed out). Items 177-177c:
        no bar any more; End shows itself while the session runs (tcpersonal-end)."""
        try:
            self.command(f'workspace {PERSONAL}')
        except IpcError as exc:
            raise NotAvailable(str(exc)) from None

    def end_personal(self):
        try:
            self.command(f'workspace {DESK}')
        except IpcError:
            pass                    # no sway: the kiosk is starting again anyway

    def sweep(self, web_uid, kiosk_uid):
        """Every window already there is placed as if it were new: windows made while the watch was not connected
        (sway and the kiosk browser start together, and a kiosk restart starts both again; seen in the virtual PC,
        12 December 2026: the Desk stayed full screen)."""
        views = self.views()
        self.seen.update(v['id'] for v in views)
        return [self.place({'id': v['id'], 'pid': v['pid'], 'app_id': v['app_id'], 'name': v.get('title', ''),
                            'fullscreen_mode': 1 if v['fullscreen'] else 0}, web_uid, kiosk_uid) for v in views]

    def _log_new(self, con, web_uid, kiosk_uid):
        """P276: who opened a window, for the support report (never its title or path)."""
        cid = con.get('id')
        if not isinstance(cid, int):
            return
        view = {'id': cid, 'uid': owner_uid(con.get('pid'), self.proc), 'app_id': con.get('app_id'),
                'app': str(con.get('app_id') or '').startswith('chrome-')}
        with self.lock:
            what = self.label(view, web_uid, kiosk_uid)
        self.labels[cid] = what
        self.log(f'window: new {what}')

    def _log_close(self, con):
        cid = con.get('id')
        what = self.labels.pop(cid, None)
        if what:
            self.log(f'window: closed {what}')

    def watch(self, web_uid, kiosk_uid, stop, retry_seconds=2):
        """Follow sway's window events: place every new window, refuse full screen where it does not belong, and
        follow the Web app's tab strip (P257: its title, a click on it, a window closed). Reconnects after a kiosk restart; returns when stop is set."""
        self.users(web_uid, kiosk_uid)
        while not stop.is_set():
            ipc = None
            try:
                ipc = self.connect()
                if not ipc.request(SUBSCRIBE, json.dumps(['window', 'binding'])).get('success'):
                    raise IpcError('sway refused the subscription')
                self.box_keys_reset()           # 28 December 2026 (tcbox.py)
                with self.lock:                     # a new sway (a kiosk restart) numbers its windows from 1 again
                    self.seen.clear()
                    self.dialogs.clear()
                self.known_dialogs()                # 28 December 2026: dialogs marked before a restart
                self.sweep(web_uid, kiosk_uid)
                self.keep_desk_alone(web_uid, kiosk_uid)
                while not stop.is_set():
                    if not ipc.wait(1.0):
                        continue
                    kind, event = ipc.receive()
                    if not kind & 0x80000000 or not isinstance(event, dict):
                        continue
                    if kind == BINDING_EVENT:
                        bound = event.get('binding') or {}
                        if bound.get('command') == tcbox.DEAF_BINDING and self.on_web_back:
                            try:
                                self.on_web_back()      # 29 December 2026: Ctrl+` over a Desk that does not answer
                            except Exception:           # noqa: BLE001 - the watch must go on
                                self.log('switch: the Web window could not be shown for Ctrl+`')
                        elif bound.get('command') in (tcfrozen.BIND_NEXT, tcfrozen.BIND_PREVIOUS) and self.on_app_key:
                            try:
                                # 1 January 2027 (tcfrozen.py): each press and each repeat, in sway's order
                                self.on_app_key(bound.get('command') == tcfrozen.BIND_PREVIOUS)
                            except Exception:           # noqa: BLE001 - the watch must go on
                                self.log('keys: Ctrl+` could not be handed to the Desk')
                        continue
                    con = event.get('container') or {}
                    change = event.get('change')
                    if change == 'new':
                        self.note_dialog(con)               # 28 December 2026: a dialog window, before anything else
                        self.over_claim(con, kiosk_uid)     # 28 December 2026: the Desk's popup window, if asked
                        if self.place(con, web_uid, kiosk_uid) and (owner_uid(con.get('pid'), self.proc) == web_uid
                                                                     or self.is_over_window(con.get('id'))
                                                                     or self.is_dialog(con.get('id'))):
                            self.settle(con, web_uid, kiosk_uid)
                        self._log_new(con, web_uid, kiosk_uid)
                    elif change == 'fullscreen_mode':
                        self.refuse_fullscreen(con, web_uid, kiosk_uid)
                    elif change in ('title', 'focus', 'close'):
                        self.over_event(change, con)    # 28 December 2026: the popup over the Web window
                        if change == 'close':
                            self._log_close(con)
                            self.forget_dialog(con.get('id'))
                        elif change == 'focus':
                            self.front_dialog(con)      # 28 December 2026: an open dialog stays in front
                            if self.on_focus:
                                try:
                                    self.on_focus()     # 1 January 2027: sway's mode for the window with the keyboard
                                except Exception:       # noqa: BLE001 - the watch must go on
                                    self.log('keys: the mode for the window with the keyboard was not set')
                        site = self.on_event(change, con)
                        if site and self.on_open:
                            try:
                                self.on_open(site)      # thinclient-web-ctl opens its window (outside the lock)
                            except Exception:           # noqa: BLE001 - the watch must go on
                                with self.lock:
                                    self.pending.pop(site, None)
                        if change == 'title' and self.take_switch() and self.on_switch:
                            try:
                                self.on_switch()        # Ctrl+`: thinclient-web-ctl hides the Web window
                            except Exception:           # noqa: BLE001 - the watch must go on
                                self.log('switch: the Web window could not be hidden for Ctrl+`')
                        if change == 'title' and self.take_ctrl_up() and self.on_ctrl_up:
                            try:
                                self.on_ctrl_up()       # after the switch above: the Desk hears the press first
                            except Exception:           # noqa: BLE001 - the watch must go on
                                self.log('switch: the Ctrl release could not be passed on')
                        word = self.take_word() if change == 'title' else None
                        if word and self.on_word:
                            try:
                                self.on_word(word)      # Alt+Space or Alt+Home: thinclient-web-ctl tells the Desk
                            except Exception:           # noqa: BLE001 - the watch must go on
                                self.log('keys: an Alt key of the Web window could not be passed on')
                        text = self.take_typed() if change == 'title' else None
                        if text is not None and self.on_typed:
                            try:
                                self.on_typed(text)     # after the word: the Desk's command box (never logged)
                            except Exception:           # noqa: BLE001 - the watch must go on
                                self.log('keys: the letters typed in the Web window could not be passed on')
                        typed = self.take_address() if change == 'title' else None
                        if typed and self.on_address:
                            try:
                                self.on_address(typed[1])   # thinclient-web-ctl opens the typed address's window
                            except Exception:           # noqa: BLE001 - the watch must go on
                                with self.lock:
                                    self.pending_address.pop(typed[0], None)
                        link = self.take_desk_link() if change == 'title' else None
                        if link and self.on_desk:
                            try:
                                self.on_desk(link)      # P276: thinclient-web-ctl opens it in the Desk
                            except Exception:           # noqa: BLE001 - the watch must go on
                                self.log('link: the Desk address from the Web browser could not be opened')
                    if change in ('new', 'fullscreen_mode', 'floating', 'move'):
                        self.keep_desk_alone(web_uid, kiosk_uid)    # P276: the Desk bar keeps its full width
            except IpcError:
                pass
            finally:
                if ipc is not None:
                    ipc.close()
            stop.wait(retry_seconds)


COMPOSITORS = {'cage': Cage, 'sway': Sway}


def for_build(build):
    """The interface for the compositor this image was built with (build.json); cage (no Web app) when it names none,
    as an image built before P219 does."""
    return COMPOSITORS.get((build or {}).get('compositor') or 'cage', Compositor)()


def from_file(path='/etc/thinclient/build.json'):
    try:
        with open(path, encoding='utf-8') as handle:
            return for_build(json.load(handle))
    except (OSError, ValueError):
        return Cage()
