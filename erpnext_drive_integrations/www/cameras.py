"""The Cameras page (P87): live view and recordings, played through the ERP; nothing to download."""
import frappe

from erpnext_drive_integrations.cameras import api, rules

no_cache = 1


def get_context(context):
    if frappe.session.user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Fcameras'
        raise frappe.Redirect
    try:
        settings = api.config()
    except rules.SettingsError:
        settings = None
    if not api.allowed(settings):
        raise frappe.PermissionError
    context.no_cache = 1
    context.show_sidebar = False
    context.title = 'Cameras'
    context.cameras = [{'name': c['name'], 'title': c['title'], 'live': rules.live_socket(c),
                        'still': rules.still(c)} for c in settings['cameras'].values()]
    return context
