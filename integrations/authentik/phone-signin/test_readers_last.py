"""The outside readers' tool put in last, beside all the other sign-in tools and with the new page already on, on one REAL authentik, and taken out
again (P414, P198, P173, P422). Only on a throwaway one.

    SIGNIN_PAGE_THROWAWAY=yes OUTSIDE_READER_THROWAWAY=yes ak shell -c "exec(open('/phone-signin/test_readers_last.py').read())"

The order is: the page off; the readers; then the page, the phones' keys, the browser block, "thin client only", the phone code and the login claim once
more; the page on. The same way back. Every apply runs twice, and the staff sign in after it. test_readers_first.py sets READERS_FIRST: the readers go in
right after the phones' keys, before the page is made. At the end of each round every tool is content at the same time. Written with AI assistance (Claude).
"""
from pathlib import Path as _Path

exec(compile(_Path('/phone-signin/test_with_app_keys.py').read_text().split('\ndef both():')[0], '/phone-signin/test_with_app_keys.py', 'exec'))

from authentik.core.models import Token, TokenIntents  # noqa: E402
from authentik.stages.invitation.models import Invitation  # noqa: E402

READERS = {'__name__': 'readers_test'}          # its passkey can be made in a flow, and it knows the steps of the link
exec(compile(_Path('/outside-reader/test_native.py').read_text().split('\ndef everything():')[0], '/outside-reader/test_native.py', 'exec'), READERS)
READER, CASE = 'meena@auditfirm.example', 'CASE-1'
FIRST = bool(globals().get('READERS_FIRST'))
WATCHED = (OLD, NEW, NEW + '-email', *OURS, 'outside-reader-signin', 'outside-reader-passkey')


def picture():
    """Every step of the sign-in flows with its rules, and who may open the applications; without numbers of order, which a tool may choose anew."""
    texts, rows = dict(ExpressionPolicy.objects.values_list('pk', 'expression')), {}

    def rules(target):
        return sorted((str(b.policy and b.policy.name), texts.get(b.policy_id, ''), str(b.group and b.group.name), b.enabled, b.negate, b.failure_result)
                      for b in PolicyBinding.objects.filter(target=target).select_related('policy', 'group'))
    for slug in WATCHED:
        rows[slug] = [(s.stage.name, s.evaluate_on_plan, s.re_evaluate_policies, s.policy_engine_mode, rules(s.pbm_uuid))
                      for s in FlowStageBinding.objects.filter(target__slug=slug).select_related('stage').order_by('order')]
    for app in Application.objects.all():
        rows[app.slug] = [app.policy_engine_mode, rules(app.pbm_uuid)]
    for flow in Flow.objects.filter(designation='authorization'):
        rows[flow.slug] = [flow.policy_engine_mode, rules(flow.pbm_uuid)]
    return rows


def differs(one, two):
    return sorted(k for k in {*one, *two} if one.get(k) != two.get(k))


def may_open(browser, client_id):
    """Whether this application's sign-in goes on; a way to the sign-in page is not open."""
    answer = browser.get('/application/o/authorize/?' + urlencode({'client_id': client_id, 'response_type': 'code', 'scope': 'openid', 'redirect_uri': BACK, 'state': 's'}))
    return answer.headers.get('Location', '').startswith(('/if/flow/page-to-app/', BACK + '?code='))


def app_key(user, odd=False):
    """The phone app's key as authentik files it. `odd`: the app signing itself in; else a phone that scanned a computer's QR."""
    key = AppKey(user)
    WebAuthnDevice.objects.filter(pk=key.row.pk).update(device_type=WebAuthnDeviceType.objects.get(aaguid=UNKNOWN))
    key.count = -1 if odd else 0
    return key


def readers_last():
    staff, old, provider, brand = build()
    readers, reader_kinds = READERS['module'], {*READERS['module']['ALLOWED_AAGUIDS'], *READERS['module']['PHONE_AAGUIDS']}
    for aaguid in {UNKNOWN, *THEIRS['settings']['apple_aaguids'], APP_KEY, *reader_kinds}:
        WebAuthnDeviceType.objects.get_or_create(aaguid=aaguid, defaults={'description': 'test'})
    for step in FlowStageBinding.objects.filter(target=old):          # the tools put their steps between
        FlowStageBinding.objects.filter(pk=step.pk).update(order=step.order * 10)
    for name in ('page-eligible', 'page-gate'):
        policy = ExpressionPolicy.objects.get(name=name)
        ExpressionPolicy.objects.filter(pk=policy.pk).update(expression=policy.expression.replace(f'"{APPLE}"', f'"{APPLE}", "{APP_KEY}"').replace(f"'{APPLE}'", f"'{APPLE}', '{APP_KEY}'"))
    PolicyBinding.objects.filter(policy__name='page-handle').delete()
    eligible = ExpressionPolicy.objects.get(name='page-eligible').expression

    # Two staff groups open the business system, one of them mail too; the third application is open to everybody who signed in.
    first, second = Group.objects.create(name='ERP staff'), Group.objects.create(name='ERP office')
    apple, _ = Group.objects.get_or_create(name='Apple Passwords Exception')
    for slug, groups in (('page-erp', (first, second)), ('page-mail', (first,)), ('page-open', ())):
        if slug != 'page-erp':
            Application.objects.create(slug=slug, name=slug, provider=OAuth2Provider.objects.create(
                name=slug, client_id=slug, grant_types=['authorization_code'], authorization_flow=provider.authorization_flow, authentication_flow=old,
                redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, BACK)]))
        for order, group in enumerate(groups):
            PolicyBinding.objects.create(target=Application.objects.get(slug=slug), group=group, order=order)
    Flow.objects.filter(pk=provider.authorization_flow_id).update(policy_engine_mode='all')          # as on a site: every tool's rule there holds on its own
    callers = Group.objects.create(name='callers')
    erp = User.objects.create(username='erp-calls', name='erp-calls', type='service_account')
    erp.groups.add(callers)
    token = Token.objects.create(identifier='readers-last-caller', user=erp, intent=TokenIntents.INTENT_API, expiring=False)
    ann, cleo, other = person('ann@staff.example', staff, first), person('cleo@staff.example', staff, second), person('other@staff.example', staff)
    barred = person('blocked-dan@staff.example', staff, first)
    qr, own, cleos, others, barreds = app_key(ann), app_key(ann, odd=True), app_key(cleo), app_key(other), app_key(barred)

    places, phone, block, thin, claim = Path(tempfile.mkdtemp()), *(tools[k] for k in ('phone', 'block', 'thin', 'claim'))
    gates = {'thin_gate_addresses': [THIN], 'desktop_gate_addresses': [DESKTOP]}
    others_end = {slug: 'test' for slug in ('page-erp', 'page-mail', 'page-open')}
    THIN_ONLY = {'group': 'Thin client only', 'gate_addresses': [THIN], 'policy': 'thinclient-only-outside', 'stage': 'thinclient-only-refused'}
    PHONE_CODE = {'expect_base_url': BASE, 'signin_flow': OLD, 'site': SITE, 'public_key': PUBLIC, 'caller_group': 'callers', 'login_rules': {'page-eligible': read(eligible)}}
    FROM_OUTSIDE = {'expect_base_url': BASE, 'site': SITE, 'public_key': PUBLIC, 'caller_group': 'callers', 'staff_groups': [first.name, second.name],
                    'other_groups': [staff.name, apple.name], 'erp_clients': ['page-erp'], 'applications': ['page-erp'], 'signin_flow': OLD, 'gate_addresses': [THIN, DESKTOP]}

    def with_readers():
        return Flow.objects.filter(slug='outside-reader-signin').exists()

    def page_profile():
        return {'expect_base_url': BASE, 'brand_domain': BRAND, 'signin_flow': OLD, 'login_rules': {'page-eligible': read(eligible)}, 'outside_readers': 'outside-reader' if with_readers() else ''}

    def block_profile():
        return {'expect_base_url': BASE, **gates, 'caller_group': 'callers', 'erp_clients': ['page-erp'], 'app_returns': {}, 'chat': False, 'ends_otherwise': others_end, 'apple_group': apple.name,
                **({'outside_readers': {'group': 'Outside Readers', 'staff': [first.name, second.name, staff.name, apple.name]}} if with_readers() else {})}

    def claim_profile():
        theirs = PropertyMapping.objects.get(name='app-keys-device-claim').scopemapping          # the login claim's tool wants it read by a person first
        there = [slug for slug in (OLD, NEW, 'computer-signin') if Flow.objects.filter(slug=slug).exists()]
        return {'expect_base_url': BASE, 'providers': ['page-erp'], 'login_flows': there, 'gate_addresses': [THIN], 'desktop_gate_addresses': [DESKTOP],
                'reviewed_mappings': {theirs.name: hashlib.sha256(theirs.expression.encode()).hexdigest()}}

    def keys_say():
        lines, error = app_keys('check')
        return [error] * bool(error) + [x for x in lines if any(word in x for word in ('NOT GATED', 'NOT CHECKED', 'MISSING', 'DIFFERS', 'AGAIN')) or 'ungated sign-in paths' in x and 'none' not in x]

    def keys_apply():
        lines, error = app_keys('apply')
        check(error is None, f'the phones\' keys: the apply goes through {error or ""}')

    def twice(name, run):
        """An apply, and the same once more, which changes nothing."""
        def both_times():
            run()
            was = picture()
            run()
            changed = differs(was, picture())
            check(changed == [], f'{name}: a second apply changes nothing {changed}')
        return both_times
    keys_apply = twice("the phones' keys", keys_apply)
    page_apply = twice('the page', lambda: module['apply'](page_profile(), places / 'page.json'))
    block_apply = twice('the browser block', lambda: block['apply'](block_profile(), places / 'block.json'))
    thin_apply = twice('thin client only', lambda: thin['apply'](THIN_ONLY, places / 'thin.json'))
    claim_apply = twice('the login claim', lambda: claim['apply'](claim_profile(), places / 'claim.json'))
    phone_apply = twice("the phone's code", lambda: phone['apply'](PHONE_CODE, places / 'phone.json'))
    readers_apply = twice('the readers', lambda: readers['apply'](FROM_OUTSIDE, places / 'readers.json'))

    def code_apply():
        phone_apply()
        claim_apply()

    def looks():
        """What every tool still has to say; {} when all are content."""
        said = {'keys': keys_say(), 'claim': claim['check'](claim_profile()), 'page': module['check'](page_profile()), 'block': block['check'](block_profile()),
                'thin': thin['check'](THIN_ONLY), 'phone': phone['check'](PHONE_CODE), 'readers': readers['check'](FROM_OUTSIDE) if with_readers() else []}
        return {k: v for k, v in said.items() if v}

    def let_in(tab, slug='page-erp'):
        return tab.who() and may_open(tab.web, slug)

    def signs_in(user, key, page):
        """In a fresh browser, with the name or on the page without one."""
        tab = Tab().open()
        return tab.on(None, key) if page else tab.on(user.username, key)

    def the_staff(when, page=False, code=True):
        """Staff as on any day: both groups, the phone app, a computer by the phone's code, and who may not."""
        tab = signs_in(ann, qr, page)
        check(tab.who() == ann.username and let_in(tab) and let_in(tab, 'page-mail') and let_in(tab, 'page-open') and tab.flows == [NEW if page else OLD],
              f'{when}: one of the staff signs in {"without a name" if page else "with the name"} and opens all three {tab.told()}')
        if page:
            tab = Tab().open().email().on(ann.username, qr)
            check(tab.who() == ann.username and let_in(tab), f'{when}: and by "Use email instead" {tab.told()}')
        tab = signs_in(cleo, cleos, page)
        check(tab.who() == cleo.username and let_in(tab) and not let_in(tab, 'page-mail'), f'{when}: one of the second group opens the business system, and not mail {tab.told()}')
        tab = signs_in(other, others, page)
        check(tab.who() == other.username and not let_in(tab), f'{when}: who is in neither group does not {tab.told()}')
        tab = signs_in(barred, barreds, page)
        check(tab.who() is None, f'{when}: who is refused stays refused {tab.told()}')
        mobile = App(ann.username, own)
        said = mobile.signin()
        check(said == 'back', f'{when}: the phone app signs in {said} {mobile.log}')
        got = go(ann, qr)
        check(got == (ann.username if code else None), f'{when}: the phone\'s code is {"open" if code else "closed"} {got} {told()}')

    def halfway(name=None, slug=None):
        """A browser that stands where the passkey is asked for."""
        tab = Tab().open()
        if slug and tab.flow != slug:
            tab.flow = slug
            tab.step()
        tab.on(name)
        assert tab.last.get('component') == 'ak-stage-authenticator-validate', tab.told()
        return tab

    # ---------- the order of a first installation, with the readers or without them, and the page on ----------
    keys_apply()
    if FIRST:
        readers_apply()
    claim_apply()
    page_apply()
    claim_apply()
    keys_apply()
    block_apply()
    thin_apply()
    page_apply()            # both put a refusal of their own into today's flow and into the page's; the page takes over where today's stand (signin-page/README.md, step 5)
    code_apply()
    left = looks()
    check(left == {}, f'the first installation: every tool is content {left}')
    module['switch_on'](page_profile())
    the_staff('before', page=True)
    before = picture()

    def readers_go_in():
        problems = readers['plan'](FROM_OUTSIDE)['problems']
        check(problems == [], f'the readers\' plan has no problem with all the others in place {problems}')

        # ---------- why the page goes off first: somebody halfway while its steps are made anew ----------
        waits, stopped = halfway(), halfway()
        page_apply()
        waits.on(None, qr)
        stopped.on(None, barreds)
        print('halfway on the page while it is made anew:', waits.told(), flush=True)
        check(waits.who() in (None, ann.username), 'halfway on the page while it is made anew: in, or to start again, and never as somebody else')
        check(stopped.who() is None, f'and who is refused is refused halfway too {stopped.told()}')
        the_staff('the page made anew', page=True)

        # ---------- the readers go in ----------
        waits = halfway()
        module['switch_off'](page_profile())
        check(waits.on(None, qr).who() == ann.username and let_in(waits), f'halfway on the page when it goes off: goes on {waits.told()}')
        the_staff('the page off')
        waits, stopped, on_page = halfway(ann.username), halfway(barred.username), halfway(slug=NEW)
        readers_apply()
        check(readers['check'](FROM_OUTSIDE) == [], f'the readers are in {readers["check"](FROM_OUTSIDE)}')
        check(waits.on(None, qr).who() == ann.username and let_in(waits), f'halfway with the name meanwhile: goes on {waits.told()}')
        check(stopped.on(None, barreds).who() is None, f'and who is refused is refused {stopped.told()}')
        check(on_page.on(None, qr).who() == ann.username and let_in(on_page), f'halfway on the page meanwhile: goes on {on_page.told()}')
        the_staff('the readers in', code=False)
        try:
            module['switch_on'](page_profile())
            said = ''
        except RuntimeError as error:
            said = str(error)
        check(said and not module['on'](page_profile()), f'the page does not go on before its own apply ({said[:160]})')
        for name, run in (('the page', page_apply), ('the phones\' keys', keys_apply), ('the browser block', block_apply), ('thin client only', thin_apply)):
            run()
            the_staff(f'after {name}', code=False)
        lines = app_keys('check')[0]
        check(all(any(f'flow {slug} own' in line for line in lines) for slug in ('outside-reader-signin', 'outside-reader-passkey')), 'the phones\' keys know both flows of the readers')
        code_apply()
        left = looks()
        print('after the first round:', left, flush=True)
        check(left == {}, f'one round is enough: every tool is content {left}')
        module['switch_on'](page_profile())
        check(looks() == {}, 'the page is on again and nothing is open')
        the_staff('all of it in', page=True)

    if not FIRST:
        readers_go_in()

    # ---------- somebody from outside ----------
    last = [0]

    def call(action, ways=('laptop',)):
        last[0], now = max(last[0] + 1, int(time.time() * 1000)), int(time.time())
        said = json.dumps({'action': action, 'user': READER, 'starts': now, 'ends': now + 86400, 'case': CASE, 'again': False, 'ways': list(ways), 'at': last[0]}, separators=(',', ':'))
        answer = Client().get('/api/v3/core/applications/outside-reader-commands/check_access/', HTTP_AUTHORIZATION='Bearer ' + token.key,
                              HTTP_X_UNFORMAT_OUTSIDE=base64.b64encode(said.encode()).decode() + '.' + signed('unformat-outside-1', SITE, said))
        return answer.status_code == 200 and answer.json().get('passing') is True

    def reads(key, name=None, office=False, **more):
        tab = Tab()
        if office:
            tab.web.defaults['REMOTE_ADDR'] = THIN
        return tab.open(**more).on(name, key)
    mark = lambda: User.objects.get(username=READER).attributes['unformat_outside']
    laptop, guests_phone = READERS['Passkey'](READERS['HELLO']), READERS['Passkey'](READERS['GOOGLE'])
    check(call('admit', ('laptop', 'office')), 'the business system lets somebody from outside in')
    for place, key, where in (('office', guests_phone, {'REMOTE_ADDR': THIN}), ('laptop', laptop, {})):
        check(call('invite', (place,)), f'and gets a link: {place}')
        READERS['walk'](Client(**where), 'outside-reader-passkey', key=key, query=f'itoken={Invitation.objects.get(name=mark()["link"]).pk}')
    check(bool(mark()['key'] and mark()['phone']), 'both passkeys are made')
    for how, signs in (('the own laptop, without a name', lambda: reads(laptop, way='email')), ('the own laptop, with the name', lambda: Tab().open().email().on(READER, laptop)),
                       ('a computer of ours, by QR', lambda: reads(guests_phone, office=True))):
        tab = signs()           # one after the other: a new sign-in of theirs ends the one before
        check(tab.who() == READER and 'outside-reader-signin' in tab.flows and let_in(tab) and not let_in(tab, 'page-mail') and not let_in(tab, 'page-open'),
              f'{how}: the business system opens and nothing else {tab.told()}')
    tab = reads(laptop)
    check(tab.who() is None, f'the laptop\'s passkey opens nothing on the page for everybody {tab.told()}')
    stays = reads(laptop, way='email')
    check(stays.who() == READER and let_in(stays), 'somebody from outside reads while the way back begins')
    the_staff('with somebody from outside', page=True)

    # ---------- the way back from here alone ----------
    module['switch_off'](page_profile())
    waits = halfway(ann.username)
    said = readers['rollback'](places / 'readers.json')
    check(said == 'rolled back', f'the readers\' way back has nothing to add {said}')
    groups = sorted(b.group.name for b in PolicyBinding.objects.filter(target=Application.objects.get(slug='page-erp'), group__isnull=False))
    check(groups == [second.name, first.name], f'both staff groups stand on the business system again, and at once {groups}')
    check(stays.who() is None and not may_open(stays.web, 'page-erp') and reads(laptop, name=READER).who() is None, 'somebody from outside is out, and does not come in again')
    check(waits.on(None, qr).who() == ann.username and let_in(waits), f'halfway with the name meanwhile: goes on {waits.told()}')
    the_staff('the readers out', code=False)
    for user, key, wanted in ((ann, qr, ann.username), (barred, barreds, None)):
        tab = halfway(slug=NEW).on(None, key)
        check(tab.who() == wanted, f'the page, not made anew yet, lets in whom it should: {user.username} {tab.told()}')
    for name, run in (('the page', page_apply), ('the phones\' keys', keys_apply), ('the browser block', block_apply), ('thin client only', thin_apply)):
        run()
        the_staff(f'back, after {name}', code=False)
    code_apply()
    left = looks()
    check(left == {}, f'back: every tool is content {left}')
    module['switch_on'](page_profile())
    the_staff('back', page=True)
    changed = [] if FIRST else differs(before, picture())
    check(changed == [], f'every flow and application is as it was before the readers came {changed}')
    kept = Group.objects.get(name='Outside Readers')
    check(not User.objects.get(username=READER).is_active and not PolicyBinding.objects.filter(group=kept).exists(), 'what stays: the account, switched off, and its group, which stands nowhere')


try:
    readers_last()
finally:
    errors = [json.dumps(e.context, default=str)[-700:] for e in Event.objects.filter(action='policy_exception')]
    check(errors == [], f'no rule broke {errors[:3]}')
print('NATIVE_OK' if not failed else 'NATIVE_FAILED', len(passed), len(failed))
