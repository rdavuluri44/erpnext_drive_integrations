"""Whether a program that sends a name and an app password passes authentik's own gateway, before and after the app-keys rule
(P82, P173). Only on a throwaway authentik of the release we run; `.github/workflows/full-rights-real.yml` runs it:

    PART = "seed"   makes a person with an app password and a gateway application that reads the Authorization header
    PART = "on"     after a restart: the gateway lets the program in (so that "off" proves something)
    PART = "off"    after `test_apply.py`, whose full apply turns the header off, and a restart: it does not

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


def asks(word):
    """What a proxy in front of the application asks for one request of the program."""
    header = "Basic " + base64.b64encode(f"{NAME}:{word}".encode()).decode()
    answer = requests.get("http://localhost:9000/outpost.goauthentik.io/auth/traefik", timeout=20, allow_redirects=False, headers={
        "Host": HOST, "Authorization": header, "X-Forwarded-Proto": "https", "X-Forwarded-Host": HOST, "X-Forwarded-Uri": "/"})
    return answer.status_code, answer.headers.get("X-authentik-username")


if PART == "seed":
    good = seed()
else:
    header_read = ProxyProvider.objects.get(name="trial-gateway").intercept_header_auth
    word = Token.objects.get(identifier="gateway-program").key
    wanted, got = (200, NAME) if PART == "on" else None, None
    for _ in range(24):         # the gateway fetches its applications by itself after the start
        got = asks(word)
        if got == wanted or (wanted is None and got[0] in (302, 401, 403)):
            break
        time.sleep(5)
    print("FACT  the gateway reads the header:", header_read, "| a program with name and app password:", got,
          "| with a wrong one:", asks("made-up"))
    good = header_read is (PART == "on") and (got == wanted if wanted else got[0] in (302, 401, 403) and not got[1])
print("NATIVE_OK" if good else "NATIVE_FAILED", PART)
