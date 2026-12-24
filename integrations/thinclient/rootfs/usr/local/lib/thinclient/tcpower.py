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
stays as it is and the PC stays on. Used by thinclient-power (root) and tcpower-bar (the notice). Written with AI
assistance (Claude).
"""
import json
import os

import tcsettings

NOTICE_SECONDS = 60
NOTICE_FILE = os.environ.get('THINCLIENT_POWER_NOTICE', '/run/thinclient/power-notice.json')
# What writes an update or an install: while one of these units is active, or one of these programs runs, the PC never
# powers off (the stick's update and boot files, its install drive, the install or erase on this PC, a new stick).
# P279: while the build VM runs (its service is active only then), the PC stays on too; the monitor still goes off.
BUSY_UNITS = ('thinclient-stick-update.service', 'thinclient-stick-boot.service', 'thinclient-stick-install.service',
              'thinclient-stick-good.service', 'thinclient-install.service', 'thinclient-buildvm.service')
BUSY_PROGRAMS = ('thinclient-stick', 'thinclient-install', 'thinclient-erase-install', 'thinclient-make-stick')
# P279 and P251 (owner, 21 December 2026: "suspend is set to off on systems with buildvm enabled. only screen off."):
# while the build VM is offered on this PC (thinclient-buildvm check writes this mark when every condition but the
# VM's own system holds, and deletes it otherwise), the PC never powers itself off, so the admin can reach it at any
# time; the monitor still goes off.
BUILDVM_ON_FILE = os.environ.get('THINCLIENT_BUILDVM_ON', '/run/thinclient/buildvm-on')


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
            if os.path.basename(arg.decode('utf-8', 'replace')) in BUSY_PROGRAMS:
                return True
    return False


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
