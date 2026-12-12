"""What the admin gave a person's app beyond their roles' modules (owner, 5 December 2026): `custom_hr.app_grants`
on the small Frappe of `test_phone_signup`, and the source of the two places that feed it.

These checks fail if a designated receiver's app is not told, or is still told after the admin switched it off; if
an invitation to record a site's boundary is not shown, or is still shown after its time, its use or its
cancelling; if another person's grant shows; if the list could stop the app from starting; or if an invitation
could be used by anyone but the person it names.
"""
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_phone_signup as base  # noqa: E402  (the small Frappe; imported as a module, so its tests run once, there)

from erpnext_drive_integrations.custom_hr import app_grants  # noqa: E402

fake = base.fake
RAVI, ASHA = 'ravi@example.com', 'asha@example.com'


class Grants(unittest.TestCase):
    def setUp(self):
        base.reset()
        base.TABLES[app_grants.RECEIVER] = {}
        base.TABLES[app_grants.INVITATION] = {}
        base.TABLES['Field Site'] = {'SITE-1': {'name': 'SITE-1', 'site_name': 'North yard'}}

    def receiver(self, user=RAVI, **more):
        base.TABLES[app_grants.RECEIVER]['r1'] = dict({'name': 'r1', 'user': user, 'enabled': 1,
                                                       'state': 'Waiting for its test message'}, **more)

    def invite(self, name='t1', user=RAVI, status='Issued', hours=2):
        base.TABLES[app_grants.INVITATION][name] = {'name': name, 'site': 'SITE-1', 'issued_to': user, 'status': status,
                                                    'expires_at': base.NOW[0] + timedelta(hours=hours)}

    def test_most_people_are_given_nothing(self):
        self.assertEqual(app_grants.granted(RAVI), [])

    def test_a_designated_receiver_is_told_and_only_while_it_is_on(self):
        self.receiver()
        self.assertEqual(app_grants.granted(RAVI), [{'module': 'number_receiver', 'state': 'testing'}])
        self.assertEqual(app_grants.granted(ASHA), [])
        base.TABLES[app_grants.RECEIVER]['r1']['state'] = 'Confirmed'
        self.assertEqual(app_grants.granted(RAVI), [{'module': 'number_receiver', 'state': 'confirmed'}])
        base.TABLES[app_grants.RECEIVER]['r1']['enabled'] = 0
        self.assertEqual(app_grants.granted(RAVI), [])
        base.TABLES[app_grants.RECEIVER]['r1']['enabled'] = 1
        fake.conf['cloud_features'] = {'phone_app': False}
        try:
            self.assertEqual(app_grants.granted(RAVI), [])
        finally:
            fake.conf.pop('cloud_features')

    def test_an_open_invitation_shows_the_boundary_walk_until_it_is_used_cancelled_or_late(self):
        self.invite()
        self.assertEqual(app_grants.granted(RAVI), [{
            'module': 'site_boundary', 'site': 'SITE-1', 'site_label': 'North yard',
            'expires_at': str(base.NOW[0] + timedelta(hours=2)), 'expires_in_s': 7200}])
        self.assertEqual(app_grants.granted(ASHA), [], 'an invitation names one person')
        for status in ('Used', 'Cancelled', 'Expired'):
            self.invite(status=status)
            self.assertEqual(app_grants.granted(RAVI), [], status)
        self.invite()
        base.NOW[0] += timedelta(hours=2)
        self.assertEqual(app_grants.granted(RAVI), [], 'its time ended')

    def test_both_at_once_and_a_fault_never_stops_the_app(self):
        self.receiver(state='Confirmed')
        self.invite()
        self.assertEqual([g['module'] for g in app_grants.granted(RAVI)], ['number_receiver', 'site_boundary'])
        with mock.patch.object(fake, 'get_all', side_effect=RuntimeError('x')), \
                mock.patch.object(fake, 'log_error', create=True):
            self.assertEqual(app_grants.granted(RAVI), [{'module': 'number_receiver', 'state': 'confirmed'}])


class TheSource(unittest.TestCase):
    HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'

    def test_the_start_up_answer_carries_the_list(self):
        self.assertIn("'granted': app_grants.granted(user)", (self.HR / 'app_start.py').read_text(encoding='utf-8'))

    def test_an_invitation_starts_without_a_token_only_for_the_person_it_names(self):
        import ast
        text = (self.HR / 'site_boundary_service.py').read_text(encoding='utf-8')
        functions = {n.name: ast.get_source_segment(text, n) for n in ast.parse(text).body
                     if isinstance(n, ast.FunctionDef)}
        own = functions['_own_invitation']
        self.assertIn("'issued_to': user, 'status': 'Issued'", own)
        self.assertIn("'site': site", own)
        self.assertIn('get_datetime(token.expires_at) > now_datetime()', own)
        start = functions['start']
        self.assertIn('_valid_token(token, site, user) if token else (None if admin else _own_invitation(site, user))',
                      start)
        # NP-2 (10 December 2026): single use, but used up only by the accepted recording, so a refused walk is
        # walked again with the same invitation.
        self.assertNotIn("'Used'", start)
        self.assertIn("invitation.status, invitation.used_session = 'Used', doc.name", functions['close'], 'single use')
        for name in ('issue_token', 'cancel_token', 'close'):
            self.assertIn('_tell(', functions[name], name)


if __name__ == '__main__':
    unittest.main()
