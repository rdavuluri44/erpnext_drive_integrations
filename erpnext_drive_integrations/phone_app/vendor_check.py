"""A vendor's number check without the app (P184; owner, 4 December 2026: vendors verify "the same reverse SMS from a
web page (a QR code takes a computer user to their phone)"). The page is `www/verify_my_number` (address
`/verify-my-number`); this file is its two open calls. They are open to anyone (a vendor has no account), POST only,
rate limited, and the only calls of this module that the proxy lets past the sign-in gateway
(`deployment/config/proxy/cloud-native-clients.yaml`):

- `start`: the vendor types the mobile number to check. The server makes a one-time code, picks the best receiver
  as for staff (`number_check.choose_receiver`; any confirmed receiver, owner 6 December 2026) and answers the receiving number, the text to send, an `sms:` link
  that opens the phone's SMS app filled in, and a QR code of that link for a person on a computer. A vendor's number
  is not on any record yet, so the number typed is the number checked: the SMS must come from exactly it.
- `status`: what became of it, by the opaque `check` token the start gave (random; the record keeps only a keyed
  hash). It answers `state` and `usable`, never the code, and the same for a token that does not exist.

The receiver phone hands the SMS to `number_check.receive_from_phone` as for staff; nothing here sees the SMS. The
check is a Phone Number Check of kind Vendor, with no user. Reaching vendor onboarding is `attach`, used by
`onboarding/mobile_check.py`.

Refusals (`code`): `not_available`, `rate_limited`, `mobile_invalid`, `number_check_not_configured`, `not_found`;
for `attach` also `not_verified`, `already_attached`, `token_expired`, `number_mismatch`.
"""
import secrets
import time
from datetime import timedelta

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.phone_app import crash, number_check, signup, signup_rules
from erpnext_drive_integrations.phone_app import number_check_rules as rules

DOCTYPE = rules.DOCTYPE
DAY = 86400
HOUR = 3600
QR_MAX = 600   # a QR code is drawn for a link up to this long


def refuse(message, code, exc=None):
    crash.refuse(message, code, exc)


def _address():
    return getattr(frappe.local, 'request_ip', None) or ''


def _qr(link):
    """The QR code of the `sms:` link as inline SVG, or None when the library is missing (the page then shows the
    link and the text plainly)."""
    from erpnext_drive_integrations.custom_hr import app_release
    try:
        return app_release.qr_svg(link) if len(link) <= QR_MAX else None
    except Exception:  # noqa: BLE001 - a missing picture never stops the check
        return None


def _row(token):
    """The vendor check of this token, or None."""
    token = rules.token_ok(token)
    if not token:
        return None
    return frappe.db.get_value(DOCTYPE, {'token_digest': rules.token_digest(signup.secret(), token),
                                         'kind': rules.VENDOR},
                               ['name', 'state', 'number', 'expires_at', 'expires_utc', 'matched_at', 'attached_to'],
                               as_dict=True)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def start(mobile=None):
    """A new check for the number typed. Answers `check` (the token the page keeps), `state`, `to`, `text`, `sms`,
    `qr` (SVG or None), `expires_at` and `expires_in_s`. The code is in this answer only, for the page of the person
    who typed the number; no answer after it carries it."""
    crash.require_feature()
    values = signup.settings()
    signup.limited('vendor-address', _address(), HOUR, values['vendor_check_per_address_hour'])
    try:
        digits = signup_rules.mobile(mobile)
    except signup_rules.SignupError as error:
        refuse(str(error), error.code)
    if not signup.count('vendor-number', digits, DAY, values['vendor_check_tries_day']):
        refuse('Too many checks for this number today. Try again tomorrow.', 'rate_limited', signup._rate_error())
    to = number_check.choose_receiver(None)
    now = now_datetime()
    minutes = values['number_check_code_minutes']
    seed, token = secrets.token_urlsafe(18), secrets.token_urlsafe(24)
    code = rules.code(signup.secret(), seed)
    number_check._insert(frappe.get_doc({
        'doctype': DOCTYPE, 'kind': rules.VENDOR, 'number': digits, 'state': rules.WAITING,
        'receiver': to['name'], 'sent_to': number_check.shown(to['number']), 'requested_at': now,
        'expires_at': now + timedelta(minutes=minutes),
        'expires_utc': number_check._epoch_text(time.time() + minutes * 60),
        'code_seed': seed, 'code_digest': rules.code_digest(signup.secret(), code),
        'token_digest': rules.token_digest(signup.secret(), token)}))
    frappe.db.set_value(number_check.RECEIVER, to['name'], 'last_used_at', now, update_modified=False)
    frappe.enqueue(number_check.WAKE_JOB, queue='short', enqueue_after_commit=False)
    text = rules.message(code)
    link = rules.sms_link(number_check.shown(to['number']), text)
    return {'check': token, 'state': rules.APP_STATE[rules.WAITING], 'to': number_check.shown(to['number']),
            'text': text, 'sms': link, 'qr': _qr(link), 'expires_at': number_check._epoch_text(time.time() + minutes * 60),
            'expires_in_s': minutes * 60}


@frappe.whitelist(allow_guest=True, methods=['POST'])
def status(check=None):
    """Answers `state` (`waiting`, `matched`, `expired`, `wrong_number`), `usable` (matched, not yet attached, within
    the token's time) and, while waiting, `expires_at`. Never the code. A token that does not exist is `not_found`."""
    crash.require_feature()
    values = signup.settings()
    signup.limited('vendor-status-address', _address(), HOUR, values['vendor_check_status_per_address_hour'])
    row = _row(check)
    if not row:
        refuse('This check was not found.', 'not_found', frappe.DoesNotExistError)
    signup.limited('vendor-status-token', row.get('name'), HOUR, values['status_per_install_hour'])
    now = now_datetime()
    shown, usable = rules.vendor_state(
        row.get('state'), get_datetime(row.get('expires_at')) if row.get('expires_at') else None,
        get_datetime(row.get('matched_at')) if row.get('matched_at') else None, now,
        values['vendor_check_token_minutes'], bool(row.get('attached_to')))
    out = {'state': shown, 'usable': usable}
    if shown == rules.APP_STATE[rules.WAITING]:
        out['expires_at'] = row.get('expires_utc')
    return out


def attach(check, onboarding, invited=None, already=None):
    """Attach a verified number to an onboarding record, once, within the token's time (`vendor_check_token_minutes`).
    Answers the number, when it was verified and how. `invited` is the number the invitation was made for (it must
    be the same); `already` is true when the record has a verified number. The check is locked while it is marked, so
    two calls cannot both succeed."""
    crash.require_feature()
    row = _row(check)
    if not row:
        refuse('This check was not found.', 'not_found', frappe.DoesNotExistError)
    doc = number_check._lock(row.get('name'))
    values = signup.settings()
    problem = rules.attach_problem(doc.state, get_datetime(doc.matched_at) if doc.matched_at else None,
                                   now_datetime(), values['vendor_check_token_minutes'], bool(doc.attached_to),
                                   doc.number, invited, already)
    if problem:
        refuse(problem[0], problem[1])
    doc.attached_to, doc.attached_at = onboarding, now_datetime()
    number_check._save(doc)
    return {'number': doc.number, 'verified_at': doc.matched_at, 'how': rules.SMS}
