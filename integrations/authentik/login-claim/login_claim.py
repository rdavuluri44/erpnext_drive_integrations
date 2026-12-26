"""The ERP's ID token says when this very sign-in used a passkey: `"unformat_login": "passkey"` (P198).

Why: authentik 2026.8.7 puts `mfa` into `amr` for a passkey given after a user name, the same word as for a code, so the
ERP cannot tell them apart. A Windows client's approval is renewed only after a passkey sign-in, so it needs to know.

Two more claims of the same session, each on its own (P198, the phone's sign-out and the browser block):
`"unformat_session": "<uuid>"`: the name under which this sign-in service lists the session (not its key), so the ERP can
end exactly this one; `"unformat_gate": true`: the login came through the thin clients' gate node (`gate_addresses`);
`"unformat_desktop_gate": true`: through the Windows clients' own gate (`desktop_gate_addresses`), which is never the same.

Run inside `ak shell` on an existing authentik. Load this file, then call one of:

    plan(profile)                  # what would change; changes nothing
    apply(profile, receipt_path)   # writes the before-state receipt first, then changes
    check(profile)                 # [] when the live state matches the profile
    rollback(receipt_path)         # puts the providers and the mapping back as the receipt holds them

The profile (private: it holds the deployment's names; no secrets):

    {"expect_base_url": "<this sign-in service's own address>",
     "providers": ["<the ERP's OAuth2 provider>"],
     "login_flows": ["<slug of the ordinary passkey sign-in flow>"],
     "gate_addresses": ["10.0.1.250"],   # optional: the gate node's fixed address, as thinclient-only/ has it
     "desktop_gate_addresses": ["10.0.1.251"],   # optional: the Windows clients' gate, as browser-block/ has it
     "reviewed_mappings": {}}      # optional, see conflicts()

It adds one scope mapping, for the scope `openid`, to the named providers and touches nothing else: no flow, policy, key
or person. Which passkeys may sign in stays the sign-in flow's own rule. Written with AI assistance (Claude).
"""
import hashlib
import ipaddress
import json
import os
import re
from pathlib import Path

CLAIM = 'unformat_login'
CLAIMS = (CLAIM, 'unformat_session', 'unformat_gate', 'unformat_desktop_gate')
MAPPING = 'unformat-login-claim'
SCOPE = 'openid'      # every OpenID sign-in asks for it
SLUG = re.compile(r'[a-z0-9][a-z0-9_-]{0,99}')

# What the mapping runs, at each token. It reads authentik's own login event of the token's session (events/signals.py:
# made by the server at the login, kept in the server's session), never anything a browser, an application or a person's
# attributes say. An event keeps a device as {app, model_name, pk, name} (events/utils.py model_to_dict): the kind is
# app and model_name; `name` is the person's own text and is never read. Anything not certain gives no claim:
#   a code, a static token, SMS, mail or Duo     mfa_devices holds another kind of device
#   a password (also with a passkey after it)    auth_method is `password`
#   a remembered second step (last_auth_threshold)  authentik skips the step before it writes anything down: the event has
#                                                 no auth_method and no mfa_devices, or only what an earlier step wrote
#   a recovery link                              no flow, so no auth_method
#   a recovery, invitation or enrolment flow     its login was not in one of the named sign-in flows
#   a smart card, another sign-in source, an outpost's own login, a switch of user, two different passkeys
RULE = r'''
def login_way(event, user_pk, flows):
    """The pk of the one passkey this login used, or None."""
    import re
    context = getattr(event, "context", None)
    person = getattr(event, "user", None)
    if getattr(event, "action", None) != "login" or not isinstance(context, dict) or not isinstance(person, dict):
        return None
    if user_pk is None or str(person.get("pk")) != str(user_pk) or person.get("on_behalf_of"):
        return None
    if any(context.get(key) for key in ("source", "outpost", "is_user_switch")):
        return None
    if context.get("auth_method") not in ("auth_mfa", "auth_webauthn_pwl"):
        return None
    where = context.get("http_request")
    path = where.get("path") if isinstance(where, dict) else None
    found = re.search(r"/api/v3/flows/executor/([^/]+)/\Z", path) if isinstance(path, str) else None
    if not found or found.group(1) not in flows:
        return None
    args = context.get("auth_method_args")
    if not isinstance(args, dict) or "certificate" in args or not isinstance(args.get("mfa_devices", []), list):
        return None
    devices = list(args.get("mfa_devices", [])) + ([args["device"]] if "device" in args else [])
    keys = set()
    for device in devices:
        if not isinstance(device, dict) or device.get("pk") in (None, "") \
                or device.get("app") != "authentik_stages_authenticator_webauthn" or device.get("model_name") != "webauthndevice":
            return None
        keys.add(device["pk"])
    return keys.pop() if len(keys) == 1 else None


def login_claim(token, flows):
    """{"unformat_login": "passkey"}, or nothing; never an error, so the token's other claims are never at risk."""
    try:
        from authentik.events.signals import get_login_event
        from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
        session, user = getattr(token, "session", None), getattr(token, "user", None)
        key = login_way(get_login_event(session), user.pk, flows) if session and user else None
        if key is not None and WebAuthnDevice.objects.filter(pk=key, user=user, confirmed=True).exists():
            return {"unformat_login": "passkey"}
    except Exception:
        pass
    return {}


def session_claims(token, gates, desktop_gates=()):
    """Which session this is, and through which gate its login (this person's, by the server's own event) came, if any."""
    out = {}
    try:
        from authentik.events.signals import get_login_event
        session, user = getattr(token, "session", None), getattr(token, "user", None)
        if session and user:
            out["unformat_session"] = str(session.uuid)
            event = get_login_event(session) if gates or desktop_gates else None
            person = getattr(event, "user", None)
            if getattr(event, "action", None) == "login" and isinstance(person, dict) and str(person.get("pk")) == str(user.pk):
                address = str(getattr(event, "client_ip", None))
                if address in gates:
                    out["unformat_gate"] = True
                elif address in desktop_gates:
                    out["unformat_desktop_gate"] = True
    except Exception:
        pass
    return out
'''


def expression(flows, gates=(), desktop_gates=()):
    return (f'# Made by integrations/authentik/login-claim/login_claim.py; do not edit here.{RULE}\n\n'
            f'return {{**session_claims(token, {tuple(sorted(gates))!r}, {tuple(sorted(desktop_gates))!r}), **login_claim(token, {tuple(sorted(flows))!r})}}\n')


def _expression(p):
    return expression(p['login_flows'], p['gate_addresses'], p['desktop_gate_addresses'])


def checked(profile):
    """The profile, or ValueError naming every problem."""
    problems = []
    p = dict(profile)
    if not isinstance(p.get('expect_base_url'), str) or not p['expect_base_url'].startswith('https://'):
        problems.append('expect_base_url: the https address of the sign-in service this profile is for')
    for key, form in (('providers', None), ('login_flows', SLUG)):
        value = p.get(key)
        if not isinstance(value, list) or not value or not all(
                isinstance(v, str) and v and (form is None or form.fullmatch(v)) for v in value):
            problems.append(f'{key}: at least one name')
    for key in ('gate_addresses', 'desktop_gate_addresses'):
        p.setdefault(key, [])
        try:
            p[key] = [str(ipaddress.ip_address(a)) for a in p[key]]
        except (TypeError, ValueError):
            problems.append(f'{key}: single addresses, no networks')
            p[key] = []
    if set(p['gate_addresses']) & set(p['desktop_gate_addresses']):
        problems.append('desktop_gate_addresses: never a thin clients\' gate')
    p.setdefault('reviewed_mappings', {})
    if not isinstance(p['reviewed_mappings'], dict):
        problems.append('reviewed_mappings: mapping name to the SHA-256 of its expression')
    if problems:
        raise ValueError('; '.join(problems))
    return p


# authentik merges the claims of a provider's mappings into one: of two that give the same name, the later one wins. So no
# other mapping of these providers may give ours: neither by its name, nor by passing on a whole set of attributes (a
# person's or a group's), where the name could be one of them. What only takes single attributes by name is no problem.
SPREADS = re.compile(r'\*\*|\.update\(|group_attributes|\.attributes\b(?!\s*(\.get\(|\[))|setattr|\bexec\(|\beval\(')


def conflicts(mappings, reviewed=()):
    """The other mappings that could give our claim, each with why. mappings: (name, expression). One that is flagged only for
    passing on attributes and was read and found harmless goes into the profile's reviewed_mappings with its SHA-256."""
    out = []
    for name, text in mappings:
        text = text or ''
        code = re.sub(r'(?m)^\s*#.*$', '', text)
        harmless = dict(reviewed).get(name) == hashlib.sha256(text.encode('utf-8')).hexdigest()
        named = any(claim in text for claim in CLAIMS)
        if name != MAPPING and (named or (SPREADS.search(code) and not harmless)):
            out.append(f'{name} (names it)' if named else
                       f"{name} (passes on attributes or runs code; read it; harmless: reviewed_mappings "
                       f"{hashlib.sha256(text.encode('utf-8')).hexdigest()})")
    return sorted(out)


def _state(profile):
    """(providers, mapping or None), after every check that must hold before anything is changed."""
    from authentik.flows.models import Flow
    from authentik.providers.oauth2.models import OAuth2Provider, ScopeMapping
    problems = []
    if os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') != profile['expect_base_url'].rstrip('/'):
        problems.append('this authentik is not the one the profile names (expect_base_url)')
    providers = []
    for name in profile['providers']:
        found = list(OAuth2Provider.objects.filter(name=name))
        if len(found) != 1:
            problems.append(f'no OAuth2 provider with the name {name!r}')
            continue
        provider = found[0]
        providers.append(provider)
        if not provider.include_claims_in_id_token:
            problems.append(f'{name!r} does not put claims into its ID token')
        bad = conflicts([(m.name, m.expression) for m in ScopeMapping.objects.filter(provider=provider)],
                        profile['reviewed_mappings'])
        if bad:
            problems.append(f'other mappings of {name!r} could give {CLAIM}: ' + ', '.join(bad))
    for slug in profile['login_flows']:
        flow = Flow.objects.filter(slug=slug).first()
        if flow is None or flow.designation != 'authentication':
            problems.append(f'{slug!r} is not a sign-in flow')
    if problems:
        raise ValueError('; '.join(problems))
    return providers, ScopeMapping.objects.filter(name=MAPPING).first()


def plan(profile):
    """The changes apply would make, as plain lines; [] when there is nothing to do."""
    from authentik.providers.oauth2.models import OAuth2Provider
    p = checked(profile)
    providers, mapping = _state(p)
    out = []
    if mapping is None:
        out.append(f'make the scope mapping {MAPPING}')
    elif (mapping.expression, mapping.scope_name, mapping.description) != (_expression(p), SCOPE, ''):
        out.append(f'renew the scope mapping {MAPPING}')
    with_it = set() if mapping is None else {
        x.pk for x in OAuth2Provider.objects.filter(property_mappings__name=MAPPING)}
    out += [f'give it to {x.name!r}' for x in providers if x.pk not in with_it]
    if with_it - {x.pk for x in providers}:
        out.append('take it from providers the profile does not name')
    return out


def check(profile):
    """[] when the live state matches the profile; ValueError when something would let the claim be wrong."""
    return plan(profile)


def snapshot():
    from authentik.providers.oauth2.models import OAuth2Provider, ScopeMapping
    mapping = ScopeMapping.objects.filter(name=MAPPING).first()
    return {'mapping': None if mapping is None else {'expression': mapping.expression, 'scope_name': mapping.scope_name,
                                                     'description': mapping.description},
            'providers': sorted(x.name for x in OAuth2Provider.objects.filter(property_mappings__name=MAPPING))}


def _give(mapping, names):
    from authentik.providers.oauth2.models import OAuth2Provider
    for provider in OAuth2Provider.objects.filter(property_mappings__name=MAPPING):
        if provider.name not in names:
            provider.property_mappings.remove(mapping)
    for provider in OAuth2Provider.objects.filter(name__in=list(names)):
        provider.property_mappings.add(mapping)


def apply(profile, receipt_path):
    from django.db import transaction
    from authentik.providers.oauth2.models import ScopeMapping
    p = checked(profile)
    todo = plan(profile)
    receipt = Path(receipt_path)
    if not receipt.exists():                      # a rerun keeps the original before-state
        receipt.touch(mode=0o600)
        receipt.write_text(json.dumps({'for': p['expect_base_url'], 'before': snapshot()}, indent=2) + '\n', encoding='utf-8')
    elif json.loads(receipt.read_text(encoding='utf-8'))['for'] != p['expect_base_url']:
        raise RuntimeError('the receipt was written for another sign-in service')
    with transaction.atomic():
        mapping, _ = ScopeMapping.objects.update_or_create(name=MAPPING, defaults={
            'scope_name': SCOPE, 'description': '', 'expression': _expression(p)})
        _give(mapping, p['providers'])
    return todo


def rollback(receipt_path):
    from django.db import transaction
    from authentik.providers.oauth2.models import ScopeMapping
    said = json.loads(Path(receipt_path).read_text(encoding='utf-8'))
    if os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') != said['for'].rstrip('/'):
        raise RuntimeError('the receipt was written for another sign-in service')
    before = said['before']
    with transaction.atomic():
        mapping = ScopeMapping.objects.filter(name=MAPPING).first()
        if before['mapping'] is None:
            if mapping is not None:
                _give(mapping, [])
                mapping.delete()
        else:
            mapping, _ = ScopeMapping.objects.update_or_create(name=MAPPING, defaults=before['mapping'])
            _give(mapping, before['providers'])
    return 'rolled back'
