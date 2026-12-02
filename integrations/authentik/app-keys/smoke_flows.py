#!/usr/bin/env python3
"""End-to-end checks of the app-keys rule against a live sign-in service, through its flow API (P82).

They play a client that tries to get round the rule, and pass when the service refuses:

  invite   create an invitation for the app's enrollment flow through the API, as the ERP's sign-up service does
           (an issuing account's API token in --token-file); writes the invitation to --itoken-file, root-only
           python3 smoke_flows.py invite --base ... --token-file token --itoken-file invitation.txt --username ...
  enroll   consume an invitation for the app's enrollment flow and register a key that authentik itself accepts (a
           "packed" attestation carrying a copy of an Android certificate, from a made-up chain), then hand it to
           the attestation step: the enrolled gate must refuse it and delete the key.
           python3 smoke_flows.py enroll --base https://sign-in.example.com --itoken-file invitation.txt
  key      make a software key for the sign-in check; prints its credential id and public key (COSE, base64url)
           for smoke_device.py, and writes the private key to --key-file (root-only, delete it afterwards)
  signin   sign in to an authentication flow with that key: the sign-in gate (or the passkey step) must refuse.
           python3 smoke_flows.py signin --base ... --flow <slug> --username <name> --key-file key.pem
  command  the ERP's calls (P173, CONTRACT.md section 8) through the policy test API, as the issuing account: status,
           suspend, status again, lift_suspension, end_second_device_sessions, and an unknown action refused
           python3 smoke_flows.py command --base ... --token-file token --username <name>

Needs `requests` and `cryptography`; testvectors.py next to this file. Prints results only, never the invitation.
"""
import argparse
import base64
import hashlib
import importlib.util
import json
import os
import struct
import sys
from pathlib import Path
from urllib.parse import urlencode, urlparse

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("app_keys_testvectors", HERE / "testvectors.py")
tv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tv)


def b64d(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class Flow:
    def __init__(self, base, slug, query=""):
        self.session = requests.Session()
        self.session.headers["Accept"] = "application/json"
        self.url = f"{base.rstrip('/')}/api/v3/flows/executor/{slug}/"
        self.params = {"query": query} if query else {}

    def get(self):
        return self._answer(self.session.get(self.url, params=self.params, timeout=30))

    def post(self, body):
        csrf = self.session.cookies.get("authentik_csrf")
        headers = {"X-authentik-CSRF": csrf} if csrf else {}
        return self._answer(self.session.post(self.url, params=self.params, json=body, headers=headers, timeout=30))

    @staticmethod
    def _answer(response):
        if response.status_code >= 400 and "json" not in response.headers.get("content-type", ""):
            raise SystemExit(f"HTTP {response.status_code} from the flow API")
        return response.json()


def summary(challenge):
    errors = challenge.get("response_errors") or {}
    flat = [e.get("string", str(e)) for v in errors.values() for e in (v if isinstance(v, list) else [v])]
    return challenge.get("component"), challenge.get("error_message") or "; ".join(flat)


def result(name, ok, detail):
    print("SMOKE", "PASS" if ok else "FAIL", name, "|", detail)
    return ok


def enroll(args):
    token = Path(args.itoken_file).read_text().strip()
    host = urlparse(args.base).hostname
    origin = f"https://{host}"
    flow = Flow(args.base, args.flow, urlencode({"itoken": token}))
    first = flow.get()
    passed = result("the invitation opens the key step", first.get("component") == "ak-stage-authenticator-webauthn",
                    summary(first)[0])
    if not passed:
        return False
    options = first["registration"]
    challenge = b64d(options["challenge"])
    chain = tv.Chain()  # a made-up root: authentik's own check of "packed" accepts it, ours must not
    obj, client_data, facts = chain.attest(challenge, fmt="packed", origin=origin, rp_id=host)
    credential = {"id": tv.b64url(facts["credential_id"]), "rawId": tv.b64url(facts["credential_id"]),
                  "type": "public-key", "response": {"clientDataJSON": tv.b64url(client_data),
                                                      "attestationObject": tv.b64url(obj)}}
    second = flow.post({"component": "ak-stage-authenticator-webauthn", "response": credential})
    component, detail = summary(second)
    if component == "ak-stage-authenticator-webauthn":
        return result("authentik refused the key at its own step", True, detail)
    result("authentik stored the self-made key (expected: its own check accepts packed)",
           component == "ak-stage-prompt", component)
    third = flow.post({"component": "ak-stage-prompt", "app_key_attestation_object": tv.b64url(obj),
                       "app_key_client_data": tv.b64url(client_data)})
    component, detail = summary(third)
    return result("the enrolled gate refuses it", component == "ak-stage-access-denied"
                  and "APP_KEY_REFUSED" in detail, f"{component}: {detail}")


def invite(args):
    from datetime import datetime, timedelta, timezone
    api = args.base.rstrip("/") + "/api/v3"
    headers = {"Authorization": "Bearer " + Path(args.token_file).read_text().strip(), "Accept": "application/json"}
    flow = requests.get(f"{api}/flows/instances/{args.flow}/", headers=headers, timeout=30)
    if not result("the issuer can read the enrollment flow", flow.status_code == 200, f"HTTP {flow.status_code}"):
        return False
    body = {"name": "app-keys-smoke-" + os.urandom(4).hex(), "flow": flow.json()["pk"], "single_use": True,
            "expires": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            "fixed_data": {"username": args.username, "email": args.email or args.username,
                           "erp_signup_request": "SMOKE-TEST"}}
    made = requests.post(f"{api}/stages/invitation/invitations/", headers=headers, json=body, timeout=30)
    if not result("the issuer can create an invitation", made.status_code == 201, f"HTTP {made.status_code}"):
        return False
    path = Path(args.itoken_file)
    path.write_text(made.json()["pk"])
    os.chmod(path, 0o600)
    listed = requests.get(f"{api}/stages/invitation/invitations/", params={"name": body["name"]}, headers=headers,
                          timeout=30)
    found = listed.json().get("results", []) if listed.status_code == 200 else []
    return result("the issuer finds it again by its name", len(found) == 1 and found[0]["pk"] == made.json()["pk"],
                  f"HTTP {listed.status_code}, {len(found)} found")


def devices(args):
    """What the ERP's sign-up service reads to see whether a person's app key is enrolled."""
    api = args.base.rstrip("/") + "/api/v3"
    headers = {"Authorization": "Bearer " + Path(args.token_file).read_text().strip(), "Accept": "application/json"}
    users = requests.get(f"{api}/core/users/", params={"username": args.username}, headers=headers, timeout=30)
    people = users.json().get("results", []) if users.status_code == 200 else []
    if not result("the issuer reads the person", len(people) == 1, f"HTTP {users.status_code}"):
        return False
    person = people[0]
    keys = requests.get(f"{api}/authenticators/admin/all/", params={"user": person["pk"]}, headers=headers, timeout=30)
    webauthn = [d for d in keys.json() if str(d.get("type")).lower()
                == "authentik_stages_authenticator_webauthn.webauthndevice"] if keys.status_code == 200 else []
    detail = []
    for device in webauthn:
        one = requests.get(f"{api}/authenticators/admin/webauthn/{device['pk']}/", headers=headers, timeout=30)
        detail.append((device["pk"], one.json().get("aaguid") if one.status_code == 200 else f"HTTP {one.status_code}"))
    recorded = sorted((person.get("attributes") or {}).get("app_keys", {}))
    enrolled = [pk for pk, aaguid in detail if aaguid == tv.APP_AAGUID and str(pk) in recorded]
    result("the issuer lists the person's passkeys with their AAGUID", keys.status_code == 200 and detail
           and all(isinstance(a, str) and len(a) == 36 for _, a in detail), f"{detail}")
    return result("no enrolled app key after the refused attempts", enrolled == [] and args.expect_enrolled == 0,
                  f"recorded {recorded}, enrolled {enrolled}")


def make_key(args):
    key = ec.generate_private_key(ec.SECP256R1())
    path = Path(args.key_file)
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    os.chmod(path, 0o600)
    credential_id = hashlib.sha256(os.urandom(32)).digest()
    print("KEY credential_id", tv.b64url(credential_id))
    print("KEY public_key", tv.b64url(tv.cose_key(key.public_key())))
    return True


def signin(args):
    key = serialization.load_pem_private_key(Path(args.key_file).read_bytes(), None)
    host = urlparse(args.base).hostname
    flow = Flow(args.base, args.flow)
    first = flow.get()
    if first.get("component") != "ak-stage-identification":
        return result("the sign-in flow opens", False, summary(first)[0])
    second = flow.post({"component": "ak-stage-identification", "uid_field": args.username})
    if second.get("component") == "ak-stage-access-denied":
        # The passkey step offers no key at all: authentik's own device-type list already left this one out.
        return result("the sign-in is refused before the passkey step", True, "%s: %s" % summary(second))
    if second.get("component") != "ak-stage-authenticator-validate":
        return result("the passkey step is asked for", False, summary(second))
    webauthn = [c for c in second.get("device_challenges", []) if c.get("device_class") == "webauthn"]
    if not webauthn:
        return result("the passkey step offers a passkey", False, "no webauthn challenge")
    options = webauthn[0]["challenge"]
    allowed = [c["id"] for c in options.get("allowCredentials", [])]
    credential_id = args.credential_id or (allowed[0] if allowed else "")
    client_data = json.dumps({"type": "webauthn.get", "challenge": options["challenge"],
                              "origin": f"https://{host}", "crossOrigin": False}).encode()
    auth_data = hashlib.sha256(host.encode()).digest() + bytes([0x05]) + struct.pack(">I", 1)
    signature = key.sign(auth_data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256()))
    third = flow.post({"component": "ak-stage-authenticator-validate", "webauthn": {
        "id": credential_id, "rawId": credential_id, "type": "public-key",
        "response": {"clientDataJSON": tv.b64url(client_data), "authenticatorData": tv.b64url(auth_data),
                     "signature": tv.b64url(signature), "userHandle": None}}})
    component, detail = summary(third)
    refused = (component == "ak-stage-access-denied" and "APP_KEY_SIGNIN_REFUSED" in detail) or (
        component == "ak-stage-authenticator-validate" and "Invalid device type" in detail)
    return result("the sign-in is refused", refused, f"{component}: {detail}")


def command(args):
    base = args.base.rstrip("/")
    api = requests.Session()
    api.headers.update({"Authorization": "Bearer " + Path(args.token_file).read_text().strip(),
                        "Accept": "application/json"})
    found = api.get(f"{base}/api/v3/policies/all/", params={"search": "app-keys-command"}, timeout=30)
    policies = [p for p in found.json().get("results", []) if p.get("name") == "app-keys-command"]         if found.status_code == 200 else []
    if not result("the issuer finds the command policy by name", len(policies) == 1, f"HTTP {found.status_code}"):
        return False
    people = api.get(f"{base}/api/v3/core/users/", params={"username": args.username}, timeout=30).json()["results"]
    person = people[0]["pk"]
    url = f"{base}/api/v3/policies/all/{policies[0]['pk']}/test/"

    def call(**context):
        answer = api.post(url, json={"user": person, "context": context}, timeout=30)
        body = answer.json() if answer.status_code == 200 else {}
        return answer.status_code, body.get("passing"), (body.get("messages") or [""])[0]

    ok = True
    for name, context, want in (
            ("status of a person", {"action": "status"}, (True, '"suspended": false')),
            ("suspend with a reason", {"action": "suspend", "reason": "smoke test"}, (True, '"action": "suspend"')),
            ("status shows the suspension", {"action": "status"}, (True, '"suspended": true')),
            ("lift the suspension", {"action": "lift_suspension", "reason": "smoke test"},
             (True, '"was_suspended": true')),
            ("end second-device sessions", {"action": "end_second_device_sessions", "reason": "smoke test"},
             (True, '"sessions_ended": 0')),
            ("an unknown action is refused", {"action": "delete_user", "reason": "x"},
             (False, "APP_KEYS_REFUSED command")),
            ("a suspension without a reason is refused", {"action": "suspend"}, (False, "APP_KEYS_REFUSED reason"))):
        status, passing, message = call(**context)
        ok = result("command: " + name, status == 200 and passing is want[0] and want[1] in message,
                    f"HTTP {status}, passing {passing}, {message[:120]}") and ok
    return ok


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("enroll")
    one.add_argument("--base", required=True)
    one.add_argument("--flow", default="erp-mobile-enrollment")
    one.add_argument("--itoken-file", required=True)
    zero = sub.add_parser("invite")
    zero.add_argument("--base", required=True)
    zero.add_argument("--flow", default="erp-mobile-enrollment")
    zero.add_argument("--token-file", required=True)
    zero.add_argument("--itoken-file", required=True)
    zero.add_argument("--username", required=True)
    zero.add_argument("--email", default="")
    four = sub.add_parser("devices")
    four.add_argument("--base", required=True)
    four.add_argument("--token-file", required=True)
    four.add_argument("--username", required=True)
    four.add_argument("--expect-enrolled", type=int, default=0)
    two = sub.add_parser("key")
    two.add_argument("--key-file", required=True)
    three = sub.add_parser("signin")
    three.add_argument("--base", required=True)
    three.add_argument("--flow", required=True)
    three.add_argument("--username", required=True)
    three.add_argument("--key-file", required=True)
    three.add_argument("--credential-id", default="")
    five = sub.add_parser("command")
    five.add_argument("--base", required=True)
    five.add_argument("--token-file", required=True)
    five.add_argument("--username", required=True)
    args = parser.parse_args(argv)
    ok = {"invite": invite, "enroll": enroll, "key": make_key, "signin": signin, "devices": devices,
          "command": command}[args.command](args)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
