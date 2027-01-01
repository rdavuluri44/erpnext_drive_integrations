"""The calls of the webmail and the phone app for files in a mail (P182; `mail_sending.py`). The contract for both is section 7 of
docs/guides/files-and-links.md: a change is made there first."""
import frappe

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.file_links import inside_mail, mail_links, mail_sending, request_rules as asks, service


@frappe.whitelist(methods=['GET'])
@quiet.call
def limits():
    """{on: false} while this person cannot send files in a mail, else {on: true, file_mb, files, recipients, refused_types,
    picture_kb}; the app has the same in its start answer."""
    return service.again(mail_sending.current_limits)


@frappe.whitelist(methods=['POST'])
@quiet.call
def start(name=None, size=None, request_id=None):
    """A file from the person's computer or phone: {file, part_bytes, received}. Refusals: name_invalid, type_refused, file_empty,
    file_too_large, rate_limited, and the common ones (not_available, not_signed_in, not_allowed, request_id_needed)."""
    return service.again(lambda: mail_sending.start(name, size, request_id))


@frappe.whitelist(methods=['POST'])
@quiet.call
def part(file=None, start=None):
    """One piece of it, from byte `start`, as the part `part` of a multipart request: {file, received}. Refusals: file_not_found,
    part_invalid (with `received`), rate_limited."""
    files = getattr(getattr(frappe, 'request', None), 'files', None)
    piece = files.get('part') if files else None
    # One byte more than allowed is enough to refuse it.
    content = piece.stream.read(asks.PART_BYTES + 1) if piece else b''
    return service.again(lambda: mail_sending.part(file, start, content))


@frappe.whitelist(methods=['GET'])
@quiet.call
def state(file=None):
    """{file, name, size, received, ready}. Refusal: file_not_found."""
    return service.again(lambda: mail_sending.state(file))


@frappe.whitelist(methods=['POST'])
@quiet.call
def finish(file=None, sha256=None):
    """All of it has been sent: {file, name, size, ready, needs_code}. Refusals: file_not_found, part_invalid, file_changed, virus,
    file_uncheckable, not_ready (try again), drive_unavailable."""
    return service.again(lambda: mail_sending.finish(file, sha256))


@frappe.whitelist(methods=['POST'])
@quiet.call
def from_drive(project=None, path=None, attachment=None, space_id=None, request_id=None):
    """A file that is in Drive (its project's or its space's id, and the path there), or an ERP record's: as `finish`. Refusals: path_invalid, no_access, file_not_found, not_found,
    file_too_large, drive_unavailable, rate_limited."""
    return service.again(lambda: mail_sending.from_drive(project, path, attachment, space_id, request_id))


@frappe.whitelist(methods=['POST'])
@quiet.call
def remove(file=None):
    """The person took it out of the mail: {code: done}. Refusal: file_not_found."""
    return service.again(lambda: mail_sending.remove(file))


@frappe.whitelist(methods=['POST'])
@quiet.call
def prepare(files=None, to=None, cc=None, bcc=None, message_id=None, inside_links=None, hold_for=None, request_id=None, **more):
    """Right before the mail is handed over; `from` is the address it is sent from, `hold_for` the seconds until a mail that is
    sent later leaves. {reference, header, text, html, hand_overs:
    [{recipients}], hold_seconds}. Refusals: recipients_needed, too_many_recipients, too_many_files, email_invalid,
    message_id_invalid, send_later_invalid, file_not_found, not_ready, in_archive and no_access (each with `files`), rate_limited."""
    return service.again(lambda: mail_sending.prepare(files, more.get('from'), to, cc, bcc, message_id, inside_links, hold_for, request_id))


@frappe.whitelist(methods=['POST'])
@quiet.call
def check_inside(to=None, cc=None, bcc=None, **more):
    """Before a new mail is sent (not an answer, not a forward); `from` may be sent along and changes nothing. {verdict: allowed, warn or
    refused, message, chat_name: the one colleague's name in Chat, or null}. Refusals: the common ones."""
    seen, hidden = mail_links.recipients(to, cc, bcc)
    return inside_mail.check(seen + hidden)


@frappe.whitelist(methods=['POST'])
@quiet.call
def sending(reference=None):
    """{state: open or ended, hand_overs: [{recipients, state: open, waiting, sent or not_sent}], can_withdraw, hold_left (seconds), until}.
    Refusal: not_found, also for another person's. A POST: the reference is a secret and stands in no address."""
    return service.again(lambda: mail_sending.sending(reference))


@frappe.whitelist(methods=['POST'])
@quiet.call
def outcome(reference=None, result=None, missing=None):
    """`sent`, `not_sent` or `partly` (with `missing`): {code: done}. Refusals: not_found, already_sent."""
    return service.again(lambda: mail_sending.outcome(reference, result, missing))


@frappe.whitelist(methods=['GET'])
@quiet.call
def open(file=None):  # noqa: A001 - the name the contract gives it
    """The file as a download, for the person who sent it; or {ok: false, code, message} (403, 404 or 503) with
    file_gone, file_changed, file_too_large or drive_unavailable. Refusals: file_not_found, not_ready, rate_limited."""
    return _file(service.again(lambda: mail_sending.open_file(file)))


@frappe.whitelist(methods=['POST'])
@quiet.call
def received(id=None):  # noqa: A002 - the name the contract gives it
    """The file behind an address `/received-file?id=...` in a mail, for the webmail and the phone app: one that a colleague sent, or one that
    came in by mail. The opening is recorded. Refusals as `open`, and link_not_found, link_ended, link_revoked, no_access, in_archive."""
    return _file(service.again(lambda: mail_sending.received(id)))


def _file(answer):
    """The file with `X-File-SHA256`, or the refusal as JSON with a status of its own: never a 200 that could pass for a file."""
    from erpnext_drive_integrations.file_links.api import _send
    if answer.get('file'):
        return _send(answer)
    frappe.local.response['http_status_code'] = {'no_access': 403, 'drive_unavailable': 503, 'mailbox_unknown': 503}.get(answer['code'], 404)
    return answer
