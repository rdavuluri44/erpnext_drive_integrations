"""The link page's signed-in calls, for the Desk and the phone app (P182; `service.py`, `rules.py`).

- `make`: a link for one recipient to a file in Drive the person may read.
- `mine`: my links.
- `revoke`: withdraw one.
- `record`: its download record.
- `mail_links`: links to one file for the recipients of a mail being written (P17).
- `mail_full_copy`: the record of a full copy sent by mail for a legal reason (P17).

The calls for files attached to ERP records (P20) are in `erp_files.py`.

Files for signed-in people (P181, P73, P74; `inside.py`, `inside_rules.py`):

- `places`, `details`, `fetch`: a project's Drive space in the app (`fetch` also in parts, for a large file) (a folder is listed by the photo store's
  `drive_store.api.files`).
- `chat_link`, `chat_upload`: a file sent in a chat room is kept in Drive and the message keeps a link.
- `chat_file`: that file, for a person who is in the room.
- `file_rule`: which kinds of file Drive does not take (P17).

Every call here is called with the business system's own token, like every other call of the app. The link page's
own open calls (no sign-in) are in `public.py`.
"""
import frappe

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.file_links import inside, service


@frappe.whitelist(methods=['POST'])
@quiet.call
def make(project=None, path=None, for_whom=None, recipient_email=None, contact=None, days=None, downloads=None,
         needs_code=None, always_latest=None, through=None, request_id=None):
    """Answers {link, state: open, address, valid_until, valid_text, for_whom, recipient_email, file_name, size,
    sha256, downloads_allowed, downloads_used, needs_code, always_latest, ...}. `address` is what the recipient
    opens; `valid_text` is the line that goes under it. Once per request ID; the kept answer never holds the address
    (it is added here, for the maker, while the link is open). `needs_code` is forced on for a sensitive file.
    Refusals: not_available, not_signed_in, not_allowed, rate_limited, no_access, path_invalid, file_not_found,
    file_too_large, drive_unavailable, for_whom_needed, email_invalid, email_needed, contact_not_found,
    days_out_of_range, downloads_out_of_range, request_id_needed, request_id_invalid, request_id_mismatch."""
    from erpnext_drive_integrations.custom_hr import request_log
    service.require_feature()
    service.crash.require_user()
    content = {'project': project, 'path': path, 'for_whom': for_whom, 'recipient_email': recipient_email,
               'contact': contact, 'days': days, 'downloads': downloads, 'needs_code': needs_code,
               'always_latest': always_latest, 'through': through}
    return service.with_address(request_log.once('file_link_make', request_id, lambda: service.make(
        request_id=request_id, **content), content={key: str(value) for key, value in content.items()
                                                    if value is not None}))


@frappe.whitelist(methods=['GET'])
@quiet.call
def mine(start=0):
    """Answers {links: [as `make`], more}: the signed-in person's links, newest first, 30 at a time; an open link
    carries its `address`. Refusals: not_available, not_signed_in."""
    return service.mine(start)


@frappe.whitelist(methods=['POST'])
@quiet.call
def revoke(link=None, request_id=None):
    """Answers {code: done, link, state: revoked}. Its maker or the admin. Once per request ID. Refusals:
    not_available, not_signed_in, not_found, not_open, request_id_needed, request_id_invalid,
    request_id_mismatch."""
    from erpnext_drive_integrations.custom_hr import request_log
    service.require_feature()
    service.crash.require_user()
    return request_log.once('file_link_revoke', request_id, lambda: service.revoke(link),
                            content={'link': str(link or '')})


@frappe.whitelist(methods=['GET'])
@quiet.call
def record(link=None, start=0):
    """Answers {link: as `make` without the address, events: [{kind: Look | Code sent | Wrong code | Download |
    Refused, at, address, user_agent, code: Right | Wrong | Not asked, outcome: ok or a refusal code, sha256,
    size}], more}: the download record, oldest first, 200 at a time. Its maker or the admin. Refusals:
    not_available, not_signed_in, not_found."""
    return service.record(link, start)


# ---------- files for signed-in people (P181, P73, P74) ----------

@frappe.whitelist(methods=['GET'])
@quiet.call
def places():
    """Answers {projects: [{project, label, has_files, folders: [the folders of my own sites]}]}: the projects
    whose Drive space I may open through the business system. A folder is listed with
    `drive_store.api.files(project, path)`. Refusals: not_available, not_signed_in."""
    return inside.places()


@frappe.whitelist(methods=['GET'])
@quiet.call
def details(project=None, path=None):
    """Answers {project, path, name, size, modified, type, version, image, sensitive, too_large, part_bytes,
    too_large_for_parts} for one file in one of my own site folders. `version` changes when the file does;
    `too_large` says `fetch` will refuse the whole file, `too_large_for_parts` that it refuses its parts too;
    `part_bytes` is the length of one part. Refusals: not_available, not_signed_in, no_access, path_invalid,
    file_not_found, drive_unavailable."""
    return inside.details(project, path)


@frappe.whitelist(methods=['GET'])
@quiet.call
def fetch(project=None, path=None, start=None, version=None):
    """The file itself, as a download (`application/octet-stream`, with `X-File-SHA256`). With `start` (a byte
    offset) and `version` (as `details` answered it), one part of it instead, for a large file over a weak signal:
    bytes `start` to the end of the part (`part_bytes` long, shorter at the file's end), with `X-Part-Start`,
    `X-Part-SHA256` (the part's), `X-File-Size`, `X-File-Version` and `X-File-Checksum` (Drive's own checksums of the
    whole file, for example `SHA1:... MD5:... ADLER32:...`); the next part starts at `start` + `Content-Length`.
    Refusals: those of `details`, rate_limited, file_too_large, log_unavailable; with `start`: part_invalid,
    file_changed."""
    if start is None:
        return _send(inside.fetch(project, path))
    answer = inside.fetch_part(project, path, start, version)
    try:
        response = _send(answer, 'X-Part-SHA256')
        headers = getattr(response, 'headers', None)
        if headers is not None:
            for name, value in (('X-Part-Start', answer['start']), ('X-File-Size', answer['total']),
                                ('X-File-Version', answer['version']), ('X-File-Checksum', answer['checksum'])):
                headers[name] = str(value)
    except BaseException:
        answer['file'].close()   # no answer will close the temporary file
        raise
    return response


@frappe.whitelist(methods=['POST'])
@quiet.call
def chat_link(room=None, project=None, path=None, always_latest=None, request_id=None, people=None):
    """A file of a project's Drive space, sent in a chat room I am in. Answers {link, state: open, inside: true,
    room, room_name, file_name, size, sha256, type, image, valid_until, valid_text, always_latest, address,
    message}. `message` is the content to post in the room; `address` opens the file for a signed-in person who is
    in the room. Once per request ID. Refusals: not_available, not_signed_in, rate_limited, room_invalid,
    chat_unavailable, no_chat_name, room_unknown, not_a_member, no_access, path_invalid, file_not_found,
    file_too_large, drive_unavailable, request_id_needed, request_id_invalid, request_id_mismatch."""
    _forget('room', 'people', 'project', 'path')
    from erpnext_drive_integrations.custom_hr import request_log
    service.require_feature()
    service.crash.require_user()
    content = {'room': room, 'project': project, 'path': path, 'always_latest': always_latest, 'people': people}
    return inside.sent(request_log.once('file_link_chat_link', request_id, lambda: inside.chat_link(
        request_id=request_id, **content), content={k: str(v) for k, v in content.items() if v is not None}))


@frappe.whitelist(methods=['POST'])
@quiet.call
def chat_upload(room=None, name=None, always_latest=None, request_id=None, people=None):
    """A file from the phone, sent in a chat room I am in: a multipart request with the file in the part `file`.
    It is kept in the room's folder in Drive and answered as `chat_link`. Once per request ID (the same ID with
    another file is refused). Refusals: those of `chat_link` without the file's own, and file_needed, file_empty,
    file_too_large, name_invalid, type_refused, file_locked, file_macros, infected, not_scanned. `people` (a JSON list of chat names, empty for a chat I am alone in) names
    who may open the file in a chat the business system is not in, those with an active account; it counts for nothing in a room it is in."""
    _forget('room', 'people', 'name')
    from erpnext_drive_integrations.custom_hr import request_log
    service.require_feature()
    service.crash.require_user()
    taken = inside.take_upload(_upload(), service.settings()['chat_upload_mb'])
    try:
        content = {'room': str(room or ''), 'name': str(name or ''), 'sha256': taken[1], 'size': str(taken[2]),
                   'always_latest': str(always_latest or '')}
        if people:
            content['people'] = str(people)
        return inside.sent(request_log.once('file_link_chat_upload', request_id, lambda: inside.chat_upload(
            room=room, name=name, always_latest=always_latest, request_id=request_id, taken=taken, people=people),
            content=content))
    finally:
        taken[0].close()


@frappe.whitelist(methods=['GET'])
@quiet.call
def file_rule():
    """Answers {refused: [kinds], more: [endings that count as programs too]} for Drive, from the page File Rule. Drive's own page asks it through
    the Desk before an upload starts. Refusals: not_signed_in."""
    from erpnext_drive_integrations.file_links import rule_table
    service.crash.require_user()
    values = rule_table.settings()
    return {'refused': sorted(rule_table.refused('drive', values)), 'more': rule_table.more(values)}


@frappe.whitelist(methods=['GET'])
@quiet.call
def chat_file(link=None, preview=None):
    """A file sent in chat, for a person who is in its room now: the file as a download, or with `preview=1` a
    small picture (pictures only). Refusals: not_available, not_signed_in, rate_limited, not_found,
    chat_unavailable, no_chat_name, room_unknown, not_a_member, not_an_image, no_picture, drive_unavailable (preview); and,
    as an ordinary answer {ok: false, code, message} that stays on record: link_ended, link_revoked, file_changed,
    file_gone, file_too_large, drive_unavailable."""
    answer = inside.chat_file(link, preview)
    if 'preview' in answer:
        frappe.local.response.update({'type': 'binary', 'filename': answer['name'], 'filecontent': answer['preview'],
                                      'display_content_as': 'inline'})
        return None
    return _send(answer) if answer.get('file') else answer


def _forget(*names):
    """What a chat file is, its chat and its people never reach a log: they are taken out of the request before anything else runs.
    Frappe writes a request's values into its Error Log, which no rollback empties."""
    form = getattr(frappe.local, 'form_dict', None)
    if isinstance(form, dict):
        for name in names:
            form.pop(name, None)


def _upload():
    """The uploaded part `file` of a multipart request, or None."""
    files = getattr(getattr(frappe, 'request', None), 'files', None)
    return files.get('file') if files else None


def _send(answer, digest_header='X-File-SHA256'):
    """A file as the answer: always a download, never shown on this site's address (`public._file_response`)."""
    from erpnext_drive_integrations.file_links import public
    response = public._file_response(answer['file'], answer['name'], answer['size'])
    headers = getattr(response, 'headers', None)
    if headers is not None:
        headers[digest_header] = answer['sha256']
    return response


@frappe.whitelist(methods=['POST'])
@quiet.call
def mail_links(project=None, path=None, attachment=None, to=None, cc=None, bcc=None, days=None, downloads=None,
               needs_code=None, request_id=None):
    """For a mail being written: one Drive file as links for that mail's recipients. The file is named by `project`
    and `path` (a file in one of the person's own site folders of the project's Drive space) or by `attachment` (a
    Drive-kept file of an ERP record the person may read). `to`, `cc` and `bcc` are lists or comma-separated text.
    Answers {links: [{link, address, valid_text, valid_until, file_name, size, needs_code, for: [addresses]}],
    text, html}: `text` and `html` are the lines to put into the mail (each file, its address and the validity
    line). An ordinary file gets one link for all recipients; a sensitive file (or `needs_code`) one link for each
    recipient, and none for a hidden (Bcc) one. Once per request ID; the kept answer never holds an address.
    Refusals: those of `make`, and recipients_needed, too_many_recipients, sensitive_bcc, not_found."""
    from erpnext_drive_integrations.custom_hr import request_log
    from erpnext_drive_integrations.file_links import mail_links as mail
    service.require_feature()
    service.crash.require_user()
    content = {'project': project, 'path': path, 'attachment': attachment, 'to': to, 'cc': cc, 'bcc': bcc,
               'days': days, 'downloads': downloads, 'needs_code': needs_code}
    return mail.shown(request_log.once('file_link_mail', request_id, lambda: mail.for_mail(
        request_id=request_id, **content), content={key: str(value) for key, value in content.items()
                                                    if value is not None}))


@frappe.whitelist(methods=['POST'])
@quiet.call
def mail_full_copy(project=None, path=None, attachment=None, to=None, cc=None, bcc=None, reason=None, note=None,
                   request_id=None):
    """Before a full copy of a file is attached to a mail instead of a link: checks that it is allowed (every
    recipient outside the company, a reason from the admin's list, a note) and writes the Full Copy Record.
    Answers {code: recorded, record, file_name, size, sha256, reason}. Once per request ID. Refusals:
    not_available, not_signed_in, no_access, path_invalid, file_not_found, not_found, file_too_large,
    drive_unavailable, email_invalid, recipients_needed, legal_copy_not_set_up, legal_reason_needed,
    legal_note_needed, legal_copy_inside, request_id_needed, request_id_invalid, request_id_mismatch."""
    from erpnext_drive_integrations.custom_hr import request_log
    from erpnext_drive_integrations.file_links import mail_links as mail
    service.require_feature()
    service.crash.require_user()
    content = {'project': project, 'path': path, 'attachment': attachment, 'to': to, 'cc': cc, 'bcc': bcc,
               'reason': reason, 'note': note}
    return request_log.once('file_link_full_copy', request_id, lambda: mail.for_full_copy(
        request_id=request_id, **content), content={key: str(value) for key, value in content.items()
                                                    if value is not None})
