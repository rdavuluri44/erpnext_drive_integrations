"""Purchase Dates (P418): how long from the arrival to the entry and to the acceptance, for each receipt, or for each person.

It shows the receipts the person may read. The figures of each person open only for a role named in Purchase Date Settings.
"""
import frappe
from frappe.utils import get_first_day, getdate, nowdate

from erpnext_drive_integrations.purchase_dates import rules, service

LATE = 'custom_entered_late'    # the mark of the day closing, kept as it was at the entry


def _column(field, label, kind='Data', width=130, **more):
    return {'fieldname': field, 'label': label, 'fieldtype': kind, 'width': width, **more}


def execute(filters=None):
    filters = frappe._dict(filters or {})
    frappe.has_permission('Purchase Receipt', 'read', throw=True)
    if filters.by_person and not service.may(rules.FIGURES):
        frappe.throw(rules.NOT_FIGURES, frappe.PermissionError)
    first, last = filters.from_date or get_first_day(nowdate()), filters.to_date or nowdate()
    wanted = {'docstatus': ['<', 2], 'is_return': 0, 'posting_date': ['between', [first, last]]}
    if filters.company:
        wanted['company'] = filters.company
    late = frappe.get_meta('Purchase Receipt').has_field(LATE)
    rows = frappe.get_list('Purchase Receipt', filters=wanted, order_by='posting_date desc, name desc', limit_page_length=0, fields=[
        'name', 'supplier', 'purchase_document_date', 'posting_date', 'creation', 'owner', 'entered_on', 'entered_by', 'accepted_on', 'accepted_by', 'purchase_stage', *([LATE] if late else [])])
    for row in rows:    # a corrected copy carries the days of the first paper; a receipt from before the update has only Frappe's own
        row.entered_on, row.entered_by = row.entered_on or row.creation, row.entered_by or row.owner
        row.to_entry = rules.days(getdate(row.posting_date), getdate(row.entered_on))
        row.to_acceptance = rules.days(getdate(row.posting_date), getdate(row.accepted_on)) if row.accepted_on else None
    if filters.by_person:
        return _by_person(rows)
    for row in rows:
        row.pop('owner'), row.pop('creation'), row.pop('entered_by'), row.pop('accepted_by')
    return [_column('name', 'Receipt', 'Link', 180, options='Purchase Receipt'), _column('supplier', 'Supplier', 'Link', 180, options='Supplier'),
            _column('purchase_document_date', 'Document Date', 'Date'), _column('posting_date', 'Arrival', 'Date'), _column('entered_on', 'Entered', 'Datetime', 160),
            _column('accepted_on', 'Accepted', 'Datetime', 160), _column('to_entry', 'Days to entry', 'Int'), _column('to_acceptance', 'Days to acceptance', 'Int'),
            _column('purchase_stage', 'Stage', width=170), *([_column(LATE, 'Late', 'Check', 70)] if late else [])], rows


def _by_person(rows):
    people = {}
    for row in rows:
        people.setdefault(row.entered_by, ([], []))[0].append(row.to_entry)
        if row.accepted_by:
            people.setdefault(row.accepted_by, ([], []))[1].append(row.to_acceptance)
    return [_column('person', 'Person', 'Link', 220, options='User'), _column('entered', 'Entered', 'Int'), _column('to_entry', 'Days to entry', 'Float'),
            _column('accepted', 'Accepted', 'Int'), _column('to_acceptance', 'Days to acceptance', 'Float')], [
        {'person': person, 'entered': len(first), 'to_entry': rules.mean(first), 'accepted': len(second), 'to_acceptance': rules.mean(second)}
        for person, (first, second) in sorted(people.items())]
