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

import frappe

from erpnext_drive_integrations.custom_hr import owner_rules as rules
from erpnext_drive_integrations.custom_hr import ownership

ADMIN_ROLE = rules.ADMIN_ROLE
BUILT_IN = ('Administrator', 'Guest')
AUTHORITY_LOCAL = 'p398_authority'
WIZARD_LOCAL = 'p398_wizard'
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
    """The administrators who can act: enabled and not paused."""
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
    """Whether an administrator stays who can act: enabled, not paused, with an enrolled phone key (as `last_admin`
    has always counted)."""
    return any(_phone_ready(u) for u in state['admins']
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
        others = active(state, but=actor)
    ownership.record(f'{person} made an administrator')
    ownership.tell([person], 'notice_you_are_admin')
    ownership.tell([u for u in others if u != person], 'notice_admin_added', name=ownership.full_name(person))
    return {'code': 'done', 'user': person}


def remove(user):
    """The owner removes an administrator (a paused one too; the pause then stays until the owner lifts it). When no
    other one who can act is left, the owner becomes the administrator first."""
    actor = ownership.signed_owner()
    with ownership.change() as state:
        person = _admin_named(user, state)
        handed = _hand_to_owner(state, person)
        _set_role(person, False)
        state['admins'] = [u for u in state['admins'] if u != person]
        others = active(state, but=actor)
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
        others = active(state)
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
        if rules.among(person, state['paused']):
            refuse('already_paused', frappe.ValidationError)
        state['paused'][person] = {'by': actor, 'at': ownership.now().isoformat(), 'reason': reason}
    told = ownership.tell(ownership.users(), 'notice_admin_paused', name=ownership.full_name(person), by=ownership.full_name(actor))
    steps = {'face_phones': admin_tools._step(lambda: admin_tools._revoke_phones(person, reason)),
             'phone_key': admin_tools._step(lambda: admin_tools._suspend_key(person, reason)),
             'sessions': admin_tools._step(lambda: admin_tools._end_sessions(person, reason)),
             'api_key': admin_tools._step(lambda: _end_api_key(person))}
    failed = sorted(name for name, step in steps.items() if step['outcome'] == admin_tools.FAILED)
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
    """Only the owner lifts a pause. The phone key works again; the person signs in anew."""
    from erpnext_drive_integrations.custom_hr import presence, signin_service
    actor = ownership.signed_owner()
    with ownership.change() as state:
        person = next((u for u in state['paused'] if rules.one_account(u, str(user or '').strip())), None)
        if not person:
            refuse('not_paused', frappe.ValidationError)
        by = state['paused'].pop(person)['by']
        try:
            signin_service.lift_suspension(person, 'administrator pause lifted by the owner')
        except signin_service.Unavailable as error:
            presence.refuse(f'The sign-in service could not be used: {error}', 'signin_service_error',
                            frappe.ValidationError)
    ownership.record(f'the pause of {person} was lifted')
    ownership.tell([u for u in (person, by) if not rules.one_account(u, actor)], 'notice_admin_lifted',
                   name=ownership.full_name(person))
    return {'code': 'done', 'user': person}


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
                      'may_pause': not rules.among(each, owners) and not rules.one_account(each, user) and not stopped
                      and each in state['admins'] and is_admin(user, state)})
    return {'items': items, 'count': len(items), 'may_add': owner, 'may_leave': is_admin(user, state)}


# ---------- every request ----------

def check_request():
    """After Frappe signed the caller in (auth_hooks), whatever they came with: a paused administrator does nothing, and
    neither does an account that holds the administrator's role without being in the sealed record."""
    user = frappe.session.user
    if user in (None, '', *BUILT_IN):
        return
    state = ownership.read()
    if state is None:
        return
    if state is ownership.UNREADABLE:   # who is paused is not known: nobody with the role goes on (the server repairs)
        if ADMIN_ROLE in set(frappe.get_roles(user)):
            refuse('owner_record_unreadable')
        return
    if rules.among(user, state['paused']):
        refuse('admin_paused', frappe.AuthenticationError)
    if not rules.among(user, state['admins']) and ADMIN_ROLE in set(frappe.get_roles(user)):
        ownership.tampering('an account holds the administrator role without the owner')
        refuse('admin_not_confirmed')


def refuse_login(login_manager):
    """on_login: a signed-in person who takes on another account (Frappe's "Impersonate" and `login_as`) never gets an
    administrator's, the owner's or the built-in one; and nobody signs in as a paused person. The one exception is the
    setup wizard of a new site, whose last step signs in as the administrator it just made (`_made_by_wizard`)."""
    target, user = ownership.stored(login_manager.user), frappe.session.user
    if target == 'Guest' or getattr(frappe.local, 'request', None) is None:
        return
    state = ownership.read()
    if state is ownership.UNREADABLE:
        if target not in BUILT_IN and ADMIN_ROLE in set(frappe.get_roles(target)):
            refuse('owner_record_unreadable')
    elif state and rules.among(target, state['paused']):
        refuse('admin_paused', frappe.AuthenticationError)
    if user not in (None, '', 'Guest') and not rules.one_account(user, target) and not frappe.flags.get('cloud_oidc_claims') \
            and _protected(target) and not _made_by_wizard(target):
        refuse('administrator_protected')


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


class InsightsSource:
    """Mixed into Insights' data source (`extend_doctype_class`), whose queries run on a connection of their own, past
    every rule of Frappe: no query it sends reads what signs somebody in. Every way it asks (a chart, a query, native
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
                if rules.SIGN_IN_TABLES.search(_text(text)) and not ownership.console():
                    refuse('server_only')
                return send(text)
            query.p398 = True
            connection.query = query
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
    found, kept = set(holders()), set(state['admins'])
    wrong = sorted(found ^ kept)
    if wrong:
        ownership.tampering('the administrators differ from the record')
        ownership.tell(ownership.users(), 'notice_tampering')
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
    actor = _acting(doc)
    if method in ('on_trash', 'before_rename'):
        if any(_protected(u) for u in (doc.name, old, new) if u) or _roles(doc.get('roles')) & power_roles():
            refuse('administrator_protected')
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
        if row.get('parenttype') == 'User' and _protected(row.get('parent')) and row.get('role') not in rules.SYSTEM_GIVEN:
            refuse('administrator_protected')


def guard_profile_row(doc, method=None):
    """User Role Profile on its own: a profile put on an account."""
    if _may():
        return
    if _protected(doc.get('parent')):
        refuse('administrator_protected')
    if _stored_roles(doc.get('role_profile'), 'Role Profile') & power_roles():
        refuse('owner_phone_only')


def guard_account_row(doc, method=None):
    """User Social Login, Block Module and User Email rows on their own: an administrator's sign-in is their own."""
    if not _may() and doc.get('parenttype') == 'User' and not rules.one_account(doc.get('parent'), frappe.session.user) \
            and _protected(doc.get('parent')):
        refuse('administrator_protected')


def guard_profile(doc, method=None, old=None, new=None, merge=False):
    """Role Profile: one that contains an administrator's role is changed on the server only, and so is the profile an
    administrator holds."""
    if _may():
        return
    has = _roles(doc.get('roles')) if method != 'on_trash' else set()
    had = _stored_roles(doc.name, 'Role Profile') if method == 'on_trash' or not doc.is_new() else set()
    if (has | had) & power_roles():
        refuse('server_only')
    if merge and _stored_roles(new, 'Role Profile') & power_roles():
        refuse('server_only')
    if has != had and any(_protected(u) for u in frappe.get_all(
            'User Role Profile', filters={'role_profile': doc.name, 'parenttype': 'User'}, pluck='parent') or []):
        refuse('administrator_protected')


def guard_role(doc, method=None, old=None, new=None, merge=False):
    """Role: an administrator's role is never changed, renamed, merged, switched off or deleted from a screen."""
    if not _may() and ({doc.name, old, new} - {None}) & power_roles():
        refuse('server_only')


def guard_permission(doc, method=None):
    """Custom DocPerm (the permission editors, their resets and copies): who may write accounts, roles, permissions,
    server code, sign-ins or the owner record is not changed from a screen."""
    if not _may() and doc.get('parent') in rules.POWER_DOCTYPES:
        refuse('server_only')


def guard_share(doc, method=None):
    """DocShare: such a record is never shared for writing."""
    if not _may() and doc.get('share_doctype') in rules.POWER_DOCTYPES and (doc.get('write') or doc.get('share')):
        refuse('server_only')


def guard_doctype(doc, method=None, old=None, new=None, merge=False):
    """DocType: the rights written in the record types themselves. A new one named as a table that is there already takes
    that table, so none is ever called Sessions."""
    if not _may() and ({doc.name, old, new} & rules.POWER_DOCTYPES
                       or any(str(n or '').strip().casefold() == 'sessions' for n in (doc.name, old, new))):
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
    """Report: no query reads what signs somebody in (sessions, tokens, the table of passwords)."""
    if not _may() and rules.SIGN_IN_TABLES.search(str(doc.get('query') or '')):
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
    if _may() or rules.one_account(doc.get('user'), frappe.session.user) or doc.get('allow') in ('Employee', 'Company'):
        return
    if _protected(doc.get('user')):
        refuse('administrator_protected')


@frappe.whitelist(methods=['POST'])
def console_execute(doc):
    """In the place of the System Console's own call (override_whitelisted_methods): code runs on the server only; an
    SQL query, which Frappe lets only read, works as before (the owner record reads as a sealed text), but for the tables
    that hold what signs somebody in."""
    from frappe.desk.doctype.system_console import system_console
    asked = frappe.parse_json(doc) or {}
    if asked.get('type') != 'SQL' or rules.SIGN_IN_TABLES.search(str(asked.get('console') or '')):
        refuse('server_only')
    return system_console.execute_code(doc)
