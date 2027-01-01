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
        from erpnext_drive_integrations.custom_hr import age_rules
        age_rules.check_members(before.members if before else [],self.members)   # P421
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
    from erpnext_drive_integrations.custom_hr import age_rules
    age_rules.check_record(doc)   # P421: nobody under 18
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


def leave_day(doc):
    """Whether this Attendance is a leave day of Frappe HR's own, which these guards leave alone: only when an approved
    leave application covers that day (Half Day: #495; On Leave: owner, 22 December 2026, P325), and for On Leave the
    whole day, not half of it. Frappe HR itself only shows a message when no leave covers it (HRMS v16.60.2,
    attendance.py `check_leave_record`)."""
    if doc.status not in HR_LEAVE_STATUSES or not doc.get('leave_type'):
        return False
    from erpnext_drive_integrations.custom_hr import work_from_home
    leave,half=work_from_home.on_leave(doc.employee,doc.attendance_date)
    return bool(leave) and (doc.status=='Half Day' or not half)


# Owner, 22 December 2026 (P325): On Leave by hand for a field worker, with no approved leave and no open problem.
LEAVE_FIRST=('No approved leave covers this day. Apply for the leave and have it approved: the day\'s attendance is then '
             'made by itself.')


# Agreed by the owner, 22 December 2026 (P325): who marked or verified the worker cancels the day by hand.
CANCEL_BY_ANOTHER=('You marked or checked this worker on that day, so you cannot cancel the day yourself. Ask another HR '
                   'person to cancel it.')
# What an Attendance says it was made by.
SOURCES=(('attendance_request','Attendance Request'),('leave_application','Leave Application'))


CLOSING_FIELDS=('custom_closing_row','custom_entered_by_hr','custom_entry_reason')   # P416


OWN_DAY='This is your own attendance. Another HR person does this.'   # P416


# Agreed by the owner, 22 December 2026 (P24): Frappe HR's own Cancel on a day a site's approval made.
CANCEL_ON_THE_DAY='This day was approved from the site. HR cancels it on the approved day itself, with "Cancel this day".'


def before_validate_attendance(doc,method=None):
    """The request or leave a day names decides who may cancel it (`_cancelled_with_its_source`), so nobody sets it by
    hand (P325). Free: Frappe HR's request and leave approval, which insert with `ignore_permissions`; the leave
    Frappe HR's own validate finds, after this hook (HRMS v16.60.2, attendance.py `check_leave_record`); and an amended
    copy with what the cancelled day had (the Desk's Amend and `frappe.copy_doc` copy both fields). A draft or an amended
    copy moved to another worker or date loses both, at every save: they were about the other day. The Desk shows
    both read-only, so only a call made by hand meets the refusal, in Frappe's own words."""
    before=doc.get_doc_before_save()
    if not doc.flags.field_service:   # P416: who entered the day at the closing, why and from which row: never by hand
        doc.update({f:(before or {}).get(f) for f in CLOSING_FIELDS})
    if doc.flags.ignore_permissions:
        return
    if not doc.flags.field_service:
        _refuse_own(doc.employee,(before or {}).get('employee'))
    if not before and doc.get('amended_from'):
        before=frappe.db.get_value('Attendance',doc.amended_from,
                                   ['employee','attendance_date',*(f for f,_ in SOURCES)],as_dict=True)
    if before and (before.get('employee')!=doc.employee or str(before.get('attendance_date'))!=str(doc.attendance_date)):
        doc.update({f:None for f,_ in SOURCES})
    if any(doc.get(f) and doc.get(f)!=(before or {}).get(f) for f,_ in SOURCES):
        frappe.throw('Not permitted',frappe.PermissionError)


def _refuse_own(*employees):
    """Nobody makes, changes or cancels their own attendance, whoever they are, before or after payroll (owner, 29
    December 2026, P416). Theirs are the check-in and the request; what those make keeps its own way (`field_service`,
    `ignore_permissions`)."""
    from erpnext_drive_integrations.custom_hr import hr_writes, service
    if any(hr_writes.own(employee,frappe.session.user) for employee in dict.fromkeys(employees) if employee):
        service.stop(OWN_DAY,'own_record',frappe.PermissionError)


def validate_attendance(doc,method=None):
    # Leave approval (HRMS) creates On Leave / Half Day attendance itself; presence still needs field evidence.
    # Asked of whoever creates it, submits a draft (Frappe runs validate at the submit too), or changes whose day,
    # which day or what a draft says (owner's agent, 22 December 2026, #484).
    asked=doc.is_new() or doc.docstatus==1 or any(doc.has_value_changed(f) for f in ('employee','attendance_date','status','half_day_status'))
    if not doc.get('custom_field_entry') and leave_day(doc):
        # Half a day of leave leaves the other half worked: made again by hand (cancelled, then a new one), it follows
        # the two rules too (P325). A leave approval's own insert and submit run no validate.
        if doc.status=='Half Day' and asked and not doc.flags.field_service:
            _refuse_day(doc.employee,doc.attendance_date)
        return
    managed=asked and (frappe.db.exists('Field Worker Assignment',{'employee':doc.employee})
                       or frappe.db.get_value('Employee',doc.employee,'custom_field_attendance_required'))
    if (doc.get('custom_field_entry') or managed) and not doc.flags.field_service:
        # P156 (owner, 1 December 2026): HR records the day itself when its investigation of a rejection found that
        # the worker did work: a reviewer, for the employee and date of an open rejection exception.
        from erpnext_drive_integrations.custom_hr import attendance_exception
        if not doc.get('custom_field_entry'):
            # A draft's payroll is asked at its submit, with its own code (before_submit_attendance).
            refusal = attendance_exception.hr_attendance_refusal(doc.employee, doc.attendance_date, frappe.session.user,
                                                                 paid=None if doc.is_new() else False)
            if refusal is None:
                return
            if refusal == 'own_record':  # they captured or verified the worker that day, at any site
                attendance_exception.refuse_own_mark()
        if doc.status=='On Leave' and not doc.get('custom_field_entry'):  # no approved leave covers it (leave_day)
            frappe.throw(LEAVE_FIRST,frappe.PermissionError)
        frappe.throw('Approved field attendance must be changed through the field attendance review process.',frappe.PermissionError)


def before_submit_attendance(doc, method=None):
    """P316 (#460 review): a field worker's day recorded without field evidence (HR by hand in the Desk, HR's record_day
    on the phone, HR's marks) is checked for payroll again when it is submitted, not only when first saved: a draft
    saved before payroll and submitted after a salary slip covers the day is refused (`payroll_done`, the owner's Q9
    and Q14 on #383). Leave days made by HRMS and approved field entries keep their own paths; a Half Day of
    leave only as the leave's own approval makes it, with `ignore_validate` (HRMS v16.60.2, leave_application.py, lines
    348 to 350; P325). Hooked on before_submit and on_submit, as presence_hooks does: a save with ignore_validate skips
    before_submit."""
    if doc.get('custom_field_entry') or (leave_day(doc) and (doc.status != 'Half Day' or doc.flags.ignore_validate)):
        return
    if (frappe.db.exists('Field Worker Assignment', {'employee': doc.employee})
            or frappe.db.get_value('Employee', doc.employee, 'custom_field_attendance_required')):
        from erpnext_drive_integrations.custom_hr import hr_writes
        hr_writes.not_paid(doc.employee, doc.attendance_date)


def _day_refusal(employee, day):
    """Why this person may not change a worker's submitted day (its other half, `half_day_status`, or by cancelling it):
    `own_record` when they captured or verified the worker that day, at any site; `payroll_done` when a submitted
    salary slip covers a field worker's day (before_submit_attendance's rule); else None (P325, owner, 22 December 2026)."""
    from erpnext_drive_integrations.custom_hr import attendance_exception, hr_writes
    if attendance_exception._own_mark(employee, day, frappe.session.user):
        return 'own_record'
    if hr_writes.field_managed(employee) and hr_writes.payroll_done(employee, day):
        return 'payroll_done'
    return None


def _refuse_day(employee, day, own_text=None):
    """`own_text`: the sentence for who marked the worker that day; without it the one for recording a day."""
    from erpnext_drive_integrations.custom_hr import attendance_exception, hr_writes, service
    refusal = _day_refusal(employee, day)
    if refusal == 'own_record':
        if own_text:
            service.stop(own_text, 'own_record', frappe.PermissionError)
        attendance_exception.refuse_own_mark()
    if refusal:
        hr_writes.stop(hr_writes.PAYROLL_DONE)


def before_change_attendance(doc, method=None):
    """A submitted Half Day changed by an approved Attendance Request: its other half, or the whole day (Half Day to
    Present or Work From Home; owner, 22 December 2026) (P325). HRMS writes it with `db_set`, which runs no validate,
    only `before_change`, before the value is stored (HRMS v16.60.2, attendance_request.py
    `create_or_update_attendance`); a refusal here undoes the whole approval. A leave application writes the same way
    and keeps its own path: it names itself on the day."""
    old = doc.get_doc_before_save()
    if (not old or old.docstatus != 1 or old.status != 'Half Day'
            or (old.status == doc.status and (old.get('half_day_status') or '') == (doc.get('half_day_status') or ''))
            or (old.get('leave_application') or '') != (doc.get('leave_application') or '')):
        return
    from erpnext_drive_integrations.custom_hr import domain
    _refuse_day(old.employee, old.attendance_date, domain.OWN_RECORD)  # they approve a request


# Shown after the refusal's own sentence (docs/decisions.md, P325): the tool marks many people in one go.
OTHER_HALF_NEXT = 'Nobody was marked. Take these people off the list and mark the others again: '


@frappe.whitelist(methods=['POST'])
def mark_employee_attendance(mark_half_day: bool | None = False, **kwargs):
    """HRMS's Employee Attendance Tool, with the other half's rules asked first (P325): HRMS sets `half_day_status` with
    one UPDATE for everybody chosen, which runs no document hook (v16.60.2, employee_attendance_tool.py). One refused
    person refuses the call before anything is written, by name, so nobody is left out unseen."""
    if mark_half_day:
        _check_other_halves(kwargs.get('half_day_employee_list'), kwargs.get('date'), kwargs.get('half_day_status'))
    from hrms.hr.doctype.employee_attendance_tool.employee_attendance_tool import mark_employee_attendance as original
    return frappe.call(original, mark_half_day=mark_half_day, **kwargs)


def _check_other_halves(employees, day, value):
    # Permission first, and only days this person may read: nobody else learns whose payroll is done.
    frappe.has_permission('Attendance', 'write', throw=True)
    employees = frappe.parse_json(employees)
    rows = frappe.get_list('Attendance', filters={'employee': ['in', employees], 'attendance_date': day, 'docstatus': 1,
                                                  'status': 'Half Day'},
                           fields=['employee', 'employee_name', 'attendance_date', 'half_day_status'], limit=0) if employees else []
    from erpnext_drive_integrations.custom_hr import domain, hr_writes, service
    refused = {}
    for row in rows:
        if (row.get('half_day_status') or '') != (value or ''):
            why = ('own_day' if hr_writes.own(row.employee, frappe.session.user)
                   else _day_refusal(row.employee, row.attendance_date))
            refused.setdefault(why, {})[row.employee] = row.employee_name or row.employee
    from frappe.utils import escape_html
    for code, sentence, error in (('own_day', OWN_DAY, frappe.PermissionError),
                                  ('own_record', domain.OWN_MARK, frappe.PermissionError),
                                  ('payroll_done', str(hr_writes.PAYROLL_DONE), None)):
        if refused.get(code):
            service.stop(f'{sentence} {OTHER_HALF_NEXT}{escape_html(", ".join(refused[code].values()))}',
                         'own_record' if code == 'own_day' else code, error)


def before_cancel_attendance(doc,method=None):
    # The stored day decides: Frappe takes a cancel with the caller's own values for every field.
    old=doc.get_doc_before_save() or doc
    if old.get('custom_field_entry') and not doc.flags.field_service:  # attendance_exception.cancel_day (P24)
        frappe.throw(CANCEL_ON_THE_DAY)
    # and is what stays on the cancelled day, which an amended copy starts from (before_validate_attendance)
    doc.update({f:old.get(f) for f in ('employee','attendance_date',*(f for f,_ in SOURCES))})
    if not doc.flags.ignore_permissions and not _cancelled_with_its_source(old):
        if not doc.flags.field_service:
            _refuse_own(old.employee)
        _refuse_day(old.employee,old.attendance_date,CANCEL_BY_ANOTHER)


def _cancelled_with_its_source(old):
    """Not cancelled by hand (P325, owner, 22 December 2026): the attendance request or leave this day names, of the same
    worker and covering the day, is itself being cancelled now. Either it is the root of the Desk's Cancel All, still
    submitted (Frappe v16.63.1 cancels it last, in the same transaction; it skips a root that is a draft, discarded or
    cancelled already), or it is a request in the middle of its own cancel: stored as cancelled and in Frappe's
    `currently_saving` (HRMS v16.60.2, attendance_request.py `on_cancel`). Stored as cancelled alone proves nothing: a
    discarded draft is too. The other way HRMS cancels a day, a leave approved over a holiday, carries
    `ignore_permissions`, as our own does for a request's decider; no caller can send these flags."""
    root = getattr(frappe.flags, 'cancel_all_root', None)
    saving = getattr(frappe.flags, 'currently_saving', None) or ()
    for field, doctype in SOURCES:
        source = (doctype, old.get(field))
        states = [state for state, now in ((1, source == root), (2, source in saving)) if now]
        if source[1] and states and frappe.db.exists(doctype, {
                'name': source[1], 'docstatus': ['in', states], 'employee': old.employee,
                'from_date': ['<=', old.attendance_date], 'to_date': ['>=', old.attendance_date]}):
            return True
    return False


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
