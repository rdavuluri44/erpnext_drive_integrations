"""The Admin entry (a gear) in the Desk's application menu (P196), with its tabs (P369 step 1; owner, 22 and
23 December 2026, the agreed screens, table C).

Admin is one application with tabs, in this order: Admin (the board), Alerts, Devices, Thin clients. Each tab keeps the
access rule of the page it shows, checked here and again by that page; a person sees only the tabs they may open, and
the Admin icon shows when they may open at least one. Desk App Access (P189, application "Admin") still applies to the
icon. "Thin clients" is one tab with up to three sections (Thin clients, Sessions, LocalSend transfers), each with the
rule of the page it replaces in the Desk; the tab shows when the person may open one of them.

Before P369 Devices, "Thin clients waiting", "Thin client sessions" and "LocalSend transfers" were applications of their
own in the Desk menu; their pages stay where they are (links and bookmarks still open them)."""
import frappe

LOGO = '/assets/erpnext_drive_integrations/app-logos/admin.svg'


def _devices():
    from erpnext_drive_integrations.private_network import api as network, rules as network_rules
    try:
        settings = network.config()
    except network_rules.SettingsError:
        return False
    return bool(settings) and network.allowed(settings)


def sections():
    """The sections of the "Thin clients" tab this person may open, in their order."""
    out = []
    if frappe.conf.get('cloud_thinclient_approval'):
        from erpnext_drive_integrations.private_network import waiting
        if waiting.is_admin():
            out.append('thin-clients')
    try:
        from erpnext_drive_integrations.thinclient_sessions import api as sessions, localsend_api
        if sessions.may_read():
            out.append('sessions')
        if localsend_api.may_read():
            out.append('localsend')
    except Exception:  # noqa: BLE001 - the doctypes are not installed yet (before migrate)
        pass
    return out


def tabs():
    """The Admin tabs this person may open: [{id, name, url}], in the agreed order."""
    from erpnext_drive_integrations.admin_board import api
    out = []
    if api.allowed():
        out.append({'id': 'admin', 'name': 'Admin', 'url': '/admin-board'})
        out.append({'id': 'alerts', 'name': 'Alerts', 'url': '/admin-alerts'})
    if _devices():
        out.append({'id': 'devices', 'name': 'Devices', 'url': '/private-network'})
    if sections():
        out.append({'id': 'thin-clients', 'name': 'Thin clients', 'url': '/thin-clients'})
    return out


def entries():
    """One Admin entry when the person may open at least one tab; it opens on the first of them."""
    mine = tabs()
    if not mine:
        return []
    return [{'id': 'admin', 'name': 'Admin', 'url': mine[0]['url'], 'logo': LOGO, 'tabs': mine}]
