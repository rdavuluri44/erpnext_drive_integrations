"""Rollback-only integration checks against the installed Frappe/HRMS version.
Creates synthetic users/employees; never uses real photographs or marks real attendance.
"""
import base64,io,json,uuid,os
from datetime import timedelta
from pathlib import Path
import frappe
from frappe.utils import now_datetime,nowdate,add_days,get_datetime
from frappe.utils.password import encrypt
from erpnext_drive_integrations.custom_hr import app_settings,service,api,attendance_exception,teams,face_service,face_attempts,face_offline
from erpnext_drive_integrations.custom_hr.access import entry_access


ENGINE='erpnext_drive_integrations.custom_hr.integration_tests.StandInEngine'


class StandInEngine:
    """Every photograph gives the same numbers and a live face: enough for the own check-in's face check (P172)
    without a face model. Usable only inside this check's own run."""
    model_id='field-stand-in-1'
    def examine(self,jpeg_bytes):
        return self.embed(jpeg_bytes),0.99
    def embed(self,jpeg_bytes):
        if not frappe.flags.get('field_integration_test'):raise ValueError('the stand-in engine works only inside its own test run')
        return [1.0,0.0,0.0,0.0]


def run():
    app_settings.require_test_tier()
    original,previous_face=frappe.session.user,frappe.conf.get('custom_hr_face')
    token='ft'+uuid.uuid4().hex[:10]
    files=[];checks=[];test_users=[]
    def check(label,condition):
        assert condition,label
        checks.append(label)
    def denied(label,fn):
        try:fn()
        except (frappe.ValidationError,frappe.PermissionError,frappe.AuthenticationError):checks.append(label);return
        raise AssertionError(label+' was not rejected')
    def user(label,roles):
        name=f'{token}-{label}@example.net'  # P220: Frappe refuses `.invalid` outside tests
        d=frappe.get_doc(dict(doctype='User',email=name,first_name='FIELD TEST '+label,enabled=1,user_type='System User',send_welcome_email=0,roles=[{'role':r} for r in roles]))
        d.flags.no_welcome_mail=True;d.insert(ignore_permissions=True);test_users.append(name);return name
    def worker(label,**kw):
        # Made by the admin, whoever the check is acting as (P159: only the HR Exec, the HR Head or the admin asks for a
        # first team).
        current=frappe.session.user;frappe.set_user('Administrator')
        try:return new_worker(label,**kw)
        finally:frappe.set_user(current)
    def new_worker(label,**kw):
        values=dict(doctype='Employee',first_name='FIELD TEST '+label,gender=gender,department=department,date_of_birth='1990-01-01',date_of_joining=add_days(nowdate(),-10),company=company,status='Active',custom_field_attendance_required=1,custom_field_initial_site=site.name,custom_field_initial_supervisor=a,custom_field_machine_required=1)
        values.update(kw)
        employee=frappe.get_doc(values).insert(ignore_permissions=True)
        # P159: a new worker's first team waits as a team request; approved here at once, as the face-queue check does.
        waiting=teams.pending_for(employee.name)
        if waiting:
            teams.apply(frappe.get_doc(teams.REQUEST,waiting.name),'Administrator')
            frappe.db.set_value(teams.REQUEST,waiting.name,'state',teams.rules.APPROVED)
        # P155: a worker without a registered face is not marked.
        register(employee.name)
        return employee
    def register(employee):
        # A synthetic confirmed registration (made-up numbers, no photograph, rolled back with the rest): the face-queue
        # check enrols through its stand-in engine, which gives every photo the same numbers, so it could register
        # only one worker of this check.
        consent=face_service.save_doc(frappe.get_doc(dict(doctype=face_service.CONSENT,employee=employee,status='Active',agreement_version='synthetic',
            language='English',accepted_at=now_datetime(),recorded_by='Administrator',identity_checked_by='Administrator')))
        face_service.save_doc(frappe.get_doc(dict(doctype=face_service.ENROLMENT,employee=employee,site=site.name,model_id=StandInEngine.model_id,angle_count=1,
            consent=consent.name,enrolled_by='Administrator',enrolled_at=now_datetime(),
            templates=encrypt(json.dumps([[1.0,0.0,0.0,0.0]])))))
    def matched(employee,at=None):
        # P155: a `matched` team mark needs the server's own match of this worker by the person marking (face_identify);
        # recorded here as that match, at `at` for an offline mark.
        attempt=uuid.uuid4().hex
        face_attempts.record(employee,face_offline.MATCH,at or now_datetime(),False,'Online',frappe.session.user,site=site.name,
                             attempt_id=attempt,outcome='match')
        return attempt
    frappe.set_user('Administrator')
    try:
        company=frappe.get_all('Company',pluck='name',limit=1)[0]
        gender=frappe.get_all('Gender',pluck='name',limit=1)[0]
        # P220 follow-up: P159's team rule refuses a worker without a department (no_department); the supervisors and
        # engineers mark for this one.
        department=frappe.get_doc(dict(doctype='Department',department_name='FIELD TEST '+token,company=company)).insert(ignore_permissions=True).name
        other_department=frappe.get_doc(dict(doctype='Department',department_name='FIELD TEST OTHER '+token,company=company)).insert(ignore_permissions=True).name
        a=user('a',['Field Supervisor','Field Attendance Approver'])
        b=user('b',['Field Supervisor']);c=user('c',['Field Supervisor'])
        boss=user('boss',['Field Attendance Approver'])
        hr=user('hr',['HR Manager'])  # P156: reviews attendance exceptions
        outsider=user('outside',['Field Attendance Approver'])
        day=frappe.get_doc(dict(doctype='Shift Type',name=token+' Day',start_time='08:00:00',end_time='20:00:00',enable_auto_attendance=0)).insert(ignore_permissions=True)
        night=frappe.get_doc(dict(doctype='Shift Type',name=token+' Night',start_time='20:00:00',end_time='08:00:00',enable_auto_attendance=0)).insert(ignore_permissions=True)
        project=frappe.get_doc(dict(doctype='Project',project_name=token,company=company,status='Open')).insert(ignore_permissions=True)
        site=frappe.get_doc(dict(doctype='Field Site',site_name=token,company=company,project=project.name,day_shift=day.name,night_shift=night.name,enabled=1,maximum_accuracy_m=200,
            members=[{'user':u,'team_role':r,'enabled':1,'department':department if r=='Supervisor' else None} for u,r in [(a,'Supervisor'),(b,'Supervisor'),(c,'Supervisor'),(boss,'Approver'),(hr,'HR Exec')]])).insert(ignore_permissions=True)
        # Owner, 1 December 2026: a site's project manager cannot also be its supervisor or engineer.
        site.append('members',{'user':a,'team_role':'Approver','enabled':1})
        denied('the same person cannot be the project manager and a supervisor of a site',lambda:site.save(ignore_permissions=True))
        site.reload()
        w=worker('one');w2=worker('two');w3=worker('three')
        details=service.shift_details(site,day.name)
        from PIL import Image
        buf=io.BytesIO();Image.new('RGB',(160,160),(230,235,230)).save(buf,'JPEG')
        photo='data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode()
        def payload(employee):return dict(employee=employee,site=site.name,shift=day.name,request_id=uuid.uuid4().hex,capture_id=uuid.uuid4().hex,
            revision=0,attendance_status='Present',work_mode='Standby',remarks='Synthetic integration check',photo=photo,
            latitude=17,longitude=78,accuracy_m=10,gps_captured_at=str(now_datetime()),chosen_by='matched',attempt_id=matched(employee))
        frappe.set_user(outsider)
        denied('an account without a site or an employee may not use the app (P134)',api.bootstrap)
        frappe.set_user(b)
        check('every site of the bootstrap says whether a present mark needs a photograph (P134)',
              all(s['team_photo_required'] is True for s in api.bootstrap()['sites']))
        # P159: a supervisor of the worker's department may mark another team's worker (flagged); one of another
        # department may not. Here b marks for another department while trying.
        brow=frappe.get_all('Field Site Member',filters={'parent':site.name,'user':b,'team_role':'Supervisor'},pluck='name')[0]
        frappe.db.set_value('Field Site Member',brow,'department',other_department,update_modified=False)
        denied('a supervisor of another department cannot capture',lambda:service.capture(payload(w.name)))
        frappe.db.set_value('Field Site Member',brow,'department',department,update_modified=False)
        frappe.set_user(a)
        denied('a team mark with a made-up location is refused (P136)',lambda:service.capture(dict(payload(w.name),mock_location=1)))
        p=payload(w.name);saved=service.capture(p)
        doc=frappe.get_doc('Field Attendance Entry',saved['name']);files.append(doc.photo)
        check('new evidence stays draft',doc.state=='Draft' and not doc.attendance)
        check('private photo attached',doc.photo.startswith('/private/files/') and frappe.db.get_value('File',{'file_url':doc.photo},'is_private')==1)
        frappe.set_user(b)
        check('peer cannot read private photograph',not frappe.get_doc('File',{'file_url':doc.photo}).has_permission('read'))
        frappe.set_user(a)
        again=service.capture(p)
        check('capture retry is idempotent',again['name']==saved['name'] and again['revision']==saved['revision'])
        service.submit_entry(doc.name)
        check('submission does not create attendance',not frappe.db.exists('Attendance',{'custom_field_entry':doc.name}))
        denied('submitter cannot self approve',lambda:service.review_entry(doc.name,'Approve'))
        frappe.set_user(outsider)
        denied('other site cannot approve',lambda:service.review_entry(doc.name,'Approve'))
        check('other site cannot read evidence',not entry_access(frappe.get_doc('Field Attendance Entry',doc.name),outsider))
        frappe.set_user(boss)
        # No sending back to correct anywhere (owner, 1 December 2026; P156).
        denied('Return is refused at every site',lambda:service.review_entry(doc.name,'Return','Check remarks'))
        check('the refusal carries the code older apps know',frappe.local.response.get('code')=='return_off')
        denied('a decision on an older revision is refused',lambda:service.review_entry(doc.name,'Reject','',revision=0))
        check('the refused decisions changed nothing',frappe.db.get_value('Field Attendance Entry',doc.name,'state')=='Submitted')
        # An entry returned before 1 December 2026 is still corrected and sent again as before.
        frappe.db.set_value('Field Attendance Entry',doc.name,'state','Returned')
        frappe.set_user(a)
        p2=payload(w.name);p2.update(name=doc.name,request_id=doc.request_id,revision=frappe.db.get_value('Field Attendance Entry',doc.name,'revision'),photo=None,remarks='Corrected test remark')
        saved=service.capture(p2);service.submit_entry(doc.name)
        frappe.set_user(boss)
        rid='rq'+uuid.uuid4().hex
        approved=api.review(doc.name,'Approve',request_id=rid)
        check('the answer carries the request ID',approved['request_id']==rid and not approved.get('repeated'))
        # A rejection is final (owner, 30 November 2026): a reason, no HR attendance, and no new capture over it.
        wr=worker('rejected');frappe.set_user(a);rp=payload(wr.name);rejected=service.capture(rp);service.submit_entry(rejected['name'])
        frappe.set_user(boss)
        # P156 (owner, 1 December 2026): a rejection needs no reason and opens one attendance exception.
        answer=service.review_entry(rejected['name'],'Reject','')
        check('approver rejects without a reason',answer['state']=='Rejected')
        check('a rejected entry makes no HR attendance',not frappe.db.exists('Attendance',{'custom_field_entry':rejected['name']}))
        exc=answer.get('exception')
        check('the rejection opens an attendance exception and names it',
              exc and frappe.db.get_value('Field Attendance Exception',exc,['entry','state','rejected_by'])==(rejected['name'],'Open',boss))
        check('a repeated rejection opens no second exception',
              service.review_entry(rejected['name'],'Reject','')['exception']==exc
              and frappe.db.count('Field Attendance Exception',{'entry':rejected['name']})==1)
        check('HR is told, with no name in the text',frappe.db.exists('Notification Log',{'for_user':hr,'document_name':exc})
              and wr.employee_name not in (frappe.db.get_value('Notification Log',{'for_user':hr,'document_name':exc},'subject') or ''))
        frappe.set_user(a)
        denied('the supervisor who marked it cannot review the exception',lambda:api.attendance_exception_review(exc,'Supervisor','Talked to them','Closed'))
        frappe.set_user(hr)
        check('HR lists the open exception',exc in [r['name'] for r in api.attendance_exceptions()])
        check('HR may open the rejected entry',api.entry(rejected['name'])['name']==rejected['name'])
        denied('HR does not review a rejection (P159: the project manager does)',lambda:api.attendance_exception_review(exc,'Supervisor','Talked to them','Closed'))
        # The worker did work after all: HR records the day itself, and the project manager links it (P159).
        day_of=frappe.db.get_value('Field Attendance Entry',rejected['name'],'attendance_date')
        hr_day=frappe.get_doc(dict(doctype='Attendance',employee=wr.name,company=company,attendance_date=day_of,status='Present')).insert(ignore_permissions=True)
        frappe.set_user(boss)
        denied('closing needs a cause',lambda:api.attendance_exception_review(exc,None,'Talked to them','Closed'))
        denied('a link needs its reason',lambda:api.attendance_exception_review(exc,attendance_record=hr_day.name))
        denied('a draft is not linked',lambda:api.attendance_exception_review(exc,attendance_record=hr_day.name,correction_reason='The site log shows the worker'))
        frappe.set_user(hr);hr_day.submit();frappe.set_user(boss)
        linked=api.attendance_exception_review(exc,attendance_record=hr_day.name,correction_reason='The site log shows the worker')
        check('the project manager links the attendance HR recorded, with the reason',linked['attendance_record']==hr_day.name and linked['state']=='Under review')
        closed=api.attendance_exception_review(exc,'Supervisor','Talked to the supervisor','Closed',revision=linked['revision'],request_id='rq'+uuid.uuid4().hex)
        check('the project manager closes the exception with a cause and the action taken',closed['state']=='Closed' and closed['attendance_record']==hr_day.name)
        denied('a closed exception is final',lambda:api.attendance_exception_review(exc,None,'more'))
        frappe.set_user('Administrator')
        # A supervisor who marked many workers by hand opens one review, once in seven days (P155 calls this).
        review=attendance_exception.open_supervisor_review(a,site.name,6,20,30,add_days(now_datetime(),-7),now_datetime())
        check('a supervisor review opens an exception without an entry',
              frappe.db.get_value('Field Attendance Exception',review,['kind','entry','supervisor'])==('Supervisor review',None,a))
        check('at most one supervisor review in seven days',attendance_exception.open_supervisor_review(a,site.name,7,20,35,add_days(now_datetime(),-7),now_datetime())==review)
        frappe.set_user(hr)
        frappe.set_user(a)
        denied('a rejected entry cannot be captured again',lambda:service.capture(dict(payload(wr.name),name=rejected['name'],revision=frappe.db.get_value('Field Attendance Entry',rejected['name'],'revision'))))
        frappe.local.response.pop('code',None)
        denied('a rejected entry cannot be sent again',lambda:service.submit_entry(rejected['name']))
        check('because a rejection is final',frappe.local.response.get('code')=='rejected_final')
        frappe.set_user(boss)  # the repeated request below is the approver's own
        again=api.review(doc.name,'Approve',request_id=rid)
        check('the same request ID answers the first answer',again.get('repeated') and again['attendance']==approved['attendance'])
        check('what happened to my request',api.request_status(rid)['found'][0]['state_now']=='Approved')
        frappe.set_user(a)
        denied('a request ID of someone else is refused',lambda:api.submit(doc.name,request_id=rid))
        check('nobody sees what someone else did with an ID',api.request_status(rid)['found']==[])
        # RS-1: a row written down long ago without its answer (its call ended) answers not_received; status (a GET)
        # leaves it, and a resend through `once` removes it.
        lost='rq'+uuid.uuid4().hex
        row=frappe.get_doc(dict(doctype='App Request',request_id=lost,user=a,method='self_check_in'))
        row.flags.field_service=True
        row.insert(ignore_permissions=True)
        frappe.db.set_value('App Request',row.name,'creation',add_days(now_datetime(),-1),update_modified=False)
        check('an abandoned request ID answers not_received',api.request_status(lost)['state']=='not_received')
        check('and status writes nothing',frappe.db.exists('App Request',row.name))
        frappe.set_user(boss)
        check('approval creates submitted HR attendance',frappe.db.get_value('Attendance',approved['attendance'],'docstatus')==1)
        check('approved attendance retains Project dimension',frappe.db.get_value('Attendance',approved['attendance'],'custom_field_project')==project.name)
        check('approval retry does not duplicate',service.review_entry(doc.name,'Approve')['attendance']==approved['attendance'])
        check('one official attendance record',frappe.db.count('Attendance',{'custom_field_entry':doc.name})==1)
        attendance=frappe.get_doc('Attendance',approved['attendance'])
        frappe.set_user('Administrator')
        denied('direct cancellation blocked',attendance.cancel)
        # P159 (owner, 1 December 2026): nobody moves a worker directly. The HR Exec (or the HR Head or the admin) asks
        # for an ongoing team change, which waits for its approver; a move for one shift is gone (another supervisor of
        # the worker's department marks them instead, flagged).
        frappe.set_user(b)
        denied('a supervisor cannot move workers',lambda:service.transfer([w2.name],site.name,c,'Ongoing',day.name))
        frappe.set_user(boss)
        denied('the project manager cannot move workers',lambda:service.transfer([w2.name],site.name,c,'Ongoing',day.name))
        frappe.set_user(hr)
        denied('nobody moves a worker for one shift',lambda:service.transfer([w2.name],site.name,c,'This shift',night.name))
        asked=service.transfer([w2.name],site.name,c,'Ongoing',day.name)
        check('HR asks for a team change, which moves nobody yet',asked['pending'] and not asked['moved']
              and service.assignment(w2.name)[0].supervisor==a)
        frappe.set_user(boss)
        change=frappe.get_doc(teams.REQUEST,asked['requested'][0])
        teams.decide(change.name,'Approve','Synthetic check',change.revision)
        check('the approved team change moves the worker',service.assignment(w2.name)[0].supervisor==c)
        frappe.set_user('Administrator')
        w4=worker('four',custom_field_initial_supervisor=b,custom_field_machine_required=0)
        frappe.set_user('Administrator')
        ud=frappe.get_doc('User',c);ud.enabled=0
        denied('supervisor cannot be disabled with workers',lambda:ud.save(ignore_permissions=True))
        bad=frappe.get_doc('Field Worker Assignment',{'employee':w4.name});bad.supervisor=a
        denied('direct assignment write blocked',lambda:bad.save(ignore_permissions=True))
        denied('required worker cannot be imported without supervisor',lambda:worker('unassigned',custom_field_attendance_required=0,custom_field_initial_site=None,custom_field_initial_supervisor=None))
        initial=worker('import',custom_field_attendance_required=1,custom_field_initial_site=site.name,custom_field_initial_supervisor=b)
        check('employee import creates assignment atomically',frappe.db.exists('Field Worker Assignment',{'employee':initial.name,'supervisor':b}) is not None)
        frappe.set_user(boss)
        roster=api.team(site.name,day.name)
        check('approver roster returns all assigned active workers',roster['total']==6)  # five, and the one whose entry was rejected
        check('approver pending queue empty after approval',api.approvals(site.name)==[])
        frappe.set_user(b)
        # P159: a peer's workers of the supervisor's department are listed too, marked as another team's.
        check('supervisor roster marks peers\' workers as another team',all(r.supervisor==b or r.other_team for r in api.team(site.name,day.name)['workers']))
        frappe.set_user('Administrator')
        check('assignment audit preserved',frappe.db.count('Field Assignment Event',{'site':site.name})>=7)
        # Self check-in (owner, 22 November 2026): Staff members check in themselves with a selfie inside the
        # site's fence; the site's approvers approve, one by one or in bulk; offline captures keep a corrected time.
        frappe.set_user('Administrator')
        staff=user('staff',[])
        staff_employee=frappe.get_doc(dict(doctype='Employee',first_name='FIELD TEST staff',gender=gender,date_of_birth='1990-01-01',date_of_joining=add_days(nowdate(),-10),
            company=company,status='Active',user_id=staff,custom_field_attendance_required=0)).insert(ignore_permissions=True)
        # P172: every own check-in checks the selfie against the person's registered face, here with the stand-in engine.
        frappe.flags.field_integration_test=True
        frappe.conf['custom_hr_face']={'engine':ENGINE}
        register(staff_employee.name)
        site.reload();site.latitude=17;site.longitude=78;site.radius_m=500
        site.append('members',{'user':staff,'team_role':'Staff','enabled':1});site.save(ignore_permissions=True)
        # Use a different image from the supervisor evidence. Frappe deduplicates by content and
        # refuses a staff user permission to attach a supervisor's existing private file.
        selfie_buffer=io.BytesIO();Image.new('RGB',(160,160),(187,209,224)).save(selfie_buffer,'JPEG')
        selfie='data:image/jpeg;base64,'+base64.b64encode(selfie_buffer.getvalue()).decode()
        def self_payload(**kw):
            p=dict(site=site.name,shift=day.name,request_id=uuid.uuid4().hex,photo=selfie,latitude=17,longitude=78,accuracy_m=10,gps_captured_at=str(now_datetime()))
            p.update(kw);return p
        frappe.set_user(staff)
        check('staff see their check-in site',[s['name'] for s in api.bootstrap()['check_in_sites']]==[site.name])
        denied('self check-in needs a selfie',lambda:service.self_capture(self_payload(photo=None)))
        # P215: a new site keeps a check-in outside every zone for review; this site is set to refuse, as before P215.
        frappe.db.set_value('Field Site',site.name,'outside_zones','refuse',update_modified=False)
        denied('self check-in outside the fence is refused where the site refuses',lambda:service.self_capture(self_payload(latitude=17.1)))
        old=str(now_datetime()-timedelta(days=2))
        denied('offline check-in older than a day is refused',lambda:service.self_capture(self_payload(offline=1,device_captured_at=old,clock_offset_s=0,gps_captured_at=old)))
        sp=self_payload();mine=service.self_capture(sp)
        sdoc=frappe.get_doc('Field Attendance Entry',mine['name']);files.append(sdoc.photo)
        check('self check-in goes straight to approval',sdoc.state=='Submitted' and sdoc.entry_type=='Self' and not sdoc.attendance)
        check('self check-in retry is idempotent',service.self_capture(sp)['name']==sdoc.name)
        denied('second check-in for the same shift is refused',lambda:service.self_capture(self_payload()))
        check('own check-in is visible to its owner',entry_access(sdoc,staff))
        denied('nobody approves their own check-in',lambda:service.review_entry(sdoc.name,'Approve'))
        frappe.set_user(boss)
        results=service.review_many([sdoc.name,'does-not-exist'],'Approve')
        check('bulk approval reports each record',results[0]['ok'] and not results[1]['ok'])
        check('approved self check-in creates HR attendance',frappe.db.get_value('Attendance',results[0]['attendance'],'docstatus')==1)
        frappe.set_user(staff)
        out=service.self_checkout(dict(name=sdoc.name,latitude=17,longitude=78,accuracy_m=10,gps_captured_at=str(now_datetime())))
        check('self check-out recorded',out['checkout_method']=='Self check-out')
        check('my attendance lists the check-in',[r.name for r in api.my_attendance()]==[sdoc.name])
        # P122 (owner, 29 November 2026): the server chooses the shift; no location is accepted with a mark and goes
        # to an approver; a made-up location is refused; a returned own check-in is corrected on the same entry.
        check('the app is told which shift the server would take',
              api.bootstrap()['check_in_sites'][0]['shift_now'] in (day.name,night.name))
        denied('a made-up location is refused',lambda:service.self_capture(self_payload(shift=night.name,mock_location=1)))
        # Owner, 2 December 2026 (1.10, 1.11): without a location only at a "Poor GPS site", and there with the selfie
        # checked against the person's own registered face (for this part this staff user has none: their synthetic
        # registration is set aside and put back after it).
        kept_face=frappe.db.get_value(face_service.ENROLMENT,staff_employee.name,'templates')
        frappe.db.set_value(face_service.ENROLMENT,staff_employee.name,'templates','',update_modified=False)
        nowhere=dict(shift=night.name,no_location=1,latitude=None,longitude=None,accuracy_m=None,gps_captured_at=None)
        check('bootstrap says no location is not taken here',not api.bootstrap()['check_in_sites'][0]['no_location_allowed'])
        denied('a check-in without a location is refused at a site that is not a Poor GPS site',
               lambda:service.self_capture(self_payload(**nowhere)))
        check('its code is location_needed',frappe.local.response.get('code')=='location_needed')
        frappe.set_user('Administrator');frappe.db.set_value('Field Site',site.name,'poor_gps_site',1);frappe.set_user(staff)
        check('bootstrap says no location is taken here, with the face check',
              api.bootstrap()['check_in_sites'][0]['no_location_allowed'] and api.bootstrap()['check_in_sites'][0]['no_location_face_required'])
        denied('at a Poor GPS site it needs the selfie',lambda:service.self_capture(self_payload(photo=None,**nowhere)))
        denied('at a Poor GPS site the selfie is checked against the own registered face',
               lambda:service.self_capture(self_payload(**nowhere)))
        check('a person without a registered face is told so',frappe.local.response.get('code') in ('face_not_registered','engine_off'))
        frappe.set_user('Administrator');frappe.db.set_value('Field Site',site.name,'poor_gps_site',0);frappe.set_user(staff)
        frappe.db.set_value(face_service.ENROLMENT,staff_employee.name,'templates',kept_face,update_modified=False)
        # A check-in kept without a location before 2 December 2026: made with a place here, then marked as such.
        nl=service.self_capture(self_payload(shift=night.name))
        frappe.db.set_value('Field Attendance Entry',nl['name'],{'location_missing':1,'latitude':0,'longitude':0,'accuracy_m':0})  # Float columns hold no null
        ndoc=frappe.get_doc('Field Attendance Entry',nl['name']);files.append(ndoc.photo)
        check('a check-in without a location keeps its mark and waits for an approver',
              ndoc.location_missing==1 and ndoc.latitude in (None,0) and ndoc.state=='Submitted')
        frappe.set_user(boss)
        check('the approver sees the mark',any(r.name==ndoc.name and r.location_missing for r in api.approvals(site.name)))
        denied('nobody sends an own check-in back to correct any more',lambda:service.review_entry(ndoc.name,'Return','Send your place from the site gate'))
        # One returned before 1 December 2026 is still corrected on the same entry.
        frappe.db.set_value('Field Attendance Entry',ndoc.name,{'state':'Returned','review_remarks':'Send your place from the site gate'})
        frappe.set_user(staff)
        denied('a correction needs a word on what was corrected',lambda:service.self_correct(dict(name=ndoc.name,latitude=17,longitude=78,accuracy_m=10,gps_captured_at=str(now_datetime()))))
        fixed=service.self_correct(dict(name=ndoc.name,remarks='Sent from the gate',latitude=17,longitude=78,accuracy_m=10,gps_captured_at=str(now_datetime())))
        ndoc.reload()
        check('a corrected check-in is the same entry, with a place, back to the approvers',
              fixed['state']=='Submitted' and ndoc.location_missing==0 and ndoc.latitude==17 and ndoc.revision==fixed['revision'])
        denied('a check-in that is not returned cannot be corrected',lambda:service.self_correct(dict(name=ndoc.name,remarks='again',latitude=17,longitude=78,accuracy_m=10,gps_captured_at=str(now_datetime()))))
        check('a refusal carries its code',frappe.local.response.get('code')=='not_returned')
        frappe.set_user(a)
        then=now_datetime()-timedelta(hours=3);q=payload(w3.name)
        q.update(offline=1,device_captured_at=str(then),clock_offset_s=60,gps_captured_at=str(then),attempt_id=matched(w3.name,then+timedelta(seconds=60)))
        odoc=frappe.get_doc('Field Attendance Entry',service.capture(q)['name']);files.append(odoc.photo)
        check('offline team capture keeps its corrected time',odoc.captured_offline==1 and odoc.entry_type=='Team'
              and abs((get_datetime(odoc.captured_at)-(then+timedelta(seconds=60))).total_seconds())<1)
        # Head office (owner, 22 November 2026): a site that needs no approval; offline entries still go to approvers.
        frappe.set_user('Administrator');frappe.db.set_value('Field Site',site.name,'approval_required',0);w5=worker('five')
        frappe.set_user(a)
        check('offline entry still needs approval where approval is off',service.submit_entry(odoc.name)['state']=='Submitted')
        fdoc=frappe.get_doc('Field Attendance Entry',service.capture(payload(w5.name))['name']);files.append(fdoc.photo)
        out=service.submit_entry(fdoc.name);fdoc.reload()
        check('online entry where approval is off becomes HR attendance at once',out['state']=='Approved'
              and frappe.db.get_value('Attendance',fdoc.attendance,'docstatus')==1)
        # Frappe HR's own check-in: blocked on the server while HR Settings says so, except for the listed roles.
        from erpnext_drive_integrations.custom_hr import guards
        frappe.set_user('Administrator')
        check('Frappe HR check-in guard is installed','erpnext_drive_integrations.custom_hr.guards.block_frappe_hr_checkin'
              in frappe.get_hooks('doc_events').get('Employee Checkin',{}).get('validate',[]))
        frappe.db.set_single_value('HR Settings',{'custom_block_frappe_hr_checkin':1,'custom_checkin_allowed_roles':'System Manager'})
        frappe.clear_document_cache('HR Settings','HR Settings')
        log=frappe.get_doc(dict(doctype='Employee Checkin',employee=frappe.db.get_value('Employee',{'user_id':staff},'name'),log_type='IN',time=now_datetime()))
        frappe.set_user(staff)
        denied('Frappe HR check-in is refused while blocked',lambda:guards.block_frappe_hr_checkin(log))
        frappe.set_user('Administrator')
        frappe.db.set_single_value('HR Settings','custom_block_frappe_hr_checkin',0);frappe.clear_document_cache('HR Settings','HR Settings')
        frappe.set_user(staff);guards.block_frappe_hr_checkin(log);check('Frappe HR check-in is open once the admin unticks the box',True)
        # Same-site hierarchy with a distinct final approver.
        frappe.set_user('Administrator')
        engineer = user('engineer', ['Field Attendance Verifier', 'Field Attendance Approver'])  # both roles, one place
        peer = user('peer-engineer', ['Field Attendance Verifier'])
        site.reload()
        site.approval_required = 1
        site.engineer_verification = 1  # the engineer's check is a site setting, off by default
        # No department on the engineers' rows: they mark only the team they check, not (P159) every worker of a
        # department.
        site.append('members', dict(user=engineer, team_role='Verifier', enabled=1))
        site.append('members', dict(user=peer, team_role='Verifier', enabled=1))
        for member in site.members:
            if member.user == b and member.team_role == 'Supervisor':
                member.verifier = engineer
        site.save(ignore_permissions=True)
        manual = worker('manual verification', custom_field_initial_supervisor=b)
        # P159: nobody moves a worker for one shift, so this worker is in b's team from the start.
        automatic = worker('engineer capture', custom_field_initial_supervisor=b)

        def absent(employee, **kwargs):
            values = payload(employee.name)
            values.update(attendance_status='Absent', work_mode='Not applicable', photo=None, chosen_by=None, attempt_id=None)
            values.update(kwargs)
            return values

        frappe.set_user(engineer)
        check('engineer roster: the team of the supervisor they check',
              {r.employee for r in api.team(site.name, day.name)['workers'] if r.can_capture}
              == {r.employee for r in api.team(site.name, day.name)['workers'] if r.supervisor == b})
        denied('engineer cannot capture for an unrelated supervisor',
               lambda: service.capture(absent(w)))
        frappe.set_user(b)
        buf = io.BytesIO()
        Image.new('RGB', (160, 160), tuple(bytes.fromhex(token[2:8]))).save(buf, 'JPEG')
        evidence_payload = payload(manual.name)
        evidence_payload['photo'] = 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()
        evidence = service.capture(evidence_payload)
        name = evidence['name']
        photo_url = frappe.db.get_value('Field Attendance Entry', name, 'photo')
        files.append(photo_url)
        check('supervisor submission requires verification',
              service.submit_entry(name)['state'] == 'Pending Verification')
        denied('supervisor cannot verify own capture', lambda: service.verify_entry(name, 'Verify'))
        frappe.set_user(boss)
        check('unverified evidence is excluded from approval queue', name not in [r.name for r in api.approvals(site.name)])
        denied('project manager cannot approve before verification', lambda: service.review_entry(name, 'Approve'))
        frappe.set_user(peer)
        check('unassigned engineer has no verification queue', not api.verifications(site.name))
        denied('unassigned engineer cannot read evidence', lambda: api.entry(name))
        check('unassigned engineer cannot view the photo',
              not frappe.get_doc('File', {'file_url': photo_url}).has_permission('read'))
        denied('unassigned engineer cannot verify evidence', lambda: service.verify_entry(name, 'Verify'))
        frappe.set_user(engineer)
        check('assigned engineer can see the pending evidence', api.entry(name)['can_verify'])
        check('assigned engineer can view the private photo',
              frappe.get_doc('File', {'file_url': photo_url}).has_permission('read'))
        check('assigned engineer sees the pending queue', [r.name for r in api.verifications(site.name)] == [name])
        # No send-back in the engineer's check (owner, 1 December 2026): Verify, or Flag with a remark.
        denied('the engineer no longer returns evidence', lambda: service.verify_entry(name, 'Return', 'Check remarks'))
        denied('a flag needs a remark', lambda: service.verify_entry(name, 'Flag', ''))
        flagged = service.verify_entry(name, 'Flag', 'Check the work allocation')
        check('a flagged entry routes to final approval, marked', flagged['state'] == 'Verified' and flagged['flagged']
              and api.entry(name)['verification_flagged'] and api.entry(name)['verification_remarks'])
        check('verification retry is idempotent', service.verify_entry(name, 'Verify')['state'] == 'Verified')
        check('manual verification records engineer and time', all([
            api.entry(name)['verified_by'] == engineer, api.entry(name)['verification_method'] == 'Manual',
            api.entry(name)['verified_at'],
        ]))
        denied('verifier cannot approve even with both roles', lambda: service.review_entry(name, 'Approve'))
        check('verified status creates no official attendance', not frappe.db.exists('Attendance', {'custom_field_entry': name}))
        frappe.set_user('Administrator')
        denied('administrator without site membership cannot approve verified entries',
               lambda: service.review_entry(name, 'Approve'))
        frappe.set_user(boss)
        check('approval queue includes manually verified evidence', name in [r.name for r in api.approvals(site.name) if r.can_review])
        final = service.review_entry(name, 'Approve')
        check('only final approval creates official attendance', frappe.db.get_value('Attendance', final['attendance'], 'docstatus') == 1)

        frappe.set_user(engineer)
        then = now_datetime() - timedelta(minutes=1)
        offline = absent(automatic, offline=1, device_captured_at=str(then), clock_offset_s=0, gps_captured_at=str(then))
        name = service.capture(offline)['name']
        check('engineer capture is auto-verified on submit', service.submit_entry(name)['state'] == 'Verified')
        check('engineer submit retry stays verified', service.submit_entry(name)['state'] == 'Verified')
        doc = frappe.get_doc('Field Attendance Entry', name)
        check('automatic verification identifies the recorder, assigned supervisor and verifier',
              (doc.captured_by, doc.responsible_supervisor, doc.verified_by, doc.verification_method)
              == (engineer, b, engineer, 'Engineer capture'))
        check('photo-free offline capture preserves date, GPS and offline marker',
              doc.captured_offline == 1 and doc.revision == 1
              and doc.gps_captured_at and doc.device_captured_at)
        check('automatic verification records time and leaves official attendance for the approver',
              doc.verified_at and not doc.attendance)
        check('automatically verified entry skips verification queue', not api.verifications(site.name))
        denied('engineer cannot approve own recording', lambda: service.review_entry(name, 'Approve'))
        frappe.set_user(boss)
        check('approval queue includes automatically verified evidence', name in [r.name for r in api.approvals(site.name) if r.can_review])
        final = service.review_entry(name, 'Approve')
        check('project manager approves an engineer capture', frappe.db.get_value('Attendance', final['attendance'], 'docstatus') == 1)
        print('FIELD_INTEGRATION_PASS',len(checks),checks)
    finally:
        frappe.db.rollback()
        frappe.flags.field_integration_test=False
        if previous_face is None:frappe.conf.pop('custom_hr_face',None)
        else:frappe.conf['custom_hr_face']=previous_face
        frappe.clear_document_cache('HR Settings','HR Settings')  # the cached copy would keep the test's values
        frappe.set_user(original)
        for url in files:
            path=Path(frappe.get_site_path('private','files',url.rsplit('/',1)[-1]))
            if path.exists():path.unlink()
        for u in test_users:frappe.clear_cache(user=u)
        print('FIELD_TEST_DATA_ROLLED_BACK')
