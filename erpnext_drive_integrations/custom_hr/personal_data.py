"""Who sees personal records (owner, 27 December 2026; it replaces decisions 13 and 26 of 1 December 2026).

The HR Head sees everybody's; the person their own; HR User what was decided for the HR Exec (no pay); an administrator a
name, department, phone and account. The owner sees what the owner saw before this rule, while they are an administrator.

* `setup` (after every migrate): the personal fields of Employee stand on levels 1 (pay) and 2 (the rest), and every right that
  System Manager had on a personal record type moves to the role Owner Records, which only the owner's account holds.
  The HR Head reads the tax papers of India Payroll too; making and filing them stays with its role Payroll Manager.
* `kept_query`, `kept_permission`: Frappe keeps copies (versions, deleted records, comments, mails, logs). Those about personal
  records are shown to nobody who may not see them all.
* `watch_forms`: Frappe sends every old and new value of a record with its form, whatever level the field has.
* `FileGuard`, `file_permission`, `file_query`: the papers attached to an employee.
* `guard_about`: nobody sends personal records out by a notification, a web hook or a mailed report, nor runs a script in the
  HR Head's browser.
"""

import frappe

from erpnext_drive_integrations.custom_hr import personal_rules as rules
from erpnext_drive_integrations.custom_hr import personal_window

# Copies and logs: the field that names the record type they are about. Only System Manager reads these lists.
KEPT = {'Version': 'ref_doctype', 'Deleted Document': 'deleted_doctype', 'Comment': 'reference_doctype',
        'Communication': 'reference_doctype', 'Email Queue': 'reference_doctype', 'Data Import': 'reference_doctype',
        'Activity Log': 'reference_doctype', 'Document Share Key': 'reference_doctype', 'Error Log': 'reference_doctype',
        'Submission Queue': 'ref_doctype', 'Integration Request': 'reference_doctype', 'Milestone': 'reference_type',
        'View Log': 'reference_doctype', 'Prepared Report': None}
# What sends or shows a record of the type it names, with the rights of whoever set it off.
SENDS = {'Notification': 'document_type', 'Webhook': 'webhook_doctype', 'Print Format': 'doc_type', 'Auto Repeat': 'reference_doctype',
         'Web Form': 'doc_type', 'Assignment Rule': 'document_type', 'Milestone Tracker': 'document_type'}
# These send on their own: also copies, accounts, bank accounts and bookings stay in.
SENT = rules.RIGHTS | {*rules.HIDDEN, *rules.COPIES, *rules.MONEY, *rules.OF_A_PARTY, 'User'}
ALONE = ('Notification', 'Webhook', 'Auto Email Report')
# These look at each record themselves, hidden fields too.
LOOK = ('Auto Repeat', 'Assignment Rule', 'Milestone Tracker')


def sees_all(user=None):
    """Everybody's personal records: the HR Head, the owner while an administrator, and the built-in account."""
    from erpnext_drive_integrations.custom_hr import access
    user = user or frappe.session.user
    return access.sees_people(user) or rules.HEAD in set(frappe.get_roles(user))


def own_employees(user):
    return frappe.get_all('Employee', filters={'user_id': user}, pluck='name') if user and user != 'Guest' else []


def may_see(employee, user=None):
    """The personal part of one employee (not pay: pay_privacy.may_see): the person, the HR Head, and HR User where they may
    read that employee."""
    user = user or frappe.session.user
    if not user or user == 'Guest' or not employee:
        return False
    if sees_all(user) or employee in own_employees(user) or personal_window.live(user, 'employees'):
        return True
    return 'HR User' in set(frappe.get_roles(user)) and bool(frappe.has_permission('Employee', 'read', doc=employee, user=user))


# ---------- copies ----------

def _reads(user):
    """The personal types this person reads through a role the owner or HR gave (HR User: leave, applicants, not pay): their comments and
    mails too. Not through what the system gives everybody (personal_people.py)."""
    from erpnext_drive_integrations.custom_hr import personal_people
    work = {each for each in rules.WORK if personal_people.reads_all(user, each)}
    if not set(frappe.get_roles(user)) & _opening():
        return work
    return work | {each for each in (*rules.TYPES, 'Employee') if each not in rules.PAY_OF_A_PERSON and personal_people._wide(user, each)
            and (each != 'Employee' or 'HR User' in set(frappe.get_roles(user)))}


def _opening():
    from erpnext_drive_integrations.custom_hr import personal_roles
    return personal_roles.opening_roles()


def _personal(but=()):
    return _names(rules.RIGHTS - set(but))


def _names(doctypes):
    return ', '.join(frappe.db.escape(each) for each in sorted(doctypes))


def kept_query(user=None, doctype=None):
    user = user or frappe.session.user
    if doctype == 'Email Queue' and _only_personal_mail(user):
        return f"`tabEmail Queue`.`reference_doctype` IN ({_personal()})"
    if sees_all(user) or doctype not in KEPT:
        return ''
    mine = f"`tab{doctype}`.`owner` = {frappe.db.escape(user)}"
    if doctype == 'Prepared Report':
        return (f"({mine} OR `tabPrepared Report`.`report_name` NOT IN (SELECT `name` FROM `tabReport` "
                f"WHERE `ref_doctype` IN ({_personal()})))")
    if doctype == 'Data Import' and personal_window.live(user):   # their own, for the kinds that are open
        opened = ', '.join(frappe.db.escape(each) for each in sorted((*rules.TYPES, *rules.WORK, 'Employee')) if personal_window.live_for(user, each))
        return (f"(IFNULL(`tabData Import`.`reference_doctype`, '') NOT IN ({_personal()}) "
                f"OR {mine} AND `tabData Import`.`reference_doctype` IN ({opened}))")
    but = _reads(user) if doctype in ('Comment', 'Communication') else ()
    clause = f"IFNULL(`tab{doctype}`.`{KEPT[doctype]}`, '') NOT IN ({_personal(but)})"
    return f"({mine} OR {clause})" if doctype in ('Comment', 'Communication') else clause


def _only_personal_mail(user):
    """The HR Head looks after mails about personal records that stay in the queue (a payslip), and sees no other mail there."""
    from erpnext_drive_integrations.custom_hr import access
    return rules.HEAD in set(frappe.get_roles(user)) and not access.is_manager(user)


def kept_permission(doc, ptype=None, user=None, **_kwargs):
    """Answers True where it does not object: Frappe asks every hook, and any other answer refuses."""
    user = user or frappe.session.user
    doctype = doc.get('doctype')
    if doctype == 'Email Queue' and _only_personal_mail(user):
        return doc.get('reference_doctype') in rules.RIGHTS
    if doctype not in KEPT or sees_all(user):
        return True
    if doctype == 'Prepared Report':
        about = doc.get('report_name') and frappe.db.get_value('Report', doc.get('report_name'), 'ref_doctype')
    else:
        about = doc.get(KEPT[doctype])
    if about not in rules.RIGHTS:
        return True
    if doctype == 'Data Import':
        return doc.get('owner') in (None, user) and personal_window.live_for(user, about)
    # Their own comment or mail; and Frappe's own rule answers for everyone who may open the record itself.
    from erpnext_drive_integrations.custom_hr import access
    return doctype in ('Comment', 'Communication', 'Prepared Report') and (
        doc.get('owner') == user or not access.is_manager(user) or doctype != 'Prepared Report' and about in _reads(user))


def watch_forms():
    """auth_hooks: Frappe's form calls (open, save, cancel) all take the files from this function of `frappe.desk.form.load`. It is
    wrapped once in a process. The versions beside them Frappe cuts by the levels of the fields itself (since 16.69.0)."""
    from frappe.desk.form import load
    if getattr(load.get_attachments, 'personal', False):
        return
    attachments = load.get_attachments

    def get_attachments(dt, dn):
        rows = attachments(dt, dn)
        if dt != 'Employee' or not rows or may_see(dn):
            return rows
        photo = frappe.db.get_value('Employee', dn, 'image')
        return [row for row in rows if photo and row.get('file_url') == photo]
    get_attachments.personal = True
    load.get_attachments = get_attachments


# ---------- files ----------

def may_open_file(doc, user=None):
    user = user or frappe.session.user
    if doc.get('attached_to_doctype') == 'Data Import':   # what was brought in during a window closes with it
        about = frappe.db.get_value('Data Import', doc.get('attached_to_name'), 'reference_doctype')
        return about not in rules.RIGHTS or sees_all(user) or not _administrator(user) or personal_window.live_for(user, about)
    about, name = doc.get('attached_to_doctype'), doc.get('attached_to_name')
    if about not in rules.RIGHTS or user == doc.get('owner') and not _administrator(user):
        return True
    if about != 'Employee':   # as the record it belongs to
        return sees_all(user) or bool(name) and bool(frappe.has_permission(about, 'read', doc=name, user=user))
    if doc.get('attached_to_field') == 'image' or may_see(name, user):
        return True
    return frappe.db.get_value('Employee', name, 'image') == doc.get('file_url')


def _administrator(user):
    from erpnext_drive_integrations.custom_hr import access
    return access.is_manager(user)


def file_permission(doc, ptype=None, user=None, **_kwargs):
    return may_open_file(doc, user)


def file_query(user=None, doctype=None):
    """The list of files names no paper of a personal record but one's own; also a public one, whose address opens it for anybody."""
    user = user or frappe.session.user
    if sees_all(user):
        return ''
    table, seen = '`tabFile`.', _reads(user)
    hidden = _names(rules.RIGHTS - seen | {'Data Import'})
    parts = [f"IFNULL({table}`attached_to_doctype`, '') NOT IN ({hidden})"]
    if 'Employee' not in seen:
        mine = _names(own_employees(user)) or "''"
        parts.append(f"{table}`attached_to_doctype` = 'Employee' AND ({table}`attached_to_field` = 'image' OR {table}`attached_to_name` IN ({mine}))")
    if not _administrator(user):
        parts.append(f'{table}`owner` = {frappe.db.escape(user)}')
    elif opened := {each for each in (*rules.TYPES, *rules.WORK, 'Employee') if personal_window.live_for(user, each)}:
        parts.append(f"{table}`attached_to_doctype` IN ({_names(opened)})")
    return '(' + ' OR '.join(f'({part})' for part in parts) + ')'


class FileGuard:
    """Mixed into Frappe's File (`extend_doctype_class`): a download asks file.py's own rule and not the hooks. A paper of a personal
    record is private from the start: the address of a public file opens for anybody, and nothing on the server is asked."""

    def is_downloadable(self):
        return super().is_downloadable() and may_open_file(self)

    def before_insert(self):
        self._stays_private()
        super().before_insert()

    def validate(self):
        self._stays_private()
        super().validate()

    def _stays_private(self):
        if self.get('attached_to_doctype') in rules.RIGHTS and self.get('attached_to_field') != 'image' \
                and not str(self.get('file_url') or '').startswith(('http://', 'https://', '/files/')):
            self.is_private = 1


class OwnRecord:
    """Mixed into Employee and User: a person's own birth date, address, papers and pay details stay on their own record, though the
    levels take them off for everybody else (Frappe knows levels by role only, and everybody holds the role Employee)."""

    def _mine(self):
        return frappe.session.user not in ('Guest', 'Administrator') and frappe.session.user == (
            self.get('name') if self.get('doctype') == 'User' else self.get('user_id'))

    def get_permlevel_access(self, permission_type='write'):
        """While somebody corrects their own details on the Employee Profile page (pay_privacy.save_details), Frappe HR asks here
        which levels they read: their own personal ones too. Never the pay level, never to write, never on another record."""
        levels = super().get_permlevel_access(permission_type)
        if permission_type == 'read' and frappe.flags.get('own_details') and self.get('doctype') == 'Employee' and self._mine():
            levels = [*levels, rules.PERSONAL_LEVEL]
        return levels

    def apply_fieldlevel_read_permissions(self):
        mine = self._mine()
        fields = ('birth_date',) if self.get('doctype') == 'User' else tuple(rules.EMPLOYEE_LEVELS)
        kept = {field: self.get(field) for field in fields if self.get(field) is not None} if mine else {}
        super().apply_fieldlevel_read_permissions()
        for field, value in kept.items():
            setattr(self, field, value)


def public_papers():
    """For the operator, on the server: how many public files belong to personal records, by type. Nothing is changed."""
    from erpnext_drive_integrations.custom_hr import administrators
    if not administrators._may():
        administrators.refuse('server_only')
    found = {}
    for row in frappe.get_all('File', filters={'attached_to_doctype': ['in', sorted(rules.RIGHTS)], 'is_private': 0, 'is_folder': 0},
                              fields=['attached_to_doctype', 'attached_to_field']) or []:
        if row.get('attached_to_field') != 'image':
            found[row.get('attached_to_doctype')] = found.get(row.get('attached_to_doctype'), 0) + 1
    return found


# ---------- ways out ----------

def guard_about(doc, method=None):
    from erpnext_drive_integrations.custom_hr import administrators
    if administrators._may():
        return
    kind = doc.get('doctype')
    about = frappe.db.get_value('Report', doc.get('report'), 'ref_doctype') if kind == 'Auto Email Report' else doc.get(SENDS.get(kind))
    if about in (SENT if kind in ALONE else rules.RIGHTS | set(rules.HIDDEN) if kind in LOOK else rules.RIGHTS):
        administrators.refuse('server_only')


def guard_script(doc, method=None):
    """A script in the Desk runs as whoever opens the page, the HR Head too."""
    from erpnext_drive_integrations.custom_hr import administrators
    if not administrators._may():
        administrators.refuse('server_only')


# ---------- rights ----------

def setup():
    """After every migrate, before `pay_privacy.setup`; safe to run again. Frappe copies a type's standard rights into custom
    ones the first time (register HRMS-6: look again at every upgrade)."""
    _role()
    # ERPNext copies the date of birth onto the account; Frappe keeps the whole text of a report that is made into a PDF in its Access Log.
    for doctype, levels in rules.HIDDEN.items():
        _levels(doctype, levels)
    _show_nowhere()
    _right('Access Log', rules.OWNER_ROLE, rules.PERSONAL_LEVEL, ('read',))
    for doctype in (*rules.TYPES, *rules.WORK, 'Employee'):
        if frappe.db.exists('DocType', doctype):
            _to_the_owner(doctype)
    for doctype in rules.TAX_PAPERS:
        if frappe.db.exists('DocType', doctype) and not _rows_of(doctype, rules.HEAD):
            _right(doctype, rules.HEAD, 0, ('read', 'report', 'export', 'print'))
    for role in (rules.HEAD, 'HR User', rules.OWNER_ROLE):
        for level in (rules.PAY_LEVEL, rules.PERSONAL_LEVEL):
            if role != 'HR User' or level == rules.PERSONAL_LEVEL:
                _right('Employee', role, level, ('read', 'write'))
    _pay_level_closed()
    _right('Employee', rules.ADMIN_ROLE, 0, ('read',))
    _right('Employee', rules.OWNER_ROLE, 0, ('read', 'write'))   # the owner links the HR Head's and the administrators' records (`user_id`)
    _reads_only('Leave Ledger Entry', 'All')   # the entries come from leave papers; HR User and HR Manager may write them, as in Frappe HR
    for role in (rules.HEAD, rules.OWNER_ROLE):
        _right('User', role, rules.PERSONAL_LEVEL, ('read',))
    _right('Email Queue', rules.HEAD, 0, ('read',))   # only mails about personal records: kept_query
    sync_owner()
    for doctype in ('Employee', 'User', 'Access Log'):
        frappe.clear_cache(doctype=doctype)


def formats_that_stop():
    """For the operator, on the server, before the release (on the test site with production's data): the company's own texts with
    template code that this release stops, by name and with the reason. `stops`: certain. `print_one`: what it reads depends on the
    record, or a function of another app does it, so one has to be printed. Changes nothing."""
    from erpnext_drive_integrations.custom_hr import administrators, personal_templates
    if not administrators._may():
        administrators.refuse('server_only')
    found = {'stops': [], 'print_one': []}
    for kind, off in personal_templates.KEPT_TEXTS.items():
        if not frappe.db.exists('DocType', kind):
            continue
        for name in sorted(frappe.get_all(kind, filters=off, pluck='name') or []):
            certain, open_ = personal_templates.why_it_stops(frappe.get_doc(kind, name).as_dict())
            if certain:
                found['stops'].append(f'{kind} "{name}": {"; ".join(sorted(certain))}')
            elif open_:
                found['print_one'].append(f'{kind} "{name}": {"; ".join(sorted(open_))}')
    return found


def way_back():
    """For the operator, on the server, right before an older release goes back on (docs/sop/personal-data.md): what `setup` moved
    returns to System Manager, the personal fields open again, and the roles of a window lose their rights. Answers the roles that
    still wait for the owner: the older release gives them by hand. A migrate of this release does all of it again."""
    from erpnext_drive_integrations.custom_hr import administrators, ownership
    if not administrators._may():
        administrators.refuse('server_only')
    state = ownership.read()
    if isinstance(state, dict) and state.get('open'):
        personal_window.refuse('window_open_already', name=ownership.full_name(next(iter(state['open'].values()))['user']))   # end it first: what it opened is closed by this release only
    for doctype in (*rules.TYPES, *rules.WORK, 'Employee'):
        for row in _rows_of(doctype, rules.OWNER_ROLE):
            for other in _rows_of(doctype, rules.ADMIN_ROLE):
                if other['permlevel'] == row['permlevel']:   # Employee: the narrow right `setup` gave
                    _drop(other)
            frappe.db.set_value('Custom DocPerm', row['name'], 'role', rules.ADMIN_ROLE, update_modified=False)
    for role in personal_window.ROLES.values():
        for row in frappe.get_all('Custom DocPerm', filters={'role': role}, fields=['name']) or []:
            _drop(row)
    for row in _rows_of('Email Queue', rules.HEAD):
        _drop(row)
    for doctype, fields in (('Employee', rules.EMPLOYEE_LEVELS), ('User', {'birth_date': rules.PERSONAL_LEVEL}),
                            ('Access Log', {'page': rules.PERSONAL_LEVEL})):
        for row in frappe.get_all('Custom DocPerm', filters={'parent': doctype, 'permlevel': rules.PERSONAL_LEVEL}, fields=['name']) or []:
            _drop(row)
        for field, level in fields.items():
            if level == rules.PERSONAL_LEVEL:   # the pay fields had their level before
                for row in frappe.get_all('Property Setter', filters={'doc_type': doctype, 'field_name': field, 'property': 'permlevel'},
                                          fields=['name']) or []:
                    frappe.delete_doc('Property Setter', row['name'], ignore_permissions=True, force=True)
                for row in frappe.get_all('Custom Field', filters={'dt': doctype, 'fieldname': field}, fields=['name']) or []:
                    frappe.db.set_value('Custom Field', row['name'], 'permlevel', 0, update_modified=False)   # administrators.keep_level
    for doctype in (*rules.TYPES, *rules.WORK, 'Employee', 'User', 'Email Queue', 'Access Log'):
        frappe.clear_cache(doctype=doctype)
    return state.get('waiting') or {} if isinstance(state, dict) else {}


def _rows_of(doctype, role):
    return frappe.get_all('Custom DocPerm', filters={'parent': doctype, 'role': role}, fields=['name', 'permlevel']) or []


def _drop(row):
    frappe.delete_doc('Custom DocPerm', row['name'], ignore_permissions=True, force=True)


def _role():
    if not frappe.db.exists('Role', rules.OWNER_ROLE):
        frappe.get_doc({'doctype': 'Role', 'role_name': rules.OWNER_ROLE, 'desk_access': 1}).insert(ignore_permissions=True)


def _set_property(doctype, field, what, value, kind):
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    make_property_setter(doctype, field, what, value, kind, validate_fields_for_doctype=False)


def _levels(doctype, levels):
    meta = frappe.get_meta(doctype)
    for field, level in levels.items():
        if meta.has_field(field) and int(meta.get_field(field).permlevel or 0) != level:
            _set_property(doctype, field, 'permlevel', level, 'Int')


def _show_nowhere():
    """No hidden field stands in the search index, a preview, a list or a filter, whoever ticked it: ERPNext ships the private mail address in
    the index. Frappe answers a search from that index without a level, so what is in it already goes too. The index of the employees is
    built again at every migrate: a tick that was taken away before leaves its values there."""
    from frappe.utils import global_search
    from erpnext_drive_integrations.custom_hr import administrators
    again = ['Employee']
    for doctype, fields in rules.HIDDEN.items():
        found = False
        for row in frappe.get_all('Property Setter', filters={'doc_type': doctype, 'field_name': ['in', list(fields)], 'property': ['in', rules.SHOWN]},
                                  fields=['name', 'value']) or []:
            if row['value'] not in (None, '', 0, '0'):
                frappe.delete_doc('Property Setter', row['name'], ignore_permissions=True, force=True)
                found = True
        for row in frappe.get_all('Custom Field', filters={'dt': doctype, 'fieldname': ['in', list(fields)]}, fields=['name', *rules.SHOWN]) or []:
            ticked = {each: None if each == 'fetch_from' else 0 for each in rules.SHOWN if row.get(each)}
            if ticked:
                frappe.db.set_value('Custom Field', row['name'], ticked, update_modified=False)
                found = True
        frappe.clear_cache(doctype=doctype)
        meta = frappe.get_meta(doctype)
        for field in fields:
            for each in rules.SHOWN[:-1]:          # as the app ships it; none of them ships with "fetch from"
                if getattr(meta.get_field(field), each, 0):
                    _set_property(doctype, field, each, 0, 'Check')
                    found = True
        if found:
            frappe.clear_cache(doctype=doctype)
            again += [doctype] if doctype not in again else []
    # ERPNext's fields for Italy on a site that has them already (`administrators.keep_level`).
    for row in frappe.get_all('Custom Field', filters={'dt': 'Payment Schedule', 'fieldname': ['in', list(administrators.ITALY)]},
                              fields=['name', 'fieldname', 'fetch_from']) or []:
        if row['fetch_from'] == administrators.ITALY.get(row['fieldname']):
            frappe.db.set_value('Custom Field', row['name'], {'fetch_from': None, 'read_only': 0}, update_modified=False)
            frappe.clear_cache(doctype='Payment Schedule')
    _index_again(global_search, again)


def _index_again(search, doctypes):
    """The old index goes first: when the new one cannot be built, nobody is found by the search until the next migrate, instead of by a hidden
    value."""
    try:
        search.sync_global_search()                # what waits to be written would come after the new index
    except Exception:  # noqa: BLE001
        frappe.cache.delete_value('global_search_queue')
        frappe.log_error(title='Personal data: what waited for the search could not be written and was dropped')
    for doctype in doctypes:
        search.delete_global_search_records_for_doctype(doctype)
        try:
            search.rebuild_for_doctype(doctype)
        except Exception:  # noqa: BLE001
            search.delete_global_search_records_for_doctype(doctype)
            frappe.log_error(title=f'Personal data: the search index of {doctype} could not be built and is empty')


def _to_the_owner(doctype):
    """Every row of System Manager on this type becomes a row of Owner Records, with the same rights."""
    from frappe.permissions import setup_custom_perms
    standard = frappe.get_all('DocPerm', filters={'parent': doctype, 'role': rules.ADMIN_ROLE}, pluck='name')
    own = frappe.db.exists('Custom DocPerm', {'parent': doctype})
    if not own and not standard:
        return
    setup_custom_perms(doctype)
    for row in frappe.get_all('Custom DocPerm', filters={'parent': doctype, 'role': rules.ADMIN_ROLE}, fields=['name', 'permlevel']):
        if frappe.db.exists('Custom DocPerm', {'parent': doctype, 'role': rules.OWNER_ROLE, 'permlevel': row['permlevel']}):
            frappe.delete_doc('Custom DocPerm', row['name'], ignore_permissions=True, force=True)
        else:
            frappe.db.set_value('Custom DocPerm', row['name'], 'role', rules.OWNER_ROLE, update_modified=False)
    frappe.clear_cache(doctype=doctype)


def _right(doctype, role, level, allowed):
    from frappe.permissions import add_permission, update_permission_property
    if not frappe.db.exists('Role', role):
        return
    if not frappe.db.exists('Custom DocPerm', {'parent': doctype, 'role': role, 'permlevel': level, 'if_owner': 0}):
        add_permission(doctype, role, level)
    for right in allowed:
        update_permission_property(doctype, role, level, right, 1, validate=False)


# Frappe HR's own step for yearly pay (since 16.62.0): the field's level, and rights there by its own choice of roles. We do the first
# and have our own rule for the second, so its step is noted as done and never runs.
OUR_OWN_STEP = 'hrms.patches.v16_0.restrict_employee_ctc'


def pay_level_first():
    """Before every migrate, and when our app is installed: the pay level stands as `setup` leaves it, and no step of this update changes it."""
    if 'hrms' not in frappe.get_installed_apps() or not frappe.db.exists('DocType', 'Employee'):
        return
    from frappe.modules.patch_handler import get_patches_from_app
    _levels('Employee', {'ctc': rules.PAY_LEVEL})
    _pay_level_closed()
    for line in get_patches_from_app('hrms'):
        # the whole line, with a date behind it: Frappe compares it so, and a new date makes a step run again
        if line.split()[:1] == [OUR_OWN_STEP] and not frappe.db.exists('Patch Log', {'patch': line, 'skipped': 0}):
            frappe.get_doc({'doctype': 'Patch Log', 'patch': line}).insert(ignore_permissions=True)
    frappe.clear_cache(doctype='Employee')


def _pay_level_closed():
    """The pay level of Employee (yearly pay, bank details) belongs to the HR Head, the owner's role and the window for pay. Any other right on
    it goes, whoever put it there."""
    kept = {rules.HEAD, rules.OWNER_ROLE, personal_window.ROLES['pay']}
    for row in frappe.get_all('Custom DocPerm', filters={'parent': 'Employee', 'permlevel': rules.PAY_LEVEL}, fields=['name', 'role']) or []:
        if row['role'] not in kept:
            _drop(row)


def _reads_only(doctype, role):
    """This role reads the type and does nothing else with it."""
    for row in _rows_of(doctype, role):
        frappe.db.set_value('Custom DocPerm', row['name'], dict.fromkeys(('write', 'create', 'submit', 'cancel', 'amend', 'delete', 'import', 'email', 'export',
                                                                         'share'), 0), update_modified=False)
    frappe.clear_cache(doctype=doctype)


def _only(doctype, role, level, allowed):
    """Exactly these rights for this role on this type and level."""
    from frappe.permissions import add_permission
    where = {'parent': doctype, 'role': role, 'permlevel': level, 'if_owner': 0}
    if not frappe.db.exists('Custom DocPerm', where):
        add_permission(doctype, role, level)
    every = ('read', 'write', 'create', 'submit', 'cancel', 'delete', 'amend', 'report', 'export', 'import', 'share', 'print', 'email', 'select')
    frappe.db.set_value('Custom DocPerm', frappe.db.get_value('Custom DocPerm', where, 'name'),
                        {right: int(right in allowed) for right in every}, update_modified=False)
    frappe.clear_cache(doctype=doctype)


def sync_owner():
    """Owner Records sits on the owner's account while it is an administrator, and nowhere else. At every migrate, hourly, and
    when an administrator or the owner changes."""
    from erpnext_drive_integrations.custom_hr import administrators, ownership
    if not frappe.db.exists('Role', rules.OWNER_ROLE):
        return
    held = set(frappe.get_all('Has Role', filters={'role': rules.OWNER_ROLE, 'parenttype': 'User'}, pluck='parent') or [])
    due = {user for user in administrators.holders() if ownership.is_owner_account(user)}
    for user in held ^ due:
        doc = frappe.get_doc('User', user)
        rows = [row for row in doc.get('roles') or [] if row.get('role') != rules.OWNER_ROLE]
        doc.set('roles', rows)
        if user in due:
            doc.append('roles', {'role': rules.OWNER_ROLE})
        doc.flags.ignore_links = True   # as in personal_roles.take
        with administrators._authority():
            doc.save(ignore_permissions=True)
