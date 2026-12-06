"""P154 (owner, 1 December 2026): while an app signs in inside the Desk, one plain cover with a turning ring.

Owner: "make it look clean without any logos if you had to show that 'signing in' card. its even better if you can
make it disappear totally / or you can show some kind of animation like a circular ring". Each app's own sign-in
screen (Drive's card, Mail's logo, the DMS's logo and button) stays behind the Desk's cover until the app says it is
signed in and ready; a page that waits for the person is uncovered after 20 seconds.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
DESK = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')


class LoadingCoverTests(unittest.TestCase):
    def test_plain_cover_with_a_ring_and_no_logo(self):
        self.assertIn('.ph-loading{position:absolute;inset:0;display:grid;place-items:center;background:#fff}', DESK)
        self.assertIn('border-top-color:var(--ph-accent);animation:ph-spin .8s linear infinite', DESK)
        self.assertIn('html[data-theme=dark] .ph-loading{background:var(--ph-bg)}', DESK)
        cover = DESK[DESK.index('function cover(id)'):DESK.index('function uncover(id)')]
        self.assertNotIn('<img', cover)
        self.assertNotIn('logo', cover.lower())

    def test_every_new_frame_is_covered_until_the_app_is_signed_in(self):
        self.assertIn('container.append(frame);frames.set(id,frame);cover(id);}', DESK)
        self.assertIn("if(e.data.signedIn!==false)uncover(id);", DESK)

    def test_a_page_that_waits_for_the_person_is_uncovered(self):
        self.assertIn('setTimeout(()=>uncover(id),20000);', DESK)

    def test_only_the_shown_app_is_covered(self):
        self.assertIn('c.el.hidden=!on||frames.get(key)?.hidden!==false;', DESK)


if __name__ == '__main__':
    unittest.main()
