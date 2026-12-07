import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "integrations/headscale"


class HeadscaleModuleTest(unittest.TestCase):
    def test_image_is_pinned_by_version_and_digest(self):
        compose = (MODULE / "compose.yml").read_text(encoding="utf-8")
        self.assertRegex(compose, r"image: headscale/headscale:v\d+\.\d+\.\d+@sha256:[0-9a-f]{64}")

    def test_published_port_is_bound_to_one_required_address(self):
        compose = (MODULE / "compose.yml").read_text(encoding="utf-8")
        ports = re.findall(r'-\s+"([^"]+):8080"', compose)
        self.assertEqual(len(ports), 1)
        self.assertTrue(ports[0].startswith("${HEADSCALE_BIND:?"), ports[0])
        self.assertNotIn("0.0.0.0:", compose)

    def test_config_template_holds_no_secret_and_no_open_listener_outside_the_container(self):
        text = (MODULE / "config.yaml.template").read_text(encoding="utf-8")
        for needle in ("client_secret:", "password", "private_key:"):
            self.assertNotIn(needle, text)
        self.assertIn("client_secret_path", text)
        self.assertIn("metrics_listen_addr: 127.0.0.1", text)
        self.assertIn("grpc_allow_insecure: false", text)
        self.assertIn("v4: 100.100.0.0/16", text)

    def test_policy_denies_by_default_and_phones_cannot_reach_each_other(self):
        raw = (MODULE / "policy.hujson").read_text(encoding="utf-8")
        policy = json.loads(re.sub(r"^\s*//.*$", "", raw, flags=re.M))
        for rule in policy["acls"]:
            self.assertEqual(rule["action"], "accept")
        client_rules = [r for r in policy["acls"] if "tag:phone" in r["src"]]
        self.assertEqual(len(client_rules), 1)
        self.assertEqual(client_rules[0]["dst"], ["tag:server:443"])
        for tag in ("tag:admin", "tag:phone", "tag:thinclient", "tag:server"):
            self.assertIn(tag, policy["tagOwners"])


if __name__ == "__main__":
    unittest.main()


class HeadscaleIngressTests(unittest.TestCase):
    """P29: the control server is reachable under its own host on the test ingress, its API only from private networks."""

    def routes(self, **profile):
        sys.path.insert(0, str(ROOT / 'tools'))
        from prepare_ingress import prepare
        hosts = {name: ('test.example.net' if name == 'erp' else 'test-' + name + '.example.net')
                 for name in ['erp', 'sso', 'drive', 'office', 'mail', 'dms', 'respond', 'headscale']}
        return prepare(ROOT, dict({'hosts': hosts, 'ingress_prefix': 'isolated'}, **profile))['http']

    def test_without_the_server_address_there_is_no_route(self):
        http = self.routes()
        self.assertFalse([n for n in http['routers'] if 'headscale' in n])
        self.assertNotIn('isolated-headscale', http['services'])

    def test_the_server_is_public_but_its_api_and_swagger_page_are_private(self):
        http = self.routes(headscale_url='http://192.0.2.10:8085')
        main, api = http['routers']['isolated-headscale'], http['routers']['isolated-headscale-api']
        self.assertEqual(main['rule'], 'Host(`test-headscale.example.net`)')
        self.assertFalse(main.get('middlewares'))  # no sign-in gate: the clients speak their own protocol
        self.assertIn('PathPrefix(`/api`)', api['rule'])
        self.assertIn('PathPrefix(`/swagger`)', api['rule'])
        self.assertEqual(api['middlewares'], ['isolated-private-admin'])
        self.assertGreater(api['priority'], main['priority'])
        self.assertEqual(http['services']['isolated-headscale']['loadBalancer']['servers'][0]['url'], 'http://192.0.2.10:8085')
