"""A call is known by its function, not by the path it was asked with (custom_hr/real_calls.py)."""
import functools
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from owner_site import A, OwnerSite, fake  # noqa: E402

from erpnext_drive_integrations.custom_hr import personal_hooks, real_calls as calls  # noqa: E402

OURS = 'erpnext_drive_integrations.'


def function(module, name):
    def made():
        return module + '.' + name
    made.__module__, made.__name__, made.__qualname__ = module, name, name
    return made


class RealCalls(OwnerSite):
    def setUp(self):
        super().setUp()
        self.make_owner()
        self.act(A, 'qr')
        self.modules = {}
        hooks = importlib.import_module('erpnext_drive_integrations.hooks')
        self.hooks = {path: [target] for path, target in hooks.override_whitelisted_methods.items()}
        for path in [*self.hooks, *(target for targets in self.hooks.values() for target in targets)]:
            module, _, name = path.rpartition('.')
            module = module or 'frappe.handler'
            self.module(module).setdefault(name, function(module, name))
        handler = self.module('frappe.handler')
        handler['runserverobj'] = handler['run_doc_method']
        self.ran = []
        for name, value in {'get_hooks': lambda key=None, default=None: self.hooks if key == 'override_whitelisted_methods' else default or {},
                            'get_installed_apps': lambda: ['frappe', 'erpnext', 'hrms', 'payment_integration_utils', 'razorpayx_integration', 'erpnext_drive_integrations'],
                            'get_module': self.get_module, 'override_whitelisted_method': self.plain, 'is_whitelisted': lambda method: self.ran.append(method)}.items():
            patch = mock.patch.object(fake, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)
        calls._known.clear()
        self.addCleanup(calls._known.clear)
        calls.install()

    def plain(self, path):
        return self.hooks.get(path, [path])[-1]

    def module(self, name):
        return self.modules.setdefault(name, {})

    def get_module(self, name):
        if name not in self.modules:
            raise ModuleNotFoundError(name)
        return types.SimpleNamespace(**self.modules[name])

    def test_every_call_we_replace_is_ours_under_every_name_of_it(self):
        self.assertGreater(len(self.hooks), 50)
        for path, targets in self.hooks.items():
            module, _, name = path.rpartition('.')
            real = self.modules[module or 'frappe.handler'][name]
            self.module('erpnext.other')['another_name'] = real

            @functools.wraps(real)
            def wrapped():
                return real()
            self.module('erpnext.other')['wrapped'] = wrapped
            for asked in (path, 'erpnext.other.another_name', 'erpnext.other.wrapped'):
                if '.test_' in asked:
                    self.assertEqual(self.code(fake.override_whitelisted_method, asked), 'server_only')
                    continue
                self.assertEqual(fake.override_whitelisted_method(asked), targets[-1], (path, asked))

    def test_an_app_that_replaced_it_before_us_is_no_way_round(self):
        self.hooks['frappe.client.save'] = ['hrms.mine.save', *self.hooks['frappe.client.save']]
        self.module('hrms.mine')['save'] = function('hrms.mine', 'save')
        self.assertEqual(fake.override_whitelisted_method('hrms.mine.save'), self.hooks['frappe.client.save'][-1])

    def test_what_is_not_ours_stays_what_it_was(self):
        self.hooks['frappe.utils.old.move'] = ['frappe.core.api.file.move']
        self.module('frappe.utils.old')['move'] = function('frappe.utils.old', 'move')
        self.module('frappe.core.api.file')['move'] = function('frappe.core.api.file', 'move')
        self.module('erpnext.other')['again'] = self.modules['frappe.utils.old']['move']
        reports = OURS + 'phone_app.test_reports.upload'
        for asked, runs in (('frappe.utils.old.move', 'frappe.core.api.file.move'), ('erpnext.other.again', 'erpnext.other.again'), ('my_script', 'my_script'),
                            ('frappe.gone.call', 'frappe.gone.call'), ('os.system', 'os.system'), (reports, reports),
                            ('razorpayx_integration.api.test_connection', 'razorpayx_integration.api.test_connection')):
            self.assertEqual(fake.override_whitelisted_method(asked), runs)

    def test_no_path_of_the_apps_own_tests_is_called(self):
        for path in ('frappe.desk.form.test_form.get_next', 'frappe.tests.utils.anything', 'erpnext.controllers.tests.test_queries.x', OURS + 'tests.x', 'frappe.tests.x'):
            self.assertEqual(self.code(fake.override_whitelisted_method, path), 'server_only', path)

    def test_who_asks_for_the_function_itself_is_refused_too(self):
        """`upload_file` with `method`, and other places that take a path straight to its function."""
        self.assertEqual(self.code(fake.is_whitelisted, self.modules['frappe.client']['save']), 'server_only')
        ours = self.hooks['frappe.client.save'][-1].rsplit('.', 1)
        for allowed in (self.modules[ours[0]][ours[1]], function('frappe.client', 'get')):
            fake.is_whitelisted(allowed)
            self.assertEqual(self.ran.pop(), allowed)
        copied, plain = types.ModuleType('copied'), lambda method: None
        with mock.patch.dict(sys.modules, {'copied': copied}), mock.patch.object(fake, 'is_whitelisted', plain):
            copied.is_whitelisted = plain
            calls.install()
            self.assertEqual(self.code(copied.is_whitelisted, self.modules['frappe.client']['save']), 'server_only')

    def upload(self, path, method, **more):
        with mock.patch.object(fake.local, 'request', types.SimpleNamespace(path=path, method='POST'), create=True), \
                mock.patch.object(fake.local, 'form_dict', dict(more, method=method), create=True):
            calls.check_request()
            return fake.local.form_dict['method']

    def test_the_method_of_an_upload_is_ours_as_well(self):
        self.module('frappe.api.v2')['upload_file'] = self.module('frappe.handler')['upload_file'] = function('frappe.handler', 'upload_file')
        for path in ('/api/method/upload_file', '/api/v1/method/frappe.handler.upload_file', '/api/v2/method/upload_file', '/api/method/frappe.api.v2.upload_file/x'):
            self.assertEqual(self.upload(path, 'frappe.client.save'), self.hooks['frappe.client.save'][-1], path)
        self.assertEqual(self.upload('/', 'frappe.client.save', cmd='upload_file'), self.hooks['frappe.client.save'][-1])
        self.assertEqual(self.upload('/api/method/run_doc_method', 'frappe.client.save'), 'frappe.client.save', 'the name of a method of a document is no path')

    def test_a_guard_that_names_a_call_knows_it_under_another_name(self):
        from erpnext_drive_integrations.portal import sso
        real = function('frappe.integrations.oauth2', 'authorize')
        self.module('frappe.integrations.oauth2')['authorize'] = self.module('erpnext.other')['same'] = real
        self.module('frappe.handler')['logout'] = function('frappe.handler', 'logout')
        for path, name in (('/api/method/erpnext.other.same', 'frappe.integrations.oauth2.authorize'), ('/api/v2/method/erpnext.other.same/', 'frappe.integrations.oauth2.authorize'),
                           ('/api/method/logout', 'frappe.handler.logout'), ('/api/method/frappe.gone.call', 'frappe.gone.call'), ('/api/resource/User', None)):
            self.assertEqual(sso.method_run(path), name)
        portal = ROOT / 'erpnext_drive_integrations/portal'
        self.assertNotIn('if method_path(', (portal / 'mobile.py').read_text(encoding='utf-8'))
        self.assertNotIn('if method_of(path) in SIGN_OUTS', (portal / 'sso.py').read_text(encoding='utf-8'))

    def test_it_is_in_place_before_a_request_and_a_job(self):
        from erpnext_drive_integrations.custom_hr import personal_doors, personal_templates
        self.assertEqual(personal_hooks.auth_hooks[0], personal_templates.__name__ + '.install')
        self.assertEqual(personal_hooks.before_job[0], personal_templates.__name__ + '.before_job')
        done = []
        jinja = types.SimpleNamespace(get_jenv=types.SimpleNamespace(personal=True))       # the texts are in place already
        with mock.patch.dict(sys.modules, {'frappe.utils.jinja': jinja}), mock.patch.object(sys.modules['frappe.utils'], 'jinja', jinja, create=True), \
                mock.patch.object(calls, 'install', lambda: done.append('calls')), mock.patch.object(calls, 'check_request', lambda: done.append('request')), \
                mock.patch.object(personal_doors, 'install', lambda: done.append('charts')):
            personal_templates.install()
            personal_templates.before_job()
        self.assertEqual(done, ['calls', 'charts', 'request'] * 2)


if __name__ == '__main__':
    unittest.main()
