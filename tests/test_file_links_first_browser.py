"""The first browser's rule of the link page (owner, 29 December 2026), on the small Frappe of `test_file_links`.

These checks fail if the first browser that downloads an ordinary file is asked for a code; if another browser gets it
without one, also by leaving its secret out; if only opening the page takes the first browser's place (mail scanners do
that); if a code goes to an address that is neither the recipient's nor a colleague's, or to a stranger at a public
mail provider; if a sensitive file asks for less than before; if one of our own people uses up the recipient's turn, or
anybody else gets in that way; if a link made before this rule changes; or if the browser's secret is kept in clear.
"""
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

import test_file_links as links
from test_file_links import (ACCOUNTS, FILES, MAILS, PAYSLIP, PLAN, RECIPIENT, SPACE, base, code_from_mail, events,
                             everything_kept, fake, make, set_settings, token_of, visitor)

from erpnext_drive_integrations.file_links import api, kept_files, own_people, public, rules, who_opens

FIRST, SECOND = 'A' * 43, 'B' * 43
COLLEAGUE, STRANGER = 'colleague@example.com', 'someone@elsewhere.example'
PAGE = Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations' / 'www' / 'file_link.html'


class Site(links.Site):
    def link(self, **more):
        answer = make(**dict(dict(recipient_email=RECIPIENT), **more))
        visitor()
        return answer, token_of(answer)

    def row(self, answer):
        return base.TABLES[rules.DOCTYPE][answer['link']]


class FirstBrowser(Site):
    def test_the_first_browser_downloads_without_a_code_now_and_later(self):
        answer, token = self.link()
        self.assertFalse(public.look(token, FIRST)['needs_code'])
        self.assertEqual(public.send_code(token, FIRST)['code'], 'code_not_needed')
        for _ in range(2):
            self.assertEqual(public.download(token, None, FIRST)[3], FILES[(SPACE, PLAN)])
        self.assertEqual(MAILS, [])
        self.assertFalse(public.look(token, FIRST)['needs_code'])
        self.assertNotIn(FIRST, everything_kept(), 'only a keyed hash is kept')

    def test_opening_the_page_takes_no_turn(self):
        answer, token = self.link()
        public.look(token, SECOND), public.look(token)
        self.assertIsNone(self.row(answer).get('browser_digest'))
        self.assertEqual(public.download(token, None, FIRST)[0], 'file')

    def test_another_browser_needs_the_code(self):
        answer, token = self.link()
        public.download(token, None, FIRST)
        for other in (SECOND, None, '', 'short', FIRST + 'A', 7):
            with self.subTest(other=other):
                self.assertEqual(public.download(token, None, other)['code'], 'code_needed')
                self.assertTrue(public.look(token, other)['needs_code'])
        self.assertEqual(public.send_code(token, SECOND)['sent_to'], 'v***@example.com')
        self.assertEqual(MAILS[-1]['to'], (RECIPIENT,))
        self.assertEqual(public.download(token, code_from_mail(), SECOND)[0], 'file')
        self.assertEqual(public.download(token, None, SECOND)['code'], 'code_needed', 'only the first one is remembered')
        self.assertEqual(public.download(token, None, FIRST)[0], 'file', 'and it stays the first')

    def test_a_first_download_without_a_secret_opens_nothing_for_later_ones(self):
        answer, token = self.link()
        self.assertEqual(public.download(token)[0], 'file')
        for browser in (None, FIRST):
            self.assertEqual(public.download(token, None, browser)['code'], 'code_needed')

    def test_a_download_that_failed_takes_no_turn(self):
        answer, token = self.link()
        links.DRIVE_DOWN[0] = True
        self.assertEqual(public.download(token, None, SECOND)['code'], 'drive_unavailable')
        links.DRIVE_DOWN[0] = False
        self.assertEqual(public.download(token, None, FIRST)[0], 'file')

    def test_the_kept_hash_belongs_to_one_link(self):
        one, two = self.link(), self.link()
        for answer, token in (one, two):
            public.download(token, None, FIRST)
        self.assertNotEqual(self.row(one[0])['browser_digest'], self.row(two[0])['browser_digest'])

    def test_links_from_before_and_links_without_an_address_stay_as_they_were(self):
        before = self.link()
        self.row(before[0])['first_browser'] = 0
        for answer, token in (before, self.link(recipient_email=None)):
            for browser in (FIRST, SECOND, None):
                self.assertEqual(public.download(token, None, browser)[0], 'file')
            self.assertIsNone(self.row(answer).get('browser_digest'))

    def test_wrong_codes_still_lock_and_downloads_are_still_counted(self):
        answer, token = self.link(downloads=2)
        public.download(token, None, FIRST), public.download(token, None, FIRST)
        self.assertEqual(public.download(token, None, FIRST)['code'], 'download_limit')
        answer, token = self.link()
        public.download(token, None, FIRST)
        public.send_code(token, SECOND)
        wrong = '000000' if code_from_mail() != '000000' else '111111'
        self.assertEqual([public.download(token, wrong, SECOND)['code'] for _ in range(5)][-1], 'link_locked')
        right, sent = code_from_mail(), len(MAILS)
        self.assertEqual(public.download(token, right, SECOND)['code'], 'link_locked', 'the right code comes too late')
        self.assertEqual((public.look(token, SECOND)['code'], public.send_code(token, SECOND)['code']), ('link_locked', 'link_locked'))
        self.assertEqual(len(MAILS), sent, 'no new code opens it again')
        for _ in range(2):
            self.assertEqual(public.download(token, None, FIRST)[0], 'file', 'the first browser goes on')
        self.assertEqual(public.download(token, right, SECOND)['code'], 'link_locked', 'and gives the others no new tries')

    def test_a_file_that_always_asks_locks_for_everybody(self):
        answer, token = self.link(needs_code=1)
        public.send_code(token, FIRST)
        wrong = '000000' if code_from_mail() != '000000' else '111111'
        self.assertEqual([public.download(token, wrong, FIRST)['code'] for _ in range(5)][-1], 'link_locked')
        self.assertEqual(self.row(answer)['state'], rules.LOCKED)

    def test_the_way_back_is_a_switch(self):
        set_settings(first_browser=0)
        with mock.patch.object(base.fake.db, 'get_singles_dict', lambda *a, **k: {'first_browser': '0'}, create=True):
            answer, token = self.link()
        for browser in (FIRST, SECOND, None):
            self.assertEqual(public.download(token, None, browser)[0], 'file')
        set_settings(first_browser=1)
        self.assertEqual(public.download(token, None, 'x' * 43)[0], 'file', 'a link stays as it was made')


class CodeAddress(Site):
    def taken(self, **more):
        answer, token = self.link(**more)
        public.download(token, None, FIRST)
        return answer, token

    def test_a_colleague_gets_the_code_at_their_own_address(self):
        answer, token = self.taken()
        self.assertTrue(public.look(token, SECOND)['colleagues'])
        self.assertEqual(public.send_code(token, SECOND, ' Colleague@Example.com ')['sent_to'], 'c***@example.com')
        self.assertEqual(MAILS[-1]['to'], (COLLEAGUE,))
        self.assertEqual(public.download(token, code_from_mail(), SECOND)[0], 'file')
        base.as_user(links.SUP)
        rows = api.record(answer['link'])['events']
        self.assertEqual(sorted((e['kind'], e['code_to'] or '') for e in rows if e['kind'] != 'Look'),
                         [('Code sent', COLLEAGUE), ('Download', ''), ('Download', COLLEAGUE)], 'the record says whose code it was')

    def test_nobody_else_gets_one(self):
        answer, token = self.taken()
        for address in (STRANGER, 'x@sub.example.com', 'x@notexample.com', 'not an address',
                        f'{COLLEAGUE},{STRANGER}', f'{COLLEAGUE}\nBcc: {STRANGER}'):
            with self.subTest(address=address):
                self.assertEqual(public.send_code(token, SECOND, address)['code'], 'address_not_allowed')
        self.assertEqual(MAILS, [])

    def test_a_public_mail_provider_makes_no_colleagues(self):
        answer, token = self.taken(recipient_email='anna@gmail.com')
        self.assertFalse(public.look(token, SECOND)['colleagues'])
        self.assertEqual(public.send_code(token, SECOND, 'other@gmail.com')['code'], 'address_not_allowed')
        self.assertTrue(public.send_code(token, SECOND)['ok'])
        self.assertEqual(MAILS[-1]['to'], ('anna@gmail.com',))
        set_settings(public_mail_domains='example.com')     # the admin's list is the one that counts
        self.assertEqual(public.send_code(self.taken()[1], SECOND, COLLEAGUE)['code'], 'address_not_allowed')

    def test_a_sensitive_file_asks_every_browser_and_only_at_the_recipient_s_address(self):
        answer, token = self.link(path=PAYSLIP)
        seen = public.look(token, FIRST)
        self.assertEqual((seen['needs_code'], seen['colleagues']), (True, False))
        self.assertEqual(public.send_code(token, FIRST, COLLEAGUE)['code'], 'address_not_allowed')
        public.send_code(token, FIRST)
        self.assertEqual(public.download(token, code_from_mail(), FIRST)[0], 'file')
        self.assertEqual(public.download(token, None, FIRST)['code'], 'code_needed')

    def test_the_list_of_providers_is_a_setting_with_a_default(self):
        self.assertIn('gmail.com', rules.settings_from({})['public_mail_domains'].split('\n'))
        self.assertTrue(rules.colleagues('a@firm.example', False, 'gmail.com'))
        self.assertFalse(rules.colleagues('a@mail.gmail.com', False, '@Gmail.com'), 'and what lies under it')


class OurOwnPeople(Site):
    def setUp(self):
        super().setUp()
        base.TABLES.setdefault('Employee', {})
        base.TABLES['User']['buyer@example.net'] = {'name': 'buyer@example.net', 'enabled': 1, 'user_type': 'Website User'}
        self.answer, self.token = self.link()
        self.no = {}
        rule = mock.patch.object(who_opens, 'may_open', lambda kind, name, user: self.no.get(user))     # tried in test_mail_sending
        rule.start()
        self.addCleanup(rule.stop)

    def open(self, user, token=None):
        base.as_user(user)
        return own_people.open_sent(token or self.token)

    def test_a_colleague_opens_it_without_taking_the_recipient_s_turn(self):
        for _ in range(6):      # more than the link's five downloads
            self.assertEqual(self.open(ACCOUNTS)[0], 'file')
        row = self.row(self.answer)
        self.assertEqual((row['downloads_used'], row.get('browser_digest')), (0, None))
        self.assertEqual(events(self.answer['link'])[0], ('Download', 'ok', 'Not asked'))
        visitor()
        self.assertEqual(public.download(self.token, None, FIRST)[0], 'file')

    def test_whoever_may_not_open_it_gets_that_answer_and_never_the_recipient_s_turn(self):
        for token in (self.token, self.link(path=PAYSLIP)[1]):
            for code in ('no_access', 'mailbox_unknown'):
                self.no[ACCOUNTS] = code
                self.assertEqual(self.open(ACCOUNTS, token)['code'], code)
        self.assertEqual((self.row(self.answer)['downloads_used'], self.row(self.answer).get('browser_digest')), (0, None))
        page = PAGE.read_text(encoding='utf-8')
        self.assertIn('if (!await signedIn()) { say(failed', page, 'without a clear answer nobody counts as a visitor')

    def test_a_sensitive_file_still_asks(self):
        token = self.link(path=PAYSLIP)[1]
        self.assertEqual(self.open(ACCOUNTS, token)['code'], 'code_needed')
        self.assertEqual(self.sent, [])

    def test_nobody_else_gets_in_this_way(self):
        self.assertEqual(base.code_of(lambda: self.open('buyer@example.net'))[0], 'no_access')
        self.assertEqual(base.code_of(lambda: self.open('Guest'))[0], 'not_signed_in')
        self.assertEqual(self.open(ACCOUNTS, 'C' * 43)['code'], 'link_not_found')

    def test_a_withdrawn_or_ended_link_is_over_for_them_too(self):
        self.row(self.answer)['state'] = rules.REVOKED
        self.assertEqual(self.open(ACCOUNTS)['code'], 'link_revoked')
        token = self.link()[1]
        base.NOW[0] += timedelta(days=31)
        self.assertEqual(self.open(ACCOUNTS, token)['code'], 'link_ended')

    def test_the_page_learns_who_is_signed_in(self):
        with mock.patch.object(fake, 'sessions', types.SimpleNamespace(get_csrf_token=lambda: 'csrf'), create=True):
            for user, wanted in ((ACCOUNTS, {'colleague': True, 'csrf_token': 'csrf'}),
                                 ('buyer@example.net', {'colleague': False, 'csrf_token': ''})):
                base.as_user(user)
                self.assertEqual(own_people.signed_in(), wanted)
        self.assertFalse(kept_files.colleague('Guest'))


class Page(unittest.TestCase):
    def test_the_secret_goes_only_in_a_request_body(self):
        page = PAGE.read_text(encoding='utf-8')
        self.assertIn('getRandomValues(new Uint8Array(32))', page)
        for call in ('"look", { token, browser }', '"send_code", { token, browser,', '"download", { token, code:'):
            self.assertIn(call, page)
        self.assertEqual(page.count('credentials: "omit"'), 1)
        self.assertEqual(page.count('credentials: "same-origin"'), 2, 'only the two signed-in calls bring the sign-in')
        self.assertNotIn('document.cookie', page)


if __name__ == '__main__':
    unittest.main()
