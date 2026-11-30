"""After a sign-out from the Desk, the webmail signs in by itself again inside the Desk (P139).

Owner, 1 December 2026: "mail stops here until i press that blue button". Upstream's login page shows its button
after a sign-out (its rule #905) and while a redirect-loop flag is set; inside the Desk the Desk's sign-out also ends
the sign-in service's session (P133), and the flag stayed set once the page had left for the sign-in service.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGIN = (ROOT / 'integrations/mail/overlay/app/(main)/[locale]/login/page.tsx').read_text(encoding='utf-8')


class SignInAfterSignOut(unittest.TestCase):
    def test_the_sign_out_rule_is_kept_only_outside_the_desk(self):
        self.assertIn("const inDesk = (() => { try { return window.self !== window.top; } catch { return true; } })();", LOGIN)
        self.assertIn("if (signedOutOnPurpose.current && !inDesk) return;", LOGIN)
        self.assertNotIn("if (signedOutOnPurpose.current) return;", LOGIN)

    def test_the_loop_guard_refuses_only_for_30_seconds(self):
        self.assertIn('if (Date.now() - (Number(sessionStorage.getItem("sso_attempted")) || 0) < 30000) return;', LOGIN)
        self.assertIn('sessionStorage.setItem("sso_attempted", String(Date.now()));', LOGIN)
        self.assertNotIn('if (sessionStorage.getItem("sso_attempted")) return;', LOGIN)


if __name__ == '__main__':
    unittest.main()
