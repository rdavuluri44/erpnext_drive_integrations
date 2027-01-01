"""The second check of who is signed in (P198): the real `portal.same_person` and `portal.sso` on the fake site of
`test_presence_gates`, and every route of the proxy to the business system read from its files.

These checks fail if a route lets a browser send the sign-in service's name itself; if two accounts with one e-mail address
count as one person; if the same account, an unlock, a missing name, an open page or a program with its own token looks like a
difference; if an administrator acting as somebody else is not seen; if `watch` ends a session or reports more than once a
day or names a page; if `on` ends more than a few sessions in an hour, or ends one where only the set-up differs; or if an error
stops anybody. Written with AI assistance (Claude).
"""
import datetime
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402

from erpnext_drive_integrations.custom_hr import access, app_settings, ownership  # noqa: E402
from erpnext_drive_integrations.portal import browser_block, same_person, sso  # noqa: E402

fake, Bag = gates.fake, gates.Bag
ROOT = Path(__file__).resolve().parents[1]
MINE, THEIRS = 'a' * 64, 'b' * 64


class Redirected(Exception):
    pass


class Page(Exception):
    pass


class Case(gates.Site):
    def setUp(self):
        super().setUp()
        self.how, self.jobs, self.jar = 'watch', [], {}
        kept = {}
        cache = types.SimpleNamespace(get_value=lambda key, use_local_cache=True: kept.get(key), ping=lambda: True, delete_value=lambda key: kept.pop(key, None),
                                      set_value=lambda key, value, expires_in_sec=None: kept.update({key: value}))
        self.kept = kept
        for patch in (mock.patch.object(app_settings, 'value', side_effect=lambda key: {same_person.SETTING: self.how}.get(key, 'no')),
                      mock.patch.object(fake, 'cache', cache), mock.patch.object(sso, 'cookie', side_effect=lambda name, value, **k: self.jar.update({name: value})),
                      mock.patch.object(sso, 'redirect', side_effect=lambda url: (_ for _ in ()).throw(Redirected(url))),
                      mock.patch.object(fake, 'enqueue', side_effect=lambda method, **kw: self.jobs.append((method, kw)))):
            patch.start()
            self.addCleanup(patch.stop)

    def signed_in(self, user='pm@x', sub=MINE, name='pm', sid='s', **claims):
        fake.session = Bag(user=user, sid=sid)
        fake.flags.cloud_oidc_claims = {'sid': 'oidc-' + sid, 'sub': sub, 'preferred_username': name, **claims}
        fake.local.request = fake.request = types.SimpleNamespace(path='/x', method='GET', headers={}, cookies={})
        sso.on_session_creation(types.SimpleNamespace(user=user))
        fake.flags.cloud_oidc_claims = None
        self.jobs.clear()

    def callback(self, user='pm@x', **claims):
        """The sign-in service's answer comes back; "stored" says whether anything of the person was looked up or made."""
        self.stored = []
        claims = {'sid': 'x', 'sub': MINE, 'cloud_approved': True, **claims}
        web = types.SimpleNamespace(access_token_response=types.SimpleNamespace(text='{"id_token": "x"}'), get=lambda *a, **k: types.SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: {'email': user, 'sub': MINE}))
        cookies = {sso.BROWSER_COOKIE: self.raw} if getattr(self, 'raw', '') else {}
        fake.local.request = fake.request = types.SimpleNamespace(path='/api/method/' + sso.__name__ + '.callback', method='GET', headers={}, cookies=cookies)
        fake.local.response, fake.local.headers = {}, {}
        with mock.patch.object(sso, 'is_callback', return_value=True), mock.patch.object(sso, 'consume_oauth_state', return_value='/x'), \
                mock.patch.object(sso, 'decode_token', return_value=claims), mock.patch.object(sso, 'get_oauth2_flow', return_value=types.SimpleNamespace(get_auth_session=lambda **_: web)), \
                mock.patch.object(sso, 'get_oauth2_providers', return_value={'authentik': {'api_endpoint': 'x'}}), \
                mock.patch.object(sso, 'ensure_app_user', side_effect=lambda *a: self.stored.append('user')), \
                mock.patch.object(sso, 'complete_signin', side_effect=lambda *a: self.stored.append('session')):
            sso.callback('code', 'state')

    def ask(self, uid=MINE, name='pm', path='/desk/x', **headers):
        """One request as the business system gets it from the proxy. True: it went through."""
        fake.local.request = fake.request = types.SimpleNamespace(path=path, method='GET', headers={}, cookies={})
        fake.local.headers = {k: v for k, v in {'X-Authentik-Uid': uid, 'X-Authentik-Username': name, **headers}.items() if v is not None}
        fake.form_dict = Bag()
        fake.local.login_manager = types.SimpleNamespace(logout=lambda: setattr(fake, 'session', Bag(user='Guest')))
        try:
            sso.before_request()
        except (Redirected, fake.AuthenticationError) as end:
            return str(end)
        return True

    def codes(self):
        return [kw['code'] for _, kw in self.jobs]


class WhatDiffers(Case):
    def test_the_same_account_never_differs(self):
        self.signed_in()
        for uid, name in ((MINE, 'pm'), (MINE, 'renamed'), (None, None), ('', '')):
            self.assertTrue(self.ask(uid, name) is True)
        self.assertEqual(self.jobs, [])

    def test_the_newest_sign_in_of_a_person_without_a_session(self):
        """For the name a thin client draws (web_app.person_on_screen): not another person's, not one that was ended."""
        self.assertIsNone(sso.newest_signin_name('pm@x'))
        self.signed_in(name='pm-before', sid='1')
        self.signed_in(name='pm', sid='2')
        self.signed_in(user='other@x', name='other', sid='3')
        self.assertEqual([sso.newest_signin_name(u) for u in ('pm@x', 'other@x', 'nobody@x')], ['pm', 'other', None])
        with sso.registry() as db:
            db.execute("UPDATE browsers SET revoked=1 WHERE id IN (SELECT browser FROM sessions WHERE signin_name='pm')")
        self.assertNotEqual(sso.newest_signin_name('pm@x'), 'pm')

    def test_an_unlock_by_the_same_account_is_no_difference(self):
        """The lock's own browser signs in at the sign-in service; the gateway goes on saying the same account."""
        self.how = 'on'
        self.signed_in(unformat_session='aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa')
        self.assertIs(self.ask(), True)
        self.assertEqual(self.jobs, [])

    def test_two_accounts_with_one_address_are_two(self):
        self.signed_in(user='shared@x')
        self.assertIs(self.ask(THEIRS, 'other', **{'X-Authentik-Email': 'shared@x'}), True, 'watch: nothing ends')
        self.assertEqual(self.jobs, [(same_person.JOB, {'queue': 'short', 'enqueue_after_commit': False, 'user': 'shared@x', 'code': 'other_account'})])

    def test_a_session_without_a_number_is_compared_by_its_sign_in_name(self):
        for sub, kept, says, code in (('', 'pm', 'other', ['other_account']), ('', 'pm', 'PM', []), ('', '', 'other', []), (MINE, '', 'other', ['old_session'])):
            self.signed_in(sub=sub, name=kept, sid=f'{sub}{kept}{says}')
            self.kept.clear()
            self.ask(THEIRS, says)
            self.assertEqual(self.codes(), code, (sub, kept, says))

    def test_an_administrator_acting_as_somebody_else(self):
        """At the gateway, in a browser whose session here is the administrator's own: another account."""
        self.signed_in(user='admin@x', name='admin')
        self.ask(THEIRS, 'pm')
        self.assertEqual(self.codes(), ['other_account'])

    def test_where_nobody_asked_the_sign_in_service_nothing_is_compared(self):
        self.signed_in()
        for path in ('/signed-in', '/mail-signed-in', '/assets/x.js', '/api/method/erpnext_drive_integrations.portal.sso.session_status'):
            self.ask(THEIRS, 'other', path=path)
        self.assertEqual(self.jobs, [])
        fake.session = Bag(user='Guest', sid='Guest')
        self.ask(THEIRS, 'other', Authorization='Bearer real')
        self.assertEqual(self.jobs, [], 'a program with only its token has no browser session to compare')

    def test_a_header_beside_the_cookie_hides_nothing(self):
        """Frappe v16.63.1 goes on with the cookie's person for an unknown token and for a header that is none."""
        self.how = 'on'
        for junk in ('Bearer junk', 'junk', 'Basic x', 'token x', ''):
            self.signed_in(sid='j' + junk)
            self.assertEqual(self.ask(THEIRS, 'other', Authorization=junk), sso.FINISH, junk)


class Acting(Case):
    BY = {'unformat_acting': True, 'unformat_acting_by': {'name': 'MD', 'username': 'md'}}
    TEXT = 'MD tried to open the Desk as Ravi on 27 December at 14:30. It was refused.'

    def setUp(self):
        super().setUp()
        self.pages, self.mails, self.owner = [], [], True
        self.at = datetime.datetime(2026, 12, 27, 14, 30)

        def answer(html, status):
            self.pages.append((html, status))
            raise Page(status)
        for patch in (mock.patch.object(browser_block, 'answer', side_effect=answer), mock.patch.object(ownership, 'users', return_value=['owner@x']),
                      mock.patch.object(ownership, 'full_name', side_effect=lambda user: {'pm@x': 'Ravi', 'owner@x': 'Ravi'}.get(user, user)),
                      mock.patch.object(sys.modules['frappe.utils'], 'now_datetime', side_effect=lambda: self.at),
                      mock.patch.object(fake, 'sendmail', create=True, side_effect=lambda **kw: self.mails.append(kw)),
                      mock.patch.object(access, 'is_owner', side_effect=lambda *a: self.owner)):
            patch.start()
            self.addCleanup(patch.stop)

    def refused(self, user='pm@x', **claims):
        with self.assertRaises(Page):
            self.callback(user, **{**self.BY, **claims})
        self.assertEqual(self.stored, [], 'before anything is stored')
        with sso.registry() as db:
            self.assertEqual([db.execute(f'SELECT COUNT(*) c FROM {t}').fetchone()['c'] for t in ('sessions', 'browsers')], [0, 0])

    def test_always_refused_whatever_the_setting(self):
        for how in ('off', 'watch', 'on'):
            self.how = how
            self.refused()
            html, status = self.pages[-1]
            self.assertIn('You cannot open the Desk as Ravi. Sign in as yourself.', html)
            self.assertEqual(status, 403)
        for claims in ({}, {'unformat_acting': False}, {'unformat_acting': 'yes'}):
            self.callback(**claims)
            self.assertEqual(self.stored, ['user', 'session'], claims)

    def test_the_owner_is_told_once_by_mail_and_in_the_desk(self):
        for user in ('pm@x', 'owner@x'):        # also when it was the owner
            self.mails.clear()
            self.refused(user), self.refused(user)
            with mock.patch.object(app_settings, 'alert') as inbox:
                same_person.tell(), same_person.tell()
            self.assertEqual([(m['recipients'], m['subject'], m['message']) for m in self.mails], [(['owner@x'], self.TEXT, self.TEXT)])
            self.assertEqual([c.args[1:] for c in inbox.call_args_list], [(self.TEXT, '')])
            (note,), ok = same_person.news()['news'], same_person.news()['ok']
            self.assertEqual((ok, note['event'], note['text']), (True, 'acting_refused', self.TEXT))
            self.owner = False
            same_person.seen(note['id'])
            self.assertEqual(same_person.news(), {'ok': False, 'news': []}, 'nobody else reads or clears it')
            self.owner = True
            self.assertEqual(len(same_person.news()['news']), 1)
            same_person.seen(note['id'])
            self.assertEqual(same_person.news()['news'], [])
        self.assertEqual([method for method, _ in self.jobs], [same_person.TELL_JOB] * 2)

    def test_also_in_the_browser_where_the_administrator_is_signed_in(self):
        """The usual case: their own Desk is open beside it. It stays, and nobody is sent to the sign-out."""
        self.raw = 'c' * 64
        with sso.registry() as db:
            db.execute('INSERT INTO browsers(id,user,created) VALUES(?,?,1)', (sso.digest(self.raw), 'admin@x'))
        with self.assertRaises(Page):
            self.callback(**self.BY)
        self.assertEqual((self.stored, len(same_person.news()['news'])), ([], 1))
        with sso.registry() as db:
            self.assertEqual(db.execute('SELECT revoked FROM browsers').fetchone()['revoked'], 0)

    def test_another_administrator_or_later_is_told_again(self):
        self.refused()
        self.refused(unformat_acting_by={'name': 'MD', 'username': 'md2'})
        with mock.patch('time.time', return_value=time.time() + same_person.REPEAT + 5):
            self.refused()
        self.assertEqual(len(same_person.news()['news']), 3)

    def test_what_is_down_changes_nothing_about_the_refusal(self):
        with mock.patch.object(fake, 'enqueue', side_effect=OSError):
            self.refused()
        with mock.patch.object(fake, 'sendmail', side_effect=OSError), mock.patch.object(app_settings, 'alert'):
            same_person.tell()
        self.assertEqual(self.mails, [])
        with mock.patch.object(app_settings, 'alert'):
            same_person.tell()
        self.assertEqual(len(self.mails), 1, 'the next minute')
        with mock.patch.object(same_person, '_tries', side_effect=OSError), mock.patch.object(fake, 'log_error') as logged:
            self.refused('hr@x')
        self.assertEqual(logged.call_args.kwargs['message'], 'hr@x')

    def test_a_name_from_the_sign_in_service_is_made_plain(self):
        self.refused(unformat_acting_by={'name': '<b>M\nD</b>' + 'x' * 200, 'username': 7})
        self.refused('hr@x', unformat_acting_by='no')
        texts = [note['text'] for note in same_person.news()['news']]
        self.assertTrue(any(t.startswith('<b>MD</b>x') and len(t) < 200 for t in texts))
        with mock.patch.object(app_settings, 'alert'):
            same_person.tell()
        self.assertNotIn('<b>', ''.join(m['message'] for m in self.mails))

    def test_a_missing_claim_is_seen_on_the_server(self):
        self.signed_in(sid='without')
        self.signed_in(sid='with', unformat_acting=False)
        self.assertEqual(same_person.check(), {'clean': False, 'setting': 'watch', 'sign_ins': 2, 'without_the_claim': 1, 'differences': {}})

    def test_the_check_before_a_release(self):
        self.assertFalse(same_person.check()['clean'], 'nobody signed in: it shows nothing')
        self.signed_in(unformat_acting=False)
        self.assertTrue(same_person.check()['clean'])
        self.how = 'off'
        self.assertFalse(same_person.check()['clean'], 'nothing was compared')
        self.how = 'on'
        with mock.patch.object(app_settings, 'alert'):
            same_person.report('pm@x', 'old_session')
            self.assertTrue(same_person.check()['clean'], 'signed in before the release')
            for code in ('other_account', 'not_comparable'):
                same_person.report('pm@x', code)
                self.assertFalse(same_person.check()['clean'])
        self.assertEqual(same_person.check()['differences'], {'old_session': 1, 'other_account': 1, 'not_comparable': 1})

    def test_set_below_on_the_owner_and_the_administrators_are_told(self):
        with mock.patch.object(app_settings, 'alert') as inbox, mock.patch.object(ownership, 'users', return_value=['owner@x']), \
                mock.patch.object(ownership, 'tell', return_value=1) as told:
            for how in ('watch', 'off', 'on'):
                same_person.lowered(how)
        self.assertEqual([call.kwargs['line'] for call in told.call_args_list], ['signin_person_check_lowered: watch', 'signin_person_check_lowered: off'])
        self.assertEqual([call.args[3] for call in inbox.call_args_list], ['open', 'open', 'resolved'])


class TheModes(Case):
    def test_one_difference_does_not_hide_another(self):
        self.signed_in()
        self.ask(THEIRS, 'other')
        self.signed_in(sid='2', name='')
        self.ask(THEIRS, 'other')
        self.assertEqual(self.codes(), ['old_session'])

    def test_one_person_does_not_use_up_the_limit(self):
        self.how = 'on'
        for number in range(12):
            self.signed_in(sid=f'same{number}')
            self.assertEqual(self.ask(THEIRS, 'other'), sso.FINISH, number)
        said = []
        for number in range(7):
            self.signed_in(user=f'p{number}@x', sid=str(number), name=f'p{number}')
            self.ask(THEIRS, 'other')
            said += self.codes()
        self.assertEqual(said.count('limit_reached'), 1, 'the administrators hear it, once an hour')

    def test_the_setting(self):
        setting = app_settings.BY_KEY[same_person.SETTING]
        self.assertEqual((setting.default, setting.choices, setting.owner_only, setting.phone), ('on', ('off', 'watch', 'on'), True, False))

    def test_watch_reports_once_a_day_without_the_page(self):
        self.signed_in()
        for path in ('/desk/secret-page', '/desk/other'):
            self.assertIs(self.ask(THEIRS, 'other', path=path), True)
        (_, said), = self.jobs
        self.assertNotIn('secret', str(said))
        with mock.patch.object(app_settings, 'alert') as inbox:
            same_person.report(said['user'], said['code'])
        self.assertEqual(inbox.call_args.args[1:], ('signin_person_differs', 'pm@x: other_account'))

    def test_off_does_nothing(self):
        self.how = 'off'
        self.signed_in()
        self.ask(THEIRS, 'other')
        self.assertEqual(self.jobs, [])

    def test_on_ends_the_session_and_the_gateways_too(self):
        self.how = 'on'
        self.signed_in()
        self.assertEqual(self.ask(THEIRS, 'other'), sso.FINISH, 'or the same two names would meet again')
        self.assertEqual((fake.session.user, self.jar[sso.PENDING_COOKIE]), ('Guest', '1'))
        self.signed_in(sid='call')
        self.assertIn('ended', self.ask(THEIRS, 'other', path='/api/method/x'))
        self.signed_in(sid='again', sub=THEIRS, name='other')
        self.assertIs(self.ask(THEIRS, 'other'), True)

    def test_on_never_ends_what_only_the_set_up_tells_apart(self):
        self.how = 'on'
        self.signed_in()
        self.assertIs(self.ask(THEIRS, 'pm'), True)
        self.signed_in(user='hr@x', name='hr', sid='2')
        self.assertIs(self.ask(THEIRS, 'hr'), True)
        self.assertEqual(self.codes(), [], 'one line for everybody, not one for each')
        self.signed_in(sid='old', name='')
        self.assertIs(self.ask(THEIRS, 'other'), True, 'a session from before this check: reported, not ended')

    def test_on_never_signs_everybody_out(self):
        self.how = 'on'
        ended = 0
        for number in range(12):
            self.signed_in(user=f'p{number}@x', sid=str(number), name=f'p{number}')
            ended += self.ask(THEIRS, 'other') is not True
        self.assertEqual(ended, same_person.ENDS_AN_HOUR)

    def test_nor_five_an_hour_for_a_whole_day(self):
        self.how, start, ended = 'on', same_person._now(), []
        for number in range(26):
            self.kept.clear()       # an emptied cache does not begin the day again
            with mock.patch.object(same_person, '_now', return_value=start + number // 3 * 3600):
                self.signed_in(user=f'p{number}@x', sid=str(number), name=f'p{number}')
                ended.append(self.ask(THEIRS, 'other') is not True)
        self.assertEqual((sum(ended), any(ended[10:])), (same_person.ENDS_A_DAY, False))
        self.assertIn(same_person.DAY_LIMIT, self.codes())
        with mock.patch.object(same_person, '_now', return_value=start + 90000 + 9 * 3600):
            self.signed_in(user='later@x', sid='later', name='later')
            self.assertIsNot(self.ask(THEIRS, 'other'), True, 'the next day')
        with mock.patch.object(app_settings, 'alert'), mock.patch.object(ownership, 'users', return_value=['owner@x']), mock.patch.object(ownership, 'tell') as told:
            same_person.report('', same_person.LIMIT)
            told.assert_not_called()
            same_person.report('', same_person.DAY_LIMIT)
            told.assert_called_once_with(['owner@x'], same_person.DAY_LIMIT, line=same_person.DAY_LIMIT)

    def test_an_error_stops_nobody(self):
        self.how = 'on'
        self.signed_in()
        for broken in ('mode', 'difference', '_once', '_may_end'):
            with mock.patch.object(same_person, broken, side_effect=RuntimeError):
                self.assertIs(self.ask(THEIRS, 'other'), True, broken)


class TheRoutes(unittest.TestCase):
    """Every route to the business system asks the sign-in service, or removes the names a browser may have sent."""
    NAMES = {'x-authentik-uid', 'x-authentik-username'}

    def look(self, routers, wares, backend):
        seen = 0
        for name, route in routers.items():
            if not backend(route['service']):
                continue
            used = [wares.get(m.partition('@')[0], {}) for m in route.get('middlewares', [])]
            asks = any(self.NAMES <= {h.lower() for h in (w.get('forwardAuth') or {}).get('authResponseHeaders') or []} for w in used)
            clean = any(self.NAMES <= {h.lower() for h, v in ((w.get('headers') or {}).get('customRequestHeaders') or {}).items() if v == ''} for w in used)
            leaves = any('redirectScheme' in w or (w.get('ipAllowList') or {}).get('sourceRange') == ['127.0.0.1/32'] for w in used)    # or refused
            self.assertTrue(asks or clean or leaves, name)
            seen += 1
        return seen

    def test_production(self):
        routers, wares = {}, {}
        for path in sorted((ROOT / 'deployment/config/proxy').glob('*.y*ml')):
            http = (yaml.safe_load(path.read_text(encoding='utf-8')) or {}).get('http') or {}
            routers.update({f'{path.name}:{k}': v for k, v in (http.get('routers') or {}).items()})
            wares.update(http.get('middlewares') or {})
        self.assertGreater(self.look(routers, wares, lambda service: service.partition('@')[0] == 'public-erp'), 30)

    def test_a_site_from_the_templates(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        import prepare_ingress
        hosts = {name: f'{name}.example.test' for name in ('erp', 'drive', 'office', 'mail', 'dms', 'sso', 'respond')}
        http = prepare_ingress.prepare(ROOT, {'hosts': hosts})['http']
        self.assertGreater(self.look(http['routers'], http['middlewares'], lambda service: service == 'workspace-erp'), 25)


class TheSignInOfAThinClientsSession(gates.Site):
    """`sso.computer_session_current` (P198): a thin client's session opens again only while its own sign-in stands and
    the person signed in on no other computer since."""

    def setUp(self):
        super().setUp()
        self.keys = 'no'
        patch = mock.patch.object(app_settings, 'value', side_effect=lambda key: self.keys if key == 'phone_key_only' else 'no')
        patch.start()
        self.addCleanup(patch.stop)
        self.sign_in(None, sid='one')
        self.mark = sso.digest('one')

    def ask(self):
        return sso.computer_session_current(self.mark, 'pm@x')

    def another(self, sid='two', user='pm@x', device=None, way='browser', revoked=0, more=60):
        """Straight into the registry: also what `end_computers` leaves alone."""
        with sso.registry() as db:
            db.execute("INSERT INTO browsers(id,user,revoked,created) VALUES(?,?,?,1)", (sid, user, revoked))
            created = db.execute("SELECT created FROM sessions WHERE hash=?", (self.mark,)).fetchone()['created'] + more
            db.execute("INSERT INTO sessions(site,hash,browser,oidc_sid,user,created,device,way) VALUES('site1',?,?,?,?,?,?,?)",
                       (sid, sid, 'o' + sid, user, created, device, way))

    def test_it_stands(self):
        self.assertIs(self.ask(), True)
        self.assertIs(sso.computer_session_current(self.mark, 'hr@x'), False)
        self.assertIs(sso.computer_session_current('unknown', 'pm@x'), False)

    def test_a_newer_computer_sign_in_ends_it(self):
        self.sign_in('qr', sid='two')
        self.assertIs(self.ask(), False)

    def test_a_newer_one_counts_also_where_the_browser_was_left_alone_and_when_it_is_over(self):
        for more, revoked in ((60, 0), (0, 0), (60, 1)):
            with self.subTest(more=more, revoked=revoked):
                self.another(sid=f'x{more}{revoked}', more=more, revoked=revoked)
                self.assertIs(self.ask(), False)
                with sso.registry() as db:
                    db.execute("DELETE FROM sessions WHERE hash<>?", (self.mark,))
                self.assertIs(self.ask(), True)

    def test_signing_in_again_in_the_same_browser_is_no_other_computer(self):
        with sso.registry() as db:
            same = 'site,browser,user,sub,device,last_seen,last_address,apple_group,auth_time,amr,login,login_at,idp,way,gate,client,kind,signin_name,acting'
            db.execute(f"INSERT INTO sessions(hash,oidc_sid,created,{same}) SELECT 'again','o-again',created+60,{same} FROM sessions")
        self.assertIs(self.ask(), True)

    def test_what_is_no_newer_computer(self):
        self.another('older', more=-60)
        self.another('colleague', user='hr@x')
        self.another('phone', device='phone', way='phone')
        self.another('app', way='app')
        self.another('elsewhere', way='app-not-a-phone')
        self.assertIs(self.ask(), True)
        self.keys = 'yes'                                      # only the phone app's own key proves a phone
        self.assertIs(self.ask(), False)

    def test_ended_by_an_administrator_or_the_phone(self):
        sso.end_sessions('pm@x')
        self.assertIs(self.ask(), False)

    def test_ended_at_the_sign_in_service(self):
        with sso.registry() as db:
            db.execute("INSERT INTO revoked_oidc VALUES('oidc-one', 1)")
        self.assertIs(self.ask(), False)


if __name__ == '__main__':
    unittest.main()
