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

    def reader_call(action, user=MEENA, ways=("laptop",)):
        at[0], now = max(at[0] + 1, int(time.time() * 1000)), int(time.time())
        said = json.dumps({"action": action, "user": user, "starts": now, "ends": now + 14 * DAY, "case": CASE,
                           "again": False, "ways": list(ways), "at": at[0]}, separators=(",", ":"))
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

    def mail_words_see():
        """What the invitation page (../invite-recovery) reads to choose the words of its mail, as an administrator."""
        ask_ = lambda path: Client().get("/api/v3/" + path, HTTP_AUTHORIZATION="Bearer " + keys[boss.username, api]).json()["results"]
        used = {b["stage"] for b in ask_(f"flows/bindings/?target={add.pk}&page_size=100") if b["target"] == str(add.pk)}
        return [set(s["device_type_restrictions"]) for s in ask_("stages/authenticator/webauthn/?page_size=100") if s["pk"] in used]

    check(mail_words_see() == [{GOOGLE}], f"before the rule the invitation page sees the old kinds {mail_words_see()}")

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
    check(mail_words_see() == [{UNKNOWN, *APPLES}], f"and the invitation page sees the staff's kinds, so its mail says so {mail_words_see()}")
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

    with_the_page(plain, staff, reader_call, laptop, theirs)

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


def an_android_phone(plain, other, hers, lena, android, browser, start, theirs, page, wanted, trial, to, anew):
    """P414: a guest's Google passkey on our computers, scanned on the page for everybody, whose list does not know it."""
    from django.db import transaction
    ours, PAGE, STEP = {"REMOTE_ADDR": GATE}, "cloud-signin", "outside-reader-use-phone-passkey"
    plainly, marked_ = urlencode({"next": to}), lambda: User.objects.get(username=lena)
    WRONG, texts = "Invalid device type", module["TEXTS"]
    check(types("cloud-signin-passkey") == {UNKNOWN, *APPLES} and GOOGLE in types(STEP),
          "the page's own list is the staff's, without Google; the readers' step has theirs")
    used = android.count
    said, ended, at = start(browser(**ours), android)
    check(who(at) == lena and ended == "outside-reader-signin" and android.count == used + 1 and android.offered == [],
          f"a guest's Google passkey signs in on our computer with one scan, without a name {told(said)}")
    check(opens(at, "erp")[0] and not opens(at, "mail")[0], "the ERP opens and nothing else")
    for again in (False, True):
        held = browser(**ours)
        start(held, hers)
        opens(held, "erp")
        if again:
            held.get(anew)
        said, _, _ = start(held, android, urlencode({"next": anew if again else to}))
        check(who(held) == lena and not AuthenticatedSession.objects.filter(user=other).exists(),
              f"also with one of the staff still signed in there, asked anew {again} {told(said)}")
    said, _, at = start(browser(), android)
    check(who(at) is None and WRONG in json.dumps(said), f"in a browser outside it opens nothing {told(said)}")

    old = Passkey(GOOGLE)
    row = old.kept_for(plain)

    def staff_refused(name):
        for where in ({}, ours):
            held = browser(**where)
            start(held, hers)
            check(who(held) == other.username, "one of the staff is signed in")
            said, _, _ = start(held, old)
            check(who(held) == other.username and WRONG in json.dumps(said),
                  f"{name}: a staff Google passkey is refused, and the login held there goes on {told(said)}")
            said, _, at = start(browser(**where), old)
            check(who(at) is None, f"{name}: nor does it open anything in a fresh browser {told(said)}")
    staff_refused("with our gate")

    # One sign-in, several answers.
    def question(client):
        return step(client, PAGE, query=plainly)["device_challenges"][0]["challenge"]["challenge"]

    def send(client, answer):
        return step(client, PAGE, {"component": "ak-stage-authenticator-validate", "webauthn": answer}, plainly)

    def spoilt(asked):
        return {**Passkey(GOOGLE).answer(asked), "id": b64(android.id), "rawId": b64(android.id)}
    at = browser(**ours)
    first = question(at)
    said = send(at, spoilt(first))
    check(said.get("component") == "ak-stage-authenticator-validate" and who(at) is None,
          f"the guest's key with a wrong signature: the page asks again {told(said)}")
    fresh = said["device_challenges"][0]["challenge"]["challenge"]
    check(fresh != first, "with a new question")
    said = send(at, old.answer(fresh))
    check(who(at) is None and WRONG in json.dumps(said), f"and a staff Google passkey is refused there as before {told(said)}")
    said = send(at, spoilt(question(at)))
    check(who(at) is None, f"the other way round too {told(said)}")
    said = send(at, android.answer(first))
    check(who(at) is None, f"an answer to the question before counts for nothing {told(said)}")
    said, _, _ = start(at, android)
    check(who(at) == lena, f"and the right answer signs in {told(said)}")
    at, second = browser(**ours), browser(**ours)
    good = android.answer(question(at))
    question(second)
    send(second, good)
    check(who(second) is None, "an answer made in another browser opens nothing")
    at.defaults["REMOTE_ADDR"] = "203.0.113.9"
    said = send(at, good)
    check(who(at) is None and WRONG in json.dumps(said), f"asked through a gate and answered from outside: refused {told(said)}")

    was = marked_().attributes
    over = {**was, "unformat_outside": {**was["unformat_outside"], "ends": int(time.time()) - 5}}
    User.objects.filter(username=lena).update(attributes=over)
    said, _, at = start(browser(**ours), android)
    check(who(at) is None and texts["outside_ended"] in json.dumps(said), f"a guest whose period is over is refused {told(said)}")
    User.objects.filter(username=lena).update(attributes=was)

    # Something breaks.
    def broken(name, then):
        rule = ExpressionPolicy.objects.get(name=name)
        kept_ = rule.expression
        rule.expression = "raise ValueError('trial')"
        rule.save()
        then()
        rule.expression = kept_
        rule.save()

    def no_answer_rule():
        said, _, at = start(browser(**ours), android)
        check(who(at) is None and WRONG in json.dumps(said), f"the rule that knows the answer breaks: the guest is refused {told(said)}")
        said, _, at = start(browser(**ours), hers)
        check(who(at) == other.username, f"and the staff sign in as before {told(said)}")

    def no_lead(name):
        held = browser(**ours)
        start(held, hers)
        said, _, _ = start(held, android)
        check(who(held) == other.username, f"{name}, and the rule that leads on breaks: nobody new is in, the held login goes on {told(said)}")
        said, _, at = start(browser(**ours), android)
        check(who(at) is None, f"{name}, nor in a fresh browser {told(said)}")
    broken("outside-reader-answer", no_answer_rule)
    broken("outside-reader-proven", lambda: no_lead("with our gate"))
    FlowStageBinding.objects.filter(target__slug=PAGE, stage__name="app-keys-deny-signin").delete()
    module["_forget_plans"]()
    staff_refused("without our gate")
    broken("outside-reader-proven", lambda: no_lead("without our gate"))
    said, _, at = start(browser(**ours), android)
    check(who(at) == lena, f"without our gate the guest signs in too {told(said)}")

    # Our tool knows this step by its rule, and only by it.
    order = lambda: [b.stage.name for b in FlowStageBinding.objects.filter(target__slug=PAGE).order_by("order")]
    for turn in ("first", "second"):
        _, error = tool("apply", **trial)
        now = order()
        check(error is None and GOOGLE in types(STEP) and types("cloud-signin-passkey") == {UNKNOWN, *APPLES}
              and now.count("app-keys-deny-signin") == 1 and now.index("cloud-signin-passkey") < now.index(STEP)
              < now.index("app-keys-deny-signin"), f"the {turn} apply keeps both lists and its gate behind both steps {error or ''} {now}")
        check([name for name in (s.name for s in AuthenticatorValidateStage.objects.all()) if GOOGLE in types(name)] == [STEP],
              "no other passkey step takes a Google passkey")
    module["_forget_plans"]()
    lines, _ = tool("check", **trial)
    check(not [text for text in lines if PAGE in text and "NOT" in text] and page["check"](wanted) == []
          and module["_look"](module["checked"](theirs)) == ([], []), "and all three tools find everything in place")
    place = FlowStageBinding.objects.get(target__slug=PAGE, stage__name=STEP)
    rule = PolicyBinding.objects.filter(target=place, policy__name="outside-reader-answer")

    def elsewhere():
        bare = Flow.objects.create(slug="trial-bare", name="b", title="x", designation="authentication")
        FlowStageBinding.objects.create(target=bare, stage=place.stage, order=10)
        FlowStageBinding.objects.create(target=bare, stage=UserLoginStage.objects.get(name="ordinary-login"), order=100)
    for name, change in (("is switched off", lambda: rule.update(enabled=False)), ("is turned round", lambda: rule.update(negate=True)),
                         ("lets in on an error", lambda: rule.update(failure_result=True)), ("is gone", lambda: rule.delete()),
                         ("is asked only once", lambda: FlowStageBinding.objects.filter(pk=place.pk).update(re_evaluate_policies=False)),
                         ("is one of several that are enough", lambda: FlowStageBinding.objects.filter(pk=place.pk).update(policy_engine_mode="any")),
                         ("is missing in another flow", elsewhere)):
        with transaction.atomic():
            change()
            _, error = tool("apply", **trial)
            now = order()
            beside = name == "is missing in another flow" or now[now.index("cloud-signin-passkey") + 1] == "app-keys-deny-signin"
            check(error is None and types(STEP) == {UNKNOWN, *APPLES} and beside,
                  f"the step's rule {name}: it is a passkey step like any other, with the staff's list and the gate {error or ''} {now}")
            transaction.set_rollback(True)
    module["_forget_plans"]()
    said, _, at = start(browser(**ours), android)
    check(who(at) == lena and GOOGLE in types(STEP), f"undone, the guest signs in {told(said)}")
    row.delete()


def with_the_page(plain, staff, reader_call, laptop, theirs):
    """The page that asks for the passkey at once (../signin-page) beside this tool and the outside readers': an
    outside reader goes on into the own flow before our gate, everybody else meets it, and a login that ends just
    before the new one, or is asked anew (prompt=login), leaves no mark behind. An Apple passkey stands for a phone's
    QR here: the gates' own test has the real kind."""
    from authentik.brands.models import Brand
    was_everything = picture()
    line = 'SECOND_DEVICES = ("qr", "tablet")'
    assert GATE_SOURCE.count(line) == 1
    trial = {"APP_KEYS_SOURCE_B64": base64.b64encode(GATE_SOURCE.replace(
        line, 'SECOND_DEVICES = ("qr", "tablet", "apple")').encode()).decode()}
    page = {"__name__": "signin_page"}
    exec(compile(Path("/signin-page/signin_page.py").read_text(encoding="utf-8"), "signin_page.py", "exec"), page)
    Brand.objects.get_or_create(domain="app-keys-test")
    wanted = {"expect_base_url": BASE, "brand_domain": "app-keys-test", "signin_flow": "ordinary",
              "outside_readers": "outside-reader"}
    receipt = Path(tempfile.mkdtemp()) / "page.json"
    found = page["plan"](wanted)["problems"]
    check(found == [], f"the sign-in page's tool has no problem with the rules in place {found or ''}")
    page["apply"](wanted, receipt)
    names = lambda: [b.stage.name for b in FlowStageBinding.objects.filter(target__slug="cloud-signin").order_by("order")]
    was = names()
    lines, error = tool("apply", **trial)
    check(error is None and names() == was and was.count("app-keys-deny-signin") == 1
          and was.index("outside-reader-lead", 1) < was.index("app-keys-deny-signin"),
          f"an apply behind it adds no second gate before the step that leads the readers on {error or ''} {names()}")
    check(not [text for text in lines if "cloud-signin" in text and "NOT" in text], "and finds the page's flow gated")
    left = page["check"](wanted)
    check(left == [], f"the page's tool finds its own steps as they were {left}")
    FlowStageBinding.objects.filter(target__slug="cloud-signin", stage__name="app-keys-deny-signin").delete()
    lines, _ = tool("check", **trial)
    check(any("cloud-signin signin" in text and "NOT GATED" in text for text in lines), "a missing gate is named")
    _, error = tool("apply", **trial)
    check(error is None and names() == was, f"and put back in its own place {error or ''} {names()}")

    Group.objects.get(name=EXAMPLE["settings"]["apple_group"]).users.add(plain)
    other = person("other@staff.example", staff)
    Group.objects.get(name=EXAMPLE["settings"]["apple_group"]).users.add(other)
    mine, hers, phone, android = Passkey(APPLE), Passkey(APPLE), Passkey(APPLE), Passkey(GOOGLE)
    mine.kept_for(plain), hers.kept_for(other)

    def browser(**more):
        return Client(HTTP_USER_AGENT="Mozilla/5.0 (Windows NT 10.0; Win64; x64)", HTTP_SEC_FETCH_SITE="same-origin", **more)

    to = "/application/o/authorize/?client_id=erp&anybody=1"
    plainly, marked = urlencode({"next": to}), urlencode({"next": to + "&way=email"})
    start = lambda client, key, query=plainly: (*walk(client, "cloud-signin", key=key, query=query), client)
    left_for = lambda client: (row_of(client).session.expires - timezone.now()).total_seconds() / 3600

    # Staff: the login ends nothing, the first application does.
    said, ended, one = start(browser(), mine)
    check(who(one) == plain.username and ended == "cloud-signin" and abs(left_for(one) - 4) < 0.1,
          f"the staff sign in on the page and the second device has its 4 hours {told(said)}")
    check(opens(one, "erp")[0], "and the ERP opens")
    _, _, two = start(browser(), mine)
    check(who(two) == plain.username and who(one) == plain.username, "a login at another computer ends nothing yet")
    anew = "/application/o/authorize/?" + urlencode({
        "client_id": "erp", "response_type": "code", "scope": "openid", "redirect_uri": "https://x.example.com/back",
        "state": "s", "prompt": "login", "anybody": 1})
    two.get(anew)
    check(who(one) == plain.username, "nor does a question for a new login there, while the old one is still held")
    before_ = row_of(two).session.session_key
    said, _, _ = start(two, mine, urlencode({"next": anew}))
    check(who(two) == plain.username and who(one) == plain.username and abs(left_for(two) - 4) < 0.1,
          f"asked anew by the same person: a login of its own, with its own 4 hours {told(said)} same session {before_ == row_of(two).session.session_key}")
    goes = two.get(said.get("to", "/")).headers.get("Location", "")
    check(goes.startswith(("/if/flow/to-app/", "https://x.example.com/back?code=")) and who(one) is None
          and who(two) == plain.username, f"one passkey is enough, and now the older computer is out {goes.partition('?')[0]}")
    claim = ScopeMapping.objects.get(name="app-keys-device-claim")
    says = lambda client, user: claim.evaluate(user=user, request=None, token=SimpleNamespace(
        user=user, user_id=user.pk, session=row_of(client)))
    check(says(two, plain) == {"unformat_device": "apple"}, "the ERP is told the device of the new login")

    # Somebody else's login ends just before the new one.
    for again in (False, True):
        held = browser()
        start(held, hers)
        check(opens(held, "erp")[0], "somebody else works in this browser")
        if again:
            held.get(anew)
        said, _, _ = start(held, mine, urlencode({"next": anew}) if again else plainly)
        check(who(held) == plain.username and abs(left_for(held) - 4) < 0.1 and who(two) == plain.username
              and not AuthenticatedSession.objects.filter(user=other).exists(),
              f"another person's key, asked anew {again}: the held login is gone, the new one has its own 4 hours {told(said)}")
        check(opens(held, "erp")[0] and who(two) is None and says(held, plain) == {"unformat_device": "apple"},
              "and its first application takes the one place, the mark of the login before does not count")
        two = held

    # Outside readers, without a name, past our gate.
    lena = "lena@auditfirm.example"
    mark = lambda: User.objects.get(username=lena).attributes["unformat_outside"]
    reader_call("admit", lena, ("laptop", "office"))
    hello = Passkey(HELLO)
    for place, key, where in (("office", phone, {"REMOTE_ADDR": GATE}), ("laptop", hello, {})):
        reader_call("invite", lena, (place,))
        walk(Client(**where), "outside-reader-passkey", key=key,
             query=f"itoken={Invitation.objects.get(name=mark()['link']).pk}")
    check(bool(mark()["key"] and mark()["phone"]), "an outside reader with a passkey on the laptop and one in the phone")
    for name, key, query, where in (("our computer, the phone scanned", phone, "", {"REMOTE_ADDR": GATE}),
                                    ("the own laptop", hello, "&way=email", {})):
        for first, again in ((None, False), (hers, False), (hers, True)):
            at = browser(**where)
            if first:
                start(at, first)
                opens(at, "erp")
            next_ = (anew if again else to) + query
            if again:
                at.get(next_)
            said, ended, _ = start(at, key, urlencode({"next": next_}))
            length = left_for(at) if who(at) else 0
            check(who(at) == lena and ended == "outside-reader-signin" and abs(length - 8) < 0.1,
                  f"{name}, a staff login held {bool(first)}, asked anew {again}: signed in with its own 8 hours {told(said)} {length}")
            goes = at.get(said.get("to", "/")).headers.get("Location", "") if again else ""
            check(not again or goes.startswith(("/if/flow/to-app/", "https://x.example.com/back?code=")), "with one passkey")
            check(opens(at, "erp")[0] and not opens(at, "mail")[0] and says(at, User.objects.get(username=lena)) == {},
                  "the ERP opens, nothing else, and it is no device of the staff")
            check(not first or not AuthenticatedSession.objects.filter(user=other).exists(), "the staff login is gone")
    check(who(two) == plain.username, "none of this ended the login of one of the staff elsewhere")
    said, _, at = start(browser(), phone)
    check(who(at) is None, f"the phone's key opens nothing in a browser outside {told(said)}")
    stray = Passkey(APPLE)
    stray.kept_for(person("stray@staff.example", staff))
    said, ended, at = start(browser(), stray)
    check(who(at) is None and ended == "cloud-signin", f"a key our gate refuses still opens nothing {told(said)}")
    reader_call("dismiss", lena)
    reader_call("admit", lena, ("office",))
    reader_call("invite", lena, ("office",))
    walk(Client(REMOTE_ADDR=GATE), "outside-reader-passkey", key=android,
         query=f"itoken={Invitation.objects.get(name=mark()['link']).pk}")
    at = browser(REMOTE_ADDR=GATE)
    named, _ = walk(at, "ordinary", lena, android)
    check(bool(mark()["phone"]) and who(at) == lena, f"a guest's Google passkey is made, and signs in after the name {told(named)}")
    an_android_phone(plain, other, hers, lena, android, browser, start, theirs, page, wanted, trial, to, anew)

    # Everything of this part goes again.
    reader_call("dismiss", lena)
    page["rollback"](receipt)
    for user in (plain, other):
        Group.objects.get(name=EXAMPLE["settings"]["apple_group"]).users.remove(user)
        WebAuthnDevice.objects.filter(user=user, aaguid=APPLE).delete()
    _, error = tool("apply")
    check(error is None and not changed(was_everything, picture()),
          f"without the page everything stands as before {error or ''} {changed(was_everything, picture())}")


try:
    everything_here()
finally:
    from authentik.events.models import Event
    for event in Event.objects.filter(action="policy_exception"):
        print("policy error:", str(event.context.get("exception") or event.context.get("message"))[:600])
print("NATIVE_OK" if not failed else "NATIVE_FAILED", len(passed), len(failed))
