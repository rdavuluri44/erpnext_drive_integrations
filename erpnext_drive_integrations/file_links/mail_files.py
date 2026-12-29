"""The calls of the webmail and the phone app for files in a mail (P182; `mail_sending.py`). The contract for both is section 7 of
docs/guides/files-and-links.md: a change is made there first."""
import frappe

from erpnext_drive_integrations.file_links import mail_sending, request_rules as asks, service


@frappe.whitelist(methods=['GET'])
def limits():
    """{on: false} while this person cannot send files in a mail, else {on: true, file_mb, files, recipients, refused_types,
    picture_kb}; the app has the same in its start answer."""
    return service.again(mail_sending.current_limits)


@frappe.whitelist(methods=['POST'])
def start(name=None, size=None, request_id=None):
    """A file from the person's computer or phone: {file, part_bytes, received}. Refusals: name_invalid, type_refused, file_empty,
    file_too_large, rate_limited, and the common ones (not_available, not_signed_in, not_allowed, request_id_needed)."""
    return service.again(lambda: mail_sending.start(name, size, request_id))


@frappe.whitelist(methods=['POST'])
def part(file=None, start=None):
    """One piece of it, from byte `start`, as the part `part` of a multipart request: {file, received}. Refusals: file_not_found,
    part_invalid (with `received`), rate_limited."""
    files = getattr(getattr(frappe, 'request', None), 'files', None)
    piece = files.get('part') if files else None
    # One byte more than allowed is enough to refuse it.
    content = piece.stream.read(asks.PART_BYTES + 1) if piece else b''
    return service.again(lambda: mail_sending.part(file, start, content))


@frappe.whitelist(methods=['GET'])
def state(file=None):
    """{file, name, size, received, ready}. Refusal: file_not_found."""
    return service.again(lambda: mail_sending.state(file))


@frappe.whitelist(methods=['POST'])
def finish(file=None, sha256=None):
    """All of it has been sent: {file, name, size, ready, needs_code}. Refusals: file_not_found, part_invalid, file_changed, virus,
    not_ready (try again), drive_unavailable."""
    return service.again(lambda: mail_sending.finish(file, sha256))


@frappe.whitelist(methods=['POST'])
def from_drive(project=None, path=None, attachment=None, space_id=None, request_id=None):
    """A file that is in Drive (its project's or its space's id, and the path there), or an ERP record's: as `finish`. Refusals: path_invalid, no_access, file_not_found, not_found,
    file_too_large, drive_unavailable, rate_limited."""
    return service.again(lambda: mail_sending.from_drive(project, path, attachment, space_id, request_id))


@frappe.whitelist(methods=['POST'])
def remove(file=None):
    """The person took it out of the mail: {code: done}. Refusal: file_not_found."""
    return service.again(lambda: mail_sending.remove(file))


@frappe.whitelist(methods=['POST'])
def prepare(files=None, to=None, cc=None, bcc=None, message_id=None, inside_links=None, request_id=None, **more):
    """Right before the mail is handed over; `from` is the address it is sent from. {reference, header, text, html, hand_overs:
    [{recipients}], hold_seconds}. Refusals: recipients_needed, too_many_recipients, too_many_files, email_invalid,
    message_id_invalid, file_not_found, not_ready and in_archive (each with `files`), no_access, rate_limited."""
    return service.again(lambda: mail_sending.prepare(files, more.get('from'), to, cc, bcc, message_id, inside_links, request_id))


@frappe.whitelist(methods=['GET'])
def sending(reference=None):
    """{state: open or ended, hand_overs: [{recipients, state: open, waiting, sent or not_sent}], can_withdraw, until}. Refusal:
    not_found, also for another person's."""
    return service.again(lambda: mail_sending.sending(reference))


@frappe.whitelist(methods=['POST'])
def outcome(reference=None, result=None, missing=None):
    """`sent`, `not_sent` or `partly` (with `missing`): {code: done}. Refusals: not_found, already_sent."""
    return service.again(lambda: mail_sending.outcome(reference, result, missing))


@frappe.whitelist(methods=['GET'])
def open(file=None):  # noqa: A001 - the name the contract gives it
    """The file as a download, for the person who sent it; or {ok: false, code, message} with file_gone, file_changed,
    file_too_large or drive_unavailable. Refusals: file_not_found, not_ready, rate_limited."""
    from erpnext_drive_integrations.file_links.api import _send
    answer = service.again(lambda: mail_sending.open_file(file))
    return _send(answer) if answer.get('file') else answer
