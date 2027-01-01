"""An old record of somebody else that Frappe refuses today does not end an update half done (migrate_steps.py), and no step that keeps
something closed is passed over. The real rows, with the real Frappe: tools/new_site/old_rows.py."""
import ast
import importlib
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
APP = ROOT / 'erpnext_drive_integrations'


class Refused(Exception):
    pass


class Deadlock(Exception):
    pass


class Steps(unittest.TestCase):
    def setUp(self):
        self.events, self.kept, self.of_the_form = [], {}, set()
        frappe = mock.MagicMock(name='frappe')
        frappe.ValidationError, frappe.QueryDeadlockError = Refused, Deadlock
        frappe.db.savepoint = lambda name: self.events.append(f'point {name}')
        frappe.db.rollback = lambda save_point=None: self.events.append(f'back {save_point}')
        frappe.db.get_value = lambda doctype, where, field: self.kept.get((where['dt'], where['fieldname']))
        frappe.get_meta = lambda doctype: types.SimpleNamespace(has_field=lambda name: name in self.of_the_form)
        frappe.get_traceback = lambda: 'the trace'
        frappe._ = lambda text: {'Our label': 'Unser Feld'}.get(text, text)
        frappe.log_error = lambda title=None, message=None: self.events.append(f'log {title}')
        self.field = types.ModuleType('custom_field')
        self.field.create_custom_fields = self.create
        self.answers = []
        base = 'frappe.custom.doctype.custom_field'
        modules = {'frappe': frappe, 'frappe.custom': types.ModuleType('a'), 'frappe.custom.doctype': types.ModuleType('b'),
                   base: types.ModuleType('c'), base + '.custom_field': self.field}
        patch = mock.patch.dict(sys.modules, modules)
        patch.start()
        self.addCleanup(patch.stop)
        sys.modules.pop('erpnext_drive_integrations.migrate_steps', None)
        self.steps = importlib.import_module('erpnext_drive_integrations.migrate_steps')
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.migrate_steps', None)

    def create(self, fields, ignore_validate=False, update=False):
        self.events.append(f'create {ignore_validate} {update}')
        answer = self.answers.pop(0) if self.answers else None
        if answer:
            raise answer

    FIELDS = {'Supplier': [{'fieldname': 'ours', 'label': 'Our label', 'fieldtype': 'Data'}, {'fieldname': 'rows', 'fieldtype': 'Table', 'options': 'Our Row'}]}

    def test_a_step_that_works(self):
        self.assertEqual(self.steps.go_on(lambda a: a + 1, 1), 2)
        self.assertEqual(self.events, ['point comfort_step'])

    def test_a_step_of_comfort_that_fails_is_undone_and_named(self):
        def menu_link():
            raise Refused('old row')
        with mock.patch('builtins.print') as printed:
            self.assertIsNone(self.steps.go_on(menu_link))
        said = 'menu_link: not done at this update, the rest went on'
        self.assertEqual(self.events, ['point comfort_step', 'back comfort_step', f'log {said}'])
        printed.assert_called_once_with(said)

    def test_it_goes_on_when_a_changed_table_ended_the_savepoint(self):
        with mock.patch.object(self.steps.frappe.db, 'rollback', side_effect=RuntimeError('SAVEPOINT does not exist')), mock.patch('builtins.print'):
            self.steps.go_on(lambda: 1 / 0)
        self.assertTrue(self.events[-1].startswith('log '))

    def test_a_deadlock_stops_the_update(self):
        def menu_link():
            raise Deadlock
        with self.assertRaises(Deadlock):
            self.steps.go_on(menu_link)

    def test_our_fields_with_nothing_old(self):
        self.steps.own_fields(self.FIELDS)
        self.assertEqual(self.events, ['point own_fields', 'create False True'])

    def test_our_fields_beside_an_old_one_that_does_not_pass(self):
        for kept in ({}, {('Supplier', 'ours'): 'Data', ('Supplier', 'rows'): 'Table'}):
            self.events, self.kept, self.answers = [], kept, [Refused('Invalid Filters for field <strong>Colours</strong>')]
            self.of_the_form = set(['ours', 'rows'] if kept else [])
            with mock.patch('builtins.print') as printed:
                self.steps.own_fields(self.FIELDS)
            printed.assert_called_once_with('Fields made although an older one does not pass: Supplier')
            self.assertEqual(self.events, ['point own_fields', 'create False True', 'back own_fields', 'create True True',
                                           'log Fields made although an older one does not pass: Supplier'])

    def test_a_message_that_names_one_of_ours_stops_the_update(self):
        for said in ('Fieldname <b>ours</b> is no good', 'Supplier: Our label cannot be unique', 'Unser Feld: falsch', 'DocType Our Row not found'):
            self.events, self.answers = [], [Refused(said)]
            with self.assertRaises(Refused):
                self.steps.own_fields(self.FIELDS)
            self.assertEqual(self.events, ['point own_fields', 'create False True', 'back own_fields'], said)

    def test_what_is_wrong_with_ours_stops_the_update(self):
        for kept, form in (({('Supplier', 'ours'): 'Link'}, {'ours'}), ({}, {'ours'})):   # another type; the app has that name now
            self.events, self.kept, self.of_the_form, self.answers = [], kept, form, [Refused('another')]
            with self.assertRaises(Refused):
                self.steps.own_fields(self.FIELDS)
            self.assertNotIn('create True True', self.events)
        self.kept, self.of_the_form, self.answers = {}, set(), [Refused('other'), RuntimeError('the table')]
        with self.assertRaises(RuntimeError):
            self.steps.own_fields(self.FIELDS)


class TheCode(unittest.TestCase):
    """What is passed over, and that nothing goes round the helper."""

    def test_only_steps_of_comfort_are_passed_over(self):
        found = {}
        for path in APP.rglob('*.py'):
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if isinstance(node, ast.Call) and getattr(node.func, 'id', getattr(node.func, 'attr', None)) == 'go_on':
                    found.setdefault(path.relative_to(APP).as_posix(), []).append(ast.unparse(node.args[0]))
        self.assertEqual(found, {'custom_hr/setup.py': ['hr_reads_its_own_words', 'integrate_hr_navigation'],
                                 'day_closing/setup.py': ['quick'],     # an index: without it the list is only slower
                                 'onboarding/setup.py': ['coordinator_permissions', 'projects_navigation', 'buying_navigation']})

    def test_no_step_checks_the_whole_form_of_somebody_else(self):
        for path in APP.rglob('*.py'):
            text = path.read_text(encoding='utf-8')
            if path.name != 'migrate_steps.py':
                self.assertNotIn('import create_custom_fields', text, path)
            for node in ast.walk(ast.parse(text)):
                name = getattr(node.func, 'id', None) if isinstance(node, ast.Call) else None
                given = {each.arg: ast.unparse(each.value) for each in node.keywords} if name else {}
                if name == 'make_property_setter':
                    self.assertEqual(given.get('validate_fields_for_doctype'), 'False', path)
                if name == 'update_permission_property':
                    self.assertEqual(given.get('validate'), 'False', path)

    def test_a_role_comes_off_an_account_that_holds_an_old_link(self):
        for file, function in (('custom_hr/personal_roles.py', 'take'), ('custom_hr/personal_data.py', 'sync_owner'),
                               ('custom_hr/installed.py', '_role'), ('portal/native_app.py', '_write')):
            tree = ast.parse((APP / file).read_text(encoding='utf-8'))
            body = next(ast.unparse(node) for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == function)
            self.assertLess(body.index('doc.flags.ignore_links = True'), re.search(r'doc\.save\(|_save_account\(', body).start(), file)


if __name__ == '__main__':
    unittest.main()
