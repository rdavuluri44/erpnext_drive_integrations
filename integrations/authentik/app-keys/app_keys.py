"""App keys (P82): the sign-in service accepts a passkey only from our phone app, or Apple Passwords for the Apple group.

configure_app_keys.py renders this file into authentik expression policies: the SETTINGS line is replaced by the
deployment's settings, and a call to one gate is appended. authentik indents the whole text into a function, so this
file keeps to plain functions, and every value it compares is on one line. The pure checks come first and are tested offline
(test_app_keys.py); the authentik part is at the end and imports authentik only when a gate runs.

The rule, as the owner decided it (2 December 2026):
  (a) the key was made by our app: its AAGUID is the app's, its attestation is "android-key" with a certificate chain
      to Google's hardware attestation roots, the attestation names the app's package and an allowed signing
      certificate, the key lives in the phone's secure hardware, needs a strong biometric at every use, and is not
      backup-eligible; or
  (b) the key is Apple Passwords and the person is in the Apple exception group.
Everything else is refused: other passkey providers, security keys, and sign-ins without a passkey (codes, passwords).

authentik keeps only the first attestation certificate and not the attestation format, so a key cannot be judged
from what authentik stores alone (a self-made "packed" attestation can carry a copy of an Android certificate).
The app therefore hands the same attestation to the enrollment flow a second time (a prompt step); the enrolled gate
checks it in full and writes a signed record on the person. A sign-in then needs that record.

Devices (P173, the server rules of P172, owner 2 December 2026): every sign-in through the rule is given one device
class, kept with the sign-in session and given to the ERP as the ID-token claim `unformat_device`:
  phone   the person's phone key, the app signing itself in on that phone;
  tablet  the admin-approved tablet key, the app signing itself in on that tablet (never for another device);
  qr      a computer signed in through the phone (the QR route);
  apple   an Apple Passwords key of the Apple exception group.
The app tells its own sign-in from a QR sign-in in the signature counter it signs (odd: its own sign-in; even: a
computer), so a computer cannot claim to be the phone. Tablet and QR are second devices: one at a time, at most
SECOND_DEVICE_HOURS long. The ERP may suspend a person's keys, lift the suspension and end their second-device
sessions through the command policy (CONTRACT.md, section 8).
"""
import base64
import hashlib
import hmac
import json
import struct
from datetime import datetime, timedelta, timezone

SETTINGS = {}  # app-keys: settings are rendered here

DEFAULTS = {
    "app_aaguid": "3afe8bda-553a-4a9d-bf07-f7a98be90bd6",
    "app_package": "in.unformat.erp",
    "signing_digests": [],
    "apple_aaguids": ["fbfc3007-154e-4ecc-8c0b-6e020557d7bd", "dd4ec289-e01d-41c9-bb89-70fa845d4bf2"],
    "apple_group": "Apple Passwords Exception",
    "attestation_roots": "authentik-bundled",
    "revocation": "required",
    "revocation_url": "https://android.googleapis.com/attestation/status",
    "revocation_cache_minutes": 60,
    "revocation_stale_hours": 24,
    "min_security_level": "TrustedEnvironment",
    "boot_states": ["Verified"],
    "require_locked_bootloader": True,
    "biometric_every_use": True,
    "invitation_max_hours": 24,
    "invitation_issuer_group": "App Key Invitation Issuers",
    "user_groups": [],
    "enrollment_flow": "erp-mobile-enrollment",
    "namespace": "app-keys",
    "exempt_flows": {},
    "setup_login_flows": {},
    "protected_groups": ["authentik Admins"],
    "signin_revocation": "check",
    "tablet_flow": "erp-tablet-enrollment",
    "tablet_issuer_group": "Tablet Key Invitation Issuers",
    # "parity" once the app's developer confirms the app follows the counter rule (CONTRACT.md section 3); until then
    # every app-key sign-in is a second device ("qr") and a tablet key cannot sign in (fail closed).
    "counter_route": "off",
}
SECURITY_LEVELS = {"Software": 0, "TrustedEnvironment": 1, "StrongBox": 2}
BOOT_STATES = {"Verified": 0, "SelfSigned": 1, "Unverified": 2, "Failed": 3}
KEY_DESCRIPTION_OID = "1.3.6.1.4.1.11129.2.1.17"
ORIGIN_GENERATED = 0
PURPOSE_SIGN = 2
AUTH_TYPE_BIOMETRIC = 2
PROMPT_ATTESTATION = "app_key_attestation_object"
PROMPT_CLIENT_DATA = "app_key_client_data"
CHALLENGE_KEY = "goauthentik.io/stages/authenticator_webauthn/challenge"
RECORDS = "app_keys"
DEVICE_CLAIM = "unformat_device"
DEVICE_CLASSES = ("phone", "tablet", "qr", "apple")
SECOND_DEVICES = ("qr", "tablet")
# The hard cap of a second device's sign-in (P172, owner 2 December 2026: "a hard cap of 4 hours"). Fixed, not a
# setting; the ERP caps its own second-device sessions at the same 4 hours and enforces the idle timeout.
SECOND_DEVICE_HOURS = 4
SUSPENSION = "app_keys_suspension"
# P183, the kill switch: the person's tablet key is refused while this is recorded; only allow_tablet removes it.
TABLET_BLOCK = "app_keys_tablet_blocked"
# In the session, once a second device's sign-in has been limited (its 4 hours, the end of the previous one).
SECOND_DEVICE_MARK = "app_keys_second_device_limited"
# In the sign-in session: this second device has opened an application and so taken the one place there is. A login
# that opens none (a computer's lock, unlocked with the phone) never takes it and ends nobody's session.
SLOT_MARK = "app_keys_slot_taken"
# The account that holds full rights only in an approved window (integrations/authentik/full-rights), and the
# administrators' group, whose members may hold none in daily work.
FULL_RIGHTS = "full-rights"
ADMIN_GROUP = "authentik Admins"
# The enrolled keys a sign-in used, kept next to the class (a replaced key's sessions are ended). Not "key": authentik
# masks event context keys that contain it.
DEVICE_PKS = "unformat_device_pks"
COMMANDS = ("suspend", "lift_suspension", "end_second_device_sessions", "end_other_sessions", "allow_tablet",
            "status")
REASON_MAX = 280
# The invitation fields, by flow kind and purpose (CONTRACT.md sections 5 and 9): exactly these, no others.
INVITATION_FIELDS = {
    ("phone", "enrol"): ("username", "email", "erp_signup_request"),
    # The ERP's re-key (agreed with the ERP side, 2 December 2026): its sign-up request field and "rekey": true.
    ("phone", "rekey"): ("username", "email", "erp_signup_request", "rekey"),
    ("tablet", "tablet"): ("username", "email", "erp_tablet_request", "tablet_reason"),
}
FIELD_LIMITS = {"username": 150, "email": 254, "erp_signup_request": 140, "erp_tablet_request": 140,
                "tablet_reason": REASON_MAX}


class Refused(Exception):
    """A key or sign-in the rule does not accept; `code` is the reason shown in events and to the app."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def normal_aaguid(value):
    text = str(value).strip().lower()
    if len(text) == 32:
        text = "-".join((text[:8], text[8:12], text[12:16], text[16:20], text[20:]))
    return text


def normal_digest(value):
    text = str(value).replace(":", "").strip().lower()
    if len(text) != 64 or any(c not in "0123456789abcdef" for c in text):
        raise ValueError("a signing digest is the SHA-256 of the signing certificate: 64 hex digits")
    return text


def settings_from(raw):
    """Defaults plus the deployment's values, each checked against its allowed range (a bad value stops the setup)."""
    unknown = set(raw) - set(DEFAULTS)
    if unknown:
        raise ValueError("unknown app-keys settings: " + ", ".join(sorted(unknown)))
    out = dict(DEFAULTS)
    out.update(raw)
    out["app_aaguid"] = normal_aaguid(out["app_aaguid"])
    if len(out["app_aaguid"]) != 36 or out["app_aaguid"] == "00000000-0000-0000-0000-000000000000":
        raise ValueError("app_aaguid must be a real AAGUID")
    out["apple_aaguids"] = [normal_aaguid(a) for a in out["apple_aaguids"]]
    if out["app_aaguid"] in out["apple_aaguids"]:
        raise ValueError("the app's AAGUID cannot also be an Apple one")
    digests = [normal_digest(d) for d in out["signing_digests"]]
    if not 1 <= len(digests) <= 5:
        raise ValueError("signing_digests needs 1 to 5 signing-certificate digests")
    out["signing_digests"] = digests
    if not out["app_package"] or not isinstance(out["app_package"], str):
        raise ValueError("app_package is required")
    if out["min_security_level"] not in ("TrustedEnvironment", "StrongBox"):
        raise ValueError("min_security_level is TrustedEnvironment or StrongBox (never Software)")
    if not out["boot_states"] or not set(out["boot_states"]) <= {"Verified", "SelfSigned"}:
        raise ValueError("boot_states is a non-empty subset of Verified and SelfSigned")
    if out["revocation"] not in ("required", "off"):
        raise ValueError("revocation is required or off")
    if not 5 <= int(out["revocation_cache_minutes"]) <= 1440:
        raise ValueError("revocation_cache_minutes is 5 to 1440")
    if not 1 <= int(out["revocation_stale_hours"]) <= 168:
        raise ValueError("revocation_stale_hours is 1 to 168")
    if not 1 <= int(out["invitation_max_hours"]) <= 72:
        raise ValueError("invitation_max_hours is 1 to 72")
    roots = out["attestation_roots"]
    if roots != "authentik-bundled" and not (isinstance(roots, list) and roots
                                            and all("BEGIN CERTIFICATE" in r for r in roots)):
        raise ValueError("attestation_roots is authentik-bundled or a list of PEM certificates")
    for flag in ("require_locked_bootloader", "biometric_every_use"):
        if not isinstance(out[flag], bool):
            raise ValueError(flag + " is true or false")
    for name in ("exempt_flows", "setup_login_flows"):
        if not isinstance(out[name], dict) or not all(isinstance(v, str) and v.strip() for v in out[name].values()):
            raise ValueError(name + " maps a flow slug to the reason")
    if out["counter_route"] not in ("off", "parity"):
        raise ValueError("counter_route is off or parity")
    if out["signin_revocation"] not in ("check", "strict"):
        raise ValueError("signin_revocation is check or strict")
    if not isinstance(out["protected_groups"], list):
        raise ValueError("protected_groups is a list of group names")
    if not isinstance(out["exempt_flows"], dict) or not all(isinstance(v, str) and v.strip()
                                                           for v in out["exempt_flows"].values()):
        raise ValueError("exempt_flows maps a flow slug to the reason it is outside the rule")
    for name in ("enrollment_flow", "tablet_flow"):
        if not isinstance(out[name], str) or not out[name].strip():
            raise ValueError(name + " is a flow slug")
    if out["tablet_flow"] == out["enrollment_flow"]:
        raise ValueError("tablet_flow must be its own flow, not the phone's enrollment flow")
    if not isinstance(out["tablet_issuer_group"], str):
        raise ValueError("tablet_issuer_group is a group name, or empty for administrators only")
    return out


GATE_NAMES = ("signin", "setup", "invitation", "enrolled", "suspended", "session", "authorize", "command", "claim",
              "handle")
GATE_FUNCTIONS = {"signin": "signin_gate", "setup": "setup_gate", "invitation": "invitation_gate",
                  "enrolled": "enrolled_gate", "suspended": "suspended_gate", "session": "session_gate",
                  "authorize": "authorize_gate", "command": "command_gate", "claim": "claim_mapping",
                  "handle": "handle_gate"}
# authentik 2026.8.7 runs a stage policy in the same process and sends its result through a pipe before it reads it
# (PolicyProcess.run, then recv); the result carries the binding with the whole policy text, so a result larger than
# the pipe's buffer (64 KiB on Linux) blocks that request for ever (register AUTHENTIK-31). Each policy therefore
# holds only what its gate uses, without docstrings and comments, and must stay under this size.
RENDER_LIMIT = 48 * 1024


def _gate_text(body, entry):
    """`body` with only the functions `entry` reaches, no docstrings and no comments (the call is added after)."""
    import ast
    tree = ast.parse(body)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)):
            first = node.body[0] if node.body else None
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                node.body = node.body[1:] or [ast.Pass()]
    defs = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    uses = {name: {x.id for x in ast.walk(node) if isinstance(x, ast.Name)} for name, node in defs.items()}
    keep, todo = set(), [entry]
    while todo:
        name = todo.pop()
        if name in defs and name not in keep:
            keep.add(name)
            todo.extend(uses[name])
    tree.body = [n for n in tree.body
                 if not (isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name not in keep)
                 and not (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "GATES"
                                                            for t in n.targets))]
    return ast.unparse(tree)


def render_policy(source, raw_settings, gate):
    """The text of one authentik expression policy (or, for "claim", the scope mapping of the device claim): this file
    with the deployment's settings, cut to what the gate uses, then the gate call. An error inside a gate returns
    False, so its deny step stays and the flow stops (fail closed); an error in the claim gives no claim, which the ERP
    refuses."""
    marker = "SETTINGS = {}  # app-keys: " + "settings are rendered here"
    if source.count(marker) != 1 or gate not in GATE_NAMES:
        raise ValueError("app_keys.py has no settings marker, or the gate is unknown")
    settings_from(raw_settings)
    settings_line = "SETTINGS = json.loads(" + repr(json.dumps(raw_settings, sort_keys=True)) + ")"
    body = _gate_text(source.replace(marker, settings_line), GATE_FUNCTIONS[gate])
    fallback = "ak_logger.warning('app-keys gate failed', gate=" + repr(gate) + ", error=type(exc).__name__)"
    if gate == "claim":
        text = body + "\ntry:\n    return claim_mapping(token)\nexcept Exception as exc:\n    " + fallback + "\n    return {}\n"
    else:
        call = (GATE_FUNCTIONS[gate] + "(request, ak_message)" if gate in ("command", "authorize")
                else GATE_FUNCTIONS[gate] + "(request)")
        text = body + "\ntry:\n    return bool(" + call + ")\nexcept Exception as exc:\n    " + fallback + "\n    return False\n"
    size = len(text.encode("utf-8"))
    if size > RENDER_LIMIT:
        raise ValueError(f"the {gate} policy is {size} bytes, over {RENDER_LIMIT}: authentik would hang on it "
                         "(AUTHENTIK-31)")
    return text


def b64url_decode(text):
    if not isinstance(text, str) or not text or len(text) > 65536:
        raise Refused("encoding")
    text = text.strip()
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError):
        raise Refused("encoding")


def b64url_encode(data):
    return base64.urlsafe_b64encode(bytes(data)).rstrip(b"=").decode("ascii")


# --- CBOR (the subset WebAuthn uses: definite lengths only) ---------------------------------------------------

def cbor_item(data, i, depth=0):
    """Decode one CBOR item at `i`; returns (value, next index)."""
    if depth > 16 or i >= len(data):
        raise Refused("cbor")
    first = data[i]
    major, info = first >> 5, first & 31
    i += 1
    if info < 24:
        value = info
    elif info in (24, 25, 26, 27):
        size = {24: 1, 25: 2, 26: 4, 27: 8}[info]
        if i + size > len(data):
            raise Refused("cbor")
        value = int.from_bytes(data[i:i + size], "big")
        i += size
    else:
        raise Refused("cbor")
    if major == 0:
        return value, i
    if major == 1:
        return -1 - value, i
    if major in (2, 3):
        end = i + value
        if end > len(data):
            raise Refused("cbor")
        raw = bytes(data[i:end])
        if major == 2:
            return raw, end
        try:
            return raw.decode("utf-8"), end
        except UnicodeDecodeError:
            raise Refused("cbor")
    if major == 4:
        items = []
        for _ in range(value):
            item, i = cbor_item(data, i, depth + 1)
            items.append(item)
        return items, i
    if major == 5:
        mapping = {}
        for _ in range(value):
            key, i = cbor_item(data, i, depth + 1)
            if isinstance(key, (list, dict)) or key in mapping:
                raise Refused("cbor")
            mapping[key], i = cbor_item(data, i, depth + 1)
        return mapping, i
    if major == 7 and info in (20, 21, 22):
        return {20: False, 21: True, 22: None}[info], i
    raise Refused("cbor")


def cbor_whole(data):
    value, end = cbor_item(data, 0)
    if end != len(data):
        raise Refused("cbor")
    return value


def parse_auth_data(data):
    """authenticatorData with attested credential data, as WebAuthn defines it."""
    data = bytes(data)
    if len(data) < 55:
        raise Refused("auth-data")
    flags = data[32]
    out = {
        "rp_id_hash": data[:32],
        "up": bool(flags & 0x01), "uv": bool(flags & 0x04), "be": bool(flags & 0x08), "bs": bool(flags & 0x10),
        "at": bool(flags & 0x40), "ed": bool(flags & 0x80),
        "sign_count": struct.unpack(">I", data[33:37])[0],
    }
    if not out["at"]:
        raise Refused("auth-data")
    out["aaguid"] = normal_aaguid(data[37:53].hex())
    length = struct.unpack(">H", data[53:55])[0]
    start = 55 + length
    if not 16 <= length <= 1023 or start > len(data):
        raise Refused("auth-data")
    out["credential_id"] = data[55:start]
    out["cose_key"], end = cbor_item(data, start)
    out["cose_bytes"] = data[start:end]
    if end != len(data):
        if not out["ed"]:
            raise Refused("auth-data")
        cbor_whole(data[end:])
    return out


def cose_public_key(cose):
    """The credential's public key (COSE) as a cryptography key; ES256 (P-256) and RS256 only."""
    from cryptography.hazmat.primitives.asymmetric import ec, rsa
    if not isinstance(cose, dict):
        raise Refused("key-type")
    if cose.get(1) == 2 and cose.get(3) == -7 and cose.get(-1) == 1:
        x, y = cose.get(-2), cose.get(-3)
        if not (isinstance(x, bytes) and isinstance(y, bytes) and len(x) == 32 and len(y) == 32):
            raise Refused("key-type")
        return ec.EllipticCurvePublicNumbers(int.from_bytes(x, "big"), int.from_bytes(y, "big"),
                                             ec.SECP256R1()).public_key()
    if cose.get(1) == 3 and cose.get(3) == -257:
        n, e = cose.get(-1), cose.get(-2)
        if not (isinstance(n, bytes) and isinstance(e, bytes) and len(n) >= 256):
            raise Refused("key-type")
        return rsa.RSAPublicNumbers(int.from_bytes(e, "big"), int.from_bytes(n, "big")).public_key()
    raise Refused("key-type")


def spki(key):
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    return key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)


# --- DER (just enough to read Android's KeyDescription) ----------------------------------------------------------

def der_read(data, i):
    """One DER element at `i`: (class, constructed, tag, content, next index)."""
    if i + 2 > len(data):
        raise Refused("attestation-extension")
    first = data[i]
    cls, constructed, tag = first >> 6, bool(first & 0x20), first & 0x1F
    i += 1
    if tag == 0x1F:
        tag = 0
        for count in range(4):
            if i >= len(data):
                raise Refused("attestation-extension")
            octet = data[i]
            i += 1
            tag = (tag << 7) | (octet & 0x7F)
            if not octet & 0x80:
                break
        else:
            raise Refused("attestation-extension")
    if i >= len(data):
        raise Refused("attestation-extension")
    length = data[i]
    i += 1
    if length & 0x80:
        size = length & 0x7F
        if not 1 <= size <= 4 or i + size > len(data):
            raise Refused("attestation-extension")
        length = int.from_bytes(data[i:i + size], "big")
        i += size
    end = i + length
    if end > len(data):
        raise Refused("attestation-extension")
    return cls, constructed, tag, bytes(data[i:end]), end


def der_children(content):
    items, i = [], 0
    while i < len(content):
        cls, constructed, tag, value, i = der_read(content, i)
        items.append((cls, constructed, tag, value))
    return items


def der_single(data, cls, tag):
    found_cls, _, found_tag, value, end = der_read(data, 0)
    if (found_cls, found_tag) != (cls, tag) or end != len(data):
        raise Refused("attestation-extension")
    return value


def der_int(value):
    if not value:
        raise Refused("attestation-extension")
    return int.from_bytes(value, "big", signed=True)


def authorization_list(content):
    """AuthorizationList: [tag] EXPLICIT values, keyed by tag number."""
    out = {}
    for cls, constructed, tag, value in der_children(content):
        if cls != 2 or not constructed or tag in out:
            raise Refused("attestation-extension")
        inner = der_children(value)
        if len(inner) != 1:
            raise Refused("attestation-extension")
        out[tag] = inner[0]
    return out


def application_id(item):
    """attestationApplicationId: the package names and the signing-certificate digests."""
    cls, _, tag, value = item
    if (cls, tag) != (0, 4):
        raise Refused("attestation-extension")
    seq = der_children(der_single(value, 0, 16))
    if len(seq) != 2 or (seq[0][0], seq[0][2]) != (0, 17) or (seq[1][0], seq[1][2]) != (0, 17):
        raise Refused("attestation-extension")
    packages = []
    for p_cls, _, p_tag, p_value in der_children(seq[0][3]):
        info = der_children(p_value) if (p_cls, p_tag) == (0, 16) else []
        if len(info) != 2 or (info[0][0], info[0][2]) != (0, 4):
            raise Refused("attestation-extension")
        packages.append(info[0][3].decode("utf-8", "replace"))
    digests = []
    for d_cls, _, d_tag, d_value in der_children(seq[1][3]):
        if (d_cls, d_tag) != (0, 4):
            raise Refused("attestation-extension")
        digests.append(d_value.hex())
    return packages, digests


def key_description(cert):
    """Android's KeyDescription extension of the attestation certificate, read into plain values."""
    from cryptography import x509
    try:
        ext = cert.extensions.get_extension_for_oid(x509.ObjectIdentifier(KEY_DESCRIPTION_OID))
    except x509.ExtensionNotFound:
        raise Refused("not-android-key")
    fields = der_children(der_single(ext.value.value, 0, 16))
    if len(fields) < 8:
        raise Refused("attestation-extension")
    kinds = [(0, 2), (0, 10), (0, 2), (0, 10), (0, 4), (0, 4), (0, 16), (0, 16)]
    for (cls, _, tag, _), want in zip(fields, kinds):
        if (cls, tag) != want:
            raise Refused("attestation-extension")
    software = authorization_list(fields[6][3])
    hardware = authorization_list(fields[7][3])
    out = {
        "attestation_security_level": der_int(fields[1][3]),
        "keymint_security_level": der_int(fields[3][3]),
        "challenge": fields[4][3],
        "software": software,
        "hardware": hardware,
    }
    app_item = hardware.get(709) or software.get(709)
    if hardware.get(709) and software.get(709) and hardware[709] != software[709]:
        raise Refused("attestation-extension")
    out["packages"], out["digests"] = application_id(app_item) if app_item else ([], [])
    root = hardware.get(704)
    if root:
        if (root[0], root[2]) != (0, 16):
            raise Refused("attestation-extension")
        parts = der_children(root[3])
        if len(parts) < 3 or (parts[1][0], parts[1][2]) != (0, 1) or (parts[2][0], parts[2][2]) != (0, 10):
            raise Refused("attestation-extension")
        out["device_locked"] = parts[1][3] != b"\x00"
        out["boot_state"] = der_int(parts[2][3])
    return out


def check_key_description(kd, settings):
    """The parts of the rule the attestation certificate itself proves. Returns the facts kept in the record."""
    floor = SECURITY_LEVELS[settings["min_security_level"]]
    if kd["attestation_security_level"] < floor or kd["keymint_security_level"] < floor:
        raise Refused("not-secure-hardware")
    hardware, software = kd["hardware"], kd["software"]
    if 600 in hardware or 600 in software:
        raise Refused("attestation-extension")
    origin = hardware.get(702)
    if not origin or (origin[0], origin[2]) != (0, 2) or der_int(origin[3]) != ORIGIN_GENERATED:
        raise Refused("key-imported")
    purpose = hardware.get(1)
    if not purpose or (purpose[0], purpose[2]) != (0, 17):
        raise Refused("key-purpose")
    purposes = {der_int(p[3]) for p in der_children(purpose[3])}
    if purposes != {PURPOSE_SIGN}:
        raise Refused("key-purpose")
    if "boot_state" not in kd:
        raise Refused("no-root-of-trust")
    allowed_boot = {BOOT_STATES[s] for s in settings["boot_states"]}
    if kd["boot_state"] not in allowed_boot:
        raise Refused("boot-state")
    if settings["require_locked_bootloader"] and not kd["device_locked"]:
        raise Refused("bootloader-unlocked")
    if settings["biometric_every_use"]:
        auth_type = hardware.get(504)
        if 503 in hardware or 505 in hardware or not auth_type or (auth_type[0], auth_type[2]) != (0, 2):
            raise Refused("biometric-not-required")
        if der_int(auth_type[3]) != AUTH_TYPE_BIOMETRIC:
            raise Refused("biometric-not-required")
    if set(kd["packages"]) != {settings["app_package"]}:
        raise Refused("wrong-app")
    if not kd["digests"] or not set(kd["digests"]) <= set(settings["signing_digests"]):
        raise Refused("wrong-signing-key")
    names = {v: k for k, v in SECURITY_LEVELS.items()}
    return {"security_level": names.get(kd["keymint_security_level"], "unknown"),
            "boot_state": {v: k for k, v in BOOT_STATES.items()}.get(kd["boot_state"], "unknown"),
            "signing_digests": sorted(set(kd["digests"]))}


def verify_chain(x5c, roots_pem, now, revoked):
    """x5c from the attestation: every certificate signed by the next, the last one a trusted root or signed by one,
    every issuer a CA, the issuers within their validity, and no certificate on Google's revocation list."""
    from cryptography import x509
    if not isinstance(x5c, list) or not 2 <= len(x5c) <= 10 or not all(isinstance(c, bytes) for c in x5c):
        raise Refused("chain")
    try:
        certs = [x509.load_der_x509_certificate(c) for c in x5c]
        roots = [x509.load_pem_x509_certificate(r.encode() if isinstance(r, str) else r) for r in roots_pem]
    except ValueError:
        raise Refused("chain")
    if not roots:
        raise Refused("no-roots")

    def is_ca(cert):
        try:
            return bool(cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca)
        except x509.ExtensionNotFound:
            return False

    def signed_by(child, parent):
        try:
            child.verify_directly_issued_by(parent)
            return True
        except Exception:
            return False

    if is_ca(certs[0]):
        raise Refused("chain")
    for child, parent in zip(certs, certs[1:]):
        if not is_ca(parent) or not signed_by(child, parent):
            raise Refused("chain")
    top = certs[-1]
    root_der = {r.public_bytes(_der()) for r in roots}
    if top.public_bytes(_der()) not in root_der and not any(is_ca(r) and signed_by(top, r) for r in roots):
        raise Refused("untrusted-root")
    for cert in certs[1:]:
        if not cert.not_valid_before_utc <= now <= cert.not_valid_after_utc:
            raise Refused("chain-expired")
    for cert in certs:
        if format(cert.serial_number, "x") in revoked:
            raise Refused("revoked")
    return certs


def _anchor(certs, roots_pem):
    """The trusted root the chain ends in (the last certificate itself, or the root that signed it)."""
    from cryptography import x509
    roots = [x509.load_pem_x509_certificate(r.encode() if isinstance(r, str) else r) for r in roots_pem]
    top = certs[-1]
    for root in roots:
        if root.public_bytes(_der()) == top.public_bytes(_der()):
            return root
    for root in roots:
        try:
            top.verify_directly_issued_by(root)
            return root
        except Exception:
            continue
    raise Refused("untrusted-root")


def revocation_serials(settings, *, cache_get, cache_set, fetch, now):
    """Google's attestation revocation list, never failing open. A copy is fetched at most every
    revocation_cache_minutes; when Google cannot be reached, the last good copy is used if it is at most
    revocation_stale_hours old, and the decision says so ("stale since ..."); with no usable copy the key is refused.
    Returns (serials, source)."""
    if settings["revocation"] == "off":
        return set(), "off"
    fresh = cache_get("fresh")
    if isinstance(fresh, dict) and isinstance(fresh.get("serials"), list):
        return set(fresh["serials"]), "cached " + str(fresh.get("fetched_at"))
    try:
        entries = fetch()
        if not isinstance(entries, dict) or not entries:
            raise ValueError("an empty or malformed list")
        serials = sorted(str(k).lower() for k, v in entries.items()
                         if isinstance(v, dict) and v.get("status") in ("REVOKED", "SUSPENDED"))
        record = {"serials": serials, "fetched_at": now.isoformat(), "entries": len(entries)}
        cache_set("fresh", record, int(settings["revocation_cache_minutes"]) * 60)
        cache_set("last-good", record, int(settings["revocation_stale_hours"]) * 3600)
        return set(serials), "fetched " + record["fetched_at"]
    except Exception:
        last = cache_get("last-good")
        if isinstance(last, dict) and isinstance(last.get("serials"), list):
            try:
                age = (now - datetime.fromisoformat(last["fetched_at"])).total_seconds()
            except (KeyError, TypeError, ValueError):
                age = None
            if age is not None and 0 <= age <= int(settings["revocation_stale_hours"]) * 3600:
                return set(last["serials"]), "stale since " + last["fetched_at"]
        raise Refused("revocation-list-unavailable")


def _der():
    from cryptography.hazmat.primitives.serialization import Encoding
    return Encoding.DER


def check_attestation(attestation_object, client_data, *, settings, challenge, origin, rp_id, roots, revoked, now):
    """The full check of an app key's registration, from the attestation the app made for this flow's challenge."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, padding
    obj = cbor_whole(attestation_object)
    if not isinstance(obj, dict) or set(obj) != {"fmt", "attStmt", "authData"}:
        raise Refused("attestation-object")
    if obj["fmt"] != "android-key":
        raise Refused("format")
    statement = obj["attStmt"]
    if not isinstance(statement, dict) or not isinstance(statement.get("sig"), bytes):
        raise Refused("attestation-object")
    auth = parse_auth_data(obj["authData"])
    if not hmac.compare_digest(auth["rp_id_hash"], hashlib.sha256(rp_id.encode()).digest()):
        raise Refused("rp-id")
    if not auth["up"] or not auth["uv"]:
        raise Refused("user-verification")
    if auth["be"] or auth["bs"]:
        raise Refused("backup-eligible")
    if auth["aaguid"] != settings["app_aaguid"]:
        raise Refused("aaguid")
    try:
        data = json.loads(bytes(client_data).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise Refused("client-data")
    if not isinstance(data, dict) or data.get("type") != "webauthn.create":
        raise Refused("client-data")
    if not challenge or b64url_decode(str(data.get("challenge", ""))) != bytes(challenge):
        raise Refused("challenge")
    if data.get("origin") != origin or data.get("crossOrigin") not in (None, False):
        raise Refused("origin")
    client_hash = hashlib.sha256(bytes(client_data)).digest()
    certs = verify_chain(statement.get("x5c"), roots, now, revoked)
    leaf = certs[0]
    credential_key = cose_public_key(auth["cose_key"])
    if spki(leaf.public_key()) != spki(credential_key):
        raise Refused("key-mismatch")
    signed = bytes(obj["authData"]) + client_hash
    try:
        if statement.get("alg") == -7 and isinstance(credential_key, ec.EllipticCurvePublicKey):
            leaf.public_key().verify(statement["sig"], signed, ec.ECDSA(hashes.SHA256()))
        elif statement.get("alg") == -257 and not isinstance(credential_key, ec.EllipticCurvePublicKey):
            leaf.public_key().verify(statement["sig"], signed, padding.PKCS1v15(), hashes.SHA256())
        else:
            raise Refused("algorithm")
    except InvalidSignature:
        raise Refused("signature")
    kd = key_description(leaf)
    if not hmac.compare_digest(kd["challenge"], client_hash):
        raise Refused("challenge")
    facts = check_key_description(kd, settings)
    facts.update({"format": "android-key",
                  "chain": [c.subject.rfc4514_string()[:120] for c in certs],
                  "chain_serials": [format(c.serial_number, "x") for c in certs],
                  "anchor_sha256": hashlib.sha256(_anchor(certs, roots).public_bytes(_der())).hexdigest(),
                  "credential_id": b64url_encode(auth["credential_id"]),
                  "cose_sha256": hashlib.sha256(auth["cose_bytes"]).hexdigest(),
                  "leaf_sha256": hashlib.sha256(leaf.public_bytes(_der())).hexdigest(),
                  "aaguid": auth["aaguid"], "backup_eligible": False})
    return facts


def leaf_from_pem(pem):
    from cryptography import x509
    if not pem:
        raise Refused("no-attestation")
    try:
        return x509.load_pem_x509_certificate(pem.encode() if isinstance(pem, str) else pem)
    except ValueError:
        raise Refused("no-attestation")


RECORD_FIELDS = ("user", "device", "credential_id", "cose_sha256", "leaf_sha256", "aaguid", "kind", "verified_at",
                 "request", "security_level", "boot_state", "chain_serials")


def record_payload(record):
    return json.dumps({k: record.get(k) for k in RECORD_FIELDS}, sort_keys=True, separators=(",", ":"))


def judge_device(device, *, settings, apple_member, record, mac, revoked=None):
    """One passkey used to sign in. `device` holds what authentik stores: pk, user, aaguid, credential_id,
    public_key (base64url COSE) and leaf_pem. `revoked`: Google's revoked serials, or None when the list could not be
    read. Returns "app" or "apple", or raises Refused."""
    aaguid = normal_aaguid(device["aaguid"])
    if aaguid in settings["apple_aaguids"]:
        if apple_member:
            return "apple"
        raise Refused("apple-not-in-group")
    if aaguid != settings["app_aaguid"]:
        raise Refused("provider-refused")
    if not isinstance(record, dict) or not isinstance(record.get("mac"), str):
        raise Refused("not-enrolled")
    if not hmac.compare_digest(record["mac"], mac(record_payload(record))):
        raise Refused("record-tampered")
    leaf = leaf_from_pem(device.get("leaf_pem"))
    expected = {"user": device["user"], "device": device["pk"], "credential_id": device["credential_id"],
                "cose_sha256": hashlib.sha256(b64url_decode(device["public_key"])).hexdigest(),
                "leaf_sha256": hashlib.sha256(leaf.public_bytes(_der())).hexdigest(), "aaguid": aaguid}
    for key, value in expected.items():
        if record.get(key) != value:
            raise Refused("record-mismatch")
    # The certificate's contents are checked again against today's settings (removing a signing digest stops its
    # keys), and the chain recorded at enrolment against Google's revocation list as it is today.
    check_key_description(key_description(leaf), settings)
    serials = record.get("chain_serials")
    if not isinstance(serials, list) or not serials:
        raise Refused("record-mismatch")
    if revoked is not None and set(serials) & set(revoked):
        raise Refused("revoked")
    return "app"


def judge_signin(devices, *, settings, apple_member, records, mac, revoked=None):
    """Every passkey verified in this sign-in must pass; a sign-in without a passkey is refused."""
    if not devices:
        raise Refused("no-passkey")
    kinds = []
    for device in devices:
        kinds.append(judge_device(device, settings=settings, apple_member=apple_member,
                                  record=records.get(str(device["pk"])), mac=mac, revoked=revoked))
    return kinds


def check_target(*, target_protected, by_administrator):
    """An administrator (or a member of a protected group) gets a phone key only through an invitation an
    administrator made: an issuing service must not be able to take over an administrator's account."""
    if target_protected and not by_administrator:
        raise Refused("user-protected")


def invitation_details(invite, *, settings, flow_slug, now, issuer_ok):
    """The invitation the app consumed, in the flow it was consumed in (`flow_slug`): one of our two enrollment flows,
    its own flow, single use, expiring soon enough, made by an issuer allowed for that flow (`issuer_ok`), and naming
    exactly the fields of one purpose. Returns {kind, purpose, username, email, request, reason}:
      phone flow, first enrolment: username, email, erp_signup_request;
      phone flow, re-key (P172):  username, email, erp_signup_request, rekey (the JSON value true);
      tablet flow (P172):         username, email, erp_tablet_request, tablet_reason."""
    if invite is None:
        raise Refused("invitation-missing")
    kinds = {settings["enrollment_flow"]: "phone", settings["tablet_flow"]: "tablet"}
    if flow_slug not in kinds or invite["flow_slug"] != flow_slug:
        raise Refused("invitation-flow")
    kind = kinds[flow_slug]
    if not invite["single_use"] or not invite["expiring"] or not invite["expires"]:
        raise Refused("invitation-not-single-use")
    if invite["expires"] <= now:
        raise Refused("invitation-expired")
    if (invite["expires"] - now).total_seconds() > settings["invitation_max_hours"] * 3600:
        raise Refused("invitation-too-long")
    if not issuer_ok:
        raise Refused("invitation-issuer")
    data = invite["fixed_data"] or {}
    if not isinstance(data, dict):
        raise Refused("invitation-fields")
    purposes = [p for (k, p), fields in INVITATION_FIELDS.items() if k == kind and set(data) == set(fields)]
    if len(purposes) != 1:
        raise Refused("invitation-fields")
    for name in data:
        value = data[name]
        if name == "rekey":
            if value is not True:
                raise Refused("invitation-fields")
            continue
        if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > FIELD_LIMITS[name]:
            raise Refused("invitation-fields")
    purpose = purposes[0]
    request = data.get("erp_signup_request") or data.get("erp_tablet_request")
    return {"kind": kind, "purpose": purpose, "username": data["username"], "email": data["email"],
            "request": request, "reason": data.get("tablet_reason")}


def check_invitation(invite, *, settings, flow_slug, now, issuer_ok):
    """The phone flow's invitation (P82 interface). Returns (username, email, request)."""
    details = invitation_details(invite, settings=settings, flow_slug=flow_slug, now=now, issuer_ok=issuer_ok)
    return details["username"], details["email"], details["request"]


# --- devices (P173: the server rules of P172) --------------------------------------------------------------------

def route_of(sign_count):
    """Which route a passkey sign-in took, from the signature counter the app signed into the assertion
    (CONTRACT.md, section 3): odd when the app signed itself in on that device, even (0 included) when it signed in
    a computer by QR. The counter is inside the signed authenticator data, so the computer cannot change it."""
    if isinstance(sign_count, bool) or not isinstance(sign_count, int) or sign_count < 0:
        raise Refused("counter")
    return "app" if sign_count % 2 == 1 else "qr"


def device_class(used, parity=True):
    """The device class of one sign-in. `used`: (verdict, record kind, signature counter) of every passkey verified
    in it, where the verdict is judge_device's ("app" or "apple"), the record kind the enrolled key's ("phone" or
    "tablet") and the counter the one signed in this assertion. A tablet key signs in only its own tablet, never a
    computer by QR. Without `parity` (the app not yet confirmed to follow the counter rule) no sign-in is a phone or
    a tablet: a phone key is a second device ("qr") and a tablet key is refused."""
    classes = set()
    for verdict, kind, count in used:
        if verdict == "apple":
            classes.add("apple")
            continue
        route = route_of(count) if parity else "qr"
        if kind == "tablet" and not parity:
            raise Refused("counter-route-off")
        if kind == "tablet":
            if route != "app":
                raise Refused("tablet-not-for-qr")
            classes.add("tablet")
        elif kind == "phone":
            classes.add("phone" if route == "app" else "qr")
        else:
            raise Refused("record-mismatch")
    if len(classes) != 1:
        raise Refused("mixed-devices")
    return classes.pop()


def class_of_login(context):
    """The device class a sign-in recorded, from its login event's context (auth_method_args), or None for a
    sign-in outside the rule (an exempt flow, the administrators' recovery link, a sign-in made before P173)."""
    args = context.get("auth_method_args") if isinstance(context, dict) else None
    value = args.get(DEVICE_CLAIM) if isinstance(args, dict) else None
    return value if value in DEVICE_CLASSES else None


def login_id(login):
    """What the two marks in a sign-in session hold: the login they were set for. The same person may sign in again in
    a browser that is still signed in; the session then keeps what is in it, but it is a new login with a new end."""
    return str(getattr(login, "pk", None) or "") or "unknown"


def claim_value(context, limited=True, suspended=False):
    """The ID-token claim of a sign-in session: {"unformat_device": <class>}, or nothing (the ERP refuses): nothing for
    a suspended person, and nothing for a second device whose sign-in was never limited (4 hours, one at a time)."""
    value = class_of_login(context)
    if not value or suspended or (value in SECOND_DEVICES and not limited):
        return {}
    return {DEVICE_CLAIM: value}


def pks_of_login(context):
    """The enrolled keys (pk) a sign-in used, from its login event."""
    args = context.get("auth_method_args") if isinstance(context, dict) else None
    value = args.get(DEVICE_PKS) if isinstance(args, dict) else None
    return {int(v) for v in value if isinstance(v, int) or (isinstance(v, str) and v.isdigit())}         if isinstance(value, list) else set()


def is_suspended(attributes):
    """Any value under app_keys_suspension suspends (fail closed); only lift_suspension removes it."""
    return bool(isinstance(attributes, dict) and attributes.get(SUSPENSION))


def is_tablet_blocked(attributes):
    """Any value under app_keys_tablet_blocked refuses the person's tablet key (fail closed); only allow_tablet
    removes it (P183, the kill switch: "a tablet stays blocked until the admin allows it again")."""
    return bool(isinstance(attributes, dict) and attributes.get(TABLET_BLOCK))


def other_than(kept, found):
    """Whether a session of class `found` ends when everything but `kept` ends: every other class, and a session
    outside the rule (None)."""
    return found != kept


def capped_expiry(current, now):
    """A second device's sign-in ends SECOND_DEVICE_HOURS after it was made, or earlier if the login step says so."""
    cap = now + timedelta(hours=SECOND_DEVICE_HOURS)
    return cap if current is None or current > cap else current


def check_user_handle(user_handle, user_uid):
    """K16c: an ERP Mobile key's assertion carries the user handle the app was given at enrolment (`user.id`, which
    authentik makes from the person's uid). authentik 2026.8.7 does not compare it; this does. The handle is not
    signed by the key, so this is a consistency check (the right key for the right person's account), not a proof.
    No handle (missing, null or an empty string) is accepted (owner, 18 December 2026): authentik 2026.8.7's own flow
    page posts every assertion with `userHandle: null`, so the browser and QR route never carries one; the signature,
    checked by authentik against the stored key found by its credential id, already proves the key. A handle that is
    present must still be this person's."""
    if user_handle is None or user_handle == "":
        return
    if not isinstance(user_handle, str):
        raise Refused("user-handle")
    try:
        sent = b64url_decode(user_handle)
    except Refused:
        raise Refused("user-handle")
    if not hmac.compare_digest(sent, str(user_uid).encode("utf-8")):
        raise Refused("user-handle")


def check_command(context, *, caller_ok, target_internal, target_protected=False):
    """A call through the command policy (CONTRACT.md, section 8): an allowed caller, a known action, a reason for
    every action that changes something, and a person (not a service account), never an administrator or a member of
    a protected group. Returns (action, reason)."""
    if not caller_ok:
        raise Refused("caller")
    if not isinstance(context, dict) or context.get("action") not in COMMANDS:
        raise Refused("command")
    action, reason = context["action"], context.get("reason")
    if action != "status" and (not isinstance(reason, str) or not reason.strip() or reason != reason.strip()
                               or len(reason) > REASON_MAX):
        raise Refused("reason")
    if not target_internal:
        raise Refused("user-not-allowed")
    if action != "status" and target_protected:
        raise Refused("user-protected")
    return action, (reason if action != "status" else None)


# --- authentik ----------------------------------------------------------------------------------------------------

def _settings():
    return settings_from(SETTINGS)


def _plan_context(policy_request):
    plan = policy_request.context.get("flow_plan")
    return plan.context if plan is not None else policy_request.context


def _in_flow(policy_request):
    """The flow gates act only inside a flow. A policy test through the API (which any holder of view_policy can run,
    with a context of their own) carries no FlowPlan and is refused."""
    from authentik.flows.planner import FlowPlan
    return isinstance(policy_request.context.get("flow_plan"), FlowPlan)


def _mac(payload):
    from django.utils.crypto import salted_hmac
    return salted_hmac("app-keys-record", payload, algorithm="sha256").hexdigest()


def _event(policy_request, gate, result, person=None, **context):
    """Every decision: an authentik event `custom_app_keys` (Events in the admin interface, with the person) and a
    line in the server log ("app-keys decision"), with the gate, the result and the reason code."""
    from structlog.stdlib import get_logger
    from authentik.events.models import Event
    get_logger("app-keys").info("app-keys decision", gate=gate, result=result, code=context.get("code"),
                                person=getattr(person, "username", None))
    event = Event.new("app_keys", app="app-keys", gate=gate, result=result, **context)
    user = person if person is not None and getattr(person, "pk", None) else policy_request.user
    if policy_request.http_request is not None:
        event.from_http(policy_request.http_request, user=user)
    else:
        event.save()


def _roots(settings):
    if settings["attestation_roots"] != "authentik-bundled":
        return list(settings["attestation_roots"])
    from webauthn.helpers import known_root_certs
    return [getattr(known_root_certs, name) for name in sorted(dir(known_root_certs))
            if name.startswith("google_hardware_attestation_root_")]


def _revoked(settings):
    """The revocation list through authentik's shared cache (the server and worker see the same copy)."""
    from django.core.cache import cache
    from authentik.lib.utils.http import get_http_session
    prefix = "app-keys-revocation-" + hashlib.sha256(settings["revocation_url"].encode()).hexdigest()[:16] + "-"

    def fetch():
        response = get_http_session().get(settings["revocation_url"], timeout=10)
        response.raise_for_status()
        return response.json()["entries"]

    return revocation_serials(settings, cache_get=lambda k: cache.get(prefix + k),
                              cache_set=lambda k, v, t: cache.set(prefix + k, v, t), fetch=fetch,
                              now=datetime.now(timezone.utc))


def _apple_member(user, settings):
    # Direct membership only: a child group of the Apple group does not carry the exception.
    return bool(settings["apple_group"]) and user.groups.filter(name=settings["apple_group"]).exists()


def _device_view(device):
    return {"pk": device.pk, "user": device.user_id, "aaguid": str(device.aaguid), "credential_id": device.credential_id,
            "public_key": device.public_key, "leaf_pem": device.attestation_certificate_pem,
            "sign_count": device.sign_count}


def _signin_revocation(settings, devices):
    """At sign-in the recorded chain is checked against the revocation list too. If Google's list cannot be read
    (and no copy of the last revocation_stale_hours is left), "check" lets the key through and records
    "revocation-unchecked" in the decision, because the key was fully checked at enrolment; "strict" refuses."""
    if settings["revocation"] == "off" or not any(normal_aaguid(d["aaguid"]) == settings["app_aaguid"] for d in devices):
        return set(), "not needed"
    try:
        return _revoked(settings)
    except Refused:
        if settings["signin_revocation"] == "strict":
            raise
        return None, "revocation-unchecked"


def _compliant(device, user, settings):
    try:
        judge_device(_device_view(device), settings=settings, apple_member=_apple_member(user, settings),
                     record=(user.attributes or {}).get(RECORDS, {}).get(str(device.pk)), mac=_mac)
        return True
    except Refused:
        return False


def _remove_unready_keys(user, settings):
    """Delete this person's passkeys that were never used and the rule does not accept (made in a refused setup)."""
    from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
    removed = 0
    for device in WebAuthnDevice.objects.filter(user=user, last_used__isnull=True):
        if not _compliant(device, user, settings):
            device.delete()
            removed += 1
    return removed




def _person(pk, active_only=True):
    from authentik.core.models import User
    found = User.objects.filter(pk=pk)
    return (found.filter(is_active=True) if active_only else found).first() if pk else None


def _session_data(auth):
    """The session data of an authenticated session (its login event, the second-device mark), or {}."""
    from importlib import import_module
    from django.conf import settings as django_settings
    try:
        return dict(import_module(django_settings.SESSION_ENGINE).SessionStore(auth.session.session_key).load())
    except Exception:
        return {}


def _event_context(data):
    from authentik.events.signals import SESSION_LOGIN_EVENT
    return getattr(data.get(SESSION_LOGIN_EVENT), "context", None)


def _end_sessions(user, classes, keep=None, keys=None, but=None):
    """End the person's sign-in sessions whose device class is in `classes` (all of them when None), except `keep`
    (a session key) and, with `but`, except the sessions of that one class (the kill switch: everything but the
    phone, sessions outside the rule included). Deleting a session is authentik's own logout: back-channel logout to the apps that take it, and
    its access tokens go with it. authentik keeps a session's refresh and device tokens when the session goes (it
    only clears their link), so they are deleted here first."""
    from authentik.core.models import AuthenticatedSession
    from authentik.events.signals import get_login_event
    from authentik.providers.oauth2.models import DeviceToken, RefreshToken
    ended = 0
    for auth in AuthenticatedSession.objects.filter(user=user).select_related("session"):
        if keep is not None and auth.session_id == keep:
            continue
        if classes is not None or keys is not None or but is not None:
            context = getattr(get_login_event(auth), "context", None)
            if classes is not None and class_of_login(context) not in classes:
                continue
            if but is not None and not other_than(but, class_of_login(context)):
                continue
            if keys is not None and not pks_of_login(context) & set(keys):
                continue
        RefreshToken.objects.filter(session=auth).delete()
        DeviceToken.objects.filter(session=auth).delete()
        auth.delete()
        ended += 1
    return ended


def _end_everything(user):
    """A suspension: every session, every OAuth grant, flow link, app password and API token of the person ends
    (administrators' API tokens stay, as in P82's apply)."""
    from authentik.core.models import Token
    from authentik.flows.models import FlowToken
    from authentik.providers.oauth2.models import AccessToken, DeviceToken, RefreshToken
    out = {"sessions_ended": _end_sessions(user, None), "grants_ended": 0}
    for model in (AccessToken, RefreshToken, DeviceToken):
        out["grants_ended"] += model.objects.filter(user=user).delete()[0]
    out["flow_links_ended"] = FlowToken.objects.filter(user=user).delete()[0]
    out["personal_logins_ended"] = 0 if user.is_superuser else Token.objects.including_expired().filter(
        user=user, intent__in=("app_password", "api")).delete()[0]
    return out


def signin_gate(policy_request):
    """After a passkey sign-in step: every passkey verified in this flow follows the rule, and there is one. The
    sign-in's device class (phone, tablet, qr, apple) is decided here and kept in the flow's auth_method_args, from
    which authentik writes it into the login event of the new session; the ID-token claim reads it from there."""
    from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
    settings = _settings()
    ctx = _plan_context(policy_request)
    user = ctx.get("pending_user")
    try:
        if not _in_flow(policy_request):
            raise Refused("not-in-flow")
        if user is None or not user.pk or not user.is_active:
            raise Refused("no-user")
        person = _person(user.pk)
        if person is None:
            raise Refused("no-user")
        args = ctx.get("auth_method_args") or {}
        used = [d for d in list(args.get("mfa_devices") or []) + [args.get("device")] if isinstance(d, WebAuthnDevice)]
        seen, devices = set(), []
        for device in used:
            current = WebAuthnDevice.objects.filter(pk=device.pk, user=person, confirmed=True).first()
            if current is None:
                raise Refused("unknown-key")
            if current.pk not in seen:
                seen.add(current.pk)
                view = _device_view(current)
                # The counter of THIS assertion: the device object the passkey step verified and kept in the plan.
                # The database row may already hold a later sign-in's counter (another route of the same key).
                view["sign_count"] = device.sign_count
                devices.append(view)
        revoked, revocation = _signin_revocation(settings, devices)
        records = (person.attributes or {}).get(RECORDS, {})
        kinds = judge_signin(devices, settings=settings, apple_member=_apple_member(person, settings),
                             records=records, mac=_mac, revoked=revoked)
        device = device_class([(verdict, (records.get(str(d["pk"])) or {}).get("kind"), d["sign_count"])
                               for verdict, d in zip(kinds, devices)], parity=settings["counter_route"] == "parity")
        if device == "tablet" and is_tablet_blocked(person.attributes):
            # P183: the person's kill switch blocked the tablet; the admin allows it again (allow_tablet).
            raise Refused("tablet-blocked")
    except Refused as refused:
        _event(policy_request, "signin", "refused", person=user, code=refused.code)
        return False
    method_args = ctx.get("auth_method_args")
    if not isinstance(method_args, dict):
        method_args = ctx["auth_method_args"] = {}
    method_args[DEVICE_CLAIM] = device
    method_args[DEVICE_PKS] = [d["pk"] for d in devices]
    # The executor does not save the plan after this re-evaluation; a step that shows a page before the sign-in step
    # would otherwise lose the class.
    if policy_request.http_request is not None and hasattr(policy_request.http_request, "session"):
        policy_request.http_request.session.modified = True
    _event(policy_request, "signin", "accepted", person=user, kinds=kinds, revocation=revocation, device_class=device)
    return True


def suspended_gate(policy_request):
    """After the sign-in gate, and at the start of every authorization flow (every app's sign-in through this service,
    whatever flow made the session): a person whose keys are suspended is refused (APP_KEY_SUSPENDED)."""
    ctx = _plan_context(policy_request)
    user = ctx.get("pending_user") or policy_request.user
    try:
        if not _in_flow(policy_request):
            raise Refused("not-in-flow")
        person = _person(getattr(user, "pk", None), active_only=False)
        if person is None:
            raise Refused("no-user")
        if is_suspended(person.attributes):
            raise Refused("suspended")
    except Refused as refused:
        _event(policy_request, "suspended", "refused", person=user if getattr(user, "pk", None) else None,
               code=refused.code)
        return False
    return True


def _limit_session(http, user, method_args):
    """The signed-in session of `http`: refuse a suspended person; give a second device's sign-in (tablet or QR) that
    has not been limited yet an absolute end SECOND_DEVICE_HOURS after the sign-in, and mark it limited. A phone or
    Apple sign-in is left as it is. Nobody else's session ends here (_take_slot does that). Returns the device class or
    raises Refused."""
    from django.utils.timezone import now
    from authentik.events.signals import SESSION_LOGIN_EVENT
    session = getattr(http, "session", None)
    signed_in = getattr(http, "user", None)
    key = getattr(session, "session_key", None)
    if not key or user is None or not getattr(signed_in, "is_authenticated", False) or signed_in.pk != user.pk:
        raise Refused("no-session")
    person = _person(user.pk, active_only=False)
    if person is None or is_suspended(person.attributes):
        raise Refused("suspended")
    login = session.get(SESSION_LOGIN_EVENT)
    device = class_of_login({"auth_method_args": method_args}) or class_of_login(getattr(login, "context", None))
    if device not in SECOND_DEVICES or session.get(SECOND_DEVICE_MARK) == login_id(login):
        return device
    made = getattr(login, "created", None) or now()
    session.set_expiry(capped_expiry(session.get_expiry_date(), min(made, now())))
    session[SECOND_DEVICE_MARK] = login_id(login)
    session.save()
    if session.get_expiry_date() <= now():
        raise Refused("past-4-hours")
    return device


def _take_slot(http, user, device):
    """One second device at a time: the first application a second device's sign-in opens ends the person's other
    second-device sign-ins, once. Not at the login itself: a computer's lock signs the person in only to hear who it
    is and opens nothing, and ending the others there would end the very session behind that lock. The phone's sign-in
    is never ended by a second device. Returns how many ended."""
    from authentik.events.signals import SESSION_LOGIN_EVENT
    session = http.session
    login = login_id(session.get(SESSION_LOGIN_EVENT))
    if device not in SECOND_DEVICES or session.get(SLOT_MARK) == login:
        return 0
    session[SLOT_MARK] = login
    session.save()
    return _end_sessions(user, SECOND_DEVICES, keep=session.session_key)


def session_gate(policy_request):
    """Right after the sign-in step, in the new session: _limit_session. When it refuses, the new session is ended
    (fail closed)."""
    from django.contrib.auth import logout
    ctx = _plan_context(policy_request)
    http = policy_request.http_request
    if not _in_flow(policy_request):
        _event(policy_request, "session", "refused", code="not-in-flow")
        return False
    user = ctx.get("pending_user") or getattr(http, "user", None)
    try:
        device = _limit_session(http, user, ctx.get("auth_method_args"))
    except Exception as exc:
        code = exc.code if isinstance(exc, Refused) else "error"
        if getattr(getattr(http, "user", None), "is_authenticated", False):
            try:
                logout(http)
            except Exception:
                pass
        _event(policy_request, "session", "refused", person=user, code=code)
        return False
    if device in SECOND_DEVICES:
        _event(policy_request, "session", "accepted", person=user, device_class=device, hours=SECOND_DEVICE_HOURS)
    return True


def authorize_gate(policy_request, message):
    """Bound to every authorization flow itself (a flow policy, checked when an app's sign-in is planned, so the
    silent redirect back to the app stays): a suspended person is refused, a second device whose sign-in was never
    limited (a browser that skipped the request after the sign-in step) is limited here, and the first application a
    second device opens takes the person's one place for it (_take_slot). A policy test through the API has no flow as
    its object and is refused."""
    from django.contrib.auth import logout
    from authentik.flows.models import Flow
    http = policy_request.http_request
    user = policy_request.user
    try:
        if not isinstance(policy_request.obj, Flow) or policy_request.obj.designation != "authorization":
            raise Refused("not-a-flow")
        device = _limit_session(http, user, None)
        ended = _take_slot(http, user, device)
    except Exception as exc:
        code = exc.code if isinstance(exc, Refused) else "error"
        message("APP_KEY_SUSPENDED: Your key is suspended. Ask your HR or your administrator." if code == "suspended"
                else "APP_KEY_SESSION_REFUSED: Sign in again with your phone.")
        if code not in ("not-a-flow", "no-session"):
            try:
                logout(http)
            except Exception:
                pass
        _event(policy_request, "authorize", "refused", person=user if getattr(user, "pk", None) else None, code=code)
        return False
    if ended:
        _event(policy_request, "authorize", "accepted", person=user, device_class=device, ended_previous=ended)
    return True



def _is_protected(user, settings):
    """An administrator, also when the administrators' group gives no full rights, or a member of a protected group."""
    names = [ADMIN_GROUP, *settings["protected_groups"]]
    return bool(user.is_superuser or user.all_groups().filter(name__in=names).exists()
                or user.all_groups().filter(is_superuser=True).exists())


def _caller_ok(http, caller, settings):
    """Only the ERP's service account may call: with its API token in the Authorization header, in the invitation
    issuers' group, and no administrator. As in integrations/authentik/browser-block."""
    scheme, _, token = str(getattr(http, "META", {}).get("HTTP_AUTHORIZATION", "")).partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return False
    if caller is None or not getattr(caller, "is_authenticated", False) or not getattr(caller, "is_active", False):
        return False
    if caller.type != "service_account" or _is_protected(caller, settings):
        return False
    group = settings["invitation_issuer_group"]
    return bool(group) and caller.all_groups().filter(name=group).exists()


def command_app_slug(settings):
    """The application whose access check carries the ERP's calls (CONTRACT.md, section 8)."""
    return settings["namespace"] + "-commands"


def command_gate(policy_request, message):
    """The ERP's calls (CONTRACT.md, section 8), bound to the application `<namespace>-commands` (no provider, never
    in anyone's library) and reached through authentik's access check of that application:
    GET /api/v3/core/applications/<namespace>-commands/check_access/?person=<pk>&action=<action>&reason=<why>.
    Only the ERP's service account may call (_caller_ok); the person is `person`. The answer's `passing` is the result;
    the policy's message is "APP_KEYS_OK <json>" or "APP_KEYS_REFUSED <code>". Any other evaluation of the application (a library listing)
    refuses without a record."""
    from django.db import transaction
    from django.utils.timezone import now
    from authentik.core.models import Application, User
    settings = _settings()
    http = policy_request.http_request
    obj = policy_request.obj
    if (http is None or _in_flow(policy_request) or not isinstance(obj, Application)
            or obj.slug != command_app_slug(settings)
            or not str(getattr(http, "path", "")).endswith("/core/applications/" + obj.slug + "/check_access/")):
        return False
    caller = getattr(http, "user", None)
    query = getattr(http, "GET", {})
    target, action, reason = None, None, None
    try:
        person = str(query.get("person", ""))
        target = _person(int(person), active_only=False) if person.isdigit() else None
        protected = target is not None and _is_protected(target, settings)
        call = {"action": query.get("action")}
        if query.get("reason") is not None:
            call["reason"] = query.get("reason")
        action, reason = check_command(call, caller_ok=_caller_ok(http, caller, settings),
                                       target_internal=target is not None and target.type == "internal",
                                       target_protected=protected)
        result = {"action": action}
        if action == "status":
            classes = {}
            from authentik.core.models import AuthenticatedSession
            from authentik.events.signals import get_login_event
            for auth in AuthenticatedSession.objects.filter(user=target).select_related("session"):
                name = class_of_login(getattr(get_login_event(auth), "context", None)) or "outside-the-rule"
                classes[name] = classes.get(name, 0) + 1
            suspension = (target.attributes or {}).get(SUSPENSION)
            result.update(suspended=is_suspended(target.attributes), sessions=classes,
                          suspended_since=suspension.get("since") if isinstance(suspension, dict) else None)
        elif action == "suspend":
            with transaction.atomic():
                person = User.objects.select_for_update().get(pk=target.pk)
                attributes = dict(person.attributes or {})
                result["already"] = is_suspended(attributes)
                if not result["already"]:
                    attributes[SUSPENSION] = {"since": now().isoformat(), "reason": reason, "by": caller.username}
                    person.attributes = attributes
                    person.save(update_fields=["attributes"])
            result.update(_end_everything(person))
        elif action == "lift_suspension":
            with transaction.atomic():
                person = User.objects.select_for_update().get(pk=target.pk)
                attributes = dict(person.attributes or {})
                result["was_suspended"] = is_suspended(attributes)
                record = attributes.get(SUSPENSION)
                if isinstance(record, dict) and record.get("by_admin"):
                    # An administrator's own decision, in the person's attributes: taken out there, not by a call.
                    raise Refused("suspension-by-admin")
                if SUSPENSION in attributes:
                    attributes.pop(SUSPENSION)
                    person.attributes = attributes
                    person.save(update_fields=["attributes"])
        elif action == "end_other_sessions":
            # P183, the kill switch: everything but the phone ends, and the tablet's key is blocked until allow_tablet.
            with transaction.atomic():
                person = User.objects.select_for_update().get(pk=target.pk)
                attributes = dict(person.attributes or {})
                result["tablet_already_blocked"] = is_tablet_blocked(attributes)
                if not result["tablet_already_blocked"]:
                    attributes[TABLET_BLOCK] = {"since": now().isoformat(), "reason": reason, "by": caller.username}
                    person.attributes = attributes
                    person.save(update_fields=["attributes"])
            result["sessions_ended"] = _end_sessions(target, None, but="phone")
        elif action == "allow_tablet":
            with transaction.atomic():
                person = User.objects.select_for_update().get(pk=target.pk)
                attributes = dict(person.attributes or {})
                result["was_blocked"] = is_tablet_blocked(attributes)
                if TABLET_BLOCK in attributes:
                    attributes.pop(TABLET_BLOCK)
                    person.attributes = attributes
                    person.save(update_fields=["attributes"])
        else:
            result["sessions_ended"] = _end_sessions(target, SECOND_DEVICES)
    except Refused as refused:
        message("APP_KEYS_REFUSED " + refused.code)
        _event(policy_request, "command", "refused", person=target, code=refused.code,
               caller=getattr(caller, "username", None), command=str(action)[:40])
        return False
    message("APP_KEYS_OK " + json.dumps(result, sort_keys=True))
    # Event.new takes "action" itself: the command goes in as "command".
    _event(policy_request, "command", "accepted", person=target, caller=caller.username, reason=reason,
           command=result.pop("action"), **result)
    return True


def handle_gate(policy_request):
    """Bound to the passkey sign-in step itself (re-evaluated on every request of that step): when the request is the
    app's answer with an ERP Mobile key, a userHandle it carries must be the person's WebAuthn user id (none is
    accepted). Otherwise the step is left out, so no passkey is verified and the sign-in gate after it refuses
    (APP_KEY_SIGNIN_REFUSED). Showing the step (GET), another device class, and Apple keys pass unchanged."""
    from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
    settings = _settings()
    if not _in_flow(policy_request):
        return False
    http = policy_request.http_request
    if http is None or getattr(http, "method", "GET") != "POST":
        return True
    data = getattr(http, "data", None)
    if not isinstance(data, dict) or not isinstance(data.get("webauthn"), dict):
        return True
    answer = data["webauthn"]
    device = WebAuthnDevice.objects.filter(credential_id=str(answer.get("id", ""))).select_related("user").first()
    if device is None or normal_aaguid(device.aaguid) != settings["app_aaguid"]:
        return True
    try:
        response = answer.get("response") if isinstance(answer.get("response"), dict) else {}
        check_user_handle(response.get("userHandle"), device.user.uid)
    except Refused as refused:
        _event(policy_request, "handle", "refused", person=device.user, code=refused.code)
        return False
    return True


def claim_mapping(token):
    """The scope mapping of the ERP's provider: {"unformat_device": <class>} from the login event authentik keeps in
    the token's sign-in session, which only the sign-in gate writes. Nothing a client sends reaches it."""
    from authentik.events.signals import SESSION_LOGIN_EVENT
    session = getattr(token, "session", None)
    if session is None:
        return {}
    data = _session_data(session)
    person = _person(getattr(token, "user_id", None) or getattr(getattr(token, "user", None), "pk", None),
                     active_only=False)
    return claim_value(_event_context(data), limited=data.get(SECOND_DEVICE_MARK) == login_id(data.get(SESSION_LOGIN_EVENT)),
                       suspended=person is None or is_suspended(person.attributes))


def setup_gate(policy_request):
    """After a passkey setup step in any other flow: only an Apple key of a group member (or an already enrolled app
    key) may stay; a key the rule refuses is deleted at once and the flow stops."""
    settings = _settings()
    if not _in_flow(policy_request):
        _event(policy_request, "setup", "refused", code="not-in-flow")
        return False
    ctx = _plan_context(policy_request)
    user = ctx.get("pending_user") or policy_request.user
    if user is None or not user.pk:
        _event(policy_request, "setup", "refused", code="no-user")
        return False
    removed = _remove_unready_keys(user, settings)
    if removed:
        _event(policy_request, "setup", "refused", person=user, code="provider-refused", removed=removed)
        return False
    return True


def _administrator_invites(issuer):
    """An invitation an administrator made: with full rights now, or in an approved window of the full-rights account,
    also after that window has ended and the account is off again (as invite-recovery's may_invite)."""
    return bool(issuer and issuer.is_superuser and (issuer.is_active or issuer.username == FULL_RIGHTS))


def invitation_gate(policy_request):
    """After the invitation step of one of the app's two enrollment flows (the phone's, the tablet's): the invitation
    is for this flow, from an issuer allowed for it, for one purpose (first enrolment, re-key, tablet), and names an
    existing person who is not suspended; a tablet needs the person's phone key first."""
    from django.utils.timezone import now
    from authentik.core.models import User
    from authentik.flows.models import Flow
    from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
    settings = _settings()
    ctx = _plan_context(policy_request)
    user, details = None, None
    try:
        if not _in_flow(policy_request):
            raise Refused("not-in-flow")
        flow_slug = Flow.objects.filter(pk=policy_request.context["flow_plan"].flow_pk).values_list(
            "slug", flat=True).first()
        invite = ctx.get("invitation") if ctx.get("invitation_in_effect") else None
        view = None
        if invite is not None:
            view = {"flow_slug": invite.flow.slug if invite.flow_id else None, "single_use": invite.single_use,
                    "expiring": invite.expiring, "expires": invite.expires, "fixed_data": invite.fixed_data}
        issuer = User.objects.filter(pk=getattr(invite, "created_by_id", None)).first()
        by_administrator = _administrator_invites(issuer)
        group = settings["tablet_issuer_group"] if flow_slug == settings["tablet_flow"] else settings[
            "invitation_issuer_group"]
        issuer_ok = by_administrator or (bool(issuer) and issuer.is_active and bool(group)
                                         and issuer.all_groups().filter(name=group).exists())
        details = invitation_details(view, settings=settings, flow_slug=flow_slug, now=now(), issuer_ok=issuer_ok)
        user = User.objects.filter(username=details["username"], is_active=True).first()
        if user is None or (user.email or "").lower() != details["email"].lower():
            raise Refused("user-unknown")
        if user.type != "internal":
            raise Refused("user-not-allowed")
        if settings["user_groups"] and not user.all_groups().filter(name__in=settings["user_groups"]).exists():
            raise Refused("user-not-allowed")
        check_target(target_protected=_is_protected(user, settings), by_administrator=by_administrator)
        if is_suspended(user.attributes):
            raise Refused("user-suspended")
        if details["purpose"] == "enrol":
            # A person who has a phone key gets a new one only through a re-key (the ERP's face match and the
            # project manager's confirmation, P172), never through a first-enrolment invitation.
            records = (user.attributes or {}).get(RECORDS, {})
            phones = [int(pk) for pk, r in records.items() if str(pk).isdigit() and isinstance(r, dict)
                      and r.get("kind") == "phone"]
            if WebAuthnDevice.objects.filter(user=user, pk__in=phones).exists():
                raise Refused("already-enrolled")
        if details["purpose"] == "rekey":
            # A re-key replaces an earlier enrolled phone key (its record), which may already be gone from the phone.
            records = (user.attributes or {}).get(RECORDS, {})
            if not any(isinstance(r, dict) and r.get("kind") == "phone" for r in records.values()):
                raise Refused("no-earlier-key")
        if details["kind"] == "tablet":
            records = (user.attributes or {}).get(RECORDS, {})
            phones = [int(pk) for pk, r in records.items() if str(pk).isdigit() and isinstance(r, dict)
                      and r.get("kind") == "phone"]
            if not WebAuthnDevice.objects.filter(user=user, pk__in=phones, confirmed=True).exists():
                raise Refused("no-phone-key")
    except Refused as refused:
        _event(policy_request, "invitation", "refused", person=user, code=refused.code,
               purpose=details["purpose"] if details else None)
        return False
    # A key left over from an enrollment the app did not finish (never used, never recorded) goes now.
    _remove_unready_keys(user, settings)
    ctx["pending_user"] = user
    ctx["app_keys_user"] = user.pk
    ctx["app_keys_request"] = details["request"]
    ctx["app_keys_kind"] = details["kind"]
    ctx["app_keys_purpose"] = details["purpose"]
    ctx["app_keys_reason"] = details["reason"]
    return True


def enrolled_gate(policy_request):
    """After the app's key and its attestation reached the flow: check the attestation in full, record the key on the
    person (signed) with its kind (phone or tablet), and remove the person's previous key of the same kind: one phone
    and at most one tablet per person. A re-key is a phone enrolment that replaces the old phone key."""
    from django.db import transaction
    from django.db.models import Q
    from django.utils.timezone import now
    from authentik.core.models import User
    from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
    settings = _settings()
    ctx = _plan_context(policy_request)
    user = ctx.get("pending_user")
    kind = ctx.get("app_keys_kind", "phone")
    if (not _in_flow(policy_request) or user is None or not user.pk or ctx.get("app_keys_user") != user.pk
            or kind not in ("phone", "tablet")):
        _event(policy_request, "enrolled", "refused", person=user, code="no-user")
        return False
    revocation = None
    try:
        prompt = ctx.get("prompt_data") or {}
        http = policy_request.http_request
        if http is None:
            raise Refused("no-request")
        revoked, revocation = _revoked(settings)
        facts = check_attestation(
            b64url_decode(prompt.get(PROMPT_ATTESTATION)), b64url_decode(prompt.get(PROMPT_CLIENT_DATA)),
            settings=settings, challenge=ctx.get(CHALLENGE_KEY), origin=http.build_absolute_uri("/")[:-1],
            rp_id=http.get_host().split(":")[0], roots=_roots(settings), revoked=revoked,
            now=datetime.now(timezone.utc))
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=user.pk)
            if is_suspended(user.attributes):
                raise Refused("user-suspended")
            device = WebAuthnDevice.objects.select_for_update().filter(
                credential_id=facts["credential_id"], user=user, confirmed=True).first()
            if device is None or device.last_used is not None:
                raise Refused("key-not-found")
            stored = _device_view(device)
            if (hashlib.sha256(b64url_decode(stored["public_key"])).hexdigest() != facts["cose_sha256"]
                    or hashlib.sha256(leaf_from_pem(stored["leaf_pem"]).public_bytes(_der())).hexdigest()
                    != facts["leaf_sha256"] or normal_aaguid(stored["aaguid"]) != facts["aaguid"]):
                raise Refused("key-mismatch")
            records = dict((user.attributes or {}).get(RECORDS, {}))
            record = {"user": user.pk, "device": device.pk, "credential_id": device.credential_id,
                      "cose_sha256": facts["cose_sha256"], "leaf_sha256": facts["leaf_sha256"],
                      "aaguid": facts["aaguid"], "kind": kind, "verified_at": now().isoformat(),
                      "request": ctx.get("app_keys_request"), "security_level": facts["security_level"],
                      "boot_state": facts["boot_state"], "chain_serials": facts["chain_serials"]}
            record["mac"] = _mac(record_payload(record))
            # Outside the signed part (they do not decide a sign-in): the purpose, a tablet's reason, and the public
            # key for the ERP to check what the app signs (COSE as authentik stores it, and SubjectPublicKeyInfo).
            public = cose_public_key(cbor_whole(b64url_decode(stored["public_key"])))
            record.update(purpose=ctx.get("app_keys_purpose"), reason=ctx.get("app_keys_reason"),
                          public_key_cose=stored["public_key"],
                          public_key_spki=base64.b64encode(spki(public)).decode("ascii"))
            # One phone per person (owner, 26 November 2026) and one tablet (P172): the previous key of the same kind
            # goes when the new one is in, with any key of our AAGUID that has no record (an unfinished enrolment).
            same = [pk for pk, r in records.items() if isinstance(r, dict) and r.get("kind") == kind]
            recorded = [int(pk) for pk in records if str(pk).isdigit()]
            old = WebAuthnDevice.objects.filter(user=user).exclude(pk=device.pk).filter(
                Q(pk__in=[int(pk) for pk in same if str(pk).isdigit()])
                | (Q(aaguid=settings["app_aaguid"]) & ~Q(pk__in=recorded)))
            removed_pks = list(old.values_list("pk", flat=True))
            removed = len(removed_pks)
            old.delete()
            records = {pk: r for pk, r in records.items() if pk not in same}
            records[str(device.pk)] = record
            user.attributes = {**(user.attributes or {}), RECORDS: records}
            user.save(update_fields=["attributes"])
            device.name = "ERP Mobile " + kind + " key"
            device.save(update_fields=["name"])
        # The replaced key's device (a lost or handed-over phone, an old tablet) is signed out everywhere it signed in.
        try:
            ended = _end_sessions(user, None, keys=removed_pks) if removed_pks else 0
        except Exception as exc:
            # The new key is recorded; the failure is in the decision for the administrator to end them by hand.
            ended = "failed: " + type(exc).__name__
    except Refused as refused:
        removed_now = _remove_unready_keys(user, settings)
        _event(policy_request, "enrolled", "refused", person=user, code=refused.code, removed=removed_now,
               revocation=revocation, kind=kind)
        return False
    # What was verified, for the administrator and for a joint check with the app's developers (K12).
    _event(policy_request, "enrolled", "accepted", person=user, removed_previous=removed, kind=kind,
           ended_sessions_of_replaced=ended,
           purpose=ctx.get("app_keys_purpose"), request=ctx.get("app_keys_request"), format=facts["format"],
           security_level=facts["security_level"], boot_state=facts["boot_state"],
           signing_digests=facts["signing_digests"], chain=facts["chain"], anchor_sha256=facts["anchor_sha256"],
           revocation=revocation, backup_eligible=False)
    return True


GATES = {"signin": signin_gate, "setup": setup_gate, "invitation": invitation_gate, "enrolled": enrolled_gate,
         "suspended": suspended_gate, "session": session_gate, "authorize": authorize_gate, "command": command_gate,
         "handle": handle_gate}
