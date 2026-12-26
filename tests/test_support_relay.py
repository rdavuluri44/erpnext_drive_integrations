"""The support relay's image, compose file and route (P198, P347). The program's own tests are in Go beside it."""
import ast
import json
import pathlib
import re
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
RELAY = ROOT / 'integrations' / 'support-relay'
TAG = 'tag:support-relay'


class Relay(unittest.TestCase):
    def test_the_image_has_a_pinned_base_no_shell_and_no_root(self):
        text = (RELAY / 'Dockerfile').read_text(encoding='utf-8')
        first, last = text.split('\nFROM scratch\n')
        self.assertRegex(first, r'FROM golang:[\d.]+-trixie@sha256:[0-9a-f]{64} AS build')
        go = re.search(r'golang:([\d.]+)-', first)[1]
        self.assertIn(f'\ngo {go}\n', (RELAY / 'go.mod').read_text(encoding='utf-8'), 'built with the version the tests use')
        self.assertIn('USER 65532:65532', last)
        self.assertIn('CMD ["/support-relay", "healthcheck"]', last)
        self.assertNotIn('RUN', last)

    def test_the_same_libraries_and_tags_as_the_clients_node(self):
        node, relay = ((p / 'go.mod').read_text(encoding='utf-8') for p in (ROOT / 'integrations/desktop-client/node', RELAY))
        for name in ('tailscale.com', 'github.com/coder/websocket'):
            pins = [re.search(r'^\s+' + re.escape(name) + r' (v\S+)', text, re.M)[1] for text in (node, relay)]
            self.assertEqual(*pins, name)
        # ts_omit_health stays out: without it the program never knows whether it is connected
        wanted = (ROOT / 'mobile-native/pn/tags.txt').read_text(encoding='utf-8').replace(',ts_omit_health', '')
        self.assertEqual((RELAY / 'tags.txt').read_text(encoding='utf-8'), wanted)

    def test_how_it_runs(self):
        service = yaml.safe_load((RELAY / 'compose.yml').read_text(encoding='utf-8'))['services']['support-relay']
        self.assertTrue(service['read_only'])
        self.assertEqual((service['user'], service['cap_drop'], service['security_opt']), ('65532:65532', ['ALL'], ['no-new-privileges:true']))
        self.assertNotIn('ports', service, 'reached through the proxy only')
        self.assertNotIn('network_mode', service)
        self.assertNotIn('privileged', service)
        self.assertTrue(service['mem_limit'] and service['pids_limit'])
        self.assertTrue(all(v.startswith('/run/support-relay/') for k, v in service['environment'].items() if k.endswith('_FILE')), 'keys come in files')

    def test_the_route(self):
        http = yaml.safe_load((ROOT / 'deployment/config/proxy/cloud-support-relay.yaml').read_text(encoding='utf-8'))['http']
        rule = http['routers']['cloud-support-relay']['rule']
        path = re.compile(re.search(r'PathRegexp\(`([^`]+)`\)', rule)[1])
        self.assertTrue(path.search('/support-relay/' + 'a' * 32))
        for other in ('/support-relay/', '/support-relay/' + 'a' * 33, '/x/support-relay/' + 'a' * 32, '/healthz', '/support-relay/' + 'A' * 32):
            self.assertFalse(path.search(other), other)
        self.assertEqual(http['routers']['cloud-support-relay']['middlewares'], ['cloud-support-relay-rate'])
        self.assertIn('rateLimit', http['middlewares']['cloud-support-relay-rate'])

    def test_one_name_for_the_call_the_key_and_the_tag(self):
        go = ''.join((RELAY / name).read_text(encoding='utf-8') for name in ('relay.go', 'main.go'))
        erp = (ROOT / 'erpnext_drive_integrations/support_help/relay_api.py').read_text(encoding='utf-8')
        self.assertIn("'X-Support-Relay-Key'", erp)
        self.assertIn('"X-Support-Relay-Key"', go)
        self.assertIn('erpnext_drive_integrations.support_help.relay_api.', go)
        self.assertIn(f'ownTag     = "{TAG}"', go)
        self.assertIn(f'RelayTag = "{TAG}"', (ROOT / 'integrations/desktop-client/node/support/support.go').read_text(encoding='utf-8'))
        policy = (ROOT / 'integrations/headscale/policy.hujson').read_text(encoding='utf-8')
        self.assertIn(f'"{TAG}": ["group:admins"]', policy)
        words = set(re.findall(r'"(\w+)": +true', go.split('var reasons')[1].split('}')[0]))
        codes = (ROOT / 'erpnext_drive_integrations/support_help/requests.py').read_text(encoding='utf-8')
        self.assertEqual(words, set(ast.literal_eval(re.search(r'^REASONS = (\(.+?\))', codes, re.M | re.S)[1])), 'the same reasons')
        self.assertIn('support-help', [m['id'] for m in json.loads((ROOT / 'modules.json').read_text(encoding='utf-8'))['modules']])


if __name__ == '__main__':
    unittest.main()
