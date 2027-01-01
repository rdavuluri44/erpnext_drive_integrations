"""Pay privacy hooks (owner, 1 December 2026, decision 13, and 27 December 2026; custom_hr/pay_privacy.py).

The app's root hooks.py loads this fragment always, also when field attendance (`cloud_features.custom_hr`) is
switched off: pay records stay private whatever features a site runs. It imports nothing.
"""
PAY = "erpnext_drive_integrations.custom_hr.pay_privacy"
# The same list as pay_privacy.PAY_DOCTYPES (a test keeps them equal).
PAY_DOCTYPES = ("Salary Slip", "Salary Structure Assignment", "Additional Salary", "Employee Tax Exemption Declaration",
                "Employee Tax Exemption Proof Submission", "Employee Benefit Application", "Employee Benefit Claim",
                "Employee Benefit Ledger", "Salary Withholding", "Employee Incentive", "Retention Bonus",
                "Leave Encashment", "Employee Promotion", "Employee Other Income", "Payroll Correction",
                "Bank Details Change Request")

permission_query_conditions = {doctype: f"{PAY}.query" for doctype in PAY_DOCTYPES}
has_permission = {doctype: f"{PAY}.has_permission" for doctype in PAY_DOCTYPES}
doc_events = {"DocShare": {"validate": f"{PAY}.share_guard"}, "ToDo": {"validate": f"{PAY}.assignment_guard"},
              "Assignment Rule": {"validate": f"{PAY}.assignment_rule_guard"}}
PROFILE = "hrms.hr.page.employee_profile.employee_profile"
PROMOTION = "hrms.hr.doctype.employee_promotion.employee_promotion"
override_whitelisted_methods = {
    "hrms.payroll.doctype.salary_slip.salary_slip.make_salary_slip_from_timesheet": f"{PAY}.make_salary_slip_from_timesheet",
    **{f"{PROMOTION}.{call}": f"{PAY}.{call}" for call in ("get_current_salary", "get_revised_salary_details", "calculate_revised_base")},
    # Frappe HR's Employee Profile page: every call that answers its private part, and the bank number
    **{f"{PROFILE}.{call}": f"{PAY}.{call}" for call in ("get_profile", "get_bank_number", "save_details",
                                                         "upload_document", "review_document", "request_document",
                                                         "remove_document", "review_request")},
    "frappe.desk.notifications.get_open_count": f"{PAY}.get_open_count"}
after_migrate = [f"{PAY}.setup"]
