#!/usr/bin/env python3
"""Native Stalwart JMAP configuration (made on v1.1, re-checked on v1.3.2) from a private operator profile.

Keep the recovery credential and this profile on the deployment host. Test mode
retargets OIDC, removes copied local account credentials and disables protocol
listeners; the workspace egress policy separately blocks external delivery. On both
tiers people may use mail only through our own clients (P18, `restrict_people`).
"""
import argparse
import base64
import gzip
import json
from pathlib import Path
import urllib.request
import subprocess
import time


class NativeError(RuntimeError):
    def __init__(self,method,result):
        super().__init__('Native Mail operation failed: '+method)
        self.kind=result.get('type')
        self.bootstrap='bootstrap mode' in result.get('description','').lower()
        self.invalid_fields=[field for section in ['notCreated','notUpdated']
            for problem in (result.get(section) or {}).values() for field in problem.get('properties',[])]
        # Error codes only (for example alreadyExists); never descriptions or payloads.
        self.item_types=sorted({problem.get('type') for section in ['notCreated','notUpdated','notDestroyed']
            for problem in (result.get(section) or {}).values()})


class Client:
    def __init__(self,url,credential):
        self.url=url.rstrip('/');self.authorization='Basic '+base64.b64encode(credential.encode()).decode()

    def call(self,method,arguments,using=('urn:ietf:params:jmap:core',)):
        body=json.dumps({'using':list(using),'methodCalls':[[method,arguments,'operation']]}).encode()
        request=urllib.request.Request(self.url+'/jmap',data=body,
            headers={'Authorization':self.authorization,'Content-Type':'application/json'})
        with urllib.request.urlopen(request,timeout=60) as response:data=response.read()
        if data[:2]==b'\x1f\x8b':data=gzip.decompress(data)
        name,result,_=json.loads(data)['methodResponses'][0]
        if name=='error' or result.get('notCreated') or result.get('notUpdated') or result.get('notDestroyed'):
            # Native errors may echo submitted fields. Never print the payload.
            raise NativeError(method,result)
        return result


# P18 (owner, 29 November 2026): people use mail only in the Desk's webmail and in our phone app, both signed in
# through the sign-in service with a passkey. Other mail apps are refused by the server itself:
# - no IMAP, POP3 or ManageSieve listener, and no SMTP listener except port 25 (mail from other servers) and
#   465 (our sender-only service accounts, MAIL-2; their source networks are limited by their app passwords);
# - the built-in User role, which people hold, is denied the IMAP, POP3 and ManageSieve permissions and may not make
#   app passwords, API keys, Stalwart passkeys or a password of its own. The denials are added to the role's
#   `disabledPermissions`, the same way mail retention (P69) denies permanent deletion, so the two keep each other;
# - people hold no password, app password or API key, so nothing but a sign-in token from our clients works.
# The service accounts have roles of their own (`Custom`) and are left alone, as are administrators.
DENIED_PREFIXES=('imap','pop3','sieve')
DENIED={'sysAppPasswordCreate','sysAppPasswordUpdate','sysApiKeyCreate','sysApiKeyUpdate',
        'sysPasskeyCreate','sysPasskeyUpdate','sysAccountPasswordUpdate'}
SMTP_PORTS={'25','465'}


def listener_ports(row):
    return {str(address).rsplit(':',1)[-1] for address in (row.get('bind') or {})}


def unwanted_listener(row,tier):
    protocol=str(row.get('protocol','')).lower()
    if protocol in {'imap','pop3','managesieve'}:return True
    # Test keeps no SMTP at all: the workspace egress policy and the absent port bindings stop delivery there.
    return protocol=='smtp' and (tier=='test' or not listener_ports(row)<=SMTP_PORTS)


def denied_permissions(user_role):
    """The User role's denials after P18: what it has, plus every other-app and own-credential permission."""
    names=set(user_role.get('enabledPermissions') or {})|DENIED
    return {**(user_role.get('disabledPermissions') or {}),
            **{name:True for name in names if name.startswith(DENIED_PREFIXES) or name in DENIED}}


def exchange_off(client):
    """P163 (owner, 2 December 2026): Stalwart 1.2's Exchange protocols (EWS, MAPI over HTTP, ActiveSync,
    Autodiscover) stay off: they are other mail apps (P18), and mail retention (P69) has not been proved on them.
    Off is upstream's default; set it anyway so a changed default or a hand-made switch cannot open them.
    Returns True when it changed the setting. Stalwart 1.1 has no Exchange object."""
    try:current=client.call('x:Exchange/get',{'ids':['singleton']})['list']
    except NativeError as error:
        if error.kind=='unknownMethod':return False
        raise
    if current and current[0].get('enable') is False:return False
    client.call('x:Exchange/set',{'update':{'singleton':{'enable':False}}})
    return True


def restrict_people(client,tier):
    listeners=client.call('x:NetworkListener/get',{})['list']
    destroy=[row['id'] for row in listeners if unwanted_listener(row,tier)]
    if destroy:client.call('x:NetworkListener/set',{'destroy':destroy})
    exchange_changed=exchange_off(client)
    users=[row for row in client.call('x:Role/get',{})['list']
           if row.get('description')=='User' and not row.get('memberTenantId')]
    if len(users)!=1:raise ValueError('The built-in User role could not be identified')
    user_role=users[0]
    denied=denied_permissions(user_role)
    changed=bool(destroy) or exchange_changed
    if denied!=(user_role.get('disabledPermissions') or {}):
        client.call('x:Role/set',{'update':{user_role['id']:{'disabledPermissions':denied}}});changed=True
    people=[row for row in client.call('x:Account/get',{})['list']
            if row.get('@type')=='User' and (row.get('roles') or {}).get('@type')=='User']
    removed=0
    for person in people:
        for kind in ['x:AppPassword','x:ApiKey']:
            found=client.call(kind+'/get',{'accountId':person['id']}).get('list',[])
            if found:
                client.call(kind+'/set',{'accountId':person['id'],'destroy':[row['id'] for row in found]});removed+=len(found)
    with_credentials={row['id']:{'credentials':{}} for row in people if row.get('credentials')}
    if with_credentials:client.call('x:Account/set',{'update':with_credentials})
    # Listeners and role permissions are read by the running server at start only (seen on the test server: a closed
    # listener still answered and a person could still make an app password until a restart).
    return {'listeners_closed':len(destroy),'exchange_turned_off':exchange_changed,'people':len(people),
            'credentials_removed':removed+len(with_credentials),'restart_needed':changed}


# P273 (owner, 16 December 2026): every message that arrives over SMTP is handed, at the end of DATA, to the shared
# virus scanner's mail filter (clamav-milter in the `scanner` stack). An infected message is refused with a 5xx (the
# sender's server bounces it); when the scanner cannot be reached the message is deferred with a 4xx (`tempfail`,
# the default) or, if the administrator chose `accept`, taken unscanned. The filter is addressed by its fixed address
# on the scanner network (CI_SCANNER_CLAMAV_ADDRESS): the mail server resolves a filter's name once, when it loads
# its settings, and leaves the filter out if the name does not resolve then (Stalwart 1.2.4 and 1.3.1,
# crates/common/src/config/smtp/session.rs), which a stopped scanner would cause. Register entry MAIL-9.
VIRUS_SCAN={'host':'172.30.252.10','port':7357,'when_down':'tempfail'}
FILTER_PORT=7357


def virus_scan_settings(profile):
    """The profile's `virus_scan` section over the defaults, checked. None when it is switched off."""
    import ipaddress
    scan={**VIRUS_SCAN,**(profile.get('virus_scan') or {})}
    if scan.get('enabled') is False:return None
    ipaddress.IPv4Address(str(scan['host']))
    if not isinstance(scan['port'],int) or not 1<=scan['port']<=65535:raise ValueError('virus_scan.port must be a port')
    if scan['when_down'] not in ('tempfail','accept'):raise ValueError('virus_scan.when_down must be tempfail or accept')
    return scan


def virus_scan_filter(client,profile):
    """Keep exactly one mail filter, ours, pointing at the scanner (or none when switched off). Our filter is the one
    on the filter port; any other filter on that port is removed. Returns True when anything changed: the server reads
    its filters when it loads its settings, so a change needs a restart."""
    scan=virus_scan_settings(profile)
    rows=[row for row in client.call('x:MtaMilter/get',{})['list'] if row.get('port')==FILTER_PORT]
    if scan is None:
        if rows:client.call('x:MtaMilter/set',{'destroy':[row['id'] for row in rows]})
        return bool(rows)
    wanted={'enable':{'match':{},'else':'true'},'host':str(scan['host']),'port':scan['port'],'stages':{'data':True},
            'tempFailOnError':scan['when_down']=='tempfail','protocolVersion':'v6','useTls':False,
            'allowInvalidCerts':False,'connectTimeout':10000,'commandTimeout':30000,'dataTimeout':120000}
    keep,extra=(rows[0],rows[1:]) if rows else (None,[])
    if extra:client.call('x:MtaMilter/set',{'destroy':[row['id'] for row in extra]})
    if keep is None:
        client.call('x:MtaMilter/set',{'create':{'virus':wanted}});return True
    if all(keep.get(key)==value for key,value in wanted.items()):return bool(extra)
    client.call('x:MtaMilter/set',{'update':{keep['id']:wanted}})
    return True


# P149 (owner, 1 December 2026): the mail server tells the ERP about new mail and changed mail, and the ERP sends
# content-free alerts to the phones (erpnext_drive_integrations/notifications/mail.py). Only these two events, signed
# with a shared key; the ERP reads nothing else from them. Register entry MAIL-8.
ALERT_EVENTS={'message-ingest.ham':True,'jmap.method-call':True}
ALERT_METHOD='/api/method/erpnext_drive_integrations.notifications.mail.stalwart_events'
ALERT_MARK='mail-alerts'              # X-Cloud-Webhook: marks our one webhook (the webhook object has no name field)
READER='mail-alert-reader'            # the ERP's account-listing login: it reads accounts, mailing lists and domains, nothing else
READER_PERMISSIONS={'authenticate':True,'sysAccountGet':True,'sysMailingListGet':True,'sysDomainGet':True}


def key_id(key):
    """The key's short public fingerprint (the same as mail_rules.key_id), sent as X-Cloud-Key-Id."""
    import hashlib
    return hashlib.sha256(key.encode()).hexdigest()[:12]


def ours(row):
    return (row.get('httpHeaders') or {}).get('X-Cloud-Webhook')==ALERT_MARK or str(row.get('url','')).endswith(ALERT_METHOD)


def alert_webhook(client,alerts):
    """Keep exactly one webhook to the ERP: ours is found by its mark; every other webhook marked ours or pointing at
    the ERP method (for example one copied with production's data to test) is removed. Returns True when anything
    changed, the key included (its fingerprint is in a header). The key is read from a file on the deployment host and
    sent to the mail server only; it is never printed."""
    import re
    url=alerts['url']
    if not re.fullmatch(r'https?://[a-z0-9.-]+(:[0-9]{1,5})?'+re.escape(ALERT_METHOD),url):
        raise ValueError('The alert webhook must point at the ERP method '+ALERT_METHOD)
    key=Path(alerts['signature_key_file']).read_text().strip()
    if len(key)<32:raise ValueError('The alert webhook key must be at least 32 characters')
    headers={'X-Cloud-Webhook':ALERT_MARK,'X-Cloud-Key-Id':key_id(key)}
    if alerts.get('site'):headers['X-Frappe-Site-Name']=alerts['site']
    wanted={'enable':True,'url':url,'level':'trace','events':ALERT_EVENTS,'eventsPolicy':'include',
        'lossy':False,'throttle':1000,'timeout':10000,'httpHeaders':headers,
        'signatureKey':{'@type':'Value','secret':key}}
    rows=[row for row in client.call('x:WebHook/get',{})['list'] if ours(row)]
    keep=next((row for row in rows if (row.get('httpHeaders') or {}).get('X-Cloud-Webhook')==ALERT_MARK),None)
    extra=[row['id'] for row in rows if keep is None or row['id']!=keep['id']]
    if extra:client.call('x:WebHook/set',{'destroy':extra})
    if keep is None:
        client.call('x:WebHook/set',{'create':{'alerts':wanted}});return True
    same=all(keep.get(k)==v for k,v in wanted.items() if k!='signatureKey')
    # The stored key is not compared (the server may not give it back); the fingerprint header changes with it.
    client.call('x:WebHook/set',{'update':{keep['id']:wanted}})
    return bool(extra) or not same


def alert_reader(client,profile,alerts,domain_id,by_name):
    """The ERP's account-listing login, made and kept by the set-up (no manual step): a User with a custom role and
    only `authenticate` and the right to read accounts, mailing lists and domains (the last two since 29 December 2026:
    a received file opens for who has its mailbox, `file_links/mail_boxes.py`), and one app password. Its login and secret go to `reader_file` on the deployment host
    (0600, outside this repository), from where the ERP's `account_reader_file` is filled (the one source of the
    secret; the copy step is in the SOP). A rerun keeps the credential only when signing in with it still works;
    otherwise every app password of the login is replaced. `reader_networks` (the ERP's source addresses) is required
    on production: the login can read every account's stored credential hashes (seen on the test server), so it is
    usable from the ERP only. Returns True when a new credential was written."""
    import os
    if profile.get('tier')=='production' and not alerts.get('reader_networks'):
        raise ValueError('On production the reader login needs reader_networks (the ERP source addresses)')
    output=Path(alerts['reader_file']).resolve();source=Path(__file__).resolve().parents[2]
    if output==source or source in output.parents:raise ValueError('Credentials must stay outside the repository')
    value={'@type':'User','name':READER,'domainId':domain_id,'description':'Lists accounts for the ERP mail alerts',
        'roles':{'@type':'Custom','roleIds':{}},
        'permissions':{'@type':'Replace','enabledPermissions':READER_PERMISSIONS,'disabledPermissions':{}}}
    row=by_name.get(READER)
    if row and row.get('@type')!='User':raise ValueError('Conflicting non-user account '+READER)
    if row:
        ident=row['id'];client.call('x:Account/set',{'update':{ident:value}})
    else:ident=client.call('x:Account/set',{'create':{'reader':value}})['created']['reader']['id']
    state=json.loads(output.read_text()) if output.exists() else {}
    existing=client.call('x:AppPassword/get',{'accountId':ident}).get('list',[])
    if state.get('login') and state.get('secret') and reader_works(client.url,state['login'],state['secret']):
        return False
    if existing:client.call('x:AppPassword/set',{'accountId':ident,'destroy':[c['id'] for c in existing]})
    credential={'description':'ERP mail alerts: list accounts only',
        'permissions':{'@type':'Replace','permissions':READER_PERMISSIONS}}
    if alerts.get('reader_networks'):
        import ipaddress
        credential['allowedIps']={str(ipaddress.ip_network(v,strict=False)):True for v in alerts['reader_networks']}
    made=client.call('x:AppPassword/set',{'accountId':ident,'create':{'reader':credential}})['created']['reader']
    output.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    pending=output.with_suffix('.pending')
    old=os.umask(0o077)
    try:pending.write_text(json.dumps({'login':READER+'@'+profile['mail_domain'],'secret':made['secret'],
        'account_id':ident,'credential_id':made['id']})+'\n')
    finally:os.umask(old)
    pending.chmod(0o600);os.replace(pending,output)
    return True


def reader_works(url,login,secret):
    """Sign in as the reader and list what it may read: the only proof that the stored credential still works."""
    try:
        client=Client(url,login+':'+secret)
        for call in ('x:Account/get','x:MailingList/get','x:Domain/get'):client.call(call,{'properties':['id']})
        return True
    except (NativeError,OSError,ValueError):
        return False


def alerts_setup(client,profile,domain_id,by_name):
    """The reader login and the webhook (P149). Returns True when the mail server must restart."""
    alerts=profile['alerts']
    alert_reader(client,profile,alerts,domain_id,by_name)
    # Telemetry sinks are built when the server loads its settings: on the test server (1 December 2026) a webhook
    # made through the API delivered nothing until the server restarted, and delivered at once after it.
    return alert_webhook(client,alerts)


def configure(profile):
    if profile['tier'] not in {'test','production'}:raise ValueError('Unknown deployment tier')
    client=Client(profile['admin_url'],profile['recovery_credential'])
    directory={'@type':'Oidc','description':profile.get('directory_name','Workspace SSO'),
        'issuerUrl':profile['issuer'],'claimUsername':profile.get('claim_username','office_mailbox'),
        'claimGroups':None,'claimName':None,
        # P18: only our own clients' sign-ins are accepted: the webmail's, and the phone app's once it has one.
        'acceptedAudiences':{name:True for name in [profile['client_id'],*profile.get('extra_client_ids',[])]},
        'opaqueTokenValidation':'none','unscopedTokens':'interoperable',
        # Stalwart 1.3.0 removed 'trustedProvider' (P292); a directory without a tenant still reaches its issuer.
        'skipAudienceValidation':False,'allowIdTokenClaims':False,'allowInvalidCerts':False,
        'lenientIssuerMatch':False,'usernameDomain':None}
    try:current=client.call('x:Directory/get',{})['list']
    except NativeError as error:
        if error.kind!='forbidden' or not error.bootstrap:raise
        from urllib.parse import urlsplit
        def activate():
            subprocess.run(['docker','restart',profile['container']],check=True,stdout=subprocess.DEVNULL)
            for attempt in range(30):
                try:return client.call('x:Directory/get',{})['list']
                except NativeError as state:
                    if state.kind=='forbidden' and state.bootstrap:return None
                    raise
                except OSError:
                    if attempt==29:raise
                    time.sleep(1)
        # Recover an interrupted previous setup before trying to create its
        # default domain again. Only a server still in bootstrap restarts here.
        current=activate()
        if current is None:
            client.call('x:Bootstrap/set',{'update':{'singleton':{
                'defaultDomain':profile['mail_domain'],
                'defaultHostname':profile.get('mail_hostname') or urlsplit(profile['public_url']).hostname,
                'requestTlsCertificate':False,'generateDkimKeys':profile['tier']=='production'}}})
            current=activate()
            if current is None:raise RuntimeError('Native Mail bootstrap did not activate')
    match=next((row for row in current if row.get('description')==directory['description']),None)
    if not match and profile['tier']=='test':
        oidc=[row for row in current if row.get('@type')=='Oidc']
        if len(oidc)==1:match=oidc[0]
    if match:
        ident=match['id'];client.call('x:Directory/set',{'update':{ident:directory}})
    else:ident=client.call('x:Directory/set',{'create':{'workspace':directory}})['created']['workspace']['id']
    domain_rows=client.call('x:Domain/get',{})['list']
    domain=next((row for row in domain_rows if row['name']==profile['mail_domain']),None)
    if not domain:
        domain_id=client.call('x:Domain/set',{'create':{'workspace':{'name':profile['mail_domain'],'enable':True}}})['created']['workspace']['id']
    else:domain_id=domain['id']
    accounts=client.call('x:Account/get',{})['list']
    by_name={row['name']:row for row in accounts if row.get('domainId')==domain_id}
    for account in profile.get('accounts',[]):
        if account['name'] in by_name:continue
        value={'@type':account['type'],'name':account['name'],'domainId':domain_id,
               'description':account.get('description',account['name']),
               'roles':{'@type':'User' if account['type']=='User' else 'Default'}}
        created=client.call('x:Account/set',{'create':{'account':value}})['created']['account']
        by_name[account['name']]=dict(value,id=created['id'])
        if account['type']=='Group':
            import shared_folders
            shared_folders.make(client,created['id'])   # Drafts and Sent, by their role
    for account in profile.get('accounts',[]):
        if account['type']!='User' or 'groups' not in account:continue
        membership={by_name[group]['id']:True for group in account['groups']}
        client.call('x:Account/set',{'update':{by_name[account['name']]['id']:{'memberGroupIds':membership}}})
    client.call('x:Authentication/set',{'update':{'singleton':{'directoryId':ident}}})
    policy=restrict_people(client,profile['tier'])
    policy['virus_filter_changed']=virus_scan_filter(client,profile)
    policy['restart_needed']=policy['restart_needed'] or policy['virus_filter_changed']
    if profile.get('alerts') and profile['tier']=='production':
        policy['alert_webhook_changed']=alerts_setup(client,profile,domain_id,by_name)
        policy['restart_needed']=policy['restart_needed'] or policy['alert_webhook_changed']
    if policy['restart_needed'] and profile['tier']=='production':
        subprocess.run(['docker','restart',profile['container']],check=True,stdout=subprocess.DEVNULL)
        for attempt in range(30):
            try:client.call('x:Directory/get',{});break
            except OSError:
                if attempt==29:raise
                time.sleep(1)
    if profile['tier']=='test':
        from urllib.parse import urlsplit
        hostname = urlsplit(profile['public_url']).hostname
        settings = client.call('x:SystemSettings/get', {'ids':['singleton']})['list'][0]
        services = {key:dict(value, hostname=hostname, cleartext=False)
                    for key,value in settings['services'].items()}
        client.call('x:SystemSettings/set', {'update':{'singleton':{
            'defaultHostname':hostname, 'services':services}}})
        accounts=client.call('x:Account/get',{})['list']
        # The alerts' reader keeps its login on test too (it can only list accounts); every other User loses its own.
        updates={row['id']:{'credentials':{}} for row in accounts if row.get('@type')=='User' and row.get('name')!=READER}
        if updates:client.call('x:Account/set',{'update':updates})
        if profile.get('alerts'):
            # Made after the clean-up above and before the restart below, which also starts the webhook.
            by_name={row['name']:row for row in accounts if row.get('domainId')==domain_id}
            policy['alert_webhook_changed']=alerts_setup(client,profile,domain_id,by_name)
        listeners=client.call('x:NetworkListener/get',{})['list']
        destroy=[row['id'] for row in listeners if unwanted_listener(row,'test')]
        if destroy:client.call('x:NetworkListener/set',{'destroy':destroy})
        # Native settings persist immediately but session advertisements are
        # cached by the running server. Activate them before opening webmail.
        subprocess.run(['docker','restart',profile['container']],check=True,stdout=subprocess.DEVNULL)
        request=urllib.request.Request(client.url+'/.well-known/jmap',
            headers={'Authorization':client.authorization})
        for attempt in range(30):
            try:
                with urllib.request.urlopen(request,timeout=30) as response:session=json.load(response)
                break
            except OSError:
                if attempt==29:raise
                time.sleep(1)
        for key in ['apiUrl','downloadUrl','uploadUrl','eventSourceUrl']:
            if urlsplit(session[key]).hostname != hostname:
                raise RuntimeError('Test Mail still advertises a non-test endpoint')
    return {'configured':True,'tier':profile['tier'],'account_names':sorted(by_name),'people_policy':policy}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--profile',required=True)
    print(configure(json.loads(Path(parser.parse_args().profile).read_text())))
