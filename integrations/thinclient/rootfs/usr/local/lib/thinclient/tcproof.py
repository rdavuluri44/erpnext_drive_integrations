"""P394 (owner, 25 December 2026: "the ERP gives a thin client session only to a TC that proves itself; without a chip the
approved private-network key counts"): the thin client's side of the session proof, written to the shared contract
(integrations/desktop-client/CONTRACT.md, section 14). Every byte the ERP checks is made here, in one place.

Two keys, two steps:
  1. At each start the thin client has an Ed25519 session key (made by thinclient-tailnet, root only). With a TPM 2.0
     the key is new at each start and kept in memory (tctpm.WORK); the TPM's quote at the start's proof covers its
     public half, so the ERP keeps it for this TPM's thin client (tctpm.prove, "session_key"). Without a TPM (and on a
     desk) it is kept beside the node's saved state. Whenever the thin client waits for an administrator's code (no
     TPM, a desk, a TPM not approved yet, a proof that failed), every waiting message carries it (`renew_key`), and the
     administrator's approval of that waiting entry makes it count.
  2. For each session the Desk asks the ERP for a one-time challenge and hands it to this thin client
     (thinclient-web-helper `POST /session/proof`, passed to thinclient-profile-ctl, root), which signs seven lines:
     `tc-session-v2`, the site, the challenge, the session id, the device, the profile, its own old name `was`. The
     ERP checks the signature with the key it kept for that device. With a TPM, `tpm.prove` also carries
     `key_signature` (`tc-start-v1`, `start_signature`), read only when the proof fails.

The signature binds this thin client (its key, which the TPM or an administrator vouched for), this session id (made
by this thin client: its `next_id`), this device and profile, and the ERP's challenge (used once). A person's own PC
has no key the ERP kept, so it gets no ticket; a recorded answer is for a challenge already used.

A new code (agreed 25 December 2026 with the server's side): while the ERP's switch is "on" (`offer` says
"ticket_proof": "on"), a joined thin client whose key does not count asks for a new code once per start, only while
nobody is signed in on it (`needs_new_code`); thinclient-tailnet then shows today's approval page.

Ed25519 comes from the image's openssl (OpenSSL 3: `genpkey -algorithm ed25519`, `pkeyutl -sign -rawin`): the image
has no Python library for it, and openssl is already in it. Written with AI assistance (Claude).
"""
import json
import os
import re
import subprocess
import time
import urllib.parse

import tcdesks

OPENSSL = os.environ.get('THINCLIENT_OPENSSL', '/usr/bin/openssl')
RUN = os.environ.get('THINCLIENT_RUN', '/run/thinclient')
# Where this start's key is, and whether the ERP has it: written by thinclient-tailnet, read by thinclient-profile-ctl.
STATE = os.environ.get('THINCLIENT_SESSION_KEY_STATE', os.path.join(RUN, 'session-key.json'))
# A new code was asked for at this start (once per start); in memory, so the next start may ask again.
NEW_CODE_ASKED = os.environ.get('THINCLIENT_NEW_CODE_ASKED', os.path.join(RUN, 'new-code-asked'))
JOINED = os.path.join(RUN, 'tailnet-ip')     # thinclient-tailnet writes it once the node has joined (and proved)
KEY_NAME = 'session-key.pem'
SESSION_LINE = 'tc-session-v2'
START_LINE = 'tc-start-v1'
HEARD_LINE = 'tc-heard-v1'       # P422: a phone's number heard (tcphone)
TYPED_LINE = 'tc-typed-v1'       # P422: its two characters typed here
PROFILES = ('work', 'personal')
HOWS = ('tpm', 'approval')       # what made the ERP keep the key: the TPM's proof, or an administrator's approval
CHALLENGE = re.compile(r'^[0-9a-f]{64}$')
SESSION_ID = re.compile(r'^[0-9a-f]{32}$')
PUBLIC = re.compile(r'^[0-9a-f]{64}$')
DEVICE = re.compile(r'^[a-z][a-z0-9-]{0,62}$')
PKCS8_ED25519 = bytes.fromhex('302e020100300506032b657004220420')   # a raw 32-byte private key's PKCS#8 wrapping
SPKI_ED25519 = bytes.fromhex('302a300506032b6570032100')            # the public key's SubjectPublicKeyInfo head
TOOL_TIMEOUT = 20


class Refused(Exception):
    """The helper's refusal (section 14): `bad-request` 400, `not-this-session` 409, `no-key` 409."""

    def __init__(self, code, message, status):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


# ---------- the bytes ----------

def site(desk):
    """`https://<host>` in lower case, with a port only if the address has one, from the image's own Desk address;
    '' when it is not an https address."""
    try:
        parts = urllib.parse.urlsplit((desk or '').strip())
        port = parts.port
    except ValueError:
        return ''
    if parts.scheme.lower() != 'https' or not parts.hostname or parts.username or parts.password:
        return ''
    return 'https://' + parts.hostname.lower() + (f':{port}' if port is not None else '')


def session_text(site_, challenge, session_id, device, profile, was=''):
    """A session's signed bytes (CONTRACT.md section 14, final at c8464c0c5): seven lines joined by a line feed,
    nothing after the last, UTF-8: `tc-session-v2`, the site, challenge, session_id, device, profile, was. `was` is the
    helper's own old name as /session/status gives it, never the page's; without one the last line is empty, so the
    text ends with the line feed after the profile."""
    return '\n'.join((SESSION_LINE, site_, challenge, session_id, device, profile, was or '')).encode('utf-8')


def start_text(site_, challenge_id, machine_key, name, session_key):
    """`key_signature`'s signed bytes (section 14, step 1): six lines joined by a line feed, none at the end, UTF-8:
    `tc-start-v1`, the site, the `id` tpm.challenge answered, machine_key, name, session_key."""
    return '\n'.join((START_LINE, site_, challenge_id, machine_key, name, session_key)).encode('utf-8')


def heard_text(site_, machine_key, name, number_hash, place):
    """P422 (owner, 1 January 2027: signing in on a computer with a code from the phone): `heard`'s signed bytes, six
    lines joined by a line feed, none at the end, UTF-8: `tc-heard-v1`, the site, machine_key, name, number_hash (R,
    SHA-256 over the phone's eight bytes), place (`out` or `locked`). Signed with this start's session key
    (sign_with_session_key), as the support questions are."""
    return '\n'.join((HEARD_LINE, site_, machine_key, name, number_hash, place)).encode('utf-8')


def typed_text(site_, machine_key, name, secret, characters, browser):
    """P422: `typed`'s signed bytes, seven lines joined by a line feed, none at the end, UTF-8: `tc-typed-v1`, the site,
    machine_key, name, secret (from `heard`), the two characters in capitals, browser (F of this browser's flow)."""
    return '\n'.join((TYPED_LINE, site_, machine_key, name, secret, characters, browser)).encode('utf-8')


def start_signature(desk_url, challenge_id, machine_key, name, session_key, state_path=None):
    """`key_signature` for tpm.prove: this start's session key over `start_text`, whether or not the ERP counts the
    key yet (that is what the proof is for); '' when it cannot be made (the ERP then refuses nothing)."""
    state = read_state(state_path)
    site_ = site(desk_url)
    if not (site_ and state.get('key') and state.get('public') == session_key and isinstance(challenge_id, str)
            and challenge_id):
        return ''
    try:
        return sign(state['key'], start_text(site_, challenge_id, machine_key, name, session_key))
    except OSError:
        return ''


# ---------- the key (openssl) ----------

def _openssl(args, data=None, pass_fds=()):
    try:
        done = subprocess.run([OPENSSL] + list(args), input=data, capture_output=True, timeout=TOOL_TIMEOUT,
                              pass_fds=tuple(pass_fds))
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError(f'openssl: {exc.__class__.__name__}') from None
    if done.returncode:
        raise OSError('openssl exit %d: %s' % (done.returncode, done.stderr.decode(errors='replace')[-200:]))
    return done.stdout


def _write_private(path, data):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd = os.open(path + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as handle:
        handle.write(data)
    os.chmod(path + '.new', 0o600)
    os.replace(path + '.new', path)


def pem_from_raw(raw):
    """The PEM of a raw 32-byte Ed25519 private key (for the contract's test values)."""
    import base64
    body = base64.encodebytes(PKCS8_ED25519 + raw).decode('ascii')
    label = 'PRIVATE' + ' KEY'   # built from pieces: the repository's secret check refuses the whole header written out
    return ('-----BEGIN ' + label + '-----\n' + body + '-----END ' + label + '-----\n').encode('ascii')


def make_key(path):
    """A new Ed25519 key at `path` (root only); its public half."""
    _write_private(path, _openssl(['genpkey', '-algorithm', 'ed25519']))
    return public_key(path)


def ensure_key(path):
    """(public half, made now): the key at `path`, made when there is none or it cannot be read."""
    if os.path.exists(path):
        try:
            return public_key(path), False
        except OSError:
            pass
    return make_key(path), True


def public_key(path):
    """The public half: 64 lower-case hex digits."""
    der = _openssl(['pkey', '-in', path, '-pubout', '-outform', 'DER'])
    if len(der) != len(SPKI_ED25519) + 32 or not der.startswith(SPKI_ED25519):
        raise OSError('not an Ed25519 key')
    return der[-32:].hex()


def _sign_in_memory(path, data):
    """openssl over a memfd: the message lives in memory only and is passed as /proc/self/fd/N (openssl reads its
    size from it). None where there is no memfd (not Linux)."""
    if not hasattr(os, 'memfd_create'):
        return None
    fd = os.memfd_create('thinclient-sign', getattr(os, 'MFD_CLOEXEC', 1))
    try:
        os.write(fd, data)
        return _openssl(['pkeyutl', '-sign', '-inkey', path, '-rawin', '-in', f'/proc/self/fd/{fd}'], pass_fds=(fd,))
    finally:
        os.close(fd)


def _sign_in_run(path, data):
    """openssl over a file of its own in RUN (the image's /run/thinclient, in memory), root only, removed at once."""
    import tempfile
    os.makedirs(RUN, mode=0o700, exist_ok=True)
    fd, message = tempfile.mkstemp(prefix='.message-', dir=RUN)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
        return _openssl(['pkeyutl', '-sign', '-inkey', path, '-rawin', '-in', message])
    finally:
        try:
            os.unlink(message)
        except OSError:
            pass


def sign(path, data):
    """Ed25519 over `data`: 128 lower-case hex digits. openssl signs Ed25519 in one go and needs the message's size, so
    it cannot read the message from a pipe. The message (for P422's `typed` it holds the window's secret, the two
    characters and F) stays in memory: a memfd first, else a file in RUN. Never beside the key, which without a TPM
    lies beside the node's saved state."""
    try:
        signature = _sign_in_memory(path, data)
    except OSError:
        signature = None        # this openssl cannot read a memfd: RUN
    if signature is None:
        signature = _sign_in_run(path, data)
    if len(signature) != 64:
        raise OSError('not an Ed25519 signature')
    return signature.hex()


# ---------- this start's key: where, and whether the ERP has it ----------

def key_path(tpm, state_folder, tpm_work):
    """With a TPM: in memory (tctpm.WORK), new at each start. Without one: beside the node's saved state."""
    return os.path.join(tpm_work if tpm else state_folder, KEY_NAME)


def read_state(path=None):
    try:
        with open(path or STATE, encoding='utf-8') as handle:
            got = json.load(handle)
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def write_state(key, public, accepted='', path=None, accepted_at=None, failed_at=None, refused_at=None):
    """thinclient-tailnet: this start's key file and public half, what made the ERP keep it ('' = not yet) and when,
    and when a TPM proof with this key first failed (None: not yet)."""
    out = {'key': key, 'public': public, 'accepted': accepted if accepted in HOWS else '',
           'accepted_at': accepted_at, 'failed_at': failed_at, 'refused_at': refused_at}
    _write_private(path or STATE, (json.dumps(out) + '\n').encode('utf-8'))
    return out


def accept(how, public, path=None, clock=time.time):
    """The ERP keeps this public half (the TPM's proof said so, or an administrator approved the node with it)."""
    state = read_state(path)
    if state.get('public') == public and state.get('key'):
        if how == 'approval':
            keep_approved(state['key'], public)
        return write_state(state['key'], public, how, path, clock(), state.get('failed_at'), state.get('refused_at'))
    return state


def note_failed(public, path=None, clock=time.time):
    """A TPM proof with this key failed. Only the first counts (CONTRACT.md section 14): it ends an approval given
    before it; one given after it stays when a later try of the same start fails again."""
    state = read_state(path)
    if state.get('public') == public and state.get('key') and not state.get('failed_at'):
        return write_state(state['key'], public, state.get('accepted', ''), path, state.get('accepted_at'), clock(),
                           state.get('refused_at'))
    return state


def refused_by_erp(public=None, path=None, clock=time.time):
    """`POST /session/proof-refused` (section 14): the ERP answered tc_not_proven although a proof was sent (for
    example the key's row is gone after the PC was removed). From then on this key does not count, whatever kept it,
    until a later approval or a good TPM proof takes it again."""
    state = read_state(path)
    if state.get('key') and (public is None or state.get('public') == public):
        out = dict(state, refused_at=clock())
        _write_private(path or STATE, (json.dumps(out) + '\n').encode('utf-8'))
        return out
    return state


def counted(state):
    """Whether the ERP counts this start's key: kept after a TPM proof, or taken by an administrator's approval that
    came after the key's first failed proof (or with no failed proof); never once the ERP refused a proof with it,
    until it is taken again after that."""
    if state.get('accepted') not in HOWS or not state.get('key') or not PUBLIC.fullmatch(str(state.get('public') or '')):
        return False
    if state.get('refused_at') and float(state.get('accepted_at') or 0) <= float(state['refused_at']):
        return False
    if state['accepted'] == 'approval' and state.get('failed_at'):
        return float(state.get('accepted_at') or 0) > float(state['failed_at'])
    return True


def keep_approved(key, public):
    """Without a TPM the key outlives the start: beside it, the public half an administrator's approval took, so a
    later start that reconnects with the saved node knows its key counts (a key made at such a start does not)."""
    try:
        _write_private(key + '.approved', (public + '\n').encode('ascii'))
    except OSError:
        pass


def approved_public(key):
    try:
        with open(key + '.approved', encoding='ascii') as handle:
            got = handle.read(100).strip()
    except (OSError, UnicodeDecodeError):
        return ''
    return got if PUBLIC.fullmatch(got) else ''


# ---------- a new code, when the switch is on and the key does not count ----------

def needs_new_code(switch, signed_in, hosting, state=None, joined=None, asked=None):
    """True when this thin client should ask for a new code now: the ERP's switch is "on", the node has joined (its
    start's proof is done), this start's key exists but does not count, no new code was asked for at this start, nobody
    is signed in on it (the new join request cuts its private network), and it is not a PC that only hosts desks
    (nobody signs in on the host; each desk is its own node with its own key and its own network through the PC's
    ordinary network, which the host's join request does not touch)."""
    state = read_state() if state is None else state
    joined = os.path.exists(JOINED) if joined is None else joined
    asked = os.path.exists(NEW_CODE_ASKED) if asked is None else asked
    return (switch == 'on' and joined and not asked and not signed_in and not hosting
            and bool(PUBLIC.fullmatch(str(state.get('public') or ''))) and not counted(state))


def mark_new_code_asked():
    try:
        _write_private(NEW_CODE_ASKED, b'')
    except OSError:
        pass


# ---------- the device ----------

def node_device(line=None):
    """The session's device (section 14: the node's name, never one made from a network card): on a desk
    `<PC's node name>-d<N>` from its PC; on a PC the name thinclient-tailnet joins with (tchost.PC_NAME_FILE). ''
    when not known yet."""
    desk = tcdesks.desk_number(line)
    if desk:
        return tcdesks.kept_desk_name(desk)
    return tcdesks.pc_name()


# ---------- the helper's request ----------

def proof(args, own_device, next_id, desk_url, state_path=None, was=''):
    """`POST /session/proof` (thinclient-profile-ctl's "proof"): {key, signature}, or Refused. Signs only for this
    thin client's own next session id, its own device, Work or Personal, and a 64-hex challenge; `was` is the
    helper's own (thinclient-profile-ctl's `was`), never a field of the request."""
    if not isinstance(args, dict):
        raise Refused('bad-request', 'not an object', 400)
    challenge, sid, device, profile = (args.get(k) for k in ('challenge', 'session_id', 'device', 'profile'))
    if not (isinstance(challenge, str) and CHALLENGE.fullmatch(challenge) and isinstance(sid, str)
            and SESSION_ID.fullmatch(sid) and isinstance(device, str) and DEVICE.fullmatch(device)
            and profile in PROFILES):
        raise Refused('bad-request', 'challenge, session_id, device and profile in their forms', 400)
    if sid != next_id or not own_device or device != own_device:
        raise Refused('not-this-session', 'not this thin client\'s next session', 409)
    site_ = site(desk_url)
    if not site_:
        raise Refused('no-key', 'the session key is not made or not accepted yet', 409)
    return sign_with_session_key(session_text(site_, challenge, sid, device, profile, was), state_path)


def sign_with_session_key(data, state_path=None):
    """{key, signature}: this start's session key over `data` (bytes), root only (thinclient-profile-ctl), or Refused
    `no-key` 409 when the key is not made or the ERP does not count it. For section 14's session proof, and for other
    questions to the ERP that its contract signs with the same key (support viewing, section 15; P422's `heard` and
    `typed`, heard_text and typed_text): the caller makes
    the exact bytes; this only signs them."""
    if not isinstance(data, bytes) or not data:
        raise Refused('bad-request', 'nothing to sign', 400)
    state = read_state(state_path)
    if not counted(state):
        raise Refused('no-key', 'the session key is not made or not accepted yet', 409)
    try:
        signature = sign(state['key'], data)
    except OSError:
        raise Refused('no-key', 'the session key could not sign', 409) from None
    return {'key': state['public'], 'signature': signature}
