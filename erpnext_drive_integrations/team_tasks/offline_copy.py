"""Which lines of the Desk's Inbox the Windows client, or a thin client, may keep in its memory for reading without a connection
(P198, step 1; owner, 24 December 2026: the last-read Inbox and tasks, without pay and amounts; a line that would
show an amount is left out, not shown with a gap).

Decided here, on the server, from what the line is about, and failing closed: what cannot be judged is not kept.

* Kept: the person's own "Needs my decision" and the groups of their own "My work". Never notices, alerts, the team's
  work or what the person gave to others (the phone keeps no notices either).
* Left out: a line about a document type that carries money or pay. The judge is the approvals' own (P238): the pay
  records, the table of money document types with the admin's lines, and any other type with a Currency field in its
  header or lines. A task made from such a document is left out too.
* A title is typed by a person, so a line whose words speak of an amount or of pay is left out as well. Four or more
  digits are an amount, however they are separated, unless they are a full date, a month or financial year, a time or a
  record's ID; a bare year is not told from an amount, so it is one. So are 5L, 2.5cr, 10k, a scale in words ("twelve
  thousand"), and any number beside a word of money ("advance", "loan", "release"). A title in another script than
  Latin cannot be judged here and is left out. Harmless titles that drop out this way are accepted (security review,
  24 December 2026). Words can always say an amount in a way no rule knows; this is a filter, not a proof.

The answer names the lines only; the page sends the words it shows for them (public/team_tasks/inbox.js).
"""
import re
import unicodedata

MAX_LINES = 50          # of each list; the Inbox itself shows at most this many decisions
SHOWN = ('title', 'name', 'state', 'site', 'project', 'department')   # the words a kept line can show

def _word(words):
    """The words, not inside a longer word; a digit or an underscore beside them does not hide them."""
    return r'(?<![a-z])(?:' + words + r')(?![a-z])'


_CURRENCY = (r'rs|inr|usd|eur|gbp|aed|sar|rupees?|rupaye|rupay|rupiya|dollars?|euros?|pounds?|dirhams?|riyals?|paise|bucks')
_SCALE = (r'hundreds?|thousands?|lakhs?|laks?|lacs?|lkhs?|crores?|karod|karor|millions?|billions?|hazaa?r|hajaa?r')
_UNIT = r'ks?|ls?|lk|lpa|cr|crs|m|mn|mio|mil|bn|grand|thou|peti|khokha|' + _SCALE + '|' + _CURRENCY
_SPELLED = (r'one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|'
            r'eighteen|nineteen|twenty|thirty|forty|fourty|fifty|sixty|seventy|eighty|ninety|half|quarter')
AMOUNT = re.compile(
    r'[$€£¥₹]'                                            # a currency sign, with or without its figure
    r'|' + _word(_CURRENCY + '|' + _SCALE) +              # rupees, thousand: with or without a figure
    r'|(?<![a-z])re\.?\s*\d'                              # Re 1
    r'|\d[\W_]*(?:' + _UNIT + r')(?![a-z])'               # 5L, 2.5 cr, 10k, 5-lakh
    r'|\d(?:k|l|cr)(?:' + _CURRENCY + r')(?![a-z])'       # 5Lrs
    r'|\dkp[am](?![a-z])'                                 # 25kpm
    r'|(?:\d|' + _SPELLED + r')[\W_]*(?:lakh|lac|crore|hundred|thousand|million|rupee)'   # 5lakhrupees, fivelakh
    r'|\d[\W_]*(?:per|each|only)(?![a-z])|\d\s*/\s*[a-z]|[@=]\s*\d'                      # 450 per bag, 500/day, @450
    r'|' + _word(_SPELLED) + r'[\W_]*(?:' + _UNIT + r')(?![a-z])'   # five L, ten k
    r'|\d\s*/\s*[-=]'                                     # 500/-
    r'|\d[\d.]*e\+?\d'                                    # 1e5
    r'|(?<![\d.])\d+\.\d{2}(?![\d.])', re.IGNORECASE)     # 150.50
PAY = re.compile(_word(r'salar(?:y|ies)|pay|paid|pays|paying|payslips?|payments?|payroll|payables?|wages?|bonus(?:es)?|'
                       r'incentives?|gratuity|ctc|amounts?|amt'), re.IGNORECASE)
_NUMBER = re.compile(r'\d|' + _word(_SPELLED), re.IGNORECASE)
MONEY_WORD = re.compile(_word(          # with any number in the same title
    r'advances?|adv|loans?|releas(?:e|es|ed|ing)|refund\w*|rents?|fees?|costs?|costing|prices?|rates?|budgets?|bills?|'
    r'invoices?|expenses?|reimburse\w*|deposit\w*|fines?|penalt(?:y|ies)|quotes?|quotations?|cash|settle\w*|transfer\w*|'
    r'dues|owes?|owed|lend|lent|borrow\w*|collect\w*|recover\w*|values?|worth|totals?|balances?|credit\w*|debit\w*|emi|'
    r'tds|gst|tax(?:es)?|stipends?|allowances?|commissions?|retention|imprest|petty|cheques?|disburse\w*|sanction\w*|'
    r'remit\w*|donat\w*|buy|bought|purchase\w*|hike|increment|token|instal\w*|withdraw\w*|give|gave|hand over|funds?|money'),
    re.IGNORECASE)
_DUE = re.compile(_word('due'), re.IGNORECASE)   # "due 24 Dec" is a date, "500 due" is not

# What is taken out before digits are counted. Nothing that touches another figure is taken out.
_MONTH = (r'(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|'
          r'nov(?:ember)?|dec(?:ember)?)')
_YEAR, _DAY, _MM = r'20[23]\d', r'(?:0?[1-9]|[12]\d|3[01])', r'(?:0?[1-9]|1[0-2])'
_ALONE, _END = r"(?<![\w.,:/'-])(?<!\d )", r"(?![\w/'-])(?![\s.,:]*\d)"
TIME = re.compile(_ALONE + r'(?:[01]?\d|2[0-3]):[0-5]\d' + _END)
DATE = re.compile(_ALONE + '(?:' + '|'.join((
    _YEAR + '-' + _MM + '-' + _DAY,                                         # 2026-12-24
    _DAY + r'(?P<s>[-/.])' + _MM + r'(?P=s)' + _YEAR,                       # 24/12/2026
    _DAY + r'(?:st|nd|rd|th)?[ -]' + _MONTH + r',?[ -]' + _YEAR,            # 24 Dec 2026
    _MONTH + r'[ -]' + _DAY + r'(?:st|nd|rd|th)?,? ' + _YEAR,               # Dec 24, 2026
    _MONTH + r'[ -]' + _YEAR,                                               # Dec 2026
    _DAY + r'[ -]' + _MONTH,                                                # 24 Dec
    r'fy ?' + _YEAR + r'(?:-\d\d)?')) + ')' + _END, re.IGNORECASE)          # FY 2026-27
SPAN = re.compile(_ALONE + r'20([23]\d)-(\d\d)' + _END)                     # 2026-27, only when the years follow
ID = re.compile(_ALONE + r'[A-Z]{2,}(?:-[A-Z]{2,})*-(?:' + _YEAR + r'-)?0\d{2,4}' + _END)   # HR-LAP-2026-00012
_OWN_ID = re.compile(r'TASK-\d{5,7}|[A-Z]{2,}(?:-[A-Z]{2,})*-' + _YEAR + r'-\d{4,6}')
_DIGITS = re.compile(r'\d(?:[\W_]*\d)*')


def _plain(text):
    """The words as a reader sees them: one form for each letter and digit, nothing invisible, single spaces."""
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(c for c in text if unicodedata.category(c) not in ('Cf', 'Mn', 'Me', 'Cc') or c in '\t\n\r')
    text = ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
    for _ in range(4):   # 5OOO, 5,OOO, 1O,OOO
        text = re.sub(r'(?<=\d)([.,]?)([oO]{2,}|[oO](?![a-zA-Z]))', lambda m: m[1] + '0' * len(m[2]), text)
    return ' '.join(text.split())


def _unreadable(text):
    """A letter of another script, or a figure that is not a digit: not judged here."""
    return any((c.isalpha() and not unicodedata.name(c, '').startswith('LATIN')) or (c.isnumeric() and not c.isdecimal())
               for c in text)


def speaks_of_money(text):
    """Whether a line's words name an amount or pay, or cannot be judged."""
    raw = str(text or '')
    text = _plain(raw)
    if _unreadable(unicodedata.normalize('NFKC', raw)) or _unreadable(text) or AMOUNT.search(text) or PAY.search(text) \
            or (MONEY_WORD.search(text) and _NUMBER.search(text)):
        return True
    for known in (TIME, DATE, ID):
        text = known.sub(' x ', text)
    text = SPAN.sub(lambda m: ' x ' if int(m[2]) == int(m[1]) + 1 else m[0], text)
    return bool((_DUE.search(text) and _NUMBER.search(text))
                or any(sum(c.isdigit() for c in run) >= 4 for run in _DIGITS.findall(text)))


def _own_id(item, text):
    """The record's own ID from its series, shown where it has no title; not a name a person typed."""
    return text == item.get('name') and bool(_OWN_ID.fullmatch(str(text))) and not (
        PAY.search(text) or MONEY_WORD.search(text) or AMOUNT.search(text))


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
        # the ID is shown only where there is no title (inbox.js)
        shown = [item.get(field) for field in SHOWN if field != 'name' or not item.get('title')]
        return not any(speaks_of_money(text) and not _own_id(item, text) for text in shown)

    inbox = [item['key'] for item in decide or () if item.get('key') and ok(item, item.get('doctype'))]
    tasks = []
    for found in (groups or {}).values():
        for task in found:
            about = [task['source_doctype']] if task.get('source_doctype') else []
            if task.get('name') and task['name'] not in tasks and ok(task, *about):
                tasks.append(task['name'])
    return {'inbox': inbox[:MAX_LINES], 'tasks': tasks[:MAX_LINES]}
