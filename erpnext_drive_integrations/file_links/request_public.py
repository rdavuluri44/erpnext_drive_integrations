"""The upload page's open calls (P397): no sign-in, POST only, each named in the proxy's route file
(`deployment/config/proxy/cloud-native-clients.yaml`). The page `www/file_request` calls them with the secret from the
address's fragment, in the body, so it is in no request line and no log.

A refusal is an ordinary answer `{ok: false, code}`, never an error: the trail's row and the count of wrong codes are
saved with it. The codes: `request_rules.REFUSALS`. A request that has ended names our person to whoever holds its
link, as our mail to them did; a wrong link gets no name.
"""
import frappe

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.file_links import file_requests, request_rules as asks


@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
def open_link(token=None):
    """Mails a one-time code to the address the request went to: {ok: true}."""
    return file_requests.open_link(token)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
def confirm(token=None, code=None):
    """{ok: true, ticket, person, max_mb, part_bytes} for the right code."""
    return file_requests.confirm(token, code)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
def part(token=None, ticket=None, offset=None):
    """One piece of the file, as the part `piece` of a multipart request: {ok: true, have}."""
    files = getattr(getattr(frappe, 'request', None), 'files', None)
    piece = files.get('piece') if files else None
    # One byte more than allowed is enough to refuse it (`part_problem`).
    content = piece.stream.read(asks.PART_BYTES + 1) if piece else b''
    return file_requests.part(token, ticket, offset, content)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
def finish(token=None, ticket=None, name=None, size=None):
    """The whole file has been sent: {ok: true} when it is taken."""
    return file_requests.finish(token, ticket, name, size)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
def decline(token=None, ticket=None):
    """The sender's "I will not send it", after the right code: the request ends. {ok: true, person}."""
    return file_requests.decline(token, ticket)
