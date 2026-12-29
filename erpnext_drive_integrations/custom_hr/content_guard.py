"""Nobody opens another person's mail, files or chat by a change in the sign-in service.

The mailbox a person opens, the names Drive and chat know them by, and the groups that open content are fields on the person in the
sign-in service, and whoever administers it can write them. This module keeps what was approved, outside the database and sealed: a
person's own mailbox by the HR Head (mailbox_access.py, where a second mailbox is opened too), everything else by the owner. It
* **signs** each approved mailbox for that one person (Ed25519; the key comes from the site's own encryption key and never leaves the
  business system). With the owner's setting `mailbox_approval` at `on` the sign-in service gives mail only with such a signature
  (integrations/authentik/content-guard), so a field typed there opens nothing: that is the prevention. At `watch` (the default) it opens
  and the owner is told; at `off` nobody is told of a mailbox. Several people may share one mailbox; each has a signature of their own;
* **compares** every five minutes and tells the owner of each difference once: at once what breaks a protection (`AT_ONCE`), everything else in
  Monday's report. A change that only takes away is accepted at once;
* **reads the sign-in service's own event log** since the last comparison, so what was changed and put back in between is told too, and
  what administrators do there to flows, policies, sources, providers, tokens, passkeys, passwords and secret keys.

Cost of one comparison: one request for each 100 people, one for the claims' rules, one for "impersonate" and one for each 100 events (two
more only when somebody signed in).
Calls (the owner, in the phone app): `content_changes`, `content_change_decide`. On the server: `start`, `public_key`,
`drive_admin`, `decide_on_server`, `stop`. Guide: docs/guides/content-privacy.md. Written with AI assistance (Claude).
"""
import base64
import collections
import contextlib
import datetime
import functools
import hashlib
import json
import time
import unicodedata
import urllib.parse

import frappe

from erpnext_drive_integrations.custom_hr import owner_rules as rules, ownership, request_log, signin_service

CONFIG_KEY = 'cloud_content_guard'     # {"groups": [names]}: the groups that open content
GROUPS = ('Mail Archive Readers', signin_service.ADMIN_GROUP)
APPLICATION = 'content-guard-commands'
SETTING = 'mailbox_approval'           # off, watch, on (app_settings.py); the sign-in service takes a missing, altered or old one as `on`
STARTED = 'content_guard_started'      # in the database, so a registry that was taken away is noticed
FIELDS = ('username', 'email', 'mailbox', 'chat', 'groups')
UNIQUE = ('username', 'email', 'mailbox', 'chat')
SILENT_SECONDS = 3600                  # a sign-in service or an event log that cannot be read for so long is told, once a day
NOTICES = 10                           # at most so many notices at one comparison, the gravest first; the rest at the next ones
FIRST = ('impersonate', 'rules', 'drive_admin', 'administrators', 'log', 'mailbox', 'groups', 'recovery', 'account', 'username', 'email', 'chat', 'secret', 'setup')
LASTS = 3600                           # an `off` or `watch` at the sign-in service counts so long, then it is `on`; renewed at half of it
SIGN_IN_API, FLOW = '/api/v3/', '/api/v3/flows/executor/'
RECOVERY = 'cloud-passkey-recovery-invitation'     # our own flow; the brand's recovery flow counts too
EVENTS = ('model_created', 'model_updated', 'model_deleted', 'password_set', 'secret_view', 'secret_rotate', 'impersonation_started', 'login')
OVERLAP = datetime.timedelta(minutes=10)     # read again each time: an event may be stored late, and one that is gone is noticed
AGAIN_SECONDS = 3600                   # the same administrator at the same thing is told again after an hour, not every five minutes
# Told at once (owner, 27 December 2026); everything else is a line in Monday's report. So is a changed sign-in flow or rule, and somebody
# who became an administrator or Drive's administrator without the owner.
AT_ONCE = ('rules', 'impersonate', 'recovery', 'log', 'drive_admin')
RULE_WORDS = ('sign-in flow', 'rule', "app's sign-in", 'sign-in key')      # who may sign in, how, where and with which key
# Told during set-up too: the owner's own access, or tampering (owner, 27 December 2026). `lowered` and `unreadable` are always told.
ALWAYS = ('rules', 'impersonate', 'log')
DAY = 86400
TOLD = 'erpnext_drive_integrations.custom_hr.content_guard.report_lines'
ORDER = ('off', 'watch', 'on')
KEPT = 200                             # so many made-up or changed things of one kind stand in the list; people who are there always do
# What an owner reads instead of the name of a table.
WORDS = {'flow': 'sign-in flow', 'flowstagebinding': 'sign-in flow', 'expressionpolicy': 'rule', 'policybinding': 'rule', 'oauth2provider': "app's sign-in",
         'samlprovider': "app's sign-in", 'certificatekeypair': 'sign-in key', 'proxyprovider': 'app', 'application': 'app', 'scopemapping': "rule for what an app is told", 'token': 'access key',
         'webauthndevice': 'passkey', 'invitation': 'invitation', 'group': 'group', 'role': 'role',
         'prompt': 'sign-in flow', 'brand': 'sign-in flow',      # a brand says which flow is the one for signing in
         'blueprintinstance': 'sign-in flow'}      # a blueprint can write every flow and rule anew, and the log does not have what it wrote


def _word(kind):
    """What the owner calls it. The service has some twenty stages, sources and policies, and gets new ones, so they are known by their endings: a stage
    is a step of signing in (the second factor, who somebody is), a source a sign-in from outside, with its links to accounts here."""
    if kind.endswith('policy') or kind.startswith('policybinding'):
        return 'rule'
    if kind.endswith('stage') or 'source' in kind:
        return 'sign-in flow'
    return WORDS.get(kind, 'setting')


class Changed(Exception):
    """Another comparison or decision was faster: this one is thrown away."""


# ---------- the signature ----------

def _key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return Ed25519PrivateKey.from_private_bytes(ownership._secret('content-guard').digest())


def public_key():
    """For the profile of integrations/authentik/content-guard. No secret."""
    from cryptography.hazmat.primitives import serialization
    raw = _key().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def proof(kind, uuid, value):
    text = json.dumps(['unformat-content-1', kind, str(uuid), value], separators=(',', ':')).encode()
    return base64.b64encode(_key().sign(text)).decode()


# ---------- what was approved ----------

@contextlib.contextmanager
def _registry():
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS content_guard (site TEXT PRIMARY KEY, v INTEGER NOT NULL, sealed TEXT NOT NULL)')
        yield db


def read():
    """The approved state; None when the guard was never started; ownership.UNREADABLE when it is gone or not ours."""
    with _registry() as db:
        row = db.execute('SELECT v, sealed FROM content_guard WHERE site=?', (frappe.local.site,)).fetchone()
    if row is None:
        return ownership.UNREADABLE if frappe.db.get_global(STARTED) else None
    state = ownership.unseal(row['sealed'])
    if state is ownership.UNREADABLE or not isinstance(state.get('people'), dict):
        return ownership.UNREADABLE
    return dict(state, v=row['v'])


def _keep(state):
    """Written only over the version it was made from."""
    was = state['v']
    sealed = ownership.seal(dict(state, v=was + 1))
    with _registry() as db:
        if was == 0:
            db.execute('INSERT OR REPLACE INTO content_guard (site, v, sealed) VALUES (?, 1, ?)', (frappe.local.site, sealed))
        elif db.execute('UPDATE content_guard SET v=?, sealed=? WHERE site=? AND v=?', (was + 1, sealed, frappe.local.site, was)).rowcount != 1:
            raise Changed()
    state['v'] = was + 1


# ---------- what the sign-in service says now ----------

def _groups():
    given = frappe.conf.get(CONFIG_KEY) or {}
    named = given.get('groups') if isinstance(given, dict) else None
    return set(GROUPS) | {str(g) for g in named or ()}


def _text(value):
    """What a claim would hand on. Another form than text is shown as it is, so it never looks like nothing."""
    return '' if value is None else value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)


def _says(attributes, uuid):
    value = attributes.get('unformat_content_mode')
    return value if _proved(attributes, uuid, 'mode', value) else ''


def _mode_of(text):
    """(the setting, until when) of a stored text, "watch 1800000000"."""
    word, _, until = str(text).partition(' ')
    return (word, int(until)) if word in ('off', 'watch', 'on') and until.isascii() and until.isdigit() else ('', 0)


def _proved(attributes, uuid, kind, value):
    proofs = attributes.get('unformat_content_proof')
    return isinstance(proofs, dict) and isinstance(value, str) and proofs.get(kind) == proof(kind, uuid, value)


def person(row, watched):
    attributes = row.get('attributes')
    attributes = attributes if isinstance(attributes, dict) else {}
    groups = {str(g.get('name')) for g in row.get('groups_obj') or ()} & watched
    if row.get('is_superuser') or signin_service.ADMIN_GROUP in {str(g.get('name')) for g in row.get('groups_obj') or ()}:
        groups.add('*')     # administrator of the sign-in service, by whatever group; after the move (full_rights.py) only the group says so
    return {'pk': row['pk'], 'active': row.get('is_active') is not False, 'name': str(row.get('name') or '')[:200], 'username': _text(row.get('username')), 'email': _text(row.get('email')).lower(),
            'mailbox': _text(attributes.get('office_mailbox')), 'chat': _text(attributes.get('chat_name')), 'groups': sorted(groups),
            'says': _says(attributes, row['uuid']), 'signed': _proved(attributes, row['uuid'], 'mailbox', attributes.get('office_mailbox')),
            'drive': _proved(attributes, row['uuid'], 'drive_admin', 'yes')}


def _rows(client, path, more=lambda rows: True):
    """Every row of a list, without a fixed end: a page follows as long as the service names a later one and `more` says so."""
    rows, page = [], 1
    while True:
        answer = client.call('GET', f'{path}&page={page}') or {}
        rows.extend(answer.get('results') or [])
        following = (answer.get('pagination') or {}).get('next')
        if not isinstance(following, int) or isinstance(following, bool) or following <= page or not more(rows):
            return rows
        page = following


def look():
    """({uuid: person}, {rule: digest}, whether "impersonate" is on). Unavailable when any of it cannot be read."""
    from erpnext_drive_integrations.phone_app import signup_authentik
    client, watched = signin_service.client(), _groups()
    try:
        people = _rows(client, 'core/users/?include_groups=true&page_size=100')
        mappings = _rows(client, 'propertymappings/provider/scope/?page_size=100')
        able = (client.call('GET', 'root/config/') or {}).get('capabilities')
    except signup_authentik.SigninServiceError as error:
        raise signin_service.Unavailable(str(error)) from None
    if not people or not mappings or not isinstance(able, list) or not all(r.get('uuid') and r.get('pk') is not None and 'groups_obj' in r for r in people):
        raise signin_service.Unavailable('The sign-in service gave no complete list.')
    digest = {str(m['name']): hashlib.sha256(json.dumps([m.get('scope_name'), m.get('expression')]).encode()).hexdigest() for m in mappings}
    return {str(r['uuid']): person(r, watched) for r in people}, digest, 'can_impersonate' in able


# ---------- its event log ----------

def _at(event):
    return datetime.datetime.fromisoformat(str(event['created']).replace('Z', '+00:00'))


def events(log, asked=None, most=None):
    """(new events, the log's place afterwards, whether one that was read before is gone). `log` None: from here on. For app_passwords.py: `asked`, other
    filters of the list; `most`, so many of the newest are remembered. When there were more, the place has `from`: up to there everything was read."""
    from erpnext_drive_integrations.phone_app import signup_authentik
    client = signin_service.client()
    path = 'events/events/?' + urllib.parse.urlencode([('ordering', '-created'), ('page_size', 100)] + (asked or [('actions', a) for a in EVENTS]))
    done = datetime.datetime.fromisoformat(log['from']) if log and log.get('from') else None
    since = lambda rows: done or (datetime.datetime.fromisoformat(log['at']) if log else _at(rows[0])) - OVERLAP
    try:
        rows = _rows(client, path, lambda rows: _at(rows[-1]) >= since(rows))
        found = {str(r['pk']): r for r in rows if _at(r) >= since(rows)}
        newest = max([_at(r) for r in found.values()] + ([datetime.datetime.fromisoformat(log['at'])] if log else []),
                     default=datetime.datetime.now(datetime.timezone.utc))
        newest = min(newest, datetime.datetime.now(datetime.timezone.utc))      # a date in the future must not hide what comes until then
        first = newest - OVERLAP
    except signup_authentik.SigninServiceError as error:
        raise signin_service.Unavailable(str(error)) from None
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):      # a date like 0001-01-01 too
        raise signin_service.Unavailable('The event log could not be read.') from None
    seen = log['seen'] if log else {}
    new = [r for pk, r in found.items() if pk not in seen and (done is None or _at(r) > done)] if log else []
    kept = sorted((r for r in found.values() if _at(r) >= first), key=_at, reverse=True)
    if most and len(kept) > most:
        kept = kept[:most]
        done = _at(kept[-1])
    place = {'at': newest.isoformat(), 'seen': {str(r['pk']): str(r['created']) for r in kept}}
    if done and done > first:
        place['from'] = done.isoformat()
    return sorted(new, key=_at), place, any(pk not in found for pk in seen)


def _recovery_flows():
    given = frappe.conf.get(CONFIG_KEY) or {}
    named = given.get('recovery_flows') if isinstance(given, dict) else None
    brand = signin_service._client_call('GET', 'core/brands/current/') or {}
    return {RECOVERY, str(brand.get('flow_recovery') or RECOVERY)} | {str(f) for f in named or ()}


def entries(new, people, caller, changed, called_as=None, acted=None):
    """What the owner is told of these events: [(kind, by, name or thing, the person's uuid if they are there)]. Only what came through the administrators' interface counts; people
    change their own things in a flow. `changed`: the people who look otherwise than at the last comparison. One single request about such a
    person can hide nothing: the comparison itself judges it, and `acted` gets who made it. `called_as`: `_called`."""
    called_as = called_as or (lambda uuid, login='': login)
    by_pk = {str(p['pk']): (uuid, p) for uuid, p in people.items()}
    called = lambda pk, fallback='': called_as(by_pk[pk][0] if pk in by_pk else '', by_pk[pk][1]['username'] if pk in by_pk else fallback)
    known = lambda pk: by_pk[pk][0] if pk in by_pk else ''
    own, out, about = str(people[caller]['pk']) if caller in people else None, [], {}
    recovery = _recovery_flows() if any(e.get('action') == 'login' for e in new) else set()

    def one(event):
        action, context, user = str(event.get('action')), event.get('context') or {}, event.get('user') or {}
        request, model, actor = context.get('http_request') or {}, context.get('model') or {}, str(user.get('pk'))
        path = str(request.get('path') or '')
        by = called(actor, str(user.get('username') or ''))
        if action == 'login':
            if path.startswith(FLOW) and path[len(FLOW):].split('/')[0] in recovery:
                out.append(('recovery', '', by, known(actor)))
        elif action == 'impersonation_started':
            out.append(('impersonate', by, called(str((user.get('on_behalf_of') or {}).get('pk')), str((user.get('on_behalf_of') or {}).get('username') or '')) or by, known(str((user.get('on_behalf_of') or {}).get('pk')))))
        elif not path.startswith(SIGN_IN_API) or path.startswith(FLOW):
            return
        elif action == 'password_set':     # the log names the person here, not who did it
            out.append(('account', '', by, known(actor)))
        elif actor == own:
            return
        elif action in ('secret_view', 'secret_rotate'):
            out.append(('secret', by, '', ''))
        elif (model.get('app'), model.get('model_name')) == ('authentik_core', 'user'):
            pk = str(model.get('pk'))
            about.setdefault(pk, []).append((str(request.get('request_id') or event.get('pk')), by, called(pk, str(model.get('name') or '')[:200])))
        else:
            kind = str(model.get('model_name') or '')
            out.append(('setup', by, f'{_word(kind)} {str(model.get("name") or "")[:80]}'.strip(), ''))
    for event in new:
        try:
            one(event)
        except Exception:  # noqa: BLE001 - one that cannot be read hides no other, and is told as a part of the record that is missing
            out.append(('log', '', 'not readable', ''))
    for pk, seen in about.items():
        if len({request for request, _, _ in seen}) > 1 or pk not in by_pk or by_pk[pk][0] not in changed:
            out += [('account', by, name, known(pk)) for _, by, name in seen]
        elif acted is not None:
            acted[by_pk[pk][0]] = seen[0][1]
    return out


def _heard(state, new, people):
    """Whether the log still says what is there. The setting is written at least every half hour, and the log must show it: a right that was
    taken away may give an empty list instead of a refusal."""
    own = str(people[state['caller']]['pk']) if state['caller'] in people else None
    for event in new:
        try:
            model = (event.get('context') or {}).get('model') or {}
            if own and str((event.get('user') or {}).get('pk')) == own == str(model.get('pk')) and model.get('model_name') == 'user':
                state['unheard'] = 0
        except AttributeError:      # not ours: `entries` says that it cannot be read
            pass
    return not state['unheard'] or time.time() - state['unheard'] < LASTS


def _write_down(state, found):
    """Into the list, where it stays until the owner has decided. The same thing again is counted. A flood of one kind becomes one line that
    says so; it takes no room from another kind, nor from anybody who has an account."""
    now, name_of = int(time.time()), lambda *parts: 'e' + hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:15]
    # A changed sign-in flow or rule is counted apart from an app or a key: 200 harmless things leave the room for a grave one.
    room = lambda kind, what: (kind, kind == 'setup' and what.startswith(RULE_WORDS))
    held = collections.Counter(room(e['kind'], e['name']) for e in state['entries'].values() if not e['person'])
    left_out = []
    for kind, by, what, who in found:
        mark = name_of(kind, by, who or what)
        if mark not in state['entries'] and not who:
            of = room(kind, what)
            if held[of] >= KEPT:
                left_out.append(f'{plain(by or "Somebody")}: {plain(what or kind, 120)}')
                # What is told at once stays so: its line keeps the kind, or the word that says it is grave.
                if kind not in AT_ONCE:
                    kind = 'setup'
                what = 'Somebody' if kind != 'setup' else f'sign-in flow: more than {KEPT} changes' if of[1] else f'more than {KEPT} changes'
                mark = name_of(kind, '', what)
            held[of] += mark not in state['entries']
        entry = state['entries'].setdefault(mark, {'id': mark, 'kind': kind, 'by': by, 'name': what, 'person': who, 'count': 0, 'told_at': 0})
        entry.update(count=entry['count'] + 1, at=now, by=by if entry['by'] == by else '')      # one line for several people names none of them
    if left_out:
        frappe.log_error(title='Content guard: more changes than the list holds', message='\n'.join(left_out))


def _standing(state):
    return [{'id': e['id'], 'kind': e['kind'], 'person': e['person'], 'name': e['name'] or ('Somebody' if e['kind'] in ('account', 'recovery') else ''), 'by': e['by'], 'before': '', 'after': e['count'], 'others': []}
            for e in state['entries'].values()]


def _digest(one):
    return hashlib.sha256(json.dumps({k: v for k, v in one.items() if k not in ('says', 'signed', 'active')}, sort_keys=True).encode()).hexdigest()[:16]


# ---------- the comparison (no Frappe, no network) ----------

def _change(kind, who, before, after, **more):
    mark = hashlib.sha256(json.dumps([kind, who, after], sort_keys=True).encode()).hexdigest()[:16]
    return dict(more, id=mark, kind=kind, person=who, before=before, after=after)


@functools.lru_cache(maxsize=65536)
def _same(name):
    """Two names that read the same in a warning."""
    return plain(unicodedata.normalize('NFKC', name)).casefold()


class _called:
    """Who somebody is in a warning and in the owner's list. One rule: a full name or sign-in name is shown only when it belongs to exactly one person we
    know, compared with every kept full name, sign-in name and address of all others, those they had before and those of people who are gone
    included. First the full name of their account in the business system as it was when they were first seen (`_names_here`), then the sign-in name
    they were approved with; when neither is theirs alone, '': "Somebody". The owner's yes to such a name changes nothing about that; before it, such
    an account takes no name from anybody. Never the name shown in the sign-in service."""

    def __init__(self, state, people):
        self.known, self.people, self.names = state['people'], people, state.setdefault('names', {})
        self.logins, self.fulls = collections.defaultdict(set), collections.defaultdict(set)
        for uuid, p in [*((u, p) for u, p in people.items() if u not in self.known), *self.known.items()]:
            for field in ('username', 'email'):
                self.logins[_same(p[field])].add(uuid)
        for field in ('username', 'email'):
            for value, entry in state['had'].get(field, {}).items():
                self.logins[_same(value)].add(entry[0])
        for uuid, one in self.names.items():
            if not one.get('asked'):      # one that waits for the owner takes nobody's name away
                self.fulls[_same(one['name'])].add(uuid)
        self.new = {uuid: self._full(uuid) for uuid in people if uuid not in self.names}      # not kept yet: as it is now
        for uuid, name in self.new.items():
            self.fulls[_same(name)].add(uuid)

    def user(self, uuid):
        """The account in the business system: by the sign-in name, else the address, that nobody else has or had."""
        p = self.known.get(uuid) or self.people.get(uuid) or {}
        for login in (p.get('username'), p.get('email')):
            if login and not self.others(login, uuid, full=False):
                user = frappe.db.get_value('User', {'name': signin_service.username(login)}, 'name')
                if user:
                    return user
        return ''

    def _full(self, uuid):
        user = self.user(uuid)
        return ownership.full_name(user) if user else ''

    def others(self, text, uuid, full=True):
        """Who else has this name or address. `full` False: as sign-in name or address. An account that is not known yet takes no name from one that is."""
        if not text:
            return set()
        found = (self.logins.get(_same(text), set()) | (self.fulls.get(_same(text), set()) if full else set())) - {uuid}
        return {each for each in found if each in self.known or uuid not in self.known}

    def __call__(self, uuid, login=''):
        """`login`: the sign-in name the event log has, for an account that is not there any more."""
        full = self.names[uuid]['name'] if uuid in self.names else self.new.get(uuid, '')
        login = (self.known.get(uuid) or self.people.get(uuid) or {}).get('username') or login
        return next((text for text in (full, login) if text and not self.others(text, uuid)), '')


def _names_here(state, people):
    """Keeps each person's full name in the business system as it is when they are first seen, sealed with the rest: whoever administers that system
    could give somebody a colleague's name before doing something. Of an administrator of the sign-in service a changed name, or an account
    here that they did not have, is a difference for the owner; of others nothing is asked, and warnings go on with the kept name. Whoever
    comes later with a full name that is somebody else's sign-in name or address is one too: it takes that name from them (`_called`)."""
    names, changed = state.setdefault('names', {}), []
    first, called = not names, _called(state, people)

    def look_at(uuid):
        kept, admin = names.get(uuid), '*' in state['people'][uuid]['groups']
        if kept is None:
            user = called.user(uuid)
            if user or admin:
                name = ownership.full_name(user) if user else ''
                names[uuid] = {'user': user, 'name': name}
                if not first and called.others(name, uuid, full=False):
                    names[uuid]['asked'] = True      # until the owner's yes
        elif kept.get('asked'):
            pass      # below
        elif admin:
            user = kept['user'] or called.user(uuid)
            now = ownership.full_name(user) if user and frappe.db.get_value('User', {'name': user}, 'name') else kept['name']
            if now != kept['name']:
                changed.append((uuid, user, kept['name'], now))
    for uuid in [u for u in state['people'] if u in people]:
        apart(None, look_at, uuid)      # one odd account stops no other, and does not close the owner's list
    called, found = _called(state, people), []      # when all names are there
    changed += [(uuid, one['user'], '', one['name']) for uuid, one in names.items()
                if one.get('asked') and uuid in people and called.others(one['name'], uuid, full=False)]
    for uuid, user, before, now in changed:
        others = sorted({called(each) or 'Somebody' for each in called.others(now, uuid)})
        found.append(dict(_change('name here', uuid, before, now, name=called(uuid) or 'Somebody', others=others, by='', user=user), kind='account'))
    return found


def differences(state, people, digests, impersonate, called=None):
    """What the owner must decide, and the people as they may be kept without asking. `called`: how somebody is named (`_called`)."""
    label = lambda uuid, p: (called(uuid) or 'Somebody') if called else p['username']
    found, kept = [], {uuid: dict(p) for uuid, p in state['people'].items()}
    for uuid, now in people.items():
        old = kept.get(uuid)
        known = old or dict(now, mailbox='', groups=[], username='', email='', chat='')
        next_one = dict(known, pk=now['pk'], name=now['name'], drive=now['drive'])
        if old and '*' in old['groups'] and old['name'] != now['name']:      # an administrator's shown name: others know them by it
            next_one['name'] = old['name']
            found.append(_change('account', uuid, old['name'], now['name'], name=label(uuid, now), others=[]))
        if now['drive'] and uuid != state['drive_admin']:     # an old approval that somebody put back
            found.append(_change('drive_admin', uuid, False, True, name=label(uuid, now), others=[]))
        for field in FIELDS:
            before, after = known[field], now[field]
            if before == after:
                continue
            # The others who have it or had it: people who are gone still keep their names and mailbox.
            had = state['had'].get(field, {}).get(after) if field in UNIQUE and after else None
            others = sorted({label(u, p) for u, p in state['people'].items() if u != uuid and p[field] == after}
                            | ({label(had[0], {'username': had[1]})} if had and had[0] != uuid else set())
                            | ({label(u, {}) for u in called.others(after, uuid)} if called and field in ('username', 'email') else set())
                            | {label(u, p) for u, p in people.items() if u != uuid and p[field] == after}) if field in UNIQUE and after else []
            takes_away = set(after) <= set(before) if field == 'groups' else not after
            # A first name of one's own opens nothing, unless somebody else has or had it. A mailbox may hold mail without having a person.
            harmless = takes_away or (not before and field in ('username', 'email', 'chat') and not others)
            if harmless:
                next_one[field] = after
            else:
                found.append(_change(field, uuid, before, after, name=label(uuid, now), others=others))
        kept[uuid] = next_one
    for name in sorted(set(digests) | set(state['rules'])):
        if digests.get(name) != state['rules'].get(name):
            found.append(_change('rules', name, state['rules'].get(name), digests.get(name), name=name, others=[]))
    if impersonate:
        found.append(_change('impersonate', '', False, True, name='', others=[]))
    return found, kept


# ---------- every five minutes ----------

def _of_an_administrator(state, change):
    who = state['people'].get(change['person'])
    return bool(change['kind'] in ('groups', 'account') and who and '*' in who['groups'] or change['kind'] == 'groups' and '*' in (change['after'] or ()))


def _at_once(state, change):
    return change['kind'] in AT_ONCE or _of_an_administrator(state, change) or change['kind'] == 'setup' and change['name'].startswith(RULE_WORDS)


def _in_turn(state, new):
    """The gravest kind first, then one of each kind in turn, so that no flood of one kind holds back another. Within a kind the
    accounts that are there longest come first: made-up ones have the highest numbers."""
    kinds = {}
    for change in new:
        who = state['people'].get(change['person'])
        kind = 'administrators' if _of_an_administrator(state, change) else change['kind']
        kinds.setdefault(kind, []).append((who['pk'] if who else float('inf'), change))
    turns = []
    for kind, rows in kinds.items():
        rows.sort(key=lambda row: row[0])
        turns += [(place, FIRST.index(kind), change) for place, (_, change) in enumerate(rows)]
    return [change for _, _, change in sorted(turns, key=lambda turn: turn[:2])]


def _beginning(state, urgent, now):
    """What was there already when the owner is told for the first time (the texts are new, or set-up has just ended) is no news: one notice a
    day, the gravest first, instead of all of them on the first day. All of it stands in the owner's list meanwhile. What happens afterwards is
    told at once. Answers (new, what may be told today of the rest)."""
    if not state.get('began'):
        state.update(began=now, held=[c['id'] for c in urgent])
    again = lambda c: c['id'] in state['entries'] and state['entries'][c['id']]['at'] > state['began']      # it happened once more
    waits = [c for c in urgent if c['id'] in state['held'] and not again(c)]
    state['held'] = [c['id'] for c in waits]
    return [c for c in urgent if c not in waits], waits if now - state.get('held_at', 0) >= DAY else []


def _sentences(changes):
    """What to say of them, in their order. Those with the same sentence are told as one: a sentence does not name a rule, and three rules
    changed by one update would be the same line three times."""
    found = {}
    for c in changes:
        code = 'notice_content_' + c['kind']
        values = {'name': c['name'] or 'Somebody', 'by': c.get('by') or 'Somebody', 'value': shown(c['after']), 'others': ', '.join(c['others'])}
        found.setdefault(rules.text(code, **values) if code in rules.TEXTS else c['id'], {'code': code, 'values': values, 'changes': []})['changes'].append(c)
    return list(found.values())


def _told(state, found):
    """Tell the owner of what is new, the gravest first: a difference once as long as it is there, an entry of the log again when more came
    after an hour. Only what was sent counts as told; the rest follows at the next comparisons. What was only written down because its text
    was not agreed yet has another mark, so it is told as soon as the text is there."""
    found, now = [c for c in found if c['kind'] != 'mailbox' or mode() != 'off'], int(time.time())
    mark = lambda c: c['id'] if 'notice_content_' + c['kind'] in rules.TEXTS else c['id'] + '?'
    entry = lambda c: state['entries'].get(c['id'])
    again = lambda c: entry(c) and entry(c)['at'] > entry(c)['told_at'] and now - entry(c)['told_at'] >= AGAIN_SECONDS
    known, sent = set(state['told']), 0
    # A line that was kept before its notice had a text is not kept again; what the owner must know at once is.
    kept = lambda c: c['id'] + '?' in known and not _at_once(state, c)
    new = _in_turn(state, [c for c in found if mark(c) not in known and not kept(c) or again(c)])
    urgent = [c for c in new if _at_once(state, c)]
    for change in [c for c in new if c not in urgent]:      # for Monday; a line is kept, so nothing has to wait for its turn
        _line(state, 'notice_content_' + change['kind'], name=change['name'], by=change.get('by') or 'Somebody', value=shown(change['after']),
              others=', '.join(change['others']))
        known.add(mark(change))
        if entry(change):
            entry(change)['told_at'] = now
        if change['kind'] == 'mailbox':
            _mailbox_waits(change)
    from erpnext_drive_integrations.custom_hr import mailbox_access
    if mailbox_access.quiet():      # the rest is not marked as told: it is, when set-up has ended
        new, today = [c for c in urgent if c['kind'] in ALWAYS], []
    else:
        new, today = _beginning(state, urgent, now)
    new, today = _sentences(new), _sentences(today)[:1]
    for same in new[:NOTICES] + today:
        done = apart(0, _say, same['code'], **same['values'])
        if done is None or done:
            left = [i for i in state.get('held', []) if i not in [c['id'] for c in same['changes']]]
            if left != state.get('held', []):      # only these count for the next day: a new notice every day must not hold the old ones back
                state.update(held=left, held_at=now)
            sent += done or 0
            for change in same['changes']:
                known.add(mark(change))
                if entry(change):
                    entry(change)['told_at'] = now
            which = [c['name'] for c in same['changes'] if c['kind'] in ('rules', 'setup')]
            if which:      # not in the sentence, but in the log and in the owner's list
                frappe.log_error(title='Content guard: the owner was told of a changed rule or sign-in flow', message=', '.join(plain(w) for w in which))
    if len(new) > NOTICES and now - state['more_at'] >= AGAIN_SECONDS:
        if _say('notice_content_more', count=len(new) - NOTICES) != 0:
            state['more_at'] = now
    state['told'] = [m for c in found for m in (mark(c), c['id'] + '?') if m in known]
    return sent


def _accept(state, kept):
    """The people as they are kept from here on. A name or mailbox somebody no longer has stays theirs."""
    for uuid, one in kept.items():
        for field in UNIQUE:
            _had(state, uuid, state['people'].get(uuid), field, one[field])
    state['people'] = kept


def _had(state, uuid, old, field, value):
    if old and old[field] and old[field] != value:
        state['had'].setdefault(field, {}).setdefault(old[field], [uuid, old['name'] or old['username']])


def _sign_again(state, people):
    """An approved mailbox without its signature would stay closed: it is stored again. Answers who still has none."""
    left = []
    for uuid, one in people.items():
        if one['mailbox'] and not one['signed'] and one['mailbox'] == state['people'][uuid]['mailbox']:
            try:
                _store(one['pk'], uuid, 'mailbox', one['mailbox'])
            except signin_service.Unavailable:
                left.append(one['username'])
    return left


def plain(value, most=60):
    """A name or value from the sign-in service, the mail server or an account, as it may stand in a sentence: on one line, without characters nobody
    sees (the two joiners of Indian scripts stay), without double quotes, and cut. So nobody writes a second sentence into a warning about themselves."""
    text = ''.join(c if c.isprintable() or c in '\u200c\u200d' else ' ' for c in str(value)).replace('"', "'").replace('\u201c', "'").replace('\u201d', "'")
    if most == 60:
        return ownership.short(text)
    text = ' '.join(text.split())
    return text if len(text) <= most else text[:most - 1].rstrip() + '\u2026'


def _plain(values):
    """An address may be longer than a name, and a list of groups names only those of the settings."""
    most = {'by': 60, 'name': 60, 'whose': 60, 'others': 120, 'value': 120, 'mailbox': 120}
    return {k: plain(v, most[k]) if k in most and isinstance(v, str) else v for k, v in values.items()}


def apart(otherwise, check, *args, **values):
    """One check by itself: when it fails, the error log says so and the others go on. Not when the database was busy or another was faster: then
    the whole job is undone and runs again."""
    try:
        return check(*args, **values)
    except (Changed, *ownership._busy()):
        raise
    except Exception:  # noqa: BLE001
        frappe.log_error(title='Content guard: one check failed, the others went on')
        return otherwise


def _say(code, mail=True, **values):
    """How many were told: 0 counts as not told, and it is tried again. Only an agreed text reaches the owner. Until then the administrators' error log has it (None), never the bare
    code on a screen."""
    if code in rules.TEXTS:
        return ownership.tell(ownership.users(), code, mail=mail, **_plain(values))
    unsaid(code, values)
    return None


def unsaid(code, values):
    if code not in rules.TEXTS:
        frappe.log_error(title=f'Content guard: {code}, no agreed text, nobody was told', message=json.dumps({k: v for k, v in values.items() if k != 'reason'}, default=str))      # administrators read this log


def _line(state, code, **values):
    """One line for Monday's report (`report_lines`)."""
    from erpnext_drive_integrations.custom_hr import mailbox_access
    state['lines'] = mailbox_access.still_needed(state.get('lines', []), TOLD) + [[int(time.time()), code, _plain(values)]]
    unsaid(code, values)


def report_lines(first, until):
    """The hook `admin_record_told`: what the comparison found and the owner was not told at once. `by` is the name in the sign-in service, or
    "Somebody": as what they acted is not known there, so there is no `role`. Fails when it cannot be read: then it is asked again."""
    state = read()
    if state is ownership.UNREADABLE:
        raise ValueError('content_guard')
    return [line for line in (state or {}).get('lines', []) if first.timestamp() <= line[0] < until.timestamp()]


def _mailbox_waits(change):
    """The HR Heads decide about a person's own mailbox: they are told, not the owner."""
    from erpnext_drive_integrations.custom_hr import mailbox_access
    code = 'notice_mailbox_waits'
    if mailbox_access.quiet():
        return
    if code in rules.TEXTS:
        ownership.tell(mailbox_access.access_holders(), code, **_plain({'name': change['name'], 'value': shown(change['after'])}))
    unsaid(code, {'name': change['name']})


# ---------- the owner's setting ----------

def mode():
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(SETTING)


def _keep_mode(state, people):
    """The setting as the sign-in service holds it, signed, on this system's own account there. Put back when it differs."""
    want, was = mode(), _mode_of(state['mode'])[0]
    if was in ORDER and ORDER.index(want) < ORDER.index(was) and (state.get('lowered') or {}).get('to') != want:      # the owner's own act, or somebody's with the owner's session
        state['lowered'] = {'to': want, 'told': False}
    if state.get('lowered') and not state['lowered']['told']:      # until somebody got it
        state['lowered']['told'] = bool(_say('notice_content_lowered', value=want))
    if state.get('lowered') and state['lowered']['told'] and was not in ORDER[ORDER.index(want) + 1:]:
        state['lowered'] = None
    _caller(state, people)
    says, now = people[state['caller']]['says'], int(time.time())
    if _mode_of(says)[0] == want and LASTS / 2 < _mode_of(says)[1] - now <= LASTS:     # also `on`: what is written must show in the log
        state['mode'] = says
        return
    text = f'{want} {now + LASTS}'
    state['unheard'] = state['unheard'] or now
    _store(people[state['caller']]['pk'], state['caller'], 'mode', text)
    state['mode'] = text


def _setting(state, people):
    """The setting as a difference, when somebody else changed it there: not what is wanted, and not our own last word either."""
    one = people.get(state['caller'])
    if not state['mode'] or one is None or one['says'] == state['mode'] or _mode_of(one['says'])[0] == mode():
        return []
    return [_change('rules', '', mode(), _mode_of(one['says'])[0], name=SETTING, others=[], ours=True)]


def _caller(state, people):
    """Our own account there, once."""
    if state['caller'] not in people:
        me = ((signin_service._client_call('GET', 'core/users/me/') or {}).get('user') or {}).get('pk')
        state['caller'] = next((uuid for uuid, p in people.items() if me is not None and p['pk'] == me), '')
        if not state['caller']:
            raise signin_service.Unavailable('The sign-in service does not name our own account.')


def setting_changed():
    """The settings page was saved with another value: at once, not at the next five minutes."""
    frappe.enqueue(__name__ + '.compare', queue='short', enqueue_after_commit=True)


def shown(value):
    # The administrators' group there always comes with '*': one word for both.
    return ', '.join('administrator' if v == '*' else str(v) for v in value if v != signin_service.ADMIN_GROUP) if isinstance(value, list) else str(value or '')


def _once_a_day(key, say):
    """A trouble that lasts, each with a mark of its own; `say` None: it has ended, and the next one is told at once. Marked only when somebody got it."""
    if say is None:
        if frappe.cache.get_value(key):
            frappe.cache.set_value(key, None)
    elif not frappe.cache.get_value(key) and say() != 0:
        frappe.cache.set_value(key, 1, expires_in_sec=86400)


def compare():
    """The job. {'code', 'open', 'told'}; `not_started` until the server command `start` ran. Whatever fails in it counts as "could not be
    checked", which the owner hears after an hour: a value nobody thought of must not switch the comparison off in silence."""
    try:
        return _compare()
    except (Changed, *ownership._busy()):
        raise
    except Exception:  # noqa: BLE001
        frappe.db.rollback()
        frappe.log_error(title='Content guard: the comparison failed')
        state = read()
        if not isinstance(state, dict):
            raise
        before = json.dumps(state, sort_keys=True)
        return _done(state, before, {'code': 'failed', 'told': _silent(state)})


def _compare():
    state = read()
    if state is None:
        return {'code': 'not_started'}
    if state is ownership.UNREADABLE:
        _once_a_day('content-guard:unreadable', lambda: _say('notice_content_unreadable'))
        return {'code': 'unreadable'}
    _once_a_day('content-guard:unreadable', None)
    before = json.dumps(state, sort_keys=True)
    # The log first: what happens between the two is then seen in the people now, or in the log next time, never in neither. Without the log
    # everything else goes on: whoever takes that right away must not switch the comparison off.
    try:
        log = events(state['log'])
    except signin_service.Unavailable:
        log = None
    try:
        people, digests, impersonate = look()
    except signin_service.Unavailable:
        return _done(state, before, {'code': 'not_read', 'told': _silent(state)})
    try:
        _caller(state, people)
    except signin_service.Unavailable:
        pass     # `_keep_mode` says it
    last, noted, acted, renamed = {uuid: _digest(p) for uuid, p in people.items()}, [], {}, apart([], _names_here, state, people)
    called = _called(state, people)
    try:
        if log:
            noted = entries(log[0], people, state['caller'], {uuid for uuid in last if last[uuid] != state['last'].get(uuid)}, called, acted)
    except signin_service.Unavailable:
        log = None
    found, kept = differences(state, people, digests, impersonate, called)
    for change in found:
        if change['kind'] == 'account':
            change['by'] = acted.get(change['person'], '')
    found += renamed
    _accept(state, kept)
    state['last'] = last
    if log:
        _write_down(state, noted + ([('log', '', 'missing', '')] if log[2] else []))
        state['log'] = log[1]
        if _heard(state, log[0], people):
            state.update(silent=0, silent_told=0)
        else:
            state['silent'], log = state['silent'] or state['unheard'], None
    found += _setting(state, people) + _standing(state)
    told = _told(state, found) + (0 if log else _silent(state))
    unsigned = apart([], _sign_again, state, people)
    try:
        _keep_mode(state, people)
    except signin_service.Unavailable:
        unsigned.append(SETTING)
    _once_a_day('content-guard:unsigned', unsigned and (lambda: frappe.log_error(title='Content guard: a signature was not stored at the sign-in service',
                                                                                 message=', '.join(unsigned)) and None) or None)
    return _done(state, before, {'code': 'compared' if log else 'no_log', 'open': len(found), 'told': told})


def _silent(state):
    """Something could not be read: after an hour the owner is told, and again every day it lasts."""
    now = int(time.time())
    state['silent'] = state['silent'] or now
    from erpnext_drive_integrations.custom_hr import mailbox_access
    if mailbox_access.quiet() or now - state['silent'] < SILENT_SECONDS or now - state['silent_told'] < 86400:
        return 0
    told = _say('notice_content_silent')
    if told != 0:
        state['silent_told'] = now
    return told or 0


def _done(state, before, answer):
    if json.dumps(state, sort_keys=True) != before:
        try:
            _keep(state)
        except Changed:      # the notices go back with it: the next comparison tells them
            frappe.db.rollback()
            return {'code': 'again'}
    return answer


# ---------- the owner decides ----------

def _not_read(error):
    from frappe import _
    from erpnext_drive_integrations.custom_hr import presence
    presence.refuse(_('The sign-in service could not be read: {0}').format(error), 'signin_service_error', frappe.ValidationError)


def _open():
    state = read()
    if state is None or state is ownership.UNREADABLE:
        ownership.refuse('server_only')
    try:
        people, digests, impersonate = look()
    except signin_service.Unavailable as error:
        _not_read(error)
    renamed = _names_here(state, people)
    found, kept = differences(state, people, digests, impersonate, _called(state, people))
    _accept(state, kept)
    return state, people, found + renamed + _setting(state, people) + _standing(state)


def _store(pk, uuid, kind, value):
    query = urllib.parse.urlencode({'person': pk, 'kind': kind, 'value': value, 'proof': proof(kind, uuid, value)})
    answer = signin_service._client_call('GET', f'core/applications/{APPLICATION}/check_access/?{query}') or {}
    if answer.get('passing') is not True:
        raise signin_service.Refused('refused')


def _owner_may(user, approve):
    """The owner decides everything but a mailbox; that only for an HR Head."""
    def may(change, approved, people):
        from erpnext_drive_integrations.custom_hr import mailbox_access
        if change['kind'] == 'mailbox':
            mailbox_access.may_change(user, change, approve, approved, people)
    return may


def _server_may(approve):
    """Whoever has access to the server takes a mailbox back, and never gives one: that is the HR Head's."""
    def may(change, approved, people):
        if change['kind'] == 'mailbox' and approve:
            ownership.refuse('mailbox_hr_head_only')
    return may


def _decide(ids, approve, may):
    """Every named difference, or none: one that is no longer there is refused, because the owner decided about something else."""
    ids = json.loads(ids) if isinstance(ids, str) else ids
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
        ownership.refuse('not_found')
    own = []
    state, people, found = _open()
    chosen = [c for c in found if c['id'] in ids]
    if len(chosen) != len(set(ids)):
        ownership.refuse('not_found')
    for change in chosen:
        may(change, state, people)
    stays = []
    for change in chosen:
        who, kind = change['person'], change['kind']
        if change['id'] in state['entries']:      # something that happened: read, and out of the list
            del state['entries'][change['id']]
            ownership.record(f'{"known" if approve else "not known"}: {change["by"]}: {kind}: {change["name"]}')
            continue
        value = change['after'] if approve else change['before']
        if change.get('ours'):      # the next comparison puts it back by itself
            stays.append(change['id'])
            continue
        if kind == 'mailbox' or (kind == 'drive_admin' and not approve):
            try:
                _store(people[who]['pk'], who, kind, value or '' if kind == 'mailbox' else 'no')
            except signin_service.Unavailable as error:
                _not_read(error)
        elif not approve or kind in ('impersonate', 'drive_admin'):
            stays.append(change['id'])     # only the sign-in service can put it back: it stays in the list
            continue
        if kind == 'mailbox' and approve:
            own.append({'who': frappe.session.user, 'name': change['name'], 'mailbox': value})
        if kind == 'rules':
            state['rules'] = {k: v for k, v in dict(state['rules'], **{who: value}).items() if v is not None}
        elif 'user' in change:      # their name here
            state['names'][who] = {'user': change['user'], 'name': value}
        elif kind != 'drive_admin':
            _had(state, who, state['people'][who], kind, value) if kind in UNIQUE else None
            state['people'][who]['name' if kind == 'account' else kind] = value      # of an account only the shown name is compared
        ownership.record(f'{"approved" if approve else "refused"}: {kind} of {change["name"]}: {shown(change["after"])}')
    state['told'] = [i for i in state['told'] if i.rstrip('?') not in ids or i.rstrip('?') in stays]
    try:
        _keep(state)
    except Changed:
        ownership.refuse('request_too_old')
    for each in own:
        from erpnext_drive_integrations.custom_hr import mailbox_access
        mailbox_access.note('line_mailbox_own', **mailbox_access.doer(each.pop('who')), **each)
    return {'code': 'done', 'stays': stays}


@frappe.whitelist(methods=['GET'])
def content_changes():
    """`items`: `id`, `kind` (username, email, mailbox, chat, groups, drive_admin, rules, impersonate; from the event log: account, setup,
    secret, recovery, log, with `by`, and how often in `after`; an `account` whose shown name, there or here, was changed has the names in `before` and `after`), `name`, `before`, `after`, `others` (who has or had the same); `started`. Refusals: phone_only, owner_only, server_only, signin_service_error."""
    from erpnext_drive_integrations.custom_hr import access
    if not access.is_owner(ownership.require_app()):
        ownership.refuse('owner_only')
    if read() is None:
        return {'code': 'done', 'started': False, 'items': []}
    state, people, found = _open()
    from erpnext_drive_integrations.custom_hr import mailbox_access
    found = [c for c in found if c['kind'] != 'mailbox' or mailbox_access.whose_answer(c, state, people) == 'owner']
    return {'code': 'done', 'started': True, 'items': [
        {'id': c['id'], 'kind': c['kind'], 'name': c['name'], 'by': c.get('by', ''), 'others': c['others'],
         'before': '' if c['kind'] == 'rules' else shown(c['before']), 'after': '' if c['kind'] == 'rules' else shown(c['after'])} for c in found]}


@frappe.whitelist(methods=['POST'])
def content_change_decide(ids, approve, request_id=None):
    """The owner accepts or refuses differences by their `id`; a mailbox only for an HR Head (else `mailbox_hr_head_only`). `stays`: those only the sign-in service can put back.
    Refusals: those of every owner decision, not_found, server_only, signin_service_error, request_too_old."""
    yes = str(approve).lower() in ('1', 'true')

    def decide():
        return _decide(ids, yes, _owner_may(ownership.signed_owner(), yes))
    return request_log.once('content_change_decide', request_id, decide, content={'ids': ids, 'approve': yes})


# ---------- on the server ----------

def _server():
    if not ownership.console():
        ownership.refuse('server_only')


def start():
    """What is there now becomes the approved state, and every mailbox gets its signature. Answers who has what, for the owner
    to read. Again: only stores the signatures that are missing; `stop` first for a new beginning."""
    _server()
    state = read()
    if isinstance(state, dict):
        state, people, found = _open()
        return {'code': 'already_started', 'open': len(found), 'without_signature': _sign_again(state, people)}
    place = events(None)[1]
    people, digests, impersonate = look()
    state = {'v': 0, 'people': people, 'rules': digests, 'told': [], 'silent': 0, 'silent_told': 0, 'more_at': 0, 'unheard': 0, 'drive_admin': '', 'caller': '', 'mode': '',
             'had': {}, 'entries': {}, 'lines': [], 'log': place, 'last': {uuid: _digest(p) for uuid, p in people.items()}}
    from erpnext_drive_integrations.custom_hr import mailbox_access
    if not mailbox_access.quiet():      # else it begins when set-up has ended
        state.update(began=int(time.time()), held=[c['id'] for c in differences(state, people, digests, impersonate)[0]], held_at=0)
    _names_here(state, people)
    unsigned = _sign_again(state, people)
    _keep_mode(state, people)
    _keep(state)
    frappe.db.set_global(STARTED, '1')     # `bench execute` commits
    return {'code': 'started', 'mailbox_approval': _mode_of(state['mode'])[0], 'impersonate': impersonate, 'without_signature': unsigned,
            'mailboxes': sorted([p['username'], p['mailbox']] for p in people.values() if p['mailbox']),
            'groups': sorted([p['username'], shown(p['groups'])] for p in people.values() if p['groups'])}


def drive_admin(user):
    """The one person Drive's Admin role goes to: the owner. The one before loses it."""
    _server()
    if user not in ownership.users():
        ownership.refuse('owner_only')
    state, people, _ = _open()
    name = signin_service.username(user)
    found = [uuid for uuid, p in people.items() if name in (p['username'].lower(), p['email'])]
    if len(found) != 1:
        ownership.refuse('not_found')
    before = state['drive_admin']
    if before and before != found[0] and before in people:
        _store(people[before]['pk'], before, 'drive_admin', 'no')
    _store(people[found[0]]['pk'], found[0], 'drive_admin', 'yes')
    state['drive_admin'] = found[0]
    _keep(state)
    return {'code': 'done', 'before': before != found[0] and people.get(before, {}).get('username') or None}


def decide_on_server(ids, approve):
    """The way when the owner's phone cannot: the person with access to the server, on the owner's word."""
    _server()
    yes = str(approve).lower() in ('1', 'true')
    return _decide(ids, yes, _server_may(yes))


def changes_on_server():
    _server()
    return _open()[2]


def stop():
    """The way back: nothing is compared any more. First take the key out of the sign-in service's profile, or mail stops for new people."""
    _server()
    return _forget()


def after_test_refresh():
    """The refresh of the test site from production (operations/quarantine.py): production says "started", but its approved state never
    comes along. The test site starts its own (docs/sop/test-data-refresh.md)."""
    if not ownership.console() or frappe.conf.get('cloud_test_copy') is not True:
        ownership.refuse('server_only')
    from erpnext_drive_integrations.portal import sso
    return _forget() if sso.enabled() else frappe.db.set_global(STARTED, None)


def _forget():
    from erpnext_drive_integrations.custom_hr import mailbox_access
    mailbox_access.forget()
    with _registry() as db:
        db.execute('DELETE FROM content_guard WHERE site=?', (frappe.local.site,))
    frappe.db.set_global(STARTED, None)
    return {'code': 'stopped'}
