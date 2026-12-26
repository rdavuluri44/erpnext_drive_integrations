"""The list of outside websites, the server's calls (P374, P397; the rules are in web_sites.py; the interface is
integrations/desktop-client/CONTRACT.md, section 16).

For the administrators' page "Websites" (System Manager):
- `get`: the page's list: each site with its ticks, its other addresses and the blocked addresses waiting for a
  decision. Before the first save, the list in force is read once from the settings publisher.
- `save`: the whole list, checked, stored and sent to the settings publisher, which signs it and tells the thin clients
  at once. If the publisher does not take it, nothing is stored ("Not saved. Nothing was changed."). A new site, and one
  that gets the tick "Upload files", needs the three answers, and a written reason when it breaks a guideline.
- `ignore`: a blocked address is not shown again (it stays counted).
- `requests`, `decide`: what people asked for, and the decision.

For the person at the Desk (signed in; the outside window never calls the ERP):
- `sites`: the sites they may open. `ask`: a site that is not on the list. `answers`, `seen`: the decisions they have not
  seen. `record`: a file that went up to a site or came down from it.

For a thin client:
- `blocked` (guest; the Work session's ticket is the proof, as for the session's events and LocalSend's reports):
  counts of addresses a listed site's own page asked for and its policy refused. Stored without the person: the address,
  the site, how many times, when. Each new one gives one line in the alert inbox.

Every request, answer, tick, decision and file is a line in "Thin Client Web Log", which nobody can change; what a
person only tried to open is not kept. Site config `cloud_thinclient_settings_publisher` (written by the deployment
profile, never in Git):
  {"url": "http://<the settings server's private address>:8088", "token": "<the publisher's token>"}
Written with AI assistance (Claude).
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

import frappe

from erpnext_drive_integrations.thinclient_sessions import api as sessions
from erpnext_drive_integrations.thinclient_sessions import rules, web_sites

DOCTYPE = 'Thin Client Web Sites'
REQUEST = 'Thin Client Web Request'
LOG = 'Thin Client Web Log'
ADMIN_ROLE = 'System Manager'
TIMEOUT = 30
READ_MAX = 512 * 1024            # the publisher's answer: as much as it takes itself (settings_publisher.BODY_MAX)
DAY = 86400
SHA256 = re.compile(r'[0-9a-f]{64}')
RECORDS_PER_HOUR = 600           # files per person: far above any day's work, a floor against filling the log
BLOCKED_CALLS_PER_MINUTE = 600   # per address: a few hundred thin clients behind one office address, each once a minute


def _limited(fn):
    """Frappe's rate limit per address. Without the rate limiter (an older Frappe) the call is refused and the reason
    logged: it is open to guests, so it is never served unlimited."""
    import functools
    try:
        from frappe.rate_limiter import rate_limit
    except ImportError:
        @functools.wraps(fn)
        def refused(*args, **kwargs):
            frappe.log_error(title='Thin client blocked addresses refused: Frappe\'s rate limiter is missing')
            frappe.local.response['http_status_code'] = 503
            return {'ok': False, 'error': 'ws_unavailable', 'message': 'not available'}
        return refused
    return rate_limit(limit=BLOCKED_CALLS_PER_MINUTE, seconds=60, methods=['POST'], ip_based=True, user_based=False)(fn)


def _per_person(limit):
    """Frappe's rate limit per person and hour, as on the computer's changes (custom_hr/computer_changes.py)."""
    import functools

    def decorate(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            from frappe.rate_limiter import rate_limit
            return rate_limit(limit=limit, seconds=3600, methods=['POST'], ip_based=False, user_based=True)(fn)(*args, **kwargs)
        return wrapper
    return decorate


def may_manage(user=None):
    user = user or frappe.session.user
    return bool(user) and user != 'Guest' and ADMIN_ROLE in frappe.get_roles(user)


def _admin():
    if not may_manage():
        frappe.throw('Not permitted', frappe.PermissionError)


def _person():
    if not frappe.session.user or frappe.session.user == 'Guest':
        frappe.throw('Not permitted', frappe.PermissionError)
    return frappe.session.user


def _config():
    return web_sites.publisher_config(frappe.conf.get('cloud_thinclient_settings_publisher'))


def _call(method, path, body=None, opener=None):
    """One call to the settings publisher: (status, answer) or (0, {}) when it does not answer."""
    config = _config()
    if not config:
        return 0, {}
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(config['url'] + path, data=data, method=method, headers={
        'Authorization': 'Bearer ' + config['token'], 'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=TIMEOUT) as answer:
            return answer.status, json.loads(answer.read(READ_MAX).decode() or '{}')
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read(65536).decode() or '{}')
        except ValueError:
            return exc.code, {}
    except (OSError, ValueError):
        return 0, {}


def _publish(rows):
    """The list to the settings publisher: (taken, refused). taken: True, False when it refused the list, None when that is
    not known (no answer, or an error on its side: it may have signed the list all the same). refused: its words when a
    rule of the thin client refuses a site, else None. A publisher from before the two file ticks refuses it,
    and it is never sent without them: a thin client would then let every site upload and download."""
    body = web_sites.signed(rows)
    status, answer = _call('POST', '/publish', body)
    if status == 200 and answer.get('ok'):
        frappe.db.set_single_value(DOCTYPE, 'published', web_sites.digest(body), update_modified=False)
        return True, None
    return (False if 400 <= status < 500 else None), (
        str(answer.get('message') or '') if status == 400 and answer.get('code') == 'refused' else None)


def publish_if_behind():
    """Hourly: the thin clients get the list as it stands here when the publisher does not have it yet: after the update
    that brought the ticks, after the publisher's own update, and after a save whose end is not known."""
    if not _config():
        return
    doc, sites_, _blocked = _load()
    if (_seeded(doc) or sites_) and doc.get('published') != web_sites.digest(web_sites.signed(sites_)):
        taken, refused = _publish(sites_)
        if taken:
            _try_alert(web_sites.code_alert('list_refused', state='resolved'))
        elif refused is not None:         # its rules changed since: the administrators must learn which site it is
            _try_alert(web_sites.code_alert('list_refused', detail=', '.join(
                web_sites.refused_hosts(refused, _hosts(sites_), _own_host()))))


# ---------- stored rows <-> the page ----------

def _rows(doc):
    """(sites, blocked) from the stored document: sites as web_sites.clean and review give them, blocked as merge_blocked
    keeps them."""
    addresses = list(doc.get('addresses') or [])
    out = []
    for r in doc.get('sites') or []:
        host = (urllib.parse.urlsplit(r.url or '').hostname or '').lower()
        out.append({'id': r.site_id, 'name': r.site_name, 'url': r.url, 'host': host,
                    **{t: bool(r.get(t)) for t in web_sites.TICKS},
                    'answers': {k: bool(r.get(k)) for k in web_sites.ANSWERS} if r.get('answered') else None,
                    'broken': (r.get('broken') or '').split(), 'why': r.get('why') or '',
                    'addresses': [a.host for a in addresses if a.site_id == r.site_id and a.state == 'Address']})
    blocked_ = {(a.site_id, a.host): {'state': a.state, 'times': int(a.times or 0),
                                      'last_seen': sessions._unix(a.last_seen) or 0}
                for a in addresses if a.state in ('Blocked', 'Ignored')}
    return out, blocked_


def _store(doc, rows, blocked_):
    doc.set('sites', [])
    doc.set('addresses', [])
    for r in rows:
        said = r.get('answers')
        doc.append('sites', {'site_id': r['id'], 'site_name': r['name'], 'url': r['url'],
                             **{t: 1 if r[t] else 0 for t in web_sites.TICKS}, 'answered': 1 if said else 0,
                             **{k: 1 if said and said[k] else 0 for k in web_sites.ANSWERS},
                             'broken': ' '.join(r.get('broken') or []), 'why': r.get('why') or ''})
        for host in r['addresses']:
            doc.append('addresses', {'site_id': r['id'], 'host': host, 'state': 'Address'})
    for (sid, host), b in sorted(blocked_.items()):
        if any(r['id'] == sid for r in rows) and not web_sites.covered(host, rows, sid):
            doc.append('addresses', {'site_id': sid, 'host': host, 'state': b['state'], 'times': b['times'],
                                     'last_seen': sessions._dt(b['last_seen'])})
    _write(doc)


def _write(doc, new=False):
    """The only way a record of this list is written: its record type refuses every save without this mark."""
    doc.flags.web_checked = web_sites.CHECKED
    doc.flags.ignore_permissions = True
    return doc.insert() if new else doc.save()


def _seeded(doc):
    """Kept as text; a site that had it as a tick box holds '0' or '1'."""
    return str(doc.get('seeded') or '0') == '1'


def _load():
    """(document, sites, blocked), for an administrator's call or a job: the list in force is read once from the
    publisher when nothing is stored yet, and kept at once (a GET would drop it). A list in force that our rules refuse is
    not taken over, not in part either: nothing is stored or sent, and the administrators are told."""
    doc = frappe.get_single(DOCTYPE)
    rows, blocked_ = _rows(doc)
    if not _seeded(doc) and not rows:
        status, answer = _call('GET', '/sites')
        if status == 200 and answer.get('ok'):
            try:
                rows = web_sites.from_signed(answer)
            except web_sites.Invalid as exc:
                frappe.log_error(f'the list in force is not taken over: {exc.code} {exc.text}', 'Websites')
                _try_alert(web_sites.code_alert('list_in_force_refused', detail=f'{exc.code} {exc.text}'.strip()))
                frappe.db.commit()
                doc.flags.web_refused = str(exc) if exc.text else ''      # for the page: which one it is
                return doc, [], blocked_
            doc.seeded, doc.ticks = '1', 'set'        # from_signed has read the ticks: the patch has nothing to do
            _store(doc, rows, blocked_)
            _try_alert(web_sites.code_alert('list_in_force_refused', state='resolved'))
            _tell_suffixes(rows)
            frappe.db.commit()
            doc = frappe.get_single(DOCTYPE)
            rows, blocked_ = _rows(doc)
    return doc, rows, blocked_


def _hosts(rows):
    return [h for r in rows for h in [r['host'], *r['addresses']]]


def _page(rows, blocked_):
    return {'title': web_sites.TEXT_TITLE, 'can_save': bool(_config()), 'version': web_sites.version(rows), 'sites': [
        {**web_sites.as_page(r), 'host': r['host'],
         'blocked': [{'host': h, 'times': b['times'], 'last': b['last_seen']}
                     for (sid, h), b in sorted(blocked_.items(), key=lambda kv: -kv[1]['last_seen'])
                     if sid == r['id'] and b['state'] == 'Blocked']}
        for r in rows]}


# ---------- the log and the alert inbox ----------

def _log(action, host='', site='', detail='', **more):
    _write(frappe.get_doc({'doctype': LOG, 'at': sessions._dt(sessions.clock()), 'user': frappe.session.user,
                           'action': action, 'host': host, 'site_id': site, 'detail': detail, **more}), new=True)


def _alert(line, read=False):
    """One line in the alert inbox. read: the person doing this knows it already, so it is unread for the others only."""
    from erpnext_drive_integrations.admin_alerts import api as alerts
    got = alerts.upsert(web_sites.ALERT_SOURCE, line)
    if read and got.get('name'):
        alerts.mark_seen([got['name']], frappe.session.user)


def _try_alert(line):
    """An alert that must not stop the call: the page shows the same."""
    frappe.db.savepoint('web_alert')
    try:
        _alert(line)
    except Exception:  # noqa: BLE001 - the alert inbox is switched off here
        frappe.db.rollback(save_point='web_alert')
        frappe.log_error('the alert inbox did not take a line', 'Websites')


def _suffixes(rows):
    return {h: r['name'] for r in rows for h in [r['host'], *r['addresses']] if web_sites.public_suffix(h)}


def _tell_suffixes(rows, old=()):
    """A public suffix listed from before stays, so that nobody's work stops; the administrators are told, until it is gone."""
    now = _suffixes(rows)
    for host, name in now.items():
        _try_alert(web_sites.code_alert('public_suffix', host, name))
    for host in _suffixes(old).keys() - now.keys():
        _try_alert(web_sites.code_alert('public_suffix', host, state='resolved'))


def _alerts_on():
    return (frappe.conf.get('cloud_features') or {}).get('admin_alerts', True) is not False


# ---------- changing the list ----------

def _own_host():
    return (urllib.parse.urlsplit(frappe.utils.get_url()).hostname or '').lower()


def _change(doc, old, blocked_, new, given):
    """The one way the list changes: checked, judged by the guidelines, stored, logged, told to the other administrators
    and published. (rows, None), or (None, the refusal) with nothing changed."""
    not_saved = {'ok': False, 'error': 'not_saved', 'message': web_sites.TEXT_NOT_SAVED}
    if not _seeded(doc) and not old:       # the list in force is not known here: a save would wipe it
        return None, dict(not_saved, message=doc.flags.get('web_refused') or web_sites.TEXT_NOT_SAVED)
    try:
        rows = web_sites.clean(new, web_sites.limits(doc.get('all_thin_clients_new')),
                               had=set(_hosts(old)), own=_own_host(),
                               had_own=[r['host'] for r in old])
        earlier = frappe.get_all(LOG, filters={'action': 'answers', 'host': ['in', [r['host'] for r in rows]]},
                                 fields=['host', 'detail'], limit=0) if rows else []
        against = web_sites.review(rows, old, given, [(e['host'], web_sites.said(e['detail'])) for e in earlier])
    except web_sites.Invalid as exc:
        return None, {'ok': False, 'error': exc.code, 'message': str(exc)}
    except web_sites.Asks as exc:
        return None, {'ok': False, 'error': exc.code, 'index': exc.index, 'broken': exc.broken}
    now = int(sessions.clock())
    doc.seeded = '1'
    _store(doc, rows, blocked_)
    for action, site, host, detail in web_sites.changes(old, rows):
        _log(action, host, site, detail)
    for row in against:
        _log('against_guideline', row['host'], row['id'], f"{' '.join(row['broken'])}: {row['why']}")
        if _alerts_on():          # an inbox that is on and fails stops the approval: the others must see it
            _alert(web_sites.guideline_alert(row, sessions._full_name(frappe.session.user), now), read=True)
    _answer_listed(rows)
    _tell_suffixes(rows, old)
    taken, refused = _publish(rows)
    if not taken:
        frappe.db.rollback()           # nothing stored: the clients keep what they have
        frappe.log_error('the settings publisher did not take the list', 'Websites not saved')
        if taken is None:              # it may have taken it: the hourly job sends the stored list again
            frappe.db.set_single_value(DOCTYPE, 'published', '', update_modified=False)
            frappe.db.commit()
        # The publisher took the old list, so it refuses something new: say which address, when that is known.
        hosts = [h for h in _hosts(rows) if h not in _hosts(old)]
        hosts = web_sites.refused_hosts(refused, hosts, _own_host()) if refused is not None else []
        if hosts:
            return None, {'ok': False, 'error': 'not_address',
                          'message': web_sites.TEXT_NOT_ADDRESS.format(text=', '.join(hosts)[:500])}
        return None, not_saved
    return rows, None


def _waiting(host=None):
    return frappe.get_all(REQUEST, filters={'state': 'Waiting', **({'host': host} if host else {})},
                          fields=['name', 'user', 'host', 'reason', 'asked_at'], order_by='asked_at asc', limit=0)


def _close(waiting, state, answer=''):
    """The decision into every waiting request given, and its line in the log and the inbox."""
    for found in waiting:
        doc = frappe.get_doc(REQUEST, found['name'])
        doc.update({'state': state, 'answer': answer, 'decided_by': frappe.session.user,
                    'decided_at': sessions._dt(sessions.clock())})
        _write(doc)
        own = ' (their own request)' if found['user'] == frappe.session.user else ''
        _log(state.lower(), found['host'], detail=f"asked by {found['user']}{own}" + (f': {answer}' if answer else ''),
             request=found['name'])
    for host in sorted({found['host'] for found in waiting}):
        _try_alert(web_sites.request_alert('', host, '', 'resolved'))


def _answer_listed(rows):
    """Whoever waits for a site that is on the list now has their answer."""
    _close([w for w in _waiting() if web_sites.allowed(w['host'], rows)], 'Approved')


@frappe.whitelist(methods=['GET'])
def get():
    _admin()
    doc, rows, blocked_ = _load()
    return {**_page(rows, blocked_), 'message': doc.flags.get('web_refused') or ''}


@frappe.whitelist(methods=['POST'])
def save(sites=None, version=None):
    """The whole list from the page, and the `version` it was made from. Answers {ok, message, version, sites...} or
    {ok: false, error, message}; `needs_answers` and `needs_why` (with `broken`) name the site by its `index`."""
    _admin()
    if isinstance(sites, str):
        try:
            sites = json.loads(sites)
        except ValueError:
            sites = None
    doc, old, blocked_ = _load()
    if version != web_sites.version(old):   # somebody decided or saved meanwhile
        return {'ok': False, 'error': 'changed', 'message': web_sites.TEXT_NOT_SAVED}
    given = [s if isinstance(s, dict) else {} for s in sites] if isinstance(sites, list) else []
    rows, refusal = _change(doc, old, blocked_, sites, given)
    return refusal or dict(_page(rows, blocked_), ok=True, message=web_sites.TEXT_SAVED)


@frappe.whitelist(methods=['POST'])
def ignore(site=None, host=None):
    """A blocked address beneath a site is not shown again (Ignore)."""
    _admin()
    doc, rows, blocked_ = _load()
    got = blocked_.get((site, host))
    if got:
        got['state'] = 'Ignored'
        _store(doc, rows, blocked_)
        _log('ignored', host, site)
    return _page(rows, blocked_)


@frappe.whitelist(methods=['GET'])
def requests():
    """What people asked for and nobody decided yet, the oldest first."""
    _admin()
    return {'requests': [{'id': w['name'], 'host': w['host'], 'reason': w['reason'],
                          'person': sessions._full_name(w['user']), 'asked': sessions._unix(w['asked_at'])}
                         for w in _waiting()]}


@frappe.whitelist(methods=['POST'])
def decide(id=None, approve=None, name=None, work=None, personal=None, send_out=None, upload=None, download=None,
           media=None, why=None):
    """One request, and every other one for the same address. Approving puts the site on the list. `why`: the reason of a
    refusal (the person sees it), or of an approval against a guideline (the other administrators see it)."""
    _admin()
    found = frappe.get_all(REQUEST, filters={'name': str(id or '')}, fields=['name', 'host', 'state'], limit=1)
    if not found:
        return {'ok': False, 'error': 'not_found'}
    if found[0]['state'] != 'Waiting':
        return {'ok': False, 'error': 'decided'}
    host, approve = found[0]['host'], web_sites.yes(approve)
    if approve is None:
        return {'ok': False, 'error': 'bad_request'}
    if not approve:
        answer = web_sites.reason(why)
        if not answer:
            return {'ok': False, 'error': 'no_reason'}
        _close(_waiting(host), 'Refused', answer)
        return {'ok': True}
    doc, old, blocked_ = _load()
    if web_sites.allowed(host, old):
        _answer_listed(old)
        return {'ok': True}
    given = {'work': work, 'personal': personal, 'send_out': send_out, 'why': why}
    site = {'name': name.strip() if isinstance(name, str) and name.strip() else host[:40], 'address': host,
            **{t: web_sites.yes(v) is True for t, v in (('upload', upload), ('download', download), ('media', media))}}
    _new, refusal = _change(doc, old, blocked_, [*map(web_sites.as_page, old), site], [{} for _ in old] + [given])
    return refusal or {'ok': True}


# ---------- the person at the Desk ----------

@frappe.whitelist(methods=['GET'])
def sites():
    _person()
    return {'sites': web_sites.listing(_rows(frappe.get_single(DOCTYPE))[0])}


@frappe.whitelist(methods=['POST'])
def ask(host=None, reason=None):
    """A site that is not on the list. The state comes before the reason is looked at, so the Desk learns by a call
    without one whether the person may ask (`no_reason`) or not (`never`). Only a request is kept, never what was only
    tried."""
    user = _person()
    try:
        host = web_sites.parse_host(host)
    except web_sites.Invalid:
        return {'ok': False, 'error': 'not_address'}
    if web_sites.never(host):
        return {'ok': True, 'state': 'never'}
    doc = frappe.get_single(DOCTYPE)
    if web_sites.allowed(host, _rows(doc)[0]):
        return {'ok': True, 'state': 'allowed'}
    if web_sites.public_suffix(host):
        return {'ok': False, 'error': 'not_address'}
    if frappe.db.exists(REQUEST, {'user': user, 'host': host, 'state': 'Waiting'}):
        return {'ok': True, 'state': 'waiting'}
    why = web_sites.reason(reason)
    if not why:
        return {'ok': False, 'error': 'no_reason'}
    now = sessions.clock()
    if frappe.db.count(REQUEST, {'user': user, 'asked_at': ['>', sessions._dt(now - DAY)]}) >= \
            web_sites.settings(doc)['asks_per_day']:
        return {'ok': False, 'error': 'too_many'}
    request = _write(frappe.get_doc({'doctype': REQUEST, 'user': user, 'host': host, 'reason': why, 'state': 'Waiting',
                                     'asked_at': sessions._dt(now), 'seen': 0}), new=True)
    _log('asked', host, detail=why, request=request.name)
    _try_alert(web_sites.request_alert(sessions._full_name(user), host, why))
    return {'ok': True, 'state': 'sent'}


@frappe.whitelist(methods=['GET'])
def answers():
    rows = frappe.get_all(REQUEST, filters={'user': _person(), 'state': ['in', ['Approved', 'Refused']], 'seen': 0},
                          fields=['name', 'host', 'state', 'answer'], order_by='decided_at asc', limit=50)
    return {'answers': [{'id': r['name'], 'host': r['host'], 'state': r['state'].lower(), 'reason': r['answer'] or ''}
                        for r in rows]}


@frappe.whitelist(methods=['POST'])
def seen(id=None):
    found = frappe.get_all(REQUEST, filters={'name': str(id or ''), 'user': _person(),
                                             'state': ['in', ['Approved', 'Refused']]},
                           fields=['name', 'host', 'seen'], limit=1)
    if not found:
        return {'ok': False, 'error': 'not_found'}
    if not found[0]['seen']:
        doc = frappe.get_doc(REQUEST, found[0]['name'])
        doc.update({'seen': 1})
        _write(doc)
        _log('seen', found[0]['host'], request=found[0]['name'])
    return {'ok': True}


@frappe.whitelist(methods=['POST'])
@_per_person(RECORDS_PER_HOUR)
def record(site=None, direction=None, name=None, size=None, sha256=None):
    """A file that went up to a site or came down from it. One against the tick is written down too, and answered
    `not_allowed`; for a site that does not exist nothing is written (`not_found`)."""
    _person()
    tick = {'up': 'upload', 'down': 'download'}.get(direction) if isinstance(direction, str) else None
    try:
        size = int(size)
    except (TypeError, ValueError):
        size = -1
    name = ''.join(c for c in str(name or '') if c.isprintable()).replace('\\', '/').rsplit('/', 1)[-1].strip()[:140]
    sha256 = str(sha256 or '').lower()
    if not tick or not name or not 0 <= size < 2 ** 53 or (sha256 and not SHA256.fullmatch(sha256)):
        return {'ok': False, 'error': 'bad_request'}
    found = next((s for s in web_sites.listing(_rows(frappe.get_single(DOCTYPE))[0]) if s['id'] == site), None)
    if not found:
        return {'ok': False, 'error': 'not_found'}
    fine = found[tick]
    _log(direction if fine else f'{direction}_not_allowed', found['hosts'][0], found['id'], file_name=name, size=str(size),
         sha256=sha256)
    return {'ok': True} if fine else {'ok': False, 'error': 'not_allowed'}


def purge():
    """Daily: log lines, and decided requests, older than `log_days`; and a public suffix still listed is told again."""
    doc = frappe.get_single(DOCTYPE)
    _tell_suffixes(_rows(doc)[0])
    days = web_sites.settings(doc)['log_days']
    before = sessions._dt(sessions.clock() - days * DAY)
    frappe.db.delete(LOG, {'at': ['<', before]})
    frappe.db.delete(REQUEST, {'state': ['in', ['Approved', 'Refused']], 'decided_at': ['<', before]})


# ---------- the thin client's report ----------

def _body():
    data = dict(frappe.form_dict or {})
    raw = getattr(getattr(frappe, 'request', None), 'data', None)
    if raw and not data.get('ticket'):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                data.update(parsed)
        except (ValueError, TypeError):
            pass
    return data


@frappe.whitelist(allow_guest=True, methods=['POST'])
@_limited
def blocked(**_ignored):
    """A thin client's counts: {ticket, items: [{site, host, count, last}]}. Answers {ok, new}. The ticket proves a
    Work session on one of our thin clients; who it was is not kept."""
    data = _body()
    try:
        now = int(sessions.clock())
        claim = rules.read_ticket(sessions._key(), data.get('ticket'), now, sessions.settings()['ticket_max_hours'])
    except rules.Refused as exc:
        frappe.local.response['http_status_code'] = 403
        return {'ok': False, 'error': exc.code, 'message': exc.message}
    if claim.get('p') != 'work':      # the Web window runs only in a Work session
        frappe.local.response['http_status_code'] = 403
        return {'ok': False, 'error': 'ws_not_work', 'message': 'the Web window runs only in a Work session'}
    doc = frappe.get_single(DOCTYPE)
    rows, kept = _rows(doc)
    if not rows:                      # nothing is listed here yet, so nothing can be blocked beneath it
        return {'ok': True, 'new': 0}
    new = web_sites.merge_blocked(kept, data.get('items'), rows, now)
    _store(doc, rows, kept)
    names = {r['id']: r['name'] for r in rows}
    for sid, host in new:
        _try_alert(web_sites.alert(names.get(sid, sid), host))
    return {'ok': True, 'new': len(new)}
