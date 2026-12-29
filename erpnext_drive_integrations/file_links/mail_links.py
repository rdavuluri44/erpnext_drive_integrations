"""A file goes out by mail as a link (P17; owner, 4 December 2026). The rules are in `mail_rules.py`; the links are
the link page's own (`service.make`, P182).

* `for_mail`: for a mail a person is writing (the phone app's mail client, the Desk), a Drive file they may read
  becomes links for that mail's recipients. The answer carries each link's address and the validity line to put
  under it, and the same as ready lines (`text`, `html`).
* `links`: the same for a caller inside this app (`erp_mail.py`: a document mailed from the ERP).
* `for_full_copy` and `full_copy`: the one exception, a full copy to recipients outside the company with a reason
  from the admin's list and a note, written to the **Full Copy Record**.

**One link for whom** (agent default, 5 December 2026): an ordinary file gets one link for the mail's recipients
(they read the same mail, so a link each would show every link to everyone); a sensitive file, or one whose sender
asks for the code, gets one link for each recipient, because the one-time code goes to that recipient's own
address. A hidden (Bcc) recipient gets no link to a sensitive file. A link for exactly one recipient knows their address,
so the first browser's rule applies to it (`rules.asks_code`); a link shared by several cannot, and stays as it was. The
mails of the webmail and the phone app carry a link for each recipient (docs/guides/files-and-links.md, section 7).

Each link keeps what it was sent through (`Mail` or `ERP mail`), its recipients and, for the ERP, the record it was
sent with.

**Refusal codes** (besides `service.make`'s): `recipients_needed`, `too_many_recipients`, `too_many_files`,
`sensitive_bcc`, `email_invalid`, `legal_copy_not_set_up`, `legal_reason_needed`, `legal_note_needed`,
`legal_copy_inside`.
"""
import json

import frappe
from frappe.utils import now_datetime

from erpnext_drive_integrations.file_links import erp_files, mail_rules, rules, service
from erpnext_drive_integrations.phone_app import crash


def _addresses(*values):
    """Recipients as a caller sends them: a list, a JSON list as text, or one text with commas."""
    read = []
    for value in values:
        if isinstance(value, str) and value.strip().startswith('['):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        read.append(value)
    try:
        return mail_rules.addresses(*read)
    except rules.LinkError as error:
        service.refuse_error(error)


def recipients(to=None, cc=None, bcc=None):
    """A mail's recipients as (those everybody sees, the hidden ones)."""
    seen = _addresses(to, cc)
    return seen, [one for one in _addresses(bcc) if one not in seen]


def links(file, to, bcc, through, values, project=None, reference=None, days=None, downloads=None, needs_code=None,
          any_role=False, request_id=None):
    """The links one file needs for one mail, as `service.make` answers them (without their address): one for all
    recipients, or one each when the file asks for the one-time code."""
    code = rules.sensitive(file['path'], rules.lines(values['sensitive_words'])) or rules.flag(needs_code) is True
    try:
        groups = mail_rules.plan(to, bcc, code, values['mail_recipients_max'])
    except rules.LinkError as error:
        service.refuse_error(error)
    if not file.get('sha256'):   # read the file through once, whatever the number of links
        sha256, size = service.proof(file, values)
        file = dict(file, sha256=sha256, size=size)
    return [service.make(project=project, for_whom=mail_rules.whom(group), recipient_email=group[0] if len(group) == 1 else None,
                         days=days, downloads=downloads, needs_code=code, through=through, request_id=request_id,
                         file=file, any_role=any_role, recipients=group, reference=reference) for group in groups]


def items(answers):
    """Links as a mail carries them, each with its address (for the person who made them, while they are open)."""
    out = []
    for answer in answers:
        full = service.with_address(answer)
        if full.get('address'):
            out.append({'link': full['link'], 'address': full['address'], 'valid_text': full['valid_text'],
                        'valid_until': full['valid_until'], 'file_name': full['file_name'], 'size': full['size'],
                        'needs_code': full['needs_code'],
                        'for': full.get('recipients') or [full.get('recipient_email')]})
    return out


def _file(user, project, path, attachment):
    """The file a person names for a mail: a Drive-kept attachment of an ERP record they may read, or a file in a
    project's Drive space they may read. Answers (file, project, the ERP record or None)."""
    if attachment:
        row = erp_files.readable(user, attachment)
        return erp_files.as_file(row), None, (row.get('reference_doctype'), row.get('reference_name'))
    return service.readable_file(user, project, path), project, None


def for_mail(project=None, path=None, attachment=None, to=None, cc=None, bcc=None, days=None, downloads=None,
             needs_code=None, request_id=None):
    """Links to one file for the recipients of a mail being written. Answers {links: [as `service.make`]}; `shown`
    adds the addresses and the ready lines."""
    service.require_feature()
    user = crash.require_user()
    values = service.settings()
    service.require_maker(user, values)
    seen, hidden = recipients(to, cc, bcc)
    file, project, reference = _file(user, project, path, attachment)
    return {'links': links(file, seen, hidden, mail_rules.THROUGH_MAIL, values, project=project, reference=reference,
                           days=days, downloads=downloads, needs_code=needs_code, request_id=request_id)}


def shown(answer):
    """`for_mail`'s answer for the person who asked: every open link with its address, and the lines to put into
    the mail. A kept answer never holds an address."""
    out = dict(answer or {})
    out['links'] = items(out.get('links') or [])
    out['text'] = mail_rules.links_text(out['links'])
    out['html'] = mail_rules.links_html(out['links']) if out['links'] else ''
    return out


# ---------- the full copy ----------

def full_copy(user, through, everyone, reason, note, files, reference, values, request_id=None):
    """Check that a full copy is allowed and write its record (once; nothing changes it). `files` are (name, size,
    SHA-256) of what goes in full. Answers the record's name."""
    try:
        reason, note = mail_rules.full_copy(everyone, reason, note, rules.lines(values['legal_reasons']),
                                            mail_rules.domains(values['company_mail_domains']))
    except rules.LinkError as error:
        service.refuse_error(error, frappe.PermissionError if error.code == 'legal_copy_inside' else None)
    doc = service._insert(frappe.get_doc({
        'doctype': mail_rules.FULL_COPY, 'sent_by': user, 'sent_at': now_datetime(), 'sent_through': through,
        'recipients': '\n'.join(everyone), 'reason': reason, 'note': note,
        'reference_doctype': reference[0] if reference else None,
        'reference_name': reference[1] if reference else None,
        'files': '\n'.join(f'{rules.file_name(name)}\t{size}\t{sha256}' for name, size, sha256 in files),
        'request_id': request_id}))
    return doc.name


def for_full_copy(project=None, path=None, attachment=None, to=None, cc=None, bcc=None, reason=None, note=None,
                  request_id=None):
    """The record of a full copy a person sends from a mail client, written before they attach the file. Answers
    {code: recorded, record, file_name, size, sha256, reason}."""
    service.require_feature()
    user = crash.require_user()
    values = service.settings()
    seen, hidden = recipients(to, cc, bcc)
    file, _, reference = _file(user, project, path, attachment)
    sha256, size = (file['sha256'], file['size']) if file.get('sha256') else service.proof(file, values)
    name = full_copy(user, mail_rules.THROUGH_MAIL, seen + hidden, reason, note, [(file['name'], size, sha256)],
                     reference, values, request_id)
    return {'code': 'recorded', 'record': name, 'file_name': rules.file_name(file['name']), 'size': size,
            'sha256': sha256, 'reason': ' '.join(str(reason or '').split())}
