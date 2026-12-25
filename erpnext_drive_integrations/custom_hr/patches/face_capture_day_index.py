"""P325 (owner, 22 December 2026): the index that finds a person's face captures of a day (attendance_exception._own_mark).
Frappe makes a DocType's indexes only when it imports the DocType again, and the migrate skips one whose definition
(JSON) did not change, so a site migrated before gets the index here. Made only when missing."""


def execute():
    from erpnext_drive_integrations.custom_hr.doctype.field_face_capture import field_face_capture
    field_face_capture.on_doctype_update()
