"""The mails of a file request (P397): the request to the sender, the one-time code, and "the file is ready" or "it had
a virus" to each of our recipients. The texts are the owner's (`request_rules.py`).

* Every mail goes to one address alone and is part of the first mail's thread (`In-Reply-To`, `References`, the same
  subject). Frappe threads only to its own Communication records, so `ThreadedMail` writes the two headers itself.
* Every mail says that a machine sent it (`Auto-Submitted`): another automatic system does not answer it, and the mail
  server's script does not take it for a mail one of us wrote (so asking a stranger never makes them "known").
* Every mail's text leaves Frappe's Email Queue once it is sent (`redact_message_after_send`): it holds the address that
  opens a file, the sender's upload address or the code, and administrators read that list.
* The mails are queued in the same transaction as the record, so both exist or neither. The code's mail is sent at
  once: the sender waits for it on the page. One that cannot go now never goes: Frappe's queue would send it when the
  code is long over.
"""
import frappe

from erpnext_drive_integrations.file_links import request_rules as asks

REPLIED, GENERATED = 'auto-replied', 'auto-generated'
REFERENCES_MAX = 20


def _builder():
    from frappe.email.doctype.email_queue.email_queue import QueueBuilder

    class ThreadedMail(QueueBuilder):
        thread = ()

        def set_thread_headers(self, mail):
            if self.reply_to:       # the mail account may be set to leave it out or to name another address
                mail.validate_reply_to = lambda: setattr(mail, 'reply_to', self.reply_to)
            if self.thread:
                mail.set_in_reply_to(f'<{self.thread[-1]}>')
                mail.set_header('References', ' '.join(f'<{i}>' for i in self.thread))
    return ThreadedMail


def thread_of(doc):
    """The Message-IDs of the first mail's thread, the first mail last. A long one keeps its start and its end."""
    ids = [i for i in (doc.get('mail_references') or '').split() if i != doc.get('mail_id')] + [doc.get('mail_id')]
    return ids if len(ids) <= REFERENCES_MAX else ids[:1] + ids[-(REFERENCES_MAX - 1):]


def send(doc, to, text, kind, message_id=None, reply_to=None, now=False):
    mail = _builder()(recipients=[to], subject=asks.subject(doc.get('subject')), message=text, auto_submitted=kind,
                      message_id=message_id, reply_to=reply_to, add_unsubscribe_link=0, reference_doctype=asks.DOCTYPE,
                      reference_name=doc.name, redact_message_after_send=True)
    mail.thread = thread_of(doc)
    row = mail.process()
    if now:
        _send_now(row)


def _send_now(row):
    """Sends a queued mail at once, or raises and takes it out of the queue. Frappe commits on the way."""
    sent = False
    try:
        row.send()
        sent = frappe.db.get_value('Email Queue', row.name, 'status') == 'Sent'     # a held queue says nothing
    finally:
        if not sent:
            frappe.db.set_value('Email Queue', row.name, {'status': 'Error', 'message': ''})
            frappe.db.commit()
    if not sent:
        raise frappe.ValidationError('The mail queue is held.')


def ask(doc, name, reply_to, address, ends):
    """To the sender only. An answer goes to the person it speaks of; the mail server's script finds it by our id."""
    text = asks.request_text(name, address, ends, bool(doc.get('automatic')))
    send(doc, doc.sender, text, REPLIED, message_id=doc.reply_id, reply_to=reply_to)


def code(doc, value, minutes):
    """The one-time code to the sender's address. A test copy mutes all mail and sends this one only to the addresses
    of its short list, as the link page does."""
    text = asks.code_text(value, minutes)
    if frappe.conf.get('cloud_test_copy') or frappe.conf.get('onboarding_test_copy'):
        smtp = frappe.conf.get('cloud_test_form_smtp')
        allowed = {str(a).strip().lower() for a in frappe.conf.get('cloud_test_mail_to') or []}
        if not smtp or doc.sender not in allowed:
            raise frappe.ValidationError('A test copy mails a code only to an address on its short list.')
        from erpnext_drive_integrations.onboarding import respond
        respond.send_test_form_email(smtp, doc.sender, '[TEST] ' + asks.subject(doc.get('subject')), text)
        return
    send(doc, doc.sender, text, REPLIED, now=True)


def tell(doc, text):
    """To each of our recipients of the first mail, one mail each: nobody sees who else got it. Answers how many."""
    people = (doc.get('recipients') or '').split()
    for person in people:
        send(doc, person, text, GENERATED)
    return len(people)
