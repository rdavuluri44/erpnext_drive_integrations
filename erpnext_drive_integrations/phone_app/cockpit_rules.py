"""The rules of the phone app's Cockpit figures (owner, 1 December 2026: S7, "ERPNext's own Number Cards, read as the
signed-in person"; A8, "money yes" for managers), without Frappe.

The figures are ERPNext's own **Number Cards**. The phone reads each figure through ERPNext's own call,
`frappe.desk.doctype.number_card.number_card.get_result` (or a Custom card's own method), signed in as the person, so
ERPNext's permissions decide what is counted: a supervisor's "waiting for approval" counts their own entries, a
project manager's counts their sites'. No call of ours computes a figure.

What we add is only **which cards each role sees**, an admin setting (**Cockpit Settings**), and one read-only call
that lists the person's cards with what the phone needs to ask ERPNext for each. The defaults below are cards this
module makes once at migrate (never changed afterwards, so the admin may edit them in ERPNext's own Number Card
screen) and a list per role.

Cards the phone cannot read are left out with a reason: a **Report** card (the phone would have to run the whole
report), a card with **dynamic filters** (they are JavaScript that only the Desk evaluates), and a **Custom** card
whose method the admin has not listed in Cockpit Settings (a Dashboard Manager may edit Number Cards; the phone calls
only ERPNext's `get_result` or a method the admin allowed). Alerts, the locked
screen and the phone's stored copy carry no amounts (the app's rule; the cards carry `currency` so the app knows
which figures are money).
"""
import json

SETTINGS_DOCTYPE = 'Cockpit Settings'
ROW_DOCTYPE = 'Cockpit Card'
GET_RESULT = 'frappe.desk.doctype.number_card.number_card.get_result'
MAX_CARDS = 12  # per person: a phone screen shows about eight; more is a list nobody reads
READABLE_TYPES = ('Document Type', 'Custom')
METHODS_MAX = 20
METHOD = __import__('re').compile(r'[A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*){2,}')  # a dotted Python path

# The roles of the field organisation as they are in the system (no other names): supervisor, engineer, project
# manager, HR, the admin; and the accounts managers, who see money.
SUPERVISOR, ENGINEER, PROJECT_MANAGER = 'Field Supervisor', 'Field Attendance Verifier', 'Field Attendance Approver'
HR_MANAGER, HR_USER, ADMIN, ACCOUNTS = 'HR Manager', 'HR User', 'System Manager', 'Accounts Manager'

# The default cards, made once at migrate when their document type exists and no card of that name does.
# Each filter is a static Frappe filter (no dynamic filters). "Timespan" is Frappe's own relative-date filter.
WAITING_APPROVAL = 'Attendance waiting for approval'
WAITING_ENGINEER = 'Attendance waiting for the engineer'
FACES_WAITING = 'Face captures waiting for review'
HR_CHECKS = 'Check-ins waiting for HR'
EXCEPTIONS_OPEN = 'Open attendance exceptions'
LEAVE_OPEN = 'Leave applications waiting'
ACTIVE_EMPLOYEES = 'Active employees'
PAID_THIS_MONTH = 'Paid this month'
ALERTS_OPEN = 'Open admin alerts'
CRASHES_WEEK = 'Phone app crashes this week'

DEFAULT_CARDS = (
    {'label': WAITING_APPROVAL, 'document_type': 'Field Attendance Entry', 'function': 'Count',
     'filters': [['Field Attendance Entry', 'state', 'in', ['Submitted', 'Verified']]]},
    {'label': WAITING_ENGINEER, 'document_type': 'Field Attendance Entry', 'function': 'Count',
     'filters': [['Field Attendance Entry', 'state', '=', 'Pending Verification']]},
    {'label': FACES_WAITING, 'document_type': 'Field Face Capture', 'function': 'Count',
     'filters': [['Field Face Capture', 'state', '=', 'Needs review']]},
    {'label': HR_CHECKS, 'document_type': 'Field Attendance Entry', 'function': 'Count',
     'filters': [['Field Attendance Entry', 'hr_confirmation_required', '=', 1],
                 ['Field Attendance Entry', 'state', '=', 'Submitted']]},
    {'label': EXCEPTIONS_OPEN, 'document_type': 'Field Attendance Exception', 'function': 'Count',
     'filters': [['Field Attendance Exception', 'state', 'in', ['Open', 'Under review']]]},
    {'label': LEAVE_OPEN, 'document_type': 'Leave Application', 'function': 'Count',
     'filters': [['Leave Application', 'status', '=', 'Open'], ['Leave Application', 'docstatus', '=', 0]]},
    {'label': ACTIVE_EMPLOYEES, 'document_type': 'Employee', 'function': 'Count',
     'filters': [['Employee', 'status', '=', 'Active']]},
    {'label': PAID_THIS_MONTH, 'document_type': 'Payment Entry', 'function': 'Sum',
     'aggregate_function_based_on': 'base_paid_amount', 'money': True,
     'filters': [['Payment Entry', 'payment_type', '=', 'Pay'], ['Payment Entry', 'docstatus', '=', 1],
                 ['Payment Entry', 'posting_date', 'Timespan', 'this month']]},
    {'label': ALERTS_OPEN, 'document_type': 'System Alert', 'function': 'Count',
     'filters': [['System Alert', 'status', '=', 'Open']]},
    {'label': CRASHES_WEEK, 'document_type': 'App Crash Report', 'function': 'Count',
     'filters': [['App Crash Report', 'received_at', 'Timespan', 'this week']]},
)

# Which default cards each role sees, in this order. A person with several roles sees each card once.
DEFAULT_ROLE_CARDS = (
    (SUPERVISOR, (WAITING_APPROVAL, WAITING_ENGINEER)),
    (ENGINEER, (WAITING_ENGINEER,)),
    (PROJECT_MANAGER, (WAITING_APPROVAL, FACES_WAITING)),
    (HR_MANAGER, (HR_CHECKS, EXCEPTIONS_OPEN, LEAVE_OPEN, ACTIVE_EMPLOYEES)),
    (HR_USER, (LEAVE_OPEN,)),  # HR confirmations are the HR Head's (HR Manager) under P159
    (ACCOUNTS, (PAID_THIS_MONTH,)),
    (ADMIN, (ALERTS_OPEN, CRASHES_WEEK, EXCEPTIONS_OPEN, PAID_THIS_MONTH)),
)
NEVER_ROLES = ('Guest', 'All')  # a card for these would go to everyone who signs in


def default_rows():
    """The default setting as rows: (role, card, sequence)."""
    return [(role, card, number) for role, cards in DEFAULT_ROLE_CARDS for number, card in enumerate(cards, 1)]


def check_rows(rows, existing_roles=None, existing_cards=None):
    """The setting's rows, or a ValueError: a role and a card in each, each pair once, never Guest or All, and (when
    the site's roles and cards are given, on save) each one exists."""
    seen = set()
    for role, card, _sequence in rows:
        if not role or not card:
            raise ValueError('Each row needs a role and a Number Card.')
        if role in NEVER_ROLES:
            raise ValueError(f'{role} cannot have Cockpit cards: they would go to everyone who signs in.')
        if existing_roles is not None and role not in existing_roles:
            raise ValueError(f'There is no role called {role}.')
        if existing_cards is not None and card not in existing_cards:
            raise ValueError(f'There is no Number Card called {card}.')
        if (role, card) in seen:
            raise ValueError(f'{card} is listed twice for {role}.')
        seen.add((role, card))
    return rows


def parse_methods(text):
    """The admin's allowed methods for Custom cards: one dotted Python path per line, each once, at most 20."""
    methods = tuple(dict.fromkeys(line.strip() for line in str(text or '').replace(',', '\n').splitlines()
                                  if line.strip()))
    if len(methods) > METHODS_MAX:
        raise ValueError(f'List at most {METHODS_MAX} methods.')
    for method in methods:
        if not METHOD.fullmatch(method):
            raise ValueError(f'{method} is not a method path (for example erpnext.module.file.function).')
    return methods


def method_refusal(path, fn, whitelisted, http_methods):
    """Why the admin may not allow this method for a Custom card, or None. It must be a whitelisted function that
    exists and answers GET (the phone calls it with GET), and never one of Frappe's general `frappe.client` calls,
    which read or change any record the person may touch."""
    if path.startswith('frappe.client.') or path == 'frappe.client':
        return f'{path}: the general frappe.client calls are never allowed for a card.'
    if fn is None:
        return f'{path}: there is no such method on this site.'
    if fn not in whitelisted:
        return f'{path}: the method is not whitelisted.'
    if 'GET' not in (http_methods.get(fn) or ()):
        return f'{path}: the method does not answer GET, and the phone reads cards with GET.'
    return None


def cards_for(roles, rows):
    """The card names a person with these roles sees, each once, by the rows' sequence then the rows' order. The
    caller drops the cards the person may not read and only then keeps MAX_CARDS, so an unreadable card never takes a
    place."""
    roles = set(roles or ())
    ordered = sorted(((sequence or 0, index, card) for index, (role, card, sequence) in enumerate(rows)
                      if role in roles), key=lambda item: (item[0], item[1]))
    out = []
    for _sequence, _index, card in ordered:
        if card not in out:
            out.append(card)
    return out


def _filters(text):
    try:
        value = json.loads(text or '[]')
    except ValueError:
        return None
    return value if isinstance(value, (list, dict)) else None


def describe(card, allowed_methods=()):
    """What the phone needs for one card (a dict of the Number Card's fields), or (None, reason) when the phone cannot
    read it. The figure itself is asked from ERPNext with `call` and `args`, as the person: always `get_result`, or a
    Custom card's method only when the admin listed it (`allowed_methods`)."""
    kind = card.get('type') or 'Document Type'
    if kind not in READABLE_TYPES:
        return None, 'report_card'
    dynamic = _filters(card.get('dynamic_filters_json'))
    if dynamic is None or dynamic:
        return None, 'dynamic_filters'
    filters = _filters(card.get('filters_json'))
    if filters is None:
        return None, 'filters_invalid'
    if kind == 'Custom':
        if not card.get('method'):
            return None, 'no_method'
        if card['method'] not in tuple(allowed_methods or ()):
            return None, 'custom_card'
        call, args = card['method'], {'filters': filters}
    else:
        call = GET_RESULT
        args = {'doc': {'name': card.get('name'), 'document_type': card.get('document_type'),
                        'function': card.get('function'),
                        'aggregate_function_based_on': card.get('aggregate_function_based_on') or None,
                        'parent_document_type': card.get('parent_document_type') or None},
                'filters': filters}
    return {'name': card.get('name'), 'label': card.get('label') or card.get('name'), 'type': kind,
            'function': card.get('function') or '', 'currency': card.get('currency') or '',
            'money': bool(card.get('currency')), 'color': card.get('color') or '',
            'show_percentage_stats': bool(card.get('show_percentage_stats')), 'call': call, 'args': args}, None
