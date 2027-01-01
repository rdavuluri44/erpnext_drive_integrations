#!/usr/bin/env python3
"""Prepare portable native service mounts/configuration from a Git checkout.

Run on the Linux deployment host. Operator profile, secrets, generated vendor
artifacts and persistent data must be outside Git. Existing data is never reset.
"""
import argparse
import hashlib
import ipaddress
import html
import importlib.util
import json
import lzma
import os
from pathlib import Path
import re
import secrets
import shutil
import sys
from urllib.parse import urlsplit

from render_runtime import render, FAVICON_FILES, public_mappings
from check_erp_mail import DEFAULT_ROLES as DEFAULT_MAIL_ROLES
import runtime_mounts
from runtime_mounts import copy_files, identity_proxy_files, copy_dirs

# P18: the ports other mail apps use (POP3, IMAP, submission, IMAPS, POP3S, ManageSieve) are never published.
MAIL_CLIENT_PORTS = {110, 143, 587, 993, 995, 4190}
PRIVATE_NETWORKS = [ipaddress.IPv4Network(net) for net in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '127.0.0.0/8', '100.64.0.0/10')]
DEFAULT_PROJECTS = ['scanner', 'erp', 'drive', 'editor', 'mail', 'dms', 'processing']
# P261 proposal 2: the ERP roles that send mail (the same roles the after-release mail check asks) and the setting
# that names the deployment's outgoing mail server when the profile has no `erp_mail_host`.
MAIL_ROLES = DEFAULT_MAIL_ROLES
MAIL_HOST_SETTING = 'CI_IDENTITY_SERVER_AUTHENTIK_EMAIL__HOST'

# Default brand (P85): a deployment replaces it through its profile (branding/README.md).
BRAND = json.loads((Path(__file__).resolve().parents[1] / 'branding/unformat/brand.json').read_text())


# Webmail organisation policy. P69: the mail server refuses permanent deletion, so
# the delete action is locked to "move to Trash" and the Enterprise-only deleted-items
# recovery page (which Community cannot serve) is hidden.
MAIL_POLICY = {
    'features': {'filesEnabled': False},
    'restrictions': {
        'deleteAction': {'locked': True, 'value': 'trash'},
        'deletedItemsRecovery': {'hidden': True},
    },
}



# Settings an older profile may still have: ignored with a warning, never written.
RETIRED_SETTINGS = {'CI_DMS_PAPERLESS_PAPERLESS_ADMIN_' + name: 'Paperless makes no superuser from its environment'
                    for name in ('USER', 'PASSWORD', 'MAIL')}


def call_auth_hosts(hosts):
    """P140: host entries for the call token service. It creates call rooms through the call server's API at the call
    host's public address; inside its container that name must reach the host's proxy, which holds the certificate,
    not the container's own loopback (a test host maps its own names to 127.0.0.1)."""
    name = hosts.get('chat-call')
    if not name:
        return []
    if not re.fullmatch(r'[a-z0-9.-]+', name):
        raise ValueError('Invalid call host name')
    return [name + ':host-gateway']

def editor_kit(folder, image):
    """What is wrong with the editor's built spreadsheet script (P61, register OFFICE-25); None when it is whole and made for this image."""
    names = {name + '.xz': name for name in ('sdk-all-min.js', 'sdk-all.js')}
    there = {p.name for p in Path(folder).iterdir()} - {'__pycache__'}
    if lacking := {'use.py', 'build.json', 'start', *names} - there:
        return 'not in this revision: ' + ', '.join(sorted(lacking))
    if strange := there - {'use.py', 'build.json', 'start', *names}:
        return 'files that do not belong there: ' + ', '.join(sorted(strange))
    try:
        record = json.loads((Path(folder)/'build.json').read_text(encoding='utf-8'))
        if record['docker_image'] != image:
            return 'made for another editor image than the one in the stack'
        if '10-filter-follows.patch' not in record['patches']:
            return 'built without 10-filter-follows.patch, so a repair the sites have would be lost (OFFICE-19)'
        for packed, name in names.items():
            if hashlib.sha256(lzma.decompress((Path(folder)/packed).read_bytes())).hexdigest() != record['ours'][name]:
                return packed + ' does not have its checksum'
        start = Path(folder)/'start'                       # our copies of a few files of the editors' start (register OFFICE-37)
        record = json.loads((start/'files.json').read_text(encoding='utf-8'))
        if record['docker_image'] != image:
            return 'the files of the start: made for another editor image than the one in the stack'
        if {p.relative_to(start).as_posix() for p in start.rglob('*') if p.is_file()} != {'files.json', *record['files']}:
            return 'the files of the start: more or less than their list says'
        for name, sums in record['files'].items():
            if hashlib.sha256((start/name).read_bytes()).hexdigest() != sums['ours']:
                return 'the files of the start: ' + name + ' does not have its checksum'
    except (ValueError, KeyError, TypeError, AttributeError, EOFError, OSError, lzma.LZMAError) as problem:
        return f'cannot be read ({type(problem).__name__})'


def write_private(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value)
    path.chmod(0o600)


# (follower, leader) per stack: the follower joins every network of the leader.
NETWORK_PEERS={'drive':[('collaboration','ocis')]}


BRAND_WORD = re.compile(r'\b(?:Cloud|CLOUD)\b')


def brand_invitations(folder, brand='Cloud', prefix='cloud-'):
    """P49: the invitation pages and e-mail templates carry the deployment's brand name, and the templates its
    file names: authentik's database refers to e-mail templates by file name, so an installation keeps its own
    names (profile settings identity_brand and identity_template_prefix; defaults leave the files unchanged)."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .&'-]{0,39}", brand):
        raise ValueError("identity_brand: letters, digits, spaces and . & ' - only, up to 40 characters")
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*-', prefix):
        raise ValueError('identity_template_prefix: lowercase words joined by hyphens, ending with a hyphen')
    if (brand, prefix) == ('Cloud', 'cloud-'):
        return
    for path in sorted(Path(folder).rglob('*')):
        if path.is_file() and path.suffix in {'.html', '.txt', '.mjs'}:
            text = path.read_text(encoding='utf-8')
            new = BRAND_WORD.sub(lambda m: brand.upper() if m.group() == 'CLOUD' else brand, text)
            new = new.replace('email/cloud-', 'email/' + prefix)
            if new != text:
                path.write_text(new, encoding='utf-8', newline='')
    for path in sorted(Path(folder).rglob('cloud-*'), reverse=True):
        if path.is_file():
            os.replace(path, path.with_name(prefix + path.name[len('cloud-'):]))


# P164: Gotenberg converts documents that people upload, and a signed document can make its LibreOffice send
# requests (GHSA-3v3v-7mvv-p8cw, no fix in 8.x). So Gotenberg is reachable only on its own stack's internal network
# and on one internal network shared with Paperless, its only caller. Nothing else may join that network, and a
# profile may not add networks to Gotenberg.
DOCUMENTS_MEMBERS={('dms','paperless'),('processing','gotenberg')}
ISOLATED_SERVICES={('processing','gotenberg')}


def documents_network(profile):
    """Name of the internal network shared by Paperless and Gotenberg: the profile's, or the workspace's + -documents."""
    name=profile.get('documents_network') or profile['network']+'-documents'
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',name) or name==profile['network']:
        raise ValueError('documents_network must be a plain network name other than the workspace network')
    return name


# P273: the shared virus scanner (ClamAV, the `scanner` stack) answers on its own internal network only, and only
# the apps that hand it files join that network. The scanner itself has one other network, `updates`, its only way
# out, for its signature updates; it is on no shared network.
SCANNER_MEMBERS={('scanner','clamav'),('drive','ocis'),('drive','collaboration'),('mail','stalwart'),
                 # P17: only for its fixed address there; the mail server finds a filter by its address.
                 ('mail','mail-filter'),
                 ('chat','synapse'),('dms','paperless'),
                 # P397: the upload page's scan runs in the web process, the job that scans later in queue `default`,
                 # which both workers take.
                 ('erp','backend'),('erp','queue-short'),('erp','queue-long')}
SCANNER_NETWORKS={'scanner','updates'}
SCANNER_NAMES={'clamav','scanner-clamav'}


def leave_scanner_out(compose,project,profile):
    """P397: the ERP must start on a site without the scanner. Its stack does not create the scanner network, and Docker
    starts nothing of a stack that names an external network which is not there. So the ERP joins only when this profile
    has the scanner stack among its projects, or names the network of a scanner that another profile deploys. Drive,
    mail, chat and documents always join: they scan every file and need the scanner. Answers whether it left it out."""
    if project!='erp' or 'scanner' in profile.get('projects',DEFAULT_PROJECTS) or profile.get('scanner_network'):
        return False
    compose['networks'].pop('scanner',None)
    for service in compose['services'].values():
        (service.get('networks') or {}).pop('scanner',None)
    return True


def scanner_network(profile):
    """Name of the internal network shared by the scanner and the apps it scans for: the profile's, or the
    workspace's + -scanner."""
    name=profile.get('scanner_network') or profile['network']+'-scanner'
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',name) or name==profile['network']:
        raise ValueError('scanner_network must be a plain network name other than the workspace network')
    return name


SCAN_SIZE=re.compile(r'([0-9]+)(KB|KiB|MB|MiB|GB|GiB)')
POSTPROCESSING_STEPS={'virusscan','policies','delay'}


def check_drive_links(values):
    """Drive's own public links are off (owner, 29 December 2026: "build all five"; docs/guides/files-and-links.md). Another word
    would stop Drive at its start; `true` brings them back and is said aloud."""
    value=values.get('CI_DRIVE_OCIS_OCIS_ENABLE_PUBLIC_SHARING')
    if value not in ('true','false'):
        raise ValueError('CI_DRIVE_OCIS_OCIS_ENABLE_PUBLIC_SHARING must be "true" or "false", in quotes')
    if value=='true':
        print('WARNING: Drive\'s own public links are on: anybody in Drive can make a link that opens without a sign-in',file=sys.stderr)


def check_scanner_settings(values):
    """P273: the scanner's settings and Drive's scan settings, checked when they are rendered (defaults in
    deployment/stacks/inputs.json; ranges in docs/guides/virus-scanning.md)."""
    def whole(name,low,high):
        value=str(values.get(name,''))
        if not value.isdigit() or not low<=int(value)<=high:
            raise ValueError('%s must be a whole number from %d to %d'%(name,low,high))
        return int(value)
    limit=whole('CI_SCANNER_CLAMAV_MAX_SCAN_MB',1,1000)
    whole('CI_SCANNER_CLAMAV_UPDATE_CHECKS',1,50)
    if values.get('CI_SCANNER_CLAMAV_ALERT_OVER_LIMIT') not in ('yes','no'):
        raise ValueError('CI_SCANNER_CLAMAV_ALERT_OVER_LIMIT must be yes or no')
    if values.get('CI_SCANNER_CLAMAV_MAIL_WHEN_DOWN') not in ('tempfail','accept'):
        raise ValueError('CI_SCANNER_CLAMAV_MAIL_WHEN_DOWN must be tempfail or accept')
    try:
        subnet=ipaddress.IPv4Network(str(values.get('CI_SCANNER_CLAMAV_SUBNET')))
        address=ipaddress.IPv4Address(str(values.get('CI_SCANNER_CLAMAV_ADDRESS')))
    except ValueError:
        raise ValueError('CI_SCANNER_CLAMAV_SUBNET must be a network and CI_SCANNER_CLAMAV_ADDRESS an address in it')
    if not subnet.is_private or not 16<=subnet.prefixlen<=28:
        raise ValueError('CI_SCANNER_CLAMAV_SUBNET must be a private network from /16 to /28')
    if address not in subnet or address in (subnet.network_address,subnet.broadcast_address,subnet.network_address+1):
        raise ValueError('CI_SCANNER_CLAMAV_ADDRESS must be a host address inside the subnet, not its first (the '
                         'gateway) or last')
    try:
        own=ipaddress.IPv4Address(str(values.get('CI_MAIL_FILTER_ADDRESS')))
    except ValueError:
        raise ValueError('CI_MAIL_FILTER_ADDRESS must be an address in CI_SCANNER_CLAMAV_SUBNET')
    if own not in subnet or own in (subnet.network_address,subnet.broadcast_address,subnet.network_address+1,address):
        raise ValueError('CI_MAIL_FILTER_ADDRESS must be a host address inside CI_SCANNER_CLAMAV_SUBNET, not the scanner\'s')
    match=SCAN_SIZE.fullmatch(str(values.get('CI_DRIVE_OCIS_ANTIVIRUS_MAX_SCAN_SIZE','')))
    if not match:
        raise ValueError('CI_DRIVE_OCIS_ANTIVIRUS_MAX_SCAN_SIZE must be a size such as 100MB')
    size=int(match.group(1))*{'KB':1e3,'KiB':1024,'MB':1e6,'MiB':1<<20,'GB':1e9,'GiB':1<<30}[match.group(2)]
    if not 1<<20<=size<=limit*(1<<20):
        raise ValueError('CI_DRIVE_OCIS_ANTIVIRUS_MAX_SCAN_SIZE must be at least 1MiB and at most the scanner\'s '
                         'CI_SCANNER_CLAMAV_MAX_SCAN_MB')
    steps=[step.strip() for step in str(values.get('CI_DRIVE_OCIS_POSTPROCESSING_STEPS','')).split(',')]
    if 'virusscan' not in steps or not set(steps)<=POSTPROCESSING_STEPS:
        raise ValueError('CI_DRIVE_OCIS_POSTPROCESSING_STEPS must include virusscan (owner, 16 December 2026) and '
                         'name only '+', '.join(sorted(POSTPROCESSING_STEPS)))
    gateway=str(values.get('CI_DRIVE_OCIS_STORAGE_USERS_DATA_GATEWAY_URL',''))
    if not re.fullmatch(r'https?://localhost:[0-9]{1,5}/data',gateway):
        raise ValueError('CI_DRIVE_OCIS_STORAGE_USERS_DATA_GATEWAY_URL must be http(s)://localhost:<port>/data')
    tls=str(values.get('CI_DRIVE_OCIS_PROXY_TLS','false')).lower()=='true'
    if gateway.startswith('https://')!=tls:
        raise ValueError('CI_DRIVE_OCIS_STORAGE_USERS_DATA_GATEWAY_URL must use https exactly when CI_DRIVE_OCIS_PROXY_TLS '
                         'is true (P273: Drive\'s virus scan fetches uploads there)')
    if str(values.get('CI_CHAT_CONFIGURE_VIRUS_SCAN','on')).lower() not in ('on','off'):
        raise ValueError('CI_CHAT_CONFIGURE_VIRUS_SCAN must be on or off')
    if str(values.get('CI_CHAT_CONFIGURE_DIRECT_FILES','on')).lower() not in ('on','off'):
        raise ValueError('CI_CHAT_CONFIGURE_DIRECT_FILES must be on or off')


# Settings of the call relay, which is gone (P140; owner, 25 December 2026: calls only over the private network).
RETIRED_CALL_SETTINGS=('CI_CHAT_CONFIGURE_CALL_TURN_HOST','CI_CHAT_CONFIGURE_CALL_INTERFACES',
                       'CI_CHAT_CONFIGURE_CALL_RELAY_ADDRESSES')


def refuse_call_relay(profile):
    """A profile that still asks for the internet relay is refused, so nobody believes it is there."""
    left=[name for name in RETIRED_CALL_SETTINGS if name in profile.get('settings',{})]
    left+=['the host name chat-turn'] if 'chat-turn' in profile.get('hosts',{}) else []
    if left:
        raise ValueError('Calls no longer have a relay on the internet. Remove from the profile: '+', '.join(left))


def check_call_public(source,values):
    """P140: the public address for calls with people on other Matrix servers is refused here with the chat stack's own
    check, before anything is deployed. With it, those people may also speak; without it, nobody of another server may."""
    spec=importlib.util.spec_from_file_location('chat_configure',source/'integrations/chat/configure.py')
    chat=importlib.util.module_from_spec(spec); spec.loader.exec_module(chat)
    address=chat.public_address(values.get('CI_CHAT_CONFIGURE_CALL_PUBLIC_ADDRESS'),
                                values.get('CI_CHAT_CONFIGURE_FEDERATION') or 'off',
                                values.get('CI_CHAT_CONFIGURE_CALLS') or 'off')
    values['CI_CHAT_CALL_AUTH_REMOTE_CAN_PUBLISH']='*' if address else ''
    # The token service refuses every ticket unless its own address is, letter for letter, the one the chat server names
    # (register CHAT-11). Both come from the call host's address here; what a profile says is not used.
    call=str(values.get('CI_CHAT_CONFIGURE_CALL_URL') or '').strip()
    if call:
        values['CI_CHAT_CALL_AUTH_LIVEKIT_URL']=chat.call_addresses({'CALL_URL':call if call.endswith('/') else call+'/'})[0]


def isolation_problems(compose,project):
    """P164: services that join the documents network without belonging there, or an isolated service on more.
    P273: the same for the scanner network, and the scanner on any network but its own two.
    P397: and any other service that answers to the scanner's name, on whatever network."""
    problems=[]
    for name,service in compose.get('services',{}).items():
        networks=set(service.get('networks') or {})
        names={name,service.get('container_name'),service.get('hostname')}
        for entry in (service.get('networks') or {}).values():
            names|=set((entry or {}).get('aliases') or [])
        if (project,name)!=('scanner','clamav') and names&SCANNER_NAMES:
            problems.append(project+'/'+name+' may not use the scanner\'s name '+', '.join(sorted(names&SCANNER_NAMES)))
        if 'scanner' in networks and (project,name) not in SCANNER_MEMBERS:
            problems.append(project+'/'+name+' may not join the scanner network')
        if project=='scanner' and networks-SCANNER_NETWORKS:
            problems.append(project+'/'+name+' may only be on the scanner and updates networks, not '
                            +', '.join(sorted(networks-SCANNER_NETWORKS)))
        if 'documents' in networks and (project,name) not in DOCUMENTS_MEMBERS:
            problems.append(project+'/'+name+' may not join the documents network')
        if (project,name) in ISOLATED_SERVICES and networks-{'default','documents'}:
            problems.append(project+'/'+name+' may only be on its own network and the documents network, not '
                            +', '.join(sorted(networks-{'default','documents'})))
    return problems


def missing_peer_networks(compose,project):
    """Networks a follower service lacks compared with its leader (must be empty)."""
    missing=[]
    for follower,leader in NETWORK_PEERS.get(project,[]):
        services=compose.get('services',{})
        if follower in services and leader in services:
            lacking=set(services[leader].get('networks',{}))-set(services[follower].get('networks',{}))
            missing+=[(follower,leader,network) for network in sorted(lacking)]
    return missing


def check_mail_port(binding):
    """One `production_mail_ports` entry, IPv4:host-port:container-port (P45, P18)."""
    parts = binding.split(':')
    if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
        raise ValueError('Use explicit IPv4:host-port:container-port mail bindings')
    address = ipaddress.IPv4Address(parts[0])
    if parts[1] != parts[2]:
        raise ValueError('Only matching standard mail protocol ports are supported')
    # P18 (owner, 29 November 2026): people use mail only in our own clients, never in another mail app, so
    # IMAP (993) and the people's submission port (587) are not published. Port 25 receives mail from other
    # servers; 465 is for our sender-only service accounts and is bound to a private address only.
    if int(parts[1]) in MAIL_CLIENT_PORTS:
        raise ValueError('Mail app ports are not published: people use mail only in our own clients (P18)')
    if int(parts[1]) not in {25, 465}:
        raise ValueError('Only matching standard mail protocol ports are supported')
    if int(parts[1]) == 465 and not any(address in net for net in PRIVATE_NETWORKS):
        raise ValueError('Port 465 is for our service senders and binds a private address only (P18)')


def erp_mail_route_problems(profile, settings):
    """P261 proposal 2 (owner, 15 and 19 December 2026): a production render refuses an ERP whose mail roles have no
    private route to the outgoing mail server. Production sent no mail for about a month because the ERP containers
    resolved the mail server's name to its public address, where the sender port is closed; only a host entry that
    points the name at a private address reaches it. Every role that sends mail (the roles `check_erp_mail.py`
    checks after a release) needs that entry in `production_bindings`. The name is the profile's `erp_mail_host`,
    or else the deployment's outgoing mail server setting. Returns plain sentences for the operator; empty when fine."""
    if profile.get('tier') != 'production' or 'erp' not in profile.get('projects', DEFAULT_PROJECTS):
        return []
    name = str(profile.get('erp_mail_host') or profile.get('settings', {}).get(MAIL_HOST_SETTING)
               or settings[MAIL_HOST_SETTING]['default']).lower()
    if not re.fullmatch(r'[a-z0-9.-]+', name):
        return ['erp_mail_host is not a host name']
    erp = (profile.get('production_bindings') or {}).get('erp', {})
    problems = []
    for role in MAIL_ROLES:
        addresses = [entry.partition(':')[2] for entry in (erp.get(role) or {}).get('extra_hosts', [])
                     if entry.partition(':')[0] == name]
        entry = 'production_bindings.erp.%s.extra_hosts' % role
        if not addresses:
            problems.append('the ERP role %s has no private route to the mail server %s: add "%s:<private address>" '
                            'to %s' % (role, name, name, entry))
        for address in addresses:
            ip = ipaddress.IPv4Address(address)
            if ip.is_loopback or not any(ip in net for net in PRIVATE_NETWORKS):
                problems.append('the ERP role %s sends mail to %s at %s, which is not a private address: use the mail '
                                "server's private address in %s" % (role, name, address, entry))
    return problems


def prepare(source, output, profile):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output == source or source in output.parents or output in source.parents:
        raise ValueError('Runtime must be outside the source checkout')
    marker = output / '.cloud-runtime.json'
    identity = {'instance': profile['instance'], 'tier': profile['tier']}
    if identity['tier'] not in {'test', 'production'}:
        raise ValueError('tier must be test or production')
    mail_ports = profile.get('production_mail_ports', [])
    if mail_ports and identity['tier'] != 'production':
        raise ValueError('Test may not publish mail protocol ports')
    for binding in mail_ports:
        check_mail_port(binding)
    # Production-only extra port bindings and host entries per service (P45):
    # legacy addresses such as the tailnet DNS listener, private admin ports
    # and fixed SMTP relay addresses that the pre-repository services used.
    bindings = profile.get('production_bindings') or {}
    if bindings and identity['tier'] != 'production':
        raise ValueError('production_bindings are for production only')
    for project_name, services in bindings.items():
        for service_name, extra in services.items():
            unknown = set(extra) - {'ports', 'extra_hosts'}
            if unknown:
                raise ValueError('Unsupported production binding: ' + ', '.join(sorted(unknown)))
            for binding in extra.get('ports', []):
                address, rest = binding.split(':', 1)
                ipaddress.IPv4Address(address)
                host_port, _, container = rest.partition(':')
                container, _, protocol = container.partition('/')
                if not host_port.isdigit() or not container.isdigit() or protocol not in ('', 'tcp', 'udp'):
                    raise ValueError('Use IPv4:host-port:container-port[/tcp|udp] bindings')
                if int(container) in MAIL_CLIENT_PORTS or int(host_port) in MAIL_CLIENT_PORTS:
                    raise ValueError('Mail app ports are not published: people use mail only in our own clients (P18)')
            for entry in extra.get('extra_hosts', []):
                name, _, address = entry.partition(':')
                if not re.fullmatch(r'[a-z0-9.-]+', name):
                    raise ValueError('Invalid extra host name')
                ipaddress.IPv4Address(address)
    # P261 proposal 2: checked before anything is written, so a refused render leaves the runtime as it was.
    route_problems = erp_mail_route_problems(profile, json.loads((source/'deployment/stacks/inputs.json').read_text()))
    if route_problems:
        raise ValueError('Refused: this production release would leave the ERP unable to send mail (P261). Fix the '
                         'profile and render again; nothing was written. ' + '; '.join(route_problems) + '.')
    if output.exists() and (not marker.exists() or json.loads(marker.read_text()) != identity):
        raise ValueError('Existing directory is not this instance runtime')
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    write_private(marker, json.dumps(identity)+'\n')
    hosts = profile['hosts']
    required = {'erp', 'sso', 'drive', 'office', 'mail', 'dms', 'respond'}
    if not required <= hosts.keys() or any(not re.fullmatch(r'[a-z0-9.-]+', host) for host in hosts.values()):
        raise ValueError('Supply all application DNS hostnames')
    # The test-site marker in every app keys on this convention: test
    # hostnames start with test. or test- (shared sign-in excepted), production
    # hostnames never do.
    for name, host in hosts.items():
        test_like = bool(re.match(r'test[.-]', host))
        if name != 'sso' and test_like != (identity['tier'] == 'test'):
            raise ValueError('Test hostnames must start with test. or test-, production ones must not: ' + name)
    replacements = {'example.com':profile['domain']}
    replacements.update({name+'.example.com': host for name, host in hosts.items()})
    replacements.update(profile.get('public_replacements', {}))
    replacements=public_mappings(replacements)
    settings = json.loads((source/'deployment/stacks/inputs.json').read_text())
    values_file = output/'inputs.private.json'
    saved = json.loads(values_file.read_text()) if values_file.exists() else {}
    values = {}
    for name, spec in settings.items():
        if spec['kind'] == 'secret':
            if name in profile.get('settings', {}):
                value = profile['settings'][name]
            elif name in saved:
                value = saved[name]
            elif spec.get('generate'):
                value = secrets.token_urlsafe(48)
                if name.endswith('STALWART_RECOVERY_ADMIN'):
                    value = 'admin:' + value
            else:
                value = None
        else:
            value = profile.get('settings', {}).get(name, spec['default'])
        values[name] = value
    refuse_call_relay(profile)
    retired = sorted(profile.get('settings', {}).keys() & RETIRED_SETTINGS.keys())
    if retired:
        print('WARNING: the profile still has settings that are no longer used; they are left out, take them out of the profile: '
              + '; '.join(f'{name} ({RETIRED_SETTINGS[name]})' for name in retired), file=sys.stderr)
    unknown = profile.get('settings', {}).keys() - settings.keys() - RETIRED_SETTINGS.keys()
    if unknown:
        raise ValueError('Unknown setting names: ' + ', '.join(sorted(unknown)))
    values.update({'RUNTIME_ROOT': str(output), 'WORKSPACE_NETWORK': profile['network'],
                   'DOCUMENTS_NETWORK': documents_network(profile),
                   'SCANNER_NETWORK': scanner_network(profile),
                   'ERP_IMAGE': profile['erp_image'], 'MAIL_IMAGE': profile['mail_image']})
    # A deployment may use a different private bench site name. Cookie and Desk
    # behavior are selected by site flags rather than a particular site's name.
    values['CI_ERP_BACKEND_NETBIRD_AUTH_SITE'] = profile.get('site', 'erp.internal')
    values['CI_ERP_FRONTEND_FRAPPE_SITE_NAME_HEADER'] = profile.get('site', 'erp.internal')
    values['CI_ERP_FRONTEND_BACKEND'] = 'erp-backend:8000'
    values['CI_ERP_FRONTEND_SOCKETIO'] = 'erp-websocket:9000'
    values['CI_ERP_WEBSOCKET_NETBIRD_AUTH_REALTIME_BACKEND_ORIGIN'] = 'http://erp-frontend:8080'
    values['CI_ERP_BACKEND_NETBIRD_AUTH_FRONTEND_NETWORK'] = profile['network_subnet']
    # P143 review: the ERP's web server takes a request's address from the proxy's X-Forwarded-For, trusting only
    # the workspace network the proxy is on (one hop, not recursive), so per-address limits count phones, not the proxy.
    values['CI_ERP_FRONTEND_UPSTREAM_REAL_IP_ADDRESS'] = profile['network_subnet']
    # These public client identifiers also appear in browser-side issuer and
    # postMessage guards, not just container environment variables.
    replacements.update(public_mappings({
        'office-web':str(values['CI_DRIVE_OCIS_WEB_OIDC_CLIENT_ID']),
        'office-mail':str(values['CI_MAIL_WEBMAIL_OAUTH_CLIENT_ID'])}))

    def public(text):
        for old, new in sorted(replacements.items(), key=lambda item: len(item[0]), reverse=True):
            text = text.replace(old, new)
        return text

    for name,spec in settings.items():
        if spec['kind']=='setting' and name not in profile.get('settings',{}) and isinstance(values[name],str):
            values[name]=public(values[name])
    check_scanner_settings(values)
    check_drive_links(values)
    check_call_public(source,values)

    def substitute(value):
        if isinstance(value, dict):
            return {k: substitute(v) for k,v in value.items()}
        if isinstance(value, list):
            return [substitute(v) for v in value]
        if not isinstance(value, str):
            return value
        def variable(match):
            key = match.group(1)
            replacement = values.get(key)
            if replacement is None:
                raise ValueError('Required private setting is missing: ' + key)
            return str(replacement)
        # Render template literals first. Private overrides and secrets are
        # inserted verbatim: translating them again can double-prefix a test
        # client identifier or corrupt an operator-supplied JSON secret.
        # `$${NAME}` is Compose's escape for a literal `${NAME}` evaluated inside
        # the container (for example the identity database healthcheck); keep it.
        return re.sub(r'(?<!\$)\$\{([A-Z][A-Z0-9_]*)(?::\?[^}]*)?\}', variable, public(value))

    build = output/'rendered'
    if build.exists():
        # This directory contains rendered source only, never application data.
        if not (build/'pyproject.toml').is_file():
            raise ValueError('Unexpected rendered source directory')
    render(source, build, {'domain':profile['domain'], 'public_replacements':replacements,
                           'company_logo':profile.get('company_logo'),'company_favicon_dir':profile.get('company_favicon_dir'),'landing_url':profile.get('landing_url'),
                           'asset_version':profile.get('commit')})
    projects = profile.get('projects',DEFAULT_PROJECTS)
    # The chat stack (P73) is opt-in and has two names of its own; without them the renderer would fall back to
    # the bare domain, which on a test site is not a test name.
    if 'chat' in projects and not {'chat','chat-auth'} <= hosts.keys():
        raise ValueError('The chat stack needs the host names chat and chat-auth')
    # Calls (P140) need the call host's name; without it the default would be a bare-domain name.
    if 'chat' in projects and str(profile.get('settings', {}).get('CI_CHAT_CONFIGURE_CALLS', 'off')).lower() == 'on' \
            and 'chat-call' not in hosts:
        raise ValueError('Calls need the host name chat-call')
    mounts = json.loads((source/'deployment/stacks/mounts.json').read_text())
    # Which mount is made from which repository file: tools/runtime_mounts.py (shared with the drift check).
    persistent_targets = {'/var/lib/cloud-integration','/var/lib/ocis','/state','/alerts-key',
        '/usr/src/paperless/data','/usr/src/paperless/media','/usr/src/paperless/consume','/usr/src/paperless/export'}
    # Office editor: ONLYOFFICE only. Collabora was retired after the P42
    # production switch (19 November 2026).
    editor_product = profile.get('editor_product', 'onlyoffice')
    if editor_product == 'collabora':
        raise ValueError('Collabora was retired (P42); use editor_product onlyoffice')
    if editor_product != 'onlyoffice':
        raise ValueError('Unknown editor_product')
    # Reuse data folders that already hold production data (P45), like
    # existing_volumes does for named volumes: only persistent data mounts,
    # existing absolute directories, never created, chowned or emptied here.
    existing_mounts = profile.get('existing_mounts') or {}
    for name, folder in existing_mounts.items():
        item = next((m for m in mounts if m['path'] == name), None)
        folder = Path(folder)
        if item is None or item['target'] not in persistent_targets | {'/cert'}:
            raise ValueError('existing_mounts may only name persistent data mounts: ' + name)
        if not folder.is_absolute() or len(folder.parts) < 3 or not folder.is_dir() or folder.is_symlink():
            raise ValueError('existing mount must be an existing absolute data directory: ' + name)
    def brand_website(site):
        """Fill the tenant-neutral front page from the private profile: names, the
        Employee Zone link, the logo and the favicon set (neutral placeholders if
        the profile supplies none)."""
        def text(key, default):
            value = profile.get(key) or default
            if not isinstance(value, str) or len(value) > 80 or re.search(r'[\x00-\x1f<>]', value):
                raise ValueError(key + ' must be a short plain text')
            return html.escape(value)
        zone = profile.get('website_zone_url') or 'https://'+hosts['erp']+'/'
        if not isinstance(zone, str) or not (zone.startswith('/') and not zone.startswith('//') or zone.startswith('https://')) or re.search(r'[\s"<>]', zone):
            raise ValueError('website_zone_url must be a path or an https URL')
        # P63 demo options (defaults keep the production look): tagline (empty hides it), the entry
        # link's label and style ("text" top left, or "badge" like the TEST SITE badge), its colour, the art.
        tagline = profile.get('website_tagline', 'Launching soon...')
        tagline = html.escape(tagline) if tagline == '' else text('website_tagline', 'Launching soon...')
        label = text('website_zone_label', 'Employee Zone')
        words = html.unescape(label).split()
        label_html = ('<span id="z1">%s</span><span id="z2">%s</span>' % tuple(html.escape(w) for w in words)
                      if len(words) == 2 else '<span>%s</span>' % label)
        style = profile.get('website_zone_style', 'text')
        art = profile.get('website_art', 'pencil')
        color = profile.get('website_zone_color', '#1F3A5F')
        if style not in ('text', 'badge') or art not in ('pencil', 'flower'):
            raise ValueError('website_zone_style must be text or badge; website_art pencil or flower')
        if not re.fullmatch(r'#[0-9A-Fa-f]{6}', color):
            raise ValueError('website_zone_color must be a #RRGGBB colour')
        classes = 'art-' + art + (' zone-badge' if style == 'badge' else '')
        page = site/'index.html'
        page.write_text(page.read_text().replace('__SITE_TITLE__', text('website_title', BRAND['website_title']))
                        .replace('__SITE_NAME__', text('website_name', BRAND['website_name'])).replace('__EMPLOYEE_ZONE_URL__', zone)
                        .replace('__SITE_TAGLINE__', tagline).replace('__ZONE_LABEL_HTML__', label_html)
                        .replace('__PAGE_CLASSES__', classes).replace('__PAGE_STYLE__', '--zone-bg:' + color))
        placeholders = build/'erpnext_drive_integrations/public'
        logo = Path(profile['company_logo']) if profile.get('company_logo') else placeholders/'company-logo-approved-v6.svg'
        (site/'front').mkdir(exist_ok=True)
        shutil.copy2(logo, site/'front'/'logo.svg')
        folder = Path(profile['company_favicon_dir']) if profile.get('company_favicon_dir') else None
        for name in FAVICON_FILES:
            shutil.copy2(folder/name if folder else placeholders/('company-'+name), site/'front'/name)
    def mount_path(name):
        return Path(existing_mounts[name]) if name in existing_mounts else output/'mounts'/name
    for item in mounts:
        if item['stack'] not in projects:
            continue
        if item['stack'] == 'editor' and item['service'] != editor_product:
            continue
        path = mount_path(item['path'])
        target = item['target']
        if item['path'] in existing_mounts:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if target in persistent_targets:
            path.mkdir(exist_ok=True, mode=0o750)
            if os.geteuid() == 0:
                uid=10001 if target=='/state' else 1000
                os.chown(path, uid, uid)
            if target == '/var/lib/cloud-integration':
                refresh = path/'test-refresh'
                refresh.mkdir(exist_ok=True, mode=0o750)
                if os.geteuid() == 0:
                    os.chown(refresh,1000,1000)
        elif target in copy_files or item['path'] in identity_proxy_files:
            relative = identity_proxy_files.get(item['path']) or copy_files[target]
            origin = build/relative if (build/relative).is_file() else source/relative
            path.write_text(public(origin.read_text()))
            path.chmod(0o644)
        elif target in copy_dirs:
            relative = copy_dirs[target]
            origin = build/relative if (build/relative).is_dir() else source/relative
            shutil.copytree(origin,path,dirs_exist_ok=True)
            if target == '/srv/site':
                brand_website(path)
            if target in ('/templates', '/srv/public'):
                brand_invitations(path, profile.get('identity_brand', 'Cloud'),
                                  profile.get('identity_template_prefix', 'cloud-'))
        elif target == '/etc/ocis':
            path.mkdir(exist_ok=True,mode=0o750)
            for origin in (build/'integrations/drive/config').iterdir():
                shutil.copy2(origin,path/origin.name)
            if os.geteuid() == 0:
                os.chown(path,1000,1000)
        elif target == '/run/secrets/document-worker.json':
            if not path.exists():
                worker = json.loads((build/'integrations/document-worker/config.example.json').read_text())
                worker['users'] = []
                write_private(path,json.dumps(worker,indent=2)+'\n')
                if os.geteuid()==0:os.chown(path,10001,10001)
        elif target == '/run/secrets/mail-filter.json':
            # filled by integrations/mail/mail_files.py; empty, the filter waits and the mail server does not ask it
            if not path.exists():
                write_private(path,'{}\n')
                if os.geteuid()==0:os.chown(path,10001,10001)
        elif item['stack'] == 'editor' and target in runtime_mounts.editor_dirs:
            # an editor plugin folder (P253): copied as it is, readable by the editor's web server
            origin = source/runtime_mounts.editor_dirs[target]
            if target == '/opt/cloud/editor':
                stack = json.loads((source/'deployment/stacks/editor-onlyoffice.compose.json').read_text())
                if wrong := editor_kit(origin, stack['services']['onlyoffice']['image']):
                    raise SystemExit(f'the editor\'s built script: {wrong} (integrations/onlyoffice/source/build_cell.py pack). Nothing to deploy')
            shutil.copytree(origin, path, dirs_exist_ok=True, ignore=shutil.ignore_patterns('__pycache__'))
            for item_path in [path, *path.rglob('*')]:
                item_path.chmod(0o755 if item_path.is_dir() else 0o644)
        elif item['stack'] == 'editor':
            origin = source/runtime_mounts.editor_files[target]
            shutil.copy2(origin, path)
            path.chmod(0o644)
        # Optional private DNS and identity certificates are configured by
        # their separate operator-owned modules; selected stacks must not use
        # missing mounts (checked below).

    # Native oCIS serves these public extensions from its persistent web assets.
    drive_data = next(mount_path(m['path']) for m in mounts if m['target']=='/var/lib/ocis')
    config = json.loads((build/'integrations/drive/config/web-with-picker.json').read_text()) if 'drive' in projects else {}
    if config and profile.get('identity_results'):
        # A shared global issuer can serve several clients. Its root discovery
        # route may have production-only CORS; use this application's native
        # discovery endpoint without changing the global token issuer.
        clients = json.loads(Path(profile['identity_results']).read_text())
        slug = clients['office']['slug']
        if not re.fullmatch(r'[a-z0-9-]+', slug):
            raise ValueError('Invalid Drive application slug')
        config['openIdConnect']['metadata_url'] = 'https://'+hosts['sso']+'/application/o/'+slug+'/.well-known/openid-configuration'
    for script in config.get('scripts',[]):
        url = urlsplit(script['src']).path
        if not url.startswith('/assets/apps/') or '..' in Path(url).parts:
            raise ValueError('Unexpected Drive extension asset location')
        origin = 'mail-picker.js' if 'mail-picker' in url else 'workspace.js'
        destination = drive_data/'web'/url.lstrip('/')
        destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(build/'integrations/drive'/origin,destination)
        if os.geteuid() == 0:
            for parent in [destination,destination.parent,destination.parent.parent,drive_data/'web/assets',drive_data/'web']:
                os.chown(parent,1000,1000)
        if profile.get('commit'):
            script['src']=url+'?v='+profile['commit']
    if config:
        # Tenant-neutral web theme (white sign-in page, no upstream logo), served by
        # oCIS from its web assets like the extension scripts above.
        theme = drive_data/'web'/'assets'/'themes'/'cloud'
        shutil.copytree(build/'integrations/drive/theme', theme, dirs_exist_ok=True)
        if os.geteuid() == 0:
            for item in [theme.parent, *theme.rglob('*'), theme]:
                os.chown(item,1000,1000)
        drive_config = next(output/'mounts'/m['path'] for m in mounts if m['target']=='/etc/ocis')
        (drive_config/'web-with-picker.json').write_text(json.dumps(config,indent=2)+'\n')

    for project in projects:
        stack_name = 'editor-onlyoffice' if project == 'editor' else project
        template = source/'deployment/stacks'/(stack_name+'.compose.json')
        compose = substitute(json.loads(template.read_text()))
        if project == 'mail':
            compose['services']['stalwart']['ports'].extend(mail_ports)
            policy_file = output/'mail-policy.json'
            write_private(policy_file,json.dumps(MAIL_POLICY,indent=2)+'\n')
            policy_file.chmod(0o644)
            webmail=compose['services']['webmail']
            webmail['volumes'].append(str(policy_file)+':/app/data/admin/policy.json:ro')
            ver='?v='+profile['commit'] if profile.get('commit') else ''
            logo='https://'+hosts['erp']+'/assets/erpnext_drive_integrations/company-logo-approved-v6.svg'+ver
            favicon=profile.get('favicon_url') or 'https://'+hosts['erp']+'/assets/erpnext_drive_integrations/company-favicon.svg'+ver
            if not re.fullmatch(r'https://[A-Za-z0-9.-]+/[A-Za-z0-9._/?=-]*', favicon):
                raise ValueError('favicon_url must be an https URL')
            webmail['environment'].update({'FAVICON_URL':favicon,'LOGIN_LOGO_LIGHT_URL':logo,
                'LOGIN_LOGO_DARK_URL':logo,'APP_LOGO_LIGHT_URL':'','APP_LOGO_DARK_URL':'',
                # P49: the webmail product name; an explicit CI_MAIL_WEBMAIL_APP_NAME in the profile wins
                'APP_NAME':profile.get('settings',{}).get('CI_MAIL_WEBMAIL_APP_NAME') or 'Mail'})
        for name, folder in existing_mounts.items():
            rendered = str(output/'mounts'/name) + ':'
            for service in compose['services'].values():
                service['volumes'] = [v.replace(rendered, str(Path(folder)) + ':', 1) if v.startswith(rendered) else v
                                      for v in service.get('volumes', [])]
        for name,service in compose['services'].items():
            service.pop('extra_hosts',None)
            for network in service.get('networks',{}).values():
                if isinstance(network,dict) and 'aliases' in network:
                    network['aliases'] = [a for a in network['aliases'] if not re.search(r'[a-z0-9]{24}',a)]
            if project=='erp':
                service.setdefault('environment',{})['CLOUD_DEPLOYMENT_TIER']=profile['tier']
                if profile['tier']=='test' and name in {'scheduler','queue-short','queue-long'}:
                    service['profiles']=['manual-workers']
            if project=='processing' and name=='document-worker':
                service['profiles']=['enrolled-worker']
            extra = bindings.get(project, {}).get(name, {})
            if extra.get('ports'):
                service['ports'] = list(dict.fromkeys((service.get('ports') or []) + list(extra['ports'])))
            if extra.get('extra_hosts'):
                service['extra_hosts'] = list(extra['extra_hosts'])
            # P140: the call token service creates call rooms through the call server's API at the call host's
            # public address. Inside a container that name must reach the host's proxy (which holds its
            # certificate), not the container's own loopback (a test host maps its own names to 127.0.0.1).
            if project=='chat' and name=='call-auth':
                service['extra_hosts'] = list(dict.fromkeys(service.get('extra_hosts', []) + call_auth_hosts(hosts)))
                if not service['extra_hosts']:
                    service.pop('extra_hosts')
            for volume in service.get('volumes',[]):
                host=volume.split(':',1)[0]
                if host.startswith('/') and not Path(host).exists():
                    raise ValueError('Missing prepared mount for '+project+'/'+name+': '+host)
        # Reuse volumes that already hold data (for example production's
        # pre-repository volumes) instead of creating new empty ones. The
        # profile maps this stack's logical volume names to existing names.
        for logical,existing in (profile.get('existing_volumes') or {}).get(project,{}).items():
            if logical not in compose.get('volumes',{}):
                raise ValueError('Unknown volume '+logical+' for '+project)
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',existing):
                raise ValueError('Invalid existing volume name for '+logical)
            compose['volumes'][logical]={'external':True,'name':existing}
        # Keep legacy network names working during a migration (P37): extra
        # aliases on the stack's own networks, or extra existing external
        # networks with aliases, per service.
        for service_name,networks in (profile.get('extra_networks') or {}).get(project,{}).items():
            if service_name not in compose['services']:
                raise ValueError('Unknown service '+service_name+' for '+project)
            service=compose['services'][service_name]
            for network,aliases in networks.items():
                for name in [network,*aliases]:
                    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',name):raise ValueError('Invalid network or alias name')
                attached=service.setdefault('networks',{})
                if network not in compose.get('networks',{}):
                    compose.setdefault('networks',{})[network]={'external':True,'name':network}
                entry=attached.get(network) or {}
                entry['aliases']=list(dict.fromkeys((entry.get('aliases') or [])+list(aliases)))
                attached[network]=entry
        # P57: some services reach each other through a service registry that
        # advertises one of the leader's own addresses, chosen at random at every
        # start. The follower must therefore be on every network the leader is on,
        # whatever the profile adds to either (the editor bridge could not reach
        # oCIS after a reboot because oCIS advertised its proxy-network address).
        for follower,leader in NETWORK_PEERS.get(project,[]):
            if follower in compose['services'] and leader in compose['services']:
                have=compose['services'][follower].setdefault('networks',{})
                for network in compose['services'][leader].get('networks',{}):
                    have.setdefault(network,{})
        if leave_scanner_out(compose,project,profile):
            print('ERP: rendered without the virus scanner, because this profile has no scanner stack: files that '
                  'outside senders upload (P397) cannot be taken',file=sys.stderr)
        problems=isolation_problems(compose,project)
        if problems:
            raise ValueError('Network isolation (P164, P273): '+'; '.join(problems))
        write_private(output/'compose'/(project+'.json'),json.dumps(compose,indent=2)+'\n')
    # P99: record what each mount was made from, so the drift check can tell a mount that equals main, one that
    # is behind and one changed by hand. Persistent data, secrets and reused data folders are not recorded.
    recorded = {}
    for item in mounts:
        relative = runtime_mounts.source_of(item)
        path = mount_path(item['path'])
        if (relative and item['stack'] in projects and item['path'] not in existing_mounts and path.exists()
                and (item['stack'] != 'editor' or item['service'] == editor_product)):
            recorded[item['path']] = {'source': relative, 'commit': profile.get('commit'),
                                      'sha256': runtime_mounts.digest(path)}
    runtime_mounts.record_entries(output, recorded, write_private)
    write_private(values_file,json.dumps(values,indent=2)+'\n')
    write_private(output/'ready.json',json.dumps({'instance':identity['instance'],
        'tier':identity['tier'],'projects':projects},indent=2)+'\n')
    return output


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument('--profile',required=True)
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    print(prepare(args.source,args.output,json.loads(Path(args.profile).read_text())))
