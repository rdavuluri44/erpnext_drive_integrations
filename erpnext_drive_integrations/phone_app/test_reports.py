"""Reports from phones, on the site (P331; owner and the MD, 21 December 2026). The rules are in
`test_report_rules.py`; this file takes a report, keeps it for the agents' reader account, lists and serves it, wakes a
phone to send one, and deletes old ones.

Who: the phone app's own people send (`phone_app.api.upload_test_report`, the same sign-in and gateway path as
`report_crash`). Only one account reads: the one named in the server's private site config `phone_report_reader`
(none named: nobody reads). It holds the role `Phone Report Reader` and nothing else, is a Website User (no desk), is
not Administrator, and signs in only with its API key (`Authorization: token ...`): no cookie session, no
impersonation. Its calls (`reports`, `report_log`, `report_screen`, `send_now`) answer only at their own
`/api/method/<dotted path>` (never through Frappe's `cmd` form), only to an address inside the
site config's `phone_report_reader_networks` (none listed: none answers), and never to a request that carries the
public sign-in service's `X-authentik-*` headers. Only an owner (`custom_hr_owners`) may give or take the role or
change the keys of an account that holds it (`guard_reader_account`); every such change is told to the owners. No
admin, System Manager or desk screen reads a report. Every call of the reader (a list, a log, a screen) is written to
the read log (`read_log`: a bench command, or `test_report_reads.report_reads` for a System Manager): a separate
append-only file, kept one year, with no report content.

Where a report lives: a folder of its own under the site's `private/test-phone-report/` (`tr-<32 hex>`, mode 0700,
files 0600). That folder is outside `/files/` and `/private/files/`, no route serves it, it is no Frappe File and no
doctype (so no desk list, form or permission can open it), and `bench backup --with-files` does not take it. It holds
`report.json` (metadata only), `log.enc` (the redacted log and exit records) and `screen.enc` (the JPEG), each part
encrypted with the site's key (Frappe's `encrypt`): a copied disk or folder alone shows nothing; a copy that also
holds the site config does.

Deletion: after 14 days. The daily job does it, and so does every upload and every reader call, so nothing older
than 14 days is kept or served even when the scheduler stops. While `phone_report_screens` is `no` (the owner's
setting), no screen is stored or served and the stored ones are deleted at the next of those.

Speed records (P336): an upload of kind `speed` is one phone's day of call times, sizes and code words, never a log or a
screen (`speed_rules.py`). It has its own daily limit, its own room (`speed/` inside the folder above, `sp-<32 hex>`) and
its own size cap, so it never pushes a report out; it is encrypted, deleted after 14 days, read (`speed_batches`) and
logged as the reports are. While the owner has `speed_record` off, for all or for that person, none is taken.

Not in the app contract except the upload (`phone_app/api.py`): only the agents call the rest.
"""
import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import time
from datetime import datetime, timedelta, timezone

import frappe
from frappe.rate_limiter import rate_limit

from erpnext_drive_integrations.custom_hr.domain import at_own_path
from erpnext_drive_integrations.phone_app import crash, speed_rules
from erpnext_drive_integrations.phone_app import test_report_rules as rules

FOLDER = ('private', 'test-phone-report')
META_FILE = 'report.json'
LOG_FILE = 'log.enc'
SCREEN_FILE = 'screen.enc'
SPEED = 'speed'  # the speed batches' own room inside FOLDER, never counted or listed with the reports
SPEED_FILE = 'rows.enc'
SPEED_NAME = re.compile(r'sp-[0-9a-f]{32}')
READS = ('private', 'test-phone-report-reads.log')  # outside every report folder; append-only
READS_KEEP_DAYS = 365
READER_KEY = 'phone_report_reader'  # site config: the one reader account
NETWORKS_KEY = 'phone_report_reader_networks'  # site config: the private address ranges the reader calls answer to
TOKEN = re.compile(r'(?i)token\s+([^:\s]+):(\S+)')
METHOD_PATH = re.compile(r'/api/(?:v[12]/)?method/([^/]+)')
UPLOAD_MODULE, UPLOAD_CALL = 'erpnext_drive_integrations.phone_app.api', 'upload_test_report'
UPLOAD = f'{UPLOAD_MODULE}.{UPLOAD_CALL}'
MODULE = 'erpnext_drive_integrations.phone_app.test_reports'
UNFINISHED = '.tmp-'
READER_ROLE = 'Phone Report Reader'
AUTOMATIC_ROLES = {'All', 'Guest'}
PATHS = ('erpnext_drive_integrations.phone_app.test_reports.', 'erpnext_drive_integrations.phone_app.api.upload_test_report',
         'erpnext_drive_integrations.phone_app.test_report_reads.')
SETTING_KEYS = ('test_reports_per_hour', 'test_reports_per_day', 'test_reports_kept_per_phone', 'test_report_store_mb',
                'phone_report_screens')
HOUR, DAY = 3700, 25 * 3600  # a count outlives its hour (day) a little


# ---------- who ----------

def _header(name):
    read = getattr(frappe, 'get_request_header', None)
    try:
        return read(name) if read else None
    except RuntimeError:  # no request at all (a job, `bench execute`)
        return None


def _address():
    """The caller's address as Frappe saw it, or None."""
    try:
        address = ipaddress.ip_address(str(getattr(frappe.local, 'request_ip', '') or '').strip())
    except ValueError:
        return None
    return address.ipv4_mapped or address if isinstance(address, ipaddress.IPv6Address) else address


def from_private_network():
    """The caller's address lies inside a range of `phone_report_reader_networks`; none listed: never."""
    address, ranges = _address(), frappe.conf.get(NETWORKS_KEY)
    if not address or not isinstance(ranges, (list, tuple)):
        return False
    for entry in ranges:
        try:
            if address in ipaddress.ip_network(str(entry), strict=False):
                return True
        except ValueError:
            continue
    return False


def _public_sign_in_headers():
    headers = getattr(getattr(frappe, 'request', None), 'headers', None) or {}
    return any(str(key).lower().startswith('x-authentik-') for key in headers.keys())


def _sid_sent():
    """A session ID sent anywhere Frappe reads one: a cookie, the form, the query string or a JSON body."""
    request = getattr(frappe, 'request', None)
    cookies = getattr(request, 'cookies', None) or {}
    if cookies.get('sid') not in (None, '', 'Guest'):
        return True
    places = [getattr(frappe, 'form_dict', None), getattr(request, 'args', None), getattr(request, 'form', None)]
    try:
        places.append(request.get_json(silent=True) if request is not None and hasattr(request, 'get_json') else None)
    except Exception:  # noqa: BLE001 - an unreadable body carries no sid we could see
        pass
    return any(hasattr(place, 'keys') and 'sid' in place for place in places)


def _token_sign_in(user):
    """Signed in by the account's own API key and secret in this request, checked here (Frappe skips the secret when a
    session already exists): no session ID sent anywhere, no impersonation."""
    from frappe.utils.password import check_api_secret
    match = TOKEN.fullmatch(str(_header('Authorization') or '').strip())
    if not match:
        return False
    key, secret = match.group(1), match.group(2)
    stored_key = frappe.db.get_value('User', user, 'api_key') or ''
    # Frappe keeps a hash of a user's secret, never the secret: only its own check can compare.
    if not stored_key or not hmac.compare_digest(key.encode(), stored_key.encode()) or not check_api_secret(user, secret):
        return False
    if _sid_sent():
        return False
    return not (getattr(frappe.session, 'data', None) or {}).get('impersonated_by')


def refuse_reader_session(login_manager=None):
    """on_login and on_session_creation (registered always): the configured reader account never gets an interactive
    session; it signs in only by its API key, or is used with bench."""
    reader = frappe.conf.get(READER_KEY)
    user = getattr(login_manager, 'user', None) or frappe.session.user
    if isinstance(reader, str) and reader and user == reader:
        crash.refuse('This account signs in only with its API key.', 'not_allowed', frappe.AuthenticationError)


def _own_path(call, module=MODULE):
    """The request's path is exactly this call's own `/api/method/<dotted path>`. Frappe also runs a method named in
    the form's `cmd` under any other path (`POST /api/method/frappe.ping` with `cmd=...test_reports.reports`), and
    the gateway sees only the path (its deny router, the upload's body cap), so every other form is refused here."""
    return at_own_path(getattr(frappe, 'request', None), f'{module}.{call}')


def require_reader(call):
    """The one reader account named in the site config, holding `Phone Report Reader` and no other role, a Website
    User, signed in by its API key, calling `call` at its own path from a listed private address without the public
    sign-in service's headers. Anything else, or nothing configured: refused (`not_allowed`)."""
    user = crash.require_user()
    reader = frappe.conf.get(READER_KEY)
    roles = set(frappe.get_roles(user))
    if (not isinstance(reader, str) or not reader or user != reader or user == 'Administrator'
            or READER_ROLE not in roles or roles - AUTOMATIC_ROLES - {READER_ROLE}
            or frappe.db.get_value('User', user, 'user_type') != 'Website User'
            or not _own_path(call) or not from_private_network() or _public_sign_in_headers()
            or not _token_sign_in(user)):
        crash.refuse('Only the report reader account can do this.', 'not_allowed', frappe.PermissionError)
    return user


def guard_reader_account(doc, method=None):
    """User validate (registered always): only an owner gives or takes `Phone Report Reader`, or changes the API key
    of an account that holds it (or is the configured reader); each such change is told to the owners. Frappe's setup
    wizard gives the first administrator of a site every role there is: this one is left out (`_leave_out`)."""
    _leave_out(doc)
    before = None if doc.is_new() else doc.get_doc_before_save()

    def holds(user_doc):
        return bool(user_doc) and READER_ROLE in {row.role for row in user_doc.get('roles') or []}

    had, has = holds(before), holds(doc)
    old_key = (before.get('api_key') if before else None) or None
    old_secret = (before.get('api_secret') if before else None) or None
    concerned = had or has or doc.name == frappe.conf.get(READER_KEY)
    keyed = concerned and ((doc.get('api_key') or None) != old_key
                           or bool(doc.get('api_secret')) and doc.get('api_secret') != old_secret)
    password = concerned and bool(doc.get('new_password'))
    if had == has and not keyed and not password:
        return
    _owner_only_change(doc.name, 'given' if has and not had else 'taken away' if had and not has
                       else 'its API key changed' if keyed else 'its password set')


def _leave_out(doc):
    """The first administrator the built-in account makes goes without the reader role, instead of being refused (P403).
    It only takes the role away, so whoever brought these conditions about again would gain nothing by it."""
    from erpnext_drive_integrations.custom_hr import administrators
    rows = doc.get('roles') or []
    if doc.is_new() and frappe.session.user == 'Administrator' and {READER_ROLE, administrators.ADMIN_ROLE} <= {r.role for r in rows} \
            and not administrators.holders():
        doc.set('roles', [r for r in rows if r.role != READER_ROLE])


def _owner_only_change(account, what):
    from erpnext_drive_integrations.custom_hr import access, app_settings
    if not access.is_owner():
        crash.refuse('Only the owner can give or take the report reader role or change its keys or password.',
                     'owner_only', frappe.PermissionError)
    app_settings.tell_owners('Report reader account changed',
                             f'The report reader account {account}: role {what}, by {frappe.session.user}.')


def guard_reader_role_row(doc, method=None):
    """Has Role before_insert and on_trash (registered always): a reader role row written or deleted on its own
    (not through the User document) is the owner's too, and the owners are told."""
    if doc.get('role') == READER_ROLE:
        _owner_only_change(doc.get('parent'), 'row added' if method == 'before_insert' else 'row deleted')



def check_upload_size():
    """before_request, on the upload's path only: no Content-Length, or one over the cap, is refused."""
    request = getattr(frappe, 'request', None)
    match = METHOD_PATH.fullmatch(str(getattr(request, 'path', '') or '').rstrip('/'))
    if not match or match.group(1) != UPLOAD:
        return
    size = getattr(request, 'content_length', None)
    if size is None:
        crash.refuse('A report must say its length.', 'length_required')
    if size > rules.BODY_MAX or _body_size(request) > rules.BODY_MAX:
        crash.refuse('A report may be at most 2.5 MB.', 'report_too_large')


def _body_size(request):
    """The stated length, or the kept body's bytes when they are more. The cap that always holds is Content-Length:
    the upload must send it and werkzeug reads no more than it says. The body's own bytes are an extra check only
    where werkzeug still holds them (a JSON body); once a form or multipart body is parsed, `get_data` answers b''.
    A stated length already over the cap is answered at once, so that body is not read again just to be refused."""
    stated = getattr(request, 'content_length', None) or 0
    read = getattr(request, 'get_data', None)
    if stated > rules.BODY_MAX or not read:
        return stated
    return max(stated, len(read(cache=True)))


def ensure_role():
    """The reader role exists (after every migrate). It gives nothing in the desk; the owner gives it to one account."""
    if not frappe.db.exists('Role', READER_ROLE):
        frappe.get_doc({'doctype': 'Role', 'role_name': READER_ROLE, 'desk_access': 0}).insert(ignore_permissions=True)


def settings():
    from erpnext_drive_integrations.custom_hr import app_settings
    found = app_settings.values()
    return {key: found[key] for key in SETTING_KEYS}


def after_request(response=None, request=None):
    """Every answer of these calls, a refusal too: never kept by a cache (no-store), never read as anything but its
    own type (nosniff)."""
    path = getattr(request, 'path', '') or ''
    if response is not None and path.startswith('/api/') and any(p in path for p in PATHS):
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


def count_phone(user, values, kind=None):
    """Every upload of this phone counts, a refused one too, so a phone that sends in a loop is stopped. Answered 429
    (`report_rate_limited`): the phone keeps the report and tries again at its next start. The kind `error` (P388) has
    the same limits in a count of its own."""
    now = datetime.now(timezone.utc)
    who = _person(user)
    count = 'phone_app:test_report' + (':error' if kind == rules.ERROR else '')
    hour = _bump(f'{count}:hour:{who}:{now:%Y-%m-%d %H}', HOUR)
    day = _bump(f'{count}:day:{who}:{now:%Y-%m-%d}', DAY)
    if hour > values['test_reports_per_hour'] or day > values['test_reports_per_day']:
        crash.refuse('This phone has sent its reports for now. The rest wait.', 'report_rate_limited',
                     frappe.RateLimitExceededError)


# ---------- the store ----------

def folder(speed=False):
    return frappe.get_site_path(*FOLDER, *([SPEED] if speed else []))


def report_path(name, *parts):
    """A report's or a speed batch's folder (or a file in it), for a name of our own form only."""
    speed = isinstance(name, str) and bool(SPEED_NAME.fullmatch(name))
    if not isinstance(name, str) or not (speed or rules.NAME.fullmatch(name)):
        return None
    return os.path.join(folder(speed), name, *parts)


def _write(path, raw, mode=os.O_EXCL):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | mode, 0o600)
    with os.fdopen(descriptor, 'ab' if mode == os.O_APPEND else 'wb') as out:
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


def all_records(speed=False):
    base, form = folder(speed), SPEED_NAME if speed else rules.NAME
    if not os.path.isdir(base):
        return []
    return [r for r in (read_record(n) for n in sorted(os.listdir(base)) if form.fullmatch(n)) if r]


def remove(name):
    path = report_path(name)
    if path and os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)


def store_bytes(speed=False):
    """The bytes of all reports, or of all speed batches: each has its own cap."""
    total = 0
    for root, folders, files in os.walk(folder(speed)):
        if not speed and root == folder() and SPEED in folders:
            folders.remove(SPEED)
        total += sum(os.path.getsize(os.path.join(root, f)) for f in files)
    return total


def sealed(record, log_blob, screenshot):
    """The bytes of one report's files as they are written: the log and the screen encrypted with the site's key, the
    metadata as JSON."""
    from frappe.utils.password import encrypt
    parts = {LOG_FILE: encrypt(log_blob).encode()}
    if screenshot:
        parts[SCREEN_FILE] = encrypt(screenshot).encode()
    parts[META_FILE] = json.dumps(record, sort_keys=True).encode('utf-8')
    return parts


def store(name, parts):
    """Write one report's files (`sealed`): into an unfinished folder first, then renamed into place, so a reader never
    sees half a report."""
    base = folder(bool(SPEED_NAME.fullmatch(name)))
    os.makedirs(base, mode=0o700, exist_ok=True)
    work = os.path.join(base, f'{UNFINISHED}{name}-{secrets.token_hex(4)}')
    os.mkdir(work, 0o700)
    try:
        for file_name, raw in parts.items():
            _write(os.path.join(work, file_name), raw)
        os.rename(work, os.path.join(base, name))
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise


def keep_newest(user, keep):
    for name in rules.over_kept([r for r in all_records() if r.get('user') == user], keep):
        remove(name)


def _bytes_of(name):
    """One stored report's bytes; 0 for one another request has removed meanwhile."""
    try:
        with os.scandir(report_path(name)) as entries:
            return sum(entry.stat().st_size for entry in entries)
    except FileNotFoundError:
        return 0


def make_room(needed):
    """P388: `needed` bytes for a report of another kind, from the stored ones of the kind `error`, the oldest first, so
    these never make it wait; none goes when all of them together are too little."""
    if needed <= 0:
        return
    sizes = [(r['name'], _bytes_of(r['name'])) for r in sorted(all_records(), key=rules.newest_first_key)
             if r.get('kind') == rules.ERROR]
    if needed > sum(size for _, size in sizes):
        return
    for name, size in sizes:
        if needed <= 0:
            return
        remove(name)
        needed -= size


def expire(values=None):
    """Reports and speed batches older than 14 days, unfinished writes older than an hour, and every stored screen while
    the screen part is off. Run by the daily job, every upload and every reader call. Answers how many went."""
    screens_on = (values or settings())['phone_report_screens'] == 'yes'
    return _expire(folder(), rules.NAME, screens_on) + _expire(folder(speed=True), SPEED_NAME, True)


def _expire(base, form, screens_on):
    if not os.path.isdir(base):
        return 0
    now = datetime.now(timezone.utc)
    removed = 0
    for name in os.listdir(base):
        path = os.path.join(base, name)
        if name.startswith(UNFINISHED):
            if os.path.getmtime(path) < time.time() - rules.UNFINISHED_HOURS * 3600:
                shutil.rmtree(path, ignore_errors=True)
                removed += 1
            continue
        if not form.fullmatch(name):
            continue
        record = read_record(name)
        if not record or rules.expired(record.get('received_at'), now):
            remove(name)
            removed += 1
        elif not screens_on and os.path.exists(os.path.join(path, SCREEN_FILE)):
            os.remove(os.path.join(path, SCREEN_FILE))
    return removed


def clean_up():
    """Daily, also while the feature is switched off (registered in the app's hooks.py): old reports, and read-log
    lines older than a year."""
    removed = expire()
    path = frappe.get_site_path(*READS)
    if os.path.isfile(path):
        limit = (datetime.now(timezone.utc) - timedelta(days=READS_KEEP_DAYS)).strftime('%Y-%m-%dT%H:%M:%SZ')
        with open(path, encoding='utf-8') as stored:
            kept = [line for line in stored if line.strip() and json.loads(line).get('at', '') >= limit]
        work = path + '.tmp'
        if os.path.exists(work):
            os.remove(work)
        _write(work, ''.join(kept).encode('utf-8'))
        os.replace(work, path)
    return removed


# ---------- the phone's upload ----------

def _repeat(name, digest):
    record = read_record(name)
    if not record:
        return None
    if record.get('content_hash') != digest:
        crash.refuse('This report ID was already used for another report.', 'request_id_mismatch')
    return {'ok': True, 'name': name, 'repeated': True, 'screen_kept': bool(record.get('screen_kept'))}


def _same_id(record):
    sent = _header('X-Request-ID')
    if sent and str(sent).strip().lower() != record['report_id']:
        crash.refuse('The request ID is not this report\'s ID.', 'request_id_mismatch')


def receive(fields):
    """One report from a signed-in phone (the fields in `test_report_rules.FIELDS`, every value text or null). Answers
    {ok, name, repeated, screen_kept}. Refused for good (417): report_invalid, report_field_not_allowed,
    report_too_large, screen_invalid, request_id_mismatch. Refused for now (429, the phone keeps it):
    report_rate_limited, report_store_full. Also not_signed_in (401), not_allowed (403; also at any path
    but its own `/api/method/...upload_test_report`) and not_available (403). Kind `speed`: `_receive_speed`."""
    crash.require_feature()
    user = crash.require_user()
    crash.require_app_user(user)
    if not _own_path(UPLOAD_CALL, UPLOAD_MODULE):  # the `cmd` form under another path passes the gateway's cap
        crash.refuse('A report is taken only at its own address.', 'not_allowed', frappe.PermissionError)
    if _body_size(getattr(frappe, 'request', None)) > rules.BODY_MAX:
        crash.refuse('A report may be at most 2.5 MB.', 'report_too_large')
    if (fields or {}).get('kind') == speed_rules.KIND:
        return _receive_speed(user, fields)
    values = settings()
    count_phone(user, values, (fields or {}).get('kind'))
    fields = {k: v for k, v in (fields or {}).items() if k != 'cmd'}
    now = datetime.now(timezone.utc)
    try:
        record, log, exits, screenshot = rules.check(fields, now)
    except rules.ReportError as error:
        crash.refuse(str(error), error.code)
    _same_id(record)
    expire(values)
    digest = rules.content_hash(fields)
    name = rules.name_for(crash.secret(), user, record['report_id'])
    repeated = _repeat(name, digest)
    if repeated:
        return repeated
    screens_on = values['phone_report_screens'] == 'yes'
    keep_screen = screenshot if screens_on else None
    log, redacted = rules.redact(log)
    exits, more = rules.redact_exits(exits)
    record.update(user=user, name=name, received_at=now.strftime('%Y-%m-%dT%H:%M:%SZ'), received_ns=time.time_ns(),
                  log_bytes=len(log.encode('utf-8', errors='surrogatepass')), redacted=redacted + more,
                  screen_kept=bool(keep_screen), content_hash=digest)
    if screenshot and not screens_on:
        record['screen_note'] = rules.SERVER_OFF
    parts = sealed(record, json.dumps({'log': log, 'exits': exits}), keep_screen)
    cap = min(values['test_report_store_mb'], rules.STORE_CEILING_MB) * 1024 * 1024
    size = sum(len(raw) for raw in parts.values())  # the bytes written, escaped and encrypted
    if record['kind'] != rules.ERROR:
        make_room(store_bytes() + size - cap)
    if store_bytes() + size > cap:
        crash.refuse('The report store is full for now. The report waits on the phone.', 'report_store_full',
                     frappe.RateLimitExceededError)
    try:
        store(name, parts)
    except OSError:
        # The same report at the same moment: the first one is kept, and this one is its repeat (or a mismatch).
        repeated = _repeat(name, digest)
        if repeated:
            return repeated
        raise
    keep_newest(user, values['test_reports_kept_per_phone'])
    return {'ok': True, 'name': name, 'repeated': False, 'screen_kept': bool(keep_screen)}


def _receive_speed(user, fields):
    """One day's speed records of a signed-in phone (`speed_rules.FIELDS`), with the server's own times put beside them.
    Answers and refusals as a report's; also speed_off (417: the owner has it off for all or for this person, the phone
    deletes it). At most `speed_rules.PER_DAY` a day (429), not counted with the reports."""
    from erpnext_drive_integrations.custom_hr import app_settings
    if app_settings.speed_record_for(app_settings.values(), user) != 'yes':
        crash.refuse('Speed records are switched off.', 'speed_off')
    now = datetime.now(timezone.utc)
    if _bump(f'phone_app:speed:day:{_person(user)}:{now:%Y-%m-%d}', DAY) > speed_rules.PER_DAY:
        crash.refuse('This account has sent its speed records for today. The rest wait.', 'report_rate_limited',
                     frappe.RateLimitExceededError)
    fields = {k: v for k, v in fields.items() if k != 'cmd'}
    try:
        record, rows = speed_rules.check(fields, now)
    except rules.ReportError as error:
        crash.refuse(str(error), error.code)
    _same_id(record)
    expire()
    digest = rules.content_hash(fields)
    name = 'sp-' + rules.name_for(crash.secret(), user, record['report_id'])[3:]
    repeated = _repeat(name, digest)
    if repeated:
        return repeated
    record.update(speed_rules.join(rows, _traces(user, rows), record['clock_offset_s']))
    record.update(user=user, name=name, received_at=now.strftime('%Y-%m-%dT%H:%M:%SZ'), received_ns=time.time_ns(),
                  screen_kept=False, content_hash=digest)
    parts = {SPEED_FILE: _packed(rows), META_FILE: json.dumps(record, sort_keys=True).encode('utf-8')}
    if store_bytes(speed=True) + sum(len(raw) for raw in parts.values()) > speed_rules.STORE_MB * 1024 * 1024:
        crash.refuse('The speed record store is full for now. The records wait on the phone.', 'report_store_full',
                     frappe.RateLimitExceededError)
    try:
        store(name, parts)
    except OSError:
        repeated = _repeat(name, digest)  # the same batch at the same moment, as for a report
        if repeated:
            return repeated
        raise
    return {'ok': True, 'name': name, 'repeated': False, 'screen_kept': False}


def _packed(rows):
    """The checked rows, built again from what passed the checks, zipped and encrypted with the site's key."""
    import base64
    import gzip

    from frappe.utils.password import encrypt
    return encrypt(base64.b64encode(gzip.compress(json.dumps(rows).encode('utf-8'))).decode()).encode()


def _traces(user, rows):
    """That person's own App Request Trace rows with the batch's request IDs, as `speed_rules.join` takes them."""
    from erpnext_drive_integrations.custom_hr import late_save
    from erpnext_drive_integrations.portal import trace
    zone = late_save._tzinfo(late_save._zone())  # `creation` is written in the site's time zone, without naming it
    ids, out = sorted({row['id'] for row in rows if 'id' in row}), []
    for start in range(0, len(ids), 1000):
        for found in frappe.get_all(trace.LOG, filters={'user': user, 'request_id': ['in', ids[start:start + 1000]]},
                                    fields=['request_id', 'method', 'creation', 'server_ms'], order_by='creation asc',
                                    limit_page_length=5000):
            at = found.get('creation')
            at = datetime.fromisoformat(at) if isinstance(at, str) else at
            out.append((found.get('request_id'), found.get('method'), int(at.replace(tzinfo=zone).timestamp() * 1000),
                        found.get('server_ms')))
    return out


# ---------- the reader's calls ----------

def _note_read(reader, name, part, sign_in):
    """One line of the read log: when, who, which report (or `-` for a list), which part, how signed in (`api_key`
    or `bench`), from where. No report content."""
    line = json.dumps({'at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'reader': reader,
                       'report': name, 'part': part, 'sign_in': sign_in,
                       'address': str(_address() or '') if sign_in == 'api_key' else ''}, sort_keys=True) + '\n'
    os.makedirs(os.path.dirname(frappe.get_site_path(*READS)), mode=0o700, exist_ok=True)
    _write(frappe.get_site_path(*READS), line.encode('utf-8'), os.O_APPEND)


def read_log():
    """Who read which report's which part, how and from where, and when, newest first: for the owner's admin, by
    `bench --site <site> execute erpnext_drive_integrations.phone_app.test_reports.read_log`, or on the desk by a
    System Manager through `test_report_reads.report_reads`. Kept one year."""
    path = frappe.get_site_path(*READS)
    if not os.path.isfile(path):
        return []
    with open(path, encoding='utf-8') as stored:
        lines = [json.loads(line) for line in stored if line.strip()]
    # Turned round first: `at` has whole seconds, and of the same second the later written is the newer.
    return sorted(reversed(lines), key=lambda e: e['at'], reverse=True)


def _found(name, form=rules.NAME):
    record = read_record(name) if isinstance(name, str) and form.fullmatch(name) else None
    if not record:
        crash.refuse('There is no such report (it may have been deleted).', 'not_found', frappe.DoesNotExistError)
    return record


# ---------- what the reader does, by its API key or on the server with bench ----------

def _list(reader, sign_in, user=None):
    expire()
    _note_read(reader, '-', 'list' if not user else 'list:' + str(user)[:140], sign_in)
    found = sorted((r for r in all_records() if not user or r.get('user') == user), key=rules.newest_first_key,
                   reverse=True)
    return {'reports': [rules.summary(r) for r in found]}


def _log(reader, sign_in, name):
    from frappe.utils.password import decrypt
    expire()
    record = _found(name)
    with open(report_path(name, LOG_FILE), encoding='utf-8') as stored:
        part = json.loads(decrypt(stored.read()))
    _note_read(reader, name, 'log', sign_in)
    return {'report': rules.summary(record), 'log': part['log'], 'exits': part['exits']}


def _screen(reader, sign_in, name):
    """The JPEG's bytes. Refused while the owner has the screen part off (`screens_off`)."""
    import base64

    from frappe.utils.password import decrypt
    values = settings()
    if values['phone_report_screens'] != 'yes':
        crash.refuse('Screens are no longer taken; only the log is kept.', 'screens_off', frappe.PermissionError)
    expire(values)
    _found(name)
    path = report_path(name, SCREEN_FILE)
    if not os.path.isfile(path):
        crash.refuse('This report has no screen picture.', 'not_found', frappe.DoesNotExistError)
    with open(path, encoding='utf-8') as stored:
        content = base64.b64decode(decrypt(stored.read()))
    _note_read(reader, name, 'screen', sign_in)
    return content


def _speed(reader, sign_in, user=None, name=None):
    """The batches' metadata, newest first; with `name`, that batch's rows too."""
    expire()
    if name:
        import base64
        import gzip

        from frappe.utils.password import decrypt
        record = _found(name, SPEED_NAME)
        with open(report_path(name, SPEED_FILE), encoding='utf-8') as stored:
            rows = json.loads(gzip.decompress(base64.b64decode(decrypt(stored.read()))))
        _note_read(reader, name, 'speed', sign_in)
        return {'batch': speed_rules.summary(record), 'rows': rows}
    _note_read(reader, '-', 'speed list' if not user else 'speed list:' + str(user)[:140], sign_in)
    found = sorted((r for r in all_records(speed=True) if not user or r.get('user') == user),
                   key=rules.newest_first_key, reverse=True)
    return {'batches': [speed_rules.summary(r) for r in found]}


def _ask(user):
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


# ---------- the reader's calls by its API key ----------

@frappe.whitelist(methods=['GET'])
def reports(user=None):
    """The kept reports, newest first, metadata only (no log, no picture); `user` narrows them to one person."""
    return _list(require_reader('reports'), 'api_key', user)


@frappe.whitelist(methods=['GET'])
def report_log(name=None):
    """One report's metadata, its redacted log as text and its exit records. The read is logged."""
    return _log(require_reader('report_log'), 'api_key', name)


@frappe.whitelist(methods=['GET'])
def report_screen(name=None):
    """One report's screen picture (image/jpeg), never stored by a cache, never sniffed. The read is logged."""
    content = _screen(require_reader('report_screen'), 'api_key', name)
    from werkzeug.wrappers import Response
    response = Response(content, status=200, mimetype='image/jpeg')
    response.headers['Content-Disposition'] = 'inline; filename="screen.jpg"'
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Pragma'] = 'no-cache'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@frappe.whitelist(methods=['GET'])
def speed_batches(user=None, name=None):
    """P336: the kept speed batches, newest first, metadata and counts only; `user` narrows them to one person; with
    `name` that one batch and its rows (times, sizes, counts and code words, the server's own time beside each call it
    has). Every call is logged."""
    return _speed(require_reader('speed_batches'), 'api_key', user, name)


@frappe.whitelist(methods=['POST'])
@rate_limit(limit=30, seconds=60 * 60, methods=['POST'], ip_based=False, user_based=True)
def send_now(user=None):
    """"Send a report now" to a person's phone: one data message of the kind `test_report` and nothing else, at normal
    priority (it shows nothing). The phone answers with one read-only report through `upload_test_report` (kind
    `request`). No other command exists. At most one a minute per phone (`too_soon`). Refusals: not_allowed,
    not_found (no such person), no_phone (no phone registered for alerts), push_off, too_soon."""
    require_reader('send_now')
    return _ask(user)


# ---------- the same on the server itself, with bench (no web request; not whitelisted) ----------
# Until the agents have a private-network way in, they read on the server:
#   bench --site <site> execute erpnext_drive_integrations.phone_app.test_reports.bench_reports [--kwargs ...]

def _bench_reader():
    """Who runs the bench command (the server's own account name); refused inside a web request."""
    if getattr(getattr(frappe, 'local', None), 'request', None) is not None:
        crash.refuse('This runs on the server only, with bench.', 'not_allowed', frappe.PermissionError)
    import getpass
    try:
        return 'bench:' + getpass.getuser()
    except Exception:  # noqa: BLE001 - no account name: still logged as bench
        return 'bench'


def bench_reports(user=None):
    return _list(_bench_reader(), 'bench', user)


def bench_report_log(name=None):
    return _log(_bench_reader(), 'bench', name)


def bench_report_screen(name=None):
    """The JPEG as base64, printed by bench to its output; no file is ever written."""
    import base64
    return {'name': name, 'jpeg_base64': base64.b64encode(_screen(_bench_reader(), 'bench', name)).decode()}


def bench_speed_batches(user=None, name=None):
    return _speed(_bench_reader(), 'bench', user, name)


def bench_send_now(user=None):
    reader = _bench_reader()
    answer = _ask(user)
    _note_read(reader, '-', 'ask:' + str(user)[:140], 'bench')
    return answer
