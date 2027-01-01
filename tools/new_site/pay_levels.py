"""P260: yearly pay and bank details of a person, asked for over the web by an HR Exec, by the manager and by a colleague: as a form, a list, a report and in the
history. Only the HR Head and the person see them. Rights that something else put on that level before the last migrate do not count. Made-up people."""
import json
import secrets

HEAD, EXEC, MANAGER, WORKER = 'head.pay@example.com', 'exec.pay@example.com', 'manager.pay@example.com', 'worker.pay@example.com'
NOW = {'ctc': '7654321', 'bank_ac_no': '50100987654321', 'iban': 'GB33BUKB20201555555555'}
BEFORE = {'ctc': '7111222', 'bank_ac_no': '50100111222333'}   # what the history holds
ADDRESS = {'manager': '11 Managers Lane', 'worker': '22 Workers Lane', 'colleague': '33 Colleagues Lane'}   # personal details
KEPT = ['HR Manager', 'Owner Records', 'Records Window Pay']

BEGIN = '''
import json, frappe
frappe.init(site="new.localhost"); frappe.connect()
from erpnext_drive_integrations.custom_hr import personal_data
def make(**values):
    doc = frappe.get_doc(values)
    doc.flags.ignore_validate = values["doctype"] != "User"
    doc.flags.ignore_mandatory = doc.flags.ignore_links = True
    doc.insert(ignore_permissions=True)
    return doc.name
def out(value):
    frappe.db.commit(); frappe.clear_cache()
    print("LOOK" + json.dumps(value, default=str))
def holders():
    return sorted(set(frappe.get_all("Custom DocPerm", filters={"parent": "Employee", "permlevel": 1}, pluck="role")))
'''

MAKE = '''
company = frappe.get_all("Company", order_by="creation asc", pluck="name")[0]
for user, roles in PEOPLE.items():
    make(doctype="User", email=user, first_name=user.split(".")[0], send_welcome_email=0, new_password=PASSWORD, roles=[{"role": r} for r in roles])
    frappe.db.set_value("User", user, "creation", frappe.utils.add_to_date(None, hours=-2), update_modified=False)   # no new account of this hour
common = dict(doctype="Employee", company=company, gender="Female", date_of_birth="1990-01-02", date_of_joining="2020-01-02", status="Active", salary_mode="Bank")
made = {}
for name, user, above in (("manager", MANAGER, None), ("worker", WORKER, "manager"), ("colleague", None, "manager")):
    made[name] = make(first_name="Pay " + name, employee_name="Pay " + name, user_id=user, reports_to=made.get(above), current_address=ADDRESS[name], marital_status="Single", **common, **NOW)
    make(doctype="Version", ref_doctype="Employee", docname=made[name], data=json.dumps({"changed": [[field, BEFORE[field], NOW[field]] for field in BEFORE]}))
put_back(); out(made)
'''

RIGHTS = '''
def put_back():
    """Rights on that level from somewhere else, and then what a migrate does."""
    for role in ("HR User", "Employee"):
        personal_data._right("Employee", role, 1, ("read", "write"))
    frappe.db.commit()
    personal_data.setup()
'''

END = '''
for name in MADE.values():
    frappe.db.set_value("Employee", name, {"status": "Left", "relieving_date": "2026-12-01", "user_id": None}, update_modified=False)
for user in PEOPLE:
    frappe.db.set_value("User", user, "enabled", 0, update_modified=False)
out(holders())
'''


def tried(check, in_the_site, browser):
    password = secrets.token_hex(12) + 'Aa!'
    people = {HEAD: ['HR Manager'], EXEC: ['HR User', 'Employee'], MANAGER: ['Employee', 'Leave Approver'], WORKER: ['Employee']}
    known = ''.join(f'{name} = {value!r}\n' for name, value in dict(PASSWORD=password, PEOPLE=people, MANAGER=MANAGER, WORKER=WORKER, NOW=NOW, BEFORE=BEFORE, ADDRESS=ADDRESS).items())
    made = in_the_site(BEGIN + known + RIGHTS + MAKE)
    head, hr, manager, worker = (browser(user, password) for user in (HEAD, EXEC, MANAGER, WORKER))
    hidden = [*NOW.values(), *BEFORE.values()]

    def ways(b, person):
        fields, mine = ['name', *NOW], json.dumps([['name', '=', person]])
        get = lambda path, **values: b.http.get(f'{b.web}{path}', params=values, timeout=60)
        return {
            'form and its history': get('/api/method/frappe.desk.form.load.getdoc', doctype='Employee', name=person),
            'history': get('/api/resource/Version', fields=json.dumps(['name', 'data']), filters=json.dumps([['docname', '=', person]])),
            'record': get(f'/api/resource/Employee/{person}'),
            'list': get('/api/resource/Employee', fields=json.dumps(fields), filters=mine),
            'list of everything': get('/api/resource/Employee', fields='["*"]', filters=mine),
            'one value': b.post('/api/method/frappe.client.get_value', doctype='Employee', fieldname=json.dumps(fields), filters=mine),
            'report view': b.post('/api/method/frappe.desk.reportview.get', doctype='Employee', filters=mine, fields=json.dumps([f'`tabEmployee`.`{each}`' for each in fields])),
            'export': b.post('/api/method/frappe.desk.reportview.export_query', doctype='Employee', file_format_type='CSV', title='Employee', filters=mine,
                             fields=json.dumps([f'`tabEmployee`.`{each}`' for each in fields])),
            'report of the pay': b.post('/api/method/frappe.desk.query_report.run', report_name='Employee CTC Break-up', filters=json.dumps({'employee': person})),
            'report of the people': b.post('/api/method/frappe.desk.query_report.run', report_name='Employee Information', filters='{}'),
            'page with the profile': get('/api/method/hrms.hr.page.employee_profile.employee_profile.get_profile', employee=person),
            'promotion': b.post('/api/method/hrms.hr.doctype.employee_promotion.employee_promotion.get_current_salary', employee=person, on_date='2026-12-01')}

    def shown(answers):
        return {way: [each for each in hidden if each in answer.text] for way, answer in answers.items()}

    seen = shown(ways(head, made['worker']))
    print('    the HR Head sees them by:', ', '.join(way for way, found in seen.items() if found))
    for way in ('form and its history', 'record', 'list', 'report view', 'promotion'):
        check(f'the HR Head, {way}: there', bool(seen[way]), seen)
    check('the HR Head, the history: what it was before', BEFORE['ctc'] in seen['form and its history'], seen)
    for who, b, person in (('an HR Exec', hr, 'worker'), ('the manager', manager, 'worker'), ('an employee, of a colleague', worker, 'colleague'),
                           ('an employee, of the manager', worker, 'manager')):
        answers = ways(b, made[person])
        for way, found in shown(answers).items():
            check(f'{who}, {way}: no pay and no bank details', not found, (found, answers[way].status_code))
        check(f'{who}, promotion: refused', answers['promotion'].status_code == 403, (answers['promotion'].status_code, answers['promotion'].text[-300:]))
        for field, value in NOW.items():
            answer = b.http.get(f'{b.web}/api/resource/Employee', params={'filters': json.dumps([[field, '=', value]])}, timeout=60)
            check(f'{who}: nobody is found by {field}', made[person] not in answer.text, (answer.status_code, answer.text[:300]))
        if who in ('an HR Exec', 'the manager'):
            check(f'{who} opens the person all the same', answers['record'].status_code == 200 and 'Pay worker' in answers['record'].text,
                  (answers['record'].status_code, answers['record'].text[-300:]))
            answer = b.rest('PUT', f'Employee/{made[person]}', bank_ac_no='1', ctc=1)
            print(f'    {who} sends other values: {answer.status_code}')
    answer = ways(worker, made['worker'])['form and its history']
    check('an employee sees the own bank account', answer.status_code == 200 and NOW['bank_ac_no'] in answer.text, (answer.status_code, answer.text[-300:]))
    stored = in_the_site(BEGIN + f'd = frappe.db.get_value("Employee", {made["worker"]!r}, {list(NOW)!r}); out([str(d[0]).split(".")[0], *d[1:]])')
    check('and they are stored as before', stored == list(NOW.values()), stored)
    own_page(check, in_the_site, hr, worker, made)
    left = in_the_site(BEGIN + known + f'MADE = {made!r}\n' + END)
    check('only the HR Head, the owner and a window for pay have rights on that level', left == KEPT, left)


def own_page(check, in_the_site, hr, worker, made):
    """Frappe HR's page with the profile: everybody's own is whole and can be corrected, a colleague's stays closed."""
    page = '/api/method/hrms.hr.page.employee_profile.employee_profile.'
    stored = lambda name: in_the_site(BEGIN + f'd = frappe.db.get_value("Employee", {made[name]!r}, ["current_address", "marital_status", "bank_ac_no"]); out(list(d))')
    told = lambda answer: (answer.status_code, answer.text[-400:])
    for who, sent in (('without a name', {}), ('by name', {'employee': made['worker']})):
        answer = worker.post(page + 'get_profile', **sent)
        mine = answer.json().get('message', {}).get('private', {}) if answer.status_code == 200 else {}
        check(f'the own page, {who}: the address', mine.get('contact', {}).get('current_address') == ADDRESS['worker'], told(answer))
        check(f'the own page, {who}: marital status and birth date', mine.get('personal', {}).get('marital_status') == 'Single'
              and mine['personal'].get('date_of_birth') == '1990-01-02', told(answer))
        check(f'the own page, {who}: the end of the bank account', str(mine.get('bank', {}).get('bank_ac_no')).endswith(NOW['bank_ac_no'][-4:]), told(answer))
    answer = worker.post(page + 'get_bank_number', employee=made['worker'])
    check('the own bank account in full', NOW['bank_ac_no'] in answer.text, told(answer))
    answer = worker.post(page + 'save_details', values=json.dumps({'current_address': '44 New Lane', 'marital_status': 'Married'}))
    check('the own details corrected, and the page shows them', answer.status_code == 200 and '44 New Lane' in answer.text, told(answer))
    check('and they are stored, the bank account as before', stored('worker') == ['44 New Lane', 'Married', NOW['bank_ac_no']], stored('worker'))
    answer = worker.post(page + 'save_details', values=json.dumps({'bank_ac_no': '1'}))
    check('the own bank account is not changed this way, and it says so', answer.status_code >= 400 and 'cannot change' in answer.text, told(answer))
    answer = worker.post(page + 'get_profile', employee=made['colleague'])
    check("a colleague's page: no personal details", ADDRESS['colleague'] not in answer.text and '"private"' not in answer.text, told(answer))
    for call, sent in (('save_details', {'values': json.dumps({'current_address': '55 Other Lane'})}), ('get_bank_number', {})):
        answer = worker.post(page + call, employee=made['colleague'], **sent)
        check(f"a colleague's, {call}: refused", answer.status_code == 403, told(answer))
    answer = hr.post(page + 'save_details', employee=made['colleague'], values=json.dumps({'bank_ac_no': '1'}))
    check('an HR Exec changes no bank account this way, and it says so', answer.status_code == 403 and 'cannot change' in answer.text, told(answer))
    check("the colleague's are as before", stored('colleague') == [ADDRESS['colleague'], 'Single', NOW['bank_ac_no']], stored('colleague'))


def put_rights(in_the_site):
    """Before the next migrates: the same rights from somewhere else once more."""
    in_the_site(BEGIN + 'for role in ("HR User", "Employee"):\n    personal_data._right("Employee", role, 1, ("read", "write"))\nout(holders())')


def after_migrate(check, in_the_site):
    left = in_the_site(BEGIN + 'out(holders())')
    check('after the migrate only the HR Head, the owner and a window for pay have rights on the pay level', left == KEPT, left)
