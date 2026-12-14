"""The company's Universal Client enrolment on the admin's "Thin clients waiting" page (P235 with P234; owner,
14 December 2026). The ERP's rules give the same code as the thin client's own tcenrol for the same keyring; the code
comes from the site config, never from the server; the published enrolment is compared with it; the page shows server
and code to the admin. Written with AI assistance (Claude)."""
import base64
import importlib
import io
import json
import os
import sys
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'integrations/thinclient/rootfs/usr/local/lib/thinclient'))
import tcenrol  # noqa: E402
from erpnext_drive_integrations.private_network import thinclient_enrolment as enrol  # noqa: E402

KEYRING = b'a made-up public keyring, long enough to pass the size check'


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class Opener:
    def __init__(self, body=None, error=None):
        self.body, self.error, self.urls = body, error, []

    def open(self, url, timeout=None):
        self.urls.append((url, timeout))
        if self.error:
            raise self.error
        return Answer(self.body)


def bundle(keyring):
    return json.dumps({'format': 1, 'settings_url': 'https://vpn.example.com/thinclient/settings/settings.json',
                       'settings_keyring_b64': base64.b64encode(keyring).decode()}).encode()


class Rules(unittest.TestCase):
    def test_the_same_code_as_the_thin_client_for_the_same_keyring(self):
        for n in range(40):
            keyring = os.urandom(32 + n * 7)
            code = tcenrol.code_for(keyring)
            self.assertEqual(enrol.group(enrol.fingerprint(keyring) + enrol._check_char(enrol.fingerprint(keyring))),
                             code)
            got = enrol.config({'server': 'vpn.example.com', 'code': code.replace('-', ' ').lower()})
            self.assertEqual(got['code'], code)
            self.assertEqual(got['qr'], tcenrol.qr_text('vpn.example.com', code), 'the sheet\'s QR text')

    def test_a_code_with_a_typing_mistake_or_the_wrong_length_is_refused(self):
        code = tcenrol.code_for(KEYRING)
        typo = ('1' if code[0] != '1' else '2') + code[1:]
        for bad in (typo, code[:-1], '', None, 12):
            with self.assertRaises(enrol.ConfigError):
                enrol.config({'server': 'vpn.example.com', 'code': bad})

    def test_the_server_is_a_plain_address(self):
        code = tcenrol.code_for(KEYRING)
        self.assertEqual(enrol.config({'server': 'https://VPN.example.com/', 'code': code})['server'], 'vpn.example.com')
        self.assertEqual(enrol.config({'server': 'vpn.example.com:8443', 'code': code})['server'],
                         'vpn.example.com:8443')
        for bad in ('http://vpn.example.com', 'vpn.example.com/x', 'https://u@vpn.example.com', 'vpn example', ''):
            with self.assertRaises(enrol.ConfigError, msg=bad):
                enrol.config({'server': bad, 'code': code})

    def test_absent_or_switched_off_shows_nothing(self):
        self.assertIsNone(enrol.config(None))
        self.assertIsNone(enrol.config({'enabled': False, 'server': 'x', 'code': 'y'}))
        with self.assertRaises(enrol.ConfigError):
            enrol.config(['vpn.example.com'])

    def test_the_published_enrolment_is_compared_with_the_configured_code(self):
        settings = enrol.config({'server': 'vpn.example.com', 'code': tcenrol.code_for(KEYRING)})
        opener = Opener(bundle(KEYRING))
        self.assertEqual(enrol.published(settings, opener), 'matches')
        self.assertEqual(opener.urls, [('https://vpn.example.com/thinclient/settings/enrol.json', enrol.TIMEOUT)])
        self.assertEqual(enrol.published(settings, Opener(bundle(KEYRING + b'.'))), 'differs',
                         'another key (a stale config, or a changed bundle)')
        self.assertEqual(enrol.published(settings, Opener(b'<!doctype html><title>Sign in</title>')), 'unreadable')
        redirect = urllib.error.HTTPError('https://vpn.example.com/', 302, 'Found', {}, None)
        self.assertEqual(enrol.published(settings, Opener(error=redirect)), 'unreadable')
        self.assertEqual(enrol.published(settings, Opener(error=OSError('down'))), 'unreadable')
        self.assertEqual(enrol.published(settings, Opener(b'{' + b' ' * enrol.BUNDLE_MAX + b'}')), 'unreadable')
        self.assertEqual(set(enrol.PUBLISHED), {'matches', 'differs', 'unreadable'})


class Page(unittest.TestCase):
    """www/thinclient_approvals.get_context with a fake Frappe and the real rules."""

    def load(self, conf, admin=True):
        frappe = types.ModuleType('frappe')
        frappe.conf = dict(conf)
        frappe.session = types.SimpleNamespace(user='admin@example.com')
        frappe.local = types.SimpleNamespace(flags=types.SimpleNamespace())
        frappe.sessions = types.SimpleNamespace(get_csrf_token=lambda: 'token')

        class Refused(Exception):
            pass
        frappe.PermissionError = frappe.Redirect = Refused
        waiting = types.ModuleType('erpnext_drive_integrations.private_network.waiting')
        waiting.is_admin = lambda: admin
        settings = types.ModuleType('erpnext_drive_integrations.custom_hr.app_settings')
        settings.value = lambda key: 30
        import erpnext_drive_integrations.custom_hr as custom_hr
        import erpnext_drive_integrations.private_network as package
        fakes = {'frappe': frappe, 'erpnext_drive_integrations.private_network.waiting': waiting,
                 'erpnext_drive_integrations.custom_hr.app_settings': settings}
        patches = [mock.patch.dict(sys.modules, fakes), mock.patch.object(package, 'waiting', waiting, create=True),
                   mock.patch.object(custom_hr, 'app_settings', settings, create=True)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        sys.modules.pop('erpnext_drive_integrations.www.thinclient_approvals', None)
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.www.thinclient_approvals', None)
        return importlib.import_module('erpnext_drive_integrations.www.thinclient_approvals'), Refused

    def test_the_admin_sees_the_server_and_the_code(self):
        code = tcenrol.code_for(KEYRING)
        page, _ = self.load({'cloud_thinclient_enrolment': {'server': 'vpn.example.com', 'code': code}})
        with mock.patch.object(enrol, 'published', return_value='matches') as published:
            context = page.get_context(types.SimpleNamespace())
        self.assertEqual((context.enrolment['server'], context.enrolment['code']), ('vpn.example.com', code))
        self.assertEqual(context.published, ('matches', enrol.PUBLISHED['matches']))
        self.assertEqual(context.enrolment_error, '')
        published.assert_called_once()

    def test_a_site_without_the_block_shows_no_enrolment_and_fetches_nothing(self):
        page, _ = self.load({})
        with mock.patch.object(enrol, 'published', side_effect=AssertionError('no fetch')):
            context = page.get_context(types.SimpleNamespace())
        self.assertEqual((context.enrolment, context.enrolment_error, context.published), (None, '', None))

    def test_a_wrong_block_is_named_not_shown(self):
        page, _ = self.load({'cloud_thinclient_enrolment': {'server': 'vpn.example.com', 'code': 'ABCD'}})
        context = page.get_context(types.SimpleNamespace())
        self.assertIsNone(context.enrolment)
        self.assertIn('not an enrolment code', context.enrolment_error)

    def test_only_the_admin_opens_the_page(self):
        page, refused = self.load({'cloud_thinclient_enrolment': {'server': 'vpn.example.com',
                                                                   'code': tcenrol.code_for(KEYRING)}}, admin=False)
        with self.assertRaises(refused):
            page.get_context(types.SimpleNamespace())

    def test_the_template_shows_both_and_the_published_check(self):
        html = (ROOT / 'erpnext_drive_integrations/www/thinclient-approvals.html').read_text(encoding='utf-8')
        for part in ('{{ enrolment.server|e }}', '{{ enrolment.code|e }}', '{{ published[1]|e }}',
                     '{{ enrolment_error|e }}'):
            self.assertIn(part, html)

    def test_the_menu_entry_appears_with_the_enrolment_alone(self):
        code = (ROOT / 'erpnext_drive_integrations/private_network/desk.py').read_text(encoding='utf-8')
        self.assertIn("frappe.conf.get('cloud_thinclient_approval') or frappe.conf.get('cloud_thinclient_enrolment')",
                      code)


if __name__ == '__main__':
    unittest.main()
