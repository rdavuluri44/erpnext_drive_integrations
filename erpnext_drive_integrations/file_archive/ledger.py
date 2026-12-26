"""The archive's records (P397): one Archived File for each file, one Archive Request for each person and file.

Every change is one short transaction of its own: the row is locked, its state compared with the one the caller saw, the
new state written and committed. So a step that is killed leaves a state that says where it was, and a file's own
deletion (`forget`), which may come from another process at any moment, is never written over.

The records are written here only; the record classes refuse a form, an import and a plain save.

Written with AI assistance (Claude Code).
"""
import hashlib
from datetime import datetime, timedelta

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.file_archive import rules

FIELDS = ['name', 'kind', 'item', 'copy_name', 'sha256', 'size', 'state', 'person', 'private', 'here_until', 'checked_at',
          'next_try', 'problem', 'away_at', 'old_copy', 'old_sha256', 'old_size']
PAGE = 200


def entry_key(kind, item):
    """The record's name: never the file's name or its place."""
    return f'{kind}-{hashlib.sha256(item.encode()).hexdigest()[:40]}'


def request_key(entry, person):
    return hashlib.sha256(f'{entry}\0{person}'.encode()).hexdigest()[:40]


def insert(doctype, values):
    doc = frappe.get_doc({'doctype': doctype, **values})
    doc.flags.file_archive_service = True
    return doc.insert(ignore_permissions=True)


def find(kind, item, fields=FIELDS, lock=False):
    row = frappe.db.get_value(rules.ENTRY, entry_key(kind, item), fields, as_dict=True, for_update=lock)
    return dict(row) if row else None


class Ledger:
    def begin(self, kind, file, copy):
        """A new entry in COPYING, or None when the file has one already."""
        name = entry_key(kind, file['id'])
        if frappe.db.exists(rules.ENTRY, name):
            return None
        insert(rules.ENTRY, {
            'entry_key': name, 'kind': kind, 'item': file['id'], 'copy_name': copy, 'sha256': '', 'size': 0,
            'state': rules.COPYING, 'person': file.get('person') or '', 'private': 1 if file.get('private') else 0,
            'file_name': '' if file.get('private') else str(file.get('name') or '')[:140], 'begun_at': now_datetime(),
            'problem': ''})
        frappe.db.commit()
        return self._read(name)

    def _read(self, name):
        row = frappe.db.get_value(rules.ENTRY, name, FIELDS, as_dict=True)
        return dict(row)

    def move(self, entry, to, **fields):
        """`entry` goes to state `to`, if it still is in the state the caller saw. False: somebody else changed it."""
        now = frappe.db.get_value(rules.ENTRY, entry['name'], 'state', for_update=True)
        if now != entry['state']:
            frappe.db.commit()
            return False
        values = {'state': to, 'next_try': None, **fields}
        frappe.db.set_value(rules.ENTRY, entry['name'], values)
        frappe.db.commit()
        entry.update(values)
        return True

    def later(self, entry, problem, hours=12):
        """Write down why a step did not finish, and leave the file alone for so long: one bad file neither holds up the
        others nor is read again every ten minutes. 12 hours: the next night."""
        frappe.db.rollback()
        values = {'problem': problem, 'next_try': now_datetime() + timedelta(hours=hours) if hours else None}
        frappe.db.set_value(rules.ENTRY, entry['name'], values)
        frappe.db.commit()
        entry.update(values)

    def undo(self):
        frappe.db.rollback()

    def checked(self, entry, at, problem=''):
        frappe.db.set_value(rules.ENTRY, entry['name'], {'checked_at': at, 'next_try': None, 'problem': problem})
        frappe.db.commit()

    # ---------- what there is to do ----------

    def _some(self, filters, order='creation asc'):
        rows = frappe.get_all(rules.ENTRY, filters=filters, fields=FIELDS, order_by=order, limit_page_length=PAGE,
                              or_filters=[['next_try', 'is', 'not set'], ['next_try', '<=', now_datetime()]])
        return [dict(row) for row in rows]

    def in_state(self, *states):
        return self._some({'state': ['in', states]})

    def back_over(self, now):
        """Brought back, and its days are over."""
        return self._some({'state': rules.HERE, 'here_until': ['<', now]})

    def unchecked(self, before):
        return self._some({'state': rules.AWAY, 'checked_at': ['<', before]}, 'checked_at asc')

    def superseded(self):
        """In the archive with a newer version; the earlier one's copies are still there."""
        return self._some({'state': rules.AWAY, 'old_copy': ['is', 'set']})

    def asked(self, urgent=False):
        """The entries people wait for, the longest wait first."""
        now, names = now_datetime(), {}
        for row in frappe.get_all(rules.REQUEST, filters={'state': rules.OPEN}, fields=['archived_file', 'asked_at'],
                                  order_by='asked_at asc', limit_page_length=0):
            if not urgent or rules.urgent(get_datetime(row['asked_at']), now):
                names[row['archived_file']] = True
        entries = [self._read(name) for name in names if frappe.db.exists(rules.ENTRY, name)]
        # COPYING, HERE with an open request: a step was cut off, or the file has disappeared here.
        return [entry for entry in entries if entry['state'] not in (rules.DELETING, rules.DELETED)
                and (not entry['next_try'] or get_datetime(entry['next_try']) <= now)]

    # ---------- the people who asked ----------

    def _answer(self, entry, state, **fields):
        for name in frappe.get_all(rules.REQUEST, filters={'archived_file': entry['name'], 'state': rules.OPEN},
                                   pluck='name'):
            frappe.db.set_value(rules.REQUEST, name, {'state': state, 'answered_at': now_datetime(), 'told': 0, **fields})
        frappe.db.commit()

    def served(self, entry, until):
        self._answer(entry, rules.SERVED, here_until=until)

    def failed(self, entry):
        self._answer(entry, rules.FAILED)


def adopt(kind, file, copy):
    """An entry for a copy that had none (`found.py`): the file is in the archive, and both copies are read at the next
    check. The entry's name."""
    name = entry_key(kind, file['id'])
    values = {'copy_name': copy['copy'], 'sha256': copy['sha256'], 'size': copy['size'], 'state': rules.AWAY,
              'away_at': now_datetime(), 'checked_at': datetime(2000, 1, 1), 'problem': '', 'next_try': None}
    if frappe.db.exists(rules.ENTRY, name):
        frappe.db.set_value(rules.ENTRY, name, values)
    else:
        insert(rules.ENTRY, {'entry_key': name, 'kind': kind, 'item': file['id'], 'begun_at': now_datetime(),
                             'person': file.get('person') or '', 'private': 1 if file.get('private') else 0,
                             'file_name': '' if file.get('private') else str(file.get('name') or '')[:140], **values})
    frappe.db.commit()
    return name


def forget(kind, item):
    """The file's own rule deletes it: both copies go at the next step. In the caller's transaction, so nothing happens
    when that one is undone."""
    entry = find(kind, item, lock=True)
    if entry and entry['state'] not in (rules.DELETING, rules.DELETED):
        frappe.db.set_value(rules.ENTRY, entry['name'], {'state': rules.DELETING, 'file_name': '', 'next_try': None})
        for name in frappe.get_all(rules.REQUEST, filters={'archived_file': entry['name']}, pluck='name'):
            frappe.db.set_value(rules.REQUEST, name, 'state', rules.DONE)
