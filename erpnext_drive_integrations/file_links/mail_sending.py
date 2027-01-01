"""Files in a mail, from the webmail and the phone app (P182; owner, 4 and 29 December 2026). The contract, with the way of
one mail step by step, is section 7 of docs/guides/files-and-links.md; the rules are in `mail_sending_rules.py`, the calls in
`mail_files.py`, and the mail server's question is in `mail_server.py`.

* **A file** (`Mail File`) comes from the person's computer in parts, or is named where it lies in Drive. From a computer it is
  scanned and kept in the Drive space "Mail files", which only the store's account is in. The mail itself never holds it.
* **`prepare`** makes everything one mail needs: a link for each outside recipient, one for all our own people, and the
  reference the mail server's filter asks with. A repeat with the same `request_id` gives the same answer.
* **`sending`** says for each hand-over whether it left. `not_sent` is said only after its links were withdrawn.
* **Nobody sees an address**, the sender neither: only the filter gets it.
* Every one of our own people may use this while `mail_files_for_everybody` is on: a mail to anybody carries its files this way, so a
  role stops people from writing mails. Off, it takes a maker role, as a link that somebody makes by hand always does.
"""
import json
import os
import secrets
import tempfile
from contextlib import contextmanager
from datetime import timedelta

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.drive_store import drive
from erpnext_drive_integrations.file_links import (drive_files, drive_history as history, erp_files, file_requests, file_rule, incoming,
                                                   inside_rules, kept_files, kinds, mail_links, mail_queued, mail_rules,
                                                   mail_sending_rules as mails, request_rules as asks, rule_table, rules, sent_files, service,
                                                   times, who_opens)
from erpnext_drive_integrations.phone_app import crash, signup

FILE, SENDING, HAND_OVER = mails.FILE, mails.SENDING, mails.HAND_OVER
LOCK_SECONDS = 25           # less than an app waits for an answer
PART_DAYS = 7               # what arrived of a file that was never finished; the app starts it again then
UNFINISHED = 'mail_unfinished'
UNFINISHED_TEXT = 'A mail did not reach everybody. Open Mail to finish it.'


def _refuse(code, exc=None, **more):
    response = getattr(frappe.local, 'response', None)
    if isinstance(response, dict):
        response.update(more)
    service.refuse(mails.MESSAGES[code], code, exc)


def _enter():
    """The switch, and one of our own people."""
    service.require_feature()
    user = crash.require_user()
    if not kept_files.colleague(user):
        service.refuse('You do not have access to this.', 'not_allowed', frappe.PermissionError)
    return user, service.settings()


def _may(user, values):
    """Whether this person may put files into mails. One switch: everybody, or the maker roles only."""
    return bool(values['mail_files_for_everybody']) or rules.may_make(frappe.get_roles(user), rules.lines(values['maker_roles']))


def _enter_to_send():
    """Not asked where a mail is on its way already: it goes on also when a switch changes."""
    user, values = _enter()
    if not values['mail_put_links']:        # the mail server would not put the links in
        _refuse('not_available', frappe.PermissionError)
    if not _may(user, values):
        service.require_maker(user, values)
    return user, values


def write(doc):
    doc.flags.file_links_service = True
    if doc.get('name'):
        doc.save(ignore_permissions=True)
    else:
        doc.insert(ignore_permissions=True)
    return doc


def _once(method, request_id, action, content):
    """As every call with a `request_id`, but here it must be there: a crash may come at any moment."""
    from erpnext_drive_integrations.custom_hr import request_log
    if not request_log.clean(request_log.given(request_id)):
        request_log.refuse(request_log.NEEDED, 'request_id_needed')
    return request_log.once(method, request_id, action, content=content)


def _list(value):
    if isinstance(value, str):
        try:
            value = json.loads(value) if value.strip().startswith('[') else [value]
        except ValueError:
            value = [value]
    return [str(one).strip() for one in value if str(one or '').strip()] if isinstance(value, (list, tuple)) else []


def limits(values):
    """What the app may say no to before it uploads anything; also in the app's start answer."""
    return {'file_mb': min(values['max_file_mb'], incoming.SCANNER_MAX_MB), 'files': values['mail_files_max'],
            'recipients': values['mail_recipients_max'], 'refused_types': rule_table.names_refused('mail'),
            'picture_kb': values['mail_picture_max_kb']}


def for_start():
    """The start answer's `mail_files`: None while links in mails are not on here."""
    if not service.feature_on() or not frappe.db.exists('DocType', SENDING):
        return None
    values = service.settings()
    return limits(values) if values['mail_put_links'] and _may(frappe.session.user, values) else None


# ---------- one file ----------

def _place(name, make=False):
    if not mail_rules.POINTER_NAME.fullmatch(str(name)):
        raise ValueError('name')
    folder = frappe.get_site_path('private', 'mail_files')
    if make:
        os.makedirs(folder, mode=0o700, exist_ok=True)
    return os.path.join(folder, str(name))


def _have(name):
    path = _place(name)
    return os.path.getsize(path) if os.path.exists(path) else 0


def _row(user, file):
    """A file this person put into a mail, or None."""
    name = file if isinstance(file, str) and mail_rules.POINTER_NAME.fullmatch(file) else None
    row = name and frappe.db.get_value(FILE, name, ['name', 'user', 'state'], as_dict=True)
    return row if row and row.get('user') == user and row.get('state') in (mails.COMING, mails.READY) else None


def _own(user, file, locked=False):
    if not _row(user, file):
        _refuse('file_not_found', frappe.DoesNotExistError, files=[str(file or '')[:140]])
    return frappe.get_doc(FILE, file, for_update=locked)


def _used(doc):
    doc.last_used_utc = times.utc_now()
    return write(doc)


def _answer(doc, values):
    return {'file': doc.name, 'name': doc.file_name, 'size': int(doc.size or 0), 'ready': doc.state == mails.READY,
            'needs_code': rules.sensitive(doc.path or doc.file_name, rules.lines(values['sensitive_words']))}


@contextmanager
def _alone(file):
    """One call at a time for one file. The other one takes long (a large file is being scanned): ask again."""
    from frappe.utils.file_lock import LockTimeoutError
    from frappe.utils.synchronization import filelock

    from erpnext_drive_integrations.custom_hr import request_log
    name = str(file) if mail_rules.POINTER_NAME.fullmatch(str(file or '')) else 'none'
    try:
        with filelock(f'mail-file-{name}', timeout=LOCK_SECONDS):
            yield
    except LockTimeoutError:
        request_log.in_progress()


def start(name=None, size=None, request_id=None):
    user, values = _enter_to_send()
    number, most = asks.number(size), limits(values)
    try:
        clean = inside_rules.upload_name(incoming.clean_name(name) if str(name or '').strip() else '', most['refused_types'])
    except rules.LinkError as error:
        _refuse(error.code)
    if not number:
        _refuse('file_empty')
    if number > most['file_mb'] * service.MB:
        _refuse('file_too_large')

    def make():
        signup.limited('mail-file', user, service.DAY, values['mail_files_per_person_day'])
        doc = _used(frappe.get_doc({'doctype': FILE, 'user': user, 'file_name': clean, 'size': number, 'state': mails.COMING,
                                    'source': mails.UPLOADED, 'sent': 0}))
        return {'file': doc.name, 'part_bytes': asks.PART_BYTES}
    return dict(_once('mail_file_start', request_id, make, {'name': str(name), 'size': str(size)}), received=0)


def part(file=None, start=None, content=b''):
    user, _ = _enter()
    with _alone(file):
        doc, first = _own(user, file, locked=True), asks.number(start)
        coming, size = doc.state == mails.COMING, int(doc.size)
        have = _have(doc.name) if coming else size
        if (not coming or first is None or first > have or not 0 < len(content) <= asks.PART_BYTES
                or first + len(content) > size):
            _refuse('part_invalid', received=have)
        # Enough for a few new starts of the whole file, in small parts too; not for filling the network for an hour.
        if (not signup.count('mail-file-bytes', doc.name, service.HOUR, 5 * size + 20 * asks.PART_BYTES, by=len(content))
                or not signup.count('mail-file-part', doc.name, service.HOUR, 5 * (size // mails.PART_LEAST + 1) + 200)):
            service.refuse(rules.MESSAGES['rate_limited'], 'rate_limited')
        file_requests._written(_place(doc.name, make=True), content, first)
        _used(doc)
        return {'file': doc.name, 'received': first + len(content)}


def state(file=None):
    user, _ = _enter()
    doc = _own(user, file)
    ready, size = doc.state == mails.READY, int(doc.size or 0)
    return {'file': doc.name, 'name': doc.file_name, 'size': size, 'received': size if ready else _have(doc.name), 'ready': ready}


def finish(file=None, sha256=None):
    """Everything has arrived: compared with what the app says it sent, scanned, and kept in Drive. Repeated, it answers the
    same."""
    user, values = _enter()
    with _alone(file):
        doc = _own(user, file, locked=True)     # as it is now: the first call may have finished it while this one waited
        if doc.state != mails.READY:
            path, have = _place(doc.name), _have(doc.name)
            if have != int(doc.size):
                _refuse('part_invalid', received=have)
            found = incoming.fingerprint(path)
            if not rules.same(str(sha256 or '').strip().lower(), found[0]):
                kept_files.remove(path)
                _refuse('file_changed', received=0)
            said, detail = incoming.in_turn(lambda: incoming.scan(path))
            if said == incoming.INFECTED:
                kept_files.remove(path)
                doc.state, doc.scan = mails.GONE, str(detail)[:140]
                write(doc)
                frappe.db.commit()      # the refusal below would undo it
                _refuse('virus')
            if said == incoming.NOT_SCANNED:
                _refuse('not_ready')
            kinds.remember_file(found[0], path)
            try:
                with open(path, 'rb') as stream:
                    no = rule_table.look('mail', stream, doc.file_name, sending=True)
            except file_rule.Unchecked as error:
                if str(error) == 'memory':
                    _refuse('not_ready')
                no = error              # the same at every try
            if no:
                kept_files.remove(path)
                doc.state = mails.GONE
                write(doc)
                frappe.db.commit()      # the refusal below would undo it
                if isinstance(no, file_rule.Unchecked):
                    _refuse('file_uncheckable')
                rule_table.refuse(no)
            # What the scanner could not read whole (a very large archive) is no virus; our own person sends it.
            doc.scan, doc.sha256 = '' if said == incoming.CLEAN else 'not read whole', found[0]
            _into_drive(doc, path)
            frappe.db.after_commit.add(lambda: kept_files.remove(path))
        return _answer(doc, values)


def _into_drive(doc, path):
    """Keep the file at `path` in "Mail files". A run that broke off has stored it already: then it is proved."""
    try:
        space_id, place = sent_files._space(), f'{doc.name}/{rules.file_name(doc.file_name)}'
        with open(path, 'rb') as stream:
            try:
                drive_files.store(space_id, place, stream)
            except drive_files.FileThere:
                pass
        if sent_files._stored(space_id, place) != (doc.sha256, int(doc.size)):
            raise drive.DriveError('What Drive kept is not the file.')
        found = drive_files.resolve(space_id, place)
    except (drive.DriveError, ValueError) as error:
        quiet.log('Files in a mail: Drive could not take a file', error)
        service.refuse(rules.MESSAGES['drive_unavailable'], 'drive_unavailable')
    doc.space_id, doc.path, doc.file_id, doc.state = space_id, found['path'], found['file_id'], mails.READY
    return _used(doc)


def current_limits():
    """For the webmail, which has no start answer: {on: false}, or the limits."""
    _enter()
    found = for_start()
    return dict(found, on=True) if found else {'on': False}


def from_drive(project=None, path=None, attachment=None, space_id=None, request_id=None):
    """A file that lies in Drive already: no copy is made. The version of now is what goes out, also when it is changed before
    the mail is sent. Drive's own chooser names the space; a space that is no project's (a person's own) is `no_access`, and the
    client sends the file itself."""
    user, values = _enter_to_send()
    if space_id and not project and not attachment:
        project = frappe.db.get_value('Drive Project Space', {'space_id': str(space_id)}, 'project')
        if not project:
            service.refuse('You do not have access to this file.', 'no_access', frappe.PermissionError)

    def make():
        signup.limited('mail-file', user, service.DAY, values['mail_files_per_person_day'])
        found, home, _ = mail_links._file(user, project, path, attachment)
        found = dict(found)
        if found['size'] > values['max_file_mb'] * service.MB:
            _refuse('file_too_large')
        if found.get('sha256'):
            spool, _ = erp_files._spool(erp_files.readable(user, attachment))
        else:
            spool = tempfile.SpooledTemporaryFile(max_size=service.SPOOL_MEMORY)
        with spool:
            if not found.get('sha256'):
                found['sha256'], found['size'] = service.proof(found, values, into=spool)
            if not found['size']:
                _refuse('file_empty')
            rule_table.check('mail', spool, found['name'], sending=True)
        return _answer(_used(frappe.get_doc({
            'doctype': FILE, 'user': user, 'state': mails.READY, 'sent': 0, 'project': home, 'attachment': attachment or None,
            'source': mails.FROM_RECORD if attachment else mails.FROM_DRIVE, 'file_name': rules.file_name(found['name']),
            **{key: found[key] for key in ('size', 'sha256', 'space_id', 'path', 'file_id')}})), values)
    return _once('mail_file_from_drive', request_id, make, {'project': project, 'path': path, 'attachment': attachment})


def remove(file=None):
    """The person took the file out of the mail. One that is on its way out, or was sent, stays."""
    user, _ = _enter()
    known = isinstance(file, str) and mail_rules.POINTER_NAME.fullmatch(file) and frappe.db.get_value(FILE, file, ['user', 'state'], as_dict=True)
    if known and known.get('user') == user and known.get('state') in (mails.REMOVED, mails.GONE):
        return {'code': 'done'}         # the first answer was lost
    doc = _own(user, file, locked=True)
    if not doc.sent and not _on_its_way(doc):
        doc.state = mails.REMOVED       # the hourly job deletes what is kept of it
        write(doc)
    return {'code': 'done'}


def _on_its_way(doc):
    """In a mail of which it is not certain yet that it left; until it is, the file has no mark of its own."""
    return any(doc.name in _names(row.get('files')) for row in frappe.get_all(
        SENDING, filters={'user': doc.user, 'settled': 0}, fields=['files']))


def open_file(file=None):
    """The file as it went out, for the person who sent it (the card in Sent). Answers as `service.download`."""
    user, values = _enter()
    signup.limited('file-fetch', user, service.HOUR, values['fetches_per_person_hour'])
    doc = _own(user, file)
    if doc.state != mails.READY:
        _refuse('not_ready')
    spool, sha256, size, problem = service._fetch(frappe._dict(
        {key: doc.get(key) for key in ('space_id', 'path', 'file_id', 'sha256', 'size')}, always_latest=0), values)
    if problem:
        return service._no(problem)
    spool.seek(0)
    return {'ok': True, 'file': spool, 'name': doc.file_name, 'size': size, 'sha256': sha256}


def received(ident=None):
    """The file behind an address that opens for our own people only. Answers as `service.download`."""
    user, values = _enter()
    if service.company_link(ident) or not kept_files.openable():
        return service.open_company(ident, user)
    signup.limited('file-fetch', user, service.HOUR, values['fetches_per_person_hour'])
    row, found = kept_files.open_file(ident, user)
    if row:
        return {'ok': True, 'file': found, 'name': row.get('file_name'), 'size': row.get('size'), 'sha256': row.get('sha256')}
    code = 'no_access' if found in ('not_company', 'not_recipient') else found
    return {'ok': False, 'code': code, 'message': mails.MESSAGES.get(code) or rules.MESSAGES[code]}


# ---------- prepare ----------

def _names(files):
    return [one['file'] for one in json.loads(files or '[]')]


def _still_there(user, doc):
    """Whether a file that was named in Drive is there, and its sender may still read it."""
    if doc.source == mails.UPLOADED:
        return True
    if doc.source == mails.FROM_RECORD:
        row = frappe.db.get_value(mail_rules.POINTER, doc.attachment, erp_files.FIELDS, as_dict=True)
        allowed = bool(row) and not row.get('removed') and erp_files.may(row.get('reference_doctype'), row.get('reference_name'), 'read')
    else:
        from erpnext_drive_integrations.drive_store import api as store
        try:
            store.require_folder(doc.path, store.project_folders(doc.project, user))
            allowed = True
        except frappe.PermissionError:
            allowed = False
    return allowed and bool(history.by_id(doc.file_id))


def _chosen(user, names):
    """The mail's files, or a refusal that names every one that is gone (or not there yet) at once."""
    rows = {name: _row(user, name) for name in dict.fromkeys(names)}
    docs = {name: frappe.get_doc(FILE, name) for name, row in rows.items() if row}
    gone = [name for name in rows if name not in docs or (docs[name].state == mails.READY and not _still_there(user, docs[name]))]
    waiting = [name for name, doc in docs.items() if doc.state != mails.READY]
    if gone:
        _refuse('file_not_found', frappe.DoesNotExistError, files=gone)
    if waiting:
        _refuse('not_ready', files=waiting)
    return list(docs.values())


def _source(row):
    """A stored file as `service.make` takes it, with its proof."""
    return {'name': row.file_name, 'size': int(row.size or 0), 'etag': '', 'checksum': '',
            **{key: row.get(key) for key in ('space_id', 'path', 'file_id', 'sha256')}}


def _for_outside(user, addresses):
    """The files behind addresses of ours that open for our own people only, as links are made from them: {id: file}. One that
    came in by mail lies on this server and is copied into "Mail files" once."""
    out, bad, stored = {}, {'file_not_found': [], 'no_access': [], 'in_archive': [], 'mailbox_unknown': []}, {}
    for address in dict.fromkeys(addresses):
        ident = mails.inside_id(address)
        link = ident and service.company_link(ident)
        if link:
            row = frappe.get_doc(rules.DOCTYPE, link)
            no = who_opens.may_open(who_opens.SENT, link, user)
            if no:
                bad[no].append(address)
            elif rules.refusal(row.state, times.ends(row), times.utc_now(), 0, 1):
                bad['file_not_found'].append(address)
            out[ident] = _source(row)
            continue
        row, problem = kept_files.find(ident, user) if ident else (None, 'file_not_found')
        if problem:
            bad[{'not_company': 'no_access', 'not_recipient': 'no_access', 'mailbox_unknown': 'mailbox_unknown'}.get(problem, 'file_not_found')].append(address)
        elif int(row.get('in_archive') or 0):
            bad['in_archive'].append(address)
        else:
            out[ident], stored[ident] = None, (address, row)        # its place keeps the order
    _all_there(bad)
    for ident, (address, row) in stored.items():
        doc = _copy_of(user, row)
        if doc:
            out[ident] = _source(doc)
        else:
            bad['file_not_found'].append(address)
    _all_there(bad)
    return out


def _all_there(bad):
    """One answer names every file it is about, so the person is not told of them one by one."""
    for code, files in bad.items():
        if files:
            _refuse(code, {'file_not_found': frappe.DoesNotExistError, 'no_access': frappe.PermissionError}.get(code), files=files)


def _copy_of(user, row):
    known = frappe.db.get_value(FILE, {'origin': row.get('name'), 'state': mails.READY}, 'name')
    if known:
        return _used(frappe.get_doc(FILE, known, for_update=True))
    path = kept_files.path(row.get('name'))
    if not os.path.exists(path) or incoming.fingerprint(path) != (row.get('sha256'), int(row.get('size'))):
        return None
    return _into_drive(_used(frappe.get_doc({
        'doctype': FILE, 'user': user, 'state': mails.COMING, 'source': mails.RECEIVED, 'sent': 0, 'origin': row.get('name'),
        'file_name': row.get('file_name'), 'size': row.get('size'), 'sha256': row.get('sha256')})), path)


def prepare(files=None, sent_from=None, to=None, cc=None, bcc=None, message_id=None, inside_links=None, hold_for=None, request_id=None):
    """Everything one mail needs, or a refusal before anything goes out."""
    from erpnext_drive_integrations.custom_hr import request_log
    user, values = _enter()
    content = {'files': _list(files), 'from': str(sent_from), 'to': str(to), 'cc': str(cc), 'bcc': str(bcc),
               'message_id': str(message_id), 'inside_links': _list(inside_links),
               **({} if hold_for in (None, '') else {'hold_for': str(hold_for)})}
    if request_log.is_repeat('mail_prepare', request_id):
        return _prepared(_once('mail_prepare', request_id, lambda: None, content)['sending'])
    _enter_to_send()
    seen, hidden = mail_links.recipients(to, cc, bcc)
    everyone, names, inside = seen + hidden, content['files'], content['inside_links']
    if not everyone:
        _refuse('recipients_needed')
    if len(everyone) > values['mail_recipients_max']:
        _refuse('too_many_recipients')
    if len(names) + len(inside) > values['mail_files_max']:
        _refuse('too_many_files')
    if not names and not inside:
        _refuse('file_not_found', files=[])
    try:
        address, ident = rules.email(sent_from), mails.message_id(message_id)
        hold = mails.hold(hold_for, values)
    except rules.LinkError as error:
        service.refuse_error(error)
    if not address:
        service.refuse('Say which address the mail is sent from.', 'email_invalid')
    docs = _chosen(user, names)
    plan = mails.plan(everyone, mail_rules.domains(values['company_mail_domains']))
    swaps = _for_outside(user, inside) if any(not ours for _, ours in plan) else {}
    if swaps:
        frappe.db.commit()      # copies stay: should the rest fail, the next try finds them

    def make():
        signup.limited('mail-with-files', user, service.DAY, values['mails_with_files_per_person_day'])
        return {'sending': _make(user, values, address, ident, docs, plan, swaps, hold, request_id)}
    return _prepared(_once('mail_prepare', request_id, make, content)['sending'])


def _make(user, values, address, ident, docs, plan, swaps, hold, request_id):
    seed, now = secrets.token_urlsafe(32), times.utc_now()
    sending = write(frappe.get_doc({
        'doctype': SENDING, 'user': user, 'from_address': address, 'message_id': ident, 'state': mails.OPEN, 'settled': 0,
        'prepared_utc': now, 'until_utc': now + timedelta(hours=values['mail_file_send_hours'], seconds=hold), 'told': 0,
        'hold_seconds': hold,
        'files': json.dumps([{'file': d.name, 'name': d.file_name, 'size': int(d.size or 0)} for d in docs]),
        'token_seed': seed, 'token_digest': digest_of(rules.token(service.secret(), seed))})).name
    for position, (people, ours) in enumerate(plan):
        one = write(frappe.get_doc({
            'doctype': HAND_OVER, 'sending': sending, 'position': position, 'recipients': '\n'.join(people),
            'inside': 1 if ours else 0, 'state': mails.OPEN, 'from_address': address}))
        made = [service.make(project=project, for_whom=mail_rules.whom(people), recipient_email=None if ours else people[0],
                             through=mail_rules.THROUGH_MAIL, request_id=request_id, file=file, recipients=people,
                             mail=(sending, one.name, ours, hold))['link']
                for file, project in [(_source(doc), doc.project) for doc in docs]
                + [(file, None) for file in (() if ours else swaps.values())]]
        if swaps and not ours:
            from frappe.utils.password import encrypt
            # The address our own people open is a secret too, so the record holds it unreadable.
            one.swaps = encrypt(json.dumps(list(zip(swaps, made[len(docs):], strict=True))))
            write(one)
    for doc in docs:
        _used(frappe.get_doc(FILE, doc.name, for_update=True))
    return sending


def digest_of(reference):
    return mails.digest(service.secret(), 'reference', reference)


def hand_overs(sending, locked=False):
    """Locked: as they are now, not as this request first saw them; the mail server may have asked in between."""
    names = frappe.get_all(HAND_OVER, filters={'sending': sending}, pluck='name')
    return sorted((frappe.get_doc(HAND_OVER, name, for_update=locked) for name in names), key=lambda one: int(one.position or 0))


def _prepared(name):
    """The answer. A repeat that waited for the first call began to read before that call had ended, so it looks anew: the
    commit ends its old view of the data. What the first call made is whole by then, and the same request ID finds it."""
    frappe.db.commit()
    sending = frappe.get_doc(SENDING, name)
    files = json.loads(sending.files or '[]')
    return {'reference': rules.token(service.secret(), sending.token_seed), 'header': mails.HEADER,
            'text': mails.block_text(files), 'html': mails.block_html(files, sending.name),
            'hand_overs': [{'recipients': rules.lines(one.recipients)} for one in hand_overs(name)],
            'hold_seconds': int(sending.hold_seconds)}


# ---------- what became of it ----------

def _mine(user, reference):
    """The sending behind a reference, for the person who started it; for anybody else it is not there."""
    token = rules.read_token(reference)
    row = token and frappe.db.get_value(SENDING, {'token_digest': digest_of(token)}, ['name', 'user'], as_dict=True)
    if not row or row.get('user') != user:
        _refuse('not_found', frappe.DoesNotExistError)
    return frappe.get_doc(SENDING, row.get('name'), for_update=True)


def withdraw(one, user):
    """The links of a hand-over hand nothing over from now on."""
    for name in frappe.get_all(rules.DOCTYPE, filters={'mail_hand_over': one.name, 'state': rules.OPEN}, pluck='name'):
        doc = service._lock(name)
        if doc.state == rules.OPEN:
            doc.state, doc.revoked_by, doc.revoked_at = rules.REVOKED, user, now_datetime()
            doc.code_digest = doc.code_expires_at = doc.code_ends_utc = None
            service._save(doc)


def _not_sent(one, user):
    withdraw(one, user)         # first; then it is said
    one.state, one.settled_utc = mails.NOT_SENT, times.utc_now()
    write(one)


def settle(sending):
    """Ask the mail server's word for every hand-over that waits for it. Answers the hand-overs as they are now."""
    rows, now = hand_overs(sending.name, locked=True), times.utc_now()
    for one in rows:
        if one.state != mails.WAITING:
            continue
        said = mail_queued.answer(one.from_address, rules.lines(one.recipients), sending.message_id, one.last_asked_utc)
        if said == 'not_sent':
            _not_sent(one, sending.user)
        elif said == 'sent':
            one.state, one.settled_utc = mails.SENT, now
            write(one)
    left = [one.name for one in rows if one.state == mails.SENT]
    sure = sending.outcome == 'not_sent' or mails.too_late(_first(sending), int(sending.hold_seconds), now)
    if left and sure:           # nobody can take it back: its files are kept as long as mail
        ids = {row['file_id'] for row in frappe.get_all(rules.DOCTYPE, filters={'mail_hand_over': ['in', left]}, fields=['file_id'])}
        for name in frappe.get_all(FILE, filters={'file_id': ['in', sorted(ids)], 'sent': 0}, pluck='name'):
            doc = frappe.get_doc(FILE, name, for_update=True)
            doc.sent = 1
            write(doc)
    if sending.state == mails.ENDED and not sending.settled and not any(one.state == mails.WAITING for one in rows):
        if sure or not left:
            sending.settled = 1
            write(sending)
    return rows


def _first(sending):
    return get_datetime(sending.first_asked_utc) if sending.first_asked_utc else None


def sending(reference=None):
    user, _ = _enter()
    doc, now = _mine(user, reference), times.utc_now()
    until = get_datetime(doc.until_utc)
    answer = {'state': 'ended' if doc.state == mails.ENDED or now > until else 'open',
              'hand_overs': [{'recipients': rules.lines(one.recipients), 'state': mails.STATES[one.state]} for one in settle(doc)],
              'can_withdraw': mails.held(_first(doc), int(doc.hold_seconds), now), 'hold_left': mails.left(_first(doc), int(doc.hold_seconds), now),
              'until': f'{until:%Y-%m-%dT%H:%M:%SZ}'}
    return answer


def outcome(reference=None, result=None, missing=None):
    """What the app says became of the mail. Its word never takes a link from somebody who may have the mail."""
    user, _ = _enter()
    doc = _mine(user, reference)
    if result not in mails.OUTCOMES:
        _refuse('not_found', frappe.DoesNotExistError)
    if doc.outcome and (result != 'not_sent' or doc.outcome == 'not_sent'):     # said before; only taking it back may still follow
        return {'code': 'done'}
    rows, now = settle(doc), times.utc_now()
    if result == 'not_sent' and any(one.state in (mails.WAITING, mails.SENT) and mails.too_late(
            get_datetime(one.asked_utc), int(doc.hold_seconds), now) for one in rows):
        _refuse('already_sent')
    for one in rows:
        # Not sent: all were cancelled within the hold. Else only what the mail server never asked for.
        if one.state == mails.OPEN or (result == 'not_sent' and one.state != mails.NOT_SENT):
            _not_sent(one, user)
    doc.outcome, doc.state = result, mails.ENDED
    doc.missing = '\n'.join(_list(missing))[:2000] if result == 'partly' else None
    write(doc)
    settle(doc)
    _done_with(doc)
    return {'code': 'done'}


# ---------- the jobs ----------

def every_minute():
    """Every hand-over gets its answer also when the app is closed, and a mail that only some have is told to its sender."""
    if not service.feature_on() or not frappe.db.exists('DocType', SENDING):
        return
    for name in frappe.get_all(SENDING, filters={'settled': 0}, pluck='name'):
        sent_files._safely(lambda name=name: _look(name))


def _look(name):
    doc, now = frappe.get_doc(SENDING, name, for_update=True), times.utc_now()
    first = _first(doc)
    if not first and doc.state == mails.OPEN:
        return
    states = {one.state for one in settle(doc)}
    values = service.settings()
    # Somebody was missed: told soon, also when the mail itself leaves only next week.
    hold = int(doc.hold_seconds) if states == {mails.SENT} else min(int(doc.hold_seconds), values['mail_hold_seconds'])
    if doc.state == mails.ENDED or doc.told or mails.WAITING in states or now < first + timedelta(
            seconds=hold, minutes=values['mail_unfinished_minutes']):
        return
    if states == {mails.SENT}:              # all have it; the app has only not said so
        doc.outcome, doc.state = 'sent', mails.ENDED
        write(doc)
        settle(doc)
        return
    doc.told = 1
    write(doc)
    if mails.SENT in states:
        from erpnext_drive_integrations.notifications import service as notices
        notices.notify([doc.user], 'work', SENDING, doc.name, reason=UNFINISHED)
        notices.notify([doc.user], 'inform', SENDING, doc.name, reason=UNFINISHED, text=UNFINISHED_TEXT)


def _done_with(doc):
    if doc.told:
        from erpnext_drive_integrations.notifications import service as notices
        notices.resolve(SENDING, doc.name)


def _end(name):
    doc = frappe.get_doc(SENDING, name, for_update=True)
    for one in settle(doc):
        if one.state == mails.OPEN:
            _not_sent(one, doc.user)
    doc.state = mails.ENDED
    write(doc)
    settle(doc)
    _done_with(doc)


def sweep():
    """Hourly: references past their time end, and files that nobody sent go."""
    if not service.feature_on() or not frappe.db.exists('DocType', SENDING):
        return
    now = times.utc_now()
    for name in frappe.get_all(SENDING, filters={'state': mails.OPEN, 'until_utc': ['<', now]}, pluck='name'):
        sent_files._safely(lambda name=name: _end(name))
    unsent = {'sent': 0, 'last_used_utc': ['<', now - timedelta(days=service.settings()['mail_file_unsent_days'])]}
    old = frappe.get_all(FILE, filters={'state': mails.REMOVED}, pluck='name')
    for state_now in (mails.COMING, mails.READY):
        old += frappe.get_all(FILE, filters=dict(unsent, state=state_now), pluck='name')
    for name in old:
        sent_files._safely(lambda name=name: _forget(name))
    for name in frappe.get_all(FILE, filters={'state': mails.COMING, 'last_used_utc': ['<', now - timedelta(days=PART_DAYS)]},
                               pluck='name'):
        kept_files.remove(_place(name))


def _forget(name):
    """A file that was never sent. Of one from a project only this record goes; the file itself is the project's."""
    with _alone(name):
        doc = frappe.get_doc(FILE, name, for_update=True)
        if doc.sent or _on_its_way(doc):
            return
        kept_files.remove(_place(name))
        if doc.source in (mails.UPLOADED, mails.RECEIVED) and doc.path:
            for row in frappe.get_all(sent_files.SENT, filters={'file_id': doc.file_id, 'state': sent_files.IN_DRIVE}, pluck='name'):
                version = frappe.get_doc(sent_files.SENT, row, for_update=True)
                version.state = sent_files.OVER         # a link was made, and its mail never left
                sent_files._write(version)
            history.destroy(doc.space_id, doc.path)
        doc.state = mails.GONE
        write(doc)
