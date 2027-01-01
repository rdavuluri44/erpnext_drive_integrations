"""The table "which files nobody can send, attach or keep" in the ERP (P17): one Allowed or Refused for each kind of file in Mail, Chat,
Drive and Documents. The page is File Rule; `file_rule.py` has the defaults and finds the kinds in a file.

Everything reads and writes the table here and nowhere else, so that another page may show it later. An empty box has its default.
"""
import frappe

from erpnext_drive_integrations.file_links import file_rule, programs, rules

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


def refused(place, values=None):
    values = values or settings()
    return frozenset(kind for kind in file_rule.KINDS if values[field(kind, place)] == REFUSED)


def more(values=None):
    return rules.lines((values or settings())[MORE])


def names_refused(place):
    """The endings a client may refuse before it sends anything. Not the ones that also end a web address: there the file itself decides."""
    values = settings()
    if file_rule.PROGRAM not in refused(place, values):
        return []
    return sorted({*programs.KINDS, *more(values)} - set(programs.WORDS_TOO))


def look(place, source, *names):
    """What the table refuses in this open file (`file_rule.Found`), or None. It is read from its beginning and stands there again."""
    values = settings()
    try:
        return file_rule.look(source, names, refused(place, values), programs.Room(size=256 << 20, one=100 << 20), more(values))
    finally:
        source.seek(0)


def refuse(found):
    from erpnext_drive_integrations.file_links import service
    service.refuse(file_rule.text(found.kind), CODES[found.kind])


def check(place, source, *names):
    """Refuses a file that the table refuses, with the sentence for the person."""
    found = look(place, source, *names)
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
    if len(listed) > MORE_MOST or any(len(one) > MORE_LONGEST or not one.isalnum() for one in listed):
        raise ValueError(f'More endings: letters and digits, one ending a line, at most {MORE_MOST}.')
    return {**out, MORE: '\n'.join(listed)}
