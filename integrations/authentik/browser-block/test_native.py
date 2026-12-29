"""Run in `ak shell` on a throwaway authentik of the release we run (or the test one): everything is rolled back.

    BROWSER_BLOCK_DIR = '/data/browser-block'; exec(open(BROWSER_BLOCK_DIR + '/test_native.py').read())

Builds a sign-in and an authorization flow, applies browser_block_signin.py to every flow there is, and asks authentik's own policy
engine and planner, with its own request, session and login event: who is stopped, where, and with which text; that only
the caller group's account switches and gives a pass; that a broken policy stops nobody; that rollback removes everything. It does not
show a real browser, a gate or a key phone: the README's list does. On a test site run it when nobody works there: it asks for the end of everybody's browser sign-ins before it rolls back.
It needs `AUTHENTIK_WEB__BASE_URL` (an https address) and `AUTHENTIK_CACHE__TIMEOUT_POLICIES=0`. The workflow "Real authentik" runs it.
"""
import json
import os
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from django.contrib.auth import login as django_login
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.middleware import SessionMiddleware
from django.db import transaction
from django.test import RequestFactory
from authentik.core.models import Application, Group, User
from authentik.events.models import Event, EventAction
from authentik.events.signals import SESSION_LOGIN_EVENT
from authentik.flows.exceptions import FlowNonApplicableException
from authentik.flows.models import Flow, FlowDesignation, FlowStageBinding
from authentik.flows.planner import FlowPlan, FlowPlanner
from authentik.policies.engine import PolicyEngine
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
from authentik.providers.oauth2.models import OAuth2Provider, RedirectURI, RedirectURIMatchingMode
from authentik.providers.oauth2.views.authorize import PLAN_CONTEXT_PARAMS
from authentik.stages.deny.models import DenyStage
from authentik.stages.dummy.models import DummyStage
from authentik.stages.user_login.models import UserLoginStage

HERE = Path(globals().get('BROWSER_BLOCK_DIR', '/data/browser-block'))
module = {'__name__': 'browser_block_signin'}
exec(compile((HERE / 'browser_block_signin.py').read_text(), 'browser_block_signin.py', 'exec'), module)
passed = []
THIN, DESKTOP, OUTSIDE = '10.0.1.250', '10.0.1.251', '203.0.113.7'
IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) Mobile/15E148 Safari'
PC, ANDROID = 'Mozilla/5.0 (Windows NT 10.0) Chrome/140', 'Mozilla/5.0 (Linux; Android 16) Chrome/140 Mobile'


def check(condition, name):
    assert condition, name
    passed.append(name)


class Rollback(Exception):
    pass


def request_from(address, user=None, agent=PC, path='/', token=None, **get):
    http = RequestFactory().get(path, get, REMOTE_ADDR=address, HTTP_USER_AGENT=agent, **({'HTTP_AUTHORIZATION': 'Bearer ' + token} if token else {}))
    SessionMiddleware(lambda _: None).process_request(http)
    http.user = user or AnonymousUser()
    return http


def refused_at_login(binding, user, address, agent=PC, device=None):
    """(refused, text), as the flow executor's re-evaluation asks it (flows/markers.py)."""
    plan = FlowPlan(flow_pk=binding.target.pk.hex)
    plan.context = {'pending_user': user, 'auth_method_args': {'unformat_device': device} if device else {}}
    engine = PolicyEngine(binding, user)
    engine.use_cache = False
    engine.request.set_http_request(request_from(address, agent=agent))
    engine.request.context['flow_plan'] = plan
    engine.request.context.update(plan.context)
    engine.build()
    return engine.result.passing, plan.context.get('deny_message')


def refused_at_application(flow, user, made_from, used_from, device=None, agent=PC, client=None, back='', owner=None):
    http = request_from(made_from, user, agent=agent)
    django_login(http, user, backend='django.contrib.auth.backends.ModelBackend')
    event = Event.new(EventAction.LOGIN, auth_method='auth_mfa', auth_method_args={'unformat_device': device} if device else {}).from_http(http, user=user)
    http.session[SESSION_LOGIN_EVENT] = event
    http.session.save()
    later = request_from(used_from, user, agent=agent)
    later.session = http.session
    if owner is not None:         # as "impersonate" leaves it: the session is the administrator's, the request the person's
        later.session['authenticatedsession'] = SimpleNamespace(user=owner, uuid=uuid4())
    try:
        FlowPlanner(flow).plan(later, {PLAN_CONTEXT_PARAMS: SimpleNamespace(client_id=client or 'erp-' + tag, redirect_uri=back)})
        return False
    except FlowNonApplicableException:
        return True


def call(app, caller, person, action='pass', until=0, reason='test', token='t', **more):
    path = f'/api/v3/core/applications/{app.slug}/check_access/'
    engine = PolicyEngine(app, caller, request_from('127.0.0.1', caller, path=path, person=str(getattr(person, 'pk', 0)), action=action, until=str(until), reason=reason, token=token, **more))
    engine.use_cache = False
    engine.build()
    return engine.result.passing


tag = uuid4().hex[:8]
try:
    with transaction.atomic():
        issuers = Group.objects.create(name='issuers-' + tag)
        erp = User.objects.create(username='erp-' + tag, name='erp', type='service_account')
        erp.groups.add(issuers)
        apples = Group.objects.create(name='apples-' + tag)
        person = User.objects.create(username='person-' + tag, name='person', type='internal', attributes={'keep': 1})
        other = User.objects.create(username='other-' + tag, name='other', type='internal')
        login = UserLoginStage.objects.create(name='login-' + tag)
        flow = Flow.objects.create(slug='signin-' + tag, name='s', title='s', designation=FlowDesignation.AUTHENTICATION)
        names_device = ExpressionPolicy.objects.create(name='device-' + tag, expression='# ' + module['DEVICE_WRITE'] + '\nreturn False')
        gate = FlowStageBinding.objects.create(target=flow, stage=DenyStage.objects.create(name='gate-' + tag), order=10)
        PolicyBinding.objects.create(target=gate, policy=names_device, order=0)
        FlowStageBinding.objects.create(target=flow, stage=login, order=100)
        to_app = Flow.objects.create(slug='to-app-' + tag, name='a', title='a', designation=FlowDesignation.AUTHORIZATION)
        FlowStageBinding.objects.create(target=to_app, stage=DummyStage.objects.create(name='dummy-' + tag), order=0)
        back = 'https://erp.example.com/mail-signed-in'
        for name in ('erp-', 'mail-'):
            OAuth2Provider.objects.create(name=name + tag, client_id=name + tag, authorization_flow=to_app, grant_types=['authorization_code', 'refresh_token'],
                                          redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, back)])
        profile = {'erp_clients': ['erp-' + tag], 'app_returns': {'mail-' + tag: [back]}, 'expect_base_url': os.environ.get('AUTHENTIK_WEB__BASE_URL', ''), 'thin_gate_addresses': [THIN], 'desktop_gate_addresses': [DESKTOP],
                   'caller_group': issuers.name, 'name': 'bb-' + tag, 'apple_group': apples.name, 'chat': False}

        found = module['plan'](profile)['problems']
        check(found == [], f'plan finds no problem on this authentik: {found}')
        receipt = Path(tempfile.mkdtemp()) / 'receipt.json'
        module['apply'](profile, receipt)
        left = module['check'](profile)
        check(all('no logout address' in line for line in left), 'apply, then check names only applications without a logout address')
        print(json.dumps({'look at how each of these ends': left}, indent=1))
        # What chat is told (tell_chat): the parts of authentik it is made of. Whether chat takes it: README, line 7.
        from authentik.providers.oauth2.id_token import IDToken
        from authentik.providers.oauth2.models import OAuth2Provider
        from authentik.providers.oauth2.utils import create_logout_token
        client = OAuth2Provider.objects.exclude(signing_key=None).first()
        if client is not None:
            check(create_logout_token(client, 'https://x.invalid/', IDToken()._resolve_sub(client, person)).count('.') == 2, 'a logout message for chat')
        stage = DenyStage.objects.get(name=f'bb-{tag}-refused')
        ours = FlowStageBinding.objects.get(target=flow, stage=stage)
        check(ours.order == 99, 'the refusal stands right before the login stage')
        app = Application.objects.get(slug=f'bb-{tag}-commands')

        for who in (person, other):
            check(refused_at_login(ours, who, OUTSIDE) == (False, None), f'{who.name}: nobody is stopped by apply')
        check(not call(app, other, None, 'everybody'), 'a person cannot switch')
        check(not call(app, other, other, 'end', sessions='all', at='1'), 'a person cannot end sessions')
        check(not call(app, erp, None, 'everybody', token=None), 'not even the ERP\'s account without its token')
        admins = Group.objects.create(name='admins-' + tag, is_superuser=True)
        admin = User.objects.create(username='admin-' + tag, name='admin', type='internal')
        admin.groups.add(admins, issuers)
        check(not call(app, admin, None, 'everybody', token=None) and not call(app, admin, None, 'everybody'), 'an administrator is not heard, with or without a token')
        check(call(app, erp, other, 'end', sessions='all', at='1') and call(app, erp, other, 'end', sessions=str(uuid4())), 'the ERP\'s account ends sessions of anybody')
        module['browser_only'](profile)
        check(True, 'the report before the switch reads this authentik')
        # On a test site with many sessions this goes on for some calls; everything is rolled back.
        check(any(call(app, erp, None, 'everybody', apple='phone,mac') for _ in range(20)), 'the ERP\'s account switches it on for everybody')
        state = Group.objects.get(name=f'bb-{tag}-everybody').attributes[module['ATTRIBUTE']]
        check(state['on'] is True and not state['again'] and not state['owed'], 'and it is whole')

        texts = module['TEXTS']
        new = User.objects.create(username='new-' + tag, name='new', type='internal')
        for who in (person, other, admin, new):
            check(refused_at_login(ours, who, OUTSIDE) == (True, texts['desktop']), f'{who.name}: a PC browser is refused, with its text in the plan')
        check(refused_at_login(ours, person, OUTSIDE, ANDROID) == (True, texts['phone']), 'a phone\'s browser too, with its text')
        check(refused_at_login(ours, person, OUTSIDE, device='qr')[0], 'a QR sign-in outside a gate too')
        for address, device in ((THIN, None), (DESKTOP, None), (DESKTOP, 'qr'), (OUTSIDE, 'phone'), (OUTSIDE, 'tablet')):
            check(not refused_at_login(ours, person, address, device=device)[0], f'let in: {address} {device}')

        for made, used, device, want in ((OUTSIDE, OUTSIDE, None, True), (DESKTOP, DESKTOP, None, False), (DESKTOP, OUTSIDE, None, True), (THIN, DESKTOP, None, True),
                                         (OUTSIDE, OUTSIDE, 'phone', False)):
            check(refused_at_application(to_app, person, made, used, device) == want, f'application: made {made}, used {used}, {device}: refused {want}')

        for client, address, want in (('mail-' + tag, back, False), ('mail-' + tag, 'https://mail.example.com/', True), ('drive', back, True)):
            check(refused_at_application(to_app, person, OUTSIDE, OUTSIDE, 'phone', ANDROID, client, address) == want, f'the app\'s key at {client} back to {address}: refused {want}')
        check(refused_at_application(to_app, person, DESKTOP, DESKTOP, client='drive', owner=admin), 'an administrator acting as somebody opens no Drive')
        check([one['as'] for one in User.objects.get(pk=admin.pk).attributes['unformat_acted_as']] == [person.username], 'and it is kept for the owner')
        check(not call(app, erp, person, 'mine', sessions=str(uuid4())), 'a session that is not there')
        check(not call(app, erp, person, 'gate', gate='nothing', used='0'), 'a gate that is none')

        check(refused_at_login(ours, person, OUTSIDE, IPHONE, 'apple')[0], 'an iPhone of somebody who is not in the Apple group')
        person.groups.add(apples)
        check(not refused_at_login(ours, person, OUTSIDE, IPHONE, 'apple')[0], 'in the group: let in')
        check(not refused_at_application(to_app, person, OUTSIDE, OUTSIDE, 'apple', IPHONE), 'and at an application')
        check(refused_at_login(ours, person, OUTSIDE, PC, 'apple')[0], 'not on a PC')
        check(any(call(app, erp, None, 'everybody', apple='mac') for _ in range(20)), 'the iPhone\'s switch off')
        check(refused_at_login(ours, person, OUTSIDE, IPHONE, 'apple')[0], 'then not on an iPhone')

        check(call(app, erp, person, until=int(time.time()) + 600), 'a pass')
        person = User.objects.get(pk=person.pk)
        check(person.attributes.get('keep') == 1 and person.attributes.get(module['ATTRIBUTE']), 'it is noted beside what was there')
        check(not refused_at_login(ours, person, OUTSIDE)[0] and not refused_at_application(to_app, person, OUTSIDE, OUTSIDE), 'it lets in everywhere')
        check(refused_at_login(ours, other, OUTSIDE)[0], 'nobody else')
        check(call(app, erp, person, until=int(time.time()) - 5), 'its end')
        check(refused_at_login(ours, person, OUTSIDE) == (True, texts['pass']), 'and then its text')
        check(not call(app, erp, person, until=int(time.time()) + 100000), 'no pass longer than a day')
        module['let_in'](other.username, 1)
        check(not refused_at_login(ours, other, OUTSIDE)[0], 'let_in() on the server')

        module['off']()
        check(refused_at_login(ours, person, OUTSIDE) == (False, None) and not refused_at_application(to_app, person, OUTSIDE, OUTSIDE), 'off() frees everybody')
        check(not call(app, erp, None, 'everybody'), 'and the ERP hears it')
        module['on_again']()
        check(refused_at_login(ours, person, OUTSIDE)[0], 'on_again()')
        for policy in ExpressionPolicy.objects.filter(name__in=(f'bb-{tag}-login', f'bb-{tag}-application')):
            ExpressionPolicy.objects.filter(pk=policy.pk).update(expression='return 1 / 0')
        check(not refused_at_login(ours, person, OUTSIDE)[0] and not refused_at_application(to_app, person, OUTSIDE, OUTSIDE), 'a broken policy locks nobody out')
        ExpressionPolicy.objects.filter(name__startswith=f'bb-{tag}-').update(expression=module['HEAD'] + 'return False')
        check(module['rollback'](receipt) == 'rolled back', 'rollback')
        check(not ExpressionPolicy.objects.filter(name__startswith='bb-' + tag).exists() and not DenyStage.objects.filter(pk=stage.pk).exists()
              and not Application.objects.filter(pk=app.pk).exists() and not Group.objects.filter(name=f'bb-{tag}-everybody').exists(), 'everything it made is gone')
        check(module['ATTRIBUTE'] not in User.objects.get(pk=person.pk).attributes, 'and the passes')
        raise Rollback
except Rollback:
    pass
finally:
    module['_forget_plans']()
check(not User.objects.filter(username__endswith='-' + tag).exists(), 'all throwaway objects rolled back')
print(json.dumps({'passed': len(passed), 'checks': passed}, indent=1))
print('NATIVE_OK', len(passed))
