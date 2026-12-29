"""A document mailed from the ERP carries links, not copies (P17, P20; owner, 4 December 2026: "Emails the ERP sends
follow the same rule").

`make` stands in front of Frappe's own call for a mail written in the Desk
(`frappe.core.doctype.communication.email.make`; FRAPPE-39). It changes what the call is given and then calls
Frappe's own function, which does everything else as before:

* an attachment that is kept in Drive (the file row of a **Drive Attachment**) is taken off the mail and goes as a
  link under the mail's text, with its validity line. A sensitive file gets one link for each recipient and asks
  for the one-time code;
* the PDF of the document itself is, by the setting `erp_mail_print_as_link` (on by default), made at once, kept
  in Drive with the record (kind `Sent document`: exactly what was sent) and sent as a link too. With the setting
  off it stays attached, as Frappe does it;
* a file that is still on the ERP's disk stays attached as before: it is not in Drive (P20 moves a record type's
  new attachments there; old ones are not migrated);
* a **full copy** (`legal_copy` with `legal_reason` and `legal_note`) goes only to recipients outside the company
  with a reason from the admin's list; then the Drive-kept files are attached in full and the **Full Copy Record**
  is written.

The person's permission to mail the record is checked here first (the same check Frappe makes), before anything is
stored or linked. Off unless `cloud_features.file_links` and `cloud_features.erp_mail_links` are both true: then
the call is Frappe's own, unchanged.

The mail's text is kept by Frappe (the Communication on the record and the mail queue), and with it the links'
addresses; whoever may read the record may read them, as they may read its attachments.

**Refusal codes** (besides `mail_links`'s and `service.make`'s): `not_signed_in`, `no_access`, `not_found`,
`file_not_found`, `file_changed`, `drive_unavailable`, `too_many_files`.
"""
import json

import frappe
from frappe.utils import cint

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.file_links import erp_files, mail_links, mail_rules, rules, service
from erpnext_drive_integrations.phone_app import crash

UPSTREAM = 'frappe.core.doctype.communication.email.make'
PRINT_NOTE = "the document's own PDF (made when the mail is sent)"


def on():
    """The switch `erp_mail_links` in cloud_features, with the link page's own: both off unless set to true."""
    return service.feature_on() and (frappe.conf.get('cloud_features') or {}).get('erp_mail_links') is True


@frappe.whitelist()
@quiet.call(keep=True)
def make(legal_copy=None, legal_reason=None, legal_note=None, **kwargs):
    """Frappe's `make` for a mail from the Desk, with Drive-kept attachments turned into links first. Takes and
    answers what Frappe's call does; `legal_copy`, `legal_reason` and `legal_note` ask for a full copy."""
    kwargs.pop('cmd', None)
    if on() and cint(kwargs.get('send_email')):
        kwargs = prepare(kwargs, legal_copy, legal_reason, legal_note)
    return frappe.get_attr(UPSTREAM)(**kwargs)


def _list(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = []
    return list(value) if isinstance(value, (list, tuple)) else []


def _pointer(entry):
    """The pointer behind one attachment of the mail (a file row's name, or a dict naming one), or None."""
    row = entry if isinstance(entry, str) else (entry.get('fid') if isinstance(entry, dict) else None)
    url = frappe.db.get_value('File', row, 'file_url') if row else None
    if not url and isinstance(entry, dict):
        url = entry.get('file_url')
    return mail_rules.pointer_of(url)


def prepare(kwargs, legal_copy=None, legal_reason=None, legal_note=None):
    """What Frappe's `make` is given instead: no Drive-kept file among the attachments; links under the text."""
    kwargs = dict(kwargs)
    user = crash.require_user()
    doctype, name = kwargs.get('doctype'), kwargs.get('name')
    reference = (doctype, name) if doctype and name else None
    kept, pointers = [], []
    for entry in _list(kwargs.get('attachments')):
        pointer = _pointer(entry)
        if pointer:
            pointers.append(pointer)
        else:
            kept.append(entry)
    legal = rules.flag(legal_copy) is True
    values = service.settings()
    wants_print = bool(reference and (kwargs.get('print_format') or kwargs.get('print_html')))
    print_link = wants_print and values['erp_mail_print_as_link'] == 1 and not legal
    if not pointers and not print_link and not (legal and wants_print):
        return kwargs
    # Frappe's own check, made here before anything is stored or linked.
    if reference and not erp_files.may(doctype, name, 'email'):
        erp_files.refuse('no_access', frappe.PermissionError, 'You may not mail this record.')
    seen, hidden = mail_links.recipients(kwargs.get('recipients'), kwargs.get('cc'), kwargs.get('bcc'))
    rows = [erp_files.readable(user, pointer) for pointer in pointers]
    if len(rows) + (1 if print_link else 0) > values['mail_files_max']:
        erp_files.refuse('too_many_files')
    if legal:
        files = [(row.get('file_name'), row.get('size'), row.get('sha256')) for row in rows]
        if wants_print:
            files.append((PRINT_NOTE, 0, '-'))
        mail_links.full_copy(user, mail_rules.THROUGH_ERP, seen + hidden, legal_reason, legal_note, files, reference,
                             values)
        kwargs['attachments'] = kept + [{'fname': row.get('file_name'), 'fcontent': erp_files.content(row)}
                                        for row in rows]
        return kwargs
    if print_link:
        made = frappe.attach_print(doctype, name, print_format=kwargs.get('print_format') or None,
                                   html=kwargs.get('print_html') or None, lang=kwargs.get('print_language') or None,
                                   print_letterhead=bool(cint(kwargs.get('print_letterhead', 1))),
                                   letterhead=kwargs.get('letterhead') or None,
                                   style=kwargs.get('print_style') or None)
        rows.append(erp_files.store(user, doctype, name, made['fname'], made['fcontent'], mail_rules.SENT_DOCUMENT,
                                    values, file_row=False))
        kwargs['print_format'] = kwargs['print_html'] = None
    carried = []
    for row in rows:
        carried.extend(mail_links.items(mail_links.links(
            erp_files.as_file(row), seen, hidden, mail_rules.THROUGH_ERP, values, any_role=True,
            reference=reference or (row.get('reference_doctype'), row.get('reference_name')))))
    kwargs['content'] = (kwargs.get('content') or '') + mail_rules.links_html(carried)
    kwargs['attachments'] = kept
    return kwargs
