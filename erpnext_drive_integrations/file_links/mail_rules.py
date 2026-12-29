"""Files in mail and on ERP records (P17, P20; owner, 4 December 2026): the rules, without Frappe. `mail_links.py`,
`erp_mail.py` and `erp_files.py` apply them on a site.

* **A file goes out by mail as a link.** An ordinary file gets one link for the mail's recipients; a sensitive file
  (or one whose sender asks for the code) gets one link for each recipient, because the one-time code goes to that
  recipient's own address. A hidden (Bcc) recipient gets no link to a sensitive file: their link would show their
  address to the others.
* **A full copy** goes only to recipients outside the company, with a reason from the admin's list and a note.
* **A file attached to an ERP record** is kept in Drive under `<record type>/<record>/`, and the record keeps a
  pointer. The Desk's own file row carries `READ_URL`, a signed-in call, instead of a file on the ERP's disk.
"""
import html
import re
from email.utils import getaddresses

from erpnext_drive_integrations.file_links import rules

POINTER = 'Drive Attachment'
FULL_COPY = 'Full Copy Record'
ATTACHMENT, SENT_DOCUMENT = 'Attachment', 'Sent document'
KINDS = (ATTACHMENT, SENT_DOCUMENT)
THROUGH_MAIL, THROUGH_ERP = 'Mail', 'ERP mail'
# What the Desk's file row of a Drive-kept attachment points at (Frappe accepts an address under /api/method/).
READ_URL = '/api/method/erpnext_drive_integrations.file_links.erp_files.read?attachment='
POINTER_NAME = re.compile(r'[A-Za-z0-9-]{6,40}')
SPACE_NAME = 'ERP records'
NOTE_MIN, NOTE_MAX = 5, 500
DOMAIN = re.compile(r'[a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63})+')
_PART = re.compile(r'[^A-Za-z0-9 _.-]+')

MESSAGES = {
    'recipients_needed': 'Name at least one recipient.',
    'too_many_recipients': 'This mail has more recipients than file links may be sent to. Send it in parts.',
    'too_many_files': 'This mail carries more files than one mail may send as links. Send it in parts.',
    'sensitive_bcc': 'A sensitive file cannot go to a hidden (Bcc) recipient. Send them their own mail.',
    'legal_copy_not_set_up': 'A full copy cannot be sent yet: the admin has not listed the legal reasons and our '
                             'own mail domains.',
    'legal_reason_needed': 'Choose one of the listed legal reasons for sending a full copy.',
    'legal_note_needed': f'Add a note of {NOTE_MIN} to {NOTE_MAX} characters saying why the full copy is needed.',
    'legal_copy_inside': 'A full copy goes only to recipients outside the company. Send a link.',
    'record_type_not_listed': 'Files of this record type are not kept in Drive.',
    'record_not_found': 'This record was not found.',
    'file_needed': 'No file was sent.',
    'file_changed': 'The file in Drive is no longer the one that was attached, so it is not handed over. Tell the '
                    'admin.',
}


def addresses(*values):
    """The mail addresses in what a caller sends (a list, or one text with commas, semicolons or lines; "Name
    <address>" is read), in lower case, each once, in order. A part that is no address is refused."""
    parts = []
    for value in values:
        if isinstance(value, (list, tuple)):
            parts.extend(str(v) for v in value if v)
        elif value:
            parts.extend(re.split(r'[;\n]', str(value)))
    out = []
    for _, found in getaddresses([p for p in parts if p.strip()]):
        found = found.strip().lower()
        if not found:
            continue
        if not rules.EMAIL.fullmatch(found):
            raise rules.LinkError('One of the recipients is not a mail address.', 'email_invalid')
        if found not in out:
            out.append(found)
    return out


def whom(recipients):
    """Who a link for several recipients is for, as one line that fits the link's field."""
    text = ', '.join(recipients)
    if len(text) <= rules.FOR_WHOM_MAX:
        return text
    shown = []
    for index, one in enumerate(recipients):
        rest = f' and {len(recipients) - index - 1} more'
        if len(', '.join(shown + [one])) + len(rest) > rules.FOR_WHOM_MAX:
            break
        shown.append(one)
    if not shown:
        return text[:rules.FOR_WHOM_MAX]
    return ', '.join(shown) + f' and {len(recipients) - len(shown)} more'


def plan(to, bcc, needs_code, recipients_max):
    """How one file goes to a mail's recipients: a list of recipient groups, one link each. With a code: one group
    per recipient, and no hidden recipient. Without: one group with everybody."""
    everyone = list(to) + [b for b in bcc if b not in to]
    if not everyone:
        raise rules.LinkError(MESSAGES['recipients_needed'], 'recipients_needed')
    if len(everyone) > recipients_max:
        raise rules.LinkError(MESSAGES['too_many_recipients'], 'too_many_recipients')
    if not needs_code:
        return [everyone]
    if bcc:
        raise rules.LinkError(MESSAGES['sensitive_bcc'], 'sensitive_bcc')
    return [[one] for one in everyone]


def domains(value):
    """The company's own mail domains from the setting: lower case, without a leading @; a line that is no domain
    is dropped."""
    out = []
    for line in rules.lines(value):
        line = line.lower().lstrip('@')
        if DOMAIN.fullmatch(line) and line not in out:
            out.append(line)
    return out


def outside(address, own_domains):
    """Whether an address is outside the company: its domain is none of ours (nor under one of ours)."""
    domain = str(address or '').rpartition('@')[2].lower()
    return bool(domain) and not any(domain == own or domain.endswith('.' + own) for own in own_domains)


def full_copy(recipients, reason, note, reasons, own_domains):
    """A full copy by mail is allowed (owner, 4 December 2026): the admin has listed reasons and our domains, the
    reason is one of them, there is a note, and every recipient is outside the company. Answers (reason, note);
    refuses with a code otherwise."""
    if not reasons or not own_domains:
        raise rules.LinkError(MESSAGES['legal_copy_not_set_up'], 'legal_copy_not_set_up')
    if not recipients:
        raise rules.LinkError(MESSAGES['recipients_needed'], 'recipients_needed')
    reason = ' '.join(str(reason or '').split())
    if reason not in reasons:
        raise rules.LinkError(MESSAGES['legal_reason_needed'], 'legal_reason_needed')
    note = ' '.join(str(note or '').split())
    if not NOTE_MIN <= len(note) <= NOTE_MAX or re.search(r'[<>\x00-\x1f\x7f]', note):
        raise rules.LinkError(MESSAGES['legal_note_needed'], 'legal_note_needed')
    if any(not outside(one, own_domains) for one in recipients):
        raise rules.LinkError(MESSAGES['legal_copy_inside'], 'legal_copy_inside')
    return reason, note


# ---------- ERP attachments ----------

def listed(doctype, record_types):
    """Whether a record type's attachments are kept in Drive: it is on the admin's list (which starts empty)."""
    return bool(doctype) and doctype in rules.lines(record_types)


def part(text, fallback):
    """One folder or file name part: letters, digits, space, _ . - only; never empty, '.' or '..'."""
    cleaned = _PART.sub('-', str(text or '')).strip(' .-')[:80]
    return cleaned or fallback


def folder(doctype, name):
    """The one folder rule (agent default, 5 December 2026): `<record type>/<record>` in the company's ERP records
    space, which only the store's account reaches, so a file is read only through the ERP record's own
    permission."""
    return f"{part(doctype, 'record')}/{part(name, 'record')}"


def file_path(doctype, name, file_name, unique):
    """Where one attached file is kept: its record's folder, with a random part in front of its name so two files
    of the same name never overwrite each other (Drive's PUT replaces)."""
    return f"{folder(doctype, name)}/{part(unique, 'file')}-{part(rules.file_name(file_name), 'file')}"


def read_url(pointer):
    return READ_URL + str(pointer)


def pointer_of(file_url):
    """The pointer a Desk file row points at, or None for any other file."""
    text = str(file_url or '')
    if not text.startswith(READ_URL):
        return None
    name = text[len(READ_URL):]
    return name if POINTER_NAME.fullmatch(name) else None


# ---------- what goes into the mail ----------

def size_text(size):
    size = int(size or 0)
    if size >= 1024 * 1024:
        return f'{size / (1024 * 1024):.1f} MB'
    return f'{max(size // 1024, 1)} KB' if size else '0 KB'


def _line(item):
    code = ' A one-time code is sent to this address when the link is opened.' if item.get('needs_code') else ''
    who = f" (for {item['for'][0]})" if item.get('needs_code') and item.get('for') else ''
    return who, code


def links_text(items):
    """The lines a mail client puts into a plain mail: the file, its address and the validity line."""
    out = []
    for item in items:
        who, code = _line(item)
        out.append(f"{item['file_name']} ({size_text(item['size'])}){who}: {item['address']}\n"
                   f"{item['valid_text']}{code}".rstrip('\n'))
    return '\n\n'.join(out)


def links_html(items):
    """The same as a block for an HTML mail; every value is escaped."""
    rows = []
    for item in items:
        who, code = _line(item)
        under = html.escape(item['valid_text'] + code)      # a link for our own people has nothing to say here
        rows.append('<p><a href="{address}">{name}</a> ({size}){who}{under}</p>'.format(
            address=html.escape(item['address'], quote=True), name=html.escape(item['file_name']),
            size=size_text(item['size']), who=html.escape(who), under=f'<br><small>{under}</small>' if under else ''))
    return '<div data-file-links="1"><p>Files sent as links:</p>' + ''.join(rows) + '</div>'
