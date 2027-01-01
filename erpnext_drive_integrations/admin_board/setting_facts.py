"""What the settings pages themselves do not say about a setting: its topic on the admin console, when a new value
starts to count, and an example. Values, defaults, ranges, sentences and owner-only come from the settings themselves
(`admin_phone.pages`), never from here. tests/test_admin_console_settings.py fails when a setting has no topic, or when a
key here no longer exists.

`applies` is only what the code that uses the setting shows. Every setting has one today; a new setting in no list below
has none (None), and the page then says that it does not know when a new value starts to count.
"""

NOW, NEXT_CHECKIN, NEXT_SYNC, STRICTER = 'now', 'next_checkin', 'next_sync', 'stricter_of_both'
NEW_ONES, SERVER_NOW = 'new_ones', 'server_now_phone_later'
WAITS_FINISH, RETRY_WAITS, NEW_CAPTURES, RECEIVER = 'waits_finish', 'retry_waits', 'new_captures', 'receiver_later'
NEXT_LIST, NO_EFFECT = 'next_mailbox_list', 'no_effect'
COMPANY = 'company'  # every page is one record for the whole site; none has a value per site or per role

TOPICS = (
    ('security', 'Security and locking'), ('checkins', 'Check-ins and GPS'), ('attendance', 'Attendance and shifts'),
    ('approvals', 'Approvals and leave'), ('faces', 'Faces and matching limits'), ('phones', 'Phones and sign-up'),
    ('chat', 'Chat, mail and tasks'), ('alerts', 'Alerts, crashes and updates'),
    ('network', 'Thin clients and private network'), ('display', 'Display and formats'),
)

_BY_TOPIC = {
    'security': {'app': '''lock_away_minutes lock_misses offline_lock_hours own_request_fingerprint key_unused_days
        signout_on_unauthorized_client same_network_rule same_network_check_minutes second_device_idle_minutes
        second_device_max_hours apple_pay_limit apple_signin_approvals decision_signature decision_signature_seconds
        decision_web_view_unsigned send_key_idle_days phone_admin_roles computer_change_minutes computer_change_keep_days
        personal_case_minutes personal_window_days personal_window_most_days full_rights_minutes
        hr_link_trusted_users hr_link_stamp_since'''},
    'checkins': {'app': '''auto_check_out_hours location_max_age_minutes check_in_grace_minutes presence_day_start_hour
        check_in_cue_seconds check_in_offline_allowed fence_times fence_shift_margin_minutes fence_keep_days
        boundary_corner_points boundary_corner_offset_max_m boundary_corner_offset_manual_max_m
        boundary_corner_min_stood drawn_max_area_m2'''},
    'attendance': {'app': '''attendance_unapproved_shown_as hr_attendance_on_phone exception_record_day_on_phone
        late_save_max_days late_signature_kinds send_wake_after_minutes attendance_closing
        attendance_closing_hours attendance_closing_from_hour attendance_closing_head_hour attendance_closing_on_phone
        attendance_closing_hr_until day_closing closing_next_working_day''',
                   'exceptions': 'reminder_days no_location_review_count'},
    'approvals': {'app': '''leave_apply payslips leave_allocation_second_approver_days phone_request_keep_hours
        decision_resend_hours decision_resend_hours_attendance decision_resend_hours_team_marks
        decision_resend_hours_leave decision_resend_hours_tasks decision_resend_hours_machinery_hours
        decision_resend_hours_petty_cash decision_resend_hours_purchases decision_resend_hours_expenses
        decision_resend_hours_store_issues decision_resend_hours_payments pay_resend_after_rollback''',
                  'approvals': '''team_setup_approver team_change_approver away_check_in_approver
        supervisor_review_approver no_location_review_approver'''},
    'faces': {'app': 'face_approve_on_phone own_face_hint face_report_roles',
              'face': '''match_line match_margin resembles_floor reregistration_attempts reregistration_days
        reregistration_min_hours attempt_window_minutes picks_before_block failed_checks_mark_by_hand
        hand_marks_before_reregistration face_count_window_days hand_mark_review_percent days_without_sync_stop
        days_without_contact_wipe attestation_list_max_days adaptive_templates identify_per_hour capture_per_hour
        enrol_per_hour queue_photo_per_hour request_keep_days recheck_tries recheck_stale_minutes report_close_margin'''},
    'phones': {'signup': '''request_expiry_hours invitation_valid_hours requests_per_address_hour requests_per_install_day
        requests_per_person_day status_per_install_hour check_code_tries rekey_match_percent rekey_turn_percent
        rekey_cue_seconds rekey_face_tries_day rekeys_before_hr_alert rekey_window_days rekey_fallback_hours rekey_auto
        rekey_auto_match_percent rekey_undo_hours rekey_signin_minutes rekey_auto_passkey rekey_undo_watch_hours
        rekey_prove_minutes rekey_auto_cooldown_days link_refetch_minutes number_check_code_minutes
        number_check_tries_day number_check_inbound_per_sender_hour number_check_receivers_max
        number_check_receiver_beat_minutes number_check_late_hours vendor_check_tries_day vendor_check_per_address_hour
        vendor_check_status_per_address_hour vendor_check_token_minutes photo_views_per_hour
        photo_detail_views_per_hour photo_orphan_hours'''},
    'chat': {'app': '''chat_one_to_one chat_calls_outside chat_announcement_posters chat_pin_announcements chat_pinned_rooms
        chat_own_site_first chat_archive_hours chat_keep_days chat_make_task mail_save_attachments mail_company_domains
        tasks_small_step_fingerprint tasks_count tasks_soon_days trace_visible_to''',
             'notifications': '''mail_read_every_seconds mail_sound_every_seconds mail_max_age_seconds
        mail_owners_seconds mail_group_max_members'''},
    'alerts': {'app': '''remind_hours latest_app_version latest_app_sha256 app_download_per_hour test_reports_per_hour
        test_reports_per_day test_reports_kept_per_phone test_report_store_mb phone_report_screens speed_record
        speed_record_people_off windows_update_alert_days
        update_approval_remind_days problem_remind_minutes
        fault_keep_days fault_serious_pcs fault_serious_times unsaved_form_days unsaved_form_person_mb
        error_reports_per_hour error_reports_per_day error_report_parts_days error_report_store_mb windows_client_name''',
               'crash': 'retention_days max_report_kb reports_per_person_hour rising_per_hour new_kind_alerts_per_hour',
               'notifications': '''day_start day_end notice_mail reminder_hours notice_mail_after_hours
        notice_mail_within_days keep_days'''},
    'network': {'app': '''thinclient_waiting_minutes thinclient_tpm_self_approve thinclient_tpm_renew
        support_help_minutes support_help_answer_seconds support_help_wait_minutes support_help_admin_minutes support_help_keep_days
        thinclient_ticket_proof thinclient_key_days browser_signin_block browser_apple_phone browser_apple_mac screen_copies_blocked
        computer_sign_in computer_unlock computer_sign_in_wait_seconds computer_sign_in_finish_seconds computer_sign_in_starts
        computer_sign_in_forgive_minutes computer_sign_in_wrong_pc computer_sign_in_wrong_person computer_sign_in_answer_seconds
        computer_sign_in_silent_seconds computer_sign_in_signal computer_sign_in_keep_days
        outside_days outside_days_most outside_session_hours outside_idle_minutes outside_report_rows
        phone_key_only signin_person_check areas_by_top_person mailbox_approval mailbox_emergency_hours mailbox_left_days mailbox_opened_message mailbox_hold_days api_key_accounts private_network
        private_network_roles private_network_key_minutes private_network_joins_per_day'''},
    'display': {'app': 'modules language date_format time_format photo_max_side_px'},
}

# The server reads the setting each time it uses it, and the app keeps no copy that it uses.
_NOW = {
    'app': '''attendance_closing attendance_closing_hours attendance_closing_from_hour attendance_closing_head_hour attendance_closing_on_phone
        attendance_closing_hr_until day_closing closing_next_working_day
        exception_record_day_on_phone leave_allocation_second_approver_days hr_link_trusted_users
        send_wake_after_minutes trace_visible_to latest_app_version latest_app_sha256 app_download_per_hour
        check_in_grace_minutes presence_day_start_hour check_in_cue_seconds second_device_idle_minutes
        second_device_max_hours phone_request_keep_hours apple_pay_limit apple_signin_approvals decision_signature
        decision_signature_seconds pay_resend_after_rollback decision_web_view_unsigned send_key_idle_days
        late_signature_kinds thinclient_tpm_self_approve thinclient_tpm_renew
        support_help_minutes support_help_answer_seconds support_help_wait_minutes support_help_admin_minutes support_help_keep_days
        thinclient_ticket_proof thinclient_key_days browser_signin_block browser_apple_phone browser_apple_mac screen_copies_blocked
        computer_sign_in computer_unlock computer_sign_in_wait_seconds computer_sign_in_finish_seconds computer_sign_in_starts
        computer_sign_in_forgive_minutes computer_sign_in_wrong_pc computer_sign_in_wrong_person computer_sign_in_answer_seconds
        computer_sign_in_silent_seconds computer_sign_in_signal computer_sign_in_keep_days
        outside_days outside_days_most outside_session_hours outside_idle_minutes outside_report_rows
        phone_key_only signin_person_check areas_by_top_person mailbox_approval mailbox_emergency_hours mailbox_left_days mailbox_opened_message mailbox_hold_days api_key_accounts
        thinclient_waiting_minutes phone_admin_roles face_report_roles private_network_roles
        private_network_joins_per_day test_reports_per_hour test_reports_per_day test_reports_kept_per_phone
        test_report_store_mb phone_report_screens computer_change_keep_days hr_link_stamp_since windows_update_alert_days
        update_approval_remind_days problem_remind_minutes
        fault_keep_days fault_serious_pcs fault_serious_times unsaved_form_days unsaved_form_person_mb
        error_reports_per_hour error_reports_per_day error_report_parts_days error_report_store_mb windows_client_name''',
    'face': '''hand_mark_review_percent attestation_list_max_days identify_per_hour capture_per_hour enrol_per_hour
        queue_photo_per_hour request_keep_days recheck_tries report_close_margin''',
    'signup': '''requests_per_address_hour requests_per_install_day requests_per_person_day status_per_install_hour
        check_code_tries rekey_match_percent rekey_turn_percent rekey_face_tries_day rekeys_before_hr_alert
        rekey_window_days rekey_fallback_hours rekey_auto rekey_auto_match_percent rekey_signin_minutes
        rekey_auto_passkey rekey_prove_minutes rekey_auto_cooldown_days link_refetch_minutes number_check_tries_day
        number_check_inbound_per_sender_hour number_check_receivers_max vendor_check_tries_day
        vendor_check_per_address_hour vendor_check_status_per_address_hour vendor_check_token_minutes
        photo_views_per_hour photo_detail_views_per_hour photo_orphan_hours rekey_undo_watch_hours''',
    'approvals': '''team_setup_approver team_change_approver away_check_in_approver supervisor_review_approver
        no_location_review_approver''',
    'exceptions': 'reminder_days no_location_review_count',
    'crash': 'retention_days max_report_kb reports_per_person_hour rising_per_hour new_kind_alerts_per_hour',
    'notifications': '''day_start day_end notice_mail reminder_hours notice_mail_after_hours notice_mail_within_days
        keep_days mail_max_age_seconds''',
}

# The end is written down when the request, code or key is made, so one already made keeps it.
_NEW_ONES = {
    'app': 'computer_change_minutes private_network_key_minutes personal_case_minutes personal_window_days personal_window_most_days full_rights_minutes',
    'signup': '''request_expiry_hours invitation_valid_hours rekey_cue_seconds rekey_undo_hours
        number_check_code_minutes''',
}

# Only the app uses it, from its own copy, which it gets with its next start answer (`app_settings.for_phone`) or face
# sync. The face limits here are used by the server too, but a capture that waits for its check keeps those it arrived
# with (`face_sync._kept_limits`), so "from now" is not said of them.
_NEXT_SYNC = {
    'app': '''modules lock_away_minutes lock_misses offline_lock_hours remind_hours attendance_unapproved_shown_as
        own_request_fingerprint payslips tasks_small_step_fingerprint tasks_count chat_one_to_one
        chat_pin_announcements chat_pinned_rooms chat_own_site_first chat_archive_hours chat_keep_days chat_make_task
        mail_save_attachments mail_company_domains photo_max_side_px key_unused_days date_format time_format
        signout_on_unauthorized_client''',
    'face': '''match_line match_margin resembles_floor reregistration_attempts reregistration_days
        reregistration_min_hours attempt_window_minutes picks_before_block failed_checks_mark_by_hand
        hand_marks_before_reregistration face_count_window_days''',
}

# The server reads it at each call and decides by it; the app has its own copy beside that, from its next start answer
# (`for_phone`, or its fields `decision_windows`, `own_face` and `drawn_zones`) or face sync.
_SERVER_NOW = {
    'app': '''leave_apply tasks_soon_days late_save_max_days face_approve_on_phone hr_attendance_on_phone fence_times
        fence_shift_margin_minutes fence_keep_days check_in_offline_allowed same_network_rule same_network_check_minutes
        decision_resend_hours decision_resend_hours_attendance decision_resend_hours_team_marks
        decision_resend_hours_leave decision_resend_hours_tasks decision_resend_hours_machinery_hours
        decision_resend_hours_petty_cash decision_resend_hours_purchases decision_resend_hours_expenses
        decision_resend_hours_store_issues decision_resend_hours_payments boundary_corner_points
        boundary_corner_offset_max_m boundary_corner_offset_manual_max_m boundary_corner_min_stood drawn_max_area_m2
        private_network own_face_hint speed_record speed_record_people_off''',
    'face': 'days_without_sync_stop days_without_contact_wipe',
}

# One by one, each with the place in the code that shows it.
_ALONE = {
    ('app', 'auto_check_out_hours'): NEXT_CHECKIN,
    ('app', 'location_max_age_minutes'): STRICTER,
    ('app', 'language'): NO_EFFECT,                      # one choice only
    ('app', 'chat_announcement_posters'): NO_EFFECT,     # sent to the app; neither the server nor the app decides by it
    ('app', 'chat_calls_outside'): NO_EFFECT,            # recorded here; the operator deploys the chat server with it
    ('face', 'adaptive_templates'): NEW_CAPTURES,        # `face_sync._kept_limits`: a waiting capture keeps its own
    ('face', 'recheck_stale_minutes'): RETRY_WAITS,      # `face_sync`: only the time after a failed try is written down before it
    ('notifications', 'mail_read_every_seconds'): WAITS_FINISH,   # `mail._once`: the wait's end is set when it begins
    ('notifications', 'mail_sound_every_seconds'): WAITS_FINISH,
    ('notifications', 'mail_owners_seconds'): NEXT_LIST,          # `mail.directory`: kept for at most an hour
    ('notifications', 'mail_group_max_members'): NEXT_LIST,
    ('signup', 'number_check_receiver_beat_minutes'): RECEIVER,   # `number_check.beat` answers both
    ('signup', 'number_check_late_hours'): RECEIVER,
}

# A check made at the sites themselves, so "every active site" is true of it.
_AT_SITES = {'app': '''auto_check_out_hours location_max_age_minutes check_in_cue_seconds check_in_offline_allowed
        fence_times fence_shift_margin_minutes boundary_corner_points boundary_corner_offset_max_m
        boundary_corner_offset_manual_max_m boundary_corner_min_stood drawn_max_area_m2'''}

# True whatever the value is now: each names the value it speaks of.
EXAMPLES = {
    ('app', 'location_max_age_minutes'): 'With 5, a location taken 6 minutes before the check-in is refused.',
    ('app', 'auto_check_out_hours'): 'With 12, a person who checked in at 08:00 and did not check out is checked out at '
                                     '20:00.',
    ('app', 'remind_hours'): 'With 2, the app offers "Remind me in 2 hours".',
    ('app', 'leave_allocation_second_approver_days'): 'With 10, an allocation that brings a person to 11 days waits for a '
                                                      'second HR Manager.',
    ('app', 'private_network_joins_per_day'): 'With 6, a seventh join key for the same person on one day is refused.',
    ('face', 'failed_checks_mark_by_hand'): 'With 3, "Mark by hand" opens after three failed face checks in a row.',
    ('signup', 'check_code_tries'): 'With 5, the fifth wrong code refuses the request.',
    ('crash', 'rising_per_hour'): 'With 20, the 20th crash report in an hour raises the alert.',
    ('notifications', 'reminder_hours'): 'With 4, a person gets at most one reminder in 4 hours, for everything that '
                                         'waits for them.',
}


def _keys(table):
    return {(page, key) for page, keys in table.items() for key in keys.split()}


TOPIC = {found: topic for topic, table in _BY_TOPIC.items() for found in _keys(table)}
APPLIES = {**{k: NOW for k in _keys(_NOW)}, **{k: NEW_ONES for k in _keys(_NEW_ONES)},
           **{k: NEXT_SYNC for k in _keys(_NEXT_SYNC)}, **{k: SERVER_NOW for k in _keys(_SERVER_NOW)}, **_ALONE}
AT_SITES = _keys(_AT_SITES)


def facts(page, key):
    """What is known here of one setting; what is not known is None."""
    found = (page, key)
    return {'topic': TOPIC.get(found), 'scope': COMPANY if found in TOPIC else None, 'applies': APPLIES.get(found),
            'example': EXAMPLES.get(found)}
