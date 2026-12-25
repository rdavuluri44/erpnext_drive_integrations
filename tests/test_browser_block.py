"""A person with our Windows client signs in on a computer only there (P198): the real `portal.browser_block`, `portal.sso`
and `private_network.client_renewal` on the fake site of `test_presence_gates`, with the client's real signing key.

These checks fail if the block does anything while it is off or to a person who is not listed; if an ordinary browser of a
listed person gets a session, by its User-Agent, by the page's own word, with another PC's, an old, a used or a foreign
proof; if a phone, a tablet, a thin client or our Windows client is stopped; if one proof signs in twice; if a session from
before the switch goes on, or the phone app is signed out by it; if the list can lock out the last administrator; or if
there is no way back without a browser. Written with AI assistance (Claude).
"""
import contextlib
import datetime
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from erpnext_drive_integrations.portal import browser_block as block, mobile, phone_signout, sso  # noqa: E402
from erpnext_drive_integrations.private_network import client_renewal, once  # noqa: E402

fake, Bag = gates.fake, gates.Bag
KEY = Ed25519PrivateKey.from_private_bytes(b'\x07' * 32)
MKEY, NAME, ORIGIN = 'ab' * 16, 'wc-0a1b2c3d', 'https://erp.example.com'
UUID = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
WINDOWS = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140'
ANDROID = 'Mozilla/5.0 (Linux; Android 16; Pixel) Chrome/140 Mobile'
CALLBACK = '/api/method/frappe.integrations.oauth2_logins.custom/authentik'
APP_TARGET = '/api/method/frappe.integrations.oauth2.authorize?client_id=app&response_type=code'


class Page(Exception):
    def __init__(self, html, status):
        super().__init__(status)
        self.html, self.status = html, status


class Redirected(Exception):
    pass


class Case(gates.Site):
    def setUp(self):
        super().setUp()
        fake.conf = Bag(cloud_sso_enforced=True, host_name=ORIGIN, cloud_native_mobile_enabled=1, cloud_native_mobile_clients=['app'])
        self.people, self.on, self.jar, self.jobs, self.tokens = {'pm@x': ''}, 'yes', {}, [], 0
        self.client = Bag(machine_key=MKEY, node_name=NAME, until='2027-01-24', renew_key=KEY.public_key().public_bytes_raw().hex())
        real_exists, real_get, real_all = fake.db.exists, fake.get_doc, fake.get_all

        def cookie(name, value, **_):
            self.jar[name] = value

        def signed_in(info, provider, state):
            self.tokens += 1
            fake.session = Bag(user=info['email'], sid=f'sid-{self.tokens}')
            sso.on_session_creation(types.SimpleNamespace(user=info['email']))
            fake.flags.cloud_oidc_claims = None
        settings = mock.patch.object(gates.app_settings, 'value', side_effect=lambda key: {'browser_signin_block': self.on}[key])
        for patch in (
                settings, mock.patch.object(sso, 'cookie', side_effect=cookie),
                mock.patch.object(sso, 'login_oauth_user', side_effect=signed_in), mock.patch.object(sso, 'ensure_app_user'),
                mock.patch.object(sso, 'remember_signin_username', create=True), mock.patch.object(sso, 'create_oauth_state', side_effect=lambda to: to),
                mock.patch.object(sso, 'native_client_id', return_value='app'),
                mock.patch.object(sso, 'redirect', side_effect=lambda url: (_ for _ in ()).throw(Redirected(url))),
                mock.patch.object(block, 'answer', side_effect=lambda html, status: (_ for _ in ()).throw(Page(html, status))),
                mock.patch.object(fake, 'enqueue', side_effect=lambda method, **kw: self.jobs.append((method, kw))),
                mock.patch.object(fake.db, 'exists', side_effect=lambda doctype, what=None: (
                    self.client is not None and what in (MKEY, {'person': 'pm@x'})) if doctype == client_renewal.RECORD else real_exists(doctype, what)),
                mock.patch.object(fake, 'get_doc', side_effect=lambda *a, **k: self.client if a[0] == client_renewal.RECORD else real_get(*a, **k)),
                mock.patch.object(fake, 'get_all', side_effect=lambda doctype, **k: (
                    [{'user': u, 'pass_until': p} for u, p in self.people.items()] if doctype == block.LIST else real_all(doctype, **k)))):
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, path, method='GET', agent=WINDOWS, jar=None):
        fake.local.request = fake.request = types.SimpleNamespace(
            path=path, method=method, headers={}, cookies=types.SimpleNamespace(get=lambda k, d='': (self.jar if jar is None else jar).get(k, d)))
        fake.local.headers, fake.local.response, fake.form_dict = {'User-Agent': agent}, {}, Bag()

    def sign_in(self, user='pm@x', agent=WINDOWS, to='/place_holder', sid='o1', **claims):
        """The ERP's callback with a verified ID token."""
        self.ask(CALLBACK, agent=agent)
        fake.session = Bag(user='Guest', sid='Guest')
        fake.flags.clear()
        token = {'sid': sid, 'sub': 'sub-' + user, 'cloud_approved': True, 'unformat_session': UUID, **claims}
        info = {'email': user, 'sub': 'sub-' + user}
        web = types.SimpleNamespace(access_token_response=types.SimpleNamespace(text='{"id_token": "x"}'), get=lambda *a, **k: types.SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: info))
        with mock.patch.object(sso, 'consume_oauth_state', return_value=to), mock.patch.object(sso, 'decode_token', return_value=token), \
                mock.patch.object(sso, 'get_oauth2_flow', return_value=types.SimpleNamespace(get_auth_session=lambda **_: web)), \
                mock.patch.object(sso, 'get_oauth2_providers', return_value={'authentik': {'api_endpoint': 'x'}}):
            sso.callback('code', 'state')
        return self.way()

    def way(self):
        with sso.registry() as db:
            row = db.execute('SELECT way FROM sessions WHERE hash=?', (sso.digest(fake.session.sid),)).fetchone()
        return row and row['way']

    def held(self, **kw):
        with self.assertRaises(Page) as caught:
            self.sign_in(**kw)
        self.assertEqual(fake.session.user, 'Guest')
        return json.loads(re.search(r'const D=(\{.*?\});', caught.exception.html).group(1))['challenge']

    def proof(self, challenge, key=KEY, origin=ORIGIN, mkey=MKEY, name=NAME):
        return {'challenge': challenge, 'machine_key': mkey, 'name': name,
                'signature': key.sign(client_renewal.message(origin, challenge, mkey, name)).hex()}

    def prove(self, **fields):
        jar = dict(self.jar)
        self.ask('/api/method/erpnext_drive_integrations.portal.browser_block.prove', 'POST', jar=jar)
        block.prove(**fields)
        return self.way()

    def open(self, path='/api/method/x', method='POST', agent=WINDOWS):
        """One more request of the session that is open now."""
        self.ask(path, method, agent)
        fake.local.login_manager = types.SimpleNamespace(logout=lambda: setattr(fake, 'session', Bag(user='Guest')))
        sso.before_request()


class AtTheSignIn(Case):
    def test_off_or_not_listed_changes_nothing(self):
        self.on = 'no'
        self.assertEqual(self.sign_in(), 'browser')
        self.on = 'yes'
        self.jar.clear()
        self.assertEqual(self.sign_in(user='hr@x'), 'browser')
        self.jar.clear()
        fake.conf[block.OFF_KEY] = 1                       # the way back, whatever the setting says
        self.assertEqual(self.sign_in(sid='o2'), 'browser')

    def test_a_setting_or_a_list_that_cannot_be_read_stops_nobody(self):
        with mock.patch.object(gates.app_settings, 'value', side_effect=OSError):
            self.assertEqual(self.sign_in(), 'browser')
        fake.cache.data.clear()
        with mock.patch.object(fake, 'get_all', side_effect=OSError):
            self.assertEqual(self.sign_in(sid='o2'), 'browser')

    def test_an_ordinary_browser_gets_the_agreed_text_and_no_session(self):
        with self.assertRaises(Page) as caught:
            self.sign_in()
        self.assertIn('Use ERP Desktop on this PC to sign in. Ask your administrator if you do not have it.', caught.exception.html)
        self.assertNotIn('</head>', caught.exception.html)
        self.assertEqual(fake.session.user, 'Guest')
        with sso.registry() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) c FROM sessions').fetchone()['c'], 0)
        self.ask('/x', 'POST', jar=dict(self.jar))
        block.no_client()
        self.assertEqual([(m, k['user'], k['sessions']) for m, k in self.jobs], [(phone_signout.JOB, 'pm@x', [UUID])])

    def test_phones_tablets_and_thin_clients_are_let_in(self):
        for want, given in (('phone', {'unformat_device': 'phone'}), ('phone', {'unformat_device': 'tablet'}),
                            ('phone', {'unformat_device': 'apple'}), ('thin-client', {'unformat_gate': True}),
                            ('thin-client', {'unformat_gate': True, 'unformat_device': 'qr'}), ('phone-browser', {'agent': ANDROID})):
            with self.subTest(given):
                self.jar.clear()
                self.assertEqual(self.sign_in(**given), want)
                self.open()
                self.assertEqual(fake.session.user, 'pm@x')

    def test_no_other_word_is_the_gate_or_the_client(self):
        for given in ({'unformat_gate': 'true'}, {'unformat_gate': 1}, {'unformat_device': 'qr'}, {'unformat_device': 'Phone'},
                      {'agent': WINDOWS + ' ERPDesktop/1.0'}, {'agent': 'X11; Linux x86_64 cage'}, {'agent': ''}):
            self.held(**given)

    def test_our_windows_client_signs_in(self):
        self.assertEqual(self.prove(**self.proof(self.held())), 'windows-client')
        self.open()
        self.assertEqual(fake.session.user, 'pm@x')
        self.assertEqual(self.jobs, [])

    def test_a_wrong_proof_signs_nobody_in(self):
        other = Ed25519PrivateKey.from_private_bytes(b'\x08' * 32)
        cases = [dict(key=other), dict(origin='https://test.example.com'), dict(mkey='cd' * 16), dict(name='wc-ffffffff')]
        for wrong in cases + [None]:
            with self.subTest(wrong):
                got = self.held()
                fields = self.proof(got, **wrong) if wrong else {'challenge': got}
                with self.assertRaises(Page) as caught:
                    self.prove(**fields)
                self.assertEqual((caught.exception.status, 'wc_not_proven' in caught.exception.html), (403, True))
                self.assertEqual(fake.session.user, 'Guest')
        self.assertEqual(len(self.jobs), 5)

    def test_a_client_the_administrator_ended_or_that_ran_out(self):
        got = self.held()
        self.client.until = '2026-12-01'
        with self.assertRaises(Page):
            self.prove(**self.proof(got))
        got, self.client = self.held(), None
        with self.assertRaises(Page):
            self.prove(**self.proof(got))

    def test_a_proof_is_this_sign_ins_and_used_once(self):
        first, jar = self.held(), dict(self.jar)
        second = self.held()                                   # a second sign-in at the same time, in another window
        theirs, self.jar = dict(self.jar), jar
        with self.assertRaises(fake.AuthenticationError):      # the proof of the one does not open the other
            self.prove(**self.proof(second))
        self.jar = theirs
        self.assertEqual(self.prove(**self.proof(second)), 'windows-client')
        for again, cookies in ((second, theirs), (first, jar), (first, {})):
            self.jar = dict(cookies)
            with self.assertRaises(fake.AuthenticationError):
                self.prove(**self.proof(again))

    def test_two_requests_with_one_proof_make_one_session(self):
        got, keep, results = self.held(), dict(self.jar), []
        gate = threading.Barrier(2)

        def one():
            gate.wait()
            results.append(once.take(block.HELD, keep[block.COOKIE]))
        threads = [threading.Thread(target=one) for _ in range(2)]
        [t.start() for t in threads], [t.join() for t in threads]
        self.assertEqual(sorted(r is None for r in results), [False, True])
        self.assertEqual(next(r for r in results if r)['challenge'], got)

    def test_the_phone_apps_sign_in_can_be_finished_on_a_pc_but_opens_no_desk(self):
        self.assertEqual(self.sign_in(to=APP_TARGET), 'app')
        self.open('/api/method/frappe.integrations.oauth2.authorize', 'GET')
        with self.assertRaises(fake.AuthenticationError):
            self.open('/api/method/x')
        self.assertEqual(fake.local.response['code'], 'browser_signin_blocked')
        with self.assertRaises(Page) as caught:
            self.open('/place_holder', 'GET')
        self.assertIn(block.TEXT, caught.exception.html)
        self.assertEqual(fake.session.user, 'pm@x', 'the app keeps its sign-in')

    def test_a_pass_lets_the_person_in_until_it_ends(self):
        self.people['pm@x'] = '2026-12-02 12:00:00'            # now is 11:00
        self.assertEqual(self.sign_in(), 'browser')
        self.open()
        gates.NOW[0] = datetime.datetime(2026, 12, 2, 12, 1)
        with self.assertRaises(fake.AuthenticationError):
            self.open()
        self.assertEqual(fake.session.user, 'Guest')


class SessionsFromBefore(Case):
    def test_an_unproven_one_ends_and_its_next_sign_in_is_new(self):
        self.on = 'no'
        self.sign_in()
        self.open()
        self.on = 'yes'
        with self.assertRaises(fake.AuthenticationError):
            self.open()
        self.assertEqual(fake.session.user, 'Guest')
        self.assertIsInstance(sso.ended_at(sso.digest(self.jar[sso.BROWSER_COOKIE])), int)

    def test_one_that_was_proven_goes_on(self):
        self.on = 'no'
        self.sign_in()
        got = block.challenge()
        fields = self.proof(got['challenge'])
        self.assertEqual(block.prove_session(**dict(fields, signature='00' * 64)), {'ok': False, 'code': 'wc_not_proven'})
        self.assertEqual(block.prove_session(**fields), {'ok': False, 'code': 'bad_challenge'}, 'used up by the try')
        self.assertEqual(block.prove_session(**self.proof(block.challenge()['challenge'])), {'ok': True})
        self.assertEqual(block.challenge(), {'ok': False, 'code': 'not_needed'})
        self.on = 'yes'
        self.open()
        self.assertEqual(fake.session.user, 'pm@x')

    def test_a_proof_of_one_session_is_none_for_another(self):
        self.on = 'no'
        self.sign_in(sid='o1')
        got = block.challenge()['challenge']
        self.jar.clear()
        self.sign_in(sid='o2')
        self.assertEqual(block.prove_session(**self.proof(got)), {'ok': False, 'code': 'bad_challenge'})

    def test_the_phone_app_is_not_signed_out(self):
        self.on = 'no'
        self.sign_in()
        with sso.registry() as db:
            db.execute('UPDATE sessions SET way=NULL')
            browser = db.execute('SELECT browser FROM sessions').fetchone()['browser']
            db.execute("INSERT INTO mobile_tokens(hash,site,client,user,browser,oidc_sid,created) VALUES('h','site1','app','pm@x',?,'o1',1)", (browser,))
        self.on = 'yes'
        self.open(agent=ANDROID)
        with self.assertRaises(fake.AuthenticationError):
            self.open()
        with sso.registry() as db:
            self.assertEqual(db.execute('SELECT revoked FROM browsers').fetchone()['revoked'], 0)


class OtherWaysToAMethod(Case):
    """Frappe can run a method another way than by the path's last part. These checks fail if a stopped session gets one."""
    HOLE = ('/api/method/frappe.client.get_list/erpnext_drive_integrations.portal.sso.backchannel',
            '/api/method/frappe.client.get_list/erpnext_drive_integrations.portal.sso.finish_logout',
            '/api/v1/method/frappe.client.get_list/x/frappe.integrations.oauth2_logins.custom/authentik',
            '/api/v2/method/X/erpnext_drive_integrations.portal.sso.finish_logout')

    def refused(self, path, form=None, method='POST'):
        self.ask(path, method)
        fake.form_dict.update(form or {})
        fake.local.login_manager = types.SimpleNamespace(logout=lambda: setattr(fake, 'session', Bag(user='Guest')))
        with self.assertRaises((fake.AuthenticationError, Page, Redirected), msg=path):
            sso.before_request()

    def test_cmd_on_an_allowed_path(self):
        self.assertEqual(self.sign_in(to=APP_TARGET), 'app')
        for path in block.APP_PATHS:
            self.refused(path, {'cmd': 'frappe.client.get_list'})
        self.open('/api/method/frappe.integrations.oauth2.authorize', 'GET')

    def test_a_path_that_only_ends_like_an_open_one(self):
        self.assertEqual(self.sign_in(to=APP_TARGET), 'app')
        for path in self.HOLE:
            self.refused(path)

    def test_other_routes(self):
        self.assertEqual(self.sign_in(to=APP_TARGET), 'app')
        for path in ('/api/v2/method/run_doc_method', '/api/v2/method/frappe.client.get_list', '/api/v2/document/User', '/api/v2/mcp', '/api/resource/User',
                     '/api/method/run_doc_method', '/api/method/logout/x', '/login/x', '/app', '/printview', '/some-web-form', '/private/files/a.pdf', '/backups/a'):
            for method in ('GET', 'POST', 'PUT', 'QUERY', 'DELETE'):
                self.refused(path, method=method)


class TheAdministrator(Case):
    @contextlib.contextmanager
    def site(self, admins=(), thin=False):
        real = fake.db.exists
        with mock.patch.object(fake, 'get_roles', side_effect=lambda user: ['System Manager'] if user in admins else [], create=True), \
                mock.patch.object(fake.db, 'exists', side_effect=lambda d, w=None: thin if d == 'Thin Client Session' else real(d, w)), \
                mock.patch.object(gates.utils, 'add_days', side_effect=lambda t, d: t + datetime.timedelta(days=d), create=True), \
                mock.patch.object(fake, 'only_for', create=True), \
                mock.patch.object(fake, 'get_all', side_effect=lambda doctype, **k: list(admins) + ['Administrator'] if doctype == 'Has Role'
                                  else [{'user': u, 'pass_until': p} for u, p in self.people.items()] if doctype == block.LIST else ['x']):
            yield

    def test_who_may_be_listed(self):
        self.people = {}
        with self.site():
            self.assertIsNone(block.why_not('pm@x'))
            self.assertEqual(block.why_not('hr@x'), 'no_windows_client')
        with self.site(thin=True):
            self.assertEqual(block.why_not('pm@x'), 'thin_client_not_ready', 'the gate has not been seen for this person')
            self.sign_in(unformat_gate=True)
            self.assertIsNone(block.why_not('pm@x'))
        with self.site(admins=('pm@x',)):
            self.assertEqual(block.why_not('pm@x'), 'last_administrator')
        with self.site(admins=('pm@x', 'hr@x')):
            self.assertIsNone(block.why_not('pm@x'))
            self.people = {'hr@x': ''}
            block.forget_list()
            self.assertEqual(block.why_not('pm@x'), 'last_administrator')

    def test_the_report_says_beforehand_who_would_be_refused(self):
        self.on = 'no'
        self.sign_in(sid='1')
        self.sign_in(sid='2', unformat_device='phone')
        self.jar.clear()
        self.sign_in(sid='3', user='hr@x')
        with self.site():
            got = block.report()
            self.assertEqual((got['on'], [p['user'] for p in got['people']]), (False, ['pm@x']))
            row = got['people'][0]
            self.assertEqual((row['sign_ins'], row['refused'], row['not_known'], row['may_be_listed']), ({'browser': 1, 'phone': 1}, 1, 0, 'yes'))
            self.assertEqual([(p['user'], p['listed'], p['refused']) for p in block.report(everyone=1)['people']],
                             [('hr@x', False, 1), ('pm@x', True, 1)])

    def test_the_way_back_from_the_command_line(self):
        installer, wrote = types.ModuleType('frappe.installer'), []
        installer.update_site_config = lambda key, value: wrote.append((key, value))
        with mock.patch.dict(sys.modules, {'frappe.installer': installer}):
            block.off(), block.on_again()
        self.assertEqual(wrote, [('cloud_browser_block_off', 1), ('cloud_browser_block_off', 'None')])

    def test_the_setting_is_off_and_the_owners(self):
        setting = gates.app_settings.BY_KEY['browser_signin_block']
        self.assertEqual((setting.default, setting.owner_only, setting.phone), ('no', True, False))


@unittest.skipUnless(shutil.which('node'), 'needs node')
class ThePage(unittest.TestCase):
    RUN = r"""
const calls=[],t={hidden:true};let sent=null;const el=()=>({append(...a){(this.kids=this.kids||[]).push(...a);}});
globalThis.document={getElementById:()=>t,createElement:el,body:{append(f){sent=f;}}};globalThis.HTMLFormElement=function(){};HTMLFormElement.prototype.submit=function(){this.done=true;};
globalThis.setTimeout=(f)=>{setImmediate(f);};let left=MISSES;
globalThis.fetch=async(url,init)=>{calls.push([url,init.headers]);if(url.includes('no_client'))return{ok:true,json:async()=>({})};
 if(left-->0)throw new Error('down');return{ok:true,json:async()=>({machine_key:'mk',name:'n',signature:'sig'})};};
globalThis.window=CLIENT?{desktopClient:{helper:()=>({base:'http://127.0.0.1:5',token:'T'})}}:{};
SCRIPT
setTimeout(()=>{},0);process.on('exit',()=>console.log(JSON.stringify({calls,text:!t.hidden,form:sent&&sent.done&&[sent.action,Object.fromEntries(sent.kids.map(k=>[k.name,k.value]))]})));
"""

    def run_page(self, client, misses=0):
        script = re.search(r'<script>(.*)</script>', block.page('c' * 64, '</script>'), re.S).group(1)
        self.assertNotIn('</script>', script)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'p.js'
            path.write_text(self.RUN.replace('SCRIPT', script).replace('CLIENT', client).replace('MISSES', str(misses)), encoding='utf-8')
            done = subprocess.run(['node', str(path)], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr[:500])
        return json.loads(done.stdout)

    def test_a_browser_shows_the_text(self):
        got = self.run_page('false')
        self.assertTrue(got['text'])
        self.assertIsNone(got['form'])
        self.assertEqual([c[0].rsplit('.', 1)[1] for c in got['calls']], ['no_client'])

    def test_our_client_asks_its_node_and_sends_the_proof(self):
        for misses in (0, 3):
            got = self.run_page('true', misses)
            self.assertFalse(got['text'])
            self.assertEqual(got['form'], ['/api/method/erpnext_drive_integrations.portal.browser_block.prove', {
                'challenge': 'c' * 64, 'csrf_token': '</script>', 'machine_key': 'mk', 'name': 'n', 'signature': 'sig'}])
            self.assertEqual(got['calls'][-1][1]['X-Thinclient-Web-Token'], 'T')

    def test_a_node_that_never_answers_still_ends_in_a_refusal(self):
        self.assertEqual(self.run_page('true', 99)['form'][1]['signature'], '')


if __name__ == '__main__':
    unittest.main()
