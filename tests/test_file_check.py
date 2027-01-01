"""The file rule for the chat server and the documents app (P17): `file_check.py` gets the table from the ERP, keeps the last one, and uses the one
that ships before that; the ERP gives it only to a caller on the private network; the documents app refuses an upload at once; the document
worker does not ask about a refused file again and again."""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
FILTER = ROOT / 'integrations/mail/filter'
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
import test_file_rule as made  # noqa: E402
from erpnext_drive_integrations.file_links import rule_table  # noqa: E402

CHECK = str(FILTER / 'file_check.py')


class Erp(BaseHTTPRequestHandler):
    says, asked = b'', []

    def do_GET(self):
        type(self).asked.append((self.path, self.headers.get('X-Frappe-Site-Name')))
        self.send_response(200 if self.says else 500)
        self.end_headers()
        self.wfile.write(self.says)

    def log_message(self, *_):
        pass


class TheProgram(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.server = HTTPServer(('127.0.0.1', 0), Erp)
        Erp.says, Erp.asked = b'', []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, place, content, *names):
        path = '-'
        if content is not None:
            path = self.folder / 'file'
            path.write_bytes(content)
        env = {**__import__('os').environ, 'CLOUD_ERP': f'http://127.0.0.1:{self.server.server_port}', 'CLOUD_ERP_SITE': 'erp.internal', 'CLOUD_FILE_RULE_STATE': str(self.folder / 'state.json')}
        done = subprocess.run([sys.executable, '-B', CHECK, place, str(path), *names], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)['kind']

    def table(self, chat=(), documents=(), more=()):
        Erp.says = json.dumps({'message': {'chat': {'refused': list(chat), 'more': list(more)}, 'documents': {'refused': list(documents), 'more': []}}}).encode()

    def test_the_table_of_the_erp_then_the_last_known(self):
        self.assertEqual(self.ask('chat', made.locked_zip('a.pdf'), 'a.zip'), 'locked_archive', 'before the ERP ever answered')
        self.table(chat=['locked_pdf'], documents=['program'])
        for _ in range(2):
            self.assertIsNone(self.ask('chat', made.locked_zip('a.pdf'), 'a.zip'))
            self.assertEqual(self.ask('chat', made.LOCKED_PDF, 'a.pdf'), 'locked_pdf')
            self.assertIsNone(self.ask('documents', made.LOCKED_PDF, 'a.pdf'))
            Erp.says = b''
        for odd in (b'x', b'[]', b'{"message": {"chat": {"refused": ["made up"], "more": []}, "documents": {"refused": [], "more": []}}}'):
            Erp.says = odd
            self.assertEqual(self.ask('chat', made.LOCKED_PDF, 'a.pdf'), 'locked_pdf')
        self.assertEqual(set(Erp.asked), {('/api/method/erpnext_drive_integrations.file_links.rule_table.for_servers', 'erp.internal')})

    def test_names_alone(self):
        self.table(chat=['program'], more=['dwg'])
        self.assertEqual([self.ask('chat', None, name) for name in ('a.exe', 'a.DWG', 'www.example.com', 'x.pl', 'x.run', 'a.pdf', 'dwg')], ['program'] * 5 + [None, None])
        self.table()
        self.assertIsNone(self.ask('chat', None, 'a.exe'))

    def test_another_table_has_another_version(self):
        sys.path.insert(0, str(FILTER))
        import file_check
        place = {'CLOUD_ERP': f'http://127.0.0.1:{self.server.server_port}', 'CLOUD_FILE_RULE_STATE': str(self.folder / 'state.json')}
        shipped = file_check.version('documents', place)
        self.table(documents=['program'])
        first = file_check.version('documents', place)
        self.table(documents=['program'], chat=['locked_pdf'])
        self.assertEqual(file_check.version('documents', place), first, 'another place does not count')
        self.table(documents=['program', 'macro'])
        second = file_check.version('documents', place)
        Erp.says = b''
        self.assertEqual(file_check.version('documents', place), second, 'the last one known')
        self.assertEqual(len({shipped, first, second}), 3)

    def test_wrong_words(self):
        for words in ((), ('mail', 'x'), ('chat',)):
            self.assertEqual(subprocess.run([sys.executable, '-B', CHECK, *words], capture_output=True, timeout=60).returncode, 2)


class NotChecked(unittest.TestCase):
    def test_what_could_not_be_checked_ends_with_an_error(self):
        """The chat server refuses such an upload, and the documents app does not import it."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'a.7z'
            path.write_bytes(made.crowded_seven())
            for place in ('chat', 'documents'):
                done = subprocess.run([sys.executable, '-B', CHECK, place, str(path), 'a.7z'], capture_output=True, text=True, timeout=60,
                                      env={**os.environ, 'CLOUD_ERP': 'http://127.0.0.1:9', 'CLOUD_FILE_RULE_STATE': ''})
                self.assertEqual((done.returncode, done.stdout), (1, ''), place)


class TheErp(unittest.TestCase):
    def ask(self, address, **headers):
        frappe = types.SimpleNamespace(request=types.SimpleNamespace(remote_addr=address, headers={k.replace('_', '-'): v for k, v in headers.items()}), PermissionError=PermissionError)
        with mock.patch.object(rule_table, 'frappe', frappe), mock.patch.object(rule_table, 'settings', lambda: dict(rule_table.FIELDS, more_programs='dwg', macro_chat='Refused')):
            return rule_table.for_servers()

    def test_only_a_direct_caller_on_the_private_network(self):
        said = self.ask('172.30.252.9')
        self.assertEqual(said['documents'], {'refused': ['locked_archive', 'locked_office', 'locked_other', 'program'], 'more': ['dwg']})
        self.assertIn('macro', said['chat']['refused'])
        for address, headers in (('8.8.8.8', {}), ('', {}), (None, {}), ('172.30.252.9', {'X_Forwarded_For': '8.8.8.8'}), ('172.30.252.9', {'X_Real_Ip': '8.8.8.8'}), ('172.30.252.9', {'X_Forwarded_For': ''}), ('172.30.252.9', {'X_Forwarded_Proto': 'https'})):
            with self.assertRaises(PermissionError):
                self.ask(address, **headers)

    def test_the_web_server_names_its_caller_in_every_request(self):
        text = (ROOT / 'deployment/erp/frappe.conf.template').read_text(encoding='utf-8')
        blocks = [block for block in re.split(r'\n\t+location ', text)[1:] if 'http://backend-server' in block]
        self.assertGreater(len(blocks), 2)
        for block in blocks:
            self.assertIn('proxy_set_header X-Forwarded-For $remote_addr;', block)


class TheDocumentsApp(unittest.TestCase):
    def setUp(self):
        class Answer(dict):
            def __init__(self, content=None, status=200, **_):
                super().__init__()
                self.content, self.status, self.streaming = content, status, False
        parts = {name: types.ModuleType(name) for name in ('django', 'django.http', 'django.contrib', 'django.contrib.auth', 'dmscheck', 'dmscheck.emergency')}
        parts['django.http'].HttpResponse = parts['django.http'].HttpResponseRedirect = parts['django.http'].JsonResponse = Answer
        parts['django.contrib.auth'].logout = lambda request: None
        parts['dmscheck.emergency'].respond = lambda request: None
        parts['dmscheck'].emergency = parts['dmscheck.emergency']
        parts['dmscheck'].__path__ = []
        patcher = mock.patch.dict(sys.modules, parts)
        patcher.start()
        self.addCleanup(patcher.stop)
        import importlib.util
        spec = importlib.util.spec_from_file_location('dmscheck.middleware', ROOT / 'integrations/dms/cloud_session/middleware.py')
        self.middleware = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.middleware)
        self.middleware.FILE_CHECK = CHECK

    def ask(self, content, name, path='/api/documents/post_document/', signed_in=True, method='POST'):
        file = types.SimpleNamespace(name=name, chunks=lambda: [content], seek=lambda at: None)
        request = types.SimpleNamespace(path=path, method=method, COOKIES={}, session={}, user=types.SimpleNamespace(is_authenticated=signed_in),
                                        FILES=types.SimpleNamespace(getlist=lambda key: [file] if key == 'document' else []))
        with mock.patch.dict('os.environ', {'CLOUD_ERP': 'http://127.0.0.1:9', 'CLOUD_FILE_RULE_STATE': ''}):
            answer = self.middleware.WorkspaceSessionMiddleware(lambda _: self.middleware.HttpResponse('on'))(request)
        return answer.status, answer.content

    @unittest.skipIf(sys.platform == 'win32', 'an open temporary file cannot be read twice there')
    def test_a_refused_upload_has_its_sentence_at_once(self):
        locked = {'document': ['Locked files are not allowed. Unlock it and attach it again.']}
        self.assertEqual(self.ask(made.locked_zip('a.pdf'), 'a.zip'), (400, locked))
        self.assertEqual(self.ask(made.locked_zip('a.pdf'), 'a.zip', '/api/documents/12/update_version/'), (400, locked))
        self.assertEqual(self.ask(b'x', 'a.exe'), (400, {'document': ['Programs are not allowed.']}))
        for passes in ((b'%PDF-1.7', 'a.pdf'), (b'x', 'a.exe', '/api/tags/'), (b'x', 'a.exe', '/api/documents/post_document/', False), (b'x', 'a.exe', '/api/documents/post_document/', True, 'GET')):
            self.assertEqual(self.ask(*passes)[0], 200, passes[1:])
        self.two_slow_ones_and_a_third()
        self.middleware.FILE_CHECK = '/nowhere'
        self.assertEqual(self.ask(b'x', 'a.exe')[0], 200, 'the check before the import decides')


    def two_slow_ones_and_a_third(self):
        """Two are looked at; the third waits a moment and goes on to the check before the import."""
        begun, go, running = threading.Semaphore(0), threading.Event(), []

        def slow(*_, **__):
            running.append(1)
            begun.release()
            go.wait(20)
            return types.SimpleNamespace(returncode=0, stdout=b'{"kind": null, "text": null}')
        with mock.patch.object(self.middleware.subprocess, 'run', slow):
            two = [threading.Thread(target=self.ask, args=(b'x', 'a.txt')) for _ in range(2)]
            for one in two:
                one.start()
            for _ in two:
                self.assertTrue(begun.acquire(timeout=20))
            self.assertEqual(self.ask(b'x', 'a.exe')[0], 200)
            self.assertEqual(len(running), 2)
            go.set()
            for one in two:
                one.join(20)
        self.assertEqual(self.ask(b'x', 'a.exe')[0], 400, 'the turns are free again')


@unittest.skipIf(sys.platform == 'win32', 'the worker needs fcntl')
class TheWorker(unittest.TestCase):
    def test_a_refused_file_is_not_asked_about_again(self):
        import importlib.util
        with tempfile.TemporaryDirectory() as state, mock.patch.dict('os.environ', {'STATE_DIR': state}):
            spec = importlib.util.spec_from_file_location('document_worker', ROOT / 'integrations/document-worker/document-worker.py')
            worker = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(worker)
            for code, refused in ((1, True), (3, True), (2, False), (13, False)):
                task = {'status': 'FAILURE', 'result': f"x.zip: Error while executing pre-consume script: Command '['/opt/x']' returned non-zero exit status {code}."}
                job = {'task': 't', 'status': 'pending'}
                with mock.patch.object(worker, 'js', lambda *a, **k: [task]):
                    if refused:
                        worker.pending({'paperless_url': 'http://x'}, {}, '', '', 'k', job)
                        self.assertEqual((worker.load('k')['status'], worker.load('k')['virus']), ('refused', code == 1))
                    else:
                        with self.assertRaises(RuntimeError):
                            worker.pending({'paperless_url': 'http://x'}, {}, '', '', 'k', job)
            self.a_new_table(worker)
            worker.DB.close()

    def a_new_table(self, worker):
        file = {'url': 'http://d/a.zip', 'name': 'a.docx', 'etag': 'one', 'fid': 'f', 'size': 3}
        person = {'email': 'p@example.com', 'paperless_token': 't', 'files_user_id': 'u', '_files_expiry': 1}      # the last by the Drive sign-in, which is not here
        setup = {'files_url': 'http://d', 'paperless_url': 'http://p', 'office_space_id': '', 'max_bytes': 10, 'users': [person]}
        drive = {'id': 'd', 'driveType': 'personal', 'owner': {'user': {'id': 'u'}}, 'root': {'webDavUrl': 'http://d/dav'}}
        sent = []

        def raw(method, url, *_, **__):
            sent.extend([url] if method == 'POST' else [])
            return b'"task"'
        for virus, version, etag, asked in ((False, 'old', 'one', 0), (False, 'new', 'one', 1), (True, 'new', 'one', 0), (True, 'new', 'two', 1), (False, 'old', 'two', 1)):
            sent.clear()
            worker.save('p@example.com|d|f', {'status': 'refused', 'virus': virus, 'table': 'old', 'file': file})
            with mock.patch.multiple(worker, table=lambda: version, files_credential=lambda *_: 'x', gettag=lambda *_: 1, js=lambda *a, **k: {'value': [drive]}, raw=raw,
                                     walk=lambda *_: [dict(file, etag=etag)]):
                worker.cycle(setup)
            self.assertEqual(len(sent), asked, (virus, version, etag))
            if asked:
                self.assertEqual((worker.load('p@example.com|d|f')['status'], worker.load('p@example.com|d|f')['table']), ('pending', version))


if __name__ == '__main__':
    unittest.main()
