"""The calls of the outside access (P414).

For the outside reader, and the only ones open to such an account (guards.CALLS): `mine`, `still`, `records`, `totals`, `record`, `ledger`,
`attachment`, and for their own notes `notes`, `note_keep`, `note_drop`. No call gives a file, a print or a table (owner, 29 December 2026). Each takes the access from the session, never from the caller, and writes down what was opened.
For the company: `ask`, `question`, `withdraw`, `stop`, `invite_again`, `release`, `cases`.
A yes is given on the key phone with its signature, never here: `question` only draws the code the phone scans (custom_hr/computer_changes.py).
`invite_again` and `release` pass the guard of every approval. `stop` and `withdraw` only take something away and work at once, on every
signed-in device.
"""
import base64

import frappe

from erpnext_drive_integrations.custom_hr import presence
from erpnext_drive_integrations.custom_hr.computer_changes import limited
from erpnext_drive_integrations.outside_access import guards, notes as own, pages, readers, reading, rules, service


# ---------- the outside reader ----------

def _open():
    mine = guards.here()
    doc = frappe.get_doc(rules.CASE, mine['case'])
    return mine, [row.project for row in doc.projects], doc.kinds.split()


_note = guards.note


def _answer(mine, work, about=None, record=None, **values):
    """What `work` answers; a refusal is written down before it is said."""
    try:
        return work()
    except rules.Refused as error:
        frappe.db.rollback()
        _note(mine, 'refused', about, record, code=error.code)
        frappe.db.commit()
        guards.refuse(error.code, **values)


def _most():
    return readers.setting('outside_report_rows')


def _number(value, least, most):
    try:
        value = int(value or 0)
    except (TypeError, ValueError, OverflowError):
        raise rules.Refused('outside_closed') from None
    if not least <= value <= most:
        raise rules.Refused('outside_closed')
    return value


@frappe.whitelist(methods=['POST'])
def mine():
    """What the page needs: until when, which projects and kinds, the limits, whom to ask for a print or a file."""
    from erpnext_drive_integrations.custom_hr import ownership
    mine, projects, kinds = _open()
    asked = frappe.db.get_value(rules.CASE, mine['case'], 'asked_by')
    return {'person': mine['user'], 'ends': mine['ends'], 'last_day': str(frappe.db.get_value(rules.CASE, mine['case'], 'last_day')), 'projects': projects,
            'kinds': kinds, 'lists': rules.doctypes(kinds), 'rows': _most(), 'ask': ownership.full_name(asked),
            'idle': readers.setting('outside_idle_minutes') if mine.get('office') else 0}


@frappe.whitelist(methods=['POST'])
def still():
    """The page asks once a minute whether it may still show what it shows; after a stop or an end the door refuses it."""
    return {'ends': guards.here()['ends']}


@frappe.whitelist(methods=['POST'])
def records(doctype=None, first=None, last=None, text=None, start=0, sort='day', down=True, only=None):
    mine, projects, kinds = _open()

    def work():
        found = reading.records(doctype, projects, kinds, first, last, text, _number(start, 0, 1_000_000), sort=sort, down=bool(down), only=only)
        _note(mine, 'list', doctype, rows=len(found['items']))
        return found
    return _answer(mine, work, doctype)


@frappe.whitelist(methods=['POST'])
def totals(doctype=None, by=None, first=None, last=None, text=None):
    mine, projects, kinds = _open()

    def work():
        found = reading.totals(doctype, by, projects, kinds, _most(), first, last, text)
        _note(mine, 'totals', doctype, rows=len(found))
        return {'items': found}
    return _answer(mine, work, doctype, rows=_most())


@frappe.whitelist(methods=['POST'])
def record(doctype=None, name=None):
    mine, projects, kinds = _open()

    def work():
        seen = reading.record(doctype, name, projects, kinds)
        seen['attachments'] = reading.attachments(doctype, seen)
        _note(mine, 'record', doctype, seen['head']['name'])
        return seen
    return _answer(mine, work, doctype, name)


@frappe.whitelist(methods=['POST'])
def ledger(first=None, last=None, project=None):
    mine, projects, kinds = _open()

    def work():
        found = reading.ledger(projects, kinds, _most(), first, last, project)
        _note(mine, 'ledger', 'GL Entry', rows=found['total'])
        return found
    return _answer(mine, work, 'GL Entry', rows=_most())


@frappe.whitelist(methods=['POST'])
def attachment(doctype=None, name=None, file=None, page=0):
    """One page of one attachment as a picture inside the answer: there is no address that would give the file."""
    mine, projects, kinds = _open()

    def work():
        seen = reading.record(doctype, name, projects, kinds)
        if not isinstance(file, str) or file not in {each['file'] for each in reading.attachments(doctype, seen)}:
            raise rules.Refused('outside_closed')
        doc = frappe.get_doc('File', file)
        data = pages.read(doc.get_full_path(), (frappe.get_site_path('private', 'files'), frappe.get_site_path('public', 'files')))
        picture, count = pages.page(data, _number(page, 0, 10_000), _whose(mine))
        _note(mine, 'attachment', doctype, f"{seen['head']['name']} {doc.file_name}")
        return {'picture': 'data:image/jpeg;base64,' + base64.b64encode(picture).decode(), 'pages': count}
    return _answer(mine, work, doctype, name)


def _whose(mine):
    """Over every page of a file: who looks at it, and when by the site's clock."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return f"{mine['user']} - {datetime.fromtimestamp(readers.clock(), ZoneInfo(frappe.utils.get_system_timezone())):%d.%m.%Y %H:%M}"


@frappe.whitelist(methods=['POST'])
def notes():
    mine, _projects, _kinds = _open()
    return {'items': own.of(mine['user']), 'most': rules.MOST_NOTES, 'longest': rules.NOTE_LONGEST}


@frappe.whitelist(methods=['POST'])
def note_keep(text=None, name=None, doctype=None, record=None):
    """A new note, tied to a record or a list this person may see; with `name` other words for one of their own."""
    mine, projects, kinds = _open()
    return _answer(mine, lambda: {'name': own.keep(mine, projects, kinds, text, name, doctype, record)}, 'note', most=rules.MOST_NOTES, longest=rules.NOTE_LONGEST)


@frappe.whitelist(methods=['POST'])
def note_drop(name=None):
    mine, _projects, _kinds = _open()
    return _answer(mine, lambda: {'name': own.drop(mine['user'], name)}, 'note')


# ---------- the company ----------

@frappe.whitelist(methods=['POST'])
def ask(people=None, firm=None, projects=None, kinds=None, first=None, last=None, reason=None, reads_on=None):
    return {'name': service.ask(people, firm, projects, kinds, first, last, reason, reads_on)}


@frappe.whitelist(methods=['POST'])
@limited(30, 'POST')
def question(name=None):
    """The yes of the head or of an administrator, as a QR code on their computer for the app on their key phone; `computer_change_status` and
    `computer_change_cancel` follow it."""
    return service.question(name)


@frappe.whitelist(methods=['POST'])
def withdraw(name=None):
    service.withdraw(name)
    return {'code': 'done'}


@frappe.whitelist(methods=['POST'])
def stop(name=None):
    """A no to a request that waits, or the end of an access that runs. It only takes away, so it needs no signature. `code`: done, or
    signin_service_follows when the access is closed here and the sign-in service did not answer."""
    return {'code': 'done' if service.stop(name) else 'signin_service_follows'}


@frappe.whitelist(methods=['POST'])
def invite_again(name=None, person=None):
    presence.guard('approve', rules.CASE, name)
    service.invite_again(name, person)
    return {'code': 'done'}


@frappe.whitelist(methods=['POST'])
def release(person=None):
    presence.guard('approve')
    service.release(person)
    return {'code': 'done'}


@frappe.whitelist(methods=['GET'])
def accounts():
    """For an administrator: how many accounts have no staff record, by kind; no name and no address (account_names.without_record)."""
    from erpnext_drive_integrations.custom_hr import account_names
    service._administrator()
    return account_names.without_record(readers.everybody())


@frappe.whitelist(methods=['GET'])
def cases():
    """What this person asked for, what waits for their yes, and what runs in their department; for an administrator what runs anywhere."""
    from erpnext_drive_integrations.custom_hr import administrators
    user = service._staff()
    admin = any(service._same(user, each) for each in administrators.holders())
    found = []
    for row in frappe.get_all(rules.CASE, fields=['name', 'firm', 'department', 'state', 'first_day', 'last_day', 'reason', 'kinds', 'asked_by', 'confirmed_by', 'approved_by'],
                              order_by='creation desc', limit=500):
        head, own = service.is_head(user, row['department']), service._same(user, row['asked_by'])
        if not (head or own or admin and row['state'] != rules.ASKED):
            continue
        doc = frappe.get_doc(rules.CASE, row['name'])
        answers = head if row['state'] == rules.ASKED else admin and not own and not service._same(user, row['confirmed_by']) if row['state'] == rules.CONFIRMED else False
        found.append({**row, 'kinds': row['kinds'].split(), 'people': [each.user for each in doc.people], 'projects': [each.project for each in doc.projects],
                      'may_answer': bool(answers), 'may_withdraw': own and row['state'] in rules.WAITING, 'may_stop': (head or admin) and row['state'] == rules.APPROVED})
    return {'items': found, 'days': readers.setting('outside_days'), 'days_most': readers.setting('outside_days_most'), 'kinds': list(rules.KINDS)}
