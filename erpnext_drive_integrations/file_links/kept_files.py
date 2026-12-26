"""The files senders gave us (P397): kept as long as mail, opened by any colleague with the link, every opening recorded.

* A file is kept only after `incoming.check` found nothing (kind, content, virus). Its bytes lie under the record's
  name in the site's private folder `file_requests`, which the web server hands out to nobody.
* **The link** holds an unguessable id (256 random bits) and works only for a signed-in colleague: an ERP user of the
  desk or an active employee. A colleague who left cannot sign in. Nothing is copied into Drive.
* **Kept** for `file_request_keep_days` (the mail archive's keeping time), then removed with its record and trail by
  the hourly job. No call, form or person removes one earlier.
* **The archive** (CONTRACT section 20, kind `links`) moves the bytes of old files through `old_files.py`. The record
  and the link stay.
"""
import os
import re
import secrets
from datetime import timedelta

import frappe
from frappe.utils import get_url, now_datetime

from erpnext_drive_integrations.file_links import incoming, request_rules as asks

FIELDS = ['name', 'request', 'link_id', 'file_name', 'size', 'sha256', 'received_at', 'in_archive']


def place(name, ending='', make=False):
    """A path of our own making: a record's name, never anything a stranger typed."""
    if not re.fullmatch(r'[A-Za-z0-9-]{4,140}', str(name)):
        raise ValueError('name')
    folder = frappe.get_site_path('private', 'file_requests')
    if make:
        os.makedirs(folder, mode=0o700, exist_ok=True)
    return os.path.join(folder, name + ending)


def remove(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def write(doc):
    doc.flags.file_requests_service = True
    if doc.get('name'):
        doc.save(ignore_permissions=True)
    else:
        doc.insert(ignore_permissions=True)
    return doc


def event(request, kind, outcome='ok', by=None, **more):
    """One row of the trail. The address and the browser are those of the call, when there is one."""
    from erpnext_drive_integrations.file_links import service
    address, agent = service._visitor() if getattr(frappe.local, 'request', None) else ('', '')
    write(frappe.get_doc(dict({'doctype': asks.EVENT, 'request': request, 'kind': kind, 'at': now_datetime(),
                               'outcome': str(outcome)[:140], 'by': by, 'address': address, 'user_agent': agent},
                              **more)))


def keep(request, path, name, found, source):
    """Keep a clean file (`found` is what `incoming.check` answered): moves it to its place and answers its record, or
    None when this request has the same file already."""
    if found.problem:
        raise ValueError('only a clean file is kept')
    if frappe.db.exists(asks.KEPT, {'request': request, 'sha256': found.sha256}):
        remove(path)
        return None
    doc = write(frappe.get_doc({
        'doctype': asks.KEPT, 'request': request, 'link_id': secrets.token_urlsafe(32), 'file_name': name,
        'size': found.size, 'sha256': found.sha256, 'received_at': now_datetime(), 'source': source, 'in_archive': 0}))
    os.replace(path, place(doc.name, '.file', make=True))
    event(request, 'Kept', name, sha256=found.sha256, size=found.size)
    return doc


def address(doc):
    return f"{get_url()}/received-file?id={doc.link_id}"


# ---------- opening ----------

def colleague(user):
    """An account of the company: a desk account, or an active employee's. Never a customer's or supplier's."""
    if not user or user == 'Guest':
        return False
    row = frappe.db.get_value('User', user, ['enabled', 'user_type'], as_dict=True)
    if not row or not int(row.get('enabled') or 0):
        return False
    return row.get('user_type') == 'System User' or bool(
        frappe.db.exists('Employee', {'user_id': user, 'status': 'Active'}))


def find(link_id, user):
    """(record, None) or (None, code). A wrong id and an account that is not a colleague's tell nothing more."""
    if not colleague(user):
        return None, 'not_company'
    row = isinstance(link_id, str) and re.fullmatch(r'[A-Za-z0-9_-]{43}', link_id) and frappe.db.get_value(
        asks.KEPT, {'link_id': link_id}, FIELDS, as_dict=True)
    return (row, None) if row else (None, 'file_not_found')


def open_file(link_id, user):
    """(record, open file) for the answer, or (None, code): `not_company`, `file_not_found`, `in_archive`,
    `file_changed`. The bytes are compared with the scanned ones first; the opening is recorded."""
    row, code = find(link_id, user)
    if code:
        return None, code
    if int(row.get('in_archive') or 0):
        return None, 'in_archive'
    path = place(row.get('name'), '.file')
    if not os.path.exists(path) or incoming.fingerprint(path) != (row.get('sha256'), int(row.get('size'))):
        frappe.log_error(title='File requests: a kept file is missing or was changed')
        return None, 'file_changed'
    event(row.get('request'), 'Opened', row.get('file_name'), by=user, sha256=row.get('sha256'),
          size=int(row.get('size')))
    return row, open(path, 'rb')


# ---------- the end ----------

def path(name):
    return place(name, '.file')


def _forget_copies(name):
    """The archive's copies of this file go too, in this transaction. Without the archive's module there are none."""
    try:
        from erpnext_drive_integrations.file_archive import service as archive
    except ImportError:
        return
    archive.forget('links', name)


def _delete(doctype, name):
    doc = frappe.get_doc(doctype, name)
    doc.flags.file_requests_over = True
    doc.delete(ignore_permissions=True, delete_permanently=True)


def forget_old(days, now=None):
    """Files past the keeping time go with their record; a request goes with its trail once it is as old and has no
    file left. Answers (files, requests)."""
    oldest, files, requests = (now or now_datetime()) - timedelta(days=days), 0, 0
    for name in frappe.get_all(asks.KEPT, filters={'received_at': ['<', oldest]}, pluck='name'):
        _forget_copies(name)
        _delete(asks.KEPT, name)
        remove(path(name))
        files += 1
    for name in frappe.get_all(asks.DOCTYPE, filters={'noticed_at': ['<', oldest]}, pluck='name'):
        if frappe.db.exists(asks.KEPT, {'request': name}):
            continue
        for row in frappe.get_all(asks.EVENT, filters={'request': name}, pluck='name'):
            _delete(asks.EVENT, row)
        _delete(asks.DOCTYPE, name)
        for ending in ('.part', '.wait'):
            remove(place(name, ending))
        requests += 1
    for name in frappe.get_all(asks.WRITTEN, filters={'last_at': ['<', oldest]}, pluck='name'):
        _delete(asks.WRITTEN, name)
    return files, requests
