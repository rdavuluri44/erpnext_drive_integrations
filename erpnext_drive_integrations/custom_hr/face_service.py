"""Face enrolment, identification and deletion for field team attendance (P95).

* Enrolment (P159; owner, 1 December 2026): the HR Exec of the worker's project, the HR Head or the admin registers
  a field worker from several angles after checking their identity document and recording their consent; never a
  supervisor or engineer as such, never a project manager (at any site), and nobody their own face. The project
  manager of the worker's site alone confirms it (`may_confirm`). Only encrypted templates are kept (site
  encryption key); the photographs are not stored. Re-enrolment replaces the templates. A photograph that looks like
  a photo of a photo or a screen is refused, and so is a face already enrolled as another employee (one person, one
  employee; owner and MD, 29 November 2026).
* Identification: a supervisor (or assigned engineer) sends one photograph for a site; it is compared with the
  workers deployed on that site's project (owner and MD, 29 November 2026: there is no shift muster to keep the group
  smaller). Whether the person may record the worker it finds is still decided by the capture rules. The result is a
  match, a short list of candidates, or none. On a test site, HR may also try it (`hr_may_capture`), and the synthetic
  test crowd can join every search (`test_crowd`, see face_crowd.py).
* Deletion: nobody removes a face by hand (owner, 1 December 2026: "there's no removing a face. It happens only upon
  resignation or termination"; P159). The templates are deleted permanently (not kept in Deleted Documents) by
  themselves when the employee's status becomes Left, or the employee record is deleted; `face_withdraw` is refused
  (`no_manual_removal`). The registration record stays as evidence, marked ended, with when and why. A wrong face is
  put right by re-registration: a confirmed one replaces the earlier face. Faces blocked before stay blocked.
* Since P135 (offline face attendance): every refusal carries a `code`; matching uses the registration's templates
  and the self-update templates the server added (face_sync.py); re-registration only by the rule of three failed
  attempts (face_attempts.py) and with the project manager's approval; every change to the active templates is a
  new version of the phones' face download (Field Face Change).
"""
import os
import json

import frappe
from frappe.utils import now_datetime
from frappe.utils.password import decrypt, encrypt

from erpnext_drive_integrations.custom_hr import age_rules, domain, face, face_crowd, face_offline, face_settings
from erpnext_drive_integrations.custom_hr.access import (HR_ROLES, is_hr_or_admin, is_manager, refuse_project_manager,
                                                         require_site, require_user, site_access, site_ids,
                                                         supervised_users)
from erpnext_drive_integrations.custom_hr.face_engine import NOT_READY, EngineMissing, load

ENROLMENT = 'Field Face Enrolment'
CONSENT = 'Biometric Consent'
CHANGE = 'Field Face Change'
BLOCKED = 'Blocked Face'
REREGISTRATION = 'Field Face Reregistration'
MAXIMUM_PHOTOS = face.MAXIMUM_ANGLES
NO_CLEAR_FACE = 'No single clear face was found in a photograph. Capture it again in good light.'


def config():
    return frappe.conf.get('custom_hr_face') or {}


def refuse(message, code, exc=None):
    """Refuse with the sentence for the person and, beside it in the answer, a `code` the app can tell apart without
    reading the sentence (P135; the same as attendance's `service.stop`)."""
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response['code'] = code
    if exc:
        frappe.throw(message, exc)
    frappe.throw(message)


def hr_may_capture():
    """HR's identification trial: only on the test deployment, whatever the site config says (P95 follow-up,
    30 November 2026). On production it would be a company-wide face search for HR."""
    return os.environ.get('CLOUD_DEPLOYMENT_TIER') == 'test' and config().get('hr_may_capture') is True


# No server-wide face switch (owner, 1 December 2026, after the legal opinion): face attendance is always on, and a
# company-wide failure is handled by a code fix and a new release. The site config's `custom_hr_face` -> `enabled`
# is no longer read, and the refusal `face_off` is no longer sent. Each site's "Face check at own check-in"
# (`own_checkin_face`) is gone too (P172, owner, 2 December 2026): every own check-in is a photo checked against the
# person's own registered face, from the key phone.


def _ticked(value):
    try:
        return bool(int(value or 0))
    except (TypeError, ValueError):
        return False


def registered(employee):
    """True when the worker has a confirmed registered face: templates in use, the only ones matching reads. A
    registration still waiting for the project manager keeps its templates in `pending_templates` and does not count
    (a first one waiting has none in use), so `face_not_registered` means "no confirmed registration" (P155)."""
    return bool(employee and frappe.db.exists(ENROLMENT, {'employee': employee, 'templates': ['is', 'set']}))


def rules():
    """The matching thresholds: the site config's (`custom_hr_face` -> `thresholds`), with the match line and the
    margin from Field Face Settings (P135: one line for phone and server; the doctype wins)."""
    settings = face_settings.values()
    thresholds = {k: v for k, v in (config().get('thresholds') or {}).items() if k not in ('match', 'margin')}
    thresholds.update(match=settings['match_line'], margin=settings['match_margin'])
    try:
        return face.settings(thresholds)
    except domain.RuleError as error:
        refuse(str(error), error.code)


def all_rules():
    """The thresholds and every admin setting in one dict, for the offline rules (face_offline.py)."""
    return {**face_settings.values(), **rules()}


def engine():
    try:
        return load(config())
    except EngineMissing as error:
        refuse(str(error), 'engine_off')


def engine_configured():
    """Refuses (`engine_off`) when no face engine is configured, without building it (the sync, which no longer reads
    photos itself, P158 6(b))."""
    if not str((config() or {}).get('engine') or '').strip():
        refuse(NOT_READY, 'engine_off')


def checked(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except domain.RuleError as error:
        refuse(str(error), error.code)


def worker_site(employee):
    """The worker's site: their team's, or (P159) the site of the first team that waits for approval, so a new
    worker's face can be registered and confirmed while their team is approved."""
    site = frappe.db.get_value('Field Worker Assignment', {'employee': employee}, 'site')
    if site or not employee:
        return site
    from erpnext_drive_integrations.custom_hr import teams
    # P285: a staff member (supervisor, engineer, HR Exec, project manager) is no deployed worker; their face belongs
    # to the site where they serve, so its HR Exec registers it and its project manager confirms it.
    return teams.setup_site(employee) or staff_site(employee)


# P285 (owner's go, 16 December 2026): face check-in is for everyone (K6/D3, 2 December 2026), so the site's staff
# members are registered like its workers. The team roles of a site's members (Field Site Member `team_role`).
STAFF_TEAM_ROLES = ('Supervisor', 'Verifier', 'HR Exec', 'Approver')


def staff_rows(sites=None, user=None):
    """Enabled staff memberships of enabled sites, each with the member's active Employee: by site (`sites`) or by
    person (`user`). Sorted by site, so a member of several sites always gets the same one."""
    if not sites and not user:
        return []
    where, values = [], {'roles': STAFF_TEAM_ROLES}
    if sites:
        where.append('m.parent IN %(sites)s')
        values['sites'] = tuple(sites)
    if user:
        where.append('m.user = %(user)s')
        values['user'] = user
    return frappe.db.sql(f'''SELECT e.name AS employee, m.parent AS site FROM `tabField Site Member` m
        JOIN `tabField Site` s ON s.name = m.parent JOIN `tabEmployee` e ON e.user_id = m.user
        WHERE m.parenttype = 'Field Site' AND m.enabled = 1 AND s.enabled = 1 AND m.team_role IN %(roles)s
        AND e.status = 'Active' AND {' AND '.join(where)} ORDER BY m.parent, e.name''', values, as_dict=True)


def staff_site(employee):
    """The site where this staff member serves (the first by name when several), or None (P285)."""
    user = frappe.db.get_value('Employee', employee, 'user_id')
    rows = staff_rows(user=user) if user else []
    return rows[0].site if rows else None


def staff_of(site):
    """The active staff members of this site's project, by Employee (P285)."""
    return sorted({row.employee for row in staff_rows(sites=project_sites(site))})


def worker_supervisor(employee):
    return frappe.db.get_value('Field Worker Assignment', {'employee': employee}, 'supervisor')


def may_enrol(user, site, supervisor):
    """Who may see a worker's face standing and the worker in the people list (reading, no transaction): the project
    manager (approver) of the worker's site, or the worker's own team (owner, 27 November 2026): their responsible
    supervisor, or the engineer assigned to that supervisor at that site. Not other teams' supervisors. Registering
    is `may_register`; removing a face is HR's or the admin's only (`may_remove`)."""
    if not site:
        return False
    if site_access(site, 'Approver', user):
        return True
    if supervisor and supervisor == user and site_access(site, 'Supervisor', user):
        return True
    return bool(supervisor) and supervisor in supervised_users(site, user)


def may_register(user, site, supervisor=None):
    """Who registers a worker's face (owner, 1 December 2026; P159): the HR Exec of the worker's site, the HR Head or
    the admin (teams.may_register_at); never a supervisor or engineer as such, never a project manager. The project
    manager confirms registrations on the server (`may_confirm`) and sees a worker's standing (`may_enrol`).
    `supervisor` is kept for the callers."""
    from erpnext_drive_integrations.custom_hr import teams
    return bool(site) and teams.may_register_at(site, user)


def require_registrar(employee, user):
    """The HR Exec of the worker's site, the HR Head or the admin (`may_register`; P159). Nobody registers their own
    face, HR and the admin included (the MD, 1 December 2026): HR registers staff faces at the office. A worker
    without a site (no team, none asked for) is registered by the HR Head or the admin only."""
    worker_user = frappe.db.get_value('Employee', employee, 'user_id')
    if worker_user == user:
        refuse('You cannot register your own face. HR registers it.', 'not_allowed', frappe.PermissionError)
    # A project manager at any site registers no face at any site, whatever other roles they hold (owner,
    # 1 December 2026, G1).
    refuse_project_manager(user)
    gap = registrar_gap(user, worker_user, worker_site(employee))
    if gap:
        refuse(gap, 'not_allowed', frappe.PermissionError)


def registrar_gap(user, worker_user, site):
    """Why this registrar, who is no project manager, may not register this person's face at this site, or None.
    Shared by `require_registrar` and the people list's `may_enrol` for staff (P285), so the two never differ."""
    if is_manager(user) or is_hr_head(user):
        return None
    # An HR person's own face (an HR Exec's, say) is registered by the HR Head or the admin, never by a fellow HR
    # Exec (review of P159, L11).
    if worker_user and HR_ROLES & set(frappe.get_roles(worker_user)):
        return 'An HR person’s face is registered by the HR Head or the admin.'
    if not may_register(user, site):
        return 'Only the HR Exec of the worker’s project, the HR Head or the admin registers a face.'
    return None


def may_register_person(user, worker_user, site):
    """`require_registrar` as a yes or no, for the people list (P285)."""
    from erpnext_drive_integrations.custom_hr.access import project_manager_anywhere
    return bool(worker_user != user and not project_manager_anywhere(user)
                and registrar_gap(user, worker_user, site) is None)


def may_remove(user):
    """Nobody removes a face by hand (owner, 1 December 2026; P159): it is removed by itself when the employee leaves
    (`on_employee_update`). Kept for the callers; always False."""
    return False


def is_hr_head(user):
    from erpnext_drive_integrations.custom_hr.access import is_hr_head as head
    return head(user)


def is_hr(user):
    return bool(HR_ROLES & set(frappe.get_roles(user)))


def require_face_taker(site, user):
    """Who may photograph a worker for identification at this site: its supervisors and their engineers, as for any
    team capture. On a test site that sets `hr_may_capture`, HR may try identification too (MD, 29 November 2026).
    It records nothing; team captures (`face_queue.add`) stay with supervisors and engineers, because HR is not in
    the capture rules and an approver could never record an HR capture. A project manager at any site
    identifies nobody for marking, at any site (owner, 1 December 2026, G1)."""
    refuse_project_manager(user)
    if site_access(site, 'Supervisor', user) or supervised_users(site, user):
        return require_site(site)
    if hr_may_capture() and is_hr(user) and frappe.db.get_value('Field Site', site, 'enabled'):
        return frappe.get_doc('Field Site', site)
    refuse('You cannot record attendance at this site.', 'not_allowed', frappe.PermissionError)


def examine(model, jpeg):
    """(template, chance of a live face or None). Engines without a live-face check give None."""
    if callable(getattr(model, 'examine', None)):
        template, live = model.examine(jpeg)
        return template, live
    return model.embed(jpeg), None


def examine_aligned(model, jpeg, points=None):
    """(template, live, alignment): with the phone's five points (already in the read photo's pixels) the engine
    lines the face up on them when they are usable (P135); 'server' when it used its own."""
    if points is not None and callable(getattr(model, 'examine_with', None)):
        return model.examine_with(jpeg, points)
    template, live = examine(model, jpeg)
    return template, live, 'server'


def points_for(photo, jpeg, value):
    """The phone's points (face_offline.phone_points) moved into the pixels of the photo the server reads."""
    points = checked(face_offline.phone_points, value)
    if not points:
        return None
    import base64
    import io
    from PIL import Image, ImageOps
    try:
        sent = ImageOps.exif_transpose(Image.open(io.BytesIO(base64.b64decode(str(photo).split(',', 1)[1])))).size
        used = Image.open(io.BytesIO(jpeg)).size
    except Exception:
        return None
    return face_offline.scale_points(points, sent, used)


def read(model, photo):
    from erpnext_drive_integrations.custom_hr.service import decode_photo
    try:
        return examine(model, decode_photo(photo))
    except ValueError:
        refuse(NO_CLEAR_FACE, 'no_clear_face')


def embed(model, photo):
    return read(model, photo)[0]


def save_doc(doc):
    doc.flags.field_service = True
    doc.flags.ignore_permissions = True
    doc.save() if not doc.is_new() else doc.insert()
    return doc


def changed(employee, action='Changed'):
    """A new version of the phones' face download (P135): this worker's active templates changed or were removed."""
    doc = frappe.get_doc(dict(doctype=CHANGE, employee=employee, action=action, changed_at=now_datetime()))
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)


def delete_templates(employee):
    if frappe.db.exists(ENROLMENT, employee):
        # P290's alerts about this registration (open or closed) go with it, in the same transaction: closed and taken
        # off the phones, then removed, because Frappe refuses to delete a record that a Notification Record still
        # points to (found on the test site, 20 December 2026). Its history stays on its Biometric Consent.
        resolve_alert(employee)
        frappe.db.delete('Notification Record', {'reference_doctype': ENROLMENT, 'reference_name': employee})
        frappe.delete_doc(ENROLMENT, employee, ignore_permissions=True, delete_permanently=True,
                          flags=frappe._dict(field_service=True))
        changed(employee, 'Removed')
        return True
    return False


def end_consent(employee, status, reason, code=None, user=None):
    for name in frappe.get_all(CONSENT, filters={'employee': employee, 'status': 'Active'}, pluck='name'):
        doc = frappe.get_doc(CONSENT, name)
        doc.status, doc.ended_at, doc.end_reason = status, now_datetime(), reason[:500]
        doc.end_code, doc.ended_by = code, user
        save_doc(doc)


def deleted_before(employee):
    """The reason code when this worker's face was deleted before (Employment ended or Wrong face found): a new
    registration then needs HR's identity check and the project manager's approval."""
    rows = frappe.get_all(CONSENT, filters={'employee': employee,
                                            'end_code': ['in', list(face_offline.DELETION_REASONS)]},
                          fields=['end_code'], order_by='ended_at desc', limit=1)
    return rows[0].end_code if rows else None


def blocked_faces(model_id):
    """The faces found wrong, of this model: they stay blocked under every name."""
    found = {}
    for row in frappe.get_all(BLOCKED, filters={'model_id': model_id}, fields=['name', 'templates']):
        if row.templates:
            found[row.name] = json.loads(decrypt(row.templates))
    return found


def block_face(employee, user, remarks=''):
    """Keep a wrong face (encrypted) so it can never be registered again, under any name."""
    row = frappe.db.get_value(ENROLMENT, employee, ['model_id', 'templates', 'pending_templates', 'pending_model_id'],
                              as_dict=True)
    if not row:
        return False
    for model_id, templates in ((row.model_id, row.templates), (row.pending_model_id, row.pending_templates)):
        if templates and model_id:
            save_doc(frappe.get_doc(dict(doctype=BLOCKED, employee=employee, model_id=model_id, templates=templates,
                                         blocked_by=user, blocked_at=now_datetime(), remarks=str(remarks or '')[:500])))
    return True


def unblock_face(name, reason):
    """Lift a face found wrong (review of #218): an HR manager only, with a reason (10 to 300 characters). The
    encrypted templates are removed, so the face is no longer refused; who, when and why stay on the record and in
    its version history; HR managers and the project manager of the worker's site are told."""
    user = require_user()
    if CONFIRMER_ROLE not in set(frappe.get_roles(user)):
        refuse('Only an HR manager can lift a blocked face.', 'not_allowed', frappe.PermissionError)
    reason = str(reason or '').strip()
    if not 10 <= len(reason) <= 300:
        refuse('Give the reason for lifting the block in 10 to 300 characters.', 'unblock_reason')
    if not frappe.db.exists(BLOCKED, name):
        refuse('This blocked face was not found.', 'not_registered')
    doc = frappe.get_doc(BLOCKED, name)
    if doc.get('state') == 'Unblocked':
        refuse('This face is no longer blocked.', 'not_registered')
    doc.update(dict(state='Unblocked', templates='', unblocked_by=user, unblocked_at=now_datetime(),
                    unblock_reason=reason))
    save_doc(doc)
    tell(hr_managers() + site_approvers(worker_site(doc.employee)), 'A blocked face was lifted', BLOCKED, name,
         skip=user)
    return {'name': name, 'state': 'Unblocked'}


def adaptive_of(row):
    """The self-update templates of an enrolment row ([{"at", "template"}]); none when unreadable."""
    if not row.get('adaptive_templates'):
        return []
    try:
        return json.loads(decrypt(row.adaptive_templates))
    except Exception:
        return []


def add_adaptive(employee, probe, at, limits):
    """A strong, live match the server confirmed becomes a self-update template of this worker (P135), up to the
    setting, the oldest replaced first. The registration's templates are never touched here."""
    row = frappe.db.get_value(ENROLMENT, employee, ['adaptive_templates', 'templates'], as_dict=True)
    if not row or not row.templates or limits['adaptive_templates'] <= 0:
        return False
    items = face_offline.add_adaptive(adaptive_of(row), face.normalise(probe), at, limits['adaptive_templates'])
    frappe.db.set_value(ENROLMENT, employee, {'adaptive_templates': encrypt(json.dumps(items)) if items else '',
                                              'adaptive_count': len(items), 'adaptive_updated_at': now_datetime()},
                        update_modified=False)
    changed(employee)
    return True


def hr_managers():
    users = frappe.get_all('Has Role', filters={'role': CONFIRMER_ROLE, 'parenttype': 'User'}, pluck='parent',
                           distinct=True)
    return sorted(u for u in users if u not in ('Administrator', 'Guest') and frappe.db.get_value('User', u, 'enabled'))


def site_approvers(site):
    """The site's project managers: enabled Approver members of an enabled site, whose user is enabled (P290 review: a
    disabled user is nobody's second project manager)."""
    if not site or not frappe.db.get_value('Field Site', site, 'enabled'):
        return []
    users = set(frappe.get_all('Field Site Member', filters={'parent': site, 'team_role': 'Approver', 'enabled': 1},
                               pluck='user'))
    return sorted(u for u in users if u and frappe.db.get_value('User', u, 'enabled'))


def tell(people, title, doctype=None, name=None, skip=None):
    """Notification Log rows (the people's bell and the app's notices). Titles carry no face data."""
    from erpnext_drive_integrations.custom_hr.service import notify
    for person in sorted(set(people) - {skip}):
        notify(person, title, frappe._dict(doctype=doctype, name=name) if doctype else None)


def live_step_required(site):
    """Field Site `face_live_step_required` (P125, off by default so older apps keep working)."""
    return bool(site and frappe.db.get_value('Field Site', site, 'face_live_step_required'))


def live_step_passed(site, live_step):
    """1 when the app reports a passed live-person step, else 0; refuses where the site requires a passed step."""
    return checked(face.live_step_outcome, live_step, live_step_required(site))


def knows_faces(user, site=None):
    """Who may learn whose face another one resembles, and so say it is a look-alike: not an administrator (owner, 27 December
    2026)."""
    from erpnext_drive_integrations.custom_hr import teams
    from erpnext_drive_integrations.custom_hr.access import sees_people
    return bool(sees_people(user) or is_hr_head(user) or (site and teams.is_hr_exec(site, user)))


def duplicate_message(user, other, site=None):
    """Only the HR Head and the HR Exec of the registered worker's site learn whom (review of P159, L6):
    anyone else could otherwise test any photograph against the company."""
    from erpnext_drive_integrations.custom_hr import teams
    if knows_faces(user, site):
        name = frappe.db.get_value('Employee', other, 'employee_name') or other
        return f'This face is already enrolled as {name} ({other}). One person can be enrolled as one employee only.'
    return ('This face is already enrolled as another employee. One person can be enrolled as one employee only; '
            'HR can look into it.')


def read_aligned(model, photo, points):
    """A photograph read with the phone's five points (P135), when the engine may use them; the numbers are always the
    server's own, computed from the image: numbers computed by a phone are never stored."""
    from erpnext_drive_integrations.custom_hr.service import decode_photo
    jpeg = decode_photo(photo)
    try:
        template, live, _ = examine_aligned(model, jpeg, points_for(photo, jpeg, points))
    except ValueError:
        refuse(NO_CLEAR_FACE, 'no_clear_face')
    return template, live


def enrol(employee, photos, consent, live_step=None, override_reason=None, points=None, straight_on=False):
    """Register a worker's face from photographs (P95). Since P135 the phone may send, per photo, the five points it
    aligned on (`points`, a list as long as `photos`, each five [x, y] or null), and `straight_on` for its five
    straight-on frames: the registration is then one template, the unit-length mean of the frames, as the phone
    makes it. The server always computes the numbers itself from the images and runs its own live-face check."""
    user = require_user()
    worker = frappe.db.get_value('Employee', employee, ['name', 'employee_name', 'status'], as_dict=True)
    if not worker or worker.status != 'Active':
        refuse('Choose an active employee.', 'not_active_employee')
    require_registrar(worker.name, user)
    age_rules.check(worker.name, age_rules.FACE)  # P421: nobody under 18
    agreement = checked(face.validate_consent, consent)
    # P172 (owner, 2 December 2026, agreement version 4 approved): a face is registered only under the agreement in
    # force; an acceptance of an older version is refused, and the person accepts the current one first.
    checked(face.current_agreement_accepted, agreement, face.agreement(config().get('agreement'))['version'])
    passed = live_step_passed(worker_site(worker.name), live_step)
    reason = checked(face.validate_override_reason, override_reason)
    if not isinstance(photos, list) or not photos or len(photos) > MAXIMUM_PHOTOS:
        refuse(f'Send between 1 and {MAXIMUM_PHOTOS} photographs.', 'photos_invalid')
    exists = frappe.db.exists(ENROLMENT, worker.name)
    existing = frappe.db.get_value(ENROLMENT, worker.name, ['model_id', 'awaiting_confirmation', 'pending_kind',
                                                            'reregistration'], as_dict=True) if exists else None
    model, limits = engine(), rules()
    # Which registration this is (P135, face_offline.registration_kind): a first one; again after the face model
    # changed; a re-registration (only with a request, by the rule of three failed attempts); or after a deletion (a
    # rehire, or a wrong face found), which needs HR's identity check and the project manager's approval. One still
    # waiting keeps its kind and its request when registered again.
    open_request = frappe.db.get_value(REREGISTRATION, {'employee': worker.name, 'state': 'Open'}, 'name') \
        if existing else None
    kind, request = (FIRST, None) if waiting_first(existing) else checked(
        face_offline.registration_kind, existing.model_id if existing else None,
        str(model.model_id), bool(existing and existing.awaiting_confirmation),
        existing.pending_kind if existing else None, open_request,
        existing.reregistration if existing else None,
        None if exists else deleted_before(worker.name))
    kind = first_or(kind, worker.name)  # a first registration waits for the project manager (1 December 2026)
    after_deletion = kind == 'after_deletion'
    if after_deletion and not may_register(user, worker_site(worker.name)) and not is_manager(user):
        refuse('This worker’s face was deleted before. Registering it again needs HR’s identity check in person.',
               'hr_identity_check_needed', frappe.PermissionError)
    if points not in (None, '') and (not isinstance(points, list) or len(points) != len(photos)):
        refuse('Send the face points for every photograph, or none.', 'capture_invalid')
    readings = [read_aligned(model, p, points[i]) if points not in (None, '') and points[i] else read(model, p)
                for i, p in enumerate(photos)]
    # `not (live >= floor)`: a failed reading (NaN) is never taken as live (P95 follow-up, 30 November 2026).
    if any(live is not None and not (live >= limits['live_floor']) for _, live in readings):
        refuse(face.PHOTO_OF_A_PHOTO, 'not_live')
    templates = checked(face.validate_enrolment, [template for template, _ in readings], limits)
    if straight_on in (True, 1, '1', 'true'):
        templates = [face.mean_template(templates)]  # one registration, as the phone makes it (P135)
    if face.same_face_elsewhere(templates, blocked_faces(str(model.model_id)), limits):
        # A face found wrong stays blocked under every name (owner, 30 November 2026). Nobody is told whose.
        refuse('This face cannot be registered. HR can look into it.', 'face_blocked')
    if kind is None and existing and existing.model_id and str(existing.model_id) != str(model.model_id):
        # Owner, 1 December 2026 (P159, 8): again after the face model changed is used at once only when the server
        # finds it is the same person as the confirmed old face; otherwise it waits for the project manager.
        if not same_person_after_upgrade(model, worker.name, templates, limits['match']):
            kind = MODEL_CHANGE
    from erpnext_drive_integrations.custom_hr import owner_recovery
    if kind is None and existing and owner_recovery.must_wait(worker.name):
        kind = MODEL_CHANGE   # P398: the owner's saved face is replaced only once the owner accepted the new one
    failed_check = None
    if kind == 'reregistration':
        # At least one photo of a failed attempt the server checked, and the new face must reach the match line
        # against them (P135; review of #218: a phone's word alone never opens a re-registration).
        probes = failed_probes(worker.name)
        failed_check = round(max(face.worker_score(face.normalise(p), templates) for p in probes), 4) if probes else -1
        checked(face_offline.reregistration_photos_check, probes, failed_check, limits['match'])
    others = enrolled_templates(str(model.model_id), exclude=worker.name)
    twin = face.same_face_elsewhere(templates, others, limits)
    override = {}
    if twin:
        # A genuine look-alike (a twin): only HR, who are told whom, may enrol anyway with a reason
        # (P125). Anyone else gets the nameless refusal, with or without a reason.
        if not (reason and knows_faces(user, worker_site(worker.name))):
            refuse(duplicate_message(user, twin[0], worker_site(worker.name)), 'duplicate_face')
        override = dict(look_alike_of=twin[0], look_alike_reason=reason, look_alike_override_by=user,
                        look_alike_override_at=now_datetime())
    # A registration that waits (the look-alike override, a re-registration, one after a deletion) is not used for
    # matching until it is confirmed (owner, 30 November 2026); a re-registration and one after a deletion by the
    # project manager only (P135).
    if override and kind is None:
        kind = 'look_alike'
    second = kind is not None
    # P290: a first registration is listed for HR (`registrations_list`), with the new face's closest score against
    # every other confirmed face (only the score; whose face is never kept here).
    listed = dict(registration_kind=FIRST, registration_site=worker_site(worker.name), registration_state='Waiting',
                  closest_other_score=closest_other(templates, others, limits)) if kind == FIRST else {}
    end_consent(worker.name, 'Replaced', 'Enrolled again')
    record = save_doc(frappe.get_doc(dict(doctype=CONSENT, employee=worker.name, employee_name=worker.employee_name,
                                          status='Active', accepted_at=now_datetime(), recorded_by=user,
                                          identity_checked_by=user, live_step_passed=passed, **agreement,
                                          **override, **listed)))
    doc = frappe.get_doc(ENROLMENT, worker.name) if exists else frappe.new_doc(ENROLMENT)
    doc.update(dict(employee=worker.name, employee_name=worker.employee_name, site=worker_site(worker.name),
                    consent=record.name))
    if second:
        doc.update(dict(awaiting_confirmation=1, pending_model_id=str(model.model_id), pending_angle_count=len(templates),
                        pending_enrolled_by=user, pending_enrolled_at=now_datetime(), pending_kind=kind,
                        reregistration=request, failed_photos_score=failed_check,
                        pending_templates=encrypt(json.dumps(templates))))
        if not exists:  # the look-alike: nothing of this person is matched until it is confirmed
            doc.update(dict(model_id=str(model.model_id), angle_count=0, enrolled_by=user, enrolled_at=now_datetime(),
                            templates=''))
    else:
        if exists and doc.get('templates'):
            doc.face_replaced_at = now_datetime()  # again after the face model changed (P159: shown in face_people)
        doc.update(dict(model_id=str(model.model_id), angle_count=len(templates), enrolled_by=user,
                        enrolled_at=now_datetime(), templates=encrypt(json.dumps(templates)), **afresh(),
                        **NOTHING_PENDING))
    save_doc(doc)
    if second:
        notify_confirmers(worker.name, user, kind)
    else:
        changed(worker.name)
    if request:
        frappe.db.set_value(REREGISTRATION, request, {'state': 'Registered', 'registered_by': user,
                                                      'registered_at': now_datetime()})
    return {'employee': worker.name, 'angles': len(templates), 'consent': record.name, 'live_step_passed': passed,
            'look_alike_override': bool(override), 'awaiting_confirmation': bool(second), 'kind': kind or 'first'}


NOTHING_PENDING = dict(awaiting_confirmation=0, pending_model_id=None, pending_angle_count=0, pending_enrolled_by=None,
                       pending_enrolled_at=None, pending_templates='', pending_kind=None, reregistration=None,
                       failed_photos_score=None)
# The kind of a first registration. Every kind of a pending registration is confirmed only by the project manager (an
# approver of the worker's site; owner, 1 December 2026), so the kinds that were "project manager only" are no list
# any more.
FIRST = 'first'
# Again after the face model changed, when the server could not confirm it is the same person (P159).
MODEL_CHANGE = 'model_change'
SAME_PERSON_PHOTOS = 5  # how many of the worker's latest approved face marks the new face is compared with


def waiting_first(existing):
    """A first registration that still waits for the project manager: registering again replaces it, and it stays a
    first registration (owner, 1 December 2026)."""
    return bool(existing and existing.get('awaiting_confirmation') and existing.get('pending_kind') == FIRST)


def has_confirmed_face(employee):
    """Whether the worker has a confirmed face in use (registration templates), whatever the model."""
    return bool(frappe.db.exists(ENROLMENT, {'employee': employee, 'templates': ['is', 'set']}))


def closest_other(templates, others, limits):
    """P290: the new face's highest score against any other employee's confirmed face of this model, rounded to four
    places; None when there is no other face. Only the number: never whose face it is."""
    nearest = face.same_face_elsewhere(templates, others, dict(limits, same_face=-1.0))
    return nearest[1] if nearest else None


def check_in_needed(employee):
    """P290 (owner, 17 December 2026, decision (a) on #225): a first registration waits for the project manager (P156),
    and checking in needs a confirmed face, so a project manager without a confirmed face of their own could never
    confirm the first faces of a new site. Deciding a waiting first registration therefore needs no check-in today
    while the person deciding has an active employee record but no confirmed face. Every other decision, and this one
    once their own face is confirmed, keeps "check in first" (P172). Review of P290 (no manual cheating): a first
    registration that looked like someone else's face (`look_alike_first`) keeps it, and so does a decider whose own
    face was found wrong or whose own first registration was rejected (`own_face_refused`)."""
    from erpnext_drive_integrations.custom_hr import presence
    user = frappe.session.user
    waiting = frappe.db.get_value(ENROLMENT, employee, ['pending_kind', 'consent', 'pending_enrolled_by'], as_dict=True)
    # Second Opus recheck: only the person who may decide it is ever exempt, so the answer (`no_check_in` or not) tells
    # nobody else whether a worker has a waiting first or look-alike registration.
    if not waiting or waiting.get('pending_kind') != FIRST or not may_confirm(employee, user, waiting.get('pending_enrolled_by'), FIRST):
        return True
    from erpnext_drive_integrations.custom_hr import teams
    if not teams.is_project_manager(worker_site(employee), user):
        return True  # the HR Head deciding a sole project manager's first face: the full gate (P290)
    if look_alike_first(waiting.get('consent')):
        return True
    own = presence.employee_of(user)
    return not own or has_confirmed_face(own) or own_face_refused(user, own)


def look_alike_first(consent):
    """A first registration registered anyway although it looked like another employee's face (P125: the consent's
    `look_alike_of`): it keeps the check-in for its decision (review of P290)."""
    return bool(consent and frappe.db.get_value(CONSENT, consent, 'look_alike_of'))


def own_face_refused(user, employee):
    """The person's own face was deleted as a wrong face, or a registration of their own face was rejected, of any kind
    (review of P290): no exemption from the check-in for them. Every Employee record of the user counts (a rehire gets
    a new record). A decision since P290 is marked `registration_state`; one before it is known by its end reason."""
    employees = sorted(set(frappe.get_all('Employee', filters={'user_id': user}, pluck='name') or []) | {employee})
    mine = {'employee': ['in', employees]}
    return bool(frappe.db.exists(CONSENT, dict(mine, end_code='wrong_face'))
                or frappe.db.exists(CONSENT, dict(mine, registration_state='Rejected'))
                or frappe.db.exists(CONSENT, dict(mine, end_reason=['like', '%registration rejected%'])))


def first_or(kind, employee):
    """The kind of a registration, with a first one named as such (owner, 1 December 2026: a first registration
    waits for the project manager's approval like a second one, and until then the worker is not registered).
    "Again after the face model changed" for a worker with a confirmed face stays in use at once, as before."""
    if kind is None and not has_confirmed_face(employee):
        return FIRST
    return kind


def afresh():
    """A confirmed (re-)registration starts the worker afresh: no self-update templates of the old face, no failed
    attempts, no pick block."""
    now = now_datetime()
    return dict(adaptive_templates='', adaptive_count=0, standing_reset_at=now, attempts_cleared_at=now, pick_blocked=0)


# The HR manager: lifts a blocked face and is told of face events. Since 1 December 2026 (owner) they no longer
# confirm registrations; only the project manager does (`may_confirm`).
CONFIRMER_ROLE = 'HR Manager'


def notify_confirmers(employee, user, kind=None):
    """Tell the project managers of the worker's site that a registration waits for them."""
    title = {'reregistration': 'A face re-registration needs your approval',
             'after_deletion': 'A face registration after a deletion needs your approval',
             FIRST: 'A first face registration needs your approval',
             MODEL_CHANGE: 'A face registered again after the face model changed needs your approval'}.get(
        kind, 'A second face registration needs your confirmation')
    site = worker_site(employee)
    tell(site_approvers(site), title, ENROLMENT, employee, skip=user)
    if kind == FIRST:
        alert_confirmers(employee, user, site)


# The state a waiting first registration's alert is made for (notifications.service.state_now reads it back).
ALERT_STATE = 'first'


def confirmers(employee):
    """P290: who may confirm this worker's waiting first registration now (`may_confirm`): the site's project managers,
    and the HR Head only for a site's only project manager. Empty when no first registration waits."""
    row = frappe.db.get_value(ENROLMENT, employee, ['awaiting_confirmation', 'pending_kind', 'pending_enrolled_by'],
                              as_dict=True)
    if not row or not row.awaiting_confirmation or row.pending_kind != FIRST:
        return []
    site = worker_site(employee)
    return [u for u in sorted(set(site_approvers(site)) | set(hr_managers()))
            if may_confirm(employee, u, row.pending_enrolled_by, FIRST)]


def alert_confirmers(employee, user=None, site=None):
    """P290 (owner's agent on #225, 17 December 2026): a waiting first registration rings on the phones of the people
    who may confirm it (`confirmers`), as an approval (`decide`, high priority, like a team's marks), through the
    notification service: data only, no name, no face, never the worker or the person who registered it. The alerts
    follow who may decide (Opus review): run again on a re-registration, a move of the worker, a project manager joining
    or leaving the site, and hourly (notifications.service.heal); whoever no longer may decide loses it. Closed when it
    is decided (`resolve_alert`), and reminded hourly like every approval. `user` and `site` are kept for the callers."""
    if (frappe.conf.get('cloud_features') or {}).get('notifications', True) is False:
        return
    try:
        from erpnext_drive_integrations.notifications import rules as notice_rules
        from erpnext_drive_integrations.notifications import service as notices
        people = confirmers(employee)
        notices.close_others(ENROLMENT, employee, people)
        notices.notify(people, notice_rules.DECIDE, ENROLMENT, employee, reason='approval', state=ALERT_STATE,
                       site=worker_site(employee))
    except Exception:  # noqa: BLE001 - the bell (tell) and the list already reach them; never fail the registration
        frappe.log_error(title='Face registration: the project managers were not alerted')


def waiting_firsts(site=None):
    """The workers whose first registration waits, of one site or all."""
    filters = {'awaiting_confirmation': 1, 'pending_kind': FIRST}
    if site:
        filters['site'] = site
    return frappe.get_all(ENROLMENT, filters=filters, pluck='name')


def on_assignment_change(doc, method=None):
    """A worker moved to another site (or their team ended): their waiting first face's alerts follow (P290)."""
    if doc.get('employee') and doc.employee in set(waiting_firsts()):
        alert_confirmers(doc.employee)


def on_site_update(doc, method=None):
    """A project manager joined or left the site (its member list), or the site was switched off: the alerts of the
    site's waiting first faces follow (P290). The worker's own site is read again, not only the enrolment's."""
    for employee in set(waiting_firsts(doc.name)) | {
            e for e in waiting_firsts() if worker_site(e) == doc.name}:
        alert_confirmers(employee)


def resolve_alert(employee):
    """The registration was decided (or is gone): its waiting alerts close and leave the phones."""
    try:
        from erpnext_drive_integrations.notifications import service as notices
        notices.resolve(ENROLMENT, employee)
    except Exception:  # noqa: BLE001 - the hourly check closes it (notifications.service.heal, state_now)
        frappe.log_error(title='Face registration: the waiting alert was not closed')


def may_confirm(employee, user, enrolled_by, kind=None, requested_by=None):
    """Only the project manager (approver) of the worker's site decides a waiting registration, of every kind (first,
    second, look-alike, re-registration, after a deletion; owner, 1 December 2026: confirming is an approval, the
    project manager's job), and never the person who registered the face, nor the one who asked for the
    re-registration, nor the worker. A worker without a site has no project manager: nobody decides until they are
    assigned (`confirm_registration` refuses with `worker_has_no_site`). One narrow exception (P290, owner 17 December
    2026): the first face of the site's only project manager is decided by the HR Head (`hr_head_decides`)."""
    worker_user = frappe.db.get_value('Employee', employee, 'user_id')
    if user in (enrolled_by, requested_by) or worker_user == user:
        return False
    site = worker_site(employee)
    # The project manager of the site, as a member: not the admin, not HR (P159: fixed in the code).
    from erpnext_drive_integrations.custom_hr import teams
    return bool(site and teams.is_project_manager(site, user)) or hr_head_decides(site, worker_user, user, kind)


def hr_head_decides(site, worker_user, user, kind):
    """P290 (owner, 17 December 2026, on #225): a site's only project manager cannot confirm their own first face, and
    no other project manager of the site exists to do it, so in that one case the HR Head (HR Manager) confirms or
    rejects it, with every rule of an approval (the day's check-in, the key phone, the signature: never the P290
    check-in exemption). Any other worker, any other kind, or a second project manager on the site: no."""
    return bool(kind == FIRST and site and worker_user and is_hr_head(user)
                and site_approvers(site) == [worker_user])


def may_confirm_somewhere(employee, user, enrolled_by, requested_by=None):
    """A project manager (an approver of an enabled site) who is not the registrar, the one who asked or the worker:
    the person to tell that a worker without a site must first be assigned to one (`worker_has_no_site`)."""
    if user in (enrolled_by, requested_by) or frappe.db.get_value('Employee', employee, 'user_id') == user:
        return False
    return bool(site_ids(user, 'Approver'))


def registrations_to_confirm(site=None):
    """The registrations waiting for this person: a project manager sees those of the workers of their sites (owner,
    1 December 2026: only the project manager confirms). No templates and no photographs."""
    user = require_user()
    filters = {'awaiting_confirmation': 1}
    if site:
        filters['site'] = site
    rows = frappe.get_all(ENROLMENT, filters=filters, fields=['employee', 'employee_name', 'site', 'consent',
                                                               'pending_enrolled_by', 'pending_enrolled_at',
                                                               'angle_count', 'pending_kind', 'reregistration',
                                                               'failed_photos_score'],
                          order_by='pending_enrolled_at asc', limit=200)
    found = []
    for row in rows:
        request = frappe.db.get_value(REREGISTRATION, row.reregistration, ['requested_by', 'reason'], as_dict=True) \
            if row.reregistration else None
        if not may_confirm(row.employee, user, None, row.pending_kind, request.requested_by if request else None):
            continue
        look_alike = bool(row.consent and frappe.db.get_value(CONSENT, row.consent, 'look_alike_of'))
        found.append({'employee': row.employee, 'employee_name': row.employee_name, 'site': row.site,
                      # P290 (Opus recheck): the site's name, for someone who is no member of it (the HR Head).
                      'site_label': frappe.db.get_value('Field Site', row.site, 'site_name') if row.site else None,
                      'registered_by': row.pending_enrolled_by, 'registered_at': row.pending_enrolled_at,
                      'version': str(row.pending_enrolled_at) if row.pending_enrolled_at else None,
                      'look_alike': look_alike, 'replaces_a_face': bool(row.angle_count),
                      'kind': row.pending_kind or ('look_alike' if look_alike else 'second'),
                      'requested_by': request.requested_by if request else None,
                      'request_reason': request.reason if request else None,
                      'failed_photos_score': row.failed_photos_score,
                      'may_decide': row.pending_enrolled_by != user})
    # NP-8, NM-1 (on #225, 10 December 2026): who registered and who asked, by name and role word, never by user ID.
    from erpnext_drive_integrations.custom_hr import service
    people = {}
    for field in ('registered_by', 'requested_by'):
        service.with_names(found, field, cache=people)
    return {'registrations': found}


LIST_MOST = 50  # P290: the most rows of `registrations_list` at a time


def list_page(start, limit):
    """(start, limit) of a list read page by page: from 0 on, 1 to LIST_MOST rows (20 when not sent); else
    `paging_invalid`."""
    try:
        start, limit = (0 if start in (None, '') else int(start)), (20 if limit in (None, '') else int(limit))
    except (TypeError, ValueError):
        start, limit = -1, 0
    if start < 0 or not 1 <= limit <= LIST_MOST:
        refuse(f'Ask for a page of 1 to {LIST_MOST} rows from 0 on.', 'paging_invalid')
    return start, limit


def registrations_list(start=0, limit=20):
    """P290: every first face registration, newest first, for HR (HR Manager, HR User): who, when, registered by
    whom, the closest score against another person's face, and the state: `waiting`, `confirmed`, `rejected`, or
    `stopped` (it waited and its consent ended: registered again, or the person left). The HR Head sees every site's;
    an HR Exec their projects' sites. No templates, no photographs. Paged: `start`, `limit` (1 to 50); `more`."""
    user = require_user()
    if not is_hr(user):
        refuse('Only HR sees the list of new face registrations.', 'not_allowed', frappe.PermissionError)
    start, limit = list_page(start, limit)
    filters = {'registration_kind': FIRST}
    if not is_hr_head(user):
        filters['registration_site'] = ['in', site_ids(user, 'HR Exec') or ['']]
    rows = frappe.get_all(CONSENT, filters=filters, fields=['name', 'employee', 'employee_name', 'registration_site',
                                                            'accepted_at', 'recorded_by', 'closest_other_score',
                                                            'registration_state', 'status', 'decided_by',
                                                            'decided_at'],
                          order_by='accepted_at desc, name desc', limit_start=start, limit_page_length=limit + 1)
    found = []
    for row in rows[:limit]:
        state = (row.registration_state or 'Waiting').lower()
        if state == 'waiting' and row.status != 'Active':
            state = 'stopped'
        found.append({'employee': row.employee, 'employee_name': row.employee_name, 'site': row.registration_site,
                      'site_label': frappe.db.get_value('Field Site', row.registration_site, 'site_name')
                      if row.registration_site else None, 'registered_at': row.accepted_at, 'registered_by': row.recorded_by,
                      'closest_other_score': row.closest_other_score, 'state': state,
                      'decided_by': row.decided_by, 'decided_at': row.decided_at})
    from erpnext_drive_integrations.custom_hr import service
    people = {}
    for field in ('registered_by', 'decided_by'):
        service.with_names(found, field, cache=people)
    return {'registrations': found, 'more': len(rows) > limit}


def same_registration(waiting_since, version):
    """Whether the waiting registration is still the one the person opened (P135, owner 1 December 2026): its
    `version` is the time it was registered, as `registrations_to_confirm` gives it. No version: decided as before."""
    if version is None or str(version).strip() == '':
        return True
    from frappe.utils import get_datetime
    try:
        return get_datetime(str(version).strip()) == get_datetime(waiting_since)
    except (TypeError, ValueError):
        return False


def confirm_registration(employee, decision, reason=None, version=None):
    """Confirm a waiting registration (its templates replace the ones in use: a re-registration needs no removal of
    the earlier face, it is replaced here) or reject it with a reason (they are deleted; a look-alike with no face
    before keeps none). Only the project manager of the worker's site decides (`may_confirm`); a worker without a
    site is refused (`worker_has_no_site`). With `version`, a registration that changed since the person opened it
    is not decided (`changed`)."""
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(ENROLMENT, employee, field='pending_enrolled_at')  # the list's `version` (fifth review, 4)
    presence.guard('approve', check_in=check_in_needed(employee))  # P290: a first registration, see check_in_needed
    user = require_user()
    if not frappe.db.exists(ENROLMENT, employee):
        refuse('There is no face registration of this worker.', 'not_registered')
    doc = frappe.get_doc(ENROLMENT, employee)
    if not doc.get('awaiting_confirmation'):
        refuse('There is no second registration of this worker to confirm.', 'not_registered')
    kind = doc.get('pending_kind')
    requested_by = frappe.db.get_value(REREGISTRATION, doc.reregistration, 'requested_by') \
        if doc.get('reregistration') else None
    if not may_confirm(employee, user, doc.pending_enrolled_by, kind, requested_by):
        # The permission first: only a project manager (an approver of some site) other than the registrar, the one
        # who asked and the worker learns that the worker has no site.
        if worker_site(employee) or not may_confirm_somewhere(employee, user, doc.pending_enrolled_by, requested_by):
            refuse('Only the project manager of the worker’s site, other than the person who registered the face, '
                   'can confirm it.', 'not_allowed', frappe.PermissionError)
        refuse('This worker has no site, so no project manager can confirm the face. Assign the worker to a site '
               'first.', 'worker_has_no_site')
    if not same_registration(doc.get('pending_enrolled_at'), version):
        refuse('This registration changed after you opened it. Refresh before deciding.', 'changed',
               frappe.TimestampMismatchError)
    decision, reason = checked(face.validate_confirmation, decision, reason)
    registered_by, request = doc.pending_enrolled_by, doc.get('reregistration')
    if decision == 'Confirm':
        age_rules.check(employee, age_rules.APPROVE)  # P421: nobody under 18; a rejection stays possible
        if doc.get('templates'):
            doc.face_replaced_at = now_datetime()  # a face in use is replaced (P159: shown in face_people)
        # The new face replaces the old one; the old face's self-update templates and failed attempts go with it.
        doc.update(dict(model_id=doc.pending_model_id, angle_count=doc.pending_angle_count, enrolled_by=registered_by,
                        enrolled_at=doc.pending_enrolled_at, templates=doc.pending_templates, **afresh()))
    doc.update(dict(NOTHING_PENDING, confirmed_by=user, confirmed_at=now_datetime(), confirmation_remarks=reason))
    if doc.get('consent'):  # P290: HR's list of new registrations, and a rejection of any kind marked (own_face_refused)
        frappe.db.set_value(CONSENT, doc.consent, {'registration_state': 'Confirmed' if decision == 'Confirm'
                                                   else 'Rejected', 'decided_by': user, 'decided_at': now_datetime()})
    removed = False
    if decision == 'Reject' and not doc.templates:
        removed = delete_templates(employee)
        end_consent(employee, 'Ended', f'{"First" if kind == FIRST else "Second"} registration rejected: {reason}')
    else:
        save_doc(doc)
        if decision == 'Confirm':
            changed(employee)
    if request:
        frappe.db.set_value(REREGISTRATION, request, {'state': 'Approved' if decision == 'Confirm' else 'Rejected',
                                                      'decided_by': user, 'decided_at': now_datetime(),
                                                      'decision_remarks': reason})
    resolve_alert(employee)  # P290: decided here, so the other project managers' alerts go
    from erpnext_drive_integrations.custom_hr.service import notify
    if registered_by and registered_by != user:
        notify(registered_by, f'{"First" if kind == FIRST else "Second"} face registration '
                              f'{"confirmed" if decision == "Confirm" else "rejected"}',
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
    for row in frappe.get_all(ENROLMENT, filters={'employee': ['in', employees]},
                              fields=['employee', 'model_id', 'templates', 'adaptive_templates']):
        if not row.templates:
            continue  # a look-alike's registration that nobody has confirmed yet: nothing to match
        if row.model_id != model_id:
            stale.append(row.employee)
            continue
        # Matching uses the registration's templates and the self-update ones (P135).
        roster[row.employee] = json.loads(decrypt(row.templates)) + [a['template'] for a in adaptive_of(row)]
    return roster, stale


def active_templates(model_id, employees=None, after=None, limit=None):
    """{employee: {"employee_name", "registration": [...], "adaptive": [...]}} of every registered, active worker of
    this model (or of the given ones), in employee order: what the phones download and what the server's re-check
    of a synced capture compares with."""
    filters = {'model_id': model_id, 'templates': ['is', 'set']}
    if employees is not None:
        filters['employee'] = ['in', sorted(employees) or ['']]
    if after:
        filters['name'] = ['>', after]
    rows = frappe.get_all(ENROLMENT, filters=filters, fields=['employee', 'employee_name', 'templates',
                                                              'adaptive_templates'], order_by='employee asc',
                          limit=limit or 0)
    active = set(frappe.get_all('Employee', filters={'name': ['in', [r.employee for r in rows] or ['']],
                                                     'status': 'Active'}, pluck='name'))
    return {row.employee: {'employee_name': row.employee_name, 'registration': json.loads(decrypt(row.templates)),
                           'adaptive': [a['template'] for a in adaptive_of(row)]}
            for row in rows if row.employee in active}


def enrolled_templates(model_id, exclude=None):
    """Every enrolled employee's templates of this model, for the one-person-one-employee check."""
    found = {}
    for row in frappe.get_all(ENROLMENT, filters={'model_id': model_id}, fields=['employee', 'templates']):
        if row.employee != exclude and row.templates:
            found[row.employee] = json.loads(decrypt(row.templates))
    return found


def recognise(site, photo_bytes, model, limits, picked_employee=None, points=None, keep_probe=False):
    """One photograph against the project's deployed workers (and the test crowd when switched on).
    Returns face.identify's result with the counts of the deployed workers behind it. With `picked_employee`, also
    `picked_score` (that worker's templates, registration and self-update) and `probe`, kept by the caller for the
    re-registration check and never answered."""
    employees = roster_for(site)
    if picked_employee and picked_employee not in employees:
        employees = employees + [picked_employee]
    probe, live, alignment = examine_aligned(model, photo_bytes, points)
    roster, stale = templates_of(employees, str(model.model_id)) if employees else ({}, [])
    crowd = face_crowd.closest(probe, str(model.model_id), config())
    # The margin is also over the synthetic strangers, on every site, as on the phone (owner, 1 December 2026); on a
    # test site with the crowd on, the crowd already competes.
    result = face.identify(probe, roster, limits, live=live, crowd=crowd,
                           strangers=None if crowd else face_crowd.strangers(probe, str(model.model_id)))
    result['deployed'] = len(employees)
    result['not_enrolled'] = len(set(employees) - set(roster) - set(stale))
    result['needs_re_enrolment'] = len(stale)
    result['alignment'] = alignment
    if keep_probe and not picked_employee:
        result['probe'] = face.normalise(probe)  # a session's failed check keeps it (P155); never answered
    if picked_employee:
        unit = face.normalise(probe)
        theirs = roster.get(picked_employee)
        result['picked_score'] = round(face.worker_score(unit, theirs), 4) if theirs else None
        result['probe'] = unit
    return result


def same_person_after_upgrade(model, employee, templates, line, limit=SAME_PERSON_PHOTOS):
    """Whether the new face (`templates`, of the new model) is the same person as the worker's confirmed old face
    (P159): the photos of their latest attendance entries that a matched face mark recorded and the project manager
    approved are read with the new model, and the best must reach the match line. The old face's own numbers are of
    the old model and cannot be compared. No such photo: not confirmed (it waits for the project manager)."""
    photos = frappe.get_all('Field Attendance Entry', filters={'employee': employee, 'state': 'Approved',
                                                              'face_chosen_by': 'matched', 'photo': ['is', 'set']},
                            pluck='photo', order_by='attendance_date desc', limit=limit)
    best = None
    for url in photos:
        name = frappe.db.get_value('File', {'file_url': url, 'is_private': 1,
                                            'attached_to_doctype': 'Field Attendance Entry'}, 'name')
        if not name:
            continue
        try:
            probe, _ = examine(model, frappe.get_doc('File', name).get_content())
        except Exception:  # an unreadable or faceless photo proves nothing
            continue
        score = face.worker_score(face.normalise(probe, len(templates[0])), templates)
        best = score if best is None else max(best, score)
    return best is not None and best >= line


def failed_probes(employee):
    from erpnext_drive_integrations.custom_hr import face_attempts
    return face_attempts.failed_probes(employee)


def own_face_score(model, jpeg, employee):
    """(score, live, unit probe) of one photograph against this worker's registered face (the registration's
    templates and the self-update ones, as matching uses them), or None when the worker has no registered face of
    this model. Raises ValueError when there is no single clear face."""
    theirs = active_templates(str(model.model_id), [employee]).get(employee)
    if not theirs:
        return None
    probe, live, _ = examine_aligned(model, jpeg)
    templates = theirs['registration'] + theirs['adaptive']
    unit = face.normalise(probe, len(templates[0]))
    return round(face.worker_score(unit, templates), 4), live, unit


def check_own_face(employee, jpeg):
    """A person's own check-in (P155; at every site since P172): the selfie must match their own
    registered face on the server. Returns the score; refuses without a registered face, without a clear or live
    face, or when it does not match."""
    if not registered(employee):
        refuse('Your face is not registered, and every check-in checks it. Ask HR to register it.',
               'face_not_registered')
    model, limits = engine(), rules()
    try:
        found = own_face_score(model, jpeg, employee)
    except ValueError:
        refuse(NO_CLEAR_FACE, 'no_clear_face')
    except (frappe.ValidationError, frappe.PermissionError):
        raise
    except Exception:  # the engine itself failed: a clear answer, not a server error
        frappe.log_error(title='Own check-in face check failed', defer_insert=True)
        refuse('The face engine could not read this photograph. Try again; if it repeats, tell HR.', 'engine_failed')
    if found is None:  # registered with an earlier face model
        refuse('Your face must be registered again for your check-in. Ask HR.', 'face_not_registered')
    score, live, _ = found
    # P172 review: a face engine that gives no live reading is refused, never passed silently (an own check-in is the
    # day's proof of presence).
    if live is None:
        refuse('The live-face check is not available on this server, so this check-in cannot be taken. Tell HR.',
               'not_live')
    if not (live >= limits['live_floor']):
        refuse(face.PHOTO_OF_A_PHOTO, 'not_live')
    if score < limits['match']:
        refuse('This selfie does not look like your registered face. Take it again facing the camera, in good light.',
               'own_face_not_matched')
    return score


ENTRY = 'Field Attendance Entry'
HAND_PHOTO_TITLES = {'by_hand': 'A hand-marked photo does not look like the worker’s registered face',
                     'picked': 'A picked-name photo does not look like the worker’s registered face'}


def check_hand_photo(entry):
    """Background job, queued when an entry is recorded by hand or by a picked name
    (P155): its photo is compared with the worker's registered face on the server. Below the match line (or with no
    clear face) the entry is marked `hand_photo_mismatch` and the site's project managers are told, with no face data;
    without the face engine (or the photo) it is recorded as "Not checked", never failing the mark. The photo's face
    numbers are kept (encrypted) on the hand mark's attempt row, for a re-registration it may open."""
    from erpnext_drive_integrations.custom_hr import face_attempts
    row = frappe.db.get_value(ENTRY, entry, ['employee', 'site', 'photo', 'face_chosen_by', 'attendance_key'],
                              as_dict=True)
    if not row or not row.photo:
        return None
    result, probe = 'Not checked', None
    try:
        model = load(config())
        names = frappe.get_all('File', filters={'file_url': row.photo, 'attached_to_doctype': ENTRY,
                                                'attached_to_name': entry}, pluck='name', limit=1)
        if names:
            found = own_face_score(model, frappe.get_doc('File', names[0]).get_content(), row.employee)
            if found:
                score, _, probe = found
                result = 'Matches' if score >= rules()['match'] else 'Does not match'
    except EngineMissing:
        pass
    except ValueError:  # no single clear face: the photo does not show the worker's face
        result = 'No clear face'
    except Exception:
        frappe.log_error(title='Hand-mark photo check failed')
    mismatch = result in ('Does not match', 'No clear face')
    frappe.db.set_value(ENTRY, entry, {'hand_photo_check': result, 'hand_photo_mismatch': 1 if mismatch else 0},
                        update_modified=False)
    if probe is not None and row.attendance_key:
        face_attempts.keep_probe(f'{row.attendance_key}:hand', probe)
    if mismatch:
        tell(site_approvers(row.site), HAND_PHOTO_TITLES.get(row.face_chosen_by, HAND_PHOTO_TITLES['by_hand']), ENTRY,
             entry)
    return result


def clear_count(employee, at=None):
    """A recognised and recorded capture: the worker's failed attempts before it no longer count (P135)."""
    from erpnext_drive_integrations.custom_hr import face_attempts
    face_attempts.clear(employee, at)


def pick_check(site, user, employee, result, limits, attempt_id=None):
    """The SOP's table for a name the supervisor picked online (P135), counted like the phone's offline picks."""
    from erpnext_drive_integrations.custom_hr import face_attempts, face_sync
    other = result['decision'] == 'match' and result['employee'] not in (None, employee)
    outcome = face_offline.pick_outcome(result.get('picked_score'), limits, other)
    accepted, to_pm, hr, failed = face_offline.pick_effect(outcome)
    now = now_datetime()
    face_attempts.record(employee, face_offline.PICK, now, failed, 'Online', user, site=site,
                         attempt_id=attempt_id and f'{attempt_id}:pick', probe=result.get('probe'), outcome=outcome,
                         score=result.get('picked_score'))
    if failed:
        face_attempts.record(employee, face_offline.FAILED_CHECK, now, True, 'Online', user, site=site,
                             attempt_id=attempt_id and f'{attempt_id}:check', outcome=outcome,
                             score=result.get('picked_score'))
    standing_now = face_attempts.standing(employee, limits)
    face_attempts.note_pick_block(employee, standing_now)
    face_sync.after_pick(user, site, employee, standing_now, hr)
    if hr:  # possibly a wrong face or a ghost worker: HR looks into it (the SOP's table)
        tell(hr_managers(), 'A face check needs HR: another worker was recognised', 'Employee', employee, skip=user)
    return {'employee': employee, 'outcome': outcome, 'accepted': accepted, 'to_project_manager': to_pm,
            'hr_told': hr, 'score': result.get('picked_score'), 'standing': standing_now}


def session_check(user, site, employee, ids, mark_at, limits, hand_key=None):
    """A mark by hand or by a picked name (P155): the IDs of its capture session's
    failed face checks (`session_attempts`) must name at least `failed_checks_mark_by_hand` checks recorded once each,
    by this person at this site, of no worker yet or of this worker, unused by another mark, within
    `attempt_window_minutes` before the mark (face_offline.session_counted). Returns the IDs that count; refuses with
    `mark_by_hand_not_open` otherwise (the answer carries `session_failed_checks` and `failed_checks_needed`)."""
    from erpnext_drive_integrations.custom_hr import face_attempts
    wanted = checked(face_offline.session_ids, ids)
    counted = face_offline.session_counted(face_attempts.session_rows(wanted), user, site, employee, mark_at,
                                           limits['attempt_window_minutes'], hand_key,
                                           face_attempts.last_recognition(employee, user, site, mark_at))
    needed = limits['failed_checks_mark_by_hand']
    if not face_offline.session_open(counted, needed):
        response = getattr(frappe.local, 'response', None)
        if isinstance(response, dict):
            response.update(session_failed_checks=len(counted), failed_checks_needed=needed)
        refuse(f'Marking by hand or by picking a name opens only after {needed} failed face checks in a row of this '
               f'capture ({len(counted)} so far). Try the face check again.', 'mark_by_hand_not_open')
    return counted


def server_match(site, user, attempt_id, employee, score=None):
    """One online face check the server matched to a worker the caller records,
    (P155): kept by its `attempt_id` (once), so a `save_capture` with `chosen_by: matched` is backed by the server's own
    recognition (face_offline.match_confirmed), never the app's word."""
    from erpnext_drive_integrations.custom_hr import face_attempts
    return face_attempts.record(employee, face_offline.MATCH, now_datetime(), False, 'Online', user, site=site,
                                attempt_id=attempt_id, outcome='match', score=score)


def session_failed_check(site, user, attempt_id, probe=None, outcome=None, score=None):
    """One online face check that recognised nobody the caller records, (P155):
    a failed face check of the capture session, by its `attempt_id` (once), naming no worker until a mark by hand or
    by a picked name uses it. Its face numbers are kept (encrypted) for a re-registration it may lead to. P354: with
    why it failed (`failed_reason`) and the engine's best score before the team filter, kept on the server only."""
    from erpnext_drive_integrations.custom_hr import face_attempts
    return face_attempts.record(None, face_offline.FAILED_CHECK, now_datetime(), False, 'Online', user, site=site,
                                attempt_id=attempt_id, probe=probe, outcome=outcome, score=score)


OTHER_TEAM = 'This face looks like a worker you do not record; send it as a team capture and the approvers decide.'
FAILED_REASONS = {face.PHOTO_OF_A_PHOTO: 'photo_of_photo', face.NOT_SURE_LIVE: 'not_live', OTHER_TEAM: 'other_team'}


def failed_reason(result):
    """P354: why a check recognised nobody, from the engine's own note constants, else its decision (none/uncertain)."""
    return FAILED_REASONS.get(result.get('note'), result['decision'])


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


def identify(site, photo, shift=None, live_step=None, employee=None, attempt_id=None, points=None,
             session_attempts=None):
    """Recognise one photograph among the project's deployed workers (P95). With `employee` (P135), the supervisor
    picked that worker after the face was not recognised: the photo is also checked against them by the SOP's table
    (`pick` in the answer), the pick and any failure are counted, and `standing` tells the failed attempts and when
    the next one counts. A recognition of a worker clears their count.

    The team-marking rules of P155 apply at every site (owner, 1 December 2026: team attendance is by
    face at every site, no per-site or server-wide switch): a check that does not recognise anyone the caller records, sent with an
    `attempt_id`, is one failed face check of the capture session (no worker yet); a pick is part of the hand-marking
    allowance and needs `session_attempts`, the IDs of its session's failed checks (session_check)."""
    user = require_user()
    require_face_taker(site, user)
    live_step_passed(site, live_step)
    model, limits = engine(), rules()
    picked = None
    if employee:
        from erpnext_drive_integrations.custom_hr import face_attempts
        if not (is_hr(user) and hr_may_capture()) and employee not in recordable(site, user, [employee], shift):
            refuse('You cannot record this worker here.', 'not_your_worker', frappe.PermissionError)
        everything = all_rules()
        before = face_attempts.standing(employee, everything)
        # P155 (owner, 1 December 2026): picking a name is part of the hand-marking allowance wherever face attendance
        # is on: its capture session's failed face checks must reach the setting.
        session_check(user, site, employee, session_attempts, now_datetime(), everything)
        if before['pick_blocked']:
            frappe.local.response['standing'] = before
            refuse('Picking this worker is blocked until their face is registered again. Mark them by hand with '
                   'a photo; the project manager decides.', 'pick_blocked')
    from erpnext_drive_integrations.custom_hr.service import decode_photo
    try:
        jpeg = decode_photo(photo)
        extra = {'picked_employee': employee} if employee else {'keep_probe': True} if attempt_id else {}
        if points not in (None, ''):  # the phone's alignment points (P135); the server decides whether to use them
            extra['points'] = points_for(photo, jpeg, points)
        result = checked(recognise, site, jpeg, model, limits, **extra)
    except ValueError:
        refuse(NO_CLEAR_FACE, 'no_clear_face')
    except (frappe.ValidationError, frappe.PermissionError):
        raise
    except Exception:  # the engine itself failed (a model file, OpenCV): a clear answer, not a server error
        # defer_insert: the row is written after the request, which the throw below rolls back.
        frappe.log_error(title='Face identification failed', defer_insert=True)
        refuse('The face engine could not read this photograph. Try again; if it repeats, tell HR.', 'engine_failed')
    if employee:
        picked = pick_check(site, user, employee, result, everything, attempt_id)
    # P354 (owner, #468): a failed check's row keeps the engine's best score before the team filter (no worker named),
    # so a near miss with another team's worker is not lost. Server only: it never enters the answer.
    raw_best = result['candidates'][0][1] if result['candidates'] else None
    # A recognition here records nothing, so it clears no failed attempts (review of #218): only a recorded match
    # does (a synced capture, or a face capture the server matched and recorded).
    if not (is_hr(user) and hr_may_capture()):
        # The search covers the project, but nobody learns about workers they do not record.
        mine = recordable(site, user, [e for e, _ in result['candidates']], shift)
        if result['employee'] and result['employee'] not in mine:
            # A clear match with another team's worker: offer nobody, or the caller might pick their own look-alike.
            result.update(decision='uncertain', employee=None, note=OTHER_TEAM, candidates=[])
        result['candidates'] = [(e, s) for e, s in result['candidates'] if e in mine]
        if not result['candidates'] and result['decision'] == 'uncertain' and 'note' not in result:
            result['decision'] = 'none'
    if not employee and attempt_id:
        # P354: the score is the candidate's own entry, the number the app is shown; kept on the server only.
        if result['decision'] == 'match':
            server_match(site, user, attempt_id, result['employee'], dict(result['candidates']).get(result['employee']))
        else:
            session_failed_check(site, user, attempt_id, result.get('probe'), failed_reason(result), raw_best)
    if not trial_site():
        result.pop('live', None)  # a score to aim at would help someone tune a photo of a screen
    names = dict(frappe.get_all('Employee', filters={'name': ['in', [e for e, _ in result['candidates']] or ['']]},
                                fields=['name', 'employee_name'], as_list=True))
    answer = {'decision': result['decision'], 'employee': result['employee'],
              'candidates': [{'employee': e, 'employee_name': names.get(e, e), 'score': s} for e, s in result['candidates']],
              'deployed': result['deployed'], 'not_enrolled': result['not_enrolled'],
              'needs_re_enrolment': result['needs_re_enrolment']}
    for key in ('live', 'note', 'crowd', 'alignment'):
        if key in result:
            answer[key] = result[key]
    if picked:
        answer['pick'] = picked
        answer['standing'] = picked.pop('standing')
    return answer


def sites_for_faces():
    """The sites this person may use for face enrolment or attendance by face: HR and the admin
    see every enabled site (they may enrol anyone); everyone else their own sites."""
    user = require_user()
    from erpnext_drive_integrations.custom_hr import teams
    names = sorted(set(site_ids(user)) | set(teams.hr_sites(user)))  # P159: the HR Head every site, an HR Exec theirs
    rows = frappe.get_all('Field Site', filters={'name': ['in', names or ['']]}, fields=['name', 'site_name', 'project'],
                          order_by='site_name asc')
    return {'sites': rows, 'test_crowd': face_crowd.CREDIT if face_crowd.enabled(config()) else None,
            'hr_may_capture': hr_may_capture(), 'match': rules()['match']}


def people(site):
    """The workers deployed on this site's project and where each one's face stands: enrolled, to enrol again (the
    face model changed) or not enrolled; `may_enrol` says whether this person may register them. A project manager
    sees their site's workers (reading) and may register none."""
    user = require_user()
    from erpnext_drive_integrations.custom_hr import teams
    # The admin and the HR Head see the whole project; so does its HR Exec (P159), who registers its faces.
    manager = is_manager(user) or is_hr_head(user) or teams.is_hr_exec(site, user)
    if not (manager or site_access(site, None, user) or supervised_users(site, user)):
        refuse('You do not have access to this site.', 'not_allowed', frappe.PermissionError)
    employees = roster_for(site)
    # P285: the registrars (the admin, the HR Head, the project's HR Exec) also see the project's staff members, never
    # themselves; a staff member who is also a deployed worker is listed once, as a worker.
    staff = [e for e in staff_of(site) if e not in set(employees)] if manager else []
    if not employees and not staff:
        return {'workers': []}
    model_id = str(engine().model_id)
    everyone = employees + staff
    enrolments = frappe.get_all(ENROLMENT, filters={'employee': ['in', everyone]},
                                fields=['employee', 'model_id', 'angle_count', 'awaiting_confirmation',
                                        'face_replaced_at'])
    replaced = {row.employee: row.face_replaced_at for row in enrolments if row.get('face_replaced_at')}
    state = {row.employee: ('enrolled' if row.model_id == model_id and row.angle_count != 0 else
                            'awaiting confirmation' if row.awaiting_confirmation else 'enrol again') for row in enrolments}
    waiting = {row.employee for row in enrolments if row.awaiting_confirmation}
    assignments = {row.employee: row for row in frappe.get_all(
        'Field Worker Assignment', filters={'employee': ['in', employees]}, fields=['employee', 'site', 'supervisor'])}
    workers = []
    staff_set = set(staff)
    for row in frappe.get_all('Employee', filters={'name': ['in', everyone]},
                              fields=['name', 'employee_name', 'designation', 'user_id'], order_by='employee_name asc'):
        if row.name in staff_set:
            person = getattr(row, 'user_id', None)
            if person == user:
                continue  # nobody sees their own face in the list (R7); nobody registers it
            here = worker_site(row.name)
            workers.append(staff_entry(row, here, state, waiting, replaced, may_register_person(user, person, here)))
            continue
        where = assignments.get(row.name)
        allowed = manager or bool(where and may_enrol(user, where.site, where.supervisor))
        if not allowed:
            continue  # only HR and the manager see the whole project; others see whom they may enrol
        face_now = state.get(row.name, 'not enrolled')
        workers.append({'employee': row.name, 'employee_name': row.employee_name, 'designation': row.designation,
                        'site': where.site if where else None, 'face': face_now,
                        # The phone's three states (P135): registered, waiting (for the confirmation), none.
                        'face_state': face_offline.face_state(face_now, row.name in waiting),
                        'awaiting_confirmation': row.name in waiting,
                        # P159 (the developer's 5.4): a face replaced by a confirmed re-registration, with when.
                        'face_event': 'replaced' if row.name in replaced else None,
                        'face_event_at': str(replaced[row.name]) if row.name in replaced else None,
                        'may_enrol': bool(where and may_register(user, where.site, where.supervisor))})
    return {'workers': workers, 'removed': removed_faces(site, user, manager)}


def staff_entry(row, site, state, waiting, replaced, may_register_them):
    """A staff member in the people list (P285): the same fields as a worker, with `staff` true."""
    face_now = state.get(row.name, 'not enrolled')
    return {'employee': row.name, 'employee_name': row.employee_name, 'designation': row.designation, 'site': site,
            'face': face_now, 'face_state': face_offline.face_state(face_now, row.name in waiting),
            'awaiting_confirmation': row.name in waiting,
            'face_event': 'replaced' if row.name in replaced else None,
            'face_event_at': str(replaced[row.name]) if row.name in replaced else None,
            'may_enrol': bool(may_register_them), 'staff': True}


REMOVED_SHOWN_DAYS = 30  # how long a removed face stays in the people list, for the supervisor to learn of it


def removed_faces(site, user, manager):
    """The workers of this site's project whose face was removed (they left: P159, removal happens only then) in the
    last days, with when, for the people who see them: `face_event` `removed`, code `employment_ended`."""
    from datetime import timedelta
    assigned = {row.employee: row for row in frappe.get_all(
        'Field Worker Assignment', filters={'site': ['in', project_sites(site)]}, fields=['employee', 'site', 'supervisor'])}
    if not assigned:
        return []
    since = now_datetime() - timedelta(days=REMOVED_SHOWN_DAYS)
    removed = {}
    for row in frappe.get_all(CHANGE, filters={'employee': ['in', sorted(assigned)], 'action': 'Removed',
                                               'changed_at': ['>=', since]}, fields=['employee', 'changed_at'],
                              order_by='changed_at asc', limit=1000):
        removed[row.employee] = row.changed_at
    if not removed:
        return []
    out = []
    for row in frappe.get_all('Employee', filters={'name': ['in', sorted(removed)], 'status': ['!=', 'Active']},
                              fields=['name', 'employee_name'], order_by='employee_name asc'):
        where = assigned.get(row.name)
        if not where or row.name not in removed:
            continue
        if manager or may_enrol(user, where.site, where.supervisor):
            out.append({'employee': row.name, 'employee_name': row.employee_name, 'site': where.site,
                        'face_state': 'none', 'face_event': 'removed', 'code': 'employment_ended',
                        'face_event_at': str(removed[row.name])})
    return out


def withdraw(employee, reason, remarks=None):
    """Nobody removes a face by hand (owner, 1 December 2026: "there's no removing a face. It happens only upon
    resignation or termination"; P159): always refused with `no_manual_removal`. The face is removed by itself when
    the employee's status becomes Left (`on_employee_update`); a wrong face is put right by re-registration. The
    rest of this function is kept for the record of how it worked and is never reached."""
    require_user()
    refuse('A face is never removed by hand. It is removed by itself when the employee leaves (status Left); a wrong '
           'face is put right by registering the worker again.', 'no_manual_removal', frappe.PermissionError)
    user = frappe.session.user
    if not may_remove(user):
        refuse('Only HR or the admin can remove a face. Tell HR.', 'not_allowed', frappe.PermissionError)
    code = checked(face_offline.deletion_reason, reason)
    worker = frappe.db.get_value('Employee', employee, ['status', 'relieving_date'], as_dict=True) or frappe._dict()
    from frappe.utils import getdate
    checked(face_offline.deletion_allowed, code, may_remove(user), worker.status,
            getdate(worker.relieving_date) if worker.relieving_date else None, getdate())
    remarks = str(remarks or '').strip()[:300]
    blocked = block_face(employee, user, remarks) if code == 'wrong_face' else False
    removed = delete_templates(employee)
    label = face_offline.DELETION_REASONS[code]
    end_consent(employee, 'Ended', f'{label}: {remarks}' if remarks else label, code, user)
    for name in frappe.get_all(REREGISTRATION, filters={'employee': employee, 'state': ['in', ['Open', 'Registered']]},
                               pluck='name'):
        frappe.db.set_value(REREGISTRATION, name, {'state': 'Closed', 'decided_by': user, 'decided_at': now_datetime(),
                                                   'decision_remarks': f'Face deleted: {label}'})
    tell(hr_managers() + site_approvers(worker_site(employee)), f'A worker’s face was deleted: {label}', 'Employee',
         employee, skip=user)
    return {'employee': employee, 'templates_deleted': removed, 'reason': code, 'face_blocked': blocked}


def on_employee_update(doc, method=None):
    """The only removal of a face (owner, 1 December 2026; P159): when the employee's status becomes Left
    (resignation or termination). Inactive or Suspended keep the face. Logged: a Field Face Change (Removed) and the
    consent ended with the code `employment_ended`; the phones delete it at their next face download."""
    if doc.status == 'Left' and frappe.db.exists(ENROLMENT, doc.name):
        delete_templates(doc.name)
        end_consent(doc.name, 'Ended', 'Employment ended (employee status Left)', 'employment_ended')


def on_employee_trash(doc, method=None):
    # Review of P159 (L9): deleting the record is no way around "a face goes only when the employee leaves".
    if doc.get('status') != 'Left' and frappe.db.exists(ENROLMENT, doc.name):
        refuse('This employee has a registered face. Set the status to Left before deleting the record.',
               'not_allowed', frappe.PermissionError)
    delete_templates(doc.name)
    end_consent(doc.name, 'Ended', 'Employment ended (employee record deleted)', 'employment_ended')
