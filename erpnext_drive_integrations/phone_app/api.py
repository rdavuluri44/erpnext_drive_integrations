"""The phone app's calls of this module (P150 crash reports; Cockpit's card list). Both are for signed-in people only,
and both are refused with `not_available` when the feature switch `phone_app` is off.

- `report_crash(report)`: one crash report, with no personal data (see `crash_rules.py` for the fields).
- `cockpit_cards()`: which of ERPNext's Number Cards this person sees on Cockpit, with what the phone sends to
  ERPNext's own call to read each figure as the person. It computes no figure.
- The mobile number check by reverse SMS (P184; `number_check.py`): `number_check_start`, `number_check_status`
  for the person; `number_checks_pending`, `number_check_in_person` for the project manager's in-person fallback;
  `number_check_receive`, `number_check_receiver_beat` for a receiver's phone (designated by the admin);
  `number_check_receiver_test` for the admin; `admin_number_check_receivers`, `number_check_receiver_add` and
  `number_check_receiver_remove` for the admin's phone (MD-2).
"""
import frappe

from erpnext_drive_integrations.phone_app import cockpit, crash


@frappe.whitelist(methods=['POST'])
def report_crash(report=None):
    """Answers {ok, report_id, repeated, group}. Refusals carry a `code`: crash_invalid, crash_field_not_allowed,
    crash_too_large, crash_rate_limited, request_id_mismatch, not_signed_in, not_allowed (a website or portal
    account, or no employee and none of the app's roles), not_available (the feature is off)."""
    return crash.receive(report)


@frappe.whitelist(methods=['GET', 'POST'])
def cockpit_cards():
    """Answers {cards: [{name, label, type, function, currency, money, color, show_percentage_stats, call, args}],
    skipped: [{name, reason}]}: the phone calls `call` with `args`, signed in as the person, for each figure."""
    crash.require_feature()
    return cockpit.cards(crash.require_user())


# The mobile number check by reverse SMS (P184; owner, 4 December 2026): see number_check.py.
@frappe.whitelist(methods=['POST'])
def number_check_start(request_id=None):
    """A new one-time code for the number on the signed-in person's record. Answers {check, state: waiting, to,
    code, text, expires_at, expires_in_s}: the app opens the phone's SMS app with `to` and `text` filled in and the
    person presses Send. Once per request ID; the kept answer never holds the code (it is added here, while the check
    waits). Refusals: not_available, not_signed_in, number_check_not_configured, no_number_on_record,
    number_check_tries_exceeded, request_id_needed, request_id_invalid, request_id_mismatch."""
    from erpnext_drive_integrations.custom_hr import request_log
    from erpnext_drive_integrations.phone_app import number_check
    crash.require_feature()
    crash.require_user()
    return number_check.with_code(request_log.once('number_check_start', request_id,
                                                   lambda: number_check.start(request_id), content={}))


@frappe.whitelist(methods=['GET'])
def number_check_status():
    """Answers {state: none | waiting | matched | expired | wrong_number, number_verified, how: sms | in_person |
    null, expires_at, tries_left, in_person}. `in_person` true: the app shows "Your manager will call you".
    Refusals: not_available, not_signed_in, rate_limited."""
    from erpnext_drive_integrations.phone_app import number_check
    return number_check.status()


@frappe.whitelist(methods=['GET'])
def number_checks_pending():
    """Answers {items: [{user, employee, person_name, number, check}]}: the people whose number this project manager
    (or admin) verifies in person, each with the number on record to call. Refusals: not_available, not_signed_in."""
    from erpnext_drive_integrations.phone_app import number_check
    return number_check.pending()


@frappe.whitelist(methods=['POST'])
def number_check_in_person(user=None, reason=None, request_id=None):
    """The project manager (or the admin) called the number on the person's record and saw that phone ring. On the
    key phone (P172); never by the person. Answers {code: done, check, user, state: matched, how: in_person}.
    Refusals: not_available, not_signed_in, not_found, own_request, not_allowed, no_number_on_record,
    already_verified, reason_needed, phone_only, no_check_in, away_today, key_suspended, request_id_needed,
    request_id_mismatch."""
    from erpnext_drive_integrations.custom_hr import request_log
    from erpnext_drive_integrations.phone_app import number_check
    crash.require_feature()
    return request_log.once('number_check_in_person', request_id,
                            lambda: number_check.verify_in_person(user, reason), reference=user,
                            reference_doctype='User', content={'user': user, 'reason': reason})


@frappe.whitelist(methods=['GET'])
def admin_number_check_receivers():
    """For the admin's phone, read only: `items` (each `name`, `user`, `full_name`, `number` (its last four digits
    only, NP-16), `enabled`, `silent` (on, and not checked in within `silent_after_s`), `state`, `battery_pct`,
    `charging`, `last_heard`, `last_used_at`), `count`, `limit` (`number_check_receivers_max`) and `silent_after_s`.
    The admin only, on the key phone. Refusals: not_available, not_signed_in, not_allowed, phone_only."""
    from erpnext_drive_integrations.phone_app import number_check
    return number_check.receiver_listing()


@frappe.whitelist(methods=['POST'])
def number_check_receiver_add(user=None, number=None, reason=None, request_id=None):
    """MD-2: the admin designates a receiver from the phone (`user`, `number` of the SIM in that person's Android
    phone, `reason`); a person with a receiver already gets it back on with this number. It waits for its test message
    (`number_check_receiver_test`). Answers `code` `done`, `receiver`, `number` (last four digits), `enabled`, `state`.
    An approval on the admin's key phone; once per request ID. Refusals: not_available, not_signed_in, not_allowed,
    phone_only, reason_needed, receiver_user_invalid, receiver_number_invalid, receiver_no_phone, receiver_not_android,
    receiver_limit, no_check_in, away_today, key_suspended."""
    from erpnext_drive_integrations.custom_hr import request_log
    from erpnext_drive_integrations.phone_app import number_check
    crash.require_user()
    return request_log.once('number_check_receiver_add', request_id,
                            lambda: number_check.receiver_add(user, number, reason), reference=user,
                            reference_doctype='User', content={'user': user, 'number': number, 'reason': reason})


@frappe.whitelist(methods=['POST'])
def number_check_receiver_remove(receiver=None, reason=None, request_id=None):
    """MD-2: the admin switches a receiver off from the phone (`receiver` is the list's `name`), with a `reason`.
    Answers `code` (`done`, or `nothing_to_do` when it was off), `receiver`, `number`, `enabled`, `state`. An approval
    on the admin's key phone; once per request ID. Refusals: not_available, not_signed_in, not_allowed, phone_only,
    reason_needed, not_found, no_check_in, away_today, key_suspended."""
    from erpnext_drive_integrations.custom_hr import request_log
    from erpnext_drive_integrations.phone_app import number_check
    crash.require_user()
    return request_log.once('number_check_receiver_remove', request_id,
                            lambda: number_check.receiver_remove(receiver, reason), reference=receiver,
                            reference_doctype=number_check.RECEIVER, content={'receiver': receiver, 'reason': reason})


@frappe.whitelist(methods=['POST'])
def number_check_receive(sender=None, text=None, received_at=None, request_id=None, signature=None):
    """A receiver's phone hands over one SMS it got that begins with our fixed word (`word` in the check-in's
    answer), a space and the 8-character code, at most 500 characters: `sender` and `text` as they arrived,
    `received_at` when it arrived (optional; `2026-12-05T06:10:00Z`, UTC, whole seconds), `request_id`, and
    `signature`: the receiver phone's device key over `number_check_rules.signed_receive` (MD, 10 December 2026,
    option A; with the session and with the send-only token alike). Only for a person the admin designated as a
    receiver, on their key phone; also with the send-only token (RV-S1). Answers {ok: true} for every message, matched
    or not; the phone decides nothing and keeps no code. Once per request ID. Refusals: not_available, not_signed_in,
    not_allowed, request_id_needed, receiver_key_needed, receiver_signature_needed, receiver_signature_bad."""
    from erpnext_drive_integrations.custom_hr import request_log
    from erpnext_drive_integrations.phone_app import number_check
    number_check.check_signed_receive(sender, text, received_at, request_id, signature)
    return request_log.once('number_check_receive', request_id,
                            lambda: number_check.receive_from_phone(sender, text, received_at), header=False,
                            content={'sender': sender, 'text': text, 'received_at': received_at})


@frappe.whitelist(methods=['GET'])
def number_check_receiver_key_challenge():
    """Option A (MD, 10 December 2026): a one-time challenge for the receiver phone's device key (`challenge`,
    `expires_in_s`). The receiver's own person on their key phone, with the full session only (never the send-only
    token). Refusals: not_available, not_signed_in, not_allowed."""
    from erpnext_drive_integrations.phone_app import number_check
    return number_check.receiver_key_challenge()


@frappe.whitelist(methods=['POST'])
def number_check_receiver_key_register(chain=None):
    """Option A: the receiver phone's device key (EC P-256, made in its hardware without user authentication) with
    its attestation chain over the challenge (`chain`, leaf first, Base64 DER each). Registering again replaces the
    key. Full session only. Answers {ok: true, receiver}. Refusals: not_available, not_signed_in, not_allowed,
    challenge_expired, receiver_key_not_attested (with `attestation_code`), receiver_key_unsupported,
    attestation_list_stale, attestation_not_configured."""
    from erpnext_drive_integrations.phone_app import number_check
    return number_check.receiver_key_register(chain)


@frappe.whitelist(methods=['POST'])
def number_check_receiver_beat(battery_pct=None, charging=None, request_id=None, sent_at=None, signature=None):
    """A receiver phone's check-in; `battery_pct` (0 to 100) and `charging` are optional. Answers {ok: true,
    every_s, silent_after_s, word, state: testing | confirmed}: check in every `every_s` seconds, and when woken
    (the data message `receiver_wake`, high priority: a check started, or a check-in was missed); hand over only
    messages that begin with `word`, a space and the code; `testing` means the admin has not sent the test message
    yet. Also with the send-only token (RV-S1). Signed by the receiver phone's device key (option A): `request_id`,
    `sent_at` (UTC, `2026-12-05T06:10:00Z`, the phone's clock corrected to the server's) and `signature` over
    `number_check_rules.signed_beat`. Refusals: not_available, not_signed_in, not_allowed, request_id_needed,
    receiver_key_needed, receiver_signature_needed, receiver_signature_bad, receiver_clock_wrong (a `sent_at` unreadable or more than 15 minutes
    from the server's clock)."""
    from erpnext_drive_integrations.phone_app import number_check
    return number_check.beat(battery_pct, charging, request_id, sent_at, signature)


@frappe.whitelist(methods=['GET', 'POST'])
def number_check_receiver_test(receiver=None):
    """For the admin (the Desk's button on a receiver): {to, text}, the SMS to send from any phone to a receiver
    that waits for its test message. Refusals: not_available, not_signed_in, not_allowed, not_found,
    receiver_confirmed."""
    from erpnext_drive_integrations.phone_app import number_check
    return number_check.receiver_test(receiver)
