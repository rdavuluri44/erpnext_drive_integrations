"""A purchase order is typed in the Desk, the sign-in ends, the person comes back (.github/workflows/form-copy.yml). It runs on the runner; the
site is in the container `erp`. Written with AI assistance (Claude)."""
import http.client
import http.server
import json
import re
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path

from playwright.sync_api import Error, sync_playwright
from site_words import WORD

DESK, A, B = 'https://erp.example.com', 'buyer@example.com', 'other@example.com'
SAVE = '**/api/method/frappe.desk.form.save.savedocs'
QUESTION = 'Purchase Order not saved. Open it again?'
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('.')
failed, gone, unknown = [], [], set()      # gone: pages that had their orderly end; unknown: methods of calls that were not passed on


def check(what, good, seen=''):
    print(('  ok      ' if good else '  FAILED  ') + what + ('' if good else f': {str(seen)[:1500]}'), flush=True)
    if not good:
        failed.append(what)


# ---------- the site under its https name ----------

class Pass(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def go(self):
        if self.path == '/trial-left':
            gone.append(1)
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        inner = http.client.HTTPConnection('127.0.0.1', 8000, timeout=120)
        try:
            sent = {k: v for k, v in self.headers.items() if k.lower() not in ('connection', 'accept-encoding')}
            inner.request(self.command, self.path, body, {**sent, 'X-Forwarded-Proto': 'https'})
            answer = inner.getresponse()
            data = answer.read()
            # The ERP puts this script into its pages where the sign-in service is in force (portal/sso.py); this site has none.
            if 'text/html' in (answer.getheader('Content-Type') or '') and b'/session.js' not in data:
                data = data.replace(b'</head>', b'<script defer src="/assets/erpnext_drive_integrations/session.js?v=trial"></script></head>', 1)
            self.send_response(answer.status)
            for name, value in answer.getheaders():
                if name.lower() not in ('connection', 'transfer-encoding', 'content-length', 'date', 'server'):
                    self.send_header(name, value)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(data)
        except OSError:
            self.close_connection = True
        finally:
            inner.close()

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_PATCH = do_OPTIONS = do_QUERY = go      # ERPNext asks for prices with QUERY

    def send_error(self, code, *more):
        if code == 501:
            unknown.add(self.command)
        super().send_error(code, *more)

    def log_message(self, *_):
        pass


def serve():
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', 'made-up.pem', '-out', 'made-up.crt', '-days', '2',
                    '-subj', '/CN=erp.example.com'], check=True, capture_output=True)
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 8443), Pass)
    server.handle_error = lambda *_: None      # a page that closes leaves its connection: no fault of the trial, and no lines in its answer
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain('made-up.crt', 'made-up.pem')
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def site(code):
    """Runs this in the site, as the server does; answers `out`."""
    whole = ('import json, frappe\nfrappe.init(site="new.localhost"); frappe.connect(); frappe.set_user("Administrator")\n' + code +
             '\nfrappe.db.commit()\nprint("LOOK" + json.dumps(out, default=str))')
    done = subprocess.run(['docker', 'exec', '-w', '/bench/sites', 'erp', '/bench/env/bin/python', '-c', whole], capture_output=True, text=True)
    line = next((line for line in done.stdout.splitlines() if line.startswith('LOOK')), None)
    if line is None:
        raise SystemExit('STOPPED: ' + done.stderr[-3000:])
    return json.loads(line[4:])


PRICES = {}
# What a page threw that is no error of its own kind: Playwright calls it only "Object".
THROWN = """for (const kind of ['error', 'unhandledrejection']) addEventListener(kind, e => {
  const what = kind === 'error' ? e.error : e.reason;
  if (!what || what instanceof Error) return;
  let said;
  try { said = JSON.stringify(what, (_, v) => typeof v === 'function' ? undefined : v); } catch { said = Object.keys(what).join(); }
  console.debug('trial-thrown ' + kind + ' ' + location.pathname + ' ' + String(said).slice(0, 500));
});"""


def ends(user):
    site(f"""from frappe.sessions import clear_sessions
for left in range(9, -1, -1):
    try:
        clear_sessions(user={user!r}, force=True)
        break
    except frappe.QueryDeadlockError:       # a page used its session at this very moment
        frappe.db.rollback()
        if not left:
            raise
out = 1""")


def orders():
    return site('out = frappe.db.count("Purchase Order")')


def copies():
    return site(f'out = frappe.db.count("Unsaved Form", {{"user": {A!r}, "content": ("is", "set")}})')


def keys():
    return site(f'out = frappe.get_all("Unsaved Form", {{"user": {A!r}, "content": ("is", "set")}}, pluck="name")')


# ---------- the person ----------

SEEN = '''() => {
  const d = cur_frm.doc, pick = (o, names) => Object.fromEntries(names.map(n => [n, o[n] ?? null]));
  return { name: d.name, unsaved: !!d.__unsaved, local: !!d.__islocal,
    values: pick(d, ['supplier', 'company', 'schedule_date', 'trial_note', 'trial_file', 'net_total', 'total_taxes_and_charges', 'grand_total', 'rounded_total',
      'discount_amount', 'additional_discount_percentage', 'apply_discount_on', 'taxes_and_charges', 'docstatus', 'transaction_date']),
    items: (d.items || []).map(r => pick(r, ['name', 'idx', 'item_code', 'qty', 'price_list_rate', 'discount_percentage', 'rate', 'amount', 'net_amount', 'schedule_date', 'uom'])),
    taxes: (d.taxes || []).map(r => pick(r, ['name', 'idx', 'account_head', 'rate', 'tax_amount', 'total'])) };
}'''
FILL = '''async tax => {
  const f = cur_frm, seen = window.trial_tax = [], began = Date.now(), original = frappe.model.set_value;
  const told = what => seen.push([Date.now() - began, what, f.doc.taxes_and_charges || '', (f.doc.taxes || []).length, f.doc.__details_party || '', !!f.updating_party_details]);
  frappe.model.set_value = function (dt, dn, field, value) {      // who changes the tax, for a run that fails
    if (field === 'taxes_and_charges' || field === 'taxes') told(`${field} = ${value}`);
    return original.apply(this, arguments);
  };
  await f.set_value('supplier', 'Example Supplier');
  // ERPNext fills in what it knows of a new supplier, the tax too: a person sees that come before they choose another tax.
  for (let n = 0; n < 300 && (f.doc.__details_party !== 'Example Supplier' || f.updating_party_details); n++) await new Promise(next => setTimeout(next, 100));
  await frappe.after_ajax();
  told('the supplier is filled in');
  await f.set_value('schedule_date', '2030-01-01');
  await f.set_value('trial_note', 'half typed');
  const put = async (row, values) => { for (const [k, v] of Object.entries(values)) await frappe.model.set_value(row.doctype, row.name, k, v); await frappe.after_ajax(); };
  f.clear_table('items');
  await put(f.add_child('items'), { item_code: 'Cement', qty: 3 });
  await put(f.add_child('items'), { item_code: 'Sand', qty: 5 });
  await put(f.doc.items[1], { rate: 37 });
  await f.set_value('taxes_and_charges', tax);
  await frappe.after_ajax();
  await f.set_value('apply_discount_on', 'Net Total');
  await f.set_value('additional_discount_percentage', 5);
  await frappe.after_ajax();
  f.refresh_fields();
  told('typed');
  frappe.model.set_value = original;
}'''
CHANGE = '''async note => {
  const row = cur_frm.doc.items[1];
  await cur_frm.set_value('trial_note', note);
  await frappe.model.set_value(row.doctype, row.name, 'qty', 6);
  await cur_frm.set_value('schedule_date', '2030-02-02');
  await frappe.after_ajax();
}'''
UPLOAD = '''async () => {
  const d = new FormData(), more = { is_private: 1, doctype: cur_frm.doctype, docname: cur_frm.docname, fieldname: 'trial_file' };
  d.append('file', new Blob(['a trial']), 'trial.txt');
  for (const [k, v] of Object.entries(more)) d.append(k, v);
  const r = await fetch('/api/method/upload_file', { method: 'POST', headers: { 'X-Frappe-CSRF-Token': frappe.csrf_token, Accept: 'application/json' }, body: d });
  const m = (await r.json()).message;
  await cur_frm.set_value('trial_file', m.file_url);
  return m.file_url;
}'''
MANY = '''() => {
  const f = cur_frm, one = f.doc.items[0];
  for (let i = f.doc.items.length; i < 300; i++) {
    const r = f.add_child('items'), own = { name: r.name, idx: r.idx };
    Object.assign(r, one, own, { description: 'A line of an order with words as people write them, ' + i });
  }
  f.dirty();
  return f.doc.items.length;
}'''
SIGN_IN = '''async ([usr, pwd]) => {
  const r = await fetch('/api/method/login', { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded', Accept: 'application/json' }, body: new URLSearchParams({ usr, pwd }) });
  return r.status;
}'''
SHOWN = "name => window.cur_frm && cur_frm.docname === name && cur_frm.doc.__unsaved && !document.querySelector('#freeze')"
STORED = '() => !cur_frm.doc.__islocal && !cur_frm.doc.__unsaved'


KEY = "() => document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'F5', bubbles: true, cancelable: true }))"      # false: held
FROZEN = "() => !!document.querySelector('#freeze')"
KEEP = '**/*form_copy.api.keep'


def kept(answer):
    return answer.url.endswith('form_copy.api.keep')


class Person:
    def __init__(self, play, tax):
        self.play, self.tax, self.wrong, self.sent = play, tax, [], []
        self.start()

    def start(self):
        self.browser = self.play.chromium.launch(channel='chrome', headless=True, args=['--host-resolver-rules=MAP erp.example.com 127.0.0.1:8443'])
        self.context, self.page = self.browser.new_context(ignore_https_errors=True, viewport={'width': 1400, 'height': 900}), None
        self.context.add_init_script(THROWN)

    def sign_in(self, user):
        if self.page:
            self.page.close()
        self.page = page = self.context.new_page()
        self.listen()
        page.goto(DESK + '/signed-out')
        status = page.evaluate(SIGN_IN, [user, WORD])
        if status != 200:
            raise SystemExit(f'STOPPED: the sign-in answered {status}')
        page.goto(DESK + '/')
        try:
            page.wait_for_selector('#ph-top', timeout=60000)
        except Error:
            self.shot('no-desk')
            raise SystemExit(f'STOPPED: no Desk at {page.url}') from None

    def listen(self):
        self.sent = []
        self.page.on('response', lambda answer: self.sent.append(answer) if kept(answer) else None)
        self.page.on('pageerror', lambda e: self.wrong.append(str(e)[:300]))
        self.page.on('console', lambda said: self.wrong.append(said.text) if said.text.startswith('trial-thrown ') else None)

    def shell(self):
        """The business system in the Desk, whatever it shows."""
        for _ in range(600):
            for frame in self.page.frames:
                try:
                    if '/desk' in frame.url and frame.evaluate("() => !!window.__formCopy && frappe.get_route()?.[0] === 'List' && !frappe.request.ajax_count"):
                        return frame
                except Error:
                    pass
            self.page.wait_for_timeout(100)
        raise SystemExit('STOPPED: the business system did not come')

    def shot(self, name):
        self.page.screenshot(path=SHOTS / f'{name}.png')

    def pages(self):
        out = []
        for frame in self.page.frames:
            try:
                if '/desk' in frame.url and frame.evaluate('() => !!(window.cur_frm && cur_frm.doc && !cur_frm.cscript.is_onload && window.__formCopy)'):
                    out.append(frame)
            except Error:
                pass
        return out

    def form(self, script, value=None):
        """The page of the business system in the Desk, once this holds in it."""
        for _ in range(600):
            for frame in self.pages():
                try:
                    if frame.evaluate(script, value):
                        return frame
                except Error:
                    pass
            self.page.wait_for_timeout(100)
        self.shot('no-form')
        raise SystemExit(f'STOPPED: no such form: {[f.url for f in self.page.frames]} {self.wrong}')

    def erp(self, path):
        self.page.evaluate("path => document.dispatchEvent(new CustomEvent('ph:open', { cancelable: true, detail: { app: 'erp', path } }))", path)

    def frame_of(self, name):
        return self.form('name => cur_frm.docname === name', name)

    def new_order(self, other_than=''):
        if other_than:      # the address of a new order goes back to one that is open and not saved: a second one is made as the list's button does
            self.frame_of(other_than).evaluate("() => { const d = frappe.model.get_new_doc('Purchase Order'); frappe.set_route('Form', 'Purchase Order', d.name); }")
        else:
            self.erp('/desk/purchase-order/new')
        frame = self.form("other => cur_frm.doctype === 'Purchase Order' && cur_frm.doc.__islocal && cur_frm.docname !== other", other_than)
        self.page.wait_for_timeout(1500)
        return frame

    def touch(self, frame):
        frame.locator('[data-fieldname="supplier"] input:visible, [data-fieldname="supplier"] .control-value:visible').first.click()
        self.page.wait_for_timeout(300)

    def copy_goes(self, frame):
        """Waits until the server has the form as it stands now, and answers that call. The page may have sent it before anybody waits."""
        now = frame.evaluate("""() => { const d = cur_frm.doc; return [d.name, d.trial_note || '', d.schedule_date || '', d.trial_file || '', d.grand_total || 0, (d.items || []).map(r => r.qty)]; }""")
        self.page.keyboard.press('Shift')       # the person is at the keyboard
        for _ in range(300):
            for answer in reversed(self.sent):
                sent = json.loads(answer.request.post_data)
                values, rows = sent['content']['values'], sent['content']['rows'].get('items', [])
                if now == [sent['form'], values.get('trial_note') or '', values.get('schedule_date') or '', values.get('trial_file') or '', values.get('grand_total') or 0, [row['values'].get('qty') for row in rows]]:
                    return answer
            self.page.wait_for_timeout(300)
        self.shot('no-copy')
        raise SystemExit(f'STOPPED: no copy of {now}; {len(self.sent)} were sent')

    def type_order(self, frame):
        self.touch(frame)
        frame.evaluate(FILL, self.tax)
        self.page.wait_for_timeout(1500)
        answer = self.copy_goes(frame).json()['message']
        check('the page sends the copy by itself', answer == {'kept': True}, answer)
        return frame.evaluate(SEEN)

    def ended(self, user=A):
        ends(user)
        self.page.wait_for_url('**/signed-out*', timeout=30000)
        self.page.wait_for_timeout(1000)

    def asked(self, seconds=9):
        try:
            self.page.locator('#ph-notice', has_text='not saved').wait_for(timeout=seconds * 1000)
            return self.page.locator('#ph-notice-text').inner_text()
        except Error:
            return None

    def press(self, label):
        self.page.locator('#ph-notice-acts button', has_text=label).click()

    def again(self, name):
        """The question, Open, and the form as it stands then."""
        check('asked', self.asked(20) == QUESTION)
        self.press('Open')
        frame = self.form(SHOWN, name)
        self.page.wait_for_timeout(3000)
        return frame


def same(one, two):
    differ = [(k, one[k], two[k]) for k in ('values', 'items', 'taxes', 'name') if one[k] != two[k]]
    return not differ, differ


def note(me):
    """What the Desk says about an Open that did not work, read and put away."""
    try:
        me.page.locator('#ph-notice', has_text='open').filter(has_not_text='not saved').wait_for(timeout=60000)
        text = me.page.locator('#ph-notice-text').inner_text()
        me.press('OK')
        return text
    except Error:
        return None


def until(me, good, seconds=60):
    for _ in range(seconds):
        if good():
            return True
        me.page.wait_for_timeout(1000)      # not a plain sleep: a call the trial holds back (answer_lost) goes on only while the page is waited for
    return False


def lose_and_come_back(me):
    print('Type, lose it, come back', flush=True)
    me.sign_in(A)
    check('nothing was lost yet: nobody is asked', me.asked(6) is None)
    before = me.type_order(me.new_order())
    print('   ', json.dumps(before['values']), json.dumps(before['items'])[:700], flush=True)
    items, values = before['items'], before['values']
    print('    the tax:', json.dumps(me.frame_of(before['name']).evaluate('window.trial_tax')), flush=True)
    check('there is a price rule, a price of their own, a discount and a tax in it',
          items[0]['rate'] == 90 and items[1]['rate'] == 37 and values['total_taxes_and_charges'] and values['discount_amount'], before)
    me.shot('typed')
    # Prices change meanwhile: a form filled anew by its own scripts would show them.
    prices(2)
    price_rule(50)
    me.ended()
    check('nothing is stored as an order', orders() == 0, orders())

    print('Somebody else on the same computer', flush=True)
    me.sign_in(B)
    check('is asked nothing', me.asked() is None)
    left = me.page.evaluate('() => JSON.stringify([Object.entries(localStorage), Object.entries(sessionStorage)])')
    check('nothing of it lies in the browser', 'half typed' not in left and 'new-purchase-order' not in left, left[:400])
    check('the copy is still there for the person', copies() == 1, copies())
    me.ended(B)

    print('The person again', flush=True)
    me.sign_in(A)
    text = me.asked(20)
    check('the agreed question', text == QUESTION, text)
    labels = me.page.locator('#ph-notice-acts button').all_inner_texts()
    check('with the agreed buttons', labels == ['Open', 'Delete'], labels)
    me.shot('asked')
    frame = me.again(before['name'])
    after = frame.evaluate(SEEN)
    me.shot('opened')
    check('the form as it was left: rows, prices, discount, taxes and sums', *same(before, after))
    check('still unsaved', after['unsaved'] and after['local'] and orders() == 0, after)
    check('one copy, its own again', copies() == 1, copies())
    price_rule(10)      # ERPNext reads its price rules again at every save; what that does to a form that was never lost: price_rule_at_a_save
    frame.evaluate('() => { cur_frm.save(); }')
    me.form(STORED)
    stored = site('out = frappe.db.sql("select name, net_total, grand_total, docstatus from `tabPurchase Order`", as_dict=True)')
    check('saved once, with the same sums', len(stored) == 1 and abs(stored[0]['grand_total'] - values['grand_total']) < 0.01 and stored[0]['docstatus'] == 0, (stored, values))
    check('the copy is gone', until(me, lambda: copies() == 0, 10), copies())
    return stored[0]['name']


def prices(times):
    """Every price as the site was made with, times this."""
    if not PRICES:
        PRICES.update(site('out = dict(frappe.get_all("Item Price", fields=["name", "price_list_rate"], as_list=True))'))
    site(f'for name, rate in {PRICES!r}.items():\n    frappe.db.set_value("Item Price", name, "price_list_rate", rate * {times})\nout = 1')


def price_rule(percent):
    site(f'frappe.db.set_value("Pricing Rule", {{"title": "Cement ten percent"}}, "discount_percentage", {percent})\nfrappe.clear_cache()\nout = 1')


def price_rule_at_a_save(me):
    print('A price rule that changes before the save: a form that was never lost, and one that was', flush=True)
    prices(1)       # and the rule: whatever a part before left, also one that stopped half way
    price_rule(10)
    sums = []
    for lost in (False, True):
        frame = me.new_order()
        was = me.type_order(frame)
        price_rule(50)
        if lost:
            me.ended()
            me.sign_in(A)
            frame = me.again(was['name'])
        frame.evaluate('() => { cur_frm.save(); }')
        frame = me.form(STORED)
        sums.append((was['values']['grand_total'], site(f'out = frappe.db.get_value("Purchase Order", {frame.evaluate("() => cur_frm.docname")!r}, "grand_total")')))
        price_rule(10)
    print('    typed, saved:', sums, flush=True)
    check('ERPNext treats both the same', sums[0] == sums[1], sums)


def saved_orders(me, name):
    print('A saved order that is changed: a field without a right keeps its value', flush=True)
    site(f'frappe.db.set_value("Purchase Order", {name!r}, "trial_hidden", "of the office", update_modified=False)\n'
         f'frappe.db.sql("update `tabPurchase Order Item` set trial_row_hidden=\'of the row\' where parent=%s", ({name!r},))\nout = 1')

    def change_and_lose(note):
        me.erp(f'/desk/purchase-order/{name}')
        frame = me.form('name => cur_frm.docname === name', name)
        me.page.wait_for_timeout(1500)
        me.touch(frame)
        frame.evaluate(CHANGE, note)
        me.copy_goes(frame)
        was = frame.evaluate(SEEN)
        me.ended()
        me.sign_in(A)
        return was

    was = change_and_lose('changed once')
    # Something the person did not touch changes meanwhile, without a new time of change.
    site(f'frappe.db.set_value("Purchase Order", {name!r}, "terms", "terms of the office", update_modified=False)\n'
         f'frappe.db.sql("update `tabPurchase Order Item` set description=\'words of the office\' where parent=%s", ({name!r},))\nout = 1')
    frame = me.again(name)
    check('the changes are back', *same(was, frame.evaluate(SEEN)))
    frame.evaluate('() => { cur_frm.save(); }')
    me.form(STORED)
    row = site(f'out = frappe.db.sql("select trial_note, trial_hidden, (select group_concat(trial_row_hidden) from `tabPurchase Order Item` i where i.parent=p.name) as in_rows '
               f'from `tabPurchase Order` p where name=%s", ({name!r},), as_dict=True)[0]')
    check('saved, and what the person may not see is as it was', row == {'trial_note': 'changed once', 'trial_hidden': 'of the office', 'in_rows': 'of the row,of the row'}, row)

    row = site(f'out = frappe.db.sql("select p.terms, i.idx, i.qty, i.description from `tabPurchase Order` p, `tabPurchase Order Item` i where i.parent=p.name and p.name=%s order by i.idx", ({name!r},))')
    check('what somebody else changed there stays, in the row the person changed too', [each[0] for each in row] == ['terms of the office'] * 2 and [each[3] for each in row] == ['words of the office'] * 2
          and [each[2] for each in row] == [3, 6], row)

    print('A saved order somebody else changed meanwhile', flush=True)
    change_and_lose('changed twice')
    me.again(name)      # opened, and left by itself: still there the next time, and still only what the person changed
    me.ended()
    me.sign_in(A)
    site(f'doc = frappe.get_doc("Purchase Order", {name!r})\ndoc.trial_note = "by the office"\ndoc.save(ignore_permissions=True)\nout = 1')
    frame = me.again(name)
    frame.evaluate('() => { cur_frm.save().catch(() => {}); }')
    try:
        frame.locator('.modal-dialog:visible', has_text='modified after you have opened it').first.wait_for(timeout=30000)
        told = True
    except Error:
        told = False
    me.shot('changed-by-somebody')
    stored = site(f'out = frappe.db.get_value("Purchase Order", {name!r}, "trial_note")')
    check("Frappe's own message comes and nothing is written over", told and stored == 'by the office', (told, stored))
    me.ended()
    me.sign_in(A)
    check('asked', me.asked(20) == QUESTION)
    me.press('Delete')
    check('Delete deletes it and nothing is asked any more', until(me, lambda: copies() == 0, 10) and me.asked(3) is None, copies())

    print('The network stands still while a form opens', flush=True)
    was = change_and_lose('changed in a bad hour')
    me.erp('/desk/purchase-order')
    frame = me.shell()
    check('asked', me.asked(20) == QUESTION)
    held = []
    calls = re.compile(r'/api/method/(?!erpnext_drive_integrations)')
    me.page.route(calls, held.append)
    began = time.monotonic()
    me.press('Open')
    me.page.wait_for_timeout(5000)
    check('the document is waited for, the keys are held', bool(held) and not frame.evaluate(KEY) and frame.evaluate(FROZEN), len(held))
    text, took = note(me), time.monotonic() - began
    check(f'after {took:.0f} seconds it says so', text == 'It did not open. Try again later.' and took < 50, text)
    check('screen and keys are free, the copy is kept', frame.evaluate(KEY) and not frame.evaluate(FROZEN) and copies() == 1, copies())
    me.page.unroute(calls)
    for each in held:
        try:
            each.continue_()
        except Error:
            pass
    me.ended()
    me.sign_in(A)

    print('The first copy after an Open does not arrive', flush=True)
    lost, stopped = keys(), []

    def stop(route):
        stopped.append(1)
        route.abort()
    me.page.route(KEEP, stop)
    frame = me.again(name)
    check('opened as it was left', *same(was, frame.evaluate(SEEN)))
    check('its copy did not arrive', until(me, lambda: stopped, 20))
    check('the old one is still there, and nobody is asked about it', keys() == lost and me.asked(5) is None, (lost, keys()))
    me.page.unroute(KEEP)
    check('the next one arrives, and the old one is gone', until(me, lambda: len(keys()) == 1 and keys() != lost, 60), (lost, keys()))
    me.ended()
    me.sign_in(A)
    me.page.route(KEEP, stop)
    frame = me.again(name)
    frame.evaluate('() => { cur_frm.save(); }')
    me.form(STORED)
    check('saved before any copy arrived: the old one is gone', until(me, lambda: copies() == 0, 10), copies())
    me.ended()
    me.sign_in(A)
    check('and nobody is asked', me.asked() is None)


def answer_lost(me):
    print('The save arrived, its answer did not', flush=True)
    frame, count = me.new_order(), orders()
    me.type_order(frame)

    answers = []

    def swallow(route):
        try:
            answers.append(route.fetch(url='http://127.0.0.1:8000/api/method/frappe.desk.form.save.savedocs').status)
        finally:
            route.abort()
    me.page.route(SAVE, swallow)
    frame.evaluate('() => { cur_frm.save().catch(() => {}); }')
    check('the order is stored', until(me, lambda: orders() == count + 1) and answers == [200], (count, orders(), answers))
    check('the page does not know it: its form is still unsaved', frame.evaluate('() => !!cur_frm.doc.__islocal'))
    me.ended()
    me.sign_in(A)
    check('nobody is asked about an order that is there', me.asked() is None and copies() == 0, copies())
    check('and it is there once', orders() == count + 1, (count, orders()))


def file_in_a_field(me):
    print('A file in a field of a new form', flush=True)
    frame = me.new_order()
    me.touch(frame)
    link = frame.evaluate(UPLOAD)
    was = me.type_order(frame)
    me.ended()
    me.sign_in(A)
    frame = me.again(was['name'])
    frame.evaluate('() => { cur_frm.save(); }')
    me.form(STORED)
    joined = site(f'out = frappe.db.sql("select f.attached_to_name, p.name from `tabFile` f, `tabPurchase Order` p where f.file_url=%s and p.trial_file=f.file_url", ({link!r},))')
    check('the file belongs to the saved order', len(joined) == 1 and joined[0][0] == joined[0][1], joined)


def given_up(me):
    print('Given up by choice', flush=True)
    me.type_order(me.new_order())
    me.page.locator('#ph-user').click()
    me.page.locator('#ph-signout').click()
    me.page.locator('#ph-leave').wait_for(timeout=15000)
    check('the Desk asks before the sign-out', 'unsaved work' in me.page.locator('#ph-leave-text').inner_text())
    me.page.locator('#ph-leave button[value="leave"]').click()
    check('the copy is gone', until(me, lambda: copies() == 0, 15), copies())
    me.page.wait_for_timeout(4000)
    ends(A)
    me.sign_in(A)
    check('and nobody is asked', me.asked() is None)


def the_page_goes(me):
    print('The page goes and nobody gave anything up', flush=True)
    left = '''() => addEventListener('pagehide', () => navigator.sendBeacon('/trial-left', 'x'))'''
    was = me.type_order(me.new_order())
    me.page.evaluate(left)
    before = len(gone)
    me.page.close()
    me.page = me.context.new_page()     # the sign-in is still good
    check('the page had its orderly end', until(me, lambda: len(gone) > before, 10), len(gone))
    check('the copy is kept', copies() == 1, copies())
    me.page.goto(DESK + '/')
    me.listen()
    frame = me.again(was['name'])
    check('and opens under the same sign-in', *same(was, frame.evaluate(SEEN)))
    me.page.evaluate(left)
    before = len(gone)
    me.copy_goes(frame)
    me.browser.new_browser_cdp_session().send('Browser.close')      # as when the computer or the client ends the browser
    for _ in range(100):
        if not me.browser.is_connected():
            break
        threading.Event().wait(0.1)
    print('    the browser ended; its page said goodbye:', len(gone) > before, flush=True)
    me.start()
    # The next sign-in ends the older one, as our own sign-in does with an older computer.
    site(f'frappe.db.set_value("User", {A!r}, "simultaneous_sessions", 1)\nfrappe.db.set_single_value("System Settings", "deny_multiple_sessions", 1)\nfrappe.clear_cache()\nout = 1')
    check('a browser that is ended in order keeps it too', copies() == 1, copies())
    me.sign_in(A)
    frame = me.again(was['name'])
    check('and the form is there again', *same(was, frame.evaluate(SEEN)))
    me.page.on('dialog', lambda d: d.accept())
    me.page.reload()
    me.page.wait_for_selector('#ph-top')
    check('a reload the browser asked about: kept, and asked about once more', me.asked(20) == QUESTION and copies() == 1, copies())
    me.press('Delete')
    check('until the person deletes it', until(me, lambda: copies() == 0, 10), copies())


def it_does_not_open(me):
    print('An Open that is slow, one that cannot be right, and one that is too late', flush=True)
    was = me.type_order(me.new_order())
    me.ended()
    me.sign_in(A)
    me.erp('/desk/purchase-order')
    frame = me.shell()
    # A price still on its way after more than 20 seconds, and then another one.
    frame.evaluate('''name => { const t = setInterval(() => { const d = window.cur_frm?.docname === name && cur_frm.doc; if (!d) return; clearInterval(t); frappe.request.ajax_count++;
        setTimeout(() => { d.items[0].rate = 1; d.grand_total = 2; frappe.request.ajax_count--; const w = frappe.request.waiting_for_ajax; if (!frappe.request.ajax_count) { frappe.request.waiting_for_ajax = []; w.forEach(f => f()); } }, 23000); }, 20); }''', was['name'])
    frame = me.again(was['name'])
    check('a price that comes after 23 seconds changes nothing', *same(was, frame.evaluate(SEEN)))
    me.ended()
    me.sign_in(A)
    me.erp('/desk/purchase-order')
    frame = me.shell()
    frame.evaluate('''name => { setInterval(() => { const d = window.locals?.['Purchase Order']?.[name]; if (d?.items?.[0]) d.items[0].rate = Math.random() * 100; }, 40); }''', was['name'])
    check('asked', me.asked(20) == QUESTION)
    me.press('Open')
    text = note(me)
    check('a form that is not as it was left is not shown', text == 'It did not open. Try again later.', text)
    seen = frame.evaluate('''name => ({ route: frappe.get_route(), there: !!window.locals?.['Purchase Order']?.[name], frozen: !!document.querySelector('#freeze') })''', was['name'])
    check('it is off the screen and out of the page', seen['route'][0] != 'Form' and not seen['there'] and not seen['frozen'], seen)
    check('its copy is kept', copies() == 1 and me.asked(5) is None, copies())
    me.shot('did-not-open')
    me.ended()
    me.sign_in(A)
    check('asked again at the next sign-in', me.asked(20) == QUESTION)
    site('frappe.db.sql("delete from `tabUnsaved Form`")\nout = 1')
    me.press('Open')
    text = note(me)
    check('and when it is gone it says so', text == "It can't be opened any more.", text)


def one_refused(me):
    print('One copy the server does not take', flush=True)
    refused = []

    def refuse(route):
        refused.append(1)
        route.fulfill(status=413, body='too large')
    frame = me.new_order()
    me.page.route(KEEP, refuse, times=1)
    me.touch(frame)
    frame.evaluate(FILL, me.tax)
    me.page.keyboard.press('Shift')
    check('refused once', until(me, lambda: refused, 60))
    frame.evaluate("() => cur_frm.set_value('trial_note', 'typed after it')")
    check('the next one goes as before', me.copy_goes(frame).json()['message'] == {'kept': True})
    me.ended()
    site('frappe.db.sql("delete from `tabUnsaved Form`")\nout = 1')
    me.sign_in(A)


def two_and_large(me):
    print('Two at once, and an order with 300 lines', flush=True)
    first = me.type_order(me.new_order())
    frame = me.new_order(first['name'])
    me.type_order(frame)
    check('two copies', copies() == 2, copies())
    lines = frame.evaluate(MANY)
    me.touch(frame)
    answer = me.copy_goes(frame)
    took = answer.request.timing
    check(f'{lines} lines: {len(answer.request.post_data)} characters sent, {round(took["responseEnd"] - took["requestStart"])} ms until the answer', answer.json()['message'] == {'kept': True}, answer.text())
    speed = frame.evaluate('() => { const t = performance.now(); for (let i = 0; i < 5; i++) window.__formCopy.unsaved(); return (performance.now() - t) / 5; }')
    check(f'reading the forms once takes the page {round(speed)} ms', speed < 250, speed)
    print('    size, stored:', site('out = frappe.db.sql("select size, length(content) from `tabUnsaved Form` where content is not null")'), flush=True)
    me.ended()
    me.sign_in(A)
    check('asked', me.asked(20) == QUESTION)
    me.press('Delete')
    check('the newest went first', until(me, lambda: copies() == 1, 10), copies())
    frame = me.again(first['name'])
    check('then the older one', len(frame.evaluate(SEEN)['items']) == 2)


def stop(why):
    raise SystemExit('STOPPED: ' + why)


def main():
    if subprocess.run(['docker', 'exec', 'erp', 'test', '-e', '/bench/logs/server-part-ended'], capture_output=True).returncode:
        sys.exit('NOT RUN: the server part did not run to its end. What it left in the site would decide the results here.')
    serve()
    tax = site('out = frappe.get_all("Purchase Taxes and Charges Template", {"title": "Works tax"}, pluck="name")[0]')
    with sync_playwright() as play:
        me = Person(play, tax)
        try:
            name = []
            for part in (lambda me: name.append(lose_and_come_back(me)), lambda me: saved_orders(me, name[0] if name else stop('no saved order: the part before did not end')), price_rule_at_a_save, answer_lost, file_in_a_field, given_up,
                         the_page_goes, it_does_not_open, one_refused, two_and_large):
                try:
                    part(me)
                except (Exception, SystemExit) as error:  # noqa: BLE001 - the next part starts anew, so one run says as much as it can
                    check('the part runs to its end', False, error)
                    me.shot(f'stopped-{len(failed)}')
                    ends(A)
                    site('frappe.db.sql("delete from `tabUnsaved Form`")\nout = 1')
                    me.browser.close()
                    me.start()
                    me.sign_in(A)
        except (Error, SystemExit) as error:
            check('the trial runs to its end', False, error)
        finally:
            ours = [e for e in me.wrong if re.search('form-copy|__formCopy', e)]
            check('no error of ours in the pages', not ours, ours)
            check('every call of the pages was passed on', not unknown, sorted(unknown))
            print('    other errors in the pages:', sorted(set(me.wrong))[:8], flush=True)
            me.browser.close()
    print('BROWSER_FAILED: ' + '; '.join(failed) if failed else 'BROWSER_OK')
    sys.exit(bool(failed))


if __name__ == '__main__':
    main()
