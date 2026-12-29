"""Asking for an outside access, saying yes to it and ending it (P414).

Somebody of a department asks; the head of that department confirms, or asked for it; then one administrator, who neither asked nor confirmed,
approves once for the whole team. Only then do the accounts exist. The end is a moment in the record that every request looks at
(readers.py); the job here follows with the account, the sign-in service and the notices.
"""
import html

import frappe

from erpnext_drive_integrations.outside_access import browser_key, guards, readers, rules, texts

Refused = rules.Refused


def _refuse(code, **values):
    guards.refuse(code, frappe.ValidationError, **values)


def _same(a, b):
    from erpnext_drive_integrations.custom_hr import owner_rules
    return owner_rules.one_account(a, b)


def _today():
    return rules.day(str(frappe.utils.today()))


def _now():
    return frappe.utils.now_datetime()


# ---------- who ----------

def department_of(user):
    return frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'department')


def heads_of(department):
    from erpnext_drive_integrations.custom_hr import access, installed
    return sorted(user for user, theirs in (installed.heads() or {}).items() if department in theirs and access.works_here(user))


def is_head(user, department):
    return any(_same(user, each) for each in heads_of(department))


def administrators():
    from erpnext_drive_integrations.custom_hr import access, administrators as office
    return sorted(user for user in office.holders() if access.works_here(user))


def _staff():
    """Whoever asks or answers: an account of the company, itself signed in; never an outside reader."""
    user = frappe.session.user
    if user in ('Guest', 'Administrator') or readers.is_outside(user) or not frappe.db.exists('Employee', {'user_id': user, 'status': 'Active'}):
        _refuse('outside_closed')
    return user


# ---------- asking ----------

def ask(people, firm, projects, kinds, first, last, reason, reads_on=None):
    """The name of the request. By the head it is confirmed already. `reads_on`: where they read; the head confirms it with the rest, on the key phone."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    user = _staff()
    department = department_of(user)
    if not department or not heads_of(department):
        _refuse('no_head')
    try:
        people = rules.addresses(frappe.parse_json(people) if isinstance(people, str) and people.lstrip().startswith('[') else people)
        firm, reason = rules.words(firm, 'firm_missing', 80), computer_changes.typed_reason(rules.words(reason, 'reason_missing', 500))
        if '<' in firm + reason or '>' in firm + reason:
            raise Refused('firm_missing' if '<' in firm or '>' in firm else 'reason_missing')       # Frappe would change it when it is saved
        most = readers.setting('outside_days_most')
        try:
            first, last = rules.period(first, last, _today(), most)
        except Refused as error:
            _refuse(error.code, days=most)
        projects, kinds = _chosen(projects, 'projects_missing', rules.MOST_PROJECTS), _chosen(kinds, 'kinds_missing', len(rules.KINDS))
        if not set(kinds) <= set(rules.KINDS):
            raise Refused('kinds_missing')
        reads_on = 'Own laptop' if reads_on in (None, '') else reads_on
        if not isinstance(reads_on, str) or reads_on not in rules.READS_ON:
            raise Refused('places_missing')
    except Refused as error:
        _refuse(error.code)
    if frappe.db.count('Project', {'name': ['in', projects]}) != len(projects):
        _refuse('projects_missing')
    for each in people:
        _free(each, first, last)
    head = is_head(user, department)
    doc = frappe.get_doc({'doctype': rules.CASE, 'firm': firm, 'department': department, 'state': rules.CONFIRMED if head else rules.ASKED,
                          'people': [{'user': each} for each in people], 'projects': [{'project': each} for each in projects],
                          'kinds': '\n'.join(kinds), 'reads_on': reads_on, 'first_day': str(first), 'last_day': str(last), 'reason': reason,
                          'asked_by': user, 'asked_at': _now(), **({'confirmed_by': user, 'confirmed_at': _now()} if head else {})})
    doc.flags.outside_access = True
    if len(_asked(doc)) > computer_changes.VALUE_MAX:
        _refuse('too_many_people')          # the key phone could not show it all
    doc.insert(ignore_permissions=True)
    _tell(_others(user) if head else heads_of(department), 'notice_ask_admin' if head else 'notice_ask_head', doc, by=user)
    return doc.name


def _chosen(value, code, most):
    value = frappe.parse_json(value) if isinstance(value, str) else value
    if not isinstance(value, list) or not value or not all(isinstance(each, str) and each for each in value):
        raise Refused(code)
    value = list(dict.fromkeys(value))
    if len(value) > most:
        raise Refused(code)
    return value


def _free(address, first, last, but=None):
    """The address belongs to nobody of the company, and to no other access in these days."""
    readers.forget()
    if address not in readers.everybody() and frappe.db.exists('User', address) or any(
            frappe.db.exists('Employee', {field: address}) for field in ('user_id', 'company_email', 'personal_email', 'prefered_email')):
        _refuse('address_has_account', address=html.escape(address))
    for row in frappe.get_all(rules.PERSON, filters={'user': address, 'parenttype': rules.CASE, 'released': 0}, fields=['parent']):
        other = frappe.db.get_value(rules.CASE, row['parent'], ['state', 'first_day', 'last_day'], as_dict=True)
        if row['parent'] != but and other and other['state'] in (*rules.WAITING, rules.APPROVED) and rules.day(other['first_day']) <= last and first <= rules.day(other['last_day']):
            _refuse('address_reads_already')


def _case(name, *states):
    """The request, locked until this call ends, in one of these states."""
    if not isinstance(name, str) or not frappe.db.exists(rules.CASE, name):
        _refuse('outside_closed')
    doc = frappe.get_doc(rules.CASE, name, for_update=True)
    if doc.state not in states:
        _refuse('answered_already')
    return doc


def _save(doc, **values):
    doc.update(values)
    doc.flags.outside_access = True
    doc.save(ignore_permissions=True)


def _end(doc, **values):
    """What takes something away, or only notes it. It is saved also when a department, a project or an account named in the access is gone since: that must
    keep nobody's access open, nor stop the job for everybody else. Making, confirming and approving an access go through `_save`, which checks them."""
    doc.flags.ignore_links = True
    _save(doc, **values)


# ---------- the yes, on the key phone ----------

PAGE = 'outside_access'


def _asked(doc):
    """What the phone shows and its signature covers: the facts of the request and no words of ours (none are agreed for it). The reason stands
    in its own place there."""
    return '\n'.join([doc.firm, *(row.user for row in doc.people), *(row.project for row in doc.projects), ', '.join(rules.doctypes(doc.kinds.split())),
                      doc.reads_on or 'Own laptop', f'{doc.first_day} - {doc.last_day}'])


def question(name):
    """The code on the computer: for the head while the request is asked, for another administrator when it is confirmed. Decides nothing."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    doc = _case(name, *rules.WAITING)
    _may_say_yes(_staff(), doc)
    user, record = computer_changes.require_admin_computer(outside=doc.state == rules.ASKED)
    return computer_changes.keep(user, record, PAGE, doc.name, '', _asked(doc), doc.reason)


def _may_say_yes(user, doc):
    if doc.state == rules.ASKED:
        if not is_head(user, doc.department):
            _refuse('head_only')
        return
    _administrator()
    if _same(user, doc.asked_by) or _same(user, doc.confirmed_by):
        _refuse('another_administrator')


def about(change):
    """`computer_changes.show`: (label, default, range). The label is the record's own name."""
    from erpnext_drive_integrations.custom_hr import admin_phone
    doc = frappe.get_doc(rules.CASE, change.setting_key) if frappe.db.exists(rules.CASE, change.setting_key) else None
    if not doc or doc.state not in rules.WAITING or _asked(doc) != change.new_value or doc.reason != change.reason:
        admin_phone.refuse_changed()
    _may_say_yes(frappe.session.user, doc)
    return rules.CASE, '', None


def approve(change, user, note):
    """`computer_changes.confirm`, after the person, the phone, the signature and the question were checked."""
    about(change)
    (_confirm if frappe.db.get_value(rules.CASE, change.setting_key, 'state') == rules.ASKED else _approve)(change.setting_key)
    return {'code': 'done', 'page': change.setting_page, 'key': change.setting_key, 'value': change.new_value}


# ---------- the head ----------

def _confirm(name):
    user = _staff()
    doc = _case(name, rules.ASKED)
    _may_say_yes(user, doc)
    _save(doc, state=rules.CONFIRMED, confirmed_by=user, confirmed_at=_now())
    _tell(_others(doc.asked_by, user), 'notice_ask_admin', doc, by=user)


def withdraw(name):
    user = _staff()
    doc = _case(name, *rules.WAITING)
    if not _same(user, doc.asked_by):
        _refuse('outside_closed')
    _end(doc, state=rules.WITHDRAWN, closed_by=user, closed_at=_now(), closed_seconds=readers.clock())


def _say_no(doc, user):
    """The head before the confirmation, an administrator after it."""
    if doc.state == rules.ASKED:
        if not is_head(user, doc.department):
            _refuse('head_only')
    else:
        _administrator()
    _end(doc, state=rules.REFUSED, closed_by=user, closed_at=_now(), closed_seconds=readers.clock())
    _tell({doc.asked_by, doc.confirmed_by}, 'notice_no', doc, by=user)


# ---------- the administrator ----------

def _administrator():
    """Whether this is one. That a yes comes from the key phone with its signature is checked before (computer_changes.confirm, api.py)."""
    user = _staff()
    if not any(_same(user, each) for each in administrators()):
        _refuse('administrator_only')
    return user


def _others(*people):
    """The administrators who may answer. Whoever asked or confirmed is not sent the question and sees no button (owner, 28 December 2026)."""
    return [each for each in administrators() if not any(_same(each, one) for one in people)]


def ask_release(address):
    """HR wants to link a staff record to somebody who read here from outside: the administrators are asked, once a day for each person."""
    if frappe.cache.set(frappe.cache.make_key(f'outside_release:{address}'), 1, nx=True, ex=86400):
        from erpnext_drive_integrations.custom_hr import ownership
        ownership.tell(set(administrators()), 'notice_outside', line=texts.text('notice_release', address=address))
        frappe.db.commit()


def _signin():
    """The sign-in service's side: admit, invite, dismiss, state, tidy (portal/outside_signin.py)."""
    from erpnext_drive_integrations.portal import outside_signin
    return outside_signin


def _approve(name):
    """One yes for the whole team. All of them are let in, or nobody."""
    user = _staff()
    doc = _case(name, rules.CONFIRMED)
    _may_say_yes(user, doc)
    if not is_head(doc.confirmed_by, doc.department):
        _refuse('head_changed')       # who confirmed is no longer the head: the head of today must say it
    first, last = rules.day(doc.first_day), rules.day(doc.last_day)
    if last < _today():
        _refuse('days_wrong')
    most = readers.setting('outside_days_most')
    if (last - first).days + 1 > most:
        _refuse('too_many_days', days=most)
    people = [row.user for row in doc.people]
    for each in people:
        _free(each, first, last, but=doc.name)
    starts, ends = rules.moments(first, last, frappe.utils.get_system_timezone())
    _save(doc, state=rules.APPROVED, approved_by=user, approved_at=_now(), starts=starts, ends=ends)
    for each in people:
        _account(each)
    done = []
    try:
        for each in people:
            if _next(each)['case'] == doc.name:       # else an earlier access still runs; this one follows when it ends
                done.append(each)
                _let_in(each, _next(each))
    except Exception:  # noqa: BLE001 - whatever failed there, nobody is let in
        frappe.db.rollback()
        readers.forget()
        for each in done:
            try:
                _again(each) if _next(each) else _signin().dismiss(each)
            except Exception:  # noqa: BLE001 - it cannot sign in here: no approved access names this account
                pass
        frappe.log_error(title='P414: the sign-in service did not admit an outside team')
        _refuse('signin_service_unavailable')
    _tell({doc.asked_by, doc.confirmed_by}, 'notice_yes', doc, by=user)


def _account(user):
    """The account of an approved person: its name is the mail address, and guards.account gives it the one role."""
    doc = frappe.get_doc('User', user) if frappe.db.exists('User', user) else frappe.get_doc({'doctype': 'User', 'email': user, 'send_welcome_email': 0})
    doc.update({'first_name': user, 'middle_name': None, 'last_name': None, 'enabled': 1})
    doc.flags.outside_access = True
    doc.flags.no_welcome_mail = True
    doc.save(ignore_permissions=True) if doc.get('name') else doc.insert(ignore_permissions=True)


# ---------- the end ----------

def stop(name):
    """At once: the record says so before anything else is asked, and every next request of these people is refused by it. A request that still
    waits is refused so."""
    user = _staff()
    doc = _case(name, *rules.WAITING, rules.APPROVED)
    if doc.state in rules.WAITING:
        _say_no(doc, user)
        return True
    head = is_head(user, doc.department)
    if not head:
        _administrator()
    close(doc, rules.STOPPED, user)
    frappe.db.commit()              # first of all: nothing after this can take the stop back
    if not head:
        try:
            _tell(heads_of(doc.department), 'notice_stopped', doc, by=user)
            frappe.db.commit()
        except Exception:  # noqa: BLE001
            frappe.db.rollback()
            frappe.log_error(title='P414: a head was not told of a stop')
    return follow(doc.name)


def close(doc, state, user=None):
    _end(doc, state=state, closed_by=user, closed_at=_now(), closed_seconds=readers.clock(), close_waits=1)


def _next(user):
    """The approved access of this account that runs now or comes next, or None."""
    now = readers.clock()
    on = [each for each in readers.everybody().get(user.lower(), ()) if each['on'] and each['ends'] > now]
    return min(on, key=lambda each: each['starts']) if on else None


def follow(name):
    """What follows the end: the sessions, the account, the sign-in service. True when all is done; else the job asks again each minute."""
    from erpnext_drive_integrations.portal import sso
    readers.forget()
    doc, whole = frappe.get_doc(rules.CASE, name, for_update=True), True
    if not doc.close_waits:
        frappe.db.commit()
        return True                 # another call did it meanwhile
    for row in doc.people:
        try:
            sso.end_sessions(row.user)
            if _next(row.user):
                _again(row.user)
                frappe.db.commit()          # a new key made since is not taken away when the next person fails
                continue
            if frappe.db.exists('User', row.user) and frappe.db.get_value('User', row.user, 'enabled'):
                user = frappe.get_doc('User', row.user)
                user.enabled = 0
                user.flags.outside_access = user.flags.ignore_links = True
                user.save(ignore_permissions=True)
            _signin().dismiss(row.user)
            browser_key.forget(row.user)
            frappe.db.set_value(rules.PERSON, row.name, 'key_ended', 1, update_modified=False)
        except Exception:  # noqa: BLE001 - one person's failure keeps nobody else's access open
            whole = False
            frappe.log_error(title='P414: an outside access has ended here, the sign-in service follows')
    if whole:
        _end(frappe.get_doc(rules.CASE, name), close_waits=0)
    frappe.db.commit()
    return whole


def _again(user):
    """The next approved access of the same person: the sign-in service gets its days."""
    _let_in(user, _next(user))


def _let_in(user, one, link=True):
    """The sign-in service gets this access. An access that joins the one before keeps the passkey (its `admit` sees to that). But after a
    stop the old passkey never works again: it goes first, once, and only then the next access exists there. Whoever has none gets a link by
    itself (`invite`), but not with `link` False: a difference found by the hourly look is told, and no link goes out for it."""
    rows = _rows(user)
    stopped = [row for row in rows if not row['key_ended'] and row['parent'] != one['case'] and _ran_and_was_stopped(row['parent'])]
    before = None if stopped else _held(user)
    if stopped:
        _signin().dismiss(user)
        browser_key.forget(user)
    _signin().admit(user, one['starts'], one['ends'], one['case'], one['ways'])
    for row in stopped:
        frappe.db.set_value(rules.PERSON, row['name'], 'key_ended', 1, update_modified=False)
    if link and before != _wants(one) and _missing(user, one['ways']):
        for row in rows:
            if row['parent'] == one['case']:
                frappe.db.set_value(rules.PERSON, row['name'], 'invited', 0, update_modified=False)


def _rows(user):
    """This person in every access, locked until the next commit and as stored now: two at once do not both take a passkey away."""
    return frappe.db.sql(f'SELECT `name`, `parent`, `key_ended` FROM `tab{rules.PERSON}` WHERE `user`=%s AND `parenttype`=%s AND COALESCE(`released`, 0)=0 FOR UPDATE',
                         (user, rules.CASE), as_dict=True)


def _ran_and_was_stopped(case):
    """By our record alone: what the sign-in service has may be another period (changed there, or missed). An access that was stopped before
    its first day leaves the passkey of the running one alone."""
    case = frappe.db.get_value(rules.CASE, case, ['state', 'starts', 'closed_seconds'], as_dict=True)
    return bool(case) and case['state'] == rules.STOPPED and int(case['starts'] or 0) <= int(case['closed_seconds'] or 0)


def _wants(one):
    return one['starts'], one['ends'], one['ways']


def _held(user):
    """(start, end, places) of the access that the sign-in service has for this person, or None."""
    holds = _signin().state(user)
    return _wants(holds) if holds and holds.get('active') else None


def _missing(user, ways):
    """The places that have no passkey yet."""
    keys = (_signin().state(user) or {}).get('keys') or ()
    return [way for way in ways if way not in keys]


def release(person):
    """Somebody who read here from outside and is hired now: an administrator takes them out of the record, when nothing of theirs is open.
    The account stays switched off and holds nothing; from here on it is an ordinary one, and HR links the staff record as always."""
    user, address = _administrator(), str(person or '').strip().lower()
    rows = frappe.get_all(rules.PERSON, filters={'user': address, 'parenttype': rules.CASE, 'released': 0}, fields=['name', 'parent'])
    if not rows:
        _refuse('outside_closed')
    for row in rows:
        doc = frappe.get_doc(rules.CASE, row['parent'], for_update=True)
        if doc.state not in rules.CLOSED or doc.close_waits:
            _refuse('address_reads_already')
    for row in rows:
        frappe.db.set_value(rules.PERSON, row['name'], {'released': 1, 'released_by': user}, update_modified=False)
    readers.forget()
    browser_key.forget(address)
    if frappe.db.exists('User', address):
        frappe.db.delete('Has Role', {'parent': address, 'parenttype': 'User', 'role': rules.ROLE})
        frappe.clear_cache(user=address)


# ---------- the jobs ----------

def tick():
    """Every minute. Nothing here is what closes the access: readers.reader looks at the clock itself."""
    if not frappe.db.table_exists(rules.CASE):
        return
    now = readers.clock()
    # A mail that Frappe gave up (one that still waits must keep its text, or it could not be sent).
    frappe.db.sql("UPDATE `tabEmail Queue` SET `message`='' WHERE `reference_doctype`=%s AND `status`='Error' AND `message`<>''", (rules.CASE,))
    for name in frappe.get_all(rules.CASE, filters={'state': rules.APPROVED, 'ends': ['<=', now]}, pluck='name'):
        close(frappe.get_doc(rules.CASE, name, for_update=True), rules.ENDED)
        frappe.db.commit()
    # Nobody answered in time: such a request can no longer be approved, so it does not wait any longer.
    for name in frappe.get_all(rules.CASE, filters={'state': ['in', list(rules.WAITING)], 'last_day': ['<', str(_today())]}, pluck='name'):
        doc = frappe.get_doc(rules.CASE, name, for_update=True)
        if doc.state in rules.WAITING:
            _end(doc, state=rules.UNANSWERED, closed_at=_now(), closed_seconds=now)
        frappe.db.commit()
    for name in frappe.get_all(rules.CASE, filters={'close_waits': 1}, pluck='name'):
        follow(name)
    for name in frappe.get_all(rules.CASE, filters={'state': rules.APPROVED}, pluck='name'):
        invite(frappe.get_doc(rules.CASE, name))


def invite(doc):
    """The link for the laptop, the code for our computers, or both: to each person whatever has no passkey yet, after the approval is stored."""
    for row in doc.people:
        one = None if row.invited else _next(row.user)
        if not one or one['case'] != doc.name:
            continue            # an earlier access still runs: its passkey goes on, or the link follows when this one begins
        try:
            if _held(row.user) != _wants(one):
                continue        # the sign-in service does not have this access yet: asked again in a minute
            # Ours, not the sign-in service's: that one is made when the first browser has shown its key (browser_key.start).
            missing = _missing(row.user, one['ways'])
            frappe.db.set_value(rules.PERSON, row.name, 'invited', 1, update_modified=False)       # undone below when the mail fails
            if missing:
                _mail(doc, row.user, missing)
            frappe.db.commit()
        except Exception:  # noqa: BLE001 - asked again in a minute; the link itself is written nowhere
            frappe.db.rollback()
            # The mail queue may have committed the mark on its way: taken off by name, or nobody would send the link again.
            frappe.db.set_value(rules.PERSON, row.name, 'invited', 0, update_modified=False)
            _empty_mails(doc.name)
            frappe.db.commit()
            frappe.log_error(title='P414: a link for an outside reader was not sent', message='The next minute tries again.')


def invite_again(name, person):
    """A new link, and a new code, after a new yes of an administrator: the old one is used, too old, or the laptop or the phone is lost. The old keys go first."""
    _administrator()
    doc = _case(name, rules.APPROVED)
    if not any(_same(row.user, person) for row in doc.people):
        _refuse('outside_closed')
    from erpnext_drive_integrations.portal import sso
    address = str(person).lower()
    # First what is ours, and kept whatever fails after it: the laptop may be in the wrong hands now.
    browser_key.forget(address)
    sso.end_sessions(address)
    frappe.db.commit()
    try:
        ways = rules.READS_ON.get(doc.reads_on) or ['laptop']
        _signin().invite(address, ways[0], new_key=True)         # the old passkeys of both places and their sessions go; the link it makes is given to nobody
        _mail(doc, address, ways)
    except Exception:  # noqa: BLE001
        frappe.db.rollback()
        browser_key.forget(address)             # a mail queue commits on its way: a link nobody got does not count either
        _empty_mails(doc.name)
        frappe.db.commit()
        frappe.log_error(title='P414: no new link for an outside reader', message='The old browser is out. The sign-in service or the mail server did not answer.')
        _refuse('signin_service_unavailable')


def _link_until(doc):
    return min(readers.clock() + 7 * 86400, int(doc.ends))


def _mail(doc, user, places):
    """What this person needs for these places, made here and written nowhere else: the link for the own laptop, the code for our computers."""
    company = frappe.db.get_value('Department', doc.department, 'company') or frappe.defaults.get_global_default('company')
    until = _link_until(doc)
    values = {'company': company, 'first': _shown(doc.first_day), 'last': _shown(doc.last_day), 'until': _shown(_day_of(until - 1))}
    say = lambda name, **more: f'<p>{html.escape(texts.text(name, **values, **more))}</p>'
    said = ''
    if 'laptop' in places:
        link = browser_key.new_link(user, until)
        said = f'{say("mail")}<p><a href="{html.escape(link, quote=True)}">{html.escape(texts.TEXTS["mail_button"])}</a></p>{say("mail_mac")}'
    if 'office' in places:
        said += say('mail_both' if said else 'mail_office', code=browser_key.new_code(user, until))
    frappe.sendmail(recipients=[user], subject=texts.text('mail_subject', company=company), message=said, delayed=False,
                    reference_doctype=rules.CASE, reference_name=doc.name, redact_message_after_send=True)


def _empty_mails(name):
    """Whoever reads the mail queue could be the first browser. Frappe empties a mail that was sent; one that was not is emptied here, and never sent later: its
    link counts for nothing any more."""
    frappe.db.sql("UPDATE `tabEmail Queue` SET `message`='', `status`='Error' WHERE `reference_doctype`=%s AND `reference_name`=%s AND `status`<>'Sent'", (rules.CASE, name))


def _day_of(seconds):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.fromtimestamp(seconds, ZoneInfo(frappe.utils.get_system_timezone())).date()


def compare():
    """Every hour: the sign-in service holds what the record says, whatever was changed there or missed."""
    if not frappe.db.table_exists(rules.CASE):
        return
    known = readers.everybody()
    if not known:
        return
    changed = []
    for user in known:
        try:
            holds = _signin().state(user)
            one = _next(user)
            if not one:
                if holds and holds.get('active'):
                    _signin().dismiss(user)
                continue
            if not holds or not holds.get('active') or _wants(holds) != _wants(one):
                _let_in(user, one, link=False)
                frappe.db.commit()
                changed.append(user)
        except Exception:  # noqa: BLE001 - the next person is still compared
            frappe.log_error(title='P414: the sign-in service could not be compared with the outside accesses')
    if changed:
        from erpnext_drive_integrations.custom_hr import app_settings
        app_settings.alert(key='outside-signin-changed', title='People from outside: the sign-in service had other days', severity='warning',
                           detail=f'{len(changed)} put right from the record. Who can no longer sign in needs a new link from an administrator.')
    try:
        _signin().tidy()
    except Exception:  # noqa: BLE001
        frappe.log_error(title='P414: the sign-in service could not tidy the outside readers')


def soon():
    """Every day: the head hears three days before the end, once."""
    if not frappe.db.table_exists(rules.CASE):
        return
    now = readers.clock()
    for name in frappe.get_all(rules.CASE, filters={'state': rules.APPROVED, 'warned': 0, 'ends': ['<=', now + (rules.WARN_DAYS + 1) * 86400]}, pluck='name'):
        doc = frappe.get_doc(rules.CASE, name, for_update=True)
        if doc.ends > now and _tell(heads_of(doc.department), 'notice_soon', doc):
            _end(doc, warned=1)


def _shown(day):
    return frappe.utils.formatdate(str(day))


def _tell(people, code, doc, by=None):
    """A notice to these people."""
    from erpnext_drive_integrations.custom_hr import ownership
    line = texts.text(code, by=ownership.full_name(by) if by else '', firm=ownership.short(doc.firm), count=len(doc.people), first=_shown(doc.first_day), last=_shown(doc.last_day))
    return ownership.tell({each for each in people if each}, 'notice_outside', line=line)


# ---------- Monday ----------

def report_lines(first, until):
    """The hook `admin_record_told`: who was let in, by whom, until when; and what they read, when it has ended."""
    if not frappe.db.table_exists(rules.CASE):
        return []
    from erpnext_drive_integrations.custom_hr import ownership
    found, begin, end = [], int(first.timestamp()), int(until.timestamp())
    for name in frappe.get_all(rules.CASE, filters={'state': ['in', [rules.APPROVED, rules.STOPPED, rules.ENDED]]}, pluck='name'):
        doc = frappe.get_doc(rules.CASE, name)
        at = _seconds(doc.approved_at)
        values = {'firm': ownership.short(doc.firm), 'last': str(doc.last_day)}
        if begin <= at < end:
            found.append([at, 'line_outside_in', {**values, 'count': len(doc.people), 'projects': ', '.join(row.project for row in doc.projects),
                                                  'asked': ownership.full_name(doc.asked_by), 'confirmed': ownership.full_name(doc.confirmed_by),
                                                  'approved': ownership.full_name(doc.approved_by)}])
        if doc.closed_seconds and begin <= doc.closed_seconds < end:
            count = lambda *acts: frappe.db.count(rules.EVENT, {'access': name, 'act': ['in', acts]})  # noqa: B023
            found.append([doc.closed_seconds, 'line_outside_out', {**values, 'opened': count('record', 'ledger', 'attachment')}])
    return found


def _seconds(moment):
    from zoneinfo import ZoneInfo
    moment = frappe.utils.get_datetime(moment)
    return int(moment.replace(tzinfo=ZoneInfo(frappe.utils.get_system_timezone())).timestamp())


# ---------- setting up ----------

def setup():
    """After every migrate: the role. It has no right on anything and opens no Desk."""
    if not frappe.db.exists('Role', rules.ROLE):
        frappe.get_doc({'doctype': 'Role', 'role_name': rules.ROLE, 'desk_access': 0}).insert(ignore_permissions=True)
    for kind in ('DocPerm', 'Custom DocPerm'):
        frappe.db.delete(kind, {'role': rules.ROLE})
