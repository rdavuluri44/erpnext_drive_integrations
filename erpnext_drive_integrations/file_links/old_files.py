"""What the archive for old files (CONTRACT section 20, kind `links`) asks of the files senders gave us (P397). A
file's id here is its record's name; the record, its link and its trail stay while the bytes are away."""
import os

import frappe
from frappe.utils import get_datetime

from erpnext_drive_integrations.file_links import incoming, kept_files, request_rules as asks


def old_files(before, after, count):
    """At most `count` files received before `before` whose bytes are here, in the order of their ids after `after`."""
    rows = frappe.get_all(asks.KEPT, filters={'received_at': ['<', before], 'in_archive': 0, 'name': ['>', after or '']},
                          fields=['name', 'file_name', 'received_at', 'size'], order_by='name asc', limit=int(count))
    return [{'id': row['name'], 'name': row['file_name'], 'made_at': get_datetime(row['received_at']),
             'size': int(row['size'])} for row in rows]


def _row(item):
    return isinstance(item, str) and frappe.db.get_value(
        asks.KEPT, item, ['name', 'file_name', 'sha256', 'size', 'in_archive'], as_dict=True) or None


def look(item):
    """None only when the record is gone, which is when its own rule deleted it (`kept_files.forget_old`)."""
    row = _row(item)
    return row and {'here': os.path.exists(kept_files.path(row.get('name'))), 'name': row.get('file_name'),
                    'sha256': row.get('sha256')}


def open_file(item):
    return open(kept_files.path(item), 'rb')


def _changed(item):
    try:
        from erpnext_drive_integrations.file_archive.kinds import Changed
    except ImportError:
        Changed = ValueError
    return Changed(item)


def _locked(item, sha256, size):
    doc = frappe.get_doc(asks.KEPT, item, for_update=True)
    if (doc.sha256, int(doc.size)) != (sha256, int(size)):
        raise _changed(item)
    return doc


def leave_entry(item, sha256, size):
    """The bytes go, only if they are the ones the record names; the record says that they are away."""
    doc, path = _locked(item, sha256, size), kept_files.path(item)
    if os.path.exists(path) and incoming.fingerprint(path) != (sha256, int(size)):
        raise _changed(item)
    doc.in_archive = 1
    kept_files.write(doc)
    kept_files.remove(path)


def put_back(item, source, sha256, size):
    """The bytes (in pieces) in their place, whole or not at all: compared before they take the name."""
    doc, path = _locked(item, sha256, size), kept_files.place(item, '.file', make=True)
    half = kept_files.place(item, '.back')
    kept_files.remove(half)
    try:
        with open(os.open(half, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600), 'wb') as out:
            for block in source:
                out.write(block)
            out.flush()
            os.fsync(out.fileno())
        if incoming.fingerprint(half) != (sha256, int(size)):
            raise _changed(item)
        os.replace(half, path)
        kept_files.sync_folder(path)
    finally:
        kept_files.remove(half)
    doc.in_archive = 0
    kept_files.write(doc)


def may_open(item, user):
    """Only a colleague who came with the file's link before. The name of a record, which administrators read, opens
    nothing and asks the archive for nothing."""
    return bool(kept_files.personal(item, user))


def link_for(item, user):
    """The id that opens this file for this person alone, or ''. The link's own id is kept nowhere."""
    return kept_files.personal(item, user)
