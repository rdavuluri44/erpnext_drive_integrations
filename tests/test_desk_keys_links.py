"""The Desk: the person's menu, links in the running Desk and unsaved work (see test_desk_keys.py).
Written with AI assistance.
"""
import json
import re
import unittest

from tests import desk_keys_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_keys_page import ROOT


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def test_lock_in_the_menu_and_when_it_did_not_work(self):
        page = self.desk()
        page.click('#ph-user')
        self.assertEqual(page.locator('#ph-user-menu .ph-row:visible').all_inner_texts(), ['About', 'Shortcuts', 'Lock', 'Sign out'])
        page.evaluate('LOCKS=false')
        page.click('#ph-lock')
        self.assertEqual(page.locator('#ph-say-text').inner_text(), 'It did not work. The screen is not locked. Try again.')
        self.assertIn('polygon', page.evaluate("getComputedStyle(document.getElementById('ph-say-text'),'::before').clipPath"), 'the warning sign')
        self.assertRegex(page.locator('#ph-say').aria_snapshot(), r'Warning\W+It did not work')
        page.keyboard.press('Enter')
        self.assertFalse(page.locator('#ph-say').is_visible())
        old = self.desk(first='window.CAN=[];')
        old.click('#ph-user')
        self.assertEqual(old.locator('#ph-user-menu .ph-row:visible').all_inner_texts(), ['About', 'Shortcuts', 'Sign out'])

    def test_switch_off_on_a_thin_client(self):
        page = self.thin()
        page.click('#ph-user')
        self.assertEqual(page.locator('#ph-user-menu .ph-row:visible').all_inner_texts(), ['About', 'Shortcuts', 'Lock', 'Sign out', 'Switch off'])
        asked = lambda: [m['type'] for m in page.evaluate('SENT') if m['type'].endswith('-ask')]
        self.frame(page, 'mail.example').evaluate("document.title='dirty'")

        def off(answer=''):
            page.evaluate("document.getElementById('ph-switch-off').click()")
            for _ in range(20):
                page.clock.run_for(100)
                page.wait_for_timeout(10)
        off()
        self.assertEqual(page.locator('#ph-off-text').inner_text(), 'You have unsaved work in Mail. If you switch off now, it will be lost.')
        self.assertEqual(page.locator('#ph-off button').all_inner_texts(), ['Keep working', 'Switch off anyway'])
        page.keyboard.press('Enter')
        self.assertEqual(asked(), [], 'Keep working is the first choice')
        off()
        page.keyboard.press('Escape')
        self.assertEqual(asked(), [])
        for code, text in (('busy', 'The thin client is installing something. Try again in a few minutes.'),
                           ('other-desk-signed-in', 'Someone else is still signed in on this thin client. It was not switched off.'),
                           *((c, 'It did not work. The thin client is still on. Try again.') for c in ('failed', 'kept-on', 'not-signed-in'))):
            page.evaluate("c=>{ANSWERS={'switch-off':{ok:false,error:c}}}", code)
            off()
            page.click('#ph-off button[value=leave]')
            page.wait_for_timeout(50)
            self.assertEqual(page.locator('#ph-say-text').inner_text(), text)
            page.click('#ph-say button')
        page.evaluate("ANSWERS={'switch-off':{ok:true},lock:{ok:true}}")
        page.evaluate("document.getElementById('ph-lock').click()")
        page.wait_for_timeout(50)
        self.assertEqual(asked()[-1:], ['thinclient-lock-ask'])
        self.assertFalse(page.locator('#ph-say').is_visible())
        # an answer to another question, or from an application's page, is not taken; still signed in
        page.evaluate("ANSWERS={}")
        off()
        page.click('#ph-off button[value=leave]')
        page.wait_for_timeout(50)
        ident = page.evaluate('SENT').pop()['id']
        page.evaluate("postMessage({type:'thinclient-switch-off',id:'h0',ok:true},location.origin)")
        self.frame(page, 'mail.example').evaluate("i=>top.postMessage({type:'thinclient-switch-off',id:i,ok:true},'*')", ident)
        self.settle(page, 3000)
        signed_out = lambda: any('finish_logout' in a[1] for a in self.asked)
        self.assertFalse(signed_out())
        # yes: the Desk signs out by itself, and does not ask about the unsaved work a second time
        page.evaluate("i=>postMessage({type:'thinclient-switch-off',id:i,ok:true},location.origin)", ident)
        page.wait_for_timeout(50)
        self.assertFalse(page.locator('#ph-leave').is_visible())
        self.run_on(page, 3000)
        page.wait_for_timeout(200)
        self.assertTrue(signed_out())

    def test_a_link_opens_in_the_running_desk_and_replaces_nothing_unsaved(self):
        page = self.desk()
        page.evaluate("window.MARK=1;document.querySelector('[data-app-id=erpnext]').click()")
        self.settle(page, 2000)
        erp = self.frame(page, '/desk/setup/home')
        loaded = erp.evaluate('LOADED')
        page.evaluate("document.querySelector('[data-app-id=drive]').click();ON['open-link']({path:'/desk/task/T-1'})")
        self.settle(page)
        self.assertEqual((self.at(page), erp.evaluate('location.pathname'), erp.evaluate('ROUTED')), ('#erpnext', '/desk/task/T-1', ['/desk/task/T-1']))
        erp.evaluate('DIRTY=true')
        page.evaluate("ON['open-link']({path:'/desk/task/T-2'});ON['open-link']({path:'/desk/../api/method/x'})")
        self.settle(page, 8000)
        self.assertEqual(erp.evaluate('location.pathname'), '/desk/task/T-1')
        erp.evaluate('DIRTY=false')
        self.settle(page, 3000)
        self.assertEqual((erp.evaluate('location.pathname'), erp.evaluate('LOADED')), ('/desk/task/T-2', loaded))
        # a file opens beside, in a tab of its own; another site's page is told where to go
        page.evaluate("ON['open-link']({site:'drive',path:'/external-onlyoffice/personal/a/x.xlsx?fileId=f1'})")
        self.settle(page)
        self.assertEqual(page.locator('#ph-filetabs [role=tab]').all_inner_texts(), ['Drive', 'x.xlsx'])
        page.evaluate("ON['open-link']({site:'mail',path:'/mail/message/1'})")
        self.settle(page)
        self.assertEqual((self.at(page), self.frame(page, 'mail.example').evaluate('OPENED')), ('#mail', '/mail/message/1'))
        self.assertEqual(page.evaluate('MARK'), 1, 'the Desk was never loaded again')

    def test_a_link_from_one_of_our_sites_to_another(self):
        page = self.desk()
        page.evaluate("window.MARK=1;document.querySelector('[data-status=mail]').click()")
        self.settle(page, 2000)
        drive, mail = 'https://drive.example.com', 'https://mail.example.com'
        link = lambda site, path: (page.evaluate("d=>ON['open-link'](d)", {'site': site, 'path': path}), self.settle(page, 2000))
        tabs = lambda: page.locator('#ph-filetabs [role=tab]').all_inner_texts()
        link(drive, '/external-onlyoffice/personal/a/x.xlsx?fileId=f1')
        link(drive, '/vault/external-onlyoffice/personal/a/y.docx?fileId=f2')
        self.assertEqual((self.at(page), tabs()), ('#drive', ['Drive', 'x.xlsx', 'y.docx']))
        link(mail, '/mail/folder/inbox/message/1')
        self.assertEqual((self.at(page), self.frame(page, 'mail.example').evaluate('OPENED')), ('#mail', '/mail/folder/inbox/message/1'))
        # Drive's own link to a file: Drive's page for browsing opens it, the open files stay
        link(drive, '/f/123')
        browsing = [f for f in page.frames if f.name == 'place-holder-drive']
        self.assertEqual((self.at(page), len(browsing), tabs()), ('#drive', 1, ['Drive', 'x.xlsx', 'y.docx']))
        self.assertTrue(browsing[0].url.endswith('/f/123') or browsing[0].evaluate('window.OPENED') == '/f/123')
        for site, path in (('https://other.example.com', '/x'), ('http://mail.example.com', '/mail/x'), (mail + ':443', '/mail/x')):
            link(site, path)
            self.assertEqual(self.at(page), '#drive', site)
        self.assertEqual(page.evaluate('MARK'), 1)
        page = self.thin()       # the thin client's message may carry the same
        page.evaluate("s=>postMessage({source:'thinclient',type:'open-link',site:s,path:'/mail/folder/inbox/message/2'},location.origin)", mail)
        page.evaluate("postMessage({source:'thinclient',type:'open-link',site:'https://other.example.com',path:'/x'},location.origin)")
        self.settle(page, 2000)
        self.assertEqual(([m['ok'] for m in page.evaluate('SENT') if m['type'] == 'open-link'], self.at(page)), ([True, False], '#mail'))

    def test_a_file_waits_for_room(self):
        page = self.desk()
        for i in range(5):
            page.evaluate("i=>ON['open-link']({site:'drive',path:'/external-onlyoffice/personal/a/x'+i+'.xlsx?fileId=f'+i})", i)
        self.settle(page, 3000)
        tabs = lambda: page.locator('#ph-filetabs [role=tab]').all_inner_texts()
        self.assertEqual(tabs(), ['Drive', 'x0.xlsx', 'x1.xlsx', 'x2.xlsx', 'x3.xlsx'])
        page.locator('#ph-filetabs [aria-label="Close x1.xlsx"]').click()
        self.settle(page, 3000)
        self.assertEqual(tabs(), ['Drive', 'x0.xlsx', 'x2.xlsx', 'x3.xlsx', 'x4.xlsx'])

    def test_a_link_from_the_thin_client(self):
        page = self.thin()
        sent = lambda kind: [m for m in page.evaluate('SENT') if m['type'] == kind]
        self.assertEqual(sent('hello'), [{'source': 'desk', 'type': 'hello', 'can': ['open-link', 'blocked', 'upload-off', 'download-off', 'uploaded', 'download', 'keys-1228', 'over-1228', 'tab-keys-1228', 'key-taken']}])
        page.evaluate("postMessage({source:'thinclient',type:'hello'},location.origin);postMessage({source:'thinclient',type:'open-link',path:'/desk/task/T-9'},location.origin);postMessage({source:'thinclient',type:'open-link',path:'/api/x'},location.origin)")
        self.settle(page)
        self.assertEqual(len(sent('hello')), 2)
        self.assertEqual([m['ok'] for m in sent('open-link')], [True, False])
        self.assertEqual(self.at(page), '#erpnext')
        # a message from an application's page is not taken
        self.frame(page, 'mail.example').evaluate("top.postMessage({source:'thinclient',type:'open-link',path:'/desk/x'},'*')")
        self.settle(page)
        self.assertEqual(len(sent('open-link')), 2)

    def test_the_thin_client_is_answered_before_unsaved_work_is_asked_about(self):
        # it loads the Desk again after 2 seconds without an answer, which would lose the work
        page = self.thin()
        page.evaluate("window.MARK=1;document.querySelector('[data-app-id=erpnext]').click()")
        self.settle(page, 2000)
        erp = self.frame(page, '/desk/setup/home')
        erp.evaluate('DIRTY=true')
        sent = lambda: [m['ok'] for m in page.evaluate('SENT') if m['type'] == 'open-link']
        page.evaluate("postMessage({source:'thinclient',type:'open-link',path:'/desk/task/T-9'},location.origin)")
        page.wait_for_timeout(50)     # the page's own clock stands still: the pages were not asked yet
        self.assertEqual((sent(), erp.evaluate('location.pathname')), ([True], '/desk/setup/home'))
        self.settle(page, 8000)
        self.assertEqual((sent(), erp.evaluate('location.pathname')), ([True], '/desk/setup/home'))
        # the same with the sign-out question open
        page.evaluate("document.getElementById('ph-signout').click()")
        self.settle(page, 2000)
        self.assertTrue(page.is_visible('#ph-leave'))
        page.evaluate("postMessage({source:'thinclient',type:'open-link',path:'/desk/task/T-10'},location.origin)")
        page.wait_for_timeout(50)
        self.assertEqual(sent(), [True, True])
        page.click('#ph-leave button[value=stay]')
        erp.evaluate('DIRTY=false')
        self.settle(page, 3000)
        self.assertEqual((erp.evaluate('location.pathname'), page.evaluate('MARK')), ('/desk/task/T-10', 1))

    def test_a_link_to_the_desk_itself_never_loads_it_again(self):
        page = self.thin()
        page.evaluate("window.MARK=1;document.querySelector('[data-app-id=erpnext]').click()")
        self.settle(page, 2000)
        erp = self.frame(page, '/desk/setup/home')
        page.evaluate("document.querySelector('[data-status=mail]').click()")
        self.settle(page)
        ok = lambda: [m['ok'] for m in page.evaluate('SENT') if m['type'] == 'open-link']

        def link(path):
            page.evaluate("p=>postMessage({source:'thinclient',type:'open-link',path:p},location.origin)", path)
            page.wait_for_timeout(50)
            self.assertTrue(ok()[-1], path)
            self.settle(page)
            return self.at(page), erp.evaluate('location.pathname')
        # to the front as it is; a place it names that is not ours opens nothing
        for path in ('/', '/place_holder', '/#open:/api/method/x', '/?open=/desk/../api/x', '/place_holder#nothing', '/#open:https://evil.example/'):
            self.assertEqual(link(path), ('#mail', '/desk/setup/home'), path)
        self.assertEqual(link('/?open=/desk/task/T-1'), ('#erpnext', '/desk/task/T-1'))
        self.assertEqual(link('/place_holder#mail')[0], '#mail')
        self.assertEqual(link('/place_holder#open:/desk/task/T-2'), ('#erpnext', '/desk/task/T-2'))
        erp.evaluate('DIRTY=true')
        self.assertEqual(link('/#open:/desk/task/T-3')[1], '/desk/task/T-2', 'waits for the unsaved work')
        for path in ('/login', '/place_holder/x', '//evil.example/', '/\\\\evil.example', '/api/x'):
            page.evaluate("p=>postMessage({source:'thinclient',type:'open-link',path:p},location.origin)", path)
            page.wait_for_timeout(50)
            self.assertFalse(ok()[-1], path)
        self.assertEqual(page.evaluate('MARK'), 1)
        # the Windows client's event goes the same way
        page = self.desk()
        page.evaluate("window.MARK=1;ON['open-link']({path:'/place_holder?open=/desk/task/T-5'})")
        self.settle(page, 2000)
        self.assertEqual((self.at(page), page.evaluate('MARK')), ('#erpnext', 1))

    def test_unsaved_work_in_a_file_tab_and_in_an_admin_tab_is_named(self):
        page = self.thin()
        ask = 'You have unsaved work in %s. If you sign out now, it will be lost.'
        off = 'You have unsaved work in %s. If you switch off now, it will be lost.'
        link = lambda path: page.evaluate("p=>postMessage({source:'thinclient',type:'open-link',path:p},location.origin)", path)
        link('/#drive:/external-onlyoffice/personal/a/x.xlsx?fileId=f1')
        self.settle(page, 2000)
        page.evaluate("document.querySelector('[data-app-id=admin]').click()")
        self.settle(page, 2000)
        page.get_by_role('tab', name='Devices').click()
        self.settle(page, 2000)
        file, devices = self.frame(page, 'x.xlsx'), self.frame(page, '/private-network')
        says = "s=>tell({type:'file',open:true,path:'/external-onlyoffice/personal/a/x.xlsx?fileId=f1',at:'',saving:s})"
        file.evaluate(says, False)
        page.evaluate("document.querySelector('[data-status=mail]').click()")     # neither is in front
        self.settle(page)
        file.evaluate('DIRTY=true')
        self.assertEqual((self.question(page), self.question(page, True)), (ask % 'Drive', off % 'Drive'))
        devices.evaluate('cur_frm=null;cloudUnsaved=()=>true')
        self.assertEqual(sorted(re.search('in (.*?)[.]', self.question(page))[1].split(', ')), ['Admin', 'Drive'])
        file.evaluate('DIRTY=false')
        self.assertEqual((self.question(page), self.question(page, True)), (ask % 'Admin', off % 'Admin'))
        devices.evaluate("cloudUnsaved=()=>{throw new Error('x')};0")
        self.assertEqual(self.question(page), ask % 'Admin', 'a page that cannot say counts as unsaved')
        devices.evaluate('cloudUnsaved=()=>false')
        file.evaluate(says, True)
        self.assertEqual(self.question(page), ask % 'Drive', 'changes on their way to the server')
        file.evaluate(says, False)
        file.evaluate('SILENT=true')
        self.assertEqual((self.question(page), self.question(page, True)), (ask % 'Drive', off % 'Drive'), 'an open file that does not answer')
        self.assertFalse(any('finish_logout' in a[1] for a in self.asked))
        file.evaluate('SILENT=false')
        self.assertEqual(self.question(page), '')
        self.settle(page, 3000)
        self.assertTrue(any('finish_logout' in a[1] for a in self.asked), 'nothing unsaved: signed out without a question')

    def test_the_windows_client_is_told_about_the_tabs_too(self):
        page = self.desk()
        page.evaluate("ON['open-link']({site:'drive',path:'/external-onlyoffice/personal/a/x.xlsx?fileId=f1'})")
        self.settle(page, 2000)
        file = self.frame(page, 'x.xlsx')
        file.evaluate("tell({type:'file',open:true,path:'/external-onlyoffice/personal/a/x.xlsx?fileId=f1',at:'',saving:false});SILENT=true")
        self.settle(page, 8000)
        self.assertEqual(self.said(page, 'unsaved')[-1], [['Drive']])
        file.evaluate('SILENT=false')
        self.settle(page, 8000)
        self.assertEqual(self.said(page, 'unsaved')[-1], [[]])

    def test_admins_pages_say_whether_something_is_not_saved(self):
        context = self.browser.new_context()
        self.addCleanup(context.close)
        for name, (body, answer, fields) in self.ADMIN_PAGES.items():
            page = context.new_page()
            script = (ROOT / 'erpnext_drive_integrations/public' / name).read_text(encoding='utf-8')
            html = '<!doctype html>' + body + '<script>' + script + '</script>'

            def reply(route, html=html, answer=answer):
                if '/api/' in route.request.url:
                    route.fulfill(status=200, content_type='application/json', body=json.dumps(answer))
                else:
                    route.fulfill(status=200, content_type='text/html; charset=utf-8', body=html)
            page.route('**/*', lambda route, _request, reply=reply: reply(route))
            page.goto('https://erp.example.com/x')
            page.wait_for_timeout(200)
            unsaved = lambda: page.evaluate('cloudUnsaved()')
            self.assertIs(unsaved(), False, name)
            for field in fields:
                page.fill(field, 'abc')
                self.assertIs(unsaved(), True, (name, field))
                page.fill(field, '')
                self.assertIs(unsaved(), False, (name, field))
            if 'web_sites' in name:
                page.click('text=Camera and microphone')
                self.assertIs(unsaved(), True, 'a tick')
                page.click('text=Camera and microphone')
                self.assertIs(unsaved(), False)
                page.click('.ws-sub + td + td button')
                self.assertIs(unsaved(), True, 'an address taken away')
                page.click('#ws-save')
                page.wait_for_timeout(100)
                self.assertIs(unsaved(), False, 'saved')
            page.close()

    def test_a_page_that_is_not_allowed(self):
        page = self.thin()
        # not from an application's page
        self.frame(page, 'mail.example').evaluate("top." + self.BLOCKED % "'*'")
        self.settle(page)
        self.assertFalse(page.is_visible('#ph-say'))
        page.evaluate(self.BLOCKED % 'location.origin')
        self.settle(page)
        self.assertEqual(page.inner_text('#ph-notice-text'), 'This site is not allowed.')
        page.keyboard.press('Enter')
        self.assertFalse(page.is_visible('#ph-say'))

    def test_the_windows_client_has_no_such_message(self):
        page = self.desk()
        page.evaluate(self.BLOCKED % 'location.origin')
        self.settle(page)
        self.assertFalse(page.is_visible('#ph-say'))


if __name__ == '__main__':
    unittest.main()
