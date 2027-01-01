"""Taking a report of "Report error": who sent it, once or twice, how many, and its picture and log (docs/guides/report-error.md).
Written with AI assistance (Claude)."""
import datetime
import hashlib

import frappe

from erpnext_drive_integrations.error_reports import cases, files, grey, rules

COUNT = 'error-reports:'
JOIN_HOURS = PARTS_HOURS = 24
LOCK_SECONDS, LOCKS = 10, 256


def _now():
    from frappe.utils import now_datetime
    return now_datetime().replace(microsecond=0)


def setting(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return int(app_settings.value(key))


def switched_on():
    return (frappe.conf.get('cloud_features') or {}).get('error_reports', True) is not False


def on():
    return switched_on() and cases.store().ready


def person_of(found, ticket):
    """Who reports: the person of a thin client's ticket, or the one whose session this is. Never what the report says."""
    if ticket is not None:
        from erpnext_drive_integrations.fault_logs import service as faults
        name, person = faults._by_ticket(found, ticket) if isinstance(ticket, str) else (None, None)
        if not name or not person:
            raise rules.Refused('not_known')
        return person
    user = frappe.session.user
    if not user or user == 'Guest':
        raise rules.Refused('not_known')
    # A thin client's own name needs its ticket: a browser could say any.
    if found.get('client') == 'thin':
        raise rules.Refused('not_known')
    return user


def _hash(person):
    return hashlib.sha256(person.lower().encode('utf-8')).hexdigest()[:32]


def _names(person):
    return [person, frappe.utils.get_fullname(person)]


def _locked(what, number, work):
    """One after another for the same person or report (a few share a lock). What the other one wrote is read anew."""
    from frappe.utils.file_lock import LockTimeoutError
    from frappe.utils.synchronization import filelock
    try:
        with filelock(f'error-report-{what}-{int(number, 16) % LOCKS}', timeout=LOCK_SECONDS):
            frappe.db.commit()      # nothing is written yet
            return work()
    except LockTimeoutError:
        raise rules.Refused('not_available') from None


def _over(what, span, seconds, most):
    key = frappe.cache.make_key(f'{COUNT}{what}:{_now():{span}}')
    count = frappe.cache.incr(key)
    if count == 1:
        frappe.cache.expire(key, seconds)
    return count > most


def _count(person):
    now, who = _now(), _hash(person)
    if _over(who, '%Y%m%d%H', 3700, setting('error_reports_per_hour')):
        raise rules.Refused('too_many', 3600 - now.minute * 60 - now.second)
    if _over(who, '%Y%m%d', 90000, setting('error_reports_per_day')):
        raise rules.Refused('too_many', 86400 - now.hour * 3600 - now.minute * 60 - now.second)


def _answer(case, joined):
    return {'ok': True, 'case': case['case'], 'state': case['state'], 'joined': joined}


def receive(report, ticket=None):
    if not on():
        raise rules.Refused('off')
    found = rules.read(report)
    person = person_of(found, ticket)
    kept = rules.check(found)
    # One person's reports one after another: two tries at the same moment make one case, and so do two reports that belong together.
    return _locked('person', _hash(person), lambda: _take(kept, person))


def _take(kept, person):
    store, now = cases.store(), _now()
    if kept['message']:         # once more, as the log: a client may be old or wrong
        kept['message'] = grey.sentence(kept['message'], [], _names(person))[:rules.MESSAGE_MOST]
    before = store.of_report(kept['id'])
    if before:
        if before['person'] != person:
            raise rules.Refused('id_taken')
        return _answer(before, bool(before.get('joined')))          # it came before: the client did not hear our answer
    _count(person)
    kept['at'] = now - datetime.timedelta(seconds=kept['ago_s'])        # when the person pressed
    same = store.joinable(person, kept['page'], kept['code'], now - datetime.timedelta(hours=JOIN_HOURS))
    case = store.join(same, kept, now) if same else store.open(kept, person, now)
    frappe.db.commit()      # behind the lock: who comes next finds it
    return _answer(case, bool(same))


def attach(report_id, kind, digest, data, client, name, ticket=None):
    """A picture or a log of a report that came before, from the same person."""
    if not on():
        raise rules.Refused('off')
    if not isinstance(report_id, str) or not rules.ID.fullmatch(report_id):
        raise rules.Refused('bad_request')
    person = person_of({'client': client, 'name': name}, ticket)
    raw = rules.part(kind, digest, data)
    return _locked('parts', report_id, lambda: _keep(report_id, kind, digest, raw, person))


def _keep(report_id, kind, digest, raw, person):
    case = cases.store().of_report(report_id)
    if not case or case['person'] != person:
        raise rules.Refused('not_known')
    there = files.digest(report_id, kind)
    if there:
        if there != digest:
            raise rules.Refused('bad_request')
        return {'ok': True}
    if case['came_at'] < _now() - datetime.timedelta(hours=PARTS_HOURS):
        raise rules.Refused('bad_request')
    if kind == 'log':
        raw = grey.log(rules.text_of(raw), _names(person)).encode('utf-8')      # once more: a client may be old
    if files.used() + len(raw) * 2 > setting('error_report_store_mb') * 1024 * 1024:
        raise rules.Refused('not_available')
    files.put(report_id, kind, digest, raw)
    return {'ok': True}


def clean_up():
    """Daily, also while the feature is switched off (it is in the app's own hooks)."""
    files.clean_up(setting('error_report_parts_days'))
