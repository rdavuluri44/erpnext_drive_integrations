"""Who may look into a department or a project that is not their own (owner, 27 December 2026).

* **Two dimensions:** a project manager is top in their projects, a head in their department across all projects. The level "Top management"
  opens nothing by itself, in tasks and in chat. Everybody's own place stays as it was.
* **Somebody else is let in by the top person of that area,** signed on the key phone, and taken out again by whoever is its top person then.
  Nobody lets in themselves or a second account of theirs. An administrator, HR or the owner cannot do it in their place.
* **A group** is a chat room that belongs to no project and to no single department (company-wide, management), or one that the company's
  list marks closed (pay, one person's record, an investigation). Only the HR Head lets people in there: no administrator, not the owner, nor
  the list of spaces or a designation. The HR Head's own entry needs the owner's yes. Without an HR Head nobody is let in.
* **What it opens:** reading the tasks and the chat rooms of the area. Directing its tasks stays with the top person.
* **An own place counts once its top person confirmed it** (`standing`, `on_site`): the department, the level of a designation and the
  site rows that are in the records when the rule is switched on count; what somebody writes later opens nothing until the head or the project
  manager said yes. A new project manager, and a wider level of somebody without a department, is confirmed by the HR Head; of administrators
  and HR people by whoever installs the heads (custom_hr/installed.py). What a room belongs to is kept
  too (`kept_rooms`): a new department or site of the right name opens no room, and a group stays one, until the HR Head or the owner says so.
  Such a change made by an administrator or HR is a line of the Monday report (`record_changed`).
* **It ends by itself** when the person leaves, is locked, or their account is no longer the one of their employee record.
* **The first day** is the day the owner switches the rule on (`SETTING`, off by default: who sees what stays as it was, by the old level).
  Nobody is let in by the old level then. Each top person sees who had access to their area through it, and answers. Only the owner switches it,
  on and off; both are lines of the Monday report. What counts is the sealed record, not the setting's field.

What was decided stands sealed in the sign-in registry, outside the database, as in custom_hr/mailbox_access.py: no form, no import, no REST
call and no role reaches it. Guide: docs/guides/team-tasks-and-inbox.md. Written with AI assistance (Claude).
"""
import contextlib
import hashlib
import json
import time

import frappe

from erpnext_drive_integrations.custom_hr import installed, owner_rules, ownership, request_log
from erpnext_drive_integrations.team_tasks import rules

DEPARTMENT, PROJECT, GROUP, MANAGER, LEVEL = 'department', 'project', 'group', 'manager', 'level'   # manager: of whom a project's managers are; level: a wider level of somebody without a department; a group: the address of its room (chat_rooms/rules.py `belongs`)
DOCTYPES = {DEPARTMENT: ('Department', 'department_name'), PROJECT: ('Project', 'project_name')}
ONLY = {DEPARTMENT: 'area_head_only', PROJECT: 'area_manager_only', GROUP: 'area_hr_head_only', MANAGER: 'owner_only', LEVEL: 'owner_only'}   # who else tries gets this sentence
SETTING = 'areas_by_top_person'
STARTED = 'areas_started'
LOCAL = 'team_task_areas'      # (is the rule on, who was let in), read once a request
KEEP_SECONDS = 100 * 86400   # the lines of the weekly report, which shows twelve weeks
LINES = 2000
MOST = 200                   # names in one answer to the first day's list
# `on`: the rule is in force. `open`: {area: {account: {employee, by, at}}}; `before`: {account: {employee, all, projects}}, who had access through the old level when it was switched on, None
# before that; `answered`: {area: [accounts]}; `lines`: [seconds, code, values].
# `asked`: {area: {account: employee}}, let into an area that was merged into this one. `places`: {area: {account: {employee, as}}}, the own places
# that count; `refused`: the same, of those that got a no. `rooms`: {address: what it belonged to when it was last confirmed}.
CHANGES_A_DAY = 50           # lines of one person's changes; more are counted in one line, so nobody pushes older lines out
OWNERS = (MANAGER, LEVEL)    # what the HR Head confirms, and the owner of administrators and HR people (`_by_hr`); nobody is let into these
HR_CONFIRMS_MANAGERS = True    # decided by the owner on 27 December 2026; of administrators and HR people the owner is asked (`_by_hr`)
SITE = 'site:'               # a site of no project is confirmed by the HR Head, as {group:site:NAME}
PARTS = ('departments', 'projects', 'sites')
EMPTY = {'v': 0, 'asked': {}, 'places': {}, 'refused': {}, 'rooms': {}, 'on': False, 'open': {}, 'before': None, 'answered': {}, 'lines': []}
WIDER = (rules.TOP, rules.PM, rules.SUPERVISOR)   # levels of a designation that open more than one's own tasks; heads are installed
NO_SCREEN = 'area_no_screen'   # shown as the code: its text is proposed, not agreed
refuse = ownership.refuse


class Changed(Exception):
    """Somebody else wrote meanwhile."""


# ---------- what was decided ----------

@contextlib.contextmanager
def _registry():
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS team_areas (site TEXT PRIMARY KEY, v INTEGER NOT NULL, sealed TEXT NOT NULL)')
        yield db


def read():
    """The state, or ownership.UNREADABLE: also when it was there once and is gone."""
    with _registry() as db:
        row = db.execute('SELECT v, sealed FROM team_areas WHERE site=?', (frappe.local.site,)).fetchone()
    if row is None:
        return ownership.UNREADABLE if frappe.db.get_global(STARTED) else json.loads(json.dumps(EMPTY))
    state = ownership.unseal(row['sealed'])
    if state is ownership.UNREADABLE or not isinstance(state.get('open'), dict):
        return ownership.UNREADABLE
    return dict(json.loads(json.dumps(EMPTY)), **dict(state, v=row['v']))


def _read():
    state = read()
    if state is ownership.UNREADABLE:
        refuse('server_only')
    return state


def _keep(state):
    """Written only over the version it was made from."""
    was, now = state['v'], int(time.time())
    good = _lines(state)
    if len(good) < len(state['lines']):
        good.append([int(now), 'line_area_damaged', {}])     # no sentence: that week's page says it is not complete
    state['lines'] = [one for one in good if now - one[0] < KEEP_SECONDS][-LINES:]
    sealed = ownership.seal(dict(state, v=was + 1))
    with _registry() as db:
        if was == 0:
            done = db.execute('INSERT OR IGNORE INTO team_areas (site, v, sealed) VALUES (?, 1, ?)', (frappe.local.site, sealed))
        else:
            done = db.execute('UPDATE team_areas SET v=?, sealed=? WHERE site=? AND v=?', (was + 1, sealed, frappe.local.site, was))
        if done.rowcount != 1:
            raise Changed()
    if state['on'] and not frappe.db.get_global(STARTED):
        frappe.db.set_global(STARTED, '1')
    state['v'] = was + 1
    setattr(frappe.local, LOCAL, None)


def _change(what):
    """what(state) answers whether it changed something; done again when somebody else wrote meanwhile. For what no person waits for."""
    for _try in range(3):
        state = read()
        if state is ownership.UNREADABLE:
            return None
        found = what(state)
        if not found:
            return found
        with contextlib.suppress(Changed):
            _keep(state)
            return found
    raise Changed()


def _save(state):
    try:
        _keep(state)
    except Changed:
        refuse('request_too_old')


def _key(kind, area):
    return f'{kind}:{area}'


def _line(state, act, key, user, by=None):
    """For the area's own list and the owner's Monday report. `act`: in, off, no (the first day's list), over (by itself)."""
    kind, _, area = key.partition(':')
    values = {'name': ownership.full_name(user), 'user': user, kind: label(kind, area), 'area': key}
    if by:
        values.update(by=ownership.full_name(by), role='owner' if ownership.is_owner_account(by) and kind == GROUP else 'hr_head')
        if kind in OWNERS:
            values['role'] = 'owner' if ownership.is_owner_account(by) else 'hr_head' if _hr_head(by) else 'administrator'
        elif kind != GROUP:
            values.pop('role')   # the sentence says it: head of Accounts, project manager of project A
    state['lines'].append([int(time.time()), f'line_area_{act}_{kind}', values])


# The lines an area's own list shows: those about a person. The others (a room, the switch, a change of a record, one of a later version) stand
# only in the Monday report.
ACTS = {f'line_area_{act}_{kind}': act for act in ('in', 'off', 'no', 'over', 'own', 'not') for kind in ONLY}


def _lines(state):
    """The lines that can be read: a damaged one takes no list from anybody and stops no change."""
    return [one for one in state['lines'] if isinstance(one, list) and len(one) == 3 and isinstance(one[0], (int, float))
            and isinstance(one[1], str) and isinstance(one[2], dict)]


# ---------- who is who ----------

def _groups():
    from erpnext_drive_integrations.chat_rooms import sync
    found = sync.groups()
    for site in frappe.get_all('Field Site', fields=['name', 'site_name', 'project']):
        if not site.get('project'):
            found[SITE + site['name']] = {'name': site.get('site_name') or site['name'], 'closed': False}
    return found


def label(kind, area):
    if kind == GROUP:
        return _groups().get(area, {}).get('name') or area
    if kind == LEVEL:
        return rules.LEVEL_LABELS.get(area, area)
    doctype, field = DOCTYPES[PROJECT if kind == MANAGER else kind]
    return frappe.db.get_value(doctype, area, field) or area


def _logged(key):
    """For the Activity Log, which administrators read."""
    return 'a group' if key.startswith(GROUP) else key


def _place(kind, area):
    """As the agreed texts name it: Accounts, project A. A closed room is not named where others may read it."""
    if kind == GROUP and _groups().get(area, {}).get('closed'):
        return 'a group'
    return ('project ' if kind == PROJECT else '') + label(kind, area)


def _employee(user):
    return frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'name')


def _here(user, employee):
    """The same person, still working here and not locked."""
    from erpnext_drive_integrations.custom_hr import presence
    return bool(employee) and _employee(user) == employee and bool(frappe.db.get_value('User', user, 'enabled')) and not presence.suspended(user)


def heads():
    """`installed.heads()`. A record that cannot be read makes nobody a head: the designation decides only on a site that never had one."""
    found = installed.heads()
    return {} if found is None and ownership.read() is ownership.UNREADABLE else found


def _levels():
    return {row['designation']: rules.level_of(row['level']) for row in frappe.get_all('Team Task Level', fields=['designation', 'level'])}


def _rows():
    return frappe.get_all('Team Task Scope Item', filters={'parenttype': 'Team Task Scope'}, fields=['parent', 'project', 'department'])


def _staff():
    return frappe.get_all('Employee', filters={'status': 'Active'}, fields=['name', 'user_id', 'designation'])


def managers():
    """{account: {projects}} of the project managers, as the tasks and the chat know them: the designation's level and the rows, once the rule is on
    only those who were confirmed."""
    found = _by_rows()
    if not on():
        return found
    out = {user: {p for p in mine if _placed(MANAGER, p, user, _employee(user))} for user, mine in found.items()}
    return {user: mine for user, mine in out.items() if mine}


def _by_rows():
    levels, rows, found = _levels(), _rows(), {}
    for person in _staff():
        if person.get('user_id') and levels.get(person.get('designation')) == rules.PM:
            mine = {row['project'] for row in rows if row['parent'] == person['user_id'] and row.get('project')}
            if mine:
                found[person['user_id']] = mine
    return found


def _writes_rows(user):
    """An administrator or HR may write a designation, its level and a project's row, so they may have made themselves the project manager:
    such a one, by whichever account, lets nobody into a project."""
    return bool(installed.same_person(user, sorted({*installed.holders(owner_rules.ADMIN_ROLE), *installed.holders(installed.HR_ROLE)})))


def _owner_asked(user):
    """Administrators and HR people, by any account: whether they are a project manager or have a wider level the owner says, not the HR Head."""
    from erpnext_drive_integrations.custom_hr import access
    return _writes_rows(user) or bool(installed.same_person(user, sorted({each for role in access.HR_ROLES for each in installed.holders(role)})))


def _owner(user):
    """The owner's own account: nobody stands above them who could confirm their places, so these count at once."""
    return bool(owner_rules.among(user, ownership.users()))


# ---------- the own place ----------

def _claims():
    """{area: {account: {'employee', 'as'}}} of every own place the records name now. `as`: what counts there: the level of a designation that opens
    more than one's own tasks, or the rows of a site."""
    levels, rows, known, out, employees = _levels(), _rows(), heads() or {}, {}, {}
    managing = _by_rows()
    for person in frappe.get_all('Employee', filters={'status': 'Active'}, fields=['name', 'user_id', 'designation', 'department']):
        user = person.get('user_id')
        if not user:
            continue
        employees[user] = person['name']
        level = levels.get(person.get('designation')) or rules.MEMBER
        level, headed = installed.level(user, level, set(), known, rules.TOP, rules.HEAD, rules.PM, rules.SUPERVISOR)
        more = level in WIDER and not headed and user not in managing
        key = _key(DEPARTMENT, person['department']) if person.get('department') else _key(LEVEL, level) if more else None
        if key:
            out.setdefault(key, {})[user] = {'employee': person['name'], 'as': [level] if more else []}
    for user, projects in managing.items():
        for project in projects:
            out.setdefault(_key(MANAGER, project), {})[user] = {'employee': employees.get(user), 'as': []}
    sites = {site['name']: site for site in frappe.get_all('Field Site', fields=['name', 'project'])}
    for row in frappe.get_all('Field Site Member', filters={'parenttype': 'Field Site', 'enabled': 1}, fields=['parent', 'user', 'team_role', 'department']):
        if row.get('user') and row['parent'] in sites:
            one = out.setdefault(_site_key(sites[row['parent']]), {}).setdefault(row['user'], {'employee': employees.get(row['user']), 'as': []})
            one['as'].append(_as(row['parent'], row))
    return out


def _site_key(site):
    return _key(PROJECT, site['project']) if site.get('project') else _key(GROUP, SITE + site['name'])


def _as(site, row):
    return json.dumps([site, row.get('team_role') or '', row.get('department') or ''])


def _covers(kept, claim):
    return bool(kept) and kept['employee'] == claim['employee'] and set(claim['as']) <= set(kept['as'])


def _placed(kind, area, user, employee, needs=()):
    return _covers(_now()[2]['places'].get(_key(kind, area), {}).get(user), {'employee': employee, 'as': needs}) or _owner(user)


def standing(user, employee, department, level, projects, head):
    """(level, projects, department) that count of what the records say of a person; as they are while the rule is off. `head`: installed as one."""
    if not on():
        return level, projects, department
    led = {p for p in projects if _placed(MANAGER, p, user, employee)} if level == rules.PM else set()
    if not (head or led) and level in WIDER and not _placed(
            *((DEPARTMENT, department) if department else (LEVEL, level)), user, employee, [level]):
        level = rules.MEMBER
    own = bool(department) and (head and department in (heads() or {}).get(user, ()) or _placed(DEPARTMENT, department, user, employee))
    return level, led, department if own else None


def on_site(site, row):
    """Whether a site's row of a person counts: always while the rule is off."""
    if not on():
        return True
    kept = _now()[2]['places'].get(_site_key(site), {}).get(row.get('user'))
    return bool(kept) and _as(site['name'], row) in kept['as'] or _owner(row.get('user')) or bool(site.get('project')) and _placed(
        MANAGER, site['project'], row.get('user'), _employee(row.get('user')))


def _unconfirmed(state, key, claims):
    """Whose own place in this area waits for an answer: {account: claim}."""
    kind, _, area = key.partition(':')
    if not area:
        return {}
    known = heads() or {}
    return {user: claim for user, claim in sorted(claims.get(key, {}).items())
            if not _owner(user) and not _covers(state['places'].get(key, {}).get(user), claim) and not _covers(state['refused'].get(key, {}).get(user), claim)
            and not (kind == DEPARTMENT and not claim['as'] and area in known.get(user, ()))
            and not (kind == PROJECT and _covers(state['places'].get(_key(MANAGER, area), {}).get(user), dict(claim, **{'as': []})))}


def _tidy_places(state):
    """What the records no longer say is forgotten: coming back is a new place, which is asked for again."""
    claims, changed = _claims(), False
    for part in ('places', 'refused'):
        for key, people in list(state[part].items()):
            for user, kept in list(people.items()):
                now = claims.get(key, {}).get(user)
                if not now or now['employee'] != kept['employee']:
                    people.pop(user)
                elif set(kept['as']) - set(now['as']):
                    kept['as'] = [one for one in kept['as'] if one in now['as']]
                else:
                    continue
                changed = True
            if not people:
                state[part].pop(key)
    return changed


# ---------- what the rooms belong to ----------

def kept_rooms():
    """What binds the rooms, only while the rule is on: before that nobody could confirm a change, so the records count as they are."""
    return _now()[2]['rooms'] if on() else {}


def _facts():
    from erpnext_drive_integrations.chat_rooms import sync
    return {alias: dict({part: sorted(one[part]) for part in PARTS}, group=one['group'], name=one['name']) for alias, one in sync.facts().items()}


def unnamed_rooms():
    """The addresses of the groups, now or when they were last confirmed, whether the rule is on or off: no log and no alert names them."""
    return {alias for alias, one in [*_now()[2]['rooms'].items(), *_facts().items()] if one['group']}


def old_rooms(listed):
    """{address: name} of the rooms and spaces known from before that the server's list no longer has. A group is not named, as in the logs."""
    return {alias: 'a group' if one['group'] else one['name'] for alias, one in _now()[2]['rooms'].items() if alias not in listed}


def _keep_rooms(state):
    """A new room is taken as it is. A room that is known loses what the records no longer say; while the rule is off it also gains what they say. A
    group stays one."""
    changed = False
    for alias, one in _facts().items():
        was = state['rooms'].get(alias)
        now = dict(one)
        if was and (state['on'] or was['group']):
            now.update({part: [each for each in one[part] if each in was[part]] for part in PARTS}, group=was['group'] or one['group'])
        if now != was:
            state['rooms'][alias], changed = now, True
    return changed


def keep_rooms():
    """Before each run of the rooms. While the rule is off this only prepares it, so it stops no run."""
    try:
        _change(_keep_rooms)
    except Exception:  # noqa: BLE001
        if on():
            raise
        frappe.log_error(title='What the chat rooms belong to was not written down')


def _room_news(state):
    """{address: {'name', 'mark', what it would belong to now}} of the rooms that somebody would open by a new record."""
    found = {}
    for alias, one in _facts().items():
        was = state['rooms'].get(alias)
        if was and (any(set(one[part]) - set(was[part]) for part in PARTS) or was['group'] and not one['group']):
            found[alias] = dict(one, mark=hashlib.sha256(json.dumps(one, sort_keys=True).encode()).hexdigest()[:16])
    return found


def _hr_heads():
    """The accounts with the HR Head's role, whoever they are."""
    return installed.holders(installed.HR_ROLE)


def _hr_head(user):
    """The HR Head who decides: no administrator (with a second account neither) and not the owner."""
    return owner_rules.among(user, _hr_heads()) and not ownership.is_owner_account(user) and not installed.same_person(
        user, installed.holders(owner_rules.ADMIN_ROLE))


def _by_hr(kind):
    """Whether the HR Head confirms this kind, and not the owner: while there is an HR Head who can. Of administrators and HR people
    (`_owner_asked`) the owner is asked all the same."""
    return HR_CONFIRMS_MANAGERS and kind in OWNERS and any(_hr_head(user) and _here(user, _employee(user)) for user in _hr_heads())


def top_of(user):
    """[(kind, area)] this person is the top person of."""
    if not _here(user, _employee(user)):
        return []
    known = heads() or {}
    found = [(DEPARTMENT, area) for area in known.get(installed._mine(user, known), ())]
    projects = managers().get(user, ())
    if projects and (_owner(user) or not _writes_rows(user)):
        found += [(PROJECT, area) for area in projects]
    if _hr_head(user):
        found += [(GROUP, area) for area in _groups()]
    return sorted(found)


# ---------- what the tasks and the chat ask ----------

def on():
    """Is the rule in force. A record that cannot be read means yes: nothing opens because of a damage."""
    return _now()[0]


def let_in():
    """{(account, employee): {'department': {...}, 'project': {...}, 'group': {...}}} of everybody let in, read once a request. A record that cannot be read
    lets nobody in, and no task or room fails for it."""
    return _now()[1]


def _now():
    local = getattr(frappe, 'local', None)
    kept = getattr(local, LOCAL, None)
    if kept is not None or local is None:
        return kept or (False, {}, EMPTY, False)
    try:
        state = read()
    except Exception:  # noqa: BLE001 - a site that never switched it on goes on as before
        state = ownership.UNREADABLE if frappe.db.get_global(STARTED) else EMPTY
    found, lost = {}, state is ownership.UNREADABLE
    if lost:
        frappe.log_error(title='Who was let into a department or project cannot be read: nobody is')
        state = dict(EMPTY, on=True)
    for key, people in state['open'].items():
        kind, _, area = key.partition(':')
        for user, one in people.items():
            found.setdefault((user, one['employee']), {DEPARTMENT: set(), PROJECT: set(), GROUP: set()})[kind].add(area)
    setattr(local, LOCAL, (bool(state['on']), found, state, lost))
    return getattr(local, LOCAL)


def damaged():
    """The record is gone or cannot be read: the chat then changes no room, until it is there again (`begin_again`)."""
    return _now()[3]


def opened(user, employee):
    """(departments, projects, groups) somebody was let into and still is; nothing while the rule is off."""
    mine = let_in().get((user, employee)) if employee and on() else None
    return (mine[DEPARTMENT], mine[PROJECT], mine[GROUP]) if mine and _here(user, employee) else (set(), set(), set())


# ---------- telling people ----------

def _quiet(by):
    """The one place that asks whether people hear of it (owner, 27 December 2026: not during implementation and migration). The answer is the
    common function's; while the branch that brings it is not joined, a missing one means "not quiet"."""
    from erpnext_drive_integrations.custom_hr import personal_window
    ask = getattr(personal_window, 'quiet', None)
    return bool(ask and ask(by))


def _tell(user, key, by):
    """Who was let in reads it in the app. No text is agreed for who was taken out. Such a notice wakes no phone, so nothing of it stands on a
    lock screen."""
    if not _quiet(by):
        kind, _, area = key.partition(':')
        ownership.tell([user], 'notice_area_let_in', mail=False, by=ownership.full_name(by), area=_place(kind, area))


def _rooms(users):
    """Their rooms follow at once, not only with the hourly run. The tasks need nothing: they ask at every call."""
    from erpnext_drive_integrations.chat_rooms import sync
    for user in users:
        sync.follow(user)


# ---------- letting in and taking out ----------

def _top(kind, area, people=()):
    """The signed top person of this area, or a refusal. Of an HR Head in a group the owner decides, also when there are two HR Heads. An
    administrator's try is a line of the record of administrators."""
    from erpnext_drive_integrations.custom_hr import access
    by_hr = _by_hr(kind)
    if kind in OWNERS and (not by_hr or people and all(_owner_asked(each) for each in people)):     # as a head is installed: by the owner, before the handover by the first administrator
        user = installed._actor()[0]
        if not on():
            refuse('area_not_on')
        return user if (area in WIDER if kind == LEVEL else frappe.db.exists('Project', area)) else refuse('not_found')
    user = ownership.signed()
    if not on():
        refuse('area_not_on')
    if kind not in ONLY or not area or not (area in _groups() if kind == GROUP else area in WIDER if kind == LEVEL else frappe.db.exists(
            DOCTYPES[PROJECT if by_hr else kind][0], area)):
        refuse('not_found')
    mine = _hr_head(user) if by_hr else (kind, area) in top_of(user)
    of_hr_heads = [_owner_asked(each) if by_hr else bool(installed.same_person(each, _hr_heads())) for each in people if kind == GROUP or by_hr]
    if any(of_hr_heads):
        if all(of_hr_heads) and access.is_owner(user):
            return user
        if mine:
            refuse('owner_only')
    elif mine:
        return user
    return _not_top(user, kind, area)


def _not_top(user, kind, area):
    from erpnext_drive_integrations.custom_hr import administrators
    code = ONLY[GROUP if _by_hr(kind) else kind]
    if owner_rules.among(user, administrators.holders()):
        from erpnext_drive_integrations.admin_record import service as record
        record.refused('other', code=code, call='team_tasks.areas')
    from erpnext_drive_integrations.custom_hr import presence
    presence.refuse(owner_rules.text(code, area=label(kind, area)), code, frappe.PermissionError)


def _put(state, key, user, by):
    """One person in; the caller has checked the area."""
    from erpnext_drive_integrations.team_tasks import service
    person = ownership._person(user)
    if installed.same_person(person, [by]):
        refuse('area_not_for_yourself')
    employee = _employee(person)
    if person not in service.assignable() or not _here(person, employee):
        refuse('person_inactive', frappe.ValidationError)
    kind, _, area = key.partition(':')
    if kind != GROUP and (kind, area) in top_of(person) or person in state['open'].get(key, {}):
        refuse('area_already')
    state['open'].setdefault(key, {})[person] = {'employee': employee, 'by': by, 'at': int(time.time())}
    _answered(state, key, person)
    _line(state, 'in', key, person, by)
    return person


def _answered(state, key, user):
    if state['asked'].get(key, {}).pop(user, None) and not state['asked'][key]:
        state['asked'].pop(key)
    if user in (state['before'] or {}) and user not in state['answered'].setdefault(key, []):
        state['answered'][key].append(user)


def _out(state, key, user, act, by=None):
    state['open'][key].pop(user)
    if not state['open'][key]:
        state['open'].pop(key)
    _line(state, act, key, user, by)


def _end(state):
    """Who left, is locked or is somebody else by now: out, without anybody asked, and not in again by coming back."""
    gone = [(key, user) for key, people in state['open'].items() for user, one in people.items() if not _here(user, one['employee'])]
    for key, user in gone:
        _out(state, key, user, 'over')
    for key, people in list(state['asked'].items()):
        for user in [user for user, employee in people.items() if not _here(user, employee)]:
            people.pop(user)
        if not people:
            state['asked'].pop(key)
    return sorted({user for _key_, user in gone})


def _waiting(state, key):
    """Who had access to this area through the old level, or was let into one that was merged into it, is not its top person and got no answer
    yet."""
    kind, _, area = key.partition(':')
    return [user for user, employee in sorted(state['asked'].get(key, {}).items())
            if user not in state['open'].get(key, {}) and _here(user, employee) and (kind, area) not in top_of(user)] + [user for user, had in sorted((state['before'] or {}).items())
            if (had['all'] or kind == PROJECT and area in had['projects']) and user not in state['answered'].get(key, ())
            and user not in state['asked'].get(key, {}) and not area.startswith(SITE)
            and user not in state['open'].get(key, {}) and _here(user, had['employee']) and (kind == GROUP or (kind, area) not in top_of(user))]


def without_top():
    """For the first owner's list at the handover: {'projects': [names], 'departments': [names]} of the open projects without a project
    manager and the departments without a head who could let somebody in now."""
    known, plans = heads() or {}, managers()
    headed = {area for user, mine in known.items() if _here(user, _employee(user)) for area in mine}
    led = {area for user, mine in plans.items() if _here(user, _employee(user)) and (_owner(user) or not _writes_rows(user)) for area in mine}
    projects = frappe.get_all('Project', filters={'status': 'Open'}, fields=['name', 'project_name'])
    departments = frappe.get_all('Department', filters={'is_group': 0, 'disabled': 0}, fields=['name', 'department_name'])
    return {'projects': sorted(row.get('project_name') or row['name'] for row in projects if row['name'] not in led),
            'departments': sorted(row.get('department_name') or row['name'] for row in departments if row['name'] not in headed)}


# ---------- the calls of the phone app ----------

@frappe.whitelist(methods=['GET'])
def areas_list():
    """For the head of a department, a project manager and the HR Head (the groups), for the HR Head also the new project managers (kind `manager`) and the wider levels of people without a department (kind `level`), and for
    the owner those two of administrators and HR people, and the groups with the HR Heads only, whose own entry the owner decides. `on`: the owner switched the rule on; until then `areas` is empty for everybody, as it is for everybody else later. Each: `kind` (department, project, group), `area`, `label`, `people` (`user`, `name`, `by`, `at`: seconds), `waiting` (`user`, `name`: had access through the old level, yes or no is
    asked), `placed`
    (`user`, `name`: somebody put them here by a record; it counts after a yes), `history` (`act`: in, off, no, over; `name`, `by`, `at`), newest first. `people`: whom one may let in (`owner_decides`: in a group only
    the owner). `rooms`, for the HR Head and the owner: chat rooms that a new department, project or site would open (`area`, `label`, `departments`,
    `projects`, `sites`, `mark`). Refusals: phone_only, server_only."""
    from erpnext_drive_integrations.team_tasks import service
    from erpnext_drive_integrations.custom_hr import access
    user = ownership.require_app()
    _seen(user)
    if not on():
        return {'code': 'done', 'on': False, 'areas': [], 'people': []}
    mine, state, hr = top_of(user), _read(), _hr_heads()
    owner, out, claims = access.is_owner(user), [], _claims()
    news = _room_news(state) if owner or _hr_head(user) else {}
    heads_of_hr = {u for u in service.assignable() if installed.same_person(u, hr)}
    if owner:
        mine += [(GROUP, area) for area in _groups()]
    asked, only = owner or not ownership.users() and installed.is_first(user, ownership.current()), {}
    shared, decides = _by_hr(MANAGER), _hr_head(user)       # shared: the owner sees administrators and HR, the HR Head the others
    for key in sorted(claims):
        kind, _, area = key.partition(':')
        if kind in OWNERS and (asked or shared and decides):
            who = {u for u in _unconfirmed(state, key, claims) if not shared or _owner_asked(u) == bool(asked)}
            if who:
                mine.append((kind, area))
                only.update({(kind, area): who} if shared else {})
    for kind, area in mine:
        key = _key(kind, area)
        inside = {u: one for u, one in state['open'].get(key, {}).items() if _here(u, one['employee'])}
        shown = heads_of_hr if owner and kind == GROUP else only.get((kind, area))   # the owner decides for the HR Heads, and sees only them
        out.append({
            'kind': kind, 'area': area, 'label': label(kind, area),
            'people': [{'user': u, 'name': ownership.full_name(u), 'by': ownership.full_name(one['by']), 'at': one['at']}
                       for u, one in sorted(inside.items()) if shown is None or u in shown],
            'waiting': [{'user': u, 'name': ownership.full_name(u)} for u in _waiting(state, key) if shown is None or u in shown],
            'placed': [{'user': u, 'name': ownership.full_name(u)} for u in _unconfirmed(state, key, claims) if shown is None or u in shown],
            'history': [{'act': ACTS[code], 'name': values['name'], 'by': values.get('by'), 'at': at} for at, code, values in reversed(_lines(state))
                        if values.get('area') == key and values.get('name') and code in ACTS and (shown is None or values.get('user') in shown)]})
    people = [{'user': u, 'name': p['label'], 'owner_decides': u in heads_of_hr} for u, p in sorted(service.assignable().items()) if u != user] if mine else []
    named = lambda doctype, field, names: [frappe.db.get_value(doctype, name, field) or name for name in names]  # noqa: E731
    return {'code': 'done', 'on': True, 'areas': out, 'people': people, 'rooms': [
        {'area': alias, 'label': one['name'], 'mark': one['mark'], 'departments': named('Department', 'department_name', one['departments']),
         'projects': named('Project', 'project_name', one['projects']), 'sites': named('Field Site', 'site_name', one['sites'])}
        for alias, one in sorted(news.items())]}


def _once(method, request_id, action, **content):
    return request_log.once(method, request_id, action, content=content)


@frappe.whitelist(methods=['POST'])
def area_let_in(kind, area, user, request_id=None):
    """Let somebody look into my department or project; signed. Refusals: those of every signed decision, area_not_on, not_found, person_inactive,
    area_head_only, area_manager_only, area_hr_head_only, owner_only (an HR Head's own entry into a group), area_not_for_yourself,
    area_already, request_too_old, server_only."""
    def act():
        if kind in OWNERS or str(area).startswith(SITE):   # nobody is let into these: `area_answer` confirms who is there
            refuse('not_found')
        by, state, key = _top(kind, area, [str(user)]), _read(), _key(kind, area)
        _end(state)
        person = _put(state, key, user, by)
        _save(state)
        ownership.record(f'{person} let into {_logged(key)}')
        _tell(person, key, by)
        _rooms([person])
        return {'code': 'done'}
    return _once('area_let_in', request_id, act, kind=kind, area=area, user=user)


@frappe.whitelist(methods=['POST'])
def area_take_back(kind, area, user, request_id=None):
    """Take somebody out again; signed, by whoever is the top person now. Refusals: those of every signed decision, area_not_on, not_found, the three
    area_..._only, owner_only, area_not_in, request_too_old, server_only."""
    def act():
        if kind in OWNERS:
            refuse('not_found')
        by, state, key = _top(kind, area, [str(user)]), _read(), _key(kind, area)
        if str(user) not in state['open'].get(key, {}):
            refuse('area_not_in')
        _out(state, key, str(user), 'off', by)
        _end(state)
        _save(state)
        ownership.record(f'{user} no longer let into {_logged(key)}')
        _rooms([str(user)])
        return {'code': 'done'}
    return _once('area_take_back', request_id, act, kind=kind, area=area, user=user)


def _names(value):
    try:
        value = json.loads(value) if isinstance(value, str) and value.strip() else value or []
    except ValueError:
        value = None
    if not isinstance(value, list) or len(value) > MOST or not all(isinstance(one, str) for one in value):
        refuse('not_found')
    return list(dict.fromkeys(value))


@frappe.whitelist(methods=['POST'])
def area_answer(kind, area, yes=None, no=None, of='waiting', request_id=None):
    """The list `waiting` of one area, or with `of` = `placed` that one, with one fingerprint: `yes` and `no` are lists of accounts from it; who is in
    neither waits on. `manager` and `level`: only `placed`, by the HR Head (else area_hr_head_only); of administrators and HR people
    by the owner (before the handover the first administrator; else owner_only), and of everybody while there is no HR Head.
    All or nothing. Refusals: as area_let_in; request_too_old also when a name no longer waits: read the list again."""
    def act():
        good, bad = _names(yes), _names(no)
        by, state, key = _top(kind, area, good + bad), _read(), _key(kind, area)
        if of == 'placed':
            return _confirm(state, key, good, bad, by)
        if of != 'waiting':
            refuse('not_found')
        if not (good or bad) or set(good) & set(bad) or not set(good + bad) <= set(_waiting(state, key)):
            refuse('request_too_old')
        for person in good:
            _put(state, key, person, by)
        for person in bad:
            _answered(state, key, person)
            _line(state, 'no', key, person, by)
        _save(state)
        ownership.record(f'{_logged(key)}: {len(good)} let in, {len(bad)} not, of the first list')
        for person in good:
            _tell(person, key, by)
        _rooms(good)
        return {'code': 'done'}
    return _once('area_answer', request_id, act, kind=kind, area=area, yes=yes, no=no, of=of)


def _confirm(state, key, good, bad, by):
    """An own place that somebody wrote into the records counts from now on, or it does not."""
    waiting = _unconfirmed(state, key, _claims())
    if not (good or bad) or set(good) & set(bad) or not set(good + bad) <= set(waiting):
        refuse('request_too_old')
    for person in good + bad:
        if installed.same_person(person, [by]):
            refuse('area_not_for_yourself')
        yes = person in good
        state['places' if yes else 'refused'].setdefault(key, {})[person] = waiting[person]
        if yes:
            state['refused'].get(key, {}).pop(person, None)
        _line(state, 'own' if yes else 'not', key, person, by)
    _save(state)
    ownership.record(f'{_logged(key)}: {len(good)} confirmed, {len(bad)} not, of those the records name')
    _rooms(good)
    return {'code': 'done'}


@frappe.whitelist(methods=['POST'])
def area_room(area, mark, request_id=None):
    """A chat room (`rooms` of areas_list) belongs from now on to what the records say. Signed, by the HR Head or the owner. `mark`: what they saw.
    Refusals: those of every signed decision, area_not_on, area_hr_head_only, owner_only (it would let the HR Head in, by any account of theirs),
    request_too_old, server_only."""
    def act():
        from erpnext_drive_integrations.custom_hr import access
        user = ownership.signed()
        if not on():
            refuse('area_not_on')
        if not (_hr_head(user) or access.is_owner(user)):
            _not_top(user, GROUP, area)
        state = _read()
        one = _room_news(state).get(area)
        if not one or one.pop('mark') != mark:
            refuse('request_too_old')
        if not access.is_owner(user) and _would_enter(user, area, one, state):
            refuse('owner_only')
        state['rooms'][area] = one
        state['lines'].append([int(time.time()), 'line_area_room', {'by': ownership.full_name(user), 'group': one['name'], 'area': _key(GROUP, area),
                                                                    'user': '', 'role': 'owner' if access.is_owner(user) else 'hr_head'}])
        _save(state)
        ownership.record('A chat room belongs to what the records say now')
        _sync()
        return {'code': 'done'}
    return _once('area_room', request_id, act, area=area, mark=mark)


def _would_enter(user, area, one, state):
    """Whether this change of a room would let this person in, by any account: by whatever the records say of them, confirmed or not, or by what
    a top person let them into."""
    sites = {site['name']: site.get('project') for site in frappe.get_all('Field Site', fields=['name', 'project'])}
    known, mine, was = heads() or {}, {}, state['rooms'][area]

    def has(account, part, value):
        if account and value:
            mine.setdefault(account, {each: set() for each in PARTS})[part].add(value)
    for row in frappe.get_all('Employee', filters={'status': 'Active'}, fields=['user_id', 'department']):
        has(row.get('user_id'), 'departments', row.get('department'))
    for row in _rows():
        has(row['parent'], 'departments', row.get('department'))
        has(row['parent'], 'projects', row.get('project'))
    for key, people in state['open'].items():
        kind, _, let_into = key.partition(':')
        for account in people if kind in DOCTYPES else ():
            has(account, kind + 's', let_into)
    for account, departments in known.items():
        for department in departments:
            has(account, 'departments', department)
    for row in frappe.get_all('Field Site Member', filters={'parenttype': 'Field Site', 'enabled': 1}, fields=['parent', 'user', 'department']):
        has(row.get('user'), 'sites', row['parent'])
        has(row.get('user'), 'projects', sites.get(row['parent']))
        has(row.get('user'), 'departments', row.get('department'))
    opened_now = was['group'] and not one['group']
    new = {part: set(one[part]) - (set() if opened_now else set(was[part])) for part in PARTS}
    return any(any(new[part] & places[part] for part in PARTS) and installed.same_person(account, [user]) for account, places in mine.items())


# ---------- by itself ----------

def tidy():
    """Every hour, and when an account, an employee record or a lock changed."""
    state = read()
    if state is ownership.UNREADABLE:
        return
    gone, more = _end(state), _keep_rooms(state)
    if state['on']:
        more = _tidy_places(state) or more
    if more and not gone:
        with contextlib.suppress(Changed):
            _keep(state)
    if gone:
        with contextlib.suppress(Changed):   # the next hour does it; who is gone is out already (`opened`)
            _keep(state)
            _rooms(gone)


def person_changed(doc, method=None):
    """User, Employee and Presence Incident, on_update. It never stops the save."""
    try:
        touched = {doc.name, doc.get('user_id'), doc.get('user')} - {None}
        if on() and doc.doctype == 'Employee' or any(touched & set(pair) for pair in let_in()):
            if doc.doctype == 'Presence Incident':   # the answer of a moment ago is kept for some minutes
                from erpnext_drive_integrations.custom_hr import presence
                presence.forget_suspended(doc.get('user'))
            tidy()
    except Exception:  # noqa: BLE001
        frappe.log_error(title='Who was let into a department or project was not looked at after a change')


def locked(user):
    """The hook `person_locked`: an administrator blocked or paused this person. The key is suspended at the sign-in service then, which no
    record here says, so it ends now and not by `_here`."""
    for _try in range(3):
        state = read()
        inside = [] if state is ownership.UNREADABLE else [key for key, people in state['open'].items() if user in people]
        for key in inside:
            _out(state, key, user, 'over')
        try:
            if inside:
                _keep(state)
                _rooms([user])
            return
        except Changed:
            continue
    raise Changed()


def account_gone(doc, method=None, old=None, *_more):
    """User after_delete and after_rename: a new account of the same name was never let in."""
    name, state = old or doc.name, read()
    if state is ownership.UNREADABLE:
        return
    inside = [key for key, people in state['open'].items() if name in people]
    for key in inside:
        _out(state, key, name, 'over')
    for part in ('places', 'refused', 'asked'):
        for people in state[part].values():
            inside += [name] if people.pop(name, None) else []
    if (state['before'] or {}).pop(name, None) or inside:
        _save(state)


def _kind(doc):
    return DEPARTMENT if doc.doctype == 'Department' else PROJECT


def area_gone(doc, method=None):
    """Department and Project after_delete: a new one of the same name begins empty."""
    _move(_kind(doc), doc.name, None)


def area_renamed(doc, method=None, old=None, new=None, merge=False):
    """Department and Project after_rename: who was let in goes along, but not into another area it is merged with."""
    if old and new:
        _move(_kind(doc), old, None if merge else new, into=new if merge else None)


def _move(kind, old, new, into=None):
    state = read()
    if state is ownership.UNREADABLE:
        return
    was, now, before = _key(kind, old), _key(kind, new), json.dumps(state)
    if new is None:
        for user, one in list(state['open'].get(was, {}).items()):
            _out(state, was, user, 'over')
            if into:    # the top person of the area it became part of is asked
                state['asked'].setdefault(_key(kind, into), {})[user] = one['employee']
        for key in (was, *([_key(MANAGER, old)] if kind == PROJECT else [])):
            for part in ('answered', 'places', 'refused', 'asked'):
                state[part].pop(key, None)
    else:
        for part in ('open', 'answered', 'places', 'refused', 'asked'):
            for before_, after in ((was, now), (_key(MANAGER, old), _key(MANAGER, new)))[:2 if kind == PROJECT else 1]:
                if before_ in state[part]:
                    state[part][after] = state[part].pop(before_)
        for one in state['rooms'].values():
            one[kind + 's'] = sorted(new if each == old else each for each in one[kind + 's'])
        for _at, _code, values in _lines(state):
            if values.get('area') == was:
                values['area'] = now
    if kind == PROJECT:
        for had in (state['before'] or {}).values():
            had['projects'] = [new if one == old else one for one in had['projects'] if new or one != old]
    if json.dumps(state) != before:
        _save(state)


# ---------- the owner's switch ----------

def _seen(user):
    """This person's phone app asks for the list, so it has the screen."""
    with _registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS team_areas_seen (site TEXT NOT NULL, user TEXT NOT NULL, PRIMARY KEY(site, user))')
        db.execute('INSERT OR IGNORE INTO team_areas_seen (site, user) VALUES (?, ?)', (frappe.local.site, user))


def why_not_on(user):
    """Why the owner may not switch it on yet, as a code, or None. An app without the screen never asks for the list, and without the screen
    nobody could be let in: the owner's own phone must have it."""
    with _registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS team_areas_seen (site TEXT NOT NULL, user TEXT NOT NULL, PRIMARY KEY(site, user))')
        seen = db.execute('SELECT 1 FROM team_areas_seen WHERE site=? AND user=?', (frappe.local.site, user)).fetchone()
    return None if seen else 'area_no_screen'


def switched(value):
    """The owner saved the setting (Phone App Settings, which takes it from nobody else). On: today is the first day. Nobody who had access through
    the old level is let in; the top persons are asked. Who was let in before stays let in."""
    state, now = _read(), value == 'yes'
    if state['on'] == now:
        return
    state['on'] = now
    if now:
        state['before'], state['answered'], state['refused'] = _old_level(), {}, {}
        _end(state)
        _begin(state)
    by = frappe.session.user
    state['lines'].append([int(time.time()), 'line_area_switch_on' if now else 'line_area_switch_off',
                           {'by': ownership.full_name(by), 'role': 'owner'}])
    _save(state)
    ownership.record('Only the top person of an area lets people in: ' + ('on' if now else 'off'))
    _sync()


def _sync():
    from erpnext_drive_integrations.chat_rooms import sync
    if sync.settings():
        frappe.enqueue('erpnext_drive_integrations.chat_rooms.sync.sync_all', queue='short', enqueue_after_commit=True)


def _begin(state):
    """The own places of today count, so nobody loses theirs. Not those of administrators and HR, by any account: they may have written them
    themselves the day before, so the top person is asked (for a project manager, and a
    wider level without a department, the owner is). The owner's own count."""
    state['places'], claims = {}, _claims()
    writers = {user for user in {user for people in claims.values() for user in people} if _writes_rows(user) and not _owner(user)}
    for key, people in claims.items():
        kept = {user: claim for user, claim in people.items() if user not in writers}
        if kept:
            state['places'][key] = kept
    _keep_rooms(state)


def begin_again():
    """On the server only (docs/sop/team-tasks.md, 8), after the record was lost, damaged, or is missing in a restored copy: the rule is on, the own
    places of the records count, nobody is let in, and the top persons are asked about the old level again. A line of the Monday report."""
    if not ownership.console():
        refuse('server_only')
    if read() is not ownership.UNREADABLE:
        raise ValueError('The record can be read: nothing was changed.')
    with _registry() as db:
        db.execute('DELETE FROM team_areas WHERE site=?', (frappe.local.site,))
    state = dict(json.loads(json.dumps(EMPTY)), on=True, before=_old_level())
    _begin(state)
    state['lines'].append([int(time.time()), 'line_area_afresh', {}])
    _save(state)
    return {'before': len(state['before']), 'places': sum(map(len, state['places'].values()))}


# ---------- what administrators and HR change ----------

def record_changed(doc, method=None):
    """on_update of Employee, Team Task Level, Team Task Scope, Field Site and Department: a line of the Monday report when an administrator or HR
    changed what a place or a room comes from. It never stops the save."""
    try:
        if not on():
            return
        user = frappe.session.user
        roles = {owner_rules.ADMIN_ROLE: 'administrator', installed.HR_ROLE: 'hr_head'}
        role = next((word for name, word in roles.items() if installed.same_person(user, installed.holders(name))), None)
        what = _what_changed(doc) if role else []
        if what:
            _change(lambda state: _changed_lines(state, user, role, what))
    except Exception:  # noqa: BLE001
        frappe.log_error(title='A change of who belongs where is missing in the Monday report')


def _what_changed(doc):
    """[(whose or what, which part, before, after)]."""
    before = doc.get_doc_before_save()
    old = (lambda field: before.get(field) if before else None)
    if doc.doctype == 'Employee':
        name, parts = doc.get('employee_name') or doc.name, ('department', 'designation', 'user_id', 'reports_to')
    elif doc.doctype == 'Team Task Level':
        name, parts = doc.get('designation') or doc.name, ('level',)
    elif doc.doctype == 'Department':
        name, parts = doc.get('department_name') or doc.name, ('department_name',)
    elif doc.doctype == 'Field Site':
        name, parts = doc.get('site_name') or doc.name, ('site_name', 'project')
    else:
        name, parts = ownership.full_name(doc.get('user') or doc.name), ()
    found = [(name, part.replace('_id', '').replace('_', ' '), old(part), doc.get(part)) for part in parts if (old(part) or None) != (doc.get(part) or None)]
    def rows(each):
        if not each:
            return set()
        if doc.doctype == 'Field Site':
            return {' '.join(str(v) for v in (ownership.full_name(r.get('user')), r.get('team_role'), r.get('department')) if v)
                    for r in each.get('members') or [] if r.get('enabled')}
        return {str(r.get(part)) for table in doc.meta.get_table_fields() for r in each.get(table.fieldname) or [] for part in ('project', 'department') if r.get(part)}
    if doc.doctype in ('Field Site', 'Team Task Scope'):
        was, now = rows(before), rows(doc)
        if was != now:
            found.append((name, 'people' if doc.doctype == 'Field Site' else 'projects', ', '.join(sorted(was - now)), ', '.join(sorted(now - was))))
    return found


def _changed_lines(state, user, role, what):
    now = int(time.time())
    today = [one for one in _lines(state) if one[1] in ('line_area_changed', 'line_area_changed_more') and one[2].get('user') == user and one[0] > now - 86400]
    for name, part, before, after in what:
        if len(today) < CHANGES_A_DAY:
            line = [now, 'line_area_changed', {'by': ownership.full_name(user), 'role': role, 'user': user, 'name': str(name)[:80], 'part': part,
                                               'before': str(before or 'nothing')[:160], 'after': str(after or 'nothing')[:160]}]
            state['lines'].append(line)
            today.append(line)
            continue
        more = next((one for one in today if one[1] == 'line_area_changed_more'), None)
        if more is None:
            more = [now, 'line_area_changed_more', {'by': ownership.full_name(user), 'role': role, 'user': user, 'count': 0}]
            state['lines'].append(more)
            today.append(more)
        more[2]['count'] += 1
    return True


def _old_level():
    """Who sees areas through the old level: {account: {employee, all, projects}}."""
    levels, rows, found = _levels(), _rows(), {}
    for person in _staff():
        user, level = person.get('user_id'), levels.get(person.get('designation'))
        given = sorted({row['project'] for row in rows if row['parent'] == user and row.get('project')})
        if user and (level == rules.TOP or level == rules.HEAD and given):   # a head with a project's row saw that project
            found[user] = {'employee': person['name'], 'all': level == rules.TOP, 'projects': given}
    return found


# ---------- the owner's Monday report ----------

def report_lines(first, until):
    """The hook `admin_record_told`: [seconds, code, values] between two moments (aware datetimes). The sentences are those of
    admin_record/rules.py. Unreadable is said, never an empty week."""
    state = read()
    if state is ownership.UNREADABLE:
        raise ValueError('who was let into an area cannot be read')
    return [[at, code, {key: value for key, value in values.items() if key not in ('area', 'user')}]
            for at, code, values in _lines(state) if first.timestamp() <= at < until.timestamp()] + (
        [] if len(_lines(state)) == len(state['lines']) else [[int(first.timestamp()), 'line_area_damaged', {}]])
