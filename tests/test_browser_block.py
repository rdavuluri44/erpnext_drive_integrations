"""A person with our Windows client signs in on a computer only there (P198): the real `portal.browser_block`, `portal.sso`
and `private_network.client_renewal` on the fake site of `test_presence_gates`, with the client's real signing key.

These checks fail if the block does anything while it is off or to a person who is not listed; if an ordinary browser of a
listed person, a phone's too, gets a session, by its User-Agent, by the page's own word, with another PC's, an old, a used
or a foreign proof; if the phone app, a thin client or our Windows client is stopped; if the sign-in service is not told of
the list, a pass or its end, or a failure to read anything changes what it holds; if the owner does not hear of a pass or of
somebody taken off, or either goes without a reason; if one proof signs in twice; if a session from
before the switch goes on, or the phone app is signed out by it; if the list can lock out the last administrator; or if
there is no way back without a browser. Written with AI assistance (Claude).
"""
import contextlib
import datetime
import importlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from urllib.parse import parse_qs
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from erpnext_drive_integrations.portal import browser_block as block, mobile, phone_signout, sso  # noqa: E402
from erpnext_drive_integrations.private_network import client_renewal, once  # noqa: E402
from erpnext_drive_integrations.support_help import devices  # noqa: E402
from erpnext_drive_integrations.custom_hr import owner_rules, ownership, signin_service  # noqa: E402

ROW = 'erpnext_drive_integrations.cloud_integrations.doctype.pc_browser_block.pc_browser_block'

fake, Bag = gates.fake, gates.Bag
KEY = Ed25519PrivateKey.from_private_bytes(b'\x07' * 32)
MKEY, NAME, ORIGIN = 'ab' * 16, 'wc-0a1b2c3d', 'https://erp.example.com'
UUID = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
WINDOWS = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140'
ANDROID = 'Mozilla/5.0 (Linux; Android 16; Pixel) Chrome/140 Mobile'
CALLBACK = '/api/method/frappe.integrations.oauth2_logins.custom/authentik'
APP_TARGET = '/api/method/frappe.integrations.oauth2.authorize?client_id=app&response_type=code'


class Page(Exception):
    def __init__(self, html, status):
        super().__init__(status)
        self.html, self.status = html, status


class Redirected(Exception):
    pass


class Case(gates.Site):
    def setUp(self):
        super().setUp()
        fake.conf = Bag(cloud_sso_enforced=True, host_name=ORIGIN, cloud_native_mobile_enabled=1, cloud_native_mobile_clients=['app'])
        self.people, self.on, self.jar, self.jobs, self.tokens, self.after = {'pm@x': ''}, 'yes', {}, [], 0, []
        self.client = Bag(machine_key=MKEY, node_name=NAME, until='2027-01-24', renew_key=KEY.public_key().public_bytes_raw().hex())
        real_exists, real_get, real_all = fake.db.exists, fake.get_doc, fake.get_all
        self.started = int(time.time()), gates.NOW[0]

        def cookie(name, value, **_):
            self.jar[name] = value

        def signed_in(info, provider, state):
            self.tokens += 1
            fake.session = Bag(user=info['email'], sid=f'sid-{self.tokens}')
            sso.on_session_creation(types.SimpleNamespace(user=info['email']))
            fake.flags.cloud_oidc_claims = None
        settings = mock.patch.object(gates.app_settings, 'value', side_effect=lambda key: {'browser_signin_block': self.on}[key])
        for patch in (
                settings, mock.patch.object(block, 'clock', create=True, side_effect=lambda: self.epoch(gates.NOW[0])),
                mock.patch.object(sso, 'cookie', side_effect=cookie),
                mock.patch.object(sso, 'login_oauth_user', side_effect=signed_in), mock.patch.object(sso, 'ensure_app_user'),
                mock.patch.object(sso, 'remember_signin_username', create=True), mock.patch.object(sso, 'create_oauth_state', side_effect=lambda to: to),
                mock.patch.object(sso, 'native_client_id', return_value='app'),
                mock.patch.object(sso, 'redirect', side_effect=lambda url: (_ for _ in ()).throw(Redirected(url))),
                mock.patch.object(fake.db, 'after_commit', types.SimpleNamespace(add=lambda what: self.after.append(what)), create=True),
                mock.patch.object(fake.db, 'sql', side_effect=lambda query, *a, **k: [(u,) for u in self.people] if 'tabPC Browser Block' in query else [], create=True),
                mock.patch.object(block, 'answer', side_effect=lambda html, status: (_ for _ in ()).throw(Page(html, status))),
                mock.patch.object(fake, 'enqueue', side_effect=lambda method, **kw: self.jobs.append((method, kw))),
                mock.patch.object(fake.db, 'exists', side_effect=lambda doctype, what=None: (
                    self.client is not None and what in (MKEY, {'person': 'pm@x'})) if doctype == client_renewal.RECORD else real_exists(doctype, what)),
                mock.patch.object(fake, 'get_doc', side_effect=lambda *a, **k: self.client if a[0] == client_renewal.RECORD else real_get(*a, **k)),
                mock.patch.object(fake, 'get_all', side_effect=lambda doctype, **k: (
                    self.listed_rows() if doctype == block.LIST else real_all(doctype, **k)))):
            patch.start()
            self.addCleanup(patch.stop)

    def epoch(self, at):
        """The real time of a time of the fake site, before anybody moves the site's time zone."""
        at = datetime.datetime.fromisoformat(at) if isinstance(at, str) else at
        return self.started[0] + int((at - self.started[1]).total_seconds())

    def listed_rows(self):
        return [{'user': u, 'pass_until': p, 'pass_ends': str(self.epoch(p)) if p else None} for u, p in self.people.items()]

    def ask(self, path, method='GET', agent=WINDOWS, jar=None):
        fake.local.request = fake.request = types.SimpleNamespace(
            path=path, method=method, headers={}, cookies=types.SimpleNamespace(get=lambda k, d='': (self.jar if jar is None else jar).get(k, d)))
        fake.local.headers, fake.local.response, fake.form_dict = {'User-Agent': agent}, {}, Bag()

    def sign_in(self, user='pm@x', agent=WINDOWS, to='/place_holder', sid='o1', **claims):
        """The ERP's callback with a verified ID token."""
        self.ask(CALLBACK, agent=agent)
        fake.session = Bag(user='Guest', sid='Guest')
        fake.flags.clear()
        token = {'sid': sid, 'sub': 'sub-' + user, 'cloud_approved': True, 'unformat_session': UUID, **claims}
        info = {'email': user, 'sub': 'sub-' + user}
        web = types.SimpleNamespace(access_token_response=types.SimpleNamespace(text='{"id_token": "x"}'), get=lambda *a, **k: types.SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: info))
        with mock.patch.object(sso, 'consume_oauth_state', return_value=to), mock.patch.object(sso, 'decode_token', return_value=token), \
                mock.patch.object(sso, 'get_oauth2_flow', return_value=types.SimpleNamespace(get_auth_session=lambda **_: web)), \
                mock.patch.object(sso, 'get_oauth2_providers', return_value={'authentik': {'api_endpoint': 'x'}}):
            sso.callback('code', 'state')
        return self.way()

    def way(self):
        with sso.registry() as db:
            row = db.execute('SELECT way FROM sessions WHERE hash=?', (sso.digest(fake.session.sid),)).fetchone()
        return row and row['way']

    def held(self, **kw):
        with self.assertRaises(Page) as caught:
            self.sign_in(**kw)
        self.assertEqual(fake.session.user, 'Guest')
        return json.loads(re.search(r'const D=(\{.*?\});', caught.exception.html).group(1))['challenge']

    def proof(self, challenge, key=KEY, origin=ORIGIN, mkey=MKEY, name=NAME):
        return {'challenge': challenge, 'machine_key': mkey, 'name': name,
                'signature': key.sign(client_renewal.message(origin, challenge, mkey, name)).hex()}

    def prove(self, **fields):
        jar = dict(self.jar)
        self.ask('/api/method/erpnext_drive_integrations.portal.browser_block.prove', 'POST', jar=jar)
        block.prove(**fields)
        return self.way()

    def open(self, path='/api/method/x', method='POST', agent=WINDOWS):
        """One more request of the session that is open now."""
        self.ask(path, method, agent)
        fake.local.login_manager = types.SimpleNamespace(logout=lambda: setattr(fake, 'session', Bag(user='Guest')))
        sso.before_request()


class AtTheSignIn(Case):
    def test_off_or_not_listed_changes_nothing(self):
        self.on = 'no'
        self.assertEqual(self.sign_in(), 'browser')
        self.on = 'yes'
        self.jar.clear()
        self.assertEqual(self.sign_in(user='hr@x'), 'browser')
        self.jar.clear()
        fake.conf[block.OFF_KEY] = 1                       # the way back, whatever the setting says
        self.assertEqual(self.sign_in(sid='o2'), 'browser')

    def test_a_setting_or_a_list_that_cannot_be_read_stops_nobody(self):
        with mock.patch.object(gates.app_settings, 'value', side_effect=OSError):
            self.assertEqual(self.sign_in(), 'browser')
        fake.cache.data.clear()
        with mock.patch.object(fake, 'get_all', side_effect=OSError):
            self.assertEqual(self.sign_in(sid='o2'), 'browser')

    def test_an_ordinary_browser_gets_the_agreed_text_and_no_session(self):
        with self.assertRaises(Page) as caught:
            self.sign_in()
        self.assertIn('Use ERP Desktop on this PC to sign in. Ask your administrator if you do not have it.', caught.exception.html)
        self.assertNotIn('</head>', caught.exception.html)
        self.assertEqual(fake.session.user, 'Guest')
        with sso.registry() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) c FROM sessions').fetchone()['c'], 0)
        self.ask('/x', 'POST', jar=dict(self.jar))
        block.no_client()
        self.assertEqual([(m, k['user'], k['sessions']) for m, k in self.jobs], [(phone_signout.JOB, 'pm@x', [UUID])])

    def test_phones_tablets_and_thin_clients_are_let_in(self):
        for want, given in (('phone', {'unformat_device': 'phone'}), ('phone', {'unformat_device': 'tablet'}), ('phone', {'unformat_device': 'phone', 'agent': ANDROID}),
                            ('thin-client', {'unformat_gate': True}), ('thin-client', {'unformat_gate': True, 'unformat_device': 'qr'})):
            with self.subTest(given):
                self.jar.clear()
                self.assertEqual(self.sign_in(**given), want)
                self.open()
                self.assertEqual(fake.session.user, 'pm@x')

    def test_a_phones_browser_is_refused_whatever_it_says(self):
        for given in ({}, {'unformat_device': 'qr'}, {'unformat_device': 'apple'}):
            self.jobs.clear()
            with self.assertRaises(Page) as caught:
                self.sign_in(agent=ANDROID, **given)
            self.assertEqual(caught.exception.status, 403)
            self.assertIn('Use our phone app to sign in. Ask your administrator if you do not have it.', caught.exception.html)
            self.assertNotIn('Try again', caught.exception.html)
            self.assertEqual((fake.session.user, len(self.jobs)), ('Guest', 1), 'and the one at the sign-in service ends')
        self.jar.clear()
        self.assertEqual(self.sign_in(user='hr@x', agent=ANDROID), 'phone-browser', 'nobody else')

    def test_a_session_of_a_phones_browser_or_an_apple_passkey_ends(self):
        for given in ({'agent': ANDROID}, {'unformat_device': 'apple'}):
            self.on = 'no'
            self.jar.clear()
            self.sign_in(**given)
            self.on = 'yes'
            with self.assertRaises(fake.AuthenticationError):
                self.open(agent=given.get('agent', WINDOWS))
            self.assertEqual(fake.session.user, 'Guest')

    def test_the_text_for_each_situation(self):
        def shown(**kw):
            with self.assertRaises(Page) as caught:
                self.sign_in(**kw)
            self.assertIn('Signing you in\u2026', caught.exception.html)
            return re.search(r'<p id="t"[^>]*>(.*?)</p>', caught.exception.html, re.S).group(1)
        self.assertEqual(shown(), 'Use ERP Desktop on this PC to sign in. Ask your administrator if you do not have it.')
        self.people['pm@x'] = '2026-12-02 10:00:00'            # now is 11:00
        block.forget_list()
        self.assertEqual(shown(), 'Your pass has ended. Use ERP Desktop on your PC to sign in.')
        self.people['pm@x'] = '2026-12-01 10:00:00'
        block.forget_list()
        self.assertIn('Use ERP Desktop on this PC', shown())
        self.jar[sso.THINCLIENT_COOKIE] = '1'
        said = shown(to='/drive?a=1')
        self.assertTrue(said.startswith('This thin client could not be confirmed. Switch it off and on again. If it still fails, tell your administrator.<br>'))
        self.assertIn('href="/login?redirect-to=%2Fdrive%3Fa%3D1"', said)
        self.assertIn('>Try again</a>', said)
        for bad in ('//evil.example', '/\\evil.example', 'https://evil.example', None):
            self.assertEqual(block.once_more(bad), '/login?redirect-to=%2Fplace_holder')

    def test_a_thin_clients_cookie_reaches_the_sign_in_service_and_decides_nothing(self):
        def given(jar, base='https://signin.example.com', path='/login'):
            put = []
            request = types.SimpleNamespace(path=path, cookies=jar)
            response = types.SimpleNamespace(set_cookie=lambda *a, **k: put.append((a, k)), headers={}, content_type='', direct_passthrough=True)
            with mock.patch.object(fake.db, 'get_value', return_value=base):
                sso.after_request(response, request)
            return put
        thin = {sso.THINCLIENT_COOKIE: '1'}
        self.assertEqual(given(thin), [(('unformat_client', 'thin'), dict(domain='example.com', secure=True, httponly=True, samesite='Lax'))])
        for case in (dict(jar={}), dict(jar={**thin, 'unformat_client': 'desktop'}), dict(jar=thin, base='https://signin.other.com'), dict(jar=thin, base=None), dict(jar=thin, path='/x')):
            self.assertEqual(given(**case), [])

    def test_no_other_word_is_the_gate_or_the_client(self):
        for given in ({'unformat_gate': 'true'}, {'unformat_gate': 1}, {'unformat_desktop_gate': True}, {'unformat_device': 'apple'}, {'unformat_device': 'qr'}, {'unformat_device': 'Phone'},
                      {'agent': WINDOWS + ' ERPDesktop/1.0'}, {'agent': 'X11; Linux x86_64 cage'}, {'agent': ''}):
            self.held(**given)

    def test_our_windows_client_signs_in(self):
        self.assertEqual(self.prove(**self.proof(self.held())), 'windows-client')
        self.open()
        self.assertEqual(fake.session.user, 'pm@x')
        self.assertEqual(self.jobs, [])

    def test_the_proven_client_is_kept_for_a_request_for_help(self):
        kept = []
        with mock.patch.object(devices, 'keep', side_effect=lambda *what: kept.append(what)):
            with self.assertRaises(Page):
                self.prove(**self.proof(self.held(), name='wc-ffffffff'))
            self.assertEqual(kept, [])
            self.prove(**self.proof(self.held()))
            self.assertEqual(kept, [(sso.computer_session(), MKEY)])
        self.assertIsNotNone(kept[0][0])
        with mock.patch.object(devices, 'keep', side_effect=OSError):
            self.assertEqual(self.prove(**self.proof(self.held())), 'windows-client', 'the sign-in goes on')

    def test_a_wrong_proof_signs_nobody_in(self):
        other = Ed25519PrivateKey.from_private_bytes(b'\x08' * 32)
        cases = [dict(key=other), dict(origin='https://test.example.com'), dict(mkey='cd' * 16), dict(name='wc-ffffffff')]
        for wrong in cases + [None]:
            with self.subTest(wrong):
                got = self.held()
                fields = self.proof(got, **wrong) if wrong else {'challenge': got}
                with self.assertRaises(Page) as caught:
                    self.prove(**fields)
                self.assertEqual((caught.exception.status, fake.local.response['code']), (403, 'wc_not_proven'))
                self.assertNotIn('wc_not_proven', caught.exception.html)
                self.assertIn('This PC could not be confirmed. Close ERP Desktop and open it again. If it still fails, tell your administrator.<br>',
                              caught.exception.html)
                self.assertIn('>Try again</a>', caught.exception.html)
                self.assertEqual(fake.session.user, 'Guest')
        self.assertEqual(len(self.jobs), 5)

    def test_a_client_the_administrator_ended_or_that_ran_out(self):
        got = self.held()
        self.client.until = '2026-12-01'
        with self.assertRaises(Page):
            self.prove(**self.proof(got))
        got, self.client = self.held(), None
        with self.assertRaises(Page):
            self.prove(**self.proof(got))

    def test_a_proof_is_this_sign_ins_and_used_once(self):
        first, jar = self.held(), dict(self.jar)
        second = self.held()                                   # a second sign-in at the same time, in another window
        theirs, self.jar = dict(self.jar), jar
        with self.assertRaises(fake.AuthenticationError):      # the proof of the one does not open the other
            self.prove(**self.proof(second))
        self.jar = theirs
        self.assertEqual(self.prove(**self.proof(second)), 'windows-client')
        for again, cookies in ((second, theirs), (first, jar), (first, {})):
            self.jar = dict(cookies)
            with self.assertRaises(fake.AuthenticationError):
                self.prove(**self.proof(again))

    def test_two_requests_with_one_proof_make_one_session(self):
        got, keep, results = self.held(), dict(self.jar), []
        gate = threading.Barrier(2)

        def one():
            gate.wait()
            results.append(once.take(block.HELD, keep[block.COOKIE]))
        threads = [threading.Thread(target=one) for _ in range(2)]
        [t.start() for t in threads], [t.join() for t in threads]
        self.assertEqual(sorted(r is None for r in results), [False, True])
        self.assertEqual(next(r for r in results if r)['challenge'], got)

    def test_the_phone_apps_sign_in_can_be_finished_on_a_pc_but_opens_no_desk(self):
        self.assertEqual(self.sign_in(to=APP_TARGET), 'app')
        self.open('/api/method/frappe.integrations.oauth2.authorize', 'GET')
        with self.assertRaises(fake.AuthenticationError):
            self.open('/api/method/x')
        self.assertEqual(fake.local.response['code'], 'browser_signin_blocked')
        with self.assertRaises(Page) as caught:
            self.open('/place_holder', 'GET')
        self.assertIn(block.TEXT, caught.exception.html)
        self.assertEqual(fake.session.user, 'pm@x', 'the app keeps its sign-in')

    def test_a_pass_lets_the_person_in_until_it_ends(self):
        self.people['pm@x'] = '2026-12-02 12:00:00'            # now is 11:00
        self.assertEqual(self.sign_in(), 'browser')
        self.open()
        gates.NOW[0] = datetime.datetime(2026, 12, 2, 12, 1)
        with self.assertRaises(fake.AuthenticationError):
            self.open()
        self.assertEqual(fake.session.user, 'Guest')


class SessionsFromBefore(Case):
    def test_an_unproven_one_ends_and_its_next_sign_in_is_new(self):
        self.on = 'no'
        self.sign_in()
        self.open()
        self.on = 'yes'
        with self.assertRaises(fake.AuthenticationError):
            self.open()
        self.assertEqual(fake.session.user, 'Guest')
        self.assertIsInstance(sso.ended_at(sso.digest(self.jar[sso.BROWSER_COOKIE])), int)

    def test_one_that_was_proven_goes_on(self):
        self.on = 'no'
        self.sign_in()
        got = block.challenge()
        fields = self.proof(got['challenge'])
        self.assertEqual(block.prove_session(**dict(fields, signature='00' * 64)), {'ok': False, 'code': 'wc_not_proven'})
        self.assertEqual(block.prove_session(**fields), {'ok': False, 'code': 'bad_challenge'}, 'used up by the try')
        self.assertEqual(block.prove_session(**self.proof(block.challenge()['challenge'])), {'ok': True})
        self.assertEqual(devices.kept(sso.computer_session()), MKEY)
        self.assertEqual(block.challenge(), {'ok': False, 'code': 'not_needed'})
        self.on = 'yes'
        self.open()
        self.assertEqual(fake.session.user, 'pm@x')

    def test_the_client_stays_with_the_session_whatever_happens_to_the_cache(self):
        self.on = 'no'
        self.sign_in()
        self.assertTrue(block.prove_session(**self.proof(block.challenge()['challenge']))['ok'])
        fake.cache.data.clear()      # a migrate empties it, and so does every restart of the cache
        self.assertEqual(devices.kept(sso.computer_session()), MKEY)

    def test_a_proven_session_without_its_client_is_asked_again(self):
        """Proven before the client was kept with it, or keeping it failed once. Until then it is as proven as before."""
        self.on = 'no'
        self.sign_in()
        self.assertTrue(block.prove_session(**self.proof(block.challenge()['challenge']))['ok'])
        with sso.registry() as db:
            db.execute('UPDATE sessions SET client=NULL')
        self.on = 'yes'
        self.open()
        self.assertEqual(fake.session.user, 'pm@x')
        got = block.challenge()
        self.assertTrue(got['ok'])
        self.assertEqual(block.prove_session(**dict(self.proof(got['challenge']), signature='00' * 64))['code'], 'wc_not_proven')
        self.assertIsNone(devices.kept(sso.computer_session()))
        self.assertTrue(block.prove_session(**self.proof(block.challenge()['challenge']))['ok'])
        self.assertEqual((devices.kept(sso.computer_session()), block.challenge()['code']), (MKEY, 'not_needed'))
        with sso.registry() as db:
            db.execute("UPDATE sessions SET client=NULL, way='thin-client'")
        self.assertEqual(block.challenge()['code'], 'not_needed')

    def test_a_proof_of_one_session_is_none_for_another(self):
        self.on = 'no'
        self.sign_in(sid='o1')
        got = block.challenge()['challenge']
        self.jar.clear()
        self.sign_in(sid='o2')
        self.assertEqual(block.prove_session(**self.proof(got)), {'ok': False, 'code': 'bad_challenge'})

    def test_the_phone_app_is_not_signed_out(self):
        self.on = 'no'
        self.sign_in()
        with sso.registry() as db:
            db.execute('UPDATE sessions SET way=NULL')
            browser = db.execute('SELECT browser FROM sessions').fetchone()['browser']
            db.execute("INSERT INTO mobile_tokens(hash,site,client,user,browser,oidc_sid,created) VALUES(?,'site1','app','pm@x',?,'o1',?)", (sso.digest('live'), browser, int(time.time())))
        real = fake.get_all
        tokens = mock.patch.object(fake, 'get_all', side_effect=lambda doctype, **k: ['live'] if doctype == 'OAuth Bearer Token' else real(doctype, **k))
        tokens.start()
        self.addCleanup(tokens.stop)
        self.on = 'yes'
        self.open('/api/method/frappe.integrations.oauth2.authorize', 'GET', ANDROID)
        for agent in (ANDROID, WINDOWS):
            with self.assertRaises(fake.AuthenticationError):
                self.open(agent=agent)
        with sso.registry() as db:
            self.assertEqual(db.execute('SELECT revoked FROM browsers').fetchone()['revoked'], 0)


class OtherWaysToAMethod(Case):
    """Frappe can run a method another way than by the path's last part. These checks fail if a stopped session gets one."""
    HOLE = ('/api/method/frappe.client.get_list/erpnext_drive_integrations.portal.sso.backchannel',
            '/api/method/frappe.client.get_list/erpnext_drive_integrations.portal.sso.finish_logout',
            '/api/v1/method/frappe.client.get_list/x/frappe.integrations.oauth2_logins.custom/authentik',
            '/api/v2/method/X/erpnext_drive_integrations.portal.sso.finish_logout')

    def refused(self, path, form=None, method='POST'):
        self.ask(path, method)
        fake.form_dict.update(form or {})
        fake.local.login_manager = types.SimpleNamespace(logout=lambda: setattr(fake, 'session', Bag(user='Guest')))
        with self.assertRaises((fake.AuthenticationError, Page, Redirected), msg=path):
            sso.before_request()

    def test_cmd_on_an_allowed_path(self):
        self.assertEqual(self.sign_in(to=APP_TARGET), 'app')
        for path in block.APP_PATHS:
            self.refused(path, {'cmd': 'frappe.client.get_list'})
        self.open('/api/method/frappe.integrations.oauth2.authorize', 'GET')

    def test_a_path_that_only_ends_like_an_open_one(self):
        self.assertEqual(self.sign_in(to=APP_TARGET), 'app')
        for path in self.HOLE:
            self.refused(path)

    def test_other_routes(self):
        self.assertEqual(self.sign_in(to=APP_TARGET), 'app')
        for path in ('/api/v2/method/run_doc_method', '/api/v2/method/frappe.client.get_list', '/api/v2/document/User', '/api/v2/mcp', '/api/resource/User',
                     '/api/method/run_doc_method', '/api/method/logout/x', '/login/x', '/app', '/printview', '/some-web-form', '/private/files/a.pdf', '/backups/a'):
            for method in ('GET', 'POST', 'PUT', 'QUERY', 'DELETE'):
                self.refused(path, method=method)


class TheAdministrator(Case):
    @contextlib.contextmanager
    def site(self, admins=(), thin=False):
        real = fake.db.exists
        with mock.patch.object(fake, 'get_roles', side_effect=lambda user: ['System Manager'] if user in admins else [], create=True), \
                mock.patch.object(fake.db, 'exists', side_effect=lambda d, w=None: thin if d == 'Thin Client Session' else real(d, w)), \
                mock.patch.object(gates.utils, 'add_days', side_effect=lambda t, d: t + datetime.timedelta(days=d), create=True), \
                mock.patch.object(fake, 'only_for', create=True), \
                mock.patch.object(fake, 'get_all', side_effect=lambda doctype, **k: list(admins) + ['Administrator'] if doctype == 'Has Role'
                                  else self.listed_rows() if doctype == block.LIST else ['x']):
            yield

    def test_who_may_be_listed(self):
        self.people = {}
        with self.site():
            self.assertEqual(block.why_not('pm@x'), 'no_windows_client', 'the client has not been seen through its own gate')
        self.sign_in(unformat_desktop_gate=True)
        with self.site():
            self.assertIsNone(block.why_not('pm@x'))
            self.assertEqual(block.why_not('hr@x'), 'no_windows_client')
        with self.site(thin=True):
            self.assertEqual(block.why_not('pm@x'), 'thin_client_not_ready', 'the gate has not been seen for this person')
            self.sign_in(unformat_gate=True)
            self.assertIsNone(block.why_not('pm@x'))
        with self.site(admins=('pm@x',)):
            self.assertEqual(block.why_not('pm@x'), 'last_administrator')
        with self.site(admins=('pm@x', 'hr@x')):
            self.assertIsNone(block.why_not('pm@x'))
            self.people = {'hr@x': ''}
            block.forget_list()
            self.assertEqual(block.why_not('pm@x'), 'last_administrator')

    def test_the_report_says_beforehand_who_would_be_refused(self):
        self.on = 'no'
        self.sign_in(sid='1', unformat_desktop_gate=True)
        self.sign_in(sid='2', unformat_device='phone')
        self.jar.clear()
        self.sign_in(sid='3', user='hr@x')
        with self.site():
            got = block.report()
            self.assertEqual((got['on'], [p['user'] for p in got['people']]), (False, ['pm@x']))
            row = got['people'][0]
            self.assertEqual((row['desktop_gate'], row['signin_service']), (True, 'not_told'))
            self.assertEqual((row['sign_ins'], row['refused'], row['not_known'], row['may_be_listed']), ({'browser': 1, 'phone': 1}, 1, 0, 'yes'))
            self.assertEqual([(p['user'], p['listed'], p['refused']) for p in block.report(everyone=1)['people']],
                             [('hr@x', False, 1), ('pm@x', True, 1)])

    def test_the_way_back_from_the_command_line(self):
        installer, wrote = types.ModuleType('frappe.installer'), []
        installer.update_site_config = lambda key, value: wrote.append((key, value))
        with mock.patch.dict(sys.modules, {'frappe.installer': installer}):
            block.off(), block.on_again()
        self.assertEqual(wrote, [('cloud_browser_block_off', 1), ('cloud_browser_block_off', 'None')])

    def test_the_agreed_refusals(self):
        with mock.patch.object(ownership, 'full_name', return_value='Priya'), \
                mock.patch.object(fake, 'throw', side_effect=lambda text, *_: (_ for _ in ()).throw(ValueError(text))):
            for code, text in {
                    'no_windows_client': 'Priya has not used ERP Desktop yet. They would be locked out. Nothing was changed.',
                    'thin_client_not_ready': "Priya's thin client is not ready for this yet. They would be locked out. Nothing was changed.",
                    'last_administrator': 'At least one administrator must still be able to sign in with a browser. Nothing was changed.',
                    'pass_too_long': 'A pass can last 24 hours at most.', 'pass_needs_reason': 'Write why Priya needs a pass.',
                    'off_needs_reason': 'Write why Priya is taken off the list.'}.items():
                with self.assertRaises(ValueError) as said:
                    block.refuse_admin(code, 'pm@x')
                self.assertEqual((str(said.exception), fake.local.response['code']), (text, code))
        self.assertEqual(len(block.ADMIN_TEXTS), 6)

    def test_the_setting_is_off_and_the_owners(self):
        setting = gates.app_settings.BY_KEY['browser_signin_block']
        self.assertEqual((setting.default, setting.owner_only, setting.phone), ('no', True, False))


class TheSignInService(Case):
    """What the sign-in service is told (`sync`, `compare`), and the list's own record."""
    def setUp(self):
        super().setUp()
        self.calls, self.answer, self.rows, self.mark = [], True, [], None
        real = fake.db.get_value
        self.reasons = {}

        def call(method, path, data=None):
            if isinstance(self.answer, Exception):
                raise self.answer
            self.calls.append({k: v[0] for k, v in parse_qs(path.partition('?')[2]).items()} | {'path': path.partition('?')[0]})
            if path.startswith('core/users/'):
                self.calls.pop()
                return {'attributes': {'unformat_browser_block': self.mark}}
            return {'passing': self.answer is True}         # authentik gives the ERP's account nothing more
        for patch in (mock.patch.object(fake.db, 'get_singles_dict', return_value={}, create=True),
                      mock.patch.object(signin_service, 'config', return_value=('https://signin.example.com', 'x' * 20)),
                      mock.patch.object(signin_service, 'person_pk', side_effect=lambda user: user),
                      mock.patch.object(signin_service, '_client_call', side_effect=call),
                      mock.patch.object(signin_service, 'client', return_value=types.SimpleNamespace(pages=lambda path: self.rows)),
                      mock.patch.object(fake.db, 'get_value', side_effect=lambda d, n, f=None, **k: self.reasons.get(n) if d == block.LIST else real(d, n, f, **k)),
                      mock.patch.object(fake.db, 'set_value', side_effect=lambda d, n, f, v, **k: self.reasons.pop(n), create=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def told(self):
        """The calls since the last look, as (action, person, seconds of the pass or 0)."""
        out = [(c['action'], c['person'], c['until'] != '0' and round(int(c['until']) - block.clock(), -1)) for c in self.calls]
        self.calls.clear()
        return out

    def test_the_list_a_pass_its_end_and_the_way_off(self):
        self.assertEqual((block.sync(), self.told()), ([], [('block', 'pm@x', False)]))
        self.assertEqual((block.sync(), self.told()), ([], []), 'once')
        self.people['pm@x'], self.reasons['pm@x'] = '2026-12-02 12:00:00', 'laptop broken'
        block.sync()
        self.assertEqual(self.told(), [('block', 'pm@x', 3600)])
        self.assertIn('pm@x', self.reasons)
        gates.NOW[0] = datetime.datetime(2026, 12, 2, 12, 1)
        block.sync()
        self.assertEqual(self.told(), [('block', 'pm@x', -60)], 'the sign-in service ends the browser there')
        self.assertEqual(self.reasons, {}, 'the next pass needs a reason of its own')
        self.people.clear()
        block.sync()
        self.assertEqual(self.told(), [('unblock', 'pm@x', False)])
        self.assertEqual((block.sync(), self.told()), ([], []))

    def test_the_switch_and_the_way_back_free_everybody(self):
        block.sync()
        self.told()
        self.on = 'no'
        block.sync()
        self.assertEqual(self.told(), [('unblock', 'pm@x', False)])
        self.on = 'yes'
        block.sync()
        self.told()
        installer = types.ModuleType('frappe.installer')
        installer.update_site_config = lambda key, value: None
        with mock.patch.dict(sys.modules, {'frappe.installer': installer}):
            self.assertIn('and at the sign-in service', block.off())
            self.assertEqual(self.told(), [('unblock', 'pm@x', False)])
            block.on_again()
            block.sync()
            self.told()
            self.answer = signin_service.Unavailable('down')
            self.assertIn('still holds pm@x', block.off())
            with mock.patch.object(block, '_told', side_effect=OSError):
                self.assertIn('could not be read', block.off())
            with mock.patch.object(signin_service, 'config', side_effect=signin_service.Unavailable('no')):
                self.assertIn('was not asked', block.off())
        self.answer = True
        block.sync()
        self.assertEqual(self.told(), [('unblock', 'pm@x', False)], 'asked again until it is done')

    def test_what_cannot_be_read_changes_nothing_there(self):
        block.sync()
        self.told()
        with mock.patch.object(gates.app_settings, 'value', side_effect=OSError):
            block.sync()
        with mock.patch.object(fake, 'get_all', side_effect=OSError):
            block.sync()
        self.on = 'no'          # what the settings answer when their record cannot be read
        with mock.patch.object(fake.db, 'get_singles_dict', side_effect=OSError):
            block.sync()
        self.assertEqual(self.told(), [])

    def test_a_refusal_or_a_failure_is_shown_and_asked_again(self):
        self.answer = False
        self.assertEqual(block.sync(), ['pm@x'])
        self.told()
        self.assertEqual((block.sync(), self.told()), (['pm@x'], []), 'a refusal: only once an hour')
        self.assertEqual(block._told()['pm@x']['problem'], 'refused')
        with sso.registry() as db:
            db.execute('UPDATE browser_block SET at=at-3601')
        self.answer = signin_service.Unavailable('down')
        self.assertEqual(block.sync(), ['pm@x'])
        self.answer = True
        self.assertEqual(block.sync(), [])
        self.assertIsNone(block._told()['pm@x']['problem'])

    def test_a_chat_that_stays_open_is_shown_and_asked_again_each_minute(self):
        self.answer, self.mark = False, {'until': 0, 'ended': True, 'chat': False}
        for _ in range(2):
            self.assertEqual(block.sync(), ['pm@x'])
            self.assertEqual(len(self.told()), 1)
        self.assertEqual(block._told()['pm@x']['problem'], 'chat_open')

    def test_a_list_read_before_the_commit_is_forgotten_after_it(self):
        block.changed()
        block.listed()                     # another request, between the save and its commit
        self.people['hr@x'] = ''
        self.assertNotIn('hr@x', block.listed())
        [step() for step in self.after]
        self.assertIn('hr@x', block.listed())

    def test_a_site_without_the_sign_in_services_part(self):
        with mock.patch.object(signin_service, 'config', side_effect=signin_service.Unavailable('no')):
            self.assertEqual(block.sync(), ['pm@x'])
        self.assertEqual((self.told(), block._told()), ([], {}))

    def test_the_hourly_comparison(self):
        block.sync()
        self.told()
        self.rows = [{'username': 'PM@x', 'attributes': {'unformat_browser_block': {'until': 0, 'by': 'erp'}}}, {'username': 'hr@x', 'attributes': {}}]
        block.compare(), block.sync()
        self.assertEqual(self.told(), [], 'as told')
        for mark in (None, {'until': int(time.time()) + 9, 'by': 'someone'}):
            self.rows[0]['attributes'] = {'unformat_browser_block': mark}
            block.compare(), block.sync()
            self.assertEqual(self.told(), [('block', 'pm@x', False)], mark)
        self.rows[0]['attributes'] = {'unformat_browser_block': {'until': int(time.time()) + 900, 'by': 'server'}}
        block.compare(), block.sync()
        self.assertEqual(self.told(), [], 'a pass from the command line there stays')
        self.rows = [{'username': 'hr@x', 'attributes': {'unformat_browser_block': {'until': 0}}}]
        block.compare(), block.sync()
        self.assertEqual(self.told(), [('unblock', 'hr@x', False)], 'a mark nobody here made')
        with mock.patch.object(signin_service, 'client', side_effect=signin_service.Unavailable('down')):
            block.compare(), block.sync()
        self.assertEqual(self.told(), [], 'a list that cannot be read changes nothing')

    def row(self, new=False, changed=True, before=None, **values):
        model = types.ModuleType('frappe.model.document')
        model.Document = type('Document', (), {})
        with mock.patch.dict(sys.modules, {'frappe.model.document': model}):
            sys.modules.pop(ROW, None)
            made = importlib.import_module(ROW).PCBrowserBlock()
            sys.modules.pop(ROW, None)
        made.__dict__.update({'user': 'pm@x', 'pass_until': None, 'pass_reason': None, 'off_reason': None, 'pass_ends': None, 'off_reason_at': str(self.epoch('2026-12-02 10:30:00')), 'flags': Bag(), 'is_new': lambda: new, 'get_doc_before_save': lambda: before,
                              'has_value_changed': lambda key: key in changed if isinstance(changed, tuple) else changed, **values})
        return made

    def test_the_lists_record(self):
        fake.session = Bag(user='admin@x')
        notes = []
        with mock.patch.object(ownership, 'tell', side_effect=lambda people, code, **v: notes.append((people, owner_rules.text(code, **v))) or 1), \
                mock.patch.object(ownership, 'users', return_value=['owner@x']), \
                mock.patch.object(ownership, 'full_name', side_effect=lambda u: {'admin@x': 'Ravi', 'pm@x': 'Priya'}[u]), \
                mock.patch.object(fake, 'throw', side_effect=lambda text, *_: (_ for _ in ()).throw(ValueError(text))):
            for code, row, step in (('pass_too_long', self.row(pass_until='2026-12-03 11:00:01', pass_reason='x'), 'validate'),
                                    ('pass_needs_reason', self.row(pass_until='2026-12-02 14:30:00', pass_reason=' '), 'validate'),
                                    ('pass_needs_reason', self.row(pass_until='2026-12-02 14:30:00', pass_reason='old', changed=('pass_until',)), 'validate'),
                                    ('off_needs_reason', self.row(off_reason='old', off_reason_at=str(self.epoch('2026-12-02 09:59:00'))), 'on_trash'),
                                    ('off_needs_reason', self.row(off_reason='old', off_reason_at=None), 'on_trash'),
                                    ('off_needs_reason', self.row(off_reason=' \n'), 'on_trash')):
                with self.assertRaises(ValueError):
                    getattr(row, step)()
                self.assertEqual(fake.local.response['code'], code)
            with mock.patch.object(block, 'why_not', return_value='last_administrator'), self.assertRaises(ValueError):
                self.row(new=True).validate()
            self.assertEqual((notes, self.jobs), ([], []))
            given = self.row(pass_until='2026-12-02 14:30:00', pass_reason='laptop\nbroken')
            given.validate(), given.on_update()
            self.assertEqual(notes.pop(), (['owner@x'], 'Ravi gave Priya a pass for normal browsers until 14:30. Reason: laptop broken.'))
            same = self.row(pass_until='2026-12-02 14:30:00', changed=False)
            same.validate(), same.on_update()
            self.assertEqual(notes, [], 'saved again, nothing new')
            emptied = self.row(pass_reason='old', off_reason='old', changed=('pass_until',))
            emptied.validate()
            self.assertEqual((emptied.pass_reason, emptied.off_reason), (None, None), 'an old reason serves nothing new')
            with mock.patch.object(ownership, 'tell', return_value=0), mock.patch.object(fake, 'msgprint', create=True) as shown:
                given.validate(), given.on_update()
            shown.assert_called_once_with('owner_not_told')
            self.assertEqual(fake.local.response['code'], 'owner_not_told')
            self.jobs.pop()
            gone = self.row(off_reason='left the field')
            gone.on_trash(), gone.after_delete()
            self.assertEqual(notes, [(['owner@x'], 'Ravi took Priya off the list. Priya can use any browser now. Reason: left the field.')])
            self.assertEqual([m for m, _ in self.jobs], [block.JOB] * 3)

    def test_a_new_time_zone_makes_no_pass_longer(self):
        """The site's clock goes back 18 hours, as with another zone in System Settings: the pass ends when it was to end."""
        with mock.patch.object(ownership, 'tell', return_value=1), mock.patch.object(ownership, 'users', return_value=['owner@x']), \
                mock.patch.object(ownership, 'full_name', side_effect=str):
            given = self.row(pass_until='2026-12-02 14:30:00', pass_reason='laptop broken')
            given.validate()
            ends = str(self.epoch('2026-12-02 14:30:00'))
            self.assertEqual(given.pass_ends, ends)
            before = Bag(pass_ends=ends, off_reason_at='7')
            for sent in (str(int(ends) + 900000), None):      # what a caller sends for the hidden fields counts for nothing
                again = self.row(pass_until='2026-12-02 14:30:00', changed=False, before=before, pass_ends=sent, off_reason='x', off_reason_at=str(self.epoch('2026-12-02 11:00:00')))
                again.validate()
                self.assertEqual((again.pass_ends, again.off_reason_at), (ends, None))
            sent = self.row(pass_ends=ends, off_reason='left', changed=('off_reason',), before=before)
            sent.validate()
            self.assertEqual((sent.pass_ends, sent.off_reason_at), (None, str(self.epoch('2026-12-02 11:00:00'))))
        self.people['pm@x'] = '2026-12-02 14:30:00'
        with mock.patch.object(block, 'switched_on', return_value=True):
            self.assertFalse(block.blocked('pm@x'))
            gates.NOW[0] = datetime.datetime(2026, 12, 2, 14, 31)
            with mock.patch.object(gates.utils, 'now_datetime', lambda: gates.NOW[0] - datetime.timedelta(hours=18)):
                block.forget_list()
                self.assertTrue(block.blocked('pm@x'))
                self.assertTrue(block.wanted()['pm@x'].startswith('ended '))
        with mock.patch.object(fake, 'get_all', side_effect=lambda *a, **k: [{'user': 'pm@x', 'pass_until': '2030-01-01 00:00:00', 'pass_ends': None}]):
            block.forget_list()
            self.assertEqual(block.listed(), {'pm@x': ''}, 'a time written around the form is no pass')


@unittest.skipUnless(shutil.which('node'), 'needs node')
class ThePage(unittest.TestCase):
    RUN = r"""
const calls=[],t={hidden:true},w={hidden:false};let sent=null;const el=()=>({append(...a){(this.kids=this.kids||[]).push(...a);}});
globalThis.document={getElementById:id=>id==='w'?w:t,createElement:el,body:{append(f){sent=f;}}};globalThis.HTMLFormElement=function(){};HTMLFormElement.prototype.submit=function(){this.done=true;};
globalThis.setTimeout=(f)=>{setImmediate(f);};let left=MISSES;
globalThis.fetch=async(url,init)=>{calls.push([url,init.headers]);if(url.includes('no_client'))return{ok:true,json:async()=>({})};
 if(left-->0)throw new Error('down');return{ok:true,json:async()=>({machine_key:'mk',name:'n',signature:'sig'})};};
globalThis.window=CLIENT?{desktopClient:{helper:()=>({base:'http://127.0.0.1:5',token:'T'})}}:{};
SCRIPT
setTimeout(()=>{},0);process.on('exit',()=>console.log(JSON.stringify({calls,text:!t.hidden,wait:!w.hidden,form:sent&&sent.done&&[sent.action,Object.fromEntries(sent.kids.map(k=>[k.name,k.value]))]})));
"""

    def run_page(self, client, misses=0):
        script = re.search(r'<script>(.*)</script>', block.page('c' * 64, '</script>'), re.S).group(1)
        self.assertNotIn('</script>', script)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'p.js'
            path.write_text(self.RUN.replace('SCRIPT', script).replace('CLIENT', client).replace('MISSES', str(misses)), encoding='utf-8')
            done = subprocess.run(['node', str(path)], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr[:500])
        return json.loads(done.stdout)

    def test_a_browser_shows_the_text(self):
        got = self.run_page('false')
        self.assertEqual((got['text'], got['wait']), (True, False))
        self.assertIsNone(got['form'])
        self.assertEqual([c[0].rsplit('.', 1)[1] for c in got['calls']], ['no_client'])

    def test_our_client_asks_its_node_and_sends_the_proof(self):
        for misses in (0, 3):
            got = self.run_page('true', misses)
            self.assertEqual((got['text'], got['wait']), (False, True))
            self.assertEqual(got['form'], ['/api/method/erpnext_drive_integrations.portal.browser_block.prove', {
                'challenge': 'c' * 64, 'csrf_token': '</script>', 'machine_key': 'mk', 'name': 'n', 'signature': 'sig'}])
            self.assertEqual(got['calls'][-1][1]['X-Thinclient-Web-Token'], 'T')

    def test_a_node_that_never_answers_still_ends_in_a_refusal(self):
        self.assertEqual(self.run_page('true', 99)['form'][1]['signature'], '')


if __name__ == '__main__':
    unittest.main()
