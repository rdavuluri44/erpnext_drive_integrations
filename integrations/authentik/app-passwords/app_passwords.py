"""App passwords are not for people (authentik 2026.8.7, P360).

Run in `ak shell` with a private profile (README.md): plan, apply, check, status, take_off. It installs one trigger on authentik's own
table of tokens, so the rule holds for every way a token is stored, now and after an update of authentik:

* mode "short": an app password of an account that is not on the list ends a few minutes after it was made, and no later change
  lengthens it. One that was there before stays as it is, and is only never lengthened;
* mode "refuse": none can be made for such an account. A new value for one that is there gives it a short end instead, so an update of authentik that
  rewrites its table is never stopped by a refusal;
* every new one, also for an account on the list, leaves an entry in authentik's event log (never the value). The business system
  reads it and tells the administrators.

Other tokens (outposts, recovery links, API tokens) pass untouched. If an update renames what the trigger reads, only the storing of
new tokens fails, and `check` and the business system's daily check say so; authentik itself starts.
Whoever works on the database, or runs a program inside authentik, can take the trigger off: that is noticed, not prevented.
Written with AI assistance (Claude).
"""
import os

NAME = 'unformat_app_passwords'            # the function, the trigger and the small table
ACTION = 'custom_app_password'             # the entry in the event log
READER = 'app-passwords-reader'
VIEW = ['authentik_core.view_token', 'authentik_events.view_event']
TOKENS, EVENTS, USERS = 'authentik_core_token', 'authentik_events_event', 'authentik_core_user'
READS = ('token_uuid', 'key', 'intent', 'user_id', 'expires', 'expiring')
MODES, MINUTES = ('short', 'refuse'), (1, 60)

# No WHEN and no list of columns on the trigger: PostgreSQL would then refuse to change those columns, and an update of authentik would stop.
# The columns are looked up by name in the row while it runs, so a renamed one is an answer here and not an error.
BODY = '''
-- Made by integrations/authentik/app-passwords/app_passwords.py; do not edit here.
DECLARE
    mode CONSTANT text := '%(mode)s';
    minutes CONSTANT interval := interval '%(minutes)d minutes';
    listed CONSTANT bigint[] := ARRAY[%(listed)s]::bigint[];
    n jsonb := to_jsonb(NEW);
    o jsonb := '{}'::jsonb;
    was boolean;
    made boolean;
    latest timestamptz;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        o := to_jsonb(OLD);
    END IF;
    IF NOT n ?& ARRAY[%(reads)s] THEN
        -- An update of authentik changed the table. A row that is only rewritten passes, so the update itself goes through.
        IF TG_OP = 'INSERT' OR (EXISTS (SELECT 1 FROM jsonb_each_text(n) WHERE value = 'app_password')
                                AND NOT EXISTS (SELECT 1 FROM jsonb_each_text(o) WHERE value = 'app_password')) THEN
            RAISE EXCEPTION 'APP_PASSWORDS_TABLE_CHANGED: see integrations/authentik/app-passwords';
        END IF;
        RETURN NEW;
    END IF;
    IF n->>'intent' IS DISTINCT FROM 'app_password' THEN
        RETURN NEW;
    END IF;
    was := coalesce(o->>'intent' = 'app_password', false);
    -- Another value or another account is a new app password too.
    made := NOT was OR o->>'key' IS DISTINCT FROM n->>'key' OR o->>'user_id' IS DISTINCT FROM n->>'user_id';
    IF NOT (n->>'user_id')::bigint = ANY (listed) THEN
        IF mode = 'refuse' AND NOT was THEN     -- never for a row that already was one: an update of authentik may rewrite them all
            RAISE EXCEPTION 'APP_PASSWORDS_REFUSED';
        END IF;
        -- The first end counts for good, also when the row was another kind of token in between.
        SELECT ends INTO latest FROM %(name)s WHERE token = (n->>'token_uuid')::uuid;
        IF was AND (o->>'expiring')::boolean THEN
            latest := least(latest, (o->>'expires')::timestamptz);
        END IF;
        IF made THEN
            latest := least(latest, now() + minutes);
        END IF;
        IF latest IS NOT NULL THEN
            IF NOT NEW.expiring OR NEW.expires IS NULL OR NEW.expires > latest THEN
                NEW.expires := latest;
            END IF;
            NEW.expiring := true;
        END IF;
        IF made THEN
            DELETE FROM %(name)s kept WHERE NOT EXISTS (SELECT 1 FROM %(tokens)s t WHERE t.token_uuid = kept.token);
            INSERT INTO %(name)s (token, ends) VALUES (NEW.token_uuid, NEW.expires) ON CONFLICT (token) DO NOTHING;
        END IF;
    END IF;
    IF made THEN
        INSERT INTO %(events)s (event_uuid, "user", action, app, context, created, expires, expiring, brand)
        VALUES (gen_random_uuid(), '{}'::jsonb, '%(action)s', 'authentik.core', jsonb_build_object(
                    'token', replace(n->>'token_uuid', '-', ''), 'account', (n->>'user_id')::bigint,
                    'account_name', (SELECT username FROM %(users)s WHERE id = (n->>'user_id')::bigint),
                    'ends', CASE WHEN NEW.expiring THEN to_jsonb(NEW.expires) END),
                now(), now() + interval '365 days', true, '{}'::jsonb);
    END IF;
    RETURN NEW;
END
'''


def checked(profile):
    """The profile, or ValueError naming every problem."""
    p, problems = {'mode': 'short', 'minutes': 5, 'listed': [], **profile}, []
    unknown = set(p) - {'expect_base_url', 'caller_group', 'mode', 'minutes', 'listed'}
    if unknown:
        problems.append('not known: ' + ', '.join(sorted(map(str, unknown))))
    if not isinstance(p.get('expect_base_url'), str) or not p['expect_base_url'].startswith('https://'):
        problems.append('expect_base_url: the https address of the sign-in service this profile is for')
    if not isinstance(p.get('caller_group'), str) or not p['caller_group'].strip():
        problems.append("caller_group: the group of the business system's service account")
    if p['mode'] not in MODES:
        problems.append('mode: short or refuse')
    if type(p['minutes']) is not int or not MINUTES[0] <= p['minutes'] <= MINUTES[1]:
        problems.append('minutes: a whole number from 1 to 60')
    if not isinstance(p['listed'], list) or not all(isinstance(v, str) and v.strip() for v in p['listed']) or len(set(map(str, p['listed']))) != len(p['listed']):
        problems.append('listed: the user names of our own service accounts, each once')
    if problems:
        raise ValueError('; '.join(problems))
    return p


def body(mode, minutes, pks):
    """The trigger's text. Only checked words and numbers go into it."""
    return BODY % {'mode': mode, 'minutes': minutes, 'listed': ', '.join(str(int(pk)) for pk in sorted(pks)), 'name': NAME, 'action': ACTION,
                   'reads': ', '.join(f"'{c}'" for c in READS), 'tokens': TOKENS, 'events': EVENTS, 'users': USERS}


def _sql(text, values=None):
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute(text, values)
        return cursor.fetchall() if cursor.description else []


def _schema():
    return _sql('SELECT n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.oid = %s::regclass', [TOKENS])[0][0]


def _accounts(p):
    """({user name: number}, problems) of the list. A person never stands on it, nor the account that makes the daily check."""
    from authentik.core.models import User
    found, problems = {}, []
    for name in p['listed']:
        user = User.objects.filter(username=name).first()
        if user is None:
            problems.append(f'no account {name!r}')
        elif user.type not in ('service_account', 'internal_service_account'):
            problems.append(f'{name!r} is no service account')
        elif user.all_groups().filter(name=p['caller_group']).exists():
            problems.append(f'{name!r} makes the daily check and cannot stand on the list')
        else:
            found[name] = user.pk
    return found, problems


def _installed():
    """What is in the database now: {function, settings, trigger, others, table}."""
    function = _sql('SELECT p.prosrc, p.proconfig FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE p.proname = %s AND n.nspname = %s', [NAME, _schema()])
    triggers = _sql("SELECT t.tgname, t.tgenabled::text, t.tgtype, t.tgqual IS NULL AND t.tgattr::text = '', p.proname FROM pg_trigger t JOIN pg_proc p ON p.oid = t.tgfoid"
                    ' WHERE t.tgrelid = %s::regclass AND NOT t.tgisinternal', [TOKENS])
    return {'function': function[0][0] if function else None, 'settings': list(function[0][1] or []) if function else [],
            'trigger': next((tuple(t[1:]) for t in triggers if t[0] == NAME), None), 'others': sorted(t[0] for t in triggers if t[0] != NAME),
            'table': bool(_sql('SELECT 1 FROM pg_tables WHERE schemaname = %s AND tablename = %s', [_schema(), NAME]))}


ENABLED = ('A', 23, True, NAME)            # always; before each row that is stored or changed; no condition


def _look(p):
    """(problems, changes). A problem stops apply."""
    from authentik.core.models import Group
    if os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') != p['expect_base_url'].rstrip('/'):
        return ['this authentik is not the one the profile names (expect_base_url)'], []
    accounts, problems = _accounts(p)
    changes, now = [], _installed()
    columns = {r[0] for r in _sql('SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped', [TOKENS])}
    if set(READS) - columns:
        problems.append('the table of tokens has changed: ' + ', '.join(sorted(set(READS) - columns)))
    if now['others']:
        problems.append('triggers of somebody else on the table of tokens: ' + ', '.join(now['others']))
    if now['function'] is not None and 'app-passwords/app_passwords.py' not in now['function']:
        problems.append(f'a function {NAME} exists that this tool did not make')
    if not now['table'] or now['function'] != body(p['mode'], p['minutes'], accounts.values()) or now['settings'] != [f'search_path={_schema()}, pg_temp'] \
            or now['trigger'] != ENABLED:
        end = 'refused' if p['mode'] == 'refuse' else f'ended after {p["minutes"]} minutes'
        changes.append(f'app passwords are {end}, except for: ' + (', '.join(sorted(accounts)) or 'nobody'))
    group = Group.objects.filter(name=p['caller_group']).first()
    if group is None:
        problems.append(f'no group {p["caller_group"]!r}')
    elif not group.roles.filter(name=READER).exists() or not _may_read():
        changes.append(f'let {p["caller_group"]!r} read the list of tokens (never a value) and the event log')
    return problems, changes


def _may_read():
    from guardian.models import RoleModelPermission
    held = set(RoleModelPermission.objects.filter(role__name=READER).values_list('permission__content_type__app_label', 'permission__codename'))
    return {tuple(v.split('.')) for v in VIEW} <= held


def _try():
    """One app password that asks for ten years, for an account not on the list, stored and thrown away. '' when the rule held."""
    import datetime
    import uuid
    from django.db import DatabaseError, transaction
    from django.utils import timezone
    from authentik.core.models import Token, TokenIntents, User
    text = _installed()['function'] or ''
    listed = text.partition('ARRAY[')[2].partition(']')[0].split(', ')
    user = User.objects.exclude(pk__in=[int(v) for v in listed if v]).order_by('pk').first()
    row = Token(identifier=f'unformat-try-{uuid.uuid4().hex}', user=user, intent=TokenIntents.INTENT_APP_PASSWORD, expiring=False,
                expires=timezone.now() + datetime.timedelta(days=3650))
    try:
        with transaction.atomic():
            Token.objects.bulk_create([row])            # no signal, so nothing outside the database hears of it
            kept = Token.objects.including_expired().get(pk=row.pk)
            told = _sql(f"SELECT count(*) FROM {EVENTS} WHERE action = %s AND context->>'token' = %s", [ACTION, row.pk.hex])[0][0]
            transaction.set_rollback(True)
    except DatabaseError as error:
        return '' if 'APP_PASSWORDS_REFUSED' in str(error) else 'an app password could not be stored: ' + type(error).__name__
    if not kept.expiring or kept.expires > timezone.now() + datetime.timedelta(minutes=MINUTES[1]):
        return 'an app password was stored without a short end'
    return '' if told == 1 else 'an app password left no entry in the event log'


def plan(profile):
    problems, changes = _look(checked(profile))
    return {'problems': problems, 'changes': changes}


def check(profile):
    """[] when everything is in place and holds. Also after every update of authentik."""
    found = sum(_look(checked(profile)), [])
    held = '' if found else _try()
    return found + ([held] if held else [])


def apply(profile):
    from django.db import transaction
    from authentik.core.models import Group
    from authentik.rbac.models import Role
    p = checked(profile)
    problems, todo = _look(p)
    if problems:
        raise RuntimeError('; '.join(problems))
    accounts, schema = _accounts(p)[0], _schema()
    text = body(p['mode'], p['minutes'], accounts.values())
    with transaction.atomic():
        _sql("SET LOCAL lock_timeout = '5s'")             # rather not now than sign-ins that wait
        _sql(f'CREATE TABLE IF NOT EXISTS "{schema}".{NAME} (token uuid PRIMARY KEY, ends timestamptz)')
        _sql(f'CREATE OR REPLACE FUNCTION "{schema}".{NAME}() RETURNS trigger LANGUAGE plpgsql SET search_path = "{schema}", pg_temp AS $unformat${text}$unformat$')
        _sql(f'DROP TRIGGER IF EXISTS {NAME} ON "{schema}".{TOKENS}')
        _sql(f'CREATE TRIGGER {NAME} BEFORE INSERT OR UPDATE ON "{schema}".{TOKENS} FOR EACH ROW EXECUTE FUNCTION "{schema}".{NAME}()')
        _sql(f'ALTER TABLE "{schema}".{TOKENS} ENABLE ALWAYS TRIGGER {NAME}')
        role, _ = Role.objects.get_or_create(name=READER)
        role.assign_perms(VIEW)
        Group.objects.get(name=p['caller_group']).roles.add(role)
        left = check(p)
        if left:
            raise RuntimeError('not in place, nothing was changed: ' + '; '.join(left))
    return todo


def status(profile):
    """What holds now, and every app password there is: whose, and until when. Never a value."""
    from authentik.core.models import Token, TokenIntents
    p, now = checked(profile), _installed()
    rows = Token.objects.including_expired().filter(intent=TokenIntents.INTENT_APP_PASSWORD).select_related('user').order_by('user__username')
    return {'installed': now['trigger'] == ENABLED, 'mode': p['mode'], 'minutes': p['minutes'], 'listed': p['listed'], 'problems': check(p),
            'app_passwords': [{'account': r.user.username, 'ends': r.expires.isoformat() if r.expiring and r.expires else None,
                               'listed': r.user.username in p['listed']} for r in rows]}


def take_off(profile):
    """Everything this tool made is gone; app passwords that were shortened stay short."""
    from django.db import transaction
    from authentik.rbac.models import Role
    p = checked(profile)
    if os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') != p['expect_base_url'].rstrip('/'):
        raise RuntimeError('this authentik is not the one the profile names (expect_base_url)')
    schema = _schema()
    with transaction.atomic():
        _sql("SET LOCAL lock_timeout = '5s'")
        _sql(f'DROP TRIGGER IF EXISTS {NAME} ON "{schema}".{TOKENS}')
        _sql(f'DROP FUNCTION IF EXISTS "{schema}".{NAME}()')
        _sql(f'DROP TABLE IF EXISTS "{schema}".{NAME}')
        for role in Role.objects.filter(name=READER):
            role.delete()
    return 'taken off'
