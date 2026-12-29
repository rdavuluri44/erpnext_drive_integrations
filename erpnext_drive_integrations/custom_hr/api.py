import frappe
from frappe.utils import now_datetime, nowdate, cint
from erpnext_drive_integrations.custom_hr.access import require_user, require_site, require_manager, site_ids, site_access, is_manager, is_hr_or_admin, entry_access, self_sites, supervised_users, can_verify, approval_access, member_site_ids, engineer_at, is_hr
from erpnext_drive_integrations.custom_hr import app_start, attendance_closing as closing, attendance_exception, computer_changes, contract, domain, face_settings, handshake, hr_writes, late_save, leave, request_log, service, site_zones, teams


def data(value):
    return frappe.parse_json(value) if isinstance(value,str) else value


@frappe.whitelist(methods=['GET','POST'])
def bootstrap():
    """What the app needs after signing in. The app reads it with GET (P134); POST still works for older apps. An
    account that may not use the app at all (no site, no manager or HR role, no employee record) is refused with 403
    (PermissionError, code `no_access`). HR and the admin need no Employee record (P158)."""
    user=require_user();sites=[]
    # P159: also the sites where the person does HR's work (the HR Head every site, an HR Exec their project's).
    hr_names=set(teams.hr_sites(user))
    team_site_names=list(dict.fromkeys(list(site_ids(user))+sorted(hr_names)))
    employee=frappe.db.get_value('Employee',{'user_id':user,'status':'Active'},'name')
    own_names=self_sites(user) if employee and not frappe.db.exists('Field Worker Assignment',{'employee':employee}) else []
    manager=is_manager(user);hr=is_hr(user)
    try:
        domain.may_use_app(manager,team_site_names,own_names,employee,hr)
    except domain.RuleError as exc:
        service.stop(str(exc),exc.code,frappe.PermissionError)
    # P158 (R6): the flags say what the person really is at each site; a site an admin sees only as admin is
    # `managed`. They are hints for the app: every call checks again on the server, where an admin may act anywhere.
    supervising,approving=set(member_site_ids(user,'Supervisor')),set(member_site_ids(user,'Approver'))
    member_of=set(member_site_ids(user))
    # G1 (owner, 1 December 2026): a project manager at any site marks nobody at any site, so the app is told they
    # are no supervisor or engineer anywhere (the server refuses it in any case).
    marks=not approving
    supervising|=teams.led_sites(user)  # P159: an engineer leading a team marks it as a supervisor does
    if not marks:supervising=set()
    from erpnext_drive_integrations.custom_hr import face_service
    # Each site's face_on is always true (owner, 1 December 2026, after the legal opinion: face attendance is always
    # on; there is no server-wide or per-site switch). Kept in the shape for the apps that read it.
    face_on=True
    for name in team_site_names:
        doc=frappe.get_doc('Field Site',name)
        sites.append(dict(name=name,label=doc.site_name,project=doc.project,project_name=frappe.db.get_value('Project',doc.project,'project_name'),company=doc.company,
            supervisor=name in supervising,approver=name in approving,
            verifier=marks and engineer_at(name,user),managed=manager and name not in member_of,
            # P159: what the person may do at this site for HR's work and team approvals, and the departments they
            # mark for (a worker of another team of these departments is marked too, flagged for the PM).
            hr_exec=teams.is_hr_exec(name,user),may_register=teams.may_register_at(name,user),
            may_request_team=teams.may_request(name,user),
            may_approve_team=teams.may_approve('team_setup',name,user) or teams.may_approve('team_change',name,user),
            departments=sorted(teams.marking_departments(name,user)) if marks else [],
            shift_now=service.current_shift(doc),face_on=face_on,
            team_photo_required=service.team_photo_required(doc),
            shifts=service.site_shifts(doc),
            # The people who may lead a team here: supervisors and, since P159, engineers (once each).
            supervisors=[dict(user=u,label=frappe.db.get_value('User',u,'full_name') or u)
                for u in dict.fromkeys(m.user for m in doc.members if m.enabled and m.team_role in ('Supervisor','Verifier'))],
            assets=[dict(name=r.asset,label=frappe.db.get_value('Asset',r.asset,'asset_name') or r.asset) for r in doc.assets]))
    # Sites for the person's own check-in, with the fence so the app can warn before sending (the server decides).
    check_in_sites=[]
    # P174: an approved work-from-home day (with the leave application): the fence does not apply today. A hint for
    # the app; the server decides at the check-in from the shift's day.
    from erpnext_drive_integrations.custom_hr import work_from_home
    wfh_today=bool(own_names and work_from_home.approved_day(employee,nowdate()))
    for name in own_names:
        doc=frappe.get_doc('Field Site',name)
        check_in_sites.append(dict(name=name,label=doc.site_name,project=doc.project,latitude=doc.latitude,longitude=doc.longitude,
            radius_m=doc.radius_m,maximum_accuracy_m=doc.maximum_accuracy_m,
            # P172 (owner, 2 December 2026): photo self check-in everywhere, checked against the person's own face;
            # the site switches are gone. Both flags stay in the shape, always true, for the apps that read them.
            shift_now=service.current_shift(doc),self_photo_required=True,own_face_required=True,
            # Owner, 2 December 2026 (1.10, 1.11): whether a check-in without a location is taken here (a "Poor GPS
            # site"), and that it then always needs the selfie checked against the person's own face.
            no_location_allowed=bool(doc.get('poor_gps_site')),
            no_location_face_required=bool(doc.get('poor_gps_site')),
            work_from_home_today=wfh_today,
            shifts=service.site_shifts(doc)))
    # P288: whether this person's key phone notes site entries and exits (switch, own check-in, agreement version 6).
    from erpnext_drive_integrations.custom_hr import fence_times
    from erpnext_drive_integrations.custom_hr import own_face
    # P284: the person's sign-in username (the phone key's user name at the sign-in service), so the app tells the
    # same person from a different one; None until their next sign-in through the sign-in service.
    from erpnext_drive_integrations.portal.signin_name import signin_user
    return dict(user=user,signin_user=signin_user(user),full_name=frappe.db.get_value('User',user,'full_name'),manager=manager,hr=hr,
        fence_times=fence_times.applies(user),
        # P349: the own-face hint's consent sentence and version while the owner's switch is on; else None.
        own_face=own_face.offer(user),
        hr_head=teams.is_hr_head(user),
        sites=sites,check_in_sites=check_in_sites,server_now=str(now_datetime()),employee=employee,
        # P158: the deployed release, the clock in UTC with the site's time zone, and the restore marker.
        version=handshake.release(),**handshake.clock(),data_epoch=handshake.data_epoch(),
        # The version handshake (P104): what the apps depend on, and the oldest app this site still accepts.
        contract=contract.FINGERPRINT,
        minimum_app_version=contract.minimum(frappe.conf.get('mobile_minimum_app_version')),
        # P298: this server takes a zone drawn on the map; the shape limits the phone checks before signing.
        drawn_zones=site_zones.drawn_capability(),
        # P141, P142, P143, M3: the settings with their version, the name, roles and role word, the current release and
        # the download page, and the person's mailboxes.
        **app_start.extras(user,employee,approver=bool(approving),supervisor=bool(supervising),
                           engineer=marks and bool(member_site_ids(user,'Verifier'))))


@frappe.whitelist(methods=['GET','POST'])
def team(site,shift,search='',offset=0):
    user=require_user()
    offset=max(0,cint(offset))  # S-A (#225): the next 500 workers from here, by name
    # P159: the HR Exec of the project, the HR Head and the admin ask for team changes (teams.request); nobody moves
    # a worker directly. They and the project manager see the whole site's team.
    may_move=teams.may_request(site,user)
    location=frappe.get_doc('Field Site',site) if may_move and not site_access(site,None,user) else require_site(site)
    details=service.shift_details(location,shift)
    can_approve=site_access(site,'Approver',user) or may_move  # who sees the whole site's team
    departments=sorted(teams.marking_departments(site,user))
    values={'site':site,'day':details['attendance_date'],'shift':shift,'user':user,'q':'%'+str(search or '')[:100]+'%'}
    join="""FROM `tabField Worker Assignment` a JOIN `tabEmployee` e ON e.name=a.employee
        LEFT JOIN `tabField Shift Allocation` x ON x.employee=a.employee AND x.attendance_date=%(day)s AND x.shift=%(shift)s
        LEFT JOIN `tabField Attendance Entry` f ON f.employee=a.employee AND f.attendance_date=%(day)s AND f.shift=%(shift)s
        WHERE a.site=%(site)s AND e.status='Active' AND (e.employee_name LIKE %(q)s OR a.employee LIKE %(q)s)"""
    subteam = supervised_users(site, user)
    if not can_approve:
        values['supervisors'] = [user, *subteam]
        if departments:  # P159: and every worker of the departments they mark for
            values['departments'] = departments
            join += " AND (COALESCE(x.supervisor,a.supervisor) IN %(supervisors)s OR e.department IN %(departments)s)"
        else:
            join += " AND COALESCE(x.supervisor,a.supervisor) IN %(supervisors)s"
    counts=frappe.db.sql("SELECT COUNT(*) AS total,SUM(CASE WHEN f.state IS NULL OR f.state IN ('Draft','Returned') THEN 1 ELSE 0 END) AS missing "+join,values,as_dict=True)[0]
    rows=frappe.db.sql("""SELECT a.employee,a.machine_required,e.employee_name,e.designation,e.department,
        COALESCE(x.supervisor,a.supervisor) AS supervisor,a.supervisor AS team_supervisor,
        COALESCE(NULLIF(a.locked_by,''),NULLIF(x.locked_by,'')) AS locked_by,
        f.name AS entry,f.state,f.captured_by,f.responsible_supervisor,f.revision """+join+' ORDER BY e.employee_name, a.employee LIMIT 500 OFFSET '+str(offset),values,as_dict=True)
    can_capture=site_access(site,'Supervisor',user)
    marks_here=(can_capture or site_access(site,'Verifier',user)) and not teams.project_manager_anywhere(user)
    waiting=set(frappe.get_all('Field Team Request',filters={'employee':['in',[r.employee for r in rows] or ['']],
                                                              'state':'Pending'},pluck='employee')) if rows else set()
    # S3 (#225): whether face_reregistration_request would take this worker from this person, by the server's own
    # rule (face_sync.may_ask_reregistration, on the worker's team supervisor as the request reads it), once per
    # team and department.
    from erpnext_drive_integrations.custom_hr import face_sync
    asks={}
    for row in rows:
        ask=(row.team_supervisor,row.department)
        if ask not in asks:asks[ask]=face_sync.may_ask_reregistration(user,site,*ask)
        row.may_ask_reregistration=asks[ask]
        row.pop('team_supervisor',None)
        own=row.supervisor==user
        row.locked=bool(row.pop('locked_by',None));row.assignment_source='Approver' if row.locked else 'Supervisor'
        if (row.captured_by != user and not can_approve
                and not (row.responsible_supervisor in subteam and row.state != 'Draft')):
            row.entry = None
        row.state = row.state or 'Not recorded'
        row.can_capture = (own and marks_here) or row.supervisor in subteam  # P159: an engineer's own team too
        if departments and row.department and row.department not in departments:
            row.can_capture = False  # their department changed since the team was approved (review, H1)
        # P159: another team's worker of a department this person marks for: marked, flagged for the PM.
        row.other_team = bool(not row.can_capture and marks_here and row.department and row.department in departments)
        row.can_capture = row.can_capture or row.other_team
        row.team_request_pending = row.employee in waiting
        row.can_edit = bool(row.entry and row.captured_by == user and row.state in ('Draft', 'Returned')
                            and (can_capture and row.responsible_supervisor == user
                                 or row.supervisor == row.responsible_supervisor and row.supervisor in subteam))
        row.can_transfer = may_move  # P159: asks for a team change; it waits for approval
        row.pop('responsible_supervisor', None)
        row.pop('captured_by',None)
    attendance_exception.tell_half_day(rows,'entry')  # only where the caller may open the entry
    more=cint(counts.total)>offset+len(rows)
    return dict(workers=rows,total=counts.total,truncated=more,offset=offset,next_offset=offset+len(rows) if more else None,
                attendance_date=details['attendance_date'],missing=cint(counts.missing))


@frappe.whitelist(methods=['GET','POST'])
def entry(name):
    require_user();doc=frappe.get_doc('Field Attendance Entry',name)
    if not seen_by(doc):frappe.throw('You cannot view this record.',frappe.PermissionError)
    fields=['name','employee','employee_name','site','project','attendance_date','shift','attendance_status','state','work_mode','asset',
            'remarks','review_remarks','photo','latitude','longitude','accuracy_m','location_missing','check_in_time','auto_checkout_at','check_out_time','checkout_method','captured_at','captured_by','responsible_supervisor','verified_by','verified_at','verification_method','revision','request_id','attendance','machine_required',
            'face_chosen_by','face_score','face_registration_unconfirmed','hand_photo_check','hand_photo_mismatch',
            'verification_flagged','verification_remarks']
    fields+=['outside_fence','hr_confirmation_required','hr_confirmed_by','hr_confirmed_at']  # owner, 1 December 2026
    fields+=['checkout_outside_fence','captured_by_removed']  # Q5 and G4 (owner, 1 December 2026)
    fields+=['other_team_mark']  # P159: another team's worker, marked by a supervisor of their department
    fields+=['outside_zones']  # P215: outside every zone of the site, kept for review
    result={f:doc.get(f) for f in fields}
    result['captured_by_name']=service.person_name(doc.captured_by)  # 3.5 (#225): who marked it, by name
    result['captured_by_role_word']=service.role_word(doc.captured_by,doc.site)  # NM-1: and what they are there
    result['can_review'] = service.ready_for_approval(doc) and can_review(doc, frappe.session.user)
    result['can_verify'] = doc.state == 'Pending Verification' and can_verify(doc, frappe.session.user)
    # Reject is always offered to a reviewer. There is no Return (owner, 1 December 2026): `can_return` stays in
    # the answer, always false, so an older app that reads it offers no Return.
    result['can_reject'] = result['can_review']
    result['can_return'] = False
    attendance_exception.tell_half_day([result])
    return result


def seen_by(doc, user=None):
    """Who may look at an entry: as before (entry_access), and HR and the admin for an entry whose rejection opened
    an attendance exception, to find the cause (P156)."""
    user = user or frappe.session.user
    return entry_access(doc, user) or attendance_exception.may_see_entry(doc.name, user)


@frappe.whitelist(methods=['GET'])
def entry_photo(name):
    """The attendance photo, for anyone who may view the entry (same check as `entry`). The private file itself
    (/private/files) applies ERPNext's user permissions on Employee, which stop a site's approver from opening another
    employee's photo; this answers from our site rules instead, and only for the file attached to this entry."""
    require_user();doc=frappe.get_doc('Field Attendance Entry',name)
    if not seen_by(doc):frappe.throw('You cannot view this record.',frappe.PermissionError)
    file_name=doc.photo and frappe.db.get_value('File',{'file_url':doc.photo,'is_private':1,
        'attached_to_doctype':'Field Attendance Entry','attached_to_name':doc.name},'name')
    if not file_name:frappe.throw('This record has no photo.',frappe.DoesNotExistError)
    frappe.local.response.update(type='download',filename=f'{doc.name}.jpg',content_type='image/jpeg',
        display_content_as='inline',filecontent=frappe.get_doc('File',file_name).get_content())


def can_review(doc, user):
    return (approval_access(doc, user) and doc.captured_by != user and doc.verified_by != user
            and frappe.db.get_value('Employee', doc.employee, 'user_id') != user
            and not service.verified_before([doc.name], user))


@frappe.whitelist()
def approvals(site,shift=None):
    user=require_user();location=require_site(site,'Approver')
    filters={'site':site}
    from frappe.query_builder import DocType

    entry_table = DocType('Field Attendance Entry')
    eligible = (entry_table.state == 'Verified') | (
        (entry_table.state == 'Submitted') & ((entry_table.verification_required == 0)
                                             | entry_table.verification_required.isnull()))
    if shift:
        details=service.shift_details(location,shift);filters.update(shift=shift,attendance_date=details['attendance_date'])
    query = frappe.qb.from_(entry_table).select(
        'name', 'site', 'employee', 'employee_name', 'attendance_date', 'shift', 'attendance_status', 'state',
        'work_mode', 'asset', 'captured_by', 'submitted_at', 'entry_type', 'captured_offline', 'location_missing',
        'check_in_time', 'accuracy_m', 'verification_required', 'verified_by', 'verification_method', 'revision',
        'face_chosen_by', 'face_score', 'face_registration_unconfirmed', 'hand_photo_check', 'hand_photo_mismatch',
        'verification_flagged', 'other_team_mark', 'responsible_supervisor', 'captured_by_removed',
        'outside_fence', 'outside_zones',  # P215: outside every zone, approved one by one (review_many skips it)
        'photo',  # P315: read only for the `has_photo` flag below; the file path is never sent
        'checkout_outside_fence',  # P313: the app's last warning field, so "Approve all" can show; review_many skips it
    ).where(eligible).where((entry_table.hr_confirmation_required == 0) | entry_table.hr_confirmation_required.isnull())
    for field, value in filters.items():
        query = query.where(entry_table[field] == value)
    docs = query.orderby(entry_table.submitted_at).limit(200).run(as_dict=True)
    people = {}  # NM-1: every person a row shows, by name and role word, each person and site read once
    for field in ('captured_by', 'verified_by', 'responsible_supervisor'):  # 3.5 (#225): `captured_by_name`
        service.with_names(docs, field, cache=people)
    for doc in docs:
        doc.can_review = can_review(doc, user)
        doc['has_photo'] = bool(doc.pop('photo', None))  # P315 (owner): a photo flag per row, never thumbnails
    return docs


@frappe.whitelist()
def verifications(site):
    user = require_user()
    require_site(site, 'Verifier')
    supervisors = supervised_users(site, user)
    if not supervisors:
        return []
    records = frappe.get_all('Field Attendance Entry', filters={
        'site': site, 'state': 'Pending Verification', 'responsible_supervisor': ['in', supervisors],
    }, fields=['name', 'employee_name', 'attendance_date', 'shift', 'attendance_status', 'captured_by', 'revision'],
        order_by='submitted_at asc', limit=200)
    return service.with_names(records, site=site)  # 3.5 (#225); NM-1: the role word at this site


# Request IDs (P103): every save answers with the ID the app sent. The calls that make an entry keep it on the entry;
# the calls that only change one are carried out once per ID (request_log.once). `revision` is the revision the
# person saw: a record that changed since is not decided.
# P157 (owner, 1 December 2026): every write is carried out once per ID, with a fingerprint of what was sent, so a
# resend answers the first answer (`repeated: true`) and the same ID with other content is refused
# (`request_id_mismatch`). The ID is the argument or, without it, the `X-Request-ID` header.
def with_id(result, payload):
    return dict(result, request_id=payload.get('request_id'))


def with_payload_id(payload, header=True):
    """The request ID of a call that takes a `payload`: inside it, or else the `X-Request-ID` header; both sent and
    different is refused (`request_id_mismatch`). A payload that is no object is refused (`payload_invalid`) (P157).
    `header=False` (save_capture): the payload's `request_id` names the entry, not this call, so the header is not
    read or compared."""
    payload = request_log.payload(payload)
    request_id = request_log.given(payload.get('request_id'), header)
    if request_id:
        payload['request_id'] = request_id
    return payload


def _payload_key(name):
    """For the rate limits: the ID a payload call is kept under."""
    def key(kwargs):
        try:
            return request_log.payload(kwargs.get('payload')).get(name)
        except Exception:  # a payload that cannot be read is refused by the call itself
            return None
    return key


@frappe.whitelist(methods=['POST'])
def verify(name, decision, remarks='', revision=None, request_id=None):
    return request_log.once('verify', request_id, lambda: service.verify_entry(name, decision, remarks, revision), name,
                            content=dict(name=name, decision=decision, remarks=remarks, revision=revision))


@frappe.whitelist(methods=['POST'])
def save_capture(payload):
    """Kept once per `capture_id` (the attempt, which a resend sends again with the same payload; the `request_id`
    names the entry and stays the same across a Draft's corrections). A resend answers the first answer with
    `repeated: true`; the same `capture_id` with another payload is refused (`request_id_mismatch`). The header is
    neither read nor compared here (P157 re-review)."""
    payload = with_payload_id(payload, header=False)
    capture_id = payload.get('capture_id')
    out = request_log.once('save_capture', capture_id if isinstance(capture_id, str) else None,
                           lambda: service.capture(payload), content=payload, required=False, header=False)
    return dict(out, request_id=payload.get('request_id'), **({'capture_id': capture_id} if capture_id else {}))


@frappe.whitelist(methods=['POST'])
def submit(name, request_id=None):
    return request_log.once('submit', request_id, lambda: service.submit_entry(name), name, content=dict(name=name))


@frappe.whitelist(methods=['POST'])
def review(name, decision, remarks='', revision=None, request_id=None, cause=None):
    # P316: the cause joins what was sent only when given, so a request kept from before keeps its fingerprint.
    return request_log.once('review', request_id,
                            lambda: service.review_entry(name, decision, remarks, revision, cause=cause), name,
                            content=dict(name=name, decision=decision, remarks=remarks, revision=revision,
                                         **({'cause': cause} if cause else {})))


@frappe.whitelist(methods=['GET'])
def hr_confirmations():
    """A project manager's own check-ins away from the site, waiting for HR or the admin (owner, 1 December 2026)."""
    return service.hr_confirmations()


@frappe.whitelist(methods=['POST'])
def hr_confirm(name, decision, remarks='', revision=None, request_id=None):
    return request_log.once('hr_confirm', request_id, lambda: service.hr_confirm(name, decision, remarks, revision),
                            name, content=dict(name=name, decision=decision, remarks=remarks, revision=revision))


@frappe.whitelist(methods=['POST'])
def review_many(names, decision=None, remarks='', request_id=None, cause=None, site=None):
    """P315: `names` is a list of names or of `{name, revision, decision}`; an entry's own decision wins over
    `decision` (the old form, one decision for the list, works unchanged). `site` (optional, the owner's agent, 20 Dec
    2026): the list is of that site only; an entry of another site that the caller may approve refuses the whole call
    (`mixed_sites`), any other entry is refused on its own (`not_approver`, #457 review). P316: `cause`, only with
    Reject, answers every rejection's exception."""
    content = dict(names=data(names), decision=decision, remarks=remarks)
    if cause:
        content['cause'] = cause  # P316: only when given, so a request kept from before keeps its fingerprint
    if site:
        content['site'] = site  # only when sent: an older app's request is the same as before
    return request_log.once('review_many', request_id,
                            lambda: service.review_many(data(names), decision, remarks, cause=cause, site=site),
                            content=content)


# Attendance exceptions (P156; owner, 1 December 2026): a rejection opens one; HR and the admin review it. Each call
# checks on the server that the person holds a review role (Field Attendance Exception Settings).
@frappe.whitelist(methods=['GET'])
def attendance_exceptions(site=None, state=None, kind=None, cancelled_days=None):
    return attendance_exception.listing(site, state, kind, cancelled_days)


@frappe.whitelist(methods=['GET'])
def attendance_exception_detail(name):
    return attendance_exception.read(name)


@frappe.whitelist(methods=['POST'])
def attendance_exception_review(name, cause=None, action_taken=None, state=None, revision=None, request_id=None,
                                attendance_record=None, correction_reason=None, action_choice=None):
    # P316: the tapped choice joins what was sent only when given, so a request kept from before keeps its fingerprint.
    return request_log.once('attendance_exception_review', request_id,
                            lambda: attendance_exception.review(name, cause, action_taken, state, revision,
                                                                attendance_record, correction_reason, action_choice),
                            content=dict(name=name, cause=cause, action_taken=action_taken, state=state,
                                         revision=revision, attendance_record=attendance_record,
                                         correction_reason=correction_reason,
                                         **({'action_choice': action_choice} if action_choice else {})))


@frappe.whitelist(methods=['GET'])
@face_settings.limited('queue_photo_per_hour', methods=('GET',))
def attendance_exception_photo(name):
    """R17 (P243): the rejected face capture's photo of an open exception, streamed to someone who may review it,
    on the key phone. Refusals: phone_only, not_allowed, no_photo, limit_reached."""
    return attendance_exception.capture_photo(name)


@frappe.whitelist(methods=['POST'])
def attendance_exception_record_day(name, status=None, reason=None, revision=None, attendance_record=None,
                                    request_id=None):
    """R18 (P243): HR records (or links) the exception's worked day from the key phone, while the owner-only
    setting `exception_record_day_on_phone` is yes. Kept once per `request_id`."""
    return request_log.once('attendance_exception_record_day', request_id,
                            lambda: attendance_exception.record_day(name, status, reason, revision, attendance_record),
                            content=dict(name=name, status=status, reason=reason, revision=revision,
                                         attendance_record=attendance_record))


@frappe.whitelist(methods=['GET'])
def attendance_days_approved(day=None, site=None, start=0, limit=20):
    """P24 (owner, 23 December 2026): the approved days of one `day` that HR may open to cancel one: `days[]` (`name`,
    `revision`, `employee`, `employee_name`, `site`, `site_label`, `shift`, `attendance_date`, `state`) and `more`. The HR Head
    every site's, an HR Exec their sites'. No photo, no place. Refusals: not_allowed, day_invalid, paging_invalid."""
    return attendance_exception.approved_days(day, site, start, limit)


@frappe.whitelist(methods=['GET'])
def attendance_day_cancelled(name=None):
    """P24 (owner, 23 December 2026): the one day HR cancelled, for its own worker, from the notice: a row as in
    `attendance_days_approved`. No photo, no place. Refusals: not_allowed."""
    return attendance_exception.cancelled_day(name)


@frappe.whitelist(methods=['POST'])
def attendance_day_cancel(name, what=None, cause=None, reason=None, revision=None, request_id=None):
    """P24: HR cancels a wrong approved day (`what`: `not_there`, or `half_day`, which records a Half Day in the same
    step) from the key phone, until payroll. Kept once per `request_id`."""
    return request_log.once('attendance_day_cancel', request_id,
                            lambda: attendance_exception.cancel_day(name, what, cause, reason, revision), name,
                            content=dict(name=name, what=what, cause=cause, reason=reason, revision=revision))


# The daily attendance closing (P416; owner, 29 December 2026): the phone and the computer page use the same three calls.
@frappe.whitelist(methods=['GET'])
def attendance_closing(day=None, site=None, state=None, start=0, limit=None):
    """The people without attendance, by day and site, for HR; a project manager looks at their own sites' (`hr` false,
    no reasons). Refusals: not_allowed, day_invalid, state_unknown, paging_invalid."""
    return closing.listing(day, site, state, start, limit)


@frappe.whitelist(methods=['POST'])
def attendance_closing_enter(name, status=None, reason=None, revision=None, leave_type=None, request_id=None):
    """HR settles one person's day (`status`: Present, Half Day, Absent, or On Leave with `leave_type`, which asks for the
    leave). On the computer, and on the key phone while `attendance_closing_on_phone` is yes. Kept once per
    `request_id`."""
    return request_log.once('attendance_closing_enter', request_id,
                            lambda: closing.enter(name, status, reason, revision, leave_type),
                            content=dict(name=name, status=status, reason=reason, revision=revision,
                                         leave_type=leave_type))


@frappe.whitelist(methods=['POST'])
def attendance_closing_late_seen(name, revision=None, request_id=None):
    """HR has seen the mark that arrived after they entered the day; the day stays. Kept once per `request_id`."""
    return request_log.once('attendance_closing_late_seen', request_id, lambda: closing.late_seen(name, revision),
                            content=dict(name=name, revision=revision))


@frappe.whitelist(methods=['POST'])
def self_check_in(payload):
    """Kept once per `request_id` (P157): a resend answers the full first answer with `repeated: true`. With a
    send-only token (BG-1b) only a check-in taken without signal (`offline: true`); else `send_only`."""
    payload = with_payload_id(payload)
    from erpnext_drive_integrations.custom_hr import send_token
    send_token.check_offline_check_in(payload)
    request_id = payload.get('request_id')
    if not isinstance(request_id, str) or not request_log.ID.fullmatch(request_id):
        return with_id(service.self_capture(payload), payload)  # refused there with its code (request_id_needed)
    return request_log.once('self_check_in', request_id, lambda: service.self_capture(payload), content=payload)


@frappe.whitelist(methods=['POST'])
def self_correct(payload):
    """Put a returned own check-in right and send it again (P122). A correction kept on the phone without signal and
    sent later carries `made_at` and `clock_offset_s` (late_save; owner, 6 December 2026, OUT-1 item 3): refused
    `too_old_to_save` past `late_save_max_days`; its location is judged against the time it was made."""
    payload = with_payload_id(payload)
    from erpnext_drive_integrations.custom_hr import send_token
    # BG-S6: sent with the send-only token, signed by the phone key when it was saved (`late_signed`,
    # `late_signature`); the signature is never part of the request's content, whichever credential sends it (BG-S5).
    # P217 (S10), BG-S11 and O4: a correction kept without signal (`offline`, `made_at`) that carries no own signature
    # is proven by its late signature alone, from either credential: one fingerprint, not two.
    late = None
    if (not payload.get('signed') and payload.get(send_token.LATE_SIGNED) and payload.get('offline')
            and late_save.sent(payload.get('made_at'))):
        late = send_token.late_document('self_correct', payload, payload.get(send_token.LATE_SIGNED),
                                        payload.get(send_token.LATE_SIGNATURE))
    else:
        send_token.check_late_signature('self_correct', payload, payload.get(send_token.LATE_SIGNED),
                                        payload.get(send_token.LATE_SIGNATURE))
    send_token.without_signature(payload)
    made = late_save.stamp('self_correct', payload.get('request_id'), payload.get('made_at'),
                           payload.get('clock_offset_s'))
    return request_log.once('self_correct', payload.get('request_id'),
                            lambda: service.self_correct(payload, made=made, late=late), payload.get('name'),
                            content=payload, made_on_phone_at=made)


@frappe.whitelist(methods=['POST'])
def self_check_out(payload):
    """With a send-only token (BG-S1) only a check-out taken without signal (`offline: true`), signed by the phone key
    when it was taken (BG-S6, `late_signed`, `late_signature`); else `send_only`."""
    payload = with_payload_id(payload)
    from erpnext_drive_integrations.custom_hr import send_token
    send_token.check_offline_check_out(payload)
    send_token.check_late_signature('self_check_out', payload, payload.get(send_token.LATE_SIGNED),
                                    payload.get(send_token.LATE_SIGNATURE))
    send_token.without_signature(payload)
    return request_log.once('self_check_out', payload.get('request_id'), lambda: service.self_checkout(payload),
                            payload.get('name'), content=payload)


@frappe.whitelist(methods=['GET'])
def request_status(request_id):
    """What happened to one of my own request IDs (P103): the calls made with it and the entry it made."""
    require_user()
    return request_log.status(request_id)


@frappe.whitelist(methods=['GET'])
def my_attendance(month=None):
    """The person's own check-ins (newest first), for My HR: the newest 100, or with `month` (`YYYY-MM`, S-A on #225)
    every check-in of that month (at most 500)."""
    user=require_user()
    filters={'entry_type':'Self'}
    if month not in (None,''):
        try:
            filters['attendance_date']=['between',list(leave.month_range(month))]
        except leave.Invalid as error:
            leave.stop(error)
    employee=frappe.db.get_value('Employee',{'user_id':user,'status':'Active'},'name')
    if not employee:return []
    filters['employee']=employee
    return attendance_exception.tell_half_day(frappe.get_all('Field Attendance Entry',filters=filters,
        fields=['name','site','shift','attendance_date','state','check_in_time','auto_checkout_at','check_out_time','checkout_method','captured_offline','location_missing','revision',
                'review_remarks','attendance'],order_by='attendance_date desc, check_in_time desc',limit=500 if 'attendance_date' in filters else 100))


# Leave from the phone (P145; S-A on #225): the person's own Leave Application, as them (leave.py).
@frappe.whitelist(methods=['POST'])
def leave_apply(payload):
    """Ask for leave: a draft Leave Application with status Open for the person's own employee record, once per
    `request_id`; a request kept without signal carries `made_at` and `clock_offset_s` (late_save)."""
    payload=with_payload_id(payload)
    user=require_user()
    made=late_save.stamp('leave_apply',payload.get('request_id'),payload.get('made_at'),payload.get('clock_offset_s'))
    return request_log.once('leave_apply',payload.get('request_id'),lambda:leave.apply(payload,user),
                            lambda answer:answer.get('name'),reference_doctype=leave.LEAVE,
                            # The request itself, not when it was made: a resend kept later (another made_at) is a repeat.
                            content={k:v for k,v in payload.items() if k not in ('made_at','clock_offset_s')},
                            made_on_phone_at=made)


@frappe.whitelist(methods=['POST'])
def leave_cancel(name,modified=None,request_id=None,made_at=None,clock_offset_s=None):
    """Withdraw one's own request while it is still an Open draft (status Cancelled); `modified`: the version read."""
    user=require_user()
    made=late_save.stamp('leave_cancel',request_id,made_at,clock_offset_s)
    return request_log.once('leave_cancel',request_id,lambda:leave.cancel(name,modified,user),name,
                            reference_doctype=leave.LEAVE,content=dict(name=name,modified=modified),made_on_phone_at=made)


@frappe.whitelist(methods=['GET'])
def my_leave(start=0,limit=50):
    """The person's own leave requests, newest first, in pages (`start`, `limit` up to 100)."""
    return leave.mine(require_user(),start,limit)


@frappe.whitelist(methods=['POST'])
def move(employees,site,destination,scope,shift,remarks=''):
    # P159: no direct moves; an HR Exec's (HR Head's, admin's) ongoing move becomes team requests (see transfer).
    return service.transfer(data(employees),site,destination,scope,shift,remarks)


# Team requests (P159; owner, 1 December 2026): the HR Exec of the project (or the HR Head or the admin) asks for a
# worker's first team or a change; the approver the approval screen names decides it.
@frappe.whitelist(methods=['POST'])
def team_request(payload):
    payload=data(payload)
    employees=payload.get('employees') or [payload.get('employee')]
    return request_log.once('team_request',payload.get('request_id'),lambda:{'requests':teams.request(
        data(employees),payload.get('site'),payload.get('supervisor'),payload.get('remarks') or '',
        department=payload.get('department'))},content=payload)


@frappe.whitelist(methods=['GET'])
def team_requests(site=None,state=None):
    return teams.requests(site,state)


@frappe.whitelist(methods=['POST'])
def team_request_decide(name,decision,remarks='',version=None,request_id=None):
    # A repeated request ID answers only the same decision of the same request (teams.same_decision).
    return teams.same_decision(request_log.once('team_request_decide',request_id,
        lambda:teams.decide(name,decision,remarks,version),name,reference_doctype='Field Team Request',
        content=dict(name=name,decision=decision,version=version)),name,decision)


@frappe.whitelist(methods=['GET'])
def approval_settings():
    """Who approves what (P159): the approval screen's items with their approver, and the items fixed in the code."""
    require_user()
    from erpnext_drive_integrations.custom_hr import approval_rules
    values=teams.settings()
    return dict(items=[dict(key=k,label=label,approver=values[k],default=default) for k,label,default in approval_rules.ITEMS],
                fixed=[dict(key=k,label=label,approver=who) for k,label,who in approval_rules.FIXED])


@frappe.whitelist()
def setup_options():
    require_manager()
    users=frappe.get_all('User',filters={'enabled':1,'user_type':'System User'},fields=['name','full_name'],limit=500)
    for u in users:
        roles=frappe.get_roles(u.name)
        u.supervisor='Field Supervisor' in roles;u.approver='Field Attendance Approver' in roles
    return dict(companies=frappe.get_all('Company',fields=['name'],limit=200),
        projects=frappe.get_all('Project',fields=['name','project_name','company'],limit=500),
        shifts=frappe.get_all('Shift Type',fields=['name','start_time','end_time'],limit=100),users=users,
        assets=frappe.get_all('Asset',filters={'docstatus':['<',2]},fields=['name','asset_name','company'],limit=1000))


@frappe.whitelist(methods=['POST'])
def create_shifts(reason=None,request_id=None):
    """The two standard shifts. From the admin's key phone (need 10 on #225): an approval with `reason` and
    `request_id`, recorded (admin_phone.site_change); from a computer as before."""
    from erpnext_drive_integrations.custom_hr import admin_phone
    if admin_phone.on_phone():
        return request_log.once('create_shifts',request_id,lambda:admin_phone.site_change('create_shifts',reason,_create_shifts),
            content=dict(reason=reason))
    require_manager()
    return _create_shifts()


def _create_shifts():
    for name,start,end in [('Day Shift','07:00:00','19:00:00'),('Night Shift','19:00:00','07:00:00')]:
        if not frappe.db.exists('Shift Type',name):
            frappe.get_doc(dict(doctype='Shift Type',name=name,start_time=start,end_time=end,enable_auto_attendance=0)).insert(ignore_permissions=True)
    return {'created_or_existing':['Day Shift','Night Shift']}


@frappe.whitelist(methods=['POST'])
def save_site(payload,reason=None,request_id=None):
    """Make or change a site. From the admin's key phone (need 10 on #225): an approval with `reason` and
    `request_id`, recorded (admin_phone.site_change); from a computer as before. The site's own checks apply either
    way (guards: `pm_also_marks`)."""
    from erpnext_drive_integrations.custom_hr import admin_phone
    if admin_phone.on_phone():
        return request_log.once('save_site',request_id,lambda:admin_phone.site_change('save_site',reason,lambda:_save_site(payload,phone=True)),
            content=dict(payload=payload,reason=reason))
    require_manager()
    return _save_site(payload)


def _save_site(payload,phone=False):
    """Make or change a site (admin_phone.write_site: the version check, `enabled` kept)."""
    from erpnext_drive_integrations.custom_hr import admin_phone
    return admin_phone.write_site(data(payload),phone)


@frappe.whitelist()
def unassigned(search='',site=None):
    # P159: the HR Exec of the site (with `site`), the HR Head and the admin, who ask for a new worker's first team.
    user=require_user()
    if not (is_manager(user) or teams.is_hr_head(user) or (site and teams.may_request(site,user))):
        service.stop('Only the HR Exec of the project, the HR Head or the admin sets up teams.','not_allowed',frappe.PermissionError)
    join="""FROM `tabEmployee` e LEFT JOIN `tabField Worker Assignment` a ON a.employee=e.name
        WHERE e.status='Active' AND a.name IS NULL AND (e.user_id IS NULL OR e.user_id='')
        AND (e.employee_name LIKE %s OR e.name LIKE %s)"""
    values=('%'+str(search or '')[:100]+'%','%'+str(search or '')[:100]+'%')
    if site:
        join+=' AND e.company=%s';values+=(frappe.db.get_value('Field Site',site,'company'),)
    rows=frappe.db.sql('SELECT e.name,e.employee_name,e.company,e.designation,e.department '+join+' ORDER BY e.employee_name LIMIT 500',values,as_dict=True)
    waiting=set(frappe.get_all('Field Team Request',filters={'employee':['in',[r.name for r in rows] or ['']],'state':'Pending'},pluck='employee')) if rows else set()
    for row in rows:row.team_request_pending=row.name in waiting
    total=frappe.db.sql('SELECT COUNT(*) '+join,values)[0][0]
    return dict(workers=rows,total=total,truncated=total>500)


@frappe.whitelist(methods=['POST'])
def enroll(employees,site,supervisor,machine_required=None,locked=0):
    # P159: a new worker's first team is asked for and waits for approval (teams.request); `locked` is gone. The
    # machine setting is the admin's: not given, the worker's own is kept (review M5).
    return teams.request(sorted(set(data(employees))),site,supervisor,'',
        None if machine_required in (None,'') else cint(machine_required))


@frappe.whitelist(methods=['GET','POST'])
def my_records():
    user=require_user()
    sites=sorted(set(site_ids(user,'Supervisor')) | set(site_ids(user,'Verifier')))
    if not sites:return []
    return frappe.get_all('Field Attendance Entry',filters={'captured_by':user,'site':['in',sites]},fields=['name','employee','employee_name','site','shift','attendance_date','state','review_remarks'],order_by='modified desc',limit=100)


# Face attendance for field teams (P95). Templates leave the server only sealed to an attested phone (P135,
# face_phone.py); see face_service.py. Rate limits per person (P125): a face search is a lookup against the project,
# so nobody may run it without bound; the numbers are admin settings since P135 (Field Face Settings, face_settings.py).
@frappe.whitelist(methods=['POST'])
@face_settings.limited('enrol_per_hour', 'face_enrol', lambda kwargs: kwargs.get('request_id'))
def face_enrol(employee,photos,consent,live_step=None,override_reason=None,points=None,straight_on=None,request_id=None):
    # Optional for older apps: `request_id`, so a resend after a lost answer gets the first answer and registers
    # nothing again, nor replaces the consent just recorded (P157, owner 1 December 2026).
    from erpnext_drive_integrations.custom_hr import face_service
    return request_log.once('face_enrol', request_id,
                            lambda: face_service.enrol(employee,data(photos),data(consent),live_step,override_reason,
                                                       data(points),straight_on in (True,1,'1','true')),
                            content=dict(employee=employee,photos=data(photos),consent=data(consent),live_step=live_step,
                                         override_reason=override_reason,points=data(points),straight_on=straight_on))


def _identify_key(kwargs):
    """For the rate limit: the key face_identify keeps the call under (a pick under `<attempt_id>:pick`)."""
    attempt_id = kwargs.get('attempt_id')
    return f'{attempt_id}:pick' if attempt_id and kwargs.get('employee') else attempt_id


@frappe.whitelist(methods=['POST'])
@face_settings.limited('identify_per_hour', 'face_identify', _identify_key, header=False)
def face_identify(site,photo,shift=None,live_step=None,employee=None,attempt_id=None,points=None,session_attempts=None):
    # Kept once per `attempt_id` (P157 review): a pick sent again counts once towards the picks and hand-mark limits,
    # and the project manager is told once. A pick (`employee`) needs its `attempt_id`, and is kept under
    # `<attempt_id>:pick`, so it may reuse the attempt ID of the face check before it (P157 re-review).
    from erpnext_drive_integrations.custom_hr import face_service
    if employee and not attempt_id:
        request_log.refuse('A picked worker needs the attempt’s identifier. Update the app.', 'attempt_id_needed')
    out = request_log.once('face_identify', attempt_id if isinstance(attempt_id, str) and attempt_id else None,
                           lambda: face_service.identify(site,photo,shift,live_step,employee,attempt_id,data(points),
                                                         data(session_attempts)),
                           content=dict(site=site,photo=photo,shift=shift,live_step=live_step,employee=employee,
                                        points=data(points),session_attempts=data(session_attempts)),
                           required=False, header=False, part='pick' if employee else None)
    out.pop('request_id', None)  # kept under the attempt_id; the answer is the check's as before
    return out


@frappe.whitelist(methods=['GET'])
def face_sites():
    from erpnext_drive_integrations.custom_hr import face_service
    return face_service.sites_for_faces()


@frappe.whitelist(methods=['GET'])
def face_people(site):
    from erpnext_drive_integrations.custom_hr import face_service
    return face_service.people(site)


@frappe.whitelist(methods=['GET'])
def face_agreement():
    from erpnext_drive_integrations.custom_hr import face_service
    return face_service.agreement()


@frappe.whitelist(methods=['GET'])
def face_registrations_pending(site=None):
    from erpnext_drive_integrations.custom_hr import face_service
    return face_service.registrations_to_confirm(site)


@frappe.whitelist(methods=['GET'])
def face_registrations_list(start=0, limit=20):
    """P290: every first face registration, newest first, for HR (HR Manager, HR User) only; paged. Answers
    `registrations[]` (each with `site` and its name `site_label`) and `more`. Refusals: not_allowed, paging_invalid."""
    from erpnext_drive_integrations.custom_hr import face_service
    return face_service.registrations_list(start, limit)


@frappe.whitelist(methods=['POST'])
def face_registration_decide(employee,decision,reason=None,version=None,request_id=None):
    # Optional for older apps: `version` (the waiting registration the person opened) and `request_id` (a repeat
    # gets the first answer) (P135, owner 1 December 2026).
    from erpnext_drive_integrations.custom_hr import face_service
    return request_log.once('face_registration_decide', request_id,
                            lambda: face_service.confirm_registration(employee,decision,reason,version),
                            content=dict(employee=employee,decision=decision,reason=reason,version=version))


@frappe.whitelist(methods=['POST'])
def face_withdraw(employee,reason,remarks=None):
    from erpnext_drive_integrations.custom_hr import face_service
    return face_service.withdraw(employee,reason,remarks)


# Face capture queue (P95): team photographs sent without choosing the worker; see face_queue.py.
@frappe.whitelist(methods=['POST'])
@face_settings.limited('capture_per_hour', 'face_capture', _payload_key('capture_id'), header=False)
def face_capture(payload):
    # Kept once per `capture_id`, as save_capture (P157).
    from erpnext_drive_integrations.custom_hr import face_queue
    payload = request_log.payload(payload)
    capture_id = payload.get('capture_id')
    out = request_log.once('face_capture', capture_id if isinstance(capture_id, str) else None,
                           lambda: face_queue.add(payload), content=payload, required=False, header=False)
    out.pop('request_id', None)  # kept under the capture_id; the answer names the capture as before
    return out


@frappe.whitelist()
def face_queue_pending(site):
    from erpnext_drive_integrations.custom_hr import face_queue
    return face_queue.pending(site)


@frappe.whitelist()
def face_queue_mine(site):
    from erpnext_drive_integrations.custom_hr import face_queue
    return face_queue.mine(site)


@frappe.whitelist(methods=['GET'])
@face_settings.limited('queue_photo_per_hour', methods=('GET',))
def face_queue_photo(name):
    """P217 (S10, O10, O11): a waiting capture's photo, streamed to the site's project manager on the key phone, who
    must open it before approving (`face_queue_resolve` refuses `photo_not_seen`). Refusals: phone_only, approve_off,
    not_allowed, no_photo, limit_reached."""
    from erpnext_drive_integrations.custom_hr import face_queue
    return face_queue.photo(name)


@frappe.whitelist(methods=['POST'])
def face_queue_resolve(name,employee=None,work_mode='Not applicable',asset=None,remarks='',request_id=None):
    # Optional `request_id` (P157): a resend answers the first answer, not "already decided".
    from erpnext_drive_integrations.custom_hr import face_queue
    return request_log.once('face_queue_resolve', request_id,
                            lambda: face_queue.resolve(name,employee,work_mode,asset,remarks),
                            content=dict(name=name,employee=employee,work_mode=work_mode,asset=asset,remarks=remarks))


@frappe.whitelist(methods=['POST'])
def face_queue_reject(name,reason,request_id=None):
    from erpnext_drive_integrations.custom_hr import face_queue
    return request_log.once('face_queue_reject', request_id, lambda: face_queue.reject(name,reason),
                            content=dict(name=name,reason=reason))


# Device and presence security (P172; owner, 2 December 2026): see presence.py and docs/guides/device-and-presence.md.
@frappe.whitelist(methods=['POST'])
def check_in_cue():
    """One random step (blink, turn_left or turn_right) for the next own check-in, from the key phone only; valid for
    `expires_in_s` (setting check_in_cue_seconds), once. Refusals: phone_only."""
    from erpnext_drive_integrations.custom_hr import presence
    require_user()
    return presence.issue_cue()


@frappe.whitelist(methods=['POST'])
def phone_heartbeat(network=None):
    """The key phone's heartbeat for the network rule, every check_minutes: the server keeps the address it sees for
    the phone's request (every other request of the phone counts too) and signs out each second device of the person
    on another network. `network`: optional, the app's own fingerprint of its network (1 to 200 characters), kept for
    the review. Not signed by the key (every signature needs a fingerprint): the phone's own sign-in authenticates it
    until the owner chooses a stronger binding. Refusals: phone_only, network_needed."""
    from erpnext_drive_integrations.custom_hr import presence
    require_user()
    return presence.heartbeat(network)


# P288 (owner, 17 December 2026): site fence entry and exit times to support a missed check-in claim; see
# fence_times.py and docs/guides/fence-times.md.
@frappe.whitelist(methods=['POST'])
def fence_event(site=None, kind=None, at=None, clock_offset_s=None, accuracy_m=None, request_id=None, mock=None):
    """The key phone entered (`kind` `entered`) or left (`left`) the fence of the person's own `site` at `at` (the
    phone's ISO time; `clock_offset_s` as a late save; `accuracy_m` optional; `mock` 1 when the phone said the location
    was made up). No position is sent. Also under the send-only token. Kept once per request ID. Answers `name` only.
    Refusals: fence_times_off, phone_only, mock_location, not_allowed, agreement_needed, not_your_site, outside_shift,
    fence_invalid, time_invalid, time_future, too_old_to_save, clock_invalid, request_id_needed, request_id_mismatch."""
    from erpnext_drive_integrations.custom_hr import fence_times
    return fence_times.record(site, kind, at, clock_offset_s, accuracy_m, request_id, mock)


@frappe.whitelist(methods=['POST'])
def fence_claim(day=None, reason=None, request_id=None):
    """"I was at the site but missed my check-in": the person's own Attendance Request (On Duty, `day`) as a draft
    with `reason` (5 to 1,000 letters), for their approver to decide. Answers `name`, `day` and `events` (the person's
    own fence times of that day). Refusals: fence_times_off, not_allowed, agreement_needed, day_invalid, day_too_old, reason_needed,
    reason_too_long, checked_in_that_day, duplicate, request_id_needed, request_id_mismatch, and Frappe HR's own."""
    from erpnext_drive_integrations.custom_hr import fence_times
    return fence_times.claim(day, reason, request_id)


@frappe.whitelist(methods=['GET'])
def fence_day(employee=None, day=None):
    """A person's fence times of one `day` under review (their missed check-in claim still waits), for HR and their
    shift request approver on record. Answers `employee`, `day`, `claim` and `events` (site, site_label, kind, at,
    accuracy_m, received_at). Refusals: not_found, day_invalid, day_too_old, not_allowed, not_under_review."""
    from erpnext_drive_integrations.custom_hr import fence_times
    return fence_times.day(employee, day)


# The send-only token (BG-1b; owner, 6 December 2026): see send_token.py and docs/guides/device-and-presence.md.
@frappe.whitelist(methods=['POST'])
def send_token_issue():
    """A send-only token for sending, while the phone is locked or the app closed, what the phone already made
    (header `X-Unformat-Send-Token`). Only from the key phone's own app sign-in; replaces the person's live one.
    Answers `token` (once; the server keeps only its digest), `header`, `expires_at`, `max_days` and `calls`.
    Refusals: phone_only, key_suspended, key_check_unavailable, send_only."""
    from erpnext_drive_integrations.custom_hr import send_token
    require_user()
    return send_token.issue()


@frappe.whitelist(methods=['POST'])
def send_token_revoke():
    """End the send-only token: under the token itself that one, from a signed-in session every live one of the
    person (the app calls it at sign-out). Answers `ended`."""
    from erpnext_drive_integrations.custom_hr import send_token
    require_user()
    return send_token.revoke()


@frappe.whitelist(methods=['POST'])
def pn_join(request_id=None):
    """P241: the key phone's single-use join key for the private network, as the signed-in person, signed by the phone
    key like a decision (`X-Signed-Decision` over this call, `request_id` and the exact body). Answers `key` (once;
    never kept), `control_url`, `server_address` (100.x.y.z:port) and `expires_in` (seconds). Off unless the owner
    switched it on (`private_network`, B71). Refusals: private_network_off, phone_only, the signature's codes,
    key_check_unavailable, key_suspended, private_network_not_allowed, too_many_joins, sign_in_ending,
    control_unavailable, send_only."""
    from erpnext_drive_integrations.private_network import phone
    require_user()
    return phone.join()


# The kill switch (P183; owner, 4 December 2026): see kill_switch.py and docs/guides/phone-approvals.md.
@frappe.whitelist(methods=['GET'])
def my_sessions():
    """The signed-in person's other sessions on this site (every device but the key phone): `sessions` (each `id`,
    `device`: `qr`, `tablet`, `apple` or `other`, `started`, `last_used`) and `count`. No address. From the key phone
    only. Refusals: phone_only."""
    from erpnext_drive_integrations.custom_hr import kill_switch
    require_user()
    return kill_switch.listing()


@frappe.whitelist(methods=['POST'])
def end_other_sessions(request_id=None):
    """End every other session of the signed-in person; the phone stays signed in. Answers `ended` (as
    `my_sessions` gives them), `not_ended` (`signin_service`, `other_apps`, `tablet_block`), `tablet_blocked` and
    `cancelled_requests`.
    Once per request ID. From the key phone only. Refusals: phone_only."""
    from erpnext_drive_integrations.custom_hr import kill_switch
    require_user()
    return request_log.once('end_other_sessions', request_id, kill_switch.end, content={})


@frappe.whitelist(methods=['POST'])
def tablet_allow(user, reason, request_id=None):
    """The admin allows a person's tablet again after their kill switch blocked it, with a reason (5 to 1,000
    characters). On the admin's key phone; never one's own. Refusals: not_allowed, own_request, reason_needed,
    not_found, signin_service_error, phone_only, no_check_in."""
    from erpnext_drive_integrations.custom_hr import kill_switch
    require_user()
    return request_log.once('tablet_allow', request_id, lambda: kill_switch.allow_tablet(user, reason), user,
                            content=dict(user=user, reason=reason))


# The admin's phone screens (owner, 6 December 2026): see admin_tools.py and docs/guides/device-and-presence.md.
@frappe.whitelist(methods=['POST'])
def person_block(user, reason, request_id=None):
    """The admin blocks one person now, with a reason (5 to 1,000 characters): their face phones are revoked, their
    phone key suspended at the sign-in service and all their sessions ended. Answers `code` (`done` or `partly`),
    `user` and `steps` (`face_phones`, `phone_key`, `sessions`, `chat`, each `outcome` `done`, `nothing_to_do` or `failed`
    with a `code`; `chat` also `not_set_up`). On the admin's key phone; never oneself, and another admin only while a second admin with an
    enrolled key is left. Refusals: not_allowed, own_request, reason_needed, not_found, last_admin,
    signin_service_error, phone_only, no_check_in."""
    from erpnext_drive_integrations.custom_hr import admin_tools
    require_user()
    return request_log.once('person_block', request_id, lambda: admin_tools.block_person(user, reason), user,
                            content=dict(user=user, reason=reason))


@frappe.whitelist(methods=['GET'])
def person_block_state(user):
    """For the admin's phone, read only: whether an administrator blocked this person. Answers `user` and `blocked`; when blocked also
    `blocked_by` (a name), `blocked_at`, `reason` (null when it is not known), `block` (what `person_unblock` takes) and `may_unblock` (false
    for one's own account and while an administrator is paused). Refusals: not_allowed, phone_only, not_found."""
    from erpnext_drive_integrations.custom_hr import admin_tools
    require_user()
    return admin_tools.block_state(user)


@frappe.whitelist(methods=['POST'])
def person_unblock(user, block, reason, request_id=None):
    """The admin lets a blocked person in again, with a reason (5 to 1,000 characters): the blocks that `block` names end (from
    `person_block_state`) and the phone key works again. Answers `code` (`done`, or `nothing_to_do` when no block stands), `user`, and
    `key_still_suspended` true when HR's suspension stays. Only with signal, on the admin's key phone, never oneself. Refusals: not_allowed,
    own_request, reason_needed, not_found, newer_block, admin_paused, signin_service_error, in_progress, phone_only, no_check_in, away_today,
    key_suspended."""
    from erpnext_drive_integrations.custom_hr import admin_tools
    require_user()
    return request_log.once('person_unblock', request_id, lambda: admin_tools.unblock_person(user, block, reason), user,
                            content=dict(user=user, block=block, reason=reason))


@frappe.whitelist(methods=['GET'])
def admin_face_phones():
    """For the admin's phone, read only: `items` (each `name`, `user`, `full_name`, `state`, `face_granted`,
    `attested_at`, `last_contact`, `revoked_at`, `revoked_by`, `revoked_reason`, `revoked_kind`, `lifted`,
    `lifted_by`, `lifted_at`, `lift_reason`) and `count`; `name` is what `face_phone_revoke` and `face_phone_lift`
    take. Capped at 500. Refusals: not_allowed, phone_only."""
    from erpnext_drive_integrations.custom_hr import admin_tools
    require_user()
    return admin_tools.face_phone_list()


@frappe.whitelist(methods=['GET'])
def admin_request_trace(user=None, phone=None, limit=None, device=None):
    """TR-1, for the admin's phone, read only: the newest app request outcomes of one person (`user`), or with `phone`
    (a Field Face Phone name) that person's phone sign-ins; `device` (phone, tablet, qr, apple) keeps one device kind.
    Answers `person` (`user`, `full_name`, `role_word`), `phone`, `device`, `items` (each `at`, `device`, `call`,
    `code`, `http_status`, `request_id`, `app_version`; newest first), `count`, `limit` (default 50, at most 200)
    and `keep_days`. No values, places or other people's names. Refusals: not_allowed, phone_only, person_needed,
    not_found, phone_mismatch, device_invalid, limit_invalid."""
    from erpnext_drive_integrations.custom_hr import admin_tools
    require_user()
    return admin_tools.request_trace(user, phone, limit, device)


@frappe.whitelist(methods=['GET'])
def admin_blocked_tablets():
    """For the admin's phone, read only: the people whose tablet key is blocked (`items`: `user`, `full_name`,
    `since`, `reason`; `count`); `user` is what `tablet_allow` takes. Refusals: not_allowed, phone_only,
    signin_service_error (the sign-in service could not be read)."""
    from erpnext_drive_integrations.custom_hr import admin_tools
    require_user()
    return admin_tools.blocked_tablets()


# The admin's jobs from the key phone (P242, needs 8, 9, 10 on #225): see admin_phone.py.
@frappe.whitelist(methods=['GET'])
def admin_users(search=None):
    """For the admin's phone, read only: `items` (each `user`, `full_name`, `enabled`, `roles`, `admin`, `own`),
    `count`, `limit` (500) and `assignable` (the roles `admin_role_set` may give or take). `search` matches the user or
    the name. Refusals: not_allowed, phone_only."""
    from erpnext_drive_integrations.custom_hr import admin_phone
    require_user()
    return admin_phone.users(search)


@frappe.whitelist(methods=['POST'])
def admin_role_set(user, role, action, reason, request_id=None):
    """The admin gives (`action` add) or takes (remove) one `role` from the allowed list, with a `reason` (5 to 1,000
    characters). Answers `code` (`done` or `nothing_to_do`), `user`, `role`, `action`, `roles`. On the admin's key
    phone; never one's own account, Administrator or Guest; never the last admin. Refusals: not_allowed, own_request,
    reason_needed, not_found, action_invalid, role_not_allowed, last_admin, role_profile, phone_only, no_check_in,
    away_today, key_suspended."""
    from erpnext_drive_integrations.custom_hr import admin_phone
    require_user()
    return request_log.once('admin_role_set', request_id, lambda: admin_phone.set_role(user, role, action, reason),
                            user, reference_doctype='User',
                            content=dict(user=user, role=role, action=action, reason=reason))


@frappe.whitelist(methods=['POST'])
def admin_user_enable(user, enabled, reason, request_id=None):
    """The admin switches an account off (`enabled` 0; its sessions here end too) or on (1), with a `reason`. Answers
    `code` (`done` or `nothing_to_do`), `user`, `enabled`. On the admin's key phone; never one's own account,
    Administrator or Guest; never the last admin. Refusals: not_allowed, own_request, reason_needed, not_found,
    action_invalid, last_admin, phone_only, no_check_in, away_today, key_suspended."""
    from erpnext_drive_integrations.custom_hr import admin_phone
    require_user()
    return request_log.once('admin_user_enable', request_id, lambda: admin_phone.set_enabled(user, enabled, reason),
                            user, reference_doctype='User', content=dict(user=user, enabled=enabled, reason=reason))


@frappe.whitelist(methods=['GET'])
def admin_settings(page=None):
    """For the admin's phone, read only: `pages` (each `page` and `items`: `key`, `label`, `value`, `default`,
    `range`, `owner_only`, `may_change`) and `owner`. Pages: app, face, signup, approvals, exceptions, crash,
    notifications. Refusals: not_allowed, phone_only, page_unknown."""
    from erpnext_drive_integrations.custom_hr import admin_phone
    require_user()
    return admin_phone.settings(page)


@frappe.whitelist(methods=['POST'])
def admin_setting_set(page, key, value=None, reason=None, request_id=None, before=None, computer_request=None):
    """The admin changes one setting (`page`, `key`, `value`; empty means the default), with a `reason`, through the
    page's own checks; `before` (the value as read, as text) when sent must still be the stored one. Answers `code`
    `done`, `page`, `key`, `value`. On the admin's key phone; a security setting by the owner only. Refusals:
    not_allowed, reason_needed, page_unknown, setting_unknown, owner_only, setting_invalid, stale_decision, phone_only,
    no_check_in, away_today, key_suspended. `computer_request` (P364): the ID scanned from the admin's computer; only
    exactly that waiting change is then saved, once (`computer_changes.confirm`). Refusals then also: change_gone,
    change_not_yours, change_mismatch, computer_signed_out, signature_needed, not_saved."""
    from erpnext_drive_integrations.custom_hr import admin_phone
    require_user()
    if computer_request is not None:
        return request_log.once(
            'admin_setting_set', request_id,
            lambda: computer_changes.confirm(computer_request, page, key, value, reason, before),
            content=dict(page=page, key=key, value=value, reason=reason, before=before,
                         computer_request=computer_request))
    return request_log.once('admin_setting_set', request_id,
                            lambda: admin_phone.change_setting(page, key, value, reason, before),
                            content=dict(page=page, key=key, value=value, reason=reason, before=before))


# Admin work on a computer, confirmed on the key phone (P364): see computer_changes.py. None of these saves a setting.
@frappe.whitelist(methods=['GET'])
def computer_list(list_name, page=None, search=None):
    """For the admin's computer, read only: `settings` (`pages` as `admin_settings`; `page` optional; `may_change` false
    for every security setting) or `people` (as `admin_users`; `search`). Refusals: computer_only, sign_in_again,
    not_allowed, list_unknown, page_unknown."""
    require_user()
    return computer_changes.lists(list_name, page, search)


@frappe.whitelist(methods=['POST'])
@computer_changes.limited(60, 'POST')
def computer_change_start(page, key, value=None, reason=None):
    """The admin's computer starts a change of one setting: `change` (the one-time ID), `qr` (the code as SVG), `state`,
    `expires_in_s`, `page`, `key`, `value` (as the page's checks leave it; empty is answered as the default), `before`,
    `reason` (as stored). No setting is saved. Refusals: computer_only, sign_in_again, not_allowed, reason_needed,
    text_not_allowed, page_unknown, setting_unknown, owner_only, setting_invalid, nothing_to_change, qr_unavailable,
    signature_needed, in_progress, limit_reached."""
    require_user()
    return computer_changes.start(page, key, value, reason)


@frappe.whitelist(methods=['GET'])
def computer_change_status(change):
    """For the computer that started it: `state` (waiting, done, cancelled, expired), `because` (saved, cancelled,
    replaced, not_me), `expires_in_s`, `page`, `key`, `value`, `before`. Refusals: computer_only, sign_in_again,
    not_allowed, change_unknown."""
    require_user()
    return computer_changes.status(change)


@frappe.whitelist(methods=['POST'])
def computer_change_cancel(change):
    """For the computer that started it, Cancel; answers as `computer_change_status`. Same refusals, and in_progress."""
    require_user()
    return computer_changes.cancel(change)


@frappe.whitelist(methods=['GET'])
@computer_changes.limited(120, 'GET')
def computer_change(change):
    """For the admin's key phone, read only: the change scanned from the computer: `page`, `key`, `label`, `before`,
    `value`, `default`, `range`, `reason`, `started_at`, `computer_signed_in_at`, `expires_in_s`. To confirm it, call
    `admin_setting_set` with exactly these values and `computer_request`. Refusals: phone_only, not_allowed,
    change_gone, change_not_yours, computer_signed_out, stale_decision, limit_reached."""
    require_user()
    return computer_changes.show(change)


@frappe.whitelist(methods=['POST'])
@computer_changes.limited(120, 'POST')
def computer_change_stop(change, request_id=None):
    """The admin's key phone, "Not me": the change is stopped and the admins and the owners are told. Answers `code`
    `done`. Refusals: phone_only, not_allowed, change_gone, change_not_yours, in_progress, limit_reached."""
    require_user()
    return request_log.once('computer_change_stop', request_id, lambda: computer_changes.stop(change),
                            content=dict(change=change))


# Approve on the phone, started on a computer (P183): see phone_requests.py.
@frappe.whitelist(methods=['GET'])
def phone_pending():
    """What the signed-in person started on a computer or tablet and must decide on this phone: `items` (each `mark`,
    `doctype`, `name`, `action`, `about`, `version`, `pushed_at`, `from`) and `count`, oldest first. From the key
    phone only. Refusals: phone_only."""
    from erpnext_drive_integrations.custom_hr import phone_requests
    require_user()
    return phone_requests.pending()


@frappe.whitelist(methods=['GET'])
def phone_request_status(doctype, name):
    """For the computer: what happened to the approval it sent to the phone for this document: `state` (`waiting`,
    `done`, `cancelled`, `expired`, `none`), `pushed_at`, `pushes`, `closed_at`, `resend_after_s`."""
    from erpnext_drive_integrations.custom_hr import phone_requests
    require_user()
    return phone_requests.status(doctype, name)


@frappe.whitelist(methods=['POST'])
def phone_request_resend(doctype, name):
    """For the computer, "Send again". Refusals: no_request, too_soon."""
    from erpnext_drive_integrations.custom_hr import phone_requests
    require_user()
    return phone_requests.resend(doctype, name)


@frappe.whitelist(methods=['POST'])
def phone_request_cancel(doctype, name):
    """For the computer, Cancel. Refusals: no_request."""
    from erpnext_drive_integrations.custom_hr import phone_requests
    require_user()
    return phone_requests.cancel(doctype, name)


@frappe.whitelist(methods=['GET'])
def presence_incidents(state=None):
    """The incidents (a person away today who acted) this person may decide: HR and the admin."""
    # Since 27 December 2026 HR only: an administrator gets an empty list (`presence.may_decide_incident`).
    from erpnext_drive_integrations.custom_hr import presence
    require_user()
    return presence.incidents(state)


@frappe.whitelist(methods=['POST'])
def presence_incident_decide(name, decision, reason, version=None, request_id=None):
    """Suspend (HR confirms: the key is suspended), Clear (legitimate) or, later, Lift an incident, with a reason; HR or the admin, never the person; on the key
    phone. Refusals: decision_invalid, reason_needed, not_found, not_allowed, changed, decided, signin_service_error,
    phone_only, no_check_in."""
    # Since 27 December 2026 HR only, no administrator (`presence.may_decide_incident`).
    from erpnext_drive_integrations.custom_hr import presence
    return request_log.once('presence_incident_decide', request_id,
                            lambda: presence.decide_incident(name, decision, reason, version), name,
                            content=dict(name=name, decision=decision, reason=reason, version=version))


# ---------- HR's work for other people from the key phone (P2xx, R29; custom_hr/hr_writes.py) ----------
# Every write: HR only, never one's own record, a signed decision, a reason, once per `request_id`.

@frappe.whitelist(methods=['POST'])
def hr_leave_apply(employee, payload, reason=None, request_id=None):
    """HR asks for leave for an employee: a new Open Leave Application, decided by their leave approver. Refusals:
    not_allowed, own_record, owner_record, not_found, leave_type_needed, leave_dates_needed, leave_dates_invalid,
    leave_approver_invalid, you_are_their_approver, reason_needed, reason_too_long, payroll_done, refused (Frappe HR's
    own sentence), the signature's."""
    return request_log.once('hr_leave_apply', request_id, lambda: hr_writes.leave_apply(employee, payload, reason),
                            content=dict(employee=employee, payload=payload, reason=reason))


@frappe.whitelist(methods=['POST'])
def hr_leave_allocate(employee, payload, reason=None, request_id=None):
    """HR gives an employee days of a kind of leave for a period (a submitted Leave Allocation; owner's answer Q5 on
    #383); when the employee's counted total (every allocation of any kind whose period overlaps, with these days) is
    above `leave_allocation_second_approver_days` (0: off) it stays a draft for a second HR Manager (`pending_second`
    true, `custom_second_approver_pending` on the draft, `hr_leave_allocation_decide`). Refusals: second_approver_not_ready, not_allowed, own_record,
    owner_record, not_found, leave_type_needed, leave_dates_needed, leave_dates_invalid, days_invalid, reason_needed,
    reason_too_long, refused (Frappe HR's own sentence), the signature's."""
    return request_log.once('hr_leave_allocate', request_id, lambda: hr_writes.leave_allocate(employee, payload, reason),
                            content=dict(employee=employee, payload=payload, reason=reason))


@frappe.whitelist(methods=['POST'])
def hr_leave_allocation_decide(name, decision, modified=None, reason=None, request_id=None):
    """A second HR Manager approves or rejects a leave allocation waiting for them (`pending_second`, the setting
    `leave_allocation_second_approver_days`; Q5 on #383). Refusals: not_allowed, raised_by_you, own_record,
    owner_record, not_found, not_pending, decision_unknown, changed, reason_needed, reason_too_long, refused, the
    signature's."""
    return request_log.once('hr_leave_allocation_decide', request_id,
                            lambda: hr_writes.allocation_decide(name, decision, modified, reason),
                            name, reference_doctype=hr_writes.ALLOCATION,
                            content=dict(name=name, decision=decision, modified=modified, reason=reason))


@frappe.whitelist(methods=['POST'])
def hr_leave_cancel(name, modified=None, reason=None, request_id=None):
    """HR withdraws an Open leave request or cancels a submitted one (Frappe's Cancel permission decides). Answers
    `already` true when it was cancelled already. Refusals: not_found, own_record, owner_record, changed, leave_decided, not_allowed,
    reason_needed, payroll_done, refused."""
    return request_log.once('hr_leave_cancel', request_id, lambda: hr_writes.leave_cancel(name, modified, reason),
                            name, reference_doctype=hr_writes.LEAVE,
                            content=dict(name=name, modified=modified, reason=reason))


@frappe.whitelist(methods=['POST'])
def hr_attendance_mark(employee, attendance_date, status, reason=None, request_id=None):
    """HR marks an office employee's day (a submitted Attendance), only while the owner's `hr_attendance_on_phone` is
    yes. Refusals: hr_attendance_off, field_managed, attendance_exists (with `attendance_record`), day_invalid,
    status_unknown, wfh_not_approved, own_record, owner_record, not_found, reason_needed, payroll_done, status_changed,
    refused."""
    return request_log.once('hr_attendance_mark', request_id,
                            lambda: hr_writes.attendance_mark(employee, attendance_date, status, reason),
                            content=dict(employee=employee, attendance_date=attendance_date, status=status,
                                         reason=reason))


@frappe.whitelist(methods=['POST'])
def hr_attendance_correct(name, status, modified=None, reason=None, request_id=None):
    """HR corrects a submitted day: cancelled and amended with the new status, only while the owner's
    `hr_attendance_on_phone` is yes. Refusals: hr_attendance_off, field_managed, not_submitted, nothing_to_do, changed,
    status_unknown, wfh_not_approved, own_record, owner_record, not_found, reason_needed, payroll_done, status_changed,
    refused."""
    return request_log.once('hr_attendance_correct', request_id,
                            lambda: hr_writes.attendance_correct(name, status, modified, reason),
                            name, reference_doctype=hr_writes.ATTENDANCE,
                            content=dict(name=name, status=status, modified=modified, reason=reason))


@frappe.whitelist(methods=['GET'])
def hr_employee_contact(employee):
    """An employee's emergency contact, addresses, mobile and personal mail with `modified`, `own` and `owner_record`,
    read as HR; with the linked account `user_id`, `link_counts`, `linked_by`, `link_source` (stamp, history, maker,
    changed, unstamped), `user_enabled`, `user_other_records` and `may_relink` (#391)."""
    return hr_writes.contact(employee)


@frappe.whitelist(methods=['POST'])
def hr_employee_contact_save(employee, modified=None, values=None, reason=None, request_id=None):
    """HR changes an employee's emergency contact, addresses, mobile and personal mail (only hr_writes.CONTACT_FIELDS);
    a changed mobile answers `number_check_needed`. Refusals: field_not_allowed, too_long, mobile_invalid,
    mobile_taken, email_invalid, mail_taken, nothing_to_do, changed, own_record, owner_record, not_found, reason_needed, refused."""
    return request_log.once('hr_employee_contact_save', request_id,
                            lambda: hr_writes.contact_save(employee, modified, values, reason),
                            employee, reference_doctype=hr_writes.EMPLOYEE,
                            content=dict(employee=employee, modified=modified, values=values, reason=reason))


@frappe.whitelist(methods=['POST'])
def hr_employee_relink(employee, modified=None, reason=None, user_id=None, request_id=None):
    """The HR Head (an account the owner named in hr_link_trusted_users, or the Administrator) stamps a staff
    record's link to its user again, so it counts for HR's requests (#391, link_untrusted); any status; `user_id` is
    the account the page showed. Answers employee, user_id. Refusals: not_allowed (not a trusted account), own_record,
    owner_record, not_found, no_user_linked, changed (another `modified` or `user_id`), reason_needed, refused, the
    signature's."""
    return request_log.once('hr_employee_relink', request_id,
                            lambda: hr_writes.relink(employee, modified, reason, user_id),
                            employee, reference_doctype=hr_writes.EMPLOYEE,
                            content=dict(employee=employee, modified=modified, reason=reason, user_id=user_id))


# ---------- HR's requests for other people from the key phone (Q6 on #383; custom_hr/hr_requests.py) ----------
# Every write: HR only, never one's own or an owner's record, a signed decision, a reason, once per `request_id`.

@frappe.whitelist(methods=['POST'])
def hr_request_make(employee, doctype, payload, reason=None, request_id=None):
    """HR makes a Compensatory Leave Request, an Attendance Request or a Shift Assignment for another employee, as a
    draft the person's approver on record decides (HR when they have none). Refusals: kind_unknown, not_allowed,
    own_record, owner_record, not_found, you_are_their_approver, no_one_else_decides (nobody but the caller could ever
    decide it: no approver on record and no other HR person who did not shape who approves), history_off (the change
    history of employees, users, departments or that kind of request is off, so who approves or who changed it cannot
    be checked), no_employee (the caller's
    user has no employee record: a day off or attendance request), link_untrusted (the caller's employee record was linked
    by someone other than the HR Head or the admin), leave_type_needed, shift_type_needed, dates_needed,
    dates_invalid, day_invalid, field_managed, wfh_not_approved, duplicate, payroll_done, reason_needed,
    reason_too_long, refused (Frappe HR's own sentence), the signature's."""
    from erpnext_drive_integrations.custom_hr import hr_requests
    return request_log.once('hr_request_make', request_id,
                            lambda: hr_requests.make(employee, doctype, payload, reason),
                            lambda answer: answer.get('name'), reference_doctype=doctype,
                            content=dict(employee=employee, doctype=doctype, payload=payload, reason=reason))


@frappe.whitelist(methods=['GET'])
def hr_request_outcome(doctype, name):
    """Where a request stands, read by HR or by a holder of the role Request Approver (an approver on record without an
    HR role, their own people's requests only; P291): `state` (`waiting`, `approved`, `rejected`, `withdrawn`, `cancelled` or
    `closed`) with the closing `reason`, `docstatus`, `modified`; a waiting one also `you_decide` and `why_not` (the
    refusal code a decide by the caller would get, or none; no_one_else_decides when nobody at all could decide it;
    history_off when who approves cannot be checked; no_employee when the caller's user has no employee record; link_untrusted when its link was not set by the HR Head
    or the admin).
    Refusals: kind_unknown, not_allowed."""
    from erpnext_drive_integrations.custom_hr import hr_requests
    return hr_requests.outcome(doctype, name)


@frappe.whitelist(methods=['POST'])
def hr_request_decide(doctype, name, decision, modified=None, reason=None, request_id=None):
    """The person's approver on record (the leave approver for a Compensatory Leave Request, the shift request approver
    for an Attendance Request; HR when they have none, and for a Shift Assignment; the same on the Desk's Submit and
    Discard) approves (submits) or rejects (the draft kept, discarded, the reason a Comment) a waiting request. A caller
    neither HR nor the approver gets not_allowed whether or not an approver exists. Refusals: kind_unknown, not_allowed,
    not_their_approver, self_appointed_approver (the caller changed who approves the person: the approver field or the
    department, or the department rows that supply the approvers), history_off, no_employee, link_untrusted, raised_by_you, own_record, owner_record,
    not_pending, decision_unknown, changed, duplicate,
    payroll_done, reason_needed, reason_too_long, refused, the signature's."""
    from erpnext_drive_integrations.custom_hr import hr_requests
    return request_log.once('hr_request_decide', request_id,
                            lambda: hr_requests.decide(doctype, name, decision, modified, reason),
                            name, reference_doctype=doctype,
                            content=dict(doctype=doctype, name=name, decision=decision, modified=modified, reason=reason))


@frappe.whitelist(methods=['POST'])
def hr_request_cancel(doctype, name, modified=None, reason=None, request_id=None):
    """HR withdraws a draft request (kept, discarded; only the one who asked for it, under any account) or the one who
    decides it cancels a submitted one (the approver on record, HR when none; never one who shaped it; the same on the
    Desk's Cancel; Frappe's Cancel permission decides too); answers `already` true when it was closed already.
    Refusals: kind_unknown, not_allowed, own_record, owner_record, not_their_approver, self_appointed_approver,
    raised_by_you, history_off, no_employee, link_untrusted,
    changed, payroll_done, reason_needed, reason_too_long, refused, the signature's."""
    from erpnext_drive_integrations.custom_hr import hr_requests
    return request_log.once('hr_request_cancel', request_id,
                            lambda: hr_requests.cancel(doctype, name, modified, reason),
                            name, reference_doctype=doctype,
                            content=dict(doctype=doctype, name=name, modified=modified, reason=reason))
