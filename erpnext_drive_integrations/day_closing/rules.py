"""The day closing of papers (P417; owner, 30 December 2026), without Frappe: which papers, how old one may be, and what counts as late.
The reads and writes are in `service.py`; the guide is `docs/guides/day-closing.md`. Written with AI assistance (Claude)."""
from datetime import datetime, time, timedelta
from typing import NamedTuple

PAPER, TYPE, ROLE = 'Unfinished Paper', 'Unfinished Paper Type', 'Unfinished Paper Role'
SWITCH = 'day_closing'
OPEN, WAITING, SETTLED = 'Open', 'Waiting', 'Settled'
LATE, CHANGED = 'custom_entered_late', 'custom_changed_late'    # read-only marks on the paper itself
TOO_OLD = 'too_old_to_post'
AT_ONCE = 500      # papers of a kind that one run lists; the next run goes on
NOBODY = 'Nobody sees this list yet.'


class Kind(NamedTuple):
    name: str
    day: str                 # the field with the day the paper belongs to
    listed: bool = True      # in the morning list
    limited: bool = True     # not older than the setting's days
    at_submit: bool = True   # the age counts again when it is submitted; False: its first entry counts alone
    state: str = OPEN        # Waiting: unfinished, but nobody is behind with it
    party: str = ''          # a corrected copy keeps its old day only for the same one


# A goods receipt waits for its inspection: entered in time, it may be submitted at any time (owner, 30 December 2026). A leave has no limit: a day of
# the past is asked for after an illness. Journal entries stand outside until the owner has decided about month end and payroll.
KINDS = (
    Kind('Leave Application', 'from_date', limited=False),
    Kind('Purchase Receipt', 'posting_date', at_submit=False, state=WAITING, party='supplier'),
    Kind('Purchase Invoice', 'posting_date', party='supplier'),
    Kind('Sales Invoice', 'posting_date', party='customer'),
    Kind('Payment Entry', 'posting_date', party='party'),
    Kind('Delivery Note', 'posting_date', listed=False, party='customer'),
    Kind('Stock Entry', 'posting_date', listed=False),
)
BY_NAME = {kind.name: kind for kind in KINDS}
LISTED = tuple(kind for kind in KINDS if kind.listed)
LIMITED = tuple(kind for kind in KINDS if kind.limited)


def settled_by(day, hour, off=()):
    """Until when the papers of `day` are in time: noon of the next day (owner, 30 December 2026), or of the next one that is not in `off`."""
    from erpnext_drive_integrations.custom_hr.closing_rules import next_working
    return datetime.combine(next_working(day, off), time(hour))


def too_old(day, today, limit):
    """A paper of exactly `limit` days ago is still taken."""
    return (today - day) > timedelta(days=limit)


def must_be_young(moved, submits, kind):
    """Whether the age counts at this save: at the first entry, when the day is changed, and when it is submitted. Any other save of an old draft passes."""
    return kind.limited and bool(moved or (submits and kind.at_submit))


def keeps_its_day(first, day, party):
    """Whether a corrected copy stands for the cancelled paper it names. `first`: that paper as the database has it (docstatus, day, party), or None."""
    return bool(first) and first['docstatus'] == 2 and first['day'] == day and (first.get('party') or '') == (party or '')


def still_open(paper, last):
    """Whether a listed paper is still unfinished. `paper`: as it is now, or None when it is gone; `last`: the newest day that is listed."""
    return bool(paper) and paper['docstatus'] == 0 and bool(paper['day']) and paper['day'] <= last and paper.get('status') in (None, 'Open')


def too_old_text(label, limit, arrival=False):
    """`label`: the field's own name on that form. `arrival`: goods that were taken in at the gate (P418); their day is corrected by the one who may,
    never made today's just to get past this."""
    then = 'Ask the person who may correct it.' if arrival else "Use today's date."
    return f'{label} is more than {limit} {"day" if limit == 1 else "days"} ago. {then}'


def list_text(count):
    return 'A paper is not finished.' if count == 1 else f'{count} papers are not finished.'


def noon_text(count):
    return 'A paper is still not finished.' if count == 1 else f'{count} papers are still not finished.'
