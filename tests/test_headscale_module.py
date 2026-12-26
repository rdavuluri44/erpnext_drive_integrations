import json
import re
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
        self.assertEqual(client_rules, [{"action": "accept", "src": ["tag:phone"], "dst": ["tag:erp:443"]}],
                         "P241: phones reach the ERP only, on 443")
        self.assertEqual([r for r in policy["acls"] if r["src"] == ["tag:thinclient"]][0]["dst"], ["tag:server:443"])
        self.assertEqual(policy["tagOwners"]["tag:erp"], ["group:admins"])
        # P308 (owner, 20 December 2026): LocalSend between thin clients only, on its port only.
        to_thin = [r for r in policy["acls"] if any(d.startswith("tag:thinclient:") for d in r["dst"])
                   and r["src"] == ["tag:thinclient"]]
        self.assertEqual(to_thin, [{"action": "accept", "src": ["tag:thinclient"], "dst": ["tag:thinclient:53317"]}])
        self.assertFalse([d for r in policy["acls"] if r["src"] in (["tag:phone"], ["tag:erp"])
                          for d in r["dst"] if d.startswith("tag:thinclient")])
        # P374: a server reaches a thin client only by the signed nudge, one UDP datagram to its LocalSend port
        self.assertEqual([r for r in policy["acls"] if r["src"] == ["tag:server"]
                          and any(d.startswith("tag:thinclient") for d in r["dst"])],
                         [{"action": "accept", "src": ["tag:server"], "proto": "udp", "dst": ["tag:thinclient:53317"]}])
        self.assertEqual(sorted(d for r in policy["acls"] if r["src"] == ["tag:thinclient"] for d in r["dst"]),
                         ["tag:desktopclient:53317", "tag:erp:7882", "tag:server:443", "tag:signin-gate:443", "tag:thinclient:53317"])
        # P140 (owner, 25 December 2026): calls run only over the private network: UDP to the call server's one port, on
        # the ERP's node; the server's own check that it carries the tag is integrations/chat/check_calls.py.
        self.assertEqual([r for r in policy["acls"] if any(":7882" in d for d in r["dst"]) and "tag:thinclient" in r["src"]],
                         [{"action": "accept", "src": ["tag:thinclient"], "proto": "udp", "dst": ["tag:erp:7882"]}])
        for tag in ("tag:admin", "tag:phone", "tag:thinclient", "tag:server", "tag:erp"):
            self.assertIn(tag, policy["tagOwners"])


import sys
import tempfile

import yaml

sys.path.insert(0, str(MODULE))
import render  # noqa: E402  (integrations/headscale/render.py, imported for real)

PROFILE = {
    "server_url": "https://vpn.example.com",
    "base_domain": "nodes.example.internal",
    "bind": "192.0.2.20",
    "admins": ["admin-person@example.com"],
    "oidc": {"issuer": "https://sso.example.com/application/o/headscale/", "client_id": "abc123",
             "allowed_groups": ["vpn-admins"]},
}


def _policy(text):
    return json.loads(re.sub(r"^\s*//.*$", "", text, flags=re.M))


class RenderTest(unittest.TestCase):
    """Production must be reproducible from the repository (owner, 7 December 2026): config, policy and route are
    rendered from a profile that holds no secret."""

    def test_config_from_the_profile_with_sign_in(self):
        text = render.render_config(PROFILE)
        self.assertIn("server_url: https://vpn.example.com", text)
        self.assertIn("base_domain: nodes.example.internal", text)
        self.assertIn("issuer: https://sso.example.com/application/o/headscale/", text)
        self.assertIn("client_secret_path: /var/lib/headscale/oidc-client-secret", text)
        self.assertIn("method: S256", text)
        self.assertIn("allowed_groups: [vpn-admins]", text)
        self.assertNotIn("client_secret:", text)
        for line in text.splitlines():
            if not line.lstrip().startswith("#"):
                self.assertNotRegex(line, r"__[A-Z][A-Z0-9_]*__")

    def test_config_without_sign_in_leaves_the_block_out(self):
        profile = {k: v for k, v in PROFILE.items() if k not in ("oidc",)}
        text = render.render_config(profile)
        self.assertNotRegex(text, r"(?m)^oidc:")
        self.assertIn("no sign-in", text)

    def test_policy_names_the_admins_from_the_profile_and_lets_them_reach_every_node(self):
        policy = _policy(render.render_policy(PROFILE))
        self.assertEqual(policy["groups"]["group:admins"], ["admin@", "admin-person@example.com"])
        self.assertIn({"action": "accept", "src": ["group:admins"], "dst": ["*:1-5899", "*:5901-65535"]}, policy["acls"])
        self.assertEqual([r for r in policy["acls"] if "tag:phone" in r["src"]][0]["dst"], ["tag:erp:443"])

    def test_the_build_vm_is_reached_only_by_the_developer_pc_on_ssh(self):
        policy = _policy((MODULE / "policy.hujson").read_text(encoding="utf-8"))
        for tag in ("tag:buildvm", "tag:builddev"):
            self.assertIn(tag, policy["tagOwners"])
        dev = [r for r in policy["acls"] if "tag:builddev" in r["src"]]
        self.assertEqual(dev, [{"action": "accept", "src": ["tag:builddev"], "dst": ["tag:buildvm:22"]}])
        self.assertFalse([r for r in policy["acls"] if "tag:buildvm" in r["src"]])
        others = [r for r in policy["acls"] if r["src"] not in (["group:admins"], ["tag:admin"], ["tag:builddev"])]
        self.assertFalse([d for r in others for d in r["dst"] if d.startswith("tag:buildvm") or d.startswith("*")])

    def test_the_windows_clients_sign_in_gate_is_never_the_thin_clients(self):
        # P198 (owner, 26 December 2026): another node, folder, key and address; the same pinned programs and pass-through.
        thin, mine = ((MODULE / name).read_text(encoding="utf-8") for name in ("signin-gate.compose.yml", "signin-gate-desktop.compose.yml"))
        images = re.compile(r"image: (\S+@sha256:[0-9a-f]{64})")
        self.assertEqual((images.findall(mine), len(images.findall(mine))), (images.findall(thin), 2))
        body = mine[mine.index("services:"):]
        for line in ("hostname: signin-gate-desktop", "TS_HOSTNAME: signin-gate-desktop", "./signin-gate-desktop/state",
                     "./signin-gate-desktop/key", "${GATE_ADDRESS:?", "./signin-gate-nginx.conf"):
            self.assertIn(line, body)
        self.assertNotIn("./signin-gate/", body)
        self.assertNotIn("ports:", body)

    def test_the_windows_client_reaches_the_erp_and_localsend_and_never_the_thin_clients_gate(self):
        # P198 (owner, 24 December 2026): the WC's own tag, never the thin clients' sign-in gate; its own one since 26 December.
        own_gate = {"action": "accept", "src": ["tag:desktopclient"], "proto": "tcp", "dst": ["tag:signin-gate-desktop:443"]}
        policy = _policy((MODULE / "policy.hujson").read_text(encoding="utf-8"))
        self.assertEqual(policy["tagOwners"]["tag:desktopclient"], ["group:admins"])
        mine = [r for r in policy["acls"] if any("desktopclient" in s or s == "*" for s in r["src"])]
        self.assertEqual(mine, [
            {"action": "accept", "src": ["tag:desktopclient"], "proto": "tcp", "dst": ["tag:erp:443"]},
            {"action": "accept", "src": ["tag:desktopclient"], "proto": "udp", "dst": ["tag:erp:7882"]},
            own_gate,
            {"action": "accept", "src": ["tag:desktopclient"], "proto": "tcp",
             "dst": ["tag:desktopclient:53317", "tag:thinclient:53317"]}])
        self.assertEqual(policy["tagOwners"]["tag:signin-gate-desktop"], ["group:admins"])
        # Each gate has its own kind of device, besides the administrators' rule for every node.
        everything = (["group:admins"], ["tag:admin"])
        self.assertEqual([r for r in policy["acls"] if any(d.startswith("tag:signin-gate") for d in r["dst"])],
                         [{"action": "accept", "src": ["tag:thinclient"], "dst": ["tag:signin-gate:443"]}, own_gate])
        self.assertEqual([r["src"] for r in policy["acls"] if any(d.startswith("*") for d in r["dst"])], list(everything))

    def test_only_the_support_relay_reaches_a_viewing_port(self):
        # P347 (owner, 26 December 2026): a screen is seen inside the Desk only; no viewer of an administrator connects.
        policy = _policy(render.render_policy(PROFILE))
        self.assertEqual(policy["tagOwners"]["tag:support-relay"], ["group:admins"])

        def holds(ports, port):
            return ports == "*" or any(int(p.split("-")[0]) <= port <= int(p.split("-")[-1]) for p in ports.split(","))
        reach = [(r["src"], r.get("proto"), d) for r in policy["acls"] for d in r["dst"] if holds(d.rpartition(":")[2], 5900)]
        self.assertEqual(reach, [(["tag:support-relay"], "tcp", "tag:thinclient:5900"),
                                 (["tag:support-relay"], "tcp", "tag:desktopclient:5900")])
        self.assertEqual([r["dst"] for r in policy["acls"] if "tag:support-relay" in r["src"]],
                         [["tag:thinclient:5900", "tag:desktopclient:5900"]], "nothing else of any node")
        self.assertFalse([d for r in policy["acls"] for d in r["dst"] if d.startswith("tag:support-relay")])
        for src in (["group:admins"], ["tag:admin"]):
            mine = [d.rpartition(":")[2] for r in policy["acls"] if r["src"] == src for d in r["dst"] if d.startswith("*")]
            for port in (1, 22, 443, 5899, 5901, 53317, 65535):
                self.assertTrue(any(holds(p, port) for p in mine), (src, port))

    def test_calls_from_thin_and_windows_clients_only_and_one_way(self):
        # P140, P198 (owner, 25 December 2026): the call server's UDP port, on the ERP's node; nobody else's rule names it.
        text = (MODULE / "policy.hujson").read_text(encoding="utf-8")
        policy = _policy(text)
        self.assertEqual([(r["src"], r["proto"], r["dst"]) for r in policy["acls"] if any(":7882" in d for d in r["dst"])],
                         [(["tag:thinclient"], "udp", ["tag:erp:7882"]), (["tag:desktopclient"], "udp", ["tag:erp:7882"])])
        self.assertEqual([r for r in policy["acls"] if "tag:erp" in r["src"]], [])
        # A pause takes out exactly these two lines (docs/sop/windows-client-late-browser-fix.md): then no rule joins a
        # Windows client and the ERP, and the rest is as before.
        pause = ('"src": ["tag:desktopclient"], "proto": "tcp", "dst": ["tag:erp:443"]',
                 '"src": ["tag:desktopclient"], "proto": "udp", "dst": ["tag:erp:7882"]')
        lines = text.splitlines(keepends=True)
        kept = [line for line in lines if not any(p in line for p in pause)]
        self.assertEqual(len(lines) - len(kept), 2)
        paused = _policy("".join(kept))["acls"]
        self.assertEqual([r for r in paused if r["src"] == ["tag:desktopclient"] and any("erp" in d for d in r["dst"])], [])
        self.assertEqual([r for r in policy["acls"] if r not in paused],
                         [r for r in policy["acls"] if r["src"] == ["tag:desktopclient"] and r["dst"][0].startswith("tag:erp:")])

    def test_who_reaches_a_windows_client(self):
        # LocalSend from Windows clients and thin clients; its screen from the support relay only.
        policy = _policy((MODULE / "policy.hujson").read_text(encoding="utf-8"))
        got = sorted((s, r.get("proto"), d) for r in policy["acls"] for s in r["src"] for d in r["dst"]
                     if d.startswith("tag:desktopclient"))
        self.assertEqual(got, [("tag:desktopclient", "tcp", "tag:desktopclient:53317"),
                               ("tag:support-relay", "tcp", "tag:desktopclient:5900"),
                               ("tag:thinclient", "tcp", "tag:desktopclient:53317")])

    def test_thin_clients_reach_the_call_server_by_udp_on_its_port_only(self):
        # P140 (owner, 25 December 2026): calls only over the private network, no internet relay. The call server's UDP
        # port, on the ERP's node; thin clients reach nothing else of the ERP's node, and the server only answers.
        policy = _policy((MODULE / "policy.hujson").read_text(encoding="utf-8"))
        to_erp = [r for r in policy["acls"] if r["src"] == ["tag:thinclient"] and any(d.startswith("tag:erp") for d in r["dst"])]
        self.assertEqual(to_erp, [{"action": "accept", "src": ["tag:thinclient"], "proto": "udp", "dst": ["tag:erp:7882"]}])
        self.assertEqual([r for r in policy["acls"] if "tag:erp" in r["src"]], [])
        self.assertFalse([r for r in policy["acls"] if any(":7882" in d for d in r["dst"]) and r.get("proto") != "udp"])

    def test_the_repository_policy_names_nobody(self):
        policy = _policy((MODULE / "policy.hujson").read_text(encoding="utf-8"))
        self.assertEqual(policy["groups"]["group:admins"], ["admin@"])

    def test_route_from_the_profile(self):
        text = render.render_route(PROFILE)
        self.assertIn("Host(`vpn.example.com`)", text)
        self.assertIn("url: http://192.0.2.20:8085", text)
        self.assertIn("certResolver: letsencrypt", text)
        repo = (render.ROUTE).read_text(encoding="utf-8")
        self.assertIn("http://192.0.2.10:8085", repo)
        self.assertNotRegex(repo, r"100\.\d+\.\d+\.\d+")

    def test_refusals(self):
        bad = [
            dict(PROFILE, server_url="http://vpn.example.com"),
            dict(PROFILE, base_domain="vpn.example.com"),
            dict(PROFILE, admins=[]),
            dict(PROFILE, prefix_v4="10.0.0.0/16"),
            dict(PROFILE, oidc={"issuer": "https://sso.example.com/x/", "client_id": "a", "allowed_groups": []}),
        ]
        for profile in bad:
            with self.assertRaises(render.ProfileError, msg=str(profile)):
                render.render_config(profile)
                render.render_policy(profile)
        with self.assertRaises(render.ProfileError):
            render.render(dict(PROFILE, oidc=dict(PROFILE["oidc"], client_secret="x")), tempfile.mkdtemp())

    def test_settings_route_only_with_settings_port(self):
        # P194: the thin clients' settings file on the same name, under /thinclient/settings/ only
        without = render.render_route(PROFILE)
        self.assertNotIn("cloud-headscale-thinclient-settings", yaml.safe_load(without)["http"]["routers"])
        self.assertNotIn("cloud-headscale-thinclient-settings", yaml.safe_load(without)["http"]["services"])
        self.assertNotIn("__SETTINGS", without)
        with_settings = render.render_route(dict(PROFILE, settings_port=8086))
        self.assertIn("Host(`vpn.example.com`) && (PathPrefix(`/thinclient/settings/`) || PathPrefix(`/thinclient/updates/`))",
                      with_settings)
        self.assertIn("url: http://192.0.2.20:8086", with_settings)
        self.assertIn("url: http://192.0.2.20:8085", with_settings)
        self.assertNotIn("__SETTINGS", with_settings)
        routers = yaml.safe_load(with_settings)["http"]["routers"]
        self.assertGreater(routers["cloud-headscale-thinclient-settings"]["priority"], len(routers["cloud-headscale-https"]["rule"]))
        self.assertGreater(routers["cloud-headscale-acme-validation"]["priority"], routers["cloud-headscale-thinclient-settings"]["priority"])
        for bad in (8085, 80, 70000):
            with self.assertRaises(render.ProfileError):
                render.render_route(dict(PROFILE, settings_port=bad))

    def test_settings_server_serves_only_the_signed_file(self):
        compose = yaml.safe_load((MODULE / "settings.compose.yml").read_text(encoding="utf-8"))["services"]["settings"]
        self.assertRegex(compose["image"], r"^nginx@sha256:[0-9a-f]{64}$")
        self.assertTrue(compose["read_only"])
        self.assertEqual(len(compose["ports"]), 1)
        self.assertTrue(compose["ports"][0].startswith("${SETTINGS_BIND:?"))
        # Read-only, except the support reports' own folder (10 December 2026)
        self.assertEqual([v for v in compose["volumes"] if not v.endswith(":ro")],
                         ["${REPORTS_FOLDER:-./thinclient-reports}:/srv/thinclient-reports:rw"])
        conf = (MODULE / "settings-nginx.conf").read_text(encoding="utf-8")
        # The signed file, its signature and the start-screen logo the file names (7 December 2026); nothing else.
        self.assertIn(r"^/thinclient/settings/(settings\.json|settings\.json\.sig|enrol\.json|enrol\.json\.sig|logo\.svg|logo\.png)$", conf)
        self.assertIn("autoindex off;", conf)
        self.assertRegex(conf, r"location / \{\s*return 404;")
        self.assertIn("limit_except GET HEAD { deny all; }", conf)

    def test_reports_route_only_with_reports_from_and_only_from_the_gate(self):
        # Owner, 10 December 2026: a thin client's support report reaches the server only through the sign-in gate.
        with_settings = yaml.safe_load(render.render_route(dict(PROFILE, settings_port=8086)))["http"]
        self.assertNotIn("cloud-headscale-thinclient-reports", with_settings["routers"])
        self.assertNotIn("middlewares", with_settings)
        text = render.render_route(dict(PROFILE, settings_port=8086, reports_from="10.0.1.250"))
        self.assertNotIn("__REPORTS", text)
        http = yaml.safe_load(text)["http"]
        router = http["routers"]["cloud-headscale-thinclient-reports"]
        self.assertEqual(router["rule"], "Host(`vpn.example.com`) && PathPrefix(`/thinclient/reports/`)")
        self.assertEqual(router["middlewares"], ["cloud-headscale-reports-from-gate"])
        self.assertEqual(http["middlewares"]["cloud-headscale-reports-from-gate"]["ipAllowList"]["sourceRange"],
                         ["10.0.1.250/32"])
        self.assertNotIn("ipStrategy", http["middlewares"]["cloud-headscale-reports-from-gate"]["ipAllowList"],
                         "the address the proxy saw, never a forwarded header")
        for bad in (dict(PROFILE, reports_from="10.0.1.250"), dict(PROFILE, settings_port=8086, reports_from="x"),
                    dict(PROFILE, settings_port=8086, reports_from="10.0.1.0/24")):
            with self.assertRaises(render.ProfileError, msg=str(bad)):
                render.render_route(bad)

    def test_the_settings_server_takes_reports_by_put_only_and_never_serves_them(self):
        conf = (MODULE / "settings-nginx.conf").read_text(encoding="utf-8")
        self.assertIn(r'location ~ "^/thinclient/reports/([a-z][a-z0-9-]{0,62})/report\.txt$"', conf)
        self.assertIn("limit_except PUT { deny all; }", conf)
        self.assertIn("client_max_body_size 256k;", conf)
        self.assertIn("dav_methods PUT;", conf)
        self.assertNotIn("dav_methods PUT DELETE", conf)

    def test_settings_server_serves_the_sticks_signed_updates_and_nothing_else(self):
        # Owner, 9 December 2026: the sticks fetch new versions by themselves (thinclient-stick update).
        conf = (MODULE / "settings-nginx.conf").read_text(encoding="utf-8")
        self.assertIn(r"^/thinclient/updates/(latest\.json|latest\.json\.sig)$", conf)
        # quoted, or nginx reads the {0,63} as the start of the block and refuses to start
        # P218: and the version's install bundle, with which a stick refreshes its TC_INSTALL drive; P222: its boot files
        self.assertIn(r'location ~ "^/thinclient/updates/([A-Za-z0-9][A-Za-z0-9._-]{0,63})/(vmlinuz|initrd\.img|filesystem\.squashfs|filesystem\.squashfs\.chunks|install\.tar|boot\.tar)$" {',
                      conf)
        self.assertEqual(conf.count("root /srv/thinclient-updates;"), 2)
        self.assertEqual(conf.count("limit_except GET HEAD { deny all; }"), 4)   # settings, updates x2, sticks (P225)
        compose = yaml.safe_load((MODULE / "settings.compose.yml").read_text(encoding="utf-8"))["services"]["settings"]
        self.assertIn("${UPDATES_FOLDER:-./thinclient-updates}:/srv/thinclient-updates:ro", compose["volumes"])
        # the stick's own names: the three files stick_manifest.py lists, and its version pattern
        stick = (ROOT / "integrations/thinclient/rootfs/usr/local/sbin/thinclient-stick").read_text(encoding="utf-8")
        self.assertIn("FILES = ('vmlinuz', 'initrd.img', 'filesystem.squashfs')",
                      (ROOT / "integrations/thinclient/stick_manifest.py").read_text(encoding="utf-8"))
        self.assertIn("VERSION = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')", stick)

    def test_settings_server_serves_stick_images_only_on_the_private_network(self):
        # P225 (owner, 12 December 2026): each release's stick image, its checksum and version, and a latest link,
        # with range requests (a download continued after a break); the public route never sends that path there.
        conf = (MODULE / "settings-nginx.conf").read_text(encoding="utf-8")
        # P239: the compressed image and its checksum first; the raw image is still served where a folder has it
        self.assertIn(r'location ~ "^/thinclient/sticks/([A-Za-z0-9][A-Za-z0-9._-]{0,63})/(stick\.img\.xz|stick\.img\.xz\.sha256|stick\.img|stick\.img\.sha256|version\.txt)$" {',
                      conf)
        block = conf.split("^/thinclient/sticks/")[1].split("\n    }\n")[0]
        self.assertIn("root /srv/thinclient-sticks;", block)
        self.assertIn("gzip off;", block)
        self.assertIn("max_ranges 1;", block)   # P239: a broken .xz download continues as before
        self.assertNotIn("proxy_pass", conf)
        compose = yaml.safe_load((MODULE / "settings.compose.yml").read_text(encoding="utf-8"))["services"]["settings"]
        self.assertIn("${STICKS_FOLDER:-./thinclient-sticks}:/srv/thinclient-sticks:ro", compose["volumes"])
        route = (ROOT / "deployment/config/proxy/cloud-headscale.yaml").read_text(encoding="utf-8")
        self.assertNotIn("/thinclient/sticks", route)

    def test_render_writes_the_files_and_the_commit_record(self):
        out = Path(tempfile.mkdtemp())
        render.render(PROFILE, out, commit="a" * 40)
        self.assertEqual(sorted(p.name for p in out.iterdir()),
                         ["cloud-headscale.yaml", "config.yaml", "policy.hujson", "rendered-from.json"])
        # P201: the drift check reads the commit the files came from (deployment/drift-check.example.json).
        self.assertEqual(json.loads((out / "rendered-from.json").read_text()), {"stack": "headscale", "commit": "a" * 40})

    def test_commit_must_be_a_full_commit(self):
        for bad in ("abc1234", "main", "A" * 40):
            with self.assertRaises(render.ProfileError, msg=bad):
                render.render(PROFILE, tempfile.mkdtemp(), commit=bad)

    def test_rendering_outside_a_checkout_is_refused(self):
        with self.assertRaises(render.ProfileError):
            render.repository_commit(tempfile.mkdtemp())


class DriftAndBackupTest(unittest.TestCase):
    """P201: the stack is in the drift check, its volume in the nightly backup and its database in the restore drill."""

    ROOT = MODULE.parents[1]

    def test_the_promotion_map_names_the_headscale_stack(self):
        rules = json.loads((self.ROOT / "deployment/promotion-map.json").read_text(encoding="utf-8"))
        rules = rules["rules"] if isinstance(rules, dict) else rules
        rule = [r for r in rules if "integrations/headscale/**" in r["paths"]][0]
        self.assertEqual(rule["stacks"], ["headscale"])

    def test_the_drift_example_reads_the_commit_record(self):
        config = json.loads((self.ROOT / "deployment/drift-check.example.json").read_text(encoding="utf-8"))
        self.assertEqual(config["stacks"]["headscale"]["commit_from"],
                         {"profile": "/opt/headscale/rendered-from.json", "key": "commit"})

    def test_the_backup_example_stops_and_copies_the_volume_and_the_drill_checks_the_database(self):
        backup = json.loads((self.ROOT / "integrations/backup/backup-production.example.json").read_text(encoding="utf-8"))
        group = [g for g in backup["stop_and_copy"] if g["name"] == "headscale"][0]
        self.assertEqual(group["containers"], ["headscale-prod-headscale-1"])
        self.assertIn("/var/lib/docker/volumes/headscale-prod_headscale-data/_data", group["paths"])
        self.assertIn("/opt/headscale", backup["paths"])
        drill = json.loads((self.ROOT / "integrations/backup/restore-drill.example.json").read_text(encoding="utf-8"))
        self.assertTrue(drill["sqlite_files"]["headscale"].endswith("headscale-prod_headscale-data/_data/db.sqlite"))


if __name__ == "__main__":
    unittest.main()
