"""An update approved on an administrator's phone, checked by the thin client (owner, 25 December 2026: "7= go, for TC
too"). The form is the update list v2 shared with the Windows client: integrations/desktop-client/CONTRACT.md section
11, fixed on 25 December 2026 (commit 82adc9185 of the Windows client's branch). This module is its second reader.

No signing key file of ours: an administrator approves each update on their phone with the fingerprint, once for all
PCs, and any one administrator is enough. The phone app already signs every admin change with the P-256 key in its
secure chip, over the exact request body (custom_hr.presence_rules, presence.require_signed_decision). The thin client
reads that signature again and works the text the phone showed out of the list by itself, so nobody between the phone
and the PC, our own ERP included, can make it take another list.

  - The phones that count are a list too ({"v":1,"product","channel","serial","prev","phones"}). The first one is built
    into the image (the owner's phone counts from the start); every later one names the one before it (prev, the
    SHA-256 of its bytes) and is approved by a phone of that one, so a new administrator's phone counts only after a
    phone that counts approved it. The thin client has its own lists of phones (product "thinclient"): a phone
    approved for the Windows client does not count here until it is approved for the thin client too.
  - An approval counts for 60 days. No list, a serial below one already taken, a broken chain, an unknown phone,
    another product or channel: nothing changes on the PC (but newer phones are kept), with a fixed code (CODES) in the
    log, never on a screen.

The published file (LIST_FILE, beside latest.json at the update address): "wc-update-v2", the envelope
{"chain":[...],"approval":{...}} and the update list, one LF between them. For the thin client the list's package is
latest.json itself (PACKAGE_NAME, its size and SHA-256) and its version is latest.json's short number (v1.N without
the v), so the stick keeps its list of files, its piece index and its delta updates as they are.

The check is behind a switch and is never the only one: in mode "key-and-phone" it runs after today's gpgv check, and
both must hold. A mode without the key is refused here on purpose, until the owner decides the move
(docs/guides/thin-clients.md, section 30). The switch is off unless one of two files is there:

  - APPROVAL_CONF, in the image (a build may carry it; none does). When it is there it wins.
  - APPROVAL_LATCH, on the PC's TC_DATA partition (owner's choice B, 25 December 2026): the image comes with the
    switch off; after the ERP release the first list of phones and the switch come in the signed settings
    (update.phone_approval, settings_switch). The first settings that validly switch it on write this file
    (settings_latch), and from then on it is one way: settings that leave the key out, switch it off or carry another
    first list change nothing (a journal line says so). Later lists of phones come only through the phone-signed
    chain. Whoever can write TC_DATA can delete the file (as they can drop kept links), never add a phone to it
    without the settings key.

Standard library only (the image has python3, no crypto package): ECDSA P-256 verification is written out below, for
verifying only (public keys, nothing secret). Written with AI assistance (Claude).
"""
import base64
import binascii
import datetime
import hashlib
import json
import math
import os
import re

# ---- The form (CONTRACT.md section 11, fixed 25 December 2026; change here, and only here) --------------------------
LIST_HEAD = b'wc-update-v2'
DECISION_HEAD = b'unformat-decision-v1\n'
APPROVAL_CALL = 'erpnext_drive_integrations.custom_hr.api.admin_setting_set'
APPROVAL_PAGE = 'desktop_updates'
KEY_RELEASE = 'release'
KEY_PHONES = 'phones'
LIST_V = 2
PHONES_V = 1
APPROVAL_SECONDS = 60 * 86400            # an approval counts for 60 days, whatever the list says
OFFSET_MAX = 86400                       # how far the phone's own clock may be from the server's
SERIAL_AHEAD = 86400                     # a serial is the clock's seconds: at most this far after the approval
CLOCK_LEEWAY = 86400                     # an approval or "issued" at most this far ahead of the PC's clock
BODY_MAX = 32768
SIGNED_MAX = 8192
PHONES_MAX = 20
CHAIN_MAX = 500
FILE_MAX = 2097152
CODE_LETTERS = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'   # Crockford's base32: no I, L, O or U
LIST_VERSION = re.compile(r'^(0|[1-9]\d{0,4})(\.(0|[1-9]\d{0,4})){1,3}$')
PACKAGE_BASE = r'[a-z0-9][a-z0-9._-]{0,80}'
CHANNEL = re.compile(r'^[a-z][a-z0-9-]{0,19}$')
SHA256 = re.compile(r'^[0-9a-f]{64}$')
DAY = re.compile(r'^\d{4}-\d\d-\d\d$')
PLAIN_TIME = re.compile(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')

# The fields of each JSON object, in the order they are written ("?" = only when it says something). An object counts
# only in exactly this form: written again from what was read, byte for byte (Go's encoding/json of the same structs).
_APPROVAL = (('body', 'str'), ('signed', 'str'), ('signature', 'str'))
_LINK = (('list', 'str'), ('approval', _APPROVAL))
SPECS = {
    'list': (('v', 'int'), ('product', 'str'), ('channel', 'str'), ('serial', 'int'), ('version', 'str'),
             ('issued', 'time'), ('expires', 'time'), ('too_old_after', 'str?'), ('paused', 'bool?'),
             ('paused_below', 'str?'), ('package', (('name', 'str'), ('size', 'int'), ('sha256', 'str')))),
    'phones': (('v', 'int'), ('product', 'str'), ('channel', 'str'), ('serial', 'int'), ('prev', 'str?'),
               ('phones', ['str'])),
    'envelope': (('chain', [_LINK]), ('approval', _APPROVAL)),
    'link': _LINK,
}

# ---- The thin client's own part ---------------------------------------------------------------------------------------
PRODUCT = 'thinclient'                   # always; no Windows client may be called so (CONTRACT.md section 11)
PACKAGE_NAME = 'latest.json'             # the list's package: the stick's own list of files
PACKAGE_MAX = 65536                      # latest.json is a few KB
LIST_FILE = 'latest.list'                # published beside latest.json, at the settings' update_url
SHORT = re.compile(r'^v(\d+\.\d+)( test)?$')   # latest.json's "short" (tcshort.py): v1.N, or v1.N test

# The switch. Off unless the image carries APPROVAL_CONF, or the signed settings switched it on once (APPROVAL_LATCH,
# on TC_DATA beside the kept links, so it survives a restart). Same form in both: {"mode", "channel", "trusted_phones"}.
APPROVAL_CONF = os.environ.get('THINCLIENT_UPDATE_APPROVAL', '/etc/thinclient/update-approval.json')
APPROVAL_LATCH = os.environ.get('THINCLIENT_UPDATE_APPROVAL_LATCH', os.path.join(
    os.environ.get('THINCLIENT_DATA', '/run/thinclient-data'), 'update-approval.json'))
PHONES_KEPT = os.environ.get('THINCLIENT_UPDATE_PHONES_KEPT', '/run/thinclient-data/update-phones.json')
MODES = ('off', 'key-and-phone')         # a mode without the key waits for the owner
# update.phone_approval in the signed settings: {"mode": "off"}, or {"mode": "key-and-phone", "trusted_phones": <the
# ERP's desktop_updates.service.first_phones(product)["trusted_phones"], exactly>}. That list has these fields and no
# others (a first list has no prev), and a channel of the contract's.
SETTINGS_FIELDS = ('mode', 'trusted_phones')
FIRST_FIELDS = ('v', 'product', 'channel', 'serial', 'phones')
CHANNELS = ('stable', 'trial')

CODES = (
    'list_missing', 'list_too_large', 'list_damaged', 'list_invalid', 'list_product', 'list_channel', 'list_serial',
    'list_expired', 'list_not_yet', 'approval_unknown', 'approval_other', 'approval_damaged', 'approval_clock',
    'chain_broken', 'config_damaged', 'config_phones', 'package_other',
)


class Refused(Exception):
    """A fixed code (CODES) for the log. phones: the newest list of phones the chain reached and taken: the links that
    brought it, which count also when the update list itself does not (a removed phone stays removed)."""

    def __init__(self, code, phones=None, taken=()):
        super().__init__(code)
        self.code, self.phones, self.taken = code, phones, list(taken)


class Rules:
    """What one reader takes. The thin client's: tc_rules(). Other products only so the shared examples (the Windows
    client's package rules) run through this same code in the tests."""

    def __init__(self, product=PRODUCT, channel='stable', ending=r'\.json', package_max=PACKAGE_MAX, pause=False,
                 package_only=PACKAGE_NAME):
        self.product, self.channel, self.package_max, self.pause = product, channel, package_max, pause
        self.package = re.compile('^' + PACKAGE_BASE + ending + '$')
        self.package_only = package_only


def tc_rules(channel='stable'):
    """The thin client's: product "thinclient"; package latest.json; no too_old_after, paused or paused_below, which the
    thin client cannot carry out (it has no pause and no last day): a list with one is refused, list_invalid."""
    return Rules(PRODUCT, channel)


# ---- JSON in exactly one form -----------------------------------------------------------------------------------------
class _NotExact(Exception):
    pass


_TIME = re.compile(r'^(\d{4})-(\d\d)-(\d\d)[Tt](\d\d):(\d\d):(\d\d)(?:[.,](\d{1,9}))?([Zz]|([+-])(\d\d):(\d\d))$')
ZERO_TIME = '0001-01-01T00:00:00Z'


def parse_time(text):
    """An RFC 3339 time as Go's time.Parse(time.RFC3339) reads it: an aware datetime (to the microsecond), or None."""
    m = _TIME.match(text) if isinstance(text, str) else None
    if not m:
        return None
    year, month, day, hour, minute, second, frac, zone, sign, zh, zm = m.groups()
    try:
        tz = datetime.timezone.utc
        if zone not in 'Zz':
            if int(zh) > 23 or int(zm) > 59:
                return None
            delta = datetime.timedelta(hours=int(zh), minutes=int(zm))
            tz = datetime.timezone(-delta if sign == '-' else delta)
        micro = int((frac or '0').ljust(6, '0')[:6])
        return datetime.datetime(int(year), int(month), int(day), int(hour), int(minute), int(second), micro, tz)
    except ValueError:
        return None


def _time_written(text):
    """The time as Go writes it back (RFC 3339 with nanoseconds, no trailing zeros, Z for UTC); None when unreadable."""
    m = _TIME.match(text) if isinstance(text, str) else None
    if not m or parse_time(text) is None:
        return None
    frac, zone = (m.group(7) or '').rstrip('0'), m.group(8)
    if zone in 'Zz' or (m.group(10) == '00' and m.group(11) == '00'):
        zone = 'Z'
    return text[:10] + 'T' + text[11:19] + ('.' + frac if frac else '') + zone


def _go_string(s):
    out = ['"']
    for ch in s:
        o = ord(ch)
        if ch in '"\\':
            out.append('\\' + ch)
        elif ch in '\b\f\n\r\t':
            out.append({'\b': '\\b', '\f': '\\f', '\n': '\\n', '\r': '\\r', '\t': '\\t'}[ch])
        elif o < 0x20 or ch in '<>&\u2028\u2029':
            out.append('\\u%04x' % o)
        elif 0xD800 <= o <= 0xDFFF:
            out.append('\ufffd')
        else:
            out.append(ch)
    return ''.join(out) + '"'


def _typed(value, spec):
    """value (parsed JSON; None when missing) as the shared structs hold it, with Go's zero values for what is missing.
    Raises _NotExact for what Go could not read into them."""
    if isinstance(spec, tuple):
        if value is None:
            value = {}
        if not isinstance(value, dict):
            raise _NotExact
        return {name: _typed(value.get(name), kind) for name, kind in spec}
    if isinstance(spec, list):
        if value is None:
            return None
        if not isinstance(value, list):
            raise _NotExact
        return [_typed(v, spec[0]) for v in value]
    if spec in ('str', 'str?'):
        if value is None:
            return ''
        if not isinstance(value, str):
            raise _NotExact
        return value
    if spec == 'int':
        if value is None:
            return 0
        if type(value) is not int or not -(1 << 63) <= value < (1 << 63):
            raise _NotExact
        return value
    if spec == 'bool?':
        if value is None:
            return False
        if type(value) is not bool:
            raise _NotExact
        return value
    if spec == 'time':
        if value is None:
            return ZERO_TIME
        out = _time_written(value)
        if out is None:
            raise _NotExact
        return out
    raise ValueError(spec)


def _written(value, spec):
    if isinstance(spec, tuple):
        parts = []
        for name, kind in spec:
            v = value[name]
            if (kind == 'str?' and v == '') or (kind == 'bool?' and v is False):
                continue
            parts.append(_go_string(name) + ':' + _written(v, kind))
        return '{' + ','.join(parts) + '}'
    if isinstance(spec, list):
        return 'null' if value is None else '[' + ','.join(_written(v, spec[0]) for v in value) + ']'
    if spec in ('str', 'str?', 'time'):
        return _go_string(value)
    if spec == 'int':
        return str(value)
    if spec == 'bool?':
        return 'true' if value else 'false'
    raise ValueError(spec)


def written(value, kind):
    """The one form in which an object of SPECS[kind] counts, as bytes."""
    return _written(value, SPECS[kind]).encode('utf-8')


def _no_constant(name):
    raise ValueError(name)


def read_exact(data, kind):
    """The object of SPECS[kind] in data, only when data is exactly its written form; else None."""
    try:
        value = _typed(json.loads(data.decode('utf-8'), parse_constant=_no_constant), SPECS[kind])
    except (UnicodeDecodeError, ValueError, _NotExact, RecursionError):
        return None
    return value if written(value, kind) == data else None


class _Num:
    """A JSON number, kept as written (Go's json.Number)."""

    def __init__(self, text):
        self.text = text


_SURROGATE = re.compile('[\ud800-\udfff]')


def flat(data):
    """One JSON object whose values are all plain (no object or array inside), or None: valid UTF-8, no name twice
    (after unescaping), nothing behind the end. White space before the object is allowed, as Go's decoder allows it.
    Spaces, order and unknown names are free: the phone app writes these objects."""
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        return None
    start = len(text) - len(text.lstrip(' \t\r\n'))

    def pairs(items):
        out = {}
        for name, value in items:
            name = _SURROGATE.sub('\ufffd', name)
            if name in out:
                raise _NotExact
            out[name] = _SURROGATE.sub('\ufffd', value) if isinstance(value, str) else value
        return out

    decoder = json.JSONDecoder(object_pairs_hook=pairs, parse_int=_Num, parse_float=_Num, parse_constant=_no_constant)
    try:
        value, end = decoder.raw_decode(text, start)
    except (ValueError, _NotExact, RecursionError):
        return None
    if end != len(text) or not isinstance(value, dict) or any(isinstance(v, (dict, list)) for v in value.values()):
        return None
    return value


def _text(m, name):
    value = m.get(name)
    return value if isinstance(value, str) else ''


def hex_sum(data):
    return hashlib.sha256(data).hexdigest()


def short_code(sum_hex):
    """The first 80 bits of a SHA-256 as a person compares them: 7F3K-92QM-4T6P-XW2H; '' for anything else."""
    if not isinstance(sum_hex, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', sum_hex):
        return ''
    n = int(sum_hex[:20], 16)
    s = ''.join(CODE_LETTERS[(n >> (5 * (15 - i))) & 31] for i in range(16))
    return '-'.join(s[i:i + 4] for i in range(0, 16, 4))


# ---- Base64 in its one spelling ---------------------------------------------------------------------------------------
def _std64(text):
    """base64 with '=' (keys, chain lists, body)."""
    if not isinstance(text, str) or not re.fullmatch(r'[A-Za-z0-9+/]*={0,2}', text):
        return None
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        return None
    return raw if base64.b64encode(raw).decode('ascii') == text else None


def _url64(text):
    """base64url without '=' (signed, signature)."""
    if not isinstance(text, str) or not re.fullmatch(r'[A-Za-z0-9_-]*', text) or len(text) % 4 == 1:
        return None
    raw = base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))
    return raw if base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=') == text else None


# ---- ECDSA P-256 with SHA-256, verification only ----------------------------------------------------------------------
_P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
_N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
_B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
_G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
      0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)
# SubjectPublicKeyInfo of a P-256 key (id-ecPublicKey, prime256v1) up to the uncompressed point: one key, one spelling.
_SPKI_HEAD = bytes.fromhex('3059301306072a8648ce3d020106082a8648ce3d030107034200')


def _on_curve(x, y):
    return 0 <= x < _P and 0 <= y < _P and (y * y - (x * x * x - 3 * x + _B)) % _P == 0


def _double(p):
    if p is None or p[1] == 0:
        return None
    x, y, z = p
    delta, gamma = z * z % _P, y * y % _P
    beta = x * gamma % _P
    alpha = 3 * (x - delta) * (x + delta) % _P
    x3 = (alpha * alpha - 8 * beta) % _P
    z3 = ((y + z) * (y + z) - gamma - delta) % _P
    y3 = (alpha * (4 * beta - x3) - 8 * gamma * gamma) % _P
    return (x3, y3, z3)


def _add(p, q):
    if p is None:
        return q
    if q is None:
        return p
    x1, y1, z1 = p
    x2, y2, z2 = q
    z1z1, z2z2 = z1 * z1 % _P, z2 * z2 % _P
    u1, u2 = x1 * z2z2 % _P, x2 * z1z1 % _P
    s1, s2 = y1 * z2 * z2z2 % _P, y2 * z1 * z1z1 % _P
    if u1 == u2:
        return _double(p) if s1 == s2 else None
    h, r = (u2 - u1) % _P, (s2 - s1) % _P
    h2 = h * h % _P
    h3, u1h2 = h * h2 % _P, u1 * h2 % _P
    x3 = (r * r - h3 - 2 * u1h2) % _P
    y3 = (r * (u1h2 - x3) - s1 * h3) % _P
    return (x3, y3, h * z1 * z2 % _P)


def _verify(point, digest, r, s):
    if not (1 <= r < _N and 1 <= s < _N):
        return False
    w = pow(s, -1, _N)
    u1, u2 = int.from_bytes(digest, 'big') * w % _N, r * w % _N
    g, q = (_G[0], _G[1], 1), (point[0], point[1], 1)
    both = _add(g, q)
    acc = None
    for i in range(max(u1.bit_length(), u2.bit_length()) - 1, -1, -1):
        acc = _double(acc)
        a, b = (u1 >> i) & 1, (u2 >> i) & 1
        if a or b:
            acc = _add(acc, both if a and b else g if a else q)
    if acc is None or acc[2] == 0:
        return False
    zinv = pow(acc[2], -1, _P)
    return acc[0] * zinv * zinv % _P % _N == r


def _der_int(data, at):
    if at + 2 > len(data) or data[at] != 0x02 or data[at + 1] & 0x80:
        return None, at
    n = data[at + 1]
    body = data[at + 2:at + 2 + n]
    if n == 0 or len(body) != n or body[0] & 0x80 or (n > 1 and body[0] == 0 and not body[1] & 0x80):
        return None, at
    return int.from_bytes(body, 'big'), at + 2 + n


def _der_signature(sig):
    """(r, s) from a strict DER ECDSA signature (Go's ecdsa.VerifyASN1); None otherwise."""
    if len(sig) < 8 or sig[0] != 0x30 or sig[1] & 0x80 or sig[1] != len(sig) - 2:
        return None
    r, at = _der_int(sig, 2)
    s, at = _der_int(sig, at) if r is not None else (None, at)
    return (r, s) if s is not None and at == len(sig) else None


def phone_key(text):
    """The point of a phone's public key (base64 of its SubjectPublicKeyInfo, uncompressed), or None."""
    raw = _std64(text)
    if raw is None or len(raw) != len(_SPKI_HEAD) + 65 or not raw.startswith(_SPKI_HEAD) or raw[len(_SPKI_HEAD)] != 4:
        return None
    x, y = int.from_bytes(raw[-64:-32], 'big'), int.from_bytes(raw[-32:], 'big')
    return (x, y) if _on_curve(x, y) else None


def signed_by(point, message, sig):
    """True when sig (DER as Android gives it, or r and s side by side in 64 bytes) is point's signature of message."""
    digest = hashlib.sha256(message).digest()
    if len(sig) == 64 and _verify(point, digest, int.from_bytes(sig[:32], 'big'), int.from_bytes(sig[32:], 'big')):
        return True
    rs = _der_signature(sig)
    return rs is not None and _verify(point, digest, *rs)


# ---- The lists --------------------------------------------------------------------------------------------------------
def phones_sum(phones):
    return hex_sum(written(phones, 'phones'))


def shown_phones(phones):
    """The text the phone shows, and signs, for a list of phones."""
    lines = ['Phones that approve updates of ' + phones['product'], 'Channel ' + phones['channel']]
    lines += ['Phone ' + short_code(hex_sum(base64.b64decode(k))) for k in phones['phones']]
    return '\n'.join(lines + ['List ' + phones_sum(phones)])


def shown_release(lst):
    """The text the phone shows, and signs, for an update list. All that the list can do to a PC is in it."""
    pause = 'none'
    if lst['paused'] and lst['paused_below']:
        pause = 'every version, and later still every version older than ' + lst['paused_below']
    elif lst['paused']:
        pause = 'every version'
    elif lst['paused_below']:
        pause = 'every version older than ' + lst['paused_below']
    lines = [lst['product'] + ' ' + lst['version'], 'Code ' + short_code(lst['package']['sha256']),
             'Channel ' + lst['channel'], 'Pause: ' + pause]
    if lst['too_old_after']:
        lines.append('Older versions stop after ' + lst['too_old_after'])
    return '\n'.join(lines + ['List ' + hex_sum(written(lst, 'list'))])


def phones_valid(phones, rules):
    """For this product and channel, with 1 to 20 real P-256 keys sorted by their text, none twice."""
    keys = phones['phones'] or []
    if phones['v'] != PHONES_V or phones['product'] != rules.product or phones['channel'] != rules.channel or \
            phones['serial'] <= 0 or not keys or len(keys) > PHONES_MAX:
        return False
    return all(phone_key(k) is not None and (i == 0 or keys[i - 1].encode() < k.encode()) for i, k in enumerate(keys))


def first_phones(value, rules):
    """The first list of phones, as the image carries it (trusted_phones; any spacing). Refused: config_phones."""
    try:
        phones = _typed(value, SPECS['phones'])
    except _NotExact:
        raise Refused('config_phones') from None
    if not phones_valid(phones, rules) or phones['prev']:
        raise Refused('config_phones')
    return phones


def check_approval(approval, phones, key, shown):
    """When one of these phones approved exactly this text: signed_at plus the clock offset the ERP measured. The
    signature comes first: nothing else is read before it holds."""
    body, document, sig = _std64(approval['body']), _url64(approval['signed']), _url64(approval['signature'])
    if body is None or document is None or sig is None or not body or len(body) > BODY_MAX or \
            len(document) > SIGNED_MAX:
        raise Refused('approval_damaged')
    message = DECISION_HEAD + document
    if not any((p := phone_key(k)) is not None and signed_by(p, message, sig) for k in phones['phones']):
        raise Refused('approval_unknown')
    doc = flat(document)
    if doc is None:
        raise Refused('approval_damaged')
    if _text(doc, 'method') != APPROVAL_CALL or not _text(doc, 'user') or _text(doc, 'body_sha256') != hex_sum(body):
        raise Refused('approval_other')
    sent = flat(body)
    if sent is None:
        raise Refused('approval_damaged')
    # computer_request: only then the phone showed our text for a change started on a computer (P364).
    if _text(sent, 'page') != APPROVAL_PAGE or _text(sent, 'key') != key or _text(sent, 'value') != shown or \
            not _text(sent, 'computer_request') or not _text(sent, 'request_id') or \
            _text(sent, 'request_id') != _text(doc, 'request_id'):
        raise Refused('approval_other')
    at = parse_time(_text(doc, 'signed_at'))
    if at is None:
        raise Refused('approval_damaged')
    offset = doc.get('clock_offset_s')
    if offset is not None:
        try:
            seconds = float(offset.text) if isinstance(offset, _Num) else None
        except ValueError:
            seconds = None
        if seconds is None or not math.isfinite(seconds) or abs(seconds) > OFFSET_MAX:
            raise Refused('approval_clock')
        at += datetime.timedelta(seconds=seconds)
    return at


def _in_time(at, serial, now):
    """Nothing from the future, by the phone's clock (when now is given) or by the serial."""
    if now is not None and at > now + datetime.timedelta(seconds=CLOCK_LEEWAY):
        raise Refused('list_not_yet')
    if serial > math.floor(at.timestamp()) + SERIAL_AHEAD:
        raise Refused('list_invalid')


def follow(known, chain, rules, now):
    """Along the chain from the list of phones this PC knows: (the newest list a phone of the one before it approved,
    the links taken). now None: links this PC took before, read again without today's date."""
    taken = []
    if len(chain) > CHAIN_MAX:
        raise Refused('chain_broken', known)
    for link in chain:
        data = _std64(link['list'])
        nxt = read_exact(data, 'phones') if data is not None else None
        if nxt is None:
            raise Refused('chain_broken', known, taken)
        if nxt['serial'] <= known['serial']:   # not newer than what this PC knows: skipped
            continue
        if nxt['prev'] != phones_sum(known) or not phones_valid(nxt, rules):
            raise Refused('chain_broken', known, taken)
        try:
            _in_time(check_approval(link['approval'], known, KEY_PHONES, shown_phones(nxt)), nxt['serial'], now)
        except Refused as exc:
            raise Refused(exc.code, known, taken) from None
        known = nxt
        taken.append(link)
    return known, taken


def plain_list(body, rules):
    """The update list's own rules, before its approval."""
    lst = read_exact(body, 'list')
    if lst is None or lst['v'] != LIST_V:
        raise Refused('list_damaged')
    if lst['product'] != rules.product:
        raise Refused('list_product')
    if lst['channel'] != rules.channel:
        raise Refused('list_channel')
    pkg = lst['package']
    plain = all(PLAIN_TIME.match(lst[k]) and parse_time(lst[k]).timestamp() > 0 for k in ('issued', 'expires'))
    if not LIST_VERSION.match(lst['version']) or lst['serial'] <= 0 or not SHA256.match(pkg['sha256']) or \
            not rules.package.match(pkg['name']) or not 0 < pkg['size'] <= rules.package_max or \
            (lst['too_old_after'] and not _day(lst['too_old_after'])) or \
            (lst['paused_below'] and not LIST_VERSION.match(lst['paused_below'])) or not plain or \
            not parse_time(lst['expires']) > parse_time(lst['issued']):
        raise Refused('list_invalid')
    if not rules.pause and (lst['paused'] or lst['paused_below'] or lst['too_old_after']):
        raise Refused('list_invalid')   # this reader cannot carry it out, and the administrator approved it
    if rules.package_only and pkg['name'] != rules.package_only:
        raise Refused('list_invalid')
    return lst


def _day(text):
    try:
        return bool(DAY.match(text)) and datetime.date.fromisoformat(text) is not None
    except ValueError:
        return False


def read_list(data, rules, known, now, last_serial=0):
    """The published file: (the update list, the newest phones, the links taken). known: the phones that count on this
    PC now; last_serial: the highest list serial this PC has taken. Raises Refused, which carries the newest phones and
    their links, to be kept also when the update list itself is refused."""
    if len(data) > FILE_MAX:
        raise Refused('list_too_large', known)
    head, _, rest = data.partition(b'\n')
    line, found, body = rest.partition(b'\n')
    envelope = read_exact(line, 'envelope') if head == LIST_HEAD and found else None
    if envelope is None or envelope['chain'] is None:
        raise Refused('list_damaged', known)
    phones, taken = follow(known, envelope['chain'], rules, now)
    try:
        lst = plain_list(body, rules)
        at = check_approval(envelope['approval'], phones, KEY_RELEASE, shown_release(lst))
        _in_time(at, lst['serial'], now)
        if now > parse_time(lst['expires']) or now > at + datetime.timedelta(seconds=APPROVAL_SECONDS):
            raise Refused('list_expired')
        if now + datetime.timedelta(seconds=CLOCK_LEEWAY) < parse_time(lst['issued']):
            raise Refused('list_not_yet')
        if lst['serial'] < last_serial:
            raise Refused('list_serial')
    except Refused as exc:
        raise Refused(exc.code, phones, taken) from None
    return lst, phones, taken


def check_tc_update(data, manifest, known, now, last_serial=0, rules=None):
    """The thin client's check: the published file approves exactly this latest.json (its size and SHA-256), and its
    version is latest.json's short number (v1.N; "v1.N test" only on the trial channel)."""
    rules = rules or tc_rules()
    lst, phones, taken = read_list(data, rules, known, now, last_serial)
    try:
        short = json.loads(manifest.decode('utf-8')).get('short')
    except (UnicodeDecodeError, ValueError, AttributeError):
        short = None
    m = SHORT.match(short) if isinstance(short, str) else None
    pkg = lst['package']
    if pkg['size'] != len(manifest) or pkg['sha256'] != hex_sum(manifest) or not m or m.group(1) != lst['version'] or \
            (m.group(2) and rules.channel != 'trial'):
        raise Refused('package_other', phones, taken)
    return lst, phones, taken


# ---- The switch and what the PC keeps ---------------------------------------------------------------------------------
def approval_settings(path=None, latch_path=None):
    """The switch: the image's file when it is there, else the one the signed settings left on TC_DATA; {'mode': 'off'}
    when neither is there. A file that is there must be whole: mode, channel and the thin client's first list of phones.
    Refused: config_damaged, config_phones."""
    image = path or APPROVAL_CONF
    if os.path.lexists(image):
        return _switch_file(image)
    return _switch_file(latch_path or APPROVAL_LATCH)


def _switch_file(path):
    try:
        with open(path, 'rb') as handle:
            raw = handle.read(1 << 16)
    except FileNotFoundError:
        return {'mode': 'off'}
    except OSError:
        raise Refused('config_damaged') from None
    try:
        conf = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise Refused('config_damaged') from None
    if not isinstance(conf, dict) or conf.get('mode') not in MODES:
        raise Refused('config_damaged')
    if conf['mode'] == 'off':
        return {'mode': 'off'}
    channel = conf.get('channel', 'stable')
    if not isinstance(channel, str) or not CHANNEL.match(channel):
        raise Refused('config_damaged')
    rules = tc_rules(channel)
    return {'mode': conf['mode'], 'rules': rules, 'phones': first_phones(conf.get('trusted_phones'), rules)}


def settings_switch(value):
    """update.phone_approval of the signed settings, checked (tcsettings.check calls it, so a bad value refuses the
    whole file): (mode, the first list of phones or None). None (the key left out) and {"mode": "off"} are off.
    Refused: config_damaged (the object, its mode, a list with "off"), config_phones (the list)."""
    if value is None:
        return 'off', None
    if not isinstance(value, dict) or set(value) - set(SETTINGS_FIELDS) or value.get('mode') not in MODES:
        raise Refused('config_damaged')
    if value['mode'] == 'off':
        if 'trusted_phones' in value:
            raise Refused('config_damaged')   # one meaning only: "off" carries no list
        return 'off', None
    raw = value.get('trusted_phones')
    if not isinstance(raw, dict) or set(raw) != set(FIRST_FIELDS) or raw.get('channel') not in CHANNELS:
        raise Refused('config_phones')
    return 'key-and-phone', first_phones(raw, tc_rules(raw['channel']))


def _latch_text(phones, serial):
    return json.dumps({'mode': 'key-and-phone', 'channel': phones['channel'],
                       'trusted_phones': json.loads(written(phones, 'phones').decode('utf-8')),
                       'settings_serial': serial}, indent=2, sort_keys=True) + '\n'


def _write_latch(path, text):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.new', 'w', encoding='utf-8') as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(path + '.new', path)
        return True
    except OSError:
        return False


def settings_latch(value, serial=0, latch_path=None, conf_path=None):
    """thinclient-settings' call with update.phone_approval of settings that passed every check (serial: theirs).
    One way: the first value that switches it on is kept on TC_DATA (APPROVAL_LATCH) and is never switched off or
    replaced by later settings. Returns (what, the journal's line or ''), what being one of:
      off      nothing on, nothing asked
      image    the image carries its own switch, which wins; the settings' key is left out
      on       switched on now (or again, over a damaged kept file)
      same     on already, with this very list
      kept     on already; the settings leave the key out, switch it off or carry another first list: left out
      damaged  the kept file is damaged and the settings do not switch it on: updates wait (config_damaged)
      failed   the file could not be written: updates go on as before (the key alone)"""
    path = latch_path or APPROVAL_LATCH
    if os.path.lexists(conf_path or APPROVAL_CONF):
        return 'image', ('' if value is None else
                         'update.phone_approval left out: this image carries its own switch for phone approval')
    try:
        mode, phones = settings_switch(value)
        why = ('they leave it out' if value is None else 'they switch it off' if mode == 'off' else
               'they carry another first list of phones')
    except Refused as exc:   # tcsettings.check refuses such a file before it gets here; never switches anything
        mode, phones, why = 'off', None, f'their value is refused ({exc.code})'
    try:
        kept_conf = _switch_file(path)
    except Refused:
        kept_conf = None
    if kept_conf is not None and kept_conf['mode'] == 'key-and-phone':
        if mode == 'key-and-phone' and written(phones, 'phones') == written(kept_conf['phones'], 'phones'):
            return 'same', ''
        return 'kept', (f'update.phone_approval left out of settings serial {serial}: phone approval of updates is on '
                        f'for good on this PC ({why}); later phones come only through the phone-approved chain')
    if mode != 'key-and-phone':
        if kept_conf is None:
            return 'damaged', ('phone approval of updates: the kept switch is damaged; updates wait until settings '
                               'switch it on again (config_damaged)')
        return 'off', ''
    if not _write_latch(path, _latch_text(phones, serial)):
        return 'failed', ('phone approval of updates: could not keep the switch from settings serial '
                          f'{serial}; updates go on with the key alone')
    again = ' again, over a damaged kept switch' if kept_conf is None else ''
    return 'on', (f'phone approval of updates switched on for good{again} by settings serial {serial} (first list of '
                  f'phones serial {phones["serial"]}, {len(phones["phones"])} phone(s), channel {phones["channel"]})')


def kept(first, rules, path=None):
    """(the phones that count on this PC, the links that brought them, the highest serial taken). Kept as the links
    from the image's first list and checked again at every read: whoever can write the PC's data can drop links (go
    back), never add a phone."""
    try:
        with open(path or PHONES_KEPT, 'rb') as handle:
            data = json.loads(handle.read(FILE_MAX).decode('utf-8'))
        chain = [_typed(link, SPECS['link']) for link in data['chain']]
        phones, taken = follow(first, chain, rules, None)
        serial = data.get('serial', 0)
        return phones, taken, serial if type(serial) is int and serial > 0 else 0
    except (OSError, UnicodeDecodeError, ValueError, KeyError, AttributeError, TypeError, _NotExact, Refused):
        return first, [], 0


def keep(chain, serial, path=None):
    path = path or PHONES_KEPT
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.new', 'w', encoding='utf-8') as handle:
            json.dump({'chain': chain, 'serial': serial}, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(path + '.new', path)
        return True
    except OSError:
        return False


def stick_gate(base, manifest, fetch_bytes, now=None, conf_path=None, kept_path=None, latch_path=None):
    """thinclient-stick's call, after today's gpgv check held: None when the update may go on (the switch is off, or the
    phone's approval holds), else the code it was refused with. fetch_bytes(url) gives a file's bytes."""
    try:
        conf = approval_settings(conf_path, latch_path)
    except Refused as exc:
        return exc.code
    if conf['mode'] == 'off':
        return None
    now = now or datetime.datetime.now(datetime.timezone.utc)
    rules = conf['rules']
    known, chain, serial = kept(conf['phones'], rules, kept_path)
    try:
        data = fetch_bytes(base.rstrip('/') + '/' + LIST_FILE)
    except Exception:   # noqa: BLE001 (whatever stops the fetch is "no list": nothing changes on the PC)
        return 'list_missing'
    if not isinstance(data, bytes) or not data:
        return 'list_missing'
    try:
        lst, _phones, taken = check_tc_update(data, manifest, known, now, serial, rules)
        code = None
    except Refused as exc:
        lst, taken, code = None, exc.taken, exc.code
    if taken or lst is not None:
        keep(chain + taken, max(serial, lst['serial']) if lst else serial, kept_path)
    return code
