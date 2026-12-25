"""Native mobile login binding tests (ADR-038 change 2a: approved-clients list).

No Frappe or live data needed: a small fake `frappe` module, a temp SQLite registry.
Run:  uv run --no-project --with pyjwt python test_mobile.py
"""
import datetime
import sqlite3
import pathlib
import sys
import tempfile
import time
import types
import unittest
from unittest import mock


class Bag(dict):
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__


# ---- fake frappe ---------------------------------------------------------------------------
frappe = types.ModuleType('frappe')
frappe.whitelist = lambda **kwargs: (lambda f: f)
frappe.AuthenticationError = type('AuthenticationError', (Exception,), {})
utils = types.ModuleType('frappe.utils')
utils.get_datetime = lambda v: v
utils.now_datetime = datetime.datetime.now
oauth = types.ModuleType('frappe.utils.oauth')
for name in ['get_oauth2_authorize_url', 'get_oauth2_flow', 'get_oauth_keys', 'get_oauth2_providers',
             'get_redirect_uri', 'login_oauth_user', 'consume_oauth_state', 'create_oauth_state']:
    setattr(oauth, name, lambda *a, **k: None)
sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.oauth': oauth})


class FakeDB:
    def __init__(self):
        self.users, self.tokens = {}, {}

    def get_value(self, doctype, name, fields, as_dict=False):
        if doctype == 'User':
            return self.users.get(name)
        if doctype == 'OAuth Client':
            found = getattr(self, 'clients', {}).get(name)
            if isinstance(found, Exception):
                raise found
            return found
        if isinstance(name, dict):  # filters, as Frappe takes them (RT-1: the pair of a refresh token)
            name = next((n for n, t in self.tokens.items() if all(t.get(k) == v for k, v in name.items())), None)
        token = self.tokens.get(name)
        if token is None:
            return None
        return Bag({f: token[f] for f in fields}) if as_dict else token[fields]

    def set_value(self, doctype, name, field, value, update_modified=True):
        if isinstance(name, dict):  # filters, as Frappe takes them
            for token in self.tokens.values():
                if all(token.get(k) == v for k, v in name.items()):
                    token[field] = value
            return
        self.tokens[name][field] = value

    def commit(self):
        self.commits = getattr(self, 'commits', 0) + 1

    def exists(self, doctype, name=None):
        return name not in getattr(self, 'gone', ())  # RT-1: an OAuth Client record that was deleted


def get_all(doctype, filters, pluck):
    allowed = filters['client']
    if isinstance(allowed, str):  # one client (RT-1)
        allowed = ('in', [allowed])
    op, allowed = allowed
    assert op == 'in'
    return [n for n, t in frappe.db.tokens.items() if t['client'] in allowed and t['status'] == filters['status']
            and filters.get('user', t['user']) == t['user']]


frappe.get_all = get_all
frappe.get_request_header = lambda name, default='': frappe.local.headers.get(name, default)

APP = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP.parents[1]))  # the repository, so the file also runs as a script
from erpnext_drive_integrations.portal import mobile, sso  # noqa: E402

SECOND, HOV, OTHER = 'second-client', 'onboarding-client', 'other-client'
TOKEN_PATH = '/api/method/frappe.integrations.oauth2.get_token'
AUTHORIZE_PATH = '/api/method/frappe.integrations.oauth2.authorize'


class TestIdentityOrigin(unittest.TestCase):
    origin = 'https://test-sso.example.com'
    issuer = origin + '/application/o/test-erpnext/'

    def test_only_test_copies_can_use_a_different_identity_origin(self):
        for flag in (False, True):
            frappe.conf = Bag(cloud_test_copy=flag, cloud_test_identity_origin=self.origin,
                              cloud_oidc_issuer=self.issuer)
            if flag:
                self.assertEqual(sso.issuer(), self.issuer)
            else:
                with self.assertRaises(frappe.AuthenticationError):
                    sso.issuer()

    def test_isolated_logout_uses_the_test_issuer(self):
        frappe.conf = Bag(cloud_test_copy=True, cloud_test_identity_origin=self.origin,
                          cloud_oidc_issuer=self.issuer)
        frappe.session = Bag(user='Guest')
        class Redirected(Exception):
            pass
        with mock.patch.object(sso, 'browser_id', return_value=None), mock.patch.object(sso, 'cookie'), \
             mock.patch.object(sso, 'redirect', side_effect=Redirected) as redirect:
            with self.assertRaises(Redirected):
                sso.finish_logout()
            redirect.assert_called_once_with(self.issuer + 'end-session/')

    def test_test_issuer_must_match_the_configured_origin(self):
        frappe.conf = Bag(cloud_test_copy=True, cloud_test_identity_origin=self.origin,
                          cloud_oidc_issuer='https://other.example.com/application/o/test-erpnext/')
        with self.assertRaises(frappe.AuthenticationError):
            sso.issuer()


class MobileBindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        sso.STATE_PATH = self.tmp.name + '/state.sqlite3'
        frappe.conf = Bag(cloud_native_mobile_enabled=1, cloud_native_mobile_clients=[HOV, SECOND])
        frappe.local = Bag(site='erp.internal', headers={})
        frappe.session = Bag(user='Guest', sid='Guest')
        frappe.form_dict = Bag()
        frappe.db = FakeDB()
        frappe.db.users['user-a'] = 1
        mobile.init_state()
        self.add_browser()

    def tearDown(self):
        self.tmp.cleanup()

    # ---- helpers ---------------------------------------------------------------------------
    def add_browser(self, bid='browser-a', user='user-a', sid='sid-a'):
        with sso.registry() as db:
            db.execute('INSERT INTO browsers(id,user,revoked,created) VALUES(?,?,0,?)', (bid, user, int(time.time())))
            db.execute('INSERT INTO sessions(site,hash,browser,oidc_sid,user,created) VALUES(?,?,?,?,?,?)',
                       ('erp.internal', sso.digest(sid), bid, 'oidc-' + bid, user, int(time.time())))

    def authorize(self, client, code='code-1', method='S256'):
        """The browser (Authentik passkey session) approves an OAuth code for `client`."""
        frappe.session = Bag(user='user-a', sid='sid-a')
        mobile.code_created(Bag(client=client, user='user-a', authorization_code=code,
                                code_challenge='challenge', code_challenge_method=method))

    def exchange(self, client, code='code-1', access='at-1', refresh='rt-1'):
        """The app swaps the code for tokens; Frappe inserts the OAuth Bearer Token."""
        frappe.form_dict = Bag(grant_type='authorization_code', code=code)
        mobile.token_created(Bag(client=client, user='user-a', access_token=access, refresh_token=refresh))
        self.store_token(access, client, refresh=refresh)

    def store_token(self, access, client, minutes=60, refresh=None):
        frappe.db.tokens[access] = Bag(user='user-a', client=client, status='Active', refresh_token=refresh, expires_in=3600,
                                       expiration_time=datetime.datetime.now() + datetime.timedelta(minutes=minutes))

    def call_api(self, access='at-1'):
        """A request from the app through the Traefik forward-auth check."""
        frappe.session = Bag(user='user-a', sid='token-session')
        frappe.local.headers = {'Authorization': 'Bearer ' + access}
        frappe.local.response = {}
        return mobile.check_access()

    def sign_in(self, client):
        self.authorize(client)
        self.exchange(client)

    def assertRefused(self, fn, *args):
        with self.assertRaises(frappe.AuthenticationError):
            fn(*args)

    # ---- the sign-in subject of a session (P141 review: the owner is bound to it) ---------------
    def test_a_session_knows_its_sign_in_subject_and_a_password_session_has_none(self):
        frappe.conf.cloud_sso_enforced = 1
        with sso.registry() as db:
            db.execute('INSERT INTO browsers(id,user,revoked,created) VALUES(?,?,0,?)', ('browser-o', 'owner-a', int(time.time())))
            db.execute('INSERT INTO sessions(site,hash,browser,oidc_sid,user,created,sub) VALUES(?,?,?,?,?,?,?)',
                       ('erp.internal', sso.digest('sid-o'), 'browser-o', 'oidc-o', 'owner-a', int(time.time()), 'sub-1'))
        frappe.session = Bag(user='owner-a', sid='sid-o')
        self.assertEqual(sso.session_subject(), 'sub-1')
        frappe.session = Bag(user='owner-a', sid='password-session')  # no record: not made by a verified sign-in
        self.assertIsNone(sso.session_subject())
        frappe.session = Bag(user='user-a', sid='sid-a')  # a session from before the column: no subject
        self.assertIsNone(sso.session_subject())
        frappe.session = Bag(user='someone-else', sid='sid-o')  # the record names another user
        self.assertIsNone(sso.session_subject())
        frappe.conf.cloud_sso_enforced = 0
        frappe.session = Bag(user='owner-a', sid='sid-o')
        self.assertIsNone(sso.session_subject())

    # ---- approved apps work --------------------------------------------------------------------
    def test_old_switch_name_still_works_until_the_site_config_is_renamed(self):
        frappe.conf.pop('cloud_native_mobile_enabled')
        frappe.conf.cloud_raven_mobile_enabled = 1
        self.sign_in(HOV)
        self.assertEqual(self.call_api(), {'authorized': True})

    def test_new_switch_wins_over_the_old_name(self):
        frappe.conf.cloud_raven_mobile_enabled = 1
        frappe.conf.cloud_native_mobile_enabled = 0
        self.assertEqual(mobile.clients(), frozenset())

    def test_the_removed_raven_client_setting_approves_nothing(self):
        frappe.conf.cloud_raven_mobile_client = 'raven-client'
        self.assertEqual(mobile.clients(), frozenset({HOV, SECOND}))

    def test_onboarding_app_signs_in(self):
        self.sign_in(HOV)
        self.assertEqual(self.call_api(), {'authorized': True})

    def test_onboarding_refused_before_it_is_added_to_config(self):
        frappe.conf.pop('cloud_native_mobile_clients')
        self.authorize(HOV)  # ignored: not an approved native app
        with sso.registry() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM mobile_codes').fetchone())
        self.store_token('at-1', HOV)
        self.assertRefused(self.call_api)

    def test_config_given_as_single_string(self):
        frappe.conf.cloud_native_mobile_clients = HOV
        self.sign_in(HOV)
        self.assertEqual(self.call_api(), {'authorized': True})

    # ---- unknown apps and switch ---------------------------------------------------------------
    def test_unknown_client_ignored_by_hooks_and_refused_at_gateway(self):
        self.authorize(OTHER)
        frappe.form_dict = Bag(grant_type='authorization_code', code='code-1')
        mobile.token_created(Bag(client=OTHER, user='user-a', access_token='at-1', refresh_token=None))
        self.store_token('at-1', OTHER)
        self.assertRefused(self.call_api)

    def test_master_switch_off_refuses_every_app(self):
        self.sign_in(HOV)
        frappe.conf.cloud_native_mobile_enabled = 0
        self.assertRefused(self.call_api)

    # ---- sign-in rules -------------------------------------------------------------------------
    def test_pkce_s256_required(self):
        self.assertRefused(self.authorize, HOV, 'code-1', 'plain')

    def test_a_code_without_any_challenge_is_refused(self):
        # Frappe 16.60.2 saves no challenge when none is sent, and then redeems the code without a verifier; our hook
        # is what requires PKCE for our app clients.
        frappe.session = Bag(user='user-a', sid='sid-a')
        for challenge, method in ((None, None), ('', 'S256'), ('challenge', None), ('challenge', '')):
            self.assertRefused(mobile.code_created, Bag(client=HOV, user='user-a', authorization_code='c',
                                                        code_challenge=challenge, code_challenge_method=method))
        # The same session with S256 is accepted, so the refusals above are the PKCE rule's, not the session's.
        mobile.code_created(Bag(client=HOV, user='user-a', authorization_code='c', code_challenge='challenge',
                                code_challenge_method='S256'))

    def test_a_client_our_code_made_needs_s256_whatever_the_site_config_lists(self):
        # P141 review: the rule must not switch off when the site config stops listing the client.
        from erpnext_drive_integrations.portal import native_app
        frappe.session = Bag(user='user-a', sid='sid-a')
        frappe.db.clients = {'madebyus01': native_app.SOFTWARE_ID, 'someoneelse': 'other.software'}
        unlisted = lambda client, method: mobile.code_created(Bag(  # noqa: E731
            client=client, user='user-a', authorization_code='c', code_challenge='x' if method else None,
            code_challenge_method=method))
        self.assertRefused(unlisted, 'madebyus01', None)
        self.assertRefused(unlisted, 'madebyus01', 'plain')
        unlisted('madebyus01', 'S256')  # S256 passes; an unlisted client needs no app session
        unlisted('someoneelse', None)  # another tool's client is not ours to judge
        frappe.db.clients['broken'] = RuntimeError('no database')
        self.assertRefused(unlisted, 'broken', None)  # cannot tell: fails closed

    def test_fresh_passkey_session_required(self):
        frappe.session = Bag(user='user-a', sid='no-such-session')
        self.assertRefused(mobile.code_created, Bag(client=HOV, user='user-a', authorization_code='c',
                                                    code_challenge='x', code_challenge_method='S256'))

    def test_code_for_one_app_cannot_mint_tokens_for_another(self):
        self.authorize(HOV)
        self.assertRefused(self.exchange, SECOND)

    def test_expired_code_refused(self):
        self.authorize(HOV)
        with sso.registry() as db:
            db.execute('UPDATE mobile_codes SET created=created-601')
        self.assertRefused(self.exchange, HOV)

    def test_refresh_grant_stays_with_its_app(self):
        self.sign_in(HOV)
        frappe.form_dict = Bag(grant_type='refresh_token', refresh_token='rt-1')
        self.assertRefused(mobile.token_created,
                           Bag(client=SECOND, user='user-a', access_token='at-2', refresh_token='rt-2'))
        mobile.token_created(Bag(client=HOV, user='user-a', access_token='at-3', refresh_token='rt-3'))
        self.store_token('at-3', HOV)
        self.assertEqual(self.call_api('at-3'), {'authorized': True})

    # ---- token checks at the gateway ------------------------------------------------------------
    def test_token_client_must_match_binding(self):
        self.sign_in(HOV)
        frappe.db.tokens['at-1']['client'] = SECOND  # both approved, but the binding says HOV
        self.assertRefused(self.call_api)

    def test_expired_or_revoked_token_refused(self):
        self.sign_in(HOV)
        frappe.db.tokens['at-1']['expiration_time'] = datetime.datetime.now() - datetime.timedelta(seconds=1)
        self.assertRefused(self.call_api)
        self.store_token('at-1', HOV)
        frappe.db.tokens['at-1']['status'] = 'Revoked'
        self.assertRefused(self.call_api)

    def test_token_of_another_user_refused(self):
        self.sign_in(HOV)
        frappe.db.tokens['at-1']['user'] = 'user-b'
        self.assertRefused(self.call_api)

    def test_missing_or_bad_header_refused(self):
        frappe.session = Bag(user='user-a', sid='x')
        for header in ['', 'Basic abc', 'Bearer', 'Bearer ' + 'a' * 4097]:
            frappe.local.headers = {'Authorization': header}
            self.assertRefused(mobile.check_access)

    def test_disabled_user_refused(self):
        self.sign_in(HOV)
        frappe.db.users['user-a'] = 0
        self.assertRefused(self.call_api)

    # ---- logout on the web ends app access (shared logout) ------------------------------------
    def test_web_logout_revokes_app_and_cleanup_revokes_token(self):
        self.sign_in(HOV)
        self.store_token('at-second', SECOND)  # unbound token: cleanup must leave it alone
        with sso.registry() as db:
            db.execute("UPDATE browsers SET revoked=1 WHERE id='browser-a'")
        self.assertRefused(self.call_api)
        mobile.cleanup()
        self.assertEqual(frappe.db.tokens['at-1']['status'], 'Revoked')
        self.assertEqual(frappe.db.tokens['at-second']['status'], 'Active')

    def test_authentik_logout_revokes_app(self):
        self.sign_in(HOV)
        with sso.registry() as db:
            db.execute("INSERT INTO revoked_oidc VALUES('oidc-browser-a',?)", (int(time.time()),))
        self.assertRefused(self.call_api)

    # ---- auth hook only touches approved apps -------------------------------------------------
    def test_validate_hook_only_checks_approved_apps(self):
        self.store_token('at-other', OTHER)
        frappe.session = Bag(user='user-a', sid='x')
        frappe.local.headers = {'Authorization': 'Bearer at-other'}
        with mock.patch.object(mobile, 'checked_token', wraps=mobile.checked_token) as checked:
            mobile.validate()  # other OAuth clients: untouched, as before
            checked.assert_not_called()
            self.sign_in(HOV)
            frappe.session = Bag(user='user-a', sid='x')
            frappe.local.headers = {'Authorization': 'Bearer at-1'}
            # Real module imports only: a leftover import of a removed function made every
            # native Bearer request fail with ImportError (500) once native sign-in was on.
            mobile.validate()
            checked.assert_called_once()


class MaximumSignInAge(unittest.TestCase):
    """P134 (owner, 1 December 2026): a native sign-in ends when it is older than the owner's maximum age, counted
    from the sign-in in the browser, not from the last refresh; the refresh is refused and the pair revoked."""
    for _name in ('setUp', 'tearDown', 'add_browser', 'authorize', 'exchange', 'store_token', 'call_api', 'sign_in',
                  'assertRefused'):
        locals()[_name] = getattr(MobileBindingTests, _name)
    del _name

    def setting(self, days):
        frappe.get_cached_doc = lambda doctype: Bag(max_sign_in_days=days) if doctype == mobile.SIGN_IN_SETTINGS \
            else (_ for _ in ()).throw(AssertionError(doctype))

    def age(self, days):
        """Move the sign-in `days` into the past (every token of it carries the sign-in's time)."""
        with sso.registry() as db:
            db.execute('UPDATE mobile_tokens SET signed_in=signed_in-?', (int(days * mobile.DAY),))

    def refresh(self, refresh='rt-1', access='at-2', new_refresh='rt-2'):
        """The app's refresh: the before_request check first, then Frappe inserts the new token."""
        frappe.request = Bag(path=TOKEN_PATH, method='POST')
        frappe.form_dict = Bag(grant_type='refresh_token', refresh_token=refresh)
        frappe.local.response = {}
        mobile.refuse_expired_refresh()
        mobile.token_created(Bag(client=HOV, user='user-a', access_token=access, refresh_token=new_refresh))
        self.store_token(access, HOV, refresh=new_refresh)

    def signed_in(self, access):
        with sso.registry() as db:
            return db.execute('SELECT signed_in FROM mobile_tokens WHERE hash=?', (mobile.digest(access),)).fetchone()[0]

    def test_within_the_age_a_refresh_works_and_keeps_the_time_of_the_sign_in(self):
        self.setting(30)
        self.sign_in(HOV)
        first = self.signed_in('at-1')
        self.age(29)
        self.refresh()
        self.assertEqual(self.signed_in('at-2'), first - 29 * mobile.DAY, 'counted from the sign-in, not the refresh')
        self.refresh('rt-2', 'at-3', 'rt-3')
        self.assertEqual(self.signed_in('at-3'), first - 29 * mobile.DAY)
        self.assertEqual(self.call_api('at-3'), {'authorized': True})

    def test_past_the_age_the_refresh_is_refused_with_a_code_and_the_pair_revoked(self):
        self.setting(30)
        self.sign_in(HOV)
        self.age(31)
        frappe.db.commits = 0
        with self.assertRaises(frappe.AuthenticationError) as refused:
            self.refresh()
        self.assertEqual(frappe.local.response['code'], 'sign_in_expired')
        self.assertIn('older than 30 days', str(refused.exception))
        self.assertEqual(frappe.db.tokens['at-1']['status'], 'Revoked', 'revoked on the server, not left to expire')
        self.assertEqual(frappe.db.commits, 1, 'kept although the request is refused')
        self.assertNotIn('at-2', frappe.db.tokens, 'no new token')
        self.assertRefused(self.call_api, 'at-1')

    def test_without_the_before_request_check_the_token_hook_still_refuses(self):
        self.setting(30)
        self.sign_in(HOV)
        self.age(31)
        frappe.form_dict = Bag(grant_type='refresh_token', refresh_token='rt-1')
        self.assertRefused(mobile.token_created, Bag(client=HOV, user='user-a', access_token='at-2', refresh_token='rt-2'))

    def test_a_change_of_the_setting_applies_to_existing_sign_ins(self):
        self.setting(30)
        self.sign_in(HOV)
        self.store_token('at-other', SECOND)  # not bound to this sign-in: left alone
        self.age(10)
        self.assertEqual(self.call_api(), {'authorized': True})
        self.setting(7)
        self.assertRefused(self.call_api)
        mobile.cleanup()
        self.assertEqual(frappe.db.tokens['at-1']['status'], 'Revoked', 'every token of that sign-in, within a minute')
        self.assertEqual(frappe.db.tokens['at-other']['status'], 'Active')
        self.setting(90)
        self.assertEqual(mobile.max_sign_in_days(), 90)

    def test_other_requests_and_other_grants_are_not_touched(self):
        self.setting(1)
        self.sign_in(HOV)
        self.age(5)
        for request, form in ((Bag(path='/api/method/x', method='POST'), Bag(grant_type='refresh_token', refresh_token='rt-1')),
                              (Bag(path=TOKEN_PATH, method='POST'), Bag(grant_type='authorization_code', code='c')),
                              (Bag(path=TOKEN_PATH, method='POST'), Bag(grant_type='refresh_token', refresh_token='unknown'))):
            frappe.request, frappe.form_dict = request, form
            mobile.refuse_expired_refresh()
        self.assertEqual(frappe.db.tokens['at-1']['status'], 'Active')

    def test_the_default_and_a_bad_stored_value(self):
        frappe.get_cached_doc = lambda doctype: (_ for _ in ()).throw(Exception('no such record type yet'))
        self.assertEqual(mobile.max_sign_in_days(), 30)
        logged = []
        frappe.log_error = lambda message, title=None: logged.append(message)
        for stored in (None, 0, 500):
            self.setting(stored)
            self.assertEqual(mobile.max_sign_in_days(), 30)
        self.assertEqual(len(logged), 1, 'an out-of-range value is logged, never used')

    def test_the_range_is_refused_on_save(self):
        document = types.ModuleType('frappe.model.document')
        document.Document = type('Document', (), {})
        model = types.ModuleType('frappe.model')
        sys.modules.update({'frappe.model': model, 'frappe.model.document': document})
        frappe.throw = lambda message, exc=None: (_ for _ in ()).throw(ValueError(message))
        from erpnext_drive_integrations.mobile_push.doctype.native_sign_in_settings import native_sign_in_settings
        settings = native_sign_in_settings.NativeSigninSettings()
        for wrong in (0, 91, -1, 'x', '', 1.5, True, None):
            settings.max_sign_in_days = wrong
            with self.assertRaises(ValueError, msg=wrong):
                settings.validate()
        for right, kept in ((1, 1), (90, 90), ('45', 45), (30.0, 30)):
            settings.max_sign_in_days = right
            settings.validate()
            self.assertEqual(settings.max_sign_in_days, kept)
        # TR-1: the trace's keep time (1 to 30 days).
        self.assertEqual(settings.trace_keep_days, 14, 'unset: the default')
        for field, wrong, right in (('trace_keep_days', (31, -1, 'x', 1.5, True), (1, 30, '7')),):
            for value in wrong:
                setattr(settings, field, value)
                with self.assertRaises(ValueError, msg=(field, value)):
                    settings.validate()
            for value in right:
                setattr(settings, field, value)
                settings.validate()
                self.assertEqual(getattr(settings, field), int(value))

    def test_the_setting_is_the_owners_logged_and_30_days_by_default(self):
        import json
        path = pathlib.Path(__file__).resolve().parents[2] / 'erpnext_drive_integrations/mobile_push/doctype/native_sign_in_settings/native_sign_in_settings.json'
        definition = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual((definition['name'], definition['issingle'], definition['track_changes']),
                         (mobile.SIGN_IN_SETTINGS, 1, 1))
        self.assertEqual([p['role'] for p in definition['permissions']], ['System Manager'])
        self.assertEqual([(f['fieldname'], f['fieldtype'], f['default']) for f in definition['fields']],
                         [('max_sign_in_days', 'Int', '30'), ('trace_keep_days', 'Int', '14')])
        self.assertEqual((mobile.SIGN_IN_DAYS_DEFAULT, mobile.SIGN_IN_DAYS_MIN, mobile.SIGN_IN_DAYS_MAX), (30, 1, 90))
        from erpnext_drive_integrations.portal import hooks
        self.assertIn('erpnext_drive_integrations.portal.mobile.refuse_expired_refresh', hooks.before_request)

    def test_a_registry_from_before_gets_the_column_and_its_rows_count_from_their_own_time(self):
        with sso.registry() as db:
            db.execute('DROP TABLE mobile_tokens')
            db.execute('''CREATE TABLE mobile_tokens (hash TEXT PRIMARY KEY, refresh_hash TEXT, site TEXT NOT NULL,
                client TEXT NOT NULL, user TEXT NOT NULL, browser TEXT NOT NULL, oidc_sid TEXT NOT NULL,
                created INTEGER NOT NULL)''')
            db.execute('INSERT INTO mobile_tokens VALUES(?,?,?,?,?,?,?,?)',
                       (mobile.digest('old'), None, 'erp.internal', HOV, 'user-a', 'browser-a', 'oidc-browser-a', 123))
        mobile.init_state()
        with sso.registry() as db:
            row = db.execute('SELECT * FROM mobile_tokens WHERE hash=?', (mobile.digest('old'),)).fetchone()
        self.assertIsNone(row['signed_in'])
        self.assertEqual(mobile.signed_in_at(row), 123)


class RenewalGrace(unittest.TestCase):
    """RT-1 (owner, question 18 on #225; the MD's rule "automatic, no human retry"): a refresh token is used once; a
    lost answer is retried by the phone and gets a fresh pair while the lost pair was never used and its access
    token's lifetime has not passed; any other reuse revokes the whole native sign-in with `refresh_reused`; never
    for an ended sign-in; racing renewals never leave two live pairs; tokens from before the rule are closed."""
    for _name in ('setUp', 'tearDown', 'add_browser', 'authorize', 'exchange', 'store_token', 'call_api', 'sign_in',
                  'assertRefused'):
        locals()[_name] = getattr(MobileBindingTests, _name)
    del _name

    def setUp(self):
        MobileBindingTests.setUp(self)
        frappe.get_cached_doc = lambda doctype: Bag(max_sign_in_days=30)
        self.sign_in(HOV)  # at-1 / rt-1

    def guard(self, refresh):
        """One renewal request's before_request checks; answers its note for token_created."""
        frappe.request = Bag(path=TOKEN_PATH, method='POST')
        frappe.form_dict = Bag(grant_type='refresh_token', refresh_token=refresh)
        frappe.local.response, frappe.local.cloud_renewal = {}, None
        mobile.refuse_expired_refresh()
        mobile.guard_refresh()
        return frappe.local.cloud_renewal

    def mint(self, refresh, access, new_refresh, note):
        """Frappe's own rule (the old pair must be Active), then its insert and our after_insert hook."""
        assert frappe.db.get_value('OAuth Bearer Token', {'refresh_token': refresh}, 'status') == 'Active'
        frappe.form_dict = Bag(grant_type='refresh_token', refresh_token=refresh)
        frappe.local.cloud_renewal, frappe.local.response = note, {}
        mobile.token_created(Bag(client=HOV, user='user-a', access_token=access, refresh_token=new_refresh))
        self.store_token(access, HOV, refresh=new_refresh)

    def refresh(self, refresh, access, new_refresh):
        self.mint(refresh, access, new_refresh, self.guard(refresh))

    def refused(self, code, *args):
        with self.assertRaises(frappe.AuthenticationError):
            self.refresh(*args)
        self.assertEqual(frappe.local.response['code'], code)

    def status(self, *names):
        return [frappe.db.tokens[n]['status'] for n in names]

    def age_first_use(self, refresh, seconds):
        with sso.registry() as db:
            db.execute('UPDATE mobile_tokens SET replaced=replaced-? WHERE refresh_hash=?', (seconds, mobile.digest(refresh)))

    def test_a_lost_answer_is_retried_by_itself_and_the_lost_pair_is_revoked(self):
        self.refresh('rt-1', 'at-2', 'rt-2')  # the answer never reaches the phone
        self.assertEqual(frappe.local.cloud_trace['code'], 'refresh_ok')
        self.refresh('rt-1', 'at-3', 'rt-3')  # the phone sends the old token again
        self.assertEqual(frappe.local.cloud_trace['code'], 'refresh_grace')
        self.assertEqual(self.status('at-2', 'at-3'), ['Revoked', 'Active'])
        self.assertEqual(self.call_api('at-3'), {'authorized': True})
        self.refresh('rt-3', 'at-4', 'rt-4')  # and renews on from the new pair as usual
        self.assertEqual(self.call_api('at-4'), {'authorized': True})

    def test_in_a_tunnel_every_lost_answer_is_retried(self):
        self.refresh('rt-1', 'at-2', 'rt-2')
        self.refresh('rt-1', 'at-3', 'rt-3')
        self.refresh('rt-1', 'at-4', 'rt-4')
        self.assertEqual(self.status('at-2', 'at-3', 'at-4'), ['Revoked', 'Revoked', 'Active'])

    def test_a_retry_after_5_minutes_with_the_new_pair_unused_is_granted(self):
        self.refresh('rt-1', 'at-2', 'rt-2')
        self.age_first_use('rt-1', 300)
        self.refresh('rt-1', 'at-3', 'rt-3')
        self.assertEqual(frappe.local.cloud_trace['code'], 'refresh_grace')
        self.assertEqual(self.call_api('at-3'), {'authorized': True})

    def test_a_retry_after_5_minutes_once_the_new_pair_was_used_ends_the_sign_in(self):
        self.refresh('rt-1', 'at-2', 'rt-2')
        self.call_api('at-2')  # the phone got the answer and works with it: the old token again is a copy
        self.age_first_use('rt-1', 300)
        frappe.db.commits = 0
        self.refused('refresh_reused', 'rt-1', 'at-3', 'rt-3')
        self.assertEqual(self.status('at-1', 'at-2'), ['Revoked'] * 2)
        self.assertEqual(frappe.db.commits, 1, 'the revocation is kept although the request is refused')
        self.assertNotIn('at-3', frappe.db.tokens)
        self.assertNotIn('somewhere else', mobile.REUSED_MESSAGE, 'a theft is not the person\'s fault')

    def test_a_retry_after_the_access_tokens_lifetime_ends_the_sign_in(self):
        self.refresh('rt-1', 'at-2', 'rt-2')
        self.age_first_use('rt-1', 3601)
        self.refused('refresh_reused', 'rt-1', 'at-3', 'rt-3')

    def test_a_reuse_after_the_newer_pair_was_renewed_ends_the_sign_in(self):
        self.refresh('rt-1', 'at-2', 'rt-2')
        self.refresh('rt-2', 'at-3', 'rt-3')
        self.refused('refresh_reused', 'rt-1', 'at-4', 'rt-4')
        self.assertEqual(self.status('at-1', 'at-2', 'at-3'), ['Revoked'] * 3)

    def test_the_pair_a_grace_revoked_is_refused_everywhere(self):
        self.refresh('rt-1', 'at-2', 'rt-2')
        self.refresh('rt-1', 'at-3', 'rt-3')
        frappe.db.tokens['at-2']['status'] = 'Active'  # even if Frappe's revocation were lost
        with self.assertRaises(frappe.AuthenticationError):
            self.guard('rt-2')  # the lost answer was read by someone else
        self.assertEqual(frappe.local.response['code'], 'refresh_reused')
        self.assertEqual(self.status('at-1', 'at-2', 'at-3'), ['Revoked'] * 3)

    def test_a_copy_that_won_the_grace_dies_when_the_phone_calls_with_its_pair(self):
        # The review's order: the phone renews (and has not called yet), a copy of the old token wins the grace, the
        # phone then calls with its pair: the whole sign-in ends, the copy's pair with it.
        self.refresh('rt-1', 'at-2', 'rt-2')
        self.refresh('rt-1', 'at-3', 'rt-3')
        self.assertEqual(self.status('at-2', 'at-3'), ['Revoked', 'Active'])
        frappe.db.commits = 0
        with self.assertRaises(frappe.AuthenticationError):
            self.call_api('at-2')
        self.assertEqual(frappe.local.response['code'], 'refresh_reused')
        self.assertEqual(self.status('at-1', 'at-2', 'at-3'), ['Revoked'] * 3)
        self.assertEqual(frappe.db.commits, 1, 'kept although the call is refused')
        self.assertRefused(self.call_api, 'at-3')
        with self.assertRaises(frappe.AuthenticationError):
            self.guard('rt-3')  # nor can the copy renew on
        self.assertEqual(frappe.local.response['code'], 'refresh_reused')

    def frappe_auth(self, access):
        """Frappe 16.63.1's own order (frappe/auth.py validate_auth): validate_oauth signs the token's user in only when
        validate_bearer_token accepts it (not expired, status not Revoked, user enabled), then the auth hooks
        (`mobile.validate`) run, then a bearer request still Guest is refused."""
        frappe.session = Bag(user='Guest', sid='Guest')
        frappe.local.headers = {'Authorization': 'Bearer ' + access}
        frappe.local.response = {}
        token = frappe.db.tokens.get(access)
        if token and token['status'] != 'Revoked' and token['expiration_time'] > datetime.datetime.now() \
                and frappe.db.users.get(token['user']):
            frappe.session = Bag(user=token['user'], sid='token-session')
        mobile.validate()
        if frappe.session.user in ('', 'Guest'):
            raise frappe.AuthenticationError

    def test_a_revoked_pair_reaches_the_gate_as_a_guest_and_still_ends_the_sign_in(self):
        self.refresh('rt-1', 'at-2', 'rt-2')
        self.refresh('rt-1', 'at-3', 'rt-3')  # the copy's grace: the phone's at-2 is Revoked in Frappe
        frappe.session = Bag(user='Guest', sid='Guest')  # Frappe signed nobody in for it
        frappe.local.headers, frappe.local.response = {'Authorization': 'Bearer at-2'}, {}
        with self.assertRaises(frappe.AuthenticationError):
            mobile.checked_token()
        self.assertEqual(frappe.local.response['code'], 'refresh_reused')
        self.assertEqual(self.status('at-1', 'at-2', 'at-3'), ['Revoked'] * 3)

    def test_in_frappes_real_order_the_phones_revoked_pair_ends_the_copys_pair(self):
        self.refresh('rt-1', 'at-2', 'rt-2')
        self.refresh('rt-1', 'at-3', 'rt-3')
        self.frappe_auth('at-3')  # the copy works for now
        with self.assertRaises(frappe.AuthenticationError):
            self.frappe_auth('at-2')  # the phone's next call
        self.assertEqual(frappe.local.response['code'], 'refresh_reused')
        self.assertEqual(self.status('at-3'), ['Revoked'])
        with self.assertRaises(frappe.AuthenticationError):
            self.frappe_auth('at-3')

    def test_at_the_gate_an_unknown_token_or_another_clients_token_ends_and_commits_nothing(self):
        self.store_token('at-x', OTHER, refresh='rt-x')  # another OAuth client's token, Active
        self.store_token('at-y', OTHER, refresh='rt-y')
        frappe.db.tokens['at-y']['status'] = 'Revoked'  # and one Frappe refuses
        frappe.db.commits = 0
        for access in ('no-such-token', 'at-y'):
            with self.assertRaises(frappe.AuthenticationError):  # Frappe's own refusal of a Guest bearer
                self.frappe_auth(access)
            self.assertNotIn('code', frappe.local.response)
        self.frappe_auth('at-x')  # another client's valid token: Frappe alone decides, as before
        self.assertEqual(frappe.session.user, 'user-a')
        self.assertEqual(self.status('at-1', 'at-x', 'at-y'), ['Active', 'Active', 'Revoked'])
        self.assertEqual(frappe.db.commits, 0, 'nothing committed')

    def test_the_first_use_check_and_its_insert_are_one_transaction(self):
        # A grace is given (another connection holds the write lock) while the first use's pair is being written:
        # the insert waits for it, then sees the grace and fails with `refresh_raced`; no second pair exists.
        import sqlite3, threading
        note = self.guard('rt-1')
        other = sqlite3.connect(sso.STATE_PATH, timeout=10, isolation_level=None)
        other.execute('BEGIN IMMEDIATE')
        outcome = []

        def first_use():
            try:
                self.mint('rt-1', 'at-2', 'rt-2', note)
                outcome.append('inserted')
            except frappe.AuthenticationError:
                outcome.append(frappe.local.response.get('code'))
        worker = threading.Thread(target=first_use)
        worker.start()
        time.sleep(0.3)
        self.assertEqual(outcome, [], 'the insert waits for the lock')
        other.execute('UPDATE mobile_tokens SET reuses=1 WHERE refresh_hash=?', (mobile.digest('rt-1'),))
        other.execute('COMMIT')
        other.close()
        worker.join(15)
        self.assertEqual(outcome, ['refresh_raced'])
        with sso.registry() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM mobile_tokens WHERE hash=?', (mobile.digest('at-2'),)).fetchone())

    def test_a_reuse_ends_the_whole_native_sign_in_and_nothing_else(self):
        self.exchange(HOV, code='code-1', access='at-b', refresh='rt-b')  # a second pair of the same sign-in
        self.add_browser('browser-b', sid='sid-b')
        frappe.session = Bag(user='user-a', sid='sid-b')
        mobile.code_created(Bag(client=HOV, user='user-a', authorization_code='code-b', code_challenge='c',
                                code_challenge_method='S256'))
        self.exchange(HOV, code='code-b', access='at-o', refresh='rt-o')  # another browser sign-in: untouched
        self.refresh('rt-1', 'at-2', 'rt-2')
        self.call_api('at-2')
        self.refused('refresh_reused', 'rt-1', 'at-3', 'rt-3')
        self.assertEqual(self.status('at-1', 'at-2', 'at-b', 'at-o'), ['Revoked', 'Revoked', 'Revoked', 'Active'])

    def test_racing_renewals_never_leave_two_live_pairs(self):
        # The review's order: A claims the first use, B (the phone's retry) gets the grace before A's pair exists,
        # B's pair is written, then A's.
        first = self.guard('rt-1')
        grace = self.guard('rt-1')
        self.assertEqual((first, grace), ('first', 'grace'))
        self.mint('rt-1', 'at-3', 'rt-3', grace)
        with self.assertRaises(frappe.AuthenticationError):  # Frappe's insert of A's pair is rolled back
            self.mint('rt-1', 'at-2', 'rt-2', first)
        self.assertEqual(frappe.local.response['code'], 'refresh_raced')
        frappe.db.tokens.pop('at-2', None)
        self.refresh('rt-3', 'at-5', 'rt-5')
        self.assertEqual(self.call_api('at-5'), {'authorized': True})
        with sso.registry() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM mobile_tokens WHERE hash=?', (mobile.digest('at-2'),)).fetchone())
        # The other order: A's pair first, then B's grace pair, which revokes A's.
        self.refresh('rt-5', 'at-6', 'rt-6')
        self.refresh('rt-5', 'at-7', 'rt-7')
        self.assertEqual(self.status('at-6', 'at-7'), ['Revoked', 'Active'])

    def test_never_for_a_disabled_person_an_ended_sign_in_or_a_revoked_pair(self):
        for number, end in enumerate(('disabled', 'signed_out', 'revoked')):
            if number:  # a fresh sign-in for each
                self.tearDown()
                self.setUp()
            self.refresh('rt-1', 'at-2', 'rt-2')
            if end == 'disabled':
                frappe.db.users['user-a'] = 0
            elif end == 'signed_out':
                with sso.registry() as db:
                    db.execute("UPDATE browsers SET revoked=1")
            else:  # the phone's tokens were ended (kill switch, key erased, ended sessions)
                mobile.end_tokens('user-a')
            self.refused('sign_in_ended', 'rt-1', 'at-3', 'rt-3')
            self.assertEqual(self.status('at-1', 'at-2'), ['Revoked'] * 2, end)

    def test_a_client_left_out_of_the_config_is_refused_without_ending_any_sign_in(self):
        self.refresh('rt-1', 'at-2', 'rt-2')
        frappe.conf.cloud_native_mobile_clients = [SECOND]
        self.refused('client_revoked', 'rt-2', 'at-3', 'rt-3')
        self.assertEqual(self.status('at-1', 'at-2'), ['Active'] * 2, 'a configuration mistake signs nobody out')
        frappe.conf.cloud_native_mobile_clients = [HOV, SECOND]
        self.refresh('rt-2', 'at-3', 'rt-3')  # put back: the phone goes on
        self.assertEqual(frappe.local.cloud_trace['code'], 'refresh_ok')
        frappe.conf.cloud_native_mobile_clients = [SECOND]
        frappe.db.gone = {HOV}  # the client record itself was deleted: its sign-ins end
        self.refused('client_revoked', 'rt-3', 'at-4', 'rt-4')
        self.assertEqual(self.status('at-1', 'at-2', 'at-3'), ['Revoked'] * 3)

    def test_tokens_from_before_the_rule_are_closed_by_the_patch(self):
        # A sign-in renewed before the rule: Frappe left every older pair Active and the rows are unlinked.
        self.refresh('rt-1', 'at-2', 'rt-2')
        self.refresh('rt-2', 'at-3', 'rt-3')
        with sso.registry() as db:
            db.execute('UPDATE mobile_tokens SET replaced=NULL, reuses=NULL, parent=NULL, used=NULL')
            db.execute('UPDATE mobile_tokens SET created=created-? WHERE hash=?', (20, mobile.digest('at-1')))
            db.execute('UPDATE mobile_tokens SET created=created-? WHERE hash=?', (10, mobile.digest('at-2')))
        frappe.db.tokens['at-1']['status'] = frappe.db.tokens['at-2']['status'] = 'Active'
        self.store_token('at-x', OTHER, refresh='rt-x')  # another tool's token: untouched
        from erpnext_drive_integrations.mobile_push.patches import native_sign_in_chains
        native_sign_in_chains.execute()
        self.assertEqual(self.status('at-1', 'at-2', 'at-3', 'at-x'), ['Revoked', 'Revoked', 'Active', 'Active'])
        self.refresh('rt-3', 'at-4', 'rt-4')  # the phone's own newest pair renews as usual
        self.assertEqual(frappe.local.cloud_trace['code'], 'refresh_ok')
        with self.assertRaises(frappe.AuthenticationError):
            self.guard('rt-1')  # an old one never counts as a fresh first use
        self.assertEqual(frappe.local.response['code'], 'refresh_reused')
        listed = (pathlib.Path(__file__).resolve().parents[2] / 'erpnext_drive_integrations/patches.txt').read_text()
        self.assertIn('erpnext_drive_integrations.mobile_push.patches.native_sign_in_chains',
                      listed.split('[post_model_sync]')[1])

    def test_other_clients_tokens_and_grants_are_not_touched(self):
        self.store_token('at-x', OTHER, refresh='rt-x')  # not in our registry
        for form in (Bag(grant_type='refresh_token', refresh_token='rt-x'), Bag(grant_type='authorization_code', code='c')):
            frappe.request, frappe.form_dict = Bag(path=TOKEN_PATH, method='POST'), form
            mobile.guard_refresh()
            mobile.guard_refresh()
        frappe.request, frappe.form_dict = Bag(path='/api/method/x', method='POST'), Bag(grant_type='refresh_token',
                                                                                          refresh_token='rt-1')
        mobile.guard_refresh()
        mobile.guard_refresh()
        self.assertEqual(self.status('at-1', 'at-x'), ['Active', 'Active'])

    def test_the_guard_runs_after_the_age_check(self):
        from erpnext_drive_integrations.portal import hooks
        order = hooks.before_request
        self.assertLess(order.index('erpnext_drive_integrations.portal.mobile.refuse_expired_refresh'),
                        order.index('erpnext_drive_integrations.portal.mobile.guard_refresh'))


class AgeFromThePasskey(unittest.TestCase):
    """Review of #217: the age counts from the browser's passkey sign-in, not from the app's authorization (which
    "Skip Authorization" makes silent); a too old browser sign-in gives no code; the registry's new columns cannot
    fail a request; every /api/ form of the token endpoint is checked."""
    for _name in ('setUp', 'tearDown', 'add_browser', 'authorize', 'exchange', 'store_token', 'call_api', 'sign_in',
                  'assertRefused'):
        locals()[_name] = getattr(MobileBindingTests, _name)
    del _name
    setting = MaximumSignInAge.setting
    signed_in = MaximumSignInAge.signed_in

    def age_browser_session(self, days):
        with sso.registry() as db:
            db.execute('UPDATE sessions SET created=created-?', (int(days * mobile.DAY),))
            return db.execute('SELECT created FROM sessions').fetchone()[0]

    def test_a_fresh_authorization_does_not_restart_the_age(self):
        self.setting(30)
        passkey = self.age_browser_session(20)
        self.sign_in(HOV)  # authorized now, silently, from a 20-day-old browser sign-in
        self.assertEqual(self.signed_in('at-1'), passkey, 'counted from the passkey, not from the authorization')
        with sso.registry() as db:
            self.assertEqual(db.execute('SELECT signed_in FROM mobile_codes').fetchone()[0], passkey)

    def test_a_browser_sign_in_older_than_the_age_gives_no_code(self):
        self.setting(7)
        self.age_browser_session(8)
        frappe.local.response = {}
        self.assertRefused(self.authorize, HOV)
        self.assertEqual(frappe.local.response['code'], 'sign_in_expired')
        with sso.registry() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM mobile_codes').fetchone())

    def test_a_stale_browser_sign_in_is_sent_to_the_passkey_before_the_code(self):
        self.setting(7)
        self.age_browser_session(8)
        logged_out = []
        frappe.local.login_manager = Bag(logout=lambda: logged_out.append(frappe.flags.cloud_local_clear))
        frappe.flags = Bag()
        frappe.db.commits = 0
        frappe.session = Bag(user='user-a', sid='sid-a')
        frappe.form_dict = Bag(client_id=HOV, response_type='code')
        url = 'https://erp.example.com' + AUTHORIZE_PATH + '?client_id=' + HOV

        class Redirected(Exception):
            pass
        with mock.patch.object(sso, 'redirect', side_effect=Redirected) as redirect:
            for path in (AUTHORIZE_PATH, '/api/v2/method/frappe.integrations.oauth2.authorize'):
                frappe.request = Bag(path=path, method='GET', url=url)
                with self.assertRaises(Redirected):
                    mobile.renew_stale_browser_sign_in()
            redirect.assert_called_with(url)
        self.assertEqual(logged_out, [True, True], 'this site only: the other apps keep their sign-in')
        self.assertEqual(frappe.db.commits, 2)
        # A fresh browser sign-in, another client or another call: nothing happens.
        with sso.registry() as db:
            db.execute('UPDATE sessions SET created=?', (int(time.time()),))
        for request, form in ((Bag(path=AUTHORIZE_PATH, method='GET', url=url), Bag(client_id=HOV)),
                              (Bag(path=AUTHORIZE_PATH, method='GET', url=url), Bag(client_id=OTHER)),
                              (Bag(path='/api/method/x', method='GET', url=url), Bag(client_id=HOV))):
            frappe.request, frappe.form_dict = request, form
            mobile.renew_stale_browser_sign_in()
        self.age_browser_session(8)
        frappe.request, frappe.form_dict = Bag(path=AUTHORIZE_PATH, method='GET', url=url), Bag(client_id=OTHER)
        mobile.renew_stale_browser_sign_in()
        self.assertEqual(len(logged_out), 2)

    def test_every_form_of_the_token_address_is_checked(self):
        self.assertEqual(mobile.method_path('/api/method/a.b'), 'a.b')
        self.assertEqual(mobile.method_path('/api/v1/method/a.b'), 'a.b')
        self.assertEqual(mobile.method_path('/api/v2/method/a.b/'), 'a.b')
        self.assertEqual(mobile.method_path('/api/method/a.b/anything/c.d'), 'a.b', 'Frappe runs the first part')
        self.assertIsNone(mobile.method_path('/api/v2/method/User/a.b'), 'a method of a document type')
        self.assertIsNone(mobile.method_path('/api/resource/User'))
        self.assertIsNone(mobile.method_path('/x/api/method/a.b'))
        self.setting(30)
        for number, path in enumerate(('/api/v1/method/frappe.integrations.oauth2.get_token',
                                       '/api/v2/method/frappe.integrations.oauth2.get_token',
                                       TOKEN_PATH + '/')):
            access, refresh = f'at-v{number}', f'rt-v{number}'
            self.authorize(HOV, code=f'code-{number}')
            self.exchange(HOV, code=f'code-{number}', access=access, refresh=refresh)
            with sso.registry() as db:
                db.execute('UPDATE mobile_tokens SET signed_in=signed_in-? WHERE hash=?',
                           (31 * mobile.DAY, mobile.digest(access)))
            frappe.request = Bag(path=path, method='POST')
            frappe.form_dict = Bag(grant_type='refresh_token', refresh_token=refresh)
            frappe.local.response = {}
            with self.assertRaises(frappe.AuthenticationError, msg=path):
                mobile.refuse_expired_refresh()
            self.assertEqual(frappe.local.response['code'], 'sign_in_expired')
            self.assertEqual(frappe.db.tokens[access]['status'], 'Revoked', path)

    def test_two_workers_adding_a_column_at_once_do_not_fail(self):
        with sso.registry() as db:
            mobile.add_column(db, 'mobile_tokens', 'signed_in INTEGER')  # the column is already there
            mobile.add_column(db, 'mobile_codes', 'signed_in INTEGER')
            with self.assertRaises(sqlite3.OperationalError):
                mobile.add_column(db, 'no_such_table', 'x INTEGER')  # any other error still shows
        mobile.init_state()
        mobile.init_state()
        from erpnext_drive_integrations.portal import hooks
        self.assertIn('erpnext_drive_integrations.portal.mobile.init_state', hooks.after_migrate,
                      'the columns are added at the migrate, before any request needs them')
        self.assertIn('erpnext_drive_integrations.portal.mobile.renew_stale_browser_sign_in', hooks.before_request)


if __name__ == '__main__':
    unittest.main(verbosity=2)
