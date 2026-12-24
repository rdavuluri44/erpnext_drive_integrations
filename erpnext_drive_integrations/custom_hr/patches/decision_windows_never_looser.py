import frappe


def execute():
    """P311 (security reviews, 20 December 2026): an upgrade never loosens. Before P311 `decision_resend_hours`
    governed every signed decision; a site that enforced less than a kind's new default keeps that lower value for the
    kind. Reads the values the site enforces, not the raw database; only ever lowers; nothing on a fresh site; running
    it again changes nothing. When owner-only settings are held back, no settings version is written (it would save the
    held values as the Administrator's): the error log tells the owner to look at the settings page instead."""
    from erpnext_drive_integrations.custom_hr import app_settings
    report = {}
    changes = app_settings.never_looser(app_settings.values(report=report))
    for key, hours in changes.items():
        frappe.db.set_single_value(app_settings.DOCTYPE, key, hours)
    if not changes:
        return
    if report.get('held'):
        frappe.log_error(title='P311: decision windows lowered; settings held back',
                         message='Lowered to decision_resend_hours: ' + ', '.join(sorted(changes))
                         + '. No settings version was written because these differ from the newest version: '
                         + ', '.join(sorted(report['held'])) + '. The owner should check and save the settings page.')
    else:
        app_settings.record_version('P311: the kinds keep the lower decision_resend_hours')
