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
returns only to an https address on the ERP's host (`APP_REDIRECT`, P147, 6 December 2026), which the app reads itself
since P392 (24 December 2026). Owner, 1 December
2026 (P140): calls through our own call server, a switch for the administrator (`CALLS`); with it on, this script
also writes the call server's files. Owner, 25 December 2026: calls run only over the private network, without a relay
on the internet; `CALL_PUBLIC_ADDRESS` opens the call server for calls with people on other Matrix servers. Owner, 16 December 2026 (P273): every uploaded file is
scanned by the shared virus scanner before it is stored, and refused when infected or when it cannot be scanned
(`VIRUS_SCAN`, on unless a deployment without the scanner stack turns it off).

Owner, 1 December 2026 (P146): the `links` service of the stack serves the discovery files for the server name when
that name is the company's own domain rather than the chat address. (Its https return link on the chat address,
`/phone/chat`, and the assetlinks.json proving it were replaced on 6 December 2026 by the owner's decision C2: the
app's sign-in returns through `https://<ERP host>/chat-signed-in`, which the app reads itself since P392.)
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
            'CHAT_WEB_URL', 'APP_REDIRECT', 'CALLS', 'CALL_URL', 'CALL_KEY', 'CALL_SECRET', 'CALL_SIGNAL_ADDRESS',
            'CALL_AS_TOKEN', 'CALL_HS_TOKEN')
# Settings with a default here, so an older stack definition without them still renders.
OPTIONAL = ('VIRUS_SCAN', 'CALL_PUBLIC_ADDRESS', 'DIRECT_FILES')
FEDERATION_VALUES = ('off', 'on')
# Calls (P140, owner 1 December 2026): voice and video calls with screen sharing, through Element Call and our own
# call server (LiveKit) with Element's token service (lk-jwt-service), both services of this stack (compose profile
# `calls`). A switch for the administrator in the profile: `on` where the profile names the call hosts.
CALL_VALUES = ('off', 'on')
# Virus scanning of every upload (P273, owner 16 December 2026): the shared scanner of the `scanner` stack, reached on
# the scanner network under this name. `on` by default; `off` only for a deployment without the scanner stack.
VIRUS_SCAN_VALUES = ('on', 'off')
# Files uploaded to the chat server itself (P181, owner 4 December 2026: files are kept only in Drive). `on` until every app sends
# them through the business system; `off` refuses a message that carries one, and every upload that is not a picture
# (people's and rooms' pictures stay). Files sent before stay readable.
DIRECT_FILES_VALUES = ('on', 'off')
SCANNER = {'host': 'clamav', 'port': 3310, 'timeout': 120}
# The call server's two fixed ports on the host: signalling (TCP, behind the proxy) and media (UDP, one port for every
# call). LiveKit's other two ways in are off: its media port over TCP (7881) can only listen on every address of the
# host, and its relay (TURN) was the way in from the internet.
CALL_SIGNAL_PORT, CALL_UDP_PORT = 7880, 7882
# Media only over the private network (P140; owner, 25 December 2026; register CHAT-11): the address the private network's
# program gives this server, always on this interface and in this range.
CALL_INTERFACE, CALL_NETWORK = 'tailscale0', '100.64.0.0/10'
CALL_NETWORK_REGEX = r'100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.'
# LiveKit has no setting for "no STUN server": an empty list brings Google's and Twilio's back. This one is each device
# itself, on a port where nothing answers, so nobody outside hears of a call.
NO_STUN = '127.0.0.1:9'
CALL_RETIRED = 'livekit-relay-closed.yaml'  # the relay's second file (until 25 December 2026): removed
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
# The phone app's chat sign-in returns to `https://<ERP host>/chat-signed-in` (P147; owner, 6 December 2026, C2 on
# #225), on the business system's host, as the mail sign-in's `/mail-signed-in` does (P148). Since P392 (24 December
# 2026) the app walks this sign-in itself and reads the return inside the app: no browser and no App Link takes part. A
# private scheme (com.example.app:/chat, accepted until 6 December 2026) can be claimed by any app on the phone, so it
# is refused.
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
import json
import logging
import os
import socket
import struct
import subprocess
import sys
import threading

ENCRYPTION = 'm.room.encryption'
FILE_CHECK = '/cloud-file-rule/file_check.py'
TURNS = threading.BoundedSemaphore(2)      # so many files are looked at together; the others wait
NAME_TURNS = threading.BoundedSemaphore(2)     # names alone have turns of their own: a room waits for its message
AT_IT = set()      # whose files are looked at now: one turn a person
WAITS = 600      # of 0.2 seconds
PICTURES = (b'\\x89PNG\\r\\n', b'\\xff\\xd8\\xff', b'GIF8')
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


def file_rule(path, *names):
    """P17: what the table "which files nobody can send" refuses: a kind, '' for nothing, or 'error:...'. It runs beside the chat server."""
    if not os.path.exists(FILE_CHECK):
        return 'error:the program that looks at files is missing (%s)' % FILE_CHECK
    try:
        done = subprocess.run([sys.executable, '-B', FILE_CHECK, 'chat', path, *names], capture_output=True, timeout=30)
        return json.loads(done.stdout)['kind'] or '' if done.returncode == 0 else 'error:it ended with %s' % done.returncode
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        return 'error:' + error.__class__.__name__


def who():
    """Who sends the request that is worked on now, or None when the chat server does not say."""
    try:
        from synapse.logging.context import current_context
        return current_context().request.requester or None
    except (ImportError, AttributeError):
        return None


def file_names(event):
    """The names of the files a message brings, also in the new version of an edited one."""
    content = getattr(event, 'content', None) or {}
    parts = [part for part in (content, content.get('m.new_content')) if hasattr(part, 'get')]
    names = [part.get('filename') or part.get('body') for part in parts if part.get('url') or part.get('file')]
    return [name[:1000] for name in names if isinstance(name, str) and name]


def carries_a_file(event):
    """Whether a message brings a file of the chat server itself: a picture, a sound, a video, a document or a sticker, also as
    the new version of an edited message. A link to a file in Drive is text and has none of these."""
    if event.type == 'm.sticker':
        return True
    if event.type != 'm.room.message':
        return False
    content = getattr(event, 'content', None) or {}
    return any(hasattr(part, 'get') and (part.get('url') or part.get('file') or part.get('msgtype') in
                                         ('m.image', 'm.audio', 'm.video', 'm.file'))
               for part in (content, content.get('m.new_content')))


def is_picture(path):
    with open(path, 'rb') as stream:
        start = stream.read(12)
    return start.startswith(PICTURES) or (start[:4] == b'RIFF' and start[8:12] == b'WEBP')


class CompanyRules:
    def __init__(self, config, api):
        self.api = api
        self.scanner = config.get('virus_scan') or None
        self.files_only_in_drive = config.get('files_only_in_drive') is True
        self.file_rule = config.get('file_rule') is True
        api.register_third_party_rules_callbacks(on_create_room=self.on_create_room,
                                                 check_event_allowed=self.check_event_allowed)
        if self.file_rule and not os.path.exists(FILE_CHECK):
            logger.error('Every upload will be refused: the program that looks at files is missing (%s)', FILE_CHECK)
        if self.scanner or self.files_only_in_drive or self.file_rule:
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
        if self.files_only_in_drive and carries_a_file(event):
            return False, None
        if self.file_rule and event.type == 'm.room.message' and (names := file_names(event)):
            if await self.ruled('-', *names):
                return False, None
        return event.type != ENCRYPTION, None

    async def ruled(self, path, *names):
        """`file_rule` in its turn. The wait holds none of the threads the chat server shares with its other work."""
        turns, person = (NAME_TURNS, None) if path == '-' else (TURNS, who())
        for _ in range(WAITS):
            if person not in AT_IT and turns.acquire(blocking=False):
                break
            await self.api.sleep(0.2)
        else:
            logger.warning('Refused: the file could not be checked (busy)')
            return 'error:busy'
        if person:
            AT_IT.add(person)
        try:
            kind = await self.api.defer_to_thread(file_rule, path, *names)
            if kind.startswith('error:'):
                logger.warning('Refused: the file could not be checked (%s)', kind[len('error:'):])
            elif kind:
                logger.info('Refused by the table of files: %s', kind)
            return kind
        finally:
            AT_IT.discard(person)
            turns.release()

    async def check_media_file_for_spam(self, file_wrapper, file_info):
        from synapse.module_api import NOT_SPAM
        from synapse.api.errors import Codes
        # Thumbnails are made by the server itself from a file that was already scanned.
        if getattr(file_info, 'thumbnail', None):
            return NOT_SPAM
        if self.files_only_in_drive and not await self.api.defer_to_thread(is_picture, file_wrapper.path):
            return Codes.FORBIDDEN      # P181: only the pictures of people and rooms are kept here
        if self.file_rule and await self.ruled(file_wrapper.path):
            return Codes.FORBIDDEN
        if not self.scanner:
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


def public_address(text, federation='off', calls='off'):
    """The one public address for calls with people on other Matrix servers, or '' (the default: calls stay inside the
    private network). Whether it is this server's own is known only on the server, so `call_start` looks there."""
    text = str(text or '').strip()
    if not text:
        return ''
    try:
        address = ipaddress.IPv4Address(text)
    except ValueError:
        raise ValueError("CALL_PUBLIC_ADDRESS must be this server's own single public IPv4 address")
    if not address.is_global or address.is_multicast:
        raise ValueError("CALL_PUBLIC_ADDRESS must be a public IPv4 address; leave it empty and calls stay on the private network")
    if str(federation).strip().lower() != 'on' or str(calls).strip().lower() != 'on':
        raise ValueError('CALL_PUBLIC_ADDRESS is only for calls with people on other Matrix servers: it needs CALLS and '
                         'FEDERATION on. Leave it empty otherwise')
    return str(address)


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
    values['DIRECT_FILES'] = str(env.get('DIRECT_FILES') or 'on').strip().lower()
    if values['DIRECT_FILES'] not in DIRECT_FILES_VALUES:
        raise ValueError('DIRECT_FILES must be on or off')
    values['CALLS'] = values['CALLS'].lower()
    if values['CALLS'] not in CALL_VALUES:
        raise ValueError('CALLS must be off or on')
    if not values['CALL_URL'].startswith('https://'):
        raise ValueError('CALL_URL must be an https address')
    if not values['CALL_URL'].endswith('/'):
        values['CALL_URL'] += '/'
    if not HOST.fullmatch(values['CALL_URL'][len('https://'):-1]):
        raise ValueError('CALL_URL must be https:// and a host name only')
    if len(values['CALL_SECRET']) < 32 or values['CALL_KEY'] == values['CALL_SECRET']:
        raise ValueError('CALL_SECRET must have at least 32 characters and differ from CALL_KEY')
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
    values['CALL_PUBLIC_ADDRESS'] = public_address(env.get('CALL_PUBLIC_ADDRESS'), values['FEDERATION'], values['CALLS'])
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
        # Other Matrix servers (owner, 29 November 2026: the administrator's switch, off for now; 25 December 2026: the
        # setting "Calls with people on other Matrix servers" needs it on). Off: no other
        # server is contacted or answered. On: people may chat with people of other servers; the company's own
        # rooms stay on this server whatever the switch says (the bot makes them unfederated). The room directory
        # is never shown to other servers, and only people of this server can invite here without a tap.
        'trusted_key_servers': [],
        'allow_public_rooms_over_federation': False,
        # No room is encrypted (COMPANY_RULES, above); chat apps are told so through the client discovery file.
        'encryption_enabled_by_default_for_room_type': 'off',
        'modules': [{'module': 'company_rules.CompanyRules',
                     'config': {**({'virus_scan': dict(SCANNER)} if values['VIRUS_SCAN'] == 'on' else {}),
                                'file_rule': True,
                                **({'files_only_in_drive': True} if values['DIRECT_FILES'] == 'off' else {})}}],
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
        # and, for older apps, the client discovery file. One entry of the older kind `livekit` with
        # both addresses: the call server's (`url`) and the token service's. The Element Call inside Element Web 1.12.38
        # (0.30.2) takes a `url` as the sign that it may ask Synapse for the ticket (MSC4195), which passes the request to
        # our token service (MSC4512, below), and asks the token service itself only where Synapse does not know the
        # request. Older apps (0.28) read only the second address. The `url` must be, letter for letter, the token
        # service's own LIVEKIT_URL, or it refuses the request. The newer kind `m.livekit` is not announced: 0.30.2
        # would take it, older apps cannot.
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


def call_start(values):
    """How the call server starts (`/bin/sh` of its image): only once this server has its address on the private network
    (after a restart of the host that network comes up late), and the public one where one is named. Without them LiveKit
    would run and nobody could be heard. After a minute it gives up; Docker starts it again, so it goes on waiting."""
    checks = ["ip -4 addr show dev %s 2>/dev/null | grep -qE 'inet %s'" % (CALL_INTERFACE, CALL_NETWORK_REGEX)]
    if values['CALL_PUBLIC_ADDRESS']:
        checks.append("ip -4 addr show 2>/dev/null | grep -qF 'inet %s/'" % values['CALL_PUBLIC_ADDRESS'])
    return '\n'.join([
        '#!/bin/sh', '# Written by configure.py.',
        'ready() { %s; }' % ' && '.join(checks),
        'try=0',
        'until ready; do',
        '  try=$((try + 1))',
        '  if [ "$try" -gt 20 ]; then',
        '    echo "CALLS CLOSED: this server has no address on the private network yet, or not the public one that is set" >&2',
        '    exit 1',
        '  fi',
        '  sleep 3',
        'done',
        'exec /livekit-server --config /config/livekit.yaml', ''])


def call_check(values):
    """The call server's health check, beside "does it answer": LiveKit may listen on the signalling address and on the
    media port of the private network's address, and on nothing else (one public address more where it is set)."""
    allowed = ['$1 == "tcp" && $4 == "%s:%d" { next }' % (values['CALL_SIGNAL_ADDRESS'], CALL_SIGNAL_PORT),
               '$1 == "udp" && $4 ~ /^%s[0-9.]+:%d$/ { own = 1; next }' % (CALL_NETWORK_REGEX, CALL_UDP_PORT)]
    if values['CALL_PUBLIC_ADDRESS']:
        allowed.append('$1 == "udp" && $4 == "%s:%d" { next }' % (values['CALL_PUBLIC_ADDRESS'], CALL_UDP_PORT))
    return '\n'.join([
        '#!/bin/sh', '# Written by configure.py. In this container netstat names only the call server\'s own program.',
        "netstat -lntup 2>/dev/null | awk '",
        '!/livekit-server/ { next }', *allowed,
        '{ print "CALLS OPEN: the call server listens on " $1 " " $4; bad = 1 }',
        'END { if (!own) print "CALLS CLOSED: no media port on the private network"; exit (bad || !own) }', "'", ''])


def call_server(values):
    """The call server's configuration (LiveKit), on the host's own network. Media (sound, pictures, shared screens) goes
    over one UDP port of this server's address on the private network, and nowhere else (owner, 25 December 2026): no
    relay, no media over TCP (LiveKit listens for that on every address), no other interface, no IPv6.

    `CALL_PUBLIC_ADDRESS`, for calls with people on other Matrix servers, adds the same UDP port on that one address."""
    signal, service = call_addresses(values)
    public = values['CALL_PUBLIC_ADDRESS']
    rtc = {'udp_port': CALL_UDP_PORT, 'tcp_port': 0, 'use_external_ip': False, 'stun_servers': [NO_STUN],
           # Every device reaches this server directly, so the server need not search for its own addresses. Without this it
           # opens two more UDP ports, of any number, for each person in a call (seen).
           'use_ice_lite': True,
           'ips': {'includes': [CALL_NETWORK] + ([public + '/32'] if public else [])}}
    if not public:  # the public address is on another interface, whose name nobody has to know
        rtc['interfaces'] = {'includes': [CALL_INTERFACE]}
    return {
        'port': CALL_SIGNAL_PORT,
        # Signalling (plain HTTP and WebSocket) only where the proxy reaches the host.
        'bind_addresses': [values['CALL_SIGNAL_ADDRESS']],
        'rtc': rtc,
        'keys': {values['CALL_KEY']: values['CALL_SECRET']},
        # Only the token service makes call rooms, and only for people of this server.
        'room': {'auto_create': False},
        'turn': {'enabled': False},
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
            # Element Web returns to its own address with ?no_universal_links=true (Element 1.12.38; CHAT-9).
            {'client_id': DESK_CLIENT_ID, 'client_name': 'Chat in the Desk', 'client_auth_method': 'none',
             'redirect_uris': [values['CHAT_WEB_URL'], values['CHAT_WEB_URL'] + '?no_universal_links=true']},
            {'client_id': APP_CLIENT_ID, 'client_name': 'Phone app', 'client_auth_method': 'none',
             'redirect_uris': [values['APP_REDIRECT']]},
        ],
        # No signing in on one device by typing a code shown on another.
        'oauth': {'device_code_grant_enabled': False},
        # MAS's own pages, with a consent page that continues by itself for our two clients (CHAT-10): MAS 1.30
        # asks for consent at every sign-in and has no setting to skip it (upstream #6199). In the phone app no script
        # runs: the app posts that page's form itself (P392).
        'templates': {'path': TEMPLATES},
        'account': {'email_change_allowed': False, 'displayname_change_allowed': False,
                    'password_registration_enabled': False, 'password_change_allowed': False,
                    'password_recovery_enabled': False, 'account_deactivation_allowed': False},
        'upstream_oauth2': {'providers': [{
            'id': values['UPSTREAM_ID'], 'human_name': values['UPSTREAM_NAME'], 'issuer': values['UPSTREAM_ISSUER'],
            'client_id': values['UPSTREAM_CLIENT_ID'], 'client_secret': values['UPSTREAM_CLIENT_SECRET'],
            'token_endpoint_auth_method': 'client_secret_basic', 'scope': 'openid profile email chat',
            # P198: when the sign-in service says that a session, or a person's access, is over, chat ends the browser's sign-in
            # and the chat screen's own tokens with it (MAS's default does nothing; its device code sign-in is off above).
            'on_backchannel_logout': 'logout_all',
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
             (synapse_dir / 'call-auth.yaml', lambda: call_auth(values), SYNAPSE_UID),
             (call_auth_dir / CALL_AUTH_REGISTRATION, lambda: call_auth(values), 0),
             (call_dir / 'start.sh', lambda: call_start(values), 0),
             (call_dir / 'check.sh', lambda: call_check(values), 0),
             (call_dir / CALL_RETIRED, None, 0))
    for target, data, uid in files:
        if values['CALLS'] != 'on' or data is None:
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
