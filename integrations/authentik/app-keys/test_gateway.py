"""Whether a program that sends a name and an app password passes authentik's own gateway, before and after the app-keys rule
(P82, P173). Only on a throwaway authentik of the release we run; `.github/workflows/full-rights-real.yml` runs it:

    PART = "seed"   makes a person with an app password and a gateway application that reads the Authorization header
    PART = "on"     after a restart: the gateway lets the program in (so that "off" proves something)
    PART = "off"    after `test_apply.py`, whose full apply turns the setting off, and a restart: what it does then

The gateway is authentik's embedded one, asked over HTTP as a proxy asks it. Written with AI assistance (Claude).
"""
import base64
import os
import time
from pathlib import Path

import requests

from authentik.core.models import Application, Token, TokenIntents, User
from authentik.flows.models import Flow
from authentik.outposts.apps import MANAGED_OUTPOST
from authentik.outposts.models import Outpost
from authentik.providers.oauth2.models import ScopeMapping
from authentik.providers.proxy.models import ProxyProvider

if os.environ.get("APP_KEYS_THROWAWAY") != "yes":
    raise SystemExit("only on a throwaway authentik: APP_KEYS_THROWAWAY=yes")

PART = globals().get("PART", "seed")
HOST, NAME = "gateway.example.com", "gateway-program@staff.example"


def seed():
    flow = Flow.objects.create(slug="gateway-to-app", name="g", title="x", designation="authorization")
    person = User(username=NAME, email=NAME, name=NAME, type="internal")
    person.set_unusable_password()
    person.save()
    Token.objects.create(identifier="gateway-program", user=person, intent=TokenIntents.INTENT_APP_PASSWORD, expiring=False)
    provider = ProxyProvider.objects.create(name="trial-gateway", authorization_flow=flow, mode="forward_single",
                                            external_host="https://" + HOST, intercept_header_auth=True)
    provider.set_oauth_defaults()
    provider.save()
    for scope, expression in (
            ("openid", "return {}"), ("email", 'return {"email": request.user.email, "email_verified": True}'),
            ("profile", 'return {"name": request.user.name, "preferred_username": request.user.username, "groups": []}'),
            ("ak_proxy", 'return {"ak_proxy": {"user_attributes": {}, "is_superuser": False}}')):
        mapping, _ = ScopeMapping.objects.get_or_create(name="trial " + scope, defaults={"scope_name": scope, "expression": expression})
        provider.property_mappings.add(mapping)
    Application.objects.create(slug="trial-gateway", name="trial-gateway", provider=provider)
    outpost = Outpost.objects.get(managed=MANAGED_OUTPOST)
    outpost.config = type(outpost.config)(**{**outpost.config.__dict__, "authentik_host": "http://localhost:9000"})
    outpost.save()
    outpost.providers.add(provider)
    return True


def asks(name, word):
    """What a proxy in front of the application asks for one request of the program."""
    header = "Basic " + base64.b64encode(f"{name}:{word}".encode()).decode()
    answer = requests.get("http://localhost:9000/outpost.goauthentik.io/auth/traefik", timeout=20, allow_redirects=False, headers={
        "Host": HOST, "Authorization": header, "X-Forwarded-Proto": "https", "X-Forwarded-Host": HOST, "X-Forwarded-Uri": "/"})
    return answer.status_code, answer.headers.get("X-authentik-username")


def somebody_new(name):
    """A person the gateway has never seen, so nothing it remembers can answer for it."""
    person = User(username=name, email=name, name=name, type="internal")
    person.set_unusable_password()
    person.save()
    return Token.objects.create(identifier="gateway-" + name.partition("@")[0], user=person,
                                intent=TokenIntents.INTENT_APP_PASSWORD, expiring=False).key


if PART == "seed":
    good = seed()
else:
    provider = ProxyProvider.objects.get(name="trial-gateway")
    word, got = Token.objects.get(identifier="gateway-program").key, None
    for _ in range(24):         # the gateway fetches its applications by itself after the start
        got = asks(NAME, word)
        if got[0] in (200, 302, 401, 403):
            break
        time.sleep(5)
    new = PART + "@staff.example"
    print("FACT  reads the header:", provider.intercept_header_auth, "| grants:", sorted(provider.grant_types), "| a name and app password:", got,
          "| of a person it never saw:", asks(new, somebody_new(new)), "| a wrong one:", asks(NAME, "made-up"))
    good = got[0] in (200, 302, 401, 403) and provider.intercept_header_auth is (PART == "on")
    if PART == "off":           # only here, to see whether it would close: no apply of ours does this
        ProxyProvider.objects.filter(pk=provider.pk).update(grant_types=["authorization_code"])
        new = "nogrants@staff.example"
        print("FACT  with the grants for a name and password taken away: a person it never saw:", asks(new, somebody_new(new)))
print("NATIVE_OK" if good else "NATIVE_FAILED", PART)
