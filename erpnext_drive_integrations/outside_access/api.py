"""The calls of the outside access (P409).

For the outside reader, and the only ones open to such an account (guards.CALLS): `mine`, `records`, `record`, `ledger`, `attachment`,
`take_out`. Each takes the access from the session, never from the caller, and writes down what was opened.
For the company: `ask`, `question`, `withdraw`, `stop`, `invite_again`, `release`, `cases`.
A yes is given on the key phone with its signature, never here: `question` only draws the code the phone scans (custom_hr/computer_changes.py).
`invite_again` and `release` pass the guard of every approval. `stop` and `withdraw` only take something away and work at once, on every
signed-in device.
"""
import base64
import csv
import io

import frappe

from erpnext_drive_integrations.custom_hr import presence
from erpnext_drive_integrations.custom_hr.computer_changes import limited
from erpnext_drive_integrations.outside_access import guards, pages, readers, reading, rules, service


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
    except (TypeError, ValueError):
        raise rules.Refused('outside_closed') from None
    if not least <= value <= most:
        raise rules.Refused('outside_closed')
    return value


@frappe.whitelist(methods=['POST'])
def mine():
    """What the page needs: until when, which projects and kinds, the limits."""
    mine, projects, kinds = _open()
    return {'person': mine['user'], 'ends': mine['ends'], 'last_day': str(frappe.db.get_value(rules.CASE, mine['case'], 'last_day')), 'projects': projects,
            'kinds': kinds, 'lists': rules.doctypes(kinds), 'rows': _most(), 'takes_left': max(0, readers.setting('outside_takes_per_day') - _taken(mine))}


@frappe.whitelist(methods=['POST'])
def records(doctype=None, first=None, last=None, text=None, start=0):
    mine, projects, kinds = _open()

    def work():
        found = reading.records(doctype, projects, kinds, first, last, text, _number(start, 0, 1_000_000))
        _note(mine, 'list', doctype, rows=len(found['items']))
        return found
    return _answer(mine, work, doctype)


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
        if file not in {each['file'] for each in reading.attachments(doctype, seen)}:
            raise rules.Refused('outside_closed')
        doc = frappe.get_doc('File', file)
        data = pages.read(doc.get_full_path(), (frappe.get_site_path('private', 'files'), frappe.get_site_path('public', 'files')))
        picture, count = pages.page(data, _number(page, 0, 10_000), mine['user'])
        _note(mine, 'attachment', doctype, f"{seen['head']['name']} {doc.file_name}")
        return {'picture': 'data:image/jpeg;base64,' + base64.b64encode(picture).decode(), 'pages': count}
    return _answer(mine, work, doctype, name)


def _taken(mine):
    from datetime import datetime, time
    from zoneinfo import ZoneInfo
    zone = ZoneInfo(frappe.utils.get_system_timezone())
    midnight = int(datetime.combine(datetime.fromtimestamp(readers.clock(), zone).date(), time(), zone).timestamp())
    return frappe.db.count(rules.EVENT, {'user': mine['user'], 'act': ['in', ['print', 'export']], 'at': ['>=', midnight]})


@frappe.whitelist(methods=['POST'])
def take_out(how=None, doctype=None, first=None, last=None, text=None, project=None):
    """A list or the ledger to print (`rows`) or as a table (`table`, CSV). Counted; above the rows or the count of the day refused."""
    mine, projects, kinds = _open()
    most, times = _most(), readers.setting('outside_takes_per_day')

    def work():
        if how not in ('print', 'export'):
            raise rules.Refused('outside_closed')
        # One at a time for a person, so that two at once do not both count as the last one.
        frappe.db.sql(f'SELECT `name` FROM `tab{rules.PERSON}` WHERE `parent`=%s AND `user`=%s FOR UPDATE', (mine['case'], mine['user']))
        if _taken(mine) >= times:
            raise rules.Refused('no_more_today')
        if doctype == 'GL Entry':
            found = reading.ledger(projects, kinds, most, first, last, project)
        else:
            found = reading.records(doctype, projects, kinds, first, last, text, 0, most + 1)
            if found['total'] > most:
                raise rules.Refused('too_many_rows')
        _note(mine, how, doctype, rows=found['total'])
        if how == 'print':
            return {'rows': found['items'], 'person': mine['user']}
        out = io.StringIO()
        fields = list(found['items'][0]) if found['items'] else []
        writer = csv.writer(out)
        writer.writerow(fields)
        writer.writerows([rules.cell(row[field]) for field in fields] for row in found['items'])
        return {'table': out.getvalue()}
    return _answer(mine, work, doctype, rows=most, count=times)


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
