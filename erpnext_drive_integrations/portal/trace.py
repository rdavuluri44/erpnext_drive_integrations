"""The admin's trace of the phone app's requests (TR-1; owner, question 22 on #225, "both").

One row per request of our phone app: when, whose, which device kind, the call's name, the outcome code, the HTTP
status, the request ID, the app version and the server's own time (`server_ms`, P336). Nothing else: no values sent or answered, no place, no token. The request
log (`custom_hr/request_log.py`, App Request) keeps only the writes that succeeded, with their whole answer, so it
cannot say what a refused or a read call got; this small log can.

A request counts as the app's when it carries our native app's checked token (portal/mobile.validate), is a
renewal of one (mobile.guard_refresh) or is signed in and sends `X-App-Version` (the app sends it with every call; the
Desk and the web pages send none). The gateway's own check (`mobile.check_access`, before every app request) is kept
only when it refused. Written after the request (after_request), in its own small transaction; a failure to write is
logged and never changes the answer. The request's transaction is rolled back first, so the
commit keeps the trace row only (a GET's or a refused call's partial writes are never committed by it).

Kept `trace_keep_days` (Native Sign-in Settings, default 14, 1 to 30) and swept daily. Read by the admin on the
phone (`custom_hr.api.admin_request_trace`) and by a System Manager in the Desk (report "App Request Trace").

`server_ms` is Frappe's own work on the request, on the steady clock from `before_request` below to the row; not the
gateway in front of it nor a wait for a free worker. It is looked up by request ID, hence the index on `request_id`. The
admin's page does not show it.
"""
import json
import re
import time
from urllib.parse import unquote

import frappe

LOG = 'App Request Trace'
KEEP_DEFAULT, KEEP_MIN, KEEP_MAX = 14, 1, 30
LIMIT_DEFAULT, LIMIT_MAX = 50, 200
CODE = re.compile(r'[a-z][a-z0-9_]{0,39}')
GATE = 'erpnext_drive_integrations.portal.mobile.check_access'
RESOURCE = re.compile(r'/api/(?:v[12]/)?(?:resource|document)/([^/]+)')
AGE_CODES = ('under_18', 'birth_date_missing')  # P421: nothing about such a refusal is stored, so the row says http_417
FIELDS = ['creation', 'user', 'device', 'method', 'code', 'http_status', 'request_id', 'app_version']


def checked_keep(value):
    from erpnext_drive_integrations.portal import mobile
    return mobile._whole(value, KEEP_MIN, KEEP_MAX, 'The keep time of the app request trace', 'days')


def keep_days():
    from erpnext_drive_integrations.portal import mobile
    return mobile._setting('trace_keep_days', KEEP_DEFAULT, checked_keep)


def call_name(path):
    """The call's name: the whitelisted method, or `resource:<record type>` (never a record's name), else None."""
    from erpnext_drive_integrations.portal import mobile
    method = mobile.method_path(path)
    if method:
        return method[:140]
    match = RESOURCE.match(str(path or ''))
    return ('resource:' + unquote(match.group(1)))[:140] if match else None


def outcome(response, status):
    """A short code, never a value: the refusal's `code`, else the answer's own `code`, else an OAuth `error`, else
    `ok` (below 400) or `http_<status>`."""
    local = getattr(frappe.local, 'response', None)
    local = local if isinstance(local, dict) else {}
    message = local.get('message')
    for value in (local.get('code'), message.get('code') if isinstance(message, dict) else None, local.get('error')):
        if isinstance(value, str) and CODE.fullmatch(value):
            if value in AGE_CODES and status >= 400:
                break
            return value
    return 'ok' if status < 400 else f'http_{status}'


def request_id():
    """The request's ID as the app sent it (header, argument or in `payload`), when it has the request log's form."""
    from erpnext_drive_integrations.custom_hr import request_log
    form = frappe.form_dict or {}
    payload = form.get('payload')
    if isinstance(payload, str) and len(payload) < 100000:
        try:
            payload = json.loads(payload)
        except ValueError:
            payload = None
    payload = payload if isinstance(payload, dict) else {}
    for value in (frappe.get_request_header(request_log.HEADER), form.get('request_id'), form.get('capture_id'),
                  form.get('attempt_id'), payload.get('request_id'), payload.get('capture_id')):
        if isinstance(value, str) and request_log.KEY.fullmatch(value):
            return value
    return None


def who():
    """(user, device) when this request is the phone app's, else None."""
    from erpnext_drive_integrations.portal import mobile
    noted = getattr(frappe.local, 'cloud_trace', None)
    if noted:
        return noted['user'], noted['device']
    binding = mobile.token_binding_now()
    if binding is not None:
        return binding['user'], mobile.binding_device(binding)
    user = getattr(getattr(frappe, 'session', None), 'user', None)
    if user and user != 'Guest' and frappe.get_request_header('X-App-Version'):
        try:
            from erpnext_drive_integrations.custom_hr import presence
            return user, presence.request_device()
        except Exception:  # noqa: BLE001 - the device is a detail; the row is still kept
            return user, None
    return None


def before_request():
    """Note when the server took the request up (steady clock). One assignment: it cannot fail or wait."""
    frappe.local.cloud_request_started = time.monotonic()


def server_ms():
    """Whole milliseconds since `before_request`, or None when it did not run."""
    started = getattr(frappe.local, 'cloud_request_started', None)
    return None if started is None else max(0, round((time.monotonic() - started) * 1000))


def after_request(response=None, request=None):
    """Keep one row for an app request. Never raises."""
    try:
        path = getattr(request, 'path', None) or getattr(getattr(frappe, 'request', None), 'path', '')
        method = call_name(path)
        found = who() if method else None
        if not found:
            return
        status = int(getattr(response, 'status_code', 200) or 200)
        if method == GATE and status < 400:
            return
        from erpnext_drive_integrations.custom_hr import handshake
        # The renewal's own note (`refresh_ok`, `refresh_grace`) holds only when Frappe then gave the pair.
        noted = (getattr(frappe.local, 'cloud_trace', None) or {}).get('code') if status < 400 else None
        # The request's own writes are already committed (a successful POST) or must never be (a GET, a refusal):
        # rolled back here, so the commit below keeps this row only.
        took = server_ms()
        frappe.db.rollback()
        frappe.get_doc({'doctype': LOG, 'user': found[0], 'device': found[1], 'method': method,
                        'code': noted or outcome(response, status), 'http_status': status,
                        'request_id': request_id(), 'app_version': handshake.app_version(),
                        'server_ms': took}
                       ).insert(ignore_permissions=True)
        frappe.db.commit()
    except Exception:  # noqa: BLE001 - the trace never changes an answer
        frappe.logger().warning('app request trace not kept', exc_info=True)


def sweep():
    """Daily: rows older than the keep time go."""
    frappe.db.delete(LOG, {'creation': ['<', frappe.utils.add_days(frappe.utils.now_datetime(), -keep_days())]})


class Refused(ValueError):
    """A lookup that cannot be answered, with its code."""
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def checked_limit(value):
    if value in (None, '', 0):
        return LIMIT_DEFAULT
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = 0
    if isinstance(value, bool) or not 1 <= number <= LIMIT_MAX:
        raise Refused(f'Give a number of rows from 1 to {LIMIT_MAX}.', 'limit_invalid')
    return number


DEVICES = ('phone', 'tablet', 'qr', 'apple')


def lookup(user=None, phone=None, limit=None, device=None):
    """The newest rows for one person, newest first; with `phone` (a Field Face Phone) that phone's person's phone
    sign-ins (the rows do not tell one phone from another); with `device`, only that device kind. The person's own
    name with their role word, and nobody else's. The caller checks it is the admin.
    Refusals: `person_needed`, `not_found`, `phone_mismatch`, `device_invalid`, `limit_invalid`."""
    limit = checked_limit(limit)
    user, phone = str(user or '').strip() or None, str(phone or '').strip() or None
    device = str(device or '').strip() or None
    if device and (device not in DEVICES or phone and device != 'phone'):
        raise Refused('Choose phone, tablet, qr or apple.', 'device_invalid')
    if phone:
        owner = frappe.db.get_value('Field Face Phone', phone, 'user')
        if not owner:
            raise Refused('No such phone.', 'not_found')
        if user and user != owner:
            raise Refused('This phone belongs to someone else.', 'phone_mismatch')
        user, device = owner, 'phone'
    if not user:
        raise Refused('Choose a person or a phone.', 'person_needed')
    if not frappe.db.exists('User', user):
        raise Refused('No such person.', 'not_found')
    filters = {'user': user}
    if device:
        filters['device'] = device
    found = frappe.get_all(LOG, filters=filters, fields=FIELDS, order_by='creation desc', limit=limit)
    items = [{'at': str(row.get('creation')), 'device': row.get('device'), 'call': row.get('method'),
              'code': row.get('code'), 'http_status': row.get('http_status'), 'request_id': row.get('request_id'),
              'app_version': row.get('app_version')} for row in found]
    return {'person': person(user), 'phone': phone, 'device': device, 'items': items, 'count': len(items), 'limit': limit,
            'keep_days': keep_days()}


def person(user):
    """The chosen person's own name and role word (S4's service.role_word without a site: Admin or HR Head, else
    none; none for a disabled account)."""
    from erpnext_drive_integrations.custom_hr.service import role_word
    name = frappe.db.get_value('Employee', {'user_id': user}, 'employee_name') or user      # without a staff record the address (P198)
    return {'user': user, 'full_name': name, 'role_word': role_word(user)}


def heading(found):
    """The report's line above the rows."""
    who = found['person']
    name = who['full_name'] + (f" ({who['role_word']})" if who['role_word'] else '')
    return f"{name}: the newest {found['count']} app requests (kept {found['keep_days']} days)."
