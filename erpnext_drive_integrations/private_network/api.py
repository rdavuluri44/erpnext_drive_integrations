"""Private network devices (P196): the admin page's calls. Who may act is checked here, on every call.

Every action needs a typed confirmation, and each one is written to the admin alert inbox (who, what, when), so it
is both logged and seen by the other administrators. Every change (approve, remove, expire, the one-time key) is held
to the same presence rule as an HR approval (owner, 7 December 2026): the sign-in key not suspended, the key phone, and
a check-in today; it is checked after the role and before anything changes, and never for the built-in `Administrator`, which is refused for every change (owner, 7 December 2026). Reading the list needs the role only. The control server's API key never leaves the server.
"""
import datetime

import frappe

from erpnext_drive_integrations.private_network import client_renewal, headscale, rules, thinclient_approval as waiting_rules

SOURCE = 'private-network'


def config():
    """Checked settings, or None when this site has no private-network page."""
    return rules.settings(frappe.conf.get('cloud_private_network'), frappe.conf.get('cloud_features') or {})


def allowed(settings=None):
    settings = settings if settings is not None else config()
    return frappe.session.user != 'Guest' and rules.may_manage(frappe.get_roles(), settings)


def _settings():
    try:
        settings = config()
    except rules.SettingsError as error:
        frappe.throw(str(error))
    if not allowed(settings):
        frappe.throw('Not permitted', frappe.PermissionError)
    return settings


def _settings_for_a_change():
    """The settings for a call that changes something: the role as above, and not the built-in `Administrator`. The
    presence rule treats that account as the system's own work and skips it, so a person signed in as it would change
    devices with no key phone and no check-in (owner, 7 December 2026). The admin signs in with their own account.
    A call that is no web request (the server's own console) is not refused here."""
    settings = _settings()
    from erpnext_drive_integrations.custom_hr import presence
    if presence.in_request() and frappe.session.user == 'Administrator':
        frappe.throw('Sign in with your own admin account to change devices.', frappe.PermissionError)
    return settings


def _client(settings):
    return headscale.Headscale(settings)


def _record(action, target, detail, severity='info'):
    """One entry in the admin alert inbox per action: who did what, to which device, and when (the row's time)."""
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d%H%M%S')
    title = f'Private network: {action} ({target})'[:140]
    text = f'{detail}\nBy: {frappe.session.user}'
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert(SOURCE, alerts.validate({
                'key': f'device-{action.replace(" ", "-")}-{stamp}'[:80].lower(), 'severity': severity,
                'title': title, 'detail': text[:2000], 'link': '/private-network'}))
            return
    except Exception:  # noqa: BLE001 - the action is done; the record must not undo it
        pass
    frappe.log_error(title=title, message=text)


def _fail(error):
    frappe.throw(str(error) or 'The control server could not be reached. Try again in a minute.')


@frappe.whitelist(methods=['GET'])
def devices():
    settings = _settings()
    try:
        nodes = _client(settings).nodes()
    except headscale.HeadscaleError as error:
        _fail(error)
    rows = rules.devices(nodes)
    # P241: a phone node names the person its join key was made for (empty for any other device).
    from erpnext_drive_integrations.private_network import phone
    who = phone.people([row['key_id'] for row in rows if rules.PHONE_TAG in row['tags']])
    for row in rows:
        row['person'] = who.get(row['key_id'], '') if rules.PHONE_TAG in row['tags'] else ''
    return {'devices': rows, 'settings': rules.public(settings)}


@frappe.whitelist(methods=['POST'])
def approve(code, confirm):
    """A stick that waits for an administrator (moved to another PC, or its 30 days ran out) shows a code; the
    administrator types it here and again as the confirmation. It becomes a thin client with a fresh expiry."""
    settings = _settings_for_a_change()
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve')
    auth_id = rules.auth_id(code)
    if not auth_id:
        frappe.throw('This is not the code a stick shows.')
    if not rules.confirmed(confirm, code):
        frappe.throw('Type the code again to confirm.')
    client = _client(settings)
    try:
        try:
            node = client.register(auth_id)
        except headscale.HeadscaleError:   # P366: the code may end in the PC's TPM six; the server knows its own part
            shorter = rules.without_tpm_letters(auth_id)
            if not shorter:
                raise
            node = client.register(shorter)
        node_id = str(node['id'])
        # P198: a typed code always makes a thin client; a Windows client's is refused and undone, never made one.
        tags = rules.device(node)['tags']
        if waiting_rules.DESKTOP_TAG in tags or any(waiting_rules.is_desktop(node.get(k)) for k in ('name', 'givenName')):
            if tags:
                client.expire(node_id)
            else:
                client.delete(node_id)
            frappe.throw(waiting_rules.SERVICE_REFUSALS['not_a_thin_client'])
        client.set_tags(node_id, [rules.APPROVE_TAG])
        until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
            days=settings['thinclient_expiry_days'])
        client.expire(node_id, until)
    except headscale.HeadscaleError as error:
        _fail(error)
    name = rules.device(node)['name']
    _record('approved', name or node_id, f'A waiting stick was approved as a thin client (device {node_id}), on '
            f'the network until {until:%Y-%m-%d}. Remove the stick\'s old device if it is still listed.')
    return {'ok': True, 'id': node_id, 'name': name, 'until': until.strftime('%Y-%m-%d')}


@frappe.whitelist(methods=['POST'])
def remove(node_id, confirm):
    """Remove a device (a lost stick, a retired PC). It can join again only with a new key or an approval."""
    settings = _settings_for_a_change()
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve')
    node_id = rules.node_id(node_id)
    if not node_id:
        frappe.throw('Unknown device.')
    client = _client(settings)
    try:
        names = {d['id']: d['name'] for d in rules.devices(client.nodes())}
        if node_id not in names:
            frappe.throw('Unknown device.')
        if not rules.confirmed(confirm, names[node_id]):
            frappe.throw('Type the device name to confirm.')
        with client_renewal.ended(node_id, names[node_id]):   # P198: a Windows client's renewal ends first
            client.delete(node_id)
    except headscale.HeadscaleError as error:
        _fail(error)
    from erpnext_drive_integrations.private_network import tpm
    tpm.forget(names[node_id])   # P366: a removed thin client does not approve itself back with its TPM
    _record('removed', names[node_id], f'Device {node_id} was removed from the private network.', 'warning')
    return {'ok': True}


@frappe.whitelist(methods=['POST'])
def expire(node_id, confirm):
    """Expire a device now: it leaves the network until it is approved again."""
    settings = _settings_for_a_change()
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve')
    node_id = rules.node_id(node_id)
    if not node_id:
        frappe.throw('Unknown device.')
    client = _client(settings)
    try:
        names = {d['id']: d['name'] for d in rules.devices(client.nodes())}
        if node_id not in names:
            frappe.throw('Unknown device.')
        if not rules.confirmed(confirm, names[node_id]):
            frappe.throw('Type the device name to confirm.')
        with client_renewal.ended(node_id, names[node_id]):   # P198: a Windows client's renewal ends first
            client.expire(node_id)
    except headscale.HeadscaleError as error:
        _fail(error)
    from erpnext_drive_integrations.private_network import tpm
    tpm.forget(names[node_id])   # P366: nor an expired one: its next approval is the admin's
    _record('expired', names[node_id], f'Device {node_id} was expired; it needs an approval to join again.')
    return {'ok': True}


@frappe.whitelist(methods=['POST'])
def one_time_key(tag, hours, confirm):
    """A single-use key for one new device with one tag (a new stick, a server). Shown once on the page; it is not
    kept here and not written to any record."""
    settings = _settings_for_a_change()
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve')
    if tag not in settings['tags']:
        frappe.throw('This tag is not offered here.')
    if tag == rules.PHONE_TAG:
        # P241: a phone's key comes only from the app (`pn_join`); one made here would have no key-id record, so its
        # node would name nobody and never be removed.
        frappe.throw('A phone joins from its app, not with a key made here.')
    if tag == rules.ERP_TAG:
        # P241: only the ERP's node carries tag:erp (phones reach it alone); it is given on the control server, never
        # with a key made here, even when the site config's tags list names it.
        frappe.throw('This tag is given only to the ERP, on the control server.')
    lifetime = rules.key_hours(hours, settings)
    if not lifetime:
        low, high, _ = rules.KEY_HOURS
        frappe.throw(f'A key lasts {low} to {high} hours.')
    if not rules.confirmed(confirm, tag):
        frappe.throw('Type the tag to confirm.')
    try:
        key, until = _client(settings).one_time_key(tag, lifetime)
    except headscale.HeadscaleError as error:
        _fail(error)
    _record('key made', tag, f'A single-use key for one {tag} device was made, valid {lifetime} h (the key itself '
            'is not recorded).')
    return {'ok': True, 'key': key, 'until': until.strftime('%Y-%m-%d %H:%M UTC')}
