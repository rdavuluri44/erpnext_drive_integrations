"""The clients' calls of "Report error" (docs/guides/report-error.md). Written with AI assistance (Claude)."""
import json

import frappe
from frappe.rate_limiter import rate_limit

from erpnext_drive_integrations.error_reports import rules, service

STATUS = {'not_known': 403, 'off': 404, 'id_taken': 409, 'too_big': 413, 'too_many': 429, 'not_available': 503}


def _body(*fields):
    request = frappe.request
    if (request.content_length or 0) > rules.BODY_MOST:
        raise rules.Refused('too_big')
    raw = request.get_data()
    if len(raw) > rules.BODY_MOST:
        raise rules.Refused('too_big')
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        raise rules.Refused('bad_request') from None
    if not isinstance(body, dict) or not set(body) <= {*fields, 'ticket'}:
        raise rules.Refused('bad_request')
    return body


def _answer(work):
    try:
        return work()
    except rules.Refused as error:
        frappe.local.response['http_status_code'] = STATUS.get(error.code, 400)
        return {'ok': False, 'code': error.code, **({'wait_s': error.wait_s} if error.wait_s else {})}


@frappe.whitelist(allow_guest=True, methods=['GET'])
@rate_limit(limit=120, seconds=60)
def offer():
    """What a client may offer. `sms`: a report without a sign-in, by an SMS; no site can take one yet."""
    return {'ok': True, 'on': service.on(), 'sms': False}


@frappe.whitelist(allow_guest=True, methods=['POST'])
@rate_limit(limit=120, seconds=60)
def open():     # the contract's name for it
    """A report opens a case, or joins one. The proof is the person's session or a thin client's ticket."""
    def work():
        body = _body('report')
        return service.receive(body.get('report'), body.get('ticket'))
    return _answer(work)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@rate_limit(limit=120, seconds=60)
def attach():
    """The picture or the log of a report that came before."""
    def work():
        body = _body('id', 'part', 'sha256', 'data', 'client', 'name')
        return service.attach(body.get('id'), body.get('part'), body.get('sha256'), body.get('data'), body.get('client'), body.get('name'), body.get('ticket'))
    return _answer(work)
