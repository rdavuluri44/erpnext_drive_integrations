"""The chat stack (P73): Synapse with the Matrix Authentication Service, signing in through the sign-in service.

Offline: the script that writes both configurations runs for real against a temporary folder (without the signing
key, which needs the `cryptography` package of the Synapse image), and the stack file and the test routes are read
as data. Every value below is a made-up placeholder.
"""
import importlib.util
import json
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('chat_configure', ROOT / 'integrations/chat/configure.py')
configure = importlib.util.module_from_spec(spec)
spec.loader.exec_module(configure)

ENV = {
    'CHAT_SERVER_NAME': 'chat.example.net', 'CHAT_PUBLIC_URL': 'https://chat.example.net',
    'CHAT_AUTH_URL': 'https://chat-auth.example.net/', 'SYNAPSE_DB_PASSWORD': 'placeholder-a',
    'MAS_DB_PASSWORD': 'placeholder-b', 'SHARED_SECRET': 'placeholder-c', 'MACAROON_SECRET': 'placeholder-d',
    'FORM_SECRET': 'placeholder-e', 'MAS_ENCRYPTION_SECRET': 'placeholder-f',
    'UPSTREAM_ID': '01KBCHATSS0PR0V1DERAAAAAAA', 'UPSTREAM_ISSUER': 'https://sso.example.net/application/o/chat/',
    'UPSTREAM_CLIENT_ID': 'chat', 'UPSTREAM_CLIENT_SECRET': 'placeholder-g', 'UPSTREAM_NAME': 'Company sign-in',
    'LOCALPART_TEMPLATE': '{{ user.chat_name }}',
    'BRIDGE_AS_TOKEN': 'placeholder-h', 'BRIDGE_HS_TOKEN': 'placeholder-i',
    'NETWORK_SUBNET': '172.30.250.0/24', 'ALERTS_APP_ID': 'com.example.app', 'FEDERATION': 'off',
    'CHAT_WEB_URL': 'https://chat-web.example.net', 'APP_REDIRECT': 'https://erp.example.net/chat-signed-in',
    'CALLS': 'off', 'CALL_URL': 'https://chat-call.example.net',
    'CALL_KEY': 'placeholder-j', 'CALL_SECRET': 'placeholder-k-' + 'x' * 32,
    'CALL_SIGNAL_ADDRESS': '172.17.0.1',
    'CALL_AS_TOKEN': 'placeholder-l-' + 'y' * 32, 'CALL_HS_TOKEN': 'placeholder-m-' + 'z' * 32,
}
CALLS = {**ENV, 'CALLS': 'On'}
# Made-up certificate digests (32 bytes each), as Android shows them.
TEST_KEY = ':'.join(['AB'] * 32)
RELEASE_KEY = 'cd' * 32
STACK = json.loads((ROOT / 'deployment/stacks/chat.compose.json').read_text(encoding='utf-8'))
INPUTS = json.loads((ROOT / 'deployment/stacks/inputs.json').read_text(encoding='utf-8'))
KEY_FILE = 'signing' + '.pem'
filter_spec = importlib.util.spec_from_file_location('chat_alerts_filter', ROOT / 'integrations/chat/alerts_filter.py')
alerts_filter = importlib.util.module_from_spec(filter_spec)
filter_spec.loader.exec_module(alerts_filter)


class Configuration(unittest.TestCase):
    def setUp(self):
        self.values = configure.settings(ENV)
        self.synapse = configure.homeserver(self.values)
        self.mas = configure.mas(self.values)

    def test_sign_in_only_through_the_sign_in_service(self):
        self.assertFalse(self.synapse['enable_registration'])
        self.assertEqual(self.synapse['password_config'], {'enabled': False})
        self.assertTrue(self.synapse['matrix_authentication_service']['enabled'])
        self.assertEqual(self.mas['passwords'], {'enabled': False})
        providers = self.mas['upstream_oauth2']['providers']
        self.assertEqual(len(providers), 1, 'one provider and no passwords: MAS goes straight to it')
        self.assertEqual(providers[0]['claims_imports']['localpart']['action'], 'require')
        self.assertIn('chat', providers[0]['scope'].split(), 'the chat name comes with its own scope')
        self.assertEqual(INPUTS['CI_CHAT_CONFIGURE_LOCALPART_TEMPLATE']['default'], '{{ user.chat_name }}')
        mappings = json.loads((ROOT / 'deployment/scope-mappings.example.json').read_text(encoding='utf-8'))
        chat = [m for m in mappings if m['scope_name'] == 'chat']
        self.assertEqual(len(chat), 1)
        self.assertIn('chat_name', chat[0]['expression'])

    def test_the_sign_in_services_logout_ends_the_browser_and_the_chat_screens_tokens(self):
        # P198: MAS 1.31.1 does nothing by default; `logout_all` would also end a phone signed in by a device code, which is off.
        self.assertEqual(self.mas['upstream_oauth2']['providers'][0]['on_backchannel_logout'], 'logout_all')
        self.assertIs(self.mas['oauth']['device_code_grant_enabled'], False)

    def test_people_cannot_change_what_the_sign_in_service_says(self):
        account = self.mas['account']
        for name in ('email_change_allowed', 'displayname_change_allowed', 'password_registration_enabled',
                     'password_change_allowed', 'password_recovery_enabled', 'account_deactivation_allowed'):
            self.assertIs(account[name], False, name)
        imports = self.mas['upstream_oauth2']['providers'][0]['claims_imports']
        self.assertEqual(imports['displayname']['action'], 'force')
        self.assertEqual(imports['email']['action'], 'force')

    def test_no_federation_and_rooms_not_encrypted_by_default(self):
        self.assertEqual(self.synapse['federation_domain_whitelist'], [])
        self.assertEqual(self.synapse['trusted_key_servers'], [])
        self.assertEqual(self.synapse['encryption_enabled_by_default_for_room_type'], 'off')
        names = [name for listener in self.synapse['listeners'] for r in listener['resources'] for name in r['names']]
        self.assertEqual(names, ['client'], 'no federation resource is served')
        self.assertNotIn('serve_server_wellknown', self.synapse)
        self.assertEqual(INPUTS['CI_CHAT_CONFIGURE_FEDERATION'], {'kind': 'setting', 'default': 'off'},
                         'chatting with other servers is off unless the administrator turns it on (owner, 29 November 2026)')

    def test_the_administrator_may_let_people_chat_with_other_servers(self):
        on = configure.homeserver(configure.settings({**ENV, 'FEDERATION': 'On'}))
        names = [name for listener in on['listeners'] for r in listener['resources'] for name in r['names']]
        self.assertEqual(names, ['client', 'federation'])
        self.assertNotIn('federation_domain_whitelist', on, 'every other server may be reached')
        self.assertIs(on['serve_server_wellknown'], True, 'other servers find this one on port 443')
        self.assertIs(on['allow_public_rooms_over_federation'], False, 'the room directory stays private')
        self.assertIs(on['auto_accept_invites']['only_from_local_users'], True, 'outsiders cannot pull people in')
        with self.assertRaises(ValueError) as refused:
            configure.settings({**ENV, 'FEDERATION': 'sometimes'})
        self.assertIn('FEDERATION', str(refused.exception))

    def test_no_room_is_ever_encrypted(self):
        import asyncio
        self.assertEqual(self.synapse['modules'], [{'module': 'company_rules.CompanyRules',
                                                     'config': {'virus_scan': configure.SCANNER, 'file_rule': True}}],
                         'P273: uploads are scanned unless VIRUS_SCAN is off; P17: the file rule always')
        self.assertEqual(self.synapse['extra_well_known_client_content'],
                         {'io.element.e2ee': {'default': False, 'force_disable': True}},
                         'chat apps are told not to offer encryption')
        self.assertEqual(STACK['services']['synapse']['environment']['PYTHONPATH'], '/config',
                         'Synapse finds the rule module next to its configuration')
        module = types.ModuleType('company_rules')
        exec(compile(configure.COMPANY_RULES, 'company_rules.py', 'exec'), module.__dict__)
        registered = {}
        api = types.SimpleNamespace(register_third_party_rules_callbacks=lambda **kw: registered.update(kw))
        module.CompanyRules(module.CompanyRules.parse_config({}), api)
        self.assertEqual(sorted(registered), ['check_event_allowed', 'on_create_room'])
        request = {'name': 'x', 'initial_state': [
            {'type': 'm.room.encryption', 'state_key': '', 'content': {'algorithm': 'm.megolm.v1.aes-sha2'}},
            {'type': 'm.room.history_visibility', 'state_key': '', 'content': {'history_visibility': 'shared'}}]}
        asyncio.run(registered['on_create_room'](None, request, False))
        self.assertEqual([e['type'] for e in request['initial_state']], ['m.room.history_visibility'],
                         'a new room asked for with encryption is made without it')
        event = lambda kind: types.SimpleNamespace(type=kind)  # noqa: E731
        self.assertEqual(asyncio.run(registered['check_event_allowed'](event('m.room.encryption'), {})), (False, None))
        self.assertEqual(asyncio.run(registered['check_event_allowed'](event('m.room.message'), {})), (True, None))

    def test_files_sent_straight_to_the_chat_server_are_refused_only_when_the_setting_says_so(self):
        import asyncio
        self.assertEqual(INPUTS['CI_CHAT_CONFIGURE_DIRECT_FILES'], {'kind': 'setting', 'default': 'on'})
        off = configure.homeserver(configure.settings({**ENV, 'DIRECT_FILES': 'Off'}))['modules'][0]['config']
        self.assertIs(off['files_only_in_drive'], True)
        with self.assertRaises(ValueError):
            configure.settings({**ENV, 'DIRECT_FILES': 'maybe'})
        module = types.ModuleType('company_rules')
        exec(compile(configure.COMPANY_RULES, 'company_rules.py', 'exec'), module.__dict__)

        def allowed(config, kind, content):
            registered = {}
            module.CompanyRules(config, types.SimpleNamespace(register_third_party_rules_callbacks=lambda **kw: registered.update(kw),
                                                              register_spam_checker_callbacks=lambda **kw: None))
            return asyncio.run(registered['check_event_allowed'](types.SimpleNamespace(type=kind, content=content), {}))[0]
        link = {'msgtype': 'm.text', 'body': 'plan.pdf (1 KB)', 'com.unformat.file_link': {'link': 'FL-0001'}}
        file = {'msgtype': 'm.file', 'body': 'plan.pdf', 'url': 'mxc://x/y'}
        for kind, content, good in (('m.room.message', link, True), ('m.room.message', {'msgtype': 'm.text', 'body': 'hello'}, True),
                                    ('m.room.avatar', {'url': 'mxc://x/y'}, True), ('m.room.member', {'avatar_url': 'mxc://x/y'}, True),
                                    ('m.room.message', file, False), ('m.room.message', {'msgtype': 'm.image', 'file': {}}, False),
                                    ('m.room.message', {'msgtype': 'm.text', 'body': 'x', 'url': 'mxc://x/y'}, False),
                                    ('m.room.message', {'msgtype': 'm.text', 'body': '* x', 'm.new_content': file}, False),
                                    ('m.sticker', {'url': 'mxc://x/y'}, False)):
            self.assertIs(allowed({'files_only_in_drive': True}, kind, content), good, (kind, content))
            self.assertIs(allowed({}, kind, content), True, 'as before without the setting')

    def test_the_business_system_has_a_bot_and_needs_no_admin_right(self):
        bridge = configure.bridge(self.values)
        self.assertEqual(self.synapse['app_service_config_files'], ['/config/bridge.yaml'])
        self.assertIsNone(bridge['url'], 'Synapse never calls the business system')
        self.assertEqual(bridge['sender_localpart'], 'erp')
        users = bridge['namespaces']['users']
        self.assertEqual(len(users), 1)
        self.assertTrue(users[0]['exclusive'], 'nobody else can take the bot\'s name')
        self.assertTrue(re.fullmatch(users[0]['regex'], '@erp:chat.example.net'))
        self.assertFalse(re.fullmatch(users[0]['regex'], '@erp:chatXexample.net'), 'the dots of the name are literal')
        self.assertFalse(re.fullmatch(users[0]['regex'], '@someone:chat.example.net'), 'the bot cannot act as a person')
        alias = bridge['namespaces']['aliases'][0]['regex']
        self.assertTrue(re.fullmatch(alias, '#site-north-yard:chat.example.net'))
        self.assertTrue(re.fullmatch(alias, '#notices-asha.d:chat.example.net'))
        self.assertFalse(re.fullmatch(alias, '#lunch:chat.example.net'))
        self.assertNotEqual(bridge['as_token'], bridge['hs_token'])
        with self.assertRaises(ValueError):
            configure.settings({**ENV, 'BRIDGE_HS_TOKEN': ENV['BRIDGE_AS_TOKEN']})
        self.assertEqual(self.synapse['auto_accept_invites'],
                         {'enabled': True, 'only_for_direct_messages': False, 'only_from_local_users': True},
                         'the bot puts people into rooms by inviting them; only this server can invite')
        self.assertFalse([c for c in self.mas['clients'] if c['client_auth_method'] != 'none' or 'client_secret' in c],
                         'no client with a secret, so none can get admin rights without a person')
        self.assertNotIn('policy', self.mas)
        self.assertNotIn('server_notices', self.synapse, 'the bot makes the Notices room of each person itself')

    def test_only_the_desk_s_chat_screen_and_our_phone_app_may_sign_people_in(self):
        # P18, P73 (owner, 29 November 2026): chat only in the Desk and in our app.
        clients = {c['client_id']: c for c in self.mas['clients']}
        self.assertEqual(set(clients), {configure.DESK_CLIENT_ID, configure.APP_CLIENT_ID})
        for client_id in clients:
            self.assertTrue(configure.ULID.fullmatch(client_id), client_id)
        self.assertEqual(clients[configure.DESK_CLIENT_ID]['redirect_uris'],
                         ['https://chat-web.example.net/', 'https://chat-web.example.net/?no_universal_links=true'],
                         'Element returns to its own address with this query')
        self.assertEqual(clients[configure.APP_CLIENT_ID]['redirect_uris'], ['https://erp.example.net/chat-signed-in'])
        resources = [r['name'] for r in self.mas['http']['listeners'][0]['resources']]
        self.assertNotIn('compat', resources, 'no old-style login for other chat apps')
        self.assertIn('oauth', resources)
        self.assertEqual(self.mas['oauth'], {'device_code_grant_enabled': False})
        config = json.loads((ROOT / 'integrations/chat/element-config.json').read_text(encoding='utf-8'))
        self.assertEqual(config['oidc_static_clients'],
                         {'https://chat-auth.example.com/': {'client_id': configure.DESK_CLIENT_ID}},
                         'the Desk\'s chat screen signs in as its known client and never registers itself')
        self.assertEqual(INPUTS['CI_CHAT_CONFIGURE_CHAT_WEB_URL'], {'kind': 'setting', 'default': 'https://chat-web.example.com/'})
        self.assertTrue(configure.APP_REDIRECT.fullmatch(INPUTS['CI_CHAT_CONFIGURE_APP_REDIRECT']['default']))
        for bad in ('https://elsewhere.example.net/', 'http://localhost/', 'no scheme'):
            with self.assertRaises(ValueError):
                configure.settings({**ENV, 'APP_REDIRECT': bad})

    def test_the_app_returns_only_through_its_verified_https_link(self):
        # P147 (owner, 6 December 2026; C2 on #225): an https App Link on the ERP's host, one fixed path. A private
        # scheme can be claimed by any app on the phone, so it is refused now.
        self.assertEqual(configure.APP_LINK_PATH, '/chat-signed-in')
        self.assertEqual(INPUTS['CI_CHAT_CONFIGURE_APP_REDIRECT']['default'], 'https://erp.example.com/chat-signed-in')
        for bad in ('com.example.app:/chat', 'in.unformat.erp:/chat', 'http://erp.example.net/chat-signed-in',
                    'https://erp.example.net/chat-signed-in/', 'https://erp.example.net/chat-signed-in?x=1',
                    'https://erp.example.net/signed-in', 'https://erp.example.net/mail-signed-in',
                    'https://user@erp.example.net/chat-signed-in', 'https://erp.example.net:8443/chat-signed-in',
                    'https://ERP.example.net/chat-signed-in', 'https://erp.example.net/app/chat-signed-in'):
            with self.assertRaises(ValueError, msg=bad):
                configure.settings({**ENV, 'APP_REDIRECT': bad})

    def test_the_return_page_needs_no_sign_in_and_drops_the_answer(self):
        # The same as the mail sign-in's /mail-signed-in (P148): a static page outside /app, past the sign-in gate,
        # not in the ERP's access log; the ERP's assetlinks.json (P134) verifies the link for the app.
        self.assertEqual((ROOT / 'deployment/config/proxy/identity-apps.yaml').read_text().count('Path(`/chat-signed-in`)'), 2)
        self.assertIn("'Path(`/chat-signed-in`)'", (ROOT / 'tools/prepare_ingress.py').read_text())
        page = (ROOT / 'erpnext_drive_integrations/www/chat_signed_in.html').read_text(encoding='utf-8')
        self.assertIn("history.replaceState(null,'',location.pathname)", page)
        self.assertIn('no-referrer', page)
        hooks = (ROOT / 'erpnext_drive_integrations/portal/hooks.py').read_text()
        self.assertIn("{'from_route':'/chat-signed-in','to_route':'chat_signed_in'}", hooks)
        nginx = (ROOT / 'deployment/erp/frappe.conf.template').read_text()
        block = nginx[nginx.index('location ~ ^/((mail|chat)-signed-in|received-file)$'):]   # exact names: the regular expression ends in $
        self.assertIn('access_log off;', block[:block.index('}')])

    def test_both_sides_share_one_value_and_name_each_other(self):
        self.assertEqual(self.synapse['matrix_authentication_service']['secret'], self.mas['matrix']['secret'])
        self.assertEqual(self.synapse['matrix_authentication_service']['endpoint'], 'http://mas:8080/')
        self.assertEqual(self.mas['matrix']['endpoint'], 'http://synapse:8008')
        self.assertEqual(self.mas['matrix']['homeserver'], self.synapse['server_name'])
        self.assertIn('@database-mas:5432/mas', self.mas['database']['uri'])
        self.assertEqual(self.synapse['database']['args']['host'], 'database-synapse')

    def test_addresses_end_in_a_slash_and_the_key_is_stable_hex(self):
        self.assertEqual(self.synapse['public_baseurl'], 'https://chat.example.net/')
        self.assertEqual(self.mas['http']['public_base'], 'https://chat-auth.example.net/')
        key = self.mas['secrets']['encryption']
        self.assertRegex(key, r'^[0-9a-f]{64}$')
        self.assertEqual(key, configure.encryption_key('placeholder-f'), 'the same input gives the same key')
        self.assertNotEqual(key, configure.encryption_key('another'))

    def test_bad_settings_are_named_without_their_values(self):
        for change, word in (({'SHARED_SECRET': ''}, 'SHARED_SECRET'), ({'UPSTREAM_ID': 'not-a-ulid'}, 'ULID'),
                             ({'CHAT_PUBLIC_URL': 'http://chat.example.net/'}, 'https'),
                             ({'CHAT_SERVER_NAME': 'Chat Example'}, 'host name')):
            with self.assertRaises(ValueError) as refused:
                configure.settings({**ENV, **change})
            self.assertIn(word, str(refused.exception))
            for value in ('placeholder-a', 'placeholder-g', 'placeholder-d'):
                self.assertNotIn(value, str(refused.exception))

    def test_files_are_written_private_and_the_signing_key_is_kept(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(configure, 'signing_key', return_value=b'KEY-1'):
            root = Path(folder)
            self.assertEqual(configure.main(ENV, root / 's', root / 'm', root / 'd', links_dir=root / 'l'), 0)
            self.assertEqual(json.loads((root / 's/homeserver.yaml').read_text())['server_name'], 'chat.example.net')
            self.assertEqual(json.loads((root / 'm/config.yaml').read_text())['matrix']['homeserver'], 'chat.example.net')
            self.assertEqual((root / 'm' / KEY_FILE).read_bytes(), b'KEY-1')
            self.assertEqual((root / 's/company_rules.py').read_text(), configure.COMPANY_RULES)
            with mock.patch.object(configure, 'signing_key', return_value=b'KEY-2'):
                self.assertEqual(configure.main({**ENV, 'UPSTREAM_NAME': 'Renamed'}, root / 's', root / 'm', root / 'd',
                                                links_dir=root / 'l'), 0)
            self.assertEqual((root / 'm' / KEY_FILE).read_bytes(), b'KEY-1', 'a second run keeps the key')
            renamed = json.loads((root / 'm/config.yaml').read_text())['upstream_oauth2']['providers'][0]['human_name']
            self.assertEqual(renamed, 'Renamed', 'the configuration itself is rewritten')
            if sys.platform != 'win32':
                for name in ('s/homeserver.yaml', 'm/config.yaml', 'm/' + KEY_FILE):
                    self.assertEqual((root / name).stat().st_mode & 0o777, 0o600, name)

    def test_missing_settings_stop_before_anything_is_written(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertEqual(configure.main({**ENV, 'UPSTREAM_CLIENT_SECRET': ''}, root / 's', root / 'm', root / 'd',
                                            links_dir=root / 'l'), 1)
            self.assertFalse((root / 'l').exists())
            self.assertFalse((root / 's').exists())

    def test_alerts_only_go_to_the_gateway_inside_this_stacks_own_network(self):
        self.assertEqual(self.synapse['ip_range_whitelist'], ['172.30.250.0/24'])
        self.assertTrue(configure.ALERTS_URL.startswith('http://alerts-gateway:5000/'))
        for bad, word in (('10.0.0.0/8', 'at most 256'), ('8.8.8.0/24', 'private'), ('not a network', 'network')):
            with self.assertRaises(ValueError) as refused:
                configure.settings({**ENV, 'NETWORK_SUBNET': bad})
            self.assertIn(word, str(refused.exception))
        with self.assertRaises(ValueError):
            configure.settings({**ENV, 'ALERTS_APP_ID': 'not an app id'})

    def test_the_gateway_is_configured_only_where_a_key_was_placed(self):
        made_up = {'type': 'service_account', 'project_id': 'example-project', 'private_key': 'placeholder-k',
                   'client_email': 'sender@example-project.example'}
        gateway = configure.alerts(self.values, made_up)
        self.assertEqual(gateway['apps'], {'com.example.app': {
            'type': 'gcm', 'api_version': 'v1', 'project_id': 'example-project',
            'service_account_file': '/config/' + configure.ALERTS_KEY_NAME}})
        self.assertNotIn('placeholder-k', json.dumps(gateway), 'the key stays in its own file')
        with self.assertRaises(ValueError):
            configure.alerts(self.values, {'type': 'authorized_user'})
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(configure, 'signing_key', return_value=b'KEY-1'):
            root = Path(folder)
            (root / 'k').mkdir()
            run = lambda: configure.main(ENV, root / 's', root / 'm', root / 'd', root / 'k', root / 'a', root / 'l')  # noqa: E731
            self.assertEqual(run(), 0)
            self.assertFalse((root / 'a' / 'sygnal.yaml').exists(), 'no key, no gateway configuration')
            (root / 'k' / configure.ALERTS_KEY_NAME).write_text(json.dumps(made_up))
            self.assertEqual(run(), 0)
            self.assertEqual(json.loads((root / 'a' / 'sygnal.yaml').read_text())['http']['port'], 5000)
            self.assertEqual(json.loads((root / 'a' / configure.ALERTS_KEY_NAME).read_text()), made_up)
            (root / 'k' / configure.ALERTS_KEY_NAME).unlink()
            self.assertEqual(run(), 0)
            self.assertFalse((root / 'a' / 'sygnal.yaml').exists(), 'the key was taken away: nothing stale stays')
            self.assertFalse((root / 'a' / configure.ALERTS_KEY_NAME).exists())
            (root / 'k' / configure.ALERTS_KEY_NAME).write_text('not json')
            self.assertEqual(run(), 1, 'a wrong key file stops the run')


class AppLink(unittest.TestCase):
    """The chat stack's settings and its `links` service (P146). The app's sign-in return is tested in
    test_the_app_signs_in_only_through_its_https_app_link (C2, 6 December 2026)."""

    def values(self, **change):
        return configure.settings({**ENV, **change})

    def test_a_taken_chat_name_is_never_linked_to_another_person(self):
        localpart = configure.mas(self.values())['upstream_oauth2']['providers'][0]['claims_imports']['localpart']
        self.assertEqual(localpart['on_conflict'], 'fail')

    def test_synapse_calls_nothing_outside_its_own_network_while_other_servers_are_off(self):
        off = configure.homeserver(self.values())
        self.assertEqual(off['ip_range_blacklist'], ['0.0.0.0/0', '::/0'])
        self.assertEqual(off['ip_range_whitelist'], ['172.30.250.0/24'], 'alerts still reach our filter')
        self.assertNotIn('ip_range_blacklist', configure.homeserver(self.values(FEDERATION='on')))

    def test_the_chat_address_is_a_bare_host(self):
        for bad in ('https://chat.example.net/matrix/', 'https://chat.example.net:8448/', 'https://Chat.Example.net/'):
            with self.assertRaises(ValueError, msg=bad):
                self.values(CHAT_PUBLIC_URL=bad)

    def test_the_server_name_s_discovery_files(self):
        files = configure.links(self.values(CHAT_SERVER_NAME='example.net'))
        self.assertEqual(json.loads(files['matrix-client.json']), {
            'm.homeserver': {'base_url': 'https://chat.example.net/'},
            'io.element.e2ee': {'default': False, 'force_disable': True}})
        self.assertEqual(json.loads(files['matrix-client.json'])['io.element.e2ee'],
                         configure.homeserver(self.values())['extra_well_known_client_content']['io.element.e2ee'],
                         'the same as Synapse says on the chat address')
        self.assertIsNone(files['matrix-server.json'], 'other servers only when the administrator allows them')
        on = configure.links(self.values(CHAT_SERVER_NAME='example.net', FEDERATION='on'))
        self.assertEqual(json.loads(on['matrix-server.json']), {'m.server': 'chat.example.net:443'})

    def test_with_calls_the_server_name_s_discovery_leads_to_the_call_server_and_the_openid_check(self):
        # The join of P140 (calls) and P146 (the server name on the company's own domain): the call token service
        # finds Synapse's OpenID check through `/.well-known/matrix/server` on the server name, and older apps find
        # the call server in the client discovery file, so the `links` service serves both as Synapse does.
        values = self.values(CHAT_SERVER_NAME='example.net', CALLS='on')
        files = configure.links(values)
        self.assertEqual(json.loads(files['matrix-server.json']), {'m.server': 'chat.example.net:443'})
        client = json.loads(files['matrix-client.json'])
        self.assertEqual(client['org.matrix.msc4143.rtc_foci'],
                         [{'type': 'livekit', 'livekit_service_url': 'https://chat-call.example.net/livekit/jwt'}])
        self.assertEqual({k: v for k, v in client.items() if k != 'm.homeserver'},
                         configure.homeserver(values)['extra_well_known_client_content'])
        self.assertNotIn('org.matrix.msc4143.rtc_foci', json.loads(configure.links(self.values())['matrix-client.json']))

    def test_the_links_service_no_longer_serves_the_app_s_return(self):
        # Owner, 6 December 2026 (C2): the return is https://<ERP host>/chat-signed-in; the chat address's
        # /phone/chat, its page and its assetlinks.json are gone.
        files = configure.links(self.values())
        self.assertEqual(sorted(name for name, data in files.items() if name in configure.LINK_FILES),
                         sorted(configure.LINK_FILES))
        for name in configure.RETIRED_LINK_FILES:
            self.assertIsNone(files[name], name)
        self.assertFalse(hasattr(configure, 'RETURN_PAGE'))

    def test_files_are_written_and_what_no_longer_applies_is_removed(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(configure, 'signing_key', return_value=b'KEY-1'):
            root = Path(folder)
            run = lambda env: configure.main(env, root / 's', root / 'm', root / 'd', root / 'k', root / 'a', root / 'l')  # noqa: E731
            (root / 'l').mkdir()
            for name in configure.RETIRED_LINK_FILES:
                (root / 'l' / name).write_text('left by an earlier version')
            self.assertEqual(run({**ENV, 'FEDERATION': 'on'}), 0)
            self.assertEqual(sorted(p.name for p in (root / 'l').iterdir()), sorted(configure.LINK_FILES),
                             'the retired files are removed')
            if sys.platform != 'win32':
                self.assertEqual((root / 'l/matrix-client.json').stat().st_mode & 0o777, 0o644, 'nothing secret')
            self.assertEqual(run(ENV), 0)
            self.assertEqual(sorted(p.name for p in (root / 'l').iterdir()), ['matrix-client.json'])

    def test_alerts_never_carry_a_message_s_content(self):
        # Owner, 1 December 2026 (C7): only room and event IDs may pass through Google.
        self.assertEqual(configure.homeserver(self.values())['push'],
                         {'include_content': False, 'group_unread_count_by_room': True})


class AlertsFilter(unittest.TestCase):
    """Review of 2b243b4: Synapse still sends the sender and the room's name to a pusher that is not event_id_only."""
    FULL = {'notification': {
        'event_id': '$e1', 'room_id': '!r1:chat.example.net', 'type': 'm.room.message',
        'sender': '@asha.d:chat.example.net', 'sender_display_name': 'Asha D', 'room_name': 'North Yard',
        'room_alias': '#site-north:chat.example.net', 'user_is_target': False, 'prio': 'high',
        'content': {'msgtype': 'm.text', 'body': 'secret plans'},
        'counts': {'unread': 2, 'missed_calls': 0, 'extra': 'x'},
        'devices': [{'app_id': 'com.example.app', 'pushkey': 'token-1', 'pushkey_ts': 1,
                     'data': {'format': 'full', 'url': 'http://alerts-gateway:5000/_matrix/push/v1/notify',
                              'default_payload': {'k': 1}},
                     'tweaks': {'sound': 'default'}}]}}

    def test_only_ids_counts_and_the_phone_s_own_details_pass(self):
        kept = alerts_filter.strip(json.loads(json.dumps(self.FULL)))
        self.assertEqual(kept, {'notification': {
            'event_id': '$e1', 'room_id': '!r1:chat.example.net', 'prio': 'high',
            'counts': {'unread': 2, 'missed_calls': 0},
            'devices': [{'app_id': 'com.example.app', 'pushkey': 'token-1', 'pushkey_ts': 1,
                         'data': {'format': 'full', 'default_payload': {'k': 1}}, 'tweaks': {'sound': 'default'}}]}})
        text = json.dumps(kept)
        for word in ('Asha', 'asha.d', 'North', 'secret', 'site-north', 'gateway'):
            self.assertNotIn(word, text)

    def test_the_filter_s_limits_and_its_quiet_errors(self):
        self.assertEqual(alerts_filter.TIMEOUT, 10)
        deep = ('{"notification":' + '[' * 100000 + ']' * 100000 + '}')
        with self.assertRaises((ValueError, RecursionError)):
            alerts_filter.strip(json.loads(deep))
        source = (ROOT / 'integrations/chat/alerts_filter.py').read_text(encoding='utf-8')
        self.assertIn('except (ValueError, RecursionError):', source)
        self.assertIn('def handle_error(self, request, client_address):', source)
        import io
        with mock.patch.object(sys, 'stdout', io.StringIO()) as out:
            try:
                raise RuntimeError('x')
            except RuntimeError:
                alerts_filter.Server.handle_error(None, None, ('192.0.2.7', 4242))
        self.assertEqual(out.getvalue(), 'request failed: RuntimeError\n')

    def test_a_badge_only_alert_passes_and_anything_else_is_refused(self):
        badge = {'notification': {'counts': {'unread': 0}, 'devices': [{'app_id': 'a.b', 'pushkey': 'p'}]}}
        self.assertEqual(alerts_filter.strip(badge), badge)
        for bad in ([], {}, {'notification': {}}, {'notification': {'devices': 'x'}}):
            with self.assertRaises(ValueError):
                alerts_filter.strip(bad)

    def test_it_forwards_the_stripped_alert_and_answers_only_rejected_keys(self):
        import http.server
        import threading
        import urllib.request
        received = []

        class Upstream(http.server.BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                received.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                data = json.dumps({'rejected': ['token-1'], 'debug': 'internal'}).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass
        upstream = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Upstream)
        front = http.server.ThreadingHTTPServer(('127.0.0.1', 0), alerts_filter.Handler)
        for server in (upstream, front):
            threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with mock.patch.object(alerts_filter, 'UPSTREAM', 'http://127.0.0.1:%d%s' % (upstream.server_port,
                                                                                      alerts_filter.PATH)), \
                    mock.patch.object(alerts_filter.Handler, 'log_message', lambda *a: None):
                base = 'http://127.0.0.1:%d' % front.server_port
                answer = urllib.request.urlopen(urllib.request.Request(
                    base + alerts_filter.PATH, data=json.dumps(self.FULL).encode(), method='POST',
                    headers={'Content-Type': 'application/json'}), timeout=5)
                self.assertEqual(json.loads(answer.read()), {'rejected': ['token-1']})
                self.assertEqual(received, [alerts_filter.strip(json.loads(json.dumps(self.FULL)))])
                for path, body in (('/_matrix/push/v1/other', b'{}'), (alerts_filter.PATH, b'not json')):
                    with self.assertRaises(urllib.error.HTTPError):
                        urllib.request.urlopen(urllib.request.Request(base + path, data=body, method='POST'), timeout=5)
                self.assertEqual(len(received), 1, 'nothing else reaches the gateway')
                self.assertEqual(urllib.request.urlopen(base + '/health', timeout=5).status, 200)
        finally:
            for server in (upstream, front):
                server.shutdown()
                server.server_close()


class Stack(unittest.TestCase):
    def test_every_setting_the_script_needs_is_passed_and_declared(self):
        passed = STACK['services']['configure']['environment']
        self.assertEqual(set(passed), set(configure.REQUIRED) | set(configure.OPTIONAL))
        for name, value in passed.items():
            pattern = r'\$\{(CI_CHAT_CONFIGURE_[A-Z_]+):\?[^}]*\}'
            if name == 'CALL_PUBLIC_ADDRESS':  # the one that is empty by default
                pattern = r'\$\{(CI_CHAT_CONFIGURE_[A-Z_]+)\}'
            declared = re.fullmatch(pattern, value)
            self.assertTrue(declared, name)
            self.assertEqual(declared.group(1), 'CI_CHAT_CONFIGURE_' + name)
            self.assertIn(declared.group(1), INPUTS)

    def test_the_client_value_is_never_generated_and_the_others_are(self):
        self.assertEqual(INPUTS['CI_CHAT_CONFIGURE_UPSTREAM_CLIENT_SECRET'], {'kind': 'secret', 'generate': False})
        for name in ('SYNAPSE_DB_PASSWORD', 'MAS_DB_PASSWORD', 'SHARED_SECRET', 'MACAROON_SECRET', 'FORM_SECRET',
                     'MAS_ENCRYPTION_SECRET', 'BRIDGE_AS_TOKEN', 'BRIDGE_HS_TOKEN'):
            self.assertEqual(INPUTS['CI_CHAT_CONFIGURE_' + name], {'kind': 'secret', 'generate': True}, name)
        self.assertTrue(configure.ULID.fullmatch(INPUTS['CI_CHAT_CONFIGURE_UPSTREAM_ID']['default']))

    def test_services_wait_for_the_configuration_and_their_database(self):
        services = STACK['services']
        self.assertEqual(services['configure']['restart'], 'no')
        for name, database in (('synapse', 'database-synapse'), ('mas', 'database-mas')):
            needs = services[name]['depends_on']
            self.assertEqual(needs['configure'], {'condition': 'service_completed_successfully'})
            self.assertEqual(needs[database], {'condition': 'service_healthy'})
            self.assertTrue(any(v.endswith(':/config:ro') for v in services[name]['volumes']), name + ' only reads its file')
        self.assertEqual(services['database-synapse']['environment']['POSTGRES_INITDB_ARGS'], '--encoding=UTF8 --locale=C')

    def test_databases_stay_inside_the_stack_and_ports_are_private(self):
        services = STACK['services']
        for name in ('database-synapse', 'database-mas', 'configure'):
            self.assertEqual(services[name]['networks'], {'default': {}}, name)
            self.assertEqual(services[name]['ports'], [], name)
        for name in ('synapse', 'mas'):
            for port in services[name]['ports']:
                self.assertTrue(port.startswith('127.0.0.1:'), port)
        self.assertEqual(services['synapse']['networks']['workspace'], {'aliases': ['chat-synapse']})
        self.assertEqual(services['mas']['networks']['workspace'], {'aliases': ['chat-mas']})
        self.assertTrue(all('@sha256:' in service['image'] for service in services.values()))

    def test_the_alert_gateway_is_optional_private_and_reads_only_its_own_files(self):
        gateway = STACK['services']['alerts']
        self.assertEqual(gateway['profiles'], ['alerts'], 'it starts only where an operator asks for it')
        self.assertEqual(gateway['ports'], [], 'no port on the host: only Synapse calls it')
        self.assertEqual(gateway['volumes'], ['alerts-config:/config:ro'])
        check = gateway['healthcheck']['test']
        self.assertEqual(check[:3], ['CMD', 'python', '-c'], 'the image has no curl: its own check always fails')
        self.assertIn('http://localhost:5000/health', check[3])
        self.assertNotIn('curl', ' '.join(check))
        self.assertEqual(gateway['depends_on'], {'configure': {'condition': 'service_completed_successfully'}})
        self.assertEqual(gateway['networks'], {'alerts-inner': {'aliases': ['alerts-sygnal']}, 'outbound': {}},
                         'its own way out to Google; not on Synapse\'s network, so only our filter reaches it')
        self.assertEqual(STACK['networks']['outbound'], {})
        self.assertEqual(STACK['networks']['alerts-inner'], {'internal': True})
        self.assertFalse([name for name, s in STACK['services'].items()
                          if name not in ('alerts', 'alerts-filter') and 'alerts-inner' in s.get('networks', {})])
        self.assertFalse([name for name, s in STACK['services'].items() if name != 'alerts' and 'outbound' in s.get('networks', {})],
                         'nothing else in the stack gets a way out through it')
        subnet = '${CI_CHAT_CONFIGURE_NETWORK_SUBNET:?Set CI_CHAT_CONFIGURE_NETWORK_SUBNET}'
        self.assertEqual(STACK['networks']['default'], {'internal': True, 'ipam': {'config': [{'subnet': subnet}]}})
        self.assertEqual(STACK['services']['configure']['environment']['NETWORK_SUBNET'], subnet,
                         'Synapse is told exactly the network the gateway is in')
        key_mount = [v for v in STACK['services']['configure']['volumes'] if v.endswith(':/alerts-key:ro')]
        self.assertEqual(len(key_mount), 1, 'the key folder is read-only, and only the one-time service sees it')
        self.assertFalse([v for name, s in STACK['services'].items() if name != 'configure'
                          for v in s.get('volumes', []) if 'alerts-key' in v])


    def test_the_filter_stands_between_synapse_and_the_gateway(self):
        filter_service = STACK['services']['alerts-filter']
        self.assertEqual(filter_service['image'], STACK['services']['alerts']['image'], 'no image of its own')
        self.assertEqual(filter_service['profiles'], ['alerts'])
        self.assertEqual(filter_service['networks'], {'default': {'aliases': ['alerts-gateway']}, 'alerts-inner': {}},
                         'Synapse calls it by the gateway\'s old name; it has no way out itself')
        self.assertTrue(filter_service['read_only'])
        self.assertEqual(filter_service['cap_drop'], ['ALL'])
        self.assertEqual(filter_service['security_opt'], ['no-new-privileges:true'])
        self.assertEqual(filter_service['user'], '65534:65534')
        self.assertEqual(filter_service['ports'], [])
        self.assertEqual(filter_service['entrypoint'], ['python', '/alerts_filter.py'])
        self.assertEqual(filter_service['volumes'],
                         ['${RUNTIME_ROOT:?Set RUNTIME_ROOT}/mounts/chat_alerts_filter_0:/alerts_filter.py:ro'])
        mounts = json.loads((ROOT / 'deployment/stacks/mounts.json').read_text(encoding='utf-8'))
        self.assertIn({'stack': 'chat', 'service': 'alerts-filter', 'path': 'chat_alerts_filter_0',
                       'target': '/alerts_filter.py', 'source_kind': 'file'}, mounts)
        self.assertEqual(alerts_filter.UPSTREAM, 'http://alerts-sygnal:5000/_matrix/push/v1/notify')
        self.assertTrue(configure.ALERTS_URL.startswith('http://alerts-gateway:5000/'))

    def test_the_link_server_is_small_private_and_only_reads_what_configure_wrote(self):
        links = STACK['services']['links']
        self.assertRegex(links['image'], r'^nginx@sha256:[0-9a-f]{64}$')
        self.assertTrue(links['read_only'])
        self.assertEqual(links['cap_drop'], ['ALL'])
        self.assertEqual(links['ports'], [])
        self.assertEqual(links['volumes'], ['links:/srv/links:ro',
                                            '${RUNTIME_ROOT:?Set RUNTIME_ROOT}/mounts/chat_links_0:/etc/nginx/conf.d/default.conf:ro'])
        self.assertEqual(links['networks'], {'workspace': {'aliases': ['chat-links']}},
                         'not on the stack\'s own network: it cannot reach the databases (it has no proxy either)')
        self.assertEqual(links['depends_on'], {'configure': {'condition': 'service_completed_successfully'}})
        self.assertEqual(links['security_opt'], ['no-new-privileges:true'])
        self.assertNotIn('environment', links)
        self.assertIn('links:/links', STACK['services']['configure']['volumes'])
        self.assertFalse([name for name, s in STACK['services'].items() if name not in ('configure', 'links')
                          and any(v.startswith('links:') for v in s.get('volumes', []))])
        mounts = json.loads((ROOT / 'deployment/stacks/mounts.json').read_text(encoding='utf-8'))
        self.assertIn({'stack': 'chat', 'service': 'links', 'path': 'chat_links_0',
                       'target': '/etc/nginx/conf.d/default.conf', 'source_kind': 'file'}, mounts)
        sys.path.insert(0, str(ROOT / 'tools'))
        try:
            import runtime_mounts
        finally:
            sys.path.pop(0)
        self.assertEqual(runtime_mounts.source_of({'stack': 'chat', 'path': 'chat_links_0',
                                                   'target': '/etc/nginx/conf.d/default.conf'}),
                         'integrations/chat/links-nginx.conf', 'its own file, not the website\'s')

    def test_the_link_server_serves_exactly_its_files(self):
        conf = (ROOT / 'integrations/chat/links-nginx.conf').read_text(encoding='utf-8')
        for expected in (r'location ~ ^/\.well-known/matrix/(client|server)$', 'try_files /matrix-$1.json =404;',
                         'root /srv/links;', 'listen 8080 default_server;', 'autoindex off;'):
            self.assertIn(expected, conf)
        self.assertIn('location / {\n        return 404;', conf, 'nothing else')
        locations = re.findall(r'^\s*location\b[^{]*', conf, re.M)
        self.assertEqual(len(locations), 2, 'the discovery files and the refusal only (C2: no /phone/chat, no assetlinks)')
        self.assertNotIn('proxy_pass', conf)


class Rendering(unittest.TestCase):
    HOSTS = {name: ('test.example.net' if name == 'erp' else 'test-' + name + '.example.net')
             for name in ('erp', 'sso', 'drive', 'office', 'mail', 'dms', 'respond')}

    def test_the_chat_screen_is_pinned_private_and_only_reads_its_configuration(self):
        web = STACK['services']['web']
        self.assertRegex(web['image'], r'^ghcr\.io/element-hq/element-web@sha256:[0-9a-f]{64}$')
        self.assertEqual(web['ports'], [], 'no port on the host: only the proxy reaches it')
        self.assertEqual(web['volumes'], ['${RUNTIME_ROOT:?Set RUNTIME_ROOT}/mounts/chat_web_0:/app/config.json:ro',
                                          '${RUNTIME_ROOT:?Set RUNTIME_ROOT}/mounts/chat_web_1:/modules/cloud-desk:ro'],
                         'its settings, and our module (CHAT-8), which the image loads from /modules')
        self.assertEqual(web['networks'], {'workspace': {'aliases': ['chat-web']}},
                         'static pages: not on the stack\'s own network, so it cannot reach the databases')
        self.assertEqual(web['environment'], {'ELEMENT_WEB_PORT': '8080'}, 'no secret and no setting but its port')
        mounts = json.loads((ROOT / 'deployment/stacks/mounts.json').read_text(encoding='utf-8'))
        self.assertIn({'stack': 'chat', 'service': 'web', 'path': 'chat_web_0', 'target': '/app/config.json',
                       'source_kind': 'file'}, mounts)
        sys.path.insert(0, str(ROOT / 'tools'))
        try:
            import runtime_mounts
        finally:
            sys.path.pop(0)
        self.assertEqual(runtime_mounts.copy_files['/app/config.json'], 'integrations/chat/element-config.json')
        self.assertIn({'stack': 'chat', 'service': 'web', 'path': 'chat_web_1', 'target': '/modules/cloud-desk',
                       'source_kind': 'directory'}, mounts)
        self.assertEqual(runtime_mounts.copy_dirs['/modules/cloud-desk'], 'integrations/chat/web-module')

    def test_the_chat_screen_talks_only_to_our_own_chat_server(self):
        text = (ROOT / 'integrations/chat/element-config.json').read_text(encoding='utf-8')
        config = json.loads(text)
        self.assertEqual(config['default_server_config'], {'m.homeserver': {'base_url': 'https://chat.example.com'}},
                         'our server only, and no identity server')
        self.assertTrue(config['disable_custom_urls'], 'nobody picks another server')
        self.assertTrue(config['disable_guests'] and config['disable_3pid_login'])
        self.assertEqual(config['sso_redirect_options'], {'immediate': True}, 'straight to the sign-in service')
        self.assertEqual(config['oidc_metadata'], {'client_uri': 'https://chat-web.example.com/'})
        self.assertFalse(config['default_federate'])
        self.assertEqual((config['integrations_ui_url'], config['integrations_rest_url'],
                          config['integrations_widgets_urls']), ('', '', []), 'no outside integration manager')
        # P140: calls go through Element Call only (also one-to-one), and only where the server names a call
        # server; Element shows its call buttons only with widgets on.
        self.assertEqual(config['element_call'], {'disable': False, 'use_exclusively': True})
        for feature in ('voip', 'widgets'):
            self.assertIs(config['setting_defaults']['UIFeature.' + feature], True, feature)
        for feature in ('feedback', 'identityServer', 'thirdPartyId', 'registration',
                        'passwordReset', 'deactivate', 'shareSocial', 'locationSharing', 'urlPreviews'):
            self.assertIs(config['setting_defaults']['UIFeature.' + feature], False, feature)
        for outside in ('matrix.org', 'element.io', 'vector.im', 'jitsi', 'posthog', 'maptiler', 'bug_report'):
            self.assertNotIn(outside, text, 'nothing is sent to ' + outside)
        addresses = set(re.findall(r'https://[^"/]+', text))
        self.assertEqual(addresses, {'https://chat.example.com', 'https://chat-web.example.com',
                                     'https://chat-auth.example.com'})
        self.assertEqual(config['custom_translations_url'],
                         'https://chat-web.example.com/modules/cloud-desk/translations.json')

    def test_the_chat_screen_has_its_own_name_and_may_not_be_framed(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest('needs PyYAML, as the ingress renderer does')
        chat = {**self.HOSTS, 'chat': 'test-chat.example.net', 'chat-auth': 'test-chat-auth.example.net'}
        self.assertFalse([name for name in self.routes(chat)['routers'] if 'chat-web' in name])
        http = self.routes({**chat, 'chat-web': 'test-chat-web.example.net'})
        router = http['routers']['isolated-chat-web']
        self.assertEqual(router['rule'], 'Host(`test-chat-web.example.net`)')
        self.assertNotEqual(router['rule'], http['routers']['isolated-chat']['rule'].split(' && ')[0],
                            'never the chat server\'s own name: uploaded files are served from that one')
        self.assertEqual(http['services']['isolated-chat-web']['loadBalancer']['servers'][0]['url'], 'http://chat-web:8080')
        headers = http['middlewares'][router['middlewares'][0]]['headers']['customResponseHeaders']
        # P111: inside the Desk and inside no other page
        self.assertEqual(headers['X-Frame-Options'], '')
        self.assertEqual(headers['Content-Security-Policy'], "frame-ancestors 'self' https://" + self.HOSTS['erp'])
        sign_in = http['middlewares'][http['routers']['isolated-chat-auth']['middlewares'][0]]['headers']['customResponseHeaders']
        self.assertEqual(sign_in['Content-Security-Policy'], "frame-ancestors 'self' https://" + self.HOSTS['erp'])
        self.assertTrue(http['routers']['isolated-desk-only-chat-web']['rule'].endswith(' && (PathPrefix(`/`)))'), 'P198: /index.html is the same screen')
        self.assertEqual(http['middlewares']['isolated-desk-only-chat-web']['redirectRegex']['replacement'],
                         'https://' + self.HOSTS['erp'] + '/place_holder#chat:${1}')
        self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
        self.assertFalse([name for name in self.routes({**self.HOSTS, 'chat-web': 'test-chat-web.example.net'})['routers']
                          if 'chat' in name], 'no screen without a chat server')

    def test_the_menu_entry_is_an_application_of_the_desk_only_where_the_site_names_the_address(self):
        page = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
        source = (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text(encoding='utf-8')
        self.assertIn("chat = chat_address(frappe.conf.get('cloud_chat_web_url'))", source)
        self.assertIn("re.fullmatch(r'https://([A-Za-z0-9.-]+)/?', value.strip())", source, 'an https address only')
        self.assertNotIn("'external': True", source, 'P111: the chat screen is inside the Desk')
        self.assertIn('{% if app.external %}data-external target="_blank" rel="noopener noreferrer"{% else %}'
                      'data-app-id="{{ app.id | e }}"{% endif %}', page)
        self.assertIn(".filter(a=>!a.external)", page, 'an entry marked external would still open in its own tab')
        logo = (ROOT / 'erpnext_drive_integrations/public/app-logos/external-chat.svg').read_text(encoding='utf-8')
        self.assertTrue(logo.startswith('<svg ') and 'script' not in logo and 'href' not in logo)

    def test_the_chat_address_is_taken_with_or_without_the_slash(self):
        # Owner, 15 December 2026: a missing slash at the end must not hide the Chat application.
        frappe = types.ModuleType('frappe')
        boot, utils, oauth = (types.ModuleType(n) for n in ('frappe.boot', 'frappe.utils', 'frappe.utils.oauth'))
        boot.get_app_data = lambda: []
        oauth.get_oauth2_authorize_url = lambda *a: ''
        spec = importlib.util.spec_from_file_location('place_holder_chat', ROOT / 'erpnext_drive_integrations/www/place_holder.py')
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {'frappe': frappe, 'frappe.boot': boot, 'frappe.utils': utils,
                                           'frappe.utils.oauth': oauth}):
            spec.loader.exec_module(module)
        for given, expected in (('https://chat-web.example.net/', 'https://chat-web.example.net/'),
                                ('https://chat-web.example.net', 'https://chat-web.example.net/'),
                                (' https://Chat-Web.example.net ', 'https://chat-web.example.net/'),
                                ('http://chat-web.example.net/', None), ('https://chat-web.example.net/x', None),
                                ('https://chat-web.example.net:8443/', None), ('javascript:alert(1)', None),
                                ('', None), (None, None), (['https://chat-web.example.net/'], None)):
            self.assertEqual(module.chat_address(given), expected, given)

    def test_the_relay_carries_the_chat_screen_s_name_only_when_the_profile_has_it(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest('needs PyYAML, as the relay renderer does')
        sys.path.insert(0, str(ROOT / 'tools'))
        try:
            from prepare_test_relay import prepare as relay
        finally:
            sys.path.pop(0)
        hosts = dict(self.HOSTS, **{'chat': 'test-chat.example.net', 'chat-auth': 'test-chat-auth.example.net'})
        base = {'tier': 'test', 'instance': 'trial', 'relay_target': '100.64.0.20', 'hosts': hosts}
        self.assertFalse([name for name in relay(base)['http']['routers'] if 'chat-web' in name])
        routers = relay(dict(base, hosts=dict(hosts, **{'chat-web': 'test-chat-web.example.net'})))['http']['routers']
        self.assertEqual(routers['cloud-test-relay-test-chat-web']['rule'], 'Host(`test-chat-web.example.net`)')

    def routes(self, hosts):
        sys.path.insert(0, str(ROOT / 'tools'))
        try:
            from prepare_ingress import prepare as ingress
        finally:
            sys.path.pop(0)
        return ingress(ROOT, {'hosts': hosts, 'ingress_prefix': 'isolated'})['http']

    def test_routes_only_where_the_profile_names_the_chat_hosts(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest('needs PyYAML, as the ingress renderer does')
        self.assertFalse([name for name in self.routes(self.HOSTS)['routers'] if 'chat' in name])
        http = self.routes({**self.HOSTS, 'chat': 'test-chat.example.net', 'chat-auth': 'test-chat-auth.example.net'})
        routers = http['routers']
        self.assertEqual(routers['isolated-chat']['service'], 'isolated-chat')
        self.assertEqual(routers['isolated-chat-auth']['service'], 'isolated-chat-auth')
        delegated = routers['isolated-chat-delegated']
        self.assertEqual(delegated['service'], 'isolated-chat-auth')
        self.assertGreater(delegated['priority'], routers['isolated-chat']['priority'])
        pattern = re.search(r'PathRegexp\(`([^`]+)`\)', delegated['rule']).group(1)
        for path in ('/_matrix/client/v3/login', '/_matrix/client/v3/logout', '/_matrix/client/v3/refresh'):
            self.assertTrue(re.search(pattern, path), path)
        for path in ('/_matrix/client/v3/sync', '/_matrix/client/v3/login/sso/redirect', '/_synapse/admin/v1/users'):
            self.assertFalse(re.search(pattern, path), path)
        self.assertNotIn('/_synapse/admin', routers['isolated-chat']['rule'], 'the admin interface is not routed')
        self.assertIn('PathPrefix(`/.well-known/matrix/`)', routers['isolated-chat']['rule'],
                      'the discovery files (no encryption; other servers when switched on) come from Synapse')
        self.assertEqual(http['services']['isolated-chat']['loadBalancer']['servers'][0]['url'], 'http://chat-synapse:8008')
        self.assertEqual(http['services']['isolated-chat-auth']['loadBalancer']['servers'][0]['url'], 'http://chat-mas:8080')
        closed = routers['isolated-chat-auth-registration']
        self.assertEqual(closed['rule'], 'Host(`test-chat-auth.example.net`) && PathPrefix(`/oauth2/registration`)')
        self.assertGreater(closed['priority'], routers['isolated-chat-auth']['priority'])
        self.assertEqual(http['middlewares'][closed['middlewares'][0]], {'ipAllowList': {'sourceRange': ['127.0.0.1/32']}},
                         'no other chat app may register itself (P18)')
        pkce = routers['isolated-chat-auth-pkce']
        sys.path.insert(0, str(ROOT / 'tools'))
        try:
            import prepare_ingress
        finally:
            sys.path.pop(0)
        self.assertEqual(pkce['rule'], 'Host(`test-chat-auth.example.net`) && (' + prepare_ingress.PKCE_REFUSED + ')',
                         'MAS accepts a sign-in without PKCE or with plain: the proxy refuses it (CHAT-17)')
        self.assertGreater(pkce['priority'], routers['isolated-chat-auth']['priority'])
        self.assertGreater(pkce['priority'], closed['priority'])
        self.assertEqual(pkce['middlewares'], closed['middlewares'])
        for part in ('!Method(`GET`)', '!QueryRegexp(`code_challenge_method`, `^S256$`)',
                     '!QueryRegexp(`code_challenge`, `^[A-Za-z0-9_-]{43,128}$`)', '(?i)^/+(authorize|%61uthorize)'):
            self.assertIn(part, pkce['rule'])

    def test_the_pkce_rule_s_patterns_refuse_every_bad_value(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        try:
            import prepare_ingress
        finally:
            sys.path.pop(0)
        not_s256 = re.compile(prepare_ingress.PKCE_NOT_S256)
        self.assertIsNone(not_s256.match('S256'))
        for bad in ('', 'plain', 's256', 'S25', 'S2566', 'S256 ', ' S256', 'X256', 'S356', 'S266', 'S257', 'S256\n'):
            self.assertTrue(not_s256.match(bad), repr(bad))
        bad_challenge = re.compile(prepare_ingress.PKCE_BAD_CHALLENGE)
        for good in ('a' * 43, 'A-z_9' * 25 + 'abc'):
            self.assertIsNone(bad_challenge.match(good), good)
        for bad in ('', 'a' * 42, 'a' * 129, 'a' * 42 + '+', 'a' * 43 + '=', 'a' * 43 + '\n'):
            self.assertTrue(bad_challenge.match(bad), repr(bad))

    def test_every_route_file_with_the_chat_sign_in_carries_its_guards(self):
        # Review of 3233775 (N2): no route file with the chat sign-in lacks its guards. Production's chat route file is
        # deployment/production/chat.traefik.yaml (P73, 8 December 2026), kept equal to these routes by
        # tests/test_rebuild_templates.py; it carries both guards too.
        try:
            import yaml
        except ImportError:
            self.skipTest('needs PyYAML, as the ingress renderer does')
        sys.path.insert(0, str(ROOT / 'tools'))
        try:
            import prepare_ingress
        finally:
            sys.path.pop(0)
        chat = {**self.HOSTS, 'chat': 'chat.example.net', 'chat-auth': 'chat-auth.example.net'}
        full = prepare_ingress.prepare(ROOT, {'hosts': chat, 'ingress_prefix': 'workspace', 'tier': 'production'})
        self.assertIn('workspace-chat-auth-pkce', full['http']['routers'])
        self.assertIn('workspace-chat-auth-registration', full['http']['routers'])
        broken = json.loads(json.dumps(full))
        del broken['http']['routers']['workspace-chat-auth-pkce']
        with self.assertRaises(ValueError):
            prepare_ingress.check_chat_guards(broken, 'workspace')
        source = (ROOT / 'tools/prepare_ingress.py').read_text(encoding='utf-8')
        self.assertIn('return check_chat_guards(result,prefix)', source, 'every file the renderer writes is checked')
        production = yaml.safe_load((ROOT / 'deployment/production/chat.traefik.yaml').read_text(encoding='utf-8'))
        for name in prepare_ingress.CHAT_GUARDS:
            self.assertIn(name, production['http']['routers'], "production's chat route file")

    def test_only_the_server_name_s_discovery_goes_to_the_link_server(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest('needs PyYAML, as the ingress renderer does')
        chat = {**self.HOSTS, 'chat': 'test-chat.example.net', 'chat-auth': 'test-chat-auth.example.net'}
        http = self.routes(chat)
        # C2 (6 December 2026): the app's sign-in returns to the ERP host; nothing of the link server is on the chat
        # address.
        self.assertNotIn('isolated-chat-app-link', http['routers'])
        self.assertFalse([r for r in http['routers'].values() if 'phone/chat' in r['rule']
                          or ('assetlinks' in r['rule'] and 'test-chat.example.net' in r['rule'])])
        self.assertTrue([r for r in http['routers'].values() if 'assetlinks' in r['rule'] and r['service'] == 'isolated-erp'],
                        "the proof is the business system's (P134)")
        self.assertNotIn('isolated-chat-server-name', http['routers'], 'the server name is the chat address here')
        self.assertNotIn('isolated-chat-links', http['services'], 'the link server is routed only with its route')
        sys.path.insert(0, str(ROOT / 'tools'))
        try:
            from prepare_ingress import prepare as ingress
        finally:
            sys.path.pop(0)
        settings = {'CI_CHAT_CONFIGURE_CHAT_SERVER_NAME': 'example.net'}
        off = ingress(ROOT, {'hosts': chat, 'ingress_prefix': 'isolated', 'settings': settings})['http']['routers']
        self.assertNotIn('isolated-chat-server-name', off, 'that address is another application\'s: only on request')
        named = ingress(ROOT, {'hosts': chat, 'ingress_prefix': 'isolated', 'settings': settings,
                               'chat_server_name_route': True})['http']['routers']
        self.assertEqual(named['isolated-chat-server-name']['rule'],
                         'Host(`example.net`) && (Path(`/.well-known/matrix/client`) || Path(`/.well-known/matrix/server`))')
        self.assertEqual(named['isolated-chat-server-name']['service'], 'isolated-chat-links')
        named_services = ingress(ROOT, {'hosts': chat, 'ingress_prefix': 'isolated', 'settings': settings,
                                        'chat_server_name_route': True})['http']['services']
        self.assertEqual(named_services['isolated-chat-links']['loadBalancer']['servers'][0]['url'],
                         'http://chat-links:8080')
        self.assertGreater(named['isolated-chat-server-name']['priority'], 50000 + 5000,
                           'above the company front page on the same address')
        for bad in ('example.net`) || Host(`evil.example', 'Example.net', 'example.net/x'):
            with self.assertRaises(ValueError, msg=bad):
                ingress(ROOT, {'hosts': chat, 'ingress_prefix': 'isolated', 'chat_server_name_route': True,
                               'settings': {'CI_CHAT_CONFIGURE_CHAT_SERVER_NAME': bad}})
        with self.assertRaises(ValueError):
            ingress(ROOT, {'hosts': chat, 'ingress_prefix': 'isolated',
                           'settings': {'CI_CHAT_CONFIGURE_CHAT_PUBLIC_URL': 'https://other.example.net/'}})
        same = ingress(ROOT, {'hosts': chat, 'ingress_prefix': 'isolated',
                              'settings': {'CI_CHAT_CONFIGURE_CHAT_PUBLIC_URL': 'https://test-chat.example.net'}})
        self.assertIn('isolated-chat', same['http']['routers'])

    def test_the_relay_and_the_host_block_carry_the_chat_names_only_when_the_profile_has_them(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest('needs PyYAML, as the relay renderer does')
        sys.path.insert(0, str(ROOT / 'tools'))
        try:
            from prepare_test_relay import prepare as relay
            try:
                from test_host_aliases import render as aliases
            except ImportError:  # the host tool needs Linux (fcntl)
                aliases = None
        finally:
            sys.path.pop(0)
        base = {'tier': 'test', 'instance': 'trial', 'relay_target': '100.64.0.20', 'hosts': dict(self.HOSTS)}
        without = relay(base)['http']['routers']
        self.assertFalse([name for name in without if 'chat' in name])
        chat = dict(self.HOSTS, **{'chat': 'test-chat.example.net', 'chat-auth': 'test-chat-auth.example.net'})
        routers = relay(dict(base, hosts=chat))['http']['routers']
        self.assertEqual(routers['cloud-test-relay-test-chat']['rule'], 'Host(`test-chat.example.net`)')
        self.assertEqual(routers['cloud-test-relay-test-chat-auth']['rule'], 'Host(`test-chat-auth.example.net`)')
        self.assertIn('Host(`test-chat-auth.example.net`)', routers['cloud-test-relay-http']['rule'],
                      'port 80 too, for the certificate challenge of the test host')
        with self.assertRaises(ValueError):
            relay(dict(base, hosts=dict(chat, chat='chat.example.net')))
        if aliases:
            self.assertIn('test-chat.example.net test-chat-auth.example.net', aliases('', dict(base, hosts=chat)))
            self.assertNotIn('chat', aliases('', base))


class Calls(unittest.TestCase):
    """P140 (owner, 1 December 2026): voice and video calls with screen sharing through our own call server."""

    def test_calls_are_off_unless_the_administrator_turns_them_on(self):
        self.assertEqual(INPUTS['CI_CHAT_CONFIGURE_CALLS'], {'kind': 'setting', 'default': 'off'})
        off = configure.homeserver(configure.settings(ENV))
        for key in ('matrix_rtc', 'experimental_features', 'max_event_delay_duration', 'serve_server_wellknown'):
            self.assertNotIn(key, off, key)
        self.assertNotIn('org.matrix.msc4143.rtc_foci', off['extra_well_known_client_content'])
        with self.assertRaises(ValueError) as refused:
            configure.settings({**ENV, 'CALLS': 'maybe'})
        self.assertIn('CALLS', str(refused.exception))

    def test_apps_find_the_call_server_and_its_token_service_through_synapse(self):
        on = configure.homeserver(configure.settings(CALLS))
        transport = {'type': 'livekit', 'url': 'wss://chat-call.example.net/livekit/sfu',
                     'livekit_service_url': 'https://chat-call.example.net/livekit/jwt'}
        self.assertEqual(on['matrix_rtc'], {'transports': [transport]},
                         'only the kind the Element Call inside our apps can use (no m.livekit)')
        self.assertEqual(on['extra_well_known_client_content']['org.matrix.msc4143.rtc_foci'],
                         [{'type': 'livekit', 'livekit_service_url': 'https://chat-call.example.net/livekit/jwt'}])
        self.assertEqual(on['extra_well_known_client_content']['io.element.e2ee'],
                         {'default': False, 'force_disable': True}, 'still no encryption')
        self.assertEqual(on['experimental_features'],
                         {'msc4143_enabled': True, 'msc4502_enabled': True, 'msc4512_enabled': True})
        self.assertEqual(on['max_event_delay_duration'], '24h', 'a vanished app leaves the call by itself')
        self.assertIn('rc_delayed_event_mgmt', on)

    def test_the_token_service_checks_people_here_without_other_servers(self):
        on = configure.homeserver(configure.settings(CALLS))
        names = [name for listener in on['listeners'] for r in listener['resources'] for name in r['names']]
        self.assertEqual(names, ['client', 'openid'], 'only the OpenID check, not the federation interface')
        self.assertIs(on['serve_server_wellknown'], True, 'the token service finds this server on port 443')
        self.assertEqual(on['federation_domain_whitelist'], [], 'still no other server')
        both = configure.homeserver(configure.settings({**CALLS, 'FEDERATION': 'on'}))
        names = [name for listener in both['listeners'] for r in listener['resources'] for name in r['names']]
        self.assertEqual(names, ['client', 'federation'], 'the federation interface already answers OpenID')

    def test_calls_run_only_over_the_private_network(self):
        """Owner, 25 December 2026: "Only over the private network; the internet relay is switched off". What LiveKit makes of
        this file is tried with the real server and a real browser (`integrations/chat/call-test/`)."""
        values = configure.settings(CALLS)
        server = configure.call_server(values)
        self.assertEqual(server['rtc'], {
            'udp_port': 7882, 'tcp_port': 0, 'use_external_ip': False, 'stun_servers': ['127.0.0.1:9'],
            'use_ice_lite': True, 'ips': {'includes': ['100.64.0.0/10']}, 'interfaces': {'includes': ['tailscale0']}},
            'no media over TCP: LiveKit listens for it on every address of the host')
        self.assertEqual(server['turn'], {'enabled': False}, 'no relay')
        self.assertEqual(server['room'], {'auto_create': False}, 'only the token service makes call rooms')
        self.assertEqual(server['keys'], {values['CALL_KEY']: values['CALL_SECRET']})
        self.assertEqual(server['webhook'], {'api_key': values['CALL_KEY'],
                                             'urls': ['https://chat-call.example.net/livekit/jwt/sfu_webhook']})
        for bad in ({'CALL_SECRET': 'short'}, {'CALL_URL': 'http://chat-call.example.net/'},
                    {'CALL_URL': 'https://chat-call.example.net/x/'}):
            with self.assertRaises(ValueError) as refused:
                configure.settings({**CALLS, **bad})
            self.assertNotIn('placeholder', str(refused.exception), 'values are never printed')

    def test_a_public_address_only_for_calls_with_people_on_other_servers(self):
        """The setting "Calls with people on other Matrix servers": No needs nothing."""
        for name in ('CI_CHAT_CONFIGURE_CALL_PUBLIC_ADDRESS', 'CI_CHAT_CALL_AUTH_REMOTE_CAN_PUBLISH'):
            self.assertEqual(INPUTS[name], {'kind': 'setting', 'default': ''})
        self.assertEqual(STACK['services']['configure']['environment']['CALL_PUBLIC_ADDRESS'],
                         '${CI_CHAT_CONFIGURE_CALL_PUBLIC_ADDRESS}', 'may be empty')
        yes = {**CALLS, 'FEDERATION': 'on', 'CALL_PUBLIC_ADDRESS': '9.9.9.9'}
        rtc = configure.call_server(configure.settings(yes))['rtc']
        self.assertEqual(rtc['ips'], {'includes': ['100.64.0.0/10', '9.9.9.9/32']}, 'one address more, nothing else')
        self.assertEqual((rtc['tcp_port'], rtc['stun_servers']), (0, ['127.0.0.1:9']))
        self.assertEqual(configure.call_server(configure.settings(yes))['turn'], {'enabled': False}, 'no relay either way')
        only_chat = configure.call_server(configure.settings({**CALLS, 'FEDERATION': 'on'}))
        self.assertEqual(only_chat, configure.call_server(configure.settings(CALLS)),
                         'chat with other servers alone does not open the call server')
        for other in ({'FEDERATION': 'off'}, {'CALLS': 'off'}):
            with self.assertRaises(ValueError):
                configure.settings({**yes, **other})
        for bad in ('0.0.0.0', '127.0.0.1', '10.0.0.4', '192.168.1.20', '172.17.0.1', '100.64.0.7', '169.254.169.254',
                    '224.0.0.1', '9.9.9.9/32', '9.9.9.0/24', '9.9.9.9,8.8.8.8', '2620:fe::fe', 'call.example.net'):
            with self.assertRaises(ValueError) as refused:
                configure.settings({**yes, 'CALL_PUBLIC_ADDRESS': bad})
            self.assertNotIn(bad, str(refused.exception), 'values are never printed')

    def runtime(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        self.addCleanup(sys.path.remove, str(ROOT / 'tools'))
        spec = importlib.util.spec_from_file_location('prepare_runtime_private_calls', ROOT / 'tools/prepare_runtime.py')
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        return tool

    def test_the_renderer_refuses_what_is_left_of_the_relay(self):
        tool = self.runtime()
        tool.refuse_call_relay({'hosts': {'chat-call': 'x'}, 'settings': {'CI_CHAT_CONFIGURE_CALLS': 'on'}})
        for left in ({'settings': {'CI_CHAT_CONFIGURE_CALL_TURN_HOST': 'x'}}, {'hosts': {'chat-turn': 'x'}},
                     {'settings': {'CI_CHAT_CONFIGURE_CALL_RELAY_ADDRESSES': ''}},
                     {'settings': {'CI_CHAT_CONFIGURE_CALL_INTERFACES': 'eth0'}}):
            with self.assertRaisesRegex(ValueError, 'no longer have a relay'):
                tool.refuse_call_relay(left)
        for name in tool.RETIRED_CALL_SETTINGS:
            self.assertNotIn(name, INPUTS)
        self.assertNotRegex(json.dumps(STACK), 'TURN|5349|7881')

    def test_the_token_service_has_the_very_address_the_chat_server_names(self):
        """Any difference, a slash at the end included, and no call starts (Element Web 1.12.38, 31 December 2026)."""
        tool = self.runtime()
        name = 'CI_CHAT_CALL_AUTH_LIVEKIT_URL'
        self.assertEqual(STACK['services']['call-auth']['environment']['LIVEKIT_URL'], '${%s:?Set %s}' % (name, name))
        for url in ('https://chat-call.example.net/', 'https://chat-call.example.net'):
            values = {'CI_CHAT_CONFIGURE_CALL_URL': url, 'CI_CHAT_CONFIGURE_CALLS': 'on', name: 'wss://elsewhere.example.net/livekit/sfu/'}
            tool.check_call_public(ROOT, values)
            named = configure.homeserver(configure.settings({**CALLS, 'CALL_URL': url}))['matrix_rtc']['transports'][0]['url']
            self.assertEqual(values[name], named, 'derived, whatever the profile says')

    def test_people_of_other_servers_may_speak_only_with_a_public_address(self):
        tool = self.runtime()
        name = 'CI_CHAT_CALL_AUTH_REMOTE_CAN_PUBLISH'
        self.assertEqual(STACK['services']['call-auth']['environment']['LIVEKIT_REMOTE_CAN_PUBLISH_HOMESERVERS'], '${%s}' % name)
        no = {name: '*', 'CI_CHAT_CONFIGURE_FEDERATION': 'on', 'CI_CHAT_CONFIGURE_CALLS': 'on'}
        tool.check_call_public(ROOT, no)
        self.assertEqual(no[name], '', 'a profile cannot set it by itself')
        yes = {**no, 'CI_CHAT_CONFIGURE_CALL_PUBLIC_ADDRESS': '9.9.9.9'}
        tool.check_call_public(ROOT, yes)
        self.assertEqual(yes[name], '*')
        with self.assertRaises(ValueError):
            tool.check_call_public(ROOT, {**yes, 'CI_CHAT_CONFIGURE_FEDERATION': 'off'})
        source = (ROOT / 'tools/prepare_runtime.py').read_text(encoding='utf-8')
        self.assertIn('    check_call_public(source,values)\n', source)
        self.assertIn('    refuse_call_relay(profile)\n', source)

    def test_the_administrator_s_setting_is_no_and_says_what_yes_does(self):
        from erpnext_drive_integrations.custom_hr import app_settings
        setting = app_settings.BY_KEY['chat_calls_outside']
        self.assertEqual((setting.label, setting.why, setting.default, setting.kind, setting.phone, setting.owner_only),
                         ('Calls with people on other Matrix servers', 'Yes opens the call server to the internet.', 'no',
                          'yes_no', False, False))

    def test_the_token_service_reaches_the_call_host_through_the_host(self):
        # P140, 2 December 2026: on the test host the call host's name meant 127.0.0.1 inside the token service's
        # container, so creating a call room failed and no call could start.
        import importlib.util, sys
        sys.path.insert(0, str(ROOT / 'tools'))
        spec = importlib.util.spec_from_file_location('prepare_runtime_calls', ROOT / 'tools/prepare_runtime.py')
        tool = importlib.util.module_from_spec(spec); spec.loader.exec_module(tool)
        self.assertEqual(tool.call_auth_hosts({'chat-call': 'chat-call.example.net'}), ['chat-call.example.net:host-gateway'])
        self.assertEqual(tool.call_auth_hosts({}), [], 'no call host, no entry')
        with self.assertRaises(ValueError):
            tool.call_auth_hosts({'chat-call': 'bad host;rm'})
        source = (ROOT / 'tools/prepare_runtime.py').read_text(encoding='utf-8')
        self.assertIn("if project=='chat' and name=='call-auth':", source, 'the rendered call-auth service gets it')

    def test_no_outside_stun_server_is_named_to_apps_or_asked_by_the_call_server(self):
        """LiveKit 1.14.0 falls back to Google's and Twilio's public STUN servers, for apps (`iceServersForParticipant`)
        and for itself (`NewWebRTCConfig`), whenever `stun_servers` is empty."""
        server = configure.call_server(configure.settings(CALLS))
        self.assertEqual(server['rtc']['stun_servers'], ['127.0.0.1:9'],
                         'each device itself: an empty list brings the public servers back')
        self.assertIs(server['rtc']['use_external_ip'], False, 'asks a STUN server at the start')
        self.assertNotIn('turn_servers', server['rtc'])

    def test_the_call_server_waits_for_its_addresses_and_its_health_check_fails_when_it_is_open(self):
        values = configure.settings(CALLS)
        script = configure.call_start(values)
        self.assertIn('ip -4 addr show dev tailscale0', script)
        self.assertIn('CALLS CLOSED', script)
        self.assertEqual(script.splitlines()[-1], 'exec /livekit-server --config /config/livekit.yaml')
        self.assertEqual(STACK['services']['call']['entrypoint'], ['/bin/sh', '/config/start.sh'])
        self.assertNotIn('command', STACK['services']['call'])
        self.assertIn('&& /bin/sh /config/check.sh || exit 1', STACK['services']['call']['healthcheck']['test'][1])
        check = configure.call_check(values)
        self.assertIn('"172.17.0.1:7880"', check)
        yes = configure.settings({**CALLS, 'FEDERATION': 'on', 'CALL_PUBLIC_ADDRESS': '9.9.9.9'})
        self.assertNotIn('9.9.9.9', check + script)
        self.assertIn('"9.9.9.9:7882"', configure.call_check(yes))
        self.assertIn("'inet 9.9.9.9/'", configure.call_start(yes))
        self.assertNotIn('\r', script + check)
        # The range in the two scripts is the private network's own, no more: 100.0 to 100.63 are public addresses.
        for address, inside in (('100.64.0.1', True), ('100.127.255.254', True), ('100.99.1.2', True), ('100.63.0.1', False),
                                ('100.128.0.1', False), ('100.6.4.1', False), ('10.64.0.1', False)):
            self.assertEqual(bool(re.match(configure.CALL_NETWORK_REGEX, address)), inside, address)

    def test_the_server_s_own_check(self):
        """`check_calls.py`, run by the operator on the chat server; its look at real sockets runs in the call test."""
        import ipaddress
        spec = importlib.util.spec_from_file_location('check_calls', ROOT / 'integrations/chat/check_calls.py')
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        ours = ' users:(("livekit-server",pid=7,fd=9))'
        closed = ('tcp   LISTEN 0 4096   172.17.0.1:7880   0.0.0.0:*' + ours + '\n'
                  'udp   UNCONN 0 0      100.64.0.7:7882   0.0.0.0:*' + ours + '\n'
                  'tcp   LISTEN 0 128    [::]:22           [::]:*    users:(("sshd",pid=1,fd=3))\n'
                  'udp   UNCONN 0 0      127.0.0.53%lo:53  0.0.0.0:* users:(("systemd-resolve",pid=2,fd=3))\n')
        look = lambda text, public=None: tool.listeners(tool.sockets(text), public)  # noqa: E731
        self.assertEqual(look(closed), [])
        public = ipaddress.IPv4Address('9.9.9.9')
        opened = closed + 'udp UNCONN 0 0 9.9.9.9:7882 0.0.0.0:*' + ours + '\n'
        self.assertEqual(look(opened, public), [])
        self.assertTrue(look(closed, public), 'Yes, but the public address is not served')
        for more in ('udp UNCONN 0 0 9.9.9.9:7882 0.0.0.0:*' + ours, 'tcp LISTEN 0 9 *:7881 *:*' + ours,
                     'tcp LISTEN 0 9 0.0.0.0:7880 0.0.0.0:*' + ours, 'tcp LISTEN 0 9 100.64.0.7:7880 0.0.0.0:*' + ours,
                     'tcp LISTEN 0 9 [::]:5349 [::]:*', 'udp UNCONN 0 0 192.168.1.20:7882 0.0.0.0:*' + ours,
                     'udp UNCONN 0 0 [fd7a:115c:a1e0::7]:7882 [::]:*' + ours, 'udp UNCONN 0 0 0.0.0.0:3478 0.0.0.0:*' + ours,
                     'udp UNCONN 0 0 0.0.0.0:7882 0.0.0.0:*'):
            self.assertTrue(look(closed + more + '\n'), more)
        self.assertTrue(look(''), 'nothing listens: calls do not work')
        self.assertEqual(tool.node({'Self': {'Online': True, 'Tags': ['tag:server', 'tag:erp']}}), [])
        for bad in ({}, {'Self': {'Online': True, 'Tags': ['tag:server']}}, {'Self': {'Online': True}},
                    {'Self': {'Online': False, 'Tags': ['tag:erp']}}):
            self.assertTrue(tool.node(bad), 'the policy lets clients reach UDP 7882 on tag:erp only')
        self.assertEqual((tool.federation([404, 404]), tool.federation([200, 200], public)), ([], []))
        for answers, address in (([200, 404], None), ([404, 200], None), ([502, 502], None), ([404, 404], public)):
            self.assertTrue(tool.federation(answers, address))
        good = {'picture': '', 'scanner': 'clean', 'program': 'program'}
        self.assertEqual(tool.files([good, good]), [])
        self.assertTrue(tool.files([]), 'no chat server was asked')
        for bad in ({'picture': 'error:the program that looks at files is missing'}, {'scanner': 'error:no answer'}, {'program': ''}):
            self.assertEqual(len(tool.files([good, {**good, **bad}])), 1, bad)
        compile(tool.LOOK, 'look', 'exec')

    def test_company_rooms_stay_closed_whatever_the_setting_says(self):
        """Rooms the business system makes can never take in a person of another server (`m.federate: false`, fixed when a
        room is made); tests/test_chat_rooms.py and tests/test_outside_chat.py check each way a room is made."""
        for federation in ('off', 'on'):
            synapse = configure.homeserver(configure.settings({**CALLS, 'FEDERATION': federation}))
            self.assertIs(synapse['auto_accept_invites']['only_from_local_users'], True)
            self.assertIs(synapse['allow_public_rooms_over_federation'], False)
        source = (ROOT / 'erpnext_drive_integrations/chat_rooms/matrix.py').read_text(encoding='utf-8')
        self.assertIn("LOCAL = {'m.federate': False}", source)

    def test_the_call_server_s_signalling_listens_only_where_the_proxy_reaches_it(self):
        # P140, 2 December 2026: on the host's own network, LiveKit's default listens on every address, so its plain
        # signalling port 7880 was open on the office network and the tailnet, skipping the proxy and its TLS.
        values = configure.settings(dict(CALLS))
        server = configure.call_server(values)
        self.assertEqual(server['bind_addresses'], ['172.17.0.1'], "only on Docker's default bridge")
        self.assertEqual(server['port'], 7880)
        self.assertEqual(configure.call_server(configure.settings({**CALLS, 'CALL_SIGNAL_ADDRESS': '10.0.0.1'}))
                         ['bind_addresses'], ['10.0.0.1'], 'a host whose bridge has another address')
        for bad in ('0.0.0.0', '::', '127.0.0.1', '8.8.8.8', '100.64.0.7', 'docker0', ''):
            with self.assertRaises(ValueError) as refused:
                configure.settings({**CALLS, 'CALL_SIGNAL_ADDRESS': bad})
            self.assertNotIn('placeholder', str(refused.exception), 'values are never printed')
        self.assertEqual(STACK['services']['configure']['environment']['CALL_SIGNAL_ADDRESS'],
                         '${CI_CHAT_CONFIGURE_CALL_SIGNAL_ADDRESS:?Set CI_CHAT_CONFIGURE_CALL_SIGNAL_ADDRESS}')
        # The health check asks the call server where it listens: with signalling on the bridge address alone, the
        # host's loopback answers nothing and the call server would show as unhealthy (found joining 0937988).
        check = ' '.join(STACK['services']['call']['healthcheck']['test'])
        self.assertIn('http://${CI_CHAT_CONFIGURE_CALL_SIGNAL_ADDRESS:?Set CI_CHAT_CONFIGURE_CALL_SIGNAL_ADDRESS}:7880/',
                      check)
        self.assertNotIn('127.0.0.1', check)

    def test_the_call_server_s_file_is_written_only_with_calls_on(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            target = base / 'call' / 'livekit.yaml'
            with mock.patch.object(configure, 'signing_key', return_value=b'key'):
                kwargs = dict(synapse_dir=base / 's', mas_dir=base / 'm', data_dir=base / 'd', key_dir=base / 'k',
                              alerts_dir=base / 'a', links_dir=base / 'l', call_dir=base / 'call',
                              call_auth_dir=base / 'call-auth')
                registrations = (base / 's' / 'call-auth.yaml', base / 'call-auth' / 'registration.yaml')
                self.assertEqual(configure.main(CALLS, **kwargs), 0)
                self.assertEqual(json.loads(target.read_text())['turn'], {'enabled': False})
                start, check = base / 'call' / 'start.sh', base / 'call' / 'check.sh'
                self.assertTrue(start.exists() and check.exists())
                old = base / 'call' / 'livekit-relay-closed.yaml'
                old.write_text('{}')
                self.assertEqual(configure.main(CALLS, **kwargs), 0)
                self.assertFalse(old.exists(), "what the relay left behind goes")
                self.assertEqual(json.loads(registrations[0].read_text()), json.loads(registrations[1].read_text()),
                                 'Synapse and the token service hold the same registration')
                for path in (target,) + registrations:
                    if hasattr(path.stat(), 'st_mode') and sys.platform != 'win32':
                        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(configure.main(ENV, **kwargs), 0)
                self.assertFalse(target.exists() or start.exists() or check.exists(),
                                 'calls off: nothing left for the call server to start with')
                for path in registrations:
                    self.assertFalse(path.exists(), 'calls off: Synapse knows no token service')

    def test_the_two_call_services_are_optional_pinned_and_share_one_generated_key(self):
        services = STACK['services']
        call, auth = services['call'], services['call-auth']
        self.assertEqual((call['profiles'], auth['profiles']), (['calls'], ['calls']))
        self.assertRegex(call['image'], r'^livekit/livekit-server@sha256:[0-9a-f]{64}$')
        self.assertRegex(auth['image'], r'^ghcr\.io/element-hq/lk-jwt-service@sha256:[0-9a-f]{64}$')
        self.assertEqual(call['network_mode'], 'host', 'it offers each address of the host')
        self.assertNotIn('networks', call)
        self.assertEqual(call['volumes'], ['call-config:/config:ro'])
        self.assertEqual(call['depends_on'], {'configure': {'condition': 'service_completed_successfully'}})
        self.assertIn('call-config:/call-config', services['configure']['volumes'])
        self.assertEqual(auth['networks'], {'workspace': {'aliases': ['chat-call-auth']}},
                         'only the proxy reaches it; not on the stack\'s own network')
        self.assertEqual(auth['ports'], [])
        env = auth['environment']
        self.assertEqual(env['LIVEKIT_KEY'], services['configure']['environment']['CALL_KEY'])
        self.assertEqual(env['LIVEKIT_SECRET'], services['configure']['environment']['CALL_SECRET'])
        server = '${CI_CHAT_CONFIGURE_CHAT_SERVER_NAME:?Set CI_CHAT_CONFIGURE_CHAT_SERVER_NAME}'
        self.assertEqual(env['LIVEKIT_HS_SERVER_NAME'], server, 'only people of this server')
        self.assertNotIn('LIVEKIT_FULL_ACCESS_HOMESERVERS', env, 'removed in lk-jwt-service 0.11')
        for name in ('CALL_KEY', 'CALL_SECRET', 'CALL_AS_TOKEN', 'CALL_HS_TOKEN'):
            self.assertEqual(INPUTS['CI_CHAT_CONFIGURE_' + name], {'kind': 'secret', 'generate': True}, name)
        self.assertIn('CI_CHAT_CALL_AUTH_LIVEKIT_URL', INPUTS)

    def test_a_call_ticket_only_for_the_room_s_members(self):
        # P140, 22 December 2026: lk-jwt-service 0.10 without an application service gave anyone of this server a
        # ticket to a call in any room whose ID they knew. 0.11 runs only as Synapse's application service and asks
        # Synapse, for every ticket on every endpoint, whether the person is joined to the room.
        values = configure.settings(CALLS)
        on = configure.homeserver(values)
        self.assertEqual(on['app_service_config_files'], ['/config/bridge.yaml', '/config/call-auth.yaml'])
        self.assertEqual(configure.homeserver(configure.settings(ENV))['app_service_config_files'],
                         ['/config/bridge.yaml'], 'calls off: no token service')
        registration = configure.call_auth(values)
        self.assertEqual(registration['io.element.msc4502.scopes'],
                         ['urn:matrix:client:io.element.msc4502:rooms:is_joined'], 'membership look-ups only')
        self.assertEqual((registration['io.element.msc4512.proxy_prefix'], registration['io.element.msc4512.proxy_url']),
                         ('rtc/livekit', 'http://chat-call-auth:8080'))
        self.assertIsNone(registration['url'], 'no room events go to it')
        self.assertEqual(registration['namespaces'], {
            'users': [{'exclusive': False, 'regex': r'@.*:chat\.example\.net'}], 'aliases': [], 'rooms': []},
            'every person of this server, nobody claimed')
        self.assertTrue(registration['sender_localpart'].startswith('_'), 'a name no person can have')
        self.assertEqual((registration['as_token'], registration['hs_token']),
                         (values['CALL_AS_TOKEN'], values['CALL_HS_TOKEN']))
        for bad in ({'CALL_AS_TOKEN': 'short'}, {'CALL_HS_TOKEN': CALLS['CALL_AS_TOKEN']},
                    {'CALL_AS_TOKEN': 'b' * 40, 'BRIDGE_AS_TOKEN': 'b' * 40}):
            with self.assertRaises(ValueError) as refused:
                configure.settings({**CALLS, **bad})
            self.assertNotIn('placeholder', str(refused.exception), 'values are never printed')
        services = STACK['services']
        auth = services['call-auth']
        self.assertEqual(auth['volumes'], ['call-auth-config:/config:ro'])
        self.assertEqual(auth['environment']['LIVEKIT_AS_REGISTRATION_FILE'], '/config/registration.yaml')
        self.assertEqual(auth['environment']['LIVEKIT_CS_API_URL_OVERRIDES'],
                         '${CI_CHAT_CONFIGURE_CHAT_SERVER_NAME:?Set CI_CHAT_CONFIGURE_CHAT_SERVER_NAME}'
                         '=http://chat-synapse:8008', 'membership is asked of Synapse on the workspace network')
        self.assertNotIn('LIVEKIT_AS_TOKEN', auth['environment'], 'the tokens only in the file')
        self.assertEqual(auth['depends_on']['configure'], {'condition': 'service_completed_successfully'})
        self.assertIn('call-auth-config:/call-auth-config', services['configure']['volumes'])
        self.assertNotIn('call-auth-config', ' '.join(services['call']['volumes']), 'the call server never sees them')
        self.assertIn('call-auth-config', STACK['volumes'])
        self.assertTrue(auth['image'].endswith('@sha256:72fe4465669c0cd5ebd2ade5466f6d03737543b370fc9978c80088009765f037'),
                        'lk-jwt-service 0.11.0')

    def routes(self, profile):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest('needs PyYAML, as the renderers do')
        sys.path.insert(0, str(ROOT / 'tools'))
        try:
            from prepare_ingress import prepare as ingress
            from prepare_test_relay import prepare as relay
        finally:
            sys.path.pop(0)
        return ingress, relay

    def test_the_proxy_routes_the_call_host_and_no_relay(self):
        ingress, relay = self.routes({})
        hosts = {**Rendering.HOSTS, 'chat': 'test-chat.example.net', 'chat-auth': 'test-chat-auth.example.net'}
        without = ingress(ROOT, {'hosts': hosts, 'ingress_prefix': 'isolated'})
        self.assertFalse([name for name in without['http']['routers'] if 'call' in name])
        self.assertNotIn('tcp', without)
        hosts['chat-call'] = 'test-chat-call.example.net'
        http = ingress(ROOT, {'hosts': hosts, 'ingress_prefix': 'isolated'})
        routers, services = http['http']['routers'], http['http']['services']
        self.assertEqual(routers['isolated-chat-call-auth']['rule'],
                         'Host(`test-chat-call.example.net`) && PathPrefix(`/livekit/jwt/`)')
        self.assertEqual(routers['isolated-chat-call']['rule'],
                         'Host(`test-chat-call.example.net`) && PathPrefix(`/livekit/sfu/`)')
        self.assertEqual(services['isolated-chat-call-auth']['loadBalancer']['servers'][0]['url'],
                         'http://chat-call-auth:8080')
        self.assertEqual(services['isolated-chat-call']['loadBalancer']['servers'][0]['url'],
                         'http://host.docker.internal:7880', 'the call server is on the host\'s own network')
        self.assertNotIn('tcp', http, 'sound and pictures never pass the proxy')
        base = {'tier': 'test', 'instance': 'trial', 'relay_target': '100.64.0.20', 'hosts': hosts}
        out = relay(base)
        self.assertEqual(out['http']['routers']['cloud-test-relay-test-chat-call']['rule'],
                         'Host(`test-chat-call.example.net`)')
        self.assertNotIn('tcp', out)
        old = dict(hosts, **{'chat-turn': 'test-chat-turn.example.net'})
        for refused in (lambda: ingress(ROOT, {'hosts': old, 'ingress_prefix': 'isolated'}), lambda: relay(dict(base, hosts=old))):
            with self.assertRaisesRegex(ValueError, 'no longer have a relay'):
                refused()


if __name__ == '__main__':
    unittest.main()
