"""The link in "The file you were sent is ready" (P397), in a mail whose files were taken out (P17) and to a file a colleague sent (P182):
`/received-file?id=<id>`. A signed-in colleague gets the file as a download from this very address; a guest signs in
first. A file in the archive shows the archive's own note and button, and the trail notes who came with its link: only
they may ask for it.

The id stands in no other address: not in the one that hands over the file, and not in the sign-in page's way back. For
that time it is in a cookie (`COOKIE`) that no script reads and that ends after ten minutes."""
import re

import frappe

from erpnext_drive_integrations.file_links import kept_files

no_cache = 1
COOKIE, COOKIE_SECONDS = 'cloud_received_file', 600
STATUS = {'mailbox_unknown': 503, 'file_changed': 503, 'drive_unavailable': 503, 'failed': 503, 'rate_limited': 429, 'no_access': 403}      # the others are over


def link_id():
    """The id of the address, or the one that waited for the sign-in. It is taken out of both."""
    # Frappe's logs keep a failed call's values and the page it came from.
    frappe.local.response_headers['Referrer-Policy'] = 'no-referrer'
    found = str(frappe.form_dict.pop('id', None) or '')
    waited = str(frappe.request.cookies.get(COOKIE) or '')
    if frappe.session.user != 'Guest' and waited:
        frappe.local.cookie_manager.delete_cookie(COOKIE)
        found = found or waited
    return found if re.fullmatch(f'{kept_files.LINK}|{kept_files.PERSONAL}', found) else ''


def to_sign_in(ident):
    if ident:
        frappe.local.cookie_manager.set_cookie(COOKIE, ident, secure=True, httponly=True, max_age=COOKIE_SECONDS)
    frappe.flags.redirect_location = '/login?redirect-to=%2Freceived-file'
    raise frappe.Redirect(302)      # not 301: a browser may keep that, and would not come here again


def open_file(ident, user):
    """(record, open file) or (None, code), for both kinds of link. Whatever goes wrong is a code: Frappe's own row of an error would hold
    the id."""
    from erpnext_drive_integrations.file_links import own_people, quiet, service
    try:
        if service.feature_on() and service.company_link(ident):
            row, found = own_people.open_file(ident, user)
            found = 'link_ended' if found == 'file_changed' else found      # it stays so: "try again" would be wrong
        else:
            row, found = kept_files.open_file(ident, user) if kept_files.openable() else (None, 'not_available')
            found = 'no_access' if found == 'not_recipient' else found
        frappe.db.commit()      # a page is a GET, and Frappe keeps what a GET wrote only when it is told to
        return row, found
    except Exception as error:  # noqa: BLE001 - see above
        frappe.db.rollback()
        status = int(getattr(error, 'http_status_code', 500) or 500)
        if status < 500:
            return None, 'rate_limited' if status == 429 else 'no_access'
        quiet.log('File links: a file could not be handed over', error)
        return None, 'failed'


class Page:
    """Frappe asks this first for the page (`page_renderer`): it answers with the file itself, or lets Frappe show the page."""

    def __init__(self, path=None, http_status_code=None):
        self.path, self.http_status_code = path, http_status_code

    def can_render(self):
        return self.path == 'received_file'

    def render(self):
        ident = link_id()
        if frappe.session.user == 'Guest':
            to_sign_in(ident)
        row, found = open_file(ident, frappe.session.user)
        if row:
            from erpnext_drive_integrations.file_links import public
            return public._file_response(found, row.get('file_name'), row.get('size'))
        frappe.local.received_file = (ident, found)
        from frappe.website.page_renderers.template_page import TemplatePage
        return TemplatePage(self.path, self.http_status_code).render()


def get_context(context):
    """What the page shows when there is no file to hand over."""
    ident, code = getattr(frappe.local, 'received_file', None) or ('', 'file_not_found')
    frappe.local.response_headers['Content-Security-Policy'] = "frame-ancestors 'self'"
    context.no_cache = 1
    context.web_include_js = []
    context.web_include_css = []
    row = kept_files.find(ident, frappe.session.user)[0] if code == 'in_archive' else None
    if row:
        kept_files.came(row, frappe.session.user)
    context.file_name = row.get('file_name') if row else ''
    context.file = row.get('name') if row else ''
    context.code = '' if row else code
    context.csrf_token = frappe.sessions.get_csrf_token() if row else ''
    if not row:
        context.http_status_code = STATUS.get(code, 404)
    return context
