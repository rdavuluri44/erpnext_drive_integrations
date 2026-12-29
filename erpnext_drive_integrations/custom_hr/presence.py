"""Device and presence security on a site (P172; owner's decision of 2 December 2026). The rules are in
`presence_rules.py`; the SOPs are `docs/sop/second-devices.md`, `docs/sop/app-key-enrolment-and-rekey.md`,
`docs/sop/promoters-check-in-exemption.md` and `docs/sop/work-from-home.md`; the guide is
`docs/guides/device-and-presence.md`.

**Where it is checked.** Like P118, where a person's own request acts, never on the system's own work (installs,
migrations, patches, the Administrator, background jobs and the scheduler):

* `guard(action)` at the start of every verify, approve and pay call of our own modules (attendance verify, review,
  review_many, hr_confirm, the attendance exception review, face registration confirm, the face queue, team requests,
  phone sign-up, P118's approval_decide, the incident decision), and at every submit of our own (attendance submit);
* the document hooks (`presence_hooks.py`), for every route at once (the Desk, `frappe.client`, REST v1 and v2,
  `run_doc_method`, workflow actions by mail, bulk actions run in the request): a workflow state moved by a decision
  is an approve, a move by a transition marked "Sends for approval" or "Withdraws the request" is a submit; a
  payment document submitted is a pay (`PAY_DOCTYPES`); any other submit is a submit;
* the calls that queue such work for a background job are checked in the request that queues it: Frappe's bulk
  workflow approval, its submission queue, P118's bulk submit and document methods (`entry_points.py`), Data Import
  of payment documents, and an Auto Repeat that would submit payments;
* every request (`check_request`, an `auth_hooks` entry): a suspended person is signed out; a second device's idle
  time, hard cap and the network rule.

**Refusal codes:** `phone_only` (verify, approve and pay only on the key phone), `no_check_in` (no check-in today
after the grace window), `away_today` (absent or on leave: an incident is opened), `key_suspended`, `session_idle`,
`session_expired`, `network_mismatch`, and the check-in's own (`cue_*`, `signature_*`, `key_*`).

**Signed decisions** (P217, S10; MDD-2): from the key phone's app every verify, approve and pay carries the phone key's
signature over that very request (`require_signed_decision`, after the device rule): `signature_needed`,
`signature_invalid`, `signature_mismatch`, `signature_expired`, `signature_used`, `key_check_unavailable`.
"""
import datetime
import json
import time

import frappe

_ = getattr(frappe, '_', None) or (lambda text: text)
# The small fake Frappe of some tests has no whitelist; the real one always has.
_whitelist = getattr(frappe, 'whitelist', None) or (lambda **_kwargs: (lambda function: function))

from erpnext_drive_integrations.custom_hr import presence_rules as rules

INCIDENT = 'Presence Incident'
MARK = 'Key Mark'   # what an administrator's block leaves on a person's key (admin_tools.py); a Lift leaves the key as it is while one stands
EXEMPTION = 'Promoter Exemption'
# An incident (owner, D2 of 2 December 2026): Open (the person's sessions ended, the day flagged); HR (or the admin)
# confirms it, Suspended (the key is suspended now), or clears it, Cleared; a suspension is Lifted by HR or the admin.
OPEN, SUSPENDED, CLEARED, LIFTED = 'Open', 'Suspended', 'Cleared', 'Lifted'
# Payment documents: submitting one pays (owner: "pay only on the phone"). A Journal Entry pays when it is a bank or
# cash entry.
PAY_DOCTYPES = rules.PAY_DOCTYPES
PAYING_JOURNALS = ('Bank Entry', 'Cash Entry')
# Document methods that pay (called through run_doc_method or REST v2), per document type.
PAY_METHODS = {'Payroll Entry': ('submit_salary_slips', 'make_bank_entry', 'make_payment_entry'),
               'Payment Order': ('make_payment_records',)}
# Requests that are not a person's use of a second device (the Desk's own polling): they do not reset the idle time.
IDLE_IGNORED = ('erpnext_drive_integrations.portal.sso.session_status', 'frappe.auth.get_logged_user',
                'erpnext_drive_integrations.portal.hub.context')
SUSPENDED_CACHE_SECONDS = 300


# ---------- answers ----------

def refuse(message, code, exc=None):
    from erpnext_drive_integrations.custom_hr import request_log
    frappe.clear_messages()
    request_log.refuse(message, code, exc or frappe.PermissionError)


def _local(name, default=None):
    return getattr(getattr(frappe, 'local', None), name, default)


def _set_local(name, value):
    try:
        setattr(frappe.local, name, value)
    except AttributeError:
        pass


# ---------- when the rules apply ----------

def in_request():
    return _local('request') is not None


def system_work():
    flags = frappe.flags
    return bool(flags.get('in_install') or flags.get('in_migrate') or flags.get('in_patch')
                or flags.get('in_setup_wizard') or frappe.session.user in (None, '', 'Guest', 'Administrator'))


def applies():
    """The rules check a person's own request, never the system's work."""
    return in_request() and not system_work()


# ---------- the device of this request ----------

def request_device():
    """`phone`, `tablet`, `qr`, `apple` or None: from our native app's checked token (its sign-in's device), or from
    the cookie session's sign-in. A request with any other Authorization (an API key, another OAuth client) is no
    device, whatever cookie it carries."""
    if _local('p172_device', False) is not False:
        return _local('p172_device')
    from erpnext_drive_integrations.custom_hr import send_token
    if send_token.in_use():
        # BG-1b: a send-only token is issued only to the key phone's own app sign-in, and is accepted only by the
        # calls that send what the phone already made (send_token.CALLS); verify, approve and pay refuse it (guard).
        _set_local('p172_device', rules.PHONE)
        return rules.PHONE
    from erpnext_drive_integrations.portal import mobile, sso
    binding = mobile.token_binding_now()
    if binding is not None:
        device = mobile.binding_device(binding)
    elif frappe.get_request_header('Authorization'):
        device = None
    else:
        device = sso.session_device()
    _set_local('p172_device', device)
    return device


APPLE_SIGNIN = 'apple-signin'


def apple_counts():
    """Owner, 2 December 2026: until the ERP Mobile iPhone app exists, a member of the Apple exception group signed
    in with Apple (`unformat_device` `apple`, and the group in the verified ID token) counts as their key phone, while
    the owner's switch `apple_signin_approvals` is on. An Apple Passwords key syncs to the person's iPad and Mac, so
    this means "the person's Apple devices" (the risk the owner accepted for the Apple group on 30 November 2026)."""
    if request_device() != rules.APPLE or setting('apple_signin_approvals') != 'yes':
        return False
    from erpnext_drive_integrations.portal import sso
    return sso.session_apple_member()


def what_text(action, doctype=None, name=None, amount=None):
    words = {rules.VERIFY: 'Verified', rules.APPROVE: 'Approved', rules.PAY: 'Paid'}.get(action, action)
    thing = f'{doctype} {name}' if doctype and name else (doctype or 'an item')
    return f'{words} {thing}' + (f' ({rules.amount_text(amount)})' if amount is not None else '') + \
        ' with your Apple sign-in.'


def record_apple(action, doctype=None, name=None, amount=None):
    """Every verify, approve or pay through an Apple sign-in is written down as `apple-signin` (Frappe's Activity
    Log, with the document and the amount when there is one), and the person is told on their devices (AP2: a bell
    notice, which the phone gets as a push, and the Inbox). All in this request: undone with it if it fails."""
    user, text = frappe.session.user, what_text(action, doctype, name, amount)
    try:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{APPLE_SIGNIN}: {action}', 'content': text,
                        'status': 'Success', 'user': user, 'reference_doctype': doctype,
                        'reference_name': name}).insert(ignore_permissions=True)
    except Exception:  # noqa: BLE001 - the record never stops the action; the error log keeps that it failed
        frappe.log_error(title=f'{APPLE_SIGNIN} not recorded')
    try:
        frappe.get_doc({'doctype': 'Notification Log', 'for_user': user, 'type': 'Alert', 'subject': text,
                        'document_type': doctype if name else None, 'document_name': name}).insert(
            ignore_permissions=True)
        tell_self(user, doctype, name, text)
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{APPLE_SIGNIN} notice not sent')


def tell_self(user, doctype, name, text):
    """The Inbox notice to the person who acted (the notification service tells everyone but the actor, so this one
    is written here, as its `inform` records are)."""
    from erpnext_drive_integrations.notifications import rules as notice_rules
    from erpnext_drive_integrations.notifications import service as notices
    now = frappe.utils.now_datetime()
    reference = (doctype or 'Activity Log', name or APPLE_SIGNIN + '-' + str(now))
    key = notice_rules.record_key(notice_rules.INFORM, reference[0], reference[1], user)
    frappe.get_doc(dict(doctype=notices.RECORD, user=user, kind=notice_rules.INFORM, reason=APPLE_SIGNIN,
                        reference_doctype=reference[0], reference_name=reference[1], state=APPLE_SIGNIN,
                        waiting_since=now, record_key=key, open_key=None, resolved_at=now, subject=text,
                        channel=notice_rules.INBOX, sent_at=now)).insert(ignore_permissions=True)


def require_phone(action, doctype=None, name=None, amount=None):
    if not rules.phone_only_refused(action, request_device()):
        return
    if apple_counts():
        # AP1 (owner, 2 December 2026): a payment above the Apple limit, or one whose amount is not known here,
        # needs the key phone.
        if action == rules.PAY or doctype in PAY_DOCTYPES or amount is not None:
            limit = setting('apple_pay_limit')
            if amount is None or amount > limit:
                refuse(_('A payment above {0} needs your key phone, not your Apple sign-in.').format(
                    rules.amount_text(limit)), 'apple_pay_limit')
        record_apple(action, doctype, name, amount)
        return
    # P183 (owner, 4 December 2026): from a second device the item goes to the person's phone; it is still not done
    # here.
    from erpnext_drive_integrations.custom_hr import phone_requests
    if phone_requests.offer(action, doctype, name, request_device(), _session_mark()):
        phone_requests.name_document(doctype, name)  # the Desk's panel asks about this document
        refuse(_('Sent to your phone. Open it there and confirm with your fingerprint.'), phone_requests.SENT)
    if doctype and phone_requests.without_route(doctype):   # the phone could not open it either
        refuse(_('This needs approval steps, and there are none yet. Ask an administrator.'), rules.PHONE_ONLY)
    refuse(_(rules.PHONE_ONLY_TEXT[action]) + ' ' + _('It cannot be done on this device.'), rules.PHONE_ONLY)


def _session_mark():
    '''The first 12 characters of this request's session in the sign-in registry (as the kill switch lists it), or
    None.'''
    try:
        kind, row = _session()
        return row['hash'][:12] if row is not None and 'hash' in row.keys() else None
    except Exception:  # noqa: BLE001 - no registry: the request is still sent
        return None


def apple_daily_digest(day=None):
    """AP3: every day, the day before's Apple-sign-in approvals to the owner: one admin alert (no names in it) and a
    mail to each owner with the list."""
    from erpnext_drive_integrations.custom_hr import app_settings
    day = day or (frappe.utils.now_datetime().date() - datetime.timedelta(days=1))
    rows = frappe.get_all('Activity Log', filters={'subject': ['like', APPLE_SIGNIN + ':%'],
                                                     'creation': ['between', [str(day), str(day)]]},
                          fields=['user', 'content', 'reference_doctype', 'reference_name', 'creation'],
                          order_by='creation asc', limit=2000)
    if not rows:
        return 0
    app_settings.alert(f'apple-signin-{day}', 'Approvals with an Apple sign-in',
                       f'{len(rows)} on {day}. The list went to the owner by mail; each is in the Activity Log '
                       f'(subject "{APPLE_SIGNIN}").', severity='warning')
    lines = [f'{r.get("creation")}  {r.get("user")}  {r.get("content") or ""}' for r in rows]
    app_settings.tell_owners(f'Approvals with an Apple sign-in on {day}: {len(rows)}', '\n'.join(lines))
    return len(rows)


# ---------- settings ----------

def setting(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(key)


# ---------- the person's day ----------

def employee_of(user):
    return frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'name')


def exempt(user):
    """A promoter whose exemption is on (Promoter Exemption, kept by the admin): no daily check-in, no "no check-in,
    no work", no absent-day suspension."""
    return bool(frappe.db.get_value(EXEMPTION, {'user': user, 'exempt': 1}, 'name'))


def _shift_type(employee, day):
    assigned = frappe.get_all('Shift Assignment', filters={
        'employee': employee, 'docstatus': 1, 'status': 'Active', 'start_date': ['<=', day]},
        or_filters=[['end_date', 'is', 'not set'], ['end_date', '>=', day]], pluck='shift_type', limit=1)
    if assigned:
        return assigned[0]
    default = frappe.db.get_value('Employee', employee, 'default_shift')
    if default:
        return default
    user = frappe.db.get_value('Employee', employee, 'user_id')
    from erpnext_drive_integrations.custom_hr.access import self_sites
    for site in self_sites(user) if user else []:
        shift = frappe.db.get_value('Field Site', site, 'day_shift')
        if shift:
            return shift
    return None


def day_started_at(employee, now):
    """The person's working day at this moment and when it started: their shift's start (Shift Assignment, else the
    employee's default shift, else their check-in site's day shift), or the fallback hour
    (`presence_day_start_hour`). A shift that crosses midnight (a night shift) still running after midnight is the
    shift that started yesterday: its day is yesterday, as a night shift's attendance date is the day it starts."""
    day = now.date()
    yesterday = day - datetime.timedelta(days=1)
    shift = _shift_type(employee, yesterday)
    if shift:
        start, end = frappe.db.get_value('Shift Type', shift, ['start_time', 'end_time']) or (None, None)
        if rules.crosses_midnight(start, end) and now < rules.day_start(day, end, 0):
            return yesterday, rules.day_start(yesterday, start, setting('presence_day_start_hour'))
    shift = _shift_type(employee, day)
    start = frappe.db.get_value('Shift Type', shift, 'start_time') if shift else None
    return day, rules.day_start(day, start, setting('presence_day_start_hour'))


def checked_in(employee, day):
    """A check-in that day (owner, D1 of 2 December 2026: counted by its capture time once it arrives): the person's
    own, also one waiting for an approver (a Poor GPS site, an offline one), or a supervisor's mark of Present; not
    rejected, and not cancelled by HR (P24). And one still waiting to sync on the key phone, which the phone shows with its request
    (`pending_check_in`)."""
    base = {'employee': employee, 'attendance_date': day, 'attendance_status': 'Present'}
    # One the server could not match to the person's face (taken without signal) counts only once approved.
    if frappe.db.exists('Field Attendance Entry', dict(base, state=['not in', ['Rejected', 'Draft', 'Cancelled']],
                                                       own_face_problem=['is', 'not set'])):
        return True
    if frappe.db.exists('Field Attendance Entry', dict(base, state='Approved')):
        return True
    return pending_check_in(day)


PENDING_MINUTES = 15  # a waiting check-in shown with requests counts this long after it is first shown, then it must arrive


PENDING_HEADER = 'X-Unformat-Pending-Check-In'


def pending_check_in(day):
    """An own check-in taken on the key phone and not yet arrived (no signal at the time), shown with this request as
    `<signed>.<signature>` in the header `X-Unformat-Pending-Check-In`: the same signed document the check-in will
    carry. It counts when the key phone sends it, the key's signature holds, it names this person, it was taken
    without signal, and its capture time is on this day and not in the future. Anything else counts as nothing (the
    request is then judged without it)."""
    value = str(frappe.get_request_header(PENDING_HEADER) or '').strip()
    if not value or '.' not in value or request_device() != rules.PHONE:
        return False
    signed, signature = value.rsplit('.', 1)
    user = frappe.session.user
    try:
        raw, document = rules.signed_document(signed)
        from erpnext_drive_integrations.custom_hr import signin_service
        if not rules.verify_signature(signin_service.phone_public_key(user), rules.CHECK_IN, raw, signature):
            return False
    except (rules.RuleError, Exception):  # noqa: BLE001 - evidence that cannot be checked is no evidence
        return False
    if document.get('user') != user or not document.get('offline') or not document.get('device_captured_at'):
        return False
    try:
        captured = frappe.utils.get_datetime(document['device_captured_at'])
    except Exception:  # noqa: BLE001
        return False
    now = frappe.utils.now_datetime()
    if not (captured.date() == day and captured <= now + datetime.timedelta(minutes=5)):
        return False
    # It counts for PENDING_MINUTES from the first request that shows it: long enough for the phone to send it, never
    # all day for one that never arrives.
    import hashlib
    key = 'p172:pending:' + hashlib.sha256(raw).hexdigest()
    first = frappe.cache.get_value(key)
    if first is None:
        first = int(time.time())
        frappe.cache.set_value(key, first, expires_in_sec=24 * 3600)
    return int(time.time()) - int(first) <= PENDING_MINUTES * 60


def work_from_home(employee, day):
    """Approved work from home that day (P174, asked and approved with the leave application: its leave application,
    `work_from_home.approved_day`)."""
    from erpnext_drive_integrations.custom_hr import work_from_home as wfh
    return bool(wfh.approved_day(employee, day))


def away_today(employee, day):
    """Why the person counts as away today (rules.absence), or None. A check-in of the day (also one waiting to sync,
    D1) means the person is not absent; an approved leave still counts unless the day is approved work from home."""
    statuses = frappe.get_all('Attendance', filters={'employee': employee, 'attendance_date': day, 'docstatus': 1},
                              pluck='status')
    leaves = frappe.get_all('Leave Application', filters={
        'employee': employee, 'status': 'Approved', 'docstatus': 1, 'from_date': ['<=', day], 'to_date': ['>=', day]},
        fields=['half_day', 'half_day_date'])
    on_leave = any(not (row.get('half_day') and str(row.get('half_day_date')) == str(day)) for row in leaves)
    team_absent = bool(frappe.db.exists('Field Attendance Entry', {
        'employee': employee, 'attendance_date': day, 'attendance_status': 'Absent', 'state': ['!=', 'Rejected']}))
    if not (statuses or on_leave or team_absent):
        return None
    if not on_leave and 'On Leave' not in statuses and checked_in(employee, day):
        return None  # marked absent, but checked in: present
    return rules.absence(statuses, on_leave, team_absent, work_from_home(employee, day))


def cleared_today(user, day):
    """HR or the admin found the day's activity legitimate (Cleared, or a suspension Lifted): the rest of the day
    passes."""
    return bool(frappe.db.get_value(INCIDENT, {'user': user, 'day': day, 'state': ['in', [CLEARED, LIFTED]]}, 'name'))


# ---------- the guard ----------

def _app_token():
    """Whether this request came with our app's own checked token (a web page on the phone has a cookie session)."""
    from erpnext_drive_integrations.portal import mobile
    return mobile.token_binding_now() is not None


def guard(action, doctype=None, name=None, amount=None, check_in=True, *, by_statement=False):
    """Every verify, approve, pay and submit of a person's request: the key not suspended; not away today (else the
    day is flagged and their sessions end); the key phone for verify, approve and pay; a check-in today after the
    grace window. Each action is checked once per request. `check_in` False (P290, only `face_registration_decide` on
    a first registration while the person deciding has no confirmed face of their own) leaves out only the check-in
    today; every other rule and the signature stay, and the pass is not remembered for the rest of the request.
    `by_statement` True (owner, 24 December 2026, #225; only `site_zones`, only an approve): the phone key signed this
    approval together with the drawing or the walk, and `site_zones.statement` found it matching and in time, so from
    the app's own token no second signature is asked for. Every other rule stays, and this pass is not remembered either."""
    if not applies():
        return
    from erpnext_drive_integrations.custom_hr import send_token
    if send_token.in_use() and action in rules.PHONE_ONLY_ACTIONS:
        send_token.refuse_send_only()  # BG-1b: a send-only token never verifies, approves or pays
    recheck_window(action, doctype)
    done = _local('p172_passed') or set()
    if action in done:
        return
    user = frappe.session.user
    if suspended(user):
        refuse(_('Your sign-in key is suspended. HR will contact you.'), 'key_suspended',
               frappe.AuthenticationError)
    if not exempt(user):
        employee = employee_of(user)
        now = frappe.utils.now_datetime()
        if employee:
            why = away_today(employee, now.date())
            if why and not cleared_today(user, now.date()):
                open_incident(user, employee, now.date(), why, action, doctype, name)
                refuse(_('You are marked absent or on leave today, so you cannot work in the system. Your sessions '
                         'were ended, and HR and your project manager have been told.'), 'away_today',
                       frappe.AuthenticationError)
        require_phone(action, doctype, name, amount)
        if employee:
            day, started = day_started_at(employee, now)
        else:  # nobody to check in as: the fallback hour, and never a check-in (HR links the employee record)
            day = now.date()
            started = rules.day_start(day, None, setting('presence_day_start_hour'))
        if check_in and rules.grace_over(started, now, setting('check_in_grace_minutes')) and not (
                employee and checked_in(employee, day)):
            refuse(_('Check in with your phone first: without a check-in today you cannot submit, verify, approve '
                     'or pay.') if employee else _('Your user has no active employee record to check in with, so '
                                                   'after the start of the day you cannot submit, verify, approve or '
                                                   'pay. Ask HR.'), 'no_check_in')
    else:
        require_phone(action, doctype, name, amount)
    if not (by_statement is True and action == rules.APPROVE and _app_token()):
        require_signed_decision(action, doctype, name)
    if action in rules.PHONE_ONLY_ACTIONS and doctype and name and request_device() == rules.PHONE:
        # P183: decided on the phone: a request the person started on a computer for this document is done.
        from erpnext_drive_integrations.custom_hr import phone_requests
        phone_requests.done(user, doctype, name)
    if check_in and by_statement is not True:
        done.add(action)
        _set_local('p172_passed', done)


# ---------- a decision signed by the phone key (P217, S10; MDD-2) ----------

SIGNED_DECISION_LOCAL = 'p217_signed'


def signed_decisions_on():
    """MDD-2: every verify, approve and pay is signed by the phone key. The owner's switch `decision_signature` turns
    it off on any site under the owner's exception (owner, 14 December 2026: "ok", until the app that signs ships;
    it replaced O1, which allowed it only on a test site). Only the owner's own save counts: a `no` written around
    the page is held at the newest settings version (app_settings.values), and while it is off the admin alert inbox
    shows a standing notice (app_settings.signature_notice)."""
    return setting('decision_signature') != 'no'


def decision_target():
    """What the signed document names as the call: the whitelisted method's path, or the request's own path for a
    REST document route."""
    from erpnext_drive_integrations.portal import mobile
    path = getattr(_local('request'), 'path', None)
    return mobile.method_path(path) or str(path or '')


def require_signed_decision(action, doctype=None, name=None, strict=False):
    """P217 (S10), part 1: a verify, approve or pay from the key phone's app carries the phone key's signature over
    this very request (`X-Signed-Decision`): the person, the call, the request ID and the SHA-256 of the exact body,
    signed within `decision_signature_seconds` (corrected by the phone's clock difference), and used once. Checked once
    per request, after the device rule. A resend of a request whose first answer is kept passes the one-use mark, so
    `request_log.once` answers it with the first answer. The app's own resend of a request that was not carried out (a
    lost answer, no signal; MD, 11 December 2026) is accepted up to the hours its kind allows after the fingerprint
    (P311, owner and MD 20 December 2026: `decision_resend_hours_<kind>`, `presence_rules.decision_kind`; 0, payments by
    default: only with signal; a call of no kind: `decision_resend_hours`).

    The two sign-ins that cannot sign (owner, 11 December 2026 on #225): an Apple sign-in of the Apple exception group
    passes unsigned only while the owner's `apple_signin_approvals` is on (O2; each such decision is recorded and goes
    into the owner's daily summary, `record_apple` and `apple_daily_digest`, as before), and a web page on the phone,
    which has a cookie session instead of the app's token, stays refused (O3, `decision_web_view_unsigned` = no:
    signed decisions are on in production only once every decision screen is native). Refusals: `signature_needed`,
    `signature_invalid`, `signature_mismatch`, `signature_expired`, `signature_used`, `key_check_unavailable`.

    `strict` (P241, `pn_join` only): the signature counts once, with no exception for a request whose answer is kept
    (the private network's join key is never kept for a repeat answer)."""
    if action not in rules.PHONE_ONLY_ACTIONS or _local(SIGNED_DECISION_LOCAL) or not signed_decisions_on():
        return
    from erpnext_drive_integrations.portal import mobile
    device = request_device()
    if device == rules.APPLE:
        # O2 (owner): only as the Apple exception, while its switch is on; no looser path of its own.
        if not apple_counts():
            refuse(_('An Apple sign-in cannot sign this with a phone key. Do it on your key phone.'),
                   'signature_needed')
        _set_local(SIGNED_DECISION_LOCAL, True)
        return
    if device != rules.PHONE:
        return  # refused by the device rule already
    if mobile.token_binding_now() is None:
        if setting('decision_web_view_unsigned') != 'yes':
            refuse(_('A web page cannot sign this with your phone key. Do it on the app\'s own screen.'),
                   'signature_needed')
        _set_local(SIGNED_DECISION_LOCAL, True)
        return
    value = str(frappe.get_request_header(rules.DECISION_HEADER) or '').strip()
    if not value or '.' not in value:
        refuse(_('This needs your fingerprint on the phone. Update the app.'), 'signature_needed',
               frappe.ValidationError)
    signed, signature = value.rsplit('.', 1)
    user = frappe.session.user
    document, key = _verified_by(rules.DECISION, user, signed, signature)
    from erpnext_drive_integrations.custom_hr import late_save, request_log
    form = getattr(frappe.local, 'form_dict', None) or {}
    given = form.get('request_id') if isinstance(form.get('request_id'), str) else None
    request = _local('request')
    body = request.get_data() if callable(getattr(request, 'get_data', None)) else b''
    target = decision_target()
    sent = {'user': _signed_as(document, user, key, target, form, body), 'method': target,
            'request_id': request_log.given(given), 'body_sha256': rules.body_digest(body)}
    window = int(setting('decision_signature_seconds'))
    # P311 (owner and MD, 20 December 2026): how late it may arrive depends on what it decides (an owner-only setting
    # per kind, within bounds fixed in code; 0 for payments by default: only with signal); a call of no kind keeps
    # `decision_resend_hours`, a document of no kind takes the fewest hours (fail closed).
    resend = _hours(sent['method'], action, doctype) * 3600
    now = frappe.utils.now_datetime()
    problem = rules.decision_problem(document, sent, now, window, late_save._zone(), resend)
    late = not problem and rules.decision_problem(document, sent, now, window, late_save._zone())
    if problem:
        code, field = problem
        age = _age(document, now)
        if code == 'signature_expired' and age is not None and age < 0:
            _reason(CLOCK_AHEAD)
        refuse({'signature_mismatch': _('What was sent differs from what the phone signed ({0}). Do it again.'),
                'signature_expired': _expired_sentence(resend, age),
                'signature_invalid': _('The phone\'s signature could not be read ({0}). Update the app.')}[code]
               .format(field), code, frappe.ValidationError)
    # P311: every later guard of this request checks its own document's kind against this age (`recheck_window`).
    _set_local(SIGNED_AGE_LOCAL, ((now - rules.signed_moment(document, late_save._zone())).total_seconds(),
                                  sent['method']))
    # The one-use mark lasts the highest any window may be set to: decision_resend_hours (1-72) for a call of no kind,
    # so raising a window's hours later never outlives it.
    once_only(signature, user, sent['request_id'], window, rules.MOST_HOURS * 3600, strict)
    if late:
        stale_check(form, doctype, name)  # a resend past the window: never over newer server data
        _set_local(MADE_OFFLINE_LOCAL, rules.signed_moment(document, late_save._zone()))
    _set_local(SIGNED_DECISION_LOCAL, True)


def _signed_as(document, user, key, target, form, body):
    """What the document must name as the person: the sign-in name. Only for the approval of an update (P198, owner
    27 December 2026), whose document the PCs read from a public server, also the mark of the key that made this very
    signature, `desktop_updates.rules.key_mark`. Who it was is known from the sign-in, as before."""
    from erpnext_drive_integrations.desktop_updates import rules as updates
    if target == updates.CALL and form.get('page') == updates.PAGE and updates.page_of(body) == updates.PAGE:
        mark = updates.key_mark(key)
        if document.get('user') == mark:
            return mark
    return user


SIGNED_AGE_LOCAL = 'p311_signed_age'
WINDOW_DOCTYPE_LOCAL = 'p311_window_doctype'


def window_document(doctype):
    """P311: a document type this request makes or decides besides the guard's (HR's request for another person:
    `decides` names the Employee, the request is made of `doctype`), for the hours only: its kind can only make the
    window shorter. Never used to route a computer's request to the phone (the guard's own document does that)."""
    _set_local(WINDOW_DOCTYPE_LOCAL, doctype)


def _hours(method, action, doctype):
    """The hours of this signed decision (`rules.decision_hours`), and never more than those of the document type
    `window_document` named."""
    hours = rules.decision_hours(method, action, doctype or (_local(DECIDES_LOCAL) or (None,))[0], setting)
    extra = _local(WINDOW_DOCTYPE_LOCAL)
    if isinstance(extra, str) and extra in rules.DOCUMENT_KINDS:
        hours = min(hours, rules.window_hours(rules.DOCUMENT_KINDS[extra], setting))
    return hours


CLOCK_AHEAD = 'clock_ahead'


def _reason(reason):
    """P311: a `reason` beside a refusal's `code`, for the app to tell two causes of one code apart without reading
    the sentence (`signature_expired` with `clock_ahead`: the phone's clock is ahead, not a late decision)."""
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response['reason'] = reason


def _expired_sentence(resend_seconds, age=None):
    if age is not None and age < 0:  # signed later than the server's now: the phone's clock is ahead
        return _("The phone's clock is ahead. Check the date and time, then do it again.")
    if resend_seconds:
        return _('The fingerprint for this was given too long ago. Do it again.')
    return _('This needs signal: it is accepted only when sent at once. Do it again where there is signal.')


def _age(document, now):
    """Seconds from the signature to now on the server's clock (negative: the phone's clock is ahead); None."""
    from erpnext_drive_integrations.custom_hr import late_save
    moment = rules.signed_moment(document, late_save._zone())
    return None if moment is None else (now - moment).total_seconds()


def recheck_window(action, doctype=None):
    """P311 (fail closed): one signed decision is checked once per request, but a request can reach more guards (a
    bulk call, a document hook that pays). Each later verify, approve or pay must also lie within its own document's
    kind (a payment: only with signal by default), so a late decision never carries a stricter kind along."""
    found = _local(SIGNED_AGE_LOCAL)
    if not found or action not in rules.PHONE_ONLY_ACTIONS:
        return
    age, method = found
    hours = _hours(method, action, doctype)
    if age > rules.window_seconds(hours, setting):
        refuse(_expired_sentence(hours * 3600), 'signature_expired', frappe.ValidationError)


MADE_OFFLINE_LOCAL = 'p217_made_offline'


def made_offline_at():
    """Q8 (owner's answer on #383): when the phone made the decision of this request, as `YYYY-MM-DD HH:MM` in the
    site's time, if the app sent it late (kept without signal or after a lost answer, its fingerprint older than
    `decision_signature_seconds`); else None."""
    moment = _local(MADE_OFFLINE_LOCAL)
    return moment.strftime('%Y-%m-%d %H:%M') if moment else None


NO_RELEASE_LOCAL = 'p217_no_release'
MARK_LOCAL = 'p217_mark'


DECIDES_LOCAL = 'p217_decides'


def decides(doctype, name, field=None, protective=False):
    """The document this request decides, for the late-resend check (`stale_check`), set by the call before its guard.
    Kept apart from the guard's own document, which also routes a computer's request to the phone (P183). `field`: the
    document's field whose value the call's list hands out as `version` (fifth review, 4), else `revision` or
    `modified`. `protective`: a call that only takes access away (an Undo), or a create that overwrites nothing (HR's
    leave request and marked day, custom_hr/hr_writes.py), is never stale, so a late automatic resend of it always goes
    through (fifth review, Q; the signature, its one use and the resend window still apply)."""
    _set_local(DECIDES_LOCAL, (doctype, name, field, protective))


def same_value(sent, current, moment=False):
    """Whether the revision the app sent is the document's current one: a revision number as plain text; a moment
    (`modified`, a time field) in any of the forms Frappe and `rules.stamp` give it (fifth review, 5; sixth, Q2)."""
    if sent in (None, '') or current in (None, ''):
        return False
    if str(sent).strip() == str(current):
        return True
    if not moment:
        return False
    from frappe.utils import get_datetime
    try:
        return get_datetime(str(sent).strip()) == get_datetime(current)
    except (TypeError, ValueError):
        return False


def stale_check(form, doctype=None, name=None):
    """A resend older than `decision_signature_seconds` (third and fourth review): accepted only for a call that names
    the document it decides (`decides`, or the guard's own document) and sends the revision the person decided on
    (`version` or `revision`, or the document's `modified` as the Desk and REST send it), and only while that is still
    the document's current one; a call that names none is refused `decision_too_old`, a changed one
    `stale_decision`. Never over newer server data."""
    field = protective = None
    if not (doctype and name):
        doctype, name, field, protective = _local(DECIDES_LOCAL) or (None, None, None, False)
    if protective:
        return
    if not (doctype and name):
        refuse(_('This was approved some time ago. Open it again and decide again.'), 'decision_too_old',
               frappe.ValidationError)
    doc = form.get('doc')
    if isinstance(doc, str):
        try:
            doc = frappe.parse_json(doc)
        except Exception:  # noqa: BLE001 - not a document: no revision in it
            doc = None
    modified = form.get('modified') or (doc.get('modified') if isinstance(doc, dict) else None)
    version = form.get('version') or form.get('revision')
    fresh = False
    if (version or modified) and frappe.db.exists(doctype, name):
        if field:
            fresh = same_value(version, frappe.db.get_value(doctype, name, field), moment=True)
        elif frappe.get_meta(doctype).has_field('revision'):
            fresh = same_value(version, frappe.db.get_value(doctype, name, 'revision'))
        else:
            fresh = same_value(modified or version, frappe.db.get_value(doctype, name, 'modified'), moment=True)
    if not fresh:
        refuse(_('This was approved some time ago and the record changed since. Open it again and decide again.'),
               'stale_decision', frappe.ValidationError)


def payout_key_is_entry_name():
    """A tripwire, not the protection (fourth review, 4): whether the installed RazorpayX app still keys each payout by
    the Payment Entry's own name (`X-Payout-Idempotency`) on the path that pays, as checked on 11 December 2026
    (docs/upstream-customizations.md, PAYMENT-3): the header is set from `source_docname`, `_make_payout` sets it and
    sends those headers, both payout kinds pay through `_make_payout`, and `source_docname` is the entry's name. Read
    from the vendor's own source; anything else (changed, missing) answers False, and every pay keeps its mark. The
    real protection is the owner's `pay_resend_after_rollback`, no by default."""
    import importlib
    import inspect
    try:
        api = importlib.import_module('razorpayx_integration.razorpayx_integration.apis.payout')
        maker = importlib.import_module('razorpayx_integration.razorpayx_integration.utils.payout')
        header = inspect.getsource(api.RazorpayXPayout._set_idempotency_key_header)
        make = inspect.getsource(api.RazorpayXPayout._make_payout)
        pays = [inspect.getsource(getattr(api, kind).pay) for kind in ('RazorpayXCompositePayout', 'RazorpayXLinkPayout')]
        details = inspect.getsource(maker.PayoutWithPaymentEntry)
    except Exception:  # noqa: BLE001 - not installed or changed: not proven
        return False
    flat = lambda text: ''.join(text.split())  # noqa: E731
    return (flat('self.payout_headers["X-Payout-Idempotency"] = to_hyphenated(self.source_docname)') in flat(header)
            and flat('self._set_idempotency_key_header(json)') in flat(make)
            and flat('headers=self.payout_headers') in flat(make)
            and all(flat('return self._make_payout(payout_details)') in flat(pay) for pay in pays)
            and flat('"source_docname": self.doc.name') in flat(details))


def keep_pay_mark():
    """A pay that may have made an outside payout keeps its signature's mark after a rollback (third review, 3: the
    app does not pay yet and the payment apps are not cleared, PAYMENT-2), unless the owner's
    `pay_resend_after_rollback` is yes and the vendor's payout key is still the entry's name."""
    if setting('pay_resend_after_rollback') != 'yes' or not payout_key_is_entry_name():
        _set_local(NO_RELEASE_LOCAL, True)


def release_mark():
    """The signature of this request counts again: the request was undone (also `request_log.lost`, after a commit emptied `after_rollback`)."""
    release = _local(MARK_LOCAL)
    if release:
        release()


def once_only(signature, user, request_id, window, resend=0, strict=False):
    """A signature counts for one request: a second request with it is refused `signature_used`, unless the first one's
    answer is kept under its request ID (a resend after a lost answer, which `request_log.once` answers). `strict`:
    no such exception (P241)."""
    import hashlib
    from erpnext_drive_integrations.custom_hr import request_log
    key = 'p217:decision:' + hashlib.sha256(str(signature).encode()).hexdigest()
    cache = frappe.cache
    # Kept until the signature can no longer pass the time check anywhere: signed_at lies at most `window` from the
    # server's clock at its first use, so it is valid until at most 2 x window (M5), or the resend time, after that.
    first = cache.set(cache.make_key(key), request_id, ex=2 * int(window) + int(resend or 0) + 60, nx=True)
    if first:
        # S10: a decision refused after its signature passed keeps nothing (the request is rolled back), so its mark is
        # released with it, and the app's automatic resend of the same request passes without a second fingerprint.
        # Frappe's commit empties `after_rollback` (frappe/database/database.py, `commit`), so a decision that was
        # carried out keeps its mark. A pay without an outside payout is released too (MD, 11 December 2026); one
        # with a payout keeps it (`keep_pay_mark`) unless the owner's `pay_resend_after_rollback` is yes and RazorpayX
        # still keys the payout by the entry's name; a Payment Entry made in this very request always keeps it, as a
        # rollback gives its name back (`keep_mark_for`). A pay carried out and committed is answered by request_log.
        _set_local(MARK_LOCAL, lambda: None if _local(NO_RELEASE_LOCAL) else cache.delete_value(key))
        after_rollback = getattr(frappe.db, 'after_rollback', None)
        if after_rollback is not None and hasattr(after_rollback, 'add'):
            after_rollback.add(release_mark)
        return
    if not strict and frappe.db.exists(request_log.LOG, {'request_id': request_id, 'user': user}):
        return
    refuse(_('This fingerprint was already used for another request. Do it again.'), 'signature_used',
           frappe.ValidationError)


# ---------- the document hooks ----------

def _workflow(doctype):
    try:
        from frappe.model.workflow import get_workflow_name
        name = get_workflow_name(doctype)
    except Exception:  # noqa: BLE001 - no workflow machinery: nothing to classify
        return None
    return frappe.get_cached_doc('Workflow', name) if name else None


def _marked(transition):
    from erpnext_drive_integrations.notifications import rules as notice_rules
    return any(str(transition.get(mark) or '').strip().lower() in ('1', 'true', 'yes')
               for mark in (notice_rules.SENDS, notice_rules.WITHDRAWS))


def workflow_action(doc):
    """What a save does to a document's workflow state: `approve` for a move by a decision (also a new document made
    in a later state than the first), `submit` for a move by a transition marked "Sends for approval" or "Withdraws
    the request", None when the state does not move or there is no workflow."""
    workflow = _workflow(doc.doctype)
    field = workflow and workflow.get('workflow_state_field')
    if not field:
        return None
    states = workflow.get('states') or []
    first = states[0].get('state') if states else None
    new = doc.get(field) or ''
    before = doc.get_doc_before_save() if hasattr(doc, 'get_doc_before_save') else None
    if before is None:
        return rules.APPROVE if new and first and new != first and doc.is_new() else None
    old = before.get(field) or ''
    if not old or old == new:
        return None
    between = [t for t in workflow.get('transitions') or [] if t.get('state') == old and t.get('next_state') == new]
    if between and all(_marked(t) for t in between):
        return rules.SUBMIT  # only marked steps lead from one state to the other: a send or a withdrawal
    return rules.APPROVE


def pays(doc):
    """Whether submitting this document pays: a payment document; a Journal Entry of a bank or cash voucher type or
    with any row on a Bank or Cash account (whatever its voucher type); a Purchase Invoice paid at once."""
    if doc.doctype in PAY_DOCTYPES:
        return True
    if doc.doctype == 'Purchase Invoice':
        return bool(doc.get('is_paid'))
    if doc.doctype != 'Journal Entry':
        return False
    if doc.get('voucher_type') in PAYING_JOURNALS:
        return True
    for row in doc.get('accounts') or []:
        account = row.get('account') if hasattr(row, 'get') else None
        if account and frappe.get_cached_value('Account', account, 'account_type') in ('Bank', 'Cash'):
            return True
    return False


# Approvals without a workflow (Frappe HR): the field that records the decision, and its decided values.
DECISION_FIELDS = {'Leave Application': ('status', ('Approved', 'Rejected')),
                   'Expense Claim': ('approval_status', ('Approved', 'Rejected')),
                   'Shift Request': ('status', ('Approved', 'Rejected'))}


def field_decision(doc):
    """`approve` when this save records a decision in a document type's own approval field (a leave application,
    an expense claim, a shift request), also one saved already decided."""
    found = DECISION_FIELDS.get(doc.doctype)
    if not found:
        return None
    field, decided = found
    value = doc.get(field)
    if value not in decided:
        return None
    before = doc.get_doc_before_save() if hasattr(doc, 'get_doc_before_save') else None
    return rules.APPROVE if before is None or before.get(field) != value else None


def on_save(doc, method=None):
    """validate, before_update_after_submit, before_cancel: a workflow state moved by this save."""
    if not applies():
        return
    action = workflow_action(doc) or field_decision(doc)
    if action:
        if action == rules.APPROVE and request_device() in rules.SECOND_DEVICES:
            from erpnext_drive_integrations.notifications import approvals
            approvals.refuse_unsigned(doc)
        guard(action, doc.doctype, doc.name, pay_amount(doc) if pays(doc) else None)


def pay_amount(doc):
    """The amount a payment document pays, in the company's currency, for the Apple limit (AP1); None when it is not
    one number (a payroll, a payment order): such a payment needs the key phone."""
    field = {'Payment Entry': 'base_paid_amount', 'Journal Entry': 'total_debit', 'Purchase Invoice': 'base_paid_amount',
             'Salary Slip': 'base_net_pay'}.get(doc.doctype)
    value = doc.get(field) if field else None
    if value is None and doc.doctype == 'Salary Slip':
        value = doc.get('net_pay')
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


NEW_ENTRIES_LOCAL = 'p217_new_entries'


def note_new_entry(doc, method=None):
    """Payment Entry, after_insert: remembered for this request, so a submit later in the same request (insert, then
    submit) counts as a new entry (`keep_mark_for`; third review, 5)."""
    entries = _local(NEW_ENTRIES_LOCAL) or set()
    entries.add(doc.name)
    _set_local(NEW_ENTRIES_LOCAL, entries)


def keep_mark_for(doc):
    """Whether a pay must keep its signature's one-use mark after a rollback (MD, 11 December 2026): a Payment Entry
    made in this very request and paid online (RazorpayX pays it on submit, keyed by the entry's name). A rollback
    gives the name back to the naming series, so the app's resend could pay under a new name, and so a second time; it
    keeps the mark, and the resend is refused `signature_used` (the person does it again and sees the first payout). An
    entry saved before keeps its name, so the provider answers a resend with the first payout."""
    new = (getattr(doc, 'flags', None) or {}).get('in_insert') or doc.get('name') in (_local(NEW_ENTRIES_LOCAL) or ())
    return bool(doc.doctype == 'Payment Entry' and new and doc.get('make_bank_online_payment'))


def on_submit(doc, method=None):
    """before_submit: a payment document pays; any other document is submitted; and its workflow move, if any."""
    if not applies():
        return
    if keep_mark_for(doc):
        _set_local(NO_RELEASE_LOCAL, True)
    elif doc.doctype == 'Payment Entry' and doc.get('make_bank_online_payment'):
        keep_pay_mark()  # an outside payout on this submit
    amount = pay_amount(doc) if pays(doc) else None
    action = workflow_action(doc)
    if action:
        guard(action, doc.doctype, doc.name, amount)
    guard(rules.PAY if pays(doc) else rules.SUBMIT, doc.doctype, doc.name, amount)


def on_queue(doc, method=None):
    """Submission Queue, before_insert: the background submit of a document is checked in the request that queues
    it, as its own submit would be."""
    if not applies():
        return
    doctype = doc.get('ref_doctype')
    if doctype in PAY_DOCTYPES or doctype == 'Journal Entry':
        guard(rules.PAY, doctype, doc.get('ref_docname'))
    elif _workflow(doctype):
        guard(rules.APPROVE, doctype, doc.get('ref_docname'))
    else:
        guard(rules.SUBMIT, doctype, doc.get('ref_docname'))


def on_auto_repeat(doc, method=None):
    """Auto Repeat, validate: one that submits each new payment document pays every time without anyone's phone, so
    it is set up only from the key phone (the person who sets it up stands behind every payment it makes)."""
    if applies() and doc.get('submit_on_creation') and (
            doc.get('reference_doctype') in PAY_DOCTYPES or doc.get('reference_doctype') == 'Journal Entry'):
        guard(rules.PAY, doc.doctype, doc.name)


def on_data_import(doc, method=None):
    """Data Import, validate: importing payment documents (which a "Document Status" column may submit) is a pay."""
    if applies() and (doc.get('reference_doctype') in PAY_DOCTYPES or doc.get('reference_doctype') == 'Journal Entry'):
        guard(rules.PAY, doc.doctype, doc.name)


def pay_method(doctype, method):
    return str(method or '') in PAY_METHODS.get(doctype, ())


def check_queueing(doctype, method=None, data=None):
    """A call that may hand its work to a background job, checked in the request: a paying document method, or a
    submit of a payment document, is a pay; any other submit a submit; data that sets the workflow's state field (a
    bulk update) a decision."""
    if not applies() or not doctype:
        return
    method = str(method or '')
    if pay_method(doctype, method) or (method == 'submit' and (doctype in PAY_DOCTYPES or doctype in (
            'Journal Entry', 'Purchase Invoice'))):
        guard(rules.PAY, doctype)
    elif method == 'submit':
        guard(rules.SUBMIT, doctype)
    workflow = _workflow(doctype)
    field = workflow and workflow.get('workflow_state_field')
    if field and isinstance(data, dict) and field in data:
        guard(rules.APPROVE, doctype)
    found = DECISION_FIELDS.get(doctype)
    if found and isinstance(data, dict) and data.get(found[0]) in found[1]:
        guard(rules.APPROVE, doctype)


def check_import(doc):
    """Data Import, in the request that starts it (the import runs in a job): payment documents are a pay; an update
    of existing records of a type under a workflow (a state column) or with an approval field is a decision; "Submit
    after import" a submit."""
    if not applies():
        return
    doctype = doc.get('reference_doctype')
    on_data_import(doc)
    if doc.get('import_type') == 'Update Existing Records' and (_workflow(doctype) or doctype in DECISION_FIELDS):
        guard(rules.APPROVE, doc.doctype, doc.name)
    if doc.get('submit_after_import'):
        guard(rules.SUBMIT, doc.doctype, doc.name)


PAY_APP_CALLS = {
    # The payment apps' own calls that pay: a bulk pay-and-submit (20 or more go to a job) and a RazorpayX payout on a
    # submitted Payment Entry (no document hook runs).
    'payment_integration_utils.payment_integration_utils.server_overrides.doctype.payment_entry.bulk_pay_and_submit':
        'pay_bulk_pay_and_submit',
    'razorpayx_integration.razorpayx_integration.server_overrides.doctype.payment_entry.make_payout_with_razorpayx':
        'pay_make_payout_with_razorpayx',
}


PAY_APP_PATHS = {name: path for path, name in PAY_APP_CALLS.items()}


def _pay_app_call(name, kwargs):
    """Under its request ID (third review, 4): a pay carried out whose answer was lost gets its first answer on the
    app's resend, never `signature_used`. An outside payout: its mark is kept after a rollback (`keep_pay_mark`)."""
    from erpnext_drive_integrations.custom_hr import request_log
    request_id = kwargs.pop('request_id', None)

    def pay():
        if kwargs.get('docname'):
            decides('Payment Entry', kwargs['docname'])
        guard(rules.PAY, 'Payment Entry')
        keep_pay_mark()
        return frappe.call(frappe.get_attr(PAY_APP_PATHS[name]), **kwargs)
    return request_log.once(name, request_id, pay, content=kwargs)


@_whitelist()
def pay_bulk_pay_and_submit(**kwargs):
    """payment_integration_utils' bulk pay and submit, on the key phone only (P172)."""
    return _pay_app_call('pay_bulk_pay_and_submit', kwargs)


@_whitelist()
def pay_make_payout_with_razorpayx(**kwargs):
    """razorpayx_integration's payout of a submitted Payment Entry, on the key phone only (P172)."""
    return _pay_app_call('pay_make_payout_with_razorpayx', kwargs)


# When P118's entry points are switched off (cloud_features.notifications), these stand in for the routes that queue
# work (presence_hooks.py): each checks, then calls Frappe's own with the same arguments.
@_whitelist(methods=['POST', 'PUT'])
def bulk_submit_cancel_or_update(doctype, docnames, action='submit', data=None, task_id=None):
    values = frappe.parse_json(data) if isinstance(data, str) and data else (data or {})
    check_queueing(doctype, 'submit' if str(action or '').lower() == 'submit' else None, values)
    from frappe.desk.doctype.bulk_update import bulk_update
    return bulk_update.submit_cancel_or_update_docs(doctype, docnames, action, data, task_id)


@_whitelist(allow_guest=True)
def run_doc_method(method, docs=None, dt=None, dn=None, arg=None, args=None):
    doc = frappe.parse_json(docs) if isinstance(docs, str) and docs.strip().startswith('{') else docs
    check_queueing(doc.get('doctype') if isinstance(doc, dict) else dt, method)
    from frappe import handler
    return handler.run_doc_method(method, docs=docs, dt=dt, dn=dn, arg=arg, args=args)


@_whitelist(methods=['POST', 'PUT'])
def savedocs(doc, action):
    parsed = frappe.parse_json(doc) if isinstance(doc, str) else doc
    if action in ('Submit', 'Update') and isinstance(parsed, dict):
        check_queueing(parsed.get('doctype'), 'submit')
    from frappe.desk.form import save
    return save.savedocs(doc, action)


@_whitelist(methods=['POST'])
def data_import_start(data_import):
    check_import(frappe.get_doc('Data Import', data_import))
    from frappe.core.doctype.data_import import data_import as module
    return module.form_start_import(data_import)


@_whitelist(methods=['POST'])
def bulk_workflow_approval(docnames, doctype, action):
    """Frappe's bulk workflow approval, which queues more than 19 documents for a background job: checked here, in
    the request, as an approve."""
    guard(rules.APPROVE, doctype)
    from frappe.model import workflow
    return workflow.bulk_workflow_approval(docnames, doctype, action)


# ---------- suspension and incidents ----------

def _suspended_key(user):
    return 'p172:suspended:' + str(user)


def _ended_key(user):
    return 'p198:suspended-ended:' + str(user)


def suspended(user):
    """The person's key is suspended (an incident HR confirmed: Suspended, not yet Lifted). Cached for a few minutes;
    a decision forgets it."""
    try:
        found = frappe.cache.get_value(_suspended_key(user))
    except Exception:  # noqa: BLE001
        found = None
    if found in ('1', '0', 1, 0):
        return str(found) == '1'
    value = bool(frappe.db.exists(INCIDENT, {'user': user, 'state': SUSPENDED}))
    try:
        frappe.cache.set_value(_suspended_key(user), '1' if value else '0', expires_in_sec=SUSPENDED_CACHE_SECONDS)
    except Exception:  # noqa: BLE001
        pass
    return value


def held_by_incident(user, but=None):
    """Whether an incident of this person, other than `but`, is Suspended: from the table, never from the cache (`suspended`), and with a lock, so a
    decision that HR is taking at this moment (`decide_incident` holds the row) is waited for."""
    rows = frappe.db.sql(f'SELECT name, state FROM `tab{INCIDENT}` WHERE user=%s FOR UPDATE', (user,))
    return any(state == SUSPENDED and name != but for name, state in rows)


def held_by_mark(user):
    """Whether an administrator's mark on this person's key has not ended: from the table and with a lock, as `held_by_incident`. A block that is
    being written now is waited for; one that begins now waits until this transaction ends, because it writes its mark before its key step."""
    return bool(frappe.db.sql(f'SELECT name FROM `tab{MARK}` WHERE user=%s AND ended_at IS NULL FOR UPDATE', (user,)))


def forget_suspended(user):
    try:
        frappe.cache.delete_value(_suspended_key(user))
        frappe.cache.delete_value(_ended_key(user))
    except Exception:  # noqa: BLE001
        pass


def documents_of_the_day(user, day):
    """The documents the person changed that day (Frappe's versions), for the review: at most 200."""
    rows = frappe.get_all('Version', filters={'owner': user, 'creation': ['between', [str(day), str(day)]]},
                          fields=['ref_doctype', 'docname'], order_by='creation asc', limit=1000)
    seen, out = set(), []
    for row in rows:
        key = (row.get('ref_doctype'), row.get('docname'))
        if key not in seen:
            seen.add(key)
            out.append({'doctype': key[0], 'name': key[1]})
        if len(out) == 200:
            break
    return out


def site_of(user, employee):
    from erpnext_drive_integrations.custom_hr.access import self_sites
    sites = self_sites(user)
    if sites:
        return sites[0]
    return frappe.db.get_value('Field Worker Assignment', {'employee': employee}, 'site')


def told(site):
    """Who is told: the project managers of the person's site, the HR Head and the site's HR Exec."""
    from erpnext_drive_integrations.custom_hr import teams
    from erpnext_drive_integrations.custom_hr.access import HR_EXEC
    people = set(teams.hr_heads())
    if site:
        people |= set(teams.site_project_managers(site))
        people |= set(frappe.get_all('Field Site Member', filters={'parent': site, 'parenttype': 'Field Site',
                                                                    'team_role': HR_EXEC, 'enabled': 1}, pluck='user'))
    return sorted(people - {'Administrator', 'Guest'})


JOB = 'erpnext_drive_integrations.custom_hr.presence.'


def _enqueue(method, **kwargs):
    """A background job queued now, whatever this request does: a refused request is rolled back, and a call the
    request log keeps (P157) never commits inside it (as face_phone's refused phones)."""
    frappe.enqueue(JOB + method, queue='short', enqueue_after_commit=False, **kwargs)


def end_all_sessions(user):
    """Every ERP session of the person ends. At once, in the sign-in registry (every browser revoked: the next request
    of each is signed out, and the phone app's tokens bound to them stop working) and the send-only token (BG-1b);
    then a job revokes the tokens and Frappe's own sessions."""
    from erpnext_drive_integrations.custom_hr import send_token
    from erpnext_drive_integrations.portal import sso
    try:
        sso.end_sessions(user)
    except Exception:  # noqa: BLE001 - no registry on this site: the job still ends Frappe's sessions
        frappe.log_error(title='Sessions not ended in the sign-in registry')
    send_token.end(user, send_token.SESSIONS_ENDED)  # BG-1b: the phone's send-only token ends with them
    _enqueue('end_sessions_job', user=user)


def end_what_they_opened(user):
    """And at the sign-in service, by a job: every session of the person there, with Drive, mail and chat (P198)."""
    from erpnext_drive_integrations.portal import phone_signout
    phone_signout.safely(phone_signout.end_everything_later, user)


def _first_refusal(user):
    """Once for each suspension (`forget_suspended`), and at most once a day: the check runs on every request of the person."""
    try:
        if frappe.cache.get_value(_ended_key(user)):
            return False
        frappe.cache.set_value(_ended_key(user), '1', expires_in_sec=86400)
        return True
    except Exception:  # noqa: BLE001 - no cache: HR's decision asked for it already
        return False


def end_sessions_job(user, devices=None):
    """Background job: revoke the person's phone-app tokens (all, or those on `devices`) and, for all, Frappe's own
    sessions."""
    from erpnext_drive_integrations.portal import mobile
    mobile.end_tokens(user, devices)
    if devices is None:
        from frappe.sessions import clear_sessions
        clear_sessions(user, keep_current=False, force=True)
    frappe.db.commit()


def open_incident(user, employee, day, why, action, doctype=None, name=None):
    """A person away today acted (owner, D2 of 2 December 2026): every session of the person ends now (in the
    registry, at once; at the sign-in service with what they opened, by a job), and a job writes the incident (the day's work listed on it), asks the sign-in service to end
    the second devices' sessions, and tells the project manager and HR (Inbox, phone). The key is suspended only when
    HR confirms (`decide_incident`). Nothing of the refused request is kept; the job is queued whatever it does."""
    line = f'{frappe.utils.now_datetime():%H:%M:%S} {action} {doctype or ""} {name or ""} on {request_device() or "no device"}'
    end_all_sessions(user)
    end_what_they_opened(user)
    _enqueue('record_incident_job', user=user, employee=employee, day=str(day), why=why, line=line)


def record_incident_job(user, employee, day, why, line):
    """Background job: one incident per person and day; a later action that day is added to it."""
    from erpnext_drive_integrations.custom_hr import signin_service
    existing = frappe.db.get_value(INCIDENT, {'user': user, 'day': day}, 'name')
    if existing:
        doc = frappe.get_doc(INCIDENT, existing)
        doc.actions = ((doc.actions or '') + '\n' + line).strip()[-5000:]
    else:
        doc = frappe.get_doc(dict(doctype=INCIDENT, user=user, employee=employee, site=site_of(user, employee),
                                  day=day, why=why, state=OPEN, actions=line))
    doc.documents = json.dumps(documents_of_the_day(user, day))
    try:
        signin_service.end_second_device_sessions(user, f'away-today {why} {day}')
        result = 'end_second_device_sessions: done'
    except signin_service.Unavailable as error:
        result = f'end_second_device_sessions: failed ({error})'
    doc.signin_result = ((doc.signin_result or '') + '\n' + result).strip()[-2000:]
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True) if doc.is_new() else doc.save(ignore_permissions=True)
    if not existing:
        tell(doc, failed='failed' in result)
    frappe.db.commit()
    return doc.name


def tell(doc, failed=False):
    try:
        from erpnext_drive_integrations.notifications import rules as notice_rules
        from erpnext_drive_integrations.notifications import service as notices
        notices.notify(told(doc.site), notice_rules.DECIDE, INCIDENT, doc.name, reason='presence', state=doc.state,
                       site=doc.site)
    except Exception:  # noqa: BLE001 - the notification service may be switched off; the admin alert still goes
        frappe.log_error(title='A presence incident could not be sent to the Inbox')
    from erpnext_drive_integrations.custom_hr import app_settings
    app_settings.alert('presence-incident-' + doc.name, 'Someone away today acted in the system',
                       'An incident waits for HR: confirm it (the key is suspended) or clear it.' + (
                           ' The sign-in service could not end the second devices\' sessions.' if failed else ''),
                       severity='critical' if failed else 'warning')


def may_decide_incident(doc, user):
    """HR: the HR Head, or the HR Exec of the person's site; and whoever `may_decide_incidents` lets see people. Never the person themselves."""
    from erpnext_drive_integrations.custom_hr import teams
    from erpnext_drive_integrations.custom_hr.access import is_manager
    if user == doc.user:
        return False
    return may_decide_incidents(user) or bool(not is_manager(user) and doc.site and teams.is_hr_exec(doc.site, user))


def may_decide_incidents(user):
    """The incidents of every site: the HR Head, and the owner while an administrator. No other administrator reads or decides one (owner,
    27 December 2026: "admin takes care of technical aspects. he doesn't have any business to look at personal records")."""
    from erpnext_drive_integrations.custom_hr import access
    return bool(access.sees_people(user) or access.is_hr_head(user))


# decision: (the states it may be taken from, the state it leads to)
DECISIONS = {'Suspend': ((OPEN,), SUSPENDED), 'Clear': ((OPEN,), CLEARED), 'Lift': ((SUSPENDED,), LIFTED)}


def decide_incident(name, decision, reason, version=None):
    """HR's decision on an incident, with a reason (owner, D2): Suspend (HR confirms: the key is
    suspended at the sign-in service now) or Clear (the activity was legitimate, for example work from home that was
    not asked for; the rest of the day passes); a suspension is later Lifted (the key is restored). Taken on the key
    phone, after the day's check-in."""
    user = frappe.session.user
    if decision not in DECISIONS:
        refuse(_('Choose Suspend, Clear or Lift.'), 'decision_invalid', frappe.ValidationError)
    reason = str(reason or '').strip()
    if rules.reason_problem(reason):
        refuse(_('Give the reason in 5 to 1,000 characters.'), 'reason_needed', frappe.ValidationError)
    if not name or not frappe.db.exists(INCIDENT, name):
        refuse(_('There is no such incident.'), 'not_found', frappe.DoesNotExistError)
    doc = frappe.get_doc(INCIDENT, name, for_update=True)
    if not may_decide_incident(doc, user):
        refuse(_('Only HR decides this.'), 'not_allowed')
    if version not in (None, '') and str(version) != str(doc.modified):
        refuse(_('This incident changed after you opened it. Refresh before deciding.'), 'changed',
               frappe.TimestampMismatchError)
    sources, target = DECISIONS[decision]
    if doc.state not in sources:
        refuse(_('This incident is already decided.'), 'decided', frappe.ValidationError)
    guard(rules.APPROVE, INCIDENT, name)
    from erpnext_drive_integrations.custom_hr import administrators, ownership, request_log, signin_service
    if decision == 'Suspend' and ownership.is_owner_account(doc.user):
        ownership.refuse('owner_only')      # P398: nobody suspends the owner
    if decision == 'Lift' and administrators.paused(doc.user):
        ownership.refuse('admin_paused')    # P398: only the owner lifts an administrator's pause
    result, still, marked = None, False, False
    try:
        if decision == 'Suspend':
            signin_service.suspend_key(doc.user, f'{doc.why} on {doc.day}: {INCIDENT} {doc.name}: {reason}')
            result = 'suspend_key: done'
        elif decision == 'Lift':
            try:
                still, marked = held_by_incident(doc.user, but=doc.name), held_by_mark(doc.user)   # both under the locks of this decision
            except request_log._busy():
                request_log.in_progress()   # someone else decided at this moment: nothing is sent, and the app sends this again
        if marked:
            result = "lift_suspension: not sent, an administrator's block stays"
        elif still:
            result = 'lift_suspension: not sent, another incident is Suspended'   # the lift of the last one opens the key
        elif decision == 'Lift':
            signin_service.lift_suspension(doc.user, f'{INCIDENT} {doc.name}: {reason}')
            result = 'lift_suspension: done'
    except signin_service.Unavailable as error:
        refuse(_('The sign-in service could not do it: {0}. Nothing was changed.').format(error),
               'signin_service_error', frappe.ValidationError)
    doc.state, doc.decided_by, doc.decided_at, doc.decision_reason = (
        target, user, frappe.utils.now_datetime(), reason)
    doc.suspended = int(target == SUSPENDED)
    if result:
        doc.signin_result = ((doc.signin_result or '') + '\n' + result).strip()[-2000:]
    doc.flags.field_service = True
    doc.save(ignore_permissions=True)
    forget_suspended(doc.user)
    after_commit = getattr(frappe.db, 'after_commit', None)
    if after_commit is not None and hasattr(after_commit, 'add'):
        after_commit.add(lambda: forget_suspended(doc.user))  # a request in between cached the old answer
    if target == SUSPENDED:
        end_all_sessions(doc.user)
        end_what_they_opened(doc.user)
    try:
        from erpnext_drive_integrations.notifications import service as notices
        notices.resolve(INCIDENT, doc.name, doc.state)
    except Exception:  # noqa: BLE001
        pass
    out = {'name': doc.name, 'state': doc.state, 'version': str(doc.modified)}
    if still:
        out['key_still_suspended'] = True      # another incident holds the key: lifted here, locked until that one is lifted
    if marked:
        out['key_kept_by_admin'] = True        # an administrator's block stands: the incident is closed, the key stays as it is
    return out


def incidents(state=None):
    """The incidents this person may decide (HR; an administrator gets an empty list), newest first, each with the person's name
    (`employee_name`) and the site's label (`site_label`)."""
    user = frappe.session.user
    filters = {'state': state} if state in (OPEN, SUSPENDED, CLEARED, LIFTED) else {}
    rows = frappe.get_all(INCIDENT, filters=filters, fields=[
        'name', 'user', 'employee', 'site', 'day', 'why', 'state', 'suspended', 'actions', 'decided_by', 'decided_at',
        'decision_reason', 'modified'], order_by='creation desc', limit=200)
    out, names, labels = [], {}, {}
    for row in rows:
        if may_decide_incident(frappe._dict(row), user):
            row['version'] = str(row.pop('modified'))
            # N19: the person's name and the site's label, so HR can check by eye whom a Suspend is for.
            employee, site = row.get('employee'), row.get('site')
            if employee and employee not in names:
                names[employee] = frappe.db.get_value('Employee', employee, 'employee_name') or None
            if site and site not in labels:
                labels[site] = frappe.db.get_value('Field Site', site, 'site_name') or None
            row['employee_name'] = names.get(employee) or (
                frappe.db.get_value('User', row.get('user'), 'full_name') if not employee else None)
            row['site_label'] = labels.get(site)
            out.append(row)
    return out


# ---------- every request: suspension and second devices ----------

def _method():
    from erpnext_drive_integrations.portal import mobile
    return mobile.method_path(_local('request').path) if in_request() else None


def check_request():
    """`auth_hooks`: after Frappe has signed the caller in (cookie, token or key). A suspended person is signed out
    and refused; a second device's session ends after its idle time and its hard cap, and (with the network rule on)
    when it is not on the phone's network."""
    if not applies():
        return
    user = frappe.session.user
    if suspended(user):
        end_all_sessions(user)
        if _first_refusal(user):
            end_what_they_opened(user)
        refuse(_('Your sign-in key is suspended. HR will contact you.'), 'key_suspended',
               frappe.AuthenticationError)
    device = request_device()
    if rules.is_second_device(device):
        second_device(user, device)
    elif device == rules.PHONE:
        note_phone(user)  # the network rule compares second devices with the address the phone's requests come from
        note_opened()
    from erpnext_drive_integrations.notifications import entry_points
    request = _local('request')
    for doctype, doc_method in entry_points._rest_methods(request.method, request.path):
        check_queueing(doctype, doc_method)


def _session():
    """This request's second-device session: ('cookie', registry row) or ('token', native binding)."""
    from erpnext_drive_integrations.portal import mobile, sso
    binding = mobile.token_binding_now()
    if binding is not None:
        return 'token', binding
    return 'cookie', sso.current_record()


def end_this_session(kind, row):
    """This second device's session ends at once: its browser in the registry is revoked (for a tablet's app token,
    the browser sign-in it came from), so this and every later request of it is refused; a job revokes its tokens. Answers the
    sign-in service's names of what ended."""
    from erpnext_drive_integrations.portal import phone_signout, sso
    if row is not None:
        with sso.registry() as db:
            db.execute('UPDATE browsers SET revoked=1 WHERE id=?', (row['browser'],))
    _enqueue('end_sessions_job', user=frappe.session.user, devices=list(rules.SECOND_DEVICES))
    return phone_signout.safely(phone_signout.names_of, frappe.session.user, [row['browser']]) or set() if row is not None else set()


def end_second_devices(user, why, names=()):
    """End the person's second-device sessions: here and at the sign-in service (`why`: its reason, for example
    `network-mismatch` or `idle`), with what they opened there (Drive, mail, chat). `names`: sessions ended here a moment ago."""
    from erpnext_drive_integrations.custom_hr import signin_service
    from erpnext_drive_integrations.portal import phone_signout, sso
    names = set(names) | (phone_signout.safely(phone_signout.names_of, user, None, rules.SECOND_DEVICES) or set())
    ended = sso.end_sessions(user, rules.SECOND_DEVICES)
    _enqueue('end_sessions_job', user=user, devices=list(rules.SECOND_DEVICES))
    reached = phone_signout.safely(phone_signout.end_now, user, names)     # first: afterwards chat could not be told
    try:
        if reached is None:
            raise signin_service.Unavailable('not reached')     # not a second wait in this request; `retry` asks again
        signin_service.end_second_device_sessions(user, why)
    except signin_service.Unavailable:
        frappe.log_error(title=f'Second-device sessions not ended at the sign-in service ({why})')
    return ended


def second_device(user, device):
    from erpnext_drive_integrations.portal import mobile, sso
    kind, row = _session()
    if row is None:
        return
    now = int(time.time())
    keys = row.keys()
    # The hard cap counts from the sign-in itself (the ID token's `auth_time`, kept on the session), else from the
    # session's start; the idle time from its last use.
    created = mobile.signed_in_at(row) if kind == 'token' else int(
        row['auth_time'] if 'auth_time' in keys and row['auth_time'] else row['created'])
    last_seen = row['last_seen'] if 'last_seen' in keys else None
    problem = rules.session_problem(created, last_seen, now, setting('second_device_idle_minutes'),
                                    setting('second_device_max_hours'))
    if problem:
        names = end_this_session(kind, row)
        # So a silent sign-in at the sign-in service cannot bring the session back without the phone (its CONTRACT 8.4).
        end_second_devices(user, 'idle' if problem == rules.SESSION_IDLE else 'expired', names)
        refuse(_('This device was signed out after a time without use, or after its longest sign-in. Sign in again '
                 'with your phone.'), problem, frappe.AuthenticationError)
    address = str(_local('request_ip') or '')
    if _method() not in IDLE_IGNORED:
        (mobile.touch(row) if kind == 'token' else sso.touch(row, address))
    if setting('same_network_rule') == 'yes':
        beat = phone_beat(user)
        if not (beat and rules.heartbeat_fresh(beat['at'], now, setting('same_network_check_minutes'))
                and rules.same_network(beat['address'], address)):
            end_second_devices(user, 'network-mismatch')
            refuse(_('This device works only while your phone is on the same network (a phone hotspot counts). '
                     'Sign in again when they are together.'), 'network_mismatch', frappe.AuthenticationError)


# ---------- the phone's heartbeat (the network rule) ----------

def phone_beat(user):
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        return db.execute('SELECT * FROM phone_beats WHERE site=? AND user=?', (frappe.local.site, user)).fetchone()


def _key_of(user):
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        return signin_service.phone_public_key(user)
    except signin_service.Unavailable:
        refuse(_('The phone\'s key cannot be checked right now. Try again in a moment.'), 'key_check_unavailable',
               frappe.ValidationError)


def verified(kind, user, signed, signature):
    """The document the key phone signed, after its signature is checked against the person's enrolled phone key."""
    return _verified_by(kind, user, signed, signature)[0]


def _verified_by(kind, user, signed, signature):
    """(the document, the key that verified it). The document is read first: one that is none needs no key."""
    try:
        raw, document = rules.signed_document(signed)
        key = _key_of(user)
        ok = rules.verify_signature(key, kind, raw, signature)
    except rules.RuleError as error:
        refuse(str(error), error.code, frappe.ValidationError)
    if not ok:
        refuse(_('The phone\'s key did not sign this. Sign in again on your phone.'), 'signature_invalid',
               frappe.ValidationError)
    return document, key


def heartbeat_authentic():
    """Whether this heartbeat comes from the person's key phone. The adapter for the heartbeat's authentication (the
    sign-in service's CONTRACT.md 8.5): the phone key cannot sign every 15 minutes (a fingerprint at every use), so
    today it is the key phone's own sign-in (a session whose `unformat_device` is `phone`). The owner chooses the
    stronger binding (DPoP on the phone's token, or a second app key without the biometric); it goes here."""
    return request_device() == rules.PHONE


BEAT_EVERY = 60  # seconds: the phone's address is written at most once a minute


def note_opened():
    """P311 (owner and MD, 20 December 2026): a request of the key phone's normal app sign-in (the app opened with the
    fingerprint) keeps the time on that sign-in (`last_seen`, at most once a minute), for the send-only token's
    `send_key_idle_days`. Never under the send-only token, never a browser session."""
    from erpnext_drive_integrations.custom_hr import send_token
    from erpnext_drive_integrations.portal import mobile
    binding = mobile.token_binding_now()
    if binding is not None and not send_token.in_use():
        mobile.touch(binding)


def note_phone(user, network=None, force=False):
    """The address the ERP's own proxy sees for a request of the key phone (never one the phone reports), kept as its
    last heartbeat: every phone request counts, and the app's explicit heartbeat (with its own network fingerprint)."""
    from erpnext_drive_integrations.portal import sso
    address = str(_local('request_ip') or '')
    if not address:
        return None
    now = int(time.time())
    beat = phone_beat(user)
    if beat and not force and beat['address'] == address and now - int(beat['at']) < BEAT_EVERY:
        return address
    with sso.registry() as db:
        db.execute('INSERT OR REPLACE INTO phone_beats(site,user,address,network,at) VALUES(?,?,?,?,?)',
                   (frappe.local.site, user, address, network or (beat['network'] if beat else '') or '', now))
    return address


def heartbeat(network=None):
    """The key phone says it is here (owner, network rule): the server keeps the address it sees for this request and
    compares each of the person's second devices with it at once; one on another network is signed out."""
    user = frappe.session.user
    if not heartbeat_authentic():
        refuse(_('Only your phone sends this.'), rules.PHONE_ONLY)
    if network not in (None, ''):
        try:
            network = rules.network_text(network)
        except rules.RuleError as error:
            refuse(str(error), error.code, frappe.ValidationError)
    address = note_phone(user, network, force=True)
    ended = 0
    rule_on = setting('same_network_rule') == 'yes'
    if rule_on and address:
        from erpnext_drive_integrations.portal import sso
        away = [row for row in sso.second_sessions(user, rules.SECOND_DEVICES)
                if row['last_address'] and not rules.same_network(address, row['last_address'])]
        if away:
            ended = end_second_devices(user, 'network-mismatch')
    return {'rule_on': rule_on, 'check_minutes': setting('same_network_check_minutes'), 'ended': ended}


# ---------- the check-in from the key phone ----------

def _cue_key(cue_id):
    return 'p172:cue:' + str(cue_id)


def issue_cue():
    """One random cue for the person's next check-in, from the key phone; valid for `check_in_cue_seconds`."""
    user = frappe.session.user
    if request_device() != rules.PHONE:
        refuse(_('Check in with the phone that holds your key.'), rules.PHONE_ONLY)
    window = int(setting('check_in_cue_seconds'))
    cue_id, cue = rules.new_cue()
    frappe.cache.set_value(_cue_key(cue_id), {'user': user, 'cue': cue, 'at': int(time.time())},
                           expires_in_sec=window + 60)
    return {'cue_id': cue_id, 'cue': cue, 'expires_in_s': window}


def cue_issued_at(cue_id):
    """OUT-2: when the server gave this person's cue (epoch seconds), read without using it up; None when there is
    no such cue of theirs. `check_in_proof` still takes it once and checks it."""
    if not isinstance(cue_id, str) or not 16 <= len(cue_id) <= 64:
        return None
    issued = frappe.cache.get_value(_cue_key(cue_id))
    if not isinstance(issued, dict) or issued.get('user') != frappe.session.user:
        return None
    try:
        return int(issued.get('at'))
    except (TypeError, ValueError):
        return None


def take_cue(cue_id):
    """The cue as the server gave it, once: a second use finds nothing. Any failure without a code (the database undid
    the call, or it broke) gives it back for the rest of its own time (`request_log.give_back`), so the app's resend of
    the same check-in is not refused."""
    if not isinstance(cue_id, str) or not 16 <= len(cue_id) <= 64:
        return None
    key = _cue_key(cue_id)
    issued = frappe.cache.get_value(key)
    if not issued:
        return None
    used = frappe.cache.set(frappe.cache.make_key(key + ':used'), 1, ex=600, nx=True) if hasattr(
        frappe.cache, 'make_key') else True
    frappe.cache.delete_value(key)
    if not used:
        return None
    ends = int(issued.get('at') or 0) + int(setting('check_in_cue_seconds')) + 60  # as `issue_cue` keeps it

    def restore():
        left = ends - int(time.time())
        if left > 0:
            frappe.cache.set_value(key, issued, expires_in_sec=left)
            frappe.cache.delete_value(key + ':used')
    from erpnext_drive_integrations.custom_hr import request_log
    request_log.give_back(restore)
    return issued


def check_in_proof(data, photo_bytes, document=None):
    """A check-in from the key phone, signed by its key, with the cue: the fields it leaves on the entry. Online, the
    server's cue (given by `issue_cue`, once, in time, done); offline (no signal at the photo), the app's own cue and
    its result, signed, recorded for the approver, and the entry always goes to an approver. `document`: a late save's
    document, already verified (P217, BG-S11: a correction kept to send later), which stands in for the check-in's own
    signature; what was sent is still compared with it."""
    if not applies():
        return {}  # not a person's own request (an install, a patch, the Administrator, who has no employee record)
    user = frappe.session.user
    if request_device() != rules.PHONE:
        refuse(_('Check in with the phone that holds your key.'), rules.PHONE_ONLY)
    if document is None:
        document = verified(rules.CHECK_IN, user, data.get('signed'), data.get('signature'))
    sent = {key: data.get(key) for key in rules.CHECK_IN_SIGNED}
    sent.update(user=user, photo_sha256=rules.photo_digest(photo_bytes) if photo_bytes else None)
    wrong = rules.check_in_mismatch(document, sent)
    if wrong:
        refuse(_('What was sent differs from what the phone signed ({0}). Take the check-in again.').format(wrong),
               'signature_mismatch', frappe.ValidationError)
    offline = bool(data.get('offline'))
    if offline:
        if setting('check_in_offline_allowed') != 'yes':
            refuse(_('A check-in without signal is not taken here. Check in when the phone is online.'),
                   'offline_check_in_off', frappe.ValidationError)
        try:
            cue, result = rules.offline_cue(data.get('cue'), data.get('cue_result'))
        except rules.RuleError as error:
            refuse(str(error), error.code, frappe.ValidationError)
        return dict(key_signed=1, check_in_device=rules.PHONE, cue_offline=1, cue=cue, cue_result=result,
                    cue_id=None)
    issued = take_cue(data.get('cue_id'))
    problem = rules.cue_problem(issued, user, data.get('cue'), data.get('cue_result'), int(time.time()),
                                int(setting('check_in_cue_seconds')))
    if problem:
        refuse(_(problem[0]), problem[1], frappe.ValidationError)
    return dict(key_signed=1, check_in_device=rules.PHONE, cue_offline=0, cue=data.get('cue'),
                cue_result=data.get('cue_result'), cue_id=data.get('cue_id'))


# ---------- promoters ----------

def exemption_changed(doc, method=None):
    """Every change to a promoter's exemption is logged (Frappe's versions: who, whom, when) and shown on the admin's
    dashboard (the alert inbox)."""
    from erpnext_drive_integrations.custom_hr import app_settings
    state = 'deleted' if method == 'on_trash' else ('on' if doc.get('exempt') else 'off')
    if method != 'on_trash':
        doc.add_comment('Info', f'Exemption {state} for {doc.user} by {frappe.session.user}')
    app_settings.alert('promoter-exemption-' + str(doc.name), 'A promoter\'s check-in exemption changed',
                       f'An exemption was turned {state}. Review the list of promoters (owner, every quarter).')


def check_exemption(doc, method=None):
    """Promoter Exemption, validate: a reason is given; only the admin keeps the list."""
    from erpnext_drive_integrations.custom_hr.access import is_manager
    if not is_manager(frappe.session.user):
        frappe.throw(_('Only the admin keeps the list of promoters.'), frappe.PermissionError)
    if doc.get('user') == frappe.session.user and frappe.session.user != 'Administrator':
        frappe.throw(_('Nobody exempts themselves: another admin does it.'), frappe.PermissionError)
    if len(str(doc.get('reason') or '').strip()) < 5:
        frappe.throw(_('Give the reason (at least 5 characters).'))

