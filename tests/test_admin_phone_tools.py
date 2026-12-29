"""The admin's phone screens (owner, 6 December 2026): `custom_hr.admin_tools` on the fake site of
`test_presence_gates` (a temporary sign-in registry, the sign-in service and the face phone calls mocked).

These checks fail if "block this person now" or a list works from anything but the admin's key phone; if a block
is made for oneself or for the last admin with an enrolled key; if one failing step hides the others or is not
named in the answer; if a step is skipped (face phones, the phone key, the sessions); if it is not recorded and
alerted without a name; if a block the database undid half way (a deadlock) is answered as done or partly, or its
resend does not finish it, or nobody is alerted that it was not finished; if a list leaves out a field the app needs, or a sign-in service that cannot be read
answers an empty list.
"""
import copy
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402  (the fake site; imported as a module so its tests run once, there)
import request_log_site  # noqa: E402

# The real face_phone needs the whole Frappe (passwords, crypto): `revoke` is stood in for; its own tests are elsewhere.
face_phone = types.ModuleType('erpnext_drive_integrations.custom_hr.face_phone')
face_phone.revoke = lambda name, reason: None
sys.modules['erpnext_drive_integrations.custom_hr.face_phone'] = face_phone
import erpnext_drive_integrations.custom_hr as custom_hr  # noqa: E402

custom_hr.face_phone = face_phone
# The real service needs the whole Frappe too: its with_names (tested in test_custom_hr_no_location) is stood in for.
WORDS = {'hr@x': 'Admin', 'pm@x': None}
service = types.ModuleType('erpnext_drive_integrations.custom_hr.service')


def _with_names(rows, field='captured_by', site=None, cache=None, site_of=None):
    for row in rows:
        row[field + '_name'] = {'hr@x': 'Hari Admin', 'pm@x': 'Priya Person'}.get(row.get(field))
        row[field + '_role_word'] = WORDS.get(row.get(field))
    return rows


service.with_names = _with_names
service.sole_site = lambda user, cache=None: None
service.role_word = lambda user, site=None, cache=None: WORDS.get(user)  # the request trace's person (S9)
from erpnext_drive_integrations.portal import phone_signout  # noqa: E402
from erpnext_drive_integrations.mobile_push import events as push_events  # noqa: E402
from erpnext_drive_integrations.custom_hr import presence  # noqa: E402
from erpnext_drive_integrations.custom_hr import (access, admin_tools, app_settings, request_log, send_token,  # noqa: E402
                                                       signin_service)

fake = gates.fake
ADMIN, ADMIN2, PERSON = 'hr@x', 'boss@x', 'pm@x'
PHONES = {'FP-1': dict(name='FP-1', user=PERSON, state='Active', face_granted=1, attested_at='2026-12-01 09:00:00',
                       last_contact='2026-12-05 10:00:00', revoked_at=None, revoked_by=None, revoked_reason=None,
                       revoked_kind=None, revocation_lifted=0, lifted_by=None, lifted_at=None, lift_reason=None),
          'FP-2': dict(name='FP-2', user=PERSON, state='Revoked', face_granted=0, attested_at=None, last_contact=None,
                       revoked_at='2026-12-02 09:00:00', revoked_by=ADMIN, revoked_reason='lost', revoked_kind='manual',
                       revocation_lifted=0, lifted_by=None, lifted_at=None, lift_reason=None)}
REAL_ALERT = app_settings.alert
# Both texts agreed by the owner, 22 December 2026.
UNFINISHED = 'A block of a person was not finished. Open the app and block the person again.'
TOKEN_LEFT = "Not done: this person's phone may still send waiting work. Block the person again."
password = types.ModuleType('frappe.utils.password')
password.get_encryption_key = lambda: 'the-site-secret'


class AdminTools(gates.Site):
    def setUp(self):
        super().setUp()
        self.records, self.alerts, self.admins = [], [], {ADMIN, ADMIN2}
        self.mark_error = None
        fake.db.marks.clear()
        self.revoked, self.enrolled = [], {ADMIN, ADMIN2}
        self.everything, self.everything_done = [], 'done'
        self.forgotten, self.forget_error = [], None
        self.roles = {}  # user -> ERPNext roles besides the admin's (access.is_manager is patched)
        self.phones = {k: dict(v) for k, v in PHONES.items()}
        self.suspend_error = self.end_error = self.revoke_error = self.tablets_error = None
        self.tablets = [{'user': PERSON, 'since': '2026-12-05T06:10:00Z', 'reason': 'kill-switch'}]
        patches = [
            mock.patch.object(access, 'is_manager', side_effect=lambda user=None: (user or fake.session.user) in self.admins),
            mock.patch.object(fake, 'get_doc', side_effect=self.get_doc),
            mock.patch.object(app_settings, 'alert', side_effect=lambda key, title, detail, state='open',
                              severity='warning': state == 'open' and self.alerts.append((key, severity, title + ' ' + detail))),
            mock.patch.dict(sys.modules, {'frappe.utils.password': password}),
            mock.patch.object(fake.db, 'exists', side_effect=lambda d, f=None: (d == 'User' and f in (ADMIN, ADMIN2, PERSON)) or (
                d == 'Presence Incident' and isinstance(f, str) and f in fake.db.incidents)),
            mock.patch.object(fake.db, 'get_value', side_effect=self.get_value),
            mock.patch.object(fake, 'get_all', side_effect=self.get_all, create=True),
            mock.patch.object(fake, 'log_error', create=True),
            mock.patch.dict(sys.modules, {'erpnext_drive_integrations.custom_hr.service': service}),
            mock.patch.object(custom_hr, 'service', service, create=True),
            mock.patch.object(fake, 'get_roles', side_effect=lambda user=None: self.roles.get(user, []), create=True),
            mock.patch.object(face_phone, 'revoke', side_effect=self.revoke),
            mock.patch.object(signin_service, 'suspend_key', side_effect=self.suspend),
            mock.patch.object(signin_service, 'end_other_sessions', side_effect=self.end_other),
            mock.patch.object(phone_signout, 'end_all', side_effect=self.end_everything),
            mock.patch.object(push_events, 'forget_phones', side_effect=self.forget),
            mock.patch.dict(fake.conf, {'cloud_chat_web_url': 'https://chat.example.com/'}),
            mock.patch.object(signin_service, 'phone_public_key', side_effect=self.key),
            mock.patch.object(signin_service, 'blocked_tablets', side_effect=self.blocked),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def get_doc(self, doc, name=None, **_):
        """A mark goes to its own table (`fake.db.marks`), an incident to its own, every other record to `records`."""
        if name:
            row = (fake.db.marks if doc == admin_tools.MARK else fake.db.incidents)[name]
            row.flags = gates.Bag()
            row.save = lambda **_: self.assertTrue(row.flags.field_service)
            return row
        made = types.SimpleNamespace(flags=gates.Bag())

        def insert(**_):
            self.at_insert(doc)
            if doc['doctype'] != admin_tools.MARK:
                return self.records.append(doc)
            self.assertTrue(made.flags.field_service)
            fake.db.marks[f'M-{len(fake.db.marks) + 1}'] = gates.Bag(doc)
        made.insert = insert
        return made

    def at_insert(self, doc):
        if doc['doctype'] == admin_tools.MARK and self.mark_error:
            raise Exception('no')

    def get_value(self, doctype, filters, field=None, **_):
        if doctype == 'Employee':
            if field == 'employee_name':
                return {'pm@x': 'Priya Person'}.get(filters.get('user_id'))
            return fake.db.employees.get(filters.get('user_id')) if isinstance(filters, dict) else None
        if doctype == 'User' and isinstance(filters, dict):  # the stored name; the database ignores case
            return next((u for u in (ADMIN, ADMIN2, PERSON) if u == str(filters['name']).casefold()), None)
        if doctype == 'User':
            return {'hr@x': 'Hari Admin', 'boss@x': 'Bina Boss', 'pm@x': 'Priya User'}.get(filters) if field == 'full_name' else 1
        if doctype == admin_tools.PHONE:
            return self.phones.get(filters, {}).get(field)
        return None

    def get_all(self, doctype, filters=None, fields=None, **kw):
        if doctype == 'Has Role':
            return sorted(self.admins | {'Administrator'})
        if doctype == 'App Request Trace':
            self.trace_query = (filters, fields, kw)
            return [dict(creation='2026-12-10 09:00:00', user=PERSON, device='phone', method='x.y', code='ok',
                         http_status=200, request_id='r' * 20, app_version='1.2.3')]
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

    def end_everything(self, user):
        self.everything.append(user)
        if isinstance(self.everything_done, Exception):
            raise self.everything_done
        return self.everything_done

    def forget(self, user):
        if self.forget_error:
            raise self.forget_error
        self.forgotten.append(user)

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
        # The real request log, where a test has one, writes a refusal's code into the answer it was started with.
        fake.local.response = self.log.response if getattr(self, 'log', None) else {}
        fake.local.response.clear()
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
                                           'sessions': {'outcome': 'done', 'ended_here': True},
                                           'chat': {'outcome': 'done'}})
        self.assertEqual(self.forgotten, [PERSON], 'their phones get no more alerts')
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
                                 ('mark_error', 'phone_key', 'mark_not_kept'),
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
            self.assertEqual('suspend' in [c[0] for c in self.calls], flag != 'suspend_error', 'the key is suspended also without a mark')
            self.assertEqual(len(fake.db.marks), flag != 'mark_error', 'and the mark is there also without the key step')
            self.assertEqual(self.alerts[-1][1], 'critical')
            said = self.alerts[-1][2]
            self.assertIn('Block not finished. Block again.' if flag == 'mark_error' else step, said)
            self.assertEqual('by hand' in said, flag != 'mark_error', 'a missing mark cannot be written at the sign-in service')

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

    def test_the_owner_is_never_blocked_and_another_administrator_is_paused_p398(self):
        # P398 (owner, 25 December 2026) replaces P242 of 14 December, when an admin could block the owner's account.
        from erpnext_drive_integrations.custom_hr import administrators
        self.as_admin()
        fake.conf.custom_hr_owners = [{'user': 'Pm@X', 'sub': 's-1'}]
        self.assertEqual(self.code(admin_tools.block_person, PERSON, 'account taken over'), 'owner_only')
        self.assertEqual((self.revoked, self.calls, self.records), ([], [], []))
        with mock.patch.object(administrators, 'is_admin', return_value=True), \
                mock.patch.object(administrators, 'pause', return_value={'code': 'done'}) as pause:
            admin_tools.block_person('BOSS@X', 'account taken over')
        pause.assert_called_once_with(ADMIN2, 'account taken over')

    def test_a_name_in_another_case_is_the_same_account(self):
        # Review of the admin's phone jobs (#225): `HR@X` is `hr@x` in the database, so it is the caller's own account,
        # and `BOSS@X` is the other admin whose key the last-admin check must find missing.
        self.as_admin()
        self.assertEqual(self.code(admin_tools.block_person, 'HR@X', 'phone lost, left'), 'own_request')
        self.enrolled = {ADMIN2}
        self.assertEqual(self.code(admin_tools.block_person, 'BOSS@X', 'account taken over'), 'last_admin')
        self.enrolled = {ADMIN, ADMIN2}
        self.assertEqual(admin_tools.block_person('PM@X', 'phone lost, person left')['user'], PERSON)
        self.assertEqual(self.revoked, [('FP-1', 'phone lost, person left')], 'the steps run on the stored name')

    def test_another_admin_is_blocked_only_while_a_second_admin_has_a_key(self):
        self.as_admin()
        self.assertEqual(admin_tools.block_person(ADMIN2, 'account taken over')['code'], 'done')
        self.tearDown()
        self.setUp()
        self.enrolled = {ADMIN2}    # the caller has no key to count: the only key is the one being blocked
        self.as_admin()
        self.assertEqual(self.code(admin_tools.block_person, ADMIN2, 'account taken over'), 'last_admin')
        self.assertEqual((self.revoked, self.calls, self.records), ([], [], []))

    def test_a_key_waiting_for_its_proof_is_no_enrolled_admin_key_seventh_review_1(self):
        # P217 (S10): the second admin's only key waits for its proof after an undone new phone: it signs nothing,
        # so it never counts as the other admin who could still unlock everyone.
        self.as_admin()
        with mock.patch.object(signin_service, 'phone_public_key', side_effect=signin_service.KeyHeld('held')):
            self.assertEqual(self.code(admin_tools.block_person, ADMIN2, 'account taken over'), 'last_admin')
        self.assertEqual(self.calls, [])

    def test_a_sign_in_service_that_cannot_be_read_does_not_open_the_last_admin_gate(self):
        self.as_admin()
        with mock.patch.object(signin_service, 'phone_public_key', side_effect=signin_service.Unavailable('down')):
            self.assertEqual(self.code(admin_tools.block_person, ADMIN2, 'account taken over'), 'signin_service_error')
        self.assertEqual(self.calls, [])

    # ---------- the mark of a block (owner, 28 December 2026) ----------
    def lift(self, name='INC-1', user=ADMIN):
        self.sign_in('phone', user=user, sid=f'lift-{len(self.calls)}-{name}')
        fake.local.response = {}
        with mock.patch.object(presence, 'may_decide_incident', return_value=True), \
                mock.patch.object(signin_service, 'lift_suspension', side_effect=lambda user, reason: self.calls.append(('lift', user))):
            return presence.decide_incident(name, 'Lift', 'spoke with the person, restored')

    def incident(self, name='INC-1', state='Suspended'):
        row = fake.db.incidents[name] = gates.Incident(name=name, user=PERSON, day=gates.datetime.date(2026, 12, 1), state=state)
        return row

    def of_the_key(self):
        return [c[0] for c in self.calls if c[0] in ('suspend', 'lift')]

    def test_the_mark_says_who_when_and_why(self):
        self.as_admin()
        admin_tools.block_person('PM@X', 'phone lost, person left the site')
        mark, = fake.db.marks.values()
        self.assertEqual((mark.user, mark.made_by, mark.reason, bool(mark.made_at), mark.get('ended_at')),
                         (PERSON, ADMIN, 'phone lost, person left the site', True, None))

    def test_a_person_suspended_before_the_block_stays_so_after_the_lift(self):
        incident = self.incident()
        self.as_admin()
        self.assertEqual(admin_tools.block_person(PERSON, 'phone lost, person left')['code'], 'done')
        answer = self.lift()
        self.assertEqual((answer['state'], answer['key_kept_by_admin'], incident.state), ('Lifted', True, 'Lifted'))
        self.assertEqual(self.of_the_key(), ['suspend'])

    def test_a_lift_sent_again_after_a_block_in_between(self):
        self.incident()
        self.assertNotIn('key_kept_by_admin', self.lift())
        self.as_admin()
        admin_tools.block_person(PERSON, 'phone lost, person left')
        with self.assertRaises(Exception):
            self.lift()
        self.assertEqual(fake.local.response.get('code'), 'decided')
        self.assertEqual(self.of_the_key(), ['lift', 'suspend'], 'nothing more is sent')
        self.incident('INC-2')      # and a later incident of the same person
        self.assertTrue(self.lift('INC-2')['key_kept_by_admin'])
        self.assertEqual(self.of_the_key(), ['lift', 'suspend'])

    def test_a_block_whose_key_step_failed_is_kept_by_the_lift(self):
        self.incident()
        self.suspend_error = True
        self.as_admin()
        self.assertEqual(admin_tools.block_person(PERSON, 'phone lost, person left')['steps']['phone_key'],
                         {'outcome': 'failed', 'code': 'signin_service_error'})
        self.assertTrue(self.lift()['key_kept_by_admin'])
        self.assertEqual(self.of_the_key(), [])

    def test_a_lift_that_met_a_lock_error_is_sent_again(self):
        """The database's own error on either look: `in_progress`, nothing is sent and the incident stays as it was."""
        incident = self.incident()
        for look in ('held_by_incident', 'held_by_mark'):
            for error in ('QueryDeadlockError', 'QueryTimeoutError'):
                kind = type(error, (Exception,), {})
                with mock.patch.object(fake, error, kind, create=True), mock.patch.object(fake, 'DuplicateEntryError', Exception, create=True), \
                        mock.patch.object(presence, look, side_effect=kind('lock')):
                    self.assertEqual((self.code(self.lift), incident.state, self.of_the_key()), ('in_progress', 'Suspended', []), (look, error))

    def test_an_undone_pause_of_an_administrator_leaves_no_mark(self):
        from erpnext_drive_integrations.custom_hr import administrators, ownership
        for owners, marks in ((['o@x'], 0), ([], 1)):       # without an owner an administrator is blocked as everyone
            with mock.patch.object(administrators, 'is_admin', return_value=True), mock.patch.object(ownership, 'users', return_value=owners), \
                    mock.patch.object(admin_tools, '_unfinished') as told:
                admin_tools.tell_unfinished(ADMIN2)
            self.assertEqual((len(fake.db.marks), told.call_count), (marks, 1))

    def test_the_owners_lift_of_a_pause_keeps_an_earlier_block(self):
        from erpnext_drive_integrations.custom_hr import administrators
        for marks, asked in (({'M-1': gates.Bag(user=ADMIN2, ended_at=None)}, ['locked']), ({}, ['lift'])):
            fake.db.marks.clear()
            fake.db.marks.update(marks)
            said = []
            with mock.patch.object(signin_service, 'lift_suspension', side_effect=lambda *a: said.append('lift')), \
                    mock.patch.object(administrators, '_surely_locked', side_effect=lambda *a: said.append('locked') or True):
                administrators._open_key(ADMIN2)
            self.assertEqual(said, asked)

    def test_a_person_without_a_block_is_let_in_by_the_lift(self):
        self.incident()
        answer = self.lift()
        self.assertEqual((answer['state'], set(answer)), ('Lifted', {'name', 'state', 'version'}), 'the answer as it was')
        self.assertEqual(self.of_the_key(), ['lift'])

    def let_in(self, *args, error=None):
        def lift(user, reason):
            if error:
                raise signin_service.Unavailable('down')
            self.calls.append(('lift', user))
        from erpnext_drive_integrations.custom_hr import administrators
        with mock.patch.object(signin_service, 'lift_suspension', side_effect=lift), \
                mock.patch.object(administrators, 'paused', side_effect=lambda user: user in getattr(self, 'paused', ())):
            return admin_tools.let_in_again(*args)

    def test_an_administrator_lets_a_blocked_person_in_again_from_the_server(self):
        self.as_admin()
        for _ in range(2):          # blocked twice: both marks end
            admin_tools.block_person(PERSON, 'phone lost, person left')
        self.assertEqual(self.let_in('PM@X', ADMIN2, 'the phone was found'), {'user': PERSON, 'marks_ended': 2, 'key': 'open'})
        for mark in fake.db.marks.values():
            self.assertEqual((mark.ended_by, mark.end_reason, bool(mark.ended_at)), (ADMIN2, 'the phone was found', True))
        self.assertEqual((self.records[-1]['subject'], self.records[-1]['user']), ('block-person: pm@x let in again', ADMIN2))
        self.incident()
        self.assertNotIn('key_kept_by_admin', self.lift(), 'and HR decides alone again')

    def test_letting_in_again_leaves_the_key_to_hr_while_an_incident_stands(self):
        self.incident()
        self.as_admin()
        admin_tools.block_person(PERSON, 'phone lost, person left')
        self.assertEqual(self.let_in(PERSON, ADMIN2, 'the phone was found')['key'], 'suspended_for_an_incident')
        self.assertEqual(self.of_the_key(), ['suspend'])
        self.assertNotIn('key_kept_by_admin', self.lift())
        self.assertEqual(self.of_the_key(), ['suspend', 'lift'])

    def test_who_may_let_in_again_and_what_is_refused(self):
        self.as_admin()
        for args, code in ((('ghost@x', ADMIN, 'the phone was found'), 'not_found'), ((PERSON, 'ghost@x', 'the phone was found'), 'not_found'),
                           ((ADMIN, PERSON, 'the phone was found'), 'not_allowed'), ((ADMIN, ADMIN, 'the phone was found'), 'own_request'),
                           ((PERSON, ADMIN, 'no'), 'reason_needed')):
            self.assertEqual(self.code(self.let_in, *args), code)
        self.paused = {PERSON}
        self.assertEqual(self.code(self.let_in, PERSON, ADMIN, 'the phone was found'), 'admin_paused')
        self.paused = ()
        self.assertEqual((self.calls, self.records), ([], []))
        self.assertEqual(self.code(lambda: self.let_in(PERSON, ADMIN, 'the phone was found', error=True)), 'key_not_known')

    def test_the_list_of_earlier_blocks_for_an_administrator(self):
        def row(day, subject, content='face_phones: done, phone_key: done, sessions: done. left', user=ADMIN):
            return dict(creation=f'2026-12-{day:02d} 09:00:00', user=user, subject=f'block-person: {subject}', content=content)
        rows = [row(9, 'pm@x blocked'), row(8, 'boss@x blocked', 'face_phones: done, api_key: done. taken over', 'owner@x'),
                row(7, 'back@x let in again'), row(6, 'back@x blocked'), row(5, 'pm@x blocked', 'older'), row(4, 'marked@x blocked'),
                row(3, 'open@x blocked')]
        asked = []

        def get_all(doctype, **kw):
            asked.append(doctype)
            return ['marked@x'] if doctype == admin_tools.MARK else rows

        def suspension(user):
            if user == 'boss@x':
                raise signin_service.Unavailable('down')
            return user != 'open@x' and {'reason': 'x'}
        self.as_admin()
        with mock.patch.object(fake, 'get_all', side_effect=get_all), mock.patch.object(signin_service, 'suspension', side_effect=suspension):
            answer = admin_tools.earlier_blocks()
        self.assertEqual([(i['user'], i['blocked_by'], i['pause'], i['key']) for i in answer['items']],
                         [(PERSON, ADMIN, False, 'suspended'), ('boss@x', 'owner@x', True, 'not_known'), ('open@x', ADMIN, False, 'open')])
        self.assertEqual((answer['count'], set(asked)), (3, {'Activity Log', admin_tools.MARK}))
        self.assertEqual((fake.db.marks, self.records, self.calls), ({}, [], []), 'nothing is set')

    # ---------- an administrator lets a blocked person in again (P411) ----------
    def unblocks(self, incidents=()):
        """The unblock as the app sends it: through the real request log, on rows a transaction holds, with a sign-in service that has a
        state of its own (`self.open`: what it knows of the key). Answers `send(block, request_id, reason)`: a refusal comes back as its
        code, after the rollback Frappe does then. `self.silent`: how the service fails; `self.undo`: the database undoes the call."""
        self.as_admin()
        for name in incidents:
            self.incident(name)
        self.open, self.silent, self.undo, self.told = False, None, False, []
        log = self.log = request_log_site.RealLog(fake).start()
        self.addCleanup(log.stop)
        tables = (self.records, self.alerts, log.rows, fake.db.marks)
        kept, after = [copy.deepcopy(tables)], []

        def restore():
            for table, before in zip(tables, copy.deepcopy(kept[0])):
                table.clear()
                (table.extend if isinstance(table, list) else table.update)(before)

        def rollback():
            restore()
            while after:
                after.pop(0)()

        def commit():
            after.clear()
            kept[0] = copy.deepcopy(tables)

        def lift(user, reason):
            self.told.append('lift')
            if self.silent == 'no account':
                raise signin_service.NoAccount('none')
            if self.silent == 'before':
                raise signin_service.Unavailable('down')
            self.open = True
            if self.silent == 'after':
                raise signin_service.Unavailable('no answer')
            if self.undo:
                restore()

        def suspend(user, reason):
            self.told.append('suspend')
            if self.suspend_error:
                raise signin_service.Unavailable('down')
            self.open = False
        from erpnext_drive_integrations.custom_hr import administrators
        for patch in (mock.patch.object(signin_service, 'lift_suspension', side_effect=lift),
                      mock.patch.object(signin_service, 'suspend_key', side_effect=suspend),
                      mock.patch.object(administrators, 'paused', side_effect=lambda user: user in getattr(self, 'paused', ())),
                      mock.patch.object(fake.db, 'after_rollback', types.SimpleNamespace(add=after.append), create=True),
                      mock.patch.object(fake.db, 'rollback', side_effect=rollback),
                      mock.patch.object(fake.db, 'commit', side_effect=commit),
                      mock.patch.object(fake, 'get_all', side_effect=self.with_marks)):
            patch.start()
            self.addCleanup(patch.stop)
        log.on_rollback, log.on_commit, self.keep = rollback, commit, commit

        def send(block, request_id='u' * 20, reason='the phone was found', user=PERSON):
            log.response.clear()
            try:
                answer = request_log.once('person_unblock', request_id, lambda: admin_tools.unblock_person(user, block, reason), user,
                                          content=dict(user=user, block=block, reason=reason))
            except Exception:  # noqa: BLE001 - each refusal has its code
                rollback()
                self.assertTrue(log.response.get('code'), 'a refusal without a code')
                return log.response['code']
            commit()
            return answer
        return send

    def with_marks(self, doctype, filters=None, fields=None, **kw):
        if doctype == admin_tools.MARK and kw.get('pluck') == 'user':
            return [row['user'] for row in fake.db.marks.values() if not row.get('ended_at')]
        if doctype == 'Activity Log':
            return [dict(content=r['content']) for r in reversed(self.records) if r['subject'] == filters['subject']]
        if doctype == admin_tools.MARK:
            rows = [dict(name=name, **{f: row.get(f) for f in fields if f != 'name'}) for name, row in fake.db.marks.items()
                    if row['user'] == filters['user'] and not row.get('ended_at')]
            return sorted(rows, key=lambda r: str(r['made_at']), reverse=True)
        return self.get_all(doctype, filters, fields, **kw)

    def blocked_now(self, name='M-1', at='2026-12-28 09:00:00', by=ADMIN2, reason='phone lost', user=PERSON):
        fake.db.marks[name] = gates.Bag(user=user, made_by=by, made_at=at, reason=reason, ended_at=None)
        self.open = False
        self.keep()

    def standing(self):
        return sorted(name for name, row in fake.db.marks.items() if not row.get('ended_at'))

    def test_an_unblock_ends_the_marks_and_opens_the_key(self):
        send = self.unblocks()
        self.blocked_now()
        self.blocked_now('M-2')
        state = admin_tools.block_state('PM@X')
        self.assertEqual(send(state['block']), {'code': 'done', 'user': PERSON, 'request_id': 'u' * 20})
        self.assertEqual((self.standing(), self.open, self.told), ([], True, ['lift']))
        self.assertEqual({(m.ended_by, m.end_reason) for m in fake.db.marks.values()}, {(ADMIN, 'the phone was found')})
        self.assertEqual([(r['subject'], r['user']) for r in self.records], [('block-person: pm@x let in again', ADMIN)])
        self.assertEqual((self.revoked, admin_tools.block_state(PERSON)), ([], {'user': PERSON, 'blocked': False}))

    def test_the_refusals_of_an_unblock_change_nothing(self):
        send = self.unblocks()
        self.blocked_now()
        block = admin_tools.block_state(PERSON)['block']
        for asked, code in ((dict(user=ADMIN), 'own_request'), (dict(user='HR@X'), 'own_request'), (dict(user='ghost@x'), 'not_found'),
                            (dict(reason='no'), 'reason_needed'), (dict(reason='x' * 1001), 'reason_needed')):
            self.assertEqual(send(block, **asked), code)
        for other in ('', None, 'x' * 32, 'M-1'):
            self.assertEqual(send(other), 'newer_block')
        self.paused = {PERSON}         # blocked first, made an administrator and paused later
        self.assertEqual(send(block), 'admin_paused')
        self.assertFalse(admin_tools.block_state(PERSON)['may_unblock'])
        self.paused = ()
        self.admins.discard(ADMIN)
        self.assertEqual(send(block), 'not_allowed')
        self.admins.add(ADMIN)
        with mock.patch.object(presence, 'guard', side_effect=lambda action: presence.refuse('x', 'no_check_in')) as guard:
            self.assertEqual(send(block), 'no_check_in')
        guard.assert_called_once_with('approve')
        for claim in ('qr', 'tablet', 'apple'):
            self.as_admin(claim)
            self.assertIn(send(block), ('phone_only', 'signature_needed'), claim)
        self.assertEqual((self.standing(), self.open, self.told, self.records, self.log.rows), (['M-1'], False, [], [], {}))

    def test_the_agreed_texts_stand_in_one_place(self):
        self.assertEqual(set(admin_tools.UNBLOCK_TEXTS), {'nothing_to_do', 'newer_block', 'own_request', 'admin_paused', 'signin_service_error'})
        source = Path(admin_tools.__file__).read_text(encoding='utf-8')
        for text in (admin_tools.MARK_MISSING, *admin_tools.UNBLOCK_TEXTS.values()):
            self.assertEqual(source.count(text), 1, text)

    def test_nothing_is_sent_when_the_person_is_already_unblocked(self):
        send = self.unblocks()
        self.assertEqual(send('x' * 32), {'code': 'nothing_to_do', 'user': PERSON, 'request_id': 'u' * 20})
        self.assertEqual((self.told, self.records), ([], []))

    def test_a_block_that_came_in_between_stays(self):
        send = self.unblocks()
        self.blocked_now()
        block = admin_tools.block_state(PERSON)['block']
        for at in ('2026-12-28 10:00:00', '2026-12-28 08:00:00'):     # begun later; begun earlier, but stored later
            self.blocked_now('M-2', at=at)
            self.assertEqual((send(block), self.standing(), self.told), ('newer_block', ['M-1', 'M-2'], []))
        self.assertEqual(send(admin_tools.block_state(PERSON)['block'])['code'], 'done')

    def test_the_same_number_acts_once_also_after_a_new_block(self):
        send = self.unblocks()
        self.blocked_now()
        block = admin_tools.block_state(PERSON)['block']
        first = send(block)
        self.assertEqual(send(block), {**first, 'repeated': True})
        self.blocked_now('M-2')
        self.assertEqual(send(block), {**first, 'repeated': True})
        self.assertEqual((self.standing(), self.told, self.open), (['M-2'], ['lift'], False))
        self.assertEqual(send(block, request_id='v' * 20), 'newer_block', 'a new number with the old block')
        self.assertEqual(send(admin_tools.block_state(PERSON)['block']), 'request_id_mismatch')

    def test_a_silent_service_then_a_new_block_then_the_same_number(self):
        """The condition of 28 December 2026: the second try carries the same number and the same `block`; the new block stays."""
        for silent in ('before', 'after'):
            with self.subTest(silent):
                self.doCleanups()
                self.tearDown()
                self.setUp()
                send = self.unblocks()
                self.blocked_now()
                block = admin_tools.block_state(PERSON)['block']
                self.silent = silent
                self.assertEqual(send(block), 'signin_service_error')
                self.assertEqual((self.standing(), self.open, self.told), (['M-1'], False, ['lift', 'suspend']), 'closed again')
                self.assertEqual((self.log.rows, self.records, self.alerts), ({}, [], []))
                self.silent = None
                self.blocked_now('M-2')
                self.assertEqual(send(block), 'newer_block')
                self.assertEqual((self.standing(), self.open, self.told), (['M-1', 'M-2'], False, ['lift', 'suspend']))

    def test_a_silent_service_and_the_same_number_again_finishes_it(self):
        send = self.unblocks()
        self.blocked_now()
        block = admin_tools.block_state(PERSON)['block']
        self.silent = 'after'
        self.assertEqual(send(block), 'signin_service_error')
        self.silent = None
        self.assertEqual((send(block)['code'], self.standing(), self.open), ('done', [], True))

    def test_a_key_that_could_not_be_closed_again_is_told_once_without_a_name(self):
        send = self.unblocks()
        self.blocked_now()
        block = admin_tools.block_state(PERSON)['block']
        self.silent, self.suspend_error = 'after', True
        self.assertEqual(send(block), 'signin_service_error')
        (key, severity, said), = self.alerts
        self.assertEqual((severity, said.strip()), ('critical', 'Unblock not finished. Do it again.'))
        self.assertNotIn(PERSON, key + said)
        self.assertEqual([(r['subject'], r['status']) for r in self.records], [('unblock-person: pm@x not finished', 'Failed')])
        self.assertEqual(self.standing(), ['M-1'])

    def test_the_database_undoes_the_call_after_the_key_was_opened(self):
        send = self.unblocks()
        self.blocked_now()
        block = admin_tools.block_state(PERSON)['block']
        self.undo = True
        self.assertEqual(send(block), 'in_progress')
        self.assertEqual((self.standing(), self.open, self.told), (['M-1'], False, ['lift', 'suspend']))
        self.undo = False
        self.assertEqual((send(block)['code'], self.standing(), self.open), ('done', [], True))

    def test_the_key_stays_closed_when_the_database_undid_the_call_before_it(self):
        send = self.unblocks()
        self.blocked_now()
        block = admin_tools.block_state(PERSON)['block']

        def undone(person):
            for row in fake.db.marks.values():
                row['ended_at'] = None
        with mock.patch.object(admin_tools, '_all_finished', side_effect=undone):
            self.assertEqual(send(block), 'in_progress')
        self.assertEqual((self.standing(), self.open, self.told), (['M-1'], False, []))

    def looks(self, silent=(), meanwhile=None):
        """One run of the five-minute job. `silent`: for whom the service gives no answer; `meanwhile`: what happens after its first look."""
        asked = []

        def suspension(user):
            asked.append(user)
            if user in silent:
                raise signin_service.Unavailable('down')
            answer = None if self.open else {'reason': 'x'}
            if meanwhile and len(asked) == 1:
                meanwhile()
            return answer
        with mock.patch.object(signin_service, 'suspension', side_effect=suspension), \
                mock.patch.object(signin_service, 'log_hourly', side_effect=lambda *a: self.hourly.append(a[1])):
            admin_tools.close_blocked_keys()
        return asked

    def test_the_job_suspends_the_key_while_a_block_stands(self):
        send = self.unblocks()
        self.hourly = []
        self.blocked_now()
        block = admin_tools.block_state(PERSON)['block']
        self.assertEqual((self.looks(), self.told), ([PERSON], []), 'closed: nothing to do')
        self.open = True        # not suspended while the marks stand
        self.looks()
        self.assertEqual((self.open, self.told, self.standing()), (False, ['suspend'], ['M-1']))
        self.assertEqual([c[0] for c in self.calls], ['end_other'], 'and who signed in meanwhile is signed out')
        self.assertEqual([(a[1], a[2].strip()) for a in self.alerts], [('critical', 'Unblock not finished. Do it again.')])
        self.assertEqual([r['subject'] for r in self.records], ['unblock-person: pm@x closed again'])
        self.looks()
        self.assertEqual((self.told, len(self.alerts), len(self.records), self.hourly), (['suspend'], 1, 1, []), 'once')
        self.assertEqual((send(block)['code'], self.open), ('done', True))
        self.assertEqual((self.looks(), self.open), ([], True), 'nobody is blocked any more')

    def test_the_job_leaves_a_person_alone_who_was_let_in_after_its_first_look(self):
        self.unblocks()
        self.hourly = []
        self.blocked_now()
        self.open = True

        def let_in():
            fake.db.marks['M-1']['ended_at'] = 'now'
            self.keep()
        self.looks(meanwhile=let_in)
        self.assertEqual((self.open, self.told, self.alerts, self.records), (True, [], [], []))

        self.blocked_now('M-2')     # let in and blocked again since the first look: closed by that block
        self.open = True
        self.looks(meanwhile=lambda: setattr(self, 'open', False))
        self.assertEqual((self.open, self.told, self.alerts, self.records), (False, [], [], []))

    def test_the_job_when_the_service_does_not_answer(self):
        self.unblocks()
        self.hourly = []
        people = [f'p{n}@x' for n in range(5)]
        for person in people:
            self.blocked_now(f'M-{person}', user=person)
        self.assertEqual((len(self.looks(silent=people)), len(self.hourly)), (3, 3), 'it does not wait for everybody')
        self.assertEqual((self.told, self.alerts), ([], []), 'nothing is known, nothing is said')
        with mock.patch.object(signin_service, 'suspension', side_effect=signin_service.NoAccount('none')):
            admin_tools.close_blocked_keys()
        with mock.patch.object(signin_service, 'suspension', side_effect=signin_service.NotKnown('?')), \
                mock.patch.object(signin_service, 'log_hourly') as noted:
            admin_tools.close_blocked_keys()
        self.assertEqual((noted.call_count, self.told), (5, []), 'an answer about one person says nothing about the next')
        self.open, self.suspend_error = True, True
        self.looks()
        self.assertEqual((set(self.told), len(self.alerts)), ({'suspend'}, 5))
        self.assertEqual(sorted(r['subject'] for r in self.records), [f'unblock-person: {p} not finished' for p in people])
        self.looks()
        self.assertEqual(len(self.records), 5, 'one entry for each block, however often it is tried')
        self.assertIn('The key of a blocked person is not known to be closed', self.hourly)

    def test_the_job_says_whom_it_is_about_when_only_the_sign_ins_did_not_end(self):
        self.unblocks()
        self.hourly = []
        self.blocked_now()
        self.open = self.end_error = True
        self.looks()
        self.assertEqual((self.open, self.told, len(self.alerts)), (False, ['suspend'], 1))
        self.assertEqual([(r['subject'], r['status']) for r in self.records], [('unblock-person: pm@x not finished', 'Failed')])

    def test_a_block_whose_key_step_failed_is_finished_by_the_job_without_a_second_alert(self):
        for reason, record in (('phone lost', 'face_phones: done, phone_key: failed, sessions: done. phone lost'), ('', None)):
            with self.subTest(reason):
                self.doCleanups()
                self.tearDown()
                self.setUp()
                self.unblocks()
                self.hourly = []
                if record:
                    self.records.append(dict(subject='block-person: pm@x blocked', content=record))
                self.blocked_now(reason=reason)
                self.open = True
                self.looks()
                self.assertEqual((self.open, self.told, self.alerts), (False, ['suspend'], []))

    def test_the_job_runs_every_five_minutes_on_every_site(self):
        from erpnext_drive_integrations.custom_hr import presence_hooks
        self.assertEqual(presence_hooks.scheduler_events['cron']['*/5 * * * *'], [admin_tools.__name__ + '.close_blocked_keys'])

    def test_a_key_that_another_administrator_opened_meanwhile_is_not_closed(self):
        self.unblocks()
        admin_tools._close_again(PERSON, ADMIN)
        self.assertEqual((self.told, self.alerts), ([], []))

    def test_an_unblock_leaves_hrs_suspension_and_its_lift_opens_the_key(self):
        send = self.unblocks(incidents=['INC-1'])
        self.blocked_now()
        answer = send(admin_tools.block_state(PERSON)['block'])
        self.assertEqual(answer, {'code': 'done', 'user': PERSON, 'key_still_suspended': True, 'request_id': 'u' * 20})
        self.assertEqual((self.told, self.standing()), ([], []))
        self.assertNotIn('key_kept_by_admin', self.lift())

    def test_a_person_without_an_account_at_the_sign_in_service_is_unblocked(self):
        send = self.unblocks()
        self.blocked_now()
        self.silent = 'no account'
        self.assertEqual((send(admin_tools.block_state(PERSON)['block'])['code'], self.standing()), ('done', []))

    def test_a_lock_error_of_an_unblock_is_sent_again(self):
        send = self.unblocks()
        self.blocked_now()
        block = admin_tools.block_state(PERSON)['block']
        kind = request_log.frappe.QueryDeadlockError
        with mock.patch.object(presence, 'held_by_incident', side_effect=kind('lock')):
            self.assertEqual(send(block), 'in_progress')
        self.assertEqual((self.standing(), self.told), (['M-1'], []))
        self.assertEqual(send(block)['code'], 'done')

    def test_what_the_question_answers(self):
        self.unblocks(incidents=['INC-1'])
        self.assertEqual(admin_tools.block_state(PERSON), {'user': PERSON, 'blocked': False}, "HR's suspension is not named")
        self.blocked_now('M-1', by=ADMIN2, reason='the newest', at='2026-12-28 09:00:00')
        self.blocked_now('M-2', by=ADMIN, reason='an older one', at='2026-12-27 09:00:00')
        answer = admin_tools.block_state(PERSON)
        self.assertEqual(set(answer), {'user', 'blocked', 'blocked_by', 'blocked_at', 'reason', 'block', 'may_unblock'})
        self.assertEqual((answer['blocked'], answer['blocked_at'], answer['reason'], answer['may_unblock']),
                         (True, '2026-12-28 09:00:00', 'the newest', True))
        self.assertNotIn('M-1', answer['block'])
        self.blocked_now('M-3', reason='', at='2026-12-28 11:00:00')
        self.assertIsNone(admin_tools.block_state(PERSON)['reason'], 'not known: the page leaves it out')
        self.blocked_now('M-4', user=ADMIN)
        self.assertFalse(admin_tools.block_state(ADMIN)['may_unblock'], 'never oneself')
        self.assertEqual(self.code(admin_tools.block_state, 'ghost@x'), 'not_found')
        self.assertEqual(self.code(admin_tools.block_state, ''), 'not_found')
        for claim in ('qr', 'tablet', 'apple'):
            self.as_admin(claim)
            self.assertEqual(self.code(admin_tools.block_state, PERSON), 'phone_only')
        self.admins.discard(ADMIN)
        self.as_admin()
        self.assertEqual(self.code(admin_tools.block_state, PERSON), 'not_allowed')

    def test_an_undone_block_leaves_no_sentence_as_its_reason(self):
        self.as_admin()
        with mock.patch.object(admin_tools, '_unfinished'):
            admin_tools.tell_unfinished(PERSON)
        self.assertEqual([m.reason for m in fake.db.marks.values()], [''])

    def test_the_command_on_the_server_closes_the_key_again_too(self):
        self.unblocks()
        self.blocked_now()
        self.silent = 'after'
        self.assertEqual(self.code(admin_tools.let_in_again, PERSON, ADMIN2, 'the phone was found'), 'key_not_known')
        self.assertEqual((self.standing(), self.open, self.told), (['M-1'], False, ['lift', 'suspend']))
        self.silent = None
        self.assertEqual(admin_tools.let_in_again(PERSON, ADMIN2, 'the phone was found'), {'user': PERSON, 'marks_ended': 1, 'key': 'open'})
        self.assertEqual(admin_tools.let_in_again(PERSON, ADMIN2, 'the phone was found')['marks_ended'], 0, 'also a key without a mark')
        self.assertEqual(self.told[-2:], ['lift', 'lift'])

    def test_the_unblock_call_signs_what_it_decides(self):
        api = (Path(admin_tools.__file__).parent / 'api.py').read_text(encoding='utf-8')
        call = api.split('def person_unblock(')[1].split('\n\n\n')[0]
        self.assertIn("once('person_unblock', request_id, lambda: admin_tools.unblock_person(user, block, reason), user,", call)
        self.assertIn('content=dict(user=user, block=block, reason=reason)', call)

    # ---------- a lock error half way through the block ----------
    def database(self, where, undoes=True, target=PERSON):
        """The block as the app sends it: through the real request log, the real send-only token, alert and owners'
        notice, on rows a transaction holds. The database raises a lock error once, at `where`; with `undoes` (a deadlock,
        or a record changed since it was read) it first undoes every row of the transaction, as MariaDB does; without it
        (a lock wait that ran out) only that statement is lost. Answers `send(request_id)`: one request, ended by a
        commit, or by a rollback when it is refused."""
        self.phones['FP-3'] = dict(self.phones['FP-1'], name='FP-3')
        for phone in self.phones.values():
            phone['user'] = target
        self.tokens, self.inbox, self.met = {'ST-1': 'Live'}, [], []
        log = self.log = request_log_site.RealLog(fake).start()
        self.addCleanup(log.stop)
        tables = (self.phones, self.tokens, self.records, self.inbox, log.rows, fake.db.marks)
        kept = [copy.deepcopy(tables)]

        def rollback():
            for table, before in zip(tables, copy.deepcopy(kept[0])):
                table.clear()
                (table.extend if isinstance(table, list) else table.update)(before)

        def meet(here):
            if here == where and not self.met:
                self.met.append(here)
                if undoes:
                    rollback()
                raise type('QueryDeadlockError' if undoes else 'QueryTimeoutError', (Exception,), {})('lock')

        def revoke(name, reason):
            meet('the second phone' if name == 'FP-3' else 'the first phone')
            self.revoke(name, reason)

        def suspend(user, reason):
            self.suspend(user, reason)
            meet('the phone key')

        def end_token(doctype, name, values, **_):
            self.assertEqual(doctype, send_token.DOCTYPE)
            meet('the send-only token')
            self.tokens[name] = values['status']

        def insert(doc):
            meet(str(doc.get('subject')).split(':')[0] if doc['doctype'] == 'Activity Log' else doc['doctype'])

        def upsert(app, values):
            meet('the alert')
            before = [a for a in self.inbox if a['key'] == values['key']]
            if values['state'] == 'open' or before:  # one row per key, as the alert inbox keeps them
                self.inbox[:] = [a for a in self.inbox if a not in before] + [values]

        def get_all(doctype, filters=None, fields=None, **kw):
            if doctype == send_token.DOCTYPE:
                return [name for name, status in self.tokens.items() if status == 'Live']
            return self.get_all(doctype, filters, fields, **kw)
        alerts = types.ModuleType('erpnext_drive_integrations.admin_alerts.api')
        alerts.enabled, alerts.validate, alerts.upsert = (lambda: True), (lambda values: values), upsert
        package = types.ModuleType('erpnext_drive_integrations.admin_alerts')
        package.api = alerts
        for patch in (mock.patch.object(face_phone, 'revoke', side_effect=revoke),
                      mock.patch.object(signin_service, 'suspend_key', side_effect=suspend),
                      mock.patch.object(fake.db, 'set_value', side_effect=end_token),
                      mock.patch.object(fake, 'get_all', side_effect=get_all),
                      mock.patch.object(self, 'at_insert', side_effect=insert),
                      mock.patch.object(fake, 'sendmail', create=True),
                      mock.patch.object(app_settings, 'alert', REAL_ALERT),
                      mock.patch.dict(sys.modules, {package.__name__: package, alerts.__name__: alerts})):
            patch.start()
            self.addCleanup(patch.stop)

        def commit():
            kept[0] = copy.deepcopy(tables)
        log.on_rollback, log.on_commit = rollback, commit

        def send(request_id='b' * 20):
            log.response.clear()
            try:
                answer = request_log.once('person_block', request_id, lambda: admin_tools.block_person(target, 'phone lost, left'),
                                          target, content=dict(user=target))
            except request_log_site.InProgress:
                rollback()
                return log.response.get('code')
            commit()
            return answer
        return send

    def open_alerts(self):
        return [(a['severity'], a['title'], a['detail']) for a in self.inbox if a['state'] == 'open']

    def the_block_holds(self, target=PERSON):
        self.assertEqual({p['state'] for p in self.phones.values()}, {'Revoked'})
        self.assertEqual(self.tokens, {'ST-1': 'Ended'})
        self.assertEqual([r['subject'] for r in self.records if r.get('subject', '').startswith('block-person')],
                         [f'block-person: {target} blocked'])
        self.assertEqual([severity for severity, *_ in self.open_alerts()], ['warning'], 'the "not finished" alert is closed')

    def test_a_block_the_database_undid_is_not_answered_as_done_and_its_resend_finishes_it(self):
        for where, target in (('the first phone', PERSON), ('the second phone', PERSON), ('Key Mark', PERSON), ('the phone key', PERSON),
                              ('the send-only token', PERSON), ('send-token', PERSON), ('block-person', PERSON),
                              ('the alert', PERSON)):
            with self.subTest(where):
                self.doCleanups()
                self.tearDown()
                self.setUp()
                self.as_admin()
                fake.conf.custom_hr_owners = [{'user': 'Boss@X', 'sub': 's-1'}]
                send = self.database(where, target=target)
                self.assertEqual(send(), 'in_progress', 'neither done nor partly: nothing of it is there')
                self.assertEqual(self.met, [where], 'it really happened')
                self.assertEqual(self.log.rolled_back, 1, 'what was written after the error is rolled back too')
                self.assertEqual((self.phones['FP-1']['state'], self.tokens, self.records, self.log.rows),
                                 ('Active', {'ST-1': 'Live'}, [], {}), 'and no answer is kept')
                self.assertEqual([m.user for m in fake.db.marks.values()], [target], 'the mark is there, as the key is suspended')
                self.assertEqual(self.open_alerts(), [('critical', UNFINISHED, '')], 'one alert stays, after the refusal')
                self.assertNotIn(target.split('@')[0], str(self.inbox), 'no name, in the key neither')
                self.assertEqual([c[0] for c in self.calls], ['suspend', 'end_other', 'suspend'],
                                 'what lies outside the database is done at the first try, whichever step met the error; the key once more, behind its new mark')
                self.assertIn(target, gates.CLEARED)
                again = send()
                self.assertEqual((again['code'], again['steps']['face_phones']['phones']), ('done', ['FP-1', 'FP-3']))
                self.assertEqual([c[0] for c in self.calls], ['suspend', 'end_other', 'suspend', 'suspend', 'end_other'], 'asked again, without harm')
                self.the_block_holds(target)
                self.assertEqual([json.loads(r.outcome)['code'] for r in self.log.rows.values()], ['done'])
                self.assertTrue(send()['repeated'], 'a third time gets the kept answer')
                self.assertEqual(len(self.calls), 5)

    def test_a_block_undone_twice_is_one_alert_and_another_request_closes_it(self):
        # The admin never sends the first request again: the alert stays until the person is blocked, by whatever request.
        self.as_admin()
        send = self.database('the first phone')
        self.assertEqual(send(), 'in_progress')
        self.met.clear()
        self.assertEqual(send(), 'in_progress')
        self.assertEqual(self.open_alerts(), [('critical', UNFINISHED, '')])
        self.assertEqual(send('c' * 20)['code'], 'done')
        self.the_block_holds()

    def test_only_a_block_of_that_person_closes_the_alert_in_any_letter_case(self):
        self.as_admin()
        send = self.database('the first phone')
        self.assertEqual(send(), 'in_progress')
        admin_tools.tell_unfinished(PERSON.upper())  # undone again, the name as that app typed it
        self.assertEqual(self.open_alerts(), [('critical', UNFINISHED, '')], 'one alert for one person')
        self.assertEqual(admin_tools.block_person(ADMIN2, 'another person altogether')['code'], 'done')
        self.assertIn(('critical', UNFINISHED, ''), self.open_alerts(), "another person's block leaves it open")
        self.assertEqual(admin_tools.block_person(PERSON.upper(), 'the same person, typed otherwise')['code'], 'done')
        self.assertNotIn(('critical', UNFINISHED, ''), self.open_alerts())

    def test_a_block_that_is_not_done_leaves_the_unfinished_alert_open(self):
        self.as_admin()
        send = self.database('the first phone')
        self.assertEqual(send(), 'in_progress')
        self.revoke_error = True
        self.assertEqual(send()['code'], 'partly')
        self.assertIn(('critical', UNFINISHED, ''), self.open_alerts())

    def test_the_block_call_names_the_person_that_alert_is_for(self):
        api = (Path(admin_tools.__file__).parent / 'api.py').read_text(encoding='utf-8')
        call = api.split('def person_block(')[1].split('\n\n\n')[0]
        self.assertIn("once('person_block', request_id, lambda: admin_tools.block_person(user, reason), user,", call)

    def test_a_token_that_cannot_be_read_never_keeps_the_sign_in_service_from_being_asked(self):
        self.as_admin()
        send = self.database(None)
        with mock.patch.object(send_token, '_live', side_effect=RuntimeError('the database is away')):
            answer = send()
        self.assertEqual([c[0] for c in self.calls], ['suspend', 'end_other'])
        self.assertEqual(answer['steps']['sessions'],
                         {'outcome': 'failed', 'code': 'send_token_not_ended', 'ended_here': False}, 'not known is not ended')

    def test_drive_mail_and_chat_end_too_and_what_is_left_is_said(self):
        # With the key suspended the sign-in service has ended every session and token itself: only chat can be left.
        for done, off, key, sessions, chat in (('done', None, 'done', 'done', 'done'), ('open', None, 'done', 'done', 'failed'),
                                               ('open', None, 'failed', 'failed', 'failed'), ('absent', None, 'done', 'done', 'not_set_up'),
                                               ('absent', None, 'failed', 'failed', 'not_set_up'), (None, None, 'done', 'failed', 'failed'),
                                               (OSError('registry'), None, 'done', 'failed', 'failed'),
                                               ('done', signin_service.Unavailable('off'), 'done', 'failed', 'done')):
            with self.subTest((done, off, key)):
                self.everything_done, self.everything = done, []
                with mock.patch.object(signin_service, 'end_other_sessions', side_effect=off):
                    steps = admin_tools.end_sign_ins(PERSON, 'x', {'outcome': key})
                self.assertEqual((steps['sessions']['outcome'], steps['chat']['outcome'], self.everything), (sessions, chat, [PERSON]),
                                 'asked whatever the call before it did')

    def test_a_block_is_done_only_when_chat_is_too(self):
        for answer, outcome, said in (('open', 'failed', 'Chat may still be open. We keep trying for a day.'),
                                      ('absent', 'not_set_up', 'Chat may still be open. End it by hand.'),
                                      (False, 'failed', 'Not done: sessions. Finish it at the sign-in service by hand. Chat may still be open. End it by hand.')):
            with self.subTest(answer):
                self.doCleanups()
                self.tearDown()
                self.setUp()
                self.everything_done = answer
                self.as_admin()
                block = admin_tools.block_person(PERSON, 'left the company')
                self.assertEqual((block['code'], block['steps']['chat']['outcome']), ('partly', outcome))
                self.assertEqual({name: step['outcome'] for name, step in block['steps'].items() if name != 'chat'},
                                 {'face_phones': 'done', 'phone_key': 'done', 'sessions': 'failed' if answer is False else 'done'})
                (_, severity, text), = self.alerts
                self.assertEqual((severity, text.endswith('"block-person"). ' + said)), ('critical', True), text)

    def test_a_site_without_chat_has_nothing_to_do_for_it(self):
        with mock.patch.dict(fake.conf, {'cloud_chat_web_url': None}), mock.patch.object(fake.db, 'has_column', return_value=False, create=True):
            for answer, outcome in (('done', 'nothing_to_do'), ('absent', 'nothing_to_do'), (None, 'nothing_to_do'), (False, 'nothing_to_do'), ('open', 'failed')):
                self.assertEqual(admin_tools._chat(answer)['outcome'], outcome, answer)

    def test_a_chat_name_is_chat_too(self):
        with mock.patch.dict(fake.conf, {'cloud_chat_web_url': None}):
            # The person who is blocked has none; a colleague's is enough: nobody is asked for by name.
            for found, outcome in ((ADMIN, 'not_set_up'), (None, 'nothing_to_do'), (OSError('away'), 'not_set_up')):
                with self.subTest(found), mock.patch.object(fake.db, 'has_column', return_value=True, create=True), \
                        mock.patch.object(fake.db, 'exists', side_effect=[found]) as asked:
                    self.assertEqual(admin_tools._chat('absent')['outcome'], outcome)
                asked.assert_called_once_with('User', {'custom_chat_name': ['is', 'set']})
            with mock.patch.object(fake.db, 'has_column', return_value=False, create=True):
                self.assertEqual(admin_tools._chat('absent')['outcome'], 'nothing_to_do')

    def test_phone_records_that_stay_never_stop_a_block(self):
        self.forget_error = OSError('locked')
        self.as_admin()
        self.assertEqual(admin_tools.block_person(PERSON, 'left the company')['code'], 'done')

    def test_the_token_is_looked_at_after_the_sign_in_service_was_asked(self):
        self.as_admin()
        send, order = self.database(None), []
        with mock.patch.object(send_token, '_live', side_effect=lambda user: order.append('look') or []), \
                mock.patch.object(signin_service, 'end_other_sessions', side_effect=lambda *_: order.append('ask')):
            send()
        self.assertEqual(order[-2:], ['ask', 'look'])

    def test_the_alert_says_what_to_do_for_each_step_that_failed(self):
        by_hand = 'Not done: {}. Finish it at the sign-in service by hand.'
        off = signin_service.Unavailable('off')
        for where, phones_fail, service, said in (
                (None, False, None, 'Every step was done.'),
                ('the send-only token', False, None, TOKEN_LEFT),
                (None, False, off, by_hand.format('sessions')),
                ('the send-only token', False, off, by_hand.format('sessions') + ' ' + TOKEN_LEFT),
                ('the send-only token', True, None, by_hand.format('face_phones') + ' ' + TOKEN_LEFT)):
            with self.subTest(said):
                self.doCleanups()
                self.tearDown()
                self.setUp()
                self.as_admin()
                send, self.revoke_error = self.database(where, undoes=False), phones_fail
                with mock.patch.object(signin_service, 'end_other_sessions', side_effect=service):
                    send()
                (_, _, detail), = self.open_alerts()
                self.assertEqual(detail, 'Who and why is in the Activity Log (subject "block-person"). ' + said)

    def test_the_sop_says_that_the_admin_blocks_again_when_a_block_was_not_finished(self):
        # Review of #502. The app keeps the block, but the server refuses its resend after `decision_signature_seconds`,
        # since a block names no document (presence.stale_check): the admin blocks again.
        sop = ' '.join((Path(__file__).parents[1] / 'docs/sop/block-a-person-now.md').read_text(encoding='utf-8').split())
        case = sop.split('**The phone says the block is still being carried out')[1].split('- **')[0]
        for words in ('Do not wait for the phone', 'within two minutes of your first fingerprint', 'decision_signature_seconds',
                      'goes with the first signature, so it does not give you more time', 'its send-only token is live again',
                      'No answer yet. This must reach the company system within 2 minutes. When there is a connection, open this again',
                      '"Your change was not made: ..." or "It could not be checked whether this was done: ...": block the person again.',
                      '"This was done: ...": the block was carried out.',
                      '"Only a part of this was done: ... Do it again: blocking twice does no harm.": block the person again.',
                      '"The company system has your change: ... If you are not sure that it worked, do it again: blocking twice does no harm."'):
            self.assertIn(words, case)
        # P368: what the app no longer says for a block.
        for words in ('by itself.', 'could not be sent in time', 'Approval sent.'):
            self.assertNotIn(words, case)
        self.assertIn(admin_tools.UNFINISHED, sop)
        self.assertIn(admin_tools.TOKEN_LEFT, sop)
        self.assertNotIn('leave it to the phone', sop)
        block = Path(admin_tools.__file__).read_text(encoding='utf-8').split('def block_person(')[1].split('\ndef ')[0]
        self.assertIn('presence.guard(rules.APPROVE)', block, 'no document named: these two minutes hold')
        self.assertNotIn('decides(', block)

    def test_a_lock_wait_that_ran_out_loses_its_own_step_only(self):
        # The database undoes that one statement: the rest holds, and the answer says which part failed, as before.
        self.as_admin()
        send = self.database('the second phone', undoes=False)
        answer = send()
        self.assertEqual((answer['code'], answer['steps']['face_phones']), (
            'partly', {'outcome': 'failed', 'code': 'face_phone_not_revoked', 'phones': ['FP-1'], 'failed': ['FP-3']}))
        self.assertEqual({n: p['state'] for n, p in self.phones.items()}, {'FP-1': 'Revoked', 'FP-2': 'Revoked', 'FP-3': 'Active'})
        self.assertEqual((self.tokens, len(self.records), [a['severity'] for a in self.inbox]),
                         ({'ST-1': 'Ended'}, 2, ['critical']))
        self.assertEqual([json.loads(r.outcome)['code'] for r in self.log.rows.values()], ['partly'])

    def test_a_send_only_token_that_could_not_be_ended_is_a_failed_step(self):
        # Ending it logs its own error and goes on, so the step looks whether one is left.
        self.as_admin()
        send = self.database('the send-only token', undoes=False)
        answer = send()
        self.assertEqual((answer['code'], answer['steps']['sessions'], self.tokens), (
            'partly', {'outcome': 'failed', 'code': 'send_token_not_ended', 'ended_here': False}, {'ST-1': 'Live'}))
        self.assertEqual([c[0] for c in self.calls], ['suspend', 'end_other'], 'the sign-in service was asked all the same')
        self.assertEqual([a['severity'] for a in self.inbox], ['critical'])

    def test_signed_out_is_never_said_while_a_send_only_token_is_live(self):
        for undoes_token, ended_here in ((True, False), (False, True)):
            with self.subTest(token_left=undoes_token):
                self.doCleanups()
                self.tearDown()
                self.setUp()
                self.as_admin()
                send = self.database('the send-only token' if undoes_token else None, undoes=False)
                with mock.patch.object(signin_service, 'end_other_sessions', side_effect=signin_service.Unavailable('off')):
                    answer = send()
                self.assertEqual(answer['steps']['sessions'], {
                    'outcome': 'failed', 'code': 'signin_service_error', 'ended_here': ended_here})

    # ---------- the lists ----------
    def test_the_lists_are_for_the_admin_on_the_key_phone_only(self):
        for call in (admin_tools.face_phone_list, admin_tools.blocked_tablets, admin_tools.request_trace):
            for claim in ('qr', 'tablet', 'apple', None):
                self.as_admin(claim)
                self.assertEqual(self.code(call), 'phone_only', (call.__name__, claim))
            self.admins.discard(ADMIN)
            self.as_admin()
            self.assertEqual(self.code(call), 'not_allowed')
            self.admins.add(ADMIN)

    def test_the_hr_head_gets_the_face_phone_list_too(self):
        # NP-14 (on #225, 10 December 2026): HR Manager already removes and lifts (face_phone.revoke, lift); HR User does not.
        self.admins.discard(ADMIN)
        self.roles[ADMIN] = ['HR User']
        self.as_admin()
        self.assertEqual(self.code(admin_tools.face_phone_list), 'not_allowed')
        self.roles[ADMIN] = ['HR User', 'HR Manager']
        self.as_admin()
        self.assertEqual(admin_tools.face_phone_list()['count'], 2)
        self.as_admin('tablet')
        self.assertEqual(self.code(admin_tools.face_phone_list), 'phone_only', 'the HR Head too: the key phone only')
        self.assertEqual(self.code(admin_tools.blocked_tablets), 'phone_only')
        self.as_admin()
        self.assertEqual(self.code(admin_tools.blocked_tablets), 'not_allowed', 'the tablets list stays the admin\'s')

    def test_the_request_trace_for_a_person_or_a_phone(self):
        # TR-1: one person's (or one phone's) newest outcomes, capped; that person's own name and role word only.
        self.as_admin()
        answer = admin_tools.request_trace(PERSON)
        self.assertEqual(answer['person'], {'user': PERSON, 'full_name': 'Priya Person', 'role_word': None})
        self.assertEqual(answer['items'], [{'at': '2026-12-10 09:00:00', 'device': 'phone', 'call': 'x.y', 'code': 'ok',
                                            'http_status': 200, 'request_id': 'r' * 20, 'app_version': '1.2.3'}])
        self.assertEqual((answer['count'], answer['limit'], answer['keep_days']), (1, 50, 14))
        self.assertEqual(self.trace_query[0], {'user': PERSON})
        self.assertEqual(self.trace_query[2], {'order_by': 'creation desc', 'limit': 50})
        answer = admin_tools.request_trace(None, 'FP-1', '200')  # that person's phone sign-ins
        self.assertEqual((answer['phone'], answer['device'], answer['limit']), ('FP-1', 'phone', 200))
        self.assertEqual(self.trace_query[0], {'user': PERSON, 'device': 'phone'})
        admin_tools.request_trace(PERSON, None, None, 'tablet')
        self.assertEqual(self.trace_query[0], {'user': PERSON, 'device': 'tablet'})
        for args, code in (((), 'person_needed'), (('nobody@x',), 'not_found'), ((None, 'FP-9'), 'not_found'),
                           ((ADMIN, 'FP-1'), 'phone_mismatch'), ((PERSON, None, 201), 'limit_invalid'),
                           ((PERSON, None, 'x'), 'limit_invalid'), ((PERSON, None, True), 'limit_invalid'),
                           ((PERSON, None, None, 'laptop'), 'device_invalid'), ((None, 'FP-1', None, 'tablet'), 'device_invalid')):
            self.as_admin()
            self.assertEqual(self.code(admin_tools.request_trace, *args), code, args)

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
        # NM-1: every person a row shows, by name and role word.
        self.assertEqual((second['revoked_by_name'], second['revoked_by_role_word'], second['lifted_by_name'],
                          first['user_role_word']), ('Hari Admin', 'Admin', None, None))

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
