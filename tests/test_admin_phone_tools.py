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
        self.revoked, self.enrolled = [], {ADMIN, ADMIN2}
        self.roles = {}  # user -> ERPNext roles besides the admin's (access.is_manager is patched)
        self.phones = {k: dict(v) for k, v in PHONES.items()}
        self.suspend_error = self.end_error = self.revoke_error = self.tablets_error = None
        self.tablets = [{'user': PERSON, 'since': '2026-12-05T06:10:00Z', 'reason': 'kill-switch'}]
        patches = [
            mock.patch.object(access, 'is_manager', side_effect=lambda user=None: (user or fake.session.user) in self.admins),
            mock.patch.object(fake, 'get_doc', side_effect=lambda doc: types.SimpleNamespace(
                insert=lambda **_: self.records.append(doc))),
            mock.patch.object(app_settings, 'alert', side_effect=lambda key, title, detail, state='open',
                              severity='warning': state == 'open' and self.alerts.append((key, severity, title + ' ' + detail))),
            mock.patch.dict(sys.modules, {'frappe.utils.password': password}),
            mock.patch.object(fake.db, 'exists', side_effect=lambda d, f=None: d == 'User' and f in (ADMIN, ADMIN2, PERSON)),
            mock.patch.object(fake.db, 'get_value', side_effect=self.get_value),
            mock.patch.object(fake, 'get_all', side_effect=self.get_all, create=True),
            mock.patch.object(fake, 'log_error', create=True),
            mock.patch.dict(sys.modules, {'erpnext_drive_integrations.custom_hr.service': service}),
            mock.patch.object(custom_hr, 'service', service, create=True),
            mock.patch.object(fake, 'get_roles', side_effect=lambda user=None: self.roles.get(user, []), create=True),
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

    def test_an_owners_account_may_be_blocked_and_every_owner_is_told_at_once(self):
        # P242 (owner, 14 December 2026): an admin may block an owner's account; every owner hears of it, no names.
        self.as_admin()
        before = getattr(fake.conf, 'custom_hr_owners', None)
        fake.conf.custom_hr_owners = [{'user': 'Boss@X', 'sub': 's-1'}]
        told = []
        try:
            with mock.patch.object(access, 'is_owner', side_effect=lambda user=None: False), \
                    mock.patch.object(app_settings, 'tell_owners', side_effect=lambda title, detail: told.append((title, detail)) or 1):
                self.assertEqual(admin_tools.block_person(PERSON, 'phone lost, person left')['code'], 'done')
                self.assertEqual(told, [], 'not an owner: nobody told')
                self.assertEqual(admin_tools.block_person(ADMIN2, 'account taken over')['code'], 'done')
            self.assertEqual(len(told), 1)
            self.assertNotIn('boss', str(told).lower())
            self.assertNotIn('taken over', str(told), 'no reason in the notice either')
        finally:
            fake.conf.custom_hr_owners = before

    def test_a_block_of_an_owners_account_that_reaches_no_owner_is_a_critical_alert(self):
        # P242 review: a missing owner notice is seen beyond the Error Log: a critical alert, and the Activity Log says so.
        self.as_admin()
        before = getattr(fake.conf, 'custom_hr_owners', None)
        fake.conf.custom_hr_owners = [{'user': 'Boss@X', 'sub': 's-1'}]
        try:
            for outcome in (lambda title, detail: 0, mock.Mock(side_effect=RuntimeError('mail down'))):
                self.alerts.clear()
                self.records.clear()
                with mock.patch.object(app_settings, 'tell_owners', side_effect=outcome):
                    self.assertEqual(admin_tools.block_person(ADMIN2, 'account taken over')['code'], 'done')
                critical = [(k, text) for k, s, text in self.alerts if s == 'critical']
                self.assertEqual(len(critical), 1)
                self.assertIn('no owner was told', critical[0][1])
                self.assertNotIn('boss', critical[0][1].lower())
                logged = [r for r in self.records if r.get('doctype') == 'Activity Log']
                self.assertIn('owners not told', logged[0]['content'])
        finally:
            fake.conf.custom_hr_owners = before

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
        tables = (self.phones, self.tokens, self.records, self.inbox, log.rows)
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
            self.records.append(doc)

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
                      mock.patch.object(fake, 'get_doc', side_effect=lambda doc: types.SimpleNamespace(
                          insert=lambda **_: insert(doc))),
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
        for where, target in (('the first phone', PERSON), ('the second phone', PERSON), ('the phone key', PERSON),
                              ('the send-only token', PERSON), ('send-token', PERSON), ('block-person', PERSON),
                              ('the alert', PERSON), ('Notification Log', ADMIN2)):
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
                self.assertEqual(self.open_alerts(), [('critical', UNFINISHED, '')], 'one alert stays, after the refusal')
                self.assertNotIn(target.split('@')[0], str(self.inbox), 'no name, in the key neither')
                self.assertEqual([c[0] for c in self.calls], ['suspend', 'end_other'],
                                 'what lies outside the database is done at the first try, whichever step met the error')
                self.assertIn(target, gates.CLEARED)
                again = send()
                self.assertEqual((again['code'], again['steps']['face_phones']['phones']), ('done', ['FP-1', 'FP-3']))
                self.assertEqual([c[0] for c in self.calls], ['suspend', 'end_other'] * 2, 'asked again, without harm')
                self.the_block_holds(target)
                self.assertEqual([json.loads(r.outcome)['code'] for r in self.log.rows.values()], ['done'])
                self.assertTrue(send()['repeated'], 'a third time gets the kept answer')
                self.assertEqual(len(self.calls), 4)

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
