import frappe

from erpnext_drive_integrations.migrate_steps import go_on, own_fields


def roles():
    # The role "Field Attendance Manager" is no longer created (owner, 1 December 2026: the admin is the System Manager);
    # a site that has it keeps it, and it gives nothing in this app.
    for name in ('Field Supervisor','Field Attendance Approver','Field Attendance Verifier'):
        if not frappe.db.exists('Role',name):frappe.get_doc(dict(doctype='Role',role_name=name,desk_access=1)).insert(ignore_permissions=True)


def install():
    roles()
    own_fields({
        'Employee':[
            dict(fieldname='custom_field_attendance_section',label='Supervisor-managed attendance',fieldtype='Section Break',insert_after='attendance_device_id'),
            dict(fieldname='custom_field_attendance_required',label='Supervisor-managed attendance required',fieldtype='Check',insert_after='custom_field_attendance_section'),
            dict(fieldname='custom_field_initial_site',label='Initial Field Site (for new employee import)',fieldtype='Link',options='Field Site',insert_after='custom_field_attendance_required',depends_on='eval:doc.custom_field_attendance_required'),
            dict(fieldname='custom_field_initial_supervisor',label='Initial Field Supervisor (for new employee import)',fieldtype='Link',options='User',insert_after='custom_field_initial_site',depends_on='eval:doc.custom_field_attendance_required'),
            dict(fieldname='custom_field_machine_required',label='Machine or standby required (operator / driver)',fieldtype='Check',insert_after='custom_field_initial_supervisor')],
        'HR Settings':[
            dict(fieldname='custom_block_frappe_hr_checkin',label='Block Frappe HR check-ins (use the company app)',fieldtype='Check',default='1',insert_after='allow_geolocation_tracking',
                 description="While ticked: Frappe HR's check-in button stays hidden, automatic attendance stays off on the Field Sites' shifts, and only the roles below may create check-ins. Untick to manage Frappe HR check-ins yourself."),
            dict(fieldname='custom_checkin_allowed_roles',label='Roles that may still create check-ins',fieldtype='Small Text',insert_after='custom_block_frappe_hr_checkin',
                 depends_on='eval:doc.custom_block_frappe_hr_checkin',description='One role per line, for example System Manager (an attendance machine signs in with such a role).')],
        'Attendance':[dict(fieldname='custom_field_project',label='Field Project',fieldtype='Link',options='Project',read_only=1,no_copy=1,insert_after='shift'),dict(fieldname='custom_field_entry',label='Approved field attendance evidence',fieldtype='Link',options='Field Attendance Entry',read_only=1,no_copy=1,insert_after='shift'),
            # P416: a day HR entered from the list of people without attendance
            dict(fieldname='custom_entered_by_hr',permlevel=1,label='Entered by HR',fieldtype='Link',options='User',read_only=1,no_copy=1,in_standard_filter=1,insert_after='custom_field_entry'),
            dict(fieldname='custom_entry_reason',permlevel=1,label='Reason of HR',fieldtype='Small Text',read_only=1,no_copy=1,insert_after='custom_entered_by_hr'),
            dict(fieldname='custom_closing_row',permlevel=1,label='Day without attendance',fieldtype='Link',options='Field Missing Attendance',read_only=1,no_copy=1,insert_after='custom_entry_reason')],
    })
    go_on(hr_reads_its_own_words)
    go_on(integrate_hr_navigation)
    one_attendance_path()
    from erpnext_drive_integrations.custom_hr import work_from_home
    work_from_home.install()  # P174: the work-from-home part of Frappe HR's Leave Application
    from erpnext_drive_integrations.custom_hr import hr_writes
    hr_writes.install()  # Q5 on #383: the mark of a leave allocation the phone held for a second HR manager
    from erpnext_drive_integrations.custom_hr import hr_requests
    hr_requests.install()  # #391: the lasting mark of a request made on the phone, backfilled from the Activity Log
    from erpnext_drive_integrations.custom_hr import approver_role
    approver_role.install()  # P291: the role Request Approver for approvers on record without an HR role
    from erpnext_drive_integrations.custom_hr import face_settings
    face_settings.materialise()  # P135: the face limits in force, shown on the settings screen
    from erpnext_drive_integrations.custom_hr import app_settings
    app_settings.record_version('Install or migrate')  # P141: a first settings version (none when nothing changed)
    app_settings.check_settings()  # P141 review: also hourly; at once after a migrate
    frappe.clear_cache()


def one_attendance_path():
    """Owner, 22 November 2026: attendance goes through this module, not through Frappe HR's own check-in. The
    administrator decides in HR Settings ("Block Frappe HR check-ins"): ticked on first install; while ticked, Frappe
    HR's check-in button is switched off, and so is automatic attendance on the shifts our sites use; unticked, this
    module leaves those settings alone. Runs on install and every migrate."""
    if not frappe.db.exists('DocType','HR Settings'):return
    if not frappe.db.sql("SELECT 1 FROM `tabSingles` WHERE doctype='HR Settings' AND field='custom_block_frappe_hr_checkin'"):
        frappe.db.set_single_value('HR Settings',{'custom_block_frappe_hr_checkin':1,'custom_checkin_allowed_roles':'System Manager'})
    if not frappe.db.get_single_value('HR Settings','custom_block_frappe_hr_checkin'):return
    if frappe.get_meta('HR Settings').has_field('allow_employee_checkin_from_mobile_app'):
        frappe.db.set_single_value('HR Settings','allow_employee_checkin_from_mobile_app',0)
    shifts={s for row in frappe.get_all('Field Site',filters={'enabled':1},fields=['day_shift','night_shift'])
            for s in (row.day_shift,row.night_shift) if s}
    for shift in sorted(shifts):
        if frappe.db.get_value('Shift Type',shift,'enable_auto_attendance'):
            frappe.db.set_value('Shift Type',shift,'enable_auto_attendance',0)


def hr_reads_its_own_words():
    """P416: who in HR entered a day and why are read by HR only (permission level 1 on Attendance); everybody else who may
    read an attendance sees neither."""
    from frappe.permissions import add_permission
    for role in ('HR User','HR Manager'):
        if not frappe.db.exists('Custom DocPerm',{'parent':'Attendance','role':role,'permlevel':1}):
            add_permission('Attendance',role,1)   # copies the standard rules first, then adds this one (read only)


def integrate_hr_navigation():
    """Add site intent without overwriting HRMS's standard sidebar definitions."""
    from frappe.desk.doctype.custom_sidebar.custom_sidebar import add_site_sidebar_item
    frappe.reload_doc('custom_hr', 'page', 'field_attendance')
    frappe.reload_doc('custom_hr', 'page', 'attendance_closing')
    # Remove our former HR Setup shortcut without touching other custom items.
    for name in frappe.get_all('Custom Sidebar', filters={'module': 'HR Setup', 'user': ''}, pluck='name'):
        sidebar = frappe.get_doc('Custom Sidebar', name)
        retained = [item for item in sidebar.sidebar_items
                    if not (item.link_type == 'Page' and item.link_to == 'field-attendance')]
        if len(retained) != len(sidebar.sidebar_items):
            sidebar.set('sidebar_items', retained)
            sidebar.save(ignore_permissions=True)
    add_site_sidebar_item('Shift and Attendance', {
        'type': 'Link', 'label': 'Field Attendance', 'link_type': 'Page',
        'link_to': 'field-attendance', 'icon': 'users', 'child': 0,
    })
    add_site_sidebar_item('Shift and Attendance', {  # P416
        'type': 'Link', 'label': 'Missing attendance', 'link_type': 'Page',
        'link_to': 'attendance-closing', 'icon': 'list', 'child': 0,
    })
