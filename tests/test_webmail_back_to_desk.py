import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / 'integrations/mail/overlay/app/(main)/[locale]/auth/callback/page.tsx').read_text(encoding='utf-8')


class BackToTheDesk(unittest.TestCase):
    """P189: a failed webmail sign-in must leave a way back to the Desk (a thin client has no Back button)."""

    def test_the_error_screen_offers_the_desk(self):
        error = PAGE.split('if (error) {')[1]
        self.assertIn("Back to the Desk", error)
        self.assertIn("window.location.replace('https://erp.example.com/')", error)
        # the original way (back to the webmail's sign-in) stays
        self.assertIn('oauth_error.back_to_login', error)

    def test_it_returns_by_itself_when_the_desk_started_the_sign_in(self):
        self.assertIn("sessionStorage.getItem('cloud_return_portal') === '1'", PAGE)
        self.assertIn('window.setTimeout(() => window.location.replace', PAGE)

    def test_the_hook_comes_before_every_early_return(self):
        hook = PAGE.index('failedFromDesk]);')
        self.assertLess(hook, PAGE.index('if (pendingHandoff) {'))
        self.assertLess(hook, PAGE.index('if (error) {'))


if __name__ == '__main__':
    unittest.main()
