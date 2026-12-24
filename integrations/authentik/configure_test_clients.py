"""Run with `ak shell` on the existing identity host, using a private profile.

Create test providers from existing approved native templates. Existing flows,
users, groups and production providers are never edited. Test providers sign out
through a test flow of their own (P133): end the session, then the test ERP's
/signed-out page, which forwards to the landing page, as production does. Results contain fresh
test client secrets: write them privately and transfer only to the test host.
"""
import json
from pathlib import Path
import re
import secrets

from django.db import transaction
from authentik.blueprints.v1.common import get_attrs
from authentik.core.models import Application, Group, Provider
from authentik.outposts.models import Outpost
from authentik.policies.models import PolicyBinding
from authentik.providers.oauth2.models import ScopeMapping
from authentik.providers.proxy.models import ProxyProvider

# P148: the phone app's mail sign-in return path on the ERP's host (the same in integrations/authentik/configuration.json).
MAIL_APP_RETURN_PATH = '/mail-signed-in'
# P148, ML-2 on #225 (owner, 6 December 2026): the mail client's tokens, settings of the private profile's `office-mail`
# entry with their default and allowed range (the same values as office-mail in configuration.json):
# - access_token_minutes: how long one access token works. Short, because the mail server accepts it until it ends and
#   the phone holds it; the app renews it with its refresh token without the person noticing.
# - refresh_token_days: how long the app stays signed in to mail without a passkey (the webmail too).
# - refresh_renew_days: a refresh in the last this-many days of a refresh token gives a new one for refresh_token_days
#   (the old one is revoked), so a person who opens mail at least once a week stays signed in; 0 renews at every
#   refresh. Must be below refresh_token_days.
MAIL_TOKEN_SETTINGS = {'access_token_minutes': (5, 1, 60), 'refresh_token_days': (30, 1, 90),
                       'refresh_renew_days': (7, 0, 29)}
# No test client offers the password grant (P148; owner, 1 December 2026), whatever the production provider it is
# copied from still lists; the mail client offers exactly the authorization code and its refresh token.
MAIL_GRANT_TYPES = ['authorization_code', 'refresh_token']


def mail_token_lifetimes(settings):
    """authentik's three lifetime fields of the mail client from its profile entry; raises ValueError naming the
    setting that is not a whole number in its range."""
    values = {}
    for name, (default, low, high) in MAIL_TOKEN_SETTINGS.items():
        value = settings.get(name, default)
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError('%s must be a whole number from %d to %d' % (name, low, high))
        values[name] = value
    if values['refresh_renew_days'] >= values['refresh_token_days']:
        raise ValueError('refresh_renew_days must be below refresh_token_days')
    return {'access_token_validity': 'minutes=%d' % values['access_token_minutes'],
            'refresh_token_validity': 'days=%d' % values['refresh_token_days'],
            'refresh_token_threshold': ('days=%d' % values['refresh_renew_days']) if values['refresh_renew_days']
            else 'seconds=0'}


def grant_types(key, copied):
    """The test client's grant types: the mail client's fixed pair, any other client's copied list without the
    password grant and without repeats."""
    if key == 'office-mail':
        return list(MAIL_GRANT_TYPES)
    return [grant for grant in dict.fromkeys(copied or []) if grant != 'password']


def test_signout_flow(prefix, erp_url):
    """P133 (owner, 1 December 2026, "on the landing page"): the two steps of production's application logout flow
    (`cloud-app-logout`): end the sign-in session, then go to the ERP's /signed-out page. Without the second step the
    browser stayed on the sign-in service's login page, and signing in there opened its own app list."""
    from authentik.flows.models import Flow, FlowStageBinding
    from authentik.stages.redirect.models import RedirectMode, RedirectStage
    from authentik.stages.user_logout.models import UserLogoutStage
    if not re.fullmatch(r'test-[a-z0-9-]*',prefix):
        raise ValueError('Only a test-prefixed sign-out flow is allowed')
    target=erp_url.rstrip('/')+'/signed-out'
    if not re.fullmatch(r'https://[a-z0-9.-]+/signed-out',target):
        raise ValueError('Invalid ERP address for the sign-out flow')
    flow,_=Flow.objects.update_or_create(slug=prefix+'app-logout',defaults={
        'name':'Test application logout','title':'Signing out','designation':'invalidation',
        'authentication':'none','denied_action':'message_continue','layout':'stacked','policy_engine_mode':'any'})
    end,_=UserLogoutStage.objects.get_or_create(name=prefix+'app-logout-end')
    back,_=RedirectStage.objects.update_or_create(name=prefix+'app-logout-return',defaults={
        'mode':RedirectMode.STATIC,'target_static':target,'target_flow':None,'keep_context':False})
    for order,stage in ((0,end),(10,back)):
        FlowStageBinding.objects.update_or_create(target=flow,order=order,defaults={
            'stage':stage,'evaluate_on_plan':False,'re_evaluate_policies':True,'policy_engine_mode':'any',
            'invalid_response_action':'retry'})
    return flow


def use_test_signout_flow(prefix, erp_url):
    """Point every test-prefixed application's provider at the test sign-out flow; returns their slugs."""
    flow=test_signout_flow(prefix, erp_url)
    done=[]
    for app in Application.objects.filter(slug__startswith=prefix).exclude(provider=None):
        provider=Provider.objects.get(pk=app.provider_id)
        if provider.invalidation_flow_id!=flow.pk:
            provider.invalidation_flow=flow
            provider.save(update_fields=['invalidation_flow'])
        done.append(app.slug)
    return done


def configure(profile_path, output_path):
    profile=json.loads(Path(profile_path).read_text())
    prefix=profile.get('prefix','test-')
    if not re.fullmatch(r'test-[a-z0-9-]*',prefix):
        raise ValueError('Only a test-prefixed application namespace is allowed')
    group=Group.objects.get(name=profile['approved_group'])
    results={}
    approval_name=prefix+'approved-user'
    # P49: the claim name the ERP requires (portal/sso.py APPROVED_CLAIM, or the site's cloud_approved_claim)
    claim=profile.get('approved_claim','cloud_approved')
    if not re.fullmatch(r'[a-z][a-z0-9_]*',claim):raise ValueError('Invalid approved_claim')
    with transaction.atomic():
        approval,_=ScopeMapping.objects.update_or_create(name=approval_name,defaults={
            'scope_name':'profile','description':'Approved test workspace identity',
            'expression':'return {'+repr(claim)+': bool(request.user.is_active and request.user.ak_groups.filter(pk='+repr(str(group.pk))+').exists())}'})
        for key,settings in profile['applications'].items():
            callbacks = list(settings.get('callbacks', []))
            if key == 'office-mail':
                # Native webmail includes the selected locale in its callback.
                # Register exact routes for explicitly supported locales only.
                locales = settings.get('locales', ['en'])
                for locale in locales:
                    if not re.fullmatch(r'[a-z]{2}(?:-[A-Z]{2})?', locale):
                        raise ValueError('Invalid Mail locale')
                    callback = settings['url'].rstrip('/')+'/'+locale+'/auth/callback'
                    if callback not in callbacks: callbacks.append(callback)
                # P148: the phone app signs in to mail through this same client (one issuer for the mail server) and
                # comes back through the verified https App Link on the ERP's own host, where assetlinks.json is
                # served (P134). Only that one fixed path is accepted.
                if settings.get('app_return_host'):
                    app_return = settings['app_return_host'].rstrip('/')+MAIL_APP_RETURN_PATH
                    if not re.fullmatch(r'https://[a-z0-9.-]+'+re.escape(MAIL_APP_RETURN_PATH), app_return):
                        raise ValueError('Invalid app return host for Mail')
                    if app_return not in callbacks: callbacks.append(app_return)
            original=Application.objects.get(slug=settings['template_slug'])
            source=Provider.objects.get_subclass(pk=original.provider_id)
            slug=prefix+key
            app=Application.objects.filter(slug=slug).first()
            attrs=get_attrs(source)
            attrs['name']=prefix+settings['name']
            if 'redirect_uris' in attrs:
                attrs.update({'client_id':prefix+key,'client_secret':'' if attrs.get('client_type')=='public' else secrets.token_urlsafe(48),
                    'redirect_uris':[{'matching_mode':'strict','url':url} for url in callbacks],
                    'access_token_validity':'minutes=5','refresh_token_validity':'days=30',
                    'grant_types':grant_types(key,attrs.get('grant_types')),
                    'logout_uri':settings.get('backchannel_url','')})
                if key=='office-mail':
                    # ML-2: a public client (no secret on the phone; PKCE S256 required at the proxy, AUTHENTIK-15),
                    # so its token and revocation endpoints take the client ID alone; lifetimes from the settings.
                    attrs.update(mail_token_lifetimes(settings))
                    attrs['client_type']='public'
                if settings.get('backchannel_url'):
                    attrs['logout_method']='backchannel'
            else:
                attrs.update({'external_host':settings['url'],'internal_host':settings['internal_host']})
            if app and app.provider_id==original.provider_id:
                raise RuntimeError('Refusing to edit a production provider through a test application')
            provider=Provider.objects.get_subclass(pk=app.provider_id) if app and app.provider_id else None
            if provider and 'client_secret' in attrs:
                # Re-running deployment must not silently rotate a live test
                # credential out from underneath its application.
                attrs['client_secret']=provider.client_secret
            # Native serializers validate callback formats and flow/key references.
            serializer=source.serializer(instance=provider,data=attrs)
            serializer.is_valid(raise_exception=True)
            provider=serializer.save()
            if key=='erpnext':
                provider.property_mappings.add(approval)
            if key=='office-mail':
                # ML-2: the app's refresh token needs the offline_access scope, whatever production's copy lists.
                provider.property_mappings.add(ScopeMapping.objects.get(
                    managed='goauthentik.io/providers/oauth2/scope-offline_access'))
            app,_=Application.objects.update_or_create(slug=slug,defaults={
                'name':settings['name'],'provider':provider,'meta_launch_url':settings['url'],
                'meta_hide':True,'open_in_new_tab':False,'group':''})
            PolicyBinding.objects.update_or_create(target=app,order=0,defaults={
                'group':group,'policy':None,'user':None,'enabled':True,'negate':False,'failure_result':False})
            # P69: an application may also admit extra groups (the mail archive reader, `also_groups`).
            # With several group bindings any one group is enough ("any"); with one the mode stays "all".
            # A rerun keeps a group binding added earlier, so it never locks everyone out.
            for name in settings.get('also_groups',[]):
                extra=Group.objects.get(name=name)
                if not PolicyBinding.objects.filter(target=app,group=extra).exists():
                    last=PolicyBinding.objects.filter(target=app).order_by('-order').first()
                    PolicyBinding.objects.create(target=app,group=extra,order=last.order+10,
                        enabled=True,negate=False,failure_result=False)
            bindings=PolicyBinding.objects.filter(target=app)
            plain=bindings.filter(group__isnull=False,policy__isnull=True,user__isnull=True,negate=False,enabled=True)
            several=plain.count()>1
            if several and plain.count()!=bindings.count():
                raise RuntimeError('Several groups on '+slug+' need plain group bindings only')
            app.policy_engine_mode='any' if several else 'all'
            app.save(update_fields=['policy_engine_mode'])
            if key=='erp-gateway':
                embedded=Outpost.objects.get(managed='goauthentik.io/outposts/embedded')
                conflicts=ProxyProvider.objects.filter(pk__in=embedded.providers.values('pk'),
                    external_host=settings['url']).exclude(pk=provider.pk)
                if conflicts.exists():
                    from urllib.parse import urlsplit
                    host=urlsplit(settings['url']).hostname or ''
                    if not profile.get('replace_retired_test_gateways') or not host.startswith('test.'):
                        raise RuntimeError('An existing gateway already claims the test hostname')
                    for retired in list(conflicts):
                        embedded.providers.remove(retired)
                        Application.objects.filter(provider=retired).update(meta_hide=True)
                embedded.providers.add(provider)
            issuer=profile['sso_url'].rstrip('/')+'/'
            if getattr(provider,'issuer_mode',None)!='global':
                issuer+='application/o/'+slug+'/'
            results[key]={'slug':slug,'client_id':getattr(provider,'client_id',None),
                'client_secret':getattr(provider,'client_secret',None),'issuer':issuer,
                'application_url':settings['url']}
    if 'erpnext' in profile['applications']:
        use_test_signout_flow(prefix, profile['applications']['erpnext']['url'])
    path=Path(output_path)
    path.write_text(json.dumps(results,indent=2)+'\n')
    path.chmod(0o600)
    return {'configured':list(results),'production_providers_modified':False}
