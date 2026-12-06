"""The phone app's calls of this module (P150 crash reports; Cockpit's card list). Both are for signed-in people only,
and both are refused with `not_available` when the feature switch `phone_app` is off.

- `report_crash(report)`: one crash report, with no personal data (see `crash_rules.py` for the fields).
- `cockpit_cards()`: which of ERPNext's Number Cards this person sees on Cockpit, with what the phone sends to
  ERPNext's own call to read each figure as the person. It computes no figure.
- The mobile number check by reverse SMS (P184; `number_check.py`): `number_check_start`, `number_check_status`
  for the person; `number_checks_pending`, `number_check_in_person` for the project manager's in-person fallback;
  `number_check_receive`, `number_check_receiver_beat` for a receiver's phone (designated by the admin);
  `number_check_receiver_test` for the admin.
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
    """For the admin's phone, read only: `items` (each `name`, `user`, `full_name`, `number`, `enabled`, `state`,
    `battery_pct`, `charging`, `last_heard`, `last_used_at`), `count` and `limit` (`number_check_receivers_max`). The
    admin only, on the key phone. Refusals: not_available, not_signed_in, not_allowed, phone_only."""
    from erpnext_drive_integrations.phone_app import number_check
    return number_check.receiver_listing()


@frappe.whitelist(methods=['POST'])
def number_check_receive(sender=None, text=None, received_at=None):
    """A receiver's phone hands over one SMS it got that carries our fixed word (`word` in the check-in's answer):
    `sender` and `text` as they arrived, `received_at` when it arrived (optional). Only for a person the admin
    designated as a receiver, on their key phone. Answers {ok: true} for every message, matched or not; the phone
    decides nothing and keeps no code. Safe to send again. Refusals: not_available, not_signed_in, not_allowed."""
    from erpnext_drive_integrations.phone_app import number_check
    return number_check.receive_from_phone(sender, text, received_at)


@frappe.whitelist(methods=['POST'])
def number_check_receiver_beat(battery_pct=None, charging=None):
    """A receiver phone's check-in; `battery_pct` (0 to 100) and `charging` are optional. Answers {ok: true,
    every_s, silent_after_s, word, state: testing | confirmed}: check in every `every_s` seconds; hand over only
    messages that contain `word`; `testing` means the admin has not sent the test message yet. Refusals:
    not_available, not_signed_in, not_allowed."""
    from erpnext_drive_integrations.phone_app import number_check
    return number_check.beat(battery_pct, charging)


@frappe.whitelist(methods=['GET', 'POST'])
def number_check_receiver_test(receiver=None):
    """For the admin (the Desk's button on a receiver): {to, text}, the SMS to send from any phone to a receiver
    that waits for its test message. Refusals: not_available, not_signed_in, not_allowed, not_found,
    receiver_confirmed."""
    from erpnext_drive_integrations.phone_app import number_check
    return number_check.receiver_test(receiver)
