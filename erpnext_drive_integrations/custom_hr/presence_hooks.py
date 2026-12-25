"""Device and presence security hooks (P172; custom_hr/presence.py).

The app's root hooks.py loads this fragment always, whatever features a site switches off: verify, approve and pay
only on the key phone, and the presence rules, are fixed rules in code, not a feature. It imports only frappe (for
the feature switches, as the root hooks.py does).
"""
P = "erpnext_drive_integrations.custom_hr.presence."
S = "erpnext_drive_integrations.custom_hr.send_token."
doc_events = {
    # Every route that saves a document (the Desk, frappe.client, REST v1 and v2, run_doc_method, workflow actions):
    # a workflow state moved by a decision is an approve; a payment document submitted is a pay.
    "*": {"validate": P + "on_save", "before_update_after_submit": P + "on_save", "before_cancel": P + "on_save",
          # on_submit too: a save with ignore_validate skips before_submit (the guard runs once per request)
          "before_submit": P + "on_submit", "on_submit": P + "on_submit"},
    # Work queued for a background job is checked in the request that queues it.
    "Submission Queue": {"before_insert": P + "on_queue"},
    # P217 (third review, 5): a Payment Entry made in this request, for a submit later in the same request.
    "Payment Entry": {"after_insert": P + "note_new_entry"},
    "Auto Repeat": {"validate": P + "on_auto_repeat"},
    "Data Import": {"validate": P + "on_data_import"},
    # The admin's list of promoters exempt from check-in: every change logged and shown to the admin.
    "Promoter Exemption": {"validate": P + "check_exemption", "on_update": P + "exemption_changed",
                           "on_trash": P + "exemption_changed"},
    # BG-1b (owner, 6 December 2026): a disabled user, or an Employee no longer Active, ends their send-only tokens.
    # P241: they, and a person left without an Employee record who is neither HR nor the admin, leave the private network.
    "User": {"on_update": S + "user_changed"},
    "Employee": {"on_update": S + "employee_changed", "after_delete": S + "employee_deleted"},
}
# AP3 (owner, 2 December 2026): the day's Apple-sign-in approvals to the owner, every day.
# BG-1b: send-only tokens past their time are marked ended (a use is refused at its expiry anyway).
# BG-S9: a silent key phone with a live send-only token is woken once to send what it holds.
scheduler_events = {"daily": [P + "apple_daily_digest"], "hourly": [S + "expire_job"],
                    "cron": {"*/15 * * * *": [S + "wake_job"]}}
# After Frappe has signed the caller in: first a send-only token (BG-1b: the request runs as its person for the few
# calls it covers, and anything else carrying it is refused), then a suspended person, and a second device's idle
# time, cap and network rule.
auth_hooks = [S + "authenticate", P + "check_request"]
override_whitelisted_methods = {
    "frappe.model.workflow.bulk_workflow_approval": P + "bulk_workflow_approval",
    # The payment apps' own paying calls.
    "payment_integration_utils.payment_integration_utils.server_overrides.doctype.payment_entry.bulk_pay_and_submit":
        P + "pay_bulk_pay_and_submit",
    "razorpayx_integration.razorpayx_integration.server_overrides.doctype.payment_entry.make_payout_with_razorpayx":
        P + "pay_make_payout_with_razorpayx",
}
# P118's entry points (notifications) check the routes that queue work; when that feature is switched off, these stand
# in for them, so the device and presence rules never depend on a feature switch.
import frappe as _frappe  # noqa: E402
if ((_frappe.conf.get("cloud_features") or {}).get("notifications", True)) is False:
    override_whitelisted_methods.update({
        "frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs": P + "bulk_submit_cancel_or_update",
        "run_doc_method": P + "run_doc_method", "runserverobj": P + "run_doc_method",
        "frappe.handler.run_doc_method": P + "run_doc_method",
        "frappe.desk.form.save.savedocs": P + "savedocs",
        "frappe.core.doctype.data_import.data_import.form_start_import": P + "data_import_start",
    })
