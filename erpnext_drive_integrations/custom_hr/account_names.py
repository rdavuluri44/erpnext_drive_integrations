"""The name of an account (P198; owner, 28 December 2026: "hr will record the legal name in the records and it doesn't change even by the
employee himself. for non-employee users, email is the only details we need and we dont allow him to name himself or change the same").

* **Shown** (`shown`: our lists, and the name on the screen): the name in the staff record, which HR writes; without one the mail address.
* **Stored:** a new account gets that same name. The stored name of an account that exists is never written over: service accounts,
  administrators and people whose staff record is not linked keep what they have. Only HR's own act writes it: a corrected name in the staff
  record, or an account linked to it.

Nobody types another name into an account, an administrator neither: it is refused. `without_record` counts the accounts without a staff
record, so that a missing link is found.
"""
import frappe

FIELDS = ('first_name', 'middle_name', 'last_name')
BUILT_IN = ('Administrator', 'Guest')


def _plain(value):
    return ' '.join(str(value or '').split())


def _full(values):
    return _plain(' '.join(_plain(values.get(field)) for field in FIELDS))


def legal(user):
    """The name in the staff record of this account, also after the person has left; None without a record."""
    if not user:
        return None             # else every staff record that names no account would match
    rows = frappe.get_all('Employee', filters={'user_id': user}, fields=['employee_name', 'status']) or []
    rows.sort(key=lambda row: row.get('status') != 'Active')
    return next((_plain(row.get('employee_name')) for row in rows if _plain(row.get('employee_name'))), None)


def shown(user):
    """The name of an account in a list or a message of ours."""
    return user if user in BUILT_IN else legal(user) or user


def parts(name):
    """As ERPNext writes an employee's name into the account, so that its own copy and ours are the same."""
    words = name.split(' ')
    return {'first_name': words[0], 'middle_name': words[1] if len(words) > 2 else None,
            'last_name': ' '.join(words[2:]) if len(words) > 2 else words[1] if len(words) == 2 else None}


def _right(user):
    name = legal(user)
    return parts(name) if name else {'first_name': user, 'middle_name': None, 'last_name': None}


def guard(doc, method=None):
    """User validate, after Frappe's own, which has put the full name together."""
    if doc.name in BUILT_IN:
        return
    before = doc.get_doc_before_save()
    if before and _full(doc) == _full(before):
        return                      # what is stored stays, whatever it is
    right = _right(doc.name)
    if before and _full(doc) != _full(right):
        frappe.local.response['code'] = 'name_fixed'
        # The nearest agreed words; a sentence of its own is proposed (docs/guides/outside-access.md).
        frappe.throw('Nothing was changed.', frappe.PermissionError)
    doc.update({**right, 'full_name': _full(right)})


def follow(doc, method=None):
    """Employee on_update: HR corrected the name, or linked an account. Any other save of the record writes nothing into the account."""
    user, before = doc.get('user_id'), doc.get_doc_before_save()
    if not user or user in BUILT_IN or before and all(_plain(doc.get(field)) == _plain(before.get(field)) for field in ('user_id', 'employee_name')):
        return
    right = _right(user)
    if frappe.db.exists('User', user) and frappe.db.get_value('User', user, 'full_name') != _full(right):
        frappe.db.set_value('User', user, {**right, 'full_name': _full(right)}, update_modified=False)
        frappe.clear_cache(user=user)


ADDRESSES = ('company_email', 'personal_email', 'prefered_email')


def without_record(outside):
    """{kind: how many} of the accounts without a staff record; counts only, no name and no address. `outside`: the accounts of people from outside, in small letters. Each account counts once, in the first that fits:

    `link_missing`: a staff record holds this address, but not this account. `outside`: reads from outside. `administrator`, `owner`.
    `off`: switched off. `service`: it has a key for programs. `website`: no Desk. `desk`: everybody else, to be looked at.
    And `staff_without_account`: people who work here and whose staff record names no account.
    """
    from erpnext_drive_integrations.custom_hr import administrators, ownership
    small = lambda value: str(value or '').strip().lower()  # noqa: E731
    staff = frappe.get_all('Employee', fields=['user_id', 'status', *ADDRESSES]) or []
    linked = {small(row.get('user_id')) for row in staff} - {''}
    named = {small(row.get(field)) for row in staff for field in ADDRESSES} - {''}
    admins, owners = {small(each) for each in administrators.holders()}, {small(each) for each in ownership.users()}
    found = dict.fromkeys(('link_missing', 'outside', 'administrator', 'owner', 'off', 'service', 'website', 'desk'), 0)
    for row in frappe.get_all('User', filters={'name': ['not in', BUILT_IN]}, fields=['name', 'enabled', 'user_type', 'api_key']):
        user = small(row['name'])
        if user in linked:
            continue
        found['link_missing' if user in named else 'outside' if user in outside else 'owner' if user in owners else 'administrator' if user in admins
              else 'off' if not row.get('enabled') else 'service' if row.get('api_key') else 'website' if row.get('user_type') != 'System User' else 'desk'] += 1
    return {**found, 'staff_without_account': sum(row.get('status') == 'Active' and not row.get('user_id') for row in staff)}
