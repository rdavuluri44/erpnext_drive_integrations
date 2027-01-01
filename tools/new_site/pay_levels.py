"""P260: yearly pay and bank details of a person, asked for over the web by an HR Exec, by the manager and by a colleague: as a form, a list, a report and in the
history. Only the HR Head and the person see them. Rights that something else put on that level before the last migrate do not count. Made-up people."""
import json
import secrets

HEAD, EXEC, MANAGER, WORKER = 'head.pay@example.com', 'exec.pay@example.com', 'manager.pay@example.com', 'worker.pay@example.com'
OTHER = 'colleague.pay@example.com'
PROMOTED = ('8123456', '8234567')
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
for name, user, above in (("manager", MANAGER, None), ("worker", WORKER, "manager"), ("colleague", OTHER, "manager")):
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
    people = {HEAD: ['HR Manager'], EXEC: ['HR User', 'Employee'], MANAGER: ['Employee', 'Leave Approver'], WORKER: ['Employee'], OTHER: ['Employee']}
    known = ''.join(f'{name} = {value!r}\n' for name, value in dict(PASSWORD=password, PEOPLE=people, MANAGER=MANAGER, WORKER=WORKER, OTHER=OTHER, NOW=NOW, BEFORE=BEFORE, ADDRESS=ADDRESS).items())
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
    answer = worker.rest('POST', 'Leave Ledger Entry', employee=made['worker'], leaves=1, from_date='2026-12-01', to_date='2026-12-31')
    check('an employee writes nothing into the leave ledger', answer.status_code == 403, (answer.status_code, answer.text[-300:]))
    own_page(check, in_the_site, hr, manager, worker, made)
    promotion(check, head, (('an HR Exec', hr), ('the manager', manager), ('a colleague', browser(OTHER, password))), made['worker'])
    left = in_the_site(BEGIN + known + f'MADE = {made!r}\n' + END)
    check('only the HR Head, the owner and a window for pay have rights on that level', left == KEPT, left)


def promotion(check, head, others, person):
    """A promotion the HR Head saved and corrected: nobody else meets its figures, in no way of looking."""
    answer = head.rest('POST', 'Employee Promotion', employee=person, promotion_date='2026-12-01', revised_ctc=int(PROMOTED[0]))
    check('the HR Head saves a promotion', answer.status_code == 200, (answer.status_code, answer.text[-600:]))
    if answer.status_code != 200:
        return
    name = answer.json()['data']['name']
    answer = head.rest('PUT', f'Employee Promotion/{name}', revised_ctc=int(PROMOTED[1]))
    check('and corrects it', answer.status_code == 200, (answer.status_code, answer.text[-600:]))
    fields, mine = ['name', 'current_ctc', 'revised_ctc'], json.dumps([['employee', '=', person]])
    columns = json.dumps([f'`tabEmployee Promotion`.`{each}`' for each in fields])

    def ways(b):
        get = lambda path, **values: b.http.get(f'{b.web}{path}', params=values, timeout=60)
        letter = lambda style: get('/api/method/frappe.www.printview.get_html_and_style', doc='Employee Promotion', name=name, print_format=style)
        return {
            'form': get('/api/method/frappe.desk.form.load.getdoc', doctype='Employee Promotion', name=name),
            'record': get(f'/api/resource/Employee Promotion/{name}'),
            'list': get('/api/resource/Employee Promotion', fields=json.dumps(fields), filters=mine),
            'report view': b.post('/api/method/frappe.desk.reportview.get', doctype='Employee Promotion', filters=mine, fields=columns),
            'export': b.post('/api/method/frappe.desk.reportview.export_query', doctype='Employee Promotion', file_format_type='CSV',
                             title='Employee Promotion', filters=mine, fields=columns),
            'history': get('/api/resource/Version', fields=json.dumps(['name', 'data']), filters=json.dumps([['docname', '=', name]])),
            'letter': letter('Promotion Letter'),
            'letter with the pay': letter('Promotion Letter with Salary Break-up')}

    shown = lambda answer: [each for each in (*PROMOTED, NOW['ctc']) if each in answer.text.replace(',', '')]
    seen = ways(head)
    for way, answer in seen.items():      # or an empty answer would pass for the others too
        if way != 'history':              # Frappe opens the list of versions to administrators only; the HR Head reads them beside the form
            check(f'a promotion, the HR Head, {way}: the figures are there', bool(shown(answer)), (answer.status_code, answer.text[-500:]))
    check('a promotion, the HR Head, form: also the figure before the correction', PROMOTED[0] in shown(seen['form']), (seen['form'].status_code, seen['form'].text[-500:]))
    for who, b in others:
        for way, answer in ways(b).items():
            check(f'a promotion, {who}, {way}: no figure of it', not shown(answer), (answer.status_code, shown(answer)))


def own_page(check, in_the_site, hr, manager, worker, made):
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
    answer = manager.post(page + 'get_profile', employee=made['colleague'])
    check('the manager, the page of the team: no personal details', ADDRESS['colleague'] not in answer.text and '"private"' not in answer.text, told(answer))
    for who, b in (('an employee', worker), ('the manager', manager)):
        for call, sent in (('save_details', {'values': json.dumps({'current_address': '55 Other Lane'})}), ('get_bank_number', {})):
            answer = b.post(page + call, employee=made['colleague'], **sent)
            check(f"{who}, a colleague's, {call}: refused", answer.status_code == 403, told(answer))
    answer = hr.post(page + 'save_details', employee=made['colleague'], values=json.dumps({'bank_ac_no': '1'}))
    check('an HR Exec changes no bank account this way, and it says so', answer.status_code == 403 and 'cannot change' in answer.text, told(answer))
    check("the colleague's are as before", stored('colleague') == [ADDRESS['colleague'], 'Single', NOW['bank_ac_no']], stored('colleague'))


STEP = 'hrms.patches.v16_0.restrict_employee_ctc'
PUT = 'for role in ("HR User", "Employee"):\n    personal_data._right("Employee", role, 1, ("read", "write"))\n'
# Every right that is put on the pay level for somebody else is written down by the database itself, also one that is gone a moment later.
WATCH = f'''
frappe.db.commit()
frappe.db.sql_ddl("create table if not exists pay_level_seen (role varchar(140), how varchar(10))")
for how in ("insert", "update"):
    frappe.db.sql_ddl("""create or replace trigger pay_level_{{0}} after {{0}} on `tabCustom DocPerm` for each row
        if new.parent = 'Employee' and new.permlevel = 1 and new.role not in {tuple(KEPT)!r} then
        insert into pay_level_seen values (new.role, '{{0}}'); end if""".format(how))
'''
SEEN = 'frappe.db.sql("select distinct role, how from pay_level_seen", as_list=True)'
NOTED = f'frappe.get_all("Patch Log", filters={{"patch": ["like", "{STEP}%"]}}, fields=["patch", "skipped"])'


def as_it_stands(when, check, in_the_site):
    holders, noted, level = in_the_site(BEGIN + f'out([holders(), {NOTED}, frappe.get_meta("Employee").get_field("ctc").permlevel])')
    check(f'{when}: nobody else has rights on the pay level', set(holders) <= set(KEPT), holders)
    check(f'{when}: yearly pay is on it', level == 1, level)
    check(f"{when}: Frappe HR's own step is noted as done, once", len(noted) == 1 and not noted[0]['skipped'], noted)


def put_rights(check, in_the_site):
    """Before the next migrates: rights from somewhere else once more, and a site where Frappe HR's own step has not run."""
    seen, noted, held = in_the_site(BEGIN + WATCH + PUT + f'''
frappe.db.delete("Patch Log", {{"patch": ["like", "{STEP}%"]}}); frappe.db.commit()
seen = {SEEN}
frappe.db.sql("delete from pay_level_seen")
frappe.db.set_value("Custom DocPerm", {{"parent": "Leave Ledger Entry", "role": "All"}}, dict.fromkeys(("write", "create", "submit"), 1))
out([seen, {NOTED}, holders()])''')
    check('the watch on the pay level sees a right that is put there', {role for role, _ in seen} == {'HR User', 'Employee'}, seen)
    check('before the migrate: the rights are there and the step is not noted', not noted and {'HR User', 'Employee'} <= set(held), (noted, held))


def after_migrate(when, check, in_the_site, said):
    as_it_stands(when, check, in_the_site)
    check(f"{when}: Frappe HR's own step did not run", f'Executing {STEP}' not in said, said[-300:])
    ledger = in_the_site(BEGIN + 'out(frappe.get_all("Custom DocPerm", filters={"parent": "Leave Ledger Entry", "role": "All"}, fields=["read", "write", "create", "submit"]))')
    check(f'{when}: the role All reads the leave ledger', ledger and all([r['read'], r['write'], r['create'], r['submit']] == [1, 0, 0, 0] for r in ledger), ledger)
    seen = in_the_site(BEGIN + f'out({SEEN})')
    check(f'{when}: at no moment of it did anybody else get a right on the pay level', not seen, seen)
