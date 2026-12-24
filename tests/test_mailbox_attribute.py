"""Who has which mailbox: one list, the person's `office_mailbox` in the sign-in service (P294; owner, 18 December
2026, option B).

The ERP reads the same attribute the sign-in service's Office Mail mapping reads, through the sign-in service's API
with the ERP's existing issuing account (`cloud_signup_authentik`). The rules run for real, with the real API client;
only Frappe, the HTTP call and the mail alerts module are faked. The live part (the test site) is the test site's.
"""
import json
import sys
import types
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from erpnext_drive_integrations.custom_hr import mail_reach  # noqa: E402
from erpnext_drive_integrations.phone_app import signup_authentik  # noqa: E402

SIGNIN = {'url': 'https://sso.example.com', 'token': 't' * 40, 'erp_mobile_aaguid': 'x'}
TOKEN = SIGNIN['token']
PEOPLE = [
    {'pk': 1, 'username': 'pm@example.com', 'email': 'pm@example.com', 'attributes': {'office_mailbox': 'Site-Office'}},
    {'pk': 2, 'username': 'eng@example.com', 'email': 'eng@example.com', 'attributes': {}},
    {'pk': 3, 'username': 'boss', 'email': 'Boss@example.com', 'attributes': {'office_mailbox': 'boss@example.com'}},
    {'pk': 4, 'username': 'hr@example.com', 'email': 'hr@example.com', 'attributes': {'office_mailbox': ''}},
    {'pk': 5, 'username': 'odd@example.com', 'email': 'odd@example.com', 'attributes': {'office_mailbox': ['a']}},
]
ACCOUNTS = [
    {'id': 'a', 'name': 'site-office', 'emailAddress': 'site-office@example.com', 'memberGroupIds': {'g': True}},
    {'id': 'g', 'name': 'accounts', 'emailAddress': 'accounts@example.com'},
    {'id': 'e', 'name': 'eng', 'emailAddress': 'eng@example.com'},
]
READER = {'jmap_url': 'https://mail.example.com/jmap/session', 'account_reader_file': '/run/reader'}


class Cache:
    def __init__(self):
        self.values = {}

    def get_value(self, key):
        return self.values.get(key)

    def set_value(self, key, value, expires_in_sec=None):
        self.values[key] = value


class SigninService:
    """The sign-in service's user list, as `GET /api/v3/core/users/?username=` or `?email=` answers it."""

    def __init__(self, people=PEOPLE, down=False):
        self.people, self.down, self.calls = people, down, []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append((method, url))
        assert headers['Authorization'] == 'Bearer ' + TOKEN
        if self.down:
            raise signup_authentik.SigninServiceError('The sign-in service could not be reached.')
        parts = urllib.parse.urlsplit(url)
        assert parts.path == '/api/v3/core/users/' and method == 'GET'
        query = dict(urllib.parse.parse_qsl(parts.query))
        if 'username' in query:
            rows = [p for p in self.people if p['username'] == query['username']]
        else:
            rows = [p for p in self.people if p['email'] == query['email']]  # exact, as authentik filters
        return 200, json.dumps({'results': rows, 'pagination': {'next': 0}}).encode()


def fakes(conf, accounts=None, kept=None):
    frappe = types.ModuleType('frappe')
    frappe.cache = Cache()
    frappe.conf = conf
    frappe.errors = []
    frappe.log_error = lambda title=None, **_: frappe.errors.append(title)
    frappe.db = types.SimpleNamespace(get_value=lambda doctype, filters, field: (kept or {}).get(filters['parent']))
    mail = types.ModuleType('erpnext_drive_integrations.notifications.mail')
    mail.calls = 0

    def _accounts():
        mail.calls += 1
        return accounts or []
    mail._config = lambda: READER if accounts is not None else {}
    mail._accounts = _accounts
    package = types.ModuleType('erpnext_drive_integrations.notifications')
    package.mail = mail
    modules = {'frappe': frappe, 'erpnext_drive_integrations.notifications': package,
               'erpnext_drive_integrations.notifications.mail': mail}
    for name in ('erpnext_drive_integrations.custom_hr.signin_service',
                 'erpnext_drive_integrations.portal.signin_name'):
        sys.modules.pop(name, None)  # imported again with the fake Frappe
        parent, _, child = name.rpartition('.')
        if parent in sys.modules and hasattr(sys.modules[parent], child):
            delattr(sys.modules[parent], child)
    return frappe, mail, modules


class Attribute(unittest.TestCase):
    def reach(self, user, conf=None, service=None, accounts=None, kept=None, times=1):
        frappe, mail, modules = fakes({'cloud_signup_authentik': SIGNIN} if conf is None else conf, accounts, kept)
        service = service or SigninService()
        with mock.patch.dict(sys.modules, modules), mock.patch.object(signup_authentik, '_requests', service):
            answers = [mail_reach.reach(user) for _ in range(times)]
            boxes = mail_reach.mailboxes_for(user)
        return answers, boxes, service, frappe, mail

    def test_a_person_with_the_attribute_reaches_that_mailbox(self):
        answers, boxes, _, _, _ = self.reach('pm@example.com')
        self.assertEqual(answers, [['site-office']])  # no account list on this site: the value itself
        self.assertEqual(boxes, ['site-office'])

    def test_with_the_mail_servers_list_the_login_reaches_its_account_and_groups(self):
        answers, _, _, _, _ = self.reach('pm@example.com', accounts=ACCOUNTS)
        self.assertEqual(answers, [['site-office@example.com', 'accounts@example.com']])

    def test_a_person_without_the_attribute_has_no_mailbox_even_when_the_mail_server_has_their_address(self):
        # The sign-in service would refuse them at webmail, so the ERP says "no mailbox" too: one list.
        answers, boxes, _, _, mail = self.reach('eng@example.com', accounts=ACCOUNTS)
        self.assertEqual(answers, [[]])
        self.assertEqual(boxes, [])
        self.assertEqual(mail.calls, 0)

    def test_an_empty_value_is_no_mailbox(self):
        self.assertEqual(self.reach('hr@example.com')[0], [[]])

    def test_a_value_that_is_not_text_is_not_known(self):
        self.assertEqual(self.reach('odd@example.com')[0], [None])

    def test_a_person_whose_username_is_not_their_address_is_found_by_the_kept_username_or_the_address(self):
        answers, _, service, _, _ = self.reach('boss@example.com', kept={'boss@example.com': 'boss'})
        self.assertEqual(answers, [['boss@example.com']])
        self.assertEqual(len(service.calls), 1)
        answers, _, service, _, _ = self.reach('Boss@example.com')
        self.assertEqual(answers, [['boss@example.com']])
        self.assertIn('email=Boss%40example.com', service.calls[-1][1])

    def test_the_answer_is_kept_for_a_while(self):
        answers, _, service, frappe, _ = self.reach('pm@example.com', times=3)
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(frappe.cache.values[mail_reach.CACHE_ATTRIBUTE + 'pm@example.com'], 'site-office')

    def test_a_person_the_sign_in_service_does_not_know_falls_back_to_the_mail_server(self):
        answers, _, service, frappe, _ = self.reach('eng2@example.com', accounts=ACCOUNTS, times=2,
                                                    conf={'cloud_signup_authentik': SIGNIN,
                                                          'cloud_mail_logins': {'eng2@example.com': 'eng'}})
        self.assertEqual(answers, [['eng@example.com']] * 2)
        self.assertEqual(frappe.cache.values[mail_reach.CACHE_ATTRIBUTE + 'eng2@example.com'], mail_reach.UNKNOWN)
        self.assertEqual(len(service.calls), 2)  # username, then address; then kept as "unknown"

    def test_a_sign_in_service_that_does_not_answer_falls_back_and_is_asked_again_in_a_minute(self):
        answers, boxes, service, frappe, _ = self.reach('pm@example.com', service=SigninService(down=True), times=2)
        self.assertEqual(answers, [None, None])  # no account list here either: not known, webmail as before
        self.assertEqual(boxes, [])
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(len(frappe.errors), 1)
        self.assertNotIn(TOKEN, ' '.join(frappe.errors))
        self.assertEqual(frappe.cache.values[mail_reach.CACHE_ATTRIBUTE + 'pm@example.com'], mail_reach.FAILED)

    def test_without_the_sign_in_service_account_the_older_sources_decide(self):
        answers, _, service, _, _ = self.reach('eng@example.com', conf={}, accounts=ACCOUNTS)
        self.assertEqual(answers, [['eng@example.com']])
        self.assertEqual(service.calls, [])
        answers, _, service, _, _ = self.reach('eng@example.com', conf={'cloud_signup_authentik': {'url': 'http://x'}})
        self.assertEqual(answers, [None])  # a wrong account: not set up, nothing asked
        self.assertEqual(service.calls, [])


class Rules(unittest.TestCase):
    def test_the_attribute(self):
        self.assertEqual(mail_reach.from_attribute({'attributes': {'office_mailbox': ' A@Example.com '}}),
                         'a@example.com')
        self.assertEqual(mail_reach.from_attribute({'attributes': {}}), '')
        self.assertEqual(mail_reach.from_attribute({}), '')
        self.assertIsNone(mail_reach.from_attribute(None))

    def test_a_login_and_the_mail_servers_list(self):
        self.assertEqual(mail_reach.boxes_for_login('', ACCOUNTS), [])
        self.assertEqual(mail_reach.boxes_for_login('archive', ACCOUNTS), ['archive'])  # not on the list: the value
        self.assertEqual(mail_reach.boxes_for_login('site-office', None), ['site-office'])

    def test_the_mapping_template_reads_the_same_attribute(self):
        mappings = json.loads((ROOT / 'deployment' / 'scope-mappings.example.json').read_text(encoding='utf-8'))
        text = json.dumps(mappings)
        self.assertIn('request.user.attributes.get(\\"office_mailbox\\")', text)
        self.assertIn('No office mailbox assigned to this identity', text)

    def test_the_sop_says_where_a_mailbox_is_given(self):
        sop = (ROOT / 'docs' / 'sop' / 'mailboxes-and-membership.md').read_text(encoding='utf-8')
        self.assertIn('office_mailbox', sop)


if __name__ == '__main__':
    unittest.main()
