"""P198: the browser block at the sign-in service (integrations/authentik/browser-block), with stand-ins for authentik.

These checks fail if anybody without the mark is stopped, also when the policy, the mark or authentik's event breaks; if a
person with it gets in by a browser, a phone's browser whatever it calls itself, a QR sign-in or an Apple passkey outside a
gate, an ended or too long pass, or a session carried out of a gate; if a gate, the phone app's own key or a live pass does
not let in; if the last administrator can be marked, or anybody but the ERP's account can mark; if the refusal can stand
before the step that names the device; or if off() or rollback() leaves somebody stopped. `test_native.py` in that folder
runs the same policies in a real authentik. Written with AI assistance (Claude).
"""
import contextlib
import copy
import itertools
import json
import os
import re
import sys
import tempfile
import time
import types
import unittest
from importlib import util
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'integrations/authentik/browser-block/browser_block_signin.py'
spec = util.spec_from_file_location('browser_block_signin', SOURCE)
bb = util.module_from_spec(spec)
spec.loader.exec_module(bb)

BASE = 'https://signin.example.com'
THIN, DESKTOP, OUTSIDE = '10.0.1.250', '10.0.1.251', '203.0.113.7'
CHAT = {'client_id': 'chat', 'issuer': BASE + '/application/o/chat/',
        'logout_uri': 'https://chat-auth.example.com/upstream/backchannel-logout/01KBCHATSS0PR0V1DERAAAAAAA'}
PROFILE = {'chat': CHAT, 'expect_base_url': BASE, 'thin_gate_addresses': [THIN], 'desktop_gate_addresses': [DESKTOP], 'caller_group': 'Issuers'}
PC = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140'
ANDROID = 'Mozilla/5.0 (Linux; Android 16) Chrome/140 Mobile'
MARK = {'since': 'x', 'until': 0, 'by': 'erp', 'reason': 'x'}
PK = itertools.count(100)


class Row:
    def __init__(self, table, **values):
        self.__dict__.update({'pk': next(PK), 'table': table}, **values)

    def save(self, **_):
        if self not in self.table:
            list.append(self.table, self)

    def delete(self):
        if self in self.table:
            self.table.remove(self)
        for hook in self.table.gone:
            hook(self)

    def __getattr__(self, name):
        if name.endswith('_id'):
            return getattr(getattr(self, name[:-3]), 'pk', None)
        raise AttributeError(name)


class Rows(list):
    """The few calls of Django's manager and querysets that the script makes."""
    def __init__(self, rows=(), table=None, **defaults):
        super().__init__(rows)
        self.table, self.defaults, self.gone = table if table is not None else self, defaults, []

    def _fits(self, row, key, want):
        *path, last = key.split('__')
        test = last if last in ('in', 'isnull') else None
        for part in path + ([] if test else [last]):
            row = getattr(row, part, None)
        if test == 'in':
            return row in list(want) or getattr(row, 'pk', None) in [getattr(w, 'pk', w) for w in want]
        if test == 'isnull':
            return (row is None) == want
        return row is want or (row is not None and getattr(row, 'pk', row) == getattr(want, 'pk', want))

    def filter(self, **want):
        return Rows([r for r in self if all(self._fits(r, k, v) for k, v in want.items())], self.table)

    def exclude(self, **want):
        return Rows([r for r in self if not all(self._fits(r, k, v) for k, v in want.items())], self.table)

    def all(self):
        return Rows(self, self.table)

    def select_related(self, *_):
        return self

    select_for_update = select_related

    def order_by(self, key):
        return Rows(sorted(self, key=lambda r: getattr(r, key.lstrip('-')), reverse=key.startswith('-')), self.table)

    def values_list(self, key, flat):
        return [getattr(r, key) for r in self]

    def exists(self):
        return bool(self)

    def first(self):
        return self[0] if self else None

    def get(self, **want):
        found, = self.filter(**want)
        return found

    def create(self, **values):
        row = Row(self.table, **{**copy.deepcopy(self.table.defaults), **values})
        list.append(self.table, row)
        return row

    def update_or_create(self, defaults, **want):
        row = self.filter(**want).first()
        if row is None:
            return self.create(**want, **defaults), True
        row.__dict__.update(defaults)
        return row, False

    def delete(self):
        for row in list(self):
            row.delete()
        return len(self), {}


class Authentik(unittest.TestCase):
    def setUp(self):
        self.t = t = types.SimpleNamespace(
            User=Rows(), Group=Rows(), Application=Rows(provider=None, policy_engine_mode='any'), Provider=Rows(), Session=Rows(), Flow=Rows(policy_engine_mode='any'),
            Bound=Rows(evaluate_on_plan=False, re_evaluate_policies=True, policy_engine_mode='any'), Policy=Rows(execution_logging=False),
            PolicyBinding=Rows(enabled=True, negate=False, failure_result=False), Deny=Rows(), Login=Rows(), Other=Rows(),
            OAuth=Rows(logout_uri=''), Access=Rows(session=None), Refresh=Rows(session=None), Device=Rows(session=None))
        cascade = lambda table, key: lambda gone: [r.delete() for r in list(table) if getattr(r, key, None) is gone]
        t.Bound.gone.append(cascade(t.PolicyBinding, 'target'))
        t.Policy.gone.append(cascade(t.PolicyBinding, 'policy'))
        t.Application.gone.append(cascade(t.PolicyBinding, 'target'))
        t.Session.gone.append(cascade(t.Access, 'session'))
        manager = lambda rows: types.SimpleNamespace(objects=rows)

        class Application(Row):
            objects = t.Application
        self.app_class = Application
        self.events, self.left, self.cache_seconds, self.chat, self.chat_says = [], [], 0, [], 200
        self.kept = {}
        t.OAuth.create(client_id='chat', name='Chat')

        def post(url, data, timeout, allow_redirects):
            if self.chat_says is None:
                raise OSError('down')
            self.chat.append((url, *data['logout_token']))
            return types.SimpleNamespace(status_code=self.chat_says)
        put = {
            'authentik.core.models': dict(User=manager(t.User), Group=manager(t.Group), Provider=manager(t.Provider), Application=Application,
                                          AuthenticatedSession=manager(t.Session)),
            'authentik.flows.models': dict(Flow=manager(t.Flow), FlowStageBinding=manager(t.Bound)),
            'authentik.policies.models': dict(PolicyBinding=manager(t.PolicyBinding)),
            'authentik.policies.expression.models': dict(ExpressionPolicy=manager(t.Policy)),
            'authentik.stages.deny.models': dict(DenyStage=manager(t.Deny)),
            'authentik.stages.user_login.models': dict(UserLoginStage=manager(t.Login)),
            'authentik.providers.oauth2.models': dict(AccessToken=manager(t.Access), RefreshToken=manager(t.Refresh), DeviceToken=manager(t.Device),
                                                        OAuth2Provider=manager(t.OAuth)),
            'authentik.providers.oauth2.id_token': dict(IDToken=lambda: types.SimpleNamespace(_resolve_sub=lambda provider, user: 'sub-' + user.username)),
            'authentik.providers.oauth2.utils': dict(create_logout_token=lambda provider, iss, sub, key=None: (provider.client_id, iss, sub, key)),
            'authentik.lib.utils.http': dict(get_http_session=lambda: types.SimpleNamespace(post=post)),
            'authentik.events.models': dict(Event=types.SimpleNamespace(new=lambda action, **kw: types.SimpleNamespace(
                from_http=lambda http, user: self.events.append(kw), save=lambda: self.events.append(kw)))),
            'authentik.events.signals': dict(get_login_event=lambda what: what.event),
            'authentik.root.middleware': dict(ClientIPMiddleware=types.SimpleNamespace(get_client_ip=lambda http: http.address)),
            'authentik.lib.config': dict(CONFIG=types.SimpleNamespace(get_int=lambda key: self.cache_seconds)),
            'django.db': dict(transaction=types.SimpleNamespace(atomic=contextlib.nullcontext)),
            'django.core.cache': dict(cache=types.SimpleNamespace(keys=lambda pattern: ['plan'], delete_many=lambda keys: self.left.append('plans'), get=self.kept.get,
                                                                  set=lambda key, value, seconds: self.kept.update({key: value}), delete=lambda key: self.kept.pop(key, None))),
            'django.contrib.auth': dict(logout=lambda http: self.left.append('session')),
        }
        for name in list(put):
            for part in range(1, name.count('.') + 1):
                put.setdefault('.'.join(name.split('.')[:part]), {'__path__': []})
        self.modules = {name: types.ModuleType(name) for name in put}
        for name, values in put.items():
            vars(self.modules[name]).update(values)
        for patch in (mock.patch.dict(sys.modules, self.modules), mock.patch.dict(os.environ, {'AUTHENTIK_WEB__BASE_URL': BASE + '/'})):
            patch.start()
            self.addCleanup(patch.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.receipt = str(Path(folder.name) / 'receipt.json')

        self.issuers = t.Group.create(name='Issuers', is_superuser=False)
        self.anna, self.bina, self.staff = (self.person(n, admin) for n, admin in (('anna', True), ('bina', True), ('staff', False)))
        self.erp = self.person('erp', False, type='service_account', groups=['Issuers'])
        self.login_stage = t.Login.create(name='login')
        t.Other.create(name='identify')
        self.p173 = t.Policy.create(name='app-keys-signin', expression='x\n    method_args[DEVICE_CLAIM] = device\n')
        gate = t.Deny.create(name='app-keys-deny-signin', deny_message='x')
        self.flows = {}
        for slug, designation in (('sign-in', 'authentication'), ('recovery', 'recovery')):
            flow = self.flows[slug] = t.Flow.create(slug=slug, designation=designation)
            t.Bound.create(target=flow, stage=t.Other[0], order=10)
            t.PolicyBinding.create(target=t.Bound.create(target=flow, stage=gate, order=11), policy=self.p173, order=0)
            t.Bound.create(target=flow, stage=self.login_stage, order=100)
        for slug in ('to-app', 'to-app-asking'):
            self.flows[slug] = t.Flow.create(slug=slug, designation='authorization')
        odd = self.flows['odd'] = t.Flow.create(slug='odd', designation='stage_configuration')
        t.Provider.create(name='ERP', authorization_flow=self.flows['to-app'])
        t.Provider.create(name='Drive', authorization_flow=odd)

    def person(self, name, admin, type='internal', groups=()):
        groups = Rows([r for r in self.t.Group if r.name in groups])
        return self.t.User.create(username=name, is_superuser=admin, is_active=True, type=type, attributes={'mail': name}, is_authenticated=True,
                                  all_groups=lambda: groups)

    def mark(self, user, **over):
        user.attributes = {**user.attributes, bb.ATTRIBUTE: {**MARK, **over}}

    def http(self, address=OUTSIDE, agent=PC, event=None, path='', user=None, cookie=None, auth=None, **get):
        meta = {'HTTP_USER_AGENT': agent, **({'HTTP_AUTHORIZATION': auth} if auth else {})}
        return types.SimpleNamespace(COOKIES={'unformat_client': cookie} if cookie else {}, address=address, META=meta, event=event, path=path, GET=get, user=user)

    def run_policy(self, kind, request, profile=PROFILE, active=True):
        """The policy's text as authentik runs it: the body of a function with the request as its argument."""
        said = []
        text = bb.expression(bb.checked(profile), kind, active)
        code = 'def handler(request, ak_message):\n' + ''.join('    ' + line for line in text.splitlines(True)) + '\nresult = handler(request, ak_message)'
        space = {'request': request, 'ak_message': said.append}
        exec(compile(code, 'policy', 'exec'), space)
        return bool(space['result']), said

    def login(self, user, address=OUTSIDE, agent=PC, device=None, cookie=None, **kw):
        """(refused, the text on the screen) at the end of a sign-in."""
        context = {'pending_user': user, 'auth_method_args': {'unformat_device': device} if device else {}}
        plan = types.SimpleNamespace(context=context)
        request = types.SimpleNamespace(user=None, http_request=self.http(address, agent, cookie=cookie), context={'flow_plan': plan, **context}, obj=None)
        return self.run_policy('login', request, **kw)[0], plan.context.get('deny_message')

    def event(self, address=OUTSIDE, device=None, **over):
        return types.SimpleNamespace(**{'action': 'login', 'client_ip': address, 'context': {
            'auth_method_args': {'unformat_device': device} if device else {}}, **over})

    def application(self, user, event, address=OUTSIDE, agent=PC, **kw):
        request = types.SimpleNamespace(user=user, http_request=self.http(address, agent, event), context={}, obj=self.flows['to-app'])
        return self.run_policy('application', request, **kw)[0]

    def call(self, person, action='block', until=0, reason='ERP', caller=None, path=None, app=None, auth='Bearer t', **over):
        app = app or self.app_class(self.t.Application, slug='browser-block-commands')
        path = path or '/api/v3/core/applications/browser-block-commands/check_access/'
        http = self.http(path=path, user=caller or self.erp, auth=auth, **{'person': str(getattr(person, 'pk', person)), 'action': action, 'until': str(until), 'reason': reason, **over})
        done, said = self.run_policy('command', types.SimpleNamespace(user=http.user, http_request=http, context={}, obj=app))
        return done, (said or [''])[0].rpartition(' ')[2]


class ThePersonWithoutTheMark(Authentik):
    def test_is_never_stopped(self):
        self.mark(self.anna)
        for address, agent, device in itertools.product((OUTSIDE, THIN, DESKTOP, None), (PC, ANDROID, '', None), (None, 'qr', 'apple', 'phone')):
            self.assertEqual(self.login(self.staff, address, agent, device), (False, None))
            self.assertFalse(self.application(self.staff, self.event(address, device), address, agent))
        self.assertFalse(self.application(self.staff, None))
        nobody = types.SimpleNamespace(pk=None)
        self.assertEqual((self.login(nobody)[0], self.application(nobody, None)), (False, False))
        self.assertEqual((self.events, self.left), ([], []))

    def test_also_when_the_mark_cannot_be_read(self):
        self.mark(self.staff)
        self.modules['authentik.core.models'].User = None
        self.assertFalse(self.login(self.staff)[0])
        self.assertFalse(self.application(self.staff, self.event()))
        self.staff.attributes = 'broken'

    def test_nor_by_a_policy_that_breaks(self):
        """authentik takes failure_result for an error, and false for anything odd: both let pass."""
        bb.apply(PROFILE, self.receipt)
        for b in self.t.PolicyBinding:
            if b.policy.name == 'browser-block-login':
                self.assertEqual((b.negate, b.failure_result), (False, False), 'the stage does not show: the sign-in goes on')
            if b.policy.name == 'browser-block-application':
                self.assertEqual((b.negate, b.failure_result), (True, True))


class ThePersonWithIt(Authentik):
    def setUp(self):
        super().setUp()
        self.mark(self.staff)

    def test_every_other_browser_is_refused_with_its_text(self):
        for agent, device, text in ((PC, None, 'desktop'), (PC, 'qr', 'desktop'), (PC, 'apple', 'desktop'), (ANDROID, None, 'phone'), (ANDROID, 'qr', 'phone'),
                                    ('iPhone ERPMobile/9 okhttp', 'apple', 'phone'), (PC + ' ERPDesktop', None, 'desktop'), (None, 'Phone', 'desktop')):
            self.assertEqual(self.login(self.staff, agent=agent, device=device), (True, bb.TEXTS[text]), (agent, device))
            self.assertTrue(self.application(self.staff, self.event(device=device), agent=agent))
        self.assertEqual(self.login(self.staff, address='10.0.1.25')[0], True)

    def test_the_two_gates_and_the_apps_own_key_let_in(self):
        for address, device in ((THIN, None), (DESKTOP, None), (DESKTOP, 'qr'), (THIN, 'qr'), (OUTSIDE, 'phone'), (OUTSIDE, 'tablet')):
            self.assertEqual(self.login(self.staff, address, device=device), (False, None), (address, device))
            self.assertFalse(self.application(self.staff, self.event(address, device), address))

    def test_a_session_carried_out_of_its_gate_opens_nothing(self):
        for made, used in ((DESKTOP, OUTSIDE), (THIN, OUTSIDE), (DESKTOP, THIN), (THIN, DESKTOP)):
            self.assertTrue(self.application(self.staff, self.event(made), used), (made, used))
        self.assertIn('session', self.left)

    def test_a_session_from_before_a_recovery_link_or_with_no_event(self):
        for event in (None, self.event(), self.event(THIN, action='user_write'), self.event(context=None), self.event(context={'auth_method_args': 'x'})):
            self.assertTrue(self.application(self.staff, event, THIN if event and event.client_ip == THIN else OUTSIDE))

    def test_a_pass(self):
        now = int(time.time())
        for until, refused, text in ((now + 60, False, None), (now + 86400, False, None), (now + 90000, True, 'desktop'), (now - 5, True, 'pass'),
                                     (now - 90000, True, 'desktop'), ('9' * 12, True, 'desktop'), (True, True, 'desktop'), (None, True, 'desktop')):
            self.mark(self.staff, until=until)
            self.assertEqual(self.login(self.staff), (refused, text and bb.TEXTS[text]), until)
            self.assertEqual(self.application(self.staff, self.event()), refused, until)
        self.mark(self.staff, until=now - 5)
        self.assertEqual(self.login(self.staff, agent=ANDROID)[1], bb.TEXTS['phone'])

    def test_our_own_clients_outside_their_gate_read_their_own_text_and_no_more(self):
        for cookie, agent, text in (('thin', PC, 'thin-client'), ('desktop', PC, 'erp-desktop'), ('phone', PC, 'desktop'), ('thin', ANDROID, 'phone')):
            self.assertEqual(self.login(self.staff, agent=agent, cookie=cookie), (True, bb.TEXTS[text]), cookie)
        self.assertEqual(self.login(self.anna, cookie='thin'), (False, None))

    def test_a_refused_application_ends_only_that_session_in_chat_and_no_other_token(self):
        gone = self.t.Session.create(user=self.staff, event=self.event(), session=types.SimpleNamespace(session_key='k1'))
        self.t.Refresh.create(user=self.staff, session=gone)
        phone_mail = self.t.Refresh.create(user=self.staff, session=None)
        self.assertTrue(self.application(self.staff, self.event()))
        self.assertEqual((list(self.t.Session), list(self.t.Refresh)), ([], [phone_mail]))
        self.assertEqual(self.chat, [(CHAT['logout_uri'], 'chat', CHAT['issuer'], 'sub-staff', 'k1')])

    def test_an_error_refuses_only_this_person(self):
        self.modules['authentik.root.middleware'].ClientIPMiddleware.get_client_ip = lambda http: 1 / 0
        self.assertTrue(self.login(self.staff)[0])
        self.assertTrue(self.application(self.staff, self.event(THIN)))
        self.assertFalse(self.login(self.anna)[0])
        self.modules['authentik.core.models'].AuthenticatedSession = None
        self.assertTrue(self.application(self.staff, self.event(THIN)))

    def test_switched_off_here_it_stops_nobody(self):
        self.assertEqual(self.login(self.staff, active=False), (False, None))
        self.assertFalse(self.application(self.staff, self.event(), active=False))

    def test_the_agreed_texts_word_for_word_also_in_the_erp(self):
        self.assertEqual(bb.TEXTS, {
            'desktop': 'Use ERP Desktop on this PC to sign in. Ask your administrator if you do not have it.',
            'phone': 'Use our phone app to sign in. Ask your administrator if you do not have it.',
            'pass': 'Your pass has ended. Use ERP Desktop on your PC to sign in.',
            'thin-client': 'This thin client could not be confirmed. Switch it off and on again. If it still fails, tell your administrator.',
            'erp-desktop': 'This PC could not be confirmed. Close ERP Desktop and open it again. If it still fails, tell your administrator.'})
        erp = (ROOT / 'erpnext_drive_integrations/portal/browser_block.py').read_text(encoding='utf-8')
        self.assertEqual(len(bb.TEXTS), 5)
        for text in bb.TEXTS.values():
            self.assertIn(f"'{text}'", erp)


class TheErpsCall(Authentik):
    def test_it_marks_and_ends_what_is_not_allowed(self):
        self.staff.attributes['app_keys'] = {'1': 'kept'}
        sessions = {name: self.t.Session.create(user=self.staff, event=event) for name, event in (
            ('browser', self.event()), ('thin', self.event(THIN)), ('phone', self.event(device='phone')), ('qr', self.event(device='qr')), ('old', None))}
        other = self.t.Session.create(user=self.anna, event=self.event())
        for session in [*sessions.values(), None]:
            for table in (self.t.Refresh, self.t.Device, self.t.Access):
                table.create(user=self.staff, session=session)
        self.t.Refresh.create(user=self.anna, session=None)
        self.assertEqual(self.call(self.staff), (True, 'BROWSER_BLOCK_OK'))
        self.assertEqual([s for s in self.t.Session], [sessions['thin'], sessions['phone'], other])
        for table in (self.t.Refresh, self.t.Device, self.t.Access):
            self.assertEqual({r.session for r in table if r.user is self.staff}, {sessions['thin'], sessions['phone']})
        self.assertEqual(len([r for r in self.t.Refresh if r.user is self.anna]), 1)
        mark = self.staff.attributes[bb.ATTRIBUTE]
        self.assertEqual((mark['until'], mark['by'], mark['reason'], mark['ended'], mark['chat']), (0, 'erp', 'ERP', True, True))
        self.assertEqual([c[1:] for c in self.chat], [('chat', CHAT['issuer'], 'sub-staff', None)], 'all of the person: old chat sign-ins too')
        self.assertTrue(self.login(self.staff)[0])
        self.assertEqual(self.call(self.staff, 'unblock'), (True, 'BROWSER_BLOCK_OK'))
        self.assertEqual(self.staff.attributes, {'mail': 'staff', 'app_keys': {'1': 'kept'}})
        self.assertFalse(self.login(self.staff)[0])

    def test_a_pass_ends_nothing_and_its_end_does(self):
        self.t.Session.create(user=self.staff, event=self.event())
        now = int(time.time())
        self.assertTrue(self.call(self.staff, until=now + 3600)[0])
        self.assertEqual(len(self.t.Session), 1)
        self.assertTrue(self.call(self.staff, until=now - 1)[0])
        self.assertEqual(len(self.t.Session), 0)

    def test_tokens_without_a_session_go_once_at_the_listing_and_at_each_passs_end(self):
        def again():
            return self.t.Refresh.create(user=self.staff, session=None)
        app = self.t.Refresh.create(user=self.staff, session=None, _id_token=json.dumps({'claims': {'unformat_device': 'phone'}}))
        self.t.Refresh.create(user=self.staff, session=None, _id_token=json.dumps({'claims': {'unformat_device': 'qr'}}))
        now = int(time.time())
        self.call(self.staff)
        self.assertEqual(list(self.t.Refresh), [app], "the phone app's own, where the service wrote the device into it")
        kept = again()
        self.call(self.staff)
        self.assertIn(kept, self.t.Refresh, 'the same call again: nothing')
        self.call(self.staff, until=now + 600)
        self.assertIn(kept, self.t.Refresh, 'a pass')
        self.call(self.staff, until=now - 1)
        self.assertNotIn(kept, self.t.Refresh, 'its end')
        kept = again()
        self.call(self.staff, until=now - 1), self.call(self.staff, until=0)
        self.assertIn(kept, self.t.Refresh, 'and a day after it')
        self.assertEqual(len(self.chat), 2)
        bb.let_in('staff', 1)
        self.call(self.staff)
        self.assertNotIn(kept, self.t.Refresh, 'after a pass from the command line too')

    def test_a_chat_that_does_not_answer_is_said_and_asked_again(self):
        for says in (None, 400):
            self.chat_says = says
            self.assertEqual(self.call(self.staff), (False, 'chat'))
            self.assertTrue(self.login(self.staff)[0], 'marked all the same')
        kept = self.t.Refresh.create(user=self.staff, session=None)
        self.chat_says = 200
        self.assertEqual(self.call(self.staff), (True, 'BROWSER_BLOCK_OK'))
        self.assertIn(kept, self.t.Refresh)

    def opened(self, user, name, **over):
        """A session as the ERP names it, with a token of each kind."""
        session = self.t.Session.create(user=user, uuid=f'{name * 8}-{name * 4}-{name * 4}-{name * 4}-{name * 12}', event=self.event(),
                                        session=types.SimpleNamespace(session_key='key-' + name))
        for table in (self.t.Refresh, self.t.Device, self.t.Access):
            table.create(user=user, session=session)
        return session

    def left_of(self, user):
        return [len(table.filter(user=user)) for table in (self.t.Session, self.t.Refresh, self.t.Device, self.t.Access)]

    def test_named_sessions_end_with_what_they_opened_and_nothing_else(self):
        for active in (True, False):        # nobody here is marked, and off() is about the block only
            pc, phone, hers = self.opened(self.staff, 'a'), self.opened(self.staff, 'b'), self.opened(self.anna, 'c')
            loose = self.t.Refresh.create(user=self.staff, session=None)
            self.chat.clear()
            with mock.patch.object(bb, 'expression', lambda *a, real=bb.expression: real(a[0], a[1], active)):
                self.assertEqual(self.call(self.staff, 'end', sessions=f'{pc.uuid},{hers.uuid}'), (True, 'BROWSER_BLOCK_OK'))
            self.assertEqual((self.left_of(self.staff), self.left_of(self.anna)), ([1, 2, 1, 1], [1, 1, 1, 1]))
            self.assertIn(loose, self.t.Refresh, 'whose session is over: nobody can tell whose it was')
            self.assertEqual([c[3:] for c in self.chat], [('sub-staff', 'key-a')], "chat by the ended session's own name: the phone's stays")
            self.assertEqual((self.kept, self.staff.attributes), ({}, {'mail': 'staff'}))
            [row.delete() for table in (self.t.Refresh, self.t.Device, self.t.Access, self.t.Session) for row in list(table)]

    def test_a_chat_that_fails_stops_no_end_and_is_asked_again_by_the_same_call(self):
        names = ','.join(self.opened(self.staff, c).uuid for c in 'ab')
        for says in (None, 500):
            self.chat_says = says
            self.chat.clear()
            self.assertEqual(self.call(self.staff, 'end', sessions=names), (False, 'chat'))
            self.assertEqual(self.left_of(self.staff), [0, 0, 0, 0])
            self.assertLessEqual(len(self.chat), 1, 'one failure is enough to wait')
        self.chat_says = 200
        self.chat.clear()
        for _ in range(2):
            self.assertEqual(self.call(self.staff, 'end', sessions=names)[0], True)
        self.assertEqual([c[4] for c in self.chat], ['key-a', 'key-b'], 'each once')

    def test_everything_ends_once_and_later_only_chat_is_told(self):
        self.opened(self.staff, 'a'), self.opened(self.anna, 'c')
        self.t.Refresh.create(user=self.staff, session=None, _id_token=json.dumps({'claims': {'unformat_device': 'phone'}}))
        self.chat_says = None
        self.assertEqual(self.call(self.staff, 'end', sessions='all', at=100), (False, 'chat'))
        self.assertEqual((self.left_of(self.staff), self.left_of(self.anna)), ([0, 0, 0, 0], [1, 1, 1, 1]))
        self.opened(self.staff, 'b')
        self.chat_says = 200
        self.assertTrue(self.call(self.staff, 'end', sessions='all', at=100)[0])
        self.assertEqual((self.left_of(self.staff), self.chat[-1][3:]), ([1, 1, 1, 1], ('sub-staff', None)))
        self.assertTrue(self.call(self.staff, 'end', sessions='all', at=200)[0])
        self.assertEqual(self.left_of(self.staff), [0, 0, 0, 0])

    def test_an_end_that_names_nothing_right_is_refused(self):
        good = self.opened(self.staff, 'a').uuid
        for sessions, at in (('', ''), ('all', ''), ('all', 'x'), ('all', '-1'), (good + ',', ''), (good.upper(), ''), (good + '\n', ''), (good + ',all', '1'), ("x' or 1", '')):
            self.assertEqual(self.call(self.staff, 'end', sessions=sessions, at=at), (False, 'sessions'), sessions)
        self.assertEqual(self.call(self.erp, 'end', sessions=good), (False, 'person'))
        self.assertEqual(self.call(self.staff, 'end', caller=self.staff, sessions=good), (False, 'caller'))
        self.assertEqual(self.left_of(self.staff), [1, 1, 1, 1])

    def test_who_and_what_is_refused(self):
        now = int(time.time())
        for code, case in (('caller', dict(caller=self.anna.__class__(self.t.User, username='x', type='service_account', is_active=True, is_superuser=False, is_authenticated=True, all_groups=Rows))),
                           ('caller', dict(caller=self.staff)), ('action', dict(action='status')), ('reason', dict(reason=' ')), ('reason', dict(reason='x' * 281)),
                           ('until', dict(until=now + 90000)), ('until', dict(until='-5')), ('until', dict(until='x')), ('until', dict(until='²'))):
            self.assertEqual(self.call(self.staff, **case), (False, code), case)
        for person in (self.erp, 999999, 'x', ''):
            self.assertEqual(self.call(person), (False, 'person'))
        self.erp.is_active = False
        self.assertEqual(self.call(self.staff), (False, 'caller'))
        self.assertNotIn(bb.ATTRIBUTE, self.staff.attributes)

    def test_only_the_erps_own_account_with_its_token_is_heard(self):
        """A link opened by a signed-in administrator carries the cookie, never the header: it changes nothing."""
        pc = self.opened(self.staff, 'a')
        helper = self.person('helper', False, type='service_account')
        admin = self.person('admin', True, type='service_account')
        member = self.person('member', False, groups=['Issuers'])
        both = self.person('both', True, groups=['Issuers'])
        for caller, auth in ((self.erp, None), (self.erp, ''), (self.erp, 'Basic t'), (self.erp, 'Bearer '), (self.anna, None), (self.anna, 'Bearer t'),
                             (helper, 'Bearer t'), (admin, 'Bearer t'), (member, 'Bearer t'), (both, 'Bearer t'), (both, None)):
            for action, more in (('block', {}), ('unblock', {}), ('end', {'sessions': pc.uuid}), ('end', {'sessions': 'all', 'at': '100'})):
                self.assertEqual(self.call(self.staff, action, caller=caller, auth=auth, **more), (False, 'caller'), (caller.username, auth, action))
        self.assertEqual((self.left_of(self.staff), self.staff.attributes), ([1, 1, 1, 1], {'mail': 'staff'}))
        self.assertTrue(self.call(self.staff, auth='bearer t')[0], 'the word in any case, as authentik reads it')

    def test_it_is_only_that_applications_access_check(self):
        for over in (dict(path='/api/v3/core/applications/'), dict(path='/api/v3/policies/all/x/test/'), dict(app=self.app_class(self.t.Application, slug='erp')),
                     dict(app=self.flows['to-app'])):
            self.assertEqual(self.call(self.staff, **over), (False, ''))
        self.assertNotIn(bb.ATTRIBUTE, self.staff.attributes)

    def test_the_last_administrator_is_never_marked(self):
        self.assertTrue(self.call(self.anna)[0])
        self.assertEqual(self.call(self.bina), (False, 'last-administrator'))
        self.assertTrue(self.call(self.anna)[0], 'again: the same one')
        self.assertTrue(self.call(self.anna, 'unblock')[0])
        self.bina.is_active = False
        self.assertEqual(self.call(self.anna), (False, 'last-administrator'))
        self.person('akadmin', True)
        self.assertEqual(self.call(self.anna), (False, 'last-administrator'), 'an account nobody uses')
        self.person('other', True)
        self.assertTrue(self.call(self.anna)[0])


class TheTool(Authentik):
    def test_there_and_back(self):
        before = [(f.slug, f.policy_engine_mode) for f in self.t.Flow]
        counts = [len(x) for x in (self.t.Bound, self.t.PolicyBinding, self.t.Policy, self.t.Deny, self.t.Application)]
        planned = bb.plan(PROFILE)
        self.assertEqual(planned['problems'], [])
        self.assertEqual(len(planned['changes']), 3 + 1 + 2 + 3 + 1)
        self.assertEqual(counts, [len(x) for x in (self.t.Bound, self.t.PolicyBinding, self.t.Policy, self.t.Deny, self.t.Application)], 'plan changes nothing')
        bb.apply(PROFILE, self.receipt)
        self.assertEqual(bb.check(PROFILE), [])
        stage = self.t.Deny.get(name='browser-block-refused')
        self.assertEqual([(b.target.slug, b.order) for b in self.t.Bound if b.stage is stage], [('sign-in', 99), ('recovery', 99)])
        self.assertEqual(bb.marked(), [], 'applying it stops nobody')
        bindings = len(self.t.PolicyBinding)
        self.assertEqual(bb.apply(PROFILE, self.receipt), [])
        self.assertEqual(len(self.t.PolicyBinding), bindings, 'a rerun adds nothing')
        self.mark(self.staff)
        self.assertEqual(bb.rollback(self.receipt), 'rolled back')
        self.assertEqual([(f.slug, f.policy_engine_mode) for f in self.t.Flow], before)
        self.assertEqual(counts, [len(x) for x in (self.t.Bound, self.t.PolicyBinding, self.t.Policy, self.t.Deny, self.t.Application)])
        self.assertEqual(self.staff.attributes, {'mail': 'staff'})

    def test_the_way_back_and_again(self):
        self.assertIn('no browser block', bb.off())
        bb.apply(PROFILE, self.receipt)
        bb.off()
        self.assertTrue(all('\nACTIVE = False\n' in p.expression for p in self.t.Policy if p is not self.p173))
        self.assertIn('renew the policy browser-block-login', bb.check(PROFILE), 'and the check says so')
        self.assertNotIn('ACTIVE', self.p173.expression)
        bb.on_again()
        self.assertEqual(bb.check(PROFILE), [])
        self.mark(self.staff)
        bb.let_in('staff', 2)
        self.assertEqual(self.login(self.staff), (False, None))
        with self.assertRaises(ValueError):
            bb.let_in('staff', 25)
        bb.unmark('staff')
        self.assertEqual(bb.marked(), [])

    def test_the_refusal_stands_after_the_step_that_names_the_device(self):
        flow = self.flows['sign-in']
        gate = next(b for b in self.t.Bound if b.target is flow and b.order == 11)
        gate.order = 99
        self.assertIn('sign-in: no free place', '; '.join(bb.plan(PROFILE)['problems']))
        with self.assertRaises(RuntimeError):
            bb.apply(PROFILE, self.receipt)
        self.assertFalse(Path(self.receipt).exists())
        gate.order = 11
        thin_only = self.t.Bound.create(target=flow, stage=self.t.Deny.create(name='thin client only', deny_message='x'), order=99)
        bb.apply(PROFILE, self.receipt)
        stage = self.t.Deny.get(name='browser-block-refused')
        ours = next(b for b in self.t.Bound if b.stage is stage and b.target is flow)
        self.assertEqual((ours.order, thin_only.order), (98, 99), 'another refusal in between does no harm')
        gate.order = 98
        ours.order = 90
        self.assertIn('sign-in: the refusal right before the login stage', bb.check(PROFILE))

    def test_what_makes_a_hole_is_reported(self):
        bb.apply(PROFILE, self.receipt)
        late = self.t.Flow.create(slug='late', designation='authorization')
        self.t.Bound.create(target=self.t.Flow.create(slug='new-login', designation='enrollment'), stage=self.login_stage, order=5)
        self.cache_seconds = 300
        self.t.PolicyBinding.create(target=self.flows['to-app'], policy=self.t.Policy.create(name='other', expression='return True'), order=5)
        self.flows['to-app'].policy_engine_mode = 'any'
        said = '; '.join(bb.check(PROFILE))
        for part in ('late: the check', 'new-login: the refusal', 'TIMEOUT_POLICIES', "to-app has other policies in mode 'any'"):
            self.assertIn(part, said)
        self.assertEqual(late.policy_engine_mode, 'any')
        self.p173.expression = 'return True'
        self.assertIn('no sign-in flow names the device', '; '.join(bb.check(PROFILE)))

    def test_applications_without_a_logout_address_are_reported(self):
        self.t.OAuth.create(client_id='erp', name='ERP', logout_uri='https://erp.example.com/x')
        self.t.OAuth.create(client_id='dms', name='Documents')
        bb.apply(PROFILE, self.receipt)
        self.assertEqual(bb.check(PROFILE), ['Documents (dms): no logout address; a browser signed in there may stay so'])
        self.assertEqual(bb.check({**PROFILE, 'ends_otherwise': {'dms': 'its own session of a day'}}), [])
        self.assertEqual(len(bb.plan({**PROFILE, 'chat': None})['stay_signed_in']), 2)
        self.assertIn('chat: no application has this client_id', bb.check({**PROFILE, 'chat': {**CHAT, 'client_id': 'x'}}))

    def test_it_stops_before_anything_changes(self):
        for says, over in (('not the one', {'expect_base_url': 'https://other.example.com'}), ('no group', {'caller_group': 'Nobody'})):
            with self.assertRaises(RuntimeError) as why:
                bb.apply(dict(PROFILE, **over), self.receipt)
            self.assertIn(says, str(why.exception))
        for says, over in (('desktop_gate_addresses: never', {'desktop_gate_addresses': [THIN]}), ('could not sign in', {'desktop_gate_addresses': []}),
                           ('no networks', {'thin_gate_addresses': ['10.0.1.0/24']}), ('no networks', {'thin_gate_addresses': [7]}), ('caller_group', {'caller_group': ''}),
                           ('chat: client_id', {'chat': {**CHAT, 'logout_uri': 'http://chat/upstream/backchannel-logout/x'}}), ('chat: client_id', {'chat': 'x'}),
                           ('ends_otherwise', {'ends_otherwise': {'dms': ' '}}), ('uncounted', {'uncounted_administrators': 'akadmin'}),
                           ('name', {'name': "x'y"})):
            with self.assertRaises(ValueError) as why:
                bb.plan(dict(PROFILE, **over))
            self.assertIn(says, str(why.exception))
        self.t.Policy.create(name='browser-block-login', expression='return False')
        with self.assertRaises(RuntimeError):
            bb.apply(PROFILE, self.receipt)
        self.assertFalse(Path(self.receipt).exists())

    def test_the_rule_that_names_the_device_is_found_by_its_real_line(self):
        self.assertIn(bb.DEVICE_WRITE, self.p173.expression)
        file = ROOT / 'integrations/authentik/app-keys/app_keys.py'     # with P173's branch
        if file.exists():
            self.assertRegex(file.read_text(encoding='utf-8'), re.escape(bb.DEVICE_WRITE) + ' = device')

    def test_the_profile_in_the_readme_is_a_good_one(self):
        text = (SOURCE.parent / 'README.md').read_text(encoding='utf-8')
        bb.checked(json.loads(re.search(r'```json\n(.*?)```', text, re.S).group(1)))


if __name__ == '__main__':
    unittest.main()
