"""The mobile number check by reverse SMS (P184; owner, 4 December 2026): the rules, without Frappe.

The person's own phone sends an SMS with a one-time code to the company's receiving number; the server matches the
code and the sender's number with the number on the person's record. It proves control of the number, not identity
or authority. `number_check.py` applies these rules on a site.

* **The code** is 8 characters from an alphabet without 0, 1, I and O (40 bits), so it survives being read and typed.
  It is derived from a random seed with the site's key; the record keeps the seed and a keyed hash of the code, never
  the code. The server can show the same code again while the check waits; a reader of the record cannot.
* **States:** `Waiting`, `Matched`, `Expired`, `Wrong number` (the code came from another number than the one on
  record) and `Verified in person` (the project manager's fallback). The app sees `waiting`, `matched`, `expired`,
  `wrong_number`, and `none` when the person has no check yet.
* **Settings** (defaults and ranges) are in `signup_rules.SETTINGS` with the other phone sign-up settings:
  `number_check_code_minutes`, `number_check_tries_day`, `number_check_inbound_per_sender_hour`.
"""
import hashlib
import hmac
import json
import re

from erpnext_drive_integrations.phone_app import signup_rules

RECEIVER_ROLE = 'SMS Receiver'   # the account signed in on the receiver phone (owner, 5 December 2026)
LATE_HOURS = 24                  # a message the receiver phone hands over late is still matched this long
MISSED_BEATS = 3                 # check-ins the receiver phone may miss before the admin is alerted (fixed in code)
NEVER_HEARD, SILENT, NONE_ALIVE = 'never_heard', 'silent', 'none_alive'
RECEIVER_PROBLEMS = {
    NEVER_HEARD: 'The receiver phone {number} has not checked in yet. Its person opens the app on that phone; the '
                 'receiver module starts by itself. See the SOP "The number check\'s receiver phones".',
    SILENT: 'The receiver phone {number} has not checked in for more than {minutes} minutes{battery}. Other '
            'receivers take its place meanwhile. Check its power, signal, SIM and that the app is open. See the SOP '
            '"The number check\'s receiver phones".',
    NONE_ALIVE: 'No confirmed receiver phone is checking in, so nobody can verify a mobile number by SMS now; '
                'project managers verify in person meanwhile. See the SOP "The number check\'s receiver phones".',
}
# The receivers (owner, 5 December 2026): numbers the admin designates in the admin panel, each on a person's own
# key phone. One is used only after its phone handed over a test message.
RECEIVER = 'Number Check Receiver'
TESTING, CONFIRMED = 'Waiting for its test message', 'Confirmed'
RECEIVER_STATE = {TESTING: 'testing', CONFIRMED: 'confirmed'}
WORD = 'VERIFY'      # the fixed first word of our SMS: the phone hands over only messages that contain it
LOW_BATTERY = 15     # percent; below it, and not charging, another receiver is preferred (fixed in code)
ANDROID = 'android'  # only an Android phone can read an incoming SMS
WAKE = 'receiver_wake'  # the silent data message that wakes the receivers when a check starts
DOCTYPE = 'Phone Number Check'
WAITING, MATCHED, EXPIRED, WRONG_NUMBER, IN_PERSON = ('Waiting', 'Matched', 'Expired', 'Wrong number',
                                                     'Verified in person')
STATES = (WAITING, MATCHED, EXPIRED, WRONG_NUMBER, IN_PERSON)
VERIFIED = (MATCHED, IN_PERSON)
NONE = 'none'
APP_STATE = {WAITING: 'waiting', MATCHED: 'matched', EXPIRED: 'expired', WRONG_NUMBER: 'wrong_number',
             IN_PERSON: 'matched'}
SMS, PERSON = 'sms', 'in_person'   # how a number was verified (`how` in the app's answer)
STAFF, VENDOR = 'Staff', 'Vendor'  # a check's kind: a person of ours (the number on their record), or a vendor's typed number
KINDS = (STAFF, VENDOR)
TOKEN = re.compile(r'[A-Za-z0-9_-]{20,64}')   # the opaque token a vendor's page holds for its check

ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'   # 32 symbols: no 0, 1, I or O
CODE_LENGTH = 8
CODE = re.compile(f'[{ALPHABET}]{{{CODE_LENGTH}}}')
TEXT_MAX = 500          # an SMS body longer than this is not read
CANDIDATES_MAX = 5      # codes looked up from one message, at most
REASON_MIN, REASON_MAX = 5, 280


class NumberCheckError(Exception):
    """A refusal with a code the app tells apart without reading the sentence."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def _key(secret, purpose):
    return hmac.new(str(secret or '').encode(), purpose.encode(), hashlib.sha256).digest()


def code(secret, seed):
    """The one-time code of a check, from its random seed and the site's key: 5 bits per character."""
    if not secret or not seed:
        raise NumberCheckError('A code needs the site\'s key and a seed.', 'number_check_error')
    number = int.from_bytes(hmac.new(_key(secret, 'number-check-code'), str(seed).encode(),
                                     hashlib.sha256).digest()[:5], 'big')
    return ''.join(ALPHABET[(number >> (5 * i)) & 31] for i in range(CODE_LENGTH))


def code_digest(secret, value):
    """What the record keeps of the code: a keyed hash, also what an inbound message's code is looked up by."""
    return hmac.new(_key(secret, 'number-check-kept'), str(value).encode(), hashlib.sha256).hexdigest()


def message(value):
    """The SMS the app fills in for the person to send. It says whose step this is, so nobody sends it for another."""
    return f'{WORD} {value} Send this only to verify your own number in the company app.'


def codes_in(text):
    """The codes an SMS body may carry: every run of letters and digits of the code's length and alphabet, upper or
    lower case, the first few only. Anything that is not text, or too long, carries none."""
    if not isinstance(text, str) or len(text) > TEXT_MAX:
        return []
    found = []
    for token in re.findall(r'[A-Za-z0-9]+', text):
        token = token.upper()
        if CODE.fullmatch(token) and token not in found:
            found.append(token)
    return found[:CANDIDATES_MAX]


def number(value):
    """A mobile number as digits (10 to 15), or None when it is not one (an alphanumeric sender, a short code)."""
    try:
        return signup_rules.mobile(str(value or ''))
    except signup_rules.SignupError:
        return None


def same_number(a, b):
    """The same number when the last ten digits agree (country code written or not), as phone sign-up compares."""
    return signup_rules.same_mobile(a, b)


def mask(value):
    """A number as the record shows a sender that is not the person's: only its last four digits."""
    digits = re.sub(r'\D', '', str(value or ''))
    return ('x' * max(len(digits) - 4, 0) + digits[-4:]) if digits else ''


def inbound_outcome(state, expires_at, at, sender, on_record):
    """What a message carrying a check's code does to it: None when the check no longer waits (a second message, a
    code already used: nothing changes), `Expired` after its time, `Wrong number` when the sender is not the number
    on the person's record, else `Matched`."""
    if state != WAITING:
        return None
    if at > expires_at:
        return EXPIRED
    if not number(sender) or not same_number(sender, on_record):
        return WRONG_NUMBER
    return MATCHED


def shown_state(state, expires_at, now):
    """The state the app is told: a check still `Waiting` after its time reads as expired."""
    if state == WAITING and expires_at is not None and now > expires_at:
        return APP_STATE[EXPIRED]
    return APP_STATE.get(state, NONE)


def received_time(received_at, requested_at, now):
    """When the message counts as received: the gateway's time when it lies between the check's start and now (an
    SMS may wait in the receiving device), else now. A time in the future or before the code existed is not believed."""
    if received_at is not None and requested_at is not None and requested_at <= received_at <= now:
        return received_at
    return now


def tries_left(used, limit):
    return max(int(limit) - int(used or 0), 0)


def reason(value):
    """Why a number was verified in person: one line, 5 to 280 characters after trimming, with something visible."""
    text = ' '.join(str(value or '').split())
    if len(re.sub(r'[\W_]', '', text, flags=re.UNICODE)) < REASON_MIN or len(text) > REASON_MAX:
        raise NumberCheckError(f'Say why, in {REASON_MIN} to {REASON_MAX} characters.', 'reason_needed')
    return text


def may_verify_in_person(actor, is_admin, checkers, same_human):
    """Who records the in-person check: the person's project manager (their site's, else the HR Head, as for the
    identity check) or the admin; never the person, under any of their accounts. Answers None or (sentence, code)."""
    if same_human:
        return ('Nobody verifies their own number.', 'own_request')
    if not is_admin and actor not in (checkers or ()):
        return ('Only the person\'s project manager or the admin records this.', 'not_allowed')
    return None


def token_digest(secret, token):
    """What a vendor's check keeps of its opaque token: a keyed hash, so a reader of the record cannot use the token."""
    return hmac.new(_key(secret, 'number-check-token'), str(token).encode(), hashlib.sha256).hexdigest()


def token_ok(value):
    """The token as given, or None when it cannot be one (so nothing is looked up for it)."""
    return value if isinstance(value, str) and TOKEN.fullmatch(value) else None


def sms_link(to, text):
    """The `sms:` link that opens a phone's SMS app with the receiving number and the text filled in."""
    from urllib.parse import quote
    return f'sms:{to}?body={quote(text, safe="")}'


def vendor_state(state, expires_at, matched_at, now, token_minutes, attached):
    """What a vendor's page is told: (`state`, `usable`). `usable` is true only for a matched check whose token has
    not run out and has not been attached yet."""
    shown = shown_state(state, expires_at, now)
    usable = (state == MATCHED and not attached and matched_at is not None
              and (now - matched_at).total_seconds() <= int(token_minutes) * 60)
    return shown, usable


def attach_problem(state, matched_at, now, token_minutes, attached, number_, invited, already):
    """Why a verified number cannot be attached to an onboarding record, as (sentence, code), or None. Once per
    check and once per record, within the token's time, and for an invited vendor only the invited number."""
    if state != MATCHED or matched_at is None:
        return ('This number is not verified.', 'not_verified')
    if attached or already:
        return ('This number was attached already.', 'already_attached')
    if (now - matched_at).total_seconds() > int(token_minutes) * 60:
        return ('The check is too old. Verify the number again.', 'token_expired')
    if invited and not same_number(invited, number_):
        return ('This is not the number the invitation was made for.', 'number_mismatch')
    return None


def count_key(secret, what, value, bucket):
    """A cache key that counts one thing in one hour or day without the value itself (as phone sign-up's)."""
    digest = hmac.new(_key(secret, 'number-check-count'), f'{what}\0{value}\0{bucket}'.encode(),
                      hashlib.sha256).hexdigest()
    return f'phone_app:number_check:{what}:' + digest[:24]


# ---------- the receiver phone ----------

def silent_after(beat_minutes):
    """Minutes of silence after which the admin is alerted: three missed check-ins."""
    return int(beat_minutes) * MISSED_BEATS


def receiver_problem(last_heard, now, beat_minutes):
    """None while a receiver phone is fine; else why the admin is told."""
    if last_heard is None:
        return NEVER_HEARD
    return None if alive(last_heard, now, beat_minutes) else SILENT


def alive(last_heard, now, beat_minutes):
    return last_heard is not None and (now - last_heard).total_seconds() <= silent_after(beat_minutes) * 60


# RV-S2 (10 December 2026): only a text that begins with the word, one space and a code is ours (as `message` writes
# it), in any case, at most TEXT_MAX characters. Any other SMS on the receiver phone is not read.
LEADING = re.compile(rf'{WORD} ([{ALPHABET}]{{{CODE_LENGTH}}})(?![A-Za-z0-9])', re.IGNORECASE | re.ASCII)


def leading_code(text):
    """The code an SMS of ours begins with (upper case), or None when the text is not one of ours."""
    if not isinstance(text, str) or len(text) > TEXT_MAX:
        return None
    found = LEADING.match(text)
    return found.group(1).upper() if found else None


SIGNED_KIND = 'number_check_receive'   # presence_rules.message's prefix: `unformat-number_check_receive-v1\n`
BEAT_KIND = 'number_check_receiver_beat'   # `unformat-number_check_receiver_beat-v1\n`


def _canonical(fields):
    return json.dumps(fields, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def signed_beat(battery_pct, charging, request_id, sent_at):
    """The exact bytes a receiver phone signs for one check-in: the same rule as `signed_receive`, over
    `battery_pct`, `charging`, `request_id`, `sent_at` exactly as sent."""
    return _canonical({'battery_pct': battery_pct, 'charging': charging, 'request_id': request_id, 'sent_at': sent_at})


def signed_receive(sender, text, received_at, request_id):
    """The exact bytes a receiver phone signs with its device key for one hand-over (MD, 10 December 2026, option
    A): UTF-8 JSON of the four fields exactly as sent (an absent one is null), keys sorted, no spaces, `/` not escaped,
    non-ASCII as itself (not `\\u` escapes). Only `"`, `\\` and U+0000 to U+001F are escaped (`\\b \\f \\n \\r \\t`,
    else `\\u00xx` in lower case); every other character, DEL, C1, U+2028, U+2029 and `< > & = '` among them, stays as
    itself."""
    return _canonical({'received_at': received_at, 'request_id': request_id, 'sender': sender, 'text': text})


def has_word(text):
    """Whether an SMS is one of ours: it begins with the fixed word, a space and a code (`leading_code`)."""
    return leading_code(text) is not None


def battery(value):
    """The battery level a phone reports, 0 to 100, or None for anything else."""
    try:
        number_ = int(value)
    except (TypeError, ValueError):
        return None
    return number_ if 0 <= number_ <= 100 and not isinstance(value, bool) else None


def flag(value):
    """True, False or None from what a phone sends (`true`, `1`, `false`, `0`, nothing)."""
    if value in (True, 1, '1', 'true', 'True'):
        return True
    if value in (False, 0, '0', 'false', 'False'):
        return False
    return None


def healthy(level, charging):
    """A receiver in good shape: charging, or not low on battery (an unknown level counts as fine)."""
    return bool(charging) or level is None or level >= LOW_BATTERY


def battery_text(level, charging):
    """For the alert: what the phone last said about its battery, or nothing."""
    if level is None:
        return ''
    return f' (its battery was at {level} percent, {"charging" if charging else "not charging"})'


def choose(receivers, now, beat_minutes, avoid=None):
    """The receiver a new check is sent to, or None when there is none. Each is a dict with `name`, `last_heard`,
    `battery_pct`, `charging`, `last_used_at`. First those that are checking in, then those in good shape, then
    not the one this person's last try went to, then the one used longest ago (so the numbers take turns). When
    none is checking in, the one heard most recently."""
    if not receivers:
        return None
    live = [r for r in receivers if alive(r.get('last_heard'), now, beat_minutes)]
    if not live:
        heard = [r for r in receivers if r.get('last_heard') is not None]
        return max(heard, key=lambda r: (r['last_heard'], r['name'])) if heard else min(receivers, key=lambda r: r['name'])
    never = type(now).min
    return min(live, key=lambda r: (not healthy(r.get('battery_pct'), r.get('charging')), r['name'] == avoid,
                                    r.get('last_used_at') or never, r['name']))


def receiver_problems(user_ok, number_, platforms, enabled_others, limit):
    """Why a receiver cannot be saved, as (sentence, code) pairs; empty when it can."""
    problems = []
    if not user_ok:
        problems.append(('Choose an enabled person who uses the app.', 'receiver_user_invalid'))
    if not number(number_):
        problems.append(('Enter the mobile number of the SIM in that person\'s phone.', 'receiver_number_invalid'))
    if user_ok and not platforms:
        problems.append(('This person has no phone registered for alerts yet. They sign in to the app first.',
                         'receiver_no_phone'))
    elif user_ok and ANDROID not in platforms:
        problems.append(('Only an Android phone can receive: an iPhone cannot read an incoming SMS.',
                         'receiver_not_android'))
    if enabled_others >= limit:
        problems.append((f'At most {limit} receivers can be on at once (a setting).', 'receiver_limit'))
    return problems
