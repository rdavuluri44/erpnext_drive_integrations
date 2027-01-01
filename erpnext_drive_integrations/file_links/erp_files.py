"""Files attached to ERP records live in Drive (P20, P181; owner, 4 December 2026). The rules are in
`mail_rules.py`.

For a record type on the admin's list (`erp_record_types`, which starts empty), a file attached to a record is
written to Drive with the store's account and the record keeps a pointer (**Drive Attachment**: the file's space,
path and Drive id, its name, size and SHA-256) instead of a file on the ERP's disk. The Desk's own file row is
kept, so the record's attachment list shows the file as before; it carries the address of `read` below instead of
a file path.

* `upload_file` stands in front of Frappe's own upload call (FRAPPE-38): for a listed record type it names
  `attach` as the method Frappe hands the uploaded file to; everything else is Frappe's own, unchanged.
* `attach` writes the file to Drive and the pointer.
* `read` checks that the signed-in person may read the ERP record, reads the file from Drive
  (`drive_files.stream`, through `fingerprint`), compares it with the pointer's SHA-256 and hands it over, always
  as a download.
* `attachments` lists a record's pointers.
* A file row deleted in the Desk marks its pointer removed (`file_removed`); the file stays in Drive.

**Where in Drive** (`mail_rules.folder`): one company space, "ERP records", made on first use and reached only by
the store's account, in the folder `<record type>/<record>/`. Nobody opens it in Drive: a file is read only through
the ERP record's own permission.

**Refusal codes:** `not_available`, `not_signed_in`, `record_type_not_listed`, `record_not_found`, `no_access`,
`file_needed`, `file_too_large`, `type_refused`, `file_locked`, `file_macros`, `rate_limited`, `drive_unavailable`,
`not_found`, `file_not_found`, `file_changed`.

Never answered or logged: Drive's address, the store account's token, the file's space or path.
"""
import hashlib
import io
import mimetypes
import secrets
import tempfile

import frappe
from frappe.utils import now_datetime

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.drive_store import drive
from erpnext_drive_integrations.file_links import drive_files, mail_rules, rule_table, rules, service
from erpnext_drive_integrations.phone_app import crash, signup

POINTER = mail_rules.POINTER
ATTACH = 'erpnext_drive_integrations.file_links.erp_files.attach'
UPSTREAM_UPLOAD = 'frappe.handler.upload_file'
FIELDS = ['name', 'file_name', 'kind', 'reference_doctype', 'reference_name', 'file', 'attached_by', 'attached_at',
          'removed', 'space_id', 'path', 'file_id', 'sha256', 'size', 'content_type']


def refuse(code, exc=None, message=None):
    service.refuse(message or mail_rules.MESSAGES.get(code) or rules.MESSAGES[code], code, exc)


def may(doctype, name, ptype):
    """Whether the signed-in person holds this permission on this ERP record (Frappe's own answer)."""
    try:
        return bool(frappe.has_permission(doctype, ptype=ptype, doc=name))
    except (frappe.PermissionError, frappe.DoesNotExistError):
        return False


def record(doctype, name, ptype):
    """An ERP record the person names, when it exists and they hold `ptype` on it."""
    if not doctype or not name or not frappe.db.exists(doctype, name):
        refuse('record_not_found', frappe.DoesNotExistError)
    if not may(doctype, name, ptype):
        refuse('no_access', frappe.PermissionError, 'You do not have access to this record.')
    return doctype, name


def space():
    """The company's Drive space for ERP records' files, made on first use (the store's account becomes its
    manager and nobody else is added)."""
    space_id = frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, 'erp_space_id')
    if space_id:
        return space_id
    # ponytail: two first attachments at the same moment can make two spaces; the later id wins and the other
    # space stays empty. Add a lock if that ever shows.
    space_id = drive.create_space(mail_rules.SPACE_NAME, 'Files attached to ERP records (kept by the business system)')
    frappe.db.set_single_value(rules.SETTINGS_DOCTYPE, 'erp_space_id', space_id)
    return space_id


def store(user, doctype, name, file_name, content, kind, values, file_row=True):
    """Write one file of an ERP record to Drive and keep its pointer. Answers the pointer's row. With `file_row`
    the Desk's own file row is made too, so the record's attachment list shows it."""
    if isinstance(content, str):
        content = content.encode()
    if not content:
        refuse('file_needed')
    if len(content) > values['erp_attachment_max_mb'] * service.MB:
        refuse('file_too_large', message=f"This file is larger than {values['erp_attachment_max_mb']} MB, the most "
                                         'an ERP record takes.')
    if kind == mail_rules.ATTACHMENT:   # a sent document is counted with its link (`erp_mail_links_per_person_day`)
        signup.limited('erp-attachment', user, service.DAY, values['erp_attachments_per_person_day'])
    shown = rules.file_name(file_name)
    if kind == mail_rules.ATTACHMENT:   # a file somebody chose; a document we made ourselves is neither locked nor a program
        rule_table.check('drive', io.BytesIO(content), shown)
    path = mail_rules.file_path(doctype, name, shown, secrets.token_hex(4))
    content_type = mimetypes.guess_type(shown)[0] or 'application/octet-stream'
    try:
        space_id = space()
        drive.ensure_folders(space_id, path.rsplit('/', 1)[0])
        file_id = drive.put_file(space_id, path, content, content_type)
    except drive.DriveError as error:
        quiet.log('ERP attachments: Drive could not take a file', error)
        refuse('drive_unavailable')
    doc = service._insert(frappe.get_doc({
        'doctype': POINTER, 'file_name': shown, 'kind': kind, 'reference_doctype': doctype, 'reference_name': name,
        'attached_by': user, 'attached_at': now_datetime(), 'removed': 0, 'space_id': space_id, 'path': path,
        'file_id': file_id, 'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content),
        'content_type': content_type}))
    if file_row:
        row = frappe.get_doc({'doctype': 'File', 'file_name': shown, 'file_url': mail_rules.read_url(doc.name),
                              'is_private': 1, 'attached_to_doctype': doctype, 'attached_to_name': name,
                              'file_size': len(content)})
        row.insert(ignore_permissions=True)
        doc.file = row.name
        service._save(doc)
    return frappe.db.get_value(POINTER, doc.name, FIELDS, as_dict=True)


def readable(user, attachment):
    """A pointer the person may read: it exists, was not removed, and they may read its ERP record."""
    name = attachment if isinstance(attachment, str) and mail_rules.POINTER_NAME.fullmatch(attachment) else None
    row = name and frappe.db.get_value(POINTER, name, FIELDS, as_dict=True)
    if not row or row.get('removed'):
        refuse('not_found', frappe.DoesNotExistError, 'This file was not found.')
    if not user or not may(row.get('reference_doctype'), row.get('reference_name'), 'read'):
        refuse('no_access', frappe.PermissionError, 'You do not have access to this file.')
    return row


def as_file(row):
    """A pointer as a link is made from it (what `drive_files.resolve` answers, with the proof it holds)."""
    return {'space_id': row.get('space_id'), 'path': row.get('path'), 'file_id': row.get('file_id'),
            'name': row.get('file_name'), 'size': int(row.get('size') or 0), 'sha256': row.get('sha256'),
            'etag': '', 'checksum': ''}


def _spool(row):
    """The pointer's file from Drive in a temporary spool, after its SHA-256 and size were compared with the
    pointer. Refuses when it is gone, changed, or Drive cannot be asked."""
    spool = tempfile.SpooledTemporaryFile(max_size=service.SPOOL_MEMORY)
    problem = None
    try:
        sha256, size = drive_files.fingerprint(row.get('space_id'), row.get('path'), None, into=spool)
    except drive_files.FileGone:
        problem = 'file_not_found'
    except (drive.DriveError, ValueError) as error:
        quiet.log('ERP attachments: Drive could not hand a file over', error)
        problem = 'drive_unavailable'
    if not problem and rules.changed(row.get('sha256'), row.get('size'), sha256, size):
        quiet.log('ERP attachments: a file in Drive is not the one that was attached',
                  reference_doctype=POINTER, reference_name=row.get('name'))
        problem = 'file_changed'
    if problem:
        spool.close()
        refuse(problem, frappe.DoesNotExistError if problem == 'file_not_found' else None,
               'This file was not found in Drive.' if problem == 'file_not_found' else None)
    spool.seek(0)
    return spool, size


def content(row):
    """The pointer's file as bytes (a full copy by mail: it has to be in the mail)."""
    spool, _ = _spool(row)
    try:
        return spool.read()
    finally:
        spool.close()


def _shown(row):
    return {'attachment': row.get('name'), 'file_name': row.get('file_name'), 'kind': row.get('kind'),
            'size': int(row.get('size') or 0), 'sha256': row.get('sha256'), 'file': row.get('file'),
            'file_url': mail_rules.read_url(row.get('name')), 'attached_by': row.get('attached_by'),
            'attached_at': str(row.get('attached_at') or '')}


# ---------- the calls ----------

@frappe.whitelist(methods=['POST'])
@quiet.call(keep=True)
def attach(doctype=None, docname=None, file_name=None):
    """A file for an ERP record, kept in Drive. Called by Frappe's own upload call with the uploaded file
    (`upload_file` with `method` set to this call, which `upload_file` below does by itself for a listed record
    type). Answers what the Desk's uploader expects of a file row: {name, file_name, file_url, is_private,
    attachment, size, sha256}. Refusals: not_available, not_signed_in, record_type_not_listed, record_not_found,
    no_access, file_needed, file_too_large, type_refused, file_locked, file_macros, rate_limited, drive_unavailable."""
    service.require_feature()
    user = crash.require_user()
    values = service.settings()
    # Frappe's upload call hands the file over without arguments: the record is in the request's form.
    form = getattr(frappe.local, 'form_dict', None) or {}
    doctype, docname = doctype or form.get('doctype'), docname or form.get('docname')
    if not mail_rules.listed(doctype, values['erp_record_types']):
        refuse('record_type_not_listed')
    record(doctype, docname, 'write')
    row = store(user, doctype, docname, getattr(frappe.local, 'uploaded_filename', None) or file_name,
                getattr(frappe.local, 'uploaded_file', None), mail_rules.ATTACHMENT, values)
    shown = _shown(row)
    return {'name': shown['file'], 'file_name': shown['file_name'], 'file_url': shown['file_url'], 'is_private': 1,
            'attachment': shown['attachment'], 'size': shown['size'], 'sha256': shown['sha256']}


@frappe.whitelist(methods=['GET'])
@quiet.call
def attachments(doctype=None, docname=None):
    """Answers {attachments: [{attachment, file_name, kind: Attachment | Sent document, size, sha256, file,
    file_url, attached_by, attached_at}]}: the files of one ERP record that are kept in Drive, newest first. The
    person may read the record. Refusals: not_available, not_signed_in, record_not_found, no_access."""
    service.require_feature()
    crash.require_user()
    record(doctype, docname, 'read')
    rows = frappe.get_all(POINTER, filters={'reference_doctype': doctype, 'reference_name': docname, 'removed': 0},
                          fields=FIELDS)
    rows = sorted(rows, key=lambda row: (str(row.get('attached_at')), row.get('name')), reverse=True)
    return {'attachments': [_shown(row) for row in rows]}


@frappe.whitelist(methods=['GET'])
@quiet.call
def read(attachment=None):
    """The file itself, read from Drive and always answered as a download. The person may read the ERP record it
    is attached to. Refusals: not_available, not_signed_in, not_found, no_access, file_not_found, file_changed,
    drive_unavailable."""
    from erpnext_drive_integrations.file_links import public
    service.require_feature()
    row = readable(crash.require_user(), attachment)
    spool, size = _spool(row)
    return public._file_response(spool, row.get('file_name'), size)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call(keep=True)
def upload_file():
    """In front of Frappe's upload call (FRAPPE-38). A file uploaded as an attachment of an existing record of a
    listed type is handed to `attach` (Frappe's own `method` argument), so it goes to Drive instead of the ERP's
    disk. Anything else (the switch off, a type not listed, a field's own file, a file chosen from the library or
    by address, a record not saved yet, a guest) is Frappe's upload, unchanged."""
    form = frappe.local.form_dict
    if (service.feature_on() and frappe.session.user not in (None, 'Guest') and form.get('doctype')
            and form.get('docname') and not any(form.get(key) for key in (
                'method', 'file_url', 'library_file_name', 'fieldname'))
            and mail_rules.listed(form.get('doctype'), service.settings()['erp_record_types'])
            and frappe.db.exists(form.get('doctype'), form.get('docname'))):
        form['method'] = ATTACH
    return frappe.get_attr(UPSTREAM_UPLOAD)()


def file_removed(doc, method=None):
    """A Desk file row is being deleted (File, on_trash): when it is the row of a Drive-kept attachment, its
    pointer is marked removed. The file stays in Drive."""
    name = mail_rules.pointer_of(doc.get('file_url'))
    if not name or frappe.db.get_value(POINTER, name, 'file') != doc.name:
        return
    pointer = frappe.get_doc(POINTER, name, for_update=True)
    if not pointer.removed:
        pointer.removed, pointer.removed_by, pointer.removed_at = 1, frappe.session.user, now_datetime()
        service._save(pointer)
