"""The thin client's part of "Report error", first step (P107; owner, 29 and 30 December 2026, "build" on 1 January
2027; docs/guides/thin-clients.md, "Report error").

A person who is stopped and can't go on (a page does not open, no sign-in) presses "Report error" in the Desk. The Desk
knows the page; the thin client keeps the report, its log and a covered picture, and sends them
to the ERP by itself, from the system side (thinclient-faults, root), as it sends its own fault reports (tcfaults).

- **The calls** (the server side's contract, version 5): `POST <site>/api/method/erpnext_drive_integrations.
  error_reports.api.open` with {report, ticket}, then `attach` with {id, part, sha256, data, ticket, client, name}
  for the log and the picture (contract version 5: a ticket counts only with the client and the name). The ticket
  is the open Work session's, as for fault reports; the ERP takes the person from it, never
  from the report. Nobody signed in: nothing is sent (the SMS way waits until the ERP's `offer` says `sms` true).
- **One report is one case:** its `id` is made once, when the person presses, and is the same at every try; the same
  `id` again sends nothing new.
- **Kept** in TC_DATA/faults (in memory without it, lost with a restart): 5 unsent at most of one person (one more is
  not taken: `failed`, and nothing that waits is dropped for it), 7 days; each is bound to the person who pressed
  (an HMAC-SHA-256 of the sign-in name with this PC's own random key, never the name or the ticket; report_key) and
  goes only with that person's ticket. A sent one is deleted at once. A new key (none was kept, or another one) can't
  match the kept ones: they are dropped, never sent without their person.
- **Its end, until a Desk of that person heard it** (contract section 24, 1 January 2027): `sent` with its case, or
  `failed`, kept (`ends`, without the log or the picture) until a Desk page of the same person was told (`heard`),
  at most KEPT_SECONDS after the end. After the Desk has loaded, `back` gives the person signed in each report of
  theirs whose end no Desk heard yet, and each that waits.
- **The log** (log_text): lines `YYYY-MM-DD HH:MM:SS place: text` in UTC, the newest last, at most LOG_MOST bytes (the
  older lines are cut). Passwords, keys, tokens and Wi-Fi passphrases are removed from every line (scrub), then the
  grey rule's `log`; the names this thin client knows (the signed-in person's, the Desk's `names`) are grey in it.
- **The error sentence** the Desk sends is greyed again here with those names (grey_message), so one miss is not
  enough; its secrets out, cut at 300 characters.
- **The grey rule** is the server side's `grey.json` with its reader `grey.py`, carried unchanged in grey/ (GREY_FILE)
  and swapped whole when the server side makes a new one.
  Without them, Grey takes the safe side: every page is private, a sentence without a list is all grey, no label is
  drawn.
- **The picture** (grey_frame): for now no picture of the screen is taken (contract section 24, 1 January 2027, as
  the Windows client): a plain grey one of the focused monitor's size (sway's numbers only; GREY_SIZE when it can't
  say) is drawn, whatever `page`, `all` and `boxes` say. capture (tccapture: one frame through sway's wlr-screencopy
  into a memory buffer) and looked_frame stay in the tree, unused by the report. On the grey picture the buttons
  (`labels`, only those
  that stand exactly so in grey.json) and the error sentence (`message_box`) are drawn again as text, in DejaVu Sans
  Bold (tcmark's reader), each inside its own box and never outside it. An uncovered picture is never kept or sent.

Written with AI assistance (Claude).
"""
import base64
import hashlib
import hmac
import importlib.machinery
import importlib.util
import inspect
import json
import math
import os
import re
import secrets
import ssl
import struct
import threading
import time
import urllib.error
import urllib.request
import zlib

import tcfaults
import tcmark

API = '/api/method/erpnext_drive_integrations.error_reports.api.'
CLIENT = 'thin'
KINDS = ('page_not_open', 'sign_in_failed', 'start_failed', 'other')
PAGE = re.compile(r'^[a-z0-9_.-]{2,60}\Z')
CODE = re.compile(r'^[A-Z][A-Z0-9_]{2,39}\Z')
ID = re.compile(r'^[0-9a-f]{32}\Z')
CASE_MOST = 32
MESSAGE_MOST = 300
LOG_MOST = 256 * 1024                # before base64; the older lines are cut
PICTURE_MOST = 2 * 1024 * 1024       # before base64
SIDE_MOST = 8192                     # pixels a side
AGO_MOST = 604800
KEPT = 5
KEPT_SECONDS = 7 * 86400
ATTACH_SECONDS = 86400               # the ERP takes a part until 24 hours after `open`
BOXES_MOST = 32                      # as "Get help" (tccover.BOXES_MAX); more: everything is grey
LABELS_MOST = 32                     # more: none is drawn
LABEL_MOST = 40
NAMES_MOST = 200                     # the Desk's `names`: at most so many (contract version 4); more: the first ones
NAME_MOST = 80                       # characters of one name
NAME_LEAST = 2                       # a shorter name is not looked for (it would grey parts of other words)
LINE_MOST = 1000                     # one log line at most (characters)
JOURNAL_LINES = 3000                 # this start's journal lines read at most for one report
TRIES = tcfaults.TRIES               # 1, 5, 15, then every 60 minutes
HOUR, DAY = 3600, 86400
POST_SECONDS = 30
LOOK_GAP = 0.25                      # a window that just closed can stay on the screen about 200 ms after sway drops it
FRAME_SECONDS = 1.7                  # from the press reaching the service: the looks and the frame, or no picture
GIVE_UP = ('bad_request', 'too_big', 'id_taken')
STORE = 'error-reports.json'
PART_FILES = {'log': '.log.b64', 'picture': '.png.b64'}
PART_FILE = re.compile(r'^[0-9a-f]{32}\.(?:log|png)\.b64(?:\.new)?\Z')
DONE_KEPT = 3600                     # how long a finished report's state can still be asked (seconds)
ENDS_MOST = 200                      # ends no Desk heard yet, on this PC at most (the oldest go past it; our own bound)
VAULT = os.environ.get('THINCLIENT_VAULT', '/run/thinclient-vault')
KEY_PATH = os.path.join(VAULT, 'error-reports', 'key')   # the key that binds a kept report to its person
KEY_BYTES = 32
# The server side's grey rule (erpnext_drive_integrations/error_reports/grey.json and grey.py), carried unchanged in
# grey/ beside this file. Without them, Grey takes the safe side.
GREY_FILE = os.environ.get('THINCLIENT_GREY_FILE', '/usr/local/lib/thinclient/grey/grey.json')
GREY_MARK = '\u2587\u2587\u2587'
BLOCK = '\u2587'
GREY = (0x80, 0x80, 0x80)            # the flat grey of "Get help"'s cover (tcrfb.GREY)
INK = (0x1f, 0x23, 0x28)             # the words drawn again
GREY_SIZE = (1280, 720)              # the grey picture's size when sway can't say the focused monitor's (our own)
SMALLEST = 0.3                       # a text is made smaller down to this part of its size, then cut (as tcmark)


def log(text):
    print('thinclient-faults: report: ' + text, flush=True)


# ---------- what the Desk sends ----------

def _box(value):
    """[x, y, w, h] in pixels of the whole screen, rounded outwards, as (x0, y0, x1, y1); None when not of that form."""
    if not isinstance(value, list) or len(value) != 4:
        return None
    if not all(type(v) in (int, float) and math.isfinite(v) and abs(v) <= 1 << 20 for v in value):
        return None
    x, y, w, h = value
    if w < 0 or h < 0:
        return None
    return math.floor(x), math.floor(y), math.ceil(x + w), math.ceil(y + h)


def from_desk(msg):
    """The Desk's `report` message, checked and rebuilt, or None when it can't be a report (no id of its form, a kind
    not in KINDS). Everything is grey (`all` True) unless `all` is exactly False, there are at most BOXES_MOST boxes and
    every one is of its form. A page of another form is `unknown`; a code of another form is left out; the message
    loses its secrets (scrub) and is cut at MESSAGE_MOST (greyed again with the names by grey_message, before it is
    kept). A label or a message box not of its form is left out; more than LABELS_MOST labels: none. Whether a label
    may be drawn is Grey.label's. `names` (the names the Desk knows, contract version 4): texts of NAME_LEAST to
    NAME_MOST characters, the first NAMES_MOST; only for cleaning, never kept or sent. `at` (when the press reached
    desk-support.js, milliseconds since 1970, put on by the extension): a finite number, for the picture's deadline
    only (press_arrived), never kept or sent."""
    if not isinstance(msg, dict) or not (isinstance(msg.get('id'), str) and ID.match(msg['id'])):
        return None
    if msg.get('kind') not in KINDS:
        return None
    page = msg['page'] if isinstance(msg.get('page'), str) and PAGE.match(msg['page']) else 'unknown'
    out = {'id': msg['id'], 'kind': msg['kind'], 'page': page, 'all': True, 'boxes': [], 'labels': [],
           'message_box': None, 'names': []}
    if isinstance(msg.get('code'), str) and CODE.match(msg['code']):
        out['code'] = msg['code']
    if isinstance(msg.get('message'), str) and msg['message'].strip():
        out['message'] = scrub(' '.join(msg['message'].split()))[:MESSAGE_MOST]
    boxes = msg.get('boxes')
    if msg.get('all') is False and isinstance(boxes, list) and len(boxes) <= BOXES_MOST:
        got = [_box(b) for b in boxes]
        if all(got):
            out['all'], out['boxes'] = False, got
    labels = msg.get('labels')
    if isinstance(labels, list) and len(labels) <= LABELS_MOST:
        for label in labels:
            if (isinstance(label, dict) and isinstance(label.get('text'), str)
                    and 1 <= len(label['text']) <= LABEL_MOST and _box(label.get('box'))):
                out['labels'].append((label['text'], _box(label['box'])))
    if msg.get('message_box') is not None:
        out['message_box'] = _box(msg['message_box'])
    if isinstance(msg.get('names'), list):
        out['names'] = [n.strip() for n in msg['names'][:NAMES_MOST]
                        if isinstance(n, str) and NAME_LEAST <= len(n.strip()) <= NAME_MOST]
    if press_at(msg.get('at')) is not None:
        out['at'] = press_at(msg['at'])
    return out


def press_at(at):
    """`at` as a float (milliseconds since 1970), or None when it is not a finite number."""
    if isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at):
        return None
    return float(at)


def press_arrived(at, mono, wall, most=None):
    """When the press reached desk-support.js, on the monotonic clock: `mono` less its age (`wall` less `at`), both read
    when the press reached this service. None (no picture; the case goes all the same) when `at` is missing or not a
    number, the age is below 0, or over FRAME_SECONDS: the Desk may already show another page."""
    at = press_at(at)
    if at is None:
        return None
    age = wall - at / 1000
    if not 0 <= age <= (FRAME_SECONDS if most is None else most):
        return None
    return mono - age


def known_names(work, desk_names=()):
    """The names this thin client knows for a report: the signed-in person's sign-in name and the part before its @
    (from the Work ticket), and the Desk's `names`. For cleaning only."""
    names = []
    user = (work or {}).get('user') if isinstance(work, dict) else None
    if isinstance(user, str) and user.strip():
        names.append(user.strip())
        if '@' in user:
            names.append(user.split('@', 1)[0].strip())
    names += [n.strip() for n in desk_names if isinstance(n, str)]
    seen, out = set(), []
    for name in names:
        if NAME_LEAST <= len(name) <= NAME_MOST and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def name_words(names):
    """What of the names is looked for, as the grey rule's reader does it: each whole name, and each word of three
    letters or more of it (of a mail address only what stands before the @, also that part whole), the longest first."""
    words = set()
    for name in names:
        if isinstance(name, str) and NAME_LEAST <= len(name.strip()) <= NAME_MOST:
            words.add(name.strip())
            words.update(w for w in (name.split('@')[0].strip(), *re.split(r'[ .,_-]+', name.split('@')[0])) if len(w) >= 3)
    return sorted(words, key=lambda w: (-len(w), w))


def names_form(names):
    """One pattern for all the names (name_words): any case, never inside a longer word; None without a name. One
    search over a whole text, however many names (200 names and 3000 lines are one pass, not 600 000)."""
    words = name_words(names)
    if not words:
        return None
    groups = {}                     # by the first letter, so a word start tries only the names that begin so
    for word in words:              # (name_words: the longest first, kept in each group)
        groups.setdefault(word[0].casefold(), []).append(word)
    parts = [re.escape(group[0][0]) + '(?:' + '|'.join(re.escape(w[1:]) for w in group) + ')'
             for group in groups.values()]
    return re.compile(r'(?<!\w)(?:' + '|'.join(parts) + r')(?!\w)', re.I)


def grey_names(text, names):
    """Every one of the names still in `text` grey, in one pass."""
    form = names if isinstance(names, re.Pattern) else names_form(names)
    return form.sub(GREY_MARK, text) if form is not None else text


def grey_message(grey, message, names):
    """The Desk's error sentence as it may be kept and sent: greyed again here with `sentence(message, [], names)`
    (contract version 6) and the names this thin client knows (known_names), so a name the Desk missed is not enough
    to let it through; its secrets out first (Grey.sentence), cut at MESSAGE_MOST. '' stays ''."""
    if not message:
        return ''
    return ' '.join(grey.sentence(message, [], names).split())[:MESSAGE_MOST]


# ---------- secrets, and the grey rule ----------

_SECRETS = (
    (re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)', re.S), '[removed]'),
    (re.compile(r'(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]+'), r'\1 [removed]'),
    (re.compile(r'(?i)\b((?:[a-z]+[_-])?(?:password|passwd|passphrase|psk|secret|token|ticket|api[_-]?key|'
                r'auth[_-]?key|private[_-]?key|session[_-]?key|signature|cookie|csrf|otp|sid))'
                r'(["\']?\s*[=:]\s*)("[^"]*"|\'[^\']*\'|[^\s,;&]+)'), r'\1\2[removed]'),
    (re.compile(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*'), '[removed]'),     # a signed web token
    (re.compile(r'\btskey-[A-Za-z0-9-]+'), '[removed]'),
    (re.compile(r'\b(?:nodekey|privkey|mkey|discokey|nlpriv):[0-9a-f]+'), '[removed]'),
    (re.compile(r'\b[0-9a-fA-F]{40,}\b'), '[removed]'),                  # a key or a digest in hex
    # a Wi-Fi network's file in iwd's folder is named after the network (a phone's hotspot is often its owner's
    # name): a path to one, as an error text can carry it, keeps only its folder and kind
    (re.compile(r"(/var/lib/iwd/)[^/\s'\"]+?(\.(?:psk|open|8021x)(?:\.new)?)"), r'\1[removed]\2'),
    # a run of 40 or more letters, digits and + / _ - with capitals, small letters and digits in it: a key or a token
    # in base64 (a path, all small letters, stays)
    (re.compile(r'[A-Za-z0-9+/_-]{40,}={0,2}'),
     lambda m: '[removed]' if re.search('[A-Z]', m[0]) and re.search('[a-z]', m[0]) and re.search('[0-9]', m[0])
     else m[0]),
)


def scrub(text):
    """Passwords, keys, tokens, tickets and Wi-Fi passphrases out of one text, always, before any grey rule: a named
    value after `=` or `:`, a Bearer or Basic credential, a private key block, a signed web token, a private network
    key, a run of 40 or more hex digits, and a run of 40 or more letters, digits and + / _ - that mixes capitals,
    small letters and digits (what a key or a token looks like; a long path stays); and the network's name in the
    path of an iwd network file."""
    for form, into in _SECRETS:
        text = form.sub(into, text)
    return text


_QUOTED = re.compile(r'"[^"]*"|\u201c[^\u201d]*\u201d|\'[^\'\s][^\']*\'')


class Grey:
    """The server side's grey rule: grey.json at `path` and its reader grey.py beside it (it reads grey.json from its
    own folder), both carried unchanged in grey/ and swapped whole when the server side makes a new one (grey.py:
    sentence(text, private[, names]), log(text[, names]), private_page(page), label(text); a reader without `names`
    is still taken). Our own scrub runs first,
    always; the names are taken out of a log line here as well, whichever reader it is. Without them, or with a file that can't be read, the safe side:
    every page is private, a sentence without a list is all grey, a log line loses what stands in quotation marks, no
    label is drawn."""

    def __init__(self, path=GREY_FILE):
        self.path, self.reader, self.log_names, self.sentence_names = path, None, False, False
        try:
            with open(path, encoding='utf-8') as handle:
                json.load(handle)
            reader = os.path.join(os.path.dirname(path), 'grey.py')
            loader = importlib.machinery.SourceFileLoader('thinclient_grey', reader)
            spec = importlib.util.spec_from_loader('thinclient_grey', loader)
            module = importlib.util.module_from_spec(spec)
            loader.exec_module(module)
        except Exception:   # noqa: BLE001 a missing, broken or foreign reader: the safe side
            return
        if all(callable(getattr(module, name, None)) for name in ('sentence', 'log', 'private_page', 'label')):
            self.reader = module
            try:
                self.log_names = len(inspect.signature(module.log).parameters) >= 2
                self.sentence_names = len(inspect.signature(module.sentence).parameters) >= 3
            except (TypeError, ValueError):
                self.log_names = self.sentence_names = False

    def sentence(self, text, private, names=()):
        """`text` with its private words grey: `private` a list (empty: nothing is private), None: all of it grey;
        `names`: those this PC knows, in the sentence or not (contract version 6), grey wherever they stand."""
        text = scrub(text)
        names = [n for n in names if isinstance(n, str)]
        if self.reader is not None:
            if self.sentence_names:
                text = self.reader.sentence(text, private, list(names))
            else:
                text = self.reader.sentence(text, private)
        elif private is None:
            return GREY_MARK
        else:
            for word in sorted((w for w in private if isinstance(w, str) and w), key=len, reverse=True):
                text = text.replace(word, GREY_MARK)
        return grey_names(text, names)

    def log(self, text, names=()):
        """A log, one line or many, as it may leave: its secrets out, then the grey rule's `log` (with the names, when
        the reader takes them), then every name still in it grey, in one pass over the whole text."""
        text = scrub(text)
        names = [n for n in names if isinstance(n, str)]
        if self.reader is None:
            text = _QUOTED.sub(GREY_MARK, text)
        elif self.log_names:
            text = self.reader.log(text, list(names))
        else:
            text = self.reader.log(text)
        return grey_names(text, names)

    def private_page(self, code):
        if self.reader is not None:
            return bool(self.reader.private_page(code))
        return True

    def label(self, text):
        """Whether a button's word may be drawn again: it stands exactly so in grey.json's `labels`."""
        return self.reader is not None and bool(self.reader.label(text))


# ---------- the log ----------

def journal_rows(output):
    """(wall seconds, place, text) of `journalctl -o json` output; the place is the program, else the unit."""
    rows = []
    for line in (output or '').splitlines():
        try:
            entry = json.loads(line)
            at = int(entry['__REALTIME_TIMESTAMP']) / 1e6
        except (ValueError, KeyError, TypeError):
            continue
        text = entry.get('MESSAGE')
        if isinstance(text, list):       # journald gives a text that is not UTF-8 as a list of numbers
            text = bytes(b for b in text if isinstance(b, int) and 0 <= b < 256).decode('utf-8', 'replace')
        if not isinstance(text, str):
            continue
        place = entry.get('SYSLOG_IDENTIFIER') or entry.get('_SYSTEMD_UNIT') or entry.get('_TRANSPORT') or 'system'
        rows.append((at, str(place), text))
    return rows


def fault_rows(queue):
    """The automatic fault reports that wait (tcfaults.Faults.queue), one line each: its id, kind, part and repeats."""
    rows = []
    for r in queue or []:
        if isinstance(r, dict) and type(r.get('at')) in (int, float) and isinstance(r.get('id'), str):
            rows.append((float(r['at']), 'thinclient-faults',
                         f"automatic report {r['id']} waits: {r.get('kind')}, part {r.get('part')}, "
                         f"mode {r.get('mode')}, {r.get('again', 0)} more"))
    return rows


_CONTROL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f]')


def log_text(rows, grey, most=LOG_MOST, names=()):
    """The report's log: each row (wall seconds, place, text) as `YYYY-MM-DD HH:MM:SS place: text` in UTC, one line
    each, cleaned by Grey.log with `names` (the whole log at once: the reader keeps each line's time), the newest last;
    the oldest lines go first when the whole would be over `most` bytes."""
    lines = []
    for at, place, text in sorted(rows, key=lambda r: r[0]):
        text = _CONTROL.sub(' ', text.replace('\r', ' ').replace('\n', ' '))[:LINE_MOST]
        place = _CONTROL.sub(' ', place)[:80]
        lines.append(time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(at)) + f' {place}: {text}')
    # the whole log at once: the grey rule and the names are one pass over it, not one for each line
    lines = grey.log('\n'.join(lines), names).split('\n') if lines else []
    kept, size = [], 0
    for line in reversed(lines):
        size += len(line.encode('utf-8')) + 1
        if size > most:
            break
        kept.append(line)
    return '\n'.join(reversed(kept)) + ('\n' if kept else '')


# ---------- the picture ----------

def _runs(text):
    return [p for p in re.split('(' + BLOCK + ')', text) if p]


def _block_width(font, size):
    return font.layout('M')[1] * size / font.units


def _width(font, text, size):
    return sum(font.layout(p)[1] * size / font.units if p != BLOCK else _block_width(font, size) for p in _runs(text))


def _wrap(font, text, size, width):
    """`text` broken into lines of at most `width` pixels at `size` (a word longer than a line stands alone; it is cut
    when drawn)."""
    lines, line = [], ''
    for word in text.split():
        trial = (line + ' ' + word) if line else word
        if line and _width(font, trial, size) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + ([line] if line else [])


def _line_edges(font, text, size, left, baseline):
    """The edges of one line whose left end is at `left` on `baseline`; a `▇` is a solid block."""
    edges, x = [], left
    for part in _runs(text):
        if part == BLOCK:
            w = _block_width(font, size)
            top, bottom, a, b = baseline - size * 0.75, baseline + size * 0.05, x + w * 0.08, x + w * 0.92
            edges += [(a, top, a, bottom), (a, bottom, b, bottom), (b, bottom, b, top), (b, top, a, top)]
            x += w
            continue
        w = font.layout(part)[1] * size / font.units
        edges += tcmark.text_edges(font, part, size, x + w / 2, baseline, angle=0.0)
        x += w
    return edges


def words_in_box(font, text, box_w, box_h, one_line):
    """Coverage rows (box_h by box_w) of `text` drawn inside the box: as large as fits, smaller down to SMALLEST of the
    start size, then cut at the box's edges (the raster ends there, so nothing is ever drawn outside it). one_line: a
    button's word, centred; else the sentence, broken into lines from the top left."""
    start = max(1.0, min(box_h * 0.7, 48.0))
    size = start
    while True:
        lines = [text] if one_line else _wrap(font, text, size, box_w)
        fits = all(_width(font, t, size) <= box_w for t in lines) and (one_line or len(lines) * size * 1.25 <= box_h)
        if fits or size * 0.9 < start * SMALLEST:
            break
        size *= 0.9
    edges = []
    for n, line in enumerate(lines):
        if one_line:
            edges += _line_edges(font, line, size, max(0.0, (box_w - _width(font, line, size)) / 2),
                                 (box_h + size * 0.7) / 2)
        else:
            edges += _line_edges(font, line, size, 0.0, size * 1.25 * n + size)
    return tcmark.rasterize(edges, box_w, box_h)


def cover(pixels, width, height, everything, boxes, labels=(), message='', message_box=None, font=None):
    """Paint the picture (`pixels`: a bytearray of RGB, `width` by `height`) as the grey rule says, in place: all of it
    grey when `everything`, else each of `boxes` (x0, y0, x1, y1). Only then, and only when all of it is grey, the
    words are drawn again as text: each label (text, box), and `message` in `message_box`; a box that is not wholly in
    the picture is left out, and without a font nothing is drawn. Returns how many texts were drawn."""
    grey = bytes(GREY)
    if not everything:
        for x0, y0, x1, y1 in boxes:
            x0, y0, x1, y1 = max(0, x0), max(0, y0), min(width, x1), min(height, y1)
            if x1 <= x0 or y1 <= y0:
                continue
            row = grey * (x1 - x0)
            for y in range(y0, y1):
                pixels[(y * width + x0) * 3:(y * width + x1) * 3] = row
        return 0
    pixels[:] = grey * (width * height)
    if font is None:
        return 0
    jobs = [(t, b, True) for t, b in labels]
    if message and message_box:
        jobs.append((message, message_box, False))
    drawn = 0
    for text, (x0, y0, x1, y1), one_line in jobs:
        if x0 < 0 or y0 < 0 or x1 > width or y1 > height or x1 <= x0 or y1 <= y0:
            continue
        for dy, row in enumerate(words_in_box(font, text, x1 - x0, y1 - y0, one_line)):
            base = ((y0 + dy) * width + x0) * 3
            for dx, a in enumerate(row):
                if a > 0:
                    at = base + dx * 3
                    pixels[at:at + 3] = bytes(round(g + (i - g) * a) for g, i in zip(GREY, INK))
        drawn += 1
    return drawn


def png(pixels, width, height, most=None):
    """An RGB picture as PNG (standard library only), compressed row by row, so no second copy of the picture is
    made. None as soon as it grows past `most` bytes."""
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    stride = width * 3
    packer, parts, size = zlib.compressobj(6), [], 0
    for y in range(height):
        part = packer.compress(b'\0' + pixels[y * stride:(y + 1) * stride])
        if part:
            parts.append(part)
            size += len(part)
            if most is not None and size > most:
                return None
    parts.append(packer.flush())
    if most is not None and size + len(parts[-1]) > most:
        return None
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', b''.join(parts)) + chunk(b'IEND', b''))


def covered_picture(taken, request, grey, font=None):
    """The picture as it may leave, as PNG bytes: `taken` (width, height, RGB bytearray) covered for `request`
    (from_desk) in place. For now all of it is grey for every call, whatever `page`, `all` and `boxes` say (the server
    side's contract, section 24, 1 January 2027, as the Windows client does: the Desk shows people's data on nearly
    every page); then the labels Grey.label allows and the sentence are drawn again as text. `boxes` stay in the call
    (from_desk, cover) for a page that needs more one day; they uncover nothing here. None: nothing taken, a size of
    no screen, or over PICTURE_MOST (no picture goes; the case goes all the same)."""
    if not taken:
        return None
    width, height, pixels = taken
    if not (0 < width <= SIDE_MOST and 0 < height <= SIDE_MOST and len(pixels) == width * height * 3):
        return None
    everything = True                      # every call; never request['all'] or the page
    labels = [(t, b) for t, b in request['labels'] if grey.label(t)]
    cover(pixels, width, height, everything, request['boxes'], labels, request.get('message', ''),
          request['message_box'], font)
    data = png(pixels, width, height, PICTURE_MOST)
    return data if data and len(data) <= PICTURE_MOST else None


def grey_frame(size_fn=None):
    """The picture of a report for now (the server side's contract, section 24, 1 January 2027, as the Windows
    client): no picture of the screen is taken; a plain grey one is drawn, (width, height, RGB bytearray), of the
    focused monitor's size as sway says it (tccapture.focused_size: only its numbers), so the Desk's boxes for the
    buttons and the sentence stand where they stood; GREY_SIZE when sway can't say. covered_picture then draws the
    words on it. capture and looked_frame stay in the tree, unused by the report, for a page that needs more one
    day."""
    size = None
    try:
        if size_fn is None:
            import tccapture
            size_fn = tccapture.focused_size
        size = size_fn()
    except Exception:   # noqa: BLE001 the size not known: the fixed one
        size = None
    if not (isinstance(size, tuple) and len(size) == 2 and all(type(v) is int and 0 < v <= SIDE_MOST for v in size)):
        size = GREY_SIZE
    width, height = size
    return width, height, bytearray(bytes(GREY) * (width * height))


def capture(seconds=None):
    """The focused monitor as (width, height, RGB bytearray), in memory only, or None (no picture goes; the case and
    its log go all the same): tccapture, our own small Wayland client (wlr-screencopy, standard library only), within
    tccapture.SECONDS (or `seconds`, when less), so report-taken goes within 2 seconds. The caller covers it before
    anything is kept or sent."""
    try:
        import tccapture
        if seconds is None:
            return tccapture.capture()
        if seconds <= 0:
            return None
        return tccapture.capture(seconds=min(tccapture.SECONDS, seconds))
    except Exception:   # noqa: BLE001 no picture, never a failed report
        return None


def desk_alone(seconds=None):
    """Whether only the Desk's own window is on the screen, with the keyboard, and the screen is not locked
    (tccapture.desk_alone, "Get help"'s rule), sway asked within `seconds` when given; False when it can't be told."""
    try:
        import tccapture
        if seconds is None:
            return tccapture.desk_alone() is True
        return tccapture.desk_alone(seconds=seconds) is True
    except Exception:   # noqa: BLE001
        return False


def looked_frame(arrived, clock=time.monotonic, sleep=time.sleep, gap=None, most=None):
    """The frame of one press and whether the Desk was alone on the screen at every look: (taken or None, alone).

    Look, wait LOOK_GAP, look again, take the frame, look a last time. A window that closed just before the press can
    stay on the screen for about 200 ms though sway no longer lists it: the wait lets it go before the frame. All of it
    within FRAME_SECONDS of `arrived` (when the press reached the service, monotonic): the Desk paints again 2 seconds
    after the press, so a frame or a look past that could belong to another page than the Desk's boxes. Past it, or
    with no time left for a step: no picture (the case and its log go all the same). Any look that says no, or can't
    tell: alone is False, and the caller greys all of it."""
    gap = LOOK_GAP if gap is None else gap
    deadline = arrived + (FRAME_SECONDS if most is None else most)

    def left():
        return deadline - clock()
    looks = [left() > 0 and desk_alone(left())]
    if left() <= gap:
        return None, False
    sleep(gap)
    if left() <= 0:
        return None, False
    looks.append(desk_alone(left()))
    if left() <= 0:
        return None, False
    taken = capture(left())
    if taken is None or left() <= 0:
        return None, False
    looks.append(desk_alone(left()))
    if left() <= 0:
        return None, False
    return taken, all(look is True for look in looks)


def not_alone(request):
    """The Desk was not alone on the screen at one of the looks around the frame (or it could not be told): all of it
    grey, and neither the buttons nor the sentence drawn again, because the Desk's boxes and labels know only its own
    page."""
    request['all'], request['boxes'], request['labels'], request['message_box'] = True, [], [], None
    return request


# ---------- the ERP ----------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(origin, name, body=None, timeout=POST_SECONDS):
    """(status, message): one call to the ERP (POST with a JSON body, GET without one), the normal TLS check, no cookie,
    no redirect followed; message is the answer's `message` object, else {}. (0, {}) without an answer."""
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    data = None if body is None else json.dumps(body, separators=(',', ':')).encode('utf-8')
    request = urllib.request.Request(origin + API + name, data=data, method='GET' if body is None else 'POST',
                                     headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with opener.open(request, timeout=timeout) as response:
            status, said = response.status, response.read(8192)
    except urllib.error.HTTPError as error:
        status = error.code
        try:
            said = error.read(8192)
        except OSError:
            said = b''
    except (OSError, ValueError):
        return 0, {}
    try:
        message = json.loads(said.decode('utf-8')).get('message')
    except (UnicodeDecodeError, ValueError, AttributeError):
        message = None
    return status, message if isinstance(message, dict) else {}


def read_offer(message):
    """The ERP's `offer` answer as {on, sms}, or None when it is not of that form (an older server: no button)."""
    if not isinstance(message, dict) or message.get('ok') is not True:
        return None
    if not isinstance(message.get('on'), bool) or not isinstance(message.get('sms'), bool):
        return None
    return {'on': message['on'], 'sms': message['sms']}


def button_shown(offer, signed_in):
    """Whether "Report error" may show on a page of the thin client's own (contract section 0): the site says on, and
    somebody is signed in or the SMS way is open. No answer (None): no button."""
    return bool(offer and offer['on'] and (signed_in or offer['sms']))


def _mounted(folder):
    try:
        with open('/proc/mounts', encoding='utf-8') as handle:
            return any(len(line.split()) > 1 and line.split()[1] == folder for line in handle)
    except OSError:
        return False


def report_key(path=KEY_PATH, vault=VAULT, mounted=_mounted):
    """(key, kept): the random key that binds a kept report to its person. Made once on this PC and kept, root only
    (0600 in a 0700 folder), in its vault, which only this PC opens (sealed to its TPM, or bound to its hardware), so
    a copy of the stick does not carry it. No vault open, or the key can't be written: a new key for this start only,
    in memory (kept False); a key file of another length is replaced by a new key."""
    if not mounted(vault):
        return secrets.token_bytes(KEY_BYTES), False
    try:
        with open(path, 'rb') as handle:
            key = handle.read(KEY_BYTES + 1)
        if len(key) == KEY_BYTES:
            return key, True
    except OSError:
        pass
    key = secrets.token_bytes(KEY_BYTES)
    try:
        folder = os.path.dirname(path)
        os.makedirs(folder, mode=0o700, exist_ok=True)
        os.chmod(folder, 0o700)
        fd = os.open(path + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'wb') as handle:
            handle.write(key)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(path + '.new', path)
        return key, True
    except OSError:
        return key, False


def key_id(key):
    """What the queue keeps to know its key again: a keyed value of a fixed text, which tells nothing of the key."""
    return hmac.new(key, b'thinclient error reports', hashlib.sha256).hexdigest()[:16]


def who(work, key):
    """The person a report belongs to, as HMAC-SHA-256 with this PC's key (never the name or the ticket, and not a
    plain hash, which could be guessed from a list of names): the sign-in name in lower case (contract version 6),
    else the session."""
    if not isinstance(work, dict) or not work.get('ticket'):
        return ''
    user = work.get('user').strip().lower() if isinstance(work.get('user'), str) else ''
    basis = user if user else 'session:' + str(work.get('session_id') or '')
    return hmac.new(key, basis.encode('utf-8'), hashlib.sha256).hexdigest()


# ---------- the reports ----------

_ASK = object()     # take(): who is signed in was not given, ask now

def _entry_ok(e):
    return (isinstance(e, dict) and isinstance(e.get('id'), str) and ID.match(e['id']) is not None
            and type(e.get('at')) in (int, float) and e.get('kind') in KINDS
            and isinstance(e.get('page'), str) and PAGE.match(e['page']) is not None
            and isinstance(e.get('who'), str) and isinstance(e.get('parts'), list)
            and all(p in PART_FILES for p in e['parts']))


def _end_ok(e):
    return (isinstance(e, dict) and isinstance(e.get('id'), str) and ID.match(e['id']) is not None
            and type(e.get('at')) in (int, float) and e.get('state') in ('sent', 'failed')
            and isinstance(e.get('who'), str) and e['who'] != '' and isinstance(e.get('case', ''), str))


class Reports:
    """The reports of "Report error" that wait, in `folder` (TC_DATA/faults, or in memory without it). Every function
    given: origin() -> 'https://<site>' or ''; work() -> {ticket, device, user, session_id} of the open Work session,
    or None; call(origin, name, body) -> (status, message). key: this PC's key (report_key when None).

    Kept reports whose key is not this one (a new key: none was kept in the vault, the vault is new, or the key lives
    in memory and the PC started again) can no longer be matched to their person; they are dropped at once, with their
    parts, and never sent with no owner binding, which would let them go with whoever signs in next.

    At most KEPT unsent reports of one person (contract section 24, 1 January 2027): one more is not taken (`failed`),
    and no report that waits, the person's or another's, is dropped for it. The end of a report (`sent` with its case,
    `failed`) is kept in `ends`, with the person's keyed value and without the log or the picture, until a Desk page of
    that person was told it (heard), or KEPT_SECONDS after the end."""

    def __init__(self, folder, version, origin, work, call_fn=None, clock=time.time, write=None, read=None, key=None):
        self.folder, self.origin, self.work = folder, origin, work
        self.version = version if isinstance(version, str) and tcfaults.VERSION.match(version) else 'unknown'
        self.call = call_fn or call
        self.clock = clock
        self.write = write or tcfaults._write
        self.read = read or tcfaults._read
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.tries = 0
        self.done = {}            # id -> (state, case, at, who): finished here and heard, still asked for a while
        self.ends = []            # {id, who, state, case, at}: finished, and no Desk of that person heard it yet
        if isinstance(key, bytes) and len(key) >= 16:
            self.key = key
        else:
            self.key, kept = report_key()
            log('the key for kept reports is ' + ('in the vault' if kept else 'for this start only (no vault open)'))
        self.key_id = key_id(self.key)
        try:
            kept = json.loads(self.read(self._path(STORE)) or '{}')
            self.queue = [e for e in (kept.get('queue') or []) if _entry_ok(e)]
            self.ends = [e for e in (kept.get('ends') or []) if _end_ok(e)][-ENDS_MOST:]
            other_key = kept.get('key') != self.key_id
        except Exception:   # noqa: BLE001 any fault in the file: an empty start
            self.queue, self.ends, other_key = [], [], False
        if other_key and (self.queue or self.ends):
            log(f'{len(self.queue)} kept report(s) and {len(self.ends)} end(s) dropped: this PC\'s key is new, '
                'they can\'t be matched to a person')
            self.ends = []
            for entry in list(self.queue):
                self._drop(entry, 'failed', end=False)
            self._keep()
        self._tidy()

    def _tidy(self):
        """A log or a picture that belongs to no kept report (a stop between writing it and the queue, a half-written
        .new) is deleted at the start."""
        kept = {e['id'] + PART_FILES[p] for e in self.queue for p in e['parts']}
        try:
            names = os.listdir(self.folder)
        except OSError:
            return
        for name in names:
            if PART_FILE.match(name) and name not in kept:
                try:
                    os.unlink(self._path(name))
                except OSError:
                    pass

    def _path(self, name):
        return os.path.join(self.folder, name)

    def _keep(self):
        try:
            self.write(self._path(STORE), json.dumps({'key': self.key_id, 'queue': self.queue, 'ends': self.ends},
                                                     separators=(',', ':')))
        except OSError:
            pass

    def _drop(self, entry, state, end=True):
        """The report leaves the queue with its parts. Its end is kept until a Desk of its person hears it (`end`),
        unless one heard it already (a case that was told while its parts still went)."""
        self.queue = [e for e in self.queue if e['id'] != entry['id']]
        for part in PART_FILES:
            try:
                os.unlink(self._path(entry['id'] + PART_FILES[part]))
            except OSError:
                pass
        case = entry.get('case', '') if state == 'sent' else ''
        now = self.clock()
        if end and not (state == 'sent' and entry.get('heard')):
            self.ends = [e for e in self.ends if e['id'] != entry['id']]
            self.ends.append({'id': entry['id'], 'who': entry['who'], 'state': state, 'case': case, 'at': float(now)})
            del self.ends[:-ENDS_MOST]
        else:
            self.done[entry['id']] = (state, case, now, entry['who'])
        self._keep()

    def _tidy_ends(self, now):
        """An end that no Desk of its person heard within KEPT_SECONDS goes."""
        if any(now - e['at'] > KEPT_SECONDS for e in self.ends):
            log('end(s) that no Desk heard in 7 days dropped')
            self.ends = [e for e in self.ends if now - e['at'] <= KEPT_SECONDS]
            self._keep()

    def unsent(self, person):
        """How many of this person's reports the ERP has no case for yet."""
        return sum(1 for e in self.queue if e['who'] == person and not e.get('case'))

    def take(self, request, log_data, picture=None, fault=None, work=_ASK):
        """A press of "Report error" (`request` from from_desk), kept to go by itself. Its state: 'waiting'; the state
        it has already (the same id again sends nothing new); or 'failed' (nobody signed in to Work, or KEPT of this
        person wait already: not taken, and nothing that waits is dropped for it). `work`: who was
        signed in at the press (asked once, then handed on, so a sign-in while the log is read can't make the report
        another person's); asked here only when it is not given."""
        with self.lock:
            known = self.state(request['id'])
            if known:
                return known[0]
            if work is _ASK:
                work = self.work()
            person = who(work, self.key)
            if not person or not tcfaults.NAME.match(str(work.get('device') or '')):
                return 'failed'
            if self.unsent(person) >= KEPT:   # one too many: not taken; nothing that waits is dropped for it
                log(f'a report was not kept: {KEPT} of this person wait already')
                self.not_taken(request['id'], person)
                return 'failed'
            entry = {'id': request['id'], 'at': float(self.clock()), 'kind': request['kind'], 'page': request['page'],
                     'who': person, 'parts': []}
            for field in ('code', 'message'):
                if request.get(field):
                    entry[field] = request[field]
            if isinstance(fault, str) and tcfaults.ID.match(fault):
                entry['fault'] = fault
            for part, data in (('log', (log_data or '').encode('utf-8')[-LOG_MOST:]), ('picture', picture or b'')):
                if data:
                    try:
                        self.write(self._path(entry['id'] + PART_FILES[part]), base64.b64encode(data).decode('ascii'))
                        entry['parts'].append(part)
                    except OSError:
                        pass
            self.queue.append(entry)
            self._keep()
        self.soon()
        return 'waiting'

    def not_taken(self, report_id, person):
        """A press that was not kept (`failed`) is kept as an end of its person (`ends`, no log, no picture), so its
        `failed` is told to that person's Desk only ("other" to anybody else signed in by the time it is asked), and
        after that person's next load when no Desk of theirs heard it at the press."""
        if not (isinstance(report_id, str) and ID.match(report_id) and person):
            return
        with self.lock:
            if self._known(report_id) is not None:
                return
            self.ends.append({'id': report_id, 'who': person, 'state': 'failed', 'case': '', 'at': float(self.clock())})
            del self.ends[:-ENDS_MOST]
            self._keep()

    def state(self, report_id):
        """(state, case) of a report: ('sent', case) once its case is open, ('waiting', ''), ('failed', ''); None when
        it is not known here."""
        got = self._known(report_id)
        return got[:2] if got else None

    def whose(self, report_id):
        """The keyed value of the person a report belongs to, or None when it is not known here."""
        got = self._known(report_id)
        return got[2] if got else None

    def _known(self, report_id):
        with self.lock:
            now = self.clock()
            self.done = {k: v for k, v in self.done.items() if now - v[2] < DONE_KEPT}
            if report_id in self.done:
                state, case, _, person = self.done[report_id]
                return state, case, person
            end = next((e for e in self.ends if e['id'] == report_id), None)
            if end is not None:
                return end['state'], end.get('case', ''), end['who']
            entry = next((e for e in self.queue if e['id'] == report_id), None)
            if entry is None:
                return None
            return ('sent', entry['case'], entry['who']) if entry.get('case') else ('waiting', '', entry['who'])

    def back(self, work=_ASK):
        """After the Desk has loaded (contract section 24): [(id, state, case)] of the person signed in now, oldest
        first: each report of theirs that waits, and each whose end no Desk of theirs heard yet. [] when nobody is."""
        if work is _ASK:
            work = self.work()
        person = who(work, self.key)
        if not person:
            return []
        with self.lock:
            self._tidy_ends(self.clock())
            out = [(e['at'], e['id'], 'sent', e['case']) if e.get('case') else (e['at'], e['id'], 'waiting', '')
                   for e in self.queue if e['who'] == person and not (e.get('case') and e.get('heard'))]
            out += [(e['at'], e['id'], e['state'], e.get('case', '')) for e in self.ends if e['who'] == person]
        return [(rid, state, case) for _, rid, state, case in sorted(out)]

    def heard(self, ids, work=_ASK):
        """A Desk page of the person signed in now was told the end of these reports: their ends are not kept any more
        (the state can still be asked for DONE_KEPT). Ends of another person, and reports that still wait, stay. How
        many were heard."""
        if work is _ASK:
            work = self.work()
        person = who(work, self.key)
        if not person:
            return 0
        ids, n = set(ids), 0
        with self.lock:
            now = self.clock()
            for end in [e for e in self.ends if e['id'] in ids and e['who'] == person]:
                self.ends.remove(end)
                self.done[end['id']] = (end['state'], end.get('case', ''), now, end['who'])
                n += 1
            for entry in self.queue:
                if entry['id'] in ids and entry['who'] == person and entry.get('case') and not entry.get('heard'):
                    entry['heard'] = True
                    n += 1
            if n:
                self._keep()
        return n

    @property
    def waiting(self):
        return len(self.queue)

    def soon(self):
        """Something changed for the better (a new report, somebody signed in): try at once."""
        self.tries = 0
        self.wake.set()

    def _later(self):
        wait = TRIES[min(self.tries, len(TRIES) - 1)]
        self.tries += 1
        return wait

    def report_text(self, entry, name, now):
        """The `report` field as it goes: the contract's fields and no others; `ago_s` counted again at every try."""
        out = {'v': 1, 'id': entry['id'], 'client': CLIENT, 'name': name, 'version': self.version,
               'kind': entry['kind'], 'page': entry['page'], 'ago_s': tcfaults.whole(now - entry['at'], AGO_MOST)}
        for field in ('code', 'message', 'fault'):
            if entry.get(field):
                out[field] = entry[field]
        return json.dumps(out, separators=(',', ':'))

    def send_one(self):
        """One step for the next report that may go now: open its case, or send one of its parts. The seconds until
        the next try (0: at once)."""
        with self.lock:
            now = self.clock()
            for e in [e for e in self.queue if now - e['at'] > KEPT_SECONDS]:
                self._drop(e, 'sent' if e.get('case') else 'failed')   # its end is kept until its person hears it
            self._tidy_ends(now)
            if not self.queue:
                return HOUR
            work = self.work()
            person, session = who(work, self.key), str((work or {}).get('session_id') or '')
            if not person:
                return HOUR           # nobody signed in: soon() at the next sign-in
            # this person's, not waiting out a limit, and not refused (not_known) with this same session's ticket
            ready = [e for e in self.queue if e['who'] == person and e.get('hold_until', 0) <= now
                     and (not e.get('held_session') or e['held_session'] != session)]
            if not ready:
                holds = [e['hold_until'] - now for e in self.queue if e['who'] == person and e.get('hold_until', 0) > now]
                return max(1, min(holds)) if holds else HOUR
            # every case is opened first; then the parts, the one tried longest ago first, so a part that keeps
            # failing does not hold up the others
            entry = min(ready, key=lambda e: (bool(e.get('case')), e.get('tried', 0)))
            entry['tried'] = now
            entry.pop('held_session', None)
        origin, name = self.origin(), str(work.get('device') or '')
        if not origin or not tcfaults.NAME.match(name):
            return self._later()
        if not entry.get('case'):
            body = {'report': self.report_text(entry, name, now), 'ticket': work['ticket']}
            status, said = tcfaults.within(lambda: self.call(origin, 'open', body), POST_SECONDS + 5, (0, {}))
            return self._answer(entry, status, said, session, part=None)
        part = entry['parts'][0] if entry['parts'] else None
        if part is None or now - entry.get('opened_at', now) > ATTACH_SECONDS:
            with self.lock:
                self._drop(entry, 'sent')
            return 0
        data = base64.b64decode(self.read(self._path(entry['id'] + PART_FILES[part])) or '')
        if not data:
            with self.lock:
                entry['parts'].remove(part)
                self._keep()
            return 0
        body = {'id': entry['id'], 'part': part, 'sha256': hashlib.sha256(data).hexdigest(),
                'data': base64.b64encode(data).decode('ascii'), 'ticket': work['ticket'], 'client': CLIENT, 'name': name}
        status, said = tcfaults.within(lambda: self.call(origin, 'attach', body), POST_SECONDS + 5, (0, {}))
        return self._answer(entry, status, said, session, part=part)

    def _answer(self, entry, status, said, session, part):
        """What the ERP's answer means for this report (the contract's table of refusals); part None: `open`."""
        said = said if isinstance(said, dict) else {}
        code = said.get('code') if isinstance(said.get('code'), str) else ''
        with self.lock:
            if entry not in self.queue:
                return 0
            if status == 200 and said.get('ok') is True:
                self.tries = 0
                if part is None:
                    case = said.get('case')
                    entry['case'] = case[:CASE_MOST] if isinstance(case, str) and case else '?'
                    entry['opened_at'] = self.clock()
                else:
                    entry['parts'].remove(part)
                self._keep()
                return 0
            if code in GIVE_UP:
                if part is None:
                    log(f'{entry["id"]} was refused ({code})')
                    self._drop(entry, 'failed')
                else:
                    log(f'{entry["id"]}: its {part} was refused ({code})')
                    entry['parts'].remove(part)
                    self._keep()
                return 0
            if code == 'not_known':          # the ticket ran out: it waits until the person is signed in again
                entry['held_session'] = session
                self._keep()
                return 0
            if code in ('off', 'too_many'):
                wait = HOUR if code == 'off' else tcfaults.whole(said.get('wait_s', HOUR), DAY, 1)
                entry['hold_until'] = self.clock() + wait
                self._keep()
                return 0
            return self._later()

    def run(self, stop=None):
        """The sender: one step at a time, waiting as the answers say, woken by soon()."""
        while stop is None or not stop.is_set():
            try:
                wait = self.send_one()
            except Exception:   # noqa: BLE001 a fault of the reporting itself is never reported
                wait = self._later()
            if wait:
                self.wake.wait(wait)
                self.wake.clear()
