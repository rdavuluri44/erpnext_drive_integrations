"""What the phone channel does by itself: a disabled person's phones get no more alerts. What sends an alert, and
to whom, is decided by the notification service (`notifications/events.py`), which uses this module to reach phones."""
import frappe


def clean_up():
    """Daily: phone records switched off, or not seen for 90 days, are deleted for good (P123 review). A phone that
    is still used registers again at its next sign-in."""
    from erpnext_drive_integrations.mobile_push import rules
    rows = frappe.get_all('Mobile Device', fields=['name', 'enabled', 'last_seen'])
    now = frappe.utils.now_datetime()
    for name in rules.stale([dict(r) for r in rows], now):
        frappe.delete_doc('Mobile Device', name, ignore_permissions=True, force=True, delete_permanently=True)
    # P299: sends that were given up are kept a week for a look, then removed (they hold no address)
    import datetime
    frappe.db.delete('Mobile Push Send', {'state': rules.FAILED, 'modified': ['<', now - datetime.timedelta(days=7)]})


def on_user_update(doc, method=None):
    """A disabled person's phones get no more alerts."""
    if not doc.enabled:
        for name in frappe.get_all('Mobile Device', filters={'user': doc.name}, pluck='name'):
            frappe.delete_doc('Mobile Device', name, ignore_permissions=True, force=True, delete_permanently=True)
