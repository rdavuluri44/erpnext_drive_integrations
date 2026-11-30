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

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: NOW
    utils.nowdate = lambda: str(NOW.date())
    utils.get_datetime = lambda v: v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    utils.getdate = lambda v=None: NOW.date()
    utils.cint = lambda v: int(v or 0)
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
    def given(self, sites, team=(), own=(), employee=None, manager=False, assigned=False):
        self.sites = {s.name: s for s in sites}
        frappe.local.response.clear()
        api.require_user = lambda: 'person@x'
        api.site_ids = lambda user, role=None: list(team)
        api.self_sites = lambda user: list(own)
        api.is_manager = lambda user=None: manager
        api.site_access = lambda name, role=None, user=None: name in team
        api.supervised_users = lambda name, user: []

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

        frappe.db = types.SimpleNamespace(get_value=get_value, exists=exists)
        frappe.get_doc = lambda doctype, name: SHIFTS[name] if doctype == 'Shift Type' else self.sites[name]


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
        self.assertIn("if 'team_photo_required' in p:", (HR / 'api.py').read_text(encoding='utf-8'))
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


if __name__ == '__main__':
    unittest.main()
