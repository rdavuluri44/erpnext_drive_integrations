"""P417: the day closing of papers (day_closing/service.py), tried on the real Frappe and ERPNext with made-up people and papers.

Everything runs in the site as the person named, with the rights they have; the job runs with a made-up clock. Once the rule is taken out, so what is
refused above is known to be refused by it. Written with AI assistance (Claude)."""
from makers import SITE

LOOK = '''
import atexit, datetime, json, sys, traceback, frappe
frappe.init(site=SITE); frappe.connect()
from frappe.utils import add_days, nowdate
from erpnext_drive_integrations.day_closing import rules, service, setup
TODAY, began = nowdate(), str(frappe.utils.now())
company, results = frappe.get_all("Company", pluck="name")[0], []
def good(what, fine, seen=""):
    results.append([what, bool(fine), str(seen)[-600:]])
def stopped(kind, wrong, where):
    good("the trial went to its end", False, "".join(traceback.format_exception(kind, wrong, where))[-600:])
sys.excepthook = stopped
atexit.register(lambda: print("LOOK" + json.dumps(results)))     # a step that stops still shows what was seen before it
def make(**values):
    doc = frappe.get_doc(values); doc.insert(ignore_permissions=True); return doc
def day(back): return str(add_days(TODAY, -back))
def clock(at): service.now_datetime = lambda: datetime.datetime.fromisoformat(at)
def tries(act):
    """What the act answers, or the words it is refused with; a refused one leaves nothing behind."""
    frappe.db.savepoint("tries")
    try:
        return act()
    except Exception as wrong:
        frappe.db.rollback(save_point="tries"); frappe.clear_messages()
        return f"{type(wrong).__name__}: {wrong}"
def refused(answer): return isinstance(answer, str) and "more than 5 days ago" in answer
def done(answer): return not isinstance(answer, str)
trade = ["Accounts User", "Accounts Manager", "Purchase User", "Purchase Manager", "Sales User", "Stock User", "Stock Manager"]
make(doctype="Role", role_name="Papers Reader", desk_access=1)
people = dict(clerk=trade, reader=trade + ["Papers Reader"], narrow=trade + ["Papers Reader"], blind=["Employee", "Papers Reader"], start=trade + ["System Manager"])
P = {name: f"{name}.p@example.com" for name in people}
for name, roles in people.items():
    make(doctype="User", email=P[name], first_name=name, send_welcome_email=0, roles=[{"role": r} for r in roles])
def acting(name): frappe.set_user(P.get(name, name))
customer = "Makers Customer"
elsewhere = make(doctype="Customer", customer_name="Papers Customer", customer_type="Company", customer_group=frappe.db.get_value("Customer", customer, "customer_group"),
                 territory=frappe.db.get_value("Customer", customer, "territory")).name
make(doctype="User Permission", user=P["narrow"], allow="Customer", for_value=elsewhere, apply_to_all_doctypes=1)
supplier = make(doctype="Supplier", supplier_name="Papers Supplier", supplier_type="Company", supplier_group=frappe.get_all("Supplier Group", filters={"is_group": 0}, pluck="name")[0]).name
cash = frappe.get_all("Account", filters={"company": company, "account_type": "Cash", "is_group": 0}, pluck="name")[0]
debtors = frappe.db.get_value("Company", company, "default_receivable_account")
frappe.db.commit()
def pay(date, submit=False, **more):
    doc = frappe.get_doc(dict(doctype="Payment Entry", payment_type="Receive", company=company, party_type="Customer", party=customer, posting_date=date, paid_from=debtors, paid_to=cash,
                              paid_amount=100, received_amount=100, source_exchange_rate=1, target_exchange_rate=1, **more))
    doc.insert()
    if submit: doc.submit()
    return doc
def paper(kind, date, **more):
    who = {"customer": customer} if kind == "Sales Invoice" else {"supplier": supplier}
    return frappe.get_doc(dict(doctype=kind, company=company, posting_date=date, set_posting_time=1, currency="INR", items=[dict(item_code="Makers work", qty=1, rate=100)], **who, **more)).insert()
def old(doc, back, **more):
    """As a paper from before the update: its day is long ago, and nothing of ours has looked at it."""
    frappe.db.set_value(doc.doctype, doc.name, {"posting_date": day(back), **more}, update_modified=False)
    return frappe.get_doc(doc.doctype, doc.name)
def mark(doc, field=rules.LATE): return frappe.db.get_value(doc.doctype, doc.name, field)

# Frappe takes 60 new accounts an hour; the checks after this one make some too.
def not_of_this_hour(): frappe.db.set_value("User", {"name": ["in", list(P.values())]}, "creation", frappe.utils.add_to_date(None, hours=-2), update_modified=False)
not_of_this_hour(); frappe.db.commit()

# ---------- the first entry ----------
acting("clerk")
clock(TODAY + " 11:59:59")
said = tries(lambda: pay(day(5)))
good("a payment of 5 days ago is taken, and marked late", done(said) and mark(said) == 1, said)
said = tries(lambda: pay(day(6)))
good("of 6 days ago: refused, with what to do", refused(said) and frappe.get_meta("Payment Entry").get_label("posting_date") + " is more than" in said and "Use today's date." in said, said)
for kind in ("Purchase Receipt", "Purchase Invoice", "Sales Invoice"):
    said = tries(lambda: paper(kind, day(6)))
    good(f"{kind} of 6 days ago: refused", refused(said), said)
    said = tries(lambda: paper(kind, day(4)))
    good(f"{kind} of 4 days ago: taken, and marked late", done(said) and mark(said) == 1, said)
fresh, before = pay(TODAY), pay(day(1))
good("of today, and of yesterday before noon: not late", mark(fresh) == 0 and mark(before) == 0, (mark(fresh), mark(before)))
clock(TODAY + " 12:00:00")
after = pay(day(1))
good("of yesterday at noon: late", mark(after) == 1, mark(after))
after.reload(); after.set(rules.LATE, 0); after.remarks = "x"; after.save()
good("the page cannot take the mark off", mark(after) == 1)
before.reload(); before.set(rules.LATE, 1); before.remarks = "x"; before.save()
good("and it does not come by a later save", mark(before) == 0)
said = tries(lambda: (fresh.reload(), fresh.update({"posting_date": day(9)}), fresh.save()))
good("the day of a draft cannot be moved back beyond the limit", refused(said), said)
said = tries(lambda: paper("Purchase Invoice", TODAY, bill_no="V-1", bill_date=day(25)))
good("a bill the vendor wrote 25 days ago, with the posting date of today: taken, not late", done(said) and mark(said) == 0 and str(mark(said, "bill_date")) == day(25), said)

# ---------- papers from before the update ----------
draft = old(pay(TODAY), 40)
draft.remarks = "still here"
said = tries(lambda: draft.save())
good("an old draft is saved as before", done(said), said)
said = tries(lambda: frappe.get_doc("Payment Entry", draft.name).submit())
good("submitting it is refused, with what to do", refused(said), said)
draft = frappe.get_doc("Payment Entry", draft.name); draft.posting_date = TODAY
said = tries(lambda: (draft.save(), draft.submit()))
good("with the posting date of today it is submitted", done(said) and mark(draft, "docstatus") == 1, said)
bill = old(paper("Purchase Invoice", TODAY, bill_no="V-2", bill_date=TODAY), 40, bill_date=day(41))
bill.set_posting_time = 0
said = tries(lambda: bill.submit())
good("an old bill gets the posting date of today, and the vendor's date stays", done(said) and [str(mark(bill, f)) for f in ("docstatus", "posting_date", "bill_date")] == ["1", TODAY, day(41)], said)
receipt = old(paper("Purchase Receipt", TODAY), 30)
said = tries(lambda: receipt.submit())
good("a receipt that waited 30 days for its inspection is submitted with its arrival", done(said) and str(mark(receipt, "posting_date")) == day(30), said)

# ---------- the system's own work, cancelling and correcting, the start of the books ----------
acting("Administrator")
past = pay(day(40), submit=True)
good("the system's own job: no limit and no mark", mark(past) == 0 and mark(past, "docstatus") == 1)
invoice = paper("Sales Invoice", day(40)); invoice.submit()
loose = pay(day(39), submit=True)
acting("clerk")
said = tries(lambda: frappe.get_doc(dict(doctype="Journal Entry", voucher_type="Journal Entry", company=company, posting_date=day(40), accounts=[
    dict(account=cash, debit_in_account_currency=5), dict(account=debtors, party_type="Customer", party=customer, credit_in_account_currency=5)])).insert())
good("a journal entry has no limit (month end, depreciation, deferred income, payroll)", done(said), said)
def reconcile():
    tool = frappe.get_doc("Payment Reconciliation")
    tool.update(dict(company=company, party_type="Customer", party=customer, receivable_payable_account=debtors))
    tool.get_unreconciled_entries()
    invoices = [row.as_dict() for row in tool.invoices if row.invoice_number == invoice.name]
    payments = [row.as_dict() for row in tool.payments if row.reference_name == loose.name]
    tool.allocate_entries(frappe._dict(invoices=invoices, payments=payments))
    tool.reconcile()
    return [row.reference_name for row in frappe.get_doc("Payment Entry", loose.name).references]
said = tries(reconcile)
good("an old payment is matched with an old invoice", said == [invoice.name], said)
def unreconcile():
    made = make(doctype="Unreconcile Payment", company=company, voucher_type="Payment Entry", voucher_no=loose.name, allocations=[
        dict(reference_doctype="Sales Invoice", reference_name=invoice.name, allocated_amount=100)])
    made.submit()
    return made
said = tries(unreconcile)
good("and taken apart again", done(said), said)
def give_back():
    from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return
    back = make_sales_return(invoice.name); back.insert(); back.submit(); return back
said = tries(give_back)
good("a return of an old invoice carries a day of its own and is taken", done(said) and str(said.posting_date) == TODAY, said)
past = frappe.get_doc("Payment Entry", past.name)
said = tries(lambda: past.cancel())
good("an old paper is cancelled, and marked as changed late", done(said) and mark(past, rules.CHANGED) == 1, said)
def corrected(back):
    copy = frappe.copy_doc(past); copy.update(dict(amended_from=past.name, docstatus=0, posting_date=day(back))); copy.insert(); return copy
said = tries(lambda: corrected(39))
good("a corrected copy with another old day is refused", refused(said), said)
copy = tries(lambda: corrected(40))
good("one that keeps its day is taken, and marked as changed late", done(copy) and mark(copy, rules.CHANGED) == 1 and mark(copy) == 0, copy)
def again():
    each = frappe.get_doc("Payment Entry", copy.name); each.remarks = "looked at again"; each.save()
said = tries(again)
good("saved a second time", done(said) and mark(copy, rules.CHANGED) == 1, said)
said = tries(lambda: frappe.get_doc("Payment Entry", copy.name).submit())
good("and submitted later, still marked", done(said) and mark(copy, "docstatus") == 1 and mark(copy, rules.CHANGED) == 1, said)
frappe.get_doc("Payment Entry", copy.name).cancel(); past = frappe.get_doc("Payment Entry", copy.name)
other = frappe.copy_doc(past); other.update(dict(amended_from=past.name, docstatus=0, party=elsewhere, posting_date=day(40)))
said = tries(lambda: other.insert())
good("a copy for another customer is a new paper, and refused", refused(said), said)
strange = pay(TODAY); strange.update({"amended_from": past.name, "posting_date": day(40)})
said = tries(lambda: strange.save())
good("a draft cannot name a cancelled paper later to get its day", refused(said), said)
sent = dict(is_consolidated=1, flags={"is_consolidated": True, "old_day_allowed": True})
said = [tries(lambda: paper("Sales Invoice", day(40), **sent)), tries(lambda: paper("Purchase Invoice", day(40), **sent)), tries(lambda: pay(day(40), **sent))]
good("nothing a request can send opens the limit", all(refused(s) for s in said), said)
waiting = paper("Purchase Receipt", TODAY)
waiting.posting_date = day(20)
said = tries(lambda: waiting.save())
good("a wrong arrival cannot be put back 20 days just so", refused(said), said)
waiting = frappe.get_doc("Purchase Receipt", waiting.name); waiting.set_posting_time = 1; waiting.posting_date = day(20); service.allow_old_day(waiting)
said = tries(lambda: waiting.save())
good("with the server's word for the role and the reason it can, and is marked", done(said) and str(mark(waiting, "posting_date")) == day(20) and mark(waiting, rules.CHANGED) == 1, said)
waiting = frappe.get_doc("Purchase Receipt", waiting.name); waiting.posting_date = day(25)
said = tries(lambda: waiting.save())
good("the word held for that save only", refused(said), said)
def with_goods(name, word):
    each = frappe.get_doc("Purchase Receipt", name); each.remarks = "goods"
    if word: service.count_as_new(each)
    each.save(); return each
service_first = old(paper("Purchase Receipt", TODAY), 20)
said = [tries(lambda: with_goods(service_first.name, False)), tries(lambda: with_goods(service_first.name, True))]
good("goods added later: the old day passes without the word and is refused with it", done(said[0]) and refused(said[1]), said)
frappe.get_doc("Purchase Receipt", service_first.name).submit(); frappe.get_doc("Purchase Receipt", service_first.name).cancel()
def copied(word):
    each = frappe.copy_doc(frappe.get_doc("Purchase Receipt", service_first.name))
    each.update(dict(amended_from=service_first.name, docstatus=0, set_posting_time=1, posting_date=day(20)))
    if word: service.count_as_new(each)
    return each.insert()
said = [tries(lambda: copied(True)), tries(lambda: copied(False))]
good("the same on a corrected copy", refused(said[0]) and done(said[1]), said)
early = pay(TODAY); early.posting_date = day(3); early.save()
good("a draft put back to an earlier day is late", mark(early) == 1, mark(early))
frappe.flags.in_import = True
said = tries(lambda: pay(day(60)))
good("an import by somebody else keeps the limit", refused(said), said)
acting("start")
said = tries(lambda: pay(day(60)))
good("an import by an administrator has none", done(said), said)
frappe.flags.in_import = False
said = tries(lambda: pay(day(60)))
good("an administrator who types keeps it", refused(said), said)
said = tries(lambda: paper("Sales Invoice", day(60), is_opening="Yes"))
good("an opening bill by an administrator has none", done(said), said)
acting("clerk")
said = tries(lambda: paper("Sales Invoice", day(60), is_opening="Yes"))
good("an opening bill by somebody else keeps it", refused(said), said)
kept, rules.too_old = rules.too_old, lambda *a: False
said = tries(lambda: pay(day(60)))
good("(broken) without the rule it would be taken", done(said), said)
rules.too_old = kept

# ---------- the list of the morning ----------
open_pay, gone_pay, done_pay = pay(TODAY), pay(TODAY), pay(TODAY)
open_sale, open_receipt, tomorrow = paper("Sales Invoice", TODAY), paper("Purchase Receipt", TODAY), pay(str(add_days(TODAY, 1)))
acting("Administrator")
ours = [open_pay.name, gone_pay.name, done_pay.name, open_sale.name, open_receipt.name, tomorrow.name]
next_day = str(add_days(TODAY, 1))
frappe.db.set_default(service.SINCE, day(1)); frappe.db.commit()
def state(): return {r.paper: r.state for r in frappe.get_all(rules.PAPER, filters={"paper": ["in", ours]}, fields=["paper", "state"])}
def job(at): clock(at); service.run()
def told(): return sorted({r.for_user for r in frappe.get_all("Notification Log", filters={"document_type": rules.PAPER}, fields=["for_user"])})
def sees(name):
    acting(name)
    return sorted(r.paper for r in frappe.get_list(rules.PAPER, fields=["paper"], filters={"paper": ["in", ours]}, limit=0))
job(next_day + " 08:59:00")
good("nothing of today before the morning hour", not state(), state())
job(next_day + " 09:29:00")
nights = [str(frappe.db.get_value("Shift Type", s, "end_time")) for s in frappe.get_all("Field Site", filters={"enabled": 1, "night_shift": ["is", "set"]}, pluck="night_shift")]
good("nothing at 9:29 while a site has a night shift that ended at 7:30: the phones have two hours", not state() and "7:30:00" in nights, (state(), nights))
job(next_day + " 09:30:00")
listed = state()
good("in the morning: what is not finished, the receipt as waiting, nothing of tomorrow",
     listed == {open_pay.name: "Open", gone_pay.name: "Open", done_pay.name: "Open", open_sale.name: "Open", open_receipt.name: "Waiting"}, listed)
job(next_day + " 09:45:00")
good("the next run lists nothing twice", frappe.db.count(rules.PAPER, {"paper": ["in", ours]}) == 5)
good("nothing from before the list was switched on", not frappe.db.exists(rules.PAPER, {"paper_date": ["<", day(1)]}))
good("nobody has decided who sees it: nobody is told", told() == [], told())
good("the page says so", set(frappe.get_all(rules.TYPE, pluck="seen")) == {"Nobody sees this list yet."}, frappe.get_all(rules.TYPE, pluck="seen"))
good("and the administrators are told", frappe.db.get_default(service.NOBODY_TOLD) == "1")
seen = [sees(n) for n in ("clerk", "reader", "blind", "start")]
good("nobody sees a row", seen == [[], [], [], []], seen)
acting("start")
for kind in ("Payment Entry", "Sales Invoice", "Purchase Receipt"):
    each = frappe.get_doc(rules.TYPE, kind); each.append("seen_by", {"role": "Papers Reader"}); each.save()
acting("Administrator"); frappe.db.commit()
good("the page names the role", frappe.db.get_value(rules.TYPE, "Payment Entry", "seen") == "Papers Reader")
# Two ways of Frappe's own: a person held to another company, and one who was given a single paper.
second = make(doctype="Company", company_name="Papers Other", abbr="PO", default_currency="INR", country="India")
P.update(held="held.p@example.com", given="given.p@example.com")
make(doctype="User", email=P["held"], first_name="held", send_welcome_email=0, roles=[{"role": r} for r in trade + ["Papers Reader"]])
make(doctype="User", email=P["given"], first_name="given", send_welcome_email=0, roles=[{"role": r} for r in ("Employee", "Papers Reader")])
make(doctype="User Permission", user=P["held"], allow="Company", for_value=second.name, apply_to_all_doctypes=1)
not_of_this_hour()
frappe.share.add("Payment Entry", open_pay.name, P["given"], read=1, flags={"ignore_share_permission": True})
frappe.db.commit()
seen = {n: sees(n) for n in P}
good("a person held to another company sees none of this one's", seen["held"] == [], seen["held"])
good("who was given one paper sees no other", set(seen["given"]) <= {open_pay.name}, seen["given"])
good("who has the role sees the papers they may open", seen["reader"] == sorted(set(ours) - {tomorrow.name}), seen["reader"])
good("who does not have it sees nothing, an administrator neither", seen["clerk"] == seen["start"] == [], seen)
good("the role alone opens nothing", seen["blind"] == [], seen["blind"])
good("who may open only the papers of another customer does not see this one's invoice", open_sale.name not in seen["narrow"], seen["narrow"])
acting("Administrator")
row = frappe.get_doc(rules.PAPER, {"paper": open_sale.name})
said = [bool(frappe.has_permission(rules.PAPER, "read", doc=row, user=P[n])) for n in ("reader", "clerk", "blind", "narrow")]
good("one row by itself: the same rule", said == [True, False, False, False], said)
acting("reader")
def changed(): each = frappe.get_doc(rules.PAPER, row.name); each.state = "Settled"; each.save()
said = [tries(changed), tries(lambda: frappe.get_doc(rules.PAPER, row.name).delete()),
        tries(lambda: frappe.get_doc(dict(doctype=rules.PAPER, kind="Payment Entry", paper=tomorrow.name)).insert())]
good("a reader changes, deletes and makes no row", all(isinstance(s, str) and "Permission" in s for s in said), said)
acting("clerk")
said = tries(lambda: frappe.delete_doc("Payment Entry", gone_pay.name))
good("a listed draft can be deleted", not frappe.db.exists("Payment Entry", gone_pay.name), said)
frappe.get_doc("Payment Entry", done_pay.name).submit()
acting("Administrator"); frappe.db.commit()
job(next_day + " 11:45:00")
listed = state()
good("finished and deleted ones settle by themselves", listed[gone_pay.name] == listed[done_pay.name] == "Settled" and listed[open_pay.name] == "Open", listed)
good("nobody is told again before noon", told() == [], told())
kept, service._readers = service._readers, lambda: 1 / 0
job(next_day + " 12:00:00")
good("a noon that fails is not noted as told", told() == [] and not frappe.db.get_value(rules.PAPER, {"paper": open_pay.name}, "told_at"), told())
service._readers = kept
frappe.db.delete("Error Log", {"method": service.FAILED})
job(next_day + " 12:05:00")
words = frappe.get_all("Notification Log", filters={"document_type": rules.PAPER, "for_user": P["reader"]}, pluck="subject")
good("at noon the readers are told once, with a number and no name", len(words) == 1 and "still not finished" in words[0], words)
good("and nobody else", not {P["clerk"], P["blind"], P["start"]} & set(told()), told())
job(next_day + " 12:15:00")
good("not a second time", frappe.db.count("Notification Log", {"document_type": rules.PAPER, "for_user": P["reader"]}) == 1)
frappe.db.set_value("Payment Entry", done_pay.name, "docstatus", 0, update_modified=False); frappe.db.commit()
job(next_day + " 12:30:00")
good("one that is open again is listed again", state()[done_pay.name] == "Open", state())
frappe.db.set_value("Payment Entry", done_pay.name, "docstatus", 1, update_modified=False)

# ---------- a day off, the index, the update, the switch ----------
plan = frappe.get_all("Holiday List Assignment", filters={"assigned_to": company, "docstatus": 1}, pluck="holiday_list", order_by="from_date desc")[0]
free = frappe.get_doc(dict(doctype="Holiday", parent=plan, parenttype="Holiday List", parentfield="holidays", holiday_date=next_day, description="Off"))
free.name = "papers-off"; free.db_insert()
good("noon of the next day, also when that is a day off", service.is_late(TODAY, next_day + " 12:00:00", company))
frappe.db.set_single_value("Phone App Settings", "closing_next_working_day", "yes")
said = [service.is_late(TODAY, f"{at} 12:00:00", company) for at in (next_day, str(add_days(TODAY, 2)))]
good("only with that setting on, noon waits for the next working day", said == [False, True], said)
from erpnext_drive_integrations.thinclient_sessions import free_time
kept, free_time.dates = free_time.dates, lambda *a: 1 / 0
good("a holiday list that cannot be read counts as ordinary days and stops nothing", service.is_late(TODAY, next_day + " 12:00:00", company))
free_time.dates = kept
frappe.db.delete("Error Log", {"method": "Day closing: the holiday list could not be read"})
frappe.db.set_single_value("Phone App Settings", "closing_next_working_day", "no")
frappe.db.delete("Holiday", {"name": free.name})
found = frappe.db.sql("EXPLAIN SELECT name FROM `tabPayment Entry` WHERE docstatus = 0 AND posting_date BETWEEN %s AND %s", (day(1), TODAY), as_dict=True)
good("the payments of a day have an index", "posting_date_docstatus_index" in str(found[0].get("possible_keys")), found)
setup.install(); setup.install()
good("the step after an update can be run again and keeps the roles", frappe.db.get_value(rules.TYPE, "Payment Entry", "seen") == "Papers Reader")
frappe.db.set_single_value("Phone App Settings", "day_closing", "no")
count = frappe.db.count(rules.PAPER)
job(str(add_days(TODAY, 2)) + " 10:00:00")
good("switched off: nothing new, and the rows stay", frappe.db.count(rules.PAPER) == count and not frappe.db.get_default(service.SINCE))
frappe.db.set_single_value("Phone App Settings", "day_closing", "yes")
frappe.get_doc("User", P["start"]).remove_roles("System Manager")
errors = frappe.get_all("Error Log", filters={"creation": [">", began]}, fields=["method", "error"], limit=0)
good("the day closing wrote no error into the log", not [e for e in errors if "ay closing" in str(e.method) or "day_closing" in str(e.error)], [str(e.error)[-500:] for e in errors])
frappe.db.commit()
'''


def tried(check, in_site):
    for what, fine, seen in in_site(f'SITE = {SITE!r}' + LOOK):
        check(what, fine, seen)
