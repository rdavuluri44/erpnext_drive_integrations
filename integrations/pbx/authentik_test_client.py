"""P167: the phone system's sign-in client on the TEST sign-in service (authentik). Run with `ak shell`:

    docker exec -i <test identity server> ak shell < integrations/pbx/authentik_test_client.py

with PBX_REDIRECT_URI and PBX_GROUP set at the top of the input (the caller prepends two assignment lines), or
edit the two names below. It makes (or updates) one confidential OpenID Connect client, `test-pbx`, copied from
the approved test ERP client's flows and signing key, with one exact redirect address (FusionPBX's OpenID Connect
app, its generic "microsoft" plugin), and admits one group. Test-prefixed objects only: nothing else is edited.
The client secret is made here and written to a root-only file in the container (/tmp/test-pbx-client.json) for
the caller to move to the phone system's VM; it is never printed. A rerun keeps the existing secret.
"""
import json
import os
import re
import secrets

from django.db import transaction
from authentik.blueprints.v1.common import get_attrs
from authentik.core.models import Application, Group, Provider
from authentik.policies.models import PolicyBinding

TEMPLATE_SLUG = 'test-erpnext'
SLUG = 'test-pbx'
REDIRECT_URI = globals().get('PBX_REDIRECT_URI', '')
GROUP = globals().get('PBX_GROUP', '')
OUTPUT = '/tmp/test-pbx-client.json'

if not re.fullmatch(r'https://[a-z0-9.:-]+/app/open_id/open_id\.php\?action=open_id_microsoft', REDIRECT_URI):
    raise ValueError('PBX_REDIRECT_URI must be FusionPBX\'s OpenID Connect address for the microsoft plugin')
if not SLUG.startswith('test-'):
    raise ValueError('Only a test-prefixed client is allowed')

with transaction.atomic():
    template = Application.objects.get(slug=TEMPLATE_SLUG)
    source = Provider.objects.get_subclass(pk=template.provider_id)
    app = Application.objects.filter(slug=SLUG).first()
    if app and app.provider_id == template.provider_id:
        raise RuntimeError('Refusing to edit the template provider')
    provider = Provider.objects.get_subclass(pk=app.provider_id) if app and app.provider_id else None
    attrs = get_attrs(source)
    attrs.update({
        'name': SLUG, 'client_type': 'confidential', 'client_id': SLUG,
        'client_secret': provider.client_secret if provider else secrets.token_urlsafe(48),
        'redirect_uris': [{'matching_mode': 'strict', 'url': REDIRECT_URI}],
        'access_token_validity': 'minutes=5', 'refresh_token_validity': 'days=1',
        'logout_uri': '', 'logout_method': 'frontchannel',
    })
    serializer = source.serializer(instance=provider, data=attrs)
    serializer.is_valid(raise_exception=True)
    provider = serializer.save()
    app, _ = Application.objects.update_or_create(slug=SLUG, defaults={
        'name': 'Phone system (test)', 'provider': provider, 'meta_hide': True, 'open_in_new_tab': False, 'group': ''})
    PolicyBinding.objects.update_or_create(target=app, order=0, defaults={
        'group': Group.objects.get(name=GROUP), 'policy': None, 'user': None, 'enabled': True, 'negate': False,
        'failure_result': False})

old = os.umask(0o077)
try:
    with open(OUTPUT, 'w') as handle:
        json.dump({'client_id': provider.client_id, 'client_secret': provider.client_secret,
                   'metadata_path': '/application/o/' + SLUG + '/.well-known/openid-configuration'}, handle)
finally:
    os.umask(old)
print('test client', SLUG, 'ready; group', GROUP, '; secret written to', OUTPUT)
