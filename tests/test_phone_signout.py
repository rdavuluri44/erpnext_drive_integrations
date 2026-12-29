"""The phone's sign-out signs the person's computers out (P198): the real `portal.phone_signout`, `portal.mobile` and
`portal.sso` on the fake site of `test_presence_gates`, with a temporary sign-in registry.

These checks fail if a sign-out of the phone app (its own, or one the server made) leaves a thin client, our Windows
client or a PC browser signed in; if a renewal, a lost renewal, a token that ran out or a client switched off ends one; if
a token of an ended sign-in, sent again, ends a computer the person signed in on since; if two ends at once count twice; if
a renewal under way outlives the sign-out; if a tablet, another phone, another person or another site is touched; or if the
sign-in service is told to end a session that is not the computer's, leaves what a computer opened in Drive, mail or chat, or
is not asked again after a failure. Written with AI assistance (Claude).
"""
import itertools
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402

from erpnext_drive_integrations.custom_hr import signin_service  # noqa: E402
from erpnext_drive_integrations.portal import mobile, phone_signout, sso  # noqa: E402

fake, Bag = gates.fake, gates.Bag
APP, OLD = 'app-client', 1_000_000
UUIDS = {c: f'{c * 8}-{c * 4}-{c * 4}-{c * 4}-{c * 12}' for c in 'abcdef'}


class Case(gates.Site):
    def setUp(self):
        super().setUp()
        fake.conf = Bag(cloud_sso_enforced=True, cloud_native_mobile_enabled=1, cloud_native_mobile_clients=[APP])
        fake.local.response, fake.form_dict = {}, Bag()
        self.jobs, self.native = [], []
        oauth2 = types.ModuleType('frappe.integrations.oauth2')

        def native(*args, **kwargs):
            self.native.append(fake.form_dict.get('token'))
            if fake.form_dict.get('token') in fake.db.tokens:
                fake.db.tokens[fake.form_dict['token']]['status'] = 'Revoked'
            return 'done'
        oauth2.revoke_token = native
        for patch in (mock.patch.dict(sys.modules, {'frappe.integrations': types.ModuleType('frappe.integrations'),
                                                    'frappe.integrations.oauth2': oauth2}),
                      mock.patch.object(fake, 'enqueue', side_effect=lambda method, **kw: self.jobs.append((method, kw))),
                      mock.patch.object(mobile, 'max_sign_in_days', side_effect=lambda: self.days),
                      mock.patch.object(sso, 'cookie'),
                      mock.patch.object(fake, 'get_all', side_effect=lambda doctype, filters, pluck: [
                          n for n, t in fake.db.tokens.items() if t['status'] == filters['status']
                          and filters.get('user', t['user']) == t['user']])):
            patch.start()
            self.addCleanup(patch.stop)
        self.days = 30
        db, plain, write = fake.db, fake.db.get_value, fake.db.set_value

        def by_refresh(filters):
            return next((n for n, t in db.tokens.items() if t['refresh_token'] == filters['refresh_token']), None)
        db.get_value = lambda doctype, filters, field=None, **k: (
            db.tokens.get(by_refresh(filters)) if doctype == 'OAuth Bearer Token' and isinstance(filters, dict)
            else plain(doctype, filters, field, **k))
        db.set_value = lambda doctype, name, *a, **k: write(doctype, by_refresh(name) if isinstance(name, dict) else name, *a, **k)

    def computer(self, name, user='pm@x', device=None, site='site1', uuid=None, way=None):
        """A signed-in computer (or, with `device`, another browser); its browser's id."""
        fake.local.site = site
        fake.session = Bag(user=user, sid=name)
        fake.flags.cloud_oidc_claims = {'sid': 'oidc-' + name, 'sub': 'sub-' + user, 'unformat_device': device,
                                        'unformat_session': uuid}
        fake.flags.cloud_app_signin, fake.flags.cloud_signin_way = str(way).startswith('app'), way or ('phone' if device else 'browser')   # as sso.callback
        fake.local.request = fake.request = types.SimpleNamespace(path='/x', method='GET', headers={}, cookies={})
        sso.on_session_creation(types.SimpleNamespace(user=user))
        fake.flags.cloud_oidc_claims, fake.flags.cloud_signin_way, fake.local.site = None, None, 'site1'
        with sso.registry() as db:
            return db.execute('SELECT browser FROM sessions WHERE hash=? AND site=?', (sso.digest(name), site)).fetchone()['browser']

    def phone(self, token, user='pm@x', device='phone', parent=None, at=None, browser=None, by_phone=None):
        """A pair of the phone app; without `parent` a new sign-in, from a browser of its own."""
        at = at or int(time.time())
        if parent:
            with sso.registry() as db:
                browser = db.execute('SELECT browser FROM mobile_tokens WHERE hash=?', (mobile.digest(parent),)).fetchone()['browser']
        browser = browser or 'phone-browser-' + token
        with sso.registry() as db:
            db.execute('INSERT OR IGNORE INTO browsers(id,user,created) VALUES(?,?,?)', (browser, user, at))
            db.execute('INSERT INTO mobile_tokens(hash,refresh_hash,site,client,user,browser,oidc_sid,created,signed_in,device,parent)'
                       ' VALUES(?,?,?,?,?,?,?,?,?,?,?)', (mobile.digest(token), mobile.digest('r-' + token), 'site1', APP, user, browser,
                                                          'oidc-' + browser, at, at, device, parent and mobile.digest(parent)))
            if by_phone is not None:
                db.execute('UPDATE mobile_tokens SET by_phone=? WHERE hash=?', (by_phone, mobile.digest(token)))
        fake.db.tokens[token] = Bag(user=user, client=APP, status='Active', refresh_token='r-' + token, expires_in=3600)
        return browser

    def revoke(self, token):
        fake.session, fake.form_dict = Bag(user='Guest', sid='Guest'), Bag(token=token)
        return phone_signout.revoke_token()

    def on(self, browser):
        with sso.registry() as db:
            return not db.execute('SELECT revoked FROM browsers WHERE id=?', (browser,)).fetchone()['revoked']

    def status(self, token):
        return fake.db.tokens[token]['status']

    def refresh(self, token):
        fake.local.request = fake.request = types.SimpleNamespace(
            path='/api/method/frappe.integrations.oauth2.get_token', method='POST')
        fake.form_dict = Bag(grant_type='refresh_token', refresh_token='r-' + token)


class TheAppSignsOut(Case):
    def test_the_computers_end_and_the_answer_is_frappes(self):
        pc, other, there = self.computer('pc'), self.computer('pc-hr', user='hr@x'), self.computer('there', site='site2')
        tablet, apple = self.computer('t', device='tablet'), self.computer('i', device='apple')
        phone = self.phone('t1')
        self.assertEqual(self.revoke('t1'), 'done')
        self.assertEqual(self.native, ['t1'])
        self.assertEqual([self.on(b) for b in (pc, other, there, tablet, apple, phone)], [False, True, True, True, True, True])
        self.assertEqual(self.status('t1'), 'Revoked')
        self.assertIsInstance(sso.ended_at(pc), int)          # the next sign-in there asks for the passkey
        self.assertFalse(sso.ended_by_newer_signin(pc))       # and does not speak of another computer

    def test_the_refresh_token_and_an_older_pair_sign_out_the_whole_sign_in(self):
        for sent in ('r-t2', 't1'):
            with self.subTest(sent):
                self.tearDown()
                self.setUp()
                pc = self.computer('pc')
                self.phone('t1')
                self.phone('t2', parent='t1')
                self.revoke(sent)
                self.assertFalse(self.on(pc))
                self.assertEqual([self.status('t1'), self.status('t2')], ['Revoked'] * 2)

    def test_the_same_token_again_ends_nothing_that_came_after(self):
        self.phone('t1')
        self.computer('pc')
        self.revoke('t1')
        later = self.computer('later')
        for sent in ('t1', 'r-t1', 't1'):
            fake.db.tokens['t1']['status'] = 'Active'          # even if Frappe still called it live
            self.revoke(sent)
        self.assertTrue(self.on(later))

    def test_an_app_token_made_in_a_computers_browser_does_not_keep_it(self):
        """Neither an older nor a newer one; nor does it stand for a newer phone, so every computer ends."""
        for dead, age, way, device in itertools.product((False, True), (60, -60), ('browser', 'app-not-a-phone', 'thin-client', 'windows-client'), (None, 'qr')):
            with self.subTest(dead=dead, age=age, way=way, device=device):
                self.tearDown()
                self.setUp()
                pc = self.computer('pc', way=way, device=device)
                self.phone('t0', device=device, browser=pc, at=int(time.time()) - age, by_phone=0)
                self.phone('t1')
                if dead:
                    fake.db.tokens['t0']['status'] = 'Revoked'
                self.revoke('t1')
                self.assertFalse(self.on(pc))

    def test_a_phones_own_app_is_never_ended_by_a_computer(self):
        """Signed in by QR or passkey, in a browser that says it is a phone, in one that shows the desktop site, and in one that was
        signed in to the ERP before: the app itself fetched the token."""
        for way, device in itertools.product(('app', 'app-not-a-phone', 'phone-browser', 'browser'), (None, 'qr')):
            with self.subTest(way=way, device=device):
                self.tearDown()
                self.setUp()
                app = self.computer('its-browser', way=way, device=device)
                self.phone('own', device=device, browser=app, by_phone=1)
                self.computer('pc')
                self.assertTrue(self.on(app))
                phone_signout.end_computers('pm@x')
                self.assertTrue(self.on(app))

    def test_a_computer_that_came_through_the_apps_address_ends_too(self):
        pc = self.computer('pc', way='app-not-a-phone')
        self.phone('own', device=None, browser=pc, by_phone=0)
        self.computer('newer')
        self.assertFalse(self.on(pc))

    def test_who_fetched_the_token_is_kept(self):
        for agent, said in (('Dalvik/2.1.0 (Linux; U; Android 16; Pixel 9)', 1), ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140', 0), ('', 0)):
            with self.subTest(agent):
                self.tearDown()
                self.setUp()
                self.phone('t1')
                self.refresh('t1')
                fake.local.headers = {'User-Agent': agent}
                self.addCleanup(fake.local.__dict__.pop, 'headers', None)
                with mock.patch.object(fake, 'get_request_header', lambda name, default=None: agent if name == 'User-Agent' else default, create=True):
                    mobile.guard_refresh()
                    mobile.token_created(Bag(client=APP, user='pm@x', access_token='t2', refresh_token='r-t2'))
                with sso.registry() as db:
                    self.assertEqual(db.execute('SELECT by_phone FROM mobile_tokens WHERE hash=?', (mobile.digest('t2'),)).fetchone()['by_phone'], said)

    def test_a_token_that_was_dead_already_ends_nothing(self):
        self.phone('t1')
        fake.db.tokens['t1']['status'] = 'Revoked'
        pc = self.computer('pc')
        self.revoke('t1')
        self.assertTrue(self.on(pc))

    def test_a_guess_another_apps_token_and_no_token_only_reach_frappe(self):
        pc = self.computer('pc')
        self.phone('t1')
        for sent in ('nothing', '', None, 'x' * 5000, 7):
            self.revoke(sent)
        fake.conf.cloud_native_mobile_clients = ['another']
        self.revoke('t1')
        self.assertTrue(self.on(pc))
        self.assertEqual(len(self.native), 6)

    def test_a_pair_thrown_away_after_a_newer_sign_in_ends_nothing(self):
        pc = self.computer('pc')
        self.phone('t1', at=int(time.time()) - 500)
        self.phone('new', at=int(time.time()) - 100)
        self.revoke('t1')
        self.assertTrue(self.on(pc))
        self.assertEqual(self.status('new'), 'Active')
        self.revoke('new')                                     # the phone in use now signs out
        self.assertFalse(self.on(pc))

    def test_an_older_sign_in_renewed_later_is_still_the_older_one(self):
        pc, now = self.computer('pc'), int(time.time())
        self.phone('t1', at=now - 500)
        self.phone('new', at=now - 100)
        self.phone('t2', parent='t1', at=now)
        self.revoke('new')
        self.assertFalse(self.on(pc))
        self.assertEqual(self.status('t2'), 'Active')          # the other phone's work goes on

    def test_a_tablet_is_not_the_phone(self):
        pc = self.computer('pc')
        for device in ('tablet', 'qr'):
            self.phone(device, device=device)
            self.revoke(device)
        self.assertTrue(self.on(pc))
        self.phone('t1')                                       # nor does a tablet signed in later stand for the phone
        self.phone('tablet2', device='tablet')
        self.revoke('t1')
        self.assertFalse(self.on(pc))

    def test_an_error_never_stops_the_apps_sign_out(self):
        self.phone('t1')
        with mock.patch.object(phone_signout, 'end_computers', side_effect=OSError('registry')):
            self.assertEqual(self.revoke('t1'), 'done')
        self.assertEqual(self.status('t1'), 'Revoked')

    def test_two_at_once_count_once(self):
        self.phone('t1')
        self.computer('pc')
        with sso.registry() as db:
            row = db.execute('SELECT * FROM mobile_tokens').fetchone()
        gate, got = threading.Barrier(6), []

        def one():
            gate.wait()
            got.append(len(phone_signout.claim(row)))
        threads = [threading.Thread(target=one) for _ in range(6)]
        [t.start() for t in threads], [t.join() for t in threads]
        self.assertEqual(sorted(got), [0, 0, 0, 0, 0, 1])

    def test_a_renewal_under_way_does_not_outlive_the_sign_out(self):
        self.phone('t1')
        self.refresh('t1')
        mobile.guard_refresh()                                 # the renewal is let through ...
        form = fake.form_dict
        self.revoke('t1')                                      # ... the person signs out ...
        fake.form_dict = form
        with self.assertRaises(fake.AuthenticationError):      # ... and its pair is refused
            mobile.token_created(Bag(client=APP, user='pm@x', access_token='t2', refresh_token='r-t2'))
        # and a pair that was written a moment before the sign-out is dead in the registry, whatever Frappe says
        self.phone('t3')
        with sso.registry() as db:
            row = db.execute('SELECT * FROM mobile_tokens WHERE hash=?', (mobile.digest('t3'),)).fetchone()
        self.assertTrue(mobile.active(row))
        phone_signout.claim(row)
        with sso.registry() as db:
            row = db.execute('SELECT * FROM mobile_tokens WHERE hash=?', (mobile.digest('t3'),)).fetchone()
        self.assertFalse(mobile.active(row))


class TheServerEndsIt(Case):
    def test_each_end_the_server_makes(self):
        def reused():
            self.phone('t2', parent='t1')
            with sso.registry() as db:
                db.execute('UPDATE mobile_tokens SET replaced=1 WHERE hash=?', (mobile.digest('t1'),))
            self.refresh('t1')
            with self.assertRaises(fake.AuthenticationError):
                mobile.guard_refresh()

        def aged(call):
            def run():
                self.days = -1
                self.refresh('t1')
                try:
                    call()
                except fake.AuthenticationError:
                    pass
            return run

        def disabled():
            with mock.patch.object(fake.db, 'get_value', side_effect=lambda doctype, *a, **k: 0 if doctype == 'User' else None):
                mobile.cleanup()

        def by_admin(method):
            def run():
                fake.db.tokens['t1']['status'] = 'Revoked'
                phone_signout.token_changed(Bag(name='t1', client=APP, user='pm@x', status='Active' if method else 'Revoked',
                                                get_doc_before_save=lambda: Bag(status='Active')), method)
            return run

        def at_the_service():
            with mock.patch.object(sso, 'decode_token', return_value={'jti': 'j', 'sid': 'oidc-phone-browser-t1'}):
                sso.backchannel('token')

        def in_its_browser():
            with mock.patch.object(sso, 'browser_id', return_value='phone-browser-t1'), \
                    mock.patch.object(sso, 'redirect'):
                fake.session = Bag(user='Guest')
                sso.finish_logout()
        for name, end in (('copied token', reused), ('too old, at its renewal', aged(lambda: mobile.refuse_expired_refresh())),
                          ('too old, by the minute job', aged(lambda: mobile.cleanup())), ('account disabled', disabled),
                          ('revoked by hand', by_admin(None)), ('deleted by hand', by_admin('on_trash')),
                          ('ended at the sign-in service', at_the_service), ('signed out in its browser', in_its_browser),
                          ('a new phone', lambda: phone_signout.replaced('pm@x'))):
            with self.subTest(name):
                self.tearDown()
                self.setUp()
                pc, other = self.computer('pc'), self.computer('hr', user='hr@x')
                self.phone('t1')
                end()
                self.assertEqual((self.on(pc), self.on(other)), (False, True))
                self.assertEqual(len(self.jobs), 1)

    def test_what_is_no_sign_out(self):
        def renewed():
            self.refresh('t1')
            mobile.guard_refresh()
            mobile.token_created(Bag(client=APP, user='pm@x', access_token='t2', refresh_token='r-t2'))
            fake.db.tokens['t2'] = Bag(user='pm@x', client=APP, status='Active', refresh_token='r-t2', expires_in=3600)

        def lost_answer():
            renewed()
            self.refresh('t1')
            mobile.guard_refresh()
            mobile.token_created(Bag(client=APP, user='pm@x', access_token='t3', refresh_token='r-t3'))
            self.assertEqual(self.status('t2'), 'Revoked')

        def client_off():
            fake.conf.cloud_native_mobile_clients = ['another']
            self.refresh('t1')
            with mock.patch.object(fake.db, 'exists', return_value=True), self.assertRaises(fake.AuthenticationError):
                mobile.guard_refresh()

        def old_record_revoked():
            renewed()
            phone_signout.token_changed(Bag(name='t1', client=APP, user='pm@x', status='Revoked',
                                            get_doc_before_save=lambda: Bag(status='Active')))

        def dead_record_deleted():
            phone_signout.token_changed(Bag(name='t1', client=APP, user='pm@x', status='Revoked'), 'on_trash')
        for name, step in (('renewed', renewed), ('renewed twice', lost_answer), ('client switched off', client_off),
                           ('a renewed record revoked by hand', old_record_revoked), ('a dead record deleted', dead_record_deleted),
                           ('the minute job', lambda: mobile.cleanup())):
            with self.subTest(name):
                self.tearDown()
                self.setUp()
                pc = self.computer('pc')
                self.phone('t1')
                step()
                self.assertTrue(self.on(pc))
                self.assertEqual(self.jobs, [])

    def test_a_computers_own_sign_out_ends_no_other(self):
        a = self.computer('pc')
        with mock.patch.object(sso, 'decode_token', return_value={'jti': 'j', 'sid': 'oidc-other'}):
            sso.backchannel('token')
        self.phone('t1')
        with mock.patch.object(sso, 'browser_id', return_value='a-laptop'), mock.patch.object(sso, 'redirect'):
            fake.session = Bag(user='Guest')
            sso.finish_logout()
        self.assertTrue(self.on(a))
        self.assertEqual(self.status('t1'), 'Active')

    def test_the_hooks_name_what_is_here(self):
        text = (gates.ROOT / 'erpnext_drive_integrations/portal/hooks.py').read_text(encoding='utf-8')
        for name in ('revoke_token', 'token_changed', 'retry'):
            self.assertIn(f'erpnext_drive_integrations.portal.phone_signout.{name}"', text)
            self.assertTrue(callable(getattr(phone_signout, name)))
        signup = (gates.ROOT / 'erpnext_drive_integrations/phone_app/signup.py').read_text(encoding='utf-8')
        self.assertIn('phone_signout.replaced(erp_user(doc))', signup)


class AtTheSignInService(Case):
    """`asked`: what the sign-in service's own part was asked (browser-block, which ends tokens and chat); `gone`: the sessions
    ended through authentik's plain call. `answers`: True, False, or the HTTP status of a failure (None: not reached)."""
    def setUp(self):
        super().setUp()
        self.asked, self.gone, self.answers, self.logged = [], [], [], []
        row = lambda c, system, user=5: {'uuid': UUIDS[c], 'user': user, 'user_agent': {'os': {'family': system}}}
        self.rows = [row('a', 'Windows'), row('b', 'Linux'), row('c', 'Android'), row('d', 'Windows', 6), row('e', 'iOS'),
                     {'uuid': UUIDS['f'], 'user': 5}]
        module = types.ModuleType('erpnext_drive_integrations.phone_app.signup_authentik')
        module.SigninServiceError = type('SigninServiceError', (Exception,), {})
        import erpnext_drive_integrations.phone_app as package

        def call(method, path, data=None, ok=()):
            if method == 'DELETE':
                self.gone.append(next(c for c in UUIDS if UUIDS[c] in path))
                return None
            answer = self.answers.pop(0) if self.answers else True
            if not isinstance(answer, bool):
                error = module.SigninServiceError('down')
                error.status = answer
                raise error
            query = {k: v[0] for k, v in parse_qs(path.partition('?')[2]).items()}
            self.assertEqual((query['person'], query['action']), ('5', 'end'))
            self.asked.append(query['sessions'])
            return {'passing': answer}
        for patch in (mock.patch.dict(sys.modules, {module.__name__: module}), mock.patch.object(package, 'signup_authentik', module, create=True),
                      mock.patch.object(signin_service, 'account', return_value={'pk': 5, 'username': 'pm@x'}), mock.patch.object(phone_signout.time, 'sleep'),
                      mock.patch.object(fake, 'log_error', side_effect=lambda title=None, message=None: self.logged.append(title), create=True),
                      mock.patch.object(signin_service, 'client', return_value=types.SimpleNamespace(call=call, pages=lambda path: self.rows))):
            patch.start()
            self.addCleanup(patch.stop)

    def sign_out(self, *answers, uuid=UUIDS['a']):
        """A computer (or two), the phone signs out, and the job runs."""
        self.answers = list(answers)
        self.computer('pc', uuid=uuid)
        self.phone('t1')
        self.revoke('t1')
        (method, kwargs), = self.jobs
        self.assertEqual(method, phone_signout.JOB)
        self.assertEqual((kwargs.pop('queue'), kwargs.pop('enqueue_after_commit')), ('short', False))
        return phone_signout.end_signin_sessions(**kwargs)

    def commit(self):
        pass

    def left(self, later=None):
        """The ends that wait; with `later`, `retry` runs that many seconds after them first."""
        if later is not None:
            now = time.time()
            with mock.patch.object(phone_signout.time, 'time', return_value=now + later):
                with mock.patch.object(fake.db, 'commit', self.commit, create=True):
                    phone_signout.retry()
        phone_signout._ends()
        return [row['sessions'] for row in phone_signout._ends('SELECT * FROM signin_ends')]

    def test_exactly_the_computers_session_ends_with_what_it_opened(self):
        self.computer('tablet', device='tablet', uuid=UUIDS['c'])
        self.computer('other', user='hr@x', uuid=UUIDS['d'])
        self.sign_out()
        self.assertEqual((self.asked, self.gone, self.left()), ([UUIDS['a']], [], []))

    def test_without_its_name_every_one_but_the_phones_ends(self):
        self.sign_out(uuid=None)
        self.assertEqual((self.asked, self.left()), ([','.join(UUIDS[c] for c in 'abf')], []))

    def test_someone_elses_session_never_ends(self):
        self.sign_out(False, False, False, uuid=UUIDS['d'])
        self.assertEqual(self.gone, [])

    def test_a_chat_that_does_not_answer_is_asked_again_until_it_does(self):
        self.sign_out(False, False, False)
        self.assertEqual((len(self.asked), self.left()), (3, [UUIDS['a']]))
        self.assertEqual(self.left(later=10), [UUIDS['a']])
        self.assertEqual(len(self.asked), 3, 'the job may still be at it')
        self.answers = [False]
        self.assertEqual(self.left(later=60), [UUIDS['a']])
        self.assertEqual(self.left(later=120), [])
        self.assertEqual(self.asked, [UUIDS['a']] * 5)

    def test_a_service_that_is_down_is_asked_again_and_keeps_its_sessions_until_then(self):
        self.sign_out(None, 502)
        self.assertEqual((self.asked, self.gone, self.left()), ([UUIDS['a']], [], []), 'a session ended plainly would leave its tokens')

    def test_at_the_last_try_of_the_job_at_least_the_sessions_end(self):
        self.sign_out(None, None, None)
        self.assertEqual((self.gone, self.left(), len(self.logged)), (['a'], [UUIDS['a']], 1))
        self.assertEqual(self.left(later=60), [])

    def test_a_job_that_was_lost_is_made_up_for(self):
        self.computer('pc', uuid=UUIDS['a'])
        self.phone('t1')
        with mock.patch.object(fake, 'enqueue', side_effect=OSError('queue')):
            self.assertEqual(self.revoke('t1'), 'done')
        self.assertEqual((self.left(later=60), self.asked), ([], [UUIDS['a']]))

    def test_a_sign_in_service_without_our_part(self):
        self.sign_out(404)
        self.assertEqual((self.gone, self.left()), (['a'], []))
        self.assertEqual(self.logged, ['P198: the browser block at the sign-in service'], 'and it is said')

    def test_trying_ends_after_a_day_and_is_said(self):
        self.sign_out(False, False, False)
        self.answers = [False] * 9
        for later in (3700, 3800, 7000):
            self.left(later=later)
        self.assertEqual(len(self.asked), 4, 'after an hour: once an hour')
        self.assertEqual((self.left(later=86500), self.logged[-1]), ([], 'P198: a sign-out was not finished'))

    def test_one_that_never_succeeds_does_not_hold_up_the_others(self):
        for n in range(5):
            phone_signout._remember(f'p{n}@x', UUIDS['a'])
        self.answers = [None] * 3
        self.assertEqual(len(self.left(later=60)), 5)
        self.assertEqual(len(self.left(later=61)), 3, 'the two it had not come to')

    def test_no_computer_no_job(self):
        self.phone('t1')
        self.revoke('t1')
        self.assertEqual((self.jobs, self.left()), ([], []))

    def test_many_sessions_go_in_parts(self):
        phone_signout.end_there('pm@x', ','.join([UUIDS['a']] * 120), 1)
        self.assertEqual([len(part.split(',')) for part in self.asked], [50, 50, 20])

    def test_everything_ends_for_end_all_sessions(self):
        self.assertTrue(phone_signout.end_everything('pm@x'))
        self.assertEqual((self.asked, self.gone, self.left()), (['all'], [], []))

    def test_everything_that_is_not_done_goes_on_and_ends_no_later_sign_in_plainly(self):
        self.answers = [False]
        self.assertFalse(phone_signout.end_everything('pm@x'))
        self.assertEqual((sorted(self.gone), self.left()), (['a', 'b', 'c', 'e', 'f'], ['all']))
        self.gone.clear()
        self.answers = [False]
        self.assertEqual((self.left(later=60), self.gone), (['all'], []))
        self.assertEqual((self.left(later=120), self.gone), ([], []))
        self.answers = [None]
        self.assertFalse(phone_signout.end_everything('pm@x'), 'not reached')

    def test_everything_says_what_is_left(self):
        for answers, said, left in (([True], 'done', []), ([False], 'open', ['all']), ([None], None, ['all']), ([404], 'absent', [])):
            with self.subTest(answers):
                self.answers = list(answers)
                self.assertEqual(phone_signout.end_all('pm@x'), said)
                self.assertEqual([r['sessions'] for r in phone_signout._ends('SELECT sessions FROM signin_ends')], left)
                self.assertEqual(self.left(later=60), [], 'asked again')

    def test_after_a_day_an_unfinished_everything_is_told_once_without_a_name(self):
        from erpnext_drive_integrations.custom_hr import admin_tools, app_settings
        for answer, said in ((None, 'Sign-ins and chat of a person may still be open.'), (False, 'Chat of a person may still be open.')):
            with self.subTest(answer), mock.patch.object(app_settings, 'alert') as alert, \
                    mock.patch.object(admin_tools, 'person_mark', side_effect=lambda user, what: f'mark-{what}'):
                self.answers = [answer] * 2
                phone_signout.end_all('pm@x')
                phone_signout._remember('pm@x', UUIDS['a'])
                self.assertEqual(self.left(later=86400 + 60), [])
                self.assertEqual(self.left(later=86400 + 120), [])
                (args, kwargs), = [(c.args, c.kwargs) for c in alert.call_args_list]
                self.assertEqual((args, kwargs), (('sign-out-not-finished-mark-sign-out', said, phone_signout.BY_HAND), {'severity': 'critical'}))

    def test_everything_whose_part_there_goes_missing_meanwhile_is_asked_again_and_told(self):
        from erpnext_drive_integrations.custom_hr import admin_tools, app_settings
        self.answers = [False, 404, 404]
        with mock.patch.object(app_settings, 'alert') as alert, mock.patch.object(admin_tools, 'person_mark', return_value='mark'):
            self.assertEqual(phone_signout.end_all('pm@x'), 'open')
            self.assertEqual((self.left(later=60), alert.call_count), (['all'], 0))
            self.assertEqual(self.left(later=86400 + 60), [])
        (args, _), = [(c.args, c.kwargs) for c in alert.call_args_list]
        self.assertEqual(args[1], 'Chat of a person may still be open.')

    def test_after_a_day_a_broken_one_is_told_and_holds_up_no_other(self):
        from erpnext_drive_integrations.custom_hr import admin_tools, app_settings
        for user in ('p1@x', 'p2@x'):
            phone_signout._remember(user, 'all')
        with mock.patch.object(app_settings, 'alert') as alert, mock.patch.object(admin_tools, 'person_mark', side_effect=lambda user, _: user), \
                mock.patch.object(phone_signout, 'end_there', side_effect=[KeyError('broken'), 'done']):
            self.assertEqual(self.left(later=86400 + 60), [])
        self.assertEqual([c.args[1] for c in alert.call_args_list], ['Sign-ins and chat of a person may still be open.'])

    def test_after_a_day_the_row_stays_until_the_alert_is_stored(self):
        from erpnext_drive_integrations.custom_hr import admin_tools, app_settings
        self.answers = [None] * 3
        with mock.patch.object(app_settings, 'alert'), mock.patch.object(admin_tools, 'person_mark', return_value='mark'):
            phone_signout.end_all('pm@x')
            with mock.patch.object(self, 'commit', side_effect=OSError('database')):
                self.assertEqual(self.left(later=86400 + 60), ['all'])
            self.assertEqual(self.left(later=86400 + 120), [])

    def test_after_a_day_one_that_ends_at_last_is_not_told(self):
        from erpnext_drive_integrations.custom_hr import app_settings
        self.answers = [None]
        with mock.patch.object(app_settings, 'alert') as alert:
            phone_signout.end_all('pm@x')
            self.assertEqual((self.left(later=86400 + 60), alert.call_count), ([], 0))

    def test_after_a_day_an_alert_that_was_not_written_is_written_later(self):
        from erpnext_drive_integrations.custom_hr import admin_tools, app_settings
        self.answers = [None] * 3
        with mock.patch.object(app_settings, 'alert', side_effect=[OSError('database'), None]) as alert, \
                mock.patch.object(admin_tools, 'person_mark', return_value='mark'):
            phone_signout.end_all('pm@x')
            self.assertEqual(self.left(later=86400 + 60), ['all'])
            self.assertEqual((self.left(later=86400 + 120), alert.call_count), ([], 2))

    def test_all_but_the_phone(self):
        for answers, done, left in (([True], True, []), ([False], False, ['others']), ([None], False, ['others']), ([404], False, [])):
            with self.subTest(answers):
                self.asked.clear()
                self.answers = list(answers)
                self.assertEqual(phone_signout.end_others('pm@x'), done)
                rows = phone_signout._ends('SELECT sessions FROM signin_ends')
                self.assertEqual(([r['sessions'] for r in rows], self.gone), (left, []), 'never by the plain call: it knows no phone')
                self.assertEqual(self.left(later=60), [], 'asked again')
                self.assertTrue(set(self.asked) <= {'others'})

    def test_without_our_part_there_everything_is_not_done_and_that_is_said(self):
        self.answers = [404]
        self.assertFalse(phone_signout.end_everything('pm@x'), 'Drive, mail and chat may still be open')
        self.assertEqual((sorted(self.gone), self.left(later=60)), (['a', 'b', 'c', 'e', 'f'], []))

    def test_an_unfinished_all_goes_on_when_the_person_is_let_back_in(self):
        """It spares later sign-ins by its time (test_browser_block_signin); dropped, Drive, mail and chat would stay open."""
        self.assertFalse(hasattr(phone_signout, 'let_back_in'))
        with mock.patch.object(signin_service, 'config', return_value=('x', 'y')):
            phone_signout.end_everything_later('pm@x')
        for name in ('presence', 'administrators', 'admin_phone'):
            code = (Path(__file__).resolve().parents[1] / f'erpnext_drive_integrations/custom_hr/{name}.py').read_text(encoding='utf-8')
            self.assertNotIn('let_back_in', code, name)
        self.assertEqual(self.left(later=60), [])
        self.assertEqual(self.asked, ['all'])

    def test_everything_later_is_kept_before_the_job(self):
        with mock.patch.object(signin_service, 'config', return_value=('x', 'y')):
            phone_signout.end_everything_later('pm@x')
        (method, kwargs), = self.jobs
        self.assertEqual((method, self.asked), (phone_signout.ALL_JOB, []), 'nothing slow in the request')
        self.assertEqual([r['sessions'] for r in phone_signout._ends('SELECT sessions FROM signin_ends')], ['all'], 'a lost job is made up for')
        kwargs = {k: v for k, v in kwargs.items() if k in ('user', 'at')}
        self.assertTrue(phone_signout.end_everything(**kwargs))
        self.assertEqual((self.asked, self.left()), (['all'], []))
        self.jobs.clear()
        with mock.patch.object(signin_service, 'config', side_effect=signin_service.Unavailable('no')):
            phone_signout.end_everything_later('pm@x')
        self.assertEqual((self.jobs, self.left()), ([], []), 'no sign-in service here')

    def test_the_documents_follow_once_the_computer_shows_its_way_out(self):
        pc = self.computer('pc', uuid=UUIDS['a'])
        sso.cookie.reset_mock()
        fake.request = fake.local.request = types.SimpleNamespace(cookies={'cloud_logout_epoch': 'before'})
        sso.documents_follow(pc)
        sso.cookie.assert_not_called()                          # still signed in
        self.phone('t1')
        self.revoke('t1')
        sso.cookie.reset_mock()
        fake.request = fake.local.request = types.SimpleNamespace(cookies={'cloud_logout_epoch': 'before'})
        sso.documents_follow(pc)
        name, value = sso.cookie.call_args.args
        self.assertEqual((name, len(value)), ('cloud_logout_epoch', 32))
        sso.cookie.reset_mock()
        fake.request.cookies['cloud_logout_epoch'] = value
        sso.documents_follow(pc)
        sso.cookie.assert_not_called()                          # once: a second tab is not sent round

    def test_only_a_uuid_is_a_name(self):
        self.assertEqual(sso.claim_session({'unformat_session': UUIDS['a']}), UUIDS['a'])
        for bad in (None, '', 'x', UUIDS['a'] + '/', UUIDS['a'] + '\n', 7, [UUIDS['a']]):
            self.assertIsNone(sso.claim_session({'unformat_session': bad}))


if __name__ == '__main__':
    unittest.main()
