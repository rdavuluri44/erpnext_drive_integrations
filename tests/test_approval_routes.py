"""The approval routes of leave, expense claims and shift requests (P118): the real rules, routes and events, with a
small fake Frappe. The whole way through Frappe HR is tried on a real site (tools/new_site/routes.py).

These checks fail if somebody other than the named approver could decide, if anybody could decide their own request, if
HR could decide work from home, if a step would let the person approve, if an approver could change what was asked, if
a route that somebody changed were taken for ours, if an older document were put into the wrong state, if every holder
of a role were alerted, or if a computer kept waiting for a document that was decided.
"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_app_approvals as app  # noqa: E402  (its fake Frappe; imported as a module, so its tests run once, there)

app.utils_module.getdate = app.utils_module.now_datetime = lambda value=None: value   # read when work_from_home is imported
from erpnext_drive_integrations.custom_hr import approval_route_hooks, approval_routes, phone_requests  # noqa: E402
from erpnext_drive_integrations.custom_hr import approval_route_rules as rules  # noqa: E402
from erpnext_drive_integrations.custom_hr import presence, work_from_home  # noqa: E402
from erpnext_drive_integrations.notifications import approvals, events, service  # noqa: E402
from erpnext_drive_integrations.notifications import rules as notice_rules  # noqa: E402

fake, Row = app.fake, app.Row
USERS = {'E-ASK': 'ask@x', 'E-BOSS': 'boss@x', 'E-HR': 'hr@x'}
ROLES = {'ask@x': ['Employee'], 'boss@x': ['Employee', 'Leave Approver', 'Expense Approver'],
         'other@x': ['Employee', 'Leave Approver', 'Expense Approver'], 'hr@x': ['Employee', 'HR Manager', 'HR User'],
         'hr2@x': ['Employee', 'HR Manager', 'HR User'], 'clerk@x': ['Employee', 'HR User']}
LEAVE, CLAIM, SHIFT = rules.KINDS


class Doc(Row):
    flags = Row()

    def __init__(self, before=None, **values):
        super().__init__(values)
        self.__dict__['before'] = before

    def get_doc_before_save(self):
        return self.__dict__['before']

    def is_new(self):
        return self.__dict__['before'] is None

    def set(self, field, value):
        self[field] = value

    def as_dict(self):
        return Row(self)


def request(doctype, state=rules.WAITING, before=None, **more):
    kind = rules.KINDS[doctype]
    values = {'doctype': doctype, 'name': 'R-1', 'docstatus': 0, 'owner': 'ask@x', 'employee': 'E-ASK', kind.approver: 'boss@x',
              kind.status: rules.status_of(doctype, state), 'workflow_state': state, **more}
    return Doc(before, **values)


def later(doc, **changes):
    return Doc(doc, **{**doc, **changes})


class Site(unittest.TestCase):
    def setUp(self):
        self.me, self.offered, self.on = 'ask@x', ['boss@x'], set(rules.KINDS)
        db = types.SimpleNamespace(get_value=self.value, get_list=None)
        globals_of = lambda: {'frappe': Row(db=Row(get_value=self.value), session=Row(user='whoever saves'))}  # noqa: E731
        safe = lambda code, known, more: eval(code, {'__builtins__': {}}, {**known, **more})  # noqa: E731, S307
        patches = [mock.patch.object(fake, 'db', db, create=True), mock.patch.object(fake, 'safe_eval', safe, create=True),
                   mock.patch.object(fake, 'get_roles', lambda user=None: ROLES.get(user or self.me, []), create=True),
                   mock.patch.object(fake, '_dict', Row, create=True), mock.patch.object(fake, 'session', types.SimpleNamespace(user='ask@x')),
                   mock.patch.object(fake, 'local', types.SimpleNamespace(response={})), mock.patch.object(fake, 'flags', Row()),
                   mock.patch.object(fake, 'clear_messages', lambda: None, create=True),
                   mock.patch.object(fake, 'delete_doc', lambda *a, **k: None, create=True),
                   mock.patch.object(app.workflow_module, 'get_workflow_safe_globals', globals_of, create=True),
                   mock.patch.object(approvals, 'workflow_of', self.workflow), mock.patch.object(presence, 'guard', self.guard),
                   mock.patch.object(approval_routes, 'offered', lambda employee, doctype: list(self.offered)),
                   mock.patch.object(work_from_home, 'same_human', lambda user, employee: bool(user) and USERS.get(employee) == user)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.guarded = []

    def workflow(self, doctype):
        return Row(rules.route(doctype), name=rules.KINDS[doctype].route) if doctype in self.on else None

    def guard(self, *a, **k):
        self.guarded.append(a)

    def value(self, doctype, name, field=None, as_dict=False, **_):
        if doctype == 'Employee' and field == 'user_id':
            return USERS.get(name)
        if doctype == 'DocShare':
            return f"share of {name['user']}"
        if doctype == 'User' and field == 'enabled':
            return int(name != 'gone@x')
        return None

    def by(self, user):
        fake.session.user = self.me = user
        return self

    def refused(self, code, act, *args):
        fake.local.response = {}
        with self.assertRaises((fake.PermissionError, fake.ValidationError)):
            act(*args)
        self.assertEqual(fake.local.response.get('code'), code)


class WhoDecides(Site):
    def who(self, doc):
        return [user for user in ROLES if approval_routes.may_decide(doc, user)]

    def test_only_the_named_approver(self):
        for doctype in rules.KINDS:
            self.assertEqual(self.who(request(doctype)), ['boss@x'], doctype)

    def test_nobody_named_an_hr_manager_and_never_for_work_from_home(self):
        for doctype, kind in rules.KINDS.items():
            self.assertEqual(self.who(request(doctype, **{kind.approver: None})), ['hr@x', 'hr2@x'], doctype)
        self.assertEqual(self.who(request(LEAVE, leave_approver=None, custom_work_from_home=1)), [])

    def test_never_ones_own(self):
        for doctype, kind in rules.KINDS.items():
            self.assertEqual(self.who(request(doctype, employee='E-BOSS')), [], doctype)
            self.assertEqual(self.who(request(doctype, owner='boss@x')), [], 'who made it for somebody')
            self.assertEqual(self.who(request(doctype, employee='E-HR', **{kind.approver: None})), ['hr2@x'])

    def test_an_approver_whose_account_is_off_decides_nothing(self):
        self.assertFalse(approval_routes.may_decide(request(SHIFT, approver='gone@x'), 'gone@x'))

    def test_only_while_it_waits(self):
        for state in (rules.DRAFT, rules.APPROVED, rules.REJECTED, rules.CANCELLED):
            self.assertEqual(self.who(request(CLAIM, state)), [], state)


class TheRoute(unittest.TestCase):
    def test_our_marks_and_our_check_of_them(self):
        self.assertEqual((rules.SENDS, rules.WITHDRAWS), (notice_rules.SENDS, notice_rules.WITHDRAWS))
        for doctype in rules.KINDS:
            route = rules.route(doctype)
            self.assertEqual(notice_rules.marks_refused(route['states'], route['transitions']), [], doctype)

    def test_frappes_self_approval_only_where_nothing_is_decided(self):
        for doctype in rules.KINDS:
            for step in rules.route(doctype)['transitions']:
                self.assertEqual(step['allow_self_approval'], int(step['action'] in (rules.SEND, rules.TAKE_BACK)), step)

    def test_no_step_lets_the_person_approve(self):
        for doctype, kind in rules.KINDS.items():
            route = rules.route(doctype)
            for new in (rules.APPROVED, rules.REJECTED):
                self.assertFalse(notice_rules.own_person_may(rules.WAITING, new, kind.first, route['transitions'], route['states']), (doctype, new))

    def test_a_submit_beside_the_route_is_refused_and_a_cancel_is_not(self):
        for doctype in rules.KINDS:
            route = rules.route(doctype)
            self.assertTrue(notice_rules.docstatus_change_refused(0, 1, route['states'], route['transitions']))
            self.assertFalse(notice_rules.docstatus_change_refused(1, 2, route['states'], route['transitions']))

    def test_the_same_as_stored_or_what_differs(self):
        for doctype in rules.KINDS:
            stored = rules.route(doctype)
            for row in stored['states'] + stored['transitions']:   # as the database gives them
                row.update(idx=1, name='x', update_field=row.get('update_field') or None)
            self.assertEqual(rules.differences(doctype, stored), [])
            stored['transitions'][0]['condition'] = ''
            self.assertEqual(len(rules.differences(doctype, stored)), 2, 'the row on the site and the one it should be')
            stored = rules.route(doctype)
            stored['states'].reverse()
            self.assertTrue(rules.differences(doctype, stored), 'the first state counts')
            for table, field in (('states', 'message'), ('states', 'next_action_email_template'), ('states', 'is_optional_state'),
                                 ('states', 'avoid_status_override'), ('transitions', 'send_email_to_creator')):
                stored = rules.route(doctype)
                stored[table][0][field] = 1
                self.assertTrue(rules.differences(doctype, stored), field)
                self.assertNotEqual(rules.fingerprint(stored), rules.fingerprint(rules.route(doctype)), field)

    def test_a_stored_route_is_known_again_as_what_make_wrote(self):
        stored = rules.route(CLAIM)
        for row in stored['states'] + stored['transitions']:
            row.update(idx=1, name='x', update_field=row.get('update_field') or None, doc_status=row.get('doc_status'))
        stored.update(is_active=1, name='x')
        self.assertEqual(rules.fingerprint(stored), rules.fingerprint(rules.route(CLAIM)))
        stored['transitions'][1]['condition'] += ' '
        self.assertEqual(rules.fingerprint(stored), rules.fingerprint(rules.route(CLAIM)))
        stored['transitions'][1]['condition'] = '1'
        self.assertNotEqual(rules.fingerprint(stored), rules.fingerprint(rules.route(CLAIM)))
        self.assertEqual(len({rules.fingerprint(rules.route(doctype)) for doctype in rules.KINDS}), 3)

    def test_older_documents(self):
        right = lambda doctype, **row: rules.put_right(doctype, row)  # noqa: E731
        self.assertEqual(right(LEAVE, docstatus=0, status='Rejected', workflow_state=rules.WAITING), (rules.REJECTED, None))
        self.assertEqual(right(LEAVE, docstatus=0, status='Approved', workflow_state=rules.WAITING), (None, 'Open'))
        self.assertEqual(right(LEAVE, docstatus=1, status='Rejected', workflow_state=rules.APPROVED), (rules.REJECTED, None))
        self.assertEqual(right(LEAVE, docstatus=2, status='Cancelled', workflow_state=rules.CANCELLED), (None, None))
        self.assertEqual(right(CLAIM, docstatus=0, approval_status='Draft', workflow_state=rules.WAITING), (None, None), 'sent before a switch off')
        self.assertEqual(right(CLAIM, docstatus=0, approval_status='Approved', workflow_state=rules.WAITING), (rules.DRAFT, 'Draft'))

    def test_hooks_name_what_exists_and_do_nothing_without_a_route(self):
        self.assertEqual(tuple(rules.KINDS), approval_route_hooks.TYPES)
        self.assertTrue(callable(getattr(approval_routes, approval_route_hooks.after_migrate.rsplit('.', 1)[1])))
        self.assertEqual(approval_route_hooks.hourly, approval_routes.__name__ + '.look')
        with mock.patch.object(approvals, 'workflow_of', lambda doctype: None), mock.patch.object(fake, 'flags', Row()), \
                mock.patch.object(approval_routes, 'look', lambda: None):
            for doctype, events_of in approval_route_hooks.doc_events.items():
                for path in events_of.values():
                    doc = Doc(None, doctype=doctype, docstatus=0)
                    getattr(approval_routes, path.rsplit('.', 1)[1])(doc)
                    self.assertEqual(dict(doc), {'doctype': doctype, 'docstatus': 0})


class EverySave(Site):
    def test_a_request_gets_its_approver_and_its_open_state(self):
        doc = Doc(None, doctype=CLAIM, employee='E-ASK', owner='ask@x', docstatus=0, approval_status='Cancelled')
        approval_routes.fill(doc)
        approval_routes.hold(doc)
        self.assertEqual((doc['expense_approver'], doc['approval_status']), ('boss@x', 'Draft'))
        self.offered = []
        doc = Doc(None, doctype=LEAVE, employee='E-ASK', owner='ask@x', docstatus=0)
        approval_routes.fill(doc)
        self.assertIsNone(doc['leave_approver'])

    def test_who_made_it_for_somebody_is_not_filled_in_as_the_approver(self):
        doc = Doc(None, doctype=LEAVE, employee='E-ASK', owner='boss@x', docstatus=0)
        self.by('boss@x')
        approval_routes.fill(doc)
        self.assertIsNone(doc['leave_approver'])

    def test_the_approver_changes_nothing_of_what_was_asked(self):
        for doctype, field in ((LEAVE, 'to_date'), (LEAVE, 'leave_type'), (LEAVE, 'employee'), (SHIFT, 'from_date'), (CLAIM, 'remark')):
            before = request(doctype)
            self.by('boss@x').refused('approver_fixed' if field == 'employee' else 'only_the_decision', approval_routes.hold, later(before, **{field: 'other'}))
            if field != 'employee':
                approval_routes.hold(self.by('ask@x') and later(before, **{field: 'other'}))   # the person may
        self.by('boss@x').refused('only_the_decision', approval_routes.hold,
                                  later(request(LEAVE), to_date='other', workflow_state=rules.APPROVED, status='Approved', docstatus=1))

    def test_an_hr_manager_who_is_the_approver_does_not_either(self):
        self.by('hr2@x').refused('only_the_decision', approval_routes.hold, later(request(LEAVE, leave_approver='hr2@x'), to_date='other'))
        approval_routes.hold(self.by('hr@x') and later(request(LEAVE, leave_approver='hr2@x'), to_date='other'))   # HR corrects it

    def test_less_may_be_granted_on_a_claim_not_more_asked(self):
        line = Row(expense_type='Travel', amount=500, sanctioned_amount=500)
        before = request(CLAIM, expenses=[line])
        self.by('boss@x')
        approval_routes.hold(later(before, expenses=[Row(line, sanctioned_amount=300, amount=500.0)]))
        self.refused('only_the_decision', approval_routes.hold, later(before, expenses=[Row(line, amount=900)]))
        self.refused('only_the_decision', approval_routes.hold, later(before, expenses=[line, line]))

    def test_who_names_the_approver(self):
        for doctype, kind in rules.KINDS.items():
            named = lambda doc, user: later(doc, **{kind.approver: user})  # noqa: E731, B023
            sent = request(doctype)
            self.by('ask@x').refused('approver_fixed', approval_routes.hold, named(sent, 'other@x'))
            self.by('clerk@x').refused('approver_fixed', approval_routes.hold, named(sent, 'other@x'))
            approval_routes.hold(self.by('hr@x') and named(sent, 'other@x'))
            self.by('hr@x').refused('own_name', approval_routes.hold, named(sent, 'hr@x'))
            self.refused('own_document', approval_routes.hold, named(sent, 'ask@x'))
            own = request(doctype, employee='E-HR', owner='hr@x')
            self.refused('approver_fixed', approval_routes.hold, named(own, 'other@x'))
            approval_routes.hold(self.by('hr2@x') and named(own, 'other@x'))
            fresh = Doc(None, **{**own, kind.approver: 'other@x', 'workflow_state': None})
            self.by('hr@x').refused('approver_not_offered', approval_routes.hold, fresh)
            # Another HR Manager enters it; also not under a second account of theirs, and not on a new request for somebody.
            if doctype == SHIFT:
                approval_routes.hold(self.by('hr2@x') and named(sent, 'hr@x'))
            self.by('hr@x').refused('own_name', approval_routes.hold, Doc(None, **{**request(doctype), kind.approver: 'hr@x', 'workflow_state': None}))
            with mock.patch.object(approval_routes, '_same_person', lambda one, other: {one, other} == {'other@x', 'hr@x'}):
                self.refused('own_name', approval_routes.hold, named(sent, 'other@x'))
        draft = request(CLAIM, rules.DRAFT, employee='E-HR', owner='hr@x')
        self.refused('approver_not_offered', approval_routes.hold, later(draft, expense_approver='other@x'))

    def test_nobody_empties_the_approver_of_a_sent_request(self):
        # With nobody named every HR Manager may decide it, so emptying it would be entering one's own name.
        for doctype, kind in rules.KINDS.items():
            for state in (rules.WAITING, rules.REJECTED):
                sent = request(doctype, state)
                for nothing in (None, ''):
                    self.by('hr@x').refused('approver_emptied', approval_routes.hold, later(sent, **{kind.approver: nothing}))
            approval_routes.hold(self.by('hr@x') and later(request(doctype), **{kind.approver: 'other@x'}))
            nobody = request(doctype, **{kind.approver: None})
            approval_routes.hold(later(nobody, **{kind.approver: 'other@x'}))   # nobody was named: somebody may be entered

    def test_who_could_decide_because_nobody_is_named_changes_nothing_either(self):
        line = Row(expense_type='Travel', amount=500, sanctioned_amount=500)
        nobody = request(CLAIM, expense_approver=None, expenses=[line])
        raised = later(nobody, expenses=[Row(line, amount=900, sanctioned_amount=900)])
        self.by('hr@x').refused('only_the_decision', approval_routes.hold, raised)
        approval_routes.hold(later(nobody, expenses=[Row(line, sanctioned_amount=300)]))   # less may be granted
        approval_routes.hold(self.by('clerk@x') and raised)   # cannot decide it, so may correct it
        named = request(CLAIM, expenses=[line])
        approval_routes.hold(self.by('hr@x') and later(named, expenses=[Row(line, amount=900, sanctioned_amount=900)]))

    def test_what_is_approved_is_what_was_stored_and_shown(self):
        before = request(CLAIM, total_claimed_amount=500, total_sanctioned_amount=500, grand_total=500.0)
        approve = dict(workflow_state=rules.APPROVED, approval_status='Approved', docstatus=1)
        self.by('boss@x')
        approval_routes.hold(later(before, **approve))
        for field in ('total_claimed_amount', 'total_sanctioned_amount', 'total_taxes_and_charges', 'total_advance_amount', 'grand_total'):
            self.refused('amounts_moved', approval_routes.hold, later(before, **{**approve, field: 501}))
        approval_routes.hold(later(before, workflow_state=rules.REJECTED, approval_status='Rejected', total_sanctioned_amount=0, grand_total=0))

    def test_an_approver_without_the_role_is_refused_at_the_save(self):
        sent = request(LEAVE)
        self.by('hr@x').refused('approver_without_role', approval_routes.hold, later(sent, leave_approver='clerk@x'))
        self.offered = ['clerk@x']
        self.by('ask@x').refused('approver_without_role', approval_routes.hold, Doc(None, **{**sent, 'leave_approver': 'clerk@x', 'workflow_state': None}))
        # The role went while the claim was a draft: said when it is sent, and a draft can still be saved.
        draft = request(CLAIM, rules.DRAFT, expense_approver='clerk@x')
        approval_routes.hold(later(draft, remark='x'))
        self.refused('approver_without_role', approval_routes.hold, later(draft, workflow_state=rules.WAITING))

    def test_a_route_that_somebody_changed_decides_nothing(self):
        theirs, queued = Row(rules.route(LEAVE), name=rules.KINDS[LEAVE].route, is_active=1), []
        theirs['transitions'][0]['condition'] = ''
        before = request(LEAVE)
        with mock.patch.object(approvals, 'workflow_of', lambda doctype: theirs), \
                mock.patch.object(fake, 'enqueue', lambda path, **k: queued.append((path, k['doctype'], k['enqueue_after_commit'])), create=True):
            for state, values in ((rules.APPROVED, dict(status='Approved', docstatus=1)), (rules.REJECTED, dict(status='Rejected'))):
                self.by('boss@x').refused('route_changed', approval_routes.hold, later(before, workflow_state=state, **values))
            approval_routes.hold(self.by('ask@x') and later(before, description='x'))   # asking goes on
            self.assertEqual(queued, [(approval_routes.__name__ + '.tell_changed', LEAVE, False)] * 2, 'apart from the refused request')
            alerts = []
            with mock.patch.dict(sys.modules), mock.patch('erpnext_drive_integrations.custom_hr.app_settings.alert', lambda key, *a, **k: alerts.append((key, k['state']))):
                approval_routes.tell_changed(LEAVE)
        self.assertEqual(alerts, [('approval-route-changed-leave-application', 'open')])

    def test_a_route_that_should_be_on_and_is_not_is_told(self):
        ours, name, marks, alerts = Row(rules.route(LEAVE), is_active=1), rules.KINDS[LEAVE].route, {approval_routes.SHOULD_BE_ON + LEAVE: '1'}, {}
        db = types.SimpleNamespace(get_value=lambda doctype, filters, field: active if filters['document_type'] == LEAVE else None, get_global=marks.get)
        said = lambda: tuple(alerts[f'approval-route-{what}-leave-application'] for what in ('changed', 'off'))  # noqa: E731
        with mock.patch.object(fake, 'db', db), mock.patch.object(fake, 'get_doc', lambda *a: ours, create=True), \
                mock.patch('erpnext_drive_integrations.custom_hr.app_settings.alert', lambda key, *a, **k: alerts.update({key: k['state']})):
            for active, expected in ((name, ('resolved', 'resolved')), (None, ('resolved', 'open')), ('Somebody else', ('resolved', 'open'))):
                approval_routes.route_saved()
                self.assertEqual(said(), expected, active)
            active, ours['transitions'][0]['condition'] = name, ''
            approval_routes.look()
            self.assertEqual(said(), ('open', 'resolved'))
            active = None
            marks.clear()   # switched off by the command
            approval_routes.look()
            self.assertEqual(said(), ('resolved', 'resolved'))
        self.assertEqual(len(alerts), 6, 'two for each type')

    def test_the_approver_changes_nothing_of_what_is_booked(self):
        line = Row(expense_type='Travel', amount=500, sanctioned_amount=500, cost_center='C', default_account='Travel')
        tax, advance = Row(account_head='Tax', rate=0, tax_amount=50, cost_center='C'), Row(employee_advance='A-1', allocated_amount=100, advance_account='Adv', reference_type='Payment Entry', reference_name='P-1')
        before = request(CLAIM, cost_center='C', expenses=[line], taxes=[tax], advances=[advance])
        self.by('boss@x')
        for table, row, changes in (('taxes', tax, ('tax_amount', 'cost_center', 'project', 'account_head', 'rate')),
                                    ('advances', advance, ('allocated_amount', 'advance_account', 'reference_type', 'reference_name', 'employee_advance')),
                                    ('expenses', line, ('cost_center', 'default_account', 'project'))):
            for field in changes:
                self.refused('only_the_decision', approval_routes.hold, later(before, **{table: [Row(row, **{field: 5000})]}))
            self.refused('only_the_decision', approval_routes.hold, later(before, **{table: []}))
        self.refused('only_the_decision', approval_routes.hold, later(before, cost_center='D'))
        # With a rate the tax follows what is granted; Frappe HR works it out.
        rated = later(before, taxes=[Row(tax, rate=10, tax_amount=50)])
        approval_routes.hold(later(rated, expenses=[Row(line, sanctioned_amount=300)], taxes=[Row(tax, rate=10, tax_amount=30)]))

    def test_an_import_holds_to_the_same(self):
        fake.flags.in_import = True
        self.by('ask@x').refused('approver_fixed', approval_routes.hold, later(request(LEAVE), leave_approver='other@x'))
        self.refused('not_allowed', approval_routes.hold, later(request(LEAVE), status='Approved'))

    def test_the_approval_field_and_a_submit_go_through_the_route(self):
        for changes in ({'status': 'Approved'}, {'docstatus': 1}, {'status': 'Approved', 'docstatus': 1}, {'workflow_state': rules.APPROVED}):
            self.by('other@x').refused('not_allowed', approval_routes.hold, later(request(LEAVE), **changes))
            self.assertEqual(self.guarded, [])
            self.by('boss@x').refused('not_through_workflow', approval_routes.hold, later(request(LEAVE), **changes))
            self.assertEqual(self.guarded.pop(), ('approve', LEAVE, 'R-1'), 'at a computer this is what sends it to the phone')
        approval_routes.hold(later(request(LEAVE), workflow_state=rules.APPROVED, status='Approved', docstatus=1))
        approval_routes.hold(later(request(LEAVE), workflow_state=rules.REJECTED, status='Rejected'))

    def test_a_claim_marked_as_paid_is_not_approved(self):
        before = request(CLAIM, is_paid=1)
        self.by('boss@x').refused('claim_is_paid', approval_routes.hold, later(before, workflow_state=rules.APPROVED, approval_status='Approved', docstatus=1))
        approval_routes.hold(later(before, workflow_state=rules.REJECTED, approval_status='Rejected'))

    def test_the_approver_does_not_take_it_away(self):
        self.by('boss@x').refused('not_allowed', approval_routes.before_withdraw, request(LEAVE))
        for user in ('ask@x', 'hr@x'):
            approval_routes.before_withdraw(self.by(user) and request(LEAVE))


class WhoIsTold(Site):
    def test_nobody_named_only_the_hr_managers_who_may_open_it(self):
        with mock.patch.object(approval_routes, '_holders', lambda role: ['hr2@x', 'hr@x']), \
                mock.patch.object(fake, 'has_permission', lambda *a, user=None, **k: user == 'hr@x', create=True):
            self.assertEqual(approval_routes.deciders(request(LEAVE, leave_approver=None)), ['hr@x'])

    def test_only_who_can_decide_and_the_right_with_it(self):
        told, shared, share = [], [], types.ModuleType('frappe.share')
        share.add_docshare = lambda *a, **k: shared.append((a[2], k['write'], k['submit']))
        # The right of the approver before is taken away whoever saves, so without a check of the saver's own rights.
        delete = lambda what, name, ignore_permissions=False, flags=None: shared.append((what, name, ignore_permissions))  # noqa: E731
        with mock.patch.object(service, 'notify', lambda users, *a, **k: told.append(list(users)) or list(users)), \
                mock.patch.object(service, 'close_others', lambda doctype, name, keep: told.append(('only', list(keep)))), \
                mock.patch.object(fake, 'has_permission', lambda *a, **k: False, create=True), \
                mock.patch.object(fake, 'delete_doc', delete, create=True), \
                mock.patch.object(fake, 'share', share, create=True), mock.patch.dict(sys.modules, {'frappe.share': share}):
            before = request(SHIFT)
            self.by('hr@x')
            approval_routes.hold(later(before, approver='other@x'))
            approval_routes.after_save(later(before, approver='other@x'))
        self.assertEqual(told, [('only', ['other@x']), ['other@x']])
        self.assertEqual(shared, [('DocShare', 'share of boss@x', True), ('other@x', 1, 1)])

    def test_frappes_own_record_tells_nobody_for_these_types(self):
        told = []
        action = Row(status='Open', reference_doctype=LEAVE, reference_name='R-1', permitted_roles=[Row(role='Leave Approver')])
        with mock.patch.object(service, 'notify', lambda *a, **k: told.append(a)):
            events.on_workflow_action(action)
        self.assertEqual(told, [])

    def test_a_computer_stops_waiting_once_the_document_moved_on(self):
        closed = []
        fake.get_cached_value = lambda *a: 'workflow_state'
        app.workflow_module.get_workflow_name = lambda doctype: 'PO Approval'
        with mock.patch.object(service, 'resolve', lambda *a: None), \
                mock.patch.object(phone_requests, 'closed', lambda *a: closed.append(a)):
            before = Doc(None, doctype='Purchase Order', name='PO-1', workflow_state='Pending')
            events.on_document_update(later(before))
            self.assertEqual(closed, [], 'saved, not decided')
            events.on_document_update(later(before, workflow_state='Approved'))
        self.assertEqual(closed, [('Purchase Order', 'PO-1')])

    def test_an_update_marks_an_untouched_route_and_never_stops_a_migrate(self):
        marks, logged, undone, looked = {}, [], [], []
        stored = {kind.route: Row(rules.route(doctype)) for doctype, kind in rules.KINDS.items()}
        stored[rules.KINDS[SHIFT].route]['transitions'][0]['condition'] = '1'   # changed by hand, and it has no mark
        db = types.SimpleNamespace(exists=lambda doctype, name: name in stored, savepoint=lambda name: None, get_global=marks.get,
                                   set_global=marks.__setitem__, rollback=lambda save_point: undone.append(save_point))
        with mock.patch.object(fake, 'db', db), mock.patch.object(fake, 'get_doc', lambda doctype, name: stored[name], create=True), \
                mock.patch.object(fake, 'log_error', lambda title, **k: logged.append(title), create=True), \
                mock.patch.object(approval_routes, '_fresh', lambda doctype: None), mock.patch.object(approval_routes, 'look', lambda: looked.append(1)):
            approval_routes.bring_up_to_date()
            right = {approval_routes.WRITTEN + doctype: rules.fingerprint(rules.route(doctype)) for doctype in (LEAVE, CLAIM)}
            self.assertEqual((marks, logged, looked), (right, [], [1]))
            for broken in ('_changed', '_untouched', 'look'):
                logged.clear(), undone.clear(), looked.clear()
                with mock.patch.object(approval_routes, broken, mock.Mock(side_effect=ValueError('broken on purpose'))):
                    approval_routes.bring_up_to_date()
                times = {'_changed': 3, '_untouched': 1, 'look': 0}[broken]
                self.assertEqual((len(undone), len(logged), len(looked)), (times, times or 1, int(broken != 'look')), broken)

    def test_a_claim_with_an_advance_can_be_rejected(self):
        class Theirs:
            doctype, docstatus, asked = CLAIM, 0, 0
            get = lambda self, field: self.approval_status  # noqa: E731
            round_floats_in = set_base_fields_amount = lambda self, *a: None  # noqa: E731

            def validate_total_advance_amount(self, precision):
                self.asked += 1
        doc = type('Both', (approval_routes.OneNotice, Theirs), {})()
        for status, docstatus, on, asked in (('Rejected', 0, True, 0), ('Approved', 0, True, 1), ('Draft', 0, True, 1), ('Rejected', 1, True, 1), ('Rejected', 0, False, 1)):
            doc.approval_status, doc.docstatus, doc.asked, self.on = status, docstatus, 0, {CLAIM} if on else set()
            doc.validate_total_advance_amount(2)
            self.assertEqual(doc.asked, asked, (status, docstatus, on))

    def test_frappe_hr_does_not_tell_the_approver_a_second_time(self):
        class Theirs:
            doctype, sent = LEAVE, 0

            def notify_approver(self):
                self.sent += 1

            notify_leave_approver = notify_approver
        doc = type('Both', (approval_routes.OneNotice, Theirs), {})()
        doc.notify_approver(), doc.notify_leave_approver()
        self.assertEqual(doc.sent, 0)
        self.on = set()
        doc.notify_approver(), doc.notify_leave_approver()
        self.assertEqual(doc.sent, 2)


if __name__ == '__main__':
    unittest.main()
