"""Apply the app-keys rule (P82) to an authentik instance. Run through `ak shell` by configure_app_keys.sh.

Modes (APP_KEYS_MODE):
  check     report only: which flows are gated, exempt or outside the rule, the stage settings, the groups and the
            passkeys by kind; changes nothing
  dump      print every flow, binding, policy and passkey stage as one DUMP line (the wrapper keeps it root-only)
  apply     render the policies, gate every passkey setup and sign-in step, set the stage restrictions, make the
            app's enrollment flow and the two groups; prints the before-state as one BEFORE line
  rollback  restore the before-state in the file named by APP_KEYS_BEFORE (inside the container)

Inputs: APP_KEYS_PROFILE (the deployment's JSON profile, see app-keys.example.json) and APP_KEYS_SOURCE_B64 (the
text of app_keys.py, base64). Names, counts and results only are printed; no secret is read or printed.

What it never touches: recovery-designation flows and the admin recovery link (`ak create_recovery_key`), which stay
the administrators' backup door; flows the profile lists as exempt (each with its reason); people's passkeys
(the gates delete a refused key only at the moment it is made).
"""
import base64
import json
import os

from django.core import serializers
from django.db import transaction

from authentik.core.models import Group
from authentik.flows.models import Flow, FlowStageBinding
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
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
from authentik.stages.user_login.models import UserLoginStage

MODE = os.environ.get("APP_KEYS_MODE", "check")
PROFILE = json.loads(os.environ["APP_KEYS_PROFILE"])
SOURCE = base64.b64decode(os.environ["APP_KEYS_SOURCE_B64"]).decode("utf-8")
LIB = {}
exec(compile(SOURCE, "app_keys.py", "exec"), LIB)
SETTINGS = LIB["settings_from"](PROFILE.get("settings", {}))
NS = SETTINGS["namespace"]
FLOW = SETTINGS["enrollment_flow"]
MESSAGES = {
    "signin": "APP_KEY_SIGNIN_REFUSED: Sign in with your key from the ERP Mobile app. "
              "Other passkeys, security keys and codes are not accepted.",
    "setup": "APP_KEY_PROVIDER_REFUSED: This passkey was not saved. Keys are made only by the ERP Mobile app "
             "(Apple Passwords only for people your administrator allows).",
    "invitation": "APP_KEY_INVITATION_REFUSED: This invitation cannot be used. Ask your administrator for a new one.",
    "enrolled": "APP_KEY_REFUSED: The key from this phone was not accepted and nothing was saved. "
                "Ask your administrator.",
}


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


def flows_plan():
    """For every flow: ('gate', [(kind, binding)...]) or ('exempt'|'recovery'|'none'|'ungated', reason)."""
    plan = {}
    setup_pks, validate_pks, login_pks = (pks(AuthenticatorWebAuthnStage), pks(AuthenticatorValidateStage),
                                          pks(UserLoginStage))
    for flow in Flow.objects.all().order_by("slug"):
        bindings = list(FlowStageBinding.objects.filter(target=flow).select_related("stage").order_by("order"))
        stages = [b for b in bindings if not is_ours(b.stage)]
        setups = [b for b in stages if b.stage_id in setup_pks]
        validates = [b for b in stages if b.stage_id in validate_pks]
        logins = [b for b in stages if b.stage_id in login_pks]
        if flow.slug == FLOW:
            plan[flow.slug] = ("enrollment", "the app's own enrollment flow")
        elif flow.designation == "recovery":
            plan[flow.slug] = ("recovery", "recovery flows stay outside the rule (administrators' backup door)")
        elif flow.slug in SETTINGS["exempt_flows"]:
            plan[flow.slug] = ("exempt", SETTINGS["exempt_flows"][flow.slug])
        elif setups or validates:
            plan[flow.slug] = ("gate", [("setup", b) for b in setups] + [("signin", b) for b in validates])
        elif logins:
            plan[flow.slug] = ("ungated", "signs a person in without a passkey step")
        else:
            plan[flow.slug] = ("none", "")
    return plan


def gate_order(binding):
    """A free order right after `binding` and before the next stage of its flow."""
    later = FlowStageBinding.objects.filter(target=binding.target, order__gt=binding.order).order_by("order").first()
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
    later = FlowStageBinding.objects.filter(target=binding.target, order__gt=binding.order).order_by("order").first()
    if later is not None and later.stage_id == deny.pk:
        return later
    return None


def report():
    plan = flows_plan()
    for slug, (state, detail) in plan.items():
        if state == "gate":
            for kind, binding in detail:
                gated = existing_gate(binding, kind) is not None
                out("flow", slug, kind, "after", binding.stage.name, "| gated" if gated else "| NOT GATED")
        elif state != "none":
            out("flow", slug, state, "|", detail)
    ungated = [slug for slug, (state, _) in plan.items() if state == "ungated"]
    out("ungated sign-in paths:", ungated or "none")
    for stage in AuthenticatorWebAuthnStage.objects.all().order_by("name"):
        out("setup", stage.name, "uv", stage.user_verification, "types",
            sorted(t.description for t in stage.device_type_restrictions.all()))
    for stage in AuthenticatorValidateStage.objects.all().order_by("name"):
        out("sign-in", stage.name, "classes", stage.device_classes, "uv", stage.webauthn_user_verification,
            "threshold", stage.last_auth_threshold, "types",
            sorted(t.description for t in stage.webauthn_allowed_device_types.all()))
    flow = Flow.objects.filter(slug=FLOW).first()
    out("enrollment flow", FLOW, "present" if flow else "missing")
    for name in (SETTINGS["apple_group"], SETTINGS["invitation_issuer_group"]):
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
    for kind in ("signin", "setup", "invitation", "enrolled"):
        policy = ExpressionPolicy.objects.filter(name=f"{NS}-{kind}").first()
        if policy is not None:
            out("policy", policy.name, "current" if policy.expression == render(kind) else "DIFFERS from this profile")
    return plan


def dump():
    objects = [*Flow.objects.all(), *FlowStageBinding.objects.all(), *PolicyBinding.objects.all(),
               *ExpressionPolicy.objects.all(), *AuthenticatorWebAuthnStage.objects.all(),
               *AuthenticatorValidateStage.objects.all(), *DenyStage.objects.all(), *InvitationStage.objects.all(),
               *PromptStage.objects.all(), *Prompt.objects.all()]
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
    flow = Flow.objects.filter(slug=FLOW).first()
    return {
        "flow": [flow] if flow else [],
        "bindings": list(FlowStageBinding.objects.filter(stage__name__startswith=NS + "-")),
        "policies": list(ExpressionPolicy.objects.filter(name__startswith=NS + "-")),
        "deny": list(DenyStage.objects.filter(name__startswith=NS + "-")),
        "invitation": list(InvitationStage.objects.filter(name__startswith=NS + "-")),
        "setup": list(AuthenticatorWebAuthnStage.objects.filter(name__startswith=NS + "-")),
        "prompt_stages": list(PromptStage.objects.filter(name__startswith=NS + "-")),
        "prompts": list(Prompt.objects.filter(name__startswith=NS + "-")),
    }


def before_state():
    owned = ours()
    flat = [obj for group in owned.values() for obj in group]
    policy_bindings = list(PolicyBinding.objects.filter(policy__name__startswith=NS + "-"))
    return {
        "setup": {s.name: {"types": [str(t.aaguid) for t in s.device_type_restrictions.all()],
                           "uv": s.user_verification, "rk": s.resident_key_requirement}
                  for s in AuthenticatorWebAuthnStage.objects.all()},
        "sign_in": {s.name: {"types": [str(t.aaguid) for t in s.webauthn_allowed_device_types.all()],
                             "uv": s.webauthn_user_verification, "threshold": s.last_auth_threshold}
                    for s in AuthenticatorValidateStage.objects.all()},
        "owned": json.loads(serializers.serialize("json", flat + policy_bindings)),
        "groups": [name for name in (SETTINGS["apple_group"], SETTINGS["invitation_issuer_group"])
                   if Group.objects.filter(name=name).exists()],
    }


def gate_policy(kind):
    policy, _ = ExpressionPolicy.objects.update_or_create(name=f"{NS}-{kind}", defaults={
        "expression": render(kind), "execution_logging": False})
    deny, _ = DenyStage.objects.update_or_create(name=f"{NS}-deny-{kind}", defaults={"deny_message": MESSAGES[kind]})
    return policy, deny


def bind_gate(flow, order, kind):
    policy, deny = gate_policy(kind)
    binding, _ = FlowStageBinding.objects.update_or_create(target=flow, stage=deny, order=order, defaults={
        "evaluate_on_plan": False, "re_evaluate_policies": True, "policy_engine_mode": "all"})
    # Negated, failure result true: the deny step stays (refuses) unless the gate returns True; an error refuses.
    PolicyBinding.objects.update_or_create(target=binding, policy=policy, defaults={
        "order": 0, "enabled": True, "negate": True, "failure_result": True, "timeout": 30})
    PolicyBinding.objects.filter(target=binding).exclude(policy=policy).delete()
    return binding


def enrollment_flow(app_types):
    flow, _ = Flow.objects.update_or_create(slug=FLOW, defaults={
        "name": "ERP Mobile enrollment", "title": "Set up your ERP Mobile key", "designation": "enrollment",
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


def apply():
    plan = flows_plan()
    ungated = [slug for slug, (state, _) in plan.items() if state == "ungated"]
    if ungated:
        fail("these flows sign people in without a passkey step; gate them or list them in exempt_flows with the "
             "reason: " + ", ".join(ungated))
    with_apple, app_only = device_types(True), device_types(False)
    before = before_state()
    with transaction.atomic():
        for name in (SETTINGS["apple_group"], SETTINGS["invitation_issuer_group"]):
            group, _ = Group.objects.get_or_create(name=name)
            if group.is_superuser:
                fail(f"group {name!r} must not be an administrator group")
        for stage in AuthenticatorWebAuthnStage.objects.exclude(name=f"{NS}-create-key"):
            stage.device_type_restrictions.set(with_apple)
            stage.user_verification = "required"
            stage.resident_key_requirement = "required"
            stage.save(update_fields=["user_verification", "resident_key_requirement"])
        for stage in AuthenticatorValidateStage.objects.all():
            if "webauthn" in stage.device_classes:
                stage.webauthn_allowed_device_types.set(with_apple)
                stage.webauthn_user_verification = "required"
            stage.last_auth_threshold = "seconds=0"
            stage.save(update_fields=["webauthn_user_verification", "last_auth_threshold"])
        for slug, (state, detail) in plan.items():
            if state != "gate":
                continue
            for kind, binding in detail:
                gate = existing_gate(binding, kind)
                bind_gate(binding.target, gate.order if gate else gate_order(binding), kind)
        enrollment_flow(app_only)
    print("BEFORE" + json.dumps(before))
    report()


def rollback():
    before = json.load(open(os.environ["APP_KEYS_BEFORE"]))
    with transaction.atomic():
        owned = ours()
        PolicyBinding.objects.filter(policy__name__startswith=NS + "-").delete()
        for key in ("bindings", "flow", "prompt_stages", "prompts", "invitation", "setup", "deny", "policies"):
            for obj in owned[key]:
                obj.delete()
        for item in serializers.deserialize("json", json.dumps(before["owned"])):
            item.save()
        for name, state in before["setup"].items():
            stage = AuthenticatorWebAuthnStage.objects.filter(name=name).first()
            if stage is None:
                continue
            stage.device_type_restrictions.set(WebAuthnDeviceType.objects.filter(aaguid__in=state["types"]))
            stage.user_verification, stage.resident_key_requirement = state["uv"], state["rk"]
            stage.save(update_fields=["user_verification", "resident_key_requirement"])
        for name, state in before["sign_in"].items():
            stage = AuthenticatorValidateStage.objects.filter(name=name).first()
            if stage is None:
                continue
            stage.webauthn_allowed_device_types.set(WebAuthnDeviceType.objects.filter(aaguid__in=state["types"]))
            stage.webauthn_user_verification, stage.last_auth_threshold = state["uv"], state["threshold"]
            stage.save(update_fields=["webauthn_user_verification", "last_auth_threshold"])
        for name in (SETTINGS["apple_group"], SETTINGS["invitation_issuer_group"]):
            group = Group.objects.filter(name=name).first()
            if group is not None and name not in before["groups"] and not group.users.exists():
                group.delete()
    out("rolled back")
    report()


check_instance()
if MODE == "check":
    report()
elif MODE == "dump":
    dump()
elif MODE == "apply":
    apply()
elif MODE == "rollback":
    rollback()
else:
    fail("unknown mode")
