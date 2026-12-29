"""Every logout ends on the company website; a sign-in asks for the passkey once.

The landing address exists in exactly one place (sso.LANDING, rendered from the
private profile's landing_url, default https://www.<domain>/). Apps hand over to
the ERP's /login?logged_out=1 handler, which forwards there. These tests fail if
an app script names a final logout page of its own again, or if the sign-in goes
back to prompt=login with max_age=0 (which made authentik ask twice).
"""
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from render_runtime import render  # noqa: E402

SSO = (ROOT / "erpnext_drive_integrations/portal/sso.py").read_text()
HANDOVER = "https://erp.example.com/login?logged_out=1"
APP_SCRIPTS = {
    "integrations/drive/workspace.js": r"OUT='([^']+)'",
    "integrations/dms/cloud_session/session.js": r"OUT='([^']+)'",
    "integrations/dms/cloud_session/middleware.py": r"OUT = '([^']+)'",
    "integrations/mail/overlay/lib/cloud-session.ts": r"SIGNED_OUT = '([^']+)'",
}


class LogoutLanding(unittest.TestCase):
    def test_the_landing_address_is_named_only_in_sso(self):
        self.assertIn('LANDING = "https://www.example.com/"', SSO)
        for path in list(APP_SCRIPTS) + ["erpnext_drive_integrations/public/session.js",
                                         "erpnext_drive_integrations/www/place_holder.html"]:
            text = (ROOT / path).read_text()
            self.assertNotIn("www.example.com", text, path)
            # Only hand-overs to the ERP (relative /signed-out finishes a still-valid
            # session first); never an absolute final page of its own.
            self.assertNotIn("example.com/signed-out", text, path)

    def test_every_app_hands_over_to_the_erp_logged_out_handler(self):
        for path, pattern in APP_SCRIPTS.items():
            found = re.search(pattern, (ROOT / path).read_text())
            self.assertIsNotNone(found, path)
            self.assertEqual(found.group(1), HANDOVER, path)

    def test_logged_out_and_signed_out_go_to_the_landing_address(self):
        self.assertIn('if path == "/login" and frappe.form_dict.get("logged_out"):\n        redirect("/signed-out" if framed else LANDING)', SSO)
        self.assertIn('if not framed:\n            redirect(LANDING)', SSO)

    def test_a_framed_signout_stays_frameable_and_sign_in_leaves_the_frame(self):
        # The landing page refuses framing, so a portal frame must not be sent there.
        self.assertIn('framed = frappe.request.headers.get("Sec-Fetch-Dest") in ("iframe", "frame")', SSO)
        page = (ROOT / 'erpnext_drive_integrations/www/signed_out.html').read_text()
        self.assertIn('href="{{ signin_url | e }}" target="_top"', page)
        self.assertNotIn('redirect("https://erp.example.com/signed-out")', SSO)
        # finish_logout still ends the gateway session (its flow then redirects to the website).
        self.assertIn('redirect("https://erp.example.com/outpost.goauthentik.io/sign_out")', SSO)

    def test_landing_address_comes_from_the_profile(self):
        build = render(ROOT, Path(tempfile.mkdtemp()) / "b", {"domain": "example.net", "landing_url": "https://test.example.net/"})
        self.assertIn('LANDING = "https://test.example.net/"', (build / "erpnext_drive_integrations/portal/sso.py").read_text())
        default = render(ROOT, Path(tempfile.mkdtemp()) / "b", {"domain": "example.net"})
        self.assertIn('LANDING = "https://www.example.net/"', (default / "erpnext_drive_integrations/portal/sso.py").read_text())
        with self.assertRaises(ValueError):
            render(ROOT, Path(tempfile.mkdtemp()) / "b", {"domain": "example.net", "landing_url": "javascript:alert(1)"})


class GuardLeavesReturnPagesAlone(unittest.TestCase):
    """A signed-out visitor on the app's return pages (/signed-in, P141; /mail-signed-in, P148) must stay there: the
    logout guard used to send them to /signed-out and on to the website home page a second after the page loaded."""

    def test_the_guard_returns_early_on_the_sign_out_and_return_pages(self):
        js = (ROOT / "erpnext_drive_integrations/public/session.js").read_text(encoding="utf-8")
        guard = re.search(r"if \(\[(?P<paths>[^\]]*)\]\.includes\(location\.pathname[^)]*\)\)\) return;", js)
        self.assertIsNotNone(guard, "the guard's early return by path")
        paths = set(re.findall(r"'([^']+)'", guard.group("paths")))
        self.assertEqual(paths, {"/signed-out", "/signed-in", "/mail-signed-in", "/chat-signed-in"})
        self.assertLess(guard.start(), js.index("leaveAlone('/signed-out')"),
                        "the early return comes before any hand-over to /signed-out")


class OnePasskeyPrompt(unittest.TestCase):
    def test_signin_does_not_force_an_immediate_second_prompt(self):
        start = SSO[SSO.index("def start_signin"):]
        start = start[:start.index("\n\n\n") if "\n\n\n" in start else len(start)]
        self.assertEqual(start.count('"prompt": "login"'), 1)            # P236: only for Guest on a thin client
        self.assertNotIn('"max_age": "0"', start)
        self.assertIn('query.update({"prompt": "login"} if guest == "1" else {"max_age": str(FRESH_WINDOW)})', start)
        self.assertIn('query.pop("prompt", None)', start)

    def test_freshness_window_is_ten_minutes_and_enforced_on_callback(self):
        self.assertIn("FRESH_WINDOW = 600", SSO)
        self.assertIn('< int(requested_at) - FRESH_WINDOW:', SSO)
        self.assertNotIn('< int(requested_at) - 5:', SSO)


class FrameworkSessionsAndFloor(unittest.TestCase):
    """Frappe 16.60 stores only the sha256 of each session id (Sessions table and session cache); the raw id
    stays in the cookie and in frappe.session.sid. Our session registry keys off frappe.session.sid, which keeps
    working; a lookup of Frappe's own session store by the raw id would silently match nothing."""

    SOURCES = [p for d in ("erpnext_drive_integrations", "integrations", "tools") for p in (ROOT / d).rglob("*.py")]

    def test_session_registry_keys_off_the_raw_session_id(self):
        self.assertIn("digest(frappe.session.sid)", SSO)

    def test_no_lookup_of_frappe_sessions_by_raw_id(self):
        lookup = re.compile(r"tabSessions`?[^\n]*\bsid\b|[\"']Sessions[\"'][^\n]*\bsid\b|cache\(?\)?\.hget\([\"']session[\"']")
        found = [str(p.relative_to(ROOT)) for p in self.SOURCES if lookup.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(found, [], "use frappe.sessions.hash_sid() or delete_session()")

    def test_frappe_stays_at_or_above_the_exploited_email_fix(self):
        # GHSA-vwqr-4mjv-ffrm: any signed-in user could send email as another sender; exploited in the wild.
        import json
        ref = json.loads((ROOT / "deployment/upstream-lock.json").read_text())["frappe"]["ref"]
        version = tuple(int(x) for x in re.findall(r"\d+", ref)[:3])
        self.assertGreaterEqual(version, (16, 60, 1), ref)


if __name__ == "__main__":
    unittest.main()
