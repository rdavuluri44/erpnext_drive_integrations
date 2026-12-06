"""The admin's phone screens (owner, 6 December 2026): `custom_hr.admin_tools` on the fake site of
`test_presence_gates` (a temporary sign-in registry, the sign-in service and the face phone calls mocked).

These checks fail if "block this person now" or a list works from anything but the admin's key phone; if a block
is made for oneself or for the last admin with an enrolled key; if one failing step hides the others or is not
named in the answer; if a step is skipped (face phones, the phone key, the sessions); if it is not recorded and
alerted without a name; if a list leaves out a field the app needs, or a sign-in service that cannot be read
answers an empty list.
"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402  (the fake site; imported as a module so its tests run once, there)

# The real face_phone needs the whole Frappe (passwords, crypto): `revoke` is stood in for; its own tests are elsewhere.
face_phone = types.ModuleType('erpnext_drive_integrations.custom_hr.face_phone')
face_phone.revoke = lambda name, reason: None
sys.modules['erpnext_drive_integrations.custom_hr.face_phone'] = face_phone
import erpnext_drive_integrations.custom_hr as custom_hr  # noqa: E402

custom_hr.face_phone = face_phone
from erpnext_drive_integrations.custom_hr import access, admin_tools, app_settings, signin_service  # noqa: E402

fake = gates.fake
ADMIN, ADMIN2, PERSON = 'hr@x', 'boss@x', 'pm@x'
PHONES = {'FP-1': dict(name='FP-1', user=PERSON, state='Active', face_granted=1, attested_at='2026-12-01 09:00:00',
                       last_contact='2026-12-05 10:00:00', revoked_at=None, revoked_by=None, revoked_reason=None,
                       revoked_kind=None, revocation_lifted=0, lifted_by=None, lifted_at=None, lift_reason=None),
          'FP-2': dict(name='FP-2', user=PERSON, state='Revoked', face_granted=0, attested_at=None, last_contact=None,
                       revoked_at='2026-12-02 09:00:00', revoked_by=ADMIN, revoked_reason='lost', revoked_kind='manual',
                       revocation_lifted=0, lifted_by=None, lifted_at=None, lift_reason=None)}


class AdminTools(gates.Site):
    def setUp(self):
        super().setUp()
        self.records, self.alerts, self.admins = [], [], {ADMIN, ADMIN2}
        self.revoked, self.enrolled = [], {ADMIN, ADMIN2}
        self.phones = {k: dict(v) for k, v in PHONES.items()}
        self.suspend_error = self.end_error = self.revoke_error = self.tablets_error = None
        self.tablets = [{'user': PERSON, 'since': '2026-12-05T06:10:00Z', 'reason': 'kill-switch'}]
        patches = [
            mock.patch.object(access, 'is_manager', side_effect=lambda user=None: (user or fake.session.user) in self.admins),
            mock.patch.object(fake, 'get_doc', side_effect=lambda doc: types.SimpleNamespace(
                insert=lambda **_: self.records.append(doc))),
            mock.patch.object(app_settings, 'alert', side_effect=lambda key, title, detail, state='open',
                              severity='warning': self.alerts.append((key, severity, title + ' ' + detail))),
            mock.patch.object(fake.db, 'exists', side_effect=lambda d, f=None: d == 'User' and f in (ADMIN, ADMIN2, PERSON)),
            mock.patch.object(fake.db, 'get_value', side_effect=self.get_value),
            mock.patch.object(fake, 'get_all', side_effect=self.get_all, create=True),
            mock.patch.object(fake, 'log_error', create=True),
            mock.patch.object(face_phone, 'revoke', side_effect=self.revoke),
            mock.patch.object(signin_service, 'suspend_key', side_effect=self.suspend),
            mock.patch.object(signin_service, 'end_other_sessions', side_effect=self.end_other),
            mock.patch.object(signin_service, 'phone_public_key', side_effect=self.key),
            mock.patch.object(signin_service, 'blocked_tablets', side_effect=self.blocked),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def get_value(self, doctype, filters, field=None, **_):
        if doctype == 'Employee':
            if field == 'employee_name':
                return {'pm@x': 'Priya Person'}.get(filters.get('user_id'))
            return fake.db.employees.get(filters.get('user_id')) if isinstance(filters, dict) else None
        if doctype == 'User':
            return {'hr@x': 'Hari Admin', 'boss@x': 'Bina Boss', 'pm@x': 'Priya User'}.get(filters) if field == 'full_name' else 1
        return None

    def get_all(self, doctype, filters=None, fields=None, **kw):
        if doctype == 'Has Role':
            return sorted(self.admins | {'Administrator'})
        if doctype == admin_tools.PHONE:
            rows = [r for r in self.phones.values() if not filters or (
                r['user'] == filters.get('user') and r['state'] != 'Revoked' or 'user' not in filters)]
            return [dict(r) for r in rows] if fields else [r['name'] for r in rows]
        return []

    def revoke(self, name, reason):
        if self.revoke_error:
            raise Exception('no')
        self.phones[name]['state'] = 'Revoked'
        self.revoked.append((name, reason))

    def suspend(self, user, reason):
        if self.suspend_error:
            raise signin_service.Unavailable('down')
        self.calls.append(('suspend', user, reason))

    def end_other(self, user, reason=None):
        if self.end_error:
            raise signin_service.Unavailable('down')
        self.calls.append(('end_other', user))

    def key(self, user):
        if user not in self.enrolled:
            raise signin_service.Unavailable('The sign-in service gives no single phone key for this person.')
        return {'spki': 'x'}

    def blocked(self):
        if self.tablets_error:
            raise signin_service.Unavailable('down')
        return self.tablets

    def as_admin(self, claim='phone', user=ADMIN):
        self.sign_in(claim, user=user, sid=f'a-{claim}-{user}')
        fake.local.response = {}

    def code(self, call, *args):
        fake.local.response = {}
        with self.assertRaises(Exception):
            call(*args)
        return fake.local.response.get('code')

    # ---------- block ----------
    def test_the_block_does_all_three_steps_and_names_each_outcome(self):
        self.sign_in('phone', user=PERSON, sid='person-phone')
        self.sign_in('qr', user=PERSON, sid='person-laptop')
        self.as_admin()
        answer = admin_tools.block_person(PERSON, 'phone lost, person left the site')
        self.assertEqual(answer['code'], 'done')
        self.assertEqual(answer['steps'], {'face_phones': {'outcome': 'done', 'phones': ['FP-1']},
                                           'phone_key': {'outcome': 'done'},
                                           'sessions': {'outcome': 'done', 'ended_here': True}})
        self.assertEqual(self.revoked, [('FP-1', 'phone lost, person left the site')], 'a removed phone is not touched again')
        self.assertEqual([c[0] for c in self.calls if c[0] in ('suspend', 'end_other')], ['suspend', 'end_other'])
        self.assertIn(PERSON, gates.CLEARED, 'the ERP sessions end')
        with gates.sso.registry() as db:
            live = db.execute('SELECT COUNT(*) FROM sessions s JOIN browsers b ON b.id=s.browser '
                              'WHERE s.user=? AND b.revoked=0', (PERSON,)).fetchone()[0]
        self.assertEqual(live, 0, 'the phone session too: it is a block, not the kill switch')

    def test_a_person_with_no_face_phone_has_nothing_to_do_for_that_step(self):
        self.phones.clear()
        self.as_admin()
        answer = admin_tools.block_person(PERSON, 'left the company')
        self.assertEqual(answer['steps']['face_phones'], {'outcome': 'nothing_to_do', 'phones': []})
        self.assertEqual(answer['code'], 'done')

    def test_one_failing_step_does_not_hide_the_others(self):
        for flag, step, code in (('suspend_error', 'phone_key', 'signin_service_error'),
                                 ('end_error', 'sessions', 'signin_service_error'),
                                 ('revoke_error', 'face_phones', 'face_phone_not_revoked')):
            self.tearDown()
            self.setUp()
            setattr(self, flag, True)
            self.as_admin()
            answer = admin_tools.block_person(PERSON, 'phone lost, person left the site')
            self.assertEqual(answer['code'], 'partly', flag)
            self.assertEqual((answer['steps'][step]['outcome'], answer['steps'][step]['code']), ('failed', code))
            others = [s for s in answer['steps'] if s != step]
            self.assertTrue(all(answer['steps'][s]['outcome'] == 'done' for s in others), (flag, answer))
            self.assertEqual(self.alerts[-1][1], 'critical')
            self.assertIn(step if step != 'face_phones' else 'face_phones', self.alerts[-1][2])

    def test_the_sessions_end_here_even_when_the_sign_in_service_is_down(self):
        self.end_error = True
        self.as_admin()
        answer = admin_tools.block_person(PERSON, 'phone lost, person left the site')
        self.assertEqual(answer['steps']['sessions'], {'outcome': 'failed', 'code': 'signin_service_error', 'ended_here': True})
        self.assertIn(PERSON, gates.CLEARED)

    def test_it_is_recorded_and_alerted_without_a_name(self):
        self.as_admin()
        admin_tools.block_person(PERSON, 'phone lost, person left the site')
        self.assertEqual(len(self.records), 1)
        self.assertTrue(self.records[0]['subject'].startswith('block-person: pm@x blocked'))
        self.assertEqual(self.records[0]['user'], ADMIN)
        self.assertEqual([s for _, s, _ in self.alerts], ['warning'])
        self.assertNotIn('pm@x', str(self.alerts))
        self.assertNotIn('phone lost', str(self.alerts))

    def test_only_the_admin_on_the_key_phone_blocks(self):
        for claim in ('qr', 'tablet', 'apple', None):
            self.as_admin(claim)
            self.assertEqual(self.code(admin_tools.block_person, PERSON, 'phone lost, left'), 'phone_only', claim)
        self.admins.discard(ADMIN)
        self.as_admin()
        self.assertEqual(self.code(admin_tools.block_person, PERSON, 'phone lost, left'), 'not_allowed')
        self.assertEqual((self.revoked, self.calls), ([], []))

    def test_not_oneself_not_without_a_reason_not_a_stranger(self):
        self.as_admin()
        self.assertEqual(self.code(admin_tools.block_person, ADMIN, 'phone lost, left'), 'own_request')
        self.assertEqual(self.code(admin_tools.block_person, PERSON, 'no'), 'reason_needed')
        self.assertEqual(self.code(admin_tools.block_person, 'ghost@x', 'phone lost, left'), 'not_found')
        self.assertEqual(self.code(admin_tools.block_person, '', 'phone lost, left'), 'not_found')
        self.assertEqual((self.revoked, self.calls, self.records), ([], [], []))

    def test_another_admin_is_blocked_only_while_a_second_admin_has_a_key(self):
        self.as_admin()
        self.assertEqual(admin_tools.block_person(ADMIN2, 'account taken over')['code'], 'done')
        self.tearDown()
        self.setUp()
        self.enrolled = {ADMIN2}    # the caller has no key to count: the only key is the one being blocked
        self.as_admin()
        self.assertEqual(self.code(admin_tools.block_person, ADMIN2, 'account taken over'), 'last_admin')
        self.assertEqual((self.revoked, self.calls, self.records), ([], [], []))

    def test_a_sign_in_service_that_cannot_be_read_does_not_open_the_last_admin_gate(self):
        self.as_admin()
        with mock.patch.object(signin_service, 'phone_public_key', side_effect=signin_service.Unavailable('down')):
            self.assertEqual(self.code(admin_tools.block_person, ADMIN2, 'account taken over'), 'signin_service_error')
        self.assertEqual(self.calls, [])

    # ---------- the lists ----------
    def test_the_lists_are_for_the_admin_on_the_key_phone_only(self):
        for call in (admin_tools.face_phone_list, admin_tools.blocked_tablets):
            for claim in ('qr', 'tablet', 'apple', None):
                self.as_admin(claim)
                self.assertEqual(self.code(call), 'phone_only', (call.__name__, claim))
            self.admins.discard(ADMIN)
            self.as_admin()
            self.assertEqual(self.code(call), 'not_allowed')
            self.admins.add(ADMIN)

    def test_the_face_phone_list_has_what_revoke_and_lift_need(self):
        self.as_admin()
        answer = admin_tools.face_phone_list()
        self.assertEqual(answer['count'], 2)
        first, second = answer['items']
        self.assertEqual((first['name'], first['user'], first['full_name'], first['state'], first['face_granted']),
                         ('FP-1', PERSON, 'Priya Person', 'Active', True))
        self.assertEqual((first['attested_at'], first['last_contact'], first['lifted']),
                         ('2026-12-01 09:00:00', '2026-12-05 10:00:00', False))
        self.assertEqual((second['state'], second['revoked_by'], second['revoked_reason'], second['revoked_kind']),
                         ('Revoked', ADMIN, 'lost', 'manual'))
        for key in ('lifted_by', 'lifted_at', 'lift_reason', 'revoked_at'):
            self.assertIn(key, second)
        self.assertNotIn('device_id', first)

    def test_the_blocked_tablets_list(self):
        self.as_admin()
        answer = admin_tools.blocked_tablets()
        self.assertEqual(answer, {'items': [{'user': PERSON, 'full_name': 'Priya Person', 'since': '2026-12-05T06:10:00Z',
                                             'reason': 'kill-switch'}], 'count': 1})
        self.tablets = []
        self.assertEqual(admin_tools.blocked_tablets(), {'items': [], 'count': 0})

    def test_a_sign_in_service_that_cannot_be_read_is_a_refusal_not_an_empty_list(self):
        self.as_admin()
        self.tablets_error = True
        self.assertEqual(self.code(admin_tools.blocked_tablets), 'signin_service_error')

    def test_the_sign_in_service_reading_keeps_only_blocked_people(self):
        users = [{'username': 'pm@x', 'attributes': {'app_keys_tablet_blocked': {'since': 'S', 'reason': 'R'}}},
                 {'username': 'hr@x', 'attributes': {}}, {'username': 'other@x'}]
        with mock.patch.object(signin_service, 'client', return_value=types.SimpleNamespace(pages=lambda path: users)):
            self.assertEqual(REAL_BLOCKED(), [{'user': 'pm@x', 'since': 'S', 'reason': 'R'}])


REAL_BLOCKED = signin_service.blocked_tablets

if __name__ == '__main__':
    unittest.main()
