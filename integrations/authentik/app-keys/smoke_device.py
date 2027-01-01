"""Throwaway accounts for smoke_flows.py (P82). Run through `ak shell` on a test sign-in service only.

SMOKE_MODE=setup     makes, all named app-keys-smoke-*: a person (in the first of the profile's user_groups, no
                     password) holding one passkey with SMOKE_AAGUID, SMOKE_CREDENTIAL_ID and SMOKE_PUBLIC_KEY (from
                     `smoke_flows.py key`); an issuing service account in the issuer group with a role that may only
                     create and view invitations and view flows; and its API token, valid one hour, written to
                     /tmp/app-keys-smoke-token (mode 600) and never printed; the role may also read people and
                     their passkeys, as the ERP's sign-up service does to see that a key was enrolled
SMOKE_MODE=teardown  deletes all of them, and the token file
SMOKE_MODE=lastcode  prints the gate and reason code of the smoke person's last two app-keys decisions, newest first
Needs APP_KEYS_PROFILE (the deployment's profile) to know the groups.
"""
import json
import os
from datetime import timedelta
from pathlib import Path

from django.utils.timezone import now

from authentik.core.models import Group, Token, TokenIntents, User
from authentik.rbac.models import Role
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice, WebAuthnDeviceType

PREFIX = "app-keys-smoke"
PROFILE = json.loads(os.environ["APP_KEYS_PROFILE"])["settings"]
TOKEN_FILE = Path("/tmp/app-keys-smoke-token")
if not os.environ.get("AUTHENTIK_WEB__BASE_URL", "").startswith("https://test"):
    raise SystemExit("SMOKE_ERROR only on a test sign-in service")


def teardown():
    User.objects.filter(username__in=[PREFIX + "@example.invalid", PREFIX + "-issuer"]).delete()
    Role.objects.filter(name=PREFIX + "-issuer").delete()
    TOKEN_FILE.unlink(missing_ok=True)
    print("SMOKE removed")


if os.environ["SMOKE_MODE"] == "teardown":
    teardown()
elif os.environ["SMOKE_MODE"] == "setup":
    teardown()
    group = Group.objects.get(name=(PROFILE.get("user_groups") or ["Workspace Users"])[0])
    person = User.objects.create(username=PREFIX + "@example.invalid", email=PREFIX + "@example.invalid",
                                 name="App keys smoke test", path="qa/" + PREFIX, type="internal")
    person.set_unusable_password()
    person.save()
    person.groups.add(group)
    aaguid = os.environ["SMOKE_AAGUID"]
    WebAuthnDevice.objects.create(user=person, name="smoke key", public_key=os.environ["SMOKE_PUBLIC_KEY"],
                                  credential_id=os.environ["SMOKE_CREDENTIAL_ID"], sign_count=0,
                                  rp_id=os.environ["AUTHENTIK_WEB__BASE_URL"].split("//")[1].split("/")[0],
                                  aaguid=aaguid, device_type=WebAuthnDeviceType.objects.filter(aaguid=aaguid).first(),
                                  last_used=now())
    issuer = User.objects.create(username=PREFIX + "-issuer", name="App keys smoke issuer", path="qa/" + PREFIX,
                                 type="service_account")
    issuer.set_unusable_password()
    issuer.save()
    issuer.groups.add(Group.objects.get(name=PROFILE.get("invitation_issuer_group", "App Key Invitation Issuers")))
    role = Role.objects.create(name=PREFIX + "-issuer")
    role.assign_perms(["authentik_stages_invitation.add_invitation", "authentik_stages_invitation.view_invitation",
                       "authentik_flows.view_flow", "authentik_stages_authenticator_webauthn.view_webauthndevice",
                       "authentik_core.view_user"])
    issuer.roles.add(role)
    token = Token.objects.create(identifier=PREFIX + "-issuer", user=issuer, intent=TokenIntents.INTENT_API,
                                 expiring=True, expires=now() + timedelta(hours=1),
                                 description="app-keys smoke test, one hour")
    TOKEN_FILE.write_text(token.key)
    TOKEN_FILE.chmod(0o600)
    print("SMOKE ready", person.username, "device", aaguid, "issuer", issuer.username)
    print("SMOKE uid", person.uid)
elif os.environ["SMOKE_MODE"] == "lastcode":
    from authentik.events.models import Event
    person = User.objects.filter(username=PREFIX + "@example.invalid").first()
    last = list(Event.objects.filter(action="custom_app_keys", user__pk=person.pk).order_by("-created")[:2])         if person else []
    print("SMOKE CODE", "; ".join(f"{(e.context or {}).get('gate')} {(e.context or {}).get('code')}" for e in last))
else:
    raise SystemExit("SMOKE_ERROR unknown mode")
