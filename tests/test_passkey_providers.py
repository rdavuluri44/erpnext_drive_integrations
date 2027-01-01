"""Approved passkey providers are one setting (P79, P82); every copy must match it."""
import importlib.util
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTING = ROOT / "integrations/authentik/passkey-providers.json"
APP = "3afe8bda-553a-4a9d-bf07-f7a98be90bd6"  # ERP Mobile (P82)
APPLE = {
    "fbfc3007-154e-4ecc-8c0b-6e020557d7bd",  # Apple Passwords
    "dd4ec289-e01d-41c9-bb89-70fa845d4bf2",  # Apple Passwords (managed)
}
APPROVED = APPLE | {APP}
# Owner, 2 December 2026: refused everywhere.
REFUSED = {
    "d548826e-79b4-db40-a3d8-11116f7e8349",  # Bitwarden / Vaultwarden
    "ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4",  # Google Password Manager
    "adce0002-35bc-c60a-648b-0b25f1f05503",  # Chrome on Mac
    "53414d53-554e-4700-0000-000000000000",  # Samsung Pass
}
UNKNOWN_DEVICES = "00000000-0000-0000-0000-000000000000"
COPIES = ["integrations/authentik/invite-recovery/native_recovery.py",
          "integrations/authentik/invite-recovery/provider_policy.py",
          "integrations/authentik/invite-recovery/install_native.py", "integrations/authentik/configuration.json"]


class PasskeyProviders(unittest.TestCase):
    def test_owner_approved_list(self):
        data = json.loads(SETTING.read_text())
        providers = data["providers"]
        self.assertEqual({p["aaguid"] for p in providers}, APPROVED)
        self.assertTrue(all(p["name"].strip() for p in providers))
        self.assertEqual({p["aaguid"] for p in providers if p["kind"] == "app"}, {APP})
        self.assertEqual({p["aaguid"] for p in providers if p["kind"] == "apple-group"}, APPLE)
        self.assertEqual({p["aaguid"] for p in data["refused"]}, REFUSED)

    def test_refused_providers_are_in_no_copy(self):
        for name in COPIES:
            text = (ROOT / name).read_text()
            for aaguid in REFUSED:
                self.assertNotIn(aaguid, text, name)

    def test_passkey_steps_in_the_copies_admit_apple_only(self):
        # Our app is not in authentik's device-type list. Only the app-keys rule adds "Unknown devices", together with
        # its gates (P82), so no copy here can open a passkey step to unknown keys on an instance without them.
        graph = json.loads((ROOT / "integrations/authentik/configuration.json").read_text())
        lists = [e["attrs"]["webauthn_allowed_device_types"] for e in graph["entries"]
                 if "webauthn_allowed_device_types" in e.get("attrs", {})]
        self.assertTrue(lists)
        for found in lists:
            self.assertEqual(set(found), APPLE)
        install = (ROOT / "integrations/authentik/invite-recovery/install_native.py").read_text()
        self.assertNotIn(UNKNOWN_DEVICES, install)

    def test_the_app_keys_rule_uses_the_same_providers(self):
        spec = importlib.util.spec_from_file_location("app_keys", ROOT / "integrations/authentik/app-keys/app_keys.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.DEFAULTS["app_aaguid"], APP)
        self.assertEqual(set(module.DEFAULTS["apple_aaguids"]), APPLE)

    def test_a_laptops_own_key_is_only_for_outside_readers(self):
        """P414. The marks are from the published list named in the file."""
        hello = {"08987058-cadc-4b81-b6e1-30de50dcbe96", "9ddd1817-af5a-4672-a2b9-3e3dd95000a9", "6028b017-b1d4-4c02-b4b3-afcdafc96bb2"}
        outside = {p["aaguid"] for p in json.loads(SETTING.read_text())["outside_readers"]}
        self.assertEqual(outside, hello | {"fbfc3007-154e-4ecc-8c0b-6e020557d7bd", "dd4ec289-e01d-41c9-bb89-70fa845d4bf2", "adce0002-35bc-c60a-648b-0b25f1f05503"})
        found = {p.relative_to(ROOT).as_posix() for folder in ("integrations", "erpnext_drive_integrations", "deployment", "tools") for p in (ROOT / folder).rglob("*")
                 if p.is_file() and p.suffix in {".py", ".json", ".mjs", ".js"} and not p.name.startswith("test_") and any(mark in p.read_text(errors="ignore") for mark in hello)}
        self.assertEqual(found, {"integrations/authentik/passkey-providers.json", "integrations/authentik/outside-reader/outside_reader.py"})

    def test_every_copy_matches_the_setting(self):
        result = subprocess.run([sys.executable, str(ROOT / "tools/sync_passkey_providers.py"), "--check"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_no_stray_provider_lists(self):
        # Literal provider lists belong only in the setting and the files the sync tool maintains.
        allowed = {"integrations/authentik/passkey-providers.json", "integrations/authentik/configuration.json",
                   "integrations/authentik/invite-recovery/native_recovery.py",
                   "integrations/authentik/outside-reader/outside_reader.py",
                   "integrations/authentik/invite-recovery/provider_policy.py",
                   "integrations/authentik/invite-recovery/install_native.py"}
        marker = "adce0002-35bc-c60a-648b-0b25f1f05503"
        found = {p.relative_to(ROOT).as_posix() for p in (ROOT / "integrations").rglob("*")
                 if p.is_file() and p.suffix in {".py", ".json", ".mjs", ".js"} and marker in p.read_text(errors="ignore")}
        self.assertEqual(found - allowed, set())

    def test_user_facing_text_names_the_approved_providers(self):
        templates = ROOT / "integrations/authentik/invite-recovery/templates/email"
        for path in templates.glob("cloud-*"):
            text = path.read_text()
            self.assertNotIn("Google Password Manager and other providers are not accepted", text, path.name)
            self.assertNotIn("do not save to Google Password Manager", text, path.name)

    def test_the_mail_under_the_staffs_rule_names_only_what_the_rule_takes(self):
        folder = ROOT / "integrations/authentik/invite-recovery"
        mails = sorted((folder / "templates/email").glob("cloud-*-apple.*"))
        self.assertEqual(len(mails), 4)
        for path in mails:
            text = path.read_text(encoding="utf-8")
            for needed in ("Apple Passwords", "Android phone:", "our phone app", "{{ url }}", "{{ expires|date:"):
                self.assertIn(needed, text, path.name)
            for refused in ("Bitwarden", "Vaultwarden", "Google", "Chrome", "Samsung"):
                self.assertNotIn(refused, text, path.name)
        page = (folder / "public/invitations.mjs").read_text(encoding="utf-8")
        listed = page.partition("STAFF_KEYS = Object.freeze([")[2].partition("]")[0]
        self.assertEqual(set(json.loads("[" + listed + "]")), APPROVED | {UNKNOWN_DEVICES})

    def test_the_invitation_page_asks_for_the_same_apple_group_as_the_rule(self):
        folder = ROOT / "integrations/authentik"
        rule = re.search(r'"apple_group": "([^"]+)"', (folder / "app-keys/app_keys.py").read_text(encoding="utf-8")).group(1)
        for name, line in (("invitations.mjs", "APPLE_GROUP"), ("invite-mode.mjs", "appleGroup")):
            page = (folder / "invite-recovery/public" / name).read_text(encoding="utf-8")
            self.assertIn(f'export const {line} = "{rule}";', page, name)


if __name__ == "__main__":
    unittest.main()
