"""The admin's trace of the phone app's requests (TR-1; owner, question 22 on #225): `portal/trace.py`.

On the fake site of test_mobile.py (imported as a module, so its own tests run there once). These checks fail if a
row keeps a value, a record name or a token; if a web page's or another client's request is kept; if the gateway's
passing check fills the log; if a renewal's note outlives a refusal; or if writing the row can break an answer.
Run:  PYTHONUTF8=1 PYTHONPATH=. python tests/portal/test_request_trace.py
"""
import datetime
import json
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_mobile as base  # noqa: E402

frappe, Bag = base.frappe, base.Bag
from erpnext_drive_integrations.portal import mobile, trace  # noqa: E402

GATE = '/api/method/' + trace.GATE
CALL = '/api/method/erpnext_drive_integrations.custom_hr.api.self_check_in'
ID = 'abcdefghij0123456789'


class Trace(unittest.TestCase):
    def setUp(self):
        self.rows, self.headers = [], {}
        frappe.local = Bag(site='erp.internal', response={})
        frappe.session = Bag(user='user-a')
        frappe.form_dict = Bag()
        frappe.get_request_header = lambda name, default=None: self.headers.get(name, default)
        self.steps = []
        frappe.get_doc = lambda doc: types.SimpleNamespace(insert=lambda **_: (self.steps.append('insert'),
                                                                               self.rows.append(doc)))
        frappe.db = Bag(commit=lambda: self.steps.append('commit'), rollback=lambda: self.steps.append('rollback'))
        frappe.logger = lambda: types.SimpleNamespace(warning=lambda *a, **k: None)
        frappe.flags = Bag()

    def request(self, path=CALL, status=200, binding=True):
        if binding:
            frappe.local.cloud_native_binding = {'user': 'user-a', 'device': 'phone'}
        trace.after_request(types.SimpleNamespace(status_code=status), types.SimpleNamespace(path=path))
        return self.rows[-1] if self.rows else None

    def test_a_row_has_the_call_outcome_id_and_version_and_nothing_else(self):
        self.headers = {'X-Request-ID': ID, 'X-App-Version': '1.4.0'}
        frappe.form_dict = Bag(payload=json.dumps({'latitude': 17.4, 'request_id': ID}))
        frappe.local.response = {'message': {'code': 'done', 'employee_name': 'Someone'}}
        row = self.request()
        self.assertEqual(row, {'doctype': trace.LOG, 'user': 'user-a', 'device': 'phone',
                               'method': 'erpnext_drive_integrations.custom_hr.api.self_check_in', 'code': 'done',
                               'http_status': 200, 'request_id': ID, 'app_version': '1.4.0', 'server_ms': None})

    def test_the_row_has_the_servers_own_time(self):
        with mock.patch.object(trace.time, 'monotonic', side_effect=[100.0, 100.2504]):
            trace.before_request()
            self.assertEqual(self.request()['server_ms'], 250)

    def test_the_server_time_is_taken_before_the_rows_own_work(self):
        # The rollback (and the row's insert) are not the request's work.
        frappe.db = Bag(commit=lambda: None, rollback=lambda: time.sleep(0.2))
        trace.before_request()
        self.assertLess(self.request()['server_ms'], 150)

    def test_the_outcome_is_a_code_never_a_value(self):
        for response, status, code in (({'code': 'phone_only', 'message': {'code': 'x'}}, 403, 'phone_only'),
                                       ({'message': {'code': 'Some Name'}}, 200, 'ok'),
                                       ({'message': 'Some text answer'}, 200, 'ok'),
                                       ({'error': 'invalid_grant', 'error_description': 'x'}, 400, 'invalid_grant'),
                                       ({'access_token': 'secret', 'refresh_token': 'secret'}, 200, 'ok'),
                                       ({}, 500, 'http_500')):
            frappe.local.response = response
            self.assertEqual(trace.outcome(None, status), code, response)

    def test_the_call_name_never_holds_a_record_name(self):
        self.assertEqual(trace.call_name('/api/v2/method/a.b'), 'a.b')
        self.assertEqual(trace.call_name('/api/resource/Employee/HR-EMP-0001'), 'resource:Employee')
        self.assertEqual(trace.call_name('/api/v2/document/Field%20Site/Some%20Place'), 'resource:Field Site')
        self.assertIsNone(trace.call_name('/app/employee'))
        self.assertIsNone(self.request('/assets/x.js'))

    def test_only_the_phone_apps_requests_are_kept(self):
        frappe.session = Bag(user='user-a')
        self.assertIsNone(self.request(binding=False), 'a web page: no app token, no X-App-Version')
        frappe.session = Bag(user='Guest')
        self.headers = {'X-App-Version': '1.4.0'}
        self.assertIsNone(self.request(binding=False), 'nobody signed in')
        frappe.session = Bag(user='user-b')
        with mock.patch.dict(sys.modules, {'erpnext_drive_integrations.custom_hr.presence': None}):
            row = self.request(binding=False)  # signed in with the app's header: kept, the device left out if unknown
        self.assertEqual((row['user'], row['device']), ('user-b', None))

    def test_the_gateways_check_is_kept_only_when_it_refused(self):
        self.assertIsNone(self.request(GATE, 200))
        frappe.local.response = {'exc_type': 'AuthenticationError'}
        self.assertEqual(self.request(GATE, 401)['code'], 'http_401')

    def test_a_renewal_is_the_persons_and_its_note_holds_only_when_the_pair_was_given(self):
        token_path = '/api/method/frappe.integrations.oauth2.get_token'
        frappe.session = Bag(user='Guest')
        frappe.local.cloud_trace = {'user': 'user-a', 'device': 'phone', 'code': 'refresh_grace'}
        row = self.request(token_path, 200, binding=False)
        self.assertEqual((row['user'], row['code']), ('user-a', 'refresh_grace'))
        frappe.local.response = {'error': 'invalid_grant'}
        self.assertEqual(self.request(token_path, 400, binding=False)['code'], 'invalid_grant')
        frappe.local.response = {'code': 'refresh_reused'}
        frappe.local.cloud_trace['code'] = 'refresh_reused'
        self.assertEqual(self.request(token_path, 401, binding=False)['code'], 'refresh_reused')

    def test_a_bad_request_id_is_left_out(self):
        for header, form in ((None, Bag(request_id='short')), ('x' * 81, Bag()), (None, Bag(payload='{not json'))):
            self.headers = {'X-Request-ID': header} if header else {}
            frappe.form_dict = form
            self.assertIsNone(trace.request_id(), (header, form))
        frappe.form_dict = Bag(capture_id=ID)
        self.assertEqual(trace.request_id(), ID)

    def test_a_failed_requests_own_writes_are_never_committed_with_the_row(self):
        self.request(status=500)
        self.assertEqual(self.steps, ['rollback', 'insert', 'commit'])

    def test_writing_the_row_never_breaks_the_answer(self):
        frappe.get_doc = lambda doc: (_ for _ in ()).throw(RuntimeError('database gone'))
        self.request()  # no exception

    def test_the_sweep_keeps_the_owners_days(self):
        deleted = []
        frappe.db = Bag(delete=lambda doctype, filters: deleted.append((doctype, filters)))
        now = datetime.datetime(2026, 12, 10, 9, 0)
        utils = types.SimpleNamespace(now_datetime=lambda: now,
                                      add_days=lambda when, days: when + datetime.timedelta(days=days))
        patch = mock.patch.object(frappe, 'utils', utils, create=True)
        patch.start()
        self.addCleanup(patch.stop)
        frappe.get_cached_doc = lambda doctype: Bag(trace_keep_days=3)
        trace.sweep()
        frappe.get_cached_doc = lambda doctype: (_ for _ in ()).throw(Exception('not migrated'))
        trace.sweep()
        self.assertEqual(deleted, [(trace.LOG, {'creation': ['<', now - datetime.timedelta(days=3)]}),
                                   (trace.LOG, {'creation': ['<', now - datetime.timedelta(days=14)]})])

    def test_the_desk_report_is_the_system_managers_with_the_same_refusals(self):
        frappe.PermissionError = type('PermissionError', (Exception,), {})
        frappe.throw = lambda message, exc=None: (_ for _ in ()).throw(ValueError(message))
        frappe._dict = Bag
        from erpnext_drive_integrations.mobile_push.report.app_request_trace import app_request_trace as report
        frappe.session, frappe.get_roles = Bag(user='user-a'), lambda user=None: ['Employee']
        with self.assertRaises(frappe.PermissionError):
            report.execute({'user': 'user-b'})
        self.assertEqual(frappe.local.response['code'], 'not_allowed')
        frappe.get_roles = lambda user=None: ['System Manager']
        found = {'person': {'full_name': 'Someone', 'role_word': 'Admin'}, 'items': [{'code': 'ok'}], 'count': 1,
                 'keep_days': 14}
        with mock.patch.object(trace, 'lookup', return_value=found) as lookup:
            columns, rows, message = report.execute({'user': 'user-b', 'limit': 20})
        lookup.assert_called_once_with('user-b', None, 20, None)
        self.assertEqual([c['fieldname'] for c in columns],
                         ['at', 'device', 'call', 'code', 'http_status', 'request_id', 'app_version'])
        self.assertEqual((rows, message), ([{'code': 'ok'}], 'Someone (Admin): the newest 1 app requests (kept 14 days).'))
        frappe.local.response = {}
        with mock.patch.object(trace, 'lookup', side_effect=trace.Refused('Choose a person or a phone.', 'person_needed')):
            with self.assertRaises(ValueError):
                report.execute({})
        self.assertEqual(frappe.local.response['code'], 'person_needed')

    def test_the_person_gets_the_real_role_word_without_site_words(self):
        # S4's service.role_word itself (not a stand-in), with no site: a System Manager is "Admin"; a project manager
        # gets no word (only a site gives one, and a site would: see the last check); a disabled account gets none,
        # even as System Manager (app_start's words from is_manager would give "Admin").
        roles = {'boss@x': ['System Manager'], 'pm@x': ['Field Attendance Approver'], 'gone@x': ['System Manager']}
        enabled = {'boss@x': 1, 'pm@x': 1, 'gone@x': 0}
        members = [Bag(user='pm@x', team_role='Approver', verifier=None)]

        def get_value(doctype, name, field=None, *args, **kwargs):
            if doctype == 'User':
                return enabled.get(name) if field == 'enabled' else name.split('@')[0].title()
            if doctype == 'Field Site':
                return 1
            return None

        def get_all(doctype, filters=None, fields=None, pluck=None, **_):
            assert doctype == 'Field Site Member', doctype
            return ['S1'] if pluck == 'parent' else members
        utils = sys.modules['frappe.utils']
        with mock.patch.dict(sys.modules), mock.patch.multiple(frappe, create=True, get_all=get_all,
                                                               get_roles=lambda user=None: roles.get(user, [])):
            for module, name in ((frappe, '_'), (utils, 'getdate'), (utils, 'nowdate'), (utils, 'cint')):
                if not hasattr(module, name):  # what the real service module imports beyond this fake
                    patch = mock.patch.object(module, name, lambda *a, **k: None, create=True)
                    patch.start()
                    self.addCleanup(patch.stop)
            for key in [k for k in sys.modules if k.startswith('erpnext_drive_integrations.custom_hr')]:
                sys.modules.pop(key)
            frappe.db = Bag(get_value=get_value)
            from erpnext_drive_integrations.custom_hr import service
            self.assertEqual([trace.person(u)['role_word'] for u in ('boss@x', 'pm@x', 'gone@x')], ['Admin', None, None])
            self.assertEqual(service.role_word('pm@x', 'S1'), 'Project Manager', 'a site would give the PM a word')

    def test_the_hooks_and_the_record_type(self):
        from erpnext_drive_integrations.portal import hooks
        self.assertIn('erpnext_drive_integrations.portal.trace.after_request', hooks.after_request)
        self.assertLess(hooks.before_request.index('erpnext_drive_integrations.portal.trace.before_request'),
                        hooks.before_request.index('erpnext_drive_integrations.portal.sso.before_request'))
        self.assertIn('erpnext_drive_integrations.portal.trace.sweep', hooks.scheduler_events['daily'])
        app = Path(__file__).resolve().parents[2] / 'erpnext_drive_integrations/mobile_push'
        doctype = json.loads((app / 'doctype/app_request_trace/app_request_trace.json').read_text(encoding='utf-8'))
        self.assertEqual([f['fieldname'] for f in doctype['fields']],
                         ['user', 'device', 'method', 'code', 'http_status', 'request_id', 'app_version', 'server_ms'])
        # P336: the speed records are matched by request ID, so it is indexed (and a changed form is migrated by `modified`).
        self.assertEqual([f['fieldname'] for f in doctype['fields'] if f.get('search_index')], ['user', 'request_id'])
        self.assertGreater(doctype['modified'], doctype['creation'])
        self.assertEqual([(p['role'], p['read'], p['write'], p['create']) for p in doctype['permissions']],
                         [('System Manager', 1, 0, 0)])
        report = json.loads((app / 'report/app_request_trace/app_request_trace.json').read_text(encoding='utf-8'))
        self.assertEqual([r['role'] for r in report['roles']], ['System Manager'])
        self.assertEqual(trace.LIMIT_MAX, 200)


if __name__ == '__main__':
    unittest.main(verbosity=2)
