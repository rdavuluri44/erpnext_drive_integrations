"""Signing in on a computer with a two-character code (P422; owner, 1 January 2027), the thin client's side.

The person taps "Sign in on a computer" in the company phone app and gives the finger. The phone then sends a random
8-byte number N by Bluetooth LE, in the service data of our own 128-bit service number SERVICE_UUID. Logged-out PCs
and desks nearby that hear it, and the person's own locked desk, ask the ERP (`heard`); the ERP opens their small field
for the two characters the phone shows; the person types them at the PC they mean (`typed`), and that PC's browser is
signed in at the sign-in service with the ERP's note and N. The ERP's contract is private; what the thin client does
is written here and in docs/guides/thin-clients.md ("Signing in with a code from the phone").

Where the number is heard:
- A PC with several desks: the host holds the PC's controller on the HCI user channel (tcbt.Share). While no desk has
  borrowed it and at least one desk asked for numbers within LISTEN_FRESH seconds, the host scans itself (passive LE
  scanning: scan_commands, extended where the controller takes it, else the older commands) and reads the LE
  Advertising Reports (hci_reports, both forms). It sends each number to the desks that asked ({"phone": {"n", "rssi"}}
  on the desk channel; Forward), at most every FORWARD_EVERY seconds for one number unless it came stronger. While a
  desk has borrowed the controller (an outsider's QR sign-in), the host hears nothing and the other desks open no field.
  The reset before a desk borrows it stays: when the host was scanning, it resets first.
- A PC with one desk, or a desk with its own Bluetooth stick: the system's bluetoothd owns the adapter. We listen beside
  it through the kernel's Bluetooth management socket (the same one bluetoothd and btmgmt use): an advertisement monitor
  (ADD_ADV_PATTERNS_MONITOR) keeps the adapter's passive scan on, and its "device found" reports come to every
  management socket, during Chromium's own searches too (LocalListener). No new package: the image has no Python D-Bus
  library, and bluetoothctl's printed text is not meant to be read by a program.
- Listening really runs (`listening` in phone-offered's answer): with our own listener, while its socket is open, its
  monitor is in and the adapter is powered (no adapter, the adapter gone or switched off: false); with the host's,
  while the host tells this desk it scans ({"phone": {"listening": true}}, on every change and at every ask, kept
  LISTEN_FRESH seconds). While another desk has borrowed the controller for a QR, the host does not scan, so every
  desk's answer is false for that time and its page shows no line.

What the desk does with a number (Phone; in thinclient-profile-ctl, root):
- below the minimum signal: no notice at all;
- many numbers at once (anyone in range can send made-up ones): a new number is taken only while fewer than
  ASKING_MOST `heard` questions run, fewer than STARTS_MOST starts are kept and there is room for a new number (Room:
  NEW_BURST at once, then one more every NEW_EVERY seconds); the rest are dropped and not remembered, so a real phone
  heard again during or after the flood is taken as soon as room comes back. R is kept for REMEMBERED_MOST numbers at
  most. The host passes new numbers to its desks the same way (FORWARD_NEW_BURST, then one every FORWARD_NEW_EVERY
  seconds), and all its numbers together, new and known, at most FORWARD_ALL_BURST at once and then one every
  FORWARD_ALL_EVERY seconds. No thread to be had: that start goes, not remembered; an error while passing a number on
  closes our listener's socket (listening is false) and it opens again;
- each number once: R = SHA-256(N) is remembered for REMEMBER_SECONDS (the contract: a used number cannot be used again
  for 15 minutes); N itself is kept only while its start is live, in memory. N is never logged, never written to disk,
  never sent to a server: only R goes to the ERP;
- screen dark (every monitor off, sway's outputs): the desk has not "heard" the phone. It keeps N and asks nothing; a
  touch of its mouse or keys (swayidle's resume: thinclient-profile-ctl "seat active", then woken()) while the number
  was last heard at most DARK_HEARD_SECONDS ago asks the ERP then, and so does hearing it again once the screen is lit
  (looked at DARK_LOOK_EVERY seconds at most);
- otherwise `heard` (R, the device, out or locked, signed with this start's session key: tcproof.heard_text), sent
  again once when no answer came (the ERP gives the same secret). show: true opens the field for the seconds left.
- The ERP busy (not_available or limited, PASSING; contract draft 6, change 10: "ask again; it never ends a sign-in";
  an HTTP 429, 502 or 503 is read as limited or not_available, HTTP_BUSY):
  `heard` is asked again every HEARD_AGAIN_EVERY seconds while the number is still heard, CODE_SECONDS at most;
  `typed` again with the same fields once a second while the code's seconds last, TYPED_MOST_SECONDS at most; `state`
  again at the next round, and the field stays open (a busy answer never counts as a window with nothing typed).
- While a field is open and while a sign-in runs, `state` once a second for each live start; a desk that waits calls
  nothing but `offered`.
- `typed` carries the newest live start's secret; the answer names in `number_hash` which start matched, and from
  then on `state` is asked with that start's secret. A `typed` that left before the 15 seconds ended is answered
  whenever its answer comes.
- How the sign-in ended (`state` with `end`) is sent again, once a second, while the ERP gives no answer (none,
  another HTTP error) or is busy (not_available or limited, an HTTP 429, 502 or 503 too), until END_SECONDS after it
  was first sent (contract draft 6, changes 7 and 10: one busy moment of the ERP must not sign an honest person out);
  END_TRIES is only an outer cap.
  The ERP's answer says whether it accepted this PC's end (accepted, draft 6, changes 15 and 16: true only when this
  PC's own unlocked or signed_in came in time; a repeat gets the same answer). accepted: false, or an ok answer
  without the field (an older server), is not accepted; any refusal (not_proven, too_late, ...) stops it at once, not
  accepted. The outcome of the last end told is kept for phone-result (told: telling | accepted | not_accepted,
  told_end: the end): the lock opens only on accepted. The page only reports; what it shows does not depend on it.
- Quiet (contract draft 6, change 6: kept by the PC itself, fixed, no setting): after QUIET_WINDOWS windows within
  QUIET_WITHIN seconds that closed with nothing typed anywhere (the time ran out, or the start ended or was refused
  without a code typed; a code typed at another PC does not count), no window opens by itself for QUIET_SECONDS: the
  numbers heard meanwhile are not asked about and not remembered. Only meanwhile the page's line "Initiate login on
  your phone" can be pressed (phone-window's quiet); a press (phone-wake) ends the quiet at once (draft 6: "a press
  on 'Initiate login on your phone' ends the PC's quiet time"). At all other times the line is plain text.

Is the way on? `offered` (GET, unsigned, no cookie) is asked by this root helper only, never by the page: when the
sign-in page or the lock opens and every OFFERED_EVERY seconds while one stands there; its last answer is kept in
memory, at most OFFERED_FRESH seconds. No answer, an error, a missing field or an older server: exactly today's page,
and no listening. The ERP's sign_in and unlock go together with our own switches (phone_signin.sign_in and
phone_signin.unlock in the signed settings, both off by default); its minimum_signal is used where it gives one, else
phone_signin.minimum_signal. With our own switch off nothing is asked at all.

The page part's interface (thinclient-profile-ctl's requests; the consent helper carries them for our extension, the
lock calls them itself). Every answer is an object:
  phone-offered {wait}          -> {sign_in, unlock, listening} from the kept answer, or {unknown: true, listening}.
                                   With wait: true and nothing kept, the ERP is asked now; with wait and the way on,
                                   listening is waited for too; OFFERED_WAIT seconds at most in all. listening: true only while listening really runs for this desk (above); false:
                                   the page shows today's sign-in, with no line. Without wait the answer comes from
                                   memory and asks nobody, so the page asks it again every few seconds to follow the
                                   radio (our listener starts within a second or two once the way is on).
  phone-window {}               -> {show, seconds_left, place, quiet}: show the field for two characters now (place
                                   "out" on the sign-in page, "locked" on the lock), with the seconds left of the
                                   newest start; show false: no field (nothing heard, time over, typed elsewhere, a
                                   sign-in runs). quiet: the PC keeps quiet now (above); only then may the line be
                                   pressed.
  phone-typed {characters, browser}
                                -> {result: "note", note, number}: the note and the matched start's N (16 lower-case
                                   hex digits) for the browser's flow; {result: "wait"}: ask phone-result;
                                   {result: <code>}: wrong_code, too_late, not_yours, limited, not_available,
                                   not_proven, bad_request, busy (a sign-in runs already) or failed (no answer). After
                                   any refusal the field is over; limited and not_available come only after they were
                                   asked again for TYPED_MOST_SECONDS (above).
  phone-result {}               -> {state: "none" | "waiting" | "note" | "ended" | "failed"}, with note and number
                                   for "note"; and, once an end was told, told ("telling" | "accepted" |
                                   "not_accepted") and told_end (the end): the lock opens only on "accepted".
  phone-end {end}               -> {}: how the browser's sign-in ended (signed_in, unlocked, other_way, failed); sent
                                   to the ERP with the last `state`, and N is forgotten.
  phone-qr {on}                 -> {}: today's QR passkey step runs (on: true) or is over (false), on the sign-in page
                                   or the lock. Meanwhile no field opens here, no number is taken and our own listener
                                   closes (wants_numbers is false), so the Bluetooth is Chromium's alone; a PC with
                                   several desks stops the host's scan anyway while the QR's desk has borrowed the
                                   controller. A QR whose end is never told counts as over after QR_MOST_SECONDS, and
                                   when the kiosk starts again.
  phone-wake {}                 -> {}: the line was pressed while quiet: the quiet ends now, and the next number heard
                                   opens a window again.
Root only: phone-listen {} -> {listen} (thinclient-desk: whether to ask the host for numbers), phone-number
{n, rssi} (thinclient-desk: a number the host heard) and phone-host {listening} (thinclient-desk: whether the host
scans now).

The ERP's addresses, fields, signed lines and answers are in the contract (draft 5, with draft 6's changes) and were
checked against the ERP's own calls (erpnext_drive_integrations/private_network/phone_signin.py, 1 January 2027); the
browser's own steps at the sign-in service are the page part's and the lock's. Written with AI assistance (Claude).
"""
import hashlib
import json
import math
import os
import re
import select
import socket
import ssl
import struct
import threading
import time
import urllib.error
import urllib.request

import tcbt      # the PC's controllers, the HCI packet types and the Bluetooth socket numbers
import tcproof   # the site, the node's name and this start's session key (CONTRACT.md section 14)
import tcsupport  # the signed questions' road to the ERP (the same as "Get help")

SERVICE_UUID = '7e070982-9b7f-415a-a6c6-ebe66a2a5956'
UUID_LE = bytes.fromhex(SERVICE_UUID.replace('-', ''))[::-1]   # as it stands in the air: least significant byte first
N_BYTES = 8
AD_SERVICE_DATA_128 = 0x21          # the advertisement's "Service Data - 128-bit UUID"
CODE_SECONDS = 15                   # the code's time (the owner's, 1 January 2027): not a setting
LATE_SECONDS = 1                    # a `typed` that left in time may arrive this much later
DARK_HEARD_SECONDS = 3              # a dark screen touched: it asks only when it heard the number this recently
DARK_KEEP_SECONDS = 45              # a number kept for a dark screen is forgotten after this without hearing it
DARK_LOOK_EVERY = 1                 # a kept number heard again: the screen is looked at again at most this often
REMEMBER_SECONDS = 900              # once per number: R is remembered this long (the contract's 15 minutes)
OFFERED_EVERY = 600                 # `offered` again every 10 minutes while the sign-in page or the lock stands
OFFERED_FRESH = 900                 # a kept answer older than 15 minutes counts as none
OFFERED_WAIT = 3                    # the page's passkey step waits this long at most for a first answer
LISTEN_WAIT_STEP = 0.1              # with wait: listening is looked at this often ...
ANSWER_MARGIN = 0.3                 # ... until this long before OFFERED_WAIT ends (the answer's way back to the page)
ASK_SECONDS = 5                     # one signed question waits at most this long, in all
STATE_EVERY = 1                     # `state` once a second
SIGNIN_SECONDS = 60                 # a sign-in whose page never says how it ended: "failed" after this (the ERP's
                                    # "from the typing to the end" is 10 to 60 s)
END_SECONDS = 30                    # `end` again, once a second, until this long after it was first sent (draft 6,
                                    # change 10)
END_AGAIN = ('none', 'not_available', 'limited')   # the answers after which `end` is sent again (a busy moment)
PASSING = ('not_available', 'limited')   # the ERP is busy (draft 6, change 10): asked again, never an end by itself
HEARD_AGAIN_EVERY = 2               # `heard` again this often while the ERP is busy ...
HEARD_STILL_SECONDS = 3             # ... only while the number was heard this recently, and CODE_SECONDS at most
HEARD_TRIES = CODE_SECONDS // HEARD_AGAIN_EVERY + 2   # an outer cap only
TYPED_MOST_SECONDS = 2 * ASK_SECONDS   # `typed` again (same fields) while busy, within what its callers wait for
TYPED_TRIES = TYPED_MOST_SECONDS + 2   # an outer cap only
END_TRIES = REMEMBER_SECONDS // STATE_EVERY   # an outer cap only: after 15 minutes the ERP has forgotten the secret
                                    # (its KEPT_SECONDS), so a later try could change nothing
QUIET_WINDOWS = 3                   # windows with nothing typed ...
QUIET_WITHIN = 300                  # ... within 5 minutes: ...
QUIET_SECONDS = 300                 # ... then no window opens by itself for 5 minutes (draft 6: fixed, not a setting)
LISTEN_FRESH = 30                   # the host listens while a desk asked within this
LISTEN_EVERY = 10                   # a desk asks again this often
FORWARD_EVERY = 0.5                 # the host passes one number to the desks at most this often (unless stronger)
# The ERP's own limit (429) or its proxy while the ERP restarts (502, 503): busy, asked again like its own codes
HTTP_BUSY = {429: 'limited', 502: 'not_available', 503: 'not_available'}
# Many numbers at once (anyone in range can send made-up ones): what one desk takes, fixed, no setting. A number over
# these limits is dropped and not remembered, so the same phone heard again a moment later is taken then.
ASKING_MOST = 4                     # `heard` questions running at once (each a thread, a signature and ERP calls)
NEW_BURST = 20                      # new numbers taken at once (a busy office sees a few) ...
NEW_EVERY = 3                       # ... then room for one more every 3 s (20 a minute, coming back steadily)
STARTS_MOST = 32                    # starts kept at once (dark, asking, open or signing in)
REMEMBERED_MOST = 400               # R kept at most (20, then 20 a minute for 15 minutes, is 320); past it the soonest
                                    # to go goes
FORWARD_NEW_BURST = 20              # the host passes this many new numbers to its desks at once ...
FORWARD_NEW_EVERY = 1               # ... then one more every second (3 times a desk's pace: the host also passes
                                    # numbers its desks drop, too weak or already used)
FORWARD_ALL_BURST = 20              # the host passes this many numbers in all, new and known, at once ...
FORWARD_ALL_EVERY = 0.05            # ... then one more every 0.05 s (20 a second: known numbers come every
                                    # FORWARD_EVERY each, so a flood of them cannot fill the desks' channels)
TICK = 1.0
QR_MOST_SECONDS = 300               # a QR step whose end was never told (page gone) counts as over after this (the
                                    # page's own longest hold of a passkey question is 5 minutes too)

SETTINGS = os.environ.get('THINCLIENT_PHONE_SIGNIN', '/etc/thinclient/phone-signin.json')   # thinclient-settings
DEFAULTS = {'sign_in': False, 'unlock': False, 'minimum_signal': -75}   # = tcsettings.DEFAULTS['phone_signin']
MINIMUM_RANGE = (-90, -50)

# The ERP's four calls (checked against its phone_signin.py, 1 January 2027: whitelisted there under these names)
API = '/api/method/erpnext_drive_integrations.private_network.phone_signin.'
OFFERED_PATH, HEARD_PATH, TYPED_PATH, STATE_PATH = API + 'offered', API + 'heard', API + 'typed', API + 'state'
PLACES = ('out', 'locked')
ENDS = ('signed_in', 'unlocked', 'other_way', 'failed')
STATES = ('waiting', 'typed', 'ended')
CODES = ('bad_request', 'not_proven', 'wrong_code', 'too_late', 'not_yours', 'limited', 'not_available')
# 31 characters: 2 to 9, A to Z without I, L and O; small letters count as large ones
CHARACTERS = re.compile(r'^[2-9A-HJKMNP-Z]{2}\Z')
HEX16 = re.compile(r'^[0-9a-f]{16}\Z')
HEX32 = re.compile(r'^[0-9a-f]{32}\Z')
HEX64 = re.compile(r'^[0-9a-f]{64}\Z')
NOTE_MAX = 1000
NONE = 'none'


def log(text):
    print('phone sign-in: ' + text, flush=True)


# ---------- our settings ----------

def settings(path=None):
    """Our own switches as thinclient-settings wrote them (phone_signin in the signed file); the defaults for anything
    missing or out of range."""
    out = dict(DEFAULTS)
    try:
        with open(path or SETTINGS, encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    if isinstance(data, dict):
        for key in ('sign_in', 'unlock'):
            if isinstance(data.get(key), bool):
                out[key] = data[key]
        if signal_ok(data.get('minimum_signal')):
            out['minimum_signal'] = data['minimum_signal']
    return out


def signal_ok(value):
    return isinstance(value, int) and not isinstance(value, bool) and MINIMUM_RANGE[0] <= value <= MINIMUM_RANGE[1]


# ---------- the number in the air ----------

def _signed(byte):
    return byte - 256 if byte > 127 else byte


def ad_number(data):
    """N from one advertisement's data (its AD structures), or None: a "Service Data - 128-bit UUID" structure with our
    service number and exactly eight bytes after it."""
    at = 0
    while at < len(data):
        length = data[at]
        if length == 0:
            break
        part = data[at + 1:at + 1 + length]
        if len(part) < length:
            break
        if part[0] == AD_SERVICE_DATA_128 and len(part) == 1 + 16 + N_BYTES and part[1:17] == UUID_LE:
            return bytes(part[17:])
        at += 1 + length
    return None


EVT_LE_META = 0x3e
LE_ADV_REPORT = 0x02
LE_EXT_ADV_REPORT = 0x0d
RSSI_UNKNOWN = 127


def hci_reports(packet):
    """[(data, rssi)] of one HCI event (the H4 type byte first, as on the user channel): the LE Advertising Report
    (legacy) and the LE Extended Advertising Report. Extended reports that are not complete (more to come, or cut
    short) and reports without a signal strength are left out; our advertisement fits in one."""
    if len(packet) < 5 or packet[0] != tcbt.EVT or packet[1] != EVT_LE_META:
        return []
    body = packet[3:3 + packet[2]]
    if len(body) < 2:
        return []
    sub, count, rest = body[0], body[1], body[2:]
    out, at = [], 0
    if sub == LE_ADV_REPORT:
        for _ in range(count):
            if len(rest) < at + 9:
                break
            end = at + 9 + rest[at + 8]
            if len(rest) < end + 1:
                break
            rssi = _signed(rest[end])
            if rssi != RSSI_UNKNOWN:
                out.append((bytes(rest[at + 9:end]), rssi))
            at = end + 1
    elif sub == LE_EXT_ADV_REPORT:
        for _ in range(count):
            if len(rest) < at + 24:
                break
            kind = rest[at] | rest[at + 1] << 8
            rssi = _signed(rest[at + 13])
            end = at + 24 + rest[at + 23]
            if len(rest) < end:
                break
            if (kind >> 5) & 3 == 0 and rssi != RSSI_UNKNOWN:
                out.append((bytes(rest[at + 24:end]), rssi))
            at = end
    return out


def hci_command(opcode, params=b''):
    return bytes([tcbt.CMD]) + struct.pack('<HB', opcode, len(params)) + params


OP_SET_EVENT_MASK = 0x0c01
OP_LE_SET_EVENT_MASK = 0x2001
OP_LE_SCAN_PARAMS = 0x200b
OP_LE_SCAN_ENABLE = 0x200c
OP_LE_EXT_SCAN_PARAMS = 0x2041
OP_LE_EXT_SCAN_ENABLE = 0x2042
EVENT_MASK = 0x20001fffffffffff     # the controller's default events with the LE Meta event (bit 61)
LE_EVENT_MASK = 0x000000000000101f  # the LE defaults with the Extended Advertising Report (bit 12)
SCAN_INTERVAL, SCAN_WINDOW = 0x0060, 0x0030   # 60 ms and 30 ms (in 0.625 ms): half the time listening


def scan_commands(extended):
    """[(packet, opcode)] that start passive LE scanning after a reset, reporting every advertisement (no filter for
    duplicates: a number heard again keeps the dark-screen rule's time fresh). Extended: the LE Extended Scan commands
    (Bluetooth 5 controllers; they report legacy advertisements too); else the older ones."""
    out = [(hci_command(OP_SET_EVENT_MASK, struct.pack('<Q', EVENT_MASK)), OP_SET_EVENT_MASK),
           (hci_command(OP_LE_SET_EVENT_MASK, struct.pack('<Q', LE_EVENT_MASK)), OP_LE_SET_EVENT_MASK)]
    if extended:
        out += [(hci_command(OP_LE_EXT_SCAN_PARAMS, struct.pack('<BBBBHH', 0, 0, 1, 0, SCAN_INTERVAL, SCAN_WINDOW)),
                 OP_LE_EXT_SCAN_PARAMS),
                (hci_command(OP_LE_EXT_SCAN_ENABLE, struct.pack('<BBHH', 1, 0, 0, 0)), OP_LE_EXT_SCAN_ENABLE)]
    else:
        out += [(hci_command(OP_LE_SCAN_PARAMS, struct.pack('<BHHBB', 0, SCAN_INTERVAL, SCAN_WINDOW, 0, 0)),
                 OP_LE_SCAN_PARAMS),
                (hci_command(OP_LE_SCAN_ENABLE, struct.pack('<BB', 1, 0)), OP_LE_SCAN_ENABLE)]
    return out


def command_status(packet, opcode):
    """The controller's status for `opcode` (Command Complete or Command Status), or None for another packet."""
    if len(packet) >= 7 and packet[0] == tcbt.EVT:
        if packet[1] == 0x0e and struct.unpack_from('<H', packet, 4)[0] == opcode:
            return packet[6]
        if packet[1] == 0x0f and struct.unpack_from('<H', packet, 5)[0] == opcode:
            return packet[3]
    return None


class Room:
    """Room that comes back steadily (a token bucket): `most` at once, then one more every `every` seconds, never more
    than `most`. has(now) says whether there is room; take(now) uses it."""

    def __init__(self, most, every, now):
        self.most, self.every = most, every
        self.left, self.at = float(most), now

    def has(self, now):
        if now > self.at:
            self.left = min(float(self.most), self.left + (now - self.at) / self.every)
            self.at = now
        return self.left >= 1 - 1e-9

    def take(self, now):
        if not self.has(now):
            return False
        self.left = max(0.0, self.left - 1)
        return True


class HostScan:
    """The host's scanner, given to tcbt.Share: the commands that start scanning, and the numbers in what the
    controller sends meanwhile. on_number(n, rssi) is called on the Share's thread. `heard` counts numbers (never which)."""

    def __init__(self, on_number):
        self.on_number = on_number
        self.heard = 0

    def commands(self, extended):
        return scan_commands(extended)

    @staticmethod
    def status(packet, opcode):
        return command_status(packet, opcode)

    def packet(self, packet):
        for data, rssi in hci_reports(packet):
            number = ad_number(data)
            if number is not None:
                self.heard += 1
                self.on_number(number, rssi)


class Forward:
    """The host's rules for passing numbers to its desks: only to desks that asked within LISTEN_FRESH and run; one
    number at most every FORWARD_EVERY seconds unless it came stronger; new numbers and all numbers each with their own
    Room. What it keeps of a number is in memory and goes after a minute without hearing it."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.asked_at = {}      # desk -> when it last asked for numbers
        self.sent = {}          # number -> (when, rssi) last passed on
        self.told = {}          # desk -> whether it was last told the host scans
        self.new = Room(FORWARD_NEW_BURST, FORWARD_NEW_EVERY, clock())    # for numbers not passed on lately
        self.all = Room(FORWARD_ALL_BURST, FORWARD_ALL_EVERY, clock())    # for every number passed on
        self.pruned_at = -1e9

    def asked(self, desk):
        self.asked_at[desk] = self.clock()
        self.told.pop(desk, None)       # told again at the next round, so the desk's kept word stays fresh

    def tell_listening(self, running, scanning):
        """[desk] to tell {"listening": scanning} now: the desks that asked, when it changed or they asked again."""
        out = []
        for desk in self.listeners(running):
            if self.told.get(desk) != bool(scanning):
                self.told[desk] = bool(scanning)
                out.append(desk)
        return out

    def listeners(self, running):
        now = self.clock()
        return sorted(d for d, t in self.asked_at.items() if now - t < LISTEN_FRESH and d in running)

    def due(self, number, rssi):
        """Whether to pass this number on now. A number not passed on within the last minute is new and needs room
        for a new one (FORWARD_NEW_BURST, then one every FORWARD_NEW_EVERY s); every number passed on needs room in
        all (FORWARD_ALL_BURST, then one every FORWARD_ALL_EVERY s). Without room it is dropped and not kept, and
        passed on when heard again with room."""
        now = self.clock()
        if now - self.pruned_at >= 1:
            self.pruned_at = now
            self.sent = {n: v for n, v in self.sent.items() if now - v[0] < 60}
        last = self.sent.get(number)
        if last is not None and now - last[0] < FORWARD_EVERY and rssi <= last[1]:
            return False
        if not self.all.has(now) or (last is None and not self.new.take(now)):
            return False
        self.all.take(now)
        self.sent[number] = (now, rssi)
        return True


def desk_message(number, rssi):
    """The host's message to a desk: {"phone": {"n": 16 hex digits, "rssi": dBm}} (tchost.agent_message's value)."""
    return {'n': number.hex(), 'rssi': int(rssi)}


def host_listening_message(on):
    """The host's message to a desk about its scan: {"phone": {"listening": true or false}}."""
    return {'listening': bool(on)}


def read_host_listening(value):
    """True or False from the host's {"phone": {"listening"}} message's value, or None."""
    if isinstance(value, dict) and set(value) == {'listening'} and isinstance(value['listening'], bool):
        return value['listening']
    return None


def read_desk_message(value):
    """(N, rssi) from the host's message's value, or None."""
    if not isinstance(value, dict) or set(value) != {'n', 'rssi'}:
        return None
    n, rssi = value.get('n'), value.get('rssi')
    if not (isinstance(n, str) and HEX16.fullmatch(n) and isinstance(rssi, int) and not isinstance(rssi, bool)
            and -128 <= rssi <= 20):
        return None
    return bytes.fromhex(n), rssi


# ---------- one desk: beside bluetoothd, through the management socket ----------

HCI_DEV_NONE = 0xffff
HCI_CHANNEL_CONTROL = 3
MGMT_OP_READ_INFO = 0x0004
MGMT_OP_ADD_ADV_PATTERNS_MONITOR = 0x0052
MGMT_OP_REMOVE_ADV_MONITOR = 0x0053
MGMT_EV_CMD_COMPLETE = 0x0001
MGMT_EV_CMD_STATUS = 0x0002
MGMT_EV_INDEX_REMOVED = 0x0005
MGMT_EV_NEW_SETTINGS = 0x0006
MGMT_SETTING_POWERED = 0x00000001
MGMT_EV_DEVICE_FOUND = 0x0012
MGMT_EV_ADV_MONITOR_DEVICE_FOUND = 0x002f
MONITOR_FILE = os.environ.get('THINCLIENT_PHONE_MONITOR', '/run/thinclient/phone-monitor.json')


def mgmt_command(opcode, index, params=b''):
    return struct.pack('<HHH', opcode, index, len(params)) + params


def monitor_params():
    """ADD_ADV_PATTERNS_MONITOR's parameters: one pattern, our service number at the start of a 128-bit service data
    structure."""
    value = UUID_LE + bytes(31 - len(UUID_LE))
    return bytes([1, AD_SERVICE_DATA_128, 0, len(UUID_LE)]) + value


def mgmt_reports(packet):
    """[(data, rssi)] of one management event: DEVICE_FOUND (during a search) and ADV_MONITOR_DEVICE_FOUND (the
    passive scan our monitor keeps on)."""
    if len(packet) < 6:
        return []
    code, _index, length = struct.unpack_from('<HHH', packet)
    body = packet[6:6 + length]
    if code == MGMT_EV_ADV_MONITOR_DEVICE_FOUND:
        body = body[2:]
    elif code != MGMT_EV_DEVICE_FOUND:
        return []
    if len(body) < 14:
        return []
    rssi = _signed(body[7])
    size = struct.unpack_from('<H', body, 12)[0]
    data = body[14:14 + size]
    return [(bytes(data), rssi)] if len(data) == size and rssi != RSSI_UNKNOWN else []


def mgmt_answer(packet, opcode):
    """(status, return parameters) of the kernel's answer to `opcode`, or None for another event."""
    if len(packet) < 9:
        return None
    code, _index, _length = struct.unpack_from('<HHH', packet)
    if code in (MGMT_EV_CMD_COMPLETE, MGMT_EV_CMD_STATUS) and struct.unpack_from('<H', packet, 6)[0] == opcode:
        return packet[8], bytes(packet[9:])
    return None


def mgmt_powered(packet, index):
    """True or False from a NEW_SETTINGS event of controller `index`, 'gone' from its INDEX_REMOVED, else None."""
    if len(packet) < 6:
        return None
    code, at, length = struct.unpack_from('<HHH', packet)
    if at != index:
        return None
    if code == MGMT_EV_INDEX_REMOVED:
        return 'gone'
    if code == MGMT_EV_NEW_SETTINGS and length >= 4 and len(packet) >= 10:
        return bool(struct.unpack_from('<I', packet, 6)[0] & MGMT_SETTING_POWERED)
    return None


def open_control():
    """The kernel's Bluetooth management socket (root)."""
    sock = socket.socket(tcbt.AF_BLUETOOTH, socket.SOCK_RAW | socket.SOCK_CLOEXEC, tcbt.BTPROTO_HCI)
    addr = tcbt._SockaddrHci(tcbt.AF_BLUETOOTH, HCI_DEV_NONE, HCI_CHANNEL_CONTROL)
    import ctypes
    if tcbt._libc().bind(sock.fileno(), ctypes.byref(addr), ctypes.sizeof(addr)) != 0:
        code = ctypes.get_errno()
        sock.close()
        raise OSError(code, os.strerror(code))
    return sock


def own_controller(found):
    """The controller to listen on: the lowest real one (the PC's own, or a desk's own stick); never the one a host
    lends a desk (virtual), which the host listens on itself."""
    real = [c for c in found if not c.get('virtual')]
    return min(real, key=lambda c: c['index']) if real else None


class LocalListener:
    """A PC with one desk, or a desk with its own stick: listens beside bluetoothd while wanted() is true; closes the
    socket and takes its monitor away when it is not."""

    def __init__(self, on_number, wanted, controllers=tcbt.controllers, open_socket=open_control, log=log,
                 monitor_file=None, sleep=time.sleep):
        self.on_number, self.wanted, self.controllers, self.open_socket = on_number, wanted, controllers, open_socket
        self.log, self.monitor_file, self.sleep = log, monitor_file or MONITOR_FILE, sleep
        self.sock = None
        self.index = None
        self.handle = None
        self.powered = False
        self.said = ''
        self.stop = False

    def listening(self):
        """Listening really runs: the socket open, our monitor in, the adapter powered."""
        return self.sock is not None and self.handle is not None and self.powered

    def _say(self, text):
        if text != self.said:
            self.said = text
            self.log(text)

    def _ask(self, opcode, params, seconds=2.0):
        self.sock.send(mgmt_command(opcode, self.index, params))
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            ready, _, _ = select.select([self.sock], [], [], max(0.0, deadline - time.monotonic()))
            if not ready:
                break
            packet = self.sock.recv(4096)
            got = mgmt_answer(packet, opcode)
            if got is not None:
                return got
            self._reports(packet)
        return None

    def _reports(self, packet):
        got = mgmt_powered(packet, self.index)
        if got == 'gone':
            raise OSError('the adapter is gone')
        if got is not None:
            self.powered = got
            self._say('the adapter is ' + ('on' if got else 'off'))
        for data, rssi in mgmt_reports(packet):
            number = ad_number(data)
            if number is not None:
                self.on_number(number, rssi)

    def _forget_old_monitor(self):
        try:
            with open(self.monitor_file, encoding='utf-8') as handle:
                old = json.load(handle)
            os.unlink(self.monitor_file)
        except (OSError, ValueError):
            return
        if isinstance(old, dict) and old.get('index') == self.index and isinstance(old.get('handle'), int):
            self._ask(MGMT_OP_REMOVE_ADV_MONITOR, struct.pack('<H', old['handle']))

    def open(self):
        found = own_controller(self.controllers())
        if found is None:
            self._say('no Bluetooth adapter of its own to listen on')
            return False
        self.index = found['index']
        self.sock = self.open_socket()
        info = self._ask(MGMT_OP_READ_INFO, b'')
        # READ_INFO: address (6), version (1), manufacturer (2), supported (4), then the current settings (4)
        self.powered = bool(info and info[0] == 0 and len(info[1]) >= 17
                            and struct.unpack_from('<I', info[1], 13)[0] & MGMT_SETTING_POWERED)
        self._forget_old_monitor()
        got = self._ask(MGMT_OP_ADD_ADV_PATTERNS_MONITOR, monitor_params())
        if got and got[0] == 0 and len(got[1]) >= 2:
            self.handle = struct.unpack_from('<H', got[1])[0]
            try:
                tcproof._write_private(self.monitor_file, json.dumps({'index': self.index,
                                                                      'handle': self.handle}).encode())
            except OSError:
                pass
            self._say(f"listening beside the PC's Bluetooth service ({found['name']})")
        else:
            # An older kernel or adapter without monitors: only what a search of the browser brings is heard.
            self._say(f"listening beside the PC's Bluetooth service ({found['name']}), no monitor: status "
                      + (str(got[0]) if got else 'none'))
        return True

    def close(self):
        if self.sock is not None:
            if self.handle is not None:
                try:
                    self._ask(MGMT_OP_REMOVE_ADV_MONITOR, struct.pack('<H', self.handle), 1.0)
                    os.unlink(self.monitor_file)
                except OSError:
                    pass
            self.sock.close()
        self.sock, self.handle, self.powered = None, None, False

    def round(self):
        """One look: open or close as wanted, then read what came within a second."""
        if not self.wanted():
            if self.sock is not None:
                self.close()
                self._say('not listening')
            self.sleep(TICK)
            return
        if self.sock is None and not self.open():
            self.sleep(5)
            return
        ready, _, _ = select.select([self.sock], [], [], TICK)
        if ready:
            self._reports(self.sock.recv(4096))

    def run(self):
        """Rounds until stopped. Any error (the socket's, or one from passing a number on) closes the socket, so
        listening() says false, and it opens again after 5 seconds: the thread never ends by itself."""
        while not self.stop:
            try:
                self.round()
            except Exception as exc:   # noqa: BLE001 one bad round never ends the listener
                self._say(f'the Bluetooth management socket: {exc.__class__.__name__}')
                try:
                    self.close()
                except Exception:   # noqa: BLE001
                    try:
                        self.sock.close()
                    except Exception:   # noqa: BLE001
                        pass
                    self.sock, self.handle, self.powered = None, None, False
                self.sleep(5)

    def start(self):
        threading.Thread(target=self.run, name='phone-listen', daemon=True).start()


# ---------- the screen ----------

SWAY_GET_OUTPUTS = 3


def screen_dark(path=None):
    """True when every monitor is off (sway's outputs: thinclient-power's screen-off or the lock's). Not known (sway
    does not answer): False, so nothing is held back."""
    import tcwindow
    try:
        ipc = tcwindow.SwayIPC(path, timeout=1.0)
    except tcwindow.IpcError:
        return False
    try:
        outputs = ipc.request(SWAY_GET_OUTPUTS)
    except tcwindow.IpcError:
        return False
    finally:
        ipc.close()
    if not isinstance(outputs, list):
        return False
    outputs = [o for o in outputs if isinstance(o, dict) and o.get('active', True) is not False]
    lit = [o for o in outputs if o.get('power', o.get('dpms', True)) is not False]
    return bool(outputs) and not lit


# ---------- the ERP's answers ----------

def _message(status, body):
    return tcsupport._message(status, body)


def _seconds(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 3600:
        return None
    return value


def read_offered(status, body):
    """{sign_in, unlock, minimum_signal (None when not given or out of range)}, or None (no usable answer)."""
    message = _message(status, body)
    if message is None or message.get('ok') is not True:
        return None
    if not isinstance(message.get('sign_in'), bool) or not isinstance(message.get('unlock'), bool):
        return None
    signal = message.get('minimum_signal')
    return {'sign_in': message['sign_in'], 'unlock': message['unlock'],
            'minimum_signal': signal if signal_ok(signal) else None}


def _busy(status):
    """{'result': limited | not_available} for an HTTP answer that means the ERP is busy (HTTP_BUSY), else None."""
    code = HTTP_BUSY.get(status)
    return {'result': code} if code else None


def _refusal(message):
    if message.get('ok') is False and message.get('code') in CODES:
        return {'result': message['code']}
    return {'result': NONE}


def read_heard(status, body):
    """{'result': 'show', secret, seconds_left} | {'result': 'quiet'} | {'result': <code>} | {'result': 'none'}."""
    message = _message(status, body)
    if message is None:
        return _busy(status) or {'result': NONE}
    if message.get('ok') is not True:
        return _refusal(message)
    if message.get('show') is False:
        return {'result': 'quiet'}
    secret, left = message.get('secret'), _seconds(message.get('seconds_left'))
    if message.get('show') is True and isinstance(secret, str) and HEX64.fullmatch(secret) and left is not None:
        return {'result': 'show', 'secret': secret, 'seconds_left': min(left, CODE_SECONDS)}
    return {'result': NONE}


def _note(value):
    return value if isinstance(value, str) and 0 < len(value) <= NOTE_MAX else None


def read_typed(status, body):
    """{'result': 'note', number_hash, note} | {'result': 'wait', number_hash} | {'result': <code>} | 'none'."""
    message = _message(status, body)
    if message is None:
        return _busy(status) or {'result': NONE}
    if message.get('ok') is not True:
        return _refusal(message)
    r = message.get('number_hash')
    if not (isinstance(r, str) and HEX64.fullmatch(r)):
        return {'result': NONE}
    if message.get('wait') is True:
        return {'result': 'wait', 'number_hash': r}
    note = _note(message.get('note'))
    return {'result': 'note', 'number_hash': r, 'note': note} if note else {'result': NONE}


def read_state(status, body):
    """{'result': 'waiting' | 'typed' | 'ended', note (or None)[, accepted]} | {'result': <code>} | {'result': 'none'}.
    accepted (draft 6, changes 15 and 16): only in the answer to a `state` with `end`, true only when this PC's own
    end came in time; left out when the server does not give it (an older server)."""
    message = _message(status, body)
    if message is None:
        return _busy(status) or {'result': NONE}
    if message.get('ok') is not True:
        return _refusal(message)
    if message.get('state') not in STATES:
        return {'result': NONE}
    got = {'result': message['state'], 'note': _note(message.get('note'))}
    if isinstance(message.get('accepted'), bool):
        got['accepted'] = message['accepted']
    return got


# ---------- the questions ----------

def get(url, timeout):
    """(status, body) of one GET, no cookie, the normal TLS check, no redirect followed."""
    opener = urllib.request.build_opener(tcsupport._NoRedirect(),
                                         urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    request = urllib.request.Request(url, method='GET', headers={'Accept': 'application/json'})
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, response.read(65536)
    except urllib.error.HTTPError as error:
        return error.code, b''


class Asker(tcsupport.Asker):
    """The desk's four questions. The signed ones carry this thin client's machine key and node name (as "Get help"
    does) and this start's session key's signature (tcproof)."""

    def __init__(self, get_fn=get, **kwargs):
        kwargs.setdefault('seconds', ASK_SECONDS)
        super().__init__(**kwargs)
        self.get = get_fn

    def offered(self):
        site = self.proof.site(self.desk_url())
        if not site:
            return None
        got = tcsupport.within(lambda: self.get(site + OFFERED_PATH, OFFERED_WAIT), OFFERED_WAIT)
        return read_offered(*got) if got else None

    def _signed_call(self, path, make_text, fields):
        who = self._who()
        if who is None:
            return None
        site, key, name = who
        signature = self._sign(make_text(site, key, name))
        if signature is None:
            return None
        answer = self._call(site, path, dict(fields, machine_key=key, name=name, signature=signature))
        return answer

    def heard(self, number_hash, place):
        if not (HEX64.fullmatch(number_hash or '') and place in PLACES):
            return {'result': 'bad_request'}
        got = self._signed_call(HEARD_PATH, lambda s, k, n: tcproof.heard_text(s, k, n, number_hash, place),
                                {'number_hash': number_hash, 'place': place})
        return read_heard(*got) if got else {'result': NONE}

    def typed(self, secret, characters, browser):
        got = self._signed_call(TYPED_PATH,
                                lambda s, k, n: tcproof.typed_text(s, k, n, secret, characters, browser),
                                {'secret': secret, 'characters': characters, 'browser': browser})
        return read_typed(*got) if got else {'result': NONE}

    def state(self, secret, end=''):
        site = self.proof.site(self.desk_url())
        if not site:
            return {'result': NONE}
        fields = {'secret': secret}
        if end:
            fields['end'] = end
        got = self._call(site, STATE_PATH, fields)
        return read_state(*got) if got else {'result': NONE}


# ---------- the desk ----------

class Start:
    """One phone's start as this desk knows it. state: 'dark' (heard, screen off, not asked), 'asking', 'open' (the
    field shows for it), 'signin' (its code was typed here)."""
    __slots__ = ('n', 'r', 'heard_at', 'state', 'secret', 'ends_at', 'opened_at', 'place', 'typed', 'looked_at')

    def __init__(self, n, r, heard_at):
        self.n, self.r, self.heard_at, self.looked_at = n, r, heard_at, heard_at
        self.state, self.secret, self.ends_at, self.opened_at, self.place, self.typed = 'dark', '', 0.0, 0.0, '', False


class Phone:
    """The desk's side (module docstring). asker: Asker; place(): 'out' (nobody signed in), 'locked' or None (someone
    signed in and not locked: nothing); dark(): screen_dark; ours(): settings. spawn runs a call beside the request
    (the tests run it at once)."""

    def __init__(self, asker, place, dark=screen_dark, ours=settings, clock=time.monotonic, log=log, sleep=time.sleep):
        self.asker, self.place, self.dark, self.ours = asker, place, dark, ours
        self.clock, self.log, self.sleep = clock, log, sleep
        self.lock = threading.RLock()
        self.starts = {}            # R -> Start (live ones carry N)
        self.remembered = {}        # R -> until when it is not asked again
        self.offer = None           # the ERP's last usable `offered`, with 'at'
        self.offer_asked = None
        self.last_place = None
        self.signin = None          # {'start', 'note', 'since', 'failed', 'ended'}
        self.typing = False
        self.polling = False
        self.spawn = lambda call: threading.Thread(target=call, daemon=True).start()
        self.listeners = []         # callables: our own listener's listening()
        self.host_said = (False, -1e9)   # the host's last {"listening"}, and when
        self.qr_until = 0.0         # phone-qr: today's QR step runs until then (0: none)
        self.untyped = []           # when windows closed here with nothing typed (the last QUIET_WITHIN seconds)
        self.quiet_until = 0.0      # no window opens by itself until then
        self.told = None            # the last end told: {'end', 'told': telling | accepted | not_accepted}
        self.new = Room(NEW_BURST, NEW_EVERY, clock())   # room for new numbers
        self.crowded = False        # numbers are being dropped now (said once in the log)

    def listening(self):
        """Listening really runs for this desk now: our own listener, or the host's scan (told within LISTEN_FRESH)."""
        if any(listening() for listening in self.listeners):
            return True
        on, at = self.host_said
        return on and self.clock() - at < LISTEN_FRESH

    # -- is the way on --
    def refresh_offered(self):
        if not self.ours()['sign_in']:
            return None
        got = self.asker.offered()
        with self.lock:
            self.offer_asked = self.clock()
            if got is not None:
                self.offer = dict(got, at=self.clock())
        return got

    def offered_now(self):
        with self.lock:
            if self.offer is None or self.clock() - self.offer['at'] > OFFERED_FRESH:
                return None
            return self.offer

    def offered_answer(self, wait=False):
        """phone-offered: {sign_in, unlock}, or {unknown: true}. With wait, within OFFERED_WAIT in all: the ERP is
        asked when nothing is kept, then, when the way is on and this desk takes numbers, listening is waited for
        (our listener or the host starts a second or a few after the way is on)."""
        started = self.clock()
        ours = self.ours()
        if not ours['sign_in']:
            return {'sign_in': False, 'unlock': False, 'listening': False}
        offer = self.offered_now()
        if offer is None and wait:
            self.refresh_offered()
            offer = self.offered_now()
        if offer is None:
            return {'unknown': True, 'listening': False}
        sign_in = offer['sign_in']
        if wait and sign_in:
            self._wait_listening(started)
        return {'sign_in': sign_in, 'unlock': sign_in and ours['unlock'] and offer['unlock'],
                'listening': sign_in and self.listening()}

    def _wait_listening(self, started):
        """Until listening runs, or OFFERED_WAIT less ANSWER_MARGIN after `started`; at once when this desk takes no
        numbers now (nobody listens for it then)."""
        if not self.wants_numbers():
            return
        for _ in range(int(OFFERED_WAIT / LISTEN_WAIT_STEP) + 1):
            if self.listening() or self.clock() - started >= OFFERED_WAIT - ANSWER_MARGIN:
                return
            self.sleep(LISTEN_WAIT_STEP)

    def way(self):
        """None when this way is off now; else {'unlock', 'minimum'}."""
        ours = self.ours()
        offer = self.offered_now() if ours['sign_in'] else None
        if not offer or not offer['sign_in']:
            return None
        minimum = offer['minimum_signal'] if offer.get('minimum_signal') is not None else ours['minimum_signal']
        return {'unlock': ours['unlock'] and offer['unlock'], 'minimum': minimum}

    @staticmethod
    def _allowed(place, way):
        return way is not None and (place == 'out' or (place == 'locked' and way['unlock']))

    def qr_running(self):
        """phone-qr: today's QR passkey step runs on this desk now (told by the page or the lock)."""
        return self.clock() < self.qr_until

    def qr(self, on):
        """phone-qr {on}: the QR step starts (the fields close, no number is taken) or is over."""
        with self.lock:
            self.qr_until = self.clock() + QR_MOST_SECONDS if on else 0.0
            if on:
                for start in [s for s in self.starts.values() if s.state in ('dark', 'open')]:
                    self._forget(start, remember=start.state == 'open')
        self.log('the QR step ' + ('runs: not listening' if on else 'is over'))

    def quiet(self):
        """After QUIET_WINDOWS windows with nothing typed within QUIET_WITHIN seconds: no window opens by itself."""
        return self.clock() < self.quiet_until

    def wake(self):
        """phone-wake: the line "Initiate login on your phone" was pressed while quiet: the quiet ends now."""
        with self.lock:
            was = self.quiet()
            self.untyped, self.quiet_until = [], 0.0
        if was:
            self.log('the line was pressed: the quiet is over')

    def _untyped(self, start):
        """An open window closed with nothing typed (the lock is held): counted, and quiet after the third."""
        now = self.clock()
        self._forget(start)
        self.untyped = [t for t in self.untyped if now - t < QUIET_WITHIN] + [now]
        if len(self.untyped) >= QUIET_WINDOWS:
            self.untyped, self.quiet_until = [], now + QUIET_SECONDS
            self.log(f'{QUIET_WINDOWS} windows with nothing typed: none opens by itself for {QUIET_SECONDS} s')

    def wants_numbers(self):
        """phone-listen: whether this desk takes numbers now (the way is on, no QR step runs, and nobody signed in or
        locked with unlocking on)."""
        return not self.qr_running() and self._allowed(self.place(), self.way())

    # -- a number heard --
    def _forget(self, start, remember=True):
        """The start is over here: N goes, R is remembered (once per number)."""
        self.starts.pop(start.r, None)
        start.n, start.secret = None, ''
        if remember:
            now = self.clock()
            self.remembered[start.r] = now + REMEMBER_SECONDS
            if len(self.remembered) > REMEMBERED_MOST:
                self.remembered = {r: t for r, t in self.remembered.items() if t > now}
                over = len(self.remembered) - REMEMBERED_MOST
                if over > 0:
                    for r in sorted(self.remembered, key=self.remembered.get)[:over]:
                        del self.remembered[r]

    def _asking(self):
        return sum(1 for s in self.starts.values() if s.state == 'asking')

    def _room(self, now):
        """Whether a new number may be taken now (the lock is held): fewer than ASKING_MOST questions running, fewer
        than STARTS_MOST starts kept and room for a new number (NEW_BURST, then one every NEW_EVERY seconds). Taken:
        the room is used. Not taken: dropped and not remembered (said once in the log, never which)."""
        room = (len(self.starts) < STARTS_MOST and self._asking() < ASKING_MOST and self.new.has(now))
        if room:
            self.new.take(now)
        elif not self.crowded:
            self.log('many phones\' numbers at once: some are not taken for now')
        self.crowded = not room
        return room

    def _ask_heard(self, start):
        """`heard` for this start on a thread of its own; no thread to be had: the start goes, not remembered."""
        try:
            self.spawn(lambda: self._heard(start))
        except Exception as exc:   # noqa: BLE001 (RuntimeError: no thread can start now)
            with self.lock:
                self._forget(start, remember=False)
            self.log(f'a phone nearby: not asked ({exc.__class__.__name__})')

    def number(self, n, rssi):
        """A number heard (the host's, or our own listener's)."""
        if not isinstance(n, bytes) or len(n) != N_BYTES or not isinstance(rssi, int):
            return
        way = self.way()
        if way is None or rssi < way['minimum'] or self.qr_running() or self.quiet():
            return
        r = hashlib.sha256(n).hexdigest()
        now = self.clock()
        with self.lock:
            if self.remembered.get(r, 0) > now:
                return
            start = self.starts.get(r)
            again = start is not None
            if again:
                start.heard_at = now
                # kept for a dark screen: asked once the screen is lit (looked at once a second at most)
                if start.state != 'dark' or now - start.looked_at < DARK_LOOK_EVERY:
                    return
                start.looked_at = now
            else:
                place = self.place()
                if not self._allowed(place, way) or not self._room(now):
                    return
                start = self.starts[r] = Start(n, r, now)
                start.place = place
        if self.dark():
            if not again:
                self.log('a phone nearby while the screen is dark: waiting for a touch')
            return
        with self.lock:
            if start.state != 'dark' or self.starts.get(r) is not start:
                return
            if again:
                place = self.place()
                if not self._allowed(place, way) or self._asking() >= ASKING_MOST:
                    return                  # it stays dark for now
                start.place = place
            start.state = 'asking'
        self._ask_heard(start)

    def woken(self):
        """Somebody touched the mouse or the keys (swayidle's resume): ask for the numbers still heard."""
        now = self.clock()
        place = self.place()
        way = self.way()
        with self.lock:
            due = [s for s in self.starts.values() if s.state == 'dark' and now - s.heard_at <= DARK_HEARD_SECONDS]
            due = due[:max(0, ASKING_MOST - self._asking())]     # the others stay dark for now
            for start in due:
                start.state, start.place = 'asking', place
        quiet = self.quiet()
        for start in due:
            if self._allowed(place, way) and not quiet:
                self._ask_heard(start)
            else:
                with self.lock:
                    self._forget(start, remember=False)

    def _heard(self, start):
        """`heard` for one start. A lost answer: asked once more after a second (the ERP gives the same secret). The
        ERP busy (PASSING): asked again every HEARD_AGAIN_EVERY seconds while the number is still heard (within
        HEARD_STILL_SECONDS) and the start lives, for CODE_SECONDS at most after the first ask."""
        got = {'result': NONE}
        first = self.clock()
        lost = False
        for _ in range(HEARD_TRIES):
            got = self.asker.heard(start.r, start.place)
            result = got.get('result')
            if result == NONE and not lost:
                lost = True
                self.sleep(1)
                continue
            if result not in PASSING:
                break
            now = self.clock()
            with self.lock:
                live = self.starts.get(start.r) is start
                still = now - start.heard_at <= HEARD_STILL_SECONDS
            if not (live and still) or now - first + HEARD_AGAIN_EVERY > CODE_SECONDS:
                break
            self.sleep(HEARD_AGAIN_EVERY)
        with self.lock:
            if got.get('result') == 'show' and start.r in self.starts:
                start.state, start.secret = 'open', got['secret']
                start.opened_at = self.clock()
                start.ends_at = start.opened_at + got['seconds_left']
                self.log(f"a phone nearby: the field opens ({start.place})")
                self._poll_on()
            else:
                self._forget(start)
                result = got.get('result')
                self.log('a phone nearby: no field (' + ('no answer' if result == NONE else 'the ERP was busy'
                                                          if result in PASSING else 'the ERP said no') + ')')

    # -- the field --
    def _open(self, now, late=0.0):
        return [s for s in self.starts.values() if s.state == 'open' and now < s.ends_at + late]

    def window(self):
        """phone-window: {show, seconds_left, place, quiet}."""
        now = self.clock()
        with self.lock:
            open_ = self._open(now)
            quiet = self.quiet() and self.signin is None and not self.qr_running()
            if not open_ or self.signin is not None or self.qr_running():
                return {'show': False, 'seconds_left': 0, 'place': '', 'quiet': quiet}
            newest = max(open_, key=lambda s: s.opened_at)
            left = max(s.ends_at for s in open_) - now
            return {'show': True, 'seconds_left': max(1, math.ceil(left)), 'place': newest.place, 'quiet': False}

    def typed(self, characters, browser):
        """phone-typed: the two characters typed at this desk, and F of this browser's flow."""
        chars = characters.upper() if isinstance(characters, str) else ''
        if not CHARACTERS.fullmatch(chars) or not (isinstance(browser, str) and HEX32.fullmatch(browser)):
            return {'result': 'bad_request'}
        now = self.clock()
        with self.lock:
            if self.signin is not None or self.typing:
                return {'result': 'busy'}
            open_ = self._open(now)          # no key after the 15 seconds
            if not open_:
                return {'result': 'too_late'}
            newest = max(open_, key=lambda s: s.opened_at)
            self.typing = True
            newest.typed = True
        try:
            # The same fields again count as no second try: at once after a lost answer, then once a second while
            # the ERP is busy (PASSING, draft 6 change 10), each leaving within the code's seconds, all within
            # TYPED_MOST_SECONDS (the page and the lock wait for two ASK_SECONDS and a little).
            got = {'result': NONE}
            first = self.clock()
            for attempt in range(TYPED_TRIES):
                if attempt:
                    if attempt > 1 or got.get('result') != NONE:
                        self.sleep(STATE_EVERY)
                    now = self.clock()
                    if now >= newest.ends_at or now - first + ASK_SECONDS > TYPED_MOST_SECONDS:
                        break
                got = self.asker.typed(newest.secret, chars, browser)
                if got.get('result') not in (NONE,) + PASSING:
                    break
            with self.lock:
                if got.get('result') in ('note', 'wait'):
                    matched = self.starts.get(got['number_hash'])
                    if matched is not None and matched.state == 'open' and matched.n is not None:
                        matched.state, matched.typed = 'signin', True
                        self.signin = {'start': matched, 'note': got.get('note'), 'since': self.clock(),
                                       'failed': False, 'ended': False}
                        self.told = None        # a new sign-in: no earlier end's word stands
                        self._poll_on()
                        self.log('the code was typed here: the sign-in runs')
                        if got['result'] == 'note':
                            return {'result': 'note', 'note': got['note'], 'number': matched.n.hex()}
                        return {'result': 'wait'}
                    got = {'result': 'failed'}
                # any refusal: this field is over
                for start in self._open(self.clock(), LATE_SECONDS + ASK_SECONDS * 2):
                    self._forget(start)
                result = got.get('result')
                self.log('the code typed here was refused: ' + (result if result in CODES else 'no answer'))
                return {'result': result if result in CODES else 'failed'}
        finally:
            with self.lock:
                self.typing = False

    def result(self):
        """phone-result."""
        with self.lock:
            told = {'told': self.told['told'], 'told_end': self.told['end']} if self.told else {}
            si = self.signin
            if si is None:
                return dict({'state': 'none'}, **told)
            if si['failed']:
                return dict({'state': 'failed'}, **told)
            if si['ended']:
                return dict({'state': 'ended'}, **told)
            if si['note']:
                return dict({'state': 'note', 'note': si['note'], 'number': si['start'].n.hex()}, **told)
            return dict({'state': 'waiting'}, **told)

    def end(self, how):
        """phone-end: how the browser's sign-in ended; told to the ERP, and N is forgotten."""
        if how not in ENDS:
            return {}
        with self.lock:
            si, self.signin = self.signin, None
            if si is None:                  # nothing to tell: never an earlier end's word for this one
                self.told = {'end': how, 'told': 'not_accepted'}
                return {}
            secret = si['start'].secret
            self._forget(si['start'])
        self._end_told(secret, how)
        self.log('the sign-in ended: ' + how)
        return {}

    def _end_told(self, secret, how):
        """The end is told to the ERP in its own thread; phone-result says how that went (the lock asks it)."""
        told = {'end': how, 'told': 'telling'}
        with self.lock:
            self.told = told
        self.spawn(lambda: self._tell_end(secret, how, told))

    def _tell_end(self, secret, how, told=None):
        """`state` with `end`, once a second at most, while the ERP gives no answer or says not_available (END_AGAIN),
        until END_SECONDS after it was first sent (draft 6, changes 7 and 10); END_TRIES is only an outer cap. Accepted
        only with the answer's accepted: true (changes 15 and 16); accepted: false, an ok answer without it (an older
        server) or a refusal stops at once, not accepted. Returns whether it was accepted."""
        first = self.clock()
        got = {'result': NONE}
        for attempt in range(END_TRIES):
            started = self.clock()
            got = self.asker.state(secret, how)
            if got.get('result') not in END_AGAIN:
                break
            if attempt == END_TRIES - 1 or self.clock() - first >= END_SECONDS:
                break
            self.sleep(max(0.0, STATE_EVERY - (self.clock() - started)))
        result = got.get('result')
        accepted = result in STATES and got.get('accepted') is True
        if told is not None:
            with self.lock:
                told['told'] = 'accepted' if accepted else 'not_accepted'
        if result in END_AGAIN:
            self.log('how the sign-in ended was never answered')
        elif result in STATES and not accepted:
            self.log('how the sign-in ended was answered: not accepted'
                     + ('' if got.get('accepted') is False else ' (no accepted in the answer)'))
        elif not accepted:
            self.log('how the sign-in ended was refused: ' + (result if result in CODES else 'an unknown answer'))
        return accepted

    # -- once a second while a field is open or a sign-in runs --
    def _poll_on(self):
        if not self.polling:
            self.polling = True
            self.spawn(self._poll)

    def poll_once(self):
        """One round of `state` questions; False when there is nothing left to ask about."""
        now = self.clock()
        with self.lock:
            if self.place() is None and self.signin is None:    # someone signed in by another way: fields close
                for start in list(self.starts.values()):
                    if start.state == 'open':
                        self._forget(start)
            if not self.typing:
                for start in [s for s in self.starts.values() if s.state == 'open' and now >= s.ends_at + LATE_SECONDS]:
                    self._untyped(start)         # the time is over, nothing typed
            asks = [(s, s.secret) for s in self.starts.values() if s.state == 'open']
            si = self.signin
            if si is not None:
                asks.append((si['start'], si['start'].secret))
            if not asks:
                self.polling = False
                return False
        for start, secret in asks:
            got = self.asker.state(secret)
            with self.lock:
                result = got.get('result')
                if si is not None and start is si['start']:
                    if self.signin is not si:
                        continue
                    if result in ('typed', 'waiting') and got.get('note') and not si['note']:
                        si['note'] = got['note']
                    elif result == 'ended':
                        si['ended'] = True
                    elif result in CODES and result not in PASSING:   # busy: asked again at the next round
                        si['failed'] = True
                    if self.clock() - si['since'] >= SIGNIN_SECONDS:
                        self.signin = None
                        self._forget(start)
                        self._end_told(secret, 'failed')
                        self.log('the sign-in did not finish in time')
                    continue
                if start.state != 'open':
                    continue
                if result in PASSING:
                    continue                     # the ERP is busy: the field stays for its seconds, asked again
                if result == 'ended' or result in CODES:
                    self._untyped(start)         # over with nothing typed (the phone stopped, or the time ran out)
                elif result == 'typed' and not self.typing:
                    self._forget(start)          # typed at another PC: not counted for the quiet
        return True

    def _poll(self):
        while True:
            started = self.clock()
            if not self.poll_once():
                return
            self.sleep(max(0.0, STATE_EVERY - (self.clock() - started)))

    # -- the helper's own round --
    def tick(self):
        """Every second: `offered` when the sign-in page or the lock opens and every OFFERED_EVERY seconds while one
        stands there (only with our own switch on); old remembered numbers and dark ones go."""
        now = self.clock()
        place = self.place()
        with self.lock:
            opened = place is not None and place != self.last_place
            self.last_place = place
            self.remembered = {r: t for r, t in self.remembered.items() if t > now}
            for start in [s for s in self.starts.values() if s.state == 'dark' and now - s.heard_at > DARK_KEEP_SECONDS]:
                self._forget(start, remember=False)
            due = place is not None and (opened or self.offer_asked is None or now - self.offer_asked >= OFFERED_EVERY)
        if due and self.ours()['sign_in']:
            self.refresh_offered()

    def page_opens(self):
        """The kiosk starts (its sign-in page follows): `offered` at once."""
        with self.lock:
            self.offer_asked = None
            self.qr_until = 0.0

    def run(self):
        while True:
            try:
                self.tick()
            except Exception as exc:   # noqa: BLE001 one bad round never ends the helper
                self.log(f'round failed: {exc.__class__.__name__}')
            self.sleep(TICK)

    def start(self):
        threading.Thread(target=self.run, name='phone-signin', daemon=True).start()

    # -- thinclient-profile-ctl's requests --
    def request(self, verb, args, root):
        """One of the requests in the module docstring. Raises KeyError for another verb, PermissionError for a root
        request from someone else."""
        if verb == 'phone-offered':
            return self.offered_answer(args.get('wait') is True)
        if verb == 'phone-window':
            return self.window()
        if verb == 'phone-typed':
            return self.typed(args.get('characters'), args.get('browser'))
        if verb == 'phone-result':
            return self.result()
        if verb == 'phone-end':
            return self.end(args.get('end'))
        if verb == 'phone-qr':
            self.qr(args.get('on') is True)
            return {}
        if verb == 'phone-wake':
            self.wake()
            return {}
        if verb in ROOT_VERBS and not root:
            raise PermissionError(verb)
        if verb == 'phone-listen':
            return {'listen': self.wants_numbers()}
        if verb == 'phone-number':
            got = read_desk_message({'n': args.get('n'), 'rssi': args.get('rssi')})
            if got is not None:
                self.number(*got)
            return {}
        if verb == 'phone-host':
            on = read_host_listening({'listening': args.get('listening')})
            if on is not None:
                with self.lock:
                    self.host_said = (on, self.clock())
            return {}
        raise KeyError(verb)


VERBS = ('phone-offered', 'phone-window', 'phone-typed', 'phone-result', 'phone-end', 'phone-qr', 'phone-wake',
         'phone-listen', 'phone-number', 'phone-host')
ROOT_VERBS = ('phone-listen', 'phone-number', 'phone-host')
