import frappe


def execute():
    """Before the unique index on Field Face Phone (user, device_id) (P157 re-review): report person and phone pairs
    with more than one record, so the migrate says why the index waits. Changes nothing; never fails the migrate."""
    if not frappe.db.table_exists('Field Face Phone'):
        return
    from erpnext_drive_integrations.custom_hr.doctype.field_face_phone.field_face_phone import duplicates
    found = duplicates()
    if found:
        print(f'Field Face Phone: {len(found)} person and phone pair(s) have more than one record; the unique index '
              'waits until they are merged (pairs are not printed: they name people).')
