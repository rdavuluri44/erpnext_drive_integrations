"""The one page of a reader from outside (P414): lists, one record, the ledger, files as pictures, and their own notes. It is empty itself: everything on it comes through the few
calls of outside_access/api.py, each signed by the browser's key, and is kept in no storage. There is no way in it to print, to save, to copy or to send a file."""
import json
from pathlib import Path

import frappe

from erpnext_drive_integrations.outside_access import browser_key, readers, texts

no_cache = 1
SCRIPT = '/assets/erpnext_drive_integrations/outside-read.js?v=20261229b'
WORDS = ('read_ask', 'read_notes_stay', 'read_until', 'read_nothing', 'read_part', 'read_ledger', 'read_drop', 'outside_failed', 'outside_ended', 'outside_sign_in_again', 'outside_closed', 'outside_other_browser',
         'outside_read_only', 'too_many_rows', 'too_many_notes', 'note_empty', 'note_too_long', 'days_wrong', 'file_not_here', 'file_not_shown')


def _mark():
    """The staff's name and time over the screen, the very same code (www/place_holder.html): made in one place."""
    page = Path(__file__).with_name('place_holder.html').read_text(encoding='utf-8')
    return page[page.index('/* NAME-ON-SCREEN-BEGIN */'):page.index('/* NAME-ON-SCREEN-END */')]


def get_context(context):
    from erpnext_drive_integrations.portal import web_app
    user = frappe.session.user
    if user == 'Guest' or not readers.is_outside(user):
        frappe.local.flags.redirect_location = '/login' if user == 'Guest' else '/'
        raise frappe.Redirect(302)          # not for good: after the sign-in the same address is their page
    here = browser_key.origin()
    # Sandboxed without allow-downloads and allow-modals: no download starts and print() does nothing. 127.0.0.1: the computer's own helper, told of the sign-out.
    frappe.local.response_headers['Content-Security-Policy'] = (
        f"default-src 'none'; script-src {here}{browser_key.SCRIPT.partition('?')[0]} {here}{SCRIPT.partition('?')[0]} 'unsafe-inline'; style-src 'unsafe-inline'; "
        "img-src data:; connect-src 'self' http://127.0.0.1:*; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; sandbox allow-scripts allow-same-origin")
    context.no_cache = 1
    context.web_include_js = []
    context.web_include_css = []
    context.key_script, context.script, context.mark = browser_key.SCRIPT, SCRIPT, _mark()
    # Always on for them, also where the staff's is switched off; as strong as the staff's.
    data = {'name': user, 'now': readers.clock(), 'strength': web_app.settings(web_app.NAME_SETTINGS)['name_on_screen_strength'], 'csrf': frappe.sessions.get_csrf_token(),
            'words': {code: texts.TEXTS[code] for code in WORDS}}
    context.data = json.dumps(data).replace('<', '\\u003c')
    return context
