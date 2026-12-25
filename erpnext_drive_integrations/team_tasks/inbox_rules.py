"""The Desk's Inbox (P121, step 2): what goes into which group, without Frappe.

The Desk has one Inbox, and it is the home page (owner, 29 November 2026; the SOP "The Inbox" in
docs/sop/how-we-use-the-system.md). From the top:

* three cards: approvals waiting for me, the gist of my unread mail, my chat mentions;
* **Needs my decision**: approvals, checks and returned entries that wait for me; finished work that waits for my
  confirmation; for managers, work that has no person yet;
* **My work**: my tasks in their groups (overdue, today, this week, later) and what I gave to others; supervisors
  and above switch Mine | Team;
* **For my information**: the system's alerts, for those who may read them (P72), then notices that only inform
  (the business system's own notifications, and the notification service's "inform" records, P108). A notice
  clears when it is read; an alert clears when it is resolved;
* **Dashboards**: one tile per dashboard.

One thing appears once: an approval that the notification service also recorded is one line; a notice about a
thing that waits for my decision is not repeated under "For my information"; a task waiting for my confirmation is
under "Needs my decision", not also under "My work".

Where a part has no source yet (the mail and chat cards, the dashboards), it is shown with its heading and
**example** content marked as such (owner: "we dont have data now but pl give some place holders and headers to
show how it looks in future"). Example figures are fixed and obviously made up, never drawn from real records. A
part's example goes as soon as its real source answers.

The phone shows the same content in three tabs (Cockpit: dashboards; Tasks: my work, confirmations and unassigned
work; Inbox: decisions and notices), so `phone_inbox` gives the Inbox part without any task.
"""
import datetime

DECIDE, WORK, INFORM, DASHBOARDS = 'decide', 'work', 'inform', 'dashboards'
GROUPS = (DECIDE, WORK, INFORM, DASHBOARDS)
HEADINGS = {DECIDE: 'Needs my decision', WORK: 'My work', INFORM: 'For my information', DASHBOARDS: 'Dashboards'}
CARDS = ('approvals', 'mail', 'chat')
CARD_TITLES = {'approvals': 'Approvals', 'mail': 'Mail', 'chat': 'Chat'}
# What a waiting thing is, in one word the screens know (the notification service's reasons, P108).
APPROVAL, VERIFY, RETURNED, ALERT = 'approval', 'verify', 'returned', 'alert'
# Work that waits for a decision: a task, so the phone shows it in its Tasks tab, not in its Inbox.
CONFIRM, UNASSIGNED = 'confirm', 'unassigned'
TASK_KINDS = (CONFIRM, UNASSIGNED)
TASK = 'Team Task'
SEVERITY_ORDER = {'critical': 0, 'warning': 1, 'info': 2}
MAX_ITEMS = 50
NOTICE_DAYS = 30
# Neutral dashboard names; a site names its own in the private setting `cloud_inbox_dashboards`.
DEFAULT_DASHBOARDS = ('Finance', 'People', 'Assets', 'Purchasing', 'Production', 'Sales', 'Projects', 'IT')
MAX_DASHBOARDS = 12


def _key(doctype, name):
    return '%s/%s' % (doctype or '', name or '')


def _stamp(moment):
    if moment is None or moment == '':
        return None
    if isinstance(moment, datetime.datetime):
        return moment.replace(microsecond=0).isoformat()
    if isinstance(moment, datetime.date):
        return moment.isoformat()
    return str(moment)[:19]


def _sort_moment(moment):
    return _stamp(moment) or '9999'


def decisions(approvals=(), records=(), confirm=(), unassigned=()):
    """Everything that waits for this person's decision, once each.

    approvals: open Workflow Actions the person may act on: {doctype, name, state, since}.
    records: the notification service's waiting "decide" records for the person: {doctype, name, reason, state,
    since, deadline, site}. They cover the same approvals and add checks and returned entries.
    confirm: finished tasks that wait for this person's confirmation; unassigned: for managers, open tasks in their
    slice that have no person yet. Both as the task calls show them ({name, title, due_date, ...}).

    What has a deadline comes first, nearest first; then the rest, oldest first.
    """
    items, seen = [], set()
    for row in records:
        key = _key(row.get('doctype'), row.get('name'))
        if key in seen or not row.get('doctype') or not row.get('name'):
            continue
        seen.add(key)
        items.append({'key': key, 'kind': row.get('reason') or APPROVAL, 'doctype': row['doctype'],
                      'name': row['name'], 'state': row.get('state') or None, 'since': _stamp(row.get('since')),
                      'deadline': _stamp(row.get('deadline')), 'site': row.get('site') or None})
    for row in approvals:
        key = _key(row.get('doctype'), row.get('name'))
        if key in seen or not row.get('doctype') or not row.get('name'):
            continue
        seen.add(key)
        items.append({'key': key, 'kind': APPROVAL, 'doctype': row['doctype'], 'name': row['name'],
                      'state': row.get('state') or None, 'since': _stamp(row.get('since')), 'deadline': None,
                      'site': None})
    for kind, tasks in ((CONFIRM, confirm), (UNASSIGNED, unassigned)):
        for t in tasks:
            key = _key(TASK, t.get('name'))
            if key in seen or not t.get('name'):
                continue
            seen.add(key)
            items.append({'key': key, 'kind': kind, 'doctype': TASK, 'name': t['name'], 'title': t.get('title'),
                          'state': t.get('state') or None, 'since': _stamp(t.get('completed_on')),
                          'deadline': _stamp(t.get('due_date')), 'site': t.get('project') or None,
                          'days_late': t.get('days_late') or 0})
    items.sort(key=lambda i: (i['deadline'] is None, _sort_moment(i['deadline']), _sort_moment(i['since']),
                              i['key']))
    return items[:MAX_ITEMS]


def alerts_first(alerts=()):
    """Open system alerts for those who may read them: the most serious first, then the newest."""
    found = []
    for row in alerts:
        if not row.get('name'):
            continue
        found.append({'key': 'alert/' + str(row['name']), 'source': ALERT, 'kind': ALERT, 'doctype': 'System Alert',
                      'name': row['name'], 'subject': row.get('title') or row['name'],
                      'severity': row.get('severity') or 'info', 'link': row.get('link') or None,
                      'reason': row.get('source') or None, 'state': None, 'site': None,
                      'at': _stamp(row.get('since')), 'unread': True})
    found.sort(key=lambda a: _sort_moment(a['at']), reverse=True)
    found.sort(key=lambda a: SEVERITY_ORDER.get(a['severity'], 3))
    return found


def notices(logs=(), records=(), waiting=(), alerts=()):
    """What only informs this person: the open system alerts first, then the notices, newest first, once each.

    logs: the business system's own notifications for the person (Notification Log): {name, subject, doctype,
    docname, read, at}. records: the notification service's "inform" records: {record, doctype, name, reason,
    state, site, at, read}. waiting: keys (doctype/name) of things already under "Needs my decision"; they are not
    repeated here. alerts: open system alerts (see `alerts_first`). A notice clears when it is read, so read ones
    are left out. A notification and a record about the same thing are one notice; the notification keeps its
    subject, and the record's reason (P325: the word the phone app knows a notice by) when the record has no sentence or
    the same one: an earlier notification about the same thing (P24: "Attendance approved") never gets that word.
    """
    skip, items, seen = set(waiting), [], set()
    reasons = {(_key(r.get('doctype'), r.get('name')), r.get('subject') or None): r['reason'] for r in records if r.get('reason')}
    for row in logs:
        thing = _key(row.get('doctype'), row.get('docname'))
        has_thing = bool(row.get('doctype') and row.get('docname'))
        if has_thing and thing in skip:
            continue
        key = 'log/' + str(row.get('name') or '')
        if has_thing:
            seen.add(thing)
        if key in seen or row.get('read'):
            continue
        seen.add(key)
        items.append({'key': key, 'source': 'notification', 'kind': 'notice', 'doctype': row.get('doctype') or None,
                      'name': row.get('docname') or None, 'subject': row.get('subject') or '',
                      'reason': (reasons.get((thing, row.get('subject'))) or reasons.get((thing, None))) if has_thing else None, 'state': None, 'site': None,
                      'at': _stamp(row.get('at')), 'unread': True})
    for row in records:
        thing = _key(row.get('doctype'), row.get('name'))
        if thing in skip or thing in seen or not row.get('doctype') or not row.get('name') or row.get('read'):
            continue
        seen.add(thing)
        items.append({'key': 'record/' + str(row.get('record') or thing), 'source': 'record', 'kind': 'notice',
                      'doctype': row['doctype'], 'name': row['name'], 'subject': row.get('subject') or '',
                      'reason': row.get('reason'),
                      'state': row.get('state') or None, 'site': row.get('site') or None,
                      'at': _stamp(row.get('at')), 'unread': True})
    items.sort(key=lambda n: _sort_moment(n['at']), reverse=True)
    return (alerts_first(alerts) + items)[:MAX_ITEMS]


def read_keys(keys):
    """The notices a "mark as read" names, split by where they live: {'log': [names], 'record': [names]}. Alerts and
    anything else are ignored: an alert clears when it is resolved."""
    out = {'log': [], 'record': []}
    for key in keys or ():
        if not isinstance(key, str):
            continue
        kind, _, name = key.partition('/')
        if kind in out and name and len(name) <= 140 and name not in out[kind]:
            out[kind].append(name)
    return out


def dashboard_names(setting):
    """The dashboards' names from the site's setting: a list of names (or of {"name": ...}). Anything else, or an
    empty list, gives the neutral defaults. Names are trimmed, kept once each and limited in number and length."""
    names = []
    if isinstance(setting, (list, tuple)):
        for entry in setting:
            name = entry.get('name') if isinstance(entry, dict) else entry
            if isinstance(name, str) and name.strip() and name.strip()[:40] not in names:
                names.append(name.strip()[:40])
    return names[:MAX_DASHBOARDS] or list(DEFAULT_DASHBOARDS)


def example_dashboards(names):
    """One example tile per dashboard: a made-up figure and the words that say it is an example."""
    return [{'name': name, 'example': True, 'figure': str(12 + 7 * i), 'note': 'Example figure'}
            for i, name in enumerate(names)]


def example_mail():
    return {'example': True, 'unread': 3,
            'lines': ['Example: Quotation for site materials', 'Example: Meeting notes',
                      'Example: Invoice received']}


def example_chat():
    return {'example': True, 'mentions': 2,
            'lines': ['Example: @you in Plan: "please check the drawing"',
                      'Example: @you in Stores: "material received"']}


def home(level, can_team, decide, work, inform, team=None, dashboards=(), today=None):
    """The whole Inbox for the Desk, in the order it is shown."""
    approvals = sum(1 for item in decide if item['kind'] not in TASK_KINDS)
    return {'ok': True, 'today': today.isoformat() if today else None, 'level': level, 'can_team': bool(can_team),
            'headings': dict(HEADINGS), 'card_titles': dict(CARD_TITLES),
            'cards': {'approvals': {'example': False, 'count': approvals,
                                    'alerts': sum(1 for item in inform if item.get('kind') == ALERT)},
                      'mail': example_mail(), 'chat': example_chat()},
            'decide': list(decide), 'work': work, 'team': team if can_team else None,
            'inform': list(inform), 'dashboards': list(dashboards)}


def phone_inbox(decide, inform, today=None):
    """The phone's Inbox tab: decisions and notices, without any task (they are in its Tasks tab)."""
    decide = [item for item in decide if item['kind'] not in TASK_KINDS]
    return {'ok': True, 'today': today.isoformat() if today else None,
            'headings': {DECIDE: HEADINGS[DECIDE], INFORM: HEADINGS[INFORM]}, 'decide': decide,
            'inform': list(inform), 'counts': {'decide': len(decide),
                                               'unread': sum(1 for n in inform if n.get('unread'))}}
