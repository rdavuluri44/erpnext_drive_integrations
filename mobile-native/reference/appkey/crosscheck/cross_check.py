#!/usr/bin/env python3
"""Cross-check of the Kotlin app-key reference (P82) against the sign-in service's own checker.

    python3 cross_check.py VECTORS.json [--checker .../app_keys.py] [--testvectors .../testvectors.py]
                           [--webauthn auto|required|off]

VECTORS.json is written by the reference's CrossCheckVectors (run.sh does both steps): registrations and sign-ins
built by the Kotlin code (Enrolment, OwnSignIn, OtherDeviceSigner) with a fake attestation root made for that run.
This script:

1. feeds every registration to app_keys.check_attestation, the very function the sign-in service's enrolled gate
   runs, with the run's fake root as the only trusted root (as test_app_keys.py does with testvectors.py) and the
   settings of the test tier (the debug signing digest), and compares the verdict with the expected one;
2. rebuilds the attestation object and the authenticator data with the server side's own test encoder
   (testvectors.py) from the decoded parts and checks they are equal to the Kotlin bytes, byte for byte;
3. checks every sign-in as the service reads it: rp ID hash, flags (UP and UV, no BE, BS, AT, ED), the signature
   with the enrolled COSE key, the client data, and the counter's route with app_keys.route_of and device_class;
4. when py_webauthn is installed (`--webauthn auto`, the default), also runs authentik's own first-step checks
   (verify_registration_response with the fake root for android-key, verify_authentication_response with the
   stored counter);
5. checks that no JSON file of the repository names the fake root, as test_app_keys.py does.

The fake root exists only in VECTORS.json, in a temporary folder outside the repository that run.sh deletes. The
checker is not copied: it is loaded from the sign-in service's module (integrations/authentik/app-keys/).
Written by the owner's AI agent (Claude). AGPL-3.0-or-later.
"""
import argparse
import base64
import hashlib
import importlib.util
import json
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
DEFAULT_CHECKER = ROOT / "integrations/authentik/app-keys/app_keys.py"
FAKE_ROOT_CN = "Fake Google Hardware Attestation Root"

failures = []


def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)
    return ok


def b64d(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def registrations(v, ak, tv):
    """Returns {name: COSE key bytes} of the accepted registrations."""
    cfg = ak.settings_from({"signing_digests": [v["debug_digest"]], "revocation": "off"})
    roots = [v["root_pem"]]
    now = datetime.now(timezone.utc)
    keys = {}

    def verdict(obj, cd, challenge, origin=v["origin"], rp_id=v["rp_id"]):
        try:
            return "ok", ak.check_attestation(obj, cd, settings=cfg, challenge=challenge, origin=origin, rp_id=rp_id,
                                              roots=roots, revoked=set(), now=now)
        except ak.Refused as refused:
            return refused.code, None

    for a in v["attestations"]:
        obj, cd, challenge = b64d(a["attestation_object"]), b64d(a["client_data"]), b64d(a["challenge"])
        got, facts = verdict(obj, cd, challenge)
        if not check(got == a["expect"], f"registration '{a['name']}': the server's checker says {got} "
                                         f"(expected {a['expect']})"):
            continue
        # The client data: exactly the contract's four fields, compact.
        want = {"type": "webauthn.create", "challenge": a["challenge"], "origin": v["origin"], "crossOrigin": False}
        check(cd == json.dumps(want, separators=(",", ":")).encode(), f"registration '{a['name']}': client data bytes")
        decoded = ak.cbor_whole(obj)
        auth = ak.parse_auth_data(decoded["authData"])
        if tv is not None:
            statement = decoded["attStmt"]
            rebuilt = tv.cbor({"fmt": "android-key", "attStmt": {"alg": -7, "sig": statement["sig"],
                                                                 "x5c": statement["x5c"]},
                               "authData": decoded["authData"]})
            check(rebuilt == obj, f"registration '{a['name']}': attestation object equals the server-side encoder's, "
                                  f"byte for byte ({len(obj)} bytes)")
            from cryptography import x509
            leaf = x509.load_der_x509_certificate(statement["x5c"][0])
            ad = tv.auth_data(auth["credential_id"], leaf.public_key(), rp_id=v["rp_id"])
            check(ad == decoded["authData"], f"registration '{a['name']}': authenticator data equals the server-side "
                                             f"encoder's, byte for byte ({len(ad)} bytes)")
        if got != "ok":
            continue
        check(facts["format"] == "android-key" and facts["aaguid"] == "3afe8bda-553a-4a9d-bf07-f7a98be90bd6"
              and facts["backup_eligible"] is False and facts["credential_id"] == a["credential_id"]
              and facts["signing_digests"] == [v["debug_digest"]] and len(facts["chain"]) == 3,
              f"registration '{a['name']}': recorded facts ({facts['security_level']}, {facts['boot_state']})")
        keys[a["name"]] = auth["cose_bytes"]
        # The same registration replayed into another flow, origin or relying party is refused.
        check(verdict(obj, cd, b"\x01" * 32)[0] == "challenge", f"registration '{a['name']}': another challenge refused")
        check(verdict(obj, cd, challenge, origin="https://evil.example.test")[0] == "origin",
              f"registration '{a['name']}': another origin refused")
        check(verdict(obj, cd, challenge, rp_id="evil.example.test")[0] == "rp-id",
              f"registration '{a['name']}': another relying party refused")
    return keys


def assertions(v, ak, keys):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    enrolled = {a["name"]: a for a in v["attestations"]}
    last = {}
    for s in v["assertions"]:
        ad, cd, sig = b64d(s["auth_data"]), b64d(s["client_data"]), b64d(s["signature"])
        name = s["name"]
        check(len(ad) == 37 and ad[:32] == hashlib.sha256(v["rp_id"].encode()).digest(), f"sign-in {name}: rp ID hash")
        check(ad[32] == 0x05, f"sign-in {name}: flags UP and UV only (0x{ad[32]:02x})")
        count = struct.unpack(">I", ad[33:37])[0]
        data = json.loads(cd)
        check(data == {"type": "webauthn.get", "challenge": s["challenge"], "origin": v["origin"], "crossOrigin": False},
              f"sign-in {name}: client data")
        key = ak.cose_public_key(ak.cbor_whole(keys[s["enrolled_as"]]))
        try:
            key.verify(sig, ad + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
            check(True, f"sign-in {name}: signature with the enrolled key")
        except InvalidSignature:
            check(False, f"sign-in {name}: signature with the enrolled key")
        check(s["credential_id"] == enrolled[s["enrolled_as"]]["credential_id"] and s["user_handle"] == "dXNlci0x",
              f"sign-in {name}: credential ID and user handle of the enrolment")
        check(count > last.get(s["enrolled_as"], 0), f"sign-in {name}: counter {count} grows")
        last[s["enrolled_as"]] = count
        if not hasattr(ak, "route_of"):
            print(f"SKIP sign-in {name}: this checker predates the counter rule (P173), no route_of")
            continue
        route = ak.route_of(count)
        check(route == ("app" if s["route"] == "own" else "qr"), f"sign-in {name}: route_of({count}) = {route}")
        want = {("phone", "own"): "phone", ("phone", "other"): "qr", ("tablet", "own"): "tablet"}[(s["kind"], s["route"])]
        check(ak.device_class([("app", s["kind"], count)]) == want, f"sign-in {name}: device class {want}")


def with_webauthn(v, mode):
    if mode == "off":
        return
    try:
        import webauthn
        from webauthn.helpers.structs import AttestationFormat
    except ImportError:
        if mode == "required":
            check(False, "py_webauthn is installed (authentik's own first-step checks)")
        else:
            print("SKIP authentik's own first-step checks: py_webauthn is not installed (pip install webauthn)")
        return
    print(f"INFO py_webauthn {getattr(webauthn, '__version__', '?')}")
    roots = {AttestationFormat.ANDROID_KEY: [v["root_pem"].encode()]}
    stored = {}
    for a in v["attestations"]:
        if a["expect"] != "ok":
            continue
        credential = {"id": a["credential_id"], "rawId": a["credential_id"], "type": "public-key",
                      "response": {"clientDataJSON": a["client_data"], "attestationObject": a["attestation_object"],
                                   "transports": ["internal"]},
                      "authenticatorAttachment": "platform", "clientExtensionResults": {}}
        try:
            result = webauthn.verify_registration_response(
                credential=credential, expected_challenge=b64d(a["challenge"]), expected_origin=v["origin"],
                expected_rp_id=v["rp_id"], require_user_verification=True, pem_root_certs_bytes_by_fmt=roots)
            check(result.fmt == AttestationFormat.ANDROID_KEY and str(result.aaguid) ==
                  "3afe8bda-553a-4a9d-bf07-f7a98be90bd6" and result.sign_count == 0,
                  f"py_webauthn: registration '{a['name']}' verified as android-key")
            stored[a["name"]] = [result.credential_public_key, 0]
        except Exception as exc:  # the library's own exception types differ between versions
            check(False, f"py_webauthn: registration '{a['name']}': {type(exc).__name__}: {exc}")
    for s in v["assertions"]:
        if s["enrolled_as"] not in stored:
            continue
        key, count = stored[s["enrolled_as"]]
        credential = {"id": s["credential_id"], "rawId": s["credential_id"], "type": "public-key",
                      "response": {"clientDataJSON": s["client_data"], "authenticatorData": s["auth_data"],
                                   "signature": s["signature"], "userHandle": s["user_handle"]},
                      "clientExtensionResults": {}}
        try:
            result = webauthn.verify_authentication_response(
                credential=credential, expected_challenge=b64d(s["challenge"]), expected_rp_id=v["rp_id"],
                expected_origin=v["origin"], credential_public_key=key, credential_current_sign_count=count,
                require_user_verification=True)
            stored[s["enrolled_as"]][1] = result.new_sign_count
            check(True, f"py_webauthn: sign-in {s['name']} verified (counter {count} -> {result.new_sign_count})")
        except Exception as exc:
            check(False, f"py_webauthn: sign-in {s['name']}: {type(exc).__name__}: {exc}")


def no_profile_names_the_root(v):
    body = "".join(line for line in v["root_pem"].splitlines() if "CERTIFICATE" not in line)
    found = []
    for path in ROOT.rglob("*.json"):
        if ".git" in path.parts or "node_modules" in path.parts:
            continue
        text = path.read_text(errors="ignore")
        if FAKE_ROOT_CN in text or body[:64] in text:
            found.append(str(path.relative_to(ROOT)))
    check(not found, "no JSON file of the repository names the fake root" + (f": {found}" if found else ""))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("vectors")
    parser.add_argument("--checker", default=str(DEFAULT_CHECKER))
    parser.add_argument("--testvectors", default="")
    parser.add_argument("--webauthn", choices=("auto", "required", "off"), default="auto")
    args = parser.parse_args(argv)
    checker = Path(args.checker)
    if not checker.is_file():
        print(f"the sign-in service's checker is not at {checker}; pass --checker (it is on the P82 / P173 branches "
              f"until they are merged)")
        return 2
    ak = load(checker, "app_keys_crosscheck")
    tv_path = Path(args.testvectors) if args.testvectors else checker.with_name("testvectors.py")
    tv = load(tv_path, "app_keys_testvectors_crosscheck") if tv_path.is_file() else None
    if tv is None:
        print("SKIP byte-for-byte comparison: testvectors.py not found next to the checker")
    v = json.loads(Path(args.vectors).read_text(encoding="utf-8"))
    print(f"INFO checker {checker}")
    keys = registrations(v, ak, tv)
    assertions(v, ak, keys)
    with_webauthn(v, args.webauthn)
    no_profile_names_the_root(v)
    print(f"{'FAILED' if failures else 'OK'}: {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
