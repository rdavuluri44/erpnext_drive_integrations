"""The made-up morning of 200 phones (tools/load_test_morning.py): where it may go, that it stops by itself, that it
finds a save done twice, and that every call it makes exists on this server and in the phone app as it is today. It runs
only against the tool's own practice server on this computer."""
import ast
import base64
import contextlib
import functools
import io
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import load_test_morning as tool  # noqa: E402

QUICK = ['--ramp', '0', '--pause', '0', '--quiet', '0', '--map-every', '1']


def practise(*extra, phones=8, fault='', delay=0.002):
    out = io.StringIO()
    with mock.patch.object(tool, 'Practice', functools.partial(tool.Practice, fault, delay)), \
            contextlib.redirect_stdout(out):
        result = tool.main(['--practise', '--phones', str(phones), *QUICK, *extra])
    return result, out.getvalue()


class Where(unittest.TestCase):
    def test_only_this_computer_and_only_with_the_test_site_named(self):
        for base in ('http://127.0.0.1:8000', 'http://localhost:8000', 'http://[::1]:8000'):
            self.assertIsNone(tool.allowed(base, 'test.erp.example'), base)
            for site in (None, '', 'erp.example', 'contest.example', 'test', 'attest-erp.example'):
                self.assertIsNotNone(tool.allowed(base, site), site)
        for base in ('https://test.erp.example', 'http://test.erp.example', 'http://10.0.0.5', 'https://127.0.0.1',
                     'http://127.0.0.1@test.erp.example', '127.0.0.1:8000', 'http://127.0.0.1.erp.example',
                     'http://127.0.0.1:8000/other', 'http://0.0.0.0:8000'):
            self.assertIsNotNone(tool.allowed(base, 'test.erp.example'), base)

    def test_the_command_refuses_before_anything_is_sent(self):
        for more in (['--base', 'https://erp.example', '--i-may-load', 'test.erp.example'], ['--base', 'http://127.0.0.1:1']):
            with mock.patch.object(tool.Run, 'call', side_effect=AssertionError('sent')), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                tool.main([*more, '--keys', self.keys('fake-load-supervisor01' + tool.DOMAIN)])

    def keys(self, *users, proof=(('mail_muted', True), ('notice_rules', 0), ('told_before_commit', 0)), known=False):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'keys.json'
        path.write_text(json.dumps({'proof': dict(proof), 'users': [
            {'user': u, 'api_key': u if known else 'someone-else', 'api_secret': 'SECRET-WORD', 'site': f'S-{i % 2}'}
            for i, u in enumerate(users)]}))
        return str(path)

    def against(self, fault, keys, phones):
        """(result, what it printed, the kinds of call sent) of a run against the practice server as a real address."""
        server, out, kinds = tool.Practice(fault, .002), io.StringIO(), []
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        call = tool.Run.call
        with mock.patch.object(tool.Run, 'call', lambda run, a, kind, *r, **k: kinds.append(kind) or call(run, a, kind, *r, **k)), \
                contextlib.redirect_stdout(out):
            result = tool.main(['--base', server.base, '--i-may-load', 'test.erp.example', '--keys', keys,
                                '--phones', str(phones), *QUICK])
        self.assertNotIn('SECRET-WORD', out.getvalue())
        return result, out.getvalue(), kinds

    def test_a_server_that_does_not_know_the_made_up_account_gets_one_call_only(self):
        result, out, kinds = self.against('', self.keys('fake-load-supervisor01' + tool.DOMAIN), 1)
        self.assertEqual((result, kinds), (2, ['first look']))
        self.assertIn('refused', out)

    def test_one_first_look_per_site_then_the_morning(self):
        users = [f'fake-load-supervisor{i:02d}{tool.DOMAIN}' for i in range(1, 7)]
        result, out, kinds = self.against('', self.keys(*users, known=True), 6)
        self.assertEqual((result, kinds.count('first look'), kinds.count('start answer')), (0, 2, 6), out)

    def test_a_real_person_at_the_site_ends_it_at_the_first_call(self):
        result, out, kinds = self.against('real', self.keys('fake-load-supervisor01' + tool.DOMAIN, known=True), 1)
        self.assertEqual((result, kinds), (2, ['first look']))
        self.assertIn('a real person leads a team', out)

    def test_a_phone_whose_own_start_answer_names_a_real_person_stops_the_run(self):
        real, asked = tool.real_person, []

        def after_the_first(account, start):
            asked.append(1)
            return real(account, start) if len(asked) > 1 else None
        with mock.patch.object(tool, 'real_person', after_the_first):
            result, out = practise(fault='real')
        self.assertEqual(result, 2)
        self.assertIn('STOPPED EARLY: a real person leads a team', out)
        self.assertNotIn('check-in', out.split('answers per second')[0], 'nothing is saved for such an account')

    def test_what_makes_an_account_a_possible_real_person(self):
        account = {'user': 'fake-load-supervisor01' + tool.DOMAIN}
        good = {**account, 'employee': None, 'manager': False, 'hr': False, 'hr_head': False, 'chat_name': None,
                'has_mailbox': False, 'sites': [{'supervisors': [dict(account)]}]}
        self.assertIsNone(tool.real_person(account, good))
        for wrong in ({'user': 'other' + tool.DOMAIN}, {'employee': 'E-1'}, {'manager': True}, {'hr': True},
                      {'hr_head': True}, {'chat_name': 'asha.d'}, {'has_mailbox': True},
                      {'sites': [{'supervisors': [{'user': 'person@company.example'}]}]}):
            self.assertIsNotNone(tool.real_person(account, {**good, **wrong}), wrong)
        fields = ''.join((ROOT / f'erpnext_drive_integrations/custom_hr/{name}.py').read_text(encoding='utf-8')
                         for name in ('api', 'app_start'))
        for name in ('employee=', 'manager=', 'hr=', 'hr_head=', "'chat_name':", "'has_mailbox':", 'supervisors=[dict(user='):
            self.assertIn(name, fields)  # the server still says it under these names

    def test_no_keys_file_without_the_servers_proof_that_nobody_real_is_told(self):
        good = {'mail_muted': True, 'notice_rules': 0, 'told_before_commit': 0}
        for proof in ({}, *({**good, k: v} for k, v in (('mail_muted', False), ('notice_rules', 1), ('told_before_commit', 1))),
                      *({k: v for k, v in good.items() if k != gone} for gone in good)):
            with contextlib.redirect_stderr(io.StringIO()) as said, self.assertRaises(SystemExit):
                self.against('', self.keys('fake-load-supervisor01' + tool.DOMAIN, proof=proof.items(), known=True), 1)
            self.assertIn('real person', said.getvalue())

    def test_real_people_are_refused(self):
        with contextlib.redirect_stderr(io.StringIO()) as said, self.assertRaises(SystemExit):
            self.against('', self.keys('person@company.example', known=True), 1)
        self.assertIn('made-up domain', said.getvalue())

    def test_on_the_server_it_takes_one_processor_and_waits_its_turn(self):
        done = []
        with mock.patch.object(tool.os, 'nice', done.append, create=True), \
                mock.patch.object(tool.os, 'sched_getaffinity', lambda pid: {0, 1, 2, 3}, create=True), \
                mock.patch.object(tool.os, 'sched_setaffinity', lambda pid, cpus: done.append(cpus), create=True):
            result, out = practise('--on-the-server')
        self.assertEqual((result, done), (0, [10, {3}]))
        self.assertRegex(out, r'this script used [\d.]+ s of processor time, \d+ % of one processor OF THE TEST SERVER')

    def test_a_redirect_is_never_followed(self):
        self.assertIsNone(tool.NoRedirect().redirect_request(None, None, 302, 'Found', {}, 'https://elsewhere.example'))


class Morning(unittest.TestCase):
    def test_a_good_morning(self):
        result, out = practise('--parallel', '3')
        self.assertEqual(result, 0, out)
        self.assertIn('DOUBLES MADE BY RETRIES: 0 (proved on 32 request IDs; 0 were', out)
        self.assertIn('site map files fetched: 8', out)
        self.assertIn('PRACTICE: these request IDs are the practice server\'s; they prove nothing about the ERP', out)
        self.assertIn('32 saves kept', out)
        self.assertLessEqual(int(out.split('at most ')[-1].split()[0]), 3)

    def test_a_save_done_twice_is_found(self):
        result, out = practise(fault='double')
        self.assertEqual(result, 3)
        self.assertIn('DOUBLES MADE BY RETRIES: 32 ', out)

    def test_what_the_rules_refuse_is_no_error_and_no_proof(self):
        result, out = practise(fault='rules')
        self.assertEqual(result, 0, out)
        self.assertIn('errors by kind: none', out)
        self.assertIn('RETRIES: 0 (proved on 16 request IDs; 16 were refused', out)
        self.assertIn('so checked for doubles: alerts address x8, face check x8\n', out)
        self.assertIn('so not checked: approval x8, check-in x8\n', out)
        self.assertIn('Whether the ERP saves a check-in or an approval once when it is sent twice', out)
        self.assertIn('timed only up to there: approval, check-in, check-in step.', out)

    def test_it_stops_at_errors(self):
        result, out = practise(phones=60, fault='errors')
        self.assertEqual(result, 2)
        self.assertIn('STOPPED EARLY', out)
        self.assertIn('MadeUpError', out)
        self.assertLess(out.count('\n'), 40)

    def test_it_stops_at_slow_answers(self):
        result, out = practise('--stop-slow', '1', phones=30, fault='slow')
        self.assertEqual(result, 2)
        self.assertIn('took longer than 1 s', out)

    def test_the_accounts_domain_is_the_servers(self):
        text = (ROOT / 'erpnext_drive_integrations/custom_hr/face_phone.py').read_text(encoding='utf-8')
        self.assertIn(f"QA_DOMAIN = '{tool.DOMAIN[1:]}'", text)

    def test_the_report_says_what_was_not_measured_and_the_scripts_own_share(self):
        _, out = practise('--map-every', '200', phones=2)
        missing = out.split('NOT MEASURED BY THIS RUN')[1]
        for words in ('The gateway', 'numbers of the test server', 'key phone', 'Alerts arriving on a phone', 'mail, chat',
                      'weak signal'):
            self.assertIn(words, missing)
        self.assertRegex(out, r'this script used [\d.]+ s of processor time, \d+ % of one processor\n')

    def test_the_made_up_face_is_a_whole_png_the_server_takes(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'face.png'
        self.assertEqual(tool.main(['--write-face', str(path)]), 0)
        raw = path.read_bytes()
        self.assertEqual(raw, tool.face(), 'the same picture every time')
        self.assertEqual(raw[:8], b'\x89PNG\r\n\x1a\n')
        width, height = struct.unpack('>II', raw[16:24])
        self.assertTrue(100 <= min(width, height) and width * height <= 20_000_000)  # service.decode_photo
        size = struct.unpack('>I', raw[33:37])[0]
        self.assertEqual(len(zlib.decompress(raw[41:41 + size])), (width + 1) * height)
        self.assertTrue(250_000 < len(raw) < 3_000_000)
        self.assertLess(len(tool.picture()), 4_000_000)


class Today(unittest.TestCase):
    """Every call exists on this server, takes these arguments with this HTTP method, and is one the app makes."""

    def test_calls(self):
        seen, call = {}, tool.Run.call

        def note(run, account, kind, method, data=None, get=False, request_id=None):
            seen[method] = ('GET' if get else 'POST', set(data or {}))
            return call(run, account, kind, method, data, get, request_id)
        with mock.patch.object(tool.Run, 'call', note):
            practise(phones=1)
        named = {value for name, value in vars(tool).items() if isinstance(value, str) and value.startswith(tool.APP)}
        self.assertEqual(set(seen), named - {tool.APP})
        app = ''.join(p.read_text(encoding='utf-8') for p in (ROOT / 'mobile-native').rglob('src/main/**/*.kt'))
        for method, (verb, sent) in seen.items():
            module, name = method.rsplit('.', 1)
            tree = ast.parse((ROOT / (module.replace('.', '/') + '.py')).read_text(encoding='utf-8'))
            function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
            rule = next(ast.unparse(d) for d in function.decorator_list if 'whitelist' in ast.unparse(d))
            self.assertIn(f"'{verb}'", rule, method)
            args = [a.arg for a in function.args.args]
            needed = args[:len(args) - len(function.args.defaults)]
            self.assertTrue(set(needed) <= sent <= set(args), (method, sent, args))
            if method != tool.MAP_FILE:  # the app takes this address from the site map's own answer
                self.assertTrue(f'"{method}"' in app or f'"{name}"' in app, method)


if __name__ == '__main__':
    unittest.main()
