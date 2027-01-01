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
import re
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


def bump(key, seconds, by=1):
    """Add one to a count in the cache that lasts `seconds`; answers the new count (INCR and EXPIRE together)."""
    pipe = frappe.cache.pipeline()
    name = _cache_key(key)
    pipe.incrby(name, by)
    pipe.expire(name, seconds + 60)
    return int(pipe.execute()[0])


def _bucket(seconds):
    return str(int(time.time()) // seconds)


def count(what, value, seconds, limit, by=1):
    """Count one call of this kind (or `by` bytes) in the current hour or day; True while within the limit."""
    return bump(rules.count_key(secret(), what, value, _bucket(seconds)), seconds, by) <= limit


def give_back(what, value, seconds):
    """One call less in the current hour or day (P398: a request of the owner that somebody stopped)."""
    bump(rules.count_key(secret(), what, value, _bucket(seconds)), seconds, by=-1)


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
    """The request left the state its Inbox items were made for: close them. P230: while a new phone accepted at once
    may still be undone, the items made at its accept (state Approved, `tell_moved`) stay open, also once it enrolled;
    the Undo or the end of the window closes them."""
    notices, _ = _notices()
    if notices:
        current = doc.state if doc.state in rules.OPEN else rules.APPROVED if undo_open(doc) else None
        notices.resolve(DOCTYPE, doc.name, current)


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
    # The owner's (P398): nobody confirms it.
    'rekey_asked_owner': ('A new phone key was asked for on your account',
                          'Someone asked for a new ERP Mobile key on your account. It needs a live check of your face. '
                          'If this was not you, tell HR at once.'),
    'rekey_locked': ('The face check for a new phone key stopped for today',
                     'The face check for a new ERP Mobile key on your account failed more often today than allowed. '
                     'Your project manager and HR register your face again in person. If this was not you, tell HR at '
                     'once.'),
    'rekey_undone': ('The new phone on your account was undone',
                     'The new ERP Mobile phone on your account was undone by your project manager, and your sessions '
                     'were ended. HR will contact you. If you moved to a new phone yourself, ask your project manager '
                     'to confirm it in person.'),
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


def of_age(doc):
    """P421: nobody under 18 is approved, by the date of birth on the employee record as it is now."""
    from erpnext_drive_integrations.custom_hr import age_rules
    employee = doc.get('employee') or _user_employee(erp_user(doc))
    if employee:
        age_rules.check(employee, age_rules.APPROVE)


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


# P229 (#225): the photo is not a Frappe File. A File is opened by its owner and by anyone who may read the record it
# is attached to (Frappe's own `File.is_downloadable`, which the private file route asks without the apps' hooks), so
# a System Manager could download it by its /private/files address. It is a file of its own in the site's
# `private/signup-photo/` folder, which no route serves, under a random name (mode 0600); the request's `photo` field
# holds only that name, at a level no role reads; `photo` (mobile_signup) streams it to the one who confirms. Not in
# `bench backup --with-files` (which takes `private/files` only): the copy is temporary. The patch
# `phone_app.patches.signup_photos_private` moved the older requests' File photos here.
PHOTO_FOLDER = ('private', 'signup-photo')
PHOTO_KEY = re.compile(r'su-[0-9a-f]{32}\.jpg')


def photo_file_name():
    return f'su-{secrets.token_hex(16)}.jpg'


def photo_path(key):
    """The stored photo's path, for a name of our own form only (never a path from anywhere else)."""
    if not isinstance(key, str) or not PHOTO_KEY.fullmatch(key):
        return None
    return frappe.get_site_path(*PHOTO_FOLDER, key)


def write_photo(key, raw):
    """Write the photo under its random name, readable by the server's user only; removed again when the transaction
    is rolled back (a file on disk is not)."""
    path = photo_path(key)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'wb') as out:
        out.write(raw)
    after_rollback = getattr(frappe.db, 'after_rollback', None)
    if after_rollback is not None and hasattr(after_rollback, 'add'):
        after_rollback.add(lambda: remove_photo_file(key))


def keep_photo(doc, raw, file_name):
    write_photo(file_name, raw)
    frappe.db.set_value(DOCTYPE, doc.name, 'photo', file_name, update_modified=False)
    doc.photo = file_name


def remove_photo_file(file_name, only_unused=False):
    """Delete a stored photo; with `only_unused`, only when no request names it any more."""
    path = photo_path(file_name)
    if not path or (only_unused and frappe.db.exists(DOCTYPE, {'photo': file_name})):
        return
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except Exception:  # noqa: BLE001
        log('Phone sign-up: a photo file could not be removed')


def _photo_files(name):
    """File records of a request: only requests from before P229 have them (the patch moves them)."""
    return frappe.get_all('File', filters={'attached_to_doctype': DOCTYPE, 'attached_to_name': name}, pluck='name')


def drop_photo(doc):
    """The photo served only the project manager's identity check (owner, 26 November 2026): every copy is deleted
    when the request is decided or expires: the stored file once that is committed, and any File left from before."""
    for name in _photo_files(doc.name):
        file = frappe.get_doc('File', name)
        file.flags.signup_service = True
        file.delete(ignore_permissions=True)
    key = doc.get('photo')
    if photo_path(key):
        frappe.db.after_commit.add(lambda: remove_photo_file(key, only_unused=True))
    doc.photo = None


def photo_content(doc):
    path = photo_path(doc.get('photo'))
    if not path or not os.path.isfile(path):
        return None
    with open(path, 'rb') as stored:
        return stored.read()


def photo_url(doc):
    content = photo_content(doc)
    return 'data:image/jpeg;base64,' + base64.b64encode(content).decode() if content else None


def remove_orphans(older_than_hours=None):
    """With the sweep: a stored photo no request names (a worker stopped between writing it and its commit, or after a
    commit before the file was removed) is deleted once it is old enough that no running save can still own it."""
    folder = frappe.get_site_path(*PHOTO_FOLDER)
    if not os.path.isdir(folder):
        return 0
    hours = older_than_hours or settings()['photo_orphan_hours']  # P232
    cutoff = time.time() - hours * 3600
    removed = 0
    for key in os.listdir(folder):
        path = photo_path(key)
        if path and os.path.getmtime(path) < cutoff and not frappe.db.exists(DOCTYPE, {'photo': key}):
            remove_photo_file(key)
            removed += 1
    return removed


def file_permission(doc, ptype=None, user=None):
    """The `has_permission` hook of File: a sign-up request's photo is no File since P229; one left from before (until
    the patch moves it) is never opened as a file, not even by an admin in the Desk. Every other file: True, which only
    means "not refused here": Frappe 16 takes any falsy answer of a has_permission hook, None included, as a refusal
    (permissions.has_controller_permissions), and a hook can never grant what the roles and File's own check do not."""
    if getattr(doc, 'attached_to_doctype', None) == DOCTYPE or (
            isinstance(doc, dict) and doc.get('attached_to_doctype') == DOCTYPE):
        return False
    return True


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


def status(signup_id=None, install_id=None, key_pk=None, key_proof=None):
    """What happened to the request; the invitation link once, after the approval, to the install that asked. With
    `key_pk` and `key_proof`, the new phone proves it holds the key it just enrolled (`prove_key`)."""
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
    if key_pk or key_proof:
        prove_key(doc, signup_id, key_pk, key_proof)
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


def close(doc, state, why=None, later=None):
    """Close a request as Expired: its photo, Inbox items and invitation go (an invitation that cannot be removed now
    is kept by name and removed by the sweep). `later(name)`: the caller removes the invitation once this is stored."""
    doc.state = state
    if state == rules.EXPIRED:
        doc.expired_at = now_datetime()
        doc.closed_because = why
    drop_photo(doc)
    if later and doc.get('invitation_name'):
        later(doc.name)
    else:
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


KEY_PROOF = 'new-phone-key'


def prove_key(doc, signup_id, key_pk, key_proof):
    """Fifth review, 1: the new phone proves it holds the key it enrolled, so a key that only appeared on the account
    (an undone phone's late one) is never taken for this request's. `key_proof` is `<signed>.<signature>` as in
    `X-Signed-Decision`: `signed` the base64url of the JSON {"signup_id", "key_pk"}, `signature` the new key's
    ECDSA P-256 / SHA-256 signature over `unformat-new-phone-key-v1\n` + those bytes, checked against the public key
    the sign-in service keeps for that key (`attributes.app_keys[key_pk].public_key_spki`). A proven key becomes the
    request's `new_key`; the enrolment then counts it alone while an undone new phone of the person is watched."""
    from erpnext_drive_integrations.custom_hr import presence_rules
    wrong = 'The new phone\'s key could not be confirmed. Update the app, or ask for access again.'
    if doc.state != rules.APPROVED:
        return
    try:
        signed, signature = str(key_proof or '').rsplit('.', 1)
        raw, data = presence_rules.signed_document(signed)
    except (ValueError, presence_rules.RuleError):
        refuse(wrong, 'key_proof_invalid')
    if (str(data.get('signup_id') or '') != str(signup_id) or not key_pk
            or str(data.get('key_pk') or '') != str(key_pk)):
        refuse(wrong, 'key_proof_invalid')
    if str(key_pk) in json.loads(doc.get('keys_before') or '[]'):
        refuse(wrong, 'key_proof_invalid')
    wait = 'Finishing the new phone\'s set-up. The app tries again by itself.'
    try:
        service = client(config())
        account = service.user(username(doc))
        record = service.app_key_record(account['pk'], key_pk) if account else None
    except (authentik.SigninServiceError, SignupError, frappe.ValidationError):
        quiet()
        refuse(wait, 'key_proof_wait')
    if not record:
        # Sixth review, 2: the sign-in service does not list the key yet (its record is written as the flow ends):
        # the app sends the proof again by itself.
        refuse(wait, 'key_proof_wait')
    try:
        proven = bool(record.get('kind') == 'phone' and record.get('public_key_spki')
                      and presence_rules.verify_signature({'spki': record['public_key_spki']}, KEY_PROOF, raw,
                                                          signature))
    except presence_rules.RuleError:
        proven = False
    if not proven:
        refuse(wrong, 'key_proof_invalid')
    doc.new_key = str(key_pk)
    doc.last_checked_at = None  # the enrolment is looked at in this same call
    save(doc)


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
    watched = open_watches(doc)
    if watched:
        # Fifth review, 1: while an undone new phone of the person is watched, a new key may be its late one; only the
        # key this request's phone proved (`prove_key`) is enrolled. The others go, but a key another phone confirmed
        # after that Undo proved, exactly as the watch spares it (sixth review, Q1).
        if not doc.get('new_key') or doc.new_key not in new:
            return False
        spared = {row.get('new_key') for undone in watched for row in confirmed_after_undo(undone)}
        others = [key for key in new if key != doc.new_key and key not in spared]
        new = [doc.new_key]
        # Fifth review, 2: the others are nobody's proven key; they go now, as the watch would have removed them.
        try:
            for key in others:
                service.delete_key(key)
        except authentik.SigninServiceError:
            quiet()
            log('Phone sign-up: an unproven key could not be removed at an enrolment')
            return False
        if others:
            end_access(erp_user(doc))  # sixth review, 1: nothing signed in with a removed key stays
            alert(doc.name + '-unproven-keys', 'A key enrolled after a new phone was undone was removed',
                  f'Sign-up request {doc.name} enrolled the key its phone proved; {len(others)} other new key(s) of '
                  'the app on the person\'s account, which no phone proved while an earlier new phone of theirs was '
                  'undone, were removed in the sign-in service. HR reviews it with the person.')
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
        from erpnext_drive_integrations.custom_hr import owner_recovery
        owner_recovery.enrolled(doc)   # P398: the administrators hear that the owner uses a new phone
        # P198: the old phone's sign-in is over, so the computers it was used for are signed out.
        try:
            from erpnext_drive_integrations.portal import phone_signout
            phone_signout.replaced(erp_user(doc))
        except Exception:  # noqa: BLE001 - the new phone is enrolled whatever follows from it here
            frappe.log_error(title='P198: the computers of a replaced phone')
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
    enrolments, remove invitations that could not be removed before, and stored photos no request names (P229). It
    runs while the feature is switched off too, so a waiting photo is still deleted on time."""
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
    try:
        watch_undone()
        frappe.db.commit()
    except Exception:  # noqa: BLE001 - tried again at the next sweep
        frappe.db.rollback()
        log('Phone sign-up: an undone new phone could not be checked for a late key')
    try:
        drop_undo_photos()
        frappe.db.commit()
    except Exception:  # noqa: BLE001 - tried again at the next sweep
        frappe.db.rollback()
        log('Phone sign-up: a photo past its Undo window could not be deleted')
    try:
        remove_orphans()
    except Exception:  # noqa: BLE001 - the next sweep tries again
        log('Phone sign-up: stored photos no request names could not be removed')
    try:
        close_moved()
    except Exception:  # noqa: BLE001 - tried again at the next sweep (reading the open items failed)
        frappe.db.rollback()
        log('Phone sign-up: the Inbox items of an ended Undo window could not be closed')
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
    from erpnext_drive_integrations.custom_hr import owner_recovery
    if doc.kind == rules.REKEY and owner_recovery.handles(erp_user(doc)):
        return []   # P398: the owner's new phone is nobody else's to refuse or undo (`owner_recovery.stop`)
    if doc.kind == rules.REKEY:
        # P172: the confirmer decides a re-key once its face matched; the admin may refuse it until it enrolled.
        # Nobody "approves" a re-key: `approve` refuses it.
        out = []
        if doc.state == rules.FACE_MATCHED and user in dict(rekey_confirmers(doc)):
            out = ['confirm_rekey', 'refuse']
        elif admin and doc.state in (rules.FACE_NEEDED, rules.FACE_MATCHED, rules.APPROVED):
            out = ['refuse']
        if undo_open(doc) and user in recorded_confirmers(doc):
            out.append('undo')  # P217 (S10): a new phone accepted at once, within its Undo window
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
    path = photo_path(doc.get('photo'))
    out['has_photo'] = may_see_photo(doc, out['actions']) and bool(path) and os.path.isfile(path)
    if (with_photo and out['has_photo'] and _on_key_phone()
            and _photo_view(doc, user, 'photo_detail_views_per_hour', strict=False)):
        # P229: kept in `detail` for the apps of today (a data URL), with the stream's own checks; `photo` streams it.
        # Over the hourly count, or when the view cannot be logged, `photo` is left out; the rest still answers.
        out['photo'] = photo_url(doc)
    out['undo_until'] = str(doc.rekey_undo_until) if doc.get('rekey_undo_until') else None
    return out


def may_see_photo(doc, actions_now):
    """Who sees the photo: the one who confirms the identity, while it waits for that; for a re-key, the one who
    confirms it, while its face matched (the straight photo); only while the request has not expired and the person
    is active (P229 review, 1). P217 (S10, O9): a new phone accepted at once, for its recorded confirmers during its Undo
    window (`undo`, which has its own time limit), also only while the person is active (owner, 12 December 2026)."""
    waiting = ((doc.state == rules.PENDING and 'confirm_identity' in actions_now)
               or (doc.state == rules.FACE_MATCHED and 'confirm_rekey' in actions_now))
    return (((waiting and now_datetime() <= get_datetime(doc.expires_at)) or 'undo' in actions_now)
            and person_active(doc))


def _on_key_phone():
    from erpnext_drive_integrations.custom_hr import presence, presence_rules
    return presence.request_device() == presence_rules.PHONE


def _photo_view(doc, user, limit='photo_views_per_hour', strict=True):
    """Every view of a photo: counted per person under its own setting (the stream and `detail` apart, P232) and
    written in the Access Log through Frappe's `make_access_log`, as the viewer (a deferred insert: the row appears
    when the scheduler flushes the queue). False, and no view, once the person is over the count this hour. When the
    log cannot be written, the stream fails closed (`strict`, the error goes up); `detail` (not strict) logs the error
    without the call's values and leaves the photo out, so the request still opens."""
    if not count('signup-' + limit, user, 3600, settings()[limit]):
        return False
    from frappe.core.doctype.access_log.access_log import make_access_log
    try:
        make_access_log(doctype=DOCTYPE, document=doc.name, method='phone_signup_photo', file_type='jpg')
    except Exception:  # noqa: BLE001 - no photo without its log; see the docstring
        if strict:
            raise
        log('Phone sign-up: a photo view could not be written in the Access Log')
        return False
    return True


def _open_photo(doc, user):
    """A view of the stream: as `_photo_view`, refused `rate_limited` over the count."""
    if not _photo_view(doc, user):
        refuse('Too many requests. Try again later.', 'rate_limited', _rate_error())
    return doc


def photo(name):
    """The request's photo, streamed (never a file address): on the key phone (`phone_only`), to whoever may see it
    (`may_see_photo`; `not_allowed`, the same for a request that does not exist); `no_photo` when its copy is gone.
    Not stored by the phone's web view or any cache (no-store), never read as anything but a JPEG (nosniff)."""
    from erpnext_drive_integrations.custom_hr import admin_tools
    user = require_user()
    admin_tools.require_phone()
    doc = frappe.get_doc(DOCTYPE, name) if isinstance(name, str) and name and frappe.db.exists(DOCTYPE, name) else None
    if doc is None or not may_see_photo(doc, actions(doc, user)):
        refuse('You cannot open this photo.', 'not_allowed', frappe.PermissionError)
    content = photo_content(doc)
    if not content:
        refuse('This request has no photo any more.', 'no_photo', frappe.DoesNotExistError)
    _open_photo(doc, user)
    from werkzeug.wrappers import Response
    response = Response(content, status=200, mimetype='image/jpeg')
    response.headers['Content-Disposition'] = 'inline; filename="photo.jpg"'
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Pragma'] = 'no-cache'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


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
    # P217 (S10): new phones accepted at once, while they may be undone.
    rows += [n for n in frappe.get_all(DOCTYPE, filters={'kind': rules.REKEY, 'rekey_confirmer_role': rules.AUTO,
                                                         'state': ['in', [rules.APPROVED, rules.ENROLLED]],
                                                         'rekey_undo_until': ['>', now_datetime()]},
                                       pluck='name', order_by='requested_at asc', limit=500) if n not in rows]
    items = []
    for name in rows:
        doc = frappe.get_doc(DOCTYPE, name)
        if doc.state in (rules.PENDING, rules.FACE_MATCHED) and not holds_role(user, ADMIN_ROLE) and user not in (
                doc.identity_checkers or '').split('\n'):
            continue
        if doc.state == rules.ENROLLED and not undo_open(doc):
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
    return item


def confirm_identity(name, check_code, id_document, phone_list_seen, version):
    """The project manager met the person, checked an original identity document, saw the phone's list of
    fingerprints and faces with the person (only their own), and typed in the code the person's phone shows."""
    # P172: verify only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(DOCTYPE, name)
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
    of_age(doc)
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
    presence.decides(DOCTYPE, name)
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
    of_age(doc)
    account = _account(doc)
    if not _enabled_user(account):
        refuse('This person has no account in the business system yet. Make one (the full mail address), then '
               'approve.', 'no_erp_user')
    return _grant(doc, user, account)


def _grant(doc, user, account, first_only=False):
    """The approval itself, by `user`: the sign-in service and the flow are checked, the person's keys noted, the
    request set Approved. `first_only` (the first admin's bootstrap): refused when the person already has a key of
    the app."""
    from erpnext_drive_integrations.custom_hr import owner_recovery
    if owner_recovery.handles(account):
        owner_recovery.refuse('owner_only')   # P398: a full sign-up is no way round the owner's own ways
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
            if _signin_administrator(existing, account):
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
    of_age(doc)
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


def supersede(doc, later=None):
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
        close(lock(name), rules.EXPIRED, f'Replaced by {doc.name}', later)


def refuse_request(name, reason, version):
    """A project manager refuses at the identity check; an admin at any step until the phone enrolled (an approved
    request's invitation is removed from the sign-in service first)."""
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(DOCTYPE, name)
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
    from erpnext_drive_integrations.custom_hr import owner_recovery
    if owner_recovery.handles(doc.get('account')):
        return []   # P398: nobody confirms the owner's new phone but the owner's own ways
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


def rekey_hours(values):
    """How long a re-key waits: the setting, and never less than getting ownership back needs (P398: a day for the votes
    or the code and the 24 hours after them), or whoever sets it to an hour closes those ways. The same for everyone,
    because the answer says when it ends and must not tell who the owner is."""
    from erpnext_drive_integrations.custom_hr import owner_rules
    return max(values['request_expiry_hours'], 2 * owner_rules.WAIT_HOURS)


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
    hours = rekey_hours(values)
    expires_epoch = int(time.time()) + hours * 3600
    signup_id = rules.make_signup_id(secret(), install_digest, expires_epoch, rekey=True)
    from erpnext_drive_integrations.custom_hr import owner_recovery
    person = owner_recovery.asked_by_mail(mail) or find_person(mail, number)
    user = person and (person.get('user') or (person.get('employee') and frappe.db.get_value(
        'Employee', person['employee'], 'user_id')))
    if person and person.get('employee') and _registered(person['employee']) and _enabled_user(user) and had_key(user):
        # P398: the owner's are counted, and the alert comes, but nobody keeps the owner out by asking or stopping often
        # (each phone and each address still has its own number).
        within = count('person', person['key'], 86400, values['requests_per_person_day'])
        if within or owner_recovery.handles(user):
            make_rekey(person, signup_id, install_digest, mail, number, why, version, hours, handshake.app_version())
        if not within:
            alert('person-limit', 'Phone sign-up requests for one person went over the day\'s limit',
                  'Someone asked for a phone sign-up or re-key for the same person more often than the setting allows '
                  'today. See the Phone Sign-up Request list.')
    answer = {'signup_id': signup_id, 'state': rules.APP_STATE[rules.FACE_NEEDED],
              'expires_at': _epoch_text(expires_epoch)}
    frappe.cache.set_value(key, json.dumps({'digest': digest, 'answer': answer}), expires_in_sec=hours * 3600)
    quiet()
    _pad(started)
    return answer


def make_rekey(person, signup_id, install_digest, mail, number, why, version, hours, app_version, extra=None):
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
            'rekey_reason': rules.REKEY_REASONS[why], **(extra or {})})
        doc.flags.signup_service = True
        doc.insert(ignore_permissions=True)
        from erpnext_drive_integrations.custom_hr import owner_recovery
        tell_person(doc, 'rekey_asked_owner' if owner_recovery.handles(user) else 'rekey_asked')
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
    if expires_epoch is None or not rules.is_rekey_id(signup_id):
        refuse('This re-key was not found. Ask for a new key again.', 'not_found', frappe.DoesNotExistError)
    digest = rules.signup_hash(signup_id)
    name = frappe.db.get_value(DOCTYPE, {'signup_hash': digest}, 'name')
    doc = lock(name) if name else None
    if doc is not None and not secrets.compare_digest(str(doc.install_hash or ''), install_digest):
        doc = None
    if time.time() > expires_epoch:
        # P398: only the owner's own request may outlive the time written in its ID, while its 24 hours run
        # (`owner_recovery._in_a_day`).
        from erpnext_drive_integrations.custom_hr import owner_recovery
        if doc is None or now_datetime() > get_datetime(doc.expires_at) or not owner_recovery.handles(doc.get('account')):
            refuse('This re-key was not found. Ask for a new key again.', 'not_found', frappe.DoesNotExistError)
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
    content = rules.content_digest({'signup_id': signup_id, 'nonce': nonce,
                                    'photo': hashlib.sha256(str(photo or '').encode()).hexdigest(),
                                    'cue_photo': hashlib.sha256(str(cue_photo or '').encode()).hexdigest()})
    key = rules.repeat_key(secret(), install_digest, 'rekey-face:' + request_id)
    kept = frappe.cache.get_value(key)
    if kept:
        kept = json.loads(kept) if isinstance(kept, str) else kept
        if 'digest' not in kept:  # kept before the digest was (gone after `request_expiry_hours`): not compared
            kept = {'digest': content, 'answer': kept}
        _pad(started)
        # Before the cue and the counts, so a mismatch spends neither. Only a passed check is kept, so this tells
        # nothing that check's own answer did not.
        if kept['digest'] != content:
            refuse(request_log.MISMATCH, 'request_id_mismatch')
        return dict(kept['answer'], repeated=True)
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
        over = doc is not None and not count('rekey-face', doc.employee, FACE_TRIES_DAY,
                                             values['rekey_face_tries_day'])
        # P398: for the owner the number per request stands, not the one per person: whoever knows their address could
        # use it up every day, and a face alone gives the owner's account nothing (owner_recovery.py asks for more).
        from erpnext_drive_integrations.custom_hr import owner_recovery
        person_over = over and not owner_recovery.handles(erp_user(doc))
        templates = _registration(model, doc.employee) if doc is not None else []
        line = rules.rekey_line(values['rekey_match_percent'], limits['match'])
        score = cue_score = 0.0
        if templates:
            score = face.worker_score(face.normalise(front_unit, len(templates[0])), templates)
            cue_score = face.worker_score(face.normalise(cue_unit, len(templates[0])), templates)
        if over and not person_over:
            alert(doc.name + '-face-tries', 'A phone re-key failed its face check too often today',
                  f'Re-key {doc.name}: more face checks for this person today than the setting allows.')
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
    owners = owner_recovery.face_matched(doc)   # P398: the owner's new phone waits for the owner's own ways, for nobody else
    found = rekey_confirmers(doc)
    doc.identity_checkers = '\n'.join(u for u, _ in rekey_confirmers(doc, fallback=True))
    doc.checker_role = found[0][1] if found else None
    # P217 (S10, Q26): a re-key started from a fresh passkey sign-in on the new phone is accepted at once when its face
    # matched at the automatic line and its sign-in counts (O5), and there is someone to undo it; otherwise it waits
    # for the project manager, as before.
    review, accepted = None, False
    if doc.get('rekey_signed_in') and not owners:
        try:
            amr = json.loads(doc.get('signin_amr') or '[]')
        except ValueError:
            amr = []
        auto_line = max(values['rekey_auto_match_percent'] / 100, line)
        review = rules.auto_problem(bool(values['rekey_auto']), score, auto_line,
                                    rules.passkey_counts(values['rekey_auto_passkey'], amr),
                                    undone_recently(doc, values['rekey_auto_cooldown_days']))
        accepted = review is None and bool(found) and _accept_at_once(doc, values)
    save(doc)
    settle(doc)
    # The straight photo, private: for the confirmer's eyes only, deleted at the decision or expiry; after an accept
    # at once, at the end of its Undo window (O9).
    if not owners:   # nobody looks at it
        keep_photo(doc, front, photo_file_name())
    if owners:
        pass   # the phone goes on with the owner's own calls (custom_hr/owner_api.py)
    elif accepted:
        supersede(doc)
        tell_person(doc, 'rekey_confirmed')
        tell_moved(recorded_confirmers(doc), doc)
    elif found:
        tell(_first_confirmers(found), doc)
    else:
        alert(doc.name, 'A phone re-key has nobody to confirm it',
              f'Re-key {doc.name} passed the face check, but there is no project manager, line manager or HR Head '
              'who is not the person. Name one, or refuse it.')
    count_rekeys(doc, values)
    state = (rules.APP_STATE[rules.APPROVED] if accepted else rules.FACE_MISMATCH_REVIEW if review == 'face'
             else rules.APP_STATE[rules.FACE_MATCHED])
    answer = {'signup_id': signup_id, 'state': state}
    frappe.cache.set_value(key, json.dumps({'digest': content, 'answer': answer}),
                           expires_in_sec=rekey_hours(values) * 3600)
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
    presence.decides(DOCTYPE, name)
    presence.guard('approve')
    user = require_user()
    doc = lock(name)
    if doc.kind != rules.REKEY:
        refuse('This is not a re-key.', 'not_allowed', frappe.PermissionError)
    person = erp_user(doc)
    if person and presence.suspended(person):  # P172: HR lifts a suspension before a new key is made
        refuse("This person's key is suspended. Only HR decides this.", 'key_suspended',
               frappe.PermissionError)
    _current(doc, version, (rules.FACE_MATCHED,))
    _not_own(doc, user)
    if not doc.get('face_passed_at'):
        _too_late('decided', doc)
    role = dict(rekey_confirmers(doc)).get(user)
    if not role:
        refuse('Only the person\'s project manager (or their line manager or the HR Head) confirms a re-key.',
               'not_allowed', frappe.PermissionError)
    _approve_rekey(doc, user, role)
    drop_photo(doc)
    save(doc)
    settle(doc)
    supersede(doc)
    tell_person(doc, 'rekey_confirmed')
    return {'code': 'done', 'name': doc.name, 'state': doc.state, 'kind': doc.kind, 'account': doc.account,
            'confirmer_role': role, 'version': rules.stamp(doc.modified),
            'invitation_expires_at': str(doc.invitation_expires_at)}


def _signin_administrator(existing, account):
    """An administrator of the sign-in service. After the move to `custom_hr/full_rights` nobody has full rights there in daily work: then
    the administrators' group there and this system's own list say it."""
    from erpnext_drive_integrations.custom_hr import full_rights, signin_service
    named = any(group.get('name') == signin_service.ADMIN_GROUP for group in existing.get('groups_obj') or ())
    return bool(existing.get('is_superuser') or named or full_rights.administers(account))


SIGNIN_ADMIN = "An administrator's phone key is issued by a sign-in administrator, not here."


def _may_have_key(existing, account):
    """Refuses a re-key for who has no active account there, or administers the sign-in service."""
    if not existing or existing.get('is_active') is False:
        refuse('This person has no active account in the sign-in service. Ask the admin to check it.',
               'no_signin_account')
    if _signin_administrator(existing, account):
        refuse(SIGNIN_ADMIN, 'signin_admin_account', frappe.PermissionError)


def before_rekey(account):
    """What `_approve_rekey` asks about the account, long before it. Without an answer of the sign-in service only what is known here counts;
    so too when it shows us nobody at all, because then it is our own account there that may see nobody."""
    from erpnext_drive_integrations.custom_hr import administrators, full_rights
    if full_rights.administers(account):
        refuse(SIGNIN_ADMIN, 'signin_admin_account', frappe.PermissionError)
    try:
        existing = client(config()).user(account.lower())
    except (authentik.SigninServiceError, frappe.ValidationError):
        quiet()
        return
    if existing or administrators._sees_somebody(account):
        _may_have_key(existing, account)


def signin_administrator(account):
    """The same question long before an approval: True, False, or None when the sign-in service cannot be asked."""
    from erpnext_drive_integrations.custom_hr import full_rights, signin_service
    if full_rights.administers(account):
        return True
    try:
        return bool(_signin_administrator(signin_service.account(account), account))
    except signin_service.NoAccount:
        return False
    except (signin_service.Unavailable, authentik.SigninServiceError, frappe.ValidationError):
        quiet()
        return None


def _approve_rekey(doc, user, role):
    """The checks and the approval of a re-key whose face matched, for the confirmer's `confirm_rekey` and for the
    server's own accept of a new phone (P217, S10: `user` None, `role` auto). Nothing on the request changes until
    every check has passed: the sign-in service is checked and the person's keys are noted; the invitation is made at
    the app's next `status`, marked as a re-key."""
    from erpnext_drive_integrations.custom_hr import owner_recovery
    if role != owner_recovery.CONFIRMED_BY and owner_recovery.handles(doc.get('account')):
        owner_recovery.refuse('owner_only')   # P398: the owner's new phone is accepted by the owner's own ways only
    if not had_key(doc.get('account')):
        refuse('This person never had a phone key: the first key goes through the full sign-up.', 'not_allowed',
               frappe.PermissionError)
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
        _may_have_key(existing, doc.account)
        before = rules.mobile_keys(service.keys(existing['pk']), cfg['aaguid'])
    except authentik.SigninServiceError as error:
        refuse(f'The sign-in service could not be used: {error}', 'signin_service_error')
    except SignupError as error:
        refuse_error(error)
    doc.keys_before = json.dumps(before)
    doc.state = rules.APPROVED
    doc.rekey_confirmed_by, doc.rekey_confirmer_role, doc.rekey_confirmed_at = user, role, now_datetime()
    doc.invitation_expires_at = add_to_date(now_datetime(), hours=hours)
    doc.invitation_expires_utc = _epoch_text(time.time() + hours * 3600)
    doc.link_handed_at = doc.last_checked_at = doc.link_refetched_at = None


# ---------- 5. a new phone accepted at once (P217, S10; Q26) ----------
# The person signs in on the new phone with a passkey and starts the re-key from that signed-in session
# (`rekey_start`, the session's own person: no lookup by mail or mobile). The face check is the same (`rekey_cue`,
# `rekey_face`); a match at the automatic line approves it at once, recorded as confirmed by `auto`, and the
# confirmers are told (no name) that a person moved to a new phone, with Undo for `rekey_undo_hours`. Anything less
# waits for the project manager, as before.

def undo_open(doc):
    """Whether this new phone was accepted at once and may still be undone."""
    until = doc.get('rekey_undo_until')
    return (doc.get('kind') == rules.REKEY and doc.get('rekey_confirmer_role') == rules.AUTO and bool(until)
            and doc.get('state') in (rules.APPROVED, rules.ENROLLED) and now_datetime() <= get_datetime(until))


def recorded_confirmers(doc):
    """Who may undo it: the confirmers recorded at its face check (everyone who may ever confirm it)."""
    return {u for u in str(doc.get('identity_checkers') or '').split('\n') if u}


def _sign_in():
    """(auth_time, amr) of this request's passkey sign-in, from the sign-in registry's own record of it: for the app's
    token, the browser sign-in it came from (portal.mobile's binding: its browser and sign-in session); for a browser,
    its own session. None, so no proof, when there is no such record, it was revoked or ended, or it is someone
    else's."""
    from erpnext_drive_integrations.portal import mobile, sso
    user = frappe.session.user
    try:
        binding = mobile.token_binding_now()
        if binding is not None:
            with sso.registry() as db:
                row = db.execute('SELECT s.*, b.revoked FROM sessions s JOIN browsers b ON b.id=s.browser WHERE '
                                 's.site=? AND s.browser=? AND s.oidc_sid=? ORDER BY s.created DESC LIMIT 1',
                                 (frappe.local.site, binding['browser'], binding['oidc_sid'])).fetchone()
        else:
            row = sso.current_record()
        if row is None or row['user'] != user or sso.revoked(row):
            return None
    except Exception:  # noqa: BLE001 - no registry: no proof of a sign-in
        quiet()
        return None
    keys = row.keys()
    at = int(row['auth_time']) if 'auth_time' in keys and row['auth_time'] else int(row['created'])
    try:
        amr = json.loads(row['amr']) if 'amr' in keys and row['amr'] else []
    except ValueError:
        amr = []
    return at, amr if isinstance(amr, list) else []


def rekey_start(reason=None, install_id=None, request_id=None):
    """The new phone's re-key, started from its own fresh passkey sign-in. Answers {signup_id, state: face_needed,
    expires_at}; then `rekey_cue` and `rekey_face` as for `rekey_request`. Refused for a sign-in older than
    `rekey_signin_minutes`, a suspended key, an admin account, a person who never had a key or has no registered
    face, or an inactive person."""
    crash.require_feature()
    user = require_user()
    from erpnext_drive_integrations.custom_hr import handshake, presence, request_log
    values = settings()
    try:
        install = rules.install_id(install_id)
        why = rules.rekey_reason(reason)
    except SignupError as error:
        refuse_error(error)
    request_id = request_log.clean(request_log.given(request_id))
    if not request_id:
        refuse(request_log.NEEDED, 'request_id_needed')
    if not values['rekey_auto']:
        refuse('A new phone is confirmed by your project manager here. Ask for a new key from the start screen.',
               'rekey_auto_off')
    install_digest = rules.install_hash(install)

    def start():
        limited('install', install_digest, 86400, values['requests_per_install_day'])
        signed_in = _sign_in()
        if signed_in is None or not rules.signin_fresh(signed_in[0], int(time.time()), values['rekey_signin_minutes']):
            refuse('Sign in again with your passkey on this phone, then start at once.', 'signin_too_old',
                   frappe.AuthenticationError)
        if presence.suspended(user):
            refuse('Your sign-in key is suspended. HR will contact you.', 'key_suspended',
                   frappe.PermissionError)
        if holds_role(user, ADMIN_ROLE):
            refuse("An administrator's new phone is confirmed in person.", 'signin_admin_account',
                   frappe.PermissionError)
        employee = _user_employee(user)
        if not _enabled_user(user) or not employee:
            refuse('This account is no longer active.', 'person_inactive')
        if not had_key(user) or not _registered(employee):
            refuse('A first phone key goes through the full sign-up.', 'not_allowed', frappe.PermissionError)
        from erpnext_drive_integrations.custom_hr import owner_recovery
        if not count('person', rules.person_key(user, employee), 86400, values['requests_per_person_day']) \
                and not owner_recovery.handles(user):
            refuse('Too many requests. Try again later.', 'rate_limited', _rate_error())
        hours = rekey_hours(values)
        expires_epoch = int(time.time()) + hours * 3600
        signup_id = rules.make_signup_id(secret(), install_digest, expires_epoch, rekey=True)
        row = frappe.db.get_value('User', user, ['email', 'mobile_no'], as_dict=True) or {}
        doc = make_rekey({'user': user, 'employee': employee}, signup_id, install_digest, row.get('email') or user,
                         row.get('mobile_no'), why, None, hours, handshake.app_version(),
                         extra={'rekey_signed_in': 1, 'signin_amr': json.dumps(signed_in[1])[:140],
                                'rekey_signin_way': rules.signin_way(signed_in[1])})
        if doc is None:
            refuse('A new key cannot be asked for right now. Try again later.', 'rekey_not_available')
        return {'signup_id': signup_id, 'state': rules.APP_STATE[rules.FACE_NEEDED],
                'expires_at': _epoch_text(expires_epoch)}
    return request_log.once('signup_rekey_start', request_id, start, content={'reason': reason, 'install': install_digest})


def _accept_at_once(doc, values):
    """The server's own accept of a new phone whose face matched at the automatic line; False (and nothing changed)
    when a check refuses it, so it waits for the project manager instead."""
    from erpnext_drive_integrations.custom_hr import presence
    person = erp_user(doc)
    if person and presence.suspended(person):
        return False
    try:
        _approve_rekey(doc, None, rules.AUTO)
    except (frappe.ValidationError, frappe.PermissionError):
        frappe.clear_messages()
        response = getattr(frappe.local, 'response', None)
        if isinstance(response, dict):
            response.pop('code', None)
        log('Phone re-key: a new phone could not be accepted at once')
        return False
    doc.rekey_undo_until = add_to_date(now_datetime(), hours=values['rekey_undo_hours'])
    return True


def undone_recently(doc, days):
    """Whether a new phone of this person was undone within `days` (S8): then the next one waits for the project
    manager."""
    person = erp_user(doc)
    return bool(person) and bool(frappe.get_all(DOCTYPE, filters={
        'kind': rules.REKEY, 'state': rules.UNDONE, 'account': person,
        'undone_at': ['>=', add_to_date(now_datetime(), days=-int(days))]}, pluck='name', limit=1))


def tell_moved(users, doc):
    """P230 (owner, 12 December 2026): every recorded confirmer (project managers, line manager, HR Heads; never the
    admin as such) gets the new phone in their Inbox, a decision (`decide`, reason `verify`) whose push carries no
    name or other data (the phone writes the text; the app shows the request after the fingerprint), with Undo in
    the app. It stays open for the Undo window (`settle`); the Undo or the window's end (`close_moved`) closes it."""
    notices, notice_rules = _notices()
    if not (notices and users):
        return
    try:
        notices.notify(sorted(users), notice_rules.DECIDE, DOCTYPE, doc.name, reason='verify', state=doc.state)
    except Exception:  # noqa: BLE001 - telling never fails the accept
        quiet()
        log('Phone re-key: a confirmer could not be told of a new phone')


def close_moved():
    """With the sweep (P230): the Inbox items of new phones whose Undo window ended are closed. Only requests that
    still have an open item are read, so a repeat sweep finds nothing to do."""
    notices, _ = _notices()
    if not notices:
        return 0
    names = set(frappe.get_all(notices.RECORD, filters={'reference_doctype': DOCTYPE, 'open_key': ['is', 'set']},
                               pluck='reference_name'))
    closed = 0
    for name in sorted(names):
        try:
            if not frappe.db.exists(DOCTYPE, name):
                notices.resolve(DOCTYPE, name, None)  # the request is gone: nothing waits on it
                closed += 1
            else:
                doc = frappe.get_doc(DOCTYPE, name)
                if doc.get('rekey_undo_until') and doc.state not in rules.OPEN and not undo_open(doc):
                    settle(doc)
                    closed += 1
            frappe.db.commit()
        except Exception:  # noqa: BLE001 - one request never stops the others; tried again at the next sweep
            frappe.db.rollback()
            log('Phone sign-up: the Inbox items of an ended Undo window could not be closed')
    return closed


def rekey_undo(name, reason):
    """A confirmer undoes a new phone accepted at once, within `rekey_undo_hours` (O7, owner's agent, 10 December
    2026): the new key is deleted at the sign-in service (or its invitation removed), every session and the send-only
    token of the person end, the request is marked Undone and HR is alerted. Suspending the person stays HR's own
    choice. The old phone's key is not brought back (O8). A signed decision (presence.guard)."""
    from erpnext_drive_integrations.custom_hr import presence
    from erpnext_drive_integrations.custom_hr import presence_rules
    presence.decides(DOCTYPE, name, protective=True)  # fifth review, Q: an Undo only takes access away
    presence.guard('approve')
    user = require_user()
    doc = lock(name)
    if doc.kind != rules.REKEY or doc.get('rekey_confirmer_role') != rules.AUTO:
        refuse('Only a new phone accepted at once can be undone.', 'not_allowed', frappe.PermissionError)
    _not_own(doc, user)
    from erpnext_drive_integrations.custom_hr import owner_recovery
    if owner_recovery.handles(erp_user(doc)):
        owner_recovery.refuse('owner_only')   # P398
    if user not in recorded_confirmers(doc):
        refuse('Only the person\'s project manager (or their line manager or the HR Head) undoes a new phone.',
               'not_allowed', frappe.PermissionError)
    if doc.state not in (rules.APPROVED, rules.ENROLLED):
        _too_late('decided', doc)
    if not undo_open(doc):
        refuse('The time to undo this new phone is over. HR can suspend the key instead.', 'undo_window_over')
    if presence_rules.reason_problem(reason):
        refuse('Say why (at least 5 characters).', 'reason_needed')
    # The invitation first, so it cannot be used from now on ("already used" counts as removed), then every key of the
    # app the person did not have at the approval: the new phone may have enrolled while the request still says
    # Approved (B1). Nothing is changed here when the keys cannot be listed.
    if doc.state == rules.APPROVED and not remove_invitation(doc):
        refuse('The new phone\'s invitation could not be removed yet. Try again in a moment.', 'signin_service_error')
    try:
        removed = len(remove_new_keys(doc))
    except (authentik.SigninServiceError, SignupError, frappe.ValidationError) as error:
        quiet()
        refuse(f'The sign-in service could not be used: {error}', 'signin_service_error')
    person = erp_user(doc)
    signin_ended = end_access(person)
    doc.state, doc.undone_by, doc.undone_at = rules.UNDONE, user, now_datetime()
    doc.undo_reason = str(reason).strip()
    drop_photo(doc)
    save(doc)
    settle(doc)
    try:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'rekey-undo: {doc.name}', 'content':
                        f'A new phone accepted at once was undone by {user}: {doc.undo_reason}', 'status': 'Success',
                        'user': user, 'reference_doctype': DOCTYPE, 'reference_name': doc.name}).insert(
            ignore_permissions=True)
    except Exception:  # noqa: BLE001 - the record never stops the undo; the error log keeps that it failed
        log('Phone re-key: an undo could not be recorded')
    title = 'A new phone was undone: please review it with the person'
    for hr in _hr_heads():
        try:
            frappe.get_doc(dict(doctype='Notification Log', subject=title, for_user=hr, type='Alert',
                                document_type=DOCTYPE, document_name=doc.name)).insert(ignore_permissions=True)
        except Exception:  # noqa: BLE001
            quiet()
            log('Phone re-key: HR could not be told of an undo')
    watch = watch_until(doc, settings())
    alert(doc.name + '-undone', 'A new phone accepted at once was undone',
          f'Re-key {doc.name} was undone by a confirmer. Its invitation and the {removed} new key(s) found now were '
          'removed and the person\'s sessions ended. An enrolment already under way could still add a key: the ERP '
          f'keeps looking and removes it until {watch:%d %b %Y %H:%M}, and alerts you if it finds one. HR reviews it '
          'with the person and decides whether to suspend the key.')
    tell_person(doc, 'rekey_undone')
    return {'code': 'done', 'name': doc.name, 'state': doc.state, 'keys_removed': removed,
            'signin_sessions_ended': signin_ended}


def remove_new_keys(doc, spare=(), keep=None):
    """Delete every key of the app on the person's account that was not there at the approval (`keys_before`), but
    those in `spare` and those `keep(key)` leaves for now, and answer the keys deleted. Raises SigninServiceError when
    the keys cannot be listed or one cannot be deleted."""
    cfg = config()
    service = client(cfg)
    account = service.user(username(doc))
    if not account:
        return []
    before = set(json.loads(doc.get('keys_before') or '[]'))
    new = [key for key in rules.mobile_keys(service.keys(account['pk']), cfg['aaguid'])
           if key not in before and key not in set(spare) and not (keep and keep(key))]
    for key in new:
        service.delete_key(key)
    return new


def end_access(person):
    """Sixth review, 1: after a key of the person was removed, nothing signed in with it stays: the cached phone key
    is forgotten, every ERP session, app token and the send-only token end, and the person's sessions at the sign-in
    service (M4). A proper phone signs in again by itself with its own passkey. Answers whether the sign-in service's
    sessions ended."""
    from erpnext_drive_integrations.custom_hr import presence, signin_service
    signin_service.forget_key(person)
    # Seventh review, 4: a worker that read the key before the deletion was committed could cache it again; it is
    # forgotten once more after the commit.
    after_commit = getattr(frappe.db, 'after_commit', None)
    if after_commit is not None and hasattr(after_commit, 'add'):
        after_commit.add(lambda: signin_service.forget_key(person))
    presence.end_all_sessions(person)  # ERP sessions, app tokens and the send-only token
    return end_signin_sessions(person)


def end_signin_sessions(user):
    """The person's every session at the sign-in service ends (M4), so the new phone cannot sign in to the ERP again
    from it. False, and the admin is alerted, when the sign-in service could not do it, or listed no session of the
    person at all (Q2: then it is not known that the new phone's session was among them)."""
    from erpnext_drive_integrations.custom_hr import signin_service
    from erpnext_drive_integrations.portal import phone_signout
    try:
        listed = signin_service.session_names(user)
    except signin_service.Unavailable:
        listed = None
    # P198: with what they opened (Drive, mail, chat), the undone phone's too. What is left is asked for again every minute; the
    # sessions themselves end now all the same.
    ended = phone_signout.safely(phone_signout.end_everything, user)
    try:
        if not ended or listed is None:
            signin_service.end_all_signin_sessions(user)
            raise signin_service.Unavailable('What the sessions opened did not end yet.')
        if listed:
            return True
        alert('rekey-undo-sessions-' + str(user), 'The sign-in service listed no session of an undone new phone',
              'A new phone was undone and its key removed, but the sign-in service listed no session of the person, '
              'so it is not known that the new phone\'s session ended. Check the person\'s Sessions tab there.')
        return False
    except signin_service.Unavailable:
        quiet()
        alert('rekey-undo-sessions-' + str(user), 'The sign-in service sessions of an undone new phone did not end',
              'A new phone was undone and its key removed, but the sign-in service could not end the person\'s '
              'sessions. End them there (the person\'s Sessions tab).')
        return False


def first_seen(key):
    """When the ERP first saw this new key (kept in the cache; a lost mark starts again now, which only waits
    longer)."""
    mark = f'p217:new-key-seen:{key}'
    first = frappe.cache.get_value(mark)
    if not first:
        first = now_datetime().isoformat()
        frappe.cache.set_value(mark, first, expires_in_sec=7 * 24 * 3600)
    return get_datetime(first)


def taken_back(**filters):
    """The re-keys whose phone may still finish an enrolment it had begun: the undone ones, and the owner's own that was stopped after its
    acceptance (P398, `owner_recovery.stop`). A key that comes of one counts for nothing here and is removed."""
    from erpnext_drive_integrations.custom_hr import owner_recovery
    return [name for state in ({'state': rules.UNDONE}, {'state': rules.REFUSED, 'refused_in_state': rules.APPROVED,
                                                         'rekey_confirmer_role': owner_recovery.CONFIRMED_BY})
            for name in frappe.get_all(DOCTYPE, filters={'kind': rules.REKEY, **state, **filters}, pluck='name') or []]


def taken_back_at(doc):
    return doc.get('undone_at') or (doc.get('refused_at') if doc.get('state') == rules.REFUSED else None)


def watch_until(doc, values):
    """Until when an undone re-key is watched for a late key (M2): its invitation's end (or the Undo, when it had none)
    plus `rekey_undo_watch_hours`. Seventh review, Q1: the watch may close while it still spares a proven key, and an
    undone phone's late key cannot appear after that: its invitation was removed at the Undo, so only an enrolment
    flow already opened before could still add a key, and that flow lives at most the sign-in service's flow session
    lifetime, which `rekey_undo_watch_hours` is set to (24 by default, after the invitation's end, itself at most
    `invitation_valid_hours` after the approval)."""
    end = doc.get('invitation_expires_at') or taken_back_at(doc)
    end = get_datetime(end) if end else now_datetime()
    return add_to_date(end, hours=values['rekey_undo_watch_hours'])


def confirmed_moment(row):
    return row.get('rekey_confirmed_at') if row.get('kind') == rules.REKEY else row.get('approved_at')


def watch_open(doc, values):
    """Whether an undone re-key is still watched: inside `watch_until`, or longer while a later new phone that a person
    confirmed inside it has not enrolled or expired yet (fifth review, 2)."""
    end = watch_until(doc, values)
    if now_datetime() <= end:
        return True
    return any(row.get('state') == rules.APPROVED and get_datetime(confirmed_moment(row)) <= end
               for row in confirmed_after_undo(doc))


def confirmed_after_undo(doc):
    """The person's later requests that a person (never the accept-at-once path) approved or confirmed after this
    Undo (fourth review, 1): only their keys are proper ones."""
    person, undone = erp_user(doc), taken_back_at(doc)
    if not person or not undone:
        return []
    found = []
    for row in frappe.get_all(DOCTYPE, filters={'account': person, 'name': ['!=', doc.name],
                                                'state': ['in', [rules.APPROVED, rules.ENROLLED]]},
                              fields=['name', 'state', 'kind', 'rekey_confirmer_role', 'rekey_confirmed_at',
                                      'approved_by', 'approved_at', 'new_key', 'link_handed_at']):
        if row.get('kind') == rules.REKEY:
            by_person = row.get('rekey_confirmer_role') not in (None, '', rules.AUTO)
        else:
            by_person = bool(row.get('approved_by'))
        at = confirmed_moment(row)
        if by_person and at and get_datetime(at) > get_datetime(undone):
            found.append(row)
    return found


def open_watches(doc):
    """The person's other requests that were undone and are still watched for a late key."""
    person = erp_user(doc)
    return watches_of(person, doc.name) if person else []


def watches_of(person, other_than=None):
    values = settings()
    names = taken_back(account=person)
    found = [frappe.get_doc(DOCTYPE, name) for name in names if name != other_than]
    return [undone for undone in found if watch_open(undone, values)]


def undone_watch_open(doc):
    """Whether another request of this person was undone and is still watched for a late key."""
    return bool(open_watches(doc))


def key_on_hold(user, key_pk):
    """Sixth review, 1: while an undone new phone of the person is watched, a new key that no phone confirmed since
    proved signs nothing (no check-in, no decision); the sign-in service's phone key is refused. Anything that cannot
    be checked holds the key too, which touches only a person with an undone new phone."""
    try:
        if not taken_back(account=user):
            return False
        for undone in watches_of(user):
            before = set(json.loads(undone.get('keys_before') or '[]'))
            proven = {row.get('new_key') for row in confirmed_after_undo(undone) if row.get('new_key')}
            if str(key_pk) not in before and str(key_pk) not in proven:
                return True
        return False
    except Exception:  # noqa: BLE001 - fail closed, for this person only
        log('Phone sign-up: a phone key could not be checked against an undone new phone')
        return True


def watch_undone(**only):
    """Every sweep, and for one request (`name`) right after the owner's was stopped (M2): an undone re-key still
    watched (`watch_open`) has every key of the app not there at its approval removed, so an enrolment that was under way at the Undo keeps nothing; the admin is told of each one
    removed. Fifth review, 2: spared are only the keys proven by a later new phone that a person confirmed after the
    Undo (`prove_key`); while such a phone still waits, a key it may yet prove is left `rekey_prove_minutes`."""
    values = settings()
    # A watch lasts its hours past the invitation's end, and longer while a phone confirmed inside it waits for its
    # own invitation (at most `invitation_valid_hours`).
    since = add_to_date(now_datetime(), hours=-(values['rekey_undo_watch_hours'] + values['invitation_valid_hours']))
    names = taken_back(invitation_expires_at=['>=', since], **only)
    for name in names:
        doc = frappe.get_doc(DOCTYPE, name)
        if not watch_open(doc, values):
            continue
        confirmed = confirmed_after_undo(doc)
        for row in confirmed:
            if row.get('state') == rules.APPROVED:
                # Seventh review, 2: a waiting phone's proof may land while the watch runs; its state and proven key
                # are read under its lock, before any key is deleted.
                locked = lock(row['name'])
                row['state'], row['new_key'] = locked.state, locked.get('new_key')
        # Sixth review, 1: only a key first seen after a waiting phone got its link can be its own; only that one is
        # left for its proof, `rekey_prove_minutes` at most.
        handed = [get_datetime(row['link_handed_at']) for row in confirmed
                  if row.get('state') == rules.APPROVED and row.get('link_handed_at')]
        since = min(handed) if handed else None
        minutes = values['rekey_prove_minutes']

        def may_be_theirs(key):
            seen = first_seen(key)
            return since is not None and seen >= since and now_datetime() < add_to_date(seen, minutes=minutes)
        try:
            removed = remove_new_keys(doc, {row.get('new_key') for row in confirmed if row.get('new_key')},
                                      may_be_theirs)
        except (authentik.SigninServiceError, SignupError, frappe.ValidationError):
            quiet()
            log('Phone sign-up: an undone new phone could not be checked for a late key')
            continue
        if not removed:
            continue
        end_access(erp_user(doc))
        alert(doc.name + '-late-key', 'A key enrolled after a new phone was undone was removed',
              f'Re-key {doc.name} was undone, but {len(removed)} new key(s) of the app appeared on the person\'s '
              'account that no new phone confirmed since proved to be its own; they were removed in the sign-in '
              'service and the person\'s sessions ended. HR reviews it with the person.')
        if since is not None and any(first_seen(key) >= since for key in removed):
            # Sixth review, 2: a key that may have been the waiting phone's went unproven: that request ends, so the
            # app shows it expired and the person asks again, never a request that stays Approved for nothing.
            for row in confirmed:
                if row.get('state') == rules.APPROVED and row.get('link_handed_at'):
                    waiting = lock(row['name'])
                    # Seventh review, 2: read again under the lock; a proof or an enrolment that came meanwhile wins.
                    if waiting.state != rules.APPROVED or waiting.get('new_key'):
                        continue
                    close(waiting, rules.EXPIRED, 'The new phone did not prove its key in time')
                    alert(row['name'] + '-not-proved', 'A new phone did not prove its key in time',
                          f'Sign-up request {row["name"]} got its link while an earlier new phone of the person was '
                          'undone, but no key on the account was proved to be its own in time. The key was removed '
                          'and the request closed as expired; the person asks again on the phone.')
    return len(names)


def drop_undo_photos():
    """The front photo of a new phone accepted at once is kept privately for its Undo window only (O9), then deleted."""
    names = frappe.get_all(DOCTYPE, filters={'rekey_undo_until': ['<', now_datetime()], 'photo': ['is', 'set']},
                           pluck='name')
    for name in names:
        doc = lock(name)
        drop_photo(doc)
        save(doc)
    return len(names)
