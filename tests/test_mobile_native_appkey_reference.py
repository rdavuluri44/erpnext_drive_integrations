"""P82: the Kotlin reference for ERP Mobile's own passkey (mobile-native/reference/appkey).

The reference is proved by its own JVM tests and by its cross-check with the sign-in service's checker
(crosscheck/run.sh, which needs a Kotlin compiler). These checks need only Python: the reference keeps to the
contract's fixed values, stays out of the app's build, and holds no root, key or host of its own.
"""
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "mobile-native/reference/appkey"
CORE = REF / "core/src/main/kotlin/com/example/erp/appkey"
CHECKER = ROOT / "integrations/authentik/app-keys/app_keys.py"
CONTRACT = ROOT / "integrations/authentik/app-keys/CONTRACT.md"

AAGUID = "3afe8bda-553a-4a9d-bf07-f7a98be90bd6"


def kotlin(name):
    return (CORE / name).read_text(encoding="utf-8")


def all_files():
    return [p for p in REF.rglob("*") if p.is_file()]


class AppKeyReference(unittest.TestCase):
    def test_it_is_a_reference_not_wired_into_the_app(self):
        readme = (REF / "README.md").read_text(encoding="utf-8")
        self.assertIn("reference implementation, not part of the app", readme)
        settings = (ROOT / "mobile-native/settings.gradle.kts").read_text(encoding="utf-8")
        self.assertNotIn("reference", settings)
        for part in ("app", "core"):
            for path in (ROOT / "mobile-native" / part).rglob("*.kt"):
                self.assertNotIn("com.example.erp.appkey", path.read_text(encoding="utf-8"), path)
                self.assertNotIn("com.example.erp.app.appkey", path.read_text(encoding="utf-8"), path)

    def test_the_contract_values_it_writes(self):
        webauthn = kotlin("WebAuthn.kt")
        self.assertIn(f'const val APP_AAGUID = "{AAGUID}"', webauthn)
        self.assertIn("const val COSE_ES256 = -7", webauthn)
        self.assertIn('"fmt" to "android-key"', webauthn)
        self.assertIn('"transports" to listOf("internal")', webauthn)
        self.assertIn('"authenticatorAttachment" to "platform"', webauthn)
        self.assertIn('"app_key_attestation_object"', webauthn)
        self.assertIn('"app_key_client_data"', webauthn)
        self.assertIn("(UP or UV or AT)", webauthn)  # registration flags; never BE or BS
        self.assertIn("(UP or UV)", webauthn)  # assertion flags
        enrolment = kotlin("Enrolment.kt")
        self.assertIn('PHONE("erp-mobile-enrollment", KeyKind.PHONE)', enrolment)
        self.assertIn('TABLET("erp-tablet-enrollment", KeyKind.TABLET)', enrolment)
        self.assertIn('"itoken=" + invitation.token', enrolment)
        counter = kotlin("Counter.kt")
        self.assertIn("if (count % 2 == 1L) Route.OWN_SIGN_IN else Route.OTHER_DEVICE", counter)
        self.assertIn("TabletNotForOtherDevices", counter)
        self.assertIn('const val PATH = "/erp-mobile-invite"', kotlin("InviteLink.kt"))
        self.assertIn("phone_app.mobile_signup.$name", kotlin("Signup.kt"))

    def test_the_android_key_is_made_as_the_contract_says(self):
        android = (REF / "android/src/main/kotlin/com/example/erp/app/appkey/AndroidAuthenticator.kt").read_text(encoding="utf-8")
        for line in ("KeyProperties.PURPOSE_SIGN)", 'ECGenParameterSpec("secp256r1")', "setDigests(KeyProperties.DIGEST_SHA256)",
                     "setUserAuthenticationRequired(true)", "setInvalidatedByBiometricEnrollment(true)",
                     "setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)",
                     "setUserAuthenticationValidityDurationSeconds(-1)", "setAttestationChallenge(challenge)",
                     "setIsStrongBoxBacked(true)", "StrongBoxUnavailableException", "setAllowedAuthenticators(BIOMETRIC_STRONG)",
                     "BiometricPrompt.CryptoObject(signature)"):
            self.assertIn(line, android)
        self.assertNotIn("DEVICE_CREDENTIAL", android)
        self.assertNotIn("setUserAuthenticationValidityDurationSeconds(0", android)

    def test_the_values_agree_with_the_sign_in_services_checker(self):
        if not CHECKER.is_file():
            self.skipTest("the sign-in service's app-keys module is not on this branch yet (P82, P173)")
        spec = importlib.util.spec_from_file_location("app_keys_for_reference", CHECKER)
        ak = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ak)
        self.assertEqual(ak.DEFAULTS["app_aaguid"], AAGUID)
        self.assertEqual(ak.DEFAULTS["enrollment_flow"], "erp-mobile-enrollment")
        self.assertEqual(ak.DEFAULTS.get("tablet_flow", "erp-tablet-enrollment"), "erp-tablet-enrollment")
        self.assertEqual((ak.PROMPT_ATTESTATION, ak.PROMPT_CLIENT_DATA), ("app_key_attestation_object", "app_key_client_data"))
        self.assertIn(f'const val PACKAGE = "{ak.DEFAULTS["app_package"]}"',
                      (REF / "core/src/test/kotlin/com/example/erp/appkey/TestSupport.kt").read_text(encoding="utf-8"))

    def test_the_refusal_codes_are_the_contracts(self):
        codes = set(re.findall(r"^    (APP_KEY_[A-Z_]+)\(", kotlin("Flow.kt"), re.M))
        self.assertEqual(codes, {"APP_KEY_INVITATION_REFUSED", "APP_KEY_REFUSED", "APP_KEY_SIGNIN_REFUSED",
                                 "APP_KEY_PROVIDER_REFUSED", "APP_KEY_SUSPENDED", "APP_KEY_SESSION_REFUSED"})
        if CONTRACT.is_file():
            table = CONTRACT.read_text(encoding="utf-8").split("## 4.")[1].split("## 5.")[0]
            self.assertEqual(codes, set(re.findall(r"\| `(APP_KEY_[A-Z_]+)` \|", table)))

    def test_no_root_key_vector_or_host_of_its_own(self):
        for path in all_files():
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertNotRegex(text, r"-----BEGIN [A-Z ]*PRIVATE KEY-----", path)
            self.assertNotRegex(text, r"-----BEGIN CERTIFICATE-----\n[A-Za-z0-9+/]", path)  # only made at run time
            for host in re.findall(r"https://([A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,})", text):
                self.assertTrue(host.endswith(".example.test") or host in {"github.com", "android.googleapis.com"},
                                f"{path}: {host}")
        self.assertEqual([p for p in all_files() if p.suffix == ".json"], [], "vectors are written to a temporary folder only")

    def test_the_cross_check_is_there_and_loads_the_checker_in_place(self):
        script = (REF / "crosscheck/cross_check.py").read_text(encoding="utf-8")
        self.assertIn("check_attestation", script)
        self.assertIn('integrations/authentik/app-keys/app_keys.py', script)
        self.assertIn("pem_root_certs_bytes_by_fmt", script)
        run = (REF / "crosscheck/run.sh").read_text(encoding="utf-8")
        self.assertIn("trap 'rm -rf", run)
        self.assertIn("mktemp -d", run)


if __name__ == "__main__":
    unittest.main()
