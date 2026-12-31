"""One computer session per person (P172, owner 24 December 2026: "we dont want to keep people signedin in more than
one sessions, not counting mobile client"): the real `portal.sso` and `portal.mobile` on the fake site of
`test_presence_gates` (a temporary sign-in registry), and the Desk's and the thin client's halves read from their files.

These checks fail if a newer sign-in on a computer (passkey, thin client or PC browser, or by the phone's QR code)
leaves the person's older computer signed in; if another tab of the same browser, or signing in again on it, ends
anything; if a phone, tablet or Apple sign-in, or the phone app's own sign-in, ends a computer or is ended by one; if a
browser the phone app's sign-in came from is ever ended; if another person or another site is touched; if the ended
computer is sent to the company website instead of the sign-in page, or its sign-in page lacks the agreed line, or the
line outlives the next sign-in there; if the Desk's Web window or the thin client's Work session outlive such an end;
or if the thin client's note for its next start is missing or kept after the next sign-in.
"""
import os
import re
import subprocess
import sys
import time
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402  (the fake site; imported as a module so its tests run once, there)

from erpnext_drive_integrations.custom_hr import signin_service  # noqa: E402
from erpnext_drive_integrations.portal import phone_signout, sso  # noqa: E402

fake = gates.fake
ROOT = Path(__file__).resolve().parents[1]
TEXT = "You signed in on another computer, so you were signed out here."
RFS = ROOT / 'integrations/thinclient/rootfs'


class Redirected(Exception):
    def __init__(self, url):
        super().__init__(url)
        self.url = url


class Cookies(dict):
    def get(self, key, default=''):
        return dict.get(self, key, default)


class Rule(gates.Site):
    def setUp(self):
        super().setUp()
        self.set_cookies = []
        patcher = mock.patch.object(sso, 'cookie', side_effect=lambda name, value, **kw: self.set_cookies.append(
            (name, value, kw.get('max_age'))))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.live_tokens, plain = [], fake.get_all
        patcher = mock.patch.object(fake, 'get_all', side_effect=lambda doctype, *a, **k: (
            list(self.live_tokens) if doctype == 'OAuth Bearer Token' else plain(doctype, *a, **k)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def app_token(self, raw, token='token', created=None, table='mobile_tokens', live=True):
        """The phone app's token (or code) whose sign-in came from the browser `raw`."""
        with sso.registry() as db:
            db.execute(f"INSERT INTO {table} (hash,site,client,user,browser,oidc_sid,created) VALUES (?,?,?,?,?,?,?)",
                       (sso.digest(token), 'site1', 'app-client', 'pm@x', sso.digest(raw), 'oidc', created or int(time.time())))
        if table == 'mobile_tokens' and live:
            self.live_tokens.append(token)

    def on(self, raw, claim, user='pm@x', sid='sid-1', app=False, site='site1', idp=None, way=None, more=None):
        """A verified sign-in in the browser whose cookie is `raw` (64 hex digits, or '' for a new browser)."""
        fake.local.site = site
        fake.session = gates.Bag(user=user, sid=sid)
        fake.flags.cloud_oidc_claims = {'sid': 'oidc-' + sid, 'sub': 'sub-' + user, **(
            {'unformat_device': claim} if claim is not None else {}), **({'unformat_session': idp} if idp else {}), **(more or {})}
        fake.flags.cloud_app_signin = app
        fake.flags.cloud_signin_way = way or 'app' if way or app else 'phone' if claim in ('phone', 'tablet') else 'browser'   # as sso.callback
        fake.local.request = types.SimpleNamespace(path='/api/method/x', method='GET', headers={},
                                                   cookies=Cookies({sso.BROWSER_COOKIE: raw} if raw else {}))
        fake.request = fake.local.request
        sso.on_session_creation(types.SimpleNamespace(user=user))
        fake.flags.cloud_oidc_claims = None
        fake.flags.cloud_app_signin = fake.flags.cloud_signin_way = None
        return next(value for name, value, _ in reversed(self.set_cookies) if name == sso.BROWSER_COOKIE)

    def live(self, user='pm@x', site='site1'):
        with sso.registry() as db:
            return sorted((row['device'] or 'none') for row in db.execute(
                'SELECT s.device FROM sessions s JOIN browsers b ON b.id=s.browser '
                'WHERE s.user=? AND s.site=? AND b.revoked=0', (user, site)).fetchall())

    def ended(self, raw):
        return sso.ended_by_newer_signin(sso.digest(raw))


class ANewerComputerSignIn(Rule):
    def test_a_passkey_sign_in_on_computer_b_ends_computer_a(self):
        a = self.on('', None, sid='a')
        b = self.on('', None, sid='b')
        self.assertEqual(self.live(), ['none'])
        self.assertTrue(self.ended(a))
        self.assertFalse(self.ended(b))

    def test_a_qr_sign_in_and_a_passkey_sign_in_are_both_computers(self):
        a = self.on('', None, sid='a')
        b = self.on('', 'qr', sid='b')
        self.assertTrue(self.ended(a))
        c = self.on('', None, sid='c')
        self.assertTrue(self.ended(b))
        self.assertEqual(self.live(), ['none'])
        self.assertFalse(self.ended(c))

    def test_another_tab_or_signing_in_again_on_the_same_browser_ends_nothing(self):
        a = self.on('', None, sid='a')
        self.assertEqual(self.on(a, None, sid='a2'), a)
        self.assertEqual(self.live(), ['none', 'none'])
        self.assertFalse(self.ended(a))

    def test_the_phone_a_tablet_and_an_apple_sign_in_are_not_computers(self):
        a = self.on('', None, sid='a')
        for claim in ('phone', 'tablet', 'apple'):
            self.on('', claim, sid=claim)
        self.assertFalse(self.ended(a))
        self.on('', None, sid='b')
        self.assertEqual(self.live(), ['apple', 'none', 'phone', 'tablet'])

    def test_the_phone_apps_own_sign_in_is_never_counted(self):
        a = self.on('', None, sid='a')
        app = self.on('', None, sid='app', app=True)       # an app sign-in that came without the device claim
        self.assertFalse(self.ended(a))
        self.assertEqual(self.live(), ['none', 'none'])
        self.app_token(app, 'code', table='mobile_codes')   # the app's code came from that browser sign-in
        self.on('', None, sid='b')
        self.assertTrue(self.ended(a))
        self.assertFalse(self.ended(app))

    def test_a_browser_the_app_signed_in_from_stays_while_the_app_is_signed_in(self):
        held = self.on('', None, sid='held', app=True)
        self.app_token(held)
        self.on('', None, sid='b')
        self.assertFalse(self.ended(held))
        self.live_tokens.clear()                            # revoked, by whatever revoked it
        self.on('', None, sid='c')
        self.assertTrue(self.ended(held))

    def test_a_token_that_was_signed_out_or_an_old_code_keeps_no_browser(self):
        out, old = self.on('', None, sid='out', app=True), self.on('', None, sid='old', app=True)
        self.app_token(out, 'out')
        with sso.registry() as db:
            db.execute('UPDATE mobile_tokens SET out_at=1')
        self.app_token(old, 'code', created=int(time.time()) - 61, table='mobile_codes')
        self.on('', None, sid='b')
        self.assertEqual((self.ended(out), self.ended(old)), (True, True))

    def test_a_computers_browser_is_not_kept_by_an_app_token_made_in_it(self):
        for number, claim in enumerate((None, 'qr')):
            with self.subTest(claim):
                pc = self.on('', claim, sid=f'pc{number}')
                self.app_token(pc, f'code{number}', table='mobile_codes')       # first the code, then its token, as they come
                self.app_token(pc, f'token{number}')
                self.on('', None, sid=f'b{number}')
                self.assertTrue(self.ended(pc))

    def test_the_tablet_and_qr_second_device_rule_stays(self):
        tablet = self.on('', 'tablet', sid='tablet')
        self.on('', 'qr', sid='qr')
        with sso.registry() as db:
            revoked = db.execute('SELECT revoked, ended FROM browsers WHERE id=?', (sso.digest(tablet),)).fetchone()
        self.assertEqual((revoked['revoked'], revoked['ended']), (1, None))   # ended as before, without the line

    def test_another_person_and_another_site_are_not_touched(self):
        other = self.on('', None, user='other@x', sid='other')
        there = self.on('', None, sid='there', site='site2')
        self.on('', None, sid='here')
        self.assertFalse(self.ended(other))
        self.assertFalse(self.ended(there))

    def test_the_next_sign_in_clears_the_line(self):
        self.on('', None, sid='a')
        self.assertIn((sso.ELSEWHERE_COOKIE, '', 0), self.set_cookies)


class WhatTheOlderOneOpened(Rule):
    """Drive, mail and chat of the older computer end too, by a job, and never the new session's own."""
    A, B, C = (f'{c * 8}-{c * 4}-{c * 4}-{c * 4}-{c * 12}' for c in 'abc')

    def setUp(self):
        super().setUp()
        self.jobs, self.asked, self.answer = [], [], phone_signout.DONE

        def there(user, action, reason, sessions, at):
            self.asked.append(sessions)
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer == phone_signout.DONE
        from erpnext_drive_integrations.portal import browser_block
        for patch in (mock.patch.object(fake, 'enqueue', side_effect=lambda method, **kw: self.jobs.append((method, kw))),
                      mock.patch.object(browser_block, 'ask', side_effect=there)):
            patch.start()
            self.addCleanup(patch.stop)

    def run_jobs(self):
        jobs, self.jobs[:] = list(self.jobs), []
        for method, kw in jobs:
            self.assertEqual((method, kw.pop('queue'), kw.pop('enqueue_after_commit')), (phone_signout.OLDER_JOB, 'short', False))
            phone_signout.end_kept(**kw)

    def test_it_ends_by_a_job_and_the_new_one_does_not_wait(self):
        for old, new in ((None, None), ('qr', None), ('qr', 'qr'), ('tablet', 'qr')):
            self.asked.clear()
            self.on('', old, sid=f'a{old}{new}', idp=self.A)
            b = self.on('', new, sid=f'b{old}{new}', idp=self.B)
            self.assertEqual(self.asked, [], 'nothing slow in the sign-in')
            self.run_jobs()
            self.assertEqual(self.asked, [self.A], (old, new))
            with sso.registry() as db:
                db.execute('UPDATE browsers SET revoked=1 WHERE id=?', (sso.digest(b),))

    def test_never_the_new_sessions_own(self):
        self.on('', None, sid='a', idp=self.A)
        self.on('', None, sid='a2', idp=self.A)          # the same computer, its cookies cleared: one session there
        self.assertEqual((self.jobs, self.asked), ([], []))
        self.on('', None, sid='b', idp=self.B)
        self.on('', None, sid='a3', idp=self.A)          # back on the first before the job ran
        self.run_jobs()
        self.assertEqual(self.asked, [self.B])
        self.on('', 'phone', sid='p', idp=self.C)
        self.run_jobs()
        self.assertEqual(self.asked, [self.B], 'a phone ends no computer')

    def test_a_failure_is_asked_again_and_never_stops_the_sign_in(self):
        self.on('', None, sid='a', idp=self.A)
        self.answer = signin_service.Unavailable('down')
        self.on('', None, sid='b', idp=self.B)
        self.run_jobs()
        self.answer, now = phone_signout.DONE, time.time()
        with mock.patch.object(phone_signout.time, 'time', return_value=now + 60):
            phone_signout.retry()
            phone_signout.retry()
        self.assertEqual(self.asked, [self.A] * 2)
        with mock.patch.object(fake, 'enqueue', side_effect=OSError('queue')):
            c = self.on('', None, sid='c', idp=self.C)
        self.assertFalse(self.ended(c))

    def test_an_unlock_of_a_thin_client_ends_nothing_here(self):
        """It signs in at the sign-in service only, so the business system never hears of it; the Desk's sign-out ends what is left."""
        raw = self.on('', None, sid='a', idp=self.A, way='thin-client')
        lock = (ROOT / 'integrations/thinclient/rootfs/usr/local/lib/thinclient/tclock.py').read_text(encoding='utf-8')
        self.assertIn('never\n  by loading the Desk itself', lock)
        self.assertEqual((self.live(), self.jobs), (['none'], []))
        fake.local.request = fake.request = types.SimpleNamespace(path='/x', method='GET', headers={}, cookies=Cookies({sso.BROWSER_COOKIE: raw}))
        with mock.patch.object(signin_service, 'config', return_value=('x', 'y')), mock.patch.object(sso, 'phone_browser_over'):
            sso.on_logout(None)
        self.run_jobs()
        self.assertEqual(self.asked, ['unlocks'])


    def test_an_administrator_acting_as_the_person_stores_and_ends_nothing(self):
        """`callback` refuses it before this; whatever leads here, the sign-in stops before the registry is touched."""
        for device in (None, 'qr', 'phone'):
            mine = self.on('', device, sid=f'mine{device}', idp=self.A)
            self.jobs.clear()
            before = self.live()
            with self.assertRaises(fake.AuthenticationError):
                self.on('', device, sid=f'admin{device}', idp=self.B, more={'unformat_acting': True})
            self.assertEqual((self.live(), self.ended(mine), self.jobs), (before, False, []), device)


class OnlyTheKeyProvesAPhone(Rule):
    def test_off_by_default_and_on_the_app_without_its_key_is_a_computer(self):
        from erpnext_drive_integrations.custom_hr import app_settings
        self.assertEqual((app_settings.BY_KEY['phone_key_only'].default, app_settings.BY_KEY['phone_key_only'].owner_only), ('no', True))
        for on in (False, True):
            with mock.patch.object(sso, 'phone_key_only', return_value=on):
                pc = self.on('', None, sid=f'pc{on}')
                app = self.on('', None, sid=f'app{on}', app=True)
                self.app_token(app, f'token{on}')
                self.assertEqual(self.ended(pc), on)
                keyed = self.on('', 'phone', sid=f'key{on}', app=True)
                self.app_token(keyed, f'key-token{on}')
                newer = self.on('', None, sid=f'newer{on}')
                self.assertEqual([self.ended(raw) for raw in (app, keyed, newer)], [on, False, False])

    def test_the_count_is_the_owners_and_changes_nothing(self):
        from erpnext_drive_integrations.custom_hr import access, ownership
        from erpnext_drive_integrations.portal import browser_block, mobile
        self.app_token('a' * 64, 'without')
        self.app_token('b' * 64, 'with')
        self.app_token('c' * 64, 'renewed')
        with sso.registry() as db:
            mobile_columns = [row['name'] for row in db.execute('PRAGMA table_info(mobile_tokens)')]
            db.execute("UPDATE mobile_tokens SET device='phone' WHERE hash=?", (sso.digest('with'),))
            db.execute("UPDATE mobile_tokens SET parent=? WHERE hash=?", (sso.digest('without'), sso.digest('renewed')))
        self.assertIn('parent', mobile_columns)
        before = self.live()
        with mock.patch.object(access, 'is_owner', return_value=True), mock.patch.object(mobile, 'active', return_value=True):
            self.assertEqual(browser_block.phones_without_key(), {'on': False, 'days': 30, 'sign_ins': 2, 'without_key': 1, 'people_without_key': 1,
                                                                  'people_signed_in_without_key': 1})
        self.assertEqual(self.live(), before)
        with mock.patch.object(access, 'is_owner', return_value=False), \
                mock.patch.object(ownership, 'refuse', side_effect=PermissionError) as refused, self.assertRaises(PermissionError):
            browser_block.phones_without_key()
        refused.assert_called_once_with('owner_only')


class TheEndedComputer(Rule):
    def request(self, path, raw='', method='GET', cookies=None, user='pm@x', headers=None, form=None, sid='a', logout=None):
        jar = Cookies(cookies or {})
        if raw:
            jar[sso.BROWSER_COOKIE] = raw
        fake.session = gates.Bag(user=user, sid=sid)
        fake.local.request = types.SimpleNamespace(path=path, method=method, headers=headers or {}, cookies=jar)
        fake.request = fake.local.request
        fake.form_dict = gates.Bag(form or {})
        fake.local.login_manager = types.SimpleNamespace(logout=logout or (lambda: setattr(fake, 'session', gates.Bag(user='Guest'))))
        with mock.patch.object(sso, 'redirect', side_effect=lambda url: (_ for _ in ()).throw(Redirected(url))):
            sso.before_request()

    def signed_out_a(self):
        a = self.on('', None, sid='a')
        self.on('', None, sid='b')
        self.set_cookies.clear()
        return a

    def test_a_page_load_goes_to_the_sign_in_page_with_the_mark(self):
        a = self.signed_out_a()
        with self.assertRaises(Redirected) as caught:
            self.request('/desk/home', raw=a)
        self.assertEqual(caught.exception.url, '/login?redirect-to=%2Fplace_holder')
        self.assertEqual(fake.session.user, 'Guest')
        self.assertIn((sso.ELSEWHERE_COOKIE, '1', sso.ELSEWHERE_MAX_AGE), self.set_cookies)
        # the browser keeps its id: its next sign-in must be newer than the end (FreshPasskeyAfterTheEnd)
        self.assertNotIn(sso.BROWSER_COOKIE, [name for name, *_ in self.set_cookies])

    def test_the_sign_in_page_itself_is_shown_not_sent_round(self):
        a = self.signed_out_a()
        self.request('/login', raw=a, user='Guest')       # no redirect: the page with the line
        self.assertIn((sso.ELSEWHERE_COOKIE, '1', sso.ELSEWHERE_MAX_AGE), self.set_cookies)

    def test_a_thin_client_keeps_its_mark_through_the_sign_in(self):
        a = self.signed_out_a()
        with self.assertRaises(Redirected) as caught:
            self.request('/', raw=a, cookies={sso.THINCLIENT_COOKIE: '1'})
        self.assertEqual(caught.exception.url, '/login?redirect-to=%2Fplace_holder%3Fthinclient%3D1')

    def test_a_call_is_refused_and_the_desk_then_leaves_for_the_sign_in_page(self):
        a = self.signed_out_a()
        with self.assertRaises(fake.AuthenticationError):
            self.request('/api/method/erpnext_drive_integrations.portal.sso.session_status', raw=a)
        self.assertIn((sso.ELSEWHERE_COOKIE, '1', sso.ELSEWHERE_MAX_AGE), self.set_cookies)
        with self.assertRaises(Redirected) as caught:
            self.request('/signed-out', user='Guest', raw=a, cookies={sso.ELSEWHERE_COOKIE: '1'})
        self.assertEqual(caught.exception.url, '/login?redirect-to=%2Fplace_holder')
        with self.assertRaises(Redirected) as caught:   # a restarted thin client: no browser id, only the mark
            self.request('/signed-out', user='Guest', cookies={sso.ELSEWHERE_COOKIE: '1'})
        self.assertEqual(caught.exception.url, '/login?redirect-to=%2Fplace_holder')

    def crowded(self, refusals):
        """The database refuses this call's own sign-out that many times: another call of the same page was at the row first."""
        tried = []

        def logout():
            tried.append(fake.session.user)
            if len(tried) <= refusals:
                raise fake.QueryDeadlockError('Record has changed since last read')
            fake.session = gates.Bag(user='Guest')
        return tried, logout

    def test_two_calls_of_the_ended_computer_at_once(self):
        a = self.signed_out_a()
        with mock.patch.object(fake, 'QueryDeadlockError', type('Deadlock', (Exception,), {}), create=True):
            for path, end in (('/desk/home', Redirected), ('/api/method/x.y', fake.AuthenticationError)):
                before = fake.db.rollbacks
                tried, logout = self.crowded(2)
                self.set_cookies.clear()
                with self.assertRaises(end):
                    self.request(path, raw=a, logout=logout)
                self.assertEqual((tried, fake.session.user, fake.db.rollbacks - before), (['pm@x'] * 3, 'Guest', 2), path)
                self.assertIn((sso.ELSEWHERE_COOKIE, '1', sso.ELSEWHERE_MAX_AGE), self.set_cookies)
            tried, logout = self.crowded(9)
            with self.assertRaises(fake.QueryDeadlockError):     # never goes on as if it were signed out
                self.request('/desk/home', raw=a, logout=logout)
            self.assertEqual(len(tried), 3)

    def test_any_other_sign_out_still_ends_on_the_website(self):
        with self.assertRaises(Redirected) as caught:
            self.request('/signed-out', user='Guest')
        self.assertEqual(caught.exception.url, sso.LANDING)

    def test_a_session_the_server_ended_leaves_nothing_in_the_browser(self):
        for cookies in ({}, {sso.ELSEWHERE_COOKIE: '1'}):
            fake.flags.cloud_logout_cleanup = None
            with self.assertRaises(Redirected):
                self.request('/signed-out', user='Guest', cookies=cookies)
            self.assertTrue(fake.flags.cloud_logout_cleanup, 'after_request then sends Clear-Site-Data')
        fake.flags.cloud_logout_cleanup = None
        with self.assertRaises(Redirected) as caught:
            self.request('/signed-out', user='b@example.com')
        self.assertEqual((caught.exception.url, fake.flags.cloud_logout_cleanup), (sso.FINISH, None), 'still signed in: the sign-out itself clears')

    def test_the_computer_signed_in_now_is_not_touched(self):
        self.on('', None, sid='a')
        b = self.on('', None, sid='b')
        self.request('/api/method/x', raw=b, method='POST', sid='b')
        self.assertEqual(fake.session.user, 'pm@x')

    def response(self, path, cookies=None, html='<html><head></head><body class="x"><main>Login</main></body></html>'):
        fake.flags = gates.Bag()
        request = types.SimpleNamespace(path=path, cookies=Cookies(cookies or {}))
        fake.request = request

        class Response:
            content_type, direct_passthrough, status_code = 'text/html; charset=utf-8', False, 200
            headers = {}
            data = html

            def get_data(self, as_text=False):
                return self.data

            def set_data(self, value):
                self.data = value

            def set_cookie(self, *a, **k):
                pass

        response = Response()
        response.headers = {}
        sso.after_request(response, request)
        return response.data

    def test_the_sign_in_page_shows_the_agreed_line_once(self):
        page = self.response('/login', {sso.ELSEWHERE_COOKIE: '1'})
        self.assertEqual(page.count(TEXT), 1)
        self.assertRegex(page, r'<body class="x"><div id="cloud-signed-out-elsewhere" role="status"')
        self.assertEqual(sso.show_elsewhere_line(page), page)

    def test_no_line_without_the_mark_or_on_another_page(self):
        self.assertNotIn(TEXT, self.response('/login'))
        self.assertNotIn(TEXT, self.response('/desk', {sso.ELSEWHERE_COOKIE: '1'}))

    def test_the_text_is_the_agreed_one(self):
        self.assertEqual(sso.ELSEWHERE_TEXT, TEXT)


class FreshPasskeyAfterTheEnd(Rule):
    """The ended computer's next sign-in must be made after the end: the sign-in service's older login on that
    computer (one click away) is sent back with prompt=login, never let in."""

    def setUp(self):
        super().setUp()
        self.a = self.on('', None, sid='a')
        self.b = self.on('', None, sid='b')
        self.end = sso.ended_at(sso.digest(self.a))
        patcher = mock.patch.object(sso, 'get_oauth2_authorize_url', side_effect=lambda provider, back: (
            'https://sso.example.org/application/o/authorize/?client_id=erp&state=s1&max_age=600&redirect_uri=x'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def check(self, raw, auth_time):
        with mock.patch.object(sso, 'redirect', side_effect=lambda url: (_ for _ in ()).throw(Redirected(url))):
            sso.require_signin_after_end(sso.digest(raw), {'auth_time': auth_time}, '/place_holder')

    def test_the_end_time_is_kept(self):
        self.assertIsInstance(self.end, int)
        self.assertGreater(self.end, 0)
        self.assertIsNone(sso.ended_at(sso.digest(self.b)))

    def test_an_old_login_is_asked_for_the_passkey_again_once(self):
        with self.assertRaises(Redirected) as caught:
            self.check(self.a, self.end - 30)
        url = caught.exception.url
        self.assertIn('prompt=login', url)
        self.assertNotIn('max_age', url)
        self.assertIn('state=s1', url)
        with self.assertRaises(fake.AuthenticationError) as refused:   # the same old login again: refused, no loop
            self.check(self.a, self.end)
        self.assertEqual(str(refused.exception), 'Fresh passkey authentication is required. Start sign-in again.')

    def test_a_fresh_passkey_sign_in_is_accepted(self):
        with self.assertRaises(Redirected):
            self.check(self.a, self.end - 30)
        self.check(self.a, self.end + 5)       # no redirect, no refusal
        self.check(self.a, self.end + 5)       # and nothing is left over

    def test_the_newer_computer_and_the_phone_app_are_not_asked(self):
        self.check(self.b, 1)                  # the computer signed in now was not ended
        app = self.on('', 'phone', sid='app', app=True)
        self.check(app, 1)
        self.assertFalse(self.ended(app))

    def test_the_callback_checks_before_anything_else_and_then_starts_a_new_browser(self):
        source = (ROOT / 'erpnext_drive_integrations/portal/sso.py').read_text(encoding='utf-8')
        callback = source[source.index('def callback('):source.index('def signin_username(')]
        self.assertIn('if old and old["revoked"] and ended_at(bid) is not None:\n', callback)
        self.assertLess(callback.index('require_signin_after_end(bid, claims, redirect_to)'),
                        callback.index('host_only_cookie()'))
        self.assertIn('require_signin_after_end(bid, claims, redirect_to)\n            frappe.flags.cloud_reset_local_browser = True',
                      callback)


class ALinkFromOutside(Rule):
    """A page of another site can send the person's browser to the sign-out: that ends nothing."""
    FINISH = '/api/method/erpnext_drive_integrations.portal.sso.finish_logout'
    OUTS = (FINISH, FINISH + '/x', '/api/v1/method/erpnext_drive_integrations.portal.sso.finish_logout', '/api/method/logout',
            '/api/v2/method/logout', '/api/method/web_logout', '/api/method/frappe.handler.logout', '/api/method/frappe.handler.web_logout')

    request = TheEndedComputer.request

    def went(self, path, site=None, referer=None, cookies=None):
        try:
            self.request(path, headers={k: v for k, v in (('Sec-Fetch-Site', site), ('Referer', referer)) if v}, cookies=cookies)
        except Redirected as stopped:
            return stopped.url
        return None

    def test_it_goes_to_the_start_page_and_stays_signed_in(self):
        with mock.patch.object(sso, 'current_record', return_value=None), mock.patch.object(sso, 'revoked', return_value=False), \
                mock.patch('erpnext_drive_integrations.portal.browser_block.stops', return_value=False), \
                mock.patch.object(sso, 'issuer', return_value='https://sso.example.org/application/o/erp/'):
            for path in self.OUTS:
                with self.subTest(path):
                    for referer in (None, 'https://evil.example.net/', 'https://sso.example.org.evil.example.net/', 'http://sso.example.org/', 'x'):
                        self.assertEqual(self.went(path, 'cross-site', referer), '/', referer)
                    self.assertEqual(fake.session.user, 'pm@x')
                    # our own apps, an address typed in, an older browser, a sign-out under way, and the sign-in service at another domain
                    for site in ('same-origin', 'same-site', 'none', None):
                        self.assertIsNone(self.went(path, site), site)
                    self.assertIsNone(self.went(path, 'cross-site', cookies={sso.PENDING_COOKIE: '1'}))
                    self.assertIsNone(self.went(path, 'cross-site', 'https://sso.example.org/'))
            with mock.patch.object(sso, 'issuer', side_effect=fake.AuthenticationError('not set up')):
                self.assertEqual(self.went(self.FINISH, 'cross-site', 'https://sso.example.org/'), '/')


class TheDeskAndTheThinClient(unittest.TestCase):
    """The browser and thin-client halves, read from their files (the image tests run them on the thin client)."""

    page = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
    session = (ROOT / 'erpnext_drive_integrations/public/session.js').read_text(encoding='utf-8')
    desk = (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text(encoding='utf-8')

    def test_the_desk_marks_a_leave_it_did_not_start(self):
        self.assertIn("window.__cloudSessionEnded = true;\n        await leaveAlone('/signed-out');", self.session)
        self.assertIn("addEventListener('pagehide',()=>{if(window.__cloudSigningOut||window.__cloudSessionEnded)end(true);});",
                      self.page)

    def test_a_thin_clients_desk_is_checked_while_the_lock_hides_it(self):
        self.assertIn("if ((document.visibilityState !== 'visible' && !thinDesk()) || location.pathname === '/login'",
                      self.session)
        self.assertIn("v.trim() === 'cloud_thinclient=1'", self.session)

    def test_the_work_session_ends_with_the_note_as_the_desk_leaves(self):
        self.assertIn("addEventListener('pagehide',()=>{if(!window.__cloudSessionEnded||personalStarting)return;", self.page)
        self.assertIn("v.trim()==='cloud_signed_out_elsewhere=1'", self.page)
        self.assertIn("{reason:'sign-out',note:'other-computer'}", self.page)

    def test_the_desk_sends_a_marked_or_restarted_thin_client_to_the_sign_in_page(self):
        self.assertIn('if frappe.form_dict.get(sso.ELSEWHERE_PARAM) == sso.ELSEWHERE_VALUE:', self.desk)
        self.assertIn("frappe.local.response['location'] = sso.signin_page()", self.desk)
        self.assertEqual((sso.ELSEWHERE_PARAM, sso.ELSEWHERE_VALUE), ('signed_out', 'other-computer'))

    def test_a_sign_in_comes_back_to_the_desk_with_the_thin_clients_mark(self):
        ns = types.SimpleNamespace
        for cookies, form, want in (({'cloud_thinclient': '1'}, {}, '/place_holder?thinclient=1'), ({}, {'thinclient': '1'}, '/place_holder?thinclient=1'),
                                    ({}, {}, '/place_holder'), ({'cloud_thinclient': '0'}, {}, '/place_holder'),
                                    ({'cloud_thinclient': '1'}, {'thinclient': '0'}, '/place_holder?thinclient=0'), ({}, {'thinclient': '0'}, '/place_holder?thinclient=0')):
            asked = []
            fake = ns(session=ns(user='Guest'), request=ns(cookies=cookies), form_dict=form, cache=ns(set_value=lambda *a, **k: None))
            with mock.patch.object(sso, 'frappe', fake), mock.patch.object(sso, 'redirect', lambda url: None), mock.patch.object(
                    sso, 'get_oauth2_authorize_url', lambda provider, back: asked.append(back) or 'https://sso.example.com/authorize/?state=abc'):
                sso.start_signin()
                self.assertEqual(asked, [want])
                self.assertEqual(sso.signin_page(), '/login?' + urlencode({'redirect-to': want}))

    def test_guest_asks_for_the_passkey_anew(self):
        ns = types.SimpleNamespace
        for guest, want in ((None, {'max_age': ['600'], 'anybody': ['1']}), ('1', {'prompt': ['login'], 'anybody': ['1']}), ('x', {'max_age': ['600'], 'anybody': ['1']})):
            kept, went = {}, []
            fake = ns(session=ns(user='Guest'), request=ns(cookies={}), form_dict={}, cache=ns(set_value=lambda key, value, expires_in_sec: kept.__setitem__(key, value)))
            with mock.patch.object(sso, 'frappe', fake), mock.patch.object(sso, 'redirect', went.append), mock.patch.object(
                    sso, 'get_oauth2_authorize_url', lambda provider, back: 'https://sso.example.com/authorize/?state=abc'):
                sso.start_signin(guest)
            asked = parse_qs(went[0].partition('?')[2])
            self.assertEqual({key: asked[key] for key in asked if key != 'state'}, want)
            self.assertEqual(sso.GUEST_KEY + sso.digest('abc') in kept, guest == '1', 'the time goes with this one sign-in')

    def test_the_helper_passes_only_the_one_note(self):
        helper = (RFS / 'usr/local/sbin/thinclient-web-helper').read_text(encoding='utf-8')
        self.assertIn("if data.get('note') == 'other-computer':", helper)

    def test_profile_ctl_keeps_the_note_until_the_next_sign_in(self):
        ctl = (RFS / 'usr/local/sbin/thinclient-profile-ctl').read_text(encoding='utf-8')
        self.assertIn("SIGNIN_NOTES = ('other-computer',)", ctl)
        self.assertIn("return self.end(args.get('reason', 'sign-out'), args.get('note'))", ctl)
        self.assertIn("forget_signin_note()                    # P172", ctl)
        self.assertIn("if note and not self.personal:\n            keep_signin_note(note)", ctl)


@unittest.skipUnless(os.name == 'posix', 'the launcher is a POSIX shell script')
class TheLauncher(unittest.TestCase):
    def url(self, note):
        """The kiosk launcher's Desk address step, run with the note file present or not."""
        template = (ROOT / 'integrations/thinclient/templates/thinclient-browser.template').read_text(encoding='utf-8')
        start = template.index('url=$(cat /etc/thinclient/desk-url')
        block = template[start:template.index('\nfi\n', start) + 4]
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'desk-url').write_text('https://erp.example.org/\n')
            if note:
                Path(tmp, 'signin-note').write_text(note + '\n')
            script = (block.replace('/etc/thinclient/desk-url', tmp + '/desk-url')
                      .replace('/run/thinclient/signin-note', tmp + '/signin-note')) + 'printf %s "$url"\n'
            return subprocess.run(['sh', '-c', script], capture_output=True, text=True, check=True).stdout

    def test_the_note_adds_the_mark(self):
        self.assertEqual(self.url('other-computer'), 'https://erp.example.org/?thinclient=1&signed_out=other-computer')
        self.assertEqual(self.url(None), 'https://erp.example.org/?thinclient=1')
        self.assertEqual(self.url('something-else'), 'https://erp.example.org/?thinclient=1')


if __name__ == '__main__':
    unittest.main()
