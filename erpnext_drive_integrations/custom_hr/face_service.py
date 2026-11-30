"""Face enrolment, identification and deletion for field team attendance (P95).

* Enrolment: HR, a Field Attendance Manager, an approver of the worker's site, or the worker's own supervisor or
  assigned engineer enrols a field worker from several angles after checking their identity document and recording
  their consent. Only encrypted templates are kept (site
  encryption key); the photographs are not stored. Re-enrolment replaces the templates. A photograph that looks like
  a photo of a photo or a screen is refused, and so is a face already enrolled as another employee (one person, one
  employee; owner and MD, 29 November 2026).
* Identification: a supervisor (or assigned engineer) sends one photograph for a site; it is compared with the
  workers deployed on that site's project (owner and MD, 29 November 2026: there is no shift muster to keep the group
  smaller). Whether the person may record the worker it finds is still decided by the capture rules. The result is a
  match, a short list of candidates, or none. On a test site, HR may also try it (`hr_may_capture`), and the synthetic
  test crowd can join every search (`test_crowd`, see face_crowd.py).
* Deletion: templates are deleted permanently (not kept in Deleted Documents) when consent is withdrawn, when the
  worker leaves, or when the employee record is deleted; the consent record stays as evidence, marked ended.
"""
import os
import json

import frappe
from frappe.utils import now_datetime
from frappe.utils.password import decrypt, encrypt

from erpnext_drive_integrations.custom_hr import domain, face, face_crowd
from erpnext_drive_integrations.custom_hr.access import (is_manager, require_site, require_user, site_access,
                                                         site_ids, supervised_users)
from erpnext_drive_integrations.custom_hr.face_engine import EngineMissing, load

ENROLMENT = 'Field Face Enrolment'
CONSENT = 'Biometric Consent'
HR_ROLES = {'HR Manager', 'HR User'}
MAXIMUM_PHOTOS = face.MAXIMUM_ANGLES


def config():
    return frappe.conf.get('custom_hr_face') or {}


def hr_may_capture():
    """HR's identification trial: only on the test deployment, whatever the site config says (P95 follow-up,
    30 November 2026). On production it would be a company-wide face search for HR."""
    return os.environ.get('CLOUD_DEPLOYMENT_TIER') == 'test' and config().get('hr_may_capture') is True


def enabled():
    """Face attendance runs only where the site config says `custom_hr_face` -> `enabled: true` (owner, 27 November
    2026: off on production until the legal opinion and the owner's decision). Withdrawing consent and deleting face
    data never depend on it."""
    return config().get('enabled') is True


def require_enabled():
    """First line of every face function that takes in or uses a face; nothing is read or stored before it."""
    if not enabled():
        frappe.throw('Face attendance is switched off on this site.', frappe.PermissionError)


def rules():
    try:
        return face.settings(config().get('thresholds'))
    except domain.RuleError as error:
        frappe.throw(str(error))


def engine():
    try:
        return load(config())
    except EngineMissing as error:
        frappe.throw(str(error))


def checked(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except domain.RuleError as error:
        frappe.throw(str(error))


def worker_site(employee):
    return frappe.db.get_value('Field Worker Assignment', {'employee': employee}, 'site')


def worker_supervisor(employee):
    return frappe.db.get_value('Field Worker Assignment', {'employee': employee}, 'supervisor')


def may_enrol(user, site, supervisor):
    """The project manager (approver) of the worker's site, or the worker's own team (owner, 27 November 2026): their
    responsible supervisor, or the engineer assigned to that supervisor at that site. Not other teams' supervisors."""
    if not site:
        return False
    if site_access(site, 'Approver', user):
        return True
    if supervisor and supervisor == user and site_access(site, 'Supervisor', user):
        return True
    return bool(supervisor) and supervisor in supervised_users(site, user)


def require_enroller(employee, user):
    """HR, a Field Attendance Manager, or someone `may_enrol` allows for the worker's site and team."""
    if is_manager(user) or HR_ROLES & set(frappe.get_roles(user)):
        return
    if not may_enrol(user, worker_site(employee), worker_supervisor(employee)):
        frappe.throw('Only HR, the project manager of the worker’s site, or the worker’s own supervisor or engineer '
                     'can enrol or remove a face.', frappe.PermissionError)


def is_hr(user):
    return bool(HR_ROLES & set(frappe.get_roles(user)))


def require_face_taker(site, user):
    """Who may photograph a worker for identification at this site: its supervisors and their engineers, as for any
    team capture. On a test site that sets `hr_may_capture`, HR may try identification too (MD, 29 November 2026).
    It records nothing; team captures (`face_queue.add`) stay with supervisors and engineers, because HR is not in
    the capture rules and an approver could never record an HR capture."""
    if site_access(site, 'Supervisor', user) or supervised_users(site, user):
        return require_site(site)
    if hr_may_capture() and is_hr(user) and frappe.db.get_value('Field Site', site, 'enabled'):
        return frappe.get_doc('Field Site', site)
    frappe.throw('You cannot record attendance at this site.', frappe.PermissionError)


def examine(model, jpeg):
    """(template, chance of a live face or None). Engines without a live-face check give None."""
    if callable(getattr(model, 'examine', None)):
        template, live = model.examine(jpeg)
        return template, live
    return model.embed(jpeg), None


def read(model, photo):
    from erpnext_drive_integrations.custom_hr.service import decode_photo
    try:
        return examine(model, decode_photo(photo))
    except ValueError:
        frappe.throw('No single clear face was found in a photograph. Capture it again in good light.')


def embed(model, photo):
    return read(model, photo)[0]


def save_doc(doc):
    doc.flags.field_service = True
    doc.flags.ignore_permissions = True
    doc.save() if not doc.is_new() else doc.insert()
    return doc


def delete_templates(employee):
    if frappe.db.exists(ENROLMENT, employee):
        frappe.delete_doc(ENROLMENT, employee, ignore_permissions=True, delete_permanently=True,
                          flags=frappe._dict(field_service=True))
        return True
    return False


def end_consent(employee, status, reason):
    for name in frappe.get_all(CONSENT, filters={'employee': employee, 'status': 'Active'}, pluck='name'):
        doc = frappe.get_doc(CONSENT, name)
        doc.status, doc.ended_at, doc.end_reason = status, now_datetime(), reason[:500]
        save_doc(doc)


def live_step_required(site):
    """Field Site `face_live_step_required` (P125, off by default so older apps keep working)."""
    return bool(site and frappe.db.get_value('Field Site', site, 'face_live_step_required'))


def live_step_passed(site, live_step):
    """1 when the app reports a passed live-person step, else 0; refuses where the site requires a passed step."""
    return checked(face.live_step_outcome, live_step, live_step_required(site))


def duplicate_message(user, other):
    """Only HR and the manager learn whom: anyone else could otherwise test any photograph against the company."""
    if is_manager(user) or is_hr(user):
        name = frappe.db.get_value('Employee', other, 'employee_name') or other
        return f'This face is already enrolled as {name} ({other}). One person can be enrolled as one employee only.'
    return ('This face is already enrolled as another employee. One person can be enrolled as one employee only; '
            'HR can look into it.')


def enrol(employee, photos, consent, live_step=None, override_reason=None):
    require_enabled()
    user = require_user()
    worker = frappe.db.get_value('Employee', employee, ['name', 'employee_name', 'status'], as_dict=True)
    if not worker or worker.status != 'Active':
        frappe.throw('Choose an active employee.')
    require_enroller(worker.name, user)
    agreement = checked(face.validate_consent, consent)
    passed = live_step_passed(worker_site(worker.name), live_step)
    reason = checked(face.validate_override_reason, override_reason)
    if not isinstance(photos, list) or not photos or len(photos) > MAXIMUM_PHOTOS:
        frappe.throw(f'Send between 1 and {MAXIMUM_PHOTOS} photographs.')
    model, limits = engine(), rules()
    readings = [read(model, p) for p in photos]
    # `not (live >= floor)`: a failed reading (NaN) is never taken as live (P95 follow-up, 30 November 2026).
    if any(live is not None and not (live >= limits['live_floor']) for _, live in readings):
        frappe.throw(face.PHOTO_OF_A_PHOTO)
    templates = checked(face.validate_enrolment, [template for template, _ in readings], limits)
    others = enrolled_templates(str(model.model_id), exclude=worker.name)
    twin = face.same_face_elsewhere(templates, others, limits)
    override = {}
    if twin:
        # A genuine look-alike (a twin): only HR or the manager, who are told whom, may enrol anyway with a reason
        # (P125). Anyone else gets the nameless refusal, with or without a reason.
        if not (reason and (is_manager(user) or is_hr(user))):
            frappe.throw(duplicate_message(user, twin[0]))
        override = dict(look_alike_of=twin[0], look_alike_reason=reason, look_alike_override_by=user,
                        look_alike_override_at=now_datetime())
    exists = frappe.db.exists(ENROLMENT, worker.name)
    existing_model = frappe.db.get_value(ENROLMENT, worker.name, 'model_id') if exists else None
    # A second registration (the face is already enrolled, or the look-alike override) waits for the project manager
    # or an HR manager; until then its templates are not used (owner, 30 November 2026).
    second = face.second_registration(existing_model, str(model.model_id), bool(override))
    end_consent(worker.name, 'Replaced', 'Enrolled again')
    record = save_doc(frappe.get_doc(dict(doctype=CONSENT, employee=worker.name, employee_name=worker.employee_name,
                                          status='Active', accepted_at=now_datetime(), recorded_by=user,
                                          identity_checked_by=user, live_step_passed=passed, **agreement,
                                          **override)))
    doc = frappe.get_doc(ENROLMENT, worker.name) if exists else frappe.new_doc(ENROLMENT)
    doc.update(dict(employee=worker.name, employee_name=worker.employee_name, site=worker_site(worker.name),
                    consent=record.name))
    if second:
        doc.update(dict(awaiting_confirmation=1, pending_model_id=str(model.model_id), pending_angle_count=len(templates),
                        pending_enrolled_by=user, pending_enrolled_at=now_datetime(),
                        pending_templates=encrypt(json.dumps(templates))))
        if not exists:  # the look-alike: nothing of this person is matched until it is confirmed
            doc.update(dict(model_id=str(model.model_id), angle_count=0, enrolled_by=user, enrolled_at=now_datetime(),
                            templates=''))
    else:
        doc.update(dict(model_id=str(model.model_id), angle_count=len(templates), enrolled_by=user,
                        enrolled_at=now_datetime(), templates=encrypt(json.dumps(templates)), **NOTHING_PENDING))
    save_doc(doc)
    if second:
        notify_confirmers(worker.name, user)
    return {'employee': worker.name, 'angles': len(templates), 'consent': record.name, 'live_step_passed': passed,
            'look_alike_override': bool(override), 'awaiting_confirmation': bool(second)}


NOTHING_PENDING = dict(awaiting_confirmation=0, pending_model_id=None, pending_angle_count=0, pending_enrolled_by=None,
                       pending_enrolled_at=None, pending_templates='')
CONFIRMER_ROLE = 'HR Manager'


def notify_confirmers(employee, user):
    """Tell the project managers of the worker's site that a second registration waits for them."""
    from erpnext_drive_integrations.custom_hr.service import notify
    site = worker_site(employee)
    approvers = frappe.get_all('Field Site Member', filters={'parent': site, 'team_role': 'Approver', 'enabled': 1},
                               pluck='user') if site else []
    for person in sorted(set(approvers) - {user}):
        notify(person, 'A second face registration needs your confirmation',
               frappe._dict(doctype=ENROLMENT, name=employee))


def may_confirm(employee, user, enrolled_by):
    """The project manager (approver) of the worker's site or an HR manager, and never the person who registered
    the face again, nor the worker."""
    if user == enrolled_by or frappe.db.get_value('Employee', employee, 'user_id') == user:
        return False
    site = worker_site(employee)
    return CONFIRMER_ROLE in set(frappe.get_roles(user)) or bool(site and site_access(site, 'Approver', user))


def registrations_to_confirm(site=None):
    """The second registrations waiting for this person: an HR manager sees every one (or one site's), a project
    manager those of their sites. No templates and no photographs."""
    require_enabled()
    user = require_user()
    filters = {'awaiting_confirmation': 1}
    if site:
        filters['site'] = site
    rows = frappe.get_all(ENROLMENT, filters=filters, fields=['employee', 'employee_name', 'site', 'consent',
                                                               'pending_enrolled_by', 'pending_enrolled_at',
                                                               'angle_count'], order_by='pending_enrolled_at asc',
                          limit=200)
    found = []
    for row in rows:
        if not may_confirm(row.employee, user, None):
            continue
        look_alike = bool(row.consent and frappe.db.get_value(CONSENT, row.consent, 'look_alike_of'))
        found.append({'employee': row.employee, 'employee_name': row.employee_name, 'site': row.site,
                      'registered_by': row.pending_enrolled_by, 'registered_at': row.pending_enrolled_at,
                      'look_alike': look_alike, 'replaces_a_face': bool(row.angle_count),
                      'may_decide': row.pending_enrolled_by != user})
    return {'registrations': found}


def confirm_registration(employee, decision, reason=None):
    """Confirm a second registration (its templates replace the ones in use) or reject it with a reason (they are
    deleted; a look-alike with no face before keeps none)."""
    require_enabled()
    user = require_user()
    if not frappe.db.exists(ENROLMENT, employee):
        frappe.throw('There is no face registration of this worker.')
    doc = frappe.get_doc(ENROLMENT, employee)
    if not doc.get('awaiting_confirmation'):
        frappe.throw('There is no second registration of this worker to confirm.')
    if not may_confirm(employee, user, doc.pending_enrolled_by):
        frappe.throw('Only the project manager of the worker’s site or an HR manager, other than the person who '
                     'registered the face, can confirm it.', frappe.PermissionError)
    decision, reason = checked(face.validate_confirmation, decision, reason)
    registered_by = doc.pending_enrolled_by
    if decision == 'Confirm':
        doc.update(dict(model_id=doc.pending_model_id, angle_count=doc.pending_angle_count, enrolled_by=registered_by,
                        enrolled_at=doc.pending_enrolled_at, templates=doc.pending_templates))
    doc.update(dict(NOTHING_PENDING, confirmed_by=user, confirmed_at=now_datetime(), confirmation_remarks=reason))
    removed = False
    if decision == 'Reject' and not doc.templates:
        removed = delete_templates(employee)
        end_consent(employee, 'Ended', f'Second registration rejected: {reason}')
    else:
        save_doc(doc)
    from erpnext_drive_integrations.custom_hr.service import notify
    if registered_by and registered_by != user:
        notify(registered_by, f'Second face registration {"confirmed" if decision == "Confirm" else "rejected"}',
               frappe._dict(doctype=ENROLMENT, name=employee))
    return {'employee': employee, 'decision': decision, 'record_removed': removed}


def agreement():
    """The agreement's current version and its text per language (face.agreement), for the registration screen."""
    require_user()
    return face.agreement(config().get('agreement'))


def project_sites(site):
    """Every site of this site's project (the site alone when it names no project)."""
    project = frappe.db.get_value('Field Site', site, 'project')
    return frappe.get_all('Field Site', filters={'project': project}, pluck='name') if project else [site]


def roster_for(site):
    """The active employees deployed on this site's project: assigned to any of its sites (owner and MD, 29 November
    2026). Who may then be recorded is the capture rules' decision, not this list's."""
    assigned = frappe.get_all('Field Worker Assignment', filters={'site': ['in', project_sites(site)]}, pluck='employee')
    if not assigned:
        return []
    return frappe.get_all('Employee', filters={'name': ['in', sorted(set(assigned))], 'status': 'Active'}, pluck='name')


def templates_of(employees, model_id):
    roster, stale = {}, []
    for row in frappe.get_all(ENROLMENT, filters={'employee': ['in', employees]}, fields=['employee', 'model_id', 'templates']):
        if not row.templates:
            continue  # a look-alike's registration that nobody has confirmed yet: nothing to match
        if row.model_id != model_id:
            stale.append(row.employee)
            continue
        roster[row.employee] = json.loads(decrypt(row.templates))
    return roster, stale


def enrolled_templates(model_id, exclude=None):
    """Every enrolled employee's templates of this model, for the one-person-one-employee check."""
    found = {}
    for row in frappe.get_all(ENROLMENT, filters={'model_id': model_id}, fields=['employee', 'templates']):
        if row.employee != exclude and row.templates:
            found[row.employee] = json.loads(decrypt(row.templates))
    return found


def recognise(site, photo_bytes, model, limits):
    """One photograph against the project's deployed workers (and the test crowd when switched on).
    Returns face.identify's result with the counts of the deployed workers behind it."""
    employees = roster_for(site)
    probe, live = examine(model, photo_bytes)
    roster, stale = templates_of(employees, str(model.model_id)) if employees else ({}, [])
    crowd = face_crowd.closest(probe, str(model.model_id), config())
    result = face.identify(probe, roster, limits, live=live, crowd=crowd)
    result['deployed'] = len(employees)
    result['not_enrolled'] = len(set(employees) - set(roster) - set(stale))
    result['needs_re_enrolment'] = len(stale)
    return result


OTHER_TEAM = 'This face looks like a worker you do not record; send it as a team capture and the approvers decide.'


def trial_site():
    """A test site running the face trial: the answers then also show the live-face score."""
    return face_crowd.enabled(config()) or hr_may_capture()


def recordable(site, user, employees, shift=None):
    """Of these employees, those this person may record at this site, exactly as the team screen marks them
    (`api.team`: a shift's own allocation before the standing assignment, the person's own team or the team they
    verify). Without a shift, both of the site's shifts count."""
    if not employees:
        return set()
    from erpnext_drive_integrations.custom_hr.api import team
    shifts = [shift] if shift else [s for s in frappe.db.get_value('Field Site', site, ['day_shift', 'night_shift']) if s]
    wanted, found = set(employees), set()
    for name in shifts:
        found |= {row.employee for row in team(site, name)['workers'] if row.get('can_capture') and row.employee in wanted}
    return found


def identify(site, photo, shift=None, live_step=None):
    require_enabled()
    user = require_user()
    require_face_taker(site, user)
    live_step_passed(site, live_step)
    model, limits = engine(), rules()
    from erpnext_drive_integrations.custom_hr.service import decode_photo
    try:
        result = checked(recognise, site, decode_photo(photo), model, limits)
    except ValueError:
        frappe.throw('No single clear face was found in a photograph. Capture it again in good light.')
    except (frappe.ValidationError, frappe.PermissionError):
        raise
    except Exception:  # the engine itself failed (a model file, OpenCV): a clear answer, not a server error
        # defer_insert: the row is written after the request, which the throw below rolls back.
        frappe.log_error(title='Face identification failed', defer_insert=True)
        frappe.throw('The face engine could not read this photograph. Try again; if it repeats, tell HR.')
    if not (is_hr(user) and hr_may_capture()):
        # The search covers the project, but nobody learns about workers they do not record.
        mine = recordable(site, user, [e for e, _ in result['candidates']], shift)
        if result['employee'] and result['employee'] not in mine:
            # A clear match with another team's worker: offer nobody, or the caller might pick their own look-alike.
            result.update(decision='uncertain', employee=None, note=OTHER_TEAM, candidates=[])
        result['candidates'] = [(e, s) for e, s in result['candidates'] if e in mine]
        if not result['candidates'] and result['decision'] == 'uncertain' and 'note' not in result:
            result['decision'] = 'none'
    if not trial_site():
        result.pop('live', None)  # a score to aim at would help someone tune a photo of a screen
    names = dict(frappe.get_all('Employee', filters={'name': ['in', [e for e, _ in result['candidates']] or ['']]},
                                fields=['name', 'employee_name'], as_list=True))
    answer = {'decision': result['decision'], 'employee': result['employee'],
              'candidates': [{'employee': e, 'employee_name': names.get(e, e), 'score': s} for e, s in result['candidates']],
              'deployed': result['deployed'], 'not_enrolled': result['not_enrolled'],
              'needs_re_enrolment': result['needs_re_enrolment']}
    for key in ('live', 'note', 'crowd'):
        if key in result:
            answer[key] = result[key]
    return answer


def sites_for_faces():
    """The sites this person may use for face enrolment or attendance by face: HR and the Field Attendance Manager
    see every enabled site (they may enrol anyone); everyone else their own sites."""
    require_enabled()
    user = require_user()
    names = (frappe.get_all('Field Site', filters={'enabled': 1}, pluck='name')
             if is_manager(user) or is_hr(user) else site_ids(user))
    rows = frappe.get_all('Field Site', filters={'name': ['in', names or ['']]}, fields=['name', 'site_name', 'project'],
                          order_by='site_name asc')
    return {'sites': rows, 'test_crowd': face_crowd.CREDIT if face_crowd.enabled(config()) else None,
            'hr_may_capture': hr_may_capture(), 'match': rules()['match']}


def people(site):
    """The workers deployed on this site's project and where each one's face stands: enrolled, to enrol again (the
    face model changed) or not enrolled; `may_enrol` says whether this person may enrol them."""
    require_enabled()
    user = require_user()
    manager = is_manager(user) or is_hr(user)
    if not (manager or site_access(site, None, user) or supervised_users(site, user)):
        frappe.throw('You do not have access to this site.', frappe.PermissionError)
    employees = roster_for(site)
    if not employees:
        return {'workers': []}
    model_id = str(engine().model_id)
    enrolments = frappe.get_all(ENROLMENT, filters={'employee': ['in', employees]},
                                fields=['employee', 'model_id', 'angle_count', 'awaiting_confirmation'])
    state = {row.employee: ('enrolled' if row.model_id == model_id and row.angle_count != 0 else
                            'awaiting confirmation' if row.awaiting_confirmation else 'enrol again') for row in enrolments}
    waiting = {row.employee for row in enrolments if row.awaiting_confirmation}
    assignments = {row.employee: row for row in frappe.get_all(
        'Field Worker Assignment', filters={'employee': ['in', employees]}, fields=['employee', 'site', 'supervisor'])}
    workers = []
    for row in frappe.get_all('Employee', filters={'name': ['in', employees]}, fields=['name', 'employee_name', 'designation'],
                              order_by='employee_name asc'):
        where = assignments.get(row.name)
        allowed = manager or bool(where and may_enrol(user, where.site, where.supervisor))
        if not allowed:
            continue  # only HR and the manager see the whole project; others see whom they may enrol
        workers.append({'employee': row.name, 'employee_name': row.employee_name, 'designation': row.designation,
                        'site': where.site if where else None, 'face': state.get(row.name, 'not enrolled'),
                        'awaiting_confirmation': row.name in waiting, 'may_enrol': True})
    return {'workers': workers}


def withdraw(employee, reason):
    user = require_user()
    require_enroller(employee, user)
    reason = str(reason or '').strip()
    if not reason:
        frappe.throw('Record why the worker withdrew consent.')
    removed = delete_templates(employee)
    end_consent(employee, 'Withdrawn', reason)
    return {'employee': employee, 'templates_deleted': removed}


def on_employee_update(doc, method=None):
    if doc.status != 'Active' and frappe.db.exists(ENROLMENT, doc.name):
        delete_templates(doc.name)
        end_consent(doc.name, 'Ended', f'Employee status {doc.status}')


def on_employee_trash(doc, method=None):
    delete_templates(doc.name)
    end_consent(doc.name, 'Ended', 'Employee record deleted')
