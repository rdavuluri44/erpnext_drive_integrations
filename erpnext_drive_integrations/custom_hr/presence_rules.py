"""Device and presence security (P172, owner's decision of 2 December 2026): the rules, without Frappe.

The rule texts are in `docs/sop/second-devices.md`, `docs/sop/app-key-enrolment-and-rekey.md`,
`docs/sop/promoters-check-in-exemption.md` and the decision log ("Device and presence security ... (P172)").
`presence.py` applies them on a site.

* **Which device a session is** comes from the sign-in service's claim `unformat_device` in the ERP's ID token, kept
  on the ERP's session when it is made (`portal/sso.py`, `portal/mobile.py`): `phone` (the key phone), `tablet` (a
  tablet with its own key, allowed by the admin), `qr` (a laptop, desktop or thin client signed in by the phone's QR
  code) or `apple` (the Apple exception group). Anything else, or no claim (a password session, an API key, a session
  made before this rule), is no device: it is never the phone.
* **Fixed rule:** verify, approve and pay only on a `phone` session; submit on any signed-in device
  (`phone_only_refused`). Not a setting.
* **No check-in, no work:** after the grace window from the person's shift start, a person with no check-in that
  day cannot submit, verify, approve or pay (`grace_over`).
* **Absent or on leave:** a person whose day is absent or on leave (without approved work from home) who acts that
  day (`absence`).
* **Second devices:** signed out after the idle time and after the hard cap in any case (`session_problem`); with the
  network rule on, a second device works only while its address is the phone's (`same_network`, `heartbeat_fresh`).
* **The cue at check-in** (`new_cue`, `cue_problem`) and **the key's signature** over what the phone sends
  (`signed_document`, `verify_signature`).
"""
import base64
import datetime
import hashlib
import ipaddress
import json
import secrets

# ---------- devices ----------

PHONE, TABLET, QR, APPLE = 'phone', 'tablet', 'qr', 'apple'
DEVICES = (PHONE, TABLET, QR, APPLE)
SECOND_DEVICES = (TABLET, QR)   # one second-device slot; idle time and hard cap; the network rule
CLAIM = 'unformat_device'

SUBMIT, VERIFY, APPROVE, PAY = 'submit', 'verify', 'approve', 'pay'
ACTIONS = (SUBMIT, VERIFY, APPROVE, PAY)
PHONE_ONLY_ACTIONS = (VERIFY, APPROVE, PAY)

PHONE_ONLY = 'phone_only'
PHONE_ONLY_TEXT = {VERIFY: 'Verify this on your phone.', APPROVE: 'Approve this on your phone.',
                   PAY: 'Make this payment on your phone.'}
# Payment documents: submitting one pays (owner: "pay only on the phone"). Also the types never amended from the phone
# for now: payments are amended on the Desk only (owner, 16 December 2026; notifications.rules.AMEND_NOT_YET).
PAY_DOCTYPES = ('Payment Entry', 'Payment Order', 'Payroll Entry', 'Salary Slip')


class RuleError(ValueError):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def device_of(value):
    """The device a claim names, or None for anything that is not one of the four (a wrong or missing claim is no
    device, never the phone)."""
    return value if isinstance(value, str) and value in DEVICES else None


def phone_only_refused(action, device):
    """Whether this action is refused on this device: verify, approve and pay need the key phone."""
    if action not in ACTIONS:
        raise ValueError(f'Unknown action {action!r}')
    return action in PHONE_ONLY_ACTIONS and device != PHONE


REASON_MIN, REASON_MAX = 5, 1000


def reason_problem(reason):
    """Whether a decision's reason is unusable: fewer than 5 characters a person can see (letters, digits, marks,
    punctuation, symbols), or more than 1,000 in all. Spaces and invisible characters do not count towards the 5,
    so five zero-width spaces are no reason; they stay in the text as typed (some scripts need the joiners)."""
    import unicodedata
    text = str(reason or '').strip()
    seen = sum(1 for ch in text if unicodedata.category(ch)[0] in ('L', 'N', 'M', 'P', 'S'))
    return seen < REASON_MIN or len(text) > REASON_MAX


def is_second_device(device):
    return device in SECOND_DEVICES


def amount_text(amount):
    """An amount as the owner writes it (Indian grouping, rupees): 25000 -> "₹25,000"."""
    whole = int(round(float(amount or 0)))
    digits, sign = str(abs(whole)), '-' if whole < 0 else ''
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ','.join(groups + [tail])
    return f'{sign}₹{digits}'


# ---------- no check-in, no work ----------

def grace_over(shift_start, now, grace_minutes):
    """Whether the grace window after the shift start has passed. Before it, a person may still act without a
    check-in."""
    if shift_start is None or now is None:
        return False
    return now > shift_start + datetime.timedelta(minutes=int(grace_minutes))


def _as_time(value):
    if value is None:
        return None
    if isinstance(value, datetime.timedelta):  # how MariaDB answers a Time field
        seconds = int(value.total_seconds()) % 86400
        return datetime.time(seconds // 3600, (seconds % 3600) // 60, seconds % 60)
    if isinstance(value, str):
        return datetime.time(*[int(p) for p in value.split(':')[:3]])
    return value


def crosses_midnight(start_time, end_time):
    """A shift that ends the next day (a night shift): its end is before its start."""
    start, end = _as_time(start_time), _as_time(end_time)
    return bool(start and end and end < start)


def day_start(day, start_time, fallback_hour):
    """The moment the person's day starts: their shift's start time on that day, or the fallback hour when they have
    no shift (`presence_day_start_hour`)."""
    if start_time is None:
        return datetime.datetime.combine(day, datetime.time(int(fallback_hour), 0))
    if isinstance(start_time, datetime.timedelta):  # how MariaDB answers a Time field
        seconds = int(start_time.total_seconds()) % 86400
        start_time = datetime.time(seconds // 3600, (seconds % 3600) // 60, seconds % 60)
    if isinstance(start_time, str):
        parts = [int(p) for p in start_time.split(':')[:3]]
        start_time = datetime.time(*parts)
    return datetime.datetime.combine(day, start_time)


# ---------- absent or on leave ----------

ABSENT, ON_LEAVE = 'absent', 'on_leave'


def absence(attendance_statuses=(), on_leave=False, team_marked_absent=False, work_from_home=False):
    """Why the person counts as away today, or None: an HR attendance of the day marked Absent or On Leave, an
    approved leave covering the day, or a team mark of Absent. Approved work from home (P174) makes only the leave not
    count: an HR attendance or a team mark of Absent that day still counts."""
    statuses = {str(s) for s in attendance_statuses or ()}
    if (on_leave or 'On Leave' in statuses) and not work_from_home:
        return ON_LEAVE
    if 'Absent' in statuses or team_marked_absent:
        return ABSENT
    return None


# ---------- second devices ----------

SESSION_IDLE, SESSION_EXPIRED = 'session_idle', 'session_expired'


def session_problem(created, last_seen, now, idle_minutes, cap_hours):
    """Why a second device's session ends now (epoch seconds), or None: past the hard cap from its sign-in, or idle
    longer than the idle time since its last use."""
    if created is not None and now - int(created) > int(cap_hours) * 3600:
        return SESSION_EXPIRED
    if last_seen is not None and now - int(last_seen) > int(idle_minutes) * 60:
        return SESSION_IDLE
    return None


def address(value):
    try:
        return ipaddress.ip_address(str(value or '').strip())
    except ValueError:
        return None


def same_network(phone_address, device_address):
    """Whether a second device's request address is on the phone's network, as the server sees both: the same IPv4
    address (one Wi-Fi or one phone hotspot behind one public address), or the same IPv6 /64 (a hotspot or a Wi-Fi
    gives every device its own address in one /64). An address that cannot be read is never the same."""
    a, b = address(phone_address), address(device_address)
    if a is None or b is None:
        return False
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    if isinstance(b, ipaddress.IPv6Address) and b.ipv4_mapped:
        b = b.ipv4_mapped
    if a.version != b.version:
        return False
    if a.version == 4:
        return a == b
    return ipaddress.ip_network(f'{a}/64', strict=False) == ipaddress.ip_network(f'{b}/64', strict=False)


def heartbeat_fresh(at, now, check_minutes):
    """Whether the phone's last heartbeat still counts: the phone sends one every `check_minutes`; one missed beat is
    allowed, so it counts for twice that time."""
    return at is not None and now - int(at) <= 2 * int(check_minutes) * 60


NETWORK_MAX = 200


def network_text(value):
    """What the phone says about its network (an opaque fingerprint the app makes), checked: 1 to 200 printable
    characters."""
    text = str(value or '').strip()
    if not text or len(text) > NETWORK_MAX or not text.isprintable():
        raise RuleError('The phone did not say which network it is on. Update the app.', 'network_needed')
    return text


# ---------- the cue at check-in ----------

CUES = ('blink', 'turn_left', 'turn_right')
CUE_RESULTS = ('passed', 'failed')


def new_cue(choose=secrets.choice, token=secrets.token_urlsafe):
    """One random cue and its identifier."""
    return token(18), choose(CUES)


def cue_problem(issued, user, cue, result, now, window_seconds):
    """Why a check-in's cue is refused, as (sentence, code), or None. `issued`: what the server kept when it gave the
    cue ({user, cue, at}), None when it has none (unknown or already used). The app reports the cue it showed and
    whether the person did it."""
    if not issued:
        return 'This check-in step has expired or was already used. Start the check-in again.', 'cue_invalid'
    if issued.get('user') != user:
        return 'This check-in step was given to someone else. Start the check-in again.', 'cue_invalid'
    if now - int(issued.get('at') or 0) > int(window_seconds):
        return 'This check-in step took too long. Start the check-in again.', 'cue_expired'
    if cue != issued.get('cue'):
        return 'The check-in step does not match the one given. Start the check-in again.', 'cue_invalid'
    if result != 'passed':
        return 'The check-in step was not done. Try again, facing the camera.', 'cue_failed'
    return None


def offline_cue(cue, result):
    """An offline check-in's own cue (chosen by the app, without signal): one of the cues and its result; it is
    recorded for the approver, never trusted as the server's."""
    if cue not in CUES or result not in CUE_RESULTS:
        raise RuleError('An offline check-in needs the app\'s own check-in step and its result. Update the app.',
                        'cue_needed')
    return cue, result


# ---------- the key's signature ----------

CHECK_IN, HEARTBEAT = 'check-in', 'heartbeat'
SIGNED_MAX = 8192


def b64(text):
    """base64url (with or without padding) to bytes; RuleError when it is not."""
    if not isinstance(text, str) or not text or len(text) > 4 * SIGNED_MAX:
        raise RuleError('The key\'s signature is missing. Update the app.', 'signature_needed')
    try:
        return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))
    except (ValueError, TypeError):
        raise RuleError('The key\'s signature could not be read. Update the app.', 'signature_invalid')


def message(kind, document_bytes):
    """What the key signs: a fixed prefix naming the kind (so a heartbeat can never pass as a check-in), a newline,
    then the exact bytes of the signed document."""
    return f'unformat-{kind}-v1\n'.encode() + document_bytes


def signed_document(signed):
    """The document the phone signed (base64url of UTF-8 JSON), read: (bytes, dict)."""
    raw = b64(signed)
    if len(raw) > SIGNED_MAX:
        raise RuleError('The signed document is too long.', 'signature_invalid')
    try:
        data = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise RuleError('The signed document could not be read. Update the app.', 'signature_invalid')
    if not isinstance(data, dict):
        raise RuleError('The signed document could not be read. Update the app.', 'signature_invalid')
    return raw, data


def _public_key(jwk):
    """An EC P-256 public key: the sign-in service's SubjectPublicKeyInfo ({spki: DER, standard base64}; its
    CONTRACT.md 8.3), or a JWK ({kty EC, crv P-256, x, y}, base64url)."""
    from cryptography.hazmat.primitives.asymmetric import ec
    if isinstance(jwk, dict) and jwk.get('spki'):
        from cryptography.hazmat.primitives.serialization import load_der_public_key
        try:
            key = load_der_public_key(base64.b64decode(jwk['spki'], validate=True))
        except (ValueError, TypeError):
            raise RuleError("The phone's key could not be read.", 'key_unknown')
        if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != 'secp256r1':
            raise RuleError("The phone's key is not an EC P-256 key.", 'key_unknown')
        return key
    if not isinstance(jwk, dict) or jwk.get('kty') != 'EC' or jwk.get('crv') != 'P-256':
        raise RuleError('The phone\'s key is not an EC P-256 key.', 'key_unknown')
    try:
        x, y = b64(jwk.get('x')), b64(jwk.get('y'))
    except RuleError:
        raise RuleError('The phone\'s key could not be read.', 'key_unknown')
    if len(x) != 32 or len(y) != 32:
        raise RuleError('The phone\'s key could not be read.', 'key_unknown')
    try:
        return ec.EllipticCurvePublicNumbers(int.from_bytes(x, 'big'), int.from_bytes(y, 'big'),
                                             ec.SECP256R1()).public_key()
    except ValueError:
        raise RuleError('The phone\'s key is not on the curve.', 'key_unknown')


def verify_signature(jwk, kind, document_bytes, signature):
    """True when `signature` (base64url; ECDSA with SHA-256, DER as Android gives it, or the 64-byte r||s form) is
    the key's over `message(kind, document_bytes)`."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    key = _public_key(jwk)
    raw = b64(signature)
    if len(raw) == 64:
        raw = utils.encode_dss_signature(int.from_bytes(raw[:32], 'big'), int.from_bytes(raw[32:], 'big'))
    try:
        key.verify(raw, message(kind, document_bytes), ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError):
        return False
    return True


# What a signed check-in must say, and the same value outside it: the place, the time, the photo and the cue.
CHECK_IN_SIGNED = ('user', 'site', 'request_id', 'latitude', 'longitude', 'accuracy_m', 'no_location', 'offline',
                   'device_captured_at', 'photo_sha256', 'cue_id', 'cue', 'cue_result')


def photo_digest(photo_bytes):
    return hashlib.sha256(photo_bytes or b'').hexdigest()


def _same(a, b):
    if a in (None, '', False, 0) and b in (None, '', False, 0):
        return True
    if isinstance(a, (int, float)) and not isinstance(a, bool) or isinstance(b, (int, float)) and not isinstance(b, bool):
        try:
            return float(a) == float(b)
        except (TypeError, ValueError):
            return False
    return str(a) == str(b)


def check_in_mismatch(signed, sent):
    """The first field whose signed value differs from the one sent beside it, or None. A field the payload does not
    carry is compared as empty, so the signature covers its absence too."""
    for key in CHECK_IN_SIGNED:
        if not _same(signed.get(key), sent.get(key)):
            return key
    return None


# A late save sent with the send-only token (BG-S6; owner, 6 December 2026): each call has its own kind, so the key's
# signature over one (or over a check-in, `unformat-check-in-v1`) can never pass as another.
LATE_KINDS = {
    'self_correct': 'late-self-correct',
    'self_check_out': 'late-self-check-out',
    'team_tasks.add': 'late-task-add',
    'team_tasks.act': 'late-task-act',
}
# The field that says when the entry was saved on the phone: a late save's `made_at`; an offline check-out's
# `device_captured_at` (the phone's clock at the check-out, as the check-out itself reads it).
LATE_TIME = {'self_check_out': 'device_captured_at'}


def late_time_field(call):
    return LATE_TIME.get(call, 'made_at')


def late_save_mismatch(signed, sent):
    """The first field (sorted) whose signed value differs from the one sent, or None. Every field of either side is
    compared, and a field one side lacks is compared as empty: the signature covers the whole write, also what it
    leaves out."""
    for key in sorted(set(signed) | set(sent)):
        if not _same(signed.get(key), sent.get(key)):
            return key
    return None


# ---------- a decision signed by the phone key (P217, S10; MDD-2) ----------
# Every verify, approve and pay from the key phone's app carries the header `X-Signed-Decision: <signed>.<signature>`:
# the phone key's signature over `unformat-decision-v1\n` and a base64url JSON document that names the person, the
# call, the request ID and the SHA-256 of the exact request body, with the time it was signed. One kind of its own, so
# neither a check-in's signature nor a late save's can pass as a decision.

DECISION = 'decision'
DECISION_HEADER = 'X-Signed-Decision'
DECISION_SIGNED = ('user', 'method', 'request_id', 'body_sha256')


def body_digest(body):
    """SHA-256 of the exact request body as the server received it (bytes), in hexadecimal."""
    return hashlib.sha256(body or b'').hexdigest()


def signed_moment(document, zone=None):
    """When the phone signed the decision, on the server's clock: `signed_at + clock_offset_s` (as `decision_problem`
    reads it); None when it cannot be read."""
    from erpnext_drive_integrations.custom_hr import late_save
    from erpnext_drive_integrations.custom_hr.domain import RuleError as TimeError
    try:
        return late_save.parse(document.get('signed_at'), zone) + datetime.timedelta(
            seconds=late_save.offset(document.get('clock_offset_s'), 1))
    except TimeError:
        return None


def decision_problem(document, sent, now, window_seconds, zone=None, resend_seconds=0):
    """Why a signed decision is refused, as (code, field), or None. `document`: what the phone signed; `sent`: the
    same four values as this request has them (DECISION_SIGNED); `now`: the server's clock. The time it was signed,
    corrected by the phone's measured clock difference (`signed_at + clock_offset_s`, as a late save), must lie within
    `window_seconds` of now, before or after; or, for the app's resend of the same request after a lost answer or no
    signal (MD, 11 December 2026), up to `resend_seconds` before now (`decision_resend_hours`). The request ID is
    signed, so the longer time never covers another request."""
    for key in DECISION_SIGNED:
        value = document.get(key)
        if not isinstance(value, str) or not value or value != sent.get(key):
            return 'signature_mismatch', key
    corrected = signed_moment(document, zone)
    if corrected is None:
        return 'signature_invalid', 'signed_at'
    age = (now - corrected).total_seconds()
    if age < -int(window_seconds) or age > max(int(window_seconds), int(resend_seconds or 0)):
        return 'signature_expired', 'signed_at'
    return None


# ---------- how late a signed decision may still arrive, by kind (P311; owner and MD, 20 December 2026) ----------
# The app resends a signed decision by itself after a lost answer or no signal (MD, 11 December 2026). How long after
# the fingerprint that may still be depends on what is decided: an owner-only setting per kind (Phone App Settings,
# `decision_resend_hours_<kind>`), within bounds fixed in code (app_settings.DECISION_WINDOWS: at most 24 hours, 4
# for payments; owner, 21 December 2026). 0 means "only with signal": the decision must arrive within
# `decision_signature_seconds`, never as a late resend. A call that is none of these kinds (OTHER) keeps
# `decision_resend_hours`. Every pay (PAY) is a payment, whatever the call. A document of no kind, or none named, takes
# the fewest hours of any kind (UNKNOWN: fail closed).
DECISION_KINDS = ('attendance', 'team_marks', 'leave', 'tasks', 'machinery_hours', 'petty_cash', 'purchases',
                  'expenses', 'store_issues', 'payments')
PAYMENTS = 'payments'
OTHER = 'other'
UNKNOWN = 'unknown'
# A call that must always arrive with signal, with no setting at all (0 hours, fixed in code): linking a staff
# record to its account decides who the person is for HR's requests (P311 after #391).
SIGNAL_ONLY = 'signal_only'
BY_DOCUMENT = 'by_document'  # a call that decides any document: the kind of that document (DOCUMENT_KINDS)


def window_setting(kind):
    """The setting that holds a kind's hours (not for UNKNOWN or SIGNAL_ONLY: `window_hours`)."""
    return 'decision_resend_hours' if kind == OTHER else 'decision_resend_hours_' + kind


def window_hours(kind, read):
    """The hours a decision of `kind` may arrive late; `read(key)` gives a setting's value. UNKNOWN: the fewest of any
    kind (payments' 0 by default: only with signal); SIGNAL_ONLY: always 0."""
    if kind == SIGNAL_ONLY:
        return 0
    if kind == UNKNOWN:
        return min(int(read(window_setting(k))) for k in DECISION_KINDS)
    return int(read(window_setting(kind)))


# The one-use mark lasts this long: the highest any window may be set to, decision_resend_hours (1-72) for a call of
# no kind (every kind of app_settings.DECISION_WINDOWS is at most 24).
MOST_HOURS = 72


def decision_hours(method, action, doctype, read):
    """The hours a signed decision may arrive late: its kind's (`decision_kind`); when the document it decides is of a
    known kind too, the fewer of the two, so a call of a fixed kind never carries a stricter document along."""
    hours = window_hours(decision_kind(method, action, doctype), read)
    if doctype in DOCUMENT_KINDS:
        hours = min(hours, window_hours(DOCUMENT_KINDS[doctype], read))
    return hours


def window_seconds(hours, read):
    """How old (seconds after the fingerprint, on the server's clock) a decision with `hours` may be when it arrives:
    its hours, never less than the seconds a fresh signature counts."""
    return max(int(read('decision_signature_seconds')), int(hours) * 3600)


# Every call that takes a signed decision (a whitelisted function of ours that reaches a verify, approve or pay guard),
# without the app's package prefix. tests/test_decision_windows.py finds them all in the code and fails when one is
# missing here or one here no longer signs. A path not here (Frappe's own routes, a REST document route) is
# BY_DOCUMENT.
METHOD_KINDS = {
    # attendance: a person's own days, HR's marks and corrections, the exceptions
    'custom_hr.api.review': 'attendance',
    'custom_hr.api.review_many': 'attendance',
    'custom_hr.api.hr_confirm': 'attendance',
    'custom_hr.api.attendance_exception_review': 'attendance',
    'custom_hr.api.attendance_exception_record_day': 'attendance',
    'custom_hr.api.attendance_day_cancel': 'attendance',
    'custom_hr.api.attendance_closing_enter': 'attendance',
    'custom_hr.api.hr_attendance_mark': 'attendance',
    'custom_hr.api.hr_attendance_correct': 'attendance',
    # team marks: a supervisor's marks of their team, verified; the face queue of those marks
    'custom_hr.api.verify': 'team_marks',
    'custom_hr.api.face_queue_resolve': 'team_marks',
    'custom_hr.api.face_queue_reject': 'team_marks',
    # HR's requests for another person (#391: Compensatory Leave Request, Attendance Request, Shift Assignment):
    # attendance, and the fewer hours of the document's own kind when it has one (leave for a Compensatory Leave
    # Request)
    'custom_hr.api.hr_request_make': 'attendance',
    'custom_hr.api.hr_request_decide': 'attendance',
    'custom_hr.api.hr_request_cancel': 'attendance',
    # leave
    'custom_hr.api.hr_leave_apply': 'leave',
    'custom_hr.api.hr_leave_cancel': 'leave',
    'custom_hr.api.hr_leave_allocate': 'leave',
    'custom_hr.api.hr_leave_allocation_decide': 'leave',
    # payments: the payment apps' paying calls
    'custom_hr.presence.pay_bulk_pay_and_submit': PAYMENTS,
    'custom_hr.presence.pay_make_payout_with_razorpayx': PAYMENTS,
    # any document: the kind of the document decided
    'notifications.api.approval_decide': BY_DOCUMENT,
    'notifications.api.approval_amend': BY_DOCUMENT,
    'custom_hr.presence.bulk_workflow_approval': BY_DOCUMENT,
    'custom_hr.presence.bulk_submit_cancel_or_update': BY_DOCUMENT,
    'custom_hr.presence.run_doc_method': BY_DOCUMENT,
    'custom_hr.presence.savedocs': BY_DOCUMENT,
    'custom_hr.presence.data_import_start': BY_DOCUMENT,
    'notifications.entry_points.bulk_submit_cancel_or_update': BY_DOCUMENT,
    'notifications.entry_points.data_import_start': BY_DOCUMENT,
    'notifications.entry_points.form_savedocs': BY_DOCUMENT,
    'notifications.entry_points.run_doc_method': BY_DOCUMENT,
    # other (decision_resend_hours): people, keys, devices, sites, settings, pay privacy, vendors, the private network
    'custom_hr.api.admin_role_set': OTHER,
    'custom_hr.api.admin_setting_set': OTHER,
    'custom_hr.api.admin_user_enable': OTHER,
    'custom_hr.api.create_shifts': OTHER,
    'custom_hr.api.save_site': OTHER,
    'custom_hr.api.face_registration_decide': OTHER,
    'custom_hr.api.hr_employee_contact_save': OTHER,
    # P398: ownership and administrators only with signal: a late one could undo what was decided since.
    'custom_hr.owner_api.owner_name': SIGNAL_ONLY,
    'custom_hr.owner_api.owner_name_withdraw': SIGNAL_ONLY,
    'custom_hr.owner_api.owner_confirm': SIGNAL_ONLY,
    'custom_hr.owner_api.owner_pass_on': SIGNAL_ONLY,
    'custom_hr.owner_api.owner_password_set': SIGNAL_ONLY,
    'custom_hr.owner_api.owner_mail_set': SIGNAL_ONLY,
    'custom_hr.owner_api.owner_mail_confirm': SIGNAL_ONLY,
    'custom_hr.owner_api.owner_face_accept': SIGNAL_ONLY,
    'custom_hr.owner_api.administrator_add': SIGNAL_ONLY,
    'custom_hr.owner_api.administrator_remove': SIGNAL_ONLY,
    'custom_hr.owner_api.administrator_leave': SIGNAL_ONLY,
    'custom_hr.owner_api.administrator_pause': SIGNAL_ONLY,
    'custom_hr.installed.installed_give': SIGNAL_ONLY,
    'custom_hr.installed.installed_take': SIGNAL_ONLY,
    'custom_hr.installed.installed_confirm': SIGNAL_ONLY,
    'custom_hr.content_guard.content_change_decide': SIGNAL_ONLY,
    'custom_hr.mailbox_access.mailbox_open': SIGNAL_ONLY,
    'custom_hr.mailbox_access.mailbox_close': SIGNAL_ONLY,
    'custom_hr.mailbox_access.mailbox_share': SIGNAL_ONLY,
    'custom_hr.mailbox_access.mailbox_change_decide': SIGNAL_ONLY,
    # Who may look into a department or project (27 December 2026)
    'team_tasks.areas.area_let_in': SIGNAL_ONLY,
    'team_tasks.areas.area_take_back': SIGNAL_ONLY,
    'team_tasks.areas.area_answer': SIGNAL_ONLY,
    'team_tasks.areas.area_room': SIGNAL_ONLY,
    'custom_hr.mailbox_left.mailbox_extend': SIGNAL_ONLY,
    'custom_hr.mailbox_left.mailbox_successor': SIGNAL_ONLY,
    'custom_hr.mailbox_message.mailbox_message_hold': SIGNAL_ONLY,
    'custom_hr.mailbox_message.mailbox_message_decide': SIGNAL_ONLY,
    'custom_hr.owner_api.administrator_lift': SIGNAL_ONLY,
    'custom_hr.owner_api.owner_recovery_vote': SIGNAL_ONLY,
    'custom_hr.owner_api.owner_recovery_stop': SIGNAL_ONLY,
    'custom_hr.owner_api.owner_new_phone_accept': SIGNAL_ONLY,
    # Personal data (27 December 2026): what the owner opens counts now, never later.
    'custom_hr.personal_api.owner_data_decide': SIGNAL_ONLY,
    'custom_hr.personal_api.owner_window_open': SIGNAL_ONLY,
    'custom_hr.personal_api.message_hold': SIGNAL_ONLY,
    'custom_hr.personal_api.message_decide': SIGNAL_ONLY,
    'custom_hr.personal_api.owner_role_set': SIGNAL_ONLY,
    'custom_hr.full_rights_api.owner_full_rights_decide': SIGNAL_ONLY,   # as the line above
    # Outside readers (P414): a new link and letting an account go count now, never later.
    'outside_access.api.invite_again': SIGNAL_ONLY,
    'outside_access.api.release': SIGNAL_ONLY,
    'custom_hr.api.hr_employee_relink': SIGNAL_ONLY,  # who a staff record belongs to: only with signal, no setting
    'custom_hr.api.person_block': OTHER,
    'custom_hr.api.person_unblock': SIGNAL_ONLY,   # it lets somebody in: only with signal, no setting (P411)
    'custom_hr.api.pn_join': OTHER,
    'custom_hr.api.presence_incident_decide': OTHER,
    'custom_hr.api.tablet_allow': OTHER,
    'custom_hr.api.team_request_decide': OTHER,
    'custom_hr.face_api.face_phone_lift': OTHER,
    'custom_hr.face_api.face_unblock': OTHER,
    # P311 (MD's standing rule, stricter only): bank details decide where money goes, so they are payments. Every
    # employee document review too (the owner's agent, 21 December 2026, #459, within the owner's words "bank details
    # counted as payments"): its types are not a fixed list on our side, so a bank proof (a cancelled cheque, a
    # passbook) cannot be told from the others without a name match.
    'custom_hr.pay_privacy.review_document': PAYMENTS,
    'custom_hr.pay_privacy.review_request': PAYMENTS,
    'custom_hr.site_boundary_service.close': OTHER,
    'custom_hr.site_zones.decide_zone': OTHER,
    'custom_hr.site_zones.propose_circle': OTHER,
    'custom_hr.site_zones.propose_drawn': OTHER,  # P298: a zone drawn on the map, as propose_circle
    'custom_hr.site_zones.retire_zone': OTHER,
    'custom_hr.site_zones.zone_settings': OTHER,
    'onboarding.amendment.approve': PAYMENTS,  # a vendor's bank details (P311)
    'onboarding.vendor.approve': PAYMENTS,
    'onboarding.vendor.reject': OTHER,
    'phone_app.api.number_check_in_person': OTHER,
    'phone_app.api.number_check_receiver_add': OTHER,
    'phone_app.api.number_check_receiver_remove': OTHER,
    'phone_app.mobile_signup.approve': OTHER,
    'phone_app.mobile_signup.confirm_identity': OTHER,
    'phone_app.mobile_signup.confirm_rekey': OTHER,
    'phone_app.mobile_signup.refuse': OTHER,
    'phone_app.mobile_signup.rekey_undo': OTHER,
    'private_network.api.approve': OTHER,
    'private_network.api.expire': OTHER,
    'private_network.api.one_time_key': OTHER,
    'private_network.api.remove': OTHER,
    'private_network.waiting.approve': OTHER,
    'private_network.waiting.refuse': OTHER,
}
# The kind of a document a BY_DOCUMENT call decides; a type not here is UNKNOWN (the strictest). Every paying type is a payment, and so
# is a Journal Entry (a bank or cash entry pays when it is submitted).
DOCUMENT_KINDS = {
    **{doctype: 'attendance' for doctype in ('Attendance', 'Attendance Request', 'Employee Checkin', 'Shift Request',
                                             'Field Attendance Entry', 'Field Attendance Exception',
                                             'Field Missing Attendance')},
    'Field Face Capture': 'team_marks',
    **{doctype: 'leave' for doctype in ('Leave Application', 'Leave Allocation', 'Compensatory Leave Request')},
    **{doctype: 'tasks' for doctype in ('Team Task', 'Task')},
    **{doctype: 'petty_cash' for doctype in ('Employee Advance',)},
    **{doctype: 'purchases' for doctype in ('Purchase Order', 'Purchase Invoice', 'Purchase Receipt', 'Material Request',
                                            'Supplier Quotation', 'Request for Quotation')},
    'Expense Claim': 'expenses',
    'Stock Entry': 'store_issues',
    **{doctype: PAYMENTS for doctype in PAY_DOCTYPES + ('Payment Request', 'Journal Entry')},
}
PACKAGE = 'erpnext_drive_integrations.'
# Document types whose approval may pay at once (presence.pays: a Purchase Invoice paid at once); the page cannot tell
# before, so the phone says "Needs signal" and keeps it no longer than the fewest hours. The server rechecks the pay.
MAY_PAY_DOCTYPES = ('Purchase Invoice',)


def decision_kind(method, action=None, doctype=None):
    """The kind a signed decision is, for its late-resend window: PAY is always a payment; a call of METHOD_KINDS its
    kind; a call that decides any document (BY_DOCUMENT, or a path not in the table) the kind of that document; else
    UNKNOWN (the strictest window)."""
    if action == PAY:
        return PAYMENTS
    method = str(method or '')
    short = method[len(PACKAGE):] if method.startswith(PACKAGE) else method
    kind = METHOD_KINDS.get(short, BY_DOCUMENT)
    return DOCUMENT_KINDS.get(doctype, UNKNOWN) if kind == BY_DOCUMENT else kind


def decision_windows(values):
    """bootstrap's `decision_windows`: the hours of every kind (from the settings `values`), the kind of every call and
    document type, and the seconds a fresh signature counts (`signal_seconds`), so the app can say "Needs signal"
    before the fingerprint and keep a decision no longer than its kind allows. A call or document type the phone finds
    in neither table takes the fewest hours (UNKNOWN). The server decides again at arrival."""
    kinds = {kind: int(values[window_setting(kind)]) for kind in DECISION_KINDS + (OTHER,)}
    kinds[SIGNAL_ONLY] = 0
    return {'hours': kinds, 'signal_seconds': int(values['decision_signature_seconds']), 'pay_kind': PAYMENTS,
            'methods': {PACKAGE + m: k for m, k in sorted(METHOD_KINDS.items())},
            'documents': dict(sorted(DOCUMENT_KINDS.items())), 'other': OTHER, 'by_document': BY_DOCUMENT,
            'unknown': UNKNOWN, 'may_pay': list(MAY_PAY_DOCTYPES)}
