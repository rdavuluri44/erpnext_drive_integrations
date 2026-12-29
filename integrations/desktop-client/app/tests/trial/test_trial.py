"""trial.py against stand-ins on this computer: a site and a bench that behave, and the same with one fault each."""
import contextlib
import http.server
import io
import json
import pathlib
import sys
import tempfile
import threading
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import trial  # noqa: E402

SECRET = 'never-shown-7731'
BENCH = '''import json, sys
answers = json.load(open(sys.argv[1], encoding="utf-8"))
method = sys.argv[3]
if method == "frappe.db.sql":
    method = "kinds" if "user_type" in json.loads(sys.argv[5])[0] else "roles"
if method not in answers:
    print("Traceback %s", file=sys.stderr); sys.exit(1)
print("a line of another program")
if answers[method] is not None: print(json.dumps(answers[method]))
''' % SECRET
GOOD = {trial.E + 'portal.same_person.check': {'clean': True, 'setting': 'watch', 'sign_ins': 4, 'without_the_claim': 0, 'differences': {}},
        trial.E + 'custom_hr.api_keys.with_a_key': [], trial.E + 'custom_hr.personal_roles.affected': {},
        trial.E + 'custom_hr.personal_data.formats_that_stop': {'stops': [], 'print_one': []},
        trial.E + 'custom_hr.personal_data.public_papers': {},
        trial.E + 'custom_hr.hr_requests.release_report': {'untrusted_links': [], 'without_employee': [], 'approvers_refused': []},
        'roles': [['HR Head', 1], ['Employee', 20]], 'kinds': [['System User', 24]]}


class Site(http.server.BaseHTTPRequestHandler):
    open_paths = ()

    def do_GET(self):
        path, status, leads = self.path, 200, None
        if path in self.open_paths:
            pass
        elif path.startswith(('/api/method/', '/auth-app', '/support-relay/')) or self.headers.get('Authorization'):
            status = 403
        elif path in trial.PAGES:
            status, leads = 302, '/login'
        elif self.headers.get('Sec-Fetch-Dest') == 'document':
            status, leads = 302, f'http://127.0.0.1:{self.server.server_port}/place_holder#chat:/'
        self.send_response(status)
        if leads:
            self.send_header('Location', leads)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def log_message(self, *_):
        pass


class Trial(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)

    def run_it(self, *argv):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = trial.main(list(argv))
        self.assertNotIn(SECRET, said.getvalue())
        return code, said.getvalue()

    def site(self, open_paths=(), leave_out=()):
        handler = type('OneSite', (Site,), {'open_paths': open_paths})
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        address = f'http://127.0.0.1:{server.server_port}'
        profile = self.folder / 'profile.json'
        profile.write_text(json.dumps({'hosts': {name: address for name in ('erp', 'sso', 'drive', 'chat-web') if name not in leave_out},
                                       'support_relay': True, 'settings': {'password': SECRET}}), encoding='utf-8')
        return self.run_it('web', '--profile', str(profile))

    def bench(self, **changed):
        answers = {**GOOD, **{(trial.E + key.replace('__', '.') if '__' in key else key): value for key, value in changed.items()}}
        (self.folder / 'bench.py').write_text(BENCH, encoding='utf-8')
        (self.folder / 'answers.json').write_text(json.dumps({k: v for k, v in answers.items() if v != 'gone'}), encoding='utf-8')
        return ' '.join(f'"{pathlib.Path(p).as_posix()}"' for p in (sys.executable, self.folder / 'bench.py', self.folder / 'answers.json'))

    def test_the_relay_that_was_taken_out_is_not_asked(self):
        old = self.folder / 'old.json'
        old.write_text(json.dumps({'hosts': {'chat-turn': 'gone.invalid', 'erp': 'erp.invalid', 'dms': ''}}), encoding='utf-8')
        self.assertEqual(trial.hosts_of(old), {'erp': 'erp.invalid'})

    def test_a_site_that_behaves(self):
        code, said = self.site()
        self.assertEqual(code, 0, said)
        self.assertNotIn('127.0.0.1', said)

    def test_each_open_door_is_found(self):
        zeros = '0' * 64
        for path in (*trial.PAGES, *(f'/api/method/{trial.E}{call}' for call in trial.CALLS), '/auth-app/tokens', '/index.html',
                     f'/support-relay/{"0" * 32}/1-{zeros}-{zeros}'):
            with self.subTest(path):
                code, said = self.site(open_paths=(path,))
                self.assertEqual((code, said.count('FAIL    ')), (1, 1), said)

    def test_a_password_that_drive_takes_is_found(self):
        code, said = self.site(open_paths=('/',))
        self.assertEqual(code, 1)
        self.assertIn('FAIL    Drive takes no password', said)

    def test_what_the_profile_does_not_name_is_not_a_pass(self):
        code, said = self.site(leave_out=('drive',))
        self.assertEqual(code, 2)
        self.assertIn('NOT RUN Drive gives no app tokens', said)

    def test_a_site_that_does_not_answer(self):
        self.assertEqual(self.run_it('web', '--host', 'erp=http://127.0.0.1:9')[0], 1)

    def test_a_broken_profile_shows_nothing_of_itself(self):
        path = self.folder / 'broken.json'
        for text in ('{"password": "' + SECRET, json.dumps({'password': SECRET}), json.dumps([SECRET])):
            path.write_text(text, encoding='utf-8')
            with self.assertRaises(SystemExit) as stopped:
                trial.main(['web', '--profile', str(path)])
            self.assertNotIn(SECRET, str(stopped.exception))

    def test_a_server_that_is_ready(self):
        code, said = self.run_it('server', '--bench', self.bench())
        self.assertEqual(code, 0, said)

    def test_each_fault_on_the_server_is_told_as_a_count(self):
        name = 'someone@example.com'
        for key, value, code, mark in (
                ('portal__same_person__check', {'clean': False, 'setting': 'watch', 'sign_ins': 4, 'without_the_claim': 4}, 1, 'FAIL'),
                ('custom_hr__api_keys__with_a_key', [{'user': name, 'enabled': True, 'refused': 'not_listed'}], 1, 'FAIL'),
                ('custom_hr__personal_roles__affected', {name: ['HR Head']}, 0, 'LOOK'),
                ('custom_hr__personal_data__formats_that_stop', {'stops': [name], 'print_one': []}, 1, 'FAIL'),
                ('custom_hr__personal_data__public_papers', {'Employee': 2}, 1, 'FAIL'),
                ('custom_hr__hr_requests__release_report', {'untrusted_links': [name]}, 0, 'LOOK'),
                ('portal__same_person__check', 'gone', 2, 'NOT RUN'),
                ('portal__same_person__check', None, 2, 'NOT RUN')):
            with self.subTest(key=key, value=value):
                got, said = self.run_it('server', '--bench', self.bench(**{key: value}))
                self.assertEqual(got, code, said)
                self.assertEqual(sum(line.startswith(mark + ' ') for line in said.splitlines()), 1, said)
                self.assertNotIn(name, said)

    def test_numbers_and_their_comparison(self):
        before, after, less = (str(self.folder / name) for name in ('before.json', 'after.json', 'less.json'))
        self.run_it('numbers', '--bench', self.bench(), '--out', before)
        self.run_it('numbers', '--bench', self.bench(), '--out', after)
        self.assertEqual(self.run_it('compare', before, after)[0], 0)
        with self.assertRaises(SystemExit):      # the "before" is never written over
            self.run_it('numbers', '--bench', self.bench(), '--out', before)
        self.run_it('numbers', '--bench', self.bench(roles=[['Employee', 20]], kinds=[['System User', 23]]), '--out', less)
        code, said = self.run_it('compare', before, less)
        self.assertEqual(code, 1)
        self.assertIn('HR Head: 1 before, 0 now', said)
        self.assertIn('System User: 24 before, 23 now', said)


if __name__ == '__main__':
    unittest.main()
