"""The browser block at the sign-in service, so that it covers the ERP, Drive, mail and chat (P198; owner, 26 December 2026).

A person the ERP has put on its list "PC Browser Block" signs in only: through the thin clients' gate, through the Windows
clients' own gate, with the phone app's own signed-in key on that phone or tablet, or with a live pass (24 hours at most).
Everything else is refused: a computer's browser, a phone's browser whatever it calls itself, Drive's desktop and phone
programs, a QR sign-in outside a gate, an Apple passkey in a browser. **A person without the mark is never touched.**

Run inside `ak shell` on an existing authentik (written for 2026.8.7). Load this file, then call one of:

    plan(profile)                  # {"problems": [...], "changes": [...]}; changes nothing
    apply(profile, receipt_path)   # writes the before-state receipt first, then changes; nobody is marked by it
    check(profile)                 # [] when the live state matches the profile and nothing makes a hole
    rollback(receipt_path)         # removes exactly what apply made, and every mark
    marked()                       # who is marked now
    off()                          # THE WAY BACK: the check does nothing for anybody, at once, whatever the ERP says
    on_again()                     # the check works again
    let_in(username, hours=4)      # a pass for one person (the ERP may write its own state over it later)
    unmark(username)               # takes one person's mark away (the ERP may set it again)

The profile (private: it holds the deployment's addresses and names; no secret):

    {"expect_base_url": "<this sign-in service's own address>",
     "thin_gate_addresses": ["10.0.1.250"],       # as gate_addresses in thinclient-only/
     "desktop_gate_addresses": ["10.0.1.251"],    # the Windows clients' own gate; never one of the above
     "caller_group": "<the group of the ERP's service account, as for the phone sign-up>",
     "name": "browser-block",                     # optional: the start of every object's name
     "chat": {"client_id": "...", "issuer": "<MAS's UPSTREAM_ISSUER>",      # chat keeps a session of its own: it is told
              "logout_uri": "https://<chat-auth host>/upstream/backchannel-logout/<UPSTREAM_ID>"},
     "ends_otherwise": {"<client id>": "why"},    # applications without a logout address that were looked at
     "uncounted_administrators": ["akadmin"]}     # accounts nobody uses: they do not count as the administrator who is left

What apply makes:
1. A deny stage right before the login stage of every flow that logs somebody in, with a policy evaluated when it runs.
2. A policy on every authorization flow (the sign-in of an application with an existing session): a session made before
   the mark, by a recovery link, with a pass that has ended, or carried to another computer, opens nothing and ends.
3. The application `<name>-commands`: the ERP's calls, `GET /api/v3/core/applications/<name>-commands/check_access/
   ?person=<pk>&action=block|unblock&until=<epoch or 0>&reason=<why>`, answered `passing` or not. Only a service
   account in `caller_group` with its token in `Authorization: Bearer` is heard; an administrator or a browser's session never. No permission is given
   to anyone. The last active administrator who is
   not marked can never be marked.
   `&action=end&sessions=<uuid,uuid or all>&at=<epoch>` ends these sessions of anybody, marked or not, also after off(): the
   phone's sign-out and "end all sessions" of the ERP. Not `passing` means: ask again.

The mark is `attributes.unformat_browser_block` on the person: {since, until, by, reason, ended, chat}; the last two: what
was open at the listing or at a pass's end is ended here, and in chat. How a login was made is read from
authentik's own login event (its address), and from `auth_method_args.unformat_device`, which the app-keys rule (P173) writes
from the counter inside the key's signature. A User-Agent and the cookie `unformat_client` (`thin`
or `desktop`) only choose which text is shown.

An error never locks out everybody: a mark that cannot be read counts as none, and every binding lets pass when the policy
breaks. Only for a person whose mark was read does an error refuse. Written with AI assistance (Claude).
"""
import ipaddress
import json
import os
import re
from pathlib import Path

ATTRIBUTE = 'unformat_browser_block'
DEVICE = 'unformat_device'
HEAD = '# P198 browser block: made by integrations/authentik/browser-block/browser_block_signin.py; do not edit here.\n'
NAME = re.compile(r'[a-z][a-z0-9-]{1,38}')
TEXTS = {
    'desktop': 'Use ERP Desktop on this PC to sign in. Ask your administrator if you do not have it.',
    'phone': 'Use our phone app to sign in. Ask your administrator if you do not have it.',
    'pass': 'Your pass has ended. Use ERP Desktop on your PC to sign in.',
    # Our own clients outside their gate: they are told apart by a cookie that decides nothing else.
    'thin-client': 'This thin client could not be confirmed. Switch it off and on again. If it still fails, tell your administrator.',
    'erp-desktop': 'This PC could not be confirmed. Close ERP Desktop and open it again. If it still fails, tell your administrator.',
}

# What the policies run. SETTINGS and ACTIVE stand before it. Everything is read by the server from its own records.
RULE = r'''
ATTRIBUTE = "unformat_browser_block"
OWN_KEY = ("phone", "tablet")     # the phone app signed in with its own key on that device (P173)
PASS_SECONDS = 24 * 3600 + 300    # five minutes for two clocks


def mark_of(user):
    """The person's mark, or None: not marked, nobody, switched off here, or it cannot be read (nobody is locked out by that)."""
    try:
        if not ACTIVE or not getattr(user, "pk", None):
            return None
        from authentik.core.models import User
        row = User.objects.filter(pk=user.pk).first()
        return (row.attributes or {}).get(ATTRIBUTE) or None if row is not None else None
    except Exception:
        return None


def until_of(mark):
    value = mark.get("until") if isinstance(mark, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def pass_lives(mark, now):
    return now < until_of(mark) <= now + PASS_SECONDS


def gate_of(address):
    """Which gate this address is: "thin", "desktop", or None."""
    text = str(address or "")
    for name in ("thin", "desktop"):
        if text and text in SETTINGS[name]:
            return name
    return None


def text_for(mark, http, now):
    import re
    if re.search(r"Android|iPhone|iPad|iPod", str(http.META.get("HTTP_USER_AGENT") or "")):
        return SETTINGS["texts"]["phone"]
    ours = {"thin": "thin-client", "desktop": "erp-desktop"}.get(str(getattr(http, "COOKIES", {}).get("unformat_client")))
    if ours:
        return SETTINGS["texts"][ours]
    if 0 <= now - until_of(mark) < 86400:
        return SETTINGS["texts"]["pass"]
    return SETTINGS["texts"]["desktop"]


def own_key(args):
    return isinstance(args, dict) and args.get("unformat_device") in OWN_KEY


def login_allowed(event):
    """Whether this session's login came through a gate or from the phone app's own key: authentik's login event."""
    context = getattr(event, "context", None)
    if getattr(event, "action", None) != "login" or not isinstance(context, dict):
        return False
    return bool(gate_of(getattr(event, "client_ip", None))) or own_key(context.get("auth_method_args"))


def app_made(token):
    """Whether the phone app got this token with its own key: the claim this service wrote into it itself. Only an application
    with the claim's scope mapping (P173) has it."""
    import json
    try:
        return json.loads(token._id_token)["claims"].get("unformat_device") in OWN_KEY
    except Exception:
        return False


def tell_chat(user, session_key=None):
    """Chat's sign-in service ends what this session opened, or without one everything of the person, the phone's chat too:
    which chat sign-in is the phone's cannot be told once its session here is over. authentik's own message goes out only
    while the application's access token lives (5 minutes), so it is sent from here."""
    chat = SETTINGS["chat"]
    if not chat:
        return True
    try:
        from authentik.lib.utils.http import get_http_session
        from authentik.providers.oauth2.id_token import IDToken
        from authentik.providers.oauth2.models import OAuth2Provider
        from authentik.providers.oauth2.utils import create_logout_token
        provider = OAuth2Provider.objects.get(client_id=chat["client_id"])
        token = create_logout_token(provider, chat["issuer"], IDToken()._resolve_sub(provider, user), session_key)
        return get_http_session().post(chat["logout_uri"], data={"logout_token": token}, timeout=5, allow_redirects=False).status_code == 200
    except Exception:
        return False


def end_session(auth):
    """One session and the tokens given through it: authentik keeps refresh and device tokens, so they go first, while they can
    still be told by their session. Answers its key, by which chat knows it."""
    from authentik.providers.oauth2.models import DeviceToken, RefreshToken
    for model in (RefreshToken, DeviceToken):
        model.objects.filter(session=auth).delete()
    key = getattr(getattr(auth, "session", None), "session_key", None)
    auth.delete()
    return key


def end_named(user, names):
    """End these sessions of the person, and what each opened in chat. (how many, whether chat was told of all of them.) The key
    of an ended session, worth nothing any more, waits a day in the cache until chat has answered: asking again is enough."""
    from authentik.core.models import AuthenticatedSession
    from django.core.cache import cache
    ended, told = 0, True
    slots = {name: f"unformat-chat-{user.pk}-{name}" for name in names}
    for name, slot in slots.items():
        auth = AuthenticatedSession.objects.filter(user=user, uuid=name).select_related("session").first()
        if auth is not None:
            cache.set(slot, getattr(getattr(auth, "session", None), "session_key", None), 86400)
            end_session(auth)
            ended += 1
    for slot in slots.values():
        key = cache.get(slot)
        if key and told:                      # after one failure the rest waits for the next call
            told = tell_chat(user, key)
            if told:
                cache.delete(slot)
    return ended, told


def end_everything(user, at):
    """Every session and token of the person, the phone's too, and all their chat sign-ins. Asked again with the same `at`, only
    chat is told: a sign-in made since then stays here."""
    from authentik.core.models import AuthenticatedSession
    from authentik.providers.oauth2.models import AccessToken, DeviceToken, RefreshToken
    from django.core.cache import cache
    ended, slot = 0, f"unformat-all-{user.pk}-{at}"
    if not cache.get(slot):
        for auth in list(AuthenticatedSession.objects.filter(user=user).select_related("session")):
            end_session(auth)
            ended += 1
        for model in (RefreshToken, DeviceToken, AccessToken):
            model.objects.filter(user=user).delete()
        cache.set(slot, True, 2 * 86400)
    return ended, tell_chat(user)


def end_what_is_not_allowed(user, everything=False):
    """End every session of the person that no gate and no key of the phone app made, and the tokens given through it.
    `everything` (at the listing and at a pass's end): also the tokens
    whose session is over; the web mail's and the phone app's mail are then the same client, so only `app_made` ones stay."""
    from authentik.core.models import AuthenticatedSession
    from authentik.events.signals import get_login_event
    from authentik.providers.oauth2.models import AccessToken, DeviceToken, RefreshToken
    ended = 0
    for auth in AuthenticatedSession.objects.filter(user=user).select_related("session"):
        try:
            if login_allowed(get_login_event(auth)):
                continue
        except Exception:
            pass
        key = end_session(auth)
        ended += 1
        if key and not everything:
            tell_chat(user, key)
    if everything:
        for model in (RefreshToken, DeviceToken, AccessToken):
            for token in list(model.objects.filter(user=user, session__isnull=True)):
                if not app_made(token):
                    token.delete()
    return ended


def note(http, user, **values):
    """One line in authentik's own event log; never in the way of the decision."""
    try:
        from authentik.events.models import Event
        event = Event.new("browser_block", app="browser-block", **values)
        event.from_http(http, user=user) if http is not None else event.save()
    except Exception:
        pass


def refuse_login(request):
    """Before a login stage: true shows the refusal."""
    import time
    from authentik.root.middleware import ClientIPMiddleware
    context = request.context
    http = request.http_request
    user = context.get("pending_user") or request.user
    mark = mark_of(user)
    if not mark:
        return False
    text = SETTINGS["texts"]["desktop"]
    try:
        now = int(time.time())
        if pass_lives(mark, now) or gate_of(ClientIPMiddleware.get_client_ip(http)):
            return False
        plan = context.get("flow_plan")
        if own_key((plan.context if plan is not None else context).get("auth_method_args")):
            return False
        text = text_for(mark, http, now)
        plan.context["deny_message"] = text
    except Exception:
        pass
    note(http, user, result="refused", where="login", text=text)
    return True


def refuse_application(request, message):
    """On an authorization flow: true refuses the application's sign-in (the binding is negated), and the session ends."""
    import time
    from authentik.root.middleware import ClientIPMiddleware
    http, user = request.http_request, request.user
    mark = mark_of(user)
    if not mark:
        return False
    text = SETTINGS["texts"]["desktop"]
    try:
        from authentik.events.signals import get_login_event
        now = int(time.time())
        if pass_lives(mark, now):
            return False
        event = get_login_event(http)
        if login_allowed(event):
            gate = gate_of(getattr(event, "client_ip", None))
            # A session made behind a gate works only behind the same gate: a cookie carried elsewhere opens nothing.
            if gate is None or gate == gate_of(ClientIPMiddleware.get_client_ip(http)):
                return False
        text = text_for(mark, http, now)
    except Exception:
        pass
    message(text)
    note(http, user, result="refused", where="application", text=text)
    try:
        from django.contrib.auth import logout
        end_what_is_not_allowed(user)
        logout(http)
    except Exception:
        pass
    return True


def last_administrator(person):
    """Whether no other active administrator, one that somebody uses, would be left without a mark."""
    from authentik.core.models import User
    if not person.is_superuser:
        return False
    others = (u for u in User.objects.filter(is_active=True, type="internal").exclude(pk=person.pk) if u.is_superuser and u.username not in SETTINGS["uncounted"])
    return not any(not (u.attributes or {}).get(ATTRIBUTE) for u in others)


def command(request, message):
    """The ERP's call. Anything else that evaluates the application (a library, a policy test) is refused. The ERP's account is
    answered `passing` only; authentik shows the messages to administrators."""
    import re
    import time
    from datetime import datetime, timezone
    from django.db import transaction
    from authentik.core.models import Application, Group, User
    http, obj = request.http_request, request.obj
    if (http is None or request.context.get("flow_plan") is not None or not isinstance(obj, Application) or obj.slug != SETTINGS["app"]
            or not str(getattr(http, "path", "")).endswith("/core/applications/" + obj.slug + "/check_access/")):
        return False
    caller, query = getattr(http, "user", None), getattr(http, "GET", {})
    # This address answers GET only, and any other call would need more rights for the ERP's account. So the header is the lock: a link or a
    # page of another site can carry somebody's cookie, never this header. An empty one leaves the session as who asks, so it is none.
    scheme, _, token = str(http.META.get("HTTP_AUTHORIZATION", "")).partition(" ")
    if not (scheme.lower() == "bearer" and token.strip() and caller is not None and getattr(caller, "is_authenticated", False) and caller.is_active
            and caller.type == "service_account" and not caller.is_superuser
            and caller.all_groups().filter(name=SETTINGS["caller_group"]).exists()):
        message("BROWSER_BLOCK_REFUSED caller")
        return False
    action, reason, until = str(query.get("action", "")), str(query.get("reason", "")).strip(), str(query.get("until", "0"))
    number = str(query.get("person", ""))
    sessions, at = str(query.get("sessions", "")), str(query.get("at", ""))
    code, ended, person, now = None, 0, None, int(time.time())
    if action not in ("block", "unblock", "end"):
        code = "action"
    elif not reason or len(reason) > 280:
        code = "reason"
    elif not (until.isascii() and until.isdigit() and len(until) < 12 and int(until) <= now + PASS_SECONDS):
        code = "until"
    elif not (number.isascii() and number.isdigit() and len(number) < 12):
        code = "person"
    elif action == "end":
        one = "[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
        everything = sessions == "all" and at.isascii() and at.isdigit() and len(at) < 12
        person = User.objects.filter(pk=int(number)).first()
        if person is None or person.type not in ("internal", "external"):
            code = "person"
        elif not everything and not re.fullmatch(one + "(?:," + one + "){0,49}", sessions):
            code = "sessions"
        else:
            ended, told = end_everything(person, at) if everything else end_named(person, sessions.split(","))
            code = None if told else "chat"
    else:
        with transaction.atomic():
            # Every change waits for the one before it, so two of them at once cannot mark the last two administrators.
            list(Group.objects.select_for_update().filter(is_superuser=True).order_by("pk"))
            person = User.objects.select_for_update().filter(pk=int(number)).first()
            if person is None or person.type != "internal":
                code = "person"
            elif action == "block" and last_administrator(person):
                code = "last-administrator"
            else:
                attributes = dict(person.attributes or {})
                before = attributes.pop(ATTRIBUTE, None)
                before = before if isinstance(before, dict) else {}
                live = pass_lives({"until": int(until)}, now)
                if action == "block":
                    mark = attributes[ATTRIBUTE] = {"since": datetime.now(timezone.utc).isoformat(), "until": int(until), "by": caller.username,
                                                    "reason": reason, "ended": not live and before.get("ended") is True,
                                                    "chat": not live and before.get("chat") is True}
                person.attributes = attributes
                person.save(update_fields=["attributes"])
        if code is None and action == "block" and ACTIVE and not live:
            # Once, at the listing and at each pass's end; a chat that did not answer is asked again by the ERP's next call.
            ended = end_what_is_not_allowed(person, everything=not mark["ended"])
            done = {"ended": True, "chat": mark["chat"] or tell_chat(person)}
            with transaction.atomic():
                person = User.objects.select_for_update().filter(pk=person.pk).first()
                attributes = dict(person.attributes or {})
                if attributes.get(ATTRIBUTE) == mark:
                    attributes[ATTRIBUTE] = {**mark, **done}
                    person.attributes = attributes
                    person.save(update_fields=["attributes"])
            if not done["chat"]:
                code = "chat"
    if code:
        message("BROWSER_BLOCK_REFUSED " + code)
        note(http, person or caller, result="refused", where="command", code=code, command=action[:20])
        return False
    message("BROWSER_BLOCK_OK")
    note(http, person, result="accepted", where="command", command=action, reason=reason, until=int(until), ended=ended)
    return True
'''

CALLS = {
    'login': 'return refuse_login(request)\n',
    'application': 'return refuse_application(request, ak_message)\n',
    'command': 'return command(request, ak_message)\n',
}


def names(profile):
    base = profile['name']
    return {'login': f'{base}-login', 'application': f'{base}-application', 'command': f'{base}-command',
            'stage': f'{base}-refused', 'app': f'{base}-commands'}


def expression(profile, kind, active=True):
    settings = {'thin': sorted(profile['thin_gate_addresses']), 'desktop': sorted(profile['desktop_gate_addresses']),
                'caller_group': profile['caller_group'], 'app': names(profile)['app'], 'texts': TEXTS,
                'chat': profile['chat'], 'uncounted': sorted(profile['uncounted_administrators'])}
    return f'{HEAD}ACTIVE = {bool(active)!r}\nSETTINGS = {settings!r}\n{RULE}\n{CALLS[kind]}'


def checked(profile):
    """The profile, or ValueError naming every problem."""
    problems, p = [], {'name': 'browser-block', 'chat': None, 'ends_otherwise': {}, 'uncounted_administrators': ['akadmin'], **profile}
    if not isinstance(p.get('expect_base_url'), str) or not p['expect_base_url'].startswith('https://'):
        problems.append('expect_base_url: the https address of the sign-in service this profile is for')
    for key in ('thin_gate_addresses', 'desktop_gate_addresses'):
        try:
            p[key] = [str(ipaddress.ip_address(a)) for a in p.get(key, []) if isinstance(a, str) or 1 / 0]
        except (TypeError, ValueError, ZeroDivisionError):
            problems.append(f'{key}: single addresses, no networks')
            p[key] = []
    if not p['desktop_gate_addresses']:
        problems.append('desktop_gate_addresses: the Windows clients could not sign in')
    if set(p['thin_gate_addresses']) & set(p['desktop_gate_addresses']):
        problems.append('desktop_gate_addresses: never a thin clients\' gate, or "thin client only" would let Windows clients in')
    if not isinstance(p.get('caller_group'), str) or not p['caller_group'].strip():
        problems.append('caller_group: the group of the ERP\'s service account')
    chat = p['chat']
    if chat is not None and not (isinstance(chat, dict) and set(chat) == {'client_id', 'issuer', 'logout_uri'} and all(isinstance(v, str) and v for v in chat.values())
                                 and re.fullmatch(r'https://[^/?#]+/upstream/backchannel-logout/[0-9A-HJKMNP-TV-Z]{26}', chat['logout_uri'])):
        problems.append('chat: client_id, issuer and logout_uri (https://<chat-auth host>/upstream/backchannel-logout/<UPSTREAM_ID>)')
    if not isinstance(p['ends_otherwise'], dict) or not all(isinstance(v, str) and v.strip() for v in p['ends_otherwise'].values()):
        problems.append('ends_otherwise: {client id: why}')
    if not isinstance(p['uncounted_administrators'], list) or not all(isinstance(v, str) and v for v in p['uncounted_administrators']):
        problems.append('uncounted_administrators: a list of user names')
    if not isinstance(p['name'], str) or not NAME.fullmatch(p['name']):
        problems.append('name: small letters, digits and "-"')
    if problems:
        raise ValueError('; '.join(problems))
    return p


# ---------- the live state ----------

def _login_bindings():
    from authentik.flows.models import FlowStageBinding
    from authentik.stages.user_login.models import UserLoginStage
    logins = set(UserLoginStage.objects.all().values_list('pk', flat=True))
    return [b for b in FlowStageBinding.objects.all().select_related('target').order_by('order') if b.stage_id in logins]


def _deny_stages():
    from authentik.stages.deny.models import DenyStage
    return set(DenyStage.objects.all().values_list('pk', flat=True))


def _authorization_flows():
    from authentik.core.models import Provider
    from authentik.flows.models import Flow
    flows = {f.pk: f for f in Flow.objects.filter(designation='authorization')}
    for provider in Provider.objects.exclude(authorization_flow=None).select_related('authorization_flow'):
        flows[provider.authorization_flow.pk] = provider.authorization_flow
    return sorted(flows.values(), key=lambda f: f.slug)


DEVICE_WRITE = 'method_args[DEVICE_CLAIM]'     # the line of app-keys/app_keys.py that writes the device into the login


def _writes_device(binding):
    """Whether a policy of this stage binding is the app-keys rule, which names the device (P173)."""
    from authentik.policies.models import PolicyBinding
    return any(DEVICE_WRITE in (getattr(b.policy, 'expression', None) or '') for b in PolicyBinding.objects.filter(target=binding, enabled=True))


def _steps_before(login, ours):
    """The orders of this flow's other steps before the login stage, and the last one that says who or with which device."""
    from authentik.flows.models import FlowStageBinding
    denies = _deny_stages()
    others = [b for b in FlowStageBinding.objects.filter(target=login.target) if b.order < login.order and (ours is None or b.pk != ours.pk)]
    return {b.order for b in others}, max([b.order for b in others if b.stage_id not in denies or _writes_device(b)], default=-1)


def _place(login, ours):
    """The free order nearest before the login stage and after every step that says who or with which device; None: there is none."""
    taken, least = _steps_before(login, ours)
    return next((order for order in range(login.order - 1, least, -1) if order not in taken), None)


def _in_place(profile, login, ours):
    return ours is not None and _login_binding_ok(profile, ours) and _steps_before(login, ours)[1] < ours.order < login.order


def _policies(profile):
    from authentik.policies.expression.models import ExpressionPolicy
    return {kind: ExpressionPolicy.objects.filter(name=names(profile)[kind]).first() for kind in CALLS}


def _look(profile):
    """(problems, changes): what is not as the profile wants it. A problem stops apply."""
    from authentik.core.models import Application, Group
    from authentik.flows.models import FlowStageBinding
    from authentik.policies.models import PolicyBinding
    from authentik.stages.deny.models import DenyStage
    n, problems, changes = names(profile), [], []
    if os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') != profile['expect_base_url'].rstrip('/'):
        problems.append('this authentik is not the one the profile names (expect_base_url)')
    if not Group.objects.filter(name=profile['caller_group']).exists():
        problems.append(f'no group {profile["caller_group"]!r}: the ERP could mark nobody')
    policies = _policies(profile)
    for kind, policy in policies.items():
        if policy is not None and not policy.expression.startswith(HEAD):
            problems.append(f'a policy {policy.name} exists that this tool did not make')
        elif policy is None or policy.expression != expression(profile, kind) or policy.execution_logging:
            changes.append(f'{"make" if policy is None else "renew"} the policy {n[kind]}')
    stage = DenyStage.objects.filter(name=n['stage']).first()
    if stage is None or stage.deny_message != TEXTS['desktop']:
        changes.append(f'{"make" if stage is None else "renew"} the deny stage {n["stage"]}')
    logins = _login_bindings()
    if not logins:
        problems.append('no flow logs anyone in: nothing to bind')
    if not any(_writes_device(b) for b in FlowStageBinding.objects.filter(target__in=[b.target for b in logins])):
        problems.append('no sign-in flow names the device (app-keys, P173): the phone app of everybody on the list would be refused')
    for login in logins:
        ours = FlowStageBinding.objects.filter(target=login.target, stage=stage).first() if stage else None
        if not _in_place(profile, login, ours):
            changes.append(f'{login.target.slug}: the refusal right before the login stage')
            if _place(login, ours) is None:
                problems.append(f'{login.target.slug}: no free place between the step that names the device and the login stage; give the '
                                'login stage a higher order')
    for flow in _authorization_flows():
        others = PolicyBinding.objects.filter(target=flow, enabled=True).exclude(policy=policies['application']) if policies['application'] \
            else PolicyBinding.objects.filter(target=flow, enabled=True)
        if others.exists() and flow.policy_engine_mode != 'all':
            problems.append(f'{flow.slug} has other policies in mode {flow.policy_engine_mode!r}: ours must hold on its own (mode all)')
        if flow.policy_engine_mode != 'all' or not _flow_binding_ok(policies['application'], flow):
            changes.append(f'{flow.slug}: the check on the application\'s sign-in')
    app = Application.objects.filter(slug=n['app']).first()
    if app is None or app.provider_id or app.policy_engine_mode != 'all' or not policies['command'] \
            or [(b.policy_id, b.enabled, b.negate, b.failure_result) for b in PolicyBinding.objects.filter(target=app)] \
            != [(policies['command'].pk, True, False, False)]:
        changes.append(f'the application {n["app"]} for the ERP\'s calls')
    if _policy_cache_seconds():
        problems.append('authentik keeps policy results (AUTHENTIK_CACHE__TIMEOUT_POLICIES is not 0): an ended pass would go on')
    return problems, changes


def _keeps_its_own_session(profile):
    """The applications this sign-in service cannot tell that a session is over. Not a fault of ours, so apply goes on; look at
    how each one ends and write that into `ends_otherwise`."""
    from authentik.providers.oauth2.models import OAuth2Provider
    chat, out = (profile['chat'] or {}).get('client_id'), []
    providers = list(OAuth2Provider.objects.all())
    if chat and chat not in [p.client_id for p in providers]:
        out.append('chat: no application has this client_id')
    for provider in providers:
        if not provider.logout_uri and provider.client_id != chat and provider.client_id not in profile['ends_otherwise']:
            out.append(f'{provider.name} ({provider.client_id}): no logout address; a browser signed in there may stay so')
    return out


def _policy_cache_seconds():
    from authentik.lib.config import CONFIG
    return CONFIG.get_int('cache.timeout_policies')


def _login_binding_ok(profile, binding):
    from authentik.policies.models import PolicyBinding
    policy = _policies(profile)['login']
    return bool(policy) and not binding.evaluate_on_plan and binding.re_evaluate_policies and binding.policy_engine_mode == 'all' and [
        (b.policy_id, b.enabled, b.negate, b.failure_result) for b in PolicyBinding.objects.filter(target=binding)] == [(policy.pk, True, False, False)]


def _flow_binding_ok(policy, flow):
    from authentik.policies.models import PolicyBinding
    return bool(policy) and [(b.enabled, b.negate, b.failure_result) for b in PolicyBinding.objects.filter(target=flow, policy=policy)] == [(True, True, True)]


def plan(profile):
    profile = checked(profile)
    problems, changes = _look(profile)
    return {'problems': problems, 'changes': changes, 'stay_signed_in': _keeps_its_own_session(profile)}


def check(profile):
    """[] when everything is in place. Run it after every change of a flow, a provider or authentik's version."""
    profile = checked(profile)
    problems, changes = _look(profile)
    return problems + changes + _keeps_its_own_session(profile)


# ---------- changing it ----------

def apply(profile, receipt_path):
    from django.db import transaction
    from authentik.core.models import Application
    from authentik.flows.models import FlowStageBinding
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.stages.deny.models import DenyStage
    p = checked(profile)
    n = names(p)
    receipt = Path(receipt_path)
    problems, todo = _look(p)
    if problems:
        raise RuntimeError('; '.join(problems))
    if receipt.exists():                      # a rerun keeps the first before-state
        said = json.loads(receipt.read_text(encoding='utf-8'))
        if (said['for'], said['name']) != (p['expect_base_url'], p['name']):
            raise RuntimeError('the receipt was written for another sign-in service')
        modes = said['modes']
    else:
        said, modes = {'for': p['expect_base_url'], 'name': p['name']}, {}
        receipt.touch(mode=0o600)
    for flow in _authorization_flows():
        modes.setdefault(flow.slug, flow.policy_engine_mode)
    receipt.write_text(json.dumps({**said, 'modes': modes}, indent=2) + '\n', encoding='utf-8')
    with transaction.atomic():
        policies = {kind: ExpressionPolicy.objects.update_or_create(name=n[kind], defaults={
            'expression': expression(p, kind), 'execution_logging': False})[0] for kind in CALLS}
        stage, _ = DenyStage.objects.update_or_create(name=n['stage'], defaults={'deny_message': TEXTS['desktop']})
        flows = {b.target.pk for b in _login_bindings()}
        for stale in FlowStageBinding.objects.filter(stage=stage).exclude(target__in=flows):
            stale.delete()
        for login in _login_bindings():
            ours = FlowStageBinding.objects.filter(target=login.target, stage=stage).first()
            if _in_place(p, login, ours):
                continue
            order = _place(login, ours)
            if ours is not None:
                ours.delete()                 # its policy bindings go with it
            binding = FlowStageBinding.objects.create(target=login.target, stage=stage, order=order, evaluate_on_plan=False,
                                                      re_evaluate_policies=True, policy_engine_mode='all')
            # An error lets pass: the policy itself refuses a marked person when something breaks, and nobody else.
            PolicyBinding.objects.create(target=binding, policy=policies['login'], order=0, enabled=True, negate=False, failure_result=False)
        for flow in _authorization_flows():
            if flow.policy_engine_mode != 'all':
                flow.policy_engine_mode = 'all'
                flow.save(update_fields=['policy_engine_mode'])
            if not _flow_binding_ok(policies['application'], flow):
                PolicyBinding.objects.filter(target=flow, policy=policies['application']).delete()
                last = PolicyBinding.objects.filter(target=flow).order_by('-order').first()
                # Negated: "refused" is true, so an empty or broken answer lets pass, as failure_result does.
                PolicyBinding.objects.create(target=flow, policy=policies['application'], order=last.order + 1 if last else 0,
                                             enabled=True, negate=True, failure_result=True)
        app, _ = Application.objects.update_or_create(slug=n['app'], defaults={
            'name': 'Browser block: the ERP\'s calls', 'provider': None, 'meta_launch_url': '', 'policy_engine_mode': 'all'})
        PolicyBinding.objects.filter(target=app).delete()
        PolicyBinding.objects.create(target=app, policy=policies['command'], order=0, enabled=True, negate=False, failure_result=False)
        _forget_plans()
        left = sum(_look(p), [])
        if left:
            raise RuntimeError('not in place, nothing was changed: ' + '; '.join(left))
    _forget_plans()
    return todo


def _forget_plans():
    """authentik keeps planned flows: without this the old plan, without the refusal, would be used until it runs out."""
    from django.core.cache import cache
    keys = cache.keys('goauthentik.io/flows/planner/*') if hasattr(cache, 'keys') else []
    if keys:
        cache.delete_many(keys)


def rollback(receipt_path):
    from django.db import transaction
    from authentik.core.models import Application
    from authentik.flows.models import FlowStageBinding
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.stages.deny.models import DenyStage
    said = json.loads(Path(receipt_path).read_text(encoding='utf-8'))
    if os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') != said['for'].rstrip('/'):
        raise RuntimeError('the receipt was written for another sign-in service')
    n = names(said)
    with transaction.atomic():
        for name in marked():
            unmark(name)
        for app in Application.objects.filter(slug=n['app']):
            app.delete()
        for stage in DenyStage.objects.filter(name=n['stage']):
            for binding in FlowStageBinding.objects.filter(stage=stage):
                binding.delete()
            stage.delete()
        for flow in _authorization_flows():
            others = PolicyBinding.objects.filter(target=flow).exclude(policy__name=n['application'])
            if not others.exists() and said['modes'].get(flow.slug, flow.policy_engine_mode) != flow.policy_engine_mode:
                flow.policy_engine_mode = said['modes'][flow.slug]
                flow.save(update_fields=['policy_engine_mode'])
        for kind in CALLS:
            for policy in ExpressionPolicy.objects.filter(name=n[kind]):
                policy.delete()               # its bindings go with it
    _forget_plans()
    return 'rolled back'


# ---------- the way back, from the server ----------

def marked():
    from authentik.core.models import User
    return sorted(u.username for u in User.objects.all() if (u.attributes or {}).get(ATTRIBUTE))


def _switch(active):
    from authentik.policies.expression.models import ExpressionPolicy
    done = 0
    for policy in ExpressionPolicy.objects.all():
        if policy.expression.startswith(HEAD):
            text = policy.expression.replace(f'\nACTIVE = {not active!r}\n', f'\nACTIVE = {active!r}\n', 1)
            if text != policy.expression:
                policy.expression = text
                policy.save(update_fields=['expression'])
            done += 1
    return done


def off():
    """Nobody is stopped any more, at once. The marks stay, and the ERP's switch cannot undo it: only on_again() (or apply)."""
    if not _switch(False):
        return 'there is no browser block on this sign-in service'
    return 'the browser block is off at the sign-in service'


def on_again():
    if not _switch(True):
        return 'there is no browser block on this sign-in service'
    return 'the browser block works again'


def _change(username, change):
    from django.db import transaction
    from authentik.core.models import User
    with transaction.atomic():
        user = User.objects.select_for_update().get(username=username)
        attributes = dict(user.attributes or {})
        change(attributes)
        user.attributes = attributes
        user.save(update_fields=['attributes'])


def let_in(username, hours=4):
    import time
    if not 0 < hours <= 24:
        raise ValueError('a pass can last 24 hours at most')
    until = int(time.time() + hours * 3600)

    def change(attributes):
        if attributes.get(ATTRIBUTE):
            mark = attributes[ATTRIBUTE] if isinstance(attributes[ATTRIBUTE], dict) else {}
            attributes[ATTRIBUTE] = {**mark, 'until': until, 'by': 'server', 'reason': 'From the command line',
                                     'ended': False, 'chat': False}
    _change(username, change)
    return f'{username} may use any browser for {hours} hours'


def unmark(username):
    _change(username, lambda attributes: attributes.pop(ATTRIBUTE, None))
    return f'{username} is not marked any more'
