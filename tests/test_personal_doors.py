"""Hidden values that Frappe's own forms would show to an administrator: names and series, previews, comparisons, charts, print
(custom_hr/personal_doors.py)."""
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from owner_site import A, PERSON, OwnerSite, Row, administrators, fake, ownership  # noqa: E402

from erpnext_drive_integrations.custom_hr import owner_hooks, personal_data, personal_doors as doors, personal_hooks, personal_templates  # noqa: E402

HEAD = 'HR Manager'
FIELDS = {'Employee': ('pan_number', 'employee_name', 'naming_series', 'date_of_birth'), 'Salary Slip': ('net_pay', 'employee', 'posting_date', 'naming_series'),
          'Task': ('subject', 'naming_series'), 'User': ('birth_date', 'full_name'), 'Bank Account': ('iban', 'bank')}


class Doors(OwnerSite):
    def setUp(self):
        super().setUp()
        self.make_owner()
        self.put(fake, 'get_meta', lambda doctype, **_: self.meta(doctype))
        self.world.committed['User'][PERSON]['roles'] = [HEAD]
        self.world.rollback()

    def put(self, where, name, value):
        patch = mock.patch.object(where, name, value, create=True)
        patch.start()
        self.addCleanup(patch.stop)

    def meta(self, doctype):
        fields = [Row(fieldname=name, fieldtype='Data', options=None, fetch_from=None) for name in FIELDS.get(doctype, ())]
        get_field = lambda name: next((f for f in fields if f.fieldname == name), None)
        return types.SimpleNamespace(fields=fields, get_field=get_field, has_field=lambda name: bool(get_field(name)),
                                     get_permitted_fieldnames=lambda **_: [n for n in FIELDS.get(doctype, ()) if n not in ('pan_number', 'date_of_birth', 'birth_date')])

    def event(self, kind, method, doc):
        """As Frappe calls them: the owner's hooks and those for personal records."""
        named = personal_hooks.doc_events.get(kind, {}).get(method)
        self.assertTrue(named or method in owner_hooks.doc_events.get(kind, {}), (kind, method))
        self.world.event(kind, method, doc)
        if named:
            self.assertTrue(named.startswith(doors.__name__), named)
            getattr(doors, named.rsplit('.', 1)[1])(doc, method)

    def refused(self, call, *args, who=A, **more):
        self.act(who, 'qr')
        self.assertEqual(self.code(call, *args, **more), 'server_only', args)

    def passes(self, call, *args, who=A, **more):
        self.act(who, 'qr')
        return call(*args, **more)


class Names(Doors):
    def test_the_preview_of_a_series_sees_no_record(self):
        class Settings:
            transaction_type = 'Employee'

            def _fetch_last_doc_if_available(self):
                return Row(pan_number='SECRET')

        class Ours(doors.NamingPreview, Settings):
            pass
        self.assertIsNone(Ours()._fetch_last_doc_if_available())
        quiet = (ROOT / 'erpnext_drive_integrations/admin_record/quiet_calls.txt').read_text(encoding='utf-8').split('\n')
        self.assertNotIn('Document Naming Settings:preview_series', quiet)

    def test_no_name_is_made_of_a_hidden_value(self):
        event = self.event
        for about, series in (('Employee', 'X.pan_number.-.####'), ('Employee', 'format:{pan_number}-{##}'), ('Employee', 'field:pan_number'),
                              ('Employee', 'HR-EMP-\nX.-.{pan_number}.-.##'), ('User', 'field:birth_date'), ('Salary Slip', 'S.net_pay.##'), ('Bank Account', 'B.iban.##')):
            for field, what in ((None, 'autoname'), ('naming_series', 'options'), ('naming_series', 'default')):
                self.refused(event, 'Property Setter', 'validate', Row(doc_type=about, field_name=field, property=what, value=series))
            self.refused(event, 'Custom Field', 'validate', Row(dt=about, fieldname='naming_series', fieldtype='Select', options=series, is_new=lambda: True))
            self.refused(event, 'Document Naming Rule', 'validate', self.rule(about, series))
        for about, series in (('Employee', 'HR-EMP-.YYYY.-'), ('Employee', 'EMP.employee_name.##'), ('Salary Slip', 'Sal/.employee./.posting_date.##'), ('Task', 'T.subject.##')):
            for field, what in ((None, 'autoname'), ('naming_series', 'options')):
                self.passes(event, 'Property Setter', 'validate', Row(doc_type=about, field_name=field, property=what, value=series))

    def rule(self, about, prefix='X-', *fields, before=None):
        return Row(document_type=about, prefix=prefix, conditions=[Row(field=f) for f in fields], get_doc_before_save=lambda: before)

    def test_a_naming_rule_for_personal_records_is_the_servers(self):
        for doc in (self.rule('Employee'), self.rule('Salary Slip'), self.rule('Bank Account', 'X-', 'iban'), self.rule('Task', before=Row(document_type='Employee'))):
            for method in ('validate', 'on_trash'):
                self.refused(self.event, 'Document Naming Rule', method, doc)
        self.passes(self.event, 'Document Naming Rule', 'validate', self.rule('Task', 'T-.subject.', 'subject'))


class Forms(Doors):
    def test_a_preview_asks_before_it_was_ever_saved(self):
        asked = []
        self.put(fake, 'get_doc', lambda kind, name=None: Row(has_permission=lambda right: asked.append((kind, name, right)) or name != 'closed'))

        class Theirs(Row):
            def preview_message(self, name):
                return 'text'

            preview_subject = preview_meets_condition = preview_request_body = preview_message

        class Notification(doors.NotificationPreview, Theirs):
            pass

        class Webhook(doors.WebhookPreview, Theirs):
            pass
        for kind, field, calls in ((Notification, 'document_type', ('preview_message', 'preview_subject', 'preview_meets_condition')),
                                   (Webhook, 'webhook_doctype', ('preview_request_body', 'preview_meets_condition'))):
            for call in calls:
                for about in ('Employee', 'Salary Slip', 'User', 'Bank Account', 'Access Log'):
                    self.refused(getattr(kind({'doctype': kind.__name__, field: about}), call), 'X-1')
                self.assertEqual(self.passes(getattr(kind({'doctype': kind.__name__, field: 'Task'}), call), 'T-1'), 'text')
                self.refused(getattr(kind({'doctype': kind.__name__, field: 'Task'}), call), 'closed')
        self.assertEqual([each for each in asked if each[1] != 'closed'], [('Task', 'T-1', 'read')] * 5)

    def test_two_versions_are_compared_only_by_who_may_read_them(self):
        asked = []
        self.put(fake, 'get_doc', lambda kind, name=None: Row(has_permission=lambda right: asked.append((kind, name, right)) or name != 'closed'))

        class Trail(Row):
            def validate(self):
                pass

            def get_amended_documents(self):
                return ['one', 'two']

            def compare_document(self):
                return 'compared'

        class Ours(doors.Comparison, Trail):
            pass
        for about in ('Salary Slip', 'Employee', 'Expense Claim', 'Access Log'):
            self.refused(Ours(doctype_name=about).compare_document)
        self.assertEqual(self.passes(Ours(doctype_name='Sales Invoice').compare_document), 'compared')
        self.assertEqual(asked, [('Sales Invoice', 'one', 'read'), ('Sales Invoice', 'two', 'read')])
        with mock.patch.object(Trail, 'get_amended_documents', lambda self: ['one', 'closed']):
            self.refused(Ours(doctype_name='Sales Invoice').compare_document)

    def test_the_arguments_of_a_job_are_not_listed(self):
        class Jobs(Row):
            def load_from_db(self):
                self['arguments'] = self['exc_info'] = 'SECRET'

            @staticmethod
            def get_list(filters=None, start=0, page_length=20, order_by='creation desc', fields=None, as_list=False, **_more):
                return [Row(name='j', arguments='SECRET', exc_info='SECRET')]

        class Ours(doors.Jobs, Jobs):
            pass
        self.act(A, 'qr')
        job = Ours()
        job.load_from_db()
        self.assertEqual((job['arguments'], job['exc_info']), (None, None))
        self.assertEqual(Ours.get_list(), [{'name': 'j', 'arguments': None, 'exc_info': None}])
        self.assertEqual(Ours.get_list(fields=['name', 'exc_info'], as_list=True), [['j', None]])

    def test_nobody_asks_for_the_data_of_somebody_else(self):
        self.refused(self.event, 'Personal Data Download Request', 'before_insert', Row(user=PERSON))
        self.passes(self.event, 'Personal Data Download Request', 'before_insert', Row(user=A))

    def test_no_condition_of_a_workflow_reads_a_hidden_field(self):
        for doc in (Row(document_type='Employee', transitions=[Row(condition='doc["pan" + "_number"] > "M"')]),
                    Row(document_type='User', states=[Row(evaluate_as_expression=1, update_value='doc.birth_date', update_field='bio')]),
                    Row(document_type='Employee', states=[Row(update_field='pan_number')])):
            self.refused(self.event, 'Workflow', 'validate', doc)
        for doc in (Row(document_type='Employee', transitions=[Row(condition=None)], states=[Row(update_field='status')]),
                    Row(document_type='Leave Application', transitions=[Row(condition='doc.leave_approver == frappe.session.user')])):
            self.passes(self.event, 'Workflow', 'validate', doc)

    def test_rules_that_look_at_every_record_stay_off_the_hidden_fields(self):
        for kind in ('Assignment Rule', 'Milestone Tracker', 'Auto Repeat'):
            for about in ('User', 'Access Log', 'Employee'):
                self.refused(personal_data.guard_about, Row({'doctype': kind, personal_data.SENDS[kind]: about}))

    def test_the_next_record_goes_by_an_exact_name_the_person_may_read(self):
        module = types.SimpleNamespace(get_next=lambda *a, **k: 'next')
        with mock.patch.dict('sys.modules', {'frappe.desk.form.utils': module, 'frappe.desk.form': types.SimpleNamespace(utils=module), 'frappe.desk': types.SimpleNamespace()}):
            for field in ('pan_number', 'PAN_NUMBER', 'Pan_Number', 'pan_number ', '`pan_number`', 'tabEmployee.pan_number', 'nothing', '', None, ['pan_number']):
                self.refused(doors.next_record, 'Employee', 'E-1', 0, sort_field=field)
            for field in ('employee_name', 'name', 'creation', 'modified', 'modified_by', 'owner', 'idx', 'docstatus'):
                self.assertEqual(self.passes(doors.next_record, 'Employee', 'E-1', 0, sort_field=field), 'next')
            self.assertEqual(self.passes(doors.next_record, 'Employee', 'E-1', 0), 'next')
            self.assertEqual(self.passes(doors.next_record, 'Employee', 'E-1', 0, sort_field='pan_number', who=PERSON), 'next')
            self.refused(doors.next_record, 'Employee', 'E-1', 0, sort_field='PAN_NUMBER', who=PERSON)

    def charts(self, right=True):
        """(what reached Frappe's own count, what rights were asked)"""
        called, rights = [], []
        self.put(fake, 'has_permission', lambda about, what, throw=False: rights.append((about, throw)) or right)
        self.put(fake, 'parse_json', lambda value: json.loads(value) if isinstance(value, str) else value)
        module = types.SimpleNamespace(get=lambda **given: called.append(given))
        patch = mock.patch.dict('sys.modules', {'frappe.desk.doctype.dashboard_chart': types.SimpleNamespace(dashboard_chart=module),
                                                'frappe.desk.doctype.dashboard_chart.dashboard_chart': module})
        patch.start()
        self.addCleanup(patch.stop)
        return called, rights

    def heat(self, **values):
        return json.dumps(dict({'type': 'Heatmap', 'chart_type': 'Sum', 'document_type': 'Task', 'based_on': 'creation', 'value_based_on': 'subject'}, **values))

    def test_a_heatmap_asks_for_the_right_and_only_for_fields_one_may_read(self):
        called, rights = self.charts()
        for about in ('Salary Slip', 'Employee', 'Salary Detail', 'GL Entry'):
            self.refused(doors.chart, chart=self.heat(document_type=about))
        through = 'custodian.pan_number'
        for more in ({'value_based_on': through}, {'based_on': through}, {'value_based_on': '`tabEmployee`.`pan_number`'}, {'value_based_on': 'SUBJECT'}, {'value_based_on': 'unknown'},
                     *({'filters_json': json.dumps(each)} for each in (
                         [['Task', through, 'like', 'A%']], [[through, 'like', 'A%']], {through: ['like', 'A%']}, [['Employee', 'pan_number', 'like', 'A%']], [['Task', 'secret', '=', 1]],
                         [['Task', 'subject', '=', '1'], 'or', [through, '=', 'A']], [[['Task', 'subject', '=', '1'], 'or', [through, '=', 'A']]], [['Task', 'subject', '=', {'x': 1}]],
                         ['Task', through, 'like', 'A%'], 'text', 7))):
            self.refused(doors.chart, chart=self.heat(**more))
        self.refused(doors.chart, chart=self.heat(), filters=json.dumps([['Task', through, 'like', 'A%']]))
        self.refused(doors.chart, chart=self.heat(), filters=[['Task', through, 'like', 'A%']])
        self.put(fake, 'get_doc', lambda kind, name=None: Row(json.loads(self.heat(filters_json=json.dumps([[through, 'like', 'A%']])))))
        self.refused(doors.chart, chart_name='made before')
        self.assertEqual(called, [])
        plain = json.dumps([['Task', 'subject', 'like', 'A%', False], ['owner', '=', 'x'], ['Task', 'docstatus', 'in', [0, 1]]])
        self.passes(doors.chart, chart=self.heat(filters_json=plain))
        self.passes(doors.chart, chart=self.heat(chart_type='Count', value_based_on=''), filters={'subject': ['like', 'A%']})
        self.passes(doors.chart, chart=self.heat(document_type='Salary Slip', value_based_on='net_pay'), who=PERSON)
        self.assertEqual(len(called), 3)
        self.assertEqual({throw for _, throw in rights}, {False}, "Frappe's own sentence does not show")

    def test_without_the_right_the_agreed_sentence_shows(self):
        called, _ = self.charts(right=False)
        self.refused(doors.chart, chart=self.heat())
        self.assertEqual(called, [])

    def test_a_chart_is_counted_for_each_person_and_kept_for_nobody(self):
        kept, seen = {}, []

        def generate(args, function, key, chart):
            kept[key] = 'mine'
            seen.append(key)
            return 'counted'
        dashboard = types.SimpleNamespace(generate_and_cache_results=generate)
        self.put(fake, 'generate_hash', lambda length=10: 'x' * length + str(len(seen)))
        gone = []
        self.put(fake, 'cache', types.SimpleNamespace(delete_value=lambda key: kept.pop(key, None), delete_keys=gone.append))
        with mock.patch.dict('sys.modules', {'frappe.utils.dashboard': dashboard}), mock.patch.object(sys.modules['frappe.utils'], 'dashboard', dashboard, create=True):
            doors.install()
            doors.install()
            for _ in range(2):
                self.assertEqual(dashboard.generate_and_cache_results({}, None, 'chart-data:Pay', None), 'counted')
            self.assertEqual(kept, {})
            self.assertEqual(len(seen), 2)
            self.assertNotIn('chart-data:Pay', seen, 'nobody finds it while it is being counted')
        doors.forget_charts()
        self.assertEqual(gone, ['chart-data:'])
        self.assertIn(doors.__name__ + '.forget_charts', personal_hooks.after_migrate)


class Printed(Doors):
    def test_a_text_somebody_wrote_gets_a_record_without_its_hidden_fields(self):
        class Employee:
            def __init__(self, **values):
                self.__dict__.update(values)

            def apply_fieldlevel_read_permissions(self):
                self.__dict__.pop('pan_number', None)
        self.put(fake, 'get_doc', lambda values: Employee(**values))
        self.act(A, 'qr')
        whole = Employee(doctype='Employee', name='E-1', pan_number='SECRET')
        shown = personal_templates.without_hidden({'doc': whole, 'title': 'x', 'other': Row(doctype='Task', subject='s')})
        self.assertNotIn('pan_number', shown['doc'].__dict__)
        self.assertEqual((shown['doc'].__dict__['name'], shown['title'], shown['other']['subject']), ('E-1', 'x', 's'))
        self.assertEqual(whole.__dict__['pan_number'], 'SECRET', 'the record itself stays as it is')

    def test_a_letter_head_gets_the_record_as_a_dictionary_that_answers_to_every_name(self):
        class Theirs(dict):
            __getattr__ = dict.get          # frappe._dict: hasattr() is always true

        class Employee(Row):
            def apply_fieldlevel_read_permissions(self):
                self.pop('pan_number')

            def as_dict(self):
                return Theirs(self)
        self.put(fake, 'get_doc', Employee)
        self.act(A, 'qr')
        whole = Theirs(doctype='Employee', name='E-1', pan_number='SECRET')
        self.assertEqual(personal_templates.without_hidden({'doc': whole})['doc'], {'doctype': 'Employee', 'name': 'E-1'})
        self.assertEqual(whole['pan_number'], 'SECRET')
        around = {'rows': [1, (whole, 'x'), {'deep': [whole]}], 'plain': [1, 2]}
        around['rows'].append(around)            # one that holds itself
        shown = personal_templates.without_hidden(around)
        self.assertNotIn('SECRET', str(shown))
        self.assertEqual((shown['rows'][1][0]['name'], shown['rows'][2]['deep'][0]['name']), ('E-1', 'E-1'))
        self.assertIs(shown['plain'], around['plain'], 'what holds no such record is not copied')
        self.assertEqual(whole['pan_number'], 'SECRET')


class Stored(Doors):
    def test_a_migrate_tells_what_is_there_already_and_deletes_nothing(self):
        setters = [Row(name='PS-1', doc_type='User', field_name=None, property='search_fields', value='full_name, birth_date'),
                   Row(name='PS-2', doc_type='Employee', field_name=None, property='autoname', value='X.pan_number.##'),
                   Row(name='PS-3', doc_type='Employee', field_name='pan_number', property='permlevel', value='1'),
                   Row(name='PS-4', doc_type='Task', field_name='subject', property='options', value='x'),
                   Row(name='PS-5', doc_type='Employee', field_name='x', property='is_virtual', value='1')]
        customs = [Row(name='CF-1', dt='Employee', fieldname='x', is_virtual=1), Row(name='CF-2', dt='Task', fieldname='y', is_virtual=1),
                   Row(name='CF-3', dt='Task', fieldname='z', fetch_from='employee.pan_number'),
                   Row(name='CF-4', dt='Payment Entry', fieldname='party_bank_account_no', fetch_from='party_bank_account.bank_account_no'),
                   Row(name='CF-5', dt='Payment Entry', fieldname='party_bank_ifsc', fetch_from='employee.pan_number')]
        naming = [Row(name='NR-1', document_type='Employee', prefix='X-'), Row(name='NR-2', document_type='Task', prefix='X-')]
        rows, kept, records = {'Property Setter': setters, 'Custom Field': customs, 'Document Naming Rule': naming}, {}, []
        self.put(fake, 'get_all', lambda kind, **_: rows.get(kind, []))
        self.put(fake.db, 'get_global', kept.get)
        self.put(fake.db, 'set_global', kept.__setitem__)
        self.put(ownership, 'record', lambda text, *_: records.append(text))
        self.put(administrators, '_fetches', lambda about, path, also=None: 'pan_number' in str(path) or 'bank_account_no' in str(path))
        for name in ('delete_doc', 'delete_doc_if_exists'):
            self.put(fake, name, lambda *a, **k: self.fail('nothing is deleted'))
        self.assertEqual(doors.stored(), ['Custom Field CF-1', 'Custom Field CF-3', 'Custom Field CF-5', 'Document Naming Rule NR-1',
                                          'Property Setter PS-1', 'Property Setter PS-2', 'Property Setter PS-5'])
        doors.tell_stored()
        doors.tell_stored()
        self.assertEqual(len(records), 1, 'once, until something else is found')
        self.assertIn('Property Setter PS-2', records[0])
        self.assertIn(doors.__name__ + '.tell_stored', personal_hooks.after_migrate)

    def test_a_setting_of_an_app_that_is_gone_stops_no_migrate(self):
        def get_meta(doctype, **_):
            if doctype == 'Gone':
                raise ImportError('DocType Gone not found')
            return self.meta(doctype)
        rows = {'Property Setter': [Row(name='PS-0', doc_type='Gone', field_name=None, property='autoname', value='X.pan_number.##'),
                                    Row(name='PS-2', doc_type='Employee', field_name=None, property='autoname', value='X.pan_number.##')],
                'Custom Field': [Row(name='CF-0', dt='Gone', fieldname='naming_series', options='X.pan_number.##'), Row(name='CF-1', dt='Employee', fieldname='x', is_virtual=1)],
                'Document Naming Rule': [Row(name='NR-0', document_type='Gone', prefix='X.pan_number.'), Row(name='NR-1', document_type='Employee', prefix='X-')]}
        logged = []
        self.put(fake, 'get_meta', get_meta)
        self.put(fake, 'get_all', lambda kind, **_: rows[kind])
        self.put(fake, 'log_error', lambda **given: logged.append(given['title']))
        self.put(doors.rules, 'hidden_field', lambda about, name: name == 'pan_number')
        self.assertEqual(doors.stored(), ['Custom Field CF-1', 'Document Naming Rule NR-1', 'Property Setter PS-2'])
        self.assertEqual([title.rsplit(' ', 1)[-1] for title in logged], ['PS-0', 'CF-0', 'NR-0'])
        for broken in ('get_all', 'get_global', 'record'):
            logged.clear()
            with mock.patch.object({'get_all': fake, 'get_global': fake.db, 'record': ownership}[broken], broken, mock.Mock(side_effect=RuntimeError('x')), create=True), \
                    mock.patch.object(fake.db, 'set_global', mock.Mock(), create=True):
                if broken == 'record':
                    self.put(fake.db, 'get_global', lambda key: None)
                doors.tell_stored()
            self.assertTrue(logged, broken)

    def test_an_index_that_cannot_be_built_is_empty_and_not_the_old_one(self):
        for broken in ('sync_global_search', 'rebuild_for_doctype', None):
            done, logged = [], []

            def step(name):
                def run(*args):
                    done.append((name, *args))
                    if name == broken:
                        raise RuntimeError('x')
                return run
            search = types.SimpleNamespace(**{n: step(n) for n in ('sync_global_search', 'rebuild_for_doctype', 'delete_global_search_records_for_doctype')})
            with mock.patch.object(fake, 'log_error', lambda **k: logged.append(k), create=True), \
                    mock.patch.object(fake, 'cache', types.SimpleNamespace(delete_value=lambda key: done.append(('gone', key))), create=True):
                personal_data._index_again(search, ['Employee'])
            away = ('delete_global_search_records_for_doctype', 'Employee')
            self.assertLess(done.index(away), done.index(('rebuild_for_doctype', 'Employee')))
            self.assertEqual(done[-1] == away, broken == 'rebuild_for_doctype')
            self.assertEqual(('gone', 'global_search_queue') in done, broken == 'sync_global_search')
            self.assertEqual(len(logged), 1 if broken else 0)


if __name__ == '__main__':
    unittest.main()
