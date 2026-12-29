"""The link in "The file you were sent is ready" (P397): `/received-file?id=<id>`. A signed-in colleague gets the file as
a download (`file_links.file_requests.received`, which records the opening); a guest signs in first. A file in the
archive shows the archive's own note and button, and the trail notes who came with its link: only they may ask for it."""
import re
from urllib.parse import quote

import frappe

from erpnext_drive_integrations.file_links import file_requests, kept_files, own_people, service

no_cache = 1


def get_context(context):
    frappe.local.response_headers['Content-Security-Policy'] = "frame-ancestors 'self'"
    # Frappe's logs keep a failed call's values and the page it came from.
    frappe.local.response_headers['Referrer-Policy'] = 'no-referrer'
    link_id = str(frappe.form_dict.pop('id', None) or '')
    link_id = link_id if re.fullmatch(f'{kept_files.LINK}|{kept_files.PERSONAL}', link_id) else ''
    if frappe.session.user == 'Guest':
        back = f'/received-file?id={link_id}' if link_id else '/received-file'
        frappe.local.flags.redirect_location = '/login?redirect-to=' + quote(back, safe='')
        raise frappe.Redirect
    if link_id and service.feature_on() and service.company_link(link_id):
        # A file one of our own people sent to colleagues (P182): the call checks who asks, and records it.
        frappe.local.flags.redirect_location = f'/api/method/{own_people.__name__}.received?id={link_id}'
        raise frappe.Redirect
    context.no_cache = 1
    context.web_include_js = []
    context.web_include_css = []
    row, code = kept_files.find(link_id, frappe.session.user) if kept_files.openable() else (None, 'not_available')
    if row and not int(row.get('in_archive') or 0):
        frappe.local.flags.redirect_location = f'/api/method/{file_requests.__name__}.received?id={link_id}'
        raise frappe.Redirect
    if row:
        kept_files.came(row, frappe.session.user)
    context.file_name = row.get('file_name') if row else ''
    context.file = row.get('name') if row else ''
    context.code = code or ''
    context.csrf_token = frappe.sessions.get_csrf_token() if row else ''
    if not row:
        context.http_status_code = 404
    return context
