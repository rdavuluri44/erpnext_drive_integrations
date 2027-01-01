"""phone_signin.py and the phones' keys' own tool (app-keys/, P173) on one REAL authentik: who runs after whom (P422). Only on a throwaway one.

    SIGNIN_PAGE_THROWAWAY=yes ak shell -c "exec(open('/phone-signin/test_with_app_keys.py').read())"

Needs /app-keys with configure_app_keys.py. test_guards.py tries each guard; here both tools run as an operator runs them: apply, apply again, check,
rollback. Written with AI assistance (Claude).
"""
from pathlib import Path as _Path

exec(compile(_Path('/phone-signin/test_guards.py').read_text().split("\nprint('the rules of the phones")[0], '/phone-signin/test_guards.py', 'exec'))

import contextlib  # noqa: E402
import io  # noqa: E402

UNKNOWN = '00000000-0000-0000-0000-000000000000'
EXAMPLE = json.loads(_Path('/app-keys/app-keys.example.json').read_text())
THEIRS = {**EXAMPLE, 'expect_base_url': BASE, 'device_claim_providers': ['page-erp'], 'end_existing_sign_ins': False,
          'settings': {**EXAMPLE['settings'], 'counter_route': 'parity',
                       'exempt_flows': {**EXAMPLE['settings']['exempt_flows'], 'initial-setup': "authentik's own first start"}}}


def app_keys(mode, **more):
    """One run of their tool, as its wrapper starts it: (its lines, its error or None)."""
    given = {'APP_KEYS_MODE': mode, 'APP_KEYS_PROFILE': json.dumps(THEIRS), 'APP_KEYS_SOURCE_B64': base64.b64encode(SOURCE.encode()).decode(), **more}
    said, error = io.StringIO(), None
    with mock.patch.dict(os.environ, given), contextlib.redirect_stdout(said):
        try:
            exec(compile(_Path('/app-keys/configure_app_keys.py').read_text(), 'configure_app_keys.py', 'exec'), {'__name__': 'configure_app_keys'})
        except SystemExit as stop:
            error = str(stop)
    return said.getvalue().splitlines(), error


def again(lines):
    return [line for line in lines if 'AGAIN' in line]


def our_flows():
    """Our three flows with every step, stage and rule, as text."""
    rows, texts = [], dict(ExpressionPolicy.objects.values_list('pk', 'expression'))
    for step in FlowStageBinding.objects.filter(target__slug__in=OURS).select_related('target', 'stage').order_by('target__slug', 'order'):
        rows.append([step.target.slug, step.order, step.stage.name, step.re_evaluate_policies, step.policy_engine_mode,
                     [(b.policy.name, texts.get(b.policy_id), b.order, b.enabled, b.negate, b.failure_result)
                      for b in PolicyBinding.objects.filter(target=step.pbm_uuid).select_related('policy').order_by('order', 'policy__name')]])
    return rows


def opened(browser):
    """This browser opens the business system."""
    tab = Tab()
    tab.web = browser
    tab.open()
    tab.on()
    return bool(tab.code) or str(getattr(tab, 'landed', '')).startswith(BACK)


def both():
    staff, old, provider, brand = build()
    for aaguid in (UNKNOWN, *THEIRS['settings']['apple_aaguids'], APP_KEY):
        WebAuthnDeviceType.objects.get_or_create(aaguid=aaguid, defaults={'description': 'test'})
    for step in FlowStageBinding.objects.filter(target=old):          # their tool puts its steps between
        FlowStageBinding.objects.filter(pk=step.pk).update(order=step.order * 10)
    for name in ('page-eligible', 'page-gate'):
        policy = ExpressionPolicy.objects.get(name=name)
        ExpressionPolicy.objects.filter(pk=policy.pk).update(expression=policy.expression.replace(f'"{GOOGLE}"', f'"{GOOGLE}", "{APP_KEY}"').replace(f"'{GOOGLE}'", f"'{GOOGLE}', '{APP_KEY}'"))
    PolicyBinding.objects.filter(policy__name='page-handle').delete()
    callers = Group.objects.create(name='callers')
    erp = User.objects.create(username='erp-calls', name='erp-calls', type='service_account')
    erp.groups.add(callers)
    ann = person('ann@staff.example', staff)
    key = AppKey(ann)
    WebAuthnDevice.objects.filter(pk=key.row.pk).update(device_type=WebAuthnDeviceType.objects.get(aaguid=UNKNOWN))          # as authentik files our app's keys
    places, phone = Path(tempfile.mkdtemp()), tools['phone']
    eligible = ExpressionPolicy.objects.get(name='page-eligible').expression
    profile = {'expect_base_url': BASE, 'signin_flow': OLD, 'site': SITE, 'public_key': PUBLIC, 'caller_group': 'callers', 'login_rules': {'page-eligible': read(eligible)}}
    claims = {'expect_base_url': BASE, 'providers': ['page-erp'], 'login_flows': [OLD, 'computer-signin'], 'gate_addresses': [THIN], 'desktop_gate_addresses': [DESKTOP]}

    # ---------- 1: theirs, ours, their check ----------
    lines, error = app_keys('apply')
    check(error is None, f'their apply goes through {error or ""}')
    receipt = next(line for line in lines if line.startswith('BEFORE'))[len('BEFORE'):]
    phone['apply'](profile, places / 'phone.json')
    theirs = PropertyMapping.objects.get(name='app-keys-device-claim').scopemapping          # the login claim's tool wants it read by a person first
    claims['reviewed_mappings'] = {theirs.name: hashlib.sha256(theirs.expression.encode()).hexdigest()}
    tools['claim']['apply'](claims, places / 'claim.json')
    check(phone['check'](profile) == [], f'our check is empty {phone["check"](profile)}')
    lines, error = app_keys('check')
    check(error is None and again(lines) == [], f'case 1: their check has nothing to say about our flows {error or ""} {again(lines)}')
    check(go(ann, key) == ann.username or print(told(), flush=True), 'and a computer is signed in')

    # ---------- 2: theirs again after ours ----------
    was = our_flows()
    lines, error = app_keys('apply')
    check(error is None and our_flows() == was, f'case 2: their second apply goes through and our flows are as they were {error or ""}')
    check(again(lines) == [] and phone['check'](profile) == [] and go(ann, key) == ann.username, f'and the way is still open {again(lines)} {phone["check"](profile)}')

    # ---------- 4: unlocking, and a second computer ----------
    first = Browser()
    check(go(ann, key, pc=first) == ann.username and opened(first), 'case 4: a desk is signed in and opens the business system')
    n, r, _, _ = finger(ann.username, key)
    behind = Browser()
    said = behind.step('computer-unlock')
    f = next(row['initial_value'] for row in said['fields'] if row['field_key'] == 'browser')
    behind.step('computer-unlock', {'component': 'ak-stage-prompt', 'browser': f, 'note': note(r, f, 'unlock'), 'number': n})
    check(behind.who() == ann.username, 'the unlock learns who it is')
    check(first.who() == ann.username and opened(first), "and leaves the desk's session")
    second = Browser(DESKTOP)
    check(go(ann, key, pc=second) == ann.username and first.who() == ann.username, 'a sign-in at a second computer ends nothing by itself')
    check(opened(second) and first.who() is None and second.who() == ann.username, 'but when it opens its first application the older computer is out')

    # ---------- 3: their rollback and their apply, without ours ----------
    (places / 'theirs.json').write_text(receipt)
    lines, error = app_keys('rollback', APP_KEYS_BEFORE=str(places / 'theirs.json'))
    check(error is None, f'their rollback goes through {error or ""}')
    check(go(ann, key) is None and not command(erp, 'standing'), 'case 3: after their rollback our way is closed')
    lines, error = app_keys('apply')
    check(error is None, f'their apply after it goes through {error or ""}')
    check(go(ann, key) is None and not command(erp, 'standing') and phone['check'](profile) != [], 'and our way stays closed, though their rules stand again')
    check(len(again(app_keys('check')[0])) == 2, f'their check says whose tool runs again {again(app_keys("check")[0])}')
    phone['apply'](profile, places / 'phone.json')
    check(phone['check'](profile) == [] and command(erp, 'standing') and go(ann, key) == ann.username, f'until our own apply has run {phone["check"](profile)}')
    check(again(app_keys('check')[0]) == [], 'and their check is content again')


try:
    both()
finally:
    _Path('/tmp/numbers').write_text('\n'.join(numbers) + '\n')
    errors = [json.dumps(e.context, default=str)[-700:] for e in Event.objects.filter(action='policy_exception')]
    check(errors == [], f'no rule broke {errors[:3]}')
print('NATIVE_OK' if not failed else 'NATIVE_FAILED', len(passed), len(failed))
