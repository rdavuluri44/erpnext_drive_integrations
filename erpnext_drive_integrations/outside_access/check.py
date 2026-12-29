"""For the test site, on the server: one outside reader tries every installed kind of record, with Frappe's real rights (P409).

    bench --site <test site> execute erpnext_drive_integrations.outside_access.check.every_kind

It makes an account of its own inside a transaction that is never stored, and chat hears nothing of it. That is one long transaction over whole
tables: run it at a quiet time. For each kind it asks for every right there is, also a site's own, on a record and on the ones that are shared,
asks for the list in both of Frappe's ways, then shares a record with everybody and asks again, and tries to save a new one. So a kind that would
open only once somebody shares a record of it is found too. The unit tests ask the same of the sources; this asks it of the site as it is, with
its custom fields, rights and every app it runs.

Answers {kinds, open, own, empty, not_tried}:

- `open`: [what, kind, how many records]. It must be empty.
- `own`: the same for records of the account itself, counted apart.
- `empty`: how many kinds have no record here; of those only the list and saving were tried.
- `not_tried`: [kind, why]. Neither open nor closed: look at it by hand.

It cannot see code that reads the database without asking for rights. Only the door closes that (guards.py).
"""
import frappe

from erpnext_drive_integrations.outside_access import door, guards, readers, rules

WHO = 'outside-check@example.com'
MOST = 20                       # shared records of one kind that are tried


def every_kind():
    if frappe.session.user != 'Administrator' or getattr(frappe.local, 'request', None):
        raise frappe.PermissionError('server_only')
    if frappe.db.exists('User', WHO):
        raise ValueError(f'{WHO} is there already; look at it first')
    wide, commit, chat = readers.everybody, frappe.db.commit, frappe.conf.get('chat_rooms')
    said = {'kinds': 0, 'open': [], 'own': [], 'empty': 0, 'not_tried': []}
    try:
        frappe.db.commit = lambda *_, **__: None      # nothing of this is stored, whatever a hook does
        # As on a site without chat: who waits for the chat server stands in the sign-in registry, which no rollback here reaches.
        frappe.conf['chat_rooms'] = None
        now = readers.clock()
        readers.everybody = lambda: {WHO: [{'case': 'check', 'starts': now - 60, 'ends': now + 3600, 'on': True}]}
        door.no_shares()                # as at the start of every request
        doc = frappe.get_doc({'doctype': 'User', 'email': WHO, 'first_name': WHO, 'send_welcome_email': 0, 'enabled': 1})
        doc.flags.outside_access = doc.flags.no_welcome_mail = True
        doc.insert(ignore_permissions=True)
        held = frappe.get_roles(WHO)
        if set(held) - {rules.ROLE, 'All', 'Guest'}:
            said['open'].append(['roles', ', '.join(sorted(held)), len(held)])
        for kind in frappe.get_all('DocType', fields=['name', 'issingle', 'istable', 'is_virtual'], order_by='name'):
            said['kinds'] += 1
            try:
                _try(kind, said)
            except Exception as error:  # noqa: BLE001 - one broken kind does not hide the others; it is named
                said['not_tried'].append([kind['name'], type(error).__name__])
            finally:
                frappe.set_user('Administrator')
                frappe.clear_messages()
        return said
    finally:
        readers.everybody, frappe.db.commit, frappe.conf['chat_rooms'] = wide, commit, chat
        frappe.set_user('Administrator')
        frappe.db.rollback()
        frappe.clear_cache(user=WHO)


def _try(kind, said):
    name = kind['name']
    if name not in guards.WRITTEN and _as_them(lambda: guards.document(frappe._dict(doctype=name), 'validate') or True):
        said['open'].append(['save', name, 1])
    if kind['is_virtual']:
        # Its records are no rows of the database: its own code brings them. Only the right on the kind as a whole can be asked for here.
        if _allowed(name, 'read'):
            said['open'].append(['read', name, 1])
        said['not_tried'].append([name, 'virtual'])
    elif kind['istable']:
        _rows(name, said)
    else:
        _records(kind, said)


def _rows(name, said):
    """The rows of a table inside records: the right on them is the right on the record above. Asked once below each kind that holds some."""
    above = frappe.get_all(name, filters={'parenttype': ['is', 'set']}, pluck='parenttype', distinct=True, limit=0)
    said['empty'] += not above
    asked = False
    for holder in above:
        if not frappe.db.exists('DocType', holder):
            continue                    # a word of Frappe's own, such as __default: no kind, so there is no right on it
        if _as_them(lambda: frappe.get_list(name, parent_doctype=holder, pluck='name', limit=1)):
            said['open'].append(['list', name, 1])
        rows = frappe.get_all(name, filters={'parenttype': holder}, fields=['name', 'parent', 'parenttype', 'parentfield'], limit=MOST)
        row = next((each for each in rows if frappe.db.exists(holder, each.parent)), None)
        if row:
            asked = True
            # The row itself, not its name: Frappe looks up only a name that is a text, and some tables number their rows.
            if _allowed(name, 'read', row):
                said['open'].append(['read', name, 1])
    if above and not asked:
        said['not_tried'].append([name, 'no record above'])


def _records(kind, said):
    name = kind['name']
    names = [name] if kind['issingle'] else frappe.get_all(name, pluck='name', limit=1)
    if not kind['issingle']:
        shared = frappe.get_all('DocShare', filters={'share_doctype': name}, pluck='share_name', distinct=True, limit=MOST)
        names += [each for each in shared if str(each) != str(names[0] if names else '') and frappe.db.exists(name, each)]
        if name == 'User' and WHO not in names:
            names.append(WHO)
    said['empty'] += not names
    _ask(kind, names, '', said)
    if names:
        # Written past the guards of a share, and never stored: it is the question, not a share.
        share = frappe.get_doc({'doctype': 'DocShare', 'share_doctype': name, 'share_name': names[0], 'everyone': 1, 'read': 1, 'write': 1, 'share': 1, 'submit': 1})
        share.name = frappe.generate_hash(length=10)
        share.db_insert()
        _ask(kind, names[:1], ' when shared', said)
        frappe.db.delete('DocShare', {'name': share.name})


def _ask(kind, names, when, said):
    """Every right on these records, and what the lists bring."""
    from frappe.permissions import get_rights
    name = kind['name']
    own = set() if kind['issingle'] else {str(each) for each in frappe.get_all(name, filters={'owner': WHO}, pluck='name', limit=0)}
    if name == 'User':
        own.add(WHO)
    opened = {right: [each for each in names if _allowed(name, right, each)] for right in get_rights(name)}
    if not kind['issingle']:
        from frappe.model.db_query import DatabaseQuery
        # Frappe makes a list in two ways, each with its own look at the rights.
        ways = (lambda: frappe.get_list(name, pluck='name', limit=0), lambda: DatabaseQuery(name).execute(fields=['name'], pluck='name', limit_page_length=0))
        opened['list'] = {str(each) for way in ways for each in _as_them(way) or ()}
    for what, found in opened.items():
        mine = [each for each in found if str(each) in own]
        for where, many in (('own', len(mine)), ('open', len(found) - len(mine))):
            if many:
                said[where].append([what + when, name, many])


def _allowed(name, right, one=None):
    return _as_them(lambda: frappe.has_permission(name, right, doc=one, user=WHO))


def _as_them(work):
    frappe.set_user(WHO)
    try:
        return work()
    except frappe.PermissionError:
        return None
    finally:
        frappe.set_user('Administrator')
