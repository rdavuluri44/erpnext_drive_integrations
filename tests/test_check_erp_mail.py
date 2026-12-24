"""P261 (15 December 2026): the after-release check that every ERP role reaches the outgoing mail server."""
import importlib.util
import json
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('check_erp_mail', ROOT / 'tools/check_erp_mail.py')
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def runner(answers):
    """A fake `docker exec`: answers[name] is the problem (None: reached), 'missing' or 'broken'."""
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        name = argv[2]
        answer = answers.get(name, 'missing')
        if answer == 'missing':
            return subprocess.CompletedProcess(argv, 1, '', 'Error response from daemon: No such container: ' + name)
        if answer == 'broken':
            return subprocess.CompletedProcess(argv, 1, 'Traceback ...', '')
        line = tool.MARK + json.dumps({'ok': answer is None, 'problem': answer})
        return subprocess.CompletedProcess(argv, 0, 'some warning\n' + line + '\n', '')
    return run, calls


class CheckErpMail(unittest.TestCase):
    def run_tool(self, argv, answers):
        run, calls = runner(answers)
        lines = []
        code = tool.main(argv, run=run, out=lines.append)
        return code, lines, calls

    def test_every_role_reaches_the_server(self):
        answers = {'%s-s1' % r: None for r in tool.DEFAULT_ROLES}
        code, lines, calls = self.run_tool(['--site', 'erp.internal', '--suffix', 's1'], answers)
        self.assertEqual(code, 0)
        self.assertEqual(lines[-1], 'SUMMARY 4 of 4 roles reach the outgoing mail server')
        self.assertEqual([c[2] for c in calls], ['backend-s1', 'queue-short-s1', 'queue-long-s1', 'scheduler-s1'])
        self.assertIn("frappe.init(site='erp.internal')", calls[0][-1])
        self.assertIn('release_checks.outgoing_mail()', calls[0][-1])

    def test_one_role_that_cannot_reach_it_fails_the_release_check(self):
        answers = {'backend-s1': None, 'queue-short-s1': 'The noreply SMTP service does not answer: ConnectionRefusedError'}
        code, lines, _ = self.run_tool(['--site', 's', '--suffix', 's1', '--roles', 'backend,queue-short'], answers)
        self.assertEqual(code, 1)
        self.assertIn('FAIL outgoing mail server not reached from queue-short-s1: The noreply SMTP service does not '
                      'answer: ConnectionRefusedError', lines)

    def test_a_missing_role_or_a_check_that_did_not_run_fails(self):
        code, lines, _ = self.run_tool(['--site', 's', '--container', 'scheduler-x', '--container', 'backend-x'],
                                       {'backend-x': 'broken'})
        self.assertEqual(code, 1)
        self.assertIn('FAIL outgoing mail server not reached from scheduler-x: container missing', lines)
        self.assertIn('FAIL outgoing mail server not reached from backend-x: the check did not run (exit 1)', lines)

    def test_names_are_required(self):
        with self.assertRaises(SystemExit):
            with mock.patch('sys.stderr'):
                tool.main(['--site', 's'], run=None, out=lambda _: None)

    def test_a_garbled_answer_is_a_failure(self):
        self.assertEqual(tool.parse(tool.MARK + '{"ok": "yes"}'), {'ok': False, 'problem': 'no answer from the check'})
        self.assertEqual(tool.parse(''), {'ok': False, 'problem': 'no answer from the check'})


class ReleaseCheckInsideTheErp(unittest.TestCase):
    def test_it_is_the_monitor_s_own_sender_check(self):
        frappe = types.ModuleType('frappe')
        utils = types.ModuleType('frappe.utils')
        utils.add_to_date = lambda *a, **k: None
        utils.now_datetime = lambda: None
        with mock.patch.dict(sys.modules, {'frappe': frappe, 'frappe.utils': utils}):
            sys.path.insert(0, str(ROOT))
            try:
                from erpnext_drive_integrations.onboarding import monitor
                from erpnext_drive_integrations.operations import release_checks
                with mock.patch.object(monitor, 'sender_problem', return_value=None):
                    self.assertEqual(release_checks.outgoing_mail(), {'ok': True, 'problem': None})
                with mock.patch.object(monitor, 'sender_problem', return_value='not enabled'):
                    self.assertEqual(release_checks.outgoing_mail(), {'ok': False, 'problem': 'not enabled'})
            finally:
                sys.path.remove(str(ROOT))


if __name__ == '__main__':
    unittest.main()
