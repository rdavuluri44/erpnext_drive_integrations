"""The native app's sign-in on the server (P134): its OAuth client made from the profile, its tokens accepted by the
native binding, `/.well-known/assetlinks.json` served without a sign-in, and the proxy letting exactly that path
through.

No Frappe or live site: a small fake `frappe`; the project's own modules run for real. What Frappe's OAuth provider
itself does with the client (PKCE, the token's hour) is checked on the test site (register FRAPPE-32).
"""
import ast
import json
import os
import pathlib
import re
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))

WHITELISTED = {}
frappe = types.ModuleType('frappe')
frappe.conf = {}


def whitelist(**kwargs):
    def mark(fn):
        WHITELISTED[fn.__name__] = kwargs
        return fn
    return mark


frappe.whitelist = whitelist
frappe.AuthenticationError = type('AuthenticationError', (Exception,), {})
utils = types.ModuleType('frappe.utils')
utils.get_datetime = lambda v: v
utils.now_datetime = lambda: None
oauth = types.ModuleType('frappe.utils.oauth')
for _name in ['get_oauth2_authorize_url', 'get_oauth2_flow', 'get_oauth_keys', 'get_oauth2_providers',
              'get_redirect_uri', 'login_oauth_user', 'consume_oauth_state', 'create_oauth_state']:
    setattr(oauth, _name, lambda *a, **k: None)
sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.oauth': oauth})


class Response:
    """Werkzeug's Response, as far as the link file uses it (Frappe ships Werkzeug; the tests do not install it)."""

    def __init__(self, body, status=200, mimetype=None):
        self.body, self.status_code, self.mimetype = body, status, mimetype

    def get_data(self, as_text=False):
        return self.body


try:
    import werkzeug.wrappers  # noqa: F401
except ImportError:
    werkzeug = types.ModuleType('werkzeug')
    wrappers = types.ModuleType('werkzeug.wrappers')
    wrappers.Response = Response
    sys.modules.update({'werkzeug': werkzeug, 'werkzeug.wrappers': wrappers})

from erpnext_drive_integrations.portal import mobile, native_app  # noqa: E402

FINGERPRINT = ':'.join(['AB'] * 32)
APP = {'client_id': 'nativeapp01', 'package': 'com.example.app', 'fingerprints': [FINGERPRINT.lower()]}
PROXY = ROOT / 'deployment' / 'config' / 'proxy'


class Doc(dict):
    """An OAuth Client record in the fake site."""
    __getattr__ = dict.get

    def update(self, values):
        dict.update(self, values)

    def insert(self, ignore_permissions=False, set_name=None):
        Site.records[set_name] = Doc(self)
        Site.writes.append(('insert', set_name))

    def save(self, ignore_permissions=False):
        Site.records[self['name']] = Doc(self)
        Site.writes.append(('save', self['name']))


class Site:
    records, writes = {}, []

    @classmethod
    def reset(cls, conf):
        cls.records, cls.writes = {}, []
        frappe.conf = dict(conf)
        frappe.db = types.SimpleNamespace(exists=lambda doctype, name: name in cls.records, commit=lambda: None)

        def get_doc(doctype_or_values, name=None):
            if isinstance(doctype_or_values, dict):
                return Doc(doctype_or_values)
            return Doc(cls.records[name], name=name)
        frappe.get_doc = get_doc
        frappe.get_all = lambda doctype, filters=None, pluck=None: [
            n for n, r in cls.records.items() if all(r.get(k) == v for k, v in (filters or {}).items())]


class Description(unittest.TestCase):
    def test_a_site_without_the_app_has_none(self):
        for value in (None, '', {}):
            self.assertIsNone(native_app.read(value))

    def test_the_defaults_and_the_fingerprint_in_capitals(self):
        app = native_app.read(APP)
        self.assertEqual(app['link_path'], '/signed-in')  # outside /app: Frappe redirects /app to /desk with the code
        self.assertEqual(app['app_name'], 'Unformat app')
        self.assertEqual(app['fingerprints'], [FINGERPRINT])

    def test_a_client_id_alone_makes_the_client_but_no_link_file(self):
        app = native_app.read({'client_id': 'nativeapp01'})
        self.assertEqual(app['client_id'], 'nativeapp01')
        self.assertIsNone(native_app.statements(app))

    def test_wrong_values_are_refused_with_the_reason(self):
        wrong = [
            {'client_id': 'Short'},
            {'client_id': 'nativeapp01', 'package': 'nodots'},
            {'client_id': 'nativeapp01', 'package': 'com.example.app', 'fingerprints': ['AB:CD']},
            {'client_id': 'nativeapp01', 'fingerprints': [FINGERPRINT]},
            {'client_id': 'nativeapp01', 'link_path': 'app/signed-in'},
            {'client_id': 'nativeapp01', 'link_path': '/app/../desk'},
            {'client_id': 'nativeapp01', 'link_path': '/app/signed-in?x=1'},
            {'client_id': 'nativeapp01', 'link_path': '/app/signed-in'},  # Frappe's own routes: never a return link
            {'client_id': 'nativeapp01', 'link_path': '/desk/signed-in'},
            {'client_id': 'nativeapp01', 'link_path': '/api/method/x'},
            {'client_id': 'nativeapp01', 'link_path': '/app'},
            {'client_id': 'nativeapp01', 'link_path': '/signed-in-too'},  # only the exempted path, nothing else
            {'client_id': 'nativeapp01', 'link_path': '/welcome'},
            {'client_id': 'nativeapp01', 'secret': 'x'},
            ['nativeapp01'],
        ]
        for value in wrong:
            with self.assertRaises(native_app.ConfigError, msg=value):
                native_app.read(value)


LIVE = 'https://erp.example.com/signed-in'
ON = {'cloud_native_mobile_enabled': 1, 'host_name': 'https://erp.example.com'}


class ReturnPage(unittest.TestCase):
    """The return link opened in a browser (1 December 2026): outside /app, a page that drops the code, and the sign-in
    gate open for exactly that path."""

    def test_the_page_drops_the_code_and_reads_nothing(self):
        page = (ROOT / 'erpnext_drive_integrations/www/signed_in.html').read_text(encoding='utf-8')
        self.assertIn("history.replaceState(null,'',location.pathname)", page)
        self.assertIn('Open the app', page)
        for read in ('URLSearchParams', 'fetch(', 'XMLHttpRequest', 'localStorage', 'document.cookie', '<form'):
            self.assertNotIn(read, page)
        hooks = (ROOT / 'erpnext_drive_integrations/portal/hooks.py').read_text(encoding='utf-8')
        self.assertIn("{'from_route':'/signed-in','to_route':'signed_in'}", hooks)

    def test_the_gate_lets_exactly_that_path_through(self):
        import yaml
        http = yaml.safe_load((ROOT / 'deployment/config/proxy/identity-apps.yaml').read_text())['http']['routers']
        for name in ('erp-public-login', 'erp-public-login-consolidated'):
            rule = http[name]['rule']
            self.assertIn('Path(`/signed-in`)', rule, name)
            self.assertNotIn('PathPrefix(`/signed-in', rule, name)
            self.assertNotIn('Path(`/app/signed-in`)', rule, name)


class Client(unittest.TestCase):
    def setUp(self):
        Site.reset(dict(ON, **{native_app.CONFIG_KEY: APP}))
        os.environ.pop('CLOUD_DEPLOYMENT_TIER', None)

    def state(self, name='nativeapp01'):
        record = Site.records[name]
        return record['redirect_uris'], record['skip_authorization']

    def test_a_public_pkce_client_without_a_consent_page(self):
        values = native_app.client_values(native_app.read(APP), 'https://erp.example.com')
        self.assertEqual(values, {
            'app_name': 'Unformat app', 'scopes': 'all openid', 'grant_type': 'Authorization Code',
            'response_type': 'Code', 'token_endpoint_auth_method': 'None', 'software_id': native_app.SOFTWARE_ID,
            'skip_authorization': 1, 'redirect_uris': LIVE, 'default_redirect_uri': LIVE})

    def test_the_return_link_is_on_the_sites_own_https_host(self):
        app = native_app.read(dict(APP, link_path='/signed-in'))
        self.assertEqual(native_app.redirect_uri(app, 'https://test.example.com:8443/'), 'https://test.example.com:8443/signed-in')
        for wrong in ('http://erp.example.com', '', None, 'erp.example.com'):
            with self.assertRaises(native_app.ConfigError):
                native_app.redirect_uri(app, wrong)

    def test_made_once_then_left_alone(self):
        self.assertEqual(native_app.ensure_client(), ('created', 'usable'))
        self.assertEqual(Site.writes, [('insert', 'nativeapp01')], 'named by the profile, so the app build knows it')
        self.assertEqual(Site.records['nativeapp01']['token_endpoint_auth_method'], 'None')
        self.assertEqual(native_app.ensure_client(), ('unchanged', 'usable'))
        self.assertEqual(len(Site.writes), 1)

    def test_a_client_changed_by_hand_is_put_back(self):
        native_app.ensure_client()
        Site.records['nativeapp01'].update({'skip_authorization': 0, 'redirect_uris': 'https://elsewhere.example/x',
                                            'token_endpoint_auth_method': 'Client Secret Basic'})
        self.assertEqual(native_app.ensure_client(), ('updated', 'usable'))
        record = Site.records['nativeapp01']
        self.assertEqual((record['skip_authorization'], record['redirect_uris'], record['token_endpoint_auth_method']),
                         (1, LIVE, 'None'))

    def test_without_the_app_nothing_is_made_and_a_wrong_profile_stops_the_migrate(self):
        Site.reset(ON)
        self.assertIsNone(native_app.ensure_client())
        self.assertEqual(Site.writes, [])
        Site.reset(dict(ON, **{native_app.CONFIG_KEY: {'client_id': 'x'}}))
        with self.assertRaises(native_app.ConfigError):
            native_app.ensure_client()
        Site.reset(dict(ON, **{native_app.CONFIG_KEY: dict(APP, under_test='yes')}))
        with self.assertRaises(native_app.ConfigError):
            native_app.ensure_client()

    def test_blocked_while_native_sign_in_is_off(self):
        # Review of #217: a usable client outside mobile.clients() would sign in with tokens nobody binds.
        Site.reset({native_app.CONFIG_KEY: APP, 'host_name': 'https://erp.example.com'})
        self.assertEqual(native_app.ensure_client(), ('created', 'blocked'))
        self.assertEqual(self.state(), (native_app.BLOCKED_OFF, 0))
        frappe.conf['cloud_native_mobile_enabled'] = 1
        self.assertEqual(native_app.ensure_client(), ('updated', 'usable'))
        self.assertEqual(self.state(), (LIVE, 1))

    def test_p38_keeps_an_app_under_test_blocked_on_production(self):
        Site.reset(dict(ON, **{native_app.CONFIG_KEY: dict(APP, under_test=True)}))
        self.assertEqual(native_app.ensure_client(), ('created', 'blocked'))
        self.assertEqual(self.state(), (native_app.BLOCKED_P38, 0))
        frappe.conf[native_app.CONFIG_KEY] = APP  # no longer under test: opened again
        self.assertEqual(native_app.ensure_client(), ('updated', 'usable'))

    def test_a_block_made_by_hand_on_production_is_kept(self):
        native_app.ensure_client()
        Site.records['nativeapp01'].update({'redirect_uris': 'urn:blocked:held-by-the-owner',
                                            'default_redirect_uri': 'urn:blocked:held-by-the-owner'})
        self.assertEqual(native_app.ensure_client(), ('updated', 'blocked'))
        self.assertEqual(self.state(), ('urn:blocked:held-by-the-owner', 0), 'P38 is not undone by the migrate')

    def test_a_marked_test_copy_opens_an_app_under_test(self):
        Site.reset(dict(ON, cloud_test_copy=True, **{native_app.CONFIG_KEY: dict(APP, under_test=True)}))
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'test'
        try:
            Site.records['nativeapp01'] = Doc(native_app.blocked_values('Unformat app', [native_app.BLOCKED_P38]),
                                              name='nativeapp01')  # as copied from production by the refresh
            self.assertEqual(native_app.ensure_client(), ('updated', 'usable'))
            self.assertEqual(self.state(), (LIVE, 1))
        finally:
            os.environ.pop('CLOUD_DEPLOYMENT_TIER', None)

    def test_a_client_the_profile_no_longer_names_is_blocked_not_left_live(self):
        native_app.ensure_client()
        frappe.conf.pop(native_app.CONFIG_KEY)
        self.assertIsNone(native_app.ensure_client())
        self.assertEqual(self.state(), (native_app.BLOCKED_OFF, 0))
        frappe.conf[native_app.CONFIG_KEY] = dict(APP, client_id='nativeapp02')  # another client named
        native_app.ensure_client()
        self.assertEqual(self.state('nativeapp02'), (LIVE, 1))
        self.assertEqual(self.state('nativeapp01'), (native_app.BLOCKED_OFF, 0))

    def test_runs_after_every_migrate_and_every_test_copy_bootstrap(self):
        from erpnext_drive_integrations.portal import hooks
        self.assertIn('erpnext_drive_integrations.portal.native_app.ensure_client', hooks.after_migrate)
        bootstrap = (ROOT / 'erpnext_drive_integrations/operations/bootstrap.py').read_text(encoding='utf-8')
        self.assertIn('from erpnext_drive_integrations.portal.native_app import ensure_client', bootstrap)
        self.assertIn('    ensure_client()\n', bootstrap)


class Tokens(unittest.TestCase):
    def test_the_apps_client_is_accepted_with_the_listed_ones(self):
        Site.reset({'cloud_native_mobile_enabled': 1, 'cloud_native_mobile_clients': ['other1'],
                    native_app.CONFIG_KEY: APP})
        self.assertEqual(mobile.clients(), frozenset({'other1', 'nativeapp01'}))

    def test_only_with_native_sign_in_switched_on(self):
        Site.reset({'cloud_native_mobile_enabled': 0, native_app.CONFIG_KEY: APP})
        self.assertEqual(mobile.clients(), frozenset())

    def test_a_wrong_description_approves_nothing(self):
        Site.reset({'cloud_native_mobile_enabled': 1, native_app.CONFIG_KEY: {'client_id': 'BAD'}})
        self.assertEqual(mobile.clients(), frozenset())

    def test_the_test_profile_switches_native_sign_in_on_for_the_app(self):
        from prepare_test_profiles import native_app_settings
        self.assertEqual(native_app_settings(None), {})
        self.assertEqual(native_app_settings(APP), {'cloud_native_app': APP, 'cloud_native_mobile_enabled': True})
        with self.assertRaises(ValueError):
            native_app_settings({'package': 'com.example.app'})


class LinkFile(unittest.TestCase):
    def answer(self, conf):
        Site.reset(conf)
        response = native_app.assetlinks()
        return response.status_code, response.mimetype, response.get_data(as_text=True)

    def test_the_statement_android_reads(self):
        status, mimetype, body = self.answer({native_app.CONFIG_KEY: APP})
        self.assertEqual((status, mimetype), (200, 'application/json'))
        self.assertEqual(json.loads(body), [{
            'relation': ['delegate_permission/common.handle_all_urls'],
            'target': {'namespace': 'android_app', 'package_name': 'com.example.app',
                       'sha256_cert_fingerprints': [FINGERPRINT]}}])

    def test_several_signing_keys_once_each(self):
        second = ':'.join(['01'] * 32)
        _, _, body = self.answer({native_app.CONFIG_KEY: dict(APP, fingerprints=[FINGERPRINT, second, FINGERPRINT])})
        self.assertEqual(json.loads(body)[0]['target']['sha256_cert_fingerprints'], [FINGERPRINT, second])

    def test_404_without_an_app_a_fingerprint_or_a_usable_description(self):
        for conf in ({}, {native_app.CONFIG_KEY: {'client_id': 'nativeapp01', 'package': 'com.example.app'}},
                     {native_app.CONFIG_KEY: dict(APP, fingerprints=['nope'])}):
            self.assertEqual(self.answer(conf)[0], 404, conf)

    def test_public_get_only(self):
        self.assertEqual(WHITELISTED['assetlinks'], {'allow_guest': True, 'methods': ['GET']})
        self.assertEqual(native_app.ASSETLINKS_METHOD.rsplit('.', 1)[1], 'assetlinks')


def routers():
    """Every router of every proxy file, with the middlewares of its file."""
    import yaml
    found = []
    files = [*sorted(PROXY.glob('*.y*ml')), *sorted((ROOT / 'deployment/production').glob('*.traefik.yaml'))]
    for path in files:
        http = (yaml.safe_load(path.read_text(encoding='utf-8')) or {}).get('http') or {}
        for name, router in (http.get('routers') or {}).items():
            found.append((path.name, name, router, http.get('middlewares') or {}))
    return found


class Gateway(unittest.TestCase):
    def test_exactly_the_link_file_passes_without_a_sign_in(self):
        everything = routers()
        mine = [(f, n, r, m) for f, n, r, m in everything if 'assetlinks' in r['rule']]
        self.assertEqual([(f, n) for f, n, _, _ in mine], [('cloud-native-clients.yaml', 'cloud-native-app-links')])
        # Nothing broader on the ERP host: the only other /.well-known/ path there is the certificate challenge.
        others = [r['rule'] for f, n, r, m in everything if 'erp.example.com' in r['rule'] and '/.well-known/' in r['rule']
                  and 'assetlinks' not in r['rule']]
        self.assertTrue(all('PathPrefix(`/.well-known/acme-challenge/`)' in rule for rule in others), others)
        _, _, router, middlewares = mine[0]
        self.assertEqual(router['rule'],
                         'Host(`erp.example.com`) && Path(`/.well-known/assetlinks.json`) && Method(`GET`)')
        self.assertNotIn('PathPrefix', router['rule'])
        self.assertEqual(router['middlewares'], ['cloud-native-clean-headers', 'cloud-native-app-links'])
        self.assertEqual(middlewares['cloud-native-app-links'],
                         {'replacePath': {'path': '/api/method/' + native_app.ASSETLINKS_METHOD}})
        self.assertEqual(router['service'], 'public-erp@file')

    def test_the_link_file_route_is_above_the_sign_in_gate_and_cleans_identity_headers(self):
        import yaml
        http = yaml.safe_load((PROXY / 'cloud-native-clients.yaml').read_text(encoding='utf-8'))['http']
        self.assertGreater(http['routers']['cloud-native-app-links']['priority'],
                           http['routers']['cloud-native-bearer']['priority'])
        self.assertEqual(set(http['middlewares']['cloud-native-clean-headers']['headers']['customRequestHeaders'].values()),
                         {''})

    def test_the_bearer_route_takes_get_and_post_with_a_token_and_nothing_else(self):
        # P134: the app reads with GET and saves with POST, both on /api/method with its token. The route has no
        # method matcher, needs the Bearer header, and every request is checked by portal.mobile.check_access.
        import yaml
        http = yaml.safe_load((PROXY / 'cloud-native-clients.yaml').read_text(encoding='utf-8'))['http']
        bearer = http['routers']['cloud-native-bearer']
        self.assertNotIn('Method(', bearer['rule'])
        self.assertIn('HeaderRegexp(`Authorization`, `(?i)^Bearer', bearer['rule'])
        self.assertEqual(bearer['middlewares'], ['cloud-native-clean-headers', 'cloud-native-auth'])
        self.assertTrue(http['middlewares']['cloud-native-auth']['forwardAuth']['address']
                        .endswith('/api/method/erpnext_drive_integrations.portal.mobile.check_access'))
        tree = ast.parse((ROOT / 'erpnext_drive_integrations/portal/mobile.py').read_text(encoding='utf-8'))
        check = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'check_access')
        self.assertEqual(ast.unparse(check.decorator_list[0]), "frappe.whitelist(methods=['GET', 'POST'])")

    def send_token_route(self):
        import yaml
        http = yaml.safe_load((PROXY / 'cloud-native-clients.yaml').read_text(encoding='utf-8'))['http']
        return http, http['routers']['cloud-native-send-token']

    def test_p321_the_send_token_route_has_exactly_the_tokens_calls(self):
        # Built from send_token.CALLS: a call added there without the route (or the reverse) fails here.
        tree = ast.parse((ROOT / 'erpnext_drive_integrations/custom_hr/send_token.py').read_text(encoding='utf-8'))
        calls = next(n.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'CALLS')
        # P184 keeps the number check off the proxy (tests/test_number_check.py): its receiver calls are left out.
        paths = ['/api/method/erpnext_drive_integrations.' + key.right.value for key in calls.keys
                 if 'number_check' not in key.right.value]
        self.assertEqual(len(paths), len(calls.keys) - 2)
        _, router = self.send_token_route()
        self.assertEqual(re.findall(r'\bPath\(`([^`]+)`\)', router['rule']), paths)
        self.assertNotIn('PathPrefix', router['rule'])
        self.assertNotIn('Regexp(`/', router['rule'])
        self.assertEqual(router['rule'], 'Host(`erp.example.com`) && ('
                         + ' || '.join('Path(`' + path + '`)' for path in paths)
                         + ') && HeaderRegexp(`X-Unformat-Send-Token`, `^[A-Za-z0-9_-]{1,200}$`)'
                         ' && !HeaderRegexp(`Authorization`, `.*`) && !HeaderRegexp(`Cookie`, `.*`) && !QueryRegexp(`cmd`, `.*`)')

    def test_p321_the_send_token_route_refuses_a_cookie_authorization_or_cmd_and_has_no_gate(self):
        http, router = self.send_token_route()
        rule = router['rule']
        self.assertIn('HeaderRegexp(`X-Unformat-Send-Token`', rule)  # only with the token
        self.assertIn('!HeaderRegexp(`Authorization`, `.*`)', rule)  # never with a Bearer or any Authorization
        self.assertIn('!HeaderRegexp(`Cookie`, `.*`)', rule)  # never with a browser's session
        self.assertIn('!QueryRegexp(`cmd`, `.*`)', rule)  # never the cmd= form
        # The ERP checks the token itself; identity headers are always emptied.
        self.assertEqual(router['middlewares'], ['cloud-native-clean-headers'])
        self.assertEqual(router['service'], 'public-erp@file')
        self.assertGreaterEqual(router['priority'], http['routers']['cloud-native-bearer']['priority'])
        # Its own place in the order (#464's test-report route has 330; review of #473).
        self.assertEqual(router['priority'], 331)
        tree = ast.parse((ROOT / 'erpnext_drive_integrations/custom_hr/send_token.py').read_text(encoding='utf-8'))
        header = next(n.value.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'HEADER')
        self.assertEqual(header, 'X-Unformat-Send-Token')

    def test_the_test_ingress_carries_the_route_with_its_middleware(self):
        from prepare_ingress import prepare
        hosts = {name: ('test.example.net' if name == 'erp' else 'test-' + name + '.example.net')
                 for name in ['erp', 'sso', 'drive', 'office', 'mail', 'dms', 'respond']}
        http = prepare(ROOT, {'hosts': hosts, 'ingress_prefix': 'isolated'})['http']
        router = http['routers']['isolated-cloud-native-app-links']
        self.assertEqual(router['rule'],
                         'Host(`test.example.net`) && Path(`/.well-known/assetlinks.json`) && Method(`GET`)')
        self.assertEqual(router['middlewares'], ['isolated-cloud-native-clean-headers', 'isolated-cloud-native-app-links'])
        self.assertIn('replacePath', http['middlewares']['isolated-cloud-native-app-links'])


if __name__ == '__main__':
    unittest.main()
