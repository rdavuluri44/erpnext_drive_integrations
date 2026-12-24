#!/usr/bin/env python3
"""Restrict the isolated test workspace to local apps and its existing SSO.

Run as root before restoring business data. Does not alter host traffic or other
Docker networks. IPv6 must be disabled on this dedicated workspace network.
"""
import argparse
import hashlib
import ipaddress
import json
from pathlib import Path
import socket
import secrets
import subprocess
import urllib.parse


def allowed_sso_addresses(profile,resolve=None):
    """SSO's public IPv4 addresses plus any private (e.g. tailnet) addresses the
    proxy is pinned to for SSO through `proxy_hosts`; only the SSO host's."""
    resolve=resolve or (lambda host:{row[4][0] for row in socket.getaddrinfo(host,443,socket.AF_INET)})
    sso=profile['hosts']['sso']
    addresses=set(resolve(sso))
    pinned=(profile.get('proxy_hosts') or {}).get(sso)
    if pinned:addresses.add(str(ipaddress.IPv4Address(pinned)))
    return addresses


PUSH_HOSTS=('oauth2.googleapis.com','fcm.googleapis.com')


def allowed_push_addresses(profile,resolve=None):
    """P289 (owner, 17 December 2026): with `test_push.enabled`, the IPv4 addresses of Google's two push hosts, the
    sign-in for the phone-alert key and the send call, so the test ERP can ring the test phones; nothing else of
    Google's. Off (no addresses) unless the profile turns it on."""
    if not (profile.get('test_push') or {}).get('enabled'):return set()
    resolve=resolve or (lambda host:{row[4][0] for row in socket.getaddrinfo(host,443,socket.AF_INET)})
    addresses=set()
    for host in PUSH_HOSTS:addresses|={str(ipaddress.IPv4Address(a)) for a in resolve(host)}
    return addresses


def camera_recorder(profile):
    """(IPv4 address, port) of the camera recorder from `test_cameras.recorder_url`, or (None, None)."""
    url=(profile.get('test_cameras') or {}).get('recorder_url')
    if not url:return None,None
    parts=urllib.parse.urlsplit(url)
    if parts.scheme!='https' or not parts.port:raise ValueError('test_cameras.recorder_url must be https://<IPv4>:<port>')
    return str(ipaddress.IPv4Address(parts.hostname)),int(parts.port)


def local_proxy_rule(gateway):
    """P140: arguments for the one rule that lets the workspace reach this host's own proxy, and nothing else. The
    workspace addresses the host on Docker's default bridge (host-gateway) on 443; Docker forwards that to the proxy
    container, so the rule matches the connection's ORIGINAL destination: the bridge address, port 443, as rewritten by
    Docker's own port mapping (ctstate DNAT). Other destinations, ports and other hosts stay refused."""
    gateway=str(ipaddress.IPv4Address(gateway))
    return ['-p','tcp','-m','conntrack','--ctstate','DNAT','--ctorigdst',gateway+'/32','--ctorigdstport','443','-j','ACCEPT']


def bridge_gateway():
    """Docker's default bridge address on this host (what host-gateway resolves to)."""
    bridge=json.loads(subprocess.check_output(['docker','network','inspect','bridge']))[0]
    return next(row['Gateway'] for row in bridge['IPAM']['Config'] if row.get('Gateway'))


def apply(profile):
    if profile.get('tier')!='test':raise ValueError('Only test egress may be restricted')
    network=json.loads(subprocess.check_output(['docker','network','inspect',profile['network']]))[0]
    if network.get('EnableIPv6'):raise ValueError('Disable IPv6 on the isolated test network first')
    subnet=str(ipaddress.ip_network(profile['network_subnet']))
    if subnet not in {row.get('Subnet') for row in network['IPAM']['Config']}:
        raise ValueError('Runtime subnet does not match the selected Docker network')
    chain='CTEST-'+hashlib.sha256(profile['instance'].encode()).hexdigest()[:12]
    def call(*args,check=True):
        return subprocess.run(['iptables','-w','10',*args],check=check,capture_output=True)
    exists=call('-S',chain,check=False).returncode==0
    if not exists:call('-N',chain)
    # Populate a fresh chain while the fixed source rule remains fail-closed.
    staging=chain+'-'+secrets.token_hex(3)
    call('-N',staging)
    call('-A',staging,'-m','conntrack','--ctstate','ESTABLISHED,RELATED','-j','ACCEPT')
    call('-A',staging,'-d',subnet,'-j','ACCEPT')
    addresses=allowed_sso_addresses(profile)
    for address in sorted(addresses):
        call('-A',staging,'-d',str(ipaddress.ip_address(address)),'-p','tcp','--dport','443','-j','ACCEPT')
    smtp=profile.get('test_form_smtp')
    if smtp and smtp.get('address'):
        # P38: owner-approved form emails reach only this SMTP address/port.
        call('-A',staging,'-d',str(ipaddress.IPv4Address(smtp['address'])),'-p','tcp','--dport',str(int(smtp.get('port',465))),'-j','ACCEPT')
    push=allowed_push_addresses(profile)
    for address in sorted(push):
        # P289: only Google's push hosts, only on 443.
        call('-A',staging,'-d',address,'-p','tcp','--dport','443','-j','ACCEPT')
    address,port=camera_recorder(profile)
    if address:
        # P87: the Cameras application reaches only the recorder's own address and port.
        call('-A',staging,'-d',address,'-p','tcp','--dport',str(port),'-j','ACCEPT')
    # P140: the chat call token service reaches this host's own proxy (the call host's name) and nothing beyond it.
    call('-A',staging,*local_proxy_rule(bridge_gateway()))
    call('-A',staging,'-j','REJECT')
    # Only this workspace source subnet jumps through this instance's chain.
    if call('-C','DOCKER-USER','-s',subnet,'-j',chain,check=False).returncode:
        call('-A',chain,'-j','REJECT')
        call('-I','DOCKER-USER','1','-s',subnet,'-j',chain)
    # Replace the sole jump atomically, without an empty accepting interval.
    call('-R',chain,'1','-j',staging)
    # P289: the tool now runs again on a timer (Google's addresses change), so earlier staging chains are removed.
    for old in stale_staging_chains(call('-S').stdout.decode(),chain,staging):
        call('-F',old,check=False);call('-X',old,check=False)
    return {'restricted_network':profile['network'],'sso_ipv4_addresses':len(addresses),
            'push_ipv4_addresses':len(push)}


def stale_staging_chains(rules,chain,current):
    """Staging chains of this instance (`<chain>-<hex>`) other than the one now in use."""
    names={line.split()[1] for line in rules.splitlines() if line.startswith('-N ')}
    return sorted(n for n in names if n.startswith(chain+'-') and n!=current)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--profile',required=True)
    print(apply(json.loads(Path(parser.parse_args().profile).read_text())))
