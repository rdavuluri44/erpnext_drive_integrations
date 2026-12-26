"""Run in `ak shell` on a throwaway authentik of the release we run (or the test one): everything is rolled back.

    BROWSER_BLOCK_DIR = '/data/browser-block'; exec(open(BROWSER_BLOCK_DIR + '/test_native.py').read())

Builds a sign-in and an authorization flow, applies browser_block_signin.py to every flow there is, and asks authentik's own policy
engine and planner, with its own request, session and login event: who is stopped, where, and with which text; that the mark
is made only by the caller group; that an error stops nobody without a mark; that rollback removes everything. It does not
show a real browser, a gate or a key phone: the README's list does. **Written without a server to try it on.**
"""
import json
import os
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from django.contrib.auth import login as django_login
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.middleware import SessionMiddleware
from django.db import transaction
from django.test import RequestFactory
from authentik.core.models import Application, Group, User
from authentik.events.models import Event
from authentik.events.signals import SESSION_LOGIN_EVENT
from authentik.flows.exceptions import FlowNonApplicableException
from authentik.flows.models import Flow, FlowDesignation, FlowStageBinding
from authentik.flows.planner import FlowPlan, FlowPlanner
from authentik.policies.engine import PolicyEngine
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
from authentik.stages.deny.models import DenyStage
from authentik.stages.dummy.models import DummyStage
from authentik.stages.user_login.models import UserLoginStage

HERE = Path(globals().get('BROWSER_BLOCK_DIR', '/data/browser-block'))
module = {'__name__': 'browser_block_signin'}
exec(compile((HERE / 'browser_block_signin.py').read_text(), 'browser_block_signin.py', 'exec'), module)
passed = []
THIN, DESKTOP, OUTSIDE = '10.0.1.250', '10.0.1.251', '203.0.113.7'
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


def refused_at_application(flow, user, made_from, used_from, device=None):
    http = request_from(made_from, user)
    django_login(http, user, backend='django.contrib.auth.backends.ModelBackend')
    event = Event.new('login', auth_method='auth_mfa', auth_method_args={'unformat_device': device} if device else {}).from_http(http, user=user)
    http.session[SESSION_LOGIN_EVENT] = event
    http.session.save()
    later = request_from(used_from, user)
    later.session = http.session
    try:
        FlowPlanner(flow).plan(later)
        return False
    except FlowNonApplicableException:
        return True


def call(app, caller, person, action, until=0, reason='test', token='t', **more):
    path = f'/api/v3/core/applications/{app.slug}/check_access/'
    engine = PolicyEngine(app, caller, request_from('127.0.0.1', caller, path=path, person=str(person.pk), action=action, until=str(until), reason=reason, token=token, **more))
    engine.use_cache = False
    engine.build()
    return engine.result.passing


tag = uuid4().hex[:8]
try:
    with transaction.atomic():
        issuers = Group.objects.create(name='issuers-' + tag)
        erp = User.objects.create(username='erp-' + tag, name='erp', type='service_account')
        erp.groups.add(issuers)
        listed = User.objects.create(username='listed-' + tag, name='listed', type='internal', attributes={'keep': 1})
        other = User.objects.create(username='other-' + tag, name='other', type='internal')
        login = UserLoginStage.objects.create(name='login-' + tag)
        flow = Flow.objects.create(slug='signin-' + tag, name='s', title='s', designation=FlowDesignation.AUTHENTICATION)
        names_device = ExpressionPolicy.objects.create(name='device-' + tag, expression='# ' + module['DEVICE_WRITE'] + '\nreturn False')
        gate = FlowStageBinding.objects.create(target=flow, stage=DenyStage.objects.create(name='gate-' + tag), order=10)
        PolicyBinding.objects.create(target=gate, policy=names_device, order=0)
        FlowStageBinding.objects.create(target=flow, stage=login, order=100)
        to_app = Flow.objects.create(slug='to-app-' + tag, name='a', title='a', designation=FlowDesignation.AUTHORIZATION)
        FlowStageBinding.objects.create(target=to_app, stage=DummyStage.objects.create(name='dummy-' + tag), order=0)
        profile = {'expect_base_url': os.environ.get('AUTHENTIK_WEB__BASE_URL', ''), 'thin_gate_addresses': [THIN], 'desktop_gate_addresses': [DESKTOP],
                   'caller_group': issuers.name, 'name': 'bb-' + tag}

        check(module['plan'](profile)['problems'] == [], 'plan finds no problem on this authentik')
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
            check(create_logout_token(client, 'https://x.invalid/', IDToken()._resolve_sub(client, listed)).count('.') == 2, 'a logout message for chat')
        stage = DenyStage.objects.get(name=f'bb-{tag}-refused')
        ours = FlowStageBinding.objects.get(target=flow, stage=stage)
        check(ours.order == 99, 'the refusal stands right before the login stage')
        app = Application.objects.get(slug=f'bb-{tag}-commands')

        for who in (listed, other):
            check(refused_at_login(ours, who, OUTSIDE) == (False, None), f'{who.name}: nobody is stopped by apply')
        check(not call(app, other, listed, 'block'), 'a person cannot mark')
        check(not call(app, other, other, 'end', sessions='all', at='1'), 'a person cannot end sessions')
        check(not call(app, erp, listed, 'block', token=None), 'not even the ERP\'s account without its token')
        admins = Group.objects.create(name='admins-' + tag, is_superuser=True)
        admin = User.objects.create(username='admin-' + tag, name='admin', type='internal')
        admin.groups.add(admins, issuers)
        check(not call(app, admin, listed, 'block', token=None) and not call(app, admin, listed, 'block'), 'an administrator is not heard, with or without a token')
        check(call(app, erp, other, 'end', sessions='all', at='1') and call(app, erp, other, 'end', sessions=str(uuid4())), 'the ERP\'s account ends sessions of anybody')
        check(call(app, erp, listed, 'block'), 'the ERP\'s account marks')
        listed = User.objects.get(pk=listed.pk)
        check(listed.attributes.get('keep') == 1 and listed.attributes.get(module['ATTRIBUTE']), 'the mark, beside what was there')

        texts = module['TEXTS']
        check(refused_at_login(ours, listed, OUTSIDE) == (True, texts['desktop']), 'a PC browser is refused, with its text in the plan')
        check(refused_at_login(ours, listed, OUTSIDE, ANDROID) == (True, texts['phone']), 'a phone\'s browser too, with its text')
        check(refused_at_login(ours, listed, OUTSIDE, device='qr')[0], 'a QR sign-in outside a gate too')
        for address, device in ((THIN, None), (DESKTOP, None), (DESKTOP, 'qr'), (OUTSIDE, 'phone'), (OUTSIDE, 'tablet')):
            check(not refused_at_login(ours, listed, address, device=device)[0], f'let in: {address} {device}')
        check(not refused_at_login(ours, other, OUTSIDE)[0], 'nobody else')

        for made, used, device, want in ((OUTSIDE, OUTSIDE, None, True), (DESKTOP, DESKTOP, None, False), (DESKTOP, OUTSIDE, None, True), (THIN, DESKTOP, None, True),
                                         (OUTSIDE, OUTSIDE, 'phone', False)):
            check(refused_at_application(to_app, listed, made, used, device) == want, f'application: made {made}, used {used}, {device}: refused {want}')
        check(not refused_at_application(to_app, other, OUTSIDE, OUTSIDE), 'application: nobody else')

        check(call(app, erp, listed, 'block', until=int(time.time()) + 600), 'a pass')
        check(not refused_at_login(ours, listed, OUTSIDE)[0] and not refused_at_application(to_app, listed, OUTSIDE, OUTSIDE), 'it lets in everywhere')
        check(call(app, erp, listed, 'block', until=int(time.time()) - 5), 'its end')
        check(refused_at_login(ours, listed, OUTSIDE) == (True, texts['pass']), 'and then its text')
        check(not call(app, erp, listed, 'block', until=int(time.time()) + 100000), 'no pass longer than a day')

        module['off']()
        check(refused_at_login(ours, listed, OUTSIDE) == (False, None) and not refused_at_application(to_app, listed, OUTSIDE, OUTSIDE), 'off() frees everybody')
        module['on_again']()
        check(refused_at_login(ours, listed, OUTSIDE)[0], 'on_again()')
        for policy in ExpressionPolicy.objects.filter(name__in=(f'bb-{tag}-login', f'bb-{tag}-application')):
            ExpressionPolicy.objects.filter(pk=policy.pk).update(expression='return 1 / 0')
        check(not refused_at_login(ours, listed, OUTSIDE)[0] and not refused_at_application(to_app, other, OUTSIDE, OUTSIDE), 'a broken policy locks nobody out')
        ExpressionPolicy.objects.filter(name__startswith=f'bb-{tag}-').update(expression=module['HEAD'] + 'return False')
        check(module['rollback'](receipt) == 'rolled back', 'rollback')
        check(not ExpressionPolicy.objects.filter(name__startswith='bb-' + tag).exists() and not DenyStage.objects.filter(pk=stage.pk).exists()
              and not Application.objects.filter(pk=app.pk).exists(), 'everything it made is gone')
        check(module['ATTRIBUTE'] not in User.objects.get(pk=listed.pk).attributes, 'and the marks')
        raise Rollback
except Rollback:
    pass
finally:
    module['_forget_plans']()
check(not User.objects.filter(username__endswith='-' + tag).exists(), 'all throwaway objects rolled back')
print(json.dumps({'passed': len(passed), 'checks': passed}, indent=1))
