"""What the native app reads after signing in, and the team photo setting (P134).

`api.bootstrap` and the capture rules run for real against a small fake Frappe: a site with one shift no longer
fails the whole bootstrap (and with it the sign-in), an account that may not use the app gets 403, every site
carries `team_photo_required`, and the reading calls answer GET. The rules run for real on the test site in
`custom_hr/integration_tests.py`.
"""
import ast
import json
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'


class Refused(Exception):
    pass


class Denied(Exception):
    pass


class Row(dict):
    __getattr__ = dict.get


NOW = datetime(2026, 11, 30, 9)


def fake_frappe():
    frappe = types.ModuleType('frappe')
    frappe.conf, frappe._ = {}, (lambda text: text)
    frappe.local = types.SimpleNamespace(response={})
    frappe.session = types.SimpleNamespace(user='person@x')
    frappe.PermissionError, frappe.ValidationError, frappe.AuthenticationError = Denied, Refused, Refused
    frappe.DoesNotExistError = frappe.TimestampMismatchError = Refused
    frappe.whitelist = lambda **kw: (lambda fn: fn)
    frappe.parse_json = json.loads
    frappe.cache = types.SimpleNamespace(get_value=lambda key: None)

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: NOW
    utils.nowdate = lambda: str(NOW.date())
    utils.get_datetime = lambda v: v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    utils.getdate = lambda v=None: NOW.date()
    utils.cint = lambda v: int(v or 0)
    utils.add_days = lambda value, days: value + timedelta(days=days)
    password = types.ModuleType('frappe.utils.password')
    password.decrypt = password.encrypt = lambda v: v
    limiter = types.ModuleType('frappe.rate_limiter')
    limiter.rate_limit = lambda **kw: (lambda fn: fn)
    frappe.utils, frappe.rate_limiter = utils, limiter
    sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.password': password,
                        'frappe.rate_limiter': limiter})
    return frappe


frappe = fake_frappe()
from erpnext_drive_integrations.custom_hr import api, domain, service  # noqa: E402

SHIFTS = {'Day Shift': Row(name='Day Shift', start_time=timedelta(hours=7), end_time=timedelta(hours=19)),
          'Night Shift': Row(name='Night Shift', start_time=timedelta(hours=19), end_time=timedelta(hours=7))}


def site(name, day='Day Shift', night=None, **extra):
    return Row(name=name, site_name=name, project='P', company='C', day_shift=day, night_shift=night, members=[],
               assets=[], latitude=17, longitude=78, radius_m=100, maximum_accuracy_m=200, **extra)


class Fixture(unittest.TestCase):
    def given(self, sites, team=(), own=(), employee=None, manager=False, assigned=False, hr=False, members=None,
              engineer=(), epoch=None, hr_sites=(), hr_head=False, departments=None, led=()):
        """`members`: {site: roles the person really holds there}; without it, every team site as supervisor and
        approver (the person is no admin there)."""
        self.sites = {s.name: s for s in sites}
        frappe.local.response.clear()
        members = {name: {'Supervisor', 'Approver'} for name in team} if members is None else members
        departments = departments or {}
        api.require_user = lambda: 'person@x'
        api.site_ids = lambda user, role=None: list(team)
        api.self_sites = lambda user: list(own)
        api.is_manager = lambda user=None: manager
        api.is_hr = lambda user=None: hr
        api.member_site_ids = lambda user, role=None: [s for s, roles in members.items() if role is None or role in roles]
        api.engineer_at = lambda name, user: name in engineer
        api.site_access = lambda name, role=None, user=None: name in team
        api.supervised_users = lambda name, user: []
        # P159: the HR Exec's and the HR Head's sites and rights, and the departments marked for (teams.py).
        api.teams.hr_sites = lambda user: list(hr_sites)
        api.teams.is_hr_head = lambda user=None: hr_head
        api.teams.is_hr_exec = lambda name, user: name in hr_sites and not hr_head
        api.teams.may_register_at = api.teams.may_request = lambda name, user: name in hr_sites
        api.teams.may_approve = lambda item, name, user: False
        api.teams.marking_departments = lambda name, user: set(departments.get(name, ()))
        api.teams.led_sites = lambda user: set(led)
        # P141, P142: what app_start adds is tested in test_custom_hr_app_settings; here only what bootstrap hands it.
        self.extras = []
        self.addCleanup(setattr, api, 'app_start', api.app_start)  # the real module again after this test
        api.app_start = types.SimpleNamespace(extras=lambda user, employee=None, **kw: self.extras.append(
            (user, employee, kw)) or {'settings': {'lock_misses': 5}, 'settings_version': 7})

        def get_value(doctype, filters, fields=None, as_dict=False):
            if doctype == 'Shift Type':
                shift = SHIFTS.get(filters)
                return Row(start_time=shift.start_time, end_time=shift.end_time) if shift else None
            if doctype == 'Employee':
                return employee
            if doctype == 'Field Site':
                return self.sites[filters].get(fields)
            return None

        def exists(doctype, filters=None):
            if doctype == 'Shift Type':
                return filters in SHIFTS
            if doctype == 'Field Worker Assignment':
                return assigned
            return False

        frappe.db = types.SimpleNamespace(get_value=get_value, exists=exists,
                                          get_default=lambda key: epoch if key == 'custom_hr_data_epoch' else None)
        frappe.get_doc = lambda doctype, name: SHIFTS[name] if doctype == 'Shift Type' else self.sites[name]


class StartExtras(Fixture):
    def test_bootstrap_adds_the_settings_and_says_what_the_person_is(self):
        self.given([site('A'), site('B')], team=['A', 'B'], employee='EMP-1',
                   members={'A': {'Approver'}, 'B': {'Supervisor', 'Verifier'}})
        answer = api.bootstrap()
        self.assertEqual((answer['settings'], answer['settings_version']), ({'lock_misses': 5}, 7))
        user, employee, kw = self.extras[-1]
        self.assertEqual((user, employee), ('person@x', 'EMP-1'))
        # G1: a project manager anywhere is no supervisor or engineer anywhere, so no such word either.
        self.assertEqual(kw, {'approver': True, 'supervisor': False, 'engineer': False})

    def test_a_supervisor_and_engineer(self):
        self.given([site('B')], team=['B'], employee='EMP-1', members={'B': {'Supervisor', 'Verifier'}})
        api.bootstrap()
        self.assertEqual(self.extras[-1][2], {'approver': False, 'supervisor': True, 'engineer': True})


class OneShiftSite(Fixture):
    def test_a_site_with_only_a_day_shift_is_answered(self):
        self.given([site('A'), site('B', night='Night Shift')], team=['A', 'B'])
        answer = api.bootstrap()
        a, b = answer['sites']
        self.assertEqual([s['label'] for s in a['shifts']], ['Day'], 'no empty night slot asked for')
        self.assertEqual([s['label'] for s in b['shifts']], ['Day', 'Night'])
        self.assertEqual(a['shift_now'], 'Day Shift')

    def test_a_site_with_only_a_night_shift_and_one_with_none(self):
        self.given([site('N', day=None, night='Night Shift'), site('Z', day=None)], team=['N', 'Z'])
        n, z = api.bootstrap()['sites']
        self.assertEqual([s['label'] for s in n['shifts']], ['Night'])
        self.assertEqual((z['shifts'], z['shift_now']), ([], None), 'a site without shifts fails nothing')

    def test_a_shift_type_that_is_gone_is_left_out(self):
        self.given([site('G', night='Removed Shift')], team=['G'])
        self.assertEqual([s['label'] for s in api.bootstrap()['sites'][0]['shifts']], ['Day'])

    def test_the_same_for_the_own_check_in_sites(self):
        self.given([site('O'), site('E', day=None)], own=['O', 'E'], employee='EMP-1')
        o, e = api.bootstrap()['check_in_sites']
        self.assertEqual([s['label'] for s in o['shifts']], ['Day'])
        self.assertEqual((e['shifts'], e['shift_now']), ([], None))

    def test_a_shift_that_is_not_the_sites_is_refused_with_its_code(self):
        one = site('A')
        for shift in (None, '', 'Night Shift'):
            frappe.local.response.clear()
            with self.assertRaises(Refused):
                service.shift_details(one, shift)
            self.assertEqual(frappe.local.response['code'], 'not_a_site_shift')


class Approvals(Fixture):
    """P215: the approval list shows an entry outside every zone of the site as such, so it is approved on its own
    (review_many skips it)."""

    def test_an_entry_outside_every_zone_carries_its_marks(self):
        self.given([site('A')], team=['A'])
        stored = Row(name='FAE-1', site='A', state='Submitted', captured_by='sup@x', outside_zones=1, outside_fence=1,
                     photo='/private/files/field-FAE-1-2.jpg')
        asked = []

        class Cond:
            def __or__(self, other):
                return self
            __and__ = __or__

        class Field:
            def __eq__(self, other):
                return Cond()
            __hash__ = object.__hash__

            def isnull(self):
                return Cond()

        class Table:
            def __getattr__(self, name):
                return Field()

            def __getitem__(self, name):
                return Field()

        class Query:
            def select(self, *fields):
                asked.extend(fields)
                return self

            def where(self, *a):
                return self
            orderby = limit = where

            def run(self, as_dict=False):
                return [Row({f: stored.get(f) for f in asked})]

        builder = types.ModuleType('frappe.query_builder')
        builder.DocType = lambda name: Table()
        self.addCleanup(sys.modules.pop, 'frappe.query_builder', None)
        sys.modules['frappe.query_builder'] = builder
        frappe.qb = types.SimpleNamespace(from_=lambda table: Query())
        for name, value in (('require_site', lambda name, role=None: self.sites[name]),
                            ('can_review', lambda doc, user: True)):
            self.addCleanup(setattr, api, name, getattr(api, name))
            setattr(api, name, value)
        self.addCleanup(setattr, service, 'with_names', service.with_names)
        service.with_names = lambda rows, *a, **k: rows
        row = api.approvals('A')[0]
        self.assertEqual((row['outside_zones'], row['outside_fence']), (1, 1))
        # P315 (owner): a photo flag per row; the file's path never leaves the server.
        self.assertEqual(row['has_photo'], True)
        self.assertNotIn('photo', row)
        stored['photo'] = None
        self.assertEqual(api.approvals('A')[0]['has_photo'], False)


class NoAccess(Fixture):
    def test_an_account_without_a_role_or_an_employee_gets_403(self):
        self.given([])
        with self.assertRaises(Denied) as refused:
            api.bootstrap()
        self.assertIn('may not use the app', str(refused.exception))
        self.assertEqual(frappe.local.response['code'], 'no_access')

    def test_a_site_an_own_check_in_a_manager_or_an_employee_is_enough(self):
        for given in (dict(team=['A']), dict(own=['A'], employee='EMP-1'), dict(manager=True),
                      dict(employee='EMP-1', assigned=True)):
            self.given([site('A')], **given)
            self.assertEqual(api.bootstrap()['user'], 'person@x', given)

    def test_the_rule(self):
        self.assertRaises(domain.RuleError, domain.may_use_app, False, [], [], None)
        for allowed in ((True, [], [], None), (False, ['A'], [], None), (False, [], ['A'], None),
                        (False, [], [], 'EMP-1')):
            domain.may_use_app(*allowed)


class HrWithoutEmployee(Fixture):
    """P158 (R5): HR and the admin use the app without an Employee record of their own."""

    def test_hr_without_an_employee_or_a_site_is_let_in_with_no_own_check_in(self):
        self.given([site('A')], hr=True)
        answer = api.bootstrap()
        self.assertEqual((answer['employee'], answer['check_in_sites'], answer['hr']), (None, [], True))

    def test_the_hr_exec_gets_their_project_with_what_they_may_do(self):
        # P159: an HR Exec sees their project's site (registration, team requests); the HR Head is flagged.
        self.given([site('A'), site('B')], hr=True, hr_sites=['B'], departments={'A': ['Civil']})
        answer = api.bootstrap()
        self.assertEqual([s['name'] for s in answer['sites']], ['B'])
        b = answer['sites'][0]
        self.assertEqual((b['hr_exec'], b['may_register'], b['may_request_team'], b['may_approve_team'],
                          b['departments'], b['supervisor']), (True, True, True, False, [], False))
        self.assertFalse(answer['hr_head'])
        self.given([site('A')], team=['A'], members={'A': {'Supervisor'}}, departments={'A': ['Civil', 'Survey']},
                   hr_head=True)
        a = api.bootstrap()
        self.assertEqual((a['hr_head'], a['sites'][0]['departments'], a['sites'][0]['hr_exec']),
                         (True, ['Civil', 'Survey'], False))

    def test_the_rule(self):
        domain.may_use_app(False, [], [], None, True)
        self.assertRaises(domain.RuleError, domain.may_use_app, False, [], [], None, False)

    def test_the_hr_roles_and_the_system_manager(self):
        from erpnext_drive_integrations.custom_hr import access
        self.assertEqual(access.HR_ROLES, {'HR Manager', 'HR User'})
        source = (HR / 'access.py').read_text(encoding='utf-8')
        self.assertIn("ADMIN_ROLE in set(frappe.get_roles(user))", source, 'the System Manager is the admin (the Field Attendance Manager role is retired)')


class RealMemberships(Fixture):
    """P158 (R6): an admin's sites[] say what the admin really is there; the rest is `managed`."""

    def test_an_admin_is_supervisor_or_engineer_only_where_a_member(self):
        self.given([site('A'), site('B'), site('C')], team=['A', 'B', 'C'], manager=True,
                   members={'A': {'Supervisor'}, 'B': {'Verifier'}}, engineer=['B'])
        a, b, c = api.bootstrap()['sites']
        self.assertEqual((a['supervisor'], a['approver'], a['verifier'], a['managed']), (True, False, False, False))
        self.assertEqual((b['supervisor'], b['approver'], b['verifier'], b['managed']), (False, False, True, False))
        self.assertEqual((c['supervisor'], c['approver'], c['verifier'], c['managed']), (False, False, False, True))

    def test_a_project_manager_anywhere_marks_nowhere(self):
        # G1 (owner, 1 December 2026): a project manager at one site is one at every site: no supervisor or engineer
        # flag anywhere, even where the site still lists them so.
        self.given([site('A'), site('B')], team=['A', 'B'], manager=True,
                   members={'A': {'Supervisor'}, 'B': {'Approver', 'Verifier'}}, engineer=['B'])
        a, b = api.bootstrap()['sites']
        self.assertEqual((a['supervisor'], a['approver'], a['verifier'], a['managed']), (False, False, False, False))
        self.assertEqual((b['supervisor'], b['approver'], b['verifier'], b['managed']), (False, True, False, False))

    def test_nobody_but_an_admin_has_a_managed_site(self):
        self.given([site('A')], team=['A'], members={'A': {'Supervisor'}})
        self.assertFalse(api.bootstrap()['sites'][0]['managed'])

    def test_no_server_permission_reads_the_flags(self):
        # The flags are hints: the calls check site_access, site_ids, approval_access or supervised_users themselves,
        # and no server code calls bootstrap or reads `managed`.
        for path in HR.rglob('*.py'):
            source = path.read_text(encoding='utf-8')
            if path.name != 'api.py' and 'integration_tests' not in path.name:  # those call it as the app does
                self.assertNotIn('bootstrap(', source, path.name)
            self.assertNotIn("['managed']", source, path.name)
            self.assertNotIn('.managed', source, path.name)
        body = (HR / 'api.py').read_text(encoding='utf-8').split('def bootstrap():')[1].split('\n@frappe.whitelist')[0]
        self.assertIn('managed=manager and name not in member_of', body)


class ReleaseClockAndEpoch(Fixture):
    """P158 (S9, S10): bootstrap names the deployed release, the clock in UTC and the site's zone, and the restore
    marker."""

    def setUp(self):
        from erpnext_drive_integrations.custom_hr import handshake
        self.handshake = handshake
        self.addCleanup(frappe.conf.clear)

    def test_the_release_comes_from_the_site_config_or_the_build_file_and_falls_back(self):
        h = self.handshake
        original = h.RELEASE_FILE
        self.addCleanup(setattr, h, 'RELEASE_FILE', original)
        import tempfile
        folder = Path(tempfile.mkdtemp())
        h.RELEASE_FILE = folder / 'release.json'
        self.assertEqual(h.release(), '0.2.0', 'no commit known: as before')
        h.RELEASE_FILE.write_text(json.dumps({'commit': '421473d0c1a2b3c4d5e6f708192a3b4c5d6e7f80'}))
        self.assertEqual(h.release(), '0.2.0+421473d0c1a2')
        frappe.conf['release_commit'] = 'ABCDEF1234567'
        self.assertEqual(h.release(), '0.2.0+abcdef123456', 'the site config wins')
        frappe.conf['release_commit'] = 'not a commit; drop table'
        self.assertEqual(h.release(), '0.2.0+421473d0c1a2', 'what is no commit is ignored')
        h.RELEASE_FILE.write_text('{broken')
        self.assertEqual(h.release(), '0.2.0')

    def test_bootstrap_answers_them(self):
        self.given([site('A')], team=['A'], epoch='1764560000')
        answer = api.bootstrap()
        self.assertTrue(answer['version'].startswith('0.2.0'))
        self.assertRegex(answer['server_now_utc'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$')
        self.assertIn('time_zone', answer)
        self.assertEqual(answer['data_epoch'], 1764560000)
        self.given([site('A')], team=['A'])
        self.assertEqual(api.bootstrap()['data_epoch'], 0, 'never restored')

    def test_the_clock_is_utc_with_its_offset(self):
        from datetime import timezone
        moment = datetime(2026, 12, 1, 9, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        self.assertEqual(self.handshake.clock(moment)['server_now_utc'], '2026-12-01T03:30:00+00:00')

    def test_a_new_marker_is_never_one_seen_before(self):
        nxt = self.handshake.next_epoch
        self.assertEqual(nxt(0, 1764560000.7), 1764560000)
        self.assertEqual(nxt(1764560000, 1764560000), 1764560001, 'two restores in one second still differ')
        self.assertEqual(nxt(1764560000, 100), 1764560001, 'a clock set back never lowers it')

    def test_raising_writes_it_and_answers_it(self):
        written = {}
        frappe.db = types.SimpleNamespace(get_default=lambda key: written.get(key, '5'),
                                          set_default=lambda key, value: written.__setitem__(key, value))
        answer = self.handshake.raise_data_epoch()
        self.assertEqual(written['custom_hr_data_epoch'], str(answer['data_epoch']))
        self.assertGreater(answer['data_epoch'], 1764000000)

    def test_the_restore_raises_it(self):
        source = (ROOT / 'tools' / 'restore_test_data.py').read_text(encoding='utf-8')
        self.assertIn("bench('erpnext_drive_integrations.custom_hr.handshake.raise_data_epoch')", source)
        self.assertLess(source.index('quarantine.apply'), source.index('raise_data_epoch'))

    def test_the_app_version_header_is_kept_in_a_safe_form(self):
        h = self.handshake
        for sent, kept in (('1.4.0', '1.4.0'), (' 1.4.0+build.7 ', '1.4.0+build.7'), ('', None), (None, None),
                           ('1.0<script>', None), ('x' * 41, None)):
            frappe.get_request_header = lambda key, default=None, value=sent: value if key == 'X-App-Version' else None
            self.assertEqual(h.app_version(), kept, repr(sent))
        del frappe.get_request_header
        self.assertIsNone(h.app_version(), 'outside a request')


class AppVersionIndexesAndRelease(unittest.TestCase):
    """P158 (S9, S11): the app version on every save of an entry, the entry's indexes, the release file at build."""

    def tearDown(self):
        if hasattr(frappe, 'get_request_header'):
            del frappe.get_request_header

    def test_a_save_from_the_app_keeps_its_version_and_one_without_keeps_the_last(self):
        class Doc(Row):
            def __setattr__(self, key, value):
                self[key] = value
        saved = []
        doc = Doc(doctype='Field Attendance Entry', flags=types.SimpleNamespace(), app_version='1.3.0')
        doc.is_new = lambda: False
        doc.save = lambda ignore_permissions=False: saved.append(doc.get('app_version')) or doc
        service.save(doc)
        frappe.get_request_header = lambda key, default=None: '1.4.0' if key == 'X-App-Version' else default
        service.save(doc)
        self.assertEqual(saved, ['1.3.0', '1.4.0'], 'the Desk or a job leaves the last app version')
        definition = json.loads((HR / 'doctype/field_attendance_entry/field_attendance_entry.json').read_text(
            encoding='utf-8'))
        field = next(f for f in definition['fields'] if f['fieldname'] == 'app_version')
        self.assertEqual((field['fieldtype'], field['read_only']), ('Data', 1))
        self.assertIn('app_version', definition['field_order'])

    def test_the_entry_has_its_composite_indexes(self):
        model, document = types.ModuleType('frappe.model'), types.ModuleType('frappe.model.document')
        document.Document = object
        fakes = {'frappe.model': model, 'frappe.model.document': document}
        for name, module in fakes.items():
            if name not in sys.modules:
                self.addCleanup(sys.modules.pop, name, None)
                sys.modules[name] = module
        from erpnext_drive_integrations.custom_hr.doctype.field_attendance_entry import field_attendance_entry as fae
        made = []
        frappe.db = types.SimpleNamespace(add_index=lambda doctype, fields, name: made.append((doctype, fields, name)))
        fae.on_doctype_update()
        self.assertEqual(sorted(tuple(fields) for _, fields, _ in made),
                         [('captured_by', 'modified'), ('employee', 'attendance_date', 'shift'), ('site', 'state')])
        self.assertTrue(all(doctype == 'Field Attendance Entry' for doctype, _, _ in made))

    def test_the_build_folder_names_the_commit(self):
        source = (ROOT / 'tools' / 'render_runtime.py').read_text(encoding='utf-8')
        self.assertIn('(destination / "erpnext_drive_integrations/release.json").write_text(json.dumps({"commit": '
                      'version})', source)
        self.assertLess(source.index('p.write_text(text)'), source.index('release.json'),
                        'written after the public replacements')
        from erpnext_drive_integrations.custom_hr import handshake
        self.assertEqual(handshake.RELEASE_FILE, HR.parent / 'release.json')


class TeamPhoto(Fixture):
    def test_every_site_says_whether_a_present_mark_needs_a_photograph(self):
        self.given([site('A'), site('B', team_photo_required=0), site('C', team_photo_required=1)], team=['A', 'B', 'C'])
        self.assertEqual([s['team_photo_required'] for s in api.bootstrap()['sites']], [True, False, True],
                         'on unless the site switched it off; a site saved before the setting counts as on')

    def test_the_rule(self):
        with self.assertRaises(domain.RuleError) as refused:
            domain.team_photo_needed(True, 'Present', False)
        self.assertEqual(refused.exception.code, 'photo_needed')
        for allowed in ((True, 'Present', True), (False, 'Present', False), (True, 'Absent', False)):
            domain.team_photo_needed(*allowed)

    def test_the_capture_and_the_submission_follow_the_setting(self):
        source = (HR / 'service.py').read_text(encoding='utf-8')
        capture = source.split('def capture(')[1].split('\ndef ')[0]
        self.assertIn('fail_rule(domain.team_photo_needed,team_photo_required(site),status,bool(photo or doc.photo))',
                      capture)
        submit = source.split('def submit_entry(')[1].split('\ndef ')[0]
        self.assertIn("if doc.attendance_status=='Present' and not doc.photo and team_photo_required(doc.site):", submit)

    def test_the_setting_is_on_by_default_and_saved_only_when_sent(self):
        definition = json.loads((HR / 'doctype/field_site/field_site.json').read_text(encoding='utf-8'))
        field = next(f for f in definition['fields'] if f['fieldname'] == 'team_photo_required')
        self.assertEqual((field['fieldtype'], field['default']), ('Check', '1'))
        self.assertIn('team_photo_required', definition['field_order'])
        # Opus review of #362: the site is written in admin_phone.write_site (both paths).
        self.assertIn("if 'team_photo_required' in p:", (HR / 'admin_phone.py').read_text(encoding='utf-8'))
        self.given([site('B', team_photo_required=0)])
        self.assertFalse(service.team_photo_required('B'), 'also by the site name')


class ReadingCalls(unittest.TestCase):
    def test_the_app_reads_with_get_and_saves_with_post(self):
        tree = ast.parse((HR / 'api.py').read_text(encoding='utf-8'))
        methods = {}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                for decorator in node.decorator_list:
                    if 'whitelist' in ast.unparse(decorator):
                        keywords = {k.arg: ast.literal_eval(k.value) for k in getattr(decorator, 'keywords', [])}
                        methods[node.name] = keywords.get('methods', ['GET', 'POST', 'PUT', 'DELETE'])
        for name in ('bootstrap', 'my_attendance', 'team', 'my_records', 'entry'):
            self.assertIn('GET', methods[name], name)
        for name in ('save_capture', 'submit', 'self_check_in', 'self_check_out', 'self_correct', 'review',
                     'review_many', 'verify', 'move'):
            self.assertEqual(methods[name], ['POST'], name)



class MyAttendance(unittest.TestCase):
    def test_at1_the_automatic_check_out_time_is_answered_and_is_a_field_of_the_entry(self):
        # AT-1 (10 December 2026): the time fixed at check-in for the automatic check-out, beside the check-out.
        source = (HR / 'api.py').read_text(encoding='utf-8')
        node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'my_attendance')
        fields = next(ast.literal_eval(k.value) for c in ast.walk(node) if isinstance(c, ast.Call)
                      for k in c.keywords if k.arg == 'fields')
        self.assertIn('auto_checkout_at', fields)
        entry = json.loads((HR / 'doctype/field_attendance_entry/field_attendance_entry.json').read_text(encoding='utf-8'))
        self.assertIn('auto_checkout_at', {f['fieldname'] for f in entry['fields']})


if __name__ == '__main__':
    unittest.main()
