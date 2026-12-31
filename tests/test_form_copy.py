"""The private copy of an unsaved form (docs/guides/desk-portal.md): what it may hold, what it says to nobody, and that nothing is forgotten in the
guide. Who opens it, when it is offered and what the page puts back are tried with the real Frappe and ERPNext: tools/form_copy_trial/."""
import contextlib
import json
import re
import sqlite3
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
APP = ROOT / 'erpnext_drive_integrations'

from erpnext_drive_integrations.form_copy import rules  # noqa: E402


class Row(dict):
    __getattr__ = dict.get


def field(name, kind='Data', level=0, **more):
    return Row(fieldname=name, fieldtype=kind, permlevel=level, **more)


def meta(name, *fields, **more):
    return Row(name=name, fields=list(fields), module='Buying', **more)


ITEM = meta('Order Item', field('item'), field('rate', 'Currency'), field('margin', 'Currency', 1), istable=1)
ORDER = meta('Order', field('s1', 'Section Break'), field('supplier', 'Link'), field('total', 'Currency'), field('cost', 'Currency', 1), field('pin', 'Password'),
             field('sign', 'Signature'), field('account'), field('state'), field('shown', is_virtual=1), field('items', 'Table', options='Order Item'))


def may(read=(0,), write=(0,), masked=(), state=None):
    return {'Order': rules.fields(ORDER, read, write, masked, state), 'Order Item': rules.fields(ITEM, read, write)}


def content(**more):
    return {'fields': {'Order': ['supplier', 'total', 'cost', 'pin', 'sign', 'account', 'state', 'items', 'docstatus', 'owner'], 'Order Item': ['item', 'rate', 'margin']},
            'values': {'supplier': 'A', 'total': 5, 'cost': 3, 'pin': 'x', 'sign': 'y', 'account': '12', 'state': 'Approved', 'docstatus': 1, 'owner': 'z'},
            'rows': {'items': [{'name': 'new-1', 'new': True, 'values': {'item': 'I', 'rate': 5, 'margin': 2, 'docstatus': 1}}]}, **more}


class WhatACopyHolds(unittest.TestCase):
    def test_only_what_the_person_may_read_and_write(self):
        kept = rules.clean(content(), 'Order', may(masked=('account',), state='state'))
        self.assertEqual(kept['values'], {'supplier': 'A', 'total': 5})
        self.assertEqual(kept['rows'], {'items': [{'name': 'new-1', 'new': True, 'values': {'item': 'I', 'rate': 5}}]})
        self.assertEqual(rules.clean(content(), 'Order', may((0, 1), (0,)))['values'].get('cost'), None, 'read alone is not enough')
        self.assertEqual(rules.clean(content(), 'Order', may((0,), (0, 1)))['values'].get('cost'), None, 'write alone is not enough')
        self.assertEqual(rules.clean(content(), 'Order', may((0, 1), (0, 1)))['values']['cost'], 3)

    def test_a_field_left_out_is_named_nowhere_so_it_never_comes_back_as_empty(self):
        kept = rules.clean(content(), 'Order', may(masked=('account',)))
        for name in ('cost', 'pin', 'sign', 'account', 'shown', 'docstatus', 'owner'):
            self.assertNotIn(name, kept['fields']['Order'])
        self.assertNotIn('margin', kept['fields']['Order Item'])

    def test_a_field_the_person_emptied_is_named_without_a_value(self):
        given = content()
        given['values'].update(supplier=None)
        kept = rules.clean(given, 'Order', may())
        self.assertIn('supplier', kept['fields']['Order'])
        self.assertNotIn('supplier', kept['values'])

    def test_a_right_that_went_away_takes_the_field_out_at_open(self):
        kept = rules.clean(content(), 'Order', may((0, 1), (0, 1)))
        again = rules.clean(rules.unpack(rules.pack(kept)), 'Order', may())
        self.assertNotIn('cost', again['fields']['Order'])
        self.assertNotIn('margin', again['rows']['items'][0]['values'])

    def test_a_table_without_a_right_is_left_out_whole(self):
        limits = may()
        del limits['Order']['items']
        self.assertEqual(rules.clean(content(), 'Order', limits)['rows'], {})

    def test_what_the_page_never_sends_is_refused(self):
        for wrong in (None, [], {}, content(values=[]), content(rows={'items': 'x'}), content(rows={'items': [{'name': '', 'values': {}}]}),
                      content(rows={'items': [{'name': 'a', 'values': []}]}), content(values={'supplier': {'a': 1}}), content(fields={'Order': 'supplier'})):
            with self.subTest(wrong), self.assertRaises(rules.Refused) as error:
                rules.clean(wrong, 'Order', may())
            self.assertEqual(error.exception.code, 'bad_request')
        rows = [{'name': str(n), 'values': {}} for n in range(rules.MOST_ROWS + 1)]
        with self.assertRaises(rules.Refused) as error:
            rules.clean(content(rows={'items': rows}), 'Order', may())
        self.assertEqual(error.exception.code, 'too_big')

    def test_of_a_saved_document_the_changes_are_named(self):
        given = content(changed=['total', 'items', 'cost', 'owner'], gone={'items': ['old-2'], 'others': ['x']})
        given['rows']['items'][0]['changed'] = ['rate', 'margin', 'docstatus']
        kept = rules.clean(given, 'Order', may())
        self.assertEqual((kept['changed'], kept['gone']), (['items', 'total'], {'items': ['old-2']}), 'nothing the person may not write')
        self.assertEqual(kept['rows']['items'][0]['changed'], ['rate'])
        self.assertEqual(rules.clean(rules.unpack(rules.pack(kept)), 'Order', may()), kept)
        self.assertNotIn('changed', rules.clean(content(), 'Order', may()), 'a new form is taken whole')
        for wrong in ({'changed': 'total'}, {'changed': [], 'gone': []}, {'changed': [], 'gone': {'items': [1]}}):
            with self.subTest(wrong), self.assertRaises(rules.Refused):
                rules.clean(content(**wrong), 'Order', may())

    def test_the_oldest_go_when_there_are_too_many_or_too_much(self):
        self.assertEqual(rules.too_many([(n, 1) for n in range(25)], 1, 1000), list(range(19, 25)))
        self.assertEqual(rules.too_many([('a', 40), ('b', 30), ('c', 1)], 50, 100), ['b', 'c'], 'and what is older than the first that goes')
        self.assertEqual(rules.too_many([('a', None)], 500, 100), ['a'], 'the newest itself stays')

    def test_types_without_a_copy(self):
        self.assertFalse(rules.left_out(meta('Order', field('a')), [ITEM]))
        self.assertTrue(rules.left_out(ORDER, [ITEM]), 'a password field')
        self.assertTrue(rules.left_out(meta('Order'), [meta('Child', field('pin', 'Password'))]), 'a password field in a table')
        for more in ({'issingle': 1}, {'istable': 1}, {'is_virtual': 1}, {'module': 'Core'}, {'module': 'Integrations'}):
            self.assertTrue(rules.left_out(Row({**meta('Order'), **more}), []), more)
        self.assertTrue(rules.left_out(meta('Order'), [], ['Order']), 'the hook')


class TheCalls(unittest.TestCase):
    def setUp(self):
        self.logged, self.local = [], types.SimpleNamespace(form_dict={'cmd': 'x', 'content': 'a word of the form'})
        fake = types.ModuleType('frappe')
        fake.local, fake.conf = self.local, {}
        fake.whitelist = lambda **_: lambda function: function
        fake.db = mock.Mock()
        fake.clear_messages = lambda: None
        fake.RateLimitExceededError = type('RateLimitExceededError', (Exception,), {})
        fake.log_error = lambda title=None, message=None, **_: self.logged.append((title, message, dict(self.local.form_dict)))
        fake._dict = dict
        fake.session = types.SimpleNamespace(user='a@example.com')
        fake.QueryDeadlockError, fake.QueryTimeoutError = (type(name, (Exception,), {}) for name in ('QueryDeadlockError', 'QueryTimeoutError'))
        limiter = types.ModuleType('frappe.rate_limiter')
        limiter.rate_limit = lambda **_: lambda function: function
        patch = mock.patch.dict(sys.modules, {'frappe': fake, 'frappe.rate_limiter': limiter})
        patch.start()
        self.addCleanup(patch.stop)
        import erpnext_drive_integrations.form_copy as package

        def fresh():        # the package keeps its modules as attributes too, with the frappe of an earlier test in them
            for name in ('service', 'api'):
                sys.modules.pop(f'erpnext_drive_integrations.form_copy.{name}', None)
                vars(package).pop(name, None)
        fresh()
        self.addCleanup(fresh)
        from erpnext_drive_integrations.form_copy import api
        self.api, self.frappe = api, fake

    def test_the_request_is_empty_before_anything_runs_and_the_log_has_no_word_of_the_form(self):
        def broken(*_):
            self.assertEqual(self.local.form_dict, {'cmd': 'x'})
            raise ValueError('a word of the form')
        with mock.patch.object(self.api.service, 'keep', broken):
            self.assertEqual(self.api.keep(content={'a': 'a word of the form'}), {'code': 'not_available'})
        self.assertEqual(len(self.logged), 1)
        self.assertNotIn('word', str(self.logged))
        self.assertIn('ValueError', self.logged[0][1])

    def test_a_session_our_sign_in_has_ended_is_not_open_although_frappe_keeps_its_row(self):
        text = (ROOT / 'erpnext_drive_integrations/portal/sso.py').read_text(encoding='utf-8')
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        db.executescript(text.partition("db.executescript('''")[2].partition("''')")[0].replace('PRAGMA journal_mode=WAL;', ''))
        for browser, revoked in (('this', 0), ('shut down', 1), ('tablet', 0), ('signed out', 0)):
            db.execute('INSERT INTO browsers(id, user, revoked, created) VALUES(?, ?, ?, 1)', (browser, 'a@example.com', revoked))
        for name, browser in (('mine', 'this'), ('mine before', 'this'), ('old', 'shut down'), ('other', 'tablet'), ('out', 'signed out')):
            db.execute('INSERT INTO sessions(site, hash, browser, oidc_sid, user, created) VALUES(?, ?, ?, ?, ?, 1)', ('site', name, browser, 'oidc ' + name, 'a@example.com'))
        db.execute('INSERT INTO revoked_oidc(sid, created) VALUES(?, 1)', ('oidc out',))
        sso = types.SimpleNamespace(enabled=lambda: True, registry=lambda: contextlib.nullcontext(db))
        self.local.site = 'site'
        service, asked = self.api.service, ['mine', 'mine before', 'old', 'other', 'out', 'a password only']
        with mock.patch.dict(sys.modules, {'erpnext_drive_integrations.portal': types.SimpleNamespace(sso=sso)}), mock.patch.object(service, '_session', lambda: 'mine'):
            self.assertEqual(service._known(asked), ({'old', 'out'}, {'mine', 'mine before'}))
            sso.enabled = lambda: False
            self.assertEqual(service._known(asked), (set(), set()))

    def test_a_fault_after_the_save_is_written_without_a_value_and_ends_there(self):
        service, form = self.api.service, self.local.form_dict
        for error, tries in ((self.frappe.QueryTimeoutError, 1), (self.frappe.QueryDeadlockError, 2), (ValueError, 1)):
            self.logged.clear()
            self.frappe.db.reset_mock()
            with mock.patch.object(service, '_end_of_copy', side_effect=error('a word of the form')) as end:
                service._saved('a@example.com', None, 'Order', 'new-1', True, '1')
            self.assertEqual((end.call_count, self.frappe.db.rollback.call_count, len(self.logged)), (tries, tries, 1), error)
            self.assertIn('lock_wait_timeout=DEFAULT', self.frappe.db.sql.call_args.args[0], 'the short wait ends with it')
            self.assertNotIn('word', str(self.logged))
            self.assertIn(error.__name__, self.logged[0][1])
            self.assertIs(self.local.form_dict, form, 'the request has its values again')
            self.assertEqual(form['content'], 'a word of the form')

    def test_neither_a_log_nor_a_database_that_fails_reaches_the_save(self):
        service = self.api.service
        self.frappe.db.rollback.side_effect = OSError
        self.frappe.log_error = mock.Mock(side_effect=OSError)
        with mock.patch.object(service, '_end_of_copy', side_effect=ValueError):
            service._saved('a@example.com', None, 'Order', 'new-1', True, '1')
        self.local.request = object()
        self.frappe.get_request_header = mock.Mock(side_effect=ValueError)
        service.saved(Row(doctype='Order', name='1'))
        self.assertEqual(self.local.form_dict['content'], 'a word of the form')

    def test_what_is_looked_for_before_the_save_ends_is_quiet_too(self):
        self.local.request = object()
        self.frappe.get_request_header = mock.Mock(side_effect=ValueError('a word of the form'))
        self.api.service.saved(Row(doctype='Order', name='1'))
        self.assertEqual(len(self.logged), 1)
        self.assertNotIn('word', str(self.logged))

    def test_a_refusal_is_a_code_and_the_switch_closes_every_call(self):
        with mock.patch.object(self.api.service, 'newest', side_effect=rules.Refused('gone')):
            self.assertEqual(self.api.newest(), {'code': 'gone'})
        self.frappe.conf['cloud_features'] = {'form_copy': False}
        for call in (self.api.keep, self.api.newest, self.api.show, self.api.drop):
            self.assertEqual(call(), {'code': 'off'})
        self.assertEqual(self.logged, [])

    def test_too_large(self):
        with mock.patch.object(self.api.service, 'keep') as keep:
            self.assertEqual(self.api.keep(content={'a': 'x' * rules.MOST_SIZE}), {'code': 'too_big'})
            keep.assert_not_called()


class Wiring(unittest.TestCase):
    def read(self, path):
        return (ROOT / path).read_text(encoding='utf-8')

    def test_no_role_has_a_right_and_nothing_keeps_a_second_copy(self):
        record = json.loads(self.read('erpnext_drive_integrations/form_copy/doctype/unsaved_form/unsaved_form.json'))
        self.assertEqual((record['permissions'], record['track_changes'], record['in_create']), ([], 0, 1))
        self.assertFalse([f for f in record['fields'] if f.get('in_global_search') or f.get('in_list_view')])
        service = self.read('erpnext_drive_integrations/form_copy/service.py')
        self.assertNotIn('.insert(', service)
        self.assertNotIn('.save(', service)
        hooks = self.read('erpnext_drive_integrations/hooks.py')
        for line in ('has_permission["Unsaved Form"] = [_copies + "nobody"]', 'permission_query_conditions["Unsaved Form"] = [_copies + "no_row"]',
                     'person_locked.append(_copies + "forget")', 'scheduler_events["daily"].append(_copies + "clean_up")'):
            self.assertIn(line, hooks)

    def test_the_guide_has_every_code_and_the_setting(self):
        guide = self.read('docs/guides/desk-portal.md').split('### A form that was not saved comes back')[1].split('\n## ')[0]
        code = ''.join(self.read(f'erpnext_drive_integrations/form_copy/{name}.py') for name in ('rules', 'service', 'api'))
        codes = set(re.findall(r"Refused\('(\w+)'\)", code)) | set(re.findall(r"'code': '(\w+)'", code))
        self.assertEqual(codes, set(re.findall(r'^\| `(\w+)` \| (?!\d)', guide, re.M)))
        self.assertIn('| `unsaved_form_days` | 7 | 1 to 30 days |', guide)
        self.assertIn('| `unsaved_form_person_mb` | 10 | 1 to 100 MB |', guide)
        settings = self.read('erpnext_drive_integrations/custom_hr/app_settings.py')
        self.assertIn("Setting('unsaved_form_days', 7,", settings)
        self.assertIn("Setting('unsaved_form_person_mb', 10,", settings)
        self.assertIn('2,000,000', guide)
        self.assertEqual((rules.MOST_SIZE, rules.MOST_ROWS, rules.MOST_COPIES), (2_000_000, 5000, 20))

    def test_the_page_and_the_server_agree(self):
        page = self.read('erpnext_drive_integrations/public/form-copy.js')
        self.assertIn('MOST = 2000000', page)
        for name in rules.NO_VALUE + rules.NEVER + rules.TABLES:
            self.assertIn(f"'{name}'", page)
        for word in ('localStorage', 'sessionStorage', 'indexedDB', 'document.cookie', 'console.'):
            self.assertNotIn(word, page, 'nothing of a copy stays in the browser')

    def test_a_page_that_goes_deletes_nothing(self):
        page = self.read('erpnext_drive_integrations/public/form-copy.js')
        for word in ('pagehide', 'beforeunload\', e', "'unload'", 'visibilitychange', 'keepalive', 'sendBeacon'):
            self.assertNotIn(word, page, 'giving up is the person\'s own press')

    def test_a_refreshed_test_site_keeps_none(self):
        self.assertIn("'Unsaved Form']:", self.read('erpnext_drive_integrations/operations/quarantine.py'))

    def test_the_logs_of_a_call_that_never_began_have_no_value_either(self):
        self.assertIn(r"re.compile(r'\.file_links\.|\.form_copy\.|", self.read('erpnext_drive_integrations/file_links/quiet.py'))

    def test_the_agreed_words_stand_in_the_desk_and_in_a_page_of_its_own(self):
        for path in ('erpnext_drive_integrations/www/place_holder.html', 'erpnext_drive_integrations/public/form-copy.js'):
            text = self.read(path)
            self.assertIn("' not saved. Open it again?'", text)
            for word in ("It did not open. Try again later.", "be opened any more.", 'Open', 'Delete'):
                self.assertIn(word, text)


if __name__ == '__main__':
    unittest.main()
