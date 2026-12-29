"""The recipient's link page (`www/file_link.html`) in a real browser, headless, with the real calls of `file_links.public` behind
it on the small Frappe of `test_file_links`.

Mail scanners open a link before the person does, some with a real browser. These checks fail if opening the page takes the first
browser's place, from whatever address and however often, or if the right person cannot get in after a scanner pressed the button.
"""
import json
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_file_links as links  # noqa: E402
from test_file_request_page import CHROME, SITE, sync_playwright  # noqa: E402

from erpnext_drive_integrations.file_links import public, rules, telegram_links  # noqa: E402

PAGE = Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations/www/file_link.html'
SCANNERS, PERSON = ('198.51.100.21', '198.51.100.22'), '203.0.113.9'


@unittest.skipUnless(CHROME and sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(links.Site):
    @classmethod
    def setUpClass(cls):
        play = sync_playwright().start()
        cls.addClassCleanup(play.stop)
        cls.chrome = play.chromium.launch(executable_path=CHROME, headless=True)
        cls.addClassCleanup(cls.chrome.close)

    def setUp(self):
        super().setUp()
        self.made = links.make(recipient_email=links.RECIPIENT)
        self.token, self.calls, self.signed_in = links.token_of(self.made), [], {'status': 403, 'json': {}}

    def row(self):
        return links.base.TABLES[rules.DOCTYPE][self.made['link']]

    def visit(self, address):
        """The page as somebody new opens it from this address: their own browser, with nothing kept."""
        own = self.chrome.new_context(accept_downloads=True)
        self.addCleanup(own.close)
        page = own.new_page()

        def reply(route):
            url = route.request.url
            if url.startswith(f'{SITE}/file-link'):
                return route.fulfill(content_type='text/html', body=PAGE.read_text(encoding='utf-8'))
            method = url.rpartition('.')[2]
            if '.file_links.own_people.' in url:
                self.calls += ['open_sent'] if method == 'open_sent' else []
                return route.fulfill(**(self.signed_in if method == 'signed_in' else {'json': {'message': {'ok': False, 'code': 'no_access', 'message': 'Not for you.'}}}))
            if '.file_links.public.' not in url:
                return route.abort()
            links.visitor(address)
            self.calls.append(method)
            answer = getattr(public, method)(**json.loads(route.request.post_data))
            if isinstance(answer, tuple):
                return route.fulfill(content_type='application/octet-stream', body=answer[3])
            return route.fulfill(json={'message': json.loads(json.dumps(answer, default=str))})
        page.route('**/*', reply)
        page.goto(f'{SITE}/file-link#{self.token}')
        page.get_by_role('button', name='Download').wait_for(timeout=5000)
        page.wait_for_load_state('networkidle')
        return page

    def test_opening_it_twice_from_two_addresses_takes_no_place(self):
        for address in SCANNERS:
            page = self.visit(address)
            page.reload()
            page.get_by_role('button', name='Download').wait_for(timeout=5000)
        self.assertEqual(self.calls, ['look'] * 4, 'only looked')
        self.assertEqual((self.row().get('browser_digest'), self.row()['downloads_used']), (None, 0))
        page = self.visit(PERSON)
        self.assertFalse(page.locator('#typed').is_visible(), 'no code is asked')
        with page.expect_download() as found:
            page.get_by_role('button', name='Download').click()
        self.assertEqual(Path(found.value.path()).read_bytes(), links.FILES[(links.SPACE, links.PLAN)])
        self.assertTrue(self.row()['browser_digest'])

    def test_a_signed_in_colleague_never_takes_the_recipients_place(self):
        for status, body, said, calls in ((200, {'message': {'colleague': True, 'csrf_token': 'x'}}, 'Not for you.', ['look', 'open_sent']),
                                          (500, {}, 'Something went wrong. Try again in a few minutes.', ['look'])):
            self.signed_in, self.calls = {'status': status, 'json': body}, []
            page = self.visit(PERSON)
            page.get_by_role('button', name='Download').click()
            page.get_by_text(said).wait_for(timeout=5000)
            self.assertEqual(self.calls, calls)
        self.assertEqual((self.row().get('browser_digest'), self.row()['downloads_used']), (None, 0))

    def test_a_scanner_that_pressed_does_not_shut_the_person_out(self):
        page = self.visit(SCANNERS[0])
        with page.expect_download():
            page.get_by_role('button', name='Download').click()
        page = self.visit(PERSON)
        page.get_by_role('button', name='Send me the code').click()
        page.get_by_text('We sent a code to').wait_for(timeout=5000)
        self.assertEqual(links.MAILS[-1]['to'], (links.RECIPIENT,))
        page.fill('#typed', links.code_from_mail())
        with page.expect_download() as found:
            page.get_by_role('button', name='Download').click()
        self.assertEqual(Path(found.value.path()).read_bytes(), links.FILES[(links.SPACE, links.PLAN)])

    def test_a_link_from_telegram_says_where_the_code_comes_and_what_to_do_when_it_is_over(self):
        self.row().update(outside_contact='outsider-1', opens_utc=links.times.utc_now() + timedelta(minutes=10), needs_code=1,
                          recipient_email=None)
        known = mock.patch.object(telegram_links, 'bot', lambda what, *given: what == 'known')
        known.start()
        self.addCleanup(known.stop)
        with mock.patch.object(telegram_links, 'send_code', lambda doc, minutes: {'ok': True, 'sent_to': '', 'telegram': True, 'minutes': minutes}):
            page = self.visit(PERSON)
            page.get_by_text('This file needs a code. We send it to you in Telegram.').wait_for(timeout=5000)
            page.get_by_role('button', name='Send me the code').click()
            page.get_by_text('We sent a code to you in Telegram. It is valid for 10 minutes.').wait_for(timeout=5000)
        self.assertFalse(page.locator('#colleague').is_visible(), 'no other address is offered')
        self.row()['opens_utc'] = links.times.utc_now() - timedelta(seconds=1)
        page.reload()
        page.get_by_text(rules.MESSAGES['open_again']).wait_for(timeout=5000)
        self.assertFalse(page.get_by_role('button', name='Download').is_visible())


if __name__ == '__main__':
    unittest.main()
