"""The thin client's side of the box-key contract (item 203, version 4, final, 28 December 2026): `open_box` (section
3), opening the sealed key, `start_fresh` (section 4) and how this start's session key is kept (`kept`, section 2a).
`boxes` (section 5) is thinclient-room's report (tcroom).

Whatever goes wrong, Guest opens and keeps nothing: every function here returns a plain answer and never raises to its
caller. The box's key and the private half of the seal live in this process's memory only: never in a file, on a
command line, in the environment, a log or the support report. openssl is used only for X25519, the private key going
in and out through pipes; HKDF and HMAC are Python's hmac and hashlib.

Written with AI assistance (Claude Code).
"""
import hashlib
import hmac
import json
import os
import re
import subprocess
import urllib.error
import urllib.request

OPENSSL = os.environ.get('THINCLIENT_OPENSSL', '/usr/bin/openssl')
API = '/api/method/erpnext_drive_integrations.thinclient_sessions.guest_box.'
GUEST_SIGNIN = '/api/method/erpnext_drive_integrations.portal.sso.start_signin?guest=1'
HEX32 = re.compile(r'^[0-9a-f]{32}$')
HEX64 = re.compile(r'^[0-9a-f]{64}$')
SPKI_X25519 = bytes.fromhex('302a300506032b656e032100')   # an X25519 public key's SubjectPublicKeyInfo head
KEPT = ('tpm', 'vault', 'clear', 'memory')
WORSE = {'tpm': 0, 'vault': 1, 'memory': 2, 'clear': 3}
REASONS = ('off', 'not_passkey', 'new_passkey', 'key_in_clear', 'no_tpm', 'no_room', 'in_use')
NOTHING_SAVED = 'Nothing is saved on this PC.'   # every reason, word for word (owner's texts of 28 December 2026)
TIMEOUT = 15
TPM_WORK = os.environ.get('THINCLIENT_TPM_WORK', '/run/thinclient/tpm')
VAULT = os.environ.get('THINCLIENT_VAULT', '/run/thinclient-vault')


class Failed(Exception):
    """Nothing is kept this time (the reason goes to the log only)."""


# ---------- how the session key is kept (section 2a; point 11) ----------

def mounts(path='/proc/self/mounts'):
    """[(mount point, file system type)] of this PC; [] when they cannot be read."""
    try:
        with open(path, encoding='utf-8') as handle:
            rows = [line.split() for line in handle]
    except OSError:
        return []
    return [(r[1].replace('\\040', ' '), r[2]) for r in rows if len(r) >= 3]


def kept_word(key_path, tpm_work=None, vault=None, mount_list=None):
    """`tpm`, `vault`, `clear` or `memory`: where this start's session key file is. In the TPM's memory folder (made
    new at each start, never written to a disk): `tpm`; in the open vault: `vault`; on a file system in memory only
    (tmpfs, ramfs): `memory`; written anywhere else (TC_DATA, which is mounted under /run too; a disk): `clear`, also
    when a TPM proved it. Not known: `clear`."""
    if not key_path:
        return 'clear'
    path = os.path.realpath(key_path)
    work = os.path.realpath(tpm_work or TPM_WORK)
    safe = os.path.realpath(vault or VAULT)
    if path.startswith(work + os.sep):
        return 'tpm'
    if path.startswith(safe + os.sep):
        return 'vault'
    best, kind = '', ''
    for point, fstype in (mounts() if mount_list is None else mount_list):
        point = os.path.realpath(point)
        if (path == point or path.startswith(point.rstrip(os.sep) + os.sep)) and len(point) >= len(best):
            best, kind = point, fstype
    return 'memory' if kind in ('tmpfs', 'ramfs') else 'clear'


def worse(a, b):
    """The worse of two words (a desk sends the worse of its own and its PC's)."""
    a = a if a in WORSE else 'clear'
    b = b if b in WORSE else 'clear'
    return a if WORSE[a] >= WORSE[b] else b


# ---------- X25519 through openssl, keys through pipes ----------

def _openssl(args, data=None, fds=()):
    try:
        done = subprocess.run([OPENSSL] + list(args), input=data, capture_output=True, timeout=TIMEOUT,
                              pass_fds=tuple(fds))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise Failed(f'openssl: {exc.__class__.__name__}') from None
    if done.returncode:
        raise Failed('openssl exit %d' % done.returncode)
    return done.stdout


def new_seal():
    """(private key as PEM bytes, public half as 64 hex): a key made for one request, kept in memory only."""
    private = _openssl(['genpkey', '-algorithm', 'X25519'])
    der = _openssl(['pkey', '-in', '/dev/stdin', '-pubout', '-outform', 'DER'], data=private)
    if len(der) != len(SPKI_X25519) + 32 or not der.startswith(SPKI_X25519):
        raise Failed('not an X25519 key')
    return private, der[-32:].hex()


def shared_secret(private, peer_hex):
    """X25519(private, peer): the private key on standard input, the peer's public half through a pipe of its own;
    nothing on a command line but the pipe's name. All zeros: refused."""
    if not HEX64.match(peer_hex or ''):
        raise Failed('the server\'s key is not 64 hex')
    read, write = os.pipe()
    try:
        os.write(write, SPKI_X25519 + bytes.fromhex(peer_hex))
        os.close(write)
        write = -1
        out = _openssl(['pkeyutl', '-derive', '-inkey', '/dev/stdin', '-peerform', 'DER', '-peerkey',
                        f'/dev/fd/{read}'], data=private, fds=(read,))
    finally:
        os.close(read)
        if write >= 0:
            os.close(write)
    if len(out) != 32 or out == b'\0' * 32:
        raise Failed('no shared secret')
    return out


# ---------- HKDF and the seal (section 3, "Opening sealed") ----------

def hkdf(ikm, salt, info, length):
    """HKDF-SHA256 (RFC 5869) with Python's hmac and hashlib."""
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    out, block, counter = b'', b'', 1
    while len(out) < length:
        block = hmac.new(prk, block + info + bytes([counter]), hashlib.sha256).digest()
        out += block
        counter += 1
    return out[:length]


def answer_text(session_id, device, room, box, new, space_mb):
    return '\n'.join(('tc-guest-answer-v2', session_id, device, room, box, '1' if new else '0',
                      str(int(space_mb)))).encode('utf-8')


def unseal(shared, seal_hex, answer, session_id, device, room):
    """The box's key (32 bytes) from a good answer, or Failed. The tag is checked first, in constant time."""
    sealed = answer.get('sealed') if isinstance(answer, dict) else None
    box, new, space = answer.get('box'), answer.get('new'), answer.get('space_mb')
    if not (isinstance(sealed, dict) and all(isinstance(sealed.get(k), str) and HEX64.match(sealed[k])
                                             for k in ('key', 'data', 'tag'))):
        raise Failed('the answer has no sealed key')
    if not (isinstance(box, str) and HEX32.match(box) and isinstance(new, bool)
            and isinstance(space, int) and not isinstance(space, bool) and space > 0):
        raise Failed('the answer is not in its form')
    salt = bytes.fromhex(seal_hex) + bytes.fromhex(sealed['key'])
    okm = hkdf(shared, salt, ('tc-guest-box-v2\n%s\n%s' % (session_id, box)).encode('utf-8'), 64)
    pad, tag_key = okm[:32], okm[32:]
    data = bytes.fromhex(sealed['data'])
    want = hmac.new(tag_key, data + answer_text(session_id, device, room, box, new, space), hashlib.sha256).digest()
    if not hmac.compare_digest(want, bytes.fromhex(sealed['tag'])):
        raise Failed('the tag does not match')
    return bytes(a ^ b for a, b in zip(data, pad))


# ---------- the signed texts ----------

def ticket_hash(ticket):
    return hashlib.sha256(ticket.encode('utf-8')).hexdigest()


def open_text(origin, device, session_id, room, medium, free, kept, seal, ticket):
    return '\n'.join(('tc-guest-open-v2', origin, device, session_id, room, medium, '1' if free else '0', kept, seal,
                      ticket_hash(ticket))).encode('utf-8')


def fresh_text(origin, device, session_id, room, ticket):
    return '\n'.join(('tc-guest-fresh-v2', origin, device, session_id, room, ticket_hash(ticket))).encode('utf-8')


# ---------- the calls ----------

def post(origin, name, body, timeout=TIMEOUT, opener=None):
    """The server's answer (the `message` of Frappe's reply, or the reply itself), None without one (no answer at all,
    or one that is not JSON). A refusal's body (400, 403, 429) is an answer."""
    request = urllib.request.Request(origin + API + name, data=json.dumps(body).encode('utf-8'), method='POST',
                                     headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as answer:
            data = json.loads(answer.read(262144).decode('utf-8') or '{}')
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 417):          # an older server: no such call
            return {'ok': True, 'keep': False, 'reason': 'old_server'}
        try:
            data = json.loads(exc.read(65536).decode('utf-8') or '{}')
        except (OSError, ValueError):
            return {'ok': False, 'code': f'http_{exc.code}'}
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and isinstance(data.get('message'), dict):
        return data['message']
    return data if isinstance(data, dict) else None


def open_box(origin, ticket, session_id, device, room, medium, free, kept, sign, send=post):
    """Section 3: {'box', 'key', 'new', 'space_mb'} or {'keep': False, 'reason'}. sign(bytes) gives {key, signature}
    with this start's session key (tcproof.sign_with_session_key; the key that proved the ticket). One request; after
    no answer at all the very same request once more. The seal's private half is dropped before returning."""
    try:
        private, seal = new_seal()
        signed = sign(open_text(origin, device, session_id, room, medium, free, kept, seal, ticket))
        body = {'ticket': ticket, 'device': device, 'room': room, 'medium': medium, 'free': 1 if free else 0,
                'kept': kept, 'seal': seal, 'key': signed['key'], 'signature': signed['signature']}
        answer = send(origin, 'open_box', body)
        if answer is None:
            answer = send(origin, 'open_box', body)     # the very same request, within the 120 seconds
        if not isinstance(answer, dict):
            return {'keep': False, 'reason': 'no_answer'}
        if answer.get('ok') is not True:
            return {'keep': False, 'reason': 'refused:' + str(answer.get('code') or '')[:40]}
        if answer.get('keep') is not True:
            reason = answer.get('reason')
            return {'keep': False, 'reason': reason if reason in REASONS + ('old_server',) else 'not_kept'}
        key = unseal(shared_secret(private, answer['sealed']['key']), seal, answer, session_id, device, room)
        return {'box': answer['box'], 'key': key, 'new': answer['new'], 'space_mb': answer['space_mb']}
    except Failed as exc:
        return {'keep': False, 'reason': 'failed: ' + str(exc)}
    except Exception as exc:   # noqa: BLE001 - Guest opens whatever happens
        return {'keep': False, 'reason': 'failed: ' + exc.__class__.__name__}
    finally:
        private = None   # noqa: F841 - forgotten


def start_fresh(origin, ticket, session_id, device, room, sign, send=post):
    """Section 4: True only when the server answered {"ok": true} (its key is gone); then, and only then, the caller
    ends Guest and deletes the file. Without an answer nothing is deleted; the same request may be sent again."""
    try:
        signed = sign(fresh_text(origin, device, session_id, room, ticket))
        answer = send(origin, 'start_fresh', {'ticket': ticket, 'device': device, 'room': room,
                                              'key': signed['key'], 'signature': signed['signature']})
    except Exception:   # noqa: BLE001
        return False
    return isinstance(answer, dict) and answer.get('ok') is True


def guest_signin_url(origin):
    """Section 2c: where the kiosk goes when Guest was chosen (the sign-in asks for the passkey anew)."""
    return origin + GUEST_SIGNIN if origin else ''
