"""The support relay's image, compose file and route (P198, P347). The program's own tests are in Go beside it."""
import ast
import ipaddress
import json
import pathlib
import re
import sys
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
        good = f"/support-relay/{'a' * 32}/1-{'b' * 64}-{'c' * 64}"
        self.assertTrue(path.search(good))
        for other in ('/support-relay/', '/support-relay/' + 'a' * 32, '/x' + good, good + 'd', good + '/x', '/healthz', good.upper()):
            self.assertFalse(path.search(other), other)
        self.assertEqual(http['routers']['cloud-support-relay']['middlewares'], ['cloud-support-relay-private'])
        self.assertEqual(http['middlewares']['cloud-support-relay-private'], {'ipAllowList': {'sourceRange': ['192.0.2.10/32']}},
                         'refuses everyone until the private network\'s range is put in')
        self.assertNotIn('rateLimit', str(http), 'thin clients share the gate\'s address: one would use it up for all')

    def test_the_test_sites_route_takes_private_addresses_only(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        from prepare_ingress import prepare
        profile = {'hosts': {name: f'{name}.example.net' for name in ('erp', 'sso', 'drive', 'office', 'mail', 'dms', 'respond')}, 'ingress_prefix': 'x'}
        self.assertNotIn('x-cloud-support-relay', prepare(ROOT, profile)['http']['routers'])
        http = prepare(ROOT, dict(profile, support_relay=True, relay_target='100.64.0.20', proxy_protocol_trusted_ips=['100.64.0.20']))['http']
        router = http['routers']['x-cloud-support-relay']
        self.assertIn('Host(`erp.example.net`)', router['rule'])
        self.assertEqual(router['middlewares'], ['x-cloud-support-relay-private', 'x-alt-svc-clear'])
        self.assertIn(router['service'], http['services'])
        self.assertGreater(router['priority'], http['routers']['x-erp']['priority'])
        ranges = [ipaddress.ip_network(each) for each in http['middlewares']['x-cloud-support-relay-private']['ipAllowList']['sourceRange']]

        def passes(address):
            return any(ipaddress.ip_address(address) in each for each in ranges)
        # ERP Desktop reaches the Desk's name over the private network, from its node's own address (`hosts`).
        config = (ROOT / 'integrations/headscale/render.py').read_text(encoding='utf-8')
        nodes = ipaddress.ip_network(re.search(r"'prefix_v4', '([\d./]+)'", config)[1])
        self.assertTrue(passes(nodes[5]) and passes(nodes[-2]))
        for outside in ('203.0.113.7', '192.168.1.20', '172.18.0.1', '100.64.0.20'):
            self.assertFalse(passes(outside), outside)
        # A thin client comes from the gate's address, for the relay's own name only.
        http = prepare(ROOT, dict(profile, support_relay={'host': 'help.example.net', 'gates': ['172.18.0.1']}))['http']
        self.assertTrue(http['routers']['x-cloud-support-relay']['rule'].startswith('Host(`help.example.net`) && PathRegexp'))
        self.assertEqual([name for name, each in http['routers'].items() if 'help.example.net' in each['rule']], ['x-cloud-support-relay'])
        self.assertEqual(http['middlewares']['x-cloud-support-relay-private']['ipAllowList']['sourceRange'][-1], '172.18.0.1/32')
        self.assertEqual([name for name, each in http['middlewares'].items() if '172.18.0.1' in str(each)], ['x-cloud-support-relay-private'])
        for bad in ({'host': 'help.example.net', 'gates': ['0.0.0.0/0']}, {'gates': ['172.18.0.1']}, {'host': 'erp.example.net'},
                    {'host': 'help.example.net`) || Host(`x'}):
            with self.assertRaises(ValueError):
                prepare(ROOT, dict(profile, support_relay=bad))

    def test_one_thin_client_cannot_use_up_the_gate(self):
        conf = (ROOT / 'integrations/headscale/signin-gate-nginx.conf').read_text(encoding='utf-8')
        places = int(re.search(r'worker_connections (\d+);', conf)[1]) // 2      # a client's and the proxy's side
        self.assertIn('limit_conn_zone $binary_remote_addr zone=device:1m;', conf)
        self.assertLessEqual(int(re.search(r'limit_conn device (\d+);', conf)[1]) * 10, places)
        self.assertGreater(int(re.search(r'proxy_timeout (\d+)s;', conf)[1]), 20, 'the relay sends something every 20 seconds')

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
