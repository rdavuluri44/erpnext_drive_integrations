"""The link in "The file you were sent is ready" (P397): `/received-file?id=<id>`. A signed-in colleague gets the file as
a download (`file_links.file_requests.received`, which records the opening); a guest signs in first. A file in the
archive shows the archive's own note and button."""
import re
from urllib.parse import quote

import frappe

from erpnext_drive_integrations.file_links import file_requests, kept_files

no_cache = 1


def get_context(context):
    frappe.local.response_headers['Content-Security-Policy'] = "frame-ancestors 'self'"
    link_id = str(frappe.form_dict.get('id') or '')
    link_id = link_id if re.fullmatch(r'[A-Za-z0-9_-]{43}', link_id) else ''
    if frappe.session.user == 'Guest':
        back = f'/received-file?id={link_id}' if link_id else '/received-file'
        frappe.local.flags.redirect_location = '/login?redirect-to=' + quote(back, safe='')
        raise frappe.Redirect
    context.no_cache = 1
    context.web_include_js = []
    context.web_include_css = []
    row, code = kept_files.find(link_id, frappe.session.user) if file_requests.feature_on() else (None, 'not_available')
    if row and not int(row.get('in_archive') or 0):
        frappe.local.flags.redirect_location = f'/api/method/{file_requests.__name__}.received?id={link_id}'
        raise frappe.Redirect
    context.file_name = row.get('file_name') if row else ''
    context.file = row.get('name') if row else ''
    context.code = code or ''
    context.csrf_token = frappe.sessions.get_csrf_token() if row else ''
    if not row:
        context.http_status_code = 404
    return context
