"""P229 (#225): the sign-up photos leave Frappe's files.

A File is opened by anyone who may read the record it is attached to (Frappe's own `File.is_downloadable`, which the
private file route asks without the apps' hooks), so a System Manager could download a sign-up photo by its address.
This patch moves the photo of every request that still waits for it (an identity check, a re-key's confirmation, and
S10's new phone accepted at once while it may still be undone, P217 O9) into
the store `signup.write_photo` writes (a random name in `private/signup-photo/`, which no route serves), sets the
request's `photo` to that name, and deletes every sign-up File record and its timeline comment. Safe to run again: a
request that already holds a store name is skipped.
"""
import frappe

from erpnext_drive_integrations.phone_app import signup, signup_rules as rules

DOCTYPE = signup.DOCTYPE
WAITING = (rules.PENDING, rules.FACE_MATCHED)


def execute():
    """Two steps: every copy is stored and named on its request and committed first; only then are the File records
    deleted (Frappe removes a File's data at once, not at the commit), so a stop in between loses no photo: the next run
    finds the request moved and deletes what is left."""
    moved = 0
    rows = frappe.db.sql(f'SELECT name, photo, state, kind, rekey_confirmer_role, rekey_undo_until FROM `tab{DOCTYPE}`',
                         as_dict=True)
    for row in rows:
        name = row['name']
        if signup.photo_path(row.get('photo')):
            continue
        content = None
        if row.get('state') in WAITING or signup.undo_open(row):
            for file_name in signup._photo_files(name):
                try:
                    content = frappe.get_doc('File', file_name).get_content()
                    break
                except Exception:  # noqa: BLE001 - a record whose file is gone: the next one, or none
                    continue
        if isinstance(content, str):
            content = content.encode('latin-1')
        key = None
        if content:
            key = signup.photo_file_name()
            signup.write_photo(key, content)
            moved += 1
        frappe.db.set_value(DOCTYPE, name, 'photo', key, update_modified=False)
    frappe.db.commit()
    for file_name in frappe.get_all('File', filters={'attached_to_doctype': DOCTYPE}, pluck='name'):
        file = frappe.get_doc('File', file_name)
        file.flags.signup_service = True
        file.delete(ignore_permissions=True)
    frappe.db.delete('Comment', {'reference_doctype': DOCTYPE, 'comment_type': 'Attachment'})
    frappe.db.commit()
    if moved:
        frappe.log_error(title='P229: sign-up photos moved out of Frappe files',
                         message=f'{moved} sign-up photo(s) moved to the private sign-up photo store.')
