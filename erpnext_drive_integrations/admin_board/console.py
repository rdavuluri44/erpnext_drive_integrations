"""The admin console's start page (`/admin-console`): what waits for the admin, and where each admin job is done. Read
only, for the people of the Admin board (`api.allowed`, checked on every call).

`needs_you` counts seven queues. Each is read on its own, so one that fails says so and the others still answer:

- `state` `ok` with a `count`: read. `ok` with `count` null: this person may not read it, or it is not set up here.
- `state` `failed`: it could not be read (logged with the kind of error only). It is never answered as 0.

A record is counted only through the caller's own permission to read it (`frappe.get_list`), and by the rules of the
module that owns it: what this admin may decide now, as the app's start page counts it. The answer holds counts and times,
never a name or an amount. Nothing here asks the private network's control server: the waiting sticks are in our own cache
(`private_network.waiting`)."""
import frappe

from erpnext_drive_integrations.admin_board import api, jobs


def _require():
    if not api.allowed():
        from erpnext_drive_integrations.custom_hr import request_log
        request_log.refuse(api.refusal(), 'not_allowed', frappe.PermissionError)


def _log(what, error):
    """The kind of error only: its text may carry a value. A GET is rolled back, so the row is written later."""
    frappe.log_error(title='Admin console: a part could not be read', message=f'{what}: {type(error).__name__}',
                     defer_insert=True)


def _rows(doctype, filters, fields):
    """The rows this person may read, all of them; None when they may not read this kind of record."""
    if not frappe.has_permission(doctype, 'read'):
        return None
    return frappe.get_list(doctype, filters=filters, fields=fields, limit_page_length=0)


def _found(rows, at, **more):
    """`at(row)` is since when it waits. None (may not be read) stays None."""
    if rows is None:
        return None
    return dict(count=len(rows), oldest=min((str(t) for t in map(at, rows) if t), default=None), **more)


# ---------- the queues ----------

def _access():
    """Requests whose identity is checked and which this admin may approve now (owner, 22 December 2026, as the app)."""
    from erpnext_drive_integrations.phone_app import signup, signup_rules
    rows = _rows(signup.DOCTYPE, {'state': signup_rules.CONFIRMED}, ['name', 'requested_at'])
    # ponytail: the owning module's check reads a few records for each row, here and in `_exceptions`; fine for tens.
    return _found(rows and [r for r in rows if 'approve' in signup.actions(
        frappe.get_doc(signup.DOCTYPE, r['name']), frappe.session.user)], lambda r: r['requested_at'])


def _alerts():
    from erpnext_drive_integrations.admin_alerts import api as alerts
    rows = _rows(alerts.DOCTYPE, {'status': 'Open'}, ['severity', 'first_seen'])
    return _found(rows, lambda r: r['first_seen'],
                  critical=sum(r['severity'] == 'critical' for r in rows or ()))


def _zones():
    from erpnext_drive_integrations.custom_hr import site_zones
    rows = _rows(site_zones.ZONE, {'status': 'Proposed'}, ['site', 'proposed_on'])
    return _found(rows and [r for r in rows if site_zones.may_decide(r['site'], frappe.session.user)],
                  lambda r: r['proposed_on'])


def _sticks():
    from erpnext_drive_integrations.private_network import waiting
    found = waiting.waiting_list() if waiting.is_admin() else None
    if not found or not found['configured']:
        return None
    from erpnext_drive_integrations.custom_hr import computer_changes
    return _found(found['waiting'], lambda r: computer_changes._site_time(r['asked']))


def _exceptions():
    from erpnext_drive_integrations.custom_hr import attendance_exception, exception_rules
    rows = _rows(attendance_exception.DOCTYPE, {'state': ['in', list(exception_rules.NOT_CLOSED)]},
                 ['kind', 'site', 'employee', 'captured_by', 'supervisor', 'opened_at', 'rejected_at'])
    return _found(rows and [r for r in rows if attendance_exception.may_review(r, frappe.session.user)],
                  attendance_exception._opened)


def _settings():
    """The settings the hourly check tells the admin about (`app_settings.check_settings`): a value out of range, or a
    security value written around its page. Since when is not known."""
    from erpnext_drive_integrations.custom_hr import app_settings, face_settings
    pages = (app_settings.DOCTYPE, face_settings.DOCTYPE)
    if not all(frappe.has_permission(page, 'read') for page in pages):
        return None
    # The two readers below answer with defaults when they cannot read, which would count as 0 here: read once first.
    for page in pages:
        frappe.db.get_singles_dict(page)
    if frappe.db.count(app_settings.VERSION_DOCTYPE) and not app_settings.newest_record():
        raise ValueError('the newest settings version could not be read')
    app, face = {}, {}
    app_settings.values(report=app)
    face_settings.values(report=face)
    return {'count': len(set(app['bad']) | set(app['held'])) + len(face['held']), 'oldest': None}


def _removed():
    from erpnext_drive_integrations.custom_hr import admin_tools
    return _found(_rows(admin_tools.PHONE, {'state': 'Revoked', 'revocation_lifted': 0}, ['revoked_at']),
                  lambda r: r['revoked_at'])


# id, title, the job of jobs.py that shows it, its reader
QUEUES = (
    ('access', 'New phones waiting', 'access', _access),
    ('alerts', 'Problems for the admin', 'admin_alerts', _alerts),
    ('zones', 'New site zones to approve', 'zones', _zones),
    ('sticks', 'Office computer sticks waiting', 'sticks', _sticks),
    ('exceptions', 'Attendance problems to look into', 'exceptions', _exceptions),
    ('settings', 'Settings that need a look', 'settings', _settings),
    ('removed', 'Phones with the face part removed', 'face_phones', _removed),
)


def _read(id, title, job, reader):
    row = {'id': id, 'title': title, 'count': None, 'oldest': None, 'critical': None, 'state': 'ok', 'job': job}
    try:
        row.update(reader() or {})
    except Exception as error:  # noqa: BLE001 - one queue never hides the others
        # What a refusal inside the reader left for the whole answer (its sentence and code) is not this answer's.
        frappe.clear_messages()
        if isinstance(frappe.local.response, dict):
            frappe.local.response.pop('code', None)
        _log(id, error)
        row['state'] = 'failed'
    row['oldest'] = row['oldest'] and row['oldest'][:19]
    return row


def _order(row):
    """Those with something first, the oldest first (no time known: after them); then what could not be read; then the
    rest, in the order of QUEUES."""
    place = 0 if row['count'] else 1 if row['state'] == 'failed' else 2
    return place, row['oldest'] is None, row['oldest'] or ''


@frappe.whitelist(methods=['GET'])
def needs_you():
    _require()
    queues = sorted((_read(*queue) for queue in QUEUES), key=_order)
    return {'queues': queues, 'failed': [q['id'] for q in queues if q['state'] == 'failed'],
            'read_at': str(frappe.utils.now_datetime())[:19]}


# ---------- the map ----------

def _pages():
    """The pages of ours this person may open: those behind the Admin tabs of the Desk (`desk.py`, P369; each module's own
    check), the alert inbox (its own check is `api.allowed`), and the admin's pages for a System Manager."""
    from erpnext_drive_integrations.admin_board import desk
    behind = {'thin-clients': '/thinclient-approvals', 'sessions': '/thin-client-sessions'}
    found = {'/admin-alerts'}
    for pages in (lambda: {'/private-network'} if desk._devices() else set(),
                  lambda: {behind[section] for section in desk.sections() if section in behind}):
        try:
            found |= pages()
        except Exception as error:  # noqa: BLE001 - its links are left out, the map stays
            _log('job map', error)
    if api.may_read_values():
        found |= {'/admin-computer', '/admin-console#/people', '/admin-console#/settings', '/admin-console#/history'}
    return found


@frappe.whitelist(methods=['GET'])
def job_map():
    _require()
    pages = _pages()
    return {'groups': jobs.job_map(lambda job: bool(frappe.has_permission(job['doctype'], 'read')) if job['doctype']
                                   else '/'.join(job['url'].split('/')[:3]) in pages)}  # a topic of the settings: as the settings
