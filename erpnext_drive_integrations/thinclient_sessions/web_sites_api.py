"""The thin clients' web sites list in the admin panel, the server's calls (P374; the rules are in web_sites.py).

- `get` (System Manager): the page's list: each site with its tick, its other addresses and the blocked addresses
  waiting for a decision. Before the first save, the list in force is read once from the settings publisher.
- `save` (System Manager): the whole list, checked, stored and sent to the settings publisher, which signs it and tells
  the thin clients at once. If the publisher does not take it, nothing is stored ("Not saved. Nothing was changed.").
- `ignore` (System Manager): a blocked address is not shown again (it stays counted).
- `blocked` (guest; the Work session's ticket is the proof, as for the session's events and LocalSend's reports): a
  thin client's counts of addresses a listed site's own page asked for and its policy refused. Stored without the
  person: the address, the site, how many times, when. Each new one gives one line in the alert inbox.

Site config `cloud_thinclient_settings_publisher` (written by the deployment profile, never in Git):
  {"url": "http://<the settings server's private address>:8088", "token": "<the publisher's token>"}
Written with AI assistance (Claude).
"""
import json
import urllib.error
import urllib.parse
import urllib.request

import frappe

from erpnext_drive_integrations.thinclient_sessions import api as sessions
from erpnext_drive_integrations.thinclient_sessions import rules, web_sites

DOCTYPE = 'Thin Client Web Sites'
ADMIN_ROLE = 'System Manager'
TIMEOUT = 30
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


def may_manage(user=None):
    user = user or frappe.session.user
    return bool(user) and user != 'Guest' and ADMIN_ROLE in frappe.get_roles(user)


def _admin():
    if not may_manage():
        frappe.throw('Not permitted', frappe.PermissionError)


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
            return answer.status, json.loads(answer.read(256 * 1024).decode() or '{}')
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read(65536).decode() or '{}')
        except ValueError:
            return exc.code, {}
    except (OSError, ValueError):
        return 0, {}


# ---------- stored rows <-> the page ----------

def _rows(doc):
    """(sites, blocked) from the stored document: sites as web_sites.clean gives them, blocked as merge_blocked keeps
    them."""
    addresses = list(doc.get('addresses') or [])
    sites = []
    for r in doc.get('sites') or []:
        host = (urllib.parse.urlsplit(r.url or '').hostname or '').lower()
        sites.append({'id': r.site_id, 'name': r.site_name, 'url': r.url, 'host': host, 'media': bool(r.media),
                      'addresses': [a.host for a in addresses if a.site_id == r.site_id and a.state == 'Address']})
    blocked = {(a.site_id, a.host): {'state': a.state, 'times': int(a.times or 0),
                                     'last_seen': sessions._unix(a.last_seen) or 0}
               for a in addresses if a.state in ('Blocked', 'Ignored')}
    return sites, blocked


def _store(doc, sites, blocked):
    doc.set('sites', [])
    doc.set('addresses', [])
    for r in sites:
        doc.append('sites', {'site_id': r['id'], 'site_name': r['name'], 'url': r['url'], 'media': 1 if r['media'] else 0})
        for host in r['addresses']:
            doc.append('addresses', {'site_id': r['id'], 'host': host, 'state': 'Address'})
    for (sid, host), b in sorted(blocked.items()):
        if any(r['id'] == sid for r in sites) and not web_sites.covered(host, sites, sid):
            doc.append('addresses', {'site_id': sid, 'host': host, 'state': b['state'], 'times': b['times'],
                                     'last_seen': sessions._dt(b['last_seen'])})
    doc.flags.ignore_permissions = True
    doc.save()


def _page(sites, blocked):
    return {'title': web_sites.TEXT_TITLE, 'can_save': bool(_config()), 'sites': [
        {'id': r['id'], 'name': r['name'], 'address': r['url'], 'host': r['host'], 'media': r['media'],
         'addresses': list(r['addresses']),
         'blocked': [{'host': h, 'times': b['times'], 'last': b['last_seen']}
                     for (sid, h), b in sorted(blocked.items(), key=lambda kv: -kv[1]['last_seen'])
                     if sid == r['id'] and b['state'] == 'Blocked']}
        for r in sites]}


@frappe.whitelist(methods=['GET'])
def get():
    _admin()
    doc = frappe.get_single(DOCTYPE)
    sites, blocked = _rows(doc)
    if not doc.get('seeded') and not sites:
        status, answer = _call('GET', '/sites')
        if status == 200 and answer.get('ok'):
            try:
                sites = web_sites.from_signed(answer)
            except web_sites.Invalid:
                sites = []
            doc.seeded = 1
            _store(doc, sites, blocked)
    return _page(sites, blocked)


@frappe.whitelist(methods=['POST'])
def save(sites=None):
    """The whole list from the page. Answers {ok, message, sites...} or {ok: false, error, message}."""
    _admin()
    if isinstance(sites, str):
        try:
            sites = json.loads(sites)
        except ValueError:
            sites = None
    try:
        rows, signed = web_sites.clean(sites)
    except web_sites.Invalid as exc:
        return {'ok': False, 'error': exc.code, 'message': str(exc)}
    doc = frappe.get_single(DOCTYPE)
    _old, blocked = _rows(doc)
    doc.seeded = 1
    _store(doc, rows, blocked)
    status, answer = _call('POST', '/publish', signed)
    if status != 200 or not answer.get('ok'):
        frappe.db.rollback()           # nothing stored: the thin clients keep what they have
        frappe.log_error(f"publisher answered {status} {answer.get('code', '')}", 'Thin client web sites not saved')
        return {'ok': False, 'error': 'not_saved', 'message': web_sites.TEXT_NOT_SAVED}
    return dict(_page(rows, blocked), ok=True, message=web_sites.TEXT_SAVED)


@frappe.whitelist(methods=['POST'])
def ignore(site=None, host=None):
    """A blocked address beneath a site is not shown again (Ignore)."""
    _admin()
    doc = frappe.get_single(DOCTYPE)
    sites, blocked = _rows(doc)
    got = blocked.get((site, host))
    if got:
        got['state'] = 'Ignored'
        _store(doc, sites, blocked)
    return _page(sites, blocked)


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
    sites, kept = _rows(doc)
    new = web_sites.merge_blocked(kept, data.get('items'), sites, now)
    _store(doc, sites, kept)
    names = {r['id']: r['name'] for r in sites}
    for sid, host in new:
        try:
            from erpnext_drive_integrations.admin_alerts import api as alerts
            alerts.upsert(web_sites.ALERT_SOURCE, web_sites.alert(names.get(sid, sid), host))
        except Exception:  # noqa: BLE001 - the alert inbox is switched off here: the page still shows it
            frappe.log_error('the alert inbox did not take a blocked address', 'Thin client web sites')
    return {'ok': True, 'new': len(new)}
