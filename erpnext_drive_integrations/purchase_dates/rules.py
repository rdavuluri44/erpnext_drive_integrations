"""The four dates of a purchase (P418): settings, texts and the sums. Needs no Frappe.

Document date: on the vendor's paper, quoted and for tax. Arrival: the official day of the purchase; the due date counts from it. Acceptance and
entry: measured, they count for nothing else.

Written with AI assistance (Claude Code).
"""
# Ticks of Purchase Date Settings and what holds while a box is empty.
SETTINGS = {'two_steps': True, 'gate_pass': True, 'weight': True}

# Who may: each is answered in Purchase Date Settings with one or more roles.
GATE, ACCEPT, CORRECT, FIGURES = 'Enter at the gate', 'Accept material', 'Correct the gate entry', 'See the figures of each person'
RIGHTS = (GATE, ACCEPT, CORRECT, FIGURES)
# Not answered yet: for these two ERPNext's own rights decide, as before, or no goods could come in. The others stay closed.
AS_IN_ERPNEXT = frozenset({GATE, ACCEPT})

WAITING, ACCEPTED, PARTLY, REJECTED = STAGES = ('Waiting for inspection', 'Accepted', 'Partly accepted', 'Rejected')
ARRIVAL, DOCUMENT = COUNTS_FROM = ('Arrival date', 'Document date')
# What stands after the first save. The day is ERPNext's own `posting_date`, which our form calls Arrival Date.
AT_THE_GATE = {'posting_date': 'Arrival Date', 'gate_pass_no': 'Gate Pass', 'weighbridge_slip': 'Weighbridge Slip', 'gate_gross_weight': 'Full Weight',
               'gate_tare_weight': 'Empty Weight'}

SAVE_FIRST = 'Save it at the gate first.'
NO_GATE_PASS = 'Enter the gate pass.'
NO_WEIGHT = 'Enter the weight.'
WRONG_WEIGHT = 'The empty weight is more than the full weight.'
IN_FUTURE = "The arrival can't be in the future."
STANDS = "What was entered at the gate can't be changed."
NO_REASON = 'Enter the reason for the correction.'
NOT_AT_GATE = "You can't enter arrivals."
NOT_ACCEPT = "You can't accept material."
NOT_FIGURES = "You can't see the figures of each person."
GATE_FIRST = 'Enter the material at the gate first.'


def settings(stored):
    """The ticks as they apply; an empty box is the default."""
    stored = stored or {}
    return {key: default if stored.get(key) in (None, '') else str(stored[key]) not in ('0', 'False') for key, default in SETTINGS.items()}


def allowed(what, answered, roles):
    """`answered`: the roles named for it. None named: not answered yet."""
    if not answered:
        return what in AS_IN_ERPNEXT
    return bool(set(answered) & set(roles))


def net(gross, tare):
    gross, tare = float(gross or 0), float(tare or 0)
    if gross < 0 or tare < 0 or tare > gross:
        raise ValueError(WRONG_WEIGHT)
    return gross - tare


def stage(rows):
    """`rows`: (accepted, rejected) of each line at the submit."""
    accepted, rejected = sum(float(row[0] or 0) for row in rows), sum(float(row[1] or 0) for row in rows)
    return ACCEPTED if not rejected else PARTLY if accepted else REJECTED


def counted_arrival(arrivals):
    """One bill for several deliveries: the last arrival counts. OPEN (January 2027): this line is the only place."""
    return max((day for day in arrivals if day), default=None)


def covered(loads, billed, wanted):
    """A bill made from the order names no receipt. `loads`: (day, quantity not billed by name) of that order line, oldest first; `billed`: what other bills
    without a receipt took already; `wanted`: this bill. The days of the loads it covers, oldest first, so a later load moves nothing."""
    days, billed, wanted = [], round(billed, 3), round(wanted, 3)
    for day, quantity in loads:
        quantity = round(quantity, 3)   # each rest too: 30.3 - 10.1 - 20.2 is not 0 in a computer
        taken = min(quantity, billed)
        billed, quantity = round(billed - taken, 3), round(quantity - taken, 3)
        if quantity > 0 and wanted > 0:
            days.append(day)
            wanted = round(wanted - quantity, 3)
    return days


def without_receipt():
    """A bill without a goods receipt: nothing of ours, so ERPNext counts from the vendor's date as before. OPEN (January 2027): this is the
    only place; a date given back here is counted from."""
    return None


def days(first, last):
    return (last - first).days if first and last else None


def mean(values):
    values = [value for value in values if value is not None]
    return round(sum(values) / len(values), 1) if values else None
