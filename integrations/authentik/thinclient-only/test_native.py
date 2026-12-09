"""Run in `ak shell` on a throwaway authentik of the release we run (or the test one): everything is rolled back.

Builds a sign-in flow and a recovery flow with login stages, applies thinclient_only_access.py and checks that a member
of the group is refused unless the request comes from a gate address, that nobody else is touched, that a rerun adds
nothing, that add_member ends sessions and refuses an administrator, and that rollback removes everything it made.
"""
import json
import tempfile
from pathlib import Path
from uuid import uuid4

from django.db import transaction
from django.test import RequestFactory
from authentik.core.models import Group, User
from authentik.flows.models import Flow, FlowDesignation, FlowStageBinding
from authentik.policies.engine import PolicyEngine
from authentik.policies.types import PolicyRequest
from authentik.stages.deny.models import DenyStage
from authentik.stages.user_login.models import UserLoginStage

HERE = Path(globals().get("THINCLIENT_ONLY_DIR", "/data/thinclient-only"))
module = {}
exec(compile((HERE / "thinclient_only_access.py").read_text(), "thinclient_only_access.py", "exec"), module)
passed = []


def check(condition, name):
    assert condition, name
    passed.append(name)


class Rollback(Exception):
    pass


def refused(binding, user, address):
    """Does the refusal stage run for this person from this address (as the flow executor evaluates it)?"""
    http = RequestFactory().get("/", REMOTE_ADDR=address)
    http.user = user
    request = PolicyRequest(user)
    request.http_request = http
    request.context["pending_user"] = user
    engine = PolicyEngine(binding, user, http)
    engine.use_cache = False
    engine.request = request
    engine.build()
    return engine.passing


try:
    with transaction.atomic():
        tag = uuid4().hex[:8]
        gate = "10.0.1.250"
        login = UserLoginStage.objects.create(name="login-" + tag)
        flows = []
        for designation in (FlowDesignation.AUTHENTICATION, FlowDesignation.RECOVERY):
            f = Flow.objects.create(slug=f"{designation}-{tag}", name=designation, title=designation,
                                    designation=designation)
            FlowStageBinding.objects.create(target=f, stage=login, order=100)
            flows.append(f)
        profile = {"group": "Thin client only " + tag, "gate_addresses": [gate],
                   "policy": "ns-thinclient-only-outside-" + tag, "stage": "ns-thinclient-only-refused-" + tag}
        staff = User.objects.create(username="staff-" + tag, name="staff", type="internal")
        member = User.objects.create(username="member-" + tag, name="member", type="internal")
        admin = User.objects.create(username="admin-" + tag, name="admin", type="internal")
        admin.ak_groups.add(Group.objects.create(name="admins-" + tag, is_superuser=True))

        p = module["plan"](profile)
        check(p["problems"] == [], "plan finds no problems")
        check(sum(1 for c in p["changes"] if c.endswith("refusal before the login stage")) >= 2,
              "plan binds the refusal in both new flows")
        receipt = Path(tempfile.mkdtemp()) / "receipt.json"
        result = module["apply"](profile, receipt)
        check(result["problems"] == [] and receipt.exists(), "apply writes the receipt and checks clean")
        stage = DenyStage.objects.get(name=profile["stage"])
        bindings = {f.slug: FlowStageBinding.objects.get(target=f, stage=stage) for f in flows}
        check(all(b.order == 99 and not b.evaluate_on_plan and b.re_evaluate_policies for b in bindings.values()),
              "the refusal sits just before the login stage, evaluated when it runs")
        busy = Flow.objects.create(slug="busy-" + tag, name="busy", title="busy", designation=FlowDesignation.AUTHENTICATION)
        other = DenyStage.objects.create(name="other-" + tag)
        FlowStageBinding.objects.create(target=busy, stage=other, order=99)
        FlowStageBinding.objects.create(target=busy, stage=login, order=100)
        module["apply"](profile, receipt)
        check(FlowStageBinding.objects.get(target=busy, stage=stage).order == 98,
              "with another stage right before the login stage, the refusal takes the nearest free position")
        check("thin clients" in stage.deny_message, "the refusal says why in plain words")

        out = module["add_member"](profile, member.username)
        check(out["member"] == member.username and set(out["ended"]) == {"sessions", "access_tokens", "refresh_tokens"},
              "add_member joins the group and ends sessions and tokens")
        for slug, b in bindings.items():
            check(refused(b, member, "203.0.113.7"), f"{slug}: a member from an outside address is refused")
            check(refused(b, member, "10.0.1.9"), f"{slug}: a member from another internal address is refused")
            check(not refused(b, member, gate), f"{slug}: a member through the gate signs in")
            check(not refused(b, staff, "203.0.113.7"), f"{slug}: a person outside the group is never refused")
        try:
            module["add_member"](profile, admin.username)
            check(False, "an administrator is refused")
        except RuntimeError:
            check(not admin.ak_groups.filter(name=profile["group"]).exists(), "an administrator is not put in the group")
        module["remove_member"](profile, member.username)
        check(not refused(bindings[flows[0].slug], member, "203.0.113.7"), "a removed member signs in anywhere again")

        count = FlowStageBinding.objects.filter(stage=stage).count()
        module["apply"](profile, receipt)
        check(FlowStageBinding.objects.filter(stage=stage).count() == count, "a rerun adds nothing")

        late = Flow.objects.create(slug="late-" + tag, name="late", title="late", designation=FlowDesignation.ENROLLMENT)
        FlowStageBinding.objects.create(target=late, stage=login, order=50)
        check(any(x.startswith(late.slug) for x in module["check"](profile)), "a new flow without the refusal is reported")

        check(module["rollback"](receipt) == {"restored": True}, "rollback removes what apply made")
        check(not DenyStage.objects.filter(name=profile["stage"]).exists()
              and not Group.objects.filter(name=profile["group"]).exists(), "the stage and the group are gone again")
        raise Rollback
except Rollback:
    pass
check(not User.objects.filter(username__endswith="-" + tag).exists()
      and not Flow.objects.filter(slug__endswith="-" + tag).exists(), "all throwaway objects rolled back")
print(json.dumps({"passed": len(passed), "checks": passed}, indent=1))
