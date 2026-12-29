"""May this person open this file now? One answer for every file that travels by mail (owner, 29 December 2026; replaces "any signed-in
colleague with the link" of 26 December):

* `KEPT`, a file kept here (Kept Mail File): it came in a mail, or a sender uploaded it through our link. It opens for who has a
  mailbox its mail arrived in, or a mailbox it was sent on to by mail by somebody who could open it.
* `SENT`, a file a colleague or the ERP sent by mail (File Link). It opens for the sender, for who has a mailbox it was sent to, and for
  who has one it was sent on to in the same way. The link of an outside recipient follows the same mail's link for our own people, when
  there is one: who got the file with that mail may open it behind either. The ERP also names the colleague it wrote to (`person`),
  whatever their address; a payslip opens for nobody else (`person_only`).

A mailbox is its id and the moment it was made (`mail_boxes.py`): an address given to somebody new opens nothing old. What was sent before
this rule is looked up once, right after the deploy (`settle_old`); until then the answer is "try again". A link alone, for example one
pasted in Chat, opens nothing. Files sent in Chat are not asked about here: they follow the chat's members.
Whether the person is one of ours at all, and whether the link still stands, the caller asks.
Guide: docs/guides/files-in-mail.md. Written with AI assistance (Claude).
"""
import json
import time

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.file_links import kept_files, mail_boxes, request_rules as asks, rules

KEPT, SENT = 'kept', 'sent'
NO, AGAIN = 'no_access', 'mailbox_unknown'      # AGAIN: nobody can say it at the moment


def may_open(kind, name, user, person=None):
    """None: yes. Else a code: `no_access`, or `mailbox_unknown` (to be tried again)."""
    if kind == SENT and frappe.db.has_column(rules.DOCTYPE, 'person'):
        sent = frappe.db.get_value(rules.DOCTYPE, name, ['person', 'person_only'], as_dict=True) or {}
        if sent.get('person') and sent.get('person') == user:
            return None
        if int(sent.get('person_only') or 0):
            return NO           # a payslip: neither its sender nor who has the mailbox
    texts, sender = _texts(kind, name)
    if texts is None:
        return NO
    if sender and sender == user:
        return None
    try:
        return None if (person or mail_boxes.Person(user)).has(*texts) else NO
    except mail_boxes.Unknown:
        return AGAIN


def may_open_many(pairs, user):
    """{name: None or a code} for [(kind, name)], with one look at the person's mailboxes."""
    person = mail_boxes.Person(user)
    return {name: may_open(kind, name, user, person) for kind, name in pairs}


def _texts(kind, name):
    """((the mail's mailboxes, the file's own), the sender), as `mail_boxes.Person.has` takes them; (None, None): no such file."""
    if kind == SENT:
        row = frappe.db.get_value(rules.DOCTYPE, _holder(name), ['made_by', 'made_at', 'recipients', 'chat_room', 'sent_through', 'boxes'], as_dict=True)
        if not row or _of_a_chat(row):
            return None, None
        return ('', row.get('boxes') or _older(row, 'made_at')), row.get('made_by')
    if kind != KEPT:
        raise ValueError('kind')
    row = frappe.db.get_value(asks.KEPT, name, ['request', 'boxes'], as_dict=True)
    mail = row and _mail(row.get('request'))
    return ((mail, row.get('boxes')), None) if mail else (None, None)


def _of_a_chat(row):
    """A file sent in Chat follows its room's members (`inside.py`). One between two people names no room, only how it was sent."""
    return bool(row.get('chat_room')) or row.get('sent_through') == 'Chat'


def _holder(name):
    """The link whose record says who of us may open the file: of an outside recipient's link the one for our own people in the same mail."""
    row = frappe.db.get_value(rules.DOCTYPE, name, ['inside_only', 'mail_sending', 'file_id', 'sha256'], as_dict=True)
    if not row or int(row.get('inside_only') or 0) or not row.get('mail_sending'):
        return name
    return frappe.db.get_value(rules.DOCTYPE, {'mail_sending': row.get('mail_sending'), 'inside_only': 1, 'file_id': row.get('file_id'),
                                               'sha256': row.get('sha256')}, 'name') or name


def begin(recipients, in_mail):
    """The fields of a new link. In a mail nobody but the sender has it until the mail leaves (`sent_to`); any other is with its recipients now."""
    ours = [] if in_mail else _ours(recipients or ())
    return {'boxes': mail_boxes.fresh(ours, time.time()), 'boxes_wait': int(bool(ours))}


def _mail(request):
    row = frappe.db.get_value(asks.DOCTYPE, request, ['boxes', 'recipients', 'noticed_at'], as_dict=True)
    return row and (row.get('boxes') or _older(row, 'noticed_at'))


def _older(row, field):
    """A record from before this rule that `settle_old` has not seen yet: nobody can say it now. An address is not looked up at an
    opening: by then it may be somebody else's."""
    return mail_boxes.OLD


def _from_before(row, field, domains=None):
    """A record from before this rule: its recipients of ours, as their addresses were at that time."""
    age = (now_datetime() - get_datetime(row.get(field))).total_seconds() if row.get(field) else 0
    return mail_boxes.fresh(_ours([*rules.lines(row.get('recipients')), row.get('recipient_email') or ''], domains), time.time() - age)


def _ours(addresses, domains=None):
    from erpnext_drive_integrations.file_links import file_requests
    domains, found = file_requests.our_domains() if domains is None else domains, [str(a).strip().lower() for a in addresses]
    return [a for a in dict.fromkeys(found) if rules.EMAIL.fullmatch(a) and asks.domain(a) in domains]


# ---------- who gets it ----------

def sent_to(names, addresses):
    """These links for our own people leave now, in a mail to these addresses. For the mail server's question, not before: a mail
    that never left lets nobody in. The same again changes nothing."""
    for name in names:
        _add(frappe.get_doc(rules.DOCTYPE, name, for_update=True), addresses, None)


def settle_old():
    """Once, right after the deploy (`patches/old_file_mailboxes.py`): every record from before the rule gets its mailboxes, looked up within
    minutes by the job. On the server it may be run again; it changes only records that have none."""
    from erpnext_drive_integrations.file_links import file_requests
    done, domains = 0, file_requests.our_domains()
    for kind, field in ((asks.DOCTYPE, 'noticed_at'), (rules.DOCTYPE, 'made_at')):
        more = ['recipient_email', 'chat_room', 'sent_through', 'token_seed', 'link_digest'] if kind == rules.DOCTYPE else []
        for row in frappe.get_all(kind, filters={'boxes': ['is', 'not set']}, fields=['name', 'recipients', field, *more]):
            if _of_a_chat(row):
                continue
            text = _from_before(row, field, domains)
            values = {'boxes': text, 'boxes_wait': int(bool(mail_boxes.read(text)['wait']))}
            if row.get('token_seed') and not row.get('link_digest'):
                from erpnext_drive_integrations.file_links import service
                values['link_digest'] = kept_files.digest(rules.token(service.secret(), row['token_seed']))
            frappe.db.set_value(kind, row['name'], values, update_modified=False)
            done += 1
    return done


def sent_on(digest, addresses, by, quoted=False):
    """A link with this SHA-256 went on in a mail of the mail account `by`. Whoever sends a mail on with the link in it, also in its
    quoted part, shares the file, but only one they may open. `by` empty: a mail from outside, which shares nothing. `quoted`: a reply
    with the link only in its quote; it shares nothing with who had mailed the link without being able to open the file, nor with whom that
    mail had gone to."""
    name = frappe.db.get_value(asks.KEPT, {'link_digest': digest}, 'name')
    if name:
        doc = frappe.get_doc(asks.KEPT, name, for_update=True)
        doc.last_mailed_at = now_datetime()     # the file is kept as long as this mail
        _add(doc, addresses, by, quoted) if by else write(doc)
        return
    name = by and frappe.db.get_value(rules.DOCTYPE, {'link_digest': digest}, 'name')
    if name:
        doc = frappe.get_doc(rules.DOCTYPE, _holder(name), for_update=True)
        _add(doc, addresses, None if mail_boxes.login_of(doc.get('made_by')) == by else by, quoted)


def reached(doc, addresses, at):
    """The mail of this request reached more of our addresses, in a second delivery. The caller saves."""
    kept = mail_boxes.read(doc.get('boxes') or _from_before(doc, 'noticed_at'))
    kept['wait'] += mail_boxes.read(mail_boxes.fresh(_ours(addresses), at))['wait']
    doc.boxes, doc.boxes_wait = json.dumps(kept), 1


def _add(doc, addresses, by, quoted=False):
    kept, now = mail_boxes.read(doc.get('boxes') or _start(doc)), int(time.time())
    have = {(address, who, how) for address, _, who, how in kept['wait']}
    kept['wait'] = (kept['wait'] + [[a, now, by, quoted] for a in _ours(addresses) if (a, by, quoted) not in have])[:mail_boxes.WAITS_MAX]
    try:
        kept = settled(doc, kept, mail_boxes.directory(ask=False))
    except mail_boxes.Unknown:
        pass            # the job does it within a minute
    keep(doc, kept)


def _start(doc):
    return _from_before(doc, 'made_at') if doc.doctype == rules.DOCTYPE else ''


def settled(doc, kept, found):
    """What can be looked up now, for a record of any of the three kinds."""
    now, first = int(time.time()), mail_boxes.NONE
    if doc.doctype == asks.KEPT:
        first = mail_boxes.settled(mail_boxes.read(_mail(doc.get('request'))), mail_boxes.NONE, found, lambda by: set(), now)
    return mail_boxes.settled(kept, first, found, lambda by: mail_boxes.of_account(found, by), now)


def keep(doc, kept):
    doc.boxes, doc.boxes_wait = json.dumps(kept), int(bool(kept['wait']))
    write(doc)


def write(doc):
    """These fields and no others. Not `save`: an old record may name a contact, a project or a mail that is gone since, and Frappe would
    refuse to save it, so its file would stay on "try again" for good."""
    fields = ('boxes', 'boxes_wait', *(('last_mailed_at',) if doc.doctype == asks.KEPT else ()))
    frappe.db.set_value(doc.doctype, doc.name, {field: doc.get(field) for field in fields})
