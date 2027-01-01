"""P273: one shared virus scanner (ClamAV) for Drive, mail, chat and the documents app.

The scanner is faked by a small server that speaks clamd's INSTREAM protocol; the project's own code (the Paperless
pre-consume script, the chat rules module, the mail set-up, the renderer's checks and the monitor) is imported for
real.
"""
import asyncio
import importlib.util
import json
import socket
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'integrations' / 'chat'))
sys.path.insert(0, str(ROOT / 'integrations' / 'mail'))
sys.path.insert(0, str(ROOT / 'integrations' / 'monitoring'))
import configure  # noqa: E402
import prepare_runtime as pr  # noqa: E402
import scanner_probe  # noqa: E402
import stalwart_bootstrap as sb  # noqa: E402

STACKS = ROOT / 'deployment' / 'stacks'
INPUTS = json.loads((STACKS / 'inputs.json').read_text(encoding='utf-8'))
# A marker the fake scanner treats as a virus. Not the EICAR test string itself: desktop virus scanners remove
# files that hold it, so it stays out of the repository (the test site uses the real one, docs/sop).
EICAR = b'CLOUD-TEST-VIRUS-MARKER-P273'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


virus_scan = load(ROOT / 'integrations' / 'dms' / 'virus_scan.py', 'virus_scan')


def stack(name):
    return json.loads((STACKS / (name + '.compose.json')).read_text(encoding='utf-8'))


class FakeClamd(socketserver.ThreadingTCPServer):
    """Answers INSTREAM like clamd: FOUND for EICAR, OK otherwise, or a size-limit error above `limit` bytes."""
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, limit=1 << 20):
        self.limit, self.received = limit, []
        super().__init__(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def port(self):
        return self.server_address[1]


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        command = b''
        while not command.endswith(b'\0'):
            command += self.request.recv(1)
        assert command == b'zINSTREAM\0', command
        data = b''
        while True:
            size = struct.unpack('!L', self.recv_exact(4))[0]
            if not size:
                break
            data += self.recv_exact(size)
            if len(data) > self.server.limit:
                self.request.sendall(b'INSTREAM size limit exceeded. ERROR\0')
                self.request.settimeout(2)
                try:  # read what the client still sends, so closing does not reset the connection under the answer
                    while self.request.recv(65536):
                        pass
                except OSError:
                    pass
                return
        self.server.received.append(data)
        answer = b'stream: Eicar-Test-Signature FOUND\0' if EICAR in data else b'stream: OK\0'
        self.request.sendall(answer)

    def recv_exact(self, size):
        out = b''
        while len(out) < size:
            out += self.request.recv(size - len(out))
        return out


def closed_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


class Fixture(unittest.TestCase):
    def setUp(self):
        self.clamd = FakeClamd()
        self.addCleanup(self.clamd.server_close)
        self.addCleanup(self.clamd.shutdown)
        self.folder = Path(tempfile.mkdtemp())

    def file(self, content, name='upload.bin'):
        path = self.folder / name
        path.write_bytes(content)
        return path


FILE_CHECK = str(ROOT / 'integrations/mail/filter/file_check.py')
NO_ERP = {'CLOUD_ERP': 'http://127.0.0.1:9', 'CLOUD_FILE_RULE_STATE': ''}


class DocumentsScript(Fixture):
    """Paperless runs integrations/dms/virus_scan.py before it reads a document."""

    def setUp(self):
        super().setUp()
        checker = mock.patch.object(virus_scan, 'FILE_CHECK', FILE_CHECK)
        checker.start()
        self.addCleanup(checker.stop)

    def run_script(self, path, port=None):
        env = {'DOCUMENT_WORKING_PATH': str(path)}
        with mock.patch.object(virus_scan, 'SCANNER_HOST', '127.0.0.1'), \
                mock.patch.dict('os.environ', NO_ERP), \
                mock.patch.object(virus_scan, 'SCANNER_PORT', port or self.clamd.port):
            with mock.patch('sys.stdout', new=__import__('io').StringIO()) as stdout, \
                    mock.patch('sys.stderr', new=__import__('io').StringIO()) as stderr:
                code = virus_scan.main(env)
            return code, stdout.getvalue() + stderr.getvalue()

    def test_a_clean_document_goes_on(self):
        code, text = self.run_script(self.file(b'%PDF-1.4 an invoice' * 5000))
        self.assertEqual(code, 0)
        self.assertIn('clean', text)
        self.assertEqual(len(self.clamd.received[0]), len(b'%PDF-1.4 an invoice') * 5000, 'the whole file is sent')

    def test_an_infected_document_fails_the_import_with_the_virus_name(self):
        code, text = self.run_script(self.file(EICAR))
        self.assertEqual(code, virus_scan.INFECTED)
        self.assertEqual(text.strip(), 'Virus found: Eicar-Test-Signature. The document was not imported.')

    def test_a_scanner_that_cannot_be_asked_fails_the_import_too(self):
        code, text = self.run_script(self.file(b'anything'), port=closed_port())
        self.assertEqual(code, virus_scan.UNAVAILABLE, 'fail closed: an unscanned file is never imported')
        self.assertIn('could not be done', text)

    def test_a_file_above_the_scanner_limit_is_not_taken_as_clean(self):
        self.clamd.limit = 10
        code, text = self.run_script(self.file(b'x' * 100000))
        self.assertEqual(code, virus_scan.UNAVAILABLE)
        self.assertIn('size limit', text)

    def test_a_refused_file_ends_with_its_sentence_and_an_unchecked_one_is_not_imported(self):
        for script, code, words in (('import json;print(json.dumps({"kind":"locked_archive","text":"Locked files are not allowed."}))', virus_scan.REFUSED, 'Locked files are not allowed.'),
                                    ('import json;print(json.dumps({"kind":None,"text":None}))', 0, 'clean'), ('raise SystemExit(1)', virus_scan.UNAVAILABLE, 'could not be checked'),
                                    ('print("x")', virus_scan.UNAVAILABLE, 'could not be checked')):
            with mock.patch.object(virus_scan, 'FILE_CHECK', str(self.file(script.encode(), 'check.py'))):
                found, text = self.run_script(self.file(b'a document'))
            self.assertEqual(found, code, script)
            self.assertIn(words, text)
        self.assertEqual(self.run_script(self.file(b'-----BEGIN PGP MESSAGE-----'))[0], virus_scan.REFUSED)
        self.assertEqual(self.run_script(self.file(b'%PDF-1.4'))[0], 0)

    def test_no_document(self):
        self.assertEqual(virus_scan.main({}), virus_scan.UNAVAILABLE)

    def test_the_stack_runs_the_script_and_joins_the_scanner_network(self):
        paperless = stack('dms')['services']['paperless']
        self.assertEqual(paperless['environment']['PAPERLESS_PRE_CONSUME_SCRIPT'], '/opt/cloud-extension/virus_scan.py')
        self.assertIn('scanner', paperless['networks'])
        mode = subprocess.run(['git', 'ls-files', '-s', 'integrations/dms/virus_scan.py'], cwd=ROOT,
                              capture_output=True, text=True).stdout
        if mode:
            self.assertTrue(mode.startswith('100755'), 'Paperless runs the script itself, so it must be executable')


class ChatModule(Fixture):
    """The chat server's rules module (integrations/chat/configure.py, COMPANY_RULES) scans every upload."""

    def setUp(self):
        super().setUp()
        synapse = types.ModuleType('synapse')
        module_api = types.ModuleType('synapse.module_api')
        module_api.NOT_SPAM = 'NOT_SPAM'
        api_pkg = types.ModuleType('synapse.api')
        errors = types.ModuleType('synapse.api.errors')
        errors.Codes = types.SimpleNamespace(FORBIDDEN='M_FORBIDDEN')
        patcher = mock.patch.dict(sys.modules, {'synapse': synapse, 'synapse.module_api': module_api,
                                                'synapse.api': api_pkg, 'synapse.api.errors': errors})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.module = types.ModuleType('company_rules')
        exec(compile(configure.COMPANY_RULES, 'company_rules.py', 'exec'), self.module.__dict__)

    def rules(self, config):
        registered = {}

        async def defer_to_thread(function, *args):
            return function(*args)
        api = types.SimpleNamespace(register_third_party_rules_callbacks=lambda **kw: registered.update(kw),
                                    register_spam_checker_callbacks=lambda **kw: registered.update(kw),
                                    defer_to_thread=defer_to_thread)
        self.module.CompanyRules(self.module.CompanyRules.parse_config(config), api)
        return registered

    def check(self, content, port=None, thumbnail=None):
        callbacks = self.rules({'virus_scan': {'host': '127.0.0.1', 'port': port or self.clamd.port, 'timeout': 5}})
        wrapper = types.SimpleNamespace(path=str(self.file(content)))
        info = types.SimpleNamespace(thumbnail=thumbnail, server_name=None)
        return asyncio.run(callbacks['check_media_file_for_spam'](wrapper, info))

    def test_clean_uploads_pass_and_infected_ones_are_refused(self):
        self.assertEqual(self.check(b'hello'), 'NOT_SPAM')
        self.assertEqual(self.check(b'prefix ' + EICAR), 'M_FORBIDDEN')

    def test_an_upload_is_refused_when_the_scanner_cannot_be_asked(self):
        self.assertEqual(self.check(b'hello', port=closed_port()), 'M_FORBIDDEN')

    def test_thumbnails_made_by_the_server_are_not_scanned_again(self):
        self.assertEqual(self.check(EICAR, port=closed_port(), thumbnail=object()), 'NOT_SPAM')

    def test_no_scan_without_the_setting(self):
        self.assertEqual(sorted(self.rules({})), ['check_event_allowed', 'on_create_room'])

    def test_only_pictures_are_kept_here_once_files_go_to_drive(self):
        for scan in ({}, {'virus_scan': {'host': '127.0.0.1', 'port': self.clamd.port, 'timeout': 5}}):
            ask = self.rules({'files_only_in_drive': True, **scan})['check_media_file_for_spam']
            info = types.SimpleNamespace(thumbnail=None, server_name=None)
            said = lambda content: asyncio.run(ask(types.SimpleNamespace(path=str(self.file(content))), info))  # noqa: E731
            for picture in (b'\x89PNG\r\n\x1a\n..', b'\xff\xd8\xff\xe0..', b'GIF89a..', b'RIFF....WEBP..'):
                self.assertEqual(said(picture), 'NOT_SPAM', picture)
            for other in (b'%PDF-1.7', b'OggS', b'RIFF....WAVE..', b'<svg>', b''):
                self.assertEqual(said(other), 'M_FORBIDDEN', other)

    def test_a_file_the_table_refuses_is_refused_and_so_is_its_message(self):
        self.module.FILE_CHECK = FILE_CHECK
        info = types.SimpleNamespace(thumbnail=None, server_name=None)
        with mock.patch.dict('os.environ', NO_ERP):
            rules = self.rules({'file_rule': True})
            said = lambda content: asyncio.run(rules['check_media_file_for_spam'](types.SimpleNamespace(path=str(self.file(content))), info))  # noqa: E731
            self.assertEqual([said(b'Salted__12345678'), said(b'MZ' + bytes(80)), said(b'%PDF-1.7')], ['M_FORBIDDEN', 'M_FORBIDDEN', 'NOT_SPAM'])
            event = lambda **content: types.SimpleNamespace(type='m.room.message', content=content)  # noqa: E731
            sent = lambda one: asyncio.run(rules['check_event_allowed'](one, {}))[0]  # noqa: E731
            self.assertFalse(sent(event(msgtype='m.file', url='mxc://x/y', body='setup.exe')))
            self.assertFalse(sent(event(msgtype='m.file', url='mxc://x/y', body='see this', filename='run.bat')))
            self.assertFalse(sent(event(body='x', **{'m.new_content': {'url': 'mxc://x/y', 'body': 'a.ps1'}})))
            for passes in (event(msgtype='m.file', url='mxc://x/y', body='plan.pdf'), event(msgtype='m.text', body='setup.exe')):
                self.assertTrue(sent(passes))
            for name in ('www.example.com', 'x.pl', 'x.run'):
                self.assertFalse(sent(event(msgtype='m.image', url='mxc://x/y', body=name)), name)
            self.module.FILE_CHECK = str(self.file(b'raise SystemExit(1)', 'check.py'))
            self.assertEqual(said(b'hello'), 'M_FORBIDDEN', 'not checked is not let in')
            self.module.FILE_CHECK = '/not/there.py'
            with self.assertLogs(self.module.logger, 'WARNING') as log:
                self.assertEqual(said(b'hello'), 'M_FORBIDDEN')
                self.rules({'file_rule': True})
            self.assertEqual(['the program that looks at files is missing (/not/there.py)' in line for line in log.output], [True, True], log.output)

    def test_ten_slow_uploads_hold_up_nobody_else(self):
        """The chat server has ten threads for everything: two look at files, the others stay free while eight uploads wait."""
        import threading
        from concurrent.futures import ThreadPoolExecutor
        go, lock, seen = threading.Event(), threading.Lock(), {'now': 0, 'most': 0, 'all': 0}

        def slow(path, *names):
            with lock:
                seen['now'] += 1
                seen['all'] += 1
                seen['most'] = max(seen['most'], seen['now'])
            go.wait(20)
            with lock:
                seen['now'] -= 1
            return ''
        rules = self.module.CompanyRules.__new__(self.module.CompanyRules)
        self.module.file_rule = slow

        async def day():
            loop = asyncio.get_running_loop()
            with ThreadPoolExecutor(10) as threads:
                rules.api = types.SimpleNamespace(defer_to_thread=lambda call, *words: loop.run_in_executor(threads, call, *words), sleep=lambda seconds: asyncio.sleep(0.01))
                uploads = [asyncio.ensure_future(rules.ruled(f'file-{n}')) for n in range(10)]
                while seen['now'] < 2:
                    await asyncio.sleep(0.01)
                others = await asyncio.wait_for(asyncio.gather(*(loop.run_in_executor(threads, lambda: 'a message') for _ in range(8))), 5)
                waiting = sum(not one.done() for one in uploads)
                go.set()
                return others, waiting, await asyncio.wait_for(asyncio.gather(*uploads), 20)
        self.assertEqual(asyncio.run(day()), (['a message'] * 8, 10, [''] * 10))
        self.assertEqual(seen, {'now': 0, 'most': 2, 'all': 10})

    def test_one_person_has_one_turn(self):
        """Ten slow uploads of one person: another person's file is looked at meanwhile."""
        context = types.ModuleType('synapse.logging.context')
        now = types.SimpleNamespace(request=types.SimpleNamespace(requester='@a:x'))
        context.current_context = lambda: now
        rules = self.module.CompanyRules.__new__(self.module.CompanyRules)
        running = []

        async def day():
            go = asyncio.Event()

            async def thread(call, path, *names):
                running.append(path)
                if path.startswith('a'):
                    await go.wait()
                return ''
            rules.api = types.SimpleNamespace(defer_to_thread=thread, sleep=lambda seconds: asyncio.sleep(0.01))
            uploads = [asyncio.ensure_future(rules.ruled(f'a{n}')) for n in range(10)]
            await asyncio.sleep(0.05)
            now.request.requester = '@b:x'
            other = await asyncio.wait_for(rules.ruled('b'), 5)
            at_work = list(running)
            go.set()
            return other, at_work, await asyncio.wait_for(asyncio.gather(*uploads), 20)
        with mock.patch.dict(sys.modules, {'synapse.logging': types.ModuleType('synapse.logging'), 'synapse.logging.context': context}):
            self.assertEqual(asyncio.run(day()), ('', ['a0', 'b'], [''] * 10))
            now.request = None
            self.assertIsNone(self.module.who())
        self.assertEqual((len(running), self.module.AT_IT), (11, set()))

    def test_a_turn_that_never_comes_refuses(self):
        rules = self.module.CompanyRules.__new__(self.module.CompanyRules)
        rules.api = types.SimpleNamespace(sleep=lambda seconds: asyncio.sleep(0))
        self.module.TURNS.acquire()
        self.module.TURNS.acquire()
        self.assertEqual(asyncio.run(rules.ruled('a')), 'error:busy')

        async def at_once(call, *words):
            return 'program'
        rules.api.defer_to_thread = at_once
        self.assertEqual(asyncio.run(rules.ruled('-', 'a.exe')), 'program', 'a name has its answer while both files take long')
        self.module.TURNS.release(2)

    def test_the_switch(self):
        self.assertEqual(configure.VIRUS_SCAN_VALUES, ('on', 'off'))
        self.assertEqual(INPUTS['CI_CHAT_CONFIGURE_VIRUS_SCAN'], {'kind': 'setting', 'default': 'on'})
        self.assertIn('scanner', stack('chat')['services']['synapse']['networks'])


class MailFilter(unittest.TestCase):
    """The mail set-up keeps one mail filter pointing at the scanner (integrations/mail/stalwart_bootstrap.py)."""

    class Client:
        def __init__(self, rows):
            self.rows, self.calls = rows, []

        def call(self, method, arguments):
            self.calls.append((method, arguments))
            if method == 'x:MtaMilter/get':
                return {'list': [dict(row) for row in self.rows]}
            return {}

    def test_made_when_missing_with_tempfail_by_default(self):
        client = self.Client([])
        self.assertTrue(sb.virus_scan_filter(client, {}))
        created = client.calls[-1][1]['create']['virus']
        self.assertEqual((created['host'], created['port'], created['stages']), ('172.30.252.10', 7357, {'data': True}))
        self.assertIs(created['tempFailOnError'], True, 'mail waits (4xx) while the scanner is down')
        self.assertEqual(created['host'], INPUTS['CI_SCANNER_CLAMAV_ADDRESS']['default'],
                         'the filter is addressed by the scanner\'s fixed address')

    def test_kept_when_unchanged_and_corrected_when_not(self):
        wanted = {'id': 'a', 'enable': {'match': {}, 'else': 'true'}, 'host': '172.30.252.10', 'port': 7357,
                  'stages': {'data': True}, 'tempFailOnError': True, 'protocolVersion': 'v6', 'useTls': False,
                  'allowInvalidCerts': False, 'connectTimeout': 10000, 'commandTimeout': 30000, 'dataTimeout': 120000}
        client = self.Client([wanted])
        self.assertFalse(sb.virus_scan_filter(client, {}))
        client = self.Client([dict(wanted, tempFailOnError=False), dict(wanted, id='b')])
        self.assertTrue(sb.virus_scan_filter(client, {}))
        methods = [call[1] for call in client.calls if call[0] == 'x:MtaMilter/set']
        self.assertEqual(methods[0], {'destroy': ['b']})
        self.assertIs(methods[1]['update']['a']['tempFailOnError'], True)

    def test_accept_and_off(self):
        client = self.Client([])
        sb.virus_scan_filter(client, {'virus_scan': {'when_down': 'accept'}})
        self.assertIs(client.calls[-1][1]['create']['virus']['tempFailOnError'], False)
        client = self.Client([{'id': 'a', 'port': 7357}])
        self.assertTrue(sb.virus_scan_filter(client, {'virus_scan': {'enabled': False}}))
        self.assertEqual(client.calls[-1], ('x:MtaMilter/set', {'destroy': ['a']}))
        for bad in ({'when_down': 'maybe'}, {'host': 'clamav'}, {'port': 0}):
            with self.assertRaises(ValueError):
                sb.virus_scan_settings({'virus_scan': bad})

    def test_the_mail_server_joins_the_scanner_network(self):
        self.assertIn('scanner', stack('mail')['services']['stalwart']['networks'])


class Drive(unittest.TestCase):
    def test_every_upload_is_scanned_and_an_infected_one_deleted(self):
        ocis = stack('drive')['services']['ocis']
        env = ocis['environment']
        self.assertTrue(env['OCIS_ADD_RUN_SERVICES'].endswith('},antivirus'), 'the antivirus service always runs')
        self.assertEqual(env['ANTIVIRUS_SCANNER_TYPE'], 'clamav')
        self.assertEqual(env['ANTIVIRUS_CLAMAV_SOCKET'], 'tcp://clamav:3310')
        self.assertEqual(env['ANTIVIRUS_INFECTED_FILE_HANDLING'], 'delete')
        self.assertEqual(INPUTS['CI_DRIVE_OCIS_POSTPROCESSING_STEPS']['default'], 'virusscan')
        self.assertEqual(INPUTS['CI_DRIVE_OCIS_ANTIVIRUS_MAX_SCAN_SIZE']['default'], '100MB')
        self.assertIn('scanner', ocis['networks'])


class ScannerStack(unittest.TestCase):
    def setUp(self):
        self.compose = stack('scanner')
        self.clamav = self.compose['services']['clamav']

    def test_pinned_and_tracked(self):
        image = self.clamav['image']
        self.assertRegex(image, r'^clamav/clamav@sha256:[0-9a-f]{64}$')
        watch = json.loads((ROOT / 'deployment' / 'upstream-watch.json').read_text(encoding='utf-8'))
        self.assertEqual(watch['images'][image], '1.5.5')
        self.assertIn('clamav/clamav', watch['sources'])

    def test_not_root_no_ports_two_gib_internal(self):
        self.assertEqual(self.clamav['user'], '100:101')
        self.assertTrue(self.clamav['read_only'])
        self.assertEqual(self.clamav['cap_drop'], ['ALL'])
        self.assertEqual(self.clamav['ports'], [])
        self.assertEqual((self.clamav['mem_limit'], self.clamav['memswap_limit']), ('2g', '2g'))
        scanner = self.compose['networks']['scanner']
        self.assertIs(scanner['internal'], True)
        self.assertNotIn('external', scanner, 'the scanner stack is deployed first and creates the network')
        self.assertEqual(set(self.clamav['networks']), {'scanner', 'updates'})
        self.assertEqual(pr.isolation_problems(self.compose, 'scanner'), [])
        self.assertIn('healthcheck', self.clamav)

    def test_start_script_settings(self):
        script = (ROOT / 'integrations' / 'scanner' / 'start.sh').read_text(encoding='utf-8')
        for line in ('ConcurrentDatabaseReload no', 'TestDatabases no', 'OnInfected Reject', 'OnFail $ON_FAIL',
                     'StreamMaxLength ${MAX_SCAN_MB}M', 'TCPSocket 3310', 'AlertExceedsMax $ALERT_OVER_LIMIT',
                     'MaxScanSize ${MAX_TOTAL_MB}M', 'TemporaryDirectory $SCAN_TMP', 'SCAN_TMP=$DB/scan-tmp',
                     '[ "$FREE_MB" -ge "$MAX_TOTAL_MB" ] || fail'):
            self.assertIn(line, script)
        # /tmp is memory: a file as large as the limit would not fit there, with the signatures beside it.
        self.assertIn('clamav-db:/var/lib/clamav', self.clamav['volumes'])
        self.assertNotIn('\r', script)
        for name in ('CI_SCANNER_CLAMAV_MAX_SCAN_MB', 'CI_SCANNER_CLAMAV_UPDATE_CHECKS', 'CI_SCANNER_CLAMAV_ALERT_OVER_LIMIT',
                     'CI_SCANNER_CLAMAV_MAIL_WHEN_DOWN'):
            self.assertIn(name, INPUTS)

    def test_only_the_apps_that_hand_it_files_join_the_scanner_network(self):
        members = set()
        for path in sorted(STACKS.glob('*.compose.json')):
            project = path.name.split('.')[0]
            for name, service in json.loads(path.read_text(encoding='utf-8')).get('services', {}).items():
                if 'scanner' in (service.get('networks') or {}):
                    members.add((project, name))
        # Drive's editor bridge is on every network oCIS is on (NETWORK_PEERS, P57).
        self.assertEqual(members, pr.SCANNER_MEMBERS)
        refused = {'services': {'webmail': {'networks': {'default': {}, 'scanner': {}}}}}
        self.assertEqual(pr.isolation_problems(refused, 'mail'), ['mail/webmail may not join the scanner network'])
        self.assertTrue(pr.isolation_problems({'services': {'clamav': {'networks': {'scanner': {}, 'workspace': {}}}}},
                                              'scanner'))

    def test_only_the_erp_s_web_process_and_workers_join(self):
        erp = stack('erp')
        joined = {name for name, service in erp['services'].items() if 'scanner' in service['networks']}
        self.assertEqual(joined, {'backend', 'queue-short', 'queue-long'})
        self.assertTrue(erp['networks']['scanner']['external'], 'the scanner stack makes the network')
        # Frappe puts a cron job into the queue `default`; both workers take it.
        for name in ('queue-short', 'queue-long'):
            self.assertIn('default', erp['services'][name]['command'].split()[-1].split(','))

    def test_an_erp_without_the_scanner_names_no_network_that_is_not_there(self):
        for profile, left_out in (({'projects': ['erp', 'website']}, True), ({'projects': ['scanner', 'erp']}, False), ({}, False),
                                  ({'projects': ['erp'], 'scanner_network': 'shared-scanner'}, False)):
            with self.subTest(profile=profile):
                erp = stack('erp')
                self.assertEqual(pr.leave_scanner_out(erp, 'erp', profile), left_out)
                self.assertEqual('scanner' in json.dumps(erp).lower(), not left_out)
                self.assertEqual(set(erp['services']['backend']['networks']) - {'scanner'}, {'default', 'workspace'})
        self.assertFalse(pr.leave_scanner_out(stack('drive'), 'drive', {'projects': ['drive']}), 'Drive always scans')

    def test_nothing_else_answers_to_the_scanner_s_name(self):
        seen = []
        for path in sorted(STACKS.glob('*.compose.json')):
            project, compose = path.name.split('.')[0], json.loads(path.read_text(encoding='utf-8'))
            self.assertFalse([p for p in pr.isolation_problems(compose, project) if "scanner's name" in p], project)
            for name, service in compose.get('services', {}).items():
                if 'scanner' in (service.get('networks') or {}):
                    seen += [name, *((service['networks']['scanner'] or {}).get('aliases') or [])]
        self.assertEqual(sorted(set(seen)), sorted(set(seen) | {'clamav'}))
        others = [n for n in seen if n not in pr.SCANNER_NAMES]
        self.assertEqual(len(others), len(set(others)), 'every name on the scanner network means one container')
        for service in ({'networks': {'workspace': {'aliases': ['clamav']}}}, {'container_name': 'clamav'}):
            self.assertEqual(len(pr.isolation_problems({'services': {'x': service}}, 'chat')), 1)


class Settings(unittest.TestCase):
    def defaults(self, **changes):
        values = {name: spec['default'] for name, spec in INPUTS.items() if spec['kind'] == 'setting'}
        values.update(changes)
        return values

    def test_defaults_pass(self):
        pr.check_scanner_settings(self.defaults())

    def test_out_of_range_values_are_refused(self):
        for change in ({'CI_SCANNER_CLAMAV_MAX_SCAN_MB': '0'}, {'CI_SCANNER_CLAMAV_MAX_SCAN_MB': '2000'},
                       {'CI_SCANNER_CLAMAV_ALERT_OVER_LIMIT': 'maybe'},
                       {'CI_SCANNER_CLAMAV_UPDATE_CHECKS': '0'}, {'CI_SCANNER_CLAMAV_MAIL_WHEN_DOWN': 'drop'},
                       {'CI_SCANNER_CLAMAV_SUBNET': '8.8.8.0/24', 'CI_SCANNER_CLAMAV_ADDRESS': '8.8.8.10'},
                       {'CI_SCANNER_CLAMAV_ADDRESS': '172.30.252.1'}, {'CI_SCANNER_CLAMAV_ADDRESS': '10.1.1.1'},
                       {'CI_DRIVE_OCIS_ANTIVIRUS_MAX_SCAN_SIZE': '2GB'},
                       {'CI_DRIVE_OCIS_ANTIVIRUS_MAX_SCAN_SIZE': 'lots'},
                       {'CI_DRIVE_OCIS_POSTPROCESSING_STEPS': 'policies'},
                       {'CI_CHAT_CONFIGURE_VIRUS_SCAN': 'maybe'},
                       {'CI_DRIVE_OCIS_STORAGE_USERS_DATA_GATEWAY_URL': 'https://localhost:9200/data'},
                       {'CI_DRIVE_OCIS_STORAGE_USERS_DATA_GATEWAY_URL': 'http://drive.example.com/data'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                pr.check_scanner_settings(self.defaults(**change))

    def test_network_name(self):
        self.assertEqual(pr.scanner_network({'network': 'w'}), 'w-scanner')
        with self.assertRaises(ValueError):
            pr.scanner_network({'network': 'w', 'scanner_network': 'w'})


class Monitor(unittest.TestCase):
    NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)

    def test_fresh_signatures_and_a_listening_filter(self):
        self.assertEqual(scanner_probe.evaluate('ClamAV 1.5.5/27850/Wed Dec 16 08:22:00 2026\n', True, 48,
                                                self.NOW), [])

    def test_old_signatures_a_silent_daemon_and_a_closed_filter(self):
        self.assertEqual(scanner_probe.evaluate('ClamAV 1.5.5/27850/Sat Dec 12 08:22:00 2026', True, 48, self.NOW),
                         ['signatures older than 48 hours'])
        self.assertEqual(scanner_probe.evaluate('', False, 48, self.NOW),
                         ['scanning daemon not answering', 'mail filter not listening'])

    def test_range(self):
        with self.assertRaises(SystemExit):
            scanner_probe.main(['--max-age-hours', '1'])

    def test_down_when_no_container(self):
        with mock.patch.object(scanner_probe, 'find_container', side_effect=LookupError('scanner container not running')):
            with mock.patch('sys.stdout', new=__import__('io').StringIO()) as out:
                self.assertEqual(scanner_probe.main([]), 1)
        self.assertEqual(out.getvalue().strip(), 'DOWN Virus scanner (scanner container not running)')


if __name__ == '__main__':
    unittest.main()
