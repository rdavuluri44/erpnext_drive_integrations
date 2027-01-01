"""Check portable graph, database isolation and native runtime generation."""
import importlib.util
import hashlib
import json
import lzma
import re
import shutil
import yaml
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from authentik_blueprint import retained
import runtime_mounts
from prepare_runtime import prepare
from prepare_ingress import prepare as ingress
from prepare_auth_bridge import prepare as auth_bridge

# P261 proposal 2: a production ERP render needs a private route to the outgoing mail server on every mail role.
MAIL_ROUTE={'erp':{role:{'extra_hosts':['mx.example.com:10.20.0.1']}
                   for role in ('backend','queue-short','queue-long','scheduler')}}


class Reconstruction(unittest.TestCase):
    def test_test_runtime_cannot_publish_mail_protocols(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError,'Test may not publish'):
                prepare(ROOT,Path(folder)/'runtime',{'instance':'isolated','tier':'test',
                    'production_mail_ports':['0.0.0.0:25:25']})
    def test_mail_private_overrides_are_not_translated_twice(self):
        with tempfile.TemporaryDirectory() as folder:
            profile={'instance':'mail-test','tier':'test','domain':'example.net',
                'hosts':{k:('test.example.net' if k=='erp' else 'test-'+k+'.example.net') for k in
                    ['erp','sso','drive','office','mail','dms','respond']},
                'network':'isolated-workspace','network_subnet':'10.44.0.0/24',
                'erp_image':'example/erp:test','mail_image':'example/mail:test','projects':['mail'],
                'settings':{'CI_MAIL_WEBMAIL_OAUTH_CLIENT_ID':'test-office-mail',
                    'CI_MAIL_WEBMAIL_OAUTH_ISSUER_URL':'https://sso.example.net/application/o/test-office-mail/',
                    'CI_MAIL_WEBMAIL_SESSION_SECRET':'literal-office-mail-example.com-private-value'}}
            output=Path(folder)/'runtime';prepare(ROOT,output,profile)
            env=json.loads((output/'compose/mail.json').read_text())['services']['webmail']['environment']
            self.assertEqual(env['OAUTH_CLIENT_ID'],'test-office-mail')
            self.assertEqual(env['OAUTH_ISSUER_URL'],'https://sso.example.net/application/o/test-office-mail/')
            self.assertEqual(env['SESSION_SECRET'],'literal-office-mail-example.com-private-value')
    def test_the_erp_is_rendered_with_and_without_the_virus_scanner(self):
        with tempfile.TemporaryDirectory() as folder:
            base={'instance':'scan','tier':'test','domain':'example.net',
                'hosts':{k:('test.example.net' if k=='erp' else 'test-'+k+'.example.net') for k in
                    ['erp','sso','drive','office','mail','dms','respond']},
                'network':'isolated-workspace','network_subnet':'10.44.0.0/24',
                'erp_image':'example/erp:test','mail_image':'example/mail:test'}
            for name,more,network in (('without',{'projects':['erp']},None),
                                      ('with',{'projects':['scanner','erp']},'isolated-workspace-scanner'),
                                      ('elsewhere',{'projects':['erp'],'scanner_network':'shared-scanner'},'shared-scanner')):
                output=Path(folder)/name;prepare(ROOT,output,dict(base,**more))
                erp=json.loads((output/'compose/erp.json').read_text())
                self.assertEqual(erp['networks'].get('scanner'),{'external':True,'name':network} if network else None,name)
                self.assertEqual({n for n,s in erp['services'].items() if 'scanner' in s['networks']},
                                 {'backend','queue-short','queue-long'} if network else set(),name)
                # Docker refuses a service on a network the stack does not declare.
                for service in erp['services'].values():
                    self.assertLessEqual(set(service['networks']),set(erp['networks']))
                self.assertNotIn('${',json.dumps(erp['networks']))
    def test_onlyoffice_editor_replaces_collabora(self):
        with tempfile.TemporaryDirectory() as folder:
            hosts={k:('test.example.net' if k=='erp' else ('sso.example.net' if k=='sso' else 'test-'+k+'.example.net')) for k in
                   ['erp','sso','drive','office','mail','dms','respond']}
            profile={'instance':'oo-test','tier':'test','domain':'example.net','hosts':hosts,
                'network':'isolated-workspace','network_subnet':'10.44.0.0/24','editor_product':'onlyoffice',
                'erp_image':'example/erp:test','mail_image':'example/mail:test','projects':['drive','editor'],
                'settings':{'CI_MAIL_WEBMAIL_OAUTH_CLIENT_ID':'office-mail'}}
            # our build of the editor's script is kept in the repository only for a version meant for a site: a made-up one here
            kit=Path(folder)/'kit';kit.mkdir()
            image=json.loads((ROOT/'deployment/stacks/editor-onlyoffice.compose.json').read_text())['services']['onlyoffice']['image']
            built={name:b'made-up '+name.encode() for name in ('sdk-all-min.js','sdk-all.js')}
            for name,data in built.items():(kit/(name+'.xz')).write_bytes(lzma.compress(data))
            record={'docker_image':image,'patches':{'10-filter-follows.patch':'made-up'},'ours':{name:hashlib.sha256(data).hexdigest() for name,data in built.items()}}
            (kit/'build.json').write_text(json.dumps(record));(kit/'use.py').write_text('made-up')
            shutil.copytree(ROOT/'integrations/onlyoffice/editor/start',kit/'start')     # the files of the editors' start are the real ones (OFFICE-37)
            output=Path(folder)/'runtime'
            with patch.dict(runtime_mounts.editor_dirs,{'/opt/cloud/editor':'docs'}),self.assertRaises(SystemExit):prepare(ROOT,Path(folder)/'r1',profile)
            with patch.dict(runtime_mounts.editor_dirs,{'/opt/cloud/editor':str(kit)}):prepare(ROOT,output,profile)
            self.assertEqual(json.loads((output/'mounts/editor_onlyoffice_2/build.json').read_text()),record)
            start={p.relative_to(kit).as_posix():p.read_bytes() for p in (kit/'start').rglob('*') if p.is_file()}
            self.assertEqual({p.relative_to(output/'mounts/editor_onlyoffice_2').as_posix():p.read_bytes() for p in (output/'mounts/editor_onlyoffice_2/start').rglob('*') if p.is_file()},start)
            self.assertEqual(len(start),11)
            editor=json.loads((output/'compose/editor.json').read_text())['services']
            self.assertEqual(list(editor),['onlyoffice'])
            self.assertRegex(editor['onlyoffice']['image'],r'^onlyoffice/documentserver@sha256:[0-9a-f]{64}$')
            env=editor['onlyoffice']['environment']
            self.assertEqual((env['JWT_ENABLED'],env['WOPI_ENABLED']),('true','true'))
            self.assertGreaterEqual(len(env['JWT_SECRET']),32)
            config=json.loads((output/'mounts/editor_onlyoffice_0').read_text())
            self.assertTrue(config['services']['CoAuthoring']['autoAssembly']['enable'], 'periodic save to Drive')
            self.assertFalse(config['services']['CoAuthoring']['request-filtering-agent']['allowMetaIPAddress'])
            self.assertEqual(config['services']['CoAuthoring']['ipfilter']['rules'][0],{'address':'office-collaboration','allowed':True}, 'ONLYOFFICE 10 only calls WOPI hosts named in ipfilter')
            self.assertFalse((output/'mounts/editor_collabora_1').exists(), 'no Collabora files rendered')
            drive=json.loads((output/'compose/drive.json').read_text())['services']['collaboration']['environment']
            self.assertEqual((drive['COLLABORATION_APP_NAME'],drive['COLLABORATION_APP_PRODUCT']),('OnlyOffice','OnlyOffice'))
            self.assertEqual(drive['COLLABORATION_APP_ADDR'],'https://test-office.example.net')
            self.assertTrue(drive['COLLABORATION_APP_ICON'].startswith('https://test-office.example.net/web-apps/'))
            registry=(output/'mounts'/[m['path'] for m in json.loads((ROOT/'deployment/stacks/mounts.json').read_text()) if m['target']=='/etc/ocis'][0]/'app-registry.yaml').read_text()
            self.assertNotIn('CollaboraOnline',registry,'Drive must not default to the removed editor')
            self.assertIn('default_app: OnlyOffice',registry)
            ocis=json.loads((output/'compose/drive.json').read_text())['services']['ocis']['environment']
            self.assertEqual(ocis['FRONTEND_APP_HANDLER_SECURE_VIEW_APP_ADDR'],'com.owncloud.api.collaboration.OnlyOffice')
            routes=ingress(ROOT,profile)['http']['services']
            office=[k for k in routes if k.endswith('office')]
            self.assertEqual([routes[k]['loadBalancer']['servers'][0]['url'] for k in office],['http://editor-onlyoffice:80'])
            with self.assertRaises(ValueError):prepare(ROOT,Path(folder)/'r2',dict(profile,editor_product='wordpad'))
            # Collabora was retired after the P42 production switch.
            with self.assertRaisesRegex(ValueError,'retired'):prepare(ROOT,Path(folder)/'r3',dict(profile,editor_product='collabora'))
            # ONLYOFFICE is the default when a profile names no editor.
            plain={k:v for k,v in profile.items() if k!='editor_product'}
            with patch.dict(runtime_mounts.editor_dirs,{'/opt/cloud/editor':str(kit)}):prepare(ROOT,Path(folder)/'r4',plain)
            self.assertEqual(list(json.loads((Path(folder)/'r4/compose/editor.json').read_text())['services']),['onlyoffice'])
            self.assertFalse((ROOT/'deployment/stacks/editor.compose.json').exists())
            self.assertFalse((ROOT/'integrations/collabora').exists())
    def test_identity_stack_renders_with_restored_secrets(self):
        # P44: the sign-in stack renders, keeps Compose's $${VAR} escapes and
        # uses the secret key supplied from the backup, not a new one.
        with tempfile.TemporaryDirectory() as folder:
            hosts={k:('test.example.net' if k=='erp' else 'test-'+k+'.example.net') for k in
                   ['erp','sso','drive','office','mail','dms','respond']}
            key='restored-production-key-'+'x'*40
            profile={'instance':'identity-test','tier':'test','domain':'example.net','hosts':hosts,
                'network':'isolated-workspace','network_subnet':'10.44.0.0/24',
                'erp_image':'example/erp:test','mail_image':'example/mail:test','projects':['identity'],
                'settings':{'CI_IDENTITY_SERVER_AUTHENTIK_SECRET_KEY':key,'CI_MAIL_WEBMAIL_OAUTH_CLIENT_ID':'office-mail'}}
            output=Path(folder)/'runtime';prepare(ROOT,output,profile)
            stack=json.loads((output/'compose/identity.json').read_text())
            self.assertEqual(stack['services']['server']['environment']['AUTHENTIK_SECRET_KEY'],key)
            self.assertEqual(stack['services']['worker']['environment']['AUTHENTIK_SECRET_KEY'],key)
            self.assertIn('$${POSTGRES_DB}',json.dumps(stack['services']['postgresql']['healthcheck']))
    def test_existing_mounts_reuse_production_data_folders(self):
        # P45: production Drive keeps its data folder; nothing is created,
        # emptied or re-owned there, and only persistent data mounts qualify.
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)/'srv/files/data'; data.mkdir(parents=True); (data/'keep.txt').write_text('x')
            hosts={k:('test.example.net' if k=='erp' else 'test-'+k+'.example.net') for k in
                   ['erp','sso','drive','office','mail','dms','respond']}
            profile={'instance':'p45-test','tier':'test','domain':'example.net','hosts':hosts,
                'network':'isolated-workspace','network_subnet':'10.44.0.0/24','erp_image':'example/erp:test',
                'mail_image':'example/mail:test','projects':['drive'],
                'settings':{'CI_MAIL_WEBMAIL_OAUTH_CLIENT_ID':'office-mail'},
                'existing_mounts':{'drive_ocis_1':str(data)}}
            output=Path(folder)/'runtime';prepare(ROOT,output,profile)
            ocis=json.loads((output/'compose/drive.json').read_text())['services']['ocis']['volumes']
            self.assertIn(str(data)+':/var/lib/ocis',ocis)
            self.assertFalse((output/'mounts/drive_ocis_1').exists())
            self.assertEqual((data/'keep.txt').read_text(),'x')
            self.assertTrue(any((data/'web/assets/apps').iterdir()),'Drive add-ons installed into the reused data folder')
            for bad in [{'drive_ocis_0':str(data)},{'drive_ocis_1':'relative/path'},{'drive_ocis_1':str(Path(folder)/'missing')}]:
                with self.assertRaises(ValueError):prepare(ROOT,Path(folder)/'r2',dict(profile,existing_mounts=bad))
    def test_test_site_marker_in_every_app_and_hostname_rule(self):
        # Owner, 19 Nov 2026: rows were entered on the test site by mistake;
        # every app now shows a TEST SITE marker on test hostnames only.
        for path in ['erpnext_drive_integrations/public/session.js', 'erpnext_drive_integrations/www/place_holder.html',
                     'integrations/drive/workspace.js', 'integrations/onlyoffice/editor-wopi.ejs',
                     'integrations/dms/cloud_session/session.js', 'integrations/mail/overlay/components/cloud-test-marker.tsx']:
            text = (ROOT/path).read_text()
            self.assertIn("cloud-test-marker", text, path)
            self.assertIn("/^test[.-]/.test(location.hostname)", text, path)
            self.assertIn("window.top!==window", text, path)
        self.assertIn('<CloudTestMarker />', (ROOT/'integrations/mail/overlay/app/(main)/layout.tsx').read_text())
        with tempfile.TemporaryDirectory() as folder:
            hosts={k:('test.example.net' if k=='erp' else 'test-'+k+'.example.net') for k in
                   ['erp','sso','drive','office','mail','dms','respond']}
            base={'instance':'marker','tier':'test','domain':'example.net','hosts':hosts,'network':'n',
                  'network_subnet':'10.44.0.0/24','erp_image':'e','mail_image':'m','projects':['drive'],
                  'settings':{'CI_MAIL_WEBMAIL_OAUTH_CLIENT_ID':'office-mail'}}
            prepare(ROOT,Path(folder)/'ok',base)
            with self.assertRaises(ValueError):
                prepare(ROOT,Path(folder)/'bad1',dict(base,hosts=dict(hosts,drive='drive.example.net')))
            with self.assertRaises(ValueError):
                prepare(ROOT,Path(folder)/'bad2',dict(base,tier='production'))
    def test_coolify_registration_drops_empty_ports_and_volumes(self):
        # Coolify writes an empty volumes list back as {} (seen registering
        # production processing, 19 Nov 2026); omit empty sequences instead.
        source=(ROOT/'tools/coolify_native.py').read_text()
        self.assertIn("for field in ('ports','volumes'):", source)
        self.assertIn("if service.get(field)==[]:service.pop(field)", source)
    def test_production_bindings_are_validated_and_production_only(self):
        # P45: legacy tailnet listeners, private admin ports and fixed relay
        # addresses carried into repository stacks, production tier only.
        with tempfile.TemporaryDirectory() as folder:
            hosts={k:k+'.example.net' for k in ['erp','sso','drive','office','mail','dms','respond']}
            base={'instance':'bind','tier':'production','domain':'example.net','hosts':hosts,'network':'n',
                  'network_subnet':'10.44.0.0/24','erp_image':'e','mail_image':'m','projects':['identity'],
                  'settings':{'CI_MAIL_WEBMAIL_OAUTH_CLIENT_ID':'office-mail'},
                  'production_bindings':{'identity':{'server':{'ports':['100.64.0.1:19000:9000'],
                                                               'extra_hosts':['mx.example.net:10.45.0.1']}}}}
            prepare(ROOT,Path(folder)/'ok',base)
            server=json.loads((Path(folder)/'ok/compose/identity.json').read_text())['services']['server']
            self.assertIn('100.64.0.1:19000:9000',server['ports'])
            self.assertEqual(server['extra_hosts'],['mx.example.net:10.45.0.1'])
            for bad in [{'identity':{'server':{'ports':['not-an-ip:1:2']}}},
                        {'identity':{'server':{'extra_hosts':['bad host:10.0.0.1']}}},
                        {'identity':{'server':{'command':['x']}}}]:
                with self.assertRaises(ValueError):prepare(ROOT,Path(folder)/'bad',dict(base,production_bindings=bad))
            test_hosts={k:('test.example.net' if k=='erp' else ('sso.example.net' if k=='sso' else 'test-'+k+'.example.net')) for k in hosts}
            with self.assertRaises(ValueError):
                prepare(ROOT,Path(folder)/'t',dict(base,tier='test',hosts=test_hosts))
    def test_production_refuses_an_erp_without_a_private_mail_route(self):
        # P261 proposal 2 (owner, 15 and 19 December 2026): production sent no mail for a month because the ERP roles
        # reached the mail server's public address. A production render now refuses that, before writing anything.
        with tempfile.TemporaryDirectory() as folder:
            hosts={k:k+'.example.net' for k in ['erp','sso','drive','office','mail','dms','respond']}
            base={'instance':'route','tier':'production','domain':'example.net','hosts':hosts,'network':'n',
                  'network_subnet':'10.44.0.0/24','erp_image':'e','mail_image':'m','projects':['erp'],
                  'erp_mail_host':'mx.example.net',
                  'settings':{'CI_MAIL_WEBMAIL_OAUTH_CLIENT_ID':'office-mail'}}
            route=lambda address:{'erp':{role:{'extra_hosts':['mx.example.net:'+address]}
                                         for role in ('backend','queue-short','queue-long','scheduler')}}
            prepare(ROOT,Path(folder)/'ok',dict(base,production_bindings=route('10.20.0.1')))
            compose=json.loads((Path(folder)/'ok/compose/erp.json').read_text())['services']
            for role in ('backend','queue-short','queue-long','scheduler'):
                self.assertEqual(compose[role]['extra_hosts'],['mx.example.net:10.20.0.1'])
            missing=route('10.20.0.1');del missing['erp']['queue-long']
            public_route=route('203.0.113.5')
            cases=[(dict(base),'role backend has no private route to the mail server mx.example.net'),
                   (dict(base,production_bindings=missing),'role queue-long has no private route'),
                   (dict(base,production_bindings=public_route),'203.0.113.5, which is not a private address'),
                   (dict(base,production_bindings=route('127.0.0.1')),'127.0.0.1, which is not a private address'),
                   # the route must be for the name the ERP sends to, not another name
                   (dict(base,erp_mail_host='smtp.example.net',production_bindings=route('10.20.0.1')),
                    'no private route to the mail server smtp.example.net')]
            for number,(profile,reason) in enumerate(cases):
                output=Path(folder)/('bad%d'%number)
                with self.assertRaisesRegex(ValueError,'Refused: this production release would leave the ERP unable '
                                                       'to send mail') as caught:
                    prepare(ROOT,output,profile)
                self.assertIn(reason,str(caught.exception))
                self.assertIn('nothing was written',str(caught.exception))
                self.assertFalse(output.exists())
            # without erp_mail_host the deployment's outgoing mail server setting names the server
            named=dict(base,settings=dict(base['settings'],CI_IDENTITY_SERVER_AUTHENTIK_EMAIL__HOST='mx.example.net'))
            named.pop('erp_mail_host')
            prepare(ROOT,Path(folder)/'named',dict(named,production_bindings=route('100.64.0.7')))
            # a production render without the ERP, and every test render, is not asked for the route
            prepare(ROOT,Path(folder)/'no-erp',dict(base,projects=['identity']))
    def test_remote_auth_bridge_has_fixed_host_and_source_ip_restriction(self):
        profile={'tier':'test','hosts':{'erp':'test.example.net','sso':'sso.example.net'},
                 'test_server_ip':'192.0.2.20','identity_service':'identity@file'}
        http=auth_bridge(profile)['http']
        self.assertEqual(http['middlewares']['cloud-test-auth-source']['ipAllowList']['sourceRange'],['192.0.2.20/32'])
        self.assertEqual(http['middlewares']['cloud-test-auth-context']['headers']['customRequestHeaders']['X-Forwarded-Host'],'test.example.net')
        with self.assertRaises(ValueError):auth_bridge(dict(profile,tier='production'))
    def test_auth_bridge_private_entrypoint_has_its_own_allow_list(self):
        profile={'tier':'test','hosts':{'erp':'test.example.net','sso':'sso.example.net'},
                 'test_server_ip':['192.0.2.20','198.51.100.7'],'identity_service':'identity@file',
                 'auth_bridge_private':{'entrypoint':'private','sources':['10.0.1.1']}}
        http=auth_bridge(profile)['http'];r=http['routers'];m=http['middlewares']
        self.assertEqual(r['cloud-test-auth-context']['entryPoints'],['https'])
        self.assertEqual(m['cloud-test-auth-source']['ipAllowList']['sourceRange'],['192.0.2.20/32','198.51.100.7/32'])
        self.assertEqual(r['cloud-test-auth-context-private']['entryPoints'],['private'])
        self.assertEqual(r['cloud-test-auth-context-private']['middlewares'][0],'cloud-test-auth-private-source')
        self.assertEqual(m['cloud-test-auth-private-source']['ipAllowList']['sourceRange'],['10.0.1.1/32'])
        self.assertEqual(r['cloud-test-outpost']['entryPoints'],['https','private'])
        relayed=auth_bridge(dict(profile,relay_target='100.64.0.20'))['http']
        self.assertEqual(relayed['routers']['cloud-test-outpost']['entryPoints'],['private'],'relay owns public HTTPS for test hosts')
        # A relayed test host trusts no public address (a retired host's address
        # could be reassigned); test_server_ip is then not needed.
        self.assertNotIn('cloud-test-auth-context',relayed['routers'])
        self.assertNotIn('cloud-test-auth-source',relayed['middlewares'])
        bare={k:v for k,v in profile.items() if k!='test_server_ip'}
        self.assertIn('cloud-test-auth-context-private',auth_bridge(dict(bare,relay_target='100.64.0.20'))['http']['routers'])
        with self.assertRaises(ValueError):auth_bridge(dict(profile,relay_target='100.64.0.20',auth_bridge_private=None))
        self.assertNotIn('&id',yaml.safe_dump(auth_bridge(profile)),'plain YAML without anchors')
        self.assertNotIn('cloud-test-auth-context-private',auth_bridge(dict(profile,auth_bridge_private=None))['http']['routers'])
        for bad in [dict(profile,test_server_ip=[]),dict(profile,test_server_ip=['0.0.0.0/0']),
                    dict(profile,auth_bridge_private={'entrypoint':'https','sources':['10.0.1.1']}),
                    dict(profile,auth_bridge_private={'entrypoint':'private','sources':[]})]:
            with self.assertRaises(ValueError):auth_bridge(bad)
    def test_egress_allows_pinned_private_sso_address_only_for_sso(self):
        sys.path.insert(0,str(ROOT/'tools'))
        from test_egress import allowed_sso_addresses
        profile={'hosts':{'sso':'sso.example.net'},'proxy_hosts':{'sso.example.net':'100.64.0.10','other.example.net':'100.64.0.11'}}
        self.assertEqual(allowed_sso_addresses(profile,lambda h:{'192.0.2.5'}),{'192.0.2.5','100.64.0.10'})
        self.assertEqual(allowed_sso_addresses({'hosts':{'sso':'sso.example.net'}},lambda h:{'192.0.2.5'}),{'192.0.2.5'})
        with self.assertRaises(ValueError):allowed_sso_addresses(dict(profile,proxy_hosts={'sso.example.net':'::1'}),lambda h:set())
    def test_every_certificate_name_answers_its_http_challenge(self):
        # P11: a name whose route asks for a certificate must have a port-80 challenge route that outranks
        # every other port-80 route for that name; otherwise a host-wide redirect takes the challenge.
        files=[*sorted((ROOT/'deployment/config/proxy').glob('*.y*ml')),*sorted((ROOT/'deployment/production').glob('*.traefik.yaml'))]
        routers=[]
        for f in files:
            routers+=list(((yaml.safe_load(f.read_text()) or {}).get('http') or {}).get('routers',{}).values())
        hosts=lambda r:set(re.findall(r'Host\([`"]([^`"]+)[`"]\)',r['rule']))
        challenge=lambda r:'PathPrefix(`/.well-known/acme-challenge/`)' in r['rule']
        priority=lambda r:r.get('priority',len(r['rule']))
        named=set().union(*(hosts(r) for r in routers if (r.get('tls') or {}).get('certResolver')))
        self.assertTrue({'erp.example.com','sso.example.com','drive.example.com','respond.example.com','www.example.com'}<=named)
        for host in sorted(named):
            port80=[r for r in routers if 'http' in r.get('entryPoints',[]) and host in hosts(r)]
            answers=[priority(r) for r in port80 if challenge(r)]
            others=[priority(r) for r in port80 if not challenge(r)]
            self.assertTrue(answers,host+': no port-80 challenge route')
            self.assertGreater(max(answers),max(others,default=0),host+': another port-80 route outranks the challenge')
    def test_mail_server_refuses_a_password_on_the_public_host(self):
        # P168: Stalwart's administration runs through /jmap with a password (HTTP Basic). Only the private networks
        # may send one; tokens (Bearer) and requests without credentials go on to the mail server as before.
        import prepare_ingress
        hosts={name:('test.example.net' if name=='erp' else 'test-'+name+'.example.net')
               for name in ['erp','sso','drive','office','mail','dms','respond']}
        http=ingress(ROOT,{'hosts':hosts,'ingress_prefix':'isolated'})['http']
        routers=http['routers']
        guard=routers['isolated-mail-jmap-password']
        self.assertEqual(guard['service'],'isolated-jmap')
        self.assertEqual(guard['middlewares'],['isolated-private-admin'])
        self.assertGreater(guard['priority'],routers['isolated-mail-jmap']['priority'])
        self.assertTrue(guard['rule'].endswith(' && '+prepare_ingress.MAIL_PASSWORD_HEADER))
        for path in ['PathPrefix(`/jmap`)','PathPrefix(`/dav`)','PathPrefix(`/.well-known/`)']:
            self.assertIn(path,routers['isolated-mail-jmap']['rule'])
            self.assertIn(path,guard['rule'],'every path that reaches the mail server is guarded')
        regex=re.search(r'`Authorization`, `(.*)`\)$',prepare_ingress.MAIL_PASSWORD_HEADER).group(1)
        python=re.compile(regex.replace('\\t','\t'))
        for value in ['Basic YTpi','basic YTpi','BASIC YTpi',' \tBasic YTpi']:self.assertTrue(python.search(value),value)
        for value in ['Bearer abc','','Negotiate x']:self.assertFalse(python.search(value),value)
        # Production: the same header rule on the public entry point only, refused for everyone but the proxy itself.
        mail=yaml.safe_load((ROOT/'deployment/production/mail.traefik.yaml').read_text())['http']
        block=mail['routers']['mail-jmap-password-block']
        self.assertEqual(block['entryPoints'],['https'])
        self.assertTrue(block['rule'].endswith(' && '+prepare_ingress.MAIL_PASSWORD_HEADER))
        self.assertEqual(mail['middlewares'][block['middlewares'][0]]['ipAllowList']['sourceRange'],['127.0.0.1/32'])
        self.assertGreater(block['priority'],mail['routers']['mail-jmap']['priority'])
        for path in ['PathPrefix(`/jmap`)','PathPrefix(`/dav`)','Path(`/.well-known/jmap`)']:self.assertIn(path,block['rule'])
    def test_production_routes_keep_applications_inside_the_desk_like_the_test_routes(self):
        # P112 (owner, 8 December 2026): the rule was built in the test route builder only and never reached
        # production. Every application the builder keeps inside the Desk has the same rule in its production route
        # file, outranking that host's page routes, redirecting to the Desk at the same place.
        sys.path.insert(0,str(ROOT/'tools'))
        import prepare_ingress as pi
        for name,label,pages,unless in pi.DESK_ONLY:
            http=yaml.safe_load((ROOT/'deployment/production'/(name+'.traefik.yaml')).read_text())['http']
            host=name+'.example.com'
            router=http['routers'][name+'-desk-only']
            self.assertEqual(router['rule'],'Host(`'+host+'`) && '+pi.desk_only_rule(pages,unless),name)
            self.assertEqual(router['service'],'noop@internal')
            self.assertEqual(router['entryPoints'],['https'])
            redirect=http['middlewares'][router['middlewares'][0]]['redirectRegex']
            self.assertEqual(redirect['replacement'],'https://erp.example.com/place_holder#'+label+':${1}')
            self.assertFalse(redirect['permanent'])
            self.assertTrue(re.fullmatch(redirect['regex'],'https://'+host+'/files/spaces/personal'))
            pages_routes=[r for n,r in http['routers'].items() if n!=name+'-desk-only' and 'https' in r.get('entryPoints',[])
                          and r['rule']=='Host(`'+host+'`)']
            self.assertTrue(pages_routes,name)
            for other in pages_routes:self.assertGreater(router['priority'],other.get('priority',0),name)
        hosts={n:'test-'+n+'.example.net' for n in ['erp','sso','drive','office','mail','dms','respond']}
        routers=ingress(ROOT,{'hosts':hosts,'ingress_prefix':'isolated'})['http']['routers']
        for name,label,pages,unless in pi.DESK_ONLY:
            self.assertEqual(routers['isolated-desk-only-'+name]['rule'],'Host(`'+hosts[name]+'`) && '+pi.desk_only_rule(pages,unless))
    def test_production_chat_routes_are_the_test_routes(self):
        # P73 (owner, 8 December 2026): production's chat route file carries the routes the test builder makes for
        # chat, with the same rules, middlewares and upstream addresses (names without the builder's prefix).
        hosts={n:n+'.example.com' for n in ['erp','sso','drive','office','mail','dms','respond','chat','chat-auth','chat-web']}
        built=ingress(ROOT,{'hosts':hosts,'ingress_prefix':'x'})['http']
        prod=yaml.safe_load((ROOT/'deployment/production/chat.traefik.yaml').read_text())['http']
        # The way into the Desk is a file of its own: the switch for production.
        switch=yaml.safe_load((ROOT/'deployment/production/chat-desk-only.traefik.yaml').read_text())['http']
        self.assertEqual({k:list(v) for k,v in switch.items()},{'routers':['chat-web-desk-only'],'middlewares':['chat-web-desk-only']})
        self.assertNotIn('desk-only',json.dumps(prod),'off without that file')
        for part in switch:prod[part].update(switch[part])
        strip=lambda n:n[2:] if n.startswith('x-') else n
        names={'x-desk-only-chat-web':'chat-web-desk-only'}
        for name,router in built['routers'].items():
            if 'chat' not in name:continue
            mine=prod['routers'][names.get(name,strip(name))]
            self.assertEqual(mine['rule'],router['rule'],name)
            self.assertEqual(mine['entryPoints'],router['entryPoints'],name)
            self.assertEqual(mine['priority'],router['priority']-50000,name)
            self.assertEqual(mine['service'],router['service'] if '@' in router['service'] else strip(router['service']),name)
            wanted=[names.get(m,strip(m)) for m in router.get('middlewares',[])]
            self.assertEqual(mine.get('middlewares',[]),wanted,name)
            for m,want in zip(router.get('middlewares',[]),wanted):
                self.assertEqual(prod['middlewares'][want],built['middlewares'][m],m)
        for name,service in built['services'].items():
            if name.startswith('x-chat'):self.assertEqual(prod['services'][strip(name)],service,name)

    def test_mail_host_challenge_goes_to_the_repository_mail_service(self):
        # Stalwart renews its own SMTP/IMAP certificate for the mail host; the challenge route must name the
        # service the repository's mail routes define (the pre-repository Docker-label service is gone, P45).
        acme=yaml.safe_load((ROOT/'deployment/config/proxy/office-acme.yml').read_text())['http']['routers']
        mail=yaml.safe_load((ROOT/'deployment/production/mail.traefik.yaml').read_text())['http']
        service=acme['office-smtp-acme-validation']['service']
        self.assertTrue(service.endswith('@file'),service)
        self.assertIn(service.split('@')[0],mail['services'])
    def test_test_relay_terminates_and_forwards_only_test_hosts(self):
        sys.path.insert(0,str(ROOT/'tools'))
        from prepare_test_relay import prepare as relay
        hosts={'erp':'test.example.net','drive':'test-drive.example.net','office':'test-office.example.net',
               'mail':'test-mail.example.net','dms':'test-dms.example.net','respond':'test-respond.example.net'}
        out=relay({'tier':'test','hosts':dict(hosts,sso='sso.example.net'),'relay_target':'100.64.0.20'})
        self.assertNotIn('tcp',out,'no SNI pass-through: browsers coalesce connections')
        http=out['http']
        for host in hosts.values():
            key='cloud-test-relay-'+host.split('.')[0]
            self.assertEqual(http['routers'][key]['rule'],'Host(`'+host+'`)')
            self.assertEqual(http['routers'][key]['tls'],{'certResolver':'letsencrypt-tls'},
                             'own certificate per name, proved on port 443 (P11)')
            self.assertEqual(http['serversTransports'][key],{'serverName':host},'verify the test host certificate per name')
            self.assertEqual(http['services'][key]['loadBalancer']['servers'],[{'url':'https://100.64.0.20'}])
        port80=[r for r in http['routers'].values() if 'http' in r['entryPoints']]
        self.assertEqual([r['service'] for r in port80],['cloud-test-relay-http'],
                         'port 80, challenges included, goes to the test host, which renews through the relay')
        self.assertNotIn('sso.example.net',yaml.safe_dump(out))
        with self.assertRaises(ValueError):relay({'tier':'production','hosts':hosts,'relay_target':'100.64.0.20'})
        with self.assertRaises(ValueError):relay({'tier':'test','hosts':dict(hosts,erp='erp.example.net'),'relay_target':'100.64.0.20'})
    def test_tls_resolver_flags_are_added_once_and_keep_the_rest(self):
        sys.path.insert(0,str(ROOT/'tools'))
        from coolify_proxy_hosts import apply
        from coolify_proxy_tls_resolver import running_has
        text="services:\n  traefik:\n    command:\n    - --ping=true\n    - --certificatesresolvers.letsencrypt.acme.httpchallenge=true\n"
        once=apply(text,{},tls_resolver='letsencrypt-tls')
        command=yaml.safe_load(apply(once,{},tls_resolver='letsencrypt-tls'))['services']['traefik']['command']
        self.assertEqual(command,['--ping=true','--certificatesresolvers.letsencrypt.acme.httpchallenge=true',
                                  '--certificatesresolvers.letsencrypt-tls.acme.tlschallenge=true',
                                  '--certificatesresolvers.letsencrypt-tls.acme.storage=/traefik/acme.json'])
        with self.assertRaises(ValueError):apply(text,{},tls_resolver='bad name')
        import types
        run=lambda argv,**kw:types.SimpleNamespace(stdout=json.dumps(command))
        self.assertTrue(running_has(run=run))
        self.assertFalse(running_has(run=lambda argv,**kw:types.SimpleNamespace(stdout=json.dumps(command[:2]))))
    def test_relayed_ingress_clears_remembered_http3(self):
        import inspect
        source=inspect.getsource(ingress)
        self.assertIn("'Alt-Svc':'clear'",source)
        self.assertIn("['alt-svc-clear'] if profile.get('relay_target')",source)
    def test_proxy_restart_reattaches_coolify_networks(self):
        sys.path.insert(0,str(ROOT/'tools'))
        import types,json as _json
        from coolify_proxy_http3 import restart_keeping_networks
        state={'nets':{'coolify':{},'svc-a':{},'svc-b':{}}};calls=[]
        def run(argv,**kw):
            calls.append(argv)
            if argv[:2]==['docker','inspect']:return types.SimpleNamespace(stdout=_json.dumps(state['nets']))
            if argv[:3]==['docker','compose','up']:state['nets']={'coolify':{}}
            if argv[:3]==['docker','network','connect']:state['nets'][argv[3]]={}
            return types.SimpleNamespace(stdout='')
        self.assertEqual(restart_keeping_networks(run),['svc-a','svc-b'])
        self.assertEqual(set(state['nets']),{'coolify','svc-a','svc-b'})
    def test_relayed_host_drops_http3(self):
        sys.path.insert(0,str(ROOT/'tools'))
        from coolify_proxy_hosts import apply
        text="services:\n  traefik:\n    ports:\n    - 80:80\n    - 443:443\n    - 443:443/udp\n    command:\n    - --ping=true\n    - --entrypoints.https.http3\n"
        svc=yaml.safe_load(apply(text,{},http3=False))['services']['traefik']
        self.assertEqual(svc['ports'],['80:80','443:443']); self.assertEqual(svc['command'],['--ping=true'])
        kept=yaml.safe_load(apply(text,{}))['services']['traefik']
        self.assertIn('--entrypoints.https.http3',kept['command'])
    def test_proxy_protocol_trust_is_one_managed_flag(self):
        sys.path.insert(0,str(ROOT/'tools'))
        from coolify_proxy_hosts import apply
        text="services:\n  traefik:\n    command:\n    - --ping=true\n    - --entrypoints.https.proxyprotocol.trustedips=192.0.2.1/32\n"
        cmd=yaml.safe_load(apply(text,{},proxy_trusted=['10.0.1.1']))['services']['traefik']['command']
        self.assertEqual(cmd,['--ping=true','--entrypoints.https.forwardedheaders.trustedips=10.0.1.1/32'])
        cmd=yaml.safe_load(apply(text,{},proxy_trusted=[]))['services']['traefik']['command']
        self.assertEqual(cmd,['--ping=true'])
        with self.assertRaises(ValueError):apply(text,{},proxy_trusted=['nope'])
    def test_egress_allows_only_the_test_form_smtp_address(self):
        import ast
        source=(ROOT/'tools/test_egress.py').read_text()
        self.assertIn("smtp.get('address')",source)
        self.assertIn("'--dport',str(int(smtp.get('port',465)))",source)
        ast.parse(source)
    def test_proxy_host_pins_replace_only_their_own_entries(self):
        import sys;sys.path.insert(0,str(ROOT/'tools'))
        from coolify_proxy_hosts import apply
        text="services:\n  traefik:\n    extra_hosts:\n    - host.docker.internal:host-gateway\n    - sso.example.net:192.0.2.1\n"
        hosts=yaml.safe_load(apply(text,{'sso.example.net':'100.64.0.10'}))['services']['traefik']['extra_hosts']
        self.assertEqual(hosts,['host.docker.internal:host-gateway','sso.example.net:100.64.0.10'])
        with self.assertRaises(ValueError):apply(text,{'sso.example.net':'not-an-ip'})
        with self.assertRaises(ValueError):apply(text,{'bad host':'100.64.0.10'})
        joined=yaml.safe_load(apply("services:\n  traefik:\n    networks:\n    - coolify\n",{},'ws',['test.example.net']))
        self.assertEqual(joined['networks']['ws'],{'external':True})
        self.assertEqual(joined['services']['traefik']['networks'],{'coolify':None,'ws':{'aliases':['test.example.net']}})
        with self.assertRaises(ValueError):apply(text,{},'bad net!',[])
    def test_dms_extension_class_matches_native_settings(self):
        settings=json.loads((ROOT/'deployment/stacks/inputs.json').read_text())
        import ast
        classes={node.name for node in ast.parse((ROOT/'integrations/dms/cloud_session/apps.py').read_text()).body
                 if isinstance(node,ast.ClassDef)}
        extension=next(v['default'] for k,v in settings.items() if k.endswith('PAPERLESS_APPS'))
        self.assertIn(extension.split(',')[-1].split('.')[-1],classes)
    def test_ingress_references_and_narrow_public_response_routes(self):
        hosts={name:('test.example.net' if name=='erp' else 'test-'+name+'.example.net')
               for name in ['erp','sso','drive','office','mail','dms','respond']}
        http=ingress(ROOT,{'hosts':hosts,'ingress_prefix':'isolated'})['http']
        for router in http['routers'].values():
            self.assertTrue('@' in router['service'] or router['service'] in http['services'])
            self.assertTrue(set(router.get('middlewares',[]))<=http['middlewares'].keys())
        response=http['routers']['isolated-onboarding-response']['rule']
        self.assertIn('/api/method/erpnext_drive_integrations.onboarding.respond.answer',response)
        self.assertNotIn('/api/method/onboarding.',response)
        self.assertEqual(http['routers']['isolated-onboarding-response-root']['service'],'noop@internal')
        self.assertEqual(http['middlewares']['isolated-onboarding-response-help']['redirectRegex']['regex'],
                         r'^https://test\-respond\.example\.net/?$')
        self.assertIn('isolated-private-admin',http['routers']['isolated-office-admin']['middlewares'])
        # P92: ONLYOFFICE's own private paths, not the retired Collabora admin paths.
        office_admin=http['routers']['isolated-office-admin']['rule']
        self.assertNotIn('/cool/',office_admin); self.assertNotIn('/browser/dist/admin',office_admin)
        pattern=re.compile(re.search(r'PathRegexp\(`(.+)`\)',office_admin).group(1))
        for path in ['/info/','/info/info.json','/internal/cluster/inactive','/10.0.0-169/info/']:
            self.assertTrue(pattern.match(path),path)
        for path in ['/','/healthcheck','/web-apps/apps/api/documents/api.js','/hosting/discovery','/informed']:
            self.assertFalse(pattern.match(path),path)
    def test_test_ingress_has_production_native_app_routes(self):
        hosts={name:('test.example.net' if name=='erp' else 'test-'+name+'.example.net')
               for name in ['erp','sso','drive','office','mail','dms','respond']}
        http=ingress(ROOT,{'hosts':hosts,'ingress_prefix':'isolated'})['http']
        production=yaml.safe_load((ROOT/'deployment/config/proxy/cloud-native-clients.yaml').read_text())['http']
        for name,prod in production['routers'].items():
            test=http['routers']['isolated-'+name]
            self.assertEqual(test['rule'],prod['rule'].replace('erp.example.com','test.example.net'))
            self.assertEqual(test['service'],'isolated-erp')
            # Above the outpost-protected ERP route, as on production.
            self.assertGreater(test['priority'],http['routers']['isolated-erp']['priority'])
        bearer=http['routers']['isolated-cloud-native-bearer']
        self.assertEqual(bearer['middlewares'],['isolated-cloud-native-clean-headers','isolated-cloud-native-auth'])
        auth=http['middlewares']['isolated-cloud-native-auth']['forwardAuth']
        self.assertTrue(auth['address'].endswith('/api/method/erpnext_drive_integrations.portal.mobile.check_access'))
        self.assertFalse(auth['trustForwardHeader'])
        self.assertEqual(set(http['middlewares']['isolated-cloud-native-clean-headers']['headers']['customRequestHeaders'].values()),{''})
    def test_alert_report_route_is_private_entry_point_only(self):
        # P72 stage 2: servers reach the report method over the tailnet only. In every production route file the
        # report path is served by one POST-only router on the private entry point, without the sign-in gate but
        # with identity headers removed; no public entry point serves it.
        path='/api/method/erpnext_drive_integrations.admin_alerts.api.report'
        files=[*sorted((ROOT/'deployment/config/proxy').glob('*.y*ml')),*sorted((ROOT/'deployment/production').glob('*.traefik.yaml'))]
        found=[]
        for f in files:
            http=(yaml.safe_load(f.read_text()) or {}).get('http') or {}
            for name,router in (http.get('routers') or {}).items():
                if 'admin_alerts' in router['rule']:found.append((f.name,name,router,http.get('middlewares') or {}))
        self.assertEqual([(f,n) for f,n,_,_ in found],[('cloud-alert-report.yaml','cloud-alert-report')])
        _,_,router,middlewares=found[0]
        self.assertEqual(router['entryPoints'],['mailprivate'])
        self.assertEqual(router['rule'],'Host(`erp.example.com`) && Path(`'+path+'`) && Method(`POST`)')
        self.assertEqual(router['service'],'public-erp@file')
        self.assertGreater(router['priority'],310)                  # above the other ERP exception routes
        self.assertEqual(router['tls'],{})
        self.assertEqual(router['middlewares'],['cloud-alert-report-clean'])
        cleaned=middlewares['cloud-alert-report-clean']['headers']['customRequestHeaders']
        self.assertEqual(set(cleaned.values()),{''})
        self.assertLessEqual({'Authorization','X-authentik-username','X-authentik-uid','X-authentik-jwt'},set(cleaned))
        self.assertFalse(any('forwardAuth' in m for m in middlewares.values()))
        # The private entry point is the one the production mail routes already use.
        mail=yaml.safe_load((ROOT/'deployment/production/mail.traefik.yaml').read_text())['http']['routers']
        self.assertIn('mailprivate',mail['mail-private']['entryPoints'])
    def test_test_ingress_limits_the_alert_report_route_to_private_networks(self):
        hosts={name:('test.example.net' if name=='erp' else 'test-'+name+'.example.net')
               for name in ['erp','sso','drive','office','mail','dms','respond']}
        http=ingress(ROOT,{'hosts':hosts,'ingress_prefix':'isolated'})['http']
        report=[(n,r) for n,r in http['routers'].items() if 'admin_alerts' in r['rule']]
        self.assertEqual([n for n,_ in report],['isolated-cloud-alert-report'])
        router=report[0][1]
        self.assertEqual(router['rule'],'Host(`test.example.net`) && Path(`/api/method/erpnext_drive_integrations.admin_alerts.api.report`) && Method(`POST`)')
        self.assertEqual(router['middlewares'],['isolated-cloud-alert-report-clean','isolated-private-admin'])
        self.assertEqual(router['service'],'isolated-erp')
        self.assertGreater(router['priority'],http['routers']['isolated-erp']['priority'])
        self.assertEqual(http['middlewares']['isolated-private-admin']['ipAllowList']['sourceRange'],['100.64.0.0/10','127.0.0.1/32'])
        self.assertIn('Authorization',http['middlewares']['isolated-cloud-alert-report-clean']['headers']['customRequestHeaders'])
    def test_relay_source_is_carved_out_of_the_admin_networks(self):
        # A relay forwards public visitors; its own source address is the client Traefik sees for relayed traffic
        # unless its forwarded header is trusted, and it often sits in the same tailnet range as real admin devices.
        # prepare_ingress excludes every declared relay source from the private-admin allow list, so the relay can
        # never grant admin even on a request with no forwarded header, while real tailnet admins keep access (P169).
        import ipaddress
        hosts={name:('test.example.net' if name=='erp' else 'test-'+name+'.example.net')
               for name in ['erp','sso','drive','office','mail','dms','respond']}
        def admin_range(**extra):
            http=ingress(ROOT,dict(hosts=hosts,ingress_prefix='isolated',**extra))['http']
            return [ipaddress.ip_network(c) for c in http['middlewares']['isolated-private-admin']['ipAllowList']['sourceRange']]
        # a relay inside the default tailnet range is carved out, not rejected
        rng=admin_range(proxy_protocol_trusted_ips=['100.64.0.20'])
        self.assertFalse(any(ipaddress.ip_address('100.64.0.20') in n for n in rng))
        self.assertTrue(any(ipaddress.ip_address('100.64.0.21') in n for n in rng))   # neighbours keep admin
        self.assertTrue(any(n==ipaddress.ip_network('127.0.0.1/32') for n in rng))    # loopback kept
        self.assertNotIn(ipaddress.ip_network('100.64.0.0/10'),rng)                   # the whole /10 is no longer one entry
        # a relay given as loopback removes loopback from admin
        self.assertFalse(any(ipaddress.ip_address('127.0.0.1') in n for n in admin_range(proxy_protocol_trusted_ips=['127.0.0.1'])))
        # a custom admin range has the relay carved out of it too
        rng=admin_range(admin_networks=['172.16.0.0/12'],proxy_protocol_trusted_ips=['172.18.0.1'])
        self.assertFalse(any(ipaddress.ip_address('172.18.0.1') in n for n in rng))
        self.assertTrue(any(ipaddress.ip_address('172.18.0.2') in n for n in rng))
        # a relayed host must declare its relay source, so the entry point trusts the relay's forwarded header
        with self.assertRaises(ValueError):
            ingress(ROOT,{'hosts':hosts,'relay_target':'100.82.145.50'})
        ingress(ROOT,{'hosts':hosts,'relay_target':'100.82.145.50','proxy_protocol_trusted_ips':['100.80.249.90']})
    def test_identity_graph_is_ordered_and_contains_no_user_credentials(self):
        entries=retained(json.loads((ROOT/'integrations/authentik/configuration.json').read_text())['entries'])
        seen=set()
        def refs(value):
            if isinstance(value,dict):
                if '$ref' in value:
                    yield value['$ref']
                else:
                    for child in value.values():yield from refs(child)
            elif isinstance(value,list):
                for child in value:yield from refs(child)
        for entry in entries:
            self.assertNotIn(entry['model'],{'authentik_core.user','authentik_core.token',
                'authentik_crypto.certificatekeypair','authentik_stages_authenticator_webauthn.webauthndevice'})
            self.assertTrue(set(refs(entry))<=seen,entry['id'])
            seen.add(entry['id'])

    def test_databases_are_pinned_and_not_on_shared_application_network(self):
        for project,names in {'erp':['db','redis-cache','redis-queue'],
            'dms':['database','broker'],'identity':['postgresql']}.items():
            stack=json.loads((ROOT/'deployment/stacks'/(project+'.compose.json')).read_text())
            for name in names:
                service=stack['services'][name]
                self.assertIn('@sha256:',service['image'])
                self.assertNotIn('workspace',service['networks'])

    def test_session_registry_and_drive_configuration_are_shared(self):
        mounts=json.loads((ROOT/'deployment/stacks/mounts.json').read_text())
        for target in ['/var/lib/cloud-integration','/etc/ocis']:
            self.assertEqual(len({m['path'] for m in mounts if m['target']==target}),1)

    def test_existing_volumes_are_reused_as_external(self):
        with tempfile.TemporaryDirectory() as temp:
            profile={'instance':'isolated-prod','tier':'production','domain':'example.com',
                'hosts':{k:('erp.example.com' if k=='erp' else k+'.example.com') for k in
                    ['erp','sso','drive','office','mail','dms','respond']},
                'network':'isolated-workspace','network_subnet':'10.45.0.0/24',
                'erp_image':'example/erp:prod','mail_image':'example/mail:prod','projects':['erp'],
                'production_bindings':MAIL_ROUTE,
                'existing_volumes':{'erp':{'erp-sites':'erp-production-sites','erp-db-data':'erp-production-db-data',
                                           'erp-redis-queue-data':'erp-production-redis-queue-data'}}}
            profile['settings']={'CI_MAIL_WEBMAIL_OAUTH_CLIENT_ID':'office-mail'}
            output=Path(temp)/'runtime'; prepare(ROOT,output,profile)
            volumes=json.loads((output/'compose/erp.json').read_text())['volumes']
            self.assertEqual(volumes['erp-sites'],{'external':True,'name':'erp-production-sites'})
            self.assertEqual(volumes['erp-db-data'],{'external':True,'name':'erp-production-db-data'})
            bad=dict(profile,existing_volumes={'erp':{'erp-unknown':'x'}})
            with self.assertRaises(ValueError):prepare(ROOT,Path(temp)/'runtime2',bad)
            bad=dict(profile,existing_volumes={'erp':{'erp-sites':'../escape'}})
            with self.assertRaises(ValueError):prepare(ROOT,Path(temp)/'runtime3',bad)
    def test_extra_networks_keep_legacy_names(self):
        with tempfile.TemporaryDirectory() as temp:
            profile={'instance':'isolated-prod','tier':'production','domain':'example.com',
                'hosts':{k:('erp.example.com' if k=='erp' else k+'.example.com') for k in
                    ['erp','sso','drive','office','mail','dms','respond']},
                'network':'isolated-workspace','network_subnet':'10.45.0.0/24',
                'erp_image':'example/erp:prod','mail_image':'example/mail:prod','projects':['erp'],
                'production_bindings':MAIL_ROUTE,
                'extra_networks':{'erp':{'frontend':{'workspace':['frontend-legacy'],'coolify':['frontend-legacy']},
                                         'backend':{'workspace':['auth-backend']}}}}
            profile['settings']={'CI_MAIL_WEBMAIL_OAUTH_CLIENT_ID':'office-mail'}
            output=Path(temp)/'runtime'; prepare(ROOT,output,profile)
            compose=json.loads((output/'compose/erp.json').read_text())
            front=compose['services']['frontend']['networks']
            self.assertIn('erp-frontend',front['workspace']['aliases'])
            self.assertIn('frontend-legacy',front['workspace']['aliases'])
            self.assertEqual(front['coolify'],{'aliases':['frontend-legacy']})
            self.assertEqual(compose['networks']['coolify'],{'external':True,'name':'coolify'})
            self.assertIn('auth-backend',compose['services']['backend']['networks']['workspace']['aliases'])
            self.assertNotIn('coolify',compose['services']['db']['networks'])
            for bad in [{'erp':{'nosuch':{'workspace':['x']}}},{'erp':{'frontend':{'coolify':['../x']}}}]:
                with self.assertRaises(ValueError):prepare(ROOT,Path(temp)/('bad'+str(id(bad))),dict(profile,extra_networks=bad))
    def test_addon_frontend_build_has_explicit_node_heap(self):
        # The default Node heap depends on the build host's RAM; the Insights
        # frontend build ran out of memory on an 8 GB host without this.
        dockerfile=(ROOT/'deployment/erp/Dockerfile.addon').read_text()
        self.assertRegex(dockerfile,r'NODE_OPTIONS=--max-old-space-size=\d+ yarn build')
    def test_addon_builds_insights_before_copying_our_app(self):
        # P306: the Insights patch and frontend build must sit above every COPY of our app, so a change to our app
        # reuses the cached Insights layer. Above it only the patch script itself may be copied.
        lines=[l.strip() for l in (ROOT/'deployment/erp/Dockerfile.addon').read_text().splitlines()]
        build=next(i for i,l in enumerate(lines) if 'patch_insights_session.py /home/frappe' in l)
        self.assertIn('yarn build',lines[build+1])
        copies=[l for l in lines[:build] if l.startswith('COPY')]
        self.assertEqual(copies,['COPY --chown=frappe:frappe integrations/insights/patch_session.py /opt/cloud-build/patch_insights_session.py'])
        later=[l for l in lines[build:] if l.startswith('COPY')]
        self.assertTrue(any('erpnext_drive_integrations /home/frappe' in l for l in later))
        self.assertTrue(any(l.startswith('RUN') and 'pip install --no-deps -e' in l for l in lines[build:]))
        self.assertEqual(lines[-1],'USER frappe')
    def test_prepare_erp_only_without_other_app_secrets_or_editor_artifacts(self):
        with tempfile.TemporaryDirectory() as temp:
            profile={'instance':'isolated-test','tier':'test','domain':'example.com',
                'hosts':{k:('test.example.com' if k=='erp' else ('sso.example.com' if k=='sso' else 'test-'+k+'.example.com')) for k in
                    ['erp','sso','drive','office','mail','dms','respond']},
                'network':'isolated-workspace','network_subnet':'10.44.0.0/24',
                'erp_image':'example/erp:test','mail_image':'example/mail:test','projects':['erp']}
            profile['settings']={'CI_MAIL_WEBMAIL_OAUTH_CLIENT_ID':'test-office-mail'}
            output=Path(temp)/'runtime'
            prepare(ROOT,output,profile)
            spec=json.loads((output/'compose/erp.json').read_text())
            for role in ['backend','frontend','websocket','queue-short','queue-long','scheduler']:
                self.assertEqual(spec['services'][role]['image'],'example/erp:test')
                self.assertEqual(spec['services'][role]['environment']['CLOUD_DEPLOYMENT_TIER'],'test')
            self.assertEqual(spec['services']['scheduler']['profiles'],['manual-workers'])
            self.assertEqual(spec['services']['frontend']['environment']['BACKEND'],'erp-backend:8000')
            secrets_before=json.loads((output/'inputs.private.json').read_text())
            prepare(ROOT,output,profile)
            self.assertEqual(secrets_before['CI_ERP_DB_MYSQL_ROOT_PASSWORD'],
                json.loads((output/'inputs.private.json').read_text())['CI_ERP_DB_MYSQL_ROOT_PASSWORD'])
            self.assertTrue((output/'ready.json').exists())
            portal=(output/'rendered/erpnext_drive_integrations/www/place_holder.html').read_text()
            self.assertIn("get('client_id')==='test-office-mail'",portal)


if __name__=='__main__':unittest.main()
