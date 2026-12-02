"""The app-keys gates inside a real authentik (P82). Run through `ak shell` by configure_app_keys.sh native-test.

Everything happens in one database transaction that is rolled back at the end: a throwaway person, flow, invitation,
passkeys and groups, and the policies rendered with a fake root that exists only in this run (never in a profile).
Prints one line per check, "T PASS ..." or "T FAIL ...", and "T DONE <passed>/<total>".
"""
import base64
import os
from datetime import timedelta

from django.db import transaction
from django.test import RequestFactory
from django.utils.timezone import now

from authentik.core.models import Group, User
from authentik.events.models import Event
from authentik.flows.models import Flow
from authentik.flows.planner import FlowPlan
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.types import PolicyRequest
from authentik.stages.authenticator_static.models import StaticDevice
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
from authentik.stages.invitation.models import Invitation

SOURCE = base64.b64decode(os.environ["APP_KEYS_SOURCE_B64"]).decode("utf-8")
LIB, TV = {}, {}
exec(compile(SOURCE, "app_keys.py", "exec"), LIB)
exec(compile(base64.b64decode(os.environ["APP_KEYS_TESTVECTORS_B64"]).decode("utf-8"), "testvectors.py", "exec"), TV)
PREFIX = "app-keys-native-test"
RESULTS = []


class Rollback(Exception):
    pass


def check(name, condition, code=None):
    """`code`: the refusal reason the gate must have recorded, so a refusal by a crash does not count as a pass."""
    if code is not None:
        last = Event.objects.filter(action="custom_app_keys").order_by("-created").first()
        found = (last.context or {}).get("code") if last else None
        condition = condition and found == code
        name += f" ({found})"
    RESULTS.append(bool(condition))
    print("T", "PASS" if condition else "FAIL", name)


chain = TV["Chain"]()
RAW = {"signing_digests": [TV["DEBUG_DIGEST"]], "attestation_roots": [chain.root_pem], "revocation": "off",
       "apple_group": PREFIX + "-apple", "invitation_issuer_group": PREFIX + "-issuers",
       "enrollment_flow": PREFIX + "-flow", "user_groups": [PREFIX + "-staff"]}
POLICIES = {gate: ExpressionPolicy(name=f"{PREFIX}-{gate}", expression=LIB["render_policy"](SOURCE, RAW, gate))
            for gate in ("signin", "setup", "invitation", "enrolled")}
HTTP = RequestFactory().get("/", secure=True, HTTP_HOST=TV["RP_ID"])


def run(gate, user, context):
    plan = FlowPlan(flow_pk="0" * 32)
    plan.context.update(context)
    request = PolicyRequest(user)
    request.set_http_request(HTTP)
    request.context["flow_plan"] = plan
    request.context.update(plan.context)
    return POLICIES[gate].passes(request).passing, plan.context


def b64(data):
    return TV["b64url"](data)


def app_device(user, facts, **extra):
    return WebAuthnDevice.objects.create(
        user=user, name="WebAuthn Device", public_key=b64(facts["public_key_cose"]),
        credential_id=b64(facts["credential_id"]), sign_count=0, rp_id=TV["RP_ID"], aaguid=TV["APP_AAGUID"],
        attestation_certificate_pem=facts["leaf_pem"], attestation_certificate_fingerprint="test", **extra)


def enroll(user, *, fmt="android-key", chain_to_use=None):
    challenge = os.urandom(32)
    obj, client_data, facts = (chain_to_use or chain).attest(challenge, fmt=fmt)
    device = app_device(user, facts)
    ok, _ = run("enrolled", user, {
        "pending_user": user, "app_keys_user": user.pk, "app_keys_request": "REQ-NATIVE",
        LIB["CHALLENGE_KEY"]: challenge,
        "prompt_data": {LIB["PROMPT_ATTESTATION"]: b64(obj), LIB["PROMPT_CLIENT_DATA"]: b64(client_data)}})
    return ok, device


def signin(user, devices):
    return run("signin", user, {"pending_user": user, "auth_method_args": {"mfa_devices": devices}})[0]


try:
    with transaction.atomic():
        admin = next(u for u in User.objects.filter(is_active=True).order_by("pk") if u.is_superuser)
        staff = Group.objects.create(name=PREFIX + "-staff")
        apple = Group.objects.create(name=PREFIX + "-apple")
        user = User.objects.create(username=PREFIX + "@example.test", email=PREFIX + "@example.test",
                                   name="App keys native test", path="qa/" + PREFIX, type="internal")
        user.groups.add(staff)
        flow = Flow.objects.create(slug=PREFIX + "-flow", name=PREFIX, title=PREFIX, designation="enrollment")
        data = {"username": user.username, "email": user.email, "erp_signup_request": "REQ-NATIVE"}

        def invite(**changes):
            fields = {"name": PREFIX, "flow": flow, "single_use": True, "expiring": True,
                      "expires": now() + timedelta(hours=1), "fixed_data": dict(data), "created_by": admin}
            fields.update(changes)
            item = Invitation.objects.create(**fields)
            ok, ctx = run("invitation", None, {"invitation": item, "invitation_in_effect": True})
            item.delete()
            return ok, ctx

        ok, ctx = invite()
        check("invitation: an administrator's invitation binds the named person", ok and ctx.get("pending_user") == user)
        check("invitation: extra fields are refused", not invite(fixed_data=dict(data, groups=["x"]))[0], "invitation-fields")
        check("invitation: another flow is refused", not invite(flow=None)[0], "invitation-flow")
        check("invitation: a reusable link is refused", not invite(single_use=False)[0], "invitation-not-single-use")
        check("invitation: an expired one is refused", not invite(expires=now() - timedelta(minutes=1))[0],
              "invitation-expired")
        check("invitation: longer than allowed is refused", not invite(expires=now() + timedelta(hours=30))[0],
              "invitation-too-long")
        nobody = User.objects.create(username=PREFIX + "-issuer", email="issuer@example.test", type="internal")
        check("invitation: an issuer outside the group is refused", not invite(created_by=nobody)[0], "invitation-issuer")
        nobody.groups.add(Group.objects.create(name=PREFIX + "-issuers"))
        check("invitation: an issuer in the issuer group is accepted", invite(created_by=nobody)[0])
        boss_group = Group.objects.create(name=PREFIX + "-admins", is_superuser=True)
        boss = User.objects.create(username=PREFIX + "-boss@example.test", email=PREFIX + "-boss@example.test",
                                   name="App keys native admin", path="qa/" + PREFIX, type="internal")
        boss.groups.add(boss_group, staff)
        boss_data = {"username": boss.username, "email": boss.email, "erp_signup_request": "REQ-NATIVE"}
        check("invitation: an issuer cannot invite an administrator",
              not invite(created_by=nobody, fixed_data=boss_data)[0], "user-protected")
        check("invitation: an administrator can invite an administrator", invite(fixed_data=boss_data)[0])
        check("invitation: a person outside the user groups is refused",
              (user.groups.remove(staff) or True) and not invite()[0], "user-not-allowed")
        user.groups.add(staff)

        ok, first = enroll(user)
        user.refresh_from_db()
        check("enrolled: a genuine app attestation is accepted and recorded",
              ok and str(first.pk) in user.attributes.get("app_keys", {}))
        check("sign-in: the enrolled app key signs in", signin(user, [first]))
        stray = app_device(user, TV["Chain"]().attest(os.urandom(32))[2], last_used=now())
        ok, second = enroll(user)
        check("enrolled: a replacement phone's key is accepted", ok)
        check("enrolled: every other key with the app's AAGUID is removed too",
              not WebAuthnDevice.objects.filter(pk=stray.pk).exists())
        check("enrolled: the previous phone key is removed", not WebAuthnDevice.objects.filter(pk=first.pk).exists())
        user.refresh_from_db()
        check("enrolled: only the new key's record remains", list(user.attributes["app_keys"]) == [str(second.pk)])
        ok, forged = enroll(user, fmt="packed")
        check("enrolled: a packed attestation is refused and its key deleted",
              not ok and not WebAuthnDevice.objects.filter(pk=forged.pk).exists(), "format")
        ok, stranger = enroll(user, chain_to_use=TV["Chain"]())
        check("enrolled: a self-made chain is refused and its key deleted",
              not ok and not WebAuthnDevice.objects.filter(pk=stranger.pk).exists(), "untrusted-root")
        check("enrolled: the accepted key survives a refused attempt", WebAuthnDevice.objects.filter(pk=second.pk).exists())

        other = TV["Chain"]().attest(os.urandom(32))[2]
        unrecorded = app_device(user, other, last_used=now())
        check("sign-in: an app-AAGUID key made outside the app's flow is refused", not signin(user, [unrecorded]), "not-enrolled")
        google = WebAuthnDevice.objects.create(user=user, name="g", public_key="x", credential_id=PREFIX + "-g",
                                               rp_id=TV["RP_ID"], aaguid="ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4",
                                               last_used=now())
        check("sign-in: a Google Password Manager key is refused", not signin(user, [google]), "provider-refused")
        check("sign-in: a good key plus a refused one is refused", not signin(user, [second, google]), "provider-refused")
        mac = WebAuthnDevice.objects.create(user=user, name="a", public_key="x", credential_id=PREFIX + "-a",
                                            rp_id=TV["RP_ID"], aaguid="fbfc3007-154e-4ecc-8c0b-6e020557d7bd",
                                            last_used=now())
        check("sign-in: Apple Passwords outside the Apple group is refused", not signin(user, [mac]), "apple-not-in-group")
        user.groups.add(apple)
        check("sign-in: Apple Passwords in the Apple group signs in", signin(user, [mac]))
        static = StaticDevice.objects.create(user=user, name="codes")
        check("sign-in: codes only are refused", not signin(user, [static]), "no-passkey")
        check("sign-in: no passkey at all is refused", not signin(user, []), "no-passkey")

        new_google = WebAuthnDevice.objects.create(user=user, name="g2", public_key="x", credential_id=PREFIX + "-g2",
                                                   rp_id=TV["RP_ID"], aaguid="ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4")
        ok, _ = run("setup", user, {"pending_user": user})
        check("setup: a new Google key is refused and deleted",
              not ok and not WebAuthnDevice.objects.filter(pk=new_google.pk).exists(), "provider-refused")
        new_apple = WebAuthnDevice.objects.create(user=user, name="a2", public_key="x", credential_id=PREFIX + "-a2",
                                                  rp_id=TV["RP_ID"], aaguid="dd4ec289-e01d-41c9-bb89-70fa845d4bf2")
        ok, _ = run("setup", user, {"pending_user": user})
        check("setup: a new Apple key of a group member stays",
              ok and WebAuthnDevice.objects.filter(pk=new_apple.pk).exists())

        user.refresh_from_db()
        records = user.attributes["app_keys"]
        records[str(second.pk)]["request"] = "CHANGED"
        user.attributes = dict(user.attributes, app_keys=records)
        user.save(update_fields=["attributes"])
        check("sign-in: a changed record is refused", not signin(user, [second]), "record-tampered")
        raise Rollback
except Rollback:
    pass
print("T DONE", f"{sum(RESULTS)}/{len(RESULTS)}")
print("T ROLLED-BACK", not User.objects.filter(username=PREFIX + "@example.test").exists())
