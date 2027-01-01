"""The passkey page on a REAL authentik of the release we run (P198). Only on a throwaway one: it makes accounts, flows and applications.

    SIGNIN_PAGE_THROWAWAY=yes ak shell -c "exec(open('/signin-page/test_native.py').read())"            # the rules
    SIGNIN_PAGE_THROWAWAY=yes ak shell -c "FOR_BROWSER = True; exec(open('/signin-page/test_native.py').read())"   # leaves it standing for test_page.py

It goes through authentik's own authorization page, flow executor, check of a passkey (made here in software) and sessions.
`.github/workflows/full-rights-real.yml` runs it with the pinned image. The browser block and the app-keys rules are stood in for by
rules of the same places and forms: on the answer of the key, after the key (it writes into the login), before the login, after the login. Written with AI assistance (Claude).
"""
import base64
import hashlib
import json
import os
import struct
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, quote, urlencode, urlsplit

import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.test import Client, RequestFactory
from django.utils import timezone

from authentik.brands.models import Brand
from authentik.core.models import Application, AuthenticatedSession, Group, User
from authentik.events.models import Event
from authentik.flows.models import Flow, FlowStageBinding, Stage
from authentik.flows.planner import FlowPlan
from authentik.lib.config import CONFIG
from authentik.policies import process
from authentik.policies.dummy.models import DummyPolicy
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
from authentik.policies.types import PolicyRequest
from authentik.providers.oauth2.models import AccessToken, AuthorizationCode, OAuth2Provider, RedirectURI, RedirectURIMatchingMode
from authentik.root.middleware import SessionMiddleware
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice, WebAuthnDeviceType
from authentik.stages.deny.models import DenyStage
from authentik.stages.identification.models import IdentificationStage
from authentik.stages.user_login.models import UserLoginStage
from authentik.tenants.utils import get_current_tenant

if os.environ.get('SIGNIN_PAGE_THROWAWAY') != 'yes':
    raise SystemExit('only on a throwaway authentik: SIGNIN_PAGE_THROWAWAY=yes')

HERE, RECOVERY = Path('/signin-page'), Path('/invite-recovery/native_recovery.py')
BROWSER = bool(globals().get('FOR_BROWSER'))
HOST = 'localhost' if BROWSER else 'testserver'
BRAND = 'localhost:9000' if BROWSER else HOST          # authentik compares the brand with the host and its port
BASE = 'https://sso.example.com'
os.environ['AUTHENTIK_WEB__BASE_URL'] = BASE
CONFIG.set('cache.timeout_policies', 0)
process.CACHE_TIMEOUT = 0
module = {'__name__': 'signin_page'}
exec(compile((HERE / 'signin_page.py').read_text(), 'signin_page.py', 'exec'), module)
GOOGLE, FOREIGN, OTHER_KIND = 'ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4', '08987058-cadc-4b81-b6e1-30de50dcbe96', 'd548826e-79b4-db40-a3d8-11116f7e8349'
# GOOGLE and OTHER_KIND are both approved (passkey-providers.json): the gate before the login step lets both through, so only the login rule tells them apart.
# A rule on the login step itself, in the form such rules have: the person, then the kind of the key that was proven, read from the database.
ELIGIBLE = '''
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
user = request.context.get("pending_user")
if not user or not user.pk or not user.is_active or user.username.startswith("unlisted"):
    return False
if user.username.startswith("broken"):
    raise ValueError("made up")
allowed = ["%s"] + (["%s"] if user.is_superuser else [])
plan = request.context.get("flow_plan")
ctx = plan.context if plan else request.context
args = ctx.get("auth_method_args") or {}
devices = list(args.get("mfa_devices") or [])
if isinstance(args.get("device"), WebAuthnDevice):
    devices.append(args["device"])
for device in devices:
    if isinstance(device, WebAuthnDevice):
        now = WebAuthnDevice.objects.filter(pk=device.pk, user=user, confirmed=True).first()
        if now and str(now.aaguid) in allowed:
            return True
return False
''' % (GOOGLE, OTHER_KIND)
BACK, OLD, NEW = 'https://x.example.com/back', 'today-signin', 'cloud-signin'
PAGE = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'
PHONE = 'Dalvik/2.1.0 (Linux; U; Android 15; Pixel 8 Build/AP4A.250105.002)'      # what Android writes for an app that names nothing
passed, failed = [], []


def check(condition, name):
    """Goes on after a failure: one run then shows everything."""
    (passed if condition else failed).append(name)
    print('ok' if condition else 'FAILED', name, flush=True)


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


class Passkey:
    """A passkey in software: authentik checks its real signature."""
    def __init__(self, aaguid=GOOGLE, seen=True):
        self.aaguid, self.seen, self.key, self.id, self.count, self.handle = aaguid, seen, ec.generate_private_key(ec.SECP256R1()), os.urandom(16), 0, None
        point = self.key.public_key().public_numbers()
        self.cose = bytes.fromhex('a5010203262001215820') + point.x.to_bytes(32, 'big') + bytes.fromhex('225820') + point.y.to_bytes(32, 'big')

    def answer(self, challenge):
        self.count += 1
        client = json.dumps({'type': 'webauthn.get', 'challenge': challenge, 'origin': 'http://testserver', 'crossOrigin': False}).encode()
        data = hashlib.sha256(HOST.encode()).digest() + (b'\x05' if self.seen else b'\x01') + struct.pack('>I', self.count)
        signature = self.key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {'id': b64(self.id), 'rawId': b64(self.id), 'type': 'public-key', 'clientExtensionResults': {},
                'response': {'authenticatorData': b64(data), 'clientDataJSON': b64(client), 'signature': b64(signature), 'userHandle': self.handle}}

    def kept_for(self, user, typed=True):
        WebAuthnDevice.objects.create(user=user, name='test', confirmed=True, credential_id=b64(self.id), public_key=b64(self.cose), rp_id=HOST, aaguid=self.aaguid,
                                      device_type=WebAuthnDeviceType.objects.get(aaguid=self.aaguid) if typed else None)
        return self


class Tab:
    """A browser (or the phone app) that starts a sign-in at the application and goes on until it is let in, refused or stuck."""
    def __init__(self, agent=PAGE, site='same-origin'):
        self.web, self.keys, self.flows, self.last = Client(**{k: v for k, v in (('HTTP_USER_AGENT', agent), ('HTTP_SEC_FETCH_SITE', site)) if v}), 0, [], {}

    def open(self, state='s', later=0, **more):
        self.address = '/application/o/authorize/?' + urlencode({'client_id': 'page-erp', 'response_type': 'code', 'scope': 'openid', 'redirect_uri': BACK, 'state': state, **more})
        return self.go(self.address, later)

    def go(self, address, later=0):
        """One address: the flow it leads to, or the code of the application."""
        now = timezone.now
        with mock.patch('django.utils.timezone.now', lambda: now() + timedelta(seconds=later)):
            answer = self.web.get(address)
        to = answer.headers.get('Location', '')
        self.code = parse_qs(urlsplit(to).query).get('code', [None])[0] if to.startswith(BACK) else None
        self.flow, self.query = (urlsplit(to).path.split('/')[3], urlsplit(to).query) if to.startswith('/if/flow/') else (None, '')
        self.state = parse_qs(urlsplit(to).query).get('state', [None])[0] if self.code else None
        if self.flow:
            self.flows.append(self.flow)
            self.step()
        return self

    def step(self, data=None):
        url = f'/api/v3/flows/executor/{self.flow}/?query={quote(self.query)}'
        answer = self.web.get(url) if data is None else self.web.post(url, json.dumps(data), content_type='application/json')
        for _ in range(12):             # by hand: after each step the same address again, which Django's client takes for a loop
            if not 300 <= answer.status_code < 400:
                break
            answer = self.web.get(answer.headers['Location'])
        self.last = answer.json()
        return self.last

    def email(self):
        """"Use email instead": the link as it stands, without any address."""
        self.flow, self.query = NEW + '-email', ''
        self.flows.append(self.flow)
        self.step()
        return self

    def on(self, name=None, key=None, most=1):
        """Goes on with this name and this key, `most` answers of the key."""
        for _ in range(12):
            kind = self.last.get('component')
            if self.code or not kind:
                break
            if kind == 'xak-flow-redirect':
                to = self.last['to']
                if to.startswith('/if/flow/'):
                    self.flow, self.query = urlsplit(to).path.split('/')[3], urlsplit(to).query
                    self.flows.append(self.flow)
                    self.step()
                else:
                    self.last = {}
                    self.landed = to
                    self.go(to) if to.startswith('/application/') else None
            elif kind == 'ak-stage-identification' and name:
                self.step({'component': kind, 'uid_field': name})
                name = None
            elif kind == 'ak-stage-authenticator-validate' and key and most and self.last['device_challenges']:
                most, self.keys = most - 1, self.keys + 1
                self.step({'component': kind, 'webauthn': key.answer(self.last['device_challenges'][0]['challenge']['challenge'])})
            else:
                break
        return self

    def me(self):
        copy = Client()
        for name, morsel in self.web.cookies.items():
            copy.cookies[name] = morsel.value
        answer = copy.get('/api/v3/core/users/me/')
        return answer.json() if answer.status_code == 200 else {}

    def who(self):
        return self.me().get('user', {}).get('username')

    def told(self):
        return {k: self.last.get(k) for k in ('component', 'error_message', 'response_errors') if self.last.get(k)} | {'flows': self.flows, 'who': self.who(), 'keys': self.keys}


class App:
    """The phone app's own walk, step by step as mobile-native does it (HttpTransport.hopOn, KeyFlow.answer and walk, AuthFlow FL1, FL5, FL8 to
    FL16, FL19): its headers, no redirect followed by itself, at most 16 steps. `first`: the first version that signs in itself (5 December 2026),
    which does not know FL19, the plain 302 to the same executor."""
    MOST = 16

    def __init__(self, name, key, first=False):
        self.web, self.name, self.key, self.first = Client(HTTP_USER_AGENT=PHONE, HTTP_ACCEPT='application/json'), name, key, first
        self.hops, self.most, self.log, self.executor, self.signed = 0, 0, [], None, 0

    def hop(self, address, body=None):
        if body is None:
            answer = self.web.get(address)
        else:
            csrf = self.web.cookies.get('authentik_csrf')
            answer = self.web.post(address, json.dumps(body), content_type='application/json', **({'HTTP_X_AUTHENTIK_CSRF': csrf.value} if csrf else {}))
        try:
            data = json.loads(answer.content)
        except ValueError:
            data = None
        return answer.status_code, answer.headers.get('Location'), data

    def count(self):
        self.hops += 1
        self.most = max(self.most, self.hops)
        return self.hops > self.MOST

    def signin(self, **more):
        return self.walk('/application/o/authorize/?' + urlencode({'client_id': 'page-erp', 'response_type': 'code', 'scope': 'openid', 'redirect_uri': BACK, 'state': 'app', **more}))

    def walk(self, at, page=None):
        while True:
            if self.count():
                return 'too many'
            status, to, _ = page or self.hop(at)
            page = None
            if not 300 <= status <= 399 or not to:
                return f'not back ({status})'
            if to.startswith(BACK + '?'):
                return 'back'
            path = urlsplit(to).path
            if path.startswith('/if/flow/'):
                slug = path.removeprefix('/if/flow/').removesuffix('/')
                if '/' in slug or not path.endswith('/'):
                    return 'elsewhere'
                self.log.append(slug)
                self.executor = f'/api/v3/flows/executor/{slug}/?query={quote(urlsplit(to).query, safe="")}'
                return self.answer(self.hop(self.executor))
            if not to.startswith('/'):
                return 'elsewhere'
            at = to

    def answer(self, page):
        status, to, data = page
        if status >= 500 or data is None and not 300 <= status <= 399:
            return 'lost'
        if self.count():
            return 'too many'
        if data is None:
            self.log.append('302')
            if self.first or urlsplit(to or '').path != urlsplit(self.executor).path:
                return 'unknown step'
            self.executor = to
            return self.answer(self.hop(to))
        kind = data.get('component')
        self.log.append(kind)
        if data.get('response_errors'):
            return 'rejected'
        if kind == 'ak-stage-identification':
            return self.answer(self.hop(self.executor, {'component': kind, 'uid_field': self.name}))
        if kind == 'ak-stage-authenticator-validate':
            asked = next((c['challenge'] for c in data['device_challenges'] if c['device_class'] == 'webauthn'), None)
            if not asked or b64(self.key.id) not in [c['id'] for c in asked['allowCredentials']]:
                return 'no key of this phone is asked for'
            self.hops, self.signed = 0, self.signed + 1
            return self.answer(self.hop(self.executor, {'component': kind, 'webauthn': self.key.answer(asked['challenge'])}))
        if kind == 'xak-flow-redirect':
            return self.walk(self.executor, (302, data['to'], None))
        return kind


def person(name, *groups, active=True):
    user = User(username=name, email=name, name=name, type='internal', is_active=active)
    user.set_unusable_password()
    user.save()
    user.groups.add(*groups)
    return user


def read(text):
    return hashlib.sha256(text.encode()).hexdigest()


def rule(name, expression, target, negate, failure):
    policy = ExpressionPolicy.objects.create(name=name, expression=expression)
    PolicyBinding.objects.create(target=target, policy=policy, order=0, negate=negate, failure_result=failure)
    return policy


def build():
    """Today's sign-in, as configuration.json makes it, and an application."""
    for aaguid in (GOOGLE, FOREIGN, OTHER_KIND):
        WebAuthnDeviceType.objects.get_or_create(aaguid=aaguid, defaults={'description': 'test'})
    staff, _ = Group.objects.get_or_create(name='Workspace Users')
    flow = Flow.objects.create(slug=OLD, name=OLD, title='Log in to continue', designation='authentication', authentication='none')
    ask = IdentificationStage.objects.create(name='page-ask', user_fields=['username', 'email'], pretend_user_exists=True)
    use = AuthenticatorValidateStage.objects.create(name='page-use', device_classes=['webauthn'], not_configured_action='deny', webauthn_user_verification='required')
    use.webauthn_allowed_device_types.set(WebAuthnDeviceType.objects.filter(aaguid__in=[GOOGLE, OTHER_KIND]))
    refusal, _ = DenyStage.objects.get_or_create(name='cloud-recovery-deny', defaults={'deny_message': 'refused by the gate'})
    block = DenyStage.objects.create(name='page-block', deny_message='refused by the block')
    device, after = (DenyStage.objects.create(name=f'page-{k}', deny_message=f'refused {t}') for k, t in (('device', 'by the device'), ('after', 'after the login')))
    at = {}
    for order, stage in ((10, ask), (20, use), (21, device), (28, block), (29, refusal), (30, UserLoginStage.objects.create(name='page-login')), (31, after)):
        at[order] = FlowStageBinding.objects.create(target=flow, stage=stage, order=order, evaluate_on_plan=False, re_evaluate_policies=True, policy_engine_mode='any' if order == 30 else 'all')
    rule('page-eligible', ELIGIBLE, at[30], False, False)
    graph = json.loads(Path('/configuration.json').read_text())['entries']
    approved = next(e for e in graph if e['identifiers'].get('name') == 'cloud-passkey-approved-account')['attrs']['expression']
    rule('page-approved', approved, at[20], False, False)
    rule('page-blocked', 'user = request.context.get("pending_user")\nreturn bool(user and user.username.startswith("blocked"))\n', at[28], False, False)
    rule('page-handle', 'http = request.http_request\nif http is None or http.method != "POST":\n    return True\nanswer = getattr(http, "data", {}).get("webauthn") or {}\n'
         'return (answer.get("response") or {}).get("userHandle") in (None, "")\n', at[20], False, False)
    rule('page-kind', 'context = request.context["flow_plan"].context\nargs = context.get("auth_method_args") or {}\nif not (args.get("mfa_devices") or args.get("device")):\n    return False\n'
         'context["auth_method_args"]["page_device"] = "qr"\nreturn True\n', at[21], True, True)
    rule('page-session', 'from django.contrib.auth import logout\nhttp, user = request.http_request, request.context.get("pending_user")\n'
         'if http.user.is_authenticated and user and http.user.pk == user.pk and not user.username.startswith("late"):\n    return True\nlogout(http)\nreturn False\n', at[31], True, True)
    source = RECOVERY.read_text()
    rule('page-gate', source + "\ntry:\n    plan = request.context.get('flow_plan')\n    ctx = plan.context if plan else request.context\n    return allowed_signin(ctx)\nexcept Exception:\n    return False\n",
         at[29], True, True)
    to_app = Flow.objects.create(slug='page-to-app', name='page-to-app', title='x', designation='authorization')
    provider = OAuth2Provider.objects.create(name='page-erp', client_id='page-erp', grant_types=['authorization_code'], authorization_flow=to_app, authentication_flow=flow,
                                             redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, BACK)])
    Application.objects.create(slug='page-erp', name='page-erp', provider=provider)
    brand, _ = Brand.objects.get_or_create(domain=BRAND)
    brand.flow_authentication, brand.branding_title, brand.branding_custom_css = flow, 'Example', '.ours { color: red; }'
    brand.save()
    return staff, flow, provider, brand


def meant(slug):
    """Every rule that stands in the way of a login here, read from authentik's own tables and not by the tool: {(rule, what it refuses on, on an error)}."""
    out, use = set(), {s.pk for s in AuthenticatorValidateStage.objects.all()}
    denies = {s.pk for s in DenyStage.objects.all()}
    for step in FlowStageBinding.objects.filter(target__slug=slug).order_by('order'):
        assert step.re_evaluate_policies and not step.evaluate_on_plan
        for b in PolicyBinding.objects.filter(target=step, enabled=True):
            name = b.policy.name
            if name.startswith(NEW):
                continue                        # the rules of the page itself, which refuse nobody
            if step.stage_id in use:
                out.add((name, b.negate, not b.failure_result))        # skipped on "no": no key, so refused at the gate
            elif step.stage_id in denies:
                out.add((name, not b.negate, b.failure_result))
            else:
                out.add((name, 'at ' + Stage.objects.get_subclass(pk=step.stage_id).name, b.failure_result))
    return out


def session_of(tab):
    return AuthenticatedSession.objects.get(session__session_key=SessionMiddleware.decode_session_key(tab.web.cookies[settings.SESSION_COOKIE_NAME].value))


def steps_of(slug):
    return FlowStageBinding.objects.filter(target__slug=slug).values('policybindingmodel_ptr')


def outside_readers(staff):
    """For the browsers: the outside readers' own tool beside the page, and one of them with the passkey of a laptop. What the tool does is tried in its own test_native.py."""
    tool = {'__name__': 'outside_reader'}
    exec(compile(Path('/outside-reader/outside_reader.py').read_text(), 'outside_reader.py', 'exec'), tool)
    for aaguid in {*tool['ALLOWED_AAGUIDS'], *tool['PHONE_AAGUIDS']}:
        WebAuthnDeviceType.objects.get_or_create(aaguid=aaguid, defaults={'description': 'test'})
    callers, _ = Group.objects.get_or_create(name='Page test callers')
    PolicyBinding.objects.get_or_create(target=Application.objects.get(slug='page-erp'), group=staff, defaults={'order': 0})
    tool['apply']({'expect_base_url': BASE, 'site': 'erp.example.com', 'public_key': base64.b64encode(bytes(32)).decode(), 'caller_group': callers.name, 'staff_groups': [staff.name],
                   'erp_clients': ['page-erp'], 'applications': ['page-erp'], 'signin_flow': OLD}, Path(tempfile.mkdtemp()) / 'outside.json')
    lena = person('reader@auditfirm.example', Group.objects.get(name='Outside Readers'))
    key, now = Passkey(FOREIGN).kept_for(lena), int(timezone.now().timestamp())
    lena.type, lena.attributes = 'external', {'unformat_outside': {'on': True, 'starts': now - 60, 'ends': now + 86400, 'case': 'CASE-1', 'ways': ['laptop'],
                                                                   'key': str(WebAuthnDevice.objects.get(user=lena).pk)}}
    lena.save()
    return key


def for_the_page(key):
    private = key.key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return {'id': base64.b64encode(key.id).decode(), 'key': base64.b64encode(private).decode()}


def everything():
    if Flow.objects.filter(slug=OLD).exists():                      # test_page.py's round, after the rules
        staff, old, provider = Group.objects.get(name='Workspace Users'), Flow.objects.get(slug=OLD), OAuth2Provider.objects.get(name='page-erp')
        brand, _ = Brand.objects.update_or_create(domain=BRAND, defaults={'flow_authentication': old, 'branding_title': 'Example'})
    else:
        staff, old, provider, brand = build()
    before = {'css': brand.branding_custom_css, 'links': list(get_current_tenant().footer_links or [])}
    profile = {'expect_base_url': BASE, 'brand_domain': BRAND, 'signin_flow': OLD, 'answer_rules': ['page-handle'], 'login_rules': {'page-eligible': read(ELIGIBLE)}}
    if BROWSER:
        readers, profile['outside_readers'] = outside_readers(staff), 'outside-reader'
    receipt = Path(tempfile.mkdtemp()) / 'receipt.json'
    said = module['plan'](profile)
    check(said['problems'] == [] and said['after'] == [], f'the plan has no problem {said["problems"] or said["after"] or ""}')
    module['apply'](profile, receipt)
    check(module['check'](profile) == [] and not module['on'](profile), 'after apply everything is in place and nobody is sent there yet')

    if BROWSER and User.objects.filter(username='ann@staff.example').exists():
        ann = ben = User.objects.get(username='ann@staff.example')
    else:
        ann, ben = person('ann@staff.example', staff), person('ben@staff.example', staff)
    key, bens = Passkey().kept_for(ann), Passkey().kept_for(ben)
    if BROWSER:
        module['switch_on'](profile)
        print('FOR_THE_PAGE ' + json.dumps({**for_the_page(key), 'reader': for_the_page(readers)}), flush=True)
        return

    tab = Tab().open()
    check(tab.flows == [OLD], 'before the switch a sign-in starts in the old flow')
    moved = module['switch_on'](profile)
    provider.refresh_from_db()
    brand.refresh_from_db()
    check(moved == ['brand ' + HOST, 'provider page-erp'] and brand.flow_authentication.slug == provider.authentication_flow.slug == NEW and module['check'](profile) == [],
          f'the switch moves the brand and the application {moved}')

    # ---------- the guards of both flows ----------
    print(json.dumps(module['guards'](profile), indent=1).replace('{"', '\n{"'), flush=True)
    a, b = meant(OLD), meant(NEW)
    for line in sorted(a | b, key=str):
        print('  guard', line, 'old:', line in a, 'new:', line in b, flush=True)
    check(a == b and len(a) == 7, 'every rule of the old flow stands in the new one, turned the same way, also on an error, and no other')

    others = {'switched off': person('off@staff.example', staff, active=False), 'not of the workspace': person('stranger@staff.example'),
              'blocked': person('blocked@staff.example', staff), 'refused after the login': person('late@staff.example', staff)}
    others |= {'the login rule, not this person': person('unlisted@staff.example', staff), 'the login rule breaks': person('broken@staff.example', staff)}
    rows = {who: (user, Passkey().kept_for(user), None) for who, user in others.items()}
    rows['the login rule, not this kind of key'] = (ben, Passkey(OTHER_KIND).kept_for(ben), None)
    rows['a key of a provider that is not allowed'] = (ann, Passkey(FOREIGN).kept_for(ann), None)
    rows['the same, without a kind on record'] = (ann, Passkey(FOREIGN).kept_for(ann, typed=False), None)
    rows['a key nobody has'] = (ann, Passkey(), None)
    unseen = Passkey(seen=False).kept_for(ann)
    rows['a key without the person checked'] = (ann, unseen, None)
    rows['an answer the rule on the answer refuses'] = (ann, Passkey().kept_for(ann), None)
    rows['an answer the rule on the answer refuses'][1].handle = 'd3Jvbmc'
    liar = Passkey().kept_for(ann)
    liar.key = ec.generate_private_key(ec.SECP256R1())
    rows['a wrong signature'] = (ann, liar, None)
    for case, (user, its, _) in rows.items():
        one, two = Tab().open().on(key=its), Tab().open().email().on(user.username, its)
        check(one.who() is None and one.code is None and one.keys == 1, f'{case}: refused on the passkey page {one.told()}')
        check(two.who() is None and two.code is None, f'{case}: refused with the name {two.told()}')
        if case.startswith('the login rule'):       # the login step is left out, and only the step after it speaks: no gate before it refused
            check(two.last.get('error_message') == 'refused after the login', f'{case}: it is the login step that refuses')
    off = Tab().open().on(key=rows['switched off'][1])
    told = json.dumps(off.last)
    check('ann@' not in told and 'ben@' not in told, f'the refusal of a proven key names nobody else {told[:600]}')
    for case in ('a key nobody has', 'a key of a provider that is not allowed', 'a wrong signature'):
        told = json.dumps(Tab().open().on(key=rows[case][1]).last)
        check('ann' not in told, f'{case}: the answer names nobody {Tab().open().on(key=rows[case][1]).last.get("response_errors")}')

    # ---------- let in ----------
    tab = Tab().open()
    first = tab.last
    ask = first['device_challenges'][0]['challenge']
    check(tab.flows == [NEW] and first['component'] == 'ak-stage-authenticator-validate' and first['pending_user'] == '' and ask['allowCredentials'] == []
          and ask['userVerification'] == 'required' and ask['hints'] == ['hybrid'], f'the page asks for any passkey at once, the QR first, the person checked {ask.get("hints")}')
    tab.on(key=key)
    check(tab.who() == ann.username and tab.code and tab.state == 's' and tab.keys == 1, f'signed in without a name, back at the application {tab.told()}')
    events = [(e.context.get('auth_method'), e.context.get('http_request', {}).get('path')) for e in Event.objects.filter(action='login', created__gte=START)]
    kinds = [e.context.get('auth_method_args', {}).get('page_device') for e in Event.objects.filter(action='login', created__gte=START)
             if e.context.get('http_request', {}).get('path')]             # the full-rights test made one by hand, its clock ahead
    check(kinds and set(kinds) == {'qr'}, f'what a rule writes into the login stands in the login event {kinds}')
    check(('auth_webauthn_pwl', f'/api/v3/flows/executor/{NEW}/') in events, f'the login event says: by passkey, in this flow {events}')
    tab = Tab().open(state='mine').email()
    check(tab.last['component'] in ('xak-flow-redirect', 'ak-stage-identification'), '"Use email instead" opens the old flow')
    tab.on(ben.username, bens)
    check(tab.who() == ben.username and tab.code and tab.state == 'mine' and tab.flows == [NEW, NEW + '-email', OLD], f'and it comes back to where the person was going {tab.told()}')
    tab = Tab().open().email().on('nobody@staff.example', bens)
    check(tab.who() is None, f'a name nobody has: as before {tab.told()}')

    # ---------- again and again ----------
    tab, wrong = Tab().open(), Passkey()
    for _ in range(6):
        tab.on(key=wrong)
    check(tab.last['component'] == 'ak-stage-authenticator-validate' and tab.who() is None, 'six wrong keys: the page still asks')
    check(tab.on(key=key).who() == ann.username and tab.code, 'and the right one then opens')
    tab = Tab().open()
    tab.web.cookies.clear()                 # the sign-in service has forgotten the page: it stood open longer than a day
    tab.on(key=key)
    check(tab.last['component'] == 'ak-stage-authenticator-validate', f'a page the service has forgotten asks again {tab.told()}')
    check(tab.on(key=key).who() == ann.username and tab.code, f'and the next scan opens {tab.told()}')

    # ---------- somebody's login is still held ----------
    held = Tab().open().on(key=key)
    held.open(state='2', max_age=600, anybody=1)
    check(held.code and held.keys == 1, 'a login of a moment ago passes without a question (max_age), as today')
    held.open(state='3', later=3600, max_age=600)
    ids = held.last['device_challenges'][0]['challenge']['allowCredentials']
    check(held.who() == ann.username and ids and held.on(key=bens).who() == ann.username and not held.code, 'asked again on purpose: only the same person')
    check(held.on(key=key).code and held.who() == ann.username, 'who signs in again')
    for case, more in (('anybody=1', {'anybody': 1}), ('prompt=login', {'prompt': 'login'})):
        mine = Tab().open().on(key=key)
        row = {s.pk for s in AuthenticatedSession.objects.filter(user=ann)}
        for n in range(3):                      # a link on any website: straight to the page, with a new address each time
            mine.flow, mine.query, mine.code, mine.landed = NEW, urlencode({'next': '/x?' + urlencode({**more, 'n': n})}), None, None
            mine.step()
            check(mine.last['device_challenges'][0]['challenge']['allowCredentials'] == [] and mine.who() == ann.username, f'a link from elsewhere, {case}, {n}: her login stays')
        for name, wrong_key in (('a key nobody has', Passkey()), ('a wrong signature', liar), ('somebody switched off', rows['switched off'][1]), ('somebody blocked', rows['blocked'][1]),
                                *((who, its) for who, (_, its, _) in rows.items() if who.startswith('the login rule'))):
            mine.step()
            mine.on(key=wrong_key)
            check(mine.who() == ann.username, f'{case}, {name}: her login stays {mine.told()}')
        check(row <= {s.pk for s in AuthenticatedSession.objects.filter(user=ann)}, f'{case}: none of her sessions ended')
        mine.open(state='mine', later=3600, max_age=600, anybody=1)
        check(mine.on(key=key).code and mine.who() == ann.username, f'{case}: her own key goes on')
    chief = person('chief@staff.example', staff)
    chief.groups.add(Group.objects.create(name='page-chiefs', is_superuser=True))
    chiefs = Passkey().kept_for(chief)
    acting = Tab().open().on(key=chiefs)
    said = acting.web.post(f'/api/v3/core/users/{ann.pk}/impersonate/', json.dumps({'reason': 'test'}), content_type='application/json')
    check(acting.who() == ann.username and 'original' in acting.me(), f'an administrator acts as her ({said.status_code})')
    acting.open(state='acts', later=3600, max_age=600, anybody=1)
    check('original' in acting.me() and acting.on(key=key).who() == ann.username and 'original' not in acting.me(), f'her own key then: her own login, no mark of the administrator {acting.told()}')
    held.open(state='4', later=3600, max_age=600, anybody=1)
    check(held.last['device_challenges'][0]['challenge']['allowCredentials'] == [] and held.who() == ann.username, 'nobody signed in at the ERP: anybody\'s key is asked for, and the old login stays for now')
    was = session_of(held)
    AccessToken.objects.create(provider=provider, user=ann, session=was, token='made-up', _scope='openid', auth_time=timezone.now(), expires=timezone.now() + timedelta(hours=1), _id_token='{}')
    OAuth2Provider.objects.filter(pk=provider.pk).update(logout_uri='https://x.example.com/ended', logout_method='backchannel')
    with mock.patch('authentik.providers.oauth2.signals.backchannel_logout_notification_dispatch') as told:
        held.on(key=bens)
    check(held.who() == ben.username and held.code and held.state == '4', f'the next person signs in with one scan {held.told()}')
    check(not AuthenticatedSession.objects.filter(pk=was.pk).exists() and not AccessToken.objects.filter(token='made-up').exists() and told.method_calls,
          f'nothing of the old login is left: its session, its token; the application is told {told.method_calls}')
    OAuth2Provider.objects.filter(pk=provider.pk).update(logout_uri='')
    now_his = session_of(held)
    check(now_his.user == ben and now_his.session.expires > timezone.now() + timedelta(minutes=30), f'the new session is his, with the end the login step gives {now_his.session.expires}')
    held.go(held.address)
    check(held.who() == ben.username, 'the same address once more does not end the new login')
    old_tab = Tab().open(state='tab', anybody=1)
    flow, query = old_tab.flow, old_tab.query
    old_tab.on(key=key)
    old_tab.flow, old_tab.query = flow, query
    old_tab.step()
    check(old_tab.who() == ann.username, 'a second tab that loads its page again does not end it either')

    def moment(tab):
        return AuthorizationCode.objects.get(code=tab.code).auth_time
    for case, tab in (('nobody was signed in', Tab()), ('somebody signed in a moment ago', Tab().open().on(key=key))):
        since, tab.keys = timezone.now(), 0
        tab.open(state='guest', prompt='login').on(key=bens)
        check(tab.code and tab.keys == 1 and tab.who() == ben.username and moment(tab) >= since, f'prompt=login, {case}: one question, anybody\'s key, a new auth_time {tab.told()}')
    for case, tab in (('nobody was signed in', Tab()), ('somebody signed in a moment ago', Tab().open().on(key=key))):
        since, tab.keys = timezone.now(), 0
        tab.open(state='guest', prompt='login').email().on(ben.username, bens)
        check(tab.code and tab.keys == 1 and tab.who() == ben.username and moment(tab) >= since, f'prompt=login, {case}, with the name: one question, a new auth_time {tab.told()}')
    tab = Tab().open().on(key=key)
    tab.open(state='5', later=3600, max_age=600)
    tab.email().on(ben.username, bens)
    check(tab.who() == ben.username and tab.code, f'without anybody=1 another person gets in with the name {tab.told()}')

    # ---------- Guest on a thin client, and the claim it needs (login-claim) ----------
    claim = {'__name__': 'login_claim'}
    exec(compile(Path('/login-claim/login_claim.py').read_text(), 'login_claim.py', 'exec'), claim)
    claims, both = {'expect_base_url': BASE, 'providers': ['page-erp'], 'login_flows': [OLD]}, [OLD, NEW]
    claim_receipt = Path(tempfile.mkdtemp()) / 'claim.json'

    def token(tab):
        answer = tab.web.post('/application/o/token/', {'grant_type': 'authorization_code', 'code': tab.code, 'redirect_uri': BACK, 'client_id': provider.client_id,
                                                        'client_secret': provider.client_secret})
        return jwt.decode(answer.json()['id_token'], options={'verify_signature': False})

    def guest(tab, way):
        tab.keys = 0
        tab.open(state='guest', prompt='login', anybody=1)          # the address of start_signin?guest=1
        return tab.on(key=bens) if way == NEW else tab.email().on(ben.username, bens)
    claim['apply'](claims, claim_receipt)
    check('unformat_login' not in token(guest(Tab(), NEW)) and token(guest(Tab(), OLD)).get('unformat_login') == 'passkey',
          'the claim that names only the old flow is silent about the new page: Guest would keep nothing')
    check(any('names ' + OLD in line for line in module['check'](profile)), 'and check says so')
    module['switch_off'](profile)
    try:
        module['switch_on'](profile)
        stopped = ''
    except RuntimeError as error:
        stopped = str(error)
    check('unformat-login-claim' in stopped, f'and nobody is sent to the page before it is put right ({stopped[:160]})')
    elsewhere = Flow.objects.create(slug='page-elsewhere', name='page-elsewhere', title='x', designation='authentication')
    claim['apply']({**claims, 'login_flows': ['page-elsewhere']}, claim_receipt)
    check(any('does not name both' in line for line in module['check'](profile)), 'a claim that names neither flow is told')
    elsewhere.delete()
    claim['apply']({**claims, 'login_flows': both}, claim_receipt)
    check(claim['check']({**claims, 'login_flows': both}) == [] and module['check'](profile) == [], 'with both flows named both tools are content')
    module['switch_on'](profile)
    number = hashlib.sha256(('unformat-passkey-v1:' + b64(bens.id)).encode()).hexdigest()
    for way in (NEW, OLD):
        for case, tab in (('nobody signed in', Tab()), ('somebody else signed in a moment ago', Tab().open().on(key=key)), ('the same person signed in a moment ago', Tab().open().on(key=bens))):
            since = int(timezone.now().timestamp())
            guest(tab, way)
            got = token(tab) if tab.code else {}
            check(tab.keys == 1 and tab.who() == ben.username and got.get('unformat_login') == 'passkey' and got.get('unformat_passkey') == number and got['auth_time'] >= since,
                  f'Guest, {way}, {case}: one question, the claim, which passkey, the new time {tab.told()}')
    claim['apply'](claims, claim_receipt)                          # the way back: the claim first, then the page
    check(claim['check'](claims) == [], 'the claim names only the old flow again')
    claim['rollback'](claim_receipt)
    check(module['check'](profile) == [], 'without the claim nothing of it is left')

    # ---------- the phone app and the outside readers ----------
    phone = Tab(PHONE).open(state='app')
    phone.on()
    check(phone.last['component'] == 'ak-stage-identification' and phone.flows == [NEW, OLD], f'the phone app is asked for the name first, as before {phone.told()}')
    phone.on(ann.username)
    check(phone.last['device_challenges'][0]['challenge']['allowCredentials'] != [], 'then for one of this person\'s keys')
    check(phone.on(key=key).code and phone.state == 'app' and phone.who() == ann.username, 'and it comes back')
    for case, first in (('the app of today', False), ('the first app that signs in itself', True)):
        for more in ({}, {'max_age': 600}, {'prompt': 'login'}, {'anybody': 1}):
            app = App(ann.username, key, first)
            said = app.signin(**more)
            module['switch_off'](profile)
            before_it = App(ann.username, key, first)
            was = before_it.signin(**more)
            module['switch_on'](profile)
            wanted = [step for old_step in before_it.log for step in ([NEW, 'xak-flow-redirect', OLD] if old_step == OLD else [old_step])]
            rounds = before_it.log.count(OLD)               # prompt=login asks the phone app twice, today as well
            print('  app', case, more, was, '->', said, 'steps', before_it.most, '->', app.most, app.log, flush=True)
            check(said == was and (first or said == 'back') and app.log == wanted and app.most <= before_it.most + 2 and app.most <= App.MOST - 3 and rounds in (1, 2), f'{case}, {more}: the same steps, with one redirect before them, and the same end: {said}')
    others = {'curl': ('curl/8.5', None), 'no name': (None, None), 'okhttp': ('okhttp/4.12', None), 'a name like a browser\'s only': (PAGE, None),
              'a page of another site': (PAGE, 'cross-site'), 'a browser that opens the address itself': (PAGE, 'none'), 'the mark only': ('okhttp/4.12', 'same-origin')}
    for case, (agent, site) in others.items():
        tab = Tab(agent, site).open()
        check(tab.on().last['component'] == 'ak-stage-identification' and tab.flows == [NEW, OLD], f'unknown ({case}): the old flow {tab.told()}')
    tab = Tab().open(way='email')
    check(tab.on().last['component'] == 'ak-stage-identification' and tab.on(ben.username, bens).code, 'way=email: the name at once, without the passkey page')

    # ---------- where it may lead ----------
    for to in ('https://evil.example/', '//evil.example/', '/\\evil.example/', 'javascript:alert(1)'):
        tab = Tab()
        tab.flow, tab.query, tab.code = NEW, urlencode({'next': to}), None
        tab.step()
        tab.email().on(ann.username, key)
        check(tab.who() == ann.username and 'evil' not in getattr(tab, 'landed', '') and 'alert' not in getattr(tab, 'landed', ''), f'{to!r} leads nowhere {getattr(tab, "landed", "")!r}')

    # ---------- a change of the old flow ----------
    early = DenyStage.objects.create(name='page-early', deny_message='refused before the name')
    for order in (5, 10, 20, 30):
        step = FlowStageBinding.objects.create(target=old, stage=early, order=order, evaluate_on_plan=False, re_evaluate_policies=True)
        module['switch_off'](profile)
        try:
            module['switch_on'](profile)
            stopped = ''
        except RuntimeError as error:
            stopped = str(error)
        check('the new flow would lack them' in stopped and not module['on'](profile), f'a refusal at {order}, before the name or beside the name, the passkey or the login: no switching on ({stopped[:120]})')
        step.delete()
        module['switch_on'](profile)
    login = FlowStageBinding.objects.get(target=old, order=30)
    eligible = ExpressionPolicy.objects.get(name='page-eligible')
    check(any('a rule nobody has read' in line for line in module['check']({**profile, 'login_rules': {}})), 'a login rule nobody has read: refused')
    changed, only = ELIGIBLE + '# changed\n', 'return bool(request.context.get("auth_method_args", {}).get("device"))\n'
    for text, known, why in ((changed, ELIGIBLE, 'not the text that was read'), (only, ELIGIBLE, 'not the text that was read'),
                             *((ELIGIBLE + more, ELIGIBLE + more, 'reads what is different') for more in ('x = request.http_request\n', 'x = ctx.get("auth_method")\n', 'x = ak_call_policy("page-blocked")\n',
                                                                                                               'return not ctx.get("pending_user_identifier", "").startswith("ext-")\n'))):
        ExpressionPolicy.objects.filter(pk=eligible.pk).update(expression=text)
        now = {**profile, 'login_rules': {'page-eligible': read(known)}}
        check(any('page-eligible' in line and why in line for line in module['check'](now)), f'check names the login rule: {why}')
        try:
            module['apply'](now, receipt)
            stopped = ''
        except RuntimeError as error:
            stopped = str(error)
        check(why in stopped, f'and apply refuses ({stopped[:160]})')
    ExpressionPolicy.objects.filter(pk=eligible.pk).update(expression=changed)
    now = {**profile, 'login_rules': {'page-eligible': read(changed)}}
    module['apply'](now, receipt)
    check(module['check'](now) == [], 'the changed text, once read, is taken over with the same receipt')
    try:
        module['apply']({**now, 'refusal': early.name}, receipt)
        stopped = ''
    except RuntimeError as error:
        stopped = str(error)
    check('another profile' in stopped, f'another profile is still refused ({stopped[:120]})')
    ExpressionPolicy.objects.filter(pk=eligible.pk).update(expression=ELIGIBLE)
    module['apply'](profile, receipt)
    bound = PolicyBinding.objects.filter(target=login, policy=eligible)
    for change in ({'negate': True}, {'failure_result': True}, {'timeout': 31}, {'enabled': False}):
        kept = {k: getattr(bound.get(), k) for k in change}
        bound.update(**change)
        check(any('its steps are not those' in line for line in module['check'](profile)), f'the login rule bound another way is told {change}')
        bound.update(**kept)
    FlowStageBinding.objects.filter(pk=login.pk).update(policy_engine_mode='all')
    check(any('its steps are not those' in line for line in module['check'](profile)), 'any made all is told')
    FlowStageBinding.objects.filter(pk=login.pk).update(policy_engine_mode='any')
    strange = DummyPolicy.objects.create(name='page-dummy', result=True, wait_min=0, wait_max=1)
    PolicyBinding.objects.create(target=login, policy=strange, order=5)
    check(any('of a kind this tool does not know' in line for line in module['check'](profile)), 'a rule of another kind on the login step: refused')
    strange.delete()
    PolicyBinding.objects.create(target=login, group=chief.groups.get(name='page-chiefs'), order=5)      # any: this group, or the rule
    module['apply'](profile, receipt)
    unlisted = rows['the login rule, not this person']
    chiefs_other = Passkey(OTHER_KIND).kept_for(chief)

    def let_in():
        """Who gets in, on the passkey page and with the name."""
        people = ((ann, key), (unlisted[0], unlisted[1]), (chief, chiefs), (chief, chiefs_other))
        return [bool(Tab().open().on(key=its).code) for _, its in people], [bool(Tab().open().email().on(who.username, its).code) for who, its in people]
    # Worked out from the rules. The rule itself says yes to ann with GOOGLE and to the administrator with either kind, no to the unlisted person;
    # the group has the administrator only. Any: yes, no, yes, yes. All: no, no, yes, yes. Turned round, without the group: no, yes, no, no.
    new, was = let_in()
    check(module['check'](profile) == [] and new == was == [True, False, True, True], f'two rules, any of them: the same people get in both ways {new} {was}')
    FlowStageBinding.objects.filter(pk=login.pk).update(policy_engine_mode='all')
    module['apply'](profile, receipt)
    new, was = let_in()
    check(new == was == [False, False, True, True], f'both of them: also {new} {was}')
    FlowStageBinding.objects.filter(pk=login.pk).update(policy_engine_mode='any')
    PolicyBinding.objects.filter(target=login, order=5).delete()
    bound.update(negate=True)
    module['apply'](profile, receipt)
    new, was = let_in()
    check(new == was == [False, True, False, False], f'the rule turned round: the same people both ways {new} {was}')
    bound.update(negate=False)
    module['apply'](profile, receipt)
    check(module['check'](profile) == [], 'and back')
    held = Tab().open().on(key=bens)
    since = PolicyBinding.objects.create(target=login, group=chief.groups.get(name='page-chiefs'), order=5)
    FlowStageBinding.objects.filter(pk=login.pk).update(policy_engine_mode='all')       # and `apply` does not run
    held.open(state='shared', later=3600, max_age=600, anybody=1).on(key=key)
    check(held.who() == ben.username and not held.code and Tab().open().on(key=chiefs).code, f'a rule put on the old login step since then holds at once, and ends nothing {held.told()}')
    since.delete()
    FlowStageBinding.objects.filter(pk=login.pk).update(policy_engine_mode='any')
    broken = Tab().open().on(key=rows['the login rule breaks'][1])
    check(broken.who() is None and 'made up' not in json.dumps(broken.last), f'the text of its error is not shown {broken.told()}')

    # Another tool puts a step between ours and the login, and `apply` has not run again: while such a step comes, nobody's login ends.
    tabs = [Tab().open().on(key=key) for _ in range(3)]
    place = FlowStageBinding.objects.get(target__slug=NEW, stage__name='page-login')
    between = FlowStageBinding.objects.create(target_id=place.target_id, stage=early, order=place.order - 1, evaluate_on_plan=False, re_evaluate_policies=True)
    speaks = rule('page-between', 'return False\n', between, False, True)
    for held, again, says, who in zip(tabs, (True, True, False), (False, True, False), (ben, ann, ann)):
        ExpressionPolicy.objects.filter(pk=speaks.pk).update(expression=f'return {says}\n')
        FlowStageBinding.objects.filter(pk=between.pk).update(re_evaluate_policies=again)
        module['_forget_plans']()
        held.open(state='shared', later=3600, max_age=600, anybody=1).on(key=bens)
        check(held.who() == who.username and bool(held.code) == (who is ben), f'a step in between, asked again {again}, says {says}: {held.told()}')
    ExpressionPolicy.objects.filter(pk=speaks.pk).update(expression='return True\n')
    alone = Tab().open().on(key=key)
    check(alone.last.get('error_message') == 'refused before the name', f'nobody signed in: that step speaks for itself {alone.told()}')
    between.delete()
    speaks.delete()
    module['_forget_plans']()
    check(module['check'](profile) == [], 'without it all is as before')

    ours = list(FlowStageBinding.objects.filter(target__slug=NEW).order_by('order'))
    empty = PolicyRequest(AnonymousUser())
    empty.http_request = RequestFactory().get('/')
    empty.http_request.user, empty.http_request.session = AnonymousUser(), {}
    empty.context['flow_plan'] = FlowPlan(flow_pk=old.pk.hex, bindings=ours[[row.stage.name for row in ours].index('page-login') - 1:])
    room = ExpressionPolicy.objects.get(name=NEW + '-room')
    check(room.passes(empty).passing is True and eligible.passes(empty).passing is False, 'nobody known: the rule says no, and the step before it refuses')

    # The old flow is only for who is not signed in: authentik would not even open such a flow while a login is held.
    Flow.objects.filter(pk=old.pk).update(authentication='require_unauthenticated')
    module['apply'](profile, receipt)
    held = Tab().open().on(key=key)
    held.open(state='shared', later=3600, max_age=600, anybody=1)
    check(module['check'](profile) == [] and held.who() == ann.username and held.on(key=bens).who() == ben.username and held.code, f'a flow only for who is not signed in: the next person still gets in with one scan {held.told()}')
    held = Tab().open().on(key=key)
    held.open(state='shared', later=3600, max_age=600, anybody=1).email().on(ben.username, bens)
    check(held.who() == ann.username and not held.code, f'there "Use email instead" does not lead on while a login is held, and ends nothing {held.told()}')
    Flow.objects.filter(pk=old.pk).update(authentication='require_superuser')
    check(any('is only for some requests' in line for line in module['check'](profile)), 'a flow for some requests only: refused')
    Flow.objects.filter(pk=old.pk).update(authentication='none')
    check(any('page-handle on the passkey step reads the request' in line for line in module['check']({**profile, 'answer_rules': []})), 'a rule that reads the answer and is not named is told')
    ours = FlowStageBinding.objects.get(target__slug=NEW, stage__name=NEW + '-passkey')
    PolicyBinding.objects.filter(target=ours).update(order=0)
    check(module['check'](profile) == [], 'another tool numbers the rules of the passkey step its own way: no difference')
    PolicyBinding.objects.filter(target=ours, policy__name='page-handle').delete()
    check(module['check'](profile) != [], 'without the rule on the answer: told')
    module['apply'](profile, receipt)
    dated = PolicyBinding.objects.get(target__in=steps_of(OLD), policy__name='page-approved')
    PolicyBinding.objects.filter(pk=dated.pk).update(expiring=True, expires=timezone.now() + timedelta(days=1))
    check(any('has an end date' in line for line in module['check'](profile)), 'an end date on the passkey step is told')
    PolicyBinding.objects.filter(pk=dated.pk).update(expiring=False, expires=None)
    dated = PolicyBinding.objects.filter(target__in=steps_of(OLD), policy__name='page-blocked')
    dated.update(expiring=True, expires=timezone.now() + timedelta(days=1))
    check(module['check'](profile) != [], 'an end date on another rule: told')
    module['apply'](profile, receipt)
    copy = PolicyBinding.objects.get(target__in=steps_of(NEW), policy__name='page-blocked')
    check(module['check'](profile) == [] and copy.expiring and copy.expires == dated.get().expires, 'and taken over with its date')
    dated.update(expiring=False, expires=None)
    module['apply'](profile, receipt)
    late = DenyStage.objects.create(name='page-late', deny_message='refused by the late rule')
    step = FlowStageBinding.objects.create(target=old, stage=late, order=27, evaluate_on_plan=False, re_evaluate_policies=True)
    rule('page-late', 'return True\n', step, False, True)
    check(any('its steps are not those' in line for line in module['check'](profile)), 'a new guard in the old flow: check says that the new one lacks it')
    module['apply'](profile, receipt)
    tab = Tab().open().on(key=key)
    check(module['check'](profile) == [] and tab.who() is None and tab.last.get('error_message') == 'refused by the late rule', 'apply takes it over')
    step.delete()
    module['apply'](profile, receipt)
    names_it = ExpressionPolicy.objects.create(name='page-names', expression=f'return "{OLD}" in ("{OLD}",)\n')
    check(module['check'](profile) != [], 'a rule that names only the old flow is told')
    names_it.delete()

    # ---------- the way back ----------
    brand.refresh_from_db()
    check('.ours { color: red; }' in brand.branding_custom_css and module['link'](module['checked'](profile)) in get_current_tenant().footer_links, 'style and link are there')
    module['switch_off'](profile)
    tab = Tab().open()
    check(tab.flows == [OLD] and tab.on(ann.username, key).code, 'switched off: the old page, at once')
    module['switch_on'](profile)
    module['rollback'](receipt)
    brand.refresh_from_db()
    provider.refresh_from_db()
    left = [str(row) for m in (Flow, Stage, ExpressionPolicy) for row in m.objects.all() if str(getattr(row, 'slug', None) or row.name).startswith(NEW)]
    check(left == [] and brand.flow_authentication.slug == provider.authentication_flow.slug == OLD and brand.branding_custom_css.strip() == before['css']
          and list(get_current_tenant().footer_links or []) == before['links'], f'the way back leaves nothing {left}')
    check(Tab().open().on(ann.username, key).code, 'and the old sign-in works')
    refused = [Tab().open().on(user.username, its) for case, (user, its, _) in rows.items() if case.startswith('the login rule')]
    check(len(refused) == 3 and not [tab for tab in refused if tab.who() or tab.code] and PolicyBinding.objects.filter(target=login, policy=eligible, enabled=True, negate=False).count() == 1,
          'its login rule still stands and still refuses')


START = timezone.now()
try:
    everything()
finally:
    errors = [json.dumps(e.context, default=str) for e in Event.objects.filter(action='policy_exception', created__gte=START)]
    # today's own: a name nobody has is a person without a record, and the rule about the groups breaks on it; that refuses. One breaks on purpose.
    ours = [e for e in errors if '/page-approved' not in e and 'made up' not in e]
    check(ours == [], f'no rule broke {[e[-900:] for e in ours]}')
print('NATIVE_OK' if not failed else 'NATIVE_FAILED', len(passed), len(failed))
