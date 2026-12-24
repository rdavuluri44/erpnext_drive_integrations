"""The app's calls: "what waits for me" (read only), and the other approvals (P118). For the signed-in person only."""
import frappe
from frappe import _

from erpnext_drive_integrations.notifications import approvals as approval_calls
from erpnext_drive_integrations.notifications import service


@frappe.whitelist(methods=['GET'])
def waiting():
    """How many decisions wait for the signed-in person, since when the oldest waits and the nearest deadline: in
    total, per kind of thing and per site; and the things themselves (`items`), each with the mark its phone alert
    carried and the Desk link it opens at (`path`), so the app can open the right one and set its list right. The
    app asks `approvals` for what an approval's screen shows. Chat and mail unread counts are not here: the app asks
    those servers. With the send-only token (the locked phone's background check; MD, 18 December 2026) only
    {count, items: [{mark}]}: how many wait and the mark of each, nothing else."""
    from erpnext_drive_integrations.custom_hr import send_token
    user = frappe.session.user
    if user == 'Guest':
        frappe.throw(_('Please sign in again.'), frappe.AuthenticationError)
    answer = service.waiting(user)
    if send_token.in_use():
        return {'count': answer['count'], 'items': [{'mark': item['mark']} for item in answer['items']]}
    return answer


@frappe.whitelist(methods=['GET'])
def approvals(after=None):
    """The other approvals waiting for the signed-in person (payment, purchase, leave, petty cash, store and any
    other business document under a workflow; not attendance or tasks), oldest first, with what each screen shows; at
    most 100 at a time, the next page from `after` (the answer's `next`)."""
    return approval_calls.listing(after)


@frappe.whitelist(methods=['GET'])
def approval(doctype, name):
    """One approval as the signed-in person may see it now, with the actions they may take."""
    return approval_calls.read(doctype, name)


@frappe.whitelist(methods=['POST'])
def approval_decide(doctype, name, action, version=None, state=None, request_id=None):
    """Take one of the workflow's actions on the version and state the person saw, once per request ID. `version`
    and `request_id` are required (refused with `version_needed` and `request_id_needed` without them)."""
    return approval_calls.decide_once(doctype, name, action, version, state, request_id)


@frappe.whitelist(methods=['GET'])
def approval_document(doctype, name):
    """The whole document behind one approval (P238): the fields its printed form shows, its tables with their lines
    and its attachments, numbers as exact decimal text, as the signed-in person may read them."""
    return approval_calls.document(doctype, name)


@frappe.whitelist(methods=['POST'])
def approval_amend(doctype, name, version=None, reason=None, request_id=None):
    """Amend a cancelled document into a new draft, as Frappe's Amend button (P238): on the version the person saw,
    with a reason, once per request ID; signed on the key phone like a decision."""
    return approval_calls.amend_once(doctype, name, version, reason, request_id)
