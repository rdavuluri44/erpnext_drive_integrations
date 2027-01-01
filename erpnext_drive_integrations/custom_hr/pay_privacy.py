"""Pay records are private (owner, 1 December 2026: decision 13, and decision 26 on who may see them).

Since 27 December 2026 (the owner; it replaces "and the admin" of decisions 13 and 26) no administrator sees pay
(personal_data.py). Pay records are seen only by the person they are for and the HR Head (role HR Manager); the owner keeps what
they saw while they are an administrator (access.sees_people). HR User (the HR Exec) sees none of anyone else's, and nobody can share or assign one to anyone else.
A person still sees their own salary package and bank details (`my_pay_details`).

Why a manager saw them: ERPNext's Employee is a tree on `reports_to`, and a person's User Permission on their own
Employee record also allows every record below it unless "hide descendants" is ticked (Frappe v16
`permissions.has_user_permission` / `get_allowed_docs_for_doctype`). Frappe HR gives the Employee role read (and on
some, write, create and submit) on its pay records, filtered by those User Permissions, so a manager read and could
act on the pay records of everyone reporting to them (found on the test site, 1 December 2026). Ticking "hide
descendants" would also hide the team's Employee records, leave and attendance from managers, so this narrows only
the pay records:

* `query` and `has_permission` (Frappe's permission hooks) for every doctype in PAY_DOCTYPES;
* `share_guard` and `assignment_guard` (DocShare and ToDo `validate`): a pay record is shared or assigned only to
  its person or the HR Head, never to everyone;
* `make_salary_slip_from_timesheet`: Frappe HR's own call builds a payslip for any timesheet the caller may read;
* the Employee Profile page's calls (`get_profile`, `get_bank_number` and the six that answer its private part):
  Frappe HR reads the bank details with `frappe.db.get_value`, which no permission level stops;
* `get_open_count`: the Employee record's dashboard counts its pay records without the hooks above;
* `setup` (after every migrate): the Employee record's pay fields move to permission level 1, which only the HR Head
  reads (`personal_data.setup` makes the rights); shares and open assignments of pay records made before are removed. Frappe's permission levels follow
  roles, not records, so a person's own values come through `my_pay_details` instead.

The hooks live in `custom_hr/pay_hooks.py`, which the app loads whether or not field attendance is switched on.
"""
import frappe

from erpnext_drive_integrations.custom_hr import personal_window

# The pay records, checked against Frappe HR v16.60.0 (1 December 2026). Each has an `employee` link and shows or
# changes pay: the Employee role reads (and on several, writes, creates or submits) all of them except Additional
# Salary (kept here so a later role change cannot open it). Left out: Gratuity, Full and Final Statement and Arrear
# (HR roles only), Payroll Entry (no `employee` link), Employee Advance (its Expense Approver, often the manager, must
# read it to approve it) and Overtime Slip (its Leave Approver must).
PAY_DOCTYPES = ('Salary Slip', 'Salary Structure Assignment', 'Additional Salary', 'Employee Tax Exemption Declaration',
                'Employee Tax Exemption Proof Submission', 'Employee Benefit Application', 'Employee Benefit Claim',
                'Employee Benefit Ledger', 'Salary Withholding', 'Employee Incentive', 'Retention Bonus',
                'Leave Encashment', 'Employee Promotion', 'Employee Other Income', 'Payroll Correction',
                'Bank Details Change Request')
# Owner, 27 December 2026: the HR Head only; HR User (the HR Exec) and an administrator do not see anyone's pay.
SEE_ALL = frozenset({'HR Manager'})
# What `my_pay_details` answers of a person's own Employee record. The levels of the fields: personal_rules.EMPLOYEE_LEVELS.
EMPLOYEE_PAY_FIELDS = ('ctc', 'salary_mode', 'bank_name', 'bank_ac_no', 'iban', 'ifsc_code')
PROFILE_LISTS = ('assets', 'asset_requests', 'documents')
PROFILE_BANK_PARTS = ('bank', 'bank_request', 'bank_decided')  # Frappe HR Employee Profile's `private` part


def sees_all(user):
    from erpnext_drive_integrations.custom_hr import personal_data
    return personal_data.sees_all(user)


def own_employees(user):
    return frappe.get_all('Employee', filters={'user_id': user}, pluck='name') if user and user != 'Guest' else []


def may_see(employee, user):
    """The person themselves or the HR Head (and `access.sees_people`)."""
    if not user or user == 'Guest':
        return False
    return sees_all(user) or (bool(employee) and employee in own_employees(user))


def query(user=None, doctype=None):
    """permission_query_conditions for PAY_DOCTYPES: nothing for who sees all; otherwise only one's own."""
    user = user or frappe.session.user
    if sees_all(user) or personal_window.live(user, 'pay'):   # the owner opened a window (setting up, migration)
        return ''
    table = f'`tab{doctype or "Salary Slip"}`'
    mine = own_employees(user)
    if not mine:
        return '1=0'
    return f"{table}.`employee` in ({', '.join(frappe.db.escape(name) for name in mine)})"


def has_permission(doc, ptype=None, user=None, debug=False, **kwargs):
    """has_permission for PAY_DOCTYPES, for every kind of access. Frappe treats any falsy answer as a refusal (v16
    `has_controller_permissions`), so this answers True where it does not object."""
    user = user or frappe.session.user
    return may_see(doc.get('employee'), user) or personal_window.live(user, 'pay')


def _pay_employee(doctype, name):
    if doctype not in PAY_DOCTYPES or not name:
        return None, False
    return frappe.db.get_value(doctype, name, 'employee'), True


def share_guard(doc, method=None):
    """DocShare.validate: a pay record is never shared with everyone, nor with anyone but its person, the HR Head or
    the admin."""
    employee, pay = _pay_employee(doc.get('share_doctype'), doc.get('share_name'))
    if not pay:
        return
    if doc.get('everyone') or not may_see(employee, doc.get('user')):
        frappe.throw('A pay record is shared only with its person or the HR Head.', frappe.PermissionError)


def assignment_guard(doc, method=None):
    """ToDo.validate (Assign To and Assignment Rules make ToDos and share the record): a pay record is assigned only to
    its person, the HR Head. Checked when an open assignment is made or handed to someone else, so
    closing or cancelling an old one always works."""
    if doc.get('status') not in (None, '', 'Open'):
        return
    is_new, changed = getattr(doc, 'is_new', None), getattr(doc, 'has_value_changed', None)
    if callable(is_new) and not is_new() and not (callable(changed) and changed('allocated_to')):
        return
    employee, pay = _pay_employee(doc.get('reference_type'), doc.get('reference_name'))
    if pay and doc.get('allocated_to') and not may_see(employee, doc.get('allocated_to')):
        frappe.throw('A pay record is assigned only to its person or the HR Head.', frappe.PermissionError)


def assignment_rule_guard(doc, method=None):
    """Assignment Rule.validate: a rule over pay records assigns to the HR Head only (it hands records of
    many people to each of its users)."""
    if doc.get('document_type') not in PAY_DOCTYPES:
        return
    others = sorted(row.get('user') for row in (doc.get('users') or []) if row.get('user') and not sees_all(row.get('user')))
    if others:
        frappe.throw('An assignment rule over pay records may only assign to the HR Head.',
                     frappe.PermissionError)


@frappe.whitelist()
def make_salary_slip_from_timesheet(source_name, target_doc=None):
    """Frappe HR's call, with the pay rule first: it builds a payslip (pay figures) for any timesheet the caller may
    read, and a manager reads their reports' timesheets."""
    employee = frappe.db.get_value('Timesheet', source_name, 'employee')
    if not may_see(employee, frappe.session.user):
        frappe.throw('Only the person or the HR Head may see this pay.', frappe.PermissionError)
    from hrms.payroll.doctype.salary_slip.salary_slip import make_salary_slip_from_timesheet as original
    return original(source_name, target_doc)


def _pay_first(employee):
    if not (may_see(employee, frappe.session.user) or personal_window.live(frappe.session.user, 'pay')):
        frappe.throw('Only the person or the HR Head may see this pay.', frappe.PermissionError)


@frappe.whitelist()
def get_current_salary(employee, on_date):
    """Frappe HR's call for the promotion form, with the pay rule first."""
    _pay_first(employee)
    from hrms.hr.doctype.employee_promotion.employee_promotion import get_current_salary as original
    return original(employee, on_date)


def _promotion(promotion):
    promotion = frappe.parse_json(promotion)
    _pay_first(promotion.get('employee') if isinstance(promotion, dict) else None)
    return promotion


@frappe.whitelist()
def get_revised_salary_details(promotion):
    """Frappe HR's sums on a promotion not saved yet, with the pay rule first."""
    promotion = _promotion(promotion)
    from hrms.hr.doctype.employee_promotion.employee_promotion import get_revised_salary_details as original
    return original(promotion)


@frappe.whitelist()
def calculate_revised_base(promotion):
    promotion = _promotion(promotion)
    from hrms.hr.doctype.employee_promotion.employee_promotion import calculate_revised_base as original
    return original(promotion)


PROFILE = 'hrms.hr.page.employee_profile.employee_profile'


def _profile_page():
    from hrms.hr.page.employee_profile import employee_profile
    return employee_profile


def strip_bank(private, employee):
    """The Employee Profile page's private part: nothing of it for whoever may not see this person's records (a manager, an
    administrator), and without the bank account and its change requests for HR User."""
    from erpnext_drive_integrations.custom_hr import personal_data
    if not isinstance(private, dict) or may_see(employee, frappe.session.user):
        return private
    if not personal_data.may_see(employee):
        return {part: [] if part in PROFILE_LISTS else {} for part in private}
    for part in PROFILE_BANK_PARTS:
        private.pop(part, None)
    return private


@frappe.whitelist()
def get_profile(employee=None):
    """Frappe HR's Employee Profile page, without the bank details (the account, its open and decided change requests)
    for anyone but the person, the HR Head."""
    page = _profile_page()
    profile = page.get_profile(employee)
    target = employee or page.get_user_employee()
    from erpnext_drive_integrations.custom_hr import personal_data
    if not personal_data.may_see(target):   # Frappe HR shows it to everyone who may read the record: a manager, an administrator
        profile.pop('private', None)
        if isinstance(profile.get('card'), dict) and not frappe.db.get_single_value('HR Settings', 'send_birthday_reminders'):
            profile['card']['birthday'] = None
    strip_bank(profile.get('private'), target)
    if not may_see(target, frappe.session.user) and isinstance(profile.get('can_review'), dict) \
            and 'Bank Details Change Request' in profile['can_review']:
        profile['can_review']['Bank Details Change Request'] = False
    return profile


def _refuse_left_out(page, values, employee):
    values = frappe.parse_json(values)
    page.can_manage_employee(employee)   # first whether they may change this record at all
    if not values or not isinstance(values, dict):
        return   # Frappe HR's call says what is wrong
    meta, readable = frappe.get_meta('Employee'), frappe.get_doc('Employee', employee).get_permlevel_access('read')
    masked = {df.fieldname for df in meta.get_masked_fields()}
    fields = [df for df in map(meta.get_field, sorted(values)) if df]
    left_out = [df.label or df.fieldname for df in fields if df.fieldname in masked or df.permlevel and df.permlevel not in readable]
    if left_out:
        frappe.throw(frappe._('You cannot change {0} here').format(', '.join(left_out)), frappe.PermissionError)


@frappe.whitelist(methods=['POST'])
def save_details(values, employee=None):
    """Frappe HR's call. A person corrects their own personal details (personal_data.OwnRecord); a value it would leave out without
    a word, because whoever sends it may not read the field, is refused in its own words, and nothing is saved."""
    page = _profile_page()
    before, frappe.flags.own_details = frappe.flags.get('own_details'), True
    try:
        _refuse_left_out(page, values, employee or page.get_user_employee())
        answer = page.save_details(values, employee)
    finally:
        frappe.flags.own_details = before
    if isinstance(answer, dict) and 'private' in answer:
        answer['private'] = strip_bank(answer['private'], employee or page.get_user_employee())
    return answer


@frappe.whitelist(methods=['POST'])
def upload_document(document_type, file_url, document_number=None, expiry_date=None, employee=None):
    page = _profile_page()
    return strip_bank(page.upload_document(document_type, file_url, document_number, expiry_date, employee),
                      employee or page.get_user_employee())


@frappe.whitelist(methods=['POST'])
def review_document(employee, document_type, status, remarks=None):
    # P172: verify only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('verify')
    return strip_bank(_profile_page().review_document(employee, document_type, status, remarks), employee)


@frappe.whitelist(methods=['POST'])
def request_document(employee, document_type, due_date=None):
    return strip_bank(_profile_page().request_document(employee, document_type, due_date), employee)


@frappe.whitelist(methods=['POST'])
def remove_document(document_type, employee=None):
    page = _profile_page()
    return strip_bank(page.remove_document(document_type, employee), employee or page.get_user_employee())


@frappe.whitelist(methods=['POST'])
def review_request(doctype, name, status, reason=None):
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(doctype, name)
    presence.guard('approve')
    employee = frappe.db.get_value(doctype, name, 'employee') if doctype and name else None
    return strip_bank(_profile_page().review_request(doctype, name, status, reason), employee)


PROFILE_CALLS = ('get_profile', 'get_bank_number', 'save_details', 'upload_document', 'review_document',
                 'request_document', 'remove_document', 'review_request')


@frappe.whitelist()
def get_bank_number(employee, request=None):
    """Frappe HR's call for the whole account number and IBAN, for the person, the HR Head only."""
    if not may_see(employee, frappe.session.user):
        frappe.throw('Only the person or the HR Head may see this bank account.', frappe.PermissionError)
    return _profile_page().get_bank_number(employee, request)


@frappe.whitelist()
def get_open_count(doctype, name, items=None):
    """Frappe's dashboard counts, without the pay records of someone else's Employee record (the counts are made
    without the permission hooks; the dashboard itself is cached for everyone, so it is left as it is)."""
    import json
    from frappe.desk.notifications import get_open_count as original
    if doctype == 'Employee' and not may_see(name, frappe.session.user):
        if items is None:
            items = [item for group in frappe.get_meta('Employee').get_dashboard_data().transactions
                     for item in group.get('items') or []]
        elif isinstance(items, str):
            items = json.loads(items)
        items = [item for item in items if item not in PAY_DOCTYPES]
    return original(doctype, name, items)


def setup():
    """After every migrate, after `personal_data.setup` (levels and rights), safe to run again: shares and open assignments of pay
    records to anyone the rule refuses, made before it, are removed, and assignment rules over pay doctypes that name such people
    are disabled (counts are logged, never names)."""
    removed = remove_old_shares()
    removed['assignment_rules'] = disable_old_assignment_rules()
    if any(removed.values()):
        frappe.logger('custom_hr').info(f'pay privacy: removed {removed["shares"]} share(s) and '
                                        f'{removed["assignments"]} open assignment(s) of pay records, disabled '
                                        f'{removed["assignment_rules"]} assignment rule(s)')
    return removed


def disable_old_assignment_rules():
    """Assignment rules over pay doctypes that name anyone but the HR Head (made before the rule):
    disabled, so they assign nothing more. Answers how many."""
    disabled = 0
    for name in frappe.get_all('Assignment Rule', filters={'document_type': ['in', list(PAY_DOCTYPES)], 'disabled': 0},
                               pluck='name', limit=10000):
        rule = frappe.get_doc('Assignment Rule', name)
        if any(row.get('user') and not sees_all(row.get('user')) for row in (rule.get('users') or [])):
            frappe.db.set_value('Assignment Rule', name, 'disabled', 1, update_modified=False)
            disabled += 1
    return disabled


def remove_old_shares():
    """Shares and open assignments of pay records that the rule refuses (made before it): removed."""
    shares = assignments = 0
    for row in frappe.get_all('DocShare', filters={'share_doctype': ['in', list(PAY_DOCTYPES)]},
                              fields=['name', 'share_doctype', 'share_name', 'user', 'everyone'], limit=100000):
        employee, _ = _pay_employee(row.share_doctype, row.share_name)
        if row.everyone or not may_see(employee, row.user):
            frappe.db.delete('DocShare', {'name': row.name})
            shares += 1
    for row in frappe.get_all('ToDo', filters={'reference_type': ['in', list(PAY_DOCTYPES)], 'status': 'Open'},
                              fields=['name', 'reference_type', 'reference_name', 'allocated_to'], limit=100000):
        employee, _ = _pay_employee(row.reference_type, row.reference_name)
        if row.allocated_to and not may_see(employee, row.allocated_to):
            # Frappe's own removal: the ToDo is cancelled and the record's list of assignees updated
            from frappe.desk.form.assign_to import _remove
            try:
                _remove(row.reference_type, row.reference_name, row.allocated_to, ignore_permissions=True)
            except frappe.LinkValidationError:   # the record or a person in it is gone: Frappe saves it no more, so it is closed directly
                frappe.db.set_value('ToDo', row.name, 'status', 'Cancelled', update_modified=False)
                frappe.get_doc('ToDo', row.name).update_in_reference()
            assignments += 1
    return {'shares': shares, 'assignments': assignments}


@frappe.whitelist(methods=['GET'])
def my_pay_details():
    """The signed-in person's own salary package and bank details, read-only (owner, decision 26: a person still sees
    their own). For the app's My HR and the Desk; never anyone else's."""
    user = frappe.session.user
    if not user or user == 'Guest':
        frappe.throw('Sign in first.', frappe.PermissionError)
    fields = ['name', 'employee_name', 'salary_currency', *EMPLOYEE_PAY_FIELDS]
    rows = frappe.get_all('Employee', filters={'user_id': user}, fields=fields, ignore_permissions=True, limit=5)
    return {'employees': [{('employee' if key == 'name' else key): row.get(key) for key in fields} for row in rows]}
