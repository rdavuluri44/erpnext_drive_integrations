app_name = "custom_hr"
app_title = "Field Attendance"
app_publisher = "Cloud"
app_description = "Supervisor attendance, assignments and approval"
app_email = "postmaster@example.com"
app_license = "MIT"
required_apps = ["erpnext", "hrms"]
before_install = "erpnext_drive_integrations.custom_hr.setup.roles"
after_install = "erpnext_drive_integrations.custom_hr.setup.install"
after_migrate = "erpnext_drive_integrations.custom_hr.setup.install"
after_request = ["erpnext_drive_integrations.custom_hr.web.after_request",
                 # P396: the person's access number, for the app's call that asked for it
                 "erpnext_drive_integrations.custom_hr.access_number.after_request"]
app_include_js = ["/assets/erpnext_drive_integrations/custom_hr/launcher.js?v=013",
                  # P183: the Desk's "Sent to your phone" panel
                  "/assets/erpnext_drive_integrations/custom_hr/phone-request-20261205.js?v=1"]
web_include_js = ["/assets/erpnext_drive_integrations/custom_hr/launcher.js?v=013"]
boot_session = "erpnext_drive_integrations.custom_hr.web.boot_session"
doc_events = {
    "Employee": {"validate": ["erpnext_drive_integrations.custom_hr.guards.validate_employee", "erpnext_drive_integrations.custom_hr.hr_writes.one_number_one_person", "erpnext_drive_integrations.custom_hr.hr_writes.tell_contact_changed", "erpnext_drive_integrations.custom_hr.hr_writes.stamp_link"], "after_insert": "erpnext_drive_integrations.custom_hr.guards.after_employee_insert", "on_update": ["erpnext_drive_integrations.custom_hr.guards.on_employee_update", "erpnext_drive_integrations.custom_hr.face_service.on_employee_update", "erpnext_drive_integrations.custom_hr.approver_role.changed"], "on_trash": "erpnext_drive_integrations.custom_hr.face_service.on_employee_trash"},
    "User": {"before_rename": "erpnext_drive_integrations.custom_hr.hr_writes.trusted_rename", "validate": "erpnext_drive_integrations.custom_hr.guards.validate_user", "on_trash": ["erpnext_drive_integrations.custom_hr.guards.validate_user", "erpnext_drive_integrations.custom_hr.hr_writes.trusted_rename", "erpnext_drive_integrations.custom_hr.approver_role.changed"], "on_update": "erpnext_drive_integrations.custom_hr.approver_role.changed"},
    # P291: the approver's role follows who is an approver on record (custom_hr/approver_role.py); a Department's
    # Department Approver rows are saved with it.
    "Department": {"on_update": "erpnext_drive_integrations.custom_hr.approver_role.changed", "on_trash": "erpnext_drive_integrations.custom_hr.approver_role.changed"},
    "File": {"validate": "erpnext_drive_integrations.custom_hr.guards.protect_file", "on_trash": "erpnext_drive_integrations.custom_hr.guards.protect_file"},
    "Employee Checkin": {"validate": "erpnext_drive_integrations.custom_hr.guards.block_frappe_hr_checkin"},
    "Attendance": {"before_validate": "erpnext_drive_integrations.custom_hr.guards.before_validate_attendance", "before_cancel": "erpnext_drive_integrations.custom_hr.guards.before_cancel_attendance", "validate": "erpnext_drive_integrations.custom_hr.guards.validate_attendance", "before_submit": "erpnext_drive_integrations.custom_hr.guards.before_submit_attendance", "on_submit": ["erpnext_drive_integrations.custom_hr.guards.before_submit_attendance", "erpnext_drive_integrations.custom_hr.attendance_closing.day_changed"], "on_cancel": "erpnext_drive_integrations.custom_hr.attendance_closing.day_changed", "before_change": "erpnext_drive_integrations.custom_hr.guards.before_change_attendance"},
    # P174: work from home is asked and decided with Frappe HR's leave application; never for a supervisor; a
    # supervisor's work on a day of approved leave is flagged and the project manager told.
    "Leave Allocation": {"before_insert": ["erpnext_drive_integrations.custom_hr.hr_writes.carry_second_mark", "erpnext_drive_integrations.custom_hr.hr_writes.assignment_links"], "validate": ["erpnext_drive_integrations.custom_hr.hr_writes.keep_second_mark", "erpnext_drive_integrations.custom_hr.hr_writes.assignment_links"], "before_submit": "erpnext_drive_integrations.custom_hr.hr_writes.second_approver_only", "on_submit": "erpnext_drive_integrations.custom_hr.hr_writes.submitted"},
    "Leave Policy Assignment": {"validate": "erpnext_drive_integrations.custom_hr.hr_writes.assignment_draft", "before_submit": "erpnext_drive_integrations.custom_hr.hr_writes.assignment_rule", "on_submit": "erpnext_drive_integrations.custom_hr.hr_writes.assignment_done"},
    "Leave Ledger Entry": {"before_insert": "erpnext_drive_integrations.custom_hr.hr_writes.ledger_rule", "after_insert": "erpnext_drive_integrations.custom_hr.hr_writes.refresh_pending"},
    "Leave Application": {"validate": ["erpnext_drive_integrations.custom_hr.work_from_home.validate_leave", "erpnext_drive_integrations.custom_hr.hr_writes.maker_never_approves", "erpnext_drive_integrations.custom_hr.hr_writes.not_their_approver"], "before_submit": ["erpnext_drive_integrations.custom_hr.work_from_home.before_submit_leave", "erpnext_drive_integrations.custom_hr.hr_writes.maker_never_approves"], "on_submit": "erpnext_drive_integrations.custom_hr.work_from_home.on_submit_leave", "before_cancel": "erpnext_drive_integrations.custom_hr.hr_requests.cancelled_as_stored", "on_cancel": ["erpnext_drive_integrations.custom_hr.work_from_home.on_cancel_leave", "erpnext_drive_integrations.custom_hr.attendance_closing.day_changed"]},
    "Attendance Request": {"before_insert": "erpnext_drive_integrations.custom_hr.hr_requests.maker_has_employee", "before_cancel": ["erpnext_drive_integrations.custom_hr.hr_requests.decider_only_cancels", "erpnext_drive_integrations.custom_hr.approver_role.cancel_own_attendance"], "before_discard": "erpnext_drive_integrations.custom_hr.hr_requests.decider_only_discards", "on_discard": "erpnext_drive_integrations.custom_hr.hr_requests.logged_discard", "on_trash": "erpnext_drive_integrations.custom_hr.hr_requests.never_deleted", "before_validate": "erpnext_drive_integrations.custom_hr.hr_requests.shift_sent", "validate": ["erpnext_drive_integrations.custom_hr.work_from_home.validate_attendance_request", "erpnext_drive_integrations.custom_hr.hr_requests.owner_only_edits", "erpnext_drive_integrations.custom_hr.hr_requests.mark_kept"], "before_submit": ["erpnext_drive_integrations.custom_hr.hr_requests.maker_never_submits", "erpnext_drive_integrations.custom_hr.hr_requests.submit_rules"]},
    # Q6 on #383: a request HR made on the phone for someone is never submitted by its maker, on the Desk either.
    "Compensatory Leave Request": {"before_insert": "erpnext_drive_integrations.custom_hr.hr_requests.maker_has_employee", "before_cancel": "erpnext_drive_integrations.custom_hr.hr_requests.decider_only_cancels", "before_discard": "erpnext_drive_integrations.custom_hr.hr_requests.decider_only_discards", "on_discard": "erpnext_drive_integrations.custom_hr.hr_requests.logged_discard", "on_trash": "erpnext_drive_integrations.custom_hr.hr_requests.never_deleted", "validate": ["erpnext_drive_integrations.custom_hr.hr_requests.owner_only_edits", "erpnext_drive_integrations.custom_hr.hr_requests.mark_kept"], "before_submit": ["erpnext_drive_integrations.custom_hr.hr_requests.maker_never_submits", "erpnext_drive_integrations.custom_hr.hr_requests.submit_rules", "erpnext_drive_integrations.custom_hr.hr_writes.comp_off_starts"], "on_submit": "erpnext_drive_integrations.custom_hr.hr_writes.comp_off_done"},
    "Shift Assignment": {"validate": ["erpnext_drive_integrations.custom_hr.hr_requests.owner_only_edits", "erpnext_drive_integrations.custom_hr.hr_requests.mark_kept"], "before_submit": "erpnext_drive_integrations.custom_hr.hr_requests.maker_never_submits"},
    "Field Attendance Entry": {"before_insert": "erpnext_drive_integrations.custom_hr.work_from_home.flag_entry", "after_insert": "erpnext_drive_integrations.custom_hr.work_from_home.tell_project_managers"},
    # P290: a waiting first face's alert follows who may decide it (a move of the worker, a project manager joining or leaving).
    "Field Worker Assignment": {"after_insert": "erpnext_drive_integrations.custom_hr.face_service.on_assignment_change", "on_update": "erpnext_drive_integrations.custom_hr.face_service.on_assignment_change", "after_delete": "erpnext_drive_integrations.custom_hr.face_service.on_assignment_change"},
    "Field Site": {"on_update": "erpnext_drive_integrations.custom_hr.face_service.on_site_update"},
}
# P325: the other half of a submitted Half Day; HRMS's tool writes it past every document hook. HRMS's own test module
# imports the function, so a request can name it there too.
override_whitelisted_methods = {f"hrms.hr.doctype.employee_attendance_tool.{module}.mark_employee_attendance":
                                "erpnext_drive_integrations.custom_hr.guards.mark_employee_attendance"
                                for module in ("employee_attendance_tool", "test_employee_attendance_tool")}
permission_query_conditions = {
    "Field Attendance Entry": "erpnext_drive_integrations.custom_hr.permissions.entry_query",
    "Field Worker Assignment": "erpnext_drive_integrations.custom_hr.permissions.assignment_query",
    "Field Shift Allocation": "erpnext_drive_integrations.custom_hr.permissions.allocation_query",
    "Field Assignment Event": "erpnext_drive_integrations.custom_hr.permissions.event_query",
    "Field Site": "erpnext_drive_integrations.custom_hr.permissions.site_query",
    "Field Face Capture": "erpnext_drive_integrations.custom_hr.permissions.face_capture_query",
    # P156: only the roles that review attendance exceptions see them
    "Field Attendance Exception": "erpnext_drive_integrations.custom_hr.attendance_exception.query",
    # P416: HR and the project managers of the site
    "Field Missing Attendance": "erpnext_drive_integrations.custom_hr.attendance_closing.query",
    "Field Day Closing": "erpnext_drive_integrations.custom_hr.attendance_closing.closing_query",
    # P159: a project manager or HR Exec sees their sites' team requests
    "Field Team Request": "erpnext_drive_integrations.custom_hr.teams.request_query",
    # P291: a holder of the role Request Approver without HR sees only their own people's and their own requests
    "Compensatory Leave Request": "erpnext_drive_integrations.custom_hr.approver_role.comp_off_query",
    "Attendance Request": "erpnext_drive_integrations.custom_hr.approver_role.attendance_request_query",
}
has_permission = {doctype: "erpnext_drive_integrations.custom_hr.permissions.has_permission" for doctype in [
    "Field Attendance Entry", "Field Worker Assignment", "Field Shift Allocation", "Field Assignment Event", "Field Site", "Field Face Capture"
]}
has_permission["Field Attendance Exception"] = "erpnext_drive_integrations.custom_hr.attendance_exception.has_permission"
has_permission.update(dict.fromkeys(("Field Missing Attendance", "Field Day Closing"),  # P416
                                    "erpnext_drive_integrations.custom_hr.attendance_closing.has_permission"))
has_permission["Field Team Request"] = "erpnext_drive_integrations.custom_hr.teams.request_permission"
has_permission.update(dict.fromkeys(("Compensatory Leave Request", "Attendance Request"),  # P291
                                    "erpnext_drive_integrations.custom_hr.approver_role.has_permission"))
# Pay records (decisions 13 and 26) are in pay_hooks.py, which the root hooks.py loads always.
website_route_rules = [{"from_route": "/field-team", "to_route": "field_team"},
                       {"from_route": "/face-trial", "to_route": "face_trial"}]

# Run on the server; no open browser or phone connection is required.
scheduler_events = {"cron": {"* * * * *": ["erpnext_drive_integrations.custom_hr.checkout.close_due_entries"],
                             # P158 6(b): synced captures whose background re-check was lost
                             "*/5 * * * *": ["erpnext_drive_integrations.custom_hr.face_sync.sweep_checking"],
                             # P416: the list of people without attendance, the next morning
                             "*/15 * * * *": ["erpnext_drive_integrations.custom_hr.attendance_closing.run"]},
                    # P141 review: settings written around their pages, told to the admin once
                    "hourly": ["erpnext_drive_integrations.custom_hr.app_settings.check_settings",
                               # P183: approvals started on a computer that waited too long on the phone
                               "erpnext_drive_integrations.custom_hr.phone_requests.expire"],
                    "daily": ["erpnext_drive_integrations.custom_hr.face_queue.purge_rejected",
                              # P291: the approver's role, again in full (a change missed by the background sync)
                              "erpnext_drive_integrations.custom_hr.approver_role.sync",
                              # P421: who is on record under 18 or without a date of birth
                              "erpnext_drive_integrations.custom_hr.age_list.make",
                              "erpnext_drive_integrations.custom_hr.request_log.purge",
                              # P364: changes started on a computer that were never confirmed
                              "erpnext_drive_integrations.custom_hr.computer_changes.purge",
                              # P135: field attendance phones and the offline face rules
                              "erpnext_drive_integrations.custom_hr.face_phone.refresh_revocations",
                              "erpnext_drive_integrations.custom_hr.face_phone.sweep",
                              "erpnext_drive_integrations.custom_hr.face_phone.prune_changes",
                              "erpnext_drive_integrations.custom_hr.face_attempts.purge",
                              # P288: site fence entry and exit times after fence_keep_days
                              "erpnext_drive_integrations.custom_hr.fence_times.purge",
                              # P156: attendance exceptions still open after the set days
                              "erpnext_drive_integrations.custom_hr.attendance_exception.remind"]}
