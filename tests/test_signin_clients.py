"""The sign-in clients in the sign-in service's fresh-install graph (P148; owner, 1 December 2026).

People sign in with a passkey through the sign-in service only: every client offers the authorization code (and its
refresh token), never the `password` grant (owner: "yes" for every client, 1 December 2026). No grant type or return
address is listed twice.
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GRAPH = json.loads((ROOT / 'integrations/authentik/configuration.json').read_text(encoding='utf-8'))['entries']


def client(client_id):
    found = [e['attrs'] for e in GRAPH if e.get('attrs', {}).get('client_id') == client_id]
    assert len(found) == 1, client_id
    return found[0]


def clients():
    return [e['attrs'] for e in GRAPH if 'grant_types' in e.get('attrs', {})]


class EveryClient(unittest.TestCase):
    def test_no_client_offers_the_password_grant(self):
        self.assertGreaterEqual(len(clients()), 6)
        for attrs in clients():
            self.assertNotIn('password', attrs['grant_types'], attrs.get('client_id'))
            self.assertIn('authorization_code', attrs['grant_types'], attrs.get('client_id'))

    def test_nothing_listed_twice(self):
        for attrs in clients():
            self.assertEqual(len(attrs['grant_types']), len(set(attrs['grant_types'])), attrs.get('client_id'))
            urls = [u['url'] for u in attrs.get('redirect_uris', [])]
            self.assertEqual(len(urls), len(set(urls)), attrs.get('client_id'))


class OfficeMailClient(unittest.TestCase):
    def test_only_the_authorization_code_and_its_refresh_token(self):
        self.assertEqual(client('office-mail')['grant_types'], ['authorization_code', 'refresh_token'])

    def test_no_return_address_twice(self):
        urls = [u['url'] for u in client('office-mail')['redirect_uris']]
        self.assertEqual(len(urls), len(set(urls)))
        self.assertTrue(urls)

    def test_the_phone_app_returns_through_its_app_link_on_the_erp_host(self):
        # P148: the app joins this client; it comes back through the verified https App Link on the ERP's host, where
        # assetlinks.json is served (P134). The test site's client gets the same path (configure_test_clients).
        uris = {u['url']: u for u in client('office-mail')['redirect_uris']}
        self.assertEqual(uris['https://erp.example.com/mail-signed-in']['matching_mode'], 'strict')
        self.assertIn('https://mail.example.com/en/auth/callback', uris)
        source = (ROOT / 'integrations/authentik/configure_test_clients.py').read_text(encoding='utf-8')
        self.assertIn("MAIL_APP_RETURN_PATH = '/mail-signed-in'", source)
        self.assertIn("settings.get('app_return_host')", source)

    def test_still_one_issuer_for_the_mail_server(self):
        # Stalwart accepts one issuer (lenientIssuerMatch False): the app joins this client instead of a new one.
        self.assertEqual(client('office-mail')['issuer_mode'], 'per_provider')

    def test_the_app_gets_refresh_tokens_as_a_public_client(self):
        # ML-2 on #225 (owner, 6 December 2026): offline_access, explicit lifetimes, no secret on the phone.
        attrs = client('office-mail')
        self.assertEqual(attrs['client_type'], 'public')
        mapped = {e['id']: e['attrs'].get('scope_name') for e in GRAPH if 'scope_name' in e.get('attrs', {})}
        scopes = {mapped[m['$ref']] for m in attrs['property_mappings'] if m.get('$ref') in mapped}
        self.assertTrue({'openid', 'email', 'profile', 'offline_access'} <= scopes, scopes)
        self.assertEqual((attrs['access_token_validity'], attrs['refresh_token_validity'],
                          attrs['refresh_token_threshold']), ('minutes=5', 'days=30', 'days=7'))


def load_client_helpers():
    """The pure helpers of configure_test_clients.py, without the sign-in service's own modules it imports."""
    import ast
    source = (ROOT / 'integrations/authentik/configure_test_clients.py').read_text(encoding='utf-8')
    wanted = {'MAIL_TOKEN_SETTINGS', 'MAIL_GRANT_TYPES', 'mail_token_lifetimes', 'grant_types'}
    nodes = [n for n in ast.parse(source).body
             if (isinstance(n, ast.FunctionDef) and n.name in wanted)
             or (isinstance(n, ast.Assign) and {getattr(t, 'id', '') for t in n.targets} & wanted)]
    space = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), 'configure_test_clients.py', 'exec'), space)
    return space


class TestMailClient(unittest.TestCase):
    """The test site's copy (`test-office-mail`), made by configure_test_clients.py from production's provider."""

    def setUp(self):
        self.helpers = load_client_helpers()

    def test_the_lifetimes_match_the_fresh_install_by_default(self):
        attrs = client('office-mail')
        self.assertEqual(self.helpers['mail_token_lifetimes']({}),
                         {k: attrs[k] for k in ('access_token_validity', 'refresh_token_validity',
                                                'refresh_token_threshold')})
        self.assertEqual(self.helpers['mail_token_lifetimes']({'refresh_renew_days': 0})['refresh_token_threshold'],
                         'seconds=0')

    def test_lifetimes_outside_their_range_are_refused(self):
        for bad in ({'access_token_minutes': 0}, {'access_token_minutes': 61}, {'refresh_token_days': 91},
                    {'refresh_token_days': '30'}, {'access_token_minutes': True}, {'refresh_renew_days': -1},
                    {'refresh_token_days': 7, 'refresh_renew_days': 7}):
            with self.assertRaises(ValueError, msg=bad):
                self.helpers['mail_token_lifetimes'](bad)

    def test_never_the_password_grant(self):
        grants = self.helpers['grant_types']
        self.assertEqual(grants('office-mail', ['password', 'authorization_code', 'authorization_code']),
                         ['authorization_code', 'refresh_token'])
        self.assertEqual(grants('erpnext', ['authorization_code', 'password', 'authorization_code']),
                         ['authorization_code'])

    def test_public_with_offline_access(self):
        source = (ROOT / 'integrations/authentik/configure_test_clients.py').read_text(encoding='utf-8')
        self.assertIn("attrs['client_type']='public'", source)
        self.assertIn("managed='goauthentik.io/providers/oauth2/scope-offline_access'", source)


if __name__ == '__main__':
    unittest.main()
