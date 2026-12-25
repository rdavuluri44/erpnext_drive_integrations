#!/usr/bin/env python3
"""Write the Synapse and Matrix Authentication Service (MAS) configuration from the stack's environment (P73).

Runs once before the two services start, as the `configure` service of `deployment/stacks/chat.compose.json`, in
the Synapse image (Python with `cryptography`). Neither service reads secrets from environment variables, and the
MAS image has no shell, so the settings the renderer puts in this service's environment become two files:

* `/synapse-config/homeserver.yaml` for Synapse (uid 991);
* `/mas-config/config.yaml` and `/mas-config/signing.pem` for MAS (uid 65532).

Both files are written as JSON, which is valid YAML, so no YAML library is needed. The MAS signing key is made
once and kept: replacing it would sign every session out. Choices fixed here (owner, 27 November 2026): sign-in
only through the upstream sign-in service (no passwords, no registration), and people cannot change the name or
mail address that comes from the sign-in service. Owner, 29 November 2026: no room is ever encrypted (a small rule
module, `company_rules.py`, written next to the configuration, refuses it), and chatting with other Matrix servers
is a switch for the administrator (`FEDERATION`), off unless the profile turns it on. Owner, 29 November 2026
(P18, P73): chat is used only in the Desk's chat screen and in our phone app, so MAS knows exactly those two
clients (`DESK_CLIENT_ID`, `APP_CLIENT_ID`), the old-style login other chat apps use is not served, and no other
app can register itself (the proxy refuses MAS's registration address; `tools/prepare_ingress.py`); the app's sign-in
returns only through its verified https App Link (`APP_REDIRECT`, P147, 6 December 2026). Owner, 1 December
2026 (P140): calls through our own call server, a switch for the administrator (`CALLS`); with it on, this script
also writes `/call-config/livekit.yaml` for the call server. Owner, 16 December 2026 (P273): every uploaded file is
scanned by the shared virus scanner before it is stored, and refused when infected or when it cannot be scanned
(`VIRUS_SCAN`, on unless a deployment without the scanner stack turns it off).

Owner, 1 December 2026 (P146): the `links` service of the stack serves the discovery files for the server name when
that name is the company's own domain rather than the chat address. (Its https return link on the chat address,
`/phone/chat`, and the assetlinks.json proving it were replaced on 6 December 2026 by the owner's decision C2: the
app's sign-in returns through `https://<ERP host>/chat-signed-in`, whose proof the business system serves.)
Alerts go to Google through our filter (`alerts_filter.py`), which keeps only IDs and counts (CHAT-16).
"""
import hashlib
import ipaddress
import json
import os
import re
import sys
from pathlib import Path

SYNAPSE_UID, MAS_UID = 991, 65532
REQUIRED = ('CHAT_SERVER_NAME', 'CHAT_PUBLIC_URL', 'CHAT_AUTH_URL', 'SYNAPSE_DB_PASSWORD', 'MAS_DB_PASSWORD',
            'SHARED_SECRET', 'MACAROON_SECRET', 'FORM_SECRET', 'MAS_ENCRYPTION_SECRET', 'UPSTREAM_ID',
            'UPSTREAM_ISSUER', 'UPSTREAM_CLIENT_ID', 'UPSTREAM_CLIENT_SECRET', 'UPSTREAM_NAME', 'LOCALPART_TEMPLATE',
            'BRIDGE_AS_TOKEN', 'BRIDGE_HS_TOKEN', 'NETWORK_SUBNET', 'ALERTS_APP_ID', 'FEDERATION',
            'CHAT_WEB_URL', 'APP_REDIRECT', 'CALLS', 'CALL_URL', 'CALL_TURN_HOST', 'CALL_KEY', 'CALL_SECRET',
            'CALL_INTERFACES', 'CALL_SIGNAL_ADDRESS', 'CALL_AS_TOKEN', 'CALL_HS_TOKEN')
# Settings with a default here, so an older stack definition without them still renders.
OPTIONAL = ('VIRUS_SCAN', 'CALL_RELAY_ADDRESSES')
FEDERATION_VALUES = ('off', 'on')
# Calls (P140, owner 1 December 2026): voice and video calls with screen sharing, through Element Call and our own
# call server (LiveKit) with Element's token service (lk-jwt-service), both services of this stack (compose profile
# `calls`). A switch for the administrator in the profile: `on` where the profile names the call hosts.
CALL_VALUES = ('off', 'on')
# Virus scanning of every upload (P273, owner 16 December 2026): the shared scanner of the `scanner` stack, reached on
# the scanner network under this name. `on` by default; `off` only for a deployment without the scanner stack.
VIRUS_SCAN_VALUES = ('on', 'off')
SCANNER = {'host': 'clamav', 'port': 3310, 'timeout': 120}
# The call server's fixed ports on the host: signalling (behind the proxy), media over UDP (one port for every
# call) and over TCP for people on the same network or the tailnet, and the relay (TURN) for people elsewhere,
# without its encryption: the proxy in front ends that and always tells apps port 443.
CALL_SIGNAL_PORT, CALL_TCP_PORT, CALL_UDP_PORT, CALL_TURN_PORT = 7880, 7881, 7882, 5349
INTERFACE = re.compile(r'[a-z][a-z0-9_.@-]{0,14}')
# The relay and private addresses (P140, owner 25 December 2026; register CHAT-11): `CALL_RELAY_ADDRESSES`, empty by default.
# LiveKit's relay passes nothing to private addresses, so a call server that has only such ones needs its own named here.
RELAY_NETWORKS = tuple(ipaddress.ip_network(net) for net in ('10.0.0.0/8', '192.168.0.0/16', '100.64.0.0/10'))
RELAY_ADDRESSES_MAX = 4
DOCKER_INTERFACE = re.compile(r'(docker|br-|veth)')
CALL_CLOSED = 'livekit-relay-closed.yaml'
# The two paths of the call host: the token service and the call server's signalling.
CALL_SERVICE_PATH, CALL_SIGNAL_PATH = 'livekit/jwt', 'livekit/sfu'
# Calls only for a room's members (P140, 22 December 2026): the token service (lk-jwt-service 0.11) runs as an
# application service of Synapse. With its registration it asks Synapse whether the person is joined to the call's
# room (MSC4502) before it hands out a ticket, on every endpoint; Synapse passes the newer call-ticket requests
# (`/_matrix/client/v1/rtc/livekit/...`) to it (MSC4512). Its own user name starts with `_`, which no person can have.
CALL_AUTH_ID, CALL_AUTH_USER = 'call-tokens', '_call_tokens'
CALL_AUTH_URL = 'http://chat-call-auth:8080'
CALL_AUTH_REGISTRATION = 'registration.yaml'
# The only two clients that may sign people in to chat (P18, P73). Both are public clients (a browser page and a
# phone app cannot keep a secret), so their identifiers are not secret. The Desk's chat screen names its own in
# integrations/chat/element-config.json (`oidc_static_clients`); the phone app uses the second.
DESK_CLIENT_ID = '01JDESKCHATWEB000000000000'
APP_CLIENT_ID = '01JAPPCHAT0000000000000000'
# Where the stack mounts our copy of MAS's page templates (integrations/chat/mas-templates, CHAT-10).
TEMPLATES = '/cloud-templates/'
# The phone app's chat sign-in returns through a verified https App Link (P147; owner, 6 December 2026, C2 on #225):
# `https://<ERP host>/chat-signed-in`, on the business system's host, which already serves the app's
# `/.well-known/assetlinks.json` with its signing key fingerprints (portal/native_app.py, P134), as the mail sign-in's
# `/mail-signed-in` does (P148). Android hands such a link only to the app whose key that file names. A private scheme
# (com.example.app:/chat, accepted until 6 December 2026) can be claimed by any app on the phone, so it is refused.
APP_LINK_PATH = '/chat-signed-in'
APP_REDIRECT = re.compile(r'https://[a-z0-9]([a-z0-9.-]*[a-z0-9])?' + re.escape(APP_LINK_PATH))
# What the `links` service serves (written into the `links` volume; see `links()` below), and what it no longer
# serves (removed from the volume).
LINK_FILES = ('matrix-client.json', 'matrix-server.json')
RETIRED_LINK_FILES = ('assetlinks.json', 'chat-return.html')
# No room is encrypted (owner, 29 November 2026), so the company can keep, search and export every message. The
# server enforces it whatever a chat app asks: an encryption setting in a new room's request is dropped (the room is
# made without it), and a later attempt to switch a room to encryption is refused. Rooms made before this rule are
# not changed by it (Matrix cannot switch encryption off in a room).
COMPANY_RULES = '''\"\"\"Company rules for the chat server (written by configure.py; P73, owner 29 November 2026; P273).\"\"\"
import logging
import socket
import struct

ENCRYPTION = 'm.room.encryption'
logger = logging.getLogger(__name__)


def scan_file(path, host, port, timeout):
    """Stream a file to the shared virus scanner (ClamAV's daemon, INSTREAM): 'clean', 'infected:<name>' or
    'error:<reason>'. Runs in a worker thread, never in the server's main loop."""
    try:
        conn = socket.create_connection((host, port), timeout=timeout)
    except OSError as error:
        return 'error:' + error.__class__.__name__
    reply = b''
    with conn, open(path, 'rb') as stream:
        try:
            conn.sendall(b'zINSTREAM\\0')
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    break
                conn.sendall(struct.pack('!L', len(chunk)) + chunk)
            conn.sendall(struct.pack('!L', 0))
        except OSError:
            pass  # the daemon stops reading when a file is above its limit; its answer says so
        try:
            while not reply.endswith(b'\\0'):
                part = conn.recv(4096)
                if not part:
                    break
                reply += part
        except OSError as error:
            if not reply:
                return 'error:' + error.__class__.__name__
    text = reply.rstrip(b'\\0').decode('utf-8', 'replace').strip()
    if text.endswith(' FOUND'):
        return 'infected:' + text[:-len(' FOUND')].split(':', 1)[-1].strip()
    if text.endswith(': OK'):
        return 'clean'
    return 'error:' + (text[:120] or 'no answer')


class CompanyRules:
    def __init__(self, config, api):
        self.api = api
        self.scanner = config.get('virus_scan') or None
        api.register_third_party_rules_callbacks(on_create_room=self.on_create_room,
                                                 check_event_allowed=self.check_event_allowed)
        if self.scanner:
            # P273: every uploaded file is scanned before it is stored; an infected file, or one that could not be
            # scanned (the scanner down), is refused and the person's app shows the upload as failed.
            api.register_spam_checker_callbacks(check_media_file_for_spam=self.check_media_file_for_spam)

    @staticmethod
    def parse_config(config):
        return config or {}

    async def on_create_room(self, requester, request_content, is_requester_admin):
        state = request_content.get('initial_state')
        if isinstance(state, list):
            request_content['initial_state'] = [event for event in state
                                                if not (isinstance(event, dict) and event.get('type') == ENCRYPTION)]

    async def check_event_allowed(self, event, state_events):
        return event.type != ENCRYPTION, None

    async def check_media_file_for_spam(self, file_wrapper, file_info):
        from synapse.module_api import NOT_SPAM
        from synapse.api.errors import Codes
        # Thumbnails are made by the server itself from a file that was already scanned.
        if getattr(file_info, 'thumbnail', None):
            return NOT_SPAM
        result = await self.api.defer_to_thread(scan_file, file_wrapper.path, self.scanner['host'],
                                                int(self.scanner['port']), int(self.scanner.get('timeout', 120)))
        if result == 'clean':
            return NOT_SPAM
        if result.startswith('infected:'):
            logger.warning('Upload refused: virus found (%s), server name %s', result[len('infected:'):],
                           getattr(file_info, 'server_name', None))
        else:
            logger.warning('Upload refused: the virus scanner could not check it (%s)', result[len('error:'):])
        return Codes.FORBIDDEN
'''
# Phone alerts (optional): where an operator has placed Google's service-account key in the key folder, the alert
# gateway (Sygnal) is configured for one app. The app registers the address below as its push address: it is our
# filter (`alerts-filter`, alerts_filter.py), which passes only IDs and counts on to Sygnal; Sygnal itself is on a
# network of its own that Synapse is not on. The name exists only on the stack's own network, so it always resolves
# to an address in NETWORK_SUBNET (it would also resolve on any other network the deployment tool attaches, which
# Synapse may not call).
ALERTS_URL = 'http://alerts-gateway:5000/_matrix/push/v1/notify'
ALERTS_KEY_NAME = 'fcm-key.json'
APP_ID = re.compile(r'[a-zA-Z][a-zA-Z0-9_]*(\.[a-zA-Z][a-zA-Z0-9_]*)+')
# The business system's bot (P73): it creates the rooms, invites people into them and posts; people cannot use
# its name. It needs no admin right: Synapse accepts its invitations for people (auto_accept_invites, below).
BRIDGE_USER = 'erp'
ULID = re.compile(r'[0-7][0-9A-HJKMNP-TV-Z]{25}')
HOST = re.compile(r'[a-z0-9]([a-z0-9.-]*[a-z0-9])?')


def relay_addresses(text, signal_address='', subnet='', interfaces=()):
    """The call server's own addresses its relay may reach: single private or private-network IPv4 addresses. Whether they
    really are this server's is known only on the server, so `call_start` looks there. No value is printed."""
    addresses = []
    for word in filter(None, (part.strip() for part in str(text or '').split(','))):
        try:
            address = ipaddress.IPv4Address(word)
        except ValueError:
            raise ValueError("CALL_RELAY_ADDRESSES must be the call server's own single IPv4 addresses, such as 100.64.0.1, "
                             'without a range (the relay does not speak IPv6)')
        if not any(address in network for network in RELAY_NETWORKS):
            raise ValueError('CALL_RELAY_ADDRESSES must be in 100.64.0.0/10 (the private network), 10.0.0.0/8 or '
                             "192.168.0.0/16: no public, loopback or link-local address, and none of 172.16.0.0/12, where "
                             "Docker's networks are")
        if str(address) == signal_address or (subnet and address in ipaddress.ip_network(subnet)):
            raise ValueError("CALL_RELAY_ADDRESSES must not be an address of Docker's networks")
        if str(address) not in addresses:
            addresses.append(str(address))
    if len(addresses) > RELAY_ADDRESSES_MAX:
        raise ValueError('CALL_RELAY_ADDRESSES takes at most %d addresses' % RELAY_ADDRESSES_MAX)
    if addresses and any(DOCKER_INTERFACE.match(name) for name in interfaces):
        raise ValueError("CALL_INTERFACES must not name Docker's interfaces when CALL_RELAY_ADDRESSES is set")
    return addresses


def settings(env):
    """The checked settings; every problem is named without printing a value."""
    missing = [name for name in REQUIRED if not str(env.get(name) or '').strip()]
    if missing:
        raise ValueError('Missing chat settings: ' + ', '.join(missing))
    values = {name: str(env[name]).strip() for name in REQUIRED}
    if not HOST.fullmatch(values['CHAT_SERVER_NAME']):
        raise ValueError('CHAT_SERVER_NAME must be a host name')
    for name in ('CHAT_PUBLIC_URL', 'CHAT_AUTH_URL', 'UPSTREAM_ISSUER', 'CHAT_WEB_URL'):
        if not values[name].startswith('https://'):
            raise ValueError(name + ' must be an https address')
        if not values[name].endswith('/'):
            values[name] += '/'
    # The discovery files of the `links` service point at the chat address (`links()`), so it is a bare host and
    # nothing else.
    if not (values['CHAT_PUBLIC_URL'].count('/') == 3 and HOST.fullmatch(values['CHAT_PUBLIC_URL'][8:-1])):
        raise ValueError('CHAT_PUBLIC_URL must be https://<host>/, with no port and no path')
    if not ULID.fullmatch(values['UPSTREAM_ID']):
        raise ValueError('UPSTREAM_ID must be a ULID (26 characters)')
    if values['BRIDGE_AS_TOKEN'] == values['BRIDGE_HS_TOKEN']:
        raise ValueError('BRIDGE_AS_TOKEN and BRIDGE_HS_TOKEN must differ')
    try:
        subnet = ipaddress.ip_network(values['NETWORK_SUBNET'])
    except ValueError:
        raise ValueError('NETWORK_SUBNET must be a network such as 172.30.250.0/24')
    if not subnet.is_private or subnet.prefixlen < 24:
        raise ValueError('NETWORK_SUBNET must be a private network of at most 256 addresses')
    if not APP_ID.fullmatch(values['ALERTS_APP_ID']):
        raise ValueError('ALERTS_APP_ID must be an app ID such as com.example.app')
    values['FEDERATION'] = values['FEDERATION'].lower()
    if values['FEDERATION'] not in FEDERATION_VALUES:
        raise ValueError('FEDERATION must be off or on')
    if not APP_REDIRECT.fullmatch(values['APP_REDIRECT']):
        raise ValueError("APP_REDIRECT must be the app's https App Link on the business system's host: "
                         'https://<ERP host>' + APP_LINK_PATH)
    values['VIRUS_SCAN'] = str(env.get('VIRUS_SCAN') or 'on').strip().lower()
    if values['VIRUS_SCAN'] not in VIRUS_SCAN_VALUES:
        raise ValueError('VIRUS_SCAN must be on or off')
    values['CALLS'] = values['CALLS'].lower()
    if values['CALLS'] not in CALL_VALUES:
        raise ValueError('CALLS must be off or on')
    if not values['CALL_URL'].startswith('https://'):
        raise ValueError('CALL_URL must be an https address')
    if not values['CALL_URL'].endswith('/'):
        values['CALL_URL'] += '/'
    if not HOST.fullmatch(values['CALL_URL'][len('https://'):-1]):
        raise ValueError('CALL_URL must be https:// and a host name only')
    if not HOST.fullmatch(values['CALL_TURN_HOST']):
        raise ValueError('CALL_TURN_HOST must be a host name')
    if len(values['CALL_SECRET']) < 32 or values['CALL_KEY'] == values['CALL_SECRET']:
        raise ValueError('CALL_SECRET must have at least 32 characters and differ from CALL_KEY')
    interfaces = [name.strip() for name in values['CALL_INTERFACES'].split(',') if name.strip()]
    if not interfaces or not all(INTERFACE.fullmatch(name) for name in interfaces):
        raise ValueError('CALL_INTERFACES must name network interfaces, such as eth0,tailscale0')
    values['CALL_INTERFACES'] = interfaces
    # The call server's signalling listens only on the host's address on Docker's default bridge, where the proxy
    # reaches it (`host.docker.internal`), never on the office network or the tailnet, where it would skip the
    # proxy and its TLS (P140, 2 December 2026).
    try:
        signal = ipaddress.ip_address(values['CALL_SIGNAL_ADDRESS'])
    except ValueError:
        raise ValueError("CALL_SIGNAL_ADDRESS must be the host's address on Docker's default bridge, such as 172.17.0.1")
    if not signal.is_private or signal.is_loopback or signal.is_unspecified:
        raise ValueError("CALL_SIGNAL_ADDRESS must be the host's private address on Docker's default bridge, not "
                         'a loopback, unspecified or public address')
    values['CALL_SIGNAL_ADDRESS'] = str(signal)
    values['CALL_RELAY_ADDRESSES'] = relay_addresses(env.get('CALL_RELAY_ADDRESSES'), str(signal),
                                                     values['NETWORK_SUBNET'], interfaces)
    # The token service's two tokens: one lets it act for any person here (to ask about room membership), the other
    # proves to it that a request comes from Synapse. Generated by the renderer; never the bot's. Used only with
    # calls on.
    tokens = (values['CALL_AS_TOKEN'], values['CALL_HS_TOKEN'])
    if values['CALLS'] == 'on' and (min(len(token) for token in tokens) < 32 or len(set(tokens)) < 2
                                    or set(tokens) & {values['BRIDGE_AS_TOKEN'], values['BRIDGE_HS_TOKEN']}):
        raise ValueError('CALL_AS_TOKEN and CALL_HS_TOKEN must have at least 32 characters, differ from each other '
                         "and from the bot's tokens")
    return values


def call_addresses(values):
    """The address apps open for a call's signalling and the token service's address."""
    host = values['CALL_URL'][len('https://'):-1]
    return 'wss://%s/%s' % (host, CALL_SIGNAL_PATH), 'https://%s/%s' % (host, CALL_SERVICE_PATH)


def homeserver(values):
    outside = values['FEDERATION'] == 'on'
    names = ['client', 'federation'] if outside else ['client']
    config = {
        'server_name': values['CHAT_SERVER_NAME'],
        'public_baseurl': values['CHAT_PUBLIC_URL'],
        'pid_file': '/data/homeserver.pid',
        'listeners': [{'port': 8008, 'type': 'http', 'tls': False, 'x_forwarded': True, 'bind_addresses': ['0.0.0.0'],
                       'resources': [{'names': names, 'compress': False}]}],
        'database': {'name': 'psycopg2', 'args': {
            'user': 'synapse', 'password': values['SYNAPSE_DB_PASSWORD'], 'dbname': 'synapse',
            'host': 'database-synapse', 'port': 5432, 'cp_min': 2, 'cp_max': 10}},
        'media_store_path': '/data/media_store',
        'signing_key_path': '/data/signing.key',
        'max_upload_size': '50M',
        'report_stats': False,
        'macaroon_secret_key': values['MACAROON_SECRET'],
        'form_secret': values['FORM_SECRET'],
        # Sign-in only through MAS, which sends people to the upstream sign-in service.
        'enable_registration': False,
        'password_config': {'enabled': False},
        'matrix_authentication_service': {'enabled': True, 'endpoint': 'http://mas:8080/',
                                          'secret': values['SHARED_SECRET']},
        # Other Matrix servers (owner, 29 November 2026: the administrator's switch, off for now). Off: no other
        # server is contacted or answered. On: people may chat with people of other servers; the company's own
        # rooms stay on this server whatever the switch says (the bot makes them unfederated). The room directory
        # is never shown to other servers, and only people of this server can invite here without a tap.
        'trusted_key_servers': [],
        'allow_public_rooms_over_federation': False,
        # No room is encrypted (COMPANY_RULES, above); chat apps are told so through the client discovery file.
        'encryption_enabled_by_default_for_room_type': 'off',
        'modules': [{'module': 'company_rules.CompanyRules',
                     'config': {'virus_scan': dict(SCANNER)} if values['VIRUS_SCAN'] == 'on' else {}}],
        'extra_well_known_client_content': {'io.element.e2ee': {'default': False, 'force_disable': True}},
        'url_preview_enabled': False,
        'enable_room_list_search': True,
        # The business system's bot signs in with its own token (bridge(), below).
        'app_service_config_files': ['/config/bridge.yaml'],
        # An invitation from someone on this server is accepted at once, so the bot can put a person into their
        # site room (and a colleague's one-to-one chat opens) without a tap. Nobody outside can invite: no federation.
        'auto_accept_invites': {'enabled': True, 'only_for_direct_messages': False, 'only_from_local_users': True},
        # Synapse refuses to send alerts to private addresses unless they are named. Only this stack's own network
        # is named, so the one private place an alert can go is the gateway next to it.
        'ip_range_whitelist': [values['NETWORK_SUBNET']],
        # Review of 3233775: with other servers switched off, Synapse calls nothing outside this stack's own network
        # (alerts go to our filter there; nothing else of Synapse's goes out).
        # Owner, 1 December 2026 (P146, C7): only a room's and an event's IDs may pass through Google. This leaves
        # the message body out, but Synapse still sends the sender, their display name and the room's name to a
        # pusher that did not ask for `event_id_only`: our filter in front of the gateway (alerts_filter.py) drops
        # them whatever the pusher asked (CHAT-16). The app's number counts rooms with unread messages (Synapse's
        # default, stated so it cannot change under us).
        'push': {'include_content': False, 'group_unread_count_by_room': True},
    }
    if outside:
        # Other servers find this one through the discovery file on its own name (port 443, through the proxy).
        config['serve_server_wellknown'] = True
    else:
        config['federation_domain_whitelist'] = []
        config['ip_range_blacklist'] = ['0.0.0.0/0', '::/0']
    if values['CALLS'] == 'on':
        signal, service = call_addresses(values)
        # Element Call (P140): apps find the call server through Synapse (`/_matrix/client/v1/rtc/transports`)
        # and, for older apps, the client discovery file. Only the `livekit` kind with its token service: the
        # Element Call inside Element Web 1.12.36 and Element X (0.28.x) cannot use the newer `m.livekit` kind in
        # a chat app, and an app that could would pick it and find no token service behind Synapse.
        config['matrix_rtc'] = {'transports': [{'type': 'livekit', 'url': signal, 'livekit_service_url': service}]}
        config['extra_well_known_client_content']['org.matrix.msc4143.rtc_foci'] = [
            {'type': 'livekit', 'livekit_service_url': service}]
        # The token service as an application service (call_auth(), below): Synapse lets it ask whether a person is
        # joined to a room (MSC4502) and passes it the newer call-ticket requests (MSC4512).
        config['app_service_config_files'] = config['app_service_config_files'] + ['/config/call-auth.yaml']
        config['experimental_features'] = {'msc4143_enabled': True, 'msc4502_enabled': True, 'msc4512_enabled': True}
        # A call keeps a "has left" message waiting on the server, sent when an app vanishes (MSC4140).
        config['max_event_delay_duration'] = '24h'
        config['rc_message'] = {'per_second': 0.5, 'burst_count': 30}
        config['rc_delayed_event_mgmt'] = {'per_second': 1, 'burst_count': 20}
        # The token service checks a person's OpenID token at this server's `openid` interface, found through the
        # server discovery file (port 443). Without other servers that is all the federation side answers.
        if not outside:
            config['listeners'][0]['resources'][0]['names'].append('openid')
            config['serve_server_wellknown'] = True
    return config


def all_but(addresses):
    """Every address but these, as ranges."""
    rest = [ipaddress.ip_network('0.0.0.0/0')]
    for address in addresses:
        one = ipaddress.ip_network(address)
        rest = [part for net in rest for part in (net.address_exclude(one) if one.subnet_of(net) else [net])]
    return [str(net) for net in sorted(rest)] + ['::/0']


def call_start(values):
    """How the call server starts (`/bin/sh` of its image). LiveKit holds the relay to its media port only for addresses the
    host has when LiveKit starts. For any other address in its list every UDP port would be open: another computer that got
    the address, or our own when its network comes up late. So the relay is opened only when every named address is on one of
    CALL_INTERFACES. Otherwise it waits a minute (a restart of the host), then starts with the relay closed, and says so:
    direct calls go on."""
    lines = ['#!/bin/sh', '# Written by configure.py.']
    if values['CALL_RELAY_ADDRESSES']:
        lines += [
            'own() {',
            '  for name in %s; do' % ' '.join('"%s"' % name for name in values['CALL_INTERFACES']),
            '    if ip -4 addr show dev "$name" 2>/dev/null | grep -qF "inet $1/"; then return 0; fi',
            '  done',
            '  return 1',
            '}',
            'try=0',
            'until %s; do' % ' && '.join('own ' + address for address in values['CALL_RELAY_ADDRESSES']),
            '  try=$((try + 1))',
            '  if [ "$try" -gt 20 ]; then',
            '    echo "CALL RELAY CLOSED: an address of CALL_RELAY_ADDRESSES is not on this server" >&2',
            '    exec /livekit-server --config /config/' + CALL_CLOSED,
            '  fi',
            '  sleep 3',
            'done']
    return '\n'.join(lines + ['exec /livekit-server --config /config/livekit.yaml', ''])


def call_server(values, relay_open=True):
    """The call server's configuration (LiveKit). It runs on the host's own network so it can offer people each
    address they can reach it on: the office network and the tailnet (named by CALL_INTERFACES). People elsewhere
    reach it through its relay (TURN over TLS), whose name is CALL_TURN_HOST and whose encryption the proxy ends.

    No outside server takes part. Without `stun_servers`, LiveKit names Google's and Twilio's public STUN servers to every
    app, and asks them itself for each connection. No setting means "none", so the relay's own name stands there. Nothing
    answers on that UDP port, and nothing has to: STUN only tells a device its public address, which neither the direct
    way (office network, tailnet) nor the relay needs.

    With CALL_RELAY_ADDRESSES the relay reaches those addresses and nothing else, and there only the media port (LiveKit's own
    limit for its host). Without `deny_peer_cidrs` it would also pass a caller's packets to any public address."""
    signal, service = call_addresses(values)
    own, limits = values['CALL_RELAY_ADDRESSES'], {}
    if own and relay_open:
        limits = {'allow_restricted_peer_cidrs': [address + '/32' for address in own], 'deny_peer_cidrs': all_but(own)}
    elif own:
        limits = {'deny_peer_cidrs': all_but(())}
    return {
        'port': CALL_SIGNAL_PORT,
        # Signalling (plain HTTP and WebSocket) only where the proxy reaches the host; the media ports and the relay
        # have their own listeners and keep the interfaces above.
        'bind_addresses': [values['CALL_SIGNAL_ADDRESS']],
        'rtc': {'tcp_port': CALL_TCP_PORT, 'udp_port': CALL_UDP_PORT, 'use_external_ip': False,
                'interfaces': {'includes': values['CALL_INTERFACES']},
                'stun_servers': ['%s:%d' % (values['CALL_TURN_HOST'], CALL_TURN_PORT)]},
        'keys': {values['CALL_KEY']: values['CALL_SECRET']},
        # Only the token service makes call rooms, and only for people of this server.
        'room': {'auto_create': False},
        'turn': {'enabled': True, 'domain': values['CALL_TURN_HOST'], 'tls_port': CALL_TURN_PORT,
                 'external_tls': True, 'udp_port': 0, **limits},
        # The token service hears when someone leaves, so their place in the call is cleared.
        'webhook': {'api_key': values['CALL_KEY'], 'urls': [service + '/sfu_webhook']},
        'logging': {'level': 'info'},
    }


def alerts(values, key):
    """The gateway's configuration for one app, from Google's service-account key (already parsed). The key file
    itself is copied next to this configuration; alerts carry what the app asks for when it registers (the app
    asks for the event's ID only, so no name and no text leave the server)."""
    if key.get('type') != 'service_account' or not key.get('project_id') or not key.get('private_key'):
        raise ValueError('The alert key is not a Google service-account key')
    return {
        'http': {'bind_addresses': ['0.0.0.0'], 'port': 5000},
        'log': {'setup': {'version': 1, 'formatters': {'plain': {'format': '%(asctime)s [%(levelname)s] %(message)s'}},
                          'handlers': {'out': {'class': 'logging.StreamHandler', 'formatter': 'plain',
                                               'stream': 'ext://sys.stdout'}},
                          'loggers': {'sygnal': {'level': 'INFO', 'handlers': ['out'], 'propagate': False}},
                          'root': {'level': 'WARNING', 'handlers': ['out']}}},
        'apps': {values['ALERTS_APP_ID']: {'type': 'gcm', 'api_version': 'v1', 'project_id': key['project_id'],
                                           'service_account_file': '/config/' + ALERTS_KEY_NAME}},
    }


def bridge(values):
    """The bot's registration with Synapse: its two tokens, its one user and the room addresses it owns. No
    address to call back: the business system only calls Synapse, never the other way round."""
    server = re.escape(values['CHAT_SERVER_NAME'])
    return {
        'id': 'business-system', 'url': None, 'sender_localpart': BRIDGE_USER, 'rate_limited': False,
        'as_token': values['BRIDGE_AS_TOKEN'], 'hs_token': values['BRIDGE_HS_TOKEN'],
        'namespaces': {'users': [{'exclusive': True, 'regex': '@' + BRIDGE_USER + ':' + server}],
                       'aliases': [{'exclusive': True, 'regex': '#(site|team|notices|space|room|outside)-.*:' + server}],
                       'rooms': []},
    }


def call_auth(values):
    """The call token service's registration with Synapse (P140, 22 December 2026). It covers every person of this
    server without claiming anyone (`exclusive: false`) and receives no room events (`url: null`); it may only ask
    whether a person is joined to a room, and Synapse passes it the `rtc/livekit` requests. The same file is the token
    service's own (`LIVEKIT_AS_REGISTRATION_FILE`), so both sides always hold the same two tokens."""
    server = re.escape(values['CHAT_SERVER_NAME'])
    return {
        'id': CALL_AUTH_ID, 'url': None, 'sender_localpart': CALL_AUTH_USER,
        'as_token': values['CALL_AS_TOKEN'], 'hs_token': values['CALL_HS_TOKEN'],
        'namespaces': {'users': [{'exclusive': False, 'regex': '@.*:' + server}], 'aliases': [], 'rooms': []},
        'io.element.msc4502.scopes': ['urn:matrix:client:io.element.msc4502:rooms:is_joined'],
        'io.element.msc4512.proxy_prefix': 'rtc/livekit',
        'io.element.msc4512.proxy_url': CALL_AUTH_URL,
    }


def discovery(values):
    """The client discovery file (`/.well-known/matrix/client`), the same as Synapse serves on the chat address. The
    `links` service serves it on the server name's own address when that is not the chat address (P146: the server
    name is the company's domain, the chat service its own subdomain), so a chat address `@name:<domain>` leads
    apps to the chat service. Everything else in it is what Synapse adds to its own (with calls on, the call server
    for older apps; P140), so the two never differ."""
    return {'m.homeserver': {'base_url': values['CHAT_PUBLIC_URL']},
            **homeserver(values)['extra_well_known_client_content']}


def federation_discovery(values):
    """`/.well-known/matrix/server` on the server name's address, only where the administrator lets people chat with
    other servers or turns calls on: they reach this one on the chat address, port 443. With calls on (P140), the call
    token service finds Synapse's OpenID check through it, also where the server name is the company's own domain."""
    return {'m.server': values['CHAT_PUBLIC_URL'].split('/')[2] + ':443'}


def links(values):
    """The files of the `links` service, by name; a file that does not apply is None, so nothing stale stays
    behind (no federation and no calls: no server discovery)."""
    def dump(data):
        return (json.dumps(data, indent=1) + '\n').encode()
    return {
        # The app's return page and its assetlinks.json, served here until 6 December 2026 (C2): removed from a
        # volume that still holds them.
        'assetlinks.json': None,
        'chat-return.html': None,
        'matrix-client.json': dump(discovery(values)),
        'matrix-server.json': (dump(federation_discovery(values))
                               if values['FEDERATION'] == 'on' or values['CALLS'] == 'on' else None),
    }


def write_links(values, links_dir):
    """Readable by the web server (it runs as another user) and mounted read-only there. Nothing secret is in
    these files."""
    for name, data in links(values).items():
        path = links_dir / name
        if data is None:
            if path.exists():
                path.unlink()
            continue
        links_dir.mkdir(parents=True, exist_ok=True)
        staged = path.with_name(name + '.new')
        staged.write_bytes(data)
        staged.chmod(0o644)
        staged.replace(path)


def encryption_key(secret):
    """MAS wants 32 bytes in hex; the renderer makes URL-safe text. The same secret always gives the same key."""
    return hashlib.sha256(('mas-encryption:' + secret).encode()).hexdigest()


def mas(values):
    return {
        'http': {
            'public_base': values['CHAT_AUTH_URL'],
            'listeners': [{'name': 'web', 'binds': [{'address': '[::]:8080'}],
                           # no 'compat': the old-style login (/login) that other chat apps use is not served
                           'resources': [{'name': name} for name in
                                         ('discovery', 'human', 'oauth', 'graphql', 'assets')]},
                          {'name': 'internal', 'binds': [{'address': '[::]:8081'}], 'resources': [{'name': 'health'}]}],
        },
        'database': {'uri': 'postgresql://mas:%s@database-mas:5432/mas?sslmode=disable' % values['MAS_DB_PASSWORD']},
        'matrix': {'kind': 'synapse', 'homeserver': values['CHAT_SERVER_NAME'], 'endpoint': 'http://synapse:8008',
                   'secret': values['SHARED_SECRET']},
        'secrets': {'encryption': encryption_key(values['MAS_ENCRYPTION_SECRET']),
                    'keys': [{'kid': 'chat-1', 'key_file': '/config/signing.pem'}]},
        'passwords': {'enabled': False},
        # Only our two clients (P18, P73): the Desk's chat screen and the phone app. Another app could only use one
        # by receiving its sign-in at the address listed here, which is ours.
        'clients': [
            # Element Web returns to its own address with ?no_universal_links=true (Element 1.12.36; CHAT-9).
            {'client_id': DESK_CLIENT_ID, 'client_name': 'Chat in the Desk', 'client_auth_method': 'none',
             'redirect_uris': [values['CHAT_WEB_URL'], values['CHAT_WEB_URL'] + '?no_universal_links=true']},
            {'client_id': APP_CLIENT_ID, 'client_name': 'Phone app', 'client_auth_method': 'none',
             'redirect_uris': [values['APP_REDIRECT']]},
        ],
        # No signing in on one device by typing a code shown on another.
        'oauth': {'device_code_grant_enabled': False},
        # MAS's own pages, with a consent page that continues by itself for our two clients (CHAT-10): MAS 1.30
        # asks for consent at every sign-in and has no setting to skip it (upstream #6199).
        'templates': {'path': TEMPLATES},
        'account': {'email_change_allowed': False, 'displayname_change_allowed': False,
                    'password_registration_enabled': False, 'password_change_allowed': False,
                    'password_recovery_enabled': False, 'account_deactivation_allowed': False},
        'upstream_oauth2': {'providers': [{
            'id': values['UPSTREAM_ID'], 'human_name': values['UPSTREAM_NAME'], 'issuer': values['UPSTREAM_ISSUER'],
            'client_id': values['UPSTREAM_CLIENT_ID'], 'client_secret': values['UPSTREAM_CLIENT_SECRET'],
            'token_endpoint_auth_method': 'client_secret_basic', 'scope': 'openid profile email chat',
            'claims_imports': {
                # A person's first sign-in makes their chat account at once, without an "import your data" page
                # (every value comes from the sign-in service and cannot be changed).
                'skip_confirmation': True,
                # A chat name already used (also by a deactivated account) is never linked to another person: the
                # sign-in fails instead (review of 3233775; checked against MAS 1.30's configuration check).
                'localpart': {'action': 'require', 'template': values['LOCALPART_TEMPLATE'], 'on_conflict': 'fail'},
                'displayname': {'action': 'force', 'template': '{{ user.name }}'},
                'email': {'action': 'force', 'template': '{{ user.email }}'}},
        }]},
    }


def signing_key():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


def is_root():
    return hasattr(os, 'geteuid') and os.geteuid() == 0


def write(path, data, uid):
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + '.new')
    staged.write_bytes(data)
    staged.chmod(0o600)
    if is_root():
        os.chown(staged, uid, uid)
    staged.replace(path)


def write_alerts(values, key_dir, alerts_dir):
    """With a key in the key folder: the gateway's two files. Without one: no files, so the gateway has nothing
    to start with and no stale key stays behind. Returns whether alerts are configured."""
    source = key_dir / ALERTS_KEY_NAME
    if not source.is_file():
        for name in ('sygnal.yaml', ALERTS_KEY_NAME):
            if (alerts_dir / name).exists():
                (alerts_dir / name).unlink()
        return False
    raw = source.read_bytes()
    try:
        key = json.loads(raw)
    except ValueError:
        raise ValueError('The alert key is not a Google service-account key')
    write(alerts_dir / 'sygnal.yaml', (json.dumps(alerts(values, key), indent=1) + '\n').encode(), 0)
    write(alerts_dir / ALERTS_KEY_NAME, raw, 0)
    return True


def write_calls(values, call_dir, synapse_dir, call_auth_dir):
    """With calls on: the call server's file, and the token service's registration for Synapse and for the token
    service itself (it runs as root in an image without a shell). With calls off: none of them, so neither call
    service has anything to start with and Synapse knows no token service."""
    files = ((call_dir / 'livekit.yaml', lambda: call_server(values), 0),
             (call_dir / CALL_CLOSED, lambda: call_server(values, relay_open=False), 0),
             (synapse_dir / 'call-auth.yaml', lambda: call_auth(values), SYNAPSE_UID),
             (call_auth_dir / CALL_AUTH_REGISTRATION, lambda: call_auth(values), 0),
             (call_dir / 'start.sh', lambda: call_start(values), 0))
    for target, data, uid in files:
        if values['CALLS'] != 'on' or (target.name == CALL_CLOSED and not values['CALL_RELAY_ADDRESSES']):
            if target.exists():
                target.unlink()
            continue
        content = data()
        write(target, (content if isinstance(content, str) else json.dumps(content, indent=1) + '\n').encode(), uid)
    return values['CALLS'] == 'on'


def main(env=os.environ, synapse_dir=Path('/synapse-config'), mas_dir=Path('/mas-config'), data_dir=Path('/data'),
         key_dir=Path('/alerts-key'), alerts_dir=Path('/alerts-config'), links_dir=Path('/links'),
         call_dir=Path('/call-config'), call_auth_dir=Path('/call-auth-config')):
    try:
        values = settings(env)
        with_alerts = write_alerts(values, key_dir, alerts_dir)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    write(synapse_dir / 'homeserver.yaml', (json.dumps(homeserver(values), indent=1) + '\n').encode(), SYNAPSE_UID)
    write(synapse_dir / 'bridge.yaml', (json.dumps(bridge(values), indent=1) + '\n').encode(), SYNAPSE_UID)
    write(synapse_dir / 'company_rules.py', COMPANY_RULES.encode(), SYNAPSE_UID)
    write(mas_dir / 'config.yaml', (json.dumps(mas(values), indent=1) + '\n').encode(), MAS_UID)
    write_links(values, links_dir)
    key = mas_dir / 'signing.pem'
    if not key.exists():
        write(key, signing_key(), MAS_UID)
    with_calls = write_calls(values, call_dir, synapse_dir, call_auth_dir)
    if is_root():
        for folder, uid in ((synapse_dir, SYNAPSE_UID), (mas_dir, MAS_UID), (data_dir, SYNAPSE_UID)):
            if folder.is_dir():
                os.chown(folder, uid, uid)
    print('chat configuration written; signing key kept; phone alerts ' + ('configured' if with_alerts else 'not set up')
          + '; calls ' + ('on' if with_calls else 'off'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
