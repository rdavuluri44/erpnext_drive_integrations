"""App passwords end by themselves on a REAL authentik (P360). Only on a throwaway one: it makes accounts and tokens.

    APP_PASSWORDS_THROWAWAY=yes ak shell -c "PART = 'before'; exec(open('/app-passwords/test_native.py').read())"

PART "before" runs on an older release and installs the rule there; then the same database is started with the pinned image, so its
migrations run with the trigger in place. "short" and "refuse" ask through authentik's own API; "restart" after a restart of the server;
"by_hand": somebody switches the trigger off; "off" puts it back and takes it off as the tool does. The copy of the database and a renamed column: test_copy.sql. `.github/workflows/full-rights-real.yml` runs it.
Written with AI assistance (Claude).
"""
import json
import os
import time
from datetime import timedelta
from pathlib import Path

from django.test import Client
from django.utils import timezone

from authentik.core.models import Group, Token, TokenIntents, User
from authentik.events.models import Event

if os.environ.get('APP_PASSWORDS_THROWAWAY') != 'yes':
    raise SystemExit('only on a throwaway authentik: APP_PASSWORDS_THROWAWAY=yes')
os.environ['AUTHENTIK_WEB__BASE_URL'] = 'https://sso.example.com'
tool = {'__name__': 'app_passwords'}
exec(compile(Path('/app-passwords/app_passwords.py').read_text(), 'app_passwords.py', 'exec'), tool)
PROFILE = {'expect_base_url': 'https://sso.example.com', 'caller_group': 'app-pw-callers', 'mode': 'short', 'minutes': 1, 'listed': ['app-pw-listed']}
passed, failed = [], []
API, APP = TokenIntents.INTENT_API, TokenIntents.INTENT_APP_PASSWORD


def check(condition, name):
    """Goes on after a failure: one run then shows everything."""
    (passed if condition else failed).append(name)
    print('ok' if condition else 'FAILED', name, flush=True)


def account(name, kind='internal'):
    return User.objects.get_or_create(username=name, defaults={'name': name, 'type': kind})[0]


def token(name):
    return Token.objects.including_expired().filter(identifier=name).first()


def soon(row, minutes=1):
    return row is not None and row.expiring and row.expires <= timezone.now() + timedelta(minutes=minutes, seconds=2)


def in_minutes(number):
    return (timezone.now() + timedelta(minutes=number)).isoformat()


class Caller:
    """An account that calls the API with a token of its own, as a script would."""
    def __init__(self, user):
        self.user = user
        self.key = Token.objects.get_or_create(identifier=f'app-pw-api-{user.pk}', defaults={'user': user, 'intent': API, 'expiring': False})[0].key

    def __call__(self, method, path, data=None):
        answer = getattr(Client(raise_request_exception=False), method)(f'/api/v3/{path}', json.dumps(data) if data is not None else None,
                                                                        content_type='application/json', HTTP_AUTHORIZATION='Bearer ' + self.key)
        return answer.status_code

    def make(self, name, **more):
        return self('post', 'core/tokens/', {'identifier': name, 'intent': 'app_password', **more})


def notes(row):
    return list(Event.objects.filter(action='custom_app_password', context__token=row.pk.hex))


def before():
    group = Group.objects.get_or_create(name='app-pw-callers')[0]
    account('app-pw-erp', 'service_account').groups.add(group)
    listed, ann = account('app-pw-listed', 'service_account'), account('app-pw-ann')
    Token.objects.create(identifier='app-pw-old', user=ann, intent=APP, expiring=False)
    tool['apply'](PROFILE)
    check(tool['check'](PROFILE) == [], 'the rule is in place on the older release')
    Token.objects.create(identifier='app-pw-ours', user=listed, intent=APP, expiring=False)
    check(token('app-pw-old').expiring is False, 'one that was there before is not touched')


def works(name, key):
    """The access this app password gets at authentik's own token endpoint, or None."""
    answer = Client(raise_request_exception=False).post('/application/o/token/', {
        'grant_type': 'client_credentials', 'client_id': 'app-pw', 'username': name, 'password': key, 'scope': 'openid'})
    return answer.json().get('access_token') if answer.status_code == 200 else None


def short():
    from authentik.core.models import Application
    from authentik.flows.models import Flow
    from authentik.outposts.models import Outpost
    from authentik.providers.oauth2.models import AccessToken, OAuth2Provider, ScopeMapping
    held = tool['check'](PROFILE)
    check(held == [], f'after the update of authentik it still holds {held}')
    check(token('app-pw-old').expiring is False and token('app-pw-ours').expiring is False, 'the update changed no app password that was there')
    ann, listed, chief = Caller(account('app-pw-ann')), account('app-pw-listed'), account('app-pw-root')
    chief.groups.add(Group.objects.get_or_create(name='app-pw-admins', defaults={'is_superuser': True})[0])
    root = Caller(chief)

    check(ann.make('p1') == 201 and soon(token('p1')), 'a person, without an end: it ends soon')
    status = ann.make('p2', expires=in_minutes(20))
    check(status == 201 and soon(token('p2')), f'a person who asks for longer: it ends soon {status}')
    check(ann('post', 'core/tokens/', {'identifier': 'p3', 'intent': 'api'}) == 201 and not soon(token('p3')), 'an ordinary token stays as authentik makes it')
    status = ann('patch', 'core/tokens/p3/', {'intent': 'app_password', 'expiring': False})
    check(status == 200 and soon(token('p3')), f'one that is turned into an app password ends soon {status}')
    end = token('p1').expires
    for change in ({'intent': 'app_password', 'expires': in_minutes(25)}, {'intent': 'app_password', 'expiring': False}, {'intent': 'api', 'expiring': False},
                   {'intent': 'app_password', 'expiring': False}):
        ann('patch', 'core/tokens/p1/', change)
    kept = token('p1')
    check(kept.intent == APP and kept.expiring and kept.expires <= end, 'no later change gives it more time, not by turning it back and forth either')
    check(root.make('p5', user=ann.user.pk, expiring=False) == 201 and soon(token('p5')), 'an administrator for somebody else: it ends soon')
    status = root('post', 'core/users/service_account/', {'name': 'app-pw-new', 'create_group': False, 'expiring': False})
    made = Token.objects.including_expired().filter(user__username='app-pw-new', intent=APP).first()
    check(status == 200 and soon(made), f'the one that comes with a new service account ends soon {status}')
    Token.objects.create(identifier='p6', user=ann.user, intent=APP, expiring=False)
    Token.objects.bulk_create([Token(identifier=n, user=ann.user, intent=APP, expiring=False) for n in ('p7', 'p8')])
    check(all(soon(token(n)) for n in ('p6', 'p7', 'p8')), 'on the server, one or several at once: they end soon')
    status = root('post', 'core/tokens/app-pw-old/set_key/', {'key': 'a-new-value-for-an-old-one'})
    check(status == 204 and soon(token('app-pw-old')), f'a new value for one that was there before counts as a new one {status}')
    Token.objects.filter(identifier='app-pw-ours').update(description='x')
    check(root.make('p9', user=listed.pk, expiring=False) == 201 and token('p9').expiring is False and token('app-pw-ours').expiring is False,
          'an account on the list keeps its own')
    for kind in (API, TokenIntents.INTENT_RECOVERY, TokenIntents.INTENT_VERIFICATION):
        Token.objects.create(identifier=f'other-{kind.value}', user=ann.user, intent=kind, expiring=False)
        row = token(f'other-{kind.value}')
        check(row.expiring is False and not notes(row), f'a token of the kind {kind.value} is not touched')
    check(all(o.token.key for o in Outpost.objects.all()), f"authentik's own programs have their tokens ({Outpost.objects.count()})")

    time.sleep(3)
    said = notes(token('p1'))
    check(len(said) == 2 and said[0].context['account_name'] == 'app-pw-ann', f'each making is noted, for whom {len(said)}')
    check(len(notes(token('p9'))) == 1 and notes(token('p9'))[0].context['ends'] is None, 'for an account on the list too')
    row = token('p5')
    check(row.key not in json.dumps([[e.context, e.user] for e in Event.objects.all()], default=str), 'the value is nowhere in the event log')
    # `ak shell`, in which this test runs, notes everything a second time under a name of its own.
    by = [e.user.get('username') for e in Event.objects.filter(action='model_created', context__model__pk=row.pk.hex)]
    check(sorted(by) == ['app-pw-root', 'authentik-shell'], f'and authentik notes who did it {by}')

    # How long does what it opened live on?
    provider = OAuth2Provider.objects.create(name='app-pw', client_id='app-pw', grant_types=['client_credentials'], redirect_uris=[],
                                             authorization_flow=Flow.objects.create(slug='app-pw', name='app-pw', title='x', designation='authorization'))
    provider.property_mappings.add(ScopeMapping.objects.create(name='app-pw', scope_name='openid', expression='return {}'))
    Application.objects.create(slug='app-pw', name='app-pw', provider=provider)
    ann.make('last')
    key = token('last').key
    access = works('app-pw-ann', key)
    asks = lambda: Client(raise_request_exception=False).get('/application/o/userinfo/', HTTP_AUTHORIZATION='Bearer ' + (access or '')).status_code
    first = asks()
    check(access is not None and first == 200, f'while it lasts, it opens an application {first}')
    row = AccessToken.objects.filter(token=access).first()
    print('the access it gave ends after', round((row.expires - timezone.now()).total_seconds() / 60) if row else None, 'minutes; the setting is',
          provider.access_token_validity)
    time.sleep(62)
    check(works('app-pw-ann', key) is None, 'after its end it opens nothing')
    Token.objects.including_expired().filter(identifier='last').delete()
    after = asks()
    check(after == 200, f'KNOWN LIMIT: the access it gave lives on until its own end {after}')
    found = tool['status'](PROFILE)
    check(found['installed'] and found['problems'] == [] and {'account': 'app-pw-listed', 'ends': None, 'listed': True} in found['app_passwords'],
          'status lists them')
    Path('/tmp/for-the-business-system').write_text(Caller(account('app-pw-erp')).key + '\n' + root.key)


def refuse():
    profile = {**PROFILE, 'mode': 'refuse', 'minutes': 5}
    tool['apply'](profile)
    check(tool['check'](profile) == [], 'mode refuse is in place')
    ann, count = Caller(account('app-pw-ann')), Event.objects.filter(action='custom_app_password').count()
    check(ann.make('r1') == 500 and token('r1') is None, 'a person makes none')
    ann('post', 'core/tokens/', {'identifier': 'r2', 'intent': 'api'})
    check(ann('patch', 'core/tokens/r2/', {'intent': 'app_password'}) == 500 and token('r2').intent == API, 'nor turns one into it')
    check(Event.objects.filter(action='custom_app_password').count() == count, 'a refused try is not noted')
    Token.objects.create(identifier='r3', user=account('app-pw-listed'), intent=APP, expiring=False)
    check(token('r3').expiring is False, 'an account on the list may')
    # One of a person that is there already: whatever rewrites it is not refused, or an update of authentik that does would stop.
    tool['_sql']('ALTER TABLE authentik_core_token DISABLE TRIGGER unformat_app_passwords')
    for name in ('r4', 'r5'):
        Token.objects.create(identifier=name, user=ann.user, intent=APP, expiring=False)
    tool['_sql']('ALTER TABLE authentik_core_token ENABLE ALWAYS TRIGGER unformat_app_passwords')
    tool['_sql']("UPDATE authentik_core_token SET description = 'rewritten' WHERE identifier = 'r4'")
    check(token('r4').expiring is False, 'rewritten without a new value: untouched')
    tool['_sql']("UPDATE authentik_core_token SET key = md5(key) WHERE identifier IN ('r4', 'r5')")
    check(soon(token('r4'), 5) and soon(token('r5'), 5) and len(notes(token('r4'))) == 1, 'all values rewritten: not refused, they end soon and are noted')
    check(tool['check'](profile) == [], 'and mode refuse is in place as before')


def restart():
    check(tool['check']({**PROFILE, 'mode': 'refuse', 'minutes': 5}) == [], 'after a restart it still holds')


def by_hand():
    tool['_sql']('ALTER TABLE authentik_core_token DISABLE TRIGGER unformat_app_passwords')
    check(tool['check'](PROFILE) != [], 'switched off by hand: check says so')


def off():
    tool['apply'](PROFILE)
    check(tool['check'](PROFILE) == [], 'apply puts it back, with another mode too')
    tool['take_off'](PROFILE)
    Token.objects.create(identifier='o1', user=account('app-pw-ann'), intent=APP, expiring=False)
    check(token('o1').expiring is False and tool['check'](PROFILE) != [], 'taken off: authentik is as it was, and check says so')


{'before': before, 'short': short, 'refuse': refuse, 'restart': restart, 'by_hand': by_hand, 'off': off}[PART]()
print('NATIVE_OK' if not failed else 'NATIVE_FAILED', len(passed), len(failed))
