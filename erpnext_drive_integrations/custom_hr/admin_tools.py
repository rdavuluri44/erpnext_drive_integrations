"""The admin's phone screens (owner, 6 December 2026): "block this person now" and read-only lists.

All of it is for the admin (the user Administrator or a System Manager), on the key phone only (`phone_only`
otherwise; an Apple sign-in never counts). The lists change nothing, hold no secret and are capped.

* `block_person` (the app's `person_block`): for one person, with a reason, in three steps that each report their own
  outcome, so one failing never hides the others: `face_phones` (every face phone of the person is revoked by
  `face_phone.revoke`), `phone_key` (the sign-in service suspends the person's phone key, as an HR-confirmed
  presence incident does) and `sessions` (every sign-in session of the person ends: at once in the ERP's registry
  with their app tokens, and at the sign-in service in every application, as the kill switch does), and `chat`, which has a sign-in
  service of its own. The person's phones get no more alerts. Never for
  oneself, never the owner; another administrator is paused instead (administrators.pause, P398). Recorded in the Activity Log
  (subject `block-person`) and the admin alerted (no names); a block the database undid is alerted as not finished
  until the person is blocked (`tell_unfinished`). The block leaves a mark of its own (`Key Mark`: who, when, why), written in the
  key's step before the sign-in service is asked, and kept also when that one fails. While it stands, HR's Lift of an incident
  closes the incident and leaves the key as it is (owner, 28 December 2026). `face_phone_lift` is as before.
* `block_state` (the app's `person_block_state`) and `unblock_person` (`person_unblock`, P411; owner and MD, 28 December 2026): an
  administrator lets a blocked person in again. Who blocked them, when and why; then, with a reason and the fingerprint, the marks end and
  the key is opened, unless HR's suspension for an incident stands. `block` names all marks that stand, so a block that came in between
  stays (`newer_block`). It counts only with signal. When the sign-in service does not answer, or the database undoes the call, the marks
  stand and the key is closed again (`_close_again`; `close_blocked_keys` looks every five minutes).
* On the server only (`bench execute`), for when no administrator has a working key phone: `let_in_again` does the same without a phone;
  `earlier_blocks` lists the blocks in the Activity Log that have no mark, for an administrator to check. It changes nothing.
* `face_phone_list`, `blocked_tablets`: the lists the admin's screens call revoke, lift and `tablet_allow` from.
  `face_phone_list` also answers the HR Head (HR Manager), who already removes and lifts face phones (NP-14); each
  person on it comes with a name and role word (NM-1).
* `request_trace` (TR-1): what one person's or one phone's latest app requests got (portal/trace.py).

Each step's outcome is `done`, `nothing_to_do` or `failed` (with a `code`), for `chat` also `not_set_up`. Refusals: `phone_only`, `not_allowed`,
`own_request`, `reason_needed`, `not_found`, `last_admin`, `newer_block`, `admin_paused`, `signin_service_error` (a list that could not be
read, the lock-out check, or an unblock that is not finished) and the refusals of every approval (`no_check_in`, `away_today`, `key_suspended`).
Docs: `docs/guides/device-and-presence.md`, SOP `docs/sop/block-a-person-now.md`.
"""
import hashlib
import random

import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import presence
from erpnext_drive_integrations.custom_hr import presence_rules as rules

RECORD = 'block-person'
LIST_CAP = 500   # as the sign-up `pending` list
DONE, NOTHING, FAILED = 'done', 'nothing_to_do', 'failed'
NOT_SET_UP = 'not_set_up'   # only the step `chat`
NOT_DONE = (FAILED, NOT_SET_UP)
NOT_ASKED = 'chat_not_asked'   # the step's code when it broke here: nothing may be remembered, so it may not be tried again
CHAT_LEFT, CHAT_BY_HAND = 'Chat may still be open. We keep trying for a day.', 'Chat may still be open. End it by hand.'
CHAT_NAME_FIELD = 'custom_chat_name'   # chat_rooms.sync's User field, as in app_start
# Both agreed by the owner, 22 December 2026 (#225, P319).
UNFINISHED = 'A block of a person was not finished. Open the app and block the person again.'
TOKEN_LEFT = "Not done: this person's phone may still send waiting work. Block the person again."
# The key is suspended and the block's own mark is missing (`mark_not_kept`): only a new block writes it. Owner, 29 December 2026.
MARK_MISSING = 'Block not finished. Block again.'
# P411: the rare answers of an unblock, agreed by the owner, 29 December 2026; the app goes by the code. `nothing_to_do` is an answer and sends no text.
UNBLOCK_TEXTS = {'nothing_to_do': 'Already unblocked.',
                 'newer_block': 'Blocked again meanwhile. Look again.',
                 'own_request': 'Another admin must do this.',
                 'admin_paused': 'Only the owner can lift this.',
                 'signin_service_error': 'Unblock not finished. Do it again.'}
PHONE = 'Field Face Phone'
MARK = 'Key Mark'   # as presence.MARK


def text(value):
    return None if value in (None, '') else str(value)


def require_phone():
    if presence.request_device() != rules.PHONE:
        presence.refuse(_('Only your phone can do this.'), rules.PHONE_ONLY)


def require_admin():
    from erpnext_drive_integrations.custom_hr import access
    user = frappe.session.user
    require_phone()
    if not access.is_manager(user):
        presence.refuse(_('Only the admin can do this.'), 'not_allowed', frappe.PermissionError)
    return user


def full_name(user):
    """The person's full name: their Employee record's, else the account's mail address (P198); None when unknown."""
    if not user:
        return None
    employee = frappe.db.get_value('Employee', {'user_id': user}, 'employee_name')
    return employee or frappe.db.get_value('User', user, 'name') or None


def face_phone_list():
    """Every Field Face Phone record, newest contact first (capped), for the revoke and lift screens of the admin
    and of the HR Head (NP-14 on #225, 10 December 2026: HR Manager already removes and lifts, face_phone.revoke)."""
    from erpnext_drive_integrations.custom_hr import access
    require_phone()
    user = frappe.session.user
    if not (access.is_manager(user) or 'HR Manager' in frappe.get_roles(user)):
        presence.refuse(_('Only HR or the admin can see the face phones.'), 'not_allowed', frappe.PermissionError)
    return read_face_phones()


def read_face_phones():
    """`face_phone_list` without its check of who asks (P364: `computer_changes`, after its own check)."""
    rows = frappe.get_all(PHONE, fields=[
        'name', 'user', 'state', 'face_granted', 'attested_at', 'last_contact', 'revoked_at', 'revoked_by',
        'revoked_reason', 'revoked_kind', 'revocation_lifted', 'lifted_by', 'lifted_at', 'lift_reason'],
        order_by='modified desc', limit=LIST_CAP)
    items = []
    for row in rows:
        items.append({
            'name': row['name'], 'user': row.get('user'), 'full_name': full_name(row.get('user')),
            'state': row.get('state'), 'face_granted': bool(row.get('face_granted')),
            'attested_at': text(row.get('attested_at')), 'last_contact': text(row.get('last_contact')),
            'revoked_at': text(row.get('revoked_at')), 'revoked_by': row.get('revoked_by'),
            'revoked_reason': row.get('revoked_reason'), 'revoked_kind': row.get('revoked_kind'),
            'lifted': bool(row.get('revocation_lifted')), 'lifted_by': row.get('lifted_by'),
            'lifted_at': text(row.get('lifted_at')), 'lift_reason': row.get('lift_reason')})
    from erpnext_drive_integrations.custom_hr import service
    people = {}
    for field in ('user', 'revoked_by', 'lifted_by'):  # NM-1: `<field>_name` and `<field>_role_word` beside each,
        # with the words of the person's one site (none when they belong to several or none)
        service.with_names(items, field, cache=people, site_of=service.sole_site)
    return {'items': items, 'count': len(items)}


def blocked_tablets():
    """The people whose tablet key is blocked at the sign-in service: `user`, `full_name`, `since`, `reason`. A
    sign-in service that cannot be read is a refusal (`signin_service_error`), never an empty list."""
    require_admin()
    return read_blocked_tablets()


def read_blocked_tablets():
    """`blocked_tablets` without its check of who asks (P364, as `read_face_phones`)."""
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        rows = signin_service.blocked_tablets()
    except signin_service.Unavailable as error:
        presence.refuse(_('The sign-in service could not be read: {0}').format(error), 'signin_service_error',
                        frappe.ValidationError)
    items = [{'user': row['user'], 'full_name': full_name(row['user']), 'since': text(row.get('since')),
              'reason': row.get('reason')} for row in rows[:LIST_CAP]]
    return {'items': items, 'count': len(items)}


def request_trace(user=None, phone=None, limit=None, device=None):
    """TR-1: the newest app request outcomes of one person, or of a phone's person's phone sign-ins
    (portal/trace.lookup). Read only."""
    from erpnext_drive_integrations.portal import trace
    require_admin()
    try:
        return trace.lookup(user, phone, limit, device)
    except trace.Refused as refused:
        presence.refuse(str(refused), refused.code, frappe.ValidationError)


def _other_enrolled_admin(target, lock=False):
    """Whether a second admin, not the person being blocked, holds an enrolled phone key (the caller counts: they
    are on their key phone). A sign-in service that cannot be read refuses, so nobody is locked out by a guess.
    `lock` (the admin's account changes from the phone, need 8 on #225): the admins' role rows and accounts are read
    with locks, so two such changes at the same moment run one after the other and the second sees the first."""
    from erpnext_drive_integrations.custom_hr import access, signin_service
    if lock:
        names = frappe.db.sql("SELECT parent FROM `tabHas Role` WHERE role=%s AND parenttype='User' FOR UPDATE",
                              (access.ADMIN_ROLE,), pluck=True)
    else:
        names = frappe.get_all('Has Role', filters={'role': access.ADMIN_ROLE, 'parenttype': 'User'}, pluck='parent')
    for user in sorted({n for n in names if str(n).casefold() not in (str(target).casefold(), 'administrator')}):
        if not frappe.db.get_value('User', user, 'enabled', for_update=lock):
            continue
        try:
            signin_service.phone_public_key(user)
            return True
        except signin_service.KeyHeld:
            continue  # seventh review: a key waiting for its proof after an undone new phone is no enrolled key
        except signin_service.Unavailable as error:
            if any(t in str(error) for t in ('no single phone key', 'could not be read', 'does not know this person')):
                continue   # that admin has no enrolled key
            presence.refuse(_('The sign-in service could not be read: {0}').format(error),
                            'signin_service_error', frappe.ValidationError)
    return False


def _step(action):
    """Run one step; its refusal or failure is its outcome, never the call's."""
    try:
        return action()
    except Exception as error:  # noqa: BLE001
        code = (getattr(getattr(frappe, 'local', None), 'response', None) or {}).get('code') or 'failed'
        response = getattr(getattr(frappe, 'local', None), 'response', None)
        if isinstance(response, dict):
            response.pop('code', None)
        frappe.log_error(title=f'{RECORD}: a step failed')
        return {'outcome': FAILED, 'code': code if code != 'failed' else type(error).__name__}


def _revoke_phones(user, reason):
    from erpnext_drive_integrations.custom_hr import face_phone
    rows = frappe.get_all(PHONE, filters={'user': user, 'state': ['!=', 'Revoked']}, pluck='name')
    if not rows:
        return {'outcome': NOTHING, 'phones': []}
    done, failed = [], []
    for name in rows:
        try:
            face_phone.revoke(name, reason[:300])
            done.append(name)
        except Exception:  # noqa: BLE001
            failed.append(name)
            response = getattr(getattr(frappe, 'local', None), 'response', None)
            if isinstance(response, dict):
                response.pop('code', None)
            frappe.log_error(title=f'{RECORD}: a face phone was not revoked')
    if failed:
        return {'outcome': FAILED, 'code': 'face_phone_not_revoked', 'phones': done, 'failed': failed}
    return {'outcome': DONE, 'phones': done}


def _suspend_key(user, reason):
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        signin_service.suspend_key(user, f'{RECORD}: {reason}')
    except signin_service.Unavailable:
        return {'outcome': FAILED, 'code': 'signin_service_error'}
    return {'outcome': DONE}


def _keep_mark(user, admin, reason):
    doc = frappe.get_doc(dict(doctype=MARK, user=user, made_by=admin, made_at=frappe.utils.now_datetime(), reason=reason[:1000]))
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    return {'outcome': DONE}


def _mark_and_suspend(user, admin, reason, kept=None):
    """The key's step of a block. The mark comes first: a Lift at the same moment is either over before the key is suspended here, or
    sees the mark (`presence.held_by_mark`). Neither half stops the other; without the mark the step is not done, and blocking again
    does it. `kept`: the mark's reason where it is another one."""
    mark = _step(lambda: _keep_mark(user, admin, reason if kept is None else kept))
    key = _step(lambda: _suspend_key(user, reason))
    return {'outcome': FAILED, 'code': 'mark_not_kept'} if mark['outcome'] == FAILED and key['outcome'] != FAILED else key


def _end_sessions(user, reason, key=None, said=None):
    """The step `sessions`. `key`: the outcome of the key's step; a suspension ends every session and token at the sign-in service
    (its CONTRACT.md, `suspend`), so with it done only chat can be left. `said['all']`: what `phone_signout.end_all` answered, for `_chat`.
    ERP first (at once, so a failing sign-in service leaves nobody signed in here), then the sign-in service. Ending
    the send-only token logs its own error and goes on (`send_token.end`), so whether one is left is looked at here,
    after the sign-in service was asked: a look that fails never stops that."""
    from erpnext_drive_integrations.custom_hr import signin_service
    presence.end_all_sessions(user)
    unavailable = False
    try:
        try:
            signin_service.end_other_sessions(user, RECORD)
        except signin_service.Refused:   # its policy does not know the kill switch yet (as kill_switch.end)
            signin_service.end_second_device_sessions(user, RECORD)
    except signin_service.Unavailable:
        unavailable = True
    # P198: and what the sessions there had opened (Drive, mail, chat), the phone's too; what is left is asked for again.
    from erpnext_drive_integrations.portal import phone_signout
    result = phone_signout.safely(phone_signout.end_all, user)
    if said is not None:
        said['all'] = result
    if result != phone_signout.DONE and not (key == DONE and result in (phone_signout.OPEN, phone_signout.ABSENT)):
        unavailable = True
    phone_signout.safely(_tell_modules, user)
    phone_signout.safely(_forget_phones, user)
    left = _send_token_left(user)
    if unavailable:
        return {'outcome': FAILED, 'code': 'signin_service_error', 'ended_here': not left}
    if left:
        return {'outcome': FAILED, 'code': 'send_token_not_ended', 'ended_here': False}
    return {'outcome': DONE, 'ended_here': True}


def _forget_phones(user):
    from erpnext_drive_integrations.mobile_push import events
    events.forget_phones(user)


def _has_chat():
    """Whether the site has chat: its screen or its rooms, or anybody with a chat name (chat only in the phone app). What cannot be read
    counts as chat."""
    if frappe.conf.get('cloud_chat_web_url') or frappe.conf.get('chat_rooms'):
        return True
    try:
        return bool(frappe.db.has_column('User', CHAT_NAME_FIELD) and frappe.db.exists('User', {CHAT_NAME_FIELD: ['is', 'set']}))
    except Exception:  # noqa: BLE001
        return True


def _chat(result):
    """The step `chat`, from what `phone_signout.end_all` answered; False: it broke here (`phone_signout.safely`)."""
    from erpnext_drive_integrations.portal import phone_signout
    here = _has_chat()
    if result is False:
        return {'outcome': FAILED, 'code': NOT_ASKED} if here else {'outcome': NOTHING}
    if result == phone_signout.DONE:
        return {'outcome': DONE if here else NOTHING}
    if result == phone_signout.OPEN:
        return {'outcome': FAILED, 'code': 'chat_not_ended'}
    if not here:
        return {'outcome': NOTHING}
    return {'outcome': NOT_SET_UP} if result == phone_signout.ABSENT else {'outcome': FAILED, 'code': 'signin_service_error'}


def end_sign_ins(user, reason, key):
    """The steps `sessions` and `chat`; `key` is the key's step."""
    said = {}
    sessions = _step(lambda: _end_sessions(user, reason, key['outcome'], said))
    return {'sessions': sessions, 'chat': _step(lambda: _chat(said.get('all', False)))}


def not_done(steps):
    return sorted(name for name, step in steps.items() if step['outcome'] in NOT_DONE)


def _tell_modules(user):
    """The hook `person_locked`: function(user). Owner, 27 December 2026: who is blocked is no longer let into other departments,
    projects and groups. It never fails the block."""
    for path in frappe.get_hooks('person_locked') or []:
        frappe.get_attr(path)(user)


def _send_token_left(user):
    """Whether a live send-only token of the person is left. One that could not be looked at counts as left."""
    from erpnext_drive_integrations.custom_hr import send_token
    try:
        return bool(send_token._live(user))
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{RECORD}: the send-only token could not be read')
        return True


def block_person(user, reason):
    """Block one person now (see the module text). Answers `code` (`done` when every step is done or had nothing to
    do, else `partly`), `user` and `steps` (`face_phones`, `phone_key`, `sessions`, `chat`, each with `outcome`)."""
    from erpnext_drive_integrations.custom_hr import access
    presence.guard(rules.APPROVE)
    admin = require_admin()
    # The stored name (the database matches names in any case, so `HR@X` is `hr@x`): the own-account and last-admin
    # checks and every step run on it. P398 (owner, 25 December 2026; replaces P242 of 14 December): the owner is never
    # blocked, and a block of another administrator is the emergency pause, which only the owner lifts.
    sent = str(user or '').strip()
    user = sent and frappe.db.get_value('User', {'name': sent}, 'name')
    if not user:
        presence.refuse(_('There is no such person.'), 'not_found', frappe.DoesNotExistError)
    if user.casefold() == str(admin).casefold():
        presence.refuse(_('Another admin blocks you.'), 'own_request')
    from erpnext_drive_integrations.custom_hr import administrators, ownership
    if _an_owner(user):
        ownership.refuse('owner_only')
    reason = str(reason or '').strip()
    if rules.reason_problem(reason):
        presence.refuse(_('Give the reason in 5 to 1,000 characters.'), 'reason_needed', frappe.ValidationError)
    if administrators.is_admin(user) and ownership.users():
        return administrators.pause(user, reason)
    if access.is_manager(user) and not _other_enrolled_admin(user):
        presence.refuse(_('This is the last admin with an enrolled phone key. Blocking them would lock everyone out.'),
                        'last_admin', frappe.ValidationError)
    steps = {'face_phones': _step(lambda: _revoke_phones(user, reason)),
             'phone_key': _mark_and_suspend(user, admin, reason)}
    steps.update(end_sign_ins(user, reason, steps['phone_key']))
    failed = not_done(steps)
    record(admin, user, steps, reason, failed)
    if not failed:
        _all_finished(user)
    return {'code': 'partly' if failed else 'done', 'user': user, 'steps': steps}


def tell_unfinished(user):
    """The database undid a block (`request_log.once`, `undone`): the key is suspended and the sign-ins are ended, but
    the face phones are registered and the send-only token is live again, and the Activity Log row and the block's own
    alert are gone. One critical admin alert, without a name, so it is not forgotten when nobody sends the block again.
    The mark goes with the key, so the key's step is done once more, mark first: a Lift that got in between is over by then. It comes before
    the alert, so that a lock error here loses only the mark. Not for an
    administrator whose block is the emergency pause: that one keeps its own record and only the owner ends it."""
    from erpnext_drive_integrations.custom_hr import administrators, ownership
    try:
        person = frappe.db.get_value('User', {'name': str(user or '').strip()}, 'name')
        if person and not (administrators.is_admin(person) and ownership.users()):
            # The reason went with the block: the mark has none, and the page leaves it out.
            _mark_and_suspend(person, frappe.session.user, 'the block was not finished', kept='')
    except Exception:  # noqa: BLE001 - the alert goes out all the same
        frappe.log_error(title=f'{RECORD}: the mark was not kept')
    _unfinished(user, 'open')


def person_mark(user, what):
    """A person inside an alert's key (`what` it is about): a keyed mark, the same in any letter case, which nobody can
    turn back into the person. Never the sign-in name."""
    from frappe.utils.password import get_encryption_key

    from erpnext_drive_integrations.notifications import rules as notice_rules
    return notice_rules.mark(get_encryption_key(), str(user or '').strip().casefold(), 'User', what)


def _unfinished(user, state, what='unfinished', said=UNFINISHED):
    """One entry per person, so a second undone block repeats it and the finished block closes it. The key is a keyed
    mark, which nobody can turn back into the person. `what` 'unblock': an unblock whose key is not known to be closed again."""
    from erpnext_drive_integrations.custom_hr import app_settings
    try:
        app_settings.alert(f'{RECORD}-{what}-{person_mark(user, RECORD)}', said, '', state=state, severity='critical')
    except Exception:  # noqa: BLE001 - the block stands
        frappe.log_error(title=f'{RECORD} alert not sent')


def _all_finished(user):
    _unfinished(user, 'resolved')
    _unfinished(user, 'resolved', 'unblock', UNBLOCK_TEXTS['signin_service_error'])


def _not_done(steps, failed):
    """What the alert says of the steps that failed. A send-only token that is left is ended by blocking again, not at
    the sign-in service; a mark that is missing is written by blocking again too."""
    sessions = steps['sessions']
    unmarked = steps['phone_key'].get('code') == 'mark_not_kept'
    by_hand = [name for name in failed if name != 'chat' and not (name == 'phone_key' and unmarked)
               and (name != 'sessions' or sessions.get('code') != 'send_token_not_ended')]
    said = ['Not done: ' + ', '.join(by_hand) + '. Finish it at the sign-in service by hand.'] if by_hand else []
    if 'chat' in failed:
        chat = steps['chat']
        said.append(CHAT_LEFT if chat.get('code') in ('chat_not_ended', 'signin_service_error') else CHAT_BY_HAND)
    if unmarked:
        said.append(MARK_MISSING)
    if sessions.get('ended_here') is False:
        said.append(TOKEN_LEFT)
    return ' '.join(said) or 'Every step was done.'


def _an_owner(user):
    """Whether `user` is the owner's account (P398, ownership.py), in any case."""
    from erpnext_drive_integrations.custom_hr import ownership
    return ownership.is_owner_account(user)


def record(admin, user, steps, reason, failed, owners_told=True):
    """The Activity Log entry and the admin's alert (no names in the alert). Neither stops the block. `owners_told`
    False (an owner's account, and no owner could be told): the row says "owners not told"."""
    summary = ', '.join(f'{name}: {step["outcome"]}' for name, step in steps.items())
    if not owners_told:
        summary += ', owners not told'
    try:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{RECORD}: {user} blocked'[:140],
                        'content': f'{summary}. {reason}'[:2000], 'operation': '', 'status': 'Success',
                        'user': admin}).insert(ignore_permissions=True)
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{RECORD} not recorded')
    try:
        from erpnext_drive_integrations.custom_hr import app_settings
        stamp = frappe.utils.now_datetime().strftime('%Y%m%d%H%M%S')
        app_settings.alert(f'{RECORD}-{stamp}', 'A person was blocked from the admin\'s phone',
                           'Who and why is in the Activity Log (subject "' + RECORD + '"). ' + _not_done(steps, failed),
                           severity='critical' if failed else 'warning')
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{RECORD} alert not sent')


# ---------- an administrator lets a blocked person in again (P411; owner and MD, 28 December 2026) ----------

def _no(code, exc=None):
    presence.refuse(_(UNBLOCK_TEXTS[code]), code, exc)


def _block_of(names):
    """One value for all marks that stand. One more or one less is another value, also a block that began earlier and was stored later."""
    return hashlib.sha256('\n'.join(sorted(names)).encode()).hexdigest()[:32]


def block_state(user):
    """Whether this person is blocked by an administrator, by whom, when and why (the newest mark), for administrators on the key phone. It
    changes nothing and says nothing of HR's incidents: an administrator does not read those (owner, 27 December 2026)."""
    from erpnext_drive_integrations.custom_hr import administrators
    admin = require_admin()
    sent = str(user or '').strip()
    person = sent and frappe.db.get_value('User', {'name': sent}, 'name')
    if not person:
        presence.refuse(_('There is no such person.'), 'not_found', frappe.DoesNotExistError)
    marks = frappe.get_all(MARK, filters={'user': person, 'ended_at': ['is', 'not set']}, fields=['name', 'made_by', 'made_at', 'reason'],
                           order_by='made_at desc, creation desc', limit=0)
    if not marks:
        return {'user': person, 'blocked': False}
    newest = marks[0]
    return {'user': person, 'blocked': True, 'blocked_by': full_name(newest['made_by']), 'blocked_at': text(newest['made_at']),
            'reason': text(newest['reason']), 'block': _block_of([m['name'] for m in marks]),
            'may_unblock': person.casefold() != str(admin).casefold() and not administrators.paused(person)}


def unblock_person(user, block, reason):
    """The marks `block` names end and the key is opened. Answers `code` (`done`, or `nothing_to_do` when no mark stands), `user`, and
    `key_still_suspended` when HR's suspension for an incident stands. The person's removed face phones stay removed."""
    from erpnext_drive_integrations.custom_hr import administrators
    presence.guard(rules.APPROVE)
    admin = require_admin()
    sent = str(user or '').strip()
    person = sent and frappe.db.get_value('User', {'name': sent}, 'name')
    if not person:
        presence.refuse(_('There is no such person.'), 'not_found', frappe.DoesNotExistError)
    if person.casefold() == str(admin).casefold():
        _no('own_request')
    reason = str(reason or '').strip()
    if rules.reason_problem(reason):
        presence.refuse(_('Give the reason in 5 to 1,000 characters.'), 'reason_needed', frappe.ValidationError)
    if administrators.paused(person):
        _no('admin_paused')
    held, ended = _let_in(person, admin, reason, block=str(block or ''))
    if not ended:
        return {'code': 'nothing_to_do', 'user': person}
    return {'code': 'done', 'user': person, **({'key_still_suspended': True} if held else {})}


def _let_in(person, admin, reason, block=None):
    """Both ways in one. Answers whether HR's suspension holds the key, and how many marks ended. With `block`: only those marks, and nothing at
    all when none stands. The sign-in service comes last, so what the database still can refuse has passed by then."""
    from erpnext_drive_integrations.custom_hr import request_log, signin_service
    try:
        held = presence.held_by_incident(person)     # the same locks in the same order as HR's decision
        names = [row[0] for row in frappe.db.sql(f'SELECT name FROM `tab{MARK}` WHERE user=%s AND ended_at IS NULL FOR UPDATE', (person,))]
    except request_log._busy():
        request_log.in_progress()   # someone else decided at this moment: the app sends this again
    if block is not None:
        if not names:
            return held, 0
        if _block_of(names) != block:
            _no('newer_block', frappe.ValidationError)
    for name in names:
        doc = frappe.get_doc(MARK, name, for_update=True)
        doc.ended_at, doc.ended_by, doc.end_reason = frappe.utils.now_datetime(), admin, reason[:1000]
        doc.flags.field_service = True
        doc.save(ignore_permissions=True)
    key = 'suspended_for_an_incident' if held else 'open'
    frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{RECORD}: {person} let in again'[:140],
                    'content': f'marks ended: {len(names)}, key: {key}. {reason}'[:2000], 'operation': '', 'status': 'Success',
                    'user': admin}).insert(ignore_permissions=True)
    _all_finished(person)
    if names and presence.held_by_mark(person):
        request_log.in_progress()   # the database undid it on the way (an alert's error is caught): the key stays closed
    if not held:
        after_rollback = getattr(frappe.db, 'after_rollback', None)
        if after_rollback is not None and hasattr(after_rollback, 'add'):
            after_rollback.add(lambda: _close_again(person, admin))   # a refusal here, or the database: the marks stand again
        try:
            signin_service.lift_suspension(person, f'{RECORD}: let in again: {reason}')
        except signin_service.NoAccount:
            pass    # there is no key to open
        except signin_service.Unavailable:
            _no('signin_service_error', frappe.ValidationError)
    return held, len(names)


def _close(person):
    """The key of a person whose block stands is suspended, and who signed in with it meanwhile is signed out. Called under the locks of the
    marks. Whether both are done."""
    key = _step(lambda: _suspend_key(person, 'a block stands'))['outcome']
    return _step(lambda: _end_sessions(person, 'a block stands', key))['outcome'] == DONE == key


def _note_not_finished(person, admin):
    """Whom the alert is about: the alert itself names nobody."""
    frappe.get_doc({'doctype': 'Activity Log', 'subject': f'un{RECORD}: {person} not finished'[:140],
                    'content': 'The marks stand; the key is not known to be closed, or the sign-ins to be ended.', 'operation': '',
                    'status': 'Failed', 'user': admin}).insert(ignore_permissions=True)


def _close_again(person, admin):
    """After the rollback of an unblock: its answer may be lost while the key is open, and the marks stand. So the key is suspended once more,
    under the locks of the marks. Not when somebody else ended them meanwhile. When it is not known to be closed: one critical alert without
    a name, and who it is in the Activity Log. Frappe runs it after the rollback, so it commits its own.
    `close_blocked_keys` looks for the same every five minutes."""
    try:
        incident, mark = presence.held_by_incident(person), presence.held_by_mark(person)
        closed = not (incident or mark) or _close(person)
    except Exception:  # noqa: BLE001 - not known
        frappe.db.rollback()
        closed = False
    try:
        if not closed:
            _unfinished(person, 'open', 'unblock', UNBLOCK_TEXTS['signin_service_error'])
            _note_not_finished(person, admin)
        frappe.db.commit()
    except Exception as error:  # noqa: BLE001 - the answer goes out all the same
        frappe.logger().error(f'person_unblock: what was not finished could not be written ({type(error).__name__})')


def _key_is_closed(person):
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        return bool(signin_service.suspension(person))
    except signin_service.NoAccount:
        return True     # no key


def close_blocked_keys():
    """Every five minutes: while a block stands, the person's key is suspended. Where it is not, it is suspended again, under the same locks in
    the same order as the unblock, and only when the block still stands then: an unblock that is under way is waited for, and one that ended the
    marks is left alone. After three people for whom the sign-in service gave no answer it stops until the next time, and each time begins with
    somebody else."""
    from erpnext_drive_integrations.custom_hr import signin_service
    people = sorted(set(frappe.get_all(MARK, filters={'ended_at': ['is', 'not set']}, pluck='user', limit=0)))
    random.shuffle(people)
    silent = 0
    for person in people:
        try:
            closed = _key_is_closed(person)
            frappe.db.commit()      # nothing is locked while it is asked first, and what follows sees the newest rows
            if not closed:
                presence.held_by_incident(person)
                if presence.held_by_mark(person) and not _key_is_closed(person):
                    _found_open(person)
                frappe.db.commit()
        except Exception as error:  # noqa: BLE001 - tried again in five minutes
            frappe.db.rollback()
            signin_service.log_hourly(person, 'The key of a blocked person could not be looked at', type(error).__name__)
            frappe.db.commit()
            silent += isinstance(error, signin_service.Unavailable) and not isinstance(error, signin_service.NotKnown)
            if silent == 3:
                return


def _found_open(person):
    """Closed again, with one alert (a repeat of an open one is mailed to nobody). A block whose own key step was not finished has its alert
    already, which asks for the block."""
    from erpnext_drive_integrations.custom_hr import signin_service
    newest = frappe.get_all(MARK, filters={'user': person, 'ended_at': ['is', 'not set']}, fields=['name', 'made_at', 'reason'],
                            order_by='made_at desc, creation desc', limit=1)
    logged = frappe.get_all('Activity Log', filters={'subject': f'{RECORD}: {person} blocked'[:140]}, fields=['content'],
                            order_by='creation desc', limit=1)
    told = not newest[0]['reason'] or bool(logged and 'phone_key: failed' in str(logged[0]['content']).split('. ')[0])
    if _close(person):
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'un{RECORD}: {person} closed again'[:140],
                        'content': 'The marks stand; the key was suspended again.', 'operation': '', 'status': 'Success',
                        'user': frappe.session.user}).insert(ignore_permissions=True)
    else:
        signin_service.log_hourly(person, 'The key of a blocked person is not known to be closed')
        if not frappe.get_all('Activity Log', filters={'subject': f'un{RECORD}: {person} not finished'[:140],
                                                       'creation': ['>=', newest[0]['made_at']]}, fields=['content'], limit=1):
            _note_not_finished(person, frappe.session.user)     # once for this block, however often it is tried
    if not told:
        _unfinished(person, 'open', 'unblock', UNBLOCK_TEXTS['signin_service_error'])


# ---------- on the server only ----------

def let_in_again(user, administrator, reason):
    """`bench execute` only. An administrator decided that a blocked person may come in again: the marks end and the key is opened at the
    sign-in service, unless HR's suspension for an incident stands (HR's Lift opens it then). Also for a key without a mark. When the sign-in
    service does not say that it did it, the marks stay and the refusal is `key_not_known`: run it again. A face phone is lifted apart
    (`face_phone_lift`)."""
    from erpnext_drive_integrations.custom_hr import access, administrators
    person = frappe.db.get_value('User', {'name': str(user or '').strip()}, 'name')
    admin = frappe.db.get_value('User', {'name': str(administrator or '').strip()}, 'name')
    reason = str(reason or '').strip()
    if not person or not admin:
        presence.refuse(_('There is no such person.'), 'not_found', frappe.DoesNotExistError)
    if not access.is_manager(admin):
        presence.refuse(_('Only the admin can do this.'), 'not_allowed', frappe.PermissionError)
    if person == admin:
        _no('own_request')
    if rules.reason_problem(reason):
        presence.refuse(_('Give the reason in 5 to 1,000 characters.'), 'reason_needed', frappe.ValidationError)
    if administrators.paused(person):
        _no('admin_paused')
    try:
        held, ended = _let_in(person, admin, reason)
    except Exception:
        frappe.db.rollback()        # bench does not: the marks stand, and `_close_again` runs
        if (getattr(frappe.local, 'response', None) or {}).get('code') == 'signin_service_error':
            presence.refuse(UNBLOCK_TEXTS['signin_service_error'] + ' (key_not_known)', 'key_not_known', frappe.ValidationError)
        raise
    return {'user': person, 'marks_ended': ended, 'key': 'suspended_for_an_incident' if held else 'open'}


def earlier_blocks():
    """`bench execute` only, and it changes nothing: each person whose latest row in the Activity Log is a block, without a mark,
    newest first, with what an administrator needs to decide: who, when, why, and how the key stands now (`suspended`, `open` or
    `not_known`). `pause`: an administrator's emergency pause, which has a record of its own. The log keeps its rows as long as Log Settings
    says; a block without a row is not here."""
    from erpnext_drive_integrations.custom_hr import signin_service
    rows = frappe.get_all('Activity Log', filters={'subject': ['like', f'{RECORD}: %']}, order_by='creation desc',
                          fields=['creation', 'user', 'subject', 'content'], limit=0)
    marked = set(frappe.get_all(MARK, filters={'ended_at': ['is', 'not set']}, pluck='user'))
    items, seen = [], set()
    for row in rows:
        said = str(row.get('subject') or '')[len(RECORD) + 2:]
        person = said.removesuffix(' let in again').removesuffix(' blocked')
        if person in seen:
            continue
        seen.add(person)
        if said.endswith(' let in again') or person in marked:
            continue
        try:
            key = 'suspended' if signin_service.suspension(person) else 'open'
        except signin_service.Unavailable:
            key = 'not_known'
        items.append({'user': person, 'full_name': full_name(person), 'blocked_at': text(row.get('creation')),
                      'blocked_by': row.get('user'), 'said': row.get('content'),
                      'pause': ', api_key: ' in str(row.get('content') or ''), 'key': key})
    return {'items': items, 'count': len(items)}
