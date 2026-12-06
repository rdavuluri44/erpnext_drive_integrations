"""The kill switch: "End all other sessions" (P183; owner, 4 December 2026).

From the key phone only, a person ends every other session of theirs: laptops, desktops and thin clients signed in
by the phone's QR code, tablets, an Apple sign-in, and any session with no device at all. The phone stays signed in.

* `listing` (the app's `my_sessions`): the other sessions on this site, with the device class and the times; never
  an address.
* `end` (the app's `end_other_sessions`): ends them here at once (the sign-in registry: the next request of each
  browser is signed out), asks the sign-in service to end them in every application and to block the tablet's key
  until the admin allows it again, ends the phone's send-only token (BG-1b: the app asks for a new one at its next
  unlocked sign-in), and queues a job that revokes the other devices' app tokens. It is recorded in the Activity Log (`kill-switch`) and the admin is alerted (no names in the alert).
* What could not be ended is named in the answer (`not_ended`) and alerted as a serious alert:
  `signin_service` (the sign-in service could not be asked: the sessions of the other applications may live until
  they expire), `other_apps` (the sign-in service ended the second devices only, because its policy does not know
  the kill switch yet), `tablet_block` (the tablet's key is not blocked).

* `allow_tablet` (the app's `tablet_allow`): the admin allows a person's tablet again, with a reason; an approval,
  so on the admin's key phone, and never for oneself.

**Refusal codes:** `phone_only` (not the key phone; an Apple sign-in never counts here); for `allow_tablet` also
`not_allowed`, `own_request`, `reason_needed`, `not_found`, `signin_service_error` and the refusals of every approval.

The rules are in `docs/guides/phone-approvals.md`; a lost phone is the admin's SOP `lost-phone-end-all-sessions`.
"""
import datetime

import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import presence
from erpnext_drive_integrations.custom_hr import presence_rules as rules

RECORD = 'kill-switch'
OTHER = 'other'   # a session with no device: a password session's row, or one made before P172
SIGNIN_SERVICE, OTHER_APPS, TABLET_BLOCK = 'signin_service', 'other_apps', 'tablet_block'
JOB = 'erpnext_drive_integrations.custom_hr.kill_switch.end_job'


def _time(seconds):
    """A registry time (seconds since 1970) as UTC text, or None."""
    if not seconds:
        return None
    return datetime.datetime.fromtimestamp(int(seconds), datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def row_of(row):
    """What the person sees of one session: a short ID, the device class, when it started and its last use. No
    address and no browser ID."""
    keys = row.keys()
    started = row['auth_time'] if 'auth_time' in keys and row['auth_time'] else row['created']
    last_seen = row['last_seen'] if 'last_seen' in keys else None
    return {'id': row['hash'][:12], 'device': row['device'] if row['device'] in rules.DEVICES else OTHER,
            'started': _time(started), 'last_used': _time(last_seen)}


def require_phone():
    """Only the key phone: the kill switch is the phone's, and an Apple sign-in (which stands in for the phone for
    approvals while the owner's switch is on) is itself one of the sessions it ends."""
    if presence.request_device() != rules.PHONE:
        presence.refuse(_('Only your phone can do this.'), rules.PHONE_ONLY)


def _this_browser():
    kind, row = presence._session()
    return row['browser'] if row is not None and 'browser' in row.keys() else None


def listing():
    from erpnext_drive_integrations.portal import sso
    require_phone()
    rows = [row_of(row) for row in sso.other_sessions(frappe.session.user, rules.PHONE)]
    return {'sessions': rows, 'count': len(rows)}


def end():
    """End every other session of the signed-in person. Answers `ended` (the sessions ended on this site, as
    `listing` gives them), `not_ended` (codes, see the module text), `tablet_blocked` and `cancelled_requests` (how
    many approvals sent to the phone from those devices were cancelled)."""
    from erpnext_drive_integrations.custom_hr import signin_service
    from erpnext_drive_integrations.portal import sso
    require_phone()
    user = frappe.session.user
    ended = [row_of(row) for row in sso.end_other_sessions(user, rules.PHONE, _this_browser())]
    # Queued now, whatever this request does (as presence._enqueue): the request log never commits inside a call.
    frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, user=user)
    # The requests those devices started (an approval sent to the phone) are cancelled with them.
    from erpnext_drive_integrations.custom_hr import phone_requests
    cancelled = phone_requests.cancel_all(user, RECORD)
    # BG-1b (owner, 6 December 2026): the phone's send-only token ends too; the app asks for a new one at its next
    # unlocked sign-in.
    from erpnext_drive_integrations.custom_hr import send_token
    send_token.end(user, send_token.KILL_SWITCH)
    not_ended, tablet_blocked = [], False
    try:
        signin_service.end_other_sessions(user, RECORD)
        tablet_blocked = True
    except signin_service.Refused:
        # The sign-in service's policy does not know the kill switch yet: the second devices (QR sign-ins and the
        # tablet) end there as before; an Apple sign-in and the tablet's key are not covered.
        not_ended += [OTHER_APPS, TABLET_BLOCK]
        try:
            signin_service.end_second_device_sessions(user, RECORD)
        except signin_service.Unavailable:
            not_ended = [SIGNIN_SERVICE, TABLET_BLOCK]
    except signin_service.Unavailable:
        not_ended = [SIGNIN_SERVICE, TABLET_BLOCK]
    record(user, ended, not_ended)
    return {'ended': ended, 'not_ended': not_ended, 'tablet_blocked': tablet_blocked, 'cancelled_requests': cancelled}


def record(user, ended, not_ended):
    """The Activity Log entry and the admin's alert. Neither stops the kill switch."""
    devices = ', '.join(sorted(row['device'] for row in ended)) or 'none'
    text = f'{RECORD}: {len(ended)} other session(s) ended ({devices})' + (
        f'; not ended: {", ".join(not_ended)}' if not_ended else '')
    try:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': text[:140], 'content': text, 'operation': '',
                        'status': 'Success', 'user': user}).insert(ignore_permissions=True)
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{RECORD} not recorded')
    try:
        from erpnext_drive_integrations.custom_hr import app_settings
        day = frappe.utils.now_datetime().date()
        if not_ended:
            app_settings.alert(f'{RECORD}-not-ended-{day}', 'A kill switch could not end everything',
                               f'Not ended: {", ".join(not_ended)}. Who and when is in the Activity Log (subject '
                               f'"{RECORD}"). End the person\'s sessions at the sign-in service by hand.',
                               severity='critical')
        app_settings.alert(f'{RECORD}-{day}', 'A person ended all their other sessions',
                           f'The kill switch was used on {day}. Who and when is in the Activity Log (subject '
                           f'"{RECORD}"). A tablet stays blocked until the admin allows it again.',
                           severity='warning')
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{RECORD} alert not sent')


def allow_tablet(user, reason):
    """The admin allows a person's tablet again after their kill switch blocked it. An approval: on the admin's key
    phone, after the day's check-in; never one's own tablet. Recorded in the Activity Log."""
    from erpnext_drive_integrations.custom_hr import access, signin_service
    presence.guard(rules.APPROVE)
    admin = frappe.session.user
    if not access.is_manager(admin):
        presence.refuse(_('Only the admin allows a tablet again.'), 'not_allowed')
    user = str(user or '').strip()
    if not user or not frappe.db.exists('User', user):
        presence.refuse(_('There is no such person.'), 'not_found', frappe.DoesNotExistError)
    if user == admin:
        presence.refuse(_('Another admin allows your own tablet.'), 'own_request')
    reason = str(reason or '').strip()
    if rules.reason_problem(reason) if hasattr(rules, 'reason_problem') else not 5 <= len(reason) <= 1000:
        presence.refuse(_('Give the reason in 5 to 1,000 characters.'), 'reason_needed', frappe.ValidationError)
    try:
        signin_service.allow_tablet(user, reason)
    except signin_service.Unavailable as error:
        presence.refuse(_('The sign-in service could not allow the tablet: {0}').format(error),
                        'signin_service_error', frappe.ValidationError)
    try:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{RECORD}: tablet allowed again for {user}'[:140],
                        'content': reason, 'operation': '', 'status': 'Success', 'user': admin}).insert(
            ignore_permissions=True)
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{RECORD}: tablet allowed, not recorded')
    return {'code': 'done', 'user': user, 'tablet_blocked': False}


def end_job(user):
    """Background job: revoke the app tokens of every device but the phone. Frappe's own cookie sessions need no
    work here: under the sign-in rule (`portal.sso.before_request`) a session whose browser is revoked, or that has
    no row in the sign-in registry (a password session), is signed out at its next request. The job's own
    transaction is committed by the worker."""
    from erpnext_drive_integrations.portal import mobile
    return mobile.end_other_tokens(user, rules.PHONE)
