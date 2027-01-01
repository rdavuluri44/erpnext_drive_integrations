"""What `configure_app_keys.py` does to a REAL authentik of the release we run (P82, P173). Only on a throwaway one.

    APP_KEYS_THROWAWAY=yes OUTSIDE_READER_THROWAWAY=yes ak shell -c "exec(open('/app-keys/test_apply.py').read())"

A full apply, a second one, the check and the rollback; people's app passwords and API tokens; an outside reader (P414)
who signs in with the laptop's own passkey before and after; the flows of our other tools with and without their own
guard; and the ERP's calls over HTTP. `.github/workflows/full-rights-real.yml` runs it with the pinned image, next to
`test_native.py` (the gates themselves). It shows no phone and no browser. Written with AI assistance (Claude).
"""
import base64
import contextlib
import io
import json
import os
import tempfile
import time
from pathlib import Path

if os.environ.get("APP_KEYS_THROWAWAY") != "yes":
    raise SystemExit("only on a throwaway authentik: APP_KEYS_THROWAWAY=yes")

TOOL = Path(globals().get("APP_KEYS_DIR", "/app-keys"))
# The helpers of the outside readers' own test: a passkey in software, the walk through a flow, who is signed in.
helpers = Path("/outside-reader/test_native.py").read_text(encoding="utf-8").split("\ntry:\n    everything()")
assert len(helpers) == 2
exec(compile(helpers[0], "outside-reader/test_native.py", "exec"), globals())

from authentik.flows.models import FlowDesignation  # noqa: E402
from authentik.providers.proxy.models import ProxyProvider  # noqa: E402
from authentik.stages.deny.models import DenyStage  # noqa: E402

UNKNOWN = "00000000-0000-0000-0000-000000000000"
EXAMPLE = json.loads((TOOL / "app-keys.example.json").read_text(encoding="utf-8"))
APPLES = EXAMPLE["settings"]["apple_aaguids"]
ISSUERS = EXAMPLE["settings"]["invitation_issuer_group"]
GATE_SOURCE = (TOOL / "app_keys.py").read_text(encoding="utf-8")
PROFILE = dict(EXAMPLE, expect_base_url=BASE, device_claim_providers=["erp"], end_existing_sign_ins=False)
PROFILE["settings"] = dict(EXAMPLE["settings"], exempt_flows=dict(
    EXAMPLE["settings"]["exempt_flows"], **{"initial-setup": "authentik's own first start"}))


def tool(mode, profile=None, **more):
    """One run of the tool as the wrapper starts it: (its lines, its error or None)."""
    given = {"APP_KEYS_MODE": mode, "APP_KEYS_PROFILE": json.dumps(profile or PROFILE),
             "APP_KEYS_SOURCE_B64": base64.b64encode(GATE_SOURCE.encode()).decode(), **more}
    said, error = io.StringIO(), None
    with mock.patch.dict(os.environ, given), contextlib.redirect_stdout(said):
        try:
            exec(compile((TOOL / "configure_app_keys.py").read_text(encoding="utf-8"), "configure_app_keys.py", "exec"),
                 {"__name__": "configure_app_keys"})
        except SystemExit as stop:
            error = str(stop)
    return said.getvalue().splitlines(), error


def picture():
    """What a rollback must bring back, and what a refused apply must leave as it was."""
    return {
        "steps": sorted((b.target.slug, b.order, b.stage.name, b.re_evaluate_policies, b.policy_engine_mode)
                        for b in FlowStageBinding.objects.select_related("target", "stage")),
        "bindings": sorted((str(b.target_id), str(b.policy_id), str(b.group_id), b.order, b.enabled, b.negate,
                            b.failure_result) for b in PolicyBinding.objects.all()),
        "policies": sorted(ExpressionPolicy.objects.values_list("name", "expression")),
        "made": sorted((s.name, s.user_verification, s.resident_key_requirement,
                        str(sorted(str(t.aaguid) for t in s.device_type_restrictions.all())))
                       for s in AuthenticatorWebAuthnStage.objects.all()),
        "used": sorted((s.name, s.webauthn_user_verification, s.last_auth_threshold,
                        str(sorted(str(t.aaguid) for t in s.webauthn_allowed_device_types.all())))
                       for s in AuthenticatorValidateStage.objects.all()),
        "proxies": sorted(ProxyProvider.objects.values_list("name", "intercept_header_auth")),
        "applications": sorted(Application.objects.values_list("slug", flat=True)),
        "groups": sorted(Group.objects.values_list("name", flat=True)),
        "claims": sorted((p.name, str(sorted(m.name for m in p.property_mappings.all())))
                         for p in OAuth2Provider.objects.all()),
    }


def changed(one, two):
    return [name for name in one if one[name] != two[name]]


def types(stage_name):
    made = AuthenticatorWebAuthnStage.objects.filter(name=stage_name).first()
    if made is not None:
        return {str(t.aaguid) for t in made.device_type_restrictions.all()}
    return {str(t.aaguid) for t in AuthenticatorValidateStage.objects.get(
        name=stage_name).webauthn_allowed_device_types.all()}


def guarded(flow, order, policy, stage):
    """A deny step that stays unless the policy says yes, as our tools bind them."""
    step_ = FlowStageBinding.objects.create(target=flow, stage=stage, order=order, evaluate_on_plan=False,
                                            re_evaluate_policies=True, policy_engine_mode="all")
    return PolicyBinding.objects.create(target=step_, policy=policy, order=0, enabled=True, negate=True,
                                        failure_result=True, timeout=30)


def everything_here():
    for aaguid in {UNKNOWN, *APPLES, *module["ALLOWED_AAGUIDS"], *module["PHONE_AAGUIDS"], GOOGLE}:
        WebAuthnDeviceType.objects.get_or_create(aaguid=aaguid, defaults={"description": "test"})
    staff, readers = Group.objects.create(name="Trial staff"), Group.objects.create(name="Trial reader callers")
    issuers, _ = Group.objects.get_or_create(name=ISSUERS)
    bosses = Group.objects.create(name="Trial bosses", is_superuser=True)
    plain, boss = person("plain@staff.example", staff), person("boss@staff.example", bosses)
    erp, reader_erp = (person("erp@staff.example", issuers, kind="service_account"),
                       person("erp-readers@staff.example", readers, kind="service_account"))
    keys = {}
    for user in (plain, boss, erp, reader_erp):
        for intent in (TokenIntents.INTENT_API, TokenIntents.INTENT_APP_PASSWORD):
            token = Token.objects.create(identifier=f"trial-{user.username}-{intent}".replace("@", "-").replace(".", "-"),
                                         user=user, intent=intent, expiring=False)
            keys[user.username, str(intent)] = token.key
    api = str(TokenIntents.INTENT_API)
    kept = lambda: set(keys.values()) <= set(Token.objects.values_list("key", flat=True))

    # ---------- a sign-in service as it is before the rule ----------
    everybody = WebAuthnDeviceType.objects.filter(aaguid=GOOGLE)
    ordinary = Flow.objects.create(slug="ordinary", name="ordinary", title="x", designation="authentication")
    use = AuthenticatorValidateStage.objects.create(name="ordinary-use", device_classes=["webauthn"],
                                                    not_configured_action="deny")
    use.webauthn_allowed_device_types.set(everybody)
    ask = IdentificationStage.objects.create(name="ask", user_fields=["username", "email"], pretend_user_exists=True)
    login = UserLoginStage.objects.create(name="ordinary-login")
    for order, stage in ((10, ask), (20, use), (100, login)):
        FlowStageBinding.objects.create(target=ordinary, stage=stage, order=order)
    add = Flow.objects.create(slug="add-passkey", name="add-passkey", title="x", designation="stage_configuration",
                              authentication="require_authenticated")
    make = AuthenticatorWebAuthnStage.objects.create(name="ordinary-make", max_attempts=9)
    make.device_type_restrictions.set(everybody)
    FlowStageBinding.objects.create(target=add, stage=make, order=10)
    to_app = Flow.objects.create(slug="to-app", name="to-app", title="x", designation=FlowDesignation.AUTHORIZATION)
    for slug in ("erp", "mail"):
        provider = OAuth2Provider.objects.create(
            name=slug, client_id=slug, authorization_flow=to_app,
            grant_types=["authorization_code"] + ["refresh_token"] * (slug == "mail"),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "https://x.example.com/back")])
        PolicyBinding.objects.create(target=Application.objects.create(slug=slug, name=slug, provider=provider),
                                     group=staff, order=0)
    gateway = ProxyProvider.objects.create(name="trial-proxy", authorization_flow=to_app, mode="forward_single",
                                           external_host="https://proxy.example.com", intercept_header_auth=True)
    gateway.set_oauth_defaults()
    gateway.save()
    Application.objects.create(slug="trial-proxy", name="trial-proxy", provider=gateway)
    program = OAuth2Provider.objects.create(name="trial-program", client_id="trial-program", authorization_flow=to_app,
                                            grant_types=["authorization_code", "client_credentials", "password"])
    Application.objects.create(slug="trial-program", name="trial-program", provider=program)
    for scope, expression in (("openid", "return {}"),
                              ("profile", 'return {"preferred_username": request.user.username}')):
        mapping, _ = ScopeMapping.objects.get_or_create(name="trial " + scope,
                                                        defaults={"scope_name": scope, "expression": expression})
        gateway.property_mappings.add(mapping)
        program.property_mappings.add(mapping)

    # ---------- an outside reader, by their own tool ----------
    signer = Ed25519PrivateKey.generate()
    public = signer.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    theirs = {"expect_base_url": BASE, "site": "erp.example.com", "public_key": base64.b64encode(public).decode(),
              "caller_group": readers.name, "staff_groups": [staff.name], "erp_clients": ["erp"],
              "applications": ["erp"], "signin_flow": "ordinary", "gate_addresses": [GATE]}
    at = [0]

    def reader_call(action):
        at[0], now = max(at[0] + 1, int(time.time() * 1000)), int(time.time())
        said = json.dumps({"action": action, "user": MEENA, "starts": now, "ends": now + 14 * DAY, "case": CASE,
                           "again": False, "ways": ["laptop"], "at": at[0]}, separators=(",", ":"))
        proof = signer.sign(json.dumps(["unformat-outside-1", "erp.example.com", said], separators=(",", ":")).encode())
        answer = Client().get("/api/v3/core/applications/outside-reader-commands/check_access/",
                              HTTP_AUTHORIZATION="Bearer " + keys[reader_erp.username, api],
                              HTTP_X_UNFORMAT_OUTSIDE=base64.b64encode(said.encode()).decode() + "."
                              + base64.b64encode(proof).decode())
        return answer.status_code == 200 and answer.json().get("passing") is True

    problems = module["plan"](theirs)["problems"]
    check(problems == [], f"the outside readers' tool has no problem {problems or ''}")
    module["apply"](theirs, Path(tempfile.mkdtemp()) / "receipt.json")
    check(reader_call("admit") and reader_call("invite"), "an outside reader is let in and gets a link")
    laptop, google = Passkey(HELLO), Passkey(GOOGLE)
    link = Invitation.objects.get(name__startswith="outside-")
    browser = Client()
    said, _ = walk(browser, "outside-reader-passkey", key=laptop, query=f"itoken={link.pk}")
    check(who(browser) == MEENA, f"and makes the laptop's passkey {told(said)}")
    google.kept_for(plain)
    browser = Client()
    said, _ = walk(browser, "ordinary", plain.username, google)
    check(who(browser) == plain.username, f"one of the staff signs in the old way {told(said)}")
    reader_steps = ("outside-reader-make-passkey", "outside-reader-use-passkey", "outside-reader-make-phone-passkey",
                    "outside-reader-use-phone-passkey")
    reader_types = {name: types(name) for name in reader_steps}
    check(all(reader_types.values()), "the outside readers' steps have their own lists")

    # ---------- the phone's code on a computer, with and without its own guard ----------
    yes = {name: ExpressionPolicy.objects.create(name=name, expression="return True")
           for name in ("phone-signin-admit", "phone-signin-admit-unlock")}
    refused = DenyStage.objects.create(name="phone-signin-refused", deny_message="no")
    short = UserLoginStage.objects.create(name="phone-signin-unlock", session_duration="minutes=1")
    unlock = Flow.objects.create(slug="computer-unlock", name="u", title="x", designation="authentication")
    signin = Flow.objects.create(slug="computer-signin", name="s", title="x", designation="authentication")
    FlowStageBinding.objects.create(target=unlock, stage=short, order=100)
    FlowStageBinding.objects.create(target=signin, stage=login, order=100)
    guarded(signin, 50, yes["phone-signin-admit"], refused)

    def refuses(name, profile=None):
        was = picture()
        _, error = tool("apply", profile)
        check("computer-unlock (signs a person in without the check" in (error or "") and not changed(was, picture()),
              f"a full apply refuses and changes nothing: {name} {changed(was, picture()) or ''}")

    refuses("the unlock has no guard")
    listed = dict(PROFILE, settings=dict(PROFILE["settings"], exempt_flows=dict(
        PROFILE["settings"]["exempt_flows"], **{"computer-unlock": "trial"})))
    refuses("nor does a name on the exempt list help", listed)
    guard = guarded(unlock, 50, yes["phone-signin-admit-unlock"], refused)
    for name, fields in (("switched off", {"enabled": False}), ("not turned round", {"negate": False}),
                         ("an error lets through", {"failure_result": False}),
                         ("another tool's check", {"policy": yes["phone-signin-admit"]})):
        was = {field: getattr(guard, field) for field in fields}
        for field, value in fields.items():
            setattr(guard, field, value)
        guard.save()
        refuses("the guard is there but " + name)
        for field, value in was.items():
            setattr(guard, field, value)
        guard.save()
    extra = PolicyBinding.objects.create(target_id=guard.target_id, policy=ExpressionPolicy.objects.create(
        name="trial-second-rule", expression="return False"), order=1, enabled=True, timeout=30)
    refuses("a second rule stands beside the guard")
    extra.policy.delete()
    place = FlowStageBinding.objects.filter(policybindingmodel_ptr_id=guard.target_id)
    check(place.update(order=150) == 1, "the guard is moved behind the login")
    refuses("the guard stands after the login")
    place.update(order=50)
    own = PolicyBinding.objects.filter(policy__name="outside-reader-key")
    check(own.count() == 1, "the outside readers' guard stands once")
    own.update(enabled=False)
    _, error = tool("apply")
    check("outside-reader-signin (signs a person in without the check" in (error or ""),
          "a full apply refuses while the outside readers' own guard is off")
    own.update(enabled=True)
    before = picture()

    # ---------- the full apply ----------
    lines, error = tool("apply")
    check(error is None, f"with every guard in its place the full apply goes through {error or ''}")
    if error is not None:
        return
    receipt = next(line for line in lines if line.startswith("BEFORE"))[len("BEFORE"):]
    check(kept(), "every app password and API token is still there")
    check(types("ordinary-use") == types("ordinary-make") == {UNKNOWN, *APPLES}, "the staff's steps take our app and Apple")
    check({name: types(name) for name in reader_steps} == reader_types, "the outside readers' steps keep their lists")
    check(not ProxyProvider.objects.filter(intercept_header_auth=True).exists(), "no proxy reads the header any more")
    check(who(browser) == plain.username, "with end_existing_sign_ins off nobody is signed out")
    said, _ = walk(Client(), "ordinary", plain.username, google)
    newcomer = Client()
    walk(newcomer, "ordinary", plain.username, google)
    check(who(newcomer) is None, f"the old kind of passkey no longer signs the staff in {told(said)}")
    reader = Client()
    said, ended = walk(reader, "ordinary", MEENA, laptop)
    check(who(reader) == MEENA and ended == "outside-reader-signin",
          f"the outside reader signs in with the laptop's passkey as before {told(said)} {ended}")
    done, page = opens(reader, "erp")
    check(done, f"and opens the ERP {page[:120]}")
    check(not opens(reader, "mail")[0], "and nothing else")
    first = picture()
    _, error = tool("apply")
    check(error is None and not changed(first, picture()), f"a second apply changes nothing {changed(first, picture())}")
    check(kept(), "and no second apply deletes a token")

    # ---------- what the other tool still has to put in ----------
    lines, _ = tool("check")
    again = [line for line in lines if "AGAIN" in line]
    check(len(again) == 2 and any("computer-signin" in a and "app-keys-suspended missing, app-keys-session missing" in a
                                  for a in again)
          and any("computer-unlock" in a and a.endswith("app-keys-suspended missing") for a in again),
          f"check says whose tool runs again {again}")
    gate = {kind: (ExpressionPolicy.objects.get(name=f"app-keys-{kind}"), DenyStage.objects.get(name=f"app-keys-deny-{kind}"))
            for kind in ("suspended", "session")}
    guarded(signin, 60, *gate["suspended"])
    guarded(signin, 110, *gate["session"])
    guarded(unlock, 60, *gate["suspended"])
    with_gates = picture()
    lines, error = tool("apply")
    check(error is None and not changed(with_gates, picture()) and not [line for line in lines if "AGAIN" in line],
          f"with our gates copied in there is nothing to say, and an apply leaves them {error or ''}")
    wrong = guarded(unlock, 110, *gate["session"])
    lines, _ = tool("check")
    check(any("computer-unlock" in line and "app-keys-session too much" in line for line in lines),
          "the session gate in the unlock is named as too much")
    wrong.target.delete()

    # ---------- the ERP's calls, over HTTP ----------
    way_in = Flow.objects.create(slug="trial-open", name="o", title="x", designation="authentication")
    FlowStageBinding.objects.create(target=way_in, stage=ask, order=10)
    FlowStageBinding.objects.create(target=way_in, stage=login, order=20)
    admin = Client()
    said, _ = walk(admin, "trial-open", boss.username)
    check(who(admin) == boss.username, f"an administrator's browser is signed in {told(said)}")
    way_in.delete()

    # Somebody of their own: a suspension ends the person's own app passwords and API tokens too (CONTRACT.md 8.2).
    away = person("away@staff.example", staff)
    Token.objects.create(identifier="trial-away", user=away, intent=TokenIntents.INTENT_APP_PASSWORD, expiring=False)

    def command(client, header=None, action="suspend", target=None):
        answer = client.get("/api/v3/core/applications/app-keys-commands/check_access/",
                            {"person": str((target or away).pk), "action": action, "reason": "trial"},
                            **({} if header is None else {"HTTP_AUTHORIZATION": header}))
        return answer.status_code == 200 and answer.json().get("passing") is True

    def suspended():
        return bool(space["is_suspended"](User.objects.get(pk=away.pk).attributes))

    space = {}
    exec(compile(GATE_SOURCE, "app_keys.py", "exec"), space)
    tries = (("an administrator's browser", admin, None), ("the same with an empty token", admin, "Bearer "),
             ("the same with a made-up token", admin, "Bearer made-up"),
             ("an administrator's token", Client(), "Bearer " + keys[boss.username, api]),
             ("one of the staff's token", Client(), "Bearer " + keys[plain.username, api]),
             ("another service account's token", Client(), "Bearer " + keys[reader_erp.username, api]),
             ("nobody", Client(), None))
    for name, client, header in tries:
        check(not command(client, header) and not suspended(), f"only the ERP's service account may call, not {name}")
    erp_header = "Bearer " + keys[erp.username, api]
    check(command(Client(), erp_header) and suspended(), "the ERP's service account suspends one of the staff")
    check(not Token.objects.filter(user=away).exists() and kept(), "which ends that person's own tokens and nobody else's")
    check(command(Client(), erp_header, "lift_suspension") and not suspended(), "and lifts it")
    check(not command(Client(), erp_header, target=boss), "but never an administrator")
    line = "caller_ok=_caller_ok(http, caller, settings)"
    assert GATE_SOURCE.count(line) == 1
    rule = ExpressionPolicy.objects.get(name="app-keys-command")
    rule.expression = space["render_policy"](GATE_SOURCE.replace(line, "caller_ok=True"), PROFILE["settings"], "command")
    rule.save()
    check(command(admin, None, "status") and command(admin, "Bearer ", "status")
          and command(Client(), "Bearer " + keys[boss.username, api], "status"),
          "with that check taken out the same calls get through, so the lines above test it")
    lines, _ = tool("check")
    check(any("app-keys-command DIFFERS" in text for text in lines), "check sees a changed rule")

    # ---------- an app password and an API token made before the rule: where do they still open something? ----------
    def basic(name, word):
        return "Basic " + base64.b64encode(f"{name}:{word}".encode()).decode()

    word, token = keys[plain.username, str(TokenIntents.INTENT_APP_PASSWORD)], keys[plain.username, api]
    me = "/api/v3/core/users/me/"
    found = {}
    for name, header in (("API token as Bearer", "Bearer " + token), ("app password as Bearer", "Bearer " + word),
                         ("app password as Basic", basic(plain.username, word)),
                         ("API token as Basic", basic(plain.username, token))):
        found["the sign-in service's own API: " + name] = Client().get(me, HTTP_AUTHORIZATION=header).status_code == 200
        tab = Client()
        answer = tab.get("/application/o/authorize/?" + urlencode({
            "client_id": "erp", "response_type": "code", "scope": "openid", "state": "s",
            "redirect_uri": "https://x.example.com/back"}), HTTP_AUTHORIZATION=header)
        to = answer.headers.get("Location", "")
        found["an application's sign-in page: " + name] = to.startswith(("/if/flow/to-app/", "https://x.example.com/back?code="))
    for slug in ("erp", "mail", "trial-proxy", "trial-program"):
        provider = OAuth2Provider.objects.get(name=slug)
        for grant in ("client_credentials", "password"):
            answer = Client().post("/application/o/token/", {
                "grant_type": grant, "client_id": provider.client_id, "client_secret": provider.client_secret,
                "username": plain.username, "password": word, "scope": "openid profile"})
            given = answer.json().get("access_token") if answer.status_code == 200 else None
            place = f"{slug} {sorted(provider.grant_types)}: a token for name and app password, {grant}"
            found[place] = bool(given)
            if given:
                info = Client().get("/application/o/userinfo/", HTTP_AUTHORIZATION="Bearer " + given)
                body = info.json() if info.status_code == 200 else {}
                print("FACT  that token: userinfo", info.status_code, "| names the person", plain.username in json.dumps(body),
                      "| says which device", "unformat_device" in body, "| opens the sign-in service's API",
                      Client().get(me, HTTP_AUTHORIZATION="Bearer " + given).status_code == 200)
    for name, opened in found.items():
        print("FACT", "OPENS " if opened else "closed", name)
    check(sorted(name for name, opened in found.items() if opened) == sorted(
        ["the sign-in service's own API: API token as Bearer"]
        + [name for name in found if name.startswith(("trial-proxy", "trial-program"))]),
        "an older API token still opens the sign-in service's own API, and an older app password gets a token only from an "
        "application whose grants allow it; no application's sign-in page and no flow opens with either")

    # ---------- the way back ----------
    kept_file = Path(tempfile.mkdtemp()) / "before.json"
    kept_file.write_text(receipt, encoding="utf-8")
    _, error = tool("rollback", APP_KEYS_BEFORE=str(kept_file))
    check(error is None and not changed(before, picture()), f"the rollback brings back what was there {error or ''} {changed(before, picture())}")
    check(kept(), "with every token")
    newcomer = Client()
    walk(newcomer, "ordinary", plain.username, google)
    check(who(newcomer) == plain.username, "and the staff sign in the old way again")

    # ---------- and once more, as on a real switch-over: everybody signs in again ----------
    _, error = tool("apply", {name: value for name, value in PROFILE.items() if name != "end_existing_sign_ins"})
    check(error is None and who(newcomer) is None and who(browser) is None, f"old sign-ins end {error or ''}")
    check(kept(), "app passwords and API tokens stay also then")


try:
    everything_here()
finally:
    from authentik.events.models import Event
    for event in Event.objects.filter(action="policy_exception"):
        print("policy error:", str(event.context.get("exception") or event.context.get("message"))[:600])
print("NATIVE_OK" if not failed else "NATIVE_FAILED", len(passed), len(failed))
