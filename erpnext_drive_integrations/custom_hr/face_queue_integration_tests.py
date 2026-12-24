"""Rollback-only live checks of the face capture queue (P95) against the installed Frappe/HRMS version.

Run on a test site only: `bench --site <site> execute erpnext_drive_integrations.custom_hr.face_queue_integration_tests.run`.
Creates synthetic users and employees, uses a blank synthetic image and a stand-in face engine (no real face, no
real attendance), and rolls everything back.
"""
import base64
import io
import uuid
from pathlib import Path

import frappe
from frappe.utils import add_days, now_datetime, nowdate

from erpnext_drive_integrations.custom_hr import app_settings, face_queue, face_service, service, teams

ENGINE = 'erpnext_drive_integrations.custom_hr.face_queue_integration_tests.StandInEngine'


class StandInEngine:
    """Every photograph gives the same numbers: enough to drive the queue's paths without a face model."""
    model_id = 'stand-in-1'

    def embed(self, jpeg_bytes):
        if not frappe.flags.get('face_queue_integration_test'):  # never usable as a real engine
            raise ValueError('the stand-in engine works only inside its own test run')
        return [1.0, 0.0, 0.0, 0.0]


def run():
    app_settings.require_test_tier()
    original, previous = frappe.session.user, frappe.conf.get('custom_hr_face')
    token = 'fq' + uuid.uuid4().hex[:10]
    checks, test_users, files = [], [], []

    def check(label, condition):
        assert condition, label
        checks.append(label)

    def denied(label, fn):
        try:
            fn()
        except (frappe.ValidationError, frappe.PermissionError, frappe.AuthenticationError):
            checks.append(label)
            return
        raise AssertionError(label + ' was not rejected')

    def user(label, roles):
        name = f'{token}-{label}@example.net'  # P220: Frappe refuses `.invalid` outside tests
        doc = frappe.get_doc(dict(doctype='User', email=name, first_name='FACE QUEUE ' + label, enabled=1,
                                  user_type='System User', send_welcome_email=0, roles=[{'role': r} for r in roles]))
        doc.flags.no_welcome_mail = True
        doc.insert(ignore_permissions=True)
        test_users.append(name)
        return name

    frappe.set_user('Administrator')
    frappe.flags.face_queue_integration_test = True
    try:
        company = frappe.get_all('Company', pluck='name', limit=1)[0]
        gender = frappe.get_all('Gender', pluck='name', limit=1)[0]
        # P220 follow-up: P159's team rule refuses a worker without a department (no_department); the supervisors and
        # engineers mark for this one.
        department = frappe.get_doc(dict(doctype='Department', department_name='FACE QUEUE ' + token,
                                         company=company)).insert(ignore_permissions=True).name
        a = user('a', ['Field Supervisor', 'Field Attendance Approver'])
        b = user('b', ['Field Supervisor'])
        boss = user('boss', ['Field Attendance Approver'])
        c = user('c', ['Field Supervisor'])
        eng = user('eng', ['Field Attendance Verifier'])
        other_eng = user('other-eng', ['Field Attendance Verifier'])
        day = frappe.get_doc(dict(doctype='Shift Type', name=token + ' Day', start_time='08:00:00', end_time='20:00:00',
                                  enable_auto_attendance=0)).insert(ignore_permissions=True)
        night = frappe.get_doc(dict(doctype='Shift Type', name=token + ' Night', start_time='20:00:00',
                                    end_time='08:00:00', enable_auto_attendance=0)).insert(ignore_permissions=True)
        project = frappe.get_doc(dict(doctype='Project', project_name=token, company=company, status='Open')).insert(
            ignore_permissions=True)
        site = frappe.get_doc(dict(
            doctype='Field Site', site_name=token, company=company, project=project.name, day_shift=day.name,
            night_shift=night.name, enabled=1, maximum_accuracy_m=200,
            members=[{'user': u, 'team_role': r, 'enabled': 1,
                      'department': department if r in ('Supervisor', 'Verifier') else None} for u, r in
                     [(a, 'Supervisor'), (b, 'Supervisor'), (boss, 'Approver'), (c, 'Supervisor'),
                      (eng, 'Verifier'), (other_eng, 'Verifier')]])).insert(
            ignore_permissions=True)

        def worker(label, supervisor, machine=0):
            # A new worker's team waits as a team request (a later rule); here it is approved at once.
            employee = new_worker(label, supervisor, machine)
            waiting = teams.pending_for(employee.name)
            if waiting:
                teams.apply(frappe.get_doc(teams.REQUEST, waiting.name), 'Administrator')
            return employee

        def new_worker(label, supervisor, machine=0):
            return frappe.get_doc(dict(
                doctype='Employee', first_name='FACE QUEUE ' + label, gender=gender, department=department,
                date_of_birth='1990-01-01',
                date_of_joining=add_days(nowdate(), -10), company=company, status='Active',
                custom_field_attendance_required=1, custom_field_initial_site=site.name,
                custom_field_initial_supervisor=supervisor, custom_field_machine_required=machine)).insert(
                ignore_permissions=True)

        plain, second, operator, of_a = worker('plain', b), worker('second', b), worker('operator', b, 1), worker('of-a', a)
        from PIL import Image
        buffer = io.BytesIO()
        Image.new('RGB', (160, 160), (230, 235, 230)).save(buffer, 'JPEG')
        photo = 'data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode()

        def payload():
            return dict(site=site.name, shift=day.name, capture_id=uuid.uuid4().hex, photo=photo, latitude=17,
                        longitude=78, accuracy_m=10, gps_captured_at=str(now_datetime()))

        def item(name):
            return frappe.get_doc('Field Face Capture', name)

        def confirmed(employee):
            # A first registration waits for the project manager of the worker's site (owner, 1 December 2026), who
            # confirms it; until then nothing of it is matched.
            frappe.set_user(boss)
            face_service.confirm_registration(employee, 'Confirm', 'Synthetic check')
            frappe.set_user('Administrator')

        # 0. No face switch (owner, 1 December 2026, after the legal opinion): face attendance is always on, and the
        #    site config's `enabled` is not read. Removing a face of a worker who has none: nothing to delete.
        check('there is no face switch', not hasattr(face_service, 'enabled') and not hasattr(face_service, 'require_enabled'))
        # A face is never removed by hand any more (it goes by itself when the employee leaves).
        denied('removing a face by hand is refused', lambda: face_service.withdraw(plain.name, 'wrong_face'))

        # 1. Face recognition off (no engine): the capture waits for the project manager.
        frappe.conf['custom_hr_face'] = {}
        frappe.set_user(b)
        first = payload()
        queued = face_queue.add(first)
        doc = item(queued['name'])
        files.append(doc.photo)
        check('without a face engine the capture waits for review', doc.state == 'Needs review' and 'No face engine' in doc.note)
        stored = face_queue.photo_path(doc.photo)
        check('the queued photograph is kept outside Frappe\'s files (B2)', bool(stored)
              and Path(stored).parent == Path(frappe.get_site_path('private', 'face-queue'))
              and Path(stored).stat().st_mode & 0o777 == 0o600
              and not frappe.db.exists('File', {'attached_to_doctype': 'Field Face Capture', 'attached_to_name': doc.name})
              and not frappe.db.exists('Comment', {'reference_doctype': 'Field Face Capture', 'reference_name': doc.name,
                                                   'comment_type': 'Attachment'}))
        check('a retried upload returns the same capture', face_queue.add(first)['name'] == doc.name)
        check('the supervisor sees their own capture', doc.name in [r.name for r in face_queue.mine(site.name)])
        denied('a supervisor cannot read the review queue', lambda: face_queue.pending(site.name))
        denied('a supervisor cannot decide a capture', lambda: face_queue.resolve(doc.name, plain.name))
        frappe.set_user(a)
        denied('another user cannot reuse a capture identifier', lambda: face_queue.add(first))
        frappe.set_user(boss)
        check('the project manager sees it', doc.name in [r.name for r in face_queue.pending(site.name)])
        # Owner, 1 December 2026: the project manager approves only the server's suggestion, or rejects.
        check('without a suggestion the list says so', not next(r for r in face_queue.pending(site.name)
                                                                 if r.name == doc.name).can_approve)
        denied('no suggestion: nobody is chosen by name', lambda: face_queue.resolve(doc.name, plain.name))
        check('the refused choice left the capture waiting', item(doc.name).state == 'Needs review')
        out = face_queue.reject(doc.name, 'No worker suggested')
        check('the rejection opens an attendance exception naming the capture', out['exception'] and
              frappe.db.get_value('Field Attendance Exception', out['exception'], ['face_capture', 'kind', 'rejected_by'])
              == (doc.name, 'Rejection', boss))
        check('the supervisor is told to mark the worker again', frappe.db.exists(
            'Notification Log', {'for_user': b, 'document_name': doc.name,
                                 'subject': 'A face capture was rejected: mark the worker again'}))
        denied('a decided capture cannot be decided again', lambda: face_queue.reject(doc.name, 'again'))

        # 2. A rejection needs a reason.
        frappe.set_user(a)
        own = item(face_queue.add(payload())['name'])
        files.append(own.photo)
        frappe.set_user(boss)
        denied('a rejection needs a reason', lambda: face_queue.reject(own.name, ' '))
        rejected = face_queue.reject(own.name, 'Photograph of a photograph')
        check('rejected with the reason, photograph kept for now', rejected['state'] == 'Rejected' and item(own.name).photo)
        check('the supervisor is told', frappe.db.exists('Notification Log', {'for_user': a, 'document_name': own.name}))

        # 3. Face recognition on (stand-in engine): a recognised worker is recorded at once.
        frappe.conf['custom_hr_face'] = {'engine': ENGINE}
        frappe.set_user('Administrator')
        consent = {'accepted': True, 'agreement_version': '2026-12-5', 'language': 'English', 'identity_checked': True}
        face_service.enrol(second.name, [photo, photo, photo], consent)
        confirmed(second.name)
        frappe.set_user(b)
        matched = face_queue.add(payload())
        doc = item(matched['name'])
        check('a recognised worker is recorded and submitted without a person',
              doc.state == 'Matched' and doc.employee == second.name and not doc.photo
              and frappe.db.get_value('Field Attendance Entry', doc.entry, 'state') == 'Submitted')
        files.append(frappe.db.get_value('Field Attendance Entry', doc.entry, 'photo'))

        # 4. Recognised, but a rule needs a person (machine allocation): it waits, and the project manager completes it.
        frappe.set_user('Administrator')
        # "Employment ended" needs an ended employment: a relieving date that has come (rolled back at the end).
        # Not "Wrong face found", which would block the stand-in engine's one face under every name.
        # The stand-in engine gives one face to everyone: the matched worker's face goes as at leaving (a face is
        # never removed by hand any more; `on_employee_update` calls the same deletion).
        face_service.delete_templates(second.name)
        face_service.enrol(operator.name, [photo, photo, photo], consent)
        confirmed(operator.name)
        frappe.set_user(b)
        waiting = item(face_queue.add(payload())['name'])
        files.append(waiting.photo)
        check('a recognised operator without a machine allocation waits for review',
              waiting.state == 'Needs review' and waiting.decision == 'match' and 'not recorded' in waiting.note
              and not waiting.entry)
        frappe.set_user(boss)
        denied('another worker than the suggested one is refused',
               lambda: face_queue.resolve(waiting.name, plain.name, work_mode='Standby'))
        # MDD-3b: from the app, with the admin setting off, the approval is refused and nothing kept. The setting is
        # held at "no" for this check whatever the test site holds, so the check always runs (never skipped). The
        # verify rule (key phone, check-in) is left out here: it has its own live checks.
        from erpnext_drive_integrations.custom_hr import presence
        kept = presence.guard, presence.applies, presence.request_device, presence.setting
        presence.guard, presence.applies, presence.request_device = (lambda action: None), (lambda: True), (lambda: 'phone')
        presence.setting = lambda key: 'no' if key == 'face_approve_on_phone' else kept[3](key)
        try:
            frappe.local.response.pop('code', None)
            denied('an approval from the app is refused while the setting is off',
                   lambda: face_queue.resolve(waiting.name, operator.name, work_mode='Standby'))
            check('the refusal says approve_off and the capture still waits',
                  frappe.local.response.get('code') == 'approve_off' and item(waiting.name).state == 'Needs review')
        finally:
            presence.guard, presence.applies, presence.request_device, presence.setting = kept
        completed = face_queue.resolve(waiting.name, operator.name, work_mode='Standby')
        check('the project manager completes it with the allocation', completed['state'] == 'Resolved'
              and frappe.db.get_value('Field Attendance Entry', completed['entry'], 'work_mode') == 'Standby')
        files.append(frappe.db.get_value('Field Attendance Entry', completed['entry'], 'photo'))

        # 5. Rejected captures lose their photograph after the retention period.
        frappe.db.set_value('Field Face Capture', own.name, 'resolved_at', add_days(now_datetime(), -face_queue.RETENTION_DAYS - 1))
        face_queue.purge_rejected()
        check('an old rejected capture keeps its record and loses its photograph',
              not item(own.name).photo and item(own.name).remarks == 'Photograph of a photograph')

        # 6. Who may enrol a face (owner, 27 November 2026; the MD and the owner, 1 December 2026): HR, the manager, and
        #    the worker's own supervisor or the engineer assigned to that supervisor; not the project manager. Who
        #    removes one (owner, 1 December 2026): HR and the admin only.
        frappe.set_user('Administrator')
        frappe.db.set_value('Field Site Member', {'parent': site.name, 'user': b, 'team_role': 'Supervisor'},
                            'verifier', eng)
        three = [photo, photo, photo]
        # One person, one employee (owner and MD, 29 November 2026): the stand-in engine gives every photograph the
        # same numbers, so while the operator is enrolled, the same "face" cannot be enrolled as another worker.
        denied('a face already enrolled as another employee is refused',
               lambda: face_service.enrol(plain.name, three, consent))
        face_service.delete_templates(operator.name)
        frappe.set_user(c)
        denied("another team's supervisor cannot enrol a worker", lambda: face_service.enrol(plain.name, three, consent))
        frappe.set_user(other_eng)
        denied("an engineer not assigned to the worker's supervisor cannot enrol",
               lambda: face_service.enrol(plain.name, three, consent))
        # A later rule: only the HR Exec of the worker's project, the HR Head or the admin registers a face.
        for person, who in ((b, "the worker's own supervisor"), (eng, 'the engineer assigned to that supervisor')):
            frappe.set_user(person)
            denied(f'{who} cannot register a face', lambda: face_service.enrol(plain.name, three, consent))
        frappe.set_user('Administrator')
        check('the admin registers the face', face_service.enrol(plain.name, three, consent)['angles'] >= 1)
        check('the consent names who recorded it', frappe.db.get_value(
            'Biometric Consent', {'employee': plain.name, 'status': 'Active'}, 'recorded_by') == 'Administrator')
        # Removing a face by hand: nobody, the admin included (it goes by itself when the employee leaves).
        for person, who in ((c, "another team's supervisor"), (b, "the worker's own supervisor"),
                            (eng, 'their engineer'), (boss, 'the project manager'), ('Administrator', 'the admin')):
            frappe.set_user(person)
            denied(f'{who} cannot remove the face', lambda: face_service.withdraw(plain.name, 'wrong_face'))
        print('FACE_QUEUE_INTEGRATION_PASS', len(checks), checks)
    finally:
        frappe.db.rollback()
        frappe.flags.face_queue_integration_test = False
        if previous is None:
            frappe.conf.pop('custom_hr_face', None)
        else:
            frappe.conf['custom_hr_face'] = previous
        frappe.set_user(original)
        for url in files:
            # The queue's own copies are store names (P217), removed by the rollback; the entries' are Frappe files.
            stored = face_queue.photo_path(url)
            path = Path(stored if stored else frappe.get_site_path('private', 'files', str(url or '').rsplit('/', 1)[-1])) if url else None
            if path and path.exists():
                path.unlink()
        for name in test_users:
            frappe.clear_cache(user=name)
        print('FACE_QUEUE_TEST_DATA_ROLLED_BACK')
