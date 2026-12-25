"""Which Windows PCs still get updates (P198). The Desk in the Windows client hands over what the PC's updater wrote down
(`update-status.json`, through the node), and a daily job tells the administrators of a PC that is in use and has had no
good check for `windows_update_alert_days` (7; 3 to 30).

"In use" is counted, not guessed: a day counts when the PC's Desk was open and there was still no newer check. So a PC that
was off for two weeks raises nothing on the morning it is back: its updater looks within minutes, and the count starts
over. What a PC says about itself proves nothing and gives no right: a PC in wrong hands can say that all is well.
Written with AI assistance (Claude).
"""
import datetime
import re

import frappe

from erpnext_drive_integrations.desktop_updates import rules

CLIENT = 'Windows Client'
KEY = 'windows-client-no-updates-'
TITLE = 'A Windows PC gets no updates.'
DETAIL = ('{pc}, used by {person}, last checked for updates on {day}. Check that ERP Desktop is running and connected on it.')
MACHINE_KEY = re.compile(r'[0-9a-f]{32}')
REASON = re.compile(r'[a-z0-9_]{1,60}')
DAYS_IN_USE = 2     # at least so many days with the Desk open and no newer check
MONTHS = ('January February March April May June July August September October November December').split()


def _site_time(text):
    """A time of the PC ("2027-01-10T12:00:00Z") in the site's own time, or None. Never later than now."""
    from erpnext_drive_integrations.custom_hr import late_save
    try:
        moment = datetime.datetime.strptime(str(text), '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None
    return min(late_save.parse(moment, late_save._zone()), frappe.utils.now_datetime().replace(microsecond=0))


def told(machine_key=None, version=None, last_good=None, reason=None):
    """The Desk on a PC tells how its updater is doing. An approved PC only; anything else is left alone, and the answer is
    the same."""
    if isinstance(machine_key, str) and MACHINE_KEY.fullmatch(machine_key):
        row = frappe.db.get_value(CLIENT, machine_key, ['name', 'update_checked_on', 'update_told_on', 'update_days'], as_dict=True)
        if row:
            _keep(row, version, last_good, reason)
    return {'ok': True}


def _keep(row, version, last_good, reason):
    now, checked = frappe.utils.now_datetime(), _site_time(last_good)
    before = row.update_checked_on and frappe.utils.get_datetime(row.update_checked_on)
    last_told = row.update_told_on and frappe.utils.get_datetime(row.update_told_on)
    values = {'update_told_on': now, 'update_version': version if isinstance(version, str) and rules.VERSION.fullmatch(version) else None,
              'update_reason': reason if isinstance(reason, str) and REASON.fullmatch(reason) else None}
    if checked and (not before or checked > before):
        values.update(update_checked_on=checked, update_days=0)
    elif not last_told or last_told.date() != now.date():
        values['update_days'] = int(row.update_days or 0) + 1
    frappe.db.set_value(CLIENT, row.name, values, update_modified=False)


def daily():
    """One alert per PC, closed again when it has looked, or when the PC is no longer approved."""
    from erpnext_drive_integrations.custom_hr import app_settings, presence
    from erpnext_drive_integrations.desktop_updates import service
    service.purge()
    limit = frappe.utils.now_datetime() - datetime.timedelta(days=int(presence.setting('windows_update_alert_days')))
    late = {}
    for row in frappe.get_all(CLIENT, filters={'person': ['is', 'set'], 'update_checked_on': ['<', limit],
                                               'update_days': ['>=', DAYS_IN_USE]},
                              fields=['name', 'node_name', 'person', 'update_checked_on']):
        day = frappe.utils.get_datetime(row['update_checked_on'])
        late[f'custom_hr:{KEY}{row["name"]}'] = DETAIL.format(
            pc=row['node_name'], person=frappe.db.get_value('User', row['person'], 'full_name') or row['person'],
            day=f'{day.day} {MONTHS[day.month - 1]}')
    for key, detail in late.items():
        app_settings.alert(key.split(':', 1)[1], TITLE, detail)
    for key in frappe.get_all('System Alert', filters={'alert_key': ['like', f'custom_hr:{KEY}%'], 'status': ['!=', 'Resolved']},
                              pluck='alert_key'):
        if key not in late:
            app_settings.alert(key.split(':', 1)[1], TITLE, '', state='resolved')
