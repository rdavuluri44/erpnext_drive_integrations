"""Apply the app-keys rule (P82) to an authentik instance. Run through `ak shell` by configure_app_keys.sh.

Modes (APP_KEYS_MODE):
  check     report only: which flows are gated, exempt or outside the rule, the stage settings, the groups and the
            passkeys by kind; changes nothing
  dump      print every flow, binding, policy and passkey stage as one DUMP line (the wrapper keeps it root-only)
  apply     render the policies, gate every passkey setup and sign-in step, set the stage restrictions, make the
            app's enrollment flow and the two groups; prints the before-state as one BEFORE line
  rollback  restore the before-state in the file named by APP_KEYS_BEFORE (inside the container)
  inspect   one person (APP_KEYS_USER): their passkeys, what the sign-in service stored for each (AAGUID, the stored
            attestation certificate, the signed record) and the rule's verdict on it now, and their last decisions
            (events); certificates and digests are public, nothing secret is printed

Inputs: APP_KEYS_PROFILE (the deployment's JSON profile, see app-keys.example.json) and APP_KEYS_SOURCE_B64 (the
text of app_keys.py, base64). Names, counts and results only are printed; no secret is read or printed.

The profile's "phase" (outside "settings"): "full" (default) applies everything; "enrollment" makes only the app's
enrollment flow, its two gates and the groups, and leaves every other flow and passkey step as it is. That lets
people enrol their app keys on an instance where they still sign in the old way, before the full rule is switched on
(a cut-over without any interim route for the old providers on the new rule).

Devices (P173): apply also binds, in every gated flow, the suspension gate after the sign-in gate and the session
gate after the sign-in step, the suspension gate at the start of every authorization flow, makes the tablet's
enrollment flow (the same steps and gates as the phone's), the command policy the ERP calls (with a role that lets the
invitation issuers' group call it) and the device claim on the providers the profile names in
"device_claim_providers".

The flows of two other tools are known by name (OWN_RULES): the outside readers' (outside-reader/) and the phone's code
on a computer (phone-signin/). Their own guard is looked for, and none of our gates is put into them.

What it never touches: people's app passwords and API tokens (app-passwords/ has the rule for them); the passkey steps
of the outside readers, who use their own laptop's key; recovery-designation flows and the admin recovery link (`ak create_recovery_key`), which stay
the administrators' backup door; flows the profile lists as exempt (each with its reason); people's passkeys
(the gates delete a refused key only at the moment it is made).
"""
import base64
import json
import os

from django.core import serializers
from django.db import transaction
from django.db.models import QuerySet

from authentik.core.models import Group
from authentik.flows.models import Flow, FlowStageBinding
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
from authentik.providers.oauth2.models import OAuth2Provider, ScopeMapping
from authentik.rbac.models import Role
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
from authentik.stages.authenticator_webauthn.models import (
    UNKNOWN_DEVICE_TYPE_AAGUID,
    AuthenticatorWebAuthnStage,
    WebAuthnDevice,
    WebAuthnDeviceType,
)
from authentik.stages.deny.models import DenyStage
from authentik.stages.invitation.models import InvitationStage
from authentik.stages.prompt.models import Prompt, PromptStage
from authentik.stages.redirect.models import RedirectMode, RedirectStage
from authentik.stages.user_login.models import UserLoginStage

MODE = os.environ.get("APP_KEYS_MODE", "check")
PROFILE = json.loads(os.environ["APP_KEYS_PROFILE"])
SOURCE = base64.b64decode(os.environ["APP_KEYS_SOURCE_B64"]).decode("utf-8")
LIB = {}
exec(compile(SOURCE, "app_keys.py", "exec"), LIB)
try:
    SETTINGS = LIB["settings_from"](PROFILE.get("settings", {}))
    NOT_READY = None
except ValueError as problem:
    # A profile still waiting for a value (for example production's release key) can be checked, never applied.
    if MODE not in ("check", "dump"):
        raise SystemExit("APP_KEYS_ERROR the profile is not ready: " + str(problem))
    SETTINGS = LIB["settings_from"](dict(PROFILE.get("settings", {}), signing_digests=["0" * 64]))
    NOT_READY = str(problem)
if SETTINGS["attestation_roots"] != "authentik-bundled" or SETTINGS["revocation"] != "required":
    # A profile is for a real instance: own roots and switching the revocation check off exist for the tests only.
    raise SystemExit("APP_KEYS_ERROR a profile keeps attestation_roots authentik-bundled and revocation required")
NS = SETTINGS["namespace"]
PHASE = PROFILE.get("phase", "full")
if PHASE not in ("full", "enrollment"):
    raise SystemExit("APP_KEYS_ERROR phase is full or enrollment")
FLOW = SETTINGS["enrollment_flow"]
TABLET_FLOW = SETTINGS["tablet_flow"]
CLAIM_PROVIDERS = PROFILE.get("device_claim_providers", [])
if not isinstance(CLAIM_PROVIDERS, list) or not all(isinstance(n, str) and n for n in CLAIM_PROVIDERS):
    raise SystemExit("APP_KEYS_ERROR device_claim_providers is a list of OAuth2 provider names")
# An earlier build gave the issuers a role for the policy test API, which authentik 2026.8.7 refuses to any account but
# an administrator for an expression policy (WrongAppError): apply removes the role if it is there.
CALLER_ROLE = f"{NS}-command-callers"
COMMAND_APP = LIB["command_app_slug"](SETTINGS)
MESSAGES = {
    "signin": "APP_KEY_SIGNIN_REFUSED: Sign in with your key from the ERP Mobile app. "
              "Other passkeys, security keys and codes are not accepted.",
    "setup": "APP_KEY_PROVIDER_REFUSED: This passkey was not saved. Keys are made only by the ERP Mobile app "
             "(Apple Passwords only for people your administrator allows).",
    "invitation": "APP_KEY_INVITATION_REFUSED: This invitation cannot be used. Ask your administrator for a new one.",
    "enrolled": "APP_KEY_REFUSED: The key from this phone was not accepted and nothing was saved. "
                "Ask your administrator.",
    "suspended": "APP_KEY_SUSPENDED: Your key is suspended. Ask your HR or your administrator.",
    "session": "APP_KEY_SESSION_REFUSED: This second device could not be signed in. Sign in again with your phone.",
}
DENY_GATES = ("signin", "setup", "invitation", "enrolled", "suspended", "session")
POLICY_GATES = DENY_GATES + ("authorize", "command", "handle")
# Flows of our other tools: {slug: (the tool, its policy that must refuse before the login, our gates it copies in)}.
# Without that guard the flow is an uncovered way in, and a full apply changes nothing. A gate of ours that is missing
# there, or stands where it must not, is only reported: the other tool runs after this one and puts it right.
OWN_RULES = {
    "outside-reader-signin": ("outside-reader/", "outside-reader-key", ()),
    "outside-reader-passkey": ("outside-reader/", "outside-reader-made", ()),
    "computer-signin": ("phone-signin/", "phone-signin-admit", ("suspended", "session")),
    "computer-unlock": ("phone-signin/", "phone-signin-admit-unlock", ("suspended",)),
}
# Passkey steps of those tools that also stand in the sign-in page's flow: {the step: the rule that lets an answer in}.
# The step takes only the answer of a key that rule knows, in place of the staff's step before it. Without exactly that
# rule it is a passkey step like any other.
OWN_STEPS = {"outside-reader-use-phone-passkey": "outside-reader-answer"}


def out(*parts):
    print("R", *parts)


def fail(message):
    raise SystemExit("APP_KEYS_ERROR " + message)


def render(gate):
    return LIB["render_policy"](SOURCE, PROFILE.get("settings", {}), gate)


def check_instance():
    expected = PROFILE.get("expect_base_url")
    if expected and os.environ.get("AUTHENTIK_WEB__BASE_URL", "").rstrip("/") != expected.rstrip("/"):
        fail("this authentik is not the instance the profile names (expect_base_url)")


def device_types(include_apple):
    wanted = [UNKNOWN_DEVICE_TYPE_AAGUID] + (SETTINGS["apple_aaguids"] if include_apple else [])
    types = list(WebAuthnDeviceType.objects.filter(aaguid__in=wanted))
    if len(types) != len(wanted):
        fail("authentik lacks the 'Unknown devices' or an Apple device type")
    return types


def is_ours(stage):
    return stage.name.startswith(NS + "-deny-")


def pks(model):
    # Bindings hold the base Stage; the stage's kind is found by its primary key in each subclass table.
    return set(model.objects.values_list("pk", flat=True))


def login_problem(flow, stages, setups, validates, logins):
    """Why a flow's sign-in step is not covered by a passkey sign-in step before it, or None."""
    orders = [b.order for b in stages]
    for login in logins:
        if orders.count(login.order) > 1:
            return "its sign-in step shares its order with another step"
        if any(v.order < login.order for v in validates):
            continue
        if flow.slug in SETTINGS["setup_login_flows"] and any(s.order < login.order for s in setups):
            continue
        return "signs a person in without a passkey sign-in step before it"
    return None


def refuses_without(binding, policy):
    """A deny step that stays unless `policy` says yes; an error refuses. Nothing else may be bound to it: the step
    stands only while all its rules say so, and a second one that says no would take it away."""
    return PolicyBinding.objects.filter(target=binding).count() == 1 and (DenyStage.objects.filter(pk=binding.stage_id).exists() and binding.re_evaluate_policies
            and binding.policy_engine_mode == "all" and PolicyBinding.objects.filter(
                target=binding, policy__name=policy, enabled=True, negate=True, failure_result=True).exists())


def own_rule_problem(flow, bindings, logins):
    """Why another tool's flow is not covered by that tool's own guard, or None."""
    tool, guard, _ = OWN_RULES[flow.slug]
    guards = [b.order for b in bindings if refuses_without(b, guard)]
    if logins and (not guards or any(b.order <= min(guards) for b in logins)):
        return f"signs a person in without the check {guard} before it: run {tool} again, or delete the flow"
    return None


def own_rule_gates(flow):
    """What of our gates is missing or too much in a flow that another tool copies them into."""
    wanted = OWN_RULES[flow.slug][2]
    there = {kind for kind in ("suspended", "session") if any(refuses_without(b, f"{NS}-{kind}")
             for b in FlowStageBinding.objects.filter(target=flow))}
    return ([f"{NS}-{kind} missing" for kind in wanted if kind not in there]
            + [f"{NS}-{kind} too much" for kind in sorted(there - set(wanted))])


def answers_aside(binding):
    """Another tool's passkey step that only takes the answers its own rule knows (OWN_STEPS). It is no sign-in step of
    the flow: the staff's stands before it, and our gate comes behind it, for whoever its tool does not lead away.
    Every rule on it must say yes (mode "all"), so another rule beside that one only narrows it."""
    rule = OWN_STEPS.get(binding.stage.name)
    return bool(rule and binding.re_evaluate_policies and binding.policy_engine_mode == "all"
                and PolicyBinding.objects.filter(target=binding, policy__name=rule, enabled=True, negate=False,
                                                 failure_result=False).exists())


def flows_plan():
    """For every flow: ('gate', [(kind, binding)...]) or ('exempt'|'recovery'|'none'|'ungated', reason).
    A recovery-designation flow is outside the rule only when it has no sign-in step or is listed in exempt_flows."""
    plan = {}
    setup_pks, validate_pks, login_pks = (pks(AuthenticatorWebAuthnStage), pks(AuthenticatorValidateStage),
                                          pks(UserLoginStage))
    for flow in Flow.objects.all().order_by("slug"):
        bindings = list(FlowStageBinding.objects.filter(target=flow).select_related("stage").order_by("order"))
        stages = [b for b in bindings if not is_ours(b.stage) and not answers_aside(b)]
        setups = [b for b in stages if b.stage_id in setup_pks]
        validates = [b for b in stages if b.stage_id in validate_pks]
        logins = [b for b in stages if b.stage_id in login_pks]
        if flow.designation == "authorization":
            # Never exempt: every app's sign-in through the service passes the suspension and session gates.
            plan[flow.slug] = ("authorize", "every app's sign-in: the authorize policy on the flow itself")
        elif flow.slug in (FLOW, TABLET_FLOW):
            plan[flow.slug] = ("enrollment", "the app's own enrollment flow (" + ("tablet" if flow.slug == TABLET_FLOW
                                                                                   else "phone") + ")")
        elif flow.slug in OWN_RULES:
            # Before exempt_flows: a name on that list does not skip the look at the other tool's guard.
            problem = own_rule_problem(flow, bindings, logins)
            plan[flow.slug] = ("ungated", problem) if problem else (
                "own", f"{OWN_RULES[flow.slug][0]} has its own rule here ({OWN_RULES[flow.slug][1]})")
        elif flow.slug in SETTINGS["exempt_flows"]:
            plan[flow.slug] = ("exempt", SETTINGS["exempt_flows"][flow.slug])
        elif flow.designation == "recovery" and not logins and not setups and not validates:
            plan[flow.slug] = ("recovery", "a recovery flow without a sign-in or passkey step")
        elif setups or validates or logins:
            problem = login_problem(flow, stages, setups, validates, logins)
            if problem:
                plan[flow.slug] = ("ungated", problem)
            else:
                plan[flow.slug] = ("gate", [("setup", b) for b in setups] + [("signin", b) for b in validates]
                                   + [("session", b) for b in logins])
        else:
            plan[flow.slug] = ("none", "")
    return plan


def gated_stage_pks(plan):
    out_pks = set()
    for state, detail in plan.values():
        if state == "gate":
            out_pks |= {binding.stage_id for _, binding in detail}
    out_pks |= set(AuthenticatorWebAuthnStage.objects.filter(name=f"{NS}-create-key").values_list("pk", flat=True))
    return out_pks


def stages_left_alone():
    """The passkey steps that only flows with their own rule use, or that stand elsewhere only with their own rule on
    them (answers_aside): the other tool sets their providers. Neither apply nor rollback writes to them."""
    theirs = set(FlowStageBinding.objects.filter(target__slug__in=OWN_RULES).values_list("stage_id", flat=True))
    return theirs - {b.stage_id for b in FlowStageBinding.objects.exclude(
        target__slug__in=OWN_RULES).select_related("stage") if not answers_aside(b)}


def authorize_gates_ok(flow):
    """The authorize policy bound to the authorization flow itself, and no gate step in it (a step there would make
    authentik show the flow instead of redirecting back to the app at once)."""
    bound = PolicyBinding.objects.filter(target=flow, policy__name=f"{NS}-authorize", enabled=True, negate=False)
    steps = FlowStageBinding.objects.filter(target=flow, stage__name__startswith=f"{NS}-deny-")
    return bound.exists() and not steps.exists() and (flow.policy_engine_mode == "all" or PolicyBinding.objects.filter(
        target=flow).count() == 1)


def bind_handle(binding):
    """The userHandle check (K16c) on a passkey sign-in step's own binding, re-evaluated on every request of that step
    (so on the app's answer, before the step reads it). A failing check leaves the step out and the sign-in gate after
    it refuses; an error does the same."""
    policy, _ = ExpressionPolicy.objects.update_or_create(name=f"{NS}-handle", defaults={
        "expression": render("handle"), "execution_logging": False})
    # With other policies on the step (authentik's default MFA step skips itself after a passwordless sign-in), the
    # mode becomes "all": ours passes on every request but a bad answer, so the step is shown exactly when it was
    # before, and left out when the answer's handle is wrong. With "any" ours would show it always.
    changed = []
    if not binding.re_evaluate_policies:
        binding.re_evaluate_policies = True
        changed.append("re_evaluate_policies")
    if binding.policy_engine_mode != "all":
        binding.policy_engine_mode = "all"
        changed.append("policy_engine_mode")
    if changed:
        binding.save(update_fields=changed)
    PolicyBinding.objects.update_or_create(target=binding, policy=policy, defaults={
        "order": 0, "enabled": True, "negate": False, "failure_result": False, "timeout": 30})


def handle_ok(binding):
    return binding.re_evaluate_policies and binding.policy_engine_mode == "all" and PolicyBinding.objects.filter(
        target=binding, policy__name=f"{NS}-handle", enabled=True, negate=False).exists()


def bind_authorize(flow):
    """The authorize policy on an authorization flow itself (checked when an app's sign-in is planned; an error
    refuses), and our gate steps taken out of it."""
    others = PolicyBinding.objects.filter(target=flow).exclude(policy__name=f"{NS}-authorize")
    if others.exists() and flow.policy_engine_mode != "all":
        fail(f"{flow.slug} has other policies in mode {flow.policy_engine_mode!r}: ours must hold on its own (mode all)")
    policy, _ = ExpressionPolicy.objects.update_or_create(name=f"{NS}-authorize", defaults={
        "expression": render("authorize"), "execution_logging": False})
    FlowStageBinding.objects.filter(target=flow, stage__name__startswith=f"{NS}-deny-").delete()
    order = (others.order_by("-order").first().order + 1) if others.exists() else 0
    binding = PolicyBinding.objects.filter(target=flow, policy=policy).first()
    if binding is None:
        PolicyBinding.objects.create(target=flow, policy=policy, order=order, enabled=True, negate=False,
                                     failure_result=False, timeout=30)
    else:
        PolicyBinding.objects.filter(pk=binding.pk).update(enabled=True, negate=False, failure_result=False,
                                                            timeout=30)


def leads_aside(binding):
    """A step that only leads on into a flow with its own rule (OWN_RULES): the sign-in page sends an outside reader
    there right after the passkey, before our gate would refuse the key. It signs nobody in, and the flow it leads to
    is held by its own guard; whoever it does not send away meets our gate behind it."""
    stage = RedirectStage.objects.filter(pk=binding.stage_id).select_related("target_flow").first()
    return (stage is not None and stage.mode == RedirectMode.FLOW and stage.target_flow is not None
            and stage.target_flow.slug in OWN_RULES)


def behind(binding):
    """(the step our gate comes right behind, the one that follows it): `binding` itself, or the last step behind it
    that leads or answers aside."""
    last = binding
    for later in FlowStageBinding.objects.filter(target=binding.target, order__gt=binding.order).order_by("order"):
        if not leads_aside(later) and not answers_aside(later):
            return last, later
        last = later
    return last, None


def gate_order(binding):
    """A free order right behind `binding` (and what leads or answers aside there) and before the next stage of its flow."""
    binding, later = behind(binding)
    for order in range(binding.order + 1, binding.order + 10):
        if later is not None and order >= later.order:
            break
        if not FlowStageBinding.objects.filter(target=binding.target, order=order).exists():
            return order
    fail(f"no free order after {binding.stage.name} in {binding.target.slug}")


def existing_gate(binding, kind):
    deny = DenyStage.objects.filter(name=f"{NS}-deny-{kind}").first()
    if deny is None:
        return None
    _, later = behind(binding)
    if later is not None and later.stage_id == deny.pk:
        return later
    return None


def report():
    out("phase", PHASE)
    if NOT_READY:
        out("profile NOT READY (check only):", NOT_READY)
    plan = flows_plan()
    for slug, (state, detail) in plan.items():
        if state == "gate":
            for kind, binding in detail:
                gate = existing_gate(binding, kind)
                out("flow", slug, kind, "after", binding.stage.name, "| gated" if gate else "| NOT GATED")
                if kind == "signin":
                    out("flow", slug, "user handle checked on", binding.stage.name, "| yes" if handle_ok(binding)
                        else "| NOT CHECKED")
                if kind == "signin" or (kind == "setup" and slug in SETTINGS["setup_login_flows"]):
                    after = existing_gate(gate, "suspended") if gate else None
                    out("flow", slug, "suspended after", f"{NS}-deny-{kind}", "| gated" if after else "| NOT GATED")
        elif state == "authorize":
            out("flow", slug, "authorize | the authorize policy on the flow", "present" if authorize_gates_ok(
                Flow.objects.get(slug=slug)) else "MISSING")
        elif state != "none":
            out("flow", slug, state, "|", detail)
            wrong = own_rule_gates(Flow.objects.get(slug=slug)) if state == "own" else []
            if wrong:
                out("flow", slug, "RUN", OWN_RULES[slug][0], "AGAIN |", ", ".join(wrong))
    ungated = [slug for slug, (state, _) in plan.items() if state == "ungated"]
    out("ungated sign-in paths:", ungated or "none")
    missing = [slug for slug in list(SETTINGS["exempt_flows"]) + list(SETTINGS["setup_login_flows"])
               if not Flow.objects.filter(slug=slug).exists()]
    out("exempt or setup-login flows that do not exist:", missing or "none")
    for slug in SETTINGS["setup_login_flows"]:
        out("flow", slug, "signs in after a new key, which its setup gate checks |", SETTINGS["setup_login_flows"][slug])
    report_credentials()
    for stage in AuthenticatorWebAuthnStage.objects.all().order_by("name"):
        out("setup", stage.name, "uv", stage.user_verification, "types",
            sorted(t.description for t in stage.device_type_restrictions.all()))
    for stage in AuthenticatorValidateStage.objects.all().order_by("name"):
        out("sign-in", stage.name, "classes", stage.device_classes, "uv", stage.webauthn_user_verification,
            "threshold", stage.last_auth_threshold, "types",
            sorted(t.description for t in stage.webauthn_allowed_device_types.all()))
    for slug in (FLOW, TABLET_FLOW):
        out("enrollment flow", slug, "present" if Flow.objects.filter(slug=slug).exists() else "missing")
    report_devices()
    for name in (SETTINGS["apple_group"], SETTINGS["invitation_issuer_group"], SETTINGS["tablet_issuer_group"]):
        if not name:
            continue
        group = Group.objects.filter(name=name).first()
        out("group", repr(name), "members", group.users.count() if group else "missing")
    kinds = {"app (recorded)": 0, "app (not recorded)": 0, "apple": 0, "refused provider": 0}
    for device in WebAuthnDevice.objects.select_related("user"):
        aaguid = str(device.aaguid).lower()
        if aaguid in SETTINGS["apple_aaguids"]:
            kinds["apple"] += 1
        elif aaguid == SETTINGS["app_aaguid"]:
            recorded = str(device.pk) in (device.user.attributes or {}).get(LIB["RECORDS"], {})
            kinds["app (recorded)" if recorded else "app (not recorded)"] += 1
        else:
            kinds["refused provider"] += 1
    out("passkeys:", kinds)
    policies = sorted(ExpressionPolicy.objects.filter(name__startswith=NS + "-").values_list("name", flat=True))
    out("policies:", policies or "none")
    for kind in POLICY_GATES:
        policy = ExpressionPolicy.objects.filter(name=f"{NS}-{kind}").first()
        if policy is not None and not NOT_READY:
            out("policy", policy.name, "current" if policy.expression == render(kind) else "DIFFERS from this profile")
    claim = ScopeMapping.objects.filter(name=f"{NS}-device-claim").first()
    if claim is not None and not NOT_READY:
        out("claim mapping", claim.name, "current" if claim.expression == render("claim") else "DIFFERS from this profile")
    return plan


def claim_conflicts(provider):
    """Other scope mappings of a provider that also write the device claim (they would be merged over ours)."""
    return [m.name for m in ScopeMapping.objects.filter(provider=provider).exclude(name=f"{NS}-device-claim")
            if LIB["DEVICE_CLAIM"] in (m.expression or "")]


def report_devices():
    """P173: the device claim on the named providers, the command policy and who may call it."""
    for name in CLAIM_PROVIDERS:
        provider = OAuth2Provider.objects.filter(name=name).first()
        if provider is None:
            out("device claim provider", repr(name), "MISSING")
            continue
        has = provider.property_mappings.filter(name=f"{NS}-device-claim").exists()
        out("device claim on", repr(name), "present" if has else "absent", "| other mappings writing it:",
            claim_conflicts(provider) or "none", "| in the ID token", provider.include_claims_in_id_token,
            "| back-channel logout", bool(provider.logout_uri) and provider.logout_method == "backchannel")
    # Sign-in route 3a (CONTRACT.md): the app follows the redirects itself, so an app's provider must use an
    # authorization flow without steps (implicit consent); a step there needs the flow executor.
    for provider in OAuth2Provider.objects.all().order_by("name"):
        flow = provider.authorization_flow
        steps = FlowStageBinding.objects.filter(target=flow).count() if flow else None
        if steps:
            out("provider", repr(provider.name), "authorization flow", flow.slug, "has", steps,
                "step(s): its sign-in shows the flow instead of redirecting straight back")
    from authentik.core.models import Application
    app = Application.objects.filter(slug=COMMAND_APP).first()
    bindings = list(PolicyBinding.objects.filter(policy__name=f"{NS}-command"))
    out("command application", COMMAND_APP, "present" if app else "missing", "| provider",
        bool(app and app.provider_id), "| command policy bound to it only:",
        bool(app) and len(bindings) == 1 and bindings[0].target_id == app.pbm_uuid,
        "| old callers role:", "present" if Role.objects.filter(name=CALLER_ROLE).exists() else "none")
    issuers = Group.objects.filter(name=SETTINGS["invitation_issuer_group"]).first()
    out("invitation issuers who are not service accounts (they hold the same rights):",
        sorted(issuers.users.exclude(type="service_account").values_list("username", flat=True)) if issuers else [])


def dump():
    objects = [*Flow.objects.all(), *FlowStageBinding.objects.all(), *PolicyBinding.objects.all(),
               *ExpressionPolicy.objects.all(), *AuthenticatorWebAuthnStage.objects.all(),
               *AuthenticatorValidateStage.objects.all(), *DenyStage.objects.all(), *InvitationStage.objects.all(),
               *PromptStage.objects.all(), *Prompt.objects.all(), *ScopeMapping.objects.all(), *Role.objects.all()]
    restrictions = {
        "setup": {s.name: [str(t.aaguid) for t in s.device_type_restrictions.all()]
                  for s in AuthenticatorWebAuthnStage.objects.all()},
        "sign_in": {s.name: [str(t.aaguid) for t in s.webauthn_allowed_device_types.all()]
                    for s in AuthenticatorValidateStage.objects.all()},
    }
    print("DUMP" + json.dumps({"objects": json.loads(serializers.serialize("json", objects)),
                               "restrictions": restrictions}))


def ours():
    """Every object this tool owns, by name, so rollback can remove exactly them."""
    return {
        "flow": list(Flow.objects.filter(slug__in=(FLOW, TABLET_FLOW))),
        "bindings": list(FlowStageBinding.objects.filter(stage__name__startswith=NS + "-")),
        "policies": list(ExpressionPolicy.objects.filter(name__startswith=NS + "-")),
        "deny": list(DenyStage.objects.filter(name__startswith=NS + "-")),
        "invitation": list(InvitationStage.objects.filter(name__startswith=NS + "-")),
        "setup": list(AuthenticatorWebAuthnStage.objects.filter(name__startswith=NS + "-")),
        "prompt_stages": list(PromptStage.objects.filter(name__startswith=NS + "-")),
        "prompts": list(Prompt.objects.filter(name__startswith=NS + "-")),
        "mappings": list(ScopeMapping.objects.filter(name__startswith=NS + "-")),
        "roles": list(Role.objects.filter(name__startswith=NS + "-")),
        "apps": list(__import__("authentik.core.models", fromlist=["Application"]).Application.objects.filter(
            slug=COMMAND_APP)),
    }


def with_parents(objects):
    """The objects with the rows of their parent models first (flows, bindings, stages, policies and mappings are
    multi-table children: Django serializes only a child's own table, and a rollback that deleted the object must
    write its parent rows back too)."""
    seen, out = set(), []
    for obj in objects:
        chain = []
        for model in reversed(type(obj)._meta.get_parent_list()):
            link = type(obj)._meta.get_ancestor_link(model)
            # A plain QuerySet: authentik's own managers may hand back the child instead of the parent row.
            chain.append(QuerySet(model=model).get(pk=getattr(obj, link.attname)) if link else None)
        chain = [item for item in chain if item is not None]
        for item in chain + [obj]:
            key = (item._meta.label, item.pk)
            if key not in seen:
                seen.add(key)
                out.append(item)
    return out


def before_state():
    owned = ours()
    flat = with_parents([obj for group in owned.values() for obj in group])
    policy_bindings = list(PolicyBinding.objects.filter(policy__name__startswith=NS + "-"))
    return {
        "setup": {s.name: {"types": [str(t.aaguid) for t in s.device_type_restrictions.all()],
                           "uv": s.user_verification, "rk": s.resident_key_requirement}
                  for s in AuthenticatorWebAuthnStage.objects.all()},
        "sign_in": {s.name: {"types": [str(t.aaguid) for t in s.webauthn_allowed_device_types.all()],
                             "uv": s.webauthn_user_verification, "threshold": s.last_auth_threshold}
                    for s in AuthenticatorValidateStage.objects.all()},
        "owned": json.loads(serializers.serialize("json", flat + policy_bindings)),
        "groups": [name for name in (SETTINGS["apple_group"], SETTINGS["invitation_issuer_group"],
                                     SETTINGS["tablet_issuer_group"]) if name and Group.objects.filter(name=name).exists()],
        # P173: which providers carried the device claim, and which groups had the callers' role.
        "claim_providers": [p.pk for p in OAuth2Provider.objects.filter(property_mappings__name=f"{NS}-device-claim")],
        "caller_groups": [str(g.pk) for g in Group.objects.filter(roles__name=CALLER_ROLE)],
        # K16c: the passkey sign-in steps' own bindings get re_evaluate_policies; their value before.
        "validate_bindings": {str(b.pk): {"re": b.re_evaluate_policies, "mode": b.policy_engine_mode}
                              for b in FlowStageBinding.objects.filter(stage_id__in=pks(AuthenticatorValidateStage))},
    }


def gate_policy(kind):
    policy, _ = ExpressionPolicy.objects.update_or_create(name=f"{NS}-{kind}", defaults={
        "expression": render(kind), "execution_logging": False})
    deny, _ = DenyStage.objects.update_or_create(name=f"{NS}-deny-{kind}", defaults={"deny_message": MESSAGES[kind]})
    return policy, deny


def command_policy():
    """The ERP's calls (CONTRACT.md, section 8): the command policy, bound only to the application
    `<namespace>-commands` (no provider, no launch address: never in anyone's library), whose access check
    (`check_access`) any signed-in account may run for itself; the policy checks the caller and acts only on that
    call. No permission is given to anyone."""
    from authentik.core.models import Application
    policy, _ = ExpressionPolicy.objects.update_or_create(name=f"{NS}-command", defaults={
        "expression": render("command"), "execution_logging": False})
    app, _ = Application.objects.update_or_create(slug=COMMAND_APP, defaults={
        "name": "App keys: the ERP's calls", "provider": None, "meta_launch_url": "", "open_in_new_tab": False,
        "policy_engine_mode": "all"})
    PolicyBinding.objects.filter(policy=policy).exclude(target=app).delete()
    PolicyBinding.objects.filter(target=app).exclude(policy=policy).delete()
    PolicyBinding.objects.update_or_create(target=app, policy=policy, defaults={
        "order": 0, "enabled": True, "negate": False, "failure_result": False, "timeout": 30})
    Role.objects.filter(name=CALLER_ROLE).delete()
    return policy


def device_claim():
    """The scope mapping of the claim unformat_device (scope "openid", which every sign-in of the ERP asks for) on the
    providers the profile names, and on no other."""
    mapping, _ = ScopeMapping.objects.update_or_create(name=f"{NS}-device-claim", defaults={
        "scope_name": "openid", "description": "", "expression": render("claim")})
    named = []
    for name in CLAIM_PROVIDERS:
        provider = OAuth2Provider.objects.filter(name=name).first()
        if provider is None:
            fail(f"device_claim_providers names a provider that does not exist: {name!r}")
        conflicts = claim_conflicts(provider)
        if conflicts:
            fail(f"other scope mappings of {name!r} write {LIB['DEVICE_CLAIM']}: " + ", ".join(conflicts))
        named.append(provider.pk)
        provider.property_mappings.add(mapping)
    for provider in OAuth2Provider.objects.filter(property_mappings=mapping).exclude(pk__in=named):
        provider.property_mappings.remove(mapping)
    return mapping


def bind_gate(flow, order, kind):
    policy, deny = gate_policy(kind)
    binding, _ = FlowStageBinding.objects.update_or_create(target=flow, stage=deny, order=order, defaults={
        "evaluate_on_plan": False, "re_evaluate_policies": True, "policy_engine_mode": "all"})
    # Negated, failure result true: the deny step stays (refuses) unless the gate returns True; an error refuses.
    PolicyBinding.objects.update_or_create(target=binding, policy=policy, defaults={
        "order": 0, "enabled": True, "negate": True, "failure_result": True, "timeout": 30})
    PolicyBinding.objects.filter(target=binding).exclude(policy=policy).delete()
    return binding


def enrollment_flow(app_types, slug=None, name="ERP Mobile enrollment", title="Set up your ERP Mobile key"):
    """The app's enrollment flow; the tablet's flow (P173) has the same steps and gates, shared."""
    flow, _ = Flow.objects.update_or_create(slug=slug or FLOW, defaults={
        "name": name, "title": title, "designation": "enrollment",
        "authentication": "require_unauthenticated", "denied_action": "message"})
    invitation, _ = InvitationStage.objects.update_or_create(name=f"{NS}-invitation", defaults={
        "continue_flow_without_invitation": False})
    setup, _ = AuthenticatorWebAuthnStage.objects.update_or_create(name=f"{NS}-create-key", defaults={
        "friendly_name": "ERP Mobile key", "user_verification": "required", "resident_key_requirement": "required",
        "authenticator_attachment": None, "hints": [], "max_attempts": 3})
    setup.device_type_restrictions.set(app_types)
    fields = []
    for order, key, label in ((0, LIB["PROMPT_ATTESTATION"], "Key attestation (sent by the app)"),
                              (1, LIB["PROMPT_CLIENT_DATA"], "Key client data (sent by the app)")):
        prompt, _ = Prompt.objects.update_or_create(name=f"{NS}-{key.replace('_', '-')}", defaults={
            "field_key": key, "label": label, "type": "text", "required": True, "placeholder": "",
            "initial_value": "", "order": order, "sub_text": ""})
        fields.append(prompt)
    attestation, _ = PromptStage.objects.update_or_create(name=f"{NS}-attestation")
    attestation.fields.set(fields)
    attestation.validation_policies.clear()
    FlowStageBinding.objects.filter(target=flow).exclude(order__in=(10, 15, 20, 30, 40)).delete()
    for order, stage in ((10, invitation), (20, setup), (30, attestation)):
        FlowStageBinding.objects.filter(target=flow, order=order).exclude(stage=stage).delete()
        FlowStageBinding.objects.update_or_create(target=flow, stage=stage, order=order, defaults={
            "evaluate_on_plan": False, "re_evaluate_policies": True, "policy_engine_mode": "all"})
    for order, kind in ((15, "invitation"), (40, "enrolled")):
        FlowStageBinding.objects.filter(target=flow, order=order).exclude(stage__name=f"{NS}-deny-{kind}").delete()
        bind_gate(flow, order, kind)
    return flow


def credentials():
    """Ways to sign in that never meet a flow: app passwords and API tokens of people, the proxy outposts reading an
    Authorization header, OAuth grants that take a user name and a token, and what is signed in already."""
    from authentik.core.models import AuthenticatedSession, Token
    from authentik.flows.models import FlowToken
    from authentik.providers.oauth2.models import AccessToken, OAuth2Provider, RefreshToken
    from authentik.providers.proxy.models import ProxyProvider
    people = Token.objects.including_expired().filter(user__type="internal", intent__in=("app_password", "api"))
    return {
        "people_tokens": [t for t in people.select_related("user") if not t.user.is_superuser],
        "admin_tokens": [t for t in people.select_related("user") if t.user.is_superuser],
        "header_proxies": list(ProxyProvider.objects.filter(intercept_header_auth=True)),
        "user_grants": [p for p in OAuth2Provider.objects.all()
                        if {"client_credentials", "password"} & set(p.grant_types or [])],
        # People only: service accounts' sessions and tokens are what the stacks run on, and stay.
        "sessions": AuthenticatedSession.objects.filter(user__type="internal"),
        "refresh": RefreshToken.objects.filter(user__type="internal"),
        "access": AccessToken.objects.filter(user__type="internal"),
        "flow_tokens": FlowToken.objects.filter(user__type="internal"),
    }


def report_credentials():
    found = credentials()
    out("people's app passwords and API tokens (never deleted here):", len(found["people_tokens"]),
        "| administrators':", len(found["admin_tokens"]))
    out("proxy providers reading an Authorization header:", [p.name for p in found["header_proxies"]] or "none")
    out("providers whose grants take a user name and token (client_credentials or password):",
        [p.name for p in found["user_grants"]] or "none",
        "(a program with a name and an app password gets a token there; not changed here)")
    out("people signed in already: sessions", found["sessions"].count(), "| refresh tokens", found["refresh"].count(),
        "| access tokens", found["access"].count(), "| flow tokens", found["flow_tokens"].count())


def close_static_credentials(before):
    """Full phase: the header setting of every proxy goes off (authentik 2026.8.7 uses it only for how its gateway
    answers an unknown header: the grants decide, and stay as they are); and, unless the profile says
    end_existing_sign_ins false, every sign-in made before the rule ends (sessions, people's OAuth tokens, flow
    tokens). App passwords and API tokens stay, everybody's: app-passwords/ has the rule for them (P360)."""
    found = credentials()
    before["header_proxies"] = [p.pk for p in found["header_proxies"]]
    for provider in found["header_proxies"]:
        provider.intercept_header_auth = False
        provider.save(update_fields=["intercept_header_auth"])
    if PROFILE.get("end_existing_sign_ins", True):
        before["sign_ins_ended"] = {k: found[k].count() for k in ("sessions", "refresh", "access", "flow_tokens")}
        for key in ("sessions", "refresh", "access", "flow_tokens"):
            found[key].delete()


def restrict_stages(with_apple, apple_only, gated, alone):
    """Gated passkey steps admit "Unknown devices" (our app) and Apple; a step that no gate follows (in an exempt or
    recovery flow, or bound nowhere) admits Apple only, so an unknown key never enters where no gate decides. The
    steps in `alone` are another tool's and stay as they are."""
    for stage in AuthenticatorWebAuthnStage.objects.exclude(name=f"{NS}-create-key").exclude(pk__in=alone):
        stage.device_type_restrictions.set(with_apple if stage.pk in gated else apple_only)
        stage.user_verification = "required"
        stage.resident_key_requirement = "required"
        stage.save(update_fields=["user_verification", "resident_key_requirement"])
    for stage in AuthenticatorValidateStage.objects.exclude(pk__in=alone):
        if "webauthn" in stage.device_classes:
            stage.webauthn_allowed_device_types.set(with_apple if stage.pk in gated else apple_only)
            stage.webauthn_user_verification = "required"
        stage.last_auth_threshold = "seconds=0"
        stage.save(update_fields=["webauthn_user_verification", "last_auth_threshold"])


def apply():
    plan = flows_plan()
    ungated = [slug for slug, (state, _) in plan.items() if state == "ungated"]
    if ungated and PHASE == "full":
        fail("these flows sign people in without a check; gate them or list them in exempt_flows with the reason: "
             + "; ".join(f"{slug} ({plan[slug][1]})" for slug in ungated))
    with_apple, app_only = device_types(True), device_types(False)
    apple_only = [t for t in with_apple if str(t.aaguid) != UNKNOWN_DEVICE_TYPE_AAGUID]
    before = before_state()
    with transaction.atomic():
        for name in (SETTINGS["apple_group"], SETTINGS["invitation_issuer_group"], SETTINGS["tablet_issuer_group"]):
            if not name:
                continue
            group, _ = Group.objects.get_or_create(name=name)
            if group.is_superuser:
                fail(f"group {name!r} must not be an administrator group")
        if PHASE == "full":
            restrict_stages(with_apple, apple_only, gated_stage_pks(plan), stages_left_alone())
            close_static_credentials(before)
            for slug, (state, detail) in plan.items():
                if state == "authorize":
                    bind_authorize(Flow.objects.get(slug=slug))
                    continue
                if state != "gate":
                    continue
                for kind, binding in detail:
                    gate = existing_gate(binding, kind)
                    gate = bind_gate(binding.target, gate.order if gate else gate_order(binding), kind)
                    if kind == "signin":
                        bind_handle(binding)
                    if kind == "signin" or (kind == "setup" and slug in SETTINGS["setup_login_flows"]):
                        # The suspension gate right after the sign-in gate (and after the setup gate of a flow that
                        # signs in after a new key), so a suspended person is told so before the sign-in step.
                        after = existing_gate(gate, "suspended")
                        bind_gate(gate.target, after.order if after else gate_order(gate), "suspended")
            device_claim()
            # Only where the gates enforce it: in the enrollment phase people still sign in the old way, so a
            # suspension would answer OK and stop nothing.
            command_policy()
        enrollment_flow(app_only)
        enrollment_flow(app_only, TABLET_FLOW, "ERP Mobile tablet enrollment", "Set up your tablet's ERP Mobile key")
    print("BEFORE" + json.dumps(before))
    report()


def rollback():
    before = json.load(open(os.environ["APP_KEYS_BEFORE"]))
    alone = stages_left_alone()
    with transaction.atomic():
        owned = ours()
        PolicyBinding.objects.filter(policy__name__startswith=NS + "-").delete()
        for provider in OAuth2Provider.objects.filter(property_mappings__name__startswith=NS + "-"):
            provider.property_mappings.remove(*provider.property_mappings.filter(name__startswith=NS + "-"))
        for key in ("bindings", "flow", "prompt_stages", "prompts", "invitation", "setup", "deny", "policies",
                    "mappings", "roles", "apps"):
            for obj in owned[key]:
                obj.delete()
        for item in serializers.deserialize("json", json.dumps(before["owned"])):
            item.save()
        for pk, value in before.get("validate_bindings", {}).items():
            FlowStageBinding.objects.filter(pk=pk).update(re_evaluate_policies=value["re"],
                                                          policy_engine_mode=value["mode"])
        claim = ScopeMapping.objects.filter(name=f"{NS}-device-claim").first()
        if claim is not None:
            for provider in OAuth2Provider.objects.filter(pk__in=before.get("claim_providers", [])):
                provider.property_mappings.add(claim)
        role = Role.objects.filter(name=CALLER_ROLE).first()
        if role is not None:
            # A role's permissions live in their own table, which the serialized role does not carry.
            role.assign_perms(["authentik_policies.view_policy"])
            role.groups.set(Group.objects.filter(pk__in=before.get("caller_groups", [])))
        for name, state in before["setup"].items():
            stage = AuthenticatorWebAuthnStage.objects.filter(name=name).first()
            if stage is None or stage.pk in alone:
                continue
            stage.device_type_restrictions.set(WebAuthnDeviceType.objects.filter(aaguid__in=state["types"]))
            stage.user_verification, stage.resident_key_requirement = state["uv"], state["rk"]
            stage.save(update_fields=["user_verification", "resident_key_requirement"])
        for name, state in before["sign_in"].items():
            stage = AuthenticatorValidateStage.objects.filter(name=name).first()
            if stage is None or stage.pk in alone:
                continue
            stage.webauthn_allowed_device_types.set(WebAuthnDeviceType.objects.filter(aaguid__in=state["types"]))
            stage.webauthn_user_verification, stage.last_auth_threshold = state["uv"], state["threshold"]
            stage.save(update_fields=["webauthn_user_verification", "last_auth_threshold"])
        for name in (SETTINGS["apple_group"], SETTINGS["invitation_issuer_group"], SETTINGS["tablet_issuer_group"]):
            group = Group.objects.filter(name=name).first() if name else None
            if group is not None and name not in before["groups"] and not group.users.exists():
                group.delete()
        from authentik.providers.proxy.models import ProxyProvider
        ProxyProvider.objects.filter(pk__in=before.get("header_proxies", [])).update(intercept_header_auth=True)
    out("rolled back")
    report()


def inspect():
    from authentik.core.models import User
    from authentik.events.models import Event
    name = os.environ.get("APP_KEYS_USER", "")
    user = User.objects.filter(username=name).first()
    if user is None:
        fail("no such person")
    out("person", user.username, "active", user.is_active, "Apple group", LIB["_apple_member"](user, SETTINGS))
    records = (user.attributes or {}).get(LIB["RECORDS"], {})
    for device in WebAuthnDevice.objects.filter(user=user).order_by("pk"):
        out("key", device.pk, repr(device.name), "aaguid", device.aaguid, "type",
            device.device_type.description if device.device_type else None, "made", device.created_on.isoformat(),
            "last used", device.last_used.isoformat() if device.last_used else None)
        record = records.get(str(device.pk))
        if record:
            out("  record", {k: record.get(k) for k in ("verified_at", "request", "security_level", "boot_state",
                                                        "kind")})
        if device.attestation_certificate_pem:
            leaf = LIB["leaf_from_pem"](device.attestation_certificate_pem)
            out("  stored certificate", leaf.subject.rfc4514_string(), "| issuer", leaf.issuer.rfc4514_string(),
                "| serial", format(leaf.serial_number, "x"))
            try:
                kd = LIB["key_description"](leaf)
                out("  attestation extension", {"security": kd["attestation_security_level"],
                                                "packages": kd["packages"], "digests": kd["digests"],
                                                "boot_state": kd.get("boot_state"),
                                                "locked": kd.get("device_locked")})
            except LIB["Refused"] as refused:
                out("  attestation extension:", refused.code)
        else:
            out("  stored certificate: none (attestation 'none' or not kept)")
        try:
            verdict = LIB["judge_device"](LIB["_device_view"](device), settings=SETTINGS,
                                          apple_member=LIB["_apple_member"](user, SETTINGS), record=record,
                                          mac=LIB["_mac"])
            out("  verdict now: accepted as", verdict)
        except LIB["Refused"] as refused:
            out("  verdict now: refused,", refused.code)
    for event in Event.objects.filter(action="custom_app_keys", user__pk=user.pk).order_by("-created")[:10]:
        context = {k: v for k, v in (event.context or {}).items() if k not in ("http_request", "geo", "asn")}
        out("decision", event.created.isoformat(), context.get("gate"), context.get("result"),
            {k: context.get(k) for k in ("code", "format", "security_level", "boot_state", "signing_digests",
                                         "chain", "anchor_sha256", "revocation", "kinds") if k in context})


check_instance()
if MODE == "inspect":
    inspect()
elif MODE == "check":
    report()
elif MODE == "dump":
    dump()
elif MODE == "apply":
    apply()
elif MODE == "rollback":
    rollback()
else:
    fail("unknown mode")
