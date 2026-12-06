"""The rules of the phone app's crash reports (P150; owner, 1 December 2026: crash reports, sent only to our own
server), without Frappe.

A crash report tells us that the app failed and where in its code, never who used it or what they were doing. So the
server takes a short, fixed list of fields and refuses any other (`crash_field_not_allowed`), and it keeps of the
stack trace only the lines that name code: the exception's class, the frames (`at package.Class.method(File.kt:12)`)
and native frames. Exception messages are dropped, because a message can carry a name, a number or an address.
The person who sent the report is not stored, not even as the record's owner (the record is written as
Administrator, its times rounded to the hour); they are only counted for the hourly limit, by a keyed one-way hash
(HMAC with the site's encryption key) that lives in the cache for an hour. Android's random install folders are
replaced by a placeholder, so a path does not tell one phone from another.

This module holds what can be decided without a site: the admin settings with their defaults and ranges (one place;
checked when **App Crash Settings** is saved), the check of a report, the cleaned stack, and the crash group (one
fingerprint per kind of failure, so a new kind raises one alert and repeats only count).
"""
import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone

DOCTYPE = 'App Crash Report'
SETTINGS_DOCTYPE = 'App Crash Settings'


class CrashError(Exception):
    """A refusal with a code the app can tell apart without reading the sentence."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


# ---------- the admin settings: defaults and ranges, in one place ----------
# How long a report is kept: a month is enough to see whether a fix worked; never under a week (a crash after a
# release must still be there when someone looks), never over half a year (nothing is kept longer than it is used).
RETENTION_DEFAULT, RETENTION_LOW, RETENTION_HIGH = 30, 7, 180
# The largest report, in kilobytes: a stack trace of a few hundred frames is under 32 KB.
SIZE_DEFAULT, SIZE_LOW, SIZE_HIGH = 64, 8, 256
# Reports one signed-in person may send in an hour: a phone that crashes in a loop must not fill the server.
PER_PERSON_DEFAULT, PER_PERSON_LOW, PER_PERSON_HIGH = 20, 1, 120
# Reports from all phones in an hour that raise the "crashes are rising" alert in the admin inbox.
RISING_DEFAULT, RISING_LOW, RISING_HIGH = 20, 5, 1000
# New kinds of crash that get an alert each in an hour; above it, one alert says how many more came, so a made-up
# flood cannot fill the admin inbox.
NEW_KINDS_DEFAULT, NEW_KINDS_LOW, NEW_KINDS_HIGH = 5, 1, 50

SETTINGS = (
    {'key': 'retention_days', 'label': 'Days a crash report is kept', 'default': RETENTION_DEFAULT,
     'low': RETENTION_LOW, 'high': RETENTION_HIGH},
    {'key': 'max_report_kb', 'label': 'Largest crash report (KB)', 'default': SIZE_DEFAULT,
     'low': SIZE_LOW, 'high': SIZE_HIGH},
    {'key': 'reports_per_person_hour', 'label': 'Crash reports one person may send in an hour',
     'default': PER_PERSON_DEFAULT, 'low': PER_PERSON_LOW, 'high': PER_PERSON_HIGH},
    {'key': 'rising_per_hour', 'label': 'Crash reports in an hour that raise the "rising" alert',
     'default': RISING_DEFAULT, 'low': RISING_LOW, 'high': RISING_HIGH},
    {'key': 'new_kind_alerts_per_hour', 'label': 'New kinds of crash with an alert each, in an hour',
     'default': NEW_KINDS_DEFAULT, 'low': NEW_KINDS_LOW, 'high': NEW_KINDS_HIGH},
)
SETTING = {s['key']: s for s in SETTINGS}


def checked_setting(key, value):
    """A whole number within the setting's range; empty means the default. Anything else is refused."""
    spec = SETTING[key]
    if value is None or (isinstance(value, str) and not value.strip()):
        return spec['default']
    wrong = ValueError(f"{spec['label']}: a whole number from {spec['low']} to {spec['high']}.")
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        raise wrong
    if isinstance(value, (int, float)):
        number = int(value)
    elif isinstance(value, str) and re.fullmatch(r'\d{1,6}', value.strip()):
        number = int(value.strip())
    else:
        raise wrong
    if not spec['low'] <= number <= spec['high']:
        raise wrong
    return number


def settings_from(values):
    """Every setting from a stored record (a dict or None), each within its range; a stored value out of range
    (for example set before a range was narrowed) falls back to the default instead of breaking the reports."""
    out = {}
    for key, spec in SETTING.items():
        try:
            out[key] = checked_setting(key, (values or {}).get(key))
        except ValueError:
            out[key] = spec['default']
    return out


# ---------- the report ----------
FIELDS = ('report_id', 'kind', 'app_version', 'app_build', 'android_sdk', 'device', 'occurred_at', 'screen', 'stack')
REQUIRED = ('report_id', 'app_version', 'android_sdk', 'occurred_at', 'stack')
KINDS = ('crash', 'anr', 'native')
REPORT_ID = re.compile(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}')
APP_VERSION = re.compile(r'[0-9A-Za-z.+_-]{1,40}')
SCREEN = re.compile(r'[A-Za-z0-9_.-]{1,60}')
DIGIT_RUN = re.compile(r'\d{3}')  # a number in a screen name could carry an ID
DEVICE = re.compile(r'[A-Za-z0-9 ._()+-]{1,60}')
SDK_LOW, SDK_HIGH = 21, 60
FUTURE = timedelta(minutes=10)  # a phone's clock may run a little ahead
MAX_LINES = 400
MAX_LINE = 300  # a kept line longer than this is cut
BUILD_HIGH = 2 ** 31  # Android's version code is a 32-bit signed number

_SEGMENT = r'-?[A-Za-z_$][\w$-]*'  # '-' for Kotlin's, Compose's and D8's generated names (lambda-1, -$$Nest$m)
_CLASS = _SEGMENT + r'(?:\.' + _SEGMENT + r')+'
FRAME = re.compile(r'\s*at\s+(' + _CLASS + r'(?:\.<init>|\.<clinit>)?)\((.*)\)\s*')
LOCATION = re.compile(r'[\w$-]+\.(?:kt|java|kts)(?::\d{1,6})?|SourceFile(?::\d{1,6})?|Native Method'
                      r'|Unknown Source(?::\d{1,6})?')
HEADER = re.compile(r'\s*(Caused by: |Suppressed: )?(' + _CLASS + r')(?::.*)?')
# Android's per-install random folders: /data/app/~~<random>==/<package>-<random>==/ (and the older <package>-1/).
INSTALL_FOLDER = re.compile(r'/data/app/~~[^/\s]+/')
PACKAGE_FOLDER = re.compile(r'(/data/app/(?:~~\*/)?[A-Za-z][\w.]*)-[^/\s]+/')
MORE = re.compile(r'\s*\.\.\. \d{1,6} more\s*')
NATIVE = re.compile(r'\s*#\d{1,3} pc [0-9a-fA-F]{1,16}\s+(/[\w./~=+-]{1,200})(?:\s+\(([\w:~.+-]{1,200})\+\d{1,8}\))?.*')


def _text(value):
    return value if isinstance(value, str) else None


def plain_path(path):
    """A native library's path without Android's random install folders."""
    return PACKAGE_FOLDER.sub(r'\1-*/', INSTALL_FOLDER.sub('/data/app/~~*/', path))


def clean_stack(stack):
    """The stack trace with only the lines that name code, and how many lines were dropped. An exception header (the
    class, its message cut) is taken only as the first line or after "Caused by:" or "Suppressed:", so a message over
    several lines cannot pass as a class name; any other line is dropped. A kept line is at most 300 characters."""
    kept, dropped, first = [], 0, True
    for line in stack.replace('\r\n', '\n').replace('\r', '\n').split('\n')[:MAX_LINES]:
        if not line.strip():
            continue
        was_first, first = first, False
        frame = FRAME.fullmatch(line)
        if frame:
            where = frame.group(2)
            where = where if LOCATION.fullmatch(where) else '?'
            kept.append(f'\tat {frame.group(1)}({where})'[:MAX_LINE])
            continue
        if MORE.fullmatch(line):
            kept.append('\t' + line.strip())
            continue
        native = NATIVE.fullmatch(line)
        if native:
            symbol = f' ({native.group(2)})' if native.group(2) else ''
            kept.append(f'{line.strip().split(" pc ")[0]} pc {plain_path(native.group(1))}{symbol}'[:MAX_LINE])
            continue
        header = HEADER.fullmatch(line)
        if header and (was_first or header.group(1)):
            kept.append(((header.group(1) or '') + header.group(2))[:MAX_LINE])
            continue
        dropped += 1
    return '\n'.join(kept), dropped


def exception_class(cleaned):
    """The first exception class named in the cleaned stack, or '' (a native crash may name none)."""
    for line in cleaned.split('\n'):
        if not line.startswith(('\t', '#')):
            return line.replace('Caused by: ', '').replace('Suppressed: ', '')[:140]
    return ''


def top_frame(cleaned):
    for line in cleaned.split('\n'):
        if line.startswith(('\tat ', '#')):
            return line.strip()[:200]
    return ''


def group_key(kind, cleaned):
    """One fingerprint per kind of failure: the kind, the exception class and the first six frames without their
    line numbers, so the same failure in the next build (where the lines move) stays in its group."""
    frames = [re.sub(r':\d+\)$', ')', line.strip()) for line in cleaned.split('\n')
              if line.startswith(('\tat ', '#'))][:6]
    text = '\n'.join([kind, exception_class(cleaned)] + frames)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def parse_time(value, now):
    """The hour of the crash in UTC, as `YYYY-MM-DDTHH:00:00Z`: an ISO 8601 time with a zone, not in the future
    (beyond the phone clock's slack) and not older than a year. Rounded down to the hour like every other time the
    record keeps, so the moment cannot be matched to a person's day."""
    text = _text(value)
    if not text or len(text) > 40:
        raise CrashError('occurred_at must be an ISO 8601 time with a zone, for example 2026-12-01T10:15:00Z.',
                         'crash_invalid')
    try:
        moment = datetime.fromisoformat(text.replace('Z', '+00:00').replace('z', '+00:00'))
    except ValueError:
        raise CrashError('occurred_at must be an ISO 8601 time with a zone, for example 2026-12-01T10:15:00Z.',
                         'crash_invalid') from None
    if moment.tzinfo is None:
        raise CrashError('occurred_at needs its time zone (Z for UTC).', 'crash_invalid')
    moment = moment.astimezone(timezone.utc)
    if moment > now + FUTURE or moment < now - timedelta(days=366):
        raise CrashError('occurred_at is not a time this report can have.', 'crash_invalid')
    return moment.strftime('%Y-%m-%dT%H:00:00Z')


STORED = ('report_id', 'kind', 'app_version', 'app_build', 'android_sdk', 'device', 'occurred_at', 'screen', 'stack')


def content_hash(record):
    """The fingerprint of the cleaned, stored report, never of what was cut from it, so nobody can test guesses of a
    cut message against it. A repeat of the same report is answered once; the same report ID with other content is
    refused (P157)."""
    kept = {key: record.get(key) for key in STORED}
    return hashlib.sha256(json.dumps(kept, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def check(report, max_kb, now):
    """The record to store from what the app sent, or a refusal (`CrashError`). `now` is an aware UTC time."""
    if isinstance(report, str):
        if len(report.encode()) > max_kb * 1024:
            raise CrashError(f'A crash report may be at most {max_kb} KB.', 'crash_too_large')
        try:
            report = json.loads(report)
        except ValueError:
            raise CrashError('The crash report must be a JSON object.', 'crash_invalid') from None
    if not isinstance(report, dict):
        raise CrashError('The crash report must be a JSON object.', 'crash_invalid')
    if len(json.dumps(report, ensure_ascii=False).encode()) > max_kb * 1024:
        raise CrashError(f'A crash report may be at most {max_kb} KB.', 'crash_too_large')
    extra = sorted(set(report) - set(FIELDS))
    if extra:
        raise CrashError('A crash report carries only ' + ', '.join(FIELDS) + '. Not allowed: ' + ', '.join(extra)
                         + '.', 'crash_field_not_allowed')
    for field in REQUIRED:
        if report.get(field) in (None, ''):
            raise CrashError(f'{field} is needed.', 'crash_invalid')
    report_id = _text(report['report_id'])
    if not report_id or not REPORT_ID.fullmatch(report_id):
        raise CrashError('report_id must be a UUID made by the app for this report.', 'crash_invalid')
    kind = report.get('kind') or 'crash'
    if kind not in KINDS:
        raise CrashError('kind must be crash, anr or native.', 'crash_invalid')
    version = _text(report['app_version'])
    if not version or not APP_VERSION.fullmatch(version):
        raise CrashError('app_version must be 1 to 40 of letters, digits and . + _ -.', 'crash_invalid')
    build = report.get('app_build')
    if build is not None and (isinstance(build, bool) or not isinstance(build, int) or not 0 < build < BUILD_HIGH):
        raise CrashError('app_build must be a whole number.', 'crash_invalid')
    sdk = report['android_sdk']
    if isinstance(sdk, bool) or not isinstance(sdk, int) or not SDK_LOW <= sdk <= SDK_HIGH:
        raise CrashError(f'android_sdk must be the Android API level, {SDK_LOW} to {SDK_HIGH}.', 'crash_invalid')
    device = report.get('device')
    if device not in (None, '') and (not isinstance(device, str) or not DEVICE.fullmatch(device)):
        raise CrashError('device must be the maker and model only, 1 to 60 of letters, digits, spaces and . _ ( ) + -.',
                         'crash_invalid')
    screen = report.get('screen')
    if screen not in (None, '') and (not isinstance(screen, str) or not SCREEN.fullmatch(screen)
                                     or DIGIT_RUN.search(screen)):
        raise CrashError("screen must be the screen's code name, 1 to 60 of letters, digits and . _ -, with no "
                         'number of three or more digits.', 'crash_invalid')
    stack = _text(report['stack'])
    if stack is None:
        raise CrashError('stack must be text.', 'crash_invalid')
    cleaned, dropped = clean_stack(stack)
    if not cleaned:
        raise CrashError('The stack names no code: nothing could be kept.', 'crash_invalid')
    record = {
        'report_id': report_id.lower(), 'kind': kind, 'app_version': version, 'app_build': build or 0,
        'android_sdk': sdk, 'device': device or '', 'occurred_at': parse_time(report['occurred_at'], now),
        'screen': screen or '', 'stack': cleaned, 'lines_removed': dropped,
        'exception_class': exception_class(cleaned), 'top_frame': top_frame(cleaned),
        'group_key': group_key(kind, cleaned),
    }
    record['content_hash'] = content_hash(record)
    return record


def person_key(user, hour, secret):
    """The cache key that counts one person's reports in one hour, without their name: an HMAC keyed with the site's
    encryption key, so it cannot be matched to a name by hashing every user's address."""
    digest = hmac.new(str(secret or '').encode(), f'{user}\0{hour}'.encode(), hashlib.sha256).hexdigest()
    return 'phone_app:crash:person:' + digest[:24]


def hour_key(what, hour):
    """The cache key of a count for the whole site in one hour (`all` reports, `kinds` of crash)."""
    return f'phone_app:crash:{what}:{hour}'


def alert_new_kinds(count, cap):
    """One alert instead of more than `cap` new kinds of crash in an hour."""
    return {'key': 'crashes.new_kinds', 'severity': 'warning', 'state': 'open',
            'title': 'Many new kinds of crash in the phone app',
            'detail': f'{count} new kinds of crash this hour; the first {cap} have an alert each.', 'host': '',
            'link': '/desk/app-crash-report?new_group=1'}


def alert_for_group(record):
    """The admin inbox alert for a new kind of crash. It names code and versions only, never a person."""
    detail = [f"{record['exception_class'] or 'A native crash'}", f"at {record['top_frame'] or 'an unknown place'}",
              f"App {record['app_version']}, Android API {record['android_sdk']}"]
    return {'key': f"crash.{record['group_key']}", 'severity': 'warning', 'state': 'open',
            'title': 'A new kind of crash in the phone app', 'detail': '\n'.join(detail), 'host': '',
            'link': f"/desk/app-crash-report?group_key={record['group_key']}"}


def alert_rising(count, threshold, open_it=True):
    return {'key': 'crashes.rising', 'severity': 'warning', 'state': 'open' if open_it else 'resolved',
            'title': 'Phone app crashes are rising',
            'detail': f'{count} crash reports in the last hour (the alert opens at {threshold}).', 'host': '',
            'link': '/desk/app-crash-report'}
