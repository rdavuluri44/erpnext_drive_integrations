import frappe
import math
from frappe.model.document import Document
from frappe.utils import nowdate, add_days
from erpnext_drive_integrations.custom_hr.access import eligible_supervisor


class ControlledDocument(Document):
    def validate(self):
        if not self.flags.field_service:
            frappe.throw('Use Field Attendance to make this change.', frappe.PermissionError)

    def on_trash(self):
        if not self.flags.field_service:
            frappe.throw('Field history cannot be deleted through the form.', frappe.PermissionError)


class FieldSiteBase(Document):
    def validate(self):
        if self.is_new() and not self.get('outside_zones'):
            # P215: a new site keeps a check-in outside every zone for review; a site saved before P215 has no value,
            # which means refuse (domain.outside_setting), so nothing loosens on migrate.
            self.outside_zones = 'review'
        distance=self.get('zone_max_distance_km')
        if distance not in (None,'',0,'0'):
            # P215: the same range and code as site_zones.zone_settings; empty or 0 (a site saved before P215) means
            # the default of 30 km (site_zones.settings_of) and never blocks a save.
            from erpnext_drive_integrations.custom_hr.domain import zone_distance_ok
            if not zone_distance_ok(distance):
                frappe.local.response['code']='setting_invalid'
                frappe.throw('The largest distance of a zone from the site: 1 to 200 km.')
        if not self.is_new():
            frappe.db.sql('SELECT name FROM `tabField Site` WHERE name=%s FOR UPDATE',(self.name,))
        if self.project and frappe.db.get_value('Project',self.project,'company') != self.company:
            frappe.throw('The project must belong to this company.')
        if self.day_shift == self.night_shift:
            frappe.throw('Choose different day and night shifts.')
        if not all(math.isfinite(float(x or 0)) for x in (self.radius_m,self.maximum_accuracy_m)) or float(self.radius_m or 0)<0 or float(self.maximum_accuracy_m or 0)<=0:
            frappe.throw('Set a positive GPS accuracy limit and a non-negative site radius.')
        if self.radius_m:
            from erpnext_drive_integrations.custom_hr.domain import coordinates
            coordinates(self.latitude,self.longitude,1)
        # P159 (owner, 1 December 2026, 9): nobody adds themselves to the member list; and a change of the project
        # manager is told to the HR Head after the save (on_update).
        from erpnext_drive_integrations.custom_hr.domain import SELF_ADDED, members_added_by_self, project_managers_changed
        before=None if self.is_new() else self.get_doc_before_save()
        if members_added_by_self(before.members if before else [],self.members,frappe.session.user):
            frappe.local.response['code']='self_added'
            frappe.throw(SELF_ADDED,frappe.PermissionError)
        self.flags.pm_change=project_managers_changed(before.members if before else [],self.members)
        seen=set();verifier_of={}
        for member in self.members:
            # P159: a supervisor or engineer has one row per department they mark for.
            marks=member.team_role in ('Supervisor','Verifier')
            pair=(member.user,member.team_role,member.get('department') if marks else None)
            if pair in seen:frappe.throw('A team member is listed twice.')
            seen.add(pair)
            if marks and member.get('department') and not frappe.db.exists('Department',member.department):
                frappe.throw(f'Choose an existing department for {member.user}.')
            if member.enabled and member.team_role=='Supervisor':
                if verifier_of.setdefault(member.user,member.verifier or None)!=(member.verifier or None):
                    frappe.throw(f'Give {member.user} the same attendance engineer on every department row.')
            if member.enabled and member.team_role=='Staff':
                # Self check-in staff need no role, only an active employee record of this site's company.
                if not frappe.db.get_value('User',member.user,'enabled') or not frappe.db.exists('Employee',
                        {'user_id':member.user,'status':'Active','company':self.company}):
                    frappe.throw(f'{member.user} must be enabled and linked to an active employee of {self.company}.')
            elif member.enabled and member.team_role=='HR Exec':
                # P159: the project's HR Exec holds the role HR User (or HR Manager).
                if not frappe.db.get_value('User',member.user,'enabled') or not ({'HR User','HR Manager'} & set(frappe.get_roles(member.user))):
                    frappe.throw(f'{member.user} must be enabled and have the HR User role first.')
            elif member.enabled:
                role = {
                    'Supervisor': 'Field Supervisor', 'Approver': 'Field Attendance Approver',
                    'Verifier': 'Field Attendance Verifier',
                }[member.team_role]
                if not frappe.db.get_value('User',member.user,'enabled') or role not in frappe.get_roles(member.user):
                    frappe.throw(f'{member.user} must be enabled and have the {role} role first.')
        if not any(m.enabled and m.team_role=='Approver' for m in self.members):
            frappe.throw('Add at least one attendance approver.')
        # Owner, 1 December 2026: the project manager approves and never marks; checked whenever a site is saved
        # (sites saved before keep their members until then; service.sites_with_project_managers_who_mark lists them).
        from erpnext_drive_integrations.custom_hr.domain import PM_ALSO_MARKS, project_managers_who_mark
        if project_managers_who_mark(self.members):
            frappe.local.response['code']='pm_also_marks'
            frappe.throw(PM_ALSO_MARKS)
        verifiers = {m.user for m in self.members if m.enabled and m.team_role == 'Verifier'}
        for member in self.members:
            if not member.enabled or not member.verifier:
                continue
            if member.team_role != 'Supervisor' or member.user == member.verifier or member.verifier not in verifiers:
                frappe.throw('Assign each supervisor a different, enabled engineer on the same site.')
            if not self.approval_required:
                frappe.throw('Enable final approval before assigning an attendance engineer.')
            if not any(m.enabled and m.team_role == 'Approver' and m.user not in (member.user, member.verifier)
                       for m in self.members):
                frappe.throw('Add a separate project manager as the final attendance approver.')
        assets=set()
        for row in self.assets:
            if row.asset in assets:frappe.throw('A machine is listed twice.')
            assets.add(row.asset)
            if frappe.db.get_value('Asset',row.asset,'company') != self.company:
                frappe.throw('Every machine must belong to the site company.')
        if not self.is_new():
            # Review of P159 (M4): a supervisor's or engineer's department row that their team still needs stays.
            from erpnext_drive_integrations.custom_hr.domain import departments_removed
            before=self.get_doc_before_save()
            for user,department in sorted(departments_removed(before.members if before else [],self.members)):
                for assigned in frappe.get_all('Field Worker Assignment',filters={'site':self.name,'supervisor':user},pluck='employee'):
                    worker=frappe.db.get_value('Employee',assigned,['status','department'],as_dict=True) or {}
                    if worker.get('status')=='Active' and worker.get('department')==department:
                        frappe.throw(f'{user} still has workers of {department} in their team. Ask for their team changes first.')
            # The team leads: supervisors and, since P159, engineers.
            supervisors={m.user for m in self.members if m.enabled and m.team_role in ('Supervisor','Verifier')} if self.enabled else set()
            for doctype,filters in [('Field Worker Assignment',{'site':self.name}),('Field Shift Allocation',{'site':self.name,'attendance_date':['>=',add_days(nowdate(),-1)]})]:
                for assigned in frappe.get_all(doctype,filters=filters,fields=['supervisor','employee']):
                    if frappe.db.get_value('Employee',assigned.employee,'status')=='Active' and assigned.supervisor not in supervisors:
                        frappe.throw('Reassign every active worker before removing a supervisor or disabling the site.')

    def on_update(self):
        removed,added=self.flags.get('pm_change') or ([],[])
        if removed or added:
            from erpnext_drive_integrations.custom_hr import teams
            teams.tell_project_manager_change(self,removed,added)

    def on_trash(self):
        if frappe.db.exists('Field Worker Assignment',{'site':self.name}) or frappe.db.exists('Field Attendance Entry',{'site':self.name}):
            frappe.throw('This site has worker or attendance history. It cannot be deleted.')


def validate_user(doc, method=None):
    if doc.is_new():return
    frappe.db.sql('SELECT name FROM `tabUser` WHERE name=%s FOR UPDATE',(doc.name,))
    # A team lead: a supervisor or, since P159, an engineer leading a team.
    has_supervisor=any(r.role in ('Field Supervisor','Field Attendance Verifier') for r in doc.roles)
    if method=='on_trash' or not doc.enabled or not has_supervisor:
        for doctype,filters in [('Field Worker Assignment',{'supervisor':doc.name}),('Field Shift Allocation',{'supervisor':doc.name,'attendance_date':['>=',add_days(nowdate(),-1)]})]:
            for row in frappe.get_all(doctype,filters=filters,fields=['employee']):
                if frappe.db.get_value('Employee',row.employee,'status')=='Active':
                    frappe.throw('Reassign this user’s workers before disabling the supervisor or removing their supervisor role.')

    if method == 'on_trash' or not doc.enabled or not any(r.role == 'Field Attendance Verifier' for r in doc.roles):
        sites = frappe.get_all('Field Site Member', filters={
            'parenttype': 'Field Site', 'team_role': 'Supervisor', 'enabled': 1, 'verifier': doc.name,
        }, pluck='parent')
        if any(frappe.db.get_value('Field Site', site, 'enabled') for site in sites):
            frappe.throw('Reassign this engineer’s supervisors before removing their verification access.')
    if method=='on_trash' or not doc.enabled or not any(r.role=='Field Attendance Approver' for r in doc.roles):
        sites=frappe.get_all('Field Site Member',filters={'user':doc.name,'team_role':'Approver','enabled':1},pluck='parent')
        for site in sites:
            if frappe.db.get_value('Field Site',site,'enabled'):
                others=frappe.get_all('Field Site Member',filters={'parent':site,'team_role':'Approver','enabled':1,'user':['!=',doc.name]},pluck='user')
                if not any(frappe.db.get_value('User',u,'enabled') and 'Field Attendance Approver' in frappe.get_roles(u) for u in others):
                    frappe.throw('Assign another approver before disabling this site’s last approver.')


def validate_employee(doc,method=None):
    # Review of P159 (H1, M1): the department of a worker in a team, and who sets a field worker to Left.
    from erpnext_drive_integrations.custom_hr import teams
    teams.check_employee_change(doc)
    if doc.status=='Active' and not doc.user_id:
        doc.custom_field_attendance_required=1
    existing=frappe.db.get_value('Field Worker Assignment',{'employee':doc.name},['site','supervisor'],as_dict=True) if not doc.is_new() else None
    if doc.status!='Active' or (not doc.get('custom_field_attendance_required') and not existing):return
    if existing and not doc.get('custom_field_attendance_required'):
        frappe.throw('This worker already has a responsible supervisor. Managed attendance cannot be switched off while assigned.')
    site=existing.site if existing else doc.get('custom_field_initial_site')
    supervisor=existing.supervisor if existing else doc.get('custom_field_initial_supervisor')
    if not site or not eligible_supervisor(site,supervisor):
        frappe.throw('This worker needs a valid initial Field Site and Field Supervisor before activation/import.')
    if frappe.db.get_value('Field Site',site,'company')!=doc.company:
        frappe.throw('The worker’s company must match their field site.')


def after_employee_insert(doc,method=None):
    # P159 (owner, 1 December 2026): the first team named on a new managed worker's record is asked for, and waits
    # for the approver the approval screen names; it is never assigned directly.
    if doc.get('custom_field_attendance_required') and doc.status=='Active':
        from erpnext_drive_integrations.custom_hr import teams
        teams.request_initial(doc.name,doc.custom_field_initial_site,doc.custom_field_initial_supervisor,bool(doc.get('custom_field_machine_required')))


HR_LEAVE_STATUSES={'On Leave','Half Day'}


def validate_attendance(doc,method=None):
    # Leave approval (HRMS) creates On Leave / Half Day attendance itself; presence still needs field evidence.
    if doc.is_new() and not doc.get('custom_field_entry') and doc.status in HR_LEAVE_STATUSES and doc.get('leave_type'):return
    managed=doc.is_new() and (frappe.db.exists('Field Worker Assignment',{'employee':doc.employee})
                              or frappe.db.get_value('Employee',doc.employee,'custom_field_attendance_required'))
    if (doc.get('custom_field_entry') or managed) and not doc.flags.field_service:
        # P156 (owner, 1 December 2026): HR records the day itself when its investigation of a rejection found that
        # the worker did work: a reviewer, for the employee and date of an open rejection exception.
        from erpnext_drive_integrations.custom_hr import attendance_exception
        if doc.is_new() and not doc.get('custom_field_entry') and attendance_exception.allows_hr_attendance(
                doc.employee, doc.attendance_date, frappe.session.user):
            return
        frappe.throw('Approved field attendance must be changed through the field attendance review process.',frappe.PermissionError)


def before_cancel_attendance(doc,method=None):
    if doc.get('custom_field_entry'):
        frappe.throw('This attendance is linked to approved field evidence. Ask the field approver to review it; direct cancellation is blocked.')


def protect_file(doc,method=None):
    old=doc.get_doc_before_save()
    protected=doc.attached_to_doctype=='Field Attendance Entry' or bool(old and old.attached_to_doctype=='Field Attendance Entry')
    queued=doc.attached_to_doctype=='Field Face Capture' or bool(old and old.attached_to_doctype=='Field Face Capture')
    if queued and not protected:
        if doc.flags.field_service:return
        if method=='on_trash':frappe.throw('Queued face captures are removed when they are resolved.',frappe.PermissionError)
        if not doc.is_private:frappe.throw('Attendance photographs must remain private.',frappe.PermissionError)
        if old and any(doc.get(f)!=old.get(f) for f in ('file_url','is_private','attached_to_doctype','attached_to_name')):
            frappe.throw('Attendance evidence cannot be moved or replaced directly.',frappe.PermissionError)
        return
    if not protected:return
    if method=='on_trash':frappe.throw('Attendance photographs are retained as approval evidence and cannot be deleted directly.',frappe.PermissionError)
    if not doc.is_private:frappe.throw('Attendance photographs must remain private.',frappe.PermissionError)
    if old and any(doc.get(f)!=old.get(f) for f in ('file_url','is_private','attached_to_doctype','attached_to_name')):
        frappe.throw('Attendance evidence cannot be moved or replaced directly.',frappe.PermissionError)


def on_employee_update(doc,method=None):
    old=doc.get_doc_before_save()
    if doc.status=='Left' and (not old or old.status!='Left'):
        # Review of P159 (M1): the team ends and waiting requests close; a rehire is a new onboarding.
        from erpnext_drive_integrations.custom_hr import teams
        teams.on_employee_left(doc)
        return
    name=frappe.db.get_value('Field Worker Assignment',{'employee':doc.name},'name')
    if not name and doc.status=='Active' and doc.get('custom_field_attendance_required'):
        # P159: asked for once (a request waits already, or one was rejected for the same first team, asks nothing
        # again), never assigned directly.
        from erpnext_drive_integrations.custom_hr import teams
        named=(doc.custom_field_initial_site,doc.custom_field_initial_supervisor)
        before=(old.get('custom_field_initial_site'),old.get('custom_field_initial_supervisor')) if old else None
        newly=not old or old.status!='Active' or not old.get('custom_field_attendance_required') or before!=named
        if newly:
            teams.request_initial(doc.name,named[0],named[1],bool(doc.get('custom_field_machine_required')))
        return
    if not name or not old or doc.get('custom_field_machine_required')==old.get('custom_field_machine_required'):return
    from erpnext_drive_integrations.custom_hr.access import require_manager
    require_manager()
    from erpnext_drive_integrations.custom_hr.service import lock_doc,save
    assignment=lock_doc('Field Worker Assignment',name)
    assignment.machine_required=doc.get('custom_field_machine_required') or 0
    save(assignment)


def block_frappe_hr_checkin(doc,method=None):
    """One attendance path: while HR Settings blocks Frappe HR check-ins, only the roles listed there may create or
    change Employee Checkin records, from any screen or route (the hidden button alone is not enough)."""
    from erpnext_drive_integrations.custom_hr.domain import checkin_allowed
    settings=frappe.get_cached_doc('HR Settings')
    if not checkin_allowed(settings.get('custom_block_frappe_hr_checkin'),settings.get('custom_checkin_allowed_roles'),
                           frappe.get_roles(),frappe.session.user):
        frappe.throw('Check in with the company app. Frappe HR check-ins are switched off by your administrator.',frappe.PermissionError)
