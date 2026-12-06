import frappe


def execute():
    """4.5 on #225 (owner, 2 December 2026): a day that waits for HR's confirmation now waits in the Inbox as
    `hr_confirm`, in the state `Waiting for HR`. The items made before, as `approval` in the entry's own state, would
    be closed as "moved on" by the next save or the hourly heal, and nothing would replace them. So each open one of a
    person who confirms such a day is relabelled in place (the same record, its alert untouched); one of anybody else
    is left for the heal to close, as before.

    Then (S4 on #225) every day that waits for HR gets its item for each person who confirms it and has none: an
    approved day whose away check-out was recorded before 4.5 never had one (its state made no item then), and an
    `approval` item the heal closed before this patch ran is gone. The hourly heal only closes items, so without this
    such a day would wait in `hr_confirmations` but never in the Inbox. Run again on a site that ran the first part
    (the line in patches.txt carries a date); both parts change nothing the second time."""
    if not frappe.db.table_exists('Notification Record'):
        return
    from erpnext_drive_integrations.custom_hr import service
    from erpnext_drive_integrations.notifications import rules
    rows = frappe.get_all('Notification Record', filters={'open_key': ['is', 'set'], 'kind': rules.DECIDE,
                                                          'reference_doctype': rules.ATTENDANCE, 'reason': 'approval'},
                          fields=['name', 'user', 'reference_name'])
    for row in rows:
        entry = frappe.db.get_value(rules.ATTENDANCE, row.reference_name,
                                    ['state', 'site', 'hr_confirmation_required', 'hr_confirmed_at'], as_dict=True)
        if not entry or rules.attendance_state(entry.state, entry.hr_confirmation_required,
                                               entry.hr_confirmed_at) != rules.WAITING_FOR_HR:
            continue
        if service.may_confirm_away(entry.site, row.user):
            frappe.db.set_value('Notification Record', row.name, {'reason': 'hr_confirm', 'state': rules.WAITING_FOR_HR},
                                update_modified=False)
    make_missing(service, rules)


def make_missing(service, rules):
    """S4: an `hr_confirm` item for every person who confirms a day that waits for HR (service.hr_confirmers, the
    people `notify_hr_confirmers` tells, never the person whose day it is), through the notification service, which
    makes none where the person already has an open item for the entry. Answers how many were made."""
    from erpnext_drive_integrations.notifications import service as notifications
    entries = frappe.get_all(rules.ATTENDANCE, filters={'hr_confirmation_required': 1,
                                                        'state': ['in', ['Submitted', 'Approved']]},
                             fields=['name', 'state', 'site', 'captured_by', 'hr_confirmation_required',
                                     'hr_confirmed_at'])
    made = 0
    for entry in entries:
        if rules.attendance_state(entry.state, entry.hr_confirmation_required,
                                  entry.hr_confirmed_at) != rules.WAITING_FOR_HR:
            continue
        people = service.hr_confirmers(entry.site, skip=entry.captured_by)
        made += len(notifications.notify(people, rules.DECIDE, rules.ATTENDANCE, entry.name, reason='hr_confirm',
                                         state=rules.WAITING_FOR_HR, site=entry.site))
    return made
