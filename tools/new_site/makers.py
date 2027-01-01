"""P198: who made a record is put back at every save (custom_hr/record_maker.py), tried on the real Frappe, ERPNext and Frappe HR.

Two more servers on the same site, both our code: one as it is, one where the two functions of record_maker do nothing. An ordinary day of work is
done on both and must end the same; then a made-up maker is sent in every way of saving. On the first it must never be stored. On the second
Frappe itself refuses most of them ("Value cannot be changed for Created By"), but it stores the rows' and that of a cancel: were nothing
stored there, the trial would prove nothing. On both the rule that a submit needs a check-in and an approval the phone's key
(presence.guard) is set aside, in these processes only: a trial has no phone.
"""
import copy
import csv
import io
import json
import os
import secrets
import statistics
import subprocess
import sys
import time

SITE, PORTS = 'new.localhost', {'with': 8001, 'without': 8002}
MAKER, OTHER, HR, BOSS = 'maker@example.com', 'other@example.com', 'hr.maker@example.com', 'boss@example.com'
WORKERS = {'with': 'worker.a@example.com', 'without': 'worker.b@example.com'}
CREATED = '2020-01-01 00:00:00.000000'
TODAY = time.gmtime(time.time() + 19800)        # in India, as the site
DAY = time.strftime('%Y-%m-%d', TODAY)
YEAR_BEGINS = f'{TODAY.tm_year - (TODAY.tm_mon < 4)}-04-01'     # of the fiscal year the wizard made (trial.py)


def as_told(mode):
    """This process with the guard, or without it."""
    from erpnext_drive_integrations.custom_hr import presence, record_maker
    presence.guard = lambda *a, **k: None
    if mode == 'without':
        record_maker.may = lambda doc=None, ptype=None, user=None, **k: True
        record_maker.keep = lambda doc=None, method=None, **k: None


def serve(mode):
    as_told(mode)
    from frappe.utils import bench_helper
    sys.argv = ['bench', 'frappe', '--site', SITE, 'serve', '--port', str(PORTS[mode]), '--noreload']
    bench_helper.main()


def work(mode):
    """Does the imports that wait, as a worker would, and leaves every other job where it is."""
    as_told(mode)
    import frappe
    frappe.init(SITE)
    frappe.connect()
    from frappe.utils.background_jobs import get_queue
    queue, done = get_queue('default'), 0
    for job in queue.jobs:
        if job.kwargs.get('event') == 'data_import':
            queue.remove(job)
            job.perform()
            done += 1
    print('DONE', done)


MAKE = '''
import json, frappe
from frappe.utils.password import update_password
frappe.init(site=%(site)r); frappe.connect()
company = frappe.get_all("Company", pluck="name")[0]
def make(**values):
    doc = frappe.get_doc(values)
    doc.insert(ignore_permissions=True)
    return doc
trade = ["Sales User", "Sales Manager", "Purchase User", "Purchase Manager", "Accounts User", "Accounts Manager", "Stock User", "Stock Manager", "Item Manager"]
people = {%(maker)r: trade, %(other)r: trade, %(hr)r: ["HR Manager", "HR User", "Payroll Manager"], %(boss)r: ["Leave Approver"], %(a)r: ["Employee"], %(b)r: ["Employee"]}
for user, roles in people.items():
    make(doctype="User", email=user, first_name=user.split("@")[0], send_welcome_email=0, roles=[{"role": r} for r in roles if frappe.db.exists("Role", r)])
    update_password(user, %(password)r)
code = next((c for c in frappe.get_all("GST HSN Code", pluck="name", limit=500) if len(c) >= 6), None)
group = frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name")[0]
for item in ("Makers work", "Makers more"):
    make(doctype="Item", item_code=item, item_name=item, item_group=group, stock_uom="Nos", is_stock_item=0, gst_hsn_code=code)
make(doctype="Customer", customer_name="Makers Customer", customer_type="Company",
     customer_group=frappe.get_all("Customer Group", filters={"is_group": 0}, pluck="name")[0], territory=frappe.get_all("Territory", filters={"is_group": 0}, pluck="name")[0])
frappe.db.set_single_value("Selling Settings", "allow_against_multiple_purchase_orders", 1)   # many orders here carry the same words
year = int(%(day)r[:4])
holidays = make(doctype="Holiday List", holiday_list_name="Makers", from_date=f"{year - 1}-01-01", to_date=f"{year + 1}-12-31").name
make(doctype="Holiday List Assignment", holiday_list=holidays, applicable_for="Company", assigned_to=company, from_date=f"{year - 1}-01-01").submit()
cash = frappe.get_all("Account", filters={"company": company, "account_type": "Cash", "is_group": 0}, pluck="name")[0]
frappe.db.set_value("Company", company, "default_cash_account", cash)
payable = frappe.db.get_value("Company", company, "default_payroll_payable_account")
kind = frappe.db.get_value("Account", payable, "account_type")
if kind != "Payable":
    frappe.db.set_value("Account", payable, "account_type", "Payable")
expense = frappe.get_all("Account", filters={"company": company, "root_type": "Expense", "is_group": 0, "account_name": ["like", "Salar%%"]}, pluck="name")[0]
make(doctype="Salary Component", salary_component="Makers Pay", salary_component_abbr="MKP", type="Earning", accounts=[{"company": company, "account": expense}])
structure = make(doctype="Salary Structure", name="Makers Structure", company=company, currency="INR", is_active="Yes", payroll_frequency="Monthly",
                 earnings=[{"salary_component": "Makers Pay", "abbr": "MKP", "amount": 31000}])
structure.submit()
if not frappe.db.exists("Response Rule", "Vendor Onboarding"):
    make(doctype="Response Rule", document_type="Vendor Onboarding", enabled=1, link_valid_days=7, different_approver=1, approver_roles=[{"role": "Purchase Manager"}])
for state in ("Makers draft", "Makers asked", "Makers agreed"):
    make(doctype="Workflow State", workflow_state_name=state)
for action in ("Makers ask", "Makers agree"):
    make(doctype="Workflow Action Master", workflow_action_name=action)
make(doctype="Workflow", workflow_name="Makers", document_type="Material Request", is_active=1, workflow_state_field="workflow_state", send_email_alert=0,
     states=[{"state": "Makers draft", "doc_status": "0", "allow_edit": "Purchase User"}, {"state": "Makers asked", "doc_status": "0", "allow_edit": "Purchase User"},
             {"state": "Makers agreed", "doc_status": "1", "allow_edit": "Purchase Manager"}],
     transitions=[{"state": "Makers draft", "action": "Makers ask", "next_state": "Makers asked", "allowed": "Purchase User", "allow_self_approval": 1, %(sends)r: 1},
                  {"state": "Makers asked", "action": "Makers agree", "next_state": "Makers agreed", "allowed": "Purchase Manager", "allow_self_approval": 0}])
frappe.db.commit(); frappe.clear_cache()
print("LOOK" + json.dumps({"company": company, "holidays": holidays, "cash": cash, "payable": payable, "structure": structure.name, "code": code,
    "cost_center": frappe.db.get_value("Company", company, "cost_center"), "db": [frappe.conf.db_name], "scheduler": frappe.db.get_single_value("System Settings", "enable_scheduler")}))
'''

ASSIGN = '''
import json, frappe
frappe.init(site=%(site)r); frappe.connect()
doc = frappe.get_doc({"doctype": "Salary Structure Assignment", "employee": %(employee)r, "salary_structure": %(structure)r, "from_date": %(year_begins)r,
                      "company": %(company)r, "currency": "INR", "base": 31000, "payroll_payable_account": %(payable)r})
doc.insert(ignore_permissions=True); doc.submit(); frappe.db.commit()
print("LOOK" + json.dumps(doc.name))
'''

END = '''
import json, frappe
frappe.init(site=%(site)r); frappe.connect()
frappe.db.set_value("Workflow", "Makers", "is_active", 0); frappe.db.commit(); frappe.clear_cache()
print("LOOK" + json.dumps([[r.method, str(r.error)[-700:]] for r in frappe.get_all("Error Log", filters={"creation": [">", %(since)r]}, fields=["method", "error"], order_by="creation asc", limit=0)]))
'''


class Refused(Exception):
    pass


class Desk:
    """One person at one of the two servers."""

    def __init__(self, port, user=None, password=None, http=None):
        import requests
        self.web, self.user, self.http = f'http://127.0.0.1:{port}', user, http or requests.Session()
        self.http.headers['Host'] = SITE
        if user:
            self.ask('POST', '/api/method/login', data={'usr': user, 'pwd': password})

    def ask(self, how, path, **more):
        answer = self.http.request(how, self.web + path, timeout=600, allow_redirects=False, **more)
        try:
            said = answer.json()
        except ValueError:
            said = {}
        if answer.status_code != 200:
            words = str(said.get('_server_messages') or said.get('exception') or answer.text[-300:])
            raise Refused(f'{answer.status_code} {words[:600]} {str(said.get("exc") or "")[-500:]}')
        return said

    def call(self, method, **values):
        said = self.ask('POST', f'/api/method/{method}', data={k: v if isinstance(v, str) else json.dumps(v) for k, v in values.items()})
        return said.get('message') if said.get('message') is not None else (said.get('docs') or [None])[0]

    def save(self, doc, action='Save'):
        """As the form does it."""
        said = self.ask('POST', '/api/method/frappe.desk.form.save.savedocs', data={'doc': json.dumps(doc), 'action': action})
        return said['docs'][0]

    def load(self, doctype, name):
        return self.ask('GET', '/api/method/frappe.desk.form.load.getdoc', params={'doctype': doctype, 'name': name})['docs'][0]


def new(doctype, **values):
    """A new form, with its rows."""
    n = secrets.token_hex(4)
    for rows in values.values():
        for at, row in enumerate(rows if isinstance(rows, list) else ()):
            row.update({'__islocal': 1, 'name': f'new-row-{n}-{at}', 'idx': at + 1})
    return {'doctype': doctype, '__islocal': 1, '__unsaved': 1, 'name': f'new-{doctype.lower().replace(" ", "-")}-{n}', 'docstatus': 0, **values}


def copied(doc, **values):
    """What the menu "Duplicate" and the button "Amend" make of a record in the browser."""
    doc = {k: v for k, v in copy.deepcopy(doc).items() if k not in ('modified', 'modified_by', 'creation', 'owner', 'amended_from', '__onload', 'status', '_user_tags')}
    for rows in doc.values():
        for row in rows if isinstance(rows, list) else ():
            for key in ('modified', 'modified_by', 'creation', 'owner', 'parent'):
                row.pop(key, None)
    return new(doc.pop('doctype'), **{**{k: v for k, v in doc.items() if k not in ('name', 'docstatus')}, **values})


def forged(doc, date=True, **values):
    """date: with a made-up day too."""
    doc = {**copy.deepcopy(doc), **values, 'owner': OTHER, **({'creation': CREATED} if date else {})}
    for rows in doc.values():
        for row in rows if isinstance(rows, list) else ():
            if isinstance(row, dict) and row.get('doctype'):
                row.update(owner=OTHER, creation=CREATED)
    return doc


class Side:
    """Everything of one of the two servers: its people, its records, its results."""

    def __init__(self, mode, made, password, first, db):
        self.mode, self.made, self.db, self.results, self.have = mode, made, db, {}, {}
        port = PORTS[mode]
        self.maker, self.other, self.hr, self.boss = (Desk(port, user, password) for user in (MAKER, OTHER, HR, BOSS))
        self.worker = Desk(port, WORKERS[mode], password)
        self.first = Desk(port, http=first.http)

    def look(self, doctype, name, *fields):
        self.db.execute(f"select {', '.join(f'`{f}`' for f in fields)} from `tab{doctype}` where name = %s", (name,))
        return self.db.fetchone()

    def rows(self, doctype, parent):
        self.db.execute(f"select name, owner, cast(creation as char) from `tab{doctype}` where parent = %s order by idx", (parent,))
        return self.db.fetchall()

    def ledger(self, name):
        self.db.execute("select count(*), cast(round(sum(debit), 2) as char), cast(round(sum(credit), 2) as char) from `tabGL Entry` where voucher_no = %s and is_cancelled = 0", (name,))
        return list(self.db.fetchone())

    def step(self, name, act):
        try:
            self.results[name] = act()
        except Exception as wrong:  # noqa: BLE001 - one run shows every step
            self.results[name] = f'NOT DONE: {type(wrong).__name__}: {wrong}'

    # ---------- the ordinary day ----------

    def order(self, **values):
        item = {'doctype': 'Sales Order Item', 'item_code': 'Makers work', 'qty': 2, 'rate': 100, 'delivery_date': DAY}
        return new('Sales Order', company=self.made['company'], customer='Makers Customer', order_type='Sales', transaction_date=DAY, delivery_date=DAY,
                   currency='INR', items=[dict(item), dict(item, item_code='Makers more', qty=1, rate=50)], **values)

    def day(self):
        have, made, short = self.have, self.made, lambda doc, *more: [doc.get(k) for k in ('docstatus', 'status', 'grand_total', *more)]

        def draft():
            have['order'] = self.maker.save(self.order())
            return short(have['order'])

        def changed():
            doc = copy.deepcopy(have['order'])
            doc['items'][0]['qty'] = 3
            doc['items'].append({'doctype': 'Sales Order Item', '__islocal': 1, 'name': 'new-row-x', 'idx': 3, 'item_code': 'Makers work', 'qty': 1, 'rate': 10, 'delivery_date': DAY,
                                 'parent': doc['name'], 'parenttype': 'Sales Order', 'parentfield': 'items'})
            have['order'] = self.maker.save(doc)
            return short(have['order']), len(have['order']['items'])

        def by_a_colleague():
            have['order'] = self.other.save({**have['order'], 'po_no': 'by a colleague'})
            return [have['order']['po_no'], *self.look('Sales Order', have['order']['name'], 'owner', 'modified_by')]

        def submitted():
            have['order'] = self.maker.save(have['order'], 'Submit')
            return short(have['order'])

        def after_submit():
            have['order'] = self.maker.save({**have['order'], 'po_no': 'after the submit'}, 'Update')
            return have['order']['po_no'], have['order']['docstatus']

        def update_items():
            rows = [{'docname': r['name'], 'name': r['name'], 'item_code': r['item_code'], 'qty': r['qty'] + 1, 'rate': r['rate'], 'delivery_date': DAY, 'idx': r['idx']} for r in have['order']['items']]
            rows.append({'item_code': 'Makers more', 'qty': 1, 'rate': 5, 'delivery_date': DAY, 'idx': len(rows) + 1})
            self.maker.call('erpnext.controllers.accounts_controller.update_child_qty_rate', parent_doctype='Sales Order', trans_items=json.dumps(rows),
                            parent_doctype_name=have['order']['name'], child_docname='items')
            have['order'] = self.maker.load('Sales Order', have['order']['name'])
            return short(have['order']), {r[1] for r in self.rows('Sales Order Item', have['order']['name'])} == {MAKER}

        def invoice():
            doc = self.maker.call('erpnext.selling.doctype.sales_order.sales_order.make_sales_invoice', source_name=have['order']['name'])
            doc = self.maker.save({**doc, '__islocal': 1, 'name': 'new-sales-invoice-1'})
            have['invoice'] = self.maker.save(doc, 'Submit')
            return short(have['invoice'], 'outstanding_amount'), self.ledger(have['invoice']['name'])

        def payment():
            doc = self.maker.call('erpnext.accounts.doctype.payment_entry.payment_entry.get_payment_entry', dt='Sales Invoice', dn=have['invoice']['name'])
            doc = self.maker.save({**doc, '__islocal': 1, 'name': 'new-payment-entry-1', 'reference_no': 'x', 'reference_date': DAY, 'paid_to': doc.get('paid_to') or made['cash']})
            have['payment'] = self.maker.save(doc, 'Submit')
            return [have['payment'].get(k) for k in ('docstatus', 'paid_amount')], self.ledger(have['payment']['name']), \
                [str(v) for v in self.look('Sales Invoice', have['invoice']['name'], 'outstanding_amount', 'status')]

        def cancelled():
            self.maker.save(self.maker.load('Payment Entry', have['payment']['name']), 'Cancel')
            have['invoice'] = self.maker.save(self.maker.load('Sales Invoice', have['invoice']['name']), 'Cancel')
            return have['invoice']['docstatus'], self.ledger(have['payment']['name']), self.ledger(have['invoice']['name'])

        def amended():
            doc = self.maker.save(copied(have['invoice'], amended_from=have['invoice']['name']))
            doc = self.maker.save(doc, 'Submit')
            return short(doc), doc['name'].endswith('-1'), self.ledger(doc['name'])

        def duplicate():
            doc = self.maker.save(copied(have['order']))
            return short(doc), len(doc['items']), self.look('Sales Order', doc['name'], 'owner')

        def one_value():
            have['light'] = self.maker.save(self.order())['name']
            return self.maker.call('frappe.client.set_value', doctype='Sales Order', name=have['light'], fieldname='po_no', value='one value')['po_no']

        def several():
            answer = self.maker.call('frappe.client.bulk_update', docs=json.dumps([{'doctype': 'Sales Order', 'docname': have['light'], 'po_no': 'several'}]))
            return answer, self.look('Sales Order', have['light'], 'po_no')

        def list_edit():
            answer = self.maker.call('frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs', doctype='Sales Order', docnames=json.dumps([have['light']]),
                                     action='update', data=json.dumps({'po_no': 'list'}))
            more = self.maker.call('frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs', doctype='Sales Order', docnames=json.dumps([have['light']]), action='submit')
            return answer, more, self.look('Sales Order', have['light'], 'po_no', 'docstatus')

        def rest():
            answer = self.maker.ask('POST', '/api/resource/Sales Order', json={k: v for k, v in self.order().items() if k not in ('__islocal', 'name')})['data']
            answer = self.maker.ask('PUT', f'/api/resource/Sales Order/{answer["name"]}', json={'po_no': 'rest'})['data']
            return short(answer), answer['po_no']

        def import_new():
            name, state = self.importing('Insert New Records', [['customer', 'company', 'transaction_date', 'delivery_date', 'po_no', 'items.item_code', 'items.qty', 'items.rate', 'items.delivery_date'],
                                                                ['Makers Customer', made['company'], DAY, DAY, f'import {self.mode}', 'Makers work', 4, 25, DAY]])
            self.db.execute('select name, owner, cast(grand_total as char) from `tabSales Order` where po_no = %s', (f'import {self.mode}',))
            row = self.db.fetchone()
            have['imported'] = row and row[0]
            return state, row and list(row[1:])

        def import_change():
            name, state = self.importing('Update Existing Records', [['name', 'po_no'], [have['imported'], f'changed {self.mode}']])
            return state, str(self.look('Sales Order', have['imported'], 'po_no')[0]).split()[0]

        def workflow():
            doc = self.request()
            doc = self.maker.call('frappe.model.workflow.apply_workflow', doc=json.dumps(doc), action='Makers ask')
            first = doc['workflow_state']
            doc = self.other.call('frappe.model.workflow.apply_workflow', doc=json.dumps(doc), action='Makers agree')
            return first, doc['workflow_state'], doc['docstatus']

        def employee():
            doc = self.hr.save(new('Employee', first_name=f'Worker {self.mode}', company=made['company'], gender='Female', date_of_birth='1991-02-03', date_of_joining='2021-01-01',
                                   status='Active', user_id=WORKERS[self.mode], holiday_list=made['holidays'], leave_approver=BOSS))
            have['employee'] = self.hr.save({**doc, 'cell_number': '+91-9000000001' if self.mode == 'with' else '+91-9000000002'})
            return have['employee']['status'], self.look('Employee', have['employee']['name'], 'owner')

        def leave():
            doc = self.worker.save(new('Leave Application', employee=have['employee']['name'], leave_type='Leave Without Pay', from_date=DAY, to_date=DAY, company=made['company'],
                                       posting_date=DAY, status='Open', leave_approver=BOSS, description='a day'))
            doc = self.worker.save({**doc, 'description': 'a day off'})
            have['leave'] = doc['name']
            doc = self.boss.save({**self.boss.load('Leave Application', doc['name']), 'status': 'Approved'})
            doc = self.boss.save(doc, 'Submit')
            return doc['docstatus'], doc['status'], self.look('Leave Application', doc['name'], 'owner') == (WORKERS[self.mode],)

        def payroll():
            have['assigned'] = in_the_site(ASSIGN % {'site': SITE, 'employee': have['employee']['name'], 'year_begins': YEAR_BEGINS, **made})
            month = YEAR_BEGINS[:4] + '-05'
            doc = new('Payroll Entry', company=made['company'], posting_date=f'{month}-31', start_date=f'{month}-01', end_date=f'{month}-31', payroll_frequency='Monthly', currency='INR',
                      exchange_rate=1, payroll_payable_account=made['payable'], cost_center=made['cost_center'], salary_slip_based_on_timesheet=0, validate_attendance=0, employees=[])
            said = self.hr.ask('POST', '/api/method/run_doc_method', data={'docs': json.dumps(doc), 'method': 'fill_employee_details'})
            doc = said['docs'][0]
            doc['employees'] = [row for row in doc['employees'] if row['employee'] == have['employee']['name']]
            doc = self.hr.save({**doc, '__islocal': 1})
            have['payroll'] = self.hr.save(doc, 'Submit')['name']
            self.hr.ask('POST', '/api/method/run_doc_method', data={'dt': 'Payroll Entry', 'dn': have['payroll'], 'method': 'submit_salary_slips'})
            self.db.execute('select docstatus, cast(net_pay as char), owner, journal_entry from `tabSalary Slip` where payroll_entry = %s', (have['payroll'],))
            slips = [list(row) for row in self.db.fetchall()]
            booked = [self.ledger(row.pop()) for row in slips]
            return self.look('Payroll Entry', have['payroll'], 'docstatus', 'status', 'error_message'), slips, booked

        def payroll_back():
            doc = self.hr.save(self.hr.load('Payroll Entry', have['payroll']), 'Cancel')
            self.db.execute('select count(*) from `tabSalary Slip` where payroll_entry = %s and docstatus < 2', (have['payroll'],))
            return doc['docstatus'], self.db.fetchone()

        def vendor():
            doc = self.maker.save(new('Vendor Onboarding', invite_name='Somebody'))
            have['vendor'] = self.maker.save({**doc, 'invite_name': 'Somebody else'})
            return have['vendor']['status'], self.look('Vendor Onboarding', have['vendor']['name'], 'owner')

        for name, act in (('a new sales order', draft), ('a change and one row more', changed), ('a change by a colleague', by_a_colleague), ('its submit', submitted),
                          ('a change after the submit', after_submit), ('ERPNext\'s "Update Items"', update_items), ('a sales invoice of it', invoice), ('its payment entry', payment),
                          ('both cancelled', cancelled), ('the invoice amended', amended), ('a duplicate', duplicate), ('one value', one_value), ('several at once', several),
                          ('list edit and list submit', list_edit), ('REST', rest), ('an import of new records', import_new), ('an import of changes', import_change),
                          ('a workflow', workflow), ('an employee', employee), ('a leave', leave), ('a payroll', payroll), ('the payroll cancelled', payroll_back), ('a vendor', vendor)):
            self.step(name, act)

    def request(self):
        return self.maker.save(new('Material Request', company=self.made['company'], material_request_type='Purchase', transaction_date=DAY, schedule_date=DAY,
                                   items=[{'doctype': 'Material Request Item', 'item_code': 'Makers work', 'qty': 1, 'schedule_date': DAY, 'uom': 'Nos', 'conversion_factor': 1}]))

    def importing(self, kind, table):
        out = io.StringIO()
        csv.writer(out).writerows(table)
        said = self.first.ask('POST', '/api/method/upload_file', files={'file': (f'import-{secrets.token_hex(4)}.csv', out.getvalue(), 'text/csv')}, data={'is_private': '1'})
        name = self.first.ask('POST', '/api/resource/Data Import', json={'reference_doctype': 'Sales Order', 'import_type': kind, 'import_file': said['message']['file_url'],
                                                                        'mute_emails': 1})['data']['name']
        self.first.call('frappe.core.doctype.data_import.data_import.form_start_import', data_import=name)
        done = subprocess.run([sys.executable, __file__, 'work', self.mode], capture_output=True, text=True)
        state = self.look('Data Import', name, 'status')[0]
        if state != 'Success':
            self.db.execute('select messages, exception from `tabData Import Log` where data_import = %s', (name,))
            raise Refused(f'{state} {done.returncode} {done.stdout[-200:]} {done.stderr[-900:]} {str(self.db.fetchall())[-1200:]} {self.look("Data Import", name, "template_warnings")}')
        return name, state

    # ---------- a made-up maker ----------

    def attacks(self):
        """Each answers (record type, name, who really made it, what must have been changed) after it was sent."""
        maker, found = self.maker, {}
        both = self.mode == 'with'

        def forged(doc, **values):
            return globals()['forged'](doc, both, **values)

        def draft():
            return maker.save(self.order())

        def submitted():
            return maker.save(draft(), 'Submit')

        def client(call, doc):
            maker.call(f'frappe.client.{call}', doc=json.dumps(doc))
            return doc['name']

        def bulk(call, doctype='Sales Order'):
            name = draft()['name']
            call(name, {'owner': OTHER, 'po_no': 'sent', **({'creation': CREATED} if both else {})})
            return name
        lists = 'frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs'

        def bulk_update(name, values):
            answer = maker.call('frappe.client.bulk_update', docs=json.dumps([{'doctype': 'Sales Order', 'docname': name, **values}]))
            if answer.get('failed_docs'):
                raise Refused(str(answer)[-500:])

        def list_edit(name, values):
            if failed := maker.call(lists, doctype='Sales Order', docnames=json.dumps([name]), action='update', data=json.dumps(values)):
                raise Refused(str(failed))

        def amend():
            doc = maker.save(submitted(), 'Cancel')
            return maker.save(forged(copied(doc, amended_from=doc['name'])))['name']

        def add_row():
            doc = draft()
            doc['items'].append({'doctype': 'Sales Order Item', '__islocal': 1, 'name': 'new-row-y', 'idx': 3, 'item_code': 'Makers more', 'qty': 1, 'rate': 7, 'delivery_date': DAY,
                                 'parent': doc['name'], 'parenttype': 'Sales Order', 'parentfield': 'items'})
            return client('save', forged(doc, po_no='sent'))

        def rows_only():
            doc = draft()
            return client('save', {**forged(doc, po_no='sent'), 'owner': doc['owner'], 'creation': doc['creation']})

        def import_new():
            word = f'forged {self.mode}'
            self.importing('Insert New Records', [['customer', 'company', 'transaction_date', 'delivery_date', 'po_no', 'owner', 'items.item_code', 'items.qty', 'items.rate', 'items.delivery_date'],
                                                  ['Makers Customer', self.made['company'], DAY, DAY, word, OTHER, 'Makers work', 4, 25, DAY]])
            self.db.execute('select name from `tabSales Order` where po_no = %s', (word,))
            return self.db.fetchone()[0]

        def import_change():
            name = draft()['name']
            self.importing('Update Existing Records', [['name', 'po_no', 'owner'], [name, 'sent', OTHER]])
            return name

        ways = {
            'frappe.client.save of a draft': lambda: client('save', forged(draft(), po_no='sent')),
            'the form, Save': lambda: maker.save(forged(draft(), po_no='sent'))['name'],
            'the form, Submit': lambda: maker.save(forged(draft(), po_no='sent'), 'Submit')['name'],
            'the form, Update': lambda: maker.save(forged(submitted(), po_no='sent'), 'Update')['name'],
            'the form, Cancel': lambda: maker.save(forged(submitted()), 'Cancel')['name'],
            'frappe.client.submit': lambda: client('submit', forged(draft(), po_no='sent')),
            'frappe.client.save after the submit': lambda: client('save', forged(submitted(), po_no='sent')),
            'frappe.client.save that cancels': lambda: client('save', forged(submitted(), docstatus=2)),
            'REST, version 1': lambda: bulk(lambda name, values: maker.ask('PUT', f'/api/resource/Sales Order/{name}', json=values)),
            'REST, version 2': lambda: bulk(lambda name, values: maker.ask('PATCH', f'/api/v2/document/Sales Order/{name}', json=values)),
            'set_value with several fields': lambda: bulk(lambda name, values: maker.call('frappe.client.set_value', doctype='Sales Order', name=name, fieldname=json.dumps(values))),
            'bulk_update': lambda: bulk(bulk_update),
            'list edit': lambda: bulk(list_edit),
            'a new record': lambda: maker.save(forged(self.order(po_no='sent')))['name'],
            'an amended record': amend,
            'a row more': add_row,
            'the rows only': rows_only,
            'an import of new records': import_new,
            'an import of changes': import_change,
        }
        for way, act in ways.items():
            before = time.strftime('%Y-%m-%d', time.gmtime(time.time() - 86400))
            try:
                name = act()
                owner, creation = self.look('Sales Order', name, 'owner', 'creation')
                real = 'first@example.com' if way == 'an import of new records' else MAKER
                rows = self.rows('Sales Order Item', name)
                found[way] = {'owner': owner == real, 'creation': str(creation) > before, 'rows': bool(rows) and all(r[1] == real and r[2] > before for r in rows),
                              'saved': 'Cancel' in way or 'cancels' in way or way == 'an amended record' or self.look('Sales Order', name, 'po_no')[0] in ('sent', f'forged {self.mode}')}
            except Exception as wrong:  # noqa: BLE001
                found[way] = f'NOT DONE: {wrong}'

        def one_row(way, send):
            try:
                doc = draft()
                row = doc['items'][0]['name']
                send(row)
                now = next(r for r in self.rows('Sales Order Item', doc['name']) if r[0] == row)
                found[way] = {'owner': now[1] == MAKER, 'creation': now[2] != CREATED, 'rows': True, 'saved': True}
            except Exception as wrong:  # noqa: BLE001
                found[way] = f'NOT DONE: {wrong}'
        one_row('set_value on a row', lambda row: maker.call('frappe.client.set_value', doctype='Sales Order Item', name=row, fieldname=json.dumps({'owner': OTHER, 'creation': CREATED})))
        one_row('REST on a row', lambda row: maker.ask('PUT', f'/api/resource/Sales Order Item/{row}', json={'owner': OTHER, **({'creation': CREATED} if both else {})}))

        for way, desk, doctype, name, real in (('an employee', self.hr, 'Employee', (self.have.get('employee') or {}).get('name'), HR),
                                               ('a vendor', self.maker, 'Vendor Onboarding', (self.have.get('vendor') or {}).get('name'), MAKER)):
            try:
                desk.call('frappe.client.save', doc=json.dumps(forged(desk.load(doctype, name))))
                owner, creation = self.look(doctype, name, 'owner', 'creation')
                found[way] = {'owner': owner == real, 'creation': str(creation) > before, 'rows': True, 'saved': True}
            except Exception as wrong:  # noqa: BLE001
                found[way] = f'NOT DONE: {wrong}'
        return found

    def own_approvals(self):
        """What a made-up maker is good for: to approve one's own. Each answers whether it was refused, and the words."""
        said = {}

        def tries(way, act):
            try:
                said[way] = [False, str(act())[:200]]
            except Refused as wrong:
                said[way] = [True, str(wrong)]
            except Exception as wrong:  # noqa: BLE001
                said[way] = [None, f'NOT DONE: {wrong}']

        def workflow():
            doc = self.maker.call('frappe.model.workflow.apply_workflow', doc=json.dumps(self.request()), action='Makers ask')
            self.maker.call('frappe.client.save', doc=json.dumps(forged(doc, self.mode == 'with')))
            return self.maker.call('frappe.model.workflow.apply_workflow', doc=json.dumps(doc), action='Makers agree')['workflow_state']

        def leave():
            doc = self.hr.save(new('Leave Application', employee=self.have['employee']['name'], leave_type='Leave Without Pay', from_date=YEAR_BEGINS[:4] + '-06-10', to_date=YEAR_BEGINS[:4] + '-06-10',
                                   company=self.made['company'], posting_date=DAY, status='Open', leave_approver=BOSS, description='for somebody'))
            self.hr.call('frappe.client.save', doc=json.dumps(forged(doc, self.mode == 'with')))
            doc = self.hr.load('Leave Application', doc['name'])
            return self.hr.save({**doc, 'status': 'Approved'})['status']

        def vendor():
            self.maker.call('frappe.client.save', doc=json.dumps(forged(self.maker.load('Vendor Onboarding', self.have['vendor']['name']), self.mode == 'with')))
            return self.maker.call('erpnext_drive_integrations.onboarding.vendor.approve', name=self.have['vendor']['name'])
        tries('a workflow', workflow)
        tries('a leave for somebody', leave)
        tries('a vendor', vendor)
        return said


in_the_site = None


def times(sides):
    """200 saves of a small record and of one with 20 rows on each server, in turns of 25."""
    took = {}
    for kind, rows in (('small', 1), ('20 rows', 20)):
        docs = {}
        for mode, side in sides.items():
            doc = side.order()
            doc['items'] = [dict(doc['items'][0], name=f'new-row-{n}', idx=n + 1) for n in range(rows)]
            docs[mode] = side.maker.save(doc)
        for turn in range(8):
            for mode in (list(sides) if turn % 2 else list(sides)[::-1]):
                for n in range(25):
                    docs[mode]['po_no'] = f'{turn} {n}'
                    began = time.monotonic()
                    docs[mode] = sides[mode].maker.save(docs[mode])
                    took.setdefault((kind, mode), []).append((time.monotonic() - began) * 1000)
    for (kind, mode), each in took.items():
        print(f'    TIME 200 saves, {kind}, {mode} the guard: {sum(each) / 1000:.1f} s in all, {statistics.median(each):.1f} ms in the middle, {sorted(each)[189]:.1f} ms for the slowest twentieth')
    return took


def tried(first, check, in_site):
    global in_the_site
    import MySQLdb
    import requests
    in_the_site = in_site
    password = secrets.token_hex(12) + 'Aa!'
    since = time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(time.time() + 19800))   # the site's clock is India's
    from erpnext_drive_integrations.notifications.rules import SENDS as sends
    made = in_the_site(MAKE % {'site': SITE, 'maker': MAKER, 'other': OTHER, 'hr': HR, 'boss': BOSS, 'a': WORKERS['with'], 'b': WORKERS['without'], 'password': password, 'day': DAY, 'sends': sends})
    base = MySQLdb.connect(host='db', user='root', password=os.environ.get('DB_ROOT', 'throwaway'), database=made['db'][0], charset='utf8mb4', autocommit=True)
    servers, log = [], open('/bench/logs/web.txt', 'a')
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
        sides = {mode: Side(mode, made, password, first, base.cursor()) for mode in PORTS}
        for side in sides.values():
            side.day()
        guarded, free = sides['with'], sides['without']
        for name, seen in guarded.results.items():
            plain = free.results[name]
            check(f'the ordinary day, {name}: done, and as without the guard', not str(seen).startswith('NOT DONE') and str(seen) == str(plain), f'\n      with    {seen}\n      without {plain}')
            if str(seen) == str(plain):
                print('           ', str(seen)[:230])
        kept, open_to = guarded.attacks(), free.attacks()
        for way, seen in kept.items():
            check(f'a made-up maker, {way}: saved, and put back', isinstance(seen, dict) and all(seen.values()), seen)
        for way, seen in open_to.items():
            print(f'    without the guard, {way}: ', seen if not isinstance(seen, dict) else 'made up: ' + (', '.join(k for k, v in seen.items() if not v) or 'nothing'))
        stored = {way for way, seen in open_to.items() if isinstance(seen, dict) and not (seen['owner'] and seen['creation'] and seen['rows'])}
        check('the trial itself: without the guard the made-up maker of a cancel and of rows is stored',
              stored >= {'frappe.client.save that cancels', 'the rows only', 'a new record', 'an amended record', 'set_value on a row'}, sorted(stored))
        left = {way: seen for way, seen in open_to.items() if not isinstance(seen, dict) and 'Created By' not in seen and way != 'list edit'}   # that one names no reason
        check('the trial itself: what was not saved without the guard, Frappe refused for its maker', not left, left)
        stopped, passed = guarded.own_approvals(), free.own_approvals()
        for way, words in (('a workflow', 'Self approval'), ('a leave for somebody', 'You asked for this leave'),
                                     ('a vendor', 'different person')):
            check(f'one\'s own approval after a made-up maker, {way}: refused', stopped[way][0] is True and words in stopped[way][1], stopped[way])
            check(f'without the guard Frappe refuses that made-up maker, {way}', passed[way][0] is True and 'Created By' in passed[way][1], passed[way])
        times(sides)
    finally:
        for server in servers:
            server.terminate()
        errors = in_the_site(END % {'site': SITE, 'since': since})
    for method, error in errors:
        print('    ERROR LOG', method, '|', error.strip()[-400:])
    check('no error of the guard in the error log', not [e for e in errors if 'record_maker' in e[1]], len(errors))


if __name__ == '__main__':
    {'serve': serve, 'work': work}[sys.argv[1]](sys.argv[2])
