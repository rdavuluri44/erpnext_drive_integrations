"""The sender's upload page (P397) in a real browser of a phone's size, headless. The page is the one we ship; the calls
are answered by the test. It fails if a step, an agreed text or a sent piece is wrong."""
import os
import shutil
import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

PAGE = Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations/www/file_request.html'
CHROME = next((path for path in (shutil.which('google-chrome'), shutil.which('chromium'),
                                 r'C:\Program Files\Google\Chrome\Application\chrome.exe') if path and os.path.exists(path)), None)
SITE = 'https://erp.example.com'


@unittest.skipUnless(CHROME and sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        play = sync_playwright().start()
        cls.addClassCleanup(play.stop)
        cls.browser = play.chromium.launch(executable_path=CHROME, headless=True)
        cls.addClassCleanup(cls.browser.close)

    def open(self, answers, fragment='#secret'):
        """The page; `answers`: method -> the answers in turn (the last one stays)."""
        self.calls = []
        page = self.browser.new_page(viewport={'width': 360, 'height': 640}, has_touch=True, is_mobile=True)
        self.addCleanup(page.close)

        def reply(route):
            url = route.request.url
            if url.startswith(f'{SITE}/api/method/'):
                method = url.rpartition('.')[2]
                body = (route.request.post_data_buffer or b'').decode('latin-1')
                self.calls.append((method, body, route.request.headers))
                turn = answers[method]
                answer = turn.pop(0) if len(turn) > 1 else turn[0]
                return route.fulfill(json={'message': answer})
            if url.startswith(f'{SITE}/file-request'):
                return route.fulfill(content_type='text/html', body=PAGE.read_text(encoding='utf-8'))
            return route.abort()
        page.route('**/*', reply)
        page.goto(f'{SITE}/file-request{fragment}')
        return page

    def sees(self, page, text):
        page.get_by_text(text, exact=True).wait_for(state='visible', timeout=5000)

    def pick(self, page, name='Plan.pdf', content=b'0123456789'):
        with page.expect_file_chooser() as chooser:
            page.locator('#choose').click()
        chooser.value.set_files({'name': name, 'mimeType': 'application/pdf', 'buffer': content})

    RIGHT = {'ok': True, 'ticket': 't1', 'person': 'Ravi <b>', 'max_mb': 1, 'part_bytes': 4}

    def test_from_the_code_to_the_end(self):
        page = self.open({'open_link': [{'ok': True}], 'confirm': [{'ok': False, 'code': 'wrong_code'}, self.RIGHT],
                          'part': [{'ok': True, 'have': 4}, {'ok': True, 'have': 8}, {'ok': True, 'have': 10}],
                          'finish': [{'ok': False, 'code': 'refused_kind'}, {'ok': True}]})
        self.sees(page, 'We sent a code to your mail address. Enter it here.')
        self.assertFalse(page.locator('#choose').is_visible())
        page.fill('#typed', '111111')
        page.get_by_role('button', name='Continue').click()
        self.sees(page, 'This code is not right. Try again.')
        page.fill('#typed', '123456')
        page.keyboard.press('Enter')
        self.sees(page, 'Choose the file to send to Ravi <b>.')
        self.pick(page)
        self.sees(page, 'We do not accept this kind of file.')
        self.assertEqual([m for m, *_ in self.calls], ['open_link', 'confirm', 'confirm'] + ['part'] * 3 + ['finish'])
        pieces = [body for method, body, _ in self.calls if method == 'part']
        self.assertTrue('0123' in pieces[0] and '4567' in pieces[1] and '89' in pieces[2])
        self.pick(page, 'Big.pdf', b'x' * (1024 * 1024 + 1))
        self.sees(page, 'This file is too big. The limit is 1 MB.')
        page.get_by_role('button', name='Choose another file').wait_for()
        self.pick(page, content=b'0123')
        self.sees(page, 'Your file was sent. You can close this page.')
        self.assertFalse(page.locator('#choose').is_visible())
        self.assertTrue(all('cookie' not in headers for _, _, headers in self.calls))
        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 360)

    def test_links_that_take_nothing(self):
        for answer, text in (({'ok': False, 'code': 'link_ended', 'person': 'Ravi'}, 'This link has ended. Please write to Ravi.'),
                             ({'ok': False, 'code': 'link_not_found'}, 'This link has ended.'),
                             ({'ok': False, 'code': 'link_used', 'person': 'Ravi'}, 'Your file was sent. You can close this page.')):
            page = self.open({'open_link': [answer]})
            self.sees(page, text)
            self.assertFalse(page.locator('button:visible, input:visible').count())
        page = self.open({}, fragment='')
        self.sees(page, 'This link has ended.')
        self.assertEqual(self.calls, [])


if __name__ == '__main__':
    unittest.main()
