"""P72, P53: the alert sender every check uses. The ERP endpoint, the network and mail are faked; the wrapped checks
are small local Python commands."""
import contextlib
import io
import json
import socket
import ssl
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import send_alert as sa  # noqa: E402

TOKEN = 'secret-token-for-tests'
SENT, MAILS = [], []


class FakeConnection:
    """Records each POST; `status` or `error` decide the answer."""
    status, error = 200, None

    def __init__(self, host, address, port, timeout):
        self.target = (host, address, port, timeout)

    def request(self, method, path, body, headers):
        SENT.append({'method': method, 'path': path, 'body': json.loads(body), 'headers': headers, 'target': self.target})

    def getresponse(self):
        if FakeConnection.error:
            raise FakeConnection.error
        return types.SimpleNamespace(status=FakeConnection.status, read=lambda: b'{}')

    def close(self):
        pass


class FakeEnvironment:
    def send_mail(self, alert, subject, body):
        MAILS.append({'alert': alert, 'subject': subject, 'body': body})


sa.host_check.Environment = FakeEnvironment


class SenderTests(unittest.TestCase):
    def setUp(self):
        SENT.clear()
        MAILS.clear()
        FakeConnection.status, FakeConnection.error = 200, None
        self.dir = tempfile.TemporaryDirectory()
        base = Path(self.dir.name)
        (base / 'token').write_text(TOKEN + '\n')
        (base / 'host-checks.json').write_text(json.dumps({'alert': {
            'smtp_host': 'mail.example.com', 'smtp_port': 465, 'security': 'ssl', 'username': 'alerts@example.com',
            'password_file': str(base / 'mail-password'), 'sender': 'alerts@example.com', 'to': ['admin@example.com']}}))
        self.config = base / 'config.json'
        self.config.write_text(json.dumps({
            'url': 'https://erp.example.com/api/method/erpnext_drive_integrations.admin_alerts.api.report',
            'source': 'web', 'token_file': str(base / 'token'), 'host': 'web-1', 'address': '100.64.0.5',
            'fallback_mail': str(base / 'host-checks.json')}))

    def tearDown(self):
        self.dir.cleanup()

    def main(self, *argv):
        out, err, notes = io.BytesIO(), io.BytesIO(), io.StringIO()
        with contextlib.redirect_stderr(notes), contextlib.redirect_stdout(io.StringIO()) as printed:
            code = sa.main(['--config', str(self.config), *argv], FakeConnection, out, err)
        everything = out.getvalue().decode() + err.getvalue().decode() + notes.getvalue() + printed.getvalue()
        self.assertNotIn(TOKEN, everything)
        return code, out.getvalue().decode(), err.getvalue().decode(), notes.getvalue()

    def check(self, script):
        return ['--', sys.executable, '-c', script]

    def test_send_posts_json_with_the_token_header_to_the_address(self):
        code, *_ = self.main('send', '--key', 'disk', '--severity', 'warning', '--title', 'Disk 85%', '--detail', 'sda1')
        self.assertEqual(code, 0)
        sent = SENT[0]
        self.assertEqual((sent['method'], sent['path']), ('POST', '/api/method/erpnext_drive_integrations.admin_alerts.api.report'))
        self.assertEqual(sent['headers']['X-Alert-Token'], TOKEN)
        self.assertNotIn('Authorization', sent['headers'])
        self.assertEqual(sent['body'], {'source': 'web', 'key': 'disk', 'severity': 'warning', 'state': 'open',
                                        'title': 'Disk 85%', 'detail': 'sda1', 'host': 'web-1'})
        self.assertEqual(sent['target'], ('erp.example.com', '100.64.0.5', 443, 10.0))

    def test_run_success_resolves_and_passes_output_and_exit_code_through(self):
        code, out, err, _ = self.main('run', '--key', 'boot', '--title', 'Boot check',
                                      *self.check('import sys; print("all fine"); print("note", file=sys.stderr)'))
        self.assertEqual((code, out, err), (0, 'all fine\n', 'note\n'))
        self.assertEqual(SENT[0]['body']['state'], 'resolved')
        self.assertEqual(SENT[0]['body']['key'], 'boot')

    def test_run_failure_opens_with_the_marked_lines(self):
        script = ('print("checking"); print("2026-11-27 06:00:01 DOWN erp: HTTP 502"); print("ok mail");'
                  'print("FAIL backup: no snapshot"); raise SystemExit(1)')
        code, out, _, _ = self.main('run', '--key', 'boot', '--title', 'Boot check', *self.check(script))
        self.assertEqual(code, 1)
        self.assertIn('ok mail', out)
        body = SENT[0]['body']
        self.assertEqual((body['state'], body['severity']), ('open', 'critical'))
        self.assertEqual(body['detail'], '2026-11-27 06:00:01 DOWN erp: HTTP 502\nFAIL backup: no snapshot')

    def test_run_failure_without_marked_lines_sends_the_last_ten(self):
        code, *_ = self.main('run', '--key', 'k', '--title', 'T',
                             *self.check('[print("line", i) for i in range(15)]; raise SystemExit(3)'))
        self.assertEqual(code, 3)
        self.assertEqual(SENT[0]['body']['detail'].splitlines(), [f'line {i}' for i in range(5, 15)])

    def test_warn_exit_codes_map_to_warning(self):
        code, *_ = self.main('run', '--key', 'k', '--title', 'T', '--warn-exit', '2', '4',
                             *self.check('raise SystemExit(4)'))
        self.assertEqual((code, SENT[0]['body']['severity']), (4, 'warning'))
        code, *_ = self.main('run', '--key', 'k', '--title', 'T', '--warn-exit', '2', *self.check('raise SystemExit(5)'))
        self.assertEqual((code, SENT[1]['body']['severity']), (5, 'critical'))

    def test_critical_exit_codes_override_the_default_and_warn_exit(self):
        code, *_ = self.main('run', '--key', 'k', '--title', 'T', '--severity', 'warning', '--critical-exit', '2',
                             *self.check('raise SystemExit(2)'))
        self.assertEqual((code, SENT[0]['body']['severity']), (2, 'critical'))
        code, *_ = self.main('run', '--key', 'k', '--title', 'T', '--severity', 'warning', '--critical-exit', '2',
                             *self.check('raise SystemExit(1)'))
        self.assertEqual((code, SENT[1]['body']['severity']), (1, 'warning'))
        code, *_ = self.main('run', '--key', 'k', '--title', 'T', '--warn-exit', '3', '--critical-exit', '3',
                             *self.check('raise SystemExit(3)'))
        self.assertEqual(SENT[2]['body']['severity'], 'critical')

    def test_if_configured_still_reports_when_the_config_exists(self):
        code, *_ = self.main('run', '--if-configured', '--key', 'k', '--title', 'T', *self.check('raise SystemExit(1)'))
        self.assertEqual((code, SENT[0]['body']['state']), (1, 'open'))

    def test_if_configured_without_a_config_runs_the_command_unchanged(self):
        """A real process: send_alert.py replaces itself with the check, so the output and exit code are the check's
        and the sender adds nothing."""
        import subprocess
        missing = Path(self.dir.name) / 'absent.json'
        script = 'import sys; print("checked"); print("DOWN x", file=sys.stderr); raise SystemExit(3)'
        result = subprocess.run([sys.executable, str(ROOT / 'tools/send_alert.py'), '--config', str(missing), 'run',
                                 '--if-configured', '--key', 'k', '--title', 'T', '--', sys.executable, '-c', script],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.stderr, 'DOWN x\n')
        self.assertEqual(result.stdout, 'checked\n')
        self.assertNotIn('send_alert', result.stdout + result.stderr)
        without = subprocess.run([sys.executable, str(ROOT / 'tools/send_alert.py'), '--config', str(missing), 'run',
                                  '--key', 'k', '--title', 'T', '--', sys.executable, '-c', 'pass'],
                                 capture_output=True, text=True, timeout=60)
        self.assertEqual(without.returncode, 0)
        self.assertIn('cannot read the config', without.stderr)  # without the flag a missing config is reported

    def test_if_configured_with_a_missing_command_exits_127(self):
        missing = Path(self.dir.name) / 'absent.json'
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            code = sa.main(['--config', str(missing), 'run', '--if-configured', '--key', 'k', '--title', 'T', '--',
                            str(Path(self.dir.name) / 'no-such-check')])
        self.assertEqual(code, 127)
        self.assertIn('ERROR cannot run', out.getvalue())
        self.assertEqual(SENT, [])

    def test_detail_lines_and_length_are_capped(self):
        script = '[print("ERROR " + "x" * 300) for i in range(30)]; raise SystemExit(1)'
        self.main('run', '--key', 'k', '--title', 'T' * 200, *self.check(script))
        body = SENT[0]['body']
        self.assertEqual(len(body['title']), 140)
        self.assertLessEqual(len(body['detail']), 2000)
        self.assertTrue(all(len(line) <= 200 for line in body['detail'].splitlines()))

    def test_unreachable_inbox_mails_a_critical_alert_directly(self):
        FakeConnection.error = socket.timeout('timed out')
        code, _, _, notes = self.main('send', '--key', 'erp', '--severity', 'critical', '--title', 'ERP down')
        self.assertEqual(code, 0)
        self.assertEqual(MAILS[0]['subject'], '[Alert, ERP unreachable] ERP down')
        self.assertEqual(MAILS[0]['alert']['smtp_host'], 'mail.example.com')
        self.assertIn('mailed the alert directly', notes)
        FakeConnection.error, FakeConnection.status = None, 502
        self.assertEqual(self.main('send', '--key', 'erp', '--severity', 'critical', '--title', 'ERP down')[0], 0)
        self.assertEqual(len(MAILS), 2)

    def test_no_fallback_for_warnings_resolves_or_refusals(self):
        FakeConnection.error = ConnectionRefusedError()
        self.assertEqual(self.main('send', '--key', 'k', '--severity', 'warning', '--title', 'T')[0], 1)
        self.assertEqual(self.main('send', '--key', 'k', '--severity', 'critical', '--title', 'T', '--resolved')[0], 1)
        code, *_ = self.main('run', '--key', 'k', '--title', 'T', *self.check('pass'))
        self.assertEqual(code, 0)  # a resolve that cannot be delivered does not change the check's result
        FakeConnection.error, FakeConnection.status = None, 403
        self.assertEqual(self.main('send', '--key', 'k', '--severity', 'critical', '--title', 'T')[0], 1)
        self.assertEqual(MAILS, [])

    def test_failed_fallback_still_reports_and_keeps_the_exit_code(self):
        FakeConnection.error = OSError('no route')
        original = FakeEnvironment.send_mail
        FakeEnvironment.send_mail = lambda self, alert, subject, body: (_ for _ in ()).throw(OSError('smtp down'))
        try:
            code, _, _, notes = self.main('run', '--key', 'k', '--title', 'T', *self.check('raise SystemExit(2)'))
        finally:
            FakeEnvironment.send_mail = original
        self.assertEqual(code, 2)
        self.assertIn('fallback mail failed', notes)


SENDER = ['/usr/bin/python3', '/opt/cloud-alerts/send_alert.py']
# Stage 2 (P72): each check's unit runs its original command, unchanged, through the sender.
# unit file: (original command, key, severity, warning exit codes, critical exit codes)
UNITS = {
    'integrations/monitoring/cloud-https-monitor.service': (
        '/usr/bin/python3 /opt/cloud-monitoring/https_probe.py /etc/cloud-monitoring/targets.json',
        'https-probe', 'critical', [], []),
    'integrations/monitoring/cloud-backup-monitor.service': (
        '/usr/bin/python3 /opt/cloud-monitoring/job_probe.py Backup /var/lib/cloud-backup/last-run.json '
        '/var/lib/cloud-backup/last-success.json succeeded 26', 'backup', 'critical', [], []),
    'integrations/monitoring/cloud-restore-drill-monitor.service': (
        '/usr/bin/python3 /opt/cloud-monitoring/job_probe.py Restore-drill /var/lib/cloud-backup-drill/last-drill.json '
        '/var/lib/cloud-backup-drill/last-drill.json passed 192', 'restore-drill', 'warning', [], []),
    'deployment/drift-check.service.example': (
        '/usr/bin/python3 /opt/cloud-drift-check/repository/tools/drift_check.py '
        '--config /etc/cloud-drift-check/config.json', 'drift', 'critical', [2], []),
    'integrations/onlyoffice/editor-safety.service.example': (
        '/usr/bin/python3 /opt/cloud-integrations/repository/tools/editor_safety.py '
        '--config /etc/cloud-editor-safety/config.json watch', 'editor-safety', 'critical', [], []),
    'deployment/upstream-watch.service.example': (
        '/usr/bin/python3 /opt/upstream-watch/repository/tools/upstream_watch.py --source /opt/upstream-watch/repository '
        '--profile /etc/upstream-watch/profile.json --output /var/lib/upstream-watch '
        '--github-token-file ${CREDENTIALS_DIRECTORY}/github-token '
        '--truenas-key-file ${CREDENTIALS_DIRECTORY}/upstream-watch.truenas-api-key', 'upstream-watch', 'warning', [3], [1, 2]),
    'deployment/alert-watch.service.example': (
        '/usr/bin/timeout 90 /usr/bin/python3 /opt/cloud-alerts/alert_watch_host.py PROJECT SITE', 'alert-watch-run',
        'critical', [], []),
}


def unit_run(text):
    """The sender arguments of a unit's one ExecStart line, parsed as the sender parses them."""
    import shlex
    lines = [line for line in text.splitlines() if line.startswith('ExecStart=')]
    assert len(lines) == 1, lines
    words = shlex.split(lines[0][len('ExecStart='):])
    assert words[:2] == SENDER, words[:2]
    args = sa.parser().parse_args(words[2:])
    return args, words[words.index('--') + 1:]


class UnitWiringTests(unittest.TestCase):
    def test_every_check_unit_wraps_its_original_command(self):
        for path, (original, key, severity, warn, critical) in UNITS.items():
            with self.subTest(path):
                text = (ROOT / path).read_text()
                args, command = unit_run(text)
                self.assertEqual(command, original.split())
                self.assertEqual(args.command, 'run')
                # a host without /etc/cloud-alerts keeps working; the phone alert watch (P351) must report or fail
                self.assertEqual(args.if_configured, path != 'deployment/alert-watch.service.example')
                self.assertEqual((args.key, args.severity, args.warn_exit, args.critical_exit),
                                 (key, severity, warn, critical))
                self.assertTrue(args.title and '"' not in args.title)
                self.assertNotIn('PrivateNetwork=yes', text)  # the sender needs the network
                if 'DynamicUser=yes' in text:                # the token is 0640 root:cloud-alerts
                    self.assertIn('SupplementaryGroups=cloud-alerts', text)

    def test_both_steps_of_the_upstream_copies_job_report(self):
        """P124 has two steps: a failed copy must not stop the RustFS copy ("-"), and each reports on its own key."""
        import shlex
        text = (ROOT / 'deployment/upstream-copies.service.example').read_text()
        lines = [line for line in text.splitlines() if line.startswith('ExecStart=')]
        self.assertEqual(len(lines), 2)
        for line, prefix, key, first in [(lines[0], '-', 'upstream-copies', '/usr/bin/python3'),
                                         (lines[1], '+', 'upstream-copies-sync', '/bin/sh')]:
            self.assertTrue(line.startswith('ExecStart=' + prefix), line)
            words = shlex.split(line[len('ExecStart=') + 1:])
            self.assertEqual(words[:2], SENDER)
            args = sa.parser().parse_args(words[2:])
            self.assertEqual((args.command, args.if_configured, args.key, args.severity), ('run', True, key, 'warning'))
            self.assertEqual(words[words.index('--') + 1], first)
        self.assertIn('upstream_copies.py --source /opt/upstream-watch/repository', lines[0])
        self.assertIn('s3 sync /store s3://upstream-copies', lines[1])
        self.assertIn('SupplementaryGroups=cloud-alerts', text)

    def test_example_config_is_neutral_and_loads(self):
        path = ROOT / 'deployment/cloud-alerts.example.json'
        config = sa.load_config(path)
        self.assertEqual(urllib_path(config['url']), '/api/method/erpnext_drive_integrations.admin_alerts.api.report')
        self.assertEqual(config['token_file'], '/etc/cloud-alerts/token')
        self.assertIn('example.com', config['url'])
        self.assertTrue(config['address'].startswith('100.'))  # a tailnet address, never the public one
        self.assertNotIn('token', config)                       # only the path to the token file


def urllib_path(url):
    import urllib.parse
    return urllib.parse.urlsplit(url).path


class AddressConnectionTests(unittest.TestCase):
    def test_connects_to_the_address_and_verifies_the_url_host(self):
        calls = {}

        class Context:
            verify_mode, check_hostname = ssl.CERT_REQUIRED, True

            def wrap_socket(self, raw, server_hostname):
                calls['wrap'] = (raw, server_hostname)
                return 'tls'

        original = sa.socket.create_connection
        sa.socket.create_connection = lambda address, timeout, source=None: calls.setdefault('connect', address) and 'raw'
        try:
            conn = sa.AddressHTTPSConnection('erp.example.com', '100.64.0.5', 443, timeout=5, context=Context())
            conn.connect()
        finally:
            sa.socket.create_connection = original
        self.assertEqual(calls['connect'], ('100.64.0.5', 443))
        self.assertEqual(calls['wrap'], ('raw', 'erp.example.com'))
        self.assertEqual(conn.sock, 'tls')

    def test_default_context_verifies_certificates(self):
        conn = sa.AddressHTTPSConnection('erp.example.com', '100.64.0.5', 443, timeout=5)
        self.assertEqual(conn.context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(conn.context.check_hostname)

    def test_config_must_use_https(self):
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as handle:
            json.dump({'url': 'http://erp.example.com/x', 'source': 's', 'token_file': '/nonexistent'}, handle)
        with self.assertRaises(ValueError):
            sa.load_config(handle.name)
        Path(handle.name).unlink()


if __name__ == '__main__':
    unittest.main()
