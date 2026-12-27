"""Text with template code reads no personal data (custom_hr/personal_templates.py). Rendered with the real Jinja."""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from jinja2 import DebugUndefined
from jinja2.sandbox import SandboxedEnvironment

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from owner_site import A, OwnerSite, Row, fake  # noqa: E402

from erpnext_drive_integrations.custom_hr import personal_doors, real_calls  # noqa: E402
from erpnext_drive_integrations.custom_hr import personal_templates as templates  # noqa: E402

ROWS = {'tabSalary Slip': 'PAY', 'tabEmployee': 'Asha', 'tabCompany': 'Acme'}


class Database:
    def __init__(self):
        self.seen = []

    def sql(self, query, values=None):
        self.seen.append(query)
        return next((value for table, value in ROWS.items() if f'`{table}`' in query), '')

    def get_value(self, doctype, filters=None, fieldname='name', *_, **_more):
        name, field = filters, fieldname
        if doctype == 'Bank Account' and field == 'party_type':
            self.sql('SELECT `party_type` FROM `tabBank Account`')
            return 'Employee' if name == 'THEIRS' else 'Supplier'
        return self.sql(f'SELECT `{field}` FROM `tab{doctype}` WHERE name=%s', name)

    def get_list(self, doctype, fields=('name',), *_, **_more):
        fields = [each if isinstance(each, str) else str(each) for each in fields or ()]
        return self.sql(f'SELECT {", ".join(fields)} FROM `tab{doctype}`')

    def get_single_value(self, doctype, fieldname, cache=True, **_):
        return self.sql(f'SELECT value FROM `tabSingles` WHERE doctype={doctype!r}') or 'single'

    def get_default(self, key, parent='__default'):
        return f'{key} of {parent}'

    def set_value(self, doctype, name, field, value):
        return self.sql(f'UPDATE `tab{doctype}` SET `{field}`=%s', value)

    def exists(self, doctype, name=None):
        return bool(self.sql(f'SELECT name FROM `tab{doctype}`'))

    count = exists

    def get_tables(self, cached=True):
        return [f'tab{each}' for each in ('Company', 'Employee', 'User', 'Salary Slip', 'Singles')]


class Templates(OwnerSite):
    def setUp(self):
        super().setUp()
        kind = type('Database', (Database,), {})
        self.db = db = kind()

        def get_doc(doctype, name=None, order_by=None):
            db.sql(f'SELECT * FROM `tab{doctype}` WHERE name=%s', name)
            return Row(doctype=doctype, name=name, employee_name='Asha', date_of_birth='1990-01-01', birth_date='1990-01-01',
                       reset_password_key='R', party_type='Employee' if name == 'THEIRS' else 'Supplier', bank_account_no='123')

        def cached(doctype, name=None):   # from memory: no query is sent
            return Row(doctype=doctype, name=name, net_pay=7, date_of_birth='1990-01-01', employee_name='Asha')

        def restricted():
            return {'frappe': {'get_doc': get_doc, 'get_cached_doc': cached, 'get_last_doc': get_doc, 'get_all': db.get_list,
                               'get_list': db.get_list, 'qb': object(), 'make_get_request': print, 'render_template': self.render,
                               'db': {'sql': db.sql, 'get_value': db.get_value, 'get_all': db.get_list, 'get_list': db.get_list,
                                      'exists': db.exists, 'count': db.count, 'get_single_value': db.get_single_value, 'get_default': db.get_default,
                                      'get_values': db.get_value}}}

        def every():
            out = restricted()
            out['frappe']['db']['set_value'] = db.set_value
            return {**out, 'run_script': print, 'FrappeClient': print}

        def get_jenv(restrict_globals=None):
            env = SandboxedEnvironment(undefined=DebugUndefined)
            env.globals.update(every(), app_method=lambda: db.sql('SELECT net_pay FROM `tabSalary Slip`'))
            return env

        class Page:
            def render_template(page):
                return self.render(page.source)
        self.jinja = types.SimpleNamespace(get_jenv=get_jenv)
        self.workflow = types.SimpleNamespace(get_workflow_safe_globals=lambda: {'frappe': {'db': {
            'get_value': db.get_value, 'get_list': db.get_list}}})
        self.page = types.SimpleNamespace(TemplatePage=Page)
        self.search = types.SimpleNamespace(sanitize_searchfield=lambda field: None)
        def get_all(doctype, **more):   # Frappe's own reading of the record types
            return ['Company', 'Project'] if doctype == 'DocType' else []

        def get_meta(doctype):
            return types.SimpleNamespace(get_field=lambda name: {'person': Row(options='Employee'), 'sign_up': Row(options='Phone Sign-up Request'),
                                                                 'company': Row(options='Company'), 'account': Row(options='Bank Account')}.get(name))
        fake.cache.data.clear()
        names = {'frappe.desk': types.SimpleNamespace(search=self.search), 'frappe.desk.search': self.search, 'frappe.utils.jinja': self.jinja, 'frappe.model.workflow': self.workflow,
                 'frappe.utils.safe_exec': types.SimpleNamespace(render_safe_globals=restricted, get_safe_globals=every),
                 'frappe.database.database': types.SimpleNamespace(Database=kind),
                 'frappe.website.page_renderers.template_page': self.page}
        packages = ('frappe.database', 'frappe.model', 'frappe.website', 'frappe.website.page_renderers')
        for name in packages:
            names[name] = types.ModuleType(name)
        names['frappe.model'].workflow, names['frappe.website.page_renderers'].template_page = self.workflow, self.page
        self.app = tempfile.TemporaryDirectory()
        self.addCleanup(self.app.cleanup)
        folder = os.path.join(self.app.name, 'accounts', 'print_format', 'voucher')
        os.makedirs(folder)
        self.standard = "{{ frappe.db.sql('SELECT x FROM `tabGL Entry`') }}-{{ app_method() }}"
        with open(os.path.join(folder, 'voucher.html'), 'w', encoding='utf-8') as file:
            file.write(self.standard + '\n')
        for patch in (mock.patch.dict(sys.modules, names), mock.patch.object(fake.utils, 'jinja', self.jinja, create=True),
                      mock.patch.object(fake.utils, 'safe_exec', names['frappe.utils.safe_exec'], create=True),
                      mock.patch.object(fake, 'db', db), mock.patch.object(templates, '_own', None),
                      mock.patch.dict(templates._classes, clear=True), mock.patch.object(fake, 'get_jenv', get_jenv, create=True),
                      mock.patch.object(fake, 'get_all', get_all, create=True), mock.patch.object(fake, 'get_meta', get_meta, create=True),
                      mock.patch.object(fake, 'get_installed_apps', lambda: ['a'], create=True),
                      # the calls and the charts have tests of their own (test_real_calls.py, test_personal_doors.py)
                      mock.patch.object(real_calls, 'install'), mock.patch.object(real_calls, 'check_request'), mock.patch.object(personal_doors, 'install'),
                      mock.patch.object(fake, 'get_app_path', lambda app: self.app.name, create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        templates.install()

    def render(self, text, **context):
        return self.jinja.get_jenv().from_string(text).render(**context)

    def refused(self, text, **context):
        with self.assertRaises(Exception, msg=text) as caught:
            self.render(text, **context)
        self.assertIn('no personal data', str(caught.exception), text)

    def test_no_text_reads_a_personal_record(self):
        for text in ("{{ frappe.db.sql('SELECT net_pay FROM `tabSalary Slip`') }}", "{{ frappe.db.sql('select amount from `tabSalary Detail`') }}",
                     "{{ frappe.db.get_value('Salary Slip', 'S1', 'net_pay') }}", "{{ frappe.get_all('Leave Application') }}",
                     "{{ frappe.get_doc('Employee Grievance', 'G') }}", "{{ frappe.get_cached_doc('Salary Slip', 'S').net_pay }}",
                     "{{ frappe.db.get_value('Employee', 'E', 'date_of_birth') }}", "{{ frappe.db.get_value('Employee', {'pan_number': 'X'}, 'name') }}",
                     "{{ frappe.db.get_list('Employee', fields=['*']) }}", "{{ frappe.db.get_value('User', 'u', 'birth_date') }}",
                     "{{ frappe.db.sql('select debit from `tabGL Entry`') }}", "{{ frappe.db.sql('select iban from `tabBank Account`') }}",
                     "{{ frappe.db.sql('select sid from tabSessions') }}", "{{ frappe.get_all('Communication') }}",
                     "{{ frappe.get_doc('Bank Account', 'THEIRS') }}", "{{ frappe.db.get_value('Bank Account', {'party': 'E'}, 'iban') }}",
                     "{{ frappe.db.get_value('Bank Account', 'THEIRS', 'iban') }}", "{{ app_method() }}",
                     "{{ frappe.render_template(\"{{ app_method() }}\") }}", "{% set f = frappe.db.sql %}{{ f('SELECT net_pay FROM `tabSalary Slip`') }}"):
            self.refused(text)

    def test_no_filter_or_order_tells_what_is_hidden(self):
        for text in ("frappe.get_last_doc('Employee', {'name': 'X', 'ctc': ['>', 50000]})", "frappe.get_last_doc('Employee', order_by='ctc desc')",
                     "frappe.get_doc('Employee', {'name': 'X', 'ctc': ['>', 5]})", "frappe.get_cached_doc('Employee', {'date_of_birth': '1990-01-01'})",
                     "frappe.get_doc('User', {'birth_date': '1990-01-01'})", "frappe.get_last_doc('User', {'BIRTH_DATE': '1990-01-01'})",
                     "frappe.get_last_doc('Bank Account', {'iban': ['like', 'DE%']})", "frappe.get_doc('Bank Account', {'iban': 'x'})",
                     "frappe.get_last_doc('Employee', {'user_id.birth_date': 'x'})", "frappe.get_doc('Employee', name={'ctc': 5})",
                     "frappe.get_all('Company', filters={'person.ctc': 5})", "frappe.get_all('Company', filters={'sign_up.score': ['>', 0.4]})",
                     "frappe.db.sql('select * from tabUser')", "frappe.get_all('Employee', filters=[['Employee Education', 'school_univ', 'like', 'a%']])",
                     "frappe.db.get_value('Employee', 'X', 'pas\u017fport_number')",   # MariaDB takes the long s for an s
                     "frappe.db.sql('select u.* from `tabUser` u')"):
            self.refused('{{ ' + text + ' }}')
        self.db.seen.clear()
        for text in ("frappe.get_last_doc('Employee', {'name': 'X'}).employee_name", "frappe.get_last_doc('Company').name",
                     "frappe.get_all('Company', filters={'company.phone_no': 5})", "frappe.db.sql('select count(*) from tabUser')"):
            self.render('{{ ' + text + ' }}')
        self.assertTrue(self.db.seen)

    def test_a_bank_account_is_read_by_its_plain_name_only(self):
        for call in ("get_all('Bank Account', 'party,iban')", "get_list('Bank Account', 'party,iban')", "db.get_all('Bank Account', 'party,iban')",
                     "db.get_list('Bank Account', 'party')", "get_all('Bank Account', filters='OURS', fields=['iban'])", "get_all('Bank Account')",
                     "db.count('Bank Account', 'OURS')", "db.exists('Bank Account', 'OURS')", "get_last_doc('Bank Account')", "get_last_doc('Bank Account', 'OURS')",
                     "db.get_value('Bank Account', None, 'iban')", "db.get_value('Bank Account', '', 'iban')", "db.get_value('Bank Account', ['OURS'], 'iban')",
                     "db.get_value('Bank Account', {'name': 'OURS'}, 'iban')", "db.get_value('Bank Account', fieldname='iban')", "db.get_value('Bank Account', 'OURS', '*')",
                     "db.get_value('Bank Account', 'OURS', 'iban', for_update=True)", "db.get_value('Bank Account', filters='THEIRS', fieldname='iban')",
                     "db.get_single_value('Bank Account', 'iban')", "get_doc('Bank Account', name={'iban': 'x'})",
                     "get_all('Company', filters=[['Bank Account', 'iban', 'like', 'DE%']])", "get_all('Company', ['`tabBank Account`.iban'])",
                     "get_all('Company', ['account.iban'])", "get_all('Company', {'account.iban': 'x'})", "get_all('Company', order_by='account.iban desc')"):
            self.refused('{{ frappe.' + call + ' }}')
        self.db.seen.clear()
        self.render("{{ frappe.db.get_value('Bank Account', 'OURS', ['bank', 'iban']) }}{{ frappe.db.get_value('Bank Account', filters='OURS', fieldname='iban') }}")
        self.assertEqual(len([each for each in self.db.seen if '`iban`' in each or 'iban' in each]), 2, self.db.seen)

    def test_every_form_of_every_read_is_understood_or_refused(self):
        """The arguments of Frappe's own functions: by place and by name, fields and filters in either order, and every place that takes a field."""
        for call in ("get_all('Employee', {{'ctc': 5}})", "get_all('Employee', [['ctc', '>', 5]])", "get_all('Employee', fields={{'ctc': 5}}, filters=['name'])",
                     "get_all('Employee', ['name'], ['name', 'ctc'])", "get_all('Employee', 'name, ctc')", "get_all('Employee', ['ctc as name'])",
                     "get_all('Employee', pluck='ctc')", "get_all('Employee', or_filters={{'ctc': 5}})", "get_all('Employee', group_by='ctc')",
                     "get_all('Employee', order_by='name, ctc desc')", "get_all('Employee', ['name'], None, None, 'ctc')", "get_all('Employee', ['name'], None, None, None, 'ctc')",
                     "get_all('Employee', '*')", "get_all('Employee', [{{'MAX': 'ctc', 'as': 'x'}}])", "get_all('Employee', [{{'education': ['name']}}])",
                     "get_all('Employee', ['`tabEmployee`.name'])", "get_all('Employee', ['user_id.name'])", "get_all('Employee', filters=[[['ctc', '=', 5], 'or', ['name', '=', 'x']]])",
                     "get_all('Employee', filters=['ctc', 'like', '5'])", "get_all('Employee', filters=['Employee', 'ctc', 'like', '5'])",
                     "get_all('Employee', filters=[['User', 'name', '=', 'x']])", "get_all('Employee', user='a')", "get_all('Employee', update={{'a': 1}})",
                     "get_all('Employee', reference_doctype='x')", "get_all('Employee', limit=[1])", "get_all('Employee', ['name'], None, None, None, None, 1, 1, 1, 1, 1, 1)",
                     "get_all('User', ['name', 'api_key'])", "get_all('User', filters={{'reset_password_key': ['like', 'a%']}})", "get_all('User', 'RESET_PASSWORD_KEY')",
                     "db.get_value('Employee', {{'name': 'E'}}, 'ctc')", "db.get_value('Employee', 'E', ['name', 'ctc'])", "db.get_value('Employee', 'E', 'name', order_by='ctc')",
                     "db.get_value('Employee', 'E', 'name', False, False, False, 'ctc')", "db.get_value('Employee', 'E', 'name', skip_locked=True)",
                     "db.exists('Employee', {{'ctc': 5}})", "db.exists({{'doctype': 'Employee', 'ctc': 5}})", "db.count('Employee', {{'ctc': ['>', 5]}})",
                     "db.count('Employee', filters=[['ctc', '>', 5]])", "db.get_single_value('Employee', 'name')", "db.get_single_value('Salary Slip', 'name')",
                     "get_doc('Employee', 'E', 'x')", "get_doc('Employee', 'E', for_update=True)", "get_doc({{'doctype': 'Employee'}})", "get_cached_doc('Employee', ['E'])",
                     "get_all('Company', [{{'SUM': 'person.ctc', 'as': 'x'}}])", "get_all('Company', [{{'SUM': [{{'MAX': 'person.ctc'}}]}}])", "get_all('Company', [{{'person': ['ctc']}}])",
                     "get_all('Company', [{{'sign_up': ['score']}}])", "get_all('Company', ['person.ctc as x'])", "get_all('Company', order_by='sign_up.score')",
                     "get_all('Company', [['Salary Slip', 'net_pay', '>', 5]])", "get_all('Company', [['name', '=', 'x'], 'and', ['person.ctc', '>', 5]])",
                     "get_all('Company', ['tabSalary Slip.net_pay'])", "get_all('Company', ['nothing.name'])", "get_all('Company', {{'name': {{'a': 1}}}})",
                     "db.get_default('company', 'somebody')", "db.get_default('')", "db.get_default(None)"):
            self.refused('{{ frappe.' + call.replace('{{', '{').replace('}}', '}') + ' }}')
        self.db.seen.clear()
        for call in ("get_all('Employee', {'status': 'Active'}, ['name', 'employee_name'])", "get_all('Employee', 'name, employee_name', {'department': ['in', ['A', 'B']]})",
                     "get_all('Employee', ['name as who'], order_by='employee_name asc', limit=5)", "get_all('Employee', pluck='name')",
                     "get_all('Employee', filters=[['status', '=', 'Active'], ['Employee', 'department', '=', 'A']])", "db.get_value('Employee', {'user_id': 'u'}, 'employee_name')",
                     "db.exists('Employee', {'user_id': 'u'})", "db.count('Employee', {'status': 'Active'})", "get_all('User', ['name', 'full_name'])",
                     "get_all('Company', ['name', '`tabCompany`.`abbr`', 'company.country as c', {'SUM': 'total', 'as': 't'}, {'company': ['name']}])", "get_all('Company', '*')",
                     "get_all('Company', [['name', 'like', 'A%'], 'or', ['abbr', '=', 'x']])", "get_all('Company', filters={'creation': ['>', '2026-01-01']}, group_by='country')",
                     "db.get_value('Company', 'C', ['a', 'b'], as_dict=True)", "db.get_value('Company', 'C', '*', as_dict=1)", "get_last_doc('Company', order_by='creation desc')"):
            with self.subTest(call):
                self.render('{{ frappe.' + call + ' }}')
        self.assertEqual(self.render("{{ frappe.db.get_default('company') }}"), 'company of __default')
        self.assertEqual(self.render("{{ frappe.db.get_single_value('Print Settings', 'font') }}"), 'single')

    def test_a_function_of_a_new_version_is_not_there(self):
        self.assertEqual(self.render('{{ 1 if frappe.db.get_values else 0 }}'), '0')

    def test_a_key_that_signs_in_is_left_out(self):
        self.assertEqual(self.render("{{ frappe.get_doc('User', 'E').reset_password_key }}"), 'None')

    def test_every_type_that_is_not_on_the_list_is_closed(self):
        for doctype in ('Phone Sign-up Request', 'Presence Incident', 'PWA Notification', 'SMS Log', 'Outside Chat Consent', 'Of The Next Version', 'company'):
            for call in ("frappe.get_doc('%s', 'x')", "frappe.db.get_value('%s', 'x', 'y')", "frappe.get_all('%s')", "frappe.db.sql('select 1 from `tab%s`')"):
                if doctype != 'company' or 'sql' not in call:
                    self.refused('{{ ' + call % doctype + ' }}')
        self.render("{{ frappe.get_doc('Address', 'x').name }}{{ frappe.db.get_value('Leave Type', 'x', 'name') }}")

    def test_the_files_are_read_once_per_release(self):
        self.render(self.standard)
        kept = [value for key, value in fake.cache.data.items() if key.startswith('personal_own_texts:')]
        self.assertEqual([len(each) for each in kept], [1])
        self.assertRegex(kept[0][0], '^[0-9a-f]{64}$')
        with mock.patch.object(templates, '_own', None), mock.patch.object(templates, '_collect', side_effect=AssertionError('read again')):
            self.assertTrue(self.render(self.standard).endswith('-PAY'), 'another process')
        with open(os.path.join(self.app.name, 'hooks.py'), 'w', encoding='utf-8') as file:   # another release
            file.write('x')
        with mock.patch.object(templates, '_own', None), mock.patch.object(templates, '_collect', return_value=frozenset({'0'})) as again:
            self.refused(self.standard)
        again.assert_called_once()

    def test_a_document_given_to_the_text_opens_nothing_and_writes_nothing(self):
        doc = types.SimpleNamespace(title='T', db_set=lambda *a: self.db.set_value('User', 'a', 'x', 1),
                                    other=lambda: self.db.get_value('Salary Slip', 'S'))
        self.refused('{{ doc.db_set(1) }}', doc=doc)
        self.refused('{{ doc.other() }}', doc=doc)
        self.assertEqual(self.render('{{ doc.title }}', doc=doc), 'T')

    def test_no_function_that_writes_or_calls_out(self):
        for name in ('frappe.db.set_value', 'frappe.qb', 'frappe.make_get_request', 'run_script', 'FrappeClient'):
            self.assertEqual(self.render('{{ 1 if ' + name + ' else 0 }}'), '0', name)

    def test_what_a_company_prints_goes_on(self):
        for text, shown in (("{{ frappe.db.get_value('Company', 'C', 'phone_no') }}", 'Acme'), ("{{ frappe.get_doc('Employee', 'E').employee_name }}", 'Asha'),
                            ("{{ frappe.db.get_value('Employee', 'E', 'employee_name') }}", 'Asha'), ("{{ frappe.get_doc('Employee', 'E').date_of_birth }}", 'None'),
                            ("{{ frappe.get_doc('User', 'E').birth_date }}", 'None'), ("{{ frappe.get_doc('Bank Account', 'OURS').bank_account_no }}", '123')):
            self.assertIn(self.render(text), (shown, ''), text)
        self.assertEqual(self.render("{{ frappe.get_doc('Bank Account', 'OURS').bank_account_no }}"), '123')

    def test_the_apps_own_formats_print_as_before(self):
        self.assertTrue(self.render(self.standard).endswith('-PAY'))
        self.refused(self.standard + '{{ 1 }}')
        page = self.page.TemplatePage()
        page.source = '{{ app_method() }}'
        self.assertEqual(page.render_template(), 'PAY')

    def test_the_rule_ends_with_the_text_and_follows_an_overlay(self):
        self.refused('{{ app_method() }}')
        self.assertEqual(self.db.get_value('Salary Slip', 'S'), 'PAY')
        with self.assertRaises(Exception):
            self.jinja.get_jenv().overlay(autoescape=False).from_string('{{ app_method() }}').render()
        with self.assertRaises(Exception):
            ''.join(self.jinja.get_jenv().from_string('{{ app_method() }}').generate())

    def test_the_list_of_texts_that_stop(self):
        from erpnext_drive_integrations.custom_hr import personal_data
        texts = {
            'Sums': "{{ frappe.db.sql('select sum(net_pay) from `tabSalary Slip`') }}", 'Booked': "{% set x = frappe.get_all('GL Entry') %}",
            'Licence': "{{ frappe.db.get_value('Driver', doc.driver, 'license_number') }}", 'Born': "{{ frappe.db.get_value('Employee', doc.e, 'date_of_birth') }}",
            'Builder': '[{"html": "{{ frappe.get_doc(\'Salary Slip\', doc.x).net_pay }}"}]', 'Runs': "{{ run_script('x') }}",
            'Swapped': "{{ frappe.get_all('Bank Account', 'party,iban') }}", 'Built': "{{ frappe.get_all('Employee', fields=[doc.x]) }}", 'Spread': "{{ frappe.get_all('Company', **doc) }}",
            'Any': "{{ frappe.get_doc(doc.doctype, doc.name) }}", 'App': "{{ app_method() }}", 'Broken': '{% if %}',
            'Fine': "{{ doc.name }} {{ frappe.db.get_value('Company', doc.company, 'name') }} {% macro row(x) %}{{ x }}{% endmacro %}{{ row(1) }}",
            'Sorted': "{{ frappe.get_last_doc('Employee', order_by='ctc desc').name }}", 'Filter': "{{ frappe.get_doc('Employee', {'ctc': 5}).name }}",
            'Last': "{{ frappe.get_last_doc('Company', {'name': 'x'}).name }}", 'Name': "{{ frappe.db.get_value('Employee', doc.e, 'employee_name') }}", 'Standard': self.standard, 'Plain': 'Dear all'}

        def get_all(kind, **_):
            return ['Company'] if kind == 'DocType' else sorted(texts) if kind == 'Print Format' else ['Leave'] if kind == 'Workflow' else []

        def get_doc(kind, name):
            if kind == 'Workflow':
                return types.SimpleNamespace(as_dict=lambda: {'doctype': kind, 'name': name, 'transitions': [
                    {'condition': None}, {'condition': "doc.x and\n frappe.db.get_value('Salary Slip', doc.x, 'net_pay') > 5"}]})
            return types.SimpleNamespace(as_dict=lambda: {'doctype': kind, 'name': name, 'html': texts[name]})
        with mock.patch.multiple(fake, get_all=get_all, get_doc=get_doc, create=True), \
                mock.patch.object(type(self.db), 'exists', lambda *a: True):
            self.act(A, 'qr')
            self.assertEqual(self.code(personal_data.formats_that_stop), 'server_only')
            with self.on_server():
                found = personal_data.formats_that_stop()

        def names(part):
            return {line.split('"')[1] for line in found[part]}
        self.assertEqual(names('stops'), {'Sums', 'Booked', 'Licence', 'Born', 'Builder', 'Runs', 'Sorted', 'Filter', 'Leave', 'Swapped'}, found)
        self.assertEqual(names('print_one'), {'Any', 'App', 'Broken', 'Built', 'Spread'}, found)
        for name in names('stops') - {'Builder', 'Leave'}:   # and they do
            with self.assertRaises(Exception, msg=name):
                self.render(texts[name], doc=Row(driver='D', e='E'))
        self.render(texts['Fine'], doc=Row(name='N', company='C'))

    def test_no_search_by_a_hidden_field(self):
        from erpnext_drive_integrations.custom_hr import personal_data
        self.act(A, 'qr')
        with mock.patch.object(personal_data, 'sees_all', lambda user: False), \
                mock.patch.object(fake, 'get_roles', lambda user=None: ['System Manager'], create=True):
            for field in ('bank_ac_no', 'date_of_birth', 'BIRTH_DATE', 'iban'):
                self.assertEqual(self.code(self.search.sanitize_searchfield, field), 'server_only', field)
            for field in ('name', 'employee_name', '', None):
                self.search.sanitize_searchfield(field)
        with mock.patch.object(personal_data, 'sees_all', lambda user: True):
            self.search.sanitize_searchfield('date_of_birth')

    def test_a_workflow_condition_asks_nothing_personal(self):
        ask = self.workflow.get_workflow_safe_globals()['frappe']['db']
        self.assertEqual(ask['get_value']('Company', 'C', 'x'), 'Acme')
        for call in (lambda: ask['get_value']('Salary Slip', 'S', 'net_pay'), lambda: ask['get_list']('Employee', fields=['ctc'])):
            self.assertRaises(Exception, call)


if __name__ == '__main__':
    unittest.main()
