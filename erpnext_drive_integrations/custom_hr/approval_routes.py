"""Approval routes for leave, expense claims and shift requests (P118): Frappe Workflows, so the phone app opens and
decides them through the calls it already has (`notifications/approvals.py`).

**Commands** (on the server; each prints what it did):

* `make`: makes the three routes, switched off. One that is the same stays; one that somebody changed is left alone and
  the difference printed; a type with another active route is named and left alone.
* `check`: numbers only, nothing is changed. Read it before switching on.
* `switch_on` and `switch_off`, one document type at a time. `switch_on` prints the numbers and stops; it switches on only when
  it is called with "yes" after the type.

**While a route is on** (`on`), and only then:

* `fill`: a request without an approver gets the one Frappe HR's form would offer first. Nobody there: it stays empty,
  and an HR Manager decides (work from home: nobody).
* `hold`: who may name the approver, what an approver may change, and that Frappe HR's own approval field says what the
  route says. It counts for imports and API calls too. A route that somebody changed decides nothing until it is put right.
* `after_save`: the waiting record and its alert go only to those who can decide this one document now. Frappe works out
  its own alerts with the person who saves, so a step whose condition names the approver would alert nobody. The approver
  gets the right to write on this one document while it waits (Frappe asks for it at a submit; Frappe HR shares only
  reading and submitting).
* `withdrawn`, `cancelled`: the state, the waiting records and the phone's request follow.
* `OneNotice`: Frappe HR's own message to the approver is not sent beside ours. The person's own message about the
  decision stays.
"""
import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import approval_route_rules as rules

HR_ROLES = {'HR Manager', 'HR User'}
ACCOUNTS = {'Accounts Manager', 'Accounts User'}
CHANGED = 'You can approve or reject this, not change what was asked.'
PAID = ('This claim is marked "Is Paid". Accounts takes that tick off first and makes the payment separately. '
        'Then approve it.')
OWN_APPROVER = 'Only an HR Manager can change who approves this.'
NOT_OFFERED = 'Choose your own approver, or leave it empty.'
NOT_THEMSELVES = 'Nobody approves their own request. Choose another approver.'
NOT_YOURS = 'You cannot take this action on this document now.'
OWN_NAME = 'You cannot enter yourself as approver. Another HR Manager does that.'
NAME_ANOTHER = 'Enter another approver. A sent request keeps one.'
AMOUNTS_MOVED = 'The amounts of this claim are out of date. Open it on a computer, save it once, then approve it.'
NO_ROLE = 'This approver cannot approve yet. Ask an administrator to give them the role "{0}".'
ROUTE_CHANGED = 'Nothing can be decided here now: somebody changed the approval steps. Ask an administrator.'
SEND_IT = 'Open your expense claim on a computer and press "Send for approval".'
# Kept in the site's global defaults, one for each type: switched on and not off again; what `make` wrote.
SHOULD_BE_ON, WRITTEN = 'approval_route_on:', 'approval_route_written:'


# ---------- the route, and who may decide ----------

def on(doctype):
    """The type's active workflow when it is ours, else None."""
    from erpnext_drive_integrations.notifications import approvals
    kind = rules.KINDS.get(doctype)
    workflow = kind and approvals.workflow_of(doctype)
    return workflow if workflow and workflow.name == kind.route else None


def _setup():
    flags = frappe.flags
    return bool(flags.in_install or flags.in_migrate or flags.in_patch)


def _satisfied(step, doc, user):
    """A step's role and condition for this person, whoever is signed in now (Frappe's own check takes the session)."""
    if step.get('allowed') not in frappe.get_roles(user):
        return False
    if not step.get('condition'):
        return True
    from frappe.model.workflow import get_workflow_safe_globals
    known = get_workflow_safe_globals()
    known['frappe']['session'] = frappe._dict(user=user)
    return bool(frappe.safe_eval(step.get('condition'), known, dict(doc=doc.as_dict())))


def may_decide(doc, user, workflow=None):
    """Whether this person can approve or reject the document as it is stored now."""
    workflow = workflow or on(doc.doctype)
    if not workflow or doc.get(rules.STATE_FIELD) != rules.WAITING or not frappe.db.get_value('User', user, 'enabled'):
        return False
    return any(step.get('state') == rules.WAITING and step.get('next_state') in (rules.APPROVED, rules.REJECTED)
               and _satisfied(step, doc, user) for step in workflow.get('transitions') or [])


def deciders(doc, workflow=None):
    """Everybody who can decide this document now: the approver it names, or the HR Managers when it names none (those who
    may open it: a User Permission can hold an HR Manager to their own record)."""
    from erpnext_drive_integrations.notifications import approvals
    named = doc.get(rules.KINDS[doc.doctype].approver)
    people = [named] if named else [user for user in _holders(rules.HR)
                                    if frappe.has_permission(doc.doctype, 'write', doc=doc, user=user)]
    own = approvals.owners_of(doc)
    return [user for user in people if user not in own and may_decide(doc, user, workflow)]


def _holders(role):
    found = frappe.get_all('Has Role', filters={'role': role, 'parenttype': 'User'}, pluck='parent', distinct=True)
    return sorted(user for user in found if user not in ('Administrator', 'Guest'))


def offered(employee, doctype):
    """The approvers Frappe HR's form offers for this employee: the one on their record first, then their department's.
    Never the person themselves, nor what they set up themselves (`work_from_home.approvers_with_source`)."""
    from erpnext_drive_integrations.custom_hr import work_from_home as wfh
    field, table = rules.KINDS[doctype].on_record
    first, source = wfh.approvers_with_source(employee, field, table)
    if source['rows_count']:
        return first
    department = frappe.db.get_value('Employee', employee, 'department')
    if not department or wfh._by_person(wfh.field_set_by(employee, 'department', creator=True), employee) or any(
            wfh._by_person(who, employee) for who in wfh._department_path_hands(department, table)):
        return first
    rows = wfh._row_hands(wfh._department_and_above(department), table)[0]
    more = [user for user in wfh._enabled(sorted({row.get('approver') for row in rows}))
            if user not in ('Administrator', 'Guest') and not wfh.same_human(user, employee)]
    return first + [user for user in more if user not in first]


# ---------- a route that somebody changed ----------

def route_saved(workflow=None, method=None):
    """on_update and after_delete of a Workflow. The save or the deletion is not committed yet, so the database is asked, not the cache."""
    look()


def look():
    """Every hour, and whenever a Workflow is saved or deleted: a route that is on and was changed, or that should be on and is not.
    The administrators hear of either, and the alert closes once it is right."""
    for doctype, kind in rules.KINDS.items():
        found = frappe.db.get_value('Workflow', {'document_type': doctype, 'is_active': 1}, 'name')
        stored = frappe.get_doc('Workflow', kind.route) if found == kind.route else None
        _alert_changed(doctype, bool(stored) and bool(rules.differences(doctype, stored)))
        _alert(doctype, 'off', not stored and bool(frappe.db.get_global(SHOULD_BE_ON + doctype)), f'The approval steps of {doctype} are off',
               'They were switched on, but the workflow was switched off, replaced or deleted. '
               'The SOP "approvals under a workflow" says how to switch them on again, or off.')


def _alert(doctype, what, wrong, title, detail):
    from erpnext_drive_integrations.custom_hr import app_settings
    app_settings.alert(f'approval-route-{what}-' + doctype.lower().replace(' ', '-'), title[:140], detail,
                       state='open' if wrong else 'resolved', severity='critical')


def _alert_changed(doctype, changed):
    _alert(doctype, 'changed', changed, f'The approval steps of {doctype} were changed',
           'Nothing of this type can be approved or rejected until they are put right. The SOP "approvals under a workflow" says how.')


def tell_changed(doctype):
    """Background job of a refused decision: the refusal takes back what its own request wrote, so the alert has its own."""
    workflow = on(doctype)
    if workflow and rules.differences(doctype, workflow):
        _alert_changed(doctype, True)


def _hold_route(doc, before, workflow, state):
    """Nothing is decided by a route that is no longer the one of our file."""
    moves = not before or before.get(rules.STATE_FIELD) != state or int(before.docstatus) != int(doc.docstatus)
    if moves and (state not in (rules.DRAFT, rules.WAITING) or int(doc.docstatus)) and rules.differences(doc.doctype, workflow):
        frappe.enqueue(__name__ + '.tell_changed', queue='short', enqueue_after_commit=False, doctype=doc.doctype)
        _refuse(ROUTE_CHANGED, 'route_changed')


# ---------- every save ----------

def _refuse(sentence, code, *words):
    from erpnext_drive_integrations.notifications import approvals
    approvals._refuse(_(sentence).format(*words) if words else _(sentence), code, frappe.PermissionError)


def _own(doc, user):
    from erpnext_drive_integrations.custom_hr import work_from_home as wfh
    return bool(doc.get('employee')) and wfh.same_human(user, doc.employee)


def fill(doc, method=None):
    """before_validate."""
    if _setup() or not on(doc.doctype) or doc.docstatus != 0 or not doc.get('employee'):
        return
    kind = rules.KINDS[doc.doctype]
    if doc.get(kind.approver) or not (doc.is_new() or doc.get(rules.STATE_FIELD) == rules.DRAFT):
        return
    from erpnext_drive_integrations.notifications import approvals
    makers = approvals.owners_of(doc) | {frappe.session.user}
    doc.set(kind.approver, next((user for user in offered(doc.employee, doc.doctype) if user not in makers), None))


def hold(doc, method=None):
    """validate, also of a submit."""
    workflow = None if _setup() else on(doc.doctype)
    if not workflow:
        return
    kind, user = rules.KINDS[doc.doctype], frappe.session.user
    before = doc.get_doc_before_save()
    state = doc.get(rules.STATE_FIELD) or kind.first
    _hold_route(doc, before, workflow, state)
    _hold_approver(doc, before, kind, user)
    if before:
        _hold_asked(doc, before, kind, user, workflow)
        _hold_amounts(doc, before, state)
    if state == rules.APPROVED and doc.get('is_paid'):
        _refuse(PAID, 'claim_is_paid')
    if not before and doc.get(kind.status) not in ('Approved', 'Rejected'):
        doc.set(kind.status, kind.undecided)   # an amended request carries the old one's "Cancelled"
    if doc.get(kind.status) == rules.status_of(doc.doctype, state) and int(doc.docstatus) == rules.docstatus_of(state):
        _no_right_left(doc, before, kind)
        return
    # The approval field or the submit without the route's own step.
    if before and not may_decide(before, user, workflow):
        _refuse(NOT_YOURS, 'not_allowed')
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve', doc.doctype, doc.name if before else None)   # at a computer: it goes to the phone
    from erpnext_drive_integrations.notifications import entry_points
    _refuse(entry_points.REFUSED, 'not_through_workflow')


def _hold_approver(doc, before, kind, user):
    """Who names the approver, and that the one named can decide: without the role the request would wait for nobody."""
    named, old = doc.get(kind.approver) or None, before and before.get(kind.approver) or None
    changed = not before or named != old or before.get('employee') != doc.get('employee')
    if changed:
        _hold_name(doc, before, kind, user, named, old)
    sent = bool(before) and before.get(rules.STATE_FIELD) == rules.DRAFT and doc.get(rules.STATE_FIELD) == rules.WAITING
    if named and (changed or sent) and kind.role not in frappe.get_roles(named):
        _refuse(NO_ROLE, 'approver_without_role', kind.role)


def _hold_name(doc, before, kind, user, named, old):
    """The person chooses among their own approvers until the request is sent; afterwards, and for anybody else's name,
    an HR Manager enters it, never on their own request and never their own name: another HR Manager enters that."""
    from erpnext_drive_integrations.custom_hr import work_from_home as wfh
    if named and wfh.same_human(named, doc.get('employee')):
        _refuse(NOT_THEMSELVES, 'own_document')
    sent = bool(before) and before.get(rules.STATE_FIELD) != rules.DRAFT
    if rules.HR in frappe.get_roles(user) and not _own(doc, user) and not (before and _own(before, user)):
        if named and named != old and _same_person(named, user):
            _refuse(OWN_NAME, 'own_name')
        if sent and old and not named:   # with nobody named every HR Manager could decide it, the one who empties it too
            _refuse(NAME_ANOTHER, 'approver_emptied')
        return
    if sent:
        _refuse(OWN_APPROVER, 'approver_fixed')
    if named and named not in offered(doc.get('employee'), doc.doctype):
        _refuse(NOT_OFFERED, 'approver_not_offered')


def _same_person(one, other):
    from erpnext_drive_integrations.custom_hr import work_from_home as wfh
    employee = frappe.db.get_value('Employee', {'user_id': other}, 'name')
    return one == other or bool(employee) and wfh.same_human(one, employee)


def _hold_asked(doc, before, kind, user, workflow):
    """Whoever decides changes nothing of what was asked. The person, HR and Accounts may still correct it; the phone
    then says that the document changed after it was opened."""
    from erpnext_drive_integrations.notifications import approvals
    if user in approvals.owners_of(before):
        return
    deciding = (user == before.get(kind.approver) or doc.get(rules.STATE_FIELD) != before.get(rules.STATE_FIELD)
                or may_decide(before, user, workflow))   # nobody named: an HR Manager who could decide it
    if not deciding and (HR_ROLES | ACCOUNTS) & set(frappe.get_roles(user)):
        return
    if rules.asked(doc.doctype, doc) != rules.asked(doc.doctype, before):
        _refuse(CHANGED, 'only_the_decision')


def _hold_amounts(doc, before, state):
    """Frappe HR works the amounts out again in the very save that approves. They must be the stored ones, which were shown."""
    if state != rules.APPROVED or before.get(rules.STATE_FIELD) == state:
        return
    from erpnext_drive_integrations.notifications import rules as notice_rules
    if any(abs(float(doc.get(field) or 0) - float(before.get(field) or 0)) > 0.000001 for field in notice_rules.BOTH_AMOUNTS.get(doc.doctype) or ()):
        _refuse(AMOUNTS_MOVED, 'amounts_moved')


def after_save(doc, method=None):
    """on_update: after Frappe HR's own sharing."""
    workflow = None if _setup() else on(doc.doctype)
    if workflow:
        _tell(doc, workflow)


def _no_right_left(doc, before, kind):
    """Another approver, or none: the one before loses the right to this document. Before Frappe HR's own step after the save,
    which asks whoever saves for a right on the share itself, so an HR Manager could not enter another approver."""
    old = before and before.get(kind.approver)
    if old and old != doc.get(kind.approver):
        shared = frappe.db.get_value('DocShare', {'user': old, 'share_name': doc.name, 'share_doctype': doc.doctype})
        if shared:
            frappe.delete_doc('DocShare', shared, ignore_permissions=True, flags={'ignore_share_permission': True})


def _tell(doc, workflow):
    waits = doc.get(rules.STATE_FIELD) == rules.WAITING and int(doc.docstatus) == 0
    people = deciders(doc, workflow) if waits else []
    _share(doc, people)
    if not waits:
        return []   # `events.on_document_update` closes what waited
    from erpnext_drive_integrations.notifications import rules as notice_rules
    from erpnext_drive_integrations.notifications import service
    service.close_others(doc.doctype, doc.name, people)
    return service.notify(people, notice_rules.DECIDE, doc.doctype, doc.name, reason='approval', state=rules.WAITING,
                          own_too=True)


def _share(doc, people):
    """Writing and submitting on this one document for the approver, while it waits. Afterwards reading is left."""
    named = doc.get(rules.KINDS[doc.doctype].approver)
    if not named:
        return
    if named in people:
        if not frappe.has_permission(doc.doctype, 'write', doc=doc, user=named):
            from frappe import share
            share.add_docshare(doc.doctype, doc.name, named, write=1, submit=1, flags={'ignore_share_permission': True})
        return
    for name in frappe.get_all('DocShare', filters={'share_doctype': doc.doctype, 'share_name': doc.name, 'user': named,
                                                    'submit': 1}, pluck='name'):
        _only_reading(name)


def _only_reading(name):
    row = frappe.get_doc('DocShare', name)
    row.flags.ignore_share_permission = True
    row.update({'write': 0, 'submit': 0, 'share': 0})
    row.save(ignore_permissions=True)


def before_withdraw(doc, method=None):
    """before_discard: the person takes it back, or HR; not the approver, who rejects."""
    if _setup() or not on(doc.doctype) or frappe.session.user == 'Administrator':
        return
    from erpnext_drive_integrations.notifications import approvals
    user = frappe.session.user
    if user not in approvals.owners_of(doc) and not HR_ROLES & set(frappe.get_roles(user)):
        _refuse(NOT_YOURS, 'not_allowed')


def withdrawn(doc, method=None):
    """on_discard: Frappe writes only the document status, so nothing else would close what waits."""
    if _ended(doc):
        from erpnext_drive_integrations.custom_hr import phone_requests
        from erpnext_drive_integrations.notifications import service
        phone_requests.closed(doc.doctype, doc.name, phone_requests.CANCELLED, 'taken back')
        service.resolve(doc.doctype, doc.name)
        _share(doc, [])


def cancelled(doc, method=None):
    """on_cancel."""
    _ended(doc)


def _ended(doc):
    if not on(doc.doctype):
        return False
    doc.db_set(rules.STATE_FIELD, rules.CANCELLED, update_modified=False)
    return True


class OneNotice:
    """Mixed into the three types: the approver hears of a request once, from us; and a claim with an advance can be rejected."""

    def validate_total_advance_amount(self, precision):
        """Frappe HR sets what is granted to 0 on a rejected claim, and then refuses an advance above it, so such a claim could not be
        rejected. A rejected draft books nothing."""
        if on(self.doctype) and int(self.docstatus) == 0 and self.get('approval_status') == 'Rejected':
            self.round_floats_in(self, ['total_advance_amount'])
            self.set_base_fields_amount(self, ['total_advance_amount'])
            return
        super().validate_total_advance_amount(precision)

    def notify_leave_approver(self):
        if not on(self.doctype):
            super().notify_leave_approver()

    def notify_approver(self):
        if not on(self.doctype):
            super().notify_approver()


# ---------- the commands ----------

def _server_only():
    if frappe.session.user != 'Administrator' or getattr(frappe.local, 'request', None):
        frappe.throw('Run this on the server.', frappe.PermissionError)


def _said(answer):
    for line in answer:
        print(line)
    return None


def _other(doctype):
    """Another active route of this type."""
    names = frappe.get_all('Workflow', filters={'document_type': doctype, 'is_active': 1}, pluck='name')
    return next((name for name in names if name != rules.KINDS[doctype].route), None)


def _changed(doctype):
    name = rules.KINDS[doctype].route
    return rules.differences(doctype, frappe.get_doc('Workflow', name)) if frappe.db.exists('Workflow', name) else None


def _known(doctype):
    if doctype not in rules.KINDS:
        frappe.throw(f'{doctype}: no route here. There are {", ".join(rules.KINDS)}.')
    return rules.KINDS[doctype]


def make():
    """`bench --site <site> execute erpnext_drive_integrations.custom_hr.approval_routes.make`"""
    _server_only()
    return _said([line for doctype in rules.KINDS for line in _make(doctype)])


def _make(doctype):
    name, other = rules.KINDS[doctype].route, _other(doctype)
    if other:
        return [f'{doctype}: NOT MADE, another route is on: {other}']
    changed = _changed(doctype)
    if changed == []:
        frappe.db.set_global(WRITTEN + doctype, rules.fingerprint(rules.route(doctype)))
        return [f'{doctype}: there already']
    if changed and _untouched(doctype):
        return [_brought_up(doctype)]
    if changed:
        return [f'{doctype}: LEFT ALONE, somebody changed it:', *(f'    {each}' for each in changed)]
    wanted = rules.route(doctype)
    _words(wanted)
    frappe.get_doc(dict(wanted, doctype='Workflow', is_active=0)).insert()
    frappe.db.set_global(WRITTEN + doctype, rules.fingerprint(wanted))
    return [f'{doctype}: made, switched off ({name})']


def _words(wanted):
    for state in dict.fromkeys(row['state'] for row in wanted['states']):
        if not frappe.db.exists('Workflow State', state):
            frappe.get_doc(dict(doctype='Workflow State', workflow_state_name=state)).insert()
    for action in dict.fromkeys(row['action'] for row in wanted['transitions']):
        if not frappe.db.exists('Workflow Action Master', action):
            frappe.get_doc(dict(doctype='Workflow Action Master', workflow_action_name=action)).insert()


def _untouched(doctype):
    """Whether the stored route is still what `make` wrote, so a newer one of our file may take its place."""
    return frappe.db.get_global(WRITTEN + doctype) == rules.fingerprint(frappe.get_doc('Workflow', rules.KINDS[doctype].route))


def _brought_up(doctype):
    wanted, workflow = rules.route(doctype), frappe.get_doc('Workflow', rules.KINDS[doctype].route)
    _words(wanted)
    workflow.update(wanted)   # on stays on, off stays off
    workflow.save(ignore_permissions=True)
    frappe.db.set_global(WRITTEN + doctype, rules.fingerprint(wanted))
    _fresh(doctype)
    frappe.db.after_commit.add(lambda: _fresh(doctype))
    return f'{doctype}: brought up to date'


def bring_up_to_date():
    """after_migrate: a release that changes a route in our file changes the stored one too, when nobody else did. One changed by hand
    stays, and the administrators are told. It never stops a migrate."""
    for doctype in rules.KINDS:
        frappe.db.savepoint('approval_route')
        try:
            changed = _changed(doctype)
            if changed == []:   # also one without a mark: from here on a later release knows it
                frappe.db.set_global(WRITTEN + doctype, rules.fingerprint(rules.route(doctype)))
            elif changed and _untouched(doctype):
                print(_brought_up(doctype))
        except Exception:  # noqa: BLE001
            frappe.db.rollback(save_point='approval_route')
            _fresh(doctype)
            frappe.log_error(title='An approval route was not brought up to date')
    try:
        look()
    except Exception:  # noqa: BLE001 - the look of the next hour does it again
        frappe.log_error(title='The approval routes were not looked at')


def check(doctype=None):
    """Numbers only, for one type or all three; nothing is changed."""
    _server_only()
    return _said([line for each in ([doctype] if doctype else rules.KINDS) for line in _numbers(each)])


def _numbers(doctype):
    kind, other = _known(doctype), _other(doctype)
    lines = [f'{doctype}: ' + ('another route is on: ' + other if other else _on_or_off(doctype))]
    people = frappe.get_all('Employee', filters={'status': 'Active'}, pluck='name')
    first = {each: next(iter(offered(each, doctype)), None) for each in people}
    named = sorted({user for user in first.values() if user})
    managers = [user for user in _holders(rules.HR) if frappe.db.get_value('User', user, 'enabled')]
    on_record = {user for user in frappe.get_all('Employee', filters={'status': 'Active'}, pluck=kind.on_record[0]) if user}
    lines += [f'    active employees: {len(people)}, without an approver: {sum(1 for user in first.values() if not user)}',
              f'    approvers: {len(named)}, without the role {kind.role}: '
              f'{sum(1 for user in named if kind.role not in frappe.get_roles(user))}, without a phone key: {_no_key(named)}',
              f'    approvers on a record whose account is off or gone: '
              f'{sum(1 for user in on_record if not frappe.db.get_value("User", user, "enabled"))}',
              f'    HR Managers: {len(managers)}, without a phone key: {_no_key(managers)}, who see only some employees: '
              f'{sum(1 for user in managers if frappe.db.exists("User Permission", {"user": user, "allow": "Employee"}))}']
    waiting, nobody, silent = _open_documents(doctype)
    lines += [f'    open documents: {waiting}, without an approver: {nobody}, whose approver cannot decide: {silent}']
    return lines + [f'    to put right: {what}: {len(names)}' for what, names in _to_put_right(doctype).items()]


def _on_or_off(doctype):
    if not on(doctype):
        return 'off'
    return 'on, but SOMEBODY CHANGED IT: nothing is decided until it is put right' if _changed(doctype) else 'on'


def _no_key(users):
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        return sum(1 for user in users if not signin_service.phone_public_key(user))
    except Exception:  # noqa: BLE001 - the sign-in service does not answer: said, never guessed
        return 'not known, the sign-in service does not answer'


def _open_documents(doctype):
    """(undecided documents, those that name nobody, those whose approver is off, without the role, or the person)."""
    from erpnext_drive_integrations.custom_hr import work_from_home as wfh
    kind, count, nobody, silent = rules.KINDS[doctype], 0, 0, 0
    for row in frappe.get_all(doctype, filters={'docstatus': 0, kind.status: ['!=', 'Rejected']},
                              fields=['owner', 'employee', kind.approver]):
        count, approver = count + 1, row.get(kind.approver)
        if not approver:
            nobody += 1
        elif (not frappe.db.get_value('User', approver, 'enabled') or kind.role not in frappe.get_roles(approver)
              or approver == row.owner or wfh.same_human(approver, row.employee)):
            silent += 1
    return count, nobody, silent


def _to_put_right(doctype):
    """{what, in words: [(document, state, approval field)]}."""
    kind = rules.KINDS[doctype]
    if not frappe.db.has_column(doctype, rules.STATE_FIELD):
        return {}
    found = {}
    for row in frappe.get_all(doctype, fields=['name', 'docstatus', kind.status, rules.STATE_FIELD]):
        state, field = rules.put_right(doctype, row)
        if field:
            found.setdefault(f'marked {row.get(kind.status)} but never submitted, undecided again', []).append((row.name, state, field))
        elif state:
            found.setdefault(f'shown as {row.get(rules.STATE_FIELD) or "nothing"}, now {state}', []).append((row.name, state, None))
    return found


def _fresh(doctype):
    """Every process reads the route anew: Redis keeps which route is on, and the route itself."""
    from frappe.cache_manager import clear_defaults_cache
    clear_defaults_cache('__global')   # SHOULD_BE_ON
    frappe.clear_cache(doctype=doctype)
    frappe.clear_document_cache('Workflow', rules.KINDS[doctype].route)


def _whole(doctype, act):
    """All of it or nothing. A process that asked in between kept the old answer, so the caches are emptied after the commit
    and after the way back, too; what was to be sent goes only with the commit, which `bench execute` makes at the end."""
    at = ['the route itself']
    frappe.db.after_commit.add(lambda: _fresh(doctype))
    try:
        said = act(at)
    except Exception as wrong:
        frappe.db.rollback()
        _fresh(doctype)
        frappe.throw(f'{doctype}: STOPPED, nothing was changed and nobody was told. It stopped at {at[0]}: {type(wrong).__name__}: {wrong}')
    return _said(said)


def switch_on(doctype, confirm=None):
    """`... approval_routes.switch_on --args '["Leave Application"]'` prints the numbers and stops. With "yes" after the type
    it switches on, puts the older documents right and tells the approvers of what waits."""
    _server_only()
    kind, other, changed = _known(doctype), _other(doctype), _changed(doctype)
    if other:
        frappe.throw(f'{doctype}: another route is on: {other}. Switch it off first.')
    if changed is None:
        frappe.throw(f'{doctype}: not made yet. Run make first.')
    if changed:
        frappe.throw(f'{doctype}: somebody changed the route. Run make to see what.')
    _said(_numbers(doctype))
    if confirm != 'yes':
        return _said([f'{doctype}: NOT switched on. Read the numbers; then run it again with "yes" after the type.'])

    def act(at):
        frappe.db.set_global(SHOULD_BE_ON + doctype, '1')
        workflow = frappe.get_doc('Workflow', kind.route)
        if not workflow.is_active:
            workflow.is_active = 1
            workflow.save()
        _fresh(doctype)
        rows = [row for each in _to_put_right(doctype).values() for row in each]
        for name, state, field in rows:
            at[0] = name
            values = {**({rules.STATE_FIELD: state} if state else {}), **({kind.status: field} if field else {})}
            frappe.db.set_value(doctype, name, values, update_modified=False)
        told, asked = [], 0
        for name in _in_state(doctype, rules.WAITING):
            at[0] = name
            told.append(_tell(frappe.get_doc(doctype, name), workflow))
        for name in _in_state(doctype, rules.DRAFT):
            at[0] = name
            asked += len(_ask_to_send(frappe.get_doc(doctype, name)))
        return [f'{doctype}: ON. Put right: {len(rows)}. Waiting: {len(told)}. Alerts: {sum(len(each) for each in told)}. '
                f'Asked to send their claim: {asked}.']
    return _whole(doctype, act)


def _in_state(doctype, state):
    return frappe.get_all(doctype, filters={'docstatus': 0, rules.STATE_FIELD: state}, pluck='name')


def _ask_to_send(doc):
    """An open claim from before the route is a draft now, and nobody but its person can send it."""
    from erpnext_drive_integrations.notifications import rules as notice_rules
    from erpnext_drive_integrations.notifications import service
    person = frappe.db.get_value('Employee', doc.employee, 'user_id') or doc.owner
    return service.notify([person], notice_rules.INFORM, doc.doctype, doc.name, state=rules.DRAFT, text=_(SEND_IT), own_too=True)


def switch_off(doctype):
    """The way back. The documents stay as they are; what waited can no longer be decided on the phone. The approver gets
    the right back that Frappe HR itself gives, so its own way works again."""
    _server_only()
    kind = _known(doctype)
    if not frappe.db.exists('Workflow', kind.route):
        frappe.db.set_global(SHOULD_BE_ON + doctype, None)
        look()
        return _said([f'{doctype}: OFF. The route is not there any more.'])

    def act(at):
        from hrms.hr.utils import share_doc_with_approver

        from erpnext_drive_integrations.custom_hr import phone_requests
        from erpnext_drive_integrations.notifications import service
        frappe.db.set_global(SHOULD_BE_ON + doctype, None)
        workflow = frappe.get_doc('Workflow', kind.route)
        if workflow.is_active:
            workflow.is_active = 0
            workflow.save()
        look()
        _fresh(doctype)
        waiting = _in_state(doctype, rules.WAITING)
        for name in waiting + _in_state(doctype, rules.DRAFT):
            at[0], doc = name, frappe.get_doc(doctype, name)
            _share(doc, [])
            share_doc_with_approver(doc, doc.get(kind.approver))
            phone_requests.closed(doctype, name, phone_requests.CANCELLED, 'the route was switched off')
            service.resolve(doctype, name)
        return [f'{doctype}: OFF. {len(waiting)} documents wait and stay as they are.']
    return _whole(doctype, act)
