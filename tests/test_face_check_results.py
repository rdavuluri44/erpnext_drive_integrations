"""The face check report for the admin and the HR Head (P355; owner, 21 December 2026, #225):
`custom_hr/report/face_check_results`.

Frappe and the records are faked; the report's code runs for real. These checks fail if anyone outside the owner's
`face_report_roles` gets rows, if a view is not written in the Access Log, if a score number reaches the output,
if "Close" / "Far" / "No face came close" are decided against another line than the server's, if the counts per
reason or the other-team column are wrong, if a worker is shown on a row that names none, or if the report's margin
reaches the phone, or if the report can run as a prepared (background) report or over more than 92 days, or if it
runs in a web request other than Frappe's on-screen `run` (export, email, server PDF), even for a System Manager.
Run:  PYTHONUTF8=1 PYTHONPATH=. python tests/test_face_check_results.py
"""
import json
import sys
import types
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'


class Row(dict):
    __getattr__ = dict.get


def getdate(value=None):
    if value is None:
        return date(2026, 12, 21)
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


frappe = types.ModuleType('frappe')
frappe._dict = Row
frappe.local = types.SimpleNamespace(response={})
frappe.session = types.SimpleNamespace(user='hr-head@x')
frappe.PermissionError = PermissionError


class Refused(Exception):
    pass


def throw(message, exc=None):
    raise (exc or Refused)(message)


frappe.throw = throw
frappe.roles = {}
frappe.get_roles = lambda user=None: frappe.roles.get(user, set())
utils = types.ModuleType('frappe.utils')
utils.getdate = getdate
frappe.utils = utils
access_log = types.ModuleType('frappe.core.doctype.access_log.access_log')
access_log.logged = []
access_log.make_access_log = lambda **kw: access_log.logged.append(kw)
sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.core': types.ModuleType('frappe.core'),
                    'frappe.core.doctype': types.ModuleType('frappe.core.doctype'),
                    'frappe.core.doctype.access_log': types.ModuleType('frappe.core.doctype.access_log'),
                    'frappe.core.doctype.access_log.access_log': access_log})

from erpnext_drive_integrations.custom_hr import app_settings, face_settings  # noqa: E402
from erpnext_drive_integrations.custom_hr.report.face_check_results import face_check_results as report  # noqa: E402

DAY1, DAY2 = datetime(2026, 12, 20, 9, 0), datetime(2026, 12, 21, 9, 0)
SCORES = (0.4412, 0.3871, 0.4731, 0.2954)
ROWS = [
    Row(at=DAY2, site='Site A', kind='match', outcome='match', score=SCORES[2], employee='EMP-1'),
    Row(at=DAY2.replace(minute=5), site='Site A', kind='failed_check', outcome='other_team', score=SCORES[0], employee=None),
    Row(at=DAY2.replace(minute=6), site='Site A', kind='failed_check', outcome='uncertain', score=SCORES[1],
        employee='EMP-2'),
    Row(at=DAY2.replace(minute=7), site='Site A', kind='failed_check', outcome='photo_of_photo', score=0.0, employee=None),
    Row(at=DAY1, site='Site A', kind='failed_check', outcome='none', score=0.0, employee=None),
    Row(at=DAY1.replace(minute=1), site='Site B', kind='failed_check', outcome='not_live', score=SCORES[3], employee=None),
    # not a server face check: a picked name's failed check (its outcome is a pick's), and an old row with no reason
    Row(at=DAY2.replace(minute=8), site='Site A', kind='failed_check', outcome='match', score=0.5, employee='EMP-3'),
    Row(at=DAY2.replace(minute=9), site='Site A', kind='failed_check', outcome=None, score=0.0, employee=None),
]
FILTERS = {'from_date': '2026-12-20', 'to_date': '2026-12-21'}


class Report(unittest.TestCase):
    def setUp(self):
        frappe.roles = {'hr-head@x': {'HR Manager', 'Employee'}, 'admin@x': {'System Manager'},
                        'hr-exec@x': {'HR User', 'Employee'}, 'sup@x': {'Field Supervisor'}}
        frappe.session.user = 'hr-head@x'
        frappe.local.response = {}
        access_log.logged.clear()
        self.stored = {}
        self.line = 0.45
        self.queries = []

        def get_all(doctype, filters=None, fields=None, **kw):
            self.queries.append((doctype, filters))
            if doctype == 'Employee':
                return [('EMP-1', 'Worker One'), ('EMP-2', 'Worker Two'), ('EMP-3', 'Worker Three')]
            return [Row(r) for r in ROWS]
        frappe.get_all = get_all
        fake_service = types.ModuleType('erpnext_drive_integrations.custom_hr.face_service')
        fake_service.rules = lambda: {'match': self.line, 'floor': 0.25}
        patches = [mock.patch.dict(sys.modules, {fake_service.__name__: fake_service}),
                   mock.patch.object(app_settings, 'values', lambda **k: app_settings.resolve(self.stored)),
                   mock.patch.object(face_settings, 'value', lambda key: face_settings.resolve(self.stored_face())[key])]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.face = {}

    def stored_face(self):
        return self.face

    def run_report(self, view='Counts', **extra):
        return report.execute(dict(FILTERS, view=view, **extra))

    # ---------- who may open it ----------
    def test_only_the_admin_and_the_hr_head_get_rows(self):
        for user in ('hr-exec@x', 'sup@x', 'nobody@x'):
            frappe.session.user = user
            frappe.local.response = {}
            with self.assertRaisesRegex(PermissionError, '^You are not allowed to see this report.$', msg=user):
                self.run_report()
            self.assertEqual(frappe.local.response.get('code'), 'not_allowed')
        self.assertEqual(access_log.logged, [], 'a refused view reads nothing and logs nothing')
        self.assertEqual(self.queries, [], 'a refused view reads nothing')
        for user in ('hr-head@x', 'admin@x'):
            frappe.session.user = user
            self.assertTrue(self.run_report()[1], user)

    def test_the_owner_may_narrow_it_to_one_role_and_never_widen_it(self):
        self.stored = {'face_report_roles': 'System Manager'}
        with self.assertRaises(PermissionError):
            self.run_report()
        frappe.session.user = 'admin@x'
        self.assertTrue(self.run_report()[1])
        with self.assertRaises(app_settings.SettingError):
            app_settings.resolve({'face_report_roles': 'System Manager\nHR User'})
        setting = app_settings.BY_KEY['face_report_roles']
        self.assertEqual((setting.default, setting.owner_only, setting.phone),
                         (['System Manager', 'HR Manager'], True, False))
        with self.assertRaisesRegex(app_settings.SettingError, 'only the owner'):
            app_settings.validate({'face_report_roles': 'HR Manager'}, {}, owner=False)

    # ---------- every view is logged ----------
    def test_every_view_writes_who_what_and_the_filters_in_the_access_log(self):
        self.run_report(site='Site A')
        self.run_report('Failed checks')
        self.assertEqual(len(access_log.logged), 2)
        first = access_log.logged[0]
        self.assertEqual((first['doctype'], first['report_name'], first['method']),
                         ('Field Face Attempt', 'Face Check Results', 'Counts'))
        self.assertEqual(json.loads(first['filters']), {'view': 'Counts', 'from_date': '2026-12-20',
                                                        'to_date': '2026-12-21', 'site': 'Site A'})
        self.assertEqual(access_log.logged[1]['method'], 'Failed checks')
        # Frappe's make_access_log takes the user from the session: the viewer, never a name the caller gives.
        self.assertNotIn('user', first)

    def test_a_view_whose_log_cannot_be_written_shows_nothing(self):
        def broken(**kw):
            raise RuntimeError('queue down')
        with mock.patch.object(access_log, 'make_access_log', broken):
            with self.assertRaises(RuntimeError):
                self.run_report()
        self.assertEqual(self.queries, [])

    # ---------- the counts ----------
    def test_counts_one_row_per_day_and_site_with_each_reason(self):
        columns, rows = self.run_report()
        self.assertEqual([c['label'] for c in columns],
                         ['Day', 'Site', 'Face checks', 'Matched', 'No one close enough', 'Not sure who it is',
                          'Not a live face', 'Photo of a photo', 'Looks like a worker from another team'])
        self.assertEqual(rows, [
            dict(day=date(2026, 12, 21), site='Site A', checks=4, matched=1, none=0, uncertain=1, not_live=0,
                 photo_of_photo=1, other_team=1),
            dict(day=date(2026, 12, 20), site='Site B', checks=1, matched=0, none=0, uncertain=0, not_live=1,
                 photo_of_photo=0, other_team=0),
            dict(day=date(2026, 12, 20), site='Site A', checks=1, matched=0, none=1, uncertain=0, not_live=0,
                 photo_of_photo=0, other_team=0),
        ])

    def test_only_online_checks_of_the_period_are_read(self):
        self.run_report(site='Site B')
        doctype, where = self.queries[0]
        self.assertEqual(doctype, 'Field Face Attempt')
        self.assertEqual(where, {'source': 'Online', 'kind': ['in', ['match', 'failed_check']],
                                 'at': ['between', ['2026-12-20', '2026-12-21']], 'site': 'Site B'})
        with self.assertRaises(Refused):
            report.execute({'from_date': '2026-12-21', 'to_date': '2026-12-20'})

    # ---------- the failed checks ----------
    def test_never_as_a_background_job_and_at_most_92_days(self):
        frappe.local.job = {'method': 'prepared_report'}
        try:
            with self.assertRaisesRegex(PermissionError, '^This report opens on screen only.$'):
                self.run_report()
        finally:
            frappe.local.job = None
        self.assertEqual((access_log.logged, self.queries), ([], []))
        self.assertTrue(report.execute({'from_date': '2026-10-01', 'to_date': '2026-12-31'})[1] is not None)
        with self.assertRaisesRegex(Refused, '92 days'):
            report.execute({'from_date': '2026-09-30', 'to_date': '2026-12-31'})

    def test_only_the_on_screen_run_even_for_a_system_manager(self):
        frappe.session.user = 'admin@x'
        refused = ['frappe.desk.query_report.export_query',
                   'frappe.email.doctype.auto_email_report.auto_email_report.download',
                   'frappe.email.doctype.auto_email_report.auto_email_report.send_now',
                   'frappe.utils.print_format.download_report_pdf', 'some.other.method']
        calls = [(f'/api/method/{cmd}', {'cmd': cmd}) for cmd in refused] + [
            ('/api/v2/method/frappe.desk.query_report.export_query', {}),
            ('/api/method/frappe.desk.query_report.run', {'cmd': 'frappe.desk.query_report.export_query'}),
            ('/', {'cmd': 'frappe.desk.query_report.run'})]
        try:
            for path, form in calls:
                frappe.local.request, frappe.local.form_dict = types.SimpleNamespace(path=path), form
                frappe.local.response = {}
                with self.assertRaisesRegex(PermissionError, '^This report opens on screen only.$', msg=path):
                    self.run_report('Failed checks')
                self.assertEqual(frappe.local.response.get('code'), 'not_allowed', path)
            self.assertEqual((access_log.logged, self.queries), ([], []))
            for path in ('/api/method/frappe.desk.query_report.run', '/api/v2/method/frappe.desk.query_report.run'):
                frappe.local.request = types.SimpleNamespace(path=path)
                frappe.local.form_dict = {'cmd': 'frappe.desk.query_report.run'} if '/v2/' not in path else {}
                self.assertTrue(self.run_report('Failed checks')[1], path)
        finally:
            del frappe.local.form_dict, frappe.local.request

    def test_failed_checks_one_row_each_with_words_never_the_score(self):
        columns, rows = self.run_report('Failed checks')
        self.assertEqual([c['label'] for c in columns], ['Time', 'Site', 'Worker', 'Reason', 'How close'])
        self.assertEqual([(r['reason'], r['how_close'], r['worker']) for r in rows], [
            ('Photo of a photo', '', 'Not known'),
            ('Not sure who it is', 'Far', 'Worker Two'),
            ('Looks like a worker from another team', 'Close', 'Not known'),
            ('Not a live face', 'Far', 'Not known'),
            ('No one close enough', 'No face came close', 'Not known'),
        ])
        for row in rows:
            self.assertEqual(set(row), {'at', 'site', 'worker', 'reason', 'how_close'})

    def test_no_score_number_anywhere_in_the_output_or_the_log(self):
        for view in ('Counts', 'Failed checks'):
            text = json.dumps(self.run_report(view), default=str)
            for score in SCORES + (0.5,):
                self.assertNotIn(str(score), text, view)
                self.assertNotIn(f'{score:.2f}', text, view)
            self.assertNotIn('score', text.lower(), view)
        self.assertNotIn('score', json.dumps(access_log.logged).lower())

    def test_close_and_far_follow_the_servers_line_and_the_owners_margin(self):
        self.assertEqual(report.how_close(0.40, 0.45, 0.05), 'Close')
        self.assertEqual(report.how_close(0.3999, 0.45, 0.05), 'Far')
        self.assertEqual(report.how_close(0.47, 0.45, 0.05), 'Close', 'above the line yet failed (other team)')
        self.assertEqual(report.how_close(None, 0.45, 0.05), 'No face came close')
        self.assertEqual(report.how_close(0.0, 0.45, 0.05), 'No face came close', 'a Float column stores 0')
        self.assertEqual(report.how_close(0.0, 0.45, 0.05, 'photo_of_photo'), '', 'nobody was compared')
        self.assertEqual(report.how_close(0.47, 0.45, 0.05, 'photo_of_photo'), '')
        # The line is read from the server's matching rules, never copied: a higher line turns Close into Far.
        self.line = 0.50
        rows = self.run_report('Failed checks')[1]
        self.assertEqual(rows[2]['how_close'], 'Far')
        # The owner's margin: wider, and the uncertain row (0.3871) becomes Close.
        self.line, self.face = 0.45, {'report_close_margin': '0.07'}
        rows = self.run_report('Failed checks')[1]
        self.assertEqual(rows[1]['how_close'], 'Close')

    def test_the_worker_only_on_rows_that_name_one(self):
        rows = self.run_report('Failed checks')[1]
        self.assertEqual([r['worker'] for r in rows if r['worker'] != 'Not known'], ['Worker Two'])
        self.assertNotIn('Worker One', json.dumps(rows, default=str), 'a match is no failed check')
        self.assertNotIn('Worker Three', json.dumps(rows, default=str), "a picked name's check is no face check")


class Settings(unittest.TestCase):
    def test_the_margin_is_an_owner_number_and_never_reaches_the_phone(self):
        s = face_settings.BY_KEY['report_close_margin']
        self.assertEqual((s.default, s.low, s.high, s.owner_only, s.phone), (0.05, 0.01, 0.20, True, False))
        with self.assertRaisesRegex(face_settings.SettingError, 'only the owner'):
            face_settings.validate(dict(face_settings.DEFAULTS, report_close_margin=0.08), face_settings.DEFAULTS)
        face = face_settings.resolve({})
        out = app_settings.phone_values(app_settings.resolve({}), face, roles_that_exist=set())
        self.assertNotIn('report_close_margin', out)
        self.assertNotIn('face_report_roles', out)
        self.assertIn('match_line', out)

    def test_the_report_is_for_the_admin_and_the_hr_head_and_reads_the_face_attempts(self):
        folder = HR / 'report/face_check_results'
        definition = json.loads((folder / 'face_check_results.json').read_text(encoding='utf-8'))
        self.assertEqual((definition['ref_doctype'], definition['report_type']), ('Field Face Attempt', 'Script Report'))
        self.assertIs(definition['prepared_report'], 0, 'a prepared report would skip the role check and the log')
        self.assertIs(definition['disable_prepared_report_automation'], 1,
                      'Frappe v16 switches a report to prepared after one run over 15 seconds')
        self.assertEqual({r['role'] for r in definition['roles']}, set(app_settings.FACE_REPORT_ROLES))
        source = (folder / 'face_check_results.py').read_text(encoding='utf-8')
        self.assertNotIn('log_error', source, 'nothing of a face check goes into the error log')


if __name__ == '__main__':
    unittest.main()
