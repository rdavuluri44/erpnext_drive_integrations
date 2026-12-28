"""A waiting thin client tells the ERP it is waiting (P234; owner, 13 December 2026: "lets just keep this to admin
only. is sending code necessary? can the admin see code on his panel? user spells out over phone to confirm").

While it waits for an approval, the thin client sends the ERP its code, its node name and the first 32 hexadecimal
digits of its private-network machine key, once a minute, to the Desk's address
(`/api/method/erpnext_drive_integrations.private_network.waiting.announce`). The admin's page lists what is waiting;
the person at the PC phones the admin and reads the code on the screen; the admin types its last six characters and
approves. Headscale 0.29.8 cannot list waiting requests, so this message is how the page learns of them.

The machine key: Headscale keeps it with the waiting request and returns it on the node it registers, so the approval
service checks that the node it approved is the one that announced itself. The node key would do the same, but the
client learns it only once it is approved (Tailscale 1.104.4 shows zeros until then); the machine key it has from its
first start. Only its public half is sent.

The message is not secret and not trusted: anyone can send one. The admin's typed match with the code read out over
the phone is what decides. No Frappe.
"""
import base64
import json
import re
import urllib.parse
import urllib.request

CODE = re.compile(r'[A-Za-z0-9_-]{8,64}')
NAME = re.compile(r'[a-z][a-z0-9-]{0,62}')
FINGERPRINT_DIGITS = 32
ANNOUNCE_PATH = '/api/method/erpnext_drive_integrations.private_network.waiting.announce'
ANNOUNCE_SECONDS = 60   # how often a waiting thin client says it is still waiting
TIMEOUT = 10

# ---------- the machine key's public half (X25519, RFC 7748) ----------

_P = 2 ** 255 - 19


def x25519_base(private):
    """The X25519 public key of a 32-byte private key (RFC 7748, the Montgomery ladder on the base point 9)."""
    k = bytearray(private)
    if len(k) != 32:
        raise ValueError('an X25519 key has 32 bytes')
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    scalar = int.from_bytes(bytes(k), 'little')
    x1, x2, z2, x3, z3, swap = 9, 1, 0, 9, 1, 0
    for t in reversed(range(255)):
        bit = (scalar >> t) & 1
        swap ^= bit
        if swap:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = bit
        a, b = (x2 + z2) % _P, (x2 - z2) % _P
        aa, bb = a * a % _P, b * b % _P
        e = (aa - bb) % _P
        c, d = (x3 + z3) % _P, (x3 - z3) % _P
        da, cb = d * a % _P, c * b % _P
        x3, z3 = (da + cb) ** 2 % _P, x1 * (da - cb) ** 2 % _P
        x2, z2 = aa * bb % _P, e * (aa + 121665 * e) % _P
    if swap:
        x2, z2 = x3, z3
    return (x2 * pow(z2, _P - 2, _P) % _P).to_bytes(32, 'little')


def machine_key_fingerprint(state_path):
    """The first 32 hexadecimal digits of the machine key's public half (Headscale lists it as `mkey:<hex>`), read
    from tailscaled's state file (`_machinekey`: base64 of `privkey:<64 hex>`); '' when it cannot be read. The private
    half is read into memory here only to derive the public one, and is never written, logged or returned."""
    try:
        with open(state_path, encoding='utf-8') as handle:
            state = json.load(handle)
        text = base64.b64decode(state['_machinekey'], validate=True).decode('ascii')
        kind, digits = text.split(':', 1)
        if kind != 'privkey' or not re.fullmatch(r'[0-9a-f]{64}', digits):
            return ''
        return x25519_base(bytes.fromhex(digits)).hex()[:FINGERPRINT_DIGITS]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ''


def announce_url(desk):
    """The ERP's address for the message, from the Desk's address (https only); '' without a Desk."""
    parts = urllib.parse.urlsplit(desk or '')
    if parts.scheme != 'https' or not parts.hostname:
        return ''
    return urllib.parse.urlunsplit(('https', parts.netloc, ANNOUNCE_PATH, '', ''))


def announce_fields(code, fingerprint, name, tpm='', renew_key='', kept=''):
    """The form the ERP takes, or None when a part is missing or not what the thin client makes (then nothing is
    sent; the typed code on the screen still works with the administrator's command). tpm (P366): the six characters
    from the PC's TPM that its page adds to the code; left out when it is not in that form. renew_key (P394,
    CONTRACT.md section 14): this start's session key, 64 lower-case hex, the same in every message of a code, with or
    without tpm; the administrator's approval makes it count. Left out when it is not in that form. kept (item 203,
    box-key contract 2a): how that key is kept, `vault`, `clear` or `memory` only (a key a TPM proved counts as `tpm`
    at the server by that proof; the waiting message never says it); left out otherwise, which the server reads as
    `clear`."""
    code = re.sub(r'\s+', '', code or '')
    if code.startswith('hskey-authreq-'):
        code = code[len('hskey-authreq-'):]
    if not (CODE.fullmatch(code) and re.fullmatch(r'[0-9a-f]{%d}' % FINGERPRINT_DIGITS, fingerprint or '')
            and NAME.fullmatch(name or '')):
        return None
    out = {'code': code, 'machine_key': fingerprint, 'name': name}
    if re.fullmatch(r'[A-Z2-7]{6}', tpm or ''):
        out['tpm'] = tpm
    if re.fullmatch(r'[0-9a-f]{64}', renew_key or ''):
        out['renew_key'] = renew_key
        if kept in ('vault', 'clear', 'memory'):
            out['kept'] = kept
    return out


def announce(desk, code, fingerprint, name, opener=None, tpm='', renew_key='', kept=''):
    """Send the message once; True when the ERP took it. Never raises: the screen and the typed code do not depend on
    it."""
    url, fields = announce_url(desk), announce_fields(code, fingerprint, name, tpm, renew_key, kept)
    if not (url and fields):
        return False
    request = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(), method='POST',
                                     headers={'Content-Type': 'application/x-www-form-urlencoded',
                                              'Accept': 'application/json', 'User-Agent': 'thinclient-waiting/1'})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=TIMEOUT) as answer:
            return 200 <= getattr(answer, 'status', 200) < 300
    except Exception:  # noqa: BLE001 - no network, the ERP down, a refusal: the next minute tries again
        return False
