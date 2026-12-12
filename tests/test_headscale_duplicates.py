"""P227 (owner, 12 December 2026: "go, narrow P227 to a and b"): one node connected from two machines at once is an
alert for the administrator; a short overlap after a reconnect is not."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'headscale'
spec = importlib.util.spec_from_file_location('duplicate_nodes', MODULE / 'duplicate_nodes.py')
dup = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(dup)

# The page as Headscale v0.29.8 serves it (seen on the test control server, 12 December 2026)
PAGE = ('=== Batcher Connected Nodes ===\n\nNode 19:\tconnected (1 connections)\n'
        'Node 22:\tconnected (2 connections)\nNode 23:\tdisconnected\n\nSummary: 2 connected, 3 total\n')


class Duplicates(unittest.TestCase):
    def test_setting_default_and_range(self):
        self.assertEqual(dup.DEFAULT_MINUTES, 5)
        self.assertEqual(dup.minutes_setting('2'), 2)
        for bad in ('1', '61', 'x', ''):
            with self.assertRaises(ValueError):
                dup.minutes_setting(bad)

    def test_the_page_gives_each_connected_node_and_its_connections(self):
        self.assertEqual(dup.connections(PAGE), {19: 1, 22: 2})
        self.assertEqual(dup.connections('Node 4:\tconnected (1 connection)\n'), {4: 1})
        self.assertEqual(dup.connections(''), {})

    def test_a_duplicate_alerts_only_when_it_lasts(self):
        state, lasting = dup.step({19: 1, 22: 2}, {}, 1000.0, 5)
        self.assertEqual(state, {22: 1000.0})
        self.assertEqual(lasting, [], 'a first reading with two is not yet an alert')
        state, lasting = dup.step({19: 1, 22: 2}, state, 1000.0 + 299, 5)
        self.assertEqual(lasting, [])
        state, lasting = dup.step({19: 1, 22: 3}, state, 1000.0 + 300, 5)
        self.assertEqual([n for n, _, _ in lasting], [22])

    def test_one_reading_with_one_connection_starts_the_count_again(self):
        state, _ = dup.step({22: 2}, {}, 0.0, 5)
        state, _ = dup.step({22: 1}, state, 120.0, 5)
        self.assertEqual(state, {}, 'a reconnect overlap ends: no alert')
        state, lasting = dup.step({22: 2}, state, 400.0, 5)
        self.assertEqual(lasting, [])

    def run_main(self, page, names, state_path, extra=()):
        def run(args, **kwargs):
            if args[:2] == ['docker', 'inspect']:
                return mock.Mock(returncode=0, stdout='4242\n')
            if args[0] == 'nsenter':
                return mock.Mock(returncode=0 if page is not None else 1, stdout=page or '')
            if args[:2] == ['docker', 'exec']:
                return mock.Mock(returncode=0, stdout=json.dumps(names))
            raise AssertionError(args)
        out = []
        with mock.patch.object(dup.subprocess, 'run', side_effect=run), \
                mock.patch('builtins.print', side_effect=lambda *a, **k: out.append(' '.join(map(str, a)))):
            code = dup.main(['--container', 'hs', '--state', str(state_path), *extra])
        return code, '\n'.join(out)

    def test_main_alerts_with_the_node_name_and_no_keys(self):
        state = Path(tempfile.mkdtemp()) / 'sub' / 'state.json'
        state.parent.mkdir()
        state.write_text(json.dumps({'22': 0.0}), encoding='utf-8')
        names = [{'id': 22, 'given_name': 'thinclient-c00481', 'node_key': 'nodekey:secret', 'machine_key': 'mkey:x'}]
        code, text = self.run_main(PAGE, names, state)
        self.assertEqual(code, 2)
        self.assertIn('node 22 (thinclient-c00481)', text)
        self.assertNotIn('nodekey', text)
        self.assertNotIn('mkey', text)

    def test_main_without_a_duplicate_passes_and_keeps_no_one(self):
        state = Path(tempfile.mkdtemp()) / 'state.json'
        code, text = self.run_main(PAGE.replace('(2 connections)', '(1 connections)'), [], state)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(state.read_text(encoding='utf-8')), {})

    def test_an_unreadable_page_is_a_failure_not_a_pass(self):
        code, _ = self.run_main(None, [], Path(tempfile.mkdtemp()) / 'state.json')
        self.assertEqual(code, 1)

    def test_it_never_changes_headscale(self):
        text = (MODULE / 'duplicate_nodes.py').read_text(encoding='utf-8')
        for verb in ("'expire'", "'delete'", "'rename'", "'tag'", "'move'"):
            self.assertNotIn(verb, text)

    def test_the_page_is_read_only_inside_the_container(self):
        self.assertTrue(dup.BATCHER_URL.startswith('http://127.0.0.1:9090/'))
        template = (MODULE / 'config.yaml.template').read_text(encoding='utf-8')
        self.assertIn('metrics_listen_addr: 127.0.0.1:9090', template)

    def test_units_run_every_minute_through_the_alert_sender(self):
        unit = (MODULE / 'systemd' / 'headscale-duplicate-nodes.service').read_text(encoding='utf-8')
        self.assertIn('send_alert.py run --if-configured --key headscale-duplicate-node', unit)
        self.assertIn('--severity critical', unit)
        self.assertIn('/opt/headscale/duplicate_nodes.py', unit)
        self.assertIn('OnUnitActiveSec=1min', (MODULE / 'systemd' / 'headscale-duplicate-nodes.timer')
                      .read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
