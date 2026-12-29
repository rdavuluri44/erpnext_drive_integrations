"""The sign-in service's session is over while the business system's own goes on (P198, 29 December 2026): Mail, Chat, Drive and the DMS then need
a new sign-in. The Desk asks silently before it opens one, and shows its bar instead of a refused page. And Mail signs in inside its own frame.

Written with AI assistance.
"""
import re
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from tests import test_desk_windows_client as wc
from tests.test_webmail_mailbox_tabs import run

ROOT = Path(__file__).resolve().parents[1]
MAIL = ROOT / 'integrations/mail/overlay'
LOGIN = (MAIL / 'app/(main)/[locale]/login/page.tsx').read_text(encoding='utf-8')
CALLBACK = (MAIL / 'app/(main)/[locale]/auth/callback/page.tsx').read_text(encoding='utf-8')
BAR = 'Your sign-in expired while this page was idle. Copy any unsaved text, then reload to continue.'
LATER = 11 * 60000


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InTheDesk(unittest.TestCase):
    setUpClass = classmethod(wc.InABrowser.setUpClass.__func__)
    tearDownClass = classmethod(wc.InABrowser.tearDownClass.__func__)
    run_on = staticmethod(wc.InABrowser.run_on)
    base = wc.InABrowser.desk

    def desk(self, says='yes', **over):
        self.sso = says
        page = self.base(client=False, **over)
        page.add_script_tag(content=wc.SESSION)
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        return page

    def questions(self):
        return [parse_qs(urlsplit(u).query) for _, u, _, _ in self.asked if '/application/o/authorize/' in u]

    def click(self, page, name):
        page.click('[data-app-id="%s"]' % name if name not in ('mail', 'chat') else '[data-status="%s"]' % name)
        page.wait_for_timeout(700)      # the question is answered in real time

    def bar(self, page):
        return page.get_by_text(BAR).count()

    def front(self, page):
        return page.evaluate("[...document.querySelectorAll('iframe.ph-frame')].filter(f=>!f.hidden).map(f=>f.name.slice(13))")

    def frames(self, page):
        return sorted(page.evaluate("[...document.querySelectorAll('iframe.ph-frame')].map(f=>f.name.slice(13))"))

    def test_with_a_running_sign_in_it_asks_once_and_opens(self):
        page = self.desk()
        self.assertEqual(self.frames(page), ['chat', 'mail'], 'loaded behind the others as before')
        for name in ('drive', 'mail', 'drive', 'chat'):
            self.click(page, name)
            self.assertEqual(self.front(page), [name])
        self.assertEqual(self.bar(page), 0)
        asked = self.questions()
        self.assertEqual(len(asked), 1, 'one answer serves for ten minutes')
        q = {k: v[0] for k, v in asked[0].items()}
        self.assertEqual((q['prompt'], q['code_challenge_method'], q['redirect_uri']), ('none', 'S256', 'https://erp.example.com/mail-signed-in'))
        for name in ('state', 'nonce', 'code_challenge'):
            self.assertRegex(q[name], r'^[A-Za-z0-9_-]{43}$')
        self.assertEqual(len({q['state'], q['nonce'], q['code_challenge']}), 3)
        self.assertEqual(page.locator('iframe:not(.ph-frame)[src*="sso.example.com"]').count(), 0, 'the question leaves nothing behind')

    def test_without_one_nothing_is_opened_and_the_bar_shows(self):
        page = self.desk('no')
        self.assertEqual((self.frames(page), self.bar(page)), ([], 0), 'nothing loads unseen, and nobody who only uses the business system is told')
        for name in ('drive', 'mail', 'chat'):
            self.click(page, name)
            self.assertEqual((self.frames(page), self.bar(page)), ([], 1), name)
        self.click(page, 'erpnext')
        self.assertEqual(self.front(page), ['erpnext'], 'the business system goes on')

    def test_what_is_open_stays_as_it_is(self):
        page = self.desk()
        self.click(page, 'drive')
        page.evaluate("document.querySelector('[name=place-holder-drive]').dataset.kept='1'")
        self.sso = 'no'
        page.clock.run_for(LATER)
        self.click(page, 'mail')
        self.assertEqual((self.front(page), self.bar(page)), (['mail'], 1))
        self.click(page, 'drive')
        self.assertEqual(self.front(page), ['drive'])
        self.assertEqual(page.evaluate("document.querySelector('[name=place-holder-drive]').dataset.kept"), '1')

    def test_coming_back_after_a_pause(self):
        page = self.desk()
        self.click(page, 'drive')
        before = len(self.questions())
        page.evaluate("dispatchEvent(new Event('focus'))")
        self.assertEqual(len(self.questions()), before, 'not within ten minutes')
        self.sso = 'no'
        page.clock.run_for(LATER)
        for _ in range(3):
            page.evaluate("dispatchEvent(new Event('focus'))")
            page.wait_for_timeout(500)
        self.assertEqual(len(self.questions()), before + 1, 'and not at every glance')
        self.assertEqual((self.front(page), self.bar(page)), (['drive'], 1))
        self.sso = 'yes'
        self.click(page, 'mail')
        self.assertEqual((self.front(page), self.bar(page)), (['mail'], 0), 'signed in again in another window: the bar goes')

    def test_no_clear_answer_opens_as_always(self):
        for says in ('blocked', 'other', 'strange'):
            with self.subTest(says):
                page = self.desk(says)
                self.click(page, 'drive')
                self.assertEqual((self.front(page), self.bar(page)), (['drive'], 0))

    def test_reload_signs_in_and_comes_back_to_the_same_application(self):
        page = self.desk('no')
        self.click(page, 'drive')
        page.click('button:text-is("Reload")')
        page.wait_for_url('**/api/method/erpnext_drive_integrations.portal.sso.start_signin')
        self.sso = 'yes'
        page.goto('https://erp.example.com/place_holder')
        self.run_on(page, 2000)
        page.wait_for_timeout(700)
        self.assertEqual(self.front(page), ['drive'])
        page.goto('https://erp.example.com/place_holder?again')
        self.run_on(page, 2000)
        self.assertEqual(self.front(page), [], 'only once')

    def test_mail_says_that_nobody_is_signed_in(self):
        page = self.desk()
        word = "parent.postMessage({source:'cloud-auth',type:'login_required'},'https://erp.example.com')"
        mail = lambda: next(f for f in page.frames if f.url.startswith('https://mail.'))
        mail().evaluate(word)
        page.wait_for_timeout(200)
        self.assertEqual(self.bar(page), 0, 'not while nobody looks at Mail')
        self.click(page, 'drive')
        next(f for f in page.frames if f.url.startswith('https://drive.')).evaluate(word)
        page.wait_for_timeout(200)
        self.assertEqual(self.bar(page), 0, 'only Mail says it')
        self.click(page, 'mail')
        mail().evaluate(word)
        page.wait_for_timeout(200)
        self.assertEqual(self.bar(page), 1)

    def test_the_answer_page_keeps_no_code(self):
        page = self.desk()
        kept = page.evaluate("""async()=>{const f=document.createElement('iframe');f.src='/mail-signed-in?code=SECRET&state=s1';
            await new Promise(r=>{f.onload=r;document.body.append(f);});const w=f.contentWindow;return [w.cloudAnswer,w.location.href,w.document.documentElement.outerHTML.includes('SECRET')];}""")
        self.assertEqual(kept, [{'state': 's1', 'error': None, 'signedIn': True}, 'https://erp.example.com/mail-signed-in', False])


class MailInItsFrame(unittest.TestCase):
    def test_rules(self):
        run({'frame.ts': (MAIL / 'lib/cloud-frame-sign-in.ts').read_text(encoding='utf-8')}, '''
import { inFrame, silentSignIn, needsPerson } from './frame.ts';
const top = {}, own = { self: top, top }, framed = { self: {}, top };
assert.equal(inFrame(own), false); assert.equal(inFrame(framed), true);
assert.equal(inFrame({ self: {}, get top() { throw new Error('refused'); } }), true);
const to = new URL(silentSignIn('https://sso.example.com/application/o/authorize/?client_id=a&state=s')!);
assert.equal(to.searchParams.get('prompt'), 'none'); assert.equal(to.searchParams.get('state'), 's');
for (const bad of ['', 'x', 'http://sso.example.com/?a=1', 'https://sso.example.com/?prompt=login', 'javascript:1']) assert.equal(silentSignIn(bad), null);
for (const e of ['login_required', 'interaction_required', 'consent_required', 'account_selection_required']) { assert.equal(needsPerson(e, framed), true); assert.equal(needsPerson(e, own), false); }
for (const e of [null, '', 'access_denied', 'server_error']) assert.equal(needsPerson(e, framed), false);
''')

    def test_only_the_page_s_own_attempt_is_silent(self):
        self.assertIn('startServerSideSso(true);\n  }, [autoSsoEnabled', LOGIN)
        self.assertEqual(LOGIN.count('startServerSideSso(true)'), 1, 'a press on the button goes on taking the whole window')
        part = LOGIN[LOGIN.index('const silent = byItself'):]
        self.assertLess(part.index('window.location.href = silent;'), part.index("type:'authorize'"))
        self.assertIn('if (isMobileHandoff || (inFrame() && !isAddAccountMode)) {', LOGIN)

    def test_without_a_sign_in_mail_goes_back_to_its_button_and_tells_the_desk(self):
        part = CALLBACK[CALLBACK.index('if (needsPerson(errorParam)) {'):]
        self.assertLess(CALLBACK.index('if (needsPerson(errorParam)) {'), CALLBACK.index('if (errorParam) {'))
        self.assertRegex(part[:400], re.compile(r"type: 'login_required' \}, 'https://erp\.example\.com'\);.*/login`", re.S))


class TheAnswerPage(unittest.TestCase):
    def test_nobody_else_frames_it(self):
        sso = (ROOT / 'erpnext_drive_integrations/portal/sso.py').read_text(encoding='utf-8')
        part = sso[sso.index('def after_request('):]
        self.assertIn('''if request.path.rstrip("/") == "/mail-signed-in":''', part)
        self.assertIn('''response.headers["Content-Security-Policy"] = "frame-ancestors 'self'"''', part)


if __name__ == '__main__':
    unittest.main()
