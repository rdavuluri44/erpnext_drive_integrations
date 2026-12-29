"""Every mail the ERP sends carries links, not files (P17, P182; owner, 29 December 2026). One place for all of them: Frappe's mail queue
(FRAPPE-39). A person's mail from the Desk, a payslip, a scheduled report, a notification and any other code end there.

* **Into the queue** (`Queue.before_insert`, `after_insert`): the files are taken out of the mail and kept beside it (ERP Mail File), and the
  mail becomes one mail for each recipient (ERP Mail), so nobody gets another one's link. Its To and Cc lines stay as they were.
* **Out of the queue** (`Queue.send`, `ready`): first every file is in Drive, then this recipient has a link to each, and only then does the mail
  leave. When Drive is down or a PDF cannot be made, the mail waits and tries again; it never leaves without its file or with it. The
  text with the links is put together in memory (`Queue.claim`): the queue never holds a link's secret.
* **Who opens it** (`reader`): a colleague with an account after signing in (`who_opens.py`: the person it was sent to, or who has the shared
  mailbox); an employee without an account with a code sent to their own address; anybody else by the link page's rules (first browser).
* **A payslip** goes to its employee's own addresses only and opens for that employee only, whoever sent it.
* **A full copy for a legal reason** (`erp_mail.make`) carries exactly the files of its Full Copy Record, to its recipients only.

A mail that was queued before this was switched on is treated the same when it leaves. Texts that say what went wrong: `erp_mail_rules.FINAL`.
Written with AI assistance (Claude).
"""
import base64
import json

import frappe
from frappe.utils import add_to_date, extract_email_id, get_datetime, get_url, now_datetime

from erpnext_drive_integrations.file_links import (erp_files, erp_mail, erp_mail_rules as mails, kept_files, mail_boxes, mail_rules, quiet, rules, service,
                                                   times, who_opens)

QUEUE = 'Email Queue'
OPEN_STATES = ('Not Sent', 'Partially Sent', 'Sending')
OWN = ('company_email', 'personal_email', 'prefered_email', 'user_id')
HR_TOLD = ('payslip_address', 'payslip_two_addresses', 'waited_too_long', 'waited')       # of a payslip: HR can mend it, or has to know


class Final(Exception):
    """Trying again does not help."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class NotSent(Exception):
    """What Frappe hears when a mail with links or a full copy did not leave. Frappe may write the local variables of a failed send into the
    Error Log, and in ours those are the links' secrets and the files; so this error brings none along."""
    skip_error_log = True


class Queue:
    """Mixed into Frappe's Email Queue (`extend_doctype_class`)."""

    def before_insert(self):
        if hasattr(super(), 'before_insert'):
            super().before_insert()
        self.message = mails.without_word(self.message)
        if not erp_mail.on() or self.flags.erp_twin or not installed():
            return
        self.flags.erp_full = erp_mail.full_copy_of(self.communication)
        files = take(self)
        if files:
            people = _people(self)
            self.flags.erp_files, self.flags.erp_rest = files, people[1:]
            self.set_recipients(people[:1])

    def after_insert(self):
        if hasattr(super(), 'after_insert'):
            super().after_insert()
        if self.flags.erp_files:
            _keep(self, self.flags.erp_files, self.flags.erp_rest)

    def send(self, *args, **more):
        force = more.get('force_send') or (len(args) > 2 and args[2])
        ours, was = True, frappe.flags.erp_mail_leaves
        try:
            if self.is_to_be_sent() and (force or self.can_send_now()) and not ready(self):
                return None
            ours = frappe.flags.erp_mail_leaves = bool(self.flags.erp_message)
            return super().send(*args, **more)
        except Exception as error:
            if not ours:
                raise
            failed = error
        finally:
            frappe.flags.erp_mail_leaves = was
        # Out here, so that the new error does not lead back to the old one.
        quiet.log('ERP mail: a mail with a file did not leave', failed)
        raise NotSent('A mail with a file did not leave. The mail queue says why.')

    def claim(self):
        message, address = self.flags.erp_message, self.flags.erp_to
        claimed = super().claim()       # reads the row again
        if claimed and message:
            self.message = message
            for row in self.recipients:
                if row.get('status') != 'Sent':
                    row.recipient = address     # the one its links were made for, whatever stands there by now
        return claimed


class Account:
    """Mixed into Frappe's Email Account. A mail with links or a full copy is not put into the ERP's own Sent folder: whoever reads that mailbox
    would have the recipients' links. The ERP keeps the mail's text, the files' names and who got them."""

    def append_email_to_sent_folder(self, message):
        return None if frappe.flags.erp_mail_leaves else super().append_email_to_sent_folder(message)


def installed():
    """New code may run for some minutes before `bench migrate`."""
    there = any(all(frappe.db.table_exists(kind, cached=cached) for kind in (mails.MAIL, mails.FILE)) for cached in (True, False))
    return there and frappe.db.has_column(rules.DOCTYPE, 'person_only')


# ---------- into the queue ----------

def _picture_max():
    return service.settings()['mail_picture_max_kb'] * 1024


def _address(recipient):
    found = mails.addresses(recipient)
    return found.pop() if len(found) == 1 else str(extract_email_id(recipient) or recipient or '').strip().lower()


def _people(doc):
    """Each address once, in order; one that already got the mail is not asked again."""
    out = {}
    for row in doc.recipients:
        if row.get('status') != 'Sent' and row.recipient:
            out.setdefault(_address(row.recipient), row.recipient)
    return list(out.values())


def take(doc):
    """The files of a mail, taken out of it: [{'name', 'content', 'source'}], `source` where Frappe would make or read it when it sends."""
    full, limit = doc.flags.erp_full, _picture_max()
    inside = mails.files_in(doc.message, limit) if doc.message else []
    later = [each for each in doc.attachments_list if isinstance(each, dict) and not each.get('fcontent')
             and (each.get('fid') or each.get('file_url') or each.get('print_format_attachment'))]
    if not inside and not later and not full:
        return []
    if inside:
        doc.message = mails.without_files(doc.message, limit)
    doc.attachments = '[]'
    if full:
        return [{'name': name, 'content': content, 'source': None} for name, content in full['files']]
    return [{'name': name, 'content': content, 'source': None} for name, content in inside] + [
        {'name': '', 'content': None, 'source': each} for each in later]


def _payslip_of(doc, files):
    """The employee whose payslip this mail has; '-' when it has those of several. None: no payslip."""
    slips = {doc.reference_name} if doc.reference_doctype == mails.SLIP else set()
    for source in (each['source'] for each in files if each['source']):
        if source.get('print_format_attachment'):
            if source.get('doctype') == mails.SLIP:
                slips.add(source.get('name'))
            continue
        url = source.get('file_url') or frappe.db.get_value('File', source.get('fid'), 'file_url')
        pointer = mail_rules.pointer_of(url)
        if pointer:
            slips.update(frappe.get_all(mail_rules.POINTER, filters={'name': pointer, 'reference_doctype': mails.SLIP}, pluck='reference_name'))
        elif url:
            slips.update(frappe.get_all('File', filters={'file_url': url, 'attached_to_doctype': mails.SLIP}, pluck='attached_to_name'))
    people = {frappe.db.get_value(mails.SLIP, slip, 'employee') for slip in slips if slip}
    if not people:
        return None
    return people.pop() if len(people) == 1 and None not in people else '-'


def _keep(doc, files, rest):
    """The files beside the mail, and a mail of its own for each of the other recipients."""
    mail_set, employee, full = frappe.generate_hash(length=20), _payslip_of(doc, files), doc.flags.erp_full
    allowed = rules.lines(full['recipients']) if full else []
    for position, one in enumerate(files):
        content = one['content']
        content = content.encode() if isinstance(content, str) else content
        service._insert(frappe.get_doc({
            'doctype': mails.FILE, 'mail_set': mail_set, 'position': position, 'file_name': rules.file_name(one['name']) if one['name'] else '',
            'source': json.dumps(one['source'], default=str) if one['source'] else None,
            'content': None if content is None else base64.b64encode(content).decode(),
            'size': len(content or b''), 'sha256': mails.digest(content) if content is not None else None}))
    twins = [doc]
    for address in rest:
        twin = doc.get_duplicate([address])
        twin.status, twin.retry, twin.error = 'Not Sent', 0, None
        twin.flags.erp_twin = True      # its files are beside the first one already
        twin.insert(ignore_permissions=True)
        twins.append(twin)
    for twin in twins:
        address = next(_address(row.recipient) for row in twin.recipients if row.get('status') != 'Sent')
        service._insert(frappe.get_doc({
            'doctype': mails.MAIL, 'queue': twin.name, 'recipient': address, 'state': mails.WAITING, 'mail_set': mail_set, 'employee': employee,
            'full_copy': full['record'] if full and address in allowed else None, 'tries': 0, 'told': 0}))


def _adopt(doc):
    """A mail with files that stood in the queue before this was switched on, or that somebody changed there."""
    files, people = take(doc), _people(doc)
    if not files or not people:
        return
    first, rest = people[0], people[1:]
    for row in list(doc.recipients):
        if row.get('status') != 'Sent' and row.recipient != first:
            frappe.db.delete('Email Queue Recipient', {'name': row.name})
    frappe.db.set_value(QUEUE, doc.name, {'message': doc.message, 'attachments': doc.attachments, 'error': None})
    _keep(doc.reload() or doc, files, rest)


# ---------- out of the queue ----------

def _has_files(doc):
    return bool(doc.attachments_list or mails.files_in(doc.message, _picture_max()))


def ready(doc):
    """Whether this mail may leave now, with a link for each of its files (or as the recorded full copy). Else it is put back."""
    if not installed():
        return not erp_mail.on() or not _has_files(doc)     # it waits for the migrate as it is
    said, response = len(frappe.local.message_log or []), frappe.local.response
    before = response.get('code')
    try:
        if not frappe.db.exists(mails.MAIL, {'queue': doc.name}):
            if not erp_mail.on() or not _has_files(doc):
                return True
            _adopt(doc)
        frappe.db.commit()      # as Frappe itself does before it sends; each step below stands on its own
        doc.flags.erp_message = service.again(lambda: _prepared(doc))
        return True
    except Exception as error:  # noqa: BLE001 - whatever it is, this mail does not leave with or without its file
        frappe.db.rollback()
        code = getattr(error, 'code', None) or (response.get('code') if response.get('code') != before else None)
        _failed(doc, error, {'file_not_found': 'file_gone', 'not_found': 'file_gone'}.get(code, code))
        return False
    finally:
        # Nothing of a refusal reaches whoever happened to press a button.
        if frappe.local.message_log:
            del frappe.local.message_log[said:]
        response.pop('code', None)
        if before is not None:
            response['code'] = before


def _prepared(doc):
    if not erp_mail.on():
        raise rules.LinkError('switched off', 'not_available')
    values, name = service.settings(), frappe.db.get_value(mails.MAIL, {'queue': doc.name}, 'name')
    one = frappe.get_doc(mails.MAIL, name)
    now = frappe.get_all('Email Queue Recipient', filters={'parent': doc.name, 'status': ['!=', 'Sent']}, pluck='recipient')
    if [_address(each) for each in now] != [one.recipient]:
        raise Final('recipient_changed')
    doc.flags.erp_to = one.recipient
    if one.employee and one.recipient not in own_addresses(one.employee):
        raise Final(not_own(one.employee, [one.recipient]))
    if one.employee and not reader(one.recipient, _domains(values), one.employee)[0] and _somebody_elses(one.recipient, one.employee, _domains(values)):
        raise Final('payslip_address')
    files = frappe.get_all(mails.FILE, filters={'mail_set': one.mail_set}, order_by='position asc', pluck='name')
    if not one.full_copy:
        for file in files:
            _into_drive(file, doc, one, values)
    one = frappe.get_doc(mails.MAIL, name, for_update=True)
    if one.full_copy:
        message = _full_copy(doc, one, files)
    else:
        message = _linked(doc, one, files, values)
        if mails.files_in(message, _picture_max()):
            raise Final('still_attached')
    one.state, one.tries, one.failed_utc, one.problem = mails.LINKED, 0, None, None
    service._save(one)
    frappe.db.commit()
    return message


def _into_drive(name, doc, one, values):
    """One file of the mail, once, for all its recipients: read or made now, and kept in Drive as what was sent."""
    row = frappe.get_doc(mails.FILE, name, for_update=True)
    if not row.attachment:
        file_name, content, reference, pointer = _made(row, doc)
        if not pointer:
            pointer = erp_files.store(doc.owner, *reference, file_name, content, mail_rules.SENT_DOCUMENT, values, file_row=False)
        row.file_name, row.size, row.sha256, row.attachment = pointer['file_name'], pointer['size'], pointer['sha256'], pointer['name']
        if not frappe.db.exists(mails.MAIL, {'mail_set': one.mail_set, 'full_copy': ['is', 'set']}):
            row.content = None
        service._save(row)
    frappe.db.commit()


def _made(row, doc):
    """(name, bytes, (record type, record), None), or a file that is in Drive already as the last."""
    reference = (doc.reference_doctype, doc.reference_name)
    if not _there(*reference):       # none, or deleted while the mail waited: the file belongs to the mail itself
        reference = (QUEUE, doc.name)
    if row.content is not None:
        return row.file_name, base64.b64decode(row.content), reference, None
    if not row.source:
        raise Final('file_gone')        # the mail was refused, and its files are gone since (`sweep`)
    source = json.loads(row.source)
    if source.pop('print_format_attachment', None):
        if source.get('name') and not _there(source.get('doctype'), source.get('name')):
            raise Final('file_gone')
        name, content = _printed(source, doc)
        return name, content, (source.get('doctype'), source.get('name')) if source.get('name') else reference, None
    found = frappe.db.get_value('File', source['fid'] if source.get('fid') else {'file_url': source.get('file_url')}, 'name')
    if not found:
        raise Final('file_gone')
    file = frappe.get_doc('File', found)
    pointer = mail_rules.pointer_of(file.file_url)
    if pointer:
        kept = frappe.db.get_value(mail_rules.POINTER, pointer, erp_files.FIELDS, as_dict=True)
        if not kept or kept.get('removed'):
            raise Final('file_gone')
        return None, None, None, kept
    if str(file.file_url or '').lower().startswith(('http://', 'https://')):
        raise Final('not_a_file')
    try:
        return file.file_name, bytes_of(file), reference, None
    except FileNotFoundError:
        raise Final('file_gone') from None


def _there(doctype, name):
    return bool(doctype and name and frappe.db.exists(doctype, name))


def bytes_of(file):
    """A file on the ERP's disk as it lies there. Not `get_content`: that reads a text and drops its first marks."""
    with open(file.get_full_path(), 'rb') as handle:
        return handle.read()


def _printed(source, doc):
    """The document's PDF as Frappe's queue makes it: with the rights of who wrote the mail, unless a request is at work."""
    user, free = frappe.session.user, frappe.local.flags.ignore_print_permissions
    as_owner = source.pop('print_as_owner', None) and not frappe.request
    try:
        if as_owner:
            frappe.set_user(doc.owner)
        made = frappe.attach_print(**source)
    finally:
        frappe.local.flags.ignore_print_permissions = free
        if as_owner:
            frappe.set_user(user)
    return made['fname'], made['fcontent']


def _fields(employee):
    """What each field of this employee and their account names: sets of mail addresses."""
    row = frappe.db.get_value('Employee', employee, OWN, as_dict=True) if employee != '-' else None
    if not row:
        return []
    account = row.get('user_id') and frappe.db.get_value('User', row.get('user_id'), 'email')
    return [mails.addresses(each) for each in (*[row.get(field) for field in OWN], account)]


def own_addresses(employee):
    """The mail addresses HR keeps for this employee, and the one of their account. A field with several says nothing about whose they are."""
    return list(dict.fromkeys(address for found in _fields(employee) if len(found) == 1 for address in found))


def not_own(employee, everyone):
    """Why a payslip does not go to these addresses: two in one field of the employee, or somebody else's."""
    double = set().union(*(found for found in _fields(employee) if len(found) > 1))
    return 'payslip_two_addresses' if double & mails.addresses(' '.join(everyone)) else 'payslip_other'


def _domains(values):
    return mail_rules.domains(values['company_mail_domains'])


def _somebody_elses(address, employee, domains):
    """Whether others read this address too: then a code sent there would open the payslip for them. Asked for an employee without an account."""
    if _named(address, employee):
        return True
    if mail_rules.outside(address, domains):
        return False
    found = mail_boxes.directory()      # Unknown: the payslip waits
    both = {address, mails.plain(address)}
    if both & found.unborn:
        raise mail_boxes.Unknown
    boxes = found.addresses.get(address) or found.addresses.get(mails.plain(address)) or set()
    groups = {found.by_id.get(group) for member in found.members.values() for group in member}
    if len(boxes) != 1 or boxes & groups or both & set(found.lists):        # none of its own: a list or the domain's collecting mailbox
        return True
    return any(_named(name, employee) for box in boxes for name in found.names(box) if '@' in name)     # the other addresses of the same mailbox


def _named(address, employee):
    """Whether another active employee's record or another account names this mailbox, also among several addresses in one field."""
    wanted = mails.plain(address)
    name, _, domain = wanted.replace('\\', '_').rpartition('@')
    like = ['like', f'%{name}%@{domain}%']       # finds too many; each is read below
    account = frappe.db.get_value('Employee', employee, 'user_id') or ''
    texts = [text for field in OWN for text in frappe.get_all('Employee', filters={'status': 'Active', 'name': ['!=', employee], field: like}, pluck=field)]
    texts += frappe.get_all('User', filters={'enabled': 1, 'name': ['!=', account], 'email': like}, pluck='email')
    return any(wanted == mails.plain(each) for text in texts for each in mails.addresses(text))


def reader(address, domains, employee=None):
    """(the colleague's account or None, inside, always with a code) for one recipient."""
    account = None
    if not employee:
        account = frappe.db.get_value('User', {'email': address}, 'name')
        for field in OWN:
            employee = employee or frappe.db.get_value('Employee', {field: address, 'status': 'Active'}, 'name')
    account = account or (employee and frappe.db.get_value('Employee', employee, 'user_id'))
    if account and kept_files.colleague(account):
        return account, True, False
    if employee:        # one of us who cannot sign in: a code goes to their own address
        return None, False, True
    return None, not mail_rules.outside(address, domains), False


def _linked(doc, one, files, values):
    """The mail's text with this recipient's own links. Asked again, the same links."""
    domains = _domains(values)
    person, inside, code = reader(one.recipient, domains, one.employee)
    names, items = [], []
    for name in files:
        row = frappe.db.get_value(mails.FILE, name, ['attachment', 'position'], as_dict=True)
        ident = f"{one.name}:{row.get('position')}"
        link = frappe.db.get_value(rules.DOCTYPE, {'erp_mail': one.name, 'request_id': ident}, 'name')
        if not link:
            kept = frappe.db.get_value(mail_rules.POINTER, row.get('attachment'), erp_files.FIELDS, as_dict=True)
            link = service.make(
                for_whom=one.recipient, recipient_email=one.recipient, recipients=[one.recipient], needs_code=code or None,
                through=mail_rules.THROUGH_ERP, request_id=ident, file=erp_files.as_file(kept), any_role=True,
                reference=(kept.get('reference_doctype'), kept.get('reference_name')), mail=(None, None, inside, 0),
                erp={'mail': one.name, 'user': doc.owner, 'person': person, 'person_only': bool(one.employee)})['link']
        names.append(link)
        items.append(_item(frappe.get_doc(rules.DOCTYPE, link)))
    outside = mail_rules.outside(one.recipient, domains)
    if inside and not one.employee and not outside:
        who_opens.sent_to(names, [one.recipient])
    return mails.with_links(doc.message, mail_rules.links_html(items), mail_rules.links_text(items), to_outside=inside and outside)


def _item(link):
    token = rules.token(service.secret(), link.token_seed)
    inside = bool(link.inside_only)
    return {'file_name': link.file_name, 'size': link.size, 'needs_code': bool(link.needs_code), 'for': [link.recipient_email],
            'address': kept_files.address(token) if inside else rules.address_of(get_url(), token),
            'valid_text': '' if inside else rules.valid_text(int(link.days or 0), times.shown(link))}


def _full_copy(doc, one, names):
    record = frappe.db.get_value(mail_rules.FULL_COPY, one.full_copy, ['files', 'recipients'], as_dict=True) or {}
    rows = [frappe.db.get_value(mails.FILE, name, ['file_name', 'content'], as_dict=True) for name in names]
    files = [(row.get('file_name'), base64.b64decode(row.get('content') or '')) for row in rows]
    message = mails.with_files(doc.message, files, one.full_copy)
    leaves = [(len(content), mails.digest(content)) for _, content in mails.files_in(message, _picture_max())]
    if (one.recipient not in rules.lines(record.get('recipients')) or len(leaves) != len(rules.lines(record.get('files')))
            or not mails.as_recorded(leaves, record.get('files'))):
        raise Final('full_copy_differs')
    account = doc.get_email_account(raise_error=True)
    login = account.get('login_id') if int(account.get('login_id_is_different') or 0) else None
    one.sent_as = str(login or account.get('email_id') or '').strip().lower()       # the mail server asks who sends it
    return message


# ---------- when it does not work ----------

def _failed(doc, error, code):
    name = frappe.db.get_value(mails.MAIL, {'queue': doc.name}, 'name')
    tries, days, employee = 1, service.settings()['erp_mail_give_up_days'], doc.reference_doctype == mails.SLIP
    last = add_to_date(times.utc_now(), days=-days)     # the days count from the first failure, however long the mail had stood in the queue
    before = None if name else mails.waits_since(frappe.db.get_value(QUEUE, doc.name, 'error'))      # nothing is kept beside it: it failed at that
    late = bool(before) and get_datetime(doc.creation) <= add_to_date(now_datetime(), days=-days)
    if name:
        one = frappe.get_doc(mails.MAIL, name, for_update=True)
        tries = one.tries = int(one.tries or 0) + 1
        # Switched off is no failure: the days begin when it is on again.
        one.failed_utc = one.failed_utc or times.utc_now()
        late, employee = bool(one.failed_utc) and get_datetime(one.failed_utc) <= last, one.employee
    if late and code not in mails.FINAL and code != 'not_available':
        code = 'waited' if isinstance(error, mail_boxes.Unknown) else 'waited_too_long'      # no file is to blame for the first
    if name:
        one.problem = code or type(error).__name__
        if code in mails.FINAL:
            one.failed_utc = None       # sent again by hand, its days begin anew
        service._save(one)
    if code in mails.FINAL:
        doc.update_status(status='Error', error=mails.FINAL[code])
        _tell_of(doc, mails.FINAL[code], bool(employee) and code in HR_TOLD)
        _alert('refused', 'A mail with a file was not sent', 'Open the mail queue: the mail says why.')
    else:
        again = add_to_date(now_datetime(), minutes=60 if before else mails.wait_minutes(tries))
        frappe.db.set_value(QUEUE, doc.name, {'send_after': again, **({} if name else {'error': mails.waits(before or times.utc_now())})})
        if tries == 1 and not before:
            quiet.log('ERP mail: a mail waits for its files', error)
    frappe.db.commit()


def _hr():
    from erpnext_drive_integrations.custom_hr import mailbox_access
    return mailbox_access.access_holders()


def _alert(key, title, detail, state='open'):
    from erpnext_drive_integrations.admin_alerts import api as alerts
    if alerts.enabled():
        alerts.upsert('file_links', alerts.validate({'key': f'erp-mail-{key}', 'severity': 'warning', 'title': title, 'detail': detail,
                                                     'link': '/app/email-queue', 'state': state}))


def _tell_of(doc, text, hr):
    """Its sender, for a payslip the HR Heads too; the administrators when that is nobody (a mail the ERP itself wrote). It names the record."""
    users = _people_there([doc.owner, *(_hr() if hr else [])])
    if not users:
        users = _people_there(frappe.get_all('Has Role', filters={'parenttype': 'User', 'role': 'System Manager'}, pluck='parent'))
    if _there(doc.reference_doctype, doc.reference_name):
        _tell(users, mails.about(text, doc.reference_doctype, doc.reference_name), doc.reference_doctype, doc.reference_name)
    else:
        _tell(users, text, QUEUE, doc.name)


def _people_there(users):
    return [user for user in dict.fromkeys(users) if user and user not in ('Guest', 'Administrator') and frappe.db.exists('User', {'name': user, 'enabled': 1})]


def _tell(users, text, doctype, name):
    for user in _people_there(users):
        frappe.get_doc({'doctype': 'Notification Log', 'for_user': user, 'type': 'Alert', 'subject': text, 'document_type': doctype,
                        'document_name': name}).insert(ignore_permissions=True)


def look():
    """Every five minutes, also while the switch is off: a mail that waits too long is told, to the administrators and, for payslips, to the HR Head. No names, no addresses."""
    if not frappe.db.table_exists(mails.MAIL):
        return
    limit = add_to_date(times.utc_now(), minutes=-service.settings()['erp_mail_waiting_alert_minutes'])
    rows = frappe.get_all(mails.MAIL, filters={'problem': ['is', 'set']}, fields=['name', 'queue', 'problem', 'failed_utc', 'employee', 'told'])
    states = {row.name: row for row in frappe.get_all(QUEUE, filters={'name': ['in', [row.queue for row in rows]]},
                                                             fields=['name', 'status', 'creation'])} if rows else {}
    late = []
    for row in rows:
        queued = states.get(row.queue)
        if queued and queued.status in OPEN_STATES and row.problem not in mails.FINAL:
            row.since = get_datetime(row.failed_utc) if row.failed_utc else times.real(queued.creation)     # none: it met the switch off
            if row.since <= limit:
                late.append(row)
    # Those whose files could not even be taken out: only the queue knows them.
    noted = frappe.get_all(QUEUE, filters={'status': ['in', OPEN_STATES], 'error': ['like', f'{mails.WAITS}%']}, pluck='error')
    bare = [since for since in map(mails.waits_since, noted) if since and since <= limit]
    if late or bare:
        since = times.site(min([row.since for row in late] + bare))
        _alert('waiting', 'Mails with files are waiting', f'{len(late) + len(bare)} since {since:%d.%m.%Y %H:%M}. '
               + ('The mail queue shows them.' if True else 'Links in the ERP\'s mails are switched off.'))
    else:
        _alert('waiting', 'Mails with files are waiting', 'They have left.', 'resolved')
    if not frappe.db.exists(QUEUE, {'status': 'Error', 'error': ['in', list(mails.FINAL.values())]}):
        _alert('refused', 'A mail with a file was not sent', 'None is left.', 'resolved')
    slips = [row for row in late if row.employee and not row.told]
    if slips:
        _tell(_hr(), 'Payslip mails are waiting.', QUEUE, slips[0].queue)
        for row in slips:
            one = frappe.get_doc(mails.MAIL, row.name, for_update=True)
            one.told = 1
            service._save(one)


def sweep():
    """Every hour: what is kept beside a mail goes a day after all its mails have left (or Frappe has cleared them). The files and their links
    stay. The bytes beside a refused mail go after `erp_mail_refused_days`; sent again after that, it says that its file is gone."""
    if not frappe.db.table_exists(mails.MAIL):
        return
    old, groups = add_to_date(now_datetime(), days=-1), {}
    refused = add_to_date(now_datetime(), days=-service.settings()['erp_mail_refused_days'])
    for row in frappe.get_all(mails.MAIL, filters={'modified': ['<', old]}, fields=['mail_set', 'queue']):
        groups.setdefault(row.mail_set, []).append(row.queue)
    for mail_set, queues in groups.items():
        if frappe.db.count(mails.MAIL, {'mail_set': mail_set}) == len(queues) and not frappe.db.exists(
                QUEUE, {'name': ['in', queues], 'status': ['!=', 'Sent']}):
            frappe.db.delete(mails.FILE, {'mail_set': mail_set})
            frappe.db.delete(mails.MAIL, {'mail_set': mail_set})
        elif not frappe.db.exists(QUEUE, {'name': ['in', queues], 'status': ['in', OPEN_STATES]}) and not frappe.db.exists(
                mails.MAIL, {'mail_set': mail_set, 'modified': ['>=', refused]}):
            for name in frappe.get_all(mails.FILE, filters={'mail_set': mail_set, 'attachment': ['is', 'not set']}, pluck='name'):
                frappe.db.set_value(mails.FILE, name, {'content': None, 'source': None})
