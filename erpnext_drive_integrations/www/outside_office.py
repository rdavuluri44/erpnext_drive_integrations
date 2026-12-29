"""The first time on a computer of ours (P415): the sign-in service leads here (`/outside-office`) when an outside reader has no passkey in the phone yet. The page knows nobody; its
script (public/outside-key.js) lets the computer prove itself and brings the code from the mail (`outside_access/our_computers.py`)."""
import json

import frappe

from erpnext_drive_integrations.outside_access import browser_key, texts

no_cache = 1
WORDS = ('outside_code_ask', 'outside_code_wrong', 'outside_code_over', 'outside_code_pause', 'outside_no_bluetooth', 'outside_only_office', 'outside_thin', 'outside_pc',
         'outside_continue', 'signin_service_unavailable', 'outside_failed')


def get_context(context):
    # 127.0.0.1: this computer's own helper, which signs for it
    frappe.local.response_headers['Content-Security-Policy'] = (
        f"default-src 'none'; script-src {browser_key.origin()}{browser_key.SCRIPT.partition('?')[0]} 'unsafe-inline'; style-src 'unsafe-inline'; "
        "connect-src 'self' http://127.0.0.1:*; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    context.no_cache = 1
    context.web_include_js = []
    context.web_include_css = []
    context.script = browser_key.SCRIPT
    context.words = json.dumps({code: texts.text(code) for code in WORDS}).replace('<', '\\u003c')
    return context
