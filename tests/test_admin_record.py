"""The record of what administrators do (P398): `admin_record/`, `tools/admin_record_copy.py`, `/admin-report`.

These fail if an act of an administrator is not written (also when it was refused and undone), if a line holds what was in a
record, if a line can be changed, taken out, cut off or put back without the owner hearing of it, if a log can be deleted, shared
or shortened by anybody but the server, if anybody but the owner sees the report, or if a sentence is not an agreed one.
"""
import datetime
import importlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from owner_site import A, B, OWNER, PERSON, OwnerSite, Row, access, administrators, fake, gates, owner_recovery, owner_rules, ownership

ROOT = Path(__file__).resolve().parents[1]
limiter = types.ModuleType('frappe.rate_limiter')
limiter.rate_limit = lambda **_: lambda call: call
sys.modules.setdefault('frappe.rate_limiter', limiter)

from erpnext_drive_integrations.admin_record import api, guards, hooks, rules, service  # noqa: E402

sys.path.insert(0, str(ROOT / 'tools'))
import admin_record_copy  # noqa: E402

MONDAY = datetime.date(2026, 12, 21)


def at(day, hour=10, minute=0):
    return datetime.datetime.combine(MONDAY + datetime.timedelta(days=day), datetime.time(hour, minute), datetime.timezone.utc)


def did(kind, day=0, what='other', hour=10, **more):
    return dict({'kind': kind, 'what': what, 'at': at(day, hour)}, **more)


class WhatIsWrittenDown(unittest.TestCase):
    def kind(self, verb, path, form=None, status=200, single=False):
        found = rules.act(verb, path, form or {}, status, lambda _: single, lambda report: report == 'Salary Register')
        return found and (found['kind'], found['what'])

    def test_what_counts_and_as_what(self):
        method = '/api/method/'
        for verb, path, form, status, expected in (
                ('POST', method + 'frappe.desk.form.save.savedocs', {'doc': '{"doctype": "Item", "name": "I1", "secret": "x"}'}, 200, ('change', 'other')),
                ('POST', method + 'frappe.desk.reportview.delete_items', {'doctype': 'Item', 'items': '["a", "b"]'}, 200, ('delete', 'other')),
                ('DELETE', '/api/resource/Item/I1', {}, 202, ('delete', 'other')),
                ('GET', '/api/resource/Salary%20Slip/S1', {}, 200, ('open', 'salary')),
                ('GET', '/api/v2/document/Salary Slip', {}, 200, ('list', 'salary')),
                ('POST', method + 'frappe.desk.reportview.get', {'doctype': 'Salary Slip'}, 200, ('list', 'salary')),
                ('POST', method + 'frappe.desk.reportview.get', {'doctype': 'Item'}, 200, None),
                ('GET', method + 'frappe.desk.form.load.getdoc', {'doctype': 'Version', 'name': 'v'}, 200, ('open', 'records')),
                ('GET', method + 'frappe.desk.form.load.getdoc', {'doctype': 'Employee', 'name': 'e'}, 200, None),
                ('GET', method + 'frappe.desk.form.load.getdoc', {'doctype': 'Employee', 'name': 'e'}, 403, ('refused', 'personnel')),
                ('GET', method + 'frappe.desk.query_report.export_query', {'report_name': 'Salary Register'}, 200, ('export', 'report')),
                ('POST', method + 'frappe.desk.query_report.run', {'report_name': 'Salary Register', 'doctype': 'Item'}, 200, ('list', 'report')),
                ('POST', method + 'frappe.desk.query_report.run', {'report_name': 'Stock Balance'}, 200, None),
                ('GET', '/private/files/plan.pdf', {}, 200, ('file', 'other')),
                ('GET', method + 'frappe.utils.file_manager.download_file', {'file_url': '/private/files/a.pdf'}, 200, ('file', 'other')),
                ('POST', '/', {'cmd': 'frappe.client.delete', 'doctype': 'Item', 'name': 'I'}, 200, ('delete', 'other')),
                ('POST', method + 'erpnext_drive_integrations.notifications.api.approval_decide', {}, 200, ('approve', 'other')),
                ('POST', method + 'erpnext_drive_integrations.custom_hr.api.admin_setting_set', {}, 200, ('setting', 'other')),
                ('POST', method + 'frappe.desk.form.save.savedocs', {'doc': '{"doctype": "PC Browser Block", "pass_until": "x"}'}, 200, ('pass', 'other')),
                ('POST', method + 'erpnext_drive_integrations.custom_hr.owner_api.owner_pass_on', {}, 403, ('refused', 'owner')),
                ('POST', method + 'frappe.desk.doctype.system_console.system_console.execute_code', {}, 200, ('console', 'other')),
                ('POST', method + 'frappe.handler.run_doc_method', {'method': 'delete_all', 'dt': 'Item', 'dn': 'I'}, 200, ('delete', 'other')),
                ('POST', method + 'frappe.client.save', {'doc': '{broken'}, 200, ('change', 'other')),
                ('POST', method + 'something.nobody.knows', {}, 200, ('change', 'other')),
                ('POST', method + 'erpnext_drive_integrations.custom_hr.personal_api.read', {}, 200, None),
                ('POST', method + 'frappe.model.utils.user_settings.save', {}, 200, None),
                ('GET', '/app/item', {}, 200, None),
                ('GET', '/app/item', {}, 403, ('refused', 'other'))):
            self.assertEqual(self.kind(verb, path, form, status), expected, (verb, path, form, status))
        self.assertEqual(self.kind('POST', method + 'frappe.client.save', {'doctype': 'System Settings'}, single=True), ('setting', 'other'))

    def test_cmd_runs_first_whatever_the_path_says(self):
        found = rules.act('POST', '/api/method/frappe.ping', {'cmd': 'frappe.client.delete', 'doctype': 'Item', 'name': 'I'}, 200)
        self.assertEqual((found['kind'], found['call'], found['path'], found['name']), ('delete', 'frappe.client.delete', '/api/method/frappe.ping', 'I'))
        for path in ('/api/resource/Item/I', '/private/files/a', '/printview', '/app', '/api/v2/method/frappe.ping'):
            self.assertEqual(self.kind('POST', path, {'cmd': 'frappe.client.delete', 'doctype': 'Item'}), ('delete', 'other'), path)

    def test_no_post_is_missed_because_of_its_path_or_name_or_end(self):
        method = '/api/method/'
        for path, form, status, expected in (
                ('/api/v2/method/Salary Slip/set_things', {}, 200, 'change'), ('/api/v2/method/Salary%20Slip/set_things', {}, 200, 'change'),
                (method + 'frappe.client.delete/frappe.ping', {}, 200, 'delete'), (method + 'something.nobody.knows', {}, 417, 'change'),
                (method + 'something.nobody.knows', {}, 500, 'change'), (method + 'app.sync_all', {}, 200, 'change'), (method + 'app.mark_paid', {}, 200, 'change'),
                (method + 'app.check_out', {}, 200, 'change'), (method + 'app.salary_get', {}, 200, 'change'), (method + 'app.get_rid_of', {}, 200, 'change'),
                (method + 'erpnext_drive_integrations.custom_hr.guards.mark_employee_attendance', {}, 200, 'change'), ('/api/v2/mcp', {}, 200, 'change'),
                ('/api/resource/Item\n/x', {}, 200, 'change'), ('/some-page', {}, 200, 'change'), ('/api/v2/document/Item/I/method/do_it', {}, 200, 'change'),
                (method + 'frappe.handler.run_doc_method', {'dt': 'Item', 'method': 'get_everything'}, 200, 'change'),
                (method + 'frappe.handler.run_doc_method', {'dt': 'Data Import', 'method': 'get_preview_from_template'}, 200, None),
                (method + 'frappe.desk.search.search_link', {}, 200, None), (method + 'frappe.client.get_count', {}, 417, None)):
            found = self.kind('POST', path, form, status)
            self.assertEqual(found and found[0], expected, (path, form, status))
        self.assertTrue(rules.act('POST', method + 'something.nobody.knows', {}, 417)['failed'])
        self.assertEqual(rules.act('POST', '/api/v2/method/Salary Slip/set_things', {}, 200)['type'], 'Salary Slip')

    def test_the_document_counts_and_what_stands_beside_it_is_written_too(self):
        found = rules.act('POST', '/api/method/frappe.client.save', {'doctype': 'ToDo', 'name': 'T', 'doc': '{"doctype": "Salary Slip", "name": "S1"}'}, 200)
        self.assertEqual((found['type'], found['name'], found['also'], found['what']), ('Salary Slip', 'S1', 'ToDo T', 'salary'))
        found = rules.act('POST', '/api/method/frappe.client.delete', {'doctype': 'Salary Slip', 'name': 'S1', 'doc': '{"doctype": "ToDo"}'}, 200)
        self.assertEqual((found['what'], found['also']), ('salary', 'Salary Slip S1'))
        found = rules.act('POST', '/api/method/frappe.handler.run_doc_method', {'dt': 'Item', 'dn': 'I', 'method': 'x', 'docs': '{"doctype": "ToDo"}'}, 200)
        self.assertEqual((found['type'], found['name'], found.get('also')), ('Item', 'I', None))
        found = rules.act('POST', '/api/method/frappe.client.insert_many', {'docs': '[{"doctype": "Item"}, {"doctype": "Item"}, {"doctype": "User"}]'}, 200)
        self.assertEqual((found['kind'], found['type'], found['rows']), ('rights', 'Item', 3))

    def test_accounts_and_rights_are_a_kind_of_their_own(self):
        method = '/api/method/'
        for path, form in ((method + 'frappe.client.save', {'doc': '{"doctype": "User"}'}), ('/api/resource/Has Role', {}),
                           (method + 'frappe.core.page.permission_manager.permission_manager.remove', {'parent': 'Item'}), (method + 'frappe.share.add', {'doctype': 'Item'}),
                           (method + 'erpnext_drive_integrations.custom_hr.api.admin_role_set', {}), (method + 'erpnext_drive_integrations.custom_hr.owner_api.administrator_add', {}),
                           *((f'{method}erpnext_drive_integrations.custom_hr.installed.installed_{act}', {}) for act in ('give', 'take', 'confirm'))):
            self.assertEqual(self.kind('POST', path, form)[0], 'rights', path)

    def test_personal_records_are_the_one_list(self):
        for kind, what in (('Salary Detail', 'salary'), ('Payroll Entry', 'personnel'), ('Leave Application', 'personnel'), ('Field Face Capture', 'personnel'),
                           ('Salary Slip', 'salary'), ('Bank Details Change Request', 'bank')):
            self.assertEqual(self.kind('POST', '/api/method/frappe.client.get_list', {'doctype': kind}), ('list', what))
        self.assertEqual(self.kind('GET', '/api/method/hrms.hr.page.employee_profile.employee_profile.get_bank_number', {'employee': 'E'}), ('open', 'bank'))

    def test_every_quiet_call_is_an_exact_name_that_exists(self):
        self.assertGreater(len(rules.QUIET), 500)
        self.assertFalse([call for call in rules.QUIET if '*' in call or call in rules.OPEN or call in rules.MANY])
        app = 'erpnext_drive_integrations.'
        for call in (c for c in rules.QUIET if c.startswith(app)):
            module, name = call.removeprefix(app).rsplit('.', 1)
            source = (ROOT / 'erpnext_drive_integrations' / (module.replace('.', '/') + '.py')).read_text(encoding='utf-8')
            self.assertRegex(source, rf'(?m)^def {name}\(', call)

    def test_a_call_that_runs_what_the_caller_names_is_what_that_function_is(self):
        mapper, tree, search = 'frappe.model.mapper.make_mapped_doc', 'frappe.desk.treeview.get_all_nodes', 'frappe.desk.search.search_widget'
        user = '{"doctype": "User", "name": "u"}'
        for call, form, expected in (
                (mapper, {'method': 'frappe.client.save', 'source_name': user}, ('rights', 'frappe.client.save', 'User', 'u')),
                (tree, {'tree_method': 'frappe.client.save', 'doctype': user}, ('rights', 'frappe.client.save', 'User', 'u')),
                (tree, {'tree_method': 'frappe.client.delete', 'doctype': 'Item', 'parent': 'I'}, ('delete', 'frappe.client.delete', 'Item', 'I')),
                (search, {'query': 'frappe.client.get', 'doctype': 'Salary Slip', 'txt': 'S1'}, ('open', 'frappe.client.get', 'Salary Slip', 'S1')),
                (search, {'query': 'frappe.client.delete', 'doctype': 'Item', 'txt': 'I'}, ('delete', 'frappe.client.delete', 'Item', 'I')),
                ('frappe.desk.search.search_link', {'query': 'app.do_it', 'doctype': 'Item', 'txt': 'I'}, ('change', 'app.do_it', 'Item', 'I')),
                ('frappe.client.validate_link_and_fetch', {'query': 'frappe.client.delete', 'doctype': 'Item', 'docname': 'I'}, ('delete', 'frappe.client.delete', 'Item', 'I')),
                ('frappe.model.mapper.map_docs', {'method': 'frappe.client.save', 'source_names': f'[{user}]'}, ('rights', 'frappe.client.save', 'User', 'u')),
                ('upload_file', {'method': 'frappe.sessions.clear'}, ('delete', 'frappe.sessions.clear', None, None)),
                (mapper, {'method': mapper, 'source_name': 'x'}, ('change', mapper, None, 'x')),
                (search, {'query': search, 'doctype': 'Item', 'txt': 'I', 'searchfield': 'frappe.client.delete'}, ('change', search, 'Item', 'I')),
                (search, {'query': 'frappe.handler.run_doc_method', 'doctype': 'x', 'txt': '{}'}, ('change', 'frappe.handler.run_doc_method', 'x', '{}')),
                (mapper, {'method': ['frappe.client.save']}, ('change', mapper, None, None)),
                (mapper, {'method': 'app.make_things', 'source_name': 'SO-1'}, ('change', 'app.make_things', None, 'SO-1'))):
            for verb in ('POST', 'GET'):
                for path, more in ((f'/api/method/{call}', {}), ('/', {'cmd': call})):
                    found = rules.act(verb, path, dict(form, **more), 200) or {}
                    self.assertEqual(tuple(found.get(k) for k in ('kind', 'call', 'type', 'name')), expected, (verb, call, form))
        self.assertEqual(rules.act('POST', f'/api/method/{mapper}', {'method': 'frappe.client.save', 'source_name': user}, 200)['through'], mapper)
        for call, form in ((mapper, {'method': 'erpnext.buying.doctype.purchase_order.purchase_order.make_purchase_receipt', 'source_name': 'PO'}), (mapper, {}),
                           (tree, {'tree_method': 'erpnext.accounts.utils.get_children', 'doctype': 'Account'}), (tree, {'doctype': 'Account'}),
                           (search, {'query': 'erpnext.controllers.queries.item_query', 'doctype': 'Item', 'txt': 'a'}), (search, {'doctype': 'Item', 'txt': 'a'})):
            self.assertIsNone(self.kind('POST', f'/api/method/{call}', form), (call, form))

    def test_a_method_of_a_document_is_that_of_the_document_frappe_takes(self):
        harmless, real = '{"doctype": "Accounting Period", "name": "P"}', '{"doctype": "Payment Entry", "name": "E"}'
        quiet = next(call.partition(':')[2] for call in sorted(rules.QUIET) if call.startswith('Accounting Period:'))
        for path, form in (('/api/method/run_doc_method', {'doc': harmless, 'docs': real}), ('/api/method/run_doc_method', {'document': harmless, 'docs': real}),
                           ('/api/method/frappe.handler.run_doc_method', {'doc': harmless, 'docs': real, 'doctype': 'Accounting Period'}),
                           ('/api/v2/method/run_doc_method', {'docs': harmless, 'document': real}), ('/api/v2/method/run_doc_method', {'dt': 'Accounting Period', 'document': real}),
                           ('/api/v1/method/run_doc_method', {'document': harmless, 'docs': real}), ('/api/v2/method/frappe.handler.run_doc_method', {'document': harmless, 'docs': real}),
                           ('/api/method/insights.api.run_doc_method', {'dt': 'Accounting Period', 'docs': real}), ('/', {'cmd': 'run_doc_method', 'document': harmless, 'docs': real}),
                           ('/', {'cmd': 'runserverobj', 'doc': harmless, 'docs': real}), ('/api/method/run_doc_method', {'dt': 'Payment Entry', 'dn': 'E', 'docs': harmless})):
            found = rules.act('POST', path, dict(form, method=quiet), 200)
            self.assertEqual((found or {}).get('type'), 'Payment Entry', (path, form))
            self.assertEqual((found['kind'], found['name']), ('change', 'E'))
        self.assertIsNone(rules.act('POST', '/api/method/run_doc_method', {'docs': harmless, 'method': quiet}, 200))
        found = rules.act('POST', '/api/method/run_doc_method', {'docs': real, 'method': 'x', 'doc_method': quiet, 'dn': 'P'}, 200)
        self.assertEqual(found['call'], 'run_doc_method:x')

    def test_a_quiet_call_that_names_a_personal_record_opened_it(self):
        method = '/api/method/'
        for call, form, name in (
                ('frappe.client.validate_link_and_fetch', {'doctype': 'Salary Slip', 'docname': 'S1', 'fields_to_fetch': '["net_pay"]'}, 'S1'),
                ('frappe.desk.form.load.get_docinfo', {'doctype': 'Salary Slip', 'name': 'S1'}, 'S1'), ('frappe.desk.form.load.get_docinfo', {'doc': '{"doctype": "Salary Slip", "name": "S1"}'}, 'S1'),
                ('frappe.www.printview.get_rendered_raw_commands', {'doc': 'Salary Slip', 'name': 'S1'}, 'S1'), ('frappe.desk.reportview.get_stats', {'doctype': 'Salary Slip', 'stats': '["net_pay"]'}, None),
                ('frappe.desk.doctype.number_card.number_card.get_result', {'doc': '{"doctype": "Number Card", "document_type": "Salary Slip", "name": "N"}'}, 'N'),
                ('frappe.client.get_count', {'doctype': 'Item', 'filters': '[["Salary Slip", "net_pay", ">", 1]]'}, None)):
            for verb in ('GET', 'POST'):
                found = rules.act(verb, method + call, form, 200) or {}
                self.assertEqual((found.get('kind'), found.get('what'), found.get('type'), found.get('name')), ('open', 'salary', 'Salary Slip', name), (verb, call))
        for call, form in (('frappe.desk.search.search_link', {'doctype': 'Salary Slip', 'txt': 'a'}), ('frappe.desk.form.load.getdoctype', {'doctype': 'Salary Slip'}),
                           ('frappe.desk.form.load.get_docinfo', {'doctype': 'Item', 'name': 'Salary Slip'}), ('frappe.desk.form.load.get_docinfo', {'doctype': 'Employee', 'name': 'E'}),
                           ('frappe.model.utils.user_settings.save', {'doctype': 'Salary Slip', 'user_settings': '{}'})):
            self.assertIsNone(rules.act('POST', method + call, form, 200), call)
        self.assertEqual(rules.NAMES_ONLY - rules.QUIET, set())
        self.assertEqual(self.kind('GET', method + 'erpnext_drive_integrations.file_links.erp_files.read', {'attachment': 'a'}), ('file', 'other'))

    def test_the_door_for_ai_tools_says_which_tool_and_which_record(self):
        def tool(name, status=200, /, **given):
            return rules.act('POST', '/api/v2/mcp', {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': given}}, status, lambda kind: kind == 'System Settings')
        for found, expected in (
                (tool('delete_document', doctype='Item', name='I/method/x'), ('delete', 'other', 'Item', 'I/method/x')),
                (tool('update_document', doctype='User', name='u', data={'enabled': 0}), ('rights', 'other', 'User', 'u')),
                (tool('create_document', doctype='Item', data={'cmd': 'frappe.ping'}), ('change', 'other', 'Item', None)),
                (tool('update_document', doctype='System Settings', name='System Settings', data={}), ('setting', 'other', 'System Settings', 'System Settings')),
                (tool('get_document', doctype='Salary Slip', name='S1'), ('open', 'salary', 'Salary Slip', 'S1')), (tool('list_documents', doctype='Salary Slip'), ('list', 'salary', 'Salary Slip', None)),
                (tool('call_method', method='frappe.client.delete', args={'doctype': 'Item', 'name': 'I', 'cmd': 'frappe.ping'}), ('delete', 'other', 'Item', 'I')),
                (tool('call_method', method='frappe.model.mapper.make_mapped_doc', args={'method': 'frappe.client.save', 'source_name': '{"doctype": "User"}'}), ('rights', 'other', 'User', None)),
                (tool('call_document_method', doctype='Item', name='I', method='submit', args={}), ('change', 'other', 'Item', 'I')),
                (tool('something_new', doctype='Item'), ('change', 'other', None, None)), (tool('get_document', 403, doctype='Salary Slip', name='S1'), ('refused', 'salary', 'Salary Slip', 'S1'))):
            self.assertEqual((found['kind'], found['what'], found['type'], found['name']), expected)
            self.assertTrue(found['through'].startswith('/api/v2/mcp'))
        self.assertIsNone(tool('get_document', doctype='Item', name='I'))
        self.assertIsNone(tool('search_doctypes', query='x'))
        self.assertIsNone(rules.act('POST', '/api/v2/mcp/', {'method': 'tools/list'}, 200))
        self.assertEqual(rules.act('POST', '/api/v2/mcp/', {'method': 'tools/list'}, 403)['kind'], 'refused')
        self.assertEqual(rules.act('POST', '/api/v2/mcp', {'method': 'tools/list', 'cmd': 'frappe.client.delete'}, 200)['kind'], 'delete')
        for asks in ('resources/list', 'resources/read', 'resources/directory/read', 'skills/list', 'skills/get'):     # since 16.69.1
            self.assertIsNone(rules.act('POST', '/api/v2/mcp', {'method': asks, 'params': {}}, 200), asks)
        self.assertEqual(rules.act('POST', '/api/v2/mcp', {'method': 'resources/write'}, 200)['kind'], 'change')

    def test_what_only_reads_since_frappe_16_69(self):
        method = '/api/method/frappe.'
        for call, form in (('desk.doctype.tag.tag.get_tag_colors', {}), ('desk.doctype.tag.tag.get_tags_for_app', {'app': 'erpnext'}), ('sessions.get_current_build_version', {}),
                           ('core.doctype.custom_icon.custom_icon.get_custom_icons', {}), ('studio.api.get_island_app', {'app_name': 'a'}), ('desk.listview.get_assignee_groups', {'doctype': 'Item'})):
            self.assertIsNone(rules.act('GET', method + call, form, 200), call)
        found = rules.act('POST', method + 'desk.listview.get_assignee_groups', {'doctype': 'Salary Slip', 'group_by': '_assign', 'fields': '[]'}, 200)
        self.assertEqual((found['kind'], found['what'], found['type']), ('list', 'salary', 'Salary Slip'))
        self.assertEqual(rules.act('GET', method + 'core.api.file.get_spreadsheet_preview', {'name': 'F1'}, 200)['kind'], 'file', 'what stands in a file was shown')
        self.assertEqual(rules.act('POST', method + 'desk.doctype.tag.tag.update_document_tags', {'doctype': 'Item', 'docname': 'I'}, 200)['kind'], 'change')

    def test_a_get_that_acts_is_written_and_reading_is_not(self):
        method = '/api/method/'
        for path, form, expected in (
                (method + 'frappe.core.doctype.deleted_document.deleted_document.bulk_restore', {'docnames': '["d"]'}, 'change'),
                (method + 'frappe.core.doctype.error_log.error_log.clear_error_logs', {}, 'delete'), (method + 'something.nobody.knows', {}, 'change'),
                (method + 'frappe.handler.run_doc_method', {'dt': 'Item', 'dn': 'I', 'method': 'do_it'}, 'change'), ('/api/v2/method/Item/do_it', {}, 'change'),
                ('/api/v2/method/run_doc_method', {'document': '{"doctype": "Item"}', 'method': 'do_it'}, 'change'),
                ('/api/resource/Item/I', {'run_method': 'do_it'}, 'change'), ('/api/v2/document/Item/I/method/do_it', {}, 'change'),
                ('/', {'cmd': 'something.nobody.knows'}, 'change'), (method + 'erpnext_drive_integrations.file_links.api.fetch', {}, 'file'),
                ('/api/resource/Salary Slip/S', {'run_method': 'get_title'}, 'change'), ('/api/resource/Item/I', {}, None), ('/api/resource/Item', {}, None), ('/app/item', {}, None),
                (method + 'frappe.realtime.has_permission', {'doctype': 'Item'}, None), (method + 'frappe.auth.get_logged_user', {}, None),
                (method + 'erpnext_drive_integrations.portal.sso.session_status', {}, None)):
            self.assertEqual((self.kind('GET', path, form) or [None])[0], expected, (path, form))
        self.assertIsNone(self.kind('OPTIONS', method + 'something.nobody.knows'))
        # P422: the phone asks this once a second while its page is open; an administrator's own sign-in is no row of changes.
        self.assertIsNone(self.kind('POST', method + 'erpnext_drive_integrations.private_network.phone_signin.get', {'number_hash': 'a' * 64}))
        self.assertEqual(self.kind('POST', method + 'erpnext_drive_integrations.private_network.phone_signin.sign_out', {'number_hash': 'a' * 64})[0], 'change')

    def test_every_get_of_our_own_is_known(self):
        app = ROOT / 'erpnext_drive_integrations'
        unknown = []
        for file in app.rglob('*.py'):
            module = '.'.join(('erpnext_drive_integrations', *file.relative_to(app).with_suffix('').parts))
            for found in re.finditer(r'(?m)^@frappe\.whitelist\([^\n]*methods=\(?\[?.GET.\]?\)[^\n]*\n(?:[@ #)][^\n]*\n)*def (\w+)', file.read_text(encoding='utf-8')):
                call = f'{module}.{found[1]}'
                if call not in rules.QUIET and call not in rules.BANK and rules._kind('GET', call, found[1], call) not in ('file', 'export'):
                    unknown.append(call)
        self.assertEqual(unknown, [], 'does it only read? then admin_record/quiet_calls.txt; else a POST')

    def test_records_read_through_a_report_field_are_a_list(self):
        found = rules.act('POST', '/api/method/frappe.desk.query_report.get_data_for_custom_field', {'doctype': 'Salary Slip', 'field': 'net_pay', 'names': '["a", "b"]'}, 200)
        self.assertEqual((found['kind'], found['what'], found['rows']), ('list', 'salary', 2))

    def test_a_line_names_the_record_and_never_what_is_in_it(self):
        found = rules.act('POST', '/api/method/frappe.desk.form.save.savedocs',
                          {'doc': json.dumps({'doctype': 'Item', 'name': 'I1', 'note': 'the secret'}), 'action': 'Save'}, 200)
        self.assertEqual(found, {'kind': 'change', 'what': 'other', 'call': 'frappe.desk.form.save.savedocs', 'type': 'Item', 'name': 'I1', 'rows': None})
        self.assertEqual(rules.rows({'message': {'keys': ['a'], 'values': [['secret'], ['x']]}}), 2)
        self.assertEqual(rules.rows({'message': {'result': [1, 2, 3]}}), 3)
        self.assertIsNone(rules.rows({'message': 'text'}))

    def test_the_days_kept_never_go_below_the_least(self):
        self.assertEqual([rules.keep_days(v) for v in (None, 1, 179, 180, 400, 99999, '200', True)], [365, 180, 180, 180, 400, 3650, 365, 365])


class TheWeek(unittest.TestCase):
    since = MONDAY - datetime.timedelta(weeks=9)

    def page(self, *acts, since=None):
        return rules.page(list(acts), MONDAY, since or self.since)

    def test_the_agreed_examples_word_for_word(self):
        found = self.page(*[did('approve')] * 6, *[did('pass')] * 2, did('setting'), did('refused', what='owner'),
                          *[did('file', 3)] * 412, *[did('file', -7)] * 20, did('tamper', 3, 'records', 23))
        self.assertEqual(found, {
            'Please ask': ['tried to change the records on Thursday at 23:00. It was refused.'],
            'Unusual': ['downloaded 412 files on Thursday. No reason given.'],
            'Normal': ['6 approvals, 2 passes with a reason, 1 setting changed, 412 files downloaded.'],
            'Refused': ["tried once to open the owner's page."]})
        self.assertEqual(rules.week_text(MONDAY), '21 to 27 December')
        self.assertEqual(rules.week_text(datetime.date(2026, 12, 28)), '28 December to 3 January')

    def test_refused_tries(self):
        self.assertEqual(self.page(*[did('refused', what='salary')] * 2), {'Refused': ['tried twice to open a salary slip.']})
        self.assertEqual(self.page(*[did('refused', what='salary')] * 5), {'Please ask': ['tried 5 times to open salary slips. It was refused.']})
        self.assertEqual(self.page(did('open', 1, 'salary', 23, name='S1'), did('open', 1, 'salary', 23, name='S2')),
                         {'Please ask': ['opened 2 salary slips on Tuesday at 23:00.']}, 'if a door was left open the owner sees it')
        once = did('open', 1, 'salary', 11, case='C1', by='Priya', whose='Meena')
        said = lambda *acts: rules.page(list(acts), MONDAY, None, 'Ravi')
        self.assertEqual(said(once, dict(once)), {'Normal': ["Ravi read Meena's salary slip on Tuesday at 11:00. Priya approved it."]}, 'agreed; one line for each case')
        self.assertEqual(said(dict(once, what='id_paper', window='W1')), {'Normal': ["Ravi read Meena's ID paper on Tuesday at 11:00. Priya approved it."]}, 'in a window too')
        self.assertEqual(said(did('open', 1, 'salary', 11, case='C1')), {'Normal': ['Ravi read a salary slip on Tuesday at 11:00.']}, 'nothing is made up')
        self.assertEqual(said(did('open', 1, 'other', 11, case='C2')), {'Normal': ['Ravi read a personnel record on Tuesday at 11:00.']})

    def test_unusual_is_against_the_same_persons_own_weeks(self):
        before = [did('export', -7 * n) for n in range(1, 9)]
        self.assertEqual(self.page(*[did('export')] * 9, *before)['Unusual'], ['exported 9 reports this week. Usually 1.'])
        self.assertNotIn('Unusual', self.page(*[did('export')] * 9, *before * 3), 'three times is not more than three times')
        self.assertNotIn('Unusual', self.page(*[did('export')] * 4))
        self.assertEqual(self.page(did('delete', rows=40), *[did('delete', -7 * n, rows=2) for n in range(1, 9)])['Unusual'],
                         ['deleted 40 records this week. Usually 2.'])
        busy = [did('export', -7)] * 100 + before[1:]
        self.assertEqual(self.page(*[did('export')] * 9, *busy)['Unusual'], ['exported 9 reports this week. Usually 1.'], 'one busy week does not raise the line')
        nights = [did('change', d, hour=h) for d, h in ((0, 23), (1, 2), (2, 23), (4, 4))]   # the first two are one night
        self.assertEqual(self.page(*nights)['Unusual'], ['worked at night on 3 days, between 22:00 and 05:00. Usually never.'])

    def test_the_console_the_logs_and_other_refusals_reach_the_page(self):
        found = self.page(did('console'), did('console'), did('open', what='records'), did('rights'), did('change', failed=True), did('refused', what='records'),
                          *[did('refused')] * 4)
        self.assertEqual(found, {'Normal': ['1 change of accounts and rights, the console used 2 times, 1 log opened, 1 action ended with an error.'],
                                 'Refused': ['tried once to open a log.', 'tried 4 times to do something else that is not allowed.']})
        self.assertEqual(self.page(*[did('list', what='records')] * 3, did('console'))['Normal'], ['the console used once, 3 logs opened.'])
        self.assertEqual(self.page(*[did('refused', what='records')] * 3), {'Please ask': ['tried 3 times to open logs. It was refused.']})

    def test_an_act_that_was_written_before_it_began(self):
        self.assertEqual(self.page(did('delete', begun='x', intent=True), did('delete', begun='x', rows=3)), {'Normal': ['3 records deleted.']})
        self.assertEqual(self.page(did('delete', begun='x', intent=True), did('refused', what='other', begun='x'))['Refused'], ['tried once to do something else that is not allowed.'])
        self.assertEqual(self.page(did('delete', begun='y', intent=True)), {'Normal': ['1 record deleted.']}, 'its request was killed')

    def test_a_flood_is_shown_and_counted(self):
        found = self.page(did('change'), did('change', times=512, flood=True), did('change', times=100, flood=True))
        self.assertEqual(found, {'Unusual': ['did more than 600 actions within ten minutes on Monday at 10:00.'], 'Normal': ['613 records changed.']})

    def test_a_list_again_with_more_rows_counts_the_highest(self):
        self.assertEqual(self.page(did('list', what='salary', rows=1), did('list', what='salary', rows=5000, had=1)),
                         {'Please ask': ['opened 5000 salary slips on Monday at 10:00.']})

    def test_a_break_is_told_once(self):
        self.assertEqual(rules.runs([5, 3, 4, 9]), ['changed:3:5', 'changed:9:9'])
        self.assertEqual(rules.not_told(['changed:5:500'], []), ['changed:5:500'])
        self.assertEqual(rules.not_told(['changed:101:500', 'missing:x'], ['changed:5:500', 'missing:x']), [], 'its old lines were deleted')
        self.assertEqual(rules.not_told(['changed:5:501', 'missing:y'], ['changed:5:500', 'missing:x']), ['changed:5:501', 'missing:y'])

    def test_too_little_to_compare_judges_nothing(self):
        since = MONDAY - datetime.timedelta(weeks=3)
        self.assertNotIn('Unusual', self.page(*[did('export')] * 50, since=since))
        self.assertEqual(rules.whole_weeks(MONDAY, since), 3)
        self.assertEqual(rules.whole_weeks(MONDAY, since + datetime.timedelta(days=1)), 2)

    def test_the_window_stands_apart_and_is_never_unusual(self):
        found = self.page(*[did('change', window='W1')] * 500, *[did('open', what='salary', window='W1')] * 9, did('refused', what='bank', window='W1'))
        self.assertEqual(found, {'Normal': ['Set-up and data moving, 21 to 27 December: 509 actions.'], 'Refused': ['tried once to open bank details.']})

    def test_the_line_of_a_window_counts_the_records(self):
        acts = [did('list', window='W1', rows=400), did('list', window='W1', rows=500, had=400), did('export', window='W1', rows=9000), did('open', window='W1')]
        self.assertEqual(self.page(*acts), {'Normal': ['Set-up and data moving, 21 to 27 December: 9501 actions.']})
        self.assertEqual(rules.rows({'filename': 'Item.csv', 'filecontent': b'Sr,Text\r\n1,"two\r\nlines"\r\n2,x\r\n'}), 2)
        self.assertEqual(rules.rows({'type': 'csv', 'result': 'a\nb\nc'}), 2)
        sheet = b'<worksheet><cols/><sheetData>' + b'<row r="1"><c/></row>' * 90001 + b'</sheetData></worksheet>'   # more than one part
        for kind, seen in (('xl/worksheets/sheet1.xml', 90000), ('other.xml', None)):
            book = io.BytesIO()
            with zipfile.ZipFile(book, 'w', zipfile.ZIP_DEFLATED) as made:
                made.writestr(kind, sheet)
            self.assertEqual(rules.rows({'filename': 'Item.xlsx', 'filecontent': book.getvalue()}), seen)
        self.assertEqual([rules.rows({'filename': name, 'filecontent': v}) for name, v in (('a.csv', b''), ('a.csv', None), ('a.pdf', b'1\n2\n3'))], [None] * 3)

    def test_what_was_done_in_a_window_is_one_line(self):
        acts = [*(did('file', d, hour=23, window='W1') for d in range(5) for _ in range(40)), *(did('change', 1, window='W1', times=7) for _ in range(2)),
                did('rights', 2, window='W1'), did('refused', 2, 'salary', window='W1'), did('tamper', 3, hour=10, window='W1'), did('change', 4)]
        self.assertEqual(self.page(*acts), {
            'Please ask': ['tried to change the records on Thursday at 10:00. It was refused.'],
            'Normal': ['1 record changed, 1 change of accounts and rights.', 'Set-up and data moving, 21 to 27 December: 214 actions.'],
            'Refused': ['tried once to open a salary slip.']})
        day = MONDAY + datetime.timedelta(days=2)
        for window, said in (((day, day), '23 December'), ((day, day + datetime.timedelta(days=13)), '23 to 27 December'), ((MONDAY - datetime.timedelta(days=9), day), '21 to 23 December')):
            self.assertEqual(rules.page([did('change', 2, window='W1')], MONDAY, None, windows={'W1': window}), {'Normal': [f'Set-up and data moving, {said}: 1 action.']})


class Doc(dict):
    def __init__(self, doctype, before=None, new=False, **values):
        super().__init__(values, doctype=doctype)
        self.before, self.new = before, new

    doctype = property(lambda self: self['doctype'])

    def is_new(self):
        return self.new

    def get_doc_before_save(self):
        return self.before


class LogSettings(Doc):
    """Frappe's list. It refuses to be saved with a row whose record type is gone, before any rule of ours is asked."""
    GONE = ('Old Message Log', 'Old Call Log')

    def remove(self, row):
        self['logs_to_clear'].remove(row)

    def save(self, **_):
        if any(not row.ref_doctype or row.ref_doctype in self.GONE for row in self['logs_to_clear']):
            raise fake.ValidationError('Could not find Log DocType')
        guards.log_settings(self)


class Site(OwnerSite):
    """The owner's site with the two tables of the record in SQLite, one transaction like the stand-in's."""

    def setUp(self):
        super().setUp()
        self.start(datetime.datetime(2026, 12, 23, 10, 0))
        self.sqlite = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.sqlite.close)
        common = 'name TEXT PRIMARY KEY, creation, modified, owner, modified_by, sealed TEXT'
        self.sqlite.execute(f'CREATE TABLE `tab{rules.STATE}` ({common})')
        self.sqlite.execute(f'CREATE TABLE `tab{rules.LINE}` ({common}, seq INTEGER, at TEXT, day TEXT, chain TEXT)')
        self.sqlite.execute('BEGIN')
        world, plain = self.world, fake.db.sql

        def sql(query, values=None, **more):
            if 'tabAdmin Record' not in query:
                return plain(query, values, **more)
            return self.sqlite.execute(query.replace('%s', '?').replace(' FOR UPDATE', ''), values or ()).fetchall()

        def end(how, stored):
            def ended(*args, **kwargs):
                self.sqlite.execute(how)
                self.sqlite.execute('BEGIN')
                return stored()
            return ended
        self.logs_kept = LogSettings('Log Settings', logs_to_clear=[])
        self.windows, stored = {}, fake.get_doc
        numbers, sets = self.numbers, self.sets = {}, {}
        cache = {'incrby': lambda key, by: numbers.__setitem__(key, numbers.get(key, 0) + by) or numbers[key], 'expire': lambda *_: None,
                 'get': lambda key: str(numbers[key]).encode() if key in numbers else None, 'sadd': lambda key, *v: sets.setdefault(key, set()).update(v),
                 'smembers': lambda key: set(sets.get(key, ())), 'srem': lambda key, *v: sets.get(key, set()).difference_update(v)}
        self.queued, self.singles = [], []

        class Queue:
            def enqueue_call(queue, func, **more):
                self.queued.append(more)
                return 'the job'
        self.queue = Queue
        before = {name: getattr(fake.local, name, None) for name in (service.WHO, service.ASKED, service.BEGUN)}
        self.addCleanup(lambda: [setattr(fake.local, *each) for each in before.items()])
        fake.local.form_dict, fake.local.db = {}, fake.db
        for patch in (
                *(mock.patch.object(fake.cache, name, call, create=True) for name, call in cache.items()),
                mock.patch.dict(sys.modules, {'rq': types.SimpleNamespace(Queue=Queue)}),
                mock.patch.object(fake.db, 'sql', sql), mock.patch.object(fake.db, 'commit', end('COMMIT', world.commit)),
                mock.patch.object(fake.db, 'rollback', end('ROLLBACK', world.rollback)),
                mock.patch.object(fake, 'get_doc', lambda *a, **k: self.logs_kept
                                  if a == ('Log Settings',) else stored(*a, **k)),
                mock.patch.object(fake, 'get_hooks', create=True, side_effect=lambda name: ['window'] if name == 'admin_record_window' else []),
                mock.patch.object(fake, 'get_attr', create=True, side_effect=lambda path: self.windows.get),
                mock.patch.object(fake, 'get_meta', create=True, side_effect=lambda doctype: types.SimpleNamespace(issingle=doctype == 'System Settings', has_field=lambda _: True) if doctype != 'Made Up' else 1 / 0),
                mock.patch.object(fake.db, 'set_single_value', lambda *args: self.singles.append(args), create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.make_owner()
        with self.on_server():
            service.setup()
            fake.db.commit()
        self.mails.clear()
        world.notices.clear()

    def start(self, moment):
        before = gates.NOW[0]
        self.addCleanup(lambda: gates.NOW.__setitem__(0, before))
        gates.NOW[0] = moment

    def later(self, **time):
        gates.NOW[0] += datetime.timedelta(**time)

    def request(self, user, verb='POST', path='/api/method/frappe.client.save', form=None, status=200, call=None):
        """One request of this person, ended as Frappe ends it: undone when refused, then the hooks."""
        self.act(user)
        fake.local.form_dict, code = form or {}, None
        fake.local.request = types.SimpleNamespace(method=verb, path=path, headers={})
        fake.local.response = Row()
        service.before_request()
        if call:
            try:
                call()
            except Exception:  # noqa: BLE001
                status, code = 403, fake.local.response.get('code')
                fake.db.rollback()
        service.after_request(response=types.SimpleNamespace(status_code=status), request=fake.local.request)
        return code

    def lines(self):
        return [dict(service._open(sealed), day=day) for sealed, day in
                self.sqlite.execute(f'SELECT sealed, day FROM `tab{rules.LINE}` ORDER BY seq')]

    def tick(self):
        self.act('Administrator')
        fake.local.request, fake.local.job = None, True
        service.before_job()
        self.addCleanup(lambda: hasattr(fake.local, 'job') and delattr(fake.local, 'job'))
        service.tick()
        del fake.local.job

    def change(self, query, *values):
        self.sqlite.execute(query, values)
        fake.db.commit()


class TheRecord(Site):
    def test_only_administrators_are_written_down_and_nothing_readable_is_stored(self):
        self.request(PERSON)
        self.request(A, form={'doctype': 'Item', 'name': 'the-hidden-name'})
        line, = self.lines()
        self.assertEqual((line['user'], line['kind'], line['type'], line['name'], line['address']), (A, 'change', 'Item', 'the-hidden-name', '203.0.113.7'))
        stored = str(self.sqlite.execute(f'SELECT * FROM `tab{rules.LINE}`').fetchall())
        for word in (A, 'Item', 'the-hidden-name', '203.0.113.7'):
            self.assertNotIn(word, stored)

    def test_a_refusal_is_written_though_the_request_was_undone_and_only_once(self):
        def guard():
            service.refused(None, 'Salary Slip', 'S1', code='private')
            ownership.refuse('owner_only')
        form = {'doctype': 'Salary Slip', 'name': 'S1'}
        self.request(A, 'GET', '/api/method/frappe.desk.form.load.getdoc', form, call=guard)
        self.assertEqual([(a['kind'], a['what'], a['name']) for a in self.lines()], [('refused', 'salary', 'S1')])
        self.request(A, 'GET', '/api/method/frappe.desk.form.load.getdoc', form, call=guard)
        self.assertEqual(len(self.lines()), 1, 'a page that asks by itself')
        self.request(A, 'GET', '/api/method/frappe.desk.form.load.getdoc', dict(form, name='S2'), status=403)
        self.assertEqual(self.lines()[-1]['name'], 'S2')
        self.request(PERSON, 'GET', '/x', call=guard)
        self.assertEqual(len(self.lines()), 2)

    def test_a_session_opened_as_somebody_else_and_the_built_in_account(self):
        self.request('Administrator')
        with mock.patch.object(service, '_behind', return_value=A):
            self.request(PERSON)
        self.assertEqual([(a['user'], a.get('behind')) for a in self.lines()], [('Administrator', None), (PERSON, A)])

    def test_the_window_and_a_single_case_are_marked(self):
        self.windows[A] = 'W1'
        self.request(A)
        self.request(B, call=lambda: service.note('open', 'salary', 'x', 'Salary Slip', 'S1', case='C1'))
        self.assertEqual([(a['user'], a.get('window'), a.get('case')) for a in self.lines()][:2], [(A, 'W1', None), (B, None, 'C1')])

    def test_what_the_database_does_not_take_waits_outside_it(self):
        with mock.patch.object(service, '_write', side_effect=OSError):
            self.request(A)
        fake.flags.read_only = True
        self.request(B)
        fake.flags.read_only = False
        self.assertEqual(self.lines(), [])
        self.tick()
        self.assertEqual([a['user'] for a in self.lines()], [A, B])
        self.tick()
        self.assertEqual(len(self.lines()), 2)

    def test_a_day_is_closed_also_when_nothing_happened(self):
        self.request(A)
        self.request(A, form={'doctype': 'Item', 'name': 'I1'}, path='/api/method/frappe.client.delete')
        self.later(days=1)
        self.tick()
        self.later(days=1)
        self.tick()
        self.assertEqual([(a['day'], a['count']) for a in self.lines() if a['kind'] == 'day'], [('2026-12-23', 2), ('2026-12-24', 0)],
                         'a line before an act and the one after it are one action')
        self.assertEqual((service.verify(), self.mails), ([], []))

    def test_a_day_closed_too_late_is_told(self):
        self.request(A)
        self.later(days=3)
        self.tick()
        self.assertEqual(self.mails, [], 'only in the Monday report')
        self.assertEqual([a['values']['day'] for a in self.lines() if a.get('code') == 'line_late'], ['2026-12-23', '2026-12-24'])
        self.assertEqual(rules.said([(at(5), 'line_late', {'day': '2026-12-23'})], False),
                         [{'heading': 'Not complete', 'lines': ['Saturday at 10:00: The record of 23 December was closed more than a day late.', rules.SAID_LOST]}])
        self.assertEqual(service.verify(), [])

    def test_what_takes_away_gives_rights_or_takes_out_is_written_before_it_begins(self):
        def killed():
            raise SystemExit   # the worker is gone: no after_request
        for path in ('frappe.client.delete', 'frappe.share.add', 'frappe.desk.reportview.export_query'):
            with self.assertRaises(SystemExit):
                self.request(A, path='/api/method/' + path, form={'doctype': 'Item', 'name': 'I1'}, call=killed)
            line = self.lines()[-1]
            self.assertEqual((line['call'], line['name'], line['intent']), (path, 'I1', True))
        self.request(A, path='/api/method/frappe.client.delete', form={'doctype': 'Item', 'name': 'I2'})
        before, after = self.lines()[-2:]
        self.assertEqual((before['begun'], before['intent'], after.get('intent'), after['code']), (after['begun'], True, None, '200'))
        self.request(A)
        self.assertNotIn('begun', self.lines()[-1])

    def test_nobody_elses_request_pays_for_it(self):
        self.request(A)   # the queue is followed from here on
        with mock.patch.object(service, '_registry', side_effect=AssertionError), mock.patch.object(service, '_state', side_effect=AssertionError), \
                mock.patch.object(rules, 'act', side_effect=AssertionError), mock.patch.object(fake, 'log_error', create=True) as said:
            self.request(PERSON, path='/api/method/frappe.client.delete', form={'doctype': 'Item'},
                         call=lambda: self.queue().enqueue_call('x', kwargs={'user': PERSON, 'method': 'x.y'}))
        said.assert_not_called()
        self.assertEqual((len(self.lines()), len(self.queued)), (1, 1))

    def test_the_record_never_stops_a_request(self):
        for broken in ('_act', '_store', 'watched'):
            with mock.patch.object(service, broken, side_effect=OSError), mock.patch.object(fake, 'log_error', create=True):
                self.act(A)
                fake.local.request = types.SimpleNamespace(method='POST', path='/api/method/frappe.client.delete', headers={})
                service.before_request()
                service.after_request(response=types.SimpleNamespace(status_code=200), request=fake.local.request)   # the other hooks come after it

    def test_an_act_that_goes_on_as_administrator_stays_its_doers(self):
        self.request(A, call=lambda: self.act('Administrator'))
        self.request(PERSON, call=lambda: self.act('Administrator'))
        self.act(A)
        service.before_job('x.y', {})
        self.act('Administrator')
        service.after_job('x.y', {'doctype': 'Item'})
        self.assertEqual([(a['user'], a['call']) for a in self.lines()], [(A, 'frappe.client.save'), (A, 'x.y')])

    def test_who_queued_a_job_that_runs_as_administrator(self):
        job = {'user': 'Administrator', 'method': 'x.y', 'kwargs': {'doctype': 'Item'}}
        push = lambda: self.assertEqual(self.queue().enqueue_call('execute_job', kwargs=job), 'the job')
        self.request(A, call=push)
        self.assertEqual([(a['user'], a['call'], a.get('runs_as')) for a in self.lines()], [(A, 'x.y', 'Administrator'), (A, 'frappe.client.save', None)])
        self.request(PERSON, call=push)
        self.request(A, call=lambda: self.queue().enqueue_call('execute_job', kwargs=dict(job, user=A)))
        self.assertEqual((len(self.lines()), len(self.queued)), (3, 3))
        with mock.patch.object(service, '_queued', side_effect=OSError):
            push()

    def test_a_list_with_more_rows_is_not_hidden_by_a_small_one(self):
        def answer(rows, **form):
            self.request(A, path='/api/method/frappe.desk.reportview.get', form={'doctype': 'Salary Slip', **form},
                         call=lambda: fake.local.response.update(message=[1] * rows))
        for rows in (1, 5000, 300):
            answer(rows)
        answer(20, start=20)
        self.assertEqual([(a['rows'], a.get('had')) for a in self.lines()], [(1, None), (5000, 1), (20, None)])

    def test_a_flood_is_counted_and_shown_and_no_deletion_is_lost(self):
        with mock.patch.object(rules, 'FLOOD', 5):
            for _ in range(5 + 13):
                self.request(A)
            for n in range(3):
                self.request(A, path='/api/method/frappe.client.delete', form={'doctype': 'Item', 'name': f'I{n}'})
            self.request(B)
            changes = [a for a in self.lines() if a['kind'] == 'change' and a['user'] == A]
            self.assertEqual(([a.get('times') for a in changes], sum(a.get('flood', False) for a in changes)), ([None] * 5 + [1, 1, 2, 4], 4))
            self.assertEqual([a['name'] for a in self.lines() if a['kind'] == 'delete' and not a.get('intent')], ['I0', 'I1', 'I2'])
            self.assertNotIn('flood', self.lines()[-1], 'somebody else')
            self.later(minutes=11)
            self.tick()
            self.tick()
            self.assertEqual(sum(a.get('times', 1) for a in self.lines() if a['kind'] == 'change' and a['user'] == A), 18)

    def test_in_a_flood_what_counts_most_keeps_its_name(self):
        with mock.patch.object(rules, 'FLOOD', 2):
            for _ in range(3):
                self.request(A)
            for n in range(3):
                self.request(A, path='/api/method/erpnext_drive_integrations.notifications.api.approval_decide', form={'doctype': 'Item', 'name': f'P{n}'})
                self.request(A, form={'doc': json.dumps({'doctype': 'System Settings', 'name': f'E{n}'})})
                self.request(A, 'GET', f'/api/resource/Salary Slip/S{n}')
                fake.cache.data.clear()   # as after a minute
        named = {kind: [a['name'] for a in self.lines() if a['kind'] == kind and not a.get('times')] for kind in ('approve', 'setting', 'open')}
        self.assertEqual(named, {'approve': ['P0', 'P1', 'P2'], 'setting': ['E0', 'E1', 'E2'], 'open': ['S0', 'S1', 'S2']})

    def test_in_a_flood_a_file_keeps_its_name_and_made_up_names_are_one(self):
        with mock.patch.object(rules, 'FLOOD', 0):
            for n in range(3):
                self.request(A, 'GET', f'/private/files/f{n}.pdf')
            for n in range(20):
                self.request(A, 'GET', f'/api/method/made.up{n}', status=404)
                self.request(A, form={'doctype': 'Made Up', 'name': 'x'}, path=f'/page{n}')
                self.request(A, path='/api/v2/mcp', form={'method': 'tools/call', 'params': {'name': 'call_method', 'arguments': {'method': f'made.up{n}'}}})
        self.assertEqual([a['name'] for a in self.lines() if a['kind'] == 'file'], [f'/private/files/f{n}.pdf' for n in range(3)])
        with service._registry() as db:
            rows = [service._open(r['sealed']) for r in db.execute('SELECT sealed FROM admin_record_counted').fetchall()]
        self.assertEqual(len(rows), 2)   # those that failed and those that did not
        self.assertFalse([r for r in rows if r.get('call') or r.get('type')])
        with mock.patch.object(rules, 'FLOOD', 0):
            self.request(B)
        with service._registry() as db:
            self.assertEqual(db.execute('SELECT count(*) AS n FROM admin_record_counted').fetchone()['n'], 3)

    def test_the_calls_of_one_screen_opened_the_record_once(self):
        for call in ('getdoc', 'get_docinfo', 'get_docinfo'):
            self.request(A, 'GET', f'/api/method/frappe.desk.form.load.{call}', {'doctype': 'Salary Slip', 'name': 'S1'})
        self.request(A, 'GET', '/api/method/frappe.desk.form.load.getdoc', {'doctype': 'Salary Slip', 'name': 'S2'})
        self.assertEqual([a['name'] for a in self.lines()], ['S1', 'S2'])

    def test_one_who_does_far_more_than_usual_in_a_day_is_told_once(self):
        for among, seen in ((rules.MANY_LINES, [2000, 2000, 200, 10000]), (rules.MANY_TIMES, [5, 5, 2, 20]), (rules.MANY_LEAST, [200, 200, 50, 2000]), (rules.MANY_NEW, [500, 500, 200, 2000]),
                            (rules.ROWS_LEAST, [1000, 1000, 200, 5000]), (rules.ROWS_NEW, [2000, 2000, 500, 5000]), (rules.ROWS_LINES, [5000, 5000, 1000, 20000])):
            self.assertEqual([rules.keep_days(v, among) for v in (None, 'x', 1, 10 ** 9)], seen)
        self.assertEqual(rules.text('many_lines', name='MD', n=f'{2000:,}', day='Thursday'), 'MD did 2,000 things on Thursday, far more than usual. Please ask why.')
        with mock.patch.object(rules, 'MANY_LINES', (4, 4, 4)):   # from here on always, whatever the usual is
            for _ in range(3):
                self.request(A)
                self.request(B)
            self.tick()
            self.assertEqual(self.mails, [], 'six lines, but three for each')
            self.windows[B] = 'W1'
            for _ in range(5):
                self.request(B)
            self.request(A)
            self.tick()
            self.tick()
            self.assertEqual([m[1] for m in self.mails], ['Anna did 4 things on Wednesday, far more than usual. Please ask why.'], 'once, and nothing of a window')
            for _ in range(3):
                self.request(A)
            self.tick()
            self.assertEqual(len(self.mails), 1, 'seven are not twice four')
            self.request(A)
            self.tick()
            self.tick()
            self.assertEqual([m[1] for m in self.mails][1:], ['Anna did 8 things on Wednesday, far more than usual. Please ask why.'], 'doubled')
            self.later(days=1)
            for _ in range(4):
                self.request(A)
            self.later(hours=13, minutes=55)     # just before midnight, and the job runs after it
            self.request(A)
            self.later(minutes=10)
            self.tick()
            self.assertEqual([m[1] for m in self.mails][2:], ['Anna did 5 things on Thursday, far more than usual. Please ask why.'])

    def test_far_more_is_measured_by_the_persons_own_usual_day(self):
        few, day = (5, 200, 500, 2000), lambda n: MONDAY + datetime.timedelta(days=n)
        def usual(days, start=100, floor=40):
            lines, last = {}, max(days, default=day(0))
            for one in (day(n) for n in range((last - day(0)).days + 1)):   # each day is closed after the other
                lines[one] = {'by': {A: days[one]} if days.get(one) else {}}
                lines[one]['usual'] = {'by': rules.usual(one, lines, 'by', start, floor)}
                lines.pop(one - datetime.timedelta(days=28), None)          # no older line is needed
            return lines[last]['usual']['by'].get(A)
        self.assertEqual([rules.many_from(usual({day(n): each for n, each in enumerate(days)}), *few)
                          for days in ([], [50] * 4, [50] * 4 + [0, None], [50] * 5, [150] * 5, [900] * 9, [50, 50, 50, 90000, 90000], [5] * 9)],
                         [500, 500, 500, 250, 750, 1000, 250, 200])
        before = {day(n): 60 for n in range(5)}
        self.assertEqual(usual({**before, day(90): 700, day(91): 700}), 60, 'after a pause the last known one')
        # Nobody raises their own usual day in a few days: at most twice that of 28 days before.
        self.assertEqual([usual({**before, **{day(90 + n): 700 for n in range(length)}}) for length in (5, 28, 32, 33, 61, 90)], [120, 120, 120, 240, 480, 700])
        self.assertEqual(rules.many_from(usual({day(n): 999 for n in range(5)}, 400, 200), 5, 1000, 2000, 5000), 4000)
        self.assertEqual(rules.per_account([did(kind, window='W1', user=A) for kind in ('rights', 'console', 'refused', 'tamper', 'change')], 'by'), {A: 4},
                         'a window is for moving data')
        self.assertEqual(rules.per_account([did('export', rows=9000, user=A), did('list', rows=500, had=400, user=A), did('delete', user=A), did('change', rows=70, user=A),
                                        did('export', rows=9000, user=B, window='W1')], 'rows'), {A: 9101})
        with mock.patch.object(rules, 'MANY_LEAST', (4, 4, 4)), mock.patch.object(rules, 'MANY_NEW', (50, 50, 50)), \
                mock.patch.object(rules, 'MANY_TIMES', (3, 3, 3)):
            for _ in range(5):
                for user, n in ((A, 2), (B, 4)):
                    for _ in range(n):
                        self.request(user)
                self.windows[A] = 'W1'
                for _ in range(9):
                    self.request(A)          # moving data makes no day usual
                self.windows.clear()
                self.later(days=1)
                self.tick()
            self.assertEqual([a['by'] for a in self.lines() if a['kind'] == 'day'][-5:], [{A: 2, B: 4}] * 5)
            for _ in range(5):
                self.request(A)
                self.request(B)
            self.tick()
            self.assertEqual(self.mails, [])
            self.request(A)
            for _ in range(6):
                self.request(B)
            self.tick()
            self.tick()
            self.assertEqual([m[1] for m in self.mails], ['Anna did 6 things on Monday, far more than usual. Please ask why.'], 'eleven are not three times four')
            self.assertEqual(service.verify(), [])

    def test_one_export_of_many_records_is_told_with_their_number(self):
        def export(user, rows):
            self.request(user, path='/api/method/frappe.desk.reportview.export_query', form={'doctype': 'Item'},
                         call=lambda: fake.local.response.update(filename='Item.csv', filecontent=b'Name' + b'\nx' * rows))
        export(A, 1999)
        self.tick()
        self.assertEqual(self.mails, [], 'nobody knows yet what is usual')
        self.windows[B] = 'W1'
        export(B, 9000)
        self.windows.clear()
        export(A, 7001)
        self.tick()
        self.tick()
        self.assertEqual([m[1] for m in self.mails], ['Anna did 9,000 things on Wednesday, far more than usual. Please ask why.'])
        self.later(days=1)
        self.tick()
        day = [a for a in self.lines() if a['kind'] == 'day'][-1]
        self.assertEqual((day['by'], day['rows']), ({A: 2}, {A: 9000}))

    def far(self):
        return [m[1] for m in self.mails]

    def test_a_shared_phone_number_makes_no_one_person(self):
        for user in (A, B):
            self.world.committed['User'][user]['mobile_no'] = '9876543210'
        with mock.patch.object(rules, 'MANY_LINES', (6, 6, 6)):
            for user in (A, A, A, A, A, B):
                self.request(user)
            self.tick()
            self.assertEqual(self.far(), [], 'five and one, by two people')
            for _ in range(5):
                self.request(B)
            self.tick()
            self.assertEqual(self.far(), [f'{ownership.full_name(B)} did 6 things on Wednesday, far more than usual. Please ask why.'], 'who did it')

    def test_accounts_that_surely_are_one_person_count_together_and_are_named(self):
        plain = fake.get_all
        staff = lambda doctype, *args, **more: (['E1'] if (more.get('filters') or {}).get('user_id') == A or (more.get('filters') or {}).get('personal_email') == B else []) \
            if doctype == 'Employee' and more.get('fields') != ['employee_name', 'status'] else plain(doctype, *args, **more)
        with mock.patch.object(rules, 'MANY_LINES', (6, 6, 6)), mock.patch.object(fake, 'get_all', staff):
            self.assertEqual(service._persons([A, B, PERSON]), [{A, B}])
            for user in (A, A, B, B, B, B):
                self.request(user)
            self.tick()
            self.tick()
            both = f'{ownership.with_address(B)} and Anna ({A})'
            self.assertEqual(self.far(), [f'{both} did 6 things on Wednesday, far more than usual. Please ask why.'], 'the one that did the most first')
            for _ in range(3):
                self.request(B)
            self.tick()
            self.assertEqual(len(self.mails), 1, 'also not for the one account alone')
            with mock.patch.object(service, '_surely', side_effect=ValueError):
                self.assertEqual(service._persons([A, B]), [])
        both_written = lambda doctype, *args, **more: ['E1', 'E2'] if doctype == 'Employee' and 'company_email' in more['filters'] else []
        with mock.patch.object(fake, 'get_all', both_written):
            self.assertEqual(service._surely(A), set(), 'an office address on two staff records')

    def test_the_lowest_usual_day_counts_so_nobody_hides_behind_a_busier_account(self):
        with mock.patch.object(rules, 'MANY_LEAST', (4, 4, 4)), mock.patch.object(rules, 'MANY_TIMES', (3, 3, 3)), \
                mock.patch.object(service, '_surely', lambda account: {'one'} if account in (A, B) else set()):
            for _ in range(5):
                for user, n in ((A, 2), (B, 20)):
                    for _ in range(n):
                        self.request(user)
                self.later(days=1)
            self.tick()
            self.mails.clear()
            for _ in range(5):
                self.request(A)
            self.request(B)
            self.tick()
            self.assertEqual(len(self.far()), 1, 'six are three times two, though not three times twenty')
            self.assertIn('did 6 things on Monday', self.far()[0])

    def test_any_24_hours_are_a_day_and_one_message_comes(self):
        with mock.patch.object(rules, 'MANY_LINES', (8, 8, 8)):
            self.later(hours=13, minutes=20)   # from 10:00, so shortly before midnight
            for _ in range(5):
                self.request(A)
            self.tick()
            self.later(minutes=50)
            for _ in range(5):
                self.request(A)
            self.tick()
            self.tick()
            self.assertEqual(self.far(), ['Anna did 10 things on Wednesday and Thursday, far more than usual. Please ask why.'])
            for _ in range(4):
                self.request(A)
            self.tick()
            self.assertEqual(len(self.far()), 1, 'Thursday alone is no second message')
        moment = lambda hour: (at(0, 0) + datetime.timedelta(hours=hour), A, 1)
        self.assertEqual([len(part) for part in rules.stretches([moment(h) for h in (1, 20, 23, 25, 30, 43.9, 44)])], [3, 4, 5])

    def test_an_error_there_stops_neither_the_daily_check_nor_mondays_mail(self):
        service.switch(True)
        self.mails.clear()
        self.later(days=7)
        with mock.patch.object(service, '_many', side_effect=ValueError), mock.patch.object(fake, 'log_error', create=True) as said:
            self.tick()
            self.tick()
        self.assertEqual(len([c for c in said.call_args_list if 'far more' in c.kwargs.get('title', '')]), 1)
        self.assertEqual(service._state()['verified'], str(service._utc().date()))
        self.assertIn(rules.TEXTS['monday'], [m[1] for m in self.mails] + [m[2].split('\n')[0] for m in self.mails])

    def test_two_with_the_same_name_are_told_apart(self):
        name = lambda: service.sources.called(A)
        self.assertEqual(name(), 'Anna')
        with mock.patch.object(ownership, 'full_name', lambda user: 'Anna'):
            for doctype in ('User', 'Employee'):
                with mock.patch.object(fake, 'get_all', lambda kind, **_: [A, B] if kind == doctype else [None]):  # noqa: B023
                    self.assertEqual(name(), f'Anna ({A})', doctype)
        with mock.patch.object(ownership, 'full_name', lambda user: user):
            self.assertEqual(name(), A, 'an address names one account')

    def test_one_closing_line_a_day_is_read_and_only_for_somebody_above_the_floor(self):
        for _ in range(40):
            self.request(A)
            self.later(days=1)
            self.tick()
        self.request(A)
        plain, read = fake.db.sql, []

        def sql(query, *args, **more):
            found = plain(query, *args, **more)
            read.append(len(found) if '`day`<' in query else 0)
            return found
        with mock.patch.object(fake.db, 'sql', sql):
            service._many()
            self.assertEqual(sum(read), 0)
            with mock.patch.object(rules, 'MANY_LEAST', (1, 1, 1)):
                service._many()
            self.assertEqual(sum(read), 2, 'one for yesterday and one for today, however long the record is')
            self.later(days=1)
            read.clear()
            service._counts(service._utc().date())
            self.assertEqual(sum(read), 28, 'to close a day')

    def test_one_act_of_a_seldom_used_account_alarms_nobody(self):
        self.assertEqual([rules.measured(by) for by in ({A: 400, B: 1}, {A: 300, B: 100}, {A: 5, B: 1}, dict.fromkeys('vwxyz', 1))], [[A], [A, B], [A], ['v']])
        with mock.patch.object(rules, 'MANY_LEAST', (4, 4, 4)), mock.patch.object(rules, 'MANY_TIMES', (3, 3, 3)), \
                mock.patch.object(service, '_surely', lambda account: {'one'} if account in (A, B) else set()):
            for _ in range(5):
                for user, n in ((A, 10), (B, 1)):
                    for _ in range(n):
                        self.request(user)
                self.later(days=1)
            self.tick()
            self.mails.clear()
            for _ in range(12):
                self.request(A)
            self.request(B)
            self.tick()
            self.assertEqual(self.far(), [], 'twelve and one, by somebody who usually does ten')
            for _ in range(4):
                self.request(B)
            self.tick()
            self.assertEqual(len(self.far()), 1, 'five by the account that usually does one')

    def test_nobody_waits_for_more_than_the_writing(self):
        self.request(A, form={'doctype': 'Item', 'name': 'I'}, path='/api/method/frappe.client.delete')
        order, plain, commit, opened, registry = [], fake.db.sql, fake.db.commit, service._open, service._registry

        def sql(query, *args, **more):
            order.append('lock' if 'FOR UPDATE' in query else 'delete' if query.startswith('DELETE') else 'read' if '`at`>=' in query else 'sql')
            return plain(query, *args, **more)
        self.later(days=1)
        with mock.patch.object(fake.db, 'sql', sql), mock.patch.object(fake.db, 'commit', lambda: order.append('commit') or commit()), \
                mock.patch.object(service, '_registry', lambda: order.append('registry') or registry()), \
                mock.patch.object(service, '_send', side_effect=lambda *_: order.append('mail') or True), \
                mock.patch.object(service, '_window', side_effect=lambda user: order.append('window')), \
                mock.patch.object(service, 'keep_days', return_value=-2), mock.patch.object(rules, 'FLOOD', 0):
            self.request(A)
            self.tick()
        held, inside = False, []
        for each in order:
            held = held or each == 'lock'
            if held:
                inside.append(each)
            held = held and each != 'commit'
        self.assertIn('read', order)
        self.assertIn('delete', order)
        self.assertEqual(set(inside), {'lock', 'sql', 'commit'}, order)
        self.assertEqual(service.verify(), [])

    def test_the_door_for_ai_tools_is_shut_by_every_migrate(self):
        self.assertEqual(self.singles, [('System Settings', 'enable_mcp', 0)])

    def test_what_was_counted_survives_a_cleared_cache(self):
        with mock.patch.object(rules, 'FLOOD', 5):
            for _ in range(5 + 13):
                self.request(A)
            self.numbers.clear()
            self.sets.clear()
            self.later(minutes=11)
            self.tick()
            self.tick()
        self.assertEqual(sum(a.get('times', 1) for a in self.lines() if a['kind'] == 'change' and a['user'] == A), 18)
        with mock.patch.object(rules, 'FLOOD', 0), mock.patch.object(service, '_registry', side_effect=OSError):
            for _ in range(3):
                self.request(B)
        self.assertEqual(len([a for a in self.lines() if a['user'] == B]), 3, 'nothing can count: each one a line')

    def test_the_owner_hears_when_a_line_can_be_written_nowhere(self):
        with mock.patch.object(service, '_write', side_effect=OSError), mock.patch.object(service, '_wait', side_effect=OSError):
            for _ in range(3):
                self.request(A)
            self.assertEqual(len(self.mails), 1, 'one in ten minutes')
            self.assertIn(rules.TEXTS['lost'], str(self.mails))
            self.later(minutes=11)
            fake.cache.data.clear()
            with mock.patch.object(service, '_send', side_effect=OSError):
                self.request(A)   # nothing works: the answer goes out all the same
        self.assertEqual(len(self.mails), 1)
        self.tick()
        self.assertEqual(len(self.mails), 2, 'said when it can be')
        self.tick()
        self.assertEqual(len(self.mails), 2)

    def test_the_registry_is_read_before_the_row_is_locked(self):
        order, plain, copy = [], fake.db.sql, service._copy
        with mock.patch.object(service, '_copy', side_effect=lambda: order.append('registry') or copy()), \
                mock.patch.object(fake.db, 'sql', lambda query, *a, **k: ('FOR UPDATE' in query and order.append('lock')) or plain(query, *a, **k)):
            self.request(A)
        self.assertEqual(order[:2], ['registry', 'lock'])

    def test_a_refreshed_test_site_starts_again(self):
        self.request(A)
        for table in (rules.LINE, rules.STATE):
            self.change(f'DELETE FROM `tab{table}`')
        with self.assertRaises(fake.PermissionError):
            self.request(A)
            fake.local.request = types.SimpleNamespace(method='POST', path='/x', headers={})
            service.start_again()
        with self.on_server():
            with self.assertRaises(fake.PermissionError):
                service.start_again()   # not a test copy
            for tier in ('', 'production'):   # the mark of a test copy came along with a file, or somebody put it there
                with mock.patch.dict(fake.conf, {'cloud_test_copy': True}), mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': tier}), \
                        self.assertRaises(fake.PermissionError):
                    service.start_again()
            with mock.patch.dict(fake.conf, {'cloud_test_copy': True}), mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': 'test'}):
                service.start_again()
        self.assertEqual(self.lines(), [])
        self.request(A)
        self.later(days=1)
        self.tick()
        self.assertEqual((service.verify(), self.mails), ([], []))
        self.assertIn("bench('erpnext_drive_integrations.admin_record.service.start_again')", (ROOT / 'tools/restore_test_data.py').read_text(encoding='utf-8'))
        self.assertIn("'Admin Record Line', 'Admin Record State']", (ROOT / 'tools/cripple_snapshot.py').read_text(encoding='utf-8').split('CUT_EXTRA')[0])


class TheChain(Site):
    def setUp(self):
        super().setUp()
        for _ in range(3):
            for n in range(3):
                self.request(A, form={'doctype': 'Item', 'name': f'I{n}'})
            self.later(days=1)
            self.tick()
        self.assertEqual((service.verify(), self.mails), ([], []))

    def told(self):
        self.later(days=1)
        self.tick()
        said = [mail[1] for mail in self.mails]
        self.later(days=1)
        self.tick()
        self.assertEqual(len(self.mails), len(said), 'once')
        return said

    def test_a_line_changed_taken_out_or_put_in(self):
        sealed = self.sqlite.execute(f'SELECT sealed FROM `tab{rules.LINE}` WHERE seq=1').fetchone()[0]
        for query, values in ((f'UPDATE `tab{rules.LINE}` SET sealed=? WHERE seq=6', (sealed,)), (f'DELETE FROM `tab{rules.LINE}` WHERE seq=6', ()),
                              (f"UPDATE `tab{rules.LINE}` SET at='2026-12-20 10:00:00' WHERE seq=6", ()),
                              (f"INSERT INTO `tab{rules.LINE}` (name, seq, at, sealed, chain) VALUES ('x', 6, '2026-12-24 10:00:00', ?, 'y')", (sealed,))):
            self.sqlite.execute('SAVEPOINT here')
            self.sqlite.execute(query, values)
            with mock.patch.object(fake.db, 'commit'):
                self.assertTrue([p for p in service.verify() if p.startswith('changed')], query)
            self.sqlite.execute('ROLLBACK TO here')

    def test_the_owner_is_told_once_by_mail_and_in_the_desk(self):
        self.change(f'DELETE FROM `tab{rules.LINE}` WHERE seq=6')
        self.assertEqual(self.told(), [rules.TEXTS['changed']])
        self.assertIn((OWNER, rules.TEXTS['changed']), self.world.notices)

    def test_a_whole_day_taken_away(self):
        self.change(f"DELETE FROM `tab{rules.LINE}` WHERE (at LIKE '2026-12-24%' AND day IS NULL) OR day='2026-12-24'")
        self.assertEqual(self.told(), ['The record of 24 December is missing. Call the person who runs the server.'])

    def test_lines_cut_off_at_the_end_with_the_state_put_back(self):
        old = self.sqlite.execute(f'SELECT sealed FROM `tab{rules.STATE}`').fetchone()[0]
        self.request(A, form={'doctype': 'Item', 'name': 'last'})
        self.change(f'DELETE FROM `tab{rules.LINE}` WHERE seq=(SELECT MAX(seq) FROM `tab{rules.LINE}`)')
        self.change(f'UPDATE `tab{rules.STATE}` SET sealed=?', old)
        self.assertEqual(self.told(), [rules.TEXTS['changed']], 'the copy outside the database knows')

    def test_everything_emptied(self):
        self.change(f'DELETE FROM `tab{rules.LINE}`')
        self.change(f'DELETE FROM `tab{rules.STATE}`')
        self.assertTrue(self.told())

    def test_many_broken_lines_are_told_once_also_when_they_grow_old(self):
        self.change(f"UPDATE `tab{rules.LINE}` SET chain='x'")
        self.assertEqual(self.told(), [rules.TEXTS['changed']])
        self.assertEqual(len([p for p in service.verify() if p.startswith('changed')]), 1)

    def test_a_mail_that_does_not_go_out_is_sent_later(self):
        self.change(f'DELETE FROM `tab{rules.LINE}` WHERE seq=6')
        self.later(days=1)
        with mock.patch.object(owner_recovery, '_send', return_value=False):
            self.tick()
        self.assertEqual(self.mails, [])
        self.later(minutes=10)
        self.tick()
        self.assertEqual([m[1] for m in self.mails], [rules.TEXTS['changed']])

    def test_old_days_go_and_the_chain_still_fits(self):
        with mock.patch.object(service, 'keep_days', return_value=180):
            self.later(days=182)
            self.tick()
            self.mails.clear()   # closed late: test_a_day_closed_too_late_is_told
            first = self.sqlite.execute(f'SELECT MIN(day) FROM `tab{rules.LINE}`').fetchone()[0]
            self.assertEqual(first, str((gates.NOW[0] - datetime.timedelta(days=181)).date()))
            self.later(days=1)
            self.tick()
        self.assertEqual((service.verify(), self.mails), ([], []))


class TheGuards(Site):
    def refused(self, call, doc, method='validate'):
        self.mails.clear()
        fake.cache.data.clear()   # as after ten minutes
        self.assertEqual(self.request(A, call=lambda: call(doc, method)), 'server_only', doc)
        self.assertEqual(self.lines()[-1]['kind'], 'tamper')
        self.assertIn('Anna tried to change the records about administrators on Wednesday at ', self.mails[0][1])

    def allowed(self, call, doc, method='validate'):
        self.assertIsNone(self.request(A, call=lambda: call(doc, method)))

    def test_many_tries_are_many_lines_and_one_mail(self):
        for n in range(5):
            self.request(A, call=lambda: guards.log_row(Doc('Version', name=f'v{n}'), 'on_trash'))
        self.assertEqual((len(self.lines()), len(self.mails)), (5, 1))

    def test_a_line_of_a_log_stays(self):
        for log in ('Version', 'Access Log', 'Deleted Document', 'Thin Client Web Log', rules.LINE):
            for event in ('validate', 'on_trash', 'before_rename'):
                self.refused(guards.log_row, Doc(log, name='x'), event)
        self.allowed(guards.log_row, Doc('Version', new=True))
        with self.on_server():
            guards.log_row(Doc('Version', name='x'), 'on_trash')

    def test_nobody_opens_a_log_to_more_people_or_changes_its_kind(self):
        for doc in (Doc('Custom DocPerm', parent='Access Log'), Doc('DocShare', share_doctype='Version'), Doc('Custom Field', dt=rules.STATE),
                    Doc('Property Setter', doc_type='Activity Log'), Doc('DocType', name=rules.LINE)):
            self.refused(guards.about_a_log, doc)
            self.refused(guards.about_a_log, doc, 'on_trash')
        self.allowed(guards.about_a_log, Doc('Custom DocPerm', parent='Item'))

    def test_the_history_of_changes_stays_on(self):
        setter = lambda value: Doc('Property Setter', doc_type='Item', property='track_changes', value=value)
        self.refused(guards.history_stays_on, setter('0'))
        self.allowed(guards.history_stays_on, setter('1'))
        self.refused(guards.history_stays_on, setter('1'), 'on_trash')
        self.allowed(guards.history_stays_on, setter('0'), 'on_trash')
        self.refused(guards.history_stays_on, Doc('DocType', before={'track_changes': 1}, name='Mine', track_changes=0))
        self.allowed(guards.history_stays_on, Doc('DocType', before={'track_changes': 0}, name='Mine', track_changes=0))

    def test_the_job_and_the_scheduler_are_not_stopped(self):
        job = lambda before=None, method=guards.JOB: Doc('Scheduled Job Type', before=before, name='j', method=method, stopped=1)
        for event in ('validate', 'before_rename', 'on_trash'):
            self.refused(guards.scheduled_job, job(), event)
            self.allowed(guards.scheduled_job, job(method='x.y'), event)
        self.refused(guards.scheduled_job, job({'method': guards.JOB}, 'x.y'))
        settings = lambda now, before: Doc('System Settings', before={'enable_scheduler': before}, enable_scheduler=now)
        self.refused(guards.scheduler_stays_on, settings(0, 1))
        tools = lambda now, before: Doc('System Settings', before=None if before is None else {'enable_mcp': before}, enable_mcp=now)
        default = Doc('Property Setter', doc_type='System Settings', field_name='enable_mcp', property='default', value='1')
        for each in (tools(1, 0), tools(1, None), default):
            self.mails.clear()
            fake.cache.data.clear()
            self.assertEqual(self.request(A, call=lambda: guards.tools_stay_out(each, 'validate')), 'server_only')
            self.assertEqual((self.lines()[-1]['kind'], self.lines()[-1]['call'], self.mails), ('refused', 'tools', []))
        for each in (tools(0, 1), tools(1, 1), tools(0, 0), Doc('Property Setter', doc_type='System Settings', field_name='enable_mcp', property='hidden', value='1')):
            self.allowed(guards.tools_stay_out, each)
        self.assertIn(guards.__name__ + '.tools_stay_out', hooks.doc_events['System Settings']['validate'])
        self.assertIn(guards.__name__ + '.tools_stay_out', hooks.doc_events['Property Setter']['validate'])
        for now, before in ((1, 1), (1, 0), (0, 0)):
            self.allowed(guards.scheduler_stays_on, settings(now, before))
        self.assertEqual(guards.JOB, hooks.scheduler_events['cron']['*/10 * * * *'][0])

    def test_the_days_of_a_log(self):
        settings = lambda days, before=None: Doc('Log Settings', before=before, logs_to_clear=[
            Row(ref_doctype='Activity Log', days=days), Row(ref_doctype='Error Log', days=14)])
        fresh = settings(90)
        self.allowed(guards.log_settings, fresh)
        self.assertEqual([r.days for r in fresh['logs_to_clear']], [180, 14], "Frappe's own 90 days are lifted; faults keep theirs")
        self.refused(guards.log_settings, settings(30, fresh))
        self.refused(guards.log_settings, settings('', fresh))
        self.allowed(guards.log_settings, settings(400, fresh))
        self.allowed(guards.log_settings, settings(200, settings(400)))

    def test_rows_of_record_types_that_are_gone_do_not_end_an_update(self):
        rows = [Row(ref_doctype='Old Message Log', days=30), Row(ref_doctype='Activity Log', days=90), Row(ref_doctype='Old Call Log', days=30),
                Row(ref_doctype='Error Log', days=14), Row(ref_doctype=None, days=30)]
        self.logs_kept['logs_to_clear'] = list(rows)
        logged = []
        with self.on_server(), mock.patch.object(fake.db, 'exists', lambda doctype, name: name not in LogSettings.GONE), \
                mock.patch.object(fake, 'log_error', lambda title=None, message=None: logged.append(message)):
            service._least_days()
            self.assertEqual(self.logs_kept['logs_to_clear'], [rows[1], rows[3]])
            self.assertEqual([row.days for row in self.logs_kept['logs_to_clear']], [180, 14], 'ours is lifted, the other stays')
            service._least_days()
        self.assertEqual(logged, ['Old Message Log, Old Call Log, (empty)'], 'one line, once')

    def test_a_list_that_cannot_be_kept_long_enough_stops_the_update(self):
        with self.on_server(), mock.patch.object(self.logs_kept.__class__, 'save', side_effect=fake.ValidationError):
            with self.assertRaises(fake.ValidationError):
                service.setup()

    def test_every_guard_is_registered_and_exists(self):
        for log in rules.LOGS - {'Log Settings'}:
            self.assertEqual(set(hooks.doc_events[log]), {'validate', 'before_rename', 'on_trash'}, log)
        paths = [p for events in hooks.doc_events.values() for found in events.values() for p in ([found] if isinstance(found, str) else found)]
        paths += hooks.after_request + hooks.before_job + hooks.after_job + hooks.after_migrate + hooks.scheduler_events['cron']['*/10 * * * *']
        for path in paths:
            module, name = path.rsplit('.', 1)
            self.assertTrue(callable(getattr(importlib.import_module(module), name)), path)
        root = (ROOT / 'erpnext_drive_integrations/hooks.py').read_text(encoding='utf-8')
        self.assertIn('after_request.insert(0, _record + "after_request")\nauth_hooks.append(_record + "before_request")', root)
        self.assertLess(root.index('for _feature in ('), root.index('_record ='))
        for asked in ('select * from `tabAdmin Record Line`', 'SELECT 1 FROM "tabAdmin  Record State"'):
            self.assertTrue(owner_rules.SIGN_IN_TABLES.search(asked), 'not through the console, Insights or a report')

    def test_no_role_has_a_right_on_the_record(self):
        for name in ('admin_record_line', 'admin_record_state'):
            stored = json.loads((ROOT / f'erpnext_drive_integrations/admin_record/doctype/{name}/{name}.json').read_text(encoding='utf-8'))
            self.assertEqual(stored['permissions'], [])


class TheReport(Site):
    def owner(self, call, *args, **kwargs):
        self.act(OWNER)
        with mock.patch.object(access, 'is_owner', return_value=True):
            return call(*args, **kwargs)

    def test_nobody_but_the_owner(self):
        for user in (PERSON, A):
            self.assertEqual(self.request(user, 'GET', '/api/method/erpnext_drive_integrations.admin_record.api.report', call=api.report), 'owner_only')
        self.assertEqual([(a['user'], a['kind'], a['what']) for a in self.lines()], [(A, 'refused', 'owner')])
        self.assertEqual(self.mails, [])
        self.assertEqual(self.request(A, call=lambda: api.switch(0)), 'owner_only')
        self.assertEqual(self.mails[0][1], 'Anna tried to change the records about administrators on Wednesday at 10:00. It was refused.')

    def test_off_until_the_owner_turns_it_on_and_the_first_one_on_monday(self):
        self.assertEqual(self.owner(api.report)['text'], rules.TEXTS['off'])
        for _ in range(5):   # to Monday, still off
            self.later(days=1)
            self.tick()
        self.assertEqual(self.mails, [])
        self.later(days=1)
        self.owner(api.switch, '1')
        self.assertEqual([m[1] for m in self.mails], ['The weekly report was turned on.'])
        self.mails.clear()
        found = self.owner(api.report)
        self.assertEqual((found['on'], found['text'], found['pages']), (True, rules.TEXTS['on_now'], []))
        self.request(A, form={'doctype': 'Item', 'name': 'I1'})
        self.tick()
        self.assertEqual(self.mails, [])
        for _ in range(6):
            self.later(days=1)
            self.tick()
        (_, subject, body), = self.mails
        self.assertEqual(subject, rules.TEXTS['monday'])
        self.assertEqual(body.count('Check number'), 7)
        self.assertRegex(body, r'Record of 29 December: \d+ actions\. Check number [0-9a-f]{12}\.')
        self.assertNotIn('Anna', body)
        found = self.owner(api.report)
        self.assertEqual((found['text'], found['week'], len(found['weeks'])), (None, '2026-12-28', 11))
        anna = next(p for p in found['pages'] if p['title'].startswith('Anna'))
        self.assertEqual(anna, {'title': 'Anna, 28 December to 3 January', 'nothing': None, 'too_little': rules.TEXTS['too_little'],
                                'parts': [{'heading': 'Normal', 'lines': ['1 record changed.']}]})
        bina = next(p for p in found['pages'] if p['title'].startswith('Bina'))
        self.assertEqual(bina['nothing'], 'Nothing was recorded for Bina this week.')

    def test_what_was_done_as_somebody_else_is_the_doers(self):
        with mock.patch.object(service, '_behind', return_value=A):
            self.request(PERSON)
        with mock.patch.object(service, 'report_on', return_value=True):
            self.later(days=7)
            pages = {p['title'].split(',')[0]: p for p in self.owner(api.report)['pages'] if not p['title'].startswith('Who')}
        self.assertEqual(sorted(pages), ['Anna', 'Bina', 'Carl'], 'the administrators, and nobody else')
        self.assertEqual(pages['Anna']['parts'], [{'heading': 'Normal', 'lines': ['1 record changed.']}])

    def taken(self, *sources):
        """A run of the job while other parts answer these events (one that is an error fails); each says what it was asked."""
        asked = []

        def source(events):
            def answer(first, until):
                asked.append((first.isoformat(), until.isoformat()))
                if isinstance(events, Exception):
                    raise events
                return [each for each in events if first.timestamp() <= each[0] < until.timestamp()]
            return answer
        with self.parts(sources, source):
            self.tick()
        return asked

    def parts(self, sources, source=None):
        return mock.patch.multiple(fake, get_hooks=lambda name: [str(n) for n in range(len(sources))] if name == 'admin_record_told' else [],
                                   get_attr=lambda n: source(sources[int(n)]))

    def decided(self, sources, waits=False):
        """The page of what others decided."""
        with mock.patch.object(service, 'report_on', return_value=True), \
                mock.patch.object(service.sources, 'list_waits', return_value=waits), self.parts(sources):
            pages = self.owner(api.report)['pages']
        return {p['heading']: p['lines'] for page in pages if page['title'] == 'Who was let in, 21 to 27 December' for p in page['parts']}

    THURSDAY = int(datetime.datetime(2026, 12, 24, 10, 15, tzinfo=datetime.timezone.utc).timestamp())

    def test_what_the_hr_head_decided_says_whose_act_it_was(self):
        when = self.THURSDAY
        mailboxes = [[when + 60, 'line_mailbox_closed', {'by': 'Olga', 'role': 'owner', 'name': 'Meena', 'mailbox': 'accounts@x'}],
                     [when, 'line_mailbox_emergency', {'by': 'Anita', 'role': 'hr_head', 'name': 'Meena', 'mailbox': 'priya@x', 'whose': 'Priya',
                                                       'hours': 24, 'reason': 'a client\nwaits {by}'}],
                     [when + 120, 'line_mailbox_shared', {'by': 'Anita', 'name': 'Meena', 'mailbox': 'accounts@x', 'whose': '', 'hours': 24, 'reason': ''}]]
        others = [[when, 'notice_content_email', {'by': 'Ravi', 'name': 'Priya', 'value': 'p@x', 'others': 'Carl'}],
                  [when, 'line_pass', {'by': 'Ravi', 'role': 'administrator', 'name': 'Meena', 'until': when + 86400, 'reason': 'phone broken'}],
                  [when, 'line_installed_on_department_head', {'by': 'Ravi', 'role': 'administrator', 'name': 'Priya', 'department': 'Accounts'}]]
        self.tick()   # the record begins
        self.later(days=7)
        self.taken(mailboxes, others)
        self.assertEqual(self.decided((mailboxes, others), waits=True), {
            'Mailboxes': ['Thursday at 10:15: Anita (HR Head) let Meena read the mailbox of Priya, as an emergency, until Friday at 10:15. Reason: a client waits {by}',
                          'Thursday at 10:16: Olga (owner) closed the mailbox accounts@x for Meena.',
                          'Thursday at 10:17: Anita let Meena open the shared mailbox accounts@x.'],
            'Sign-in service': ['Thursday at 10:15: Ravi gave Priya the mail address p@x. Also used by: Carl.'],
            'Browser passes': ['Thursday at 10:15: Ravi (administrator) gave Meena a pass for normal browsers until Friday at 10:15. Reason: phone broken'],
            'Administrators and heads': ['Thursday at 10:15: Ravi (administrator) chose Priya as head of Accounts.',
                                         'You have not confirmed the list of heads and administrators yet. Open it on your phone.']})

    def test_the_list_that_is_not_confirmed_is_said_on_last_weeks_page(self):
        self.later(days=7)
        for waits, week, found in ((True, None, {'Administrators and heads': [rules.LIST_WAITS]}), (True, '2026-12-14', {}), (False, None, {})):
            with mock.patch.object(service, 'report_on', return_value=True), mock.patch.object(service.sources, 'list_waits', return_value=waits):
                pages = self.owner(api.report, week)['pages']
            self.assertEqual({p['heading']: p['lines'] for page in pages if page['title'].startswith('Who was let in') for p in page['parts']}, found, (waits, week))

    def test_what_others_decided_is_in_the_chain_once_and_on_no_administrators_page(self):
        line = [self.THURSDAY, 'line_mailbox_ended', {'name': 'Meena', 'mailbox': 'priya@x'}]
        self.tick()   # the record begins
        self.later(days=2)
        first, = self.taken([line])
        self.later(minutes=10)
        second, = self.taken([line])
        self.assertEqual((first, second), (('2026-12-23T00:00:00+00:00', '2026-12-25T09:50:00+00:00'), ('2026-12-24T09:50:00+00:00', '2026-12-25T10:00:00+00:00')), 'a day again')
        self.assertEqual([(a['kind'], a['code'], a['values']['name']) for a in self.lines() if a['kind'] == 'told' and a['code'] != 'line_late'], [('told', 'line_mailbox_ended', 'Meena')])
        self.assertEqual(service.verify(), [])
        self.assertNotIn('Meena', str(self.sqlite.execute(f'SELECT * FROM `tab{rules.LINE}`').fetchall()), 'sealed')
        self.assertTrue(any(service._open(each['sealed'])['kind'] == 'told' for each in service.lines_after(0)['lines']), 'the copy outside gets it')
        self.later(days=5)
        self.taken([])
        with mock.patch.object(service, 'report_on', return_value=True):
            self.assertEqual(sorted(p['title'].split(',')[0] for p in self.owner(api.report)['pages'] if not p['title'].startswith('Who')), ['Anna', 'Bina', 'Carl'], 'the administrators')

    def test_a_mailbox_line_leaves_its_own_place_only_after_this_record_took_it(self):
        from erpnext_drive_integrations.custom_hr import mailbox_access
        lines = [[self.THURSDAY, 'line_mailbox_ended', {'name': 'Meena', 'mailbox': 'priya@x'}]]
        self.tick()   # the record begins
        self.later(days=2)
        with mock.patch.object(mailbox_access, 'KEEP_SECONDS', -10 ** 10):   # old enough, whatever this computer's clock says
            self.assertEqual(mailbox_access.still_needed(lines, '0'), lines)
            self.taken(lines)
            self.assertEqual(mailbox_access.still_needed(lines, '0'), [])
            self.assertEqual(mailbox_access.still_needed(lines, 'another'), lines)

    def test_a_part_that_cannot_be_read_is_said_asked_again_and_the_rest_stands(self):
        line = [self.THURSDAY, 'line_mailbox_ended', {'name': 'Meena', 'mailbox': 'priya@x'}]
        there, lost = {'Mailboxes': ['Thursday at 10:15: Meena can no longer open the mailbox priya@x. It ended by itself.']}, {'Not complete': [rules.SAID_LOST]}
        self.tick()   # the record begins
        self.later(days=7)
        self.taken(ValueError('x'), [line])
        self.assertEqual(self.decided((0, 0)), {**there, **lost})
        self.later(minutes=10)
        self.taken([[self.THURSDAY, 'line_nobody_knows', {}]], [line])
        self.assertEqual(self.decided((0, 0)), {**there, **lost}, 'an event without a sentence')

    def told_lines(self):
        return [a['code'] for a in self.lines() if a['kind'] == 'told' and a['code'] != 'line_late']

    def test_one_bad_event_blocks_no_other(self):
        self.tick()
        self.later(days=2)
        good = [self.THURSDAY, 'line_mailbox_ended', {'name': 'Meena', 'mailbox': 'priya@x'}]
        class Bad(list):
            def __init__(self, *row):
                super().__init__(row)
        source = [good, [self.THURSDAY, 'line_pass', None], [self.THURSDAY, 'line_pass', {'x': object}], [self.THURSDAY, 7, {}], [self.THURSDAY]]
        for _ in range(3):
            self.taken(source)
            self.later(minutes=10)
        self.assertEqual(sorted(self.told_lines()), ['line_damaged'] * 4 + ['line_mailbox_ended'], 'each once')
        self.later(days=5)
        self.taken([good])
        page = self.decided((0,))
        self.assertEqual((page['Mailboxes'], page['Not complete'][-1]), (['Thursday at 10:15: Meena can no longer open the mailbox priya@x. It ended by itself.'], rules.SAID_LOST))

    def test_an_event_stored_late_or_while_the_clock_was_wrong_is_taken_once(self):
        event = lambda hours, name: [self.THURSDAY + 3600 * hours, 'line_mailbox_ended', {'name': name, 'mailbox': 'p@x'}]
        names = lambda: [a['values']['name'] for a in self.lines() if a['kind'] == 'told' and a['code'] != 'line_late']
        self.tick()
        self.later(days=1, hours=8)          # Thursday 18:00
        self.taken([event(1, 'one')])
        self.taken([event(1, 'one'), event(2, 'late'), event(2, 'late')])
        self.assertEqual(names(), ['one', 'late', 'late'], 'two that are the same are two')
        self.later(hours=20)                 # the clock jumps ahead and comes back
        self.taken([event(1, 'one')])
        self.later(hours=-19)
        self.taken([event(1, 'one'), event(7.9, 'after')])
        self.assertEqual(names(), ['one', 'late', 'late', 'after'])
        self.assertEqual(service.verify(), [])

    def test_a_part_whose_own_record_is_broken_is_asked_again_and_said_once(self):
        event = [self.THURSDAY, 'line_mailbox_ended', {'name': 'M', 'mailbox': 'p@x'}]
        self.tick()
        self.later(days=2)
        self.taken([event])
        stood = service._state()['taken']
        broken = lambda: [event, [int(datetime.datetime.fromisoformat(asked).timestamp()), 'line_broken', {}]]
        for _ in range(3):
            self.later(minutes=10)
            asked = '2026-12-24T09:50:00+00:00'
            self.taken(broken())
        self.assertEqual(service._state()['taken'], stood, 'not moved on')
        self.assertEqual(self.told_lines(), ['line_mailbox_ended', 'line_broken'], 'said once')
        self.later(minutes=10)
        self.taken([event])
        self.assertGreater(service._state()['taken']['0'], stood['0'])
        self.assertEqual(service._state()['broken'], [])

    def test_changes_that_fell_out_of_the_log_are_said(self):
        from erpnext_drive_integrations.custom_hr import installed
        with self.on_server(), ownership.change() as state:
            for _ in range(201):
                installed._log(installed._book(state), 'on', installed.HEAD, PERSON, A, 'Accounts')
        codes = lambda first: {row[1] for row in service.sources.installed_changes(first, at(9))}
        with mock.patch.object(installed, 'KEPT', 0, create=True):
            self.assertEqual(codes(at(0)), {'line_installed_on_department_head'}, 'a log that is kept by age loses none')
        patch = mock.patch.object(installed, 'KEPT', 200, create=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.assertEqual(codes(at(0)), {'line_installed_on_department_head', 'line_lost'})
        lost = [[row for row in service.sources.installed_changes(at(day), at(9)) if row[1] == 'line_lost'] for day in (0, 1)]
        self.assertEqual(lost[0], lost[1], 'the same on every run, so it is written once')
        self.assertEqual(len(lost[0]), 1)
        self.assertNotIn('line_lost', rules.SAID)
        self.assertEqual(codes(at(2, 23)), set(), 'nothing of these days is gone')

    def test_passes_and_installed_people_as_their_parts_keep_them(self):
        from erpnext_drive_integrations import portal
        from erpnext_drive_integrations.admin_record import sources
        when = datetime.datetime.fromtimestamp(self.THURSDAY, datetime.timezone.utc)
        rows = [{'user': PERSON, 'given_by': by, 'reason': 'r', 'given': self.THURSDAY, 'until': self.THURSDAY + 9} for by in (A, 'Administrator')]
        changes = [{'act': 'on', 'role': 'hr_head', 'user': PERSON, 'department': None, 'by': by, 'at': when.isoformat()} for by in (OWNER, A, 'Administrator')]
        installed = types.SimpleNamespace(KEPT=200, changes=lambda *_: changes, waiting=lambda: when.isoformat())
        block = types.SimpleNamespace(passes_between=lambda first, until: rows)
        with mock.patch.object(portal, 'browser_block', block, create=True), mock.patch.object(sources, '_installed', return_value=installed), \
                mock.patch.dict(sys.modules, {'erpnext_drive_integrations.portal.browser_block': block}):
            passes, people, waits = sources.passes(when, when), sources.installed_changes(when, when), sources.list_waits()
        self.assertEqual([(at, code, v['by'], v['role'], v['until']) for at, code, v, _ in passes],
                         [(self.THURSDAY, 'line_pass', by, role, self.THURSDAY + 9) for by, role in (('Anna', 'administrator'), (None, 'server'))])
        self.assertEqual([(at, code, v['role']) for at, code, v, _ in people],
                         [(self.THURSDAY, 'line_installed_on_hr_head', role) for role in ('owner', 'administrator', 'server')])
        self.assertIs(waits, True)
        self.assertEqual(rules.doer(passes[1][2]), 'Somebody (on the server)')

    def test_the_parts_have_what_the_report_asks_them_for(self):
        from erpnext_drive_integrations.custom_hr import installed
        from erpnext_drive_integrations.portal import browser_block
        self.assertTrue(callable(browser_block.passes_between))
        first, until = at(0), at(9)
        self.assertEqual(service.sources.installed_changes(first, until), [])
        with self.on_server(), ownership.change() as state:
            installed._log(installed._book(state), 'on', installed.HEAD, PERSON, A, 'Accounts')
        (_, code, values, _), = service.sources.installed_changes(first, until)
        self.assertEqual((code, values['by'], values['role'], values['department']), ('line_installed_on_department_head', 'Anna', 'administrator', 'Accounts'))
        with mock.patch.object(ownership, 'read', return_value=ownership.UNREADABLE), self.assertRaises(ValueError):
            service.sources.installed_changes(first, until)

    def test_a_page_that_fails_takes_no_other_away(self):
        self.request(A)
        self.later(days=7)
        real = rules.page
        broken = lambda acts, *more: 1 / 0 if any(a['user'] == A for a in acts) else real(acts, *more)
        with mock.patch.object(rules, 'page', broken), mock.patch.object(service, 'report_on', return_value=True), \
                mock.patch.object(service, 'told', side_effect=ValueError):
            pages = {p['title'].split(',')[0]: p for p in self.owner(api.report)['pages']}
        self.assertEqual((pages['Anna']['nothing'], pages['Bina']['nothing']), (rules.TEXTS['failed'], 'Nothing was recorded for Bina this week.'))
        self.assertEqual(pages['Who was let in']['parts'], [{'heading': 'Not complete', 'lines': [rules.SAID_LOST]}])

    def test_a_long_time_ends_on_a_day_and_a_short_one_at_an_hour(self):
        said = lambda code, hours: rules.said([(at(3), code, {'by': 'Anita', 'role': 'hr_head', 'name': 'Meena', 'mailbox': 'p@x', 'whose': 'Priya', 'hours': hours})])[0]['lines'][0]
        self.assertTrue(said('line_mailbox_left', 90 * 24).endswith('who has left, until 24 March.'))
        self.assertTrue(said('line_mailbox_emergency', 24).endswith('until Friday at 10:00.'))

    def test_a_damaged_event_takes_no_other_away(self):
        self.assertEqual(rules.said([(at(4), 'line_mailbox_ended', {'name': 'Meena', 'mailbox': 'p@x', 'whose': 'Priya'})])[0]['lines'],
                         ['Friday at 10:00: Meena can no longer open the mailbox of Priya. It ended by itself.'])
        parts = rules.said([(at(3), 'line_pass', {'until': 'x'}), (at(3), 'line_mailbox_ended', {'name': 'M', 'mailbox': 'p@x'})])
        self.assertEqual([p['heading'] for p in parts], ['Mailboxes', 'Not complete'])

    def test_the_end_of_full_rights_says_how_much_was_changed(self):
        found = rules.said([(at(n), 'line_full_rights_ended', {'name': 'Anna', 'count': count}) for n, count in enumerate((4, 1, 0))])
        self.assertEqual(found, [{'heading': 'Sign-in service', 'lines': [
            "Monday at 10:00: Anna's full rights have ended. 4 changes were made.",
            "Tuesday at 10:00: Anna's full rights have ended. 1 change was made.",
            "Wednesday at 10:00: Anna's full rights have ended. Nothing was changed."]}])
        still = [(at(0), 'line_full_rights_ended', {'name': 'Anna', 'count': 4, 'links': 'Priya, Meena'})]
        self.assertNotIn('invitations', str(rules.said(still)), 'not agreed yet')
        with mock.patch.object(rules, 'LINKS_SHOWN', True):
            self.assertEqual(rules.said(still)[0]['lines'], ["Monday at 10:00: Anna's full rights have ended. 4 changes were made. Open invitations for: Priya, Meena."])
        self.assertEqual(rules.said([(at(0), 'line_full_rights_ended', {'name': 'Anna'})]), [{'heading': 'Not complete', 'lines': [rules.SAID_LOST]}])

    def test_every_event_kept_for_monday_has_a_sentence_and_the_app_loads_the_hook(self):
        from erpnext_drive_integrations import hooks as root
        from erpnext_drive_integrations.custom_hr import content_guard, owner_hooks
        from erpnext_drive_integrations.team_tasks import hooks as team_hooks
        self.assertEqual(sorted(root.admin_record_told), sorted(hooks.admin_record_told + owner_hooks.admin_record_told + team_hooks.admin_record_told + ['erpnext_drive_integrations.outside_access.service.report_lines']))
        for path in hooks.admin_record_told:
            self.assertTrue(callable(getattr(service.sources, path.rpartition('.')[2])))
        folder = ROOT / 'erpnext_drive_integrations/custom_hr'
        source = ''.join((folder / name).read_text(encoding='utf-8') for name in ('mailbox_access.py', 'mailbox_left.py', 'mailbox_message.py', 'content_guard.py'))
        codes = set(re.findall(r"'(line_mailbox_[a-z]+)'", source)) | {'line_mailbox_' + kind for kind in ('shared', 'left', 'emergency')}
        codes |= {'notice_content_' + kind for kind in set(content_guard.FIRST) - set(content_guard.AT_ONCE) - {'administrators'}}
        codes |= {'line_pass', 'line_late', 'line_full_rights_ended'} | {f'line_installed_{act}_{role}' for act in ('on', 'off') for role in ('administrator', 'hr_head', 'department_head')}
        codes |= {f'line_area_{act}_{kind}' for act in ('in', 'off', 'no', 'over', 'own', 'not') for kind in ('department', 'project', 'group')}
        codes |= {'line_area_' + one for one in ('switch_on', 'switch_off', 'own_manager', 'not_manager', 'own_level', 'not_level', 'room', 'changed', 'changed_more', 'afresh')}   # team_tasks/areas.py
        codes |= {'line_outside_in', 'line_outside_out'}   # outside_access/service.py
        self.assertEqual(codes, set(rules.SAID))

    def test_the_sentences_of_departments_projects_and_groups_are_drawn_as_agreed(self):
        """Agreed by the owner on 27 December 2026."""
        head, manager, hr = {'by': 'Priya', 'department': 'Accounts'}, {'by': 'Ravi', 'project': 'A'}, {'by': 'Priya', 'role': 'hr_head', 'group': 'Management'}
        owner, name = {'by': 'Ravi', 'role': 'owner'}, {'name': 'Anil'}
        asked = {
            'in_department': (head, 'Priya (head of Accounts) let Anil into Accounts.'),
            'off_department': (head, 'Priya (head of Accounts) took Anil out of Accounts.'),
            'no_department': (head, 'Priya (head of Accounts) did not let Anil into Accounts.'),
            'over_department': (head, 'Anil can no longer see Accounts. It ended by itself.'),
            'own_department': (head, 'Priya (head of Accounts) confirmed Anil in Accounts.'),
            'not_department': (head, 'Priya (head of Accounts) did not confirm Anil in Accounts.'),
            'in_project': (manager, 'Ravi (project manager of project A) let Anil into project A.'),
            'off_project': (manager, 'Ravi (project manager of project A) took Anil out of project A.'),
            'no_project': (manager, 'Ravi (project manager of project A) did not let Anil into project A.'),
            'over_project': (manager, 'Anil can no longer see project A. It ended by itself.'),
            'own_project': (manager, 'Ravi (project manager of project A) confirmed Anil in project A.'),
            'not_project': (manager, 'Ravi (project manager of project A) did not confirm Anil in project A.'),
            'in_group': (hr, 'Priya (HR Head) let Anil into Management.'),
            'off_group': (hr, 'Priya (HR Head) took Anil out of Management.'),
            'no_group': (hr, 'Priya (HR Head) did not let Anil into Management.'),
            'over_group': (hr, 'Anil can no longer see Management. It ended by itself.'),
            'own_group': (hr, 'Priya (HR Head) confirmed Anil at the site Management.'),
            'not_group': (hr, 'Priya (HR Head) did not confirm Anil at the site Management.'),
            'own_manager': (dict(owner, manager='A'), 'Ravi (owner) confirmed Anil as project manager of project A.'),
            'not_manager': (dict(owner, manager='A'), 'Ravi (owner) did not confirm Anil as project manager of project A.'),
            'own_level': (dict(owner, level='Site supervisor or engineer'), 'Ravi (owner) confirmed Anil as Site supervisor or engineer.'),
            'not_level': (dict(owner, level='Site supervisor or engineer'), 'Ravi (owner) did not confirm Anil as Site supervisor or engineer.'),
            'switch_on': (owner, 'Ravi (owner) switched on that only the top person of a department or project lets people in.'),
            'switch_off': (owner, 'Ravi (owner) switched off that only the top person of a department or project lets people in.'),
            'room': (hr, 'Priya (HR Head) confirmed what the chat room Management belongs to.'),
            'changed': ({'by': 'Ravi', 'role': 'administrator', 'part': 'department', 'before': 'Stores', 'after': 'Accounts'},
                        'Ravi (administrator) changed the department of Anil: Stores to Accounts.'),
            'changed_more': ({'by': 'Ravi', 'role': 'administrator', 'count': 12}, 'Ravi (administrator) changed 12 more of them on that day.'),
            'afresh': ({}, 'The list of who was let in was lost and begun afresh on the server.')}
        self.assertEqual({'line_area_' + code for code in asked}, {code for code in rules.SAID if code.startswith('line_area_')})
        at = datetime.datetime(2026, 12, 24, 10, 15, tzinfo=datetime.timezone.utc)
        for code, (values, sentence) in asked.items():
            self.assertEqual(rules.said([(at, 'line_area_' + code, dict(name, **values))]),
                             [{'heading': 'Administrators and heads', 'lines': ['Thursday at 10:15: ' + sentence]}], code)

    def test_a_week_that_is_no_week(self):
        with mock.patch.object(service, 'report_on', return_value=True):
            for asked in ('x', '9999-01-01', '2026-12-16'):
                self.assertIn(self.owner(api.report, asked)['week'], ('2026-12-14',), asked)

    def test_the_agreed_texts(self):
        self.assertEqual(rules.TEXTS, {
            'off': 'The weekly report is off. Tell the administrators in writing first, then turn it on.',
            'ask_on': 'Were all administrators told in writing that their actions are recorded?',
            'on_now': 'The weekly report is on. The first one comes on Monday.',
            'nothing': 'Nothing was recorded for {name} this week.',
            'too_little': 'There is too little to compare with yet.',
            'failed': 'The report could not be opened. Try again.',
            'monday': 'The weekly report on the administrators is ready. Open it in the Desk.',
            'numbers': 'Record of {day}: {count} actions. Check number {number}.',
            'tamper': '{name} tried to change the records about administrators on {moment}. It was refused.',
            'missing': 'The record of {day} is missing. Call the person who runs the server.',
            'changed': 'The records about administrators were changed. Call the person who runs the server.',
            'lost': 'Something administrators did could not be recorded. Call the person who runs the server.',   # proposed on 27 December
        'many_lines': '{name} did {n} things on {day}, far more than usual. Please ask why.',
            'turned_on': 'The weekly report was turned on.', 'turned_off': 'The weekly report was turned off.'})


class TheCopyOutside(Site):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.sent = Path(folder.name), []
        (self.folder / 'config').write_text(json.dumps({'folder': folder.name, 'alert': {}}))

    def get(self, config, after):
        self.act('Guest')
        fake.local.request = types.SimpleNamespace(method='GET', path='/x', headers={})
        with mock.patch.dict(fake.conf, {'admin_record_copy': {'token_sha256': api.hashlib.sha256(b'token').hexdigest()}}), \
                mock.patch.object(fake, 'get_request_header', create=True, return_value='token'):
            return json.loads(json.dumps(api.copy(str(after))))

    def run_copy(self, get=None):
        with mock.patch('builtins.print'):
            return admin_record_copy.main([str(self.folder / 'config')], get or self.get, lambda _, subject, body: self.sent.append(subject),
                                          gates.NOW[0].replace(tzinfo=datetime.timezone.utc))

    def day(self, copy=True):
        self.request(A, form={'doctype': 'Item', 'name': 'I'})
        self.later(days=1)
        self.tick()
        if copy:
            self.assertEqual(self.run_copy(), 0)

    def test_the_token_is_needed(self):
        for known, sent in ((None, 'token'), ({'token_sha256': 'x'}, 'token'), ({'token_sha256': api.hashlib.sha256(b'token').hexdigest()}, 'other'),
                            ({'token_sha256': api.hashlib.sha256(b'').hexdigest()[:63]}, None)):
            with mock.patch.dict(fake.conf, {'admin_record_copy': known}), \
                    mock.patch.object(fake, 'get_request_header', create=True, return_value=sent), self.assertRaises(fake.PermissionError):
                api.copy()

    def test_all_lines_arrive_sealed_and_nothing_is_told(self):
        for _ in range(3):
            self.day()
        held = [json.loads(line) for f in self.folder.glob('*.jsonl') for line in f.read_text().splitlines() if line]
        self.assertEqual([h['seq'] for h in held], list(range(1, 7)))
        self.assertNotIn(A, str(held))
        self.assertEqual(self.sent, [])

    def test_a_missing_day_is_told_though_the_erp_is_silent(self):
        self.day()
        self.later(days=1, hours=3)

        def silent(config, after):
            raise OSError
        for _ in range(3):
            self.run_copy(silent)
        self.assertEqual(self.sent, ['The record of 24 December is missing. Call the person who runs the server.'])

    def test_the_scheduler_of_the_erp_stands_still(self):
        self.day()
        self.later(days=1, hours=3)
        self.request(A)
        self.run_copy()
        self.assertEqual(self.sent, ['The record of 24 December is missing. Call the person who runs the server.'])

    def test_old_lines_changed_lost_or_fewer(self):
        for damage in (f"UPDATE `tab{rules.LINE}` SET sealed='x' WHERE seq=2", f'DELETE FROM `tab{rules.LINE}` WHERE seq=2'):
            with self.subTest(damage):
                self.sent.clear()
                self.day()
                self.change(damage)
                self.run_copy()
                self.run_copy()
                self.assertEqual(self.sent, [admin_record_copy.CHANGED])
                break
        self.sent.clear()
        self.later(hours=1)
        answer = self.get({}, 0)
        self.run_copy(lambda config, after: dict(answer, last=1, lines=[]))
        self.assertEqual(self.sent, [admin_record_copy.CHANGED])

    def test_every_break_is_told_and_a_long_record_is_compared_at_once(self):
        for _ in range(4):
            self.day()
        self.assertEqual(self.sent, [])
        asked = []
        with mock.patch.object(service.lines_after, '__defaults__', (2,)):
            self.run_copy(lambda config, after: asked.append(after) or self.get(config, after))
            self.assertEqual(asked, [7, 8, 0, 2, 4, 6], 'every held line in one run')
            self.change(f"UPDATE `tab{rules.LINE}` SET sealed='x' WHERE seq IN (2, 3, 6)")
            self.run_copy()
            told = json.loads((self.folder / 'state.json').read_text())['told']
            self.assertEqual(told, ['changed:2:3', 'changed:6:6'])
            self.run_copy()
            self.assertEqual(self.sent, [admin_record_copy.CHANGED])
            self.change(f"UPDATE `tab{rules.LINE}` SET sealed='x' WHERE seq=5")
            self.run_copy()
            self.assertEqual(len(self.sent), 2, 'a new one after the first was told')

    def test_after_a_restore_the_copy_starts_again_and_keeps_what_it_had(self):
        for _ in range(3):
            self.day()
        with mock.patch.object(service, '_copy', return_value=None):
            self.change(f'DELETE FROM `tab{rules.LINE}` WHERE seq>2')
            self.change(f'DELETE FROM `tab{rules.STATE}`')
            self.request(A)
        with mock.patch.object(service, '_copy', return_value=None):
            self.run_copy()
            self.assertEqual(self.sent, [admin_record_copy.CHANGED])
            self.run_copy()
            self.assertEqual(len(self.sent), 1)
        kept, = self.folder.glob('before-*')
        self.assertEqual(sum(1 for f in kept.iterdir() for line in f.read_text().splitlines() if line), 6)
        held = [json.loads(line)['seq'] for f in self.folder.glob('*.jsonl') for line in f.read_text().splitlines() if line]
        self.assertEqual(held, [1, 2, 3])

    def test_a_mail_that_failed_is_sent_at_the_next_run(self):
        self.day()
        self.later(days=1, hours=3)
        with mock.patch('builtins.print') as said:
            def broken(*_):
                raise OSError('mail.internal')
            self.assertEqual(admin_record_copy.main([str(self.folder / 'config')], self.get, broken,
                                                    gates.NOW[0].replace(tzinfo=datetime.timezone.utc)), 1)
            self.assertNotIn('mail.internal', str(said.call_args))
        self.run_copy()
        self.assertEqual(len(self.sent), 1)

    def test_old_files_go_after_the_days_kept(self):
        (self.folder / '2025-01.jsonl').write_text('')
        self.day()
        self.assertFalse((self.folder / '2025-01.jsonl').exists())

    def test_the_sentences_are_the_same_ones(self):
        self.assertEqual((admin_record_copy.MISSING, admin_record_copy.CHANGED), (rules.TEXTS['missing'], rules.TEXTS['changed']))
        self.assertEqual(admin_record_copy.LEAST_DAYS, rules.LEAST_DAYS)


# A page's elements, as much of them as admin_report.html uses.
DOM = """
class El { constructor(t) { this.tag = t; this.kids = []; this.on = null; this._t = ''; }
  set textContent(t) { this._t = t; } get text() { return this._t + this.kids.map(k => k.text).join(' | '); }
  append(...k) { this.kids.push(...k); } replaceChildren(...k) { this.kids = k; } addEventListener(_, f) { this.on = f; }
  all() { return [this, ...this.kids.flatMap(k => k.all())]; } }
const root = new El('main');
globalThis.document = {getElementById: () => root, createElement: t => new El(t)};
const answers = JSON.parse(process.argv[2]), said = [];
globalThis.fetch = async (url, o) => { const a = answers.shift(); said.push(url.split('api.')[1] + (o.body || '')); if (a === null) throw new Error('down'); return {ok: a.ok, json: async () => a.body}; };
const rest = async () => { for (let i = 0; i < 20; i++) await null; said.push(root.text); };
"""


@unittest.skipUnless(shutil.which('node'), 'needs Node.js')
class ThePage(unittest.TestCase):
    def play(self, answers, presses=()):
        page = (ROOT / 'erpnext_drive_integrations/www/admin_report.html').read_text(encoding='utf-8')
        script = page.split('<script>')[1].split('</script>')[0].replace('{{ csrf_token | tojson }}', '"t"') \
            .replace('{{ failed | tojson }}', json.dumps(rules.TEXTS['failed']))
        steps = ''.join(f'root.all().find(e => e.on && e._t === {json.dumps(p)}).on(); await rest();\n' for p in presses)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'page.js'
            path.write_text(DOM + script + '\n(async () => { await rest();\n' + steps + 'console.log(JSON.stringify(said)); })();', encoding='utf-8')
            done = subprocess.run(['node', str(path), json.dumps(answers)], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_off_turn_on_and_back(self):
        off = {'ok': True, 'body': {'message': {'on': False, 'text': rules.TEXTS['off'], 'ask': rules.TEXTS['ask_on']}}}
        on = {'ok': True, 'body': {'message': {'on': True, 'text': rules.TEXTS['on_now'], 'week': 'w', 'weeks': [{'week': 'x', 'title': 'y'}], 'pages': []}}}
        first, asked, back, _, sent, again, now = self.play([off, {'ok': True, 'body': {}}, on], ['Turn on', 'Go back', 'Turn on', 'Yes, turn on'])[1:]
        self.assertEqual(first, rules.TEXTS['off'] + ' | Turn on')
        self.assertEqual(asked, rules.TEXTS['ask_on'] + ' | Yes, turn on | Go back')
        self.assertEqual((back, sent, again), (first, 'switch{"on":1}', 'report'))
        self.assertEqual(now, rules.TEXTS['on_now'] + ' |  | Turn off')

    def test_a_week_an_earlier_one_and_a_failure(self):
        week = {'ok': True, 'body': {'message': {'on': True, 'text': None, 'week': 'a', 'weeks': [{'week': '2026-12-14', 'title': '14 to 20 December'}], 'pages': [
            {'title': 'MD, 21 to 27 December', 'nothing': None, 'too_little': 'Too little.', 'parts': [{'heading': 'Normal', 'lines': ['<b>1 approval.</b>']}]}]}}}
        shown, asked, failed = self.play([week, None], ['14 to 20 December'])[1:]
        self.assertEqual(shown, 'MD, 21 to 27 December | Normal | <b>1 approval.</b> | Too little. | Earlier weeks | 14 to 20 December | Turn off')
        self.assertEqual((asked, failed), ('report?week=2026-12-14', rules.TEXTS['failed'] + ' | Try again'))

    def test_somebody_else_reads_the_refusal(self):
        text = owner_rules.text('owner_only')
        refusal = {'ok': False, 'body': {'code': 'owner_only', '_server_messages': json.dumps([json.dumps({'message': text})])}}
        self.assertEqual(self.play([refusal])[1:], [text])


if __name__ == '__main__':
    unittest.main()
