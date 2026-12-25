#!/usr/bin/env python3
"""Render Headscale's config.yaml, policy.hujson and proxy route from a deployment profile (P29).

Written with AI assistance (Claude). Owner, 7 December 2026: production must be reproducible from the repository.

    python3 integrations/headscale/render.py --profile PROFILE.json --output DIR

Profile keys (JSON; no secret belongs in it):
  server_url      the public HTTPS address of the server, e.g. https://vpn.example.com (required)
  base_domain     a name different from server_url's host, e.g. nodes.example.internal (required)
  prefix_v4       the nodes' address range inside 100.64.0.0/10 (default 100.100.0.0/16)
  bind            the host address Headscale listens on (the host's private-network address; required for the route)
  port            the host port (default 8085)
  cert_resolver   the proxy's certificate resolver for the route (default letsencrypt)
  settings_port   optional: the host port of the thin clients' settings file server (settings.compose.yml,
                  usually 8086); with it the route also sends /thinclient/settings/ there (P194)
  reports_from    optional, with settings_port: the sign-in gate's internal address (signin-gate.compose.yml
                  GATE_ADDRESS); with it the route takes the thin clients' support reports under /thinclient/reports/,
                  from that address only (owner, 10 December 2026)
  admins          Headscale user names of the administrators (sign-in accounts), added to group:admins
  oidc            optional: {"issuer": ..., "client_id": ..., "allowed_groups": [...]}. The client secret is never in
                  the profile: it is a root-only file in the data volume, /var/lib/headscale/oidc-client-secret.
  relay           optional, true: the own relay on the same https name with STUN on UDP 3478, and the public relay
                  list empty (P241 3b; compose.relay.yml publishes the STUN port). Absent: the public relay list.
  ephemeral_idle  optional: the idle time after which an ephemeral (phone) node is removed, e.g. 10h (P241 3d;
                  1 to 999 minutes or hours). Absent: the template's 30m.
Without relay and ephemeral_idle, config.yaml is exactly as before (production unchanged).

Writes DIR/config.yaml, DIR/policy.hujson, DIR/cloud-headscale.yaml (for the proxy's dynamic folder) and
DIR/rendered-from.json (the repository commit the files came from; the drift check reads it, P201). Refuses a
placeholder left in a setting, a value that looks like a secret, and sign-in without any administrator.
"""
import argparse
import ipaddress
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ROUTE = ROOT / 'deployment/config/proxy/cloud-headscale.yaml'
SECRET_PATH = '/var/lib/headscale/oidc-client-secret'
COMMIT = re.compile(r'[0-9a-f]{40}')
OIDC_MARK = '# __OIDC_BLOCK__'
PLACEHOLDER = re.compile(r'__[A-Z][A-Z0-9_]*__')
SECRET_WORDS = re.compile(r'secret|password|private_key|token', re.I)
PUBLIC_RELAY = '''derp:
  server:
    enabled: false                    # the trial uses the public relay list; an own relay is a later decision
  urls:
    - https://controlplane.tailscale.com/derpmap/default
'''
OWN_RELAY = '''derp:
  server:
    enabled: true                     # the own relay (P241 3b): /derp on the same https name, STUN on UDP 3478
    verify_clients: true              # it relays for this server's own nodes only (also Headscale 0.29.8's default)
    region_id: 999
    region_code: own
    region_name: Own relay
    stun_listen_addr: 0.0.0.0:3478
    private_key_path: /var/lib/headscale/derp_server_private.key
    automatically_add_embedded_derp_region: true
  urls: []                            # no public relay list
'''
IDLE = "    inactivity_timeout: 30m   # a removed phone's node is deleted after this idle time"


class ProfileError(ValueError):
    pass


def _https(url):
    parts = urlparse(url or '')
    if parts.scheme != 'https' or not parts.hostname or parts.path not in ('', '/'):
        raise ProfileError('server_url must be an https address with no path: ' + str(url))
    return parts.hostname


def _no_secret(profile):
    def walk(value, path):
        if isinstance(value, dict):
            for key, item in value.items():
                if SECRET_WORDS.search(key):
                    raise ProfileError('a secret does not belong in the profile: ' + path + key)
                walk(item, path + key + '.')
        elif isinstance(value, list):
            for item in value:
                walk(item, path)
    walk(profile, '')


def oidc_block(oidc):
    groups = oidc.get('allowed_groups') or []
    if not oidc.get('issuer', '').startswith('https://') or not oidc.get('client_id'):
        raise ProfileError('oidc needs an https issuer and a client_id')
    if not groups or not all(re.fullmatch(r'[A-Za-z0-9 ._-]+', g) for g in groups):
        raise ProfileError('oidc needs allowed_groups (sign-in group names)')
    return '\n'.join([
        'oidc:',
        '  issuer: ' + oidc['issuer'],
        '  client_id: ' + oidc['client_id'],
        '  client_secret_path: ' + SECRET_PATH + '   # root-only, inside the data volume',
        '  scope: ["openid", "profile", "email"]',
        '  pkce:',
        '    enabled: true',
        '    method: S256',
        '  allowed_groups: [' + ', '.join(groups) + ']',
    ])


def render_config(profile, template=None):
    text = (template or (HERE / 'config.yaml.template').read_text(encoding='utf-8'))
    host = _https(profile.get('server_url'))
    base = profile.get('base_domain') or ''
    if not re.fullmatch(r'[a-z0-9-]+(\.[a-z0-9-]+)+', base) or base == host:
        raise ProfileError('base_domain must be a domain name different from the server address')
    prefix = profile.get('prefix_v4', '100.100.0.0/16')
    if not ipaddress.ip_network(prefix).subnet_of(ipaddress.ip_network('100.64.0.0/10')):
        raise ProfileError('prefix_v4 must lie inside 100.64.0.0/10')
    text = text.replace('__SERVER_URL__', profile['server_url'].rstrip('/'))
    text = text.replace('__BASE_DOMAIN__', base)
    text = text.replace('v4: 100.100.0.0/16', 'v4: ' + prefix)
    if OIDC_MARK not in text:
        raise ProfileError('the template has no sign-in marker')
    oidc = profile.get('oidc')
    text = text.replace(OIDC_MARK, oidc_block(oidc) if oidc else '# (no sign-in: the profile has no oidc)')
    relay = profile.get('relay')
    if relay not in (None, False, True):
        raise ProfileError('relay is true (the own relay) or absent')
    if relay:
        if text.count(PUBLIC_RELAY) != 1:
            raise ProfileError('the template has no public relay block')
        text = text.replace(PUBLIC_RELAY, OWN_RELAY)
    idle = profile.get('ephemeral_idle')
    if idle is not None:
        if not isinstance(idle, str) or not re.fullmatch(r'[1-9][0-9]{0,2}[mh]', idle):
            raise ProfileError('ephemeral_idle is minutes or hours, e.g. 10h')
        if text.count(IDLE) != 1:
            raise ProfileError('the template has no ephemeral idle line')
        text = text.replace(IDLE, IDLE.replace('30m', idle))
    left = [line for line in text.splitlines() if PLACEHOLDER.search(line) and not line.lstrip().startswith('#')]
    if left:
        raise ProfileError('placeholder left: ' + left[0].strip())
    return text


def render_policy(profile, policy=None):
    text = policy or (HERE / 'policy.hujson').read_text(encoding='utf-8')
    admins = profile.get('admins') or []
    if profile.get('oidc') and not admins:
        raise ProfileError('sign-in is on but no administrator is named (admins)')
    for name in admins:
        if not re.fullmatch(r'[^\s"\\]+', name):
            raise ProfileError('admins holds names without spaces or quotes')
    anchor = '"group:admins": ["admin@"]'
    if text.count(anchor) != 1:
        raise ProfileError('the policy has no admins group anchor')
    return text.replace(anchor, '"group:admins": ' + json.dumps(['admin@'] + list(admins)))


SETTINGS_BLOCKS = ('SETTINGS_ROUTER', 'SETTINGS_SERVICE')
REPORTS_BLOCKS = ('REPORTS_ROUTER', 'REPORTS_MIDDLEWARE')


def _settings_blocks(text, keep, names=SETTINGS_BLOCKS):
    """The thin clients' settings route (P194): kept, without its marker lines, when the profile names settings_port;
    otherwise left out whole, so a server without the settings file gets exactly the Headscale route. The same for
    the support reports' route (names=REPORTS_BLOCKS)."""
    for name in names:
        begin, end = '# __%s_BEGIN__' % name, '# __%s_END__' % name
        if text.count(begin) != 1 or text.count(end) != 1:
            raise ProfileError('the route has no %s markers' % name.lower())
        lines, out, inside = text.split('\n'), [], False
        for line in lines:
            if line.strip() == begin:
                inside = True
                continue
            if line.strip() == end:
                inside = False
                continue
            if inside and not keep:
                continue
            out.append(line)
        text = '\n'.join(out)
    return text


def render_route(profile, route=None):
    host = _https(profile.get('server_url'))
    bind = str(ipaddress.ip_address(profile.get('bind') or ''))
    port = int(profile.get('port', 8085))
    if not 1024 <= port <= 65535:
        raise ProfileError('port must be 1024 to 65535')
    text = route or ROUTE.read_text(encoding='utf-8')
    settings_port = profile.get('settings_port')
    if settings_port is not None:
        settings_port = int(settings_port)
        if not 1024 <= settings_port <= 65535 or settings_port == port:
            raise ProfileError('settings_port must be 1024 to 65535 and differ from port')
    reports_from = profile.get('reports_from')
    if reports_from is not None:
        try:
            reports_from = str(ipaddress.IPv4Address(reports_from))
        except ValueError:
            raise ProfileError("reports_from must be the sign-in gate's IPv4 address") from None
        if settings_port is None:
            raise ProfileError('reports_from needs settings_port (the reports go to the settings server)')
    text = _settings_blocks(text, keep=settings_port is not None)
    text = _settings_blocks(text, keep=reports_from is not None, names=REPORTS_BLOCKS)
    if reports_from is not None:
        text = text.replace('sourceRange: [192.0.2.250/32]', 'sourceRange: [%s/32]' % reports_from)
    text = text.replace('Host(`vpn.example.com`)', 'Host(`%s`)' % host)
    text = text.replace('url: http://192.0.2.10:8085', 'url: http://%s:%d' % (bind, port))
    if settings_port is not None:
        text = text.replace('url: http://192.0.2.10:8086', 'url: http://%s:%d' % (bind, settings_port))
    return text.replace('certResolver: letsencrypt', 'certResolver: ' + profile.get('cert_resolver', 'letsencrypt'))


def repository_commit(root=None):
    """The commit of the checkout this renderer runs from (P201): the drift check compares it with main. Only a clean,
    committed checkout may be rendered, so what runs is always a commit of the repository."""
    root = str(root or ROOT)
    out = subprocess.run(['git', '-C', root, 'rev-parse', 'HEAD'], capture_output=True, text=True)
    commit = out.stdout.strip()
    if out.returncode or not COMMIT.fullmatch(commit):
        raise ProfileError('render from a git checkout of the repository (its commit is recorded for the drift check)')
    changed = subprocess.run(['git', '-C', root, 'status', '--porcelain', '--untracked-files=no'],
                             capture_output=True, text=True).stdout.strip()
    if changed:
        raise ProfileError('the checkout has uncommitted changes: render only from a committed revision')
    return commit


def render(profile, output, commit=None):
    _no_secret(profile)
    commit = commit or repository_commit()
    if not COMMIT.fullmatch(commit):
        raise ProfileError('commit must be a full 40-character commit')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    (output / 'config.yaml').write_text(render_config(profile), encoding='utf-8', newline='\n')
    (output / 'policy.hujson').write_text(render_policy(profile), encoding='utf-8', newline='\n')
    if profile.get('bind'):
        (output / 'cloud-headscale.yaml').write_text(render_route(profile), encoding='utf-8', newline='\n')
    # The drift check's record of what runs (deployment/drift-check.example.json, stack "headscale").
    (output / 'rendered-from.json').write_text(json.dumps({'stack': 'headscale', 'commit': commit}) + '\n',
                                                encoding='utf-8', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--profile', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    render(json.loads(Path(args.profile).read_text(encoding='utf-8')), args.output)
    print('rendered config.yaml, policy.hujson, rendered-from.json' + (' and cloud-headscale.yaml' if
          json.loads(Path(args.profile).read_text(encoding='utf-8')).get('bind') else '') + ' into ' + args.output)
