"""Where a sender uploads a file to us (P397), opened without a sign-in: `/file-request#<secret>` (route rule in
`file_links/hooks.py`). The secret is in the address's fragment, which the browser never sends here, so this page
carries no data: its script asks the four open calls of `file_links/request_public.py`. Its scripts and styles are
inline, so it needs no other address of this site."""
import frappe

no_cache = 1


def get_context(context):
    frappe.local.response_headers['Content-Security-Policy'] = (
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    context.no_cache = 1
    context.web_include_js = []
    context.web_include_css = []
    return context
