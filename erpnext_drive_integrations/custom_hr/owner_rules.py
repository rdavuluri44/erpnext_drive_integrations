"""The owner and the administrators (P398): the rules that need no database, and every text a person sees.

`TEXTS` holds the texts the owner agreed, word for word. A situation without an agreed text is in `NO_TEXT_YET`: the
person gets its code only, never a sentence nobody agreed. Give it its text there once one is agreed.
"""
import hashlib
import hmac
import json
import math
import re
import secrets

# ---------- the agreed texts ----------
TEXTS = {
    'make_password': 'Make your master password. You need it only if you lose your phone. Write it down and keep it in a '
                     'safe place.',
    'password_weak': 'Use at least 16 characters, with capital and small letters, a number and a sign.',
    'password_common': 'This password is easy to guess. Choose another one.',
    'password_wrong': 'This is not the master password. Nothing was changed.',
    'password_locked': 'Too many tries. Try again in 1 hour.',
    'new_phone': 'The owner now uses a new phone. If you did not expect this, call the owner.',
    'add_mail': "Add a recovery email outside this company's mail. It helps you if you lose your phone and your master "
                'password.',
    'mail_code_sent': 'We sent a code to your recovery email. Enter it here.',
    'vote': '{name} lost their phone and asks to be the owner again. Call them first to be sure. Approve?',
    'waiting': 'Your request is accepted. You are the owner again in 24 hours, unless someone stops it.',
    'asked': 'Someone asks to become the owner again. If this is not right, stop it now.',
    'stopped': 'The request was stopped. Nothing was changed.',
    'owner_is_admin': 'You are now the administrator, because the last one left.',
    'owner_phone_needed': "The owner's phone is not set up yet. Set it up first, then you can leave.",
}
# Codes shown without a sentence until the owner agrees one.
NO_TEXT_YET = (
    # refusals
    'owner_only', 'owner_phone_only', 'leave_on_phone_only', 'owner_exists', 'no_owner', 'owner_named_already',
    'not_named', 'several_owners', 'owner_record_unreadable', 'server_only', 'administrator_protected', 'admin_paused',
    'admin_not_confirmed', 'already_admin', 'not_admin', 'already_paused', 'not_paused', 'own_request', 'not_allowed',
    'not_found', 'person_inactive', 'role_profile', 'password_needed', 'mail_invalid', 'mail_not_outside',
    'mail_not_sent', 'code_wrong', 'code_expired', 'code_limit', 'face_needed', 'face_not_usable', 'face_owner_only',
    'way_not_available', 'request_too_old', 'request_running', 'nothing_to_stop', 'already_voted', 'last_admin',
    'phone_not_confirmed', 'signature_needed', 'phone_only',
    # notices
    'notice_owner_named', 'notice_owner_changed', 'notice_owner_was', 'notice_admin_paused', 'notice_admin_lifted',
    'notice_admin_added', 'notice_admin_removed', 'notice_admin_left', 'notice_you_are_admin', 'notice_new_phone_reason',
    'notice_tampering', 'notice_owner_tries', 'mail_code',
)


def text(code, **values):
    """The agreed text of a code, or the code itself while no text is agreed."""
    found = TEXTS.get(code)
    if found is None:
        if code not in NO_TEXT_YET:
            raise KeyError(code)
        return code
    return found.format(**values) if values else found


# ---------- fixed numbers (security floors; no setting) ----------
PASSWORD_LEAST = 16
PASSWORD_MOST = 200          # a slow hash of a huge text would be a way to keep the server busy
PASSWORD_TRIES = 5
PASSWORD_LOCK_HOURS = 1
WAIT_HOURS = 24
NAMED_DAYS = 7               # a named owner who never confirms does not block the seat for ever
FACE_FRESH_MINUTES = 60      # a passed face check counts for the steps of the same sitting only
CODE_DIGITS = 8
CODE_MINUTES = 15
CODE_TRIES = 5
CODES_A_DAY = 5
STOPS_KEPT = 10              # who stopped a request of the owner, and when: the last ones
ADMIN_ROLE = 'System Manager'
# Roles that are an administrator's by themselves: System Manager; Administrator (Frappe answers every role for it);
# Script Manager (writes the server's own code).
ADMIN_ROLES = frozenset({ADMIN_ROLE, 'Administrator', 'Script Manager'})
# Who may write one of these can make himself or anybody an administrator, sign in as somebody else or write this record.
POWER_DOCTYPES = frozenset({
    'User', 'Has Role', 'Role', 'Role Profile', 'User Role Profile', 'Custom DocPerm', 'DocPerm', 'DocType',
    'Server Script', 'System Console', 'Package Import', 'OAuth Bearer Token', 'OAuth Authorization Code',
    'OAuth Client', 'Social Login Key', 'LDAP Settings', 'User Type', 'User Invitation', 'Owner Record',
    'Field Face Enrolment', 'Phone Sign-up Request'})
# Roles the system itself gives and takes with an employee's record; never an administrator's power.
SYSTEM_GIVEN = frozenset({'Employee', 'Employee Self Service', 'Request Approver', 'Leave Approver', 'Expense Approver',
                          'SMS Receiver', 'All', 'Guest', 'Desk User'})
# What makes an account usable, reachable or somebody else's. Another person never changes these on an
# administrator's, the owner's or the built-in account.
PROTECTED_FIELDS = ('enabled', 'user_type', 'email', 'username', 'api_key', 'api_secret', 'new_password',
                    'module_profile', 'role_profile_name', 'restrict_ip', 'login_after', 'login_before',
                    'simultaneous_sessions', 'bypass_restrict_ip_check_if_2fa_enabled', 'reset_password_key',
                    'logout_all_sessions')


# ---------- the vote ----------
def votes_needed(total):
    """At least three quarters of the other administrators, rounded up; None when there are none."""
    return math.ceil(total * 3 / 4) if total > 0 else None


# ---------- the master password ----------
LOOKS_LIKE = str.maketrans('@4831!05$7+2', 'aabeiiosstt' + 'z')


def _plain(value):
    return re.sub(r'[^a-z]', '', str(value or '').lower().translate(LOOKS_LIKE))


def _letters(value):
    return re.sub(r'[^a-z]', '', str(value or '').lower())


def password_shape_ok(password):
    text = password if isinstance(password, str) else ''
    return (PASSWORD_LEAST <= len(text) <= PASSWORD_MOST and text.isprintable() and any(c.isupper() for c in text)
            and any(c.islower() for c in text) and any(c.isdigit() for c in text)
            and any(not c.isalnum() and not c.isspace() for c in text))


def holds_a_name(password, names):
    """Whether a name of the person or the company (a part of four letters or more) is in it, also when written with
    signs for letters."""
    seen = (_plain(password), _letters(password))
    parts = {_letters(part) for name in names for part in re.split(r'[^\w]+|_', str(name or ''))}
    return any(len(part) >= 4 and any(part in each for each in seen) for part in parts)


def is_common(password, names=()):
    """A common password or one made of common pieces: zxcvbn (MIT; its lists of leaked passwords, names and words, and
    keyboard rows, repeats and dates). It comes with Frappe. Without it nothing is accepted (fail closed)."""
    from zxcvbn import zxcvbn
    names = [str(n) for n in names if n]
    # It reads no more than 72 characters. The second look is at the letters alone, so a season and a year with a sign
    # behind them ("Summer2026Summer!") are seen for what they are.
    return int(zxcvbn(password[:72], user_inputs=names)['score']) < 4 or \
        int(zxcvbn(_letters(password)[:72] or 'a', user_inputs=names)['score']) < 2


def password_problem(password, names=(), common=is_common):
    """None, `password_weak` or `password_common`."""
    if not password_shape_ok(password):
        return 'password_weak'
    if holds_a_name(password, names) or common(password, names):
        return 'password_common'
    return None


SCRYPT = {'n': 2 ** 16, 'r': 8, 'p': 2}   # 64 MB and a good part of a second for every guess


def _scrypt(password, salt, n, r, p):
    return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=n, r=r, p=p, maxmem=160 * n * r + 2 ** 20, dklen=32)


def password_hash(password):
    salt = secrets.token_bytes(16)
    return f"{SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${salt.hex()}${_scrypt(password, salt, **SCRYPT).hex()}"


def password_matches(password, kept):
    if not isinstance(password, str) or not password or len(password) > PASSWORD_MOST or not kept:
        return False
    n, r, p, salt, digest = str(kept).split('$')
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p)), bytes.fromhex(digest))


# ---------- the recovery email ----------
MAIL = re.compile(r'[A-Za-z0-9._%+-]{1,64}@((?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,63})')


def mail_domain(address):
    found = MAIL.fullmatch(str(address or '').strip())
    return found.group(1).lower() if found else None


def outside(domain, own):
    """Whether `domain` is none of our own domains, nor above or below one of them."""
    for each in own:
        each = str(each or '').strip().strip('.').lower()
        if each and (domain == each or domain.endswith('.' + each) or each.endswith('.' + domain)):
            return False
    return True


def make_code():
    return f'{secrets.randbelow(10 ** CODE_DIGITS):0{CODE_DIGITS}d}'


def digest(secret, *parts):
    """A keyed mark of some text, for comparing without keeping the text."""
    return hmac.new(str(secret).encode(), json.dumps([str(p) for p in parts]).encode(), hashlib.sha256).hexdigest()


def same(a, b):
    return bool(a) and bool(b) and hmac.compare_digest(str(a), str(b))


# ---------- account names ----------

def one_account(a, b):
    """Whether two names are one account: the database takes capital and small letters for the same."""
    return bool(a) and bool(b) and str(a).casefold() == str(b).casefold()


def among(user, names):
    return any(one_account(user, each) for each in names or ())


# What signs somebody in: read from these tables, it makes the reader that person.
SIGN_IN_TABLES = re.compile(r'tab\W*(sessions|oauth\s+(bearer|authorization))|__auth', re.IGNORECASE)
# The archives of files among Frappe's backups, by the names Frappe gives them; everything else there is the database
# or the site config.
FILES_ARCHIVE = re.compile(r'/backups/[\w-]+-files(-enc)?\.(tar|tgz)')
