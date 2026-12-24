"""Mail alerts without Frappe (P149; owner, 1 December 2026): what the mail server's events mean, and who is told.
Tested directly.

The mail server (Stalwart 1.1.1) posts its events to the ERP as a signed webhook. What it sends was captured on the
test mail server on 1 December 2026 (types only; register MAIL-8):
- headers `X-Signature` (base64 of HMAC-SHA256 over the raw body with the shared key), `Content-Type`, and the
  headers we set (`X-Frappe-Site-Name`, `X-Cloud-Webhook`, `X-Cloud-Key-Id`);
- body `{"events": [{"id": str of digits, "createdAt": "YYYY-MM-DDTHH:MM:SSZ", "type": str, "data": {...}}]}`;
- `jmap.method-call` data: `command` (str, such as `Email/set`), `accountId` (int: the CALLER's account, not the
  account the call acted on; seen on test), `spanId`, `elapsed`, `listenerId`, `localPort`, `remoteIp`,
  `remotePort`. Only `command` and `accountId` are read;
- `message-ingest.ham` data carries `accountId` of the receiving account (Stalwart's source, `email_ingest_finish`).
  The test server has no SMTP listener (P18), so this event cannot happen there: its shape is from the source, with
  the same serializer as the captured one.

Only two events count:
- new mail from outside reached a mailbox: kind `mail`, for everyone who reaches that mailbox;
- someone changed mail (`Email/set`, for example read it in the webmail): kind `read`, for everyone who reaches the
  caller's own account or any group mailbox the caller belongs to (the event does not say which one was changed),
  so every phone that shows one of them refreshes its count.
Nothing about the message leaves the server: the phone gets the kind and a mailbox's JMAP account ID only.

Mailboxes are shared in the present setup (owner, 26 November 2026): a mailbox may be a group account that several
people reach; everyone who reaches it is told.
"""
import base64
import datetime
import hashlib
import hmac

NEW_MAIL, READ = 'mail', 'read'
INGEST, CALL = 'message-ingest.ham', 'jmap.method-call'
# The events the mail server is set to send (integrations/mail/stalwart_bootstrap.py) and the only ones read here.
EVENTS = (INGEST, CALL)
CHANGES = ('Email/set',)
MAX_BODY = 512 * 1024          # a webhook batch larger than this is refused unread
STALWART_SYMBOLS = 'abcdefghijklmnopqrstuvwxyz792013'
HOOK_NAME = 'mail-alerts'       # the X-Cloud-Webhook header that marks our one webhook on the mail server
METHOD = 'erpnext_drive_integrations.notifications.mail.stalwart_events'

# Admin settings (Notification Service Settings): (default, smallest, largest).
LIMITS = {
    'mail_read_every_seconds': (30, 10, 600),      # at most one `read` per mailbox in this time
    'mail_sound_every_seconds': (60, 0, 900),      # after a sounding `mail`, further ones for that mailbox are silent
    'mail_max_age_seconds': (360, 60, 3600),       # older events are dropped (the mail server retries for 300 s)
    'mail_owners_seconds': (600, 60, 3600),        # how long the list of who reaches which mailbox is kept
    'mail_group_max_members': (50, 2, 500),        # a change refreshes group mailboxes up to this many members only
}
REMEMBER_EXTRA_SECONDS = 61     # an event is remembered this much longer than its age limit (it may be a minute early)


class RuleError(ValueError):
    pass


def setting(name, value):
    """One admin setting, checked; empty means the default. A blank number field is stored as 0 by Frappe, so 0 also
    means the default where 0 is not allowed. Raises RuleError with a plain sentence."""
    default, low, high = LIMITS[name]
    if value in (None, '') or (low > 0 and value in (0, '0')):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        raise RuleError(f'{name.replace("_", " ").capitalize()} must be a whole number.') from None
    if not low <= number <= high:
        raise RuleError(f'{name.replace("_", " ").capitalize()} must be between {low} and {high}.')
    return number


def settings(values=None):
    values = values or {}
    return {name: setting(name, values.get(name)) for name in LIMITS}


def jmap_id(number):
    """The mail server's JMAP ID for a numeric account ID, as in its events (Stalwart's base32 numeral: 1 is `b`,
    4294967295 is `d333333`; checked on test against `x:Account/get`)."""
    if not isinstance(number, int) or isinstance(number, bool) or number < 0:
        raise RuleError('An account ID is a whole number.')
    out = ''
    while True:
        number, digit = divmod(number, 32)
        out = STALWART_SYMBOLS[digit] + out
        if not number:
            return out


def key_id(key):
    """A short public fingerprint of a key (12 hex characters of its SHA-256), sent by the mail server as
    `X-Cloud-Key-Id` so the set-up sees when the key file changed and an operator can compare the two sides. The ERP
    does not choose a key by it: it tries the current and the previous key. Never the key itself."""
    return hashlib.sha256(key.encode() if isinstance(key, str) else key).hexdigest()[:12]


def signed(keys, body, signature):
    """True when the webhook carries the mail server's signature with one of the keys (the current one and, during
    a change of key, the previous one). A missing, non-ASCII or wrong signature is False, never an error."""
    if not signature or not isinstance(body, (bytes, bytearray)):
        return False
    try:
        given = signature.strip().encode('ascii')
    except (UnicodeEncodeError, AttributeError):
        return False
    for key in keys or []:
        if not key:
            continue
        expected = base64.b64encode(hmac.new(key.encode() if isinstance(key, str) else key, bytes(body),
                                             hashlib.sha256).digest())
        if hmac.compare_digest(expected, given):
            return True
    return False


def _moment(text):
    try:
        return datetime.datetime.strptime(text, '%Y-%m-%dT%H:%M:%SZ')
    except (TypeError, ValueError):
        return None


def events(payload, now, max_age_seconds, seen=()):
    """The events of a batch worth reading, and how many relevant ones were dropped for their time:
    ([(event key, type, account number, command), ...], dropped). An event without a time, older than
    `max_age_seconds`, or more than a minute in the future is dropped (counted), and so is one whose key is in `seen`
    (already handled: a replay or a retry; not counted). `now` is UTC without a time zone."""
    if not isinstance(payload, dict) or not isinstance(payload.get('events'), list):
        raise RuleError('Not a batch of mail-server events.')
    found, keys, dropped = [], set(seen), 0
    for event in payload['events']:
        if not isinstance(event, dict) or event.get('type') not in EVENTS:
            continue
        data = event.get('data') if isinstance(event.get('data'), dict) else {}
        account = data.get('accountId')
        if not isinstance(account, int) or isinstance(account, bool) or account < 0:
            continue
        if event['type'] == CALL and data.get('command') not in CHANGES:
            continue
        moment = _moment(event.get('createdAt'))
        if moment is None or (now - moment).total_seconds() > max_age_seconds or (moment - now).total_seconds() > 60:
            dropped += 1
            continue
        key = f"{event.get('id')}@{event.get('createdAt')}"
        if key in keys:
            continue
        keys.add(key)
        found.append((key, event['type'], account, data.get('command')))
    return found, dropped


def changes(found, groups_of):
    """The alerts the events ask for: a sorted list of (kind, mailbox JMAP ID), each once; new mail in a mailbox
    wins over a change of it. `groups_of(mailbox)` gives the shared group mailboxes a change by that account should
    refresh (see `shared_groups`)."""
    alerts = {}
    for _, kind, account, _ in found:
        mailbox = jmap_id(account)
        if kind == INGEST:
            alerts[mailbox] = NEW_MAIL
            continue
        for target in [mailbox, *groups_of(mailbox)]:
            alerts.setdefault(target, READ)
    return sorted((kind, mailbox) for mailbox, kind in alerts.items())


def owners(accounts, logins):
    """Who reaches each mailbox: {mailbox JMAP ID: sorted ERP users}, every listed account included (an empty list
    for one nobody reaches, so it is not looked up again at every event).

    `accounts`: the mail server's accounts (`id`, `@type` User or Group, `name`, `emailAddress`, `memberGroupIds`).
    `logins`: {ERP user: the mail login they sign in as} (a person's login may be a shared account). A person reaches
    the account they sign in as and every group account that account is a member of."""
    by_login = {}
    for user, login in (logins or {}).items():
        if user and login:
            by_login.setdefault(str(login).strip().lower(), set()).add(user)
    reach = {}
    for row in accounts or []:
        if not isinstance(row, dict) or not row.get('id'):
            continue
        reach.setdefault(row['id'], set())
        names = {str(row.get(k)).strip().lower() for k in ('name', 'emailAddress') if row.get(k)}
        people = set().union(*(by_login.get(name, set()) for name in names)) if names else set()
        reach[row['id']].update(people)
        for group, member in (row.get('memberGroupIds') or {}).items():
            if member:
                reach.setdefault(group, set()).update(people)
    return {mailbox: sorted(people) for mailbox, people in reach.items()}


def groups(accounts):
    """{account JMAP ID: the group accounts it is a member of}."""
    return {row['id']: sorted(g for g, member in (row.get('memberGroupIds') or {}).items() if member)
            for row in accounts or [] if isinstance(row, dict) and row.get('id')}


def shared_groups(accounts, max_members):
    """{account JMAP ID: its group mailboxes with at most `max_members` members}. A change by one person refreshes
    the phones of everyone in those groups (the event does not say which mailbox changed); a larger group (a whole
    department, a distribution list) is left out, so one click does not wake hundreds of phones."""
    member_of = groups(accounts)
    size = {}
    for groups_of_one in member_of.values():
        for group in groups_of_one:
            size[group] = size.get(group, 0) + 1
    return {account: [g for g in gs if size.get(g, 0) <= max_members] for account, gs in member_of.items()}


def logins_by_address(users, mapped=None):
    """The login table for enabled ERP users only: the private `cloud_mail_logins` ({ERP user: login}) where it names
    one of them; otherwise a person's login is their own address. A row for anyone else is ignored."""
    allowed = {u for u in users or [] if u and '@' in u}
    table = {u: u for u in allowed}
    table.update({u: login for u, login in (mapped or {}).items() if u in allowed and login})
    return table


def sound(kind, in_day, quiet_at_night=True, recently_sounded=False):
    """How the phone announces it: new mail with the normal sound during the day window, silently outside it when the
    admin keeps mail quiet at night, and silently again within the sound interval of the last sounding alert for that
    mailbox; a `read` is always silent."""
    if kind == READ or recently_sounded:
        return 'silent'
    return 'normal' if in_day or not quiet_at_night else 'silent'
