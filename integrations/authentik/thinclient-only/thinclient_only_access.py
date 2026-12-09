"""The "thin client only" group: its members sign in only through our thin clients (P193; owner, 6 and 9 December 2026).

Run inside `ak shell` on an existing authentik. Load this file, then call one of:

    plan(profile)                         # what would change; changes nothing
    apply(profile, receipt_path)          # writes the before-state receipt first, then changes
    check(profile)                        # [] when the live state matches the profile
    rollback(receipt_path)                # removes exactly what apply made
    add_member(profile, username)         # joins the group, and ends the person's sign-in sessions and tokens
    remove_member(profile, username)      # leaves the group

The profile (no secrets) names the objects:

    {"group": "Thin client only", "gate_addresses": ["10.0.1.250"],
     "policy": "<namespace>-thinclient-only-outside", "stage": "<namespace>-thinclient-only-refused"}

How it works: a thin client sends the sign-in host to the sign-in gate (integrations/headscale/signin-gate.compose.yml),
a private-network node only thin clients may reach, which passes the connection to the proxy from one fixed internal
address. The proxy hands authentik that address as the client's. So "the request came from a gate address" means
"from one of our thin clients" (any of them: the images are not tied to a person).

What apply changes:
1. Creates the group (no superuser rights, no parents).
2. Creates an expression policy: true when the person being signed in is in the group and the request did not come
   from a gate address.
3. Creates a deny stage with a plain message, bound with that policy at the nearest free position before the login
   stage of every flow that logs a person in (sign-in, recovery, enrollment). Bound with "evaluate when the stage runs", so the person is
   known. A person outside the group never meets it.

Other ways in, and how each is closed (also in docs/guides/thin-client-only.md):
- an authentik session or token from before joining: add_member ends them;
- the applications' own sessions (business system, Drive, chat, mail): the SOP ends them when a person joins;
- a new flow that logs people in: check() lists it (every flow with a login stage must have the refusal);
- a hand edit of the policy: plan/apply refuse to overwrite it, check() reports it.
"""
import json
from pathlib import Path

from django.db import transaction
from authentik.core.models import Group, User
from authentik.flows.models import Flow, FlowStageBinding
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
from authentik.stages.deny.models import DenyStage
from authentik.stages.user_login.models import UserLoginStage

EXPRESSION = ('# P193: true (the sign-in is refused) when the person is in the "thin client only" group and the request\n'
              '# did not come through the sign-in gate. Made by thinclient_only_access.py; do not edit by hand.\n'
              'user = request.context.get("pending_user") or request.user\n'
              'if not user or not getattr(user, "pk", None):\n'
              '    return False\n'
              'if not user.ak_groups.filter(name={group}).exists():\n'
              '    return False\n'
              'return str(ak_client_ip) not in {gates}\n')
MESSAGE = ('This account signs in only on the company\'s thin clients. Use a thin client, or ask the administrator.')


def expression(profile):
    return EXPRESSION.format(group=json.dumps(profile["group"]), gates=json.dumps(sorted(profile["gate_addresses"])))


def login_bindings():
    """Every flow binding of a login stage: the flows that log a person in."""
    return list(FlowStageBinding.objects.filter(stage__in=UserLoginStage.objects.all()).select_related("target"))


def _deny_binding(flow, stage):
    return FlowStageBinding.objects.filter(target=flow, stage=stage).first()


def snapshot(profile):
    group = Group.objects.filter(name=profile["group"]).first()
    policy = ExpressionPolicy.objects.filter(name=profile["policy"]).first()
    stage = DenyStage.objects.filter(name=profile["stage"]).first()
    flows = {}
    for b in login_bindings():
        deny = _deny_binding(b.target, stage) if stage else None
        flows[b.target.slug] = {"login_order": b.order, "refusal": bool(deny),
                                "refusal_before_login": bool(deny and deny.order < b.order)}
    return {"profile": profile, "group_existed": group is not None,
            "members": sorted(u.username for u in group.users.all()) if group else [],
            "policy_existed": policy is not None, "policy_expression": policy.expression if policy else None,
            "stage_existed": stage is not None, "flows": flows}


def _problems(profile, snap):
    problems = []
    if not profile.get("gate_addresses"):
        problems.append("no gate address: every member would be refused everywhere")
    group = Group.objects.filter(name=profile["group"]).first()
    if group and (group.is_superuser or group.parents.exists()):
        problems.append("the group exists with superuser rights or parents")
    if snap["policy_existed"] and snap["policy_expression"] != expression(profile) \
            and not snap["policy_expression"].startswith("# P193:"):
        problems.append("a policy of that name exists and was not made by this tool; refusing to overwrite it")
    if not snap["flows"]:
        problems.append("no flow logs anyone in: nothing to bind")
    return problems


def free_order_before(flow, login_order):
    """The nearest free position before the login stage (other stages may sit right before it). Where that lands
    before the person is known (a flow that makes a new account), the refusal does nothing: a new account is not in
    the group."""
    taken = set(FlowStageBinding.objects.filter(target=flow).values_list("order", flat=True))
    order = login_order - 1
    while order in taken:
        order -= 1
    return order


def plan(profile):
    snap = snapshot(profile)
    changes = []
    if not snap["group_existed"]:
        changes.append("create group " + profile["group"])
    if snap["policy_expression"] != expression(profile):
        changes.append(("update" if snap["policy_existed"] else "create") + " policy " + profile["policy"])
    if not snap["stage_existed"]:
        changes.append("create deny stage " + profile["stage"])
    for slug, flow in snap["flows"].items():
        if not flow["refusal"]:
            changes.append(slug + ": refusal before the login stage")
    return {"problems": _problems(profile, snap), "changes": changes}


def apply(profile, receipt_path):
    receipt = Path(receipt_path)
    if receipt.exists():
        before = json.loads(receipt.read_text())["before"]   # a rerun keeps the original before-state
        if before["profile"] != profile:
            raise RuntimeError("the receipt was written for a different profile")
    else:
        before = snapshot(profile)
        problems = _problems(profile, before)
        if problems:
            raise RuntimeError("; ".join(problems))
        receipt.write_text(json.dumps({"before": before}, indent=2) + "\n")
        receipt.chmod(0o600)
    with transaction.atomic():
        problems = _problems(profile, snapshot(profile))
        if problems:
            raise RuntimeError("; ".join(problems))
        Group.objects.get_or_create(name=profile["group"], defaults={"is_superuser": False})
        policy, _ = ExpressionPolicy.objects.get_or_create(name=profile["policy"],
                                                           defaults={"expression": expression(profile)})
        if policy.expression != expression(profile):
            policy.expression = expression(profile)
            policy.save(update_fields=["expression"])
        stage, _ = DenyStage.objects.get_or_create(name=profile["stage"], defaults={"deny_message": MESSAGE})
        for login in login_bindings():
            if _deny_binding(login.target, stage):
                continue
            binding = FlowStageBinding.objects.create(
                target=login.target, stage=stage, order=free_order_before(login.target, login.order),
                evaluate_on_plan=False, re_evaluate_policies=True, policy_engine_mode="all")
            PolicyBinding.objects.create(target=binding, policy=policy, order=0, enabled=True, negate=False,
                                         failure_result=True)   # an error in the check refuses, never admits
    return {"applied": True, "problems": check(profile)}


def rollback(receipt_path):
    before = json.loads(Path(receipt_path).read_text())["before"]
    profile = before["profile"]
    with transaction.atomic():
        stage = DenyStage.objects.filter(name=profile["stage"]).first()
        if stage:
            FlowStageBinding.objects.filter(stage=stage).delete()   # its policy bindings go with it
            if not before["stage_existed"]:
                stage.delete()
        policy = ExpressionPolicy.objects.filter(name=profile["policy"]).first()
        if policy and not before["policy_existed"]:
            policy.delete()
        elif policy:
            policy.expression = before["policy_expression"]
            policy.save(update_fields=["expression"])
        group = Group.objects.filter(name=profile["group"]).first()
        if group and not before["group_existed"]:
            group.delete()
    after = snapshot(profile)
    return {"restored": all(not f["refusal"] for f in after["flows"].values())
            and after["group_existed"] == before["group_existed"] and after["policy_existed"] == before["policy_existed"]}


def check(profile):
    snap = snapshot(profile)
    problems = []
    if not snap["group_existed"]:
        problems.append("the group does not exist")
    if snap["policy_expression"] != expression(profile):
        problems.append("the policy is missing or differs from the profile")
    if not snap["stage_existed"]:
        problems.append("the deny stage does not exist")
    for slug, flow in snap["flows"].items():
        if not flow["refusal_before_login"]:
            problems.append(slug + " logs people in without the refusal before it")
    stage = DenyStage.objects.filter(name=profile["stage"]).first()
    if stage:
        for b in FlowStageBinding.objects.filter(stage=stage):
            bound = PolicyBinding.objects.filter(target=b)
            if [x.policy.name if x.policy else None for x in bound] != [profile["policy"]] \
                    or b.evaluate_on_plan or not b.re_evaluate_policies:
                problems.append(b.target.slug + ": the refusal is not bound as made")
    return problems


def end_sessions(user):
    """End the person's authentik sessions and the tokens its applications were given."""
    from authentik.core.models import AuthenticatedSession
    from authentik.providers.oauth2.models import AccessToken, RefreshToken
    counts = {"sessions": AuthenticatedSession.objects.filter(user=user).delete()[0],
              "access_tokens": AccessToken.objects.filter(user=user).delete()[0],
              "refresh_tokens": RefreshToken.objects.filter(user=user).delete()[0]}
    return counts


def add_member(profile, username):
    """Join the group; the person's sign-in sessions and tokens end, so the rule holds at once."""
    if check(profile):
        raise RuntimeError("the group's rule is not in place: " + "; ".join(check(profile)))
    with transaction.atomic():
        user = User.objects.get(username=username)
        if user.is_superuser or user.ak_groups.filter(is_superuser=True).exists():
            raise RuntimeError("an administrator is not put in the group (the admin screens would be locked out)")
        user.ak_groups.add(Group.objects.get(name=profile["group"]))
        ended = end_sessions(user)
    return {"member": username, "ended": ended}


def remove_member(profile, username):
    with transaction.atomic():
        user = User.objects.get(username=username)
        user.ak_groups.remove(Group.objects.get(name=profile["group"]))
    return {"removed": username}
