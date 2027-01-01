"""P82: the app-keys rule. Only keys our phone app made (Android key attestation to Google's roots, our package and
signing key, secure hardware, a strong biometric at every use, never backed up) or Apple Passwords for the Apple
group sign in; everything else is refused.

The attestations are made up at run time with a fake root (testvectors.py); the real profiles never name it.
"""
import ast
import copy
import hashlib
import importlib.util
import json
import sys
import textwrap
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "integrations/authentik/app-keys"


def load(name):
    spec = importlib.util.spec_from_file_location("app_keys_" + name, MODULE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ak = load("app_keys")
tv = load("testvectors")

APPLE = "fbfc3007-154e-4ecc-8c0b-6e020557d7bd"
REFUSED = {
    "ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4": "Google Password Manager",
    "d548826e-79b4-db40-a3d8-11116f7e8349": "Bitwarden",
    "adce0002-35bc-c60a-648b-0b25f1f05503": "Chrome on Mac",
    "53414d53-554e-4700-0000-000000000000": "Samsung Pass",
    "cb69481e-8ff7-4039-93ec-0a2729a154a8": "a YubiKey 5",
}
CHALLENGE = b"\x07" * 32
NOW = datetime.now(timezone.utc)


def settings(**changes):
    raw = {"signing_digests": [tv.DEBUG_DIGEST], "revocation": "off"}
    raw.update(changes)
    return ak.settings_from(raw)


class Attestation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chain = tv.Chain()

    def check(self, obj, client_data, *, challenge=CHALLENGE, cfg=None, revoked=(), roots=None, now=None):
        return ak.check_attestation(obj, client_data, settings=cfg or settings(), challenge=challenge,
                                    origin=tv.ORIGIN, rp_id=tv.RP_ID,
                                    roots=roots if roots is not None else [self.chain.root_pem],
                                    revoked=set(revoked), now=now or NOW)

    def refused(self, code, **attest):
        check = attest.pop("check", {})
        obj, client_data, _ = self.chain.attest(attest.pop("challenge", CHALLENGE), **attest)
        with self.assertRaises(ak.Refused) as caught:
            self.check(obj, client_data, **check)
        self.assertEqual(caught.exception.code, code)

    def test_a_genuine_app_key_passes(self):
        obj, client_data, facts = self.chain.attest(CHALLENGE)
        result = self.check(obj, client_data)
        self.assertEqual(result["credential_id"], ak.b64url_encode(facts["credential_id"]))
        self.assertEqual(result["cose_sha256"], hashlib.sha256(facts["public_key_cose"]).hexdigest())
        self.assertEqual(result["security_level"], "TrustedEnvironment")
        self.assertEqual(result["boot_state"], "Verified")
        self.assertFalse(result["backup_eligible"])
        self.assertEqual(result["signing_digests"], [tv.DEBUG_DIGEST])
        self.assertEqual(result["format"], "android-key")
        self.assertEqual(len(result["chain"]), 3)
        self.assertEqual(result["anchor_sha256"],
                         hashlib.sha256(self.chain.root.public_bytes(tv.serialization.Encoding.DER)).hexdigest())

    def test_strongbox_and_the_app_id_in_hardware_pass(self):
        obj, client_data, _ = self.chain.attest(CHALLENGE, kd={"security_level": 2, "app_id_in_hardware": True})
        self.assertEqual(self.check(obj, client_data)["security_level"], "StrongBox")

    def test_other_formats_are_refused(self):
        for fmt in ("packed", "none", "fido-u2f", "tpm", "apple", "android-safetynet"):
            self.refused("format", fmt=fmt)

    def test_a_self_made_chain_is_refused(self):
        other = tv.Chain()  # a "Google root" nobody trusts
        obj, client_data, _ = other.attest(CHALLENGE)
        with self.assertRaises(ak.Refused) as caught:
            self.check(obj, client_data)
        self.assertEqual(caught.exception.code, "untrusted-root")

    def test_a_leaf_alone_or_a_broken_chain_is_refused(self):
        stranger = tv.Chain().intermediate
        for chain in (lambda leaf: [leaf], lambda leaf: [leaf, self.chain.root],
                      lambda leaf: [leaf, stranger, self.chain.root], lambda leaf: [self.chain.intermediate, leaf]):
            self.refused("chain", chain=chain)

    def test_an_issuer_that_is_not_a_ca_is_refused(self):
        key = tv.ec.generate_private_key(tv.ec.SECP256R1())
        not_ca = tv.make_leaf(key, self.chain.root, self.chain.root_key, tv.key_description(b"x" * 32))
        self.refused("chain", chain=lambda leaf: [leaf, not_ca, self.chain.root])

    def test_the_root_may_be_left_out_when_the_top_is_signed_by_it(self):
        obj, client_data, _ = self.chain.attest(CHALLENGE, chain=lambda leaf: [leaf, self.chain.intermediate])
        self.check(obj, client_data)

    def test_an_expired_intermediate_is_refused(self):
        self.refused("chain-expired", check={"now": NOW + timedelta(days=4000)})

    def test_a_revoked_certificate_is_refused(self):
        obj, client_data, _ = self.chain.attest(CHALLENGE)
        serial = format(self.chain.intermediate.serial_number, "x")
        with self.assertRaises(ak.Refused) as caught:
            self.check(obj, client_data, revoked={serial})
        self.assertEqual(caught.exception.code, "revoked")

    def test_no_trusted_roots_refuses(self):
        obj, client_data, _ = self.chain.attest(CHALLENGE)
        with self.assertRaises(ak.Refused) as caught:
            self.check(obj, client_data, roots=[])
        self.assertEqual(caught.exception.code, "no-roots")

    def test_backup_flags_are_refused(self):
        self.refused("backup-eligible", flags={"be": True})
        self.refused("backup-eligible", flags={"be": True, "bs": True})
        self.refused("backup-eligible", flags={"bs": True})

    def test_user_verification_is_required(self):
        self.refused("user-verification", flags={"uv": False})
        self.refused("user-verification", flags={"up": False})

    def test_only_the_apps_aaguid(self):
        for aaguid in list(REFUSED) + [APPLE, "00000000-0000-0000-0000-000000000000"]:
            self.refused("aaguid", aaguid=aaguid)

    def test_package_and_signing_key(self):
        self.refused("wrong-app", kd={"packages": ("com.example.copy",)})
        self.refused("wrong-app", kd={"packages": (tv.PACKAGE, "com.example.shared")})
        self.refused("wrong-signing-key", kd={"digests": ("ab" * 32,)})
        self.refused("wrong-signing-key", kd={"digests": (tv.DEBUG_DIGEST, "ab" * 32)})
        self.refused("wrong-signing-key", kd={"digests": ()})
        # The release key passes only where the profile lists it (production), the debug key only on test.
        release = "cd" * 32
        obj, client_data, _ = self.chain.attest(CHALLENGE, kd={"digests": (release,)})
        self.check(obj, client_data, cfg=settings(signing_digests=[release]))
        with self.assertRaises(ak.Refused):
            self.check(obj, client_data)

    def test_secure_hardware_and_a_generated_key(self):
        self.refused("not-secure-hardware", kd={"security_level": 0})
        obj, client_data, _ = self.chain.attest(CHALLENGE, kd={"security_level": 1})
        with self.assertRaises(ak.Refused) as caught:
            self.check(obj, client_data, cfg=settings(min_security_level="StrongBox"))
        self.assertEqual(caught.exception.code, "not-secure-hardware")
        self.refused("key-imported", kd={"origin": 2})
        self.refused("key-purpose", kd={"purposes": (2, 3)})
        self.refused("attestation-extension", kd={"all_applications": True})

    def test_boot_state_and_bootloader(self):
        self.refused("bootloader-unlocked", kd={"locked": False})
        self.refused("boot-state", kd={"boot_state": 2})
        self.refused("boot-state", kd={"boot_state": 1})
        self.refused("no-root-of-trust", kd={"root_of_trust": False})
        obj, client_data, _ = self.chain.attest(CHALLENGE, kd={"boot_state": 1})
        self.check(obj, client_data, cfg=settings(boot_states=["Verified", "SelfSigned"]))

    def test_a_strong_biometric_at_every_use(self):
        self.refused("biometric-not-required", kd={"auth_type": None})
        self.refused("biometric-not-required", kd={"auth_type": 1})  # device PIN or password only
        self.refused("biometric-not-required", kd={"auth_type": 3})  # PIN fallback allowed
        self.refused("biometric-not-required", kd={"no_auth_required": True})
        self.refused("biometric-not-required", kd={"auth_timeout": 300})

    def test_the_challenge_binds_the_attestation_to_this_flow(self):
        # A genuine attestation made for another sign-up (a replay) is refused.
        self.refused("challenge", challenge=b"\x01" * 32)
        obj, client_data, _ = self.chain.attest(CHALLENGE)
        with self.assertRaises(ak.Refused) as caught:
            self.check(obj, client_data, challenge=b"\x02" * 32)
        self.assertEqual(caught.exception.code, "challenge")
        # The certificate's own challenge must be this client data's hash.
        self.refused("challenge", extension_challenge=b"\x00" * 32)
        with self.assertRaises(ak.Refused):
            self.check(obj, client_data, challenge=None)

    def test_origin_rp_and_type(self):
        self.refused("origin", origin="https://evil.example.test")
        self.refused("rp-id", rp_id="evil.example.test")
        self.refused("client-data", client_type="webauthn.get")

    def test_the_certificate_key_must_be_the_credential_key(self):
        stranger = tv.ec.generate_private_key(tv.ec.SECP256R1())
        self.refused("key-mismatch", leaf_key=stranger)

    def test_the_signature_must_cover_this_registration(self):
        self.refused("signature", signed_data=b"something else")
        stranger = tv.ec.generate_private_key(tv.ec.SECP256R1())
        self.refused("signature", sign_with=stranger)

    def test_malformed_input_is_refused_not_crashed(self):
        obj, client_data, _ = self.chain.attest(CHALLENGE)
        for bad in (b"", b"\xff", obj[:-5], obj + b"\x00", tv.cbor({"fmt": "android-key"}), tv.cbor([1, 2])):
            with self.assertRaises(ak.Refused):
                self.check(bad, client_data)
        for bad in (b"", b"{", b"[]", client_data[:-3]):
            with self.assertRaises(ak.Refused):
                self.check(obj, bad)


class Revocation(unittest.TestCase):
    """Google's revocation list is checked and never fails open (K5)."""

    def run_with(self, store, fetch, now=NOW, **cfg):
        def cache_set(key, value, seconds):
            store[key] = value
        return ak.revocation_serials(settings(revocation="required", **cfg), cache_get=store.get, cache_set=cache_set,
                                     fetch=fetch, now=now)

    def test_fetched_and_kept_twice(self):
        store = {}
        serials, source = self.run_with(store, lambda: {"ABC1": {"status": "REVOKED"}, "d2": {"status": "SUSPENDED"},
                                                        "e3": {"status": "OK"}})
        self.assertEqual(serials, {"abc1", "d2"})
        self.assertTrue(source.startswith("fetched"))
        self.assertIn("fresh", store)
        self.assertIn("last-good", store)
        again, source = self.run_with(store, lambda: self.fail("fetched again while fresh"))
        self.assertEqual(again, {"abc1", "d2"})
        self.assertTrue(source.startswith("cached"))

    def broken(self):
        raise OSError("unreachable")

    def test_google_unreachable_uses_the_last_good_copy_and_says_so(self):
        store = {"last-good": {"serials": ["abc1"], "fetched_at": (NOW - timedelta(hours=3)).isoformat()}}
        serials, source = self.run_with(store, self.broken)
        self.assertEqual(serials, {"abc1"})
        self.assertTrue(source.startswith("stale since"))

    def test_no_usable_copy_refuses(self):
        old = {"last-good": {"serials": [], "fetched_at": (NOW - timedelta(hours=30)).isoformat()}}
        for store in ({}, old, {"last-good": {"serials": [], "fetched_at": "garbage"}}):
            with self.assertRaises(ak.Refused) as caught:
                self.run_with(dict(store), self.broken)
            self.assertEqual(caught.exception.code, "revocation-list-unavailable")

    def test_an_empty_list_counts_as_a_failure(self):
        with self.assertRaises(ak.Refused):
            self.run_with({}, lambda: {})

    def test_off_only_where_set(self):
        self.assertEqual(ak.revocation_serials(settings(), cache_get={}.get, cache_set=None, fetch=None, now=NOW),
                         (set(), "off"))
        self.assertEqual(ak.settings_from({"signing_digests": [tv.DEBUG_DIGEST]})["revocation"], "required")


class SignIn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chain = tv.Chain()
        obj, client_data, cls.facts = cls.chain.attest(CHALLENGE)
        cls.enrolled = ak.check_attestation(obj, client_data, settings=settings(), challenge=CHALLENGE,
                                            origin=tv.ORIGIN, rp_id=tv.RP_ID, roots=[cls.chain.root_pem],
                                            revoked=set(), now=NOW)

    @staticmethod
    def mac(payload):
        return hashlib.sha256(b"test-secret" + payload.encode()).hexdigest()

    def device(self, **changes):
        out = {"pk": 41, "user": 7, "aaguid": tv.APP_AAGUID, "credential_id": self.enrolled["credential_id"],
               "public_key": ak.b64url_encode(self.facts["public_key_cose"]), "leaf_pem": self.facts["leaf_pem"]}
        out.update(changes)
        return out

    def record(self, **changes):
        out = {"user": 7, "device": 41, "credential_id": self.enrolled["credential_id"],
               "cose_sha256": self.enrolled["cose_sha256"], "leaf_sha256": self.enrolled["leaf_sha256"],
               "aaguid": tv.APP_AAGUID, "kind": "phone", "verified_at": NOW.isoformat(), "request": "REQ-1",
               "security_level": "TrustedEnvironment", "boot_state": "Verified",
               "chain_serials": self.enrolled["chain_serials"]}
        out.update(changes)
        out["mac"] = self.mac(ak.record_payload(out))
        return out

    def judge(self, devices, records, apple_member=False, cfg=None, revoked=None):
        return ak.judge_signin(devices, settings=cfg or settings(), apple_member=apple_member, records=records,
                               mac=self.mac, revoked=revoked)

    def refused(self, code, devices, records, **kwargs):
        with self.assertRaises(ak.Refused) as caught:
            self.judge(devices, records, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_an_enrolled_app_key_signs_in(self):
        self.assertEqual(self.judge([self.device()], {"41": self.record()}), ["app"])

    def test_an_app_key_without_its_record_is_refused(self):
        # The AAGUID alone proves nothing: a key made in any other flow, or by another app claiming our AAGUID.
        self.refused("not-enrolled", [self.device()], {})

    def test_a_changed_record_is_refused(self):
        tampered = self.record()
        tampered["user"] = 8
        self.refused("record-tampered", [self.device()], {"41": tampered})
        forged = dict(self.record(), mac="0" * 64)
        self.refused("record-tampered", [self.device()], {"41": forged})

    def test_a_record_of_another_key_is_refused(self):
        self.refused("record-mismatch", [self.device(pk=42)], {"42": self.record()})
        self.refused("record-mismatch", [self.device(user=8)], {"41": self.record()})
        other = self.chain.attest(CHALLENGE)[2]
        self.refused("record-mismatch", [self.device(leaf_pem=other["leaf_pem"])], {"41": self.record()})
        self.refused("record-mismatch", [self.device(public_key=ak.b64url_encode(other["public_key_cose"]))],
                     {"41": self.record()})

    def test_a_signing_key_removed_from_the_settings_stops_its_keys(self):
        self.refused("wrong-signing-key", [self.device()], {"41": self.record()},
                     cfg=settings(signing_digests=["cd" * 32]))

    def test_a_chain_revoked_after_enrolment_stops_the_key(self):
        # A leaked attestation key that Google revokes later stops every key it certified, at the next sign-in.
        serial = self.enrolled["chain_serials"][1]
        self.refused("revoked", [self.device()], {"41": self.record()}, revoked={serial})
        self.assertEqual(self.judge([self.device()], {"41": self.record()}, revoked={"abc"}), ["app"])
        # The list could not be read (revoked=None): the gate decides with its signin_revocation setting.
        self.assertEqual(self.judge([self.device()], {"41": self.record()}, revoked=None), ["app"])

    def test_a_record_without_its_chain_is_refused(self):
        self.refused("record-mismatch", [self.device()], {"41": self.record(chain_serials=[])})

    def test_apple_only_for_the_group(self):
        apple = self.device(aaguid=APPLE, leaf_pem=None)
        self.assertEqual(self.judge([apple], {}, apple_member=True), ["apple"])
        self.refused("apple-not-in-group", [apple], {})

    def test_refused_providers(self):
        for aaguid in REFUSED:
            self.refused("provider-refused", [self.device(aaguid=aaguid)], {"41": self.record()}, apple_member=True)

    def test_no_passkey_is_refused(self):
        # A sign-in with a code (TOTP, static, mail, SMS) or a password only has no passkey in it.
        self.refused("no-passkey", [], {"41": self.record()}, apple_member=True)

    def test_every_passkey_used_must_pass(self):
        google = self.device(pk=50, aaguid="ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4")
        self.refused("provider-refused", [self.device(), google], {"41": self.record()})


class Invitation(unittest.TestCase):
    def invite(self, **changes):
        out = {"flow_slug": "erp-mobile-enrollment", "single_use": True, "expiring": True,
               "expires": NOW + timedelta(hours=2),
               "fixed_data": {"username": "person@example.test", "email": "person@example.test",
                              "erp_signup_request": "SIGNUP-0001"}}
        out.update(changes)
        return out

    def check(self, invite, issuer_ok=True):
        return ak.check_invitation(invite, settings=settings(), flow_slug="erp-mobile-enrollment", now=NOW,
                                   issuer_ok=issuer_ok)

    def refused(self, code, invite, issuer_ok=True):
        with self.assertRaises(ak.Refused) as caught:
            self.check(invite, issuer_ok)
        self.assertEqual(caught.exception.code, code)

    def test_administrators_only_through_an_administrators_invitation(self):
        ak.check_target(target_protected=False, by_administrator=False)
        ak.check_target(target_protected=True, by_administrator=True)
        with self.assertRaises(ak.Refused) as caught:
            ak.check_target(target_protected=True, by_administrator=False)
        self.assertEqual(caught.exception.code, "user-protected")

    def test_the_contract_fields(self):
        self.assertEqual(self.check(self.invite()), ("person@example.test", "person@example.test", "SIGNUP-0001"))

    def test_refusals(self):
        self.refused("invitation-missing", None)
        self.refused("invitation-flow", self.invite(flow_slug=None))
        self.refused("invitation-flow", self.invite(flow_slug="another-enrollment"))
        self.refused("invitation-not-single-use", self.invite(single_use=False))
        self.refused("invitation-not-single-use", self.invite(expiring=False))
        self.refused("invitation-expired", self.invite(expires=NOW - timedelta(seconds=1)))
        self.refused("invitation-too-long", self.invite(expires=NOW + timedelta(hours=25)))
        self.refused("invitation-issuer", self.invite(), issuer_ok=False)
        for data in ({}, {"username": "a", "email": "a@b"}, {"username": " a", "email": "a@b",
                     "erp_signup_request": "R"}, {"username": "a", "email": "a@b", "erp_signup_request": "R",
                                                 "groups": ["admins"]}):
            self.refused("invitation-fields", self.invite(fixed_data=data))


class Settings(unittest.TestCase):
    def test_defaults_and_limits(self):
        cfg = settings()
        self.assertEqual(cfg["app_aaguid"], tv.APP_AAGUID)
        self.assertEqual(cfg["attestation_roots"], "authentik-bundled")
        self.assertEqual(cfg["min_security_level"], "TrustedEnvironment")
        for bad in ({"signing_digests": []}, {"signing_digests": ["12"]}, {"min_security_level": "Software"},
                    {"boot_states": ["Unverified"]}, {"boot_states": []}, {"revocation": "maybe"},
                    {"revocation_cache_minutes": 1}, {"invitation_max_hours": 100}, {"unknown_setting": 1},
                    {"app_aaguid": APPLE}, {"attestation_roots": ["not a certificate"]},
                    {"biometric_every_use": "yes"}, {"exempt_flows": {"slug": ""}}):
            raw = {"signing_digests": [tv.DEBUG_DIGEST]}
            raw.update(bad)
            with self.assertRaises(ValueError, msg=bad):
                ak.settings_from(raw)

    def test_the_debug_digest_in_keytool_form(self):
        cfg = settings(signing_digests=["04:5D:37:92:56:5B:6E:46:84:40:07:C7:67:43:BC:58:CF:3B:B2:F9:6E:7D:37:CF:8F:"
                                        "A3:07:51:AD:E2:E9:ED"])
        self.assertEqual(cfg["signing_digests"], [tv.DEBUG_DIGEST])

    def test_the_example_profile_is_valid_and_uses_only_authentiks_roots(self):
        profile = json.loads((MODULE / "app-keys.example.json").read_text())
        cfg = ak.settings_from(profile["settings"])
        self.assertEqual(cfg["attestation_roots"], "authentik-bundled")
        self.assertEqual(cfg["revocation"], "required")
        self.assertEqual(cfg["app_aaguid"], "3afe8bda-553a-4a9d-bf07-f7a98be90bd6")

    def test_no_profile_in_the_repository_names_a_root_of_its_own(self):
        # The fake root lives only in memory during these tests; a real profile uses authentik's bundled roots.
        for path in ROOT.rglob("*.json"):
            if ".git" in path.parts or "node_modules" in path.parts:
                continue
            text = path.read_text(errors="ignore")
            if '"attestation_roots"' in text:
                self.assertIn('"attestation_roots": "authentik-bundled"', text, path)
            self.assertNotIn("Fake Google Hardware Attestation Root", text, path)


class Rendering(unittest.TestCase):
    def test_every_gate_renders_into_a_policy_that_fails_closed(self):
        source = (MODULE / "app_keys.py").read_text()
        for gate in ak.GATE_NAMES:
            text = ak.render_policy(source, {"signing_digests": [tv.DEBUG_DIGEST]}, gate)
            # authentik indents the policy into a function with the context as arguments, then calls it.
            wrapped = "def handler(request, ak_logger, ak_message, token):\n" + textwrap.indent(text, "    ")
            wrapped += "\nresult = handler(request, ak_logger, ak_message, token)"
            namespace = {"request": object(), "ak_logger": _Logger(), "ak_message": lambda m: None,
                         "token": object()}
            exec(compile(wrapped, "policy", "exec"), namespace)
            # No authentik here: a gate errors and refuses; the claim gives nothing (the ERP refuses).
            self.assertEqual(namespace["result"], {} if gate == "claim" else False, gate)

    def test_every_policy_stays_small_enough_for_authentiks_pipe(self):
        # authentik sends a policy's result, with the whole policy text, through a pipe before reading it: over the
        # pipe's 64 KiB buffer the request hangs for ever (AUTHENTIK-31; found on test, 2 December 2026).
        source = (MODULE / "app_keys.py").read_text()
        for gate in ak.GATE_NAMES:
            text = ak.render_policy(source, {"signing_digests": [tv.DEBUG_DIGEST]}, gate)
            self.assertLess(len(text.encode()), ak.RENDER_LIMIT, gate)
            self.assertNotIn('"""', text, gate)
            self.assertIn(ak.GATE_FUNCTIONS[gate], text, gate)
        self.assertLessEqual(ak.RENDER_LIMIT, 48 * 1024)
        padded = source.replace("def signin_gate(policy_request):",
                                "def signin_gate(policy_request):\n    _ = " + repr("x" * 60000), 1)
        with self.assertRaises(ValueError):
            ak.render_policy(padded, {"signing_digests": [tv.DEBUG_DIGEST]}, "signin")

    def test_render_refuses_bad_settings_and_unknown_gates(self):
        source = (MODULE / "app_keys.py").read_text()
        with self.assertRaises(ValueError):
            ak.render_policy(source, {}, "signin")
        with self.assertRaises(ValueError):
            ak.render_policy(source, {"signing_digests": [tv.DEBUG_DIGEST]}, "recovery")


class Contract(unittest.TestCase):
    """The interface agreed with the ERP side's sign-up (2 December 2026) is written down where both sides read it."""

    def test_the_four_interface_points(self):
        text = (MODULE / "CONTRACT.md").read_text()
        for needle in ("3afe8bda-553a-4a9d-bf07-f7a98be90bd6",
                       "first sign-up `status` call after both approvals",
                       "/api/v3/stages/invitation/invitations/?name=",
                       "https://<ERP host>/erp-mobile-invite#itoken=<token>&flow=erp-mobile-enrollment",
                       "key with our AAGUID",
                       "/api/v3/authenticators/admin/webauthn/<pk>/", "attributes.app_keys",
                       '"username"', '"email"', '"erp_signup_request"', "erp-mobile-enrollment",
                       "APP_KEY_INVITATION_REFUSED", "APP_KEY_REFUSED", "APP_KEY_SIGNIN_REFUSED"):
            self.assertIn(needle, " ".join(text.split()) if " " in needle else text, needle)

    def test_the_flow_and_fields_match_the_code(self):
        self.assertEqual(ak.DEFAULTS["enrollment_flow"], "erp-mobile-enrollment")
        self.assertEqual((ak.PROMPT_ATTESTATION, ak.PROMPT_CLIENT_DATA),
                         ("app_key_attestation_object", "app_key_client_data"))
        invite = {"flow_slug": "erp-mobile-enrollment", "single_use": True, "expiring": True,
                  "expires": NOW + timedelta(hours=1),
                  "fixed_data": {"username": "u", "email": "u@example.test", "erp_signup_request": "R-1"}}
        self.assertEqual(ak.check_invitation(invite, settings=settings(), flow_slug="erp-mobile-enrollment", now=NOW,
                                             issuer_ok=True), ("u", "u@example.test", "R-1"))


class Devices(unittest.TestCase):
    """P173: the device classes, second devices, suspension and the ERP's calls (owner, 2 December 2026, P172)."""

    def test_the_route_is_the_signed_counters_parity(self):
        self.assertEqual([ak.route_of(n) for n in (1, 3, 1001)], ["app"] * 3)
        self.assertEqual([ak.route_of(n) for n in (0, 2, 1000)], ["qr"] * 3)
        for bad in (-1, True, "1", None, 1.0):
            with self.assertRaises(ak.Refused):
                ak.route_of(bad)

    def test_the_four_classes(self):
        self.assertEqual(ak.device_class([("app", "phone", 7)]), "phone")
        self.assertEqual(ak.device_class([("app", "phone", 8)]), "qr")
        self.assertEqual(ak.device_class([("app", "phone", 0)]), "qr")  # an app that never counts is never "phone"
        self.assertEqual(ak.device_class([("app", "tablet", 9)]), "tablet")
        self.assertEqual(ak.device_class([("apple", None, 0)]), "apple")

    def test_without_the_counter_rule_nothing_is_a_phone(self):
        # Until the app's developer confirms the counter rule (counter_route "parity"), an app that simply counts
        # 1, 2, 3 must not get half of its QR sign-ins taken for the phone.
        self.assertEqual(settings()["counter_route"], "off")
        for count in (1, 2, 3):
            self.assertEqual(ak.device_class([("app", "phone", count)], parity=False), "qr")
        with self.assertRaises(ak.Refused) as caught:
            ak.device_class([("app", "tablet", 3)], parity=False)
        self.assertEqual(caught.exception.code, "counter-route-off")
        self.assertEqual(ak.device_class([("apple", None, 0)], parity=False), "apple")
        with self.assertRaises(ValueError):
            settings(counter_route="on")

    def test_a_tablet_key_never_signs_in_a_computer(self):
        for count in (0, 2, 10):
            with self.assertRaises(ak.Refused) as caught:
                ak.device_class([("app", "tablet", count)])
            self.assertEqual(caught.exception.code, "tablet-not-for-qr")

    def test_mixed_or_unknown_records_are_refused(self):
        for used, code in (([("app", "phone", 1), ("app", "phone", 2)], "mixed-devices"),
                           ([("app", "phone", 1), ("apple", None, 0)], "mixed-devices"),
                           ([("app", None, 1)], "record-mismatch"), ([("app", "laptop", 1)], "record-mismatch"),
                           ([], "mixed-devices")):
            with self.assertRaises(ak.Refused) as caught:
                ak.device_class(used)
            self.assertEqual(caught.exception.code, code, used)

    def test_the_claim_comes_only_from_the_login_record(self):
        self.assertEqual(ak.claim_value({"auth_method_args": {"unformat_device": "qr"}}), {"unformat_device": "qr"})
        for context in (None, {}, {"auth_method_args": {}}, {"auth_method_args": {"unformat_device": "laptop"}},
                        {"auth_method_args": "phone"}, {"unformat_device": "phone"}):
            self.assertEqual(ak.claim_value(context), {}, context)
        self.assertEqual(ak.DEVICE_CLASSES, ("phone", "tablet", "qr", "apple"))
        self.assertEqual(ak.SECOND_DEVICES, ("qr", "tablet"))

    def test_no_claim_for_an_unlimited_second_device_or_a_suspended_person(self):
        qr = {"auth_method_args": {"unformat_device": "qr", "unformat_device_pks": [4, "5", "x"]}}
        self.assertEqual(ak.claim_value(qr, limited=False), {})
        self.assertEqual(ak.claim_value(qr, limited=True), {"unformat_device": "qr"})
        self.assertEqual(ak.claim_value(qr, limited=True, suspended=True), {})
        phone = {"auth_method_args": {"unformat_device": "phone"}}
        self.assertEqual(ak.claim_value(phone, limited=False), {"unformat_device": "phone"})
        self.assertEqual(ak.pks_of_login(qr), {4, 5})
        self.assertEqual(ak.pks_of_login(phone), set())

    def test_the_user_handle_must_be_the_persons_user_id(self):
        uid = "a" * 64
        ak.check_user_handle(ak.b64url_encode(uid.encode()), uid)
        # No handle is accepted (owner, 18 December 2026): authentik's own flow page posts userHandle null.
        for value in (None, ""):
            ak.check_user_handle(value, uid)
        for value, code in ((5, "user-handle"), ([], "user-handle"), ("!!!", "user-handle"),
                            (ak.b64url_encode(b"b" * 64), "user-handle"), (ak.b64url_encode(uid.encode()[:-1]),
                                                                           "user-handle")):
            with self.assertRaises(ak.Refused) as caught:
                ak.check_user_handle(value, uid)
            self.assertEqual(caught.exception.code, code, value)

    def test_suspension_fails_closed(self):
        self.assertFalse(ak.is_suspended({}))
        self.assertFalse(ak.is_suspended(None))
        for value in ({"since": "x"}, "yes", 1, ["x"]):
            self.assertTrue(ak.is_suspended({ak.SUSPENSION: value}), value)

    def test_a_second_device_ends_within_four_hours(self):
        self.assertEqual(ak.SECOND_DEVICE_HOURS, 4)
        self.assertEqual(ak.capped_expiry(NOW + timedelta(days=14), NOW), NOW + timedelta(hours=4))
        self.assertEqual(ak.capped_expiry(NOW + timedelta(hours=1), NOW), NOW + timedelta(hours=1))
        self.assertEqual(ak.capped_expiry(None, NOW), NOW + timedelta(hours=4))

    def test_commands(self):
        ok = {"caller_ok": True, "target_internal": True}
        self.assertEqual(ak.check_command({"action": "suspend", "reason": "absent"}, **ok), ("suspend", "absent"))
        self.assertEqual(ak.check_command({"action": "status"}, **ok), ("status", None))
        self.assertEqual(ak.check_command({"action": "status"}, **dict(ok, target_protected=True)), ("status", None))
        self.assertEqual(ak.check_command({"action": "lift_suspension", "reason": "HR decided"}, **ok)[0],
                         "lift_suspension")
        self.assertEqual(ak.check_command({"action": "end_second_device_sessions", "reason": "idle"}, **ok)[0],
                         "end_second_device_sessions")
        # P183, the kill switch and the admin's way back for the tablet.
        self.assertEqual(ak.check_command({"action": "end_other_sessions", "reason": "kill-switch"}, **ok)[0],
                         "end_other_sessions")
        self.assertEqual(ak.check_command({"action": "allow_tablet", "reason": "seen by the admin"}, **ok)[0],
                         "allow_tablet")
        for action in ("end_other_sessions", "allow_tablet"):
            with self.assertRaises(ak.Refused) as caught:
                ak.check_command({"action": action}, **ok)
            self.assertEqual(caught.exception.code, "reason")
            with self.assertRaises(ak.Refused) as caught:
                ak.check_command({"action": action, "reason": "x"}, **dict(ok, target_protected=True))
            self.assertEqual(caught.exception.code, "user-protected")
        for context, kwargs, code in (
                ({"action": "suspend", "reason": "x"}, {"caller_ok": False, "target_internal": True}, "caller"),
                ({"action": "delete_user", "reason": "x"}, ok, "command"), ("suspend", ok, "command"),
                ({"action": "suspend"}, ok, "reason"), ({"action": "suspend", "reason": " x"}, ok, "reason"),
                ({"action": "suspend", "reason": "x" * 281}, ok, "reason"),
                ({"action": "suspend", "reason": "x"}, {"caller_ok": True, "target_internal": False},
                 "user-not-allowed"),
                ({"action": "suspend", "reason": "x"}, dict(ok, target_protected=True), "user-protected"),
                ({"action": "end_second_device_sessions", "reason": "x"}, dict(ok, target_protected=True),
                 "user-protected")):
            with self.assertRaises(ak.Refused) as caught:
                ak.check_command(context, **kwargs)
            self.assertEqual(caught.exception.code, code, context)

    def test_only_the_erps_service_account_may_call(self):
        """Its API token in the header, an active service account in the callers' group, and no administrator."""
        found = settings()
        issuers = found["invitation_issuer_group"]

        def asks(header="Bearer made-up-token", caller=None, **person):
            http = SimpleNamespace(META={} if header is None else {"HTTP_AUTHORIZATION": header})
            return ak._caller_ok(http, caller or _Account(**{"groups": [issuers], **person}), found)
        self.assertTrue(asks())
        self.assertTrue(asks(header="bearer made-up-token"))
        for header in (None, "", "Bearer", "Bearer ", "Bearer    ", "Basic bWFkZTp1cA==", "made-up-token"):
            self.assertFalse(asks(header=header), header)
        for person in ({"is_superuser": True}, {"type": "internal"}, {"type": "external"}, {"is_active": False},
                       {"is_authenticated": False}, {"groups": []}, {"groups": [issuers, "authentik Admins"]},
                       {"groups": [issuers, "rights"], "full": ["rights"]}, {"type": "internal", "is_superuser": True}):
            self.assertFalse(asks(**person), person)

    def test_an_invitation_by_an_administrator(self):
        """With full rights now, or from an approved window of the full-rights account that is off again."""
        says = ak._administrator_invites
        self.assertTrue(says(_Account(is_superuser=True)))
        self.assertTrue(says(_Account(is_superuser=True, username="full-rights", is_active=False)))
        self.assertFalse(says(_Account(is_superuser=True, username="left-us", is_active=False)))
        self.assertFalse(says(_Account(is_superuser=False, username="full-rights")))
        self.assertFalse(says(_Account(groups=["authentik Admins"])), "the group gives no full rights in daily work")
        self.assertFalse(says(None))

    def test_the_account_of_full_rights_has_the_name_its_own_module_gives_it(self):
        text = (ROOT / "integrations/authentik/full-rights/full_rights.py").read_text(encoding="utf-8")
        self.assertIn(f"ACCOUNT = FLOW = OWN_GROUP = '{ak.FULL_RIGHTS}'", text)

    def test_the_login_takes_no_place_and_the_first_application_does(self):
        ended, session = [], _Session()
        http = SimpleNamespace(session=session)
        signals = SimpleNamespace(SESSION_LOGIN_EVENT="login")
        session["login"] = SimpleNamespace(pk="one")
        with mock.patch.dict("sys.modules", {"authentik": SimpleNamespace(), "authentik.events": SimpleNamespace(),
                                             "authentik.events.signals": signals}), mock.patch.object(ak, "_end_sessions", lambda user, classes, keep=None: ended.append((classes, keep)) or 2):
            self.assertEqual(ak._take_slot(http, "p", "phone"), 0)
            self.assertEqual(ak._take_slot(http, "p", "apple"), 0)
            self.assertEqual((ended, list(session)), ([], ["login"]), "the phone ends nobody")
            self.assertEqual(ak._take_slot(http, "p", "qr"), 2)
            self.assertEqual(ak._take_slot(http, "p", "qr"), 0, "once for a sign-in")
            session["login"] = SimpleNamespace(pk="two")
            self.assertEqual(ak._take_slot(http, "p", "qr"), 2, "a new login in the same browser is a new sign-in")
        self.assertEqual(ended, [(ak.SECOND_DEVICES, "this-session")] * 2)
        code = (MODULE / "app_keys.py").read_text(encoding="utf-8")
        login = code[code.index("def _limit_session("):code.index("def _take_slot(")]
        gate = code[code.index("def session_gate("):code.index("def authorize_gate(")]
        self.assertNotIn("_end_sessions(", login + gate, "a login alone ends nobody's session: a computer's lock is one")
        self.assertNotIn("_take_slot(", login + gate)

    def test_the_kill_switch_ends_everything_but_the_phone_and_blocks_the_tablet(self):
        for found in ("qr", "tablet", "apple", None):
            self.assertTrue(ak.other_than("phone", found), found)
        self.assertFalse(ak.other_than("phone", "phone"))
        self.assertFalse(ak.is_tablet_blocked(None))
        self.assertFalse(ak.is_tablet_blocked({}))
        self.assertFalse(ak.is_tablet_blocked({ak.SUSPENSION: {"since": "x"}}))
        for value in ({"since": "2026-12-05"}, True, "yes"):
            self.assertTrue(ak.is_tablet_blocked({ak.TABLET_BLOCK: value}), value)
        source = (MODULE / "app_keys.py").read_text()
        self.assertIn('if device == "tablet" and is_tablet_blocked(person.attributes):', source)
        self.assertIn('_end_sessions(target, None, but="phone")', source)

    def invite(self, flow, data, hours=2):
        return {"flow_slug": flow, "single_use": True, "expiring": True, "expires": NOW + timedelta(hours=hours),
                "fixed_data": data}

    def details(self, flow, data, current=None):
        return ak.invitation_details(self.invite(flow, data), settings=settings(), flow_slug=current or flow, now=NOW,
                                     issuer_ok=True)

    def test_invitation_purposes(self):
        person = {"username": "p@example.test", "email": "p@example.test"}
        enrol = self.details("erp-mobile-enrollment", dict(person, erp_signup_request="S-1"))
        self.assertEqual((enrol["kind"], enrol["purpose"], enrol["request"]), ("phone", "enrol", "S-1"))
        rekey = self.details("erp-mobile-enrollment", dict(person, erp_signup_request="K-1", rekey=True))
        self.assertEqual((rekey["kind"], rekey["purpose"], rekey["request"]), ("phone", "rekey", "K-1"))
        tablet = self.details("erp-tablet-enrollment", dict(person, erp_tablet_request="T-1", tablet_reason="CEO"))
        self.assertEqual((tablet["kind"], tablet["purpose"], tablet["reason"]), ("tablet", "tablet", "CEO"))
        for flow, data, current, code in (
                ("erp-mobile-enrollment", dict(person, erp_tablet_request="T", tablet_reason="r"), None,
                 "invitation-fields"),
                ("erp-tablet-enrollment", dict(person, erp_signup_request="S"), None, "invitation-fields"),
                ("erp-tablet-enrollment", dict(person, erp_tablet_request="T"), None, "invitation-fields"),
                ("erp-mobile-enrollment", dict(person, erp_signup_request="S", rekey="true"), None,
                 "invitation-fields"),
                ("erp-mobile-enrollment", dict(person, erp_signup_request="S", rekey=False), None,
                 "invitation-fields"),
                ("erp-mobile-enrollment", dict(person, erp_rekey_request="K"), None, "invitation-fields"),
                ("erp-mobile-enrollment", dict(person, erp_signup_request="S"), "erp-tablet-enrollment",
                 "invitation-flow"),
                ("erp-tablet-enrollment", dict(person, erp_tablet_request="T", tablet_reason="r"),
                 "erp-mobile-enrollment", "invitation-flow"),
                ("erp-tablet-enrollment", dict(person, erp_tablet_request="T", tablet_reason="r" * 281), None,
                 "invitation-fields"),
                ("other", dict(person, erp_signup_request="S"), None, "invitation-flow")):
            with self.assertRaises(ak.Refused) as caught:
                self.details(flow, data, current)
            self.assertEqual(caught.exception.code, code, (flow, data, current))

    def test_tablet_settings(self):
        self.assertEqual(settings()["tablet_flow"], "erp-tablet-enrollment")
        self.assertEqual(settings()["tablet_issuer_group"], "Tablet Key Invitation Issuers")
        for bad in ({"tablet_flow": "erp-mobile-enrollment"}, {"tablet_flow": ""}, {"tablet_issuer_group": None}):
            with self.assertRaises(ValueError, msg=bad):
                settings(**bad)
        self.assertEqual(settings(tablet_issuer_group="")["tablet_issuer_group"], "")

    def test_the_record_signature_is_unchanged(self):
        # Records written by P82 stay valid: the signed fields are the same; the new ones are outside the signature.
        self.assertEqual(ak.RECORD_FIELDS, ("user", "device", "credential_id", "cose_sha256", "leaf_sha256", "aaguid",
                                            "kind", "verified_at", "request", "security_level", "boot_state",
                                            "chain_serials"))

    def test_the_contract_names_the_erp_interface(self):
        text = " ".join((MODULE / "CONTRACT.md").read_text().split())
        for needle in ("unformat_device", "APP_KEY_SUSPENDED", "APP_KEY_SESSION_REFUSED",
                       "/api/v3/core/applications/app-keys-commands/check_access/", "person=", "action=suspend",
                       "lift_suspension", "end_second_device_sessions", "end_other_sessions", "allow_tablet",
                       "app_keys_tablet_blocked", "tablet-blocked", "public_key_spki", '"rekey": true',
                       "erp_tablet_request", "tablet_reason", "erp-tablet-enrollment", "odd", "even",
                       "APP_KEYS_OK", "APP_KEYS_REFUSED", '"passing": true', "If the connection is lost during enrolment",
                       "The invitation is spent when step 1 opens it", "implicit consent",
                       "userHandle`, when sent, must be the `user.id` received at", "No handle is accepted"):
            self.assertIn(needle, text, needle)


class Tool(unittest.TestCase):
    """configure_app_keys.py runs inside authentik (test_apply.py there); here what it names of the other tools."""
    TEXT = (MODULE / "configure_app_keys.py").read_text(encoding="utf-8")

    def own_rules(self):
        tree = ast.parse(self.TEXT)
        return next(ast.literal_eval(n.value) for n in tree.body
                    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "OWN_RULES")

    def test_no_apply_deletes_an_app_password_or_a_token(self):
        code = self.TEXT[self.TEXT.index("def close_static_credentials("):self.TEXT.index("def restrict_stages(")]
        self.assertNotIn("people_tokens", code)
        self.assertNotIn("admin_tokens", code)
        self.assertNotIn("token.delete()", self.TEXT)

    def test_the_outside_readers_flows_and_guards_have_the_names_of_their_own_tool(self):
        space = {}
        text = (ROOT / "integrations/authentik/outside-reader/outside_reader.py").read_text(encoding="utf-8")
        exec(compile(text, "outside_reader.py", "exec"), space)
        names = space["names"]({"name": "outside-reader"})
        rules = self.own_rules()
        self.assertEqual(rules[names["signin"]][1], names["key"])
        self.assertEqual(rules[names["enroll"]][1], names["made"])
        for slug in (names["signin"], names["enroll"]):
            self.assertEqual(rules[slug][2], (), "none of our gates stands there")

    def test_the_readers_step_on_the_sign_in_page_has_the_names_of_their_own_tool(self):
        space = {}
        text = (ROOT / "integrations/authentik/outside-reader/outside_reader.py").read_text(encoding="utf-8")
        exec(compile(text, "outside_reader.py", "exec"), space)
        names = space["names"]({"name": "outside-reader"})
        steps = next(ast.literal_eval(n.value) for n in ast.parse(self.TEXT).body
                     if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "OWN_STEPS")
        self.assertEqual(steps, {names["use_phone"]: names["answer"]})

    def test_the_lock_never_gets_the_session_gate(self):
        rules = self.own_rules()
        self.assertEqual(rules["computer-unlock"][2], ("suspended",))
        self.assertEqual(rules["computer-signin"][2], ("suspended", "session"))


class _Groups:
    def __init__(self, names, full):
        self.names, self.full = names, full

    def filter(self, name=None, name__in=None, is_superuser=None):
        found = [n for n in self.names if (name is None or n == name) and (name__in is None or n in name__in)
                 and (is_superuser is None or n in self.full)]
        return SimpleNamespace(exists=lambda: bool(found))


class _Account:
    def __init__(self, username="erp", type="service_account", is_active=True, is_authenticated=True,
                 is_superuser=False, groups=(), full=()):
        self.username, self.type, self.is_active = username, type, is_active
        self.is_authenticated, self.is_superuser, self.found = is_authenticated, is_superuser, _Groups(groups, full)

    def all_groups(self):
        return self.found


class _Session(dict):
    session_key = "this-session"

    def save(self):
        pass


class _Logger:
    def warning(self, *args, **kwargs):
        pass


if __name__ == "__main__":
    unittest.main()
