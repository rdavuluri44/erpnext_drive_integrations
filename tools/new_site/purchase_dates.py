"""P418: the four dates of a purchase, tried on the real Frappe, ERPNext and India Compliance with made-up papers: two steps at the gate, stock, inspection, rejected
material, due dates, and what was begun before the update. Run on a throwaway site that is set up: `python purchase_dates.py`. No web server is in it, so the
forms in a browser are NOT tried here. Each step is undone, except what the next ones stand on.
"""
import sys
import traceback

from makers import SITE

failed = []


def check(what, good, seen=''):
    print('ok  ' if good else 'BAD ', what, '' if good else str(seen)[-1800:], flush=True)
    if not good:
        failed.append(what)


def make(**values):
    return frappe.get_doc(values).insert(ignore_permissions=True)


def stopped(what, words, call):
    frappe.db.savepoint('stopped')
    try:
        answer = call()
        check(f'refused: {what}', False, f'it went through: {answer}')
    except Exception as error:   # noqa: BLE001
        check(f'refused: {what}', words in str(error), traceback.format_exc())
    frappe.db.rollback(save_point='stopped')
    frappe.clear_messages()


def fine(what, call):
    try:
        answer = call()
        check(what, True)
        return answer
    except Exception:   # noqa: BLE001
        check(what, False, traceback.format_exc())


def anew(doc):
    """As a form sends it. An object that was refused keeps the number it had, while the counter goes back: the next paper would get the same one."""
    return frappe.get_doc(doc.as_dict())


def over_rest(**values):
    """Frappe's own function behind POST /api/resource, with the text a program sends; only the web server is left out."""
    from frappe.api.v1 import create_doc
    kept, frappe.local.form_dict = frappe.local.form_dict, frappe._dict(data=frappe.as_json(values))
    try:
        return frappe.get_doc(values['doctype'], create_doc(values['doctype']).name)
    finally:
        frappe.local.form_dict = kept


def from_the_form(doc):
    """Frappe's own function behind the Save button."""
    from frappe.desk.form.save import savedocs
    savedocs(frappe.as_json(doc), 'Save')
    frappe.clear_messages()
    return frappe.get_doc(doc.doctype, doc.name)


def step(name, *values):
    """A step that breaks off is said, and the next ones are tried all the same."""
    try:
        return name(*values)
    except Exception:   # noqa: BLE001
        check(f'the step {name.__name__} to its end', False, traceback.format_exc())
        frappe.set_user('Administrator')


def set_up():
    global company, today, yard, good, bad, far, order
    company, today = frappe.get_all('Company', pluck='name')[0], frappe.utils.getdate()
    frappe.db.set_single_value('GST Settings', 'validate_hsn_code', 0)
    for day in (ago(60), ago(-60)):     # whatever day it is: the papers below may reach into the year before or after
        if not frappe.db.exists('Fiscal Year', {'year_start_date': ['<=', day], 'year_end_date': ['>=', day]}):
            year = day.year - (day.month < 4)
            make(doctype='Fiscal Year', year=f'Gate {year}', year_start_date=f'{year}-04-01', year_end_date=f'{year + 1}-03-31')
    top = frappe.db.get_value('Warehouse', {'company': company, 'is_group': 1, 'parent_warehouse': ['in', ['', None]]})
    yard = make(doctype='Warehouse', warehouse_name='Gate yard', company=company, parent_warehouse=top, is_group=1).name
    good = make(doctype='Warehouse', warehouse_name='Gate stock', company=company, parent_warehouse=yard).name
    bad = make(doctype='Warehouse', warehouse_name='Gate rejected', company=company, parent_warehouse=yard, is_rejected_warehouse=1).name
    far = make(doctype='Warehouse', warehouse_name='Small shop', company=company, parent_warehouse=top, no_gate=1, no_weighbridge=1).name
    group, suppliers = frappe.get_all('Item Group', filters={'is_group': 0}, pluck='name')[0], frappe.get_all('Supplier Group', filters={'is_group': 0}, pluck='name')[0]
    for code, unit, more in (('Gate steel', 'Kg', {'inspection_required_before_purchase': 1}), ('Gate bolt', 'Nos', {}), ('Gate repair', 'Nos', {'is_stock_item': 0})):
        make(doctype='Item', item_code=code, item_group=group, stock_uom=unit, **{'is_stock_item': 1, **more})
    terms = {name: make(doctype='Payment Terms Template', template_name=name, counts_from=counts, terms=[
        {'invoice_portion': 50, 'due_date_based_on': 'Day(s) after invoice date', 'credit_days': days} for days in (10, 30)]).name
        for name, counts in (('Gate 10 and 30', 'Arrival date'), ('Gate from paper', 'Document date'))}
    for name, each in (('Gate Mill', terms['Gate 10 and 30']), ('Gate Cash', None), ('Gate Paper', terms['Gate from paper'])):
        make(doctype='Supplier', supplier_name=name, supplier_group=suppliers, payment_terms=each)
    order = make(doctype='Purchase Order', supplier='Gate Mill', company=company, transaction_date=ago(25), schedule_date=today, items=[
        {'item_code': 'Gate steel', 'qty': 100, 'rate': 50, 'warehouse': good, 'schedule_date': today}, {'item_code': 'Gate bolt', 'qty': 10, 'rate': 5, 'warehouse': good, 'schedule_date': today}])
    order.submit()


def ago(days):
    return frappe.utils.add_days(frappe.utils.getdate(), -days)


def stock(item, warehouse):
    return frappe.db.get_value('Bin', {'item_code': item, 'warehouse': warehouse}, 'actual_qty') or 0


def receipt(arrived, items=(('Gate bolt', 10),), supplier='Gate Cash', warehouse=None, **more):
    return frappe.get_doc({'doctype': 'Purchase Receipt', 'supplier': supplier, 'company': company, 'posting_date': ago(arrived), 'gate_pass_no': 'G-1', 'gate_gross_weight': 3000,
                           'gate_tare_weight': 2000, 'items': [{'item_code': code, 'qty': qty, 'received_qty': qty, 'rate': 50, 'warehouse': warehouse or good} for code, qty in items], **more})


def inspected(doc, row, status):
    return make(doctype='Quality Inspection', inspection_type='Incoming', reference_type=doc.doctype, reference_name=doc.name, item_code=row.item_code, child_row_reference=row.name,
                sample_size=1, inspected_by='Administrator', manual_inspection=1, status=status, report_date=today).submit()


def two_steps():
    from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt
    doc = make_purchase_receipt(order.name)
    doc.posting_date = ago(20)
    stopped('no gate pass', 'Enter the gate pass.', lambda: anew(doc).insert())
    doc.gate_pass_no = 'G-7'
    stopped('no weight for what is bought by weight', 'Enter the weight.', lambda: anew(doc).insert())
    doc.update({'gate_gross_weight': 3100, 'gate_tare_weight': 3000, 'purchase_document_date': ago(24), 'supplier_delivery_note': 'V-1'})
    stopped('straight into stock', 'Save it at the gate first.', lambda: frappe.copy_doc(doc).submit())
    fine('an order becomes an arrival', doc.insert)
    doc.reload()
    check('it waits, dated on its arrival', (doc.purchase_stage, doc.docstatus, doc.posting_date, doc.gate_net_weight) == ('Waiting for inspection', 0, ago(20), 100), doc.as_dict())
    check('... and is no stock', stock('Gate steel', good) == 0 and not frappe.db.exists('Stock Ledger Entry', {'voucher_no': doc.name}))
    stopped('issued while it waits', 'needed in', lambda: make(doctype='Stock Entry', stock_entry_type='Material Issue', company=company, items=[
        {'item_code': 'Gate steel', 'qty': 1, 's_warehouse': good}]).submit())
    stopped('submitted without its inspection', 'Quality Inspection is required', doc.submit)
    doc.reload()
    doc.posting_date = ago(19)
    stopped('another arrival', "What was entered at the gate can't be changed.", doc.save)
    doc.reload()
    fine('the inspection', lambda: inspected(doc, doc.items[0], 'Accepted'))
    doc.reload()
    doc.items[0].update({'qty': 90, 'rejected_qty': 10, 'rejected_warehouse': bad})
    fine('accepted twenty days after the arrival', doc.submit)
    doc.reload()
    check('partly accepted', (doc.purchase_stage, doc.posting_date, doc.accepted_by) == ('Partly accepted', ago(20), 'Administrator') and doc.accepted_on, doc.as_dict())
    check('90 are stock, 10 are apart', (stock('Gate steel', good), stock('Gate steel', bad)) == (90, 10), (stock('Gate steel', good), stock('Gate steel', bad)))
    return doc


def all_rejected():
    doc = receipt(3, (('Gate steel', 8),)).insert()
    inspected(doc, doc.items[0], 'Rejected')
    doc.reload()
    stopped('a rejected inspection, and the goods accepted', 'was rejected', doc.submit)
    doc.reload()
    doc.items[0].update({'qty': 0, 'rejected_qty': 8, 'rejected_warehouse': bad})
    fine('a load that is rejected completely can be booked apart', doc.submit)
    check('... and is apart', doc.purchase_stage == 'Rejected' and stock('Gate steel', bad) == 18, (doc.purchase_stage, stock('Gate steel', bad)))
    from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_return_against_rejected_warehouse as back
    sent = fine('it goes back to the vendor', lambda: back(doc.name).insert().submit())
    check('... without a stage', sent and not sent.purchase_stage and stock('Gate steel', bad) == 10, stock('Gate steel', bad))


def the_bill(doc):
    from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_invoice
    check('ERPNext as it comes bills the rejected part too', make_purchase_invoice(doc.name).items[0].qty == 100)
    frappe.db.set_single_value('Buying Settings', 'bill_for_rejected_quantity_in_purchase_invoice', 0)
    bill = make_purchase_invoice(doc.name)
    bill.update({'bill_no': 'V-1', 'bill_date': ago(24), 'due_date': ago(24)})
    for row in bill.payment_schedule:
        row.due_date = ago(24) if row.idx == 1 else ago(23)
    fine('the bill', bill.insert)
    bill.reload()
    dates = [row.due_date for row in bill.payment_schedule]
    check('due 10 and 30 days after the arrival', dates == [ago(10), ago(-10)] and bill.due_date == ago(-10), (dates, bill.due_date))
    check('the vendor\'s date stays', (bill.bill_date, bill.arrival_date) == (ago(24), ago(20)), (bill.bill_date, bill.arrival_date))
    check('... with that setting off only the accepted part', bill.items[0].qty == 90, bill.items[0].qty)
    fine('the bill is submitted', bill.submit)
    bill.reload()
    check('... and the books have both days', frappe.db.exists('GL Entry', {'voucher_no': bill.name, 'due_date': ago(-10)}) and bill.bill_date == ago(24))
    fine('it is cancelled', bill.cancel)
    again = frappe.copy_doc(bill)
    again.amended_from = bill.name
    fine('... and its corrected copy counts the same', again.insert)
    check('... from the arrival', again.due_date == ago(-10), again.due_date)


def other_bills():
    from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_invoice
    first, second = (receipt(days).insert() for days in (9, 4))
    first.submit(), second.submit()
    cash = make_purchase_invoice(second.name, make_purchase_invoice(first.name))
    cash.update({'bill_no': 'V-2', 'bill_date': ago(12)})
    fine('one bill for two deliveries', cash.insert)
    check('the last arrival counts, without terms too', (str(cash.arrival_date), str(cash.due_date)) == (str(ago(4)), str(ago(4))), (cash.arrival_date, cash.due_date))
    cash.reload()
    cash.due_date_agreed, cash.due_date, cash.payment_schedule[0].due_date = 1, ago(-45), ago(-45)
    fine('agreed otherwise, later', cash.save)
    cash.reload()
    fine('... saved again', cash.save)
    check('... stays as typed', cash.due_date == ago(-45), cash.due_date)
    cash.due_date = cash.payment_schedule[0].due_date = ago(11)
    fine('agreed otherwise, before the arrival', cash.save)
    check('... stays too', str(cash.due_date) == str(ago(11)), cash.due_date)
    paper = receipt(9, supplier='Gate Paper').insert().submit()
    bill = make_purchase_invoice(paper.name)
    bill.update({'bill_no': 'V-3', 'bill_date': ago(12), 'due_date': None, 'payment_schedule': []})
    fine('terms that count from the document, without instalments', bill.insert)
    check('... do', str(bill.due_date) == str(ago(-18)), bill.due_date)
    mill = receipt(9, supplier='Gate Mill').insert().submit()
    bill = make_purchase_invoice(mill.name)
    bill.update({'bill_no': 'V-9', 'bill_date': ago(12), 'due_date': None, 'payment_schedule': []})
    fine('two terms from the arrival, without instalments', bill.insert)
    check('... due with the last one, not with the sum of both', str(bill.due_date) == str(ago(-21)), bill.due_date)
    service = frappe.get_doc({'doctype': 'Purchase Invoice', 'supplier': 'Gate Mill', 'company': company, 'bill_no': 'V-4', 'bill_date': ago(12), 'payment_terms_template': 'Gate 10 and 30',
                              'items': [{'item_code': 'Gate repair', 'qty': 1, 'rate': 100}]})
    fine('a service', service.insert)
    check('... counts from the vendor\'s date as before', str(service.due_date) == str(ago(-18)) and not service.arrival_date, service.due_date)
    # Every day that is sent in is text, and ERPNext works some of them out as dates.
    mixed = make(doctype='Payment Terms Template', template_name='Gate mixed', terms=[
        {'invoice_portion': 50, 'due_date_based_on': 'Day(s) after invoice date', 'credit_days': 10},
        {'invoice_portion': 50, 'due_date_based_on': 'Day(s) after the end of the invoice month', 'credit_days': 15}]).name
    sent = fine('a service with two kinds of terms, over REST without instalments', lambda: over_rest(
        doctype='Purchase Invoice', supplier='Gate Mill', company=company, bill_no='V-10', bill_date=str(ago(12)), payment_terms_template=mixed,
        items=[{'item_code': 'Gate repair', 'qty': 1, 'rate': 100}]))
    month_end = frappe.utils.add_days(frappe.utils.get_last_day(ago(12)), 15)
    check('... is due with the last one', sent and str(sent.due_date) == str(max(ago(2), month_end)), sent and sent.due_date)
    bill.reload()
    bill.payment_schedule[1].update({'payment_term': None, 'due_date_based_on': None, 'credit_days': 0, 'due_date': ago(-25)})
    typed = fine('a bill with one instalment typed by hand, saved in the form', lambda: from_the_form(bill))
    check('... is due with the typed one', typed and str(typed.due_date) == str(ago(-25)), typed and [(row.due_date, row.due_date_based_on) for row in typed.payment_schedule])
    bill.reload()
    bill.payment_schedule[1].due_date = bill.payment_schedule[0].due_date
    stopped('two instalments on one day, one typed', 'duplicate due dates', lambda: from_the_form(bill))
    made = fine('the same kind of bill over REST, one instalment typed', lambda: over_rest(**{
        **{field: value for field, value in frappe.parse_json(make_purchase_invoice(receipt(8, supplier='Gate Mill').insert().submit().name).as_json()).items() if value is not None},
        'bill_no': 'V-11', 'bill_date': str(ago(12)), 'due_date': None, 'payment_schedule': [
            {'due_date': str(ago(-2)), 'due_date_based_on': 'Day(s) after invoice date', 'credit_days': 10, 'invoice_portion': 50, 'payment_amount': 250, 'base_payment_amount': 250},
            {'due_date': str(ago(-25)), 'invoice_portion': 50, 'payment_amount': 250, 'base_payment_amount': 250}]}))
    check('... is due with the typed one too', made and str(made.due_date) == str(ago(-25)), made and made.due_date)
    straight = {'doctype': 'Purchase Invoice', 'supplier': 'Gate Cash', 'company': company, 'update_stock': 1, 'bill_no': 'V-5', 'bill_date': ago(2),
                'items': [{'item_code': 'Gate bolt', 'qty': 1, 'rate': 5, 'warehouse': good}]}
    stopped('a bill that books goods into stock', 'Enter the material at the gate first.', lambda: make(**straight))
    frappe.db.set_single_value('Purchase Date Settings', 'two_steps', 0)
    done = fine('... goes when the two steps are off', lambda: make(**straight).submit())
    one = fine('... and a receipt is one step', lambda: receipt(0, gate_pass_no='').submit())
    check('... without a stage', one and not one.purchase_stage)
    frappe.db.set_single_value('Purchase Date Settings', 'two_steps', 1)
    from erpnext.accounts.doctype.purchase_invoice.purchase_invoice import make_debit_note
    fine('a return of such a bill goes', lambda: make_debit_note(done.name).insert().submit())


def past_the_gate():
    doc = receipt(2, (('Gate repair', 1),), gate_pass_no='', gate_gross_weight=0, gate_tare_weight=0).insert()
    check('a service alone has no stage', not doc.purchase_stage)
    doc.append('items', {'item_code': 'Gate steel', 'qty': 5, 'received_qty': 5, 'rate': 50, 'warehouse': good})
    stopped('goods added later, no gate pass', 'Enter the gate pass.', doc.save)
    doc.reload()
    doc.append('items', {'item_code': 'Gate bolt', 'qty': 5, 'received_qty': 5, 'rate': 50, 'warehouse': good})
    doc.gate_pass_no = 'G-9'
    stopped('goods added with the submit', 'Save it at the gate first.', doc.submit)
    doc.reload()
    fine('a service receipt is submitted', doc.submit)
    fine('... and cancelled', doc.cancel)
    again = frappe.copy_doc(doc)
    again.amended_from = doc.name
    again.append('items', {'item_code': 'Gate bolt', 'qty': 5, 'received_qty': 5, 'rate': 50, 'warehouse': good})
    stopped('its corrected copy with goods', 'Enter the gate pass.', again.insert)
    doc = receipt(3).insert()
    frappe.db.set_single_value('Stock Settings', 'allow_negative_stock', 0)
    doc.update({'posting_date': ago(1), 'gate_reason': 'Typed wrong'})
    stopped('a correction, nobody named', "What was entered at the gate can't be changed.", doc.save)
    page = frappe.get_doc('Purchase Date Settings')
    page.append('rights', {'what': 'Correct the gate entry', 'role': 'Stock Manager'})
    page.save()
    doc.reload()
    doc.posting_date = ago(1)
    stopped('a correction without a reason', 'Enter the reason for the correction.', doc.save)
    doc.reload()
    doc.update({'posting_date': ago(1), 'gate_reason': 'Typed wrong'})
    fine('a correction with its reason', doc.save)
    doc.reload()
    check('... stays on the receipt', doc.posting_date == ago(1) and 'Typed wrong' in (doc.gate_corrections or '') and not doc.gate_reason, doc.gate_corrections)
    page.set('rights', [])
    page.save()


def from_the_order():
    from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_invoice
    bolts = make(doctype='Purchase Order', supplier='Gate Cash', company=company, transaction_date=ago(25), schedule_date=today, items=[
        {'item_code': 'Gate bolt', 'qty': 100, 'rate': 5, 'warehouse': good, 'schedule_date': today}]).submit()
    for day in (15, 2):
        load = receipt(day, (('Gate bolt', 50),))    # whole pieces; tonnes with a rest are in the unit tests
        load.items[0].update({'purchase_order': bolts.name, 'purchase_order_item': bolts.items[0].name, 'rate': 5})
        load.insert().submit()
    for number, day in (('V-7', 15), ('V-8', 2)):
        bill = make_purchase_invoice(bolts.name)
        bill.update({'bill_no': number, 'bill_date': ago(20), 'due_date': None, 'payment_schedule': []})
        bill.items[0].qty = 50
        fine(f'a bill from the order, load of {day} days ago', lambda bill=bill: bill.insert().submit())
        check('... is due from that load', str(bill.due_date) == str(ago(day)), (bill.due_date, bill.arrival_date))


def begun_before():
    doc = receipt(0).insert()
    frappe.db.set_value('Purchase Receipt', doc.name, {'two_step_rule': 0, 'purchase_stage': None, 'gate_pass_no': None, 'gate_gross_weight': 0, 'gate_tare_weight': 0, 'gate_net_weight': 0})
    doc.reload()
    doc.posting_date, doc.set_posting_time = ago(1), 1
    fine('a draft receipt from before the update is saved', doc.save)
    fine('... and submitted', doc.submit)
    fine('... cancelled', doc.cancel)
    again = frappe.copy_doc(doc)
    again.amended_from = doc.name
    fine('... and corrected', lambda: again.insert().submit())
    bill = frappe.get_doc({'doctype': 'Purchase Invoice', 'supplier': 'Gate Cash', 'company': company, 'bill_no': 'V-6', 'bill_date': ago(12),
                           'items': [{'item_code': 'Gate bolt', 'qty': 1, 'rate': 50, 'warehouse': good, 'purchase_receipt': again.name, 'pr_detail': again.items[0].name}]}).insert()
    frappe.db.set_value('Purchase Invoice', bill.name, {'due_from_arrival': 0, 'due_date': ago(-60)})
    frappe.db.set_value('Payment Schedule', {'parent': bill.name}, 'due_date', ago(-60))
    bill.reload()
    fine('a draft bill from before the update', bill.submit)
    check('... keeps its due date', str(bill.due_date) == str(ago(-60)), bill.due_date)


def small_places():
    shop = fine('no gate and no weighbridge: nothing is asked', lambda: receipt(1, (('Gate steel', 1),), warehouse=far, gate_pass_no='', gate_gross_weight=0, gate_tare_weight=0).insert())
    check('... it waits all the same', shop and shop.purchase_stage == 'Waiting for inspection')
    fine('pieces need no weight', lambda: receipt(1, gate_gross_weight=0, gate_tare_weight=0).insert())
    for name, values in (('found stock', {'doctype': 'Stock Entry', 'stock_entry_type': 'Material Receipt', 'items': [{'item_code': 'Gate bolt', 'qty': 1, 't_warehouse': good, 'basic_rate': 5}]}),
                         ('a counted stock', {'doctype': 'Stock Reconciliation', 'purpose': 'Stock Reconciliation', 'items': [{'item_code': 'Gate bolt', 'warehouse': good, 'qty': 77, 'valuation_rate': 5}]})):
        fine(f'{name} goes as before', lambda values=values: make(company=company, **values).submit())


def who_may():
    from frappe.desk.query_report import run
    # Frappe refuses an account after 60 in an hour, and the trials before made many. Undone with the rest at the end; so are the two made here.
    frappe.db.set_value('User', {'creation': ['>', ago(1)]}, 'creation', ago(2), update_modified=False)
    for name, roles in (('gate.p@example.com', ['Stock User', 'Stock Manager']), ('other.p@example.com', ['Stock User', 'Stock Manager'])):
        make(doctype='User', email=name, first_name=name.split('.')[0], send_welcome_email=0, roles=[{'role': role} for role in roles])
    make(doctype='Role', role_name='Gate Keeper')
    frappe.get_doc('User', 'gate.p@example.com').add_roles('Gate Keeper')
    span = {'from_date': ago(40), 'to_date': today}
    frappe.set_user('other.p@example.com')
    rows = fine('the report', lambda: run('Purchase Dates', span))
    check('... counts the days and names nobody', rows and any(row.get('to_acceptance') == 20 for row in rows['result'] if isinstance(row, dict)) and 'accepted_by' not in str(rows['columns']), rows and rows['result'][:3])
    stopped('the figures of each person, nobody named', "You can't see the figures", lambda: run('Purchase Dates', {**span, 'by_person': 1}))
    fine('the gate, nobody named: as in ERPNext', lambda: receipt(1).insert())
    frappe.set_user('Administrator')
    page = frappe.get_doc('Purchase Date Settings')
    page.set('rights', [{'what': what, 'role': 'Gate Keeper'} for what in ('Enter at the gate', 'Accept material', 'See the figures of each person')])
    fine('the settings page is saved', page.save)
    frappe.set_user('gate.p@example.com')
    doc = fine('the named role enters', lambda: receipt(1).insert())
    people = fine('... and sees the figures', lambda: run('Purchase Dates', {**span, 'by_person': 1}))
    check('... of each person', people and any(isinstance(row, dict) and row.get('person') == 'gate.p@example.com' for row in people['result']), people and people['result'])
    frappe.set_user('other.p@example.com')
    stopped('the gate without the role', "You can't enter arrivals.", lambda: receipt(1).insert())
    stopped('accepting without the role', "You can't accept material.", lambda: frappe.get_doc('Purchase Receipt', doc.name).submit())
    frappe.set_user('Administrator')


def main():
    set_up()
    frappe.db.commit()
    doc = step(two_steps)
    if doc:
        step(the_bill, doc)
    for each in (all_rejected, other_bills, past_the_gate, from_the_order, begun_before, small_places, who_may):
        step(each)
    print('ALL TRIED', 'failed:', failed)
    frappe.db.rollback()


if __name__ == '__main__':
    import frappe
    import frappe.utils
    frappe.init(site=SITE)
    frappe.connect()
    frappe.flags.mute_emails = True
    main()
    sys.exit(bool(failed))
