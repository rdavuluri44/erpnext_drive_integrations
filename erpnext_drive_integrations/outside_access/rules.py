"""What people from outside may read, as facts (P409). No Frappe here.

Everything is closed that does not stand in this file: a kind of record, a field, a call, a report. So a new app, a new kind of record or a
new field stays closed until somebody adds it here, with a test. Names of fields: ERPNext 16.62.0; look again at every upgrade
(docs/upstream-customizations.md, ERPNEXT-OUTSIDE-READERS).
"""
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ROLE = 'Outside Reader'         # opens nothing by itself: no right on any kind of record hangs on it
CASE, PERSON, PROJECT, EVENT = 'Outside Access', 'Outside Access Person', 'Outside Access Project', 'Outside Access Event'
BROWSER, NOTE = 'Outside Access Browser', 'Outside Access Note'
ASKED, CONFIRMED, APPROVED, REFUSED, WITHDRAWN, STOPPED, ENDED, UNANSWERED = 'Asked', 'Confirmed', 'Approved', 'Refused', 'Withdrawn', 'Stopped', 'Ended', 'Unanswered'
# Where they read (P415): the choice in the request, and the places of the sign-in service (portal/outside_signin.PLACES).
READS_ON = {'Own laptop': ['laptop'], 'Our computer': ['office'], 'Both': ['laptop', 'office']}
WAITING, CLOSED = (ASKED, CONFIRMED), (REFUSED, WITHDRAWN, STOPPED, ENDED, UNANSWERED)
MOST_PEOPLE, MOST_PROJECTS, MOST_ROWS_OF_A_RECORD = 20, 50, 2000
WARN_DAYS = 3
MAIL = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+")

# How a kind of record is read. `rows`: its table of lines; a line without a project of its own has that of the record. `head`: shown
# whenever the record is; `whole`: only when every line may be seen, because these are sums over all lines. `party`: only for these.
_SELL, _BUY = ('customer', 'customer_name'), ('supplier', 'supplier_name')
_LINE = ('idx', 'item_code', 'item_name', 'description', 'qty', 'uom', 'rate', 'amount')
_SUMS = ('total', 'net_total', 'total_taxes_and_charges', 'grand_total', 'rounded_total')
TYPES = {
    'Sales Order': dict(kind='orders', rows='Sales Order Item', day='transaction_date', head=(*_SELL, 'company', 'delivery_date', 'po_no', 'currency', 'status'), whole=_SUMS, line=_LINE),
    'Purchase Order': dict(kind='orders', rows='Purchase Order Item', day='transaction_date', head=(*_BUY, 'company', 'schedule_date', 'currency', 'status'), whole=_SUMS, line=_LINE),
    'Sales Invoice': dict(kind='invoices', rows='Sales Invoice Item', day='posting_date', head=(*_SELL, 'company', 'due_date', 'po_no', 'is_return', 'currency', 'status'),
                          whole=(*_SUMS, 'outstanding_amount'), line=_LINE),
    'Purchase Invoice': dict(kind='invoices', rows='Purchase Invoice Item', day='posting_date', head=(*_BUY, 'company', 'due_date', 'bill_no', 'bill_date', 'is_return', 'currency', 'status'),
                             whole=(*_SUMS, 'outstanding_amount'), line=_LINE),
    'Payment Entry': dict(kind='payments', rows=None, day='posting_date', head=('payment_type', 'party_type', 'party', 'party_name', 'company', 'mode_of_payment',
                          'paid_from_account_currency', 'paid_to_account_currency', 'reference_no', 'reference_date', 'status'), whole=('paid_amount', 'received_amount'), line=(), party=('Customer', 'Supplier')),
    'Purchase Receipt': dict(kind='receipts', rows='Purchase Receipt Item', day='posting_date', head=(*_BUY, 'company', 'supplier_delivery_note', 'is_return', 'currency', 'status'), whole=_SUMS, line=_LINE),
    'Delivery Note': dict(kind='receipts', rows='Delivery Note Item', day='posting_date', head=(*_SELL, 'company', 'po_no', 'is_return', 'currency', 'status'), whole=_SUMS, line=_LINE),
}
KINDS = ('orders', 'invoices', 'payments', 'receipts', 'ledger')
# The lines of the ledger that are shown: of these vouchers, and of a payment only one to or from a customer or a supplier. A journal
# entry may be pay, typed by hand, with nothing in it that says so: none is shown.
LEDGER_VOUCHERS = ('Sales Invoice', 'Purchase Invoice', 'Purchase Receipt', 'Delivery Note', 'Stock Entry', 'Payment Entry')
LEDGER_ROWS = {**{name: spec['rows'] for name, spec in TYPES.items()}, 'Stock Entry': 'Stock Entry Detail'}
LEDGER_PARTIES = ('', 'Customer', 'Supplier')
LEDGER = ('posting_date', 'account', 'party_type', 'party', 'debit', 'credit', 'voucher_type', 'voucher_no', 'project')
PAGE = 50                       # records in one page of a list
SORTS = ('name', 'day', 'party', 'status')              # a list by one of these
GROUPS = ('party', 'month', 'status', 'project')        # totals of a list by one of these
MOST_NOTES, NOTE_LONGEST = 500, 2000                    # of one person; signs in one note
SEARCH_LONGEST = 60
PICTURES = ('.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff')
FILE_BYTES, SIDE, PIXELS = 25 * 1024 * 1024, 1600, 60_000_000


class Refused(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def doctypes(kinds):
    return [name for name, spec in TYPES.items() if spec['kind'] in kinds]


def addresses(value):
    """The mail addresses, small letters, each once."""
    found = re.split(r'[\s,;]+', value) if isinstance(value, str) else [str(each) for each in value or ()]
    found = list(dict.fromkeys(each.strip().lower() for each in found if each.strip()))
    if not found:
        raise Refused('address_missing')
    if len(found) > MOST_PEOPLE:
        raise Refused('too_many_people')
    if any(len(each) > 140 or not MAIL.fullmatch(each) for each in found):
        raise Refused('address_wrong')
    return found


def words(value, code, most=140):
    value = ' '.join(''.join(c if c.isprintable() else ' ' for c in str(value or '')).split())
    if not value or len(value) > most:
        raise Refused(code)
    return value


def day(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise Refused('days_wrong') from None


def period(first, last, today, most):
    first, last = day(first), day(last)
    if first < today or last < first:
        raise Refused('days_wrong')
    if (last - first).days + 1 > most:
        raise Refused('too_many_days')
    return first, last


def moments(first, last, zone):
    """(start, end) in real seconds: from midnight before the first day to midnight after the last, by the site's clock."""
    zone = ZoneInfo(zone)
    at = lambda each: int(datetime(each.year, each.month, each.day, tzinfo=zone).timestamp())
    return at(day(first)), at(day(last) + timedelta(days=1))
