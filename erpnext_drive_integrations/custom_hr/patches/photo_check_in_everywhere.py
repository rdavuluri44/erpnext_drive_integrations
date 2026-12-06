"""P172 (owner, 2 December 2026): photo self check-in everywhere, checked against the person's own registered face.

The two site switches are removed from Field Site: "Own check-in without a selfie" (`self_photo_optional`) and "Face
check at own check-in" (`own_checkin_face`). Frappe keeps a removed field's database column, so this patch:

* writes to the error log which sites had either switch away from the new rule (so the admin knows whose check-ins
  now need the selfie and the face match), without names of people;
* empties both columns, so nothing can read an old value as a rule again;
* removes any Property Setter or Custom Field that would bring a switch back on the form.
"""
import frappe

FIELDS = ('self_photo_optional', 'own_checkin_face')


def execute():
    columns = set(frappe.db.get_table_columns('Field Site') or [])
    changed = []
    if 'self_photo_optional' in columns:
        changed += frappe.db.sql_list("SELECT name FROM `tabField Site` WHERE IFNULL(self_photo_optional,0)=1")
    if 'own_checkin_face' in columns:
        changed += frappe.db.sql_list(
            "SELECT name FROM `tabField Site` WHERE IFNULL(own_checkin_face,'Not required')!='Required'")
    if changed:
        frappe.log_error(title='P172: own check-ins now need the selfie and the face match',
                         message='Sites whose switches allowed less before: ' + ', '.join(sorted(set(changed))))
    if 'self_photo_optional' in columns:
        frappe.db.sql("UPDATE `tabField Site` SET self_photo_optional=0")
    if 'own_checkin_face' in columns:
        frappe.db.sql("UPDATE `tabField Site` SET own_checkin_face=NULL")
    for field in FIELDS:
        frappe.db.delete('Property Setter', {'doc_type': 'Field Site', 'field_name': field})
        frappe.db.delete('Custom Field', {'dt': 'Field Site', 'fieldname': field})
