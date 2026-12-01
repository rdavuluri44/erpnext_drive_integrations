import frappe

from erpnext_drive_integrations.custom_hr.guards import ControlledDocument

DOCTYPE = 'Field Face Phone'
UNIQUE = 'user_device_unique'  # one record per person and phone (P157 re-review)


class FieldFacePhone(ControlledDocument):
    """Written only by the custom_hr face services (P135)."""


def duplicates():
    """Person and phone pairs that have more than one record, with how many: [(user, device_id, count)]."""
    return frappe.db.sql(f"""SELECT `user`, `device_id`, COUNT(*) FROM `tab{DOCTYPE}`
        GROUP BY `user`, `device_id` HAVING COUNT(*) > 1""")


def on_doctype_update():
    """Frappe runs this after the DocType is synced (migrate): the unique index on (user, device_id), so two first
    registrations of one phone at the same moment cannot make two records. When duplicates exist already the index is
    not added and the migrate goes on: the patch `face_phone_duplicates` has reported them; the admin merges them and
    the next migrate adds the index."""
    if duplicates():
        frappe.log_error(title='Field Face Phone: duplicates, unique index not added',
                         message='Run bench execute erpnext_drive_integrations.custom_hr.doctype.field_face_phone.'
                                 'field_face_phone.duplicates to list them.')
        return
    frappe.db.add_unique(DOCTYPE, ['user', 'device_id'], UNIQUE)
