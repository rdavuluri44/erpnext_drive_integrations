"""P118: the approval routes of leave, expense claims and shift requests (custom_hr/approval_routes.py), tried on the real Frappe, ERPNext and
Frappe HR with made-up people.

Three more servers on the same site, all our code. `phone` and `computer` run every rule, but answer for themselves which device asks (this trial
has neither a phone nor its key), that the person has checked in, and that the phone signed: so the signature is NOT tried here. `broken` is the
computer with the routes' own rules taken out: what must be refused or told is not, so the trial proves something.
"""
import datetime
import json
import secrets
import subprocess
import sys
import time
import uuid

from makers import SITE, Desk, Refused, new

PORTS = {'phone': 8003, 'computer': 8004, 'broken': 8005}
R = 'erpnext_drive_integrations.custom_hr.approval_routes.'
NOTE = 'erpnext_drive_integrations.notifications.api.'
PHONE = 'erpnext_drive_integrations.custom_hr.api.'
LEAVE, CLAIM, SHIFT = 'Leave Application', 'Expense Claim', 'Shift Request'
STATUS = {LEAVE: 'status', CLAIM: 'approval_status', SHIFT: 'status'}
UNDECIDED = {LEAVE: 'Open', CLAIM: 'Draft', SHIFT: 'Draft'}
APPROVER = {LEAVE: 'leave_approver', CLAIM: 'expense_approver', SHIFT: 'approver'}
WAITS = 'Waiting for approval'
# asker: has every approver on record. lone: has none. boss: decides leave and claims. lead: decides shifts, holds only the role Employee.
# other: holds the approver roles, but nobody names them. dept: named by the department only. hr, hr2: HR Managers with a record.
ASKER, LONE, BOSS, LEAD, OTHER, DEPT, HR, HR2 = (f'{each}@example.com' for each in (
    'asker.r', 'lone.r', 'boss.r', 'lead.r', 'other.r', 'dept.r', 'hr.r', 'hr2.r'))
APPROVERS = ['Employee', 'Leave Approver', 'Expense Approver']
PEOPLE = {ASKER: ['Employee'], LONE: ['Employee'], BOSS: APPROVERS, LEAD: ['Employee'], OTHER: APPROVERS, DEPT: APPROVERS,
          HR: ['Employee', 'HR Manager', 'HR User'], HR2: ['Employee', 'HR Manager', 'HR User']}


def as_told(mode):
    from erpnext_drive_integrations.custom_hr import approval_routes, phone_requests, presence
    device = 'phone' if mode == 'phone' else 'qr'
    presence.request_device = lambda: device
    presence.require_signed_decision = lambda *a, **k: None
    presence.checked_in = lambda *a, **k: True
    if mode == 'broken':
        for rule in ('fill', 'hold', 'after_save', 'before_withdraw'):
            setattr(approval_routes, rule, lambda *a, **k: None)
        phone_requests._opens_there = lambda *a, **k: True


def serve(mode):
    as_told(mode)
    from frappe.utils import bench_helper
    sys.argv = ['bench', 'frappe', '--site', SITE, 'serve', '--port', str(PORTS[mode]), '--noreload']
    bench_helper.main()


def work():
    """Writes the phone requests that wait in the queue, as a worker would, and leaves every other job where it is."""
    import frappe
    frappe.init(SITE)
    frappe.connect()
    from frappe.utils.background_jobs import get_queue
    queue, done = get_queue('short'), 0
    for job in queue.jobs:
        if str(job.kwargs.get('method')).endswith('phone_requests.open_job'):
            queue.remove(job)
            job.perform()
            done += 1
    print('DONE', done)


BEGIN = '''
import json, frappe
frappe.init(site=SITE); frappe.connect()
'''
END = '''
frappe.db.commit(); frappe.clear_cache()
print("LOOK1")
'''

MAKE = '''
from frappe.utils.password import update_password
company = frappe.get_all("Company", order_by="creation asc", pluck="name")[0]
def make(**values):
    doc = frappe.get_doc(values)
    doc.insert(ignore_permissions=True)
    return doc
for user, roles in PEOPLE.items():
    make(doctype="User", email=user, first_name=user.split("@")[0], send_welcome_email=0, roles=[{"role": r} for r in roles])
    update_password(user, PASSWORD)
    # Frappe counts the accounts made in the last hour and refuses more: the made-up ones count as older.
    frappe.db.set_value("User", user, "creation", frappe.utils.add_to_date(None, hours=-2), update_modified=False)
    make(doctype="Mobile Device", user=user, platform="Android", enabled=1, token="x" + user, token_hash="x" + user)
top = [d for d in frappe.get_all("Department", filters={"is_group": 1}, fields=["name", "parent_department"]) if not d.parent_department][0].name
plain = make(doctype="Department", department_name="Routes plain", company=company, parent_department=top).name
listed = make(doctype="Department", department_name="Routes listed", company=company, parent_department=top,
              expense_approvers=[{"approver": DEPT}], leave_approvers=[{"approver": DEPT}]).name
shift = make(doctype="Shift Type", name="Routes evening", start_time="14:00:00", end_time="22:00:00").name
employees = {}
for n, user in enumerate(PEOPLE):
    doc = make(doctype="Employee", first_name=user.split("@")[0], company=company, gender="Female", date_of_birth="1990-01-02", date_of_joining="2021-01-01",
               status="Active", user_id=user, create_user_permission=int(user not in (HR, HR2)), department=listed if user == LEAD else plain, employee_number=f"R{n}",
               cell_number=f"98765002{n:02d}")
    employees[user] = doc.name
for user in (ASKER, HR):
    frappe.db.set_value("Employee", employees[user], {"leave_approver": BOSS, "expense_approver": BOSS, "shift_request_approver": LEAD})
frappe.db.set_value("Employee", employees[BOSS], {"leave_approver": BOSS, "expense_approver": BOSS})
payable = frappe.db.get_value("Company", company, "default_payroll_payable_account")
frappe.db.set_value("Company", company, "default_expense_claim_payable_account", payable)
expense = frappe.get_all("Account", filters={"company": company, "root_type": "Expense", "is_group": 0}, pluck="name")[0]
make(doctype="Expense Claim Type", expense_type="Routes travel", accounts=[{"company": company, "default_account": expense}])
frappe.db.set_single_value("HR Settings", "send_leave_notification", 1)
template = frappe.get_all("Email Template", pluck="name")
if template:
    for field in ("leave_approval_notification_template", "leave_status_notification_template"):
        frappe.db.set_single_value("HR Settings", field, template[0])
# From before the routes: a draft that was rejected, one marked Approved that nobody submitted, one that is open.
older = {}
for day, status in OLD:
    doc = make(doctype="Leave Application", employee=employees[ASKER], leave_type="Leave Without Pay", from_date=day, to_date=day,
               company=company, status="Open", leave_approver=BOSS)
    frappe.db.set_value("Leave Application", doc.name, "status", status)
    older[status] = doc.name
frappe.db.commit(); frappe.clear_cache()
print("LOOK" + json.dumps({"company": company, "employees": employees, "shift": shift, "older": older, "payable": payable,
                          "center": frappe.db.get_value("Company", company, "cost_center")}))
'''


class Trial:
    def __init__(self, check, in_site):
        # Never today: somebody on leave today may decide nothing.
        self.check, self.in_site, self.day = check, in_site, datetime.date.today() + datetime.timedelta(days=30)
        self.password = secrets.token_hex(12) + 'Aa!'
        self.old = [(str(datetime.date.today() + datetime.timedelta(days=20 + n)), status) for n, status in enumerate(('Rejected', 'Approved', 'Open'))]

    def run(self, code):
        known = dict(SITE=SITE, PEOPLE=PEOPLE, PASSWORD=self.password, OLD=self.old, ASKER=ASKER, LONE=LONE, BOSS=BOSS, LEAD=LEAD, OTHER=OTHER,
                     DEPT=DEPT, HR=HR, HR2=HR2)
        return self.in_site('\n'.join(f'{name} = {value!r}' for name, value in known.items()) + BEGIN + code)

    def ask_site(self, what):
        return self.run(f'print("LOOK" + json.dumps({what}, default=str))')

    def put(self, code):
        self.run(code + END)

    def command(self, name, *args, fine=True):
        done = subprocess.run([sys.executable, '-m', 'frappe.utils.bench_helper', 'frappe', '--site', SITE, 'execute', R + name,
                               *(['--args', json.dumps(args)] if args else [])], capture_output=True, text=True)
        said = done.stdout.strip()
        for line in said.splitlines():
            print('       |', line)
        self.check(f'the command {name} {" ".join(args)}'.strip() + (': done' if fine else ': refused'), (done.returncode == 0) is fine, done.stderr[-1500:])
        return said

    def people(self):
        self.at = {mode: {user: Desk(port, user, self.password) for user in PEOPLE} for mode, port in PORTS.items()}

    def next_day(self, days=1):
        first = self.day
        self.day += datetime.timedelta(days=days)
        return {'from_date': str(first), 'to_date': str(first + datetime.timedelta(days=days - 1))}

    # ---------- asking ----------

    def ask(self, kind, who=ASKER, mode='computer', days=1, **more):
        values, today = {'employee': self.made['employees'][who], 'company': self.made['company']}, str(datetime.date.today())
        if kind == LEAVE:
            values.update(leave_type='Leave Without Pay', posting_date=today, status='Open', **self.next_day(days))
        elif kind == SHIFT:
            values.update(shift_type=self.made['shift'], status='Draft', approver=LEAD, **self.next_day(days))
        else:
            values.update(posting_date=today, approval_status='Draft', payable_account=self.made['payable'], currency='INR', exchange_rate=1, cost_center=self.made['center'],
                          expenses=[{'doctype': 'Expense Claim Detail', 'expense_date': today, 'expense_type': 'Routes travel', 'amount': 500, 'sanctioned_amount': 500,
                                     'cost_center': self.made['center']}])
        desk = self.at[mode][who]
        doc = desk.save(new(kind, **{**values, **more}))
        if kind == CLAIM:
            doc = desk.call('frappe.model.workflow.apply_workflow', doc=json.dumps(doc), action='Send for approval')
        return doc['name']

    def stored(self, kind, name):
        """[document status, approval field, state, approver, version]"""
        return self.ask_site(f'frappe.db.get_value({kind!r}, {name!r}, ["docstatus", {STATUS[kind]!r}, "workflow_state", {APPROVER[kind]!r}, "modified"])')

    def alerts(self, name):
        """Of this trial's people: the site has other HR Managers, from the steps before."""
        told = self.ask_site(f'frappe.get_all("Notification Record", filters={{"reference_name": {name!r}, "open_key": ["is", "set"]}}, pluck="user")')
        return sorted(user for user in told if user in PEOPLE)

    # ---------- deciding ----------

    def listed(self, user, name):
        rows = self.at['phone'][user].ask('GET', f'/api/method/{NOTE}approvals')['message']['items']
        return next((row for row in rows if row['name'] == name), None)

    def decide(self, user, kind, name, action='Approve', version=None):
        phone = self.at['phone'][user]
        if version is None:
            version = phone.ask('GET', f'/api/method/{NOTE}approval', params={'doctype': kind, 'name': name})['message']['version']
        return phone.call(NOTE + 'approval_decide', doctype=kind, name=name, action=action, version=version, state=WAITS, request_id=str(uuid.uuid4()))

    def refused(self, what, act, *words):
        try:
            said = act()
            self.check(what, False, f'NOT REFUSED: {str(said)[:300]}')
        except Refused as wrong:
            self.check(what, not words or any(word in str(wrong) for word in words), str(wrong)[:700])

    def press(self, user, kind, name, action='Approve', mode='computer'):
        desk = self.at[mode][user]
        return desk.call('frappe.model.workflow.apply_workflow', doc=json.dumps(desk.load(kind, name)), action=action)

    def change(self, user, kind, name, mode='computer', **values):
        desk = self.at[mode][user]
        return desk.save({**desk.load(kind, name), **values})

    def submit(self, user, kind, name):
        desk = self.at['phone'][user]
        return desk.call('frappe.client.submit', doc=json.dumps(desk.load(kind, name)))

    def panel(self, user, kind, name):
        return self.at['computer'][user].ask('GET', f'/api/method/{PHONE}phone_request_status', params={'doctype': kind, 'name': name})['message']['state']

    def worker(self):
        done = subprocess.run([sys.executable, __file__, 'work'], capture_output=True, text=True)
        if done.returncode:
            print(done.stderr[-2000:])

    # ---------- the steps ----------

    def commands(self):
        check = self.check
        said = self.command('make')
        check('make: three routes, switched off', said.count('made, switched off') == 3, said)
        check('making them switched none on', self.ask_site('frappe.get_all("Workflow", filters={"is_active": 1, "document_type": ["in", ["Leave Application", "Expense Claim", "Shift Request"]]})') == [])
        check('make again: there already', self.command('make').count('there already') == 3)
        self.put('d = frappe.get_doc("Workflow", "Shift Request approval"); d.transitions[0].condition = "1"; d.save()\n'
                 'frappe.get_doc(dict(doctype="Workflow", workflow_name="Somebody else", document_type="Expense Claim", is_active=1, workflow_state_field="workflow_state",'
                 ' states=[dict(state="Draft", doc_status="0", allow_edit="HR Manager")], transitions=[])).insert()')
        said = self.command('make')
        check('make names what somebody changed, and leaves it', 'Shift Request: LEFT ALONE' in said and 'only on the site' in said, said)
        check('make names another route that is on, and stops for that type', 'Expense Claim: NOT MADE, another route is on: Somebody else' in said, said)
        self.command('switch_on', SHIFT, fine=False)
        self.command('switch_on', CLAIM, fine=False)
        self.put('for n in ("Somebody else", "Shift Request approval"): frappe.delete_doc("Workflow", n)')
        self.command('make')
        said = self.command('check')
        check('check: numbers, no names', not any(user in said for user in PEOPLE), said)
        for kind in STATUS:
            self.command('switch_on', kind)
        older = {status: self.stored(LEAVE, name)[:3] for status, name in self.made['older'].items()}
        check('switching on puts older documents right', older == {'Rejected': [0, 'Rejected', 'Rejected'], 'Approved': [0, 'Open', WAITS], 'Open': [0, 'Open', WAITS]}, older)
        check('and tells the approver of what waits', self.alerts(self.made['older']['Open']) == [BOSS])

    def each_type(self):
        for kind, boss, part, field in ((LEAVE, BOSS, 'Leave Ledger Entry', 'transaction_name'), (CLAIM, BOSS, 'GL Entry', 'voucher_no'),
                                        (SHIFT, LEAD, 'Shift Assignment', 'shift_request')):
            try:
                self.one_type(kind, boss, part, field)
            except Exception as wrong:  # noqa: BLE001 - the other types are still tried
                self.check(f'{kind}: went to its end', False, f'{type(wrong).__name__}: {wrong}')
        paid = self.ask_site('len(frappe.get_all("GL Entry", filters={"voucher_type": "Expense Claim", "account": ["in", frappe.get_all("Account", filters={"account_type": ["in", ["Bank", "Cash"]]}, pluck="name")]}))')
        self.check('approving a claim paid nothing', paid == 0, paid)

    def one_type(self, kind, boss, part, field):
        check, name = self.check, self.ask(kind)
        check(f'{kind}: waits, with the approver on record', self.stored(kind, name)[2:4] == [WAITS, boss], self.stored(kind, name))
        check(f'{kind}: the alert goes to the approver only', self.alerts(name) == [boss], self.alerts(name))
        twice = self.ask_site(f'len(frappe.get_all("PWA Notification", filters={{"reference_document_name": {name!r}}}))')
        check(f'{kind}: and not once more from Frappe HR', twice == 0, twice)
        row = self.listed(boss, name)
        check(f'{kind}: in the phone\'s list, with Approve and Reject', bool(row) and row['actions'] == ['Approve', 'Reject'], row)
        check(f'{kind}: not in anybody else\'s list', not any(self.listed(user, name) for user in PEOPLE if user != boss))
        paper = self.at['phone'][boss].ask('GET', f'/api/method/{NOTE}approval_document', params={'doctype': kind, 'name': name})['message']
        check(f'{kind}: the phone opens the whole document', bool(paper), str(paper)[:200])
        version = row['version'] if row else None
        for user, who in ((ASKER, 'the person themselves'), (OTHER, 'an approver who is not named'), (HR2, 'HR, not the approver')):
            self.refused(f'{kind}: {who} cannot approve it on the phone', lambda: self.decide(user, kind, name, 'Approve', version))
            self.refused(f'{kind}: {who} cannot approve it at the computer', lambda: self.press(user, kind, name))
            self.refused(f'{kind}: {who} cannot set the approval field', lambda: self.at['phone'][user].call(
                'frappe.client.set_value', doctype=kind, name=name, fieldname=json.dumps({STATUS[kind]: 'Approved', 'workflow_state': 'Approved'})))
            self.refused(f'{kind}: {who} cannot submit it', lambda: self.submit(user, kind, name))
        check(f'{kind}: still waits', self.stored(kind, name)[:3] == [0, UNDECIDED[kind], WAITS], self.stored(kind, name))
        # At the computer, then on the phone.
        self.refused(f'{kind}: Approve at the computer says it was sent to the phone', lambda: self.press(boss, kind, name), 'Sent to your phone')
        self.worker()
        check(f'{kind}: the panel waits', self.panel(boss, kind, name) == 'waiting', self.panel(boss, kind, name))
        sent = self.at['phone'][boss].ask('GET', f'/api/method/{PHONE}phone_pending')['message']['items']
        check(f'{kind}: the phone has it', [each['name'] for each in sent] == [name], sent)
        self.refused(f'{kind}: the approver cannot submit it beside the route, on the phone either', lambda: self.submit(boss, kind, name))
        answer = self.decide(boss, kind, name)
        check(f'{kind}: approved on the phone and submitted', answer.get('code') == 'done' and self.stored(kind, name)[:3] == [1, 'Approved', 'Approved'], (answer, self.stored(kind, name)))
        check(f'{kind}: the panel at the computer is done', self.panel(boss, kind, name) == 'done', self.panel(boss, kind, name))
        check(f'{kind}: nothing waits any more', self.alerts(name) == [])
        count = self.ask_site(f'frappe.db.count({part!r}, {{{field!r}: {name!r}}})')
        check(f'{kind}: Frappe HR did its part ({part})', count > 0, count)
        rights = self.ask_site(f'frappe.get_all("DocShare", filters={{"share_name": {name!r}, "user": {boss!r}}}, fields=["write", "submit"])')
        check(f'{kind}: the approver keeps no right to change it', not any(each['write'] or each['submit'] for each in rights), rights)
        again = self.ask(kind)
        answer = self.decide(boss, kind, again, 'Reject')
        check(f'{kind}: rejected, and it stays a draft', self.stored(kind, again)[:3] == [0, 'Rejected', 'Rejected'], (answer, self.stored(kind, again)))
        self.refused(f'{kind}: a rejected one is not approved afterwards', lambda: self.press(boss, kind, again))

    def what_was_asked(self):
        check, boss = self.check, self.at['computer'][BOSS]
        name, shift = self.ask(LEAVE, days=3), self.ask(SHIFT)
        far = {'to_date': str(self.day + datetime.timedelta(days=20))}
        for kind, one, user, values, what in ((LEAVE, name, BOSS, far, 'a date'), (LEAVE, name, BOSS, {'description': 'something else'}, 'the reason'),
                                              (LEAVE, name, BOSS, {'employee': self.made['employees'][LONE]}, 'the person'),
                                              (LEAVE, name, BOSS, {'leave_approver': OTHER}, 'the approver'), (SHIFT, shift, LEAD, far, 'a date')):
            self.refused(f'{kind}: the approver changes {what}: refused', lambda: self.change(user, kind, one, **values))
        self.refused('Leave Application: the approver changes a date while approving: refused', lambda: self.at['phone'][BOSS].call(
            'frappe.client.save', doc=json.dumps({**self.at['phone'][BOSS].load(LEAVE, name), **far, 'workflow_state': 'Rejected', 'status': 'Rejected'})), 'not change what was asked')
        self.refused('the approver does not take the request away', lambda: boss.call('frappe.desk.form.save.discard', doctype=LEAVE, name=name))
        # Changed after it was opened.
        seen = self.listed(BOSS, name)['version']
        self.change(ASKER, LEAVE, name, description='one more word')
        self.refused('changed after it was opened: looked at again first', lambda: self.decide(BOSS, LEAVE, name, 'Approve', seen), 'changed after you opened it')
        check('then approved', self.decide(BOSS, LEAVE, name)['code'] == 'done')
        half = self.ask(LEAVE, days=2, half_day=1, half_day_date=str(self.day))
        self.decide(BOSS, LEAVE, half)
        check('a half day in two days: 1.5 days', self.ask_site(f'frappe.db.get_value("Leave Application", {half!r}, "total_leave_days")') == 1.5)
        # Less granted.
        claim = self.ask(CLAIM)
        doc = boss.load(CLAIM, claim)
        opened = self.listed(BOSS, claim)
        check('a claim: the amount and both facts, before anything is lowered', [opened['amount'], [(f['label'], f['value']) for f in opened['facts']]]
              == ['500.00', [('Claimed', '500.00'), ('Granted', '500.00')]], opened)
        self.refused('Approve pressed at the computer before it is lowered', lambda: self.press(BOSS, CLAIM, claim), 'Sent to your phone')
        self.worker()
        doc['expenses'][0]['sanctioned_amount'] = 300
        boss.save(doc)
        self.refused('lowered after the facts were read: not decided, looked at again first', lambda: self.decide(BOSS, CLAIM, claim, 'Approve', opened['version']), 'changed after you opened it')
        sent = next((each for each in self.at['phone'][BOSS].ask('GET', f'/api/method/{PHONE}phone_pending')['message']['items'] if each['name'] == claim), {})
        check('lowered after Approve at the computer: the phone is told that it changed', bool(sent) and sent['version'] != sent['pressed_version'], sent)
        paper = self.at['phone'][BOSS].ask('GET', f'/api/method/{NOTE}approval_document', params={'doctype': CLAIM, 'name': claim})['message']
        words = {field['label']: field['value'] for field in paper['fields']}
        line = next(table for table in paper['tables'] if table['field'] == 'expenses')
        named = {column['label']: line['rows'][0].get(column['field']) for column in line['columns']}
        check('the phone says Claimed 500 and Granted 300, in the total and on the line', (paper['amount'], words.get('Claimed'), words.get('Granted'), named.get('Claimed'), named.get('Granted'))
              == ('300.00', '500.00', '300.00', '500.00', '300.00'), (paper['amount'], words, named))
        self.decide(BOSS, CLAIM, claim)
        check('a claim with less granted is booked with that', self.ask_site(f'float(frappe.db.get_value("Expense Claim", {claim!r}, "total_sanctioned_amount"))') == 300)
        claim = self.ask(CLAIM)
        doc = boss.load(CLAIM, claim)
        doc['expenses'][0]['amount'] = doc['expenses'][0]['sanctioned_amount'] = 900
        self.refused('the approver does not raise the claim', lambda: boss.save(doc), 'not change what was asked')
        # Marked as paid.
        account = self.ask_site('frappe.db.get_value("Company", COMPANY, "default_cash_account")'.replace('COMPANY', repr(self.made['company'])))
        paid = self.ask(CLAIM, is_paid=1, mode_of_payment='Cash', bank_or_cash_account=account)
        self.refused('a claim marked "Is Paid" is not approved, and says what to do', lambda: self.decide(BOSS, CLAIM, paid), 'Accounts takes that tick off')
        self.change(HR2, CLAIM, paid, is_paid=0)
        check('without the tick it is approved', self.decide(BOSS, CLAIM, paid)['code'] == 'done')

    def nobody_on_record(self):
        check = self.check
        for kind in (LEAVE, CLAIM):
            name = self.ask(kind, LONE)
            check(f'{kind}, nobody on record: the HR Managers are told', self.alerts(name) == sorted([HR, HR2]) and not self.stored(kind, name)[3], (self.alerts(name), self.stored(kind, name)))
            self.refused(f'{kind}, nobody on record: another approver does not decide', lambda: self.press(OTHER, kind, name))
            check(f'{kind}, nobody on record: an HR Manager approves', self.decide(HR, kind, name)['code'] == 'done')
        self.refused('a shift request without an approver is not saved', lambda: self.ask(SHIFT, LONE, approver=None))
        claim = self.ask(CLAIM, LEAD)
        check('a claim goes to the department\'s approver', self.stored(CLAIM, claim)[3] == DEPT and self.alerts(claim) == [DEPT], self.stored(CLAIM, claim))

    def ones_own(self):
        check = self.check
        own = self.ask(LEAVE, BOSS)
        check('an approver named on their own record does not get their own request', not self.stored(LEAVE, own)[3] and BOSS not in self.alerts(own), (self.stored(LEAVE, own), self.alerts(own)))
        self.refused('nobody names themselves', lambda: self.ask(LEAVE, BOSS, leave_approver=BOSS))
        mine = self.ask(LEAVE, HR2)
        check('an HR Manager\'s own request goes to the other HR Manager', self.alerts(mine) == [HR], self.alerts(mine))
        version = self.at['phone'][HR].ask('GET', f'/api/method/{NOTE}approval', params={'doctype': LEAVE, 'name': mine})['message']['version']
        self.refused('an HR Manager does not approve their own on the phone', lambda: self.decide(HR2, LEAVE, mine, 'Approve', version), 'your own document')
        self.refused('nor at the computer', lambda: self.press(HR2, LEAVE, mine))
        self.refused('nor by the approval field', lambda: self.change(HR2, LEAVE, mine, status='Approved'))
        self.refused('nor enters somebody else\'s name on it', lambda: self.change(HR2, LEAVE, mine, leave_approver=OTHER), 'Only an HR Manager can change who approves this')
        self.refused('nor asks with a friend\'s name', lambda: self.ask(LEAVE, HR2, leave_approver=OTHER), 'Choose your own approver')
        claim = self.ask(CLAIM, HR2)
        self.press(HR2, CLAIM, claim, 'Take back')
        self.refused('nor enters it after taking a claim back', lambda: self.change(HR2, CLAIM, claim, expense_approver=OTHER), 'Choose your own approver')
        sent = self.ask(LEAVE)
        self.refused('the person does not change the approver after sending', lambda: self.change(ASKER, LEAVE, sent, leave_approver=OTHER))
        # An import holds to the same rules: Frappe marks its saves, and our other checks step aside for them.
        for what, values in (('the approval field', "status='Approved'"), ('a friend as approver', 'leave_approver=OTHER')):
            said = self.run(f'frappe.set_user(HR2); frappe.flags.in_import = True\nd = frappe.get_doc("Leave Application", {mine!r}); d.update(dict({values}))\n'
                            'try:\n    d.save(); print("LOOK0")\nexcept Exception as e:\n    print("LOOK" + json.dumps(str(e)))')
            check(f'an import with {what} on one\'s own request: refused', bool(said), said)

    def another_approver(self):
        check, moved = self.check, self.ask(SHIFT)
        self.put(f'd = frappe.get_doc("Department", frappe.db.get_value("Employee", {self.made["employees"][ASKER]!r}, "department"))\n'
                 'd.append("shift_request_approver", {"approver": OTHER}); d.append("shift_request_approver", {"approver": HR}); d.save()')
        self.change(HR2, SHIFT, moved, approver=OTHER)
        rights = self.ask_site(f'frappe.get_all("DocShare", filters={{"share_name": {moved!r}}}, pluck="user")')
        check('another approver: the alert and the right move with the name', self.alerts(moved) == [OTHER] and LEAD not in rights, (self.alerts(moved), rights))
        version = self.listed(OTHER, moved)['version']
        self.refused('the first approver cannot decide it any more', lambda: self.decide(LEAD, SHIFT, moved, 'Approve', version))
        self.change(HR, SHIFT, moved, approver=HR)
        check('an HR Manager enters their own name for somebody else: it is in their list', bool(self.listed(HR, moved)), self.alerts(moved))
        check('and decides', self.decide(HR, SHIFT, moved)['code'] == 'done')
        home = self.ask(LEAVE, days=2, custom_work_from_home=1)
        self.refused('work from home: HR does not decide', lambda: self.press(HR, LEAVE, home))
        self.refused('work from home without an approver on record is not asked', lambda: self.ask(LEAVE, LONE, custom_work_from_home=1))
        check('work from home: the approver on record decides', self.decide(BOSS, LEAVE, home)['code'] == 'done')
        gone = self.ask(LEAVE)
        self.put('d = frappe.get_doc("User", BOSS); d.enabled = 0; d.save()')
        try:
            self.change(HR2, LEAVE, gone, leave_approver=OTHER)
            check('an approver who left: HR enters another, who is told', self.alerts(gone) == [OTHER], self.alerts(gone))
        finally:
            # An account that was off has lost its phone: it is registered again, or nothing would be sent to it any more.
            self.put('d = frappe.get_doc("User", BOSS); d.enabled = 1; d.save()\n'
                     'frappe.get_doc(dict(doctype="Mobile Device", user=BOSS, platform="Android", enabled=1, token="again", token_hash="again")).insert()')
            for mode, port in PORTS.items():
                self.at[mode][BOSS] = Desk(port, BOSS, self.password)

    def taken_back(self):
        check = self.check
        name = self.ask(LEAVE)
        version = self.listed(BOSS, name)['version']
        self.at['phone'][ASKER].call(PHONE + 'leave_cancel', name=name, modified=version, request_id=str(uuid.uuid4()))
        check('a leave taken back on the phone: withdrawn, and nobody is asked any more', self.stored(LEAVE, name)[:3] == [2, 'Cancelled', 'Cancelled'] and self.alerts(name) == [],
              (self.stored(LEAVE, name), self.alerts(name)))
        self.refused('and cannot be approved', lambda: self.decide(BOSS, LEAVE, name, 'Approve', version))
        claim = self.ask(CLAIM)
        self.press(ASKER, CLAIM, claim, 'Take back')
        check('a claim taken back is a draft again, and nobody is asked', self.stored(CLAIM, claim)[:3] == [0, 'Draft', 'Draft'] and self.alerts(claim) == [], self.stored(CLAIM, claim))
        self.press(ASKER, CLAIM, claim, 'Send for approval')
        check('and can be sent again', self.alerts(claim) == [BOSS], self.alerts(claim))
        shift = self.ask(SHIFT)
        self.at['computer'][ASKER].call('frappe.desk.form.save.discard', doctype=SHIFT, name=shift)
        check('a shift request taken back at the computer', self.stored(SHIFT, shift)[2] == 'Cancelled' and self.alerts(shift) == [], self.stored(SHIFT, shift))
        leave = self.ask(LEAVE)
        self.decide(BOSS, LEAVE, leave)
        hr = self.at['phone'][HR2]
        hr.save(hr.load(LEAVE, leave), 'Cancel')
        check('an approved leave that HR cancels says so', self.stored(LEAVE, leave)[:3] == [2, 'Cancelled', 'Cancelled'], self.stored(LEAVE, leave))

    def without_the_rules(self):
        """On the server with the routes' rules taken out each of these must go the wrong way."""
        check, name = self.check, self.ask(LEAVE, mode='broken', leave_approver=BOSS)
        check('without the rules: nobody is told', self.alerts(name) == [], self.alerts(name))
        name, far = self.ask(LEAVE), str(self.day + datetime.timedelta(days=10))
        self.change(BOSS, LEAVE, name, mode='broken', to_date=far)
        check('without the rules: the approver changes a date', self.ask_site(f'frappe.db.get_value("Leave Application", {name!r}, "to_date")') == far)
        self.day += datetime.timedelta(days=15)
        friend = self.ask(LEAVE, HR2, leave_approver=OTHER, mode='broken')
        check('without the rules: an HR Manager asks with a friend\'s name', self.stored(LEAVE, friend)[3] == OTHER)

    def off(self):
        check, name = self.check, self.ask(LEAVE)
        self.command('switch_off', LEAVE)
        check('switched off: the documents stay, nothing waits on a phone', self.stored(LEAVE, name)[:2] == [0, 'Open'] and self.alerts(name) == [], self.stored(LEAVE, name))
        plain = self.ask(LEAVE, leave_approver=BOSS)
        check('switched off: a new leave is as before', self.stored(LEAVE, plain)[:2] == [0, 'Open'] and self.alerts(plain) == [])
        self.refused('without a route the computer does not say "sent to your phone"', lambda: self.change(BOSS, LEAVE, plain, status='Approved'), 'Approve this on your phone')
        self.worker()
        check('and no panel waits', self.panel(BOSS, LEAVE, plain) == 'none', self.panel(BOSS, LEAVE, plain))
        self.refused('with the old rule it said so', lambda: self.change(BOSS, LEAVE, plain, mode='broken', status='Approved'), 'Sent to your phone')
        for kind in (CLAIM, SHIFT):
            self.command('switch_off', kind)


def tried(check, in_site):
    import requests
    trial = Trial(check, in_site)
    trial.made = trial.run(MAKE)
    since = trial.ask_site('str(frappe.utils.now())')
    log, servers = open('/bench/logs/web.txt', 'a'), []
    try:
        trial.commands()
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
        for step in (trial.each_type, trial.what_was_asked, trial.nobody_on_record, trial.ones_own, trial.another_approver, trial.taken_back,
                     trial.without_the_rules, trial.off):
            try:
                step()
            except Exception as wrong:  # noqa: BLE001 - one run shows every step
                check(f'the step {step.__name__} went to its end', False, f'{type(wrong).__name__}: {wrong}')
    finally:
        for server in servers:
            server.terminate()
    errors = trial.ask_site(f'[[r.method, str(r.error)[-600:]] for r in frappe.get_all("Error Log", filters={{"creation": [">", {since!r}]}}, fields=["method", "error"], limit=0)]')
    for method, error in errors:
        print('    ERROR LOG', method, '|', error.strip()[-400:])
    check('the routes wrote no error into the log', not [each for each in errors if 'approval_route' in each[1]], len(errors))


if __name__ == '__main__':
    {'serve': lambda: serve(sys.argv[2]), 'work': work}[sys.argv[1]]()
