"""phone_signin.py beside today's sign-in, on a REAL authentik of the release we run (P422). Only on a throwaway one: it makes accounts and flows.

    SIGNIN_PAGE_THROWAWAY=yes ak shell -c "exec(open('/phone-signin/test_guards.py').read())"

Today's sign-in is built as signin-page/test_native.py builds it. On it stand the real browser block, the real "thin client only" group, and the rules
of the phones' keys: the real ones of app-keys/ (P173) when /app-keys is there, else rules of the same names, places and answers. The page without
a mail address (`cloud-signin`) is made as well. Every guard is tried before the finger, and between the finger and the computer where that can
happen, and then once more with the guard taken out: the same way must then get through. Written with AI assistance (Claude).
"""
from pathlib import Path as _Path

exec(compile(_Path('/signin-page/test_native.py').read_text().split('\ndef everything():')[0], '/signin-page/test_native.py', 'exec'))

import http.cookiejar  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from authentik.core.models import PropertyMapping  # noqa: E402
from authentik.policies.engine import PolicyEngine  # noqa: E402
from authentik.stages.user_logout.models import UserLogoutStage  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402

tools = {}
for name, path in (('phone', 'phone-signin/phone_signin.py'), ('block', 'browser-block/browser_block_signin.py'), ('thin', 'thinclient-only/thinclient_only_access.py'),
                   ('claim', 'login-claim/login_claim.py')):
    tools[name] = {'__name__': name}
    exec(compile(_Path('/' + path).read_text(), path, 'exec'), tools[name])
APP_KEY, SITE = '3afe8bda-553a-4a9d-bf07-f7a98be90bd6', 'erp.example.com'
THIN, DESKTOP, OUTSIDE = '10.0.1.250', '10.0.1.251', '203.0.113.7'
SIGNER = Ed25519PrivateKey.generate()
PUBLIC = base64.b64encode(SIGNER.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
REAL_KEYS = _Path('/app-keys/app_keys.py').exists()
space, vectors, numbers, CHAIN = {}, {}, [], None
if REAL_KEYS:
    SOURCE = _Path('/app-keys/app_keys.py').read_text()
    exec(compile(SOURCE, 'app_keys.py', 'exec'), space)
    exec(compile(_Path('/app-keys/testvectors.py').read_text(), 'testvectors.py', 'exec'), vectors)
    CHAIN = vectors['Chain']()
SUSPENDED = 'app_keys_suspension'
OURS = ('computer-proof', 'computer-signin', 'computer-unlock')


class AppKey(Passkey):
    """The phone app's own key: it counts even for a computer, and brings its person's handle."""
    def __init__(self, user, kind='phone', step=2, recorded=True):
        super().__init__(APP_KEY)
        self.step, self.count, self.handle = step, 0, b64(user.uid.encode())
        pem = ''
        if CHAIN:
            _, _, facts = CHAIN.attest(os.urandom(32))
            self.key, self.id, self.cose, pem = facts['credential_key'], facts['credential_id'], facts['public_key_cose'], facts['leaf_pem']
        self.row = WebAuthnDevice.objects.create(user=user, name='ERP Mobile', confirmed=True, credential_id=b64(self.id), public_key=b64(self.cose), rp_id=HOST, aaguid=APP_KEY,
                                                 device_type=WebAuthnDeviceType.objects.get(aaguid=APP_KEY), attestation_certificate_pem=pem)
        if recorded:
            record = {'user': user.pk, 'device': self.row.pk, 'credential_id': self.row.credential_id, 'aaguid': APP_KEY, 'kind': kind, 'verified_at': 'x', 'request': 'x',
                      'security_level': 'TrustedEnvironment', 'boot_state': 'Verified', 'chain_serials': ['01']}
            if CHAIN:
                record |= {'cose_sha256': hashlib.sha256(self.cose).hexdigest(), 'leaf_sha256': hashlib.sha256(facts['leaf'].public_bytes(serialization.Encoding.DER)).hexdigest()}
                record['mac'] = space['_mac'](space['record_payload'](record))
            user.refresh_from_db()
            user.attributes = {**user.attributes, 'app_keys': {**user.attributes.get('app_keys', {}), str(self.row.pk): record}}
            user.save(update_fields=['attributes'])

    def answer(self, challenge):
        self.count += self.step - 1
        return super().answer(challenge)


STAND_IN = {        # only while app-keys/ is not in this repository: the same names, places and answers
    'handle': '''import base64
http = request.http_request
answer = (getattr(http, "data", None) or {}).get("webauthn") if http is not None and http.method == "POST" else None
if not isinstance(answer, dict):
    return True
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
device = WebAuthnDevice.objects.filter(credential_id=str(answer.get("id"))).select_related("user").first()
return device is None or str(device.aaguid) != "%s" or (answer.get("response") or {}).get("userHandle") in (None, "", base64.urlsafe_b64encode(device.user.uid.encode()).rstrip(b"=").decode())''' % APP_KEY,
    'signin': '''context = request.context["flow_plan"].context
devices = (context.get("auth_method_args") or {}).get("mfa_devices") or []
person = context.get("pending_user")
if len(devices) != 1 or person is None:
    return False
row = (type(person).objects.get(pk=person.pk).attributes.get("app_keys") or {}).get(str(devices[0].pk))
if str(devices[0].aaguid) != "%s":
    return True
even = devices[0].sign_count %% 2 == 0
if not row or row["kind"] == "tablet" and even:
    return False
context["auth_method_args"]["unformat_device"] = "qr" if even else row["kind"]
return True''' % APP_KEY,
    'suspended': '''person = request.context["flow_plan"].context.get("pending_user")
return person is not None and not (type(person).objects.get(pk=person.pk).attributes or {}).get("%s")''' % SUSPENDED,
    'session': 'return request.http_request.user.is_authenticated'}


def key_rules(flow):
    """The rules of the phones' keys where app-keys/ puts them."""
    raw = None
    if REAL_KEYS:
        raw = {'signing_digests': [vectors['DEBUG_DIGEST']], 'attestation_roots': [CHAIN.root_pem], 'revocation': 'off', 'apple_group': 'guards-apple',
               'invitation_issuer_group': 'guards-issuers', 'enrollment_flow': 'guards-enrol', 'user_groups': ['Workspace Users'], 'tablet_flow': 'guards-tablet',
               'tablet_issuer_group': 'guards-tablet-issuers', 'counter_route': 'parity'}
    made = {}
    for kind, order in (('handle', 20), ('signin', 22), ('suspended', 23), ('session', 32)):
        policy = ExpressionPolicy.objects.create(name='app-keys-' + kind, expression=space['render_policy'](SOURCE, raw, kind) if REAL_KEYS else STAND_IN[kind])
        if kind == 'handle':
            step = FlowStageBinding.objects.get(target=flow, order=order)
        else:
            step = FlowStageBinding.objects.create(target=flow, stage=DenyStage.objects.create(name='app-keys-deny-' + kind, deny_message='refused ' + kind), order=order,
                                                   evaluate_on_plan=False, re_evaluate_policies=True)
        made[kind] = PolicyBinding.objects.create(target=step, policy=policy, order=5, negate=kind != 'handle', failure_result=kind != 'handle')
    return made


def signed(*parts):
    return base64.b64encode(SIGNER.sign(json.dumps(list(parts), separators=(',', ':')).encode())).decode()


STARTED = {}            # {R: who started it at the business system}


def note(r, f, purpose='sign_in', at=0, signer=SIGNER, **other):
    raw = json.dumps({'person': STARTED.get(r, ''), 'uid': '', 'kind': 'unformat-computer-signin-1', 'purpose': purpose, 'site': SITE, 'number_hash': r, 'browser': f, 'device': 'pc-2', 'at': time.time() + at, **other}).encode()
    return base64.b64encode(raw).decode() + '.' + base64.b64encode(signer.sign(raw)).decode()


class Browser(Client):
    def __init__(self, address=THIN, agent=PAGE):
        super().__init__(REMOTE_ADDR=address, HTTP_USER_AGENT=agent)

    def step(self, slug, data=None):
        url = f'/api/v3/flows/executor/{slug}/'
        answer = self.get(url) if data is None else self.post(url, json.dumps(data), content_type='application/json')
        for _ in range(8):
            if not 300 <= answer.status_code < 400:
                break
            answer = self.get(answer.headers['Location'])
        return answer.json()

    def who(self):
        copy = Client(REMOTE_ADDR=self.defaults['REMOTE_ADDR'])
        for name, morsel in self.cookies.items():
            copy.cookies[name] = morsel.value
        answer = copy.get('/api/v3/core/users/me/')
        return answer.json()['user']['username'] if answer.status_code == 200 else None


def finger(name, key, n=None):
    """The phone: (N, R, the last answer, whether the fingerprint was asked for)."""
    n = n or os.urandom(8).hex()
    numbers.append(n)
    r, phone, asked = hashlib.sha256(bytes.fromhex(n)).hexdigest(), Browser(OUTSIDE, PHONE), False
    STARTED.setdefault(r, name.lower())
    phone.step('computer-proof')
    said = phone.step('computer-proof', {'component': 'ak-stage-prompt', 'number_hash': r})
    if said.get('component') == 'ak-stage-identification':
        said = phone.step('computer-proof', {'component': said['component'], 'uid_field': name})
    if said.get('component') == 'ak-stage-authenticator-validate' and said['device_challenges']:
        asked = True
        said = phone.step('computer-proof', {'component': said['component'], 'webauthn': key.answer(said['device_challenges'][0]['challenge']['challenge'])})
    return n, r, said, asked


def typed(pc, n, r, text=note):
    """The computer: F, the note and N."""
    said = pc.step('computer-signin')
    f = next((row['initial_value'] for row in said.get('fields', []) if row['field_key'] == 'browser'), None)
    pc.last = pc.step('computer-signin', {'component': 'ak-stage-prompt', 'browser': f, 'note': text(r, f), 'number': n})
    return pc.last


def go(user, key, between=None, pc=None):
    """All of it. Answers who is signed in at the computer."""
    pc = pc or Browser()
    n, r, said, _ = finger(user.username, key)
    if between:
        between(r)
    LAST[:] = [said, typed(pc, n, r)]
    return pc.who()


LAST = []


def told():
    """What the last try got, for a failed line: no number stands in it."""
    event = Event.objects.filter(action='custom_app_keys').order_by('-created').first()
    return [{k: str(said.get(k))[:120] for k in ('component', 'error_message', 'to')} for said in LAST], event and {k: str(v)[:80] for k, v in event.context.items() if k in ('code', 'gate', 'result')}


def guards():
    staff, old, provider, brand = build()
    app_kind, _ = WebAuthnDeviceType.objects.get_or_create(aaguid=APP_KEY, defaults={'description': 'ERP Mobile'})
    FlowStageBinding.objects.get(target=old, order=20).stage.authenticatorvalidatestage.webauthn_allowed_device_types.add(app_kind)
    # Today's own gates know the approved kinds of keys by number: ours among them, as on a site where our app's keys are allowed.
    for name in ('page-eligible', 'page-gate'):
        policy = ExpressionPolicy.objects.get(name=name)
        text = policy.expression.replace(f'"{GOOGLE}"', f'"{GOOGLE}", "{APP_KEY}"').replace(f"'{GOOGLE}'", f"'{GOOGLE}', '{APP_KEY}'")
        assert text != policy.expression, name
        ExpressionPolicy.objects.filter(pk=policy.pk).update(expression=text)
    PolicyBinding.objects.filter(policy__name='page-handle').delete()            # the real one of app-keys/ comes in its place
    eligible = ExpressionPolicy.objects.get(name='page-eligible').expression
    bound = key_rules(old)

    callers = Group.objects.create(name='callers')
    erp = User.objects.create(username='erp-calls', name='erp-calls', type='service_account')
    erp.groups.add(callers)
    block = {'expect_base_url': BASE, 'thin_gate_addresses': [THIN], 'desktop_gate_addresses': [DESKTOP], 'caller_group': 'callers', 'erp_clients': ['page-erp'],
             'app_returns': {}, 'chat': False, 'ends_otherwise': {'page-erp': 'test'}}
    places = Path(tempfile.mkdtemp())
    tools['block']['apply'](block, places / 'block.json')
    thin = {'group': 'Thin client only', 'gate_addresses': [THIN], 'policy': 'thinclient-only-outside', 'stage': 'thinclient-only-refused'}
    tools['thin']['apply'](thin, places / 'thin.json')
    page = {'expect_base_url': BASE, 'brand_domain': BRAND, 'signin_flow': OLD, 'login_rules': {'page-eligible': read(eligible)}}
    module['apply'](page, places / 'page.json')
    ann, ben = person('ann@staff.example', staff), person('ben@staff.example', staff)
    key, bens = AppKey(ann), AppKey(ben)
    qr, ordinary = AppKey(ann), Passkey().kept_for(ann)          # by QR the phone gives the app's own key too, with an even counter

    # ---------- today's two pages, before and after ----------
    def today(slug):
        tab = Tab()
        tab.open()
        return tab.on(ann.username, qr).who()

    def all_else():
        """Every flow, step, rule and stage but ours, as text."""
        ours = ('phone-signin', 'computer-')
        rows = []
        for model, extra in ((Flow, ()), (FlowStageBinding, ('target__slug',)), (PolicyBinding, ('policy__name',)), (ExpressionPolicy, ()), (Stage, ()), (Brand, ()), (Application, ()),
                             (AuthenticatorValidateStage, ()), (IdentificationStage, ()), (UserLoginStage, ()), (DenyStage, ())):
            fields = [f.attname for f in model._meta.concrete_fields]
            kept = [pk for slug in OURS for pk in FlowStageBinding.objects.filter(target__slug=slug).values_list('policybindingmodel_ptr', flat=True)]
            kept += list(Flow.objects.filter(slug__in=OURS).values_list('policybindingmodel_ptr', flat=True))
            for row in model.objects.values(*fields, *extra):
                if any(str(row.get(k, '')).startswith(ours) for k in ('slug', 'name', 'target__slug', 'policy__name')) or row.get('target_id') in kept:
                    continue
                rows.append(json.dumps({'model': model.__name__, **{k: str(v) for k, v in row.items() if k not in ('last_updated', 'last_used')}}, sort_keys=True))
        return sorted(rows)
    check(today(OLD) == ann.username, 'before: today\'s page, by QR')
    before = all_else()
    profile = {'expect_base_url': BASE, 'signin_flow': OLD, 'site': SITE, 'public_key': PUBLIC, 'caller_group': 'callers', 'login_rules': page['login_rules']}
    phone = tools['phone']

    # ---------- without the rules of the phones' keys ----------
    PolicyBinding.objects.filter(pk__in=[b.pk for b in bound.values()]).update(enabled=False)
    said = phone['plan'](profile)
    check(said['problems'] == [] and any('app-keys-signin' in line and 'stays closed' in line for line in said['after']), f'the plan names the missing key rules {said}')
    phone['apply'](profile, places / 'phone.json')
    _, _, answer, asked = finger(ann.username, key)
    check(answer.get('component') == 'ak-stage-access-denied' and not asked, 'without them the phone is refused, and no fingerprint is asked for')
    check(any('app-keys' in line for line in phone['check'](profile)) and not command(erp, 'standing'), 'the check is red, and the business system hears it')
    PolicyBinding.objects.filter(pk__in=[b.pk for b in bound.values()]).update(enabled=True)
    check(go(ann, key) is None, 'back again, but not applied since: still closed')
    phone['apply'](profile, places / 'phone.json')
    claims = {'expect_base_url': BASE, 'providers': ['page-erp'], 'login_flows': [OLD, NEW, 'computer-signin'], 'gate_addresses': [THIN], 'desktop_gate_addresses': [DESKTOP]}
    check(any('login-claim' in line for line in phone['check'](profile)), 'the check asks for the claim as well')
    tools['claim']['apply'](claims, places / 'claim.json')
    check(phone['check'](profile) == [] and command(erp, 'standing'), f'now it is open {phone["check"](profile)}')
    claimed = all_else()
    check([row for row in claimed if row not in before] == [] and [row for row in before if row not in claimed] == [], f'nothing of today\'s sign-in was changed: {len(before)} compared')
    for name, (tool, theirs) in {'browser-block': (tools['block'], block), 'thinclient-only': (tools['thin'], thin), 'signin-page': (module, page)}.items():
        left = [line for line in tool['check'](theirs) if 'login-claim' not in line]
        check(left == [], f'{name}: its own check is content with our flows {left}')

    # ---------- as it should go ----------
    check(go(ann, key) == ann.username or print(told(), flush=True), 'a thin client is signed in')
    check(go(ann, key, pc=Browser(DESKTOP)) == ann.username, 'a Windows client too')
    check(today(OLD) == ann.username, 'today\'s page by QR works beside it')
    module['switch_on'](page)
    tab = Tab().open()
    check(tab.on(None, qr).who() == ann.username and tab.flows == [NEW], 'and the page without a mail address, by QR')
    check(go(ann, key) == ann.username, 'and the code way beside that page')
    check(phone['check'](profile) == [], 'the switch of that page closes nothing here')

    # ---------- each guard, and the same with the guard taken out ----------
    def attack(name, way, line, rule='admit'):
        """`way` is refused; with `line` of our rule taken out it gets through. Text, or (old, new)."""
        check(way() is None, f'refused: {name}')
        policy = ExpressionPolicy.objects.get(name='phone-signin-' + rule)
        was, now = line if isinstance(line, tuple) else (line, 'False')
        check(was in policy.expression, f'the check stands in the rule: {was[:60]}')
        ExpressionPolicy.objects.filter(pk=policy.pk).update(expression=policy.expression.replace(was, now))
        got = way()
        ExpressionPolicy.objects.filter(pk=policy.pk).update(expression=policy.expression)
        check(got is not None, f'and without it, it would get through: {name}')

    def without(binding, name, way, *more):
        """A rule of today's: taken out everywhere, and the fingerprint made anew, as an operator would. `more`: the others that refuse the same."""
        check(way() is None, f'refused: {name}')
        policies = list(ExpressionPolicy.objects.filter(name__in=[binding, *more]))
        for policy in policies:
            place = PolicyBinding.objects.filter(policy=policy, enabled=True).first()
            refuses = DenyStage.objects.filter(pk=FlowStageBinding.objects.get(policybindingmodel_ptr=place.target_id).stage_id).exists()
            # Made harmless, not switched off: a step that refuses and has no rule left refuses everybody.
            ExpressionPolicy.objects.filter(pk=policy.pk).update(expression=f'return {not refuses or place.negate}')
        check(go(ben, bens) is None, f'a rule of today\'s is gone ({binding}): the whole way closes by itself')
        kept = {q.pk: q.expression for q in ExpressionPolicy.objects.filter(name__startswith='phone-signin-')}
        for pk, text in kept.items():
            ExpressionPolicy.objects.filter(pk=pk).update(expression=text.replace('return not missing and bool(kept) and kept == now', 'return True'))
        check(way() is not None, f'and without that rule it would get through: {name}')
        for pk, text in kept.items():
            ExpressionPolicy.objects.filter(pk=pk).update(expression=text)
        for policy in policies:
            ExpressionPolicy.objects.filter(pk=policy.pk).update(expression=policy.expression)
        check(go(ben, bens) == ben.username, 'and all is as before')

    def has(user, **attributes):
        def set_it(*_):
            user.refresh_from_db()
            user.attributes = {**user.attributes, **attributes}
            user.save(update_fields=['attributes'])
        return set_it

    def lacks(user, name):
        user.refresh_from_db()
        user.attributes = {k: v for k, v in user.attributes.items() if k != name}
        user.save(update_fields=['attributes'])

    if REAL_KEYS:       # two guards refuse it: theirs comes first, ours is tried with the stand-ins
        check(go(ann, ordinary) is None and (told()[1] or {}).get('gate') == 'signin', f'refused by the rules of the phones\' keys: an ordinary passkey of the same person {told()[1]}')
    else:
        attack('an ordinary passkey of the same person', lambda: go(ann, ordinary), ('str(devices[0].aaguid) != APP_KEY or args.get("unformat_device") != "qr" or', ''), 'keep')
    odd = AppKey(ann, step=1)
    odd.count = 0
    attack('an odd counter: the app signing itself in', lambda: (setattr(odd, 'count', odd.count + odd.count % 2), go(ann, odd))[1],
           ('or args.get("unformat_device") != "qr" or devices[0].sign_count % 2', ''), 'keep')
    wrong = AppKey(ann)
    wrong.handle = bens.handle
    without('app-keys-handle', 'a key that names another account', lambda: go(ann, wrong))
    unknown = AppKey(ann, recorded=False)
    check(go(ann, unknown) is None, 'refused: a key that says it is our app\'s and was never recorded')
    tablet = AppKey(ann, kind='tablet')
    check(go(ann, tablet) is None, 'refused: a tablet\'s key')

    # ---------- the note, the number and the proof: each thing that has to fit ----------
    def at_pc(text=note, number=None, before=None):
        n, r, _, _ = finger(ann.username, key)
        if before:
            before(r)
        pc = Browser()
        typed(pc, number(n) if number else n, r, text)
        return pc.who()
    when = ('not 0 <= time.time() - said["at"] + 5 <= FRESH', 'False')
    attack('a made-up number', lambda: at_pc(number=lambda n: os.urandom(8).hex()), 'hashlib.sha256(bytes.fromhex(n)).hexdigest() != said["number_hash"]')
    check(at_pc(number=lambda n: hashlib.sha256(bytes.fromhex(n)).hexdigest()) is None, 'refused: the hash in place of the number')
    attack('a note for another browser', lambda: at_pc(lambda r, f: note(r, 'f' * 32)), 'said["browser"] != mine')
    attack('a note of ten minutes ago', lambda: at_pc(lambda r, f: note(r, f, at=-600)), when)
    attack('a note from the future', lambda: at_pc(lambda r, f: note(r, f, at=600)), when)
    attack('a note of a test copy', lambda: at_pc(lambda r, f: note(r, f, site='test.example.com')), (' and said["site"] == SITE', ''))
    attack('a signed text of another kind', lambda: at_pc(lambda r, f: note(r, f, kind='something-else')), ('said["kind"] == "unformat-computer-signin-1"', 'True'))
    attack('a note nobody signed', lambda: at_pc(lambda r, f: note(r, f, signer=Ed25519PrivateKey.generate())),
           ('    Ed25519PublicKey.from_public_bytes(base64.b64decode(KEY)).verify(base64.b64decode(mark, validate=True), raw)\n', ''))
    attack('a note for unlocking', lambda: at_pc(lambda r, f: note(r, f, 'unlock')), 'said["purpose"] != PURPOSE')
    check(at_pc(lambda r, f: 'x') is None, 'refused: no note')
    attack('another person started it at the business system', lambda: at_pc(lambda r, f: note(r, f, person=ben.username)), 'not theirs(device.user, said)')
    ann.refresh_from_db()
    check(at_pc(lambda r, f: note(r, f, person=ben.username, uid=ann.uid)) is None, 'refused: the same with her account\'s number')

    other = person('name-of-its-own@staff.example', staff)
    others = AppKey(other)
    User.objects.filter(pk=other.pk).update(email='Other@staff.example')
    other.refresh_from_db()

    def by_number(uid):
        n, r, _, _ = finger(other.username, others)
        pc = Browser()
        typed(pc, n, r, lambda r, f: note(r, f, person='other@staff.example', uid=uid))
        return pc.who()
    check(by_number(other.uid) == other.username, 'an account under another name: known by its number and its address')
    check(by_number(ann.uid) is None and by_number('') is None, 'refused: another number, or none')
    holder = person('other@staff.example', staff)
    check(by_number(other.uid) is None, 'refused: the address is another account\'s name')
    holder.delete()

    def age(r):
        cache.set('unformat-phone-signin-' + r, {**cache.get('unformat-phone-signin-' + r), 'until': time.time() - 1}, 60)
    attack('a proof that is too old', lambda: at_pc(before=age), 'proof["until"] < time.time()')

    def no_finger():
        pc, n = Browser(), os.urandom(8).hex()
        typed(pc, n, hashlib.sha256(bytes.fromhex(n)).hexdigest())
        return pc.who()
    check(no_finger() is None, 'refused: the business system alone, with a number of its own and no fingerprint')

    def mixed():
        (_, r, _, _), (n, _, _, _) = finger(ann.username, key), finger(ben.username, bens)
        pc = Browser()
        typed(pc, n, r)
        return pc.who()
    check(mixed() is None, 'refused: the number of another person\'s phone')

    def twice():
        n, r, _, _ = finger(ann.username, key)
        one, two = Browser(), Browser(DESKTOP)
        typed(one, n, r)
        check(one.who() == ann.username, 'the first computer is in')
        typed(two, n, r)
        return two.who()
    once = 'not cache.add(slot("used-" + said["number_hash"]), proof["person"], 10 * KEPT)'
    attack('the same proof on a second computer', twice, once)

    def at_once(many=4):
        """The same proof in several browsers at the same moment: how many logins it made."""
        n, r, _, _ = finger(ben.username, bens)
        pcs, gate = [Browser() for _ in range(many)], threading.Barrier(many)
        opened = [next(row['initial_value'] for row in pc.step('computer-signin')['fields'] if row['field_key'] == 'browser') for pc in pcs]
        before = Event.objects.filter(action='login').count()

        def one(pc, f):
            try:
                gate.wait()
                pc.step('computer-signin', {'component': 'ak-stage-prompt', 'browser': f, 'note': note(r, f), 'number': n})
            finally:
                connection.close()
        threads = [threading.Thread(target=one, args=pair) for pair in zip(pcs, opened)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        return Event.objects.filter(action='login').count() - before
    got = [at_once() for _ in range(6)]
    check(got == [1] * 6, f'four browsers at the same moment, six times: one login each time {got}')

    n, _, _, _ = finger(ann.username, key)
    check(finger(ben.username, bens, n)[2].get('component') == 'ak-stage-access-denied', 'refused: a number that another phone has in use')

    gone = person('gone@staff.example', staff)
    its = AppKey(gone)

    def removed(_):
        WebAuthnDevice.objects.filter(pk=its.row.pk).update(confirmed=False)
    check(go(gone, its, removed) is None, 'refused: the key was taken away in between')
    WebAuthnDevice.objects.filter(pk=its.row.pk).update(confirmed=True)
    check(go(gone, its) == gone.username, 'and with the key it works')
    check(go(gone, its, lambda _: User.objects.filter(pk=gone.pk).update(is_active=False)) is None, 'refused: switched off in between')
    _, _, answer, asked = finger(gone.username, its)
    check(answer.get('component') == 'ak-stage-access-denied' and not asked, 'switched off before: refused without a fingerprint')
    User.objects.filter(pk=gone.pk).update(is_active=True)

    has(gone, **{SUSPENDED: {'at': 'now', 'reason': 'test'}})()
    check(finger(gone.username, its)[2].get('component') == 'ak-stage-access-denied', 'refused: suspended before')
    lacks(gone, SUSPENDED)

    def suspended_between():
        try:
            return go(gone, its, has(gone, **{SUSPENDED: {'at': 'now', 'reason': 'test'}}))
        finally:
            lacks(gone, SUSPENDED)
    without('app-keys-suspended', 'suspended in between', suspended_between, *(['app-keys-session'] if REAL_KEYS else []))

    stranger = person('stranger@staff.example')
    theirs = AppKey(stranger)
    check(go(stranger, theirs) is None, 'refused: not in the staff group')
    unlisted = person('unlisted@staff.example', staff)
    check(go(unlisted, AppKey(unlisted)) is None, 'refused: the rule on today\'s login step')
    blocked = person('blocked@staff.example', staff)
    check(go(blocked, AppKey(blocked)) is None, 'refused: a rule between the key and the login')
    late = person('late@staff.example', staff)
    check(go(late, AppKey(late)) is None, 'refused: the rule after the login')

    reader = person('reader@outside.example', staff)
    reading = AppKey(reader)
    has(reader, unformat_outside={'on': True})()
    _, _, answer, asked = finger(reader.username, reading)
    check(answer.get('component') == 'ak-stage-access-denied' and not asked, 'an outside reader: refused, and no fingerprint asked for')
    lacks(reader, 'unformat_outside')
    attack('made an outside reader in between', lambda: (lacks(reader, 'unformat_outside'), go(reader, reading, has(reader, unformat_outside={'on': True})))[1],
           ('and not (person.attributes or {}).get("unformat_outside")', ''))
    special = person('full-rights', staff)
    check(go(special, AppKey(special)) is None, 'refused: the full-rights account')

    # the browser block
    check(go(ben, bens, pc=Browser(OUTSIDE)) == ben.username, 'the block is off: another browser is let in, as today')
    for _ in range(20):
        if called(erp, 'browser-block-commands', action='everybody', reason='test'):
            break
    check(go(ben, bens) == ben.username and go(ben, bens, pc=Browser(DESKTOP)) == ben.username, 'the block is on: our gates still work, and the phone is not taken for a browser')
    without('browser-block-login', 'the block is on, and the browser is no client of ours', lambda: go(ben, bens, pc=Browser(OUTSIDE)))
    for _ in range(20):
        if called(erp, 'browser-block-commands', action='nobody', reason='test'):
            break
    only = person('only@staff.example', staff)
    onlys = AppKey(only)
    only.groups.add(Group.objects.get(name='Thin client only'))
    check(go(only, onlys) == only.username, '"thin client only" at a thin client')
    without('thinclient-only-outside', '"thin client only" at a Windows client', lambda: go(only, onlys, pc=Browser(DESKTOP)))

    # somebody is still signed in in that browser
    shared = Browser()
    check(go(ann, key, pc=shared) == ann.username and go(ben, bens, pc=shared) == ben.username, 'a second person at the same PC: they are signed in')
    check(not AuthenticatedSession.objects.filter(user=ann, session__session_key=SessionMiddleware.decode_session_key(shared.cookies[settings.SESSION_COOKIE_NAME].value)).exists(),
          'and the first one\'s sign-in there is over')
    shared = Browser()
    go(ann, key, pc=shared)
    go(only, onlys, pc=shared, between=lambda _: User.objects.filter(pk=only.pk).update(is_active=False))
    User.objects.filter(pk=only.pk).update(is_active=True)
    check(shared.who() == ann.username, 'a refused one ends nobody\'s sign-in')

    # ---------- unlocking a thin client: a program of ours over HTTP, no browser ----------
    desk = Browser()
    check(go(ann, key, pc=desk) == ann.username, 'a desk is signed in')
    behind = AuthenticatedSession.objects.get(session__session_key=SessionMiddleware.decode_session_key(desk.cookies[settings.SESSION_COOKIE_NAME].value))

    def unlock(purpose='unlock', flow='computer-unlock'):
        n, r, _, _ = finger(ann.username, key)
        jar = http.cookiejar.CookieJar()
        way = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

        def ask(path, data=None):
            body = None if data is None else json.dumps(data).encode()
            return json.loads(way.open(urllib.request.Request('http://localhost:9000' + path, body, {'Accept': 'application/json', **({'Content-Type': 'application/json'} if body else {})}), timeout=20).read())
        f = next(row['initial_value'] for row in ask(f'/api/v3/flows/executor/{flow}/')['fields'] if row['field_key'] == 'browser')
        said = ask(f'/api/v3/flows/executor/{flow}/', {'component': 'ak-stage-prompt', 'browser': f, 'note': note(r, f, purpose), 'number': n})
        try:
            return said, ask('/api/v3/core/users/me/')['user'], ask, jar
        except urllib.error.HTTPError as error:
            return said, error.code, ask, jar
    said, who, ask, jar = unlock()
    check(isinstance(who, dict) and who['username'] == ann.username and who['pk'] == ann.pk, f'a program without a browser learns who it was: no Referer, no CSRF token, cookies {sorted(c.name for c in jar)} {said.get("component")}')
    mine = [row for row in AuthenticatedSession.objects.filter(user=ann).select_related('session') if row.pk != behind.pk and (row.session.expires - timezone.now()).total_seconds() < 61]
    check(len(mine) == 1, 'that login lasts a minute at most')
    check(AuthenticatedSession.objects.filter(pk=behind.pk).exists() and desk.who() == ann.username, 'the session behind the lock goes on')
    if not Flow.objects.filter(slug='default-invalidation-flow').exists():          # authentik's own, which this throwaway one has not made yet
        ends = Flow.objects.create(slug='default-invalidation-flow', name='x', title='x', designation='invalidation')
        FlowStageBinding.objects.create(target=ends, stage=UserLogoutStage.objects.create(name='guards-logout'), order=0)
    ask(f'/api/v3/flows/executor/default-invalidation-flow/')
    check(not AuthenticatedSession.objects.filter(pk=mine[0].pk).exists() and desk.who() == ann.username, 'ended at once by default-invalidation-flow, and the desk still goes on')
    _, who, _, _ = unlock('sign_in')
    check(who in (401, 403), 'a note for a sign-in unlocks nothing')
    _, who, _, _ = unlock('unlock', 'computer-signin')
    check(who in (401, 403), 'and a note for an unlock signs nobody in')
    check(go(ann, key) == ann.username and desk.who() == ann.username, 'a login alone ends no other one; the rules of the phones\' keys do that when it opens an application')

    # ---------- the strike ----------
    def struck(r):
        check(command(erp, 'strike', r), 'the business system strikes a proof out, and hears that it is done')
    check(go(ann, key, struck) is None, 'refused: struck out after the finger')
    n, r, _, _ = finger(ann.username, key)
    pc = Browser()
    f = next(row['initial_value'] for row in pc.step('computer-signin')['fields'] if row['field_key'] == 'browser')
    given = note(r, f)
    struck(r)
    pc.step('computer-signin', {'component': 'ak-stage-prompt', 'browser': f, 'note': given, 'number': n})
    check(pc.who() is None, 'refused: a note given before the strike, in the very browser it is for')
    n, early = os.urandom(8).hex(), None
    early = hashlib.sha256(bytes.fromhex(n)).hexdigest()
    struck(early)
    check(finger(ann.username, key, n)[2].get('component') == 'ak-stage-access-denied', 'refused: struck out before the finger was given')

    # ---------- a strike after the login: that login ends, and no other ----------
    by_code, by_qr = Browser(), None
    n, r, _, _ = finger(ann.username, key)
    typed(by_code, n, r)
    tab = Tab().open().on(None, qr)
    by_qr = tab.who()
    check(by_code.who() == ann.username and by_qr == ann.username, 'in by code, and by QR in another browser')
    check(command(erp, 'strike', r) and by_code.who() is None and tab.who() == ann.username, 'the strike ends the login this code made, and leaves the other')
    check(command(erp, 'strike', r), 'asked again: done')
    n, r, _, _ = finger(ann.username, key)
    late = Browser()
    typed(late, n, r)
    kept = ExpressionPolicy.objects.get(name='phone-signin-command')
    ExpressionPolicy.objects.filter(pk=kept.pk).update(expression=kept.expression.replace('.get("unformat_code") == r', '.get("unformat_code") == "not there yet"'))
    check(not command(erp, 'strike', r) and late.who() == ann.username, 'used, and its login not found yet: no yes, so it is asked again')
    ExpressionPolicy.objects.filter(pk=kept.pk).update(expression=kept.expression)
    check(command(erp, 'strike', r) and late.who() is None, 'and then it ends')

    def not_struck(*args, **more):
        return go(ann, key, lambda r: check(not command(*args, r=r, **more), 'this call is not heard')) == ann.username
    check(not_struck(erp, 'strike', proof=base64.b64encode(os.urandom(64)).decode()), 'a strike nobody signed changes nothing')
    check(not_struck(erp, 'strike', issued=int(time.time()) - 600), 'an old one neither')
    check(not_struck(ben, 'strike'), 'nor one from a person')
    check(not_struck(erp, 'strike', token=None), 'nor one without the token')
    check(not_struck(erp, 'strike', site='test.example.com'), 'nor one of a test copy')

    # ---------- the plan of today's page in the same browser ----------
    tab = Tab().open()
    was = tab.last.get('component')
    pc_said = json.loads(tab.web.get('/api/v3/flows/executor/computer-signin/').content)
    tab.flow = NEW
    print('the page open:', was, '| ours asked in the same browser:', pc_said.get('component'), flush=True)
    answer = tab.step({'component': was, 'webauthn': qr.answer('x')}) if was == 'ak-stage-authenticator-validate' else {}
    print('the open page goes on after it:', {k: answer.get(k) for k in ('component', 'response_errors')}, '| signed in:', tab.who(), flush=True)
    check(Tab().open().on(None, qr).who() == ann.username, 'opened anew it works')

    # ---------- the login claim is part of it ----------
    claim = PropertyMapping.objects.get(name='unformat-login-claim').scopemapping
    type(claim).objects.filter(pk=claim.pk).update(expression=claim.expression.replace("computer-signin", "x"))
    check(go(ann, key) is None and not command(erp, 'standing'), 'the login claim does not name our flow: closed')
    type(claim).objects.filter(pk=claim.pk).update(expression=claim.expression)
    check(go(ann, key) == ann.username, 'and open with it')

    # ---------- a guard after ours that breaks: what was typed is in no event ----------
    broken = rule('breaks-later', 'raise ValueError("made up")', FlowStageBinding.objects.get(target=old, stage__name='page-block'), False, False)
    module['apply'](page, places / 'page.json')
    phone['apply'](profile, places / 'phone.json')

    def written():
        Event.objects.filter(action='policy_exception').delete()
        n, r, _, _ = finger(ben.username, bens)
        typed(Browser(), n, r)
        found = json.dumps([e.context for e in Event.objects.filter(action='policy_exception')], default=str)
        Event.objects.filter(action='policy_exception').delete()
        return n, 'made up' in found, n in found or 'unformat-computer-signin' in found
    _, broke, holds = written()
    check(broke and not holds, 'a rule after ours breaks, authentik writes it down, and the number and the note are not in it')
    ours = ExpressionPolicy.objects.get(name='phone-signin-admit')
    check('plan.context.pop("prompt_data", None)' in ours.expression, 'the line stands in the rule')
    ExpressionPolicy.objects.filter(pk=ours.pk).update(expression=ours.expression.replace('plan.context.pop("prompt_data", None)', 'plan.context.get("prompt_data")'))
    n, broke, holds = written()
    check(broke and holds, 'and without that line the number would be')
    numbers.remove(n)            # that one stands in the log on purpose
    ExpressionPolicy.objects.filter(pk=ours.pk).update(expression=ours.expression)
    broken.delete()
    module['apply'](page, places / 'page.json')
    phone['apply'](profile, places / 'phone.json')
    room = ExpressionPolicy.objects.get(name='phone-signin-room')
    ExpressionPolicy.objects.filter(pk=room.pk).update(expression=room.expression.replace('def room():\n', 'def room():\n    raise ValueError("made up")\n'))
    check(go(ann, key) is None and not Event.objects.filter(action='policy_exception').exists(), 'our last rule breaks: refused, and nothing is written')
    ExpressionPolicy.objects.filter(pk=room.pk).update(expression=room.expression)
    check(go(ann, key) == ann.username, 'and whole again it works')

    # ---------- a change of today's sign-in closes the way, and apply opens it again ----------
    extra = rule('new-rule', 'return False', FlowStageBinding.objects.get(target=old, stage__name='page-block'), False, False)
    check(go(ann, key) is None and not command(erp, 'standing') and phone['check'](profile) != [], 'a new rule on today\'s sign-in: closed, and the check says so')
    module['apply'](page, places / 'page.json')
    phone['apply'](profile, places / 'phone.json')
    check(go(ann, key) == ann.username and phone['check'](profile) == [] and command(erp, 'standing'), 'after apply it is open again')
    ExpressionPolicy.objects.filter(pk=extra.pk).update(expression='return user.username.startswith("ben")')
    check(go(ann, key) is None, 'the text of a rule is part of it too')
    extra.delete()
    module['apply'](page, places / 'page.json')
    phone['apply'](profile, places / 'phone.json')

    # ---------- the rules of the phones' keys rolled back and applied again: theirs never waits for ours, and ours stays closed ----------
    row = FlowStageBinding.objects.filter(target__slug='computer-signin', policies__name='phone-signin-admit').select_related('stage').first()
    guard = PolicyBinding.objects.get(target=row.pbm_uuid, policy__name='phone-signin-admit')
    check((guard.enabled, guard.negate, guard.failure_result, row.policy_engine_mode, row.re_evaluate_policies) == (True, True, True, 'all', True)
          and DenyStage.objects.filter(pk=row.stage_id).exists(), 'our own guard has the shape app-keys/ looks for')
    ExpressionPolicy.objects.filter(name__startswith='app-keys-').delete()
    for stage in DenyStage.objects.filter(name__startswith='app-keys-deny-'):
        stage.delete()
    check(go(ann, key) is None and not command(erp, 'standing'), 'their rollback: closed')
    key_rules(old)
    check(go(ann, key) is None and not command(erp, 'standing') and phone['check'](profile) != [], 'their rules again, word for word, and ours not applied since: still closed')
    module['apply'](page, places / 'page.json')
    check(go(ann, key) is None, 'nor does another tool open it')
    phone['apply'](profile, places / 'phone.json')
    check(go(ann, key) == ann.username and phone['check'](profile) == [], 'only our own apply does')

    # ---------- the way back ----------
    said = json.dumps([e.context for e in Event.objects.all()], default=str)
    check(not any(n in said for n in numbers), f'none of the {len(numbers)} numbers is in an event of authentik')
    phone['rollback'](places / 'phone.json')
    check(not [row for row in Flow.objects.filter(slug__startswith='computer-')] and not ExpressionPolicy.objects.filter(name__startswith='phone-signin').exists()
          and not Application.objects.filter(slug='phone-signin-commands').exists() and not Stage.objects.filter(name__startswith='phone-signin').exists(), 'the way back leaves nothing')
    check(Tab().open().on(None, qr).who() == ann.username, 'and today\'s sign-in works')


def called(caller, slug, token='t', **query):
    """An application's check, as the business system asks it: with its token, never with a cookie."""
    http = RequestFactory().get(f'/api/v3/core/applications/{slug}/check_access/', query, **({'HTTP_AUTHORIZATION': 'Bearer ' + token} if token else {}))
    SessionMiddleware(lambda _: None).process_request(http)
    http.user = caller
    engine = PolicyEngine(Application.objects.get(slug=slug), caller, http)
    engine.use_cache = False
    return engine.build().result.passing


def command(caller, kind, r='', issued=None, proof=None, token='t', site=SITE):
    issued = str(issued or int(time.time()))
    return called(caller, 'phone-signin-commands', token, kind=kind, number_hash=r, issued=issued, proof=proof or signed('unformat-phone-signin-1', site, kind, r, issued))


print('the rules of the phones\' keys:', 'the real ones of app-keys/' if REAL_KEYS else 'stand-ins', flush=True)
try:
    guards()
finally:
    _Path('/tmp/numbers').write_text('\n'.join(numbers) + '\n')
    errors = [json.dumps(e.context, default=str)[-700:] for e in Event.objects.filter(action='policy_exception')]
    check(errors == [], f'no rule broke {errors[:3]}')
print('NATIVE_OK' if not failed else 'NATIVE_FAILED', len(passed), len(failed))
