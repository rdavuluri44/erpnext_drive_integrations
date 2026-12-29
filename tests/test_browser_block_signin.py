"""P198: the browser block at the sign-in service (integrations/authentik/browser-block), with stand-ins for authentik.

These checks fail if anybody is stopped while the switch is off, or by a policy or a switch that breaks; if anybody, also a new
account or an administrator, gets in while it is on by a browser, a phone's browser whatever it calls itself, a QR sign-in or an Apple passkey outside a
gate, an ended or too long pass, or a session carried out of a gate; if a gate, the phone app's own key or a live pass does
not let in; if anybody but the ERP's account can switch or give a pass; if an administrator can be exempt; if the switch leaves
something open and does not say so; if the refusal can stand
before the step that names the device; or if off() or rollback() leaves somebody stopped. `test_native.py` in that folder
runs the same policies in a real authentik. Written with AI assistance (Claude).
"""
import contextlib
import copy
import datetime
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
MAIL_RETURN = 'https://erp.example.com/mail-signed-in'
PROFILE = {'erp_clients': ['erp', 'gateway'], 'app_returns': {'mail': [MAIL_RETURN]}, 'chat': CHAT, 'expect_base_url': BASE, 'thin_gate_addresses': [THIN], 'desktop_gate_addresses': [DESKTOP], 'caller_group': 'Issuers'}
PC = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140'
ANDROID = 'Mozilla/5.0 (Linux; Android 16) Chrome/140 Mobile'
IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) Mobile/15E148 Safari'
MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari'
MARK = {'since': 'x', 'until': 0, 'by': 'erp', 'reason': 'x'}
PK = itertools.count(100)


SINCE = 'unformat-chat-since'


def bb_kept(case):
    """The sessions that chat was not told of yet."""
    return [row for key, rows in case.kept.items() if key.startswith('unformat-chats-') for row in rows]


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
        if key == 'groups__name':
            return any(group.name == want for group in getattr(row, 'groups', ()))
        *path, last = key.split('__')
        test = last if last in ('in', 'isnull', 'gte') else None
        for part in path + ([] if test else [last]):
            row = getattr(row, part, None)
        if test == 'in':
            return row in list(want) or getattr(row, 'pk', None) in [getattr(w, 'pk', w) for w in want]
        if test == 'gte':
            return row >= want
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
            User=Rows(), Group=Rows(attributes={}), Application=Rows(provider=None, policy_engine_mode='any'), Provider=Rows(), Session=Rows(), Flow=Rows(policy_engine_mode='any'),
            Bound=Rows(evaluate_on_plan=False, re_evaluate_policies=True, policy_engine_mode='any'), Policy=Rows(execution_logging=False),
            PolicyBinding=Rows(enabled=True, negate=False, failure_result=False), Deny=Rows(), Login=Rows(), Other=Rows(),
            OAuth=Rows(logout_uri='', grant_types=['authorization_code', 'refresh_token']), Access=Rows(session=None), Refresh=Rows(session=None), Device=Rows(session=None))
        cascade = lambda table, key: lambda gone: [r.delete() for r in list(table) if getattr(r, key, None) is gone]
        t.Bound.gone.append(cascade(t.PolicyBinding, 'target'))
        t.Policy.gone.append(cascade(t.PolicyBinding, 'policy'))
        t.Application.gone.append(cascade(t.PolicyBinding, 'target'))
        t.Session.gone.append(cascade(t.Access, 'session'))
        manager = lambda rows: types.SimpleNamespace(objects=rows)

        class Application(Row):
            objects = t.Application
        self.app_class = Application
        self.logins = Rows()        # authentik's log of logins
        self.events, self.left, self.cache_seconds, self.chat, self.chat_says = [], [], 0, [], 200
        self.kept = {SINCE: 1}        # it has remembered for long
        t.OAuth.create(client_id='chat', name='Chat')
        for name in ('erp', 'gateway', 'mail'):
            t.OAuth.create(client_id=name, name=name, logout_uri='https://x.example.com/out')
        for table in (t.Access, t.Refresh, t.Device):
            table.defaults['provider'] = types.SimpleNamespace(client_id='erp')

        def post(url, data, timeout, allow_redirects):
            if self.chat_says is None:
                raise OSError('down')
            if data['logout_token'] == 'check':
                return types.SimpleNamespace(status_code=400 if self.chat_says == 200 else self.chat_says)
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
            'authentik.events.models': dict(Event=types.SimpleNamespace(objects=self.logins, new=lambda action, **kw: types.SimpleNamespace(
                from_http=lambda http, user: self.events.append(kw), save=lambda: self.events.append(kw)))),
            'authentik.events.signals': dict(get_login_event=lambda what: what.event),
            'authentik.root.middleware': dict(ClientIPMiddleware=types.SimpleNamespace(get_client_ip=lambda http: http.address)),
            'authentik.lib.config': dict(CONFIG=types.SimpleNamespace(get_int=lambda key: self.cache_seconds)),
            'django.db': dict(transaction=types.SimpleNamespace(atomic=contextlib.nullcontext)),
            'django.core.cache': dict(cache=types.SimpleNamespace(keys=lambda pattern: ['plan'], delete_many=lambda keys: self.left.append('plans'), get=self.kept.get,
                                                                  set=lambda key, value, seconds: self.kept.update({key: value}), add=lambda key, value, seconds: self.kept.setdefault(key, value), delete=lambda key: self.kept.pop(key, None))),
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
        return self.t.User.create(groups=groups, username=name, is_superuser=admin, is_active=True, type=type, attributes={'mail': name}, is_authenticated=True,
                                  all_groups=lambda: groups)

    def switch(self, on=True):
        """The state as the ERP's call leaves it once everything is done."""
        self.t.Group.filter(name='browser-block-everybody').delete()
        self.t.Group.create(name='browser-block-everybody', is_superuser=False, attributes={bb.ATTRIBUTE: {
            'on': on, 'since': 'x', 'by': 'erp', 'after': 10 ** 9, 'again': [], 'owed': []}})

    def state(self):
        return self.t.Group.get(name='browser-block-everybody').attributes[bb.ATTRIBUTE]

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

    def application(self, user, event, address=OUTSIDE, agent=PC, client='erp', back='https://erp.example.com/x', owner=None, **kw):
        http = self.http(address, agent, event)
        if owner is not None:
            http.session = {'authenticatedsession': types.SimpleNamespace(user=owner, uuid='u')}
        context = {'goauthentik.io/providers/oauth2/params': types.SimpleNamespace(client_id=client, redirect_uri=back)} if client else {}
        request = types.SimpleNamespace(user=user, http_request=http, context=context, obj=self.flows['to-app'])
        refused, self.said = self.run_policy('application', request, **kw)
        return refused

    def call(self, person=0, action='pass', until=0, reason='ERP', caller=None, path=None, app=None, auth='Bearer t', **over):
        app = app or self.app_class(self.t.Application, slug='browser-block-commands')
        path = path or '/api/v3/core/applications/browser-block-commands/check_access/'
        http = self.http(path=path, user=caller or self.erp, auth=auth, **{'person': str(getattr(person, 'pk', person)), 'action': action, 'until': str(until), 'reason': reason, **over})
        done, said = self.run_policy('command', types.SimpleNamespace(user=http.user, http_request=http, context={}, obj=app))
        return done, (said or [''])[0].rpartition(' ')[2]


class AnAppPassword(Authentik):
    def test_an_application_that_gives_a_token_without_a_sign_in_is_named(self):
        bb.apply(PROFILE, self.receipt)
        before = bb.check(PROFILE)
        for grants in (['authorization_code', 'password'], ['something new'], [], None):
            self.t.OAuth.get(client_id='mail').grant_types = grants
            (found,) = [line for line in bb.check(PROFILE) if line not in before]
            self.assertTrue(found.startswith('mail (mail): may give a token without a sign-in'), found)
            self.assertEqual(bb.plan(PROFILE)['no_sign_in'], [found])
            self.assertEqual(bb.check({**PROFILE, 'no_sign_in': {'mail': 'why'}}), before)
        with self.assertRaisesRegex(ValueError, 'no_sign_in'):
            bb.checked({**PROFILE, 'no_sign_in': {'mail': ''}})


class WhileItIsOff(Authentik):
    def test_nobody_is_stopped(self):
        for state in (None, False):
            if state is not None:
                self.switch(state)
            self.mark(self.anna)                     # a pass that ended stops nobody either
            for user, address, agent, device in itertools.product((self.staff, self.anna), (OUTSIDE, THIN, DESKTOP, None), (PC, ANDROID, '', None), (None, 'qr', 'apple', 'phone')):
                self.assertEqual(self.login(user, address, agent, device), (False, None))
                self.assertFalse(self.application(user, self.event(address, device), address, agent))
            self.assertFalse(self.application(self.staff, None))
        self.assertEqual((self.events, self.left), ([], []))

    def test_also_when_the_switch_cannot_be_read(self):
        self.switch()
        nobody = types.SimpleNamespace(pk=None)
        self.assertEqual((self.login(nobody)[0], self.application(nobody, None)), (False, False))
        for name in ('User', 'Group'):
            with mock.patch.object(self.modules['authentik.core.models'], name, None):
                self.assertFalse(self.login(self.staff)[0])
                self.assertFalse(self.application(self.staff, self.event()))
        for odd in ('x', {'on': 1}, {'on': 'yes'}, None):
            self.t.Group.get(name='browser-block-everybody').attributes = {bb.ATTRIBUTE: odd}
            self.assertFalse(self.login(self.staff)[0], odd)

    def test_nor_by_a_policy_that_breaks(self):
        """authentik takes failure_result for an error, and false for anything odd: both let pass."""
        bb.apply(PROFILE, self.receipt)
        for b in self.t.PolicyBinding:
            if b.policy.name == 'browser-block-login':
                self.assertEqual((b.negate, b.failure_result), (False, False), 'the stage does not show: the sign-in goes on')
            if b.policy.name == 'browser-block-application':
                self.assertEqual((b.negate, b.failure_result), (True, True))


class WhileItIsOn(Authentik):
    def setUp(self):
        super().setUp()
        self.switch()

    def test_it_holds_for_everybody_and_for_a_new_account_at_once(self):
        new = self.person('new today', False)
        guest = self.person('from outside', False, type='external')
        robot = self.person('robot', False, type='service_account')
        for user in (self.staff, self.anna, self.bina, new, guest, robot):      # an API token runs no flow; a robot in a browser is refused
            self.assertEqual(self.login(user), (True, bb.TEXTS['desktop']), user.username)
            self.assertTrue(self.application(user, self.event()), user.username)
            self.assertFalse(self.login(user, DESKTOP)[0])
        self.staff.attributes = 'broken'
        self.assertTrue(self.login(self.staff)[0], 'an odd note is no pass')

    def test_an_account_the_operator_exempted_and_never_an_administrator(self):
        reader = self.person('archive-reader', False)
        profile = {**PROFILE, 'exempt': {'archive-reader': 'reads the mail archive', 'anna': 'x'}}
        self.assertEqual(self.login(reader, profile=profile), (False, None))
        self.assertFalse(self.application(reader, self.event(), profile=profile))
        self.assertTrue(self.login(reader)[0])
        self.assertTrue(self.login(self.anna, profile=profile)[0])
        said = '; '.join(bb.plan({**profile, 'exempt': {**profile['exempt'], 'erp': 'x', 'nobody': 'x'}})['problems'])
        for name in ('anna', 'erp', 'nobody'):
            self.assertIn(f"exempt: '{name}'", said)
        self.assertNotIn('archive-reader', said)
        # After the move to full-rights nobody has full rights in daily work: the group says who is an administrator.
        self.t.Group.create(name='authentik Admins', is_superuser=False)
        carl = self.person('carl', False, groups=['authentik Admins'])
        profile['exempt'] = {'carl': 'x'}
        self.assertTrue(self.login(carl, profile=profile)[0])
        self.assertIn("exempt: 'carl'", '; '.join(bb.plan(profile)['problems']))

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

    def test_the_apps_key_opens_the_apps_own_sign_ins_and_nothing_else(self):
        for device in ('phone', 'tablet'):
            event = self.event(device=device)
            for client, back in (('erp', 'x'), ('gateway', 'x'), ('chat', 'x'), ('mail', MAIL_RETURN)):
                self.assertFalse(self.application(self.staff, event, agent=ANDROID, client=client, back=back), client)
            for client, back in (('drive', MAIL_RETURN), ('mail', 'https://mail.example.com/'), ('mail', MAIL_RETURN + '/x'), ('dms', 'x'), (None, None)):
                self.assertTrue(self.application(self.staff, event, agent=ANDROID, client=client, back=back), (client, back))
                self.assertEqual(self.said, [bb.TEXTS['phone']])
        self.assertEqual(self.left, [], "the app's own session stays")
        self.assertFalse(self.application(self.staff, self.event(DESKTOP, 'phone'), DESKTOP, client='drive'), 'behind a gate everything opens')
        self.mark(self.staff, until=int(time.time()) + 60)
        self.assertFalse(self.application(self.staff, self.event(device='phone'), client='drive'), 'a live pass')

    def test_what_the_phones_browser_had_open_ends_too(self):
        phone = self.t.Session.create(user=self.staff, event=self.event(device='phone'))
        desk = self.t.Session.create(user=self.staff, event=self.event(DESKTOP))
        for session, names in ((phone, ('erp', 'chat', 'mail', 'drive', 'dms')), (desk, ('mail', 'drive'))):
            for name in names:
                self.t.Refresh.create(user=self.staff, session=session, provider=types.SimpleNamespace(client_id=name))
        for name in ('mail', 'chat'):
            self.t.Refresh.create(user=self.staff, session=None, provider=types.SimpleNamespace(client_id=name),
                                  _id_token=json.dumps({'claims': {'unformat_device': 'phone'}}))
        self.assertTrue(self.call(self.staff)[0])
        self.assertEqual([(t.session, t.provider.client_id) for t in self.t.Refresh],
                         [(phone, 'erp'), (phone, 'chat'), (desk, 'mail'), (desk, 'drive'), (None, 'chat')], 'a mail token does not say whose it is')
        self.t.Refresh.create(user=self.staff, session=phone, provider=types.SimpleNamespace(client_id='mail'))
        self.assertTrue(self.call(self.staff)[0])
        self.assertIn((phone, 'mail'), [(t.session, t.provider.client_id) for t in self.t.Refresh], 'only once at each end')

    def apple(self, *kinds, profile=None):
        self.t.Group.filter(name='Apples').first() or self.t.Group.create(name='Apples', is_superuser=False)
        self.profile = {**PROFILE, 'apple_group': 'Apples'}
        self.state()['apple'] = list(kinds)
        return self.person('apple' + str(next(PK)), False, groups=['Apples'])

    def test_the_apple_groups_exception(self):
        member = self.apple('phone', 'mac')
        for agent, kind in ((IPHONE, 'phone'), (MAC, 'mac')):
            for on in ([], ['phone'], ['mac'], ['phone', 'mac']):
                self.state()['apple'] = on
                self.assertEqual(self.login(member, agent=agent, device='apple', profile=self.profile)[0], kind not in on, (kind, on))
                self.assertEqual(self.application(member, self.event(device='apple'), agent=agent, profile=self.profile), kind not in on, (kind, on))
        self.assertIn({'result': 'apple', 'where': 'login', 'device': 'mac', 'app': 'browser-block'}, self.events)
        self.assertEqual(self.login(member, agent=IPHONE, device='apple')[0], True, 'no group in the profile: nobody has it')
        for user, agent, device, why in ((member, PC, 'apple', 'the iPhone scanned a code on a PC'), (member, ANDROID, 'apple', 'no Apple device'), (member, None, 'apple', 'says nothing'),
                                         (member, IPHONE, None, 'another key'), (member, MAC, 'qr', 'another key'), (self.staff, IPHONE, 'apple', 'not in the group'),
                                         (self.anna, MAC, 'apple', 'an administrator who is not in the group')):
            self.assertTrue(self.login(user, agent=agent, device=device, profile=self.profile)[0], why)
            self.assertTrue(self.application(user, self.event(device=device), agent=agent, profile=self.profile), why)
        member.groups = Rows()
        self.assertTrue(self.application(member, self.event(device='apple'), agent=IPHONE, profile=self.profile), 'out of the group: at once')

    def test_an_apple_switch_that_goes_off_ends_what_is_open_and_nobody_elses(self):
        member = self.apple()
        with mock.patch.object(bb, 'checked', lambda p, real=bb.checked: real({**p, 'apple_group': 'Apples'})):
            self.assertTrue(self.call(0, 'everybody', apple='phone,mac')[0])

            def opened(user, agent, device='apple'):
                event = self.event(device=device)
                event.context['http_request'] = {'user_agent': agent}
                return self.t.Session.create(user=user, event=event)
            phone, mac, pc, other = opened(member, IPHONE), opened(member, MAC), opened(member, PC), opened(self.staff, IPHONE)
            self.chat.clear()
            self.assertTrue(self.call(0, 'everybody', apple='phone,mac')[0])
            self.assertEqual(len(self.t.Session), 4, 'nothing changed')
            self.assertTrue(self.call(0, 'everybody', apple='phone')[0])
            self.assertEqual(list(self.t.Session), [phone, other])
            self.assertEqual([c[3] for c in self.chat], ['sub-' + member.username], "everybody else's chat goes on")
            member.groups = Rows()
            self.assertTrue(self.call(0, 'everybody', apple='phone')[0])
            self.assertEqual(list(self.t.Session), [other], 'who left the group')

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

    def test_a_refused_application_ends_only_that_session_in_chat_and_no_other_token(self):
        gone = self.t.Session.create(user=self.staff, event=self.event(), session=types.SimpleNamespace(session_key='k1'))
        self.t.Refresh.create(user=self.staff, session=gone)
        phone_mail = self.t.Refresh.create(user=self.staff, session=None)
        self.assertTrue(self.application(self.staff, self.event()))
        self.assertEqual((list(self.t.Session), list(self.t.Refresh)), ([], [phone_mail]))
        self.assertEqual(self.chat, [(CHAT['logout_uri'], 'chat', CHAT['issuer'], 'sub-staff', 'k1')])

    def test_an_error_opens_nothing(self):
        self.modules['authentik.root.middleware'].ClientIPMiddleware.get_client_ip = lambda http: 1 / 0
        self.assertTrue(self.login(self.staff)[0])
        self.assertTrue(self.application(self.staff, self.event(THIN)))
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
            'acting': 'Sign in as yourself.',
            'erp-desktop': 'This PC could not be confirmed. Close ERP Desktop and open it again. If it still fails, tell your administrator.'})
        erp = (ROOT / 'erpnext_drive_integrations/portal/browser_block.py').read_text(encoding='utf-8')
        self.assertEqual(len(bb.TEXTS), 6)
        for name, text in bb.TEXTS.items():
            if name != 'acting':
                self.assertIn(f"'{text}'", erp)
        rules = (ROOT / 'erpnext_drive_integrations/custom_hr/owner_rules.py').read_text(encoding='utf-8')
        self.assertIn("You cannot open the Desk as {name}. " + bb.TEXTS['acting'], rules)


class ActingAsSomebody(Authentik):
    def test_it_opens_nothing_but_the_erps_own_refusal_switch_or_no_switch(self):
        for on in (None, True, False):
            if on is not None:
                self.switch(on)
            for client in ('drive', 'mail', 'chat', None):
                for active in (True, False):
                    self.assertTrue(self.application(self.staff, self.event(DESKTOP), DESKTOP, client=client, owner=self.anna, active=active), (on, client))
                    self.assertEqual(self.said, ['Sign in as yourself.'])
            self.assertFalse(self.application(self.staff, self.event(DESKTOP), DESKTOP, owner=self.anna), 'the ERP says it with the name')
            self.assertFalse(self.application(self.anna, self.event(DESKTOP), DESKTOP, client='drive', owner=self.anna))
        self.assertEqual(self.left, [], "the administrator's own session goes on")
        self.assertIn({'result': 'refused', 'where': 'acting', 'by': 'anna', 'app': 'browser-block'}, self.events)

    def test_it_is_kept_for_the_owner(self):
        for user in (self.staff, self.staff, self.bina):
            self.application(user, self.event(), client='drive', owner=self.anna)
        self.assertEqual([one['as'] for one in self.anna.attributes['unformat_acted_as']], ['staff', 'bina'])
        self.assertEqual((self.anna.attributes['mail'], self.staff.attributes), ('anna', {'mail': 'staff'}))
        self.modules['authentik.core.models'].User = None
        self.assertTrue(self.application(self.staff, self.event(), client='drive', owner=self.anna), 'refused all the same')

    def test_planted_entries_do_not_silence_it(self):
        now = int(time.time())
        noted = lambda: [one['as'] for one in self.anna.attributes['unformat_acted_as'] if abs(one['at'] - now) < 60]
        for planted in ([{'as': 'staff', 'at': 'x'}], [{'as': 'staff', 'at': now + 3600}], [{'as': 'staff', 'at': True}], [{'as': 'staff'}], 'x', {'as': 'staff'},
                        [{'as': ['staff'], 'at': now}], [{'as': f'decoy{n}', 'at': now + 10 ** 6} for n in range(20)]):
            self.anna.attributes = {'unformat_acted_as': planted}
            self.assertTrue(self.application(self.staff, self.event(), client='drive', owner=self.anna))
            self.assertEqual(noted(), ['staff'], planted)
            self.assertEqual(len(self.anna.attributes['unformat_acted_as']), 1, 'what is odd is dropped')

    def test_it_holds_one_entry_for_each_person_and_far_more_than_twenty(self):
        now = int(time.time())
        self.anna.attributes = {'unformat_acted_as': [{'as': f'p{n}', 'at': now - 5000 + n} for n in range(499)] + [{'as': 'staff', 'at': now - 700}, {'as': 'staff', 'at': now - 900}]}
        self.application(self.staff, self.event(), client='drive', owner=self.anna)
        kept = self.anna.attributes['unformat_acted_as']
        self.assertEqual((len(kept), kept[0]['as'], [one['as'] for one in kept].count('staff'), kept[-1]['as']), (500, 'p0', 1, 'staff'))
        self.application(self.bina, self.event(), client='drive', owner=self.anna)
        kept = self.anna.attributes['unformat_acted_as']
        self.assertEqual((len(kept), kept[0]['as'], kept[-1]['as'] in ('bina', 'staff')), (500, 'p1', True), 'the oldest goes, never the newest')


class TheErpsCall(Authentik):
    def test_the_owner_asks_beforehand_whether_their_own_session_would_be_let_in(self):
        uuid = lambda n: f'0000000{n}-0000-4000-8000-000000000000'
        for n, address, device, good in ((1, DESKTOP, None, True), (2, THIN, None, True), (3, OUTSIDE, None, False), (4, OUTSIDE, 'phone', False), (5, '10.0.1.99', None, False)):
            self.t.Session.create(user=self.anna, uuid=uuid(n), event=self.event(address, device))
            self.assertEqual(self.call(self.anna, 'mine', sessions=uuid(n))[0], good, (address, device))
        for sessions in ('', 'all', uuid(9), uuid(1)[:-1]):
            self.assertFalse(self.call(self.anna, 'mine', sessions=sessions)[0], sessions)
        self.assertFalse(self.call(self.staff, 'mine', sessions=uuid(1))[0], "somebody else's")
        self.assertEqual(len(self.t.Session), 5)

    def test_the_owner_asks_beforehand_whether_each_gate_was_used_lately(self):
        gate = lambda name, **kw: self.call(0, 'gate', gate=name, **kw)[0]
        now = datetime.datetime.now(datetime.timezone.utc)
        self.assertEqual((gate('desktop'), gate('thin', used='0'), gate('thin', used='1')), (False, False, False), 'nobody came through')
        self.logins.create(**{**vars(self.event(DESKTOP)), 'created': now - datetime.timedelta(days=8)})
        self.logins.create(**{**vars(self.event(DESKTOP)), 'action': 'login_failed', 'created': now})
        self.logins.create(**{**vars(self.event(OUTSIDE)), 'created': now})
        self.assertFalse(gate('desktop'), 'too long ago, no login, another address')
        self.logins.create(**{**vars(self.event(DESKTOP)), 'created': now - datetime.timedelta(days=6)})
        self.assertEqual((gate('desktop'), gate('thin', used='1'), gate('thin', used='0')), (True, False, False), 'one gate says nothing of the other')
        self.logins.create(**{**vars(self.event(THIN)), 'created': now})
        self.assertTrue(gate('thin', used='1'))
        for name in ('', 'exempt', 'texts', 'erp_clients'):
            self.assertFalse(gate(name, used='0'), name)
        call = lambda used: self.run_policy('command', types.SimpleNamespace(user=self.erp, context={}, obj=self.app_class(self.t.Application, slug='browser-block-commands'), http_request=self.http(
            path='/api/v3/core/applications/browser-block-commands/check_access/', user=self.erp, auth='Bearer t', person='', action='gate', gate='thin', used=used, reason='x')),
            {**PROFILE, 'thin_gate_addresses': []})[0]
        self.assertEqual((call('0'), call('1')), (True, False), 'without thin clients no gate for them is needed')

    def test_a_passs_end_ends_what_is_not_allowed(self):
        self.staff.attributes['app_keys'] = {'1': 'kept'}
        sessions = {name: self.t.Session.create(user=self.staff, event=event) for name, event in (
            ('browser', self.event()), ('thin', self.event(THIN)), ('phone', self.event(device='phone')), ('qr', self.event(device='qr')), ('old', None))}
        other = self.t.Session.create(user=self.anna, event=self.event())
        for session in [*sessions.values(), None]:
            for table in (self.t.Refresh, self.t.Device, self.t.Access):
                table.create(user=self.staff, session=session)
        self.t.Refresh.create(user=self.anna, session=None)
        self.switch()
        self.assertEqual(self.call(self.staff), (True, 'BROWSER_BLOCK_OK'))
        self.assertEqual([s for s in self.t.Session], [sessions['thin'], sessions['phone'], other])
        for table in (self.t.Refresh, self.t.Device, self.t.Access):
            self.assertEqual({r.session for r in table if r.user is self.staff}, {sessions['thin'], sessions['phone']})
        self.assertEqual(len([r for r in self.t.Refresh if r.user is self.anna]), 1)
        mark = self.staff.attributes[bb.ATTRIBUTE]
        self.assertEqual((mark['until'], mark['by'], mark['reason'], mark['ended'], mark['chat']), (0, 'erp', 'ERP', True, True))
        self.assertEqual([c[1:] for c in self.chat], [('chat', CHAT['issuer'], 'sub-staff', None)], 'all of the person: old chat sign-ins too')
        self.assertTrue(self.login(self.staff)[0])
        self.assertEqual(self.staff.attributes['app_keys'], {'1': 'kept'})

    def test_the_switch_ends_what_is_open_for_everybody_once(self):
        thin, browser, hers = (self.t.Session.create(user=u, event=e) for u, e in (
            (self.staff, self.event(THIN)), (self.staff, self.event()), (self.anna, self.event())))
        passed = self.t.Session.create(user=self.bina, event=self.event())
        robot = self.t.Refresh.create(user=self.erp, session=None)
        self.mark(self.bina, until=int(time.time()) + 600)
        self.assertEqual(self.call(0, 'everybody'), (True, 'BROWSER_BLOCK_OK'))
        self.assertEqual(list(self.t.Session), [thin, passed], 'a live pass goes on')
        self.assertEqual(list(self.t.Refresh), [robot], 'a program has its token still')
        self.assertEqual(sorted(c[3] for c in self.chat), ['sub-anna', 'sub-staff'])
        self.assertTrue(self.login(self.staff)[0])
        late = self.t.Refresh.create(user=self.staff, session=None)
        self.assertTrue(self.call(0, 'everybody')[0])
        self.assertIn(late, self.t.Refresh, 'the same call again ends nothing')
        self.assertEqual(self.call(0, 'nobody'), (True, 'BROWSER_BLOCK_OK'))
        self.assertFalse(self.login(self.staff)[0])
        again = self.t.Session.create(user=self.staff, event=self.event())
        self.assertTrue(self.call(0, 'everybody')[0])
        self.assertNotIn(again, self.t.Session, 'what was opened while it was off')

    def test_the_switch_says_what_is_not_done_yet_and_goes_on_there(self):
        for user in (self.anna, self.bina, self.staff):
            self.t.Session.create(user=user, event=self.event())
        ticks = itertools.count(time.time(), 5)
        with mock.patch.object(time, 'time', side_effect=lambda: next(ticks)):
            self.assertEqual(self.call(0, 'everybody'), (False, 'more'))
        self.assertTrue(self.login(self.staff)[0], 'it holds all the same')
        self.assertGreater(len(self.t.Session), 0)
        self.assertEqual(self.call(0, 'everybody'), (True, 'BROWSER_BLOCK_OK'))
        self.assertEqual(len(self.t.Session), 0)

    def test_the_switch_and_a_chat_that_does_not_answer(self):
        self.chat_says = None
        self.assertEqual(self.call(0, 'everybody'), (False, 'chat'))
        self.assertEqual(len(self.state()['owed']), 3)
        kept = self.t.Refresh.create(user=self.staff, session=None)
        self.chat_says = 200
        self.assertTrue(self.call(0, 'everybody')[0])
        self.assertEqual((self.state()['owed'], len(self.chat)), ([], 3))
        self.assertIn(kept, self.t.Refresh)

    def test_one_person_whose_end_fails_is_tried_again_and_stops_nobody_elses(self):
        for user in (self.anna, self.staff):
            self.t.Session.create(user=user, event=self.event())
        real = self.t.Refresh.filter

        def broken(**want):
            if want.get('user') is self.anna:
                raise OSError('x')
            return real(**want)
        with mock.patch.object(self.t.Refresh, 'filter', broken):
            self.assertEqual(self.call(0, 'everybody'), (False, 'again'))
        self.assertEqual(self.state()['again'], [self.anna.pk])
        self.assertEqual([s for s in self.t.Session if s.user is self.staff], [])
        self.assertTrue(self.call(0, 'everybody')[0])
        self.assertEqual(self.state()['again'], [])

    def test_switched_off_here_the_erp_hears_it(self):
        bb.apply(PROFILE, self.receipt)
        with mock.patch.object(bb, 'expression', lambda *a, real=bb.expression: real(a[0], a[1], False)):
            self.assertEqual(self.call(0, 'everybody'), (False, 'off-here'))
            self.assertEqual(self.login(self.staff), (False, None))
        self.t.Session.create(user=self.staff, event=self.event())
        self.call(0, 'everybody')
        late = self.t.Session.create(user=self.staff, event=self.event())
        bb.off(), bb.on_again()
        self.assertTrue(self.call(0, 'everybody')[0])
        self.assertNotIn(late, self.t.Session, 'what was opened while it was off here')

    def test_a_pass_ends_nothing_and_its_end_does(self):
        self.t.Session.create(user=self.staff, event=self.event())
        now = int(time.time())
        self.assertTrue(self.call(self.staff, until=now - 1)[0])
        self.assertEqual(len(self.t.Session), 1, 'the switch is off')
        self.switch()
        self.assertTrue(self.call(self.staff, until=now + 3600)[0])
        self.assertEqual(len(self.t.Session), 1)
        self.assertTrue(self.call(self.staff, until=now - 1)[0])
        self.assertEqual(len(self.t.Session), 0)

    def test_tokens_without_a_session_go_once_at_each_passs_end(self):
        self.switch()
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
        self.switch()
        for says in (None, 400):
            self.chat_says = says
            self.assertEqual(self.call(self.staff), (False, 'chat'))
            self.assertTrue(self.login(self.staff)[0], 'refused all the same')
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
            self.assertEqual((bb_kept(self), self.staff.attributes), ([], {'mail': 'staff'}))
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
        self.assertEqual((self.left_of(self.staff), self.chat[-1][3:]), ([1, 1, 1, 1], ('sub-staff', 'key-a')), 'by its key now: the new sign-in keeps its chat')
        self.assertTrue(self.call(self.staff, 'end', sessions='all', at=200)[0])
        self.assertEqual(self.left_of(self.staff), [0, 0, 0, 0])

    def signed_in(self, c, device=None, at=1000, user=None, key=True):
        """A session as authentik has it, whose login event is in the log; and what it opened. The token's time is the login's."""
        user, moment = user or self.staff, datetime.datetime.fromtimestamp(at, datetime.timezone.utc)
        event = self.event(device=device, created=moment, user=types.SimpleNamespace(pk=user.pk))
        self.logins.append(event)
        session = self.opened(user, c)
        session.event = event
        for table in (self.t.Refresh, self.t.Access):
            for token in table.filter(session=session):
                token.auth_time = moment
        return session

    def test_the_kill_switch_ends_everything_but_the_phones_own(self):
        phone, mail = self.signed_in('a', 'phone', 1000), self.signed_in('b', 'phone', 1001)     # the app, and its mail in the phone's browser
        for c, device in (('c', None), ('d', 'qr'), ('e', 'tablet'), ('f', 'apple')):
            self.signed_in(c, device, 1010 + ord(c))
        hers = self.signed_in('0', None, 1000, self.anna)
        moment = lambda at: datetime.datetime.fromtimestamp(at, datetime.timezone.utc)
        loose = [self.t.Refresh.create(user=self.staff, session=None, auth_time=moment(at)) for at in (1001, 1010 + ord('c'), 5)]
        self.logins.append(self.event(created=moment(5), user=types.SimpleNamespace(pk=self.staff.pk)))
        self.assertEqual(self.call(self.staff, 'end', sessions='others', at=2000), (True, 'BROWSER_BLOCK_OK'))
        self.assertEqual(list(self.t.Session), [phone, mail, hers])
        for table in (self.t.Refresh, self.t.Device, self.t.Access):
            self.assertEqual([t.session for t in table if t.session], [phone, mail, hers])
        self.assertEqual([t in self.t.Refresh for t in loose], [True, False, False], "the phone's mail goes on after its sign-in there is over")
        self.assertEqual([c[4] for c in self.chat], ['key-c', 'key-d', 'key-e', 'key-f'], "each by its name: the phone's chat stays")
        self.signed_in('9', None, 2100)
        self.assertTrue(self.call(self.staff, 'end', sessions='others', at=2000)[0])
        self.assertEqual(self.left_of(self.staff)[0], 3, 'asked again: a computer signed in since stays')

    def test_the_kill_switch_says_what_is_left(self):
        self.signed_in('c'), self.signed_in('d')
        self.chat_says = None
        self.assertEqual(self.call(self.staff, 'end', sessions='others', at=2000), (False, 'chat'))
        self.assertEqual((self.left_of(self.staff), len(self.chat)), ([0, 0, 0, 0], 0))
        self.chat_says = 200
        self.assertTrue(self.call(self.staff, 'end', sessions='others', at=2000)[0])
        self.assertEqual([c[4] for c in self.chat], ['key-c', 'key-d'])
        odd = self.signed_in('a', 'phone')
        with mock.patch.dict(vars(self.modules['authentik.events.signals']), get_login_event=lambda what: 1 / 0):
            self.assertFalse(self.call(self.staff, 'end', sessions='others', at=3000)[0], 'not read: it could be the phone')
        self.assertIn(odd, self.t.Session)

    def test_a_sign_in_without_its_event_is_kept_and_said_unless_everything_goes(self):
        odd = self.signed_in('a', 'phone')
        odd.event = None
        loose = self.t.Refresh.create(user=self.staff, session=None, auth_time=datetime.datetime.fromtimestamp(7, datetime.timezone.utc))
        self.signed_in('c')
        self.assertEqual(self.call(self.staff, 'end', sessions='others', at=2000), (False, 'chat'))
        self.assertEqual((list(self.t.Session), loose in self.t.Refresh, [c[4] for c in self.chat]), ([odd], True, ['key-c']))
        self.assertEqual(bb.logins_missing(), {'sessions': 1, 'sessions_without': 1, 'tokens': 1, 'tokens_without': 1})
        self.assertTrue(self.call(self.staff, 'end', sessions='all', at=2000)[0])
        self.assertEqual(self.left_of(self.staff), [0, 0, 0, 0])

    def used(self, session, at=1000):
        """An application's sign-in in this session, as authentik runs our policy on it."""
        http = self.http(event=session.event)
        http.session = type('S', (dict,), {'session_key': session.session.session_key})(authenticatedsession=session)
        self.run_policy('application', types.SimpleNamespace(user=session.user, http_request=http, context={}, obj=self.flows['to-app']))
        return session

    def test_a_chat_whose_session_was_over_before_ends_too_and_never_the_phones(self):
        """Signed out, run out, or ended by the app-keys rule before the ERP asks."""
        gone, phone, named = (self.used(self.signed_in(c, device)) for c, device in (('c', None), ('a', 'phone'), ('d', 'qr')))
        hers = self.used(self.signed_in('0', None, 1000, self.anna))
        for session in (gone, phone, named, hers):
            session.delete()
        self.assertTrue(self.call(self.staff, 'end', sessions=named.uuid)[0])
        self.assertEqual([c[3:] for c in self.chat], [('sub-staff', 'key-d')])
        self.chat_says = 500
        self.assertEqual(self.call(self.staff, 'end', sessions='others', at=2000), (False, 'chat'), 'said, not silent')
        self.chat_says = 200
        self.assertTrue(self.call(self.staff, 'end', sessions='others', at=2000)[0])
        self.assertEqual([c[3:] for c in self.chat if c[4] != 'key-d'], [('sub-staff', 'key-c')] * 2)
        self.assertTrue(self.call(self.staff, 'end', sessions='others', at=2000)[0])
        self.assertEqual(len(self.chat), 3, 'once')
        self.assertEqual(bb_kept(self), [phone.uuid, hers.uuid])

    def test_what_is_remembered_for_chat_stops_nobody(self):
        self.assertFalse(self.application(self.staff, self.event()), 'no session to read: nothing is kept, nobody is refused')
        self.assertEqual(self.kept, {SINCE: 1})

    def test_until_it_has_remembered_for_long_enough_not_all_is_said_to_be_done(self):
        del self.kept[SINCE]
        self.used(self.signed_in('c'))
        self.assertAlmostEqual(self.kept[SINCE], time.time(), delta=5)
        others = lambda: self.call(self.staff, 'end', sessions='others', at=2000)
        self.assertEqual((others(), len(self.t.Session)), ((False, 'chat'), 0), 'it ends what it can, and says that it is not all')
        self.kept[SINCE] = time.time() - 90 * 86400 - 5
        self.assertTrue(others()[0])
        self.kept.clear()
        self.assertFalse(others()[0], 'a cache that was emptied begins again')
        self.chat.clear()
        self.assertEqual(self.chat, [], 'nothing ends by itself')
        self.chat_says = 500
        self.assertIn('staff', bb.end_old_chats(PROFILE))
        self.assertFalse(others()[0])
        self.chat_says = 200
        self.assertEqual(bb.end_old_chats(PROFILE), [])
        self.assertIn(('sub-staff', None), [c[3:] for c in self.chat])
        self.assertTrue(others()[0])

    def test_without_chat_the_sessions_are_remembered_all_the_same(self):
        """Otherwise a thin client's Desk would look like an unlock that was left behind."""
        now = time.time()
        run, quiet = self.run_policy, {**PROFILE, 'chat': False}
        self.run_policy = lambda kind, request: run(kind, request, quiet)
        desk, unlock, before = (self.gate(self.signed_in(c, None, now - at)) for c, at in (('a', 900), ('b', 600), ('c', 9000)))
        for table in (self.t.Refresh, self.t.Device, self.t.Access):
            del table[:]
        self.used(desk)
        self.kept[SINCE] = now - 5000
        self.assertEqual(bb_kept(self), [desk.uuid])
        self.assertTrue(self.call(self.staff, 'end', sessions='unlocks', at=int(now))[0])
        self.assertEqual(list(self.t.Session), [desk, before], 'one from before anything was remembered may be a Desk')

    def test_an_all_asked_again_spares_a_chat_whose_newer_session_is_over(self):
        self.signed_in('c', None, 1000)
        self.chat_says = None
        self.assertFalse(self.call(self.staff, 'end', sessions='all', at=2000)[0])
        self.chat_says = 200
        self.used(self.signed_in('d', 'phone', 2100)).delete()       # let back in, signed in, that session has run out
        self.assertTrue(self.call(self.staff, 'end', sessions='all', at=2000)[0])
        self.assertEqual([c[4] for c in self.chat], ['key-c'], 'never everything of the person')

    def test_an_all_asked_again_is_whole_only_when_every_earlier_chat_is_known(self):
        self.signed_in('b', None, 2100)      # signed in again after it
        for since, whole in ((time.time() - 5000, False), (time.time() - 91 * 86400, True)):
            self.kept[SINCE] = since
            self.chat.clear()
            self.assertEqual(self.call(self.staff, 'end', sessions='all', at=2000)[0], whole)
            self.assertEqual((self.left_of(self.staff), self.chat), ([1, 1, 0, 1], []), 'the new sign-in and its chat stay; a code for a device names no time')

    def test_the_unlocks_of_a_thin_client_go_with_its_desk_and_end_nothing_themselves(self):
        now = time.time()
        at_gate = lambda c, at: self.gate(self.signed_in(c, None, at))
        desk, unlock, just_now, reading = at_gate('a', now - 9000), at_gate('b', now - 600), at_gate('c', now - 5), at_gate('d', now - 700)
        phone, pc = self.signed_in('e', 'phone', now - 8000), self.signed_in('f', None, now - 500)
        for session in (unlock, just_now, reading, pc):
            for table in (self.t.Refresh, self.t.Device, self.t.Access):
                table.filter(session=session).delete()
        self.used(reading)
        everyone = [desk, unlock, just_now, reading, phone, pc]
        self.assertEqual(list(self.t.Session), everyone, 'an unlock is a sign-in here and ends nothing')
        self.assertTrue(self.call(self.staff, 'end', sessions=desk.uuid)[0])
        self.assertEqual(list(self.t.Session), [just_now, reading, phone, pc])
        unlock = at_gate('b', now - 600)
        [t.filter(session=unlock).delete() for t in (self.t.Refresh, self.t.Device, self.t.Access)]
        self.assertTrue(self.call(self.staff, 'end', sessions='unlocks', at=int(now))[0], "the Desk's own sign-out")
        self.assertEqual(list(self.t.Session), [just_now, reading, phone, pc])

    def gate(self, session):
        session.event.client_ip = THIN
        return session

    def test_everything_asked_again_leaves_a_later_sign_in(self):
        self.signed_in('a', 'phone', 1000), self.signed_in('b', 'phone', 2100)
        self.assertTrue(self.call(self.staff, 'end', sessions='all', at=2000)[0])
        self.assertEqual([len(t.filter(user=self.staff)) for t in (self.t.Session, self.t.Refresh, self.t.Access)], [1, 1, 1])

    def test_an_end_that_names_nothing_right_is_refused(self):
        good = self.opened(self.staff, 'a').uuid
        for sessions, at in (('', ''), ('all', ''), ('all', 'x'), ('all', '-1'), ('others', ''), ('others', 'x'), (good + ',', ''), (good.upper(), ''), (good + '\n', ''), (good + ',all', '1'), ("x' or 1", '')):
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
        self.assertFalse(self.login(self.staff)[0])

    def test_only_the_erps_own_account_with_its_token_is_heard(self):
        """A link opened by a signed-in administrator carries the cookie, never the header: it changes nothing."""
        pc = self.opened(self.staff, 'a')
        helper = self.person('helper', False, type='service_account')
        admin = self.person('admin', True, type='service_account')
        member = self.person('member', False, groups=['Issuers'])
        both = self.person('both', True, groups=['Issuers'])
        for caller, auth in ((self.erp, None), (self.erp, ''), (self.erp, 'Basic t'), (self.erp, 'Bearer '), (self.anna, None), (self.anna, 'Bearer t'),
                             (helper, 'Bearer t'), (admin, 'Bearer t'), (member, 'Bearer t'), (both, 'Bearer t'), (both, None)):
            for action, more in (('everybody', {}), ('nobody', {}), ('pass', {}), ('end', {'sessions': pc.uuid}), ('end', {'sessions': 'all', 'at': '100'})):
                self.assertEqual(self.call(self.staff, action, caller=caller, auth=auth, **more), (False, 'caller'), (caller.username, auth, action))
        self.assertEqual((self.left_of(self.staff), self.staff.attributes), ([1, 1, 1, 1], {'mail': 'staff'}))
        self.assertTrue(self.call(self.staff, auth='bearer t')[0], 'the word in any case, as authentik reads it')

    def test_it_is_only_that_applications_access_check(self):
        for over in (dict(path='/api/v3/core/applications/'), dict(path='/api/v3/policies/all/x/test/'), dict(app=self.app_class(self.t.Application, slug='erp')),
                     dict(app=self.flows['to-app'])):
            self.assertEqual(self.call(self.staff, **over), (False, ''))
            self.assertEqual(self.call(0, 'everybody', **over), (False, ''))
        self.assertNotIn(bb.ATTRIBUTE, self.staff.attributes)
        self.assertFalse(self.login(self.staff)[0])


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
        groups = len(self.t.Group)
        self.switch()
        self.assertEqual(bb.rollback(self.receipt), 'rolled back')
        self.assertEqual(len(self.t.Group), groups)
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
        self.switch()
        self.assertTrue(self.login(self.staff)[0])
        bb.let_in('staff', 2)                        # nothing was noted on them before
        self.assertEqual(self.login(self.staff), (False, None))
        self.assertEqual(self.staff.attributes[bb.ATTRIBUTE]['by'], 'server')
        with self.assertRaises(ValueError):
            bb.let_in('staff', 25)
        bb.unmark('staff')
        self.assertTrue(self.login(self.staff)[0])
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

    def test_who_signed_in_only_with_a_browser(self):
        iphone, now = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) Mobile/15E148 Safari', datetime.datetime.now(datetime.timezone.utc)
        reader, gone = self.person('reader', False), self.person('gone', False)
        gone.is_active = False
        for user, address, device, agent, days in ((self.staff, OUTSIDE, None, iphone, 1), (self.staff, OUTSIDE, 'qr', PC, 3), (self.staff, OUTSIDE, None, ANDROID, 31),
                                                   (self.anna, OUTSIDE, None, PC, 1), (self.anna, DESKTOP, None, PC, 2), (self.bina, OUTSIDE, 'phone', ANDROID, 1),
                                                   (reader, OUTSIDE, None, PC, 1), (gone, OUTSIDE, None, PC, 1), (self.erp, OUTSIDE, None, '', 1)):
            event = self.event(address, device, user={'pk': user.pk}, created=now - datetime.timedelta(days=days))
            event.context['http_request'] = {'user_agent': agent}
            list.append(self.logins, event)
        got = bb.browser_only({**PROFILE, 'exempt': {'reader': 'x'}})
        self.assertEqual((got['apple_only'], got['group_without_apple']), ({}, []))
        self.assertEqual(got['refused'], {'staff': {'logins': 2, 'last': (now - datetime.timedelta(days=1)).isoformat(), 'devices': {'iPhone': 1, 'Windows PC': 1}}})
        self.t.Group.create(name='Apples')
        in_it, without = (self.person(n, False, groups=['Apples']) for n in ('in it', 'without'))
        for user, device, agent in ((in_it, 'apple', iphone), (reader, None, MAC), (without, 'phone', ANDROID)):
            event = self.event(OUTSIDE, device, user={'pk': user.pk}, created=now)
            event.context['http_request'] = {'user_agent': agent}
            list.append(self.logins, event)
        got = bb.browser_only({**PROFILE, 'apple_group': 'Apples'})
        self.assertEqual(sorted(got['refused']), ['reader', 'staff'])
        self.assertEqual((got['apple_only'], got['group_without_apple']), ({'in it': {'in_group': True, 'devices': {'iPhone': 1}}}, ['without']))
        for agent, kind in ((iphone, 'iPhone'), ('iPad; CPU OS 18', 'iPad'), (ANDROID, 'Android phone'), ('Linux; Android 16; SM-X200', 'Android tablet'), (PC, 'Windows PC'),
                            ('Macintosh; Intel Mac OS X', 'Mac or iPad'), ('X11; Linux x86_64', 'Linux PC'), (None, 'not known')):
            self.assertEqual(bb.kind_of(agent), kind)

    def test_applications_without_a_logout_address_are_reported(self):
        self.t.OAuth.create(client_id='dms', name='Documents')
        bb.apply(PROFILE, self.receipt)
        self.assertEqual(bb.check(PROFILE), ['Documents (dms): no logout address; a browser signed in there may stay so'])
        self.assertEqual(bb.check({**PROFILE, 'ends_otherwise': {'dms': 'its own session of a day'}}), [])
        self.assertEqual(len(bb.plan({**PROFILE, 'chat': False})['stay_signed_in']), 2)
        self.assertIn("no application has the client id 'x' (chat)", bb.plan({**PROFILE, 'chat': {**CHAT, 'client_id': 'x'}})['problems'])
        for profile in ({**PROFILE, 'chat': None}, {k: v for k, v in PROFILE.items() if k != 'chat'}):
            with self.assertRaises(ValueError) as wrong:
                bb.checked(profile)
            self.assertIn('or false where this site has no chat', str(wrong.exception))
        chat, = [p for p in self.t.OAuth if p.client_id == 'chat']
        chat.redirect_uris = ['https://chat-auth.example.com/upstream/callback/01KBCHATSS0PR0V1DERAAAAAAA']
        self.assertIn('chat is false, but chat returns to a chat sign-in service', bb.plan({**PROFILE, 'chat': False})['problems'])
        self.assertEqual(bb.plan(PROFILE)['problems'], [])

    def test_the_check_says_when_chat_cannot_be_told(self):
        bb.apply(PROFILE, self.receipt)
        for says, answer in ((None, 'OSError'), (404, '404'), (502, '502')):
            self.chat_says = says
            self.assertEqual(bb.check(PROFILE), [f'chat: its sign-in service does not answer from here as it should ({answer}, not 400): nothing could end chat'])
            self.assertEqual(bb.plan(PROFILE)['problems'], [], 'it may be down just now')
        self.assertEqual((bb.plan({**PROFILE, 'chat': False})['chat'], self.chat), ([], []))

    def test_it_stops_before_anything_changes(self):
        for says, over in (('client id', {'erp_clients': ['erp', 'typo']}), ('client id', {'app_returns': {'typo': [MAIL_RETURN]}}), ('not the one', {'expect_base_url': 'https://other.example.com'}), ('no group', {'caller_group': 'Nobody'})):
            with self.assertRaises(RuntimeError) as why:
                bb.apply(dict(PROFILE, **over), self.receipt)
            self.assertIn(says, str(why.exception))
        for says, over in (('erp_clients', {'erp_clients': []}), ('app_returns', {'app_returns': {'mail': []}}), ('app_returns: never', {'app_returns': {'erp': [MAIL_RETURN]}}), ('desktop_gate_addresses: never', {'desktop_gate_addresses': [THIN]}), ('could not sign in', {'desktop_gate_addresses': []}),
                           ('no networks', {'thin_gate_addresses': ['10.0.1.0/24']}), ('no networks', {'thin_gate_addresses': [7]}), ('caller_group', {'caller_group': ''}),
                           ('chat: client_id', {'chat': {**CHAT, 'logout_uri': 'http://chat/upstream/backchannel-logout/x'}}), ('chat: client_id', {'chat': 'x'}),
                           ('ends_otherwise', {'ends_otherwise': {'dms': ' '}}), ('exempt', {'exempt': ['reader']}), ('exempt', {'exempt': {'reader': ' '}}),
                           ('name', {'name': "x'y"})):
            with self.assertRaises(ValueError) as why:
                bb.plan(dict(PROFILE, **over))
            self.assertIn(says, str(why.exception))
        self.t.Policy.create(name='browser-block-login', expression='return False')
        with self.assertRaises(RuntimeError):
            bb.apply(PROFILE, self.receipt)
        self.assertFalse(Path(self.receipt).exists())

    def test_a_group_without_an_account_that_may_call_stops_it_too(self):
        """Every one of the ERP's calls would be refused, and nobody would notice."""
        bb.apply(PROFILE, self.receipt)
        self.assertEqual(bb.check(PROFILE), [])
        for change in ({'is_active': False}, {'type': 'internal'}, {'type': 'internal_service_account'}, {'is_superuser': True}, {'all_groups': lambda: Rows()}):
            with self.subTest(change), mock.patch.dict(self.erp.__dict__, change):
                self.assertFalse(self.call(self.staff)[0], 'the call is refused, so the check must say it')
                for said in (bb.check(PROFILE), bb.plan(PROFILE)['problems']):
                    self.assertTrue(any("nobody in the group 'Issuers' may call" in line for line in said), said)
                with self.assertRaises(RuntimeError):
                    bb.apply(PROFILE, self.receipt)
        self.assertEqual(bb.check(PROFILE), [])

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
