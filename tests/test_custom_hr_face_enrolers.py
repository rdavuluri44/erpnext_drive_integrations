"""custom-hr: who may register or remove a worker's face (P95; owner, 27 November and 1 December 2026; P159).

Registering (P159, owner 1 December 2026: "Registering or re-registering a face => HR Exec => PM only"): the HR Exec
of the worker's project (the role HR User, named "HR Exec" on the site's member list), the HR Head (HR Manager) or
the admin; never a supervisor or engineer as such, never a project manager (at any site), nobody their own face. An
HR User who is no project's HR Exec registers nobody. Removing: nobody, by hand ("there's no removing a face. It
happens only upon resignation or termination"): the face goes by itself when the employee's status becomes Left.
The rule runs against the real module with a minimal stand-in for Frappe; the live part is
`custom_hr/face_queue_integration_tests.py`, run on the test site.
"""
import sys
import types
import unittest


class Refused(Exception):
    pass


def _stand_in_frappe():
    frappe = sys.modules.setdefault('frappe', types.ModuleType('frappe'))
    if not hasattr(frappe, 'conf'):
        frappe.conf = {}
    for name, value in (('_', lambda text: text), ('ValidationError', Exception)):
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
from erpnext_drive_integrations.custom_hr import face_service, teams  # noqa: E402

# One site, two teams. Supervisor `sup` leads `worker`; `other-sup` leads another team; engineer `eng` is assigned to
# `sup`, engineer `other-eng` to `other-sup`. `pm` approves the site; `elsewhere` approves another site.
MEMBERS = {
    ('site-1', 'Approver'): {'pm'},
    ('site-1', 'Supervisor'): {'sup', 'other-sup'},
    ('site-2', 'Approver'): {'elsewhere'},
}
ENGINEERS = {('site-1', 'eng'): ['sup'], ('site-1', 'other-eng'): ['other-sup']}
ROLES = {'hr': {'HR User'}, 'hrx': {'HR User'}, 'hr-manager': {'HR Manager'}, 'admin': {'System Manager'},
         'self-hr': {'HR Manager'}, 'manager': {'System Manager'}, 'pm-hr': {'HR Manager'}}
HR_EXECS = {('site-1', 'hrx')}  # `hrx` is the HR Exec of site-1; `hr` holds HR User but is no project's HR Exec
PROJECT_MANAGERS = {'pm', 'elsewhere', 'pm-hr'}  # `pm-hr` is a project manager somewhere and holds HR Manager
ASSIGNMENT = {'worker': ('site-1', 'sup'), 'unassigned': (None, None), 'self': ('site-1', 'sup')}


class WhoMayEnrol(unittest.TestCase):
    def setUp(self):
        self.saved = {name: getattr(face_service, name) for name in
                      ('is_manager', 'site_access', 'supervised_users', 'worker_site', 'worker_supervisor',
                       'require_user', 'refuse_project_manager', 'is_hr_head')}
        self.saved_teams = {name: getattr(teams, name) for name in ('may_register_at',)}
        self.saved_frappe = {name: getattr(FRAPPE, name, None) for name in ('throw', 'get_roles', 'PermissionError',
                                                                            'local', 'db')}
        FRAPPE.local = types.SimpleNamespace(response={})
        # Each employee's own user (only `self-hr`'s record is linked to its user, for the own-face rule).
        FRAPPE.db = types.SimpleNamespace(get_value=lambda doctype, name, field=None, **k:
                                          'self-hr' if (doctype, name, field) == ('Employee', 'self', 'user_id') else None)
        FRAPPE.PermissionError = Refused  # only while these tests run, so other suites keep their own stand-in
        face_service.is_manager = lambda user: user in ('manager', 'admin')
        face_service.is_hr_head = lambda user: 'HR Manager' in ROLES.get(user, set())

        def refuse_project_manager(user):
            if user in PROJECT_MANAGERS:
                FRAPPE.local.response['code'] = 'not_allowed'
                raise Refused('A project manager approves and does not mark attendance or register faces.')
        face_service.refuse_project_manager = refuse_project_manager
        # The HR Exec of the site, the HR Head or the admin, never a project manager (teams.may_request).
        teams.may_register_at = lambda site, user: (user not in PROJECT_MANAGERS and (
            user in ('manager', 'admin') or 'HR Manager' in ROLES.get(user, set()) or (site, user) in HR_EXECS))
        face_service.site_access = lambda site, role, user: user in MEMBERS.get((site, role), set())
        face_service.supervised_users = lambda site, user: ENGINEERS.get((site, user), [])
        face_service.worker_site = lambda employee: ASSIGNMENT[employee][0]
        face_service.worker_supervisor = lambda employee: ASSIGNMENT[employee][1]

        def throw(message, exc=Exception):
            raise exc(message)
        FRAPPE.throw = throw
        FRAPPE.get_roles = lambda user: ROLES.get(user, set())

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(face_service, name, value)
        for name, value in self.saved_teams.items():
            setattr(teams, name, value)
        for name, value in self.saved_frappe.items():
            if value is None:
                delattr(FRAPPE, name)
            else:
                setattr(FRAPPE, name, value)

    def allowed(self, user, employee='worker', check='require_registrar'):
        try:
            getattr(face_service, check)(employee, user)
        except Refused:
            return False
        return True

    def test_the_hr_exec_of_the_project_the_hr_head_and_the_admin_register(self):
        for user in ('hrx', 'hr-manager', 'admin', 'manager'):
            self.assertTrue(self.allowed(user), user)

    def test_an_hr_user_who_is_no_hr_exec_of_the_project_registers_nobody(self):
        self.assertFalse(self.allowed('hr'))
        ASSIGNMENT['site-2-worker'] = ('site-2', 'x')
        try:
            self.assertFalse(self.allowed('hrx', 'site-2-worker'), 'another project')
        finally:
            del ASSIGNMENT['site-2-worker']

    def test_the_project_manager_neither_registers_nor_removes(self):
        # Owner, 1 December 2026: project managers approve and never do transactional work; one who also holds the
        # HR Head's role is refused too.
        for user in ('pm', 'pm-hr', 'elsewhere'):
            self.assertFalse(self.allowed(user), user)
            self.assertFalse(face_service.may_remove(user), user)
        self.assertTrue(face_service.may_enrol('pm', 'site-1', 'sup'), 'the standing and the list stay readable')

    def test_supervisors_and_engineers_no_longer_register(self):
        # P159: registration is HR's work (the HR Exec); the supervisor and engineer mark attendance.
        for user in ('sup', 'eng', 'other-sup', 'other-eng'):
            self.assertFalse(self.allowed(user), user)

    def test_nobody_removes_a_face_by_hand(self):
        for user in ('hr', 'hrx', 'hr-manager', 'admin', 'Administrator', 'pm', 'sup', 'eng', 'manager'):
            self.assertFalse(face_service.may_remove(user), user)

    def test_removal_is_refused_before_anything_is_read(self):
        for user in ('hr-manager', 'admin', 'pm', 'sup', 'eng'):
            face_service.require_user = lambda u=user: u
            FRAPPE.local.response.clear()
            with self.assertRaises(Refused) as refused:
                face_service.withdraw('worker', 'employment_ended')
            self.assertIn('never removed by hand', str(refused.exception), user)
            self.assertEqual(FRAPPE.local.response.get('code'), 'no_manual_removal', user)

    def test_nobody_registers_their_own_face_hr_included(self):
        # The MD, 1 December 2026: HR registers staff faces at the office; nobody registers their own.
        with self.assertRaises(Refused) as refused:
            face_service.require_registrar('self', 'self-hr')
        self.assertEqual(str(refused.exception), 'You cannot register your own face. HR registers it.')
        self.assertEqual(FRAPPE.local.response.get('code'), 'not_allowed')
        self.assertTrue(self.allowed('hr-manager', 'self'), 'another HR person registers it')

    def test_another_sites_project_manager_and_strangers_are_refused(self):
        self.assertFalse(self.allowed('elsewhere'))
        self.assertFalse(self.allowed('nobody'))

    def test_a_worker_without_a_site_only_the_hr_head_or_the_admin(self):
        for user in ('pm', 'sup', 'eng', 'hrx', 'hr'):
            self.assertFalse(self.allowed(user, 'unassigned'), user)
        self.assertTrue(self.allowed('hr-manager', 'unassigned'))
        self.assertTrue(self.allowed('admin', 'unassigned'))

    def test_the_refusal_names_who_may(self):
        with self.assertRaises(Refused) as refused:
            face_service.require_registrar('worker', 'other-sup')
        self.assertIn('HR Exec of the worker’s project, the HR Head or the admin', str(refused.exception))

    def test_registration_and_removal_use_their_own_rules(self):
        import inspect
        self.assertIn('require_registrar(worker.name, user)', inspect.getsource(face_service.enrol))
        withdraw = inspect.getsource(face_service.withdraw)
        self.assertLess(withdraw.index("'no_manual_removal'"), withdraw.index('may_remove(user)'),
                        'refused before anything else')
        self.assertIn("doc.status == 'Left'", inspect.getsource(face_service.on_employee_update))


if __name__ == '__main__':
    unittest.main()
