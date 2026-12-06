"""Crash reports from the phone app, on the site (P150). The rules are in `crash_rules.py`; this file stores, counts,
alerts and cleans up.

- Only people who use the app send reports: a desk account (System User) that is an employee or holds one of the
  app's roles. Website and portal accounts are refused (`not_allowed`). The app keeps a report from before sign-in
  until the person signs in.
- The sender is not stored anywhere. The record is written as Administrator (never Frappe's usual "owner = the
  session user"), and its times are rounded down to the hour. The person is counted for the hourly limit by an HMAC
  in the cache, every report counted, refused ones too.
- One report ID is saved once: a repeat answers `repeated: true`; the same ID with other content is refused with
  `request_id_mismatch` (P157). Two copies arriving at the same moment end the same way.
- A new kind of crash (a new group) opens one alert in the admin inbox, up to the hourly cap; above it, one alert says
  how many more came. Many reports in an hour open "crashes are rising"; the hourly check resolves it.
- Reports older than the retention setting are deleted every day.
"""
from datetime import datetime, timezone

import frappe
from frappe.utils import add_days, add_to_date, now_datetime

from erpnext_drive_integrations.phone_app import crash_rules as rules

SOURCE = 'phone-app'  # the admin inbox's source for these alerts
WRITER = 'Administrator'  # who the record says wrote it: never the person who sent it
# The app's roles as they are in the system (supervisor, engineer, project manager, HR, the admin).
# Accounts Manager too: a standard ERPNext role with a default Cockpit card (ERPNext's permissions decide its figure).
APP_ROLES = ('Field Supervisor', 'Field Attendance Verifier', 'Field Attendance Approver', 'HR Manager', 'HR User',
             'Accounts Manager', 'System Manager')
HOUR_SECONDS = 3700  # a little over an hour, so a count outlives its hour


def refuse(message, code, exc=None):
    """Refuse with the sentence and, beside it in the answer, a `code` the app can tell apart without reading it."""
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response['code'] = code
    frappe.throw(message, exc or frappe.ValidationError)


def feature_on():
    """The feature switch `phone_app` in cloud_features (on unless set to false)."""
    return (frappe.conf.get('cloud_features') or {}).get('phone_app', True) is not False


def require_feature():
    if not feature_on():
        refuse('This is switched off on this site.', 'not_available', frappe.PermissionError)


def settings():
    values = {}
    if frappe.db.exists('DocType', rules.SETTINGS_DOCTYPE):
        for spec in rules.SETTINGS:
            values[spec['key']] = frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, spec['key'])
    return rules.settings_from(values)


def require_user():
    user = frappe.session.user
    if not user or user == 'Guest':
        refuse('Please sign in again.', 'not_signed_in', frappe.AuthenticationError)
    return user


def require_app_user(user):
    """A desk account that is an employee or holds one of the app's roles; website and portal accounts never."""
    if user == 'Administrator':
        return
    if frappe.db.get_value('User', user, 'user_type') != 'System User':
        refuse('Crash reports come from the phone app only.', 'not_allowed', frappe.PermissionError)
    if set(frappe.get_roles(user)) & set(APP_ROLES):
        return
    if frappe.db.exists('Employee', {'user_id': user}):
        return
    refuse('Crash reports come from the phone app only.', 'not_allowed', frappe.PermissionError)


def hour_now():
    return now_datetime().replace(minute=0, second=0, microsecond=0)


def secret():
    from frappe.utils.password import get_encryption_key
    return get_encryption_key()


def bump(key):
    """Add one to a count in the cache that lasts a little over an hour; answers the new count. Redis's own INCR and
    EXPIRE in one pipeline, so two reports at the same moment are both counted and a count never outlives its hour."""
    cache = frappe.cache
    name = cache.make_key(key) if hasattr(cache, 'make_key') else key
    pipe = cache.pipeline()
    pipe.incrby(name, 1)
    pipe.expire(name, HOUR_SECONDS)
    return int(pipe.execute()[0])


def read_count(key):
    cache = frappe.cache
    name = cache.make_key(key) if hasattr(cache, 'make_key') else key
    return int(cache.get(name) or 0)


def count_person(user, limit):
    """Count this report against the person's hourly limit, or refuse it (`crash_rate_limited`). Every report is
    counted, a refused or broken one too, so a phone sending rubbish in a loop is stopped as well."""
    hour = hour_now().strftime('%Y-%m-%d %H')
    if bump(rules.person_key(user, hour, secret())) > limit:
        refuse(f'This phone has sent {limit} crash reports this hour. The rest wait for the next hour.',
               'crash_rate_limited')


def _alerts():
    """The admin inbox, when it is switched on; None otherwise."""
    if (frappe.conf.get('cloud_features') or {}).get('admin_alerts', True) is False:
        return None
    from erpnext_drive_integrations.admin_alerts import api as alerts
    return alerts


def raise_alert(alert):
    """Open or resolve an alert; a failure of the inbox never loses the report."""
    alerts = _alerts()
    if not alerts:
        return
    try:
        alerts.upsert(SOURCE, alert)
    except Exception:
        frappe.log_error(title='Phone app crash alert not raised')


def store(record):
    """Write the record as Administrator with its times rounded to the hour, through `db_insert`: the checks are
    done (`crash_rules.check`), and Frappe's insert would write the session user as the owner."""
    hour = hour_now()
    doc = frappe.get_doc({'doctype': rules.DOCTYPE, **record})
    doc.name = record['report_id']
    doc.received_at = hour
    doc.owner = doc.modified_by = WRITER
    doc.creation = doc.modified = hour
    doc.db_insert()
    return doc


def _repeat(record):
    found = frappe.db.get_value(rules.DOCTYPE, {'report_id': record['report_id']}, ['content_hash', 'group_key'],
                                as_dict=True)
    if not found:
        return None
    if found.content_hash != record['content_hash']:
        refuse('This report ID was already used for another report.', 'request_id_mismatch')
    return {'ok': True, 'report_id': record['report_id'], 'repeated': True, 'group': found.group_key}


def receive(report):
    """Store one crash report. Answers {ok, report_id, repeated, group}."""
    require_feature()
    user = require_user()
    require_app_user(user)
    values = settings()
    count_person(user, values['reports_per_person_hour'])
    try:
        record = rules.check(report, values['max_report_kb'], datetime.now(timezone.utc))
    except rules.CrashError as error:
        refuse(str(error), error.code)
    repeated = _repeat(record)
    if repeated:
        return repeated
    new_group = not frappe.db.exists(rules.DOCTYPE, {'group_key': record['group_key']})
    record['new_group'] = int(new_group)
    try:
        store(record)
    except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
        # The same report ID arrived twice at the same moment: the first one is kept, and this one is its repeat
        # (or a mismatch).
        frappe.db.rollback()
        frappe.clear_messages()
        repeated = _repeat(record)
        if repeated:
            return repeated
        raise
    hour = hour_now().strftime('%Y-%m-%d %H')
    if new_group:
        kinds = bump(rules.hour_key('kinds', hour))
        cap = values['new_kind_alerts_per_hour']
        raise_alert(rules.alert_for_group(record) if kinds <= cap else rules.alert_new_kinds(kinds, cap))
    count = bump(rules.hour_key('all', hour))
    if count >= values['rising_per_hour']:
        raise_alert(rules.alert_rising(count, values['rising_per_hour']))
    return {'ok': True, 'report_id': record['report_id'], 'repeated': False, 'group': record['group_key']}


def check_rising():
    """Hourly: resolve "crashes are rising" only when both the hour that just ended and the current one are below the
    line (the inbox ignores a resolve of an alert that is not open)."""
    values = settings()
    now = hour_now()
    current = read_count(rules.hour_key('all', now.strftime('%Y-%m-%d %H')))
    previous = read_count(rules.hour_key('all', add_to_date(now, hours=-1).strftime('%Y-%m-%d %H')))
    if max(current, previous) < values['rising_per_hour']:
        raise_alert(rules.alert_rising(max(current, previous), values['rising_per_hour'], open_it=False))


def clean_up():
    """Daily, also while the feature switch is off (it is registered in the app's hooks, outside the switch): delete
    reports older than the retention setting, for good, in one statement. Nothing is kept longer because the feature
    was switched off."""
    if not frappe.db.exists('DocType', rules.DOCTYPE):
        return
    cutoff = add_days(hour_now(), -settings()['retention_days'])
    frappe.db.delete(rules.DOCTYPE, {'received_at': ['<', cutoff]})
