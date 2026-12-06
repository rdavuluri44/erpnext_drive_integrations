"""custom-hr: teams by department, the HR Exec and the HR Head, team requests, the approval screen, no manual face
removal (P159; owner, 1 December 2026).

- Roles: the HR Head is HR Manager (every project); an HR Exec is HR User named "HR Exec" on a project's member list
  (that project only). A project manager is never the project's HR Exec; an HR Exec may also be a supervisor.
- Teams are per ERPNext department. A supervisor or engineer marks their own team and, flagged for the project
  manager, another team's worker of their departments; never another department. Such a mark is a normal face mark,
  not a hand mark, and is never approved without the project manager.
- Team setups and changes are requests by the HR Exec (the HR Head, the admin), decided by whom the approval screen
  names; never by the person who asked. Nothing moves directly.
- Attendance approval and face registration confirmations are the project manager's alone, fixed in the code.
- No face is removed by hand; it goes when the employee's status becomes Left.

The rules run on plain values (approval_rules.py); the services run for real (teams, service, access, face_service,
face_sync) with Frappe and the records faked (the harness of test_custom_hr_face_rules.py). Each test fails without
the code it names. The live part runs on the test site.
"""
import ast
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))  # the bench has a top-level `tests` package of its own, which wins over ours
from test_custom_hr_face_rules import Base, Doc, NOW, Row  # noqa: E402

HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'


def source(module, name):
    text = (HR / f'{module}.py').read_text(encoding='utf-8')
    node = next(n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(text, node)


def doctype(name):
    return json.loads((HR / 'doctype' / name / f'{name}.json').read_text(encoding='utf-8'))


class More(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import access, approval_rules, teams
        cls.m.access, cls.m.rules, cls.m.teams = access, approval_rules, teams


# ---------- the approval screen ----------

class ApprovalScreen(More):
    def test_the_items_their_defaults_and_what_is_fixed(self):
        r = self.m.rules
        self.assertEqual(r.settings({}), {'team_setup': 'Either', 'team_change': 'Either', 'away_check_in': 'HR Head',
                                          'supervisor_review': 'Either', 'no_location_review': 'Either'})
        self.assertEqual({k for k, _, who in r.FIXED}, {'attendance', 'face_registration'})
        self.assertTrue(all(who == 'Project manager' for _, _, who in r.FIXED), 'the project manager alone')
        self.assertNotIn('attendance', r.DEFAULTS, 'attendance is not on the screen')

    def test_every_item_always_has_an_approver(self):
        r = self.m.rules
        self.assertEqual(r.settings({'team_change_approver': ''})['team_change'], 'Either', 'empty: the default')
        for bad in ('Nobody', 'None', 'No approval', 'Admin'):
            with self.assertRaises(self.m.domain.RuleError) as caught:
                r.settings({'team_setup_approver': bad})
            self.assertEqual(caught.exception.code, 'approver_unknown')
        self.assertFalse(r.may_decide('Nobody', True, True), 'an unknown value lets nobody decide')

    def test_who_decides_for_each_setting(self):
        r = self.m.rules
        self.assertEqual([r.may_decide('Project manager', pm, hr) for pm, hr in ((1, 0), (0, 1), (0, 0))],
                         [True, False, False])
        self.assertEqual([r.may_decide('HR Head', pm, hr) for pm, hr in ((1, 0), (0, 1))], [False, True])
        self.assertEqual([r.may_decide('Either', pm, hr) for pm, hr in ((1, 0), (0, 1), (0, 0))], [True, True, False])

    def test_the_settings_doctype_is_the_admins_logged_and_checked_on_save(self):
        data = doctype('field_approval_settings')
        fields = {f['fieldname']: f for f in data['fields']}
        self.assertEqual((data['issingle'], data['track_changes']), (1, 1), 'every change is logged')
        for key, _, default in self.m.rules.ITEMS:
            field = fields[f'{key}_approver']
            self.assertEqual((field['fieldtype'], field['options'], field['default'], field['reqd']),
                             ('Select', 'Project manager\nHR Head\nEither', default, 1), key)
        self.assertEqual([p['role'] for p in data['permissions'] if p.get('write')], ['System Manager'])
        controller = (HR / 'doctype/field_approval_settings/field_approval_settings.py').read_text(encoding='utf-8')
        self.assertIn('approval_rules.settings(stored)', controller)

    def test_a_stored_value_written_around_the_form_gives_way_to_the_default(self):
        t, f = self.m.teams, self.frappe
        f.db.get_singles_dict = lambda doctype, cast=False: {'away_check_in_approver': 'Anyone'}
        self.assertEqual(t.settings()['away_check_in'], 'HR Head')
        f.db.get_singles_dict = lambda doctype, cast=False: {'away_check_in_approver': 'Project manager'}
        self.assertEqual(t.settings()['away_check_in'], 'Project manager')


# ---------- roles ----------

class Roles(More):
    def test_the_hr_head_sees_every_site_but_is_no_project_manager_there(self):
        a, f = self.m.access, self.frappe
        f.roles = {'hrh@x': {'HR Manager'}}
        f.get_all = lambda doctype, **kw: ['S1', 'S2'] if doctype == 'Field Site' else []
        f.db.sql = lambda *a, **k: []
        self.assertTrue(a.is_hr_head('hrh@x'))
        self.assertEqual(a.site_ids('hrh@x'), ['S1', 'S2'])
        self.assertEqual(a.site_ids('hrh@x', 'HR Exec'), ['S1', 'S2'])
        for role in ('Approver', 'Supervisor', 'Verifier'):
            self.assertEqual(a.site_ids('hrh@x', role), [], role)

    def test_attendance_is_approved_by_the_project_manager_member_only(self):
        a = self.m.access
        seen = []
        self.patch(a, 'has_membership', lambda site, user, member_role, user_role: seen.append(
            (site, member_role)) or user == 'pm@x')
        entry = Row(site='S1', state='Submitted', verification_required=0)
        self.assertTrue(a.approval_access(entry, 'pm@x'))
        self.assertFalse(a.approval_access(entry, 'Administrator'), 'not the admin')
        self.assertEqual(seen[-1], ('S1', 'Approver'))
        self.assertNotIn('site_access', source('access', 'approval_access').split('"""')[2])

    def test_a_project_manager_is_never_the_projects_hr_exec_but_an_hr_exec_may_supervise(self):
        d = self.m.domain
        rows = [Row(user='p@x', team_role='Approver', enabled=1), Row(user='p@x', team_role='HR Exec', enabled=1),
                Row(user='h@x', team_role='HR Exec', enabled=1), Row(user='h@x', team_role='Supervisor', enabled=1)]
        self.assertEqual(d.project_managers_who_mark(rows), ['p@x'])

    def test_the_member_row_names_the_hr_exec_and_the_department(self):
        data = doctype('field_site_member')
        fields = {f['fieldname']: f for f in data['fields']}
        self.assertEqual(fields['team_role']['options'].split('\n'),
                         ['Supervisor', 'Approver', 'Staff', 'Verifier', 'HR Exec'])
        self.assertEqual((fields['department']['fieldtype'], fields['department']['options']), ('Link', 'Department'))
        self.assertIn('department', data['field_order'])
        guards = source('guards', 'validate') if False else (HR / 'guards.py').read_text(encoding='utf-8')
        self.assertIn("member.team_role=='HR Exec'", guards)
        self.assertIn("{'HR User','HR Manager'}", guards)
        self.assertIn("pair=(member.user,member.team_role,member.get('department') if marks else None)", guards)

    def test_who_asks_for_teams_and_registers_faces(self):
        t, f = self.m.teams, self.frappe
        f.roles = {'hrx@x': {'HR User'}, 'hrh@x': {'HR Manager'}, 'sm@x': {'System Manager'}, 'hru@x': {'HR User'},
                   'pmhr@x': {'HR Manager'}}
        self.patch(t, 'is_hr_exec', lambda site, user: (site, user) == ('S1', 'hrx@x'))
        self.patch(t, 'project_manager_anywhere', lambda user: user == 'pmhr@x')
        self.assertEqual([u for u in ('hrx@x', 'hrh@x', 'sm@x', 'hru@x', 'pmhr@x', 'sup@x') if t.may_request('S1', u)],
                         ['hrx@x', 'hrh@x', 'sm@x'])
        self.assertFalse(t.may_request('S2', 'hrx@x'), 'another project')
        self.assertIs(t.may_register_at, t.may_request, 'the same people register faces')

    def test_the_desk_list_of_team_requests_follows_the_projects(self):
        t, a, f = self.m.teams, self.m.access, self.frappe
        f.roles = {'hrh@x': {'HR Manager'}, 'sm@x': {'System Manager'}, 'hrx@x': {'HR User'}}
        f.db.escape = lambda value: f"'{value}'"
        self.patch(a, 'member_site_ids', lambda user, role=None: ['S1'] if user == 'pm@x' else [])
        self.patch(t, 'hr_exec_sites', lambda user: ['S2'] if user == 'hrx@x' else [])
        self.assertEqual((t.request_query('hrh@x'), t.request_query('sm@x')), ('', ''))
        self.assertIn("IN ('S1')", t.request_query('pm@x'))
        self.assertIn("IN ('S2')", t.request_query('hrx@x'))
        self.assertEqual(t.request_query('sup@x'), "`tabField Team Request`.`requested_by`='sup@x'")
        self.assertTrue(t.request_permission(Row(site='S1', requested_by='x'), 'read', 'pm@x'))
        self.assertFalse(t.request_permission(Row(site='S2', requested_by='x'), 'read', 'pm@x'))
        self.assertFalse(t.request_permission(Row(site='S1', requested_by='x'), 'write', 'hrh@x'), 'never edited')
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        self.assertIn('"Field Team Request": "erpnext_drive_integrations.custom_hr.teams.request_query"', hooks)


# ---------- marking by department ----------

class Departments(More):
    def test_the_scope_of_a_mark(self):
        r = self.m.rules
        self.assertEqual(r.mark_scope(True, 'Civil', {'Civil'}), 'own', 'their own team, as before')
        self.assertEqual(r.mark_scope(True, 'Civil', set()), 'own', 'a row without a department: as before')
        self.assertEqual(r.mark_scope(True, None, {'Civil'}), 'own')
        with self.assertRaises(self.m.domain.RuleError) as caught:  # review H1: the department changed since
            r.mark_scope(True, 'Mechanical', {'Civil'})
        self.assertEqual(caught.exception.code, 'other_department')
        self.assertEqual(r.mark_scope(False, 'Civil', {'Civil', 'Survey'}), 'other_team')
        with self.assertRaises(self.m.domain.RuleError) as caught:
            r.mark_scope(False, 'Crusher', {'Civil'})
        self.assertEqual(caught.exception.code, 'other_department')
        for worker, marker in ((None, {'Civil'}), ('Civil', set()), (None, set())):
            with self.assertRaises(self.m.domain.RuleError) as caught:
                r.mark_scope(False, worker, marker)
            self.assertEqual(caught.exception.code, 'not_your_team', (worker, marker))

    def test_the_departments_a_person_marks_for(self):
        t, f = self.m.teams, self.frappe
        asked = []
        f.get_all = lambda doctype, filters=None, pluck=None, **kw: asked.append(filters) or ['Civil', None, 'Survey']
        self.assertEqual(t.marking_departments('S1', 'sup@x'), {'Civil', 'Survey'})
        self.assertEqual(asked[0]['team_role'], ['in', ['Supervisor', 'Verifier']])
        self.assertEqual(asked[0]['enabled'], 1)

    def test_capture_flags_another_teams_worker_and_never_counts_it_as_a_hand_mark(self):
        capture = source('service', 'capture')
        self.assertIn('approval_rules.mark_scope,can_capture_own_team or can_capture_subteam', capture)
        self.assertIn('other_team_mark=cint(other_team)', capture)
        self.assertIn('verification_required=0 if other_team else', capture)
        self.assertIn("stop('Another supervisor has already recorded this worker for the shift.','already_marked')",
                      capture)
        # The hand-marking count follows how the worker was chosen (chosen_by), never other_team.
        self.assertNotIn('other_team', source('service', 'hand_marked'))
        self.assertNotIn('other_team', source('service', 'team_mark_rules'))

    def test_such_a_mark_goes_straight_to_the_project_manager_and_is_never_approved_without_them(self):
        s, f = self.m.service, self.frappe
        f.db.get_value = lambda *a, **k: 0  # a site that needs no approval
        self.patch(s, 'hr_attendance', lambda doc: self.fail('approved without the project manager'))
        self.assertFalse(s.approve_without_review(Doc(site='S1', other_team_mark=1, captured_offline=0)))
        submit = source('service', 'submit_entry')
        self.assertIn('engineer_capture = not other_team and (doc.captured_by != doc.responsible_supervisor', submit)
        self.assertIn('doc.verification_required = 0 if other_team else', submit)

    def test_the_team_screen_lists_the_departments_workers_flagged(self):
        team = source('api', 'team')
        self.assertIn('OR e.department IN %(departments)s', team)
        self.assertIn('row.other_team = bool(not row.can_capture and marks_here and row.department', team)
        self.assertIn('row.team_request_pending = row.employee in waiting', team)
        approvals = source('api', 'approvals')
        self.assertIn("'other_team_mark', 'responsible_supervisor'", approvals)
        entry = doctype('field_attendance_entry')
        field = next(x for x in entry['fields'] if x['fieldname'] == 'other_team_mark')
        self.assertEqual((field['fieldtype'], field['read_only']), ('Check', 1))
        self.assertIn('other_team_mark', entry['field_order'])


# ---------- team requests ----------

class Requests(More):
    def setUp(self):
        super().setUp()
        t, s, f = self.m.teams, self.m.service, self.frappe
        f.session.user = 'hrx@x'
        f.roles = {'hrx@x': {'HR User'}, 'hrh@x': {'HR Manager'}, 'pm@x': {'Field Attendance Approver'}}
        self.patch(t, 'require_user', lambda: f.session.user)
        self.patch(t, 'may_request', lambda site, user: user in ('hrx@x', 'hrh@x'))
        self.patch(t, 'is_project_manager', lambda site, user: user == 'pm@x')
        self.patch(t, 'eligible_supervisor', lambda site, user: user in ('sup@x', 'sup2@x', 'mech@x'))
        self.departments = {'sup@x': {'Civil'}, 'sup2@x': {'Civil'}, 'mech@x': {'Mechanical'}}
        self.patch(t, 'marking_departments', lambda site, user: self.departments.get(user, set()))
        self.patch(t, 'approvers_for', lambda item, site: ['pm@x', 'hrh@x'])
        self.patch(t, 'pending_for', lambda employee: self.pending)
        self.pending, self.base = None, None
        self.worker = Row(name='EMP-1', company='C', employee_name='Asha', department='Civil')
        self.patch(s, 'lock_employee', lambda employee: self.worker)
        self.site = Row(name='S1', company='C', enabled=1)
        self.patch(s, 'lock_doc', lambda doctype, name: self.site if doctype == 'Field Site' else self.docs[name])
        self.docs, self.saved, self.told, self.events, self.enrolled = {}, [], [], [], []
        self.patch(s, 'save', lambda doc: self.saved.append(doc) or doc)
        self.patch(s, 'notify', lambda user, title, doc=None: self.told.append((user, title)))
        self.patch(s, 'event', lambda *a: self.events.append(a))
        self.patch(s, 'enroll_employee', lambda *a, **k: self.enrolled.append((a, k)))
        f.db.exists = lambda doctype, name=None, **k: doctype == 'Field Site'
        f.db.sql = lambda *a, **k: []

        def get_value(doctype, filters=None, fields=None, **k):
            if doctype == 'Field Worker Assignment':
                if isinstance(fields, list):
                    return self.base
                return self.base.name if self.base else None
            if doctype == 'Field Team Request':
                return 'EMP-1'
            if doctype == 'Employee':
                return 'Civil'
            return None
        f.db.get_value = get_value

        class Request(Doc):
            def as_dict(self):
                return dict(self)
        self.Request = Request
        f.get_doc = lambda values, name=None: Request(values) if isinstance(values, dict) else self.docs[name]

    def ask(self, supervisor='sup@x', user=None):
        if user:
            self.frappe.session.user = user
        return self.m.teams.request(['EMP-1'], 'S1', supervisor, 'joins the civil gang')[0]

    def test_a_first_team_and_a_change_are_asked_for_and_nothing_moves(self):
        first = self.ask()
        self.assertEqual((first['kind'], first['state'], first['new_supervisor'], first['department']),
                         ('Setup', 'Pending', 'sup@x', 'Civil'))
        self.assertEqual(self.told, [('pm@x', 'A new worker’s team needs your approval'),
                                     ('hrh@x', 'A new worker’s team needs your approval')])
        self.base = Row(name='FWA-1', site='S1', supervisor='sup@x')
        change = self.ask('sup2@x')
        self.assertEqual((change['kind'], change['current_supervisor']), ('Change', 'sup@x'))
        self.assertEqual((self.enrolled, self.events), ([], []), 'nothing is assigned or moved by asking')

    def test_only_the_hr_exec_the_hr_head_or_the_admin_ask(self):
        for user in ('pm@x', 'sup@x'):
            self.assertEqual(self.code(lambda: self.ask(user=user)), 'not_allowed', user)

    def test_teams_never_cross_departments(self):
        self.assertEqual(self.code(lambda: self.ask('mech@x')), 'other_department')
        self.worker['department'] = None
        self.assertEqual(self.code(lambda: self.ask()), 'no_department')
        self.worker['department'] = 'Civil'
        self.base = Row(name='FWA-1', site='S1', supervisor='sup@x')
        self.assertEqual(self.code(lambda: self.ask('sup@x')), 'same_team')
        self.assertEqual(self.code(lambda: self.ask('stranger@x')), 'supervisor_needed')

    def test_one_request_waits_at_a_time(self):
        self.pending = Row(name='TR-0', site='S1', new_supervisor='sup2@x', kind='Change')
        self.assertEqual(self.code(lambda: self.ask()), 'request_pending')

    def request(self, kind='Change', requested_by='hrx@x', **more):
        values = dict(name='TR-1', site='S1', employee='EMP-1', kind=kind, current_supervisor='sup@x',
                      new_supervisor='sup2@x', state='Pending', requested_by=requested_by, revision=1,
                      machine_required=0)
        values.update(more)
        doc = self.Request(values)
        self.docs['TR-1'] = doc
        return doc

    def decide(self, user, decision='Approve', version=1):
        self.frappe.session.user = user
        return self.m.teams.decide('TR-1', decision, '', version)

    def test_the_approver_the_screen_names_decides_never_the_one_who_asked(self):
        self.request(requested_by='hrh@x')
        self.assertEqual(self.code(lambda: self.decide('hrh@x')), 'own_request', 'even the HR Head')
        self.assertEqual(self.code(lambda: self.decide('sup@x')), 'not_allowed')
        self.assertEqual(self.code(lambda: self.decide('pm@x', version=7)), 'changed')
        self.assertEqual(self.code(lambda: self.decide('pm@x', version=None)), 'version_needed', 'review L3')
        self.base = Row(name='FWA-1', site='S1', supervisor='sup@x', machine_required=0)
        self.docs['FWA-1'] = self.base
        self.docs['S1'] = self.site
        self.patch(self.m.service, 'lock_doc', lambda doctype, name: self.docs[name])
        self.frappe.get_all = lambda *a, **k: []
        answer = self.decide('pm@x', version=1)
        self.assertEqual((answer['state'], answer['decided_by'], answer['version']), ('Approved', 'pm@x', 2))
        self.assertEqual(self.base.supervisor, 'sup2@x', 'approved: the team changes at once')
        self.assertEqual(self.events[0][2:4], ('sup@x', 'sup2@x'), 'the history keeps the move')
        self.assertEqual(self.code(lambda: self.decide('pm@x', version=2)), 'already_decided')

    def test_a_first_team_is_made_when_approved_and_a_rejection_changes_nothing(self):
        self.request(kind='Setup', current_supervisor=None)
        self.frappe.roles['hrh@x'] = {'HR Manager'}
        answer = self.decide('hrh@x')
        self.assertEqual(answer['state'], 'Approved')
        self.assertEqual(self.enrolled[0][0][:3], ('EMP-1', 'S1', 'sup2@x'))
        self.assertEqual(self.enrolled[0][1], {'initial': True})
        self.request()
        self.assertEqual(self.decide('pm@x', 'Reject')['state'], 'Rejected')
        self.assertEqual(len(self.enrolled), 1)

    def test_the_calls_and_the_record(self):
        api = (HR / 'api.py').read_text(encoding='utf-8')
        for line in ("@frappe.whitelist(methods=['POST'])\ndef team_request(payload):",
                     "@frappe.whitelist(methods=['GET'])\ndef team_requests(site=None,state=None):",
                     "@frappe.whitelist(methods=['POST'])\ndef team_request_decide(name,decision,remarks='',version=None,request_id=None):",
                     "@frappe.whitelist(methods=['GET'])\ndef approval_settings():",
                     "request_log.once('team_request_decide',request_id,"):
            self.assertIn(line, api)
        data = doctype('field_team_request')
        self.assertEqual(data['track_changes'], 1)
        for p in data['permissions']:
            self.assertFalse(p.get('write') or p.get('create') or p.get('delete'), 'only through Field Attendance')
        controller = (HR / 'doctype/field_team_request/field_team_request.py').read_text(encoding='utf-8')
        self.assertIn('class FieldTeamRequest(ControlledDocument):', controller)

    def test_no_direct_moves_and_the_employee_record_only_asks(self):
        transfer = source('service', 'transfer')
        self.assertIn("'shift_moves_off'", transfer)
        self.assertIn('teams.request(employees,site,destination,remarks)', transfer)
        self.assertNotIn('save(base)', transfer)
        guards = (HR / 'guards.py').read_text(encoding='utf-8')
        self.assertNotIn('enroll_employee(', guards, 'the employee record never assigns a team directly')
        self.assertEqual(guards.count('teams.request_initial('), 2)
        self.assertIn('teams.request(sorted(set(data(employees))),site,supervisor', source('api', 'enroll'))
        self.assertIn("'no_team'", source('service', 'assignment'))

    def test_hr_attendance_by_hand_is_blocked_for_a_managed_worker_without_a_team_too(self):
        validate = source('guards', 'validate_attendance')
        self.assertIn("frappe.db.get_value('Employee',doc.employee,'custom_field_attendance_required')", validate)


# ---------- the away check-in, faces ----------

class AwayCheckInAndFaces(More):
    def test_the_screen_names_who_confirms_a_project_managers_away_check_in(self):
        s, t, f = self.m.service, self.m.teams, self.frappe
        f.roles = {'hrh@x': {'HR Manager'}, 'pm2@x': {'Field Attendance Approver'}, 'sm@x': {'System Manager'}}
        self.patch(t, 'is_project_manager', lambda site, user: user == 'pm2@x')
        self.assertEqual([u for u in ('hrh@x', 'pm2@x', 'sm@x') if s.may_confirm_away('S1', u)], ['hrh@x'])
        f.db.get_singles_dict = lambda doctype, cast=False: {'away_check_in_approver': 'Either'}
        self.assertEqual([u for u in ('hrh@x', 'pm2@x', 'sm@x') if s.may_confirm_away('S1', u)], ['hrh@x', 'pm2@x'])

    def test_a_face_is_removed_only_when_the_employee_leaves(self):
        fs, f = self.m.fs, self.frappe
        removed = []
        f.db.exists = lambda *a, **k: True
        self.patch(fs, 'delete_templates', lambda employee: removed.append(employee))
        self.patch(fs, 'end_consent', lambda *a, **k: removed.append(a[3] if len(a) > 3 else None))
        for status in ('Inactive', 'Suspended', 'Active'):
            fs.on_employee_update(Row(name='EMP-1', status=status))
        self.assertEqual(removed, [], 'kept while the employee has not left')
        fs.on_employee_update(Row(name='EMP-1', status='Left'))
        self.assertEqual(removed, ['EMP-1', 'employment_ended'])

    def test_face_withdraw_is_refused_for_everyone(self):
        fs, f = self.m.fs, self.frappe
        f.roles = {'hrh@x': {'HR Manager'}, 'sm@x': {'System Manager'}}
        for user in ('hrh@x', 'sm@x', 'Administrator'):
            self.patch(fs, 'require_user', lambda u=user: u)
            self.assertEqual(self.code(lambda: fs.withdraw('EMP-1', 'employment_ended')), 'no_manual_removal', user)
        self.assertIn('no_manual_removal', self.m.offline.CODES)

    def test_a_registration_is_confirmed_by_the_project_manager_member_only(self):
        fs, t = self.m.fs, self.m.teams
        self.patch(fs, 'worker_site', lambda employee: 'S1')
        self.patch(t, 'is_project_manager', lambda site, user: user == 'pm@x')
        self.assertTrue(fs.may_confirm('EMP-1', 'pm@x', 'hrx@x'))
        self.assertFalse(fs.may_confirm('EMP-1', 'Administrator', 'hrx@x'), 'not the admin')

    def test_a_new_workers_face_is_registered_at_the_site_of_the_team_that_waits(self):
        fs, t, f = self.m.fs, self.m.teams, self.frappe
        f.db.get_value = lambda *a, **k: None
        self.patch(t, 'setup_site', lambda employee: 'S1')
        self.assertEqual(fs.worker_site('EMP-NEW'), 'S1')


# ---------- G4: a deleted member row ----------

class DeletedRow(More):
    def test_the_time_a_supervisors_row_was_deleted_comes_from_the_sites_history(self):
        sync, f = self.m.sync, self.frappe
        versions = [Row(creation='2026-12-01 08:00:00', data=json.dumps({'removed': [
                        ['members', {'user': 'sup@x', 'team_role': 'Supervisor'}]]})),
                    Row(creation='2026-11-30 08:00:00', data=json.dumps({'removed': [
                        ['members', {'user': 'sup@x', 'team_role': 'Approver'}]]})),
                    Row(creation='2026-11-29 08:00:00', data='not json')]
        f.get_all = lambda doctype, **kw: versions if doctype == 'Version' else []
        self.assertEqual(str(sync.row_deleted_at('S1', 'sup@x')), '2026-12-01 08:00:00')
        self.assertIsNone(sync.row_deleted_at('S1', 'other@x'))
        self.assertIn('row_deleted_at(site.name, user)', source('face_sync', 'removal_bound'))
        self.assertIn('not row_deleted_at(site_name, user)', source('face_sync', 'removed_from'))


# ---------- the review of P159 (behaviour) ----------

class EmployeeRecord(More):
    """H1 (a department change), H2 (the employee form asks only for whom may ask), M1 (Left), L9 (deleting)."""

    def setUp(self):
        super().setUp()
        t, s, f = self.m.teams, self.m.service, self.frappe
        f.session.user = 'hrx@x'
        self.before = Row(department='Civil', status='Active')
        self.base = Row(site='S1', supervisor='sup@x')
        self.pending = None
        self.departments = {'sup@x': {'Civil'}}

        def get_value(doctype, filters=None, fields=None, as_dict=False, **k):
            if doctype == 'Employee':
                return self.before
            if doctype == 'Field Worker Assignment':
                return self.base
            return None
        f.db.get_value = get_value
        self.patch(t, 'pending_for', lambda employee: self.pending)
        self.patch(t, 'marking_departments', lambda site, user: self.departments.get(user, set()))
        self.patch(t, 'is_hr_exec', lambda site, user: (site, user) == ('S1', 'hrx@x'))
        self.patch(s, 'stop', lambda message, code='refused', exc=None: (_ for _ in ()).throw(
            self.m.domain.RuleError(message, code)))

    def employee(self, **kw):
        values = dict(name='EMP-1', status='Active', department='Civil', custom_field_attendance_required=1)
        values.update(kw)
        doc = Doc(values)
        doc.is_new = lambda: False
        doc.flags = Row()
        return doc

    def test_a_department_changes_only_to_one_the_supervisor_marks_for(self):
        check = self.m.teams.check_employee_change
        self.assertEqual(self.code(lambda: check(self.employee(department='Mechanical'))), 'other_department')
        self.departments['sup@x'] = {'Civil', 'Mechanical'}
        self.assertIsNone(self.code(lambda: check(self.employee(department='Mechanical'))))

    def test_no_department_change_while_a_team_request_waits(self):
        self.pending = Row(name='TR-1', site='S1')
        self.departments['sup@x'] = {'Civil', 'Mechanical'}
        self.assertEqual(self.code(lambda: self.m.teams.check_employee_change(self.employee(department='Mechanical'))),
                         'request_pending')

    def test_only_the_hr_exec_the_hr_head_or_the_admin_sets_a_field_worker_to_left(self):
        check, f = self.m.teams.check_employee_change, self.frappe
        f.roles = {'hrh@x': {'HR Manager'}, 'sm@x': {'System Manager'}, 'pm@x': {'Field Attendance Approver'}}
        for user, allowed in (('hrx@x', True), ('hrh@x', True), ('sm@x', True), ('pm@x', False), ('clerk@x', False)):
            f.session.user = user
            self.assertEqual(self.code(lambda: check(self.employee(status='Left'))) is None, allowed, user)

    def test_leaving_ends_the_team_closes_requests_and_tells_the_pm_and_the_hr_head(self):
        t, s, f = self.m.teams, self.m.service, self.frappe
        base = Doc(name='FWA-1', site='S1', supervisor='sup@x')
        request = Doc(name='TR-1', site='S1', state='Pending', revision=1)
        self.patch(s, 'lock_doc', lambda doctype, name: base if doctype == 'Field Worker Assignment' else request)
        events, deleted, told, cleared = [], [], [], []
        self.patch(s, 'event', lambda *a: events.append(a))
        self.patch(s, 'save', lambda doc: doc)
        self.patch(s, 'notify', lambda user, title, doc=None: told.append((user, title)))
        self.patch(t, 'site_project_managers', lambda site: ['pm@x'])
        self.patch(t, 'hr_heads', lambda: ['hrh@x'])
        f.db.get_value = lambda doctype, filters=None, field=None, **k: 'FWA-1'
        f.db.set_value = lambda doctype, name, values, **k: cleared.append(values)
        f.get_all = lambda doctype, **kw: ['TR-1'] if doctype == 'Field Team Request' else []
        f.delete_doc = lambda doctype, name, **kw: deleted.append((doctype, name))
        t.on_employee_left(self.employee(status='Left'))
        self.assertEqual(deleted, [('Field Worker Assignment', 'FWA-1')])
        self.assertEqual(events[0][2:4], ('sup@x', None), 'the history keeps the end of the team')
        self.assertEqual((request.state, request.decision_remarks), ('Closed', 'Closed: the employee left'))
        self.assertEqual(cleared[0], {'custom_field_initial_site': None, 'custom_field_initial_supervisor': None},
                         'a rehire is a new onboarding: a new first team')
        self.assertEqual(sorted(u for u, _ in told), ['hrh@x', 'pm@x'])
        self.assertTrue(all('left' in title and 'EMP' not in title for _, title in told))

    def test_the_employee_form_asks_only_for_whom_may_ask(self):
        t, f = self.m.teams, self.frappe
        self.patch(t, 'may_request', lambda site, user: user == 'hrx@x')
        f.db.exists = lambda *a, **k: False
        asked = []
        self.patch(t, 'request', lambda *a, **k: asked.append((a, k)) or [{'name': 'TR-1'}])
        f.session.user = 'hrx@x'
        self.assertEqual(t.request_initial('EMP-1', 'S1', 'sup@x'), {'name': 'TR-1'})
        self.assertEqual(asked[0][1]['actor'], 'hrx@x', 'asked as the person saving the record')

    def test_someone_who_may_not_ask_is_refused_on_the_employee_form(self):
        t, f = self.m.teams, self.frappe
        f.session.user = 'clerk@x'
        f.db.exists = lambda *a, **k: False
        self.patch(t, 'require_user', lambda: 'clerk@x')
        self.patch(t, 'may_request', lambda site, user: False)
        self.assertEqual(self.code(lambda: t.request_initial('EMP-1', 'S1', 'sup@x')), 'not_allowed')

    def test_a_record_with_a_face_is_deleted_only_once_the_employee_left(self):
        fs, f = self.m.fs, self.frappe
        f.db.exists = lambda *a, **k: True
        self.patch(fs, 'delete_templates', lambda e: None)
        self.patch(fs, 'end_consent', lambda *a, **k: None)
        self.assertEqual(self.code(lambda: fs.on_employee_trash(Row(name='EMP-1', status='Active'))), 'not_allowed')
        self.assertIsNone(self.code(lambda: fs.on_employee_trash(Row(name='EMP-1', status='Left'))))


class Administrator(More):
    """M2: Frappe answers every role for Administrator; Administrator approves nothing here."""

    def test_administrator_is_no_hr_head_project_manager_or_hr_exec(self):
        a, t, f = self.m.access, self.m.teams, self.frappe
        f.get_roles = lambda user=None: {'HR Manager', 'HR User', 'Field Attendance Approver', 'System Manager'}
        f.db.get_value = lambda *a, **k: 1
        f.db.exists = lambda *a, **k: True
        try:
            self.assertFalse(a.is_hr_head('Administrator'))
            self.assertFalse(a.has_membership('S1', 'Administrator', 'Approver', a.APPROVER))
            self.assertFalse(t.is_hr_exec('S1', 'Administrator'))
            self.assertFalse(t.may_approve('away_check_in', 'S1', 'Administrator'))
            self.assertTrue(a.is_hr_head('hrh@x'), 'a real person holding the role')
        finally:
            f.get_roles = lambda user=None: f.roles.get(user, set())


class Decisions(More):
    """L1: a repeated request ID answers only the same decision of the same request; M5: the machine setting."""

    def test_a_repeated_id_for_another_decision_is_refused(self):
        t = self.m.teams
        same = {'name': 'TR-1', 'state': 'Approved', 'repeated': True}
        self.assertIs(t.same_decision(same, 'TR-1', 'Approve'), same)
        self.assertEqual(self.code(lambda: t.same_decision(same, 'TR-1', 'Reject')), 'request_id_used')
        self.assertEqual(self.code(lambda: t.same_decision(same, 'TR-2', 'Approve')), 'request_id_used')
        first = {'name': 'TR-1', 'state': 'Approved'}
        self.assertIs(t.same_decision(first, 'TR-9', 'Reject'), first, 'a first answer is never compared')

    def test_the_request_log_keeps_the_team_request_as_its_record(self):
        self.assertIn("reference_doctype='Field Team Request'", source('api', 'team_request_decide'))
        once = source('request_log', 'once')
        self.assertIn('reference_doctype=reference_doctype or ENTRY', once)

    def test_only_the_admin_sets_machine_required_and_enroll_keeps_the_workers_own(self):
        self.assertIn("None if machine_required in (None,'') else cint(machine_required)", source('api', 'enroll'))
        request = source('teams', 'request')
        self.assertIn('if machine_required is not None and not is_manager(user):', request)
        self.assertNotIn('machine_required', source('teams', 'apply').split('if not name:')[1],
                         'a change never alters the machine setting')


class SiteMembers(More):
    """M4 (a department row a team needs) and the owner's 9 (nobody adds themselves; a PM change is told)."""

    def test_nobody_adds_themselves(self):
        d = self.m.domain
        before = [Row(user='a@x', team_role='Supervisor', enabled=1, department='Civil')]
        after = before + [Row(user='admin@x', team_role='Approver', enabled=1)]
        self.assertEqual(d.members_added_by_self(before, after, 'admin@x'), [('admin@x', 'Approver', None)])
        self.assertEqual(d.members_added_by_self(before, after, 'other@x'), [])
        self.assertEqual(d.members_added_by_self(after, after, 'admin@x'), [], 'a row they already had may stay')
        guards = (HR / 'guards.py').read_text(encoding='utf-8')
        self.assertIn("frappe.local.response['code']='self_added'", guards)

    def test_a_change_of_project_manager_is_found_and_told_to_the_hr_head(self):
        d, t, s, f = self.m.domain, self.m.teams, self.m.service, self.frappe
        before = [Row(user='pm@x', team_role='Approver', enabled=1)]
        after = [Row(user='pm2@x', team_role='Approver', enabled=1)]
        self.assertEqual(d.project_managers_changed(before, after), (['pm@x'], ['pm2@x']))
        self.assertEqual(d.project_managers_changed(before, before), ([], []))
        told = []
        self.patch(t, 'hr_heads', lambda: ['hrh@x'])
        self.patch(s, 'notify', lambda user, title, doc=None: told.append((user, title, doc.doctype)))
        f.conf = {'cloud_features': {'notifications': False, 'admin_alerts': False}}
        t.tell_project_manager_change(Row(name='S1'), ['pm@x'], ['pm2@x'])
        self.assertEqual(told, [('hrh@x', 'The project manager of a site was changed', 'Field Site')])

    def test_a_department_row_a_team_still_needs_is_kept(self):
        d = self.m.domain
        before = [Row(user='sup@x', team_role='Supervisor', enabled=1, department='Civil'),
                  Row(user='sup@x', team_role='Supervisor', enabled=1, department='Survey')]
        after = before[:1]
        self.assertEqual(d.departments_removed(before, after), {('sup@x', 'Survey')})
        guards = (HR / 'guards.py').read_text(encoding='utf-8')
        self.assertIn('departments_removed(before.members if before else [],self.members)', guards)

    def test_the_release_check_lists_teams_outside_their_departments(self):
        s, f = self.m.service, self.frappe
        f.get_all = lambda doctype, **kw: (
            [Row(employee='E1', site='S1', supervisor='sup@x'), Row(employee='E2', site='S1', supervisor='sup@x'),
             Row(employee='E3', site='S1', supervisor='sup@x')] if doctype == 'Field Worker Assignment' else
            [Row(parent='S1', user='sup@x', department='Civil')])
        workers = {'E1': Row(status='Active', department='Civil'), 'E2': Row(status='Active', department='Survey'),
                   'E3': Row(status='Active', department=None)}
        f.db.get_value = lambda doctype, name, fields=None, **k: workers[name]
        f.db.set_value = lambda *a, **k: self.fail('read only')
        self.assertEqual(s.teams_outside_departments(),
                         {'outside': [{'employee': 'E2', 'site': 'S1', 'supervisor': 'sup@x', 'department': 'Survey'}],
                          'no_department': ['E3']})


class OwnersDecisions(More):
    """The owner's 8, 10 and 11 (1 December 2026, "all as recommended")."""

    def test_a_face_again_after_a_model_change_is_used_at_once_only_when_it_is_the_same_person(self):
        fs, f = self.m.fs, self.frappe
        f.get_all = lambda doctype, **kw: ['/private/files/a.jpg'] if doctype == 'Field Attendance Entry' else []
        f.db.get_value = lambda *a, **k: 'FILE-1'
        f.get_doc = lambda doctype, name=None: Row(get_content=lambda: b'jpeg')
        self.patch(fs, 'examine', lambda model, jpeg: ([1.0, 0.0], 0.9))
        self.assertTrue(fs.same_person_after_upgrade(None, 'EMP-1', [[1.0, 0.0]], 0.45))
        self.assertFalse(fs.same_person_after_upgrade(None, 'EMP-1', [[0.0, 1.0]], 0.45), 'another person')
        f.get_all = lambda *a, **k: []
        self.assertFalse(fs.same_person_after_upgrade(None, 'EMP-1', [[1.0, 0.0]], 0.45), 'no photo: it waits')
        enrol = source('face_service', 'enrol')
        self.assertIn('kind = MODEL_CHANGE', enrol)

    def test_an_engineer_may_lead_a_team_and_its_marks_go_straight_to_the_pm(self):
        a, f = self.m.access, self.frappe
        f.roles = {'eng@x': {'Field Attendance Verifier'}}
        f.db.get_value = lambda *a, **k: 1
        f.db.exists = lambda doctype, filters=None, **k: doctype == 'Field Site Member' and filters.get('team_role') == 'Verifier'
        self.assertTrue(a.eligible_supervisor('S1', 'eng@x'))
        self.assertTrue(a.engineer_leads('S1', 'eng@x'))
        submit = source('service', 'submit_entry')
        self.assertIn('own_engineer_team = doc.captured_by == doc.responsible_supervisor and engineer_leads(', submit)
        self.assertIn('engineer_capture = not other_team and (doc.captured_by != doc.responsible_supervisor or own_engineer_team)', submit)

    def test_the_face_files_go_to_supervisors_engineers_hr_execs_the_hr_head_and_the_admin_only(self):
        f = self.frappe
        from erpnext_drive_integrations.custom_hr import face_phone
        t = self.m.teams
        self.patch(face_phone, 'project_manager_anywhere', lambda user: False)
        self.patch(face_phone, 'site_ids', lambda user, role=None: [])
        self.patch(face_phone, 'engineer_anywhere', lambda user: False)
        self.patch(face_phone, 'member_site_ids', lambda user, role=None: [])
        self.patch(t, 'hr_exec_sites', lambda user: ['S1'] if user == 'hrx@x' else [])
        f.roles = {'hru@x': {'HR User'}, 'hrx@x': {'HR User'}, 'hrh@x': {'HR Manager'}, 'sm@x': {'System Manager'}}
        self.assertEqual([u for u in ('hru@x', 'hrx@x', 'hrh@x', 'sm@x') if face_phone.needs_face_part(u)],
                         ['hrx@x', 'hrh@x', 'sm@x'], 'not every HR User')


class FacesPerSite(More):
    """The owner, 1 December 2026: a phone holds only the faces of its person's own sites."""

    def setUp(self):
        super().setUp()
        from erpnext_drive_integrations.custom_hr import face_phone
        self.phone, f, t = face_phone, self.frappe, self.m.teams
        self.patch(face_phone, 'member_site_ids', lambda user, role=None: {
            ('sup@x', 'Supervisor'): ['S1'], ('eng@x', 'Verifier'): ['S2']}.get((user, role), []))
        self.patch(t, 'hr_exec_sites', lambda user: ['S3'] if user == 'hrx@x' else [])
        self.patch(self.m.fs, 'project_sites', lambda site: [site])
        self.assignments = {'S1': ['A1', 'A2'], 'S2': ['B1'], 'S3': ['C1']}
        f.get_all = self.get_all
        f.roles = {'hrh@x': {'HR Manager'}, 'sm@x': {'System Manager'}}

    def get_all(self, doctype, filters=None, pluck=None, **kw):
        if isinstance(filters, list):  # list form, [[field, op, value], ...] (the download since the join with P144)
            merged = {}
            for field, op, value in filters:
                merged[field] = [op, value]
            filters = merged
        if doctype == 'Field Worker Assignment':
            return [e for s in filters['site'][1] for e in self.assignments.get(s, [])]
        if doctype == self.m.fs.ENROLMENT:
            everyone = ['A1', 'A2', 'B1', 'C1', 'Z9']
            wanted = filters.get('name')
            if wanted and wanted[0] == 'in':
                return [e for e in everyone if e in wanted[1]]
            return everyone
        if doctype == 'Field Face Change':
            return self.touched
        return []

    def test_each_person_gets_the_workers_of_their_own_sites(self):
        scope = self.phone.phone_scope
        self.assertEqual(scope('sup@x'), {'A1', 'A2'})
        self.assertEqual(scope('eng@x'), {'B1'}, 'an engineer, a team lead too')
        self.assertEqual(scope('hrx@x'), {'C1'}, 'an HR Exec, at their sites')
        self.assertIsNone(scope('hrh@x'), 'the HR Head: every site')
        self.assertIsNone(scope('sm@x'), 'the admin: every site')
        self.assertEqual(scope('nobody@x'), set())

    def download(self, user, since=0, stored=None):
        p, fs = self.phone, self.m.fs
        doc = Row(name='PH-1', public_key='k', face_scope=stored)
        written = []
        self.patch(p, 'require_user', lambda: user)
        self.patch(p, 'contact', lambda device_id, user=None: doc)
        self.patch(p, 'answer_state', lambda doc, limits=None: {})
        self.patch(p, 'allowed', lambda doc: True)
        self.patch(p, 'current_version', lambda: 9)
        self.patch(p, 'oldest_version', lambda: 1)
        self.patch(p, 'standing_list', lambda limits, made_up_only=False: [])
        self.patch(fs, 'all_rules', lambda: {})
        self.patch(fs, 'engine', lambda: Row(model_id='m'))
        self.patch(fs, 'active_templates', lambda model_id, employees=None: {
            e: {'employee_name': e, 'registration': [], 'adaptive': []} for e in employees or []})
        sealed = []
        self.patch(p.face_crypto, 'seal', lambda plain, key, aad: sealed.append(json.loads(plain)) or {})
        self.patch(p.face_crypto, 'unb64', lambda text: b'')
        self.frappe.db.set_value = lambda doctype, name, values, **k: written.append(values)
        answer = p.download('d' * 16, since)
        return answer, sealed[0], written

    def test_the_download_holds_only_the_scope_and_a_new_scope_is_a_full_download(self):
        answer, content, written = self.download('sup@x')
        self.assertEqual([w['employee'] for w in content['workers']], ['A1', 'A2'])
        mark = written[0]['face_scope']
        self.assertEqual(written[0]['face_version'], 9)
        self.touched = ['A1', 'B1', 'Z9']
        answer, content, _ = self.download('sup@x', since=5, stored=mark)
        self.assertFalse(answer['full'])
        self.assertEqual([w['employee'] for w in content['workers']], ['A1'], 'a change at another site is not sent')
        self.assertEqual(content['deletions'], ['B1', 'Z9'])
        self.assignments['S1'] = ['A1']  # A2 moved away
        answer, content, written = self.download('sup@x', since=5, stored=mark)
        self.assertTrue(answer['full'], 'the scope changed: the phone drops what is no longer in it')
        self.assertEqual([w['employee'] for w in content['workers']], ['A1'])
        self.assertNotEqual(written[0]['face_scope'], mark)
        answer, content, _ = self.download('hrh@x')
        self.assertEqual(len(content['workers']), 5, 'the HR Head: every registered face')


class ChatRooms(unittest.TestCase):
    """The owner's 1: a site room, a team room per supervisor's or engineer's team, a room per department."""

    def test_the_rooms_follow_the_approved_teams_and_departments(self):
        from erpnext_drive_integrations.chat_rooms import rules
        site = {'name': 'S1', 'label': 'Site', 'enabled': True, 'labels': {},
                'members': [{'user': 'sup', 'team_role': 'Supervisor', 'enabled': True, 'department': 'D1'},
                            {'user': 'eng', 'team_role': 'Verifier', 'enabled': True, 'department': 'D2'},
                            {'user': 'pm', 'team_role': 'Approver', 'enabled': True}],
                'workers': [{'user': 'w1', 'supervisor': 'sup', 'department': 'D1'},
                            {'user': 'w2', 'supervisor': 'eng', 'department': 'D2'}]}
        names = {u: u + '.x' for u in ('sup', 'eng', 'pm', 'w1', 'w2')}
        rooms = rules.wanted_rooms([site], names)
        self.assertEqual(rooms['site-s1']['members'], ['eng.x', 'pm.x', 'sup.x'])
        self.assertEqual(rooms['team-s1-sup.x']['members'], ['pm.x', 'sup.x', 'w1.x'], 'with the team\'s worker')
        self.assertEqual(rooms['team-s1-eng.x']['members'], ['eng.x', 'pm.x', 'w2.x'], 'an engineer leading a team')
        self.assertEqual(rooms['dept-s1-d1']['members'], ['sup.x', 'w1.x'])
        self.assertEqual(rooms['dept-s1-d2']['members'], ['eng.x', 'w2.x'])
        self.assertEqual(rooms['dept-s1-d1']['kind'], 'department')
        hooks = (ROOT / 'erpnext_drive_integrations' / 'chat_rooms' / 'hooks.py').read_text(encoding='utf-8')
        self.assertIn('"Field Worker Assignment"', hooks)


if __name__ == '__main__':
    unittest.main()
