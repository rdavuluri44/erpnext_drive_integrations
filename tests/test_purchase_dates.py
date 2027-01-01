"""P418: the four dates of a purchase. The module's own code runs for real with a small stand-in for Frappe and ERPNext; what ERPNext itself does with it
(stock, inspection, payment terms, GST) is tried on a real site by tools/new_site/purchase_dates.py."""
import importlib
import json
import sys
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MODULE = 'erpnext_drive_integrations.purchase_dates'
TODAY = date(2027, 1, 20)


class Row(dict):
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__


class Paper(Row):
    def is_new(self):
        return not self.get('saved')

    def get_doc_before_save(self):
        return self.get('saved')

    def set(self, field, value):
        self[field] = value


class Refused(Exception):
    pass


def as_date(value=None):
    if value is None:
        return TODAY
    return value.date() if isinstance(value, datetime) else value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


class Site:
    """The records the module asks for."""

    def __init__(self):
        self.singles, self.rights, self.roles = {}, [], {'Stock User'}
        self.items = {'steel': (1, 0), 'bolt': (1, 0), 'repair': (0, 0), 'press': (0, 1)}
        self.internal, self.terms_from = set(), {}
        self.warehouses = {'All': (1, 6), 'Yard': (2, 3), 'Shop': (4, 5)}
        self.without = set()
        self.receipts, self.lines, self.billed, self.orders, self.old = {}, [], [], {}, {}

    def get_cached_value(self, doctype, name, field):
        return {'Item': lambda: self.items[name], 'Supplier': lambda: name in self.internal, 'Payment Terms Template': lambda: self.terms_from.get(name)}[doctype]()

    def get_value(self, doctype, name, field, as_dict=False):
        if doctype == 'Warehouse':
            return self.warehouses.get(name)
        if doctype == 'Purchase Order Item':
            return self.orders.get(name)
        found = self.old.get(name)
        return found if as_dict or not found else found.get(field)

    def exists(self, doctype, wanted):
        if doctype in ('Purchase Receipt', 'Purchase Invoice'):
            old = self.old.get(wanted['name'])
            return bool(old and old.docstatus == 2 and old.supplier == wanted['supplier'])
        if doctype == 'Warehouse':
            field = next(key for key in wanted if key not in ('lft', 'rgt'))
            return any(self.warehouses[name][0] <= wanted['lft'][1] and self.warehouses[name][1] >= wanted['rgt'][1]
                       for name, what in self.without if what == field)
        return 'Kg' in (wanted.get('from_uom') or wanted.get('to_uom'))[1]

    def get_all(self, doctype, filters, pluck=None, fields=None):
        if doctype == 'Purchase Date Right':
            return [role for what, role in self.rights if what == filters['what']]
        if doctype == 'Purchase Receipt Item':
            return [Row(name=f'{receipt}-{order}', parent=receipt, stock_qty=quantity) for receipt, order, quantity in self.lines if order == filters['purchase_order_item']]
        if doctype == 'Purchase Invoice Item':
            return [Row(pr_detail=by, stock_qty=quantity) for order, by, quantity in self.billed if order == filters['po_detail']]
        found = {name: self.receipts[name] for name in filters['name'][1] if name in self.receipts}
        return list(found.values()) if pluck else [Row(name=name, posting_date=day, creation=name) for name, day in found.items()]


class Base(unittest.TestCase):
    def setUp(self):
        self.site = site = Site()
        frappe, utils = types.ModuleType('frappe'), types.ModuleType('frappe.utils')

        def throw(message, exc=None):
            raise Refused(message)
        frappe.throw, frappe.PermissionError, frappe._dict = throw, PermissionError, Row
        frappe.session, frappe.get_roles = types.SimpleNamespace(user='a@x'), lambda user=None: site.roles
        frappe.get_cached_value, frappe.get_all = site.get_cached_value, site.get_all
        frappe.get_doc = lambda doctype, name: site.old[name]
        frappe.db = types.SimpleNamespace(get_singles_dict=lambda doctype: site.singles, get_value=site.get_value, exists=site.exists)
        utils.get_first_day = lambda day: as_date(day).replace(day=1)
        utils.cint, utils.flt = (lambda value: int(value or 0)), (lambda value: float(value or 0))
        utils.getdate, utils.nowdate, utils.now_datetime = as_date, (lambda: str(TODAY)), (lambda: datetime(2027, 1, 20, 9))
        party, control = types.ModuleType('erpnext.accounts.party'), types.ModuleType('erpnext.controllers.accounts_controller')
        party.get_due_date = lambda day, *rest: day + timedelta(days=30 if rest[-1] else 0)
        control.get_due_date = lambda term, day: day + timedelta(days=term.credit_days)
        control.get_discount_date = lambda term, day: day + timedelta(days=term.discount_validity)
        names = {'frappe': frappe, 'frappe.utils': utils, 'erpnext': types.ModuleType('erpnext'), 'erpnext.accounts': types.ModuleType('erpnext.accounts'),
                 'erpnext.accounts.party': party, 'erpnext.controllers': types.ModuleType('erpnext.controllers'), 'erpnext.controllers.accounts_controller': control}
        fakes = patch.dict(sys.modules, names)
        fakes.start()
        self.addCleanup(fakes.stop)
        self.frappe = frappe
        for name in [each for each in sys.modules if each.startswith(MODULE)]:
            del sys.modules[name]
        self.rules, self.service, self.receipt, self.bill = (importlib.import_module(f'{MODULE}.{each}') for each in ('rules', 'service', 'receipt', 'bill'))

    def refused(self, text, call, *args):
        with self.assertRaises(Refused) as said:
            call(*args)
        self.assertEqual(text, str(said.exception))

    def paper(self, lines=(('steel', 'Kg'),), **more):
        rows = [Row(item_code=code, uom=unit, stock_uom=unit, qty=10, warehouse='Yard') for code, unit in lines]
        return Paper({'doctype': 'Purchase Receipt', 'creation': '2027-01-18', 'owner': 'g@x', 'supplier': 'Mill', 'items': rows, 'posting_date': '2027-01-18', 'gate_pass_no': 'G1', 'gate_gross_weight': 30, 'gate_tare_weight': 20, **more})

    def saved(self, doc):
        """As Frappe does: the first save, then the paper as the next save finds it."""
        if doc.is_new():
            self.receipt.first_entry(doc)
        self.receipt.keep(doc)
        doc.saved = Paper(doc, items=[Row(row) for row in doc['items']])
        return doc


class AtTheGate(Base):
    def test_the_first_save_waits_for_the_inspection(self):
        doc = self.saved(self.paper(purchase_stage='Accepted', accepted_by='me', gate_net_weight=99))
        self.assertEqual(('Waiting for inspection', None, 10.0, 1), (doc.purchase_stage, doc.accepted_by, doc.gate_net_weight, doc.set_posting_time))

    def test_not_in_one_step(self):
        self.refused('Save it at the gate first.', self.saved, self.paper(docstatus=1))

    def test_gate_pass_and_weight_are_asked_where_they_make_sense(self):
        self.refused('Enter the gate pass.', self.saved, self.paper(gate_pass_no=' '))
        self.refused('Enter the weight.', self.saved, self.paper(gate_gross_weight=0))
        self.saved(self.paper([('bolt', 'Nos')], gate_gross_weight=0, gate_tare_weight=0))                       # pieces
        self.refused('Enter the weight.', self.saved, self.paper([('bolt', 'Nos'), ('steel', 'Kg')], gate_gross_weight=0))   # several items
        self.site.without = {('All', 'no_gate'), ('Yard', 'no_weighbridge')}                                     # also by a warehouse above
        self.saved(self.paper(gate_pass_no='', gate_gross_weight=0, gate_tare_weight=0))
        self.site.without, self.site.singles = set(), {'gate_pass': '0', 'weight': '0'}
        self.saved(self.paper(gate_pass_no='', gate_gross_weight=0, gate_tare_weight=0))

    def test_weights_and_days_that_cannot_be(self):
        self.refused('The empty weight is more than the full weight.', self.saved, self.paper(gate_tare_weight=31))
        self.refused("The arrival can't be in the future.", self.saved, self.paper(posting_date='2027-01-21'))

    def test_the_gate_entry_stands(self):
        for field, value in (('posting_date', '2027-01-17'), ('gate_pass_no', 'G2'), ('gate_gross_weight', 31), ('gate_tare_weight', 0)):
            doc = self.saved(self.paper())
            doc[field] = value
            self.refused("What was entered at the gate can't be changed.", self.saved, doc)
        doc = self.saved(self.paper([('bolt', 'Nos')], gate_gross_weight=0, gate_tare_weight=0))
        doc.update(weighbridge_slip='W1', gate_gross_weight=5, remarks='x')                                      # left empty before: filled in
        self.saved(doc)
        self.site.rights = [('Correct the gate entry', 'Stock User')]
        self.saved(doc)

    def test_a_wrong_arrival_is_corrected_after_the_limit(self):
        doc, old_day = self.saved(self.paper()), []
        with self.day_closing(allow_old_day=lambda doc: old_day.append(doc.posting_date)):
            doc.update(posting_date='2026-12-31', gate_reason='Typed wrong')
            self.refused("What was entered at the gate can't be changed.", self.saved, doc)
            self.site.rights, doc.gate_reason = [('Correct the gate entry', 'Stock User')], ' '
            self.refused('Enter the reason for the correction.', self.saved, doc)
            self.assertEqual([], old_day)
            doc.gate_reason = 'Typed wrong'
            self.saved(doc)
            doc.gate_pass_no, doc.gate_corrections, doc.gate_reason = 'G2', 'nothing', 'Other pass'
            self.saved(doc)
        self.assertEqual(['2026-12-31'], old_day)
        self.assertEqual(['2027-01-20 09:00, a@x: Arrival Date: 2027-01-18 -> 2026-12-31. Typed wrong', '2027-01-20 09:00, a@x: Gate Pass: G1 -> G2. Other pass'],
                         doc.gate_corrections.split('\n'))
        self.assertIsNone(doc.gate_reason)

    def day_closing(self, **calls):
        name = 'erpnext_drive_integrations.day_closing'
        package, closing = types.ModuleType(name), types.ModuleType(name + '.service')
        package.service = closing
        vars(closing).update(calls)
        return patch.dict(sys.modules, {name: package, closing.__name__: closing})

    def test_goods_added_later_count_from_that_day(self):
        new, service = [], Row(item_code='repair', qty=1)
        steel = Row(item_code='steel', uom='Kg', qty=10, warehouse='Yard')
        with self.day_closing(count_as_new=lambda doc: new.append(doc.get('amended_from') or 'draft')):
            doc = self.saved(self.paper(items=[service], posting_date='2026-12-01'))
            doc.saved.entered_on = 'long ago'
            self.saved(doc)
            self.assertEqual(([], 'long ago'), (new, doc.entered_on))
            doc['items'] = [service, steel]
            self.saved(doc)
            self.assertEqual((['draft'], datetime(2027, 1, 20, 9), 'a@x'), (new, doc.entered_on, doc.entered_by))
            self.saved(doc)
            self.saved(self.paper())
            goods, without = Paper(self.saved(self.paper()), docstatus=2), Paper(self.saved(self.paper(items=[service])), docstatus=2, accepted_on='x')
            self.site.old = {'R1': goods, 'R2': without}
            self.saved(self.paper(amended_from='R1'))
            self.assertEqual(['draft'], new)
            self.assertIsNone(self.saved(self.paper(amended_from='R2')).accepted_on)
            self.assertEqual(['draft', 'R2'], new)

    def test_goods_added_later_come_through_the_gate_too(self):
        def other(doc):
            doc.supplier = 'Mill'

        def no_return(doc):
            doc.is_return = 0
        self.site.internal = {'Sister'}
        service, steel = Row(item_code='repair', qty=1), Row(item_code='steel', uom='Kg', qty=10, warehouse='Yard')
        bare = {'gate_pass_no': '', 'gate_gross_weight': 0, 'gate_tare_weight': 0}
        for more, then in (({'items': [service]}, lambda doc: None), ({'is_return': 1, 'items': [Row(steel, qty=-1)]}, no_return), ({'supplier': 'Sister'}, other)):
            doc = self.saved(self.paper(**bare, **more))
            self.assertIsNone(doc.purchase_stage)
            then(doc)
            doc['items'] = [service, steel]
            self.refused('Enter the gate pass.', self.saved, doc)
            doc.update(gate_pass_no='G1', gate_gross_weight=1, docstatus=1)
            self.refused('Save it at the gate first.', self.receipt.keep, doc)
            doc.docstatus = 0
            self.assertEqual('Waiting for inspection', self.saved(doc).purchase_stage)
        self.assertEqual('Waiting for inspection', self.saved(self.paper(is_return=1)).purchase_stage)            # ticked, and brings goods in
        self.assertEqual('Waiting for inspection', self.saved(self.paper(subcontracting_receipt='S1')).purchase_stage)
        doc = self.saved(self.paper([('bolt', 'Nos')], gate_gross_weight=0, gate_tare_weight=0))
        doc['items'] = [steel]
        self.refused('Enter the weight.', self.saved, doc)

    def test_what_was_sent_for_our_fields_does_not_count(self):
        doc = self.saved(self.paper())
        doc.update(purchase_stage='', accepted_by='me', accepted_on='2027-01-01')
        self.saved(doc)
        self.assertEqual(('Waiting for inspection', None, None), (doc.purchase_stage, doc.accepted_by, doc.accepted_on))

    def test_what_does_not_come_through_a_gate(self):
        self.site.internal = {'Sister'}
        for more in ({'is_return': 1, 'items': [Row(item_code='steel', qty=-10)]}, {'subcontracting_receipt': 'S1', 'items': [Row(item_code='repair')]}, {'supplier': 'Sister'},
                     {'items': [Row(item_code='repair')]}):
            doc = self.saved(self.paper(gate_pass_no='', gate_gross_weight=0, gate_tare_weight=0, docstatus=1, **more))
            self.receipt.accept(doc)
            self.assertIsNone(doc.purchase_stage, more)
        self.assertEqual('Waiting for inspection', self.saved(self.paper([('press', 'Nos')])).purchase_stage)    # a machine does

    def test_one_setting_switches_both_off(self):
        self.site.singles = {'two_steps': '0'}
        self.assertIsNone(self.saved(self.paper(docstatus=1, gate_pass_no='')).purchase_stage)
        self.bill.first_save(self.paper(update_stock=1))


class AfterTheCheck(Base):
    def test_a_receipt_waiting_for_inspection_is_never_too_old(self):
        doc = self.saved(self.paper(posting_date='2026-12-21', creation='2026-12-21 10:00:00'))
        self.saved(doc)
        self.receipt.accept(doc)
        self.assertEqual(('Accepted', '2026-12-21', 'a@x'), (doc.purchase_stage, doc.posting_date, doc.accepted_by))

    def test_the_stage_follows_the_quantities(self):
        for rows, stage in (([(10, 0), (5, 0)], 'Accepted'), ([(10, 0), (0, 5)], 'Partly accepted'), ([(0, 10)], 'Rejected')):
            doc = self.saved(self.paper())
            doc['items'] = [Row(item_code='steel', qty=good, rejected_qty=bad) for good, bad in rows]
            self.receipt.accept(doc)
            self.assertEqual(stage, doc.purchase_stage)

    def test_a_draft_from_before_the_update_ends_as_it_began(self):
        doc = self.paper(gate_pass_no='', gate_gross_weight=0)
        doc.saved = Paper(doc)
        doc.posting_date = '2027-01-10'
        self.receipt.keep(doc)
        self.receipt.accept(doc)
        self.assertEqual((None, None), (doc.purchase_stage, doc.accepted_on))
        self.assertNotIn('set_posting_time', doc)

    def test_a_corrected_copy(self):
        second, service = self.saved(self.paper()), self.saved(self.paper(items=[Row(item_code='repair')]))
        self.receipt.accept(second)
        second.update(docstatus=2, entered_on='day 1', entered_by='g@x', accepted_on='day 2', accepted_by='q@x')
        service.docstatus = 2
        self.site.old = {'R1': Paper(docstatus=2, supplier='Mill', creation='day 0', owner='g@x'), 'R2': second, 'R3': service}
        self.refused('Enter the gate pass.', self.saved, self.paper(amended_from='R3', gate_pass_no=''))          # cancelled, and begun under the rule
        self.assertIsNone(self.saved(self.paper(amended_from='R1', gate_pass_no='')).purchase_stage)            # from before the update
        self.refused('Enter the gate pass.', self.saved, self.paper(amended_from='R1', supplier='Other', gate_pass_no=''))
        doc = self.saved(self.paper(amended_from='R2'))
        self.receipt.accept(doc)
        self.assertEqual(('day 1', 'g@x', 'day 2', 'q@x'), (doc.entered_on, doc.entered_by, doc.accepted_on, doc.accepted_by))
        self.refused("What was entered at the gate can't be changed.", self.saved, self.paper(amended_from='R2', posting_date='2027-01-19'))

    def test_all_rejected_is_set_apart(self):
        class Erpnext(Row):
            def validate_qi_rejection(self, row):
                raise Refused('ERPNext')
        doc = type('Receipt', (self.receipt.SetsRejectedApart, Erpnext), {})(purchase_stage='Waiting for inspection')
        doc.validate_qi_rejection(Row(qty=0, rejected_qty=5))
        self.refused('ERPNext', doc.validate_qi_rejection, Row(qty=1, rejected_qty=5))
        doc.purchase_stage = None
        self.refused('ERPNext', doc.validate_qi_rejection, Row(qty=0, rejected_qty=5))


class WhoMay(Base):
    def test_not_answered_yet(self):
        self.assertEqual([True, True, False, False], [self.service.may(what) for what in self.rules.RIGHTS])

    def test_answered(self):
        self.site.rights = [(what, 'Gate Keeper') for what in self.rules.RIGHTS]
        self.assertFalse(any(self.service.may(what) for what in self.rules.RIGHTS))
        self.refused("You can't enter arrivals.", self.saved, self.paper())
        self.site.roles = {'Gate Keeper'}
        doc = self.saved(self.paper())
        self.site.roles = {'Stock User'}
        self.refused("You can't accept material.", self.receipt.accept, doc)

    def test_the_settings_page_offers_the_same(self):
        page = json.loads((ROOT / 'erpnext_drive_integrations/purchase_dates/doctype/purchase_date_right/purchase_date_right.json').read_text(encoding='utf-8'))
        self.assertEqual(list(self.rules.RIGHTS), page['fields'][0]['options'].split('\n'))


class TheBill(Base):
    def setUp(self):
        super().setUp()
        self.site.receipts = {'R1': date(2027, 1, 5), 'R2': date(2027, 1, 12)}

    def made(self, receipts=('R1',), **more):
        rows = [Row(item_code='steel', purchase_receipt=each) for each in receipts]
        doc = Paper({'doctype': 'Purchase Invoice', 'supplier': 'Mill', 'company': 'C', 'items': rows, 'bill_date': '2026-12-20', 'due_date': '2026-12-20', 'payment_schedule': [], **more})
        self.bill.first_save(doc)
        self.bill.count(doc)
        return doc

    def test_it_counts_from_the_arrival_and_the_vendors_date_stays(self):
        doc = self.made(payment_schedule=[Row(due_date_based_on='Day(s) after invoice date', credit_days=days, discount=1, discount_validity_based_on='x', discount_validity=5)
                                          for days in (10, 30)])
        self.assertEqual((date(2027, 1, 5), date(2027, 2, 4), '2026-12-20'), (doc.arrival_date, doc.due_date, doc.bill_date))
        self.assertEqual(([date(2027, 1, 15), date(2027, 2, 4)], date(2027, 1, 10)), ([each.due_date for each in doc.payment_schedule], doc.payment_schedule[0].discount_date))
        self.assertEqual(date(2027, 1, 5), self.made(payment_schedule=[Row(due_date='2026-12-20')]).due_date)
        self.assertEqual(date(2027, 2, 4), self.made(payment_terms_template='30 days').due_date)

    def test_several_deliveries_and_a_bill_from_the_order(self):
        self.assertEqual(date(2027, 1, 12), self.made(('R1', 'R2')).arrival_date)
        self.site.lines = [('R1', 'L1', 50), ('R2', 'L1', 50)]
        first, second = date(2027, 1, 5), date(2027, 1, 12)
        for billed, wanted, day in (([], 50, first), ([], 60, second), ([('L1', None, 50)], 50, second), ([('L1', 'R1-L1', 50)], 50, second), ([('L1', 'R2-L1', 50)], 50, first),
                                    ([('L1', None, 20)], 30, first), ([('L1', None, 20)], 31, second), ([('L1', None, 100)], 5, None)):
            self.site.billed = billed
            self.assertEqual(day, self.made((), items=[Row(item_code='steel', po_detail='L1', qty=wanted)]).arrival_date, (billed, wanted))

    def test_tonnes_leave_no_rest(self):
        loads = [('a', 10.1), ('b', 20.2), ('c', 10.0)]
        self.assertEqual(['a', 'b'], self.rules.covered(loads, 0, 30.3))
        self.assertEqual(['c'], self.rules.covered(loads, 30.3, 5))
        self.assertEqual(['c'], self.rules.covered(loads, 0.1 + 0.2 + 30.0, 10))
        self.assertEqual(['z'], self.rules.covered([('x', 20.2), ('y', 12.35), ('z', 1)], 32.55, 1))

    def test_what_stays_as_it_was(self):
        self.site.terms_from = {'as agreed': 'Document date'}
        for more in ({'items': [Row(item_code='repair')]}, {'is_return': 1}, {'is_opening': 'Yes'}, {'due_date_agreed': 1}, {'payment_terms_template': 'as agreed'}):
            self.assertEqual('2026-12-20', self.made(**more).due_date, more)

    def test_a_bill_begun_before_the_update(self):
        old = Paper({'supplier': 'Mill', 'update_stock': 1, 'items': [Row(item_code='steel', purchase_receipt='R1')], 'due_date': '2027-03-01', 'due_from_arrival': 1})
        old.saved = Paper(old, due_from_arrival=0)
        self.bill.count(old)
        self.assertEqual(('2027-03-01', None, 0), (old.due_date, old.arrival_date, old.due_from_arrival))
        self.site.old = {'B1': Row(due_from_arrival=0, docstatus=2, supplier='Mill'), 'B2': Row(due_from_arrival=0, docstatus=1, supplier='Mill')}
        self.assertEqual('2026-12-20', self.made(amended_from='B1', update_stock=1).due_date)
        for more in ({'amended_from': 'B1', 'supplier': 'Other'}, {'amended_from': 'B2'}):
            self.refused('Enter the material at the gate first.', lambda more=more: self.made(update_stock=1, **more))

    def test_goods_do_not_go_round_the_gate(self):
        goods = [Row(item_code='steel', po_detail='L1')]
        self.refused('Enter the material at the gate first.', lambda: self.made(items=goods, update_stock=1))
        self.refused('Enter the material at the gate first.', lambda: self.made(items=goods, update_stock=1, is_opening='Yes'))
        doc = self.made(items=goods)
        doc.saved, doc.update_stock = Paper(doc), 1
        self.refused('Enter the material at the gate first.', self.bill.count, doc)
        self.made(items=[Row(goods[0], qty=-1)], update_stock=1, is_return=1)
        self.refused('Enter the material at the gate first.', lambda: self.made(items=[Row(goods[0], qty=1)], update_stock=1, is_return=1))
        for other in ('repair', 'press'):
            self.made(items=[Row(item_code=other)], update_stock=1)
        self.site.orders = {'L1': 1}
        self.made(items=goods, update_stock=1)                                                                   # the vendor sends it to the customer
        self.site.orders, self.site.internal = {}, {'Mill'}
        self.made(items=goods, update_stock=1)

    def test_erpnext_sums_run_with_the_arrival_and_the_field_is_put_back(self):
        seen = []

        class Erpnext(Row):
            def set_payment_schedule(self):
                seen.append(self.bill_date)

            def set_due_date(self):
                self.last += 1

            def validate_due_date(self):
                seen.append(self.bill_date)
                if self.fails:
                    raise Refused('ERPNext')
        kind = type('Invoice', (self.bill.CountsFromArrival, Erpnext), {})
        doc = kind(self.made(), last=0)
        doc.set_payment_schedule(), doc.validate_due_date()
        self.assertEqual(1, doc.last)                                                                           # the last instalment, once they are there
        doc.update(due_date_agreed=1, due_date='2027-02-01')
        doc.set_payment_schedule(), doc.validate_due_date()
        self.assertEqual(1, doc.last)                                                                           # agreed: stays as typed
        doc.due_date = '2026-12-28'                                                                             # agreed: before the arrival
        doc.validate_due_date()
        day, vendors = date(2027, 1, 5), '2026-12-20'
        self.assertEqual([day, day, vendors, day, vendors], seen)
        doc.fails = True
        self.refused('ERPNext', doc.validate_due_date)
        self.assertEqual(vendors, doc.bill_date)

    def test_days_as_text_and_as_dates_are_compared(self):
        class Erpnext(Row):
            def set_payment_schedule(self):
                self.payment_schedule = self.payment_schedule or [Row(due_date='2027-02-04'), Row(due_date=date(2027, 1, 15)), Row(due_date=None)]

            def set_due_date(self):
                self.due_date = max(term.due_date for term in self.payment_schedule if term.due_date)
        kind = type('Invoice', (self.bill.CountsFromArrival, Erpnext), {})
        came_without = kind(self.made(), payment_schedule=[], due_date=None)
        came_without.set_payment_schedule()
        self.assertEqual(date(2027, 2, 4), came_without.due_date)
        one_typed = kind(self.made(), payment_schedule=[Row(due_date=date(2027, 1, 15)), Row(due_date='2027-02-04')])
        one_typed.set_due_date()
        self.assertEqual(date(2027, 2, 4), one_typed.due_date)
        self.assertEqual([date(2027, 1, 15), date(2027, 2, 4)], [term.due_date for term in one_typed.payment_schedule])     # so that two on one day are seen


class TheReport(Base):
    def setUp(self):
        super().setUp()
        rows = [dict(posting_date=date(2027, 1, 5), creation=datetime(2027, 1, 19, 9), owner='z@x', entered_on=datetime(2027, 1, 6, 9), entered_by='g@x', accepted_on=datetime(2027, 1, 9, 9), accepted_by='q@x'),
                dict(posting_date=date(2027, 1, 5), creation=datetime(2027, 1, 5, 9), owner='g@x', accepted_on=None, accepted_by=None)]
        self.frappe.has_permission = lambda *a, **k: True
        self.frappe.get_meta = lambda doctype: types.SimpleNamespace(has_field=lambda field: False)
        self.frappe.get_list = lambda *a, **k: [Row(row) for row in rows]
        self.report = importlib.import_module(f'{MODULE}.report.purchase_dates.purchase_dates').execute

    def test_each_receipt_names_nobody(self):
        columns, rows = self.report({})
        self.assertEqual([(1, 4), (0, None)], [(row.to_entry, row.to_acceptance) for row in rows])
        self.assertFalse([row for row in rows if 'owner' in row or 'entered_by' in row or 'accepted_by' in row])

    def test_each_person_only_for_a_named_role(self):
        self.refused("You can't see the figures of each person.", self.report, {'by_person': 1})
        self.site.rights = [('See the figures of each person', 'Stock User')]
        self.assertEqual([('g@x', 2, 0.5, 0, None), ('q@x', 0, None, 1, 4.0)], [tuple(row.values()) for row in self.report({'by_person': 1})[1]])


if __name__ == '__main__':
    unittest.main()
