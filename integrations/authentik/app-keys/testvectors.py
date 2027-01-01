"""Made-up Android key attestations for the app-keys tests (never used by a deployment).

Everything here is generated at run time: a "fake Google root" certificate authority, an intermediate, and a leaf
that carries Android's KeyDescription extension, exactly as a phone's secure hardware would produce it. The fake
root exists only in memory during a test; no profile, example or file in the repository holds it, and the tests check
that the real profiles use only the roots authentik ships.
"""
import base64
import hashlib
import json
import struct
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

APP_AAGUID = "3afe8bda-553a-4a9d-bf07-f7a98be90bd6"
DEBUG_DIGEST = "045d3792565b6e46844007c76743bc58cf3bb2f96e7d37cf8fa30751ade2e9ed"
PACKAGE = "in.unformat.erp"
RP_ID = "sign-in.example.test"
ORIGIN = "https://" + RP_ID


# --- encoders --------------------------------------------------------------------------------------------------

def der(tag_bytes, content):
    length = len(content)
    if length < 0x80:
        size = bytes([length])
    else:
        raw = length.to_bytes((length.bit_length() + 7) // 8, "big")
        size = bytes([0x80 | len(raw)]) + raw
    return bytes(tag_bytes) + size + content


def der_int(value, tag=0x02):
    raw = value.to_bytes(max(1, (value.bit_length() + 8) // 8), "big", signed=True)
    return der([tag], raw)


def der_enum(value):
    return der_int(value, tag=0x0A)


def der_octets(data):
    return der([0x04], bytes(data))


def der_seq(*items):
    return der([0x30], b"".join(items))


def der_set(*items):
    return der([0x31], b"".join(sorted(items)))


def der_bool(value):
    return der([0x01], b"\xff" if value else b"\x00")


def der_null():
    return der([0x05], b"")


def explicit(number, inner):
    """[number] EXPLICIT, context class, constructed, high tag numbers in base 128."""
    if number < 31:
        tag = [0xA0 | number]
    else:
        digits = []
        while True:
            digits.insert(0, number & 0x7F)
            number >>= 7
            if not number:
                break
        tag = [0xBF] + [d | 0x80 for d in digits[:-1]] + [digits[-1]]
    return der(tag, inner)


def cbor(value):
    def head(major, n):
        if n < 24:
            return bytes([major << 5 | n])
        for info, size in ((24, 1), (25, 2), (26, 4), (27, 8)):
            if n < 1 << (8 * size):
                return bytes([major << 5 | info]) + n.to_bytes(size, "big")
        raise ValueError(n)
    if isinstance(value, bool):
        return bytes([0xF5 if value else 0xF4])
    if isinstance(value, int):
        return head(0, value) if value >= 0 else head(1, -1 - value)
    if isinstance(value, bytes):
        return head(2, len(value)) + value
    if isinstance(value, str):
        raw = value.encode()
        return head(3, len(raw)) + raw
    if isinstance(value, list):
        return head(4, len(value)) + b"".join(cbor(v) for v in value)
    if isinstance(value, dict):
        return head(5, len(value)) + b"".join(cbor(k) + cbor(v) for k, v in value.items())
    raise TypeError(type(value))


def b64url(data):
    return base64.urlsafe_b64encode(bytes(data)).rstrip(b"=").decode()


# --- certificates ----------------------------------------------------------------------------------------------

def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def make_ca(cn="Fake Google Hardware Attestation Root (tests only)", issuer=None, issuer_key=None, days=3650,
            not_before=None):
    key = ec.generate_private_key(ec.SECP256R1())
    start = not_before or datetime.now(timezone.utc) - timedelta(days=1)
    cert = (x509.CertificateBuilder().subject_name(_name(cn))
            .issuer_name(issuer.subject if issuer else _name(cn))
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(start).not_valid_after(start + timedelta(days=days))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(issuer_key or key, hashes.SHA256()))
    return cert, key


def application_id(packages=(PACKAGE,), digests=(DEBUG_DIGEST,)):
    infos = der_set(*[der_seq(der_octets(p.encode()), der_int(1)) for p in packages])
    sigs = der_set(*[der_octets(bytes.fromhex(d)) for d in digests])
    return der_seq(infos, sigs)


def key_description(challenge, *, security_level=1, origin=0, purposes=(2,), boot_state=0, locked=True,
                    auth_type=2, no_auth_required=False, auth_timeout=None, packages=(PACKAGE,),
                    digests=(DEBUG_DIGEST,), all_applications=False, app_id_in_hardware=False, root_of_trust=True):
    hardware = [explicit(1, der_set(*[der_int(p) for p in purposes])), explicit(2, der_int(3)),
                explicit(3, der_int(256)), explicit(10, der_int(1))]
    if no_auth_required:
        hardware.append(explicit(503, der_null()))
    if auth_type is not None:
        hardware.append(explicit(504, der_int(auth_type)))
    if auth_timeout is not None:
        hardware.append(explicit(505, der_int(auth_timeout)))
    if all_applications:
        hardware.append(explicit(600, der_null()))
    hardware.append(explicit(702, der_int(origin)))
    if root_of_trust:
        hardware.append(explicit(704, der_seq(der_octets(b"\x11" * 32), der_bool(locked), der_enum(boot_state),
                                              der_octets(b"\x22" * 32))))
    app_id = explicit(709, der_octets(application_id(packages, digests)))
    software = [explicit(701, der_int(1700000000000))]
    if app_id_in_hardware:
        hardware.append(app_id)
    else:
        software.append(app_id)
    return der_seq(der_int(300), der_enum(security_level), der_int(300), der_enum(security_level),
                   der_octets(challenge), der_octets(b""), der_seq(*software), der_seq(*hardware))


def make_leaf(credential_key, issuer, issuer_key, extension):
    start = datetime.now(timezone.utc) - timedelta(days=1)
    return (x509.CertificateBuilder().subject_name(_name("Android Keystore Key")).issuer_name(issuer.subject)
            .public_key(credential_key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(start).not_valid_after(start + timedelta(days=36500))
            .add_extension(x509.UnrecognizedExtension(x509.ObjectIdentifier("1.3.6.1.4.1.11129.2.1.17"),
                                                      extension), critical=False)
            .sign(issuer_key, hashes.SHA256()))


def cose_key(public_key):
    numbers = public_key.public_numbers()
    return cbor({1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")})


def auth_data(credential_id, public_key, *, rp_id=RP_ID, aaguid=APP_AAGUID, up=True, uv=True, be=False, bs=False):
    flags = (0x01 if up else 0) | (0x04 if uv else 0) | (0x08 if be else 0) | (0x10 if bs else 0) | 0x40
    return (hashlib.sha256(rp_id.encode()).digest() + bytes([flags]) + struct.pack(">I", 0)
            + bytes.fromhex(aaguid.replace("-", "")) + struct.pack(">H", len(credential_id)) + credential_id
            + cose_key(public_key))


class Chain:
    """A fake root, an intermediate under it, and helpers to make attestations from a fresh phone key."""

    def __init__(self):
        self.root, self.root_key = make_ca()
        self.intermediate, self.intermediate_key = make_ca("Fake attestation intermediate", self.root, self.root_key)

    @property
    def root_pem(self):
        return self.root.public_bytes(serialization.Encoding.PEM).decode()

    def attest(self, challenge, *, fmt="android-key", origin=ORIGIN, rp_id=RP_ID, client_type="webauthn.create",
               aaguid=APP_AAGUID, flags=None, kd=None, extension_challenge=None, chain=None, leaf_key=None,
               sign_with=None, signed_data=None):
        """Returns (attestation object, client data JSON, facts about it for the test). `chain` is a function of
        the new leaf that returns the certificates to send (default: leaf, intermediate, root)."""
        credential_key = ec.generate_private_key(ec.SECP256R1())
        credential_id = hashlib.sha256(credential_key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)).digest()
        client_data = json.dumps({"type": client_type, "challenge": b64url(challenge), "origin": origin,
                                  "crossOrigin": False}).encode()
        client_hash = hashlib.sha256(client_data).digest()
        extension = key_description(extension_challenge if extension_challenge is not None else client_hash,
                                    **(kd or {}))
        leaf = make_leaf(leaf_key or credential_key, self.intermediate, self.intermediate_key, extension)
        ad = auth_data(credential_id, credential_key.public_key(), rp_id=rp_id, aaguid=aaguid, **(flags or {}))
        signature = (sign_with or credential_key).sign(signed_data or (ad + client_hash), ec.ECDSA(hashes.SHA256()))
        x5c = chain(leaf) if callable(chain) else [leaf, self.intermediate, self.root]
        statement = {"alg": -7, "sig": signature,
                     "x5c": [c.public_bytes(serialization.Encoding.DER) for c in x5c]}
        obj = cbor({"fmt": fmt, "attStmt": statement, "authData": ad})
        facts = {"credential_id": credential_id, "public_key_cose": cose_key(credential_key.public_key()),
                 "leaf": leaf, "leaf_pem": leaf.public_bytes(serialization.Encoding.PEM).decode(),
                 "credential_key": credential_key}
        return obj, client_data, facts
