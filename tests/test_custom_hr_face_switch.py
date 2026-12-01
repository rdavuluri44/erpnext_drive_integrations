"""custom-hr: there is no face attendance switch (owner, 1 December 2026, after the legal opinion).

Face attendance is always on: the server-wide switch (site config `custom_hr_face` -> `enabled`, P95, owner,
27 November 2026) is removed, nothing reads it and the refusal `face_off` is no longer sent. A company-wide failure is
handled by a code fix and a new release. The only face setting an admin switches is each site's "Face check at own
check-in" (`own_checkin_face`). No live site: the module runs for real with a minimal stand-in for Frappe, and the
rest is read from the source. The live part is `custom_hr/face_queue_integration_tests.py`, run on the test site.
"""
import ast
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # so it also runs as a script (python tests/test_custom_hr_face_switch.py)
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'


class Refused(Exception):
    pass


def _stand_in_frappe():
    frappe = sys.modules.setdefault('frappe', types.ModuleType('frappe'))
    if not hasattr(frappe, 'conf'):
        frappe.conf = {}
    for name, value in (('_', lambda text: text), ('PermissionError', Refused), ('ValidationError', Exception)):
        if not hasattr(frappe, name):
            setattr(frappe, name, value)
    utils = sys.modules.setdefault('frappe.utils', types.ModuleType('frappe.utils'))
    if not hasattr(utils, 'now_datetime'):
        utils.now_datetime = lambda: None
    password = sys.modules.setdefault('frappe.utils.password', types.ModuleType('frappe.utils.password'))
    for name in ('encrypt', 'decrypt'):
        if not hasattr(password, name):
            setattr(password, name, lambda value: value)
    return frappe


FRAPPE = _stand_in_frappe()
from erpnext_drive_integrations.custom_hr import face_offline, face_service  # noqa: E402

SOURCES = {name: (HR / f'{name}.py').read_text(encoding='utf-8') for name in ('face_service', 'face_queue', 'api')}
CODE = sorted(p for p in (ROOT / 'erpnext_drive_integrations').rglob('*.py') if '__pycache__' not in p.parts)


def body(module, name):
    tree = ast.parse(SOURCES[module])
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
    statements = node.body
    if statements and isinstance(statements[0], ast.Expr) and isinstance(getattr(statements[0], 'value', None), ast.Constant):
        statements = statements[1:]
    return node, statements


class NoSwitch(unittest.TestCase):
    def test_the_switch_functions_are_gone(self):
        for name in ('enabled', 'require_enabled'):
            self.assertFalse(hasattr(face_service, name), name)
        self.assertNotIn('def face_rules_on', (HR / 'service.py').read_text(encoding='utf-8'))

    def test_nothing_calls_the_switch_or_sends_face_off(self):
        for path in CODE:
            text = path.read_text(encoding='utf-8')
            name = str(path.relative_to(ROOT))
            self.assertNotIn('require_enabled()', text, name)
            self.assertNotIn('face_service.enabled(', text, name)
            if path.name != 'face_offline.py':  # the code list keeps it, retired, for apps that still handle it
                self.assertNotIn("'face_off'", text, name)
        self.assertIn('face_off', face_offline.CODES)

    def test_face_on_is_always_true_in_bootstrap(self):
        boot = ast.get_source_segment(SOURCES['api'], body('api', 'bootstrap')[0])
        self.assertIn('face_on=True', boot)
        self.assertIn('face_on=face_on', boot)

    def test_own_check_in_follows_the_site_setting_alone(self):
        self.assertTrue(face_service.own_face_required({'own_checkin_face': 'Required'}))
        self.assertFalse(face_service.own_face_required({'own_checkin_face': 'Not required'}))
        self.assertFalse(face_service.own_face_required({}))
        FRAPPE.conf['custom_hr_face'] = {'enabled': False}  # the old setting changes nothing
        try:
            self.assertTrue(face_service.own_face_required({'own_checkin_face': 'Required'}))
        finally:
            FRAPPE.conf.pop('custom_hr_face', None)


class EveryCallIsMapped(unittest.TestCase):
    def test_every_face_endpoint_reaches_its_function(self):
        targets = {'face_enrol': 'enrol', 'face_identify': 'identify', 'face_sites': 'sites_for_faces',
                   'face_people': 'people', 'face_capture': 'add',
                   'face_queue_pending': 'pending', 'face_queue_mine': 'mine', 'face_queue_resolve': 'resolve',
                   'face_queue_reject': 'reject', 'face_registrations_pending': 'registrations_to_confirm',
                   'face_registration_decide': 'confirm_registration'}
        tree = ast.parse(SOURCES['api'])
        endpoints = {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith('face_')}
        self.assertEqual(endpoints, set(targets) | {'face_withdraw', 'face_agreement'},
                         'a new face endpoint needs a decision here')
        for endpoint, target in targets.items():
            node, _ = body('api', endpoint)
            self.assertIn(f'.{target}(', ast.get_source_segment(SOURCES['api'], node), endpoint)
        for name in ('resolve', 'reject'):
            node, _ = body('face_queue', name)
            self.assertIn('_decide(', ast.get_source_segment(SOURCES['face_queue'], node), name)


class PhoneCalls(unittest.TestCase):
    """P135: the on-phone face calls (face_api.py): every one is mapped to its function."""
    CALLS = {'face_phone_challenge': ('face_phone', 'challenge'), 'face_phone_register': ('face_phone', 'register'),
             'face_download': ('face_phone', 'download'), 'face_sync': ('face_sync', 'sync'),
             'face_reregistration_request': ('face_sync', 'request_reregistration'),
             'face_standing': ('face_sync', 'worker_standing'),
             'face_capture_states': ('face_sync', 'capture_states'),
             'face_phone_status': ('face_phone', 'status'), 'face_phone_revoke': ('face_phone', 'revoke'),
             'face_addon_manifest': ('face_phone', 'addon_manifest'), 'face_addon_file': ('face_phone', 'addon_file'),
             'face_phone_lift': ('face_phone', 'lift'), 'face_unblock': ('face_service', 'unblock_face')}

    def test_every_phone_call_has_a_decision(self):
        text = (HR / 'face_api.py').read_text(encoding='utf-8')
        tree = ast.parse(text)
        endpoints = {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith('face_')}
        self.assertEqual(endpoints, set(self.CALLS), 'a new face endpoint needs a decision here')
        for endpoint, (module, name) in self.CALLS.items():
            node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == endpoint)
            self.assertIn(f'.{name}(', ast.get_source_segment(text, node), endpoint)


class TrialPage(unittest.TestCase):
    def test_the_trial_page_exists_only_on_the_test_deployment(self):
        # P95 follow-up, 30 November 2026: /face-trial was open to any signed-in person on every site. With the face
        # switch gone (1 December 2026) the test deployment is what keeps it off production.
        page = (ROOT / 'erpnext_drive_integrations/www/face_trial.py').read_text(encoding='utf-8')
        self.assertIn("if os.environ.get('CLOUD_DEPLOYMENT_TIER') != 'test':\n        raise frappe.PageDoesNotExistError", page)
        # checked first, so a signed-out visitor does not learn the page exists (review on #187)
        self.assertLess(page.index('CLOUD_DEPLOYMENT_TIER'), page.index("if frappe.session.user == 'Guest':"))
        service = (HR / 'face_service.py').read_text(encoding='utf-8')
        self.assertIn("frappe.log_error(title='Face identification failed', defer_insert=True)", service)


if __name__ == '__main__':
    unittest.main()
