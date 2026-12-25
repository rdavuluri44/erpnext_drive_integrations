"""The admin console's settings, read only: every setting of the seven settings pages with what it does and when a new
value counts (`settings`), and what one new value would do before it is started (`impact`). Nothing is saved here: a
change starts on /admin-computer and is confirmed with the key phone (custom_hr/computer_changes.py).

Values, defaults, ranges and owner-only come from `admin_phone.read_settings`, sentences and choices from the settings
themselves, the rest from `setting_facts`. What is not known is null, and a count that has no true answer is null too.
"""
import frappe
from frappe import _

from erpnext_drive_integrations.admin_board import console_history, setting_facts
from erpnext_drive_integrations.custom_hr import (
    access, admin_phone, app_settings, approval_rules, computer_changes, face_settings)

OUT_OF_RANGE = '{label}: the value stored is outside its range, so the default is used.'
NOT_READ = 'Could not be read'
OWNER_ONLY = 'Only the owner can change this security setting.'
WEAK_GPS = 'More check-ins may be refused in weak GPS.'
TIMES = ('day_start', 'day_end')


def _shape(page, key, default):
    """(why, kind, choices) of one setting, as its own definition says; '' and null where it says nothing."""
    if page == 'app':
        setting = app_settings.BY_KEY[key]
        return setting.why, setting.kind, list(setting.choices) if setting.choices else None
    if page == 'face':
        return face_settings.BY_KEY[key].why, 'number', None
    if page == 'approvals':
        return '', 'choice', list(approval_rules.APPROVERS)
    if page == 'notifications' and key in TIMES:
        return '', 'time', None
    if page == 'notifications' and key == 'notice_mail':
        return '', 'yes_no', None
    return '', 'number', None


def _changed(value, default):
    """Whether the stored value is another one than the default; an empty one stands for the default."""
    stored = admin_phone.as_text(value)
    return bool(stored) and not computer_changes._same(default, stored, admin_phone.as_text(default))


def _problems(read):
    """Settings whose stored value is not the one in use, and pages that could not be read."""
    found = [{'page': page, 'key': None, 'message': _(NOT_READ)} for page in admin_phone.pages() if page not in read]
    for page, module in (('app', app_settings), ('face', face_settings)):
        report = {}
        module.values(report=report)
        for name, text in (('held', app_settings.HELD_MESSAGE), ('bad', OUT_OF_RANGE)):
            found += [{'page': page, 'key': key, 'message': _(text).format(label=module.BY_KEY[key].label)}
                      for key in report.get(name) or ()]
    return found


@frappe.whitelist(methods=['GET'])
@computer_changes.limited(600, 'GET')
def settings(page=None):
    """Every setting (or those of one `page`). `rollout` is null: no record says which settings version a phone has."""
    computer_changes.require_admin_computer()
    pages = admin_phone.read_settings(page)['pages']
    items, people = [], None
    for each in pages:
        for item in each['items']:
            why, kind, choices = _shape(each['page'], item['key'], item['default'])
            value = item['value']
            if kind == 'users' and item['owner_only']:  # by name, as the history shows them; nobody starts a change from it
                people = people or console_history._Reader()
                value = people.text(each['page'], item['key'], value)
            items.append(dict(setting_facts.facts(each['page'], item['key']), page=each['page'], key=item['key'],
                              label=item['label'], why=why, value=value, default=item['default'],
                              range=item['range'], kind=kind, choices=choices, owner_only=item['owner_only'],
                              changed=_changed(item['value'], item['default'])))
    problems = _problems({each['page'] for each in pages}) if page is None else [
        p for p in _problems({page}) if p['page'] == page]
    return {'version': app_settings.settings_version(), 'items': items, 'problems': problems, 'rollout': None,
            'topics': [{'id': topic, 'title': _(title)} for topic, title in setting_facts.TOPICS]}


def _tried(page, doctype, key, value):
    """(the value as the page's own checks leave it, null) or (null, why it is refused): the checks a start uses, on a
    copy that is never saved. The refusal is this call's answer, so its code and message are taken back."""
    try:
        return computer_changes._checked(page, doctype, key, value), None
    except (frappe.ValidationError, frappe.PermissionError) as error:
        frappe.clear_messages()
        frappe.local.response.pop('code', None)
        return None, str(error)


def _where(page, key):
    if (page, key) not in setting_facts.AT_SITES:
        return {'count': None, 'words': None}
    try:
        count = frappe.db.count('Field Site', {'enabled': 1})
    except Exception:  # noqa: BLE001 - a count that cannot be read is said so, never 0
        return {'count': None, 'words': _(NOT_READ)}
    return {'count': count, 'words': _('Every active site')}


def _who(page, key):
    """Never a count: who may use the app depends on sites, roles and staff records together (`api.bootstrap`), and no
    record holds the answer. For the modules, the roles that have a list of their own and so keep it."""
    if (page, key) != ('app', 'modules'):
        return {'count': None, 'words': None, 'except_roles': None}
    roles = list(dict.fromkeys(role for role, _modules in app_settings._stored()[1]))
    return {'count': None, 'words': _('Everyone who uses the app'), 'except_roles': roles or None}


@frappe.whitelist(methods=['GET'])
@computer_changes.limited(600, 'GET')
def impact(page, key, value=None):
    """What a new value would do. Saves nothing and starts nothing."""
    computer_changes.require_admin_computer()
    doctype, _label, default, _span, owner_only = admin_phone.known_setting(page, key)
    before = computer_changes._stored(doctype, key)
    after, message = _tried(page, doctype, key, value)
    if owner_only:
        message = _(OWNER_ONLY) if not access.is_owner() else _(
            'Security settings cannot be changed from a computer. Change it on your key phone.')
    elif message is None and computer_changes._same(default, before, after):
        message = _('This is the value now. Change it first.')
    warning = None
    if (page, key) == ('app', 'location_max_age_minutes') and after and int(after) < app_settings.value(key):
        warning = _(WEAK_GPS)
    # Neither value of a security setting: nobody starts such a change here, and two of these lists hold accounts.
    return {'before': None if owner_only else before or admin_phone.as_text(default), 'after': None if owner_only else after, 'valid': message is None, 'message': message, 'who': _who(page, key),
            'where': _where(page, key), 'applies': setting_facts.facts(page, key)['applies'], 'warning': warning}
