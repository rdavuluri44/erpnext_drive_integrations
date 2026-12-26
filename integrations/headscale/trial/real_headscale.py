#!/usr/bin/env python3
"""Our approval service and our policy against the real Headscale (P198; owner, 25 December 2026).

The unit tests fake Headscale. This runs the release we pin, the service as its own process, and real nodes (the Go tool
integrations/desktop-client/node/trialnode), all on 127.0.0.1 of a GitHub runner (.github/workflows/headscale-real.yml):

  real_headscale.py <headscale program> <trialnode program>

Checked: a Windows client is approved and renewed for one full period; a node that is expired, removed, tagged otherwise
or unknown is refused and stays as it was; what Headscale does when an administrator ends or removes the node between the
service's check and its write; the policy, and the policy of a pause, and what they let a Windows client reach.
Written with AI assistance (Claude).
"""
import datetime
import hashlib
import http.server
import ipaddress
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import yaml

MODULE = Path(__file__).resolve().parents[1]
PAUSE = ('"src": ["tag:desktopclient"], "proto": "tcp", "dst": ["tag:erp:443"]',
         '"src": ["tag:desktopclient"], "proto": "udp", "dst": ["tag:erp:7882"]')
WC, OTHER, ERP, RELAY, ADMIN = 'wc-0a1b2c3d', 'wc-1a2b3c4d', 'erp', 'support-relay', 'admin-pc'
TAGS = {ERP: ['tag:server', 'tag:erp'], RELAY: ['tag:support-relay'], ADMIN: ['tag:admin']}
DAYS = 30
KEY = 'p256:04' + 'cd' * 64                 # a signing key's public half; the service only compares it
TCP, UDP = 6, 17


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def ask(method, url, body=None, token=''):
    """(status, JSON) of one call; nothing raised for a refusal."""
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={
        'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            text, status = answer.read(), answer.status
    except urllib.error.HTTPError as error:
        text, status = error.read(), error.code
    try:
        return status, json.loads(text or b'{}')
    except ValueError:
        return status, {'text': text.decode('utf-8', 'replace')}


def until(what, check, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        got = check()
        if got:
            return got
        time.sleep(0.5)
    raise AssertionError('never: ' + what)


class Between(http.server.BaseHTTPRequestHandler):
    """Stands between the service and Headscale and passes everything on. `act` runs once, just before the service's
    change of an expiry reaches Headscale: that is an administrator who was a moment faster."""
    target, act = '', None

    def log_message(self, *args):
        pass

    def pass_on(self):
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        if '/expire?expiry=' in self.path and Between.act:
            act, Between.act = Between.act, None
            act()
        request = urllib.request.Request(self.target + self.path, data=body or None, method=self.command, headers={
            k: v for k, v in self.headers.items() if k.lower() in ('authorization', 'content-type', 'accept')})
        try:
            with urllib.request.urlopen(request, timeout=20) as answer:
                status, text = answer.status, answer.read()
        except urllib.error.HTTPError as error:
            status, text = error.code, error.read()
        self.send_response(status)
        self.send_header('Content-Length', str(len(text)))
        self.end_headers()
        self.wfile.write(text)

    do_GET = do_POST = do_DELETE = pass_on


class RealHeadscale(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.headscale, trialnode = sys.argv[1:3]
        cls.dir = Path(tempfile.mkdtemp(prefix='hs-'))
        cls.addClassCleanup(cls.stop)
        cls.started = []
        cls.api_port, cls.debug_port = free_port(), free_port()
        cls.url = f'http://127.0.0.1:{cls.api_port}'

        cls.nodes = cls.start([trialnode, cls.url], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        relay = json.loads(cls.nodes.stdout.readline())['relay']
        (cls.dir / 'derp.yaml').write_text(yaml.safe_dump({'regions': {900: {
            'regionid': 900, 'regioncode': 'trial', 'regionname': 'trial', 'nodes': [{
                'name': '900a', 'regionid': 900, 'hostname': '127.0.0.1', 'ipv4': '127.0.0.1', 'ipv6': 'none',
                'stunport': -1, 'derpport': relay, 'insecurefortests': True}]}}}), encoding='utf-8')

        # Our own template, with this machine's paths and nothing outside it.
        text = (MODULE / 'config.yaml.template').read_text(encoding='utf-8')
        config = yaml.safe_load(text.replace('__SERVER_URL__', cls.url).replace('__BASE_DOMAIN__', 'nodes.example.net'))
        cls.policy = cls.dir / 'policy.hujson'
        cls.policy.write_text((MODULE / 'policy.hujson').read_text(encoding='utf-8'), encoding='utf-8')
        config.update(listen_addr=f'127.0.0.1:{cls.api_port}', metrics_listen_addr=f'127.0.0.1:{cls.debug_port}',
                      grpc_listen_addr=f'127.0.0.1:{free_port()}', unix_socket=str(cls.dir / 'hs.sock'),
                      noise={'private_key_path': str(cls.dir / 'noise.key')},
                      derp={'server': {'enabled': False}, 'urls': [], 'paths': [str(cls.dir / 'derp.yaml')],
                            'auto_update_enabled': False})
        config['database']['sqlite']['path'] = str(cls.dir / 'db.sqlite')
        config['policy']['path'] = str(cls.policy)
        (cls.dir / 'config.yaml').write_text(yaml.safe_dump(config), encoding='utf-8')
        cls.log = open(cls.dir / 'headscale.log', 'w+', encoding='utf-8')
        cls.server = cls.start([cls.headscale, '-c', str(cls.dir / 'config.yaml'), 'serve'], stdout=cls.log, stderr=cls.log)
        try:
            until('Headscale answers', lambda: cls.server.poll() is None and cls.healthy())
        except AssertionError:
            print((cls.dir / 'headscale.log').read_text(encoding='utf-8')[-4000:])
            raise
        cls.cli('users', 'create', 'thinclient-approvals')
        cls.key = cls.cli('apikeys', 'create').split()[-1]

        # The service as the unit runs it: settings in the environment, secrets as files.
        Between.target = cls.url
        between = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Between)
        threading.Thread(target=between.serve_forever, daemon=True).start()
        cls.token = secrets.token_urlsafe(32)
        (cls.dir / 'cred').mkdir()
        (cls.dir / 'state').mkdir()
        (cls.dir / 'cred' / 'headscale-api-key').write_text(cls.key, encoding='utf-8')
        (cls.dir / 'cred' / 'erp-token-sha256').write_text(hashlib.sha256(cls.token.encode()).hexdigest(), encoding='utf-8')
        port = free_port()
        cls.service_url = f'http://127.0.0.1:{port}'
        cls.start([sys.executable, str(MODULE / 'thinclient_approval.py')], env={
            'PATH': os.environ['PATH'], 'APPROVAL_BIND': '127.0.0.1', 'APPROVAL_PORT': str(port),
            'APPROVAL_ALLOW_FROM': '127.0.0.1', 'HEADSCALE_URL': f'http://127.0.0.1:{between.server_port}',
            'HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS': str(DAYS), 'CREDENTIALS_DIRECTORY': str(cls.dir / 'cred'),
            'STATE_DIRECTORY': str(cls.dir / 'state')})
        until('the service answers', lambda: cls.answers(cls.service_url + '/healthz'))

        # Two Windows clients, approved by the service, and the ERP's node, the support relay's and an administrator's
        # device, tagged by the administrator.
        cls.ids, cls.machine = {}, {}
        for name in (WC, OTHER, *TAGS):
            code = cls.join(name)
            if name in TAGS:
                node = cls.api('POST', 'auth/register', {'user': 'thinclient-approvals', 'authId': 'hskey-authreq-' + code})[1]['node']
                cls.ids[name] = str(node['id'])
                cls.api('POST', f'node/{node["id"]}/tags', {'tags': TAGS[name]})
            else:
                status, answer = cls.service('/approve-desktopclient', code=code, machine_key=cls.machine[name], name=name, renew_key=KEY)
                if status != 200:
                    raise AssertionError((status, answer))
                cls.ids[name] = answer['node_id']
            until(name + ' connected', lambda: cls.node(name)['state'] == 'Running')
        cls.address = {name: cls.get(name)['ipAddresses'][0] for name in cls.ids}

    # ---------- the tools ----------

    @classmethod
    def start(cls, command, **kwargs):
        process = subprocess.Popen(command, **kwargs)
        cls.started.append(process)
        return process

    @classmethod
    def stop(cls):
        for process in cls.started:
            process.kill()
            process.wait()

    @staticmethod
    def answers(url):
        try:
            return ask('GET', url)[0] == 200
        except OSError:
            return False

    @classmethod
    def healthy(cls):
        return cls.answers(cls.url + '/health')

    @classmethod
    def cli(cls, *args):
        done = subprocess.run([cls.headscale, '-c', str(cls.dir / 'config.yaml'), *args], capture_output=True, text=True, timeout=60)
        if done.returncode:
            raise AssertionError(f'headscale {args[0]} {args[1]}: {done.stderr[-600:]}')   # never the key: it is in stdout
        return done.stdout

    @classmethod
    def api(cls, method, path, body=None):
        return ask(method, f'{cls.url}/api/v1/{path}', body, cls.key)

    @classmethod
    def service(cls, path, **body):
        return ask('POST', cls.service_url + path, body, cls.token)

    @classmethod
    def node(cls, name, do='state', **more):
        cls.nodes.stdin.write(json.dumps({'do': do, 'name': name, **more}) + '\n')
        cls.nodes.stdin.flush()
        answer = json.loads(cls.nodes.stdout.readline()) or {}
        if 'error' in answer:
            raise AssertionError(f'{name} {do}: {answer["error"]}')
        return answer

    @classmethod
    def join(cls, name):
        """A new node that asks to be let in: its code, as the Windows client shows it."""
        cls.node(name, 'start')
        cls.node(name, 'login')
        state = until(name + ' has a code', lambda: (lambda s: s if s['auth_url'] else None)(cls.node(name)))
        cls.machine[name] = state['machine_key']
        return re.search(r'hskey-authreq-([A-Za-z0-9_-]{8,64})$', state['auth_url']).group(1)

    @classmethod
    def get(cls, name):
        status, answer = cls.api('GET', 'node/' + cls.ids[name])
        return answer['node'] if status == 200 else None

    def kept(self, name):
        """What an administrator sees of a node, less what changes by itself."""
        node = self.get(name)
        return node and {k: v for k, v in node.items() if k not in ('lastSeen', 'online')}

    @staticmethod
    def ends(node):
        return datetime.datetime.fromisoformat(re.sub(r'\.\d+', '', node['expiry']).replace('Z', '+00:00'))

    def set_end(self, name, **delta):
        at = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(**delta)
        status, _ = self.api('POST', f'node/{self.ids[name]}/expire?expiry={at:%Y-%m-%dT%H:%M:%SZ}')
        self.assertEqual(status, 200)

    def renew(self, name, **change):
        return self.service('/renew-desktopclient', **{'node_id': self.ids[name], 'machine_key': self.machine[name], 'name': name, 'renew_key': KEY, **change})

    def refused(self, name, status, code, **change):
        before = self.kept(name)
        got = self.renew(name, **change)
        self.assertEqual((got[0], got[1].get('code')), (status, code))
        self.assertEqual(self.kept(name), before, 'the node did not stay as it was')

    def full_period(self, name):
        left = self.ends(self.get(name)) - datetime.datetime.now(datetime.timezone.utc)
        self.assertLess(abs(left - datetime.timedelta(days=DAYS)), datetime.timedelta(minutes=2), left)

    # ---------- 1. approval and renewal ----------

    def test_1_approved_then_renewed_for_one_full_period(self):
        node = self.get(WC)
        self.assertEqual((node['tags'], node['name']), (['tag:desktopclient'], WC))
        self.assertTrue(node['machineKey'].startswith('mkey:' + self.machine[WC]))
        self.full_period(WC)
        self.refused(WC, 409, 'renewed_recently')
        self.set_end(WC, days=3)
        status, answer = self.renew(WC)
        self.assertEqual((status, answer['ok'], answer['node_id']), (200, True, self.ids[WC]))
        self.full_period(WC)
        self.assertEqual(self.get(WC)['tags'], ['tag:desktopclient'])
        self.assertEqual(self.node(WC)['state'], 'Running')

    def test_2_refused_and_left_as_it_was(self):
        self.set_end(WC, days=3)
        self.refused(WC, 404, 'unknown_node', node_id='999')
        self.refused(WC, 404, 'unknown_node', node_id=self.ids[OTHER])
        self.refused(WC, 404, 'unknown_node', machine_key='0' * 32)
        self.refused(ERP, 409, 'not_a_desktop_client')
        self.refused(WC, 409, 'key_changed', renew_key='ab' * 32)
        for tags in (['tag:desktopclient', 'tag:thinclient'], ['tag:thinclient']):
            self.assertEqual(self.api('POST', f'node/{self.ids[WC]}/tags', {'tags': tags})[0], 200)
            self.refused(WC, 409, 'not_a_desktop_client')
        self.assertEqual(self.api('POST', f'node/{self.ids[WC]}/tags', {'tags': ['tag:desktopclient']})[0], 200)
        # Its time runs out by itself.
        self.set_end(WC, seconds=2)
        time.sleep(3)
        self.refused(WC, 409, 'node_expired')
        # An administrator ends it.
        self.set_end(WC, days=3)
        self.assertEqual(self.api('POST', f'node/{self.ids[WC]}/expire')[0], 200)
        self.refused(WC, 409, 'node_expired')
        self.set_end(WC, days=3)   # back, for the next checks
        until('connected again', lambda: self.node(WC)['state'] == 'Running')

    # ---------- 3. the policy (before the races: they end the nodes) ----------

    @staticmethod
    def holds(entry, address):
        address = ipaddress.ip_address(address)
        if entry == '*':
            return True
        if '-' in entry:
            low, high = map(ipaddress.ip_address, entry.split('-'))
            return low.version == address.version and low <= address <= high
        net = ipaddress.ip_network(entry, strict=False)
        return net.version == address.version and address in net

    def allowed(self, source, target):
        """Headscale's own filter rules: {(protocols, first port, last port)} from one node to another."""
        status, rules = ask('GET', f'http://127.0.0.1:{self.debug_port}/debug/filter')
        self.assertEqual(status, 200)
        found = set()
        for rule in rules or []:
            if any(self.holds(s, self.address[source]) for s in rule.get('SrcIPs') or []):
                for to in rule.get('DstPorts') or []:
                    if self.holds(to['IP'], self.address[target]):
                        found.add((tuple(rule.get('IPProto') or ()), to['Ports']['First'], to['Ports']['Last']))
        return found

    def reach(self, name, target, proto, port):
        return self.node(name, 'reach', proto=proto, address=f'{self.address[target]}:{port}')['reached']

    def test_3_the_policy_and_a_pause(self):
        text = self.policy.read_text(encoding='utf-8')
        print(self.cli('policy', 'check', '--file', str(self.policy)).strip())
        rules = self.allowed(WC, ERP)
        print('Headscale: a Windows client to the ERP:', sorted(rules))
        self.assertEqual(rules, {((TCP,), 443, 443), ((UDP,), 7882, 7882)})
        self.assertEqual(self.allowed(ERP, WC), set())

        every = [('tcp', 443), ('udp', 7882), ('udp', 443), ('tcp', 7882), ('tcp', 22), ('tcp', 80), ('udp', 7881), ('tcp', 53317)]
        self.node(ERP, 'listen', ports=[{'proto': p, 'port': str(n)} for p, n in every])
        self.node(OTHER, 'listen', ports=[{'proto': 'tcp', 'port': '53317'}])
        reached = {(p, n) for p, n in every if self.reach(WC, ERP, p, n)}
        print('really reached:', sorted(reached))
        self.assertEqual(reached, {('tcp', 443), ('udp', 7882)})
        self.assertTrue(self.reach(WC, OTHER, 'tcp', 53317))

        # A pause: the SOP's two lines less. Loaded as the SOP does it, into the same file and with SIGHUP.
        lines = text.splitlines(keepends=True)
        paused = [line for line in lines if not any(p in line for p in PAUSE)]
        self.assertEqual(len(lines) - len(paused), 2)
        other = self.dir / 'policy.hujson.pause'
        other.write_text(''.join(paused), encoding='utf-8')
        print(self.cli('policy', 'check', '--file', str(other)).strip())
        try:
            self.policy.write_text(''.join(paused), encoding='utf-8')
            self.server.send_signal(signal.SIGHUP)
            until('the pause is loaded', lambda: self.allowed(WC, ERP) == set())
            until('the ERP is no longer a known device', lambda: ERP not in self.node(WC)['peers'])
            self.assertFalse(self.reach(WC, ERP, 'tcp', 443) or self.reach(WC, ERP, 'udp', 7882))
            self.assertTrue(self.reach(WC, OTHER, 'tcp', 53317))
            # With only the 443 line out, the ERP's node stays known and the calls' port open.
            half = [line for line in lines if PAUSE[0] not in line]
            self.policy.write_text(''.join(half), encoding='utf-8')
            self.server.send_signal(signal.SIGHUP)
            until('only 443 closed', lambda: {first for _, first, _ in self.allowed(WC, ERP)} == {7882})
            until('the ERP is known', lambda: ERP in self.node(WC)['peers'])
        finally:
            self.policy.write_text(text, encoding='utf-8')
            self.server.send_signal(signal.SIGHUP)
        until('the pause is over', lambda: self.allowed(WC, ERP) == rules)
        until('the ERP answers again', lambda: self.reach(WC, ERP, 'tcp', 443))

    def test_3b_only_the_support_relay_reaches_the_viewing_port(self):
        """P347 (owner, 26 December 2026): Headscale's own rules, and real connections."""
        self.assertEqual(self.allowed(RELAY, WC), {((TCP,), 5900, 5900)})
        for target in (ERP, ADMIN):
            self.assertEqual(self.allowed(RELAY, target), set(), target)
        for source in (ADMIN, ERP, OTHER):
            rules = self.allowed(source, WC)
            self.assertFalse([rule for rule in rules if rule[1] <= 5900 <= rule[2]], (source, rules))
        self.assertTrue([rule for rule in self.allowed(ADMIN, WC) if rule[1] <= 22 <= rule[2]], 'the other ports stay')
        self.node(WC, 'listen', ports=[{'proto': 'tcp', 'port': str(port)} for port in (5900, 5901)])
        self.assertEqual([self.reach(RELAY, WC, 'tcp', port) for port in (5900, 5901)], [True, False])
        self.assertEqual([self.reach(ADMIN, WC, 'tcp', port) for port in (5900, 5901)], [False, True])

    # ---------- 2. an administrator between the service's check and its write ----------

    def test_4_ended_in_between(self):
        self.set_end(WC, days=3)

        def end():
            self.assertEqual(self.api('POST', f'node/{self.ids[WC]}/expire')[0], 200)
            self.ended = self.ends(self.get(WC))
            until('the node is out', lambda: self.node(WC)['state'] != 'Running')
        self.ended = None
        Between.act = end
        status, answer = self.renew(WC)
        self.assertIsNotNone(self.ended)
        self.assertLessEqual(self.ended, datetime.datetime.now(datetime.timezone.utc))
        time.sleep(5)
        print(f'ended between check and write: the service answers {status} {answer}; the node ends {self.get(WC)["expiry"]}, '
              f'its program says {self.node(WC)["state"]}')
        # What is true of 0.29.8: the later write wins and brings the node back. A newer Headscale that refuses it fails
        # here, and then the ERP's lock is no longer the only guard.
        self.assertEqual(status, 200)
        self.full_period(WC)
        until('it is back without a new approval', lambda: self.node(WC)['state'] == 'Running')

    def test_5_removed_in_between_and_before(self):
        self.set_end(OTHER, days=3)

        def remove():
            self.removed = self.api('DELETE', f'node/{self.ids[OTHER]}')[0]
        self.removed = None
        Between.act = remove
        status, answer = self.renew(OTHER)
        listed = [n['name'] for n in self.api('GET', 'node')[1]['nodes']]
        print(f'removed between check and write: the service answers {status} {answer}; still listed: {listed}')
        self.assertEqual(self.removed, 200)
        self.assertEqual(answer.get('code'), 'headscale_refused')
        self.assertNotIn(OTHER, listed)
        self.assertIsNone(self.get(OTHER))
        # Asked again: removed before the check.
        self.assertEqual(self.renew(OTHER)[1]['code'], 'unknown_node')
        self.assertIsNone(self.get(OTHER))


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0], '-v'])
