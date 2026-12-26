"""Copies in the stores that no entry names (P397): after the ERP's database was put back to a moment before a move, the
file is gone here and only its copies are left. Nothing in this module, or anywhere in the archive, deletes such a copy.

    bench --site <site> execute erpnext_drive_integrations.file_archive.found.copies
    bench --site <site> execute erpnext_drive_integrations.file_archive.found.copies --kwargs "{'adopt': True}"

The first only looks. The second gives each file that has its record but no bytes here an entry for the copy that is this
file by SHA-256, as the file's own record says; the file is then "in the archive" again and can be asked for.

Written with AI assistance (Claude Code).
"""
import hashlib
from datetime import timedelta

import frappe
from frappe.utils import now_datetime

from erpnext_drive_integrations.file_archive import kinds, ledger, rules, sealing, service, stores


def copies(adopt=False):
    """{unknown: [{copy, stores, sha256, size, problem, file}], adopted, left}. No names of files, no keys."""
    both, sealer = service._profile()
    stores.ready(both, service.store_ids())
    with service._alone() as got:
        if not got:
            return {'ok': False, 'code': 'busy'}
        where = {}
        for index, store in enumerate(both):        # the stores first: an entry is written before its copy is
            for name in store.names():
                where.setdefault(name, []).append(index)
        known = {row[key] for row in frappe.get_all(rules.ENTRY, fields=['copy_name', 'old_copy'], limit_page_length=0)
                 for key in ('copy_name', 'old_copy') if row[key]}
        unknown = [_read(name, places, both, sealer) for name, places in sorted(where.items()) if name not in known]
        if adopt:
            missing = list(_without_bytes())
            for copy in unknown:
                copy['file'] = _adopt(copy, missing)
        return {'ok': True, 'unknown': unknown, 'adopted': sum(bool(copy['file']) for copy in unknown),
                'left': sum(not copy['file'] for copy in unknown)}


def _read(name, places, both, sealer):
    found = {'copy': name, 'stores': [index + 1 for index in places], 'sha256': '', 'size': 0, 'problem': '', 'file': ''}
    for index in places:
        digest, size = hashlib.sha256(), 0
        try:
            for block in sealer.open(name, both[index].get(name)):
                digest.update(block)
                size += len(block)
            return {**found, 'sha256': digest.hexdigest(), 'size': size, 'problem': ''}
        except sealing.NoKey:
            found['problem'] = 'key_missing'
        except sealing.Damaged:
            found['problem'] = 'copy_wrong'
        except stores.StoreError:
            found['problem'] = 'store_error'
    return found


def _without_bytes():
    """(kind, adapter, file) of every file that has its record and no bytes here, and no entry that holds copies. Only
    kinds whose record knows the SHA-256: nothing else can say which copy is which file."""
    for kind, adapter in kinds.adapters().items():
        if not adapter.fixed or not adapter.ready():
            continue
        after = ''
        while True:
            files = adapter.old_files(now_datetime() + timedelta(days=1), after, 200)
            for file in files:
                after = file['id']
                entry, look = ledger.find(kind, file['id'], ['sha256']), adapter.look(file['id'])
                if look and not look['here'] and not (entry and entry['sha256']):
                    yield kind, adapter, file
            if len(files) < 200:
                break


def _adopt(copy, missing):
    """The entry's name when one of the files is this copy, or ''. The kind compares the SHA-256 with its own record."""
    for one in missing if copy['sha256'] else ():
        kind, adapter, file = one
        if file['size'] != copy['size']:
            continue
        try:
            adapter.leave_entry(file['id'], copy['sha256'], copy['size'])
        except kinds.Changed:
            frappe.db.rollback()
            continue
        missing.remove(one)
        return ledger.adopt(kind, file, copy)
    return ''
