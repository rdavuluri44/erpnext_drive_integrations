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
# until the owner decides (notifications.rules.AMEND_NOT_YET).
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
    from erpnext_drive_integrations.custom_hr import late_save
    from erpnext_drive_integrations.custom_hr.domain import RuleError as TimeError
    try:
        signed_at = late_save.parse(document.get('signed_at'), zone)
        offset = late_save.offset(document.get('clock_offset_s'), 1)
    except TimeError:
        return 'signature_invalid', 'signed_at'
    corrected = signed_at + datetime.timedelta(seconds=offset)
    age = (now - corrected).total_seconds()
    if age < -int(window_seconds) or age > max(int(window_seconds), int(resend_seconds or 0)):
        return 'signature_expired', 'signed_at'
    return None
