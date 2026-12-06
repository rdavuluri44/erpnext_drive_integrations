"""Team tasks (P121): what Frappe's own list, report and form may show. The same slices as rules.can_see."""
import frappe

from erpnext_drive_integrations.team_tasks import rules, service


def _in(field, values):
    return '`tabTeam Task`.`%s` in (%s)' % (field, ', '.join(frappe.db.escape(v) for v in sorted(values)))


def query_for(me):
    """The SQL condition for a person's slice: '' for everything, '1=0' for nothing."""
    if me['level'] == rules.NO_LOGIN or not me['user']:
        return '1=0'
    if me['level'] == rules.TOP:
        return ''
    user = frappe.db.escape(me['user'])
    parts = ['`tabTeam Task`.`responsible` = %s' % user, '`tabTeam Task`.`assigned_by` = %s' % user]
    if me['level'] in rules.MANAGERS:
        if me['departments']:
            parts.append(_in('department', me['departments']))
        if me['projects']:
            parts.append(_in('project', me['projects']))
    if me['level'] in rules.MANAGERS + (rules.SUPERVISOR,) and me['team']:
        parts.append(_in('responsible', me['team']))
    return '(' + ' or '.join(parts) + ')'


def task_query(user=None):
    return query_for(service.who(user or frappe.session.user))


def step_query(user=None):
    """Trail rows (Team Task Step) only of the tasks the person may see (P141 review; before, a list query on the
    child table was not limited at all). Their fields are at permlevel 1 as well (System Manager only)."""
    condition = task_query(user)
    if condition == '':
        return ''
    if condition == '1=0':
        return '1=0'
    return ("`tabTeam Task Step`.`parenttype` = 'Team Task' and `tabTeam Task Step`.`parent` in "
            "(select `tabTeam Task`.`name` from `tabTeam Task` where %s)" % condition)


def step_has_permission(doc, ptype=None, user=None):
    """A trail row follows its task."""
    if (ptype or 'read') not in ('read', 'report', 'print', 'email', 'export', 'select'):
        return (user or frappe.session.user) == 'Administrator'
    if doc.get('parenttype') != service.TASK or not doc.get('parent'):
        return False
    task = frappe.db.get_value(service.TASK, doc.get('parent'), ['responsible', 'assigned_by', 'department', 'project'],
                               as_dict=True)
    return bool(task) and rules.can_see(service.who(user or frappe.session.user), dict(task))


def has_permission(doc, ptype=None, user=None):
    """Reading follows the slice. Nothing is written or deleted through Frappe's own forms: see the controller."""
    if (ptype or 'read') not in ('read', 'report', 'print', 'email', 'export', 'select'):
        return (user or frappe.session.user) == 'Administrator'
    task = {key: doc.get(key) for key in ('responsible', 'assigned_by', 'department', 'project')}
    return rules.can_see(service.who(user or frappe.session.user), task)
