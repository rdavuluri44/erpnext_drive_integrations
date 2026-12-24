"""The "restart to finish the update" notice (P258; owner, 15 December 2026: "when a delta is installed, can we give a
small popup asking them to reboot to get new updates?", then "go, include it into this delta").

When thinclient-stick has written a new version into the spare slot (a stick or an office desktop alike), it leaves a
small file in memory (READY_FILE: the version and the slot). From then on the kiosk shows, in a corner over the Desk or
the sign-in page, "An update is ready. Restart to finish it." with two buttons:

- **Restart now**: on the Desk, the Desk's own sign-out runs first (its notice for Web downloads not saved yet, its
  "Unsaved work" question); once the person has signed out, the PC restarts into the new version. Without a Desk session
  (the sign-in page, the enrolment page) the PC restarts at once. Never while an update or an install is being written.
- **Later**: the notice goes away and comes back after update.remind_hours (signed settings, default 4, 1 to 24).

The PC never restarts by itself: only "Restart now" restarts it, and only after the sign-out went ahead. When the person
chose "Stay signed in" in the Desk's sign-out, nothing happens; the restart asked for stays waiting PENDING_SECONDS (a
sign-out within that time still restarts), then the notice comes back.

This module is the logic only (no clock, no systemctl of its own): thinclient-stick writes READY_FILE, and
thinclient-profile-ctl (root) keeps a Notice, answers the kiosk extension's helper and restarts the PC. Written with AI
assistance (Claude).
"""
import json
import os
import time

import tcsettings

READY_FILE = os.environ.get('THINCLIENT_UPDATE_READY', '/run/thinclient/update-ready.json')
SETTINGS_FILE = os.environ.get('THINCLIENT_UPDATE_NOTICE', tcsettings.UPDATE_NOTICE_FILE)
# Tests only (a virtual PC): the reminder after this many seconds instead of remind_hours. Never set on a thin client.
REMIND_SECONDS_TEST = os.environ.get('THINCLIENT_UPDATE_REMIND_SECONDS', '')
PENDING_SECONDS = 300       # "Restart now" on the Desk waits this long for the sign-out to go ahead
SIGNOUT_SECONDS = 8         # after the sign-out, the Desk's own sign-out requests go first, then the restart
TEXT = 'An update is ready. Restart to finish it.'


def write_ready(version, slot, path=None):
    """thinclient-stick: the version just written into the spare slot (readable by everyone: it is no secret)."""
    path = path or READY_FILE
    with open(path + '.new', 'w', encoding='utf-8') as handle:
        json.dump({'version': str(version), 'slot': str(slot)}, handle)
    os.chmod(path + '.new', 0o644)
    os.replace(path + '.new', path)


def read_ready(path=None):
    """{'version', 'slot'} of the update waiting for a restart, or None."""
    try:
        with open(path or READY_FILE, encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get('version'), str) or not data['version']:
        return None
    return {'version': data['version'][:64], 'slot': str(data.get('slot', ''))[:1]}


def settings(path=None):
    """{'remind_hours'}: the file thinclient-settings writes, kept within its range; the default when it is missing."""
    out = {'remind_hours': tcsettings.DEFAULTS['update']['remind_hours']}   # the group's other key is unused
    try:
        with open(path or SETTINGS_FILE, encoding='utf-8') as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return out
    if isinstance(raw, dict):
        value = raw.get('remind_hours')
        if isinstance(value, int) and not isinstance(value, bool):
            low, high = tcsettings.LIMITS['update.remind_hours']
            out['remind_hours'] = min(max(value, low), high)
    return out


def remind_seconds(path=None, test=None):
    test = REMIND_SECONDS_TEST if test is None else test
    if test and str(test).isdigit() and int(test) > 0:
        return int(test)
    return settings(path)['remind_hours'] * 3600


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


class Notice:
    """The notice's state in thinclient-profile-ctl (in memory: a service restart shows the notice again)."""

    def __init__(self, clock=time.time, ready_path=None, settings_path=None, test_seconds=None):
        self.clock, self.ready_path, self.settings_path = clock, ready_path, settings_path
        self.test_seconds = test_seconds
        self.later_until = 0        # "Later": hidden until then
        self.pending_until = 0      # "Restart now": waiting for the sign-out (or for the sign-in page) until then
        self.after_signout = False  # the restart waits for a sign-out
        self.out_since = None       # nobody signed in since then (while a restart waits)

    def ready(self):
        return read_ready(self.ready_path)

    def pending(self):
        return self.pending_until > self.clock()

    def status(self):
        ready = self.ready()
        now = self.clock()
        return {'ready': bool(ready), 'version': ready['version'] if ready else '', 'text': TEXT,
                'show': bool(ready) and now >= self.later_until and not self.pending(),
                'pending': self.pending()}

    def later(self):
        """Hidden for update.remind_hours."""
        if not self.ready():
            return self.status()
        self.later_until = self.clock() + remind_seconds(self.settings_path, self.test_seconds)
        return dict(self.status(), later_seconds=int(self.later_until - self.clock()))

    def restart(self, signout, signed_in, busy):
        """"Restart now". signout: the page has the Desk's sign-out (it runs it once this answers "after-sign-out").
        signed_in: someone is signed in (thinclient-profile-ctl's presence). busy: an update or install is being
        written. Raises Refused."""
        if not self.ready():
            raise Refused('no-update', 'There is no update waiting.')
        if busy:
            raise Refused('busy', 'An update is being written. Try again in a minute.')
        if signed_in and not signout:
            raise Refused('signed-in', 'Sign out first, then restart.')
        now = self.clock()
        self.pending_until = now + PENDING_SECONDS
        self.after_signout = bool(signed_in)
        self.out_since = None if signed_in else now - SIGNOUT_SECONDS
        return dict(self.status(), restart='after-sign-out' if signed_in else 'now')

    def due(self, signed_in, busy):
        """Whether to restart now (thinclient-profile-ctl asks every few seconds while a restart waits): the restart
        was asked for, nobody is signed in since SIGNOUT_SECONDS, and nothing is being written."""
        now = self.clock()
        if not self.pending_until:
            return False
        if now >= self.pending_until:           # the sign-out did not go ahead in time: the notice comes back
            self.pending_until, self.after_signout, self.out_since = 0, False, None
            return False
        if signed_in:
            self.out_since = None
            return False
        if self.out_since is None:
            self.out_since = now
        if now - self.out_since < SIGNOUT_SECONDS or busy():
            return False
        if not self.ready():
            self.pending_until = 0
            return False
        self.pending_until = 0
        return True
