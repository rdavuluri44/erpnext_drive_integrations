"""Which Windows PCs still get updates (P198), and the daily alerts about updates. The Desk in the Windows client hands over what the PC's updater wrote down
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
PHONE_KEY = 'update-phone-'
TITLE = 'A Windows PC gets no updates.'
DETAIL = ('{pc}, used by {person}, last checked for updates on {day}. Check that ERP Desktop is running and connected on it.')
APPROVAL_KEY = 'update-approval-'
CALLS_KEY = 'chat-calls-outside'
CALLS_TOLD = 'desktop_updates_calls_told'       # Frappe's defaults: the choice the administrators were last told of
# The agreed sentences (owner, 26 December 2026). Where a name is in one, the alert's title is the product's agreed heading, so a
# long name never loses an alert.
NEVER = '{pc} has never looked for updates.'
AGAIN = 'Approve version {version} again before {day}. After that, PCs stop getting updates.'
LEFT = "{person}'s phone still approves updates, but {person} is no longer an administrator. Take the phone off the list."
CALLS = 'Calls with people on other Matrix servers was changed. It takes effect after the server has been updated.'
NO_SENTENCE = '{person}: phone_{why}'       # codes: no sentence is agreed for a paused person, a new phone or an unknown one
MACHINE_KEY = re.compile(r'[0-9a-f]{32}')
REASON = re.compile(r'[a-z0-9_]{1,60}')
DAYS_IN_USE = 2     # at least so many days with the Desk open and no newer check
MONTHS = ('January February March April May June July August September October November December').split()


def _site_time(text):
    """A time of the PC ("2027-01-10T12:00:00Z") in the site's own time, or None. Never later than now."""
    moment = _local(text)
    return moment and min(moment, frappe.utils.now_datetime().replace(microsecond=0))


def _local(text):
    from erpnext_drive_integrations.custom_hr import late_save
    try:
        moment = datetime.datetime.strptime(str(text), '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None
    return late_save.parse(moment, late_save._zone())


def _day(moment):
    return f'{moment.day} {MONTHS[moment.month - 1]}'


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
    """One alert per PC, closed again when it has looked, or when the PC is no longer approved. A PC that never had a good
    check counts from its approval."""
    from erpnext_drive_integrations.custom_hr import presence
    from erpnext_drive_integrations.desktop_updates import service
    service.purge()
    phones_daily()
    approvals_daily()
    calls_changed()
    limit = frappe.utils.now_datetime() - datetime.timedelta(days=int(presence.setting('windows_update_alert_days')))
    late = {}
    for row in frappe.get_all(CLIENT, filters={'person': ['is', 'set'], 'update_days': ['>=', DAYS_IN_USE]},
                              fields=['name', 'node_name', 'person', 'update_checked_on', 'approved_on']):
        since = row['update_checked_on'] or row['approved_on']
        day = since and frappe.utils.get_datetime(since)
        if not day or day >= limit:
            continue
        late[KEY + row['name']] = NEVER.format(pc=row['node_name']) if not row['update_checked_on'] else DETAIL.format(
            pc=row['node_name'], person=frappe.db.get_value('User', row['person'], 'full_name') or row['person'],
            day=_day(day))
    _tell(KEY, TITLE, late)


def _tell(start, title, late):
    """`late`: {alert key: detail}. Opens these, and closes every other one whose key starts so."""
    from erpnext_drive_integrations.custom_hr import app_settings
    for key, detail in late.items():
        app_settings.alert(key, title, detail)
    for key in frappe.get_all('System Alert', filters={'alert_key': ['like', f'custom_hr:{start}%'], 'status': ['!=', 'Resolved']},
                              pluck='alert_key'):
        if key.split(':', 1)[1] not in late:
            app_settings.alert(key.split(':', 1)[1], title, '', state='resolved')


def phones_daily():
    """A phone that counts for updates and belongs to no administrator who can act (gone, disabled, paused, or a new phone):
    the administrators are told, so that somebody takes it off. Nothing when the sign-in service does not answer."""
    from erpnext_drive_integrations.custom_hr import ownership
    from erpnext_drive_integrations.desktop_updates import products, service
    try:
        left = service.phones_without_administrator()
    except frappe.ValidationError:
        return
    for product in products.ALL.values():
        late = {}
        for _product, code, user, why in (each for each in left if each[0] == product.key):
            person = ownership.full_name(user) if user else code
            late[f'{PHONE_KEY}{product.key}-{code.lower()}'] = LEFT.format(person=person) if why == 'left' else NO_SENTENCE.format(
                person=person, why=why)
        _tell(f'{PHONE_KEY}{product.key}-', product.label, late)


def approvals_daily():
    """The reminder of the page, for those who do not open it (owner, 26 December 2026). It stays after the last day too, until
    somebody approves."""
    from erpnext_drive_integrations.desktop_updates import products, service
    ending = service.approvals_ending()
    for product in products.ALL.values():
        _tell(APPROVAL_KEY + product.key, product.label, {
            APPROVAL_KEY + each.key: AGAIN.format(version=version, day=_day(_local(expires)))
            for each, version, expires in ending if each is product})


def calls_changed():
    """The administrators are told once for each change of `chat_calls_outside`: the ERP only records that choice, a person has to
    update the server. May be called at any time, also by the setting's own page; without that it is noticed within a day."""
    from erpnext_drive_integrations.custom_hr import app_settings, presence
    now = str(presence.setting('chat_calls_outside'))
    if now == (frappe.db.get_default(CALLS_TOLD) or app_settings.BY_KEY['chat_calls_outside'].default):
        return
    app_settings.alert(CALLS_KEY, CALLS, '')
    frappe.db.set_default(CALLS_TOLD, now)
