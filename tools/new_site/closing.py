"""P416: the daily attendance closing (custom_hr/attendance_closing.py), tried on the real Frappe, ERPNext and Frappe HR with made-up people.

Three more servers on the same site, all our code. `phone` and `computer` run every rule, but answer for themselves which device asks (this trial
has neither a phone nor its key), that the person has checked in, and that the phone signed: so the signature is NOT tried here. `broken` is the
computer with two rules taken out (who may enter a day, and what a late mark does): what must be refused there is not, so the trial proves something.
The job runs with a made-up clock, so a day passes in a moment.
"""
import concurrent.futures
import datetime
import json
import secrets
import subprocess
import sys
import time

from makers import SITE, Desk, Refused

PORTS = {'phone': 8006, 'computer': 8007, 'broken': 8008}
API = 'erpnext_drive_integrations.custom_hr.api.'
# hra: HR Exec of site A. hrn: of site N. both: HR Exec of A and project manager of N. head: HR Head. pm: project manager of A. sup: supervisor.
SUP, PM, PMN, HRA, HRN, BOTH, HEAD, HEAD2, NOBODY, ADMIN, OFF, ON = (f'{each}.c@example.com' for each in (
    'sup', 'pm', 'pmn', 'hra', 'hrn', 'both', 'head', 'headtwo', 'nobody', 'admin', 'takenoff', 'puton'))
PEOPLE = {SUP: ['Field Supervisor'], PM: ['Field Attendance Approver'], PMN: ['Field Attendance Approver'], HRA: ['HR User'], HRN: ['HR User'],
          BOTH: ['HR User', 'Field Attendance Approver'], HEAD: ['HR Manager', 'HR User'], HEAD2: ['HR Manager', 'HR User'], NOBODY: ['Employee'],
          ADMIN: ['System Manager'], OFF: ['Employee'], ON: ['Employee']}
WORKERS = ('missing', 'half', 'absent', 'leave', 'onleave', 'off', 'waits', 'approved', 'paid', 'late', 'draft', 'own', 'race', 'dayoffbyhand', 'last')


def as_told(mode):
    from erpnext_drive_integrations.custom_hr import attendance_closing, closing_rules, presence
    device = 'phone' if mode == 'phone' else 'qr'
    presence.request_device = lambda: device
    presence._app_token = lambda: mode == 'phone'
    presence.require_signed_decision = lambda *a, **k: None
    presence.checked_in = lambda *a, **k: True
    presence.rules.grace_over = lambda *a, **k: False  # who has no employee record cannot check in at all
    if mode == 'broken':
        closing_rules.why_not = lambda *a, **k: None
        attendance_closing.late = lambda doc: False


def serve(mode):
    as_told(mode)
    from frappe.utils import bench_helper
    sys.argv = ['bench', 'frappe', '--site', SITE, 'serve', '--port', str(PORTS[mode]), '--noreload']
    bench_helper.main()


BEGIN = '''
import json, secrets, datetime, frappe
frappe.init(site=SITE); frappe.connect()
from erpnext_drive_integrations.custom_hr import attendance_closing as closing, service
def make(**values):
    doc = frappe.get_doc(values)
    doc.insert(ignore_permissions=True)
    return doc
def entry(employee, site, state="Draft", by=SUP, status="Absent", day=DAY, shift="day_shift"):
    """A mark of that day, as the phone's capture leaves it."""
    record, place = frappe.get_doc("Employee", employee), frappe.get_doc("Field Site", site)
    doc = frappe.get_doc(dict(doctype="Field Attendance Entry", entry_type="Team", attendance_key=service.key(employee, day, place.get(shift)), request_id=secrets.token_hex(16),
        employee=employee, employee_name=record.employee_name, site=site, project=place.project, company=record.company, attendance_date=day, shift=place.get(shift), state=state,
        attendance_status=status, work_mode="Not applicable", captured_at=day + " 08:05:00", captured_by=by, responsible_supervisor=SUP, revision=1))
    service.save(doc)
    return doc.name
def clock(text):
    closing.now_datetime = lambda: datetime.datetime.fromisoformat(text)
def out(value):
    frappe.db.commit(); frappe.clear_cache()
    print("LOOK" + json.dumps(value, default=str))
'''

MAKE = '''
from frappe.utils.password import update_password
company = frappe.get_all("Company", order_by="creation asc", pluck="name")[0]
for user, roles in PEOPLE.items():
    make(doctype="User", email=user, first_name=user.split("@")[0], send_welcome_email=0, roles=[{"role": r} for r in roles])
    update_password(user, PASSWORD)
    frappe.db.set_value("User", user, "creation", frappe.utils.add_to_date(None, hours=-2), update_modified=False)
department = frappe.get_all("Department", filters={"company": company, "is_group": 0}, pluck="name")[0]
common = dict(company=company, gender="Female", department=department, date_of_birth="1990-01-02", date_of_joining="2021-01-01", status="Active")
shift = lambda name, start, end: make(doctype="Shift Type", name=name, start_time=start, end_time=end, enable_auto_attendance=0).name
early, late, night = shift("Closing day", "08:00:00", "16:00:00"), shift("Closing evening", "16:00:00", "23:00:00"), shift("Closing night", "22:00:00", "07:30:00")
staff = {}   # a member of a site has an employee record
for name, user in (("takenoff", OFF), ("puton", ON)):
    staff[name] = make(doctype="Employee", first_name="Closing " + name, user_id=user, **common).name
    frappe.db.set_value("Employee", staff[name], "creation", "2021-01-01 00:00:00", update_modified=False)
def site(name, second, members):
    project = make(doctype="Project", project_name=name, company=company, status="Open").name
    doc = make(doctype="Field Site", site_name=name, company=company, project=project, day_shift=early, night_shift=second, enabled=1, maximum_accuracy_m=200, approval_required=1,
               members=[dict(user=SUP, team_role="Supervisor", enabled=1, department=department), *(dict(user=u, team_role=r, enabled=1) for u, r in members)])
    frappe.db.set_value("Field Site", doc.name, "creation", DAY + " 00:00:01", update_modified=False)
    return doc.name
a = site("Closing A", late, [(PM, "Approver"), (HRA, "HR Exec"), (BOTH, "HR Exec"), (OFF, "Staff")])
n = site("Closing N", night, [(PMN, "Approver"), (BOTH, "Approver"), (HRN, "HR Exec")])
x = site("Closing X", late, [(PM, "Approver"), (HRA, "HR Exec")])
from erpnext_drive_integrations.custom_hr import teams
def worker(name, where, **more):
    doc = make(doctype="Employee", first_name="Worker " + name, custom_field_attendance_required=1, custom_field_initial_site=where, custom_field_initial_supervisor=SUP, **{**common, **more})
    asked = teams.pending_for(doc.name)
    if asked:
        teams.apply(frappe.get_doc(teams.REQUEST, asked.name), "Administrator")
        frappe.db.set_value(teams.REQUEST, asked.name, "state", teams.rules.APPROVED)
    for kind in ("Field Worker Assignment", "Field Assignment Event"):
        frappe.db.set_value(kind, {"employee": doc.name}, "effective_at", "2021-01-02 00:00:00", update_modified=False)
    return doc.name
w = {name: worker(name, x if name == "last" else a) for name in WORKERS}
# The last day of a site: people worked, and it was switched off that evening.
frappe.db.set_value("Field Site", x, {"enabled": 0, "modified": DAY + " 20:00:00"}, update_modified=False)
w["night"] = worker("night", n)
w["new"] = worker("new", a, date_of_joining=NEXT)
w["staff"] = make(doctype="Employee", first_name="Closing nobody", user_id=NOBODY, **common).name
w["hra"] = make(doctype="Employee", first_name="Closing HR", user_id=HRA, create_user_permission=0, **common).name
# After that day's shift began: one is taken off the member list, one is put on it.
w.update(staff)
members = frappe.get_doc("Field Site", a)
members.set("members", [row for row in members.members if row.user != OFF])
members.append("members", dict(user=ON, team_role="Staff", enabled=1))
members.save(ignore_permissions=True)
# On leave, a day off, a mark that waits, one approved, a draft, one HR marked herself, payroll done.
leave = make(doctype="Leave Application", employee=w["onleave"], leave_type="Leave Without Pay", from_date=DAY, to_date=DAY, company=company, status="Approved", leave_approver="Administrator")
leave.submit()
holidays = make(doctype="Holiday List", holiday_list_name="Closing off", from_date=DAY[:4] + "-01-01", to_date=str(int(DAY[:4]) + 1) + "-12-31", holidays=[{"holiday_date": DAY, "description": "Off"}]).name
make(doctype="Holiday List Assignment", holiday_list=holidays, applicable_for="Employee", assigned_to=w["off"], from_date=DAY[:4] + "-01-01").submit()
service.submit_entry(entry(w["waits"], a), actor=SUP)
done = entry(w["approved"], a, status="Absent")
service.submit_entry(done, actor=SUP)
frappe.set_user(PM); service.review_entry(done, "Approve", revision=frappe.db.get_value("Field Attendance Entry", done, "revision")); frappe.set_user("Administrator")
drafted = entry(w["draft"], a)
entry(w["own"], a, by=HRA)
slip = frappe.new_doc("Salary Slip")
slip.update(dict(employee=w["paid"], company=company, start_date=DAY, end_date=DAY, posting_date=DAY)); slip.name = "Closing slip"; slip.docstatus = 1; slip.db_insert()
frappe.db.set_default(closing.SINCE, DAY + " 00:00:00")
out(dict(sites=dict(a=a, n=n, x=x), workers=w, drafted=drafted, waiting=frappe.db.get_value("Field Attendance Entry", {"employee": w["waits"]}, "name")))
'''


class Trial:
    def __init__(self, check, in_site):
        self.check, self.in_site = check, in_site
        self.date = datetime.date.today() - datetime.timedelta(days=3)
        self.day, self.next = str(self.date), str(self.date + datetime.timedelta(days=1))
        self.password = secrets.token_hex(12) + 'Aa!'
        self.made = None

    def run(self, code):
        known = dict(SITE=SITE, PEOPLE=PEOPLE, PASSWORD=self.password, WORKERS=WORKERS, DAY=self.day, NEXT=self.next, SUP=SUP, PM=PM, PMN=PMN, HRA=HRA,
                     HRN=HRN, BOTH=BOTH, HEAD=HEAD, NOBODY=NOBODY, OFF=OFF, ON=ON, W=(self.made or {}).get('workers'), S=(self.made or {}).get('sites'), MADE=self.made)
        return self.in_site('\n'.join(f'{name} = {value!r}' for name, value in known.items()) + BEGIN + code)

    def today(self):
        """The site's own day: it may be the next one already where the runner stands."""
        return datetime.date.fromisoformat(self.run('out(frappe.utils.nowdate())'))

    def job(self, at):
        """The closing's own job at this moment; answers who of ours is on the list."""
        return self.run(f'clock({at!r}); closing.run()\nout({{r.employee: r.site for r in frappe.get_all("Field Missing Attendance", fields=["employee", "site"], limit=0)}})')

    def told(self, reason):
        found = self.run(f'out([[r.user, r.subject, r.site] for r in frappe.get_all("Notification Record", filters={{"reference_doctype": "Field Missing Attendance", "reason": {reason!r}}}, '
                         'fields=["user", "subject", "site"], limit=0)])')
        return [each for each in found if each[0] in PEOPLE]

    def people(self):
        self.at = {mode: {user: Desk(port, user, self.password) for user in PEOPLE} for mode, port in PORTS.items()}

    def listing(self, user, mode='computer', **params):
        return self.at[mode][user].ask('GET', f'/api/method/{API}attendance_closing', params={'limit': 100, **params})['message']

    def row(self, user, who, mode='computer'):
        rows = [row for state in ('', 'settled') for row in self.listing(user, mode, day=self.day, state=state)['rows']]
        return next((row for row in rows if row['employee'] == self.made['workers'][who]), None)

    def enter(self, user, who, status='Present', mode='computer', row=None, reason='Asked the supervisor', **more):
        row = row or self.row(HEAD, who)
        return self.at[mode][user].call(API + 'attendance_closing_enter', **{**dict(name=row['name'], status=status, reason=reason, revision=str(row['revision']),
                                        request_id=secrets.token_hex(16)), **more})

    def refused(self, what, act, *words):
        try:
            self.check(what, False, f'NOT REFUSED: {str(act())[:300]}')
        except Refused as wrong:
            self.check(what, not words or any(word in str(wrong) for word in words), str(wrong)[:700])

    def attendance(self, who):
        """[status, document status, entered by, reason, row] of each"""
        return self.run(f'out([[a.status, a.docstatus, a.custom_entered_by_hr, a.custom_entry_reason, a.custom_closing_row] for a in frappe.get_all("Attendance", '
                        f'filters={{"employee": W[{who!r}]}}, fields=["status", "docstatus", "custom_entered_by_hr", "custom_entry_reason", "custom_closing_row"], order_by="creation asc", limit=0)])')

    # ---------- the steps ----------

    def made_list(self):
        check, w, s = self.check, self.made['workers'], self.made['sites']
        ours = lambda found: {name for name, employee in w.items() if employee in found}
        check('before the morning nobody is listed', not ours(self.job(f'{self.next} 08:59:00')))
        check('and nobody is told at night', self.told('closing_list') == [], self.told('closing_list'))
        found = self.job(f'{self.next} 09:00:00')
        # The approver's right on a day: a project manager, a supervisor or HR without an employee record is nobody's row.
        check('at nine in the morning: who has nothing, a draft, or waits', ours(found) == {
            'missing', 'half', 'absent', 'leave', 'waits', 'paid', 'late', 'draft', 'own', 'race', 'dayoffbyhand', 'last', 'hra', 'takenoff'}, ours(found))
        now = self.run('real = closing.rules.members_then\nclosing.rules.members_then = lambda rows, *_: real(rows, ())\nout([r["employee"] for r in closing._people(frappe.utils.getdate(DAY), closing._known()).values()])')
        check('(broken) by the member list of now the one taken off would be lost', w['takenoff'] not in now and 'takenoff' in ours(found), ours(now))
        check('a site switched off that evening still has its list', found.get(w['last']) == s['x'], found.get(w['last']))
        check('and the HR Head hears of it', HEAD in [u for u, _t, at in self.told('closing_list') if at == s['x']], self.told('closing_list'))
        check('not listed: on leave, day off, approved, not yet joined, the night site', not ours(found) & {'onleave', 'off', 'approved', 'new', 'night'}, ours(found))
        check('the night shift ended at 7:30: not yet at 9:15', 'night' not in ours(self.job(f'{self.next} 09:15:00')))
        found = self.job(f'{self.next} 09:30:00')
        check('the night shift: listed two hours after it ended, for the day it began', 'night' in ours(found) and found[w['night']] == s['n'], found)
        check('the job again lists nobody twice', len(self.job(f'{self.next} 09:45:00')) == len(found))
        told = self.told('closing_list')
        check('site A: its HR Execs and its project manager are told, once', sorted(u for u, _t, at in told if at == s['a']) == sorted([HRA, BOTH, PM]), told)
        check('site N: its own', sorted(u for u, _t, at in told if at == s['n']) == sorted([HRN, PMN, BOTH]), told)
        check('the notice names nobody', told and all('Worker' not in text and 'without attendance' in text for _u, text, _s in told), told)
        check('the machine marked nobody', self.attendance('missing') == [])
        check('the HR Head is not told yet', self.told('closing_open') == [])
        due = self.run('out(sorted({str(c.head_due_at) for c in frappe.get_all("Field Day Closing", filters={"attendance_date": DAY, "site": ["in", list(S.values())]}, fields=["head_due_at"], limit=0)}))')
        check('but at noon, for every site', [each[:19] for each in due] == [f'{self.next} 12:00:00'], due)

    def who_sees_what(self):
        check = self.check
        hr, pm = self.listing(HRA), self.listing(PM)
        check('HR reads the list, with what to choose', hr['hr'] and hr['statuses'] == ['Present', 'Half Day', 'Absent', 'On Leave'] and 'Leave Without Pay' in hr['leave_types'], hr)
        check('the project manager reads the same people, and only looks', not pm['hr'] and pm['statuses'] == [] and pm['leave_types'] == []
              and {r['employee'] for r in pm['rows']} == {r['employee'] for r in hr['rows']} and {(r['may_enter'], r['why_not']) for r in pm['rows']} == {(False, 'look_only')}, pm['rows'][:2])
        check('HR of site A sees nobody of site N', {r['site'] for r in hr['rows']} == {self.made['sites']['a']})
        check('the HR Head sees both', {self.made['sites'][k] for k in 'an'} <= {r['site'] for r in self.listing(HEAD)['rows']})
        waits = self.row(HRA, 'waits')
        check('a mark that waits is shown apart', (waits['state'], waits['waits_for'], waits['may_enter'], waits['why_not']) == ('waiting', 'approval', False, 'waiting'), waits)
        draft = self.row(HRA, 'draft')
        check('a mark never sent for approval is missing', (draft['state'], draft['may_enter']) == ('missing', True), draft)
        check('payroll done', self.row(HRA, 'paid')['why_not'] == 'payroll_done', self.row(HRA, 'paid'))
        check('whoever marked the worker', self.row(HRA, 'own')['why_not'] == 'own_record', self.row(HRA, 'own'))
        check('and another HR person may', self.row(HEAD, 'own')['may_enter'])
        line = next(d for d in hr['days'] if (d['day'], d['site']) == (self.day, self.made['sites']['a']))
        check('the numbers of the day', (line['missing'], line['waiting'], line['late']) == (12, 1, 0), line)
        check('nothing private in a row', not any('@' in str(value) for row in hr['rows'] for value in row.values()), hr['rows'][:1])
        for user, who in ((NOBODY, 'an employee'), (SUP, 'a supervisor'), (ADMIN, 'an administrator')):
            self.refused(f'{who} does not read the list', lambda: self.listing(user), 'Only HR')
            self.refused(f'{who} does not read it by the form\'s way', lambda: self.at['computer'][user].load('Field Missing Attendance', waits['name']))
        self.refused('HR of site A asks for site N', lambda: self.listing(HRA, site=self.made['sites']['n']), 'Only HR')
        for values, word in (({'day': 'yesterday'}, 'Choose a day'), ({'state': 'gone'}, 'Choose missing'), ({'limit': 101}, 'does not exist')):
            self.refused(f'a list asked for wrongly: {values}', lambda: self.listing(HRA, **values), word)
        first, rest = self.listing(HRA, limit=4), self.listing(HRA, start=4)
        check('in parts', first['more'] and not rest['more'] and [r['name'] for r in first['rows'] + rest['rows']] == [r['name'] for r in hr['rows']])

    def who_enters(self):
        for user, who in ((PM, 'the project manager'), (HRN, 'HR of another site'), (BOTH, 'HR who is a project manager elsewhere'), (SUP, 'the supervisor'), (ADMIN, 'an administrator'),
                          (NOBODY, 'an employee')):
            self.refused(f'{who} enters nothing', lambda: self.enter(user, 'missing'), 'Only HR of the site')
        self.refused('on the phone while the owner\'s setting is no', lambda: self.enter(HRA, 'missing', mode='phone'), 'on a computer')
        self.check('and the phone\'s list says so', self.row(HRA, 'missing', 'phone')['why_not'] == 'computer_only', self.row(HRA, 'missing', 'phone'))
        self.refused('a day that waits for approval', lambda: self.enter(HRA, 'waits'), 'waits for a decision')
        self.refused('payroll is done', lambda: self.enter(HRA, 'paid'), 'ayroll', 'salary', 'pay')
        self.refused('a worker HR marked that day', lambda: self.enter(HRA, 'own'))
        self.refused('one\'s own day', lambda: self.enter(HRA, 'hra'), 'Another HR person')
        self.check('the row says so, and the HR Head may', self.row(HRA, 'hra')['why_not'] == 'own_record' and self.row(HEAD, 'hra')['may_enter'], self.row(HRA, 'hra'))
        self.run('frappe.db.set_value("Field Missing Attendance", {"employee": W["race"], "attendance_date": DAY}, "supervisor", HRA); out(1)')
        self.refused('a worker of one\'s own team', lambda: self.enter(HRA, 'race'), 'Another HR person')
        self.run('frappe.db.set_value("Field Missing Attendance", {"employee": W["race"], "attendance_date": DAY}, "supervisor", SUP); out(1)')
        mine = {'doctype': 'Attendance', 'employee': self.made['workers']['hra'], 'attendance_date': self.day, 'status': 'Present', 'company': self.run('out(frappe.db.get_value("Employee", W["hra"], "company"))')}
        self.refused('one\'s own attendance by the form\'s way', lambda: self.at['computer'][HRA].call('frappe.client.insert', doc=json.dumps(mine)), 'your own attendance')
        self.refused('no reason', lambda: self.enter(HRA, 'missing', reason=' ok '), 'at least 5')
        self.refused('another status', lambda: self.enter(HRA, 'missing', status='Work From Home'), 'Choose Present')
        self.refused('a kind of leave with Present', lambda: self.enter(HRA, 'missing', leave_type='Leave Without Pay'), 'only with On Leave')
        self.refused('On Leave without its kind', lambda: self.enter(HRA, 'missing', status='On Leave'), 'kind of leave')
        self.refused('an old revision', lambda: self.enter(HRA, 'missing', revision='7'), 'changed meanwhile')
        self.run('make(doctype="User Permission", user=HRA, allow="Employee", **{"for_value": W["hra"]}, apply_to_all_doctypes=1); out(1)')
        self.refused('an HR person whose account opens only their own record', lambda: self.enter(HRA, 'missing'), 'not allowed', 'may not')
        self.run('frappe.delete_doc("User Permission", frappe.db.get_value("User Permission", {"user": HRA, "allow": "Employee"}), ignore_permissions=True); out(1)')
        doc = {'doctype': 'Attendance', 'employee': self.made['workers']['missing'], 'attendance_date': self.day, 'status': 'Present', 'company': None}
        self.refused('HR beside the list, by the form\'s way', lambda: self.at['computer'][HRA].call('frappe.client.insert', doc=json.dumps(doc)))
        self.check('so nothing was made', self.attendance('missing') == [])

    def entered(self):
        check = self.check
        for who, status in (('missing', 'Present'), ('half', 'Half Day'), ('absent', 'Absent'), ('late', 'Absent')):
            row = self.enter(HRA, who, status)
            made = self.attendance(who)
            check(f'{status}: entered by HR, with the reason and the row', made == [[status, 1, HRA, 'Asked the supervisor', row['name']]], made)
            check(f'{status}: the row is settled', (row['state'], row['status'], row['settled_by'], row['reason'], row['may_enter']) == ('settled', status, 'hr', 'Asked the supervisor', True), row)
        check('the project manager sees it settled, not the reason', (lambda r: (r['state'], r['reason'], r['settled_by_name'] is not None))(self.row(PM, 'absent')) == ('settled', None, True),
              self.row(PM, 'absent'))
        # Put right.
        self.refused('the same status again', lambda: self.enter(HRA, 'absent', 'Absent'), 'already')
        row = self.enter(HEAD, 'absent', 'Present', reason='Seen on the camera')
        made = self.attendance('absent')
        check('HR puts an entry right: the old day is cancelled, one day counts', [(m[0], m[1]) for m in made] == [('Absent', 2), ('Present', 1)] and made[1][2:4] == [HEAD, 'Seen on the camera'], made)
        # Twice the same tap.
        row, tap = self.row(HRA, 'own'), secrets.token_hex(16)
        first = self.enter(HEAD, 'own', row=row, request_id=tap)
        again = self.enter(HEAD, 'own', row=row, request_id=tap)
        check('the same tap twice is one entry', again.get('repeated') and again['name'] == first['name'] and len(self.attendance('own')) == 1, again)
        # Two HR people at once.
        row = self.row(HRA, 'race')

        def go(user, status):
            try:
                return self.enter(user, 'race', status, row=row)['status']
            except Refused as wrong:
                return str(wrong)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            said = list(pool.map(lambda each: go(*each), ((HRA, 'Present'), (HEAD, 'Absent'))))
        check('two HR people at once: one enters, the other reads again', sum(each in ('Present', 'Absent') for each in said) == 1 and len(self.attendance('race')) == 1, said)
        # HR takes its day back in the form: missing again, never empty.
        self.run(f'frappe.set_user(HEAD); doc = frappe.get_doc("Attendance", {{"employee": W["race"], "docstatus": 1}}); doc.cancel(); out(1)')
        check('a day cancelled in the form is missing again', self.row(HRA, 'race')['state'] == 'missing' and self.row(HRA, 'race')['may_enter'], self.row(HRA, 'race'))
        seen = self.run('name = frappe.db.get_value("Attendance", {"employee": W["half"], "docstatus": 1})\nsaid = []\nfor user in (HRA, NOBODY):\n    frappe.set_user(user)\n    doc = frappe.get_doc("Attendance", name)\n'
                        '    doc.apply_fieldlevel_read_permissions()\n    said.append([doc.get("custom_entered_by_hr"), doc.get("custom_entry_reason")])\nout(said)')
        check('who entered it and why: read by HR, by nobody else', seen == [[HRA, 'Asked the supervisor'], [None, None]], seen)
        # HR's own day, entered by the HR Head; then HR cannot take it away.
        self.enter(HEAD, 'hra', reason='Was at the head office')
        own = self.run('out(frappe.db.get_value("Attendance", {"employee": W["hra"], "docstatus": 1}))')
        self.refused('one\'s own day is not cancelled by oneself', lambda: self.at['computer'][HRA].call('frappe.client.cancel', doctype='Attendance', name=own), 'your own attendance')
        # Nobody writes "entered by HR" by hand.
        kept = self.run('doc = make(doctype="Attendance", employee=W["staff"], attendance_date=DAY, status="Present", company=frappe.db.get_value("Employee", W["staff"], "company"), '
                        'custom_entered_by_hr=HEAD, custom_entry_reason="made up"); value = [doc.custom_entered_by_hr, doc.custom_entry_reason]; doc.delete(); out(value)')
        check('"Entered by HR" is never set by hand', kept == [None, None], kept)

    def leave(self):
        check = self.check
        row = self.enter(HRA, 'leave', 'On Leave', leave_type='Leave Without Pay', reason='Sick, rang the site')
        check('On Leave asks for a leave and waits', (row['state'], row['waits_for'], row['may_enter'], self.attendance('leave')) == ('waiting', 'leave', False, []), row)
        self.run('doc = frappe.get_doc("Leave Application", {"employee": W["leave"]}); frappe.db.set_value("Leave Application", doc.name, "status", "Rejected"); out(doc.owner)')
        check('rejected: missing again', self.row(HRA, 'leave')['state'] == 'missing', self.row(HRA, 'leave'))
        self.enter(HRA, 'leave', 'On Leave', leave_type='Leave Without Pay', reason='Sick, note is here')
        self.run('doc = frappe.get_doc("Leave Application", {"employee": W["leave"], "status": "Open"}); doc.status = "Approved"; doc.flags.ignore_permissions = True; doc.submit(); out(1)')
        row = self.row(HRA, 'leave')
        check('approved: settled by the leave', (row['state'], row['status'], row['settled_by'], row['may_enter'], row['why_not']) == ('settled', 'On Leave', 'leave', False, 'settled'), row)
        said = self.run('out(service.submit_entry(entry(W["leave"], S["a"]), actor=SUP)["state"])')
        check('a mark after a leave HR asked for here: a late mark too', said == 'Cancelled' and self.row(HRA, 'leave')['late_mark'] is not None, (said, self.row(HRA, 'leave')))
        self.run('doc = frappe.get_doc("Leave Application", {"employee": W["leave"], "docstatus": 1}); doc.flags.ignore_permissions = True; doc.cancel(); out(1)')
        check('the leave cancelled: missing again', self.row(HRA, 'leave')['state'] == 'missing', self.row(HRA, 'leave'))
        row = self.row(HRA, 'leave')
        self.at['computer'][HRA].call(API + 'attendance_closing_late_seen', name=row['name'], revision=str(row['revision']), request_id=secrets.token_hex(16))
        check('on leave when the day was closed: not on the list', self.row(HRA, 'onleave') is None)
        self.run('doc = frappe.get_doc("Leave Application", {"employee": W["onleave"], "docstatus": 1}); doc.flags.ignore_permissions = True; doc.cancel(); frappe.db.commit(); '
                 'closing.look_at(W["onleave"], DAY, DAY); out(1)')
        check('that leave cancelled later: now on the list', (self.row(HRA, 'onleave') or {}).get('state') == 'missing', self.row(HRA, 'onleave'))

    def late_mark(self):
        check = self.check
        said = self.run('name = entry(W["late"], S["a"], status="Absent"); answer = service.submit_entry(name, actor=SUP); '
                        'out([answer["state"], frappe.db.get_value("Field Attendance Entry", name, ["state", "review_remarks", "attendance"]), '
                        'frappe.db.count("Field Attendance Exception", {"entry": name}), frappe.db.count("Attendance", {"employee": W["late"], "docstatus": 1})])')
        check('a mark after HR: kept, waits for nobody, no second day, no exception', said == ['Cancelled', ['Cancelled', 'HR has already entered this day.', None], 0, 1], said)
        row = next((r for r in self.listing(HRA, state='late')['rows']), None)
        check('it is on the list until HR has seen it', bool(row) and row['employee'] == self.made['workers']['late'] and row['late_mark']['status'] == 'Absent' and not row['late_mark']['seen'], row)
        told = [u for u, _t, _s in self.told('closing_late')]
        check('HR of the site is told', HRA in told and HEAD not in told, told)
        said = self.run('out(service.submit_entry(entry(W["late"], S["a"], status="Absent", shift="night_shift"), actor=SUP)["state"])')
        check('a second late mark of the day waits behind the first', said == 'Cancelled', said)
        row = self.row(HRA, 'late')
        row = self.at['computer'][HRA].call(API + 'attendance_closing_late_seen', name=row['name'], revision=str(row['revision']), request_id=secrets.token_hex(16))
        check('the first is seen, the second comes', row['late_mark'] and not row['late_mark']['seen'], row)
        today = self.today()
        self.job(f'{today + datetime.timedelta(days=1)} 11:59:00')
        check('the HR Head not before the hour', HEAD not in [u for u, _t, _s in self.told('closing_late')])
        self.job(f'{today + datetime.timedelta(days=1)} 12:00:00')
        check('unseen at the hour of the next day: the HR Head is told', HEAD in [u for u, _t, _s in self.told('closing_late')], self.told('closing_late'))
        self.refused('the project manager cannot tick it off', lambda: self.at['computer'][PM].call(API + 'attendance_closing_late_seen', name=row['name'], revision=str(row['revision']),
                                                                                                   request_id=secrets.token_hex(16)), 'Only HR')
        after = self.at['computer'][HRA].call(API + 'attendance_closing_late_seen', name=row['name'], revision=str(row['revision']), request_id=secrets.token_hex(16))
        kept = self.run(f'out(frappe.db.get_value("Field Missing Attendance", {row["name"]!r}, ["late_seen_by", "late_seen_at"]))')
        check('seen: who and when are kept, the day stays Absent', after['late_mark']['seen'] and after['status'] == 'Absent' and kept[0] == HRA and kept[1], (after, kept))
        check('and it leaves the open list', not self.listing(HRA, state='late')['rows'])
        said = self.run('answer = service.submit_entry(MADE["drafted"], actor=SUP); out(answer["state"])')
        check('a mark sent while HR had entered nothing goes its usual way', said == 'Submitted' and self.row(HRA, 'draft')['state'] == 'waiting', said)

    def the_head(self):
        # The jobs above ran past the hour of the next day.
        told = self.told('closing_open')
        mine = [each for each in told if each[2] == self.made['sites']['a'] and each[0] == HEAD]
        self.check('still open at the hour of the next day: the HR Head, once for this day', len([each for each in mine if self.date.strftime('%d-%b') .lower() in each[1].lower()]) == 1, told)
        self.run('worker = make(doctype="Employee", first_name="Worker entered late", custom_field_attendance_required=1, custom_field_initial_site=S["a"], custom_field_initial_supervisor=SUP, '
                 'company=frappe.db.get_value("Employee", W["half"], "company"), department=frappe.db.get_value("Employee", W["half"], "department"), gender="Female", date_of_birth="1990-01-02", date_of_joining="2021-01-01", status="Active"); out(worker.name)')
        self.run('doc = make(doctype="Employee", first_name="Closing firstteam", custom_field_attendance_required=1, custom_field_initial_site=S["a"], custom_field_initial_supervisor=SUP, '
                 'company=frappe.db.get_value("Employee", W["half"], "company"), department=frappe.db.get_value("Employee", W["half"], "department"), gender="Female", date_of_birth="1990-01-02", date_of_joining="2021-01-01", status="Active"); '
                 'frappe.db.set_value("Employee", doc.name, "creation", "2021-01-01 00:00:00", update_modified=False); out(doc.name)')
        self.made['workers']['firstteam'] = self.run('out(frappe.db.get_value("Employee", {"first_name": "Closing firstteam"}))')
        self.job(f'{self.today() + datetime.timedelta(days=2)} 09:00:00')
        late = [r for r in self.listing(HRA, day=self.day)['rows'] if r['employee_name'] == 'Worker entered late']
        self.check('a person entered late is listed for the day all the same', len(late) == 1 and late[0]['state'] == 'missing', late)
        self.check('nobody is listed for days before they came: put on the list since, a first team since', not {self.made['workers'][k] for k in ('puton', 'firstteam')} &
                   {r['employee'] for r in self.listing(HEAD, day=self.day)['rows']})
        known = self.run('known = closing._known(W["firstteam"]); out([W["firstteam"] in closing._people(frappe.utils.getdate(DAY), known, later=each) for each in (False, True)])')
        self.check('(broken) without that rule the first team would bring the days before', known == [True, False], known)
        off = self.run('site = frappe.copy_doc(frappe.get_doc("Field Site", S["n"])); site.site_name = "Closing Y"\n'
                       'site.project = make(doctype="Project", project_name="Closing Y", company=site.company, status="Open").name; site.insert(ignore_permissions=True)\n'
                       'site.enabled = 0; site.save(ignore_permissions=True)\n'
                       'frappe.db.set_value("Version", {"ref_doctype": "Field Site", "docname": site.name}, "creation", DAY + " 21:00:00", update_modified=False)\n'
                       'site.maximum_accuracy_m = 150; site.save(ignore_permissions=True); out(str(closing._known()["sites"][site.name]["off"]))')
        self.check('a site switched off: the day comes from its history, not from its last change', off == self.day, off)
        self.check('nobody else gets that notice', {u for u, _t, _s in told} <= {HEAD, HEAD2}, told)
        self.check('the row says when', bool(self.row(HRA, 'dayoffbyhand')['head_told_at']))

    def on_the_phone(self):
        self.run('frappe.db.set_single_value("Phone App Settings", "attendance_closing_on_phone", "yes"); out(1)')
        said = self.run('from erpnext_drive_integrations.custom_hr import app_settings; out(app_settings.value("attendance_closing_on_phone"))')
        self.check('a setting of the owner written around its page is held', said == 'no', said)
        self.run('frappe.db.set_single_value("Phone App Settings", "attendance_closing_on_phone", "no"); out(1)')

    def without_the_rules(self):
        """The broken server: what is refused above goes through there, so it was the rule that refused it."""
        row = self.enter(HRA, 'dayoffbyhand', mode='broken')
        self.check('(broken) works at all', row['state'] == 'settled', row)
        paid = None
        try:
            self.enter(HRA, 'waits', 'Absent', mode='broken')
            paid = self.attendance('waits')
        except Refused as wrong:
            paid = str(wrong)
        self.check('(broken) a day that waits for approval is entered over the mark', isinstance(paid, list) and len(paid) == 1, paid)

        said = self.run('closing.late = lambda doc: False\nname = entry(W["half"], S["a"], status="Absent")\ntry:\n    state = service.submit_entry(name, actor=SUP)["state"]\n'
                        'except Exception as wrong:\n    state = "refused: " + str(wrong)\nout(state)')
        self.check('(broken) without the late mark, a mark after HR would wait for the project manager', said != 'Cancelled', said)

    def over_the_update(self):
        """A list made the evening before by the rule of before, with 20 stored; then the update: one list, one notice, at the hour it was given."""
        day = self.today() + datetime.timedelta(days=2)
        after, a, said = day + datetime.timedelta(days=1), self.made['sites']['a'], day.strftime('%d-%b').lower()
        told = lambda reason, user: len([1 for u, text, at in self.told(reason) if u == user and at == a and said in text.lower()])
        stored = 'frappe.db.get_single_value("Phone App Settings", "attendance_closing_head_hour")'
        evening = self.run('second = frappe.db.get_value("Field Site", S["a"], "night_shift")\nfrappe.db.set_value("Field Site", S["a"], "night_shift", None, update_modified=False)\n'
                           'frappe.db.set_single_value("Phone App Settings", "attendance_closing_head_hour", 20); out(second)')
        self.run('closing.rules.closes_at = lambda day, shifts, hours, from_hour: closing.rules.day_ends(day, shifts) + datetime.timedelta(hours=hours)\n'
                 f'clock("{day} 18:00:00"); closing.run(); out(1)')
        self.run(f'frappe.db.set_value("Field Site", S["a"], "night_shift", {evening!r}, update_modified=False); out(1)')
        look = lambda: self.run(f'out([[str(c.closed_at)[:19], str(c.head_due_at)[:19]] for c in frappe.get_all("Field Day Closing", filters={{"attendance_date": "{day}", "site": S["a"]}}, '
                                'fields=["closed_at", "head_due_at"], limit=0)])')
        rows = lambda: self.run(f'out(frappe.db.count("Field Missing Attendance", {{"attendance_date": "{day}", "site": S["a"]}}))')
        before, listed = look(), rows()
        self.check('before the update: listed that evening, the HR Head due at 20:00', before == [[f'{day} 18:00:00', f'{after} 20:00:00']] and listed > 0 and told('closing_list', HRA) == 1,
                   (before, listed, told('closing_list', HRA)))
        hours = self.run(f'was = {stored}\nfrom erpnext_drive_integrations.operations.patches import closing_at_noon\nclosing_at_noon.execute(); frappe.clear_cache(); out([int(was), int({stored})])')
        self.check('the update step: 20 becomes 12', hours == [20, 12], hours)
        self.job(f'{after} 09:00:00')
        self.check('at nine: no second list, no second notice', (look(), rows(), told('closing_list', HRA)) == (before, listed, 1), (look(), rows(), told('closing_list', HRA)))
        self.job(f'{after} 12:00:00')
        self.check('at noon: not yet, that day keeps the hour it was given', told('closing_open', HEAD) == 0, self.told('closing_open'))
        self.job(f'{after} 20:00:00')
        self.check('at 20:00: the HR Head, once', told('closing_open', HEAD) == 1, self.told('closing_open'))
        self.job(f'{after} 20:15:00')
        self.check('one list and one notice in all', (look(), rows(), told('closing_list', HRA), told('closing_open', HEAD)) == (before, listed, 1, 1),
                   (look(), rows(), told('closing_list', HRA), told('closing_open', HEAD)))

    def off(self):
        self.run('frappe.db.set_single_value("Phone App Settings", "attendance_closing", "no"); out(1)')
        shown = len(self.listing(HRA, day=self.day)['rows'])
        before = self.run('out([frappe.db.count("Field Missing Attendance"), frappe.db.count("Field Day Closing")])')
        far = str(self.today() + datetime.timedelta(days=5))
        self.job(f'{far} 12:00:00')
        self.check('off: nothing new is listed', self.run('out([frappe.db.count("Field Missing Attendance"), frappe.db.count("Field Day Closing")])') == before)
        self.check('off: the list stays readable', shown > 3 and len(self.listing(HRA, day=self.day)['rows']) == shown, shown)
        self.run('frappe.db.set_single_value("Phone App Settings", "attendance_closing", "yes"); out(1)')
        self.job(f'{far} 12:15:00')
        self.check('on again: the days while it was off are not made up', self.run('out([frappe.db.count("Field Missing Attendance"), frappe.db.count("Field Day Closing")])') == before)


def tried(check, in_site):
    import requests
    trial = Trial(check, in_site)
    trial.made = trial.run(MAKE)
    since = trial.run('out(str(frappe.utils.now()))')
    log, servers = open('/bench/logs/web.txt', 'a'), []
    try:
        for mode in PORTS:
            servers.append(subprocess.Popen([sys.executable, __file__, 'serve', mode], stdout=log, stderr=log))
        for port in PORTS.values():
            for _ in range(60):
                try:
                    requests.get(f'http://127.0.0.1:{port}/api/method/ping', headers={'Host': SITE}, timeout=5)
                    break
                except requests.RequestException:
                    time.sleep(1)
        trial.people()
        for step in (trial.made_list, trial.who_sees_what, trial.who_enters, trial.entered, trial.leave, trial.late_mark, trial.the_head, trial.on_the_phone, trial.without_the_rules,
                     trial.over_the_update, trial.off):
            try:
                step()
            except (Exception, SystemExit) as wrong:  # noqa: BLE001 - one run shows every step
                check(f'the step {step.__name__} went to its end', False, f'{type(wrong).__name__}: {wrong}')
    finally:
        for server in servers:
            server.terminate()
    # The later steps count the administrators of this site: ours goes, from the owner's record too.
    left = trial.run('frappe.get_doc("User", %r).remove_roles("System Manager")\nfrom erpnext_drive_integrations.custom_hr import administrators, ownership\n'
                     'out([administrators.holders(), ownership.read()["admins"]])' % ADMIN)
    check('the administrator of this trial is gone again', ADMIN not in left[0] + left[1], left)
    errors = trial.run(f'out([[r.method, str(r.error)[-600:]] for r in frappe.get_all("Error Log", filters={{"creation": [">", {since!r}]}}, fields=["method", "error"], limit=0)])')
    for method, error in errors:
        print('    ERROR LOG', method, '|', error.strip()[-400:])
    check('the closing wrote no error into the log', not [each for each in errors if 'ttendance closing' in str(each[0]) or 'attendance_closing' in each[1]], len(errors))


if __name__ == '__main__':
    serve(sys.argv[2])
