"""App passwords are not for people (P360): the business system's half.

The rule is in the sign-in service's own database (integrations/authentik/app-passwords): an app password of a person ends minutes after
it was made, or cannot be made at all. Each new one leaves an entry in that service's event log. Every minute this module

* reads the new entries and raises one serious alert for each, which is mailed at once: for whom, by whom, when; never the value or the name
  somebody gave it. Our own service accounts' too;
* once, when it starts: lists the app passwords there are. It removes none;
* once a day: makes one for its own service account, looks that it ends soon (or is refused) and was noted, and deletes it. The rule being
  gone, or a check that cannot run, is a serious alert too.

A try that is refused raises no alert. Off until the site config has `cloud_app_passwords: true`.
Guide: docs/guides/app-passwords.md. Written with AI assistance (Claude).
"""
import datetime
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
SINGLY = 10                                # so many alerts of their own in one minute; the rest in one
SHELL = 'authentik-shell'                  # the name under which authentik notes what is done in its own shell
WHO = datetime.timedelta(minutes=1)        # the note of who did it may come a moment after the other

# Proposals, not agreed with the owner yet.
TEXTS = {
    'made': ('App password made for {name}', "By {who}, {time}. Ends {ends}. Delete it if you don't know why."),
    'more': ('{number} more app passwords made', 'See the list in the sign-in service.'),
    'today': ('App passwords today: {number}', '{rows}'),
    'row': '{name}, ends {ends}',
    'gone': ('App passwords have no short end any more', 'Tell the operator.'),
    'silent': ('App passwords are not being checked', 'Tell the operator.'),
    'server': 'the server', 'never': 'never',
}


class NotHeld(Exception):
    """The rule does not hold. The word says what was seen, for the operator's log."""


def on():
    return frappe.conf.get(CONFIG_KEY) is True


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
    """Every app password there is, ended ones left out: [{identifier, pk, user, name, ends}]."""
    from erpnext_drive_integrations.phone_app import signup_authentik
    try:
        rows = content_guard._rows(signin_service.client(), 'core/tokens/?intent=app_password&page_size=100')
    except signup_authentik.SigninServiceError as error:
        raise signin_service.Unavailable(str(error)) from None
    found = [{'identifier': str(r.get('identifier')), 'pk': str(r.get('pk')).replace('-', ''), 'user': r.get('user'),
              'name': str((r.get('user_obj') or {}).get('username') or ''), 'ends': _iso(r.get('expires')) if r.get('expiring') else None} for r in rows]
    return [r for r in found if r['ends'] is None or ownership.when(r['ends']) > ownership.now()]


# ---------- the alert for a new one ----------

def _who(token, at):
    """Who did it, from the service's own note of the same moment; None when there is none (it was done on the server, or the note is not there yet)."""
    rows = (_call('GET', 'events/events/?' + urllib.parse.urlencode([('context_model_pk', token), ('context_model_name', 'token'), ('actions', 'model_created'),
                                                                     ('actions', 'model_updated'), ('ordering', '-created'), ('page_size', 20)])) or {}).get('results') or []
    near = [(abs(content_guard._at(r) - at), r) for r in rows if abs(content_guard._at(r) - at) <= WHO]
    if not near:
        return None
    name = str((min(near, key=lambda n: n[0])[1].get('user') or {}).get('username') or '')
    return TEXTS['server'] if name in ('', SHELL) else name


def _tell(state):
    """Alerts for the entries since the last time."""
    new, place, _ = content_guard.events(state.get('log'), [('action', ACTION)])
    told = 0
    for event in new:
        said, at = event.get('context') or {}, content_guard._at(event)
        token = str(said.get('token') or '')
        if event.get('action') != ACTION or token in (state.get('mine') or []):
            continue
        who = _who(token, at) if told < SINGLY else None
        if who is None and told < SINGLY and ownership.now() - at < WHO:
            place['seen'].pop(str(event['pk']), None)        # read again in a minute, when the note of who did it is there
            continue
        told += 1
        if told <= SINGLY:
            _alert(f'app-password.{token}'.lower(), 'made', name=str(said.get('account_name') or '')[:80], who=(who or TEXTS['server'])[:80], time=_time(at.isoformat()),
                   ends=_time(_iso(said.get('ends')), TEXTS['never']))
    if told > SINGLY:
        _alert('app-passwords-more', 'more', number=told - SINGLY)
    state['log'] = place


# ---------- once, and once a day ----------

def _list(state):
    rows = _tokens()
    if rows:
        lines = [TEXTS['row'].format(name=r['name'], ends=_time(r['ends'], TEXTS['never'])) for r in rows]
        _alert('app-passwords-today', 'today', severity='warning', number=len(rows), rows='\n'.join(lines))
    state['listed'] = True


def _delete(identifier):
    _call('DELETE', f'core/tokens/{urllib.parse.quote(identifier, safe="")}/', ok=(204, 404))


def _make(intent):
    name = CHECK + secrets.token_hex(8)
    made = _call('POST', 'core/tokens/', {'identifier': name, 'intent': intent, 'expiring': True, 'expires': (ownership.now() + ASKED).isoformat()}, ok=(201,))
    return name, str((made or {}).get('pk') or '').replace('-', '')


def _refused():
    """The making failed. Is it the rule, or the service? Another kind of token tells."""
    name, _ = _make('api')
    _delete(name)


def _try(state):
    """One app password for our own account. NotHeld when the rule is gone, Unavailable when it could not be tried."""
    own = ((_call('GET', 'core/users/me/') or {}).get('user') or {}).get('pk')
    for row in _tokens():
        if row['user'] == own and row['identifier'].startswith(CHECK):      # one that stayed behind
            _delete(row['identifier'])
    try:
        name, token = _make('app_password')
    except signin_service.Unavailable as error:
        if error.status != 500:
            raise
        return _refused()
    state['mine'] = [token]
    try:
        kept = _call('GET', f'core/tokens/{name}/') or {}
        if not kept.get('expiring') or not kept.get('expires') or ownership.when(_iso(kept['expires'])) - ownership.now() > LONGEST:
            raise NotHeld('it did not end in time')
        rows = (_call('GET', 'events/events/?' + urllib.parse.urlencode({'action': ACTION, 'ordering': '-created', 'page_size': 50})) or {}).get('results') or []
        if not any((r.get('context') or {}).get('token') == token for r in rows):
            raise NotHeld('it was not noted, so nobody would be told')
    finally:
        _delete(name)


def _tidy():
    """An alert is over when its app password is gone or has ended."""
    from erpnext_drive_integrations.admin_alerts import api as alerts
    there = {r['pk'] for r in _tokens()}
    for row in frappe.get_all(alerts.DOCTYPE, filters={'status': 'Open', 'alert_key': ['like', f'{SOURCE}:app-password.%']}, fields=['alert_key', 'title', 'detail', 'severity']):
        key = row['alert_key'].partition(':')[2]
        if key.partition('.')[2] not in there:
            alerts.upsert(SOURCE, alerts.validate({'key': key, 'severity': row['severity'], 'title': row['title'], 'detail': row['detail'] or '', 'state': 'resolved'}))


def _daily(state):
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
    _tidy()
    state['next'] = (ownership.now() + DAY).isoformat()


# ---------- the job ----------

def tick():
    """Every minute. {'code'}: off, done, not_read. New ones are told first, so a check that fails holds no alert back."""
    if not on():
        return {'code': 'off'}
    state = _state()
    parts = [('log', _tell)]
    if not state.get('listed'):
        parts.append(('list', _list))
    if not state.get('next') or ownership.when(state['next']) <= ownership.now():
        parts.append(('daily', _daily))
    held = [_part(state, name, part) for name, part in parts]
    late = [since for since in (state.get('failing') or {}).values() if ownership.now() - ownership.when(since) >= SILENT]
    if late or not state.get('failing'):
        _alert('app-passwords-silent', 'silent', resolved=not late)
    _keep(state)
    return {'code': 'done' if all(held) else 'not_read'}


def _part(state, name, part):
    """One part and what it raised, stored together; or nothing of it, and since when it fails."""
    failing = state.setdefault('failing', {})
    before = json.dumps(state)
    try:
        part(state)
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
