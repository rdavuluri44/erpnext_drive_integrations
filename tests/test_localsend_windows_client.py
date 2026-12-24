"""P198: LocalSend transfers from and to a Windows client are in the ERP's transfer record, as a thin client's are.

The real `portal.sso` (the sign-in registry on disk), `thinclient_sessions.api`, `localsend` and `localsend_api`, on the
fake site of `test_one_computer_session`. These checks fail if a report could name another person, time or a thin
client; if the ticket opened anything but the reports; if it outlived the sign-out, a newer computer sign-in (P172) or
its hour; or if what only the PC says were shown as proved. Written with AI assistance.
"""
import sys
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


if __name__ == '__main__':
    unittest.main()
