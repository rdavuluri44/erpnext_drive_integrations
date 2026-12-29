"""What the notification service decides (P108): pure rules, no Frappe, no network.

Every message the system sends to a person has a **kind** (owner, 27 November 2026):

* ``decide``: something waits for this person's decision. It appears in the app's Inbox and alerts the phone,
  round the clock. While it still waits, the person is reminded every 4 hours, but only between 07:00 and 21:00
  (defaults; an admin changes them in Notification Service Settings, see `Timing`).
* ``work``: work was given to this person, or their work is overdue (owner, 29 November 2026). It appears under
  Tasks and reaches the phone with the normal sound: it does not ring. It stays open until the module that asked
  closes it; the 4-hour reminders are for decisions only.
* ``inform``: the person only needs to know. It is read in the Inbox and nowhere else (owner, 29 November 2026:
  each person's Notices room in chat is dropped), and leaves the Inbox once read. It makes no sound. A notice still
  unread after 4 hours is mailed once (owner, 29 November 2026), in one mail per person, between 07:00 and 21:00.

Only a decision rings (owner, 29 November 2026): every phone message says which of the three it is (``needs``) and
how loud (``sound``), so the phone need not guess. Alerts carry no content: a kind and a reference, never a name, an amount or a text.
"""
import dataclasses
import datetime
import hashlib
import hmac
import re
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import quote

from erpnext_drive_integrations.custom_hr.presence_rules import PAY_DOCTYPES

DECIDE, WORK, INFORM = 'decide', 'work', 'inform'
KINDS = (DECIDE, WORK, INFORM)
# How a phone announces each kind. Only a decision rings.
RING, NORMAL, SILENT = 'ring', 'normal', 'silent'
SOUND = {DECIDE: RING, WORK: NORMAL, INFORM: SILENT}
# Why work reaches a person: it was given to them, or it is overdue.
GIVEN, OVERDUE = 'given', 'overdue'
# P24: a worker's notice that HR cancelled their approved day. The person has no right to the entry on the Desk: only the
# phone app opens it, by this word. Notices of the kinds in APP_ONLY carry no Desk link, in the Inbox or the mail.
DAY_CANCELLED = 'day_cancelled'
APP_ONLY = (DAY_CANCELLED,)


class RuleError(ValueError):
    pass


@dataclasses.dataclass(frozen=True)
class Timing:
    """The service's operational choices (working agreements, 30 November 2026: operational choices are admin
    settings). An admin sets them on the desk in Notification Service Settings; these are the defaults, and `timing` checks
    the limits. Times are the site's local time."""
    day_start: datetime.time = datetime.time(7, 0)      # reminders and notice mail only from here ...
    day_end: datetime.time = datetime.time(21, 0)       # ... until here
    reminder_hours: int = 4                             # a waiting decision is reminded this often
    notice_mail: bool = True                            # an unread notice is mailed once
    notice_mail_after_hours: int = 4                    # ... this long after it came
    notice_mail_within_days: int = 2                    # ... unless it is older than this
    keep_days: int = 90                                 # closed records are removed after this

    @property
    def reminder_every(self):
        return datetime.timedelta(hours=self.reminder_hours)

    @property
    def notice_mail_after(self):
        return datetime.timedelta(hours=self.notice_mail_after_hours)

    @property
    def notice_mail_within(self):
        return datetime.timedelta(days=self.notice_mail_within_days)


DEFAULT = Timing()
# Limits checked when an admin saves the settings: (smallest, largest).
LIMITS = {'reminder_hours': (1, 24), 'notice_mail_after_hours': (1, 48), 'notice_mail_within_days': (1, 14),
          'keep_days': (30, 3650)}
DAY_HOURS = (5, 24)   # the day window is at least 5 hours long (a whole day at most)


TIME = re.compile(r'([0-9]{1,2}):([0-9]{2})(?::[0-9]{2}(?:\.[0-9]{1,6})?)?')


def _time(value, label):
    if isinstance(value, datetime.time):
        return value.replace(second=0, microsecond=0)
    if isinstance(value, datetime.timedelta):      # how Frappe returns a Time field
        minutes = int(value.total_seconds() // 60)
        if 0 <= minutes < 24 * 60:
            return datetime.time(minutes // 60, minutes % 60)
    found = isinstance(value, str) and TIME.fullmatch(value.strip())   # nothing may follow the time
    if found:
        try:
            return datetime.time(int(found[1]), int(found[2]))
        except ValueError:
            pass
    raise RuleError(f'{label} must be a time of day, such as 07:00.')


def timing(values=None):
    """The settings an admin saved, checked against the limits; any value left empty keeps its default.
    Raises RuleError with a plain sentence when a value is outside its limits."""
    values = {k: v for k, v in (values or {}).items() if v not in (None, '')}
    fields = {}
    for name in ('day_start', 'day_end'):
        if name in values:
            fields[name] = _time(values[name], 'The start of the day' if name == 'day_start' else 'The end of the day')
    for name, (low, high) in LIMITS.items():
        if name in values:
            try:
                number = int(values[name])
            except (TypeError, ValueError, OverflowError):
                raise RuleError(f'{name.replace("_", " ").capitalize()} must be a whole number.') from None
            if not low <= number <= high:
                raise RuleError(f'{name.replace("_", " ").capitalize()} must be between {low} and {high}.')
            fields[name] = number
    if 'notice_mail' in values:
        if str(values['notice_mail']) not in ('0', '1', 'True', 'False'):
            raise RuleError('Mail notice: type 1 for on or 0 for off.')
        fields['notice_mail'] = str(values['notice_mail']) in ('1', 'True')
    result = dataclasses.replace(DEFAULT, **fields)
    length = (datetime.datetime.combine(datetime.date.min, result.day_end)
              - datetime.datetime.combine(datetime.date.min, result.day_start)).total_seconds() / 3600
    if result.day_end == datetime.time(0, 0):
        length += 24
    if not DAY_HOURS[0] <= length <= DAY_HOURS[1]:
        raise RuleError('The day must start before it ends and last at least 5 hours.')
    if result.notice_mail_within_days * 24 <= result.notice_mail_after_hours:
        raise RuleError('Notices must be mailed before they are too old to mail.')
    return result


def channels(kind, has_phone):
    """Where one message goes first. Mail is the fallback for a decision or work when the person has no phone;
    information goes to the Inbox, and by mail later only while it is still unread (`notice_mail_due`)."""
    if kind in (DECIDE, WORK):
        return ['phone'] if has_phone else ['mail']
    if kind == INFORM:
        return ['inbox']
    raise RuleError('A message is "decide", "work" or "inform".')


def waits(kind):
    """Whether a record of this kind stays open until the thing is dealt with. Information waits for nobody."""
    if kind not in KINDS:
        raise RuleError('A message is "decide", "work" or "inform".')
    return kind != INFORM


def record_key(kind, doctype, name, user):
    """One record per person and thing, so a repeated event is sent once."""
    if kind not in KINDS or not (doctype and name and user):
        raise RuleError('A message needs a kind, what it is about and who it is for.')
    return '%s|%s|%s|%s' % (kind, doctype, name, user)


def _in_day(moment, t=DEFAULT):
    if t.day_end == datetime.time(0, 0):
        return t.day_start <= moment.time()
    return t.day_start <= moment.time() < t.day_end


def _next_day_start(moment, t=DEFAULT):
    start = datetime.datetime.combine(moment.date(), t.day_start)
    return start if moment <= start else start + datetime.timedelta(days=1)


def next_reminder(waiting_since, last_reminder=None, t=DEFAULT):
    """When the next reminder for a waiting decision is due (local time of the site).

    Four hours after it started waiting or after the last reminder; if that falls outside 07:00 to 21:00, at the
    next 07:00. So something that starts waiting at 22:00 is first reminded at 07:00, and something that starts at
    05:00 at 09:00 (four hours later, which is later than 07:00)."""
    due = (last_reminder or waiting_since) + t.reminder_every
    return due if _in_day(due, t) else _next_day_start(due, t)


def reminder_due(now, waiting_since, last_reminder=None, t=DEFAULT):
    """Whether to remind now. Never outside the day window (07:00 to 21:00 by default), whatever the clock of the
    job does."""
    return _in_day(now, t) and now >= next_reminder(waiting_since, last_reminder, t)


def reminder_summary(now, waiting_sinces):
    """What a reminder says for one person: how many decisions still wait and the oldest one's whole hours.
    The phone writes the sentence; no reference to any single thing is sent."""
    if not waiting_sinces:
        return None
    oldest = min(waiting_sinces)
    return {'count': len(waiting_sinces), 'oldest_hours': max(0, int((now - oldest).total_seconds() // 3600))}


def expired(now, resolved_at, t=DEFAULT):
    """A record of something already decided is kept 90 days (by default), then removed. What still waits is never
    removed."""
    return resolved_at is not None and now - resolved_at > datetime.timedelta(days=t.keep_days)


# What follows is used by the service (service.py), still without Frappe.
PHONE, INBOX, MAIL, OWN_MAIL = 'phone', 'inbox', 'mail', 'workflow mail'
# P299 (S2 on #225): Google did not take the alert yet and the phone channel keeps trying (mobile_push/sender.py);
# the mail goes only when the tries end without it, about an hour later.
NOT_REACHED = 'phone not reached yet'
# ... and once the mail went instead: the person has a phone, so the hourly reminder still rings it (before, a record
# mailed after one failed send was never reminded).
MAILED_INSTEAD = {MAIL: 'mail, phone not reached', OWN_MAIL: 'workflow mail, phone not reached'}
ON_PHONE = (PHONE, NOT_REACHED, *MAILED_INSTEAD.values())   # records reminded, and whose alert is removed at the end
# Nothing could be sent: no phone took it and the person has no mail address. Marked, so the minute sweep does not
# queue it again and again (it still waits in the Inbox).
NO_MAIL = 'not sent, no mail address'
# A send job claims its record before it calls Google and writes the outcome after, so no lock is held across the
# network. A claim older than this is a job that died midway: the record counts as unsent again.
SENDING = 'sending'
SENDING_STALE_MINUTES = 10
TRYING_MINUTES = 70   # a record still not reached after this long is mailed by the hourly job, tries or not
REMOVE, REMINDER = 'remove', 'reminder'
ATTENDANCE = 'Field Attendance Entry'
# Why an attendance entry waits for someone, by its state (owner, 26 November 2026): to approve, to verify, or it
# was returned to the person who made it. Approved and draft entries wait for nobody.
# A project manager's own check-in or check-out that waits for HR's confirmation (4.5 on #225; owner, 2 December 2026)
# waits as `hr_confirm`, not as an approval: it is one item for the approver Field Approval Settings names, opened
# with `custom_hr.api.hr_confirmations` (the day's details) and decided with `hr_confirm`; the site's `approvals` never
# list it. It is told apart by this state, which the entry itself does not carry.
WAITING_FOR_HR = 'Waiting for HR'
ATTENDANCE_REASONS = {'Submitted': 'approval', 'Verified': 'approval', 'Pending Verification': 'verify',
                      'Returned': 'returned', WAITING_FOR_HR: 'hr_confirm'}


def attendance_state(state, hr_confirmation_required=False, hr_confirmed_at=None):
    """The state a waiting record of an attendance entry is made for and compared with: the entry's state, or
    `Waiting for HR` while a project manager's own check-in (Submitted) or an approved day's check-out (Approved,
    not yet confirmed) waits for HR, the same days `hr_confirmations` lists."""
    if hr_confirmation_required and (state == 'Submitted' or (state == 'Approved' and not hr_confirmed_at)):
        return WAITING_FOR_HR
    return state


def attendance_reason(state):
    return ATTENDANCE_REASONS.get(state)


# The sort of thing a decision is about, as a short code the phone turns into its own words on a locked screen
# ("Payment waiting"; owner, 28 November 2026). The sort only: never the document type, its ID, a name or an amount.
# A document type that is not listed gets no code, and the phone says only that an approval waits. A rejected
# attendance's exception (P156) waits for HR and the admin as attendance.
ABOUT = {ATTENDANCE: 'attendance', 'Field Attendance Exception': 'attendance',
         'Field Missing Attendance': 'attendance', 'Payment Entry': 'payment',
         'Purchase Order': 'purchase', 'Purchase Invoice': 'purchase', 'Material Request': 'purchase',
         'Leave Application': 'leave', 'Expense Claim': 'petty_cash', 'Stock Entry': 'store', 'Team Task': 'task',
         # P82: a phone sign-up waits for the project manager's identity check or the admin's approval.
         'Phone Sign-up Request': 'signup',
         # P290: a waiting first face registration, for the project manager who confirms it.
         'Field Face Enrolment': 'face',
         # P182: a mail with files that reached only some of its recipients.
         'Mail Sending': 'mail'}


def about(doctype):
    return ABOUT.get(doctype)


# P230 (owner, 12 December 2026): a new phone accepted at once is a decision in its confirmers' Inbox (they may Undo
# it), but it needs nothing from them unless something is wrong: it rings once (a confirmer without the app gets the
# usual decision mail once instead, the owner's answer on #349) and is never reminded. Only a move is a sign-up
# decision made in the state Approved (the others wait in Pending, Confirmed or Face matched; a test guards it).
MOVED = ('Phone Sign-up Request', 'Approved')


def told_once(row):
    """Whether a waiting decision is a move (P230): never reminded."""
    return (row.get('reference_doctype'), row.get('state')) == MOVED


def mark(secret, user, doctype, name):
    """What a phone alert carries in place of the document type and ID (owner, 28 November 2026): a keyed mark
    only this server can compute. It is the same in the alert and in its removal, and different for every person,
    so whoever carries the messages cannot tell what waits, nor that two people wait for the same thing."""
    if not secret:
        raise RuleError("A mark needs the site's secret.")
    key = secret.encode() if isinstance(secret, str) else secret
    text = '\n'.join(('notification-mark-v1', str(user), str(doctype), str(name)))
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()[:32]


EPOCH = datetime.datetime(1970, 1, 1)


def sequence(waiting_since):
    """The order of a waiting record among all records of the same mark (S5 on #225, 2 December 2026): the moment it
    was made, in whole microseconds on the server's clock, as a whole number. A record of one kind is made only once
    the person's earlier one of that kind about the same thing is closed (`record_key` allows one open record per
    kind), so a newer alert has a higher number than the earlier alert of its kind and that alert's removal. (A
    decision and work about the same thing would share a mark; nothing asks for both today.) An alert carries its record's number; a removal
    carries the highest number among the records it closes, so the phone can tell a late removal (lower than the alert
    it shows) from the one meant for that alert. None without a time (nothing is sent then)."""
    if waiting_since is None:
        return None
    if not isinstance(waiting_since, datetime.datetime):
        waiting_since = datetime.datetime.fromisoformat(str(waiting_since))
    return (waiting_since.replace(tzinfo=None) - EPOCH) // datetime.timedelta(microseconds=1)


def waiting_items(rows, mark_of):
    """The things themselves behind "what waits for me", oldest first, each with the mark its alert carried, so the
    phone can open the right one and set its own list right when a removal was lost."""
    return [{'mark': mark_of(row), 'reason': row.get('reason') or '', 'about': about(row['reference_doctype']),
             'doctype': row['reference_doctype'], 'docname': row['reference_name'], 'site': row.get('site') or None,
             'waiting_since': _stamp(row['waiting_since']),
             'deadline': _stamp(row['deadline']) if row.get('deadline') else None,
             'path': desk_path(row['reference_doctype'], row['reference_name']),
             # P230: the state the thing waited in, so the app words a sign-up `verify` in Approved as a move.
             'state': row.get('state') or ''}
            for row in sorted(rows, key=lambda r: (r['waiting_since'], r['reference_doctype'], r['reference_name']))]


def desk_path(doctype, name):
    """Where the thing opens inside the Desk (P118, the app's point 4.1): `/desk/<document-type>/<ID>`, the same
    link the Desk's Inbox gives (`team_tasks.inbox.path`). The app opens it in the Desk when it has no screen of its
    own for the thing."""
    return '/desk/' + str(doctype).lower().replace(' ', '-') + '/' + quote(str(name), safe='')


# Other approvals in the app (P118; owner, 28 November 2026: "for other ERPNext approvals the app shows the actions
# each workflow has"). The amount the app shows comes from the document as it is now, never from an alert: for the
# document types below, from this field, in this currency field (the company's currency when the document has none).
# A document type that is not listed shows no amount. P238 (13 December 2026): every money document type of
# ERPNext and Frappe HR by default; an admin adds types or changes their fields in Notification Service Settings
# (`approval_amounts`, see `amounts`). A field the document type lacks gives no amount, never an error.
AMOUNTS = {'Payment Entry': ('paid_amount', 'paid_from_account_currency'),
           'Payment Request': ('grand_total', 'currency'),
           'Journal Entry': ('total_debit', None),
           'Purchase Order': ('grand_total', 'currency'),
           'Purchase Invoice': ('grand_total', 'currency'),
           'Purchase Receipt': ('grand_total', 'currency'),
           'Supplier Quotation': ('grand_total', 'currency'),
           'Sales Order': ('grand_total', 'currency'),
           'Sales Invoice': ('grand_total', 'currency'),
           'Delivery Note': ('grand_total', 'currency'),
           'Quotation': ('grand_total', 'currency'),
           'Stock Entry': ('total_amount', None),
           # What is to be paid, not what was claimed: granted and taxes, less the advances (P118, 29 December 2026; `BOTH_AMOUNTS`).
           'Expense Claim': ('grand_total', 'currency'),
           'Employee Advance': ('advance_amount', 'currency'),
           # `table.column`: the lines' column summed exactly, shown to the field's decimals, in the currency the
           # column's options give (Material Request has no currency field; its lines' amounts are the company's).
           'Material Request': ('items.amount', None)}
# The amount field by a document's purpose: ERPNext leaves a Stock Entry's `total_amount` empty (stored as 0) for
# Manufacture and Repack (`StockEntry.set_total_amount`); the value received, consumed value plus added costs, is in
# `total_incoming_value`. Used whenever the type's field is the built-in `total_amount`, also when an admin's line names
# it again; an admin's line naming another field stays as written. Disassemble keeps `total_amount` (ERPNext fills it).
FROM_ADVANCE = 'From advance'
PURPOSE_AMOUNTS = {('Stock Entry', 'Manufacture'): 'total_incoming_value',
                   ('Stock Entry', 'Repack'): 'total_incoming_value',
                   # Frappe HR sets what is granted to 0 when a claim is rejected.
                   ('Expense Claim', 'Rejected'): 'total_claimed_amount',
                   # An advance covers all of it: nothing is left to be paid, and this is what the approval books.
                   ('Expense Claim', FROM_ADVANCE): 'total_advance_amount'}
# An approver may grant less than was claimed, so whoever decides reads both, under these words, in the total and on
# every line: {document type: {field: its word}}. Of the header's, the approval itself carries them too (`facts`).
# Taxes, an advance and what is left to be paid join them where a claim has any (`amounts_shown`).
BOTH_AMOUNTS = {'Expense Claim': {'total_claimed_amount': 'Claimed', 'total_sanctioned_amount': 'Granted',
                                  'total_taxes_and_charges': 'Taxes', 'total_advance_amount': 'From advance',
                                  'grand_total': 'To be paid'},
                'Expense Claim Detail': {'amount': 'Claimed', 'sanctioned_amount': 'Granted'}}
EXTRA_AMOUNTS = {'Expense Claim': ('total_taxes_and_charges', 'total_advance_amount')}
APPROVALS_LIMIT = 100   # items in one answer of `approvals`; `more` says when there are others
AMOUNT_LINES = 100      # lines an admin may write in `approval_amounts`


def lines_total(values, precision=2):
    """The lines' amounts summed exactly (Decimal, never floating point) and shown to the field's decimals, as the
    Desk shows every amount ('1500.50'); an empty line counts as 0."""
    total = sum((Decimal(str(value)) for value in values if value not in (None, '')), Decimal(0))
    return amount_text(total, precision)


def amounts(text=None):
    """The amount field of every money document type: the defaults (`AMOUNTS`) with the admin's lines
    (`approval_amounts`) added or put in their place. One line per type: `Document Type: amount_field` or
    `Document Type: amount_field, currency_field`, or `Document Type: -` for a type that carries no money (its value
    is None, as for the defaults of `NOT_MONEY`); blank lines and lines starting with `#` are skipped. Raises
    RuleError with a plain sentence for a line it cannot read; whether the fields exist is checked against the site
    on save (`approvals.check_settings`)."""
    found = dict(AMOUNTS, **{doctype: None for doctype in NOT_MONEY})
    lines = [line.strip() for line in str(text or '').splitlines()]
    lines = [line for line in lines if line and not line.startswith('#')]
    if len(lines) > AMOUNT_LINES:
        raise RuleError(f'At most {AMOUNT_LINES} amount lines.')
    for line in lines:
        doctype, _, fields = line.partition(':')
        if doctype.strip() and fields.strip() == '-':
            if doctype.strip().lower() in {name.lower() for name in (*AMOUNTS, *PAY_DOCTYPES)}:
                raise RuleError(f'{doctype.strip()} carries money; it cannot be marked as a type without money.')
            found[doctype.strip()] = None   # carries no money: no amount expected
            continue
        names = [name.strip() for name in fields.split(',')]
        if not doctype.strip() or len(names) > 2 or not names[0] or not all(_fieldname(n) for n in names if n):
            raise RuleError(f'Write each amount line as "Document Type: amount_field, currency_field": {line[:80]}')
        found[doctype.strip()] = (names[0], names[1] if len(names) == 2 and names[1] else None)
    return found


def fixed_lines(text=None):
    """The types of `BOTH_AMOUNTS` that a line of the admin's names with another field: their amount is the one people sign
    for, so no line changes it. Refused on save; one stored before counts for nothing (`with_fixed`)."""
    fixed = {doctype.lower(): doctype for doctype in BOTH_AMOUNTS}
    return sorted({fixed[name.lower()] for name, entry in amounts(text).items()
                   if name.lower() in fixed and entry != AMOUNTS.get(fixed[name.lower()])})


def with_fixed(table):
    return {**table, **{doctype: AMOUNTS[doctype] for doctype in BOTH_AMOUNTS if doctype in AMOUNTS}}


def amounts_shown(doctype, value_of):
    """The header's amounts of `BOTH_AMOUNTS` this document shows: those that are always there; taxes and an advance when they
    are not 0; and what is to be paid when either is there. A rejected claim shows only what was claimed: nothing is booked."""
    if value_of('approval_status') == 'Rejected':
        return ['total_claimed_amount']
    extra = [field for field in EXTRA_AMOUNTS.get(doctype, ()) if not is_zero(value_of(field) or 0)]
    always = [field for field in BOTH_AMOUNTS.get(doctype) or () if field not in (*EXTRA_AMOUNTS.get(doctype, ()), AMOUNTS[doctype][0])]
    return always + extra + ([AMOUNTS[doctype][0]] if extra else [])


def _fieldname(name):
    return name.isascii() and name.isidentifier() and name == name.lower()


# A workflow document type not in the amount table (any type an admin puts under a workflow) is money when it has a
# Currency field anywhere (header or lines, read-only or not) or is a paying type; its amount is shown only when exactly
# one header Currency field has one of these names, else the admin names it in `approval_amounts`.
AMOUNT_NAMES = ('grand_total', 'base_grand_total', 'total', 'paid_amount', 'amount')
# Types that carry no money to decide, so no amount is expected (`approval_amounts` line `Type: -` adds one; a line
# with a field takes one off). Task: only computed costing and billing totals; the others have no Currency field.
NOT_MONEY = ('Task', 'Leave Application', 'Shift Request', 'Attendance Request', 'Appraisal')


def judged_amount(header, child_types, paying=False):
    """(amount field or None, money) for a document type not in the amount table. `header`: its header fields as
    (fieldname, fieldtype); `child_types`: the fieldtypes of every child table's fields. Fails closed: any Currency
    field anywhere, or a paying type, is money; the amount is named only when exactly one header Currency field is
    one of `AMOUNT_NAMES`, else it is null and the app does not decide."""
    currency = [name for name, kind in header if kind == 'Currency']
    money = bool(currency) or 'Currency' in set(child_types) or bool(paying)
    named = [name for name in currency if name in AMOUNT_NAMES]
    return (named[0] if money and len(named) == 1 else None), money


def amount_field(doctype, table=None):
    """(amount field, currency field) for the document type, or (None, None); `table` is `amounts()`'s answer."""
    return (AMOUNTS if table is None else table).get(doctype) or (None, None)


def purpose_of(doc):
    """What `PURPOSE_AMOUNTS` goes by: a claim's decision, or that an advance covers all of it; a stock entry's purpose."""
    if doc.get('doctype') != 'Expense Claim':
        return doc.get('purpose')
    if doc.get('approval_status') != 'Rejected' and is_zero(doc.get('grand_total') or 0) and not is_zero(doc.get('total_advance_amount') or 0):
        return FROM_ADVANCE
    return doc.get('approval_status')


def purpose_field(doctype, field, purpose):
    """The amount field for a document of this purpose (`PURPOSE_AMOUNTS`), when `field` is the built-in one."""
    if field and field == amount_field(doctype)[0]:
        return PURPOSE_AMOUNTS.get((doctype, purpose), field)
    return field


# The line columns that make up a document's value (ERPNext's item tables; Stock Entry Detail: `amount`,
# `basic_amount`). Rates, price list rates, discounts and last purchase rates are not counted: a real 0 (free items,
# a 100% discount) stays decidable.
VALUE_COLUMNS = ('amount', 'base_amount', 'net_amount', 'base_net_amount', 'basic_amount')
UNREAD = object()   # a value column the person may not read: counted as carrying value (fails closed)


def empty_amount(amount, line_values):
    """True when a money document's amount reads exactly 0 while a line carries value (a non-zero value column,
    `VALUE_COLUMNS`, or one the person may not read, `UNREAD`): the amount field is not the one that carries the money,
    so the app is never shown "0.00" for it and nothing is approved on it. `line_values` is read only for a 0 amount."""
    if amount is None or not is_zero(amount):
        return False
    return any(value is UNREAD or (value not in (None, '') and not is_zero(value)) for value in line_values)


def is_zero(value):
    return Decimal(str(value)) == 0


# P238: a cancelled document is amended from the phone only for these types by default; an admin changes the list in
# Notification Service Settings (`approval_amend_doctypes`: one type per line; `none` for no type). Owner, 16 December
# 2026: this list as proposed, without Payment Entry; payments are amended on the Desk only for now.
AMEND_DOCTYPES = ('Purchase Order', 'Purchase Invoice', 'Purchase Receipt', 'Material Request', 'Stock Entry',
                  'Expense Claim', 'Employee Advance', 'Leave Application')
# Payments are never amended from the phone for now (owner, 14 and 16 December 2026); a list naming one is refused on save.
# Every paying type of the presence gates (Payroll Entry and Salary Slip included), and the others.
AMEND_NOT_YET = tuple(dict.fromkeys(PAY_DOCTYPES + ('Journal Entry', 'Payment Request', 'Payment Order')))
AMEND_REASON = (5, 500)   # an amendment's reason: at least this many characters, at most this many kept
DOCUMENT_ROWS = 500       # lines of one table sent by `approval_document`; `more` says when there are others
DOCUMENT_TEXT = 2000      # characters of one text value sent by `approval_document`; `truncated` says it was cut
DOCUMENT_BYTES = 3_500_000  # `approval_document` stops adding lines before its answer passes this (under 4 MB)


def amend_doctypes(text=None):
    """The document types amended from the phone: the admin's list, the default when blank, none for `none`. A
    payment type is refused (RuleError)."""
    lines = [line.strip() for line in str(text or '').splitlines()]
    lines = [line for line in lines if line and not line.startswith('#')]
    if not lines:
        return AMEND_DOCTYPES
    if [line.lower() for line in lines] == ['none']:
        return ()
    payments = [line for line in lines if line.lower() in {name.lower() for name in AMEND_NOT_YET}]
    if payments:
        raise RuleError(f'{payments[0]} is amended on the Desk only, not from the phone.')
    return tuple(dict.fromkeys(lines))


# P238, who amends (owner, 14 December 2026): the refusal codes, and Frappe HR's fields naming a document's approver.
AMEND_APPROVER, AMEND_NOT_COLLEAGUE = 'amend_approver', 'amend_not_maker_colleague'
APPROVER_FIELDS = ('leave_approver', 'expense_approver')


def deciding_roles(transitions):
    """The roles that decide a workflow's documents: those of every transition not marked "Sends for approval" or
    "Withdraws the request" (a cancel and a send-back are decisions too)."""
    return {t.get('allowed') for t in transitions or () if t.get('allowed')
            and not (_flag(t.get(SENDS)) or _flag(t.get(WITHDRAWS)))}


def amend_refusal(user, maker, approved_by, roles, deciding, maker_department, department, in_projects):
    """Who may amend a cancelled document (owner, 14 December 2026): the person who made it; or a colleague in the
    same department as the maker (each from their Employee record) who is also in every project the document names
    (none named: the department alone); never anyone who approved it or would approve it (`approved_by`, or a role
    among the workflow's `deciding` roles: approvers never transact). Frappe's own amend and create permission is
    checked apart. None when the person may, else the refusal code."""
    if user and user == maker:
        return None
    if user in set(approved_by or ()) or set(roles or ()) & set(deciding or ()):
        return AMEND_APPROVER
    if not maker_department or department != maker_department or not in_projects:
        return AMEND_NOT_COLLEAGUE
    return None


def amount_text(value, precision=2):
    """The amount as a decimal text (never a float the app would round): '12500.00'. None when there is none."""
    if value is None or value == '':
        return None
    places = max(0, min(int(precision if precision is not None else 2), 9))
    return str(Decimal(str(value)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def stamp(moment):
    """A record's `modified`, as the app gets it and sends it back: the text Frappe stores, to the microsecond."""
    if moment is None:
        return None
    if isinstance(moment, datetime.datetime):
        return moment.isoformat(sep=' ', timespec='microseconds')
    return str(moment)


def stale(seen_version, seen_state, version_now, state_now):
    """Whether a decision is made on what the person saw (P103, P118). None: it is current. `decided`: the
    workflow's state moved on since the person opened it, so someone else decided first. `changed`: the document
    was changed since, in the same state. The caller refuses a decision without the version (`version_needed`)
    before it comes here."""
    if seen_version in (None, ''):
        return None
    if seen_state not in (None, '') and str(seen_state) != str(state_now or ''):
        return 'decided'
    if str(seen_version) != str(version_now):
        return 'changed'
    return None


def own_document(user, people):
    """Nobody approves their own document (owner, 1 December 2026: nobody approves their own request, across the
    organisation): `people` are those it belongs to (`approvals.owners_of`: who made it or an earlier amended version
    of it, the employee it is for, the employee it pays)."""
    return bool(user) and user in {p for p in people or () if p}


# Two marks an admin ticks on a workflow's transitions (custom fields on Workflow Transition, P118): a transition that
# only sends the document for approval, and one that withdraws the request. Moves through them, a cancellation and a
# move back into the workflow's first state (an undo) are not decisions, so the document's own person may make them;
# every other move of the state is a decision, which they may not.
SENDS, WITHDRAWS = 'sends_for_approval', 'withdraws_request'


def _flag(value):
    try:
        return int(value or 0) == 1
    except (TypeError, ValueError):
        return False


def state_status(states, state):
    """The document status ('0', '1' or '2') a workflow state stands for, or None."""
    for row in states or []:
        if row.get('state') == state:
            value = row.get('doc_status')
            return None if value is None else str(value)
    return None


def transitions_between(transitions, old_state, new_state):
    return [t for t in transitions or [] if t.get('state') == old_state and t.get('next_state') == new_state]


def own_person_may(old_state, new_state, first_state, transitions, states):
    """Whether the person a document belongs to may move its workflow state from `old_state` to `new_state`: only
    through a transition marked "Sends for approval" or "Withdraws the request", into a cancelled state, or back into
    the workflow's first state. Any other move is a decision on their own document."""
    old_state, new_state = old_state or '', new_state or ''
    if not old_state or old_state == new_state:
        return True
    if new_state == first_state or state_status(states, new_state) == '2':
        return True
    return any(_flag(t.get(SENDS)) or _flag(t.get(WITHDRAWS))
               for t in transitions_between(transitions, old_state, new_state))


def moves_forward(moves, transitions, states):
    """Whether a workflow action takes a document towards its approval (P238: then a money document needs its
    amount). `moves`: the person's own transitions for that action from the state the document is in (Frappe may
    have several, for other roles or conditions; any forward one counts); `transitions`, `states`: the workflow's.
    Forward: a move into a submitted state (whatever its marks), or into a state from which a submitted state can
    still be reached without going back to the first state. Not forward: a transition marked "Sends for approval"
    or "Withdraws the request", a send-back to the first state, a cancel, and a reject (a state from which no
    approval follows). Read from the workflow's own states and transitions, never from their names."""
    states = states or []
    first = states[0].get('state') if states else None
    return any(_forward(move, first, transitions, states) for move in moves or ())


def _forward(move, first, transitions, states):
    target = move.get('next_state')
    if state_status(states, target) == '1':
        return True
    if _flag(move.get(SENDS)) or _flag(move.get(WITHDRAWS)) or target == first or state_status(states, target) == '2':
        return False
    seen, todo = set(), [target]
    while todo:
        current = todo.pop()
        if current in seen or current == first:
            continue
        if state_status(states, current) == '1':
            return True
        seen.add(current)
        todo.extend(t.get('next_state') for t in transitions or [] if t.get('state') == current)
    return False


def docstatus_change_refused(old_docstatus, new_docstatus, states, transitions):
    """Whether a person's own request may not change a document's status itself, because its workflow does it
    (P118): a submission (0 to 1, also a new document born submitted) when the workflow has a submitted state; a
    cancellation (1 to 2) only when the workflow has a transition into a cancelled state (as Frappe's own
    `can_cancel_document`). Any other change is left to Frappe."""
    old, new = int(old_docstatus or 0), int(new_docstatus or 0)
    if old == 0 and new == 1:
        return any(state_status(states, row.get('state')) == '1' for row in states or [])
    if old == 1 and new == 2:
        return any(state_status(states, t.get('next_state')) == '2' for t in transitions or [])
    return False


def rest_target(method, path):
    """The document a REST call inserts, reads, saves, submits or cancels, as (document type, name or None, kind,
    version), or None. Kinds: `insert` (POST to a document type), `read` (GET of a document: v1 may carry
    `run_method`), `update` (PUT or PATCH; also POST to a document, which is v1's `run_method`), `submit` and
    `cancel` (v2's `/method/submit` and `/method/cancel`). A name may hold "/" (PO/26/001): the document type is the
    first part, the name all the rest, less v2's trailing `method/<name>`."""
    from urllib.parse import unquote
    method = str(method or '').upper()
    parts = [unquote(part) for part in str(path or '').split('?', 1)[0].strip('/').split('/')]
    if len(parts) < 3 or parts[0] != 'api':
        return None
    if parts[1] == 'resource':
        version, rest = 'v1', parts[2:]
    elif parts[1:3] == ['v1', 'resource']:
        version, rest = 'v1', parts[3:]
    elif parts[1:3] == ['v2', 'document']:
        version, rest = 'v2', parts[3:]
    else:
        return None
    if not rest or not rest[0]:
        return None
    doctype = rest[0]
    if len(rest) == 1:
        return (doctype, None, 'insert', version) if method == 'POST' else None
    if version == 'v2' and len(rest) >= 4 and rest[-2] == 'method':
        if rest[-1] in ('submit', 'cancel') and method == 'POST':
            return doctype, '/'.join(rest[1:-2]), rest[-1], version
        return None
    name = '/'.join(rest[1:])
    if method in ('PUT', 'PATCH', 'POST'):
        return doctype, name, 'update', version
    if method == 'GET':
        return doctype, name, 'read', version
    return None


def waits_for_someone_else(state, sender_role, transitions):
    """Whether a state waits for a decision by someone other than the sending role: it has a way out that is not
    itself a sending or withdrawing step, allowed to another role. An end state (no way out) waits for nobody."""
    return any(t.get('state') == state and not (_flag(t.get(SENDS)) or _flag(t.get(WITHDRAWS)))
               and t.get('allowed') and t.get('allowed') != sender_role for t in transitions or [])


def rest_doc_method(method, path):
    """v2's `/api/v2/document/<doctype>/<name>/method/<method>` (GET or POST), any method: (document type, name,
    method), or None. A name may hold "/"."""
    from urllib.parse import unquote
    parts = [unquote(part) for part in str(path or '').split('?', 1)[0].strip('/').split('/')]
    if str(method or '').upper() not in ('GET', 'POST') or parts[:3] != ['api', 'v2', 'document']:
        return None
    rest = parts[3:]
    if len(rest) >= 4 and rest[-2] == 'method' and rest[0] and rest[-1]:
        return rest[0], '/'.join(rest[1:-2]), rest[-1]
    return None


def marks_refused(states, transitions):
    """The marks an admin may not set (P118, checked when a workflow is saved). "Sends for approval" only on a
    transition out of the first state, taken by the role that edits the first state, into a state of document
    status 0 that waits for someone else's decision (not an end state, not one only the sender moves on from); "Withdraws the request" never on a transition into a
    submitted state (status 1: that approves). Answers (transition, sentence) pairs."""
    first = (states or [{}])[0].get('state') if states else None
    editor = (states or [{}])[0].get('allow_edit') if states else None
    refused = []
    for t in transitions or []:
        target = state_status(states, t.get('next_state'))
        if _flag(t.get(SENDS)):
            if not (t.get('state') == first and target == '0'):
                refused.append((t, 'Sends for approval only on a step out of the first state into a draft state.'))
            elif not t.get('allowed') or t.get('allowed') != editor:
                refused.append((t, 'Sends for approval only on a step taken by the role that edits the first state.'))
            elif not waits_for_someone_else(t.get('next_state'), t.get('allowed'), transitions):
                refused.append((t, 'Sends for approval only into a state that waits for someone else to decide.'))
        if _flag(t.get(WITHDRAWS)) and target == '1':
            refused.append((t, 'Withdraws the request never on a step into a submitted state.'))
    return refused


def sending_transitions(states, transitions):
    """The transitions to mark "Sends for approval" when the mark is first added (at the migrate that makes it): those
    out of a Draft-like first state (document status 0), allowed to the role that may edit that state, into another
    state of status 0. Existing Draft to Pending workflows keep working; an admin ticks it on any new sending step."""
    if not states:
        return []
    first = states[0]
    if str(first.get('doc_status') or 0) != '0':
        return []
    return [t for t in transitions or []
            if t.get('state') == first.get('state') and t.get('next_state') != first.get('state')
            and t.get('allowed') and t.get('allowed') == first.get('allow_edit')
            and state_status(states, t.get('next_state')) == '0'
            and waits_for_someone_else(t.get('next_state'), t.get('allowed'), transitions)]


# The app decides approvals of the business apps' documents only (an allow-list: ERPNext, Frappe HR and the Indian
# compliance, payroll and payment apps we run). Frappe's own document types, reports (Insights) and our own modules'
# documents are not decided here: ours have their own calls and rules (attendance, face registration, team
# assignments: the project manager only), and a workflow an admin attaches to one of them is never a way around them.
APPROVAL_APPS = ('erpnext', 'hrms', 'india_compliance', 'india_payroll', 'payment_integration_utils',
                 'razorpayx_integration')
LIST_SCAN = 500   # waiting records looked at for one answer of `approvals`, at most


def cursor(waiting_since, record):
    """Where the next page of `approvals` starts: after this waiting record (its time to the microsecond, then its
    name, the order the list is read in)."""
    return '%s|%s' % (stamp(waiting_since), record)


def after_cursor(value):
    """(waiting since, record name) from a cursor, or None when there is none; a malformed cursor is refused."""
    if value in (None, ''):
        return None
    text = str(value)
    if '|' not in text:
        raise RuleError('This page marker is not valid.')
    since, record = text.split('|', 1)
    try:
        moment = datetime.datetime.fromisoformat(since)
    except ValueError:
        raise RuleError('This page marker is not valid.') from None
    return stamp(moment), record


def moved_on(record_state, current_state):
    """Whether the thing a record waits on has been decided: it is gone (no current state), or it is no longer in
    the state it was in when the record was made."""
    return current_state is None or (record_state or '') != (current_state or '')


# A notice not read in the Inbox is mailed once (owner, 29 November 2026), one mail per person for all of theirs.
# By default after 4 hours, between 07:00 and 21:00, and not when older than 2 days, so nobody gets a pile at once.


def notice_mail_due(now, made_at, read_at=None, mailed_at=None, t=DEFAULT):
    """Whether a notice is mailed now: mail is on, unread, never mailed, at least `notice_mail_after` and at most
    `notice_mail_within` old, in day hours."""
    return (t.notice_mail and _in_day(now, t) and read_at is None and mailed_at is None
            and t.notice_mail_after <= now - made_at <= t.notice_mail_within)


def notices_to_mail(now, rows, t=DEFAULT):
    """The unread notices to mail now, per person, oldest first. `rows`: notice records (user, waiting_since,
    read_at, mailed_at)."""
    people = {}
    for row in sorted(rows, key=lambda r: (r['waiting_since'], r.get('name') or '')):
        if notice_mail_due(now, row['waiting_since'], row.get('read_at'), row.get('mailed_at'), t):
            people.setdefault(row['user'], []).append(row)
    return people


def phone_fields(kind):
    """What a phone alert says beyond its reason: which kind it is (a decision, work, or information) and how the
    phone announces it. Only a decision rings; work has the normal sound; information is silent."""
    if kind not in KINDS:
        raise RuleError('A message is "decide", "work" or "inform".')
    return {'needs': kind, 'sound': SOUND[kind]}


def due_reminders(now, rows, t=DEFAULT):
    """Who is reminded now, and with what. `rows` are the waiting decisions (user, waiting_since, last_reminder).
    One reminder per person for everything that waits for them, never more often than every `reminder_hours`
    (4 by default): counted from the person's last reminder, or from their oldest waiting decision when they were
    never reminded."""
    people = {}
    for row in rows:
        people.setdefault(row['user'], []).append(row)
    due = {}
    for user, own in people.items():
        last = max((r['last_reminder'] for r in own if r.get('last_reminder')), default=None)
        if reminder_due(now, min(r['waiting_since'] for r in own), last, t):
            due[user] = reminder_summary(now, [r['waiting_since'] for r in own])
    return due


def _stamp(moment):
    return moment.isoformat(sep=' ', timespec='seconds')


def _block(now, items):
    oldest = min(r['waiting_since'] for r in items)
    deadlines = [r['deadline'] for r in items if r.get('deadline')]
    return {'count': len(items), 'waiting_since': _stamp(oldest),
            'longest_wait_hours': max(0, int((now - oldest).total_seconds() // 3600)),
            'nearest_deadline': _stamp(min(deadlines)) if deadlines else None}


def waiting_summary(now, rows):
    """The numbers behind "what waits for me", for one person's waiting decisions. In total, per kind of thing
    (why it waits and what it is) and per site: how many, since when the oldest waits, and the nearest deadline
    when one is known. No names of people."""
    empty = {'count': 0, 'waiting_since': None, 'longest_wait_hours': 0, 'nearest_deadline': None}
    if not rows:
        return dict(empty, kinds=[], sites=[])
    kinds, sites = {}, {}
    for row in rows:
        kinds.setdefault((row.get('reason') or '', row['reference_doctype']), []).append(row)
        if row.get('site'):
            sites.setdefault(row['site'], []).append(row)
    return dict(_block(now, rows),
                kinds=[dict(_block(now, items), reason=reason, doctype=doctype)
                       for (reason, doctype), items in sorted(kinds.items())],
                sites=[dict(_block(now, items), site=site) for site, items in sorted(sites.items())])
