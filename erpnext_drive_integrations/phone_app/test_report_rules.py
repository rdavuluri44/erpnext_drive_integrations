"""Reports from phones, the rules without Frappe (P331; owner and the MD, 21 December 2026).

The production app sends the developers' agents what a USB cable gave before: our own app's log, its last exit records
and one picture of the screen in front, after a crash or when a reader asks (`send_now`). For the first three months
the screen part is taken too, sensitive screens included; after that the owner switches it off (setting
`phone_report_screens`) and only the log is taken, for good.

This module holds what can be decided without a site: the upload's fields and their checks, the log's second
redaction (the phone redacts first), the caps, the folder name, and which stored reports to drop. The operational
numbers are admin settings in **Phone App Settings** (`custom_hr/app_settings.py`); the ceilings below hold whatever
a setting says.
"""
import base64
import binascii
import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone


class ReportError(Exception):
    """A refusal with a code the app can tell apart without reading the sentence."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


# ---------- ceilings in code, whatever a setting says ----------
BODY_MAX = 2_621_440  # the whole request (2.5 MB); the phone keeps its own body under 2 MB
LOG_MAX = 2_097_152  # the log's UTF-8 bytes
SCREEN_MAX = 1_572_864  # the JPEG's bytes after base64
EXITS_MAX = 16_384  # characters of the `exits` text
EXITS_MOST = 10
DESCRIPTION_MAX = 4096
KEEP_DAYS = 14  # agreed: a report is deleted after 14 days; not a setting
KEPT_CEILING = 10  # reports kept per phone, the ones it sent by itself at an error (`ERROR`) beside the others
STORE_CEILING_MB = 4096  # the whole store on the site
# "Send a report now": one wake-up per phone a minute at most, whoever asks, so repeated asks cannot keep a phone busy.
ASK_GAP_SECONDS = 60
# An unfinished write (a worker stopped half-way) older than this is removed.
UNFINISHED_HOURS = 1

# ---------- the upload (the app's field note, 21 December 2026): every value a string or null ----------
FIELDS = ('report_id', 'kind', 'occurred_at', 'taken_at', 'app_version', 'app_build', 'android_sdk', 'device',
          'screen', 'screen_captured', 'screen_note', 'screenshot', 'process_started_ms', 'log', 'log_cut', 'exits')
REQUIRED = ('report_id', 'kind', 'occurred_at', 'taken_at', 'app_version', 'app_build', 'android_sdk',
            'screen_captured', 'log', 'log_cut')
# P388: a test version's report by itself at a red error sentence. Kept and counted apart from all the others, so it
# never pushes one of them out nor makes one wait.
ERROR = 'error'
KINDS = ('request', 'crash', 'anr', 'native', ERROR)
# Why no picture came. `private_screen` and `camera` are taken too (named in the agreed plan); `server_off` is the
# server's own, never the phone's.
SCREEN_NOTES = ('not_open', 'app_ended', 'busy', 'too_large', 'failed', 'private_screen', 'camera')
SERVER_OFF = 'server_off'
EXIT_KEYS = ('at', 'reason', 'status', 'importance', 'pid', 'pss_kb', 'rss_kb', 'description')
REPORT_ID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}', re.I)
APP_VERSION = re.compile(r'[0-9A-Za-z.+_-]{1,40}')
SCREEN = re.compile(r'[A-Za-z0-9_.-]{1,60}')
DEVICE = re.compile(r'[A-Za-z0-9 ._()+-]{1,60}')  # as crash_rules.DEVICE
BUILD = re.compile(r'\d{1,10}')
SDK = re.compile(r'\d{2}')
SDK_LOW, SDK_HIGH = 21, 60
MILLIS = re.compile(r'\d{1,15}')
FLAG = ('0', '1')
JPEG = b'\xff\xd8\xff'
FUTURE = timedelta(minutes=10)
PAST = timedelta(days=31)


def parse_time(name, value, now):
    """An ISO 8601 time with a zone, not in the future (beyond the phone clock's slack) and not older than a month; as
    `YYYY-MM-DDTHH:MM:SSZ` in UTC."""
    wrong = ReportError(f'{name} must be an ISO 8601 time with a zone, for example 2026-12-21T10:15:00.000Z.',
                        'report_invalid')
    if not isinstance(value, str) or len(value) > 40:
        raise wrong
    try:
        moment = datetime.fromisoformat(value.replace('Z', '+00:00').replace('z', '+00:00'))
    except ValueError:
        raise wrong from None
    if moment.tzinfo is None:
        raise wrong
    moment = moment.astimezone(timezone.utc)
    if moment > now + FUTURE or moment < now - PAST:
        raise ReportError(f'{name} is not a time this report can have.', 'report_invalid')
    return moment.strftime('%Y-%m-%dT%H:%M:%SZ')


def _match(name, value, pattern, what):
    if value is None:
        return None
    if not pattern.fullmatch(value):
        raise ReportError(f'{name} must be {what}.', 'report_invalid')
    return value


def _exits(text):
    """The phone's exit records: a JSON array (as text) of at most 10 objects with the known keys only."""
    if text is None:
        return []
    if len(text) > EXITS_MAX:
        raise ReportError('exits is too long.', 'report_too_large')
    try:
        found = json.loads(text)
    except (ValueError, RecursionError):
        raise ReportError('exits must be a JSON array.', 'report_invalid') from None
    if not isinstance(found, list) or len(found) > EXITS_MOST or not all(isinstance(e, dict) for e in found):
        raise ReportError(f'exits must be a JSON array of at most {EXITS_MOST} objects.', 'report_invalid')
    out = []
    for entry in found:
        if set(entry) - set(EXIT_KEYS):
            raise ReportError('exits carry only ' + ', '.join(EXIT_KEYS) + '.', 'report_field_not_allowed')
        for key in EXIT_KEYS[1:-1]:
            number = entry.get(key)
            if number is not None and (type(number) is not int or abs(number) >= 2 ** 63):
                raise ReportError(f'exits: {key} must be a whole number.', 'report_invalid')
        at, about = entry.get('at'), entry.get('description')
        if at is not None and (not isinstance(at, str) or len(at) > 40):
            raise ReportError('exits: at must be a time.', 'report_invalid')
        if about is not None and (not isinstance(about, str) or len(about) > DESCRIPTION_MAX):
            raise ReportError('exits: description must be text.', 'report_invalid')
        out.append({k: entry.get(k) for k in EXIT_KEYS})
    return out


def check(fields, now):
    """The checked report from the upload's fields (a dict; Frappe's `cmd` left out by the caller), or a refusal.
    Answers (record, log, exits, screenshot): the record is metadata only; `screenshot` the JPEG's base64 or None.
    `now` is an aware UTC time."""
    extra = sorted(set(fields) - set(FIELDS))
    if extra:
        raise ReportError('A report carries only ' + ', '.join(FIELDS) + '. Not allowed: ' + ', '.join(map(str, extra))
                          + '.', 'report_field_not_allowed')
    for name in FIELDS:
        if fields.get(name) is not None and not isinstance(fields[name], str):
            raise ReportError(f'{name} must be text or null.', 'report_invalid')
    for name in REQUIRED:
        if fields.get(name) is None:
            raise ReportError(f'{name} is needed.', 'report_invalid')
    get = fields.get
    report_id = _match('report_id', get('report_id'), REPORT_ID, 'a UUID made by the app for this report').lower()
    if get('kind') not in KINDS:
        raise ReportError('kind must be ' + ', '.join(KINDS) + '.', 'report_invalid')
    sdk = _match('android_sdk', get('android_sdk'), SDK, 'the Android API level')
    if not SDK_LOW <= int(sdk) <= SDK_HIGH:
        raise ReportError(f'android_sdk must be {SDK_LOW} to {SDK_HIGH}.', 'report_invalid')
    if get('screen_captured') not in FLAG or get('log_cut') not in FLAG:
        raise ReportError('screen_captured and log_cut must be 1 or 0.', 'report_invalid')
    captured = get('screen_captured') == '1'
    note, shot = get('screen_note'), get('screenshot')
    if captured and (shot is None or note is not None):
        raise ReportError('A captured screen comes with its picture and no screen_note.', 'report_invalid')
    if not captured and (shot is not None or note not in SCREEN_NOTES):
        raise ReportError('A screen not captured has no picture and says why (screen_note).', 'report_invalid')
    if shot is not None:
        if len(shot) > (SCREEN_MAX + 2) // 3 * 4:
            raise ReportError('The screen picture may be at most 1.5 MB.', 'report_too_large')
        try:
            raw = base64.b64decode(shot, validate=True)
        except (binascii.Error, ValueError):
            raise ReportError('screenshot must be base64 without line breaks.', 'report_invalid') from None
        if not raw.startswith(JPEG):
            raise ReportError('screenshot must be a JPEG picture.', 'screen_invalid')
    log = get('log')
    if len(log.encode('utf-8', errors='surrogatepass')) > LOG_MAX:
        raise ReportError('The log may be at most 2 MB.', 'report_too_large')
    exits = _exits(get('exits'))
    record = {
        'report_id': report_id, 'kind': get('kind'),
        'occurred_at': parse_time('occurred_at', get('occurred_at'), now),
        'taken_at': parse_time('taken_at', get('taken_at'), now),
        'app_version': _match('app_version', get('app_version'), APP_VERSION, '1 to 40 of letters, digits and . + _ -'),
        'app_build': _match('app_build', get('app_build'), BUILD, '1 to 10 digits'),
        'android_sdk': sdk,
        'device': _match('device', get('device'), DEVICE, 'the maker and model only') or '',
        'screen': _match('screen', get('screen'), SCREEN, "the screen's code name") or '',
        'screen_captured': get('screen_captured'), 'screen_note': note or '',
        'process_started_ms': _match('process_started_ms', get('process_started_ms'), MILLIS, 'digits') or '',
        'log_cut': get('log_cut'),
    }
    return record, log, exits, shot


# ---------- the log: a second redaction on the server ----------
# The phone removes tokens, cookies, passwords and invitation links before it sends. The server does it once more, so
# a slip on the phone does not keep a secret on the server. Each replacement says what was removed.
REMOVED = '[removed]'
REDACTIONS = (
    # a signed token (JWT): three dot-separated base64url parts, the first a JSON header
    (re.compile(r'eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}'), REMOVED),
    (re.compile(r'(?i)\b(bearer|basic|token)\s+[A-Za-z0-9._~+/=:-]{8,}'), r'\1 ' + REMOVED),
    # a whole header line whose value is a credential
    (re.compile(r'(?im)\b(authorization|proxy-authorization|cookie|set-cookie|x-unformat-send-token|x-frappe-csrf-token)'
                r'(\s*[:=]\s*)[^\r\n]+'), r'\1\2' + REMOVED),
    # name=value or "name": "value" for the names a secret goes by
    (re.compile(r'(?i)\b(sid|access_token|refresh_token|id_token|token|password|passwd|pwd|secret|client_secret|'
                r'api_key|api_secret|otp|pin|invitation|itoken)\b(["\']?\s*[:=]\s*["\']?)[^\s&"\',;}]+'),
     r'\1\2' + REMOVED),
    # an OAuth code in an address
    (re.compile(r'([?&]code=)[^\s&"\']+'), r'\1' + REMOVED),
    # the phone sign-up's invitation link, and any other enrolment or invitation address
    (re.compile(r'(?i)\S*(?:erp-mobile-invite|/if/flow/[^\s/]*enrol|invitation)\S*'), REMOVED + ' link'),
)


def redact(text):
    """The text with every credential the server recognises replaced, and how many were replaced."""
    count = 0
    for pattern, replacement in REDACTIONS:
        text, made = pattern.subn(replacement, text)
        count += made
    return text, count


def redact_exits(exits):
    """The exit records with their descriptions redacted too; and how many were replaced."""
    count, out = 0, []
    for entry in exits:
        if entry.get('description'):
            text, made = redact(entry['description'])
            entry, count = dict(entry, description=text), count + made
        out.append(entry)
    return out, count


def content_hash(fields):
    """The fingerprint of what the phone sent: a resend of the same report is answered once; the same report ID with
    other content is refused (P157)."""
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode('utf-8', errors='surrogatepass')).hexdigest()


# ---------- what is kept ----------
NAME = re.compile(r'tr-[0-9a-f]{32}')


def name_for(secret, user, report_id):
    """The report's folder name from the person and the report ID, keyed by the site's secret: a resend lands on the
    same name, and the name tells nothing about who sent it."""
    site_key = secret.encode() if isinstance(secret, str) else secret
    # a key of its own, derived from the site key with a fixed label, so the raw encryption key is never used here
    key = hmac.new(site_key, b'phone-report-folder-name-v1', hashlib.sha256).digest()
    return 'tr-' + hmac.new(key, f'{user}\n{report_id}'.encode(), hashlib.sha256).hexdigest()[:32]


def newest_first_key(record):
    return (record.get('received_ns') or 0, record.get('received_at') or '', record.get('name') or '')


def over_kept(reports, keep):
    """The names of one phone's reports to drop so that only the newest `keep` (at most the ceiling) stay, of the kind
    `error` (P388) and of all the other kinds together, each for itself."""
    ordered = sorted(reports, key=newest_first_key, reverse=True)
    groups = [[r for r in ordered if (r.get('kind') == ERROR) == own] for own in (False, True)]
    return [r['name'] for group in groups for r in group[min(keep, KEPT_CEILING):]]


def expired(received_at, now):
    """Whether a report received at `received_at` (ISO, UTC) is older than 14 days; an unreadable time counts as
    expired."""
    try:
        moment = datetime.fromisoformat(str(received_at).replace('Z', '+00:00'))
    except ValueError:
        return True
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment < now - timedelta(days=KEEP_DAYS)


SUMMARY = ('name', 'user', 'received_at', 'report_id', 'kind', 'occurred_at', 'taken_at', 'app_version', 'app_build',
           'android_sdk', 'device', 'screen', 'screen_captured', 'screen_note', 'log_cut', 'log_bytes', 'redacted',
           'screen_kept')


def summary(record):
    """What the reader's list shows of one report: metadata only, no log text, no picture."""
    return {k: record.get(k) for k in SUMMARY}
