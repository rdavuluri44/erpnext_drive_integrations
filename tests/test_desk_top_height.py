"""The Desk on a thin client tells the height of its top row also while the Browser is not shown (POST /web/top).
Written with AI assistance.
"""
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_notices_page import THIN_WEB

TOPS = 'WEBNOW.tops||[]'
HEIGHT = "h=>{document.getElementById('ph-top').style.height=h+'px';}"


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def thin(self, more=''):
        page = self.base(client=False, query='?thinclient=1', first=THIN_WEB + more)
        self.run_on(page, 1000)
        return page

    def now(self, page):
        return page.evaluate("Math.ceil(document.getElementById('ph-top').getBoundingClientRect().bottom*devicePixelRatio)")

    def test_told_once_and_the_browser_stays_as_it_is(self):
        page = self.thin()
        first = self.now(page)
        self.assertGreaterEqual(first, 24)
        self.assertEqual(page.evaluate(TOPS), [first])
        page.evaluate("dispatchEvent(new Event('resize'));dispatchEvent(new Event('thinclient-web-token'))")
        self.run_on(page, 10000)
        self.assertEqual(page.evaluate(TOPS), [first], 'the same number is not sent again')
        page.evaluate(HEIGHT, 84)
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(TOPS), [first, 84], 'the row grew')
        self.assertEqual((page.evaluate('WEBNOW.said||[]'), page.evaluate('WEBNOW.shown'), page.evaluate(self.FRONT)[0]), ([], False, False))

    def test_a_zoom_counts_and_many_changes_are_one_call_a_second(self):
        page = self.thin()
        first = self.now(page)
        self.run_on(page, 2000)
        page.evaluate("Object.defineProperty(window,'devicePixelRatio',{value:1.5,configurable:true});dispatchEvent(new Event('resize'))")
        self.run_on(page, 2000)
        zoomed = self.now(page)
        self.assertGreater(zoomed, first)
        self.assertEqual(page.evaluate(TOPS), [first, zoomed])
        for height in (60, 62, 64, 66):     # the page's clock stands still meanwhile
            page.evaluate(HEIGHT, height)
            page.wait_for_timeout(60)
        self.assertEqual(page.evaluate(TOPS), [first, zoomed, 90])
        self.run_on(page, 3000)
        self.assertEqual(page.evaluate(TOPS), [first, zoomed, 90, 99], 'then only the last one')

    def test_again_after_a_lost_connection(self):
        page = self.thin('WEBNOW.top=0;')
        first = self.now(page)
        tries = len(page.evaluate(TOPS))        # a busy computer's clock ran on while the page loaded
        self.assertGreater(tries, 0)
        self.run_on(page, 5000)
        self.assertEqual(page.evaluate(TOPS), [first] * (tries + 1), 'again after five seconds')
        page.evaluate('WEBNOW.top=200')
        self.run_on(page, 20000)
        self.assertEqual(page.evaluate(TOPS), [first] * (tries + 2), 'until it was heard')
        self.assertFalse(page.locator('#ph-notice').is_visible())

    def test_an_older_thin_client_is_asked_once_and_nothing_is_said(self):
        for status in (404, 400, 500):
            page = self.thin('WEBNOW.top=%d;' % status)
            page.evaluate(HEIGHT, 84)
            self.run_on(page, 20000)
            self.assertEqual(len(page.evaluate(TOPS)), 1, status)
            self.assertFalse(page.locator('#ph-notice').is_visible())
            self.assertTrue(page.locator('#ph-web').is_visible(), 'the Browser works as before')
            page.close()

    def test_a_height_it_would_refuse_is_not_sent(self):
        page = self.thin()
        first = self.now(page)
        for height in (0, 23, 401):
            page.evaluate(HEIGHT, height)
            page.evaluate("document.getElementById('ph-top').style.border='0'")
            self.run_on(page, 2000)
        page.evaluate(HEIGHT, 84)
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(TOPS), [first, 84])

    def test_it_waits_for_the_token(self):
        page = self.thin('delete window.thinclientWebToken;')
        self.run_on(page, 8000)
        self.assertEqual(page.evaluate(TOPS), [])
        page.evaluate("window.thinclientWebToken='t';dispatchEvent(new Event('thinclient-web-token'))")
        self.run_on(page, 1000)
        self.assertEqual(page.evaluate(TOPS), [self.now(page)])

    def test_never_from_the_windows_client_or_another_browser(self):
        self.answers('web_sites_api.sites', {'sites': [shared.SITE]})
        for page in (self.client(), self.base(client=False, first=THIN_WEB)):
            page.evaluate(HEIGHT, 84)
            page.evaluate("dispatchEvent(new Event('resize'))")
            self.run_on(page, 5000)
            self.assertEqual([url for _, url, *_ in self.asked if '/web/top' in url], [])
            self.assertEqual(page.evaluate("typeof WEBNOW==='object'&&WEBNOW.tops||[]"), [])


if __name__ == '__main__':
    unittest.main()
