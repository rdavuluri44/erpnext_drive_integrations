import json

import frappe

OLD, NEW = 'd MMM yyyy', 'dd-MMM-yy'


def execute():
    """P363: the new default date format reaches a site whose settings page was saved before it. A save stores every
    value, so the old default is stored there like a choice. It changes only when no settings version ever held another
    format; a site that once chose one keeps what it has. Nothing on a fresh site; after the change the versions hold
    the new format, so running it again never undoes an admin's later choice. The version is written by the install step
    at the end of the same migrate. A version that cannot be read is skipped and named in the error log, never what it
    holds: one bad row must not stop a migrate."""
    from erpnext_drive_integrations.custom_hr import app_settings
    if app_settings._stored()[0].get('date_format') != OLD:
        return
    unread = []
    for row in frappe.get_all(app_settings.VERSION_DOCTYPE, fields=['name', 'settings']):
        try:
            held = (json.loads(row['settings'] or '{}').get('app') or {}).get('date_format', OLD)
        except (ValueError, TypeError, AttributeError):  # not JSON, or JSON of another shape
            unread.append(str(row['name']))
            continue
        if held != OLD:
            return
    if unread:
        frappe.log_error(title='P363: settings versions that could not be read were skipped',
                         message=f'{app_settings.VERSION_DOCTYPE}: ' + ', '.join(unread))
    frappe.db.set_single_value(app_settings.DOCTYPE, 'date_format', NEW)
