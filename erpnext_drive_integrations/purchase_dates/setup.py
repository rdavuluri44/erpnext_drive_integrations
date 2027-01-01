"""The fields of P418 on ERPNext's own forms, after every migrate; safe to run again."""
import frappe

from erpnext_drive_integrations.migrate_steps import own_fields
from erpnext_drive_integrations.purchase_dates import rules

OURS = {'read_only': 1, 'no_copy': 1}
FIELDS = {
    'Purchase Receipt': [
        {'fieldname': 'purchase_document_date', 'label': 'Document Date', 'fieldtype': 'Date', 'insert_after': 'supplier_delivery_note'},
        {'fieldname': 'purchase_stage', 'label': 'Stage', 'fieldtype': 'Data', 'insert_after': 'purchase_document_date', 'in_list_view': 1,
         'in_standard_filter': 1, **OURS},
        {'fieldname': 'two_step_rule', 'label': 'Entered at the gate, accepted after the check', 'fieldtype': 'Check', 'insert_after': 'purchase_stage', 'hidden': 1, **OURS},
        {'fieldname': 'gate_section', 'label': 'At the gate', 'fieldtype': 'Section Break', 'insert_after': 'return_against',
         'depends_on': 'eval:!doc.is_return'},
        {'fieldname': 'gate_pass_no', 'label': 'Gate Pass', 'fieldtype': 'Data', 'insert_after': 'gate_section'},
        {'fieldname': 'weighbridge_slip', 'label': 'Weighbridge Slip', 'fieldtype': 'Data', 'insert_after': 'gate_pass_no'},
        {'fieldname': 'gate_column', 'fieldtype': 'Column Break', 'insert_after': 'weighbridge_slip'},
        {'fieldname': 'gate_gross_weight', 'label': 'Full Weight (kg)', 'fieldtype': 'Float', 'insert_after': 'gate_column', 'non_negative': 1},
        {'fieldname': 'gate_tare_weight', 'label': 'Empty Weight (kg)', 'fieldtype': 'Float', 'insert_after': 'gate_gross_weight', 'non_negative': 1},
        {'fieldname': 'gate_net_weight', 'label': 'Net Weight (kg)', 'fieldtype': 'Float', 'insert_after': 'gate_tare_weight', 'read_only': 1},
        {'fieldname': 'entered_on', 'label': 'Entered On', 'fieldtype': 'Datetime', 'insert_after': 'gate_net_weight', **OURS},
        {'fieldname': 'entered_by', 'label': 'Entered By', 'fieldtype': 'Link', 'options': 'User', 'insert_after': 'entered_on', **OURS},
        {'fieldname': 'accepted_on', 'label': 'Accepted On', 'fieldtype': 'Datetime', 'insert_after': 'entered_by', **OURS},
        {'fieldname': 'accepted_by', 'label': 'Accepted By', 'fieldtype': 'Link', 'options': 'User', 'insert_after': 'accepted_on', **OURS},
        {'fieldname': 'gate_reason', 'label': 'Reason for the correction', 'fieldtype': 'Small Text', 'insert_after': 'accepted_by', 'no_copy': 1,
         'depends_on': 'eval:doc.docstatus == 0 && (doc.purchase_stage || doc.amended_from)'},
        {'fieldname': 'gate_corrections', 'label': 'Corrections', 'fieldtype': 'Small Text', 'insert_after': 'gate_reason', 'depends_on': 'gate_corrections', **OURS},
    ],
    'Purchase Invoice': [
        {'fieldname': 'arrival_date', 'label': 'Arrival Date', 'fieldtype': 'Date', 'insert_after': 'bill_date', 'depends_on': 'arrival_date', **OURS},
        {'fieldname': 'due_date_agreed', 'label': 'Due date agreed otherwise', 'fieldtype': 'Check', 'insert_after': 'due_date'},
        {'fieldname': 'due_from_arrival', 'label': 'Due date counts from the arrival', 'fieldtype': 'Check', 'insert_after': 'arrival_date', 'hidden': 1, **OURS},
    ],
    'Payment Terms Template': [
        {'fieldname': 'counts_from', 'label': 'For purchases, count from', 'fieldtype': 'Select', 'options': '\n'.join(rules.COUNTS_FROM),
         'default': rules.ARRIVAL, 'insert_after': 'template_name'},
    ],
    'Warehouse': [
        {'fieldname': 'no_gate', 'label': 'No gate pass here', 'fieldtype': 'Check', 'insert_after': 'is_rejected_warehouse'},
        {'fieldname': 'no_weighbridge', 'label': 'No weighbridge here', 'fieldtype': 'Check', 'insert_after': 'no_gate'},
    ],
}
# ERPNext's "Date" of a receipt is the day that counts in the books: the arrival. It can be typed from the start.
CHANGED = (('Purchase Receipt', 'posting_date', 'label', 'Arrival Date', 'Data'),
           ('Purchase Receipt', 'set_posting_time', 'default', '1', 'Text'),
           ('Purchase Invoice', 'due_date', 'read_only_depends_on', 'eval:doc.arrival_date && !doc.due_date_agreed', 'Code'))


def setup():
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    own_fields(FIELDS)
    for doctype, field, what, value, kind in CHANGED:
        if frappe.db.get_value('Property Setter', {'doc_type': doctype, 'field_name': field, 'property': what}, 'value') != value:
            make_property_setter(doctype, field, what, value, kind, validate_fields_for_doctype=False)
