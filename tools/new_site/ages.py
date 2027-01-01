"""P421: nobody under 18 (custom_hr/age_rules.py), tried on the real Frappe, ERPNext and Frappe HR with made-up people: over the web, by an import,
at the face, the team and the member list of a site. The phone and its key are not tried here. At the end the rule is taken out: the same record is then
saved, so the trial proves something."""
import secrets

HR, SUP, PM = 'hr.age@example.com', 'sup.age@example.com', 'pm.age@example.com'

BEGIN = '''
import json, frappe
frappe.init(site="new.localhost"); frappe.connect()
from erpnext_drive_integrations.custom_hr import age_list, age_rules, face_service, service, teams
from frappe.utils import add_days, add_years, nowdate
ALMOST, EIGHTEEN = str(add_days(add_years(nowdate(), -18), 1)), str(add_years(nowdate(), -18))
def make(**values):
    doc = frappe.get_doc(values); doc.insert(ignore_permissions=True); return doc
def code(call):
    frappe.local.response = frappe._dict(); frappe.db.savepoint("age")
    try:
        call()
    except Exception as wrong:
        frappe.db.rollback(save_point="age"); frappe.clear_messages()
        return frappe.local.response.get("code") or f"{type(wrong).__name__}: {wrong}"[:300]
def out(value):
    frappe.db.commit(); frappe.clear_cache()
    print("LOOK" + json.dumps(value, default=str))
company = frappe.get_all("Company", order_by="creation asc", pluck="name")[0]
department = frappe.get_all("Department", filters={"company": company, "is_group": 0}, pluck="name")[0]
common = dict(doctype="Employee", company=company, gender="Female", department=department, date_of_joining=nowdate())
'''

MAKE = '''
from frappe.utils.password import update_password
for user, roles in {HR: ["HR Manager", "HR User"], SUP: ["Field Supervisor"], PM: ["Field Attendance Approver"]}.items():
    make(doctype="User", email=user, first_name=user.split(".")[0], send_welcome_email=0, roles=[{"role": r} for r in roles])
    update_password(user, PASSWORD)
    # Frappe refuses new accounts after 60 in an hour; these do not count for the checks after this one.
    frappe.db.set_value("User", user, "creation", frappe.utils.add_to_date(None, hours=-2), update_modified=False)
shifts = [make(doctype="Shift Type", name="Age " + name, start_time=start, end_time=end, enable_auto_attendance=0).name for name, start, end in (("day", "08:00:00", "16:00:00"), ("night", "20:00:00", "04:00:00"))]
project = make(doctype="Project", project_name="Age", company=company, status="Open").name
site = make(doctype="Field Site", site_name="Age", company=company, project=project, day_shift=shifts[0], night_shift=shifts[1], enabled=1, maximum_accuracy_m=200, approval_required=1,
            members=[dict(user=SUP, team_role="Supervisor", enabled=1, department=department), dict(user=PM, team_role="Approver", enabled=1)]).name
worker = make(first_name="Age worker", status="Active", custom_field_attendance_required=1, custom_field_initial_site=site, custom_field_initial_supervisor=SUP, date_of_birth="1990-01-02", **common).name
out(dict(company=company, department=department, site=site, worker=worker, today=nowdate(), almost=ALMOST, eighteen=EIGHTEEN))
'''

IMPORT = '''
import csv, io
from frappe.core.doctype.data_import.importer import Importer
table = io.StringIO()
rows = csv.writer(table)
rows.writerow(["First Name", "Company", "Gender", "Department", "Date of Joining", "Date of Birth", "Status"])
for name, born in (("Age import young", ALMOST), ("Age import adult", EIGHTEEN)):
    rows.writerow([name, company, "Female", department, nowdate(), born, "Inactive"])
file = make(doctype="File", file_name="age-import.csv", content=table.getvalue(), is_private=1)   # uploaded, as from the page
data = make(doctype="Data Import", reference_doctype="Employee", import_type="Insert New Records", import_file=file.file_url)
frappe.set_user(HR)   # an administrator imports no records of people
Importer("Employee", data_import=data).import_data()
frappe.set_user("Administrator")
frappe.db.commit()
out([frappe.get_all("Employee", filters={"first_name": ["like", "Age import%"]}, pluck="first_name"),
     frappe.get_all("Data Import Log", filters={"data_import": data.name, "success": 0}, pluck="messages"), frappe.db.get_value("Data Import", data.name, "status")])
'''

PLACES = '''
request = frappe.get_doc(teams.REQUEST, teams.pending_for(W).name)
found = {}
other = make(first_name="Age other", status="Inactive", date_of_birth="1990-01-02", **common).name
frappe.db.set_value("Employee", other, "status", "Active", update_modified=False)
for name, born in (("young", ALMOST), ("none", None)):
    for each in (W, other):
        frappe.db.set_value("Employee", each, "date_of_birth", born, update_modified=False)   # as an old record may be
    found[name] = dict(
        face=code(lambda: face_service.enrol(W, ["p"], {})),
        team=code(lambda: teams.apply(request, "Administrator")),
        ask=code(lambda: teams.request([other], S, SUP, actor=HR)),
        listed=[row["reason"] for row in age_list.make()["people"] if row["employee"] == W],
        other=code(lambda: frappe.get_doc("Employee", W).update({"bio": "x"}).save()),
        off=code(lambda: frappe.get_doc("Employee", W).update({"status": "Inactive"}).save()))
    frappe.db.set_value("Employee", W, "status", "Inactive", update_modified=False)
    found[name]["back"] = code(lambda: frappe.get_doc("Employee", W).update({"status": "Active"}).save())
    frappe.db.set_value("Employee", W, "status", "Active", update_modified=False)
staff = make(first_name="Age staff", status="Active", user_id=HR, create_user_permission=0, date_of_birth="1990-01-02", **common).name
def join():
    place = frappe.get_doc("Field Site", S)
    place.append("members", dict(user=HR, team_role="Staff", enabled=1)); place.save(ignore_permissions=True)
frappe.db.set_value("Employee", staff, "date_of_birth", ALMOST, update_modified=False)
found["join"] = code(join)
frappe.db.set_value("Employee", staff, "date_of_birth", EIGHTEEN, update_modified=False)
found["join adult"] = code(join)
# Settled: the one under 18 is set to Left.
frappe.db.set_value("Employee", W, "date_of_birth", ALMOST, update_modified=False)
found["left"] = code(lambda: frappe.get_doc("Employee", W).update({"status": "Left", "relieving_date": nowdate()}).save())
found["left is listed"] = [row["employee"] for row in age_list.make()["people"] if row["employee"] == W]
real, age_rules.check_record = age_rules.check_record, lambda doc: None
found["without the rule"] = code(lambda: make(first_name="Age no rule", status="Inactive", date_of_birth=ALMOST, **common))
age_rules.check_record = real
out(found)
'''


def tried(check, in_site, Browser, administrator):
    password = secrets.token_hex(12) + 'Aa!'

    def run(code, **known):
        known = dict(HR=HR, SUP=SUP, PM=PM, PASSWORD=password, **known)
        return in_site('\n'.join(f'{name} = {value!r}' for name, value in known.items()) + BEGIN + code)

    made = run(MAKE)
    web = Browser(HR, password)
    person = dict(company=made['company'], gender='Female', department=made['department'], date_of_joining=made['today'], status='Inactive')
    answer = web.rest('POST', 'Employee', first_name='Age web young', date_of_birth=made['almost'], **person)
    check('over the web: a person who is 18 tomorrow is refused', answer.status_code == 417 and answer.json().get('code') == 'under_18' and "Under 18: can't be registered." in answer.text,
          (answer.status_code, answer.text[-900:]))
    answer = web.rest('POST', 'Employee', first_name='Age web adult', date_of_birth=made['eighteen'], **person)
    check('a person who is 18 today is registered', answer.status_code == 200, (answer.status_code, answer.text[-900:]))
    if answer.status_code == 200:
        name = answer.json()['data']['name']
        answer = web.rest('PUT', f'Employee/{name}', date_of_birth=made['almost'])
        check('their date of birth is not changed to one under 18', answer.status_code == 417 and answer.json().get('code') == 'under_18', (answer.status_code, answer.text[-900:]))
    found = run(IMPORT)
    check('an import takes the adult only', found[0] == ['Age import adult'] and 'Under 18' in str(found[1]), found)
    LIST = '/api/method/erpnext_drive_integrations.custom_hr.age_list.people'
    answer = web.get(LIST)
    check('the HR Head opens the list', answer.status_code == 200 and 'people' in answer.json()['message'], (answer.status_code, answer.text[-300:]))
    answer = administrator.get(LIST)
    check('an administrator does not', answer.status_code == 403, (answer.status_code, answer.text[-300:]))
    found = run(PLACES, W=made['worker'], S=made['site'])
    for name, code in (('young', 'under_18'), ('none', 'birth_date_missing')):
        got = found[name]
        check(f'{code}: no face, no first team, and the list has the person', (got['face'], got['team'], got['ask'], got['listed']) == (code, code, code, [code]), got)
        check(f'{code}: back to Active is refused', got['back'] == code, got)
    check('under 18: the record can be saved and switched off', (found['young']['other'], found['young']['off']) == (None, None), found['young'])
    check('joining a site: refused under 18, taken at 18', (found['join'], found['join adult']) == ('under_18', None), found)
    check('a person under 18 on record can be set to Left, and is then off the list', (found['left'], found['left is listed']) == (None, []), found)
    check('with the rule taken out the record is saved: so the trial proves something', found['without the rule'] is None, found)
