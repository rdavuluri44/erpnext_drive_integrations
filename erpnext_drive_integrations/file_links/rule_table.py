"""The table "which files nobody can send, attach or keep" in the ERP (P17): one Allowed or Refused for each kind of file in Mail, Chat,
Drive and Documents. The page is File Rule; `file_rule.py` has the defaults and finds the kinds in a file.

Everything reads and writes the table here and nowhere else, so that another page may show it later. An empty box has its default.
"""
import ipaddress

import frappe

from erpnext_drive_integrations.file_links import file_rule, incoming, kinds, programs, quiet, rules

PAGE = 'File Rule'
ALLOWED, REFUSED = CHOICES = ('Allowed', 'Refused')
LABELS = {file_rule.PROGRAM: 'Programs', file_rule.MACRO: 'Office files with macros', file_rule.ARCHIVE: 'Locked zip, 7z and RAR files',
          file_rule.OFFICE: 'Locked Office files', file_rule.OTHER: 'Other locked files', file_rule.PDF: 'Locked PDFs'}
PLACES = {'mail': 'Mail', 'chat': 'Chat', 'drive': 'Drive', 'documents': 'Documents'}
MORE, MORE_MOST, MORE_LONGEST = 'more_programs', 100, 12
CODES = {file_rule.PROGRAM: 'type_refused', file_rule.MACRO: 'file_macros', **dict.fromkeys(file_rule.LOCKED, 'file_locked')}


def field(kind, place):
    return f'{kind}_{place}'


FIELDS = {field(kind, place): REFUSED if kind in file_rule.DEFAULT else ALLOWED for kind in file_rule.KINDS for place in file_rule.PLACES}


def settings(stored=None):
    """Every box as it counts now, {field: value}."""
    if stored is None:
        stored = (frappe.db.get_singles_dict(PAGE) or {}) if frappe.db.exists('DocType', PAGE) else {}
    found = {name: stored.get(name) if stored.get(name) in CHOICES else default for name, default in FIELDS.items()}
    return {**found, MORE: '\n'.join(endings(stored.get(MORE)))}


def endings(text):
    """The endings that count as programs here besides our own, without their dots."""
    return list(dict.fromkeys(one.strip().lstrip('.').lower() for one in rules.lines(text) if one.strip().lstrip('.')))


def ending(text):
    """Whether this can be the ending of a file's name."""
    return text.isprintable() and not set(text) & set(' ./\\')


def refused(place, values=None):
    values = values or settings()
    return frozenset(kind for kind in file_rule.KINDS if values[field(kind, place)] == REFUSED)


def more(values=None):
    return rules.lines((values or settings())[MORE])


def names_refused(place):
    """The endings that are refused by the name alone when a person sends a file, and that a client may refuse before it sends anything. The
    chat server refuses the same ones in a message (`integrations/mail/filter/file_check.py`)."""
    values = settings()
    if file_rule.PROGRAM not in refused(place, values):
        return []
    return sorted({*programs.KINDS, *more(values)})


@frappe.whitelist(allow_guest=True, methods=['GET'])
@quiet.call
def for_servers():
    """{chat: {refused, more}, documents: {refused, more}} for our chat server and documents app (`integrations/mail/filter/file_check.py`).
    They ask the web process straight over the private network. What came through the web server gets nothing: it writes its caller's address
    into every request it passes on (`deployment/erp/frappe.conf.template`), and a caller cannot take that header out."""
    request = frappe.request
    try:
        inside = ipaddress.ip_address(request.remote_addr or '').is_private
    except ValueError:
        inside = False
    if not inside or any(name in request.headers for name in ('X-Forwarded-For', 'X-Forwarded-Proto', 'X-Real-Ip', 'Forwarded')):
        raise frappe.PermissionError
    values = settings()
    return {place: {'refused': sorted(refused(place, values)), 'more': more(values)} for place in ('chat', 'documents')}


def look(place, source, *names, sending=False):
    """What the table refuses in this open file (`file_rule.Found`), or None. It is read from its beginning and stands there again; `file_rule.Unchecked` when it could not be checked. `sending`: a
    file one of us puts into a mail is a program also when its first bytes only look like one, a script's "#!" or "MZ" (`kinds.PROGRAM`)."""
    values = settings()
    try:
        no = refused(place, values)
        found = file_rule.look(source, names, no, programs.Room(size=incoming.UNPACKED_MAX, one=incoming.ENTRY_MAX), more(values))
        if not found and sending and file_rule.PROGRAM in no:
            source.seek(0)
            if kinds.family(source.read(kinds.HEAD)) == 'program':
                found = file_rule.Found(file_rule.PROGRAM, 'content')
        return found
    finally:
        source.seek(0)


def refuse(found):
    from erpnext_drive_integrations.file_links import service
    service.refuse(file_rule.text(found.kind), CODES[found.kind])


def check(place, source, *names, sending=False):
    """Refuses a file that the table refuses, with the sentence for the person; one that could not be checked too."""
    try:
        found = look(place, source, *names, sending=sending)
    except file_rule.Unchecked as error:
        from erpnext_drive_integrations.file_links import inside_rules, service
        service.refuse(inside_rules.MESSAGES['not_scanned'] if str(error) == 'memory' else file_rule.UNCHECKED_TEXT, 'not_scanned')
    if found:
        refuse(found)


def checked(values):
    """The page's values, or ValueError with what is wrong."""
    out = {}
    for name in FIELDS:
        out[name] = values.get(name) or FIELDS[name]
        if out[name] not in CHOICES:
            raise ValueError('Choose Allowed or Refused.')
    listed = endings(values.get(MORE))
    if len(listed) > MORE_MOST or any(len(one) > MORE_LONGEST or not ending(one) for one in listed):
        raise ValueError(f'More endings: one ending a line, without spaces, at most {MORE_MOST}.')
    return {**out, MORE: '\n'.join(listed)}
