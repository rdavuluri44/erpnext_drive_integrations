"""The Desk's Inbox and the phone's Inbox tab (P121, step 2): the calls, and the part that reads records.

* `home` (GET): the whole Inbox for the Desk's home page: cards, "Needs my decision", "My work" (with the team
  view for supervisors and above), "For my information" and the dashboards. One call, so the page draws at once.
* `items` (GET): the phone's Inbox tab: decisions and notices, without any task. The phone's Tasks tab asks
  `team_tasks.api.mine` and `team_tasks.api.board`; its Cockpit asks for the dashboards when they exist.
* `read` (POST): notices the person has read; they clear from the Inbox.

Every call answers for the signed-in person only, and shows only what that person may open: approvals through
Frappe's own permission condition on Workflow Action, the notification service's records only for the person and
only while the person may still read the thing, system alerts only to those who may read them (administrators).
What goes where is decided in `inbox_rules.py`.
"""
import datetime
import json

import frappe

from erpnext_drive_integrations.notifications import rules as notice_rules
from erpnext_drive_integrations.team_tasks import inbox_rules, offline_copy, rules, service
from erpnext_drive_integrations.team_tasks.api import _me, _out

RECORD = 'Notification Record'      # the notification service (P108), when installed
ALERT = 'System Alert'              # the admin alert inbox (P72), when installed
LOG = 'Notification Log'            # Frappe's own notifications
ENTRY = notice_rules.ATTENDANCE
DAY_CANCELLED = notice_rules.DAY_CANCELLED
READ_FIELD = 'read_at'              # on Notification Record, once the notification service has it


def _exists(doctype):
    try:
        return bool(frappe.db.exists('DocType', doctype))
    except Exception:
        return False


def _has_field(doctype, field):
    try:
        return bool(frappe.get_meta(doctype).has_field(field))
    except Exception:
        return False


def _may_read(doctype, name):
    try:
        return bool(frappe.has_permission(doctype, 'read', name))
    except Exception:
        return False


def _title(doctype, name):
    """The thing's title as its form shows it, or its ID."""
    try:
        field = frappe.get_meta(doctype).get_title_field()
        if field and field != 'name':
            value = frappe.db.get_value(doctype, name, field)
            if value:
                return str(value)
    except Exception:
        pass
    return str(name)


def path(doctype, name):
    """Where the thing opens inside the Desk."""
    from urllib.parse import quote
    return '/desk/' + str(doctype).lower().replace(' ', '-') + '/' + quote(str(name), safe='')


def approvals(user):
    """Open approvals the person may act on (Frappe applies its own condition on Workflow Action)."""
    rows = frappe.get_list('Workflow Action', filters={'status': 'Open'},
                           fields=['reference_doctype', 'reference_name', 'workflow_state', 'creation'],
                           order_by='creation asc', limit_page_length=inbox_rules.MAX_ITEMS)
    return [{'doctype': r.get('reference_doctype'), 'name': r.get('reference_name'), 'state': r.get('workflow_state'),
             'since': r.get('creation')} for r in rows]


def waiting_records(user):
    if not _exists(RECORD):
        return []
    rows = frappe.get_all(RECORD, filters={'user': user, 'kind': 'decide', 'open_key': ['is', 'set']},
                          fields=['reference_doctype', 'reference_name', 'reason', 'state', 'site', 'waiting_since',
                                  'deadline'], order_by='waiting_since asc', limit=inbox_rules.MAX_ITEMS)
    return [{'doctype': r.get('reference_doctype'), 'name': r.get('reference_name'), 'reason': r.get('reason'),
             'state': r.get('state'), 'site': r.get('site'), 'since': r.get('waiting_since'),
             'deadline': r.get('deadline')} for r in rows]


def alerts(user):
    if not _exists(ALERT) or not frappe.has_permission(ALERT, 'read'):
        return []
    rows = frappe.get_list(ALERT, filters={'status': 'Open'},
                           fields=['name', 'title', 'severity', 'link', 'last_seen', 'source'],
                           order_by='last_seen desc', limit_page_length=inbox_rules.MAX_ITEMS)
    return [{'name': r.get('name'), 'title': r.get('title'), 'severity': r.get('severity'), 'link': r.get('link'),
             'source': r.get('source'), 'since': r.get('last_seen')} for r in rows]


def notification_logs(user, since):
    rows = frappe.get_all(LOG, filters={'for_user': user, 'creation': ['>=', str(since)]},
                          fields=['name', 'subject', 'document_type', 'document_name', 'read', 'creation'],
                          order_by='creation desc', limit=inbox_rules.MAX_ITEMS)
    return [{'name': r.get('name'), 'subject': _plain(r.get('subject')), 'doctype': r.get('document_type'),
             'docname': r.get('document_name'), 'read': bool(r.get('read')), 'at': r.get('creation')} for r in rows]


def inform_records(user, since):
    if not _exists(RECORD):
        return []
    with_read = _has_field(RECORD, READ_FIELD)
    with_subject = _has_field(RECORD, 'subject')
    fields = ['name', 'reference_doctype', 'reference_name', 'reason', 'state', 'site', 'waiting_since']
    fields += ([READ_FIELD] if with_read else []) + (['subject'] if with_subject else [])
    rows = frappe.get_all(RECORD, filters={'user': user, 'kind': 'inform', 'waiting_since': ['>=', str(since)]},
                          fields=fields, order_by='waiting_since desc',
                          limit=inbox_rules.MAX_ITEMS)
    return [{'record': r.get('name'), 'doctype': r.get('reference_doctype'), 'name': r.get('reference_name'),
             'reason': r.get('reason'), 'state': r.get('state'), 'site': r.get('site'), 'at': r.get('waiting_since'),
             'read': bool(r.get(READ_FIELD)) if with_read else False,
             'subject': _plain(r.get('subject')) if with_subject else ''} for r in rows]


def _plain(text):
    """Notification subjects may carry markup; the Inbox shows text."""
    if not text:
        return ''
    try:
        from frappe.utils import strip_html
        return strip_html(str(text)).strip()
    except Exception:
        return str(text)


def _finish(items):
    """Keep only what the person may still open, and give each a title and the place it opens."""
    out = []
    for item in items:
        if item.get('kind') == inbox_rules.ALERT:
            link = item.pop('link', None) or ''
            item['title'] = item.get('subject')
            item['path'] = link if link.startswith('/desk/') else None
            item['url'] = link if link.startswith('https://') else None
            out.append(item)
            continue
        if item.get('reason') == DAY_CANCELLED and item.get('doctype') == ENTRY:
            # P24: the worker has no read right on the entry; the app opens this one day by the reason (custom_hr's
            # `attendance_day_cancelled`), nothing opens on the Desk. Only their own cancelled day.
            from erpnext_drive_integrations.custom_hr import attendance_exception
            if attendance_exception.own_cancelled(item.get('name'), frappe.session.user):
                item['title'], item['path'] = item.get('subject') or '', None
                out.append(item)
            continue
        if item.get('doctype') and item.get('name'):
            if item['doctype'] != inbox_rules.TASK and not _may_read(item['doctype'], item['name']):
                continue
            # A notice's own sentence is its line; without one, the document's title (P108's subject).
            item['title'] = item.get('title') or item.get('subject') or _title(item['doctype'], item['name'])
            item['path'] = path(item['doctype'], item['name'])
        else:
            item['title'], item['path'] = item.get('subject') or '', None
        out.append(item)
    return out


def _decide_and_inform(me, today, mine=None, tasks=None):
    """Both lists for this person. `mine` and `tasks`: the task rules' answers when the caller has them already."""
    user = me['user']
    tasks = service.rows() if tasks is None else tasks
    mine = rules.my_tasks(me, tasks, today, service.soon_days()) if mine is None else mine
    unassigned = []
    if me['level'] in rules.MANAGERS:
        unassigned = [t for t in rules.visible(me, tasks) if t.get('state') in rules.PENDING and not t.get('responsible')]
    shown = lambda found: [_out(t, today) for t in found]
    decide = _finish(inbox_rules.decisions(approvals(user), waiting_records(user),
                                           confirm=shown(mine['groups']['to_confirm']), unassigned=shown(unassigned)))
    since = today - datetime.timedelta(days=inbox_rules.NOTICE_DAYS)
    inform = _finish(inbox_rules.notices(notification_logs(user, since), inform_records(user, since),
                                         waiting={item['key'] for item in decide}, alerts=alerts(user)))
    return decide, inform


def _can_team(me):
    return me['level'] in rules.MANAGERS or (me['level'] == rules.SUPERVISOR and bool(me['team']))


def _label(people, user):
    return (people.get(user) or {}).get('label') or user or 'Unassigned'


def _team(me, today, people, tasks):
    result = rules.board(me, tasks, today, soon_days=service.soon_days())
    for row in result['by_person']:
        row['label'] = _label(people, row['user'])
    since = today - datetime.timedelta(days=rules.TURNAROUND_DAYS)
    speed = rules.turnaround(me, service.finished_since(since), today)
    for row in speed['by_person']:
        row['label'] = _label(people, row['user'])
    return {'numbers': result['numbers'], 'by_person': result['by_person'],
            'tasks': [_out(t, today, me, people) for t in result['tasks'][:inbox_rules.MAX_ITEMS]],
            'turnaround': speed}


def _dashboards():
    return inbox_rules.example_dashboards(inbox_rules.dashboard_names(frappe.conf.get('cloud_inbox_dashboards')))


def _csrf():
    """The page that draws the Inbox is not a Desk form, so it gets the session's token for `read` here."""
    try:
        from frappe.sessions import get_csrf_token
        return get_csrf_token()
    except Exception:
        return None


@frappe.whitelist(methods=['GET'])
def home(offline=None):
    """The Desk's Inbox for the signed-in person (see the module's text). `offline` (P198, asked only by the Desk in the
    Windows client): the answer also names the lines that may be kept for reading without a connection."""
    me, today = _me(), service.today()
    people = service.assignable()
    tasks = service.rows()
    mine = rules.my_tasks(me, tasks, today, service.soon_days())
    groups = {key: [_out(t, today, me, people) for t in found] for key, found in mine['groups'].items()
              if key != 'to_confirm'}
    work = {'counts': mine['counts'], 'groups': groups,
            'given_by_me': [_out(t, today, me, people) for t in rules.given_by_me(me, tasks)]}
    decide, inform = _decide_and_inform(me, today, mine=mine, tasks=tasks)
    can_team = _can_team(me)
    answer = inbox_rules.home(me['level'], can_team, decide, work, inform,
                              team=_team(me, today, people, tasks) if can_team else None,
                              dashboards=_dashboards(), today=today)
    answer['csrf_token'] = _csrf()
    if str(offline or '') == '1':
        answer['offline'] = offline_copy.lines(decide, groups)
    return answer


@frappe.whitelist(methods=['GET'])
def items():
    """The phone's Inbox tab for the signed-in person: decisions and notices, without any task."""
    me, today = _me(), service.today()
    decide, inform = _decide_and_inform(me, today)
    return inbox_rules.phone_inbox(decide, inform, today=today)


@frappe.whitelist(methods=['POST'])
def read(keys, request_id=None):
    """Mark notices as read, by the keys the Inbox gave them. Only the person's own notices change; alerts clear
    when they are resolved, not here. Returns how many were marked. Optional `request_id` (P157): a resend answers
    the first answer."""
    from erpnext_drive_integrations.custom_hr import request_log
    return request_log.once('inbox.read', request_id, lambda: _read(keys), content=dict(keys=keys))


def _read(keys):
    me = _me()
    if isinstance(keys, str):
        try:
            keys = json.loads(keys)
        except ValueError:
            keys = [keys]
    wanted = inbox_rules.read_keys(keys if isinstance(keys, list) else [])
    marked, along = 0, []
    with_records = _exists(RECORD) and _has_field(RECORD, READ_FIELD)
    for name in wanted['log']:
        log = frappe.db.get_value(LOG, name, ['for_user', 'document_type', 'document_name'], as_dict=True) or {}
        if log.get('for_user') == me['user']:
            frappe.db.set_value(LOG, name, 'read', 1, update_modified=False)
            marked += 1
            # P325: the Inbox shows a notification and the person's `inform` record about the same thing as one
            # notice under the notification's key; reading it reads the record too, so no 4-hour mail follows.
            if with_records and log.get('document_type') and log.get('document_name'):
                along += frappe.get_all(RECORD, filters={
                    'user': me['user'], 'kind': 'inform', 'reference_doctype': log['document_type'],
                    'reference_name': log['document_name']}, pluck='name')
    if with_records and (wanted['record'] or along):
        now = frappe.utils.now_datetime()
        for name in wanted['record']:
            if frappe.db.get_value(RECORD, name, 'user') == me['user']:
                frappe.db.set_value(RECORD, name, READ_FIELD, now, update_modified=False)
                marked += 1
        for name in along:
            frappe.db.set_value(RECORD, name, READ_FIELD, now, update_modified=False)
    if marked:
        # P297: the phone app's home counts the unread notices.
        from erpnext_drive_integrations.phone_app import home
        home.changed([me['user']])
    return {'ok': True, 'marked': marked}
