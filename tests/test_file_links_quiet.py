"""What a failing call about files leaves in the Error Log (P182; `file_links/quiet.py`). The stored rows on a real site are looked at by
tools/new_site/mail_links.py; here: every call has it, no other way into the log is used, and what the helper keeps and drops."""
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_file_links as links  # noqa: E402,F401 - puts the small Frappe in place

from erpnext_drive_integrations.custom_hr import request_log  # noqa: E402
from erpnext_drive_integrations.file_links import quiet  # noqa: E402

HERE = ROOT / 'erpnext_drive_integrations/file_links'
fake = links.fake
# Takes over at the join with the mail server's branch: `mail_calls.log` writes a fixed text and the error's type.


class Quiet(unittest.TestCase):
    def setUp(self):
        self.rows, self.form = [], {'cmd': 'the.call', 'token': 'a-secret', 'to': 'anna@customer.example'}
        self.environ = {'HTTP_REFERER': 'https://erp.example.com/received-file?id=a-secret'}
        for patch in (mock.patch.object(fake.local, 'form_dict', self.form, create=True),
                      mock.patch.object(fake.local, 'request', types.SimpleNamespace(environ=self.environ), create=True),
                      mock.patch.object(fake, 'log_error', lambda title=None, message=None, **more: self.rows.append((title, message, dict(self.form))), create=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_every_call_and_every_log_line_goes_through_it(self):
        for path in HERE.glob('*.py'):
            text = path.read_text(encoding='utf-8')
            calls = re.findall(r'^@frappe\.whitelist\(.*\n(.*)$', text, re.M)
            self.assertEqual([c for c in calls if not c.startswith('@quiet.call')], [], path.name)
            if path.name != 'quiet.py':
                self.assertNotIn('log_error(', text, path.name)

    def test_the_values_go_before_the_call_begins_and_the_error_says_where_not_what(self):
        @quiet.call
        def broken(token=None, to=None):
            self.assertEqual(self.form, {'cmd': 'the.call'})
            raise RuntimeError(f'{token} for {to}')
        with self.assertRaises(RuntimeError) as caught:
            broken(token='a-secret', to='anna@customer.example')
        self.assertTrue(caught.exception.skip_error_log, "Frappe's own row would hold every local variable")
        (title, message, form), = self.rows
        self.assertRegex(title, r'^File links: \w+\.broken failed$')
        self.assertRegex(message, r'^RuntimeError\n(?s:.*)test_file_links_quiet\.py:\d+ broken$')
        self.assertNotRegex(str(self.rows) + str(self.environ), 'a-secret|anna')

    def test_a_refusal_is_no_error_and_a_call_for_frappe_keeps_its_values(self):
        class Refused(Exception):
            http_status_code = 403

        @quiet.call(keep=True)
        def refused():
            self.assertEqual(self.form['token'], 'a-secret')
            raise Refused('no')
        with self.assertRaises(Refused):
            refused()
        self.assertEqual((self.rows, self.form), ([], {'cmd': 'the.call'}))

    def test_a_record_that_was_there_already_is_a_fault_and_the_caller_sends_it_again(self):
        @quiet.call
        def twice(name=None):
            raise fake.DuplicateEntryError('File Link', name, 'Duplicate entry')

        @quiet.call
        def running():
            request_log.in_progress()

        @quiet.call(keep=True)
        def of_frappe():
            raise fake.DuplicateEntryError('File', 'Secret plan.pdf')
        with self.assertRaises(fake.DuplicateEntryError) as caught:
            twice(name='Secret plan.pdf')
        self.assertEqual((str(caught.exception), fake.local.response['code']), (request_log.IN_PROGRESS, 'in_progress'))
        (title, message, _), = self.rows
        self.assertRegex(title, r'^File links: \w+\.twice failed$')
        self.assertRegex(message, r'^DuplicateEntryError\n')
        self.assertNotIn('Secret', str(self.rows))
        for refused in (running, of_frappe):
            with self.assertRaises(fake.DuplicateEntryError):
                refused()
        self.assertEqual(len(self.rows), 1, 'neither our own "send it again" nor an answer of Frappe\'s own call is a fault')

    def test_a_call_that_never_began(self):
        shown = {'cmd': None, 'reference': 'a-secret', 'usr': 'x'}
        quiet.hide(shown, '/api/method/erpnext_drive_integrations.file_links.mail_files.sending None')
        self.assertEqual(shown, {'cmd': None, 'reference': '********', 'usr': '********'})
        other = {'cmd': 'frappe.ping', 'name': 'x'}
        quiet.hide(other, '/api/method/frappe.ping frappe.ping')
        self.assertEqual(other['name'], 'x')

    def test_what_drive_said_keeps_its_number_only(self):
        try:
            raise ValueError('Drive answered 507 for PUT /dav/spaces/x/Secret plan.pdf.')
        except ValueError as error:
            said = quiet.kind(error)
        self.assertTrue(said.startswith('ValueError 507\n'))
        self.assertNotIn('Secret', said)


if __name__ == '__main__':
    unittest.main()
