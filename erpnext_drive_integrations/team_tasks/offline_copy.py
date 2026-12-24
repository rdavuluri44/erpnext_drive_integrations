"""Which lines of the Desk's Inbox the Windows client may keep in its memory for reading without a connection
(P198, step 1; owner, 24 December 2026: the last-read Inbox and tasks, without pay and amounts; a line that would
show an amount is left out, not shown with a gap).

Decided here, on the server, from what the line is about, and failing closed: what cannot be judged is not kept.

* Kept: the person's own "Needs my decision" and the groups of their own "My work". Never notices, alerts, the team's
  work or what the person gave to others (the phone keeps no notices either).
* Left out: a line about a document type that carries money or pay. The judge is the approvals' own (P238): the pay
  records, the table of money document types with the admin's lines, and any other type with a Currency field in its
  header or lines. A task made from such a document is left out too.
* A title is typed by a person, so a line whose words speak of an amount or of pay is left out as well.

The answer names the lines only; the page sends the words it shows for them (public/team_tasks/inbox.js).
"""
import re

MAX_LINES = 50          # of each list; the Inbox itself shows at most this many decisions
SHOWN = ('title', 'name', 'state', 'site', 'project', 'department')   # the words a kept line can show

_MONEY = r'(?:rs|inr|usd|eur|gbp|aed|rupees?|dollars?|euros?|lakhs?|lacs?|crores?|cr)'
AMOUNT = re.compile(
    r'[₹$€£¥]'                                   # a currency sign, with or without its figure
    r'|\b' + _MONEY + r'\b\.?\s*\d'              # Rs. 500, INR 500
    r'|\d\s*' + _MONEY + r'\b'                   # 500 rupees, 2 lakh, 3cr
    r'|\d\s*/-'                                  # 500/-
    r'|\b\d{1,3}(?:,\d{2,3})+\b'                 # 1,50,000
    r'|\b\d+(?:\.\d+)?k\b'                       # 25k
    r'|\b\d+\.\d{2}\b', re.IGNORECASE)           # 1500.50
PAY = re.compile(r'\b(?:salar(?:y|ies)|pay|paid|pays|payslips?|payments?|payroll|payable|wages?|bonus(?:es)?|'
                 r'incentives?|gratuity|ctc|amounts?)\b', re.IGNORECASE)


def speaks_of_money(text):
    """Whether a line's words name an amount or pay."""
    text = str(text or '')
    return bool(AMOUNT.search(text) or PAY.search(text))


def carries_money(doctype):
    """Whether a document type carries money or pay; true for one that cannot be judged."""
    try:
        import frappe
        from erpnext_drive_integrations.notifications import approvals, rules
        if not doctype or doctype in rules.PAY_DOCTYPES or doctype in rules.AMOUNTS:
            return True
        if doctype in rules.NOT_MONEY:
            return False
        if approvals.amount_table().get(doctype):   # a type the admin added
            return True
        return rules.judged_amount(*approvals._field_types(frappe.get_meta(doctype)))[1]
    except Exception:  # noqa: BLE001 - not judged: not kept
        return True


def lines(decide, groups, money=carries_money):
    """{'inbox': [keys of decisions], 'tasks': [names of own tasks]} that may be kept."""
    judged = {}

    def ok(item, *doctypes):
        for doctype in doctypes:
            if doctype not in judged:
                judged[doctype] = bool(money(doctype))
            if judged[doctype]:
                return False
        return not any(speaks_of_money(item.get(field)) for field in SHOWN)

    inbox = [item['key'] for item in decide or () if item.get('key') and ok(item, item.get('doctype'))]
    tasks = []
    for found in (groups or {}).values():
        for task in found:
            about = [task['source_doctype']] if task.get('source_doctype') else []
            if task.get('name') and task['name'] not in tasks and ok(task, *about):
                tasks.append(task['name'])
    return {'inbox': inbox[:MAX_LINES], 'tasks': tasks[:MAX_LINES]}
