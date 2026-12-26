"""Getting ownership back (P398). **Kept for now only:** the owner will have this designed anew, so it is one module
behind narrow doors; nothing else knows how it works.

It never names anybody the owner. It only gives the owner's *own* account a new phone key: the owner record (user and
sign-in subject) is not touched, the request it works on must be a re-key of that very account and its pinned employee
record, and the link goes only to the phone that asked. So there is no way through it to another person.

The new phone asks as every person with a new phone does (`phone_app/signup.py`: `rekey_request`, `rekey_cue`,
`rekey_face`): the server's own cue, both photos live, matched against the registered face. For the owner's account
nobody confirms that request (no project manager, no automatic accept, no full sign-up). Instead, in this order:

1. **the old phone** (`by_old_phone`): signed by its key; at once;
2. **the master password** (`by_password`): then 24 hours (owner, 26 December 2026; it was at once before); five wrong ones
   close it for an hour;
3. **a code to the recovery email** (`send_code`, `by_code`): then 24 hours;
4. **a vote** (`ask_vote`, `vote`): at least 3 of 4 of the other administrators, rounded up, paused ones counted in the
   total; then 24 hours;
5. full access to the server (`ownership.take_from_server`, bench).

During the 24 hours all administrators, the old phone and the recovery email are told, and the old phone or any
administrator stops it (`stop`). Every step needs the owner's own face check on the server not older than an hour
(`FACE_FRESH_MINUTES`); at the end of the 24 hours the phone does it again. The registered face counts only as the
owner accepted it (`keep_face`, `accept_face`): one changed since, by whomever, makes every step `face_not_usable`.
Administrators never learn that a master password exists: no notice, answer, log row or screen of theirs names it.

Doors: `face_matched`, `handles`, `enrolled` (called by signup.py), `cancel`, `keep_face`, `face_ready`, `guard_face`,
`guard_employee` (called by ownership.py, face_service.py and hooks), and the calls in `owner_api.py`.
"""
import datetime
import json

import frappe

from erpnext_drive_integrations.custom_hr import owner_rules as rules
from erpnext_drive_integrations.custom_hr import ownership

ENROLMENT = 'Field Face Enrolment'
REQUEST = 'Phone Sign-up Request'
BY_PHONE, BY_PASSWORD, BY_MAIL, BY_VOTE = 'old_phone', 'master_password', 'recovery_email', 'vote'
AT_ONCE = (BY_PHONE,)   # the way without 24 hours: nobody but the owner stops it
CONFIRMED_BY = 'owner'   # what the request keeps as the role that confirmed it
refuse = ownership.refuse


# ---------- the owner's face ----------

def _mark(employee, model, sealed):
    """A keyed mark of a registered face (its templates as stored, encrypted); None when there is none to read."""
    from frappe.utils.password import decrypt
    if not employee or not sealed:
        return None
    try:
        templates = json.dumps(json.loads(decrypt(sealed)))
    except Exception:  # noqa: BLE001 - a face that cannot be read is no face
        return None
    return rules.digest(ownership.secret('face'), employee, model, templates)


def _face_mark(employee, waiting=False):
    before = 'pending_' if waiting else ''
    row = frappe.db.get_value(ENROLMENT, employee, [before + 'templates', before + 'model_id'], as_dict=True) \
        if employee else None
    return _mark(employee, row.get(before + 'model_id'), row.get(before + 'templates')) if row else None


def _employee(user):
    rows = frappe.get_all('Employee', filters={'user_id': user, 'status': 'Active'}, pluck='name') or []
    return rows[0] if len(rows) == 1 else None


def keep_face(state):
    """The owner's own signed step: their employee record and the face registered on it now are the ones that count."""
    employee = _employee(state['owner']['user'])
    state['owner']['employee'] = employee
    state['private'].update(face=_face_mark(employee), face_next=None)


def face_ready(state):
    if not state or not state['owner']:
        return False
    return rules.same(state['private'].get('face'), _face_mark(state['owner']['employee']))


def accept_face():
    """The owner accepts a face registered for them that waits (then the project manager's confirmation puts it in
    use), or the one in use after a first registration."""
    ownership.signed_owner()
    with ownership.change() as state:
        if not state['owner']:
            refuse('no_owner')
        employee = _employee(state['owner']['user'])
        waiting = _face_mark(employee, waiting=True)
        if waiting:
            state['owner']['employee'] = employee
            state['private']['face_next'] = waiting
        elif _face_mark(employee):
            keep_face(state)
        else:
            refuse('face_not_usable', frappe.ValidationError)
        ready = face_ready(state)
    ownership.record('the owner accepted their registered face')
    return {'code': 'done', 'waiting': bool(waiting), 'face_ready': ready}


def owners_employee(employee):
    """Whether this is the owner's employee record (the pinned one, or any linked to the owner's account)."""
    state = ownership.readable()
    if state and state['owner'] and employee and state['owner']['employee'] == employee:
        return True
    user = employee and frappe.db.get_value('Employee', employee, 'user_id')
    return bool(user) and ownership.is_owner_account(user)


def must_wait(employee):
    """face_service.enrol: a face that would replace the owner's at once waits instead, so the owner can accept it."""
    return bool(_face_mark(employee)) and owners_employee(employee)


def guard_face(doc, method=None):
    """Field Face Enrolment validate and on_trash (registered always): the owner's saved face is replaced only by the
    one the owner accepted, and removed by nobody else. A first face is registered as everybody's; for getting
    ownership back it counts only once the owner accepted it."""
    from erpnext_drive_integrations.custom_hr import access
    if ownership.console():
        return
    # The row is the owner's by its name, its stored and its new employee: it is neither given away nor doubled.
    stored = frappe.db.get_value(ENROLMENT, doc.name, 'employee') if doc.get('name') else None
    if stored and stored != doc.get('employee') and (owners_employee(stored) or owners_employee(doc.get('employee'))):
        refuse('face_owner_only')
    saved = _face_mark(doc.get('employee'))
    if not saved or not owners_employee(doc.get('employee')):
        return
    if method == 'on_trash' or not doc.get('templates'):
        if not access.is_owner():
            refuse('face_owner_only')
        return
    new = _mark(doc.get('employee'), doc.get('model_id'), doc.get('templates'))
    if rules.same(new, saved):
        return
    state = ownership.current()
    if not state or not state['owner'] or not rules.same(new, state['private'].get('face_next')):
        refuse('face_owner_only')
    with ownership.change() as state:
        state['private'].update(face=new, face_next=None)


def guard_employee(doc, method=None):
    """Employee validate and on_trash (registered always): the owner's employee record keeps its account and its state
    (Left deletes the face), and no other record is linked to the owner's account, unless the owner does it."""
    if ownership.console() or (not ownership.users() and ownership.read() is not ownership.UNREADABLE):
        return
    from erpnext_drive_integrations.custom_hr import access
    if method == 'on_trash':
        touched = owners_employee(doc.name)
    else:
        before = None if doc.is_new() else doc.get_doc_before_save()
        was, now = (before.get('user_id') if before else None) or None, doc.get('user_id') or None
        moved = was != now
        touched = (moved and now and ownership.is_owner_account(now)) or (
            before is not None and (moved or before.get('status') != doc.get('status')) and owners_employee(doc.name))
    if touched and not access.is_owner():
        refuse('owner_only')


def guard_rename(doc, method=None, old=None, new=None, merge=False):
    """Employee and Field Face Enrolment before_rename: the owner's keep their name, and nothing is merged into them. The
    record, the saved face and the running request hold that name, so the owner does not rename them either; after a
    rename on the server the owner accepts the face again."""
    if ownership.console() or (not ownership.users() and ownership.read() is not ownership.UNREADABLE):
        return
    if any(owners_employee(each) for each in {doc.get('name'), doc.get('employee'), old, new} if each):
        refuse('server_only')


# ---------- the request of the new phone ----------

def handles(account):
    """Whether a new phone for this account is this module's alone: the owner of the record."""
    state = ownership.read()
    if state is ownership.UNREADABLE:
        return ownership.is_owner_account(account)   # nobody confirms the owner's phone meanwhile; each step refuses
    return bool(state and state['owner'] and rules.one_account(account, state['owner']['user']))


def asked_by_mail(mail):
    """signup.rekey_request: the owner's own account and pinned employee for the address they sign in with, whatever other
    record holds the same address or number (that would find two people, and so nobody). None: not the owner."""
    state = ownership.readable()
    owner = state and state['owner']
    if not owner or not owner['employee'] or not (rules.one_account(mail, owner['user']) or rules.one_account(
            mail, frappe.db.get_value('User', owner['user'], 'email'))):
        return None
    return {'key': 'user:' + owner['user'], 'user': owner['user'], 'employee': owner['employee']}


def face_matched(doc):
    """signup.rekey_face, after the owner's live face matched: nobody is asked to confirm; the phone goes on with
    `owner_recovery_state`. False: not the owner, the usual way."""
    if not handles(doc.get('account') or doc.get('user')):
        return False
    state = ownership.current()
    if doc.get('employee') != state['owner']['employee'] or not face_ready(state):
        refuse('face_not_usable', frappe.ValidationError)
    with ownership.change() as state:   # in UTC and in the record: the request's own time follows the site's time zone
        state['private']['face_at'] = {'request': doc.name, 'at': ownership.now().isoformat()}
    return True


def _request(signup_id, install_id, limit_key='status'):
    """The owner's own re-key of the phone that calls, locked; anybody else's or none is `not_found`, so these open
    calls tell nobody who the owner is."""
    from erpnext_drive_integrations.phone_app import signup, signup_rules
    signup.crash.require_feature()
    try:
        install = signup_rules.install_id(install_id)
    except signup_rules.SignupError as error:
        signup.refuse_error(error)
    digest = signup_rules.install_hash(install)
    signup.limited(limit_key, digest, 3600, signup.settings()['status_per_install_hour'])
    expires = signup_rules.read_signup_id(signup.secret(), signup_id, digest)
    name = expires and signup_rules.is_rekey_id(signup_id) and frappe.db.get_value(
        REQUEST, {'signup_hash': signup_rules.signup_hash(signup_id)}, 'name')
    doc = signup.lock(name) if name else None
    if doc is None or not rules.same(doc.install_hash, digest) or not handles(doc.get('account') or doc.get('user')) \
            or not doc.get('face_passed_at'):
        refuse('not_found', frappe.DoesNotExistError)
    signup.refresh(doc)
    return doc


def _fresh(doc, state):
    passed = state['private'].get('face_at')
    return bool(passed and passed['request'] == doc.name
                and ownership.when(passed['at']) + datetime.timedelta(minutes=rules.FACE_FRESH_MINUTES) >= ownership.now())


def _open(doc, state):
    """The step's own checks, under the lock: the request waits after a face check of this sitting, for the owner's
    account and pinned employee, with the face the owner accepted."""
    from erpnext_drive_integrations.phone_app import signup_rules
    owner = state['owner']
    if not owner or not rules.one_account(doc.get('account'), owner['user']) or doc.get('employee') != owner['employee']:
        refuse('not_found', frappe.DoesNotExistError)
    if doc.state == signup_rules.FACE_NEEDED or (doc.state == signup_rules.FACE_MATCHED and not _fresh(doc, state)):
        refuse('face_needed', frappe.ValidationError)
    if doc.state != signup_rules.FACE_MATCHED:
        refuse('not_found', frappe.DoesNotExistError)
    if not face_ready(state):
        refuse('face_not_usable', frappe.ValidationError)


def _running(state, doc):
    """The recovery of this very request, or None."""
    found = state['recovery'] if state else None
    return found if found and found['request'] == doc.name else None


def cancel(state):
    """A running request ends with the owner it was for."""
    state['recovery'] = None


def _grant(doc, state, way):
    """The end of every way: the owner's account gets the link for its new phone key (signup's own checks run again:
    the account, the person, the sign-in service). Only now is the request approved."""
    from erpnext_drive_integrations.custom_hr import presence
    from erpnext_drive_integrations.phone_app import signup
    _open(doc, state)
    if presence.suspended(state['owner']['user']):
        ownership.refuse_suspended()
    signup._approve_rekey(doc, None, CONFIRMED_BY)
    signup.save(doc)
    signup.settle(doc)
    signup.supersede(doc)
    state['recovery'] = {'request': doc.name, 'way': way, 'at': ownership.now().isoformat(), 'granted': True,
                         'votes': [], 'voters': [], 'from': None}
    # Administrators read the Activity Log: it does not say which way.
    ownership.record('a new phone for the owner was accepted')


# ---------- 1. the old phone ----------

def by_old_phone():
    """The owner, on the phone they still have, accepts their own new one: signed by the old key."""
    from erpnext_drive_integrations.phone_app import signup, signup_rules
    user = ownership.signed_owner()
    names = frappe.get_all(REQUEST, filters={'account': user, 'kind': signup_rules.REKEY,
                                             'state': signup_rules.FACE_MATCHED}, pluck='name') or []
    if len(names) != 1:
        refuse('not_found', frappe.DoesNotExistError)
    doc = signup.lock(names[0])
    with ownership.change() as state:
        _grant(doc, state, BY_PHONE)
    return {'code': 'done'}


# ---------- 2. the master password ----------

def by_password(signup_id, install_id, master_password):
    """The master password on the new phone: then 24 hours, in which everybody is told and the old phone or any
    administrator stops it, as with the code and the vote. That it was the password is told only to the old phone and the
    recovery email. Five wrong ones close this way for an hour and tell the administrators that somebody is trying, not
    how. The count is kept even though the call is refused."""
    doc = _request(signup_id, install_id, 'owner-password')
    wrong = None
    with ownership.change() as state:
        _open(doc, state)
        _slow_way(doc, state)
        private = state['private']
        until = ownership.when(private.get('locked_until'))
        if until and until > ownership.now():
            refuse('password_locked', frappe.ValidationError)
        if rules.password_matches(master_password, private.get('password')):
            private.update(tries=0, locked_until=None)
            state['recovery'] = _asked(doc, BY_PASSWORD, start=_in_a_day())
            _tell_all(state, 'asked')
            _tell_owner(state, 'notice_new_phone_reason', mail=False)
        else:
            wrong = 'password_wrong'
            private.update(tries=int(private.get('tries') or 0) + 1, locked_until=None)
            if private['tries'] >= rules.PASSWORD_TRIES:
                wrong = 'password_locked'
                until = ownership.now() + datetime.timedelta(hours=rules.PASSWORD_LOCK_HOURS)
                private.update(tries=0, locked_until=until.isoformat())
                # Nothing runs that anybody could stop; the text names no password.
                _tell_all(state, 'notice_owner_tries')
    if wrong:
        _counted(wrong)
    return _answer(doc, 'waiting')


def set_password(master_password):
    """The owner changes the master password, any time, with the phone and the fingerprint."""
    user = ownership.signed_owner()
    kept = ownership.new_password(user, master_password)
    with ownership.change() as state:
        if not state['owner']:
            refuse('no_owner')
        state['private'].update(password=kept, tries=0, locked_until=None)
    return {'code': 'done'}


# ---------- 3. the recovery email ----------

def _own_domains(user):
    from urllib.parse import urlsplit
    found = [user, frappe.db.get_value('User', user, 'email')]
    found += frappe.get_all('Email Domain', pluck='name') or []
    found += frappe.get_all('Email Account', pluck='email_id') or []
    found += [urlsplit(str(frappe.conf.get('host_name') or '')).hostname, frappe.local.site]
    return {str(d or '').rpartition('@')[2].lower() for d in found if '.' in str(d or '').rpartition('@')[2]}


def _send(address, subject, body):
    """One mail to the recovery address, straight through the outgoing account's mail server: Frappe's own queue keeps
    every mail in the database, where an administrator would read the code and the address."""
    from email.message import EmailMessage

    from frappe.email.doctype.email_account.email_account import EmailAccount
    try:
        account = EmailAccount.find_default_outgoing()
        account = next(iter(account.values()), None) if isinstance(account, dict) else account
        message = EmailMessage()
        message['From'], message['To'], message['Subject'] = account.email_id, address, subject
        message.set_content(body)
        account.get_smtp_server().session.send_message(message)
        return True
    except Exception as error:  # noqa: BLE001 - never the address or the code in a log
        frappe.log_error(title='The recovery email was not sent', message=type(error).__name__)
        return False


def _new_code(private, purpose, address):
    """Make a code, keep a keyed mark of it, and send it."""
    today = ownership.now().date().isoformat()
    count = (private.get('codes_sent') or {}).get(today, 0) + 1
    if count > rules.CODES_A_DAY:
        refuse('code_limit', frappe.ValidationError)
    code = rules.make_code()
    until = ownership.now() + datetime.timedelta(minutes=rules.CODE_MINUTES)
    private['codes_sent'] = {today: count}
    private['code'] = {'mark': _code_mark(purpose, address, code), 'for': purpose, 'address': address, 'tries': 0,
                       'until': until.isoformat()}
    if not _send(address, rules.text('mail_code_subject'), rules.text('mail_code', code=code)):
        refuse('mail_not_sent', frappe.ValidationError)


def _code_mark(purpose, address, code):
    return rules.digest(ownership.secret('code'), purpose, address, code)


def _code_problem(private, purpose, code):
    """None when the code is right (it is then used up), else the refusal; a wrong one is counted."""
    kept = private.get('code')
    if not kept or kept['for'] != purpose or ownership.when(kept['until']) < ownership.now():
        return 'code_expired'
    if rules.same(kept['mark'], _code_mark(purpose, kept['address'], str(code or '').strip())):
        private['code'] = None
        return None
    kept['tries'] += 1
    if kept['tries'] >= rules.CODE_TRIES:
        private['code'] = None
    return 'code_wrong'


def _counted(code):
    """A refusal that keeps the count of the wrong try: Frappe undoes a refused call, so the count is written first."""
    frappe.db.commit()
    refuse(code, frappe.ValidationError)


def set_mail(address):
    """The owner names a recovery email outside our own mail; it counts once its code was entered (`confirm_mail`)."""
    user = ownership.signed_owner()
    address = str(address or '').strip()
    domain = rules.mail_domain(address)
    if not domain:
        refuse('mail_invalid', frappe.ValidationError)
    if not rules.outside(domain, _own_domains(user)):
        refuse('mail_not_outside', frappe.ValidationError)
    with ownership.change() as state:
        if not state['owner']:
            refuse('no_owner')
        _new_code(state['private'], 'confirm', address)
    return {'code': 'mail_code_sent', 'text': rules.text('mail_code_sent')}


def confirm_mail(code):
    ownership.signed_owner()
    with ownership.change() as state:
        address = (state['private'].get('code') or {}).get('address')
        problem = _code_problem(state['private'], 'confirm', code)
        if problem:   # not counted: each try is signed by the owner's own fingerprint, and the code lives 15 minutes
            refuse(problem, frappe.ValidationError)
        state['private']['mail'] = address
    ownership.record('the owner confirmed their recovery address')
    return {'code': 'done'}


def send_code(signup_id, install_id):
    doc = _request(signup_id, install_id, 'owner-code')
    with ownership.change() as state:
        _open(doc, state)
        _slow_way(doc, state)
        if not state['private'].get('mail'):
            refuse('way_not_available', frappe.ValidationError)
        _new_code(state['private'], doc.name, state['private']['mail'])
    return {'code': 'mail_code_sent', 'text': rules.text('mail_code_sent')}


def by_code(signup_id, install_id, code):
    doc = _request(signup_id, install_id, 'owner-code')
    with ownership.change() as state:
        _open(doc, state)
        _slow_way(doc, state)
        problem = _code_problem(state['private'], doc.name, code)
        if not problem:
            state['recovery'] = _asked(doc, BY_MAIL, start=_in_a_day())
            _tell_all(state, 'asked')
    if problem:
        _counted(problem)
    return _answer(doc, 'waiting')


def _asked(doc, way, start=None, voters=()):
    return {'request': doc.name, 'way': way, 'at': ownership.now().isoformat(), 'from': start,
            'voters': list(voters), 'votes': [], 'granted': False}


def _in_a_day():
    return (ownership.now() + datetime.timedelta(hours=rules.WAIT_HOURS)).isoformat()


def _slow_way(doc, state):
    """A way with 24 hours: one at a time, and the request must live long enough to end it."""
    from frappe.utils import get_datetime

    from erpnext_drive_integrations.phone_app import signup_rules
    running = state['recovery']
    if running and not running['granted'] and (running['request'] == doc.name or frappe.db.get_value(
            REQUEST, running['request'], 'state') in (signup_rules.FACE_NEEDED, signup_rules.FACE_MATCHED)):
        refuse('request_running', frappe.ValidationError)
    if get_datetime(doc.expires_at) < frappe.utils.now_datetime() + datetime.timedelta(hours=rules.WAIT_HOURS + 1):
        refuse('request_too_old', frappe.ValidationError)


# ---------- 4. the vote ----------

def _voters(state):
    """Every other administrator, the paused included; never the owner under another account."""
    from erpnext_drive_integrations.custom_hr import work_from_home
    owner = state['owner']
    return [user for user in state['admins'] if not rules.one_account(user, owner['user'])
            and frappe.db.get_value('User', user, 'enabled')
            and not (owner['employee'] and work_from_home.same_human(user, owner['employee']))]


def ask_vote(signup_id, install_id):
    doc = _request(signup_id, install_id, 'owner-vote')
    with ownership.change() as state:
        _open(doc, state)
        _slow_way(doc, state)
        voters = _voters(state)
        if not voters:
            refuse('way_not_available', frappe.ValidationError)
        state['recovery'] = _asked(doc, BY_VOTE, voters=voters)
        ownership.tell([u for u in voters if not rules.among(u, state['paused'])], 'vote',
                       name=ownership.full_name(state['owner']['user']))
        _tell_owner(state, 'asked')
    return _answer(doc, 'voting')


def _needed(state):
    """Of the larger of the administrators at the start and now, so removing or pausing one makes no vote smaller."""
    return rules.votes_needed(max(len(state['recovery']['voters']), len(_voters(state))))


def vote():
    """One administrator approves, on their own key phone, signed. Enough of them start the 24 hours."""
    from erpnext_drive_integrations.custom_hr import administrators, presence
    presence.guard('approve')
    user = administrators.require_admin()
    with ownership.change() as state:
        running = state['recovery']
        if not running or running['way'] != BY_VOTE or running['from'] or running['granted']:
            refuse('not_found', frappe.DoesNotExistError)
        if not rules.among(user, running['voters']) or not rules.among(user, _voters(state)) \
                or rules.among(user, state['paused']):
            refuse('not_allowed')
        if rules.among(user, running['votes']):
            refuse('already_voted', frappe.ValidationError)
        running['votes'].append(user)
        given = len([u for u in running['votes'] if rules.among(u, state['admins']) and not rules.among(u, state['paused'])])
        needed = _needed(state)
        if given >= needed:
            running['from'] = _in_a_day()
            _tell_all(state, 'asked')
    ownership.record("an administrator approved the owner's request")
    return {'code': 'done', 'votes': given, 'needed': needed, 'reached': given >= needed}


# ---------- telling, stopping, the end ----------

def _tell_all(state, code):
    from erpnext_drive_integrations.custom_hr import administrators
    ownership.tell(administrators.active(state, but=state['owner']['user']), code)
    _tell_owner(state, code)


def _tell_owner(state, code, mail=True):
    ownership.tell([state['owner']['user']], code, mail=mail)   # their old phone, whoever has it
    if state['private'].get('mail'):
        _send(state['private']['mail'], rules.text(code), rules.text(code))


def stop():
    """The old phone or any administrator stops a request with 24 hours, also in the moment between its acceptance and
    the new phone's key. What the old phone accepted at once is the owner's alone to stop. No check-in is asked for: it
    only takes something away. Who stopped it is kept and shown to all of them (`pending`)."""
    from erpnext_drive_integrations.custom_hr import access, administrators
    from erpnext_drive_integrations.phone_app import signup, signup_rules
    user = ownership.signed()

    def running_now(state):
        owner = access.is_owner(user)
        if not state or not (owner or (administrators.is_admin(user, state) and not rules.among(user, state['paused']))):
            refuse('not_allowed')
        found = state['recovery']
        if not found or (found['granted'] and found['way'] in AT_ONCE and not owner):
            refuse('nothing_to_stop', frappe.ValidationError)
        return found['request']
    # The request is locked first and the record after it, as in every other step: the other way round two of them could
    # wait for each other. So which request it is, is read before the lock and looked at again under it.
    name = running_now(ownership.current())
    if not frappe.db.exists(REQUEST, name):
        refuse('nothing_to_stop', frappe.ValidationError)
    doc = signup.lock(name)
    with ownership.change() as state:
        if running_now(state) != doc.name or doc.state not in (
                signup_rules.FACE_NEEDED, signup_rules.FACE_MATCHED, signup_rules.APPROVED):
            refuse('nothing_to_stop', frappe.ValidationError)
        if doc.state == signup_rules.APPROVED and not signup.remove_invitation(doc):
            signup.refuse('The sign-in service could not be used.', 'signin_service_error')
        doc.refused_in_state, doc.refusal_reason = doc.state, 'Stopped'
        doc.state, doc.refused_by, doc.refused_at = signup_rules.REFUSED, user, frappe.utils.now_datetime()
        signup.save(doc)
        signup.settle(doc)
        state['recovery'] = state['private']['code'] = None
        state['stops'] = [*(state.get('stops') or []), {'by': user, 'at': ownership.now().isoformat()}][-rules.STOPS_KEPT:]
        _tell_all(state, 'stopped')
    signup.give_back('install', doc.install_hash, 86400)   # or a few stops would close the other ways for the day
    ownership.record('the request to become the owner again was stopped')
    return {'code': 'stopped', 'text': rules.text('stopped')}


def state_of(signup_id, install_id):
    """The new phone asks what comes next, and at the end of the 24 hours this call accepts it (with a fresh face)."""
    from erpnext_drive_integrations.phone_app import signup, signup_rules
    doc = _request(signup_id, install_id)
    if doc.state in (signup_rules.APPROVED, signup_rules.ENROLLED):
        return _answer(doc, 'accepted')
    if doc.state == signup_rules.REFUSED:
        return _answer(doc, 'stopped')
    if doc.state not in (signup_rules.FACE_NEEDED, signup_rules.FACE_MATCHED):
        refuse('not_found', frappe.DoesNotExistError)
    with ownership.change() as state:
        running = _running(state, doc)
        due = running and running['from'] and ownership.when(running['from']) <= ownership.now()
        if doc.state == signup_rules.FACE_MATCHED and not _fresh(doc, state) and (due or not running):
            doc.state = signup_rules.FACE_NEEDED   # `rekey_cue` and `rekey_face` again, with the same sign-up ID
            signup.save(doc)
        if running and not due:
            step = 'waiting' if running['from'] else 'voting'
        elif doc.state == signup_rules.FACE_NEEDED:
            step = 'face_needed'
        elif due:
            _grant(doc, state, running['way'])
            step = 'accepted'
        else:
            step = 'choose'
    return _answer(doc, step)


def _answer(doc, step):
    state = ownership.current()
    answer, running = {'code': 'done', 'state': step}, _running(state, doc)
    if step == 'choose':
        answer['ways'] = [BY_PHONE, BY_PASSWORD] + ([BY_MAIL] if state['private'].get('mail') else []) + (
            [BY_VOTE] if _voters(state) else [])
    if step == 'waiting' and running:
        answer.update(text=rules.text('waiting'), accepted_from=ownership.shown(running['from']))
    if step == 'voting' and running:
        answer.update(votes=len(running['votes']), needed=_needed(state))
    if step == 'stopped':
        answer['text'] = rules.text('stopped')
    return answer


def pending():
    """What runs now, for an administrator or the owner on their key phone: the vote to give, or the request to stop;
    and who stopped the last ones, so nobody stops the owner unseen."""
    from erpnext_drive_integrations.custom_hr import access, administrators
    user, state = ownership.require_app(), ownership.current()
    owner = access.is_owner(user)
    if not state or not (owner or administrators.is_admin(user, state)):
        refuse('not_allowed')
    stops = [{'by': s['by'], 'by_name': ownership.full_name(s['by']), 'at': ownership.shown(s['at'])} for s in reversed(state.get('stops') or [])]
    nothing = {'running': False, 'stops': stops}
    from erpnext_drive_integrations.phone_app import signup_rules
    running = state['recovery']
    if not running or frappe.db.get_value(REQUEST, running['request'], 'state') not in (
            signup_rules.FACE_NEEDED, signup_rules.FACE_MATCHED, signup_rules.APPROVED):
        return nothing
    if running['granted'] and running['way'] in AT_ONCE and not owner:
        return nothing   # nothing of theirs to stop, and that a way without 24 hours was used is not told
    voting = running['way'] == BY_VOTE and not running['from'] and not running['granted']
    return {'running': True, 'state': 'voting' if voting else 'accepted' if running['granted'] else 'waiting',
            'text': rules.text('vote', name=ownership.full_name(state['owner']['user'])) if voting
            else rules.text('asked'), 'accepted_from': ownership.shown(running['from']),
            'votes': len(running['votes']) if voting else None, 'needed': _needed(state) if voting else None,
            'may_vote': voting and rules.among(user, running['voters']) and not rules.among(user, running['votes']),
            'may_stop': True, 'stops': stops}


def enrolled(doc):
    """signup.check_enrolment, once the new phone's key is there: the administrators, the owner's phone and the recovery
    email hear the agreed text."""
    if not handles(doc.get('account')):
        return
    from erpnext_drive_integrations.custom_hr import administrators
    try:
        with ownership.change() as state:
            state['recovery'] = None
            _tell_all(state, 'new_phone')
    except ownership._busy():
        raise
    except Exception:  # noqa: BLE001 - the phone is enrolled; the notice is not worth undoing it
        frappe.log_error(title='The new phone of the owner could not be told')
