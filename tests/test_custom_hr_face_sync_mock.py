"""custom-hr: a synced offline face capture whose phone marked the location as made up (P135 with P136).

The sync runs for real here (`face_sync._capture`, `_guarded`, `made_up_location`); only Frappe and the records are
faked. The capture is refused with the code `mock_location`, the team path's note is queued once per capture, and
nothing of the capture is stored or counted. The live part runs on the test site.
"""
import sys
import types
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class Refused(Exception):
    pass


class Row(dict):
    __getattr__ = dict.get


def fake_frappe():
    frappe = types.ModuleType('frappe')
    frappe.conf, frappe._ = {}, (lambda text: text)
    frappe.local = types.SimpleNamespace(response={})
    frappe.session = types.SimpleNamespace(user='supervisor@x')
    frappe.PermissionError, frappe.ValidationError = PermissionError, Refused
    frappe.queued, frappe.cached = [], {}

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    frappe.enqueue = lambda method, **kw: frappe.queued.append((method, kw))
    frappe.cache = types.SimpleNamespace(get_value=frappe.cached.get,
                                         set_value=lambda k, v, **kw: frappe.cached.__setitem__(k, v))
    frappe.clear_messages = lambda: None
    frappe._dict = Row
    utils = types.ModuleType('frappe.utils')
    for name in ('get_datetime', 'getdate', 'now_datetime', 'nowdate', 'add_days', 'add_to_date'):
        setattr(utils, name, lambda *a, **k: datetime(2026, 11, 30, 9))
    utils.cint = lambda v: int(v or 0)
    password = types.ModuleType('frappe.utils.password')
    password.encrypt = password.decrypt = lambda value: value
    frappe.utils = utils
    sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.password': password})
    return frappe


class MadeUpLocation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = {k: sys.modules.get(k) for k in ('frappe', 'frappe.utils', 'frappe.utils.password')}
        cls.frappe = fake_frappe()
        for name in [m for m in sys.modules if m.startswith('erpnext_drive_integrations.custom_hr.')]:
            del sys.modules[name]
        from erpnext_drive_integrations.custom_hr import face_attempts, face_queue, face_service, face_sync
        cls.sync, cls.queue, cls.attempts, cls.face_service = face_sync, face_queue, face_attempts, face_service

    @classmethod
    def tearDownClass(cls):
        for key, module in cls.saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module
        for name in [m for m in sys.modules if m.startswith('erpnext_drive_integrations.custom_hr.')]:
            del sys.modules[name]

    def setUp(self):
        f, s = self.frappe, self.sync
        f.queued.clear()
        f.cached.clear()
        f.local.response.clear()
        self.patched = []

        def patch(module, name, value):
            self.patched.append((module, name, getattr(module, name)))
            setattr(module, name, value)

        def must_not_run(*args, **kwargs):
            raise AssertionError('the capture went on after the refusal')
        patch(s, 'require_site', lambda name: Row(name='SITE-1', latitude=1, longitude=2, radius_m=100))
        patch(s, 'site_access', lambda site, role, user: role == 'Supervisor')
        patch(s, 'supervised_users', lambda site, user: [])
        for module, name in ((self.queue, '_save'), (self.queue, 'keep_photo'), (self.attempts, 'record'),
                             (self.face_service, 'live_step_passed'), (self.face_service, 'add_adaptive'),
                             (s, '_server_view')):
            patch(module, name, must_not_run)
        f.db = types.SimpleNamespace(get_value=lambda *a, **k: None, exists=lambda *a, **k: True,
                                     savepoint=lambda name: None, rollback=lambda **k: None)

    def tearDown(self):
        for module, name, value in reversed(self.patched):
            setattr(module, name, value)

    def item(self, **extra):
        return dict(capture_id='c' * 20, site='SITE-1', shift='Day Shift', photo='data:image/jpeg;base64,AAAA',
                    latitude=1, longitude=2, accuracy_m=5, phone={'picked': 'EMP-1', 'picked_score': 0.2}, **extra)

    def test_refused_with_the_code_and_nothing_stored_or_counted(self):
        for reported in (True, 1, 'true'):
            self.frappe.cached.clear()
            result = self.sync._guarded(self.item(mock_location=reported), 'supervisor@x', Row(name='PHONE-1'), {},
                                        None, set())
            self.assertEqual((result['result'], result['code'], result['capture_id']), ('refused', 'mock_location',
                                                                                         'c' * 20))
            self.assertIn('made-up location', result['message'])
            self.assertNotIn('code', self.frappe.local.response, 'only this capture is refused, not the whole sync')

    def test_the_team_paths_note_is_queued_once_per_capture(self):
        touched = set()
        for _ in range(2):
            self.sync._guarded(self.item(mock_location=True), 'supervisor@x', Row(name='PHONE-1'), {}, None, touched)
        (method, kw), = self.frappe.queued
        self.assertEqual(method, 'erpnext_drive_integrations.custom_hr.service.note_made_up_location')
        self.assertEqual((kw['site'], kw['employee'], kw['user'], kw['team'], kw['enqueue_after_commit']),
                         ('SITE-1', 'EMP-1', 'supervisor@x', True, False))
        self.assertEqual(touched, set(), 'it counts towards nothing')

    def test_a_capture_without_the_flag_goes_on(self):
        self.patched.append((self.sync, 'own_worker', self.sync.own_worker))
        self.sync.own_worker = lambda *a, **k: True  # the worker of the person's own team (review of #218)
        with self.assertRaises(AssertionError):  # it reaches the photo's live-step check, faked to stop here
            self.sync._capture(self.item(), 'supervisor@x', Row(name='PHONE-1'), {}, None, set())
        self.assertEqual(self.frappe.queued, [])


if __name__ == '__main__':
    unittest.main()
