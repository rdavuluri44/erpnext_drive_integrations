"""Phone sign-up (P82; owner, 26 November and 2 December 2026): the rules, without Frappe.

A person asks for access from the phone app ("Request access"): their work mail address, mobile number, name, a face
photo and the app's install ID. Their project manager confirms the identity in person against an identity document,
then an admin (System Manager) approves, and the approval makes a single-use, expiring invitation of the sign-in
service for the ERP Mobile enrolment flow. The app fetches the invitation link once, for its own install ID only, and
creates its key in the phone's secure hardware. The old key is removed when the new one enrols.

A **re-key** (P172, owner, 2 December 2026; replaces "both approvals again" for a person who had a key): a fingerprint
was added (which destroys the key), a new phone, or a lost key. Online only and decided by the server: the server
issues a random cue (turn the head left or right) with a nonce, checks the live face and a strict match against the
person's **registered** face (never the self-update templates) at a line stricter than the crowd search, and checks
on its own reading of the photos that the head turned as asked. Then the person's project manager confirms it in the
app (their line manager or the HR Head when the project manager is not available; never the person), and only then
is the invitation made, with a re-key mark. Nothing of it is ever decided on the phone.

This file holds what can be decided without a site: the settings with their defaults and ranges, the checks of what
the app sends, the sign-up ID (`signup_id`) and the check code, who may decide what, and how the sign-in service's
key list is read. `signup.py` applies them on a site; `mobile_signup.py` holds the calls.
"""
import base64
import hashlib
import hmac
import re
import secrets
import urllib.parse
import uuid

DOCTYPE = 'Phone Sign-up Request'
SETTINGS_DOCTYPE = 'Phone Sign-up Settings'
ENROLMENT_FLOW = 'erp-mobile-enrollment'  # the sign-in service's flow the invitation opens (fixed with the other half)
# The App Link the app gets (#225 L9): an https address on the ERP host, which serves the app's assetlinks.json, so
# Android opens it in ERP Mobile. The invitation's token is in the fragment, which a browser never sends to a server.
INVITE_PATH = '/erp-mobile-invite'

# ---------- the states ----------
PENDING = 'Pending identity'
CONFIRMED = 'Identity confirmed'
FACE_NEEDED = 'Face check'           # a re-key waiting for the person's live face check (P172)
FACE_MATCHED = 'Face matched'        # a re-key waiting for the project manager's confirmation (P172)
APPROVED = 'Approved'
ENROLLED = 'Enrolled'
REFUSED = 'Refused'
EXPIRED = 'Expired'
UNDONE = 'Undone'                    # a new phone accepted at once, then undone by its confirmer (P217, S10)
STATES = (PENDING, CONFIRMED, FACE_NEEDED, FACE_MATCHED, APPROVED, ENROLLED, REFUSED, EXPIRED, UNDONE)
OPEN = (PENDING, CONFIRMED, FACE_NEEDED, FACE_MATCHED)   # waiting for a person or a face
CLOSED = (ENROLLED, REFUSED, EXPIRED, UNDONE)
# What the app is told, in its own words (`status`).
APP_STATE = {PENDING: 'pending_identity', CONFIRMED: 'identity_confirmed', FACE_NEEDED: 'face_needed',
             FACE_MATCHED: 'face_matched', APPROVED: 'approved', ENROLLED: 'enrolled', REFUSED: 'refused',
             EXPIRED: 'expired', UNDONE: 'undone'}
# P217 (S10): what `rekey_face` answers when a new phone started from a signed-in sign-in was not accepted at once
# because its face matched below the automatic line: it waits for the project manager (not a refusal).
FACE_MISMATCH_REVIEW = 'face_mismatch_review'

FIRST, REPLACEMENT, REKEY = 'First phone', 'Replacement', 'Re-key'

# Why a person re-keys (P172; the SOP's three cases). The app sends the code; the request keeps the words.
REKEY_REASONS = {'fingerprint_added': 'A fingerprint was added', 'new_phone': 'A new phone', 'lost_key': 'A lost key'}
# The cues the server issues and checks on its own reading of the photos (P172: "a random cue (blink or turn)").
# Only head turns: the server's face detector gives five points (eyes, nose, mouth corners), from which it can tell a
# turned head but not closed eyes, and a cue the server cannot check is no cue. A blink joins when the server can
# check it (an eye model, through "Choosing a tool").
CUES = ('turn_left', 'turn_right')
# Who confirms a re-key, recorded with it: the project manager; when not available, the line manager or the HR Head.
CONFIRMER_ROLES = ('project_manager', 'line_manager', 'hr_head')
# P217 (S10, Q26): a new phone accepted at once by the server (a fresh passkey sign-in and a face match at the
# automatic line) is recorded as confirmed by `auto`; its confirmers may undo it within `rekey_undo_hours`.
AUTO = 'auto'
# O5 (owner, 11 December 2026 on #225: both): which passkey sign-in counts for the automatic accept, read from the ID
# token's `amr` claim. `hybrid` (WebAuthn's name for a cross-device sign-in) is a QR sign-in through the old phone; an
# `amr` that shows a passkey (a key-possession word, RFC 8176 `hwk` or `swk`, or `webauthn` / `passkey`) and no
# knowledge factor is a synced passkey on the new phone; anything else (no `amr`, `pwd`, `otp`, unrecognised words) is
# unknown and always goes to the project manager (stricter choice, 11 December 2026). The owner's side checks what the
# sign-in service passes as `amr`. `rekey_auto_passkey` 2 (both, the owner's answer): synced or
# hybrid; 1: hybrid only. The live, cue-following face match on the server is always required, and the project
# manager gets the notice with Undo. The request keeps which way it was (`rekey_signin_way`).
QR_SIGN_IN_AMR = 'hybrid'
PASSKEY_AMR = ('hwk', 'swk', 'webauthn', 'passkey')
NOT_A_PASSKEY_AMR = ('pwd', 'otp', 'sms', 'tel', 'kba', 'pin')
PASSKEY_QR_ONLY, PASSKEY_BOTH = 1, 2
SIGNIN_SYNCED, SIGNIN_HYBRID, SIGNIN_UNKNOWN = 'synced', 'hybrid', 'unknown'
# The re-key's live line, fixed in code: the face engine's `live_ok` (site config) may be stricter, never lower. A
# security floor, so a site config cannot turn the live check off for a new key.
REKEY_LIVE_FLOOR = 0.80

# The identity documents a project manager may check (the type only is recorded, never the number).
ID_DOCUMENTS = ('Aadhaar', 'PAN card', 'Driving licence', 'Voter ID', 'Passport', 'Company ID card')


class SignupError(Exception):
    """A refusal with a code the app tells apart without reading the sentence."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


# ---------- the admin settings: defaults and ranges, in one place ----------
# request_expiry_hours: three days covers a weekend and a project manager on another site; never above two weeks.
# invitation_valid_hours: the person opens the app within a day of the approval; the link is single-use and handed to
#   that install only, so a day is safe; never above a day, the most the sign-in service accepts (CONTRACT.md 5.4).
# requests_per_address_hour: field teams share one mobile network address (carrier NAT), so the per-address limit is
#   generous; the per-install and per-person limits do the real work.
# requests_per_install_day: an app that keeps asking is stopped.
# requests_per_person_day: one person asked for more often than this in a day is not asked for again that day (the
#   app is answered as usual, so nobody learns whether a person has an account).
# status_per_install_hour: the app polls; once every 10 seconds at most by default.
# check_code_tries: wrong check codes a project manager may enter before the request is refused.
SETTINGS = (
    {'key': 'request_expiry_hours', 'label': 'Hours a sign-up request waits for its approvals', 'default': 72,
     'low': 1, 'high': 336},
    {'key': 'invitation_valid_hours', 'label': 'Hours the approved invitation stays valid', 'default': 24,
     'low': 1, 'high': 24, 'owner_only': True},
    {'key': 'requests_per_address_hour', 'label': 'Sign-up requests from one network address in an hour',
     'default': 20, 'low': 5, 'high': 200},
    {'key': 'requests_per_install_day', 'label': 'Sign-up requests from one app install in a day', 'default': 5,
     'low': 1, 'high': 20},
    {'key': 'requests_per_person_day', 'label': 'Sign-up requests for one person in a day', 'default': 3,
     'low': 1, 'high': 10},
    {'key': 'status_per_install_hour', 'label': 'Status checks from one app install in an hour', 'default': 360,
     'low': 60, 'high': 3600},
    {'key': 'check_code_tries', 'label': 'Wrong check codes before the request is refused', 'default': 5,
     'low': 3, 'high': 10, 'owner_only': True},
    # P172, the re-key. rekey_match_percent: the registered-face match line in hundredths, stricter than the crowd
    #   search (0.45 by default): 0.55 keeps most of the right person's front photos (0.42 to 0.86 in the phone trial)
    #   and is far above other real people (at most 0.19); never at or below the crowd line + 0.05 (checked on save
    #   and at use). rekey_turn_percent: how far the nose must move off the eyes' middle, in hundredths of the eye
    #   distance, for a head turn (a straight photo must stay within half of it). rekey_cue_seconds: how long a cue
    #   may be answered. rekey_face_tries_day: face checks per person (or per unknown request) in a day before the
    #   project manager and HR register the face again in person. rekeys_before_hr_alert and rekey_window_days: the
    #   re-keys of one person in the window that alert HR (the SOP's "several re-keys").
    {'key': 'rekey_match_percent', 'label': 'Re-key: match line against the registered face (hundredths)',
     'default': 55, 'low': 50, 'high': 95, 'owner_only': True},
    {'key': 'rekey_turn_percent', 'label': 'Re-key: head turn needed (hundredths of the eye distance)',
     'default': 15, 'low': 8, 'high': 40, 'owner_only': True},
    {'key': 'rekey_cue_seconds', 'label': 'Re-key: seconds a cue may be answered', 'default': 120,
     'low': 30, 'high': 600},
    {'key': 'rekey_face_tries_day', 'label': 'Re-key: face checks per person in a day', 'default': 5,
     'low': 3, 'high': 10, 'owner_only': True},
    {'key': 'rekeys_before_hr_alert', 'label': 'Re-key: re-keys of one person in the window that alert HR',
     'default': 2, 'low': 1, 'high': 10},
    {'key': 'rekey_window_days', 'label': 'Re-key: days counted for the HR alert', 'default': 90,
     'low': 7, 'high': 365},
    # rekey_fallback_hours: how long the project manager has to confirm a re-key before the line manager and the HR
    #   Head may (the SOP's "project manager not available"); a working day.
    {'key': 'rekey_fallback_hours', 'label': 'Re-key: hours the project manager has before the line manager or HR',
     'default': 24, 'low': 1, 'high': 72, 'owner_only': True},
    # P217 (S10, Q26; owner's agent on O6, 10 December 2026): a new phone accepted at once. rekey_auto: 1 yes, 0 no
    #   (then every re-key waits for the project manager). rekey_auto_match_percent: the face line for the automatic
    #   accept; empty means rekey_match_percent + 5, never below rekey_match_percent, at most 100. rekey_undo_hours:
    #   how long the confirmers may undo it (three days covers a weekend). rekey_signin_minutes: how fresh the passkey
    #   sign-in on the new phone must be when the re-key starts. rekey_auto_passkey (O5, the owner's answer: both): 2 a
    #   synced passkey or a QR sign-in through the old phone, 1 only the QR sign-in; a sign-in of unknown way never.
    {'key': 'rekey_auto', 'label': 'Re-key: accept a new phone at once after a fresh passkey sign-in and a face match '
     '(1 yes, 0 no)', 'default': 1, 'low': 0, 'high': 1, 'owner_only': True},
    {'key': 'rekey_auto_match_percent', 'label': 'Re-key: face line for the automatic accept (hundredths)',
     'default': 60, 'low': 50, 'high': 100, 'owner_only': True},
    {'key': 'rekey_undo_hours', 'label': 'Re-key: hours in which an automatic accept may be undone', 'default': 72,
     'low': 1, 'high': 168, 'owner_only': True},
    {'key': 'rekey_signin_minutes', 'label': 'Re-key: minutes a passkey sign-in on the new phone stays fresh',
     'default': 10, 'low': 1, 'high': 30, 'owner_only': True},
    {'key': 'rekey_auto_passkey', 'label': 'Re-key: passkey sign-in that counts for the automatic accept (2 a synced '
     'passkey or a QR sign-in through the old phone, 1 only the QR sign-in) (O5)', 'default': 2, 'low': 1, 'high': 2,
     'owner_only': True},
    # rekey_auto_cooldown_days (P217, S10 review S8): after an Undo, the person's next new phone waits for the project
    #   manager for this many days, however well it matches.
    # rekey_undo_watch_hours (P217, S10 review M2): an enrolment already under way at the Undo (its invitation used,
    #   the passkey made later in the same sign-in flow) can still finish; the sweep keeps removing any new key of an
    #   undone re-key until the invitation's end plus this many hours (the sign-in flow's session lifetime).
    {'key': 'rekey_undo_watch_hours', 'label': 'Re-key: hours after the invitation\'s end in which an undone new phone '
     'is still watched for a late key', 'default': 24, 'low': 1, 'high': 72, 'owner_only': True},
    # rekey_prove_minutes (P217, S10 fifth review 1): while a later new phone of the person waits to prove its key,
    #   an undone phone's watch leaves a new key alone this long after it first saw it, then removes it unproven.
    {'key': 'rekey_prove_minutes', 'label': 'Re-key: minutes a new key may wait for its phone\'s proof while an undone '
     'new phone is watched', 'default': 15, 'low': 5, 'high': 60, 'owner_only': True},
    {'key': 'rekey_auto_cooldown_days', 'label': 'Re-key: days after an Undo in which a new phone always waits for the '
     'project manager', 'default': 30, 'low': 1, 'high': 365, 'owner_only': True},
    # link_refetch_minutes (owner, 2 December 2026, P1): the same install may fetch a lost answer's link once more
    #   within this many minutes of the first; the owner's 10. A security number: how long a link may be shown again.
    {'key': 'link_refetch_minutes', 'label': 'Minutes in which the same app install may fetch a lost link once more',
     'default': 10, 'low': 1, 'high': 30, 'owner_only': True},
    # P184, the mobile number check by reverse SMS (owner, 4 December 2026: "code valid 10 minutes, 5 tries").
    #   number_check_code_minutes: an SMS usually arrives within a minute; ten leaves room for a weak signal.
    #   number_check_tries_day: checks one person may start in a day (each start is a new code); after them the
    #   project manager verifies the number in person. A security number: how often a code may be asked for.
    #   number_check_inbound_per_sender_hour: messages read from one sending number in an hour; the rest are dropped
    #   unread, so one phone cannot try codes without end.
    {'key': 'number_check_code_minutes', 'label': 'Number check: minutes a code stays valid', 'default': 10,
     'low': 5, 'high': 30},
    {'key': 'number_check_tries_day', 'label': 'Number check: checks a person may start in a day', 'default': 5,
     'low': 3, 'high': 10, 'owner_only': True},
    {'key': 'number_check_inbound_per_sender_hour', 'label': 'Number check: messages read from one sender in an hour',
     'default': 10, 'low': 3, 'high': 60},
    #   number_check_receiver_beat_minutes: how often the receiver phone checks in; the admin is alerted after three
    #   missed check-ins (15 minutes at the default: a short loss of signal is not an alert).
    #   number_check_receivers_max: receiving numbers that may be on at once; a few share the load and stand in
    #   for one another.
    {'key': 'number_check_receivers_max', 'label': 'Number check: receivers that may be on at once', 'default': 5,
     'low': 1, 'high': 10},
    {'key': 'number_check_receiver_beat_minutes', 'label': 'Number check: minutes between the receiver phone\'s check-ins',
     'default': 5, 'low': 1, 'high': 30},
    #   number_check_late_hours (P310): a message the receiver phone hands over late (it had no data) is still matched
    #   this long after its code ended; the receiver phone keeps a message waiting just as long (one number, sent to it).
    {'key': 'number_check_late_hours', 'label': 'Number check: hours a late message from the receiver phone still counts',
     'default': 24, 'low': 1, 'high': 72, 'owner_only': True},
    # P184, the vendor's number check from a web page (owner, 4 December 2026: "vendors ... the same reverse SMS from a
    #   web page"). The page is open to the internet, so every number is a limit:
    #   vendor_check_tries_day: checks that may be started for one typed number in a day (a person typing a number
    #   cannot be told apart from someone typing another's, so it is the number that is limited).
    #   vendor_check_per_address_hour: checks that may be started from one internet address in an hour (an office
    #   shares one address).
    #   vendor_check_status_per_address_hour: status polls from one address in an hour (the page polls every few
    #   seconds while it waits).
    #   vendor_check_token_minutes: how long after the match the verified number may be attached to an onboarding
    #   record; after it the vendor verifies again.
    {'key': 'vendor_check_tries_day', 'label': 'Vendor number check: checks per typed number in a day', 'default': 5,
     'low': 3, 'high': 10},
    {'key': 'vendor_check_per_address_hour', 'label': 'Vendor number check: checks per internet address in an hour',
     'default': 20, 'low': 5, 'high': 200},
    {'key': 'vendor_check_status_per_address_hour',
     'label': 'Vendor number check: status polls per internet address in an hour', 'default': 600, 'low': 120,
     'high': 3600},
    {'key': 'vendor_check_token_minutes', 'label': 'Vendor number check: minutes a verified number may be attached',
     'default': 60, 'low': 10, 'high': 1440},
    # P232 (the P229 review, points 2 to 4): the sign-up photo. photo_views_per_hour: views of the photo stream
    #   (`mobile_signup.photo`) per person in an hour, refused `rate_limited` over it. photo_detail_views_per_hour:
    #   `detail`'s copy (a data URL, for the apps of today) has its own, higher count, so an app that refreshes its
    #   list often never reaches the stream's; over it `detail` leaves the photo out. photo_orphan_hours: a stored photo
    #   no request names is deleted once this old (younger, a save may still own it).
    {'key': 'photo_views_per_hour', 'label': 'Sign-up photo: views of the photo stream per person in an hour',
     'default': 30, 'low': 5, 'high': 300},
    {'key': 'photo_detail_views_per_hour', 'label': 'Sign-up photo: photos in the request\'s details per person in an '
     'hour', 'default': 60, 'low': 30, 'high': 600},
    {'key': 'photo_orphan_hours', 'label': 'Sign-up photo: hours after which a stored photo no request names is '
     'deleted', 'default': 1, 'low': 1, 'high': 24},
)
# The security numbers (the owner's working agreements: owner-only within their ranges): how long a link may be used,
# how many check codes may be guessed, and the re-key's face line, head turn and face tries.
SETTING = {s['key']: s for s in SETTINGS}
DEFAULTS = {s['key']: s['default'] for s in SETTINGS}
OWNER_ONLY = tuple(s['key'] for s in SETTINGS if s.get('owner_only'))


def checked_setting(key, value):
    """A whole number within the setting's range; empty means the default. Anything else is refused (ValueError)."""
    spec = SETTING[key]
    if value is None or (isinstance(value, str) and not value.strip()):
        return spec['default']
    wrong = ValueError(f"{spec['label']}: a whole number from {spec['low']} to {spec['high']}.")
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        raise wrong
    if isinstance(value, (int, float)):
        number = int(value)
    elif isinstance(value, str) and re.fullmatch(r'\d{1,6}', value.strip()):
        number = int(value.strip())
    else:
        raise wrong
    if not spec['low'] <= number <= spec['high']:
        raise wrong
    return number


def owner_only_changed(stored, previous):
    """The security numbers a save would change (an empty field stands for the default, so emptying one is a change
    only when the default differs from what was in force)."""
    changed = []
    for key in OWNER_ONLY:
        try:
            before = checked_setting(key, (previous or {}).get(key))
        except ValueError:
            before = SETTING[key]['default']
        after = checked_setting(key, (stored or {}).get(key))
        if after != before:
            changed.append(key)
    return changed


def settings_from(values):
    """Every setting from a stored record (a dict or None), each within its range; a stored value out of range (written
    around the form) falls back to the default instead of breaking sign-up. The automatic accept's line is never
    below the re-key line (an empty one is that line + 5, at most 100)."""
    out = {}
    for key, spec in SETTING.items():
        try:
            out[key] = checked_setting(key, (values or {}).get(key))
        except ValueError:
            out[key] = spec['default']
    raw = (values or {}).get('rekey_auto_match_percent')
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        out['rekey_auto_match_percent'] = min(100, out['rekey_match_percent'] + 5)
    out['rekey_auto_match_percent'] = max(out['rekey_auto_match_percent'], out['rekey_match_percent'])
    return out


def rekey_auto_allowed(auto_percent, match_percent):
    """For the settings' save: the automatic accept's line is never below the re-key line."""
    if auto_percent is not None and int(auto_percent) < int(match_percent):
        raise ValueError(f'The face line for the automatic accept must be at least the re-key line ({match_percent}).')


# ---------- what the app sends ----------
EMAIL = re.compile(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})+')
NAME_MAX = 60
# Our internal communication is English only (owner, 6 December 2026): a staff name at sign-up is typed in English
# letters. This replaces "any script" (N20, 5 December 2026). Names and texts in other scripts are still accepted
# where they arrive from outside (incoming documents); this rule is only the staff sign-up form.
NAME = re.compile(r"[A-Za-z][A-Za-z .'-]{0,%d}" % (NAME_MAX - 1))


def name_ok(text):
    """A staff name in English letters: it starts with a letter; then letters, spaces, dots, apostrophes and
    hyphens; up to 60 characters. No digits, no symbols, no other script, nothing invisible."""
    return bool(text) and NAME.fullmatch(text) is not None
INSTALL_ID = re.compile(r'[A-Za-z0-9_-]{32,128}')
VERSION = re.compile(r'[A-Za-z0-9._-]{1,20}')
SIGNUP_ID = re.compile(r'[A-Za-z0-9_-]{48}')
REASON_MAX = 280


def email(value):
    """The work mail address, trimmed and in lower case (the user name is the full mail address, owner 27 November)."""
    text = value.strip().lower() if isinstance(value, str) else ''
    if len(text) > 140 or not EMAIL.fullmatch(text):
        raise SignupError('Enter your work mail address.', 'email_invalid')
    return text


def mobile(value):
    """The mobile number as digits, 10 to 15 of them (a leading +, spaces and dashes are dropped)."""
    text = value.strip() if isinstance(value, str) else ''
    if not re.fullmatch(r'\+?[0-9 ()-]{10,24}', text):
        raise SignupError('Enter your mobile number.', 'mobile_invalid')
    digits = re.sub(r'\D', '', text)
    if not 10 <= len(digits) <= 15:
        raise SignupError('Enter your mobile number.', 'mobile_invalid')
    return digits


def same_mobile(a, b):
    """Two numbers are the same person's when their last ten digits agree (country code written or not)."""
    a, b = re.sub(r'\D', '', str(a or '')), re.sub(r'\D', '', str(b or ''))
    return len(a) >= 10 and len(b) >= 10 and a[-10:] == b[-10:]


def name(value, required):
    """A first name (required) or surname (optional; many people use one name, owner 27 November 2026), as on the
    identity document, in English letters: letters, spaces, dots, apostrophes and hyphens, up to 60."""
    text = ' '.join(value.split()) if isinstance(value, str) else ''
    if not text:
        if required:
            raise SignupError('Enter your first name as on your identity document.', 'name_invalid')
        return ''
    if not name_ok(text):
        raise SignupError('Enter your name as on your identity document, in letters.', 'name_invalid')
    return text


def install_id(value):
    """The app's install ID: random, made by the app once, 32 to 128 of A-Z a-z 0-9 _ -. Only its hash is kept."""
    if not isinstance(value, str) or not INSTALL_ID.fullmatch(value):
        raise SignupError('The app could not identify itself. Update the app.', 'install_id_invalid')
    return value


def confirmation(value):
    """The version of the confirmation text the person confirmed in the app with their fingerprint (only their own
    fingerprints and face are on the phone; owner, 1 December 2026)."""
    text = value.strip() if isinstance(value, str) else str(value) if isinstance(value, int) and value > 0 else ''
    if not VERSION.fullmatch(text):
        raise SignupError('Confirm that only your own fingerprints and face are on this phone.',
                          'confirmation_needed')
    return text


def reason(value):
    text = ' '.join(value.split()) if isinstance(value, str) else ''
    if not text:
        raise SignupError('Say why the request is refused.', 'reason_needed')
    return text[:REASON_MAX]


def id_document(value):
    if value not in ID_DOCUMENTS:
        raise SignupError('Choose the identity document you checked.', 'id_document_needed')
    return value


def install_hash(install):
    return hashlib.sha256(str(install).encode()).hexdigest()


# ---------- the sign-up ID and the check code ----------
# The sign-up ID the app gets is the same kind of value whether or not the person was found, so the answer tells nobody
# whether an account exists. It carries its own expiry and is bound to the install ID by a keyed MAC: only the
# install that asked can read its status. Only its SHA-256 is kept on the request.

def _b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def _unb64(text):
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def _key(secret, purpose):
    return hmac.new(str(secret or '').encode(), purpose.encode(), hashlib.sha256).digest()


REKEY_MARK = 0xA5  # the last random byte of a re-key's sign-up ID (under the MAC, so it cannot be changed)


def make_signup_id(secret, install_digest, expires_epoch, rand=None, rekey=False):
    """48 characters: 16 random bytes, the expiry (5 bytes, epoch seconds) and a 15-byte MAC over both and the
    install's hash. A re-key's ID ends its random part with REKEY_MARK (any other ID never does), so `status` answers
    an unknown re-key as a re-key without keeping anything for it."""
    if not secret:
        raise SignupError('Sign-up is not available at the moment.', 'not_available')
    rand = rand if rand is not None else secrets.token_bytes(16)
    if rekey:
        rand = rand[:15] + bytes([REKEY_MARK])
    elif rand[15] == REKEY_MARK:
        rand = rand[:15] + bytes([REKEY_MARK ^ 0xFF])
    body = rand + int(expires_epoch).to_bytes(5, 'big')
    mac = hmac.new(_key(secret, 'signup-id'), body + install_digest.encode(), hashlib.sha256).digest()[:15]
    return _b64(body + mac)


def read_signup_id(secret, signup_id, install_digest):
    """The expiry (epoch seconds) of a sign-up ID made for this install, or None for anything else: another install's
    ID, a changed one or rubbish all answer None alike."""
    if not secret or not isinstance(signup_id, str) or not SIGNUP_ID.fullmatch(signup_id):
        return None
    try:
        raw = _unb64(signup_id)
    except (ValueError, TypeError):
        return None
    if len(raw) != 36:
        return None
    body, mac = raw[:21], raw[21:]
    expected = hmac.new(_key(secret, 'signup-id'), body + install_digest.encode(), hashlib.sha256).digest()[:15]
    if not hmac.compare_digest(mac, expected):
        return None
    return int.from_bytes(body[16:], 'big')


def is_rekey_id(signup_id):
    """Whether a sign-up ID (already read with read_signup_id) is a re-key's."""
    try:
        return _unb64(signup_id)[15] == REKEY_MARK
    except (ValueError, TypeError, IndexError):
        return False


def signup_hash(signup_id):
    return hashlib.sha256(str(signup_id).encode()).hexdigest()


def check_code(secret, signup_id):
    """Six digits the app shows on the person's phone. The project manager types them in when confirming, which proves
    the phone in front of them is the one that asked. Not shown to the project manager by the server."""
    digest = hmac.new(_key(secret, 'signup-code'), str(signup_id).encode(), hashlib.sha256).digest()
    return f'{int.from_bytes(digest[:8], "big") % 1_000_000:06d}'


def code_digest(secret, code):
    """What the request keeps of the check code: a keyed hash, so nobody who can read the request (an admin in the
    Desk) learns the code and could confirm without the phone in front of them."""
    return hmac.new(_key(secret, 'signup-code-kept'), str(code).encode(), hashlib.sha256).hexdigest()


def same_code(secret, sent, kept_digest):
    text = re.sub(r'\D', '', str(sent or ''))
    return len(text) == 6 and hmac.compare_digest(code_digest(secret, text), str(kept_digest or ''))


def repeat_key(secret, install_digest, request_id):
    """The cache key under which a resend of the same request (same install, same request ID) finds its first
    answer, for a found person and an unknown one alike."""
    digest = hmac.new(_key(secret, 'signup-repeat'), f'{install_digest}\0{request_id}'.encode(),
                      hashlib.sha256).hexdigest()
    return 'phone_app:signup:repeat:' + digest[:32]


def count_key(secret, what, value, bucket):
    """A cache key that counts one thing (`address`, `install`, `person`, `status`) in one hour or day, without the
    value itself: an HMAC keyed with the site's own key."""
    digest = hmac.new(_key(secret, 'signup-count'), f'{what}\0{value}\0{bucket}'.encode(), hashlib.sha256).hexdigest()
    return f'phone_app:signup:{what}:' + digest[:24]


def content_digest(fields):
    """A fingerprint of a request's content, the photo by its hash only: a resend with other content under the same
    request ID is refused (`request_id_mismatch`)."""
    text = '\0'.join(str(fields.get(k) or '') for k in sorted(fields))
    return hashlib.sha256(text.encode()).hexdigest()


# ---------- who the person is ----------

def match(people):
    """The one person a request names, from the candidates found by mail address and by mobile number: a list of
    {'key', 'user', 'employee'} (one entry per record found; `key` names the person, so a User and their Employee
    are one). None unless exactly one person is found. Two people behind one address or number is not a match: the
    request is answered as usual and nothing is made, so it cannot reach the wrong person."""
    keys = {p['key'] for p in people if p and p.get('key')}
    if len(keys) != 1:
        return None
    key = keys.pop()
    found = [p for p in people if p and p.get('key') == key]
    return {'key': key, 'user': next((p['user'] for p in found if p.get('user')), None),
            'employee': next((p['employee'] for p in found if p.get('employee')), None)}


def person_key(user, employee):
    return ('user:' + user) if user else ('employee:' + str(employee))


# ---------- who decides ----------

def marks(employees=(), mails=(), mobiles=()):
    """What makes a human the same human across accounts: their employee records, mail addresses and mobile numbers
    (the last ten digits)."""
    out = {'employee:' + str(e) for e in employees if e}
    out |= {'mail:' + str(m).strip().lower() for m in mails if m and str(m).strip()}
    for number in mobiles:
        digits = re.sub(r'\D', '', str(number or ''))
        if len(digits) >= 10:
            out.add('mobile:' + digits[-10:])
    return out


def own(actor, person_users, actor_marks=(), person_marks=()):
    """Whether the actor is the person the request is for: their user, or the same human by any employee record,
    mail address or mobile number on record (a second account of the same person counts)."""
    if actor and actor in {u for u in person_users if u}:
        return True
    return bool(set(actor_marks) & set(person_marks))


def identity_checkers(project_managers, hr_heads, person_users):
    """Who confirms the person's identity: the project managers of the person's sites, never the person. When the
    person has none (office staff; the only project manager of their own site), the HR Head does, never the person."""
    people = {u for u in person_users if u}
    managers = sorted({u for u in project_managers if u and u not in people})
    if managers:
        return managers, 'project_manager'
    return sorted({u for u in hr_heads if u and u not in people}), 'hr_head'


def may_approve(actor, is_admin, person_users, identity_by, actor_marks=(), person_marks=(), checker_marks=()):
    """The admin's approval: a System Manager (a real person, never the user Administrator), never the person, and
    never the one who confirmed the identity, under any of their accounts (two different people decide). Answers
    None or (sentence, code)."""
    if not is_admin:
        return 'Only an admin approves a phone sign-up.', 'not_allowed'
    if own(actor, person_users, actor_marks, person_marks):
        return 'Nobody approves their own sign-up.', 'own_request'
    if actor == identity_by or set(actor_marks) & set(checker_marks):
        return 'A second person approves: you confirmed this identity.', 'second_approver_needed'
    return None


def stamp(moment):
    """A record's `modified` as the app gets it and sends it back (the text Frappe stores, to the microsecond)."""
    if moment is None:
        return None
    if hasattr(moment, 'isoformat'):
        return moment.isoformat(sep=' ', timespec='microseconds')
    return str(moment)


def stale(seen_version, seen_state, version_now, state_now):
    """None when the decision is made on what the person saw; `decided` when the state moved on; `changed` when the
    request changed in the same state."""
    if seen_state not in (None, '') and str(seen_state) != str(state_now or ''):
        return 'decided'
    if str(seen_version) != str(version_now):
        return 'changed'
    return None


# ---------- the sign-in service ----------

def aaguid(value):
    """An AAGUID in its usual text form, lower case; None when it is not one."""
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def key_aaguid(row):
    """The AAGUID of one key as the sign-in service lists it: its own field, or its device type's."""
    found = row.get('aaguid') if isinstance(row, dict) else None
    if not found and isinstance(row, dict) and isinstance(row.get('device_type'), dict):
        found = row['device_type'].get('aaguid')
    return aaguid(found) if found else None


def mobile_keys(rows, app_aaguid):
    """The person's keys made with ERP Mobile's AAGUID, among the sign-in service's answers ({pk, aaguid}). A key
    whose record gives no AAGUID makes the answer unknown (SignupError): the old key could not be told apart, so the
    approval stops instead of leaving it."""
    keys = []
    for row in rows:
        found = key_aaguid(row)
        if found is None:
            raise SignupError('The sign-in service did not say which app made a key. Nothing was changed.',
                              'signin_service_error')
        if found == app_aaguid:
            keys.append(str(row.get('pk')))
    return sorted(keys)


def new_keys(current, before, accepted=None):
    """Keys of the app that were not there at the approval: the phone enrolled. With `accepted` (the person's
    `attributes.app_keys`), only keys the sign-in service's rule accepted count; a key of the app without its record
    was made in a step the app did not finish (CONTRACT.md 5.8) and is not an enrolment."""
    found = set(current) - set(before)
    if accepted is not None:
        found &= set(accepted)
    return sorted(found)


def invitation_link(base_url, invitation_pk, flow=ENROLMENT_FLOW):
    """The sign-in service's own invitation address (for the record; the app gets `app_link`)."""
    return f'{base_url.rstrip("/")}/if/flow/{flow}/?itoken={invitation_pk}'


def app_link(erp_url, invitation_pk, flow=ENROLMENT_FLOW):
    """The verified App Link the app gets: `https://<ERP host>/erp-mobile-invite#itoken=<token>&flow=<slug>`. The
    app reads the fragment and runs the enrolment flow with its own HTTP client, against the sign-in service it
    already knows (never an address taken from the link)."""
    return f'{erp_url.rstrip("/")}{INVITE_PATH}#' + urllib.parse.urlencode({'itoken': invitation_pk, 'flow': flow})


def shown_state(state, identity_confirmed, now_epoch, expires_epoch):
    """What `status` tells the app. Until the identity was confirmed in person, a refused or early-closed request reads
    as waiting until its signed expiry, exactly like a request for nobody: otherwise a stranger who asks with someone's
    mail address would learn that the address has an account when a project manager refuses. The real person hears
    a refusal from the project manager in person."""
    if not identity_confirmed and state in (REFUSED, EXPIRED):
        return PENDING if now_epoch <= expires_epoch else EXPIRED
    return state


def alert_key(key):
    """The admin inbox's key form: a-z 0-9 . _ : -, up to 80."""
    return re.sub(r'[^a-z0-9._:-]', '-', ('signup-' + str(key)).lower())[:80]


def invitation_name(request_name, rand=None):
    """The invitation's name in the sign-in service (letters, digits, - and _ only)."""
    tail = rand if rand is not None else secrets.token_hex(3)
    return re.sub(r'[^a-z0-9_-]', '-', f'erp-mobile-{request_name}-{tail}'.lower())[:100]


def fixed_data(username, mail, request_name, rekey=False):
    """What the invitation fixes for the enrolment flow (the interface with the sign-in service's half, fixed on
    2 December 2026): the user name is the full mail address. A re-key (P172) is marked `rekey: true`, the one place
    that says so: until the sign-in service's CONTRACT.md names its own re-key call and flow, the re-key uses the
    enrolment flow `erp-mobile-enrollment` with this mark (`invitation_flow`)."""
    data = {'username': username, 'email': mail, 'erp_signup_request': request_name}
    if rekey:
        data['rekey'] = True
    return data


def may_fetch_again(handed_at, refetched_at, now, minutes):
    """Whether the install that got the link may fetch it once more (owner, 2 December 2026, P1): only once, and only
    within `minutes` of the first fetch."""
    if not handed_at or refetched_at:
        return False
    return (now - handed_at).total_seconds() <= minutes * 60


def invitation_flow(configured, rekey=False):
    """The sign-in service's flow an invitation opens: the configured enrolment flow, for a re-key too (P172: until
    the sign-in service's half names a re-key flow; then only this function changes)."""
    return configured or ENROLMENT_FLOW


# ---------- the re-key (P172) ----------

def rekey_reason(value):
    if value not in REKEY_REASONS:
        raise SignupError('Say why the phone needs a new key.', 'rekey_reason_needed')
    return value


def make_cue(rand_action=None, rand_nonce=None):
    """A random cue: {'action', 'nonce'}. The nonce binds the answer to this cue; the action is one of CUES."""
    action = rand_action if rand_action is not None else secrets.choice(CUES)
    if action not in CUES:
        raise ValueError(action)
    return {'action': action, 'nonce': rand_nonce if rand_nonce is not None else secrets.token_urlsafe(18)}


def cue_key(secret, signup_digest):
    """The cache key of the cue issued for one re-key (by its sign-up ID's hash), without the hash itself."""
    digest = hmac.new(_key(secret, 'rekey-cue'), str(signup_digest).encode(), hashlib.sha256).hexdigest()
    return 'phone_app:rekey:cue:' + digest[:32]


def same_nonce(sent, kept):
    return isinstance(sent, str) and isinstance(kept, str) and bool(kept) and hmac.compare_digest(sent, kept)


def turn(points):
    """How far the head is turned, from the five points the server's detector found (the eye on the picture's left,
    the other eye, the nose tip, the mouth corners): the nose's distance from the eyes' middle, along the line of
    the eyes, in eye distances. Positive: the nose is towards the picture's right. None when the points are not
    usable."""
    try:
        (lx, ly), (rx, ry), (nx, ny) = [(float(x), float(y)) for x, y in list(points)[:3]]
    except (TypeError, ValueError):
        return None
    ex, ey = rx - lx, ry - ly
    eyes = (ex * ex + ey * ey) ** 0.5
    if eyes <= 0:
        return None
    mx, my = (lx + rx) / 2, (ly + ry) / 2
    return ((nx - mx) * ex + (ny - my) * ey) / (eyes * eyes)


def cue_followed(action, front_turn, cue_turn, needed_percent):
    """Whether the photos show the cue: the front photo straight (within half the turn needed) and the cue photo
    turned the asked way by at least the turn needed. The photos are as the camera took them, not mirrored: a person
    who turns to their own left moves the nose towards the picture's right (positive)."""
    needed = needed_percent / 100
    if front_turn is None or cue_turn is None or abs(front_turn) > needed / 2:
        return False
    if action == 'turn_left':
        return cue_turn >= needed
    if action == 'turn_right':
        return cue_turn <= -needed
    return False


def rekey_line(percent, crowd_line):
    """The re-key's match line: the setting, and never at or below the crowd search's line + 0.05."""
    return max(percent / 100, round(float(crowd_line) + 0.05, 4))


def rekey_line_allowed(percent, crowd_line):
    """For the settings' save: the re-key line must be stricter than the crowd search's line by at least 0.05."""
    if percent / 100 < round(float(crowd_line) + 0.05, 4) - 1e-9:
        raise ValueError(f'The re-key match line must be at least {round((float(crowd_line) + 0.05) * 100)} (the '
                         'crowd search\'s line, Field Face Settings, plus 5).')


def rekey_confirmers(project_managers, line_managers, hr_heads, person_users, person_marks, marks_of,
                     fallback_open=True):
    """Who may confirm a re-key, each with the role recorded: the project managers of the person's sites; their line
    manager and the HR Head only when there is no project manager or `fallback_open` (the project manager did not
    decide in time). Never the person under any account (`marks_of(user)` gives a user's marks). Answers
    [(user, role)], the project managers first."""
    people = {u for u in person_users if u}
    out, seen = [], set()
    managers = [u for u in project_managers if u and u not in people and not (marks_of(u) & set(person_marks))]
    groups = [('project_manager', project_managers)]
    if fallback_open or not managers:
        groups += [('line_manager', line_managers), ('hr_head', hr_heads)]
    for role, users in groups:
        for user in sorted({u for u in users if u}):
            if user in seen or user in people or (marks_of(user) & set(person_marks)):
                continue
            seen.add(user)
            out.append((user, role))
    return out


def signin_way(amr):
    """O5: how the new phone's sign-in was made, from the ID token's `amr`: `hybrid` (a QR sign-in through the old
    phone), `synced` (an `amr` that shows a passkey and no knowledge factor) or `unknown` (anything else)."""
    words = [str(word).lower() for word in amr] if isinstance(amr, (list, tuple)) else []
    if any(word in NOT_A_PASSKEY_AMR for word in words):
        return SIGNIN_UNKNOWN  # a knowledge factor first: never hybrid or synced with it
    if QR_SIGN_IN_AMR in words:
        return SIGNIN_HYBRID
    if any(word in PASSKEY_AMR for word in words):
        return SIGNIN_SYNCED
    return SIGNIN_UNKNOWN


def passkey_counts(rule, amr):
    """O5: whether the new phone's sign-in counts for the automatic accept: a synced passkey or a QR sign-in (2, the
    owner's answer), or only a QR sign-in (1). A sign-in of unknown way never counts."""
    way = signin_way(amr)
    if way == SIGNIN_UNKNOWN:
        return False
    return way == SIGNIN_HYBRID or rule == PASSKEY_BOTH


def auto_problem(auto_on, score, auto_line, passkey_ok, undone_recently=False):
    """Why a re-key started from a fresh sign-in is not accepted at once, or None: `auto_off`, `undone_recently` (an
    Undo of this person within `rekey_auto_cooldown_days`), `passkey` (O5) or `face` (its match below the automatic
    line; it then waits for the project manager)."""
    if not auto_on:
        return 'auto_off'
    if undone_recently:
        return 'undone_recently'
    if not passkey_ok:
        return 'passkey'
    if score < auto_line:
        return 'face'
    return None


def signin_fresh(auth_time, now_epoch, minutes):
    """Whether the passkey sign-in (epoch seconds) is at most `minutes` old."""
    return auth_time is not None and 0 <= now_epoch - int(auth_time) <= int(minutes) * 60


def rekeys_alert(count_in_window, threshold):
    """Whether this re-key (counted in) reaches the number that alerts HR."""
    return count_in_window >= threshold
