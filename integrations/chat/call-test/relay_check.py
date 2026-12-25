#!/usr/bin/env python3
"""What the call server's relay reaches, with the real LiveKit image we pin and our own configuration (P140, CHAT-11).

    sudo python3 relay_check.py <livekit-client.umd.js>

For a throw-away Linux machine only (GitHub's runner): it makes network interfaces and starts containers. `tc0` stands for the
private network's interface, with the call server's address; `other` is another computer on a private network."""
import hashlib
import hmac
import importlib.util
import ipaddress
import json
import os
import secrets
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OWN, OTHER, OTHER_HERE, BRIDGE = '100.64.7.1', '10.77.2.2', '10.77.2.1', '172.17.0.1'
PUBLIC = '192.0.2.1'  # an address for examples: nobody has it
FREE = 7999           # any port of the host that is not the media port
KEY, SECRET = 'relay-test', secrets.token_hex(24)
SIGNAL = 'http://%s:7880' % BRIDGE
spec = importlib.util.spec_from_file_location('configure', HERE.parent / 'configure.py')
configure = importlib.util.module_from_spec(spec)
spec.loader.exec_module(configure)
STACK = json.loads((HERE.parents[2] / 'deployment/stacks/chat.compose.json').read_text(encoding='utf-8'))
CALL = STACK['services']['call']
failed = []


def run(*command, check=True):
    return subprocess.run(command, check=check, capture_output=True, text=True)


def check(what, ok, more=''):
    print(('ok      ' if ok else 'FAILED  ') + what + (' (%s)' % more if more else ''), flush=True)
    if not ok:
        failed.append(what)


class Turn:
    """As much of a relay client (TURN over TCP) as the questions need."""

    def __init__(self, user, password):
        self.user, self.password, self.realm, self.nonce, self.rest = user, password, '', b'', b''
        self.tcp = socket.create_connection(('127.0.0.1', 5349), 5)
        code, found = self.ask(0x003, [(0x0019, b'\x11\0\0\0')])
        self.realm, self.nonce = found[0x0014].decode(), found[0x0015]
        code, _ = self.ask(0x003, [(0x0019, b'\x11\0\0\0')])
        if code:
            raise RuntimeError('no relay: %d' % code)

    def send(self, kind, attributes, sign=True):
        number = os.urandom(12)
        if sign and self.realm:
            attributes = attributes + [(0x0006, self.user.encode()), (0x0014, self.realm.encode()), (0x0015, self.nonce)]
        body = b''.join(struct.pack('!HH', t, len(v)) + v + b'\0' * (-len(v) % 4) for t, v in attributes)
        if sign and self.realm:
            head = struct.pack('!HHI', kind, len(body) + 24, 0x2112A442) + number
            key = hashlib.md5(':'.join((self.user, self.realm, self.password)).encode()).digest()
            body += struct.pack('!HH', 0x0008, 20) + hmac.new(key, head + body, hashlib.sha1).digest()
        self.tcp.sendall(struct.pack('!HHI', kind, len(body), 0x2112A442) + number + body)
        return number

    def read(self, seconds):
        self.tcp.settimeout(seconds)
        while len(self.rest) < 20 or len(self.rest) < 20 + struct.unpack('!H', self.rest[2:4])[0]:
            try:
                data = self.tcp.recv(65536)
            except socket.timeout:
                return None
            if not data:
                raise RuntimeError('the relay closed the connection')
            self.rest += data
        size = 20 + struct.unpack('!H', self.rest[2:4])[0]
        one, self.rest = self.rest[:size], self.rest[size:]
        found, at = {}, 20
        while at < size:
            t, n = struct.unpack('!HH', one[at:at + 4])
            found.setdefault(t, one[at + 4:at + 4 + n])
            at += 4 + n + (-n % 4)
        return struct.unpack('!H', one[:2])[0], one[8:20], found

    def ask(self, method, attributes):
        number = self.send(method, attributes)
        while True:
            answer = self.read(5)
            if answer is None:
                raise RuntimeError('the relay does not answer')
            if answer[1] == number:
                error = answer[2].get(0x0009)
                return (error[2] * 100 + error[3] if error else 0), answer[2]

    @staticmethod
    def peer(address, port):
        ip = ipaddress.ip_address(address)
        cookie = struct.pack('!I', 0x2112A442)
        mask = cookie + b'\0' * 12  # only an IPv4 address is ever really used
        packed = bytes(a ^ b for a, b in zip(ip.packed, mask))
        return struct.pack('!BBH', 0, 1 if ip.version == 4 else 2, port ^ 0x2112) + packed

    def may(self, address):
        """0: the relay would pass packets to this address. Otherwise its error code."""
        return self.ask(0x008, [(0x0012, self.peer(address, 7882))])[0]

    def answers(self, address, port):
        """Whether a packet through the relay comes back from there."""
        self.may(address)
        for _ in range(5):
            self.send(0x016, [(0x0012, self.peer(address, port)), (0x0013, b'relay-test')], sign=False)
            until = time.time() + 0.5
            while time.time() < until:
                got = self.read(0.5)
                if got and got[0] == 0x017 and got[2].get(0x0013) == b'relay-test':
                    return True
        return False


ECHO = '''import socket, sys
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("0.0.0.0", int(sys.argv[1])))
while True:
    data, sender = s.recvfrom(2000); s.sendto(data, sender)
'''


def direct(address, port):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.settimeout(2)
        udp.sendto(b'here', (address, port))
        try:
            return udp.recvfrom(100)[0] == b'here'
        except OSError:
            return False


def start(addresses, folder, raw=None):
    """The call server as the stack starts it: our configuration, our start script, the pinned image."""
    values = {'CALL_URL': 'https://chat-call.example.net/', 'CALL_TURN_HOST': 'chat-turn.example.net', 'CALL_KEY': KEY,
              'CALL_SECRET': SECRET, 'CALL_INTERFACES': ['tc0'], 'CALL_SIGNAL_ADDRESS': BRIDGE, 'CALLS': 'on',
              'CALL_RELAY_ADDRESSES': configure.relay_addresses(addresses, BRIDGE, '172.30.250.0/24', ['tc0'])}
    configure.write(folder / 'livekit.yaml', json.dumps(configure.call_server(values)).encode(), 0)
    configure.write(folder / configure.CALL_CLOSED, json.dumps(configure.call_server(values, relay_open=False)).encode(), 0)
    configure.write(folder / 'start.sh', configure.call_start(values).encode(), 0)
    entry = CALL['entrypoint']
    if raw:
        conf = configure.call_server(values)
        conf['turn'].update(raw)
        configure.write(folder / 'livekit.yaml', json.dumps(conf).encode(), 0)
        entry = ['/livekit-server', '--config', '/config/livekit.yaml']
    run('docker', 'rm', '-f', 'call', check=False)
    run('docker', 'run', '-d', '--name', 'call', '--network', 'host', '-v', '%s:/config:ro' % folder,
        '--entrypoint', entry[0], CALL['image'], *entry[1:])


def up(seconds=20):
    until = time.time() + seconds
    while time.time() < until:
        try:
            urllib.request.urlopen(SIGNAL, timeout=2).read()
            return True
        except OSError:
            time.sleep(0.5)
    return False


def logs():
    got = run('docker', 'logs', 'call', check=False)
    return got.stdout + got.stderr


def call(library):
    got = subprocess.run(['node', str(HERE / 'call.mjs'), SIGNAL, library, KEY, SECRET], capture_output=True, text=True, timeout=180)
    if got.returncode or not got.stdout.strip():
        print(got.stderr[-1500:], logs()[-1500:], sep='\n')
        raise SystemExit('the call page did not run')
    out = json.loads(got.stdout.strip().splitlines()[-1])
    print('        call:', json.dumps({k: v for k, v in out.items() if k not in ('user', 'pass')}), flush=True)
    return out


def main(library):
    for command in ('link add tc0 type dummy', 'addr add %s/32 dev tc0' % OWN, 'link set tc0 up', 'netns add other',
                    'link add there0 type veth peer name there1 netns other', 'addr add %s/24 dev there0' % OTHER_HERE,
                    'link set there0 up', 'netns exec other ip addr add %s/24 dev there1' % OTHER,
                    'netns exec other ip link set there1 up'):
        run('ip', *command.split())
    here = [ipaddress.ip_interface(word).ip for line in run('ip', '-4', '-o', 'addr', 'show', 'scope', 'global').stdout.splitlines()
            for word in line.split()[3:4]]
    lan = [str(ip) for ip in here if str(ip) not in (OWN, OTHER_HERE, BRIDGE)]
    echoes = [subprocess.Popen([*prefix, sys.executable, '-c', ECHO, str(port)])
              for prefix, port in (([], FREE), (['ip', 'netns', 'exec', 'other'], FREE), (['ip', 'netns', 'exec', 'other'], 7882))]
    folder = Path(tempfile.mkdtemp(prefix='call-config-'))
    try:
        time.sleep(1)
        check('the echo on the call server and on the other computer answer directly',
              direct(OWN, FREE) and direct(OTHER, FREE) and direct(OTHER, 7882))

        print('\n1. Without the setting')
        start('', folder)
        check('the call server starts', up(), run('docker', 'exec', 'call', '/livekit-server', '--version', check=False).stdout.strip())
        out = call(library)
        check('a relayed call has no sound', not out['sound'])
        check('no outside server is named to the app', out['given'] and all('chat-turn.example.net' in x for x in out['given']))
        relay = Turn(out['user'], out['pass'])
        check('the relay refuses the call server\'s own address', relay.may(OWN) == 403)
        check('the relay would pass packets to any public address (as before)', relay.may(PUBLIC) == 0)

        print('\n2. With the call server\'s own address')
        start(OWN, folder)
        check('the call server starts', up())
        out = call(library)
        check('a relayed call has sound', out['sound'])
        check('through the relay, to the media port', bool(out.get('ways')) and all(
            way.endswith(' tcp %s:7882' % OWN) for way in out['ways']), 'the second word is how the relay was reached; a direct way has none')
        relay = Turn(out['user'], out['pass'])
        check('the relay takes the address', relay.may(OWN) == 0)
        check('another port of the call server does not answer', not relay.answers(OWN, FREE))
        for what, address in [('another computer', OTHER), ('another address of this server', OTHER_HERE), ("Docker's network", BRIDGE),
                              ('loopback', '127.0.0.1'), ('the neighbour address', '100.64.7.2'), ('a public address', PUBLIC),
                              ('the cloud\'s own service address', '169.254.169.254'), ('0.0.0.0', '0.0.0.0'),
                              *(('the machine\'s own network address', ip) for ip in lan)]:
            code = relay.may(address)
            check('refused: ' + what, code == 403, 'code %d' % code)
        check('nothing comes back from the other computer', not relay.answers(OTHER, 7882) and not relay.answers(OTHER, FREE))
        code = relay.may('2001:db8::1')
        check('no IPv6 through the relay', code == 443, 'code %d' % code)

        print('\n3. With the address of another computer')
        start(OTHER, folder)
        check('the call server waits, then starts', not up(30) and up(60))
        check('it says that the relay is closed', 'CALL RELAY CLOSED' in logs())
        out = call(library)
        check('a relayed call has no sound', not out['sound'])
        relay = Turn(out['user'], out['pass'])
        check('the relay refuses the other computer, itself and a public address',
              [relay.may(x) for x in (OTHER, OWN, PUBLIC)] == [403] * 3)

        print('\n4. The address comes up after the start (a restart of the host)')
        run('ip', 'addr', 'del', OWN + '/32', 'dev', 'tc0')
        start(OWN, folder)
        threading.Timer(8, lambda: run('ip', 'addr', 'add', OWN + '/32', 'dev', 'tc0')).start()
        check('the call server starts', up(40))
        out = call(library)
        check('a relayed call has sound', out['sound'])
        check('another port does not answer', not Turn(out['user'], out['pass']).answers(OWN, FREE))

        print('\n5. Why the start script looks: LiveKit alone, told the other computer\'s address')
        start('', folder, raw={'allow_restricted_peer_cidrs': [OTHER + '/32']})
        check('LiveKit starts', up())
        out = call(library)
        check('LiveKit alone opens every port there', Turn(out['user'], out['pass']).answers(OTHER, FREE))
    finally:
        for echo in echoes:
            echo.kill()
        if failed:
            print(logs()[-3000:])
        run('docker', 'rm', '-f', 'call', check=False)
    print('\n%s' % ('FAILED: ' + '; '.join(failed) if failed else 'everything passed'))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1]))
