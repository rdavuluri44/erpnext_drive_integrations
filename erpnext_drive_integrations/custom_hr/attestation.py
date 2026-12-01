"""Android hardware key attestation, checked on the server (P135).

The phone app makes a key pair inside its secure hardware (the TEE or StrongBox) with a one-time challenge from the
server, and sends the key's certificate chain. The hardware signs a description of the key, the app and the phone's
boot state into the first certificate (the KeyDescription extension, OID 1.3.6.1.4.1.11129.2.1.17), and the chain
ends at one of Google's hardware attestation roots. ``verify`` checks the chain and that description, so the server
sends face data only to a genuine, locked phone with an unmodified system, running our app signed with our key, and
only for the challenge it handed out. The caller encrypts to ``Verdict.public_key_der``.

Pure Python on ``cryptography`` (a Frappe dependency, pinned there as ``cryptography~=50.0.0``); no Frappe imports,
so it is tested offline. The KeyDescription is read with the small DER reader below, not a general ASN.1 library.

Failure codes (``Verdict.code``; ``ok`` on success). The checks run in this order and stop at the first failure:

  chain_empty            no certificates given, or an item is not bytes
  chain_malformed        a certificate is not valid DER X.509, or the chain is longer than 10
  chain_order            a certificate is not signed by the next one, but by another one in the chain (wrong order)
  chain_signature        a certificate's signature does not verify with the next certificate's key
  not_yet_valid          ``now`` is before a certificate's validity period
  expired                ``now`` is after a certificate's validity period
  untrusted_root         the last certificate's public key is not one of GOOGLE_ROOTS, or it is not self-signed
  revoked                a certificate's serial number is in ``revoked``
  extension_missing      the first certificate (the key's own) has no KeyDescription
  extension_not_leaf     another certificate in the chain also carries a KeyDescription (a key attesting a fake
                         certificate it signed itself)
  extension_malformed    the KeyDescription cannot be read
  attestation_version    attestation version below 3 (Keymaster 3 and older)
  challenge_mismatch     attestationChallenge is not ``challenge``
  security_level         attestationSecurityLevel or keyMintSecurityLevel below ``minimum_security`` (Software fails)
  root_of_trust_missing  no rootOfTrust in the hardware-enforced list
  device_unlocked        rootOfTrust.deviceLocked is false (unlocked bootloader)
  boot_state             rootOfTrust.verifiedBootState is not Verified (SelfSigned, Unverified or Failed)
  app_id_missing         no attestationApplicationId in the software-enforced list, or it cannot be read
  package_mismatch       attestationApplicationId does not name ``package``
  signature_mismatch     none of the app's signing certificate digests is in ``signing_cert_sha256``
  patch_level_missing    ``minimum_patch_level`` is set but the hardware-enforced list has no osPatchLevel
  patch_level            osPatchLevel below ``minimum_patch_level``

Arguments that are wrong in themselves (an empty challenge, package or digest set, a digest that is not 64 hex
characters, an unknown ``minimum_security``) raise ``ValueError``: that is a mistake in the calling code, not a phone
to refuse. A failed Verdict carries the device details read so far (for the log) but never ``public_key_der``.

Reference: https://source.android.com/docs/security/features/keystore/attestation (schema, tag numbers) and
https://developer.android.com/privacy-and-security/security-key-attestation (roots, revocation list).
"""
from __future__ import annotations

import hmac
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, ed448, rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

KEY_DESCRIPTION_OID = x509.ObjectIdentifier('1.3.6.1.4.1.11129.2.1.17')
MAX_CHAIN = 10
MIN_ATTESTATION_VERSION = 3   # Keymaster 4.0; KeyMint 1-4 report 100, 200, 300, 400

# Google hardware attestation roots, as published on
# https://developer.android.com/privacy-and-security/security-key-attestation ("Root Certificates") and in
# https://android.googleapis.com/attestation/root ; fetched 30 November 2026. Matched by public key: the RSA root
# has been reissued (2016, 2019, 2021, 2022) with the same key, so this one copy covers chains ending in any of them.
GOOGLE_ROOTS = (
    # RSA 4096, subject serialNumber=f92009e853b6b045, valid 2022-03-20 to 2042-03-15,
    # SHA-256 of the certificate cedb1cb6dc896ae5ec797348bce9286753c2b38ee71ce0fbe34a9a1248800dfc
    """-----BEGIN CERTIFICATE-----
MIIFHDCCAwSgAwIBAgIJAPHBcqaZ6vUdMA0GCSqGSIb3DQEBCwUAMBsxGTAXBgNV
BAUTEGY5MjAwOWU4NTNiNmIwNDUwHhcNMjIwMzIwMTgwNzQ4WhcNNDIwMzE1MTgw
NzQ4WjAbMRkwFwYDVQQFExBmOTIwMDllODUzYjZiMDQ1MIICIjANBgkqhkiG9w0B
AQEFAAOCAg8AMIICCgKCAgEAr7bHgiuxpwHsK7Qui8xUFmOr75gvMsd/dTEDDJdS
Sxtf6An7xyqpRR90PL2abxM1dEqlXnf2tqw1Ne4Xwl5jlRfdnJLmN0pTy/4lj4/7
tv0Sk3iiKkypnEUtR6WfMgH0QZfKHM1+di+y9TFRtv6y//0rb+T+W8a9nsNL/ggj
nar86461qO0rOs2cXjp3kOG1FEJ5MVmFmBGtnrKpa73XpXyTqRxB/M0n1n/W9nGq
C4FSYa04T6N5RIZGBN2z2MT5IKGbFlbC8UrW0DxW7AYImQQcHtGl/m00QLVWutHQ
oVJYnFPlXTcHYvASLu+RhhsbDmxMgJJ0mcDpvsC4PjvB+TxywElgS70vE0XmLD+O
JtvsBslHZvPBKCOdT0MS+tgSOIfga+z1Z1g7+DVagf7quvmag8jfPioyKvxnK/Eg
sTUVi2ghzq8wm27ud/mIM7AY2qEORR8Go3TVB4HzWQgpZrt3i5MIlCaY504LzSRi
igHCzAPlHws+W0rB5N+er5/2pJKnfBSDiCiFAVtCLOZ7gLiMm0jhO2B6tUXHI/+M
RPjy02i59lINMRRev56GKtcd9qO/0kUJWdZTdA2XoS82ixPvZtXQpUpuL12ab+9E
aDK8Z4RHJYYfCT3Q5vNAXaiWQ+8PTWm2QgBR/bkwSWc+NpUFgNPN9PvQi8WEg5Um
AGMCAwEAAaNjMGEwHQYDVR0OBBYEFDZh4QB8iAUJUYtEbEf/GkzJ6k8SMB8GA1Ud
IwQYMBaAFDZh4QB8iAUJUYtEbEf/GkzJ6k8SMA8GA1UdEwEB/wQFMAMBAf8wDgYD
VR0PAQH/BAQDAgIEMA0GCSqGSIb3DQEBCwUAA4ICAQB8cMqTllHc8U+qCrOlg3H7
174lmaCsbo/bJ0C17JEgMLb4kvrqsXZs01U3mB/qABg/1t5Pd5AORHARs1hhqGIC
W/nKMav574f9rZN4PC2ZlufGXb7sIdJpGiO9ctRhiLuYuly10JccUZGEHpHSYM2G
tkgYbZba6lsCPYAAP83cyDV+1aOkTf1RCp/lM0PKvmxYN10RYsK631jrleGdcdkx
oSK//mSQbgcWnmAEZrzHoF1/0gso1HZgIn0YLzVhLSA/iXCX4QT2h3J5z3znluKG
1nv8NQdxei2DIIhASWfu804CA96cQKTTlaae2fweqXjdN1/v2nqOhngNyz1361mF
mr4XmaKH/ItTwOe72NI9ZcwS1lVaCvsIkTDCEXdm9rCNPAY10iTunIHFXRh+7KPz
lHGewCq/8TOohBRn0/NNfh7uRslOSZ/xKbN9tMBtw37Z8d2vvnXq/YWdsm1+JLVw
n6yYD/yacNJBlwpddla8eaVMjsF6nBnIgQOf9zKSe06nSTqvgwUHosgOECZJZ1Eu
zbH4yswbt02tKtKEFhx+v+OTge/06V+jGsqTWLsfrOCNLuA8H++z+pUENmpqnnHo
vaI47gC+TNpkgYGkkBT6B/m/U01BuOBBTzhIlMEZq9qkDWuM2cA5kW5V3FJUcfHn
w1IdYIg2Wxg7yHcQZemFQg==
-----END CERTIFICATE-----""",
    # ECDSA P-384, subject CN=Key Attestation CA1, OU=Android, O=Google LLC, C=US, valid 2025-07-17 to 2035-07-15,
    # signs new chains from 1 February 2026,
    # SHA-256 of the certificate 6d9db4ce6c5c0b293166d08986e05774a8776ceb525d9e4329520de12ba4bcc0
    """-----BEGIN CERTIFICATE-----
MIICIjCCAaigAwIBAgIRAISp0Cl7DrWK5/8OgN52BgUwCgYIKoZIzj0EAwMwUjEc
MBoGA1UEAwwTS2V5IEF0dGVzdGF0aW9uIENBMTEQMA4GA1UECwwHQW5kcm9pZDET
MBEGA1UECgwKR29vZ2xlIExMQzELMAkGA1UEBhMCVVMwHhcNMjUwNzE3MjIzMjE4
WhcNMzUwNzE1MjIzMjE4WjBSMRwwGgYDVQQDDBNLZXkgQXR0ZXN0YXRpb24gQ0Ex
MRAwDgYDVQQLDAdBbmRyb2lkMRMwEQYDVQQKDApHb29nbGUgTExDMQswCQYDVQQG
EwJVUzB2MBAGByqGSM49AgEGBSuBBAAiA2IABCPaI3FO3z5bBQo8cuiEas4HjqCt
G/mLFfRT0MsIssPBEEU5Cfbt6sH5yOAxqEi5QagpU1yX4HwnGb7OtBYpDTB57uH5
Eczm34A5FNijV3s0/f0UPl7zbJcTx6xwqMIRq6NCMEAwDwYDVR0TAQH/BAUwAwEB
/zAOBgNVHQ8BAf8EBAMCAQYwHQYDVR0OBBYEFFIyuyz7RkOb3NaBqQ5lZuA0QepA
MAoGCCqGSM49BAMDA2gAMGUCMETfjPO/HwqReR2CS7p0ZWoD/LHs6hDi422opifH
EUaYLxwGlT9SLdjkVpz0UUOR5wIxAIoGyxGKRHVTpqpGRFiJtQEOOTp/+s1GcxeY
uR2zh/80lQyu9vAFCj6E4AXc+osmRg==
-----END CERTIFICATE-----""",
)

SECURITY_LEVELS = {0: 'Software', 1: 'TrustedEnvironment', 2: 'StrongBox'}
_RANK = {'Software': 0, 'TrustedEnvironment': 1, 'StrongBox': 2}
BOOT_STATES = {0: 'Verified', 1: 'SelfSigned', 2: 'Unverified', 3: 'Failed'}

# AuthorizationList tag numbers used here (the same in attestation versions 3, 4, 100, 200, 300 and 400).
TAG_ROOT_OF_TRUST = 704
TAG_OS_PATCH_LEVEL = 706
TAG_ATTESTATION_APPLICATION_ID = 709


@dataclass(frozen=True)
class Verdict:
    ok: bool
    code: str
    public_key_der: bytes | None = None
    security_level: str | None = None
    verified_boot_state: str | None = None
    device_locked: bool | None = None
    os_patch_level: int | None = None
    package: str | None = None


class _Malformed(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------
# Minimal DER reader: enough for the KeyDescription, strict about lengths, no indefinite lengths.

def _tlv(data: bytes, pos: int, end: int):
    """Read one element at data[pos:end]: (class, constructed, tag, value_start, value_end)."""
    if pos >= end:
        raise _Malformed('truncated')
    first = data[pos]
    pos += 1
    cls, constructed, tag = first >> 6, bool(first & 0x20), first & 0x1F
    if tag == 0x1F:
        tag = 0
        for count in range(5):
            if pos >= end:
                raise _Malformed('truncated tag')
            b = data[pos]
            pos += 1
            if count == 0 and b == 0x80:
                raise _Malformed('tag padding')
            tag = (tag << 7) | (b & 0x7F)
            if not b & 0x80:
                break
        else:
            raise _Malformed('tag too long')
        if tag < 0x1F:
            raise _Malformed('tag not minimal')
    if pos >= end:
        raise _Malformed('truncated length')
    length = data[pos]
    pos += 1
    if length & 0x80:
        n = length & 0x7F
        if n == 0 or n > 4 or pos + n > end:
            raise _Malformed('bad length')
        length = int.from_bytes(data[pos:pos + n], 'big')
        pos += n
    if pos + length > end:
        raise _Malformed('length beyond end')
    return cls, constructed, tag, pos, pos + length


def _children(data: bytes, start: int, end: int):
    out = []
    while start < end:
        element = _tlv(data, start, end)
        out.append(element)
        start = element[4]
    return out


def _expect(element, cls: int, tag: int, constructed: bool | None = None):
    if element[0] != cls or element[2] != tag or (constructed is not None and element[1] != constructed):
        raise _Malformed(f'expected class {cls} tag {tag}')


def _integer(data: bytes, element) -> int:
    _, constructed, _, start, end = element
    if constructed or end == start:
        raise _Malformed('bad integer')
    return int.from_bytes(data[start:end], 'big', signed=True)


def _universal(data, element, tag) -> int:
    _expect(element, 0, tag, False)
    return _integer(data, element)


def _octets(data, element) -> bytes:
    _expect(element, 0, 4, False)
    return data[element[3]:element[4]]


def _boolean(data, element) -> bool:
    _expect(element, 0, 1, False)
    if element[4] - element[3] != 1:
        raise _Malformed('bad boolean')
    return data[element[3]] != 0


def _authorization_list(data: bytes, element) -> dict:
    """{tag number: the explicitly tagged inner element} of an AuthorizationList SEQUENCE."""
    _expect(element, 0, 16, True)
    out = {}
    for cls, constructed, tag, start, end in _children(data, element[3], element[4]):
        if cls != 2 or not constructed:
            raise _Malformed('authorization list entry is not context-tagged')
        if tag in out:
            raise _Malformed(f'tag {tag} twice')
        inner = _children(data, start, end)
        if len(inner) != 1:
            raise _Malformed(f'tag {tag} is not one element')
        out[tag] = inner[0]
    return out


def _key_description(raw: bytes) -> dict:
    top = _tlv(raw, 0, len(raw))
    if top[4] != len(raw):
        raise _Malformed('trailing bytes')
    _expect(top, 0, 16, True)
    items = _children(raw, top[3], top[4])
    if len(items) < 8:
        raise _Malformed('too few fields')
    attestation_level = _universal(raw, items[1], 10)
    keymint_level = _universal(raw, items[3], 10)
    return {
        'version': _universal(raw, items[0], 2),
        'attestation_security': SECURITY_LEVELS.get(attestation_level, 'Unknown'),
        'keymint_security': SECURITY_LEVELS.get(keymint_level, 'Unknown'),
        'challenge': _octets(raw, items[4]),
        'software': _authorization_list(raw, items[6]),
        'hardware': _authorization_list(raw, items[7]),
        'raw': raw,
    }


def _root_of_trust(raw: bytes, element):
    _expect(element, 0, 16, True)
    fields = _children(raw, element[3], element[4])
    if len(fields) < 3:
        raise _Malformed('root of trust too short')
    locked = _boolean(raw, fields[1])
    state = BOOT_STATES.get(_universal(raw, fields[2], 10), 'Unknown')
    return locked, state


def _application_id(raw: bytes, element):
    """(package names, signing certificate digests as lowercase hex) from attestationApplicationId."""
    inner = _octets(raw, element)   # the field is an OCTET STRING holding the DER of the SEQUENCE
    top = _tlv(inner, 0, len(inner))
    if top[4] != len(inner):
        raise _Malformed('trailing bytes in application id')
    _expect(top, 0, 16, True)
    fields = _children(inner, top[3], top[4])
    if len(fields) != 2:
        raise _Malformed('application id fields')
    _expect(fields[0], 0, 17, True)
    _expect(fields[1], 0, 17, True)
    packages = set()
    for info in _children(inner, fields[0][3], fields[0][4]):
        _expect(info, 0, 16, True)
        parts = _children(inner, info[3], info[4])
        if not parts:
            raise _Malformed('package info')
        packages.add(_octets(inner, parts[0]).decode('utf-8', 'strict'))
    digests = {_octets(inner, d).hex() for d in _children(inner, fields[1][3], fields[1][4])}
    return packages, digests


# ---------------------------------------------------------------------------------------------------------------
# Certificates

def _spki(cert: x509.Certificate) -> bytes:
    return cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)


def _signed_by(cert: x509.Certificate, issuer: x509.Certificate) -> bool:
    try:
        key = issuer.public_key()
        if isinstance(key, rsa.RSAPublicKey):
            key.verify(cert.signature, cert.tbs_certificate_bytes, cert.signature_algorithm_parameters,
                       cert.signature_hash_algorithm)
        elif isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(cert.signature, cert.tbs_certificate_bytes, cert.signature_algorithm_parameters)
        elif isinstance(key, (ed25519.Ed25519PublicKey, ed448.Ed448PublicKey)):
            key.verify(cert.signature, cert.tbs_certificate_bytes)
        else:
            return False
    except (InvalidSignature, UnsupportedAlgorithm, ValueError, TypeError):
        return False
    return True


def _serial_hex(serial: int) -> str:
    return format(serial, 'x')


def _normal_serial(value: str) -> str:
    value = str(value).strip().lower().removeprefix('0x').replace(':', '')
    return value.lstrip('0') or '0'


def _normal_digest(value: str) -> str:
    digest = str(value).strip().lower().replace(':', '')
    if not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError(f'not a SHA-256 hex digest: {value!r}')
    return digest


def _has_key_description(cert: x509.Certificate) -> bool:
    return any(ext.oid == KEY_DESCRIPTION_OID for ext in cert.extensions)


# ---------------------------------------------------------------------------------------------------------------

def verify(chain_der: list[bytes], *, challenge: bytes, package: str, signing_cert_sha256: set[str],
           now: datetime | None = None, revoked: set[str] | None = None,
           minimum_security: str = 'TrustedEnvironment', minimum_patch_level: int | None = None) -> Verdict:
    """Check an attestation chain (leaf first, root last) and its KeyDescription. See the module notes."""
    if minimum_security not in ('TrustedEnvironment', 'StrongBox'):
        raise ValueError(f'minimum_security must be TrustedEnvironment or StrongBox, not {minimum_security!r}')
    if not isinstance(challenge, (bytes, bytearray)) or not challenge:
        raise ValueError('challenge must be non-empty bytes')
    if not package:
        raise ValueError('package must be given')
    digests_wanted = {_normal_digest(d) for d in (signing_cert_sha256 or ())}
    if not digests_wanted:
        raise ValueError('signing_cert_sha256 must hold at least one digest')
    if minimum_patch_level is not None and minimum_patch_level > 999999:
        minimum_patch_level //= 100   # YYYYMMDD given; osPatchLevel is YYYYMM
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    revoked_serials = {_normal_serial(s) for s in (revoked or ())}

    # The chain itself.
    if not chain_der or not all(isinstance(c, (bytes, bytearray)) for c in chain_der):
        return Verdict(False, 'chain_empty')
    if len(chain_der) > MAX_CHAIN:
        return Verdict(False, 'chain_malformed')
    try:
        chain = [x509.load_der_x509_certificate(bytes(c)) for c in chain_der]
        for cert in chain:
            cert.extensions   # parse now: duplicate or broken extensions raise here
            cert.public_key()   # and a key type cryptography cannot use
    except (ValueError, TypeError, UnsupportedAlgorithm, x509.DuplicateExtension):
        return Verdict(False, 'chain_malformed')
    for i in range(len(chain) - 1):
        if not _signed_by(chain[i], chain[i + 1]):
            others = (c for j, c in enumerate(chain) if j != i + 1)
            return Verdict(False, 'chain_order' if any(_signed_by(chain[i], c) for c in others) else
                           'chain_signature')
    root = chain[-1]
    roots = {_spki(x509.load_pem_x509_certificate(pem.encode('ascii'))): pem for pem in GOOGLE_ROOTS}
    anchor_pem = roots.get(_spki(root))

    # Validity: every certificate but the last, then the pinned copy of the root (the device's copy of the RSA
    # root may be an older issue of the same key, such as the one that expired in May 2026).
    dated = chain[:-1] + ([x509.load_pem_x509_certificate(anchor_pem.encode('ascii'))] if anchor_pem else [root])
    for cert in dated:
        if now < cert.not_valid_before_utc:
            return Verdict(False, 'not_yet_valid')
        if now > cert.not_valid_after_utc:
            return Verdict(False, 'expired')
    if anchor_pem is None or not _signed_by(root, root):
        return Verdict(False, 'untrusted_root')
    if any(_serial_hex(c.serial_number) in revoked_serials for c in chain):
        return Verdict(False, 'revoked')

    # The key description.
    leaf = chain[0]
    try:
        extension = leaf.extensions.get_extension_for_oid(KEY_DESCRIPTION_OID)
    except x509.ExtensionNotFound:
        return Verdict(False, 'extension_missing')
    if any(_has_key_description(c) for c in chain[1:]):
        return Verdict(False, 'extension_not_leaf')
    try:
        description = _key_description(extension.value.value)
        hardware = description['hardware']
        raw = description['raw']
        patch = _universal(raw, hardware[TAG_OS_PATCH_LEVEL], 2) if TAG_OS_PATCH_LEVEL in hardware else None
        trust = _root_of_trust(raw, hardware[TAG_ROOT_OF_TRUST]) if TAG_ROOT_OF_TRUST in hardware else None
    except (_Malformed, AttributeError, ValueError):
        return Verdict(False, 'extension_malformed')
    level = min(description['attestation_security'], description['keymint_security'], key=lambda s: _RANK.get(s, -1))
    details = {'security_level': level, 'os_patch_level': patch}
    if trust is not None:
        details.update(device_locked=trust[0], verified_boot_state=trust[1])

    if description['version'] < MIN_ATTESTATION_VERSION:
        return Verdict(False, 'attestation_version', **details)
    if not hmac.compare_digest(description['challenge'], bytes(challenge)):
        return Verdict(False, 'challenge_mismatch', **details)
    if _RANK.get(level, -1) < _RANK[minimum_security]:
        return Verdict(False, 'security_level', **details)
    if trust is None:
        return Verdict(False, 'root_of_trust_missing', **details)
    if trust[0] is not True:
        return Verdict(False, 'device_unlocked', **details)
    if trust[1] != 'Verified':
        return Verdict(False, 'boot_state', **details)

    software = description['software']
    if TAG_ATTESTATION_APPLICATION_ID not in software:
        return Verdict(False, 'app_id_missing', **details)
    try:
        packages, digests = _application_id(raw, software[TAG_ATTESTATION_APPLICATION_ID])
    except (_Malformed, UnicodeDecodeError):
        return Verdict(False, 'app_id_missing', **details)
    if package not in packages:
        return Verdict(False, 'package_mismatch', **details)
    details['package'] = package
    if not digests & digests_wanted:
        return Verdict(False, 'signature_mismatch', **details)
    if minimum_patch_level is not None:
        if patch is None:
            return Verdict(False, 'patch_level_missing', **details)
        if patch < minimum_patch_level:
            return Verdict(False, 'patch_level', **details)
    return Verdict(True, 'ok', public_key_der=_spki(leaf), **details)


def revocation_serials(status_json: dict) -> set[str]:
    """Serial numbers (lowercase hex, as ``verify`` compares them) listed in Google's attestation status list
    (https://android.googleapis.com/attestation/status). Every listed entry counts, whatever its status (REVOKED,
    SUSPENDED or a status added later): an entry is never a good one. Raises ValueError when the document is not
    a status list, so a broken download is not mistaken for an empty list."""
    entries = status_json.get('entries') if isinstance(status_json, dict) else None
    if not isinstance(entries, dict):
        raise ValueError('not an attestation status list: no "entries" object')
    return {_normal_serial(serial) for serial in entries}
