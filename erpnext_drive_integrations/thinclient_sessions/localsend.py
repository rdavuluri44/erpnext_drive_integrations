"""The LocalSend transfer record's plain rules (P311; owner, 20 December 2026: "LS: server need to keep a track of who
sent whom and what"; on the record: "copy not requried", "only admin", then "go, add it to this build").

Each thin client reports every LocalSend send and receive of the person signed in there, as it happens: the time, who
sent it, to whom, the file (name, size, SHA-256 fingerprint), the result, and where the receiver's copy was saved in
Drive. Never a copy of the file. Transfers between two devices that are not ours are not seen.

The report carries the ticket the ERP signed for that person's Work session on that thin client (thinclient_sessions,
P236): the ticket alone says who and which thin client; a report naming anyone else is refused. Every report has its
own id, made by the thin client: sending it again changes nothing. No Frappe here; unit-tested.

Written with AI assistance (Claude).
"""
import hashlib
import hmac
import ipaddress
import json
import re
import unicodedata

from erpnext_drive_integrations.thinclient_sessions import rules

DIRECTIONS = {'sent': 'Sent', 'received': 'Received'}
# The thin client's result -> the record's (the owner's table: sent, accepted, declined, cancelled, failed, virus found)
# Offers refused before the person is asked are recorded too (coordinator, 20 December 2026, on the owner's "who sent
# whom and what"), with the file's name and size from the offer and no fingerprint.
REFUSED = {'refused-type': 'refused: type not allowed', 'refused-size': 'refused: too large',
           'refused-busy': 'refused: busy', 'refused-off': 'refused: receiving off',
           'refused-outside': 'refused: outside the organization', 'refused-signed-out': 'refused: nobody signed in'}
RESULTS = {'sent': 'sent', 'accepted': 'accepted', 'declined': 'declined', 'cancelled': 'cancelled',
           'failed': 'failed', 'virus': 'virus found', **REFUSED}
RESULTS_BY_DIRECTION = {'sent': ('sent', 'declined', 'cancelled', 'failed'),
                        'received': ('accepted', 'declined', 'cancelled', 'failed', 'virus', *REFUSED)}
EVENT_ID = re.compile(r'^[0-9a-f]{32}$')
SHA256 = re.compile(r'^[0-9a-f]{64}$')
FINGERPRINT = re.compile(r'^[0-9A-Za-z+/=_-]{1,128}$')
ADDRESS = re.compile(r'^[0-9A-Fa-f.:\[\]]{2,45}$')
CONTROL = re.compile(r'[\x00-\x1f\x7f]')
NAME_MAX = 255
ALIAS_MAX = 80
FULL_NAME_MAX = 120
DETAIL_MAX = 200
DRIVE_PATH_MAX = 400
DRIVE_LINK_MAX = 500
SIZE_MAX = 100 * 1024 * 1024 * 1024       # far above any LocalSend limit (localsend.max_mb is at most 100 MB)
AFTER_SESSION_SECONDS = 1800             # a report may come from up to 30 minutes after its session's recorded end
BEFORE_SESSION_SECONDS = 86400           # ... and from up to a day before its start (the thin client's clock)
CLOCK_AHEAD_SECONDS = 120
VERIFIED = '✓'                      # ✓ (our own: a colleague on one of our thin clients)
UNVERIFIED = '?'


# P198: a Windows client's reports. Its ticket is signed with a key of its own, so nothing else that takes a thin
# client's ticket (the session log, Personal, the blocked web addresses) takes this one.
WINDOWS_DOMAIN = b'desktop-client-localsend-ticket-v1'
WINDOWS_TICKET_SECONDS = 3600            # the Desk asks for a new one every 30 minutes
WINDOWS_DEVICE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9-]{0,62}$')
WINDOWS_LABEL = 'Windows client '        # with its space it can never be a thin client's name (rules.DEVICE)
SESSION_KEY = re.compile(r'^[0-9a-f]{64}$')


class Refused(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _text(value, limit):
    if value is None:
        return ''
    if not isinstance(value, str):
        raise Refused('ls_bad_request', 'a text value is not text')
    return CONTROL.sub('', value).strip()[:limit]


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _flag(value):
    return value is True or value in (1, '1', 'true')


def alias_shown(alias):
    # P198: a name a device gives itself never brings a tick of its own (symbols and invisible characters go)
    alias = ''.join(c for c in _text(alias, ALIAS_MAX) if unicodedata.category(c) not in ('So', 'Cf') and c not in '√\ufe0f').strip()
    return alias if alias.startswith('LS_') else 'LS_' + alias if alias else 'LS_?'


def party(name, verified, where):
    """As the owner's table shows a side: "Ravi Kumar ✓ (thinclient-a1b2c3)" or "LS_john ? (192.168.1.20)"."""
    mark = VERIFIED if verified else UNVERIFIED
    return f'{name} {mark}' + (f' ({where})' if where else '')


def check(data, claim):
    """A report from a thin client, checked against its ticket's claim (thinclient_sessions.rules.read_ticket: s the
    session, u the person, p the profile, d the thin client). Returns the record's values; raises Refused."""
    if not isinstance(data, dict):
        raise Refused('ls_bad_request', 'not a report')
    if claim.get('p') != 'work':
        raise Refused('ls_not_work', 'LocalSend runs only in a Work session', 403)
    user, device = data.get('user'), data.get('device')
    if user not in (None, '') and user != claim['u']:
        raise Refused('ls_other_user', 'a report names someone other than the ticket\'s person', 403)
    if device not in (None, '') and device != claim['d']:
        raise Refused('ls_other_device', 'a report names a thin client other than the ticket\'s', 403)
    event_id = data.get('id')
    if not isinstance(event_id, str) or not EVENT_ID.match(event_id):
        raise Refused('ls_bad_request', 'id must be 32 lower-case hex digits')
    direction = data.get('direction')
    if direction not in DIRECTIONS:
        raise Refused('ls_bad_request', 'direction must be sent or received')
    result = data.get('result')
    if result not in RESULTS_BY_DIRECTION[direction]:
        raise Refused('ls_bad_request', 'result must be one of ' + ', '.join(RESULTS_BY_DIRECTION[direction]))
    at = _number(data.get('at'))
    if at is None or at <= 0:
        raise Refused('ls_bad_request', 'at must be a whole number of seconds')
    name = _text(data.get('file_name'), NAME_MAX)
    if not name:
        raise Refused('ls_bad_request', 'file_name is needed')
    size = _number(data.get('file_size'))
    if size is None or not 0 <= size <= SIZE_MAX:
        raise Refused('ls_bad_request', 'file_size must be a whole number of bytes')
    sha = _text(data.get('sha256'), 64).lower()
    if sha and not SHA256.match(sha):
        raise Refused('ls_bad_request', 'sha256 must be 64 hex digits')
    address = _text(data.get('peer_address'), 45)
    if address and not ADDRESS.match(address):
        raise Refused('ls_bad_request', 'peer_address is not an address')
    fingerprint = _text(data.get('peer_fingerprint'), 128)
    if fingerprint and not FINGERPRINT.match(fingerprint):
        raise Refused('ls_bad_request', 'peer_fingerprint is not a fingerprint')
    verified = _flag(data.get('peer_verified'))
    peer_full = _text(data.get('peer_full_name'), FULL_NAME_MAX) if verified else ''
    drive_path = drive_link = ''
    if direction == 'received' and result == 'accepted':
        drive_path = _text(data.get('drive_path'), DRIVE_PATH_MAX)
        drive_link = _text(data.get('drive_link'), DRIVE_LINK_MAX)
        if drive_link and not drive_link.startswith('https://'):
            raise Refused('ls_bad_request', 'drive_link must be an https address')
    return {'id': event_id, 'direction': direction, 'result': result, 'at': at, 'file_name': name,
            'file_size': size, 'sha256': sha, 'detail': _text(data.get('detail'), DETAIL_MAX),
            'peer_alias': alias_shown(data.get('peer_alias')), 'peer_address': address,
            'peer_fingerprint': fingerprint, 'peer_verified': verified and bool(peer_full), 'peer_full_name': peer_full,
            'drive_path': drive_path, 'drive_link': drive_link}


def when(at, session, now):
    """The report's time, checked against its session (a dict with started and ended, unix seconds, or None when the
    session's row is gone): a ticket of a session that ended long ago cannot add transfers after it. The time is held
    back to the server's clock plus two minutes."""
    at = min(at, now + CLOCK_AHEAD_SECONDS)
    if session:
        started, ended = session.get('started'), session.get('ended')
        if started is not None and at < started - BEFORE_SESSION_SECONDS:
            raise Refused('ls_outside_session', 'the transfer is from before this session', 403)
        if ended is not None and at > ended + AFTER_SESSION_SECONDS:
            raise Refused('ls_outside_session', 'the transfer is from after this session ended', 403)
    return at


def record(values, claim, full_name, at):
    """The record's fields: our side from the ticket, the other side from the report."""
    ours = party(full_name or claim['u'], True, claim['d'])
    theirs = party(values['peer_full_name'], True, values['peer_address']) if values['peer_verified'] else \
        party(values['peer_alias'], False, values['peer_address'])
    sent = values['direction'] == 'sent'
    return {'transfer_id': values['id'], 'direction': DIRECTIONS[values['direction']],
            'result': RESULTS[values['result']], 'user': claim['u'], 'full_name': full_name or claim['u'],
            'device': claim['d'], 'session': claim['s'], 'from_party': ours if sent else theirs,
            'to_party': theirs if sent else ours, 'other_alias': values['peer_alias'],
            'other_full_name': values['peer_full_name'], 'other_verified': 1 if values['peer_verified'] else 0,
            'other_address': values['peer_address'], 'other_fingerprint': values['peer_fingerprint'],
            'file_name': values['file_name'], 'file_size': values['file_size'], 'sha256': values['sha256'],
            'detail': values['detail'], 'drive_path': values['drive_path'], 'drive_link': values['drive_link'],
            'at': at}


# ---------- P198: the Windows client ----------

def windows_key(secret):
    raw = secret.encode('utf-8') if isinstance(secret, str) else bytes(secret)
    return hmac.new(raw, WINDOWS_DOMAIN, hashlib.sha256).digest()


def windows_ticket(key, session_key, user, device, now):
    """A ticket for transfer reports only: who (the server's session), which sign-in (`k`, the registry's key of it) and
    the PC's name as the PC gives it. The same form as a thin client's ticket, another key."""
    if not isinstance(device, str) or not WINDOWS_DEVICE.match(device):
        raise Refused('ls_bad_request', 'device is not a computer name')
    body = rules._b64(json.dumps({'d': device, 'k': session_key, 't': int(now), 'u': user}, separators=(',', ':'),
                                 sort_keys=True).encode('utf-8'))
    return 'v1.' + body + '.' + rules._b64(hmac.new(key, b'v1.' + body.encode('ascii'), hashlib.sha256).digest())


def read_windows_ticket(key, ticket, now):
    """The claim of a Windows client's ticket (as `check` takes it, with `k`), or None when it is not one."""
    try:
        if not isinstance(ticket, str) or len(ticket) > 2048:
            return None
        version, body, mac = ticket.split('.')
        want = hmac.new(key, b'v1.' + body.encode('ascii'), hashlib.sha256).digest()
        if version != 'v1' or not hmac.compare_digest(rules._unb64(mac), want):
            return None
        data = json.loads(rules._unb64(body).decode('utf-8'))
    except (ValueError, TypeError):
        return None
    if not now - WINDOWS_TICKET_SECONDS <= data['t'] <= now + rules.TICKET_FUTURE_SECONDS:
        raise Refused('tc_old_ticket', 'the ticket is too old; ask for a new one', 403)
    return {'s': hmac.new(key, data['k'].encode('ascii'), hashlib.sha256).hexdigest()[:32], 'u': data['u'], 'p': 'work',
            'd': data['d'], 'k': data['k']}


# The ERP vouches for who sits at an address (integrations/desktop-client/CONTRACT.md, section 2): a random statement,
# kept here only as its SHA-256 with the person, the computer sign-in and the address it was made for.
STATEMENT = re.compile(r'^[A-Za-z0-9_-]{16,128}$')
STATEMENT_SECONDS = 600          # good for this long, and only while that sign-in stands
STATEMENT_KEPT_SECONDS = 7200    # kept this long, so a transfer's report that comes later can still be checked
STATEMENT_CLOCK_SECONDS = 120    # a PC's clock may be this far off in a report's time
PRIVATE_NETS = (ipaddress.ip_network('100.64.0.0/10'), ipaddress.ip_network('fd7a:115c:a1e0::/48'))


def private_address(value):
    """An address of the private network in its one written form, else None."""
    try:
        address = ipaddress.ip_address(value) if isinstance(value, str) and len(value) <= 45 else None
    except ValueError:
        return None
    return str(address) if address and any(address in net for net in PRIVATE_NETS) else None


def statement_key(statement):
    """Where a statement is kept, or None for anything that is not one."""
    if not isinstance(statement, str) or not STATEMENT.match(statement) or statement.endswith('\n'):
        return None
    return hashlib.sha256(b'localsend-statement-v1:' + statement.encode('ascii')).hexdigest()


def statement_fits(kept, address, now, at=None):
    """Whether a kept statement was made for exactly this address and is good now, or (at: a transfer's own time as its
    report gives it) was good then."""
    wanted = private_address(address)
    if not isinstance(kept, dict) or not wanted or kept.get('address') != wanted:
        return False
    if at is None:
        return 0 <= now - kept['made'] < STATEMENT_SECONDS
    slack = STATEMENT_CLOCK_SECONDS
    return at <= now + slack and kept['made'] - slack <= at <= kept['made'] + STATEMENT_SECONDS + slack


def vouched(values, full_name):
    """The report's values with the other person as the ERP itself knows them."""
    return dict(values, peer_verified=True, peer_full_name=full_name)


def from_windows(values, claim):
    """(values, claim) as they are recorded. The person has this PC in their own hands, unlike a thin client, so what
    only the PC says proves nothing: the other side is never marked as verified and no Drive address is kept."""
    return (dict(values, peer_verified=False, peer_full_name='', drive_path='', drive_link=''),
            dict(claim, d=WINDOWS_LABEL + claim['d']))


def same_reporter(existing, claim):
    """A report sent again (the same id) is the same thin client's and person's; anyone else's is refused."""
    return existing.get('user') == claim['u'] and existing.get('device') == claim['d']


def purge_before(now, retention_days, default, low, high):
    days = _number(retention_days)
    days = days if days is not None and low <= days <= high else default
    return now - days * 86400
