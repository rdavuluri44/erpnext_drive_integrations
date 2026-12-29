"""The files senders gave us (P397): kept as long as mail, opened by who has the mail's mailbox, every opening recorded.

* A file is kept only after `incoming.check` found nothing (kind, content, virus). Its bytes lie under the record's
  name in the site's private folder `file_requests`, which the web server hands out to nobody.
* **The link** holds an unguessable id (256 random bits) and works only for a signed-in colleague: an ERP user of the
  desk or an active employee. It opens only for who has the mailbox its mail arrived in, or was sent it on by mail (`who_opens.py`). A colleague who left cannot sign in. Nothing is copied into Drive.
* **The id is in the mail to our recipients and nowhere else.** The record has its SHA-256 only, so an administrator who
  reads records sees which files there are and opens none. A plain hash is enough for 256 random bits, and unlike one
  with the site's key it still fits after that key was changed.
* **Who held the link** (`held`) is read from the trail. The archive deals with nobody else, whoever knows a record's
  name, and gives them an address that opens the file for them alone (`personal`).
* **Kept** for `file_request_keep_days` (the mail archive's keeping time), then removed with its record and trail by
  the hourly job. No call, form or person removes one earlier.
* **The archive** (CONTRACT section 20, kind `links`) moves the bytes of old files through `old_files.py`. The record
  and the link stay.
"""
import hashlib
import os
import re
import secrets
import shutil
from datetime import timedelta

import frappe
from frappe.utils import get_datetime, get_url, now_datetime

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.file_links import incoming, request_rules as asks, rules

WAITING = ('.wait', *(f'.wait{n}' for n in range(1, asks.ANSWER_FILES_MAX)))     # a request's files not scanned yet
FIELDS = ['name', 'request', 'boxes', 'file_name', 'size', 'sha256', 'received_at', 'in_archive']
LINK, PERSONAL = r'[A-Za-z0-9_-]{43}', r'([A-Za-z0-9-]{4,70})_([0-9a-f]{64})'      # the two ids a page may bring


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


def sync_file(path):
    with open(path, 'r+b') as stream:
        os.fsync(stream.fileno())


def sync_folder(path):
    """A new name is on the disk only when its folder is. Windows, where only tests run, cannot do this."""
    if os.name == 'posix':
        folder = os.open(os.path.dirname(path), os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def remove_later(path):
    """The only copy of a file goes when what replaces it is saved for good."""
    frappe.db.after_commit.add(lambda: remove(path))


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
    """Keep a clean file (`found` is what `incoming.check` answered): puts it in its place as well and answers its link's
    id, which is kept nowhere, or None when this request has the same file already. The caller removes `path`, and only after the commit when it
    is the only copy; a rollback takes the new one away again."""
    if found.problem:
        raise ValueError('only a clean file is kept')
    if frappe.db.exists(asks.KEPT, {'request': request, 'sha256': found.sha256}):
        return None
    link = secrets.token_urlsafe(32)
    doc = write(frappe.get_doc({
        'doctype': asks.KEPT, 'request': request, 'link_digest': digest(link), 'file_name': name,
        'size': found.size, 'sha256': found.sha256, 'received_at': now_datetime(), 'source': source, 'in_archive': 0}))
    target = place(doc.name, '.file', make=True)
    frappe.db.after_rollback.add(lambda: remove(target))
    sync_file(path)
    try:
        os.link(path, target)
    except OSError:         # a file system without links
        with open(path, 'rb') as source, open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                                                      | getattr(os, 'O_BINARY', 0), 0o600), 'wb') as out:
            shutil.copyfileobj(source, out)
            out.flush()
            os.fsync(out.fileno())
    sync_folder(target)
    event(request, 'Kept', name, sha256=found.sha256, size=found.size)
    return link


def digest(link):
    return hashlib.sha256(link.encode()).hexdigest()


def address(link):
    return f"{get_url()}/received-file?id={link}"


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


def _mark(name, user):
    from erpnext_drive_integrations.file_links import service
    return asks.digest(service.secret(), 'opens-for', name, str(user).lower())


def personal(name, user):
    """An id that opens this file for this person only, for somebody who held its link; else ''."""
    from erpnext_drive_integrations.file_links import who_opens
    row = frappe.db.get_value(asks.KEPT, name, FIELDS, as_dict=True)
    good = row and colleague(user) and held(row, user) and not who_opens.may_open(who_opens.KEPT, name, user)
    return f"{name}_{_mark(name, user)}" if good else ''


def held(row, user):
    """Whether this person has come with the file's link before: the trail says so, and nobody writes there by hand."""
    return bool(frappe.db.exists(asks.EVENT, {'request': row.get('request'), 'sha256': row.get('sha256'), 'by': user,
                                              'kind': ['in', ('Opened', 'Link opened')]}))


def came(row, user):
    """This person came with the link while the file is in the archive: from now on they may ask for it."""
    if not held(row, user):
        event(row.get('request'), 'Link opened', 'in_archive', by=user, sha256=row.get('sha256'),
              size=int(row.get('size')))
        frappe.db.commit()      # a page is a GET, and Frappe keeps what a GET wrote only when it is told to


def find(ident, user):
    """(record, None) or (None, code). A wrong id and an account that is not a colleague's tell nothing more."""
    if not colleague(user):
        return None, 'not_company'
    row = None
    if isinstance(ident, str) and re.fullmatch(LINK, ident):
        row = frappe.db.get_value(asks.KEPT, {'link_digest': digest(ident)}, FIELDS, as_dict=True)
    elif isinstance(ident, str) and (own := re.fullmatch(PERSONAL, ident)):
        if rules.same(own.group(2), _mark(own.group(1), user)):
            row = frappe.db.get_value(asks.KEPT, own.group(1), FIELDS, as_dict=True)
    if not row:
        return None, 'file_not_found'
    from erpnext_drive_integrations.file_links import who_opens
    code = who_opens.may_open(who_opens.KEPT, row.get('name'), user)
    return (None, 'not_recipient' if code == who_opens.NO else code) if code else (row, None)


def open_file(ident, user):
    """(record, open file) for the answer, or (None, code): `not_company`, `file_not_found`, `in_archive`,
    `file_changed`. The bytes are compared with the scanned ones first; the opening is recorded."""
    row, code = find(ident, user)
    if code:
        return None, code
    if int(row.get('in_archive') or 0):
        return None, 'in_archive'
    path = place(row.get('name'), '.file')
    if not os.path.exists(path) or incoming.fingerprint(path) != (row.get('sha256'), int(row.get('size'))):
        quiet.log('File requests: a kept file is missing or was changed')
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


def forget_row(doctype, name):
    _delete(doctype, name)


def openable():
    """Whether links to kept files open on this site: with file requests, or with the mail server's filter (P17)."""
    from erpnext_drive_integrations.file_links import file_requests, mail_arrivals
    return file_requests.feature_on() or mail_arrivals.on()


def forget_old(days, now=None):
    """Files past the keeping time go with their record; a request goes with its trail once it is as old and has no
    file left. A mail nobody was asked for goes after `NOTICED_DAYS`. Answers (files, requests)."""
    from erpnext_drive_integrations.file_links import mail_archive
    now = now or now_datetime()
    oldest, files, requests = now - timedelta(days=days), 0, 0
    for row in frappe.get_all(asks.KEPT, filters={'received_at': ['<', oldest]}, fields=['name', 'request', 'last_mailed_at']):
        if row.get('last_mailed_at') and get_datetime(row['last_mailed_at']) >= oldest:
            continue        # a younger mail still has its link (P17)
        if mail_archive.waits(row['request']):
            continue        # the archive is not known to have its mail: this may be the only copy
        name = row['name']
        _forget_copies(name)
        _delete(asks.KEPT, name)
        for ending in ('.file', '.back'):
            remove_later(place(name, ending))
        files += 1
    old = frappe.get_all(asks.DOCTYPE, filters={'noticed_at': ['<', oldest]}, pluck='name')
    old += frappe.get_all(asks.DOCTYPE, filters={
        'state': asks.NOTICED, 'noticed_at': ['<', now - timedelta(days=asks.NOTICED_DAYS)]}, pluck='name')
    for name in dict.fromkeys(old):
        if frappe.db.exists(asks.KEPT, {'request': name}):
            continue
        for row in frappe.get_all(asks.EVENT, filters={'request': name}, pluck='name'):
            _delete(asks.EVENT, row)
        _delete(asks.DOCTYPE, name)
        for ending in ('.part', *WAITING):
            remove_later(place(name, ending))
        requests += 1
    for name in frappe.get_all(asks.WRITTEN, filters={'last_at': ['<', oldest]}, pluck='name'):
        _delete(asks.WRITTEN, name)
    frappe.db.commit()      # the files go now
    return files, requests
