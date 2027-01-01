"""A computer signed in with a two-character code from the phone app (P422; owner, 1 January 2027). Runs inside authentik (`ak shell`).

    plan(profile)                  # {"problems": [...], "changes": [...], "after": [...]}; changes nothing
    apply(profile, receipt_path)   # makes the two flows and the business system's commands; today's sign-in is not touched
    check(profile)                 # [] when all is in place, the guards are today's, and the rules of the phones' keys stand there
    rollback(receipt_path)         # all of it is gone

authentik stays the judge: it asks its own passkey question, checks the signature, and signs the computer's own browser in.

* On the phone (`phone_flow`): the person proves themselves with the app's passkey. Nobody is signed in by it. authentik keeps for some seconds that
  this person did, under R, the SHA-256 of a number N that the app made and sends by Bluetooth only.
* On the computer (`computer_flow`): the browser gets a number F of its own. It brings a note signed by the business system (this R was typed on
  this computer, for this F) and N itself. Only when all of it fits is this browser signed in, with the passkey the person used on the phone.
* `phone-signin-commands`, an application: the business system strikes a proof out, and asks whether the guards still stand.

The business system alone can sign in nobody: it has neither the proof under R nor N, only R.

**The guards are today's.** Every step and rule of today's sign-in stands in the computer's flow, with the same stages and policies, read by
`signin-page/signin_page.py`; the phone's flow has all but those that judge the browser (`computer_only`). What they were at `apply` is kept as one
fingerprint, and each use compares it with what stands there now. So a change of today's sign-in, or a rule of the phones' keys that is gone
(`key_rules`), closes this way at once, until `apply` ran again. Nothing else closes. Written with AI assistance (Claude).
"""
import json
import os
import re
import textwrap
from pathlib import Path

HEAD = '# Made by integrations/authentik/phone-signin/phone_signin.py; do not edit here.\n'
TEXT = 'Not signed in. Start again on your phone.'
APP = 'phone-signin-commands'
MINUTE = 'seconds=60'
SLUG = re.compile(r'[a-z0-9][a-z0-9_-]{0,60}')
KEY_RULES = ['app-keys-handle', 'app-keys-signin', 'app-keys-suspended', 'app-keys-session']     # app-keys/ (P173), by name
DEFAULTS = {'name': 'phone-signin', 'phone_flow': 'computer-proof', 'computer_flow': 'computer-signin', 'unlock_flow': 'computer-unlock', 'kept_seconds': 90, 'fresh_seconds': 60,
            'computer_only': ['browser-block-login', 'thinclient-only-outside'], 'never': ['full-rights', 'akadmin'], 'key_rules': KEY_RULES,
            'signin_page_tool': '/signin-page/signin_page.py', 'answer_rules': ['app-keys-handle'], 'login_rules': {}, 'refusal': 'cloud-recovery-deny'}
NEEDED = {'expect_base_url', 'signin_flow', 'site', 'public_key', 'caller_group'}

# What stands in front of every rule here. An error must say no, and nothing more: authentik writes an error of a rule into its event log with all
# that was typed, N too.
CORE = '''
import hashlib
import json
import re
import time

from django.core.cache import cache
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice


def slot(r):
    return "unformat-phone-signin-" + r


def fingerprint():
    """The guards as they stand now: (one number for all of it, the rules of the phones' keys that are missing)."""
    from authentik.flows.models import Flow, FlowStageBinding
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
    texts = {q.pk: (q.name, hashlib.sha256(q.expression.encode()).hexdigest()) for q in ExpressionPolicy.objects.all()}

    def rules(target):
        return [[str(b.policy_id), *(["", ""] if b.policy_id not in texts else [texts[b.policy_id][0], "" if texts[b.policy_id][0].startswith(OWN) else texts[b.policy_id][1]]),
                 str(b.group_id), str(b.user_id), b.negate, b.enabled, b.failure_result, b.timeout, b.expiring, str(b.expires)]
                for b in PolicyBinding.objects.filter(target=target).order_by("order", "pk")]
    found, there = [], set()
    for number, which in enumerate(FLOWS):
        flow = Flow.objects.get(pk=which) if not number else Flow.objects.get(slug=which)
        steps = list(FlowStageBinding.objects.filter(target=flow).order_by("order"))
        found.append([flow.slug, flow.authentication, flow.policy_engine_mode, rules(flow)])
        for step in steps:
            own = rules(step)
            found.append([str(step.stage_id), step.evaluate_on_plan, step.re_evaluate_policies, step.policy_engine_mode, step.invalid_response_action, own])
            if not number:
                there |= {rule[1] for rule in own if rule[6]}
        for stage in AuthenticatorValidateStage.objects.filter(pk__in=[step.stage_id for step in steps]).order_by("pk"):
            found.append([list(stage.device_classes), stage.webauthn_user_verification, stage.not_configured_action, stage.last_auth_threshold,
                          sorted(str(pk) for pk in stage.webauthn_allowed_device_types.values_list("pk", flat=True))])
    return hashlib.sha256(json.dumps(found).encode()).hexdigest(), sorted(set(KEY_RULES) - there)


def standing():
    """Whether this way may be used: the guards are those of the last `apply`, and the rules of the phones' keys are among them."""
    from authentik.core.models import Application
    kept = (Application.objects.filter(slug=APP).values_list("meta_description", flat=True).first() or "").strip()
    now, missing = fingerprint()
    return not missing and bool(kept) and kept == now and claimed()


def claimed():
    """The business system hears of a sign-in through this way as it does of today's (login-claim/)."""
    from authentik.core.models import PropertyMapping
    text = PropertyMapping.objects.filter(name="unformat-login-claim").values_list("expression", flat=True).first()
    return any(quote + FLOWS[2] + quote in (text or "") for quote in ("'", '"'))


def staff(person):
    """A person of ours who may use this way: no outside reader, no account for special work, nobody switched off."""
    return bool(person is not None and person.pk and person.is_active and person.type == "internal" and person.username not in NEVER
                and not (person.attributes or {}).get("unformat_outside"))
'''

ASKED = CORE + '''
plan = request.context["flow_plan"]


def asked():
    """After the name, before the finger: so nobody gives a fingerprint for nothing, and no step of today's leads an outside reader elsewhere."""
    return staff(plan.context.get("pending_user")) and standing()
'''

KEEP = CORE + '''
plan = request.context["flow_plan"]
given = plan.context.get("prompt_data") or {}


def keep():
    r, person = str(given.get("number_hash")), plan.context.get("pending_user")
    args = dict(plan.context.get("auth_method_args") or {})
    devices = args.pop("mfa_devices", None) or []
    if not re.fullmatch("[0-9a-f]{64}", r) or not staff(person) or not standing():
        return False
    if len(devices) != 1 or not isinstance(devices[0], WebAuthnDevice) or devices[0].user_id != person.pk:
        return False
    if str(devices[0].aaguid) != APP_KEY or args.get("unformat_device") != "qr" or devices[0].sign_count % 2:      # our app's key, for a computer
        return False
    if cache.get(slot("used-" + r)):                                                  # struck out, or used before
        return False
    proof = {"person": person.pk, "device": devices[0].pk, "count": devices[0].sign_count, "method": plan.context.get("auth_method"), "args": args,
             "until": time.time() + KEPT}
    return cache.add(slot(r), proof, KEPT)
'''

ADMIT = CORE + '''
plan = request.context["flow_plan"]
given = plan.context.pop("prompt_data", None) or {}          # gone from the plan, on a yes and on a no: authentik writes the plan into the event of any rule that breaks later


def note_of(text):
    """What the business system signed."""
    import base64
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    body, _, mark = str(text).rpartition(".")
    raw = base64.b64decode(body, validate=True)
    Ed25519PublicKey.from_public_bytes(base64.b64decode(KEY)).verify(base64.b64decode(mark, validate=True), raw)
    said = json.loads(raw)
    return said if said["kind"] == "unformat-computer-signin-1" and said["site"] == SITE else None


def theirs(person, said):
    """The one who started it at the business system gave the fingerprint: its own rule for whose account this is (signin_service.account)."""
    from authentik.core.models import User
    name, uid = said["person"], said["uid"]
    if not isinstance(name, str) or not name:
        return False
    if person.username.strip().lower() == name:
        return True
    return (bool(uid) and person.uid == uid and (person.email or "").strip().lower() == name
            and not User.objects.filter(username__iexact=name).exists())


def admit():
    said, mine = note_of(given.get("note")), request.http_request.session.get("unformat_computer_signin")
    if said is None:
        return False
    if said["purpose"] != PURPOSE:                                                   # an unlock opens no session, and the other way round
        return False
    if not mine or said["browser"] != mine:                                          # F: this browser and no other
        return False
    if not 0 <= time.time() - said["at"] + 5 <= FRESH:                               # the note is new
        return False
    n = str(given.get("number"))
    if not re.fullmatch("[0-9a-f]{16}", n) or hashlib.sha256(bytes.fromhex(n)).hexdigest() != said["number_hash"]:    # N: heard near the phone
        return False
    proof = cache.get(slot(said["number_hash"]))
    if proof is None or proof["until"] < time.time():                                # the passkey, seconds ago
        return False
    if not standing():                                                               # the guards are still today's
        return False
    device = WebAuthnDevice.objects.filter(pk=proof["device"], user_id=proof["person"], confirmed=True).select_related("user").first()
    if device is None or not staff(device.user):                                     # both still there
        return False
    if not theirs(device.user, said):
        return False
    if not cache.add(slot("used-" + said["number_hash"]), proof["person"], 10 * KEPT):          # once, and not struck out
        return False
    device.sign_count = proof["count"]                                               # of that signature, not of a later one
    plan.context["pending_user"] = device.user
    plan.context["auth_method"] = proof["method"]
    plan.context["auth_method_args"] = {**proof["args"], "mfa_devices": [device], "unformat_code": said["number_hash"]}      # so a strike finds this very login
    return True
'''

COMMAND = CORE + '''
def strike(r):
    """True: no browser gets in with this proof any more, and the login it made, if any, has ended. False: it was used, and no login of it is
    there (yet): ask again."""
    from authentik.core.models import AuthenticatedSession
    from authentik.events.signals import get_login_event
    from authentik.providers.oauth2.models import DeviceToken, RefreshToken
    mine = slot("used-" + r)
    first = cache.add(mine, "struck", 10 * KEPT)          # before the proof goes: whoever reads it now still has to take this place
    cache.delete(slot(r))
    person = None if first else cache.get(mine)
    if first or person == "struck":
        return True
    for row in AuthenticatedSession.objects.filter(user_id=person).select_related("session"):
        context = getattr(get_login_event(row), "context", None) or {}
        if (context.get("auth_method_args") or {}).get("unformat_code") == r:
            RefreshToken.objects.filter(session=row).delete()          # authentik would keep these two
            DeviceToken.objects.filter(session=row).delete()
            row.delete()          # authentik's own logout: the apps hear of it
            cache.set(mine, "struck", 10 * KEPT)
            return True
    return False


def command():
    """The business system's call, in the form of integrations/authentik/full-rights. Anything else that evaluates this application is refused."""
    import base64
    from authentik.core.models import Application
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    http, obj = request.http_request, request.obj
    if (http is None or request.context.get("flow_plan") is not None or not isinstance(obj, Application) or obj.slug != APP
            or not str(getattr(http, "path", "")).endswith("/core/applications/" + APP + "/check_access/")):
        return False
    scheme, _, token = str(http.META.get("HTTP_AUTHORIZATION", "")).partition(" ")   # never somebody's cookie
    caller = getattr(http, "user", None)
    if not (scheme.lower() == "bearer" and token.strip() and caller is not None and caller.is_authenticated and caller.is_active
            and caller.type == "service_account" and not caller.is_superuser and caller.all_groups().filter(name=GROUP).exists()):
        return False
    kind, r, issued, proof = (str(http.GET.get(key, "")) for key in ("kind", "number_hash", "issued", "proof"))
    text = json.dumps(["unformat-phone-signin-1", SITE, kind, r, issued], separators=(",", ":")).encode()
    Ed25519PublicKey.from_public_bytes(base64.b64decode(KEY)).verify(base64.b64decode(proof, validate=True), text)
    if abs(time.time() - int(issued)) > 120:
        return False
    if kind == "strike" and re.fullmatch("[0-9a-f]{64}", r):
        return strike(r)
    return kind == "standing" and standing()
'''

QUIET = '''
try:
    return %s()
except Exception:
    return False
'''

# F: made once for this browser's session, shown to its own page.
BROWSER = '''
import secrets
session = request.http_request.session
if not session.get("unformat_computer_signin"):
    session["unformat_computer_signin"] = secrets.token_hex(16)
return session["unformat_computer_signin"]
'''


def checked(profile):
    """The profile with its defaults, or ValueError naming every problem."""
    p, problems = {**DEFAULTS, 'app_key': '3afe8bda-553a-4a9d-bf07-f7a98be90bd6', **profile}, []
    extra, missing = set(p) - set(DEFAULTS) - NEEDED - {'app_key'}, NEEDED - set(p)
    if extra or missing:
        raise ValueError(f'not known: {sorted(extra)}; missing: {sorted(missing)}')
    if not str(p['expect_base_url']).startswith('https://'):
        problems.append('expect_base_url: the https address of the sign-in service this profile is for')
    for key in ('signin_flow', 'name', 'phone_flow', 'computer_flow', 'unlock_flow'):
        if not isinstance(p[key], str) or not SLUG.fullmatch(p[key]):
            problems.append(f'{key}: small letters, digits, - and _')
    if len({p['signin_flow'], p['phone_flow'], p['computer_flow'], p['unlock_flow']}) != 4:
        problems.append('the four flows need four names')
    if not re.fullmatch(r'[A-Za-z0-9+/]{43}=', str(p['public_key'])):
        problems.append('public_key: what `phone_signin.public_key` of the business system says')
    for key in ('site', 'caller_group', 'app_key'):
        if not isinstance(p[key], str) or not p[key]:
            problems.append(f'{key}: a name')
    for key in ('computer_only', 'never', 'key_rules'):
        if not isinstance(p[key], list) or not all(isinstance(v, str) and v for v in p[key]):
            problems.append(f'{key}: a list of names')
    if not isinstance(p['key_rules'], list) or not set(KEY_RULES) <= set(p['key_rules']):
        problems.append('key_rules: these may be added to, none of them left out: ' + ', '.join(KEY_RULES))
    for key, least, most in (('kept_seconds', 60, 120), ('fresh_seconds', 20, 90)):
        if type(p[key]) is not int or not least <= p[key] <= most:
            problems.append(f'{key}: {least} to {most}')
    if problems:
        raise ValueError('; '.join(problems))
    return p


def _page(p):
    """signin_page.py beside us: it reads today's sign-in and compares flows."""
    space = {'__name__': 'signin_page'}
    exec(compile(Path(p['signin_page_tool']).read_text(encoding='utf-8'), 'signin_page.py', 'exec'), space)
    theirs = {key: p[key] for key in ('expect_base_url', 'signin_flow', 'refusal', 'answer_rules', 'login_rules')}
    return space, space['checked']({**theirs, 'brand_domain': 'not-used', 'name': p['name']})


def texts(p, old):
    """{name of the rule: its text}. `old`: today's flow."""
    space, _ = _page(p)
    constants = {'KEPT': p['kept_seconds'], 'FRESH': p['fresh_seconds'], 'KEY': p['public_key'], 'SITE': p['site'], 'GROUP': p['caller_group'], 'APP': APP,
                 'NEVER': p['never'], 'APP_KEY': p['app_key'], 'KEY_RULES': p['key_rules'], 'OWN': p['name'] + '-',
                 'FLOWS': [str(old.pk), p['phone_flow'], p['computer_flow'], p['unlock_flow']]}
    # Today's flow by its number: signin_page.py takes every rule that names it for one that must name its own new flow as well.
    head = HEAD + ''.join(f'{key} = {json.dumps(value)}\n' for key, value in constants.items())
    room = space['ROOM'].replace('target__slug="OLD-FLOW"', f'target__pk="{old.pk}"')
    return {**{f"{p['name']}-{fn}": head + text + QUIET % fn for fn, text in (('asked', ASKED), ('keep', KEEP), ('command', COMMAND))},
            **{f"{p['name']}-{name}": head + f'PURPOSE = "{purpose}"\n' + ADMIT + QUIET % 'admit' for name, purpose in (('admit', 'sign_in'), ('admit-unlock', 'unlock'))},
            f"{p['name']}-room": HEAD + 'def room():\n' + textwrap.indent(room, '    ') + (QUIET % 'room').replace('return False', 'return True')}        # its yes refuses


def _fields(p):
    from authentik.stages.prompt.models import FieldTypes
    return {f"{p['name']}-number": [('number_hash', FieldTypes.TEXT, '')],
            f"{p['name']}-note": [('browser', FieldTypes.HIDDEN, BROWSER), ('note', FieldTypes.TEXT_AREA, ''), ('number', FieldTypes.TEXT, '')]}


def _names(steps):
    from authentik.policies.models import Policy
    return {q.pk: q.name for q in Policy.objects.filter(pk__in=[r['policy'] for s in steps for r in s['rules'] if r['policy']])}


def _wanted(p, space, behind, rules, stages, old):
    """{slug: steps}. Ours refuse with our own words; today's keep their stages."""
    from authentik.flows.models import FlowStageBinding
    from authentik.stages.identification.models import IdentificationStage
    plain = {'evaluate_on_plan': False, 're_evaluate_policies': True, 'policy_engine_mode': 'all', 'invalid_response_action': 'retry', 'rules': []}

    def no(name):           # refuses unless the rule says yes; an error refuses
        return {**plain, 'stage': stages['refused'].pk, 'rules': [{**space['_own_rule'](rules[f"{p['name']}-{name}"])[0], 'negate': True}]}
    ask = next(row for row in FlowStageBinding.objects.filter(target=old).order_by('order') if IdentificationStage.objects.filter(pk=row.stage_id).exists())
    before = [{**s, 'stage': s['stage'] or stages['refused'].pk} for s in behind['before']]
    called = _names(before)
    phone = [s for s in before if not any(called.get(r['policy']) in p['computer_only'] for r in s['rules'])]
    key = {**plain, 'stage': behind['use'].pk, 'rules': behind['key']}
    room = {**plain, 'stage': stages['refused'].pk, 'rules': space['_own_rule'](rules[f"{p['name']}-room"])}
    # An unlock only says who it was: a login of one minute that opens nothing. So the rule that ends the person's other computer sign-ins
    # is not asked there; it would end the very session behind the lock.
    from authentik.stages.user_login.models import UserLoginStage
    login, names = {row.pk for row in UserLoginStage.objects.all()}, _names(behind['login'])
    unlock = [{**s, 'stage': stages['unlock'].pk} if s['stage'] in login else s for s in behind['login'] if not any(names.get(r['policy']) == 'app-keys-session' for r in s['rules'])]
    return {p['phone_flow']: [{**plain, 'stage': stages['number'].pk}, {**plain, 'stage': ask.stage_id}, no('asked'), key, *phone, no('keep')],
            p['computer_flow']: [{**plain, 'stage': stages['note'].pk}, no('admit'), *before, room, *behind['login']],
            p['unlock_flow']: [{**plain, 'stage': stages['note'].pk}, no('admit-unlock'), *before, room, *unlock]}


def _have(p):
    from authentik.core.models import Application
    from authentik.flows.models import Flow
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.stages.deny.models import DenyStage
    from authentik.stages.prompt.models import Prompt, PromptStage
    from authentik.stages.user_login.models import UserLoginStage
    n = p['name']
    return [*Flow.objects.filter(slug__in=[p['phone_flow'], p['computer_flow'], p['unlock_flow']]), *Application.objects.filter(slug=APP),
            *PromptStage.objects.filter(name__in=[f'{n}-number', f'{n}-note']), *DenyStage.objects.filter(name=f'{n}-refused'), *UserLoginStage.objects.filter(name=f'{n}-unlock'),
            *Prompt.objects.filter(name__startswith=f'{n}-field-'), *ExpressionPolicy.objects.filter(name__in=[f'{n}-{k}' for k in ('asked', 'keep', 'admit', 'admit-unlock', 'command', 'room')])]


def _read(p):
    """(problems, today's guards, today's flow, signin_page.py)"""
    from authentik.core.models import User
    space, theirs = _page(p)
    problems, behind, use, old = space['_read'](theirs)
    if os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') != p['expect_base_url'].rstrip('/'):
        problems.append('this authentik is not the one the profile names (expect_base_url)')
    if not any(not u.is_superuser for u in User.objects.filter(type='service_account', is_active=True, groups__name=p['caller_group'])):
        problems.append(f"{p['caller_group']!r}: it needs an active service account that is no administrator")
    return problems, {**behind, 'use': use}, old, space


def _run(p):
    """The rule's own functions, run here with the same constants."""
    from authentik.flows.models import Flow
    space = {}
    text = texts(p, Flow.objects.get(slug=p['signin_flow']))[f"{p['name']}-command"]
    exec(compile(text[:text.index('\ndef command():')], 'rule', 'exec'), space)
    return space


def _look(p):
    """(problems, changes)"""
    from authentik.core.models import Application
    from authentik.flows.models import Flow
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.stages.deny.models import DenyStage
    from authentik.stages.prompt.models import PromptStage
    from authentik.stages.user_login.models import UserLoginStage
    problems, behind, old, space = _read(p)
    if problems:
        return problems, []
    n, changes, rules = p['name'], [], {}
    for name, text in texts(p, old).items():
        rules[name] = ExpressionPolicy.objects.filter(name=name).first()
        if rules[name] is None or rules[name].expression != text or rules[name].execution_logging:
            changes.append('policy ' + name)
    stages = {'refused': DenyStage.objects.filter(name=f'{n}-refused').first(), 'number': PromptStage.objects.filter(name=f'{n}-number').first(),
              'note': PromptStage.objects.filter(name=f'{n}-note').first(), 'unlock': UserLoginStage.objects.filter(name=f'{n}-unlock').first()}
    if stages['unlock'] is None or stages['unlock'].session_duration != MINUTE or stages['unlock'].terminate_other_sessions:
        changes.append(f'stage {n}-unlock')
    if stages['refused'] is None or stages['refused'].deny_message != TEXT:
        changes.append(f'stage {n}-refused')
    for kind in ('number', 'note'):
        fields = [] if stages[kind] is None else [(f.field_key, f.type, f.initial_value, f.initial_value_expression, f.required) for f in stages[kind].fields.order_by('order')]
        if fields != [(key, str(type_), start, bool(start), True) for key, type_, start in _fields(p)[f'{n}-{kind}']] or stages[kind].validation_policies.exists():
            changes.append(f'stage {n}-{kind}')
    app = Application.objects.filter(slug=APP).first()
    bound = [] if app is None else [(b.policy_id, b.enabled, b.negate, b.failure_result) for b in PolicyBinding.objects.filter(target=app)]
    command = rules[f'{n}-command']
    if app is None or app.provider_id is not None or command is None or bound != [(command.pk, True, False, False)]:
        changes.append('application ' + APP)
    ready = all(rules.values()) and all(stages.values())
    wanted = _wanted(p, space, behind, rules, stages, old) if ready else {}
    for slug in (p['phone_flow'], p['computer_flow'], p['unlock_flow']):
        flow = Flow.objects.filter(slug=slug).first()
        if flow is None or (flow.designation, flow.authentication) != ('authentication', 'none') or any(getattr(flow, f) != getattr(old, f) for f in space['KEPT_OF_FLOW']):
            changes.append('flow ' + slug)
        elif not ready or not space['_same'](space['_steps'](flow), wanted[slug]):
            changes.append(f'flow {slug}: its steps are not those of {old.slug}')
        elif space['_plain'](space['_rules'](flow)) != space['_plain'](space['_rules'](old)):
            changes.append(f'flow {slug}: its rules are not those of {old.slug}')
    if not changes and app.meta_description != _run(p)['fingerprint']()[0]:
        changes.append('the guards are not those of the last apply')
    return problems, changes


def _others(p):
    """What closes this way although it is in place: another tool has to run first."""
    from authentik.core.models import PropertyMapping
    from authentik.flows.models import Flow
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    out = []
    old = Flow.objects.filter(slug=p['signin_flow']).first()
    if old is not None:
        on = set(PolicyBinding.objects.filter(target__in=[row.policybindingmodel_ptr_id for row in old.flowstagebinding_set.all()], enabled=True).values_list('policy', flat=True))
        there = set(ExpressionPolicy.objects.filter(pk__in=on).values_list('name', flat=True))
        missing = [name for name in p['key_rules'] if name not in there]
        if missing:
            out.append('the rules of the phones\' keys are not on ' + old.slug + ' (app-keys/): ' + ', '.join(missing) + '. This way stays closed without them')
    claim = PropertyMapping.objects.filter(name='unformat-login-claim').first()
    if claim is None or not re.search(r'["\']' + re.escape(p['computer_flow']) + r'["\']', claim.expression):
        out.append(f'unformat-login-claim does not name {p["computer_flow"]}: run login-claim/ with it in login_flows')
    return out


def plan(profile):
    p = checked(profile)
    problems, changes = _look(p)
    return {'problems': problems, 'changes': changes, 'after': _others(p)}


def check(profile):
    """[] when this way is open. Run it after every change of a flow, a policy or authentik's version."""
    p = checked(profile)
    return sum(_look(p), []) + _others(p)


def apply(profile, receipt_path):
    """Writes the receipt, then makes what is missing. Nobody is sent there by it, and no note comes before the business system's switch."""
    from django.db import transaction
    from authentik.core.models import Application
    from authentik.flows.models import Flow
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.stages.deny.models import DenyStage
    from authentik.stages.prompt.models import Prompt, PromptStage
    from authentik.stages.user_login.models import UserLoginStage
    p = checked(profile)
    problems, changes = _look(p)
    if problems:
        raise RuntimeError('nothing was changed: ' + '; '.join(problems))
    receipt, n = Path(receipt_path), p['name']
    mine = {key: p[key] for key in ('expect_base_url', 'name', 'phone_flow', 'computer_flow', 'unlock_flow')}
    if receipt.exists():
        if json.loads(receipt.read_text(encoding='utf-8')) != mine:
            raise RuntimeError('nothing was changed: the receipt was written for another profile')
    elif _have(p):
        raise RuntimeError('nothing was changed: already there, and no receipt says that this tool made it: ' + ', '.join(str(row) for row in _have(p)))
    else:
        receipt.touch(mode=0o600)
        receipt.write_text(json.dumps(mine, indent=2) + '\n', encoding='utf-8')
    with transaction.atomic():
        _, behind, old, space = _read(p)
        rules = {name: ExpressionPolicy.objects.update_or_create(name=name, defaults={'expression': text, 'execution_logging': False})[0] for name, text in texts(p, old).items()}
        stages = {'refused': DenyStage.objects.update_or_create(name=f'{n}-refused', defaults={'deny_message': TEXT})[0],
                  'unlock': UserLoginStage.objects.update_or_create(name=f'{n}-unlock', defaults={'session_duration': MINUTE, 'terminate_other_sessions': False})[0]}
        for kind in ('number', 'note'):
            stages[kind], _ = PromptStage.objects.get_or_create(name=f'{n}-{kind}')
            stages[kind].validation_policies.clear()
            stages[kind].fields.set([Prompt.objects.update_or_create(name=f'{n}-field-{key}', defaults={
                'field_key': key, 'label': key, 'type': type_, 'required': True, 'order': order, 'initial_value': start, 'initial_value_expression': bool(start)})[0]
                for order, (key, type_, start) in enumerate(_fields(p)[f'{n}-{kind}'])])
        for slug, steps in _wanted(p, space, behind, rules, stages, old).items():
            flow, _ = Flow.objects.update_or_create(slug=slug, defaults={'name': slug, 'designation': 'authentication', 'authentication': 'none',
                                                                        **{f: getattr(old, f) for f in space['KEPT_OF_FLOW']}})
            space['_put'](flow, space['_rules'](old))
            space['_put_steps'](flow, steps)
        app, _ = Application.objects.update_or_create(slug=APP, defaults={'name': 'Sign-in from the phone: the business system\'s calls', 'provider': None,
                                                                         'meta_launch_url': 'blank://blank', 'policy_engine_mode': 'all'})
        PolicyBinding.objects.filter(target=app).delete()
        PolicyBinding.objects.create(target=app, policy=rules[f'{n}-command'], order=0, enabled=True, negate=False, failure_result=False, timeout=30)
        app.meta_description = _run(p)['fingerprint']()[0]
        app.save()
        left = sum(_look(p), [])
        if left:
            raise RuntimeError('not in place, nothing was changed: ' + '; '.join(left))
    space['_forget_plans']()
    return changes


def rollback(receipt_path):
    """Nothing of this is left; today's sign-in was never touched."""
    from django.db import transaction
    p = {**DEFAULTS, **json.loads(Path(receipt_path).read_text(encoding='utf-8'))}
    with transaction.atomic():
        gone = [str(row) for row in _have(p)]
        for row in _have(p):
            row.delete()
    return gone
