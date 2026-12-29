"""Mail between colleagues (P17; owner, 29 December 2026): Allow, Allow with a warning, Restrict, or Restrict except some people.

* **What counts:** a new mail that goes only to our own people and shared mailboxes. A mail with somebody outside (also on a mailing
  list of ours), to a program's address or only to oneself does not, nor an answer and a forward. The mail server's filter (`integrations/mail/filter/`) decides that, from the addresses a mail really goes to; that a
  mail is an answer or a forward it takes from the app, because only our own apps send for people.
* **`mail_files.check_inside`:** the app asks before it sends, so the person can go to Chat instead.
* **`may_send`:** the filter asks for every such mail. The ERP's and the servers' own accounts always may.
* **From a shared mailbox** the mail server names the person who is signed in. Should it name the mailbox: for the fourth choice, who asked just before with the same
  sender and the same recipients is remembered for ten minutes, as a hash: only one who has that mailbox. Any other sender counts as itself.
* **Not known is a yes,** and counted: this is a rule about habit, and no fault of ours may stop the mail between colleagues.
* The administrators see numbers for each day (Mail Count), never who wrote to whom.
Guide: docs/guides/mail-between-colleagues.md. Written with AI assistance (Claude).
"""
import hashlib
from datetime import timedelta

import frappe
from frappe.utils import now_datetime

from erpnext_drive_integrations.file_links import (kept_files, mail_boxes, mail_calls, mail_rules, mail_sending_rules as mails, quiet,
                                                   rules, service)

COUNT = 'Mail Count'
ALLOWED, WARN, REFUSED, OTHER, UNKNOWN = 'allowed', 'warn', 'refused', 'other', 'unknown'
MESSAGES = {WARN: 'This mail is only for colleagues. Use Chat.', REFUSED: 'Write to colleagues in Chat.'}
ASKED, ASKED_SECONDS = 'inside-mail-asked:', 600
KEEP_DAYS = 400
ASKS_A_MINUTE = 60      # an app asks at each change of the recipients and once more before it sends
# The filter's words for what it counted, and what the administrators read.
KINDS = {'inside_refused': 'Refused', 'inside_sent': 'Sent after the warning', 'inside_allowed': 'Sent by people who may write',
         'inside_copy': 'Outside address in copy only', 'inside_answer': 'Answers and forwards among colleagues',
         'inside_unchecked': 'Not checked'}


def on(values):
    """Whether the rule stands between a mail and its colleagues at all. Without our own domains nobody can tell who is one."""
    return bool(values['inside_mail_on'] and values['inside_mail'] != rules.INSIDE_ALLOW
                and mail_rules.domains(values['company_mail_domains']))


def may_write(user, values):
    """The fourth choice: this person's designation is on the list."""
    if values['inside_mail'] != rules.INSIDE_SOME:
        return False
    designation = frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'designation')
    return bool(designation) and designation in rules.lines(values['inside_mail_designations'])


def verdict(user, values):
    if values['inside_mail'] == rules.INSIDE_WARN:
        return WARN
    return ALLOWED if may_write(user, values) else REFUSED


def _asked(sender, recipients):
    text = '\n'.join([str(sender or '').strip().lower(), mails.key(recipients)])
    return ASKED + hashlib.sha256(text.encode()).hexdigest()


def check(sender, recipients):
    """For the app, before a new mail is sent: {verdict: allowed, warn or refused, message, chat_name}."""
    service.require_feature()
    from erpnext_drive_integrations.phone_app import crash, signup
    user = crash.require_user()
    if not kept_files.colleague(user):
        service.refuse('You do not have access to this.', 'not_allowed', frappe.PermissionError)
    signup.limited('inside-mail', user, 60, ASKS_A_MINUTE)      # over it the app sends, and the mail server decides
    values, allowed = service.settings(), {'verdict': ALLOWED, 'message': '', 'chat_name': None}
    ours = mail_rules.domains(values['company_mail_domains'])
    if not on(values) or any(mail_rules.outside(one, ours) for one in recipients):
        return allowed
    try:
        users, shared = _reached(recipients)
        if not _letter(user, users, shared):
            return allowed
        if values['inside_mail'] == rules.INSIDE_SOME and _has_shared(user, sender):
            frappe.cache.set_value(_asked(sender, recipients), user, expires_in_sec=ASKED_SECONDS)
    except mail_boxes.Unknown:
        return allowed              # the mail server decides
    found = verdict(user, values)
    return {'verdict': found, 'message': MESSAGES.get(found, ''), 'chat_name': None if found == ALLOWED or shared else _chat_name(users)}


def _chat_name(users):
    """The chat to go to: only when the mail is for one person. For several, and for a shared mailbox, the person picks."""
    from erpnext_drive_integrations.custom_hr import app_start
    return app_start.chat_name(next(iter(users))).get('chat_name') if len(users) == 1 else None


def _has_shared(user, sender):
    """Whether this is a shared mailbox and this person has it."""
    if _users(sender) or not mail_boxes.directory().is_shared(sender):
        return False
    found = mail_boxes.directory()
    return bool(found.accounts(sender) & found.of_login(mail_boxes.login_of(user)))


def _reached(recipients):
    """(our people, whether a shared mailbox is among them) for these addresses; (None, False) when one leads anywhere else: outside, also
    through a mailing list, or to a program's account."""
    users, shared = set(), False
    for one in dict.fromkeys(str(r or '').strip().lower() for r in recipients):
        theirs = _users(one)
        if theirs:
            users.update(theirs)
            continue
        found = mail_boxes.directory()
        for box in found.accounts(one) or (None,):
            names = found.names(box)
            theirs = {user for name in names for user in _users(name)}
            if any(found.is_shared(name) for name in names):
                shared = True
            elif theirs:
                users |= theirs
            else:
                return None, False
    return users, shared


def _letter(user, users, shared):
    """Whether it is a letter to colleagues: only to them, and not only to oneself."""
    return users is not None and (shared or bool(users - {user}))


def _users(login):
    """Our people with this mail login: their address, or what the private table says."""
    found = {user for user, theirs in (frappe.conf.get('cloud_mail_logins') or {}).items() if str(theirs or '').strip().lower() == login}
    for key in ('name', 'email'):
        found.update(frappe.get_all('User', filters={key: login}, pluck='name'))
    return sorted(user for user in found if kept_files.colleague(user))


# ---------- the mail server's question ----------

@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
def may_send():
    """{ok: true, verdict: allowed, warn, refused, other (not a person's new mail to colleagues) or unknown} for a new mail whose
    recipients are all ours. A signed call of the filter."""
    return mail_calls.answer(lambda question: {'ok': True, 'verdict': _may_send(question)})


def _may_send(question):
    values = service.settings()
    if not service.feature_on() or not on(values) or _goes_outside(question.get('reference')):
        return OTHER
    sender = str(question.get('sender') or '').strip().lower()
    recipients = question.get('recipients') if isinstance(question.get('recipients'), list) else []
    writers = _users(sender)
    try:
        if not writers and not mail_boxes.directory().is_shared(sender):
            return OTHER                # the ERP's or a server's own account, whatever anybody asked before
        user = writers[0] if len(writers) == 1 else None
        if not _letter(user, *_reached(recipients)):
            return OTHER
    except mail_boxes.Unknown:
        return UNKNOWN
    if values['inside_mail'] == rules.INSIDE_SOME and not writers:
        user = frappe.cache.get_value(_asked(sender, recipients))
    if user:
        return verdict(user, values)
    return UNKNOWN if values['inside_mail'] == rules.INSIDE_SOME else verdict(None, values)


def _goes_outside(reference):
    """A mail with files goes to the mail server once for each outside recipient, and once for all of us: this is that one."""
    token = rules.read_token(reference) if reference else None
    if not token:
        return False
    from erpnext_drive_integrations.file_links import mail_sending
    name = frappe.db.get_value(mails.SENDING, {'token_digest': mail_sending.digest_of(token)}, 'name')
    return bool(name) and any(not one.inside for one in mail_sending.hand_overs(name))


# ---------- the numbers ----------

def note(counts):
    """What the filter counted since its last report, added to today's numbers."""
    today = str(now_datetime().date())
    for kind, label in KINDS.items():
        number = counts.get(kind) if isinstance(counts, dict) else None
        if type(number) is not int or number <= 0:
            continue
        name = frappe.db.get_value(COUNT, {'day': today, 'kind': label}, 'name')
        doc = frappe.get_doc(COUNT, name, for_update=True) if name else frappe.get_doc({'doctype': COUNT, 'day': today, 'kind': label, 'number': 0})
        doc.number = int(doc.number or 0) + number
        kept_files.write(doc)


def sweep():
    for name in frappe.get_all(COUNT, filters={'day': ['<', str((now_datetime() - timedelta(days=KEEP_DAYS)).date())]}, pluck='name'):
        kept_files.forget_row(COUNT, name)
    frappe.db.commit()
