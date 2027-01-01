"""P371: every settings page of ours comes with its defaults, and saves as the form sends it.

The pages' own controllers and rules run here for real, on a small fake Frappe (stored Single values, an owner-less
bench session, no roles or versions yet). The test takes every Single doctype of the app, removes the stored values of
its number, tick and choice boxes as an old site has them, runs the after-migrate fill, loads the page as the form
does (an empty number shown and sent as 0) and saves it; it fails when any page refuses. It also checks that each page
default equals the code's default table where one exists, so filling a box never changes what runs.
"""
import datetime
import json
import importlib.abc
import importlib.util
import sys
import types
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FAKED = ('frappe', 'werkzeug', 'hrms', 'erpnext')


class Refused(Exception):
    pass


class Row(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class FakeModule(types.ModuleType):
    """A faked outside module: any name it does not set is a stand-in."""

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        value = mock.MagicMock(name=f'{self.__name__}.{name}')
        setattr(self, name, value)
        return value


class Finder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, name, path, target=None):
        if name.split('.')[0] in FAKED:
            return importlib.util.spec_from_loader(name, self, is_package=True)
        return None

    def create_module(self, spec):
        return FakeModule(spec.name)

    def exec_module(self, module):
        pass


class Document:
    """Frappe's Document as the settings controllers use it."""

    def __init__(self, doctype, values):
        self.__dict__.update(values)
        self.doctype, self.name, self.flags = doctype, doctype, Row()

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return None

    def get(self, key, default=None):
        value = self.__dict__.get(key)
        return default if value is None else value

    def set(self, key, value):
        self.__dict__[key] = value

    def is_new(self):
        return False

    def get_doc_before_save(self):
        return None


SITE = {}  # doctype: {field: stored value}


def throw(message, exc=None, title=None):
    raise Refused(message)


def install():
    for name in [n for n in sys.modules if n.split('.')[0] in FAKED or n.startswith('erpnext_drive_integrations')]:
        del sys.modules[name]
    sys.meta_path.insert(0, Finder())
    import frappe
    import frappe.model.document
    import frappe.utils
    frappe.model.document.Document = Document
    frappe.conf, frappe.flags, frappe.local = {}, Row(), types.SimpleNamespace()
    frappe.session = types.SimpleNamespace(user='Administrator')
    frappe.PermissionError = frappe.ValidationError = frappe.DoesNotExistError = Refused
    frappe.DuplicateEntryError = Refused
    frappe.throw, frappe._ = throw, (lambda text, *a: text)
    frappe.whitelist = lambda *a, **kw: (lambda fn: fn)
    frappe.get_all = frappe.get_list = lambda *a, **kw: []
    frappe.log_error = lambda *a, **kw: None
    frappe.db.get_singles_dict = lambda doctype, cast=False: dict(SITE.get(doctype, {}))
    frappe.db.get_single_value = lambda doctype, field, cast=False: SITE.get(doctype, {}).get(field)
    frappe.get_single = lambda doctype: Document(doctype, dict(SITE.get(doctype, {})))
    frappe.db.exists = lambda *a, **kw: True
    frappe.db.get_value = lambda *a, **kw: None
    frappe.db.get_default = lambda *a, **kw: None
    frappe.db.sql = lambda *a, **kw: []
    frappe.utils.cint = lambda v, default=0: int(float(v)) if str(v or '').strip() not in ('', 'None') else default
    frappe.utils.flt = lambda v, precision=None: float(v or 0)
    frappe.utils.cstr = lambda v: '' if v is None else str(v)
    frappe.utils.now_datetime = frappe.utils.get_datetime = lambda *a: datetime.datetime(2026, 12, 24, 9)
    frappe.utils.getdate = frappe.utils.today = lambda *a: datetime.date(2026, 12, 24)
    return frappe


frappe = install()
from erpnext_drive_integrations.operations import settings_defaults  # noqa: E402

PAGES = settings_defaults.single_doctypes()


def controller(doctype):
    """The page's own controller class, imported for real."""
    folder = doctype.lower().replace(' ', '_').replace('-', '_')
    for path in ROOT.glob(f'erpnext_drive_integrations/*/doctype/{folder}/{folder}.py'):
        module = importlib.import_module('.'.join(path.relative_to(ROOT).with_suffix('').parts))
        for value in vars(module).values():
            if isinstance(value, type) and issubclass(value, Document) and value is not Document:
                return value
    raise AssertionError(f'{doctype}: no controller')


def as_the_form_loads(meta, stored):
    """The values the form sends on Save: an empty number or tick is 0, a number is a number."""
    values = {}
    for f in meta.get('fields') or ():
        kind, value = f.get('fieldtype'), stored.get(f['fieldname'])
        if kind in ('Int', 'Check'):
            values[f['fieldname']] = 0 if settings_defaults.empty(value) else int(float(value))
        elif kind in ('Float', 'Percent', 'Currency'):
            values[f['fieldname']] = 0.0 if settings_defaults.empty(value) else float(value)
        elif kind == 'Select':
            values[f['fieldname']] = '' if value is None else str(value)
        elif kind not in ('Table', 'Table MultiSelect', 'Section Break', 'Column Break', 'Tab Break', 'HTML',
                          'Button', 'Heading'):
            values[f['fieldname']] = value
    return values


def save(doctype, stored):
    """The page's Save, as the form sends it, on a site that stores `stored`."""
    SITE[doctype] = dict(stored)
    doc = controller(doctype)(doctype, as_the_form_loads(PAGES[doctype], stored))
    if hasattr(type(doc), 'validate'):  # a page without checks of its own saves as it is
        doc.validate()
    return doc


class EveryPageSaves(unittest.TestCase):
    def test_the_app_has_its_settings_pages(self):
        for doctype in ('Phone App Settings', 'Notification Service Settings', 'Outside Chat Settings',
                        'File Link Settings', 'Phone Sign-up Settings', 'Field Face Settings'):
            self.assertIn(doctype, PAGES)
        self.assertGreaterEqual(len(PAGES), 17)

    def test_every_number_tick_and_choice_box_has_a_default(self):
        for doctype, meta in PAGES.items():
            for f in meta.get('fields') or ():
                if f.get('fieldtype') in settings_defaults.FILLED_TYPES:
                    self.assertNotIn(f.get('default'), (None, ''), f"{doctype}.{f['fieldname']}")

    def test_an_old_site_with_empty_boxes_saves_after_the_fill(self):
        for doctype, meta in PAGES.items():
            with self.subTest(doctype):
                old = {}  # as an old site has it: no stored number, tick or choice box
                filled = settings_defaults.to_fill(settings_defaults.defaults(meta), old)
                save(doctype, {**old, **filled})

    def test_without_the_fill_the_phone_app_page_is_refused_as_on_the_test_site(self):
        # The fault of 23 December 2026: the form sends 0 for the empty boxes and the range check refuses it.
        with self.assertRaises(Refused):
            save('Phone App Settings', {})

    def test_a_page_saved_with_each_default_keeps_it(self):
        for doctype, meta in PAGES.items():
            page_defaults = settings_defaults.defaults(meta)
            with self.subTest(doctype):
                doc = save(doctype, dict(page_defaults))
                for field, default in page_defaults.items():
                    self.assertTrue(settings_defaults.same(doc.get(field), default) or doc.get(field) == default,
                                    f'{doctype}.{field}: {doc.get(field)!r} after a save, default {default!r}')


class TheFill(unittest.TestCase):
    def test_only_empty_boxes_are_filled_and_a_stored_zero_is_kept(self):
        page = {'a': '9', 'b': '1', 'c': 'Either'}
        self.assertEqual(settings_defaults.to_fill(page, {'a': '0', 'b': None, 'c': ' '}), {'b': '1', 'c': 'Either'})
        self.assertEqual(settings_defaults.to_fill(page, {'a': '3', 'b': '0', 'c': 'HR Head'}), {})


def code_defaults():
    """{doctype: {field: the code's default}} from each module's default table, where one exists."""
    from erpnext_drive_integrations.custom_hr import app_settings, approval_rules, exception_rules, face_settings
    from erpnext_drive_integrations.file_archive import rules as archive_rules
    from erpnext_drive_integrations.file_links import rule_table, rules as file_rules
    from erpnext_drive_integrations.notifications import mail_rules, rules as notice_rules
    from erpnext_drive_integrations.notifications.patches import mail_alert_defaults
    from erpnext_drive_integrations.onboarding import monitor
    from erpnext_drive_integrations.outside_chat import rules as outside_rules
    from erpnext_drive_integrations.phone_app import crash_rules, signup_rules
    from erpnext_drive_integrations.portal import file_tabs, trace, web_app
    from erpnext_drive_integrations.purchase_dates import rules as purchase_rules
    from erpnext_drive_integrations.thinclient_sessions import rules as thin_rules
    timing = {f.name: getattr(notice_rules.DEFAULT, f.name) for f in notice_rules.dataclasses.fields(notice_rules.DEFAULT)}
    return {
        'Phone App Settings': {s.key: s.default for s in app_settings.SETTINGS
                               if s.kind in ('number', 'yes_no', 'choice')},
        'Field Face Settings': dict(face_settings.DEFAULTS),
        'Field Approval Settings': {approval_rules.field(k): v for k, v in approval_rules.DEFAULTS.items()},
        'Field Attendance Exception Settings': {s['key']: s['default'] for s in exception_rules.SETTINGS},
        'File Archive Settings': {s['key']: s['default'] for s in (*archive_rules.SETTINGS, *archive_rules.SWITCHES)},
        'File Link Settings': dict(file_rules.DEFAULTS),
        'File Rule': dict(rule_table.FIELDS),
        'Purchase Date Settings': dict(purchase_rules.SETTINGS),
        'Phone Sign-up Settings': dict(signup_rules.DEFAULTS),
        'Outside Chat Settings': {k: s['default'] for k, s in outside_rules.SETTING.items()},
        'Notification Service Settings': {**{k: v for k, v in timing.items() if isinstance(v, (bool, int, float))},
                                          **{k: d for k, (d, _, _) in mail_rules.LIMITS.items()},
                                          **mail_alert_defaults.SWITCHES},
        'Native Sign-in Settings': {'trace_keep_days': trace.KEEP_DEFAULT},
        'App Crash Settings': {s['key']: s['default'] for s in crash_rules.SETTINGS},
        'Mail Check Settings': {k: v[0] for k, v in monitor.SETTINGS.items()},
        'Desk File Tab Settings': {k: v[0] for k, v in file_tabs.SETTINGS.items()},
        'Desk Web Settings': {k: v[0] for table in (web_app.SETTINGS, web_app.NAME_SETTINGS) for k, v in table.items()},
        'Thin Client Profile Settings': {**{k: v[0] for k, v in thin_rules.SETTINGS.items()},
                                         **{k: v[0] for k, v in thin_rules.SWITCHES.items()}},
    }


class PageDefaultsAreTheCodeDefaults(unittest.TestCase):
    def test_each_page_default_equals_the_code_default(self):
        for doctype, table in code_defaults().items():
            page_defaults = settings_defaults.defaults(PAGES[doctype])
            for field, default in table.items():
                if field not in page_defaults:
                    continue
                with self.subTest(f'{doctype}.{field}'):
                    expected = int(default) if isinstance(default, bool) else default
                    self.assertTrue(settings_defaults.same(page_defaults[field], expected),
                                    f'page default {page_defaults[field]!r}, code default {default!r}')

    def test_the_tables_name_fields_the_pages_have(self):
        for doctype, table in code_defaults().items():
            fields = {f['fieldname'] for f in PAGES[doctype].get('fields') or ()}
            self.assertTrue(set(table) & fields, doctype)


class TheReleaseStep(unittest.TestCase):
    PAGES = {'Outside Chat Settings': {'fields': [{'fieldname': 'working_start_hour'}, {'fieldname': 'move_messages_max'}]},
             'Phone Sign-up Settings': {'fields': [{'fieldname': 'rekey_auto'}]}}

    def plan(self, changes, stored):
        return settings_defaults.plan(changes, self.PAGES, lambda d: stored.get(d, {}))

    def test_a_value_is_set_only_while_the_page_holds_a_value_it_may_replace(self):
        rows = self.plan([['Outside Chat Settings', 'working_start_hour', 9, ['', 0]],
                          ['Outside Chat Settings', 'move_messages_max', 10, ['', 0]],
                          ['Phone Sign-up Settings', 'rekey_auto', 0, ['', 0]]],
                         {'Outside Chat Settings': {'working_start_hour': '0', 'move_messages_max': '7'},
                          'Phone Sign-up Settings': {'rekey_auto': '0'}})
        self.assertEqual([r['outcome'] for r in rows], ['set', 'kept', 'already'])
        self.assertEqual(rows[0]['before'], '0')

    def test_an_empty_box_counts_as_empty(self):
        rows = self.plan([['Outside Chat Settings', 'working_start_hour', 9, ['']]], {})
        self.assertEqual((rows[0]['before'], rows[0]['outcome']), ('', 'set'))

    def test_a_page_or_field_not_ours_is_refused(self):
        with self.assertRaises(ValueError):
            self.plan([['System Settings', 'enable_mcp', 1, ['']]], {})
        with self.assertRaises(ValueError):
            self.plan([['Outside Chat Settings', 'no_such_field', 1, ['']]], {})
        with self.assertRaises(ValueError):
            self.plan([['Outside Chat Settings', 'working_start_hour', 9]], {})

    def test_set_decided_writes_directly_and_logs_each_page(self):
        with fake_site({'Outside Chat Settings': {'working_start_hour': '0', 'move_messages_max': '0'}}) as site:
            rows = settings_defaults.set_decided([['Outside Chat Settings', 'working_start_hour', 9, ['', 0]],
                                                  ['Outside Chat Settings', 'move_messages_max', 10, ['', 0]]],
                                                 'P371 test')
        self.assertEqual([r['outcome'] for r in rows], ['set', 'set'])
        self.assertEqual((site.values['Outside Chat Settings']['working_start_hour'],
                          site.values['Outside Chat Settings']['move_messages_max']), (9, 10))
        version, comment = site.logged
        self.assertEqual(json.loads(version['data'])['changed'],
                         [['working_start_hour', '0', 9], ['move_messages_max', '0', 10]])
        self.assertIn('P371 test', comment['content'])

    def test_a_page_that_fails_is_named_and_the_others_are_set(self):
        logged = []
        with fake_site({}, broken='Phone Sign-up Settings') as site, \
                mock.patch.object(frappe, 'log_error', lambda **kw: logged.append(kw['title'])), \
                mock.patch.object(frappe, 'get_traceback', lambda: '', create=True):
            rows = settings_defaults.set_decided([['Phone Sign-up Settings', 'rekey_auto', 0, ['']],
                                                  ['Outside Chat Settings', 'working_start_hour', 9, ['']]],
                                                 'P371 test')
        self.assertEqual([r['outcome'] for r in rows], ['failed', 'set'])
        self.assertEqual(logged, ['P371 test: the decided values of Phone Sign-up Settings could not be set'])
        self.assertEqual(site.values['Outside Chat Settings']['working_start_hour'], 9)

    def test_a_reason_is_needed(self):
        with self.assertRaises(ValueError):
            settings_defaults.set_decided([], '')


class fake_site:
    """A site's stored Single values for the direct writes: tabSingles rows, set_single_value, and what is logged."""

    def __init__(self, values, broken=None):
        self.values = {d: dict(v) for d, v in values.items()}
        self.logged, self.broken = [], broken

    def set(self, doctype, field, value, update_modified=True):
        if doctype == self.broken:
            raise RuntimeError('broken')
        self.values.setdefault(doctype, {})[field] = value

    def __enter__(self):
        self.patches = [
            mock.patch.object(frappe.db, 'sql', lambda q, args: list(self.values.get(args[0], {}).items())),
            mock.patch.object(frappe.db, 'set_single_value', self.set, create=True),
            mock.patch.object(frappe, 'get_doc', lambda doc: self.logged.append(doc) or mock.MagicMock(), create=True)]
        for patch in self.patches:
            patch.start()
        return self

    def __exit__(self, *exc):
        for patch in reversed(self.patches):
            patch.stop()


class TheLateLimitAtTheRelease(unittest.TestCase):
    """One limit of 5 days (owner, 30 December 2026): a stored 7, the old default, becomes 5; anything else stays."""

    PAGE, FIELD = 'Phone App Settings', 'late_save_max_days'

    @staticmethod
    def run_it():
        import contextlib
        import io
        from erpnext_drive_integrations.operations.patches import late_limit_five_days
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            late_limit_five_days.execute()
        return said.getvalue().splitlines()

    def test_seven_becomes_five_with_one_line_and_again_changes_nothing(self):
        with fake_site({self.PAGE: {self.FIELD: '7', 'lock_misses': '7'}}) as site:
            lines = self.run_it()
            self.assertEqual(site.values[self.PAGE], {self.FIELD: 5, 'lock_misses': '7'}, 'only this box')
            self.assertEqual(len(lines), 1)
            self.assertIn('late_save_max_days: 7 -> 5: set', lines[0])
            version, _ = site.logged
            self.assertEqual(json.loads(version['data'])['changed'], [[self.FIELD, '7', 5]])
            self.run_it()
            self.assertEqual((site.values[self.PAGE][self.FIELD], len(site.logged)), (5, 2), 'twice is once')

    def test_another_number_and_none_stay(self):
        from erpnext_drive_integrations.custom_hr import app_settings
        for stored in ({self.FIELD: '3'}, {self.FIELD: '30'}, {self.FIELD: ''}, {}):
            with self.subTest(stored=stored), fake_site({self.PAGE: stored}) as site:
                self.run_it()
                self.assertEqual((site.values[self.PAGE], site.logged), (stored, []))
        self.assertEqual(app_settings.resolve({})[self.FIELD], 5, 'nothing stored reads as the new default')

    def test_it_runs_in_the_migrate(self):
        text = (ROOT / 'erpnext_drive_integrations/patches.txt').read_text(encoding='utf-8')
        self.assertIn('erpnext_drive_integrations.operations.patches.late_limit_five_days',
                      text.split('[post_model_sync]', 1)[1].split())


class TheFileRuleAtTheRelease(unittest.TestCase):
    """Endings added to chat's old list go on counting, now in the table for all files; its own old ones are in the code."""

    def test_only_what_was_added_moves(self):
        import contextlib
        import io
        from erpnext_drive_integrations.operations.patches import file_rule
        for stored, after in (({}, {}), ({file_rule.OLD: 'exe\nmsi\n.DWG\nscr\niso'}, {'more_programs': 'dwg\niso'}), ({file_rule.OLD: 'exe\nbad ending'}, {}), ({file_rule.OLD: 'pl\nrun\nx-y'}, {'more_programs': 'x-y'})):
            with fake_site({file_rule.OLD_PAGE: dict(stored)}) as site, contextlib.redirect_stdout(io.StringIO()) as said:
                file_rule.execute()
                file_rule.execute()
                self.assertEqual(site.values.get('File Rule', {}), after)
                self.assertEqual('not carried over' in said.getvalue(), 'bad ending' in stored.get(file_rule.OLD, ''))

    def test_it_runs_in_the_migrate(self):
        text = (ROOT / 'erpnext_drive_integrations/patches.txt').read_text(encoding='utf-8')
        self.assertIn('erpnext_drive_integrations.operations.patches.file_rule', text.split('[post_model_sync]', 1)[1].split())


class TheClosingAtNoonAtTheRelease(unittest.TestCase):
    """The HR Head is told at noon (owner, 30 December 2026): a stored 20, the old default, becomes 12; anything else stays."""

    PAGE, FIELD = 'Phone App Settings', 'attendance_closing_head_hour'

    @staticmethod
    def run_it():
        import contextlib
        import io
        from erpnext_drive_integrations.operations.patches import closing_at_noon
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            closing_at_noon.execute()
        return said.getvalue().splitlines()

    def test_twenty_becomes_twelve_with_one_line_and_again_changes_nothing(self):
        with fake_site({self.PAGE: {self.FIELD: '20', 'attendance_closing_hours': '2'}}) as site:
            lines = self.run_it()
            self.assertEqual(site.values[self.PAGE], {self.FIELD: 12, 'attendance_closing_hours': '2'}, 'only this box')
            self.assertEqual(len(lines), 1)
            self.assertIn('attendance_closing_head_hour: 20 -> 12: set', lines[0])
            self.run_it()
            self.assertEqual((site.values[self.PAGE][self.FIELD], len(site.logged)), (12, 2), 'twice is once')

    def test_another_hour_and_none_stay(self):
        from erpnext_drive_integrations.custom_hr import app_settings
        for stored in ({self.FIELD: '18'}, {self.FIELD: '12'}, {self.FIELD: ''}, {}):
            with self.subTest(stored=stored), fake_site({self.PAGE: stored}) as site:
                self.run_it()
                self.assertEqual((site.values[self.PAGE], site.logged), (stored, []))
        self.assertEqual(app_settings.resolve({})[self.FIELD], 12, 'nothing stored reads as the new default')

    def test_it_runs_in_the_migrate(self):
        text = (ROOT / 'erpnext_drive_integrations/patches.txt').read_text(encoding='utf-8')
        self.assertIn('erpnext_drive_integrations.operations.patches.closing_at_noon', text.split('[post_model_sync]', 1)[1].split())


class TheReportTableAtTheRelease(unittest.TestCase):
    """A scheduled report's mail holds only the link (owner, 31 December 2026): a stored 1, the old default, becomes 0."""

    PAGE, FIELD = 'File Link Settings', 'erp_report_in_text'

    @staticmethod
    def run_it():
        import contextlib
        import io
        from erpnext_drive_integrations.operations.patches import report_table_off
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            report_table_off.execute()
        return said.getvalue().splitlines()

    def test_one_becomes_nought_with_one_line_and_again_changes_nothing(self):
        with fake_site({self.PAGE: {self.FIELD: '1', 'mail_files_max': '10'}}) as site:
            lines = self.run_it()
            self.assertEqual(site.values[self.PAGE], {self.FIELD: 0, 'mail_files_max': '10'}, 'only this box')
            self.assertEqual(len(lines), 1)
            self.assertIn('erp_report_in_text: 1 -> 0: set', lines[0])
            self.run_it()
            self.assertEqual((site.values[self.PAGE][self.FIELD], len(site.logged)), (0, 2), 'twice is once')

    def test_off_and_none_stay(self):
        for stored in ({self.FIELD: '0'}, {self.FIELD: ''}, {}):
            with self.subTest(stored=stored), fake_site({self.PAGE: stored}) as site:
                self.run_it()
                self.assertEqual((site.values[self.PAGE], site.logged), (stored, []))

    def test_it_runs_in_the_migrate(self):
        text = (ROOT / 'erpnext_drive_integrations/patches.txt').read_text(encoding='utf-8')
        self.assertIn('erpnext_drive_integrations.operations.patches.report_table_off', text.split('[post_model_sync]', 1)[1].split())


class TheDecidedValuesAtTheRelease(unittest.TestCase):
    """The five values of 23 December 2026: set by a one-time patch in the update's migrate, before the fill."""

    @staticmethod
    def patch():
        from erpnext_drive_integrations.operations.patches import decided_settings_values
        return decided_settings_values

    def test_it_is_a_post_model_sync_patch_so_it_runs_before_the_after_migrate_fill(self):
        text = (ROOT / 'erpnext_drive_integrations/patches.txt').read_text(encoding='utf-8')
        post = text.split('[post_model_sync]', 1)[1]
        self.assertIn('erpnext_drive_integrations.operations.patches.decided_settings_values', post.split())

    def test_the_values_are_on_their_pages(self):
        rows = settings_defaults.plan(self.patch().DECIDED, PAGES, lambda d: {})
        self.assertEqual({(r['doctype'], r['field']): r['after'] for r in rows}, {
            ('Notification Service Settings', 'notice_mail'): 1,
            ('Outside Chat Settings', 'working_start_hour'): 9,
            ('Outside Chat Settings', 'move_messages_max'): 10,
            ('Phone Sign-up Settings', 'rekey_auto'): 0})

    def update(self, stored):
        """The site's values after the update's patch. The after-migrate `settings_fill.fill` touches empty boxes only."""
        with fake_site(stored) as site:
            self.patch().execute()
        return site.values

    def decided(self, values):
        return (values['Notification Service Settings']['notice_mail'],
                values['Outside Chat Settings']['working_start_hour'],
                values['Outside Chat Settings']['move_messages_max'],
                values['Phone Sign-up Settings']['rekey_auto'])

    def test_a_site_with_the_boxes_empty_ends_with_the_decided_values_not_the_page_defaults(self):
        values = self.update({})
        self.assertEqual([int(float(v)) for v in self.decided(values)], [1, 9, 10, 0])

    def test_a_site_where_the_data_fix_stored_what_ran_ends_with_the_decided_values(self):
        values = self.update({'Notification Service Settings': {'notice_mail': '0'},
                              'Outside Chat Settings': {'working_start_hour': '0', 'move_messages_max': '0'},
                              'Phone Sign-up Settings': {'rekey_auto': '0'}})
        self.assertEqual([int(float(v)) for v in self.decided(values)], [1, 9, 10, 0])

    def test_a_value_an_admin_set_since_is_kept(self):
        values = self.update({'Outside Chat Settings': {'working_start_hour': '8', 'move_messages_max': '5'},
                              'Phone Sign-up Settings': {'rekey_auto': '1'}})
        self.assertEqual([int(float(v)) for v in self.decided(values)], [1, 8, 5, 1])


if __name__ == '__main__':
    unittest.main()
