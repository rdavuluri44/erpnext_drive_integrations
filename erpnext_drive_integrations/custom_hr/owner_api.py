"""The phone app's calls about the owner and the administrators (P398). New calls: an app that does not know them works
as before. Part of the contract fingerprint (contract.py); described in API.md, "The owner and the administrators".

Every answer has `code`; a refusal has `code` and, beside it, the agreed text (`owner_rules.TEXTS`). The five
`owner_recover_*` calls are open to a phone without a key: POST only, rate limited, let past the sign-in gateway by
their exact paths, and answered `not_found` for anybody but the owner.
"""
import frappe

from erpnext_drive_integrations.custom_hr import administrators, owner_recovery, owner_rules, ownership, request_log


def _once(method, request_id, action, **content):
    """Once per request ID. A secret in the content is kept only as a keyed mark, so the log holds nothing to guess at."""
    for key in ('master_password', 'code', 'address'):
        if content.get(key):
            content[key] = owner_rules.digest(ownership.secret('request'), key, content[key])
    return request_log.once(method, request_id, action, content=content)


# ---------- everybody: what this person is ----------

@frappe.whitelist(methods=['GET'])
def owner_state():
    """`owner`, `administrator`, `named`, `has_owner`, `owner_name`; for the owner also `to_confirm`, `master_password`,
    `recovery_mail`, `face_ready`; `named_user` and `named_name` for who may take a naming back. Refusals: phone_only,
    not_allowed, key_suspended."""
    ownership.require_app()
    return dict({'code': 'done'}, **ownership.view())


# ---------- becoming the owner ----------

@frappe.whitelist(methods=['POST'])
def owner_name(user, request_id=None):
    """An administrator names the owner, once. Refusals: those of every approval, not_allowed, owner_exists,
    owner_named_already, not_found, person_inactive."""
    return _once('owner_name', request_id, lambda: ownership.name_owner(user), user=user)


@frappe.whitelist(methods=['POST'])
def owner_name_withdraw(request_id=None):
    """Take the naming back. Refusals: phone_only, signature_*, not_named, not_allowed."""
    return _once('owner_name_withdraw', request_id, ownership.withdraw_name)


@frappe.whitelist(methods=['POST'])
def owner_confirm(master_password, request_id=None):
    """The person named becomes the owner, with their fingerprint and a master password. Refusals: phone_only,
    signature_*, phone_not_confirmed, password_needed, password_weak, password_common, not_named, owner_exists,
    several_owners, admin_paused."""
    return _once('owner_confirm', request_id, lambda: ownership.confirm(master_password), master_password=master_password)


@frappe.whitelist(methods=['POST'])
def owner_pass_on(user, request_id=None):
    """The owner names the next owner, who confirms with `owner_confirm`. Refusals: phone_only, signature_*, owner_only,
    no_owner, own_request, not_found, person_inactive, admin_paused."""
    return _once('owner_pass_on', request_id, lambda: ownership.pass_on(user), user=user)


# ---------- the owner's own safety ----------

@frappe.whitelist(methods=['POST'])
def owner_password_set(master_password, request_id=None):
    """A new master password. Refusals: phone_only, signature_*, owner_only, no_owner, password_needed, password_weak,
    password_common."""
    return _once('owner_password_set', request_id, lambda: owner_recovery.set_password(master_password),
                 master_password=master_password)


@frappe.whitelist(methods=['POST'])
def owner_mail_set(address, request_id=None):
    """A recovery email; a code goes there. Refusals: phone_only, signature_*, owner_only, no_owner, mail_invalid,
    mail_not_outside, code_limit, mail_not_sent."""
    return _once('owner_mail_set', request_id, lambda: owner_recovery.set_mail(address), address=address)


@frappe.whitelist(methods=['POST'])
def owner_mail_confirm(code, request_id=None):
    """The code of that mail. Refusals: phone_only, signature_*, owner_only, code_wrong, code_expired."""
    return _once('owner_mail_confirm', request_id, lambda: owner_recovery.confirm_mail(code), code=code)


@frappe.whitelist(methods=['POST'])
def owner_face_accept(request_id=None):
    """The owner accepts the face registered for them. Refusals: phone_only, signature_*, owner_only, no_owner,
    face_not_usable."""
    return _once('owner_face_accept', request_id, owner_recovery.accept_face)


# ---------- the administrators ----------

@frappe.whitelist(methods=['GET'])
def administrators_list():
    """`items` (`user`, `full_name`, `own`, `administrator`, `owner`, `enabled`, `paused`, `paused_at`,
    `paused_by_name`, `paused_reason`, `may_remove`, `may_lift`, `may_pause`), `count`, `may_add`, `may_leave`.
    Refusals: phone_only, not_allowed."""
    return administrators.people()


@frappe.whitelist(methods=['POST'])
def administrator_add(user, request_id=None):
    """The owner makes a person (or themselves) an administrator. Refusals: phone_only, signature_*, owner_only,
    not_found, person_inactive, already_admin, already_paused, account_rule, stale_decision."""
    return _once('administrator_add', request_id, lambda: administrators.add(user), user=user)


@frappe.whitelist(methods=['POST'])
def administrator_remove(user, request_id=None):
    """The owner removes one. `owner_is_administrator`: the last one went, so the owner is it now. Refusals: phone_only,
    signature_*, owner_only, not_admin, last_admin, owner_phone_needed, role_profile, signin_service_error."""
    return _once('administrator_remove', request_id, lambda: administrators.remove(user), user=user)


@frappe.whitelist(methods=['POST'])
def administrator_leave(request_id=None):
    """Step down. Refusals: those of every approval, not_allowed, no_owner, last_admin, owner_phone_needed,
    role_profile, signin_service_error."""
    return _once('administrator_leave', request_id, administrators.leave)


@frappe.whitelist(methods=['POST'])
def administrator_pause(user, reason, request_id=None):
    """Stop another administrator at once. Answers as `person_block`, with `paused` true. Refusals: those of every
    approval, not_allowed, reason_needed, owner_only, no_owner, admin_paused, not_admin, own_request, already_paused."""
    return _once('administrator_pause', request_id, lambda: administrators.pause(user, reason), user=user, reason=reason)


@frappe.whitelist(methods=['POST'])
def administrator_lift(user, request_id=None):
    """The owner ends a pause. Refusals: phone_only, signature_*, owner_only, not_paused, signin_service_error."""
    return _once('administrator_lift', request_id, lambda: administrators.lift(user), user=user)


# ---------- a request to be the owner again: the old phone and the administrators ----------

@frappe.whitelist(methods=['GET'])
def owner_recovery_pending():
    """`running`; then `state` (`voting`, `waiting`, `accepted`), `text`, `accepted_from`, `votes`, `needed`,
    `may_vote`, `may_stop`. Refusals: phone_only, not_allowed."""
    return owner_recovery.pending()


@frappe.whitelist(methods=['POST'])
def owner_recovery_vote(request_id=None):
    """Approve. Refusals: those of every approval, not_allowed, not_found, already_voted."""
    return _once('owner_recovery_vote', request_id, owner_recovery.vote)


@frappe.whitelist(methods=['POST'])
def owner_recovery_stop(request_id=None):
    """Stop it. Refusals: phone_only, signature_*, not_allowed, nothing_to_stop, signin_service_error."""
    return _once('owner_recovery_stop', request_id, owner_recovery.stop)


@frappe.whitelist(methods=['POST'])
def owner_new_phone_accept(request_id=None):
    """The owner accepts their own new phone on the old one. Refusals: phone_only, signature_*, owner_only, not_found,
    face_needed, face_not_usable, those of a re-key's confirmation."""
    return _once('owner_new_phone_accept', request_id, owner_recovery.by_old_phone)


# ---------- a request to be the owner again: the new phone, without a key ----------

@frappe.whitelist(allow_guest=True, methods=['POST'])
def owner_recover_state(signup_id=None, install_id=None):
    """`state`: `choose` (with `ways`), `face_needed` (do the face check again), `voting`, `waiting`, `accepted` (then
    the sign-up's `status` gives the link), `stopped`. Refusals: not_available, install_id_invalid, rate_limited,
    not_found, face_not_usable."""
    return owner_recovery.state_of(signup_id, install_id)


# Since 26 December 2026 the right password starts the 24 hours, as the code and the vote do, and the call may answer
# request_running and request_too_old too. (A comment: the call keeps its shape, and the apps the contract they know.)
@frappe.whitelist(allow_guest=True, methods=['POST'])
def owner_recover_password(signup_id=None, install_id=None, master_password=None):
    """Refusals: those of `owner_recover_state`, password_wrong, password_locked, face_needed."""
    return owner_recovery.by_password(signup_id, install_id, master_password)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def owner_recover_code_send(signup_id=None, install_id=None):
    """Refusals: those of `owner_recover_state`, way_not_available, request_running, request_too_old, code_limit,
    mail_not_sent, face_needed."""
    return owner_recovery.send_code(signup_id, install_id)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def owner_recover_code(signup_id=None, install_id=None, code=None):
    """Refusals: those of `owner_recover_code_send`, code_wrong, code_expired."""
    return owner_recovery.by_code(signup_id, install_id, code)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def owner_recover_vote_ask(signup_id=None, install_id=None):
    """Refusals: those of `owner_recover_state`, way_not_available, request_running, request_too_old, face_needed."""
    return owner_recovery.ask_vote(signup_id, install_id)
