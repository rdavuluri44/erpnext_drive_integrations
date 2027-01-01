"""The sign-in page asks for the passkey at once; a name is typed only by who wants to (P198; owner, 28 December 2026: "A it is").

Run in `ak shell` with a private profile (README.md):

    plan(profile)                  # what would change, and what stands in the way; changes nothing
    apply(profile, receipt_path)   # makes the two new flows and the style; nobody is sent to them yet
    switch_on(profile)             # everybody's sign-in starts in the new flow
    switch_off(profile)            # everybody's sign-in starts in the old one again; at once
    check(profile)                 # [] while everything is in place and the guards of both flows are the same
    guards(profile)                # the guards of both flows side by side
    rollback(receipt_path)         # back to the old one, and all of this is gone

* **The old flow is not touched.** It stays the way with a name: for "Use email instead", and for the phone app.
* **`<name>`** asks for a passkey with nobody known before it: authentik finds the person by the key. Every other step of the old flow is taken
  over behind it, with the same stage, policies and settings. What the old flow asks at its passkey step stands here right after the key, as a
  refusal: a policy there would skip the key, and nobody is known yet. What stands on its login step stays there, and is asked once more just
  before, so that a "no" comes while nobody's login has ended.
* **`<name>-email`** is what "Use email instead" opens: it leads into the old flow and says where the person was going.
* **Outside readers** (`outside_readers`) go on in the flow of their own tool: at once in a browser the ERP knows as theirs, and behind the key when the one proven here is
  theirs. That flow asks everything about them; what stands here for the staff, also the list of the kinds of passkey, is not widened.
* **The page** is authentik's own. The style sheet of the brand hides two lines and says two things in our words (AUTHENTIK-27).

Written with AI assistance (Claude).
"""
import hashlib
import json
import os
import re
from pathlib import Path

HEAD = '# Made by integrations/authentik/signin-page/signin_page.py; do not edit here.\n'
SLUG = re.compile(r'[a-z0-9][a-z0-9_-]{0,60}')
REFUSAL = 'cloud-recovery-deny'
SAID, ASK, OTHER = 'Not signed in.', 'Show QR', 'Use email instead'       # agreed with the owner, 28 December 2026
CSS_BEGIN = '/* signin-page: the passkey at once (P198); made by signin_page.py, do not edit */'
CSS_END = '/* /signin-page */'

COMMON = '''
from urllib.parse import parse_qs, urlsplit

from authentik.flows.views.executor import SESSION_KEY_GET, SESSION_KEY_HISTORY, SESSION_KEY_PLAN

KEPT = "unformat/signin_next"
http = request.http_request


def inside(to):
    """An address of this service, or nothing: nobody is led elsewhere."""
    ok = isinstance(to, str) and 0 < len(to) < 8000 and to[0] == "/" and to[1:2] != "/" and "\\\\" not in to and to.isprintable() and " " not in to
    return to if ok else ""


def going():
    """Where this sign-in comes back to, and what the application asked for there."""
    to = inside((http.session.get(SESSION_KEY_GET) or {}).get("next"))
    return to, parse_qs(urlsplit(to).query)
'''

# The new page is only for what shows that it is a browser with authentik's own page open in it: a browser writes Sec-Fetch-Site itself, on every
# request of a page (all of them since 2023). Everything else gets the old flow, as before: the phone app, which walks the sign-in itself, an old
# browser, anything unknown, and an error here. So does a browser the ERP knows as an outside reader's.
WAY = COMMON + '''
page = str(http.META.get("HTTP_USER_AGENT", "")).startswith("Mozilla/") and http.META.get("HTTP_SEC_FETCH_SITE") == "same-origin"
return not page or going()[1].get("way") == ["email"]
'''

# A browser the ERP knows as an outside reader's goes into their own flow, which asks for the laptop's own passkey. Without `outside_readers`, or on an error here, WAY sends it to the old flow.
READER = COMMON + '''
from authentik.providers.oauth2.views.authorize import SESSION_KEY_LAST_LOGIN_UID

to, asked = going()
if not str(http.META.get("HTTP_USER_AGENT", "")).startswith("Mozilla/") or http.META.get("HTTP_SEC_FETCH_SITE") != "same-origin" or asked.get("way") != ["email"]:
    return False
http.session[KEPT] = to         # for "Use email instead" there
if "login" in " ".join(asked.get("prompt", [])).split() and not http.user.is_authenticated and SESSION_KEY_LAST_LOGIN_UID not in http.session:
    http.session[SESSION_KEY_LAST_LOGIN_UID] = ""          # as in BEGIN: else authentik asks for the passkey a second time
return True
'''

BEGIN = COMMON + '''
from django.contrib.auth.models import AnonymousUser

from authentik.providers.oauth2.views.authorize import SESSION_KEY_LAST_LOGIN_UID

to, asked = going()
again = "login" in " ".join(asked.get("prompt", [])).split()
if http.user.is_authenticated:
    if again or asked.get("anybody") == ["1"]:
        # Somebody's login is still held in this browser. This one question is put as if nobody were here: any person's key answers it. The
        # login itself stays; only a proven key of another person ends it (ROOM). So no link from elsewhere signs anybody out.
        http.user = AnonymousUser()
elif again and SESSION_KEY_LAST_LOGIN_UID not in http.session:
    http.session[SESSION_KEY_LAST_LOGIN_UID] = ""          # else authentik (2026.8.7) asks for the passkey a second time
http.session[KEPT] = to
if http.method == "POST" and not request.context["flow_plan"].context.get("goauthentik.io/stages/authenticator_validate/device_challenges"):
    # A page that stood open until authentik had forgotten it (a day, or a restart). authentik would answer with no question at all, a page
    # where nothing works any more: this answer of the key counts for nothing, and the page gets a new question.
    getattr(http, "_request", http).method = "GET"
return True
'''

# Just before the login, behind every refusal there. First it asks authentik's own engine what the steps from here to the login will say, with the
# very rules that stand on them and the way flows/markers.py asks: when the login step's rule says no, this step refuses, and nobody's login has
# ended. So does the old flow's own login step, asked live. Then, if the proven key is another person's than the one still signed in here, that login ends, with all that hangs on it, and the new
# one starts in a session of its own; so does an administrator's who acts as somebody, whoever's key it is.
ROOM = COMMON + '''
from django.contrib.auth import logout

from authentik.core.middleware import SESSION_KEY_IMPERSONATE_USER
from authentik.flows.markers import ReevaluateMarker
from authentik.flows.models import FlowStageBinding
from authentik.policies.engine import PolicyEngine
from authentik.providers.oauth2.views.authorize import SESSION_KEY_LAST_LOGIN_UID
from authentik.stages.user_login.models import UserLoginStage

plan, person = request.context["flow_plan"], request.context.get("pending_user")
if not (person and person.pk and person.is_active):
    return True             # an account that is switched off would be refused at the login itself, and the held login would have ended for nothing

def says(step):
    engine = PolicyEngine(step, person, http)
    engine.use_cache = False
    engine.request.context["flow_plan"] = plan
    engine.request.context.update(plan.context)
    return engine.build().result.passing        # without its texts: one may be the text of an error

# The login step of the old flow too, as it stands now: a rule put there since the last `apply` holds here at once.
old = list(FlowStageBinding.objects.filter(target__slug="OLD-FLOW", stage__in=UserLoginStage.objects.values("pk")))
if not old or not all([says(step) for step in old]):
    return True
ends = http.user.is_authenticated and (person.pk != http.user.pk or SESSION_KEY_IMPERSONATE_USER in http.session)
for step, marker in zip(plan.bindings[1:], plan.markers[1:]):
    passing = says(step)
    if UserLoginStage.objects.filter(pk=step.stage_id).exists():
        if not passing:
            return True
        break
    if passing or not isinstance(marker, ReevaluateMarker):
        return ends             # a step another tool put in between, and it comes: what it does is not known here, so nobody's login ends
else:
    return True
if ends:
    keep = {key: http.session[key] for key in (SESSION_KEY_GET, SESSION_KEY_HISTORY, SESSION_KEY_LAST_LOGIN_UID) if key in http.session}
    logout(http)
    for key, value in keep.items():
        http.session[key] = value
    http.session[SESSION_KEY_PLAN] = plan
return False
'''
# What a rule on the login step may not read, even when somebody has read it (login_rules): it is something else in the new flow or while an old
# login ends, or it is another rule's text, which may change unseen.
ELSE = re.compile(r'http_request|\.obj\b|\.bindings\b|\.markers\b|flow_pk|["\']auth_method["\']|ak_client_ip|ak_call_policy|ak_create_jwt|PLAN_CONTEXT_|pending_user_identifier')

BACK = COMMON + '''
to = going()[0] or inside(http.session.get(KEPT))
if to:
    request.context["flow_plan"].context["redirect"] = to
return True
'''


def names(p):
    n = p['name']
    return {'page': n, 'email': f'{n}-email', 'key': f'{n}-passkey', 'lead': f'{n}-by-name',
            'way': f'{n}-way', 'reader': f'{n}-reader', 'begin': f'{n}-begin', 'back': f'{n}-back', 'room': f'{n}-room', 'refused': f'{n}-refused'}


def checked(profile):
    """The profile with its defaults, or ValueError naming every problem."""
    p, problems = {'name': 'cloud-signin', 'refusal': REFUSAL, 'answer_rules': ['app-keys-handle'], 'login_rules': {}, 'outside_readers': '', **profile}, []
    known = {'outside_readers', 'expect_base_url', 'brand_domain', 'signin_flow', 'name', 'refusal', 'answer_rules', 'login_rules'}
    if set(p) - known:
        problems.append('not known: ' + ', '.join(sorted(set(p) - known)))
    if not str(p.get('expect_base_url', '')).startswith('https://'):
        problems.append('expect_base_url: the https address of the sign-in service this profile is for')
    for key in ('brand_domain', 'refusal'):
        if not isinstance(p.get(key), str) or not p[key]:
            problems.append(f'{key}: a name')
    for key in ('signin_flow', 'name'):
        if not isinstance(p.get(key), str) or not SLUG.fullmatch(p[key]):
            problems.append(f'{key}: small letters, digits, - and _')
    if p['outside_readers'] != '' and not (isinstance(p['outside_readers'], str) and SLUG.fullmatch(p['outside_readers'])):
        problems.append('outside_readers: the `name` of outside-reader/outside_reader.py\'s profile, or "" when there are none')
    if not isinstance(p['answer_rules'], list) or not all(isinstance(name, str) and name for name in p['answer_rules']):
        problems.append('answer_rules: a list of names')
    if not isinstance(p['login_rules'], dict) or not all(re.fullmatch('[0-9a-f]{64}', str(read)) for read in p['login_rules'].values()):
        problems.append('login_rules: {name of the rule: sha256 of its text}')
    if not problems and p['signin_flow'] in (p['name'], p['name'] + '-email'):
        problems.append('name: not the name of the flow that exists')
    if problems:
        raise ValueError('; '.join(problems))
    return p


def link(p):
    return {'name': OTHER, 'href': f"/if/flow/{names(p)['email']}/"}


def css(p):
    """No ">" in it, nor "<" or "&": authentik writes them as an escape into the page, and the rule is lost."""
    n, to = names(p), link(p)['href']
    others = f', ak-flow-executor[slug="{p["outside_readers"]}-signin"]' if p['outside_readers'] else ''
    here, key = f'ak-flow-executor[slug="{n["page"]}"]', ':host(ak-stage-authenticator-validate-webauthn)'
    return '\n'.join([
        CSS_BEGIN,
        '/* On every page of the sign-in: no "Powered by authentik" and no language choice (the language follows the browser). */',
        'ak-brand-links li:last-child { display: none !important; }',
        ':host(ak-flow-executor) [part="locale-select"] { display: none !important; }',
        '/* The way with a name: offered on the pages that ask for the passkey at once. */',
        f'body:not(:has({here}{others})) ak-brand-links li:has(a[href="{to}"]) {{ display: none !important; }}',
        '/* Our words on the passkey page. The values reach the inside of the page; where they are missing, it stays as authentik made it. */',
        f'{here} {{ --uf-off: none; --uf-small: 0; --uf-said: "{SAID}"; --uf-ask: "{ASK}"; }}',
        f'{key} ak-form-static {{ display: var(--uf-off, flex); }}',
        f'{key} ak-empty-state:not([loading]) span {{ display: var(--uf-off, inline); }}',
        f'{key} ak-empty-state:not([loading])::after {{ content: var(--uf-said, none); display: block; text-align: center; }}',
        f'{key} button.pf-m-primary {{ font-size: var(--uf-small, var(--pf-c-button--FontSize)); }}',
        f'{key} button.pf-m-primary::before {{ content: var(--uf-ask, none); font-size: 1rem; }}',
        CSS_END, ''])


def css_with_block(sheet, block):
    """The style sheet with this block, or without one; what stands outside the markers is kept."""
    kept = re.sub(re.escape(CSS_BEGIN) + r'[\s\S]*?' + re.escape(CSS_END) + r'\n?', '', sheet or '')
    return kept + ('\n' if block and kept and not kept.endswith('\n') else '') + (block or '')


# ---------- the guards ----------

def _rules(target):
    """What stands on a flow or a step, as authentik asks it."""
    from authentik.policies.models import PolicyBinding
    return [{'policy': b.policy_id, 'group': b.group_id, 'user': b.user_id, 'negate': b.negate, 'enabled': b.enabled, 'failure_result': b.failure_result,
             'timeout': b.timeout, 'expiring': b.expiring, 'expires': b.expires, 'order': b.order} for b in PolicyBinding.objects.filter(target=target).order_by('order', 'pk')]


def _step(row):
    return {'stage': row.stage_id, 'evaluate_on_plan': row.evaluate_on_plan, 're_evaluate_policies': row.re_evaluate_policies,
            'policy_engine_mode': row.policy_engine_mode, 'invalid_response_action': row.invalid_response_action, 'rules': _rules(row)}


def _read(p):
    """(problems, {'key': the rules that stay on the passkey step, 'before': the steps up to the login, 'login': the login and what follows it}, the
    old passkey stage, the old flow)"""
    from authentik.flows.models import Flow, FlowStageBinding
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import Policy
    from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
    from authentik.stages.deny.models import DenyStage
    from authentik.stages.identification.models import IdentificationStage
    from authentik.stages.user_login.models import UserLoginStage
    problems = []
    flow = Flow.objects.filter(slug=p['signin_flow'], designation='authentication').first()
    if flow is None:
        return ['no sign-in flow ' + p['signin_flow']], {}, None, None
    if p['refusal'] != REFUSAL and not DenyStage.objects.filter(name=p['refusal']).exists():
        problems.append('no deny stage ' + p['refusal'])
    if flow.authentication not in ('none', 'require_unauthenticated'):
        problems.append(f'{flow.slug} is only for some requests ({flow.authentication}): the new flow would be for all')
    if p['outside_readers'] and None in _outside(p):
        problems.append(f'{p["outside_readers"]}: its flow, a step or a rule that this page needs of it is not there: apply outside-reader/outside_reader.py first')
    asks = {s.pk: s for s in IdentificationStage.objects.all()}
    keys = {s.pk: s for s in AuthenticatorValidateStage.objects.all()}
    logins = set(UserLoginStage.objects.values_list('pk', flat=True))
    rows = list(FlowStageBinding.objects.filter(target=flow).order_by('order'))
    first, second = [r for r in rows if r.stage_id in asks], [r for r in rows if r.stage_id in keys]
    login = [r for r in rows if r.stage_id in logins]
    if [len(first), len(second), len(login)] != [1, 1, 1] or not first[0].order < second[0].order < login[0].order:
        return problems + ['the old flow is not: one name, then one passkey, then one login'], {}, None, flow
    ask, use = asks[first[0].stage_id], keys[second[0].stage_id]
    lost = [r.order for r in rows if r is not first[0] and r is not second[0] and r is not login[0]
            and (r.order <= first[0].order or r.order in (second[0].order, login[0].order))]
    if lost:
        problems.append(f'steps of {flow.slug} before the name, or beside it, the passkey or the login (order {", ".join(map(str, lost))}): the new flow would lack them')
    if ask.password_stage_id or ask.captcha_stage_id:
        problems.append('the step that asks for the name also asks for a password or a captcha: the passkey page would leave that out')
    if [r for r in _rules(first[0]) if r['enabled']]:
        problems.append('the step that asks for the name has rules of its own')
    for r in _rules(login[0]):
        if not r['enabled'] or not r['policy']:
            continue                            # a group or a person: authentik asks for the person of the key, in both flows
        q = Policy.objects.filter(pk=r['policy']).select_subclasses().first()
        if not isinstance(q, ExpressionPolicy):
            problems.append(f'{q.name} on the login step is of a kind this tool does not know: whether it holds the same there is not shown')
        elif ELSE.search(q.expression) or p['signin_flow'] in q.expression:
            problems.append(f'{q.name} on the login step reads what is different in the new flow ({(ELSE.search(q.expression) or [p["signin_flow"]])[0]})')
        elif p['login_rules'].get(q.name) != hashlib.sha256(q.expression.encode()).hexdigest():
            problems.append(f'{q.name} on the login step is {"not the text that was read" if q.name in p["login_rules"] else "a rule nobody has read"}: read it '
                            f'(README.md, "Rules on the login step"), then login_rules: {hashlib.sha256(q.expression.encode()).hexdigest()}')
    if _rules(login[0]) and (login[0].evaluate_on_plan or not login[0].re_evaluate_policies):
        problems.append('the rules of the login step are not asked when the login comes: nobody is known at the start of the new flow')
    if list(use.device_classes) != ['webauthn'] or use.webauthn_user_verification != 'required' or use.not_configured_action != 'deny' \
            or not use.webauthn_allowed_device_types.exists() or use.last_auth_threshold not in ('seconds=0', 'minutes=0', 'hours=0'):
        problems.append('the passkey step does not ask for a passkey of an allowed kind, with the person checked, every time')
    asked = [r for r in _rules(second[0]) if r['enabled']]
    if len(asked) > 1 and second[0].policy_engine_mode != 'all':
        problems.append('the passkey step lets pass when one of several rules says yes: this cannot be taken over one by one')
    # A rule that reads the key's answer can only be asked in the request that brings it: it stays on the passkey step, as it is.
    text = {q.pk: q for q in ExpressionPolicy.objects.filter(pk__in=[r['policy'] for r in asked if r['policy']])}
    stay = [r for r in asked if r['policy'] in text and text[r['policy']].name in p['answer_rules']]
    asked = [r for r in asked if r not in stay]
    for r in asked:
        if r['policy'] in text and 'http_request' in text[r['policy']].expression:
            problems.append(f"{text[r['policy']].name} on the passkey step reads the request: name it in answer_rules only when it reads the key's answer and does not ask who the person is")
    if [r for r in asked if r['expiring']]:
        problems.append('a rule on the passkey step has an end date: turned round it would let in after that day')
    # The one place that decides the order, for the new page and for the phone's code (phone-signin/). What stands between the name and the passkey and refuses
    # nobody (a step that leads aside) comes first: browser-block/ keeps its refusal behind every such step. A refusal from there comes after the others.
    denies = set(DenyStage.objects.values_list('pk', flat=True))
    between = [_step(r) for r in rows if first[0].order < r.order < second[0].order]
    before = [s for s in between if s['stage'] not in denies] + [_step(r) for r in rows if second[0].order < r.order < login[0].order] + [s for s in between if s['stage'] in denies]
    for rule in asked:
        # The same question, turned round: "no" there skipped the key and so led to a refusal; here "no" is the refusal itself, and so is an error.
        before.append({'stage': None, 'evaluate_on_plan': False, 're_evaluate_policies': True, 'policy_engine_mode': 'all',
                       'invalid_response_action': 'retry', 'rules': [{**rule, 'negate': not rule['negate'], 'failure_result': True, 'order': 0}]})
    return problems, {'key': stay, 'before': before, 'login': [_step(r) for r in rows if r.order >= login[0].order]}, use, flow


def _outside(p):
    """(the step that leads into the outside readers' own flow, the rule that knows a proven key of theirs, their own step for the phone's passkey, the rule that
    knows its answer), made by their tool; None for what is not there."""
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
    from authentik.stages.redirect.models import RedirectStage
    name = p['outside_readers']
    return (RedirectStage.objects.filter(name=name + '-lead', mode='flow', keep_context=True, target_flow__slug=name + '-signin').first(),
            ExpressionPolicy.objects.filter(name=name + '-proven').first(),
            AuthenticatorValidateStage.objects.filter(name=name + '-use-phone-passkey').first(),
            ExpressionPolicy.objects.filter(name=name + '-answer').first())


def _aside(stage, policy):
    """A step that leads aside; on an error it is left out, and what stands behind it speaks."""
    step = _own_step(stage, policy)
    return {**step, 'rules': [{**r, 'failure_result': False} for r in step['rules']]}


def _in_turn(rules):
    return [{**r, 'order': place} for place, r in enumerate(rules)]


def _two_lists(ask, begin, stage, answer):
    """The staff's passkey step, and the outside readers' own behind it, each with its own list. The page asks once, in the first one. In the request that brings the
    answer their rule looks whose key it is: the phone's passkey of one of them is checked by the second step, every other by the first; so the staff's list grows by
    nothing. On an error the first one stays. An answer the second refuses starts the page anew: the first is no longer in the plan then."""
    theirs, = _own_rule(answer)
    return [{**ask, 'rules': _in_turn([*ask['rules'], {**theirs, 'negate': True}])},
            {**_own_step(stage, begin), 'invalid_response_action': 'restart', 'rules': _in_turn([*_own_rule(begin), {**theirs, 'failure_result': False}])}]


def _own_rule(policy):
    return [{'policy': policy.pk, 'group': None, 'user': None, 'negate': False, 'enabled': True, 'failure_result': True, 'timeout': 30, 'expiring': False,
             'expires': None, 'order': 0}]


def _own_step(stage, policy):
    return {'stage': stage.pk, 'evaluate_on_plan': False, 're_evaluate_policies': True, 'policy_engine_mode': 'all', 'invalid_response_action': 'retry',
            'rules': _own_rule(policy)}


def _wanted(kind, key, lead, refused, rules, behind, outside=None):
    if kind == 'email':
        return [_own_step(lead, rules['back'])]
    room = _own_step(refused, rules['room'])
    ask = _own_step(key, rules['begin'])
    ask = {**ask, 'rules': ask['rules'] + behind['key']}
    known, keys, proven = ([_aside(outside[0], rules['reader'])], _two_lists(ask, rules['begin'], *outside[2:]), [_aside(*outside[:2])]) if outside else ([], [ask], [])
    return [*known, _own_step(lead, rules['way']), *keys, *proven, *[{**s, 'stage': s['stage'] or refused.pk} for s in behind['before']],
            room, *behind['login']]


RULES = {'reader': READER, 'way': WAY, 'begin': BEGIN, 'room': ROOM, 'back': BACK}


def _sources(p):
    return {kind: HEAD + source.replace('OLD-FLOW', p['signin_flow']) for kind, source in RULES.items() if kind != 'reader' or p['outside_readers']}


KEPT_OF_FLOW = ('title', 'background', 'policy_engine_mode', 'compatibility_mode', 'layout', 'denied_action')


def _words(p):
    """What our own refusal says: the text of the refusal the sign-in has today, or authentik's own when there is none."""
    from authentik.stages.deny.models import DenyStage
    stage = DenyStage.objects.filter(name=p['refusal']).first()
    return stage.deny_message if stage else ''


KEPT_OF_KEY = ('not_configured_action', 'device_classes', 'last_auth_threshold', 'webauthn_user_verification')


def _have(p):
    """What is there of ours: {name: object or None}."""
    from authentik.flows.models import Flow
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
    from authentik.stages.deny.models import DenyStage
    from authentik.stages.redirect.models import RedirectStage
    n = names(p)
    return {**{k: Flow.objects.filter(slug=n[k]).first() for k in ('page', 'email')}, 'key': AuthenticatorValidateStage.objects.filter(name=n['key']).first(),
            'lead': RedirectStage.objects.filter(name=n['lead']).first(), 'refused': DenyStage.objects.filter(name=n['refused']).first(), **{k: ExpressionPolicy.objects.filter(name=n[k]).first() for k in RULES}}


def _steps(flow):
    from authentik.flows.models import FlowStageBinding
    return [_step(r) for r in FlowStageBinding.objects.filter(target=flow).order_by('order')]


def _plain(rules):
    """Rules without their numbers, one after the other as authentik asks them."""
    return [{k: v for k, v in r.items() if k != 'order'} for r in rules]


def _same(a, b):
    return [_seen(s) for s in a] == [_seen(s) for s in b]


def _seen(step):
    """A step to compare: its rules one after the other as authentik asks them, except on the passkey step, where another tool numbers its own."""
    from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
    rules = [{k: v for k, v in r.items() if k != 'order'} for r in step['rules']]
    return {**step, 'rules': sorted(rules, key=str) if AuthenticatorValidateStage.objects.filter(pk=step['stage']).exists() else rules}


def _brand(p):
    from authentik.brands.models import Brand
    return Brand.objects.filter(domain=p['brand_domain']).first()


def _tenant():
    from authentik.tenants.utils import get_current_tenant
    return get_current_tenant()


def _starts_in(slug):
    """Who sends people into this flow: (brands, providers)."""
    from authentik.brands.models import Brand
    from authentik.core.models import Provider
    return list(Brand.objects.filter(flow_authentication__slug=slug)), list(Provider.objects.filter(authentication_flow__slug=slug))


def _look(p):
    """(problems, changes)"""
    problems, behind, use, old = _read(p)
    changes, n, have, brand = [], names(p), _have(p), _brand(p)
    if os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') != p['expect_base_url'].rstrip('/'):
        problems.append('this authentik is not the one the profile names (expect_base_url)')
    if brand is None:
        problems.append('no brand ' + p['brand_domain'])
    if problems:
        return problems, changes
    for kind, source in _sources(p).items():
        if have[kind] is None or have[kind].expression != source:
            changes.append('policy ' + n[kind])
    if have['refused'] is None or have['refused'].deny_message != _words(p):
        changes.append('stage ' + n['refused'])
    key, lead = have['key'], have['lead']
    if key is None or any(getattr(key, f) != getattr(use, f) for f in KEPT_OF_KEY) or list(key.webauthn_hints) != ['hybrid'] \
            or set(key.webauthn_allowed_device_types.values_list('pk', flat=True)) != set(use.webauthn_allowed_device_types.values_list('pk', flat=True)):
        changes.append('stage ' + n['key'])
    if lead is None or (lead.mode, lead.keep_context, lead.target_flow_id) != ('flow', True, old.pk):
        changes.append('stage ' + n['lead'])
    ready = all(have[k] is not None for k in ('key', 'lead', 'refused', *_sources(p)))
    for kind in ('page', 'email'):
        flow = have[kind]
        wanted = [] if not ready else _wanted(kind, key, lead, have['refused'], have, behind, p['outside_readers'] and _outside(p))
        if flow is None or (flow.designation, flow.authentication) != ('authentication', 'none') or any(getattr(flow, f) != getattr(old, f) for f in KEPT_OF_FLOW):
            changes.append('flow ' + n[kind])
        elif not ready or not _same(_steps(flow), wanted):
            changes.append(f'flow {n[kind]}: its steps are not those of {old.slug}')
        elif _plain(_rules(flow)) != _plain(_rules(old)):
            changes.append(f'flow {n[kind]}: its rules are not those of {old.slug}')
    if css_with_block(brand.branding_custom_css, css(p)) != (brand.branding_custom_css or ''):
        changes.append('the style sheet of the brand')
    if [row for row in _tenant().footer_links or [] if row.get('href') == link(p)['href']] != [link(p)]:
        changes.append('the link "' + OTHER + '"')
    return problems, changes


def _names_the_flow(p):
    """Rules that name the old flow but not the new one: their own tool has to be told of it."""
    from authentik.core.models import PropertyMapping
    from authentik.policies.expression.models import ExpressionPolicy
    n, out = names(p), []

    def word(slug, text):
        return re.search(r'["\']' + re.escape(slug) + r'["\']', text or '')
    for row in [*ExpressionPolicy.objects.exclude(name__in=n.values()), *PropertyMapping.objects.all()]:
        if word(p['signin_flow'], row.expression) and not word(n['page'], row.expression):
            out.append(f'{row.name} names {p["signin_flow"]} and not {n["page"]}: run its own tool with both')
        elif row.name == 'unformat-login-claim' and not (word(n['page'], row.expression) and word(p['signin_flow'], row.expression)):
            out.append(f'{row.name} does not name both {p["signin_flow"]} and {n["page"]}: run its own tool with both')
    return out


def plan(profile):
    """{"problems": ..., "changes": ..., "after": ...}; `after`: what to run once apply is through."""
    p = checked(profile)
    problems, changes = _look(p)
    return {'problems': problems, 'changes': changes, 'after': _names_the_flow(p)}


def check(profile):
    """[] when all is in place. Run it after every change of a flow, a policy or authentik's version."""
    p = checked(profile)
    out = sum(_look(p), []) + _names_the_flow(p)
    old, new = _starts_in(p['signin_flow']), _starts_in(names(p)['page'])
    if any(old) and any(new):
        out.append('some sign-ins start in the old flow and some in the new one: ' + ', '.join(str(getattr(x, 'name', None) or x) for x in sum(old, [])))
    return out


def on(profile):
    return any(_starts_in(names(checked(profile))['page']))


def guards(profile):
    """Both flows side by side, by the names of the stages and rules: {slug: [(step, its rules)]}."""
    from authentik.core.models import Group, User
    from authentik.flows.models import Flow, Stage
    from authentik.policies.models import Policy
    p = checked(profile)

    def told(flow):
        lines = []
        for step in [{'stage': None, 'rules': _rules(flow), 'policy_engine_mode': flow.policy_engine_mode}, *_steps(flow)]:
            stage = Stage.objects.filter(pk=step['stage']).select_subclasses().first()
            rules = []
            for r in step['rules']:
                who = Policy.objects.filter(pk=r['policy']).first() or Group.objects.filter(pk=r['group']).first() or User.objects.filter(pk=r['user']).first()
                rules.append(f"{'not ' if r['negate'] else ''}{getattr(who, 'name', None)}{'' if r['enabled'] else ' (off)'}{' until ' + str(r['expires']) if r['expiring'] else ''}, error={r['failure_result']}")
            lines.append((f'{type(stage).__name__} {stage.name}' if stage else 'the flow itself', f"{step['policy_engine_mode']}: {'; '.join(rules)}" if rules else ''))
        return lines
    return {slug: told(Flow.objects.get(slug=slug)) for slug in (p['signin_flow'], names(p)['page'])}


# ---------- changing it ----------

def _forget_plans():
    from django.core.cache import cache
    kept = cache.keys('goauthentik.io/flows/planner/*') if hasattr(cache, 'keys') else []
    if kept:
        cache.delete_many(kept)


def _put(target, rules):
    from authentik.policies.models import PolicyBinding
    PolicyBinding.objects.filter(target=target).delete()
    for order, r in enumerate(rules):
        PolicyBinding.objects.create(target=target, policy_id=r['policy'], group_id=r['group'], user_id=r['user'],
                                     **{k: r[k] for k in ('negate', 'enabled', 'failure_result', 'timeout', 'expiring', 'expires')}, order=order)


def _put_steps(flow, steps):
    from authentik.flows.models import FlowStageBinding
    for row in list(FlowStageBinding.objects.filter(target=flow)):
        row.delete()
    for place, s in enumerate(steps, 1):
        row = FlowStageBinding.objects.create(target=flow, stage_id=s['stage'], order=place * 10, **{k: s[k] for k in (
            'evaluate_on_plan', 're_evaluate_policies', 'policy_engine_mode', 'invalid_response_action')})
        _put(row, s['rules'])


def apply(profile, receipt_path):
    """Writes the receipt, then makes what is missing. Nobody's sign-in changes before switch_on; only the two hidden lines do."""
    from django.db import transaction

    from authentik.flows.models import Flow
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
    from authentik.stages.deny.models import DenyStage
    from authentik.stages.redirect.models import RedirectStage
    p = checked(profile)
    problems, changes = _look(p)
    if problems:
        raise RuntimeError('nothing was changed: ' + '; '.join(problems))
    receipt, n = Path(receipt_path), names(p)
    later = ('login_rules', 'outside_readers')         # these change with the rules and with what is installed beside; the way back does not need them
    mine = {k: v for k, v in p.items() if k not in later}
    if receipt.exists():
        if {k: v for k, v in json.loads(receipt.read_text(encoding='utf-8'))['profile'].items() if k not in later} != mine:
            raise RuntimeError('nothing was changed: the receipt was written for another profile')
    else:
        there = [n[k] for k, row in _have(p).items() if row is not None]
        if there:
            raise RuntimeError('nothing was changed: already there, and this receipt does not know it: ' + ', '.join(there))
        receipt.touch(mode=0o600)
        receipt.write_text(json.dumps({'profile': mine}, indent=2) + '\n', encoding='utf-8')
    with transaction.atomic():
        _, behind, use, old = _read(p)
        rules = {k: ExpressionPolicy.objects.update_or_create(name=n[k], defaults={'expression': source, 'execution_logging': False})[0]
                 for k, source in _sources(p).items()}
        refused, _ = DenyStage.objects.update_or_create(name=n['refused'], defaults={'deny_message': _words(p)})
        key, _ = AuthenticatorValidateStage.objects.update_or_create(name=n['key'], defaults={
            **{f: getattr(use, f) for f in KEPT_OF_KEY}, 'webauthn_hints': ['hybrid']})
        key.webauthn_allowed_device_types.set(use.webauthn_allowed_device_types.all())
        lead, _ = RedirectStage.objects.update_or_create(name=n['lead'], defaults={'mode': 'flow', 'keep_context': True, 'target_flow': old})
        for kind in ('page', 'email'):
            flow, _ = Flow.objects.update_or_create(slug=n[kind], defaults={
                'name': n[kind], 'designation': 'authentication', 'authentication': 'none', **{f: getattr(old, f) for f in KEPT_OF_FLOW}})
            _put(flow, _rules(old))
            _put_steps(flow, _wanted(kind, key, lead, refused, rules, behind, p['outside_readers'] and _outside(p)))
        brand = _brand(p)
        brand.branding_custom_css = css_with_block(brand.branding_custom_css, css(p))
        brand.save(update_fields=['branding_custom_css'])
        _put_link(p, True)
        left = sum(_look(p), [])
        if left:
            raise RuntimeError('not in place, nothing was changed: ' + '; '.join(left))
    _forget_plans()
    return changes


def _put_link(p, there):
    tenant = _tenant()
    rows = [row for row in tenant.footer_links or [] if row.get('href') != link(p)['href']]
    tenant.footer_links = rows + ([link(p)] if there else [])
    type(tenant).objects.filter(pk=tenant.pk).update(footer_links=tenant.footer_links)


def _move(a, b):
    from django.db import transaction

    from authentik.flows.models import Flow
    with transaction.atomic():
        brands, providers = _starts_in(a)
        moved = []
        to = Flow.objects.get(slug=b) if brands or providers else None
        for row in brands:
            row.flow_authentication = to
            row.save(update_fields=['flow_authentication'])
            moved.append('brand ' + row.domain)
        for row in providers:
            row.authentication_flow = to
            row.save(update_fields=['authentication_flow'])
            moved.append('provider ' + row.name)
    _forget_plans()
    return moved


def switch_on(profile):
    """Whoever is sent to the old flow by the brand or by an application goes to the new one."""
    p = checked(profile)
    left = sum(_look(p), []) + _names_the_flow(p)
    if left:
        raise RuntimeError('nothing was changed: ' + '; '.join(left))
    return _move(p['signin_flow'], names(p)['page'])


def switch_off(profile):
    p = checked(profile)
    return _move(names(p)['page'], p['signin_flow'])


def rollback(receipt_path):
    """The old page for everybody, and nothing of ours is left."""
    from django.db import transaction
    p = json.loads(Path(receipt_path).read_text(encoding='utf-8'))['profile']
    with transaction.atomic():
        moved = switch_off(p)
        have = _have(p)
        for kind in ('page', 'email', 'key', 'lead', 'refused', *RULES):      # a flow takes its steps and their rules with it
            if have[kind] is not None:
                have[kind].delete()
        brand = _brand(p)
        if brand is not None:
            brand.branding_custom_css = css_with_block(brand.branding_custom_css, '')
            brand.save(update_fields=['branding_custom_css'])
        _put_link(p, False)
    _forget_plans()
    return moved
