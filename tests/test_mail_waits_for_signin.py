import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICE = json.loads((ROOT / 'deployment/stacks/mail.compose.json').read_text())['services']['stalwart']
SCRIPT = SERVICE['entrypoint'][2].replace('$$', '$')


@unittest.skipUnless(shutil.which('sh') and os.name == 'posix', 'needs a POSIX shell')
class MailWaitsForSignIn(unittest.TestCase):
    """P57: the mail server sets up its sign-in directory once, at start. It must not start before the sign-in service
    answers; if it has to (mail must flow), it restarts once the service is back."""

    def start(self, failures, wait):
        with tempfile.TemporaryDirectory() as folder:
            box = Path(folder)
            (box / 'count').write_text('0')
            tools = {
                'curl': 'n=$(cat "$BOX/count"); echo $((n + 1)) > "$BOX/count"; [ "$n" -ge ' + str(failures) + ' ]',
                'sleep': '/bin/sleep 0.05',
                'stalwart': 'echo "started after $(cat "$BOX/count") asks"; /bin/sleep 3; echo "still running"',
            }
            for name, body in tools.items():
                path = box / name
                path.write_text('#!/bin/sh\n' + body + '\n')
                path.chmod(path.stat().st_mode | stat.S_IEXEC)
            script = SCRIPT.replace('/usr/local/bin/stalwart --config /etc/stalwart/config.json', str(box / 'stalwart'))
            env = dict(os.environ, BOX=folder, PATH=folder + os.pathsep + os.environ['PATH'],
                       MAIL_SIGNIN_ISSUER_URL='https://sso.example.com/application/o/office-mail/',
                       MAIL_SIGNIN_WAIT_SECONDS=str(wait))
            done = subprocess.run(['sh', '-c', script], env=env, capture_output=True, text=True, timeout=30)
            return done.returncode, done.stdout

    def test_waits_until_the_service_answers(self):
        code, out = self.start(failures=3, wait=300)
        self.assertEqual(code, 0)
        self.assertIn('started after 5 asks', out)
        self.assertIn('still running', out)

    def test_starts_anyway_and_restarts_when_the_service_returns(self):
        code, out = self.start(failures=6, wait=10)
        self.assertIn('starting without it', out)
        self.assertIn('restarting the mail server', out)
        self.assertNotEqual(code, 0)


class Definition(unittest.TestCase):
    def test_issuer_and_wait_are_set(self):
        env = SERVICE['environment']
        self.assertIn('CI_MAIL_WEBMAIL_OAUTH_ISSUER_URL', env['MAIL_SIGNIN_ISSUER_URL'])
        self.assertEqual(env['MAIL_SIGNIN_WAIT_SECONDS'], '300')
        self.assertEqual(SERVICE['restart'], 'unless-stopped')


if __name__ == '__main__':
    unittest.main()
