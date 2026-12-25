"""The Admin board (P196): one place for an administrator, read only. It shows the alert inbox's state by source, the
newest open alerts, the private network's device totals and the admin tool links; every change stays on the page
that owns it (Devices, Alerts). Checked on every call: the admin role of the alert inbox."""
import frappe

from erpnext_drive_integrations.admin_alerts import api as alerts
from erpnext_drive_integrations.admin_board import rules

FIELDS = ['source', 'severity', 'status', 'title', 'link', 'last_seen']
RESOLVED_DAYS = 7


def allowed():
    return frappe.session.user != 'Guest' and alerts.enabled() and alerts.is_admin()


def may_read_values():
    """Whether this person may ever open the settings, the people and the history. The calls look at the sign-in too
    (`computer_changes.require_admin_computer`)."""
    from erpnext_drive_integrations.custom_hr import admin_phone
    user = frappe.session.user
    return user not in admin_phone.PROTECTED_USERS and bool(set(admin_phone.MAY) & set(frappe.get_roles(user)))


def refusal():
    """What somebody reads who is not `allowed`: with the alert inbox off, nobody is."""
    return frappe._('Only the admin can do this.') if alerts.enabled() else frappe._(
        'This page works together with the admin alerts, and these are switched off on the server. Ask the person who looks '
        'after the server to switch them on.')


def _alert_rows():
    from frappe.utils import add_days, now_datetime
    open_rows = frappe.get_all(alerts.DOCTYPE, filters={'status': 'Open'}, fields=FIELDS, order_by='last_seen desc')
    resolved = frappe.get_all(alerts.DOCTYPE, filters={'status': 'Resolved',
                                                      'resolved_at': ['>', add_days(now_datetime(), -RESOLVED_DAYS)]},
                              fields=FIELDS, order_by='last_seen desc')
    for row in open_rows + resolved:
        row['link'] = row.get('link') if alerts.LINK.fullmatch(row.get('link') or '') else ''
    return open_rows + resolved


def _devices():
    """(summary or None, the Devices page is visible to this person). A control server that does not answer is
    shown as such; it never stops the board."""
    from erpnext_drive_integrations.private_network import api as network, headscale, rules as network_rules
    try:
        settings = network.config()
    except network_rules.SettingsError:
        return None, False
    if not network.allowed(settings):
        return None, False
    try:
        nodes = headscale.Headscale(settings).nodes()
    except headscale.HeadscaleError:
        return {'error': 'The control server could not be reached.'}, True
    return rules.devices_summary(network_rules.devices(nodes)), True


def collect():
    if not allowed():
        frappe.throw('Not permitted', frappe.PermissionError)
    rows = _alert_rows()
    devices, devices_visible = _devices()
    return {'counts': rules.counts(rows), 'sources': rules.sources(rows), 'newest': rules.newest_open(rows),
            'devices': devices, 'shortcuts': rules.shortcuts(devices_visible), 'tools': alerts.links(),
            'tools_note': alerts.LINKS_NOTE}


@frappe.whitelist(methods=['GET'])
def board():
    return collect()


@frappe.whitelist(methods=['GET'])
def badges():
    """P369 step 1 (the agreed screens, table C, "Badges"): the numbers on the Admin icon and its tabs. `alerts`: the
    open alerts this person has not seen yet (the Admin icon and the Alerts tab); `waiting`: the thin clients waiting
    for an approval (the Thin clients tab). None where the person may not see it: the Desk then shows no badge."""
    out = {'alerts': None, 'waiting': None}
    if allowed():
        out['alerts'] = alerts.unread_count(frappe.session.user)
    from erpnext_drive_integrations.private_network import waiting
    out['waiting'] = waiting.waiting_count()
    return out
