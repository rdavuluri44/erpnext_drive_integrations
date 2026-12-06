"""Face attendance trial page (P95; owner and MD, 29 November 2026): enrol a face and try attendance by face with the
phone's camera in the browser, on the test deployment only. It records no attendance: the
attendance check only shows whom the server recognises. Remove it once the mobile app has these screens."""
import frappe

no_cache = 1


def get_context(context):
    # Only on the test deployment (owner, 1 December 2026: face attendance is always on, so the old face switch no
    # longer hides this trial page on production; P95 follow-up, 30 November 2026): elsewhere the page does not exist,
    # also for a signed-out visitor, who is not sent to sign in first (review on #187).
    import os
    if os.environ.get('CLOUD_DEPLOYMENT_TIER') != 'test':
        raise frappe.PageDoesNotExistError
    if frappe.session.user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Fface-trial'
        raise frappe.Redirect
    context.no_cache = 1
    context.csrf_token = frappe.sessions.get_csrf_token()
    context.title = 'Face trial'
    context.show_sidebar = False
