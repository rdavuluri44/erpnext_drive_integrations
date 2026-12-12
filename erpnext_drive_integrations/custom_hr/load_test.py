"""P144 load test helpers, for the test site only (owner, 1 December 2026, decision 12).

Run through Bench on the test server, never over the web (nothing here is whitelisted):

    bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.make_accounts \
        --kwargs '{"count": 40}'
    bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.remove_keys

`make_accounts` makes (or reuses) `count` made-up supervisors `fake-load-supervisorNN@<QA domain>` at the seed's QA
site and department, each with one made-up worker in their team, gives each supervisor a fresh API key, and writes
the keys to a new file in KEYS_DIR, the folder the ERP containers bind-mount from the runtime on the host (so the
operator reads it there; it is checked before anything changes in the database). It answers counts only, never a
key, and refuses unless the site's stand-in for the phone hardware check is on (face_phone.test_stand_in_on), which
is only possible on a marked test copy.

`remove_keys` runs on any site, with or without the stand-in: it takes every load account's key away, disables the
load accounts, and takes the face part from every phone registered with the stand-in. The keys file is deleted on
the host after the run (docs/sop/load-test.md).
"""
import json
import os

import frappe
from frappe.utils import now_datetime, nowdate

from erpnext_drive_integrations.custom_hr import face_phone

PREFIX = 'fake-load-supervisor'
WORKER = 'Load Worker'
QA_SITE = 'Mobile Attendance QA'  # the private seed tool's site label (tools/seed_mobile_attendance_qa.py)
KEYS_DIR = '/var/lib/cloud-integration'  # bind-mounted from <runtime>/mounts/erp_configurator_1 (erp.compose.json)
KEYS_FILE = 'p144-load-keys.json'
MAX_ACCOUNTS = 60
# P220: the domain before; remove_keys also closes load accounts left there, on a marked test copy only.
OLD_QA_DOMAIN = 'attendance-qa.example.invalid'


def _require_test():
    if not face_phone.test_stand_in_on():
        frappe.throw('Only on the test site, while its stand-in for the phone hardware check is on.')


def account(i):
    return f'{PREFIX}{i:02d}@{face_phone.QA_DOMAIN}'


def _open_keys(keys_path):
    """The keys file, opened new before anything changes: it must be in KEYS_DIR and must not exist yet."""
    path = os.path.realpath(keys_path or os.path.join(KEYS_DIR, KEYS_FILE))
    if os.path.dirname(path) != os.path.realpath(KEYS_DIR) or not os.path.isdir(KEYS_DIR):
        frappe.throw(f'The keys file goes in {KEYS_DIR}, the folder shared with the host.')
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    return path, os.fdopen(descriptor, 'w')


def _site_and_department():
    site = frappe.db.get_value('Field Site', {'site_name': QA_SITE}, 'name')
    if not site:
        frappe.throw('Run the seed tool first: the made-up QA site is missing.')
    workers = frappe.get_all('Employee', filters={'user_id': ['like', f'fake-staff%@{face_phone.QA_DOMAIN}']},
                             fields=['department', 'company'], limit=1)
    if not workers:
        frappe.throw('Run the seed tool first: the made-up QA workers are missing.')
    return site, workers[0].department, workers[0].company


def _worker(i, supervisor, site, department, company):
    """One made-up worker in the load supervisor's team (no login), so `team` answers a worker to mark. Its team is
    written directly, not through a team request and its approval: made-up data on the test site only (the SOP
    says so). It has no registered face, so the load test's team mark ends at the face rules."""
    from erpnext_drive_integrations.custom_hr import service
    number = f'{face_phone.LOAD_WORKER_NUMBER}{i:02d}'  # the marker face_phone.made_up_employee_ids reads
    name = frappe.db.get_value('Employee', {'employee_number': number, 'company': company}, 'name')
    if not name:
        name = frappe.get_doc(dict(doctype='Employee', first_name=WORKER, last_name=f'{i:02d}', company=company,
                                   employee_number=number, department=department, gender='Other',
                                   date_of_birth='1990-01-01', date_of_joining=nowdate(),
                                   status='Active')).insert(ignore_permissions=True).name
    assigned = frappe.db.get_value('Field Worker Assignment', {'employee': name}, 'name')
    if assigned:
        frappe.db.set_value('Field Worker Assignment', assigned, {'site': site, 'supervisor': supervisor},
                            update_modified=False)
    else:
        service.save(frappe.get_doc(dict(doctype='Field Worker Assignment', employee=name, site=site,
                                         supervisor=supervisor, assigned_by='Administrator',
                                         effective_at=now_datetime())))
    return name


def make_accounts(count=40, keys_path=None):
    _require_test()
    count = int(count)
    if not 1 <= count <= MAX_ACCOUNTS:
        frappe.throw(f'Choose between 1 and {MAX_ACCOUNTS} accounts.')
    site, department, company = _site_and_department()
    path, handle = _open_keys(keys_path)
    try:
        return _make(count, site, department, company, path, handle)
    except Exception:
        handle.close()
        os.remove(path)  # nothing half-written is left behind; the database work rolls back with the request
        raise


def _make(count, site, department, company, path, handle):
    from frappe.utils.password import set_encrypted_password
    with handle:
        location = frappe.get_doc('Field Site', site)
        members = {(row.user, row.team_role) for row in location.members}
        keys, made = [], 0
        for i in range(1, count + 1):
            user = account(i)
            if not frappe.db.exists('User', user):
                frappe.get_doc(dict(doctype='User', email=user, first_name='Load', last_name=f'Supervisor {i:02d}',
                                    enabled=1, send_welcome_email=0, user_type='System User',
                                    roles=[{'role': 'Field Supervisor'}])).insert(ignore_permissions=True)
                made += 1
            else:
                frappe.db.set_value('User', user, 'enabled', 1, update_modified=False)
            if (user, 'Supervisor') not in members:
                location.append('members', dict(user=user, team_role='Supervisor', department=department, enabled=1))
            api_key, api_secret = frappe.generate_hash(length=15), frappe.generate_hash(length=15)
            frappe.db.set_value('User', user, 'api_key', api_key, update_modified=False)
            set_encrypted_password('User', user, api_secret, 'api_secret')
            keys.append({'user': user, 'api_key': api_key, 'api_secret': api_secret})
        location.flags.ignore_permissions = True
        location.save()
        for i in range(1, count + 1):
            _worker(i, account(i), site, department, company)
        json.dump({'site': site, 'users': keys}, handle)
    frappe.db.commit()
    return {'accounts': count, 'made': made, 'site': site, 'department': department or '', 'keys_file': path}


def remove_keys():
    """After the run, on any site and with or without the stand-in: no load account keeps a key or stays enabled, and
    no stand-in phone keeps its face part."""
    from frappe.utils.password import remove_encrypted_password
    users = frappe.get_all('User', filters={'name': ['like', f'{PREFIX}%@{face_phone.QA_DOMAIN}']}, pluck='name')
    if face_phone.test_copy():  # P220: load accounts left at the old domain, on a marked test copy only
        users += frappe.get_all('User', filters={'name': ['like', f'{PREFIX}%@{OLD_QA_DOMAIN}']}, pluck='name')
    for user in users:
        frappe.db.set_value('User', user, {'api_key': None, 'enabled': 0}, update_modified=False)
        remove_encrypted_password('User', user, 'api_secret')
    phones = face_phone.end_stand_in_phones()
    frappe.db.commit()
    return {'accounts_closed': len(users), 'stand_in_phones_ended': phones}
