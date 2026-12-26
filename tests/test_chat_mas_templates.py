"""Our copy of the chat sign-in service's page templates (P73, P18; register CHAT-10), read as files.

MAS 1.30 asks for consent at every sign-in and has no setting to skip it, so the stack mounts MAS's own templates
with one change: the consent page continues by itself for our two clients. These checks make an upgrade loud: the
copy must be MAS's own, byte for byte, except that page, and the change must be exactly ours.
"""
import hashlib
import importlib.util
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COPY = ROOT / 'integrations/chat/mas-templates'
BASE = json.loads((ROOT / 'integrations/chat/mas-templates-base.json').read_text(encoding='utf-8'))
STACK = json.loads((ROOT / 'deployment/stacks/chat.compose.json').read_text(encoding='utf-8'))
spec = importlib.util.spec_from_file_location('chat_configure', ROOT / 'integrations/chat/configure.py')
configure = importlib.util.module_from_spec(spec)
spec.loader.exec_module(configure)
SETTINGS = {name: 'placeholder' for name in configure.REQUIRED}
SETTINGS.update({
    'CHAT_SERVER_NAME': 'chat.example.net', 'CHAT_PUBLIC_URL': 'https://chat.example.net/',
    'CHAT_AUTH_URL': 'https://chat-auth.example.net/', 'UPSTREAM_ID': '01KBCHATSS0PR0V1DERAAAAAAA',
    'UPSTREAM_ISSUER': 'https://sso.example.net/application/o/chat/', 'BRIDGE_HS_TOKEN': 'other',
    'NETWORK_SUBNET': '172.30.250.0/24', 'ALERTS_APP_ID': 'com.example.app', 'FEDERATION': 'off',
    'CHAT_WEB_URL': 'https://chat-web.example.net/', 'APP_REDIRECT': 'https://erp.example.net/chat-signed-in',
    'CALLS': 'off', 'CALL_URL': 'https://chat-call.example.net/', 'CALL_TURN_HOST': 'chat-turn.example.net',
    'CALL_SECRET': 'placeholder-' + 'x' * 32, 'CALL_INTERFACES': 'eth0', 'CALL_SIGNAL_ADDRESS': '172.17.0.1',
})


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Templates(unittest.TestCase):
    def test_a_new_mas_image_needs_the_templates_taken_again(self):
        self.assertEqual(STACK['services']['mas']['image'], BASE['image'],
                         'the MAS image changed: copy its templates again, change pages/consent.html again (CHAT-10), '
                         'then update integrations/chat/mas-templates-base.json')

    def test_the_copy_is_mas_s_own_except_the_consent_page(self):
        files = sorted(p.relative_to(COPY).as_posix() for p in COPY.rglob('*') if p.is_file())
        self.assertEqual(files, sorted(BASE['upstream_sha256']), 'the same files as the image, no more, no fewer')
        for name, sha in BASE['upstream_sha256'].items():
            if name not in BASE['changed']:
                self.assertEqual(digest(COPY / name), sha, name + ' differs from MAS\'s own')
        self.assertEqual(BASE['changed'], ['pages/consent.html'])

    def test_the_consent_page_continues_by_itself_only_for_our_two_clients(self):
        page = (COPY / 'pages/consent.html').read_text(encoding='utf-8')
        self.assertNotEqual(digest(COPY / 'pages/consent.html'), BASE['upstream_sha256']['pages/consent.html'])
        self.assertIn('<form method="POST" class="cpd-form-root" id="cloud-continue">', page)
        self.assertIn('{%% if client.client_id in ["%s", "%s"] %%}' % (configure.DESK_CLIENT_ID, configure.APP_CLIENT_ID),
                      page)
        self.assertIn('<script>document.getElementById("cloud-continue").submit();</script>', page)
        self.assertEqual(page.count('<script'), 1, 'one script, and only inside the condition')
        start = page.index('{% if client.client_id in')
        self.assertLess(start, page.index('<script'))
        self.assertLess(page.index('<script'), page.index('{% endif %}', page.index('<script')))
        # everything else on the page is MAS's: a person signing in to any other client still chooses
        for kept in ('mas.consent.use_another_account', 'action.cancel', 'name="csrf"'):
            self.assertIn(kept, page)

    def test_the_app_reads_the_pinned_consent_form(self):
        # P392: the phone app answers this page itself (core AuthFlow.consentCsrf). Its test's sample page carries the
        # template's own lines, so a changed template fails here before it stops the phones' chat sign-in.
        page = (COPY / 'pages/consent.html').read_text(encoding='utf-8')
        sample = (ROOT / 'mobile-native/core/src/test/resources/consent-page.html').read_text(encoding='utf-8')
        opening = '<form method="POST" class="cpd-form-root" id="cloud-continue">'
        field = '<input type="hidden" name="csrf" value="%s" />'
        value = 'Zm9ybS12YWx1ZS1vZi10aGUtY29uc2VudC1wYWdlLTE'

        def block(text):
            self.assertEqual(text.count(opening), 1)
            return ' '.join(text.split(opening)[1].split('</form>')[0].split())

        self.assertEqual(block(page), field % '{{ csrf_token }}' + ' {{ button.button(text=_("action.continue")) }}')
        self.assertRegex(block(sample), '^' + re.escape(field % value) + r' <button name="" value="" type="submit" [^<>]*>Continue</button>$')
        # The button of the template's macro adds no field and no address of its own.
        button = (COPY / 'components/button.html').read_text(encoding='utf-8').split('{% macro button(')[1].split('{% endmacro %}')[0]
        for never in ('<input', 'formaction', 'action='):
            self.assertNotIn(never, button)
        # Whose consent it is: the person's chat name and, in the cancel link, the attempt's own state.
        name = '<div class="text-secondary cpd-text-body-md-regular">%s</div>'
        self.assertIn(name % '{{ matrix_user.mxid }}', page)
        self.assertIn(name % '@name:chat.example.invalid', sample)
        self.assertIn('params=dict(error="access_denied", state=grant.state)', page)
        self.assertIn('href="{{ add_params_to_url(uri, mode, params) }}"', (COPY / 'components/back_to_client.html').read_text(encoding='utf-8'))
        self.assertIn('?error=access_denied&amp;state=', sample)

    def test_mas_reads_the_copy_and_the_first_sign_in_asks_nothing(self):
        mas = configure.mas(configure.settings(SETTINGS))
        self.assertEqual(mas['templates'], {'path': '/cloud-templates/'})
        self.assertIn('${RUNTIME_ROOT:?Set RUNTIME_ROOT}/mounts/chat_mas_0:/cloud-templates:ro',
                      STACK['services']['mas']['volumes'])
        self.assertIs(mas['upstream_oauth2']['providers'][0]['claims_imports']['skip_confirmation'], True)
        mounts = json.loads((ROOT / 'deployment/stacks/mounts.json').read_text(encoding='utf-8'))
        self.assertIn({'stack': 'chat', 'service': 'mas', 'path': 'chat_mas_0', 'target': '/cloud-templates',
                       'source_kind': 'directory'}, mounts)


if __name__ == '__main__':
    unittest.main()
