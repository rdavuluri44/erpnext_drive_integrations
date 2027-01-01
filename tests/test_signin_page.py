"""The page that asks for the passkey at once (P198): what needs no authentik. The flows themselves are tried on a real one, the page in real
browsers (integrations/authentik/signin-page/test_native.py and test_page.py, `.github/workflows/full-rights-real.yml`)."""
import importlib.util
import json
import types
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from tests.test_one_computer_session import sso

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('signin_page', ROOT / 'integrations/authentik/signin-page/signin_page.py')
page = importlib.util.module_from_spec(spec)
spec.loader.exec_module(page)
PROFILE = {'expect_base_url': 'https://sso.example.com', 'brand_domain': 'authentik-default', 'signin_flow': 'acme-login'}
ns = types.SimpleNamespace


def page_kept():
    return 'unformat/signin_next'


class Gone(Exception):
    pass


def rule(source, query='', agent='Mozilla/5.0', site='same-origin', method='GET', user=None, session=None, plan=None, proven=None, steps=(('login', True),), old=(True,)):
    """One of the rules, run as authentik runs it, with stand-ins for its modules."""
    keys = ns(SESSION_KEY_GET='get', SESSION_KEY_HISTORY='history', SESSION_KEY_PLAN='plan')
    session = {} if session is None else session
    session['get'] = {'next': query}
    http = ns(META={k: v for k, v in (('HTTP_USER_AGENT', agent), ('HTTP_SEC_FETCH_SITE', site)) if v is not None}, session=session, method=method,
              user=ns(is_authenticated=bool(user), pk=user))

    def logout(request):
        request.session.clear()
        request.user = ns(is_authenticated=False)
    bindings = [ns(stage_id='room'), *(ns(stage_id=stage, says=says) for stage, says, *_ in steps)]

    class Again:                                # the marker of a step whose rules are asked when it comes
        pass
    markers = [Again(), *(ns() if fixed else Again() for _, _, *fixed in steps)]

    class Engine:                               # authentik's own is asked in test_native.py
        def __init__(self, step, person, request):
            self.step, self.request = step, ns(context={})

        def build(self):
            return ns(result=ns(passing=self.step.says, messages=['its text']))
    logins = ns(objects=ns(filter=lambda pk: ns(exists=lambda: pk == 'login'), values=lambda *names: []))
    request = ns(http_request=http, context={'flow_plan': ns(context={} if plan is None else plan, bindings=bindings, markers=markers), **({'pending_user': ns(pk=proven, is_active=proven != 'off')} if proven else {})})
    scope = {'request': request, 'ak_message': lambda text: session.__setitem__('said', text)}
    olds = ns(objects=ns(filter=lambda **asked: [ns(stage_id='login', says=says) for says in old]))
    with mock.patch.dict('sys.modules', {'authentik': ns(), 'authentik.policies': ns(), 'authentik.policies.engine': ns(PolicyEngine=Engine), 'authentik.stages': ns(),
                                         'authentik.stages.user_login': ns(), 'authentik.stages.user_login.models': ns(UserLoginStage=logins), 'authentik.core': ns(), 'authentik.core.middleware': ns(SESSION_KEY_IMPERSONATE_USER='acts'), 'authentik.flows': ns(), 'authentik.flows.markers': ns(ReevaluateMarker=Again), 'authentik.flows.models': ns(FlowStageBinding=olds), 'authentik.flows.views': ns(), 'authentik.flows.views.executor': keys, 'django': ns(),
                                         'django.contrib': ns(), 'django.contrib.auth': ns(logout=logout), 'django.contrib.auth.models': ns(AnonymousUser=lambda: ns(is_authenticated=False, pk=None)), 'authentik.providers': ns(), 'authentik.providers.oauth2': ns(),
                                         'authentik.providers.oauth2.views': ns(), 'authentik.providers.oauth2.views.authorize': ns(SESSION_KEY_LAST_LOGIN_UID='last')}):
        exec('def handler(request):\n' + '\n'.join('    ' + line for line in source.splitlines()) + '\nresult = handler(request)', scope)
    return scope['result'], http, request


class Rules(unittest.TestCase):
    def test_only_what_shows_that_it_is_a_browser_gets_the_new_page(self):
        self.assertFalse(rule(page.WAY, '/application/o/authorize/?a=1')[0])
        for agent, site in (('Dalvik/2.1.0 (Linux; U; Android 15)', None), (None, None), ('', 'same-origin'), ('okhttp/4.12', 'same-origin'), ('Mozilla/5.0', None),
                            ('Mozilla/5.0', 'cross-site'), ('Mozilla/5.0', 'none'), ('Mozilla/5.0', 'same-site')):
            self.assertTrue(rule(page.WAY, '/application/o/authorize/?a=1', agent, site)[0], (agent, site))

    def test_an_outside_readers_browser_gets_the_name(self):
        self.assertTrue(rule(page.WAY, '/application/o/authorize/?a=1&way=email')[0])
        self.assertFalse(rule(page.WAY, 'https://evil.example/?way=email')[0])

    def test_an_outside_readers_browser_goes_into_their_own_flow(self):
        session = {}
        self.assertTrue(rule(page.READER, '/application/o/authorize/?a=1&way=email', session=session)[0])
        self.assertEqual(session[page_kept()], '/application/o/authorize/?a=1&way=email', 'for "Use email instead" there')
        for query, user, noted in (('/a?way=email', None, False), ('/a?way=email&prompt=login', None, True), ('/a?way=email&prompt=login', 'ann', False)):
            session = {}
            self.assertTrue(rule(page.READER, query, user=user, session=session)[0])
            self.assertEqual('last' in session, noted, 'asked anew on purpose: once, not twice')
        for query, agent, site in (('/a?a=1', 'Mozilla/5.0', 'same-origin'), ('https://evil.example/?way=email', 'Mozilla/5.0', 'same-origin'), ('/a?way=email', 'okhttp/4.12', 'same-origin'),
                                   ('/a?way=email', 'Mozilla/5.0', None), ('/a?way=email', 'Mozilla/5.0', 'cross-site'), ('/a?way=email&way=x', 'Mozilla/5.0', 'same-origin')):
            session = {}
            self.assertFalse(rule(page.READER, query, agent, site, session=session)[0], (query, agent, site))
            self.assertNotIn(page_kept(), session)

    def test_the_outside_readers_steps_stand_only_where_their_tool_is_named(self):
        without, named = page.checked(PROFILE), page.checked({**PROFILE, 'outside_readers': 'outside-reader'})
        self.assertNotIn('reader', page._sources(without))
        self.assertIn('reader', page._sources(named))
        one = lambda pk: ns(pk=pk)
        rules, behind = {k: one(k) for k in page.RULES}, {'key': [], 'before': [{'stage': None, 'rules': []}], 'login': [{'stage': 'login', 'rules': []}]}
        old = page._wanted('page', one('key'), one('lead'), one('refused'), rules, behind)
        new = page._wanted('page', one('key'), one('lead'), one('refused'), rules, behind, (one('theirs'), one('proven'), one('phones'), one('answer')))
        self.assertEqual([s['stage'] for s in old], ['lead', 'key', 'refused', 'refused', 'login'])
        self.assertEqual([s['stage'] for s in new], ['theirs', 'lead', 'key', 'phones', 'theirs', 'refused', 'refused', 'login'])
        staff = [s for i, s in enumerate(new) if i not in (0, 3, 4)]
        self.assertEqual([s for s in staff if s['stage'] != 'key'], [s for s in old if s['stage'] != 'key'], 'every other step for the staff is as it was')
        said = lambda step: [(r['policy'], r['negate'], r['failure_result']) for r in step['rules']]
        self.assertEqual(said(new[2]), [*said(old[1]), ('answer', True, True)], 'the staff\'s step is left out for the answer of a reader\'s phone only, and stays on an error')
        self.assertEqual(said(new[3]), [('begin', False, True), ('answer', False, False)], 'the readers\' step takes that answer only, and nothing on an error')
        self.assertEqual((new[2]['invalid_response_action'], new[3]['invalid_response_action']), ('retry', 'restart'))
        for step, policy in ((new[0], 'reader'), (new[4], 'proven')):
            self.assertEqual([(r['policy'], r['negate'], r['failure_result']) for r in step['rules']], [(policy, False, False)], 'on an error the step is left out')

    def test_opening_the_page_ends_no_login(self):
        for query, anybody in (('/a?anybody=1', True), ('/a?prompt=login', True), ('/a?max_age=600', False), ('/a', False), ('//evil/?anybody=1', False)):
            for method in ('GET', 'POST'):
                session = {'plan': 'mine', 'kept': 1}
                done, http, _ = rule(page.BEGIN, query, user='ann', session=session, method=method)
                self.assertTrue(done)
                self.assertEqual(http.user.is_authenticated, not anybody, query)
                self.assertEqual((session['plan'], session['kept'], 'last' in session), ('mine', 1, False), 'the login itself is untouched')

    def test_only_another_persons_proven_key_ends_it(self):
        for user, proven, ends in (('ann', 'ben', True), ('ann', 'ann', False), (None, 'ben', False)):
            session = {'kept': 1, 'last': 'x'}
            said, _, request = rule(page.ROOM, '/a', user=user, proven=proven, session=session)
            self.assertFalse(said, 'no refusal')
            self.assertEqual('kept' not in session, ends)
            if ends:
                self.assertEqual(session, {'get': {'next': '/a'}, 'last': 'x', 'plan': request.context['flow_plan']}, 'only where the person was going is kept')
        session = {'acts': 'ann'}
        rule(page.ROOM, '/a', user='ann', proven='ann', session=session)
        self.assertNotIn('acts', session, 'an administrator who acted as her')

    def test_a_no_on_the_login_step_comes_before_anything_ends(self):
        for steps, proven, refused, text in (((('login', False),), 'ben', True, False), ((('block', False), ('login', False)), 'ben', True, False), ((('login', True),), None, True, False),
                                             ((), 'ben', True, False), ((('block', True), ('login', True)), 'ben', True, False),
                                             ((('block', False, 'comes whatever its rules say'), ('login', True)), 'ben', True, False)):
            session = {'kept': 1}
            said, _, _ = rule(page.ROOM, '/a', user='ann', proven=proven, session=session, steps=steps)
            self.assertEqual((said, 'kept' in session, 'said' in session), (refused, True, text), steps)
        self.assertFalse(rule(page.ROOM, '/a', proven='ben', steps=(('block', True), ('login', True)))[0], 'nobody is signed in: the step in between speaks for itself')
        self.assertTrue(rule(page.ROOM, '/a', proven='ben', steps=(('login', False),))[0], 'the no of the login step refuses always')
        session = {'plan': 'mine'}
        said, http, _ = rule(page.ROOM, '/a', user='ann', proven='off', session=session)
        self.assertTrue(said, 'an account that is switched off is refused here')
        self.assertTrue(http.user.is_authenticated, 'and ends nobody\'s login')
        for old in ((False,), (True, False), ()):
            session = {'kept': 1}
            self.assertTrue(rule(page.ROOM, '/a', user='ann', proven='ben', session=session, old=old)[0], 'the old flow says no, or lets nobody in any more')
            self.assertIn('kept', session)
        self.assertIn('target__slug="acme-login"', page._sources(page.checked(PROFILE))['room'])
        session = {'kept': 1}
        self.assertFalse(rule(page.ROOM, '/a', user='ann', proven='ben', session=session, steps=(('block', False), ('login', True)))[0])
        self.assertNotIn('kept', session, 'a step between that does not come')

    def test_what_a_rule_on_the_login_step_may_read(self):
        for text in ('request.context.get("pending_user")', 'ctx.get("auth_method_args") or {}', 'request.user.groups', 'context["flow_plan"].context'):
            self.assertIsNone(page.ELSE.search(text), text)
        for text in ('request.http_request.user', 'request.obj.stage', 'plan.bindings[0]', 'context["auth_method"] == "auth_mfa"', "context.get('auth_method')", 'plan.flow_pk', 'ak_client_ip',
                     'ak_call_policy("x")', 'ak_create_jwt(user, "x", [])', 'ctx[PLAN_CONTEXT_METHOD]', 'ctx.get("pending_user_identifier")'):
            self.assertIsNotNone(page.ELSE.search(text), text)

    def test_a_rule_on_the_login_step_is_named_with_the_text_that_was_read(self):
        self.assertEqual(page.checked(PROFILE)['login_rules'], {})
        self.assertEqual(page.checked({**PROFILE, 'login_rules': {'x': 'a' * 64}})['login_rules'], {'x': 'a' * 64})
        for wrong in ({'x': 'yes'}, {'x': None}, ['x'], 'x'):
            with self.assertRaises(ValueError):
                page.checked({**PROFILE, 'login_rules': wrong})

    def test_an_answer_to_a_forgotten_page_is_a_new_question(self):
        kept = {'goauthentik.io/stages/authenticator_validate/device_challenges': [1]}
        self.assertEqual(rule(page.BEGIN, '/a', method='POST')[1].method, 'GET')
        self.assertEqual(rule(page.BEGIN, '/a', method='POST', plan=kept)[1].method, 'POST')

    def test_the_way_back_stays_on_this_service(self):
        for to in ('/application/o/authorize/?a=1', '/if/user/'):
            self.assertEqual(rule(page.BACK, to)[2].context['flow_plan'].context['redirect'], to)
        for to in ('https://evil.example/', '//evil.example', '/\\evil.example', '/a b', '/a\n', '', None, 'javascript:alert(1)'):
            self.assertNotIn('redirect', rule(page.BACK, to)[2].context['flow_plan'].context, to)
        self.assertEqual(rule(page.BACK, None, session={'unformat/signin_next': '/kept'})[2].context['flow_plan'].context['redirect'], '/kept')


class Words(unittest.TestCase):
    def test_the_texts_agreed_with_the_owner(self):
        self.assertEqual((page.SAID, page.ASK, page.OTHER), ('Not signed in.', 'Show QR', 'Use email instead'))
        css = page.css(page.checked(PROFILE))
        for text in ('"Not signed in."', '"Show QR"', 'ak-brand-links li:last-child', '[part="locale-select"]'):
            self.assertIn(text, css)
        self.assertEqual(css.count('{'), css.count('}'))
        self.assertNotRegex(css, '[<>&]', 'authentik escapes these in the page: the rule would be lost')

    def test_the_link_shows_on_the_outside_readers_page_too(self):
        line = 'body:not(:has(ak-flow-executor[slug="cloud-signin"]%s)) ak-brand-links'
        self.assertIn(line % '', page.css(page.checked(PROFILE)))
        css = page.css(page.checked({**PROFILE, 'outside_readers': 'outside-reader'}))
        self.assertIn(line % ', ak-flow-executor[slug="outside-reader-signin"]', css)
        self.assertNotRegex(css, '[<>&]')

    def test_the_block_comes_and_goes(self):
        block = page.css(page.checked(PROFILE))
        once = page.css_with_block('.a {}', block)
        self.assertEqual(page.css_with_block(once, block), once)
        self.assertEqual(page.css_with_block(once, ''), '.a {}\n')
        self.assertEqual(page.css_with_block(None, ''), '')

    def test_a_bad_profile_is_refused(self):
        for bad in ({'expect_base_url': 'http://x'}, {'brand_domain': ''}, {'signin_flow': 'Bad Slug'}, {'name': 'acme-login'}, {'name': 'x"'}, {'other': 1}, {'answer_rules': 'x'}, {'outside_readers': 'Bad Name'}, {'outside_readers': None}, {'answer_rules': ['']}, {'signin_flow': 'cloud-signin-email'}):
            with self.assertRaises(ValueError, msg=bad):
                page.checked(PROFILE | bad)


class TheBusinessSystem(unittest.TestCase):
    def asked(self, user='Guest', cookies=None, guest=None):
        gone = []
        fake = ns(session=ns(user=user), request=ns(cookies=cookies or {}), form_dict={}, cache=ns(set_value=lambda *a, **k: None))
        with mock.patch.object(sso, 'frappe', fake), mock.patch.object(sso, 'redirect', gone.append), mock.patch.object(
                sso, 'get_oauth2_authorize_url', lambda provider, back: 'https://sso.example.com/authorize/?state=abc'):
            sso.start_signin(guest)
        return {k: v[0] for k, v in parse_qs(urlsplit(gone[0]).query).items()}

    def test_what_the_page_is_told(self):
        self.assertEqual(self.asked(), {'state': 'abc', 'max_age': '600', 'anybody': '1'})
        self.assertEqual(self.asked('ann@example.com'), {'state': 'abc', 'max_age': '600'}, 'asked again on purpose: the same person')
        self.assertEqual(self.asked(guest='1'), {'state': 'abc', 'prompt': 'login', 'anybody': '1'}, 'Guest on a thin client: the passkey anew')
        self.assertEqual(self.asked(cookies={sso.BY_NAME_COOKIE: '1'})['way'], 'email')
        self.assertNotIn('way', self.asked(cookies={sso.BY_NAME_COOKIE: '<x>'}))

    def test_a_page_that_stood_open_starts_once_more_and_not_in_circles(self):
        def callback(user='Guest', cookies=None, guest=None):
            cache = ns(get_value=lambda key: guest if key == sso.GUEST_KEY + sso.digest('s') else None)
            fake = ns(session=ns(user=user), request=ns(cookies=cookies or {}, path='/x', args={}), cache=cache, flags={}, AuthenticationError=PermissionError, conf={})
            with mock.patch.object(sso, 'frappe', fake), mock.patch.object(sso, 'consume_oauth_state', return_value=None), mock.patch.object(
                    sso, 'cookie') as kept, mock.patch.object(sso, 'redirect', side_effect=Gone) as gone, mock.patch.object(sso, 'enabled', return_value=True), mock.patch.object(sso, 'is_callback', return_value=True):
                try:
                    sso.callback.__wrapped__('c', 's') if hasattr(sso.callback, '__wrapped__') else sso.callback('c', 's')
                except Gone:
                    kept.assert_called_once_with(sso.AGAIN_COOKIE, '1', max_age=60)
                    return gone.call_args.args[0]
                except PermissionError:
                    return 'refused'
        self.assertEqual(callback(), sso.START)
        self.assertEqual(callback(guest=1), sso.START + '?guest=1', 'Guest stays Guest')
        self.assertEqual(callback(cookies={sso.AGAIN_COOKIE: '1'}), 'refused')
        self.assertEqual(callback(user='ann@example.com'), 'refused')


class FreshInstall(unittest.TestCase):
    def test_the_step_the_refusals_stand_on_is_in_the_configuration(self):
        entries = json.loads((ROOT / 'integrations/authentik/configuration.json').read_text(encoding='utf-8'))['entries']
        self.assertIn('cloud-recovery-deny', [e['identifiers'].get('name') for e in entries])
