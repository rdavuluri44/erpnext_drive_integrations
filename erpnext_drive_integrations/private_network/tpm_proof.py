"""A thin client proves itself with its PC's TPM 2.0 (P366, steps 1-4), checked on the server. No Frappe.

Owner, 22 December 2026: "build to include below for a tpm proven pc: i) skip admin approve ii) login to vpn well
before user signin"; 23 December 2026: "steps 3 and 4 on from day 1 / we do this way". The shape agreed with the
developer's agent on #225 (22 December 2026): the first approval of a new PC stays (a proof shows "a genuine thin
client", not "our PC"), its code comes from the TPM's own key, and after it a proven PC approves itself and renews its
private-network key at start. A failed proof always means today's approval page, never a blocked PC.

What the proof is: the PC's TPM makes its endorsement key (EK, the TPM's own identity, from the standard template) and
an attestation key (AK: restricted, signing only, never leaves the TPM). The server answers with a credential only that
TPM can open for that AK (TPM2_MakeCredential; the PC's TPM2_ActivateCredential), so the AK is bound to the EK
(condition b). The PC then quotes PCRs 4, 7 and 9 (SHA-256) over a value that holds the credential's secret, its
approval code, its machine key and its node name, and sends its start log (the firmware's event log). The server
checks, in this order, and stops at the first failure with one code:

  challenge_unknown     the challenge id is unknown, used already or older than CHALLENGE_SECONDS
  secret_mismatch       the secret is not the credential's: the AK is not in the TPM of that EK
  quote_malformed       the quote or its signature cannot be read
  quote_signer          the quote is not the AK's (another key signed it, or its signer name is another key's)
  quote_signature       the signature does not verify with the AK
  quote_nonce           the quote is not over this challenge, code, machine key and node name
  quote_pcrs            the quote is not over exactly PCRs 4, 7 and 9 of the SHA-256 bank
  log_malformed         the start log cannot be read
  log_mismatch          the start log does not add up to the quoted PCRs
  secure_boot_off       the start log does not show Secure Boot on
  start_programs        the boot programs (shim, systemd-boot) are not ones we released, or the start ran other
                        programs than the firmware's own the TPM was approved with
  start_kernel          the kernel is not one we released
  start_initrd          the start-up files are not ones we released
  start_cmdline         the command line is not a released one with only what a normal start adds

and at the challenge, before it: ek_malformed, ek_not_standard (not an RSA 2048 EK made from the standard template),
ak_malformed, ak_not_attestation (not a restricted signing key that never leaves the TPM), not_a_thin_client (a field
not in its form). Condition (c), the start-log changes allowed without an approval: a Secure Boot key or block-list
update (PCR 7) is allowed, Secure Boot staying on; the boot programs, kernel, start-up files and command line only as
released (`released` below, from the release's starts.json). A vault that does not open never alone gets a new key:
the start itself must pass these checks.

The EK certificate (conditions b and e): checked against the makers' roots at the admin's first approval
(tpm_makers.py); a TPM without one, or whose chain cannot be checked, is pinned by its key (condition a: the six
characters the admin types are the EK's code). Either way the proof here is the same.

Written with AI assistance (Claude).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import struct

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
try:   # CFB moved to the "decrepit" modes in cryptography 47 and leaves the old place in 49; the TPM's KDFa needs it
    from cryptography.hazmat.decrepit.ciphers.modes import CFB
except ImportError:   # an older cryptography (the ERP's pinned one may be)
    from cryptography.hazmat.primitives.ciphers.modes import CFB

TPM_ALG_RSA, TPM_ALG_SHA256, TPM_ALG_NULL = 0x0001, 0x000B, 0x0010
TPM_ALG_AES, TPM_ALG_CFB, TPM_ALG_RSASSA, TPM_ALG_ECC = 0x0006, 0x0043, 0x0014, 0x0023
TPM_GENERATED = 0xFF544347
TPM_ST_ATTEST_QUOTE = 0x8018
FIXED_TPM, FIXED_PARENT, SENSITIVE_ORIGIN = 1 << 1, 1 << 4, 1 << 5
ADMIN_WITH_POLICY, RESTRICTED, DECRYPT, SIGN = 1 << 7, 1 << 16, 1 << 17, 1 << 18
# The standard EK template's policy (TCG EK Credential Profile, template L-1): PolicySecret(TPM_RH_ENDORSEMENT)
EK_POLICY = bytes.fromhex('837197674484b3f81a90cc8d46a5d724fd52d76e06520b64f2a1da1b331469aa')
QUOTED_PCRS = (4, 7, 9)
CREDENTIAL_MAGIC, CREDENTIAL_VERSION = 0xBADCC0DE, 1   # tpm2-tools' credential file (tpm2_makecredential's output)
CHALLENGE_SECONDS = 120   # fixed: the PC answers within seconds; an old challenge is never taken
SECRET_BYTES = 32
CODE_PREFIX = b'thinclient-tpm-code-v1\0'
NONCE_PREFIX = b'thinclient-tpm-proof-v1\0'
CODE_LETTERS = 6          # the admin types the code's last six characters (thinclient_approval.TYPED)
LOG_MAX = 512 * 1024      # a firmware's start log is tens of kilobytes
EV_NO_ACTION, EV_EVENT_TAG = 0x3, 0x6
EV_EFI_VARIABLE_DRIVER_CONFIG, EV_EFI_BOOT_SERVICES_APPLICATION = 0x80000001, 0x80000003
DIGEST_SIZES = {0x0004: 20, 0x000B: 32, 0x000C: 48, 0x000D: 64, 0x0012: 32}
HEX64 = re.compile(r'[0-9a-f]{64}')
# What a normal start adds to a released command line (tcsdboot.OWN_KEYS less the tools' and the menu's marks).
START_KEYS = ('panic', 'live-media', 'live-media-path', 'tc_slot', 'tc_boot', 'tc_loader', 'tc_route', 'tc_data',
              'vt.global_cursor_default', 'initrd', 'tc_list', 'tc_keywait', 'tc_wait', 'tc_esp')
START_WORDS = ('toram',)
# Never on a start that approves itself: a tool's start, our menu, another target (tcsdboot.OWN_KEYS keeps the rest).
REFUSED_KEYS = ('tc_mode', 'systemd.unit', 'tc_menu', 'tc_os', 'tc_check', 'init', 'rdinit', 'BOOT_IMAGE')


class Refused(Exception):
    def __init__(self, code, detail=''):
        super().__init__(detail or code)
        self.code = code


# ---------- TPM structures (TPM 2.0 Part 2) ----------

class _Reader:
    def __init__(self, data, code):
        self.data, self.pos, self.code = data, 0, code

    def take(self, size):
        if size < 0 or self.pos + size > len(self.data):
            raise Refused(self.code, 'too short')
        out = self.data[self.pos:self.pos + size]
        self.pos += size
        return out

    def u8(self):
        return self.take(1)[0]

    def u16(self):
        return struct.unpack('>H', self.take(2))[0]

    def u32(self):
        return struct.unpack('>I', self.take(4))[0]

    def u64(self):
        return struct.unpack('>Q', self.take(8))[0]

    def sized(self):
        return self.take(self.u16())

    def done(self):
        if self.pos != len(self.data):
            raise Refused(self.code, 'extra bytes')


def public_area(blob, code):
    """TPMT_PUBLIC from a TPM2B_PUBLIC (tpm2-tools' "tss" file) or a bare TPMT_PUBLIC; the bare form names the key."""
    if len(blob) >= 2 and struct.unpack('>H', blob[:2])[0] == len(blob) - 2:
        blob = blob[2:]
    reader = _Reader(blob, code)
    kind, name_alg, attributes = reader.u16(), reader.u16(), reader.u32()
    policy = reader.sized()
    out = {'type': kind, 'name_alg': name_alg, 'attributes': attributes, 'policy': policy, 'bytes': blob}
    if kind != TPM_ALG_RSA:
        raise Refused(code, 'not an RSA key')
    symmetric = reader.u16()
    out['symmetric'] = (symmetric,) if symmetric == TPM_ALG_NULL else (symmetric, reader.u16(), reader.u16())
    scheme = reader.u16()
    out['scheme'] = (scheme,) if scheme == TPM_ALG_NULL else (scheme, reader.u16())
    out['bits'], exponent = reader.u16(), reader.u32()
    out['exponent'] = exponent or 65537
    out['modulus'] = reader.sized()
    reader.done()
    return out


def name(area):
    """The key's TPM name: its name algorithm, then the hash of its TPMT_PUBLIC."""
    if area['name_alg'] != TPM_ALG_SHA256:
        raise Refused('ak_malformed', 'name algorithm is not SHA-256')
    return struct.pack('>H', TPM_ALG_SHA256) + hashlib.sha256(area['bytes']).digest()


TPM_RH_ENDORSEMENT = 0x4000000B


def qualified_name(ek_name, ak_name):
    """The AK's qualified name, which a quote carries as its signer (TPM 2.0 Part 1, 16: QN(child) = nameAlg ||
    H(QN(parent) || Name(child)); a hierarchy's QN is its handle). tpm2_createak makes the AK under the EK, a primary
    key of the endorsement hierarchy. Found by the swtpm test of 24 December 2026: the plain name is not the signer."""
    def child(parent_qn, child_name):
        return struct.pack('>H', TPM_ALG_SHA256) + hashlib.sha256(parent_qn + child_name).digest()
    return child(child(struct.pack('>I', TPM_RH_ENDORSEMENT), ek_name), ak_name)


def rsa_key(area, code):
    try:
        return rsa.RSAPublicNumbers(area['exponent'], int.from_bytes(area['modulus'], 'big')).public_key()
    except ValueError:
        raise Refused(code, 'not a usable RSA key') from None


def check_ek(blob):
    """The EK, from the standard RSA 2048 template (TCG EK Credential Profile L-1). Returns its area."""
    area = public_area(blob, 'ek_malformed')
    want = FIXED_TPM | FIXED_PARENT | SENSITIVE_ORIGIN | ADMIN_WITH_POLICY | RESTRICTED | DECRYPT
    if (area['attributes'] & want) != want or area['attributes'] & SIGN or area['name_alg'] != TPM_ALG_SHA256 \
            or area['policy'] != EK_POLICY or area['symmetric'] != (TPM_ALG_AES, 128, TPM_ALG_CFB) \
            or area['bits'] != 2048:
        raise Refused('ek_not_standard')
    rsa_key(area, 'ek_malformed')
    return area


def check_ak(blob):
    """The AK: a restricted signing key made in the TPM that never leaves it, RSASSA with SHA-256."""
    area = public_area(blob, 'ak_malformed')
    want = FIXED_TPM | FIXED_PARENT | SENSITIVE_ORIGIN | RESTRICTED | SIGN
    if (area['attributes'] & want) != want or area['attributes'] & DECRYPT or area['name_alg'] != TPM_ALG_SHA256 \
            or area['scheme'] != (TPM_ALG_RSASSA, TPM_ALG_SHA256) or area['bits'] < 2048:
        raise Refused('ak_not_attestation')
    rsa_key(area, 'ak_malformed')
    return area


def tpm_id(ek_area):
    """The TPM's identity as the server keeps it: SHA-256 of its EK's TPMT_PUBLIC (64 hex)."""
    return hashlib.sha256(ek_area['bytes']).hexdigest()


def tpm_code(ek_area):
    """The six characters the approval page adds to the control server's code (condition a): from the EK, so the
    admin's typed match approves this exact TPM. Base32 (no 0, 1, 8 or 9 to mishear); the PC makes the same."""
    digest = hashlib.sha256(CODE_PREFIX + ek_area['bytes']).digest()
    return base64.b32encode(digest).decode('ascii')[:CODE_LETTERS]


# ---------- the credential (TPM 2.0 Part 1, 24: credential protection) ----------

def kdfa(key, label, context_u, context_v, bits):
    """SP 800-108 counter-mode KDF with HMAC-SHA256, as the TPM's KDFa (label with its terminating zero)."""
    out, counter = b'', 0
    while len(out) * 8 < bits:
        counter += 1
        out += hmac.new(key, struct.pack('>I', counter) + label + b'\0' + context_u + context_v
                        + struct.pack('>I', bits), hashlib.sha256).digest()
    return out[:bits // 8]


def make_credential(ek_area, ak_name, secret, seed=None):
    """TPM2_MakeCredential in software: (TPM2B_ID_OBJECT, TPM2B_ENCRYPTED_SECRET), which only the TPM holding the EK
    opens, and only for the key named ak_name (TPM2_ActivateCredential)."""
    seed = seed if seed is not None else os.urandom(32)
    encrypted_seed = rsa_key(ek_area, 'ek_malformed').encrypt(seed, padding.OAEP(
        mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=b'IDENTITY\0'))
    sym = kdfa(seed, b'STORAGE', ak_name, b'', 128)
    encryptor = Cipher(algorithms.AES(sym), CFB(b'\0' * 16)).encryptor()
    enc_identity = encryptor.update(struct.pack('>H', len(secret)) + secret) + encryptor.finalize()
    hmac_key = kdfa(seed, b'INTEGRITY', b'', b'', 256)
    outer = hmac.new(hmac_key, enc_identity + ak_name, hashlib.sha256).digest()
    id_object = struct.pack('>H', len(outer)) + outer + enc_identity
    return id_object, encrypted_seed


def credential_file(id_object, encrypted_seed):
    """tpm2-tools' credential file, as tpm2_activatecredential -i reads it."""
    return (struct.pack('>II', CREDENTIAL_MAGIC, CREDENTIAL_VERSION) + struct.pack('>H', len(id_object)) + id_object
            + struct.pack('>H', len(encrypted_seed)) + encrypted_seed)


def nonce(secret, code, machine_key, node_name, session_key=''):
    """What the quote must be over (its qualifying data): the credential's secret and the PC's request; with a session key
    (P394) that too, so nobody on the way can put another in its place."""
    return hashlib.sha256(NONCE_PREFIX + secret + b'\0' + code.encode() + b'\0' + machine_key.encode() + b'\0'
                          + node_name.encode() + (b'\0' + session_key.encode() if session_key else b'')).digest()


# ---------- the quote ----------

def parse_attest(blob):
    reader = _Reader(blob, 'quote_malformed')
    magic, kind = reader.u32(), reader.u16()
    signer, extra = reader.sized(), reader.sized()
    reader.u64(), reader.u32(), reader.u32(), reader.u8()   # clockInfo
    reader.u64()                                            # firmwareVersion
    if magic != TPM_GENERATED or kind != TPM_ST_ATTEST_QUOTE:
        raise Refused('quote_malformed', 'not a quote the TPM made')
    selection = []
    for _ in range(reader.u32()):
        alg, size = reader.u16(), reader.u8()
        bits = reader.take(size)
        selection.append((alg, tuple(i for i in range(size * 8) if bits[i // 8] >> (i % 8) & 1)))
    digest = reader.sized()
    reader.done()
    return {'signer': signer, 'extra': extra, 'selection': selection, 'pcr_digest': digest}


def parse_signature(blob):
    """TPMT_SIGNATURE (tpm2-tools' "tss" output): RSASSA with SHA-256 only."""
    reader = _Reader(blob, 'quote_malformed')
    alg, hash_alg = reader.u16(), reader.u16()
    if alg != TPM_ALG_RSASSA or hash_alg != TPM_ALG_SHA256:
        raise Refused('quote_malformed', 'not an RSASSA SHA-256 signature')
    signature = reader.sized()
    reader.done()
    return signature


# ---------- the start log (TCG PC Client, crypto-agile) ----------

def parse_log(blob):
    """[(pcr, type, sha256 digest, data)] of the firmware's event log (the same reading as the thin client's tcseal)."""
    if not 32 <= len(blob) <= LOG_MAX:
        raise Refused('log_malformed', 'no log, or too long')
    try:
        off = 8 + 20
        size = struct.unpack_from('<I', blob, off)[0]
        if not blob[off + 4:off + 4 + size].startswith(b'Spec ID Event03'):
            raise Refused('log_malformed', 'not crypto-agile')
        off += 4 + size
        events = []
        while off + 12 <= len(blob):
            pcr, kind, count = struct.unpack_from('<III', blob, off)
            off += 12
            digest = None
            for _ in range(count):
                alg = struct.unpack_from('<H', blob, off)[0]
                if alg not in DIGEST_SIZES:
                    raise Refused('log_malformed', 'unknown hash')
                if alg == TPM_ALG_SHA256:
                    digest = blob[off + 2:off + 34]
                off += 2 + DIGEST_SIZES[alg]
            if off + 4 > len(blob):
                break
            size = struct.unpack_from('<I', blob, off)[0]
            data = blob[off + 4:off + 4 + size]
            off += 4 + size
            if count == 0 and size == 0:
                break
            if digest is None and kind != EV_NO_ACTION:
                raise Refused('log_malformed', 'no SHA-256 digest')
            events.append((pcr, kind, digest, data))
    except struct.error:
        raise Refused('log_malformed', 'cut short') from None
    return events


def replay(events, pcr):
    value = b'\0' * 32
    for number, kind, digest, _ in events:
        if number == pcr and kind != EV_NO_ACTION:
            value = hashlib.sha256(value + digest).digest()
    return value


def secure_boot_on(events):
    """The firmware's SecureBoot variable, as measured into PCR 7 (UEFI_VARIABLE_DATA), is 1."""
    for pcr, kind, _, data in events:
        if pcr != 7 or kind != EV_EFI_VARIABLE_DRIVER_CONFIG or len(data) < 32:
            continue
        chars, size = struct.unpack_from('<QQ', data, 16)
        if 32 + chars * 2 + size > len(data):
            continue
        if data[32:32 + chars * 2].decode('utf-16-le', 'replace').rstrip('\0') == 'SecureBoot':
            return data[32 + chars * 2:32 + chars * 2 + size] == b'\x01'
    return False


def _tag(data):
    return data[8:].rstrip(b'\0')


def start_of(events):
    """What started, from the log: the firmware's own programs, shim, systemd-boot, the kernel (PCR 4), the command
    line and the start-up files (PCR 9, the kernel's EFI stub: exactly those two events)."""
    programs = [d.hex() for p, k, d, _ in events if p == 4 and k == EV_EFI_BOOT_SERVICES_APPLICATION]
    nine = [(k, d, data) for p, k, d, data in events if p == 9 and k != EV_NO_ACTION]
    if len(programs) < 3:
        raise Refused('start_programs', 'fewer than three programs')
    if [k for k, _, _ in nine] != [EV_EVENT_TAG, EV_EVENT_TAG] or _tag(nine[0][2]) != b'LOADED_IMAGE::LoadOptions' \
            or _tag(nine[1][2]) != b'Linux initrd':
        raise Refused('start_cmdline', 'PCR 9 is not the command line and the start-up files alone')
    return {'firmware': programs[:-3], 'shim': programs[-3], 'loader': programs[-2], 'kernel': programs[-1],
            'cmdline': nine[0][1].hex(), 'initrd': nine[1][1].hex()}


def cmdline_digest(text):
    """What the kernel's EFI stub measures for a command line: UTF-16 with its closing zero (tcseal.cmdline_digest)."""
    return hashlib.sha256((text + '\0').encode('utf-16-le')).digest()


def base_cmdline(text):
    """A start's command line without what a normal start adds; None when it carries a key no self-approving start
    may have (a tool, our menu, another target)."""
    words = []
    for word in text.split():
        key = word.split('=', 1)[0]
        if key in REFUSED_KEYS:
            return None
        if key in START_KEYS or word in START_WORDS:
            continue
        words.append(word)
    return ' '.join(words)


def released_start(start, cmdline, released, firmware_ok):
    """Condition (c): every part of this start is one we released (any release: boot programs and the system update
    on their own), and the firmware ran no programs of its own but those the TPM was approved with."""
    def known(key):
        return {r.get(key) for r in released if isinstance(r, dict)}
    if start['shim'] not in known('shim') or start['loader'] not in known('loader') \
            or not set(start['firmware']) <= set(firmware_ok):
        raise Refused('start_programs')
    if start['kernel'] not in known('kernel'):
        raise Refused('start_kernel')
    if start['initrd'] not in known('initrd'):
        raise Refused('start_initrd')
    base = base_cmdline(cmdline or '')
    if cmdline_digest(cmdline or '').hex() != start['cmdline'] or base is None or base not in known('cmdline'):
        raise Refused('start_cmdline')


def verify(challenge, secret, quote, signature, log, cmdline, released, firmware_ok=(), now=None):
    """The proof, checked in the order above. challenge: what `start_challenge` kept ({secret_sha256, ak, ek_name,
    code, machine_key, name, at}); returns {'start': ..., 'secure_boot': True} or raises Refused with its code. The start-log
    check (start_*) runs only when `released` is given (None: the proof only, as for recording a new TPM)."""
    import time
    now = time.time() if now is None else now
    if not isinstance(challenge, dict) or now - float(challenge.get('at') or 0) > CHALLENGE_SECONDS:
        raise Refused('challenge_unknown')
    if not hmac.compare_digest(hashlib.sha256(secret).hexdigest(), challenge.get('secret_sha256') or ''):
        raise Refused('secret_mismatch')
    ak_area = public_area(base64.b64decode(challenge['ak']), 'ak_malformed')
    attest, raw_signature = parse_attest(quote), parse_signature(signature)
    try:
        signer = qualified_name(bytes.fromhex(challenge.get('ek_name') or ''), name(ak_area))
    except ValueError:
        raise Refused('challenge_unknown') from None
    if not hmac.compare_digest(attest['signer'], signer):
        raise Refused('quote_signer')
    try:
        rsa_key(ak_area, 'ak_malformed').verify(raw_signature, quote, padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature:
        raise Refused('quote_signature') from None
    want = nonce(secret, challenge['code'], challenge['machine_key'], challenge['name'],
                 challenge.get('session_key') or '')
    if not hmac.compare_digest(attest['extra'], want):
        raise Refused('quote_nonce')
    if attest['selection'] != [(TPM_ALG_SHA256, QUOTED_PCRS)]:
        raise Refused('quote_pcrs')
    events = parse_log(log)
    values = b''.join(replay(events, pcr) for pcr in QUOTED_PCRS)
    if not hmac.compare_digest(hashlib.sha256(values).digest(), attest['pcr_digest']):
        raise Refused('log_mismatch')
    if not secure_boot_on(events):
        raise Refused('secure_boot_off')
    try:
        start = start_of(events)
    except Refused:
        if released is not None:
            raise
        start = {}
    if released is not None:
        released_start(start, cmdline, released, firmware_ok)
    return {'start': start}


def released_entry(data):
    """One release's starts.json (integrations/thinclient/release_starts.py), checked: {version, shim, loader, kernel,
    initrd, cmdline}. Raises ValueError."""
    if not isinstance(data, dict):
        raise ValueError('starts.json must be an object')
    out = {'version': str(data.get('version') or '')}
    if not re.fullmatch(r'[0-9]{8}-[0-9a-f]{7,40}[a-z]?', out['version']):
        raise ValueError('version: a release id such as 20261224-cd6037f')
    for key in ('shim', 'loader', 'kernel', 'initrd'):
        value = str(data.get(key) or '').lower()
        if not HEX64.fullmatch(value):
            raise ValueError(f'{key}: 64 hexadecimal digits')
        out[key] = value
    cmdline = data.get('cmdline')
    base = base_cmdline(cmdline) if isinstance(cmdline, str) and len(cmdline) <= 2000 else None
    if not base:
        raise ValueError('cmdline: the release\'s own command line (no tool\'s or menu\'s keys)')
    out['cmdline'] = base   # kept without what a start adds, as a start's line is compared
    return out
