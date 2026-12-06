"""Sync of a field attendance phone's offline face captures, and the rules the server keeps (P135).

* **Sync** (`sync`): the phone sends its offline captures (the photo it matched on, its result: the recognised
  worker and score, or the supervisor's picked name, or a worker marked by hand; the time and the place) and the
  failed face checks it made offline. The server checks every capture again with the same model and the same photo
  preparation (face_offline.recheck): "agrees" is recorded and submitted in the supervisor's name, as a face capture
  the server matched; "disagrees", a pick the SOP sends on, a worker marked by hand and anything older than a day
  wait in the project manager's face queue (Field Face Capture, `face_queue_pending`). A capture keeps its ID, an
  offline attempt its ID, and the whole sync its request ID (request_log.once): a sync sent twice counts nothing
  twice.
* **Re-registration request** (`request_reregistration`): the worker's supervisor or engineer, with a reason, only
  when the rule of three failed attempts is met; the project manager approves the new registration
  (`face_registration_decide`); the old face stays in use until then.
* **Mark by hand**: notices, without face data.
* **P155** (owner, 1 December 2026): at every site, a capture taken
  more than `days_without_sync_stop` days after the phone's previous complete sync is refused
  (`phone_sync_too_old`), a worker without a registered face is not marked (`face_not_registered`), and a mark by
  hand or by a picked name needs its capture session's failed face checks in a row (`mark_by_hand_not_open`); each
  such mark is a `hand` row of the attempt log, and the **supervisor review** (`hand_review`,
  `supervisor_review_due`) watches their share; it replaces the older picks watch.
"""
import hashlib
import json
import re
import time

import frappe
from frappe.utils import add_days, add_to_date, get_datetime, now_datetime

from erpnext_drive_integrations.custom_hr import domain, face, face_attempts, face_crowd, face_offline, face_phone, face_queue
from erpnext_drive_integrations.custom_hr import app_settings, face_service, face_settings, handshake, request_log, service
from erpnext_drive_integrations.custom_hr.access import (project_manager_anywhere, refuse_project_manager, require_site,
                                                         require_user, site_access, supervised_users)

QUEUE = 'Field Face Capture'
CHECKING = face_queue.rules.CHECKING  # P158 6(b): the server's re-check runs in the background
DRAIN_JOB = 'erpnext_drive_integrations.custom_hr.face_sync.drain_site'
DRAIN_TIMEOUT = 300  # seconds RQ gives one drain job
DRAIN_SECONDS = 240  # a drain job takes no new capture after this, and queues the next job instead
OVERLOADED = getattr(frappe, 'QueueOverloaded', ())  # Frappe's refusal when its job queue is full
REREGISTRATION = 'Field Face Reregistration'
MAX_CAPTURES = 20
MAX_ATTEMPTS = 500
ID = re.compile(r'[A-Za-z0-9_-]{16,80}')
refuse = face_service.refuse
REASONS = {
    'server_disagrees': 'The phone and the server disagree.',
    'other_worker_recognised': 'Another registered worker was recognised, and a different name was picked.',
    'does_not_resemble': 'The photo does not resemble the picked worker.',
    'pick_blocked': 'Picking this worker is blocked until the face is registered again.',
    'marked_by_hand': 'Marked by hand on the phone.',
    'older_than_a_day': 'Taken offline more than a day ago.',
    'no_clear_face': 'No single clear face in the photograph.',
    'not_recorded': 'Recognised, but not recorded by the attendance rules.',
    'server_check_failed': 'The server could not check the photo, so the project manager decides.',
}


def sync(device_id, captures=None, attempts=None, request_id=None, complete=True):
    """`complete`: false on every batch of a sync but the last, so the server knows when everything the phone held
    before this sync has arrived (offline attempts must lie after that moment)."""
    user = require_user()
    started = now_datetime()
    phone = face_phone.contact(device_id, user, sync=True)
    # G4 (owner, 1 December 2026): a phone whose person no longer marks (removed from the site, or a project manager
    # now) still uploads the captures it took before; they go to the project manager. Nothing else of the sync runs.
    last_upload = face_phone.role_withdrawn(phone)
    if not last_upload:
        face_phone.require_allowed(phone)
    captures = captures if isinstance(captures, list) else [] if captures in (None, '') else None
    attempts = attempts if isinstance(attempts, list) else [] if attempts in (None, '') else None
    if captures is None or attempts is None or len(captures) > MAX_CAPTURES or len(attempts) > MAX_ATTEMPTS:
        refuse(f'Send at most {MAX_CAPTURES} captures and {MAX_ATTEMPTS} attempts in one sync, as lists.',
               'sync_too_large')
    complete = complete not in (False, 0, '0', 'false', 'False')
    sweep_checking(user, 20)  # P158 6(b): their own captures whose re-check was lost (the test site has no scheduler)
    return request_log.once('face_sync', request_id, lambda: _sync(phone, user, captures, attempts, started, complete,
                                                                   last_upload),
                            content=dict(device_id=device_id, captures=captures, attempts=attempts, complete=complete),
                            refresh=lambda: face_phone.fresh_state(device_id))


def _sync(phone, user, captures, attempts, started=None, complete=True, last_upload=False):
    limits = face_service.all_rules()
    touched = set()
    # Offline attempts must lie after the last complete sync (or the phone's registration): a phone cannot date
    # failures back into the past it already reported (review of #218).
    floor = phone.get('synced_up_to') or phone.get('attested_at')
    if last_upload:  # G4: the person marks nobody now, so their failed checks count for nothing
        attempt_results = [{'attempt_id': item.get('attempt_id') if isinstance(item, dict) else None,
                            'result': 'refused', 'code': 'face_part_not_granted'} for item in attempts]
    else:
        attempt_results = [_attempt(item, user, limits, touched, floor) for item in attempts]
    room = max(limits['capture_per_hour'] - frappe.db.count(QUEUE, {'captured_by': user, 'source': 'Phone sync',
                                                                    'creation': ['>', add_to_date(now_datetime(), hours=-1)]}),
               0)
    # The engine is not built here any more (P158 6(b): the re-check runs in the background), but a server without
    # one still refuses the sync as before (`engine_off`), so captures do not pile up unchecked.
    if captures:
        face_service.engine_configured()
    model = None
    capture_results = []
    for item in captures:
        if room <= 0 and not _known(item):
            capture_results.append({'capture_id': _cid(item), 'result': 'refused', 'code': 'limit_reached'})
            continue
        result = _guarded(item, user, phone, limits, model, touched, last_upload)
        room -= 1 if result.get('name') and not result.get('repeated') else 0  # only a stored capture uses the room
        capture_results.append(result)
    standing = [face_attempts.standing(e, limits) for e in sorted(touched)]
    for item in standing:
        face_attempts.note_pick_block(item['employee'], item)
    if complete and started:
        frappe.db.set_value(face_phone.PHONE, phone.name, 'synced_up_to', started, update_modified=False)
    return {'captures': capture_results, 'attempts': attempt_results, 'standing': standing,
            'version': face_phone.current_version(), **face_phone.answer_state(phone, limits)}


def _cid(item):
    value = item.get('capture_id') if isinstance(item, dict) else None
    return value if isinstance(value, str) and ID.fullmatch(value) else None


def _known(item):
    cid = _cid(item)
    return bool(cid and frappe.db.exists(QUEUE, {'capture_id': cid}))


def _guarded(item, user, phone, limits, model, touched, last_upload=False):
    """One capture; a refusal of this one capture does not undo the others (savepoint)."""
    frappe.db.savepoint('face_sync_capture')
    try:
        return _capture(item, user, phone, limits, model, touched, last_upload)
    except (frappe.ValidationError, frappe.PermissionError) as error:
        frappe.db.rollback(save_point='face_sync_capture')
        response = getattr(frappe.local, 'response', {})
        code = response.pop('code', None) or 'capture_invalid'
        frappe.clear_messages()
        return {'capture_id': _cid(item), 'result': 'refused', 'code': code, 'message': str(error)[:300]}


def own_worker(site, user, employee, shift=None):
    """The worker is one this person may record at this site, as online (face_service.recordable): their own team or
    the team they verify. Checked before anything of the worker is counted or answered (review of #218)."""
    return bool(site and employee and employee in face_service.recordable(site, user, [employee], shift))


def _attempt(item, user, limits, touched, floor=None):
    """One failed face check the phone made offline: {attempt_id, employee, device_at, clock_offset_s, site}. It counts
    towards "mark by hand" only: with no photo the server could check, it never counts towards re-registration
    (review of #218)."""
    if not isinstance(item, dict) or not isinstance(item.get('attempt_id'), str) or not ID.fullmatch(item['attempt_id']):
        return {'attempt_id': None, 'result': 'refused', 'code': 'capture_invalid'}
    attempt_id, employee = item['attempt_id'], item.get('employee')
    site = face_service.worker_site(employee) if isinstance(employee, str) else None
    if isinstance(item.get('site'), str) and item['site']:
        site = item['site']  # the site the check was made at (P155: a capture session is at one site)
    if not own_worker(site, user, employee):
        return {'attempt_id': attempt_id, 'result': 'refused', 'code': 'not_your_worker'}
    try:
        device_at = get_datetime(item.get('device_at')) if item.get('device_at') else None
        at, _, _ = face_offline.offline_time(now_datetime(), device_at, item.get('clock_offset_s', 0), device_at,
                                             limits['days_without_contact_wipe'] + 1, app_settings.location_max_age)
        face_offline.after_last_sync(at, get_datetime(floor) if floor else None)
    except (domain.RuleError, ValueError, TypeError) as error:
        return {'attempt_id': attempt_id, 'result': 'refused', 'code': getattr(error, 'code', 'capture_invalid')}
    written = face_attempts.record(employee, face_offline.FAILED_CHECK, at, False, 'Phone sync', user, site=site,
                                   attempt_id=attempt_id)
    touched.add(employee)
    if written:
        _mark_by_hand_notice(employee, site, user, limits)
    return {'attempt_id': attempt_id, 'result': 'counted' if written else 'already counted'}


def _capture(item, user, phone, limits, model, touched, last_upload=False):
    if not isinstance(item, dict):
        refuse('A capture is not valid.', 'capture_invalid')
    capture_id = _cid(item)
    if not capture_id:
        refuse('Missing capture identifier.', 'capture_invalid')
    known = frappe.db.get_value(QUEUE, {'capture_id': capture_id}, ['name', 'captured_by'], as_dict=True)
    if known:  # the same capture sent again
        if known.captured_by != user:
            refuse('This capture identifier is already used.', 'capture_invalid', frappe.PermissionError)
        return dict(_result(frappe.get_doc(QUEUE, known.name)), repeated=True)
    claim = face_service.checked(face_offline.phone_claim, item)
    if not frappe.db.exists('Employee', claim['employee']) or (
            claim['recognised'] and not frappe.db.exists('Employee', claim['recognised'])):
        refuse('The capture names an employee who does not exist.', 'capture_invalid')
    site_name = item.get('site') if isinstance(item.get('site'), str) else None
    marks_here = bool(site_name) and not last_upload and (site_access(site_name, 'Supervisor', user)
                                                          or bool(supervised_users(site_name, user)))
    if not marks_here:
        # G4 (owner, 1 December 2026): marks taken offline before the person was removed from the site (or became a
        # project manager) are accepted, not refused: they go to the project manager, with who made them.
        site = removed_from(site_name, user, phone)
        if not site:
            refuse('You cannot record attendance at this site.', 'not_allowed', frappe.PermissionError)
        if domain.flag(item.get('mock_location')):
            return made_up_location(site, claim, capture_id, user)
        return _removed_capture(item, claim, capture_id, user, phone, site, limits, model)
    site = require_site(site_name)
    if domain.flag(item.get('mock_location')):
        return made_up_location(site, claim, capture_id, user)
    if not own_worker(site.name, user, claim['employee'], item.get('shift')):
        # Nothing of another team's worker is counted or answered (review of #218).
        refuse('You cannot record this worker here.', 'not_your_worker', frappe.PermissionError)
    passed = face_service.live_step_passed(site.name, item.get('live_step'))
    photo = service.decode_photo(item.get('photo'))
    points = face_service.points_for(item.get('photo'), photo, item.get('points'))
    lat, lon, accuracy = service.fail_rule(
        domain.validate_location, item.get('latitude'), item.get('longitude'), item.get('accuracy_m'),
        site.latitude, site.longitude, float(site.radius_m or 0), float(site.maximum_accuracy_m or 200))
    offline = bool(item.get('offline', True))
    now = now_datetime()
    device_at = moment_of(item.get('device_captured_at')) if offline else None
    if offline:
        captured_at, gps_time, old = face_service.checked(
            face_offline.offline_time, now, device_at, item.get('clock_offset_s', 0),
            moment_of(item.get('gps_captured_at')), limits['days_without_sync_stop'] + 1, app_settings.location_max_age)
    else:
        captured_at, gps_time = service.moment(item, with_gps=True)
        old = False
    details = service.shift_details(site, item.get('shift'), captured_at)
    # P155 (owner, 1 December 2026): a phone that had not synced for the setting's days marks nobody, a worker without
    # a registered face is not marked, and a mark by hand or by a picked name is the small allowance that its capture
    # session's failed face checks in a row open. At every site (owner, 1 December 2026: no per-site or server-wide
    # switch).
    hand_key = f'{service.key(claim["employee"], details["attendance_date"], details["name"])}:hand'
    allowance, session = _face_rules(claim, phone, captured_at, offline, limits, hand_key, user, site.name,
                                     item.get('session_attempts'))
    doc = frappe.get_doc(dict(doctype=QUEUE, state=CHECKING, source='Phone sync', face_phone=phone.name,
                              site=site.name, shift=details['name'], attendance_date=details['attendance_date'],
                              captured_by=user, captured_at=captured_at, capture_id=capture_id, latitude=lat,
                              longitude=lon, accuracy_m=accuracy, gps_captured_at=gps_time, live_step_passed=passed,
                              captured_offline=1 if offline else 0,
                              device_captured_at=device_at,
                              clock_offset_s=int(item.get('clock_offset_s') or 0) if offline else 0,
                              claimed_employee=claim['employee'], phone_how=claim['how'], next_check_at=now,
                              phone_score=claim['picked_score'] if claim['how'] == 'picked' else claim['score']))
    face_queue._save(doc)
    face_queue.keep_photo(doc, photo)

    # P158 6(b): the server's re-check of the photo runs in the background (`drain_site`, `check_capture`), so the
    # sync answers at once. What the re-check needs is kept on the capture until it has decided (the phone's claim,
    # its points, whether it is older than a day, the rules in force); the capture is `Checking` meanwhile and nobody
    # may decide it.
    if session:
        face_attempts.use_session(session, claim['employee'], hand_key)
    # The hand mark is counted now, as before, so its allowance cannot be used twice; the re-check adds the server's
    # face numbers and score to its row.
    hand_new = bool(allowance) and face_attempts.record(
        claim['employee'], face_offline.HAND, captured_at, False, 'Phone sync', user, site=site.name,
        attempt_id=hand_key, capture=doc.name, outcome=CHOSEN[claim['how']])
    touched.add(claim['employee'])
    face_queue._save(doc)
    _keep_for_recheck(doc, claim, points, old, limits)
    queue_recheck(site.name)
    if hand_new:
        hand_review(user, site.name)
    return _result(doc)


def _decide_team(doc, claim, server, probe, limits):
    """The decision on one synced capture, made by the background re-check with the same rules as before P158 moved
    it there (face_offline.recheck): recorded in the supervisor's name when the server agrees, else waiting for the
    project manager."""
    user, site_name, capture_id = doc.captured_by, doc.site, doc.capture_id
    captured_at = get_datetime(doc.captured_at)
    # The worker's face record is already locked by `check_capture` (M4): two jobs deciding the same worker take
    # turns, because the pick block, the self-update and the cleared failures read and write the worker's standing.
    doc.state = 'Needs review'  # until the rules below record it
    doc.alignment = server.get('alignment')  # which points the re-check lined the face up on (P135)
    before = face_attempts.standing(claim['employee'], limits) if claim['how'] == 'picked' else None
    verdict = face_offline.recheck(claim, server, limits, pick_blocked=bool(before and before['pick_blocked']))
    if doc.taken_long_ago and verdict['record']:
        verdict.update(record=False, to_pm=True, reason='older_than_a_day')
    if server.get('note') and not verdict['record']:
        verdict['reason'] = server['note']
    doc.decision, doc.server_score, doc.result = server.get('decision'), server.get('score'), verdict['result']
    doc.employee = None
    doc.candidates = '[]'
    # The server's own match, the only worker the project manager may approve (owner, 1 December 2026).
    doc.suggested_employee = server.get('employee') if server.get('decision') == 'match' else None
    doc.hr_told = 1 if verdict['hr'] else 0

    if verdict['pick']:
        face_attempts.record(claim['employee'], face_offline.PICK, captured_at, verdict['failed_attempt'], 'Phone sync',
                             user, site=site_name, attempt_id=f'{capture_id}:pick', capture=doc.name, probe=probe,
                             outcome=verdict['outcome'], score=server.get('score'))
        if verdict['failed_attempt']:
            face_attempts.record(claim['employee'], face_offline.FAILED_CHECK, captured_at, True, 'Phone sync', user,
                                 site=site_name, attempt_id=f'{capture_id}:check', capture=doc.name,
                                 outcome=verdict['outcome'], score=server.get('score'))
    _complete_hand_row(doc, probe, server.get('score'))

    if verdict['record']:
        frappe.db.savepoint('face_sync_record')
        try:
            doc.entry = face_queue._record(doc, claim['employee'], matched=verdict['chosen_by'] == 'matched',
                                           choice=(verdict['chosen_by'], server.get('score')))
            doc.state, doc.employee = 'Matched', claim['employee']
            if verdict['clears']:  # only a recognition that was recorded clears the failed attempts
                face_attempts.clear(claim['employee'], captured_at)
            face_queue._drop_photo(doc)
            if verdict['adaptive'] and probe is not None:
                face_service.add_adaptive(claim['employee'], probe, captured_at, limits)
        except (frappe.ValidationError, frappe.PermissionError) as error:
            frappe.db.rollback(save_point='face_sync_record')
            getattr(frappe.local, 'response', {}).pop('code', None)
            frappe.clear_messages()
            verdict.update(to_pm=True, reason='not_recorded')
            doc.note = face_queue.rules.join_notes(f'Recognised, but not recorded: {error}')
    doc.reason = verdict['reason'] if doc.state == 'Needs review' else None
    doc.note = face_queue.rules.join_notes(doc.note or '', REASONS.get(doc.reason or '', '') if doc.state ==
                                           'Needs review' else '')
    face_queue._save(doc)
    if doc.state == 'Needs review':
        face_queue.tell_approvers(doc, user)
    if verdict['hr']:
        face_service.tell(face_service.hr_managers(), 'A face capture needs HR: another worker was recognised',
                          QUEUE, doc.name, skip=user)
    if verdict['pick']:
        standing = face_attempts.standing(claim['employee'], limits)
        face_attempts.note_pick_block(claim['employee'], standing)
        after_pick(user, site_name, claim['employee'], standing, False)
    return _result(doc)


CHOSEN = {'recognised': 'matched', 'picked': 'picked', 'by_hand': 'by_hand'}
REMOVED = 'supervisor_removed'
REASONS[REMOVED] = ('Marked offline by someone who no longer marks attendance at this site (removed from it, or a '
                    'project manager now).')


def removed_from(site_name, user, phone):
    """The site (G4), when this person marked at it and no longer does: a supervisor or engineer row of theirs is
    there, switched off, or their phone lost its face part because the role no longer uses it. Else None. The time of
    the removal bounds the captures (`removal_bound`)."""
    if not site_name or not frappe.db.get_value('Field Site', site_name, 'enabled'):
        return None
    rows = frappe.get_all('Field Site Member', filters={'parent': site_name, 'parenttype': 'Field Site', 'user': user,
                                                         'team_role': ['in', ['Supervisor', 'Verifier']]},
                          fields=['enabled', 'modified'], limit=20)
    # P159 (G4 gap): a row deleted from the site, not just switched off, is known from the site's history.
    if not rows and not face_phone.role_withdrawn(phone) and not row_deleted_at(site_name, user):
        return None
    if not rows and not frappe.db.exists('Field Attendance Entry', {'site': site_name, 'captured_by': user}):
        return None  # never marked here
    return frappe.get_doc('Field Site', site_name)


def removal_bound(site, user, phone):
    """The latest moment a capture of a removed person may carry (G4): when their phone lost its face part, or else
    when the site's row of theirs was last changed (switched off). None when neither is known."""
    if face_phone.role_withdrawn(phone):
        return get_datetime(phone.get('revoked_at'))
    changed = [get_datetime(r.modified) for r in frappe.get_all(
        'Field Site Member', filters={'parent': site.name, 'parenttype': 'Field Site', 'user': user, 'enabled': 0,
                                      'team_role': ['in', ['Supervisor', 'Verifier']]}, fields=['modified'], limit=20)]
    deleted = row_deleted_at(site.name, user)
    if deleted:
        changed.append(deleted)
    return max(changed) if changed else None


def row_deleted_at(site_name, user):
    """When this person's supervisor or engineer row was last deleted from the site (P159, the G4 gap): the time of
    the site's saved version that removed it (Field Site keeps its version history), or None."""
    import json
    latest = None
    for version in frappe.get_all('Version', filters={'ref_doctype': 'Field Site', 'docname': site_name},
                                  fields=['creation', 'data'], order_by='creation desc', limit=200):
        try:
            removed = (json.loads(version.data or '{}') or {}).get('removed') or []
        except (TypeError, ValueError):
            continue
        for entry in removed:
            row = entry[1] if isinstance(entry, (list, tuple)) and len(entry) > 1 else None
            if (isinstance(row, dict) and row.get('user') == user
                    and row.get('team_role') in ('Supervisor', 'Verifier')):
                at = get_datetime(version.creation)
                latest = at if latest is None or at > latest else latest
    return latest


def _removed_capture(item, claim, capture_id, user, phone, site, limits, model):
    """One capture of a person who no longer marks at this site (G4): never recorded alone and nothing of it counts
    (no attempt, pick or hand mark); it waits in the project manager's face queue with the reason
    `supervisor_removed`, `captured_by` saying who made it, and the server's own match as the only worker the project
    manager may approve. It must have been taken before the removal and pass the phone's sync limit."""
    photo = service.decode_photo(item.get('photo'))
    points = face_service.points_for(item.get('photo'), photo, item.get('points'))
    lat, lon, accuracy = service.fail_rule(
        domain.validate_location, item.get('latitude'), item.get('longitude'), item.get('accuracy_m'),
        site.latitude, site.longitude, float(site.radius_m or 0), float(site.maximum_accuracy_m or 200))
    offline = bool(item.get('offline', True))
    if not offline:
        refuse('You cannot record attendance at this site.', 'not_allowed', frappe.PermissionError)
    now = now_datetime()
    device_at = moment_of(item.get('device_captured_at'))
    captured_at, gps_time, _ = face_service.checked(
        face_offline.offline_time, now, device_at, item.get('clock_offset_s', 0),
        moment_of(item.get('gps_captured_at')), limits['days_without_sync_stop'] + 1, app_settings.location_max_age)
    floor = phone.get('synced_up_to') or phone.get('attested_at')
    face_service.checked(face_offline.sync_fresh, captured_at, get_datetime(floor) if floor else None,
                         limits['days_without_sync_stop'])
    bound = removal_bound(site, user, phone)
    if not bound or captured_at > bound:
        refuse('This capture was taken after you stopped marking at this site.', 'not_allowed', frappe.PermissionError)
    details = service.shift_details(site, item.get('shift'), captured_at)
    doc = frappe.get_doc(dict(doctype=QUEUE, state=CHECKING, source='Phone sync', face_phone=phone.name,
                              site=site.name, shift=details['name'], attendance_date=details['attendance_date'],
                              captured_by=user, captured_at=captured_at, capture_id=capture_id, latitude=lat,
                              longitude=lon, accuracy_m=accuracy, gps_captured_at=gps_time,
                              live_step_passed=face_service.live_step_passed(site.name, item.get('live_step')),
                              captured_offline=1, device_captured_at=device_at,
                              clock_offset_s=int(item.get('clock_offset_s') or 0),
                              claimed_employee=claim['employee'], phone_how=claim['how'], next_check_at=now,
                              phone_score=claim['picked_score'] if claim['how'] == 'picked' else claim['score']))
    face_queue._save(doc)
    face_queue.keep_photo(doc, photo)
    doc.reason = REMOVED  # P158 6(b): the background re-check reads the photo; see `_decide_removed`
    face_queue._save(doc)
    _keep_for_recheck(doc, claim, points, False, limits)
    queue_recheck(site.name)
    return _result(doc)


def _decide_removed(doc, claim, server):
    """The background re-check of a removed person's capture (G4): never recorded alone; it waits for the project
    manager with the server's own match as the only worker they may approve."""
    doc.state = 'Needs review'
    doc.alignment = server.get('alignment')
    same = server.get('decision') == 'match' and server.get('employee') == claim['employee']
    doc.decision, doc.server_score = server.get('decision'), server.get('score')
    doc.result = 'by_hand' if claim['how'] == 'by_hand' else 'agrees' if same else 'disagrees'
    doc.employee, doc.candidates = None, '[]'
    doc.suggested_employee = server.get('employee') if server.get('decision') == 'match' else None
    doc.reason = REMOVED
    doc.note = face_queue.rules.join_notes(server.get('note') or '', REASONS[REMOVED])
    face_queue._save(doc)
    face_queue.tell_approvers(doc, doc.captured_by)
    return _result(doc)


def _face_rules(claim, phone, captured_at, offline, limits, hand_key, user=None, site=None, session_attempts=None):
    """The P155 rules for one synced capture at a site where they apply (face_offline.team_mark, sync_fresh): a mark
    by hand or by a picked name needs its capture session's failed checks (`session_attempts`, the IDs of the offline
    attempts of that session, sent in this sync or an earlier one), counted as of the capture's time. Returns (uses the
    allowance, the session's counted IDs)."""
    if offline:
        floor = phone.get('synced_up_to') or phone.get('attested_at')
        face_service.checked(face_offline.sync_fresh, captured_at, get_datetime(floor) if floor else None,
                             limits['days_without_sync_stop'])
    chosen_by, employee = CHOSEN[claim['how']], claim['employee']
    registered = face_service.registered(employee)
    counted = []
    if registered and chosen_by in service.ALLOWANCE and not frappe.db.exists(face_attempts.LOG,
                                                                                {'attempt_id': hand_key,
                                                                                 'withdrawn': 0}):
        # This worker and shift already using it is a resend of the same mark.
        counted = face_service.session_check(user, site, employee, session_attempts, captured_at, limits, hand_key)
    return face_service.checked(face_offline.team_mark, chosen_by, registered, True, True, 0), counted


def moment_of(value):
    """A time the phone sent, or None; text that is no time refuses this one capture with a code (review of #218),
    never the whole sync."""
    if value in (None, ''):
        return None
    try:
        return get_datetime(value)
    except Exception:
        refuse('A time in this capture is not valid.', 'capture_invalid')


def made_up_location(site, claim, capture_id, user):
    """A capture whose phone marked the location as made up (P136, the same rule as every team mark): not stored, not
    recorded, and nothing of it counts (attempts, picks, self-update). The site's approvers and the attendance
    managers get the team path's note from the same background job, queued now (not after a commit) and once per
    capture ID, so a sync sent again does not repeat it. Only this capture is refused; the rest of the sync goes on."""
    key = f'custom_hr:face-sync-mock:{capture_id}'
    if not frappe.cache.get_value(key):
        frappe.cache.set_value(key, 1, expires_in_sec=7 * 24 * 3600)
        frappe.enqueue('erpnext_drive_integrations.custom_hr.service.note_made_up_location', queue='short',
                       enqueue_after_commit=False, site=site.name, employee=claim['employee'], user=user, team=True)
    try:
        domain.refuse_made_up(True)
    except domain.RuleError as error:
        return {'capture_id': capture_id, 'result': 'refused', 'code': error.code, 'message': str(error)[:300]}
    return {'capture_id': capture_id, 'result': 'refused', 'code': 'mock_location'}


def _server_view(photo, model, worker, limits, points=None):
    """The server's own reading of the photo against every registered worker (the phone's search), and against the
    capture's worker. Never raises for the photo itself: a photo the engine cannot read waits for a person. With the
    phone's five points, the face is lined up on them when they are usable (`alignment` says which were used); the
    decision is still the server's reading, never the phone's score."""
    try:
        probe, live, alignment = face_service.examine_aligned(model, photo, points)
    except ValueError:
        return {'decision': 'none', 'employee': None, 'score': None, 'note': 'no_clear_face'}, None
    except Exception:
        frappe.log_error(title='Face re-check of a synced capture failed')
        return {'decision': 'none', 'employee': None, 'score': None, 'note': 'no_clear_face'}, None
    model_id = str(model.model_id)
    active = face_service.active_templates(model_id)
    roster = {e: t['registration'] + t['adaptive'] for e, t in active.items()}
    if not roster:
        return ({'decision': 'none', 'employee': None, 'score': None, 'live': live, 'alignment': alignment},
                face.normalise(probe))
    unit = face.normalise(probe, len(next(iter(roster.values()))[0]))
    # The margin over the next worker and over the synthetic strangers, as the phone measures it (owner, 1 December).
    result = face.identify(unit, roster, limits, live=live, strangers=face_crowd.strangers(unit, model_id))
    theirs = active.get(worker)
    return {'decision': result['decision'], 'employee': result['employee'], 'live': result.get('live'),
            'alignment': alignment,
            'score': round(face.worker_score(unit, roster[worker]), 4) if theirs else None,
            'registration_score': round(face.worker_score(unit, theirs['registration']), 4) if theirs else None}, unit


def _result(doc):
    return {'capture_id': doc.capture_id, 'name': doc.name, 'result': doc.result, 'state': doc.state,
            'entry': doc.entry, 'employee': doc.employee, 'reason': doc.reason}


# ---------- P158 6(b): the server's re-check of a synced capture, in the background ----------
#
# One job per site drains every capture that is due there (`drain_site`), each capture with its own lock and commit,
# so a sync of 20 captures queues one job, not 20 (Frappe refuses new jobs past its queue limit, which 30 to 50
# supervisors syncing at once would reach). The try is counted and committed before the photo is read, so a job that
# dies (a timeout, memory, a restart) still uses up a try; `next_check_at` both leases the capture to that job and
# delays the next try, and is cleared once the capture is decided. The number of tries and the minutes are admin
# settings (`recheck_tries`, `recheck_stale_minutes`). The drain reads at READ COMMITTED, so every read sees what
# other jobs committed and nothing depends on the database's snapshot rules.

def _keep_for_recheck(doc, claim, points, old, limits):
    """What the background re-check needs, kept on the capture until it has decided: the workers and scores the phone
    claimed, its five face points on the stored photo, whether the capture is older than a day, the app version that
    sent it, and the rules in force when it arrived (G7: a capture is judged by the rules at its time). Written
    without a version row (the capture's history keeps no copy), and cleared the same way after the decision."""
    kept = {'claim': claim, 'app_version': handshake.app_version(), 'limits': dict(limits)}
    frappe.db.set_value(QUEUE, doc.name, {'phone_claim': json.dumps(kept, sort_keys=True, default=str),
                                          'phone_points': json.dumps(points) if points else None,
                                          'taken_long_ago': 1 if old else 0}, update_modified=False)


def _forget_kept(name):
    """After the decision: what the re-check needed is cleared, and the capture is due for nothing any more."""
    frappe.db.set_value(QUEUE, name, {'phone_claim': None, 'phone_points': None, 'next_check_at': None},
                        update_modified=False)


# The matching thresholds that are the admin settings under another name (face_service.rules).
SAME_AS_SETTING = {'match': 'match_line', 'margin': 'match_margin'}
# Pairs that must stay in order: (lower, higher, may they be equal).
ORDERED = (('resembles_floor', 'match_line', False), ('floor', 'match', True), ('live_floor', 'live_ok', True))


def _bounds(key):
    setting = face_settings.BY_KEY.get(SAME_AS_SETTING.get(key, key))
    if setting is not None:
        return setting.low, setting.high, setting.kind
    if key in face.LIMITS:
        low, high = face.LIMITS[key]
        return low, high, type(face.DEFAULTS[key])
    return None


def _kept_limits(kept):
    """G7: the rules in force when the capture arrived (the admin settings and the matching thresholds), each clamped
    to its allowed range today, so a range narrowed since is not escaped; a number with no known range is not taken
    from the capture, and a setting added since takes its current value. Pairs that must stay in order (the
    "resembles" floor below the match line, the candidate floor and the live-face floor below their lines) that do
    not take their current values together."""
    current = dict(face_service.all_rules())
    limits = dict(current)
    for key, value in (kept.get('limits') or {}).items():
        bounds = _bounds(key)
        if bounds is None:
            continue
        low, high, kind = bounds
        try:
            limits[key] = min(max(kind(value), low), high)
        except (TypeError, ValueError):
            continue
    for lower, higher, equal in ORDERED:
        if lower in limits and higher in limits and (limits[lower] > limits[higher] or
                                                     (not equal and limits[lower] == limits[higher])):
            limits[lower], limits[higher] = current.get(lower), current.get(higher)
    return limits


def queue_recheck(site_name, again=False):
    """Asks for the drain job of one site once this request commits; at most once per site and request. The check
    for a job already waiting is made then, after the commit, so a drain still running cannot swallow the request
    (`_queue_drain`). Returns whether it was asked for."""
    if not site_name:
        return False
    queued = getattr(frappe.local, 'face_recheck_queued', None)
    if queued is None:
        queued = set()
        setattr(frappe.local, 'face_recheck_queued', queued)
    if site_name in queued and not again:
        return True
    queued.add(site_name)
    frappe.db.after_commit.add(lambda: _queue_drain(site_name))
    return True


def _queue_drain(site_name):
    """After the commit: a drain of this site that is still waiting will take the new captures, so none is added. A
    drain already running may have looked for due captures before they were committed, so a follow-up is queued
    under its own fixed ID (`<base>-next`). When Frappe refuses new jobs (its queue is full), nothing is lost: the captures stay `Checking`
    and the sweep asks again."""
    base = f'face-recheck-{site_name}-{now_datetime():%Y%m%d%H%M}'
    try:
        status = _job_status(base)
        if status == 'queued':
            return 'waiting'
        job_id = base
        if status == 'started':
            # The follow-up has one fixed ID, so a burst of syncs adds one job, not one each; one already waiting
            # takes the new captures too. (A follow-up already running as well is left to the sweep.)
            job_id = f'{base}-next'
            if _job_status(job_id) == 'queued':
                return 'waiting'
        frappe.enqueue(DRAIN_JOB, queue='short', timeout=DRAIN_TIMEOUT, job_id=job_id, deduplicate=True,
                       site_name=site_name)
    except OVERLOADED:
        getattr(frappe.local, 'response', {}).pop('code', None)
        frappe.clear_messages()
        return 'refused'
    except Exception:
        frappe.log_error(title='Face re-check job not queued')
        return 'refused'
    return 'queued'


def _job_status(job_id):
    """The state of a drain job by its ID ('queued', 'started', ...), or None."""
    from frappe.utils.background_jobs import get_job
    job = get_job(job_id)
    if not job:
        return None
    status = job.get_status(refresh=False)
    return str(getattr(status, 'value', status))


def drain_site(site_name):
    """The background job (frappe.enqueue on the `short` queue; no scheduler needed): every capture of the site that
    is `Checking` and due, oldest first, each locked so two jobs never take the same one. One face engine serves the
    whole job. A capture that cannot even be counted is moved on and the drain goes on; when the same capture comes
    back after that, or the due list cannot be read, the drain stops and leaves the rest to the sweep (so a fault
    never turns into a loop). When its time is up, it queues the next job. The job's session reads at READ
    COMMITTED and is put back to REPEATABLE READ at the end."""
    frappe.db.sql('SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED')
    frappe.db.commit()
    try:
        deadline = time.monotonic() + DRAIN_SECONDS
        engine, moved = {}, set()
        while time.monotonic() < deadline:
            try:
                name = _next_due(site_name)
            except Exception:
                frappe.db.rollback()
                frappe.log_error(title='Face re-check: the due captures could not be read')
                return 'stopped'
            if not name:
                return 'drained'
            if check_capture(name, engine) == 'moved_on':
                if name in moved:
                    return 'stopped'
                moved.add(name)
        queue_recheck(site_name, again=True)
        return 'more'
    finally:
        frappe.db.sql('SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ')


def _next_due(site_name):
    rows = frappe.db.sql(
        'SELECT name FROM `tabField Face Capture` WHERE site=%s AND state=%s AND next_check_at <= %s '
        'ORDER BY next_check_at, creation LIMIT 1 FOR UPDATE SKIP LOCKED', (site_name, CHECKING, now_datetime()))
    return rows[0][0] if rows else None


def check_capture(name, engine=None):
    """One capture: counted, leased and committed first; then the capture and its worker are locked before anything
    else is read, and it is decided and committed. Idempotent: a capture that is not `Checking` any more, or that
    another job has leased since, is left alone. A capture that has used up its tries waits for the project manager
    (`server_check_failed`), and the admin is alerted. Any failure (a deadlock or a lock wait timeout included) is
    rolled back and logged, and the try stays counted: the lease brings the capture back after its wait. The drain
    goes on with the next capture."""
    engine = {} if engine is None else engine
    try:
        row = frappe.db.get_value(QUEUE, name, ['state', 'captured_by', 'check_tries'], as_dict=True,
                                  for_update=True)
        if not row or row.state != CHECKING:
            frappe.db.commit()
            return 'done'
        limits = face_service.all_rules()
        tries = int(row.check_tries or 0)
        if tries >= limits['recheck_tries']:
            _give_up(name, tries)
            frappe.db.commit()
            return 'to_pm'
        tries += 1
        frappe.db.set_value(QUEUE, name, {'check_tries': tries, 'next_check_at': add_to_date(
            now_datetime(), minutes=limits['recheck_stale_minutes'] * tries)}, update_modified=False)
        frappe.db.commit()
    except Exception:
        return _move_on(name, 'Face re-check: a capture could not be counted')
    try:
        # The capture first, then its worker, both locked before any plain read (M4): two captures of one worker
        # are decided one after the other.
        again = frappe.db.get_value(QUEUE, name, ['state', 'check_tries', 'claimed_employee'], as_dict=True,
                                    for_update=True)
        if not again or again.state != CHECKING or int(again.check_tries or 0) != tries:
            frappe.db.commit()
            return 'taken'
        if again.claimed_employee:
            frappe.db.get_value(face_attempts.ENROLMENT, again.claimed_employee, 'name', for_update=True)
        if frappe.session.user != row.captured_by:
            frappe.set_user(row.captured_by)  # recorded in the supervisor's name, as the sync did
        _decide(frappe.get_doc(QUEUE, name), engine)
        frappe.db.commit()
        return 'decided'
    except Exception:  # frappe.QueryDeadlockError and QueryTimeoutError too: Frappe's job retry covers neither
        frappe.db.rollback()
        getattr(frappe.local, 'response', {}).pop('code', None)
        frappe.clear_messages()
        frappe.log_error(title='Face re-check of a synced capture failed')
        frappe.db.commit()
        return 'retry'


def _move_on(name, title):
    """A capture that could not even be counted (or given up): rolled back and logged, and its next try moved on, so
    the drain does not take it again at once."""
    try:
        frappe.db.rollback()
        frappe.log_error(title=title)
        try:
            minutes = face_service.all_rules()['recheck_stale_minutes']
        except Exception:  # the settings themselves cannot be read: their default
            minutes = face_settings.DEFAULTS['recheck_stale_minutes']
        frappe.db.set_value(QUEUE, name, 'next_check_at', add_to_date(now_datetime(), minutes=minutes),
                            update_modified=False)
        frappe.db.commit()
    except Exception:
        frappe.db.rollback()
    return 'moved_on'


def _model(engine):
    if 'model' not in engine:
        engine['model'] = face_service.engine()
    return engine['model']


def _decide(doc, engine=None):
    engine = {} if engine is None else engine
    kept = json.loads(doc.phone_claim or '{}')
    claim = kept.get('claim') or {}
    points = json.loads(doc.phone_points) if doc.phone_points else None
    file = face_queue._photo_file(doc)
    if not claim or not file:
        raise ValueError('The capture lacks what the re-check needs.')
    limits = _kept_limits(kept)
    frappe.flags.app_version = kept.get('app_version')  # read by handshake.app_version() in a job
    server, probe = _server_view(file.get_content(), _model(engine), claim['employee'], limits, points)
    if doc.reason == REMOVED or _no_longer_marks(doc):
        result = _decide_removed(doc, claim, server)
    else:
        result = _decide_team(doc, claim, server, probe, limits)
    _forget_kept(doc.name)
    return result


def _no_longer_marks(doc):
    """L9: since the capture arrived, the person who took it became a project manager somewhere, their phone lost its
    face part, or they no longer supervise (or verify for) this site: it goes to the project manager as G4's marks
    do, and its hand mark is marked withdrawn, so it no longer counts. A phone record that is gone is no reason."""
    user = doc.captured_by
    phone = frappe.get_doc(face_phone.PHONE, doc.face_phone) if doc.face_phone and frappe.db.exists(
        face_phone.PHONE, doc.face_phone) else None
    still = (site_access(doc.site, 'Supervisor', user) or bool(supervised_users(doc.site, user)))
    if still and not project_manager_anywhere(user) and not (phone and face_phone.role_withdrawn(phone)):
        return False
    face_attempts.withdraw_hand(doc.name)
    return True


def _complete_hand_row(doc, probe, score):
    """The hand mark's row was written when the capture arrived; the re-check adds the server's face numbers (so a
    re-registration opened by hand marks has photos to match against, P155) and its score."""
    name = frappe.db.get_value(face_attempts.LOG, {'capture': doc.name, 'kind': face_offline.HAND}, 'name')
    if not name:
        return False
    if probe is not None:
        face_attempts.keep_probe(frappe.db.get_value(face_attempts.LOG, name, 'attempt_id'), probe)
    if score is not None:
        frappe.db.set_value(face_attempts.LOG, name, 'score', score, update_modified=False)
    return True


def _give_up(name, tries):
    doc = frappe.get_doc(QUEUE, name)
    doc.state, doc.reason = 'Needs review', 'server_check_failed'
    doc.employee, doc.suggested_employee, doc.candidates = None, None, '[]'
    doc.note = face_queue.rules.join_notes(doc.note or '', REASONS['server_check_failed'])
    face_queue._save(doc)
    _forget_kept(name)
    face_queue.tell_approvers(doc, doc.captured_by)
    face_phone.alert('face-recheck-failed', 'A synced face capture could not be checked by the server',
                     f'The background re-check failed {tries} times; the capture waits for the project manager. '
                     'See the Error Log ("Face re-check of a synced capture failed").')


def sweep_checking(user=None, limit=50):
    """Asks again for the drain job of every site with captures still `Checking` `recheck_stale_minutes` after they
    were due (a job lost with a restarted worker, or refused by a full queue). Runs every five minutes where the
    scheduler runs, and for the person's own captures at each of their syncs and state questions (the test site runs
    no scheduler). Never fails the call it runs in."""
    try:
        minutes = face_service.all_rules()['recheck_stale_minutes']
        filters = {'state': CHECKING, 'next_check_at': ['<=', add_to_date(now_datetime(), minutes=-minutes)]}
        if user:
            filters['captured_by'] = user
        sites = sorted({r.site for r in frappe.get_all(QUEUE, filters=filters, fields=['site'], limit=limit)
                        if r.site})
        return sum(1 for site in sites if queue_recheck(site, again=True))
    except Exception:
        frappe.log_error(title='Face re-check sweep failed')
        return 0


def capture_states(capture_ids):
    """`face_capture_states` (POST): where the person's own synced captures stand (P158 6(b)): the same answer as the
    sync gave, `state` `Checking` until the re-check has decided, then `Matched` (with `entry`) or `Needs review`
    (with `reason`), and the worker's standing once decided while the worker is still one this person may record.
    Unknown IDs and other people's captures answer `unknown`."""
    user = require_user()
    ids = capture_ids
    if isinstance(ids, str):
        try:
            ids = json.loads(ids or '[]')
        except ValueError:
            ids = None
    if not isinstance(ids, list) or len(ids) > 100 or not all(isinstance(i, str) for i in ids):
        refuse('Send at most 100 capture IDs, as a list.', 'capture_invalid')
    sweep_checking(user, 20)
    limits = face_service.all_rules()
    found = {r.capture_id: r for r in frappe.get_all(QUEUE, filters={'capture_id': ['in', ids or ['']],
                                                                      'captured_by': user},
                                                     fields=['name', 'capture_id'], limit=100)}
    answer = []
    for cid in ids:
        if cid not in found:
            answer.append({'capture_id': cid, 'state': 'unknown'})
            continue
        doc = frappe.get_doc(QUEUE, found[cid].name)
        item = _result(doc)
        if doc.state != CHECKING and doc.claimed_employee and own_worker(doc.site, user, doc.claimed_employee):
            item['standing'] = face_attempts.standing(doc.claimed_employee, limits)
        answer.append(item)
    return {'captures': answer}


# ---------- after a pick: the pick block; the supervisor review ----------

def after_pick(user, site, employee, standing_now, hr_told):
    """The notice that follows a picked name (online or synced): the project manager when picking that worker is now
    blocked. The older picks watch is replaced by the supervisor review (`hand_review`; owner, 1 December 2026: "one
    supervisor review, not two", now that picks count as hand marks)."""
    if standing_now['pick_blocked'] and standing_now['picks'] == standing_now['picks_limit']:
        face_service.tell(face_service.site_approvers(site), 'Picking a worker by name is now blocked until the face is '
                          'registered again', 'Employee', employee, skip=user)


def hand_review(user, site):
    """The supervisor review (P155): a supervisor's marks by hand (and by a picked name,
    on) in a rolling 7 days, against their team marks in the same days. At `hand_mark_review_percent` the review is
    due (`supervisor_review_due`)."""
    limits = face_service.all_rules()
    window_to = now_datetime()
    window_from = add_days(window_to, -face_offline.WEEK_DAYS)  # a rolling 7 days, never a calendar week
    hands = face_attempts.hand_count(user, window_from)
    marks = frappe.db.count('Field Attendance Entry', {'captured_by': user, 'entry_type': 'Team',
                                                       'captured_at': ['>=', window_from]})
    # Captures still being checked in the background (P158 6(b)) are team marks too, except marks by hand (they are
    # the hand marks themselves); else the share would count the hand marks against too few marks.
    marks += frappe.db.count(QUEUE, {'captured_by': user, 'source': 'Phone sync', 'state': CHECKING,
                                     'phone_how': ['!=', 'by_hand'], 'captured_at': ['>=', window_from]})
    percent = limits['hand_mark_review_percent']
    if not face_offline.review_reached(hands, marks, percent):
        return False
    return supervisor_review_due(user, site, hands, max(marks, hands), percent, window_from, window_to)


def supervisor_review_due(supervisor, site, hand_marks, team_marks, percent, window_from, window_to):
    """THE ONE PLACE a due supervisor review acts (P155). Since P156 (owner, 1 December 2026: one review, and it is an
    exception): it opens one "Supervisor review" exception (`attendance_exception.open_supervisor_review`), which tells
    HR and the admin (bell, Inbox, alert inbox, no names) and is reviewed and closed like a rejection; at most one per
    supervisor in a rolling 7 days. `percent` is the review line; the exception records the supervisor's own share.
    Returns the exception's name."""
    from erpnext_drive_integrations.custom_hr import attendance_exception
    share = round(hand_marks * 100 / team_marks, 1) if team_marks else 100.0
    return attendance_exception.open_supervisor_review(supervisor, site, hand_marks, team_marks, share, window_from,
                                                       window_to)


def _mark_by_hand_notice(employee, site, user, limits):
    standing_now = face_attempts.standing(employee, limits)
    if standing_now['mark_by_hand'] and standing_now['failed_checks_recent'] == standing_now['failed_checks_limit']:
        face_service.tell(face_service.site_approvers(site), 'A worker is marked by hand after failed face checks',
                          'Employee', employee, skip=user)


# ---------- re-registration ----------

def request_reregistration(employee, reason, request_id=None):
    return request_log.once('face_reregistration_request', request_id, lambda: _request(employee, reason),
                            content=dict(employee=employee, reason=reason))


def may_request(user, site, supervisor, worker_department):
    """Who may ask for a worker's re-registration (5.9 on #225; owner, 2 December 2026), and whether it is flagged:
    `(refusal code or None, other_team)`.

    - The worker's own team: their supervisor, the engineer assigned to that supervisor, or (P159) an engineer who
      leads the worker's team (`teams.led_sites`). Not flagged.
    - A supervisor or engineer who marks for the worker's department at the worker's site but is not their team
      (P159: they mark such a worker too, flagged): allowed, and flagged for the project manager like their marks.
    - Never another department, never anyone without a marking role at the site; a project manager is refused before
      (G1). Refused with `other_department` for a worker of another department, `not_your_worker` otherwise."""
    from erpnext_drive_integrations.custom_hr import approval_rules, teams
    if not site:
        return 'not_your_worker', False
    own = bool(supervisor) and (
        (supervisor == user and (site_access(site, 'Supervisor', user) or site in teams.led_sites(user)))
        or supervisor in supervised_users(site, user))
    try:
        scope = approval_rules.mark_scope(own, worker_department, teams.marking_departments(site, user))
    except domain.RuleError as error:
        return ('other_department' if error.code == 'other_department' else 'not_your_worker'), False
    return None, scope == approval_rules.OTHER_TEAM


def may_ask_reregistration(user, site, supervisor, worker_department):
    """Whether `face_reregistration_request` takes this worker from this person, on who they are: never a project
    manager anywhere (G1, `_request`'s first check), then `may_request`. `team` answers it per row (S3 on #225), so
    the app offers the button only where the server takes it; the worker's standing (`reregistration_not_open`), a
    registered face and the reason are still checked when it is asked."""
    return not project_manager_anywhere(user) and may_request(user, site, supervisor, worker_department)[0] is None


def _request(employee, reason):
    user = require_user()
    refuse_project_manager(user)  # G1 (owner, 1 December 2026): a project manager anywhere registers nothing
    site, supervisor = face_service.worker_site(employee), face_service.worker_supervisor(employee)
    from erpnext_drive_integrations.custom_hr import teams
    code, other_team = may_request(user, site, supervisor, teams.department_of(employee))
    if code == 'other_department':
        refuse('This worker belongs to another department. Ask only for the workers of your own departments.',
               'other_department', frappe.PermissionError)
    if code:
        refuse('Only the worker’s own supervisor or engineer, or a supervisor or engineer of the worker’s department '
               'at their site, can ask for a re-registration.', 'not_your_worker', frappe.PermissionError)
    reason = str(reason or '').strip()
    if not 10 <= len(reason) <= 300:
        refuse('Give the reason for the re-registration in 10 to 300 characters.', 'reregistration_reason')
    if not frappe.db.exists(face_service.ENROLMENT, {'employee': employee, 'templates': ['is', 'set']}):
        refuse('This worker has no registered face to register again.', 'not_registered')
    known = frappe.db.get_value(REREGISTRATION, {'employee': employee, 'state': ['in', ['Open', 'Registered']]},
                                ['name', 'state'], as_dict=True)
    if known:
        return {'request': known.name, 'state': known.state, 'already_asked': True}
    limits = face_service.all_rules()
    standing_now = face_attempts.standing(employee, limits)
    if not standing_now['reregistration_open']:
        frappe.local.response['standing'] = standing_now
        refuse(f'Re-registration opens after {limits["reregistration_attempts"]} failed attendance attempts within '
               f'{limits["reregistration_days"]} days, the last at least {limits["reregistration_min_hours"]} hour(s) '
               f'after the first, or after {limits["hand_marks_before_reregistration"]} marks by hand within those '
               f'days. So far: {standing_now["attempts"]} attempts, {standing_now["hand_marks"]} marks by hand.',
               'reregistration_not_open')
    doc = frappe.get_doc(dict(doctype=REREGISTRATION, employee=employee, site=site, state='Open', requested_by=user,
                              requested_at=now_datetime(), reason=reason, attempts=standing_now['attempts'],
                              other_team=int(other_team),
                              employee_name=frappe.db.get_value('Employee', employee, 'employee_name')))
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    face_service.tell(face_service.site_approvers(site),
                      'A face re-registration was asked for by another team of the department' if other_team
                      else 'A face re-registration was asked for', REREGISTRATION, doc.name, skip=user)
    return {'request': doc.name, 'state': doc.state, 'standing': standing_now, 'other_team': other_team}


def worker_standing(employee):
    """Where one worker stands, for their supervisor, engineer, project manager, HR or the manager."""
    user = require_user()
    site, supervisor = face_service.worker_site(employee), face_service.worker_supervisor(employee)
    # Review of P159 (L6): the admin, the HR Head, the HR Exec of the worker's site, and as before the project
    # manager and the worker's own team (may_enrol); not every HR User.
    from erpnext_drive_integrations.custom_hr import teams
    if not (face_service.is_manager(user) or face_service.is_hr_head(user) or teams.is_hr_exec(site, user)
            or face_service.may_enrol(user, site, supervisor)):
        refuse('You cannot see this worker.', 'not_your_worker', frappe.PermissionError)
    return face_attempts.standing(employee, face_service.all_rules())
