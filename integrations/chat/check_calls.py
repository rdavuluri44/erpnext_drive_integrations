#!/usr/bin/env python3
"""Is the call server closed to the internet, and does Chat take a file? Run on the chat server, as root (P140; owner, 25 December 2026; P17).

    sudo python3 check_calls.py                         calls with people on other Matrix servers: No (the default)
    sudo python3 check_calls.py --public 203.0.113.7    Yes, on this server's own public address

Read-only. It looks at what really runs, not at settings:

* the call server's program listens on two places only: signalling (TCP 7880) on Docker's bridge, where the proxy reaches
  it, and media (UDP 7882) on this server's address on the private network; with `--public` on that one address too;
* nothing at all listens on the ports of the old ways in: 7881 (media over TCP) and 5349 (the relay);
* this server's node carries `tag:erp`: the private network's policy lets the thin clients and the Windows clients reach
  UDP 7882 on that tag only;
* No: the chat server answers no other Matrix server. Yes: it does;
* the chat server takes a small picture and refuses a program: its own look at files and its virus scanner, asked inside
  its container as for an upload. Nothing is stored and nobody's account is used.

It does not see a port that a router or a cloud's own load balancer in front of this server passes on.
Prints one line for each point. Exit: 0 all as it should be, 2 something is open or missing, 1 it could not look.
"""
import argparse
import ipaddress
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request

PRIVATE = ipaddress.ip_network('100.64.0.0/10')
SIGNAL_PORT, MEDIA_PORT, GONE = 7880, 7882, (7881, 5349)
TAG = 'tag:erp'
# Two of the addresses other Matrix servers use; Synapse answers 404 there while they are off.
FEDERATION = ('/_matrix/federation/v1/version', '/_matrix/key/v2/server')
SOCKET = re.compile(r'^(tcp|udp)\s+\S+\s+\S+\s+\S+\s+(\S+):(\d+)\s+\S+\s*(.*)$')


def sockets(text):
    """(protocol, address or None for every address, port, is the call server's) of each line of `ss -H -lntup`."""
    found = []
    for line in filter(str.strip, text.splitlines()):
        parts = SOCKET.match(line.strip())
        if not parts:
            raise ValueError('a line of ss was not understood')
        name = parts[2].strip('[]').split('%')[0].strip('[]')
        address = None if name in ('*', '0.0.0.0', '::') else ipaddress.ip_address(name)
        if getattr(address, 'ipv4_mapped', None):
            address = address.ipv4_mapped
        found.append((parts[1], address, int(parts[3]), '"livekit-server"' in parts[4]))
    return found


def listeners(found, public=None):
    """What is wrong with the listeners, in words."""
    wrong, media = [], set()
    for protocol, address, port, ours in found:
        where = '%s %s port %d' % (protocol.upper(), address or 'on every address', port)
        if port in GONE:
            wrong.append('listens where nothing may: ' + where)
        elif ours or port in (SIGNAL_PORT, MEDIA_PORT):
            if protocol == 'udp' and port == MEDIA_PORT and address and address.version == 4 \
                    and (address in PRIVATE or address == public):
                media.add(address)
            elif not (protocol == 'tcp' and port == SIGNAL_PORT and address and address.is_private
                      and not address.is_loopback):
                wrong.append('the call server is open: ' + where)
    if not [address for address in media if address in PRIVATE]:
        wrong.append('no media port on the private network: nobody can hear anybody')
    if public and public not in media:
        wrong.append('no media port on the public address')
    return wrong


def node(status):
    """What is wrong with this server's node on the private network (`tailscale status --json`)."""
    me = status.get('Self') or {}
    if not me.get('Online'):
        return ['this server is not connected to the private network']
    return [] if TAG in (me.get('Tags') or []) else [
        "this server's node does not carry %s: no thin client and no Windows client reaches its calls" % TAG]


def federation(answers, public=None):
    """`answers`: the HTTP status of each address of FEDERATION."""
    if public:
        return [] if all(status == 200 for status in answers) else ['the chat server does not answer other Matrix servers']
    return [] if all(status == 404 for status in answers) else ['the chat server answers other Matrix servers']


# Runs inside the chat server's container, with its settings and its own rules.
LOOK = r"""
import json, os, tempfile
import company_rules as rules
with open(os.environ['SYNAPSE_CONFIG_PATH']) as settings:
    given = next(one['config'] for one in json.load(settings)['modules'] if one['module'].startswith('company_rules.'))
with tempfile.TemporaryDirectory() as folder:
    path = os.path.join(folder, 'picture')
    with open(path, 'wb') as file:
        file.write(b'\x89PNG\r\n\x1a\n' + bytes(40))
    scanner = given.get('virus_scan')
    print(json.dumps({'picture': rules.file_rule(path) if given.get('file_rule') else '',
                      'scanner': rules.scan_file(path, scanner['host'], int(scanner['port']), 60) if scanner else 'clean',
                      'program': rules.file_rule('-', 'setup.exe') if given.get('file_rule') else 'program'}))
"""


def files(answers):
    """What is wrong with the chat server's look at files."""
    if not answers:
        return ['no chat server runs here']
    wrong = []
    for said in answers:
        if said['picture']:
            wrong.append('a picture is refused, so every upload is: ' + said['picture'])
        if said['scanner'] != 'clean':
            wrong.append('the virus scanner does not pass a picture, so every upload is refused: ' + said['scanner'])
        if said['program'] != 'program':
            wrong.append('a program is not refused: ' + (said['program'] or 'it may pass'))
    return wrong


def asked_inside():
    """The answer of each chat server on this host (test and production may share one), asked as the user it runs as."""
    found = run('docker', 'ps', '-q', '--filter', 'label=com.docker.compose.service=synapse', '--filter', 'label=com.docker.compose.oneoff=False').split()
    return [json.loads(run('docker', 'exec', '--user', '991:991', one, 'python', '-B', '-c', LOOK, seconds=180).splitlines()[-1]) for one in found]


def run(*command, seconds=30):
    return subprocess.run(command, check=True, capture_output=True, text=True, timeout=seconds).stdout


def status_of(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as answer:
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--public', type=ipaddress.IPv4Address, help="Yes: this server's own public address")
    parser.add_argument('--chat', default='http://127.0.0.1:8040', help='the chat server on this host')
    parser.add_argument('--only', choices=('listeners', 'node', 'federation', 'files'), help='one of the four looks')
    args = parser.parse_args(argv)
    looks = {'listeners': lambda: listeners(sockets(run('ss', '-H', '-lntup')), args.public),
             'node': lambda: node(json.loads(run('tailscale', 'status', '--json', '--peers=false'))),
             'federation': lambda: federation([status_of(args.chat + path) for path in FEDERATION], args.public),
             'files': lambda: files(asked_inside())}
    result = 0
    for name, look in looks.items():
        if args.only in (None, name):
            try:
                wrong = look()
            except (OSError, ValueError, LookupError, subprocess.SubprocessError) as error:
                print('%s: could not look (%s)' % (name, error.__class__.__name__))
                result = result or 1
                continue
            for each in wrong:
                print('%s: WRONG: %s' % (name, each))
                result = 2
            if not wrong:
                print('%s: ok' % name)
    return result


if __name__ == '__main__':
    sys.exit(main())
