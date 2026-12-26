"""The list of outside websites for administrators (P374): the sites that may be opened, the addresses each
needs, its ticks, what people asked for, and the blocked addresses a site's page asked for. Every call is checked again
in `thinclient_sessions.web_sites_api`."""
import frappe

from erpnext_drive_integrations.thinclient_sessions import web_sites_api

no_cache = 1


def get_context(context):
    if frappe.session.user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Fthin-client-web-sites'
        raise frappe.Redirect
    if not web_sites_api.may_manage():
        raise frappe.PermissionError
    context.no_cache = 1
    context.show_sidebar = False
    context.title = 'Websites'
    context.csrf_token = frappe.sessions.get_csrf_token()
    return context
