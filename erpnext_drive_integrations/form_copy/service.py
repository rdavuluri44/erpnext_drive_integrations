"""The private copy of an unsaved form of the business system (docs/guides/desk-portal.md): for the case that the sign-in ends before the person saved.

One row for a form in a window of a person's browser. Who it belongs to, when it was made and how large it is stand there as they are; the form's type,
its name and its content are encrypted with the site's own key. No role has a right on the rows. Only the person's own sign-in in a browser reads
what is in them, through `api.py`; and what the person may no longer read or write is taken out again before it is shown.

It is no document: nothing here saves, numbers, validates or submits one. Written with AI assistance (Claude).
"""
import hashlib
import hmac
import os
import time
import traceback
import urllib.parse

import frappe

from erpnext_drive_integrations.form_copy import rules

DOCTYPE = 'Unsaved Form'
HEADER = 'X-Form-Copy'      # a save says which copy it makes needless: window, type, name, and the lost copy it was opened from
DAYS, TOTAL = 'unsaved_form_days', 'unsaved_form_person_mb'
WAIT = 3     # seconds a person's save waits, at most, for a copy that is locked


def enabled():
    return (frappe.conf.get('cloud_features') or {}).get('form_copy', True) is not False


def _now():
    return int(time.time())


def _setting(name):
    from erpnext_drive_integrations.custom_hr import app_settings
    return int(app_settings.value(name))


def _days():
    return _setting(DAYS)


def what_failed(error):
    """The kind of an error and its places in the code, for the error log: never its words, which can hold a value."""
    places = [f'{os.path.basename(step.filename)}:{step.lineno} {step.name}' for step in traceback.extract_tb(error.__traceback__)]
    return '\n'.join([type(error).__name__, *places[-8:]])


def _log(title, error):
    """Written later, by Frappe's own job, so it is no part of the person's save. The log takes the request along: it is put aside meanwhile."""
    form = getattr(frappe.local, 'form_dict', None)
    try:
        frappe.local.form_dict = frappe._dict()
        frappe.log_error(title=title, message=what_failed(error), defer_insert=True)
    except Exception:  # noqa: BLE001 - never the save
        pass
    finally:
        frappe.local.form_dict = form


def _key(*words):
    """A name that tells nobody what it stands for."""
    from frappe.utils.password import get_encryption_key
    return hmac.new(get_encryption_key().encode(), '\0'.join(('unsaved form', *words)).encode(), hashlib.sha256).hexdigest()


def _hide(value):
    from frappe.utils.password import encrypt
    return encrypt(rules.pack(value))


def _show(kept):
    """None when it cannot be read: written with another key of the site."""
    from frappe.utils.password import decrypt
    try:
        return rules.unpack(decrypt(kept))
    except Exception:  # noqa: BLE001
        frappe.clear_messages()
        return None


# ---------- who ----------

def me():
    """The person, only in their own sign-in in a browser: not with a key or a token, and not somebody who works as this person."""
    user, session = frappe.session.user, frappe.session
    if user == 'Guest' or session.sid in (None, '', 'Guest', user) or (session.data or {}).get('impersonated_by'):
        raise rules.Refused('not_own_sign_in')
    if frappe.get_cached_value('User', user, 'user_type') != 'System User':
        raise rules.Refused('not_own_sign_in')
    return user


def _session():
    from frappe.sessions import hash_sid
    return hash_sid(frappe.session.sid)


# ---------- today's rights ----------

def _metas(kind):
    if not isinstance(kind, str) or not kind or len(kind) > 140 or not frappe.db.exists('DocType', kind):
        raise rules.Refused('left_out')
    meta = frappe.get_meta(kind)
    children = [frappe.get_meta(name) for name in sorted({df.options for df in meta.fields if df.fieldtype in rules.TABLES and df.options})]
    if rules.left_out(meta, children, frappe.get_hooks('form_copy_left_out') or ()):
        raise rules.Refused('left_out')
    return meta, children


def _may(meta, children):
    from frappe.model.workflow import get_workflow_name, get_workflow_state_field
    flow = get_workflow_name(meta.name)
    read, write = ({0} | set(meta.get_permlevel_access(what)) for what in ('read', 'write'))
    may = {meta.name: rules.fields(meta, read, write, {df.fieldname for df in meta.get_masked_fields()}, get_workflow_state_field(flow) if flow else None)}
    for child in children:
        may[child.name] = rules.fields(child, read, write, {df.fieldname for df in child.get_masked_fields(meta.name)})
    return may


def _allowed(kind, name, new, content, may):
    """The person could make this document, or change it, now."""
    if new:
        doc = frappe.get_doc({'doctype': kind, 'owner': frappe.session.user, **rules.plain_values(content, may, kind)})
        fine = frappe.has_permission(kind, 'create') and doc.has_permission('create')
    else:
        doc = frappe.get_doc(kind, name) if frappe.db.exists(kind, name) else None
        fine = bool(doc) and int(doc.docstatus or 0) != 2 and doc.has_permission('read') and doc.has_permission('write')
    if not fine:
        raise rules.Refused('no_right')


def _checked(kind, name, new, content):
    meta, children = _metas(kind)
    may = _may(meta, children)
    content = rules.clean(content, kind, may)
    _allowed(kind, name, new, content, may)
    return content


# ---------- the calls ----------

def keep(person, window, kind, name, new, base, content, took=None):
    """The form as it stands in that window, in place of the copy before. `base`: when the saved document was changed last, as the page knows it.
    `took`: the key of the lost copy this form was opened from; it goes with this one."""
    user = me()
    if person != user:      # a page of somebody who was signed in on this computer before
        raise rules.Refused('other_person')
    if not isinstance(window, str) or not rules.WINDOW.fullmatch(window) or not isinstance(name, str) or not 0 < len(name) <= 140 or not isinstance(new, bool):
        raise rules.Refused('bad_request')
    if new and not name.startswith('new-') or not new and not isinstance(base, str):
        raise rules.Refused('bad_request')
    row, form, now = _key(user, window, kind, name), _key(user, kind, name), _now()
    # The person and the row stand inside too, so what is moved to another row or another person opens nowhere.
    text = _hide({'row': row, **_checked(kind, name, new, content)})
    try:
        there = frappe.db.sql(f'SELECT `saved` FROM `tab{DOCTYPE}` WHERE `name`=%s FOR UPDATE NOWAIT', (row,))
    except (frappe.QueryTimeoutError, frappe.QueryDeadlockError):      # the save of this very form is running
        raise rules.Refused('busy') from None
    if there and there[0][0] and (new or str(base) < there[0][0]):
        raise rules.Refused('saved')
    values = {'name': row, 'owner': user, 'creation': frappe.utils.now(), 'user': user, 'window': window, 'session': _session(), 'form': form, 'at': now, 'saved': None,
              'size': len(text), 'head': _hide({'user': user, 'kind': kind, 'name': name, 'new': new, 'base': None if new else base}), 'content': text}
    columns = ', '.join(f'`{column}`' for column in values)
    again = ', '.join(f'`{column}`=VALUES(`{column}`)' for column in values if column not in ('name', 'creation'))
    frappe.db.sql(f"INSERT INTO `tab{DOCTYPE}` ({columns}) VALUES ({', '.join(['%s'] * len(values))}) ON DUPLICATE KEY UPDATE {again}", tuple(values.values()))
    # Not more than so many, and not more than so much together: the oldest go, never the one just written.
    others = frappe.db.sql(f'SELECT `name`, `size`, `form` FROM `tab{DOCTYPE}` WHERE `user`=%s AND `saved` IS NULL AND `name`!=%s ORDER BY `at` DESC, `name`', (user, row))
    old = [each[0] for each in others if (each[0], each[2]) == (took, form)]
    old += rules.too_many([each[:2] for each in others if each[0] not in old], len(text), _setting(TOTAL) * 1_000_000)
    if old:
        frappe.db.delete(DOCTYPE, {'name': ('in', old)})
    return row


def _known(sessions):
    """(ended, here) of these sessions, by our own sign-in: those it has ended, whose row Frappe keeps until that computer loads a page again
    (it may be switched off), and those of this browser."""
    from erpnext_drive_integrations.portal import sso
    if not sso.enabled():
        return set(), set()
    with sso.registry() as db:
        rows = db.execute("SELECT s.hash, s.browser, b.revoked OR r.sid IS NOT NULL AS ended FROM sessions s JOIN browsers b ON b.id=s.browser"
                          f" LEFT JOIN revoked_oidc r ON r.sid=s.oidc_sid WHERE s.site=? AND s.hash IN ({','.join('?' * len(sessions))})",
                          (frappe.local.site, *sessions)).fetchall()
    browser = next((row['browser'] for row in rows if row['hash'] == _session()), None)
    return {row['hash'] for row in rows if row['ended']}, {row['hash'] for row in rows if row['browser'] == browser}


def _lost(user, live):
    """The person's copies whose window is gone without a choice of theirs, the newest first. `live`: the windows of this browser that are
    open, and the keys of copies opened in them; None: unknown."""
    from frappe.sessions import get_expired_threshold
    rows = frappe.db.sql(f'SELECT `name`, `window`, `session`, `form`, `at`, `head` FROM `tab{DOCTYPE}` WHERE `user`=%s AND `saved` IS NULL AND `at`>%s ORDER BY `at` DESC, `name`',
                         (user, _now() - _days() * 86400), as_dict=True)
    if not rows:
        return []
    table = frappe.qb.DocType('Sessions')      # Frappe keeps the hash of a session's id there, and so does a copy (_session)
    signed = set(frappe.qb.from_(table).select(table.sid).where(table.sid.isin({row.session for row in rows}))
                 .where(table.lastupdate > get_expired_threshold()).run(pluck=True))
    mine = {_session()}
    ended, same = _known(sorted({row.session for row in rows if row.session} | mine))
    signed, mine = signed - ended, mine | same

    def there(row):
        if live is not None and (row.window in live or row.name in live):
            return True
        return row.session in signed and (row.session not in mine or live is None)
    here = {row.form for row in rows if there(row)}     # open again in a window: that one counts
    return [row for row in rows if not there(row) and row.form not in here]


def _windows(live):
    if live is None:
        return None
    if not isinstance(live, list) or len(live) > 500:
        raise rules.Refused('bad_request')
    return {each for each in live if isinstance(each, str)}


def _opened(row, user):
    """(head, content) of this person's copy after today's rights, or None."""
    head = _show(row.head)
    kept = frappe.db.get_value(DOCTYPE, row.name, 'content')
    content = _show(kept) if head and kept else None
    if content is None or head.get('user') != user or content.get('row') != row.name:
        return None
    try:
        return head, _checked(head['kind'], head['name'], head['new'], content)
    except Exception:  # noqa: BLE001 - no right any more, or a rule of the document's own type could not answer: not shown
        frappe.clear_messages()
        return None


def newest(live):
    """{key, type} of the newest lost form the person may still open, or None."""
    user = me()
    for row in _lost(user, _windows(live)):
        opened = _opened(row, user)
        if opened:
            return {'key': row.name, 'type': frappe._(opened[0]['kind'])}
    return None


def show(key, live):
    """The form as it was left, for the person's own page. The copy stays until that page has one of its own, or saved the form."""
    user = me()
    row = next((row for row in _lost(user, _windows(live)) if row.name == key), None)
    opened = _opened(row, user) if row else None
    if not opened:
        raise rules.Refused('gone')
    head, content = opened
    return {**{name: head[name] for name in ('kind', 'name', 'new', 'base')}, 'content': content}


def drop(person, keys, window, forms, leave=False):
    """Copies the person needs no more: by key, or by the form in their window (`forms`: [[type, name]]). `leave`: the page ends by the person's
    choice, so a copy of these forms that is still on its way is refused."""
    user = me()
    if window and person != user:
        raise rules.Refused('other_person')
    names = [key for key in keys or () if isinstance(key, str)][:rules.MOST_COPIES]
    if isinstance(window, str) and rules.WINDOW.fullmatch(window):
        meant = [form for form in (forms if isinstance(forms, list) else [])[:200] if isinstance(form, list) and len(form) == 2 and all(isinstance(each, str) for each in form)]
        if meant:
            frappe.db.sql(f'DELETE FROM `tab{DOCTYPE}` WHERE `user`=%s AND `window`=%s AND `form` IN %s AND `saved` IS NULL',
                          (user, window, tuple(_key(user, *form) for form in meant)))
        for form in meant if leave else ():
            _mark(user, window, *form, '9')
    if names:
        frappe.db.sql(f'DELETE FROM `tab{DOCTYPE}` WHERE `user`=%s AND `name` IN %s AND `saved` IS NULL', (user, tuple(names)))


# ---------- a save that arrived ----------

def saved(doc, method=None):
    """Every document's on_update: when a page's own save of this form is stored, its copy is not lost work any more, also when the answer never
    reached the page. It runs after the save is stored and can neither stop nor change it."""
    try:
        if not getattr(frappe.local, 'request', None):      # only a page's save has a copy
            return
        header, before = frappe.get_request_header(HEADER), doc.get('localname')
        if not header and not before or frappe.session.user == 'Guest':
            return
        user, kind, name, stamp = frappe.session.user, doc.doctype, before or doc.name, str(doc.get('modified') or '')
        window, _bar, rest = (header or '').partition('|')
        said = [urllib.parse.unquote(each) for each in rest.split('|')]
        meant, took = said[:2] == [kind, str(name)] and bool(rules.WINDOW.fullmatch(window)), (said[2:3] or [None])[0]
        if meant or before:
            frappe.db.after_commit.add(lambda: _saved(user, window if meant else None, kind, str(name), bool(before), stamp, took if meant else None))
    except Exception as error:  # noqa: BLE001 - never the save
        _log('Unsaved forms: the copy of a saved form was not looked for', error)


def _saved(user, window, kind, name, new, stamp, took=None):
    """After the save is stored. Whatever fails here ends here: the save stands, and nobody else writes about it."""
    for last in (False, True):
        try:
            frappe.db.commit()      # what other parts still had to do after this save goes first, so a rollback below takes nothing of theirs
            frappe.db.sql(f'SET SESSION innodb_lock_wait_timeout={WAIT}, SESSION lock_wait_timeout={WAIT}')      # the answer to the save waits with it
            _end_of_copy(user, window, kind, name, new, stamp, took)
            frappe.db.commit()
            return
        except Exception as error:  # noqa: BLE001
            try:
                frappe.db.rollback()
            except Exception:  # noqa: BLE001 - the database is gone
                last = True
            if last or not isinstance(error, frappe.QueryDeadlockError):
                return _log('Unsaved forms: the copy of a saved form was not deleted', error)
        finally:
            try:
                frappe.db.sql('SET SESSION innodb_lock_wait_timeout=DEFAULT, SESSION lock_wait_timeout=DEFAULT')
            except Exception:  # noqa: BLE001 - the database is gone
                pass


def _end_of_copy(user, window, kind, name, new, stamp, took):
    if new:     # the name of a new form is made up in the page and never twice
        frappe.db.delete(DOCTYPE, {'user': user, 'form': _key(user, kind, name)})
    if window:
        if took:
            frappe.db.delete(DOCTYPE, {'name': took, 'user': user, 'form': _key(user, kind, name)})
        _mark(user, window, kind, name, stamp or '9')


def _mark(user, window, kind, name, stamp):
    """A copy of this form that is still on its way from this window comes too late."""
    frappe.db.sql(f"INSERT INTO `tab{DOCTYPE}` (`name`, `owner`, `creation`, `user`, `window`, `form`, `at`, `saved`) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
                  "ON DUPLICATE KEY UPDATE `saved`=VALUES(`saved`), `at`=VALUES(`at`), `head`=NULL, `content`=NULL, `size`=0",
                  (_key(user, window, kind, name), user, frappe.utils.now(), user, window, _key(user, kind, name), _now(), stamp))


# ---------- the end of a copy ----------

def forget(user):
    """The hook `person_locked`, and who left or has no account any more."""
    if user:
        try:
            frappe.db.delete(DOCTYPE, {'user': user})
        except Exception as error:  # noqa: BLE001 - after an update and before its migrate there is no table yet
            if not frappe.db.is_table_missing(error):
                raise


def account_changed(doc, method=None, old=None, *_more):
    """User: switched off, deleted or renamed. Employee: left."""
    if method in ('after_delete', 'on_trash'):
        forget(doc.name)
    elif method == 'after_rename':
        forget(old)
    elif doc.doctype == 'Employee':
        if doc.get('status') == 'Left':
            forget(doc.get('user_id'))
    elif not doc.get('enabled'):
        forget(doc.name)


def clean_up():
    """Every day, also while the switch is off: what is too old, and what belongs to nobody who may sign in."""
    now = _now()
    frappe.db.sql(f'DELETE FROM `tab{DOCTYPE}` WHERE `at`<=%s OR (`saved` IS NOT NULL AND `at`<=%s)', (now - _days() * 86400, now - rules.MARK_KEPT))
    frappe.db.sql(f'DELETE FROM `tab{DOCTYPE}` WHERE `user` NOT IN (SELECT `name` FROM `tabUser` WHERE `enabled`=1)')


# ---------- nobody through Frappe's own ways ----------

def nobody(doc=None, ptype=None, user=None, **_more):
    return False


def no_row(user=None, **_more):
    return '1=0'
