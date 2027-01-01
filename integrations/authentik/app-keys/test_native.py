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

from authentik.core.models import Application, AuthenticatedSession, Group, Session, User
from authentik.core.sessions import SessionStore
from authentik.events.signals import SESSION_LOGIN_EVENT
from authentik.events.models import Event
from authentik.flows.models import Flow
from authentik.flows.planner import FlowPlan
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.types import PolicyRequest
from authentik.providers.oauth2.id_token import IDToken
from authentik.providers.oauth2.models import AccessToken, OAuth2Provider, RefreshToken, ScopeMapping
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
       "enrollment_flow": PREFIX + "-flow", "user_groups": [PREFIX + "-staff"],
       "tablet_flow": PREFIX + "-tablet", "tablet_issuer_group": PREFIX + "-tablet-issuers", "counter_route": "parity"}
OFF = dict(RAW, counter_route="off")
SIGNIN_OFF = ExpressionPolicy(name=f"{PREFIX}-signin-off", expression=LIB["render_policy"](SOURCE, OFF, "signin"))
POLICIES = {gate: ExpressionPolicy(name=f"{PREFIX}-{gate}", expression=LIB["render_policy"](SOURCE, RAW, gate))
            for gate in ("signin", "setup", "invitation", "enrolled", "suspended", "session", "authorize", "command",
                         "handle")}
CLAIM = ScopeMapping(name=f"{PREFIX}-claim", scope_name="openid", expression=LIB["render_policy"](SOURCE, RAW, "claim"))
HTTP = RequestFactory().get("/", secure=True, HTTP_HOST=TV["RP_ID"])
FLOWS = {}


def run(gate, user, context, flow=None, http=None):
    plan = FlowPlan(flow_pk=(FLOWS.get(flow) or FLOWS.get("phone")).pk.hex if FLOWS else "0" * 32)
    plan.context.update(context)
    request = PolicyRequest(user)
    request.set_http_request(http or HTTP)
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


def enroll(user, *, fmt="android-key", chain_to_use=None, kind="phone", purpose="enrol"):
    challenge = os.urandom(32)
    obj, client_data, facts = (chain_to_use or chain).attest(challenge, fmt=fmt)
    device = app_device(user, facts)
    ok, _ = run("enrolled", user, {
        "pending_user": user, "app_keys_user": user.pk, "app_keys_request": "REQ-NATIVE",
        "app_keys_kind": kind, "app_keys_purpose": purpose, "app_keys_reason": "native test" if kind == "tablet" else None,
        LIB["CHALLENGE_KEY"]: challenge,
        "prompt_data": {LIB["PROMPT_ATTESTATION"]: b64(obj), LIB["PROMPT_CLIENT_DATA"]: b64(client_data)}},
        flow=kind)
    return ok, device


def signin(user, devices):
    return run("signin", user, {"pending_user": user, "auth_method_args": {"mfa_devices": devices}})[0]


def signin_class(user, device, count, stored=None, policy=None):
    """A sign-in whose assertion signed `count` (the device object the passkey step keeps in the plan), while the
    database may already hold `stored` (a later sign-in of the same key): (passed, the device class it recorded)."""
    WebAuthnDevice.objects.filter(pk=device.pk).update(sign_count=count if stored is None else stored)
    verified = WebAuthnDevice.objects.get(pk=device.pk)
    verified.sign_count = count
    if policy is not None:
        POLICIES["signin-off"] = policy
    ok, ctx = run("signin-off" if policy is not None else "signin", user,
                  {"pending_user": user, "auth_method_args": {"mfa_devices": [verified]}})
    return ok, (ctx.get("auth_method_args") or {}).get(LIB["DEVICE_CLAIM"])


def handle(user, device, user_handle, method="post", component="ak-stage-authenticator-validate"):
    """The passkey step's own policy on one request of that step: the app's answer with `user_handle`."""
    http = getattr(RequestFactory(), method)("/api/v3/flows/executor/x/", secure=True, HTTP_HOST=TV["RP_ID"])
    response = {"clientDataJSON": "x", "authenticatorData": "x", "signature": "x"}
    if user_handle is not ...:
        response["userHandle"] = user_handle
    http.data = {"component": component, "webauthn": {"id": device.credential_id, "rawId": device.credential_id,
                                                      "type": "public-key", "response": response}}
    return run("handle", user, {"pending_user": user}, http=http)[0]


def make_session(user, device_class, limited=True, pks=()):
    """A signed-in session as authentik makes it, with the login event that the claim and the slot read."""
    store = SessionStore(last_ip="192.0.2.1", last_user_agent="native-test")
    args = {LIB["DEVICE_CLAIM"]: device_class, LIB["DEVICE_PKS"]: list(pks)} if device_class else {}
    store[SESSION_LOGIN_EVENT] = Event.new("login", auth_method_args=args)
    if limited:
        store[LIB["SECOND_DEVICE_MARK"]] = LIB["login_id"](store[SESSION_LOGIN_EVENT])
    store.save()
    return AuthenticatedSession.objects.create(session=Session.objects.get(session_key=store.session_key), user=user)


def authorize(user, http, flow=True):
    """The authorize policy as the planner of an authorization flow runs it (the flow as the request's object)."""
    request = PolicyRequest(user)
    request.set_http_request(http)
    if flow:
        request.obj = Flow.objects.filter(designation="authorization").first()
    result = POLICIES["authorize"].passes(request)
    return result.passing, list(result.messages)


COMMAND_APP = Application(slug=LIB["command_app_slug"](LIB["settings_from"](RAW)), name="native")


def command(target, caller, path=None, header="Bearer made-up", policy=None, **context):
    """The ERP's call as authentik's access check runs it: the caller is the request's user and the policy's user,
    the application is the request's object, the call is in the query string, the token in the header (authentik itself
    checked it; `test_apply.py` has the same over HTTP)."""
    query = dict(context, person=str(target.pk))
    http = RequestFactory().get(path or f"/api/v3/core/applications/{COMMAND_APP.slug}/check_access/", query,
                                secure=True, HTTP_HOST=TV["RP_ID"],
                                **({} if header is None else {"HTTP_AUTHORIZATION": header}))
    http.user = caller
    request = PolicyRequest(caller)
    request.set_http_request(http)
    request.obj = COMMAND_APP
    result = (policy or POLICIES["command"]).passes(request)
    return result.passing, list(result.messages)


def through_the_pipe(policy):
    """Run a policy the way a flow does (PolicyProcess.run in this process, its result sent through a pipe before it
    is read): True if it finishes; a result over the pipe's buffer would block for ever (AUTHENTIK-31)."""
    import threading
    from multiprocessing import Pipe
    from authentik.policies.models import PolicyBinding
    from authentik.policies.process import PolicyProcess
    ours, theirs = Pipe(False)
    request = PolicyRequest(User.objects.filter(is_active=True).first())
    request.set_http_request(HTTP)
    worker = threading.Thread(target=PolicyProcess(PolicyBinding(policy=policy, timeout=30), request, theirs).run,
                              daemon=True)
    worker.start()
    worker.join(15)
    return not worker.is_alive() and ours.poll(1) and ours.recv() is not None


for name, policy in POLICIES.items():
    check(f"pipe: the {name} policy's result passes authentik's pipe (no hang)", through_the_pipe(policy))


try:
    with transaction.atomic():
        admin = next(u for u in User.objects.filter(is_active=True).order_by("pk") if u.is_superuser)
        staff = Group.objects.create(name=PREFIX + "-staff")
        apple = Group.objects.create(name=PREFIX + "-apple")
        user = User.objects.create(username=PREFIX + "@example.test", email=PREFIX + "@example.test",
                                   name="App keys native test", path="qa/" + PREFIX, type="internal")
        user.groups.add(staff)
        flow = Flow.objects.create(slug=PREFIX + "-flow", name=PREFIX, title=PREFIX, designation="enrollment")
        tablet_flow = Flow.objects.create(slug=PREFIX + "-tablet", name=PREFIX + "-tablet", title=PREFIX,
                                          designation="enrollment")
        FLOWS.update(phone=flow, tablet=tablet_flow)
        data = {"username": user.username, "email": user.email, "erp_signup_request": "REQ-NATIVE"}

        def invite(in_flow="phone", **changes):
            fields = {"name": PREFIX, "flow": flow, "single_use": True, "expiring": True,
                      "expires": now() + timedelta(hours=1), "fixed_data": dict(data), "created_by": admin}
            fields.update(changes)
            item = Invitation.objects.create(**fields)
            ok, ctx = run("invitation", None, {"invitation": item, "invitation_in_effect": True}, flow=in_flow)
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
        # Nobody holds full rights in daily work: the invitation is made in an approved window, and the account is off
        # again when the phone opens it (integrations/authentik/full-rights).
        window, _ = User.objects.get_or_create(username=LIB["FULL_RIGHTS"], defaults={"type": "internal"})
        window.groups.add(boss_group)
        User.objects.filter(pk=window.pk).update(is_active=False)
        window = User.objects.get(pk=window.pk)
        check("invitation: one made in a window of full rights counts after the window has ended",
              invite(created_by=window, fixed_data=boss_data)[0])
        ended = User.objects.create(username=PREFIX + "-left", type="internal", is_active=False)
        ended.groups.add(boss_group)
        check("invitation: one of another switched-off administrator does not",
              not invite(created_by=ended, fixed_data=boss_data)[0], "invitation-issuer")
        boss_group.is_superuser = False
        boss_group.save()
        daily = Group.objects.get_or_create(name=LIB["ADMIN_GROUP"])[0]
        keeper = User.objects.create(username=PREFIX + "-keeper", email="keeper@example.test", type="internal")
        keeper.groups.add(daily, staff)
        if not daily.is_superuser:
            check("invitation: an administrator without full rights now cannot make one",
                  not invite(created_by=keeper, fixed_data=boss_data)[0], "invitation-issuer")
        keeper_data = dict(boss_data, username=keeper.username, email=keeper.email)
        check("invitation: an administrator without full rights now is protected all the same",
              not invite(created_by=nobody, fixed_data=keeper_data)[0], "user-protected")
        boss_group.is_superuser = True
        boss_group.save()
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

        # --- P173: device classes, the tablet slot, one second device, suspension, the ERP's calls, the claim ---
        person = User.objects.create(username=PREFIX + "-p@example.test", email=PREFIX + "-p@example.test",
                                     name="App keys native person", path="qa/" + PREFIX, type="internal")
        person.groups.add(staff)
        pdata = {"username": person.username, "email": person.email}
        tablet_data = dict(pdata, erp_tablet_request="TAB-NATIVE", tablet_reason="executive, case by case")
        ok, _ = invite("tablet", flow=tablet_flow, fixed_data=tablet_data)
        check("tablet invitation: refused before the person has a phone key", not ok, "no-phone-key")
        ok, _ = invite("phone", fixed_data=dict(pdata, erp_signup_request="REKEY-0", rekey=True))
        check("re-key invitation: refused for a person with no earlier enrolled key", not ok, "no-earlier-key")
        ok, phone = enroll(person)
        person.refresh_from_db()
        check("enrolled: a phone key is recorded as kind phone",
              ok and person.attributes["app_keys"][str(phone.pk)]["kind"] == "phone")
        record = person.attributes["app_keys"][str(phone.pk)]
        check("enrolled: the record carries the public key for the ERP (COSE and SPKI)",
              record.get("public_key_cose") == phone.public_key and bool(record.get("public_key_spki")))
        ok, ctx = invite("tablet", flow=tablet_flow, fixed_data=tablet_data)
        check("tablet invitation: an administrator's tablet invitation binds the person",
              ok and ctx.get("app_keys_kind") == "tablet" and ctx.get("app_keys_reason") == "executive, case by case")
        check("tablet invitation: a phone-flow invitation is not taken in the tablet flow",
              not invite("tablet", fixed_data=dict(pdata, erp_signup_request="R"))[0], "invitation-flow")
        check("tablet invitation: tablet fields in the phone flow are refused",
              not invite("phone", fixed_data=tablet_data)[0], "invitation-fields")
        check("tablet invitation: the phone issuers' group may not issue tablet keys",
              not invite("tablet", flow=tablet_flow, fixed_data=tablet_data, created_by=nobody)[0], "invitation-issuer")
        tablet_issuer = User.objects.create(username=PREFIX + "-tissuer", email="tissuer@example.test", type="internal")
        tablet_issuer.groups.add(Group.objects.create(name=PREFIX + "-tablet-issuers"))
        check("tablet invitation: the tablet issuers' group may",
              invite("tablet", flow=tablet_flow, fixed_data=tablet_data, created_by=tablet_issuer)[0])
        ok, ctx = invite("phone", fixed_data=dict(pdata, erp_signup_request="REKEY-NATIVE", rekey=True))
        check("re-key invitation: accepted in the phone flow with rekey true",
              ok and ctx.get("app_keys_purpose") == "rekey" and ctx.get("app_keys_request") == "REKEY-NATIVE")
        check("re-key invitation: rekey must be the value true",
              not invite("phone", fixed_data=dict(pdata, erp_signup_request="K", rekey="true"))[0],
              "invitation-fields")

        ok, tablet = enroll(person, kind="tablet", purpose="tablet")
        person.refresh_from_db()
        records = person.attributes["app_keys"]
        check("enrolled: a tablet key is recorded as kind tablet and the phone key stays",
              ok and records[str(tablet.pk)]["kind"] == "tablet" and str(phone.pk) in records
              and WebAuthnDevice.objects.filter(pk=phone.pk).exists())
        ok, tablet2 = enroll(person, kind="tablet", purpose="tablet")
        check("enrolled: a second tablet replaces the first (one tablet slot)",
              ok and not WebAuthnDevice.objects.filter(pk=tablet.pk).exists()
              and WebAuthnDevice.objects.filter(pk=phone.pk).exists())
        old_phone_session = make_session(person, "phone", pks=[phone.pk])
        old_phone_qr = make_session(person, "qr", pks=[phone.pk])
        tablet_session = make_session(person, "tablet", pks=[tablet2.pk])
        ok, phone2 = enroll(person, purpose="rekey")
        left = set(AuthenticatedSession.objects.filter(user=person).values_list("session_id", flat=True))
        check("enrolled: a re-key signs out every session the old phone key made, and leaves the tablet's",
              ok and old_phone_session.session_id not in left and old_phone_qr.session_id not in left
              and tablet_session.session_id in left)
        tablet_session.delete()
        person.refresh_from_db()
        check("enrolled: a re-key replaces the phone key and keeps the tablet",
              ok and not WebAuthnDevice.objects.filter(pk=phone.pk).exists()
              and WebAuthnDevice.objects.filter(pk=tablet2.pk).exists()
              and person.attributes["app_keys"][str(phone2.pk)].get("purpose") == "rekey")

        check("sign-in: the phone key in the app (odd counter) is class phone", signin_class(person, phone2, 1) == (True, "phone"))
        check("sign-in: the phone key for a computer (even counter) is class qr", signin_class(person, phone2, 2) == (True, "qr"))
        check("sign-in: a counter still at 0 counts as qr, never phone", signin_class(person, phone2, 0) == (True, "qr"))
        check("sign-in: the tablet key on its tablet (odd) is class tablet", signin_class(person, tablet2, 3) == (True, "tablet"))
        ok, _ = signin_class(person, tablet2, 4)
        check("sign-in: the tablet key never signs in a computer by QR", not ok, "tablet-not-for-qr")
        right = TV["b64url"](person.uid.encode())
        check("handle: the app's answer with the person's user id passes", handle(person, phone2, right))
        check("handle: showing the step (no answer yet) passes", handle(person, phone2, None, method="get"))
        check("handle: an answer without userHandle passes", handle(person, phone2, ...))
        check("handle: a null userHandle passes (authentik's own page sends null)", handle(person, phone2, None))
        check("handle: an empty userHandle passes", handle(person, phone2, ""))
        check("handle: a userHandle that is not a string is refused", not handle(person, phone2, 5), "user-handle")
        check("handle: another person's user id is refused", not handle(person, phone2, TV["b64url"](b"someone-else")),
              "user-handle")
        check("handle: a handle that is not base64url is refused", not handle(person, phone2, "!!!"), "user-handle")
        apple_key = WebAuthnDevice.objects.create(user=person, name="a3", public_key="x", credential_id=PREFIX + "-a3",
                                                  rp_id=TV["RP_ID"], aaguid="fbfc3007-154e-4ecc-8c0b-6e020557d7bd")
        check("handle: an Apple key keeps whatever Apple sends", handle(person, apple_key, None))
        apple_key.delete()
        check("sign-in: the class is this assertion's counter, not a later one the database already holds",
              signin_class(person, phone2, 10, stored=11) == (True, "qr"))
        check("sign-in: until the app's counter rule is confirmed (counter_route off) the phone key is qr",
              signin_class(person, phone2, 13, policy=SIGNIN_OFF) == (True, "qr"))
        ok, _ = signin_class(person, tablet2, 15, policy=SIGNIN_OFF)
        check("sign-in: until then a tablet key is refused", not ok, "counter-route-off")
        ok, _ = invite("phone", fixed_data=dict(pdata, erp_signup_request="AGAIN"))
        check("invitation: a first enrolment for a person with a phone key is refused (re-key only)", not ok,
              "already-enrolled")

        phone_session = make_session(person, "phone")
        qr_old = make_session(person, "qr")
        tablet_old = make_session(person, "tablet")
        outside = make_session(person, None)
        store = SessionStore(last_ip="192.0.2.2", last_user_agent="native-test")
        store.set_expiry(timedelta(days=14))
        store[SESSION_LOGIN_EVENT] = Event.new("login", auth_method_args={LIB["DEVICE_CLAIM"]: "qr"})
        store.save()
        current = AuthenticatedSession.objects.create(session=Session.objects.get(session_key=store.session_key),
                                                      user=person)
        http = RequestFactory().get("/", secure=True, HTTP_HOST=TV["RP_ID"])
        http.session, http.user = store, person
        ok, _ = run("session", person, {"pending_user": person, "auth_method_args": {LIB["DEVICE_CLAIM"]: "qr"}},
                    http=http)
        left = set(AuthenticatedSession.objects.filter(user=person).values_list("session_id", flat=True))
        check("session: a login that opens nothing (a computer's lock, unlocked by QR) ends nothing",
              ok and {s.session_id for s in (qr_old, tablet_old, phone_session, outside, current)} <= left)
        check("session: the new second device ends within 4 hours",
              store.get_expiry_date() <= now() + timedelta(hours=LIB["SECOND_DEVICE_HOURS"], minutes=1))
        ok, _ = run("session", person, {"pending_user": person, "auth_method_args": {LIB["DEVICE_CLAIM"]: "phone"}},
                    http=http)
        check("session: a phone sign-in ends nothing", ok and AuthenticatedSession.objects.filter(user=person).count() == 5)
        # The desk behind the lock goes on: it has its place and may open another application.
        desk = SessionStore(session_key=qr_old.session_id)
        desk.load()
        desk[LIB["SLOT_MARK"]] = LIB["login_id"](desk[SESSION_LOGIN_EVENT])
        desk.save()
        desk_http = RequestFactory().get("/", secure=True, HTTP_HOST=TV["RP_ID"])
        desk_http.session, desk_http.user = desk, person
        ok, _ = authorize(person, desk_http)
        left = set(AuthenticatedSession.objects.filter(user=person).values_list("session_id", flat=True))
        check("authorize: the sign-in behind the lock opens the next application, and ends nothing",
              ok and {qr_old.session_id, current.session_id} <= left)
        # Whoever opens an application with such a login is a new computer: the other one ends, so nobody has two.
        ok, _ = authorize(person, http)
        left = set(AuthenticatedSession.objects.filter(user=person).values_list("session_id", flat=True))
        check("authorize: a new QR sign-in that opens an application ends the previous QR and tablet sign-ins",
              ok and qr_old.session_id not in left and tablet_old.session_id not in left)
        check("authorize: the phone's sign-in and a sign-in outside the rule stay",
              phone_session.session_id in left and outside.session_id in left and current.session_id in left)
        # The same person signs in again in this browser, which was still signed in: the session keeps its contents and
        # gets the new login's own end. The marks are of the login before.
        store[SESSION_LOGIN_EVENT] = Event.new("login", auth_method_args={LIB["DEVICE_CLAIM"]: "qr"})
        store.set_expiry(timedelta(days=14))
        store.save()
        beside = make_session(person, "qr")
        ok, _ = authorize(person, http)
        check("authorize: a new login in a browser still signed in gets its own 4 hours and takes the place again",
              ok and store.get_expiry_date() <= now() + timedelta(hours=LIB["SECOND_DEVICE_HOURS"])
              and not AuthenticatedSession.objects.filter(pk=beside.pk).exists())
        again = make_session(person, "qr")
        ok, _ = authorize(person, http)
        check("authorize: it takes the place once: the next application of the same sign-in ends nobody",
              ok and AuthenticatedSession.objects.filter(pk=again.pk).exists())
        again.delete()
        stranger_http = RequestFactory().get("/", secure=True, HTTP_HOST=TV["RP_ID"])
        stranger_http.session, stranger_http.user = SessionStore(), admin
        ok, _ = run("session", person, {"pending_user": person, "auth_method_args": {LIB["DEVICE_CLAIM"]: "qr"}},
                    http=stranger_http)
        check("session: a second-device sign-in that is not this person's session is refused", not ok, "no-session")

        token = type("Grant", (), {"session": phone_session, "user_id": person.pk})()
        check("claim: the phone session's tokens carry unformat_device phone",
              CLAIM.evaluate(user=person, request=None, token=token) == {"unformat_device": "phone"})
        token.session = outside
        check("claim: a session outside the rule carries no claim", CLAIM.evaluate(user=person, request=None, token=token) == {})
        token.session = None
        check("claim: a grant without a session carries no claim", CLAIM.evaluate(user=person, request=None, token=token) == {})
        unlimited = make_session(person, "qr", limited=False)
        token.session = unlimited
        check("claim: a second device whose sign-in was never limited carries no claim",
              CLAIM.evaluate(user=person, request=None, token=token) == {})
        store2 = SessionStore(session_key=unlimited.session_id)
        store2.load()
        store2.set_expiry(timedelta(days=14))
        store2.save()
        http2 = RequestFactory().get("/", secure=True, HTTP_HOST=TV["RP_ID"])
        http2.session, http2.user = store2, person
        ok, _ = authorize(person, http2, flow=False)
        check("authorize: a policy test without the flow as its object is refused", not ok, "not-a-flow")
        ok, _ = authorize(person, http2)
        store2 = SessionStore(session_key=unlimited.session_id)
        check("authorize: at an app's sign-in an unlimited second device is limited (4 hours, marked)",
              ok and store2.get(LIB["SECOND_DEVICE_MARK"]) == LIB["login_id"](store2[SESSION_LOGIN_EVENT])
              and store2.get_expiry_date() <= now() + timedelta(hours=LIB["SECOND_DEVICE_HOURS"], minutes=1)
              and not AuthenticatedSession.objects.filter(pk=current.pk).exists())
        check("claim: once limited it carries its class", CLAIM.evaluate(user=person, request=None, token=token)
              == {"unformat_device": "qr"})
        current = unlimited

        provider = OAuth2Provider.objects.create(
            name=PREFIX + "-provider", client_id=PREFIX, client_type="confidential", include_claims_in_id_token=True,
            authorization_flow=Flow.objects.filter(designation="authorization").first(),
            invalidation_flow=Flow.objects.filter(designation="invalidation").first())
        saved_claim = ScopeMapping.objects.create(name=PREFIX + "-claim", scope_name="openid", expression=CLAIM.expression)
        provider.property_mappings.add(saved_claim)
        grant = AccessToken.objects.create(provider=provider, user=person, auth_time=now(), _scope="openid",
                                           session=phone_session, expires=now() + timedelta(minutes=5), _id_token="{}")
        check("claim: the ID token authentik builds for the ERP carries unformat_device",
              IDToken.new(provider, grant, HTTP).to_dict().get("unformat_device") == "phone")
        qr_grant_session = make_session(person, "qr")
        kept = RefreshToken.objects.create(provider=provider, user=person, auth_time=now(), _scope="openid",
                                           session=qr_grant_session, expires=now() + timedelta(days=30), _id_token="{}")
        orphan = RefreshToken.objects.create(provider=provider, user=person, auth_time=now(), _scope="openid",
                                             session=None, expires=now() + timedelta(days=30), _id_token="{}")
        check("claim: a refresh token whose session has gone carries no claim",
              IDToken.new(provider, orphan, HTTP).to_dict().get("unformat_device") is None)

        erp = User.objects.create(username=PREFIX + "-erp", type="service_account")
        erp.groups.add(Group.objects.get(name=PREFIX + "-issuers"))
        outsider = User.objects.create(username=PREFIX + "-outsider", type="service_account")
        ok, messages = command(person, outsider, action="suspend", reason="absent")
        check("command: a caller outside the issuers' group is refused", not ok and messages == ["APP_KEYS_REFUSED caller"])
        ok, messages = command(person, erp, action="suspend")
        check("command: a suspension without a reason is refused", not ok and messages == ["APP_KEYS_REFUSED reason"])
        ok, messages = command(erp, erp, action="suspend", reason="x")
        check("command: a service account cannot be suspended", not ok, "user-not-allowed")
        ok, messages = command(person, erp, action="status")
        check("command: status shows the sessions by class", ok and '"phone": 1' in messages[0])
        ok, messages = command(person, erp, action="end_second_device_sessions", reason="network-mismatch")
        check("command: end_second_device_sessions ends the second devices, their refresh tokens, and keeps the phone",
              ok and '"sessions_ended": 2' in messages[0] and not RefreshToken.objects.filter(pk=kept.pk).exists()
              and AuthenticatedSession.objects.filter(pk=phone_session.pk).exists()
              and not AuthenticatedSession.objects.filter(pk=current.pk).exists())
        # P183, the kill switch: everything but the phone ends (an Apple sign-in and a session outside the rule
        # too), and the tablet is blocked until allow_tablet.
        apple_session, plain_session = make_session(person, "apple"), make_session(person, None)
        tablet_session = make_session(person, "tablet")
        ok, messages = command(person, erp, action="end_other_sessions", reason="kill-switch")
        person.refresh_from_db()
        check("command: end_other_sessions ends everything but the phone and blocks the tablet",
              ok and '"sessions_ended": ' in messages[0] and LIB["is_tablet_blocked"](person.attributes)
              # Only the phone's session is left: the three made here are gone, and so is every session an earlier
              # check left outside the rule (so the count is at least three, not exactly three).
              and list(AuthenticatedSession.objects.filter(user=person).values_list("pk", flat=True)) == [phone_session.pk]
              and AuthenticatedSession.objects.filter(pk=phone_session.pk).exists()
              and not AuthenticatedSession.objects.filter(
                  pk__in=[apple_session.pk, plain_session.pk, tablet_session.pk]).exists())
        ok, messages = command(person, erp, action="allow_tablet", reason="seen by the admin")
        person.refresh_from_db()
        check("command: allow_tablet lifts the tablet block",
              ok and '"was_blocked": true' in messages[0] and not LIB["is_tablet_blocked"](person.attributes))
        ok, messages = command(person, erp, action="suspend", reason="on leave and active")
        person.refresh_from_db()
        check("command: suspend records the suspension and ends every session",
              ok and LIB["is_suspended"](person.attributes) and not AuthenticatedSession.objects.filter(user=person).exists())
        ok, _ = run("suspended", person, {"pending_user": person})
        check("suspended: a suspended person's sign-in is refused", not ok, "suspended")
        phone_store = SessionStore(last_ip="192.0.2.3", last_user_agent="native-test")
        phone_store.save()
        AuthenticatedSession.objects.create(session=Session.objects.get(session_key=phone_store.session_key),
                                            user=person)
        http3 = RequestFactory().get("/", secure=True, HTTP_HOST=TV["RP_ID"])
        http3.session, http3.user = phone_store, person
        ok, messages = authorize(person, http3)
        check("authorize: every app's sign-in is refused for a suspended person, with APP_KEY_SUSPENDED",
              not ok and messages and messages[0].startswith("APP_KEY_SUSPENDED"), "suspended")
        check("suspended: the key itself still passes the key rule (the suspension gate refuses)",
              signin_class(person, phone2, 7)[0])
        ok, _ = invite("phone", fixed_data=dict(pdata, erp_signup_request="REKEY-2", rekey=True))
        check("suspended: no invitation for a suspended person", not ok, "user-suspended")
        ok, messages = command(boss, erp, action="suspend", reason="x")
        check("command: the ERP cannot suspend an administrator", not ok, "user-protected")
        for name, caller, header in (
                ("an administrator's browser", admin, None), ("an administrator with an empty token", admin, "Bearer "),
                ("an administrator's own token", admin, "Bearer made-up"), ("the ERP's account in a browser", erp, None),
                ("the ERP's account with an empty token", erp, "Bearer "), ("another kind of header", erp, "Basic bWFkZTp1cA=="),
                ("a person in the callers' group", nobody, "Bearer made-up")):
            ok, messages = command(person, caller, header=header, action="lift_suspension", reason="x")
            person.refresh_from_db()
            check(f"command: only the ERP's service account may call, not {name}",
                  not ok and messages == ["APP_KEYS_REFUSED caller"] and LIB["is_suspended"](person.attributes))
        erp.groups.add(daily)
        ok, messages = command(person, erp, action="lift_suspension", reason="x")
        check("command: nor a service account that is an administrator", not ok and messages == ["APP_KEYS_REFUSED caller"])
        erp.groups.remove(daily)
        # The same calls with that one line taken out: they get through, so the checks above test that line.
        line = "caller_ok=_caller_ok(http, caller, settings)"
        assert SOURCE.count(line) == 1
        without = ExpressionPolicy(name=f"{PREFIX}-without", expression=LIB["render_policy"](
            SOURCE.replace(line, "caller_ok=True"), RAW, "command"))
        check("command: without that line the same calls pass", all(
            command(person, caller, header=header, policy=without, action="status")[0]
            for caller, header in ((admin, None), (admin, "Bearer "), (admin, "Bearer made-up"), (nobody, None))))
        ok, messages = command(person, erp, action="lift_suspension", reason="HR decided")
        person.refresh_from_db()
        check("command: lift_suspension restores the keys", ok and not LIB["is_suspended"](person.attributes)
              and run("suspended", person, {"pending_user": person})[0])
        ok, messages = command(person, erp, path="/api/v3/core/applications/", action="suspend", reason="x")
        check("command: any other evaluation of the application (a library listing) does nothing", not ok
              and messages == [] and not LIB["is_suspended"](User.objects.get(pk=person.pk).attributes))
        test_request = PolicyRequest(person)
        test_request.set_http_request(HTTP)
        test_request.context = {"pending_user": person.pk}
        check("flow gates: a policy test with a context of its own changes nothing",
              not POLICIES["setup"].passes(test_request).passing
              and not POLICIES["session"].passes(test_request).passing
              and not POLICIES["suspended"].passes(test_request).passing)
        raise Rollback
except Rollback:
    pass
print("T DONE", f"{sum(RESULTS)}/{len(RESULTS)}")
print("T ROLLED-BACK", not User.objects.filter(username=PREFIX + "@example.test").exists())
