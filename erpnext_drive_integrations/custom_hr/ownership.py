"""The owner (P398; owner, 25 December 2026): a record the system keeps itself.

**The record** is one row (`Owner Record`), one sealed text: who the owner is (the ERP user *and* the verified subject
of their sign-in), who the administrators are, who is paused, who was named as the next owner, and what getting
ownership back needs. The text is encrypted and signed (Fernet) with a key made from the site's own encryption key, so
a form, an import, a report, a database backup or a template that writes to the table can neither read nor make one. A
copy lies in the sign-in registry, a file outside the database (`_mirror`): it heals a damaged row and wins over an
older one put back. One row is also the one lock: every change of the owner, the administrators, a pause or a recovery
runs through `change()`, one after the other, and reads what the one before it wrote.

**Who is the owner:** `access.is_owner` asks `verified` here. Until a record names an owner, the site config entry
`custom_hr_owners` counts as before, so a site that has it needs no step. Once a record names an owner, only the record
counts; the entry is then the last resort: `take_from_server` (bench, never a request or a job) makes it count again.

**Becoming the owner:** an administrator names a person once, while there is no owner (`name_owner`); the person
confirms in the app on their own key phone, with the phone key's signature and a master password (`confirm`). After
that only the owner passes it on (`pass_on`), and the next one confirms the same way. The owner of the site config
confirms without being named.

Rules without a database, and every text: `owner_rules.py`. Administrators and the guards: `administrators.py`. Getting
ownership back: `owner_recovery.py`. Calls: `owner_api.py`. Guide: docs/guides/roles-and-access.md.
"""
import base64
import contextlib
import datetime
import functools
import hashlib
import hmac
import html
import json
import re
import unicodedata

import frappe

from erpnext_drive_integrations.custom_hr import owner_rules as rules

DOCTYPE, ROW, FIELD = 'Owner Record', 'owner', 'sealed'
RECORD = 'owner'   # the Activity Log's subject
PAD = 8192         # the sealed text's length tells nobody what is in it
OPEN_LOCAL, READ_LOCAL = 'p398_open', 'p398_read'
UNREADABLE = object()
EMPTY = {'v': 0, 'owner': None, 'private': {}, 'next': None, 'admins': [], 'paused': {}, 'recovery': None,
         'given': {}, 'waiting': {},   # personal_roles: the roles that open personal data, by account
         'open': {},                   # personal_window: the single cases and windows that are open now
         'handed': None}               # when the first owner had confirmed; never taken off again (personal_window.quiet)
SERVER = ('Administrator', 'Guest')


def refuse(code, exc=None):
    """The one refusal here: the agreed text, with its code beside it in the answer."""
    from erpnext_drive_integrations.custom_hr import presence
    presence.refuse(rules.text(code), code, exc or frappe.PermissionError)


def refuse_suspended():
    from erpnext_drive_integrations.custom_hr import presence
    presence.refuse('Your sign-in key is suspended. HR will contact you.', 'key_suspended',
                    frappe.AuthenticationError)


# ---------- the time ----------
# Every moment of the record is kept and compared in UTC. Frappe's own clock (`now_datetime`) follows the time zone in the
# System Settings, so an administrator who changed the zone could make 24 hours of the owner end at once.

def _clock():
    return datetime.datetime.now(datetime.timezone.utc)


def now():
    return _clock().astimezone(datetime.timezone.utc).replace(microsecond=0)


def zone():
    """The site's time zone, for what people see and for a moment stored before this rule."""
    import zoneinfo

    from frappe.utils import get_system_timezone
    try:
        return zoneinfo.ZoneInfo(str(get_system_timezone()))
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        return datetime.timezone.utc


def when(value):
    if not value:
        return None
    found = datetime.datetime.fromisoformat(value)
    return found if found.tzinfo else found.replace(tzinfo=zone())


def shown(value):
    """A stored moment as the phone reads it: the site's own time, without a zone, as in every other answer."""
    return when(value).astimezone(zone()).replace(tzinfo=None).isoformat() if value else None


def _in_utc(state):
    """What was stored before that rule, once: the same moments in UTC."""
    private = state['private']
    for row, key in ((private, 'locked_until'), (private.get('code'), 'until'), (state['recovery'], 'at'), (state['recovery'], 'from'),
                     (state['next'], 'at'), (state['owner'], 'since'), (state, 'made'), *((stop, 'at') for stop in state.get('stops') or []),
                     *((pause, 'at') for pause in state['paused'].values())):
        if row and row.get(key) and not datetime.datetime.fromisoformat(row[key]).tzinfo:
            row[key] = when(row[key]).astimezone(datetime.timezone.utc).isoformat()


def zone_changed(doc, method=None):
    """System Settings, on_update: a new time zone moves no time of the record; it is written down, and the administrators (their
    alert inbox) and the owner are told. The first choice on a new site is no change."""
    if doc.has_value_changed('time_zone'):
        before = doc.get_doc_before_save()
        record(f'the time zone of the site was changed from {(before and before.time_zone) or "none"} to {doc.time_zone or "none"}; '
               "the owner's times stay as they were")
        if before and before.time_zone and doc.time_zone:
            from erpnext_drive_integrations.custom_hr import app_settings
            place = lambda name: str(name).rpartition('/')[2].replace('_', ' ')
            values = {'by': full_name(frappe.session.user), 'before': place(before.time_zone), 'after': place(doc.time_zone)}
            app_settings.alert('time-zone-changed', rules.text('notice_time_zone', **values)[:140], '')
            tell(users(), 'notice_time_zone', **values)


# ---------- the sealed text ----------

def _secret(purpose):
    from frappe.utils.password import get_encryption_key
    return hmac.new(str(get_encryption_key()).encode(), f'owner-record:{purpose}:{frappe.local.site}'.encode(),
                    hashlib.sha256)


def secret(purpose):
    return _secret(purpose).hexdigest()


def _box():
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(_secret('seal').digest()))


def seal(state):
    raw = json.dumps(state, sort_keys=True, default=str).encode()
    return _box().encrypt(raw + b' ' * (-len(raw) % PAD)).decode()


def unseal(text):
    """The record of a sealed text; None for no row; UNREADABLE for a text this server did not write, also an empty
    one: the row is never made without its text."""
    if not isinstance(text, str):
        return None
    try:
        return dict(EMPTY, **json.loads(_box().decrypt(text.encode())))
    except Exception:  # noqa: BLE001 - whatever is wrong with it, it is not ours
        return UNREADABLE


# ---------- the copy outside the database ----------

@contextlib.contextmanager
def _registry():
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS owner_record (site TEXT PRIMARY KEY, v INTEGER NOT NULL, '
                   'sealed TEXT NOT NULL)')
        yield db


def _mirror():
    """The copy in the sign-in registry; None when there is none (or no sign-in service); UNREADABLE when there is one
    that cannot be read, so it is never taken for none."""
    from erpnext_drive_integrations.portal import sso
    if not sso.enabled():
        return None
    try:
        with _registry() as db:
            row = db.execute('SELECT sealed FROM owner_record WHERE site=?', (frappe.local.site,)).fetchone()
    except Exception:  # noqa: BLE001
        return UNREADABLE
    return unseal(row['sealed']) if row else None


def _keep_mirror(state, sealed):
    from erpnext_drive_integrations.portal import sso
    if not sso.enabled():
        return
    try:
        with _registry() as db:
            db.execute('INSERT INTO owner_record (site, v, sealed) VALUES (?, ?, ?) ON CONFLICT(site) DO UPDATE SET '
                       'v=excluded.v, sealed=excluded.sealed WHERE excluded.v>=owner_record.v',
                       (frappe.local.site, state['v'], sealed))
    except Exception:  # noqa: BLE001 - the row stands; `check` says when the copy stays behind
        frappe.log_error(title='The copy of the owner record was not written')


def _newer(stored, copy):
    """The one that counts, and whether the row was tampered with or put back older."""
    if copy is None:
        return stored, stored is UNREADABLE
    if copy is UNREADABLE:   # a good row still counts; no row or a bad one is damage, never "no record yet"
        return (stored, False) if isinstance(stored, dict) else (UNREADABLE, True)
    if stored in (None, UNREADABLE) or stored['v'] < copy['v']:
        return copy, True
    return stored, False


# ---------- reading and changing ----------

def _table_missing(error):
    missing = getattr(frappe.db, 'is_table_missing', None)
    return bool(callable(missing) and missing(error) is True)


def read():
    """The record as this request sees it: a dict, None (no record yet) or UNREADABLE. Kept for the request."""
    opened = getattr(frappe.local, OPEN_LOCAL, None)
    if opened is not None:
        return opened
    kept = getattr(frappe.local, READ_LOCAL, None)
    if kept is not None:
        return kept[0]
    try:
        stored = unseal(frappe.db.get_value(DOCTYPE, ROW, FIELD))
    except Exception as error:  # noqa: BLE001
        if not _table_missing(error):
            raise
        return None   # before this update's migrate
    state, damaged = _newer(stored, _mirror())   # an emptied row too: the copy then counts
    if damaged:   # or only a change committed after this request's snapshot: a locking read sees the newest row
        from erpnext_drive_integrations.custom_hr import request_log
        try:
            rows = frappe.db.sql(f'SELECT `{FIELD}` FROM `tab{DOCTYPE}` WHERE name=%s LOCK IN SHARE MODE', (ROW,))
        except request_log._busy():   # with `innodb_snapshot_isolation` the database refuses this and undoes the call: the app sends it again
            request_log.in_progress()
        state, damaged = _newer(unseal(rows[0][0]) if rows else None, _mirror())
        if damaged:
            tampering('the row')
    if state is not None:
        setattr(frappe.local, READ_LOCAL, (state,))
    return state


def at_the_start():
    """`read`, where nothing of the request is written or locked yet. When the copy is newer than the row that this request sees, somebody changed the
    record between the two looks, and `read` is refused: the database gives no lock on a row that changed after the first look. Then the row is
    locked as the first statement of a new transaction, which waits its turn and sees the newest, so nobody is refused only because others are busy."""
    from erpnext_drive_integrations.custom_hr import request_log
    try:
        return read()
    except Exception as error:  # noqa: BLE001
        if not request_log.undone(error):
            raise
    frappe.db.rollback()
    forget()
    frappe.clear_messages()
    frappe.local.response.pop('code', None)
    try:
        frappe.db.sql(f'SELECT name FROM `tab{DOCTYPE}` WHERE name=%s LOCK IN SHARE MODE', (ROW,))
        return read()   # kept for the request
    except request_log._busy():
        request_log.in_progress()
    finally:
        frappe.db.rollback()


def current():
    """The record, or None on a site that never had one. One that cannot be read is a refusal of its own
    (`owner_record_unreadable`), never an answer: nobody then is or becomes an administrator, or passes as not paused,
    until the server repairs it (`take_from_server`, `accept_on_server`)."""
    state = read()
    if state is UNREADABLE:
        refuse('owner_record_unreadable')
    return state


def readable():
    """For the checks every save and every face passes: the record or None, without the refusal of `current`."""
    state = read()
    return state if isinstance(state, dict) else None


def forget():
    for name in (READ_LOCAL, OPEN_LOCAL):
        if hasattr(frappe.local, name):
            delattr(frappe.local, name)


@contextlib.contextmanager
def _no_commit():
    """Frappe's own switch, which it sets around every hook: a commit or a full rollback inside only warns. It is private to Frappe, so a version
    without it falls back to the second look in `change`."""
    db, switch = frappe.db, '_disable_transaction_control'
    if not isinstance(getattr(db, switch, None), int):
        yield
        return
    setattr(db, switch, getattr(db, switch) + 1)
    try:
        yield
    finally:
        setattr(db, switch, getattr(db, switch) - 1)


def sessions_end(user):
    """Before an account is saved in a change. Frappe forgets the account's roles, and its sessions when the user type changes, but the rows follow
    only with our commit (`_no_commit`): a request in between puts the old ones back into the cache. So they are taken out after it as well. One
    that read the rows before the commit and writes later still can: `right_cache` and `personal_window._session_stands` look at every request."""
    after_commit = getattr(frappe.db, 'after_commit', None)
    had = [row[0] for row in frappe.db.sql('SELECT sid FROM `tabSessions` WHERE user=%s', (user,)) or []]
    if after_commit is not None:
        after_commit.add(lambda: (frappe.clear_cache(user=user), [frappe.cache.hdel('session', sid) for sid in had]))


def right_cache(user, never):
    """The cached roles of this account without `never`, for this request whatever another one writes: Frappe keeps them without any mark of how
    old they are, so a request that began before the change can write the old ones after our last clearing. Answers whether they were there."""
    frappe.clear_cache(user=user)
    roles = frappe.get_roles(user)   # read anew from the table, or what such a request has just written
    if not set(roles) & set(never):
        return False
    frappe.cache.hset('roles', user, [role for role in roles if role not in never])
    return True


@contextlib.contextmanager
def change():
    """The one way to change the record: its row is locked first (InnoDB gives the newest committed text to a locking
    read), so two people acting at the same moment run one after the other and the second sees what the first did. What
    the block leaves in the yielded dict is sealed and written in the caller's own transaction; a refusal inside writes
    nothing. A change inside a change is part of it.
    Nothing commits inside the block (`_no_commit`): Frappe does when it ends the sessions of an account whose user type changes, and that would
    store half of the change and give the lock back. Should one get through all the same, the row is locked and compared once more before it is
    written: when somebody changed it meanwhile, this call is refused and the app sends it again (`request_log.lost`)."""
    from erpnext_drive_integrations.custom_hr import request_log
    opened = getattr(frappe.local, OPEN_LOCAL, None)
    if opened is not None:
        yield opened
        return
    def locked():
        return frappe.db.sql(f'SELECT `{FIELD}` FROM `tab{DOCTYPE}` WHERE name=%s FOR UPDATE', (ROW,))
    try:
        rows = locked()
    except request_log._busy():
        request_log.in_progress()
    if not rows:
        refuse('owner_record_unreadable')   # `setup` makes the row at every install and migrate
    state, _damaged = _newer(unseal(rows[0][0]), _mirror())
    if state is UNREADABLE:
        refuse('owner_record_unreadable')
    state = json.loads(json.dumps(state or EMPTY))
    before = json.dumps(state, sort_keys=True)
    setattr(frappe.local, OPEN_LOCAL, state)
    try:
        with _no_commit():
            yield state
    finally:
        forget()
    if not state.get('handed') and (state['owner'] or json.loads(before)['owner']):
        state['handed'] = now().isoformat()
    if json.dumps(state, sort_keys=True, default=str) == before:
        return
    try:
        again = locked()
    except request_log._busy():   # after a commit inside, and another call wrote since
        again = None
    if not again or again[0][0] != rows[0][0]:
        request_log.lost()
    from erpnext_drive_integrations.custom_hr import installed
    installed.stamp(state, json.loads(before))
    state['v'] += 1
    sealed = seal(state)
    frappe.db.set_value(DOCTYPE, ROW, FIELD, sealed)
    after_commit = getattr(frappe.db, 'after_commit', None)
    if after_commit is not None and hasattr(after_commit, 'add'):
        after_commit.add(lambda: _keep_mirror(state, sealed))


def setup():
    """At every install and migrate: the row, and with the first one the list of the administrators as they are."""
    if not frappe.db.exists('DocType', DOCTYPE):
        return
    from erpnext_drive_integrations.custom_hr import administrators, installed
    if not frappe.db.exists(DOCTYPE, ROW) and _mirror() is not UNREADABLE:   # that is damage: repaired by a server step
        # A copy of an earlier record wins over this first one (`_newer`), so a deleted row is no way to start again.
        _insert(seal(dict(json.loads(json.dumps(EMPTY)), admins=administrators.holders())))
        forget()
        with contextlib.suppress(frappe.PermissionError), change() as state:
            state['made'] = state.get('made') or now().isoformat()
    with contextlib.suppress(frappe.PermissionError), change() as state:   # one that cannot be read waits for its repair
        _in_utc(state)
        installed.setup(state)


def _insert(sealed):
    doc = frappe.get_doc({'doctype': DOCTYPE, '__newname': ROW, 'name': ROW, FIELD: sealed})
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True, set_name=ROW)


def console():
    """Work on the server itself: a bench command, never a request and never a background job (a job runs what
    somebody asked for in a request). No flag counts: Frappe sets some of them inside a request (the setup wizard, an
    import), and bench installs, migrates and patches without one."""
    return not getattr(frappe.local, 'request', None) and not getattr(frappe.local, 'job', None)


# ---------- who is the owner ----------

def _config():
    from erpnext_drive_integrations.custom_hr import access
    owners = frappe.conf.get(access.OWNERS_KEY) or []
    return [e for e in owners if isinstance(e, dict) and e.get('user') and not rules.one_account(e['user'], 'Administrator')] if isinstance(owners, (list, tuple)) else []


def users():
    """The owner's account: the record's, else those of the site config. For "is this the owner's account" and for
    telling them; never a proof of who is signed in (`access.is_owner`)."""
    state = read()
    if state is UNREADABLE:
        return sorted({str(e['user']) for e in _config()})   # still protected and told, though nobody acts as owner
    if state and state['owner']:
        return [state['owner']['user']]
    return sorted({str(e['user']) for e in _config()})


def confirmed(state):
    """Whether an owner has ever confirmed on their phone. One who only stands in the site config has not. Stays true for good."""
    return bool(state and (state.get('owner') or state.get('handed')))


def is_owner_account(user):
    """Refuses while the record cannot be read and the site config names nobody: who the owner is, is then not known,
    which is not the same as "not the owner"."""
    if read() is UNREADABLE and not _config():
        refuse('owner_record_unreadable')
    return rules.among(user, users())


def stored(user):
    """The account the database takes this name for (it also ignores accents and spaces at the end), else the name."""
    return (user and frappe.db.get_value('User', {'name': user}, 'name')) or user


def subject(user):
    """The sign-in subject that makes `user` the owner; None when they are not. Nobody while the record is unreadable."""
    from erpnext_drive_integrations.custom_hr import access
    state = read()
    if state is UNREADABLE:
        return None
    if state and state['owner']:
        return state['owner']['sub'] if rules.one_account(state['owner']['user'], user) else None
    return access.owner_subject(user, _config())


def owner():
    """The owner of the record ({user, sub, employee, since}), else None (a site that runs on its config)."""
    state = current()
    return state['owner'] if state else None


# ---------- the phone ----------

def require_app():
    """The person in the app itself on their key phone, not suspended: their user name."""
    from erpnext_drive_integrations.custom_hr import admin_tools, presence
    from erpnext_drive_integrations.portal import mobile
    admin_tools.require_phone()
    if mobile.token_binding_now() is None:
        refuse('phone_only')
    user = frappe.session.user
    if user in SERVER:
        refuse('not_allowed')
    if presence.suspended(user):
        refuse_suspended()
    return user


def signed():
    """The person's own signed decision, without the day's rules (check-in, leave): what the owner does about ownership
    must not hang on somebody marking them absent. While signatures are switched off nothing proves it: refused."""
    from erpnext_drive_integrations.custom_hr import presence
    from erpnext_drive_integrations.custom_hr import presence_rules
    user = require_app()
    if not presence.signed_decisions_on():
        refuse('signature_needed')
    presence.require_signed_decision(presence_rules.APPROVE)
    return user


def signed_owner():
    from erpnext_drive_integrations.custom_hr import access
    user = signed()
    current()   # a record that cannot be read is its own refusal
    if not access.is_owner(user):
        refuse('owner_only')
    return user


CALLS = 'erpnext_drive_integrations.custom_hr.owner_api.'
PHONE_CALLS = '.mobile_signup.'     # by name only: nothing of that module is used here


def _hide(form, asked):
    """In place: what the call named in `asked` (the path and `cmd`) is sent and nobody may read later."""
    ours = CALLS in asked
    for field in (*(rules.SECRET_FIELDS if ours else ('master_password',)), *(rules.REQUEST_FIELDS if ours or PHONE_CALLS in asked else ())):
        if form.get(field):
            form[field] = '********'


def quiet_logs():
    """The first of our own steps before every request (hooks.py), done once in a process. Frappe makes a row of the Error Log while the error is handled,
    before `after_request`; that row and the lines of its log files both take the request from one function, `sanitized_dict`, which hides a
    field by its name only. Ours hides these too, also when the call never began."""
    from frappe.utils import logger

    from erpnext_drive_integrations.file_links import quiet
    quiet.before_request()
    plain = getattr(logger, 'sanitized_dict', None)
    if not plain or getattr(plain, 'hides_ours', False):     # gone after an upgrade: no request fails for it; the check "New site" does
        return

    @functools.wraps(plain)
    def sanitized_dict(form_dict):
        shown = plain(form_dict)     # a copy
        if isinstance(shown, dict):
            asked = f"{getattr(getattr(frappe.local, 'request', None), 'path', '')} {shown.get('cmd')}"
            _hide(shown, asked)
            quiet.hide(shown, asked)       # calls about files (P182)
        return shown
    sanitized_dict.hides_ours = True
    logger.sanitized_dict = sanitized_dict


def hide_secrets(response=None, request=None):
    """The master password, a code, the recovery address and what names a request of a new phone go out of what Frappe keeps of the request (`frappe.local.form_dict`) as soon as a
    call has taken them, and after every request (`owner_hooks.after_request`), also one refused before its call began. Frappe's logs hide
    a field by its name only, and its Recorder keeps every field as it came. It also keeps a copy of the headers: the signature of the phone
    holds a plain mark (SHA-256) of the whole body, at which a password can be guessed. Never fails."""
    from erpnext_drive_integrations.custom_hr.presence_rules import DECISION_HEADER
    form = getattr(frappe.local, 'form_dict', None)
    if not isinstance(form, dict):
        return
    asked = CALLS if request is None else f"{getattr(request, 'path', '')} {form.get('cmd')}"
    headers = getattr(getattr(frappe.local, '_recorder', None), 'headers', None)
    if (CALLS in asked or PHONE_CALLS in asked or form.get('master_password')) and isinstance(headers, dict):
        for name in headers:
            if str(name).lower() == DECISION_HEADER.lower():
                headers[name] = '********'
    _hide(form, asked)


# ---------- telling people ----------

def record(text, reason=''):
    from erpnext_drive_integrations.custom_hr import admin_phone
    admin_phone.record(frappe.session.user, f'{RECORD}: {text}', reason)


def tell(people, code, link=None, mail=True, line=None, **values):
    """A notice in the ERP (the phone shows it) and by mail to each of these users. It never stops what it tells of.
    `line`: shown in place of the code's agreed text, while there is none. `mail=False`: only in the ERP, for what administrators must not read in the list of sent mails. Answers how many
    were told."""
    title, told = line or rules.text(code, **values), 0
    if code in rules.QUIET_IN_SETUP:
        from erpnext_drive_integrations.custom_hr import installed
        if installed.quiet():
            return 0
    for user in sorted({str(u) for u in people if u and u not in SERVER}):
        try:
            if not frappe.db.get_value('User', user, 'enabled'):
                continue
            frappe.get_doc({'doctype': 'Notification Log', 'subject': rules.bell(title), 'email_content': html.escape(title), 'for_user': user,
                            'type': 'Alert'}).insert(ignore_permissions=True)
            told += 1
            if mail:
                frappe.sendmail(recipients=[user], subject=title, message=html.escape(title), delayed=True)
        except _busy():
            raise
        except Exception:  # noqa: BLE001
            frappe.log_error(title='A notice about the owner or an administrator was not sent')
    return told


def tell_once(book, keys, send):
    """For a notice about something that goes on: sent once while it is so, and again when it begins anew. `book`: a dict the caller keeps in a
    sealed record and holds locked, changed here; `keys`: text for each thing that is so at this moment; `send(key, mail)` sends one and answers
    how many of those who must hear got it (`tell`). A key counts as told only when somebody got it: otherwise the next look sends it again.
    `mail` is true at most once in 24 hours for a key, the bell comes every time. Answers the keys that were told now."""
    day_ago, moment = now() - datetime.timedelta(days=1), now().isoformat()
    mailed = {key: at for key, at in (book.get('mailed') or {}).items() if when(at) > day_ago}
    before = set(book.get('told') or [])
    new = [key for key in sorted(set(keys) - before) if send(key, key not in mailed)]
    book['told'] = sorted(before & set(keys) | set(new))
    book['mailed'] = {**{key: moment for key in new}, **mailed}
    return new


def one_line(text):
    """Text somebody typed, inside a sentence of ours: one space between words, no double quote of any kind and no sign that hides or turns
    text. The two joiners stay, because names in Indian scripts are written with them."""
    text = ''.join(c for c in str(text or '') if c.isspace() or c in '\u200c\u200d' or unicodedata.category(c)[0] != 'C')
    return re.sub('["\u201c\u201d\u201e\u201f\u00ab\u00bb\uff02]', "'", ' '.join(text.split()))


def short(name):
    """A name somebody typed, for one line of a message: as `one_line`, at most 60 characters, and nothing in it ends a sentence. Only the
    full stop of a single initial stays ("A. Rao")."""
    def end(found):
        return '.' if found[0] == '.' and re.search(r'(?:^|[\s.])[^\W\d_]$', found.string[:found.start()]) else ''
    line = re.sub('[.!?\u2026\u3002\uff01\uff0e\uff1f\u0964]+(?=\\s|$)', end, one_line(name))
    line = ' '.join(line.split())
    return line if len(line) <= 60 else line[:59].rstrip() + '\u2026'


def _busy():
    from erpnext_drive_integrations.custom_hr import request_log
    return request_log._busy()


def tampering(what):
    """The record or the administrators' list was changed around the system: one critical alert, repeated by the inbox."""
    from erpnext_drive_integrations.custom_hr import request_log
    try:
        from erpnext_drive_integrations.custom_hr import app_settings
        app_settings.alert('owner-record-changed-around', rules.text('notice_tampering'), what, severity='critical')
    except Exception as error:  # noqa: BLE001
        if request_log.undone(error):
            raise
        frappe.log_error(title='The owner record was changed around the system')


# ---------- becoming the owner ----------

def _person(user):
    """The stored name of an enabled desk user; refused otherwise."""
    sent = str(user or '').strip()
    found = sent and frappe.db.get_value('User', {'name': sent}, 'name')
    if not found or found in SERVER:
        refuse('not_found', frappe.DoesNotExistError)
    if not frappe.db.get_value('User', found, 'enabled') or \
            frappe.db.get_value('User', found, 'user_type') != 'System User':
        refuse('person_inactive', frappe.ValidationError)
    return found


def _named(state):
    """The person named to be the owner, while it still counts."""
    found = state['next']
    if found and when(found['at']) + datetime.timedelta(days=rules.NAMED_DAYS) < now():
        return None
    return found


def name_owner(user):
    """An administrator names the owner, once, while there is none. The person confirms on their own phone."""
    from erpnext_drive_integrations.custom_hr import administrators, presence
    presence.guard('approve')
    actor = administrators.require_admin()
    with change() as state:
        if state['owner'] or _config():
            refuse('owner_exists')
        if _named(state):
            refuse('owner_named_already', frappe.ValidationError)
        person = _person(user)
        state['next'] = {'user': person, 'by': actor, 'at': now().isoformat()}
    record(f'{person} named as the owner')
    tell([person], 'notice_owner_named')
    tell([u for u in administrators.told(state, but=actor) if not rules.one_account(u, person)], 'notice_owner_named_others')
    return {'code': 'done', 'user': person}


def person_sent():
    """The field `user` of the request, which the phone signed with the rest of its body. None: it was not sent."""
    user = (getattr(frappe.local, 'form_dict', None) or {}).get('user')
    return None if user is None else str(user)


def withdraw_name():
    """The naming of the person sent is taken back: by any administrator while there is no owner, by the owner when passing on, or by the
    person named. Another naming that came in the meantime is not touched. An app that sends no person takes back the one that stands."""
    from erpnext_drive_integrations.custom_hr import access, administrators
    user = signed()
    with change() as state:
        if not _named(state):
            refuse('not_named', frappe.ValidationError)
        allowed = rules.one_account(state['next']['user'], user) or (
            access.is_owner(user) if state['owner'] else administrators.is_admin(user, state))
        if not allowed:
            refuse('not_allowed')
        if person_sent() is not None and not rules.one_account(state['next']['user'], person_sent()):
            refuse('request_too_old', frappe.ValidationError)
        person, state['next'] = state['next']['user'], None
    record(f'the naming of {person} was taken back')
    return {'code': 'done'}


def pass_on(user):
    """The owner names the next owner. Nothing changes until that person has confirmed on their own phone."""
    actor = signed_owner()
    with change() as state:
        if not state['owner']:
            refuse('no_owner')     # an owner of the site config confirms first (`confirm`), then there is a record
        person = _person(user)
        if rules.one_account(person, actor):
            refuse('own_request', frappe.ValidationError)
        if rules.among(person, state['paused']):
            refuse('admin_paused')
        state['next'] = {'user': person, 'by': actor, 'at': now().isoformat()}
    record(f'{person} named as the next owner')
    tell([person], 'notice_owner_named')
    return {'code': 'done', 'user': person}


def names_of(user):
    """What a master password must not hold: the person's and the company's names."""
    row = frappe.db.get_value('User', user, ['full_name', 'first_name', 'last_name', 'username'], as_dict=True) or {}
    found = [row.get(key) for key in ('full_name', 'first_name', 'last_name', 'username')] + [user.split('@')[0]]
    found.append(frappe.db.get_value('Employee', {'user_id': user}, 'employee_name'))
    found += frappe.get_all('Company', pluck='name') or []
    return [str(n) for n in found if n]


def new_password(user, master_password):
    if not master_password:
        refuse('password_needed', frappe.ValidationError)
    problem = rules.quietly(rules.password_problem, master_password, names_of(user))
    if problem:
        refuse(problem, frappe.ValidationError)
    return rules.quietly(rules.password_hash, master_password)


def confirm(master_password):
    """The person named (or the owner of the site config) becomes the owner: in the app on their own key phone, signed
    by its key, with a master password. Bound to the subject of this verified sign-in, never to what was typed."""
    from erpnext_drive_integrations.custom_hr import access, administrators, owner_recovery, personal_roles
    from erpnext_drive_integrations.portal import sso
    user = signed()
    sub = sso.session_subject()
    if not sub:
        refuse('phone_not_confirmed')
    kept = new_password(user, master_password)   # slow: before the lock
    with change() as state:
        named = _named(state)
        before = state['owner']
        if before and rules.one_account(before['user'], user):
            refuse('owner_exists', frappe.ValidationError)
        by_config = not before and access.is_owner(user)
        if not by_config and not (named and rules.one_account(named['user'], user)):
            refuse('not_named')
        if by_config and len({str(e['user']).casefold() for e in _config()}) > 1:
            refuse('several_owners')   # the server names one of them first; the record holds one owner
        if not before and _config() and not by_config:
            refuse('owner_exists')
        if rules.among(user, state['paused']):
            refuse('admin_paused')
        owner_recovery.cancel(state)
        state.update(owner={'user': user, 'sub': sub, 'employee': None, 'since': now().isoformat()}, next=None,
                     private={'password': kept, 'password_at': now().isoformat()})
        owner_recovery.keep_face(state)
        from erpnext_drive_integrations.custom_hr import installed
        installed.handover(state, before)
        admins = administrators.told(state, but=user)
    _owner_records()
    personal_roles.settle_now()   # before there was an owner nothing was taken from the administrators
    record(f'{user} is the owner' + (f', after {before["user"]}' if before else ''))
    tell(admins if not before else [u for u in admins if not rules.one_account(u, before['user'])],
         'notice_owner_changed', name=full_name(user))
    if before:
        tell([before['user']], 'notice_owner_was')
    return dict({'code': 'done'}, **view(ask=False))


def _owner_records():
    """What the owner's account may open (personal_data.py) goes with the owner."""
    from erpnext_drive_integrations.custom_hr import personal_data
    personal_data.sync_owner()


def view(ask=True):
    """What the phone shows its own person: whether they are the owner, were named, and what is still to be set up. The
    master password and the recovery email are told to the owner alone. `ask=False`: without asking the sign-in service."""
    from erpnext_drive_integrations.custom_hr import access, administrators, owner_recovery
    user, state = frappe.session.user, current()
    owner_now = access.is_owner(user)
    named = _named(state) if state else None
    answer = {'owner': owner_now, 'administrator': administrators.is_admin(user), 'has_owner': bool(users()),
              'owner_name': full_name(users()[0]) if users() else None,
              'named': bool(named and rules.one_account(named['user'], user))}
    if named and (owner_now or not users()) and (owner_now or answer['administrator']):
        answer['named_user'], answer['named_name'] = named['user'], full_name(named['user'])
    if owner_now:
        private = state['private'] if state and state['owner'] else {}
        answer.update(to_confirm=not (state and state['owner']), master_password=bool(private.get('password')),
                      master_password_at=shown(private.get('password_at')),   # None: not kept before 28 December 2026
                      recovery_mail=private.get('mail'), face_ready=owner_recovery.face_ready(state))
        from erpnext_drive_integrations.custom_hr import installed
        answer['list_to_confirm'] = bool(installed.waiting(state))
    if owner_now or answer['named']:
        answer['signin_administrator'] = owner_recovery.signin_administrator(user, ask)
    if state and not state['owner'] and (owner_now or answer['named']):   # also after the record was rebuilt, or taken back on the server
        from erpnext_drive_integrations.custom_hr import personal_roles
        answer.update(personal_roles.before_confirming(user, state))
    return answer


def full_name(user):
    """As shown in our lists and messages: the staff record's name, else the mail address (P409; owner, 28 December 2026)."""
    from erpnext_drive_integrations.custom_hr import account_names
    return account_names.shown(user)


def with_address(user):
    """"Anna (anna@x)"; the address alone when that is the name."""
    name = full_name(user)
    return name if name == user else f'{name} ({user})'


# ---------- the server's last resort ----------

def take_from_server():
    """The last way back (bench only): forget the record's owner, so the site config entry `custom_hr_owners` counts
    again. The administrators and pauses stay. Written in the Activity Log; the administrators and both owners hear."""
    if not console():
        refuse('server_only')
    if not _config():
        raise RuntimeError('Name the owner in the site config first (custom_hr_owners).')
    from erpnext_drive_integrations.custom_hr import administrators
    if read() is UNREADABLE:   # it starts afresh, with the administrators as they are
        _afresh(administrators.holders())
    with change() as state:
        before = state['owner']
        state.update(owner=None, private={}, next=None, recovery=None, handed=state.get('handed') or now().isoformat())   # no set-up again
        admins = administrators.told(state)
    _owner_records()
    record('taken back on the server' + (f', from {before["user"]}' if before else ''))
    now_owner, was = users(), [before['user']] if before and not is_owner_account(before['user']) else []
    tell([u for u in admins + now_owner if not rules.among(u, was)], 'notice_owner_changed', name=full_name(now_owner[0]))
    tell(was, 'notice_owner_was')
    frappe.db.commit()
    return users()


def accept_on_server():
    """Bench only: after a repair made on the server (a restored database, roles changed by SQL), take the
    administrators as they are now. A record that cannot be read starts afresh, on the site config's owner."""
    if not console():
        refuse('server_only')
    from erpnext_drive_integrations.custom_hr import administrators, installed
    found = administrators.holders()
    if read() is UNREADABLE:
        _afresh(found)
    else:
        with change() as state:
            state['admins'] = found
            installed.accept(state)
    record('administrators taken over as they are on the server')
    frappe.db.commit()
    return found


def after_test_refresh():
    """The refresh of the test site from production (operations/quarantine.py, bench only, a test copy only). The
    restored row is production's: sealed with another site's key, and its people are not this site's sign-ins. It starts
    afresh: no owner but the one of this site's own config, and the restored holders of the role as administrators;
    pauses, a master password and a recovery email never come over from production."""
    if not console() or frappe.conf.get('cloud_test_copy') is not True:
        refuse('server_only')
    from erpnext_drive_integrations.custom_hr import administrators
    if not frappe.db.exists('DocType', DOCTYPE):   # a snapshot from before this update: its migrate makes the row
        _drop_mirror()
        return None
    found = administrators.holders()
    _afresh(found, handed=None)   # a test copy is set up anew
    from erpnext_drive_integrations.custom_hr import personal_roles
    personal_roles.settle(copy=True)
    return found


def _drop_mirror():
    from erpnext_drive_integrations.portal import sso
    if sso.enabled():
        with _registry() as db:
            db.execute('DELETE FROM owner_record WHERE site=?', (frappe.local.site,))


def _afresh(admins, handed=''):
    """A new record with these administrators and no owner, newer than the copy; server steps only. After damage nobody knows whether
    there was an owner: the site then counts as handed over."""
    from erpnext_drive_integrations.portal import sso
    version = 0
    if sso.enabled():
        with _registry() as db:
            row = db.execute('SELECT v FROM owner_record WHERE site=?', (frappe.local.site,)).fetchone()
            version = row['v'] if row else 0
    state = dict(json.loads(json.dumps(EMPTY)), v=version + 1, admins=list(admins), handed=now().isoformat() if handed == '' else handed)
    if handed == '':
        state['rebuilt'] = True   # nobody knows any more when set-up really ended (personal_told._moved_in)
    from erpnext_drive_integrations.custom_hr import installed
    installed.accept(state)
    sealed = seal(state)
    if frappe.db.exists(DOCTYPE, ROW):
        frappe.db.set_value(DOCTYPE, ROW, FIELD, sealed)
    else:
        _insert(sealed)
    _keep_mirror(state, sealed)
    forget()
