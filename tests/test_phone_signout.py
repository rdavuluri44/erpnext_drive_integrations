"""The phone's sign-out signs the person's computers out (P198): the real `portal.phone_signout`, `portal.mobile` and
`portal.sso` on the fake site of `test_presence_gates`, with a temporary sign-in registry.

These checks fail if a sign-out of the phone app (its own, or one the server made) leaves a thin client, our Windows
client or a PC browser signed in; if a renewal, a lost renewal, a token that ran out or a client switched off ends one; if
a token of an ended sign-in, sent again, ends a computer the person signed in on since; if two ends at once count twice; if
a renewal under way outlives the sign-out; if a tablet, another phone, another person or another site is touched; or if the
sign-in service is told to end a session that is not the computer's. Written with AI assistance (Claude).
"""
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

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

    def computer(self, name, user='pm@x', device=None, site='site1', uuid=None):
        """A signed-in computer (or, with `device`, another browser); its browser's id."""
        fake.local.site = site
        fake.session = Bag(user=user, sid=name)
        fake.flags.cloud_oidc_claims = {'sid': 'oidc-' + name, 'sub': 'sub-' + user, 'unformat_device': device,
                                        'unformat_session': uuid}
        fake.flags.cloud_app_signin = False
        fake.local.request = fake.request = types.SimpleNamespace(path='/x', method='GET', headers={}, cookies={})
        sso.on_session_creation(types.SimpleNamespace(user=user))
        fake.flags.cloud_oidc_claims, fake.local.site = None, 'site1'
        with sso.registry() as db:
            return db.execute('SELECT browser FROM sessions WHERE hash=? AND site=?', (sso.digest(name), site)).fetchone()['browser']

    def phone(self, token, user='pm@x', device='phone', parent=None, at=None, browser=None):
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
        for name in ('revoke_token', 'token_changed'):
            self.assertIn(f'erpnext_drive_integrations.portal.phone_signout.{name}"', text)
            self.assertTrue(callable(getattr(phone_signout, name)))
        signup = (gates.ROOT / 'erpnext_drive_integrations/phone_app/signup.py').read_text(encoding='utf-8')
        self.assertIn('phone_signout.replaced(erp_user(doc))', signup)


class AtTheSignInService(Case):
    def rows(self):
        row = lambda c, system, user=5: {'uuid': UUIDS[c], 'user': user, 'user_agent': {'os': {'family': system}}}
        return [row('a', 'Windows'), row('b', 'Linux'), row('c', 'Android'), row('d', 'Windows', 6), row('e', 'iOS'),
                {'uuid': UUIDS['f'], 'user': 5}]

    def run_job(self, answers=None):
        gone, answers = [], list(answers or [])

        def call(method, path, **_):
            gone.append(path)

        def pages(path):
            if answers and answers.pop(0):
                raise signin_service.Unavailable('down')
            return self.rows()
        module = types.ModuleType('erpnext_drive_integrations.phone_app.signup_authentik')
        module.SigninServiceError = type('SigninServiceError', (Exception,), {})
        import erpnext_drive_integrations.phone_app as package
        method, kwargs = self.jobs[0]
        self.assertEqual(method, phone_signout.JOB)
        self.assertEqual((kwargs.pop('queue'), kwargs.pop('enqueue_after_commit')), ('short', False))
        with mock.patch.dict(sys.modules, {module.__name__: module}), mock.patch.object(package, 'signup_authentik', module, create=True), \
                mock.patch.object(signin_service, 'person_pk', return_value=5), mock.patch.object(phone_signout.time, 'sleep') as slept, \
                mock.patch.object(signin_service, 'client', return_value=types.SimpleNamespace(call=call, pages=pages)):
            phone_signout.end_signin_sessions(**kwargs)
        return [c for c in UUIDS if any(UUIDS[c] in path for path in gone)], slept.call_count

    def test_exactly_the_computers_session_ends(self):
        self.computer('pc', uuid=UUIDS['a'])
        self.phone('t1')
        self.revoke('t1')
        self.assertEqual(self.run_job(), (['a'], 0))

    def test_without_its_name_every_one_but_the_phones_ends(self):
        self.computer('pc')
        self.phone('t1')
        self.revoke('t1')
        self.assertEqual(self.run_job()[0], ['a', 'b', 'f'])

    def test_someone_elses_session_never_ends(self):
        self.computer('pc', uuid=UUIDS['d'])
        self.phone('t1')
        self.revoke('t1')
        self.assertEqual(self.run_job()[0], [])

    def test_a_service_that_is_down_is_asked_again(self):
        self.computer('pc', uuid=UUIDS['a'])
        self.phone('t1')
        self.revoke('t1')
        self.assertEqual(self.run_job([1, 1]), (['a'], 2))

    def test_no_computer_no_job(self):
        self.phone('t1')
        self.revoke('t1')
        self.assertEqual(self.jobs, [])

    def test_only_a_uuid_is_a_name(self):
        self.assertEqual(sso.claim_session({'unformat_session': UUIDS['a']}), UUIDS['a'])
        for bad in (None, '', 'x', UUIDS['a'] + '/', UUIDS['a'] + '\n', 7, [UUIDS['a']]):
            self.assertIsNone(sso.claim_session({'unformat_session': bad}))


if __name__ == '__main__':
    unittest.main()
