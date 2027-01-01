"""The goods receipt in two steps (P418), with ERPNext's own parts.

1. At the gate the Purchase Receipt is saved: the day of arrival, the gate pass, the weight. It stays a draft, and a draft is no stock.
2. After the check it is submitted: the accepted part is stock, the rejected part is in ERPNext's rejected warehouse.

Two marks, both written here only. `two_step_rule`, at the first save: this receipt was begun under the rule. One from before the update, or from a time when
the setting was off, hasn't got it and ends as it began. `purchase_stage`: goods have come in through the gate. Whether there are goods is asked at every save,
because a receipt can begin with a service or as a return; once there is a stage, it stays.

Written with AI assistance (Claude Code).
"""
import frappe
from frappe.utils import cint, flt, getdate, now_datetime, nowdate

from erpnext_drive_integrations.purchase_dates import rules, service

OURS = ('two_step_rule', 'purchase_stage', 'entered_on', 'entered_by', 'accepted_on', 'accepted_by', 'gate_corrections')


def _brings_goods(doc):
    """Not for a return, between our own companies, or for services only. What ERPNext makes out of a Subcontracting Receipt holds services only."""
    return not service.sends_back(doc) and not service.from_own_company(doc) and any(service.is_goods(row) for row in doc.get('items') or [])


def first_entry(doc, method=None):
    for field in OURS:
        doc.set(field, None)
    old = service.corrects(doc)
    doc.two_step_rule = cint(old.get('two_step_rule')) if old else int(service.settings()['two_steps'])
    # A corrected copy: the days of the first paper count.
    doc.entered_on, doc.entered_by = (old.get('entered_on') or old.creation, old.get('entered_by') or old.owner) if old else (now_datetime(), frappe.session.user)
    if old:
        doc.accepted_on, doc.accepted_by, doc.gate_corrections = old.get('accepted_on'), old.get('accepted_by'), old.get('gate_corrections')


def keep(doc, method=None):
    """At every save until the submit: the arrival is the day in the books, and what was entered at the gate stands."""
    before = None if doc.is_new() else doc.get_doc_before_save()
    if before:
        for field in OURS:   # ours to write: nothing that was sent counts
            doc.set(field, before.get(field))
    if not cint(doc.get('two_step_rule')):
        return
    came_before = bool(before and before.get('purchase_stage'))
    if not came_before:
        if not _brings_goods(doc):
            return
        if not service.may(rules.GATE):
            frappe.throw(rules.NOT_AT_GATE, frappe.PermissionError)
        if cint(doc.docstatus):
            frappe.throw(rules.SAVE_FIRST)
        doc.purchase_stage = rules.WAITING
        if before or service.corrects(doc) and not service.corrects(doc).get('purchase_stage'):
            _goods_come_now(doc)
    doc.set_posting_time = 1    # or ERPNext puts today's date at every save
    doc.posting_date = doc.posting_date or nowdate()
    if getdate(doc.posting_date) > getdate(nowdate()):
        frappe.throw(rules.IN_FUTURE)
    first = before if came_before else None if before else service.corrects(doc)
    if first and first.get('purchase_stage'):
        _correct(first, doc)
    _ask(doc)
    try:
        doc.gate_net_weight = rules.net(doc.get('gate_gross_weight'), doc.get('gate_tare_weight'))
    except ValueError as error:
        frappe.throw(str(error))


def _goods_come_now(doc):
    """The paper was there before its goods: for them this save is the first entry, also for the days for a late paper."""
    doc.entered_on, doc.entered_by = now_datetime(), frappe.session.user
    doc.accepted_on = doc.accepted_by = None
    _tell_the_closing('count_as_new', doc)


def _tell_the_closing(what, doc):
    """The limit for old days is the day closing's (P417). It is asked only when it is in this version."""
    try:
        from erpnext_drive_integrations.day_closing import service as closing
    except ImportError:
        return
    getattr(closing, what)(doc)


def _correct(first, doc):
    """A wrong gate entry, put right by a named role with a reason, also after the days for a late paper. Who, when, what and why stay on the receipt."""
    changed = [field for field in rules.AT_THE_GATE if _changed(field, first, doc)]
    if not changed:
        return
    if not service.may(rules.CORRECT):
        frappe.throw(rules.STANDS, frappe.PermissionError)
    reason = ' '.join((doc.get('gate_reason') or '').split())
    if not reason:
        frappe.throw(rules.NO_REASON)
    what = '; '.join(f'{rules.AT_THE_GATE[field]}: {first.get(field)} -> {doc.get(field) or "empty"}' for field in changed)
    line = f'{str(now_datetime())[:16]}, {frappe.session.user}: {what}. {reason}'
    doc.gate_corrections, doc.gate_reason = '\n'.join(filter(None, [doc.get('gate_corrections'), line])), None
    if 'posting_date' in changed:
        _tell_the_closing('allow_old_day', doc)


def _ask(doc):
    """At every save, because a line that is weighed can be added later."""
    asked, goods = service.settings(), [row for row in doc.get('items') if service.is_goods(row)]

    def asked_at(row, field):
        return not service.left_out(row.get('warehouse') or doc.get('set_warehouse'), field)
    if asked['gate_pass'] and not (doc.get('gate_pass_no') or '').strip() and any(asked_at(row, 'no_gate') for row in goods):
        frappe.throw(rules.NO_GATE_PASS)
    if asked['weight'] and not flt(doc.get('gate_gross_weight')) and any(service.is_weighed(row) and asked_at(row, 'no_weighbridge') for row in goods):
        frappe.throw(rules.NO_WEIGHT)


def _changed(field, first, doc):
    """What was left empty at the gate may be filled in later."""
    was, now = first.get(field), doc.get(field)
    if field == 'posting_date':
        return getdate(was) != getdate(now)
    if field.endswith('weight'):
        return bool(flt(was)) and flt(was) != flt(now)
    return bool((was or '').strip()) and (was or '').strip() != (now or '').strip()


def accept(doc, method=None):
    """The submit. How long the check took is never a reason to refuse: the days for a late paper count to the first save only."""
    if not doc.get('purchase_stage'):
        return
    if not service.may(rules.ACCEPT):
        frappe.throw(rules.NOT_ACCEPT, frappe.PermissionError)
    doc.purchase_stage = rules.stage([(row.get('qty'), row.get('rejected_qty')) for row in doc.get('items')])
    if not doc.get('accepted_on'):
        doc.accepted_on, doc.accepted_by = now_datetime(), frappe.session.user


class SetsRejectedApart:
    """Mixed into ERPNext's Purchase Receipt (`extend_doctype_class`). ERPNext as shipped stops a receipt with a rejected inspection, also when
    nothing of that line is accepted; then the rejected material could never be booked into the rejected warehouse."""

    def validate_qi_rejection(self, row):
        if self.get('purchase_stage') and not flt(row.get('qty')) and flt(row.get('rejected_qty')) > 0:
            return
        super().validate_qi_rejection(row)
