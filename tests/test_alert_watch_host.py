"""P351: the host side of the phone alert watch (tools/alert_watch_host.py), with a fake docker."""
import contextlib
import datetime
import io
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import alert_watch_host as host  # noqa: E402

NOW = datetime.datetime(2026, 12, 21, 10, 0, tzinfo=datetime.timezone.utc)
PROJECT, SITE = 'erp-r1', 'erp.example.com'


class Docker:
    def __init__(self, names=('backend-r1-abc',), started='2026-12-21T09:00:00.123456789Z', health='healthy',
                 out='"ok"', code=0):
        self.names, self.state, self.out, self.code, self.calls = names, f'{started}|{health}', out, code, []

    def __call__(self, *args, timeout=110):
        self.calls.append(args)
        if args[0] == 'ps':
            return types.SimpleNamespace(stdout='\n'.join(self.names), returncode=0)
        if args[0] == 'inspect':
            return types.SimpleNamespace(stdout=self.state + '\n', returncode=0)
        if self.out is TimeoutError:
            raise subprocess.TimeoutExpired(args, timeout)
        return types.SimpleNamespace(stdout=self.out, returncode=self.code)


STATE_DIR = tempfile.TemporaryDirectory()   # removed when the run ends
STATE = STATE_DIR.name


def run(docker, uptime=10 ** 5, argv=(PROJECT, SITE), now=NOW):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        code = host.main(list(argv), run=docker, host_uptime=lambda: uptime, now=now, state=STATE)
    return code, out.getvalue().strip()


class HostTests(unittest.TestCase):
    def test_the_check_word_is_passed_and_bench_output_never(self):
        for out, word in (('"ok"', 'ok'), ('"stuck"', 'stuck'), ('"paused"', 'paused'), ('noise\n"off"', 'off')):
            self.assertEqual(run(Docker(out=out)), (0, word))
        docker = Docker(out='Traceback\n  site erp.example.com on host-7\nRuntimeError: mail', code=1)
        code, printed = run(docker)
        self.assertEqual((code, printed), (1, 'ERROR the phone alert watch could not run (exit 1)'))
        self.assertEqual(docker.calls[-1], ('exec', 'backend-r1-abc', 'timeout', '65', 'bench', '--site', SITE, 'execute',
                                            host.METHOD))   # bench itself ends in the container too
        self.assertLess(8 + 8 + host.INNER + 5, 90)            # ps + inspect + exec inside the unit's timeout 90
        self.assertEqual(run(Docker(out=TimeoutError)), (1, 'ERROR docker did not answer in time'))

    def test_only_the_stacks_own_backend_service_and_exactly_one(self):
        docker = Docker()
        self.assertEqual(run(docker), (0, 'ok'))
        self.assertEqual(docker.calls[0], ('ps', '--filter', 'label=com.docker.compose.project=erp-r1', '--filter',
                                           'label=com.docker.compose.service=backend', '--filter',
                                           'label=com.docker.compose.oneoff=False', '--format', '{{.Names}}'))
        code, printed = run(Docker(names=('backend-r1-abc', 'backend-r1-def')))
        self.assertEqual((code, printed), (1, 'ERROR more than one ERP backend container in the stack'))
        for bad in (('Erp R1', SITE), (PROJECT, 'erp example'), ('-x', SITE), (PROJECT,), ('erp;rm', SITE)):
            self.assertEqual(run(Docker(), argv=bad)[0], 2, bad)

    def test_docker_that_hangs_is_one_error_line(self):
        def hung(*args, timeout=10):
            raise subprocess.TimeoutExpired(args, timeout)
        self.assertEqual(run(hung), (1, 'ERROR docker did not answer in time'))

    def test_after_a_reboot_or_redeploy_it_waits_ten_minutes_for_the_backend(self):
        self.assertEqual(run(Docker(names=()), uptime=900), (0, 'starting'))        # booting: no container yet
        run(Docker())                                                              # back: forgotten
        # a compose recreate: gone at 10:00, back within minutes; gone for 15 minutes is an error
        for minutes, answer in ((0, (0, 'starting')), (10, (0, 'starting')),
                                (16, (1, 'ERROR no running ERP backend container in the stack'))):
            self.assertEqual(run(Docker(names=()), uptime=3600, now=NOW + datetime.timedelta(minutes=minutes)),
                             answer, minutes)
        self.assertEqual(run(Docker(), now=NOW + datetime.timedelta(minutes=17)), (0, 'ok'))
        self.assertEqual(run(Docker(names=()), uptime=3600, now=NOW + datetime.timedelta(minutes=18)), (0, 'starting'))
        for minutes, answer in ((2, 'starting'), (9, 'starting'), (11, 'ok')):      # a deploy recreated it
            started = (NOW - datetime.timedelta(minutes=minutes)).strftime('%Y-%m-%dT%H:%M:%S.123Z')
            docker = Docker(started=started)
            self.assertEqual(run(docker), (0, answer), minutes)
            self.assertEqual(bool([c for c in docker.calls if c[0] == 'exec']), answer == 'ok')
        self.assertEqual(run(Docker(health='starting')), (0, 'starting'))
        self.assertEqual(run(Docker(health='unhealthy')), (0, 'starting'))
        self.assertEqual(run(Docker(health='')), (0, 'ok'))                         # no health check defined
        self.assertEqual(run(Docker(started='garbage'))[0], 1)

    def test_a_backend_that_keeps_restarting_or_stays_unhealthy_is_an_error_after_25_minutes(self):
        """Owner's re-review of #470: never `starting` for ever, or a dead scheduler behind it is never reported."""
        error = (1, 'ERROR the ERP backend container has not been ready for 25 minutes')
        def at(minutes, **kw):
            return run(Docker(**kw), now=NOW + datetime.timedelta(minutes=minutes))
        loop = lambda m: (NOW + datetime.timedelta(minutes=m - 2)).strftime('%Y-%m-%dT%H:%M:%S.1Z')  # up 2 minutes
        for minutes in (0, 10, 20, 24):
            self.assertEqual(at(minutes, started=loop(minutes)), (0, 'starting'), minutes)
        self.assertEqual(at(26, started=loop(26)), error)
        self.assertEqual(at(31, started=loop(31)), error)       # every run fails until it is ready
        self.assertEqual(at(40), (0, 'ok'))                     # ready: forgotten
        self.assertEqual(at(41, health='unhealthy'), (0, 'starting'))
        self.assertEqual(at(65, health='unhealthy'), (0, 'starting'))
        self.assertEqual(at(67, health='unhealthy'), error)
        # a mark left from before a reboot counts from now, not from then
        later = NOW + datetime.timedelta(minutes=200)
        self.assertEqual(run(Docker(health='starting'), now=later, uptime=60), (0, 'starting'))
        self.assertEqual(run(Docker(), now=later), (0, 'ok'))

    def test_a_mark_from_the_future_or_without_a_zone_counts_from_now(self):
        """Recheck of 3569c22a6: a clock that was ahead, or a hand-edited file, never keeps `starting` or crashes."""
        import os
        path = os.path.join(STATE, 'backend-unready-since')
        for bad in ((NOW + datetime.timedelta(hours=5)).isoformat(), '2026-12-21T09:00:00', 'garbage'):
            with open(path, 'w', encoding='ascii') as f:
                f.write(bad)
            self.assertEqual(host.first_seen('backend-unready-since', NOW, STATE, boot=10 ** 5), NOW, bad)
            with open(path, encoding='ascii') as f:
                self.assertEqual(f.read(), NOW.isoformat(), bad)
        with open(path, 'w', encoding='ascii') as f:                     # a minute ahead is within the slack
            f.write((NOW + datetime.timedelta(minutes=1)).isoformat())
        self.assertEqual(host.first_seen('backend-unready-since', NOW, STATE, boot=10 ** 5),
                         NOW + datetime.timedelta(minutes=1))
        host.first_seen('backend-unready-since', NOW, STATE, found=True)

    def test_a_restart_loop_that_drops_out_of_docker_ps_stays_caught(self):
        """Coordinator's decision on the recheck: a missing backend keeps the not-ready mark."""
        loop = lambda m: (NOW + datetime.timedelta(minutes=m - 1)).strftime('%Y-%m-%dT%H:%M:%S.1Z')
        at = lambda m, **kw: run(Docker(**kw), now=NOW + datetime.timedelta(minutes=m))
        for minutes in (0, 10, 20):
            self.assertEqual(at(minutes, started=loop(minutes)), (0, 'starting'))
            self.assertEqual(at(minutes + 2, names=()), (0, 'starting'))   # restarting: not listed this run
        self.assertEqual(at(26, started=loop(26)),
                         (1, 'ERROR the ERP backend container has not been ready for 25 minutes'))
        self.assertEqual(at(40), (0, 'ok'))

    def test_the_timer_waits_ten_minutes_after_boot_and_never_catches_up_at_boot(self):
        timer = (ROOT / 'deployment/alert-watch.timer.example').read_text().splitlines()
        self.assertIn('OnBootSec=10min', timer)
        self.assertIn('OnUnitActiveSec=5min', timer)
        self.assertFalse([line for line in timer if line.startswith(('Persistent=', 'OnCalendar='))])

    def test_the_unit_is_hardened(self):
        text = (ROOT / 'deployment/alert-watch.service.example').read_text()
        for line in ('NoNewPrivileges=yes', 'ProtectSystem=strict', 'ProtectHome=read-only', 'PrivateTmp=yes',
                     'StateDirectory=alert-watch', 'Wants=network-online.target'):
            self.assertIn(line, text.splitlines())
        command = [line for line in text.splitlines() if line.startswith('ExecStart=')][0]
        self.assertNotIn('--if-configured', command)        # a watch that cannot report must not run quietly
        self.assertIn('-- /usr/bin/timeout 90 /usr/bin/python3 /opt/cloud-alerts/alert_watch_host.py', command)


if __name__ == '__main__':
    unittest.main()
