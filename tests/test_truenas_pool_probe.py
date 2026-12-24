"""P255: the TrueNAS pool-space check for the admin's alert inbox. No network: a fake websocket client."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'integrations' / 'monitoring'))
import truenas_pool_probe as probe  # noqa: E402

GiB = 1 << 30
KEY = 'sample-read-only-key'


def pool(name, size_gib, used_gib):
    size, used = size_gib * GiB, used_gib * GiB
    return {'name': name, 'status': 'ONLINE', 'healthy': True, 'size': size, 'allocated': used, 'free': size - used}


class FakeClient:
    """Stands in for truenas_versions.Client: records the calls, answers like the NAS."""
    calls = []

    def __init__(self, sock, host, path, accept=True, pools=None):
        self.accept, self.pools = accept, pools
        FakeClient.calls.append(('connect', host, path))

    def call(self, method, *params):
        FakeClient.calls.append((method, params))
        if method == 'auth.login_with_api_key':
            return self.accept
        if method == 'pool.query':
            return self.pools
        raise AssertionError('unexpected call ' + method)


class FakeSocket:
    closed = False

    def close(self):
        self.closed = True


def run(argv, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = probe.main(argv, **kw)
    return code, out.getvalue()


class Thresholds(unittest.TestCase):
    def test_defaults_are_80_and_90(self):
        self.assertEqual(probe.thresholds({}), (80, 90))

    def test_limits_are_checked(self):
        for bad in ({'warning_percent': 49}, {'warning_percent': 96, 'critical_percent': 97},
                    {'critical_percent': 99}, {'warning_percent': 85, 'critical_percent': 85},
                    {'warning_percent': '80'}, {'critical_percent': True}):
            with self.assertRaises(probe.ConfigError, msg=bad):
                probe.thresholds(bad)
        self.assertEqual(probe.thresholds({'warning_percent': 50, 'critical_percent': 98}), (50, 98))


class Evaluate(unittest.TestCase):
    def test_below_warning_is_ok(self):
        code, lines = probe.evaluate([pool('vmpool', 460, 304), pool('tank', 1856, 537)], 80, 90)
        self.assertEqual(code, probe.OK)
        self.assertEqual(lines, ['OK tank 28.9% used (1.3 TiB free)', 'OK vmpool 66.1% used (156.0 GiB free)'])

    def test_warning_and_critical_lines(self):
        code, lines = probe.evaluate([pool('vmpool', 100, 85), pool('tank', 100, 10)], 80, 90)
        self.assertEqual(code, probe.WARNING)
        self.assertIn('DOWN vmpool 85.0% used (15.0 GiB free)', lines)
        code, lines = probe.evaluate([pool('vmpool', 100, 100), pool('tank', 100, 85)], 80, 90)
        self.assertEqual(code, probe.CRITICAL)
        self.assertIn('DOWN vmpool 100.0% used (0 B free)', lines)

    def test_a_pool_without_size_or_no_pools_cannot_be_checked(self):
        self.assertEqual(probe.evaluate([], 80, 90)[0], probe.CANNOT_CHECK)
        code, lines = probe.evaluate([{'name': 'vmpool', 'status': 'OFFLINE', 'size': None}, pool('tank', 100, 85)],
                                     80, 90)
        self.assertEqual(code, probe.CANNOT_CHECK)
        self.assertIn('DOWN vmpool (no size reported; pool status OFFLINE)', lines)


class ReadPools(unittest.TestCase):
    def setUp(self):
        FakeClient.calls = []

    def test_reads_with_the_key_and_closes(self):
        sock = FakeSocket()
        pools = probe.read_pools('wss://nas.example/api/current', KEY, 'ab', client=lambda s, h, p: FakeClient(
            s, h, p, pools=[pool('vmpool', 100, 50)]), connector=lambda url, pin: (sock, 'nas.example', '/api/current'))
        self.assertEqual(pools[0]['name'], 'vmpool')
        self.assertEqual([c[0] for c in FakeClient.calls], ['connect', 'auth.login_with_api_key', 'pool.query'])
        self.assertEqual(FakeClient.calls[1][1], (KEY,))
        self.assertTrue(sock.closed)

    def test_a_refused_key_stops_without_the_key_in_the_message(self):
        with self.assertRaises(probe.tv.TrueNASError) as caught:
            probe.read_pools('wss://nas.example/api/current', KEY, client=lambda s, h, p: FakeClient(s, h, p, False),
                             connector=lambda url, pin: (FakeSocket(), 'nas.example', '/api/current'))
        self.assertNotIn(KEY, str(caught.exception))


class Main(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name)
        (self.path / 'key').write_text(KEY + '\n')
        (self.path / 'profile.json').write_text(json.dumps({'truenas': {'url': 'wss://nas.example/api/current',
                                                                       'cert_sha256': 'ab'}}))

    def tearDown(self):
        self.dir.cleanup()

    def args(self, *extra):
        return ['--config', str(self.path / 'missing.json'), '--profile', str(self.path / 'profile.json'),
                '--key-file', str(self.path / 'key')] + list(extra)

    def test_reads_the_nas_from_the_profile_and_reports(self):
        seen = []

        def reader(url, key, pin):
            seen.append((url, key, pin))
            return [pool('vmpool', 100, 92)]
        code, out = run(self.args(), reader=reader)
        self.assertEqual(code, probe.CRITICAL)
        self.assertEqual(seen, [('wss://nas.example/api/current', KEY, 'ab')])
        self.assertIn('DOWN vmpool 92.0% used (8.0 GiB free)', out)
        self.assertNotIn(KEY, out)

    def test_config_thresholds_apply(self):
        (self.path / 'config.json').write_text(json.dumps({'warning_percent': 50, 'critical_percent': 95}))
        argv = self.args()
        argv[1] = str(self.path / 'config.json')
        code, out = run(argv, reader=lambda url, key, pin: [pool('vmpool', 100, 66)])
        self.assertEqual(code, probe.WARNING)
        self.assertIn('thresholds: warning 50%, critical 95%', out)

    def test_cannot_check_without_key_or_address_or_with_a_bad_config(self):
        code, out = run(self.args()[:-2] + ['--key-file', str(self.path / 'nokey')], reader=None)
        self.assertEqual((code, 'no TrueNAS API key file' in out), (probe.CANNOT_CHECK, True))
        (self.path / 'profile.json').write_text('{}')
        code, out = run(self.args(), reader=None)
        self.assertEqual((code, 'no TrueNAS address' in out), (probe.CANNOT_CHECK, True))
        (self.path / 'bad.json').write_text(json.dumps({'critical_percent': 99}))
        code, out = run(['--config', str(self.path / 'bad.json'), '--pools-json', 'x'], reader=None)
        self.assertEqual(code, probe.CANNOT_CHECK)
        self.assertTrue(out.startswith('DOWN TrueNAS pool check could not run (ConfigError'))

    def test_an_unreachable_nas_is_reported(self):
        def reader(url, key, pin):
            raise probe.tv.TrueNASError('the TrueNAS certificate does not match the pinned fingerprint')
        code, out = run(self.args(), reader=reader)
        self.assertEqual(code, probe.CANNOT_CHECK)
        self.assertIn('pinned fingerprint', out)

    def test_pools_from_a_file(self):
        (self.path / 'pools.json').write_text(json.dumps([pool('vmpool', 100, 81)]))
        code, out = run(['--pools-json', str(self.path / 'pools.json')], reader=None)
        self.assertEqual(code, probe.WARNING)
        self.assertIn('DOWN vmpool 81.0% used (19.0 GiB free)', out)

    def test_the_unit_maps_critical_exit_3(self):
        unit = (ROOT / 'integrations' / 'monitoring' / 'cloud-storage-pool-monitor.service').read_text()
        self.assertIn('--key storage-pool', unit)
        self.assertIn('--critical-exit %d ' % probe.CRITICAL, unit)
        self.assertIn('ImportCredential=upstream-watch.truenas-api-key', unit)


if __name__ == '__main__':
    unittest.main()
