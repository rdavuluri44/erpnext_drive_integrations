"""Outside readers on a REAL authentik of the release we run (P414). Only on a throwaway one: it makes accounts, flows and applications.

    OUTSIDE_READER_THROWAWAY=yes ak shell -c "exec(open('/outside-reader/test_native.py').read())"

It goes through authentik's own flow executor, its own making and checking of a passkey (made here in software, so its mark is typed in: which is
also why the mark is no proof of the device), its own sessions and its own authorization page. `.github/workflows/full-rights-real.yml` runs it with the
pinned image. It shows no Windows Hello, no Mac and no browser. Written with AI assistance (Claude).
"""
import base64
import hashlib
import json
import os
import struct
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import quote, urlencode

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.conf import settings
from django.test import Client
from django.utils import timezone

from authentik.core.models import Application, AuthenticatedSession, Group, Token, TokenIntents, User
from authentik.flows.models import Flow, FlowStageBinding
from authentik.lib.config import CONFIG
from authentik.policies import process
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
from authentik.providers.oauth2.models import OAuth2Provider, RedirectURI, RedirectURIMatchingMode, ScopeMapping
from authentik.root.middleware import SessionMiddleware
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
from authentik.stages.authenticator_webauthn.models import AuthenticatorWebAuthnStage, WebAuthnDevice, WebAuthnDeviceType
from authentik.stages.identification.models import IdentificationStage
from authentik.stages.invitation.models import Invitation
from authentik.stages.user_login.models import UserLoginStage

if os.environ.get('OUTSIDE_READER_THROWAWAY') != 'yes':
    raise SystemExit('only on a throwaway authentik: OUTSIDE_READER_THROWAWAY=yes')

HERE = Path(globals().get('OUTSIDE_READER_DIR', '/outside-reader'))
BASE = 'https://sso.example.com'
os.environ['AUTHENTIK_WEB__BASE_URL'] = BASE
CONFIG.set('cache.timeout_policies', 0)
process.CACHE_TIMEOUT = 0           # read once at the start: what the setting does on a server
module = {'__name__': 'outside_reader'}
exec(compile((HERE / 'outside_reader.py').read_text(), 'outside_reader.py', 'exec'), module)
HELLO, GOOGLE = '08987058-cadc-4b81-b6e1-30de50dcbe96', 'ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4'
APPLE, GATE = 'fbfc3007-154e-4ecc-8c0b-6e020557d7bd', '10.0.1.250'
DAY, MEENA, CASE = 86400, 'meena@auditfirm.example', 'CASE-1'
OTHERS = ('mail', 'files', 'chat', 'documents', 'editor', 'app-of-tomorrow')
REAL_TIME = time.time
passed, failed, PROFILE_ = [], [], []


def check(condition, name):
    """Goes on after a failure: one run then shows everything."""
    (passed if condition else failed).append(name)
    print('ok' if condition else 'FAILED', name, flush=True)


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


class Passkey:
    """A passkey in software: authentik checks its real signature, and believes its word on what it is."""
    def __init__(self, aaguid):
        self.aaguid, self.key, self.id, self.count = aaguid, ec.generate_private_key(ec.SECP256R1()), os.urandom(16), 0
        point = self.key.public_key().public_numbers()
        self.cose = bytes.fromhex('a5010203262001215820') + point.x.to_bytes(32, 'big') + bytes.fromhex('225820') + point.y.to_bytes(32, 'big')

    def client(self, kind, challenge):
        return json.dumps({'type': kind, 'challenge': challenge, 'origin': 'http://testserver', 'crossOrigin': False}).encode()

    def made(self, challenge):
        data = (hashlib.sha256(b'testserver').digest() + b'\x45' + struct.pack('>I', 0) + bytes.fromhex(self.aaguid.replace('-', '')) + struct.pack('>H', len(self.id))
                + self.id + self.cose)
        whole = b'\xa3\x63fmt\x64none\x67attStmt\xa0\x68authData\x58' + bytes([len(data)]) + data
        return {'id': b64(self.id), 'rawId': b64(self.id), 'type': 'public-key', 'clientExtensionResults': {},
                'response': {'attestationObject': b64(whole), 'clientDataJSON': b64(self.client('webauthn.create', challenge)), 'transports': ['internal']}}

    def answer(self, challenge):
        self.count += 1
        client = self.client('webauthn.get', challenge)
        data = hashlib.sha256(b'testserver').digest() + b'\x05' + struct.pack('>I', self.count)
        signature = self.key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {'id': b64(self.id), 'rawId': b64(self.id), 'type': 'public-key', 'clientExtensionResults': {},
                'response': {'authenticatorData': b64(data), 'clientDataJSON': b64(client), 'signature': b64(signature), 'userHandle': None}}

    def kept_for(self, user):
        return WebAuthnDevice.objects.create(user=user, name='test', confirmed=True, credential_id=b64(self.id), public_key=b64(self.cose), rp_id='testserver',
                                             aaguid=self.aaguid, device_type=WebAuthnDeviceType.objects.get(aaguid=self.aaguid))


def step(client, flow, data=None, query=''):
    url = f'/api/v3/flows/executor/{flow}/?query={quote(query)}'
    answer = client.get(url) if data is None else client.post(url, json.dumps(data), content_type='application/json')
    for _ in range(15):             # by hand: after each step the same address again, which Django's client takes for a loop
        if not 300 <= answer.status_code < 400:
            break
        answer = client.get(answer.headers['Location'])
    return answer.json()


def walk(client, flow, name=None, key=None, query=''):
    """Answers every step until the end: (the last answer, the flow it ended in)."""
    said, used = step(client, flow, query=query), 0
    for _ in range(10):
        kind = said.get('component')
        if kind == 'ak-stage-identification' and name:
            said, name = step(client, flow, {'component': kind, 'uid_field': name}, query), None
        elif kind == 'xak-flow-redirect' and '/if/flow/' in said.get('to', ''):
            flow, query = said['to'].split('/if/flow/')[1].split('/')[0], said['to'].partition('?')[2]
            said = step(client, flow, query=query)
        elif kind == 'ak-stage-authenticator-webauthn' and key and used < 2:
            used += 1
            key.asked = said['registration']
            said = step(client, flow, {'component': kind, 'response': key.made(said['registration']['challenge'])}, query)
        elif kind == 'ak-stage-authenticator-validate' and key and said['device_challenges'] and used < 4:
            used += 1
            key.offered = [each['id'] for each in said['device_challenges'][0]['challenge'].get('allowCredentials') or []]
            said = step(client, flow, {'component': kind, 'webauthn': key.answer(said['device_challenges'][0]['challenge']['challenge'])}, query)
        else:
            break
    return said, flow


def told(said):
    """What a failed check may print: the step and its own text, no challenge."""
    return {name: said.get(name) for name in ('component', 'error_message', 'response_errors')}


def who(client):
    copy = Client()
    for name, morsel in client.cookies.items():
        copy.cookies[name] = morsel.value
    answer = copy.get('/api/v3/core/users/me/')
    return answer.json()['user']['username'] if answer.status_code == 200 else None


def row_of(client):
    return AuthenticatedSession.objects.get(session__session_key=SessionMiddleware.decode_session_key(client.cookies[settings.SESSION_COOKIE_NAME].value))


def opens(client, client_id):
    """Whether this application's sign-in goes on; the page's text, or where else it leads. A way to the sign-in page is not open."""
    answer = client.get('/application/o/authorize/?' + urlencode({'client_id': client_id, 'response_type': 'code', 'scope': 'openid', 'redirect_uri': 'https://x.example.com/back', 'state': 's'}))
    to = answer.headers.get('Location', '')
    if answer.status_code == 302 and to.startswith(('/if/flow/to-app/', 'https://x.example.com/back?code=')):
        return True, to.partition('?')[0]
    error = to.partition('error=')[2].partition('&')[0]
    return False, f'{answer.status_code} {to.partition("?")[0]} {error} ' + answer.content.decode(errors='replace')


def person(name, *groups, kind='internal'):
    user = User(username=name, email=name, name=name, type=kind)
    user.set_unusable_password()
    user.save()
    user.groups.add(*groups)
    return user


def everything():
    for aaguid in {*module['ALLOWED_AAGUIDS'], *module['PHONE_AAGUIDS'], GOOGLE}:
        WebAuthnDeviceType.objects.get_or_create(aaguid=aaguid, defaults={'description': 'test'})
    staff, callers = Group.objects.create(name='Outside test staff'), Group.objects.create(name='Outside test callers')
    office = Group.objects.create(name='Outside test office')            # a second staff group, on the ERP only
    clerk = person('clerk@staff.example', office)
    plain, erp = person('plain@staff.example', staff), person('erp@staff.example', callers, kind='service_account')
    caller = Token.objects.create(identifier='outside-erp-caller', user=erp, intent=TokenIntents.INTENT_API, expiring=False)
    everybody = WebAuthnDeviceType.objects.filter(aaguid=GOOGLE)            # stands for passkey-providers.json's list for everybody
    ordinary = Flow.objects.create(slug='ordinary', name='ordinary', title='x', designation='authentication')
    use = AuthenticatorValidateStage.objects.create(name='ordinary-use', device_classes=['webauthn'], not_configured_action='deny')
    use.webauthn_allowed_device_types.set(everybody)
    for order, stage in ((10, IdentificationStage.objects.create(name='ask', user_fields=['username', 'email'], pretend_user_exists=True)), (20, use),
                         (100, UserLoginStage.objects.create(name='ordinary-login'))):
        FlowStageBinding.objects.create(target=ordinary, stage=stage, order=order)
    add = Flow.objects.create(slug='add-passkey', name='add-passkey', title='x', designation='stage_configuration', authentication='require_authenticated')
    make = AuthenticatorWebAuthnStage.objects.create(name='ordinary-make', max_attempts=9)
    make.device_type_restrictions.set(everybody)
    FlowStageBinding.objects.create(target=add, stage=make, order=10)
    to_app = Flow.objects.create(slug='to-app', name='to-app', title='x', designation='authorization')
    for slug in ('erp', *OTHERS):
        provider = OAuth2Provider.objects.create(name=slug, client_id=slug, grant_types=['authorization_code'], authorization_flow=to_app, redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, 'https://x.example.com/back')])
        app = Application.objects.create(slug=slug, name=slug, provider=provider)
        if slug in ('erp', 'mail'):         # the others are open to everybody who has signed in: the hard case
            PolicyBinding.objects.create(target=app, group=staff, order=0)
        if slug == 'erp':
            PolicyBinding.objects.create(target=app, group=office, order=1)
    signer = Ed25519PrivateKey.generate()
    public = base64.b64encode(signer.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    profile = {'expect_base_url': BASE, 'site': 'erp.example.com', 'public_key': public, 'caller_group': callers.name, 'staff_groups': [staff.name, office.name], 'erp_clients': ['erp'],
               'applications': ['erp'], 'signin_flow': 'ordinary', 'gate_addresses': [GATE]}
    PROFILE_.append(profile)
    last = [0]

    def call(action, user=MEENA, again=False, token=None, ways=('laptop',)):
        last[0], now = max(last[0] + 1, int(time.time() * 1000)), int(time.time())
        said = json.dumps({'action': action, 'user': user, 'starts': now, 'ends': now + 14 * DAY, 'case': CASE, 'again': again, 'ways': list(ways), 'at': last[0]}, separators=(',', ':'))
        proof = signer.sign(json.dumps(['unformat-outside-1', 'erp.example.com', said], separators=(',', ':')).encode())
        answer = Client().get('/api/v3/core/applications/outside-reader-commands/check_access/', HTTP_AUTHORIZATION='Bearer ' + (token or caller.key),
                              HTTP_X_UNFORMAT_OUTSIDE=base64.b64encode(said.encode()).decode() + '.' + base64.b64encode(proof).decode())
        return answer.status_code == 200 and answer.json().get('passing') is True

    receipt = Path(tempfile.mkdtemp()) / 'receipt.json'
    found = module['plan'](profile)['problems']
    check(found == [], f'the plan has no problem {found or ""}')
    module['apply'](profile, receipt)
    left = module['check'](profile)
    check(left == [] and module['apply'](profile, receipt) == [], f'apply, then check is empty and a second apply changes nothing {left or ""}')

    # ---------- everybody else, as before ----------
    google, hello = Passkey(GOOGLE), Passkey(HELLO)
    google.kept_for(plain)
    browser = Client()
    said, ended = walk(browser, 'ordinary', plain.username, google)
    check(who(browser) == plain.username and ended == 'ordinary', f'one of the staff signs in as before {told(said)}')
    check(all(opens(browser, slug)[0] for slug in ('erp', *OTHERS)), 'and opens every application as before')
    said, _ = walk(browser, 'add-passkey', key=Passkey(HELLO))
    check(said.get('component') == 'ak-stage-authenticator-webauthn' and said.get('response_errors') and WebAuthnDevice.objects.filter(user=plain).count() == 1,
          'a key with the mark of Windows Hello is refused to one of the staff when it is made')
    said, _ = walk(browser, 'add-passkey', key=Passkey(GOOGLE))
    check(WebAuthnDevice.objects.filter(user=plain).count() == 2, f'while an approved kind is made there {told(said)}')
    WebAuthnDevice.objects.filter(user=plain).delete()
    hello.kept_for(plain)
    browser = Client()
    walk(browser, 'ordinary', plain.username, hello)
    check(who(browser) is None, 'and refused at the sign-in')
    said, _ = walk(Client(), 'outside-reader-signin')
    check(said.get('component') == 'ak-stage-access-denied', f'the own flow cannot be opened by its address {told(said)}')

    # ---------- the link and the passkey ----------
    check(not call('admit', user=plain.username), 'an ordinary account is not made into an outside reader')
    check(not call('admit', token='x' * 60), 'nor is anybody heard without the ERP\'s token')
    check(call('admit') and call('invite'), 'the ERP lets a person in and asks for a link')
    meena, link = User.objects.get(username=MEENA), Invitation.objects.get(name__startswith='outside-')
    laptop = Passkey(HELLO)
    said, _ = walk(Client(), 'outside-reader-passkey', key=Passkey(GOOGLE), query=f'itoken={link.pk}')
    check(said.get('component') == 'ak-stage-authenticator-webauthn' and said.get('response_errors') and not WebAuthnDevice.objects.filter(user=meena).exists(),
          f'a passkey of another kind is not made {told(said)}')
    said, _ = walk(Client(), 'outside-reader-passkey', key=laptop, query=f'itoken={link.pk}')
    check(module['TEXTS']['outside_link'] in json.dumps(said), f'the link was used up when it was opened {told(said)}')
    check(call('invite'), 'a new link while there is no key')
    link = Invitation.objects.get(name__startswith='outside-')
    browser = Client()
    said, _ = walk(browser, 'outside-reader-passkey', key=laptop, query=f'itoken={link.pk}')
    check(who(browser) == MEENA, f'the passkey of the laptop is made with the link and signs in {told(said)}')
    check(opens(browser, 'erp')[0], 'the ERP opens')
    for slug in OTHERS:
        done, page = opens(browser, slug)
        check(not done and page.startswith('200 '), f'{slug} is refused, by authentik\'s page of a refusal: {page[:40].split()}')
    check(module['TEXTS']['outside_other'] in page, 'with our text on the page')
    check(who(browser) == MEENA and opens(browser, 'erp')[0], 'and the ERP goes on')

    # ---------- our own checks break ----------
    colleague = Client()
    google.kept_for(plain)
    walk(colleague, 'ordinary', plain.username, google)
    check(who(colleague) == plain.username, 'one of the staff is signed in beside her')
    ExpressionPolicy.objects.filter(name__in=['outside-reader-application', 'outside-reader-other']).update(
        expression=module['HEAD'] + 'raise ValueError("broken by the test")')          # with the tool's mark: apply repairs only its own
    check(not any(opens(browser, slug)[0] for slug in OTHERS), 'with checks that raise an error every other application still refuses her')
    check(all(opens(colleague, slug)[0] for slug in ('erp', *OTHERS)), 'and the staff work on')
    other, hers = Client(), Passkey(GOOGLE)
    hers.kept_for(clerk)
    walk(other, 'ordinary', clerk.username, hers)
    check(who(other) == clerk.username and opens(other, 'erp')[0] and not opens(other, 'mail')[0], 'who is only in the second staff group opens the ERP as before, and the mail no more than before')
    PolicyBinding.objects.filter(target=Application.objects.get(slug='files'), group__name='Outside Readers').update(enabled=False)
    check(opens(browser, 'files')[0], 'the plain rule is what refuses: without it the broken check lets her pass')
    check(module['apply'](profile, receipt) and module['check'](profile) == [] and not opens(browser, 'files')[0], 'the tool finds this and puts it right')
    WebAuthnDevice.objects.filter(user=plain).delete()

    # ---------- signing in again ----------
    browser = Client()
    said, ended = walk(browser, 'ordinary', MEENA, laptop)
    check(who(browser) == MEENA and ended == 'outside-reader-signin', f'she signs in again through the ordinary page {told(said)}')
    check(AuthenticatedSession.objects.filter(user=meena).count() == 1, 'one session at a time')
    end = row_of(browser).session.expires
    check(abs((end - timezone.now()).total_seconds() - 8 * 3600) < 120, 'the session ends after 8 hours')
    opens(browser, 'erp')
    check(row_of(browser).session.expires == end, 'and working on does not move its end')
    claim = ScopeMapping.objects.get(name='outside-reader-claim')
    check(claim.evaluate(user=meena, request=None, token=SimpleNamespace(user=meena, session=row_of(browser))).get('unformat_outside', {}).get('case') == CASE, 'the claim for the ERP')
    second = Passkey(HELLO)
    second.kept_for(meena)
    copy = Client()
    walk(copy, 'ordinary', MEENA, second)
    check(who(copy) is None, 'a second key of the same person does not count')
    check(call('tidy') and WebAuthnDevice.objects.filter(user=meena).count() == 1, 'and is taken away')

    # ---------- the end ----------
    with mock.patch.object(time, 'time', side_effect=lambda: REAL_TIME() + 9 * 3600):
        check(not opens(browser, 'erp')[0], 'after more than 8 hours the ERP does not open again')
    browser = Client()
    walk(browser, 'ordinary', MEENA, laptop)
    with mock.patch.object(time, 'time', side_effect=lambda: REAL_TIME() + 15 * DAY):
        check(not opens(browser, 'erp')[0], 'after the last day nothing opens, without a call of the ERP')
        late = Client()
        said, _ = walk(late, 'ordinary', MEENA, laptop)
        check(who(late) is None and module['TEXTS']['outside_ended'] in json.dumps(said), f'and nobody signs in {told(said)}')
    browser = Client()
    walk(browser, 'ordinary', MEENA, laptop)
    check(who(browser) == MEENA, 'in the period she does')
    check(not call('invite') and WebAuthnDevice.objects.filter(user=meena).exists(), 'a new link needs a new yes')
    check(call('invite', again=True) and not WebAuthnDevice.objects.filter(user=meena).exists() and who(browser) is None, 'with it the old key and its session are gone first')
    link = Invitation.objects.get(name__startswith='outside-')
    browser = Client()
    walk(browser, 'outside-reader-passkey', key=Passkey(HELLO), query=f'itoken={link.pk}')
    check(who(browser) == MEENA, 'the new laptop works')
    meena.groups.add(staff)
    check(not opens(browser, 'mail')[0], 'who becomes one of the staff keeps no session of before')
    call('tidy')
    meena = User.objects.get(pk=meena.pk)
    check([g.name for g in meena.groups.all()] == [staff.name] and 'unformat_outside' not in meena.attributes and not WebAuthnDevice.objects.filter(user=meena).exists(),
          'and is an ordinary account from then on')
    our_computers(call)
    without_a_name(call, plain)
    call('admit', user='second@auditfirm.example')
    check(call('dismiss', user='second@auditfirm.example') and not User.objects.get(username='second@auditfirm.example').is_active, 'stopped: the account is off')

    module['rollback'](receipt)
    check(not User.objects.filter(path='outside-readers/phones').exists() and not Flow.objects.filter(slug__startswith='outside-reader').exists() and not ExpressionPolicy.objects.filter(name__startswith='outside-reader').exists()
          and PolicyBinding.objects.filter(target=Application.objects.get(slug='erp'), group=staff).count() == 1
          and PolicyBinding.objects.filter(target=Application.objects.get(slug='erp'), group=office, order=1).count() == 1
          and not PolicyBinding.objects.filter(group__name='Outside Readers').exists() and Application.objects.get(slug='files').policy_engine_mode == 'any', 'the way back leaves nothing')
    PolicyBinding.objects.filter(group=office).delete()         # the next tests on this server know one staff group


def our_computers(call):
    """P415: the same person with the laptop's passkey, and on our computers with one in the phone; both of one Apple account."""
    ravi, first = 'ravi@auditfirm.example', 'https://erp.example.com/outside-office'
    before = set(User.objects.values_list('pk', flat=True))
    check(call('admit', user=ravi, ways=('laptop', 'office')) and not call('invite', user=ravi, ways=('laptop', 'office')), 'both places, and a link for one at a time')
    row = User.objects.get(username=ravi)
    mark = lambda: User.objects.get(pk=row.pk).attributes['unformat_outside']
    ours = lambda: Client(REMOTE_ADDR=GATE)
    early = ours()
    said, _ = walk(early, 'ordinary', ravi, Passkey(APPLE))
    check(said.get('component') == 'xak-flow-redirect' and said.get('to') == first and who(early) is None, f'on our computer the ERP\'s page comes first {told(said)}')
    check(call('invite', user=ravi, ways=('office',)), 'the ERP has seen the computer and the code: a link for this place')
    holder = User.objects.get(pk=mark()['holder'])
    check(set(User.objects.values_list('pk', flat=True)) - before == {row.pk, holder.pk} and not holder.is_active and holder.email == '' and not holder.groups.exists(), 'one account and one switched-off holder without an address')
    mac, phone = Passkey(APPLE), Passkey(APPLE)
    at_home = Client()
    said, _ = walk(at_home, 'outside-reader-passkey', key=phone, query=f"itoken={Invitation.objects.get(name=mark()['link']).pk}")
    check(module['TEXTS']['outside_only_office'] in json.dumps(said) and who(at_home) is None and not mark()['phone'], f'that link opens nothing outside {told(said)}')
    check(call('invite', user=ravi, ways=('office',)), 'a new one')
    said, _ = walk(ours(), 'outside-reader-passkey', key=Passkey(HELLO), query=f"itoken={Invitation.objects.get(name=mark()['link']).pk}")
    check(said.get('component') == 'ak-stage-authenticator-webauthn' and said.get('response_errors') and not mark()['phone'], 'a passkey that is no phone\'s is not made there')
    check(call('invite', user=ravi, ways=('office',)), 'and one more')
    holder = User.objects.get(pk=mark()['holder'])
    office = ours()
    said, _ = walk(office, 'outside-reader-passkey', key=phone, query=f"itoken={Invitation.objects.get(name=mark()['link']).pk}")
    check(who(office) == ravi and mark()['phone'] and mark()['link'] is None, f'the phone\'s passkey is made, and it signs in as the one account {told(said)}')
    check(said.get('to', '').startswith('https://erp.example.com/api/method/') and said['to'].endswith('.start_signin'), 'and goes on to the ERP by itself')
    claim = ScopeMapping.objects.get(name='outside-reader-claim')
    told_erp = claim.evaluate(user=row, request=None, token=SimpleNamespace(user=row, session=row_of(office))).get('unformat_outside', {})
    check(told_erp.get('place') == 'office', 'the ERP is told that it was one of our computers')
    check(opens(office, 'erp')[0] and not any(opens(office, slug)[0] for slug in OTHERS), 'the ERP opens there and nothing else')
    moved = Client()
    for name, morsel in office.cookies.items():
        moved.cookies[name] = morsel.value
    check(not opens(moved, 'erp')[0], 'its cookie in a browser outside opens nothing')
    check(call('invite', user=ravi, ways=('laptop',)) and mark()['phone'], 'the link for the laptop leaves the phone alone')
    link = Invitation.objects.get(name=mark()['link'])
    browser = Client()
    said, _ = walk(browser, 'outside-reader-passkey', key=mac, query=f'itoken={link.pk}')
    check(who(browser) == ravi, f'the laptop, as before {told(said)}')
    check(said.get('to', '').startswith('https://erp.example.com/api/method/') and said['to'].endswith('.start_signin'), 'and goes on to the ERP by itself')
    check(phone.asked['user']['id'] != mac.asked['user']['id'], 'the phone is told another account id than the laptop: neither passkey takes the place of the other')
    check(phone.asked['authenticatorSelection']['authenticatorAttachment'] == 'cross-platform' and phone.asked['hints'] == ['hybrid'], 'and the browser is asked for a phone')
    check(AuthenticatedSession.objects.filter(user=holder).count() == 0 and AuthenticatedSession.objects.filter(user=row).count() == 1, 'the holder has no session; the person has one')
    again = ours()
    said, _ = walk(again, 'ordinary', ravi, phone)
    check(who(again) == ravi and phone.offered == [b64(phone.id)], f'the next time without a code, and only the phone\'s passkey is offered {told(said)}')
    said, _ = walk(ours(), 'ordinary', ravi, mac)
    check('Invalid device' in json.dumps(said), f'the laptop\'s passkey does not count on our computer {told(said)}')
    outside = Client()
    said, _ = walk(outside, 'ordinary', ravi, phone)
    check(who(outside) is None and phone.offered == [b64(mac.id)], f'the phone\'s does not count in a browser outside {told(said)}')
    walk(outside, 'ordinary', ravi, mac)
    check(who(outside) == ravi, 'where the laptop\'s still does')
    direct = [Client(), ours()]
    for one in direct:
        walk(one, 'ordinary', holder.username, phone)
    check(not any(who(one) for one in direct), 'nobody signs in as the holder by its name')
    bare = Flow.objects.create(slug='any-passkey', name='any-passkey', title='x', designation='authentication')
    use = AuthenticatorValidateStage.objects.create(name='any-use', device_classes=['webauthn'], not_configured_action='deny')
    for order, stage in ((20, use), (100, UserLoginStage.objects.create(name='any-login'))):
        FlowStageBinding.objects.create(target=bare, stage=stage, order=order)
    one = Client()
    said, _ = walk(one, 'any-passkey', key=phone)
    check(who(one) is None, f'nor by the passkey alone, without a name, also where no rule of ours stands {told(said)}')
    api = Client().get('/api/v3/core/users/?' + urlencode({'email': ravi}), HTTP_AUTHORIZATION='Bearer ' + admin_token())
    check([r['username'] for r in api.json()['results']] == [ravi], 'who looks for the mail address finds one account')
    check(call('admit', user=ravi, ways=('laptop',)) and not User.objects.filter(pk=holder.pk).exists() and mark()['key'] and who(outside) is None,
          'only the laptop from now on: the holder and the sessions are gone, the laptop\'s passkey stays')
    said, _ = walk(ours(), 'ordinary', ravi, mac)
    check(module['TEXTS']['outside_only_laptop'] in json.dumps(said), 'and our computer says no')
    check(call('admit', user=ravi, ways=('office',)) and call('invite', user=ravi, ways=('office',)) and not mark()['key'], 'only our computers: the laptop\'s passkey is gone')
    said, _ = walk(Client(), 'ordinary', ravi, mac)
    check(module['TEXTS']['outside_only_office'] in json.dumps(said), 'and the laptop says no')
    check(call('dismiss', user=ravi) and not User.objects.filter(path='outside-readers/phones').exists(), 'stopped: no holder is left')
    check(not WebAuthnDevice.objects.filter(aaguid=APPLE).exists(), 'and with the holder its passkey is gone from the database')


def without_a_name(call, plain):
    """The page that asks for the passkey at once (../signin-page) beside this tool: nobody from outside types a mail address, and the staff's page is as it was."""
    from authentik.brands.models import Brand
    page = {'__name__': 'signin_page'}
    exec(compile(Path('/signin-page/signin_page.py').read_text(), 'signin_page.py', 'exec'), page)
    AuthenticatorValidateStage.objects.filter(name='ordinary-use').update(webauthn_user_verification='required')
    Brand.objects.get_or_create(domain='outside-test')
    settings_ = {'expect_base_url': BASE, 'brand_domain': 'outside-test', 'signin_flow': 'ordinary', 'outside_readers': 'outside-reader'}
    receipt = Path(tempfile.mkdtemp()) / 'page.json'
    found = page['plan'](settings_)
    check(found['problems'] == [], f'the page\'s plan has no problem {found["problems"]}')
    page['apply'](settings_, receipt)
    left = page['check'](settings_)
    check(left == [] and module['_look'](module['checked'](PROFILE_[0])) == ([], []), f'both tools find everything in place {left}')
    kinds = {str(t.aaguid) for t in AuthenticatorValidateStage.objects.get(name='cloud-signin-passkey').webauthn_allowed_device_types.all()}
    check(kinds == {GOOGLE}, 'the page for everybody takes the kinds of the ordinary sign-in and no other')

    def browser(**more):
        return Client(HTTP_USER_AGENT='Mozilla/5.0 (Windows NT 10.0; Win64; x64)', HTTP_SEC_FETCH_SITE='same-origin', **more)
    to = '/application/o/authorize/?client_id=erp&anybody=1'
    plainly, marked = urlencode({'next': to}), urlencode({'next': to + '&way=email'})
    start = lambda client, key, query: (*walk(client, 'cloud-signin', key=key, query=query), client)

    lena, laptop, phone = 'lena@auditfirm.example', Passkey(HELLO), Passkey(GOOGLE)
    mark = lambda: User.objects.get(username=lena).attributes['unformat_outside']
    call('admit', user=lena, ways=('laptop', 'office'))
    for place, key, where in (('office', phone, {'REMOTE_ADDR': GATE}), ('laptop', laptop, {})):
        call('invite', user=lena, ways=(place,))
        walk(Client(**where), 'outside-reader-passkey', key=key, query=f"itoken={Invitation.objects.get(name=mark()['link']).pk}")
    check(mark()['key'] and mark()['phone'], 'somebody with a passkey on the laptop and one in the phone')

    used = phone.count
    said, ended, office = start(browser(REMOTE_ADDR=GATE), phone, plainly)
    check(who(office) == lena and ended == 'outside-reader-signin', f'our computer: the phone scanned on the page for everybody is enough, without a name {told(said)}')
    check(phone.count == used + 1 and phone.offered == [], 'with one scan, and the page named no key')
    check(said.get('to') == to, f'and back to where the person was going {said.get("to")}')
    check(opens(office, 'erp')[0] and not any(opens(office, slug)[0] for slug in OTHERS), 'the ERP opens and nothing else')
    used = laptop.count
    said, ended, home = start(browser(), laptop, marked)
    check(who(home) == lena and ended == 'outside-reader-signin' and laptop.offered == [] and laptop.count == used + 1, f'the own laptop, marked by the ERP: its passkey at once, without a name {told(said)}')
    check(said.get('to') == to + '&way=email', f'and back {said.get("to")}')
    said, _, other = start(browser(), phone, plainly)
    check(who(other) is None and module['TEXTS']['outside_key'] in json.dumps(said), f'the phone\'s opens nothing in a browser outside {told(said)}')
    said, _, other = start(browser(), laptop, plainly)
    check(who(other) is None and 'Invalid device type' in json.dumps(said), f'Windows Hello stays refused on the page for everybody {told(said)}')
    said, _, other = start(browser(REMOTE_ADDR=GATE), laptop, marked)
    check(who(other) is None and 'Invalid device type' in json.dumps(said), f'and on our computer {told(said)}')

    google, hello = Passkey(GOOGLE), Passkey(HELLO)
    google.kept_for(plain), hello.kept_for(plain)
    said, ended, staff = start(browser(), google, plainly)
    check(who(staff) == plain.username and ended == 'cloud-signin' and opens(staff, 'mail')[0], f'one of the staff signs in on the page as before {told(said)}')
    for key, text in ((hello, module['TEXTS']['outside_key']), (google, 'Invalid device type')):
        said, _, other = start(browser(), key, marked)
        check(who(other) is None and text in json.dumps(said), f'a key of the staff opens nothing in the readers\' own flow {told(said)}')
    said, ended = walk(other, 'cloud-signin-email', plain.username, google)
    check(who(other) == plain.username and ended == 'ordinary' and said.get('to') == to + '&way=email', f'"Use email instead" from there lets the staff in and leads back {told(said)}')
    said, ended = walk(other, 'cloud-signin-email', lena, laptop)
    check(who(other) == lena and ended == 'outside-reader-signin', f'and the outside reader with the name {told(said)}')
    for held, key, query, where in ((browser(REMOTE_ADDR=GATE), phone, plainly, 'on our computer'), (browser(), laptop, marked, 'on a laptop')):
        start(held, google, plainly)
        before, sessions = who(held), [SessionMiddleware.decode_session_key(held.cookies[settings.SESSION_COOKIE_NAME].value)]
        said, _, _ = start(held, key, query)
        length = (row_of(held).session.expires - timezone.now()).total_seconds() if who(held) else 0
        check(abs(length - 8 * 3600) < 120, f'{where}: the new login has its own 8 hours {length}')
        check(AuthenticatedSession.objects.filter(user=plain, session__session_key=sessions[0]).count() == 0, f'{where}: and the other one is gone')
        check(before == plain.username and who(held) == lena and said.get('to', '').startswith(to), f'{where}, with a login of somebody else still held: signed in and back {told(said)} {said.get("to")}')
    anew = '/application/o/authorize/?' + urlencode({'client_id': 'erp', 'response_type': 'code', 'scope': 'openid', 'redirect_uri': 'https://x.example.com/back', 'state': 's', 'prompt': 'login', 'anybody': 1})
    for key, more, marks in ((phone, {'REMOTE_ADDR': GATE}, ''), (laptop, {}, '&way=email')):
        for first in (None, google):
            once = browser(**more)
            if first:
                start(once, first, plainly)
            once.get(anew + marks)          # as a browser does: authentik notes there whose login it was
            said, _, _ = start(once, key, urlencode({'next': anew + marks}))
            goes = once.get(said.get('to', '/')).headers.get('Location', '')
            check(who(once) == lena and goes.startswith(('/if/flow/to-app/', 'https://x.example.com/back?code=')), f'asked anew on purpose, {"somebody" if first else "nobody"} signed in before: one passkey is enough {goes.partition("?")[0]}')
    with mock.patch.object(time, 'time', side_effect=lambda: REAL_TIME() + 15 * DAY):
        for key, query, more in ((phone, plainly, {'REMOTE_ADDR': GATE}), (laptop, marked, {})):
            said, _, late = start(browser(**more), key, query)
            check(who(late) is None and module['TEXTS']['outside_ended'] in json.dumps(said), f'after the last day nobody signs in {told(said)}')
    ExpressionPolicy.objects.filter(name__in=['outside-reader-proven', 'cloud-signin-reader']).update(expression=module['HEAD'] + 'raise ValueError("broken by the test")')
    _, ended, other = start(browser(REMOTE_ADDR=GATE), phone, plainly)
    check(who(other) is None and ended == 'cloud-signin', 'with a broken rule the phone\'s passkey opens nothing')
    said, ended = walk(browser(), 'cloud-signin', lena, laptop, marked)
    check(ended == 'outside-reader-signin' and said.get('to') == to + '&way=email', f'and a marked browser gets the page with the name {told(said)}')
    page['rollback'](receipt)
    check(not Flow.objects.filter(slug__startswith='cloud-signin').exists() and not ExpressionPolicy.objects.filter(name__startswith='cloud-signin').exists()
          and FlowStageBinding.objects.filter(stage__name='outside-reader-lead').count() == 1, 'the page\'s way back leaves the readers\' tool whole')
    WebAuthnDevice.objects.filter(user=plain).delete()
    call('dismiss', user=lena)


def admin_token():
    boss = User.objects.filter(username='trial-boss').first() or person('trial-boss')
    group, _ = Group.objects.get_or_create(name='trial-bosses', defaults={'is_superuser': True})
    boss.groups.add(group)
    return Token.objects.get_or_create(identifier='trial-boss', defaults={'user': boss, 'intent': TokenIntents.INTENT_API, 'expiring': False})[0].key


try:
    everything()
finally:
    from authentik.events.models import Event
    for event in Event.objects.filter(action='policy_exception'):
        print('policy error:', str(event.context.get('exception') or event.context.get('message'))[:600])
print('NATIVE_OK' if not failed else 'NATIVE_FAILED', len(passed), len(failed))
