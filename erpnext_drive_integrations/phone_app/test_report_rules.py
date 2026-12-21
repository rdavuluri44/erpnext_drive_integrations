"""Test reports from test phones, the rules without Frappe (P331; owner and the MD, 21 December 2026).

A test phone (the app's debug build, with its test-only collector) sends the developer's agent what a USB cable gave
before: our own app's log lines and pictures of our own app's screens, after an error or a crash, or when an admin
asks. Only a marked test site takes them (`test_reports.py`); a production site refuses every call before reading
anything.

This module holds what can be decided without a site: the report's small description (`meta`) and its checks, the
log's second redaction (the phone redacts first), the picture types, the caps, and which stored reports to drop.
The operational numbers are admin settings in **Phone App Settings** (`custom_hr/app_settings.py`, keys
`test_report_*`), with their defaults and ranges there; the hard ceilings below hold whatever a setting says.
"""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone


class ReportError(Exception):
    """A refusal with a code the app can tell apart without reading the sentence."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


# ---------- hard ceilings in code, whatever a setting says ----------
# The log: at most 2 MB, the figure agreed for the phone's collector (owner and the MD, 21 December 2026).
LOG_CEILING_KB = 2048
SCREEN_CEILING_KB = 4096
SCREENS_CEILING = 10
TOTAL_CEILING_KB = 16384
KEEP_CEILING_DAYS = 30
# "Send a report now": one wake-up per phone a minute at most, whoever asks, so repeated taps cannot keep a phone busy.
ASK_GAP_SECONDS = 60
# An unfinished write (a worker stopped half-way) older than this is removed by the clean-up.
UNFINISHED_HOURS = 1

# ---------- the report's description (`meta`) ----------
FIELDS = ('report_id', 'reason', 'app_version', 'app_build', 'android_sdk', 'device', 'screen', 'device_time',
          'screen_state')
REQUIRED = ('report_id', 'reason', 'app_version', 'device_time')
REASONS = ('error', 'crash', 'requested')
# What the picture part holds: `captured` (one or more pictures of our own screens), `not_captured` (the phone did
# not capture this screen, for example a screen that shows a face, a key or a password: the MD, 21 December 2026),
# `none` (no picture was taken). Without it: `captured` when pictures came, else `none`.
SCREEN_STATES = ('captured', 'not_captured', 'none')
REPORT_ID = re.compile(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}')
APP_VERSION = re.compile(r'[0-9A-Za-z.+_-]{1,40}')
SCREEN = re.compile(r'[A-Za-z0-9_.-]{1,60}')
DEVICE = re.compile(r'[A-Za-z0-9 ._()+-]{1,60}')
SDK_LOW, SDK_HIGH = 21, 60
BUILD_HIGH = 2 ** 31
META_MAX = 4096  # characters of `meta` read at most
FUTURE = timedelta(minutes=10)
PAST = timedelta(days=31)


def _text(value):
    return value if isinstance(value, str) else None


def parse_time(value, now):
    """The phone's time of the report, in UTC, as `YYYY-MM-DDTHH:MM:SSZ`: an ISO 8601 time with a zone, not in the
    future (beyond the phone clock's slack) and not older than a month."""
    text = _text(value)
    wrong = ReportError('device_time must be an ISO 8601 time with a zone, for example 2026-12-21T10:15:00Z.',
                        'report_invalid')
    if not text or len(text) > 40:
        raise wrong
    try:
        moment = datetime.fromisoformat(text.replace('Z', '+00:00').replace('z', '+00:00'))
    except ValueError:
        raise wrong from None
    if moment.tzinfo is None:
        raise wrong
    moment = moment.astimezone(timezone.utc)
    if moment > now + FUTURE or moment < now - PAST:
        raise ReportError('device_time is not a time this report can have.', 'report_invalid')
    return moment.strftime('%Y-%m-%dT%H:%M:%SZ')


def check_meta(meta, now):
    """The checked description from what the phone sent (a JSON object or its text), or a refusal (`ReportError`).
    `now` is an aware UTC time."""
    if isinstance(meta, str):
        if len(meta) > META_MAX:
            raise ReportError('meta is too long.', 'report_invalid')
        try:
            meta = json.loads(meta)
        except (ValueError, RecursionError):
            raise ReportError('meta must be a JSON object.', 'report_invalid') from None
    if not isinstance(meta, dict):
        raise ReportError('meta must be a JSON object.', 'report_invalid')
    extra = sorted(set(meta) - set(FIELDS))
    if extra:
        raise ReportError('meta carries only ' + ', '.join(FIELDS) + '. Not allowed: ' + ', '.join(map(str, extra))
                          + '.', 'report_field_not_allowed')
    for field in REQUIRED:
        if meta.get(field) in (None, ''):
            raise ReportError(f'{field} is needed.', 'report_invalid')
    report_id = _text(meta['report_id'])
    if not report_id or not REPORT_ID.fullmatch(report_id):
        raise ReportError('report_id must be a UUID made by the app for this report.', 'report_invalid')
    if meta['reason'] not in REASONS:
        raise ReportError('reason must be error, crash or requested.', 'report_invalid')
    version = _text(meta['app_version'])
    if not version or not APP_VERSION.fullmatch(version):
        raise ReportError('app_version must be 1 to 40 of letters, digits and . + _ -.', 'report_invalid')
    build = meta.get('app_build')
    if build is not None and (isinstance(build, bool) or not isinstance(build, int) or not 0 < build < BUILD_HIGH):
        raise ReportError('app_build must be a whole number.', 'report_invalid')
    sdk = meta.get('android_sdk')
    if sdk is not None and (isinstance(sdk, bool) or not isinstance(sdk, int) or not SDK_LOW <= sdk <= SDK_HIGH):
        raise ReportError(f'android_sdk must be the Android API level, {SDK_LOW} to {SDK_HIGH}.', 'report_invalid')
    device = meta.get('device')
    if device not in (None, '') and (not isinstance(device, str) or not DEVICE.fullmatch(device)):
        raise ReportError('device must be the maker and model only.', 'report_invalid')
    screen = meta.get('screen')
    if screen not in (None, '') and (not isinstance(screen, str) or not SCREEN.fullmatch(screen)):
        raise ReportError("screen must be the screen's code name, 1 to 60 of letters, digits and . _ -.",
                          'report_invalid')
    state = meta.get('screen_state')
    if state not in (None, '') and state not in SCREEN_STATES:
        raise ReportError('screen_state must be captured, not_captured or none.', 'report_invalid')
    return {'report_id': report_id.lower(), 'reason': meta['reason'], 'app_version': version,
            'app_build': build or 0, 'android_sdk': sdk or 0, 'device': device or '', 'screen': screen or '',
            'device_time': parse_time(meta['device_time'], now), 'screen_state': state or ''}


# ---------- the log: a second redaction on the server ----------
# The phone's collector removes tokens, cookies, passwords and invitation links before it sends. The server does it
# once more, so a slip on the phone does not keep a secret on the server. Each replacement says what was removed.
REMOVED = '[removed]'
REDACTIONS = (
    # a signed token (JWT): three dot-separated base64url parts, the first a JSON header
    (re.compile(r'eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}'), REMOVED),
    (re.compile(r'(?i)\b(bearer|basic|token)\s+[A-Za-z0-9._~+/=-]{8,}'), r'\1 ' + REMOVED),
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
    """The log with every credential the server recognises replaced, and how many were replaced."""
    count = 0
    for pattern, replacement in REDACTIONS:
        text, made = pattern.subn(replacement, text)
        count += made
    return text, count


def log_text(raw, max_kb):
    """The log as text (UTF-8; a byte that is not is shown as a replacement mark), redacted; or a refusal."""
    if raw is None:
        raise ReportError('The report needs its log.', 'report_invalid')
    if len(raw) > min(max_kb, LOG_CEILING_KB) * 1024:
        raise ReportError(f'The log may be at most {min(max_kb, LOG_CEILING_KB)} KB.', 'report_too_large')
    return redact(raw.decode('utf-8', errors='replace'))


# ---------- the pictures ----------
TYPES = ((b'\x89PNG\r\n\x1a\n', 'png', 'image/png'), (b'\xff\xd8\xff', 'jpg', 'image/jpeg'))


def image_type(raw):
    """('png' | 'jpg' | 'webp', its media type) from the picture's own first bytes, or None."""
    for magic, ext, mime in TYPES:
        if raw.startswith(magic):
            return ext, mime
    if len(raw) >= 12 and raw[:4] == b'RIFF' and raw[8:12] == b'WEBP':
        return 'webp', 'image/webp'
    return None


def check_screens(raws, state, limits):
    """The pictures as [(ext, mime, raw)], within the caps, or a refusal. `state` is the meta's `screen_state`;
    answers it as stored (`captured` / `none` when the phone left it out)."""
    most = min(limits['test_report_screens_max'], SCREENS_CEILING)
    if len(raws) > most:
        raise ReportError(f'A report may carry at most {most} screen pictures.', 'report_too_large')
    if raws and state in ('not_captured', 'none'):
        raise ReportError('screen_state says no picture, but pictures came.', 'report_invalid')
    per = min(limits['test_report_screen_kb'], SCREEN_CEILING_KB)
    out = []
    for raw in raws:
        if len(raw) > per * 1024:
            raise ReportError(f'A screen picture may be at most {per} KB.', 'report_too_large')
        found = image_type(raw)
        if not found:
            raise ReportError('A screen picture must be a PNG, JPEG or WebP image.', 'screen_invalid')
        out.append((found[0], found[1], raw))
    return out, state or ('captured' if raws else 'none')


def check_total(size, limits):
    most = min(limits['test_report_total_kb'], TOTAL_CEILING_KB)
    if size > most * 1024:
        raise ReportError(f'A report may be at most {most} KB in all.', 'report_too_large')


def content_hash(meta, log_raw, screens):
    """The fingerprint of what the phone sent: a resend of the same report is answered once; the same report ID with
    other content is refused (P157)."""
    digest = hashlib.sha256(json.dumps(meta, sort_keys=True).encode())
    digest.update(hashlib.sha256(log_raw or b'').digest())
    for raw in screens:
        digest.update(hashlib.sha256(raw).digest())
    return digest.hexdigest()


# ---------- what is kept ----------
NAME = re.compile(r'tr-[0-9a-f]{32}')
FILE = re.compile(r'(log\.txt|screen-\d{1,2}\.(?:png|jpg|webp))')
MEDIA = {'txt': 'text/plain; charset=utf-8', 'png': 'image/png', 'jpg': 'image/jpeg', 'webp': 'image/webp'}


def over_kept(reports, keep):
    """The names of one phone's reports to drop so that only the newest `keep` stay. `reports`: dicts with `name`,
    `received_ns` (the server's clock in nanoseconds, so two reports in one second keep their order) and
    `received_at` (an ISO text)."""
    ordered = sorted(reports, key=newest_first_key, reverse=True)
    return [r['name'] for r in ordered[keep:]]


def newest_first_key(record):
    return (record.get('received_ns') or 0, record.get('received_at') or '', record.get('name') or '')


def expired(received_at, now, keep_days):
    """Whether a report received at `received_at` (ISO, UTC) is older than `keep_days` (capped at the ceiling)."""
    try:
        moment = datetime.fromisoformat(str(received_at).replace('Z', '+00:00'))
    except ValueError:
        return True
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment < now - timedelta(days=min(keep_days, KEEP_CEILING_DAYS))


def summary(record):
    """What the admin's list shows of one report: no log text, no picture."""
    keys = ('name', 'user', 'received_at', 'reason', 'app_version', 'app_build', 'android_sdk', 'device', 'screen',
            'device_time', 'screen_state', 'log_bytes', 'redacted')
    out = {k: record.get(k) for k in keys}
    out['screens'] = [s['file'] for s in record.get('screens') or []]
    return out
