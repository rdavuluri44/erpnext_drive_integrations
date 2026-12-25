"""P198: LocalSend transfers from and to a Windows client are in the ERP's transfer record, as a thin client's are.

The real `portal.sso` (the sign-in registry on disk), `thinclient_sessions.api`, `localsend` and `localsend_api`, on the
fake site of `test_one_computer_session`. These checks fail if a report could name another person, time or a thin
client; if the ticket opened anything but the reports; if it outlived the sign-out, a newer computer sign-in (P172) or
its hour; or if what only the PC says were shown as proved. Written with AI assistance.
"""
import sys
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_one_computer_session as one  # noqa: E402  (as a module: its tests run once, there)

from erpnext_drive_integrations.portal import sso  # noqa: E402
from erpnext_drive_integrations.thinclient_sessions import api, localsend, localsend_api, rules  # noqa: E402

fake = one.fake
password = types.ModuleType('frappe.utils.password')
password.get_encryption_key = lambda: 'a test key, not a secret'
NOW = 1798000000
PM, HR = 'pm@x', 'hr@x'


class Row(dict):
    def insert(self, ignore_permissions=False):
        assert fake.local.flags.localsend_report, 'the record\'s guard'
        ROWS[self['name']] = self


ROWS = {}


class WindowsClient(one.Rule):
    def setUp(self):
        super().setUp()
        ROWS.clear()
        self.now = NOW
        fake.local.flags = types.SimpleNamespace()
        fake.form_dict = {}
        put = [(sys.modules, 'frappe.utils.password', password)]
        for table, key, value in put:
            old = table.get(key)
            table[key] = value
            self.addCleanup(lambda t=table, k=key, o=old: t.pop(k) if o is None else t.__setitem__(k, o))
        for name, value in {'clock': lambda: self.now, 'settings': lambda: rules.clean({}, [], [], []),
                            '_full_name': lambda user: {PM: 'Pat Manager'}.get(user, user),
                            '_load': lambda s: self.fail('no thin client session is read')}.items():
            patch = one.mock.patch.object(api, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        for name, value in {'get_all': lambda doctype, filters=None, **_: [ROWS[filters['name']]] if filters['name'] in ROWS else [],
                            'get_doc': Row}.items():
            patch = one.mock.patch.object(fake, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def on(self, *args, **kwargs):
        raw = super().on(*args, **kwargs)
        fake.local.flags, fake.local.response = types.SimpleNamespace(), {}
        return raw

    def ticket(self, device='PC-12'):
        return localsend_api.windows_ticket(device=device)

    def report(self, ticket, **over):
        fake.session = one.gates.Bag(user='Guest', sid='Guest')     # the program's own call carries no sign-in
        fake.form_dict = dict({'id': 'c' * 32, 'at': NOW - 5000, 'direction': 'sent', 'result': 'sent', 'file_name': 'Quote.pdf',
                               'file_size': 2048, 'sha256': 'ab' * 32, 'peer_alias': 'LS_john', 'peer_address': '100.64.0.7',
                               'user': PM, 'device': 'PC-12'}, ticket=ticket, **over)
        return localsend_api.report()

    def test_a_transfer_is_recorded_with_the_servers_person_and_time(self):
        self.on('', None)
        ticket = self.ticket()['ticket']
        self.now += 60
        self.assertEqual(self.report(ticket), {'ok': True})
        row = ROWS['c' * 32]
        self.assertEqual((row['user'], row['full_name'], row['device']), (PM, 'Pat Manager', 'Windows client PC-12'))
        self.assertEqual(row['at'], api._dt(NOW + 60), 'the server\'s time, not the PC\'s')
        self.assertEqual(row['from_party'], 'Pat Manager \u2713 (Windows client PC-12)')
        self.assertEqual(self.report(ticket), {'ok': True, 'duplicate': True})
        self.assertRegex(ticket, r'^v1\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{20,100}$', 'the form the helper takes')

    def test_what_only_the_pc_says_is_not_shown_as_proved(self):
        self.on('', None)
        self.report(self.ticket()['ticket'], direction='received', result='accepted', peer_verified=True,
                    peer_full_name='Priya Shah', drive_path='Personal/x', drive_link='https://bad.example.net/x')
        row = ROWS['c' * 32]
        self.assertEqual(row['from_party'], 'LS_john ? (100.64.0.7)')
        self.assertEqual((row['other_verified'], row['other_full_name'], row['drive_path'], row['drive_link']), (0, '', '', ''))

    def test_a_name_never_brings_its_own_tick(self):
        self.assertEqual(localsend.alias_shown('Asha Rao \u2714\ufe0f'), 'LS_Asha Rao')
        self.assertEqual((localsend.alias_shown('LS_asha'), localsend.alias_shown('\u2713')), ('LS_asha', 'LS_?'))

    def test_a_report_about_someone_else_is_refused(self):
        self.on('', None)
        ticket = self.ticket()['ticket']
        self.assertEqual(self.report(ticket, user=HR)['error'], 'ls_other_user')
        self.assertEqual(self.report(ticket, device='PC-13')['error'], 'ls_other_device')
        self.assertEqual(self.report(ticket[:-2] + 'AA')['error'], 'tc_bad_ticket')
        self.assertEqual(ROWS, {})

    def test_it_ends_with_the_sign_out_a_newer_computer_and_the_sign_in_service(self):
        def sign_out(raw):
            with sso.registry() as db:
                db.execute('UPDATE browsers SET revoked=1 WHERE id=?', (sso.digest(raw),))

        def ended_at_the_service(raw):
            with sso.registry() as db:
                db.execute('INSERT INTO revoked_oidc VALUES (?,?)', ('oidc-a3', 1))
        for n, end in enumerate((sign_out, lambda raw: self.on('', None, sid='newer'), ended_at_the_service), 1):
            raw = self.on('', None, sid='a%d' % n)
            ticket = self.ticket()['ticket']
            end(raw)
            self.assertEqual(self.report(ticket)['error'], 'ls_signed_out', n)
        self.assertEqual(ROWS, {})

    def test_it_lasts_an_hour(self):
        self.on('', None)
        ticket = self.ticket()['ticket']
        self.now += localsend.WINDOWS_TICKET_SECONDS
        self.assertTrue(self.report(ticket)['ok'])
        self.now += 1
        self.assertEqual(self.report(ticket, id='d' * 32)['error'], 'tc_old_ticket')

    def test_who_gets_one(self):
        self.on('', 'qr')
        self.assertTrue(self.ticket()['ok'])
        for claim in ('phone', 'tablet', 'apple'):
            self.on('', claim, sid=claim)
            self.assertEqual(self.ticket()['error'], 'ls_signed_out', claim)
        fake.session = one.gates.Bag(user='Guest', sid='Guest')
        self.assertEqual(self.ticket()['error'], 'ls_signed_out')
        fake.session = one.gates.Bag(user=PM, sid='not in the registry')
        self.assertEqual(self.ticket()['error'], 'ls_signed_out')
        self.on('', None, sid='z')
        for name in (None, '', 'a b', 'x' * 64, '<b>', 7):
            self.assertEqual(self.ticket(name)['error'], 'ls_bad_request', name)

    def test_it_opens_nothing_of_a_thin_client(self):
        self.on('', None)
        ticket = self.ticket()['ticket']
        self.assertEqual(api.event(ticket=ticket, kind='start', at=NOW)['error'], 'tc_bad_ticket')
        with self.assertRaises(rules.Refused):
            rules.read_ticket(api._key(), ticket, NOW, 24)
        self.assertIsNone(rules.DEVICE.match(localsend.WINDOWS_LABEL + 'pc'), 'never a thin client\'s name')
        thin = rules.make_ticket(api._key(), 'a' * 32, PM, 'work', 'thinclient-a1b2c3', '', NOW)
        self.assertIsNone(localsend.read_windows_ticket(localsend_api._windows_key(), thin, NOW))

    # ---- the ERP vouches for who sits at an address (CONTRACT.md, section 2)
    HERE = '100.64.0.7'

    def counting(self):
        fake.cache = one.gates.Cache()
        counts, ends = {}, []
        self.ends = ends
        fake.cache.incr = lambda key: counts.__setitem__(key, counts.get(key, 0) + 1) or counts[key]
        fake.cache.expire = lambda key, seconds: None
        keep = fake.cache.set_value

        def set_value(key, value, expires_in_sec=None):
            ends.append((key, expires_in_sec))
            keep(key, value)
        fake.cache.set_value = set_value

    def statement(self, address=HERE):
        return localsend_api.peer_statement(address=address)

    def check(self, statement, address=HERE, by=HR):
        fake.session = one.gates.Bag(user=by, sid='any')
        return localsend_api.check_statement(statement=statement, address=address)

    def test_the_erp_says_who_sits_at_an_address(self):
        self.counting()
        self.on('', None)
        got = self.statement()
        self.assertEqual((got['ok'], got['expires_in']), (True, 600))
        self.assertRegex(got['statement'], r'^[A-Za-z0-9_-]{43}$')
        key, seconds = self.ends[0]
        self.assertNotIn(got['statement'], key, 'kept only as its fingerprint')
        self.assertEqual(seconds, localsend.STATEMENT_KEPT_SECONDS)
        self.assertEqual(self.check(got['statement']), {'ok': True, 'full_name': 'Pat Manager'})
        self.now += 599
        self.assertTrue(self.check(got['statement'])['ok'])
        self.now += 1
        self.assertEqual(self.check(got['statement']), {'ok': False})

    def test_every_failure_is_the_same_answer(self):
        self.counting()
        raw = self.on('', None)
        good = self.statement()['statement']
        self.assertTrue(self.check(good)['ok'])
        no = {'ok': False}
        for statement, address in ((good, '100.64.0.8'), (good, '100.64.0.7 '), (good, None), (good, ['100.64.0.7']),
                                   (good, '10.0.0.7'), ('A' * 43, self.HERE), (good + '\n', self.HERE), ('', self.HERE),
                                   (None, self.HERE), ({'a': 1}, self.HERE), ('x' * 5000, self.HERE)):
            self.assertEqual(self.check(statement, address), no, (statement, address))
        self.assertEqual(self.check(good, by='Guest'), no)
        with one.mock.patch.object(fake.db, 'get_value', lambda *a, **k: 0):
            self.assertEqual(self.check(good), no, 'an account that is switched off')
        with one.mock.patch.object(localsend_api, 'CHECKS_PER_HOUR', 3):
            self.assertEqual(self.check(good), no, 'too many')
        with sso.registry() as db:
            db.execute('UPDATE browsers SET revoked=1 WHERE id=?', (sso.digest(raw),))
        self.assertEqual(self.check(good), no, 'signed out')

    def test_a_newer_computer_ends_the_statements_of_the_one_before(self):
        self.counting()
        self.on('', None, sid='a')
        old = self.statement()['statement']
        self.on('', None, sid='b')
        self.assertEqual(self.check(old), {'ok': False})

    def test_who_gets_a_statement_and_for_what(self):
        self.counting()
        self.on('', 'phone')
        self.assertEqual(self.statement()['error'], 'ls_signed_out', 'the phone app is no computer')
        self.on('', None)
        for address in (None, '', '192.168.1.5', '8.8.8.8', '100.128.0.1', '100.64.0.07', '100.64.0.7/32', 7, '100.64.0.7\n'):
            self.assertEqual(self.statement(address)['error'], 'ls_bad_request', address)
        self.assertTrue(self.statement('100.127.255.254')['ok'])
        with one.mock.patch.object(localsend_api, 'STATEMENTS_PER_HOUR', 1):
            self.assertEqual(self.statement()['error'], 'ls_too_many')

    def vouched(self, at=0, address=HERE, statement=None, **over):
        """A report of HR's PC about a transfer with PM at `at` seconds after PM's statement was made: (name, mark)."""
        self.counting()
        ROWS.clear()
        self.now = NOW
        self.on('', None, sid='pm')
        made = self.statement()['statement']
        self.on('', None, user=HR, sid='hr')
        ticket = self.ticket()['ticket']
        self.now = max(NOW + at, NOW) + 30
        self.assertEqual(self.report(ticket, user=HR, at=NOW + at, peer_address=address,
                                     peer_statement=made if statement is None else statement, **over), {'ok': True})
        row = ROWS['c' * 32]
        return row['other_full_name'], row['other_verified']

    def test_a_reports_statement_is_checked_against_the_time_of_the_transfer(self):
        self.assertEqual(self.vouched(at=60), ('Pat Manager', 1))
        self.assertEqual(self.vouched(at=60, peer_full_name='Someone Else', peer_verified=True), ('Pat Manager', 1))
        self.assertEqual(self.vouched(at=-100), ('Pat Manager', 1), 'a clock two minutes off')
        self.assertEqual(self.vouched(at=719), ('Pat Manager', 1))
        for wrong in ({'at': 721}, {'at': -121}, {'address': '100.64.0.8'}, {'statement': 'B' * 43}, {'statement': ''},
                      {'statement': 7}, {'statement': ['x']}):
            self.assertEqual(self.vouched(**dict({'at': 60}, **wrong)), ('', 0), wrong)
        self.assertEqual(self.vouched(at=60, statement='', peer_verified=True, peer_full_name='Priya'), ('', 0),
                         'the PC\'s own word counts for nothing')

    def test_a_passkey_sign_in_is_what_the_signed_token_says(self):
        """From a real signed ID token, through sso's own check of it, into the registry, and out again."""
        import json
        import time
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

        def signed_in(login=None, device=None, **more):
            now = int(time.time())
            claims = {'iss': 'https://sso.example.com/', 'aud': 'erp', 'iat': now, 'exp': now + 60, 'sub': 's', 'sid': 'o'}
            claims.update(more, **({} if login is None else {'unformat_login': login}))
            claims.update({'unformat_device': device} if device else {})
            token = jwt.encode(claims, key, algorithm='RS256')
            client = types.SimpleNamespace(get_signing_key_from_jwt=lambda _: types.SimpleNamespace(key=key.public_key()))
            with one.mock.patch.object(sso, 'issuer', lambda: claims['iss']), \
                    one.mock.patch.object(sso, 'get_oauth_keys', lambda _: {'client_id': 'erp'}), \
                    one.mock.patch.object(sso.jwt, 'PyJWKClient', lambda *a, **k: client):
                read = sso.decode_token(token)
            fake.session = one.gates.Bag(user=PM, sid='s%d' % len(self.set_cookies))
            fake.flags.cloud_oidc_claims = read
            fake.local.request = fake.request = types.SimpleNamespace(path='/x', method='GET', headers={}, cookies=one.Cookies())
            sso.on_session_creation(types.SimpleNamespace(user=PM))
            fake.flags.cloud_oidc_claims = None
            return sso.signed_in_by_passkey()
        self.assertTrue(signed_in('passkey'))
        self.assertTrue(signed_in('passkey', amr=['mfa']))
        self.assertEqual((sso.current_record()['login'], sso.current_record()['amr']), ('passkey', json.dumps(['mfa'])))
        for login in (None, '', 'Passkey', 'passkey ', ['passkey'], {'passkey': 1}, 'code', True, 1):
            self.assertFalse(signed_in(login), login)
            self.assertIsNone(sso.current_record()['login'])
        for amr in (['user'], ['hybrid'], ['webauthn'], ['mfa'], ['pwd']):
            self.assertFalse(signed_in(amr=amr), 'amr alone says nothing here')
        self.assertFalse(signed_in(None, 'qr'))
        self.assertFalse(signed_in('passkey', 'phone'), 'the phone app is no computer')

    def test_when_the_passkey_was_used_is_the_tokens_own_word(self):
        """Not the session's start, which `auth_time` in the registry falls back to; an old one stays old."""
        now = int(time.time())

        def signed_in(**claims):
            fake.session = one.gates.Bag(user='pm@x', sid='when')
            fake.flags.cloud_oidc_claims = dict({'sid': 'when', 'sub': 's', 'unformat_login': 'passkey'}, **claims)
            sso.on_session_creation(types.SimpleNamespace(user='pm@x'))
            return sso.passkey_signed_in_at()
        for told in (now - 200 * 86400, now, now + 900):
            self.assertEqual(signed_in(auth_time=told), told)
        for none in ({}, {'auth_time': None}, {'auth_time': 0}, {'auth_time': -5}, {'auth_time': str(now)}, {'auth_time': True},
                     {'auth_time': 1.5}, {'auth_time': 2**60}):
            self.assertIsNone(signed_in(**none), none)
            self.assertIsNotNone(sso.current_record()['auth_time'], 'P172 counts from the session then, as before')
        self.assertIsNone(signed_in(auth_time=now, unformat_login=None))

    def test_a_registry_from_before_the_migrate(self):
        """The new column is missing: the sign-in, its device and P172's rule work as before; it renews nothing."""
        with sso.registry() as db:
            db.execute('ALTER TABLE sessions DROP COLUMN login')
            db.execute('ALTER TABLE sessions DROP COLUMN login_at')
        a = self.on('', None, sid='a')
        self.assertFalse(sso.signed_in_by_passkey())
        self.on('', 'qr', sid='b')
        self.assertEqual((sso.current_record()['device'], self.ended(a)), ('qr', True))
        sso.init_state()
        self.assertFalse(sso.signed_in_by_passkey(), 'a sign-in from before stays without it')
        self.assertTrue(self.ticket()['ok'])


if __name__ == '__main__':
    unittest.main()
