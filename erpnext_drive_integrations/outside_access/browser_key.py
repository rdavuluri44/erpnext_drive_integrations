"""The one browser of an outside reader's own laptop (P415): a second key, beside the passkey.

An Apple passkey is copied to every Apple device of its owner. So the first browser that opens the mail's link makes a key it cannot hand out (WebCrypto,
not extractable, kept in the browser: `public/outside-key.js`), and only then gets the sign-in service's own link, which lives a quarter of an hour. From
then on two things are asked of that key:

1. **every sign-in**: `hold` keeps the verified sign-in without a session until the page brings a signature of its one challenge (`prove`);
2. **every call that reads**: `signed`, asked by the door (guards.request). The signature covers the call, its body, a moment and a word used once.

The moment is the server's: a clock that is wrong on the laptop keeps nobody out. The page starts from the time a refusal tells it (`outside_time`).
One record for each person (`Outside Access Browser`), so a later access that joins keeps the browser as it keeps the passkey. Another browser, a new
laptop or cleared data needs a new link, after a new yes of an administrator (service.invite_again).

On a computer of ours nothing stays, so there is no browser to know again: each sign-in makes a new key, and the computer proves itself beside it
(`our_computers.py`). The session keeps that key (`office:` and its public half) and ends when nothing was read for `outside_idle_minutes`.

**What this does not close:** somebody who runs programs on that very laptop can use the key there, though not take it away; and whoever reads the mail first, and
opens it first, is the first browser. Written with AI assistance (Claude).
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
from urllib.parse import urlsplit

import frappe
from frappe.rate_limiter import rate_limit

from erpnext_drive_integrations.outside_access import guards, readers, rules, texts

PREFIX = 'unformat-outside-browser-1'
HELD, COOKIE = 'outside-sign-in', '__Secure-cloud_outside_check'
HEADER = 'X-Outside-Proof'
START = '/outside-start'
SCRIPT = '/assets/erpnext_drive_integrations/outside-key.js?v=20261229b'
STILL = '/api/method/' + guards.API + 'still'      # the page asks it by itself, so it keeps no session awake
SLACK = 60                      # seconds a signed call may be old or early
OFFICE = 'office:'              # before the public key in a session's `bound`: a computer of ours
SIGNS, LENGTH = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789', 10       # of a code; none that looks like another
SECRET, ONCE = re.compile(r'[0-9a-f]{64}'), re.compile(r'[0-9a-f]{32}')


def _hash(value):
    return hashlib.sha256(value if isinstance(value, bytes) else value.encode()).hexdigest()


def origin():
    """This site's own address from its configuration, never the request's."""
    parts = urlsplit(str(frappe.conf.get('host_name') or ''))
    if parts.scheme != 'https' or not parts.hostname:
        raise frappe.AuthenticationError('outside_not_known')
    return f'https://{parts.netloc.lower()}'


def message(kind, *parts):
    """What the browser signs, as its JSON.stringify writes it: only plain signs and whole numbers go in."""
    return json.dumps([PREFIX, kind, origin(), *parts], separators=(',', ':')).encode('ascii')


def _bytes(value, length):
    try:
        found = base64.b64decode(value, validate=True) if isinstance(value, str) else b''
    except ValueError:
        return None
    return found if len(found) == length else None


def fits(key, signature, said):
    """Whether this public key (P-256, its 65 bytes) signed it."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    key, signature = _bytes(key, 65), _bytes(signature, 64)
    if key is None or signature is None:
        return False
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key).verify(
            utils.encode_dss_signature(int.from_bytes(signature[:32], 'big'), int.from_bytes(signature[32:], 'big')), said, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError):
        return False
    return True


# ---------- the record ----------

def _row(filters, lock=False):
    """As stored now. `lock`: until the next commit, so that of two browsers at once only one is the first."""
    (field, value), = filters.items()
    if not frappe.db.table_exists(rules.BROWSER):
        return None
    found = frappe.db.sql(f'SELECT `name`, `user`, `browser_key`, `link`, `link_until`, `code`, `code_until` FROM `tab{rules.BROWSER}` WHERE `{field}`=%s' + ' FOR UPDATE' * lock, (value,), as_dict=True)
    return found[0] if len(found) == 1 else None


def new_link(user, until):
    """The address for the mail. Whatever browser counted before does not any more. The secret stands behind the #, which no browser sends to a server,
    and is kept here only as a hash."""
    secret = secrets.token_hex(32)
    _keep(user, {'link': _hash(secret), 'link_until': int(until), 'browser_key': None, 'made_at': None})
    return f'{origin()}{START}#{secret}'


def new_code(user, until):
    """The code for our computers, as it stands in the mail. An older one is worth nothing any more. Kept as a hash with a secret of this site: ten signs could be
    tried out by whoever holds a copy of the record."""
    code = ''.join(secrets.choice(SIGNS) for _ in range(LENGTH))
    _keep(user, {'code': code_hash(code), 'code_until': int(until)})
    return f'{code[:5]}-{code[5:]}'


def code_hash(code):
    from erpnext_drive_integrations.custom_hr import ownership
    return hmac.new(ownership.secret('outside-code').encode(), code.encode(), hashlib.sha256).hexdigest()


def _keep(user, values):
    user = user.lower()
    row = _row({'user': user}, lock=True)
    if row:
        frappe.db.set_value(rules.BROWSER, row['name'], values, update_modified=False)
    else:
        doc = frappe.get_doc({'doctype': rules.BROWSER, 'user': user, **values})
        doc.flags.outside_access = True
        doc.insert(ignore_permissions=True)


def forget(user):
    """After the end, and before a new yes: no browser, no link and no code counts."""
    row = _row({'user': user.lower()}, lock=True)
    if row:
        frappe.db.set_value(rules.BROWSER, row['name'], {'link': None, 'link_until': 0, 'browser_key': None, 'made_at': None, 'code': None, 'code_until': 0}, update_modified=False)


# ---------- the first time ----------

@frappe.whitelist(allow_guest=True, methods=['POST'])
@rate_limit(limit=60, seconds=3600)
def start(secret=None, key=None, signature=None):
    """The mail's link was opened: this browser's key is kept if it is the first, and the sign-in service's own link is the answer. The same browser may come
    again while the mail's link lives and no passkey was made with it."""
    if not isinstance(secret, str) or not SECRET.fullmatch(secret):
        guards.refuse('outside_link_over')
    link = _hash(secret)
    row = _row({'link': link}, lock=True)
    if not row or int(row['link_until'] or 0) <= readers.clock():
        guards.refuse('outside_link_over')
    from erpnext_drive_integrations.outside_access import service
    if 'laptop' not in (service._next(row['user']) or {'ways': ()})['ways']:
        guards.refuse('outside_ended')
    if not fits(key, signature, message('first', link)):
        guards.refuse('outside_closed')
    if row['browser_key'] and row['browser_key'] != key:
        guards.refuse('outside_other_browser')
    if not row['browser_key']:
        frappe.db.set_value(rules.BROWSER, row['name'], {'browser_key': key, 'made_at': readers.clock()}, update_modified=False)
    frappe.db.commit()                  # it stays the first also when the sign-in service does not answer now
    try:
        return {'url': service._signin().invite(row['user'], 'laptop')}
    except Exception as error:  # noqa: BLE001 - the link itself is written nowhere
        if getattr(error, 'code', None) == 'has_key':
            guards.refuse('outside_link_over')
        frappe.log_error(title='P415: the sign-in service made no link for an outside reader')
        guards.refuse('signin_service_unavailable')


# ---------- every sign-in ----------

def hold(email, info, claims, way):
    """The sign-in waits, without a session, for this browser's signature. Ends the request with the page that asks for it."""
    from erpnext_drive_integrations.portal import browser_block, sso
    from erpnext_drive_integrations.private_network import once
    challenge = secrets.token_hex(32)
    sso.cookie(COOKIE, once.keep(HELD, {'email': email, 'info': info, 'claims': claims, 'way': way, 'challenge': challenge,
                                        'reset': bool(frappe.flags.get('cloud_reset_local_browser'))}), max_age=once.SECONDS)
    data = getattr(frappe.session, 'data', None) or {}
    browser_block.answer(page(challenge, data.get('csrf_token') or '', claims['unformat_outside']['place']), 200)


def page(challenge, csrf, place='laptop'):
    from erpnext_drive_integrations.portal import browser_block
    data = json.dumps({'challenge': challenge, 'csrf': csrf, 'place': place, 'action': '/api/method/erpnext_drive_integrations.outside_access.browser_key.prove'}).replace('<', '\\u003c')
    return browser_block.page_of('', hidden=True, script=f'<script src="{SCRIPT}"></script><script>outsideKey.signIn({data})</script>')


@frappe.whitelist(allow_guest=True, methods=['POST'])
def prove(challenge=None, signature=None, key=None, computer=None, **_):
    """The held sign-in's page brings the signature: signed in, or refused. Used once either way. On a computer of ours it brings the key it just made, and the
    computer's own proof."""
    from erpnext_drive_integrations.portal import browser_block, outside_signin, sso
    from erpnext_drive_integrations.private_network import once
    raw = frappe.request.cookies.get(COOKIE, '')
    if raw:
        sso.cookie(COOKIE, '', max_age=0)
    kept = once.take(HELD, raw)
    if not kept or challenge != kept['challenge']:
        raise frappe.AuthenticationError('Your sign-in attempt is invalid or expired')
    row, code, way = _row({'user': kept['email']}), None, kept['way']
    office = kept['claims']['unformat_outside']['place'] == 'office'
    if office:
        from erpnext_drive_integrations.outside_access import our_computers
        name, way = our_computers.proven(challenge, computer) or (None, None)
        # The gate says which kind of computer it is, the proof which one: both must agree.
        if not name or (kept['claims'].get(browser_block.GATE_CLAIM) is True) != (way == browser_block.THIN):
            code = our_computers.unproven(computer)
    else:
        key = row and row['browser_key']
    if not code and (not row or not key or not fits(key, signature, message('signin', challenge))):
        code = 'outside_failed' if office else 'outside_other_browser'
    if code:
        browser_block.refused(kept, code)
        mine = readers.reader(kept['email'])
        if mine:
            guards.refused(mine, 'signin:' + _hash(kept['email'])[:16], 'sign-in', code)
        frappe.local.response['code'] = code
        browser_block.answer(browser_block.page_of(texts.text(code)), 403)
    frappe.flags.cloud_reset_local_browser = kept['reset']
    outside_signin.check(kept['email'], kept['claims'], kept['way'])    # again: it may have been stopped meanwhile
    sso.ensure_app_user(kept['email'], kept['info'], kept['claims'])
    sso.complete_signin(kept['email'], kept['info'], kept['claims'], guards.READ, way)
    session = sso.digest(frappe.session.sid)
    with sso.registry() as db:
        db.execute('UPDATE sessions SET bound=? WHERE site=? AND hash=?', (OFFICE + key if office else _hash(key), frappe.local.site, session))
    if office:
        _busy(session)
    part = 'code' if office else 'link'
    if row.get(part) and (_row({'user': kept['email']}, lock=True) or {}).get(part) == row[part]:       # not one that was made meanwhile
        frappe.db.set_value(rules.BROWSER, row['name'], {part: None, part + '_until': 0}, update_modified=False)      # it has done its work


# ---------- every call ----------

def signed(record, path):
    """None: this call comes from the browser of this session's sign-in, now, and for the first time. Else the code of the refusal."""
    row = _row({'user': str(record['user']).lower()})
    bound = (record['bound'] if 'bound' in record.keys() else None) or ''
    office = bound.startswith(OFFICE)
    key = bound[len(OFFICE):] if office else row and row['browser_key']
    if not bound or not row or not key or not (frappe.cache.get_value(_idle(record['hash'])) if office else _hash(key) == bound):
        return 'outside_sign_in_again'
    if ('office' if office else 'laptop') not in (readers.reader(record['user']) or {'ways': ()})['ways']:
        return 'outside_sign_in_again'          # an access that joined the one before no longer has this place
    request = frappe.request
    # The signature covers the body as it came. So nothing may be said beside it: not in the address, not as a form.
    if request.query_string or request.mimetype != 'application/json':
        return 'outside_closed'
    at, word, signature = ((frappe.get_request_header(HEADER) or '').split('.') + ['', '', ''])[:3]
    if not re.fullmatch(r'[0-9]{1,12}', at) or not ONCE.fullmatch(word):
        return 'outside_other_browser'
    now = readers.clock()
    if abs(now - int(at)) > SLACK:
        frappe.local.response['outside_time'] = now
        return 'outside_time'
    if not fits(key, signature, message('call', path, int(at), word, _hash(request.get_data()))):
        return 'outside_other_browser'
    if not frappe.cache.set(frappe.cache.make_key(f'p415:call:{_hash(bound)[:16]}:{word}'), 1, ex=4 * SLACK, nx=True):
        return 'outside_closed'
    if office and path != STILL:
        _busy(record['hash'])
    return None


def _idle(session):
    return f'p415:busy:{session}'


def _busy(session):
    """A session on a computer of ours goes on while somebody reads; without this mark it is over."""
    frappe.cache.set_value(_idle(session), 1, expires_in_sec=60 * readers.setting('outside_idle_minutes'))
