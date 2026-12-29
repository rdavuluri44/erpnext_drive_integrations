"""May this person open this file now? One answer for every file that travels by mail (owner, 29 December 2026; replaces "any signed-in
colleague with the link" of 26 December):

* `KEPT`, a file kept here (Kept Mail File): it came in a mail, or a sender uploaded it through our link. It opens for who has a
  mailbox its mail arrived in, or a mailbox it was sent on to by mail by somebody who could open it.
* `SENT`, a file a colleague sent (File Link). It opens for the sender, for who has a mailbox it was sent to, and for who has one it was
  sent on to in the same way. The link of an outside recipient follows the same mail's link for our own people, when there is one: who got
  the file with that mail may open it behind either.

A mailbox is its id and the moment it was made (`mail_boxes.py`): an address given to somebody new opens nothing old. A link alone, for
example one pasted in Chat, opens nothing. Files sent in Chat are not asked about here: they follow the chat's members.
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
        row = frappe.db.get_value(rules.DOCTYPE, _holder(name), ['made_by', 'made_at', 'recipients', 'chat_room', 'boxes'], as_dict=True)
        if not row or row.get('chat_room'):
            return None, None
        return ('', row.get('boxes') or _older(row, 'made_at')), row.get('made_by')
    if kind != KEPT:
        raise ValueError('kind')
    row = frappe.db.get_value(asks.KEPT, name, ['request', 'boxes'], as_dict=True)
    mail = row and _mail(row.get('request'))
    return ((mail, row.get('boxes')), None) if mail else (None, None)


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
    """A record from before this rule: its recipients of ours, as their addresses were at that time."""
    age = (now_datetime() - get_datetime(row.get(field))).total_seconds() if row.get(field) else 0
    return mail_boxes.fresh(_ours(rules.lines(row.get('recipients'))), time.time() - age)


def _ours(addresses):
    from erpnext_drive_integrations.file_links import file_requests
    domains, found = file_requests.our_domains(), [str(a).strip().lower() for a in addresses]
    return [a for a in dict.fromkeys(found) if rules.EMAIL.fullmatch(a) and asks.domain(a) in domains]


# ---------- who gets it ----------

def sent_to(names, addresses):
    """These links for our own people leave now, in a mail to these addresses. For the mail server's question, not before: a mail
    that never left lets nobody in. The same again changes nothing."""
    for name in names:
        _add(frappe.get_doc(rules.DOCTYPE, name, for_update=True), addresses, None)


def sent_on(digest, addresses, by):
    """A link with this SHA-256 went on in a mail of the mail account `by`. Whoever sends a mail on with the link in it, also in its
    quoted part, shares the file, but only one they may open. `by` empty: a mail from outside, which shares nothing."""
    name = frappe.db.get_value(asks.KEPT, {'link_digest': digest}, 'name')
    if name:
        doc = frappe.get_doc(asks.KEPT, name, for_update=True)
        doc.last_mailed_at = now_datetime()     # the file is kept as long as this mail
        _add(doc, addresses, by) if by else write(doc)
        return
    name = by and frappe.db.get_value(rules.DOCTYPE, {'link_digest': digest}, 'name')
    if name:
        doc = frappe.get_doc(rules.DOCTYPE, _holder(name), for_update=True)
        _add(doc, addresses, None if mail_boxes.login_of(doc.get('made_by')) == by else by)


def reached(doc, addresses, at):
    """The mail of this request reached more of our addresses, in a second delivery. The caller saves."""
    kept = mail_boxes.read(doc.get('boxes') or _mail(doc.name))
    kept['wait'] += mail_boxes.read(mail_boxes.fresh(_ours(addresses), at))['wait']
    doc.boxes, doc.boxes_wait = json.dumps(kept), 1


def _add(doc, addresses, by):
    kept, now = mail_boxes.read(doc.get('boxes') or _start(doc)), int(time.time())
    have = {(address, who) for address, _, who in kept['wait']}
    kept['wait'] = (kept['wait'] + [[a, now, by] for a in _ours(addresses) if (a, by) not in have])[:mail_boxes.WAITS_MAX]
    try:
        kept = settled(doc, kept, mail_boxes.directory(ask=False))
    except mail_boxes.Unknown:
        pass            # the job does it within a minute
    keep(doc, kept)


def _start(doc):
    return _older({'recipients': doc.get('recipients'), 'made_at': doc.get('made_at')}, 'made_at') if doc.doctype == rules.DOCTYPE else ''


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
    if doc.doctype == rules.DOCTYPE:
        from erpnext_drive_integrations.file_links import service
        service._save(doc)
    else:
        kept_files.write(doc)
