"""App Request Trace (TR-1), the Desk report: the same columns and filters as the admin's phone call
(`custom_hr.api.admin_request_trace`), System Manager only. Read only."""
import frappe

from erpnext_drive_integrations.portal import trace

COLUMNS = [
    {'fieldname': 'at', 'label': 'Time', 'fieldtype': 'Datetime', 'width': 170},
    {'fieldname': 'device', 'label': 'Device', 'fieldtype': 'Data', 'width': 80},
    {'fieldname': 'call', 'label': 'Call', 'fieldtype': 'Data', 'width': 300},
    {'fieldname': 'code', 'label': 'Outcome', 'fieldtype': 'Data', 'width': 160},
    {'fieldname': 'http_status', 'label': 'HTTP status', 'fieldtype': 'Int', 'width': 90},
    {'fieldname': 'request_id', 'label': 'Request ID', 'fieldtype': 'Data', 'width': 230},
    {'fieldname': 'app_version', 'label': 'App version', 'fieldtype': 'Data', 'width': 100},
]


def execute(filters=None):
    filters = frappe._dict(filters or {})
    if frappe.session.user != 'Administrator' and 'System Manager' not in frappe.get_roles():
        frappe.local.response['code'] = 'not_allowed'
        raise frappe.PermissionError('Only the admin can read the app request trace.')
    try:
        found = trace.lookup(filters.get('user'), filters.get('phone'), filters.get('limit'),
                             filters.get('device'))
    except trace.Refused as refused:
        frappe.local.response['code'] = refused.code
        frappe.throw(str(refused))
    return COLUMNS, found['items'], trace.heading(found)
