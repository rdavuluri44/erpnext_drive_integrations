"""The last-read Inbox and tasks for reading without a connection, on a thin client (P198, owner, 29 December 2026).

| Situation | What the Desk sends |
| The thin client names offline-1229 | the lines the server allows, the same as to the Windows client |
| It does not, or a plain browser | nothing, and the server is not asked for the lines |
| Its word comes after the first reading | the Inbox is read once more, once |
| Sign-out | two empty lists, and nothing after them; in the Windows client too, nothing after it |

Written with AI assistance.
"""
import unittest

from tests import desk_keys_page as shared
from tests import test_desk_windows_client as wc

LINES = [[{'title': 'Leave of a colleague', 'detail': 'Approval · Open'}], [{'title': 'Grease the crane', 'detail': 'Site 1 · 1 day late · Open'}]]
WORD = "can=>{window.thinclientInfo={tc_desk:'',tc_version:'v1.29',can};dispatchEvent(new Event('thinclient-info'));}"
LEAVES = "document.addEventListener('ph:signs-out',()=>console.log('signs-out'));"
EARLY = "if(window.top===window)window.thinclientInfo={tc_desk:'',tc_version:'v1.29',can:['offline-1229']};"


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def kept(self, page):
        return [[m['inbox'], m['tasks']] for m in page.evaluate('SENT') if m.get('type') == 'keep-offline']

    def readings(self):
        return [a[1].partition('inbox.home')[2] for a in self.asked if 'inbox.home' in a[1]]

    def open(self, first='', query='?thinclient=1'):
        return self.desk(client=False, query=query, first=shared.THIN + first)

    def test_with_the_word_from_the_start(self):
        page = self.open(EARLY)
        self.assertEqual(self.kept(page)[0], [[], []], 'a Desk that opens begins with no copy')
        self.assertEqual(self.kept(page)[-1], LINES)
        self.assertEqual(set(self.readings()), {'?offline=1'})
        self.assertEqual([m for m in page.evaluate('SENT') if m.get('type') == 'keep-offline' and set(m) != {'source', 'type', 'inbox', 'tasks'}], [])

    def test_the_word_comes_late(self):
        page = self.open()
        self.assertEqual((self.kept(page), set(self.readings())), ([], {''}))
        self.asked.clear()
        for _ in range(3):
            page.evaluate(WORD, ['lock', 'offline-1229'])
            self.settle(page)
        self.assertEqual(self.readings(), ['?offline=1'], 'read once more, once')
        self.assertEqual(self.kept(page), [[[], []], LINES])

    def test_the_word_comes_during_the_first_reading(self):
        page = self.open("if(window.top===window){const real=window.fetch;let n=0;window.fetch=(u,...a)=>String(u).includes('inbox.home')&&!n++?new Promise(d=>{window.GO=()=>d(real(u,...a));}):real(u,...a);}")
        page.evaluate(WORD, ['offline-1229'])
        self.settle(page)
        self.assertEqual(self.kept(page), [[[], []]], 'the first answer is still on its way')
        page.evaluate('GO()')
        self.settle(page, 2000)
        self.assertEqual(self.kept(page), [[[], []], LINES], 'the first answer, which was not asked for lines, sends nothing')
        self.assertEqual(self.readings(), ['', '?offline=1'])

    def test_nothing_without_the_word(self):
        page = self.open()
        page.evaluate(WORD, ['lock', 'keys-1229', 'offline'])
        self.settle(page, 125000)
        self.assertEqual((self.kept(page), set(self.readings())), ([], {''}))

    def test_nothing_in_a_plain_browser(self):
        page = self.open(query='')
        self.settle(page, 125000)
        self.assertEqual((self.kept(page), set(self.readings())), ([], {''}))

    def test_the_windows_client_gets_its_own_call_and_no_message(self):
        page = self.desk(first=shared.THIN + EARLY)
        self.assertEqual(self.said(page, 'keep')[-1], LINES)
        self.assertEqual(self.kept(page), [])

    def test_the_sign_out_clears_it_and_nothing_comes_after(self):
        page = self.open(EARLY + "if(window.top===window){const real=window.fetch;window.fetch=async(u,...a)=>{const r=await real(u,...a);if(window.HOLD&&String(u).includes('inbox.home'))await new Promise(d=>{window.GO=d;});return r;};}")
        self.assertEqual(self.kept(page)[-1], LINES)
        page.evaluate('HOLD=true')
        self.settle(page, 121000)
        page.wait_for_function('!!window.GO')
        page.evaluate("document.dispatchEvent(new CustomEvent('ph:signs-out'))")
        page.evaluate('GO()')
        self.settle(page)
        self.assertEqual(self.kept(page)[-1], [[], []])

    def test_an_answer_after_the_sign_out_is_not_handed_to_the_windows_client(self):
        page = self.desk(first="if(window.top===window){const real=window.fetch;window.fetch=async(u,...a)=>{const r=await real(u,...a);if(window.HOLD&&String(u).includes('inbox.home'))await new Promise(d=>{window.GO=d;});return r;};}")
        before = self.said(page, 'keep')
        self.assertEqual(before[-1], LINES)
        page.evaluate('HOLD=true')
        self.settle(page, 121000)
        page.wait_for_function('!!window.GO')
        page.evaluate("document.dispatchEvent(new CustomEvent('ph:signs-out'))")
        kept = self.said(page, 'keep')
        page.evaluate('GO()')
        self.settle(page)
        self.assertEqual(self.said(page, 'keep'), kept)

    def test_the_menu_says_the_sign_out(self):
        for client in (False, True):
            with self.subTest(client=client):
                page = self.desk(first=LEAVES) if client else self.open(EARLY + LEAVES)
                self.assertEqual(self.signs_out(page), ['signs-out'])

    def signs_out(self, page):
        heard = []
        page.on('console', lambda m: heard.append(m.text) if m.text == 'signs-out' else None)
        page.click('#ph-user')
        page.click('#ph-signout')
        for _ in range(40):                      # the applications have 0.45 seconds to answer about unsaved work, then the page leaves
            if heard:
                break
            page.clock.run_for(100)
            page.wait_for_timeout(10)
        return heard


if __name__ == '__main__':
    unittest.main()
