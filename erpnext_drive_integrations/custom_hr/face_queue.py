"""Face capture queue for field team attendance (P95).

A supervisor (or assigned engineer) sends a team photograph **without choosing the worker**: typically a capture
taken offline and uploaded later, or one the supervisor could not settle on the spot. The server validates the place
and time once, keeps the photograph privately, and tries to recognise the worker among those deployed on the site's
project (a print or a screen, or a face not surely live, is never matched automatically):

* a confident match is recorded and submitted at once in the supervisor's name, through the same rules as a capture
  with a chosen worker (`service.capture`, `service.submit_entry`), and goes to the site's approvers as usual;
* anything else (uncertain, nobody recognised, no clear face, the face engine off, a rule that needs a person such as
  a machine allocation) waits as **Needs review** for the site's approvers (the project manager), who approve the
  worker the server suggests (`suggested_employee`: the server's own match) or reject the capture with a reason
  (owner, 1 December 2026: a project manager never chooses a worker by name). A capture without a suggestion can only
  be rejected. A rejection opens an attendance exception for HR and the admin (P156) and the supervisor marks the
  worker again, under the hand-marking rules.

The queue's own copy of the photograph is removed as soon as the capture is recorded (the attendance entry keeps
its copy); rejected captures keep theirs for RETENTION_DAYS days and then lose it.

**Where the photograph is kept** (P217, S10, the second review's B2): not as a Frappe File. A File is opened by its
owner and by anyone who may read the record it is attached to (Frappe's own `File.has_permission`, which the private
file route asks directly, without the apps' hooks), and its address shows in the attachments, the timeline and file
lists. The photograph is a file of its own in the site's `private/face-queue/` folder, which no route serves, under a
random name (`PHOTO_KEY`); the capture's `photo` field holds only that name, at a level no role reads, and
`face_queue_photo` streams it to the deciding project manager. Not in `bench backup --with-files` (which takes
`private/files` only): the queue's copy is temporary evidence. The patch `custom_hr.patches.face_queue_photos_private`
moved the older captures' File photos here.
"""
import hashlib
import json
import os
import re
import secrets

import frappe
from frappe.utils import add_days, cint, now_datetime

from erpnext_drive_integrations.custom_hr import domain, face_queue_rules as rules, face_service, service
from erpnext_drive_integrations.custom_hr.access import (refuse_project_manager, require_site, require_user, site_access,
                                                         supervised_users)

QUEUE = 'Field Face Capture'
RETENTION_DAYS = rules.RETENTION_DAYS
EVIDENCE = ('latitude', 'longitude', 'accuracy_m', 'gps_captured_at', 'captured_at', 'captured_offline',
            'device_captured_at', 'clock_offset_s', 'outside_zones')


def _save(doc):
    doc.flags.field_service = True
    return doc.insert(ignore_permissions=True) if doc.is_new() else doc.save(ignore_permissions=True)


def _lock(name):
    if not frappe.db.sql('SELECT name FROM `tabField Face Capture` WHERE name=%s FOR UPDATE', (name,)):
        frappe.throw('This capture was not found.')
    return frappe.get_doc(QUEUE, name)


PHOTO_FOLDER = ('private', 'face-queue')
PHOTO_KEY = re.compile(r'fq-[0-9a-f]{32}\.(jpg|png|webp)')
EXTENSIONS = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp'}


def _photo_names(doc):
    """Every File record of this capture: only captures from before the photographs left Frappe's files have them
    (the patch moves them), and whatever is left is removed with the photograph."""
    return frappe.get_all('File', filters={'attached_to_doctype': QUEUE, 'attached_to_name': doc.name},
                          pluck='name', order_by='creation asc')


def photo_path(key):
    """The stored photograph's path, for a key of our own form only (never a path from anywhere else)."""
    if not isinstance(key, str) or not PHOTO_KEY.fullmatch(key):
        return None
    return frappe.get_site_path(*PHOTO_FOLDER, key)


def store_photo(content):
    """Write the photograph under a new random name; answer the name. Removed again when the transaction is rolled
    back (a file on disk is not)."""
    kind = image_type(content) or 'image/jpeg'
    key = f'fq-{secrets.token_hex(16)}.{EXTENSIONS[kind]}'
    path = photo_path(key)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'wb') as out:
        out.write(content)
    after_rollback = getattr(frappe.db, 'after_rollback', None)
    if after_rollback is not None and hasattr(after_rollback, 'add'):
        after_rollback.add(lambda: _remove_stored(key))
    return key


def _remove_stored(key, only_unused=False):
    """Delete a stored photograph; with `only_unused`, only when no capture names it any more."""
    path = photo_path(key)
    if not path or (only_unused and frappe.db.exists(QUEUE, {'photo': key})):
        return
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def photo_content(doc):
    """The capture's photograph, as bytes, or None."""
    path = photo_path(doc.get('photo'))
    if not path or not os.path.isfile(path):
        return None
    with open(path, 'rb') as stored:
        return stored.read()


def _drop_photo(doc):
    """Remove the queue's own copy of the photograph (the attendance entry, when there is one, keeps its own): the
    stored file once the removal is committed and no capture names it, and any File record left from before."""
    for name in _photo_names(doc):
        file = frappe.get_doc('File', name)
        file.flags.field_service = True
        file.delete(ignore_permissions=True)
    key = doc.get('photo')
    if photo_path(key):
        frappe.db.after_commit.add(lambda: _remove_stored(key, only_unused=True))
    doc.photo = None


def _summary(doc):
    return {'name': doc.name, 'state': doc.state, 'decision': doc.decision, 'employee': doc.employee,
            'entry': doc.entry, 'note': doc.note, 'suggested_employee': suggestion(doc)}


def suggestion(doc):
    """The worker the server suggests for this capture: its own face match (`suggested_employee`). A capture saved
    before the field existed: the queue's match (decision `match`, the best of the closest workers); a synced one has
    none. None: nothing to approve, only to reject."""
    if doc.get('suggested_employee'):
        return doc.suggested_employee
    if doc.get('decision') == 'match' and doc.get('source') != 'Phone sync':
        candidates = doc.candidates if isinstance(doc.get('candidates'), list) else json.loads(doc.get('candidates')
                                                                                                 or '[]')
        return candidates[0]['employee'] if candidates else None
    return None


def keep_photo(doc, photo):
    """The queue's private copy of the photograph (the queue and the sync, P135), kept outside Frappe's files."""
    doc.photo = store_photo(photo)
    frappe.db.set_value(QUEUE, doc.name, 'photo', doc.photo, update_modified=False)


def tell_approvers(doc, user):
    for approver in set(frappe.get_all('Field Site Member', filters={'parent': doc.site, 'team_role': 'Approver',
                                                                     'enabled': 1}, pluck='user')):
        if approver != user:
            service.notify(approver, 'A face capture needs your review', doc)


def _recognise(doc, photo, user):
    """(decision, employee, candidates, note). Never raises: a capture that cannot be recognised waits for a person."""
    from erpnext_drive_integrations.custom_hr import face_service
    from erpnext_drive_integrations.custom_hr.face_engine import EngineMissing, load
    try:
        engine = load(face_service.config())
    except EngineMissing:
        return 'none', None, [], 'No face engine is set up on this site.'
    try:
        result = face_service.recognise(doc.site, photo, engine, face_service.rules())
    except ValueError as error:
        return 'none', None, [], f'No single clear face in the photograph ({error}).'
    except domain.RuleError as error:
        return 'none', None, [], str(error)
    except (frappe.ValidationError, frappe.PermissionError):
        raise  # a site setting refused by the rules: its own message, as before
    except Exception:  # the engine itself failed (a model file, OpenCV): the capture waits for a person
        frappe.log_error(title='Face recognition failed for a capture')
        return 'none', None, [], 'The face engine could not read this photograph.'
    names = dict(frappe.get_all('Employee', filters={'name': ['in', [e for e, _ in result['candidates']] or ['']]},
                                fields=['name', 'employee_name'], as_list=True))
    candidates = [{'employee': e, 'employee_name': names.get(e, e), 'score': s} for e, s in result['candidates']]
    note = rules.join_notes(result.get('note', ''), rules.crowd_note(result.get('crowd')),
                            rules.roster_note(result['deployed'], result['not_enrolled'], result['needs_re_enrolment']))
    return result['decision'], result['employee'], candidates, note


def _choice(doc, employee, matched=False):
    """How the worker was chosen, for the entry (owner, 30 November 2026): `matched` by the server, `picked` by the
    project manager from the offered workers, or `by_hand`; with the face score where the worker was offered."""
    scores = {c['employee']: c['score'] for c in json.loads(doc.candidates or '[]')}
    return ('matched' if matched else 'picked' if employee in scores else 'by_hand'), scores.get(employee)


def _record(doc, employee, work_mode='Not applicable', asset=None, remarks='', matched=False, choice=None):
    """Record and submit the capture for `employee` in the capturing supervisor's name. Raises on any rule.
    `choice` is (chosen_by, score) when the caller knows it (a synced capture, P135)."""
    content = photo_content(doc)
    if not content:
        frappe.throw('The photograph of this capture is no longer available.')
    evidence = {field: doc.get(field) for field in EVIDENCE}
    evidence['photo'] = content
    # G4 (owner, 1 December 2026): marked offline by someone who no longer marks at this site; recorded in their
    # name, as the project manager decided, and marked so (`captured_by_removed`).
    evidence['removed_member'] = doc.get('reason') == 'supervisor_removed'
    data = dict(site=doc.site, shift=doc.shift, employee=employee, request_id=doc.capture_id, capture_id=doc.capture_id,
                attendance_status='Present', work_mode=work_mode or 'Not applicable', asset=asset or None,
                remarks=remarks or '')
    data['chosen_by'], data['score'] = choice or _choice(doc, employee, matched)
    entry = service.capture(data, actor=doc.captured_by, evidence=evidence)
    service.submit_entry(entry['name'], actor=doc.captured_by)
    return entry['name']


def add(payload):
    user = require_user()
    refuse_project_manager(user)  # G1 (owner, 1 December 2026): a project manager anywhere marks nobody, anywhere
    site = require_site(payload.get('site'))
    if not (site_access(site.name, 'Supervisor', user) or supervised_users(site.name, user)):
        frappe.throw('You cannot record attendance at this site.', frappe.PermissionError)
    capture_id = str(payload.get('capture_id') or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{16,80}', capture_id):
        frappe.throw('Missing capture identifier. Reopen the capture screen.')
    if domain.flag(payload.get('mock_location')):  # P136: refused as every mark is, with the note to the approvers
        service.made_up_location(site, None, user, team=True)
    known = frappe.db.get_value(QUEUE, {'capture_id': capture_id}, ['name', 'captured_by'], as_dict=True)
    if known:  # a retry of the same upload
        if known.captured_by != user:
            frappe.throw('This capture identifier is already used.', frappe.PermissionError)
        return _summary(frappe.get_doc(QUEUE, known.name))
    passed = face_service.live_step_passed(site.name, payload.get('live_step'))
    photo = service.decode_photo(payload.get('photo'))
    lat, lon, accuracy, away = service.team_fenced(payload, site)  # P215: the site's zones and its outside rule
    captured_at, gps_time = service.moment(payload, with_gps=True)
    details = service.shift_details(site, payload.get('shift'), captured_at)
    doc = frappe.get_doc(dict(doctype=QUEUE, state='Needs review', site=site.name, shift=details['name'],
                              attendance_date=details['attendance_date'], captured_by=user, captured_at=captured_at,
                              capture_id=capture_id, latitude=lat, longitude=lon, accuracy_m=accuracy,
                              gps_captured_at=gps_time, live_step_passed=passed, outside_zones=1 if away else 0))
    service.mark_offline(doc, payload)
    _save(doc)
    keep_photo(doc, photo)

    doc.decision, matched, candidates, doc.note = _recognise(doc, photo, user)
    doc.candidates = json.dumps(candidates)
    doc.suggested_employee = matched or None  # the server's own match: all the project manager may approve
    _save(doc)
    if matched:
        frappe.db.savepoint('face_queue_record')
        try:
            doc.entry = _record(doc, matched, matched=True)
            doc.state, doc.employee = 'Matched', matched
            face_service.clear_count(matched, doc.captured_at)  # P135: a recorded recognition clears the count
            _drop_photo(doc)
        except (frappe.ValidationError, frappe.PermissionError) as error:
            frappe.db.rollback(save_point='face_queue_record')
            frappe.clear_messages()
            # No name here: the capturing person also reads this note (`mine`) and may not record that worker.
            doc.note = rules.join_notes(doc.note, f'Recognised, but not recorded: {error}')
        _save(doc)
    if doc.state == 'Needs review':
        tell_approvers(doc, user)
    return _summary(doc)


def _rows(filters, limit):
    fields = ['name', 'state', 'site', 'shift', 'attendance_date', 'captured_by', 'captured_at', 'captured_offline',
              'accuracy_m', 'decision', 'candidates', 'note', 'employee', 'entry', 'remarks',
              # A capture synced from a field attendance phone (P135): what the phone said and why it is here.
              'source', 'claimed_employee', 'phone_how', 'phone_score', 'server_score', 'result', 'reason', 'hr_told',
              'alignment']
    rows = frappe.get_all(QUEUE, filters=filters, fields=fields + ['suggested_employee', 'photo', 'modified'],
                          order_by='captured_at asc', limit=limit)
    for row in rows:
        # P217 (S10): no file address; the photo is streamed by `face_queue_photo` to the deciding project manager.
        row.has_photo = bool(row.pop('photo', None))
        # Fifth review, 4: what a late resend of `resolve` or `reject` sends back as `version`.
        modified = row.pop('modified', None)
        row.version = str(modified) if modified else None
        row.candidates = json.loads(row.candidates or '[]')
        # Owner, 1 December 2026: the project manager approves the server's suggestion or rejects; nothing else.
        row.suggested_employee = suggestion(row)
        row.suggested_employee_name = (frappe.db.get_value('Employee', row.suggested_employee, 'employee_name')
                                       if row.suggested_employee else None)
        row.can_approve = bool(row.suggested_employee) and row.state == 'Needs review'
    return service.with_names(rows)  # 3.5 (#225): `captured_by_name` beside `captured_by`


def pending(site):
    """Captures waiting for the project manager at this site."""
    require_user()
    require_site(site, 'Approver')
    return _rows({'site': site, 'state': 'Needs review'}, 200)


def mine(site):
    """The signed-in supervisor's own captures of the last three days, so they can see what became of them."""
    user = require_user()
    require_site(site)
    rows = _rows({'site': site, 'captured_by': user, 'captured_at': ['>=', add_days(now_datetime(), -3)]}, 200)
    for row in rows:
        row.candidates = []  # the search covers the project: candidates are for the approvers' queue only
        row.suggested_employee = row.suggested_employee_name = None  # so is the suggestion (another team's worker)
        row.can_approve = False
    return rows


def _decide(name, user):
    doc = _lock(name)
    require_site(doc.site, 'Approver')
    # Deciding a capture decides a day's attendance: the project manager of the site only, not the admin (P159).
    from erpnext_drive_integrations.custom_hr import teams
    if not teams.is_project_manager(doc.site, user):
        frappe.throw('Only the project manager of the site decides this capture.', frappe.PermissionError)
    if doc.state != 'Needs review':
        frappe.throw('This capture has already been decided.')
    if doc.captured_by == user:
        frappe.throw('Another approver must decide your own capture.', frappe.PermissionError)
    return doc


def resolve(name, employee=None, work_mode='Not applicable', asset=None, remarks=''):
    """Approve the worker the server suggested for this capture (owner, 1 December 2026: the project manager may
    only approve the server's suggestion or reject; never choose another worker by name). `employee`, when sent,
    must be that worker (`not_suggested`); a capture without a suggestion is refused (`no_suggestion`): reject it.
    The work mode and the machine complete what a rule needed (a machine allocation)."""
    # P172: verify only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    # MDD-3b: while the admin setting `face_approve_on_phone` is not `yes`, a face capture can only be rejected, from
    # any device (approvals happen only on the key phone, and only while the setting is `yes`). Checked before the
    # verify guard, so a computer is answered `approve_off` at once and no phone request is opened (owner's review,
    # #311), and before the capture is read, so a refusal keeps nothing and a resend after the switch is carried out.
    if presence.applies() and presence.setting('face_approve_on_phone') != 'yes':
        face_service.refuse('Approving a face capture is switched off. Reject it with a reason; the supervisor marks '
                            'the worker again.', 'approve_off', frappe.PermissionError)
    presence.decides(QUEUE, name)
    presence.guard('verify')
    user = require_user()
    doc = _decide(name, user)
    # P217 (S10), O10: the project manager approves only a capture whose photo they opened on the phone; while
    # approving on the phone is off (or S1 is not on this site) the photo cannot be opened, so it is not asked (M3).
    if presence.applies() and approve_on_phone() and not photo_seen(doc.name, user):
        face_service.refuse('Open the photo first, then approve.', 'photo_not_seen', frappe.PermissionError)
    suggested = suggestion(doc)
    if not suggested:
        face_service.refuse('The server suggested no worker for this capture. Reject it; the supervisor marks the '
                            'worker again.', 'no_suggestion')
    if employee not in (None, '') and employee != suggested:
        face_service.refuse('Approve only the worker the server suggested, or reject the capture.', 'not_suggested',
                            frappe.PermissionError)
    employee = suggested
    if frappe.db.get_value('Employee', employee, 'user_id') == user:
        frappe.throw('You cannot record your own attendance.', frappe.PermissionError)
    remarks = str(remarks or '').strip()[:2000]
    # The server's match, approved: recorded as `matched`, with the server's score.
    score = next((c['score'] for c in json.loads(doc.candidates or '[]') if c['employee'] == employee),
                 doc.get('server_score'))
    doc.entry = _record(doc, employee, work_mode, asset, remarks, choice=('matched', score))
    doc.state, doc.employee, doc.remarks = 'Resolved', employee, remarks
    doc.resolved_by, doc.resolved_at = user, now_datetime()
    _drop_photo(doc)
    _save(doc)
    return _summary(doc)


def reject(name, reason):
    # P172: verify only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(QUEUE, name)
    presence.guard('verify')
    user = require_user()
    doc = _decide(name, user)
    reason = str(reason or '').strip()
    if not reason:
        frappe.throw('Say why this capture is rejected.')
    doc.state, doc.remarks = 'Rejected', reason[:2000]
    doc.resolved_by, doc.resolved_at = user, now_datetime()
    if not doc.get('suggested_employee'):
        doc.suggested_employee = suggestion(doc)  # kept on the record the exception names
    _save(doc)
    # The supervisor marks the worker again, under the hand-marking rules (owner, 1 December 2026).
    service.notify(doc.captured_by, 'A face capture was rejected: mark the worker again', doc)
    from erpnext_drive_integrations.custom_hr import attendance_exception
    out = _summary(doc)
    out['exception'] = attendance_exception.open_for_capture(doc, user)  # P156, in the rejection's transaction
    return out


def purge_rejected():
    """Daily: rejected captures lose their photograph after RETENTION_DAYS days; the record and the reason stay."""
    cutoff = add_days(now_datetime(), -cint(RETENTION_DAYS))
    for name in frappe.get_all(QUEUE, filters={'state': 'Rejected', 'resolved_at': ['<', cutoff],
                                              'photo': ['is', 'set']}, pluck='name', limit=500):
        doc = frappe.get_doc(QUEUE, name)
        _drop_photo(doc)
        _save(doc)
    remove_orphans()


def remove_orphans(older_than_hours=24):
    """Daily, with the purge: a stored photograph no capture names (a worker stopped between writing it and its
    commit, so no rollback removed it) is deleted once it is a day old (a newer one may belong to a running save)."""
    folder = frappe.get_site_path(*PHOTO_FOLDER)
    if not os.path.isdir(folder):
        return 0
    cutoff = now_datetime().timestamp() - older_than_hours * 3600
    removed = 0
    for key in os.listdir(folder):
        path = photo_path(key)
        if path and os.path.getmtime(path) < cutoff and not frappe.db.exists(QUEUE, {'photo': key}):
            _remove_stored(key)
            removed += 1
    return removed


# ---------- the photo for the project manager (P217, S10; owner's answers O10, O11 on #225) ----------

PHOTO_SEEN = 'p217:queue-photo-seen'
PHOTO_COMMENT = 'Photo opened on the key phone by '


def approve_on_phone():
    """S1's `face_approve_on_phone`. Before S1 is on this site (no such setting), approving stays off."""
    from erpnext_drive_integrations.custom_hr import app_settings, presence
    return 'face_approve_on_phone' in app_settings.BY_KEY and presence.setting('face_approve_on_phone') == 'yes'


def _seen_key(name, user):
    return f'{PHOTO_SEEN}:{name}:{hashlib.sha256(str(user).encode()).hexdigest()[:24]}'


def photo_seen(name, user):
    """Whether this person opened this capture's photo: the mark set at the view, or the view's comment (written by a
    job, so it also holds after the cache was emptied)."""
    if frappe.cache().get_value(_seen_key(name, user)):
        return True
    return bool(frappe.db.exists('Comment', {'reference_doctype': QUEUE, 'reference_name': name,
                                             'comment_type': 'Info', 'comment_email': user,
                                             'content': PHOTO_COMMENT + user}))


def photo(name):
    """The capture's photo, streamed (never a file address, never a signed link: O11) to the one who decides it: on
    the key phone (`phone_only`), while approving on the phone is on (`approve_off`), the site's project manager, not
    the one who took it, and only while it waits (`not_allowed`, the same for a capture that does not exist);
    `no_photo` when its copy is gone. Each view is marked (resolve's `photo_not_seen`) and written as a comment on the
    capture and in the Access Log, by a job (a GET does not commit)."""
    from erpnext_drive_integrations.custom_hr import admin_tools, teams
    user = require_user()
    admin_tools.require_phone()
    if not approve_on_phone():
        face_service.refuse('Approving a face capture is switched off. Reject it with a reason; the supervisor marks '
                            'the worker again.', 'approve_off', frappe.PermissionError)
    doc = frappe.get_doc(QUEUE, name) if isinstance(name, str) and frappe.db.exists(QUEUE, name) else None
    if (doc is None or doc.state != 'Needs review' or doc.captured_by == user
            or not teams.is_project_manager(doc.site, user)):
        face_service.refuse('You cannot open this photo.', 'not_allowed', frappe.PermissionError)
    content = photo_content(doc)
    if not content:
        face_service.refuse('This capture has no photo any more.', 'no_photo', frappe.DoesNotExistError)
    kind = image_type(content)
    if not kind:
        face_service.refuse('This capture\'s photo cannot be shown.', 'no_photo', frappe.DoesNotExistError)
    frappe.cache().set_value(_seen_key(doc.name, user), 1, expires_in_sec=int(RETENTION_DAYS) * 86400)
    frappe.enqueue('erpnext_drive_integrations.custom_hr.face_queue.record_photo_view', queue='short',
                   enqueue_after_commit=False, name=doc.name, viewer=user)
    from werkzeug.wrappers import Response
    response = Response(content, status=200, mimetype=kind)
    response.headers['Content-Disposition'] = f'inline; filename="{doc.name}.{kind.rsplit("/", 1)[1]}"'
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Pragma'] = 'no-cache'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


def image_type(content):
    """The photo's type by its first bytes (S9): JPEG, PNG or WebP; None for anything else."""
    head = bytes(content[:12]) if content else b''
    if head.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return 'image/webp'
    return None


def file_permission(doc, ptype=None, user=None):
    """The `has_permission` hook of File (B2): a queued capture's photo is never opened as a file, by anyone
    (Frappe's built-in Administrator account aside, which no hook can stop); `face_queue_photo` streams it to its
    project manager. Every other file: True, which only means "not refused here": Frappe 16 takes any falsy answer of
    a has_permission hook, None included, as a refusal (permissions.has_controller_permissions), and a hook can never
    grant what the roles, shares and File's own check do not."""
    attached = doc.get('attached_to_doctype') if isinstance(doc, dict) else getattr(doc, 'attached_to_doctype', None)
    return attached != QUEUE


def record_photo_view(name, viewer):
    """The job of a photo view: a comment on the capture (who opened it) and the Access Log."""
    frappe.get_doc({'doctype': 'Comment', 'comment_type': 'Info', 'reference_doctype': QUEUE, 'reference_name': name,
                    'comment_email': viewer, 'content': PHOTO_COMMENT + viewer}).insert(ignore_permissions=True)
    from frappe.core.doctype.access_log.access_log import make_access_log
    make_access_log(doctype=QUEUE, document=name, method='face_queue_photo', file_type='jpg')
