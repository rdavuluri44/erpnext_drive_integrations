"""A mail a person writes in the Desk (P17, P20, P182; owner, 4 and 29 December 2026): what is checked while they are still there.

`make` stands in front of Frappe's own call (`frappe.core.doctype.communication.email.make`; FRAPPE-39) and then calls it. The files themselves
become links in one place for every mail of the ERP, the mail queue (`erp_queue.py`): the document's own PDF, a file kept in Drive and a file
on the ERP's disk alike. Here:

* the person may mail the record, and may read every file they name;
* the mail has no more files and recipients than the settings allow, and the person's links of the day are counted;
* no file is one that nobody can send (`rule_table.py`);
* a payslip goes to nobody but its employee;
* a **full copy** (`legal_copy` with `legal_reason` and `legal_note`) goes only to recipients outside the company with a reason from the
  admin's list. The PDF is made and every file is read now, so that the **Full Copy Record** has the size and SHA-256 of exactly what leaves;
  the mail server lets through nothing else.

Off unless `cloud_features.file_links` and `cloud_features.erp_mail_links` are both true: then the call is Frappe's own, unchanged.

**Refusal codes** (besides `mail_links`'s): `not_signed_in`, `no_access`, `not_found`, `file_not_found`, `file_changed`, `drive_unavailable`,
`too_many_files`, `too_many_recipients`, `type_refused`, `file_locked`, `file_macros`, `rate_limited`, `payslip_other`, `payslip_two_addresses`.
"""
import io
import json

import frappe
from frappe.utils import cint

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.file_links import erp_files, erp_mail_rules, mail_links, mail_rules, rule_table, rules, service
from erpnext_drive_integrations.phone_app import crash, signup

UPSTREAM = 'frappe.core.doctype.communication.email.make'


def on():
    """The switch `erp_mail_links` in cloud_features, with the link page's own: both off unless set to true."""
    return service.feature_on() and (frappe.conf.get('cloud_features') or {}).get('erp_mail_links') is True


@frappe.whitelist()
@quiet.call(keep=True)
def make(legal_copy=None, legal_reason=None, legal_note=None, **kwargs):
    """Frappe's `make` for a mail from the Desk. Takes and answers what Frappe's call does; `legal_copy`, `legal_reason` and `legal_note` ask
    for a full copy."""
    kwargs.pop('cmd', None)
    full = None
    if on() and cint(kwargs.get('send_email')):
        full = check(kwargs, rules.flag(legal_copy) is True, legal_reason, legal_note)
    if full:
        kwargs['send_me_a_copy'] = 0        # a full copy goes to its recorded recipients only
    frappe.flags.erp_full_copy = full
    try:
        return frappe.get_attr(UPSTREAM)(**kwargs)
    finally:
        frappe.flags.erp_full_copy = None


def written(doc, method=None):
    """Communication, after_insert: which one the full copy of this request belongs to, the first about its record."""
    full = frappe.flags.erp_full_copy
    if full and not full.get('communication') and doc.sent_or_received == 'Sent' and (doc.reference_doctype or None, doc.reference_name or None) == full['reference']:
        full['communication'] = doc.name


def full_copy_of(communication):
    """The full copy this mail carries, or None: another mail of the same request (a notification, a rule) goes with links."""
    full = frappe.flags.erp_full_copy
    return full if full and communication and full.get('communication') == communication else None


def _list(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = []
    return list(value) if isinstance(value, (list, tuple)) else []


def _file(entry):
    """The file row an attachment of the mail names, or None: a file that comes with the call itself."""
    name = entry if isinstance(entry, str) else (entry.get('fid') if isinstance(entry, dict) else None)
    if not name:
        return None
    row = frappe.db.get_value('File', name, ['name', 'file_url', 'file_name'], as_dict=True)
    if not row:
        erp_files.refuse('not_found', frappe.DoesNotExistError, 'This file was not found.')
    return row


def check(kwargs, legal=False, legal_reason=None, legal_note=None):
    """Refuses what may not leave. Answers None, or for a full copy {record, recipients, files: [(name, bytes)]} for the queue."""
    user, values = crash.require_user(), service.settings()
    doctype, name = kwargs.get('doctype'), kwargs.get('name')
    reference = (doctype, name) if doctype and name else None
    entries = _list(kwargs.get('attachments'))
    prints = bool(reference and (kwargs.get('print_format') or kwargs.get('print_html')))
    if not entries and not prints:
        return None
    # Frappe's own check, made here before anything is made or written.
    if reference and not erp_files.may(doctype, name, 'email'):
        erp_files.refuse('no_access', frappe.PermissionError, 'You may not mail this record.')
    found = []
    for entry in entries:
        row = _file(entry)
        pointer = row and mail_rules.pointer_of(row.get('file_url'))
        if pointer:
            found.append(('drive', erp_files.readable(user, pointer)))
        elif row:
            if not erp_files.may('File', row.get('name'), 'read'):      # Frappe's own call does not ask
                erp_files.refuse('no_access', frappe.PermissionError, 'You do not have access to this file.')
            found.append(('disk', row))
        elif isinstance(entry, dict) and entry.get('fcontent') is not None:
            found.append(('given', entry))
    number = len(found) + int(prints)
    if number > values['mail_files_max']:
        erp_files.refuse('too_many_files')
    seen, hidden = mail_links.recipients(kwargs.get('recipients'), kwargs.get('cc'), kwargs.get('bcc'))
    everyone = seen + hidden
    if len(everyone) > values['mail_recipients_max']:
        erp_files.refuse('too_many_recipients')
    _payslip(reference if prints else None, found, reference, everyone)
    for one in found:
        _allowed(*one)
    if legal:
        return _full_copy(user, kwargs, reference, prints, found, everyone, legal_reason, legal_note, values)
    for _ in range(number * len(everyone)):
        signup.limited('file-link-erp-mail', user, service.DAY, values['erp_mail_links_per_person_day'])
    return None


def _allowed(kind, row):
    """The table of files nobody can send (`rule_table.py`), for a file the person chose."""
    from erpnext_drive_integrations.file_links import erp_queue
    if kind == 'drive':
        content, _ = erp_files._spool(row)
    else:
        try:
            content = row.get('fcontent') if kind == 'given' else erp_queue.bytes_of(frappe.get_doc('File', row.get('name')))
        except (OSError, frappe.ValidationError):
            return          # not on this server, or gone: the queue says so
        content = io.BytesIO(content.encode() if isinstance(content, str) else content or b'')
    with content:
        rule_table.check('mail', content, str(row.get('file_name') or row.get('fname') or ''))


def _payslip(printed, found, reference, everyone):
    from erpnext_drive_integrations.file_links import erp_queue
    slips = [reference[1]] if reference and reference[0] == erp_mail_rules.SLIP else []
    slips += [row.get('reference_name') for kind, row in found if kind == 'drive' and row.get('reference_doctype') == erp_mail_rules.SLIP]
    for employee in {frappe.db.get_value(erp_mail_rules.SLIP, slip, 'employee') for slip in slips}:
        own = erp_queue.own_addresses(employee) if employee else []
        if any(address not in own for address in everyone):
            code = erp_queue.not_own(employee, everyone) if employee else 'payslip_other'
            service.refuse(erp_mail_rules.FINAL[code], code, frappe.PermissionError)


def _full_copy(user, kwargs, reference, prints, found, everyone, reason, note, values):
    from erpnext_drive_integrations.file_links import erp_queue
    try:        # before a PDF is made for nothing
        mail_rules.full_copy(everyone, reason, note, rules.lines(values['legal_reasons']), mail_rules.domains(values['company_mail_domains']))
    except rules.LinkError as error:
        service.refuse_error(error, frappe.PermissionError if error.code == 'legal_copy_inside' else None)
    files = []
    if prints:
        made = frappe.attach_print(*reference, print_format=kwargs.get('print_format') or None, html=kwargs.get('print_html') or None,
                                   lang=kwargs.get('print_language') or None, print_letterhead=bool(cint(kwargs.get('print_letterhead', 1))),
                                   letterhead=kwargs.get('letterhead') or None, style=kwargs.get('print_style') or None)
        files.append((made['fname'], made['fcontent']))
    for kind, row in found:
        if kind == 'drive':
            files.append((row.get('file_name'), erp_files.content(row)))
        elif kind == 'disk':
            files.append((row.get('file_name'), erp_queue.bytes_of(frappe.get_doc('File', row.get('name')))))
        else:
            files.append((row.get('fname'), row.get('fcontent')))
    files = [(rules.file_name(name), content.encode() if isinstance(content, str) else content) for name, content in files]
    if not all(content for _, content in files):
        erp_files.refuse('file_needed')
    record = mail_links.full_copy(user, mail_rules.THROUGH_ERP, everyone, reason, note,
                                  [(name, len(content), erp_mail_rules.digest(content)) for name, content in files], reference, values)
    return {'record': record, 'recipients': '\n'.join(everyone), 'files': files, 'reference': reference or (None, None)}
