#!/usr/bin/env python3
"""Where the call server listens, and that a call still has sound, with the real LiveKit image we pin and our own
configuration (P140, CHAT-11).

    sudo python3 private_check.py <livekit-client.umd.js>

For a throw-away Linux machine only (GitHub's runner): it makes network interfaces and starts containers. `tailscale0` stands
for the private network's interface, `public0` for one with a public address; `other` is another computer, on this
machine's other network."""
import importlib.util
import json
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OWN, OWN6, OTHER, HERE_FOR_OTHER, BRIDGE = '100.64.7.1', 'fd7a:115c:a1e0::7', '10.77.2.2', '10.77.2.1', '172.17.0.1'
PUBLIC = '192.0.2.1'  # an address for examples: nobody has it
KEY, SECRET = 'call-test', secrets.token_hex(24)
SIGNAL = 'http://%s:7880' % BRIDGE
STACK = json.loads((HERE.parents[2] / 'deployment/stacks/chat.compose.json').read_text(encoding='utf-8'))
CALL = STACK['services']['call']
failed = []


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE.parent / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


configure, checks = load('configure'), load('check_calls')


def run(*command, check=True):
    return subprocess.run(command, check=check, capture_output=True, text=True)


def ip(words, check=True):
    return run('ip', *words.split(), check=check)


def check(what, ok, more=''):
    print(('ok      ' if ok else 'FAILED  ') + what + (' (%s)' % more if more else ''), flush=True)
    if not ok:
        failed.append(what)


def values(public=''):
    return {'CALL_URL': 'https://chat-call.example.net/', 'CALL_KEY': KEY, 'CALL_SECRET': SECRET,
            'CALL_SIGNAL_ADDRESS': BRIDGE, 'CALLS': 'on', 'CALL_PUBLIC_ADDRESS': public}


def start(folder, public='', change=None):
    """The call server as the stack starts it: our configuration, our scripts, the pinned image."""
    conf = configure.call_server(values(public))
    for part, more in (change or {}).items():
        conf[part].update(more)
    configure.write(folder / 'livekit.yaml', json.dumps(conf).encode(), 0)
    configure.write(folder / 'start.sh', configure.call_start(values(public)).encode(), 0)
    configure.write(folder / 'check.sh', configure.call_check(values(public)).encode(), 0)
    run('docker', 'rm', '-f', 'call', check=False)
    entry = CALL['entrypoint']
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


def health():
    """The stack's own health check, word for word."""
    test = CALL['healthcheck']['test'][1].replace(
        '${CI_CHAT_CONFIGURE_CALL_SIGNAL_ADDRESS:?Set CI_CHAT_CONFIGURE_CALL_SIGNAL_ADDRESS}', BRIDGE)
    got = run('docker', 'exec', 'call', '/bin/sh', '-c', test, check=False)
    return got.returncode, (got.stdout + got.stderr).strip()


def listening():
    """(what the call server listens on, what the server's own check says is wrong)."""
    found = checks.sockets(run('ss', '-H', '-lntup').stdout)
    return {(p, str(a or '*'), n) for p, a, n, ours in found if ours}, found


def call(library, seen=None):
    """One call; `seen` gathers everything the call server listens on while it lasts."""
    over = threading.Event()

    def watch():
        while not over.wait(0.3):
            seen.update(listening()[0])

    watcher = threading.Thread(target=watch)
    if seen is not None:
        watcher.start()
    try:
        return the_call(library)
    finally:
        over.set()
        if seen is not None:
            watcher.join()


def the_call(library):
    got = subprocess.run(['node', str(HERE / 'call.mjs'), SIGNAL, library, KEY, SECRET], capture_output=True, text=True, timeout=180)
    if got.returncode or not got.stdout.strip():
        print(got.stderr[-1500:], logs()[-1500:], sep='\n')
        raise SystemExit('the call page did not run')
    out = json.loads(got.stdout.strip().splitlines()[-1])
    print('        call:', json.dumps(out), flush=True)
    return out


def from_the_other(address, port):
    """Whether another computer gets a TCP connection there."""
    return run('ip', 'netns', 'exec', 'other', sys.executable, '-c', 'import socket, sys; socket.create_connection((sys.argv[1], '
               'int(sys.argv[2])), 3)', address, str(port), check=False).returncode == 0


def main(library):
    for command in ('link add tailscale0 type dummy', 'addr add %s/32 dev tailscale0' % OWN, 'link set tailscale0 up',
                    '-6 addr add %s/128 dev tailscale0' % OWN6, 'link add public0 type dummy',
                    'addr add %s/32 dev public0' % PUBLIC, 'link set public0 up', 'netns add other',
                    'link add there0 type veth peer name there1 netns other', 'addr add %s/24 dev there0' % HERE_FOR_OTHER,
                    'link set there0 up', 'netns exec other ip addr add %s/24 dev there1' % OTHER,
                    'netns exec other ip link set there1 up', 'netns exec other ip route add default via %s' % HERE_FOR_OTHER):
        ip(command)
    folder = Path(tempfile.mkdtemp(prefix='call-config-'))
    signal, media, open_media = ('tcp', BRIDGE, 7880), ('udp', OWN, 7882), ('udp', PUBLIC, 7882)
    try:
        print('\n1. As it is by default: calls only over the private network')
        start(folder)
        check('the call server starts', up(), run('docker', 'exec', 'call', '/livekit-server', '--version', check=False).stdout.strip())
        ours, found = listening()
        check('it listens on the signalling address and on the private network, nowhere else', ours == {signal, media}, str(sorted(ours)))
        check("the server's own check agrees", checks.listeners(found) == [], str(checks.listeners(found)))
        check('the health check is content', health()[0] == 0, str(health()))
        with socket.create_server((HERE_FOR_OTHER, 7999)):
            check('the other computer reaches this machine at all', from_the_other(HERE_FOR_OTHER, 7999))
        for port in (7880, 7881, 7882, 5349, 3478):
            check('the other computer gets no connection on port %d' % port,
                  not any(from_the_other(address, port) for address in (HERE_FOR_OTHER, PUBLIC, OWN)))
        seen = set()
        out = call(library, seen)
        check('a call has sound', out['sound'])
        check('over UDP to the address on the private network', bool(out.get('ways')) and all(
            way.endswith(' udp %s:7882' % OWN) for way in out['ways']))
        check('no relay and no outside server is named to the app', bool(out['given']) and set(out['given']) == {'stun:' + configure.NO_STUN},
              str(out['given']))
        check('it listens on nothing more during a call', seen == {signal, media}, str(sorted(seen)))
        check('the health check is content right after a call', health()[0] == 0, str(health()))

        print('\n2. With a public address, for calls with people on other Matrix servers')
        start(folder, PUBLIC)
        check('the call server starts', up())
        ours, found = listening()
        check('the same port on that one address more', ours == {signal, media, open_media}, str(sorted(ours)))
        check('the health check is content', health()[0] == 0, str(health()))
        seen = set()
        check('a call has sound', call(library, seen)['sound'])
        check('it listens on nothing more during a call', seen == {signal, media, open_media}, str(sorted(seen)))
        import ipaddress
        check("the server's own check takes it when told", checks.listeners(found, ipaddress.IPv4Address(PUBLIC)) == [])
        check('and says that it is open when not', bool(checks.listeners(found)), str(checks.listeners(found)))
        configure.write(folder / 'check.sh', configure.call_check(values()).encode(), 0)
        code, words = health()
        check("the default's health check fails on it", code != 0 and 'CALLS OPEN' in words, words)

        print("\n3. The old ways in, put back by hand: the checks notice")
        for what, change in (('media over TCP', {'rtc': {'tcp_port': 7881}}),
                             ('the relay', {'turn': {'enabled': True, 'domain': 'chat-turn.example.net', 'tls_port': 5349,
                                                     'external_tls': True, 'udp_port': 0}}),
                             ('every interface', {'rtc': {'interfaces': {}, 'ips': {}}})):
            start(folder, change=change)
            started = up()
            code, words = health()
            check(what + ': the health check fails', started and code != 0 and 'CALLS OPEN' in words, words)
            _, found = listening()
            check(what + ": the server's own check fails", bool(checks.listeners(found)), str(checks.listeners(found)))

        print('\n4. The private network comes up after the start (a restart of the host)')
        ip('addr del %s/32 dev tailscale0' % OWN)
        start(folder)
        threading.Timer(8, lambda: ip('addr add %s/32 dev tailscale0' % OWN)).start()
        check('the call server starts', up(40))
        ours, _ = listening()
        check('and listens there', ours == {signal, media}, str(sorted(ours)))

        print('\n5. The private network never comes up')
        ip('addr del %s/32 dev tailscale0' % OWN)
        start(folder)
        check('no call server', not up(70))
        check('it says why and ends, so that Docker starts it again', 'CALLS CLOSED' in logs() and
              run('docker', 'inspect', '-f', '{{.State.ExitCode}}', 'call').stdout.strip() == '1')
    finally:
        if failed:
            print(logs()[-3000:])
        run('docker', 'rm', '-f', 'call', check=False)
    print('\n%s' % ('FAILED: ' + '; '.join(failed) if failed else 'everything passed'))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1]))
