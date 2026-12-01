"""The keyword search field's one question to the server (P31, first step; owner, 1 December 2026).

The field at the top of every ERPNext and Frappe HR page lists the forms, reports and pages of the application on
screen that the person may open. Reports and pages carry their module in Frappe's boot data; a DocType's module does
not, so the field asks here once per page. The answer covers only the DocTypes in Frappe's own list of what the
person can read (``frappe.get_user().get_can_read()``, the list the browser already has as
``frappe.boot.user.can_read``), so it tells the person nothing more than the module each of those belongs to.
Nothing is written.
"""
import frappe


@frappe.whitelist(methods=['GET'])
def doctype_modules():
    """``{DocType: module}`` for every DocType the signed-in person can read (child tables left out)."""
    if frappe.session.user == 'Guest':
        frappe.throw('Sign in first', frappe.PermissionError)
    readable = sorted(set(frappe.get_user().get_can_read() or []))
    if not readable:
        return {}
    rows = frappe.get_all('DocType', filters={'name': ['in', readable], 'istable': 0},
                          fields=['name', 'module'], limit_page_length=0)
    return {row.name: row.module for row in rows if row.module}
