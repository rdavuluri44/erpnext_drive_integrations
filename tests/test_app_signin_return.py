"""P284: the phone app's sign-in comes back to the app, and bootstrap names the person's sign-in username.

The real `portal.sso`, `portal.signin_name` and `custom_hr.api` source, on the fake site of `test_presence_gates`.

These checks fail if a signed-out `/login` reached from the phone app's own OAuth authorize does not go straight on to
the sign-in service, or goes there with an address that is not the app's own, byte for byte (`state`,
`code_challenge`, `redirect_uri`); if any other `/login` does (another client, another path or host, a signed-out
landing, a person already signed in, native sign-in off, a second `client_id`); if the sign-in username is not kept
on the person's linked sign-in account at a verified sign-in, or a username that is not plain text is kept; or if
bootstrap does not hand it to the app as `signin_user`.
"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402  (the fake site; imported as a module so its tests run once, there)

from erpnext_drive_integrations.portal import signin_name, sso  # noqa: E402

fake = gates.fake
Bag = gates.Bag
ROOT = Path(__file__).resolve().parents[1]
CLIENT = 'phoneclient01'
HOST = 'https://erp.example.net'
APP = {'client_id': CLIENT, 'package': 'com.example.app', 'link_path': '/signed-in'}
# What the app sends: Frappe's authorize with PKCE, its own state and its return link (order and encoding kept).
QUERY = ('client_id=' + CLIENT + '&response_type=code&scope=all%20openid&redirect_uri=https%3A%2F%2Ferp.example.net'
         '%2Fsigned-in&state=Zm9vL2Jhcj0%3D&code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM'
         '&code_challenge_method=S256')
AUTHORIZE = sso.OAUTH_AUTHORIZE_PATH + '?' + QUERY


class Redirected(Exception):
    def __init__(self, url):
        super().__init__(url)
        self.url = url


class Forward(gates.Site):
    def setUp(self):
        super().setUp()
        fake.conf = Bag(cloud_sso_enforced=True, cloud_native_mobile_enabled=True, cloud_native_app=dict(APP),
                        host_name=HOST)
        self.sent = []
        patches = [
            mock.patch.object(sso, 'get_oauth2_authorize_url', side_effect=lambda provider, target: (
                self.sent.append((provider, target)) or 'https://sso.example.net/authorize?state=new')),
            mock.patch.object(sso, 'redirect', side_effect=lambda url: (_ for _ in ()).throw(Redirected(url))),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def login(self, redirect_to, user='Guest', **more):
        """A GET /login with this `redirect-to`; the address it is sent on to, or None when the page is shown."""
        fake.session = Bag(user=user, sid='sid-x')
        fake.form_dict = Bag({'redirect-to': redirect_to, **more} if redirect_to is not None else more)
        fake.request = fake.local.request = types.SimpleNamespace(
            path='/login', method='GET', headers={}, query_string=b'',
            cookies=types.SimpleNamespace(get=lambda k, d=None: d))
        try:
            sso.before_request()
        except Redirected as sent:
            return sent.url
        return None

    def test_the_phone_apps_authorize_goes_straight_on_with_its_own_address(self):
        for given in (HOST + AUTHORIZE, AUTHORIZE):  # Frappe gives the full address; a relative one is the same
            self.sent.clear()
            self.assertEqual(self.login(given), 'https://sso.example.net/authorize?state=new', given)
            self.assertEqual(self.sent, [('authentik', AUTHORIZE)], given)  # state, PKCE, return link untouched

    def test_every_other_login_waits_for_a_person(self):
        other = AUTHORIZE.replace('client_id=' + CLIENT, 'client_id=otherclient9')
        for given, more in (
                (HOST + other, {}),                                                    # another OAuth client
                (HOST + AUTHORIZE.replace('response_type=code', 'response_type=token'), {}),
                (HOST + AUTHORIZE + '&client_id=' + CLIENT, {}),                       # client_id twice
                (HOST + AUTHORIZE + '&client_id=otherclient9', {}),
                (HOST + AUTHORIZE.replace('client_id=' + CLIENT + '&', ''), {}),       # no client_id
                ('https://evil.example.org' + AUTHORIZE, {}),                          # another host
                ('http://erp.example.net' + AUTHORIZE, {}),                            # not https
                ('//evil.example.org' + AUTHORIZE, {}),
                ('https://user@erp.example.net' + AUTHORIZE, {}),
                (HOST + AUTHORIZE + '#x', {}),
                (HOST + '/api/method/frappe.integrations.oauth2.authorize_x?' + QUERY, {}),
                (HOST + '/api/method/frappe.integrations.oauth2.get_token?' + QUERY, {}),
                (HOST + '/desk?' + QUERY, {}),
                (HOST + sso.OAUTH_AUTHORIZE_PATH, {}),                                 # no query
                (HOST + AUTHORIZE.replace('&', '\n&', 1), {}),
                ('/app/' + AUTHORIZE, {}),
                (HOST + AUTHORIZE, {'logged_out': '1'}),                               # the signed-out landing
                ('', {}), (None, {})):
            self.sent.clear()
            location = self.login(given, **more)
            self.assertEqual(self.sent, [], given)
            self.assertNotEqual(location, 'https://sso.example.net/authorize?state=new', given)

    def test_a_person_signed_in_or_native_sign_in_off_is_not_forwarded(self):
        live = {'user': 'pm@x', 'browser': 'b', 'revoked': 0, 'oidc_sid': 's'}
        with mock.patch.object(sso, 'revoked', return_value=False), \
                mock.patch.object(sso, 'current_record', return_value=live):  # a live sign-in: Frappe's authorize answers
            self.assertIsNone(self.login(HOST + AUTHORIZE, user='pm@x'))
        for conf in ({'cloud_native_mobile_enabled': False}, {'cloud_native_app': None},
                     {'cloud_native_app': {'client_id': 'BAD ID'}}):
            fake.conf.update(conf)
            self.sent.clear()
            self.assertIsNone(self.login(HOST + AUTHORIZE), conf)
            self.assertEqual(self.sent, [], conf)
            fake.conf.update(cloud_native_mobile_enabled=True, cloud_native_app=dict(APP))

    def test_without_the_site_host_only_a_relative_address_is_taken(self):
        fake.conf.pop('host_name')
        self.assertIsNone(self.login(HOST + AUTHORIZE))
        self.sent.clear()
        self.login(AUTHORIZE)
        self.assertEqual(self.sent, [('authentik', AUTHORIZE)])

    def test_sign_in_off_changes_nothing(self):
        fake.conf = Bag(cloud_native_mobile_enabled=True, cloud_native_app=dict(APP), host_name=HOST)
        self.assertIsNone(self.login(HOST + AUTHORIZE))
        self.assertEqual(self.sent, [])


class SigninUsername(unittest.TestCase):
    def setUp(self):
        self.rows = {('a@x', 'sub-a'): None}
        self.written = []

        def get_value(doctype, filters, field):
            self.assertEqual((doctype, field), ('User Social Login', 'username'))
            self.assertEqual((filters['parenttype'], filters['provider']), ('User', 'authentik'))
            for (parent, sub), name in self.rows.items():
                if parent == filters['parent'] and filters.get('userid', sub) == sub:
                    return name
            return None

        def set_value(doctype, filters, field, value, update_modified=True):
            self.assertFalse(update_modified)
            key = (filters['parent'], filters['userid'])
            if key in self.rows:
                self.rows[key] = value
                self.written.append(value)

        self.commits, self.rollbacks = [], []
        patch = mock.patch.object(fake, 'db', types.SimpleNamespace(
            get_value=get_value, set_value=set_value, commit=lambda: self.commits.append(list(self.written)),
            rollback=lambda: self.rollbacks.append(1)))
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_verified_sign_in_keeps_the_username_and_bootstrap_reads_it(self):
        self.assertIsNone(signin_name.signin_user('a@x'))
        sso.remember_signin_username('a@x', {'sub': 'sub-a', 'preferred_username': 'a.person'})
        self.assertEqual(signin_name.signin_user('a@x'), 'a.person')
        sso.remember_signin_username('a@x', {'sub': 'sub-a', 'preferred_username': 'a.person'})
        self.assertEqual(self.written, ['a.person'])  # written once, then only when it changes
        sso.remember_signin_username('a@x', {'sub': 'sub-a', 'preferred_username': 'a.renamed'})
        self.assertEqual(signin_name.signin_user('a@x'), 'a.renamed')
        # The callback is a GET: Frappe does not commit it, so each write is committed at once (the developer's
        # test of #407 found the name rolled back), and only a write is.
        self.assertEqual(self.commits, [['a.person'], ['a.person', 'a.renamed']])

    def test_a_failed_write_never_stops_the_sign_in(self):
        def broken(*a, **k):
            raise RuntimeError('database busy')
        fake.db.set_value = broken
        logged = []
        with mock.patch.object(fake, 'log_error', side_effect=lambda *a, **k: logged.append(k.get('title'))):
            sso.remember_signin_username('a@x', {'sub': 'sub-a', 'preferred_username': 'a.person'})
        self.assertEqual((self.commits, self.rollbacks, len(logged)), ([], [1], 1))

    def test_only_plain_names_of_the_same_subject_are_kept(self):
        for info in ({'sub': 'sub-a'}, {'sub': 'sub-a', 'preferred_username': ''},
                     {'sub': 'sub-a', 'preferred_username': ' a'}, {'sub': 'sub-a', 'preferred_username': 'a\nb'},
                     {'sub': 'sub-a', 'preferred_username': 'x' * 151}, {'sub': 'sub-a', 'preferred_username': 7},
                     {'preferred_username': 'a.person'}, {'sub': '', 'preferred_username': 'a.person'}, None):
            sso.remember_signin_username('a@x', info)
        sso.remember_signin_username('a@x', {'sub': 'sub-other', 'preferred_username': 'a.person'})
        self.assertEqual(self.written, [])
        self.assertIsNone(signin_name.signin_user('a@x'))

    def test_the_callback_keeps_it_after_frappes_own_sign_in(self):
        body = (ROOT / 'erpnext_drive_integrations/portal/sso.py').read_text(encoding='utf-8')
        callback = body.split('def complete_signin(')[1].split('\ndef ')[0]   # what callback ends with (P198)
        self.assertLess(callback.index('login_oauth_user(info'), callback.index('remember_signin_username(email, info)'))

    def test_bootstrap_hands_it_to_the_app(self):
        source = (ROOT / 'erpnext_drive_integrations/custom_hr/api.py').read_text(encoding='utf-8')
        body = source.split('def bootstrap():')[1].split('\n@frappe.whitelist')[0]
        self.assertIn('from erpnext_drive_integrations.portal.signin_name import signin_user', body)
        self.assertIn('signin_user=signin_user(user)', body)


if __name__ == '__main__':
    unittest.main(verbosity=2)
