"""P18: people use mail only in our own clients (the Desk's webmail and our phone app), enforced by the servers."""
import importlib.util
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from prepare_runtime import check_mail_port  # noqa: E402

spec = importlib.util.spec_from_file_location('stalwart_bootstrap', ROOT / 'integrations/mail/stalwart_bootstrap.py')
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)

USER_PERMISSIONS = {name: True for name in [
    'authenticate', 'emailSend', 'emailReceive', 'jmapEmailGet', 'jmapEmailQuery', 'jmapEmailSubmissionCreate',
    'jmapSieveScriptGet', 'jmapSieveScriptCreate', 'davCalGet', 'davCalPut',
    'imapAuthenticate', 'imapFetch', 'pop3Authenticate', 'pop3Retr', 'sieveAuthenticate', 'sievePutScript',
    'sysAppPasswordCreate', 'sysAppPasswordGet', 'sysAppPasswordDestroy', 'sysApiKeyCreate', 'sysApiKeyUpdate',
    'sysPasskeyCreate', 'sysAccountPasswordUpdate', 'sysPublicKeyCreate']}


class FakeStalwart:
    def __init__(self, listeners, accounts, roles=None, app_passwords=None, exchange=False):
        # exchange: the Exchange switch of Stalwart 1.2 (True or False), or None for 1.1, which has no such object.
        self.listeners, self.accounts, self.exchange = listeners, accounts, exchange
        self.roles = roles if roles is not None else [
            {'id': 'b', 'description': 'User', 'roleIds': {}, 'enabledPermissions': dict(USER_PERMISSIONS),
             'disabledPermissions': {'jmapEmailDestroy': True}},
            {'id': 'c', 'description': 'Group', 'roleIds': {}, 'enabledPermissions': {}, 'disabledPermissions': {}}]
        self.app_passwords = app_passwords or {}
        self.default_roles = {'b': True}
        self.calls = []

    def call(self, method, arguments):
        self.calls.append((method, arguments))
        if method == 'x:NetworkListener/get':
            return {'list': self.listeners}
        if method == 'x:Exchange/get':
            if self.exchange is None:
                raise bootstrap.NativeError(method, {'type': 'unknownMethod'})
            return {'list': [{'id': 'singleton', 'enable': self.exchange}]}
        if method == 'x:Role/get':
            return {'list': self.roles}
        if method == 'x:Account/get':
            return {'list': self.accounts}
        if method == 'x:AppPassword/get':
            return {'list': self.app_passwords.get(arguments['accountId'], [])}
        if method == 'x:ApiKey/get':
            return {'list': []}
        if method == 'x:Authentication/get':
            return {'list': [{'id': 'singleton', 'defaultUserRoleIds': self.default_roles}]}
        return {}

    def made(self, method):
        return [arguments for name, arguments in self.calls if name == method]


LISTENERS = [
    {'id': 'smtp25', 'protocol': 'smtp', 'bind': {'[::]:25': True}},
    {'id': 'smtp465', 'protocol': 'smtp', 'bind': {'[::]:465': True}},
    {'id': 'smtp587', 'protocol': 'smtp', 'bind': {'[::]:587': True}},
    {'id': 'imap', 'protocol': 'imap', 'bind': {'[::]:993': True}},
    {'id': 'pop3', 'protocol': 'pop3', 'bind': {'[::]:995': True}},
    {'id': 'sieve', 'protocol': 'manageSieve', 'bind': {'[::]:4190': True}},
    {'id': 'http', 'protocol': 'http', 'bind': {'[::]:8080': True}},
]
PERSON = {'id': 'u1', '@type': 'User', 'roles': {'@type': 'User'}, 'credentials': {'0': {'@type': 'Password'}}}
SENDER = {'id': 's1', '@type': 'User', 'roles': {'@type': 'Custom', 'roleIds': {}}, 'credentials': {'0': {'@type': 'AppPassword'}}}
ADMIN = {'id': 'a1', '@type': 'User', 'roles': {'@type': 'Admin'}, 'credentials': {'0': {'@type': 'Password'}}}


class Listeners(unittest.TestCase):
    def test_production_keeps_only_incoming_mail_and_the_service_senders_port(self):
        server = FakeStalwart([dict(row) for row in LISTENERS], [])
        bootstrap.restrict_people(server, 'production')
        self.assertEqual(server.made('x:NetworkListener/set'), [{'destroy': ['smtp587', 'imap', 'pop3', 'sieve']}])

    def test_test_keeps_no_mail_protocol_at_all(self):
        server = FakeStalwart([dict(row) for row in LISTENERS], [])
        bootstrap.restrict_people(server, 'test')
        self.assertEqual(server.made('x:NetworkListener/set'), [{'destroy': ['smtp25', 'smtp465', 'smtp587', 'imap', 'pop3', 'sieve']}])

    def test_managesieve_is_matched_whatever_its_case(self):
        # Stalwart 1.1 names it "manageSieve"; the earlier test-only cleanup missed it.
        self.assertTrue(bootstrap.unwanted_listener({'protocol': 'manageSieve'}, 'production'))


class PeoplesRole(unittest.TestCase):
    def test_the_user_role_is_denied_other_mail_apps_and_credentials_of_its_own(self):
        server = FakeStalwart([], [])
        bootstrap.restrict_people(server, 'production')
        update = server.made('x:Role/set')[0]['update']
        self.assertEqual(list(update), ['b'])
        denied = update['b']['disabledPermissions']
        for name in ['imapAuthenticate', 'imapFetch', 'pop3Authenticate', 'pop3Retr', 'sieveAuthenticate', 'sievePutScript',
                     'sysAppPasswordCreate', 'sysAppPasswordUpdate', 'sysApiKeyCreate', 'sysApiKeyUpdate',
                     'sysPasskeyCreate', 'sysPasskeyUpdate', 'sysAccountPasswordUpdate']:
            self.assertTrue(denied.get(name), name)
        # what the webmail and the phone app use stays: JMAP mail, its filters, sending, the webmail's calendars
        for name in ['authenticate', 'emailSend', 'jmapEmailGet', 'jmapEmailSubmissionCreate', 'jmapSieveScriptCreate',
                     'davCalPut', 'sysAppPasswordGet', 'sysAppPasswordDestroy', 'sysPublicKeyCreate']:
            self.assertNotIn(name, denied)
        # mail retention's denial of permanent deletion (P69) is kept, not replaced
        self.assertTrue(denied['jmapEmailDestroy'])
        # no role of our own and no change of the default role
        self.assertFalse([call for call in server.made('x:Role/set') if 'create' in call])
        self.assertFalse(server.made('x:Authentication/set'))

    def test_a_tenants_user_role_or_two_user_roles_stop_the_set_up(self):
        roles = [{'id': 'b', 'description': 'User', 'enabledPermissions': {}, 'disabledPermissions': {}},
                 {'id': 'x', 'description': 'User', 'enabledPermissions': {}, 'disabledPermissions': {}}]
        with self.assertRaisesRegex(ValueError, 'built-in User role'):
            bootstrap.restrict_people(FakeStalwart([], [], roles=roles), 'production')


class PeoplesCredentials(unittest.TestCase):
    def test_people_lose_passwords_app_passwords_and_keys_but_service_senders_and_admins_keep_theirs(self):
        server = FakeStalwart([], [dict(PERSON), dict(SENDER), dict(ADMIN)], app_passwords={'u1': [{'id': 'ap1'}], 's1': [{'id': 'ap2'}]})
        result = bootstrap.restrict_people(server, 'production')
        self.assertEqual(server.made('x:AppPassword/set'), [{'accountId': 'u1', 'destroy': ['ap1']}])
        self.assertEqual(server.made('x:Account/set'), [{'update': {'u1': {'credentials': {}}}}])
        self.assertEqual(result, {'listeners_closed': 0, 'exchange_turned_off': False, 'people': 1, 'credentials_removed': 2, 'restart_needed': True})

    def test_a_second_run_changes_nothing_and_needs_no_restart(self):
        user = {'id': 'b', 'description': 'User', 'roleIds': {}, 'enabledPermissions': dict(USER_PERMISSIONS), 'disabledPermissions': {}}
        user['disabledPermissions'] = bootstrap.denied_permissions(user)
        server = FakeStalwart([{'id': 'smtp25', 'protocol': 'smtp', 'bind': {'[::]:25': True}}], [], roles=[user])
        result = bootstrap.restrict_people(server, 'production')
        self.assertFalse(result['restart_needed'])
        self.assertFalse(server.made('x:Role/set') or server.made('x:NetworkListener/set'))

    def test_exchange_is_turned_off_and_needs_a_restart(self):
        # P163: Stalwart 1.2's Exchange protocols are other mail apps (P18) and retention (P69) is not proved on them.
        server = FakeStalwart([], [], exchange=True)
        result = bootstrap.restrict_people(server, 'production')
        self.assertEqual(server.made('x:Exchange/set'), [{'update': {'singleton': {'enable': False}}}])
        self.assertTrue(result['exchange_turned_off'])
        self.assertTrue(result['restart_needed'])

    def test_exchange_already_off_or_absent_is_left_alone(self):
        for state in (False, None):
            server = FakeStalwart([], [], exchange=state)
            result = bootstrap.restrict_people(server, 'production')
            self.assertEqual(server.made('x:Exchange/set'), [])
            self.assertFalse(result['exchange_turned_off'])

    def test_production_restarts_the_server_after_a_change(self):
        # seen on the test server: listeners and roles take effect only after a restart
        source = (ROOT / 'integrations/mail/stalwart_bootstrap.py').read_text(encoding='utf-8')
        self.assertIn("if policy['restart_needed'] and profile['tier']=='production':", source)


class PublishedPorts(unittest.TestCase):
    def test_mail_app_ports_are_never_published(self):
        for binding in ['192.0.2.10:993:993', '192.0.2.10:587:587', '100.64.0.10:993:993']:
            with self.assertRaisesRegex(ValueError, 'Mail app ports are not published'):
                check_mail_port(binding)

    def test_the_service_senders_port_binds_a_private_address_only(self):
        with self.assertRaisesRegex(ValueError, 'binds a private address only'):
            check_mail_port('192.0.2.10:465:465')
        check_mail_port('100.64.0.10:465:465')
        check_mail_port('10.0.0.5:465:465')

    def test_incoming_mail_may_be_published(self):
        check_mail_port('192.0.2.10:25:25')


class OurClientsOnly(unittest.TestCase):
    def test_only_our_clients_sign_ins_are_accepted(self):
        source = (ROOT / 'integrations/mail/stalwart_bootstrap.py').read_text(encoding='utf-8')
        self.assertIn("'acceptedAudiences':{name:True for name in [profile['client_id'],*profile.get('extra_client_ids',[])]}", source)
        self.assertIn("policy=restrict_people(client,profile['tier'])", source)

    def test_the_webmail_does_not_offer_app_passwords_or_other_mail_apps(self):
        overlay = ROOT / 'integrations/mail/overlay'
        policy = (overlay / 'components/cloud-mail-policy.tsx').read_text(encoding='utf-8')
        self.assertIn('[data-testid="settings-tab-security"]{display:none!important}', policy)
        layout = (overlay / 'app/(main)/layout.tsx').read_text(encoding='utf-8')
        self.assertIn('import { CloudMailPolicy } from "@/components/cloud-mail-policy";', layout)
        self.assertIn('<CloudMailPolicy />', layout)


if __name__ == '__main__':
    unittest.main()
