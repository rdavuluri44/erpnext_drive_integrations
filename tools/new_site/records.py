"""P403: no administrator reads salary, tax, bank, identity, health or family data in ANY app we install; tried on the real site.

`look_at` first asks the site itself: which record types with such a field or an employee may the first administrator read? Each must be on
the reviewed list below, with its reason, so one that comes with a new app or version stops the run until somebody has looked at it. Then it
makes tax papers with made-up figures and asks for them over the web by list, form, report, export and link field.
"""
import json
import secrets

HEAD, PAYROLL, SITE = 'head@example.com', 'payroll@example.com', 'new.localhost'
PAN, AMOUNT = 'ABCPX1234Q', '9876543'
PAPERS = ('Form 16', 'TDS Return', 'TDS Challan')

# Read by the first administrator, field by field, looked at on 27 December 2026. A field that is not here stops the run.
REVIEWED = {
    # Who does or keeps something at work.
    'Asset': 'custodian', 'Asset Movement': 'assets.from_employee assets.to_employee', 'Authorization Rule': 'to_emp', 'Call Log': 'call_received_by',
    'Delivery Trip': 'employee', 'Downtime Entry': 'operator', 'Employee Group': 'employee_list.employee', 'Job Card': 'employee.employee time_logs.employee',
    'Sales Person': 'employee', 'Serial No': 'employee', 'Supplier Scorecard': 'employee standings.employee_link', 'Supplier Scorecard Standing': 'employee_link',
    'Vehicle': 'employee', 'Vehicle Log': 'employee', 'Field Assignment Event': 'employee', 'Field Shift Allocation': 'employee',
    'Field Team Request': 'employee', 'Field Worker Assignment': 'employee', 'Phone Number Check': 'employee', 'Field Face Reregistration': 'employee',
    'Field Attendance Exception': 'employee',
    # The company's own settings and amounts; a word that only looks like pay, or like a relative (the family of a file: pdf, jpeg).
    'File Kind': 'family',
    'Cheque Print Template': 'acc_pay_dist_from_top_edge acc_pay_dist_from_left_edge', 'Department': 'payroll_cost_center', 'Gender': 'gender',
    'GSTIN': 'last_pan_used_for_gstr', 'Overtime Type': 'overtime_salary_component applicable_salary_component applicable_salary_component.salary_component',
    'POS Invoice': 'payment_schedule.base_payment_amount', 'Purchase Invoice': 'payment_schedule.base_payment_amount',
    'Purchase Order': 'payment_schedule.base_payment_amount', 'Quotation': 'items.gross_profit payment_schedule.base_payment_amount',
    'Sales Order': 'items.gross_profit payment_schedule.base_payment_amount', 'Packing Slip': 'gross_weight_pkg gross_weight_uom',
    'Purchase Receipt': 'gate_gross_weight',   # P418: the full truck on the weighbridge
    'Payroll Settings': 'payroll_based_on daily_wages_fraction_for_half_day esic_registration_number tds_api_key tds_api_secret tds_api_version '
                        'tds_access_token tds_token_expiry company_payroll_settings.esic_registration_number',
    'Phone App Settings': 'payslips apple_pay_limit pay_resend_after_rollback', 'Project': 'gross_margin per_gross_margin', 'RQ Worker': 'birth_date',
    'Tax Withholding Category': 'tds_section', 'Job Opening': 'salary_per', 'Job Opening Template': 'salary_per',
    # How somebody is addressed, and what an administrator sees of an employee.
    'Contact': 'gender', 'Lead': 'gender', 'User': 'gender', 'Employee': 'gender reports_to salary_currency payroll_cost_center',
    # Open to a question: another firm's or a post's, or somebody's outside the kinds we protect.
    'Appraisal Cycle': 'appraisees.employee', 'Company': 'responsible_person_pan pan default_payroll_payable_account', 'Customer': 'gender pan',
    'Employee Grade': 'default_salary_structure default_base_pay', 'Job Requisition': 'expected_compensation requested_by', 'Lower Deduction Certificate': 'pan_no',
    'PAN': 'pan pan_status', 'Phone Sign-up Request': 'employee', 'Presence Incident': 'employee', 'Supplier': 'gender pan',
    'Vendor Onboarding': 'pan ifsc bank_account_no'}

OPEN = '''
import json, re, frappe
frappe.init(site=%(site)r); frappe.connect()
found = {}
what = re.compile(r"salary|payroll|payslip|(^|_)pay($|_)|wage|(^|_)tds(_|$)|iban|ifsc|account_no|(^|_)pan(_|$)|aadha|health|blood|medical|insurance_no|family|spouse|nominee|birth|marital|religio|passport|(^|_)uan(_|$)|(^|_)esic?(_|$)|gross_|(^|_)ctc(_|$)|compensation|base_pay|gender", re.I)
from erpnext_drive_integrations.custom_hr import personal_rules as rules
conditions, asked = frappe.get_hooks("permission_query_conditions"), frappe.get_hooks("has_permission")
frappe.set_user(%(user)r)
roles = set(frappe.get_roles())
for doctype in frappe.get_all("DocType", filters={"istable": 0}, pluck="name"):
    try:
        meta = frappe.get_meta(doctype)
        if not (frappe.has_permission(doctype, "read") or frappe.has_permission(doctype, "select")):
            continue
        levels = {int(l) for l in meta.get_permlevel_access("read")} | {0}
    except Exception as wrong:
        found[doctype] = [["cannot be looked at: " + str(wrong)[:80]], ""]
        continue
    hits = []
    for where, m in [("", meta)] + [(t.fieldname + ".", frappe.get_meta(t.options)) for t in meta.get_table_fields() if int(t.permlevel or 0) in levels]:
        for f in m.fields:
            if f.fieldtype in ("Section Break", "Column Break", "Tab Break", "HTML", "Check", "Table", "Heading", "Button") or int(f.permlevel or 0) not in levels:
                continue
            if f.options == "Employee" and f.fieldtype == "Link" or what.search(f.fieldname):
                hits.append(where + f.fieldname)
    # Kept row by row by our own code, which the tests of personal data cover: only its presence is checked here.
    if hits and not (doctype in rules.RIGHTS | set(rules.OF_A_PARTY) and conditions.get(doctype) and asked.get(doctype)):
        found[doctype] = [hits, "/".join(sorted({p.role for p in meta.permissions if (p.read or p.select) and p.role in roles}))]
print("LOOK" + json.dumps({"open": found, "roles": sorted(roles)}))
'''

MAKE = '''
import json, frappe
from frappe.utils import now
frappe.init(site=%(site)r); frappe.connect()
company = frappe.get_all("Company", pluck="name")[0]
year = frappe.get_all("Fiscal Year", pluck="name")[0]
def make(**values):
    doc = frappe.get_doc(values)
    doc.flags.ignore_validate = values["doctype"] != "User"   # an account keeps its password in validate
    doc.flags.ignore_mandatory = doc.flags.ignore_links = True
    doc.insert(ignore_permissions=True)
    return doc.name
for user, role in ((%(head)r, "HR Manager"), (%(payroll)r, "Payroll Manager")):
    make(doctype="User", email=user, first_name=user.split("@")[0], send_welcome_email=0, new_password=%(password)r, roles=[{"role": role}])
person = make(doctype="Employee", first_name="Marked", employee_name="Marked", company=company, gender="Female", date_of_birth="1990-01-02",
              date_of_joining="2020-01-02", status="Active", pan_number=%(pan)r, uan_number=%(amount)r, esic_card_no=%(amount)r, bank_ac_no=%(amount)r, bank_name="Bank", salary_mode="Bank")
def before(about, name, data):
    make(doctype="Version", ref_doctype=about, docname=name, data=data if isinstance(data, str) else json.dumps(data))
# Not at work: an active person without an account needs a site and a supervisor before anybody can save the record (guards.validate_employee).
kept = make(doctype="Employee", first_name="Kept", employee_name="Kept", company=company, gender="Female", date_of_birth="1990-01-02", date_of_joining="2020-01-02", status="Inactive")
before("Employee", kept, {"changed": [["employee_name", "Called before", "Kept"], ["pan_number", "EARLIER-" + %(pan)r, "x"]],
                            "added": [["documents", {"document_number": "ROW-ADDED-" + %(pan)r}]], "removed": [["documents", {"document_number": "ROW-REMOVED-" + %(pan)r}]],
                            "row_changed": [["documents", 0, "row", [["document_number", "ROW-CHANGED-" + %(pan)r, "x"]]]]})
before("Employee", kept, "broken " + %(pan)r)
before("User", %(first)r, {"changed": [["first_name", "Called before", "First"], ["birth_date", "EARLIER-" + %(pan)r, "x"]]})
back = make(doctype="TDS Return", company=company, financial_year=year, quarter="Q4", form_type="24Q", return_type="Original", tan="ABCD12345E", total_amount_paid=%(amount)s,
            deductees=[{"employee": person, "employee_name": "Marked", "pan": %(pan)r, "amount_paid": %(amount)s, "tax_deducted": %(amount)s}])
paper = make(doctype="Form 16", company=company, financial_year=year, employee=person, employee_name="Marked", pan=%(pan)r, tds_return=back, gross_salary=%(amount)s)
paid = make(doctype="TDS Challan", company=company, financial_year=year, quarter="Q4", bsr_code="1234567", challan_serial_no="1", deposit_amount=%(amount)s, tan="ABCD12345E")
request = make(doctype="Integration Request", integration_request_service="Sandbox", request_description="x", reference_doctype="Form 16", reference_docname=paper,
               status="Completed", data=json.dumps({"pan": %(pan)r}))
seen = make(doctype="Access Log", user=%(head)r, method="PDF", file_type="PDF", page="<table><td>%(amount)s</td></table>", timestamp=now())
file = make(doctype="File", file_name="form16.txt", content=%(pan)r, attached_to_doctype="Form 16", attached_to_name=paper, is_private=1)
frappe.db.commit()
rights = {t: {r.role: r.permlevel for r in frappe.get_all("Custom DocPerm", filters={"parent": t, "read": 1}, fields=["role", "permlevel"])} for t in %(papers)r}
print("LOOK" + json.dumps({"Employee": person, "kept": kept, "Form 16": paper, "TDS Return": back, "TDS Challan": paid, "Integration Request": request,
                           "Access Log": seen, "File": file, "url": frappe.db.get_value("File", file, "file_url"), "rights": rights}))
'''


def look_at(first, user, check, in_the_site, browser):
    found = in_the_site(OPEN % {'site': SITE, 'user': user})
    new = {}
    for each, (fields, roles) in sorted(found['open'].items()):
        if left := set(fields) - set(REVIEWED.get(each, '').split()):
            new[each] = sorted(left)
            print('    OPEN', each, '|', ', '.join(sorted(left))[:300], '| by', roles[:200])
    check('every record type with such data that the administrator reads was looked at', not new, sorted(new))
    gone = {'Payroll Manager', 'Online Payments Authorizer', 'Bank Account Manager', 'Bank Account User', 'RazorpayX Integration Manager', 'Accounts User',
            'Accounts Manager', 'HR Manager', 'HR User', 'Field Supervisor', 'Leave Approver', 'Expense Approver'} & set(found['roles'])
    check('the first administrator holds no role that opens pay, payments or people', not gone, sorted(gone))

    password = secrets.token_hex(12) + 'Aa!'
    made = in_the_site(MAKE % {'site': SITE, 'first': user, 'head': HEAD, 'payroll': PAYROLL, 'password': password, 'pan': PAN, 'amount': AMOUNT, 'papers': PAPERS})
    print('    who reads the tax papers:', json.dumps(made['rights']))
    head, payroll = browser(HEAD, password), browser(PAYROLL, password)

    def told(answer):
        """Whether an answer carries a marked value, or the name of a paper it was not asked for."""
        return PAN in answer.text or AMOUNT in answer.text or 'F16-' in answer.text or 'ABCD12345E' in answer.text

    check('the administrator is signed in while asking', first.who() == user, first.who())
    for kind in PAPERS:
        field = {'Form 16': 'gross_salary', 'TDS Return': 'total_amount_paid', 'TDS Challan': 'deposit_amount'}[kind]
        fields = json.dumps(['name', field])
        ways = {
            'list': lambda b: b.http.get(f'{b.web}/api/resource/{kind}', params={'fields': fields}, timeout=60),
            'form': lambda b: b.http.get(f'{b.web}/api/method/frappe.desk.form.load.getdoc', params={'doctype': kind, 'name': made[kind]}, timeout=60),
            'one value': lambda b: b.post('/api/method/frappe.client.get_value', doctype=kind, fieldname=field, filters='{}'),
            'report view': lambda b: b.post('/api/method/frappe.desk.reportview.get', doctype=kind, fields=json.dumps([f'`tab{kind}`.`name`', f'`tab{kind}`.`{field}`'])),
            'export': lambda b: b.post('/api/method/frappe.desk.reportview.export_query', doctype=kind, file_format_type='CSV', title=kind,
                                       fields=json.dumps([f'`tab{kind}`.`name`', f'`tab{kind}`.`{field}`'])),
            'link field': lambda b: b.post('/api/method/frappe.desk.search.search_link', doctype=kind, txt='', reference_doctype='ToDo')}
        for way, ask in ways.items():
            answer = ask(first)
            # The question itself comes back in a refusal; only what the site adds counts.
            text = answer.text.replace(made[kind], '') if way == 'form' and answer.status_code >= 400 else answer.text
            answer = type('Answer', (), {'text': text, 'status_code': answer.status_code})
            check(f'{kind}, {way}: nothing for the administrator', not told(answer) and made[kind] not in text, (answer.status_code, text[:400]))
        for who, b in (('HR Head', head), ('Payroll Manager', payroll)):
            answer = ways['form'](b)
            check(f'{kind}, form: the {who} reads it', answer.status_code == 200 and AMOUNT in answer.text, (answer.status_code, answer.text[-300:]))
            answer = ways['list'](b)
            check(f'{kind}, list: the {who} reads it', AMOUNT in answer.text, (answer.status_code, answer.text[-300:]))

    rows = first.http.get(f'{first.web}/api/resource/TDS Return Deductee', params={'parent': 'TDS Return', 'fields': '["pan"]'}, timeout=60)
    check('the rows of a TDS Return: nothing for the administrator', PAN not in rows.text, rows.text[:300])
    for report in ('ESIC Register', 'Employee Provident Fund Register', 'Bank Mandate Report', 'Income Tax Deductions', 'Salary Register'):
        answer = first.post('/api/method/frappe.desk.query_report.run', report_name=report, filters='{}')
        check(f'report {report}: refused to the administrator', answer.status_code == 403, (answer.status_code, answer.text[:300]))
    for kind in ('Employee', 'Integration Request', 'Access Log', 'File'):
        for path in (f'{kind}/{made[kind]}', kind):
            answer = first.http.get(f'{first.web}/api/resource/{path}', params={} if '/' in path else {'fields': '["*"]'}, timeout=60)
            check(f'{path.split("/")[0]}{", list" if path == kind else ""}: no tax or bank value for the administrator', not told(answer), answer.text[:600])
    check('a tax paper as a file: refused to the administrator', first.get(made['url']).status_code in (403, 404), made['url'])
    check('and was still signed in at the end', first.who() == user, first.who())
    answer = first.http.get(f'{first.web}/api/resource/Employee/{made["Employee"]}', timeout=60)
    check('the administrator reads the name on the employee', answer.status_code == 200 and 'Marked' in answer.text, answer.text[-300:])
    answer = head.http.get(f'{head.web}/api/resource/Employee/{made["Employee"]}', timeout=60)
    check('the HR Head sees them on the employee', PAN in answer.text and AMOUNT in answer.text, answer.text[-600:])
    earlier(first, head, user, made['kept'], told, check)
    EMPLOYEE.append(made['Employee'])
    tick(first, made['Employee'], check, in_the_site)
    doors(first, head, made['Employee'], check)


def earlier(first, head, user, employee, told, check):
    """The versions beside a form, which Frappe cuts by the levels of the fields: at opening and in the answer to a save."""
    def opened(b, kind, name):
        return b.http.get(f'{b.web}/api/method/frappe.desk.form.load.getdoc', params={'doctype': kind, 'name': name}, timeout=60)

    def saved(b, answer, **values):
        doc = {**answer.json()['docs'][0], **values, '__unsaved': 1}
        return b.post('/api/method/frappe.desk.form.save.savedocs', doc=json.dumps(doc), action='Save')

    for kind, name in (('Employee', employee), ('User', user)):
        answer = opened(first, kind, name)
        check(f'{kind}, opened: the administrator sees the earlier name and no earlier hidden value', answer.status_code == 200 and 'Called before' in answer.text
              and not told(answer), (answer.status_code, answer.text[-600:]))
    answer = saved(first, answer, bio='Changed on the form')
    check('User, saved: the same in the answer', answer.status_code == 200 and 'Called before' in answer.text and not told(answer), (answer.status_code, answer.text[-900:]))
    answer = saved(first, opened(first, 'Employee', employee))
    print('    an employee saved by the administrator:', answer.status_code)
    check('Employee, saved or refused: no hidden value in the answer', not told(answer), (answer.status_code, answer.text[-900:]))
    marks = ('Called before', *(mark + PAN for mark in ('EARLIER-', 'ROW-ADDED-', 'ROW-REMOVED-', 'ROW-CHANGED-')))
    answer = opened(head, 'Employee', employee)
    check('Employee, opened: the HR Head sees every earlier value', all(mark in answer.text for mark in marks), (answer.status_code, [m for m in marks if m not in answer.text]))
    answer = saved(head, answer)
    check('Employee, saved: the HR Head too', answer.status_code == 200 and all(mark in answer.text for mark in marks),
          (answer.status_code, [m for m in marks if m not in answer.text], answer.text[-600:]))


TICKED = '''
import json, frappe
frappe.init(site=%(site)r); frappe.connect()
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.utils.global_search import rebuild_for_doctype, sync_global_search
if %(tick)r:      # as a site may have them from before: two ticks, and the fields of Italy as ERPNext makes them
    make_property_setter("Employee", "uan_number", "in_global_search", 1, "Check")
    frappe.db.set_value("Custom Field", "Employee-pan_number", {"in_global_search": 1, "in_preview": 1})
    for field, path in (("bank_account_no", "bank_account.bank_account_no"), ("bank_account_iban", "bank_account.iban")):
        frappe.db.set_value("Custom Field", "Payment Schedule-" + field, {"fetch_from": path, "read_only": 1})
    make_property_setter("User", None, "search_fields", "full_name, birth_date", "Data", for_doctype=True)
    frappe.db.set_value("Employee", %(employee)r, "personal_email", "marked.private@example.com")
    frappe.clear_cache()
    sync_global_search(); rebuild_for_doctype("Employee")
frappe.db.commit()
meta = frappe.get_meta("Employee")
from erpnext_drive_integrations.custom_hr import personal_doors
print("LOOK" + json.dumps({"stored": personal_doors.stored(), "told": frappe.db.count("Activity Log", {"subject": ["like", "%%settings from before show hidden%%"]}), "index": "".join(str(r[0]) for r in frappe.db.sql("select content from __global_search where doctype='Employee'")),
    "ticks": [f.fieldname for f in meta.fields if f.in_global_search], "pan": frappe.db.get_value("Custom Field", "Employee-pan_number", ["in_global_search", "in_preview", "permlevel"]),
    "italy": frappe.get_all("Custom Field", filters={"dt": "Payment Schedule", "fetch_from": ["like", "bank_account.%%"], "fieldname": ["in", ["bank_account_no", "bank_account_iban"]]}, pluck="name")}))
'''


def doors(first, head, employee, check):
    """Frappe's own forms that read a whole record on their own (custom_hr/personal_doors.py)."""
    def refused(what, answer):
        check(f'{what}: refused to the administrator', answer.status_code == 403 and 'server_only' in answer.text, (answer.status_code, answer.text[-500:]))

    def of_a_form(doc, method, b=first, **args):
        return b.post('/api/method/run_doc_method', docs=json.dumps(doc), method=method, args=json.dumps(args))

    def opened(kind, **values):
        """A settings form as the Desk opens and changes it."""
        answer = first.http.get(f'{first.web}/api/method/frappe.desk.form.load.getdoc', params={'doctype': kind, 'name': kind}, timeout=60)
        return {**answer.json()['docs'][0], '__unsaved': 1, **values}

    series = 'X.-.pan_number.-.####'
    answer = of_a_form(opened('Document Naming Settings', transaction_type='Employee', try_naming_series=series), 'preview_series')
    check('the preview of a series works and shows no record', answer.status_code == 200 and '0001' in answer.text and PAN not in answer.text, (answer.status_code, answer.text[-500:]))
    refused('a name made of the PAN', first.rest('POST', 'Property Setter', doctype_or_field='DocType', doc_type='Employee', property='autoname', value=series, property_type='Data'))
    refused('a series with the PAN', first.rest('POST', 'Property Setter', doctype_or_field='DocField', doc_type='Employee', field_name='naming_series', property='options',
                                                 value=series, property_type='Text'))
    refused('a naming rule for employees', first.rest('POST', 'Document Naming Rule', document_type='Employee', prefix='E-.pan_number.-', prefix_digits=5))
    answer = first.rest('POST', 'Document Naming Rule', document_type='ToDo', prefix='T-', prefix_digits=5)
    check('a naming rule for ordinary records is still made', answer.status_code == 200, (answer.status_code, answer.text[-500:]))
    note = {'doctype': 'Notification', 'name': 'new', '__islocal': 1, '__unsaved': 1, 'subject': '{{ doc.pan_number }}', 'message': '{{ doc.pan_number }}', 'channel': 'Email',
            'condition_type': 'Python', 'condition': "doc.pan_number > 'A'", 'document_type': 'Employee', 'event': 'New'}
    for call in ('preview_message', 'preview_subject', 'preview_meets_condition'):
        refused(f'a notification never saved, {call}', of_a_form(note, call, preview_document=employee))
    hook = {'doctype': 'Webhook', 'name': 'new', '__islocal': 1, '__unsaved': 1, 'webhook_doctype': 'Employee', 'webhook_docevent': 'on_update', 'request_url': 'https://example.com',
            'request_structure': 'JSON', 'webhook_json': '{"x": "{{ doc.pan_number }}"}', 'condition': "doc.pan_number > 'A'"}
    for call in ('preview_request_body', 'preview_meets_condition'):
        refused(f'a web hook never saved, {call}', of_a_form(hook, call, preview_document=employee))
    refused('Audit Trail', of_a_form(opened('Audit Trail', doctype_name='Employee', document=employee), 'compare_document'))
    call = '/api/method/frappe.desk.doctype.dashboard_chart.dashboard_chart.get'
    heat = {'name': 'x', 'chart_name': 'x', 'type': 'Heatmap', 'chart_type': 'Sum', 'document_type': 'Employee', 'based_on': 'creation', 'value_based_on': 'ctc', 'filters_json': '[]'}
    refused('a heatmap over the pay of employees', first.post(call, chart=json.dumps(heat)))
    answer = first.post(call, no_cache=1, chart=json.dumps(dict(heat, chart_type='Count', document_type='ToDo', value_based_on='')))
    check('a heatmap of ordinary records still works', answer.status_code == 200, (answer.status_code, answer.text[-500:]))
    after = {'doctype': 'Employee', 'value': employee, 'prev': 0}
    answer = first.post('/api/method/frappe.desk.form.utils.get_next', sort_field='pan_number', **after)      # Frappe's own rule since 16.68
    check('the next employee by PAN: refused to the administrator', answer.status_code == 403, (answer.status_code, answer.text[-500:]))
    answer = first.post('/api/method/frappe.desk.form.utils.get_next', filters=json.dumps([['Employee', 'pan_number', 'like', PAN[:3] + '%']]), **after)
    check('the next employee among those with a PAN: refused to the administrator', answer.status_code == 403, (answer.status_code, answer.text[-500:]))
    answer = first.post('/api/method/frappe.desk.form.utils.get_next', **after)
    check('the next employee still opens', answer.status_code == 200, (answer.status_code, answer.text[-500:]))
    refused('the data of somebody else', first.rest('POST', 'Personal Data Download Request', user=HEAD))
    answer = first.post('/api/method/frappe.desk.reportview.get', doctype='RQ Job', fields=json.dumps(['name', 'arguments']))
    jobs = answer.json().get('message') or {}
    print('    jobs listed:', len(jobs.get('values') or []) if isinstance(jobs, dict) else jobs)
    check('the list of jobs opens and shows no arguments', answer.status_code == 200 and 'kwargs' not in answer.text
          and all(None in row for row in (jobs.get('values') or [] if isinstance(jobs, dict) else [])), (answer.status_code, answer.text[-500:]))
    answer = first.rest('POST', 'Letter Head', letter_head_name='Trial', source='HTML', content='<p>PRINTED {{ doc.employee_name }} {{ doc.pan_number }}</p>')
    check('the administrator writes a letter head', answer.status_code == 200, (answer.status_code, answer.text[-500:]))
    sheet = lambda b: b.post('/api/method/frappe.www.printview.get_html_and_style', doc='Employee', name=employee, letterhead='Trial', no_letterhead=0)
    answer = sheet(first)
    check('an employee printed by the administrator: the name, not the PAN', answer.status_code == 200 and 'PRINTED Marked' in answer.text and PAN not in answer.text
          and AMOUNT not in answer.text, (answer.status_code, answer.text[-800:]))
    answer = sheet(head)
    check('printed by the HR Head: with the PAN', 'PRINTED Marked ' + PAN in answer.text, (answer.status_code, answer.text[-800:]))


EMPLOYEE = []


def ticked_before(check, in_the_site):
    """A site that has such ticks already, and the fields of Italy that copy."""
    now = in_the_site(TICKED % {'site': SITE, 'employee': EMPLOYEE[0], 'tick': True})
    check('the trial itself: with the ticks the index does hold the numbers', PAN in now['index'] and AMOUNT in now['index'] and len(now['italy']) == 2, now)


def gone_after(check, in_the_site):
    now = in_the_site(TICKED % {'site': SITE, 'employee': EMPLOYEE[0], 'tick': False})
    check('after the migrate the index holds no hidden value, and still the name', not any(each in now['index'] for each in (PAN, AMOUNT, 'marked.private'))
          and 'Marked' in now['index'], now)
    check('no hidden field is ticked, and the PAN has its level', not {'uan_number', 'pan_number', 'personal_email'} & set(now['ticks']) and list(now['pan']) == [0, 0, 1], now)
    check('the fields of Italy copy no account number any more', now['italy'] == [], now['italy'])
    check('the one setting from before is still there, nothing of the apps is taken for one, and the record was told once',
          now['stored'] == ['Property Setter User-main-search_fields'] and now['told'] == 1, (now['stored'], now['told']))


def tick(first, employee, check, in_the_site):
    """An administrator tries to have a hidden value shown by the search, in every way Frappe has for a field."""
    import requests
    def refused(what, answer):
        check(f'{what}: refused to the administrator', answer.status_code == 403 and 'server_only' in answer.text, (answer.status_code, answer.text[-500:]))

    def save_form(change):
        """Customize Form as the Desk sends it."""
        doc = {'doctype': 'Customize Form', 'name': 'Customize Form', 'doc_type': 'Employee', '__unsaved': 1}
        answer = first.post('/api/method/run_doc_method', docs=json.dumps(doc), method='fetch_to_customize')
        doc = next(each for each in answer.json()['docs'] if each['doctype'] == 'Customize Form')
        for row in doc['fields']:
            row.update(change.get(row.get('fieldname')) or {})
        return first.post('/api/method/run_doc_method', docs=json.dumps(doc), method='save_customization')

    for flag in ('in_global_search', 'in_preview', 'in_list_view', 'in_standard_filter'):
        refused(f'{flag} on the PAN', first.rest('PUT', 'Custom Field/Employee-pan_number', **{flag: 1}))
        refused(f'{flag} on the PAN by Property Setter', first.rest('POST', 'Property Setter', doctype_or_field='DocField', doc_type='Employee', field_name='pan_number',
                                                                      property=flag, value='1', property_type='Check'))
    refused('the PAN in the search by Customize Form', save_form({'pan_number': {'in_global_search': 1}}))
    refused('the private mail address, by Customize Form', save_form({'personal_email': {'in_global_search': 1}}))
    refused('a computed field that repeats the PAN', first.rest('POST', 'Custom Field', dt='Employee', fieldname='custom_repeat', label='Repeat', fieldtype='Data',
                                                                 is_virtual=1, options='doc.pan_number'))
    # Frappe writes a custom field that no app made past every hook from there.
    in_the_site('import frappe; frappe.init(site=%r); frappe.connect(); frappe.db.set_value("Custom Field", "Employee-uan_number", "is_system_generated", 0); '
                'frappe.db.commit(); frappe.clear_cache(); print("LOOK1")' % SITE)
    refused('a custom field of nobody\'s app, by Customize Form', save_form({'uan_number': {'in_global_search': 1}}))
    refused('its level, by Customize Form', save_form({'uan_number': {'permlevel': 0}}))
    answer = save_form({'department': {'bold': 1}})
    check('the administrator still changes the form of an employee', answer.status_code == 200, (answer.status_code, answer.text[-600:]))
    in_the_site('import frappe; frappe.init(site=%r); frappe.connect(); from frappe.utils.global_search import sync_global_search as s, rebuild_for_doctype as r; '
                's(); r("Employee"); frappe.db.commit(); print("LOOK1")' % SITE)
    found = lambda text: first.http.get(f'{first.web}/api/method/frappe.utils.global_search.search', params={'text': text}, timeout=60).text
    check('the search finds the employee by name', employee in found('Marked'), found('Marked')[:500])
    for text in (PAN, AMOUNT):
        check('the search finds no employee by a hidden number', employee not in found(text) and AMOUNT not in found(text).replace(text, ''), found(text)[:500])
    check('and the name brings no hidden number with it', PAN not in found('Marked') and AMOUNT not in found('Marked'), found('Marked')[:500])
