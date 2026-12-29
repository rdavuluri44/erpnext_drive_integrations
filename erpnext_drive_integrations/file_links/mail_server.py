"""The mail server's question for one hand-over of a mail with files (P182): which lines go into it? Asked by its filter
(`integrations/mail/filter/`) before the mail is signed. The contract is section 7 of docs/guides/files-and-links.md.

* Only the mail server may ask: its own key, and only from its addresses (`mail_calls.py`).
* The sender is the account the mail server signed in, never what the mail says. The reference belongs to one sending
  address, one Message-ID and one list of hand-overs, so nobody places another person's file.
* The same question gives the same answer: the links were made by `mail_sending.prepare`; this only reads them, and notes when
  it was asked.
* The answer holds the links. Nothing of it is logged.
"""
import json
from datetime import timedelta

import frappe
from frappe.utils import get_datetime, get_url, now_datetime

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.file_links import (erp_mail_rules, kept_files, mail_calls, mail_rules, mail_sending, mail_sending_rules as mails,
                                                   rules, service, times, who_opens)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
def lines():
    """{ok: true, replace: {text: {find, put}, html: {find, put}}, swap: [{find, put}]} or {ok: false, code, retry}. Codes:
    not_available, reference_unknown, recipients_differ, reference_ended, full_copy_refused, busy. For a full copy: {ok: true}."""
    # The hand-overs of one mail may be asked for at the same moment, and every question notes that it was asked.
    return mail_calls.answer(lambda question: service.again(lambda: _lines(question), times=5))


def _no(code):
    return {'ok': False, 'code': code, 'retry': False}


def _lines(question):
    if not service.feature_on():
        return _no('not_available')
    if question.get('full_copy'):
        return _full_copy(question)
    values = service.settings()
    if not values['mail_put_links']:
        return _no('not_available')
    token = rules.read_token(question.get('reference'))
    name = token and frappe.db.get_value(mails.SENDING, {'token_digest': mail_sending.digest_of(token)}, 'name')
    if not name:
        return _no('reference_unknown')
    # Two questions for one mail come one after the other. Nothing is written yet, and what was read must not be older than the lock: the
    # database refuses to lock a row that changed since.
    frappe.db.rollback()
    doc = frappe.get_doc(mails.SENDING, name, for_update=True)
    if (str(question.get('from') or '').strip().lower() != doc.from_address
            or str(question.get('message_id') or '').strip().strip('<>') != doc.message_id
            or not _may_send(doc, question.get('sender'))):
        return _no('reference_unknown')
    wanted, now = mails.key(_people(question)), times.utc_now()
    one = next((row for row in mail_sending.hand_overs(doc.name, locked=True) if mails.key(rules.lines(row.recipients)) == wanted), None)
    if not one:
        return _no('recipients_differ')
    if doc.state != mails.OPEN or now > get_datetime(doc.until_utc) or one.state == mails.NOT_SENT:
        return _no('reference_ended')
    answer = _answer(doc, one)
    if one.inside:
        # It leaves now, so these colleagues may open its files. A repeat of the question changes nothing.
        who_opens.sent_to(frappe.get_all(rules.DOCTYPE, filters={'mail_hand_over': one.name}, pluck='name'), rules.lines(one.recipients))
    if one.state == mails.OPEN:
        one.state = mails.WAITING
    one.asked_utc = one.asked_utc or now
    one.last_asked_utc = now
    mail_sending.write(one)
    if not doc.first_asked_utc:
        doc.first_asked_utc = now
        mail_sending.write(doc)
    return answer


def _people(question):
    found = question.get('recipients')
    return [str(one) for one in found] if isinstance(found, list) else []


def login_of(user):
    """The mail login of one of our people: from the private table, else their own address."""
    return str((frappe.conf.get('cloud_mail_logins') or {}).get(user) or user).strip().lower()


def _may_send(doc, sender):
    """From a person's own address only their own mail login; for a shared mailbox the mail server names the mailbox's account and
    has checked who may use it."""
    sender, own = str(sender or '').strip().lower(), login_of(doc.user)
    mine = {own, str(doc.user).lower(), str(frappe.db.get_value('User', doc.user, 'email') or '').strip().lower()}
    return bool(sender) and (sender == own or doc.from_address not in mine)


def _answer(doc, one):
    inside, items, by_name = bool(one.inside), [], {}
    pairs = []
    if one.swaps:
        from frappe.utils.password import decrypt
        pairs = json.loads(decrypt(one.swaps))
    swapped = {link for _, link in pairs}
    for name in frappe.get_all(rules.DOCTYPE, filters={'mail_hand_over': one.name}, order_by='creation asc', pluck='name'):
        link = frappe.get_doc(rules.DOCTYPE, name)
        token = rules.token(service.secret(), link.token_seed)
        by_name[name] = kept_files.address(token) if inside else rules.address_of(get_url(), token)
        if name in swapped:
            continue
        items.append({'file_name': link.file_name, 'size': link.size, 'address': by_name[name], 'needs_code': bool(link.needs_code),
                      'valid_text': '' if inside else rules.valid_text(int(link.days or 0), times.shown(link)), 'for': []})
    files = json.loads(doc.files or '[]')
    return {'ok': True, 'replace': {
        'text': {'find': mails.block_text(files), 'put': mail_rules.links_text(items) if items else ''},
        'html': {'find': mails.block_html(files, doc.name), 'put': mail_rules.links_html(items) if items else ''}},
        'swap': [{'find': kept_files.address(ident), 'put': by_name[link]} for ident, link in pairs if link in by_name]}


# ---------- a full copy for a legal reason ----------

def _full_copy(question):
    """The one mail that may carry its files: only as its record says (`mail_links.full_copy`)."""
    name, files = str(question.get('full_copy') or ''), question.get('attachments')
    row = mail_rules.POINTER_NAME.fullmatch(name) and frappe.db.get_value(
        mail_rules.FULL_COPY, name, ['sent_by', 'sent_at', 'sent_through', 'recipients', 'files'], as_dict=True)
    people = {one.strip().lower() for one in _people(question)}
    if (not row or str(question.get('sender') or '').strip().lower() not in _logins(name, row)
            or get_datetime(row.get('sent_at')) < now_datetime() - timedelta(hours=service.settings()['mail_file_send_hours'])
            or not people or not people <= {one.lower() for one in rules.lines(row.get('recipients'))}
            or not isinstance(files, list) or not all(isinstance(one, dict) for one in files)
            or not erp_mail_rules.as_recorded([(one.get('size'), one.get('sha256')) for one in files], row.get('files'))):
        return _no('full_copy_refused')
    return {'ok': True}


def _logins(name, record):
    """Who may send this full copy: the person it names; one of the ERP's own mails only the mail login the ERP sends that mail with."""
    if record.get('sent_through') != mail_rules.THROUGH_ERP:
        return [login_of(record.get('sent_by'))]
    return [login for login in frappe.get_all(erp_mail_rules.MAIL, filters={'full_copy': name}, pluck='sent_as') if login]
