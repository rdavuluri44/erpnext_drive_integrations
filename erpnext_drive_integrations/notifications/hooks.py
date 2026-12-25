"""Notification service (P108) hook fragment (feature switch `notifications` in cloud_features)."""
_events = "erpnext_drive_integrations.notifications.events."
_service = "erpnext_drive_integrations.notifications.service."
_approvals = "erpnext_drive_integrations.notifications.approvals."
_setup = "erpnext_drive_integrations.notifications.setup."
doc_events = {
    "Notification Log": {"after_insert": _events + "on_notification"},
    "Workflow Action": {"after_insert": _events + "on_workflow_action"},
    "User": {"on_update": _events + "on_user_update"},
    "*": {"on_update": _events + "on_document_update", "on_trash": _events + "on_document_trash",
          # Nobody approves their own document (owner, 1 December 2026), however its state is moved (P118).
          **{event: _approvals + "guard_own_approval" for event in (
              "validate", "before_update_after_submit", "before_cancel")},
          # The Bank Reconciliation Tool's entries stay drafts for their approval (owner, 1 December 2026).
          "before_submit": [_approvals + "guard_own_approval",
                            "erpnext_drive_integrations.notifications.entry_points.hold_submit",
                            "erpnext_drive_integrations.notifications.entry_points.refuse_import_submit"]},
    "HR Settings": {"validate": _setup + "keep_self_approval_blocks"},
    "Data Import": {"validate": "erpnext_drive_integrations.notifications.entry_points.check_data_import"},
    "Workflow": {"validate": _setup + "check_marks"},
}
# A document under a workflow is submitted or cancelled through it: checked where the person's own request names it
# (P118), never on the saves the system makes inside that request.
_entry = "erpnext_drive_integrations.notifications.entry_points."
_bank = "erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool."
override_whitelisted_methods = {
    # P325: a notification read in Frappe's own bell is read in the Inbox too, and not mailed after 4 hours
    "frappe.desk.doctype.notification_log.notification_log.mark_as_read": _entry + "bell_mark_as_read",
    "frappe.desk.doctype.notification_log.notification_log.mark_all_as_read": _entry + "bell_mark_all_as_read",
    "frappe.client.insert": _entry + "client_insert",
    "frappe.client.insert_many": _entry + "client_insert_many",
    "frappe.client.save": _entry + "client_save",
    "frappe.client.submit": _entry + "client_submit",
    "frappe.client.cancel": _entry + "client_cancel",
    "frappe.client.set_value": _entry + "client_set_value",
    "frappe.client.bulk_update": _entry + "client_bulk_update",
    "frappe.desk.form.save.savedocs": _entry + "form_savedocs",
    "frappe.desk.form.save.cancel": _entry + "form_cancel",
    "frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs": _entry + "bulk_submit_cancel_or_update",
    "run_doc_method": _entry + "run_doc_method",
    "runserverobj": _entry + "run_doc_method",
    "frappe.handler.run_doc_method": _entry + "run_doc_method",
    "frappe.desk.form.linked_with.cancel_all_linked_docs": _entry + "cancel_all_linked_docs",
    "frappe.core.doctype.data_import.data_import.form_start_import": _entry + "data_import_start",
    # Calls that make and submit a document for the person: for a document type under a workflow, made as drafts.
    **{_bank + name: _entry + ours for name, ours in (
        ("create_journal_entry_bts", "bank_journal_entry"),
        ("create_payment_entry_bts", "bank_payment_entry"),
        ("create_internal_transfer", "bank_internal_transfer"),
        ("create_bulk_internal_transfer", "bank_bulk_internal_transfer"),
        ("create_bank_entry_and_reconcile", "bank_entry_and_reconcile"),
        ("create_bulk_bank_entry_and_reconcile", "bank_bulk_entry_and_reconcile"),
        ("create_payment_entry_and_reconcile", "bank_payment_entry_and_reconcile"),
        ("create_bulk_payment_entry_and_reconcile", "bank_bulk_payment_entry_and_reconcile"))},
    "erpnext.accounts.doctype.payment_request.payment_request.make_payment_request": _entry + "payment_request",
    "erpnext.selling.doctype.sales_order.sales_order.make_raw_material_request": _entry + "raw_material_request",
    "erpnext.stock.doctype.stock_entry.stock_entry_utils.make_stock_entry": _entry + "stock_entry",
    "erpnext.buying.doctype.purchase_order.purchase_order.make_subcontracting_order": _entry + "subcontracting_order",
    "erpnext.assets.doctype.asset.asset.transfer_asset": _entry + "asset_transfer",
    "erpnext.projects.doctype.project.costing.project_budgets.create_project_budget": _entry + "project_budget",
    "erpnext.selling.doctype.proforma_invoice.proforma_invoice.make_proforma_invoice": _entry + "proforma_invoice",
    "erpnext.stock.doctype.batch.batch.split_batch": _entry + "split_batch",
}
# After Frappe has signed the caller in (token, API key, cookie): the REST routes.
auth_hooks = [_entry + "check_rest"]
# The marks on workflow transitions, and HRMS's own blocks on approving one's own leave and expense claims (P118).
after_migrate = "erpnext_drive_integrations.notifications.setup.install"
scheduler_events = {"hourly": [_service + "remind", _service + "mail_notices"], "daily": [_service + "purge"],
                    # P299: a decision or work whose send job was lost is queued again
                    "cron": {"* * * * *": [_service + "sweep"]}}
