"""The due date of a vendor's bill counts from the arrival of the goods (P418).

`bill_date`, the vendor's own date, stays as it is for GST, tax and the vendor's statement. ERPNext counts the due date from it; here ERPNext's own
sums run with the arrival in its place, for the due date only. Not counted from the arrival: a bill ticked "Due date agreed otherwise", terms that
count from the document date, returns, opening bills, and bills begun before the update.

Written with AI assistance (Claude Code).
"""
from contextlib import contextmanager

import frappe
from frappe.utils import cint, flt, getdate

from erpnext_drive_integrations.purchase_dates import rules, service


def arrival(doc):
    """The day that counts for this bill, or None: of the receipts its lines name; for a line made from an order, of the loads it covers."""
    rows = doc.get('items') or []
    named = {row.purchase_receipt for row in rows if row.get('purchase_receipt')}
    found = frappe.get_all('Purchase Receipt', filters={'name': ['in', list(named)], 'docstatus': 1, 'is_return': 0}, pluck='posting_date') if named else []
    ordered = {}
    for row in rows:
        if row.get('po_detail') and not row.get('purchase_receipt'):
            ordered[row.po_detail] = ordered.get(row.po_detail, 0) + flt(row.get('qty')) * (flt(row.get('conversion_factor')) or 1)
    for line, wanted in ordered.items():
        found += _loads_covered(doc, line, wanted)
    return rules.counted_arrival([getdate(day) for day in found]) or rules.without_receipt()


def _loads_covered(doc, line, wanted):
    lines = frappe.get_all('Purchase Receipt Item', filters={'purchase_order_item': line, 'docstatus': 1}, fields=['name', 'parent', 'stock_qty'])
    days = {each.name: each for each in frappe.get_all('Purchase Receipt', filters={'name': ['in', [row.parent for row in lines]], 'docstatus': 1, 'is_return': 0},
                                                       fields=['name', 'posting_date', 'creation'])} if lines else {}
    bills = frappe.get_all('Purchase Invoice Item', filters={'po_detail': line, 'docstatus': 1, 'parent': ['!=', doc.get('name') or '']}, fields=['pr_detail', 'stock_qty'])
    by_name = {}
    for each in bills:
        by_name[each.pr_detail or ''] = by_name.get(each.pr_detail or '', 0) + flt(each.stock_qty)
    loads = sorted(((days[row.parent].posting_date, days[row.parent].creation, flt(row.stock_qty) - by_name.get(row.name, 0)) for row in lines if row.parent in days),
                   key=lambda load: load[:2])
    return rules.covered([(load[0], load[2]) for load in loads], by_name.get('', 0), wanted)


def _counts(doc):
    return bool(cint(doc.get('due_from_arrival')) and not cint(doc.get('is_return')) and doc.get('is_opening') != 'Yes')


def _from_document(doc):
    terms = doc.get('payment_terms_template')
    return bool(terms and frappe.get_cached_value('Payment Terms Template', terms, 'counts_from') == rules.DOCUMENT)


def first_save(doc, method=None):
    """A bill begun before the update ends as it began, also its corrected copy."""
    old = service.corrects(doc)
    doc.due_from_arrival = cint(old.get('due_from_arrival')) if old else 1
    if doc.due_from_arrival:
        _not_past_the_gate(doc)


def count(doc, method=None):
    if not doc.is_new() and (before := doc.get_doc_before_save()):
        doc.due_from_arrival = cint(before.get('due_from_arrival'))
        if doc.due_from_arrival:
            _not_past_the_gate(doc)
    doc.arrival_date = day = arrival(doc) if _counts(doc) else None
    if not day or cint(doc.get('due_date_agreed')) or _from_document(doc):
        return
    from erpnext.accounts.party import get_due_date as of_the_vendor
    from erpnext.controllers.accounts_controller import get_discount_date, get_due_date
    terms = doc.get('payment_schedule') or []
    for term in terms:
        if term.get('due_date_based_on'):
            term.due_date = max(getdate(get_due_date(term, day)), day)
            if flt(term.get('discount')) and term.get('discount_validity_based_on'):
                term.discount_date = get_discount_date(term, day)
        elif len(terms) == 1:
            term.due_date = of_the_vendor(day, 'Supplier', doc.supplier, doc.company, None, doc.get('payment_terms_template'))
    _as_dates(doc)
    dates = [term.due_date for term in terms if term.get('due_date')]
    doc.due_date = max(dates) if dates else of_the_vendor(day, 'Supplier', doc.supplier, doc.company, None, doc.get('payment_terms_template'))


def _as_dates(doc):
    """ERPNext compares the days of the instalments as they are: the latest, and two on the same day. What was sent in is text, what was worked out is a
    date, and together the one breaks off and the other goes unseen."""
    for term in doc.get('payment_schedule') or []:
        if term.get('due_date'):
            term.due_date = getdate(term.due_date)


def _not_past_the_gate(doc):
    """A bill that books goods into stock by itself would go round the gate. Not meant: returns, our own companies, what the vendor delivers
    straight to the customer, services, a fixed asset (it is no stock)."""
    if not cint(doc.get('update_stock')) or service.sends_back(doc) or not service.settings()['two_steps'] or service.from_own_company(doc):
        return
    for row in doc.get('items') or []:
        if service.is_stock(row) and not (row.get('po_detail') and frappe.db.get_value('Purchase Order Item', row.po_detail, 'delivered_by_supplier')):
            frappe.throw(rules.GATE_FIRST)


class CountsFromArrival:
    """Mixed into ERPNext's Purchase Invoice (`extend_doctype_class`)."""

    @contextmanager
    def _arrival_as_bill_date(self, wanted=True):
        day = arrival(self) if wanted and _counts(self) and not _from_document(self) else None
        kept = self.bill_date
        if day:
            self.bill_date = day
        try:
            yield
        finally:
            self.bill_date = kept

    def set_payment_schedule(self):
        with self._arrival_as_bill_date(not cint(self.get('due_date_agreed'))):
            super().set_payment_schedule()
        # A bill made from a receipt or an order, before its first save: ERPNext (16.64.2) makes the instalments and does not set the bill's day to the
        # last of them, so the form would show the sum of the terms: 10 and 30 days make 40. At a save ERPNext does both in the right order.
        if _counts(self) and not cint(self.get('due_date_agreed')):
            self.set_due_date()

    def set_due_date(self):
        _as_dates(self)
        super().set_due_date()

    def validate_due_date(self):
        # Agreed otherwise and before the arrival (paid in advance): ERPNext's own rule, which counts from the vendor's date.
        day = arrival(self) if cint(self.get('due_date_agreed')) and self.get('due_date') else None
        with self._arrival_as_bill_date(not (day and getdate(self.due_date) < day)):
            super().validate_due_date()
