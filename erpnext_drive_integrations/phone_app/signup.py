"""Phone sign-up on the site (P82; owner, 26 November and 2 December 2026). The rules are in `signup_rules.py`, the
sign-in service's calls in `signup_authentik.py`; the phone app's calls are in `mobile_signup.py`.

The flow, in short:
1. The app asks (`request`, open to anyone, rate limited): mail address, mobile number, name, a face photo, the
   confirmation the person gave in the app, and the app's install ID. The person is looked up among active Employees
   and enabled users by mail or mobile. The answer is the same whether or not the person was found: a sign-up ID and a
   check code, after the same minimum time. Only for a person found is a "Phone Sign-up Request" made, with the
   photo; their project managers get it in the Inbox (the notification service, `decide`), and the person is told
   at their own mail address on record.
2. A project manager of the person's site meets the person, checks an identity document, sees that only the person's
   own fingerprints and face are on the phone, and types in the check code shown on the person's phone
   (`confirm_identity`). The account the invitation will be for is fixed then. The photo is deleted then, or when the
   request is refused or expires.
3. An admin (System Manager), not the person and not the project manager who confirmed (under any of their
   accounts), approves (`approve`). The sign-in service is checked and the person's keys are noted, but no
   invitation is made yet, so the ERP never holds a usable link.
4. The app polls `status` with its sign-up ID and install ID. The first `status` after the approval makes the
   single-use, expiring invitation of the sign-in service and hands its link in the same answer, once, to that install
   only; the ERP keeps only the invitation's name, to remove it. The app enrols its key. The ERP learns of the
   enrolment by reading the person's keys in the sign-in service (on the app's next `status` and every 5 minutes): a
   key of the app that was not there at the approval.
5. A person who had a key (a fingerprint added, a new phone, a lost key) re-keys instead (P172, owner, 2 December
   2026; it replaces "1 to 4 again"): `rekey_request`, then `rekey_cue` and `rekey_face`, the live face check the
   server issues and checks itself against the registered face, then the project manager's `confirm_rekey`, and the
   app's `status` makes the invitation as in 4, with a re-key mark. The full sign-up stays open to them too (it is
   the stricter way). The keys of the app the person had at the approval are the old keys: the enrolment flow removes
   them when the new key enrols, and the ERP removes any left over (a backstop).
"""
import base64
import hashlib
import io
import json
import os
import secrets
import time
import traceback
from datetime import datetime, timezone

import frappe
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

from erpnext_drive_integrations.phone_app import crash
from erpnext_drive_integrations.phone_app import signup_authentik as authentik
from erpnext_drive_integrations.phone_app import signup_rules as rules
from erpnext_drive_integrations.phone_app.signup_rules import SignupError

DOCTYPE = rules.DOCTYPE
CONFIG_KEY = 'cloud_signup_authentik'
ADMIN_ROLE = 'System Manager'
APPROVER_ROLE = 'Field Attendance Approver'   # the project manager (custom_hr.access.APPROVER)
HR_HEAD_ROLE = 'HR Manager'                   # the HR Head (custom_hr.access.HR_HEAD_ROLE)
CHECK_EVERY = 30                              # seconds between two looks at the sign-in service for one request
# Every accepted `request` takes at least this long, found or not, so the time it takes does not tell whether a person
# exists (a security floor, fixed in code; making a request takes well under it).
MIN_ANSWER_SECONDS = 1.5
ALERT_SOURCE = crash.SOURCE
SUMMARY = ('name', 'state', 'kind', 'employee', 'person_name', 'first_name', 'surname', 'email', 'mobile',
           'account', 'requested_at', 'expires_at', 'checker_role', 'identity_by', 'identity_at', 'id_document',
           'approved_by', 'approved_at', 'rekey_reason', 'face_passed_at', 'face_cue', 'face_score',
           'rekey_confirmed_by', 'rekey_confirmer_role', 'rekey_confirmed_at')


# ---------- small helpers ----------

def refuse(message, code, exc=None):
    crash.refuse(message, code, exc)


def refuse_error(error, exc=None):
    refuse(str(error), error.code, exc)


def quiet():
    """Forget what a caught refusal left behind (its sentence and its code), so a successful answer carries neither."""
    frappe.clear_messages()
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response.pop('code', None)


def log(title):
    """An error log without the call's local values (developer mode would capture them; a photo could be one)."""
    frappe.log_error(title=title, message=traceback.format_exc())


def _rate_error():
    return getattr(frappe, 'RateLimitExceededError', None) or frappe.ValidationError


def settings():
    values = {}
    if frappe.db.exists('DocType', rules.SETTINGS_DOCTYPE):
        for spec in rules.SETTINGS:
            values[spec['key']] = frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, spec['key'])
    return rules.settings_from(values)


def secret():
    return crash.secret()


def _cache_key(key):
    cache = frappe.cache
    return cache.make_key(key) if hasattr(cache, 'make_key') else key


def bump(key, seconds):
    """Add one to a count in the cache that lasts `seconds`; answers the new count (INCR and EXPIRE together)."""
    pipe = frappe.cache.pipeline()
    name = _cache_key(key)
    pipe.incrby(name, 1)
    pipe.expire(name, seconds + 60)
    return int(pipe.execute()[0])


def _bucket(seconds):
    return str(int(time.time()) // seconds)


def count(what, value, seconds, limit):
    """Count one call of this kind in the current hour or day; True while within the limit."""
    return bump(rules.count_key(secret(), what, value, _bucket(seconds)), seconds) <= limit


def limited(what, value, seconds, limit):
    if not count(what, value, seconds, limit):
        refuse('Too many requests. Try again later.', 'rate_limited', _rate_error())


def config():
    """The sign-in service as the site config names it (`cloud_signup_authentik`: url, token, the app's AAGUID and,
    optionally, the flow), filled from the private deployment profile. Missing or wrong: sign-up cannot be approved."""
    value = frappe.conf.get(CONFIG_KEY) or {}
    url = str(value.get('url') or '').rstrip('/') if isinstance(value, dict) else ''
    token = value.get('token') if isinstance(value, dict) else None
    app = rules.aaguid(value.get('erp_mobile_aaguid')) if isinstance(value, dict) else None
    if not url.startswith('https://') or not isinstance(token, str) or len(token) < 20 or not app:
        refuse('The sign-in service is not set up for phone sign-up. Tell the operator.',
               'signin_service_not_configured')
    return {'url': url, 'token': token, 'aaguid': app, 'flow': value.get('flow') or rules.ENROLMENT_FLOW}


def client(cfg):
    return authentik.Client(cfg['url'], cfg['token'])


def _alerts():
    return crash._alerts()


def alert(key, title, detail, resolved=False):
    alerts = _alerts()
    if not alerts:
        return
    try:
        alerts.upsert(ALERT_SOURCE, alerts.validate({
            'key': rules.alert_key(key), 'severity': 'warning', 'state': 'resolved' if resolved else 'open',
            'title': title, 'detail': detail, 'link': '/desk/phone-sign-up-request'}))
    except Exception:  # noqa: BLE001 - the inbox is the admin's; never fails the call
        quiet()
        log('Phone sign-up alert not raised')


def _notices():
    if (frappe.conf.get('cloud_features') or {}).get('notifications', True) is False:
        return None, None
    from erpnext_drive_integrations.notifications import rules as notice_rules
    from erpnext_drive_integrations.notifications import service as notices
    return notices, notice_rules


def tell(users, doc):
    """The people who decide next get the request in their Inbox (a decision waits: `decide`, reason `verify`)."""
    notices, notice_rules = _notices()
    if notices and users:
        notices.notify(users, notice_rules.DECIDE, DOCTYPE, doc.name, reason='verify', state=doc.state)


def settle(doc):
    """The request left the state its Inbox items were made for: close them."""
    notices, _ = _notices()
    if notices:
        notices.resolve(DOCTYPE, doc.name, doc.state if doc.state in rules.OPEN else None)


PERSON_MAIL = {
    'asked': ('ERP Mobile was asked for on your account',
              'Someone asked for ERP Mobile, the phone app, on your account. Your project manager checks your identity '
              'in person before anything is given. If this was not you, tell HR at once.'),
    'approved': ('A phone was approved for your account',
                 'A phone was approved for ERP Mobile on your account, after your project manager checked your '
                 'identity. If this was not you, tell HR and the admin at once.'),
    'rekey_asked': ('A new phone key was asked for on your account',
                    'Someone asked for a new ERP Mobile key on your account. It needs a live check of your face and '
                    'your project manager\'s confirmation. If this was not you, tell HR at once.'),
    'rekey_locked': ('The face check for a new phone key stopped for today',
                     'The face check for a new ERP Mobile key on your account failed more often today than allowed. '
                     'Your project manager and HR register your face again in person. If this was not you, tell HR at '
                     'once.'),
    'rekey_confirmed': ('A new phone key was confirmed for your account',
                        'A new ERP Mobile key was confirmed on your account after a live check of your face. If this '
                        'was not you, tell HR and the admin at once.'),
}


def tell_person(doc, what):
    """The person hears of a request and of an approval at their own mail address on record (never the address typed
    in the request), so someone asking in their name cannot go unnoticed. Queued; it never fails the call."""
    try:
        address = None
        user = erp_user(doc)
        if user:
            address = frappe.db.get_value('User', user, 'email')
        if not address and doc.get('employee'):
            row = frappe.db.get_value('Employee', doc.employee, ['company_email', 'personal_email'], as_dict=True)
            address = row and (row.get('company_email') or row.get('personal_email'))
        if not address:
            return
        subject, body = PERSON_MAIL[what]
        frappe.sendmail(recipients=[address], subject=subject, message=f'<p>{body}</p>')
    except Exception:  # noqa: BLE001
        quiet()
        log('Phone sign-up: the person could not be told')


def save(doc):
    doc.flags.signup_service = True
    doc.save(ignore_permissions=True)


# ---------- the person ----------

def _enabled_user(user):
    if not user or user in ('Administrator', 'Guest'):
        return False
    row = frappe.db.get_value('User', user, ['enabled', 'user_type'], as_dict=True)
    return bool(row and row.enabled and row.user_type == 'System User')


def _user_employee(user):
    return frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'name') if user else None


def _candidate(user=None, employee=None):
    """One record found, as the person it belongs to. A user is the person; an employee with a user is that user;
    a disabled user (or an employee whose user is disabled) is nobody."""
    if employee and not user:
        user = frappe.db.get_value('Employee', employee, 'user_id')
        if user and not _enabled_user(user):
            return None
    if user and not _enabled_user(user):
        return None
    employee = employee or _user_employee(user)
    return {'key': rules.person_key(user, employee), 'user': user, 'employee': employee}


def find_person(mail, number):
    """The one active person with this mail address or mobile number, or None."""
    found = []
    users = set(frappe.get_all('User', filters={'name': mail}, pluck='name'))
    users |= set(frappe.get_all('User', filters={'email': mail}, pluck='name'))
    tail = number[-4:]
    for row in frappe.get_all('User', filters={'mobile_no': ['like', f'%{tail}%']}, fields=['name', 'mobile_no']):
        if rules.same_mobile(row.get('mobile_no'), number):
            users.add(row.get('name'))
    for user in sorted(users):
        found.append(_candidate(user=user))
    employees = set()
    for field in ('company_email', 'personal_email', 'prefered_email', 'user_id'):
        employees |= set(frappe.get_all('Employee', filters={field: mail, 'status': 'Active'}, pluck='name'))
    for row in frappe.get_all('Employee', filters={'status': 'Active', 'cell_number': ['like', f'%{tail}%']},
                              fields=['name', 'cell_number']):
        if rules.same_mobile(row.get('cell_number'), number):
            employees.add(row.get('name'))
    for employee in sorted(employees):
        found.append(_candidate(employee=employee))
    return rules.match([row for row in found if row])


def person_users(doc):
    users = {doc.get('user'), doc.get('account')}
    if doc.get('employee'):
        users.add(frappe.db.get_value('Employee', doc.employee, 'user_id'))
    return {u for u in users if u}


def _employee_marks(names):
    mails, mobiles = [], []
    for name in names:
        row = frappe.db.get_value('Employee', name, ['company_email', 'personal_email', 'prefered_email',
                                                     'cell_number'], as_dict=True)
        if row:
            mails += [row.get('company_email'), row.get('personal_email'), row.get('prefered_email')]
            mobiles.append(row.get('cell_number'))
    return mails, mobiles


def user_marks(user):
    """Everything on record that makes this user the same human as another account: every employee record linked to
    them, their mail address and mobile number, and those of those employee records."""
    if not user:
        return set()
    employees = frappe.get_all('Employee', filters={'user_id': user}, pluck='name')
    row = frappe.db.get_value('User', user, ['email', 'mobile_no'], as_dict=True)
    mails, mobiles = _employee_marks(employees)
    if row:
        mails.append(row.get('email'))
        mobiles.append(row.get('mobile_no'))
    mails.append(user)
    return rules.marks(employees, mails, mobiles)


def person_marks(doc):
    """The same for the person a request is for (from their records, never from what was typed in)."""
    out = set()
    for user in person_users(doc):
        out |= user_marks(user)
    if doc.get('employee'):
        mails, mobiles = _employee_marks([doc.employee])
        out |= rules.marks([doc.employee], mails, mobiles)
    return out


def is_person(user, doc):
    return rules.own(user, person_users(doc), user_marks(user), person_marks(doc))


def person_active(doc):
    if doc.get('employee') and frappe.db.get_value('Employee', doc.employee, 'status') != 'Active':
        return False
    user = erp_user(doc)
    return not user or _enabled_user(user)


def erp_user(doc):
    """The account the request is for: fixed at the identity check (`account`); before it, the person's user."""
    return doc.get('account') or doc.get('user') or (
        doc.get('employee') and frappe.db.get_value('Employee', doc.employee, 'user_id'))


def holds_role(user, role):
    """A real person who holds this role (the user Administrator holds none here, as in custom_hr.access)."""
    return bool(user) and user not in ('Administrator', 'Guest') and role in set(frappe.get_roles(user))


def _people_with(role):
    rows = frappe.get_all('Has Role', filters={'role': role, 'parenttype': 'User'}, pluck='parent')
    return sorted({u for u in rows if _enabled_user(u)})


def _sites(user, employee):
    sites = set()
    if user:
        sites |= set(frappe.get_all('Field Site Member', filters={'parenttype': 'Field Site', 'user': user,
                                                                  'enabled': 1}, pluck='parent'))
    if employee:
        sites |= set(frappe.get_all('Field Worker Assignment', filters={'employee': employee}, pluck='site'))
    if not sites:
        return []
    return frappe.get_all('Field Site', filters={'name': ['in', sorted(sites)], 'enabled': 1}, pluck='name')


def checkers(user, employee, users=None):
    """Who confirms this person's identity now: the project managers of their sites (P159's Field Site membership:
    an enabled Approver row, holding the role), else the HR Head; never the person."""
    sites = _sites(user, employee)
    managers = []
    if sites:
        managers = frappe.get_all('Field Site Member', filters={'parenttype': 'Field Site', 'parent': ['in', sites],
                                                                'team_role': 'Approver', 'enabled': 1},
                                  pluck='user')
        managers = [u for u in set(managers) if _enabled_user(u) and holds_role(u, APPROVER_ROLE)]
    people = users if users is not None else {u for u in (user, employee and frappe.db.get_value(
        'Employee', employee, 'user_id')) if u}
    return rules.identity_checkers(managers, _people_with(HR_HEAD_ROLE), people)


def doc_checkers(doc):
    """The identity checkers of a request now, without anyone who is the same human as the person."""
    found, role = checkers(doc.get('user'), doc.get('employee'), person_users(doc))
    theirs = person_marks(doc)
    return [u for u in found if not (user_marks(u) & theirs)], role


def admins(doc):
    users, theirs = person_users(doc), person_marks(doc)
    checker = user_marks(doc.get('identity_by'))
    return [u for u in _people_with(ADMIN_ROLE) if holds_role(u, ADMIN_ROLE) and u not in users
            and u != doc.get('identity_by') and not (user_marks(u) & (theirs | checker))]


# ---------- the photo ----------

def decode_photo(data):
    """The photo as a JPEG of at most 1280 pixels a side, without the camera's metadata (no place, no device)."""
    if not isinstance(data, str) or len(data) > 4_000_000 or ',' not in data:
        raise SignupError('Take the face photo again.', 'photo_invalid')
    prefix, encoded = data.split(',', 1)
    if prefix not in ('data:image/jpeg;base64', 'data:image/png;base64', 'data:image/webp;base64'):
        raise SignupError('Take the face photo again.', 'photo_invalid')
    try:
        raw = base64.b64decode(encoded, validate=True)
        from PIL import Image, ImageOps
        image = Image.open(io.BytesIO(raw))
        if image.width * image.height > 20_000_000 or min(image.size) < 100:
            raise ValueError()
        image.load()
        image = ImageOps.exif_transpose(image).convert('RGB')
        image.thumbnail((1280, 1280))
        out = io.BytesIO()
        image.save(out, format='JPEG', quality=82)
        return out.getvalue()
    except Exception:  # noqa: BLE001 - any picture that cannot be read is refused the same way
        raise SignupError('Take the face photo again.', 'photo_invalid')


def photo_file_name():
    return f'signup-{secrets.token_hex(8)}.jpg'


def keep_photo(doc, raw, file_name):
    file = frappe.get_doc({'doctype': 'File', 'file_name': file_name, 'attached_to_doctype': DOCTYPE,
                           'attached_to_name': doc.name, 'attached_to_field': 'photo', 'is_private': 1,
                           'content': raw})
    file.flags.signup_service = True
    file.insert(ignore_permissions=True)
    frappe.db.set_value(DOCTYPE, doc.name, 'photo', file.file_url, update_modified=False)
    doc.photo = file.file_url


def remove_photo_file(file_name):
    """The stored file itself, for when its record was rolled back (a rollback to a savepoint leaves files on disk)."""
    try:
        path = frappe.get_site_path('private', 'files', file_name)
        if os.path.isfile(path):
            os.remove(path)
    except Exception:  # noqa: BLE001
        log('Phone sign-up: a photo file could not be removed')


def _photo_files(name):
    return frappe.get_all('File', filters={'attached_to_doctype': DOCTYPE, 'attached_to_name': name}, pluck='name')


def drop_photo(doc):
    """The photo served only the project manager's identity check (owner, 26 November 2026): every copy is deleted
    when the request is decided or expires."""
    for name in _photo_files(doc.name):
        file = frappe.get_doc('File', name)
        file.flags.signup_service = True
        file.delete(ignore_permissions=True)
    doc.photo = None


def photo_url(doc):
    names = _photo_files(doc.name)
    if not names:
        return None
    content = frappe.get_doc('File', names[0]).get_content()
    if isinstance(content, str):
        content = content.encode('latin-1')
    return 'data:image/jpeg;base64,' + base64.b64encode(content).decode()


def file_permission(doc, ptype=None, user=None):
    """The `has_permission` hook of File: the photo of a sign-up request is read only through `detail`, by whoever
    checks the identity; nobody opens it as a file, not even an admin in the Desk. Every other file: no opinion."""
    if getattr(doc, 'attached_to_doctype', None) == DOCTYPE or (
            isinstance(doc, dict) and doc.get('attached_to_doctype') == DOCTYPE):
        return False
    return None


# ---------- 1. the request (open to anyone) ----------

def _forget_photo():
    """The photo never reaches a log: it is taken out of the request's arguments before anything else runs, so an
    error report of this request cannot hold it."""
    form = getattr(frappe.local, 'form_dict', None)
    if isinstance(form, dict):
        form.pop('photo', None)


def _epoch_text(epoch):
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _pad(started):
    left = MIN_ANSWER_SECONDS - (time.monotonic() - started)
    if left > 0:
        time.sleep(left)


def receive(email=None, mobile=None, first_name=None, surname=None, photo=None, install_id=None,
            confirmation_version=None, request_id=None):
    """Answers {signup_id, check_code, state: pending_identity, expires_at} for everyone alike."""
    _forget_photo()
    started = time.monotonic()
    crash.require_feature()
    from erpnext_drive_integrations.custom_hr import handshake, request_log
    values = settings()
    try:
        install = rules.install_id(install_id)
    except SignupError as error:
        refuse_error(error)
    request_id = request_log.clean(request_log.given(request_id))
    if not request_id:
        refuse(request_log.NEEDED, 'request_id_needed')
    install_digest = rules.install_hash(install)
    limited('address', getattr(frappe.local, 'request_ip', None) or '', 3600, values['requests_per_address_hour'])
    digest = rules.content_digest({'email': email, 'mobile': mobile, 'first_name': first_name, 'surname': surname,
                                   'confirmation_version': confirmation_version,
                                   'photo': hashlib.sha256(str(photo or '').encode()).hexdigest()})
    key = rules.repeat_key(secret(), install_digest, request_id)
    kept = frappe.cache.get_value(key)
    if kept:
        kept = json.loads(kept) if isinstance(kept, str) else kept
        if kept.get('digest') != digest:
            refuse(request_log.MISMATCH, 'request_id_mismatch')
        _pad(started)
        return dict(kept['answer'], repeated=True)
    limited('install', install_digest, 86400, values['requests_per_install_day'])
    try:
        mail, number = rules.email(email), rules.mobile(mobile)
        first, last = rules.name(first_name, True), rules.name(surname, False)
        version = rules.confirmation(confirmation_version)
        raw = decode_photo(photo)
    except SignupError as error:
        refuse_error(error)
    photo = None  # noqa: F841 - the photo text is not kept past here
    hours = values['request_expiry_hours']
    expires_epoch = int(time.time()) + hours * 3600
    signup_id = rules.make_signup_id(secret(), install_digest, expires_epoch)
    code = rules.check_code(secret(), signup_id)
    person = find_person(mail, number)
    if person:
        if count('person', person['key'], 86400, values['requests_per_person_day']):
            make(person, signup_id, code, install_digest, mail, number, first, last, version, raw, hours,
                 handshake.app_version())
        else:
            alert('person-limit', 'Phone sign-up requests for one person went over the day\'s limit',
                  'Someone asked for a phone sign-up for the same person more often than the setting allows today. '
                  'The person may be locked out until tomorrow, or someone may be asking in their name. See the '
                  'Phone Sign-up Request list.')
    # A person not found, or asked for too often today, gets the same answer, after the same time, and nothing is made.
    answer = {'signup_id': signup_id, 'check_code': code, 'state': rules.APP_STATE[rules.PENDING],
              'expires_at': _epoch_text(expires_epoch)}
    frappe.cache.set_value(key, json.dumps({'digest': digest, 'answer': answer}), expires_in_sec=hours * 3600)
    quiet()
    _pad(started)
    return answer


def make(person, signup_id, code, install_digest, mail, number, first, last, version, raw, hours, app_version):
    """The request of a person found, with its photo, in the Inbox of whoever confirms the identity. A failure here
    is logged and the app is answered as for anyone else, so an error cannot tell that the person exists."""
    file_name = photo_file_name()
    frappe.db.savepoint('phone_signup_make')
    try:
        return _make(person, signup_id, code, install_digest, mail, number, first, last, version, raw, hours,
                     app_version, file_name)
    except Exception:  # noqa: BLE001
        log('Phone sign-up: a request could not be made')
        try:
            frappe.db.rollback(save_point='phone_signup_make')
        except Exception:  # noqa: BLE001 - the database ended the whole transaction (a deadlock): roll it all back
            frappe.db.rollback()
        remove_photo_file(file_name)
        quiet()
        alert('make-failed', 'A phone sign-up request could not be made',
              'A sign-up request from the app failed on the server. See the error log (Phone sign-up).')
        return None


def _make(person, signup_id, code, install_digest, mail, number, first, last, version, raw, hours, app_version,
          file_name):
    users = {person['user']} if person['user'] else set()
    if person['employee']:
        users |= {frappe.db.get_value('Employee', person['employee'], 'user_id')} - {None, ''}
    now = now_datetime()
    doc = frappe.get_doc({
        'doctype': DOCTYPE, 'state': rules.PENDING, 'user': person['user'], 'employee': person['employee'],
        'person_name': ' '.join(p for p in (first, last) if p), 'first_name': first, 'surname': last,
        'email': mail, 'mobile': number, 'requested_at': now, 'expires_at': add_to_date(now, hours=hours),
        'signup_hash': rules.signup_hash(signup_id), 'install_hash': install_digest,
        'check_code_digest': rules.code_digest(secret(), code),
        'confirmation_version': version, 'app_version': app_version, 'code_misses': 0})
    found, role = doc_checkers(doc)
    doc.identity_checkers, doc.checker_role = '\n'.join(found), role
    doc.flags.signup_service = True
    doc.insert(ignore_permissions=True)
    if found:
        tell(found, doc)
    else:
        alert(doc.name, 'A phone sign-up has nobody to confirm the identity',
              f'Sign-up request {doc.name} has no project manager and no HR Head who is not the person. Name one, '
              'or refuse the request.')
    tell_person(doc, 'asked')
    keep_photo(doc, raw, file_name)  # last, so nothing after it can fail and leave the file behind
    return doc


# ---------- 2. the app's status ----------

def _unknown_answer(signup_id, expires_epoch):
    rekey = rules.is_rekey_id(signup_id)
    waiting = rules.FACE_NEEDED if rekey else rules.PENDING
    state = waiting if time.time() <= expires_epoch else rules.EXPIRED
    answer = {'signup_id': signup_id, 'state': rules.APP_STATE[state], 'expires_at': _epoch_text(expires_epoch)}
    if not rekey:
        answer['check_code'] = rules.check_code(secret(), signup_id)
    return answer


def status(signup_id=None, install_id=None):
    """What happened to the request; the invitation link once, after the approval, to the install that asked."""
    crash.require_feature()
    values = settings()
    try:
        install = rules.install_id(install_id)
    except SignupError as error:
        refuse_error(error)
    install_digest = rules.install_hash(install)
    limited('status', install_digest, 3600, values['status_per_install_hour'])
    expires_epoch = rules.read_signup_id(secret(), signup_id, install_digest)
    if expires_epoch is None:
        refuse('This sign-up request was not found. Ask for access again.', 'not_found', frappe.DoesNotExistError)
    name = frappe.db.get_value(DOCTYPE, {'signup_hash': rules.signup_hash(signup_id)}, 'name')
    if not name:
        return _unknown_answer(signup_id, expires_epoch)
    doc = lock(name)
    if not secrets.compare_digest(str(doc.install_hash or ''), install_digest):
        return _unknown_answer(signup_id, expires_epoch)  # cannot happen with a valid ID; answered as unknown
    refresh(doc)
    rekey = doc.kind == rules.REKEY
    # A re-key's refusal before the face check reads as waiting for it, as for a request for nobody (P172).
    shown = rules.shown_state(doc.state, bool(doc.get('identity_at') or doc.get('face_passed_at')), time.time(),
                              expires_epoch)
    if rekey and shown == rules.PENDING:
        shown = rules.FACE_NEEDED
    answer = {'signup_id': signup_id, 'state': rules.APP_STATE[shown], 'expires_at': _epoch_text(expires_epoch)}
    if not rekey:
        answer['check_code'] = rules.check_code(secret(), signup_id)
    if doc.state == rules.APPROVED:
        answer['expires_at'] = doc.invitation_expires_utc
        if not doc.link_handed_at:
            link = hand_link(doc)
            if link:
                answer['invitation_url'] = link
        elif rules.may_fetch_again(get_datetime(doc.link_handed_at), doc.get('link_refetched_at'), now_datetime(),
                                   values['link_refetch_minutes']):
            link = hand_again(doc)
            if link:
                answer['invitation_url'] = link
    quiet()
    return answer


def hand_link(doc):
    """Make the invitation now and hand its link, once: the request row is locked, so two status calls at once cannot
    both get it. The ERP keeps only the invitation's name; the link's token is never stored here. If the answer is
    not committed, the invitation is removed again. A failure is logged and the next poll tries again."""
    try:
        cfg = config()
        service = client(cfg)
        name = rules.invitation_name(doc.name)
        account = erp_user(doc)
        mail = frappe.db.get_value('User', account, 'email') or account
        rekey = doc.kind == rules.REKEY
        flow = rules.invitation_flow(cfg['flow'], rekey)
        pk = service.create_invitation(name, service.flow_pk(flow), doc.invitation_expires_utc,
                                       rules.fixed_data(account.lower(), mail, doc.name, rekey))
    except (authentik.SigninServiceError, frappe.ValidationError):
        quiet()
        log('Phone sign-up: the invitation could not be made')
        return None
    after_rollback = getattr(frappe.db, 'after_rollback', None)
    if after_rollback is not None and hasattr(after_rollback, 'add'):
        after_rollback.add(lambda: _remove_named(service, name))
    doc.invitation_name, doc.link_handed_at = name, now_datetime()
    save(doc)
    note(doc, 'The invitation link was handed to the app (the first fetch).')
    return rules.app_link(frappe.utils.get_url(), pk, flow)


def hand_again(doc):
    """The owner's P1 (2 December 2026): the same install may fetch a lost answer's link once more, within
    `link_refetch_minutes` of the first. The same single-use invitation is handed again, read back from the sign-in
    service by its name (CONTRACT.md 5.4: the ERP may view invitations; it may not be able to delete them), so no link
    is ever kept here. Gone (already used or expired): no link. A failure is logged and the next poll tries again."""
    if not doc.get('invitation_name'):
        return None
    try:
        cfg = config()
        pk = client(cfg).invitation_named(doc.invitation_name)
    except (authentik.SigninServiceError, frappe.ValidationError):
        quiet()
        log('Phone sign-up: the invitation could not be read back')
        return None
    if not pk:
        return None
    doc.link_refetched_at = now_datetime()
    save(doc)
    note(doc, 'The invitation link was handed to the app again (the one fetch allowed within the setting).')
    return rules.app_link(frappe.utils.get_url(), pk, rules.invitation_flow(cfg['flow'], doc.kind == rules.REKEY))


def note(doc, text):
    """A line on the request's timeline (its log of the link's fetches); never the link."""
    try:
        frappe.get_doc({'doctype': 'Comment', 'comment_type': 'Info', 'reference_doctype': DOCTYPE,
                        'reference_name': doc.name, 'content': text}).insert(ignore_permissions=True)
    except Exception:  # noqa: BLE001 - the log line never fails the answer
        quiet()
        log('Phone sign-up: a fetch could not be noted')


def _remove_named(service, name):
    try:
        service.delete_invitation_named(name)
    except Exception:  # noqa: BLE001
        log('Phone sign-up: an invitation of a rolled-back answer could not be removed')


# ---------- keeping a request current ----------

def lock(name):
    if not name or not frappe.db.exists(DOCTYPE, name):
        refuse('This sign-up request was not found.', 'not_found', frappe.DoesNotExistError)
    return frappe.get_doc(DOCTYPE, name, for_update=True)


def close(doc, state, why=None):
    """Close a request as Expired: its photo, Inbox items and invitation go (an invitation that cannot be removed now
    is kept by name and removed by the sweep)."""
    doc.state = state
    if state == rules.EXPIRED:
        doc.expired_at = now_datetime()
        doc.closed_because = why
    drop_photo(doc)
    remove_invitation(doc)
    save(doc)
    settle(doc)


def remove_invitation(doc, strict=False):
    """Remove the request's invitation from the sign-in service (found by its name). One past its end is only
    forgotten: it can no longer be used. When removing fails (the issuing account may view and add invitations but
    not delete them, CONTRACT.md 5.5), the name is kept, the admin is alerted, and the sweep tries again until the
    invitation's end; it is single-use and lasts at most a day. `strict` is kept for the callers' reading and has the
    same effect."""
    if not doc.get('invitation_name'):
        return True
    if doc.get('invitation_expires_at') and now_datetime() > get_datetime(doc.invitation_expires_at):
        doc.invitation_name = None
        return True
    try:
        client(config()).delete_invitation_named(doc.invitation_name)
    except (authentik.SigninServiceError, frappe.ValidationError):
        quiet()
        log('Phone sign-up: an invitation could not be removed')
        alert(doc.name + '-invitation', 'A phone sign-up invitation could not be removed yet',
              f'The invitation of sign-up request {doc.name} could not be removed from the sign-in service. Remove it '
              'there (Flows and Stages, Invitations); it is single-use and ends by itself at its expiry.')
        return False
    doc.invitation_name = None
    return True


def refresh(doc):
    """Bring a request up to date: expired requests close; an approved one is checked for its enrolment."""
    now = now_datetime()
    if doc.state in rules.OPEN:
        if now > get_datetime(doc.expires_at):
            close(doc, rules.EXPIRED, 'Not decided in time')
        elif not person_active(doc):
            close(doc, rules.EXPIRED, 'The person is no longer active')
        elif (doc.state == rules.FACE_MATCHED and doc.kind == rules.REKEY and not doc.get('fallback_told_at')
              and fallback_open(doc)):
            others = [u for u, r in rekey_confirmers(doc) if r != 'project_manager']
            doc.fallback_told_at = now
            save(doc)
            if others:
                tell(others, doc)
        return
    if doc.state != rules.APPROVED:
        return
    if not person_active(doc):
        close(doc, rules.EXPIRED, 'The person is no longer active')
        return
    late = now > get_datetime(doc.invitation_expires_at)
    last = get_datetime(doc.last_checked_at) if doc.get('last_checked_at') else None
    if doc.link_handed_at and (late or not last or (now - last).total_seconds() >= CHECK_EVERY):
        if check_enrolment(doc):
            return
    if late:
        close(doc, rules.EXPIRED, 'The invitation was not used in time')
        if doc.link_handed_at:
            alert(doc.name + '-no-enrolment', 'A phone sign-up link was handed, but no enrolment was found',
                  f'Sign-up request {doc.name}: the app got its link, but no new ERP Mobile key was found on the '
                  'account before the link expired. Check the account\'s keys in the sign-in service (a key with '
                  'another AAGUID is not counted).')


def check_enrolment(doc):
    """Whether the phone enrolled: the sign-in service lists a key of the app for the person that was not there at
    the approval. Then the old keys (a replacement) are removed if the enrolment flow left any."""
    frappe.db.set_value(DOCTYPE, doc.name, 'last_checked_at', now_datetime(), update_modified=False)
    try:
        cfg = config()
        service = client(cfg)
        account = service.user(username(doc))
        if not account:
            return False
        current = rules.mobile_keys(service.keys(account['pk']), cfg['aaguid'])
        accepted = service.app_keys(account['pk']) if set(current) - set(json.loads(doc.get('keys_before') or '[]'))             else set()
    except (authentik.SigninServiceError, SignupError, frappe.ValidationError):
        quiet()
        log('Phone sign-up: the enrolment could not be checked')
        return False
    before = json.loads(doc.get('keys_before') or '[]')
    new = rules.new_keys(current, before, accepted)
    if not new:
        return False
    left, failed = [k for k in before if k in current], []
    for key in left:
        try:
            service.delete_key(key)
        except authentik.SigninServiceError:
            failed.append(key)
    doc.state, doc.enrolled_at, doc.new_key = rules.ENROLLED, now_datetime(), new[-1]
    if doc.kind in (rules.REPLACEMENT, rules.REKEY):
        doc.old_keys_removed = ('by the enrolment flow' if not left else
                                'by the ERP (left by the enrolment flow)' if not failed else 'NOT removed')
    remove_invitation(doc)
    save(doc)
    settle(doc)
    if doc.kind in (rules.REPLACEMENT, rules.REKEY):
        # BG-1b: a new phone key ends the old phone's send-only token (its use also checks the key it was issued
        # under).
        from erpnext_drive_integrations.custom_hr import send_token
        send_token.end(erp_user(doc), send_token.REKEYED)
    if failed:
        alert(doc.name + '-old-key', 'An old phone key could not be removed',
              f'Sign-up request {doc.name} enrolled a new phone, but {len(failed)} old key(s) of the app are still '
              'on the account in the sign-in service. Remove them there.')
    return True


def username(doc):
    """The user name in the sign-in service: the full mail address (owner, 27 November 2026)."""
    user = erp_user(doc)
    return str(user or '').lower()


def sweep():
    """Every 5 minutes (and on each `status`, since a test site runs no scheduler): expire what waited too long, find
    enrolments, and remove invitations that could not be removed before. It runs while the feature is switched off
    too, so a waiting photo is still deleted on time."""
    names = frappe.get_all(DOCTYPE, filters={'state': ['in', list(rules.OPEN) + [rules.APPROVED]]}, pluck='name')
    left = frappe.get_all(DOCTYPE, filters={'state': ['in', list(rules.CLOSED)], 'invitation_name': ['is', 'set']},
                          pluck='name')
    for name in names + left:
        try:
            doc = lock(name)
            if doc.state in rules.CLOSED:
                if remove_invitation(doc):
                    save(doc)
            else:
                refresh(doc)
            frappe.db.commit()
        except Exception:  # noqa: BLE001 - one request never stops the others
            frappe.db.rollback()
            log('Phone sign-up: a request could not be brought up to date')
    return len(names) + len(left)


# ---------- 3. the project manager and the admin ----------

def require_user():
    return crash.require_user()


def _too_late(code, doc):
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response['now'] = {'state': doc.state, 'version': rules.stamp(doc.modified)}
    sentence = ('Someone else decided this request first.' if code == 'decided'
                else 'This request changed after you opened it. Open it again.')
    refuse(sentence, code, frappe.TimestampMismatchError)


def _current(doc, version, states):
    if version in (None, ''):
        refuse('Open the request again before deciding.', 'version_needed')
    if doc.state not in states:
        _too_late('decided', doc)
    late = rules.stale(version, None, rules.stamp(doc.modified), doc.state)
    if late:
        _too_late(late, doc)


def _not_own(doc, user):
    if is_person(user, doc):
        refuse('Nobody decides their own sign-up.', 'own_request', frappe.PermissionError)


def _second(doc, user):
    """Not the one who confirmed the identity, under any of their accounts."""
    return user != doc.get('identity_by') and not (user_marks(user) & user_marks(doc.get('identity_by')))


def actions(doc, user):
    """What this person may do with this request now; nothing on their own."""
    if is_person(user, doc):
        return []
    admin = holds_role(user, ADMIN_ROLE)
    if doc.kind == rules.REKEY:
        # P172: the confirmer decides a re-key once its face matched; the admin may refuse it until it enrolled.
        # Nobody "approves" a re-key: `approve` refuses it.
        out = []
        if doc.state == rules.FACE_MATCHED and user in dict(rekey_confirmers(doc)):
            out = ['confirm_rekey', 'refuse']
        elif admin and doc.state in (rules.FACE_NEEDED, rules.FACE_MATCHED, rules.APPROVED):
            out = ['refuse']
        return out
    if doc.state == rules.PENDING:
        if user in doc_checkers(doc)[0]:
            return ['confirm_identity', 'refuse']
        return ['refuse'] if admin else []
    if doc.state in (rules.CONFIRMED, rules.APPROVED) and admin:
        return ['approve', 'refuse'] if _second(doc, user) else ['refuse']  # approve an approved one: a new link
    return []


def view(doc, user, with_photo=False):
    out = {key: (str(doc.get(key)) if doc.get(key) is not None and key.endswith('_at') else doc.get(key))
           for key in SUMMARY}
    out['employee_name'] = doc.get('employee') and frappe.db.get_value('Employee', doc.employee, 'employee_name')
    out['account'] = erp_user(doc)
    out['version'] = rules.stamp(doc.modified)
    out['actions'] = actions(doc, user)
    out['link_handed'] = bool(doc.get('link_handed_at'))
    if with_photo and doc.state == rules.PENDING and 'confirm_identity' in out['actions']:
        out['photo'] = photo_url(doc)
    if with_photo and doc.state == rules.FACE_MATCHED and 'confirm_rekey' in out['actions']:
        out['photo'] = photo_url(doc)  # the re-key's straight photo, for the one who confirms it
    return out


def number_verified(doc):
    """Whether this request's mobile number was verified by the number check (P184): the number on the request is
    the one of the account's newest verified check (SMS or in person). False when the request has no account yet, no
    number, or the check is not there."""
    from erpnext_drive_integrations.phone_app import number_check
    user, number = erp_user(doc), doc.get('mobile')
    if not user or not number:
        return False
    try:
        return bool(number_check.verified(user, number))
    except Exception:  # noqa: BLE001 - a flag for the screen must never stop the list
        frappe.log_error(title='Sign-up number check flag not read')
        return False


def pending():
    """The sign-up requests waiting for this person: a project manager's identity checks, an admin's approvals (and
    approved requests not yet enrolled, which an admin may approve again or refuse). Never their own."""
    user = require_user()
    if holds_role(user, ADMIN_ROLE):
        filters = {'state': ['in', [rules.PENDING, rules.CONFIRMED, rules.FACE_NEEDED, rules.FACE_MATCHED,
                                    rules.APPROVED]]}
    else:
        filters = {'state': ['in', [rules.PENDING, rules.FACE_MATCHED]], 'identity_checkers': ['like', f'%{user}%']}
    rows = frappe.get_all(DOCTYPE, filters=filters, pluck='name', order_by='requested_at asc', limit=500)
    items = []
    for name in rows:
        doc = frappe.get_doc(DOCTYPE, name)
        if doc.state in (rules.PENDING, rules.FACE_MATCHED) and not holds_role(user, ADMIN_ROLE) and user not in (
                doc.identity_checkers or '').split('\n'):
            continue
        item = view(doc, user)
        if item['actions']:
            item['number_verified'] = number_verified(doc)   # additive (6 December 2026): the admin's phone shows it
            items.append(item)
    return {'items': items}


def detail(name):
    user = require_user()
    if not name or not frappe.db.exists(DOCTYPE, name):
        refuse('This sign-up request was not found.', 'not_found', frappe.DoesNotExistError)
    doc = frappe.get_doc(DOCTYPE, name)
    item = view(doc, user, with_photo=True)
    if not item['actions'] and not holds_role(user, ADMIN_ROLE):  # the admin may read the request in the Desk anyway
        refuse('This sign-up request is not for you to decide.', 'not_allowed', frappe.PermissionError)
    item['number_verified'] = number_verified(doc)   # additive (6 December 2026, AD2): the request page shows it too
    return item


def confirm_identity(name, check_code, id_document, phone_list_seen, version):
    """The project manager met the person, checked an original identity document, saw the phone's list of
    fingerprints and faces with the person (only their own), and typed in the code the person's phone shows."""
    # P172: verify only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('verify')
    user = require_user()
    doc = lock(name)
    _current(doc, version, (rules.PENDING,))
    _not_own(doc, user)
    if user not in doc_checkers(doc)[0]:
        refuse('Only the person\'s project manager confirms their identity.', 'not_allowed', frappe.PermissionError)
    if now_datetime() > get_datetime(doc.expires_at):
        refuse('This request has expired. The person asks again.', 'expired')
    if not person_active(doc):
        refuse('This person is no longer active.', 'person_inactive')
    try:
        document = rules.id_document(id_document)
    except SignupError as error:
        refuse_error(error)
    if not cint(phone_list_seen):
        refuse('Check the phone\'s fingerprints and faces with the person first.', 'phone_list_needed')
    if not rules.same_code(secret(), check_code, doc.check_code_digest):
        # Counted in the cache, so a refused call keeps nothing in the database (the request log's promise, P157).
        # The last allowed miss refuses the request: that call is then answered, not refused.
        hours = settings()['request_expiry_hours']
        misses = bump(rules.count_key(secret(), 'code', doc.name, 'request'), hours * 3600)
        if misses < settings()['check_code_tries']:
            refuse('The check code is not the one on the person\'s phone.', 'check_code_wrong')
        doc.state, doc.refused_by, doc.refused_at, doc.code_misses = rules.REFUSED, user, now_datetime(), misses
        doc.refused_in_state, doc.refusal_reason = rules.PENDING, 'Wrong check code entered too often'
        drop_photo(doc)
        save(doc)
        settle(doc)
        return {'code': 'check_code_wrong', 'name': doc.name, 'state': doc.state, 'version': rules.stamp(doc.modified)}
    doc.state, doc.identity_by, doc.identity_at = rules.CONFIRMED, user, now_datetime()
    doc.id_document, doc.phone_list_seen = document, 1
    doc.account = erp_user(doc)  # the account the invitation will be for, fixed now
    drop_photo(doc)
    save(doc)
    settle(doc)
    tell(admins(doc), doc)
    return {'code': 'done', 'name': doc.name, 'state': doc.state, 'version': rules.stamp(doc.modified)}


def _account(doc):
    """The account to invite: the one fixed at the identity check. When the person had none then (an employee whose
    user HR made afterwards), the user now linked, but only when its mail address is the person's on record or the
    one they typed in; anything else is refused as a changed account."""
    if doc.get('account'):
        current = doc.get('user') or (doc.get('employee') and frappe.db.get_value('Employee', doc.employee,
                                                                                    'user_id'))
        if current and current != doc.account:
            refuse('The account linked to this person changed after the identity check. Ask again.',
                   'account_changed')
        return doc.account
    account = erp_user(doc)
    if not account or not _enabled_user(account):
        refuse('This person has no account in the business system yet. Make one (the full mail address), then '
               'approve.', 'no_erp_user')
    mail = str(frappe.db.get_value('User', account, 'email') or account).lower()
    known = {str(doc.get('email') or '').lower()}
    if doc.get('employee'):
        mails, _ = _employee_marks([doc.employee])
        known |= {str(m).lower() for m in mails if m}
    if mail not in known:
        refuse('The account linked to this person is not theirs on record. Check the employee record.',
               'account_changed')
    return account


def approve(name, version):
    """The admin approves. The sign-in service and the flow are checked and the person's keys are noted now; the
    single-use invitation itself is made at the app's next `status`, so no usable link is ever held by the ERP.
    Approving an approved request again (its link was lost) removes the earlier invitation and lets the app get a new
    one, until the request's own expiry."""
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve')
    user = require_user()
    doc = lock(name)
    if doc.kind == rules.REKEY:
        refuse('A re-key is confirmed by the project manager after the face check, not approved by the admin.',
               'not_allowed', frappe.PermissionError)
    _current(doc, version, (rules.CONFIRMED, rules.APPROVED))
    problem = rules.may_approve(user, holds_role(user, ADMIN_ROLE), person_users(doc), doc.get('identity_by'),
                                user_marks(user), person_marks(doc), user_marks(doc.get('identity_by')))
    if problem:
        refuse(problem[0], problem[1], frappe.PermissionError)
    if now_datetime() > get_datetime(doc.expires_at):
        refuse('This request has expired. The person asks again.', 'expired')
    if not person_active(doc):
        refuse('This person is no longer active.', 'person_inactive')
    account = _account(doc)
    if not _enabled_user(account):
        refuse('This person has no account in the business system yet. Make one (the full mail address), then '
               'approve.', 'no_erp_user')
    return _grant(doc, user, account)


def _grant(doc, user, account, first_only=False):
    """The approval itself, by `user`: the sign-in service and the flow are checked, the person's keys noted, the
    request set Approved. `first_only` (the first admin's bootstrap): refused when the person already has a key of
    the app."""
    cfg = config()
    hours = settings()['invitation_valid_hours']
    service = client(cfg)
    again = doc.state == rules.APPROVED
    try:
        service.flow_pk(cfg['flow'])
        if again:
            remove_invitation(doc, strict=True)
            before = json.loads(doc.get('keys_before') or '[]')  # the keys at the first approval stay the old keys
        else:
            existing = service.user(account.lower())
            if not existing or existing.get('is_active') is False:
                refuse('This person has no active account in the sign-in service yet. Add them there (their user '
                       'name is their full mail address, in an approved group), then approve.', 'no_signin_account')
            if existing.get('is_superuser'):
                refuse("An administrator's phone key is issued by a sign-in administrator, not here.",
                       'signin_admin_account', frappe.PermissionError)
            before = rules.mobile_keys(service.keys(existing['pk']), cfg['aaguid'])
    except authentik.SigninServiceError as error:
        refuse(f'The sign-in service could not be used: {error}', 'signin_service_error')
    except SignupError as error:
        refuse_error(error)
    if not again:
        earlier = frappe.db.exists(DOCTYPE, {'name': ['!=', doc.name], 'state': rules.ENROLLED, 'account': account})
        if first_only and (before or earlier):
            refuse('This person already has a phone key. They replace it the normal way.', 'bootstrap_closed',
                   frappe.PermissionError)
        doc.kind = rules.REPLACEMENT if before or earlier else rules.FIRST
        doc.keys_before = json.dumps(before)
    expires = add_to_date(now_datetime(), hours=hours)
    doc.account = account
    doc.state, doc.approved_by, doc.approved_at = rules.APPROVED, user, now_datetime()
    doc.invitation_expires_at = expires
    doc.invitation_expires_utc = _epoch_text(time.time() + hours * 3600)
    doc.link_handed_at = doc.link_refetched_at = None
    doc.last_checked_at = None
    save(doc)
    settle(doc)
    supersede(doc)
    tell_person(doc, 'approved')
    return {'code': 'done', 'name': doc.name, 'state': doc.state, 'kind': doc.kind, 'account': account,
            'version': rules.stamp(doc.modified), 'invitation_expires_at': str(doc.invitation_expires_at)}


BOOTSTRAP = 'first-admin-bootstrap'
FIRST_ADMIN, HR_HEAD, SECOND_ADMIN, PROJECT_MANAGER = 'first_admin', 'hr_head', 'second_admin', 'project_manager'
# The founding roles (owner, 6 December 2026): the role the account must hold, the refusal when it does not, and the
# words for the alert and the timeline.
FOUNDING = {
    FIRST_ADMIN: (ADMIN_ROLE, 'not_an_admin', 'the first admin'),
    HR_HEAD: (HR_HEAD_ROLE, 'not_hr_head', 'the first HR Head'),
    SECOND_ADMIN: (ADMIN_ROLE, 'not_an_admin', 'the second admin'),
    PROJECT_MANAGER: (APPROVER_ROLE, 'not_a_project_manager', 'the first project manager of a site'),
}
MAX_FOUNDING_ADMINS = 2


def _enrolled_accounts():
    return {a for a in frappe.get_all(DOCTYPE, filters={'state': rules.ENROLLED}, pluck='account') if a}


def _enrolled_holders(role):
    """Enabled people holding `role` who have an enrolled phone key."""
    return {a for a in _enrolled_accounts() if _enabled_user(a) and holds_role(a, role)}


def _founding_hr_head(account):
    """For founding only, the HR Head is a person who holds the HR Head role and is not an admin (owner, 7 December
    2026). Admins hold the HR Head role too, so counting them closed the HR Head's step as soon as the first admin had a
    key, and an admin is founded through `second_admin`, not here."""
    return holds_role(account, HR_HEAD_ROLE) and not holds_role(account, ADMIN_ROLE)


def _waiting(role):
    """The accounts of the founding approvals of this kind that wait for their phone."""
    rows = frappe.get_all(DOCTYPE, filters={'bootstrap': 1, 'state': rules.APPROVED},
                          fields=['name', 'account', 'bootstrap_role'])
    return [r.get('account') for r in rows if (r.get('bootstrap_role') or FIRST_ADMIN) == role]


def _manager_sites(account):
    """The enabled sites where this account is an enabled project manager (an Approver row)."""
    filters = {'parenttype': 'Field Site', 'team_role': 'Approver', 'enabled': 1}
    if account:
        filters['user'] = account
    sites = set(frappe.get_all('Field Site Member', filters=filters, pluck='parent'))
    if not sites:
        return []
    return frappe.get_all('Field Site', filters={'name': ['in', sorted(sites)], 'enabled': 1}, pluck='name')


def _site_has(site, accounts):
    return bool(set(frappe.get_all('Field Site Member', filters={
        'parenttype': 'Field Site', 'parent': site, 'team_role': 'Approver', 'enabled': 1,
        'user': ['in', sorted(a for a in accounts if a)]}, pluck='user'))) if accounts else False


def founding_open(role=FIRST_ADMIN, account=None):
    """Whether this founding approval may still be used on this site, by its own condition, and none of its kind
    waits for its phone. `first_admin`: nobody has enrolled a phone key yet. `hr_head`: no HR Head who is not an
    admin has one.
    `second_admin`: exactly one admin has one. `project_manager`: a site of the account (any site when no account is
    given) has no project manager with one and none waiting."""
    if role not in FOUNDING:
        return False
    waiting = _waiting(role)
    if role == FIRST_ADMIN:
        return not _enrolled_accounts() and not waiting
    if not _enrolled_holders(ADMIN_ROLE):
        return False   # the order (owner, 6 December 2026): the first admin has a phone key before anyone else
    if role == HR_HEAD:
        heads = {a for a in _enrolled_accounts() if _enabled_user(a) and _founding_hr_head(a)}
        return not heads and not waiting
    if role == SECOND_ADMIN:
        return len(_enrolled_holders(ADMIN_ROLE)) == MAX_FOUNDING_ADMINS - 1 and not waiting
    managers = _enrolled_holders(APPROVER_ROLE)
    return any(not _site_has(site, managers) and not _site_has(site, waiting) for site in _manager_sites(account))


def bootstrap_open():
    """Whether the first admin's bootstrap may still be used on this site (kept for the first admin)."""
    return founding_open(FIRST_ADMIN)


def bootstrap_first_admin(name, check_code, id_document, issued_by):
    """The first admin's one-time approval (owner, 5 December 2026); see `bootstrap_founding`."""
    return bootstrap_founding(name, check_code, id_document, issued_by, FIRST_ADMIN)


def bootstrap_founding(name, check_code, id_document, issued_by, role=FIRST_ADMIN):
    """The owner's one-time approval of a founding role's sign-up (owner, 5 and 6 December 2026).

    Verify and approve happen only on a key phone (P172), and at the start nobody has one: the first sign-ups could
    never be decided. So the request of the first admin, of the first HR Head, of a second admin and of the first
    project manager of a site is approved here in the owner's name. It stands for both steps: the identity check (the
    owner, or the person the owner names in `issued_by`, met the person, saw the identity document and reads the check
    code from their phone) and the approval. Everyone else is checked by their project manager or the HR Head.

    * Never a web or app call: it runs on the server only (`bench execute`, the SOP `first-admin-phone-key`), and is
      refused inside any request.
    * Only while `founding_open(role, account)`: each kind closes by itself when its condition no longer holds, or
      while one approval of that kind waits for its phone (`bootstrap_closed`). An approval whose invitation ran out
      unused frees it again.
    * Only for a first phone of a person whose account holds the role (`not_an_admin`, `not_hr_head`,
      `not_a_project_manager` otherwise).
    * Recorded on the request (`bootstrap`, `bootstrap_role`, `bootstrap_by`, a timeline line) and alerted to the
      admins.

    The app gets its invitation at its next `status`, as after any approval."""
    if getattr(getattr(frappe, 'local', None), 'request', None) is not None or frappe.session.user != 'Administrator':
        refuse('This is done on the server only, by the SOP for the first admin.', 'not_allowed',
               frappe.PermissionError)
    if role not in FOUNDING:
        refuse('This founding role is not known.', 'bootstrap_role_unknown')
    held_role, not_code, words = FOUNDING[role]
    issued_by = ' '.join(str(issued_by or '').split())[:140]
    if len(issued_by) < 3:
        refuse('Say who issues it (the owner, or the person the owner named).', 'issued_by_needed')
    if not name or not frappe.db.exists(DOCTYPE, name):
        refuse('This sign-up request was not found.', 'not_found', frappe.DoesNotExistError)
    doc = lock(name)
    if doc.kind == rules.REKEY or doc.state not in (rules.PENDING, rules.CONFIRMED):
        refuse('This request is not waiting for a decision.', 'decided')
    if not founding_open(role, erp_user(doc)):
        refuse(f'The bootstrap for {words} is closed: its condition no longer holds, or one approval of this kind '
               'is waiting for its phone. Approvals happen on a key phone.', 'bootstrap_closed',
               frappe.PermissionError)
    if now_datetime() > get_datetime(doc.expires_at):
        refuse('This request has expired. The person asks again.', 'expired')
    if not person_active(doc):
        refuse('This person is no longer active.', 'person_inactive')
    try:
        document = rules.id_document(id_document)
    except SignupError as error:
        refuse_error(error)
    if not rules.same_code(secret(), check_code, doc.check_code_digest):
        refuse('The check code is not the one on the person\'s phone.', 'check_code_wrong')
    account = _account(doc)
    if not _enabled_user(account):
        refuse('This person has no account in the business system yet. Make one (the full mail address), then '
               'run this again.', 'no_erp_user')
    if not holds_role(account, held_role) or (role == HR_HEAD and not _founding_hr_head(account)):
        refuse(f'The bootstrap for {words} needs an account that holds that role. Everyone else is approved on a '
               'key phone.', not_code, frappe.PermissionError)
    if role == PROJECT_MANAGER and not founding_open(role, account):
        refuse('Every site of this project manager already has a project manager with a phone key, or one is '
               'waiting for its phone.', 'bootstrap_closed', frappe.PermissionError)
    if doc.state == rules.PENDING:
        doc.id_document, doc.phone_list_seen = document, 1
        drop_photo(doc)
    doc.bootstrap, doc.bootstrap_role, doc.bootstrap_by = 1, role, issued_by
    answer = _grant(doc, frappe.session.user, account, first_only=True)
    note(doc, f'{BOOTSTRAP}: approved on the server for {words} ({role}), issued by {issued_by}.')
    alert(f'{BOOTSTRAP}-{doc.name}', f'A founding phone key was approved on the server: {words}',
          'The one-time bootstrap approval was used. Who issued it, and for which role, is on the sign-up request. '
          'It is closed once that phone has its key.')
    return dict(answer, bootstrap=True, bootstrap_role=role)


def supersede(doc):
    """One phone per person: the person's other open or approved requests close when one is approved."""
    users = person_users(doc)
    filters = {'name': ['!=', doc.name], 'state': ['in', list(rules.OPEN) + [rules.APPROVED]]}
    names = set()
    if doc.get('employee'):
        names |= set(frappe.get_all(DOCTYPE, filters=dict(filters, employee=doc.employee), pluck='name'))
    for user in users:
        names |= set(frappe.get_all(DOCTYPE, filters=dict(filters, user=user), pluck='name'))
        names |= set(frappe.get_all(DOCTYPE, filters=dict(filters, account=user), pluck='name'))
    for name in sorted(names):
        close(lock(name), rules.EXPIRED, f'Replaced by {doc.name}')


def refuse_request(name, reason, version):
    """A project manager refuses at the identity check; an admin at any step until the phone enrolled (an approved
    request's invitation is removed from the sign-in service first)."""
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve')
    user = require_user()
    doc = lock(name)
    _current(doc, version, (rules.PENDING, rules.CONFIRMED, rules.FACE_NEEDED, rules.FACE_MATCHED, rules.APPROVED))
    _not_own(doc, user)
    if 'refuse' not in actions(doc, user):
        refuse('This sign-up request is not for you to refuse.', 'not_allowed', frappe.PermissionError)
    try:
        why = rules.reason(reason)
    except SignupError as error:
        refuse_error(error)
    if doc.state == rules.APPROVED:
        remove_invitation(doc)  # when the sign-in service cannot remove it, the admin is alerted to remove it there
    doc.refused_in_state = doc.state
    doc.state, doc.refused_by, doc.refused_at, doc.refusal_reason = rules.REFUSED, user, now_datetime(), why
    drop_photo(doc)
    save(doc)
    settle(doc)
    return {'code': 'done', 'name': doc.name, 'state': doc.state, 'version': rules.stamp(doc.modified)}


# ---------- 4. the re-key (P172; owner, 2 December 2026) ----------
# A person who had a key gets a new one without the two approvals again: a live face check the server issues and
# checks itself, against the face registered at enrolment, then their project manager's confirmation in the app.
# Online only: every step is a call to the server, and the invitation is made only after both. The open calls answer
# alike whether or not the person exists, as `request` does.

FACE_TRIES_DAY = 86400


def _forget_photos():
    form = getattr(frappe.local, 'form_dict', None)
    if isinstance(form, dict):
        form.pop('photo', None)
        form.pop('cue_photo', None)


def _hr_heads():
    return [u for u in _people_with(HR_HEAD_ROLE) if holds_role(u, HR_HEAD_ROLE)]


def _line_managers(employee):
    """The person's line manager (Employee "Reports To"), as their user."""
    if not employee:
        return []
    boss = frappe.db.get_value('Employee', employee, 'reports_to')
    user = boss and frappe.db.get_value('Employee', boss, 'user_id')
    return [user] if user and _enabled_user(user) else []


def fallback_open(doc):
    """Whether the project manager counts as not available: `rekey_fallback_hours` have passed since the face check
    without their decision."""
    passed = doc.get('face_passed_at')
    return bool(passed) and now_datetime() >= add_to_date(get_datetime(passed),
                                                          hours=settings()['rekey_fallback_hours'])


def rekey_confirmers(doc, fallback=None):
    """[(user, role)] who may confirm this re-key now: the project managers of the person's sites; their line manager
    and the HR Head only when the person has no project manager or the project manager has not decided within
    `rekey_fallback_hours` (P172; the SOP: "Project manager not available: the person's line manager or HR confirms
    instead, and the record says who"); never the person under any account. `fallback=True` lists everyone who may
    ever confirm it (for the request's list of checkers)."""
    managers, role = checkers(doc.get('user'), doc.get('employee'), person_users(doc))
    project_managers = managers if role == 'project_manager' else []
    return rules.rekey_confirmers(project_managers, _line_managers(doc.get('employee')), _hr_heads(),
                                  person_users(doc), person_marks(doc), user_marks,
                                  fallback_open(doc) if fallback is None else fallback)


def _first_confirmers(found):
    """Who is told first: the project managers; when there are none, the line manager; else the HR Head."""
    for role in rules.CONFIRMER_ROLES:
        users = [u for u, r in found if r == role]
        if users:
            return users
    return []


def _face_service():
    from erpnext_drive_integrations.custom_hr import face_service
    return face_service


def _registered(employee):
    try:
        return bool(employee) and _face_service().registered(employee)
    except Exception:  # noqa: BLE001 - no face module: nobody can re-key
        quiet()
        return False


def had_key(user):
    """Whether this account had a phone key through the sign-up: an enrolled request for it. A re-key is for a person who
    had a key (P172); a first key always goes through the in-person identity check and the admin."""
    return bool(user) and bool(frappe.db.exists(DOCTYPE, {'state': rules.ENROLLED, 'account': user}))


def rekey_request(email=None, mobile=None, install_id=None, reason=None, confirmation_version=None,
                  request_id=None):
    """Answers {signup_id, state: face_needed, expires_at} for everyone alike, after the same minimum time. A request
    is made only for a person found who has an ERP account, a registered face and had a key (an enrolled sign-up)."""
    started = time.monotonic()
    crash.require_feature()
    from erpnext_drive_integrations.custom_hr import handshake, request_log
    values = settings()
    try:
        install = rules.install_id(install_id)
    except SignupError as error:
        refuse_error(error)
    request_id = request_log.clean(request_log.given(request_id))
    if not request_id:
        refuse(request_log.NEEDED, 'request_id_needed')
    install_digest = rules.install_hash(install)
    limited('address', getattr(frappe.local, 'request_ip', None) or '', 3600, values['requests_per_address_hour'])
    digest = rules.content_digest({'email': email, 'mobile': mobile, 'reason': reason, 'rekey': '1',
                                   'confirmation_version': confirmation_version})
    key = rules.repeat_key(secret(), install_digest, 'rekey:' + request_id)
    kept = frappe.cache.get_value(key)
    if kept:
        kept = json.loads(kept) if isinstance(kept, str) else kept
        if kept.get('digest') != digest:
            refuse(request_log.MISMATCH, 'request_id_mismatch')
        _pad(started)
        return dict(kept['answer'], repeated=True)
    limited('install', install_digest, 86400, values['requests_per_install_day'])
    try:
        mail, number = rules.email(email), rules.mobile(mobile)
        why = rules.rekey_reason(reason)
        version = rules.confirmation(confirmation_version)
    except SignupError as error:
        refuse_error(error)
    hours = values['request_expiry_hours']
    expires_epoch = int(time.time()) + hours * 3600
    signup_id = rules.make_signup_id(secret(), install_digest, expires_epoch, rekey=True)
    person = find_person(mail, number)
    user = person and (person.get('user') or (person.get('employee') and frappe.db.get_value(
        'Employee', person['employee'], 'user_id')))
    if person and person.get('employee') and _registered(person['employee']) and _enabled_user(user) and had_key(user):
        if count('person', person['key'], 86400, values['requests_per_person_day']):
            make_rekey(person, signup_id, install_digest, mail, number, why, version, hours, handshake.app_version())
        else:
            alert('person-limit', 'Phone sign-up requests for one person went over the day\'s limit',
                  'Someone asked for a phone sign-up or re-key for the same person more often than the setting allows '
                  'today. See the Phone Sign-up Request list.')
    answer = {'signup_id': signup_id, 'state': rules.APP_STATE[rules.FACE_NEEDED],
              'expires_at': _epoch_text(expires_epoch)}
    frappe.cache.set_value(key, json.dumps({'digest': digest, 'answer': answer}), expires_in_sec=hours * 3600)
    quiet()
    _pad(started)
    return answer


def make_rekey(person, signup_id, install_digest, mail, number, why, version, hours, app_version):
    """The re-key request of a person found. A failure is logged and the app is answered as for anyone else."""
    frappe.db.savepoint('phone_rekey_make')
    try:
        user = person['user'] or frappe.db.get_value('Employee', person['employee'], 'user_id')
        now = now_datetime()
        doc = frappe.get_doc({
            'doctype': DOCTYPE, 'state': rules.FACE_NEEDED, 'kind': rules.REKEY, 'user': user,
            'employee': person['employee'], 'account': user,
            'person_name': frappe.db.get_value('Employee', person['employee'], 'employee_name') or user,
            'email': mail, 'mobile': number, 'requested_at': now, 'expires_at': add_to_date(now, hours=hours),
            'signup_hash': rules.signup_hash(signup_id), 'install_hash': install_digest,
            'confirmation_version': version, 'app_version': app_version, 'code_misses': 0,
            'rekey_reason': rules.REKEY_REASONS[why]})
        doc.flags.signup_service = True
        doc.insert(ignore_permissions=True)
        tell_person(doc, 'rekey_asked')
        return doc
    except Exception:  # noqa: BLE001
        log('Phone re-key: a request could not be made')
        try:
            frappe.db.rollback(save_point='phone_rekey_make')
        except Exception:  # noqa: BLE001
            frappe.db.rollback()
        quiet()
        alert('make-failed', 'A phone sign-up request could not be made',
              'A re-key request from the app failed on the server. See the error log (Phone re-key).')
        return None


def _rekey_id(signup_id, install_id, limit_key, passed_ok=False):
    """(install digest, the request or None, its sign-up hash) for an open re-key call; `not_found` for an ID that is
    not a re-key this install got."""
    values = settings()
    try:
        install = rules.install_id(install_id)
    except SignupError as error:
        refuse_error(error)
    install_digest = rules.install_hash(install)
    limited(limit_key, install_digest, 3600, values['status_per_install_hour'])
    expires_epoch = rules.read_signup_id(secret(), signup_id, install_digest)
    if expires_epoch is None or not rules.is_rekey_id(signup_id) or time.time() > expires_epoch:
        refuse('This re-key was not found. Ask for a new key again.', 'not_found', frappe.DoesNotExistError)
    digest = rules.signup_hash(signup_id)
    name = frappe.db.get_value(DOCTYPE, {'signup_hash': digest}, 'name')
    doc = lock(name) if name else None
    if doc is not None and not secrets.compare_digest(str(doc.install_hash or ''), install_digest):
        doc = None
    if doc is not None:
        refresh(doc)
        if doc.state != rules.FACE_NEEDED:
            if doc.get('face_passed_at'):
                if passed_ok:
                    return install_digest, doc, digest
                refuse('This re-key does not wait for a face check now.', 'decided')
            doc = None  # refused or expired before its face check: answered as a re-key for nobody
    return install_digest, doc, digest


def rekey_cue(signup_id=None, install_id=None):
    """A new random cue for the face check: {nonce, action, expires_at}, for everyone alike while the re-key waits for
    its face check (a new cue replaces the last)."""
    started = time.monotonic()
    crash.require_feature()
    try:
        _, doc, digest = _rekey_id(signup_id, install_id, 'cue')
    finally:
        _pad(started)
    seconds = settings()['rekey_cue_seconds']
    cue = rules.make_cue()
    until = time.time() + seconds
    frappe.cache.set_value(rules.cue_key(secret(), digest), json.dumps(dict(cue, until=until)),
                           expires_in_sec=seconds)
    quiet()
    return {'nonce': cue['nonce'], 'action': cue['action'], 'expires_at': _epoch_text(until)}


def _take_cue(digest):
    """The cue issued for this re-key, taken once: a second answer to the same cue finds none."""
    key = rules.cue_key(secret(), digest)
    kept = frappe.cache.get_value(key)
    if hasattr(frappe.cache, 'delete_value'):
        frappe.cache.delete_value(key)
    else:
        frappe.cache.set_value(key, None)
    if not kept:
        return None
    kept = json.loads(kept) if isinstance(kept, str) else kept
    if not isinstance(kept, dict) or time.time() > float(kept.get('until') or 0):
        return None
    return kept


def _read_face(model, jpeg):
    """(unit template, live chance, turn) of one photo, read by the server's own detector and model."""
    from erpnext_drive_integrations.custom_hr import face
    try:
        vector, live, points = model.examine_points(jpeg)
    except ValueError:
        refuse('No single clear face was found in a photo. Take it again in good light, without a helmet or mask.',
               'no_clear_face')
    return face.normalise(vector), live, rules.turn(points)


def _registration(model, employee):
    """The person's templates from their registration only, never the self-update ones (P172)."""
    found = _face_service().active_templates(str(model.model_id), [employee]).get(employee)
    return (found or {}).get('registration') or []


def rekey_face(signup_id=None, install_id=None, nonce=None, photo=None, cue_photo=None, request_id=None):
    """The live face check of a re-key, decided by the server: the cue it issued (once, in time), both photos live,
    the head turned as asked on the server's own reading, and the front photo matching the registered face at the
    re-key line (the turned one at the crowd search's line). Answers {signup_id, state: face_matched}; every refusal
    the same for a person who does not exist, after the same minimum time."""
    _forget_photos()
    started = time.monotonic()
    crash.require_feature()
    from erpnext_drive_integrations.custom_hr import face, request_log
    values = settings()
    request_id = request_log.clean(request_log.given(request_id))
    if not request_id:
        refuse(request_log.NEEDED, 'request_id_needed')
    install_digest, doc, digest = _rekey_id(signup_id, install_id, 'face', passed_ok=True)
    key = rules.repeat_key(secret(), install_digest, 'rekey-face:' + request_id)
    kept = frappe.cache.get_value(key)
    if kept:
        _pad(started)
        return dict(json.loads(kept) if isinstance(kept, str) else kept, repeated=True)
    if doc is not None and doc.state != rules.FACE_NEEDED:
        refuse('This re-key does not wait for a face check now.', 'decided')
    try:
        cue = _take_cue(digest)
        if not cue:
            refuse('The cue ran out. Ask for a new one and follow it.', 'cue_expired')
        if not rules.same_nonce(nonce, cue.get('nonce')):
            refuse('This answer is not for the cue the server gave. Ask for a new one.', 'cue_invalid')
        # Counted only with a valid cue. The answer shows the limit of this request only, the same for a person and
        # for nobody; the limit per person is kept silently (answered as a face that does not match), so the count
        # tells nobody whether a person exists.
        if not count('rekey-face-request', digest, FACE_TRIES_DAY, values['rekey_face_tries_day']):
            refuse('Too many face checks for this request today. Your project manager and HR register your face '
                   'again in person.', 'rekey_tries_exceeded', _rate_error())
        try:
            front, turned = decode_photo(photo), decode_photo(cue_photo)
        except SignupError as error:
            refuse_error(error)
        photo = cue_photo = None  # noqa: F841 - the photo texts are not kept past here
        service = _face_service()
        model, limits = service.engine(), service.rules()
        if not callable(getattr(model, 'examine_points', None)):
            refuse('The face check for a new key is not available on this server. Tell the operator.',
                   'rekey_not_available')
        front_unit, front_live, front_turn = _read_face(model, front)
        cue_unit, cue_live, cue_turn = _read_face(model, turned)
        if front_live is None or cue_live is None:
            refuse('The face check for a new key is not available on this server. Tell the operator.',
                   'rekey_not_available')
        live_line = max(limits['live_ok'], rules.REKEY_LIVE_FLOOR)
        if front_live < live_line or cue_live < live_line:
            refuse(face.PHOTO_OF_A_PHOTO, 'not_live')
        if not rules.cue_followed(cue['action'], front_turn, cue_turn, values['rekey_turn_percent']):
            refuse('The photos do not show the movement asked for. Ask for a new cue and follow it.',
                   'cue_not_followed')
        # The person's own count only for live photos that followed the cue, so garbage sent to someone's request
        # cannot use up their day; kept silently (answered as a face that does not match).
        person_over = doc is not None and not count('rekey-face', doc.employee, FACE_TRIES_DAY,
                                                    values['rekey_face_tries_day'])
        templates = _registration(model, doc.employee) if doc is not None else []
        line = rules.rekey_line(values['rekey_match_percent'], limits['match'])
        score = cue_score = 0.0
        if templates:
            score = face.worker_score(face.normalise(front_unit, len(templates[0])), templates)
            cue_score = face.worker_score(face.normalise(cue_unit, len(templates[0])), templates)
        if person_over:
            tell_person(doc, 'rekey_locked')
            alert(doc.name + '-face-tries', 'A phone re-key failed its face check too often today',
                  f'Re-key {doc.name}: more face checks for this person today than the setting allows. The project '
                  'manager and HR register the face again in person, as at enrolment.')
        if person_over or not templates or score < line or cue_score < limits['match']:
            refuse('This does not look like your registered face. Try again in good light without a helmet; if it '
                   'still fails, your project manager and HR register your face again in person.',
                   'face_not_matched')
    finally:
        _pad(started)
    doc.state, doc.face_passed_at, doc.face_cue = rules.FACE_MATCHED, now_datetime(), cue['action']
    doc.face_score, doc.face_cue_score = round(score, 4), round(cue_score, 4)
    doc.face_live, doc.face_turn = round(min(front_live, cue_live), 4), round(cue_turn, 4)
    found = rekey_confirmers(doc)
    doc.identity_checkers = '\n'.join(u for u, _ in rekey_confirmers(doc, fallback=True))
    doc.checker_role = found[0][1] if found else None
    save(doc)
    settle(doc)
    keep_photo(doc, front, photo_file_name())  # for the confirmer's eyes only, deleted at the decision or expiry
    if found:
        tell(_first_confirmers(found), doc)
    else:
        alert(doc.name, 'A phone re-key has nobody to confirm it',
              f'Re-key {doc.name} passed the face check, but there is no project manager, line manager or HR Head '
              'who is not the person. Name one, or refuse it.')
    count_rekeys(doc, values)
    answer = {'signup_id': signup_id, 'state': rules.APP_STATE[rules.FACE_MATCHED]}
    frappe.cache.set_value(key, json.dumps(answer), expires_in_sec=values['request_expiry_hours'] * 3600)
    quiet()
    return answer


def count_rekeys(doc, values):
    """Re-keys of one person that passed the face check in the window; at the setting, HR is told (the SOP's
    "several re-keys": possible sharing of the phone or a fingerprint)."""
    since = add_to_date(now_datetime(), hours=-24 * values['rekey_window_days'])
    names = frappe.get_all(DOCTYPE, filters={'employee': doc.employee, 'kind': rules.REKEY,
                                             'face_passed_at': ['>=', since]}, pluck='name')
    if not rules.rekeys_alert(len(set(names) | {doc.name}), values['rekeys_before_hr_alert']):
        return False
    title = 'A person re-keyed their phone several times: please review with them'
    for user in _hr_heads():
        try:
            frappe.get_doc(dict(doctype='Notification Log', subject=title, for_user=user, type='Alert',
                                document_type=DOCTYPE, document_name=doc.name)).insert(ignore_permissions=True)
        except Exception:  # noqa: BLE001 - telling HR never fails the face check
            quiet()
            log('Phone re-key: HR could not be told')
    alert(doc.name + '-several', 'A person re-keyed their phone several times',
          f'Re-key {doc.name}: this person passed {len(set(names) | {doc.name})} re-keys within '
          f'{values["rekey_window_days"]} days. HR reviews it with them (sharing a phone or a fingerprint is a '
          'disciplinary matter).')
    return True


def confirm_rekey(name, version):
    """The project manager (or, when not available, the line manager or the HR Head) confirms a re-key whose face
    matched. The sign-in service is checked and the person's keys are noted, as at an approval; the invitation is made
    at the app's next `status`, marked as a re-key."""
    # P172: a re-key's confirmation is a decision: only on the key phone, after the day's check-in.
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve')
    user = require_user()
    doc = lock(name)
    if doc.kind != rules.REKEY:
        refuse('This is not a re-key.', 'not_allowed', frappe.PermissionError)
    person = erp_user(doc)
    if person and presence.suspended(person):  # P172: HR lifts a suspension before a new key is made
        refuse("This person's key is suspended. HR or the admin must lift the suspension first.", 'key_suspended',
               frappe.PermissionError)
    _current(doc, version, (rules.FACE_MATCHED,))
    _not_own(doc, user)
    if not doc.get('face_passed_at'):
        _too_late('decided', doc)
    if not had_key(doc.get('account')):
        refuse('This person never had a phone key: the first key goes through the full sign-up.', 'not_allowed',
               frappe.PermissionError)
    role = dict(rekey_confirmers(doc)).get(user)
    if not role:
        refuse('Only the person\'s project manager (or their line manager or the HR Head) confirms a re-key.',
               'not_allowed', frappe.PermissionError)
    if now_datetime() > get_datetime(doc.expires_at):
        refuse('This re-key has expired. The person asks again.', 'expired')
    if not person_active(doc):
        refuse('This person is no longer active.', 'person_inactive')
    current = frappe.db.get_value('Employee', doc.employee, 'user_id') if doc.get('employee') else doc.get('user')
    if not doc.get('account') or current != doc.account or not _enabled_user(doc.account):
        refuse('The account linked to this person changed after the re-key was asked for. Ask again.',
               'account_changed')
    cfg = config()
    hours = settings()['invitation_valid_hours']
    service = client(cfg)
    try:
        service.flow_pk(rules.invitation_flow(cfg['flow'], True))
        existing = service.user(doc.account.lower())
        if not existing or existing.get('is_active') is False:
            refuse('This person has no active account in the sign-in service. Ask the admin to check it.',
                   'no_signin_account')
        if existing.get('is_superuser'):
            refuse("An administrator's phone key is issued by a sign-in administrator, not here.",
                   'signin_admin_account', frappe.PermissionError)
        before = rules.mobile_keys(service.keys(existing['pk']), cfg['aaguid'])
    except authentik.SigninServiceError as error:
        refuse(f'The sign-in service could not be used: {error}', 'signin_service_error')
    except SignupError as error:
        refuse_error(error)
    doc.keys_before = json.dumps(before)
    doc.state = rules.APPROVED
    drop_photo(doc)
    doc.rekey_confirmed_by, doc.rekey_confirmer_role, doc.rekey_confirmed_at = user, role, now_datetime()
    doc.invitation_expires_at = add_to_date(now_datetime(), hours=hours)
    doc.invitation_expires_utc = _epoch_text(time.time() + hours * 3600)
    doc.link_handed_at = doc.last_checked_at = doc.link_refetched_at = None
    save(doc)
    settle(doc)
    supersede(doc)
    tell_person(doc, 'rekey_confirmed')
    return {'code': 'done', 'name': doc.name, 'state': doc.state, 'kind': doc.kind, 'account': doc.account,
            'confirmer_role': role, 'version': rules.stamp(doc.modified),
            'invitation_expires_at': str(doc.invitation_expires_at)}
