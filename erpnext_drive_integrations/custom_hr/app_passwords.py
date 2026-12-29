"""App passwords are not for people (P360): the business system's half.

The rule is in the sign-in service's own database (integrations/authentik/app-passwords): an app password of a person ends minutes after
it was made, or cannot be made at all. Each new one leaves an entry in that service's event log. Every minute this module

* reads the new entries and raises a serious alert, which is mailed at once: for whom, by whom, when; never the value or the name somebody gave it. Our own
  service accounts' too. One alert for an account and an hour, with the number, so nobody can bury the others under a thousand;
* reads the list of app passwords as well: one that is there without an entry is told the same way, and so is an entry that was deleted;
* once, when it starts: lists the app passwords there are. It removes none;
* once a day: makes one for its own service account, looks that it ends soon (or is refused, where the site config says so) and was noted, and deletes it.
  The rule being gone, or a check that cannot run, is a serious alert too.

A try that is refused raises no alert. Off until the site config has `cloud_app_passwords`: `true`, or "refuse" where the tool's profile says refuse.
What is kept between two minutes (`STATE`) has a fixed limit, because the place it is kept in has one.
Guide: docs/guides/app-passwords.md. Written with AI assistance (Claude).
"""
import datetime
import hashlib
import json
import secrets
import urllib.parse

import frappe

from erpnext_drive_integrations.custom_hr import content_guard, ownership, signin_service

CONFIG_KEY = 'cloud_app_passwords'
STATE = 'app_passwords_state'
SOURCE = 'custom_hr'
ACTION = 'custom_app_password'             # integrations/authentik/app-passwords writes it
CHECK = 'app-passwords-check-'
LONGEST = datetime.timedelta(minutes=62)   # the longest end that can be set there is 60 minutes; the two clocks may differ a little
ASKED = datetime.timedelta(hours=3)        # what the check asks for: too long, and still an end if it should stay behind
DAY, AGAIN = datetime.timedelta(days=1), datetime.timedelta(hours=1)
SILENT = datetime.timedelta(hours=1)       # so long the sign-in service may give no answer before it is told
SINGLY = 10                                # so many alerts of their own at a time, one for each account; the rest in one
OPEN = 100                                 # and so many of them open; then the rest in one too
SEEN = 200                                 # so many entries of the log are remembered
EACH, KNOWN = 20, 1000                     # app passwords remembered one by one: for one account (above that, only how many), and altogether
WEEK = datetime.timedelta(days=7)          # the list of the start is closed then, whoever is still on it
SHELL = 'authentik-shell'                  # the name under which authentik notes what is done in its own shell
WHO = datetime.timedelta(minutes=1)        # the note of who did it may come a moment after the other

# Proposals, not agreed with the owner yet.
TEXTS = {
    'made': ('App password made for {name}', "By {who}, {time}. Ends {ends}. Delete it if you don't know why."),
    'several': ('{number} app passwords made for {name}', "The last by {who}, {time}. They end by {ends}. Delete them if you don't know why."),
    'several_never': ('{number} app passwords made for {name}', "The last by {who}, {time}. At least one never ends. Delete them if you don't know why."),
    'more': ('{number} more app passwords made', 'See the list in the sign-in service.'),
    'today': ('App passwords today: {number}', '{rows}'),
    'row': '{name}, ends {ends}', 'rest': 'and {number} more',
    'gone': ('The rule for app passwords does not hold', 'Tell the operator.'),
    'deleted': ('A record of an app password was deleted', 'Tell the operator.'),
    'silent': ('App passwords are not being checked', 'Tell the operator.'),
    'server': 'the server', 'unknown': 'someone unknown', 'never': 'never',
}


class NotHeld(Exception):
    """The rule does not hold. The word says what was seen, for the operator's log."""


def mode():
    """What the operator set at the sign-in service, said again in the site config: short, refuse, or '' while this is off."""
    given = frappe.conf.get(CONFIG_KEY)
    return 'short' if given is True or given == 'short' else 'refuse' if given == 'refuse' else ''


def _state():
    try:
        kept = json.loads(frappe.db.get_global(STATE) or '{}')
    except ValueError:
        kept = {}
    return kept if isinstance(kept, dict) else {}


def _alert(key, text, severity='critical', resolved=False, **values):
    """One entry in the administrators' inbox; a serious one is mailed there at once. A failure is not swallowed: the entry is then read again."""
    from erpnext_drive_integrations.admin_alerts import api as alerts
    if not alerts.enabled():
        return
    title, detail = (part.format(**values) for part in TEXTS[text])
    try:
        link = signin_service.config()[0] + '/if/admin/#/core/tokens'
    except signin_service.Unavailable:
        link = ''
    alerts.upsert(SOURCE, alerts.validate({'key': key, 'severity': severity, 'title': title[:140], 'detail': detail[:2000],
                                           'state': 'resolved' if resolved else 'open', 'link': link}))


def _time(value, none=''):
    return ownership.shown(value)[:16].replace('T', ' ') if value else none


def _iso(value):
    return str(value).replace('Z', '+00:00') if value else None


def _call(method, path, data=None, ok=(200,)):
    from erpnext_drive_integrations.phone_app import signup_authentik
    try:
        return signin_service.client().call(method, path, data, ok=ok)
    except signup_authentik.SigninServiceError as error:
        failed = signin_service.Unavailable(str(error))
        failed.status = error.status
        raise failed from None


def _tokens():
    """Every app password that has not ended: [{identifier, pk, user, name, ends}]. Those with an end come longest first, so the ended ones, which stay in the
    list for a while, are not read through."""
    from erpnext_drive_integrations.phone_app import signup_authentik
    lasts = lambda row: not row.get('expires') or ownership.when(_iso(row['expires'])) > ownership.now()
    path = 'core/tokens/?intent=app_password&page_size=100&'
    try:
        client = signin_service.client()
        rows = content_guard._rows(client, path + 'expiring=false&ordering=identifier')
        rows += [r for r in content_guard._rows(client, path + 'expiring=true&ordering=-expires', lambda rows: lasts(rows[-1])) if lasts(r)]
    except signup_authentik.SigninServiceError as error:
        raise signin_service.Unavailable(str(error)) from None
    found = {str(r.get('pk')): {'identifier': str(r.get('identifier')), 'pk': str(r.get('pk')).replace('-', ''), 'user': r.get('user'),
                                'name': str((r.get('user_obj') or {}).get('username') or ''), 'ends': _iso(r.get('expires')) if r.get('expiring') else None} for r in rows}
    return list(found.values())


# ---------- the alert for a new one ----------

def _who(token, at=None):
    """Who did it, from the service's own note of the same moment (`at` None: the newest note). None when there is none, or not yet."""
    rows = (_call('GET', 'events/events/?' + urllib.parse.urlencode([('context_model_pk', token), ('context_model_name', 'token'), ('actions', 'model_created'),
                                                                     ('actions', 'model_updated'), ('ordering', '-created'), ('page_size', 20)])) or {}).get('results') or []
    near = [(abs(content_guard._at(r) - at) if at else WHO, r) for r in rows if at is None or abs(content_guard._at(r) - at) <= WHO]
    name = str((min(near, key=lambda n: n[0])[1].get('user') or {}).get('username') or '') if near else ''
    return TEXTS['server'] if name == SHELL else name or None


def _account(value):
    return value if type(value) is int else 0


def _short(account, token):
    """An app password as it is remembered. Another account's is another one."""
    return hashlib.sha256(f'{account}:{token}'.encode()).hexdigest()[:10]


def _raise(state, found):
    """The alerts. `found`: {account: {number, at, token, name, ends, who}}, about the newest of each; `ends` None: one of them never ends."""
    alerts, over = state.setdefault('open', {}), 0
    for place, (account, new) in enumerate(found.items()):
        key = f'app-password.{account}.{new["at"].astimezone(datetime.timezone.utc):%y%m%d%H}'      # an hour later it is mailed again
        if place >= SINGLY or (key not in alerts and len(alerts) >= OPEN):
            over += new['number']
            continue
        before = alerts.get(key)
        number = new['number'] + (before['number'] if before else 0)
        ends = new['ends'] and (max(new['ends'], before['ends'], key=ownership.when) if before and before['ends'] else None if before else new['ends'])
        alerts[key] = {'number': number, 'ends': ends}
        text = 'made' if number == 1 else 'several' if ends else 'several_never'
        _alert(key, text, number=number, name=new['name'][:80], who=(new['who'] or TEXTS['unknown'])[:80], time=_time(new['at'].isoformat()), ends=_time(ends, TEXTS['never']))
    if over:
        now, before = ownership.now(), state.get('more') or {'key': None, 'number': 0}
        key = f'app-passwords-more.{now:%y%m%d%H}'
        if before['key'] not in (None, key):
            _alert(before['key'], 'more', resolved=True, number=before['number'])
        state['more'] = {'key': key, 'number': over + (before['number'] if before['key'] == key else 0), 'at': now.isoformat()}
        _alert(key, 'more', number=state['more']['number'])


def _tell(state, now):
    """Alerts for the entries since the last time."""
    new, place, gone = content_guard.events(state.get('log'), [('action', ACTION)], SEEN)
    waited, state['waiting'] = state.get('waiting') or {}, {}
    entries = {}
    for event in new:
        said = event.get('context') if isinstance(event.get('context'), dict) else {}
        if event.get('action') == ACTION:
            entries[str(event['pk'])] = {'account': _account(said.get('account')), 'token': str(said.get('token') or '')[:64], 'name': str(said.get('account_name') or '')[:80],
                                         'ends': _iso(said.get('ends')), 'at': content_guard._at(event).isoformat()}
    lost = {pk: row for pk, row in waited.items() if pk not in entries}      # read a minute ago, not told yet, and deleted since
    accounts = {}
    for pk, row in sorted({**entries, **lost}.items(), key=lambda e: ownership.when(e[1]['at'])):
        if row['token'] not in (state.get('mine') or []):
            accounts.setdefault(row['account'], []).append((pk, row))
            now['noted'].setdefault(row['account'], set()).add(_short(row['account'], row['token']))
    found = {}
    for account, rows in accounts.items():
        last, at = rows[-1][1], ownership.when(rows[-1][1]['at'])
        who = _who(last['token'], at) if len(found) < SINGLY else None
        waits = ownership.now() - ownership.when(rows[0][1]['at']) < WHO     # from the oldest, so newer ones do not put it off
        if who is None and waits and len(new) <= SINGLY and not any(pk in lost for pk, _ in rows):
            for pk, row in rows:
                place['seen'].pop(pk, None)                      # read again in a minute, when the note of who did it is there
                state['waiting'][pk] = row
            continue
        ends = [row['ends'] for _, row in rows]
        found[account] = {'number': len(rows), 'at': at, 'token': last['token'], 'name': last['name'], 'who': who,
                          'ends': max(ends, key=ownership.when) if all(ends) else None}
    _raise(state, found)
    if gone or lost:
        state['deleted'] = ownership.now().isoformat()
        _alert('app-passwords-deleted', 'deleted')
    if 'known' in state:                                         # also when the list cannot be read just now
        _remember(state, {account: (state['known'].get(str(account)), noted) for account, noted in now['noted'].items()})
    state['log'] = place


# ---------- one without an entry ----------

def _remember(state, more):
    """`more`: {account: (what was known, the short names that come to it)}. Up to EACH of an account one by one, above that their number."""
    for account, (before, come) in more.items():
        if isinstance(before, int):
            state['known'][str(account)] = before + len(come)
        else:
            both = sorted({*(before or ()), *come})
            state['known'][str(account)] = both if len(both) <= EACH else len(both)
    size = lambda kept: 1 if isinstance(kept, int) else 1 + len(kept)
    total = sum(map(size, state['known'].values()))
    while total > KNOWN:
        total -= size(state['known'].popitem()[1])
        state['full'] = True


def _compare(state, now):
    """An app password that is there without an entry in the log is told too. `now['there']` was read before the log, so an entry cannot be on its way."""
    first, known, there, found = 'known' not in state, state.get('known') or {}, {}, {}
    for row in now['there']:
        if row['pk'] not in (state.get('mine') or []):
            there.setdefault(_account(row['user']), {})[_short(_account(row['user']), row['pk'])] = row
    full = state.pop('full', False)
    for account, rows in there.items():
        before, noted = known.get(str(account)), now['noted'].get(account, set())
        new = [r for short, r in rows.items() if short not in noted and (isinstance(before, int) or short not in (before or ()))]
        number = len(rows.keys() | noted) - before if isinstance(before, int) else len(new)
        if number > 0 and new and not first and not full:
            row = new[-1]
            ends = [r['ends'] for r in new]
            found[account] = {'number': number, 'at': ownership.now(), 'token': row['pk'], 'name': row['name'],
                              'who': _who(row['pk']) if len(found) < SINGLY else None, 'ends': max(ends, key=ownership.when) if all(ends) else None}
    _raise(state, found)
    state['known'] = {}
    _remember(state, {a: ((), there.get(a, {}).keys() | now['noted'].get(a, set())) for a in {**there, **now['noted']}})
    if state.get('full'):                                        # too many to tell a new one: that is told as "not being checked" after an hour
        state['failing'].setdefault('many', ownership.now().isoformat())
    else:
        state['failing'].pop('many', None)


# ---------- once, and once a day ----------

def _list(state, now):
    rows = sorted(now['there'], key=lambda r: (r['ends'] is not None, r['name']))
    if rows:
        lines = [TEXTS['row'].format(name=r['name'], ends=_time(r['ends'], TEXTS['never'])) for r in rows]
        shown = size = 0
        while shown < len(lines) and size + len(lines[shown]) < 1950:      # the inbox takes 2000 characters
            size, shown = size + len(lines[shown]) + 1, shown + 1
        text = '\n'.join(lines[:shown] + ([TEXTS['rest'].format(number=len(lines) - shown)] if shown < len(lines) else []))
        _alert('app-passwords-today', 'today', severity='warning', number=len(rows), rows=text)
        state['start'] = {'at': ownership.now().isoformat(), 'accounts': sorted({_account(r['user']) for r in rows})[:KNOWN]}
    state['listed'] = True


def _delete(identifier):
    _call('DELETE', f'core/tokens/{urllib.parse.quote(identifier, safe="")}/', ok=(204, 404))


def _make(intent):
    name = CHECK + secrets.token_hex(8)
    made = _call('POST', 'core/tokens/', {'identifier': name, 'intent': intent, 'expiring': True, 'expires': (ownership.now() + ASKED).isoformat()}, ok=(201,))
    return name, str((made or {}).get('pk') or '').replace('-', '')


def _other_kind():
    """The making failed. Is it the rule, or the service? Unavailable when another kind of token cannot be made either."""
    name, _ = _make('api')
    _delete(name)


def _try(state):
    """One app password for our own account. NotHeld when the rule is gone or not the one the site config names, Unavailable when it could not be tried."""
    own = ((_call('GET', 'core/users/me/') or {}).get('user') or {}).get('pk')
    for row in _tokens():
        if row['user'] == own and row['identifier'].startswith(CHECK):      # one that stayed behind
            _delete(row['identifier'])
    started = ownership.now() - datetime.timedelta(minutes=2)
    try:
        name, token = _make('app_password')
    except signin_service.Unavailable as error:
        if error.status != 500:
            raise
        _other_kind()
        if mode() == 'refuse':
            return
        raise NotHeld('none can be stored, though the site config does not say refuse') from None
    state['mine'] = [token]
    try:
        if mode() == 'refuse':
            raise NotHeld('one could be made, though the site config says refuse')
        kept = _call('GET', f'core/tokens/{name}/') or {}
        if not kept.get('expiring') or not kept.get('expires') or ownership.when(_iso(kept['expires'])) - ownership.now() > LONGEST:
            raise NotHeld('it did not end in time')
        if not _noted(token, started):
            raise NotHeld('it was not noted, so nobody would be told')
    finally:
        _delete(name)


def _noted(token, started):
    """Is there an entry for it? All entries since then are read, however many others were made meanwhile."""
    from erpnext_drive_integrations.phone_app import signup_authentik
    path = 'events/events/?' + urllib.parse.urlencode({'action': ACTION, 'ordering': '-created', 'page_size': 100})
    try:
        rows = content_guard._rows(signin_service.client(), path, lambda rows: content_guard._at(rows[-1]) >= started)
    except signup_authentik.SigninServiceError as error:
        raise signin_service.Unavailable(str(error)) from None
    return any((r.get('context') or {}).get('token') == token for r in rows)


def _tidy(state):
    """An alert is over when what it told of has ended or is gone."""
    from erpnext_drive_integrations.admin_alerts import api as alerts
    there = {str(_account(r['user'])) for r in _tokens() if r['pk'] not in (state.get('mine') or [])}
    now, still = ownership.now(), {}
    for row in frappe.get_all(alerts.DOCTYPE, filters={'status': 'Open', 'alert_key': ['like', f'{SOURCE}:app-password.%']}, fields=['alert_key', 'title', 'detail', 'severity']):
        key = row['alert_key'].partition(':')[2]
        kept = (state.get('open') or {}).get(key) or {'number': 1, 'ends': None}
        if (kept['ends'] and ownership.when(kept['ends']) <= now) or key.split('.')[1] not in there:
            alerts.upsert(SOURCE, alerts.validate({'key': key, 'severity': row['severity'], 'title': row['title'], 'detail': row['detail'] or '', 'state': 'resolved'}))
        else:
            still[key] = kept
    state['open'] = still
    if state.get('more') and ownership.when(state['more']['at']) + DAY <= now:
        _alert(state['more']['key'], 'more', resolved=True, number=state['more']['number'])
        del state['more']
    if state.get('deleted') and ownership.when(state['deleted']) + DAY <= now:
        _alert('app-passwords-deleted', 'deleted', resolved=True)
        del state['deleted']
    start = state.get('start')
    if start and (ownership.when(start['at']) + WEEK <= now or not there & {str(a) for a in start['accounts']}):
        _alert('app-passwords-today', 'today', severity='warning', resolved=True, number=0, rows='')
        del state['start']


def _daily(state, _now):
    """Its next time is kept first: a check that fails is tried again in an hour, not every minute."""
    state['next'] = (ownership.now() + AGAIN).isoformat()
    _keep(state)
    try:
        _try(state)
    except NotHeld as error:
        frappe.log_error(title='App passwords: the rule does not hold', message=str(error))
        _alert('app-passwords-rule', 'gone')
        return
    _alert('app-passwords-rule', 'gone', resolved=True)
    _tidy(state)
    state['next'] = (ownership.now() + DAY).isoformat()


# ---------- the job ----------

def tick():
    """Every minute. {'code'}: off, done, not_read. New ones are told first, so a check that fails holds no alert back."""
    if not mode():
        return {'code': 'off'}
    state, now = _state(), {'noted': {}}
    # The list is read before the log: what is on the list then has its entry in the log.
    read = _part(state, now, 'read', lambda _, now: now.update(there=_tokens()))
    told = _part(state, now, 'log', _tell)
    held = [read, told]
    if read and told:
        held.append(_part(state, now, 'compare', _compare))
    parts = [('list', _list)] if read and not state.get('listed') else []
    if not state.get('next') or ownership.when(state['next']) <= ownership.now():
        parts.append(('daily', _daily))
    held += [_part(state, now, name, part) for name, part in parts]
    late = [since for since in (state.get('failing') or {}).values() if ownership.now() - ownership.when(since) >= SILENT]
    if late or not state.get('failing'):
        _alert('app-passwords-silent', 'silent', resolved=not late)
    _keep(state)
    return {'code': 'done' if all(held) else 'not_read'}


def _part(state, now, name, part):
    """One part and what it raised, stored together; or nothing of it, and since when it fails."""
    failing = state.setdefault('failing', {})
    before = json.dumps(state)
    try:
        part(state, now)
        failing.pop(name, None)
        _keep(state)
        return True
    except Exception as error:  # noqa: BLE001 - whatever fails counts as "not checked", which is told after an hour
        frappe.db.rollback()
        kept = {key: state[key] for key in ('mine', 'next') if key in state}     # the check's own one, and when to try again
        state.clear()
        state.update({**json.loads(before), **kept})
        state['failing'].setdefault(name, ownership.now().isoformat())
        if not isinstance(error, signin_service.Unavailable):
            frappe.log_error(title='App passwords: the check failed')
        _keep(state)
        return False


def _keep(state):
    frappe.db.set_global(STATE, json.dumps(state))
    frappe.db.commit()
