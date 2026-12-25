"""Thin clients waiting for an approval (P234; owner, 13 December 2026: "lets just keep this to admin only. is sending
code necessary? can the admin see code on his panel? user spells out over phone to confirm").

- `announce` (guest, POST): a waiting thin client says so once a minute (code, node name, machine key's public half).
  Anyone can call it, so it only keeps an entry for the admin's page; it approves nothing. Limited per address and to
  `rules.MAX_WAITING` entries at once. Kept in the cache, not the database: an entry lives minutes.
- `waiting_list` (GET, the admin): the entries still waiting, with their code, name, when they asked and the address
  they asked from.
- `approve` (POST, the admin): only after the admin typed the code's last six characters as the person at the PC
  spells them out over the phone; then the approval service next to the control server approves it with
  `tag:thinclient`. The ERP never holds the control server's API key.
- `refuse` (POST, the admin): the entry is dropped and the control server turns the waiting request down.

P198: a waiting Windows client (a node named `wc-<8 hex>`) is in the same list, with its kind and the PC's own name, and
Approve sends it to the service's `/approve-desktopclient`, which gives it `tag:desktopclient` and nothing else.

Approve and refuse are held to the presence rule of every private-network change (P196; owner, 7 December 2026): the
built-in Administrator is refused, then `presence.guard('approve')`. Every approval, refusal and refused attempt is
an Activity Log row (who, when, the thin client, the result).
"""
import datetime
import json
import time

import frappe

from erpnext_drive_integrations.private_network import thinclient_approval as rules

CACHE = 'p234:thinclients-waiting'
LOCK = 'p234-thinclient-approval'
LOCK_SECONDS = 30
SOURCE = 'private-network'
PAGE = '/thinclient-approvals'


def _whitelist(**kwargs):
    return frappe.whitelist(**kwargs)


def _limited(fn):
    """Per address and hour (a waiting thin client sends one message a minute). Without Frappe's rate limiter every
    message is refused and the reason logged: the call is open to anyone, so it is never served unlimited."""
    import functools
    try:
        from frappe.rate_limiter import rate_limit
    except ImportError:
        @functools.wraps(fn)
        def refused(*args, **kwargs):
            frappe.log_error(title='Thin clients waiting: Frappe\'s rate limiter is missing')
            frappe.throw('Not available.', frappe.PermissionError)
        return refused
    return rate_limit(limit=300, seconds=3600, methods=['POST'], ip_based=True, user_based=False)(fn)


def _refuse(message, code, exc=None):
    from erpnext_drive_integrations.custom_hr import request_log
    request_log.refuse(message, code, exc or frappe.ValidationError)


def _minutes():
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value('thinclient_waiting_minutes')


def _config():
    """The approval service's address and secret, or refused `not_available`."""
    try:
        config = rules.service_config(frappe.conf.get('cloud_thinclient_approval'))
    except rules.RuleError as error:
        frappe.log_error(title='Thin clients waiting: the site config is wrong', message=str(error))
        config = None
    if not config:
        _refuse('Approving thin clients here is not set up. Use the typed-code command on the control server.',
                'not_available')
    return config


def _service(config):
    return rules.Service(config)


def is_admin():
    return frappe.session.user not in (None, 'Guest') and rules.ADMIN_ROLE in frappe.get_roles()


def _require_admin():
    if not is_admin():
        _refuse('Only the admin approves thin clients.', 'not_allowed', frappe.PermissionError)


def _require_admin_for_a_change():
    """The admin, and not the built-in Administrator in a web request (as the Devices page, P196): the presence rule
    treats that account as the system's own work and would skip it."""
    _require_admin()
    from erpnext_drive_integrations.custom_hr import presence
    if presence.in_request() and frappe.session.user == 'Administrator':
        _refuse('Sign in with your own admin account to approve thin clients.', 'not_allowed', frappe.PermissionError)
    return _config()


def _entries():
    raw = frappe.cache.hgetall(CACHE) or {}
    return {k.decode() if isinstance(k, bytes) else k: v for k, v in raw.items() if isinstance(v, dict)}


def _drop(entry_id):
    frappe.cache.hdel(CACHE, entry_id)


def _log(result, name, ok, detail=None):
    frappe.get_doc({'doctype': 'Activity Log', 'subject': rules.log_subject(result, name),
                    'status': 'Success' if ok else 'Failed', 'user': frappe.session.user,
                    'operation': '', 'content': json.dumps(detail or {}, sort_keys=True)[:2000]}
                   ).insert(ignore_permissions=True)


def _record(action, name, detail):
    """The admin inbox entry for an approval or refusal (as the Devices page's actions); the log row is the record."""
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d%H%M%S')
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert(SOURCE, alerts.validate({
                'key': f'thinclient-{action}-{stamp}'[:80].lower(), 'severity': 'info',
                'title': rules.worded(f'Private network: thin client {action} ({name})', name)[:140],
                'detail': f'{detail}\nBy: {frappe.session.user}'[:2000], 'link': PAGE}))
    except Exception:  # noqa: BLE001 - the action is done and logged; the inbox entry must not undo it
        pass


def _logged(action, entry_id, fn):
    """Carry out the admin's action; a refused one is logged too, after the request's own work is rolled back."""
    frappe.local.p234_name = None
    try:
        return fn()
    except Exception:
        code = (getattr(frappe.local, 'response', None) or {}).get('code') or 'error'
        name = getattr(frappe.local, 'p234_name', None) or (
            (_entries().get(entry_id) or {}).get('name') if isinstance(entry_id, str) else None)
        frappe.db.rollback()
        _log(code, name, False, {'action': action, 'entry': str(entry_id or '')[:16]})
        frappe.db.commit()
        raise


@_whitelist(allow_guest=True, methods=['POST'])
@_limited
def announce(code=None, machine_key=None, name=None, tpm=None, device=None, renew_key=None):
    """A waiting thin client's message. Answers {"ok": true}; it never says whether an entry is new. tpm (P366): the
    six characters a PC with a TPM 2.0 adds to its code; the admin then types those. device (P198): a Windows client's PC name, a hint for the list;
    renew_key (P198): the public half of its signing key, kept for its renewal once an admin approved it."""
    if not frappe.conf.get('cloud_thinclient_approval'):
        _refuse('Not available.', 'not_available')
    try:
        fields = rules.announced(code, machine_key, name, tpm, device, renew_key)
    except rules.RuleError as error:
        _refuse(str(error), error.code)
    now = time.time()
    minutes = _minutes()
    entries = _entries()
    for key, entry in entries.items():
        if rules.state(entry, now, minutes) == 'gone':
            _drop(key)
    entries = {k: e for k, e in entries.items() if rules.state(e, now, minutes) != 'gone'}
    key = rules.entry_id(fields)
    entry = entries.get(key)
    if entry is None:
        if len(entries) >= rules.MAX_WAITING:
            _refuse('Too many thin clients are waiting. Ask the admin to use the typed-code command.',
                    'too_many_waiting')
        entry = dict(fields, id=key, first_seen=now, status='waiting')
    else:
        rules.one_renew_key(entry, fields)
    entry.update(last_seen=now, address=str(getattr(frappe.local, 'request_ip', '') or '')[:45])
    if fields.get('tpm'):
        entry['tpm'] = fields['tpm']
    if fields.get('device'):
        entry['device'] = fields['device']
    frappe.cache.hset(CACHE, key, entry)
    return {'ok': True}


@_whitelist(methods=['GET'])
def waiting_list():
    """The thin clients still waiting (not expired, not decided, still saying so), oldest first."""
    _require_admin()
    configured = bool(frappe.conf.get('cloud_thinclient_approval'))
    now, minutes = time.time(), _minutes()
    live = [e for e in _entries().values() if e.get('status') == 'waiting']
    return {'waiting': [rules.row(e, now, minutes) for e in rules.pending(live, now, minutes)],
            'minutes': minutes, 'typed': rules.TYPED, 'configured': configured}


def waiting_count():
    """P369: how many thin clients wait, for the badge on the Admin tab "Thin clients"; None when this person is not the
    admin or the page is not set up."""
    if not is_admin() or not frappe.conf.get('cloud_thinclient_approval'):
        return None
    now, minutes = time.time(), _minutes()
    return len(rules.pending([e for e in _entries().values() if e.get('status') == 'waiting'], now, minutes))


@_whitelist(methods=['GET'])
def thin_clients():
    """P369 step 1: the section Thin clients of the Admin tab "Thin clients": every thin client and its desks, waiting,
    online or offline (`rules.thin_client_rows`). The waiting ones come from this module; the approved ones from the
    private network's control server, when this site has its settings and the person may read them. `devices` says
    how that part went: "ok", "none" (no settings, or not this person's) or "failed" (the control server did not
    answer; the waiting ones are still listed)."""
    _require_admin()
    configured = bool(frappe.conf.get('cloud_thinclient_approval'))
    now, minutes = time.time(), _minutes()
    live = [e for e in _entries().values() if e.get('status') == 'waiting']
    waiting_rows = [rules.row(e, now, minutes) for e in rules.pending(live, now, minutes)]
    from erpnext_drive_integrations.private_network import api as network, headscale, rules as network_rules
    devices, state = [], 'none'
    try:
        settings = network.config()
    except network_rules.SettingsError:
        settings = None
    if settings and network.allowed(settings):
        try:
            devices, state = network_rules.devices(headscale.Headscale(settings).nodes()), 'ok'
        except headscale.HeadscaleError:
            state = 'failed'
    keys = None
    if any(rules.DESKTOP_TAG in (d.get('tags') or []) for d in devices):
        from erpnext_drive_integrations.private_network import client_renewal
        keys = client_renewal.key_kinds()
    return {'rows': rules.thin_client_rows(waiting_rows, devices, keys), 'devices': state, 'minutes': minutes,
            'typed': rules.TYPED, 'configured': configured}


@_whitelist(methods=['POST'])
def approve(entry=None, last6=None):
    """Approve one waiting thin client after the admin typed the last six characters of its code, as the person at
    the PC reads them out."""
    from erpnext_drive_integrations.custom_hr import presence
    config = _logged('approve', entry, _require_admin_for_a_change)
    presence.guard('approve')
    return _logged('approve', entry, lambda: _approve(config, entry, last6))


def _find(entry_id):
    entry = _entries().get(entry_id) if isinstance(entry_id, str) and rules.ENTRY_ID.fullmatch(entry_id) else None
    if not entry or entry.get('status') != 'waiting':
        _refuse('This thin client is no longer waiting. Refresh the list.', 'not_waiting')
    return entry


def _approve(config, entry_id, last6):
    entry = _find(entry_id)
    frappe.local.p234_name = entry['name']
    now, minutes = time.time(), _minutes()
    state = rules.state(entry, now, minutes)
    if state == 'expired':
        _refuse(rules.worded(f'This entry waited more than {minutes} minutes and has expired. Ask the person to restart '
                             'the thin client; it shows a new code.', entry['name']), 'entry_expired')
    if state != 'waiting':
        _refuse(rules.worded('This thin client is no longer waiting. Refresh the list.', entry['name']), 'not_waiting')
    if not rules.matches(rules.shown(entry), last6):
        _refuse(f'The {rules.TYPED} characters you typed are not the end of this code. Ask the person to read the '
                'code on the screen again; approve only when it matches.', 'code_mismatch')
    if not frappe.db.sql('SELECT GET_LOCK(%s, %s)', (LOCK, LOCK_SECONDS))[0][0]:
        _refuse('Another approval is being carried out. Try again in a moment.', 'busy')
    try:
        if rules.is_desktop(entry['name']):   # P198: its record is read anew under the lock, and committed under it
            frappe.db.commit()
        try:
            result = _service(config).approve(entry)
        except rules.RuleError as error:
            if error.code in ('unknown_code', 'key_mismatch', 'not_a_thin_client', 'not_a_desktop_client'):
                _drop(entry['id'])
            _refuse(rules.worded(str(error), entry['name']), error.code)
        _drop(entry['id'])
        named = {'device': entry['device']} if entry.get('device') else {}
        if rules.is_desktop(entry['name']):
            named['key'] = rules.key_kind(entry.get('renew_key'))
        _log('approved', result['name'], True, {**named, 'result': 'approved', 'name': result['name'],
                                               'node_id': result['node_id'], 'until': result['until'],
                                               'address': entry.get('address') or '',
                                               'waited_s': int(now - entry['first_seen'])})
        if rules.is_desktop(entry['name']):   # P198: from now on its person can renew it (client_renewal)
            from erpnext_drive_integrations.private_network import client_renewal
            client_renewal.remember(entry, result)
            frappe.db.commit()
        else:
            from erpnext_drive_integrations.private_network import thinclient_keys
            thinclient_keys.after_approval(entry, result)     # P394: its signing key counts by this approval
    finally:
        frappe.db.sql('SELECT RELEASE_LOCK(%s)', (LOCK,))
    _record('approved', result['name'], rules.worded(
        f'Thin client {result["name"]} (device {result["node_id"]}) was approved and is on the network until '
        f'{result["until"] or "its expiry"}.', result['name']))
    if entry.get('tpm'):   # P366: the admin approved this exact TPM; pinned when the PC proved it just before
        from erpnext_drive_integrations.private_network import tpm
        tpm.pin_after_approval(entry)
    return {'ok': True, 'name': result['name'], 'node_id': result['node_id'], 'until': result['until']}


@_whitelist(methods=['POST'])
def refuse(entry=None):
    """Refuse one waiting thin client: the entry is dropped and the control server turns its request down."""
    from erpnext_drive_integrations.custom_hr import presence
    config = _logged('refuse', entry, _require_admin_for_a_change)
    presence.guard('approve')
    return _logged('refuse', entry, lambda: _refuse_entry(config, entry))


def _refuse_entry(config, entry_id):
    entry = _entries().get(entry_id) if isinstance(entry_id, str) and rules.ENTRY_ID.fullmatch(entry_id) else None
    if not entry or entry.get('status') != 'waiting':
        _refuse('This thin client is no longer waiting. Refresh the list.', 'not_waiting')
    frappe.local.p234_name = entry['name']
    try:
        _service(config).reject(entry)
    except rules.RuleError as error:
        _refuse(rules.worded(str(error), entry['name']), error.code)
    # Kept as refused while it keeps asking with this code, so it is not listed again; a new code is a new entry.
    frappe.cache.hset(CACHE, entry['id'], dict(entry, status='refused'))
    _log('refused', entry['name'], True, {'result': 'refused', 'name': entry['name'],
                                          'address': entry.get('address') or ''})
    _record('refused', entry['name'], rules.worded(
        f'Thin client {entry["name"]} was refused; its waiting request was turned down.', entry['name'])
            + ('' if rules.is_desktop(entry['name']) else ' If nobody expected it, check for a lost stick.'))
    return {'ok': True, 'name': entry['name']}
