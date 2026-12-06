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
        # Upstream fixed the stuck flag itself in 1.22.1 (#1819): claimAutoSsoAttempt() in lib/auto-sso-guards.ts
        # records the time and refuses only within SSO_ATTEMPT_WINDOW_MS (30 s), which our P139 change did by hand.
        # Our change is retired; both automatic sign-in paths use upstream's guard.
        self.assertEqual(LOGIN.count('if (!claimAutoSsoAttempt()) return;'), 2)
        self.assertNotIn('sessionStorage.setItem("sso_attempted"', LOGIN)
        self.assertNotIn('if (sessionStorage.getItem("sso_attempted")) return;', LOGIN)

    def test_the_lite_sign_in_follows_the_same_desk_rule(self):
        self.assertIn("if (signedOutOnPurpose.current && !inDeskLite) return;", LOGIN)


class HiddenInTheDesk(unittest.TestCase):
    """P180: the Desk loads Mail hidden for its unread number; a hidden page starts no sign-in."""

    def test_a_hidden_frame_is_recognised_and_watched(self):
        self.assertIn("setFrameShown(!inDesk || window.innerWidth > 0);", LOGIN)
        # Looked at once, at load: being shown later does not start a second sign-in beside the Desk's reload.
        self.assertNotIn("window.addEventListener('resize'", LOGIN.split('const [frameShown')[1][:600])
        self.assertNotIn('setInterval', LOGIN.split('const [frameShown')[1][:600])

    def test_neither_automatic_path_notes_an_attempt_while_hidden(self):
        parts = LOGIN.split('if (!claimAutoSsoAttempt()) return;')
        self.assertEqual(len(parts), 3)
        for before in parts[:2]:
            self.assertIn('if (!frameShown) return;', before[-700:])
        self.assertIn('startServerSideSso, frameShown]);', LOGIN)


if __name__ == '__main__':
    unittest.main()
