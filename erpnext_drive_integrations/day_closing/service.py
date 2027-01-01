"""The day closing of papers (P417; owner, 30 December 2026). The rules are in `rules.py`; the guide is `docs/guides/day-closing.md`.

* `check` (every save of a paper with a limit): a paper that is too old is refused, one entered after its noon is marked late for good.
* `run` (every 15 minutes): in the morning it lists the papers of yesterday that are not finished, settles the rows whose paper is finished or gone, and
  tells at noon what is still open. It changes no paper.
* Who sees the list is a setting for each type of paper, empty until somebody has decided it; on top of it a person sees only papers they may open.

The morning and the noon are the two hours of the attendance closing (`attendance_closing_from_hour`, `attendance_closing_head_hour`).
Refusal code: `too_old_to_post`. Written with AI assistance (Claude)."""
import datetime

import frappe
from frappe.utils import cint, get_datetime, getdate, now_datetime

from erpnext_drive_integrations.custom_hr import attendance_closing, closing_rules
from erpnext_drive_integrations.day_closing import rules

SINCE = 'day_closing_since'     # the day the list was last switched on (Frappe's default values)
NOBODY_TOLD = 'day_closing_nobody'
FAILED = 'Day closing: a step was left out'


def setting(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(key)


# ---------- a paper that comes late ----------

def is_late(day, entered_at, company=None):
    """Whether a paper of `day` that was entered at `entered_at` came after its noon. Reads only."""
    day = getdate(day)
    return get_datetime(entered_at) >= rules.settled_by(day, int(setting(closing_rules.HEAD_HOUR)), attendance_closing.days_off(company, day))


def _by_itself():
    """The system's own work: its jobs run as the built-in Administrator and answer no request; an update and an installation."""
    flags = frappe.flags
    return bool(flags.in_install or flags.in_migrate or flags.in_patch
                or (frappe.session.user == 'Administrator' and not getattr(frappe.local, 'request', None)))


def _start_of_the_books(doc):
    """An administrator who brings in what was before the ERP: a data import or an opening entry."""
    return (bool(frappe.flags.in_import) or doc.get('is_opening') == 'Yes') and 'System Manager' in frappe.get_roles()


def allow_old_day(doc):
    """The server's word, for this one save, that a wrong day is put right by the role that may, with a reason that is logged: whoever calls this has
    checked both (the arrival of a goods receipt, P418). A request cannot give it: Frappe takes no `flags` from one."""
    doc.flags.old_day_allowed = True


def count_as_new(doc):
    """For this one save the paper counts as entered now, whatever it was before: goods come into a receipt that had none (P418). Like `allow_old_day`,
    only the server can say it."""
    doc.flags.day_counts_as_new = True


def _original(doc, kind, before):
    """The cancelled paper that a corrected copy names, as the database has it. Which one it names stands since its first save."""
    if before is not None and doc.get('amended_from') != before.get('amended_from'):
        doc.set('amended_from', before.get('amended_from'))
    if not doc.get('amended_from'):
        return None
    fields = ['docstatus', f'{kind.day} as day', f'{rules.LATE} as late'] + ([f'{kind.party} as party'] if kind.party else [])
    first = frappe.db.get_value(doc.doctype, doc.amended_from, fields, as_dict=True)
    return frappe._dict(first, day=getdate(first.day)) if first and first.day else None


def check(doc, method=None):
    """`validate` of a paper with a limit, after ERPNext's own: that one may have set the date."""
    kind, now = rules.BY_NAME[doc.doctype], now_datetime()
    if not doc.get(kind.day):
        return
    day, before, company = getdate(doc.get(kind.day)), doc.get_doc_before_save(), doc.get('company')
    anew = bool(doc.flags.get('day_counts_as_new'))
    was = getdate(before.get(kind.day)) if before is not None and before.get(kind.day) and not anew else None
    moved, first = was != day, _original(doc, kind, before)
    kept = not anew and rules.keeps_its_day(first, day, doc.get(kind.party) if kind.party else None)     # no first entry: at each of its saves and at its submit
    other = bool(first) and first.day == day and not kept                                   # an old day for somebody else: a new paper
    alone, right = _by_itself(), bool(doc.flags.get('old_day_allowed'))
    late, changed = (cint(before.get(rules.LATE)), cint(before.get(rules.CHANGED))) if before is not None else (0, 0)
    if kept:
        late, changed = cint(first.late), cint(changed or (not alone and is_late(day, now, company)))
    elif moved and alone:
        late = 0
    elif moved:
        # It was entered when it was first saved; a day that is put back counts from now.
        late = cint(is_late(day, now if was is None or day < was else before.creation, company))
        changed = cint(changed or (right and is_late(day, now, company)))
    doc.set(rules.LATE, late)     # never what the page sent
    doc.set(rules.CHANGED, changed)
    # The one bill ERPNext makes of a till's bills carries their day. Its `flags` say so (erpnext/accounts/doctype/pos_invoice_merge_log/
    # pos_invoice_merge_log.py, v16.62.0, lines 176 and 204), never the field: a request can send that.
    if alone or kept or right or doc.flags.get('is_consolidated') or not rules.must_be_young(moved or other, doc.docstatus == 1, kind):
        return
    from erpnext_drive_integrations.custom_hr import late_save, service
    limit = int(setting(late_save.SETTING))
    if rules.too_old(day, now.date(), limit) and not _start_of_the_books(doc):
        service.stop(rules.too_old_text(doc.meta.get_label(kind.day), limit, bool(doc.get('purchase_stage'))), rules.TOO_OLD)


def cancelled(doc, method=None):
    """`before_cancel`: the day closing never refuses it; after the noon of its day the paper is marked."""
    kind = rules.BY_NAME[doc.doctype]
    if doc.get(kind.day) and not _by_itself() and is_late(doc.get(kind.day), now_datetime(), doc.get('company')):
        doc.set(rules.CHANGED, 1)


# ---------- who sees the list ----------

def _types(user):
    """The types of paper whose list this person is to see."""
    if not user or user == 'Guest':
        return []
    roles = set(frappe.get_roles(user))
    return sorted({row['parent'] for row in frappe.get_all(rules.ROLE, filters={'parenttype': rules.TYPE}, fields=['parent', 'role'], limit=0)
                   if row['role'] in roles and row['parent'] in rules.BY_NAME})


def query(user=None):
    """Frappe's list: the types this person is to see, and of those only papers they may open themselves."""
    from frappe.desk.reportview import build_match_conditions
    user, ways = user or frappe.session.user, []
    for name in _types(user):
        if not frappe.has_permission(name, 'read', user=user):
            continue
        may = build_match_conditions(name, user=user)
        ways.append(f"(`tab{rules.PAPER}`.`kind` = {frappe.db.escape(name)} AND EXISTS (SELECT 1 FROM `tab{name}` WHERE "
                    f"`tab{name}`.`name` = `tab{rules.PAPER}`.`paper` AND ({may or '1=1'})))")
    return f"({' OR '.join(ways)})" if ways else '1=0'


def has_permission(doc, ptype=None, user=None, permission_type=None, **kwargs):
    """Read only, and the same rule for one row."""
    user = user or frappe.session.user
    if (ptype or permission_type) not in (None, 'read', 'select', 'print', 'report', 'export') or doc.get('kind') not in _types(user):
        return False
    return bool(frappe.db.exists(doc.kind, doc.paper)) and bool(frappe.has_permission(doc.kind, 'read', doc=doc.paper, user=user))


# ---------- the job ----------

def run():
    """Every 15 minutes. Switched off, nothing is listed and nobody is told; the rows stay. Papers of the days before it was switched on are not listed."""
    since = frappe.db.get_default(SINCE)
    if setting(rules.SWITCH) != 'yes':
        if since:
            frappe.db.set_default(SINCE, '')
        return
    now = now_datetime()
    if not since:
        since = str(now.date())
        frappe.db.set_default(SINCE, since)
    last = _last_day(now)
    types = {row['name']: row for row in frappe.get_all(rules.TYPE, fields=['name', 'listed', 'department'], limit=0)}
    for kind in rules.LISTED:
        _saved(lambda: _settle(kind, last, now))  # noqa: B023
        if kind.name in types and cint(types[kind.name]['listed']):
            _saved(lambda: _list(kind, getdate(since), last, now, types[kind.name]['department']))  # noqa: B023
    _saved(lambda: _tell('`state` = %(open)s AND `listed_at` = %(now)s', now, rules.list_text))
    _saved(lambda: _noon(now))
    _saved(_nobody_sees)


def _saved(step):
    """One step and its commit: a failure undoes only that step and is written in the Error Log."""
    frappe.db.savepoint('day_closing')
    try:
        step()
    except Exception:  # noqa: BLE001
        frappe.db.rollback(save_point='day_closing')
        frappe.log_error(title=FAILED)
    frappe.db.commit()


def _last_day(now):
    """The newest day whose papers are listed: yesterday from the morning hour on, and not before every site's last shift of it is over for the hours
    the phones need; else the day before."""
    from erpnext_drive_integrations.custom_hr import service
    yesterday, hours, from_hour = now.date() - datetime.timedelta(days=1), int(setting(closing_rules.HOURS)), int(setting(closing_rules.FROM_HOUR))
    ready = [closing_rules.closes_at(yesterday, [], hours, from_hour)]
    for site in frappe.get_all('Field Site', filters={'enabled': 1}, fields=['day_shift', 'night_shift'], limit=0):
        try:
            ready.append(closing_rules.closes_at(yesterday, service._site_shift_times(site), hours, from_hour))
        except (TypeError, ValueError, AttributeError, frappe.ValidationError):
            continue     # a shift that cannot be read: the attendance closing tells the administrators
    return yesterday if max(ready) <= now else yesterday - datetime.timedelta(days=1)


def _settle(kind, last, now):
    rows = frappe.get_all(rules.PAPER, filters={'kind': kind.name, 'state': ['!=', rules.SETTLED]}, fields=['name', 'paper'], limit=0)
    fields = ['name', 'docstatus', f'{kind.day} as day'] + (['status'] if kind.name == 'Leave Application' else [])
    for at in range(0, len(rows), rules.AT_ONCE):
        part = rows[at:at + rules.AT_ONCE]
        papers = {row['name']: row for row in frappe.get_all(kind.name, filters={'name': ['in', [row['paper'] for row in part]]}, fields=fields, limit=0)}
        done = [row['name'] for row in part if not rules.still_open(papers.get(row['paper']), last)]
        if done:
            frappe.db.sql(f'UPDATE `tab{rules.PAPER}` SET `state` = %(state)s, `settled_at` = %(now)s WHERE `name` IN %(names)s',
                          {'state': rules.SETTLED, 'now': now, 'names': tuple(done)})


def _list(kind, since, last, now, department):
    """A row for each unfinished paper of the days from `since` to `last` that has none, or whose row was settled before."""
    leave = kind.name == 'Leave Application'
    found = frappe.db.sql(f'''SELECT p.`name`, p.`{kind.day}` AS day, p.`company`, {'p.`department`' if leave else 'NULL'} AS department, r.`name` AS listed
        FROM `tab{kind.name}` p LEFT JOIN `tab{rules.PAPER}` r ON r.`paper` = p.`name` AND r.`kind` = %(kind)s
        WHERE p.`docstatus` = 0 AND p.`{kind.day}` BETWEEN %(since)s AND %(last)s {"AND p.`status` = 'Open'" if leave else ''}
        AND (r.`name` IS NULL OR r.`state` = %(settled)s) ORDER BY p.`{kind.day}`, p.`name` LIMIT {rules.AT_ONCE}''',
                          {'kind': kind.name, 'since': since, 'last': last, 'settled': rules.SETTLED}, as_dict=True)
    hour = int(setting(closing_rules.HEAD_HOUR))
    for row in found:
        off = attendance_closing.days_off(row.company, row.day, now)
        values = dict(paper_date=row.day, company=row.company, department=row.department or department, state=kind.state, listed_at=now, settled_at=None, told_at=None,
                      due_at=closing_rules.head_told_from(row.day, now, hour, off))
        if row.listed:
            frappe.db.set_value(rules.PAPER, row.listed, values, update_modified=False)
        else:
            frappe.get_doc(dict(doctype=rules.PAPER, kind=kind.name, paper=row.name, **values)).insert(ignore_permissions=True)


def _readers():
    """Everybody who holds a role that is to see a list, and works here."""
    from erpnext_drive_integrations.custom_hr.access import works_here
    roles = sorted({row['role'] for row in frappe.get_all(rules.ROLE, filters={'parenttype': rules.TYPE}, fields=['role'], limit=0)})
    people = {row['parent'] for row in frappe.get_all('Has Role', filters={'parenttype': 'User', 'role': ['in', roles]}, fields=['parent'], limit=0)} if roles else ()
    return sorted(each for each in people if each not in ('Guest', 'Administrator') and works_here(each))


def _tell(where, now, text):
    """One notice a person for all types together, with the number of papers they may open themselves; who sees none hears nothing."""
    from erpnext_drive_integrations.custom_hr import service
    values = {'now': now, 'open': rules.OPEN}
    if not frappe.db.sql(f'SELECT `name` FROM `tab{rules.PAPER}` WHERE {where} LIMIT 1', values):
        return
    for person in _readers():
        rows = frappe.db.sql(f'SELECT `name` FROM `tab{rules.PAPER}` WHERE {where} AND {query(person)} ORDER BY `paper_date`, `paper`', values)
        if rows:
            service.notify(person, text(len(rows)), frappe._dict(doctype=rules.PAPER, name=rows[0][0]))


def _noon(now):
    """What is still open at its noon is told once. The notices and the note that they went are one step, so a failed one is tried again."""
    due = '`state` = %(open)s AND `told_at` IS NULL AND `due_at` <= %(now)s'
    _tell(due, now, rules.noon_text)
    frappe.db.sql(f'UPDATE `tab{rules.PAPER}` SET `told_at` = %(now)s WHERE {due}', {'now': now, 'open': rules.OPEN})


def _nobody_sees():
    """A list that is made while nobody is to see it: the administrators hear of it once, until roles are chosen."""
    from erpnext_drive_integrations.custom_hr import app_settings
    unseen = [row['name'] for row in frappe.get_all(rules.TYPE, filters={'listed': 1, 'seen': rules.NOBODY}, fields=['name'], limit=0)]
    key, title, told = 'day-closing-nobody', 'Nobody sees the unfinished papers', frappe.db.get_default(NOBODY_TOLD)
    if told and not unseen:
        frappe.db.set_default(NOBODY_TOLD, '')
        app_settings.alert(key, title, 'Roles are chosen.', state='resolved')
    elif unseen and not told and frappe.db.exists(rules.PAPER, {'kind': ['in', unseen], 'state': ['!=', rules.SETTLED]}):
        frappe.db.set_default(NOBODY_TOLD, '1')
        app_settings.alert(key, title, f'Choose who sees them in {rules.TYPE}.')
