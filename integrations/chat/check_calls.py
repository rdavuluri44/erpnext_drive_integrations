#!/usr/bin/env python3
"""Is the call server closed to the internet? Run on the chat server, as root (P140; owner, 25 December 2026).

    sudo python3 check_calls.py                         calls with people on other Matrix servers: No (the default)
    sudo python3 check_calls.py --public 203.0.113.7    Yes, on this server's own public address

Read-only. It looks at what really runs, not at settings:

* the call server's program listens on two places only: signalling (TCP 7880) on Docker's bridge, where the proxy reaches
  it, and media (UDP 7882) on this server's address on the private network; with `--public` on that one address too;
* nothing at all listens on the ports of the old ways in: 7881 (media over TCP) and 5349 (the relay);
* this server's node carries `tag:erp`: the private network's policy lets the thin clients and the Windows clients reach
  UDP 7882 on that tag only;
* No: the chat server answers no other Matrix server. Yes: it does.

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


def run(*command):
    return subprocess.run(command, check=True, capture_output=True, text=True, timeout=30).stdout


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
    parser.add_argument('--only', choices=('listeners', 'node', 'federation'), help='one of the three looks')
    args = parser.parse_args(argv)
    looks = {'listeners': lambda: listeners(sockets(run('ss', '-H', '-lntup')), args.public),
             'node': lambda: node(json.loads(run('tailscale', 'status', '--json', '--peers=false'))),
             'federation': lambda: federation([status_of(args.chat + path) for path in FEDERATION], args.public)}
    result = 0
    for name, look in looks.items():
        if args.only in (None, name):
            try:
                wrong = look()
            except (OSError, ValueError, subprocess.SubprocessError) as error:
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
