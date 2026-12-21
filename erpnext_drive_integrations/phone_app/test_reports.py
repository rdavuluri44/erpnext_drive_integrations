"""Test reports from test phones, on the site (P331; owner and the MD, 21 December 2026). The rules are in
`test_report_rules.py`; this file takes a report, keeps it for the admins, lists and streams it, wakes a phone to send
one, and cleans up.

Two locks before anything is read: the deployment tier `test` (`CLOUD_DEPLOYMENT_TIER`) **and** the site config
`cloud_test_copy` (`custom_hr.app_settings.test_tier`, the same pair as P38's restore,
`operations/bootstrap.restore_test_oauth_clients`). On any other site every call here answers `test_site_only` before
it looks at the caller or the request, so on production the calls exist but do nothing.

Where a report lives: a folder of its own under the site's `private/test-phone-report/` (`tr-<32 hex>`, mode 0700,
files 0600). That folder is outside `/files/` and `/private/files/`, no route serves it, it is no Frappe File (so no
File permission can open it) and `bench backup --with-files` does not take it; the only way in is the admin calls
below (System Manager or Administrator). It holds `report.json` (the description, who sent it, when, sizes),
`log.txt` (the redacted log) and `screen-<n>.<png|jpg|webp>`.

Not in the app contract (`custom_hr/contract.py`): only the app's debug build calls these, and only on the test site.
"""
import json
import os
import secrets
import shutil
import time
from datetime import datetime, timezone

import frappe
from frappe.rate_limiter import rate_limit

from erpnext_drive_integrations.phone_app import crash
from erpnext_drive_integrations.phone_app import test_report_rules as rules

FOLDER = ('private', 'test-phone-report')
META_FILE = 'report.json'
LOG_FILE = 'log.txt'
UNFINISHED = '.tmp-'
PATH_PART = 'erpnext_drive_integrations.phone_app.test_reports.'
SETTING_KEYS = ('test_report_keep_days', 'test_reports_kept_per_phone', 'test_report_log_kb',
                'test_report_screen_kb', 'test_report_screens_max', 'test_report_total_kb', 'test_reports_per_hour',
                'test_reports_per_day')
HOUR, DAY = 3700, 25 * 3600  # a count outlives its hour (day) a little


# ---------- the locks ----------

def test_site():
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.test_tier()


def require_test_site():
    if not test_site():
        crash.refuse('This works on the test site only.', 'test_site_only', frappe.PermissionError)


def is_admin(user):
    from erpnext_drive_integrations.custom_hr import access
    return access.is_manager(user)


def require_admin():
    require_test_site()
    user = crash.require_user()
    if not is_admin(user):
        crash.refuse('Only the admin can do this.', 'not_allowed', frappe.PermissionError)
    return user


def settings():
    from erpnext_drive_integrations.custom_hr import app_settings
    found = app_settings.values()
    return {key: found[key] for key in SETTING_KEYS}


def after_request(response=None, request=None):
    """Every answer of these calls, a refusal too: never kept by a cache or the phone's web view (no-store), never
    read as anything but its own type (nosniff)."""
    path = getattr(request, 'path', '') or ''
    if response is not None and path.startswith('/api/') and PATH_PART in path:
        response.headers['Cache-Control'] = 'no-store, private'
        response.headers['Pragma'] = 'no-cache'
        response.headers['X-Content-Type-Options'] = 'nosniff'


# ---------- counting ----------

def _person(user):
    import hashlib
    return hashlib.sha256(str(user).encode()).hexdigest()[:24]


def _bump(key, seconds):
    cache = frappe.cache
    name = cache.make_key(key) if hasattr(cache, 'make_key') else key
    pipe = cache.pipeline()
    pipe.incrby(name, 1)
    pipe.expire(name, seconds)
    return int(pipe.execute()[0])


def count_phone(user, values):
    """Every upload of this phone counts, a refused one too, so a phone that sends in a loop is stopped
    (`report_rate_limited`). The person is in the key only as a hash."""
    now = datetime.now(timezone.utc)
    who = _person(user)
    hour = _bump(f'phone_app:test_report:hour:{who}:{now:%Y-%m-%d %H}', HOUR)
    day = _bump(f'phone_app:test_report:day:{who}:{now:%Y-%m-%d}', DAY)
    if hour > values['test_reports_per_hour'] or day > values['test_reports_per_day']:
        crash.refuse('This phone has sent its test reports for now. The rest wait.', 'report_rate_limited')


# ---------- the store ----------

def folder():
    return frappe.get_site_path(*FOLDER)


def report_path(name, *parts):
    """A report's folder (or a file in it), for a name of our own form only."""
    if not isinstance(name, str) or not rules.NAME.fullmatch(name):
        return None
    return os.path.join(folder(), name, *parts)


def _write(path, raw):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'wb') as out:
        out.write(raw)


def read_record(name):
    path = report_path(name, META_FILE)
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding='utf-8') as stored:
            record = json.load(stored)
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def all_records():
    base = folder()
    if not os.path.isdir(base):
        return []
    found = []
    for name in sorted(os.listdir(base)):
        record = read_record(name) if rules.NAME.fullmatch(name) else None
        if record:
            found.append(record)
    return found


def remove(name):
    path = report_path(name)
    if path and os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)


def store(record, log, screens):
    """Write one report: into an unfinished folder first, then renamed into place, so a reader never sees half a
    report."""
    base = folder()
    os.makedirs(base, mode=0o700, exist_ok=True)
    name = 'tr-' + secrets.token_hex(16)
    work = os.path.join(base, UNFINISHED + name)
    os.mkdir(work, 0o700)
    try:
        _write(os.path.join(work, LOG_FILE), log.encode('utf-8'))
        kept = []
        for number, (ext, mime, raw) in enumerate(screens, 1):
            file = f'screen-{number}.{ext}'
            _write(os.path.join(work, file), raw)
            kept.append({'file': file, 'type': mime, 'bytes': len(raw)})
        record = dict(record, name=name, screens=kept)
        _write(os.path.join(work, META_FILE), json.dumps(record, sort_keys=True).encode('utf-8'))
        os.rename(work, os.path.join(base, name))
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return record


def keep_newest(user, keep):
    mine = [r for r in all_records() if r.get('user') == user]
    for name in rules.over_kept(mine, keep):
        remove(name)


# ---------- the phone's upload ----------

def _files():
    request = getattr(frappe, 'request', None)
    files = getattr(request, 'files', None)
    if files is None:
        return [], []
    return files.getlist('log'), files.getlist('screen')


def _read(storage, limit):
    """At most `limit` + 1 bytes of an uploaded part: enough to tell that it is too large without reading it all."""
    return storage.stream.read(limit + 1)


@frappe.whitelist(methods=['POST'])
def upload(meta=None):
    """One test report from a signed-in test phone: multipart/form-data with `meta` (a JSON object, the fields in
    `test_report_rules.FIELDS`), exactly one file part `log` (UTF-8 text) and zero or more file parts `screen` (PNG,
    JPEG or WebP). Answers {ok, name, repeated}. Refusals carry a `code`: test_site_only, not_signed_in, not_allowed,
    not_available, report_rate_limited, report_invalid, report_field_not_allowed, report_too_large, screen_invalid,
    request_id_mismatch."""
    require_test_site()
    crash.require_feature()
    user = crash.require_user()
    crash.require_app_user(user)
    values = settings()
    count_phone(user, values)
    now = datetime.now(timezone.utc)
    logs, screen_parts = _files()
    try:
        checked = rules.check_meta(meta, now)
        if len(logs) != 1:
            raise rules.ReportError('The report needs exactly one log.', 'report_invalid')
        if len(screen_parts) > min(values['test_report_screens_max'], rules.SCREENS_CEILING):
            raise rules.ReportError('Too many screen pictures.', 'report_too_large')
        log_raw = _read(logs[0], min(values['test_report_log_kb'], rules.LOG_CEILING_KB) * 1024)
        raws = [_read(part, min(values['test_report_screen_kb'], rules.SCREEN_CEILING_KB) * 1024)
                for part in screen_parts]
        rules.check_total(len(log_raw) + sum(len(r) for r in raws), values)
        log, redacted = rules.log_text(log_raw, values['test_report_log_kb'])
        screens, state = rules.check_screens(raws, checked['screen_state'], values)
    except rules.ReportError as error:
        crash.refuse(str(error), error.code)
    digest = rules.content_hash(checked, log_raw, raws)
    for record in all_records():
        if record.get('user') == user and record.get('report_id') == checked['report_id']:
            if record.get('content_hash') != digest:
                crash.refuse('This report ID was already used for another report.', 'request_id_mismatch')
            return {'ok': True, 'name': record['name'], 'repeated': True}
    record = dict(checked, user=user, screen_state=state, received_at=now.strftime('%Y-%m-%dT%H:%M:%SZ'),
                  received_ns=time.time_ns(), log_bytes=len(log.encode('utf-8')), redacted=redacted, content_hash=digest)
    record = store(record, log, screens)
    keep_newest(user, values['test_reports_kept_per_phone'])
    return {'ok': True, 'name': record['name'], 'repeated': False}


# ---------- the admin's calls ----------

@frappe.whitelist(methods=['GET'])
def reports(user=None):
    """The kept reports, newest first, without log text or pictures; `user` narrows them to one person's phone."""
    require_admin()
    found = sorted((r for r in all_records() if not user or r.get('user') == user), key=rules.newest_first_key,
                   reverse=True)
    return {'reports': [rules.summary(r) for r in found]}


@frappe.whitelist(methods=['GET'])
def report(name=None):
    """One report: its description, the redacted log as text, and the names of its pictures (`report_file`)."""
    require_admin()
    record = read_record(name)
    if not record:
        crash.refuse('There is no such report (it may have been deleted).', 'not_found', frappe.DoesNotExistError)
    with open(report_path(name, LOG_FILE), encoding='utf-8', errors='replace') as stored:
        log = stored.read()
    return {'report': {k: v for k, v in record.items() if k != 'content_hash'}, 'log': log}


@frappe.whitelist(methods=['GET'])
def report_file(name=None, file=None):
    """The log (`log.txt`) or one picture (`screen-<n>.<ext>`) of a report, streamed with its own type, never
    stored by a cache (no-store), never sniffed as another type (nosniff)."""
    require_admin()
    record = read_record(name)
    if not record or not isinstance(file, str) or not rules.FILE.fullmatch(file):
        crash.refuse('There is no such report or file.', 'not_found', frappe.DoesNotExistError)
    if file != LOG_FILE and file not in [s.get('file') for s in record.get('screens') or []]:
        crash.refuse('There is no such report or file.', 'not_found', frappe.DoesNotExistError)
    path = report_path(name, file)
    if not os.path.isfile(path):
        crash.refuse('There is no such report or file.', 'not_found', frappe.DoesNotExistError)
    with open(path, 'rb') as stored:
        content = stored.read()
    from werkzeug.wrappers import Response
    response = Response(content, status=200, mimetype=rules.MEDIA[file.rsplit('.', 1)[1]])
    response.headers['Content-Disposition'] = f'{"attachment" if file == LOG_FILE else "inline"}; filename="{file}"'
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Pragma'] = 'no-cache'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@frappe.whitelist(methods=['POST'])
@rate_limit(limit=30, seconds=60 * 60, methods=['POST'], ip_based=False, user_based=True)
def send_now(user=None):
    """"Send a report now" to a person's test phone: one data message of the kind `test_report` and nothing else, at
    normal priority (it shows nothing). The phone answers with one read-only snapshot through `upload` (reason
    `requested`). No other command exists. At most one a minute per phone (`too_soon`). Refusals: test_site_only,
    not_allowed, not_found (no such person), no_phone (no phone registered for alerts), push_off (phone alerts are
    not set up or switched off), too_soon."""
    require_admin()
    from erpnext_drive_integrations.mobile_push import rules as push_rules, sender
    if not isinstance(user, str) or not user or not frappe.db.exists('User', {'name': user, 'enabled': 1}):
        crash.refuse('There is no such person.', 'not_found', frappe.DoesNotExistError)
    if (frappe.conf.get('cloud_features') or {}).get('mobile_push') is False or not sender.configured():
        crash.refuse('Phone alerts are not set up on this site.', 'push_off')
    phones = frappe.db.count('Mobile Device', {'user': user, 'enabled': 1})
    if not phones:
        crash.refuse('This person has no phone registered.', 'no_phone')
    key = frappe.cache.make_key(f'phone_app:test_report:ask:{_person(user)}')
    if not frappe.cache.set(key, 1, ex=rules.ASK_GAP_SECONDS, nx=True):
        crash.refuse('A report was asked for less than a minute ago. Wait a minute.', 'too_soon')
    sender.send([user], push_rules.TEST_REPORT, include_actor=True)
    return {'ok': True, 'phones': phones}


# ---------- the clean-up ----------

def clean_up():
    """Daily, also while the feature is switched off (registered in the app's hooks.py): reports older than
    `test_report_keep_days` are deleted, and unfinished writes older than an hour. On a site that is not the marked
    test site every report is deleted: none should be there."""
    base = folder()
    if not os.path.isdir(base):
        return 0
    on_test = test_site()
    keep_days = settings()['test_report_keep_days'] if on_test else 0
    now = datetime.now(timezone.utc)
    removed = 0
    for name in os.listdir(base):
        path = os.path.join(base, name)
        if name.startswith(UNFINISHED):
            if not on_test or os.path.getmtime(path) < time.time() - rules.UNFINISHED_HOURS * 3600:
                shutil.rmtree(path, ignore_errors=True)
                removed += 1
            continue
        if not rules.NAME.fullmatch(name):
            continue
        record = read_record(name)
        if not on_test or not record or rules.expired(record.get('received_at'), now, keep_days):
            remove(name)
            removed += 1
    return removed
