"""P414: outside readers at the ERP's side of the sign-in: the real `portal.outside_signin`, `portal.sso`, `portal.browser_block` and
`outside_access.readers` on the fake site of `test_browser_block`, and the ERP's calls heard by the real text of the sign-in service's policy.

These checks fail if an outside reader gets a session outside the period, on a phone, a thin client or in our own programs, with a token that says
something else than the record, or while the record cannot be read; if the browser block lets anybody else through; if an ordinary account is ever
made into one; if the link gets into a log or an address; or if a lost laptop gets a new link without the administrator's yes. Written with AI
assistance (Claude).
"""
import base64
import json
import re
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_browser_block as erp  # noqa: E402
import test_outside_reader_signin as there  # noqa: E402

limiter = types.ModuleType('frappe.rate_limiter')
limiter.rate_limit = lambda **_: lambda work: work
sys.modules.setdefault('frappe.rate_limiter', limiter)

from erpnext_drive_integrations.custom_hr import full_rights, signin_service  # noqa: E402
from erpnext_drive_integrations.outside_access import browser_key, readers  # noqa: E402
from erpnext_drive_integrations.portal import browser_block as block, combined, outside_signin, sso  # noqa: E402

fake, MEENA, CASE = erp.fake, there.MEENA, there.CASE


def public(key):
    return base64.b64encode(key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)).decode()


class AtTheErp(erp.Case):
    def setUp(self):
        super().setUp()
        self.at, self.now = {}, int(time.time())
        self.record = {MEENA: [{'case': CASE, 'starts': self.now - 100, 'ends': self.now + 1000, 'on': True, 'ways': ['laptop', 'office']}]}
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.row = {'name': 'b', 'user': MEENA, 'browser_key': public(self.key), 'link': 'x', 'link_until': 1}
        for patch in (mock.patch.object(browser_key, '_row', side_effect=lambda *_a, **_k: self.row), mock.patch.object(fake.db, 'set_value', create=True), mock.patch.object(browser_key.guards, 'refused'),
                      mock.patch.object(readers, 'everybody', side_effect=lambda: self.record), mock.patch.object(readers, 'clock', side_effect=lambda: self.now),
                      mock.patch.object(readers, 'setting', return_value=8), mock.patch.object(readers, '_roles', return_value=set())):
            patch.start()
            self.addCleanup(patch.stop)

    def come(self, claim=True, **kw):
        said = {'case': CASE, 'ends': self.now + 1000, 'place': 'laptop'} if claim is True else claim
        self.wait(said, **kw)
        return self.sign(self.key)

    def wait(self, said, **kw):
        """The sign-in stands, without a session, until this browser has signed."""
        with self.assertRaises(erp.Page) as caught:
            self.first(said, **kw)
        self.assertEqual((fake.session.user, caught.exception.status), ('Guest', 200))
        self.challenge = json.loads(re.search(r'outsideKey\.signIn\((\{.*?\})\)', caught.exception.html).group(1))['challenge']

    def sign(self, key):
        r, s = utils.decode_dss_signature(key.sign(browser_key.message('signin', self.challenge), ec.ECDSA(hashes.SHA256())))
        self.ask('/api/method/erpnext_drive_integrations.outside_access.browser_key.prove', 'POST', jar=dict(self.jar))
        browser_key.prove(self.challenge, base64.b64encode(r.to_bytes(32, 'big') + s.to_bytes(32, 'big')).decode())
        return self.way()

    def first(self, said, **kw):
        return self.sign_in(user=kw.pop('user', MEENA), cloud_approved=kw.pop('approved', False), **({'unformat_outside': said} if said else {}), **kw)

    def refused(self, code=None, **kw):
        with self.assertRaises(fake.AuthenticationError) as caught:
            self.come(**kw)
        self.assertEqual(fake.session.user, 'Guest')
        self.assertNotRegex(str(caught.exception), '_', 'words, no code')
        if code:
            self.assertEqual(fake.local.response['code'], code)

    def test_with_the_block_on_only_an_outside_reader_has_a_browser(self):
        self.assertEqual(self.come(), block.BROWSER)
        self.assertEqual(fake.session.user, MEENA)
        self.jar.clear()
        self.held()                     # everybody else: no session, as before
        self.record[MEENA][0]['ends'] = self.now
        self.assertTrue(block.refuses(block.BROWSER, MEENA))
        self.record[MEENA][0].update(ends=self.now + 1, on=False)
        self.assertTrue(block.refuses(block.BROWSER, MEENA))

    # ---------- our own computers ----------

    def office(self, gate=block.GATE_CLAIM, key=None, computer=None, signed=True, brought=None):
        """Through a gate, with the phone: the way of the session, or the code of the refusal. `signed`: the computer's own proof is good."""
        from erpnext_drive_integrations.private_network import thinclient_keys
        self.wait({'case': CASE, 'ends': self.now + 1000, 'place': 'office'}, **{gate: True})
        key, thin = key or ec.generate_private_key(ec.SECP256R1()), {'session_id': 'a' * 32, 'device': 'pc-1', 'key': 'k', 'signature': 's'}
        windows = {'machine_key': 'm', 'name': 'pc-2', 'signature': 's'}
        computer = (thin if gate == block.GATE_CLAIM else windows) if computer is None else computer
        r, s = utils.decode_dss_signature(key.sign(browser_key.message('signin', self.challenge), ec.ECDSA(hashes.SHA256())))
        self.ask('/api/method/erpnext_drive_integrations.outside_access.browser_key.prove', 'POST', jar=dict(self.jar))
        with mock.patch.object(thinclient_keys, 'signer', return_value='TPM' if signed else None) as signer, \
                mock.patch.object(block, 'proven', side_effect=lambda word, *_: 'pc-2' if signed and word == self.challenge else None), mock.patch.object(block, 'refused') as told:
            self.signer = signer
            try:
                browser_key.prove(self.challenge, base64.b64encode(r.to_bytes(32, 'big') + s.to_bytes(32, 'big')).decode(), key=brought or public(key), computer=json.dumps(computer))
            except erp.Page as page:
                self.assertEqual((page.status, fake.session.user), (403, 'Guest'))
                self.assertTrue(told.called, 'the login at the sign-in service ends too')
                return fake.local.response['code']
        self.mine = public(key)
        return self.way()

    def test_a_proven_computer_of_ours_signs_in_with_a_key_of_its_own(self):
        self.row.update(browser_key=None, code='c', code_until=1)
        for self.on in ('yes', 'no'):
            for gate, way in ((block.GATE_CLAIM, block.THIN), (block.DESKTOP_GATE_CLAIM, block.WINDOWS)):
                fake.db.set_value.reset_mock()
                self.assertEqual(self.office(gate), way)
                self.assertEqual(fake.session.user, MEENA)
                session = sso.digest(fake.session.sid)
                with sso.registry() as db:
                    self.assertEqual(db.execute('SELECT bound FROM sessions WHERE hash=?', (session,)).fetchone()['bound'], 'office:' + self.mine)
                self.assertTrue(fake.cache.get_value(browser_key._idle(session)))
                self.assertIn(('Outside Access Browser', 'b', {'code': None, 'code_until': 0}), [call.args for call in fake.db.set_value.call_args_list], 'the code has done its work')
                self.assertNotEqual(self.jar.get(sso.BY_NAME_COOKIE), '1', 'so signing out wipes the whole storage')
                fake.session.user = 'Guest'
                self.jar.clear()

    def test_the_thin_client_signs_this_very_challenge(self):
        self.office()
        self.assertEqual(self.signer.call_args.args[2], '\n'.join(('tc-session-v2', browser_key.origin(), self.challenge, 'a' * 32, 'pc-1', 'work', '')).encode())
        self.assertEqual(self.signer.call_args.args[3], 'pc-1')

    def test_a_gate_without_a_proof_is_not_enough(self):
        for self.on in ('yes', 'no'):
            self.assertEqual(self.office(signed=False), 'outside_thin')
            self.assertEqual(self.office(block.DESKTOP_GATE_CLAIM, signed=False), 'outside_pc')
            self.assertEqual(self.office(computer='null'), 'outside_only_office')
            self.assertEqual(self.office(computer={'machine_key': 'm', 'name': 'pc-2', 'signature': 's'}), 'outside_pc', 'a Windows client is not behind the thin clients\' gate')
            self.assertEqual(self.office(brought=public(ec.generate_private_key(ec.SECP256R1()))), 'outside_failed', 'a key that did not sign')

    def test_each_place_only_when_it_was_given(self):
        self.record[MEENA][0]['ways'] = ['laptop']
        for claim in (block.GATE_CLAIM, block.DESKTOP_GATE_CLAIM):
            self.refused('outside_device', claim={'case': CASE, 'ends': self.now + 1000, 'place': 'office'}, **{claim: True})
        self.come()
        fake.session.user = 'Guest'
        self.jar.clear()
        self.record[MEENA][0]['ways'] = ['office']
        self.refused('outside_only_office')

    def test_the_right_passkey_in_another_browser_gets_no_session(self):
        mine, other = self.key, ec.generate_private_key(ec.SECP256R1())
        for self.on in ('yes', 'no'):
            self.key = other
            with mock.patch.object(block, 'refused') as told, self.assertRaises(erp.Page) as caught:
                self.come()
            self.assertEqual((caught.exception.status, fake.session.user, told.call_args.args[1]), (403, 'Guest', 'outside_other_browser'))
            self.assertEqual(browser_key.guards.refused.call_args.args[-1], 'outside_other_browser', 'it is written down')
        self.key, self.row = mine, None         # no browser is known: after a stop, or before the link was opened
        with mock.patch.object(block, 'refused'), self.assertRaises(erp.Page):
            self.come()
        self.assertEqual(fake.session.user, 'Guest')

    def test_a_signature_works_once_and_the_session_remembers_the_browser(self):
        self.come()
        with sso.registry() as db:
            bound = db.execute('SELECT bound FROM sessions WHERE hash=?', (sso.digest(fake.session.sid),)).fetchone()['bound']
        self.assertEqual(bound, sso.digest(public(self.key)))
        fake.session.user = 'Guest'
        with self.assertRaises(fake.AuthenticationError):
            self.sign(self.key)
        self.assertEqual(fake.session.user, 'Guest')

    def test_only_the_link_this_browser_came_with_is_used_up(self):
        cleared = lambda: any(call.args[2] == {'link': None, 'link_until': 0} for call in fake.db.set_value.call_args_list if len(call.args) > 2)
        self.wait({'case': CASE, 'ends': self.now + 1000, 'place': 'laptop'})
        with mock.patch.object(browser_key, '_row', side_effect=lambda *_a, lock=False: {**self.row, 'link': 'a newer one' if lock else 'x'}):
            self.sign(self.key)
        self.assertFalse(cleared())
        self.come()
        self.assertTrue(cleared())

    def test_one_who_was_stopped_while_the_page_waited(self):
        self.wait({'case': CASE, 'ends': self.now + 1000, 'place': 'laptop'})
        self.record[MEENA][0]['on'] = False
        with self.assertRaises(fake.AuthenticationError):
            self.sign(self.key)
        self.assertEqual(fake.session.user, 'Guest')

    def test_a_sign_out_leaves_the_browsers_key_and_wipes_everybody_elses_storage(self):
        for jar, says in (({sso.BY_NAME_COOKIE: '1'}, '"cache"'), ({}, '"cache", "storage"')):
            fake.flags.cloud_logout_cleanup = True
            answer = types.SimpleNamespace(headers={}, content_type='application/json', direct_passthrough=False, set_cookie=lambda *a, **k: None)
            sso.after_request(answer, types.SimpleNamespace(path='/x', cookies=jar))
            self.assertEqual(answer.headers['Clear-Site-Data'], says)

    def test_an_open_session_ends_with_the_period(self):
        self.come()
        self.open()
        self.assertEqual(fake.session.user, MEENA)
        self.now += 1000
        try:
            self.open()
        except (erp.Page, erp.Redirected, fake.AuthenticationError):
            pass
        self.assertEqual(fake.session.user, 'Guest')

    def test_outside_the_period_also_with_the_block_off(self):
        self.on = 'no'
        self.record[MEENA][0]['starts'] = self.now + 5
        self.refused('outside_not_yet')
        self.record[MEENA][0].update(starts=self.now - 5, ends=self.now)
        self.refused()

    def test_only_on_a_computers_own_browser(self):
        for self.on in ('yes', 'no'):
            for kw in (dict(agent=erp.ANDROID), dict(agent=erp.IPHONE), dict(to=erp.APP_TARGET), {block.GATE_CLAIM: True}, {block.DESKTOP_GATE_CLAIM: True},
                       dict(unformat_device='phone'), dict(unformat_device='qr'), dict(unformat_device='apple')):
                self.refused('outside_device', **kw)

    def test_token_and_record_must_say_the_same(self):
        good = {'case': CASE, 'ends': self.now + 1000, 'place': 'laptop'}
        for claim in ({**good, 'case': 'CASE-2'}, {**good, 'more': 1}, {**good, 'place': 'office'}, {**good, 'place': 'home'}, {**good, 'ends': 'x'}, {'case': CASE}, 'x', {**good, 'ends': int(time.time()) - 1}):
            self.refused(claim=claim)
        self.refused(claim=None)
        self.refused(claim=None, approved=True)             # an account of the staff's with a record: not known which it is
        self.refused(approved=True)
        self.refused(user='pm@x')                           # the claim without a record
        self.record = None
        self.refused()

    def test_what_cannot_be_read_is_no(self):
        readers.everybody.side_effect = RuntimeError
        self.assertFalse(outside_signin.reads_now(MEENA))
        self.assertTrue(block.refuses(block.BROWSER, MEENA))
        self.refused('outside_not_known')

    def test_a_record_that_cannot_be_read_keeps_no_staff_out(self):
        self.on = 'no'
        readers.everybody.side_effect = RuntimeError
        self.assertEqual(self.sign_in(), block.BROWSER)
        self.assertEqual(fake.session.user, 'pm@x')

    def test_no_account_is_made_at_the_sign_in(self):
        claims = {'sub': 's', 'cloud_approved': False, 'unformat_outside': {'case': CASE, 'ends': self.now + 9, 'place': 'laptop'}}
        info = {'sub': 's', 'email': MEENA, 'email_verified': True}
        with mock.patch.object(fake.db, 'exists', return_value=False), self.assertRaises(fake.AuthenticationError):
            combined.ensure_user(MEENA, info, claims)
        with mock.patch.object(fake.db, 'exists', return_value=True), mock.patch.object(fake.db, 'get_value', return_value=1):
            combined.ensure_user(MEENA, info, claims)
            with self.assertRaises(fake.AuthenticationError):
                combined.ensure_user(MEENA, info, {**claims, 'unformat_outside': None})


class TheCalls(there.Authentik):
    """The ERP's own code against the tool's own text."""
    def setUp(self):
        super().setUp()
        there.tool.apply(there.PROFILE, self.receipt)
        self.paths, self.extra, self.down = [], [], False
        case = self

        class Service:
            def user(self, name):
                case.paths.append('user')
                row = case.t.User.filter(username=name).first()
                return row and {'pk': row.pk, 'type': row.type, 'is_active': row.is_active, 'attributes': row.attributes}

            def invitation_named(self, name):
                link = case.t.Link.filter(name=name).first()
                return link and link.pk

            def call(self, method, path, data=None, ok=(), extra=None):
                case.paths.append(path)
                case.now[0] += 1
                http = case.http(path='/api/v3/' + path.partition('?')[0], user=case.erp, auth='Bearer t')
                http.META['HTTP_X_UNFORMAT_OUTSIDE'] = extra['X-Unformat-Outside']
                app = case.app_class(case.t.Application, slug='outside-reader-commands')
                done, case.said = case.evaluate(there.tool.expression(there.tool.checked(there.PROFILE), 'command'),
                                                types.SimpleNamespace(user=http.user, http_request=http, context={}, obj=app))
                return {'passing': done}
        for patch in (mock.patch.object(signin_service, 'client', return_value=Service()), mock.patch.object(full_rights, '_key', return_value=there.KEY),
                      mock.patch.object(full_rights, 'site', return_value='erp.example.com'), mock.patch.object(outside_signin, '_address', return_value='https://signin.example.com'),
                      mock.patch.object(time, 'time_ns', side_effect=lambda: self.now[0] * 10 ** 9)):
            patch.start()
            self.addCleanup(patch.stop)

    def let_in(self):
        outside_signin.admit(MEENA, self.now[0], self.now[0] + 9 * there.DAY, CASE, ['laptop', 'office'])
        link = outside_signin.invite(MEENA)
        self.assertRegex(link, r'\Ahttps://signin\.example\.com/if/flow/outside-reader-passkey/\?itoken=\d+\Z')
        return link

    def test_the_whole_way(self):
        self.assertIsNone(outside_signin.state(MEENA))
        first = self.let_in()
        self.assertEqual((outside_signin.state(MEENA)['keys'], outside_signin.state(MEENA)['ways']), ([], ['laptop', 'office']))
        self.assertIsNone(self.walk('outside-reader-passkey', link=int(first.rpartition('=')[2]))[1])
        self.assertEqual((outside_signin.state(MEENA)['active'], outside_signin.state(MEENA)['keys']), (True, ['laptop']))
        office = outside_signin.invite(MEENA, 'office')
        self.assertIsNone(self.walk('outside-reader-passkey', link=int(office.rpartition('=')[2]), new=there.APPLE, address=there.signin.THIN)[1])
        self.assertEqual(outside_signin.state(MEENA)['keys'], ['laptop', 'office'])
        with self.assertRaises(signin_service.Refused) as caught:
            outside_signin.invite(MEENA)
        self.assertEqual((caught.exception.code, len(self.t.Device_)), ('has_key', 2))
        self.assertNotEqual(outside_signin.invite(MEENA, new_key=True), first)
        self.assertFalse(self.t.Device_)
        outside_signin.tidy()
        outside_signin.dismiss(MEENA)
        self.assertEqual((outside_signin.state(MEENA)['active'], len(self.t.Link)), (False, 0))
        outside_signin.dismiss('nobody@auditfirm.example')
        self.assertFalse(any('@' in path or 'meena' in path for path in self.paths), 'no mail address in an address')

    def test_an_ordinary_account_is_never_made_into_one(self):
        with self.assertRaises(signin_service.Refused) as caught:
            outside_signin.admit('staff', self.now[0], self.now[0] + 99, CASE)
        self.assertEqual(caught.exception.code, 'taken')
        self.assertEqual(self.staff.type, 'internal')
        with self.assertRaises(signin_service.Refused):
            outside_signin.invite('staff')

    def test_what_was_not_done_is_said(self):
        with self.assertRaises(signin_service.Refused):
            outside_signin.admit(MEENA, self.now[0], self.now[0] + 200 * there.DAY, CASE)
        self.let_in()
        with mock.patch.object(outside_signin, '_command'):
            with self.assertRaises(signin_service.Unavailable):
                outside_signin.admit(MEENA, self.now[0], self.now[0] + 5, CASE)
            with self.assertRaises(signin_service.Unavailable):
                outside_signin.dismiss(MEENA)


if __name__ == '__main__':
    unittest.main()
