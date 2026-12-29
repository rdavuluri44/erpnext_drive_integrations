"""Behind the link of an outside reader's mail (P415): `/outside-start#<secret>`. The secret is in the part of the address that no browser sends, so this page
knows nobody; its script (public/outside-key.js) makes this browser's key and asks `outside_access/browser_key.start`."""
import json

import frappe

from erpnext_drive_integrations.outside_access import browser_key, texts

no_cache = 1
WORDS = ('outside_start', 'outside_continue', 'outside_use_chrome', 'outside_device', 'outside_link_over', 'outside_ended', 'outside_other_browser', 'signin_service_unavailable', 'outside_failed')


def get_context(context):
    frappe.local.response_headers['Content-Security-Policy'] = (
        f"default-src 'none'; script-src {browser_key.origin()}{browser_key.SCRIPT.partition('?')[0]} 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    context.no_cache = 1
    context.web_include_js = []
    context.web_include_css = []
    context.script = browser_key.SCRIPT
    context.ours = 'true' if frappe.request.cookies.get('cloud_thinclient') == '1' else 'false'
    context.words = json.dumps({code: texts.text(code) for code in WORDS}).replace('<', '\\u003c')
    return context
