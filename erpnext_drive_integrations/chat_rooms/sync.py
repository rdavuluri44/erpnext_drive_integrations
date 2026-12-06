"""Keep the chat rooms in step with the sites (P73): the Frappe side of `rules.py` and `matrix.py`.

Runs after a Field Site or a person's chat name changes (in the background, after the change is saved) and once
an hour for everything, so a missed run heals itself. It does nothing on a site without the private setting
`chat_rooms` = {"url": the chat server inside the private network, "server_name": its name, "token": the bot's
token}. A problem with the chat server never stops a save in the business system; it is logged without any
credential and tried again at the next run.
"""
import frappe

from erpnext_drive_integrations.chat_rooms import rules
from erpnext_drive_integrations.chat_rooms.matrix import Bot, ChatError

CHAT_NAME_FIELD = 'custom_chat_name'
REMOVED_REASON = 'No longer assigned'


def settings():
    conf = frappe.conf.get('chat_rooms') or {}
    return conf if conf.get('url') and conf.get('server_name') and conf.get('token') else None


def bot():
    conf = settings()
    return Bot(conf['url'], conf['server_name'], conf['token']) if conf else None


def install():
    """The person's chat name on their User record: set by an administrator until the sign-up service does it
    (P82). It is made once (`firstname.initial`) and not changed afterwards."""
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    create_custom_fields({'User': [dict(
        fieldname=CHAT_NAME_FIELD, label='Chat name', fieldtype='Data', insert_after='username', unique=1,
        no_copy=1, description='firstname.initial, as held by the sign-in service. Never changed once used.')]},
        update=True)


def validate_user(doc, method=None):
    name = (doc.get(CHAT_NAME_FIELD) or '').strip() or None
    doc.set(CHAT_NAME_FIELD, name)
    if name and not rules.valid_chat_name(name):
        frappe.throw('A chat name is firstname.initial, with an optional number: asha.d, asha.d2')
    before = doc.get_doc_before_save() if hasattr(doc, 'get_doc_before_save') else None
    if before and before.get(CHAT_NAME_FIELD) and before.get(CHAT_NAME_FIELD) != name:
        frappe.throw('A chat name is not changed once it is set: the chat address cannot be renamed.')


def collect():
    """Every site with its member rows, and every enabled person's chat name."""
    people = frappe.get_all('User', filters={'enabled': 1, CHAT_NAME_FIELD: ['is', 'set']},
                            fields=['name', 'full_name', CHAT_NAME_FIELD])
    chat_names = {p['name']: p[CHAT_NAME_FIELD] for p in people}
    labels = {p['name']: p['full_name'] for p in people}
    sites = []
    for site in frappe.get_all('Field Site', fields=['name', 'site_name', 'enabled', 'project']):
        rows = frappe.get_all('Field Site Member', filters={'parent': site['name'], 'parenttype': 'Field Site'},
                              fields=['user', 'team_role', 'enabled', 'verifier', 'department'])
        sites.append({'name': site['name'], 'label': site['site_name'], 'enabled': bool(site['enabled']),
                      'project': site.get('project'),
                      'members': [dict(row, enabled=bool(row['enabled'])) for row in rows], 'labels': labels,
                      'workers': team_workers(site['name'])})
    return sites, chat_names


def team_workers(site):
    """The approved teams' active workers at this site who have a login (P159): who leads their team and their
    department, for the team and department rooms."""
    out = []
    for row in frappe.get_all('Field Worker Assignment', filters={'site': site}, fields=['employee', 'supervisor']):
        worker = frappe.db.get_value('Employee', row['employee'], ['user_id', 'department', 'status'], as_dict=True)
        if worker and worker.get('status') == 'Active' and worker.get('user_id'):
            out.append({'user': worker['user_id'], 'supervisor': row['supervisor'],
                        'department': worker.get('department')})
    return out


def assignment_changed(doc, method=None):
    """An approved team (a new or changed assignment, or one ended because the worker left): the site's rooms
    follow it (P159)."""
    if settings() and doc.get('site'):
        frappe.enqueue('erpnext_drive_integrations.chat_rooms.sync.sync_site', queue='short', site=doc.site,
                       enqueue_after_commit=True)


def apply(chat, wanted):
    """Make each wanted room real. Returns counts; one room's failure does not stop the others."""
    done = {'created': 0, 'invited': 0, 'removed': 0, 'renamed': 0, 'calls_allowed': 0, 'failed': 0,
            'not_signed_in_yet': 0}
    known, waiting = {}, set()

    def has_account(name):
        """A chat account is made at a person's first sign-in. Until then they are not invited: an invitation
        is accepted automatically only at the moment it is made, so an early one would stay pending."""
        if name not in known:
            known[name] = chat.exists(rules.user_id(name, chat.server))
        if not known[name]:
            waiting.add(name)
        return known[name]

    for alias, room in sorted(wanted.items()):
        try:
            members = [name for name in room['members'] if has_account(name)]
            room_id = chat.room_id(alias)
            if not room_id:
                if members:
                    chat.create_room(alias, room['name'], room['topic'], room['levels'],
                                     [rules.user_id(name, chat.server) for name in members])
                    done['created'] += 1
                    done['invited'] += len(members)
                continue
            states = chat.states(room_id)
            invite, remove = rules.membership_changes(members, sorted(states), chat.user_id)
            # Someone still only invited although their account exists: make the invitation again, so it is accepted.
            again = [person for person, state in sorted(states.items()) if state == 'invite' and person not in remove]
            for person in remove + again:
                chat.remove(room_id, person, REMOVED_REASON)
            for person in invite + again:
                chat.invite(room_id, person)
            done['invited'] += len(invite) + len(again)
            done['removed'] += len(remove)
            if chat.name(room_id) != room['name']:
                chat.rename(room_id, room['name'])
                done['renamed'] += 1
            if (room['levels'].get('events') or {}).get(rules.CALL_MEMBER) == 0 and chat.allow_calls(room_id, rules.CALL_MEMBER):
                done['calls_allowed'] += 1
        except (ChatError, rules.RuleError) as error:
            done['failed'] += 1
            frappe.log_error(title='Chat room not updated', message='%s: %s' % (alias, error))
    done['not_signed_in_yet'] = len(waiting)
    return done


def apply_spaces(chat, spaces, members=None):
    """Make each space and its rooms real, list each room in its space, and, given `members` ({alias: chat names},
    from `rules.space_members`), put people in and take out those no longer wanted. Returns counts; one failure does
    not stop the others."""
    done = {'spaces_created': 0, 'rooms_created': 0, 'linked': 0, 'renamed': 0, 'invited': 0, 'removed': 0,
            'calls_allowed': 0, 'failed': 0, 'not_signed_in_yet': 0}
    known, waiting = {}, set()

    def has_account(name):
        if name not in known:
            known[name] = chat.exists(rules.user_id(name, chat.server))
        if not known[name]:
            waiting.add(name)
        return known[name]

    def named(room_id, name):
        if chat.name(room_id) != name:
            chat.rename(room_id, name)
            done['renamed'] += 1

    def people(room_id, alias):
        if members is None:
            return
        wanted = [name for name in members.get(alias, []) if has_account(name)]
        states = chat.states(room_id)
        invite, remove = rules.membership_changes(wanted, sorted(states), chat.user_id)
        again = [person for person, state in sorted(states.items()) if state == 'invite' and person not in remove]
        for person in remove + again:
            chat.remove(room_id, person, REMOVED_REASON)
        for person in invite + again:
            chat.invite(room_id, person)
        done['invited'] += len(invite) + len(again)
        done['removed'] += len(remove)

    for space in spaces:
        try:
            space_id = chat.room_id(space['alias'])
            if space_id:
                named(space_id, space['name'])
            else:
                space_id = chat.create_space(space['alias'], space['name'], rules.SPACE_TOPIC, rules.MEMBER_LEVELS)
                done['spaces_created'] += 1
            listed = chat.children(space_id)
            # People join the space first: its rooms admit only its members.
            people(space_id, space['alias'])
        except (ChatError, rules.RuleError) as error:
            done['failed'] += 1
            frappe.log_error(title='Chat space not updated', message='%s: %s' % (space['alias'], error))
            continue
        for room in space['rooms']:
            try:
                room_id = chat.room_id(room['alias'])
                if room_id:
                    named(room_id, room['name'])
                    # P140: a room made before calls existed lets its members take part in calls.
                    if chat.allow_calls(room_id, rules.CALL_MEMBER):
                        done['calls_allowed'] += 1
                else:
                    room_id = chat.create_child(room['alias'], room['name'], rules.department_topic(space['name']),
                                                rules.MEMBER_LEVELS, space_id)
                    done['rooms_created'] += 1
                if room_id not in listed:
                    chat.add_child(space_id, room_id)
                    done['linked'] += 1
                people(room_id, room['alias'])
            except (ChatError, rules.RuleError) as error:
                done['failed'] += 1
                frappe.log_error(title='Chat room not updated', message='%s: %s' % (room['alias'], error))
    done['not_signed_in_yet'] = len(waiting)
    return done


def collect_people(chat_names):
    """Each person with a chat name: their level (P121's designation levels, where that module is installed;
    otherwise everyone is a team member), the projects and departments given to them, and their own department."""
    level_of = {}
    try:
        from erpnext_drive_integrations.team_tasks import rules as levels
        if frappe.db.exists('DocType', 'Team Task Level'):
            level_of = {row['designation']: levels.level_of(row['level'])
                        for row in frappe.get_all('Team Task Level', fields=['designation', 'level'])}
        scopes = frappe.get_all('Team Task Scope Item', filters={'parenttype': 'Team Task Scope'},
                                fields=['parent', 'project', 'department']) if level_of else []
    except ImportError:
        scopes = []
    employees = {row['user_id']: row for row in frappe.get_all(
        'Employee', filters={'status': 'Active', 'user_id': ['is', 'set']},
        fields=['user_id', 'designation', 'department'])}
    people = []
    for user, chat_name in sorted(chat_names.items()):
        employee = employees.get(user) or {}
        level = level_of.get(employee.get('designation'), rules.MEMBER)
        if user == 'Administrator':
            level = rules.TOP
        mine = [row for row in scopes if row['parent'] == user]
        departments = {row['department'] for row in mine if row.get('department')}
        if level == rules.HEAD and not departments and employee.get('department'):
            departments = {employee['department']}
        people.append({'user': user, 'chat_name': chat_name, 'level': level,
                       'projects': {row['project'] for row in mine if row.get('project')},
                       'departments': departments, 'department': employee.get('department')})
    return people


def sync_spaces():
    """The spaces of the private site setting `chat_spaces`, and who belongs in them (owner, 29 November 2026)."""
    chat = bot()
    layout = frappe.conf.get('chat_spaces')
    if not chat or not layout:
        return None
    try:
        spaces = rules.wanted_spaces(layout)
    except rules.RuleError as error:
        frappe.log_error(title='Chat spaces not updated', message=str(error))
        return {'failed': 1}
    sites, chat_names = collect()
    departments = [{'name': row['name'], 'label': row.get('department_name')}
                   for row in frappe.get_all('Department', fields=['name', 'department_name'])]
    members = rules.space_members(spaces, collect_people(chat_names), sites, departments)
    return apply_spaces(chat, spaces, members)


def sync_all():
    chat = bot()
    if not chat:
        return None
    sites, chat_names = collect()
    result = apply(chat, rules.wanted_rooms(sites, chat_names))
    result['without_chat_name'] = len(rules.missing_people(sites, chat_names))
    result['spaces'] = sync_spaces()
    return result


def sync_site(site):
    """Only the rooms of one site, right after it changed."""
    chat = bot()
    if not chat:
        return None
    sites, chat_names = collect()
    mine = [s for s in sites if s['name'] == site]
    if not mine:
        return None
    members = {m['user'] for m in mine[0]['members']} | {w['user'] for w in mine[0].get('workers') or []}
    return apply(chat, rules.wanted_rooms(mine, {u: n for u, n in chat_names.items() if u in members}))


def site_changed(doc, method=None):
    if settings():
        frappe.enqueue('erpnext_drive_integrations.chat_rooms.sync.sync_site', queue='short', site=doc.name,
                       enqueue_after_commit=True)


def user_changed(doc, method=None):
    if settings() and (doc.has_value_changed(CHAT_NAME_FIELD) or doc.has_value_changed('enabled')):
        frappe.enqueue('erpnext_drive_integrations.chat_rooms.sync.sync_all', queue='short',
                       enqueue_after_commit=True)

