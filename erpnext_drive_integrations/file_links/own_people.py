"""The link page for our own people who are signed in (P182; owner, 29 December 2026): they need no code and use up neither the
recipient's first browser nor a download. Only the page `www/file_link.html` calls these; they are apart from `api.py`
because the phone app calls that one and compares its number (`custom_hr/contract.py`)."""
import frappe

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.file_links import service
from erpnext_drive_integrations.file_links.api import _send


@frappe.whitelist(methods=['GET'])
@quiet.call
def signed_in():
    """Asked by the link page: whether the visitor is one of our own people, signed in. Answers {colleague, csrf_token};
    the token only for a colleague, for `open_sent`. A guest does not get here."""
    from erpnext_drive_integrations.file_links import kept_files
    colleague = service.feature_on() and kept_files.colleague(frappe.session.user)
    return {'colleague': bool(colleague), 'csrf_token': frappe.sessions.get_csrf_token() if colleague else ''}


@frappe.whitelist(methods=['POST'])
@quiet.call
def open_sent(token=None):
    """An ordinary file behind an outside recipient's link, for one of our own people: the file, or {ok: false, code,
    message} with link_not_found, link_ended, link_revoked, link_locked, code_needed (a file that always asks),
    file_changed, file_gone, file_too_large or drive_unavailable. Refusals: not_available, not_signed_in, no_access,
    rate_limited."""
    answer = service.open_sent(token)
    return _send(answer) if answer.get('file') else answer


def open_file(id, user):  # noqa: A002 - as `kept_files.open_file`
    """For the page `/received-file`: (record with `file_name` and `size`, open file), or (None, code). The opening is recorded."""
    answer = service.open_company(id, user)
    return ({'file_name': answer['name'], 'size': answer['size']}, answer['file']) if answer.get('ok') else (None, answer['code'])


@frappe.whitelist(methods=['GET', 'POST'])
@quiet.call
def received(id=None):
    """The file behind the link for our own people in a mail (`/received-file`), always as a download; the opening is recorded.
    Refusals: not_available, not_signed_in, no_access, rate_limited; or {ok: false, code, message} with link_not_found,
    link_ended, link_revoked, file_changed, file_gone, file_too_large or drive_unavailable."""
    answer = service.open_company(id)
    frappe.db.commit()      # a download is a GET, and Frappe keeps what a GET wrote only when it is told to
    return _send(answer) if answer.get('file') else answer
