"""Server-authoritative attendance and reassignment transactions. No client-supplied roles."""
import base64
import binascii
import hashlib
import io
import math
import re
import json
from datetime import datetime, time
import frappe
from frappe.utils import get_datetime, getdate, now_datetime, nowdate, cint
from erpnext_drive_integrations.custom_hr.access import require_user, require_site, require_manager, eligible_supervisor, site_access, is_manager, is_hr_or_admin, site_ids, self_sites
from erpnext_drive_integrations.custom_hr.access import approval_access, can_verify, supervised_users, verifier_for, has_membership, APPROVER
from erpnext_drive_integrations.custom_hr.access import refuse_project_manager, member_site_ids, engineer_leads
from erpnext_drive_integrations.custom_hr import app_settings, checkout, domain, exception_rules


def stop(message,code='refused',exc=None):
    """Refuse: the sentence for the person as before, and beside it in the answer a `code` the app can tell apart
    without reading the sentence (P122)."""
    frappe.local.response['code']=code
    if exc:frappe.throw(message,exc)
    frappe.throw(message)


def fail_rule(fn,*args,**kwargs):
    try:return fn(*args,**kwargs)
    except domain.RuleError as exc:stop(str(exc),getattr(exc,'code','refused'))


def save(doc):
    doc.flags.field_service=True
    # P158: the app version of the last save that came from the app (X-App-Version); kept when the save has none.
    if doc.doctype=='Field Attendance Entry':
        from erpnext_drive_integrations.custom_hr import handshake
        version=handshake.app_version()
        if version:doc.app_version=version
    return doc.insert(ignore_permissions=True) if doc.is_new() else doc.save(ignore_permissions=True)


def key(employee,day,shift):
    return hashlib.sha256(f'{employee}|{day}|{shift}'.encode()).hexdigest()


def lock_doc(doctype,name):
    # Only fixed internal DocTypes reach this helper.
    frappe.db.sql(f'SELECT name FROM `tab{doctype}` WHERE name=%s FOR UPDATE',(name,))
    return frappe.get_doc(doctype,name)


def lock_employee(employee):
    if not frappe.db.sql('SELECT name FROM `tabEmployee` WHERE name=%s FOR UPDATE',(employee,)):
        stop('Employee not found.','not_found')
    doc=frappe.get_doc('Employee',employee)
    if doc.status!='Active':stop('This employee is not active.','employee_inactive')
    return doc


def as_time(value):
    seconds=int(value.total_seconds()) if hasattr(value,'total_seconds') else None
    if seconds is not None:return time(seconds//3600,(seconds//60)%60,seconds%60)
    return get_datetime(f'2000-01-01 {value}').time()


def _site_shift_times(site):
    shifts=[]
    for name in dict.fromkeys(s for s in (site.day_shift,site.night_shift) if s):
        d=frappe.db.get_value('Shift Type',name,['start_time','end_time'],as_dict=True)
        if d:shifts.append((name,as_time(d.start_time),as_time(d.end_time)))
    return shifts


def shift_now(site,at=None):
    """The shift the server takes for a person's own check-in at this moment (P122, domain.choose_shift)."""
    return fail_rule(domain.choose_shift,at or now_datetime(),_site_shift_times(site))


def current_shift(site):
    """The shift running now for `bootstrap`, or None for a site without a (usable) shift: an answer about one site
    never fails the whole sign-in (P134)."""
    shifts=_site_shift_times(site)
    return domain.choose_shift(now_datetime(),shifts) if shifts else None


def site_shifts(site):
    """The site's shifts for `bootstrap`, day first. A site with one shift has one (P134: an empty slot was asked
    for and failed the whole bootstrap); a shift whose Shift Type is gone is left out."""
    return [dict(shift_details(site,name),label=label) for name,label in ((site.day_shift,'Day'),(site.night_shift,'Night'))
            if name and frappe.db.exists('Shift Type',name)]


def team_photo_required(site):
    """Field Site `team_photo_required` (P134): on (the default, also for a site saved before the setting), a worker
    marked present needs a photograph; off, the place and the time are enough."""
    value=site.get('team_photo_required') if hasattr(site,'get') else frappe.db.get_value('Field Site',site,'team_photo_required')
    return value is None or bool(cint(value))


def shift_details(site,shift,at=None):
    """The shift and its attendance date for a capture taken `at` (default now; offline captures pass their time)."""
    if not shift or shift not in (site.day_shift,site.night_shift):stop('Choose one of this site’s shifts.','not_a_site_shift')
    d=frappe.get_doc('Shift Type',shift)
    day=domain.shift_date(at or now_datetime(),as_time(d.start_time),as_time(d.end_time))
    return dict(name=d.name,start=as_time(d.start_time).strftime('%H:%M'),end=as_time(d.end_time).strftime('%H:%M'),attendance_date=str(day))


def assignment(employee,site=None,day=None,shift=None,lock=False):
    name=frappe.db.get_value('Field Worker Assignment',{'employee':employee},'name')
    if not name:stop('This worker has no approved team yet. The HR Exec asks for one, and the project manager or the HR Head approves it.','no_team')
    base=lock_doc('Field Worker Assignment',name) if lock else frappe.get_doc('Field Worker Assignment',name)
    if site and base.site!=site:frappe.throw('The worker has moved to another site. Refresh your team.')
    extra=None
    if day and shift:
        extra_name=frappe.db.get_value('Field Shift Allocation',{'allocation_key':key(employee,day,shift)},'name')
        if extra_name:extra=lock_doc('Field Shift Allocation',extra_name) if lock else frappe.get_doc('Field Shift Allocation',extra_name)
    effective=extra or base
    return base,extra,dict(supervisor=effective.supervisor,locked_by=base.locked_by or effective.locked_by,machine_required=bool(base.machine_required))


def person_name(user):
    """A person's full name for the app to show beside a user ID it never shows (3.5 on #225; owner, 2 December
    2026): the User's full name, else their Employee's name; never the user ID or a mail address (None then)."""
    if not user or user in ('Guest','Administrator'):
        return None
    name=frappe.db.get_value('User',user,'full_name') or frappe.db.get_value('Employee',{'user_id':user},'employee_name')
    name=str(name or '').strip()
    return name if name and '@' not in name and name!=user else None


def _cached(cache,kind,key,read):
    store=cache.setdefault(kind,{})
    if key not in store:store[key]=read()
    return store[key]


def _site_members(site,cache):
    """The enabled member rows of an enabled site (user, team_role, verifier), read once per site and list; None
    for a disabled or unknown site."""
    def read():
        if not frappe.db.get_value('Field Site',site,'enabled'):
            return None
        return frappe.get_all('Field Site Member',filters={'parent':site,'parenttype':'Field Site','enabled':1},
                              fields=['user','team_role','verifier'])
    return _cached(cache,'sites',site,read)


def sole_site(user,cache=None):
    """The person's site when they are an enabled member of exactly one enabled site, else None: the site whose
    words a row without a site of its own uses (the face phones list)."""
    cache={} if cache is None else cache
    def read():
        sites=set(frappe.get_all('Field Site Member',filters={'user':user,'parenttype':'Field Site','enabled':1},
                                 pluck='parent') or ())
        sites={site for site in sites if _site_members(site,cache) is not None}
        return next(iter(sites)) if len(sites)==1 else None
    return _cached(cache,'sole',user,read) if user else None


def role_word(user,site=None,cache=None):
    """What the person is, in the organisation's words, for "Name (Role)" beside another person on a row the caller
    may already see (NM-1 on #225, 10 December 2026): the first of Admin (System Manager), HR Head (HR Manager), and at
    the row's site HR Exec, Project Manager, Engineer, Supervisor from the site's own member list (app_start.role_words,
    in bootstrap's `role_word` order; the same rules as teams.is_hr_exec, is_project_manager, access.engineer_at and
    has_membership). None for a disabled account, and when none applies (the app shows the name alone). `cache` is
    shared by all the fields of one list: each person and each site is read once."""
    if not user or user in ('Guest','Administrator'):
        return None
    from erpnext_drive_integrations.custom_hr import app_start
    from erpnext_drive_integrations.custom_hr.access import HR_EXEC, HR_ROLES, SUPERVISOR, VERIFIER
    cache={} if cache is None else cache
    if not _cached(cache,'enabled',user,lambda:bool(frappe.db.get_value('User',user,'enabled'))):
        return None
    held=_cached(cache,'roles',user,lambda:set(frappe.get_roles(user)))
    roles=held&{'System Manager','HR Manager'}
    rows=(_site_members(site,cache) or []) if site else []
    mine={r.get('team_role') for r in rows if r.get('user')==user}
    if HR_EXEC in mine and held&HR_ROLES:
        roles.add('HR User')  # HR Exec only where the site's member list names them so
    engineer=(VERIFIER in held and 'Verifier' in mine and
              any(r.get('team_role')=='Supervisor' and r.get('verifier')==user for r in rows))
    words=app_start.role_words(roles,approver=APPROVER in held and 'Approver' in mine,engineer=engineer,
                               supervisor=SUPERVISOR in held and 'Supervisor' in mine)
    return words[0] if words else None


def with_names(rows,field='captured_by',site=None,cache=None,site_of=None):
    """Each row gets `<field>_name` (person_name) and `<field>_role_word` (role_word at the row's site, else `site`,
    else `site_of(user)`). Pass one `cache` for all the fields of one list, so each person and site is read once."""
    cache={} if cache is None else cache
    for row in rows:
        user=row.get(field)
        row[field+'_name']=_cached(cache,'names',user,lambda:person_name(user))
        place=row.get('site') or site or (site_of(user,cache) if site_of and user else None)
        row[field+'_role_word']=_cached(cache,'words',(user,place),lambda:role_word(user,place,cache))
    return rows


def notify(user,title,entry=None):
    frappe.get_doc(dict(doctype='Notification Log',subject=title,for_user=user,type='Alert',
        document_type=entry.doctype if entry else None,document_name=entry.name if entry else None)).insert(ignore_permissions=True)


def enroll_employee(employee,site,supervisor,machine_required=False,initial=False,locked=False):
    if not initial:require_manager()
    worker=lock_employee(employee)
    from erpnext_drive_integrations.custom_hr import age_rules
    age_rules.check(employee,age_rules.APPROVE)   # P421: nobody under 18
    location=lock_doc('Field Site',site)
    frappe.db.sql('SELECT name FROM `tabUser` WHERE name=%s FOR UPDATE',(supervisor,))
    if not location.enabled or worker.company!=location.company or not eligible_supervisor(site,supervisor):
        frappe.throw('Choose an enabled supervisor at a site in the worker’s company.')
    if frappe.db.exists('Field Worker Assignment',{'employee':employee}):
        frappe.throw('The worker is already assigned. Use Move to supervisor instead.')
    actor=frappe.session.user
    doc=save(frappe.get_doc(dict(doctype='Field Worker Assignment',employee=employee,site=site,supervisor=supervisor,
        machine_required=cint(machine_required),locked_by=actor if locked else None,assigned_by=actor,effective_at=now_datetime())))
    event(employee,site,None,supervisor,'Ongoing',None,None,bool(locked),'Initial worker assignment')
    frappe.db.set_value('Employee',employee,{'custom_field_attendance_required':1,'custom_field_machine_required':cint(machine_required)},update_modified=False)
    notify(supervisor,'A worker was assigned to you',doc)
    return doc.name


def event(employee,site,previous,destination,scope,day,shift,locked,remarks):
    return save(frappe.get_doc(dict(doctype='Field Assignment Event',employee=employee,site=site,
        previous_supervisor=previous,new_supervisor=destination,changed_by=frappe.session.user,effective_at=now_datetime(),
        scope=scope,attendance_date=day,shift=shift,approver_locked=cint(locked),remarks=remarks)))


def sites_with_project_managers_who_mark():
    """Read-only (for the release check, `bench --site <site> execute
    erpnext_drive_integrations.custom_hr.service.sites_with_project_managers_who_mark`): the sites whose enabled members
    give one person both the project manager's place and a supervisor's or engineer's (owner, 1 December 2026). Their
    data is not changed; the Field Site refuses them when they are next saved. Answers [{site, site_name, users}]."""
    found=[]
    rows=frappe.get_all('Field Site Member',filters={'parenttype':'Field Site','enabled':1},
                        fields=['parent','user','team_role','enabled'],limit=100000)
    by_site={}
    for row in rows:by_site.setdefault(row.parent,[]).append(row)
    for site in sorted(by_site):
        users=domain.project_managers_who_mark(by_site[site])
        if users:found.append({'site':site,'site_name':frappe.db.get_value('Field Site',site,'site_name'),'users':users})
    return found


def project_managers_who_mark_anywhere():
    """Read-only (for the release check, `bench --site <site> execute
    erpnext_drive_integrations.custom_hr.service.project_managers_who_mark_anywhere`): the people listed, enabled, as
    project manager at one site and as supervisor or engineer at another (owner, 1 December 2026, G1: a project
    manager anywhere is one everywhere, so they mark nobody). Answers [{user, approver_at, marks_at}]."""
    rows=frappe.get_all('Field Site Member',filters={'parenttype':'Field Site','enabled':1},
                        fields=['parent','user','team_role','enabled'],limit=100000)
    enabled=set(frappe.get_all('Field Site',filters={'enabled':1},pluck='name'))
    rows=[r for r in rows if r.parent in enabled]
    found=[]
    for user in domain.project_managers_who_mark(rows):
        mine=[r for r in rows if r.user==user]
        found.append({'user':user,'approver_at':sorted({r.parent for r in mine if r.team_role=='Approver'}),
                      'marks_at':sorted({r.parent for r in mine if r.team_role in ('Supervisor','Verifier','HR Exec')})})
    return found


def teams_outside_departments():
    """Read-only (for the release check, `bench --site <site> execute
    erpnext_drive_integrations.custom_hr.service.teams_outside_departments`; review of P159, M4): active workers in
    a team whose department is not one their supervisor marks for at that site, and active managed workers with no
    department. Changes nothing. Answers {outside: [{employee, site, supervisor, department}], no_department:
    [employee]}."""
    rows=frappe.get_all('Field Worker Assignment',fields=['employee','site','supervisor'],limit=100000)
    members=frappe.get_all('Field Site Member',filters={'parenttype':'Field Site','enabled':1,
        'team_role':['in',['Supervisor','Verifier']]},fields=['parent','user','department'],limit=100000)
    marks={}
    for m in members:
        if m.department:marks.setdefault((m.parent,m.user),set()).add(m.department)
    outside,missing=[],[]
    for row in rows:
        worker=frappe.db.get_value('Employee',row.employee,['status','department'],as_dict=True) or frappe._dict()
        if worker.get('status')!='Active':continue
        if not worker.get('department'):
            missing.append(row.employee)
        elif worker.department not in marks.get((row.site,row.supervisor),set()):
            outside.append({'employee':row.employee,'site':row.site,'supervisor':row.supervisor,
                            'department':worker.department})
    return {'outside':outside,'no_department':sorted(missing)}


def transfer(employees,site,destination,scope,shift,remarks=''):
    """Moving workers directly is gone (owner, 1 December 2026; P159): nobody moves a worker from one team to
    another. The HR Exec of the project (or the HR Head or the admin) asks for an ongoing team change, which waits
    for the approver the approval screen names (teams.request); the answer lists the requests and moves nobody yet.
    A supervisor's own "move for this shift" or ongoing move is refused (`not_allowed`): another supervisor of the
    worker's department marks them instead, flagged for the project manager. A move for one shift is refused
    (`shift_moves_off`). A project manager is refused as before."""
    from erpnext_drive_integrations.custom_hr import teams
    user=require_user()
    if not teams.may_request(site,user):
        stop('Workers are not moved by supervisors or project managers. A supervisor of the worker’s department marks '
             'them; the HR Exec asks for a team change.','not_allowed',frappe.PermissionError)
    if scope!='Ongoing':
        stop('Workers are not moved for one shift. Another supervisor of the worker’s department marks them, flagged '
             'for the project manager.','shift_moves_off')
    found=teams.request(employees,site,destination,remarks)
    return {'moved':[],'requested':[r['name'] for r in found],'requests':found,'scope':'Ongoing','locked':False,
            'pending':True}


def sent_photo_bytes(data):
    """The photo's bytes exactly as the phone sent them: base64-decoded, before our re-encoding. This is what the key
    phone signs as `photo_sha256` (P172); `decode_photo` re-encodes, so its bytes can never match what was signed."""
    if not isinstance(data,str) or ',' not in data:return None
    try:return base64.b64decode(data.split(',',1)[1],validate=True)
    except (ValueError,binascii.Error):return None


def decode_photo(data):
    if not isinstance(data,str) or len(data)>4_000_000:frappe.throw('Capture a photograph smaller than 3 MB.')
    try:
        prefix,encoded=data.split(',',1)
        if prefix not in ('data:image/jpeg;base64','data:image/png;base64','data:image/webp;base64'):
            raise ValueError()
        raw=base64.b64decode(encoded,validate=True)
        from PIL import Image, ImageOps
        image=Image.open(io.BytesIO(raw))
        if image.width*image.height>20_000_000 or min(image.size)<100:raise ValueError()
        image.load();image=ImageOps.exif_transpose(image).convert('RGB');image.thumbnail((1280,1280))
        out=io.BytesIO();image.save(out,format='JPEG',quality=82)
        return out.getvalue()
    except (ValueError,binascii.Error,OSError):frappe.throw('The camera photograph is invalid. Please capture it again.')


def moment(data,with_gps=False,made=None,window_s=None):
    """Server-clock capture time (and GPS time) for a payload; offline payloads carry `offline`,
    `device_captured_at` (the phone's clock) and `clock_offset_s` (server minus phone, measured when last online).
    `made`: a late save's own time (late_save.when, already checked against `late_save_max_days`): the location is
    judged against it instead (owner, 6 December 2026, OUT-1 item 3). `window_s` (OUT-2): an online own check-in's
    cue window; its `device_captured_at` is kept within it (domain.kept_online_time)."""
    if made is not None and with_gps:
        from erpnext_drive_integrations.custom_hr import late_save
        gps=get_datetime(data.get('gps_captured_at')) if data.get('gps_captured_at') else None
        return fail_rule(late_save.capture_time,made,gps,data.get('clock_offset_s'),app_settings.location_max_age)
    offline=bool(data.get('offline'))
    device=get_datetime(data.get('device_captured_at')) if offline and data.get('device_captured_at') else None
    offset=data.get('clock_offset_s',0) if offline else 0
    if not offline and window_s:device,offset=_online_device_time(data)
    if not with_gps:return fail_rule(domain.corrected_time,now_datetime(),offline,device,offset,window_s)
    gps=get_datetime(data.get('gps_captured_at')) if data.get('gps_captured_at') else None
    # P141: the location's age is judged by the setting in force when the capture was taken.
    return fail_rule(domain.capture_time,now_datetime(),gps,offline,device,offset,app_settings.location_max_age,window_s)


def _online_device_time(data):
    """OUT-2: an online check-in's own `device_captured_at` (with or without a zone) and `clock_offset_s`; an
    unreadable time is none (the arrival time is used, as before)."""
    from erpnext_drive_integrations.custom_hr import late_save
    from erpnext_drive_integrations.custom_hr.domain import RuleError
    try:
        device=late_save.parse(data.get('device_captured_at'),late_save._zone()) if data.get('device_captured_at') else None
    except RuleError:
        device=None
    try:
        offset=float(data.get('clock_offset_s') or 0)
    except (TypeError,ValueError):
        offset=0
    return device,(offset if math.isfinite(offset) else 0)


def _cue_window(data):
    """OUT-2: how far back the server cue of an online own check-in proves it was taken: since the cue was given, and
    at most `check_in_cue_seconds`, so the kept time is never before the cue. None: offline, where the key-phone rules
    do not apply, or no cue of the person's (no phone time is kept; `check_in_proof` refuses a missing cue)."""
    import time
    from erpnext_drive_integrations.custom_hr import presence
    if data.get('offline') or not presence.applies():
        return None
    at=presence.cue_issued_at(data.get('cue_id'))
    if at is None:return None
    return max(0,min(int(presence.setting('check_in_cue_seconds')),int(time.time())-at))


def mark_offline(doc,data):
    offline=bool(data.get('offline'))
    doc.captured_offline=cint(offline)
    doc.device_captured_at=get_datetime(data.get('device_captured_at')) if offline else None
    doc.clock_offset_s=int(data.get('clock_offset_s') or 0) if offline else 0


def notify_approvers(doc,user,title='Attendance ready for review'):
    approvers=frappe.get_all('Field Site Member',filters={'parent':doc.site,'team_role':'Approver','enabled':1},pluck='user')
    for approver in set(approvers):
        if approver!=user:notify(approver,title,doc)


def capture(data,actor=None,evidence=None):
    """Record one worker's attendance. `actor` and `evidence` are for the face capture queue (face_queue.py) only:
    the capture is recorded in the name of the supervisor who took the photograph, with the photograph, place and
    time that were validated when the capture reached the server."""
    user=actor or require_user()
    # G1 (owner, 1 December 2026): a project manager at any site marks nobody at any site. The face queue's record
    # (`evidence`) is of a capture taken earlier, decided by the project manager.
    if not evidence:refuse_project_manager(user)
    site=require_site(data.get('site'))
    supervisor_access = site_access(site.name, 'Supervisor', user)
    verifier_access = site_access(site.name, 'Verifier', user)
    # G4 (owner, 1 December 2026): a capture made offline by someone removed from the site since, which the project
    # manager decided in the face queue: recorded in their name, marked, without their (gone) team rights.
    removed=bool(evidence and evidence.get('removed_member'))
    if not (supervisor_access or verifier_access or removed):
        frappe.throw('You cannot record attendance at this site.', frappe.PermissionError)
    employee=data.get('employee');worker=lock_employee(employee)
    if worker.user_id==user:frappe.throw('Use your own check-in to record your attendance.')
    # A team mark taken where the supervisor's phone reports a made-up location is refused as the own check-in is
    # (P136): the same code and the same note to the approvers. The face queue validated its place on arrival.
    if not evidence and domain.flag(data.get('mock_location')):made_up_location(site,worker,user,team=True)
    details=shift_details(site,data.get('shift'),evidence['captured_at'] if evidence else moment(data));day=details['attendance_date']
    base,extra,effective=assignment(employee,site.name,day,details['name'],lock=True)
    supervisor = effective['supervisor']
    # P159: an engineer may lead a team like a supervisor; their own team is theirs to mark.
    can_capture_own_team = (supervisor_access or verifier_access) and supervisor == user
    can_capture_subteam = supervisor in supervised_users(site.name, user)
    request_id=str(data.get('request_id') or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{16,80}',request_id):frappe.throw('Missing request identifier. Reopen the capture screen.')
    existing=data.get('name') or frappe.db.get_value('Field Attendance Entry',{'attendance_key':key(employee,day,details['name'])},'name')
    capture_id=str(data.get('capture_id') or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{16,80}',capture_id):frappe.throw('Missing capture identifier. Reopen the capture screen.')
    digest=hashlib.sha256(json.dumps(data,sort_keys=True,default=str).encode()).hexdigest()
    # P159: a worker of another team in one of the marker's departments is marked too, flagged; another department
    # is refused (approval_rules.mark_scope). The first mark of a worker and shift wins.
    # Checked for the own team too: a worker whose department changed is no longer marked by it (review, H1).
    other_team=False
    if not removed and (supervisor_access or verifier_access):
        from erpnext_drive_integrations.custom_hr import approval_rules, teams
        other_team=fail_rule(approval_rules.mark_scope,can_capture_own_team or can_capture_subteam,
                             worker.get('department'),teams.marking_departments(site.name,user))==approval_rules.OTHER_TEAM
    if existing:
        doc=lock_doc('Field Attendance Entry',existing)
        if doc.captured_by!=user:stop('Another supervisor has already recorded this worker for the shift.','already_marked')
        if (doc.employee,doc.site,doc.shift)!=(employee,site.name,details['name']):frappe.throw('The capture does not match the original worker, site and shift.')
        if doc.last_capture_id==capture_id:
            if doc.last_capture_digest!=digest:stop('A retry cannot change the capture. Refresh and try again.','request_id_mismatch')
            return {'name':doc.name,'state':doc.state,'revision':doc.revision,'repeated':True}
        effective['machine_required']=bool(doc.machine_required)
        if doc.state in ('Pending Verification','Submitted','Verified','Approved','Rejected','Cancelled'):
            if doc.request_id==request_id:return {'name':doc.name,'state':doc.state,'revision':doc.revision,'repeated':True}
            if doc.state=='Rejected':stop(domain.REJECTED_FINAL,'rejected_final')
            frappe.throw('Attendance has already been submitted for this worker and shift.')
        if doc.get('other_team_mark') and not other_team and not (can_capture_own_team or can_capture_subteam):
            frappe.throw('This worker is no longer in one of your departments.', frappe.PermissionError)
        if not doc.get('other_team_mark') and doc.captured_by != doc.responsible_supervisor and (
                not can_capture_subteam or supervisor != doc.responsible_supervisor):
            frappe.throw('This worker is no longer on your assigned team.', frappe.PermissionError)
        if not doc.get('other_team_mark') and doc.captured_by == doc.responsible_supervisor and not supervisor_access:
            frappe.throw('You cannot edit this submission.', frappe.PermissionError)
        # Require revision match so a stale phone cannot overwrite a returned correction.
        if cint(data.get('revision'))!=doc.revision:frappe.throw('This record changed. Refresh before editing.')
    else:
        if not (can_capture_own_team or can_capture_subteam or removed or other_team):
            frappe.throw('This worker is no longer assigned to you. Refresh your team.', frappe.PermissionError)
        if frappe.db.exists('Field Attendance Entry',{'request_id':request_id}):stop('This request identifier is already used.','request_id_used')
        doc=frappe.get_doc(dict(doctype='Field Attendance Entry',attendance_key=key(employee,day,details['name']),request_id=request_id,
            employee=employee,employee_name=worker.employee_name,site=site.name,project=site.project,company=worker.company,attendance_date=day,
            shift=details['name'],captured_by=user,responsible_supervisor=supervisor,captured_at=now_datetime(),revision=1,state='Draft',
            other_team_mark=cint(other_team),
            verification_required=0 if other_team else domain.verification_needed(site.get('engineer_verification'),
                                                             can_capture_subteam,verifier_for(site.name, supervisor))))
    status=data.get('attendance_status') or 'Present';mode=data.get('work_mode') or 'Not applicable';asset=data.get('asset') or None
    fail_rule(domain.validate_work_mode,effective['machine_required'],status,mode,asset,{r.asset for r in site.assets})
    remarks=str(data.get('remarks') or '').strip()
    if len(remarks)>2000:frappe.throw('Keep remarks under 2,000 characters.')
    # How the worker was chosen and the face score (optional; older apps send neither). The face queue sets its own.
    chosen_by,score=fail_rule(domain.face_choice,data.get('chosen_by'),data.get('score'))
    if status=='Absent' and not remarks:frappe.throw('Add a reason when marking a worker absent.')
    photo=evidence['photo'] if evidence else decode_photo(data['photo']) if data.get('photo') else None
    fail_rule(domain.team_photo_needed,team_photo_required(site),status,bool(photo or doc.photo))
    # P155 (owner, 1 December 2026): a worker marked present is marked by face; by hand, or by a picked name, only as
    # the small allowance that failed face checks in a row open (team_mark_rules). Face attendance is always on: there
    # is no server-wide switch (owner, 1 December 2026, after the legal opinion).
    hand_key=f'{doc.attendance_key}:hand'
    allowance,session=False,[]
    if status=='Present':
        allowance,session=team_mark_rules(employee,chosen_by,bool(photo or doc.photo),hand_key,queue=bool(evidence),
            user=user,site=site.name,session=data.get('session_attempts'),at=None if evidence else moment(data),
            match=data.get('attempt_id'),match_key=f'{doc.attendance_key}:match')
    if evidence:
        copy_evidence(doc,evidence)
    elif photo or not existing:
        lat,lon,accuracy,away=team_fenced(data,site)
        doc.outside_fence=doc.outside_zones=cint(away)  # P215: outside every zone, kept for review
        captured_at,gps_time=moment(data,with_gps=True)
        doc.latitude=lat;doc.longitude=lon;doc.accuracy_m=accuracy;doc.gps_captured_at=gps_time;doc.captured_at=captured_at
        mark_offline(doc,data)
    doc.attendance_status=status;doc.work_mode=mode;doc.asset=asset;doc.remarks=remarks
    doc.face_chosen_by=chosen_by;doc.face_score=score
    # A second face registration of this worker that nobody has confirmed yet: the entry goes to the project manager, marked.
    doc.face_registration_unconfirmed=cint(face_registration_unconfirmed(employee))
    doc.captured_by_removed=cint(removed)
    doc.machine_required=cint(effective['machine_required']);doc.state='Draft';doc.review_remarks=''
    doc.verified_by = doc.verified_at = doc.verification_method = None
    doc.last_capture_id=capture_id;doc.last_capture_digest=digest
    if existing:doc.revision+=1
    save(doc)
    if photo:
        from frappe.utils.file_manager import save_file
        attachment=save_file(f'field-{doc.name}-{doc.revision}.jpg',photo,'Field Attendance Entry',doc.name,is_private=1)
        doc.photo=attachment.file_url;save(doc)
    if allowance:hand_marked(doc,user,site.name,chosen_by,score,hand_key,queue=bool(evidence),session=session)
    elif session:  # the server's match that backs a `matched` mark: used by this mark only
        from erpnext_drive_integrations.custom_hr import face_attempts
        face_attempts.use_session(session,employee,f'{doc.attendance_key}:match')
    return {'name':doc.name,'state':doc.state,'revision':doc.revision}


def copy_evidence(doc,evidence):
    """A face queue capture's place and time onto its entry, as they were checked when it arrived, with its P215 mark
    (outside every zone of the site, kept for review)."""
    for field in ('latitude','longitude','accuracy_m','gps_captured_at','captured_at','captured_offline','device_captured_at','clock_offset_s'):
        doc.set(field,evidence[field])
    doc.outside_fence=doc.outside_zones=cint(evidence.get('outside_zones'))


ALLOWANCE=('by_hand','picked')


def team_mark_rules(employee,chosen_by,has_photo,hand_key,queue=False,user=None,site=None,session=None,at=None,
                    match=None,match_key=None):
    """P155: no mark for a worker without a registered face; a mark says how the
    worker was chosen; by hand or by a picked name only when its capture session's failed face checks in a row
    (`session_attempts`, face_service.session_check) reach the setting, or this worker and shift already used the
    allowance (a correction of the same mark); by hand with a photograph. The face capture queue (`queue`: a capture
    the server matched or re-checked, or the project manager's decision) needs the registered face only; the phone's
    own hand marks and picks were held to the rule when they were synced. Online, `matched` must name in `match` the
    `face_identify` the server matched to this worker (face_offline.match_confirmed; `match_not_confirmed`
    otherwise). Returns (uses the allowance, the attempt IDs the mark uses: its session's, or its match)."""
    from erpnext_drive_integrations.custom_hr import face_attempts, face_offline, face_service
    registered=face_service.registered(employee)
    if queue:
        if not registered:fail_rule(face_offline.team_mark,chosen_by,False,False,has_photo,0)
        return chosen_by in ALLOWANCE,[]
    counted=[]
    if registered and chosen_by in ALLOWANCE and not frappe.db.exists(face_attempts.LOG,{'attempt_id':hand_key}):
        counted=face_service.session_check(user,site,employee,session,at or now_datetime(),face_service.all_rules(),
                                           hand_key)
    allowance=fail_rule(face_offline.team_mark,chosen_by,registered,True,has_photo,0)
    if chosen_by=='matched' and not match and frappe.db.exists(face_attempts.LOG,{'used_for':match_key}):
        return allowance,[]  # a correction of the same matched mark: its match is already this mark's
    if chosen_by=='matched':
        fail_rule(face_offline.match_confirmed,face_attempts.match_row(match if isinstance(match,str) else None),user,
                  site,employee,at or now_datetime(),face_service.all_rules()['attempt_window_minutes'],match_key)
        counted=[match]
    return allowance,counted


def hand_marked(doc,user,site,chosen_by,score,hand_key,queue=False,session=()):
    """After a mark by hand or by a picked name was saved (P155): it is one row of the
    attempt log (it starts the worker's own count in a row again, counts towards re-registration and the supervisor review;
    the phone's are written when synced, the face queue's are the project manager's), and its photo is compared with
    the worker's registered face afterwards on the server (face_service.check_hand_photo)."""
    from erpnext_drive_integrations.custom_hr import face_attempts, face_offline, face_sync
    if session:face_attempts.use_session(session,doc.employee,hand_key)
    if not queue:
        written=face_attempts.record(doc.employee,face_offline.HAND,doc.captured_at,False,'Online',user,site=site,
                                     attempt_id=hand_key,outcome=chosen_by,score=score)
        if written:face_sync.hand_review(user,site)
    if doc.photo:
        frappe.enqueue('erpnext_drive_integrations.custom_hr.face_service.check_hand_photo',queue='short',
                       enqueue_after_commit=True,entry=doc.name)


def face_registration_unconfirmed(employee):
    """True while a second face registration of this employee waits for the project manager or HR (face_service)."""
    return bool(frappe.db.get_value('Field Face Enrolment',{'employee':employee,'awaiting_confirmation':1},'name'))


def hand_needs_approval(doc):
    """A team entry marked by hand always waits for the project manager's approval, even at a site that approves
    automatically; one marked by a picked name too (P155, owner 1 December 2026)."""
    return doc.get('face_chosen_by') in ALLOWANCE


def lock_entry_for_submission(name):
    # Capture also locks the employee before related attendance records.
    employee = frappe.db.get_value('Field Attendance Entry', name, 'employee')
    if not employee:
        stop('Attendance entry was not found.','not_found')
    frappe.db.sql('SELECT name FROM `tabEmployee` WHERE name=%s FOR UPDATE', (employee,))
    return lock_doc('Field Attendance Entry', name)


def submit_entry(name, actor=None):
    # P172: submit (on any signed-in device) after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('submit')
    user = actor or require_user()  # `actor`: the face capture queue submits in the capturing supervisor's name
    doc = lock_entry_for_submission(name)
    # P159: a mark of another team's worker of the marker's department goes straight to the project manager,
    # flagged (`other_team_mark`): no engineer's check, never approved without the project manager.
    other_team = bool(doc.get('other_team_mark'))
    # P159: an engineer's own team (an engineer leading a team) counts as an engineer's capture: straight to the PM.
    own_engineer_team = doc.captured_by == doc.responsible_supervisor and engineer_leads(doc.site, doc.captured_by)
    engineer_capture = not other_team and (doc.captured_by != doc.responsible_supervisor or own_engineer_team)
    role = 'Verifier' if engineer_capture else 'Supervisor'
    removed = bool(doc.get('captured_by_removed'))  # G4: decided by the project manager in the face queue
    may_send = removed or site_access(doc.site, role, user) or (other_team and site_access(doc.site, 'Verifier', user))
    if doc.captured_by != user or doc.get('entry_type') == 'Self' or not may_send:
        frappe.throw('This is not your submission.', frappe.PermissionError)
    if doc.state in ('Pending Verification', 'Submitted', 'Verified', 'Approved', 'Cancelled'):
        return {'name': doc.name, 'state': doc.state}
    if doc.state == 'Rejected':  # as `capture` refuses it: sent again, it would lose its verifier and be decided anew
        stop(domain.REJECTED_FINAL, 'rejected_final')
    if engineer_capture and not removed and not own_engineer_team:
        _, _, effective = assignment(doc.employee, doc.site, doc.attendance_date, doc.shift, lock=True)
        if (effective['supervisor'] != doc.responsible_supervisor
                or doc.responsible_supervisor not in supervised_users(doc.site, user)):
            frappe.throw('This worker is no longer on your assigned team.', frappe.PermissionError)
    # A transfer does not erase a capture. The original supervisor can submit an existing draft;
    # creation/update still requires current assignment and original evidence is retained.
    if doc.attendance_status=='Present' and not doc.photo and team_photo_required(doc.site):
        stop('A photograph is required.','photo_needed')
    if doc.attendance_status == 'Present' and not doc.check_in_time:
        doc.check_in_time = doc.captured_at
        # P141: the automatic check-out follows its setting, fixed now for this entry.
        doc.auto_checkout_at = checkout.due_time(doc.check_in_time)
    elif doc.attendance_status == 'Absent':
        doc.check_in_time = doc.auto_checkout_at = doc.check_out_time = doc.checkout_method = None
    verifier = verifier_for(doc.site, doc.responsible_supervisor)
    # The engineer's check is a site setting, off by default (owner, 30 November 2026): off, a sent entry goes
    # straight to the project manager's approval.
    check_on = frappe.db.get_value('Field Site', doc.site, 'engineer_verification')
    doc.verification_required = 0 if other_team else domain.verification_needed(check_on, engineer_capture,
                                                                                bool(doc.verification_required or verifier))
    doc.submitted_at = now_datetime()
    from erpnext_drive_integrations.custom_hr import attendance_closing
    if attendance_closing.late(doc):return {'name': doc.name, 'state': doc.state}  # P416: HR has entered this day; kept as a late mark
    doc.verified_by = doc.verified_at = doc.verification_method = None
    if engineer_capture:
        mark_verified(doc, user, 'Engineer capture')
        save(doc)
        notify_approvers(doc, user)
    elif doc.verification_required:
        if doc.responsible_supervisor not in supervised_users(doc.site, verifier):
            frappe.throw('Assign an active engineer to this supervisor before submitting.')
        doc.state = 'Pending Verification'
        save(doc)
        notify(verifier, 'Attendance ready for verification', doc)
    else:
        doc.state = 'Submitted'
        save(doc)
        if not approve_without_review(doc):
            notify_approvers(doc, user)
    return {'name':doc.name,'state':doc.state}


def mark_verified(doc, user, method, flagged=False, remarks=''):
    doc.state = 'Verified'
    doc.verified_by = user
    doc.verified_at = now_datetime()
    doc.verification_method = method
    doc.verification_flagged = cint(flagged)
    doc.verification_remarks = remarks


def verify_entry(name, decision, remarks='', revision=None):
    """The engineer's check: `Verify` (a remark optional) or `Flag` (with a remark); either way the entry is Verified
    and goes on to the project manager, marked when flagged. Nobody sends an entry back any more (owner, 1 December
    2026): `Return` is refused with `return_off`, and no path sets an entry to Returned."""
    # P172: verify only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides('Field Attendance Entry', name)
    presence.guard('verify')
    user = require_user()
    doc = lock_doc('Field Attendance Entry', name)
    if not can_verify(doc, user):
        stop('Only the assigned engineer can verify this record.', 'not_allowed', frappe.PermissionError)
    check_revision(doc, revision)
    if doc.state == 'Verified' and doc.verified_by == user and decision in domain.VERIFY_DECISIONS:
        return {'name': doc.name, 'state': doc.state, 'flagged': bool(doc.get('verification_flagged'))}
    if doc.state != 'Pending Verification':
        stop('This record is not pending verification.', 'not_pending')
    decision, remarks = fail_rule(domain.verify_decision, decision, remarks)
    flagged = decision == 'Flag'
    mark_verified(doc, user, 'Manual', flagged, remarks)
    doc.revision += 1
    save(doc)
    notify_approvers(doc, user, 'Attendance flagged by the engineer: please review' if flagged
                     else 'Attendance ready for review')
    return {'name': doc.name, 'state': doc.state, 'revision': doc.revision, 'flagged': flagged}


def check_revision(doc, revision):
    """A decision is made on what the person saw (P103): when they send the revision they opened and the record
    has changed since, it is not decided. A call without a revision is decided as before (older apps)."""
    if revision is None or revision == '':
        return
    if cint(revision) != doc.revision:
        # P158: the code `changed` beside Frappe's TimestampMismatchError, as the face decisions answer.
        stop('This record changed after you opened it. Refresh before deciding.', 'changed', frappe.TimestampMismatchError)


def refusal(name, exc):
    """Why one entry of several was not decided, as a code a client can tell apart: `changed` (it is no longer what
    the person saw; then also what it is now and who last decided it), `not_allowed`, or `refused` (a rule)."""
    if isinstance(exc, frappe.PermissionError):
        return {'code': 'not_allowed'}
    if not isinstance(exc, frappe.TimestampMismatchError):
        return {'code': 'refused'}
    now = frappe.db.get_value('Field Attendance Entry', name, ['state', 'revision', 'reviewed_by', 'reviewed_at'],
                              as_dict=True) or {}
    by = now.get('reviewed_by')
    # P315: the decider's name too, so the app can say who decided first without showing a login.
    return {'code': 'changed', 'state': now.get('state'), 'revision': now.get('revision'),
            'decided_by': by, 'decided_by_name': by and person_name(by),
            'decided_at': now.get('reviewed_at') and str(now.get('reviewed_at'))}


def ready_for_approval(doc):
    return doc.state == 'Verified' or (doc.state == 'Submitted' and not doc.verification_required)


def review_remarks(remarks, decision):
    """Remarks are optional and at most 2,000 characters. A rejection needs no reason (owner, 1 December 2026: it
    opens an attendance exception, P156, where HR and the admin find the cause)."""
    remarks = str(remarks or '').strip()
    if len(remarks) > 2000:
        stop('Keep review remarks under 2,000 characters.', 'remarks_too_long')
    return remarks


def made_up_location(site, worker, user, team=False):
    """Refuse a call whose phone reports a made-up location, and have the site's approvers and the admin (System
    Manager) told that someone tried: an own check-in, correction or check-out, and (`team`, P136) a supervisor's or
    engineer's team mark, where the phone is the capturing person's and `worker` the worker marked (None when the
    worker was not chosen, as in the face capture queue). The refusal undoes the call as any refusal does (its
    request ID too); the note is written by a background job, queued at once and not after a commit, so it is
    written although the call is refused, and this call never commits half of its work."""
    frappe.enqueue('erpnext_drive_integrations.custom_hr.service.note_made_up_location', queue='short',
                   enqueue_after_commit=False, site=site.name, employee=worker.name if worker else None, user=user,
                   team=bool(team))
    fail_rule(domain.refuse_made_up, True)


def note_made_up_location(site, employee, user, team=False):
    """Background job: the note for a refused made-up location (see made_up_location)."""
    name = frappe.db.get_value('Employee', employee, 'employee_name') if employee else None
    if team:
        who = frappe.db.get_value('User', user, 'full_name') or user
        subject = (f'Team attendance refused: the phone of {who} reported a made-up location'
                   + (f' while marking {name}' if name else ''))
        link = ('Employee', employee) if name else ('Field Site', site)
    elif not name:
        return 0
    else:
        subject = f'Check-in refused: the phone of {name} reported a made-up location'
        link = ('Employee', employee)
    people = set(frappe.get_all('Field Site Member', filters={'parent': site, 'team_role': 'Approver', 'enabled': 1},
                                pluck='user'))
    people |= set(frappe.get_all('Has Role', filters={'role': 'System Manager', 'parenttype': 'User'},
                                 pluck='parent'))
    people = [p for p in sorted(people - {user, 'Administrator', 'Guest'}) if frappe.db.exists('User', p)]
    for person in people:
        frappe.get_doc(dict(doctype='Notification Log', for_user=person, type='Alert', subject=subject,
                            document_type=link[0], document_name=link[1])).insert(ignore_permissions=True)
    return len(people)


def fence_args(site):
    """The site's fence for an own check-in, correction or check-out (P177, P215, `site_boundary_service`):
    {zones, margin_m}, its approved zones with the walked boundary among them; nothing while that module is not on
    this site (the radius alone, as before)."""
    try:
        from erpnext_drive_integrations.custom_hr import site_boundary_service
    except ImportError:
        return {}
    return site_boundary_service.fence_args(site)


def team_fenced(data,site):
    """(latitude, longitude, accuracy, outside_zones) for a team mark (P215): the site's zones and its outside rule,
    as an own check-in (`own_fenced`)."""
    return fail_rule(domain.team_location,data.get('latitude'),data.get('longitude'),data.get('accuracy_m'),site.latitude,
        site.longitude,float(site.radius_m or 0),float(site.maximum_accuracy_m or 200),
        outside=domain.outside_setting(site.get('outside_zones')),**fence_args(site.name))


def own_fenced(data,site):
    """(latitude, longitude, accuracy, missing, outside_zones) for an own check-in or correction (P215): outside every
    zone, the site's admin setting `outside_zones` keeps it for the approver's review (the default) or refuses it."""
    return fail_rule(domain.own_location_zoned,domain.flag(data.get('no_location')),data.get('latitude'),data.get('longitude'),
        data.get('accuracy_m'),site.latitude,site.longitude,float(site.radius_m or 0),float(site.maximum_accuracy_m or 200),
        outside=domain.outside_setting(site.get('outside_zones')),**fence_args(site.name))


def self_capture(data):
    """An employee's own check-in: location inside the site's fence, server time (or a corrected offline time), and
    a selfie checked against their own registered face, from the key phone, signed by its key (P172). The server chooses the shift from the time (P122); a
    shift sent by an older app is still taken. It goes straight to the site's approvers; HR attendance is created
    only when one of them approves, or at once at a site that needs no approval (see approve_without_review).
    A check-in without a location is accepted only at a site the admin marked "Poor GPS site" (owner, 2 December
    2026; `location_needed` elsewhere, for everyone), there always with the selfie checked against the person's own
    registered face, with a mark, and it always goes to an approver; many of them in 7 days open a no-location review
    (attendance_exception.no_location_check)."""
    user=require_user()
    employee=frappe.db.get_value('Employee',{'user_id':user,'status':'Active'},'name')
    if not employee:stop('Your user is not linked to an active employee. Ask HR.','no_employee')
    if frappe.db.exists('Field Worker Assignment',{'employee':employee}):
        stop('Your supervisor records your attendance.','supervisor_records')
    if data.get('site') not in self_sites(user):stop('You cannot check in at this site.','not_your_site',frappe.PermissionError)
    site=frappe.get_doc('Field Site',data.get('site'));worker=lock_employee(employee)
    if worker.company!=site.company:stop('Your company does not match this site.','company_mismatch')
    request_id=str(data.get('request_id') or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{16,80}',request_id):stop('Missing request identifier. Reopen the check-in screen.','request_id_needed')
    window=_cue_window(data)  # OUT-2: an online resend keeps the time it was taken, within its cue's window
    at=moment(data,window_s=window)
    details=shift_details(site,data.get('shift') or shift_now(site,at),at);day=details['attendance_date']
    existing=frappe.db.get_value('Field Attendance Entry',{'attendance_key':key(employee,day,details['name'])},['name','state','request_id'],as_dict=True)
    if existing:
        # A resend whose first answer is no longer kept (older than request_keep_days, or sent before P157): the
        # same fields as the first answer, read from the entry, with `repeated` (P157, S-I3).
        if existing.request_id==request_id:return self_answer(frappe.get_doc('Field Attendance Entry',existing.name),repeated=True)
        stop('You have already checked in for this shift.','already_checked_in')
    if frappe.db.exists('Field Attendance Entry',{'request_id':request_id}):stop('This request identifier is already used.','request_id_used')
    if domain.flag(data.get('mock_location')):made_up_location(site,worker,user)
    from erpnext_drive_integrations.custom_hr import face_service
    # P174 (owner, 2 December 2026): on a day of work from home approved with the leave application, the check-in is
    # taken away from the site: the selfie checked against the registered face, the location recorded, not fenced.
    # Never for a supervisor (wfh_not_for_supervisors).
    from erpnext_drive_integrations.custom_hr import work_from_home
    wfh_leave=work_from_home.check_in(employee,user,day)
    if wfh_leave:
        # P172 with P174: work from home skips only the fence; the photo from the key phone, signed by its key, with
        # the cue (online the server's, offline the app's own), and the face match are the same as at the site.
        photo,proof,own_score=own_photo_proof(data,employee)
        return wfh_check_in(data,user,employee,worker,site,details,request_id,at,wfh_leave,photo,proof,own_score,window)
    # Owner, 2 December 2026 (1.10, 1.11): no location only at a "Poor GPS site", and there always with the selfie
    # checked against the person's own registered face with the live check. Checked before anything is kept.
    no_location=fail_rule(domain.no_location_rule,domain.flag(data.get('no_location')),bool(site.get('poor_gps_site')))
    # P172 (owner, 2 December 2026): photo self check-in everywhere, from the key phone, signed by its key, with the
    # server's cue (or, offline, the app's own, recorded): the selfie is always checked against the person's own
    # registered face. The site switches for it ("own check-in without a selfie", "face check at own check-in") are
    # removed. A check-in without a location stays allowed at a Poor GPS site, with the same photo and face match.
    # A site approver (project manager) checking in at their own site (owner, 1 December 2026): no fence, because
    # they go out on official work; away from the site or without a location, HR or the admin confirms it.
    own_site_approver=has_membership(site.name,user,'Approver',APPROVER)
    photo,proof,own_score=own_photo_proof(data,employee)
    outside=away=False
    if own_site_approver:
        lat,lon,accuracy,missing,outside=fail_rule(domain.approver_own_location,domain.flag(data.get('no_location')),
            data.get('latitude'),data.get('longitude'),data.get('accuracy_m'),site.latitude,site.longitude,
            float(site.radius_m or 0),float(site.maximum_accuracy_m or 200),**fence_args(site.name))  # P215: zones
    else:
        lat,lon,accuracy,missing,away=own_fenced(data,site)
    hr_needed=bool(own_site_approver and (missing or outside))
    captured_at,gps_time=(at,None) if missing else moment(data,with_gps=True,window_s=window)
    remarks=str(data.get('remarks') or '').strip()
    if len(remarks)>2000:stop('Keep remarks under 2,000 characters.','remarks_too_long')
    doc=frappe.get_doc(dict(doctype='Field Attendance Entry',entry_type='Self',attendance_key=key(employee,day,details['name']),
        request_id=request_id,last_capture_id=request_id,employee=employee,employee_name=worker.employee_name,site=site.name,
        project=site.project,company=worker.company,attendance_date=day,shift=details['name'],captured_by=user,
        responsible_supervisor=user,captured_at=captured_at,revision=1,state='Submitted',attendance_status='Present',
        work_mode='Not applicable',remarks=remarks,latitude=lat,longitude=lon,accuracy_m=accuracy,gps_captured_at=gps_time,
        location_missing=cint(missing),outside_fence=cint(outside or away),outside_zones=cint(away),
        hr_confirmation_required=cint(hr_needed),face_score=own_score,check_in_time=captured_at,auto_checkout_at=checkout.due_time(captured_at),submitted_at=now_datetime(),**proof))
    mark_offline(doc,data);save(doc)
    if photo:
        from frappe.utils.file_manager import save_file
        doc.photo=save_file(f'field-{doc.name}-1.jpg',photo,'Field Attendance Entry',doc.name,is_private=1).file_url;save(doc)
    # P298 (Opus review): only an online check-in with the server's own cue and a passed face match confirms a drawn
    # zone; an offline one, or one whose face is still to be matched, never does.
    if not missing and not data.get('offline') and not proof.get('cue_offline') and not proof.get('own_face_problem'):
        drawn_zones('Drawn zone not confirmed by the check-in',
                    lambda zones:zones.confirm_by_check_in(site.name,user,lat,lon,accuracy,doc.name))
    from erpnext_drive_integrations.custom_hr import attendance_closing
    if attendance_closing.late(doc):return self_answer(doc)  # P416: HR has entered this day; kept as a late mark
    if hr_needed:
        notify_hr_confirmers(doc,user)
    elif not approve_without_review(doc,own_site_approver):
        notify_approvers(doc,user,'Self check-in without a location: please review' if missing else
                         'Self check-in outside the site’s zones: please review' if away else 'Self check-in ready for review')
    if missing:
        # 1.12 (owner, 2 December 2026): many own check-ins without a location in 7 days open a review.
        from erpnext_drive_integrations.custom_hr import attendance_exception
        attendance_exception.no_location_check(doc,user)
    return self_answer(doc)


def drawn_zones(failed,run):
    """P298: what a check-in does to the site's zones drawn on the map: kept, it may confirm them on site
    (site_zones.confirm_by_check_in); rejected, it takes that back (site_zones.unconfirm_rejected). Never stops the
    check-in or its rejection: `run` (given site_zones) goes under a savepoint, any failure is undone and logged as
    `failed`. The one exception is a database deadlock: the database undoes the whole request, which fails and is sent again."""
    try:
        frappe.db.savepoint('drawn_zone_confirm')
    except Exception:  # noqa: BLE001  no savepoint: not done, and said
        frappe.log_error(title=failed)
        return
    try:
        from erpnext_drive_integrations.custom_hr import site_zones
        run(site_zones)
    except Exception:  # noqa: BLE001
        frappe.db.rollback(save_point='drawn_zone_confirm')
        frappe.log_error(title=failed)


def own_photo_proof(data,employee):
    """An own check-in's selfie (always), its proof from the key phone (signed by its key, with the cue: presence.
    check_in_proof) and the face match. Online the match must pass; a check-in taken without signal is kept and
    matched when it arrives, counted by its capture time, and one the server cannot match goes to an approver with
    the reason (owner, 2 December 2026). Answers (photo, proof fields for the entry, the face score)."""
    from erpnext_drive_integrations.custom_hr import face_service, presence
    fail_rule(domain.own_photo_needed,False,bool(data.get('photo')))
    photo=decode_photo(data['photo']) if data.get('photo') else None
    proof=presence.check_in_proof(data,sent_photo_bytes(data.get('photo')))
    if proof.get('cue_offline'):
        try:
            own_score=face_service.check_own_face(employee,photo);proof['own_face_problem']=None
        except (frappe.ValidationError,frappe.PermissionError):
            response=getattr(frappe.local,'response',{}) or {}
            proof['own_face_problem']=str(response.pop('code',None) or 'own_face_not_matched')[:40]
            own_score=None;frappe.clear_messages()
    else:
        own_score=face_service.check_own_face(employee,photo)
    return photo,proof,own_score


def wfh_check_in(data,user,employee,worker,site,details,request_id,at,leave,photo,proof,own_score,window=None):
    """An own check-in on an approved work-from-home day (P174): a real location, accurate enough, recorded and never
    refused by the fence; the selfie always, checked against the person's own registered face with the live check;
    marked `work_from_home` with its leave application. It goes to the site's approvers as any own check-in (approved
    at once only where the site needs no approval), never to HR's away confirmation: the leave approver already
    approved the day away."""
    from erpnext_drive_integrations.custom_hr import wfh_rules
    lat,lon,accuracy,outside=fail_rule(wfh_rules.check_in_location,domain.flag(data.get('no_location')),data.get('latitude'),
        data.get('longitude'),data.get('accuracy_m'),float(site.maximum_accuracy_m or 200),site.latitude,site.longitude,
        float(site.radius_m or 0))
    # OUT-2, as at the site: the window self_capture read before check_in_proof used the cue up (S7 review).
    captured_at,gps_time=moment(data,with_gps=True,window_s=window)
    remarks=str(data.get('remarks') or '').strip()
    if len(remarks)>2000:stop('Keep remarks under 2,000 characters.','remarks_too_long')
    day=details['attendance_date']
    doc=frappe.get_doc(dict(doctype='Field Attendance Entry',entry_type='Self',attendance_key=key(employee,day,details['name']),
        request_id=request_id,last_capture_id=request_id,employee=employee,employee_name=worker.employee_name,site=site.name,
        project=site.project,company=worker.company,attendance_date=day,shift=details['name'],captured_by=user,
        responsible_supervisor=user,captured_at=captured_at,revision=1,state='Submitted',attendance_status='Present',
        work_mode='Not applicable',remarks=remarks,latitude=lat,longitude=lon,accuracy_m=accuracy,gps_captured_at=gps_time,
        location_missing=0,outside_fence=cint(outside),hr_confirmation_required=0,face_score=own_score,
        work_from_home=1,leave_application=leave,
        check_in_time=captured_at,auto_checkout_at=checkout.due_time(captured_at),submitted_at=now_datetime(),**proof))
    mark_offline(doc,data);save(doc)
    from frappe.utils.file_manager import save_file
    doc.photo=save_file(f'field-{doc.name}-1.jpg',photo,'Field Attendance Entry',doc.name,is_private=1).file_url;save(doc)
    from erpnext_drive_integrations.custom_hr import attendance_closing
    if attendance_closing.late(doc):return self_answer(doc)  # P416: HR has entered this day; kept as a late mark
    own_site_approver=has_membership(site.name,user,'Approver',APPROVER)
    if not approve_without_review(doc,own_site_approver):
        notify_approvers(doc,user,'Work-from-home check-in ready for review')
    return self_answer(doc)


def self_answer(doc,repeated=False):
    """The answer to an own check-in (the same on a resend, P157)."""
    out={'name':doc.name,'state':doc.state,'check_in_time':str(doc.check_in_time),'captured_offline':doc.captured_offline,
         'shift':doc.shift,'attendance_date':str(doc.attendance_date),'location_missing':bool(doc.location_missing),
         'outside_fence':bool(doc.get('outside_fence')),'outside_zones':bool(doc.get('outside_zones')),
         'hr_confirmation_required':bool(doc.get('hr_confirmation_required')),
         'work_from_home':bool(doc.get('work_from_home'))}
    if repeated:out['repeated']=True
    return out


def may_confirm_away(site,user):
    """Who confirms a project manager's own check-in or check-out away from the site (P159): the approver the
    approval screen names for it (default the HR Head; approval_rules), never the person themselves."""
    from erpnext_drive_integrations.custom_hr import teams
    return teams.may_approve('away_check_in',site,user)


def hr_confirmers(site=None,skip=None):
    """The enabled people who confirm a project manager's check-in away from this site, as the approval screen sets
    it (owner, 1 December 2026; P159)."""
    from erpnext_drive_integrations.custom_hr import teams
    return [u for u in teams.approvers_for('away_check_in',site) if u not in ('Administrator','Guest',skip)]


def notify_hr_confirmers(doc,user,checkout=False):
    """Tell HR and the admin (bell, and so the Inbox) that a project manager's own check-in (or check-out, Q5) waits
    for them; no name in the text."""
    if checkout:
        title=('A project manager’s check-out away from the site needs HR’s confirmation' if doc.get('checkout_outside_fence')
               else 'A project manager’s check-out without a location needs HR’s confirmation')
    else:
        title=('A project manager’s check-in without a location needs HR’s confirmation' if doc.location_missing
               else 'A project manager’s check-in away from the site needs HR’s confirmation')
    for person in hr_confirmers(doc.site,skip=user):notify(person,title,doc)


def hr_confirmations():
    """The project managers' own check-ins waiting for HR's confirmation (owner, 1 December 2026), oldest first, for
    HR and the admin only."""
    user=require_user()
    from erpnext_drive_integrations.custom_hr import teams
    if not (teams.is_hr_head(user) or member_site_ids(user,'Approver')):
        stop('Only the approver the admin set (the HR Head unless changed) confirms these check-ins.','not_allowed',
             frappe.PermissionError)
    fields=['name','employee','employee_name','site','shift','attendance_date','check_in_time','captured_offline',
            'latitude','longitude','accuracy_m','location_missing','outside_fence','remarks','revision','captured_by',
            'state','check_out_time','checkout_method','checkout_outside_fence']
    rows=frappe.get_all('Field Attendance Entry',filters={'hr_confirmation_required':1,'state':'Submitted'},
        fields=fields,order_by='check_in_time asc',limit=200)
    # Q5: an approved day whose check-out was away from the site waits for HR's confirmation of the check-out.
    rows+=frappe.get_all('Field Attendance Entry',filters={'hr_confirmation_required':1,'state':'Approved',
        'hr_confirmed_at':['is','not set']},fields=fields,order_by='check_in_time asc',limit=200)
    rows=sorted((r for r in rows if may_confirm_away(r.site,user)),key=lambda r:str(r.check_in_time or ''))[:200]
    with_names(rows)  # 3.5: who made it, by name
    for row in rows:
        row.checkout_only=row.state=='Approved'
        row.can_confirm=row.captured_by!=user and frappe.db.get_value('Employee',row.employee,'user_id')!=user
    return rows


ZONE_KEPT='Drawn zone still confirmed by a rejected check-in'


def hr_confirm(name,decision,remarks='',revision=None):
    """HR or the admin confirm (Approve) or reject a project manager's own check-in that needs it (owner, 1 December
    2026). Approve makes the HR attendance; Reject is final and, like every rejection, opens an attendance exception
    (P156). A repeat answers the same."""
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides('Field Attendance Entry', name)
    presence.guard('approve')
    user=require_user();doc=lock_entry_for_submission(name)
    from erpnext_drive_integrations.custom_hr import attendance_exception
    checkout_only=doc.state=='Approved' and not doc.get('hr_confirmed_at')  # Q5: an approved day's check-out
    if doc.get('hr_confirmation_required') and may_confirm_away(doc.site,user):
        if doc.state=='Approved' and decision=='Approve' and not checkout_only:
            return {'name':doc.name,'state':'Approved','attendance':doc.attendance,'revision':doc.revision}
        if doc.state=='Rejected' and decision=='Reject':
            drawn_zones(ZONE_KEPT,lambda zones:zones.unconfirm_rejected(doc.name,user))  # a new request asks again, a resend does not
            return {'name':doc.name,'state':'Rejected','attendance':None,'revision':doc.revision,
                    'exception':attendance_exception.exception_of(doc.name)}
    fail_rule(domain.may_hr_confirm,user,may_confirm_away(doc.site,user),bool(doc.get('hr_confirmation_required')),doc.state,
              doc.captured_by,frappe.db.get_value('Employee',doc.employee,'user_id'),checkout_only)
    check_revision(doc,revision)
    fail_rule(domain.review_decision,decision)
    remarks=review_remarks(remarks,decision)
    if checkout_only:
        return confirm_checkout(doc,user,decision,remarks)
    if decision=='Approve':
        lock_employee(doc.employee)
        if existing_attendance(doc):frappe.throw('HR attendance already exists for this person and shift. Nothing was overwritten.')
        hr_attendance(doc)
    else:doc.state='Rejected'
    now=now_datetime()
    doc.review_remarks=remarks;doc.reviewed_by=user;doc.reviewed_at=now;doc.hr_confirmed_by=user;doc.hr_confirmed_at=now
    doc.revision+=1;save(doc)
    notify(doc.captured_by,'Your check-in away from the site was rejected: the day is not counted' if doc.state=='Rejected'
           else 'Your check-in away from the site was confirmed',doc)
    answer={'name':doc.name,'state':doc.state,'attendance':doc.attendance,'revision':doc.revision}
    if doc.state=='Rejected':
        answer['exception']=attendance_exception.open_for(doc,user)
        drawn_zones(ZONE_KEPT,lambda zones:zones.unconfirm_rejected(doc.name,user))
    return answer


def confirm_checkout(doc,user,decision,remarks):
    """HR or the admin decide a project manager's check-out away from the site on a day already approved (Q5; owner,
    1 December 2026). Approve confirms it. Reject keeps the day approved and, like every rejection, opens an attendance
    exception (P156), where the day is put right; the HR attendance is never changed here."""
    from erpnext_drive_integrations.custom_hr import attendance_exception
    now=now_datetime()
    doc.hr_confirmed_by=user;doc.hr_confirmed_at=now
    if decision!='Approve':doc.review_remarks=remarks
    doc.revision+=1;save(doc)
    notify(doc.captured_by,'Your check-out away from the site was confirmed' if decision=='Approve'
           else 'Your check-out away from the site was not accepted: HR puts the day right',doc)
    answer={'name':doc.name,'state':doc.state,'attendance':doc.attendance,'revision':doc.revision,
            'checkout_confirmed':decision=='Approve'}
    if decision!='Approve':
        answer['exception']=attendance_exception.open_for(doc,user)
    return answer


def self_correct(data,made=None,late=None):
    """A returned own check-in, put right and sent again (P122): the same entry, a new place (or "no location"), a
    word on what was corrected, and a new selfie when the entry has none and the site wants one. The check-in time
    stays the first one. What the entry said before goes into a comment on it, beside Frappe's own versions. It
    always goes back to the approvers: a corrected entry is never approved without one. `made`: a late save's own
    time (api.self_correct, late_save), against which its location is judged. `late`: the late save's verified signed
    document, which stands in for the check-in's own signature (P217, BG-S11; send_token.late_document)."""
    user=require_user()
    from erpnext_drive_integrations.custom_hr import presence, presence_rules
    if presence.applies() and presence.request_device()!=presence_rules.PHONE:  # P172: own check-ins from the key phone
        stop('Correct your check-in with the phone that holds your key.',presence_rules.PHONE_ONLY,frappe.PermissionError)
    doc=lock_entry_for_submission(data.get('name'))
    reason=str(data.get('remarks') or '').strip()
    if len(reason)>2000:stop('Keep remarks under 2,000 characters.','remarks_too_long')
    fail_rule(domain.may_correct,doc.get('entry_type'),doc.captured_by,user,doc.state,reason)
    check_revision(doc,data.get('revision'))
    site=frappe.get_doc('Field Site',doc.site)
    if domain.flag(data.get('mock_location')):made_up_location(site,frappe.get_doc('Employee',doc.employee),user)
    # P174: a work-from-home entry's correction follows the work-from-home check-in's rule (decided before the fence),
    # while the day's work from home is still approved; otherwise the entry is an ordinary own check-in again.
    # P172: a correction is signed by the key phone's key with the cue, as a check-in (also one from home).
    from erpnext_drive_integrations.custom_hr import presence
    if data.get('photo'):decode_photo(data['photo'])  # refuses an unusable photo before the proof is checked
    doc.update(presence.check_in_proof(data,sent_photo_bytes(data.get('photo')),document=late))
    if doc.get('work_from_home'):
        from erpnext_drive_integrations.custom_hr import work_from_home
        leave=work_from_home.check_in(doc.employee,user,doc.attendance_date)
        if leave:
            return wfh_correct(doc,data,user,site,reason,leave,made)
        doc.work_from_home=0;doc.leave_application=None;doc.outside_fence=0
    # Owner, 2 December 2026 (1.10, 1.11): a correction to "no location" only at a "Poor GPS site", and then with a new
    # selfie checked against the person's own registered face, as a check-in without a location.
    no_location=fail_rule(domain.no_location_rule,domain.flag(data.get('no_location')),bool(site.get('poor_gps_site')))
    # P172: the site switch "own check-in without a selfie" is removed; an entry has its photo already.
    fail_rule(domain.own_photo_needed,bool(doc.photo) and not no_location,bool(data.get('photo')))
    photo=decode_photo(data['photo']) if data.get('photo') else None
    if no_location:
        from erpnext_drive_integrations.custom_hr import face_service
        doc.face_score=face_service.check_own_face(doc.employee,photo)
    lat,lon,accuracy,missing,away=own_fenced(data,site)
    gps_time=None if missing else moment(data,with_gps=True,made=made)[1]
    place='no location' if doc.get('location_missing') else f'{doc.latitude}, {doc.longitude} (within {doc.accuracy_m} m)'
    doc.add_comment('Info',f'Before the correction (revision {doc.revision}): place {place}; '
                           f'returned with: {frappe.utils.escape_html(doc.review_remarks or "")}')
    doc.latitude,doc.longitude,doc.accuracy_m,doc.gps_captured_at=lat,lon,accuracy,gps_time
    doc.location_missing=cint(missing);doc.outside_fence=doc.outside_zones=cint(away)
    doc.remarks=reason;doc.state='Submitted';doc.submitted_at=now_datetime()
    doc.revision+=1;save(doc)
    if photo:
        from frappe.utils.file_manager import save_file
        doc.photo=save_file(f'field-{doc.name}-{doc.revision}.jpg',photo,'Field Attendance Entry',doc.name,is_private=1).file_url;save(doc)
    from erpnext_drive_integrations.custom_hr import attendance_closing
    late_mark=attendance_closing.late(doc)  # P416: HR has entered this day; kept as a late mark
    if not late_mark:notify_approvers(doc,user,'Corrected self check-in ready for review')
    if missing and not late_mark:
        from erpnext_drive_integrations.custom_hr import attendance_exception
        attendance_exception.no_location_check(doc,user)
    return {'name':doc.name,'state':doc.state,'revision':doc.revision,'location_missing':bool(missing),
            'outside_zones':bool(away)}


def _own_from_key_phone(sentence):
    """P172: a person's own attendance (check-in, correction, check-out) from their key phone only."""
    from erpnext_drive_integrations.custom_hr import presence, presence_rules
    if presence.applies() and presence.request_device()!=presence_rules.PHONE:
        stop(sentence,presence_rules.PHONE_ONLY,frappe.PermissionError)


def wfh_correct(doc,data,user,site,reason,leave,made=None):
    """A returned work-from-home check-in put right (P174), as the work-from-home check-in: a real location, recorded
    and never fenced; a new selfie checked against the person's own registered face with the live check. It goes back
    to the approvers. Defensive: nobody returns an entry since 1 December 2026 (`return_off`), so only an entry returned
    before could reach it, and work from home began on 2 December; it keeps the rule whole if returns come back."""
    from erpnext_drive_integrations.custom_hr import face_service, wfh_rules
    lat,lon,accuracy,outside=fail_rule(wfh_rules.check_in_location,domain.flag(data.get('no_location')),data.get('latitude'),
        data.get('longitude'),data.get('accuracy_m'),float(site.maximum_accuracy_m or 200),site.latitude,site.longitude,
        float(site.radius_m or 0))
    fail_rule(wfh_rules.selfie_needed,bool(data.get('photo')))
    photo=decode_photo(data['photo'])
    doc.face_score=face_service.check_own_face(doc.employee,photo)
    gps_time=moment(data,with_gps=True,made=made)[1]
    place='no location' if doc.get('location_missing') else f'{doc.latitude}, {doc.longitude} (within {doc.accuracy_m} m)'
    doc.add_comment('Info',f'Before the correction (revision {doc.revision}): place {place}; '
                           f'returned with: {frappe.utils.escape_html(doc.review_remarks or "")}')
    doc.latitude,doc.longitude,doc.accuracy_m,doc.gps_captured_at=lat,lon,accuracy,gps_time
    doc.location_missing=0;doc.outside_fence=cint(outside);doc.leave_application=leave
    doc.remarks=reason;doc.state='Submitted';doc.submitted_at=now_datetime()
    doc.revision+=1;save(doc)
    from frappe.utils.file_manager import save_file
    doc.photo=save_file(f'field-{doc.name}-{doc.revision}.jpg',photo,'Field Attendance Entry',doc.name,is_private=1).file_url;save(doc)
    from erpnext_drive_integrations.custom_hr import attendance_closing
    if not attendance_closing.late(doc):  # P416: HR has entered this day; kept as a late mark
        notify_approvers(doc,user,'Corrected work-from-home check-in ready for review')
    return {'name':doc.name,'state':doc.state,'revision':doc.revision,'location_missing':False,'work_from_home':True}


def self_checkout(data):
    """The employee's own check-out: location inside the site's fence (or "no location", which is written on the
    check-out, only at a "Poor GPS site": owner, 2 December 2026, `location_needed` elsewhere) and the server's (or
    corrected) time; no selfie. `hr_confirmation_required` in the answer says whether this check-out itself waits for
    HR (4.6 on #225), not what the entry carries from its check-in."""
    _own_from_key_phone('Check out with the phone that holds your key.')  # P172
    # The employee before the entry, as every other writer of an entry (lock_entry_for_submission): a check-out without
    # a location also counts under the employee's lock (attendance_exception.no_location_check).
    user=require_user();doc=lock_entry_for_submission(data.get('name'))
    if doc.get('entry_type')!='Self' or doc.captured_by!=user:stop('This is not your check-in.','not_yours',frappe.PermissionError)
    if doc.check_out_time:return {'name':doc.name,'check_out_time':str(doc.check_out_time),'checkout_method':doc.checkout_method}
    if doc.attendance_status!='Present' or doc.state not in ('Submitted','Approved'):stop('There is no open check-in to close.','no_open_check_in')
    site=frappe.get_doc('Field Site',doc.site)
    if domain.flag(data.get('mock_location')):made_up_location(site,frappe.get_doc('Employee',doc.employee),user)
    # Q5 (owner, 1 December 2026): a project manager's own check-out at their own site is treated as their check-in:
    # away from the site or without a location it is accepted, marked, and HR or the admin confirm it (hr_confirm).
    fail_rule(domain.no_location_rule,domain.flag(data.get('no_location')),bool(site.get('poor_gps_site')))
    if doc.get('work_from_home'):
        return wfh_check_out(doc,data,site)  # P174: decided before the fence, which it never meets
    own_site_approver=has_membership(site.name,user,'Approver',APPROVER)
    rule=domain.approver_own_location if own_site_approver else domain.own_location
    found=fail_rule(rule,domain.flag(data.get('no_location')),data.get('latitude'),data.get('longitude'),data.get('accuracy_m'),
        site.latitude,site.longitude,float(site.radius_m or 0),float(site.maximum_accuracy_m or 200),
        **fence_args(site.name))  # P215: a project manager inside any approved zone is not away either
    missing=found[3];outside=bool(own_site_approver and found[4])
    out_at=moment(data) if missing else moment(data,with_gps=True)[0]
    doc.check_out_time=fail_rule(domain.checkout_time,get_datetime(doc.check_in_time),out_at,
                                 get_datetime(doc.auto_checkout_at) if doc.auto_checkout_at else None)
    doc.checkout_method=(('Self check-out (offline)' if data.get('offline') else 'Self check-out')+(', no location' if missing else '')
                         +(', outside the fence' if outside else ''))
    hr_needed=bool(own_site_approver and (missing or outside))
    if hr_needed:
        doc.checkout_outside_fence=cint(outside)
        # One HR decision covers the day: a check-in that still waits is decided with it; an approved day waits for
        # HR's confirmation of the check-out (state stays Approved; hr_confirm).
        doc.hr_confirmation_required=1;doc.hr_confirmed_by=doc.hr_confirmed_at=None
    doc.revision+=1;save(doc)
    if hr_needed:
        notify_hr_confirmers(doc,user,checkout=True)
    if missing:
        # Owner, 2 December 2026: a check-out without a location (a Poor GPS site only) counts towards the 7-day
        # no-location review too, with no selfie, so the check-out stays quick and a pattern still shows.
        from erpnext_drive_integrations.custom_hr import attendance_exception
        attendance_exception.no_location_check(doc,user,checkout=True)
    # 4.6 (#225): whether this check-out waits for HR, not the entry's mark from a check-in HR already confirmed.
    return {'name':doc.name,'check_out_time':str(doc.check_out_time),'checkout_method':doc.checkout_method,
            'outside_fence':outside,'hr_confirmation_required':hr_needed}


def wfh_check_out(doc,data,site):
    """The check-out of a work-from-home day (P174): where the person is, located (`location_needed` without), accurate
    enough, never refused by the fence and never waiting for HR; `checkout_method` says `, work from home`."""
    from erpnext_drive_integrations.custom_hr import wfh_rules
    _,_,_,outside=fail_rule(wfh_rules.check_in_location,domain.flag(data.get('no_location')),data.get('latitude'),
        data.get('longitude'),data.get('accuracy_m'),float(site.maximum_accuracy_m or 200),site.latitude,site.longitude,
        float(site.radius_m or 0))
    out_at=moment(data,with_gps=True)[0]
    doc.check_out_time=fail_rule(domain.checkout_time,get_datetime(doc.check_in_time),out_at,
                                 get_datetime(doc.auto_checkout_at) if doc.auto_checkout_at else None)
    doc.checkout_method=('Self check-out (offline)' if data.get('offline') else 'Self check-out')+', work from home'
    doc.revision+=1;save(doc)
    return {'name':doc.name,'check_out_time':str(doc.check_out_time),'checkout_method':doc.checkout_method,
            'outside_fence':bool(outside),'hr_confirmation_required':False}


def review_many(names,decision=None,remarks='',cause=None,*,site=None):  # P315: site keyword-only, after P316's cause
    """Approve or reject several entries; each is reviewed on its own (all rules apply, and each rejection opens its
    own attendance exception, P156), one failure does not stop the rest, and the result says per entry what happened. An entry is given by its name, or as `{name, revision}`
    with the revision the person saw: then an entry that changed since is not decided (P103). P215: an entry outside
    every zone of its site (P313: or checked out away from it; P332: or with any warning the app shows) is not
    approved in a batch (`review_one_by_one`, `skipped`, P332: `warnings`); it is approved on its own.
    P315 (owner, 20 December 2026): an entry may carry its own `decision` (`{name, revision, decision}`), which wins
    over the call's `decision`; an entry with neither is refused on its own (`refused`, the decision rule). With `site`,
    an entry of another site that the caller may approve refuses the whole call before anything changes (`mixed_sites`);
    any other is refused on its own (`not_approver`); without `site`, as before.
    An entry moved to another site after that first check is refused on its own (`mixed_sites`, read under its lock).
    P316: `cause`, only with Reject, answers every rejection's exception (`review_entry`). It goes with the call's
    `decision`; an entry whose own decision is Approve is then refused on its own (`cause_not_for_approve`)."""
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve')
    user=require_user()
    cause=fail_rule(exception_rules.reject_cause,decision,cause)  # refused for the whole batch, before any entry
    seen={}
    for item in names if isinstance(names,list) else []:
        given=item if isinstance(item,dict) else {'name':item}
        if given.get('name'):seen.setdefault(str(given['name']),(given.get('revision'),given.get('decision') or decision))
    if not seen or len(seen)>200:stop('Select between 1 and 200 records.','selection_size')
    if site:
        for name in seen:
            row=frappe.db.get_value('Field Attendance Entry',name,['site'],as_dict=True)
            # An entry of another site that the caller may approve refuses the list (#457 review: so the answer never
            # tells anyone that a name exists at a site they do not approve). Any other entry (no site, a site the caller
            # does not approve, a missing one) is refused on its own in the loop (`not_approver`, `not_found`).
            if row and row.get('site')!=site and approval_access(frappe._dict(row),user):
                stop('This list has workers from another site. Nothing was sent. Read the sheet again.','mixed_sites')
    # P332 (M2, owner, 21 Dec 2026): never a deadlock between batches. Each approval inserts an HR Attendance, and its
    # naming series row stays locked (FOR UPDATE, Frappe's getseries) until the end of the request; an Employee locked
    # after it could make two approvers wait for each other. So every Employee row of the batch is locked first, in one
    # pass in sorted order, before any insert; then the entries are reviewed in (employee, name) order. A single
    # decision locks one Employee row and then the series row, the same order. One plain read of the employees, before
    # any lock; the answer stays in the request's order. P332 review: who may review each entry is checked on that
    # read first, so only the Employee rows of entries this person may review are locked; the others are refused
    # with no lock (and checked again under the lock in `review_entry`).
    rows={r['name']:r for r in frappe.get_all('Field Attendance Entry',filters={'name':['in',list(seen)]},
                                              fields=['name','employee','site','captured_by','verified_by',
                                                      'hr_confirmation_required'])}
    employee={name:row['employee'] for name,row in rows.items()}
    allowed=set()
    for name,row in rows.items():
        try:may_review(row,user);allowed.add(name)
        except (frappe.ValidationError,frappe.PermissionError):frappe.local.response.pop('code',None);frappe.clear_messages()
    for each in sorted({employee[n] for n in allowed if employee[n]}):
        frappe.db.sql('SELECT name FROM `tabEmployee` WHERE name=%s FOR UPDATE',(each,))
    results={}
    for name in sorted(seen,key=lambda n:(employee.get(n) or '',n)):
        revision,chosen=seen[name]
        frappe.db.savepoint('review_many')
        try:
            if name in rows and name not in allowed:may_review(rows[name],user)  # refused as before, with no lock
            # P332 review: the employee locked above is still the entry's (read under the entry's lock); otherwise it
            # is refused as changed, and the other Employee row is never locked out of order.
            if name in employee and (frappe.db.sql('SELECT employee FROM `tabField Attendance Entry` WHERE name=%s FOR UPDATE',
                                                   (name,)) or [[None]])[0][0]!=employee[name]:
                stop('This record changed after you opened it. Refresh before deciding.','changed',frappe.TimestampMismatchError)
            results[name]=dict(review_entry(name,chosen,remarks,revision,batch=True,cause=cause,site=site),ok=True,code='done')
        except (frappe.ValidationError,frappe.PermissionError) as exc:
            frappe.db.rollback(save_point='review_many');frappe.clear_messages()
            rule=frappe.local.response.pop('code',None)  # this entry's refusal is in its own result, not the answer's
            warnings=frappe.local.response.pop('warnings',None)
            result=dict(name=name,ok=False,error=str(exc),**refusal(name,exc))
            result['rule']=rule or result['code']  # P158: the rule's own code, as `review` answers it at the top
            if rule=='review_one_by_one':
                result.update(code=rule,skipped=True)  # P215: approved on its own
                if warnings:result['warnings']=warnings  # P332: which warnings, by field name
            results[name]=result
    return [results[name] for name in seen]


def existing_attendance(doc):
    # Never reuse or overwrite HR attendance created elsewhere.
    return frappe.db.exists('Attendance',{'employee':doc.employee,'attendance_date':doc.attendance_date,'shift':doc.shift,'docstatus':['<',2]})


def hr_attendance(doc):
    """Create and submit the HR Attendance for an entry and mark the entry approved (the caller saves it)."""
    if doc.get('work_from_home'):
        # P174: the entry was never fenced, so it is approved only while the day's work from home still is (a leave
        # cancelled while the entry waits makes it unapprovable: rejected, the day is put right in its attendance
        # exception). The leave that approves it now counts (an amended leave replaces the cancelled one).
        from erpnext_drive_integrations.custom_hr import work_from_home
        leave=work_from_home.approved_day(doc.employee,doc.attendance_date)
        if not leave:
            stop('This check-in was taken away from the site on a day of work from home that is no longer approved. '
                 'Reject it; the day is put right in its attendance exception.','wfh_not_approved')
        doc.leave_application=leave
        # P174: Frappe HR made the day's attendance when the leave was approved ("On Leave", any shift). The approved
        # work-from-home check-in is linked to it, never a second attendance beside it (Frappe HR refuses a second
        # record on a date); whether the day stays leave is Frappe HR's leave record, unchanged here.
        leave_day=frappe.db.get_value('Attendance',{'employee':doc.employee,'attendance_date':doc.attendance_date,
            'docstatus':1,'status':'On Leave','leave_application':doc.get('leave_application')},'name')
        if leave_day:
            doc.attendance=leave_day;doc.state='Approved'
            return
        if frappe.db.exists('Attendance',{'employee':doc.employee,'attendance_date':doc.attendance_date,'docstatus':['<',2]}):
            stop('HR attendance of another kind already exists for this day. HR puts the day right; nothing was '
                 'overwritten.','attendance_exists')
    attendance=frappe.get_doc(dict(doctype='Attendance',employee=doc.employee,company=doc.company,
        attendance_date=doc.attendance_date,shift=doc.shift,status=doc.attendance_status,custom_field_entry=doc.name,custom_field_project=doc.project))
    if attendance.meta.has_field('project'):attendance.project=doc.project
    attendance.flags.field_service=True;attendance.insert(ignore_permissions=True)
    attendance.flags.ignore_permissions=True;attendance.submit()
    doc.attendance=attendance.name;doc.state='Approved'


def approve_without_review(doc, own_site_approver=False):
    """Sites that need no approval (for example head office; owner, 22 November 2026) and a site approver's own
    check-in (project manager; owner, 25 November 2026): a submitted online entry becomes HR attendance at once.
    Offline entries still go to the site's approvers, and so does a clash with HR attendance created elsewhere
    (domain.skips_approval). Returns True when approved here."""
    site_needs_approval=bool(frappe.db.get_value('Field Site',doc.site,'approval_required'))
    if doc.get('hr_confirmation_required'):
        return False  # a project manager's check-in away from the site: HR or the admin confirms it (hr_confirm)
    if doc.get('face_registration_unconfirmed'):
        return False  # an unconfirmed second face registration: the project manager decides
    if hand_needs_approval(doc):
        return False  # P155: a mark by hand (or by a picked name) waits for the project manager
    if doc.get('other_team_mark'):
        return False  # P159: another team's worker, marked by a supervisor of their department: flagged for the PM
    if doc.get('outside_zones'):
        return False  # P215: outside every zone of the site, kept for review (the site's `outside_zones`)
    if doc.get('cue_offline'):
        return False  # P172: a check-in without signal carries the app's own cue: always reviewed by an approver
    if not domain.skips_approval(bool(doc.captured_offline),site_needs_approval,bool(existing_attendance(doc)),own_site_approver,
                                 bool(doc.get('location_missing'))):
        return False
    lock_employee(doc.employee);hr_attendance(doc)
    doc.review_remarks=('Own check-in of the site approver: no approval required.' if site_needs_approval
                        else 'No approval required at this site.')
    doc.reviewed_at=now_datetime();doc.revision+=1;save(doc)
    return True


# P332 (owner, 21 Dec 2026): the fields of every warning the app shows on an entry (Approvals.cautions; the app's
# SheetReview.WARNING_FIELDS, tied to this list by a test). Each keeps the entry out of a batch approval.
BATCH_WARNINGS=('verification_flagged','location_missing','face_chosen_by','hand_photo_check','captured_by_removed',
                'other_team_mark','outside_fence','checkout_outside_fence','outside_zones')
WARNING_VALUES={'face_chosen_by':('by_hand','picked'),'hand_photo_check':('Does not match','No clear face')}  # the rest: yes/no


def batch_warnings(row):
    """P332: the fields of BATCH_WARNINGS that carry a warning on this entry's row, as the app reads them."""
    return [f for f in BATCH_WARNINGS if (row.get(f) in WARNING_VALUES[f] if f in WARNING_VALUES else cint(row.get(f)))]


def locked_warnings(name):
    """P332: the entry's warnings from its newest row, read with a lock (the entry is already locked). A plain read
    could answer from the request's older snapshot and miss a mark a background job made since (the photo check)."""
    rows=frappe.db.sql(f"SELECT {', '.join(BATCH_WARNINGS)} FROM `tabField Attendance Entry` WHERE name=%s FOR UPDATE",
                       (name,),as_dict=True)
    if not rows:stop('Attendance entry was not found.','not_found')
    return batch_warnings(rows[0])


EARLIER_VERIFIER='Field Attendance Earlier Verifier'


def verified_before(entries,user):
    """P325: whether this person verified an earlier version of any of these entries (names), one that was captured or
    sent again since (`keep_verifier`)."""
    return bool(entries) and bool(frappe.db.exists(EARLIER_VERIFIER,{'entry':['in',list(entries)],'user':user}))


def keep_verifier(entry,user):
    """P325: this person verified an earlier version of the entry: a record of its own, once, that nobody edits or
    deletes (guards.ControlledDocument). Called by the entry's save and once by the patch `earlier_verifiers`. Returns
    whether it wrote one."""
    if verified_before([entry],user):return False
    save(frappe.get_doc(dict(doctype=EARLIER_VERIFIER,entry=entry,user=user)))
    return True


def may_review(doc,user):
    """Whether this person may review the entry; refused with the reason. P332: `review_many` runs it on its plain read
    before any lock, and `review_entry` again under the entry's lock."""
    fail_rule(domain.validate_reviewer,user,doc.get('captured_by'),frappe.db.get_value('Employee',doc.get('employee'),'user_id'),approval_access(doc, user))
    if doc.get('verified_by') == user:
        stop('A different approver must review this verified record.', 'own_record', frappe.PermissionError)
    if verified_before([doc.get('name')],user):  # P325: no longer its verifier, so in words of its own
        stop('You checked an earlier version of this entry, so you cannot approve or reject it yourself. Ask another '
             'project manager of the site to do it.', 'own_record', frappe.PermissionError)
    # Owner, 1 December 2026: HR or the admin decide it, through hr_confirm. After the permission checks (#457 review),
    # so a caller who may not decide the entry never learns that it waits for HR.
    if doc.get('hr_confirmation_required'):
        stop('This check-in away from the site is confirmed by the HR Head (or the approver the admin set), not here.','not_allowed',frappe.PermissionError)


def review_entry(name,decision,remarks='',revision=None,batch=False,cause=None,*,site=None):  # P315: site keyword-only
    # P316: `cause` (optional, only with Reject) answers the rejection's exception at once (`open_for`).
    cause=fail_rule(exception_rules.reject_cause,decision,cause)
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides('Field Attendance Entry', name)
    presence.guard('approve')
    user = require_user()
    doc = lock_entry_for_submission(name)
    may_review(doc,user)
    # P315: read again under the lock (it may have moved since the list was checked); after the permission checks,
    # so a caller who may not decide it hears `not_approver`, never where it is (#457 review).
    if site and doc.get('site')!=site:
        stop('This worker moved to another site. Nothing was decided for this worker. Read the sheet again.','mixed_sites')
    check_revision(doc, revision)
    if doc.state=='Approved' and decision=='Approve':return {'name':doc.name,'state':'Approved','attendance':doc.attendance,'revision':doc.revision}
    if batch and decision=='Approve' and (found:=locked_warnings(doc.name)):
        # P215, P313, P332 (owner, 21 Dec 2026): an entry with any warning the app shows is approved one by one, never
        # in a batch; read under the entry's lock, never from the phone.
        frappe.local.response['warnings']=found
        stop('Outside every zone of the site: open it and approve it on its own.' if 'outside_zones' in found
             else 'Checked out away from the site: open it and approve it on its own.' if 'checkout_outside_fence' in found
             else 'This entry has a warning: open it and approve it on its own.','review_one_by_one')
    from erpnext_drive_integrations.custom_hr import attendance_exception
    if doc.state=='Rejected' and decision=='Reject':  # a repeat: the exception the first rejection opened, never a second
        name=attendance_exception.exception_of(doc.name)
        drawn_zones(ZONE_KEPT,lambda zones:zones.unconfirm_rejected(doc.name,user))  # a new request (current revision) asks again, a resend does not
        # #460 review: the state the exception has, so the app says what happened and not what this repeat asked for.
        return {'name':doc.name,'state':'Rejected','attendance':None,'revision':doc.revision,
                'exception':name,'exception_state':attendance_exception.state_of(name)}
    if not ready_for_approval(doc):
        stop('This record is not ready for final approval.', 'not_ready')
    # Approve, or Reject: final, no reason needed, and it opens an attendance exception for HR and the admin. There
    # is no sending back to correct (owner, 1 December 2026; P156).
    fail_rule(domain.review_decision,decision)
    remarks = review_remarks(remarks, decision)
    if decision=='Approve':
        lock_employee(doc.employee)
        if existing_attendance(doc):stop('HR attendance already exists for this worker and shift. Ask HR to resolve the conflict; nothing was overwritten.','attendance_exists')
        hr_attendance(doc)
    else:doc.state='Rejected'
    doc.review_remarks=remarks;doc.reviewed_by=user;doc.reviewed_at=now_datetime();doc.revision+=1;save(doc)
    notify(doc.captured_by,'Attendance rejected: the day is not counted' if doc.state=='Rejected' else f'Attendance {doc.state.lower()}',doc)
    answer={'name':doc.name,'state':doc.state,'attendance':doc.attendance,'revision':doc.revision}
    if doc.state=='Rejected':
        answer['exception']=attendance_exception.open_for(doc,user,cause)  # in the rejection's transaction, once per entry
        answer['exception_state']=attendance_exception.state_of(answer['exception'])
        drawn_zones(ZONE_KEPT,lambda zones:zones.unconfirm_rejected(doc.name,user))
    return answer
