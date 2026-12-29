"""The own notes of an outside reader (P414): short texts about a record or a list they read (owner, 29 December 2026: "they can see and analyze and make a notes").

Only the person who wrote them reads, changes and deletes them, through our calls; no role has a right on them, an administrator's neither, and what is written is not in the record of
what was opened. They stay after the end: an auditor whose access starts again finds them. There is no way to take them out as a file. The words are encrypted with the site's own key
(Frappe's encryption_key), so a right somebody adds, a report on the table or a copy of the database alone shows none. Not closed: whoever has the server itself. Written with AI assistance (Claude).
"""
import frappe

from erpnext_drive_integrations.outside_access import readers, reading, rules, texts

FIELDS = ('name', 'about', 'record', 'text', 'at')


def _hide(text):
    from frappe.utils.password import encrypt
    return encrypt(text)


def _show(kept):
    """The words, or None when they cannot be read."""
    from frappe.utils.password import decrypt
    try:
        return decrypt(kept)
    except Exception:  # noqa: BLE001 - written with another key of the site
        frappe.clear_messages()
        return None


def _shown(row):
    """`unread`: the page offers no change of it, only the deletion."""
    said = _show(row['text'])
    return {**row, 'text': texts.text('note_unread'), 'unread': True} if said is None else {**row, 'text': said}


def of(user):
    """Their notes, the newest first; of an earlier access too."""
    return [_shown(row) for row in frappe.db.sql(f"SELECT {', '.join(f'`{field}`' for field in FIELDS)} FROM `tab{rules.NOTE}` WHERE `user`=%s ORDER BY `at` DESC, `name` LIMIT {rules.MOST_NOTES}",
                                               (user,), as_dict=True)]


def _text(value):
    value = ''.join(c for c in value if c == '\n' or c.isprintable()).strip() if isinstance(value, str) else ''
    if not value:
        raise rules.Refused('note_empty')
    if len(value) > rules.NOTE_LONGEST:
        raise rules.Refused('note_too_long')
    return value


def _own(user, name):
    if not isinstance(name, str) or frappe.db.get_value(rules.NOTE, {'name': name, 'user': user}) != name:
        raise rules.Refused('outside_closed')
    return name


def keep(mine, projects, kinds, text, name=None, about=None, record=None):
    text = _text(text)
    if name:
        # One that cannot be read now may be readable again with the site's old key: it is never written over.
        if _show(frappe.db.get_value(rules.NOTE, _own(mine['user'], name), 'text')) is None:
            raise rules.Refused('note_unread')
        frappe.db.set_value(rules.NOTE, name, {'text': _hide(text), 'at': readers.clock()}, update_modified=False)
        return name
    # Only about what this person may see, or a note would tell whether a record exists.
    if about == 'GL Entry':
        if 'ledger' not in kinds or record:
            raise rules.Refused('outside_closed')
    elif record:
        record = reading.record(about, record, projects, kinds)['head']['name']
    elif about not in rules.doctypes(kinds):
        raise rules.Refused('outside_closed')
    # One at a time for a person, so that two at once do not both count as the last one.
    frappe.db.sql(f'SELECT `name` FROM `tab{rules.PERSON}` WHERE `parent`=%s AND `user`=%s FOR UPDATE', (mine['case'], mine['user']))
    if frappe.db.count(rules.NOTE, {'user': mine['user']}) >= rules.MOST_NOTES:
        raise rules.Refused('too_many_notes')
    doc = frappe.get_doc({'doctype': rules.NOTE, 'user': mine['user'], 'access': mine['case'], 'about': about, 'record': record or None, 'text': _hide(text), 'at': readers.clock()})
    doc.flags.outside_access = True
    doc.insert(ignore_permissions=True)
    return doc.name


def drop(user, name):
    frappe.db.delete(rules.NOTE, {'name': _own(user, name), 'user': user})
    return name
