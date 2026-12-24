"""The kill switch, "End all other sessions" (P183): the real `custom_hr.kill_switch`, `portal.sso` and
`portal.mobile`, on the fake site of `test_presence_gates` (a temporary sign-in registry, the sign-in service mocked).

These checks fail if the kill switch works from anything but the key phone (an Apple sign-in included); if it ends
the phone, or leaves a laptop, a tablet, an Apple sign-in or a session without a device signed in; if a person's
kill switch touches another person's sessions; if an address or a browser ID is shown; if the other devices' app
tokens survive the job, or a cookie session without a live registry row were not signed out; if a sign-in service that cannot do it is passed over in silence;
or if it is not recorded and alerted.
"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402  (the fake site; imported as a module so its tests run once, there)

from erpnext_drive_integrations.custom_hr import app_settings, kill_switch, signin_service  # noqa: E402
from erpnext_drive_integrations.portal import mobile, sso  # noqa: E402

fake = gates.fake


class KillSwitch(gates.Site):
    def setUp(self):
        super().setUp()
        self.records, self.alerts = [], []
        patches = [
            mock.patch.object(fake, 'get_doc', side_effect=lambda doc: types.SimpleNamespace(
                insert=lambda **_: self.records.append(doc))),
            mock.patch.object(app_settings, 'alert', side_effect=lambda key, title, detail, state='open',
                              severity='warning': self.alerts.append((key, severity, title + ' ' + detail))),
            mock.patch.object(signin_service, 'end_other_sessions',
                              side_effect=lambda u, r=None: self.calls.append(('end_other', u))),
            mock.patch.object(fake, 'get_all', side_effect=self.get_all),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def get_all(self, doctype, **kw):
        if doctype == 'OAuth Bearer Token':
            return [n for n, t in fake.db.tokens.items()
                    if t['status'] == 'Active' and t['user'] == kw['filters']['user']]
        return []

    def everyone_signs_in(self, second='tablet'):
        """A second device (one slot: a laptop by QR code or a tablet), an Apple sign-in and a session without a
        device; another person's laptop; and, last, the person's key phone, which makes the request."""
        for claim, sid in ((second, 'second'), ('apple', 'apple'), (None, 'plain')):
            self.sign_in(claim, sid=sid)
        self.sign_in('qr', user='other@x', sid='other-laptop')
        self.sign_in('phone', sid='phone')

    def live(self, user='pm@x'):
        with sso.registry() as db:
            return sorted(row['device'] or 'none' for row in db.execute(
                'SELECT s.device FROM sessions s JOIN browsers b ON b.id=s.browser WHERE s.user=? AND b.revoked=0',
                (user,)).fetchall())

    def test_only_the_key_phone_lists_and_ends(self):
        for claim in ('qr', 'tablet', 'apple', None):
            self.sign_in(claim, sid=f's-{claim}')
            self.refused('phone_only', kill_switch.listing)
            self.refused('phone_only', kill_switch.end)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.records, [])

    def test_the_apple_exception_is_not_the_phone_here(self):
        gates.SETTINGS['apple_signin_approvals'] = 'yes'
        self.addCleanup(gates.SETTINGS.__setitem__, 'apple_signin_approvals', 'no')
        self.sign_in('apple', sid='apple')
        with mock.patch.object(sso, 'session_apple_member', return_value=True):
            self.refused('phone_only', kill_switch.end)

    def test_the_list_names_every_other_session_and_no_address(self):
        self.everyone_signs_in()
        answer = kill_switch.listing()
        self.assertEqual(sorted(row['device'] for row in answer['sessions']), ['apple', 'other', 'tablet'])
        self.assertEqual(answer['count'], 3)
        for row in answer['sessions']:
            self.assertEqual(sorted(row), ['device', 'id', 'last_used', 'started'])
            self.assertEqual(len(row['id']), 12)
            self.assertRegex(row['started'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
        self.assertNotIn('203.0.113', str(answer))

    def test_everything_but_the_phone_ends_and_nobody_else_is_touched(self):
        self.everyone_signs_in()
        answer = kill_switch.end()
        self.assertEqual(sorted(row['device'] for row in answer['ended']), ['apple', 'other', 'tablet'])
        self.assertEqual(answer['not_ended'], [])
        self.assertTrue(answer['tablet_blocked'])
        self.assertEqual(self.live(), ['phone'])
        self.assertEqual(self.live('other@x'), ['qr'])
        self.assertIn(('end_other', 'pm@x'), self.calls)
        self.assertIn('end_job', gates.JOBS)
        self.assertEqual(kill_switch.listing(), {'sessions': [], 'count': 0})
        # The phone still passes the fixed rule afterwards.
        self.forget_device()
        gates.presence.guard('approve')

    def test_a_laptop_signed_in_by_qr_code_ends(self):
        # P172 (one computer session per person, owner 24 December 2026): the computer signed in by passkey first is
        # ended by the laptop's newer sign-in by QR code; the kill switch then ends the laptop and the Apple sign-in.
        for claim, sid in ((None, 'plain'), ('qr', 'second'), ('apple', 'apple')):
            self.sign_in(claim, sid=sid)
        self.sign_in('qr', user='other@x', sid='other-laptop')
        self.sign_in('phone', sid='phone')
        self.assertEqual(self.live(), ['apple', 'phone', 'qr'])
        self.assertEqual(sorted(row['device'] for row in kill_switch.end()['ended']), ['apple', 'qr'])
        self.assertEqual(self.live(), ['phone'])
        self.assertEqual(self.live('other@x'), ['qr'])

    def test_a_second_press_ends_nothing_more(self):
        self.everyone_signs_in()
        kill_switch.end()
        self.assertEqual(kill_switch.end()['ended'], [])
        self.assertEqual(self.live(), ['phone'])

    def test_the_job_revokes_the_other_devices_tokens_but_not_the_phones(self):
        self.everyone_signs_in()
        with sso.registry() as db:
            for token, device in (('t-phone', 'phone'), ('t-tablet', 'tablet'), ('t-none', None)):
                db.execute('''INSERT INTO mobile_tokens (hash,refresh_hash,site,client,user,browser,oidc_sid,created,
                    signed_in,device,last_seen) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
                           (mobile.digest(token), None, 'site1', 'app', 'pm@x', 'b', 'o', 1, 1, device, 1))
        fake.db.tokens = {name: {'status': 'Active', 'user': 'pm@x'} for name in
                          ('t-phone', 't-tablet', 't-none', 't-unbound')}
        with mock.patch.object(mobile, 'clients', return_value=frozenset({'app'})):
            self.assertEqual(kill_switch.end_job('pm@x'), 3)
        self.assertEqual({name: t['status'] for name, t in fake.db.tokens.items()},
                         {'t-phone': 'Active', 't-tablet': 'Revoked', 't-none': 'Revoked', 't-unbound': 'Revoked'})

    def test_a_cookie_session_without_a_live_registry_row_is_signed_out_by_the_sign_in_rule(self):
        # What the job relies on for Frappe's own sessions: no row, or a revoked browser, counts as revoked.
        self.assertTrue(sso.revoked(None))
        self.everyone_signs_in()
        kill_switch.end()
        fake.session = gates.Bag(user='pm@x', sid='second')
        self.assertTrue(sso.revoked(sso.current_record()))
        fake.session = gates.Bag(user='pm@x', sid='phone')
        self.assertFalse(sso.revoked(sso.current_record()))

    def test_a_sign_in_service_that_does_not_know_the_kill_switch_is_said_and_alerted(self):
        self.everyone_signs_in()
        with mock.patch.object(signin_service, 'end_other_sessions', side_effect=signin_service.Refused('refused')):
            answer = kill_switch.end()
        self.assertEqual(answer['not_ended'], ['other_apps', 'tablet_block'])
        self.assertFalse(answer['tablet_blocked'])
        self.assertIn(('end_second', 'pm@x'), self.calls)
        self.assertEqual(self.live(), ['phone'])
        self.assertTrue(any(severity == 'critical' for _, severity, _ in self.alerts))

    def test_a_sign_in_service_that_is_down_is_said_and_alerted(self):
        self.everyone_signs_in()
        with mock.patch.object(signin_service, 'end_other_sessions',
                               side_effect=signin_service.Unavailable('down')):
            answer = kill_switch.end()
        self.assertEqual(answer['not_ended'], ['signin_service', 'tablet_block'])
        self.assertEqual(self.live(), ['phone'])   # this site's sessions ended all the same
        self.assertTrue(any(severity == 'critical' for _, severity, _ in self.alerts))

    def test_it_is_recorded_and_the_admin_is_alerted_without_a_name(self):
        self.everyone_signs_in()
        kill_switch.end()
        self.assertEqual(len(self.records), 1)
        self.assertEqual(self.records[0]['user'], 'pm@x')
        self.assertTrue(self.records[0]['subject'].startswith('kill-switch: 3 other session(s) ended (apple, other, tablet)'))
        self.assertEqual([severity for _, severity, _ in self.alerts], ['warning'])
        self.assertNotIn('pm@x', str(self.alerts))

    def test_a_record_that_fails_does_not_stop_it(self):
        self.everyone_signs_in()
        with mock.patch.object(fake, 'get_doc', side_effect=RuntimeError('no log')):
            self.assertEqual(len(kill_switch.end()['ended']), 3)
        self.assertEqual(self.live(), ['phone'])

    # ---------- the admin allows the tablet again ----------
    def allow(self, user='pm@x', reason='seen by the admin', admin=True, claim='phone'):
        from erpnext_drive_integrations.custom_hr import access
        self.sign_in(claim, user='hr@x', sid=f'admin-{claim}')
        fake.local.response = {}
        with mock.patch.object(access, 'is_manager', return_value=admin), \
                mock.patch.object(fake.db, 'exists', side_effect=lambda d, f=None: d == 'User' and f in ('pm@x', 'hr@x')), \
                mock.patch.object(signin_service, 'allow_tablet',
                                  side_effect=lambda u, r: self.calls.append(('allow_tablet', u, r))):
            return kill_switch.allow_tablet(user, reason)

    def test_the_admin_allows_a_tablet_again_on_their_phone_with_a_reason(self):
        self.assertEqual(self.allow(), {'code': 'done', 'user': 'pm@x', 'tablet_blocked': False})
        self.assertIn(('allow_tablet', 'pm@x', 'seen by the admin'), self.calls)
        self.assertTrue(self.records[-1]['subject'].startswith('kill-switch: tablet allowed again'))

    def test_not_from_a_computer_not_by_anyone_else_not_for_oneself_not_without_a_reason(self):
        for kwargs, code in ((dict(claim='qr'), 'phone_only'), (dict(admin=False), 'not_allowed'),
                             (dict(user='hr@x'), 'own_request'), (dict(reason='no'), 'reason_needed'),
                             (dict(user='ghost@x'), 'not_found')):
            with self.assertRaises(Exception):
                self.allow(**kwargs)
            self.assertEqual(fake.local.response.get('code'), code, kwargs)
        self.assertFalse([c for c in self.calls if c[0] == 'allow_tablet'])

    def test_a_sign_in_service_that_cannot_do_it_is_said(self):
        from erpnext_drive_integrations.custom_hr import access
        self.sign_in('phone', user='hr@x', sid='admin')
        fake.local.response = {}
        with mock.patch.object(access, 'is_manager', return_value=True), \
                mock.patch.object(fake.db, 'exists', side_effect=lambda d, f=None: d == 'User'), \
                mock.patch.object(signin_service, 'allow_tablet', side_effect=signin_service.Refused('refused')):
            with self.assertRaises(Exception):
                kill_switch.allow_tablet('pm@x', 'seen by the admin')
        self.assertEqual(fake.local.response.get('code'), 'signin_service_error')


if __name__ == '__main__':
    unittest.main()
