"""Personal records (owner, 27 December 2026; personal_data.py, personal_roles.py, personal_insights.py): the registrations.

The app's root hooks.py loads this fragment always, whatever features a site switches off, and joins the lists of a record type
that has more than one rule. It imports only another list of names.
"""
from erpnext_drive_integrations.custom_hr.pay_hooks import PAY_DOCTYPES

D = "erpnext_drive_integrations.custom_hr.personal_data."
P = "erpnext_drive_integrations.custom_hr.permissions."
W = "erpnext_drive_integrations.custom_hr.personal_window."
M = "erpnext_drive_integrations.custom_hr.personal_people."
X = "erpnext_drive_integrations.custom_hr.personal_doors."
T = "erpnext_drive_integrations.custom_hr.personal_templates."
R = "erpnext_drive_integrations.custom_hr.record_maker."
# Copies and logs about other records (the same names as personal_data.KEPT; a test keeps them equal).
KEPT = ("Version", "Deleted Document", "Comment", "Communication", "Email Queue", "Data Import", "Activity Log",
        "Document Share Key", "Error Log", "Submission Queue", "Integration Request", "Milestone", "View Log", "Prepared Report")
# Our own records with a face, a score or a place, or with what somebody did on a day away, that had no rule of their own.
FACES = ("Field Face Enrolment", "Field Face Attempt", "Field Face Change", "Field Face Reregistration", "Biometric Consent", "Blocked Face",
         "Field Fence Event", "Presence Incident")

TYPES = ("Additional Salary", "Appointment Letter", "Appraisal", "Arrear", "Attendance", "Attendance Request",
         "Bank Details Change Request", "Compensatory Leave Request", "Employee", "Employee Advance",
         "Employee Benefit Application", "Employee Benefit Claim", "Employee Benefit Ledger", "Employee Checkin",
         "Employee Grievance", "Employee Incentive", "Employee Onboarding", "Employee Other Income", "Employee Performance Feedback",
         "Employee Promotion", "Employee Referral", "Employee Separation", "Employee Skill Map",
         "Employee Tax Exemption Declaration", "Employee Tax Exemption Proof Submission", "Employee Transfer",
         "Exit Interview", "Expense Claim", "Form 16", "Full and Final Statement", "Goal", "Gratuity", "Interview", "Interview Feedback",
         "Job Applicant", "Job Offer", "Leave Adjustment", "Leave Allocation", "Leave Application", "Leave Encashment", "Leave Ledger Entry",
         "Leave Policy Assignment",
         "Overtime Slip", "Payroll Correction", "Payroll Entry", "Retention Bonus", "Salary Slip",
         "Salary Structure Assignment", "Salary Withholding", "Shift Assignment", "Shift Request", "Shift Schedule Assignment",
         "TDS Challan", "TDS Return", "Training Feedback", "Travel Request")
# The other side may be an employee (the same names as personal_rules.OF_A_PARTY).
PARTIES = ("Bank Account", "Bank Transaction", "Contract", "Subscription")

# Those whose rows personal_people.py keeps by person (the same names as its TYPES); pay records have their own rule (pay_hooks).
WORK = ("Driver", "Activity Cost", "Timesheet")   # the same names as personal_rules.WORK
BY_PERSON = tuple(each for each in TYPES if each != "Employee" and each not in PAY_DOCTYPES) + WORK


def _on(handler, *events):
    return {event: handler for event in events}


joined_query_conditions = {**dict.fromkeys(KEPT, D + "kept_query"), **dict.fromkeys(FACES, P + "record_query"), "File": D + "file_query",
                           **dict.fromkeys(BY_PERSON, M + "query"), **dict.fromkeys(PARTIES, M + "party_query")}

joined_has_permission = {**dict.fromkeys(KEPT, D + "kept_permission"), **dict.fromkeys(FACES, P + "record_permission"),
                         "File": D + "file_permission", **dict.fromkeys(BY_PERSON, M + "has_permission"),
                         **dict.fromkeys(PARTIES, M + "party_permission"),
                         "*": R + "may"}   # who made a record is never written again; Frappe asks "*" before the record type's own rules
extend_doctype_class = {"File": D + "FileGuard", "Employee": D + "OwnRecord", "User": D + "OwnRecord", "Report": M + "ReportGuard",
                        "Document Naming Settings": X + "NamingPreview", "Notification": X + "NotificationPreview", "Webhook": X + "WebhookPreview",
                        "Audit Trail": X + "Comparison", "RQ Job": X + "Jobs"}
doc_events = {"*": _on(R + "keep", "before_validate", "before_cancel", "before_update_after_submit"),
              **{kind: _on(D + "guard_about", "validate") for kind in ("Notification", "Webhook", "Print Format", "Auto Email Report", "Auto Repeat",
                                                                    "Web Form", "Assignment Rule", "Milestone Tracker")},
              **{kind: _on(D + "guard_script", "validate") for kind in ("Client Script", "Custom HTML Block")},
              # Every personal type and Employee (the same names as personal_rules; a test keeps them equal).
              **{each: {"before_insert": W + "guard_new_site", "validate": W + "guard_import"} for each in (*TYPES, *WORK)},
              "Document Naming Rule": _on(X + "guard_naming_rule", "validate", "on_trash"), "Workflow": _on(X + "guard_workflow", "validate"),
              "Personal Data Download Request": _on(X + "guard_download", "before_insert"),
              "Data Import": {"before_insert": W + "guard_new_site"}}
auth_hooks = [T + "install", W + "before_work", D + "watch_forms"]
before_job = [T + "before_job", W + "before_job"]
after_migrate = [D + "setup", W + "setup", T + "remember", X + "forget_charts", X + "tell_stored"]
scheduler_events = {"cron": {"*/10 * * * *": [W + "tick"]}}
admin_record_window = [W + "window_of"]
override_whitelisted_methods = {"frappe.core.doctype.data_import.data_import.download_template": W + "download_template",
                                "frappe.desk.form.utils.get_next": X + "next_record",
                                "frappe.desk.doctype.dashboard_chart.dashboard_chart.get": X + "chart"}
