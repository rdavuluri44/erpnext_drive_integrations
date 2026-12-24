"""The admin's phone screens (owner, 6 December 2026): "block this person now" and read-only lists.

All of it is for the admin (the user Administrator or a System Manager), on the key phone only (`phone_only`
otherwise; an Apple sign-in never counts). The lists change nothing, hold no secret and are capped.

* `block_person` (the app's `person_block`): for one person, with a reason, in three steps that each report their own
  outcome, so one failing never hides the others: `face_phones` (every face phone of the person is revoked by
  `face_phone.revoke`), `phone_key` (the sign-in service suspends the person's phone key, as an HR-confirmed
  presence incident does) and `sessions` (every sign-in session of the person ends: at once in the ERP's registry
  with their app tokens, and at the sign-in service in every application, as the kill switch does). Never for
  oneself; another admin only while a second admin with an enrolled phone key is left. Recorded in the Activity Log
  (subject `block-person`) and the admin alerted (no names); a block the database undid is alerted as not finished
  until the person is blocked (`tell_unfinished`). Lifting is as before: `face_phone_lift` and
  `presence_incident_decide` (Lift) or the sign-in service's lift.
* `face_phone_list`, `blocked_tablets`: the lists the admin's screens call revoke, lift and `tablet_allow` from.
  `face_phone_list` also answers the HR Head (HR Manager), who already removes and lifts face phones (NP-14); each
  person on it comes with a name and role word (NM-1).
* `request_trace` (TR-1): what one person's or one phone's latest app requests got (portal/trace.py).

Each step's outcome is `done`, `nothing_to_do` or `failed` (with a `code`). Refusals: `phone_only`, `not_allowed`,
`own_request`, `reason_needed`, `not_found`, `last_admin`, `signin_service_error` (a list that could not be read, or
the lock-out check) and the refusals of every approval (`no_check_in`, `away_today`, `key_suspended`).
Docs: `docs/guides/device-and-presence.md`, SOP `docs/sop/block-a-person-now.md`.
"""
import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import presence
from erpnext_drive_integrations.custom_hr import presence_rules as rules

RECORD = 'block-person'
LIST_CAP = 500   # as the sign-up `pending` list
DONE, NOTHING, FAILED = 'done', 'nothing_to_do', 'failed'
# Both agreed by the owner, 22 December 2026 (#225, P319).
UNFINISHED = 'A block of a person was not finished. Open the app and block the person again.'
TOKEN_LEFT = "Not done: this person's phone may still send waiting work. Block the person again."
PHONE = 'Field Face Phone'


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
    """The person's full name: their Employee record's, else the User's; None when unknown."""
    if not user:
        return None
    employee = frappe.db.get_value('Employee', {'user_id': user}, 'employee_name')
    return employee or frappe.db.get_value('User', user, 'full_name') or None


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


def _end_sessions(user, reason):
    """ERP first (at once, so a failing sign-in service leaves nobody signed in here), then the sign-in service. Ending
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
    left = _send_token_left(user)
    if unavailable:
        return {'outcome': FAILED, 'code': 'signin_service_error', 'ended_here': not left}
    if left:
        return {'outcome': FAILED, 'code': 'send_token_not_ended', 'ended_here': False}
    return {'outcome': DONE, 'ended_here': True}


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
    do, else `partly`), `user` and `steps` (`face_phones`, `phone_key`, `sessions`, each with `outcome`)."""
    from erpnext_drive_integrations.custom_hr import access
    presence.guard(rules.APPROVE)
    admin = require_admin()
    # The stored name (the database matches names in any case, so `HR@X` is `hr@x`): the own-account and last-admin
    # checks and every step run on it. P242 (owner, 14 December 2026): an admin may block an owner's account, and every
    # owner is told at once (`tell_owners`); role and on/off changes of an owner's account keep `owner_only`.
    sent = str(user or '').strip()
    user = sent and frappe.db.get_value('User', {'name': sent}, 'name')
    if not user:
        presence.refuse(_('There is no such person.'), 'not_found', frappe.DoesNotExistError)
    if user.casefold() == str(admin).casefold():
        presence.refuse(_('Another admin blocks you.'), 'own_request')
    reason = str(reason or '').strip()
    if rules.reason_problem(reason):
        presence.refuse(_('Give the reason in 5 to 1,000 characters.'), 'reason_needed', frappe.ValidationError)
    if access.is_manager(user) and not _other_enrolled_admin(user):
        presence.refuse(_('This is the last admin with an enrolled phone key. Blocking them would lock everyone out.'),
                        'last_admin', frappe.ValidationError)
    steps = {'face_phones': _step(lambda: _revoke_phones(user, reason)),
             'phone_key': _step(lambda: _suspend_key(user, reason)),
             'sessions': _step(lambda: _end_sessions(user, reason))}
    failed = sorted(name for name, step in steps.items() if step['outcome'] == FAILED)
    # P242: the owners first, so the Activity Log row says when none was told.
    told = _tell_owners_blocked() if _an_owner(user) else True
    record(admin, user, steps, reason, failed, owners_told=told)
    if not failed:
        _unfinished(user, 'resolved')
    return {'code': 'partly' if failed else 'done', 'user': user, 'steps': steps}


def tell_unfinished(user):
    """The database undid a block (`request_log.once`, `undone`): the key is suspended and the sign-ins are ended, but
    the face phones are registered and the send-only token is live again, and the Activity Log row and the block's own
    alert are gone. One critical admin alert, without a name, so it is not forgotten when nobody sends the block again."""
    _unfinished(user, 'open')


def _unfinished(user, state):
    """One entry per person, so a second undone block repeats it and the finished block closes it. The key is a keyed
    mark, which nobody can turn back into the person."""
    from frappe.utils.password import get_encryption_key

    from erpnext_drive_integrations.custom_hr import app_settings
    from erpnext_drive_integrations.notifications import rules as notice_rules
    try:
        key = notice_rules.mark(get_encryption_key(), str(user or '').strip().casefold(), 'User', RECORD)
        app_settings.alert(f'{RECORD}-unfinished-{key}', UNFINISHED, '', state=state, severity='critical')
    except Exception:  # noqa: BLE001 - the block stands
        frappe.log_error(title=f'{RECORD} alert not sent')


def _not_done(steps, failed):
    """What the alert says of the steps that failed. A send-only token that is left is ended by blocking again, not at
    the sign-in service."""
    sessions = steps['sessions']
    by_hand = [name for name in failed if name != 'sessions' or sessions.get('code') != 'send_token_not_ended']
    said = ['Not done: ' + ', '.join(by_hand) + '. Finish it at the sign-in service by hand.'] if by_hand else []
    if sessions.get('ended_here') is False:
        said.append(TOKEN_LEFT)
    return ' '.join(said) or 'Every step was done.'


def _an_owner(user):
    """Whether `user` is one of the owner's accounts (site config `custom_hr_owners`), in any case."""
    from erpnext_drive_integrations.custom_hr import access
    owners = frappe.conf.get(access.OWNERS_KEY) or []
    return isinstance(owners, (list, tuple)) and any(
        isinstance(e, dict) and str(e.get('user') or '').casefold() == str(user).casefold() for e in owners)


def _tell_owners_blocked():
    """P242 (owner, 14 December 2026): every owner hears at once that an owner's account was blocked, in their ERP
    notifications (a push to their phone) and by mail. No name in it (the notification rule): who blocked whom and why
    is in the Activity Log (`block-person`). It never stops the block. When no owner could be told (none named or
    enabled, or every notice failed), a critical admin alert says so (P242 review), and the answer is False."""
    from erpnext_drive_integrations.custom_hr import app_settings
    told = 0
    try:
        told = app_settings.tell_owners(_("An owner's account was blocked"),
                                        _("An admin blocked one of the owner's accounts from the phone just now. Who, "
                                          "whom and why are in the Activity Log (block-person). If this was not "
                                          "expected, act at once."))
    except Exception:  # noqa: BLE001 - the block stands; the failure is logged
        frappe.log_error(title="The owners could not be told of a block")
    if not told:
        try:
            stamp = frappe.utils.now_datetime().strftime('%Y%m%d%H%M%S')
            app_settings.alert(f'{RECORD}-owners-{stamp}', "An owner's account was blocked and no owner was told",
                               'The notice to the owners could not be sent (no enabled owner, or it failed). Tell the '
                               'owner yourself; who and why is in the Activity Log (subject "' + RECORD + '").',
                               severity='critical')
        except Exception:  # noqa: BLE001
            frappe.log_error(title="The owners could not be told of a block")
    return bool(told)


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
