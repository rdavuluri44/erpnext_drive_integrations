"""The administrators (P398; owner, 25 December 2026). An administrator is a person with the role System Manager.

* **Only the owner** makes or removes one (`add`, `remove`), from the owner's own key phone. Administrators are equal:
  none changes, blocks for good or removes another, nor the owner. Each may step down (`leave`).
* **Never nobody.** The last one may leave only if the owner's phone is set up; the owner then becomes the
  administrator in the same transaction. Counting and writing run under the one lock (`ownership.change`).
* **The emergency pause** (`pause`): one administrator stops another at once. The face phones, the phone key, every
  session and token end, and each later request of the paused person is refused, with whatever it is signed in
  (`check_request`, after Frappe signed the caller in: cookie, app token, API key, another OAuth client). The owner is
  told at once and is the only one who lifts it. A paused person pauses nobody (the first one wins, under the lock),
  votes for nobody, and still counts in the vote's total, so nobody makes a vote smaller by pausing.
* **The guards** (`guard_*`, registered always, hooks.py) close the ways round inside Frappe on the server: every save,
  import, REST or RPC call, bulk action and job goes through the document's own checks. Even the owner is refused
  there: a page's script could act in the owner's browser. The open doors are the owner's signed phone call
  (`_authority`, never reachable from a request's data) and a bench command (`ownership.console`).
* **What a guard cannot see**, a write straight to the table (a template with Frappe's unrestricted functions), gives
  nothing: the administrators are also in the sealed record, and one who is not in it is refused every request
  (`admin_not_confirmed`) while the owner is alerted (`check`, hourly).
"""
import contextlib
import datetime
import re

import frappe

from erpnext_drive_integrations.custom_hr import owner_rules as rules
from erpnext_drive_integrations.custom_hr import ownership, personal_doors, personal_insights, personal_roles, personal_rules

ADMIN_ROLE = rules.ADMIN_ROLE
BUILT_IN = ('Administrator', 'Guest')
BUILT_IN_TOLD = 'built_in_account_told'
AUTHORITY_LOCAL = 'p398_authority'
WIZARD_LOCAL = 'p398_wizard'
_BOOKS = frozenset({'Accounts User', 'Accounts Manager'})
# The rows ERPNext and Frappe HR write themselves for the first company of a country (their `regional/*/setup.py`), role by role.
COUNTRY_REPORTS = {'Income Tax Deductions': {'HR User', 'HR Manager', 'Employee'}, 'UAE VAT 201': _BOOKS | {'Auditor'},
                   'VAT Audit Report': _BOOKS | {'Auditor'}, 'Electronic Invoice Register': _BOOKS}
ITALY = {'bank_account_no': 'bank_account.bank_account_no', 'bank_account_iban': 'bank_account.iban'}
refuse = ownership.refuse


# ---------- who is one ----------

def holders():
    """Every person who holds the role now, as stored (the built-in Administrator is no person)."""
    rows = frappe.get_all('Has Role', filters={'role': ADMIN_ROLE, 'parenttype': 'User'}, pluck='parent')
    return sorted({str(u) for u in rows or [] if u not in BUILT_IN})


def is_admin(user, state=None):
    state = state or ownership.current()
    if state is None:
        return user not in BUILT_IN and ADMIN_ROLE in set(frappe.get_roles(user))
    return rules.among(user, state['admins'])


def active(state, but=None):
    """The administrators who can act: enabled, still working here and not paused."""
    from erpnext_drive_integrations.custom_hr import access
    return [u for u in state['admins'] if not rules.one_account(u, but) and not rules.among(u, state['paused'])
            and access.works_here(u)]


def told(state, but=None):
    """The administrators who hear what happens: every one whose account is on and who is not paused, whatever the staff record says. Others write
    that: a leaving date would else silence a warning first. Who counts as one who can act is `active`."""
    return [u for u in state['admins'] if not rules.one_account(u, but) and not rules.among(u, state['paused'])
            and frappe.db.get_value('User', u, 'enabled')]


def require_admin():
    """The administrator in the app on their key phone, not paused."""
    user = ownership.require_app()
    if not is_admin(user):
        refuse('not_allowed')
    return user


def paused(user):
    state = ownership.current()
    return bool(state and rules.among(user, state['paused']))


@contextlib.contextmanager
def _authority():
    """The owner's signed call (or a step the rules themselves take) may change an administrator's account."""
    before = getattr(frappe.local, AUTHORITY_LOCAL, 0)
    setattr(frappe.local, AUTHORITY_LOCAL, before + 1)
    try:
        yield
    finally:
        setattr(frappe.local, AUTHORITY_LOCAL, before)


def _may():
    return bool(getattr(frappe.local, AUTHORITY_LOCAL, 0)) or ownership.console()


# ---------- giving and taking the role ----------

def _set_role(user, give):
    """Give or take System Manager through the User document, with a code for each way it can be refused."""
    from erpnext_drive_integrations.custom_hr import admin_phone
    doc = frappe.get_doc('User', user)
    held = {row.role for row in doc.get('roles') or []}
    if give == (ADMIN_ROLE in held):
        return
    if give:
        doc.append('roles', {'role': ADMIN_ROLE})
    else:
        doc.set('roles', [row for row in doc.get('roles') or [] if row.role != ADMIN_ROLE])
    personal_roles.owner_role(doc, give)
    ownership.sessions_end(user)
    with _authority():
        admin_phone._save_account(doc)
    if (ADMIN_ROLE in {row.role for row in doc.get('roles') or []}) != give:
        refuse('role_profile', frappe.ValidationError)   # a role profile on the account sets its roles again


def _phone_ready(user):
    """Whether this account is enabled with an enrolled phone key; a sign-in service that cannot be read refuses."""
    from erpnext_drive_integrations.custom_hr import presence, signin_service
    if not frappe.db.get_value('User', user, 'enabled', for_update=True):
        return False
    try:
        signin_service.phone_public_key(user)
        return True
    except signin_service.KeyHeld:
        return False
    except signin_service.Unavailable as error:
        if any(t in str(error) for t in ('no single phone key', 'could not be read', 'does not know this person')):
            return False
        presence.refuse(f'The sign-in service could not be read: {error}', 'signin_service_error',
                        frappe.ValidationError)


def _others_can_act(state, leaving):
    """Whether an administrator stays who can act: enabled, still working here, not paused, with an enrolled phone
    key (as `last_admin` has always counted)."""
    from erpnext_drive_integrations.custom_hr import access
    return any(access.works_here(u) and _phone_ready(u) for u in state['admins']
               if not rules.one_account(u, leaving) and not rules.among(u, state['paused']))


def _hand_to_owner(state, leaving):
    """Called under the lock before an administrator goes: when nobody else who can act is left, the owner becomes the
    administrator in this same transaction. Answers whether that happened."""
    if _others_can_act(state, leaving):
        return False
    owners = [state['owner']['user']] if state['owner'] else ownership.users()
    if not owners:
        refuse('no_owner')                      # nobody to hand it to: the last one cannot leave
    if rules.among(leaving, owners):
        refuse('last_admin')
    owner = next((u for u in owners if _phone_ready(u)), None)
    if not owner:
        refuse('owner_phone_needed', frappe.ValidationError)
    if not rules.among(owner, state['admins']):
        from erpnext_drive_integrations.custom_hr import installed
        with installed.owner_takes_over(state, owner):   # an owner who is the HR Head loses that role here, never the other way round
            _set_role(owner, True)
            state['admins'] = sorted({*state['admins'], owner})
    return True


def add(user):
    """The owner makes a person an administrator (themselves too)."""
    actor = ownership.signed_owner()
    with ownership.change() as state:
        person = ownership._person(user)
        if rules.among(person, state['admins']) and rules.among(person, holders()):
            refuse('already_admin', frappe.ValidationError)
        if rules.among(person, state['paused']):
            refuse('already_paused', frappe.ValidationError)
        _set_role(person, True)
        state['admins'] = sorted({*state['admins'], person})
        if not ownership.is_owner_account(person) and (extra := personal_roles.affected(dict(state, admins=[person])).get(person)):
            personal_roles.take(state, person, extra)   # what the owner did not give them waits for the owner
        others = told(state, but=actor)
    ownership.record(f'{person} made an administrator')
    ownership.tell([person], 'notice_you_are_admin')
    ownership.tell([u for u in others if u != person], 'notice_admin_added', name=ownership.full_name(person))
    return {'code': 'done', 'user': person}


def remove(user):
    """The owner removes an administrator (a paused one too; the pause then stays until the owner lifts it). When no
    other one who can act is left, the owner becomes the administrator first."""
    actor = ownership.signed_owner()
    with ownership.change() as state:
        person = _admin_named(user, dict(state, admins=[*state['admins'], *holders()]))   # who holds the role around the record too
        handed = _hand_to_owner(state, person)
        _set_role(person, False)
        state['admins'] = [u for u in state['admins'] if u != person]
        others = told(state, but=actor)
    ownership.record(f'{person} is no longer an administrator' + (', the owner is now' if handed else ''))
    ownership.tell([person, *others], 'notice_admin_removed', name=ownership.full_name(person))
    if handed:
        ownership.tell([actor], 'owner_is_admin')
    return {'code': 'done', 'user': person, 'owner_is_administrator': handed}


def leave():
    """An administrator steps down."""
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve')
    user = require_admin()
    with ownership.change() as state:
        if not rules.among(user, state['admins']) or rules.among(user, state['paused']):
            refuse('not_allowed')
        handed = _hand_to_owner(state, user)
        _set_role(user, False)
        state['admins'] = [u for u in state['admins'] if not rules.one_account(u, user)]
        others = told(state)
        owners = [state['owner']['user']] if state['owner'] else ownership.users()
    ownership.record(f'{user} stepped down as an administrator' + (', the owner is now' if handed else ''))
    ownership.tell([u for u in [*others, *owners] if not rules.one_account(u, user) and not (handed and u in owners)],
                   'notice_admin_removed', name=ownership.full_name(user))
    if handed:
        ownership.tell(owners, 'owner_is_admin')
    return {'code': 'done', 'owner_is_administrator': handed}


@contextlib.contextmanager
def owner_changes(user, goes):
    """The owner's older calls (`person_role_set`, `person_enabled`) on an administrator's account: under the one lock,
    with the hand-over to the owner when the last one goes. The caller has checked the owner's signed call."""
    handed = False
    with ownership.change() as state:
        if goes and rules.among(user, state['admins']):
            handed = _hand_to_owner(state, user)
        ownership.sessions_end(user)
        with _authority():
            yield
        owners = [state['owner']['user']] if state['owner'] else ownership.users()
    if handed:
        ownership.tell(owners, 'owner_is_admin')


def _admin_named(user, state):
    sent = str(user or '').strip()
    found = next((u for u in state['admins'] if rules.one_account(u, sent)), None)
    if not found:
        refuse('not_admin', frappe.ValidationError)
    return found


# ---------- the emergency pause ----------

def pause(user, reason):
    """Stop another administrator at once. The pause itself is written under the lock before anything else, so of two
    who pause each other at the same moment the second is refused; the steps after it (face phones, phone key, sessions
    and tokens) each report their own outcome, and none of them undoes the pause."""
    from erpnext_drive_integrations.custom_hr import admin_phone, admin_tools, presence
    presence.guard('approve')
    actor = require_admin()
    reason = admin_phone._reason(reason)
    if ownership.is_owner_account(str(user or '').strip()):
        refuse('owner_only')
    with ownership.change() as state:
        if rules.among(actor, state['paused']) or not rules.among(actor, state['admins']):
            refuse('admin_paused')
        if not (state['owner'] or ownership.users()):
            refuse('no_owner')     # nobody could lift it (`person_block` then works as before)
        person = _admin_named(user, state)
        if rules.one_account(person, actor):
            refuse('own_request', frappe.ValidationError)
        before = next((u for u in state['paused'] if rules.one_account(u, person)), None)
        if before and not state['paused'][before].get('lifted'):
            refuse('already_paused', frappe.ValidationError)
        state['paused'].pop(before, None)   # a lift that waits ends here; should it still unlock the key, `finish_lifts` locks it
        state['paused'][person] = {'by': actor, 'at': ownership.now().isoformat(), 'reason': reason}
    told = ownership.tell(ownership.users(), 'notice_admin_paused', name=ownership.full_name(person), by=ownership.full_name(actor))
    steps = {'face_phones': admin_tools._step(lambda: admin_tools._revoke_phones(person, reason)),
             'phone_key': admin_tools._step(lambda: admin_tools._suspend_key(person, reason))}
    steps.update(admin_tools.end_sign_ins(person, reason, steps['phone_key']))
    steps['api_key'] = admin_tools._step(lambda: _end_api_key(person))
    failed = admin_tools.not_done(steps)
    admin_tools.record(actor, person, steps, reason, failed, owners_told=bool(told))
    return {'code': 'partly' if failed else 'done', 'user': person, 'steps': steps, 'paused': True}


def _end_api_key(user):
    """The paused person's API key and the tokens of other OAuth clients end (the phone's end with the sessions)."""
    from erpnext_drive_integrations.custom_hr import admin_tools
    doc = frappe.get_doc('User', user)
    had = bool(doc.get('api_key'))
    if had:
        doc.set('api_key', None)
        doc.set('api_secret', None)
        with _authority():
            doc.save(ignore_permissions=True)
    tokens = frappe.get_all('OAuth Bearer Token', filters={'user': user, 'status': 'Active'}, pluck='name') or []
    for name in tokens:
        frappe.db.set_value('OAuth Bearer Token', name, 'status', 'Revoked')
    return {'outcome': admin_tools.DONE if had or tokens else admin_tools.NOTHING}


def lift(user):
    """Only the owner lifts a pause. The phone key works again; the person signs in anew. The owner's decision is stored first; the pause itself
    goes only when the key is unlocked (`_unlock`), so at no moment does the account do anything while its key is still locked or the other way round."""
    from erpnext_drive_integrations.custom_hr import request_log
    actor = ownership.signed_owner()
    with ownership.change() as state:
        person = next((u for u in state['paused'] if rules.one_account(u, str(user or '').strip())), None)
        if not person:
            refuse('not_paused', frappe.ValidationError)
        state['paused'][person]['lifted'] = {'by': actor, 'at': ownership.now().isoformat()}
    request_log.after_stored(lambda: _unlock(person))
    return {'code': 'done', 'user': person}


def _unlock(person):
    """The second half of a lift. When it fails, the owner's decision stays stored and `finish_lifts` goes on until it is known that the key is
    unlocked and the pause is gone. Locking the key again instead would need the same sign-in service that has just failed, and the key could
    then work for as long as it is away while the ERP says paused."""
    if not ((ownership.current() or {}).get('paused') or {}).get(person, {}).get('lifted'):
        return   # done meanwhile (`finish_lifts`)
    _open_key(person)
    with ownership.change() as state:
        pause = state['paused'].get(person)
        lifted = pause and pause.get('lifted')
        if lifted:
            del state['paused'][person]
    if not lifted:
        if pause:   # somebody else finished it, and the person was paused anew in between
            _lock_again(person)
        return
    ownership.record(f'the pause of {person} was lifted')
    ownership.tell([u for u in (person, pause['by']) if not rules.one_account(u, lifted['by'])], 'notice_admin_lifted',
                   name=ownership.full_name(person))


def _held(person):
    """Whether the key stays locked without the pause: for an incident, or for an administrator's block from before the person was one."""
    from erpnext_drive_integrations.custom_hr import presence
    incident, mark = presence.held_by_incident(person), presence.held_by_mark(person)
    return incident or mark


def _open_key(person):
    """The key of a person who is not paused any more. While HR's suspension for an incident stands, it stays locked, and HR's own lift opens it; so with
    the mark of a block (`Key Mark`), which an administrator ends.
    HR may suspend while the key is being unlocked, so that is asked once more after it. Refused while it is not known how the key stands.
    It ends with a commit, so the lock on the record is the first thing the next transaction does."""
    from erpnext_drive_integrations.custom_hr import presence, signin_service
    frappe.db.commit()
    held = _held(person)
    frappe.db.commit()   # nothing is locked while the sign-in service is asked
    problem = None
    if not held:
        try:
            signin_service.lift_suspension(person, 'administrator pause lifted by the owner')
        except signin_service.Unavailable as error:
            problem = None if _known_unlocked(person) else error
        frappe.db.commit()   # so that the question is not asked of an old snapshot
        held = _held(person)
        frappe.db.commit()
    if held:
        problem = None if _surely_locked(person, 'an incident or a block stands') else 'the key is not known to be locked'
        frappe.db.commit()
    if problem:
        presence.refuse(f'The sign-in service could not be used: {problem}', 'signin_service_error', frappe.ValidationError)


def _known_unlocked(person):
    """The answer to the unlocking may be lost, or the key was not locked at all: what the sign-in service records counts.
    A person without an account there has no key."""
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        return not signin_service.suspension(person)
    except signin_service.NoAccount:
        return True
    except signin_service.Unavailable:
        return False


def _surely_locked(person, reason):
    """The key is locked at the sign-in service, or is locked now. A person without an account there has no key; that counts only while the
    service shows us somebody else, because it answers in the same way when our account may see nobody."""
    from erpnext_drive_integrations.custom_hr import admin_tools, signin_service
    try:
        if signin_service.suspension(person):
            return True
    except signin_service.NoAccount:
        return _sees_somebody(person)
    except signin_service.Unavailable:
        return False
    return admin_tools._suspend_key(person, reason)['outcome'] != admin_tools.FAILED


def _sees_somebody(but):
    """Whether the sign-in service shows us the account of an owner or an administrator other than this person."""
    from erpnext_drive_integrations.custom_hr import signin_service
    for each in sorted({*ownership.users(), *((ownership.current() or {}).get('admins') or [])}):
        if rules.one_account(each, but):
            continue
        try:
            signin_service.person_pk(each)
            return True
        except (signin_service.NoAccount, signin_service.NotKnown):
            continue
        except signin_service.Unavailable:      # no answer: the next one would wait as long
            return False
    return False


def _lock_again(person):
    """The key of a person whose pause stands is locked, whatever happened to it: the locking failed when they were paused, or a lift that was
    under way unlocked it after a new pause. When the pause went meanwhile, the key does not stay locked for it."""
    def now():
        frappe.db.commit()
        ownership.forget()
        return ((ownership.current() or {}).get('paused') or {}).get(person)
    from erpnext_drive_integrations.custom_hr import signin_service
    pause = now()
    if not pause or pause.get('lifted'):
        return
    locked = _surely_locked(person, pause['reason'])
    pause = now()
    if not pause:
        _open_key(person)
    elif pause.get('lifted'):
        _unlock(person)
    elif not locked:
        signin_service.log_hourly(person, 'The key of a paused administrator is not known to be locked')


def finish_lifts():
    """Every five minutes, for each pause: a lift that was stored, but whose key is not known to be unlocked yet, is finished (a restart, a sign-in
    service that is away); the key of a pause that stands is locked where it is not."""
    from erpnext_drive_integrations.custom_hr import signin_service
    for person, pause in list(((ownership.readable() or {}).get('paused') or {}).items()):
        lifted = pause.get('lifted')
        if lifted and ownership.now() - ownership.when(lifted['at']) < datetime.timedelta(minutes=5):
            continue   # its call may still be under way
        try:
            (_unlock if lifted else _lock_again)(person)
            frappe.db.commit()
        except Exception as error:  # noqa: BLE001 - tried again in five minutes
            frappe.db.rollback()
            signin_service.log_hourly(person, 'The lift of a pause could not be finished', type(error).__name__)
            frappe.db.commit()
        ownership.forget()


def people():
    """The administrators and the paused, for the owner and the administrators."""
    from erpnext_drive_integrations.custom_hr import access
    user, state = ownership.require_app(), ownership.current()
    owner = access.is_owner(user)
    if not state or not (owner or is_admin(user, state)):
        refuse('not_allowed')
    owners = ownership.users()
    items = []
    for each in sorted({*state['admins'], *state['paused']}):
        stopped = state['paused'].get(each)
        items.append({'user': each, 'full_name': ownership.full_name(each), 'own': rules.one_account(each, user),
                      'administrator': each in state['admins'], 'owner': rules.among(each, owners),
                      'enabled': bool(frappe.db.get_value('User', each, 'enabled')), 'paused': bool(stopped),
                      'paused_at': stopped and ownership.shown(stopped['at']), 'paused_by_name': stopped and ownership.full_name(stopped['by']),
                      'paused_reason': stopped and stopped['reason'],
                      'may_remove': owner and each in state['admins'] and not rules.one_account(each, user),
                      'may_lift': owner and bool(stopped),
                      'may_pause': not rules.among(each, owners) and not rules.one_account(each, user)
                      and (not stopped or bool(stopped.get('lifted')))
                      and each in state['admins'] and is_admin(user, state)})
    return {'items': items, 'count': len(items), 'may_add': owner, 'may_leave': is_admin(user, state)}


# ---------- every request ----------

def check_request():
    """After Frappe signed the caller in (auth_hooks), whatever they came with: a paused administrator does nothing, and
    neither does an account that holds the administrator's role without being in the sealed record. First of all the door for
    people from outside (P409): it refuses them everything but their few calls, and passes everybody else. A fault in it stops only them (door.py)."""
    from erpnext_drive_integrations.outside_access import door
    door.request()
    user = frappe.session.user
    if rules.one_account(user, 'Administrator'):
        header = bool(str(frappe.get_request_header('Authorization', '') or ''))
        return refuse_built_in('a key or a token' if header else 'an open session')
    if user in (None, '', *BUILT_IN):
        return
    state = ownership.at_the_start()
    if state is None:
        return
    if state is ownership.UNREADABLE:   # who is paused is not known: nobody with the role goes on (the server repairs)
        if ADMIN_ROLE in set(frappe.get_roles(user)):
            refuse('owner_record_unreadable')
        return
    if rules.among(user, state['paused']):
        refuse('admin_paused', frappe.AuthenticationError)
    if not rules.among(user, state['admins']) and ADMIN_ROLE in set(frappe.get_roles(user)):
        if not frappe.get_all('Has Role', filters={'parent': user, 'parenttype': 'User', 'role': ADMIN_ROLE}, pluck='parent'):
            ownership.right_cache(user, {ADMIN_ROLE})   # taken off, and a request from before that put it back into the cache
            return
        ownership.tampering('an account holds the administrator role without the owner')
        refuse('admin_not_confirmed')


def built_in_closed():
    """The built-in Administrator is no person's account: nobody uses it over the web once the site has an owner (owner, 25 and
    27 December 2026: "keep it locked for everyone"). Before that it runs the setup wizard. A record that cannot be read
    belongs to a site in use. Jobs and commands on the server are no requests and go on."""
    return ownership.read() is ownership.UNREADABLE or bool(ownership.users())


def refuse_built_in(way):
    """Refused, whatever it came with. The owner is told at once by a background job: the refusal undoes everything this request
    wrote, and what it wrote must go (a password set by a reset link)."""
    if getattr(frappe.local, 'request', None) is None or not built_in_closed():
        return
    _to_the_record('User', 'Administrator', 'server_only', way, 'Administrator')
    try:
        # One notice an hour for each way: a browser with an old session asks many times. The record has every one.
        if frappe.cache.set(frappe.cache.make_key(f'{BUILT_IN_TOLD}:{way}'), 1, ex=3600, nx=True):
            frappe.enqueue('erpnext_drive_integrations.custom_hr.administrators.tell_built_in', queue='short', way=way,
                           address=str(getattr(frappe.local, 'request_ip', '') or ''), enqueue_after_commit=False)
    except Exception:  # noqa: BLE001 - refused all the same
        frappe.logger('custom_hr').error('The owner could not be told that the built-in account was tried')
    refuse('server_only', frappe.AuthenticationError)


def tell_built_in(way, address=''):
    """The background job of `refuse_built_in`."""
    ownership.tampering(f'the built-in Administrator account was tried with {way}' + (f' from {address}' if address else ''))
    ownership.tell(ownership.users(), 'notice_tampering')


def _to_the_record(doctype, name, code, call=None, user=None):
    """One line in the record of what administrators do (admin_record), which keeps it although the request is undone."""
    try:
        from erpnext_drive_integrations.admin_record import service
    except ImportError:
        return
    if user:   # nobody is signed in yet: the line is about the account that was tried
        service.note('refused', 'other', call, doctype, name, code=code, user=user)
    else:
        service.refused(None, doctype, name, code=code, call=call)


def refuse_login(login_manager):
    """on_login: a signed-in person never takes on another account (Frappe's "Impersonate" and `login_as`); and nobody
    signs in as a paused person. The one exception is the setup wizard of a new site, whose last step signs in as the administrator it just made (`_made_by_wizard`)."""
    target, user = ownership.stored(login_manager.user), frappe.session.user
    if user == 'Administrator' and getattr(frappe.local, 'session_obj', None) is None:
        # Nobody is signed in: with an empty cache `frappe.init` connects as Administrator (`get_installed_apps`), and a sign-in is the
        # one request that begins no session of its own first. Impersonation and `login_as` come from a request that has one.
        user = 'Guest'
    if target == 'Guest' or getattr(frappe.local, 'request', None) is None:
        return
    if rules.one_account(target, 'Administrator'):
        refuse_built_in('a sign-in')
    state = ownership.read()
    if state is ownership.UNREADABLE:
        if target not in BUILT_IN and ADMIN_ROLE in set(frappe.get_roles(target)):
            refuse('owner_record_unreadable')
    elif state and rules.among(target, state['paused']):
        refuse('admin_paused', frappe.AuthenticationError)
    if user not in (None, '', 'Guest') and not rules.one_account(user, target) and not frappe.flags.get('cloud_oidc_claims') \
            and not _made_by_wizard(target):
        # Whoever acts as somebody else sees what that person sees of themselves.
        if _protected(target):
            refuse('administrator_protected')
        if not getattr(frappe.local, WIZARD_LOCAL, None):   # the wizard of a new site signs in as the account it was given
            refuse('owner_only')


def refuse_backup_download():
    """before_request: a database backup holds every session and token, and the copy of the site config beside it the key
    every sealed and encrypted text is made with. The archive of private files holds everybody's documents at once.
    Nothing Frappe serves under /backups leaves the server by the web, for anybody."""
    path = str(getattr(getattr(frappe.local, 'request', None), 'path', '') or '')
    if path.lower().startswith('/backups') or '/backups/' in path.lower():
        refuse('server_only')


@frappe.whitelist(methods=['GET', 'POST'])
def pilot_request(method='', path='', data=None):
    """Frappe's "Cloud Settings" on a site hosted by Frappe: the host's own backups and their download links stay there."""
    if 'backups' in str(path).lower() and not ownership.console():
        refuse('server_only')
    from frappe.integrations.frappe_providers import cloud_settings
    return cloud_settings.pilot_request(method=method, path=path, data=data)


class TransferKeepsAccount:
    """Mixed into Frappe HR's Employee Transfer (`extend_doctype_class`). A move to another company makes a new employee record and
    takes the person's account along. That is the same person with the same account, so whoever may submit the transfer may do it, and
    the link counts as much as it did before."""

    def on_submit(self):
        from erpnext_drive_integrations.custom_hr import hr_writes
        user = frappe.db.get_value('Employee', self.employee, 'user_id') if self.get('create_new_employee_id') else None
        frappe.local.personal_transfer = {'employee': self.employee, 'user': user,
                                          'by': hr_writes.link_setter(self.employee)[0] if user else None}
        try:
            return super().on_submit()
        finally:
            frappe.local.personal_transfer = None


class InsightsSource:
    """Mixed into Insights' data source (`extend_doctype_class`), whose queries run on a connection of their own, past
    every rule of Frappe: no query it sends reads what signs somebody in, and only the HR Head's own reads a personal
    table (personal_insights). Every way it asks (a chart, a query, native
    SQL, a preview, an import into its data store) sends its text through this connection's `query` (mysqlclient)."""

    def _get_ibis_backend(self):
        db = super()._get_ibis_backend()
        connection = getattr(db, 'con', None)
        send = getattr(connection, 'query', None)
        if not callable(send):
            if self.is_site_db and not ownership.console():
                refuse('server_only')        # this site's database over a driver that cannot be watched
            return db
        if not getattr(send, 'p398', False):
            def query(text):
                if not ownership.console():
                    asked = _text(text)
                    if rules.SIGN_IN_TABLES.search(asked) or not personal_insights.allowed(asked):
                        refuse('server_only')
                return send(text)
            query.p398 = True
            connection.query = query
            personal_insights.own_cache(db)
        return db


def _text(query):
    return bytes(query).decode('utf-8', 'replace') if isinstance(query, (bytes, bytearray)) else str(query)


def check():
    """Hourly and at migrate: the role holders against the sealed record, both ways."""
    state = ownership.read()
    if state is None:
        return []
    if state is ownership.UNREADABLE:
        ownership.tampering('the owner record cannot be read')
        return ['unreadable']
    ownership._owner_records()
    found, kept = set(holders()), set(state['admins'])
    wrong = sorted(found ^ kept | set(personal_roles.affected(state)))
    if wrong:
        ownership.tampering('the administrators differ from the record')
        ownership.tell(ownership.users(), 'notice_tampering')
    from erpnext_drive_integrations.custom_hr import installed
    installed.look_again()   # after the look above: it takes off what was written past the guards, and that must have been told
    return wrong


# ---------- the guards ----------

def _roles(rows):
    return {row.get('role') for row in rows or [] if row.get('role')}


def power_roles():
    """The roles that amount to an administrator: the fixed ones and any that may write what makes one."""
    kept = getattr(frappe.local, 'p398_power_roles', None)
    if kept is not None:
        return kept
    found = set(rules.ADMIN_ROLES)
    for doctype in ('DocPerm', 'Custom DocPerm'):
        for row in frappe.get_all(doctype, filters={'parent': ['in', sorted(rules.POWER_DOCTYPES)], 'if_owner': 0},
                                  fields=['role', 'write', 'create']) or []:
            if row.get('write') or row.get('create'):
                found.add(row.get('role'))
    found -= rules.SYSTEM_GIVEN
    found.discard(None)
    frappe.local.p398_power_roles = found
    return found


def _protected(user):
    """Nobody but the person themselves (or the owner, on the phone) changes this account."""
    user = ownership.stored(user)
    if rules.one_account(user, 'Administrator') or ownership.is_owner_account(user):
        return True
    state = ownership.readable()
    return bool(state and (rules.among(user, state['admins']) or rules.among(user, state['paused']))) or \
        rules.among(user, holders())


def _stored_roles(user, table='User'):
    return set(frappe.get_all('Has Role', filters={'parent': user, 'parenttype': table}, pluck='role') or [])


def _profiles(doc):
    return {row.get('role_profile') for row in doc.get('role_profiles') or [] if row.get('role_profile')} | (
        {doc.get('role_profile_name')} if doc.get('role_profile_name') else set())


def _from_profiles(doc, before, changed):
    """Whether these role changes only follow the role profiles the account already had (Frappe saves the accounts of a
    changed profile in a background job; the profile itself is guarded)."""
    kept = _profiles(doc)
    if not kept or kept != _profiles(before):
        return False
    given = set().union(*(_stored_roles(profile, 'Role Profile') for profile in kept))
    return all((role in given) == (role in _roles(doc.get('roles'))) for role in changed)


def _acting(doc):
    """Who changes this account. A verified sign-in through the sign-in service links it before anybody is signed in
    (portal/sso.py `callback`): that is the person's own."""
    user = frappe.session.user
    return doc.name if user in (None, '', 'Guest') and frappe.flags.get('cloud_oidc_claims') else user


def guard_user(doc, method=None, old=None, new=None, merge=False):
    """User validate, before_rename and on_trash: every way an account is saved, renamed or deleted."""
    if _may():
        return
    _guard_user(doc, method, old, new)
    if method not in ('on_trash', 'before_rename'):
        personal_roles.strip(doc)


def _guard_user(doc, method, old, new):
    actor = _acting(doc)
    if method in ('on_trash', 'before_rename'):
        if any(_protected(u) for u in (doc.name, old, new) if u) or _roles(doc.get('roles')) & power_roles():
            refuse('administrator_protected')
        # A renamed or merged account takes the employee along (Employee.user_id), and a deleted one's name could be made again.
        if any(personal_roles.is_person(u) for u in (doc.name, old, new) if u):
            refuse('owner_only')
        return
    before = None if doc.is_new() else (doc.get_doc_before_save() or frappe.get_doc('User', doc.name))
    has, had = _roles(doc.get('roles')), _roles(before.get('roles')) if before else set()
    changed = (has ^ had) & power_roles()
    if changed and not (before and _from_profiles(doc, before, changed)):
        first = actor == 'Administrator' and ownership.read() is not ownership.UNREADABLE and not holders() and not ownership.users() and changed == has & power_roles()
        if not first:   # a new site: the built-in account makes the very first administrator, once
            refuse('owner_phone_only' if not rules.one_account(doc.name, actor) or changed & has else 'leave_on_phone_only')
        wizard = getattr(frappe.local, WIZARD_LOCAL, None)
        if wizard and not before and wizard['made'] is None:
            wizard['made'] = doc.name
    personal_roles.guard_user(doc, before, actor)
    own = rules.one_account(doc.name, actor)
    if not before or own or not _protected(doc.name):
        if before and own and bool(doc.get('enabled')) != bool(before.get('enabled')) and _protected(actor):
            refuse('administrator_protected')   # stepping down, not switching off, so the last one never vanishes
        return
    others = {r for r in has ^ had if r not in rules.SYSTEM_GIVEN}
    if others and not _from_profiles(doc, before, others):
        refuse('administrator_protected')
    for field in rules.PROTECTED_FIELDS:
        now, was = _shown(doc.get(field)), _shown(before.get(field))
        if field in ('new_password', 'api_secret') and now and set(now) == {'*'}:
            continue   # Frappe's mask of an unchanged secret
        if now != was:
            refuse('administrator_protected')
    if _profiles(doc) != _profiles(before) or _names(doc, 'block_modules', 'module') != _names(before, 'block_modules', 'module') \
            or _names(doc, 'social_logins', 'provider', 'userid') != _names(before, 'social_logins', 'provider', 'userid'):
        refuse('administrator_protected')


def _shown(value):
    return '' if value in (None, '', 0, '0', False) else str(int(value) if value is True else value)


def _names(doc, table, *fields):
    return sorted(tuple(str(row.get(f) or '') for f in fields) for row in doc.get(table) or [])


def after_user(doc, method=None):
    """User on_update: a change that was allowed is taken into the sealed record."""
    state = ownership.readable()
    if state is None or doc.name in BUILT_IN:
        return
    holds = method != 'after_delete' and ADMIN_ROLE in _roles(doc.get('roles'))
    if holds == rules.among(doc.name, state['admins']):
        return
    with ownership.change() as state:
        others = {u for u in state['admins'] if not rules.one_account(u, doc.name)}
        state['admins'] = sorted({*others, doc.name} if holds else others)


def after_user_deleted(doc, method=None):
    after_user(doc, 'after_delete')
    from erpnext_drive_integrations.custom_hr import installed
    installed.deleted(doc.name)


def after_rename(doc, method=None, old=None, new=None, merge=False):
    """A rename is allowed on the server only; the record follows it."""
    state = ownership.readable()
    if state is None or not old or not new:
        return
    with ownership.change() as state:
        state['admins'] = sorted({new if rules.one_account(u, old) else u for u in state['admins']})
        state['paused'] = {new if rules.one_account(u, old) else u: kept for u, kept in state['paused'].items()}
        if state['owner'] and rules.one_account(state['owner']['user'], old):
            state['owner']['user'] = new
        from erpnext_drive_integrations.custom_hr import installed
        installed.renamed(state, old, new)


def guard_role_row(doc, method=None):
    """Has Role on its own (Frappe's REST writes child rows directly), of an account or of a role profile."""
    if _may():
        return
    before = doc.get_doc_before_save() if callable(getattr(doc, 'get_doc_before_save', None)) else None
    for row in (doc, before):
        if not row or row.get('parenttype') not in ('User', 'Role Profile'):
            continue
        if row.get('role') in power_roles():
            refuse('owner_phone_only')
        if row.get('parenttype') == 'User' and _protected(row.get('parent')) and row.get('role') not in rules.SYSTEM_GIVEN \
                and not rules.one_account(row.get('parent'), frappe.session.user):
            refuse('administrator_protected')
        personal_roles.guard_role_row(row, method)


def guard_profile_row(doc, method=None):
    """User Role Profile on its own: a profile put on an account."""
    if _may():
        return
    if _protected(doc.get('parent')):
        refuse('administrator_protected')
    given = _stored_roles(doc.get('role_profile'), 'Role Profile')
    if given & power_roles() or given & personal_roles.opening_roles() and method != 'on_trash':
        refuse('owner_phone_only')
    if method != 'on_trash':
        personal_roles._refuse_roles(doc.get('parent'), given, frappe.session.user)


def guard_account_row(doc, method=None):
    """User Social Login, Block Module and User Email rows on their own: an administrator's sign-in is their own."""
    if _may() or doc.get('parenttype') != 'User' or rules.one_account(doc.get('parent'), frappe.session.user):
        return
    if _protected(doc.get('parent')):
        refuse('administrator_protected')
    if doc.get('doctype') in (None, 'User Social Login') and personal_roles.is_person(doc.get('parent')):
        refuse('owner_only')


def guard_profile(doc, method=None, old=None, new=None, merge=False):
    """Role Profile: one that contains an administrator's role is changed on the server only, and so is the profile an
    administrator holds."""
    if _may():
        return
    has = _roles(doc.get('roles')) if method != 'on_trash' else set()
    had = _stored_roles(doc.name, 'Role Profile') if method == 'on_trash' or not doc.is_new() else set()
    if (has | had) & power_roles():
        refuse('server_only')
    if merge and _stored_roles(new, 'Role Profile') & (power_roles() | personal_roles.opening_roles()):
        refuse('server_only')
    if (has - had) & personal_roles.opening_roles():
        refuse('owner_phone_only')
    gained = _stored_roles(new, 'Role Profile') - had if merge else has - had
    if has == had and not gained:
        return
    holders = frappe.get_all('User Role Profile', filters={'role_profile': doc.name, 'parenttype': 'User'}, pluck='parent') or []
    if any(_protected(user) for user in holders):
        refuse('administrator_protected')
    for user in holders:   # their accounts are saved by a job of Frappe later, as nobody's doing
        personal_roles._refuse_roles(user, gained, frappe.session.user)


def guard_role(doc, method=None, old=None, new=None, merge=False):
    """Role: an administrator's role is never changed, renamed, switched off or deleted from a screen, and none that opens records of
    people is renamed. No role at all is merged there: Frappe writes the new name into every account by a query, so whoever holds the
    emptiest role would hold the other one, and no rule about giving a role is asked."""
    if _may():
        return
    named = {str(each).strip().casefold() for each in (doc.name, old, new) if each}
    kept = power_roles()
    if method == 'before_rename':
        kept = kept | personal_roles.opening_roles() | personal_rules.PAYING | personal_rules.EVERYDAY | personal_roles.WITH_PEOPLE
    if merge or named & {each.casefold() for each in kept if each}:
        refuse('server_only')


# Merging one of these moves what is known about a person to somebody else: Frappe writes the other name into every record.
_OF_PEOPLE = personal_rules.RIGHTS | frozenset((*personal_rules.COPIES, *personal_rules.CHILDREN, 'User', 'Department'))


def guard_merge(doc, method=None, old=None, new=None, merge=False):
    """Every record type, before_rename: two employees, accounts, departments (their approvers), personal records or employees' bank
    accounts become one only by the HR Head, the owner or the server."""
    if not merge or _links_accounts(frappe.session.user):
        return
    about = doc.get('doctype')
    if about in _OF_PEOPLE or about in personal_rules.OF_A_PARTY and any(
            frappe.db.get_value(about, each, 'party_type') == 'Employee' for each in (old or doc.name, new)):
        refuse('owner_only')


def guard_permission(doc, method=None):
    """Custom DocPerm (the permission editors, their resets and copies): who may write accounts, roles, permissions,
    server code, sign-ins or the owner record, or open personal records or payments, is not changed from a screen."""
    if not _may() and doc.get('parent') in rules.POWER_DOCTYPES | personal_rules.RIGHTS | personal_rules.MONEY_RIGHTS | {'Access Log'}:
        refuse('server_only')


def guard_custom_role(doc, method=None):
    """Custom Role (the roles that may open a report): not for one over personal records or payments. The setup wizard of a new site makes
    such rows, and so does the first company of a country later (`COUNTRY_REPORTS`): a new row passes when it is exactly one of those."""
    if method == 'validate' and doc.get('report') in COUNTRY_REPORTS and not doc.get('page') and doc.is_new() \
            and COUNTRY_REPORTS[doc.get('report')] == {row.get('role') for row in doc.get('roles') or []}:
        return
    about = doc.get('ref_doctype') or doc.get('report') and frappe.db.get_value('Report', doc.get('report'), 'ref_doctype')
    if not _may() and about in personal_rules.RIGHTS | personal_rules.MONEY_RIGHTS:
        refuse('server_only')


def guard_property(doc, method=None):
    """Property Setter (Customize Form too): no personal field leaves its level, and none is shown or copied elsewhere."""
    if _may():
        return
    about, field, what, value = doc.get('doc_type'), doc.get('field_name'), doc.get('property'), doc.get('value')
    if about == 'Employee' and (field in personal_rules.EMPLOYEE_LEVELS or what in ('permlevel', 'fetch_from', *personal_rules.SHOWING)) \
            or field in personal_rules.HIDDEN.get(about, ()) or about in personal_rules.RIGHTS | {'Access Log'} and what == 'permlevel' \
            or what in personal_rules.SHOWING and set(re.split(r'[\s,]+', str(value or ''))) & set(personal_rules.HIDDEN.get(about, ())) \
            or personal_doors.names_with(about, field, what, value) \
            or about in _WHOLE and (what == 'is_virtual' or what == 'options' and getattr(_link(about, field), 'is_virtual', 0)) \
            or what == 'fetch_from' and _fetches(about, value) or what in ('options', 'fieldtype') and _feeds(about, field, **{what: value}):
        refuse('server_only')


def keep_level(doc, method=None):
    """Custom Field, before_validate (Frappe asks it also while the wizard skips `validate`): Frappe HR makes PAN and the like on Employee with the
    first company in India, so they have their level from the first moment and not only after the next migrate."""
    if doc.get('dt') == 'Employee' and doc.get('fieldname') in personal_rules.EMPLOYEE_LEVELS:
        doc.set('permlevel', personal_rules.EMPLOYEE_LEVELS[doc.get('fieldname')])
    # ERPNext's fields for Italy copy the number of any bank account, also a person's, into an invoice without asking who may read
    # it. They are made without the copying, and whoever writes the invoice types the number.
    elif doc.get('dt') == 'Payment Schedule' and doc.get('fetch_from') and ITALY.get(doc.get('fieldname')) == doc.get('fetch_from'):
        doc.set('fetch_from', None)
        doc.set('read_only', 0)


def guard_custom_field(doc, method=None):
    """A personal field of Employee is never deleted or changed. A new one passes with its level (`keep_level`) when it shows its value
    nowhere else; so does the second company of a country, which writes the same fields again and changes nothing."""
    if _may():
        return
    about, field = doc.get('dt'), doc.get('fieldname')
    if about == 'Employee' and field in personal_rules.EMPLOYEE_LEVELS and (
            method == 'on_trash' or int(doc.get('permlevel') or 0) != personal_rules.EMPLOYEE_LEVELS[field]
            or any(doc.get(each) for each in personal_rules.SHOWN) or not doc.is_new() and _field_changed(doc)) \
            or method != 'on_trash' and (
            doc.get('is_virtual') and about in _WHOLE
            or any(personal_doors.names_with(about, field, what, doc.get(what)) for what in ('options', 'default'))
            or _fetches(about, doc.get('fetch_from'), {field: doc}) or _feeds(about, field, fieldtype=doc.get('fieldtype'), options=doc.get('options'))):
        refuse('server_only')


# Frappe computes a virtual field from its options with the whole record in hand, hidden fields too: not on a record that has any.
_WHOLE = personal_rules.RIGHTS | {*personal_rules.HIDDEN, 'Bank Account'}


def _field_changed(doc):
    """Whether a stored Custom Field gets another setting. Its level is `keep_level`'s; what cannot be compared has changed."""
    before = doc.get_doc_before_save()
    if not before:
        return True
    said = lambda each, key: '' if each.get(key) in (None, 0, '0') else str(each.get(key))
    keys = {key for each in (before, doc) for key in (each if isinstance(each, dict) else each.as_dict())}
    return any(said(before, key) != said(doc, key) for key in keys - _NO_SETTING if not key.startswith('__'))


_NO_SETTING = {'permlevel', 'modified', 'modified_by', 'creation', 'owner', 'idx', 'docstatus', 'doctype', 'name'}


class CustomizeGuard:
    """Mixed into Frappe's Customize Form (`extend_doctype_class`), which writes a changed custom field with `db_update`, past every hook. It
    asks the same guard; standard fields go by way of Property Setter, and new and deleted ones have their hooks."""

    def update_in_custom_field(self, df, i):
        from frappe.custom.doctype.customize_form.customize_form import docfield_properties
        name = frappe.db.exists('Custom Field', {'dt': self.doc_type, 'fieldname': df.get('fieldname')})
        if name and not _may():
            keys = [key for key in docfield_properties if key != 'idx']
            differs = lambda other: [key for key in keys if (df.get(key) or None) != (other.get(key) or None)]
            if self.doc_type == 'Employee' and df.get('fieldname') in personal_rules.EMPLOYEE_LEVELS:
                # Against what the form showed: its level may stand in a Property Setter and not in the field itself.
                if differs(frappe.get_meta('Employee', cached=False).get_field(df.get('fieldname'))):
                    refuse('server_only')
            else:
                field = frappe.get_doc('Custom Field', name)
                if changed := differs(field):
                    for key in changed:
                        field.set(key, df.get(key))
                    guard_custom_field(field, 'validate')
        return super().update_in_custom_field(df, i)


def _link(doctype, name, also=None):
    if also and name in also:
        return also[name]
    try:
        return frappe.get_meta(doctype).get_field(name)
    except Exception:  # noqa: BLE001
        return None


def _fetches(doctype, path, also=None):
    """Whether this "fetch from" copies personal data. `also`: {fieldname: field} not stored yet."""
    return bool(path) and personal_rules.fetches_personal(path, _link(doctype, str(path).strip().split('.')[0], also))


def _feeds(doctype, name, **changed):
    """Whether another field of this record type fetches through the link `name`, and would copy personal data once the link is
    `changed`."""
    try:
        fields = list(frappe.get_meta(doctype).fields)
    except Exception:  # noqa: BLE001 - what cannot be read is taken for one that would
        return True
    link = dict({key: getattr(_link(doctype, name), key, None) for key in ('fieldtype', 'options')}, **changed)
    return any(personal_rules.fetches_personal(field.get('fetch_from'), link) for field in fields
               if str(field.get('fetch_from') or '').strip().startswith(f'{name}.'))


def _copies_people(doc):
    """Whether a field of this record type fetches personal data, or names a table that does."""
    fields = {field.get('fieldname'): field for field in doc.get('fields') or []}
    return any(_fetches(doc.name, field.get('fetch_from'), fields) for field in fields.values())


def guard_share(doc, method=None):
    """DocShare: such a record is never shared for writing. The one row left through: a person's own account with that person, which
    Frappe writes at every save of an account, whoever saves it (`User.share_with_self`); what may be changed there is `guard_user`'s."""
    if doc.get('share_doctype') == 'User' and doc.get('user') and doc.get('user') == doc.get('share_name') and not doc.get('everyone'):
        return
    if not _may() and doc.get('share_doctype') in rules.POWER_DOCTYPES and (doc.get('write') or doc.get('share')):
        refuse('server_only')


def guard_doctype(doc, method=None, old=None, new=None, merge=False):
    """DocType: the rights written in the record types themselves. A new one named as a table that is there already takes
    that table, so none is ever called Sessions."""
    if not _may() and ({doc.name, old, new} & (rules.POWER_DOCTYPES | personal_rules.RIGHTS | personal_rules.MONEY_RIGHTS)
                       or any(str(n or '').strip().casefold() == 'sessions' for n in (doc.name, old, new))
                       or method == 'validate' and _copies_people(doc)):
        refuse('server_only')


def guard_server_only(doc, method=None, old=None, new=None, merge=False):
    """Server Script, Package Import, Social Login Key, LDAP Settings: each could make an administrator or sign somebody
    in as another person. Installed Applications says whether the setup wizard may run, which makes one too. Changed on
    the server only."""
    if not _may():
        refuse('server_only')


def guard_oauth_client(doc, method=None, old=None, new=None, merge=False):
    """OAuth Client: one that asks nobody (`skip_authorization`) hands whoever opens a link a token of their account, and
    so does a known one whose return address is changed. From a request comes only a new client that asks."""
    if not _may() and (method != 'validate' or not doc.is_new() or doc.get('skip_authorization')):
        refuse('server_only')


def guard_report(doc, method=None):
    """Report: no query reads what signs somebody in (sessions, tokens, the table of passwords), nor a personal table (a
    report runs past the record rights, for every role on it)."""
    query = str(doc.get('query') or '')
    if not _may() and (rules.SIGN_IN_TABLES.search(query) or personal_rules.reads_personal(query) or personal_rules.reads_money(query)
                         or personal_rules.reads_inside(query) or not personal_insights.only_open(query, personal_rules.OPEN_REPORTS)):
        refuse('server_only')


def may_see_token(doc, ptype=None, user=None):
    """OAuth Bearer Token and OAuth Authorization Code: the row holds the token itself, so each sees only their own."""
    return rules.one_account(doc.get('user'), user or frappe.session.user)


def tokens_shown(user=None, doctype='OAuth Bearer Token'):
    return f"`tab{doctype}`.`user` = {frappe.db.escape(user or frappe.session.user)}"


# ---------- the setup wizard ----------

def _in_use():
    """Whether this site has an owner or administrators (or had: a record that cannot be read)."""
    return ownership.read() is ownership.UNREADABLE or bool(holders() or ownership.users())


def _wizard(call, values):
    """Frappe's setup wizard makes an account with every role and sets passwords, for whoever calls it while the site
    says it is not set up. It runs on a new site only; later on the server."""
    if _in_use() and not ownership.console():
        refuse('server_only')
    from frappe.desk.page.setup_wizard import setup_wizard
    if call == 'setup_complete' and not ownership.console():
        setattr(frappe.local, WIZARD_LOCAL, {'made': None})
    try:
        return getattr(setup_wizard, call)(**values)
    finally:
        setattr(frappe.local, WIZARD_LOCAL, None)


def _made_by_wizard(user):
    """Whether this is the first administrator the running wizard made in this very request; answered once."""
    wizard = getattr(frappe.local, WIZARD_LOCAL, None)
    if not wizard or not rules.one_account(wizard['made'], user):
        return False
    setattr(frappe.local, WIZARD_LOCAL, None)
    return True


@frappe.whitelist()
def setup_complete(args=None):
    return _wizard('setup_complete', {'args': args})


@frappe.whitelist()
def initialize_system_settings_and_user(system_settings_data=None, user_data=None):
    return _wizard('initialize_system_settings_and_user', {'system_settings_data': system_settings_data,
                                                           'user_data': user_data})


@frappe.whitelist(methods=['POST'])
def complete_app_setup(country=None, currency=None, timezone=None, language=None, enable_telemetry=None,
                       allow_recording_first_session=None):
    return _wizard('complete_app_setup', {
        'country': country, 'currency': currency, 'timezone': timezone, 'language': language,
        'enable_telemetry': enable_telemetry, 'allow_recording_first_session': allow_recording_first_session})


def guard_user_permission(doc, method=None):
    """User Permission: another person's rows narrow what an administrator or the owner can open. Only rows by employee
    and company, which the system itself keeps, are left to others."""
    if _may():
        return
    own, by_person = rules.one_account(doc.get('user'), frappe.session.user), doc.get('allow') in ('Employee', 'Company')
    if own and by_person and personal_roles._administrator(frappe.session.user) and not (getattr(doc, 'flags', None) or {}).get('ignore_permissions'):
        refuse('owner_only')   # the rows that keep an administrator to their own employee record are not theirs to change
    if own or by_person:
        return
    if _protected(doc.get('user')):
        refuse('administrator_protected')
    if personal_roles.is_head(doc.get('user')):
        refuse('owner_only')


@frappe.whitelist()
def clear_user_permissions(user, for_doctype):
    """Frappe's button deletes the rows of an account past every document rule. Here each row is asked for."""
    frappe.only_for('System Manager')
    rows = frappe.get_all('User Permission', filters={'user': user, 'allow': for_doctype}, pluck='name') or []
    for name in rows:
        frappe.delete_doc('User Permission', name)
    return len(rows)


@frappe.whitelist()
def add_user_permissions(data):
    """Frappe's button removes and replaces rows directly in the table."""
    values = frappe.parse_json(data) or {}
    guard_user_permission({'user': values.get('user'), 'allow': values.get('doctype')})
    from frappe.core.doctype.user_permission import user_permission
    return user_permission.add_user_permissions(data)


@frappe.whitelist(methods=['POST'])
def create_user(employee, email=None, create_user_permission=0):
    """ERPNext's button on an employee writes the link straight into the table, before any rule is asked."""
    if not _links_accounts(frappe.session.user):
        refuse('owner_only')
    from erpnext.setup.doctype.employee import employee as original
    return original.create_user(employee, email, create_user_permission)


def _to_an_administrator(value, actor):
    """Whether this account is an administrator's or belongs to no employee."""
    return bool(value) and (rules.one_account(value, actor) or _protected(value) or not personal_roles._active_employee(value))


def _links_accounts(actor):
    """The HR Head, the owner (also one who is no administrator) and the server."""
    return _may() or personal_data_sees_all(actor) or rules.among(actor, ownership.users())


def guard_employee(doc, method=None):
    """Employee validate: only the HR Head, the owner and the server link an account to an employee or change such a link (whoever holds
    the account sees that person's records); and an administrator puts no administrator above others."""
    actor = frappe.session.user
    from erpnext_drive_integrations.custom_hr import hr_writes
    moved = hr_writes.moved_from(doc)
    if _links_accounts(actor) or moved and doc.get('user_id') and doc.get('user_id') == moved['user']:
        return
    before = None if doc.is_new() else (doc.get_doc_before_save() or frappe.get_doc('Employee', doc.name))

    def changed(field):
        return (doc.get(field) or None) != ((before.get(field) if before else None) or None)
    if changed('user_id') or before is None and doc.get('create_user_automatically'):
        refuse('owner_only')
    if not personal_roles._administrator(actor):
        return
    if any(changed(field) and _to_an_administrator(doc.get(field), actor) for field in ('leave_approver', 'expense_approver', 'shift_request_approver')):
        refuse('owner_only')
    if changed('reports_to') and doc.get('reports_to') and _to_an_administrator(
            frappe.db.get_value('Employee', doc.get('reports_to'), 'user_id'), actor):
        refuse('owner_only')


def guard_department(doc, method=None):
    """Department validate: nor does an administrator name an administrator as the approver of a department."""
    actor = frappe.session.user
    if _may() or not personal_roles._administrator(actor) or personal_data_sees_all(actor):
        return
    before = None if doc.is_new() else (doc.get_doc_before_save() or frappe.get_doc('Department', doc.name))
    for table in ('leave_approvers', 'expense_approvers', 'shift_request_approver'):
        was = {row.get('approver') for row in (before.get(table) if before else None) or []}
        if any(_to_an_administrator(row.get('approver'), actor) for row in doc.get(table) or [] if row.get('approver') not in was):
            refuse('owner_only')


def personal_data_sees_all(user):
    from erpnext_drive_integrations.custom_hr import personal_data
    return personal_data.sees_all(user)


@frappe.whitelist(methods=['POST'])
def console_execute(doc):
    """In the place of the System Console's own call (override_whitelisted_methods): it runs code and reads every table
    past every right, personal records too, so it works on the server only."""
    if not ownership.console():
        refuse('server_only')
    from frappe.desk.doctype.system_console import system_console
    return system_console.execute_code(doc)
