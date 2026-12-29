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
# Something typed in a page of ours: the browser asks before such a page goes, once the person has clicked in it.
UNSAVED = "window.DIRTY=true;document.title='dirty';addEventListener('beforeunload',e=>{e.preventDefault();e.returnValue='';})"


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
        for says in ('blocked', 'broken', 'other', 'strange'):
            with self.subTest(says):
                page = self.desk(says)
                self.click(page, 'drive')
                self.assertEqual((self.front(page), self.bar(page)), (['drive'], 0))

    def test_no_answer_is_not_asked_for_at_every_click(self):
        page = self.desk('blocked')
        self.click(page, 'drive')
        before = len(self.questions())
        self.click(page, 'chat')
        self.assertEqual(len(self.questions()), before, 'within a minute')
        self.sso = 'no'
        page.clock.run_for(61000)
        self.click(page, 'mail')
        self.assertEqual((len(self.questions()), self.bar(page)), (before + 1, 1))

    def test_a_person_the_sign_in_service_refuses_gets_the_bar(self):
        page = self.desk('refused')
        self.click(page, 'drive')
        self.assertEqual((self.frames(page), self.bar(page)), ([], 1))
        page.click('button:text-is("Reload")')
        page.wait_for_url('**/api/method/erpnext_drive_integrations.portal.sso.start_signin')
        page.goto('https://erp.example.com/place_holder')
        self.run_on(page, 2000)
        page.wait_for_timeout(700)
        self.assertEqual(self.front(page), ['drive'], 'who came back was not refused: no bar for ever')

    def test_a_refusal_whose_page_is_still_loading(self):
        page = self.desk('slow')
        self.click(page, 'drive')
        page.clock.run_for(4500)
        page.wait_for_timeout(500)
        self.assertEqual((self.frames(page), self.bar(page)), ([], 1))

    def test_mail_s_refusal_says_nothing_about_a_person_without_mail(self):
        page = self.desk('refused', apps=[a for a in wc.APPS if a['id'] != 'mail'])
        self.click(page, 'drive')
        self.assertEqual((self.front(page), self.bar(page)), (['drive'], 0))

    def app(self, page, name):
        return next(f for f in page.frames if f.url.startswith('https://%s.' % name))

    def test_reload_asks_about_unsaved_work_first(self):
        page = self.desk()
        self.click(page, 'drive')
        self.app(page, 'drive').evaluate('window.DIRTY=true')
        self.sso = 'no'
        page.clock.run_for(LATER)
        self.click(page, 'chat')
        page.click('button:text-is("Reload")')
        self.run_on(page, 2000)
        self.assertTrue(page.evaluate("document.getElementById('ph-leave').open"))
        self.assertIn('Drive', page.locator('#ph-leave-text').inner_text())
        page.click('#ph-leave button[value=stay]')
        self.assertTrue(page.url.split('#')[0].endswith('/place_holder'))
        self.app(page, 'drive').evaluate('window.DIRTY=false')
        page.click('button:text-is("Reload")')
        self.run_on(page, 2000)
        page.wait_for_url('**/api/method/erpnext_drive_integrations.portal.sso.start_signin')

    def test_an_application_of_another_person(self):
        says = lambda name, who: "parent.postMessage({source:'cloud-session',type:'ready',signedIn:true,account:'%s'},'https://erp.example.com')" % who
        page = self.desk()
        for name, mine in (('mail', 'Asha@Example.net'), ('chat', 'asha.r'), ('drive', 'asha')):
            self.click(page, name)
            self.app(page, name).evaluate(says(name, mine))
            page.wait_for_timeout(100)
            self.assertEqual(self.bar(page), 0, name)
        self.app(page, 'mail').evaluate(says('mail', 'ravi@example.net'))
        page.wait_for_timeout(100)
        self.assertEqual(self.bar(page), 0, 'not while Mail is behind')
        self.click(page, 'mail')
        self.assertEqual((self.front(page), self.bar(page)), (['mail'], 1))
        page.click('button:text-is("Reload")')
        self.run_on(page, 4000)
        page.wait_for_url('**/api/method/erpnext_drive_integrations.portal.sso.finish_logout')

    def says(self, page, name, who):
        self.app(page, name).evaluate("w=>parent.postMessage({source:'cloud-session',type:'ready',signedIn:true,account:w},'https://erp.example.com')", who)
        page.wait_for_timeout(150)

    def marks(self, page):
        found = [c['value'] for c in page.context.cookies('https://erp.example.com') if c['name'] == 'cloud_accounts_known']
        return [m for m in (found[0] if found else '').split('.') if m]

    def reload(self, page):
        page.click('button:text-is("Reload")')
        self.run_on(page, 4000)
        page.wait_for_url('**/api/method/erpnext_drive_integrations.portal.sso.finish_logout')

    def back(self, page, cleared=True):
        """The Desk after the sign-out, which cleared the storage, as every one does that gets through."""
        page.goto('https://erp.example.com/place_holder')
        if cleared:
            page.evaluate('localStorage.clear()')
        page.add_script_tag(content=wc.SESSION)
        self.click(page, 'mail')

    def test_the_same_account_right_after_a_sign_out_through_the_bar_is_not_told_again(self):
        page, lines = self.desk(), []
        page.on('console', lambda m: lines.append(m.text) if m.text.startswith('Desk: the same account') else None)
        self.click(page, 'mail')
        self.says(page, 'mail', 'a.rao@old.example')
        self.assertEqual((self.bar(page), self.marks(page)), (1, []), 'the bar alone keeps nothing')
        self.reload(page)
        self.assertRegex(' '.join(self.marks(page)), r'^t[0-9a-z]+-[0-9a-z]{1,7}-[0-9a-z]{1,7}$', 'short numbers, never a name')
        self.back(page)
        self.says(page, 'mail', 'A.Rao@old.example')
        self.assertEqual(self.bar(page), 0, 'asked once')
        self.assertRegex(' '.join(self.marks(page)), r'^k[0-9a-z]+-[0-9a-z]{1,7}-[0-9a-z]{1,7}$')
        self.assertEqual(lines, ['Desk: the same account again after a sign-out, not told for 30 days: mail'])
        self.says(page, 'mail', 'ravi@example.net')
        self.assertEqual(self.bar(page), 1, 'somebody else is told')

    def test_the_other_person_s_next_session_is_told_again(self):
        page = self.desk()
        self.click(page, 'mail')
        self.says(page, 'mail', 'ravi@example.net')
        self.reload(page)
        self.back(page)
        self.says(page, 'mail', 'asha@example.net')
        self.assertEqual((self.bar(page), self.marks(page)), (0, []), 'the sign-out has helped')
        self.says(page, 'mail', 'ravi@example.net')
        self.assertEqual(self.bar(page), 1, 'the next leftover on the shared PC')

    def test_somebody_else_at_the_desk_in_between(self):
        page = self.desk()
        self.click(page, 'mail')
        self.says(page, 'mail', 'ravi@example.net')
        self.reload(page)
        kept = self.marks(page)
        page.goto('https://erp.example.com/place_holder')
        self.assertEqual(self.marks(page), kept, 'the same person again')
        page.context.add_cookies([{'name': 'cloud_accounts_known', 'url': 'https://erp.example.com', 'value': '%s-1abc-%s' % (kept[0].split('-')[0], kept[0].split('-')[2])}])
        page.goto('https://erp.example.com/place_holder')
        self.assertEqual(self.marks(page), [], 'the mark of another person is dropped when the Desk starts')

    def test_what_was_tried_counts_ten_minutes_and_what_is_known_30_days(self):
        page = self.desk()
        self.click(page, 'mail')
        self.says(page, 'mail', 'ravi@example.net')
        self.reload(page)
        _, _, rest = self.marks(page)[0].partition('-')
        for age, kind, bars in ((700, 't', 1), (500, 't', 0), (31 * 86400, 'k', 1), (29 * 86400, 'k', 0)):
            self.back(page)
            page.evaluate("([age,kind,rest])=>{document.cookie='cloud_accounts_known='+kind+(Math.floor(Date.now()/1000)-age).toString(36)+'-'+rest+'; path=/; secure';}", [age, kind, rest])
            self.says(page, 'mail', 'ravi@example.net')
            self.assertEqual(self.bar(page), bars, (age, kind))

    def test_a_sign_out_that_never_got_through_makes_nothing_known(self):
        page = self.desk()
        self.click(page, 'mail')
        self.says(page, 'mail', 'ravi@example.net')
        self.reload(page)
        self.back(page, cleared=False)
        self.says(page, 'mail', 'ravi@example.net')
        self.assertEqual(self.bar(page), 1)

    def test_an_ordinary_sign_out_while_the_bar_is_up_keeps_nothing(self):
        page = self.desk()
        self.click(page, 'mail')
        self.says(page, 'mail', 'ravi@example.net')
        self.assertEqual(self.bar(page), 1)
        page.evaluate("document.getElementById('ph-signout').click()")
        self.run_on(page, 4000)
        page.wait_for_url('**/api/method/erpnext_drive_integrations.portal.sso.finish_logout')
        self.assertEqual(self.marks(page), [])

    def test_who_stays_after_the_bar_is_asked_again(self):
        page = self.desk()
        self.click(page, 'drive')
        self.says(page, 'drive', 'ravi')
        self.assertEqual(self.bar(page), 1)
        self.app(page, 'drive').evaluate('window.DIRTY=true')
        page.click('button:text-is("Reload")')
        self.run_on(page, 2000)
        page.click('#ph-leave button[value=stay]')
        self.assertFalse([c for c in page.context.cookies('https://erp.example.com') if c['name'] == 'cloud_accounts_known'])

    def test_a_desk_that_could_not_leave_is_loaded_again(self):
        page = self.desk()
        page.context.route('**/signed-out', lambda route: None)      # no answer ever comes
        loads = []
        page.on('framenavigated', lambda f: loads.append(f.url) if f == page.main_frame else None)
        self.erp['session_status'] = {'authenticated': False}
        page.clock.run_for(6000)
        page.wait_for_timeout(500)
        self.assertEqual((loads, page.evaluate('document.documentElement.style.visibility')), ([], 'hidden'))
        page.clock.run_for(32000)
        page.wait_for_timeout(700)
        self.assertEqual(loads[:1], ['https://erp.example.com/place_holder'])
        self.assertEqual(page.evaluate('document.documentElement.style.visibility'), '')

    def test_a_sign_out_that_does_not_get_through_is_asked_for_again(self):
        page = self.desk()
        asked = []
        page.context.route('**/*finish_logout', lambda route: asked.append(1))      # no answer ever comes
        page.evaluate("document.cookie='cloud_logout_pending=1'")
        page.clock.run_for(6000)
        page.wait_for_timeout(500)
        self.assertEqual(len(asked), 1)
        page.clock.run_for(32000)
        page.wait_for_timeout(500)
        self.assertEqual((len(asked), page.url), (2, 'https://erp.example.com/place_holder'))

    def leaves(self, name, mark=''):
        page = self.desk()
        boxes = []
        page.on('dialog', lambda d: (boxes.append(d.type), d.dismiss()))
        page.context.add_init_script("if(location.hostname.startsWith('mail.'))addEventListener('message',async e=>{if(e.data?.type==='keep'){"
                                     "await fetch('/draft-saved',{method:'POST'});parent.postMessage({source:'cloud-session',type:'kept'},'https://erp.example.com');}})")
        page.evaluate("document.querySelector('[name=place-holder-mail]').src+='?again'")
        page.wait_for_timeout(400)
        self.click(page, name)
        frame = self.app(page, name)
        frame.click('#f')
        page.keyboard.type('Dear Sir')
        frame.evaluate(UNSAVED)
        if mark:
            page.evaluate(mark)
        else:
            self.erp['session_status'] = {'authenticated': False}
        page.clock.run_for(6000)
        page.wait_for_timeout(700)
        page.clock.run_for(2000)
        page.wait_for_timeout(500)
        return page, boxes

    def test_a_sign_in_that_ends_by_itself_is_never_held_up_by_unsaved_work(self):
        # The browser's own "Leave site?" box, raised with nobody clicking, stood where nobody saw it and stopped the Desk; after
        # "Stay" the page never looked again.
        for name in ('mail', 'drive'):
            with self.subTest(name):
                self.erp = {}
                page, boxes = self.leaves(name)
                self.assertEqual((boxes, page.url), ([], 'https://erp.example.com/signed-out'))
                self.assertEqual([u for m, u, _, _ in self.asked if u.endswith('/draft-saved')], ['https://mail.example.com/draft-saved'], 'Mail saves first')

    def test_nor_is_a_sign_out_in_another_window(self):
        for mark, to in (("document.cookie='cloud_logout_epoch=2'", '/signed-out'), ("document.cookie='cloud_logout_pending=1'", '.portal.sso.finish_logout')):
            with self.subTest(to):
                page, boxes = self.leaves('mail', mark)
                self.assertEqual(boxes, [])
                self.assertTrue(page.url.endswith(to), page.url)

    def test_no_page_takes_the_whole_window_away(self):
        page = self.desk()
        for name in ('erpnext', 'drive', 'mail', 'chat'):
            self.click(page, name)
        rights = page.evaluate("[...document.querySelectorAll('iframe.ph-frame')].map(f=>f.getAttribute('sandbox'))")
        self.assertEqual(len(rights), 4)
        self.assertNotIn('top-navigation', ' '.join(rights))
        self.assertEqual(wc.PAGE.count("setAttribute('sandbox',SANDBOX_ADMIN)"), 1, "Admin's own tabs may: their \"Sign in\" does")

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
        self.assertRegex(part, r"window\.location\.href = silent;\s+return;\s+\}\s+if \(byItself\) \{ setOauthLoading\(false\); return; \}")
        self.assertLess(part.index('if (byItself) {'), part.index("type:'authorize'"))
        self.assertIn('if (isMobileHandoff || (inFrame() && !isAddAccountMode)) {', LOGIN)

    def test_without_a_sign_in_mail_goes_back_to_its_button_and_tells_the_desk(self):
        part = CALLBACK[CALLBACK.index('if (needsPerson(errorParam)) {'):]
        self.assertLess(CALLBACK.index('if (needsPerson(errorParam)) {'), CALLBACK.index('if (errorParam) {'))
        self.assertIn("if (errorParam === 'login_required') window.parent.postMessage(", part[:200], 'only when nobody is signed in')
        self.assertRegex(part[:500], re.compile(r"type: 'login_required' \}, 'https://erp\.example\.com'\);.*/login`", re.S))


class MailKeepsWhatIsWritten(unittest.TestCase):
    def test_every_composer_saves_and_nobody_waits_for_ever(self):
        lib = (MAIL / 'lib/cloud-session.ts').read_text(encoding='utf-8')
        run({'session.ts': lib}, '''
const hears = {}; let quiet = 0;
globalThis.window = { dispatchEvent: e => (hears[e.type] || []).forEach(f => f(e)), addEventListener: (t, f, c) => { assert.equal(c, true); (hears[t] ||= []).push(f); } };
const { keepDrafts, markRemoteCleanup } = await import('./session.ts');
await keepDrafts(50);
let saved = 0; hears['cloud:keep'] = [e => e.detail.push(new Promise(r => setTimeout(() => { saved++; r(null); }, 20))), e => e.detail.push(Promise.reject(new Error('no')))];
await keepDrafts(500); assert.equal(saved, 1);
hears['cloud:keep'] = [e => e.detail.push(new Promise(() => {}))]; await keepDrafts(30);
markRemoteCleanup(); hears.beforeunload[0]({ stopImmediatePropagation: () => { quiet++; } }); assert.equal(quiet, 1);
''')
        composer = (MAIL / 'components/email/email-composer.tsx').read_text(encoding='utf-8')
        self.assertIn("window.addEventListener('cloud:keep', keep);", composer)
        guard = (MAIL / 'components/cloud-session-guard.tsx').read_text(encoding='utf-8')
        self.assertRegex(guard, r"e\.data\.type === 'keep'\) \{[^}]*void keepDrafts\(\)\.then\(\(\) => window\.parent\.postMessage\(\{ source: 'cloud-session', type: 'kept' \}, DESK\)\);")
        self.assertIn('void keepDrafts().then(() => useAuthStore.getState().logoutAll({endProviderSession:false,keepLocalData:true}));', guard)

    def test_drive_and_the_dms_ask_nothing_when_nobody_clicked(self):
        for path in ('integrations/drive/workspace.js', 'integrations/dms/cloud_session/session.js'):
            text = (ROOT / path).read_text(encoding='utf-8')
            self.assertIn("if(!initiated){addEventListener('beforeunload',e=>e.stopImmediatePropagation(),true);for(const f of document.querySelectorAll('iframe'))f.remove();}location.replace(", text, path)


class TheAccounts(unittest.TestCase):
    def test_only_known_names_are_compared(self):
        from erpnext_drive_integrations.portal.own_accounts import names
        self.assertEqual(names('arao', 'office', ['asha.rao@example.net'], 'asha.r', 'asha.rao@example.net'),
                         {'drive': ['arao', 'asha.rao@example.net'], 'dms': ['arao', 'asha.rao@example.net'],
                          'mail': ['office', 'asha.rao@example.net'], 'chat': ['asha.r']}, 'the DMS names its people by their address')
        self.assertEqual(names(), {})
        self.assertEqual(names(mailboxes=['a@example.net'], address='a@example.net'), {}, 'a guess is not compared')

    def test_the_mail_login_is_the_sign_in_service_s_or_unknown(self):
        import sys
        import types
        from unittest import mock
        from erpnext_drive_integrations.custom_hr import mail_reach
        user = 'asha@example.net'
        for conf, said, want in (({'cloud_signup_authentik': {}}, 'office', 'office'), ({'cloud_signup_authentik': {}}, None, None), ({'cloud_signup_authentik': {}}, '', None),
                                 ({}, None, user), ({'cloud_mail_logins': {user: 'asha'}}, None, 'asha')):
            with mock.patch.dict(sys.modules, {'frappe': types.SimpleNamespace(conf=conf)}), mock.patch.object(mail_reach, 'signin_login', lambda u: said):
                self.assertEqual(mail_reach.login_of(user), want, (conf, said))

    def test_mail_tells_the_login_and_never_a_second_account(self):
        run({'session.ts': (MAIL / 'lib/cloud-session.ts').read_text(encoding='utf-8')}, '''
import { accountForDesk } from './session.ts';
const client = { username: 'alias@example.net', getSessionUsername: () => 'asha@example.net' };
assert.equal(accountForDesk(client, { providerSession: true }, 1), 'asha@example.net', 'an alias as first sender changes nothing');
assert.equal(accountForDesk(client, { providerSession: true }, 2), 'asha@example.net');
assert.equal(accountForDesk({ getSessionUsername: () => 'site@example.net' }, { providerSession: false }, 2), '', 'a second account in front');
assert.equal(accountForDesk(client, {}, 1), 'asha@example.net'); assert.equal(accountForDesk(client, {}, 2), '');
assert.equal(accountForDesk(client, undefined, 1), 'asha@example.net'); assert.equal(accountForDesk(null, { providerSession: true }, 1), '');
assert.equal(accountForDesk({ getSessionUsername() { throw new Error('not connected'); } }, { providerSession: true }, 1), ''); assert.equal(accountForDesk({}, { providerSession: true }, 1), '');
''')

    def test_each_application_says_whose_it_is(self):
        for path, word in (('integrations/drive/workspace.js', "reply('ready',{signedIn,account:signedIn?account():''});"),
                           ('integrations/dms/cloud_session/session.js', "reply('ready',{signedIn:true,account:name});"),
                           ('integrations/chat/web-module/index.js', "account: chatName(cli.getUserId()) });"),
                           ('integrations/mail/overlay/components/cloud-session-guard.tsx', "return accountForDesk(client, accounts.find(a => a.id === activeAccountId), accounts.length);")):
            self.assertIn(word, (ROOT / path).read_text(encoding='utf-8'), path)


class TheAnswerPage(unittest.TestCase):
    def test_nobody_else_frames_it(self):
        sso = (ROOT / 'erpnext_drive_integrations/portal/sso.py').read_text(encoding='utf-8')
        part = sso[sso.index('def after_request('):]
        self.assertIn('''if request.path.rstrip("/") == "/mail-signed-in":''', part)
        self.assertIn('''response.headers["Content-Security-Policy"] = "frame-ancestors 'self'"''', part)


if __name__ == '__main__':
    unittest.main()
