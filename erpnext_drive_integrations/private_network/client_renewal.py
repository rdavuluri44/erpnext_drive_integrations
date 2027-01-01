"""The renewal of a Windows client's approval, the ERP's side (P198; integrations/desktop-client/CONTRACT.md, section 8):
an approval lasts the approval service's days; while its person signs in there with a passkey, it is renewed without an
administrator. The sign-in itself must be recent (`_recent`): by the token's own time, not by how long the ERP has been open.

What proves the device: a signing key the client's node made, in the PC's security chip (ECDSA P-256) or, on a PC without
a usable one, kept by Windows for its user (Ed25519). Which one is recorded; that a key is in a chip is the client's own word.
The key of an approval is never replaced: another one needs the administrator again. Its public half comes with every waiting message
and is kept here only when an administrator approved that very request (`remember`). Each renewal signs a fresh random
challenge, given to one person's one sign-in, used once, good for two minutes, together with this site's own address.
The private address of a request proves nothing here: it depends on the proxies, and it can pass to another device.

Whose client it is: the administrator approves a device, not a person, so the first person who signs in with a passkey
on it after an approval and passes the proof is its person. Another person on the same Windows account works there as
before, renews nothing (`other_person`) and changes nothing. A new approval starts over.

Never by itself: a client the administrator removed or ended (`ended`: its record goes first, under the approval's own
lock, because the control server would bring an ended device back when its date is moved on), one that ran out, and one
whose person's account is switched off. "With a passkey" is what the verified ID token says of the sign-in
(its claim `unformat_login`, `sso.signed_in_by_passkey`); which passkeys count is the sign-in service's rule. When it does not say, nothing is renewed.

Every change is an Activity Log row. Written with AI assistance (Claude).
"""
import contextlib
import datetime
import hashlib
import json
import re
import secrets
from urllib.parse import urlsplit

import frappe

from erpnext_drive_integrations.private_network import thinclient_approval as rules

RECORD = 'Windows Client'
CHALLENGES = 'p198:renewal-challenge:'
COUNTS = 'p198:renewal-count:'
CHALLENGE = re.compile(r'[0-9a-f]{64}')
SIGNATURE = re.compile(r'[0-9a-f]{128}')
CHALLENGE_SECONDS = 120
CHALLENGES_PER_HOUR = 20      # a person's Desk asks at its start and then every few hours
SIGN_IN_DAYS = 30            # the passkey sign-in is at most this old, and never older than the approval's own period
CLOCK_SECONDS = 120          # the sign-in service's clock may be this far ahead
AGAIN_HOURS = 24              # a client is renewed at most once in this time
LOCK = 'p234-thinclient-approval'   # the approval's own lock (waiting.LOCK)
LOCK_SECONDS = 30
LOG_SUBJECT = 'Windows client renewal'
GONE = ('unknown_node', 'not_a_desktop_client', 'node_expired', 'key_changed')   # the service's answers after which only an admin helps


def _now():
    from frappe.utils import now_datetime
    return now_datetime()


def _log(result, name, ok, detail=None):
    frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{LOG_SUBJECT}: {result}: {name or "-"}'[:140],
                    'status': 'Success' if ok else 'Failed', 'user': frappe.session.user, 'operation': '',
                    'content': json.dumps(detail or {}, sort_keys=True)[:2000]}).insert(ignore_permissions=True)


def _no(code):
    return {'ok': False, 'code': code}


@contextlib.contextmanager
def _locked(seconds=LOCK_SECONDS, name=LOCK):
    """The approval's lock (or another by its name); answers False when it is not free in time. What is read under it is read anew (the request's
    transaction would still show how it was before the wait), and what is written is committed before the lock is free."""
    got = bool(frappe.db.sql('SELECT GET_LOCK(%s, %s)', (name, seconds))[0][0])
    try:
        if got:
            frappe.db.commit()
        yield got
        if got:
            frappe.db.commit()
    except BaseException:
        if got:
            frappe.db.rollback()
        raise
    finally:
        if got:
            frappe.db.sql('SELECT RELEASE_LOCK(%s)', (name,))


def _drop(filters, why, detail=None):
    for row in frappe.get_all(RECORD, filters=filters, fields=['name', 'node_name', 'node_id', 'person', 'renew_key']):
        frappe.delete_doc(RECORD, row['name'], ignore_permissions=True, force=True)
        _log(why, row['node_name'], True, {'node_id': row['node_id'], 'person': row['person'] or '',
                                           'key_before': rules.key_kind(row['renew_key']), **(detail or {})})


def remember(entry, result):
    """An administrator just approved this waiting Windows client (under the lock): what its renewals need, for a person
    not yet known. A client without a signing key, or with two, is approved and never renewed."""
    try:
        kind = rules.key_kind(entry.get('renew_key'))
        _drop({'machine_key': entry['machine_key']}, 'approved again', {'key': kind})
        if entry.get('renew_key'):
            frappe.get_doc({'doctype': RECORD, 'machine_key': entry['machine_key'], 'node_name': result['name'],
                            'node_id': result['node_id'], 'renew_key': entry['renew_key'], 'key_kind': kind, 'pc_name': str(entry.get('device') or '')[:rules.DEVICE_MAX], 'until': result['until'] or None,
                            'period_days': _period(result['until']),
                            'approved_by': frappe.session.user, 'approved_on': _now()}).insert(ignore_permissions=True)
    except Exception:  # noqa: BLE001 - the approval is done and stands; without the record it is approved again later
        frappe.log_error(title='Windows client renewal: the approval was not recorded')


@contextlib.contextmanager
def ended(node_id, name):
    """Around an administrator's removal or ending of a device: a Windows client's record goes first and for good, and no
    renewal runs meanwhile."""
    if not rules.is_desktop(name) and not frappe.db.exists(RECORD, {'node_id': node_id}):
        yield
        return
    with _locked() as got:
        if not got:
            frappe.throw('Another approval is being carried out. Try again in a moment.')
        _drop({'node_id': node_id}, 'ended by the administrator')
        frappe.db.commit()      # before the device: it stays gone, also when the control server does not answer
        yield


def key_kinds():
    """{device id: where its signing key is, as the client says} of the approved Windows clients, for the administrator's list."""
    return {row['node_id']: rules.key_kind(row['renew_key'])
            for row in frappe.get_all(RECORD, fields=['node_id', 'renew_key'], limit_page_length=0)}


def site_origin():
    """This site's own address from its configuration, as the client's node signs it; never the request's."""
    parts = urlsplit(str(frappe.conf.get('host_name') or ''))
    if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password:
        return None
    return f'https://{parts.netloc.lower()}'


def message(origin, challenge, machine_key, name):
    return '\n'.join(('wc-renew-v1', origin, challenge, machine_key, name)).encode('utf-8')


def signed(public, signature, text):
    """Whether the key (a public half in one of the forms of `rules.RENEW_KEY`) signed text: 64 bytes as hex, for P-256 the
    numbers r and s over the text's SHA-256."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    if not isinstance(signature, str) or not SIGNATURE.fullmatch(signature) \
            or not isinstance(public, str) or not rules.RENEW_KEY.fullmatch(public):
        return False
    raw = bytes.fromhex(signature)
    try:
        if public.startswith('p256:'):
            key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), bytes.fromhex(public[len('p256:'):]))
            key.verify(encode_dss_signature(int.from_bytes(raw[:32], 'big'), int.from_bytes(raw[32:], 'big')), text,
                       ec.ECDSA(hashes.SHA256()))
        else:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(public)).verify(raw, text)
        return True
    except (InvalidSignature, ValueError):
        return False


def _period(until):
    """The days of the period that just began, from its last day as the service names it (UTC); 0 when it cannot be read."""
    try:
        return max(0, (datetime.date.fromisoformat(str(until)) - _utc().date()).days)
    except ValueError:
        return 0


def _utc():
    return datetime.datetime.now(datetime.timezone.utc)


def _recent(days=SIGN_IN_DAYS):
    """Whether this request's passkey sign-in was made within these days; one without a time, or from the future, was not."""
    from erpnext_drive_integrations.portal import sso
    at = sso.passkey_signed_in_at()
    return at is not None and days > 0 and -CLOCK_SECONDS <= _utc().timestamp() - at <= min(days, SIGN_IN_DAYS) * 86400


def _within():
    key = frappe.cache.make_key(f'{COUNTS}{frappe.session.user}:{_utc():%Y%m%d%H}')
    count = frappe.cache.incr(key)
    if count == 1:
        frappe.cache.expire(key, 3700)
    return count <= CHALLENGES_PER_HOUR


def _who():
    """(this request's computer sign-in, why not): a live one, made with a passkey, of a person whose account is on."""
    from erpnext_drive_integrations.portal import sso
    user = frappe.session.user
    key = sso.computer_session() if user and user != 'Guest' else None
    if not key or not frappe.db.get_value('User', user, 'enabled'):
        return None, 'not_signed_in'
    if not sso.signed_in_by_passkey():
        return None, 'not_by_passkey'
    if not _recent():
        return None, 'sign_in_too_old'
    return key, None


def _service():
    try:
        config = rules.service_config(frappe.conf.get('cloud_thinclient_approval'))
    except rules.RuleError:
        config = None
    return rules.Service(config) if config else None


def _challenge_key(challenge):
    return CHALLENGES + hashlib.sha256(challenge.encode('ascii')).hexdigest()


@frappe.whitelist(methods=['POST'])
def challenge():
    """A random challenge for this person's sign-in, for the client's node to sign."""
    session, why = _who()
    if why:
        return _no(why)
    if not site_origin() or not _service():
        return _no('not_available')
    if not _within():
        return _no('too_many')
    value = secrets.token_hex(32)
    frappe.cache.set_value(_challenge_key(value), {'user': frappe.session.user, 'session': session},
                           expires_in_sec=CHALLENGE_SECONDS)
    return {'ok': True, 'challenge': value}


@frappe.whitelist(methods=['POST'])
def renew(challenge=None, machine_key=None, name=None, signature=None):  # noqa: A002 - the contract's names
    """The node's proof for a challenge of this very sign-in: the client is this person's, and its approval is moved on,
    at most once a day. Answers {ok} or {ok: false, code}; the Desk shows nothing either way."""
    session, why = _who()
    if why:
        return _no(why)
    if not isinstance(challenge, str) or not CHALLENGE.fullmatch(challenge):
        return _no('bad_challenge')
    with _locked(5) as got:
        if not got:
            return _no('busy')
        session, why = _who()                   # again: the wait may have changed it
        if why:
            return _no(why)
        key = _challenge_key(challenge)
        kept = frappe.cache.get_value(key)
        frappe.cache.delete_value(key)          # used up, whatever follows
        if not isinstance(kept, dict) or kept.get('user') != frappe.session.user or kept.get('session') != session:
            return _no('bad_challenge')
        return _renew(challenge, machine_key, name, signature)


def _renew(challenge_, machine_key, name, signature):
    user = frappe.session.user
    if not isinstance(machine_key, str) or not rules.MACHINE_KEY.fullmatch(machine_key) \
            or not frappe.db.exists(RECORD, machine_key):
        return _no('not_known')
    doc = frappe.get_doc(RECORD, machine_key)
    origin, service = site_origin(), _service()
    if not origin or not service:
        return _no('not_available')
    if name != doc.node_name or not signed(doc.renew_key, signature, message(origin, challenge_, doc.machine_key, doc.node_name)):
        _log('bad proof', doc.node_name, False, {'node_id': doc.node_id})
        return _no('bad_proof')
    if doc.person and doc.person != user:
        return _no('other_person')
    if not _recent(int(doc.period_days or 0)):
        return _no('sign_in_too_old')
    now, asked = _now(), _utc().replace(tzinfo=None)   # asked_on is in UTC: another time zone of the site shortens no day
    if doc.person and doc.asked_on and asked - _time(doc.asked_on) < datetime.timedelta(hours=AGAIN_HOURS):
        return {'ok': True, 'code': 'renewed_recently'}
    until = None
    try:
        until = service.renew_desktopclient(doc.node_id, doc.machine_key, doc.node_name, doc.renew_key)
    except rules.RuleError as error:
        if error.code in GONE:
            _drop({'name': doc.name}, error.code)
        if error.code != 'renewed_recently':
            return _no(error.code)
    first = not doc.person
    values = {'person': user, 'asked_on': asked}
    if until:
        values.update(until=until, renewed_on=now, period_days=_period(until))
    doc.db_set(values)
    if first:
        _log('its person', doc.node_name, True, {'node_id': doc.node_id, 'person': user})
    if until:
        _log('renewed', doc.node_name, True, {'node_id': doc.node_id, 'person': user, 'until': until})
    return {'ok': True} if until else {'ok': True, 'code': 'renewed_recently'}


def _time(value):
    return value if isinstance(value, datetime.datetime) else datetime.datetime.fromisoformat(str(value))
