"""The Desk's Mail for a person without a mailbox (P294; owner, 18 December 2026).

Agreed text, exactly: "You don't have a mailbox yet. Ask your administrator." Only a definite "no mailbox" from the ERP
(custom_hr/mail_reach.reach, the same answer the phone app gets as `has_mailbox`) changes Mail; when it is not known
the Desk opens webmail as before. The rules run for real; only Frappe and the mail alerts module are faked. The live
part (the Desk on the test site) is the test site's.
"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from erpnext_drive_integrations.custom_hr import mail_reach  # noqa: E402
from erpnext_drive_integrations.portal import no_mailbox  # noqa: E402

WWW = ROOT / 'erpnext_drive_integrations' / 'www'
AGREED = "You don't have a mailbox yet. Ask your administrator."
MAIL = {'id': 'mail', 'name': 'Mail', 'url': 'https://mail.example.com/mail/folder/inbox', 'logo': 'm.svg'}
DRIVE = {'id': 'drive', 'name': 'Drive', 'url': 'https://drive.example.com/', 'logo': 'd.svg'}
ACCOUNTS = [
    {'id': 'a', 'name': 'site-office', 'emailAddress': 'site-office@example.com', 'memberGroupIds': {'g': True}},
    {'id': 'g', 'name': 'accounts', 'emailAddress': 'accounts@example.com'},
]


class Cache:
    def __init__(self):
        self.values = {}

    def get_value(self, key):
        return self.values.get(key)

    def set_value(self, key, value, expires_in_sec=None):
        self.values[key] = value


def fakes(config, accounts=None, fail=False, logins=None):
    frappe = types.ModuleType('frappe')
    frappe.cache = Cache()
    frappe.conf = {'cloud_mail_logins': logins or {}}
    frappe.errors = []
    frappe.log_error = lambda title=None, **_: frappe.errors.append(title)
    mail = types.ModuleType('erpnext_drive_integrations.notifications.mail')
    mail.calls = 0

    def _accounts():
        mail.calls += 1
        if fail:
            raise OSError('the mail server did not answer')
        return accounts or []
    mail._config = lambda: config
    mail._accounts = _accounts
    package = types.ModuleType('erpnext_drive_integrations.notifications')
    package.mail = mail
    modules = {'frappe': frappe, 'erpnext_drive_integrations.notifications': package,
               'erpnext_drive_integrations.notifications.mail': mail}
    return frappe, mail, modules


READER = {'jmap_url': 'https://mail.example.com/jmap/session', 'account_reader_file': '/run/reader'}


class Reach(unittest.TestCase):
    def reach(self, user, **kw):
        frappe, mail, modules = fakes(kw.pop('config', READER), **kw)
        with mock.patch.dict(sys.modules, modules):
            first = mail_reach.reach(user)
            second = mail_reach.reach(user)
            boxes = mail_reach.mailboxes_for(user)
        return first, second, boxes, frappe, mail

    def test_not_configured_is_not_known(self):
        first, _, boxes, _, mail = self.reach('pm@example.com', config={})
        self.assertIsNone(first)
        self.assertEqual(boxes, [])  # the phone's answer stays "no mailbox"
        self.assertEqual(mail.calls, 0)

    def test_a_mail_server_that_does_not_answer_is_not_known_and_is_not_asked_again_for_a_minute(self):
        first, second, boxes, frappe, mail = self.reach('pm@example.com', fail=True)
        self.assertIsNone(first)
        self.assertIsNone(second)
        self.assertEqual(boxes, [])
        self.assertEqual(mail.calls, 1)
        self.assertEqual(len(frappe.errors), 1)
        self.assertEqual(frappe.cache.values[mail_reach.CACHE_ACCOUNTS], mail_reach.FAILED)

    def test_a_person_whose_login_is_no_account_has_no_mailbox(self):
        first, _, boxes, _, _ = self.reach('eng@example.com', accounts=ACCOUNTS)
        self.assertEqual(first, [])
        self.assertEqual(boxes, [])

    def test_a_person_with_a_login_reaches_its_account_and_groups(self):
        first, _, boxes, _, mail = self.reach('pm@example.com', accounts=ACCOUNTS,
                                              logins={'pm@example.com': 'site-office'})
        self.assertEqual(first, ['site-office@example.com', 'accounts@example.com'])
        self.assertEqual(boxes, first)
        self.assertEqual(mail.calls, 1)  # kept for ten minutes


class DeskEntry(unittest.TestCase):
    def test_the_agreed_text(self):
        self.assertEqual(no_mailbox.TEXT, AGREED)

    def test_no_mailbox_opens_our_page_instead_of_webmail(self):
        out = no_mailbox.apply([DRIVE, MAIL], [])
        self.assertEqual(out[0], DRIVE)
        self.assertEqual(out[1]['url'], '/no_mailbox')
        self.assertTrue(out[1]['no_mailbox'])
        self.assertEqual(MAIL['url'], 'https://mail.example.com/mail/folder/inbox')  # not changed in place

    def test_a_mailbox_or_not_known_keeps_webmail(self):
        self.assertEqual(no_mailbox.apply([MAIL], ['site-office@example.com']), [MAIL])
        self.assertEqual(no_mailbox.apply([MAIL], None), [MAIL])

    def test_only_mail_is_touched(self):
        self.assertEqual(no_mailbox.apply([DRIVE], []), [DRIVE])


class Pages(unittest.TestCase):
    def test_the_desk_asks_after_the_access_rules_and_never_fails_on_it(self):
        page = (WWW / 'place_holder.py').read_text(encoding='utf-8')
        visible = page.index('context.portal_apps = app_access.visible(apps)')
        asked = page.index('mail_reach.reach(frappe.session.user)')
        self.assertLess(visible, asked)
        self.assertIn('no_mailbox.apply(context.portal_apps, boxes)', page)
        self.assertIn('boxes = None', page)  # an error: webmail as before

    def test_the_page_shows_the_text_and_tells_the_desk_it_is_ready(self):
        html = (WWW / 'no_mailbox.html').read_text(encoding='utf-8')
        py = (WWW / 'no_mailbox.py').read_text(encoding='utf-8')
        self.assertIn('{{ message | e }}', html)
        self.assertIn('context.message = TEXT', py)
        self.assertIn("postMessage({source:'cloud-session',type:'ready'},location.origin)", html)
        self.assertNotIn('signedIn', html)  # no unread count for mail
        desk = (WWW / 'place_holder.html').read_text(encoding='utf-8')
        self.assertIn("(!trusted.has(e.origin)&&e.origin!==location.origin)", desk)  # our own origin is heard

    def test_the_guide_has_the_situation_and_the_text(self):
        guide = (ROOT / 'docs' / 'guides' / 'desk-portal.md').read_text(encoding='utf-8')
        self.assertIn(AGREED, guide)


if __name__ == '__main__':
    unittest.main()
