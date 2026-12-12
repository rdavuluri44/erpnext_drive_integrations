"""The phone app's sign-up calls (P82). Part of the contract fingerprint (`custom_hr/contract.py`).

Open to anyone (the person has no key yet), POST only, rate limited, and the only two calls of this module that the
proxy lets past the sign-in gateway (`deployment/config/proxy/cloud-native-clients.yaml`):
- `request`: ask for access. Answers {signup_id, check_code, state, expires_at}, the same for everyone.
- `status`: what happened to it; the invitation link once, after the approval, for the install that asked (the
  invitation is made in that call, so the ERP never holds a usable link).

The re-key (P172), also open, POST only, for a person whose key is gone (a fingerprint added, a new phone, a lost key):
- `rekey_request`: ask for a new key. Answers {signup_id, state: face_needed, expires_at}, the same for everyone.
- `rekey_cue`: a random cue (turn the head left or right) with a nonce, issued by the server.
- `rekey_face`: the two photos (straight, then following the cue), checked by the server against the registered face.
Then `status` as above.

For signed-in people (the project manager, the admin):
- `pending` (GET), `detail` (GET): the requests waiting for this person; one request, with the face photo for the
  project manager who checks the identity (on the key phone; `has_photo` marks it).
- `photo` (GET, P229): that face photo streamed as a JPEG, for the same person on the key phone.
- `confirm_identity`, `approve`, `confirm_rekey`, `refuse` (POST): decisions, on the version the person saw, once per
  request ID.
- `rekey_start` (POST, P217): the new phone's re-key from its own fresh passkey sign-in; accepted at once after the
  face check when the face matched at the automatic line.
- `rekey_undo` (POST, P217): a confirmer undoes a new phone accepted at once, within its Undo window.

Every refusal carries a `code`; see `custom_hr/API.md`, "Phone sign-up".
"""
import frappe

from erpnext_drive_integrations.phone_app import signup


def _decided_once(method, request_id, action, name, content):
    """A decision, once per request ID. When the database refuses it because another call changed the same records
    a moment before (MariaDB's snapshot isolation; found on the test site when an Inbox delivery ran at the same
    time), the whole call is undone and answered `busy` (409): the app sends it again with the same request ID."""
    from erpnext_drive_integrations.custom_hr import request_log
    try:
        return request_log.once(method, request_id, action, reference=name, reference_doctype=signup.DOCTYPE,
                                content=content)
    except request_log._busy():
        frappe.db.rollback()
        request_log.refuse('Someone else is working on this request right now. Send it again in a moment.', 'busy',
                           frappe.DuplicateEntryError)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def request(email=None, mobile=None, first_name=None, surname=None, photo=None, install_id=None,
            confirmation_version=None, request_id=None):
    """Refusals: not_available, install_id_invalid, request_id_needed, request_id_invalid, request_id_mismatch,
    rate_limited, email_invalid, mobile_invalid, name_invalid, confirmation_needed, photo_invalid."""
    return signup.receive(email=email, mobile=mobile, first_name=first_name, surname=surname, photo=photo,
                          install_id=install_id, confirmation_version=confirmation_version, request_id=request_id)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def status(signup_id=None, install_id=None, key_pk=None, key_proof=None):
    """Answers {signup_id, state, check_code, expires_at} and, once, invitation_url (the invitation is made at that
    moment). With `key_pk` and `key_proof` the new phone proves the key it enrolled (P217, fifth review). Refusals:
    not_available, install_id_invalid, rate_limited, not_found, key_proof_wait, key_proof_invalid."""
    return signup.status(signup_id=signup_id, install_id=install_id, key_pk=key_pk, key_proof=key_proof)


@frappe.whitelist(methods=['GET'])
def pending():
    """Answers {items: [...]}: the requests this person may decide now, never their own."""
    signup.crash.require_feature()
    return signup.pending()


@frappe.whitelist(methods=['GET'])
def detail(name=None):
    """One request; `photo` (a data URL) only for the project manager who checks the identity, while it waits for
    that check. Refusals: not_found, not_allowed."""
    signup.crash.require_feature()
    return signup.detail(name)


@frappe.whitelist(methods=['GET'])
def photo(name=None):
    """P229: the request's face photo as a JPEG (no-store, nosniff), on the key phone, for whoever `detail` marks
    `has_photo` (the one who confirms). Refusals: phone_only, not_allowed, no_photo, rate_limited."""
    signup.crash.require_feature()
    return signup.photo(name)


@frappe.whitelist(methods=['POST'])
def confirm_identity(name=None, check_code=None, id_document=None, phone_list_seen=None, version=None,
                     request_id=None):
    """Refusals: not_found, version_needed, decided, changed, own_request, not_allowed, expired, person_inactive,
    id_document_needed, phone_list_needed, check_code_wrong, request_id_needed, request_id_mismatch, busy."""
    signup.crash.require_feature()
    return _decided_once('signup_confirm_identity', request_id, lambda: signup.confirm_identity(
        name, check_code, id_document, phone_list_seen, version), name,
        {'name': name, 'check_code': check_code, 'id_document': id_document, 'phone_list_seen': phone_list_seen,
         'version': version})


@frappe.whitelist(methods=['POST'])
def approve(name=None, version=None, request_id=None):
    """Refusals: not_found, version_needed, decided, changed, not_allowed, own_request, second_approver_needed,
    expired, person_inactive, no_erp_user, account_changed, no_signin_account, signin_admin_account,
    signin_service_not_configured, signin_service_error, request_id_needed, request_id_mismatch, busy."""
    signup.crash.require_feature()
    return _decided_once('signup_approve', request_id, lambda: signup.approve(name, version), name,
                         {'name': name, 'version': version})


@frappe.whitelist(methods=['POST'])
def refuse(name=None, reason=None, version=None, request_id=None):
    """Refusals: not_found, version_needed, decided, changed, own_request, not_allowed, reason_needed,
    request_id_needed, request_id_mismatch, busy."""
    signup.crash.require_feature()
    return _decided_once('signup_refuse', request_id, lambda: signup.refuse_request(name, reason, version), name,
                         {'name': name, 'reason': reason, 'version': version})


@frappe.whitelist(allow_guest=True, methods=['POST'])
def rekey_request(email=None, mobile=None, install_id=None, reason=None, confirmation_version=None, request_id=None):
    """P172. Refusals: not_available, install_id_invalid, request_id_needed, request_id_invalid, request_id_mismatch,
    rate_limited, email_invalid, mobile_invalid, rekey_reason_needed, confirmation_needed."""
    return signup.rekey_request(email=email, mobile=mobile, install_id=install_id, reason=reason,
                                confirmation_version=confirmation_version, request_id=request_id)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def rekey_cue(signup_id=None, install_id=None):
    """P172. Answers {nonce, action, expires_at}. Refusals: not_available, install_id_invalid, rate_limited, not_found,
    decided."""
    return signup.rekey_cue(signup_id=signup_id, install_id=install_id)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def rekey_face(signup_id=None, install_id=None, nonce=None, photo=None, cue_photo=None, request_id=None):
    """P172. Answers {signup_id, state: face_matched}. Refusals: not_available, install_id_invalid, request_id_needed,
    request_id_invalid, rate_limited, not_found, decided, rekey_tries_exceeded, cue_expired, cue_invalid,
    photo_invalid, engine_off, rekey_not_available, no_clear_face, not_live, cue_not_followed, face_not_matched."""
    return signup.rekey_face(signup_id=signup_id, install_id=install_id, nonce=nonce, photo=photo,
                             cue_photo=cue_photo, request_id=request_id)


@frappe.whitelist(methods=['POST'])
def confirm_rekey(name=None, version=None, request_id=None):
    """P172. Refusals: not_found, not_allowed, version_needed, decided, changed, own_request, expired,
    person_inactive, account_changed, no_signin_account, signin_admin_account, signin_service_not_configured,
    signin_service_error, request_id_needed, request_id_mismatch, busy."""
    signup.crash.require_feature()
    return _decided_once('signup_confirm_rekey', request_id, lambda: signup.confirm_rekey(name, version), name,
                         {'name': name, 'version': version})


@frappe.whitelist(methods=['POST'])
def rekey_start(reason=None, install_id=None, request_id=None):
    """P217 (S10, Q26): the new phone's re-key, from its own fresh passkey sign-in (the session's person). Answers
    {signup_id, state: face_needed, expires_at}; then `rekey_cue` and `rekey_face`, whose answer is `approved` when
    the new phone was accepted at once, or `face_mismatch_review` when its face matched below the automatic line and
    it waits for the project manager (not a refusal). Refusals: not_available, not_signed_in, install_id_invalid,
    rekey_reason_needed, request_id_needed, request_id_invalid, request_id_mismatch, rekey_auto_off, rate_limited,
    signin_too_old, key_suspended, signin_admin_account, person_inactive, not_allowed, rekey_not_available."""
    return signup.rekey_start(reason=reason, install_id=install_id, request_id=request_id)


@frappe.whitelist(methods=['POST'])
def rekey_undo(name=None, reason=None, request_id=None):
    """P217 (S10): a confirmer undoes a new phone accepted at once, within `rekey_undo_hours`; a signed decision.
    Refusals: the decision's (phone_only, signature_*), not_found, not_allowed, own_request, decided,
    undo_window_over, reason_needed, signin_service_not_configured, signin_service_error, request_id_needed,
    request_id_mismatch, busy."""
    signup.crash.require_feature()
    return _decided_once('signup_rekey_undo', request_id, lambda: signup.rekey_undo(name, reason), name,
                         {'name': name, 'reason': reason})
