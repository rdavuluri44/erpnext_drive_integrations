#!/usr/bin/env python3
"""Render complete workspace ingress for a controller's existing Traefik proxy.

Publish only to the administrator-selected proxy directory. The proxy must join
the workspace network. The test ERP can use a dedicated test identity service.
"""
import argparse
import ipaddress
import json
from pathlib import Path
import re
import sys
import yaml

# Our own helper next to this file, also when a test loads this module with tools/ on the path only for the import.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from signin_pkce import rule as pkce_rule  # noqa: E402


# The chat sign-in requests the proxy refuses (CHAT-17). Traefik matches a query rule when any value of the key
# matches, so a second, bad value is caught by matching the bad values themselves.
PKCE_NOT_S256 = '(?s)^(.{0,3}|.{5,}|[^S].{3}|S[^2].{2}|S2[^5].|S25[^6])$'
PKCE_BAD_CHALLENGE = '(?s)^(.{0,42}|.{129,}|.*[^A-Za-z0-9_-].*)$'
PKCE_REFUSED = ('PathRegexp(`(?i)^/+(authorize|%61uthorize)`) && (!Method(`GET`)'
                ' || !QueryRegexp(`code_challenge_method`, `^S256$`)'
                ' || QueryRegexp(`code_challenge_method`, `' + PKCE_NOT_S256 + '`)'
                ' || !QueryRegexp(`code_challenge`, `^[A-Za-z0-9_-]{43,128}$`)'
                ' || QueryRegexp(`code_challenge`, `' + PKCE_BAD_CHALLENGE + '`))')
# Routes no generated file with the chat sign-in host may lack (N2). Production's chat route file
# (deployment/production/chat.traefik.yaml, P73) is kept equal to these routes by tests/test_rebuild_templates.py.
CHAT_GUARDS = ('chat-auth-registration', 'chat-auth-pkce')


def check_chat_guards(result, prefix):
    routers = result['http']['routers']
    if any(name.startswith(prefix + '-chat-auth') for name in routers):
        missing = [name for name in CHAT_GUARDS if prefix + '-' + name not in routers]
        if missing:
            raise ValueError('The chat sign-in routes lack their guards: ' + ', '.join(missing))
    return result


def test_identity_origin(profile):
    origin = profile.get('erp_test_identity_origin')
    if origin and (profile.get('tier') != 'test' or not re.fullmatch(r'https://test[.-][a-z0-9.-]+', origin)):
        raise ValueError('An isolated ERP identity origin must use a test HTTPS hostname')
    return origin


# P168: a request that carries a password (HTTP Basic) in any letter case. The same rule guards the production mail
# routes (deployment/production/mail.traefik.yaml); tests/test_rebuild_templates.py checks the two agree.
MAIL_PASSWORD_HEADER = 'HeaderRegexp(`Authorization`, `(?i)^[ \\t]*basic`)'


# P198 (27 December 2026): a Drive app token opens Drive in any program, for as long as it lives, whatever way its owner has to
# sign in. Drive makes them at /auth-app and takes them only as a password (HTTP Basic; oCIS app_auth.go), so both are refused
# on Drive's own address, for everybody. Our own programs use Drive's inner address (http://drive-ocis:9200, or this server's
# loopback port). What stays: a password-protected public link, whose user name is always "public". Traefik knows no "all but",
# so the pattern spells out every other beginning; a second header beside the first one hides nothing. The same rule guards
# production (deployment/production/drive.traefik.yaml); tests/test_drive_front_door.py reads every route.
def _all_but(text,last):
    """Matches what does not begin with `text` and one character of `last`."""
    pattern='($|[^'+last+'])'
    for letter in reversed(text):pattern='($|[^'+letter+']|'+letter+pattern+')'
    return pattern


DRIVE_CLOSED=('(PathRegexp(`(?i)^/+auth-app`) || HeaderRegexp(`Authorization`, `^[ \\t]*(?i:basic)($|[^ ]| '
              +_all_but('cHVibGljO','g-v')+')`))')      # base64 of "public:"


# P112: an application is not opened on its own. A person's page visit to an application's own address (a browser
# says so: a GET with "Sec-Fetch-Dest: document"; inside the Desk it says "iframe") goes to the Desk, which opens that
# application at the same place ("#drive:/files/..."). Only the listed page addresses are redirected. Everything a
# program uses keeps answering as before: sync clients, mail programs, the phone application, the editor's callbacks,
# sign-in callbacks, public share links, webmail's pop-out windows, and the applications' own files.
# Production's route files (deployment/production/*.traefik.yaml) carry the same rules; tests/test_rebuild_templates.py
# checks that they agree (owner, 8 December 2026: a rule built here alone never reached production).
DESK_ONLY_VISIT='Method(`GET`) && Header(`Sec-Fetch-Dest`, `document`)'
DESK_ONLY=[
    ('drive','drive',['Path(`/`)','PathPrefix(`/files/spaces`)','PathPrefix(`/files/shares`)',
        'PathPrefix(`/files/trash`)','PathPrefix(`/files/search`)','PathPrefix(`/files/favorites`)','PathPrefix(`/f/`)',
        'Path(`/account`)','PathPrefix(`/external-onlyoffice/`)','PathPrefix(`/text-editor/`)'],
        # Mail's "Files" button opens Drive in embed mode as a window of its own, to pick a file (DRIVE-2);
        # that window must stay Drive (found by acts-d1, 30 November 2026).
        'Query(`embed`, `true`)'),
    ('dms','dms',['Path(`/`)','PathRegexp(`^/(dashboard|documents|view|tags|correspondents|'
        'documenttypes|storagepaths|customfields|savedviews|sharelinks|workflows|mail|trash|settings|config|'
        'usersgroups|tasks|logs)(/|$)`)'],None),
    ('mail','mail',['Path(`/`)','PathRegexp(`^(/[a-z]{2}(-[A-Za-z]{2,4})?)?/(mail|calendar|'
        'contacts|settings)(/|$)`)'],None),
]


# P252: the page shown instead of the sign-in gateway's empty 400 on its return address (our app's public folder).
SIGNIN_RESTART_PAGE='/assets/erpnext_drive_integrations/signin-restart.html'


def desk_only_rule(pages,unless=None):
    """The part of a desk-only route's rule after Host(...)."""
    return '('+DESK_ONLY_VISIT+' && ('+' || '.join(pages)+')'+(' && !'+unless if unless else '')+')'


def prepare(source, profile):
    source=Path(source)
    hosts=profile['hosts']
    prefix=profile.get('ingress_prefix','workspace')
    if not re.fullmatch(r'[a-z0-9-]+',prefix):raise ValueError('Invalid ingress prefix')
    routers,services,middlewares={},{},{}
    def service(name,url):
        services[name]={'loadBalancer':{'servers':[{'url':url}]}}
    def route(name,host,target,priority=200,path=None,middleware=()):
        rule='Host(`'+host+'`)'+(' && '+path if path else '')
        routers[name]={'rule':rule,'entryPoints':['https'],'priority':50000+priority,
            'service':target,'tls':{'certResolver':profile.get('cert_resolver','letsencrypt')}}
        # Behind a TCP pass-through relay HTTP/3 (UDP) cannot reach this host:
        # tell browsers to forget any HTTP/3 alternative they remembered.
        middleware=list(middleware)+(['alt-svc-clear'] if profile.get('relay_target') else [])
        if middleware:routers[name]['middlewares']=list(middleware)
    service('erp','http://erp-frontend:8080')
    service('drive','http://drive-ocis:9200')
    service('office','http://editor-onlyoffice:80')
    service('mail','http://mail-webmail:3000')
    service('jmap','http://mail-stalwart:8080')
    service('dms','http://dms-paperless:8000')
    service('website','http://website-web:8080')
    sso_url='https://'+hosts['sso'] if profile.get('existing_sso',True) else 'http://identity-server:9000'
    service('sso',sso_url)
    erp_outpost = 'sso'
    erp_forward_auth = profile.get('forward_auth_url', sso_url + '/outpost.goauthentik.io/auth/traefik')
    if test_identity_origin(profile):
        test_identity_backend = 'http://cloud-test-identity-server:9000'
        service('erp-identity', test_identity_backend)
        erp_outpost = 'erp-identity'
        erp_forward_auth = test_identity_backend + '/outpost.goauthentik.io/auth/traefik'
    # Remote SSO must expose a test-host outpost route. Preserve the browser's
    # Host for that route; TLS still validates the server URL's SSO hostname.
    middlewares['identity-clean']={'headers':{'customRequestHeaders':{
        key:'' for key in ['X-authentik-username','X-authentik-email','X-authentik-groups',
            'X-authentik-uid','X-authentik-jwt','X-authentik-meta-jwks']}}}
    middlewares['sso-auth']={'forwardAuth':{'address':erp_forward_auth,
        'trustForwardHeader':True,'authResponseHeaders':['X-authentik-username','X-authentik-groups',
                                                      'X-authentik-email','X-authentik-uid']}}
    middlewares['frame']={'headers':{'customResponseHeaders':{'X-Frame-Options':''}}}
    # Every answer of the editor's address: the browser gives its pages a process of their own, so a document that is busy does
    # not stop the Desk and Drive around it (same domain, else one process for all). The first page of the address decides.
    # Production's twin: deployment/production/office-onlyoffice.traefik.yaml.
    middlewares['office-own-process']={'headers':{'customResponseHeaders':{'Origin-Agent-Cluster':'?1'}}}
    middlewares['alt-svc-clear']={'headers':{'customResponseHeaders':{'Alt-Svc':'clear'}}}
    middlewares['dms-frame']={'headers':{'customResponseHeaders':{'X-Frame-Options':'',
        'Content-Security-Policy':"frame-ancestors 'self' https://"+hosts['erp']}}}
    admin_networks=profile.get('admin_networks',['100.64.0.0/10','127.0.0.1/32'])
    # The relay's source on this host (it forwards public visitors) must never count as private, or every
    # private-only route below would be public through the relay (P72 stage 2; P169). The admin check uses the
    # client address Traefik sees. For relayed traffic that is the relay's own source unless its forwarded header
    # is trusted (the entry point's forwardedheaders.trustedips, set from proxy_protocol_trusted_ips in
    # coolify_proxy_hosts.py); a relay often sits in the same tailnet range as real admin devices (admin_networks),
    # so a relay inside that range would otherwise grant admin to the whole internet. Exclude every declared relay
    # source from admin_networks so its own address can never pass, even on a request that carries no forwarded
    # header, while real tailnet admins keep access.
    relay_sources=[ipaddress.ip_network(relay if '/' in relay else relay+('/128' if ':' in relay else '/32'))
                   for relay in profile.get('proxy_protocol_trusted_ips') or []]
    admin_nets=[ipaddress.ip_network(n) for n in admin_networks]
    for relay in relay_sources:
        kept=[]
        for net in admin_nets:
            if not net.overlaps(relay):
                kept.append(net)                       # unrelated range: keep
            elif relay.subnet_of(net) and relay!=net:
                kept.extend(net.address_exclude(relay))  # relay sits inside: carve it out
            # else net == relay, or net is wholly inside the relay range: drop it entirely
        admin_nets=kept
    # A relayed host must declare its relay source, so the entry point trusts the relay's forwarded header and the
    # admin check sees each visitor's real address, not the relay's. Without it the relay's source is the client for
    # every public visitor (P169).
    if profile.get('relay_target') and not relay_sources:
        raise ValueError('A relayed test host must declare its relay source in proxy_protocol_trusted_ips (P169)')
    admin_networks=[str(n) for n in sorted(admin_nets, key=lambda n:(n.version, n.network_address.packed, n.prefixlen))]
    middlewares['private-admin']={'ipAllowList':{'sourceRange':admin_networks}}
    route('erp',hosts['erp'],'erp',middleware=['identity-clean','sso-auth'])
    if profile.get('website_front_page'):
        # P47: the company front page answers the exact front path of the host and
        # its own assets under /front/; every other path keeps going to the portal
        # and the ERP unchanged.
        # P63: on a host that is both landing page and portal, "/" shows the landing page only to
        # visitors without an ERP session (the ERP's own sign-in cookie system_user=yes); signed-in
        # people get the portal at "/" with a clean address, as on a production ERP host.
        signed_in='HeaderRegexp(`Cookie`, `(^|;[ ]*)system_user=yes`)'
        route('website-front',hosts['erp'],'website',priority=5000,path='(Path(`/`) && !'+signed_in+')')
        route('website-assets',hosts['erp'],'website',priority=5000,path='PathPrefix(`/front/`)')
    route('outpost',hosts['erp'],erp_outpost,300,'PathPrefix(`/outpost.goauthentik.io/`)')
    # P252: the gateway's return address, as production's erp-public-auth-callback (identity-apps.yaml). A return after
    # the gateway's cookie expired gets an empty 400; the page signin-restart.html starts the sign-in again.
    middlewares['signin-restart']={'errors':{'status':['400'],'service':prefix+'-erp','query':SIGNIN_RESTART_PAGE}}
    route('outpost-return',hosts['erp'],erp_outpost,310,'Path(`/outpost.goauthentik.io/callback`)',
          middleware=['signin-restart'])
    # These app endpoints perform their own signed OIDC / CSRF / token checks.
    # Only the exact public bootstrap/static endpoints bypass the outpost.
    method='/api/method/erpnext_drive_integrations.portal.'
    # P148, P147: /mail-signed-in and /chat-signed-in are the phone app's mail and chat sign-in return pages (static;
    # they drop the sign-in answer).
    public=['Path(`/login`)','Path(`/signed-out`)','Path(`/mail-signed-in`)','Path(`/chat-signed-in`)',
            'PathPrefix(`/assets/`)']
    public += ['Path(`'+method+name+'`)' for name in ['sso.start_signin','sso.finish_logout',
                'sso.session_status','sso.backchannel','push.worker']]
    route('erp-bootstrap',hosts['erp'],'erp',250,'('+' || '.join(public)+')',middleware=['identity-clean'])
    route('drive',hosts['drive'],'drive',middleware=['frame'])
    middlewares['drive-closed']={'ipAllowList':{'sourceRange':['127.0.0.1/32']}}
    route('drive-app-tokens',hosts['drive'],'noop@internal',400,DRIVE_CLOSED,middleware=['drive-closed'])
    route('office',hosts['office'],'office',middleware=['frame','office-own-process'])
    # ONLYOFFICE 10 has no admin panel; its status page (/info) and cluster
    # interface (/internal), also under a /<version>/ prefix, stay private even if
    # its own localhost-only rule is ever opened (P92; Collabora's paths retired).
    route('office-admin',hosts['office'],'office',400,
          'PathRegexp(`^(/[0-9]+[.][0-9]+[.][0-9]+[.-][A-Za-z0-9_]+)?/(info|internal)(/.*)?$`)',middleware=['office-own-process','private-admin'])   # the header first: the refusal carries it too
    route('mail',hosts['mail'],'mail',middleware=['frame'])
    route('mail-jmap',hosts['mail'],'jmap',300,
          '(PathPrefix(`/jmap`) || PathPrefix(`/dav`) || PathPrefix(`/.well-known/`))')
    # P168: Stalwart is administered through the same JMAP endpoint people use, and accepts a password (HTTP
    # Basic). People and our apps sign in with a token from the sign-in service (Bearer); only the administrator
    # and our set-up tools send a password, and the tools use the server's private port. So a password sent to
    # the mail server's paths is refused on the public host and accepted from the private networks only (the
    # backup door: the local administrator over the tailnet).
    route('mail-jmap-password',hosts['mail'],'jmap',350,'(PathPrefix(`/jmap`) || PathPrefix(`/dav`) || '
          'PathPrefix(`/.well-known/`)) && '+MAIL_PASSWORD_HEADER,middleware=['private-admin'])
    route('mail-admin',hosts['mail'],'mail',400,
          '(PathPrefix(`/admin`) || PathPrefix(`/api/admin`))',middleware=['private-admin'])
    # Native webmail deliberately publishes a filtered read-only feature
    # policy here. Blocking it with the admin UI also hides organisation gates.
    # Writes and every other administration route remain private.
    route('mail-public-policy',hosts['mail'],'mail',450,
          '(Path(`/api/admin/policy`) && Method(`GET`))')
    route('dms',hosts['dms'],'dms',middleware=['dms-frame'])
    # Chat (P73), only where the profile names its two hosts. The sign-in service (MAS) answers its own host and
    # the three client paths Synapse delegates to it; everything else on the chat host is Synapse.
    # P111/P112 (owner, 28 November 2026): the chat screen is used inside the Desk. Its sign-in passes through
    # pages of the chat sign-in service, which forbids every frame; here they may be shown inside the Desk, and
    # nowhere else.
    in_desk={'headers':{'customResponseHeaders':{'X-Frame-Options':'',
        'Content-Security-Policy':"frame-ancestors 'self' https://"+hosts['erp']}}}
    if 'chat' in hosts and 'chat-auth' in hosts:
        service('chat','http://chat-synapse:8008')
        service('chat-auth','http://chat-mas:8080')
        route('chat',hosts['chat'],'chat',
              # also the two discovery files: chat apps read there that rooms are never encrypted, and other
              # servers find this one there once the administrator lets people chat with other servers
              path='(PathPrefix(`/_matrix`) || PathPrefix(`/_synapse/client`) || PathPrefix(`/_synapse/mas`)'
                   ' || PathPrefix(`/.well-known/matrix/`))')
        route('chat-delegated',hosts['chat'],'chat-auth',300,
              'PathRegexp(`^/_matrix/client/[^/]+/(login|logout|refresh)$`)')
        middlewares['chat-auth-frame']=in_desk
        route('chat-auth',hosts['chat-auth'],'chat-auth',middleware=['chat-auth-frame'])
        # P18, P73: only the Desk's chat screen and our phone app may sign people in. The authentication service
        # knows both already, so no other chat app may register itself: its registration address answers 403 to
        # everyone (nobody connects from the proxy's own address).
        middlewares['chat-auth-closed']={'ipAllowList':{'sourceRange':['127.0.0.1/32']}}
        route('chat-auth-registration',hosts['chat-auth'],'chat-auth',300,'PathPrefix(`/oauth2/registration`)',
              middleware=['chat-auth-closed'])
        # Review of 2b243b4 and 3233775 (1 December 2026): MAS 1.30 accepts a sign-in request from our public clients
        # with no PKCE, with "plain", with a challenge but no method (which means plain), and with a challenge of any
        # length, so a sign-in code caught on the way back could be used without the app's secret. Both our clients
        # use S256. The sign-in address passes only as a GET whose every method is S256 and whose every challenge is
        # 43 to 128 URL-safe characters; anything else on it (another method, a missing or second value, another
        # spelling of the path) is refused here (CHAT-17).
        route('chat-auth-pkce',hosts['chat-auth'],'chat-auth',400,'('+PKCE_REFUSED+')',middleware=['chat-auth-closed'])
        # The phone app's chat sign-in returns to https://<ERP host>/chat-signed-in (owner, 6 December 2026, C2), not
        # to the chat address, so nothing of the stack's `links` server is routed on the chat address.
        chat_settings=profile.get('settings') or {}
        # The discovery files name the chat address: it must be exactly this host's address.
        chat_url=chat_settings.get('CI_CHAT_CONFIGURE_CHAT_PUBLIC_URL')
        if chat_url is not None and str(chat_url).rstrip('/')+'/'!='https://'+hosts['chat']+'/':
            raise ValueError('CI_CHAT_CONFIGURE_CHAT_PUBLIC_URL must be https://<the chat host>/')
        # P146: where the server name is the company's own domain rather than the chat address, chat apps find the
        # chat service through the discovery files on that domain's address. That address usually belongs to
        # another application (the company website), so the route is made only where the profile says so.
        server_name=str(chat_settings.get('CI_CHAT_CONFIGURE_CHAT_SERVER_NAME') or hosts['chat'])
        if not re.fullmatch(r'[a-z0-9]([a-z0-9.-]*[a-z0-9])?',server_name):
            raise ValueError('CI_CHAT_CONFIGURE_CHAT_SERVER_NAME must be a host name')
        if server_name!=hosts['chat'] and profile.get('chat_server_name_route') is True:
            service('chat-links','http://chat-links:8080')
            route('chat-server-name',server_name,'chat-links',6000,
                  '(Path(`/.well-known/matrix/client`) || Path(`/.well-known/matrix/server`))')
    # The browser's chat screen (Element Web) has a name of its own, never the chat server's: files people
    # upload are served from the server's name and must not share an origin with the screen. It may be shown
    # inside the Desk and inside no other page.
    if 'chat-web' in hosts and 'chat' in hosts:
        service('chat-web','http://chat-web:8080')
        middlewares['chat-web']={'headers':{'customResponseHeaders':{'X-Frame-Options':'',
            'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
            'Content-Security-Policy':"frame-ancestors 'self' https://"+hosts['erp']}}}
        route('chat-web',hosts['chat-web'],'chat-web',middleware=['chat-web'])
    # P140: calls. The call host carries the token service (`/livekit/jwt`) and the call server's signalling
    # (`/livekit/sfu`, a WebSocket). The call server runs on the host's own network (its media port is on the host's
    # address on the private network), so the proxy reaches it on the host. Sound and pictures never pass the proxy:
    # there is no relay on the internet (owner, 25 December 2026).
    if 'chat-turn' in hosts:
        raise ValueError('Calls no longer have a relay on the internet. Remove from the profile: the host name chat-turn')
    if 'chat-call' in hosts and 'chat' in hosts:
        service('chat-call-auth','http://chat-call-auth:8080')
        service('chat-call','http://'+profile.get('call_host_address','host.docker.internal')+':7880')
        middlewares['chat-call-auth-path']={'stripPrefix':{'prefixes':['/livekit/jwt']}}
        middlewares['chat-call-path']={'stripPrefix':{'prefixes':['/livekit/sfu']}}
        route('chat-call-auth',hosts['chat-call'],'chat-call-auth',path='PathPrefix(`/livekit/jwt/`)',
              middleware=['chat-call-auth-path'])
        route('chat-call',hosts['chat-call'],'chat-call',path='PathPrefix(`/livekit/sfu/`)',
              middleware=['chat-call-path'])
    # P112: a person's page visit to an application's own address goes to the Desk (DESK_ONLY above).
    if profile.get('apps_only_inside_desk',True):
        def desk_only(name,host,label,pages,unless=None):
            middlewares['desk-only-'+name]={'redirectRegex':{'regex':'^https://'+re.escape(host)+'(/.*)?$',
                'replacement':'https://'+hosts['erp']+'/place_holder#'+label+':${1}','permanent':False}}
            route('desk-only-'+name,host,'noop@internal',350,desk_only_rule(pages,unless),
                  middleware=['desk-only-'+name])
        for name,label,pages,unless in DESK_ONLY:desk_only(name,hosts[name],label,pages,unless)
        # The chat screen keeps its place after "#", which a server never sees: its own address opens the Desk's chat.
        # Every page of it (P198), `/index.html` too: a phone's browser holds a chat sign-in of our app, and chat's sign-in
        # service cannot tell the two apart. In the Desk the screen is a frame, never a page.
        if 'chat-web' in hosts and 'chat' in hosts:desk_only('chat-web',hosts['chat-web'],'chat',['PathPrefix(`/`)'])
        # The business system's own pages, opened on their own, open inside the Desk too ("#open:/desk/...").
        desk_only('erp',hosts['erp'],'open',['PathRegexp(`^/(desk|insights)(/|$)`)'])
    middlewares['office-home']={'redirectRegex':{'regex':'^https://'+re.escape(hosts['office'])+'/?$',
        'replacement':'https://'+hosts['drive']+'/files/spaces/personal','permanent':False}}
    route('office-home',hosts['office'],'noop@internal',1000,'Path(`/`)',middleware=['office-home'])
    # Public vendor response methods remain narrowed by the application's guest
    # gate, random expiring links and first-device binding. No general guest API.
    response=yaml.safe_load((source/'deployment/config/proxy/onboarding-response.yaml').read_text())
    replacements={'erp.example.com':hosts['erp'],'respond.example.com':hosts['respond']}
    def replace(value):
        if isinstance(value,dict):return {k:replace(v) for k,v in value.items()}
        if isinstance(value,list):return [replace(v) for v in value]
        if isinstance(value,str):
            for a,b in replacements.items():value=value.replace(a,b)
        return value
    response=replace(response['http'])
    response['middlewares']['onboarding-response-help']['redirectRegex'].update({
        'regex':'^https://'+re.escape(hosts['respond'])+'/?$',
        'replacement':'https://'+hosts['respond']+'/link-help'})
    for name,value in response.get('routers',{}).items():
        value['priority']=50000+value.get('priority',300)
        if value['service']!='noop@internal':value['service']='erp'
        routers[name]=value
    middlewares.update(response.get('middlewares',{}))
    # Native apps (our phone apps) get exactly production's routes, read from the
    # same file: the token POST and Bearer requests checked by portal.mobile.check_access
    # (identity headers stripped).
    # Without them the outpost answers the app with the passkey page instead of JSON.
    for name in ['cloud-native-clients.yaml']:
        native=replace(yaml.safe_load((source/'deployment/config/proxy'/name).read_text())['http'])
        for key,value in native['routers'].items():
            value.update({'priority':50000+value['priority'],'service':'erp',
                'tls':{'certResolver':profile.get('cert_resolver','letsencrypt')}})
            if profile.get('relay_target'):value['middlewares']=value.get('middlewares',[])+['alt-svc-clear']
            routers[key]=value
        middlewares.update(native.get('middlewares',{}))
    # P72 stage 2: servers report to the ERP alert inbox. Production serves the route on its private (tailnet-only)
    # entry point; the test ingress has only the public one, so it uses production's route (same rule and header
    # cleaning) limited to the private networks, as every other private-only route here (private-admin).
    report=replace(yaml.safe_load((source/'deployment/config/proxy/cloud-alert-report.yaml').read_text())['http'])
    for key,value in report['routers'].items():
        value.update({'entryPoints':['https'],'priority':50000+value['priority'],'service':'erp',
            'tls':{'certResolver':profile.get('cert_resolver','letsencrypt')}})
        if key in ('mail-alert-webhook','mail-files'):
            # P149: only the test mail server's own source (`mail_alert_sources`); without it the route is left out,
            # so it refuses everyone. admin_networks is not widened for it.
            sources=[str(ipaddress.ip_network(v,strict=False)) for v in profile.get('mail_alert_sources') or []]
            if not sources:continue
            report['middlewares']['mail-alert-source']={'ipAllowList':{'sourceRange':sources}}
        else:
            value['middlewares']=value.get('middlewares',[])+['private-admin']
        if profile.get('relay_target'):value['middlewares']+=['alt-svc-clear']
        routers[key]=value
    middlewares.update(report.get('middlewares',{}))
    # P347: the support relay, where the profile says it runs here (`support_relay`: true): production's route, private
    # networks only. `{"host": <a name for the relay only>, "gates": [<GATE_ADDRESS of signin-gate.compose.yml>]}`: thin clients
    # reach that name through their gate, so its address is let in for this name and no other.
    if profile.get('support_relay'):
        own=profile['support_relay'] if isinstance(profile['support_relay'],dict) else {}
        name=own.get('host') or hosts['erp']
        if not re.fullmatch(r'([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]',name) or own.get('host') in hosts.values():
            raise ValueError('support_relay.host must be a name of its own')
        if own.get('gates') and not own.get('host'):
            raise ValueError('support_relay.gates needs support_relay.host')
        relay=replace(yaml.safe_load((source/'deployment/config/proxy/cloud-support-relay.yaml').read_text())['http'])
        relay['middlewares']['cloud-support-relay-private']={'ipAllowList':{'sourceRange':admin_networks+[
            str(ipaddress.IPv4Address(gate))+'/32' for gate in own.get('gates') or []]}}
        for value in relay['routers'].values():
            value['rule']=value['rule'].replace('Host(`'+hosts['erp']+'`)','Host(`'+name+'`)')
        for key,value in relay['routers'].items():
            value.update({'priority':50000+value['priority'],'tls':{'certResolver':profile.get('cert_resolver','letsencrypt')}})
            if profile.get('relay_target'):value['middlewares']+=['alt-svc-clear']
            routers[key]=value
        services.update(relay['services']);middlewares.update(relay['middlewares'])
    # P148 (register AUTHENTIK-15): the test sign-in service gets the production rule for its mail client, on the same
    # proxy as its own route file. The refusal is an allow-list of nobody.
    middlewares['signin-refused']={'ipAllowList':{'sourceRange':['127.0.0.1/32']}}
    routers['signin-mail-pkce']={'rule':pkce_rule(hosts['sso'],profile.get('mail_client_id','test-office-mail')),
        'entryPoints':['https'],'priority':51000,'service':'sso',
        'tls':{'certResolver':profile.get('cert_resolver','letsencrypt')},'middlewares':['signin-refused']}
    if not profile.get('existing_sso',True):route('sso',hosts['sso'],'sso')
    # Prefix every local reference, allowing this file alongside other projects.
    result={'http':{'routers':{},'services':{},'middlewares':{}}}
    for name,value in routers.items():
        value['service']=prefix+'-'+value['service'] if '@' not in value['service'] else value['service']
        value['middlewares']=[prefix+'-'+m if '@' not in m else m for m in value.get('middlewares',[])]
        result['http']['routers'][prefix+'-'+name]=value
    for category,items in [('services',services),('middlewares',middlewares)]:
        result['http'][category]={prefix+'-'+k:v for k,v in items.items()}
    return check_chat_guards(result,prefix)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument('--profile',required=True)
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    data=prepare(args.source,json.loads(Path(args.profile).read_text()))
    Path(args.output).write_text(yaml.safe_dump(data,sort_keys=False))
