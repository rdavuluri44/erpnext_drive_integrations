"""P325 (owner's agent, 22 December 2026): who verified an earlier version of an attendance entry is kept from now on
(service.keep_verifier). The entries that lost a verifier before (returned and captured or sent again, or rejected and
sent again) get theirs back from Frappe's version history, where it exists. Run again, nothing changes. If the site shows
users by their name in links (User, "Show Title in Link Fields"; off in Frappe), Frappe wrote the full name there and
not the account: nobody is guessed from a name, so those are skipped and counted."""
import json

import frappe

ENTRY = 'Field Attendance Entry'


def execute():
    from erpnext_drive_integrations.custom_hr import service
    given = skipped = 0
    for version in frappe.get_all('Version', filters={'ref_doctype': ENTRY, 'data': ['like', '%"verified_by"%']},
                                  fields=['docname', 'data'], order_by='creation asc'):
        for change in json.loads(version.data or '{}').get('changed') or []:
            if change[0] != 'verified_by' or not change[1]:
                continue
            # An account or entry that is gone, or an account renamed since, cannot be given back.
            if frappe.db.exists('User', change[1]) and frappe.db.exists(ENTRY, version.docname):
                given += service.keep_verifier(version.docname, change[1])
            else:
                skipped += 1
    print(f'{service.EARLIER_VERIFIER}: {given} given back from the version history, {skipped} skipped '
          '(no such account or entry now; not printed: they name people).')
