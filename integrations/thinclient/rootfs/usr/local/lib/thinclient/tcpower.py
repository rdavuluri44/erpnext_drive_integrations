"""The monitor and the PC when nobody uses the thin client (P251; owner, 14 December 2026: "let the thinclient switchoff
the monitor and also power down if the wait is longer").

Two signed settings (tcsettings.DEFAULTS['power'], checked there): power.screen_off_minutes and power.poweroff_minutes,
in minutes with no key, mouse or touchpad input; 0 = never.

- The monitor: after screen_off_minutes it goes off (sway's "output * power off", DPMS), on the sign-in page and in a
  session alike. Any input brings it back at once (swayidle's resume hook in the sway configuration), and the session is
  as it was: nothing ends, nothing restarts.
- The PC: after poweroff_minutes it powers off cleanly (systemctl poweroff), only at the sign-in page: never while
  someone is signed in (thinclient-profile-ctl's "presence"), never while an update or an install is being written,
  and never on a PC that offers the build VM (P279; owner, 21 December 2026: "only screen off").
  In the last NOTICE_SECONDS the monitor comes back on with a notice ("This PC turns off in 60 s - move the mouse to
  keep it on"); any input cancels it.

The idle time comes from thinclient-profile-ctl, which swayidle tells when the seat goes idle (after 30 seconds) and
when it is used again. When that service does not answer, or anything else is in doubt, nothing happens: the monitor
stays as it is and the PC stays on. Used by thinclient-power (root) and tcpower-bar (the notice).

"Switch off" in the person's menu on the Desk (P198, agreed 25 December 2026): SwitchOff below is its state in
thinclient-profile-ctl, busy_reason what refuses it. The Desk asks; the PC answers ok, the Desk runs its own sign-out
(exactly the sign-out of its Sign out item), and once nobody has been signed in for SWITCH_OFF_SIGNOUT_SECONDS and
nothing is being written, the PC powers off cleanly. In a desk VM the desk asks its host first (thinclient-desk,
thinclient-host): the host powers the PC off only while no other desk has someone signed in. Written with AI assistance
(Claude).
"""
import json
import os
import time

import tcsettings

NOTICE_SECONDS = 60
NOTICE_FILE = os.environ.get('THINCLIENT_POWER_NOTICE', '/run/thinclient/power-notice.json')
# What writes an update or an install: while one of these units is active, or one of these programs runs, the PC never
# powers off (the stick's update and boot files, its install drive, the install or erase on this PC, a new stick).
# P279: while the build VM runs (its service is active only then), the PC stays on too; the monitor still goes off.
BUSY_UNITS = ('thinclient-stick-update.service', 'thinclient-stick-boot.service', 'thinclient-stick-install.service',
              'thinclient-stick-good.service', 'thinclient-install.service', 'thinclient-buildvm.service')
BUSY_PROGRAMS = ('thinclient-stick', 'thinclient-install', 'thinclient-erase-install', 'thinclient-make-stick')
# Of those, the writes with no second copy (second reading of the lock, 1 January 2027): the stick's install drive and
# an install onto this PC's disk. An update goes into the idle slot and new boot files fall back by themselves.
NO_SECOND_COPY_UNITS = ('thinclient-stick-install.service', 'thinclient-install.service')
NO_SECOND_COPY_PROGRAMS = ('thinclient-install', 'thinclient-erase-install')
# thinclient-stick also writes updates and boot files: only its `install` (the install drive) counts
STICK_PROGRAM, STICK_INSTALL = 'thinclient-stick', b'install'
# P279 and P251 (owner, 21 December 2026: "suspend is set to off on systems with buildvm enabled. only screen off."):
# while the build VM is offered on this PC (thinclient-buildvm check writes this mark when every condition but the
# VM's own system holds, and deletes it otherwise), the PC never powers itself off, so the admin can reach it at any
# time; the monitor still goes off.
BUILDVM_ON_FILE = os.environ.get('THINCLIENT_BUILDVM_ON', '/run/thinclient/buildvm-on')
BUILDVM_UNIT = 'thinclient-buildvm.service'

# P198 "Switch off" (agreed with the Desk's team, 25 December 2026). The answers the Desk knows: ok, or one of
# SWITCH_OFF_ERRORS. "not-signed-in": nobody is signed in here, so no Desk of a signed-in person asked (the menu is only
# in a signed-in Desk). "other-desk-signed-in": someone is signed in on another desk of the same PC. "busy": an update or
# an install is being written. "kept-on": this PC offers the build VM (P279: it stays on for the admin), or the build VM
# is running. "failed": anything else (the host did not answer, another desk's state is not known yet, the service is
# down). The Desk shows the texts; the PC shows none.
SWITCH_OFF_ERRORS = ('not-signed-in', 'other-desk-signed-in', 'busy', 'kept-on', 'failed')
SWITCH_OFF_WAIT_SECONDS = 300      # after ok, the Desk's sign-out must go ahead within this; otherwise nothing happens
SWITCH_OFF_SIGNOUT_SECONDS = 8     # nobody signed in this long (the Desk's own sign-out requests go first), then off
# The Desk waits 20 s for the answer, then tells the person it did not work (its team, 25 December 2026). An answer that
# could not be given within this is "failed" and nothing is armed, so a late yes never switches the PC off at the next
# sign-out; the consent helper drops one that reaches it late all the same (verb "switch-off-cancel").
SWITCH_OFF_ANSWER_SECONDS = 15
# In a desk VM: thinclient-desk listens here (root only) and carries thinclient-profile-ctl's asks to the host.
DESK_POWER_SOCK = os.environ.get('THINCLIENT_DESK_POWER_SOCK', '/run/thinclient/desk-power.sock')
HOST_ANSWER_SECONDS = 5            # the host's answer to a desk's ask; none by then: "failed"
HOST_ANSWERS = ('ok', 'other-desk-signed-in', 'busy', 'kept-on', 'failed')


def settings(path=None):
    """The two times in force, in minutes: the file thinclient-settings writes, each value kept within its range; the
    defaults when the file is missing or unreadable."""
    out = dict(tcsettings.DEFAULTS['power'])
    try:
        with open(path or tcsettings.POWER_FILE, encoding='utf-8') as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return out
    if not isinstance(raw, dict):
        return out
    for key in out:
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            low, high = tcsettings.LIMITS['power.' + key]
            out[key] = min(max(value, low), high)
    return out


def decide(power, presence, busy):
    """What should be, from the settings, thinclient-profile-ctl's presence ({'signed_in', 'idle_seconds'}, or None when
    it did not answer) and whether an update is being written:
    {'screen_off': bool, 'notice_left': seconds or None, 'poweroff': bool}."""
    out = {'screen_off': False, 'notice_left': None, 'poweroff': False}
    if not isinstance(presence, dict):
        return out
    idle = presence.get('idle_seconds')
    if isinstance(idle, bool) or not isinstance(idle, int) or idle <= 0:
        return out
    screen = power['screen_off_minutes'] * 60
    off = power['poweroff_minutes'] * 60
    may_power_off = off > 0 and presence.get('signed_in') is False and not busy
    if may_power_off and idle >= off:
        out['poweroff'] = True
        return out
    if may_power_off and idle >= off - NOTICE_SECONDS:
        out['notice_left'] = off - idle           # the monitor is on for the notice
        return out
    out['screen_off'] = screen > 0 and idle >= screen
    return out


def notice_text(left):
    return f'This PC turns off in {max(0, int(left))} s — move the mouse to keep it on'


def busy(systemctl, proc='/proc', buildvm_on=None):
    """True while an update or an install is being written, or while the build VM is offered on this PC (its mark,
    BUILDVM_ON_FILE). systemctl(units): True when one of them is active."""
    if os.path.exists(buildvm_on or BUILDVM_ON_FILE):
        return True
    if systemctl(BUSY_UNITS):
        return True
    return writing_program(proc)


def writing_program(proc='/proc', programs=BUSY_PROGRAMS):
    """True while one of `programs` (BUSY_PROGRAMS) runs (or the process list cannot be read: keep the PC on)."""
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return True                             # cannot tell: keep the PC on
    for pid in pids:
        try:
            with open(os.path.join(proc, pid, 'cmdline'), 'rb') as handle:
                args = handle.read().split(b'\0')[:3]
        except OSError:
            continue
        for arg in args:
            if os.path.basename(arg.decode('utf-8', 'replace')) in programs:
                return True
    return False


def busy_reason(systemctl, proc='/proc', buildvm_on=None):
    """P198 "Switch off": why the PC may not be switched off now, or None. 'kept-on' while the build VM is offered on
    this PC (its mark) or runs; 'busy' while an update or an install is being written (the units and programs busy()
    knows). systemctl(units): True when one of them is active."""
    if os.path.exists(buildvm_on or BUILDVM_ON_FILE) or systemctl((BUILDVM_UNIT,)):
        return 'kept-on'
    writing = tuple(u for u in BUSY_UNITS if u != BUILDVM_UNIT)
    if systemctl(writing) or writing_program(proc):
        return 'busy'
    return None


def no_second_copy(systemctl, proc='/proc'):
    """Whether a write with no second copy runs, which a forced restart or power-off would leave broken: one of
    NO_SECOND_COPY_UNITS working (systemctl(units): the caller counts "activating" too, as a oneshot unit is while it
    works), one of NO_SECOND_COPY_PROGRAMS running, or `thinclient-stick install`. Not known counts as yes."""
    return bool(systemctl(NO_SECOND_COPY_UNITS)) or writing_program(proc, NO_SECOND_COPY_PROGRAMS) or \
        stick_installing(proc)


def stick_installing(proc='/proc'):
    """True while `thinclient-stick install` runs (its program under its interpreter, with or without the
    interpreter's own options), or the process list cannot be read; thinclient-stick with any other word: False."""
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return True
    for pid in pids:
        try:
            with open(os.path.join(proc, pid, 'cmdline'), 'rb') as handle:
                args = handle.read().split(b'\0')[:6]
        except OSError:
            continue
        names = [os.path.basename(a.decode('utf-8', 'replace')) for a in args]
        if STICK_PROGRAM in names:
            at = names.index(STICK_PROGRAM)
            if at + 1 < len(args) and args[at + 1] == STICK_INSTALL:
                return True
    return False


class SwitchOff:
    """P198 "Switch off": the state in thinclient-profile-ctl (in memory; a service restart forgets an ask, and the PC
    stays on).

    ask(sid): the Desk asked and was told ok (the checks are the caller's); sid is the open session at that moment (or
    None). due(signed_in, busy, sid_now) is asked every few seconds: True once nobody has been signed in for
    SWITCH_OFF_SIGNOUT_SECONDS and busy() is False. It is dropped (the PC stays on) when the sign-out did not go ahead
    within SWITCH_OFF_WAIT_SECONDS, or when another session begins meanwhile (someone signed in after the sign-out)."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.until = 0
        self.sid = None
        self.out_since = None

    def pending(self):
        return bool(self.until) and self.clock() < self.until

    def ask(self, sid):
        self.until = self.clock() + SWITCH_OFF_WAIT_SECONDS
        self.sid = sid
        self.out_since = None
        return {'switch_off': 'after-sign-out'}

    def drop(self):
        self.until, self.sid, self.out_since = 0, None, None

    def due(self, signed_in, busy, sid_now):
        if not self.until:
            return False
        now = self.clock()
        if now >= self.until:
            self.drop()                      # the sign-out did not go ahead in time: the PC stays on
            return False
        if sid_now is not None and sid_now != self.sid:
            self.drop()                      # a new session began: someone else signed in
            return False
        if signed_in:
            self.out_since = None
            return False
        if self.out_since is None:
            self.out_since = now
        if now - self.out_since < SWITCH_OFF_SIGNOUT_SECONDS or busy():
            return False
        self.drop()
        return True


def ask_host(ask, path=None, timeout=HOST_ANSWER_SECONDS + 3):
    """In a desk VM, for thinclient-profile-ctl (root): "ask" gives the host's answer (one of HOST_ANSWERS); "go"
    gives "sent" once it is on the host's channel. "failed" when thinclient-desk does not answer."""
    import socket
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(timeout)
            conn.connect(path or DESK_POWER_SOCK)
            conn.sendall(json.dumps({'switch-off': ask}).encode() + b'\n')
            data = b''
            while b'\n' not in data and len(data) < 256:
                chunk = conn.recv(256)
                if not chunk:
                    break
                data += chunk
        value = json.loads(data.split(b'\n', 1)[0]).get('switch-off')
    except (OSError, ValueError, AttributeError):
        return 'failed'
    return value if value in HOST_ANSWERS + ('sent',) else 'failed'


def desk_number(line=None):
    """The desk's number in a desk VM (tc_desk= on the kernel line, which the host sets), else 0."""
    if line is None:
        try:
            with open(os.environ.get('THINCLIENT_CMDLINE', '/proc/cmdline'), encoding='utf-8', errors='replace') as f:
                line = f.read()
        except OSError:
            line = ''
    for word in line.split():
        if word.startswith('tc_desk='):
            value = word.split('=', 1)[1]
            return int(value) if value.isdigit() and 1 <= int(value) <= 9 else 0
    return 0


def write_notice(at, path=None):
    """The notice for the bar: the time the PC powers off (seconds since the epoch). None removes it."""
    path = path or NOTICE_FILE
    if at is None:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.new', 'w', encoding='utf-8') as handle:
        json.dump({'at': int(at)}, handle)
    os.chmod(path + '.new', 0o644)
    os.replace(path + '.new', path)


def read_notice(path=None):
    """The time the PC powers off, or None."""
    try:
        with open(path or NOTICE_FILE, encoding='utf-8') as handle:
            at = json.load(handle).get('at')
        return at if isinstance(at, int) and not isinstance(at, bool) else None
    except (OSError, ValueError, AttributeError):
        return None
