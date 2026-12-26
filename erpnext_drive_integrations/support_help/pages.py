"""Whether a helper may see the page another person is about to open (P198, P347; CONTRACT.md, section 17): "a helper sees a page
only if they could open that page with their own sign-in; not sure = covered" (owner, 26 December 2026).

Shown are, by the helper's own rights in Frappe:
* a record: they may read that very record (roles, user permissions, shares and the app's own hooks, as Frappe decides);
* a new record not saved yet: they may make one of its kind;
* a list, report view or tree: every row the person's own rights show is one the helper's rights show too, whatever the filter
  (`_rows`): two people may open the same list and see different rows;
* a report: they may run it, their rights leave no row of its record type out, and they have no user permissions of their own
  (a report's code need not apply them);
* a workspace that holds links only: a number or a chart on it is counted with the person's rights.
For all of them the helper reads every permission level the person reads, no field is masked for them alone, and records of pay
need the right to all pay. A manager therefore sees a payslip only when it is their own.

Everything else is covered: mail, chat, Drive, the web windows, the editor, custom pages (they show what the person may see, and
no rule tells what that is), prints, dashboards, calendars, kanban boards, and every address that is not written exactly as the
Desk writes it. The parts of an address are read as Frappe's own router reads them (`frappe/public/js/frappe/router.js`, v16):
where two readings are possible, both must be allowed. Written with AI assistance (Claude).
"""
import re
from urllib.parse import unquote_to_bytes

import frappe

MAX = 600
VIEWS = ('list', 'report', 'tree')
QUERY_SECONDS = 2
# Records that hold mail, files, private notes, keys or somebody else's trail: never shown, whoever asks.
PRIVATE = frozenset({
    'Access Log', 'Activity Log', 'Comment', 'Communication', 'Connected App', 'Email Account', 'Email Queue', 'Error Log', 'Event', 'File',
    'File Link', 'Help Request', 'Note', 'Notification Log', 'OAuth Authorization Code', 'OAuth Bearer Token', 'OAuth Client',
    'Prepared Report', 'Social Login Key', 'Token Cache', 'ToDo', 'User Social Login', 'Version', 'View Log'})
HASH = re.compile(r'[\w.-]{0,140}')
NEW = re.compile(r'new(-.+)?')


def slug(name):
    """As Frappe's router: lower case, every space a hyphen."""
    return name.lower().replace(' ', '-')


def shell_slug(name):
    return slug(name.replace('&', 'and').replace('_', ' '))


def segments(route):
    """The decoded parts of a `/desk/...` address, or None when it is not written plainly. Each part is decoded once, as the
    router does; a part that still holds an escape, a slash of another kind or a control character is not plain."""
    if not isinstance(route, str) or len(route) > MAX or not route.startswith('/desk/') or '\\' in route or not route.isprintable():
        return None
    path, _, fragment = route.partition('#')
    if not HASH.fullmatch(fragment):
        return None
    path = path.partition('?')[0]
    out = []
    for part in path[len('/desk/'):].split('/'):
        if re.search(r'%(?![0-9A-Fa-f]{2})', part):
            return None
        try:
            part = unquote_to_bytes(part).decode('utf-8')
        except UnicodeDecodeError:
            return None
        if not part.strip() or part != part.strip() or part in ('.', '..') or not part.isprintable() or '\\' in part \
                or re.search(r'%[0-9A-Fa-f]{2}', part):
            return None
        out.append(part)
    return out if 0 < len(out) <= 8 else None


# ---------- what a part of the address names ----------

def _doctype(part):
    """The record type whose address this is, None for none, False for one that is not certain (two types, or a layout that
    takes the address of another)."""
    # The router's table is made of the names themselves: they are read in full, since a hyphen may stand for a hyphen or a space.
    names = [name for name in frappe.get_all('DocType', filters={'istable': 0}, pluck='name', limit_page_length=0) if slug(name) == part]
    layouts = [name for name in frappe.get_all('DocType Layout', pluck='name', limit_page_length=0) if slug(name) == part]
    if layouts or len(names) > 1:
        return False
    return names[0] if names else None


def _workspace(part):
    names = [row['name'] for row in frappe.get_all('Workspace', fields=['name', 'title'], limit_page_length=0)
             if part in (slug(row['name']), slug(row['title'] or row['name']))]
    return names[0] if len(names) == 1 else False if names else None


def _shell(part):
    return any(part == shell_slug(name) for name in frappe.get_all('Module Def', pluck='name', limit_page_length=0))


# ---------- one person's rights ----------

def _levels(meta, helper, person):
    """The helper reads every permission level the person reads, and no field is hidden behind a mask for the helper alone."""
    def of(kind, user):
        return set(meta.get_permlevel_access(kind, user=user))
    if not of('read', person) <= of('read', helper):
        return False
    masked = {int(field.get('permlevel') or 0) for field in meta.fields if field.get('mask')}
    return not (masked and (of('mask', person) & masked) - of('mask', helper))


def _pay(meta_module, doctype):
    from erpnext_drive_integrations.custom_hr import pay_privacy
    return doctype in pay_privacy.PAY_DOCTYPES or 'payroll' in (meta_module or '').lower()


def _type(doctype, helper, person):
    """The type's meta when the helper's rights do not fall short of the person's in any field; else None."""
    from erpnext_drive_integrations.custom_hr import pay_privacy
    if doctype in PRIVATE:
        return None
    meta = frappe.get_meta(doctype)
    if meta.istable or meta.is_virtual or not frappe.has_permission(doctype, 'read', user=helper) or not _levels(meta, helper, person):
        return None
    if _pay(meta.module, doctype) and not pay_privacy.sees_all(helper):
        return None
    return meta


def _record(doctype, name, helper, person):
    """A payslip of the helper's own passes too: `_type` is asked with that in mind."""
    from erpnext_drive_integrations.custom_hr import pay_privacy
    if doctype in PRIVATE:
        return False
    meta = frappe.get_meta(doctype)
    if meta.istable or meta.is_virtual or not _levels(meta, helper, person):
        return False
    if meta.issingle:
        return name == doctype and not _pay(meta.module, doctype) and bool(frappe.has_permission(doctype, 'read', user=helper))
    found = frappe.db.get_value(doctype, name, 'name')
    if found is None:       # not saved yet: what is typed there is the person's, on a form the helper could open empty
        return bool(NEW.fullmatch(name)) and _type(doctype, helper, person) is not None \
            and bool(frappe.has_permission(doctype, 'create', user=helper))
    if str(found) != name:  # the database finds a name in any case; only the very name is this record
        return False
    if not frappe.has_permission(doctype, 'read', doc=name, user=helper):
        return False
    if doctype == 'Employee':   # its page counts the pay records, for those who may see them
        return pay_privacy.may_see(name, helper) or not pay_privacy.may_see(name, person)
    if not _pay(meta.module, doctype):
        return True
    employee = frappe.db.get_value(doctype, name, 'employee') if meta.has_field('employee') else None
    return bool(pay_privacy.may_see(employee, helper))


def _condition(doctype, user):
    from frappe.desk.reportview import build_match_conditions
    return build_match_conditions(doctype, user=user) or ''


def _rows(doctype, helper, person):
    """Whether every row the person may see is one the helper may see. The conditions are Frappe's own for each of the two; the
    question to the database is whether one row fits the person's and not the helper's."""
    theirs = _condition(doctype, helper)          # raises when the helper may read none
    if not theirs:
        return True
    mine = _condition(doctype, person)
    if mine == theirs:
        return True
    if not mine:
        return False
    found = frappe.db.sql(f'SET STATEMENT max_statement_time={QUERY_SECONDS} FOR SELECT 1 FROM `tab{doctype}`'
                          f' WHERE ({mine}) AND COALESCE(({theirs}), 0) = 0 LIMIT %(one)s', {'one': 1})
    return not found


def _list(doctype, rest, helper, person):
    meta = _type(doctype, helper, person)
    if meta is None or meta.issingle:
        return False
    if not rest:
        if (meta.default_view or 'List') not in ('List', 'Report', 'Tree'):
            return False
    elif rest[0] != 'view' or len(rest) < 2 or rest[1] not in VIEWS or len(rest) > (3 if rest[1] == 'report' else 2):
        return False
    return _rows(doctype, helper, person)


def _report(name, helper, person):
    from erpnext_drive_integrations.custom_hr import pay_privacy
    names = [name]
    row = frappe.db.get_value('Report', name, ['name', 'ref_doctype', 'module', 'disabled', 'report_type', 'reference_report'], as_dict=True)
    if row and row['report_type'] == 'Custom Report':
        names.append(row['reference_report'])
        base = frappe.db.get_value('Report', row['reference_report'], ['name', 'ref_doctype', 'module', 'disabled', 'report_type'],
                                   as_dict=True)
        if row['name'] != name or not base or base['report_type'] == 'Custom Report':
            return False
        if row['disabled']:
            return False
        name, row = row['reference_report'], base
    if not row or row['name'] != name or row['disabled'] or not row['ref_doctype']:
        return False
    roles = set(frappe.get_roles(helper))
    for each in names:
        allowed = frappe.get_all('Has Role', filters={'parent': each, 'parenttype': 'Report'}, pluck='role')
        for custom in frappe.get_all('Custom Role', filters={'report': each}, pluck='name'):
            allowed = frappe.get_all('Has Role', filters={'parent': custom, 'parenttype': 'Custom Role'}, pluck='role') or allowed
        if allowed and not roles & set(allowed):
            return False
    doctype = row['ref_doctype']
    if _pay(row['module'], doctype) and not pay_privacy.sees_all(helper):
        return False
    from frappe.permissions import get_user_permissions
    return (_type(doctype, helper, person) is not None and bool(frappe.has_permission(doctype, 'report', user=helper))
            and not get_user_permissions(helper) and not _condition(doctype, helper))


def _workspace_shown(name, helper):
    doc = frappe.get_doc('Workspace', name)
    if not doc.get('public') or doc.get('for_user') or doc.get('type') not in (None, '', 'Workspace'):
        return False
    if any(doc.get(field) for field in ('charts', 'number_cards', 'quick_lists', 'custom_blocks')) \
            or any(row.get('stats_filter') for row in doc.get('shortcuts') or []):
        return False
    roles = {row.get('role') for row in doc.get('roles') or []}
    blocked = frappe.get_all('Block Module', filters={'parent': helper, 'parenttype': 'User'}, pluck='module')
    return doc.get('module') not in blocked and (not roles or bool(roles & set(frappe.get_roles(helper))))


# ---------- the whole ----------

def _read(parts, helper, person):
    """What these parts show, read without a shell in front: True or False, or None when they name nothing we know."""
    first, rest = parts[0], parts[1:]
    if first == 'query-report':
        return len(rest) == 1 and _report(rest[0], helper, person)
    if first == 'private':
        return False
    workspace = _workspace(first)
    if workspace is not None:          # the router takes a workspace before a record type of the same address
        return bool(workspace) and not rest and _workspace_shown(workspace, helper)
    doctype = _doctype(first)
    if doctype is None:
        return None
    if doctype is False:
        return False
    if not rest and frappe.get_meta(doctype).issingle:
        return _record(doctype, doctype, helper, person)
    if not rest or rest[0] == 'view':
        return _list(doctype, rest, helper, person)
    return _record(doctype, '/'.join(rest), helper, person)


def may_show(helper, person, app, route):
    """True only when the helper could see this very page with their own sign-in. app: the Desk's name of the application."""
    if not helper or not person or not isinstance(app, str) or app not in ('erp', *frappe.get_installed_apps()):
        return False
    parts = segments(route)
    if not parts:
        return False
    whole = _read(parts, helper, person)
    # A shell (a module's sidebar) may stand in front: /desk/stock/item is the list of items.
    if len(parts) > 1 and _shell(parts[0]):
        inner = _read(parts[1:], helper, person)
        if inner is not None:
            named = _doctype(parts[0])
            # A record type of the same address wins for a person who may read it: then both readings must be allowed.
            return inner is True and (named is None or whole is True)
    return whole is True
